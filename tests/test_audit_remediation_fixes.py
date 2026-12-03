from __future__ import annotations

import asyncio
from datetime import date, datetime, timedelta
from decimal import Decimal
import json
import subprocess
from types import SimpleNamespace
from unittest.mock import patch

from fastapi.testclient import TestClient
from pydantic import ValidationError
import pytest

import app.auth as auth_mod
from app.auth import get_password_hash, has_permission
from app.database import SessionLocal
from app.license_core import _evaluate_trial_window
from app.models import (
    AccountsReceivable,
    Category,
    DailyClosing,
    DebtStatusEnum,
    PaymentMethodEnum,
    Product,
    Role,
    SalesReturn,
    ShiftLog,
    ShiftStatusEnum,
    TelegramAuditLog,
    TelegramPairingCode,
    Transaction,
    TransactionDetail,
    User,
    WarehouseStore,
)
from app.routers.accounting_router import execute_fixed_assets_depreciation
from app.routers.shift_router import recalculate_shift_sales
from app.schemas import JournalLineCreate
from app.services.journal_service import ex_tax_line_revenue_expr, post_entry
from app.services.telegram.adapter import TelegramBindingRepository, TelegramPairingService
from app.services.telegram.auth import TelegramAuthService, TelegramUserContext
from app.services.telegram.router import TelegramRouter, redact_telegram_token
from desktop.export_helper import sanitize_csv_cell
from desktop.thermal_printer import clean_tspl_text
from main import app
from tools.installer_common import create_windows_shortcut
from tools.windows_task_scheduler import INTEGRITY_TASK_NAME, build_schtasks_command


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c


def _login_headers(client: TestClient, username: str = "admin", password: str = "admin123") -> dict[str, str]:
    resp = client.post("/api/auth/login", json={"username": username, "password": password})
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def test_telegram_redaction_group_rejection_and_otp_lockout(client):
    secret_url = "https://api.telegram.org/bot123456:AAFakeSecretTokenXYZ/getUpdates?token=secret123"
    redacted = redact_telegram_token(secret_url)
    assert "AAFakeSecretTokenXYZ" not in redacted
    assert "bot***" in redacted

    # Group chat & negative chat_id harus diabaikan sebelum memanggil handler
    auth_srv = TelegramAuthService(binding_repository=TelegramBindingRepository())
    called = False

    async def _fake_pair(user, args, bot):
        nonlocal called
        called = True
        return False

    class _DummyBot:
        def __init__(self):
            self.messages = []

        async def send_message(self, chat_id, text, reply_markup=None, parse_mode="HTML"):
            self.messages.append((chat_id, text))

    router = TelegramRouter(auth_service=auth_srv, pair_handler=_fake_pair)
    bot = _DummyBot()

    asyncio.run(
        router.dispatch_update(
            {"message": {"chat": {"id": -100999888, "type": "supergroup"}, "text": "/pair 123456"}},
            bot,
        )
    )
    assert called is False
    assert bot.messages == []

    # Unknown command HTML escape (mencegah XSS/injection markup)
    class _DummyBindRepo:
        async def get_active_by_chat_id(self, chat_id: int):
            return {"user_id": 1, "chat_id": int(chat_id), "role": "MANAGER", "allowed_stores": None, "is_active": True}

    auth_srv._bindings = _DummyBindRepo()
    asyncio.run(
        router.dispatch_update(
            {"message": {"chat": {"id": 88776655, "type": "private"}, "text": "/<script>bad"}},
            bot,
        )
    )
    assert bot.messages and "&lt;script&gt;bad" in bot.messages[0][1]

    # Global OTP brute-force lockout setelah >= 8 status='DENIED' dalam 5 menit
    db = SessionLocal()
    try:
        db.query(TelegramAuditLog).delete(synchronize_session=False)
        db.query(TelegramPairingCode).delete(synchronize_session=False)
        db.commit()

        admin = db.query(User).filter(User.username == "admin").first()
        assert admin is not None
        raw_code, _ = TelegramPairingService.generate_pairing_code(db, user_id=admin.id)

        # Catat 8 kegagalan pair (format command='pair' sesuai TelegramRouter.record_audit)
        for idx in range(8):
            db.add(
                TelegramAuditLog(
                    chat_id=900000 + idx,
                    command="pair",
                    status="DENIED",
                )
            )
        db.commit()

        bound = asyncio.run(TelegramPairingService().consume_pairing_code(code=raw_code, chat_id=99112233, username="attacker"))
        assert bound is None
    finally:
        db.query(TelegramAuditLog).delete(synchronize_session=False)
        db.query(TelegramPairingCode).delete(synchronize_session=False)
        db.commit()
        db.close()


def test_rbac_escalation_license_guard_and_require_role_removed(client):
    assert not hasattr(auth_mod, "require_role")

    # Wildcard & case-insensitive Admin check
    wildcard_user = SimpleNamespace(
        role=SimpleNamespace(name="CustomOwner", permissions='["*"]'),
    )
    assert has_permission(wildcard_user, "settings_rbac") is True
    assert has_permission(SimpleNamespace(role=SimpleNamespace(name="admin", permissions="[]")), "pos") is True

    admin_hdrs = _login_headers(client)
    db = SessionLocal()
    mgr_role = None
    rbac_user = None
    try:
        # Buat role non-Admin dengan izin settings_rbac & settings_profile tetapi is_manager=False
        sub_role = Role(
            name="AuditSubRBAC",
            description="Sub RBAC Tester",
            permissions=json.dumps(["settings_rbac", "settings_profile", "pos", "pos_history"]),
            is_manager=False,
        )
        mgr_role = Role(
            name="AuditSuperRole",
            description="Target Manager Role",
            permissions=json.dumps(["pos", "report_financial"]),
            is_manager=True,
        )
        db.add_all([sub_role, mgr_role])
        db.flush()
        rbac_user = User(
            username="audit_sub_rbac",
            full_name="Audit Sub RBAC",
            password_hash=get_password_hash("AuditPass123!"),
            role_id=sub_role.id,
            warehouse_store_id=1,
            is_active=True,
        )
        db.add(rbac_user)
        db.commit()
        db.refresh(sub_role)
        db.refresh(mgr_role)
        db.refresh(rbac_user)

        sub_hdrs = _login_headers(client, "audit_sub_rbac", "AuditPass123!")

        # Non-Admin dilarang membuat role wildcard '*' atau is_manager=True atau izin di luar subsetnya
        r_star = client.post(
            "/api/auth/roles",
            json={"name": "RogueStar", "permissions": ["*"], "is_manager": False},
            headers=sub_hdrs,
        )
        assert r_star.status_code == 403

        r_sup = client.post(
            "/api/auth/roles",
            json={"name": "RogueSup", "permissions": ["settings_database_reset"], "is_manager": False},
            headers=sub_hdrs,
        )
        assert r_sup.status_code == 403

        r_assign_mgr = client.post(
            "/api/auth/users",
            json={
                "username": "rogue_u1",
                "password": "StrongPassword9!",
                "full_name": "Rogue User",
                "role_id": mgr_role.id,
                "warehouse_store_id": 1,
            },
            headers=sub_hdrs,
        )
        assert r_assign_mgr.status_code == 403

        # PUT /api/auth/users/{id} harus bisa mengosongkan warehouse_store_id -> null oleh Admin (dan mencabut token lama)
        r_clear = client.put(
            f"/api/auth/users/{rbac_user.id}",
            json={"warehouse_store_id": None},
            headers=admin_hdrs,
        )
        assert r_clear.status_code == 200, r_clear.text
        db.commit()  # tutup snapshot REPEATABLE READ sebelum membaca hasil commit request API
        refreshed_u = db.query(User).filter(User.id == rbac_user.id).first()
        assert refreshed_u is not None and refreshed_u.warehouse_store_id is None

        # Login ulang token segar; non-Admin tetap ditolak mengaktifkan lisensi (403) walau punya settings_profile
        fresh_sub_hdrs = _login_headers(client, "audit_sub_rbac", "AuditPass123!")
        r_lic = client.post(
            "/api/license/activate",
            json={
                "app_code": "TOKOKU",
                "hwid": "HW-1234-ABCD",
                "user_name": "Test",
                "phone": "08123456789",
                "install_date": "2026-12-01",
                "serial": "11111-22222-33333-44444-55555",
            },
            headers=fresh_sub_hdrs,
        )
        assert r_lic.status_code == 403
    finally:
        if rbac_user and rbac_user.id:
            db.query(User).filter(User.id == rbac_user.id).delete(synchronize_session=False)
        for rname in ("AuditSubRBAC", "AuditSuperRole", "RogueStar", "RogueSup"):
            db.query(Role).filter(Role.name == rname).delete(synchronize_session=False)
        db.commit()
        db.close()


def test_license_clock_rollback_detection():
    now_dt = datetime(2026, 12, 3, 10, 0, 0)
    res = _evaluate_trial_window(
        trial_start_str="2026-12-01",
        current_hwid="HW-AUD-TEST",
        now_dt=now_dt,
        rollback_ref_dt=datetime(2026, 12, 10, 0, 0, 0),
    )
    assert res["status"] == "EXPIRED"
    assert res["days_remaining"] == 0
    assert "Manipulasi Waktu" in res["message"]


def test_ex_tax_line_revenue_and_gl_negative_and_locked_depr(client):
    # Negative debit/credit ditolak oleh schema dan service
    with pytest.raises(ValidationError):
        JournalLineCreate(account_code="1101", debit=Decimal("-100.00"), credit=Decimal("0.00"))

    db = SessionLocal()
    try:
        from app.services.account_seed import seed_default_accounts

        seed_default_accounts(db)
        with pytest.raises(ValueError):
            post_entry(
                db=db,
                store_id=1,
                entry_date=date(2026, 12, 3),
                description="Invalid Negative",
                source_type="MANUAL",
                source_ref="AUDIT-NEG-1",
                lines=[
                    {"account_code": "1101", "debit": Decimal("-10.00"), "credit": Decimal("0.00")},
                    {"account_code": "4101", "debit": Decimal("0.00"), "credit": Decimal("-10.00")},
                ],
                created_by=1,
            )

        # Uji SQL expression ex_tax_line_revenue_expr pada baris diskon inklusif PPN 12%
        # Harga normal 10.000, diskon 1.000 -> subtotal bayar 9.000 (incl PPN 12%: tax_base=8035.71, tax=964.29)
        cat = db.query(Category).first()
        if not cat:
            cat = Category(name="AuditCat", description="Audit")
            db.add(cat)
            db.flush()
        prod = Product(code="AUD-TAX-1", sku="AUD-TAX-1", barcode="990011223344", name="Produk Uji Pajak", buy_price=5000, sell_price=10000, category_id=cat.id)
        db.add(prod)
        db.flush()
        sh_tax = ShiftLog(
            shift_number="AUD-SH-TAX",
            store_id=1,
            user_id=1,
            initial_cash_float=Decimal("0.00"),
            status=ShiftStatusEnum.OPEN,
            start_time=datetime(2026, 12, 3, 8, 0, 0),
        )
        db.add(sh_tax)
        db.flush()
        trx = Transaction(
            transaction_no="TRX-AUD-TAX-1",
            shift_id=sh_tax.id,
            store_id=1,
            user_id=1,
            subtotal=Decimal("9000.00"),
            discount_promo=Decimal("1000.00"),
            tax=Decimal("964.29"),
            dpp=Decimal("8035.71"),
            grand_total=Decimal("9000.00"),
            payment_method=PaymentMethodEnum.CASH,
            pay_amount=Decimal("9000.00"),
            status="COMPLETED",
        )
        db.add(trx)
        db.flush()
        td = TransactionDetail(
            transaction_id=trx.id,
            product_id=prod.id,
            qty=1,
            sell_price=Decimal("10000.00"),
            discount_amount=Decimal("1000.00"),
            subtotal=Decimal("9000.00"),
            tax_base=Decimal("8035.71"),
            tax_amount=Decimal("964.29"),
        )
        db.add(td)
        db.flush()

        computed_ex_tax = db.query(ex_tax_line_revenue_expr(TransactionDetail)).filter(TransactionDetail.id == td.id).scalar()
        assert Decimal(str(computed_ex_tax)).quantize(Decimal("0.01")) == Decimal("8035.71")

        # Uji periode EOM LOCKED menolak penyusutan berdiri sendiri
        from app.models import MonthlyClosing, ClosingStatusEnum
        eom = MonthlyClosing(
            closing_no="EOM-1-202611-AUD",
            store_id=1,
            period_year=2026,
            period_month=11,
            status=ClosingStatusEnum.LOCKED,
            closed_by=1,
        )
        db.add(eom)
        db.flush()
        with pytest.raises(Exception) as exc_info:
            execute_fixed_assets_depreciation(db, store_id=1, year=2026, month=11, allow_locked_period=False)
        assert "EOM LOCKED" in str(exc_info.value)
        db.rollback()
    finally:
        db.close()


def test_credit_return_shift_recalc_closed_eod_and_cross_store_guards(client):
    admin_hdrs = _login_headers(client)
    db = SessionLocal()
    try:
        # 1. Closed EOD menjaga shift 0 transaksi agar tidak bisa dibuka ulang
        sh_zero = ShiftLog(
            shift_number="AUD-SH-ZERO",
            store_id=1,
            user_id=1,
            initial_cash_float=Decimal("100000.00"),
            status=ShiftStatusEnum.CLOSED,
            start_time=datetime(2026, 12, 2, 8, 0, 0),
            end_time=datetime(2026, 12, 2, 20, 0, 0),
        )
        dc = DailyClosing(
            closing_no="EOD-AUD-001",
            store_id=1,
            closing_date=date(2026, 12, 2),
            closed_by=1,
        )
        db.add_all([sh_zero, dc])
        db.commit()
        db.refresh(sh_zero)

        r_reopen = client.post(
            f"/api/shifts/{sh_zero.id}/reopen",
            json={"reason": "Audit cek EOD"},
            headers=admin_hdrs,
        )
        assert r_reopen.status_code == 400

        # 2. Supervisor return & CREDIT return via shift_id tidak memotong kas laci
        sh_ret = ShiftLog(
            shift_number="AUD-SH-RET",
            store_id=1,
            user_id=1,
            initial_cash_float=Decimal("50000.00"),
            status=ShiftStatusEnum.OPEN,
            start_time=datetime(2026, 12, 3, 8, 0, 0),
        )
        db.add(sh_ret)
        db.flush()
        trx_cash = Transaction(
            transaction_no="TRX-AUD-CS-1",
            shift_id=sh_ret.id,
            store_id=1,
            user_id=1,
            subtotal=Decimal("50000.00"),
            grand_total=Decimal("50000.00"),
            payment_method=PaymentMethodEnum.CASH,
            pay_amount=Decimal("50000.00"),
            status="COMPLETED",
        )
        trx_credit = Transaction(
            transaction_no="TRX-AUD-CR-1",
            shift_id=sh_ret.id,
            store_id=1,
            user_id=1,
            subtotal=Decimal("100000.00"),
            grand_total=Decimal("100000.00"),
            payment_method=PaymentMethodEnum.CREDIT,
            pay_amount=Decimal("0.00"),
            status="COMPLETED",
        )
        db.add_all([trx_cash, trx_credit])
        db.flush()
        db.add(
            AccountsReceivable(
                receivable_no="AR-AUD-CR-1",
                transaction_id=trx_credit.id,
                store_id=1,
                due_date=date(2026, 12, 31),
                total_amount=Decimal("100000.00"),
                paid_amount=Decimal("0.00"),
                return_deduction_amount=Decimal("100000.00"),
                remaining_amount=Decimal("0.00"),
                status=DebtStatusEnum.PAID,
            )
        )
        db.add(
            SalesReturn(
                return_no="SRET-AUD-CR-1",
                transaction_id=trx_credit.id,
                shift_id=sh_ret.id,
                store_id=1,
                user_id=1,
                total_amount=Decimal("100000.00"),
                refund_method="CREDIT",
                status="COMPLETED",
            )
        )
        db.commit()

        metrics = recalculate_shift_sales(db, sh_ret, persist=False)
        assert Decimal(str(metrics["cash"])) == Decimal("50000.00")
        assert Decimal(str(metrics["credit"])) == Decimal("0.00")

        # 3. Cross-store idempotency guard pada POST /api/pos/checkout
        s2 = db.query(WarehouseStore).filter(WarehouseStore.id == 2).first()
        if not s2:
            s2 = WarehouseStore(code="AUD-S2", name="Cabang Audit 2", is_active=True)
            db.add(s2)
            db.flush()
        cash_role = db.query(Role).filter(Role.name == "Cashier").first()
        u_s2 = User(
            username="audit_cashier_s2",
            full_name="Kasir Cabang 2",
            password_hash=get_password_hash("CashierPass123!"),
            role_id=cash_role.id,
            warehouse_store_id=s2.id,
            is_active=True,
        )
        trx_idem = Transaction(
            transaction_no="TRX-AUD-IDEM-1",
            shift_id=sh_ret.id,
            store_id=1,
            user_id=1,
            subtotal=Decimal("1000.00"),
            grand_total=Decimal("1000.00"),
            payment_method=PaymentMethodEnum.CASH,
            pay_amount=Decimal("1000.00"),
            status="COMPLETED",
            idempotency_key="123e4567-e89b-12d3-a456-426614174099",
        )
        db.add_all([u_s2, trx_idem])
        db.commit()

        s2_hdrs = _login_headers(client, "audit_cashier_s2", "CashierPass123!")
        r_idem = client.post(
            "/api/pos/checkout",
            json={
                "shift_id": sh_ret.id,
                "store_id": 1,
                "payment_method": "CASH",
                "pay_amount": 1000,
                "idempotency_key": "123e4567-e89b-12d3-a456-426614174099",
                "items": [{"product_id": 1, "qty": 1, "sell_price": 1000}],
            },
            headers=s2_hdrs,
        )
        assert r_idem.status_code == 403
    finally:
        db.rollback()
        db.query(User).filter(User.username == "audit_cashier_s2").delete(synchronize_session=False)
        db.query(SalesReturn).filter(SalesReturn.return_no == "SRET-AUD-CR-1").delete(synchronize_session=False)
        db.query(AccountsReceivable).filter(AccountsReceivable.receivable_no == "AR-AUD-CR-1").delete(synchronize_session=False)
        db.query(Transaction).filter(Transaction.transaction_no.in_(["TRX-AUD-CS-1", "TRX-AUD-CR-1", "TRX-AUD-IDEM-1"])).delete(synchronize_session=False)
        db.query(ShiftLog).filter(ShiftLog.shift_number.in_(["AUD-SH-ZERO", "AUD-SH-RET"])).delete(synchronize_session=False)
        db.query(DailyClosing).filter(DailyClosing.closing_no == "EOD-AUD-001").delete(synchronize_session=False)
        db.commit()
        db.close()


def test_export_printer_installer_scheduler_and_ui_perm_hygiene(tmp_path):
    # CSV leading whitespace/newline injection sanitization
    assert sanitize_csv_cell("  =cmd|' /C calc'!A0").startswith("'")
    assert sanitize_csv_cell("\n+SUM(1,2)").startswith("'")
    assert sanitize_csv_cell("Normal 123") == "Normal 123"

    # TSPL control & backslash sanitization
    cleaned = clean_tspl_text('Item\\"A"\x00\x1b')
    assert '"' not in cleaned and "\\" not in cleaned and "\x00" not in cleaned and "\x1b" not in cleaned

    # create_windows_shortcut harus escape single-quote & newline di description
    target_exe = tmp_path / "TOKOKU_POS.exe"
    target_exe.write_text("", encoding="utf-8")
    with patch("tools.installer_common.subprocess.run") as mock_run:
        ok = create_windows_shortcut(
            str(target_exe),
            str(tmp_path / "TOKOKU.lnk"),
            description="Toko'Oke\n$env:HACK",
        )
        assert ok is True
        ps_cmd = mock_run.call_args[0][0][-1]
        assert "Toko''Oke $env:HACK" in ps_cmd
        assert "\n" not in ps_cmd

    # Task scheduler frozen mode pakai --backup-run / --integrity-run, bukan script .py
    cmd_bkp = build_schtasks_command(python_path=r"C:\TOKOKU\TOKOKU_POS.exe")
    assert cmd_bkp["command_string"].endswith('--backup-run"') or "--backup-run" in cmd_bkp["command_string"]
    cmd_int = build_schtasks_command(task_name=INTEGRITY_TASK_NAME, python_path=r"C:\TOKOKU\TOKOKU_POS.exe", extra_args="--notify")
    assert "--integrity-run --notify" in cmd_int["command_string"]

    # Static check: nonexistent keys 'shift_view' & 'inventory_opname_revision' sudah bersih
    with open("desktop/main_window.py", "r", encoding="utf-8") as fh:
        assert '"shift_view"' not in fh.read()
    with open("desktop/views/inventory_view.py", "r", encoding="utf-8") as fh:
        assert "inventory_opname_revision" not in fh.read()
