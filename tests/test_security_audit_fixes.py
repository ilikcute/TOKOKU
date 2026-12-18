"""
Regression tests untuk perbaikan temuan audit keamanan & kualitas (1-15).
"""
import json
import tempfile
import uuid
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.auth import create_access_token, get_password_hash
from app.database import SessionLocal
from app.models import (
    AssetOpnameStatusEnum,
    ClosingStatusEnum,
    FixedAssetOpnameSession,
    MonthlyClosing,
    Product,
    ProductStock,
    Role,
    ShiftLog,
    ShiftStatusEnum,
    StockMovement,
    TransactionDetail,
    User,
    WarehouseStore,
)
from app.permissions_registry import get_default_role_permissions
from app.services.payment_gateway_adapter import _CACHE_FILE
from app.sync_service import process_incoming_client_sync
from app.utils.timezone import get_now_wib_naive
from main import app
from tools.server_installer_wizard import DatabaseInitError, init_mysql_database


def _make_store(db, tag: str) -> WarehouseStore:
    s = WarehouseStore(
        code=f"ST-{tag}",
        name=f"Toko Uji {tag}",
        is_active=True,
    )
    db.add(s)
    db.flush()
    return s


def _make_role_and_user(
    db,
    role_name: str,
    perms: list[str],
    username: str,
    store_id: int | None,
    password: str = "StrongPass123!",
    must_change_password: bool = False,
) -> tuple[Role, User]:
    role = db.query(Role).filter(Role.name == role_name).first()
    if not role:
        role = Role(name=role_name, permissions=json.dumps(perms))
        db.add(role)
        db.flush()
    user = User(
        username=username,
        password_hash=get_password_hash(password),
        full_name=f"User {username}",
        role_id=role.id,
        warehouse_store_id=store_id,
        is_active=True,
        must_change_password=must_change_password,
    )
    db.add(user)
    db.flush()
    return role, user


def _auth_header(user: User) -> dict[str, str]:
    tok = create_access_token(data={"sub": user.username, "v": user.token_version or 1})
    return {"Authorization": f"Bearer {tok}"}


def test_sync_trust_boundary_enforced():
    """Offline sync wajib memvalidasi harga server, promo reward, diskon, pembayaran, COGS server, & EOM lock."""
    db = SessionLocal()
    tag = uuid.uuid4().hex[:6].upper()
    try:
        store = _make_store(db, tag)
        _, cashier = _make_role_and_user(
            db, f"CashierSec_{tag}", ["pos", "shift_open"], f"kasir_{tag}", store.id
        )
        prod = Product(
            barcode=f"BR-{tag}",
            sku=f"SKU-{tag}",
            name=f"Produk Sync {tag}",
            buy_price=Decimal("5000.00"),
            sell_price=Decimal("10000.00"),
            is_active=True,
        )
        db.add(prod)
        db.flush()
        db.add(ProductStock(product_id=prod.id, warehouse_store_id=store.id, stock_qty=Decimal("50.000")))

        now_wib = get_now_wib_naive()
        shift = ShiftLog(
            shift_number="1",
            register_no=f"REG-{tag}",
            store_id=store.id,
            user_id=cashier.id,
            start_time=now_wib - timedelta(hours=1),
            status=ShiftStatusEnum.OPEN,
            initial_cash_float=Decimal("100000.00"),
        )
        db.add(shift)
        db.commit()

        actor = cashier
        base_created = now_wib.strftime("%Y-%m-%dT%H:%M:%S")

        def _payload(trx_no: str, sell_price="10000.00", disc="0.00", grand="10000.00", pay="10000.00", is_reward=False, unit_cost="1.00", created=base_created):
            sub_val = Decimal("0.00") if is_reward else (Decimal(sell_price) - Decimal(disc))
            return {
                "transactions": [{
                    "transaction_no": trx_no,
                    "store_id": store.id,
                    "user_id": cashier.id,
                    "shift_id": shift.id,
                    "created_at": created,
                    "subtotal": str(sub_val),
                    "discount_promo": "0.00",
                    "tax": "0.00",
                    "dpp": str(sub_val),
                    "grand_total": grand,
                    "payment_method": "CASH",
                    "pay_amount": pay,
                    "change_amount": "0.00",
                    "details": [{
                        "product_id": prod.id,
                        "qty": "1",
                        "sell_price": sell_price,
                        "discount_amount": disc,
                        "subtotal": str(sub_val),
                        "unit_cost": unit_cost,
                        "is_reward": is_reward,
                    }],
                    "payments": [{"payment_method": "CASH", "amount": pay, "pay_amount": pay}],
                }]
            }

        # 1. Forged underpricing ditolak
        r_low = process_incoming_client_sync(_payload(f"TRX-LOW-{tag}", sell_price="100.00", grand="100.00", pay="100.00"), current_user=actor)
        assert r_low["success"] is False
        assert "harga jual" in r_low["message"].lower()

        # 2. Forged is_reward tanpa promo BUY_X_GET_Y ditolak
        r_rew = process_incoming_client_sync(_payload(f"TRX-REW-{tag}", sell_price="0.00", grand="0.00", pay="0.00", is_reward=True), current_user=actor)
        assert r_rew["success"] is False
        assert "hadiah" in r_rew["message"].lower()

        # 3. Forged discount tanpa promo/member ditolak
        r_disc = process_incoming_client_sync(_payload(f"TRX-DSC-{tag}", disc="5000.00", grand="5000.00", pay="5000.00"), current_user=actor)
        assert r_disc["success"] is False
        assert "diskon" in r_disc["message"].lower()

        # 4. Short/unpaid CASH transaction ditolak
        r_pay = process_incoming_client_sync(_payload(f"TRX-PAY-{tag}", pay="1000.00"), current_user=actor)
        assert r_pay["success"] is False
        assert "pembayaran" in r_pay["message"].lower()

        # 5. Transaksi di bulan EOM LOCKED ditolak
        locked_dt = (now_wib.replace(day=1) - timedelta(days=5))
        mc = MonthlyClosing(
            closing_no=f"EOM-LOCK-{tag}",
            store_id=store.id,
            period_year=locked_dt.year,
            period_month=locked_dt.month,
            closed_by=cashier.id,
            status=ClosingStatusEnum.LOCKED,
        )
        db.add(mc)
        db.commit()
        r_lock = process_incoming_client_sync(
            _payload(f"TRX-LOCK-{tag}", created=locked_dt.strftime("%Y-%m-%dT12:00:00")),
            current_user=actor,
        )
        assert r_lock["success"] is False
        assert "eom locked" in r_lock["message"].lower() or "tutup buku" in r_lock["message"].lower()

        # 6. Sync valid menimpa unit_cost client palsu (1.00) dengan HPP resmi server (5000.00)
        ok_no = f"TRX-OK-{tag}"
        r_ok = process_incoming_client_sync(_payload(ok_no, unit_cost="1.00"), current_user=actor)
        assert r_ok["success"] is True, r_ok

        db.rollback()
        td = db.query(TransactionDetail).filter(TransactionDetail.product_id == prod.id).order_by(TransactionDetail.id.desc()).first()
        mov = db.query(StockMovement).filter(StockMovement.reference_no == ok_no).first()
        assert td is not None and Decimal(str(td.unit_cost)) >= Decimal("5000.00")
        assert mov is not None and Decimal(str(mov.unit_cost)) >= Decimal("5000.00")
    finally:
        try:
            if "shift" in locals() and shift is not None:
                db.rollback()
                sh_cleanup = db.query(ShiftLog).filter(ShiftLog.id == shift.id).first()
                if sh_cleanup:
                    sh_cleanup.status = ShiftStatusEnum.CLOSED
                    db.commit()
        except Exception:
            pass
        db.close()


def test_shift_reopen_and_adjust_denied_for_cashier_and_cross_store():
    """Cashier tidak bisa reopen shift / adjust cash count; Supervisor cabang dilarang menyentuh cabang lain."""
    db = SessionLocal()
    tag = uuid.uuid4().hex[:6].upper()
    try:
        s1 = _make_store(db, f"{tag}A")
        s2 = _make_store(db, f"{tag}B")
        _, cashier = _make_role_and_user(
            db, f"CashierSh_{tag}", ["pos", "shift_open", "shift_close", "shift_history"], f"csh_{tag}", s1.id
        )
        _, spv_s1 = _make_role_and_user(
            db, f"SpvSh_{tag}", ["shift_history", "shift_close", "eod_closing"], f"spv_{tag}", s1.id
        )
        sh_s1 = ShiftLog(
            shift_number="1", register_no=f"POS1-{tag}", store_id=s1.id, user_id=cashier.id,
            start_time=get_now_wib_naive(), status=ShiftStatusEnum.CLOSED, initial_cash_float=Decimal("100000.00"),
        )
        sh_s2 = ShiftLog(
            shift_number="1", register_no=f"POS2-{tag}", store_id=s2.id, user_id=cashier.id,
            start_time=get_now_wib_naive(), status=ShiftStatusEnum.CLOSED, initial_cash_float=Decimal("100000.00"),
        )
        db.add_all([sh_s1, sh_s2])
        db.commit()

        client = TestClient(app)
        assert client.post(f"/api/shifts/{sh_s1.id}/reopen", json={"reason": "test"}, headers=_auth_header(cashier)).status_code == 403
        assert client.post(f"/api/shifts/{sh_s1.id}/adjust-cash-count", json={"actual_cash_counted": 100000, "reason": "test"}, headers=_auth_header(cashier)).status_code == 403
        assert client.post(f"/api/shifts/{sh_s2.id}/reopen", json={"reason": "test"}, headers=_auth_header(spv_s1)).status_code == 403
        assert client.post(f"/api/shifts/{sh_s2.id}/adjust-cash-count", json={"actual_cash_counted": 100000, "reason": "test"}, headers=_auth_header(spv_s1)).status_code == 403
    finally:
        db.close()


def test_attendance_permissions_and_scan_anti_spoof():
    """Cashier/Warehouse tidak punya default attendance_manage; non-HR dilarang scan karyawan lain atau baca today-summary."""
    assert "attendance_manage" not in get_default_role_permissions("Cashier")
    assert "attendance_manage" not in get_default_role_permissions("Warehouse")

    db = SessionLocal()
    tag = uuid.uuid4().hex[:6].upper()
    try:
        s1 = _make_store(db, tag)
        _, cashier = _make_role_and_user(db, f"CashierAtt_{tag}", ["pos", "attendance_clock"], f"attc_{tag}", s1.id)
        _, coworker = _make_role_and_user(db, f"CoworkAtt_{tag}", ["pos"], f"attw_{tag}", s1.id)
        db.commit()

        client = TestClient(app)
        hdr = _auth_header(cashier)
        r_spoof = client.post("/api/attendance/scan", json={"qr_code_or_id": coworker.username, "store_id": s1.id}, headers=hdr)
        assert r_spoof.status_code == 403

        r_sum = client.get(f"/api/attendance/today-summary?store_id={s1.id}", headers=hdr)
        assert r_sum.status_code == 403
    finally:
        db.close()


def test_cross_store_idor_rejected_across_routers():
    """Supervisor cabang 1 ditolak saat mengakses store_id=2 di procurement, EOD, financial, accounting, & terminal."""
    db = SessionLocal()
    tag = uuid.uuid4().hex[:6].upper()
    try:
        s1 = _make_store(db, f"{tag}1")
        s2 = _make_store(db, f"{tag}2")
        _, spv_s1 = _make_role_and_user(
            db,
            f"BranchSpv_{tag}",
            list(set(get_default_role_permissions("Supervisor")) | {"settings_station"}),
            f"bspv_{tag}",
            s1.id,
        )
        db.commit()

        client = TestClient(app)
        hdr = _auth_header(spv_s1)
        assert client.get(f"/api/procurement/requests?store_id={s2.id}", headers=hdr).status_code == 403
        assert client.get(f"/api/eod/pending-status?store_id={s2.id}", headers=hdr).status_code == 403
        assert client.get(f"/api/financial/trial-balance?store_id={s2.id}", headers=hdr).status_code == 403
        assert client.get("/api/financial/reports/balance-sheet?consolidated=true", headers=hdr).status_code == 403
        assert client.get(f"/api/accounting/payables?store_id={s2.id}", headers=hdr).status_code == 403
        assert client.get(f"/api/terminals?store_id={s2.id}", headers=hdr).status_code == 403
    finally:
        db.close()


def test_force_password_change_and_supervisor_oracle_and_branch_bump():
    """Uji flow /change-password, proteksi 403 oracle non-supervisor, dan invalidasi token saat mutasi cabang."""
    db = SessionLocal()
    tag = uuid.uuid4().hex[:6].upper()
    try:
        s1 = _make_store(db, f"{tag}A")
        s2 = _make_store(db, f"{tag}B")
        _, adm = _make_role_and_user(db, "Admin", ["*"], f"admsec_{tag}", s1.id, password="AdminPass123!")
        _, usr = _make_role_and_user(
            db, f"UsrSec_{tag}", ["pos"], f"usrsec_{tag}", s1.id, password="OldPass123!", must_change_password=True
        )
        db.commit()

        client = TestClient(app)
        r_login = client.post("/api/auth/login", json={"username": usr.username, "password": "OldPass123!"})
        assert r_login.status_code == 200
        tok = r_login.json()["access_token"]
        assert r_login.json()["user"]["must_change_password"] is True

        # Non-supervisor selalu 403 dengan password benar ataupun salah (anti password oracle)
        r_or1 = client.post(
            "/api/auth/verify-supervisor",
            json={"username": usr.username, "password": "OldPass123!", "required_permission": "pos_void"},
            headers={"Authorization": f"Bearer {tok}"},
        )
        r_or2 = client.post(
            "/api/auth/verify-supervisor",
            json={"username": usr.username, "password": "WrongPassword999!", "required_permission": "pos_void"},
            headers={"Authorization": f"Bearer {tok}"},
        )
        assert r_or1.status_code == 403 and r_or2.status_code == 403

        # Ganti password & verifikasi token lama otomatis invalidated
        r_cp_bad = client.post(
            "/api/auth/change-password",
            json={"current_password": "Wrong!", "new_password": "NewStrongPass123!"},
            headers={"Authorization": f"Bearer {tok}"},
        )
        assert r_cp_bad.status_code == 400

        r_cp_ok = client.post(
            "/api/auth/change-password",
            json={"current_password": "OldPass123!", "new_password": "NewStrongPass123!"},
            headers={"Authorization": f"Bearer {tok}"},
        )
        assert r_cp_ok.status_code == 200
        assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {tok}"}).status_code == 401

        r_login2 = client.post("/api/auth/login", json={"username": usr.username, "password": "NewStrongPass123!"})
        assert r_login2.status_code == 200
        tok2 = r_login2.json()["access_token"]
        assert r_login2.json()["user"]["must_change_password"] is False

        # Mutasi warehouse_store_id mem-bump token_version -> tok2 langsung invalid
        r_upd = client.put(
            f"/api/auth/users/{usr.id}",
            json={"warehouse_store_id": s2.id},
            headers=_auth_header(adm),
        )
        assert r_upd.status_code == 200
        assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {tok2}"}).status_code == 401
    finally:
        db.close()


def test_telegram_installer_qris_csp_and_asset_opname_hardening(monkeypatch):
    """Uji Telegram deletion persistence, validasi DB installer, private QRIS cache, CSP & mobile asset opname."""
    from desktop import telegram_notifier as tn

    monkeypatch.setitem(tn.client_config, "telegram_recipients", [])
    assert tn.get_telegram_recipients() == []

    with pytest.raises(DatabaseInitError):
        init_mysql_database("localhost", 3306, "root", "", "bad; DROP TABLE x;", "nonexistent.sql")

    assert Path(tempfile.gettempdir()) != _CACHE_FILE.parent

    db = SessionLocal()
    tag = uuid.uuid4().hex[:6].upper()
    try:
        s1 = _make_store(db, tag)
        _, adm = _make_role_and_user(db, f"AdmAsset_{tag}", ["*"], f"admasset_{tag}", s1.id)
        sess = FixedAssetOpnameSession(
            opname_no=f"AOP-SEC-{tag}",
            store_id=s1.id,
            status=AssetOpnameStatusEnum.IN_PROGRESS,
            session_token="SECRET_TOKEN_123",
            start_time=get_now_wib_naive(),
            created_by=adm.id,
            created_at=get_now_wib_naive(),
        )
        db.add(sess)
        db.commit()

        client = TestClient(app)
        # Token di query ?token= ditolak; wajib X-Opname-Token
        r_q = client.get(f"/api/accounting/fixed-assets/opname/{sess.id}?token=SECRET_TOKEN_123")
        assert r_q.status_code == 401
        csp = r_q.headers.get("Content-Security-Policy", "")
        assert "'unsafe-eval'" not in csp
        assert "connect-src 'self';" in csp or csp.endswith("connect-src 'self'")

        # /active anonymous wajib sertakan session_id atau store_id
        assert client.get("/api/accounting/fixed-assets/opname/active", headers={"X-Opname-Token": "SECRET_TOKEN_123"}).status_code == 400
    finally:
        db.close()


def test_inventory_router_store_idor_and_opname_token_hardening():
    """Inventory ledger endpoints memblokir lintas cabang (403) & ?token= di URL ditolak pada API opname."""
    from app.models import OpnameStatusEnum, OpnameTypeEnum, StockOpnameSession

    db = SessionLocal()
    tag = uuid.uuid4().hex[:6].upper()
    try:
        s1 = _make_store(db, f"I1_{tag}")
        s2 = _make_store(db, f"I2_{tag}")
        _, mgr1 = _make_role_and_user(
            db,
            f"MgrInv_{tag}",
            ["report_stock_card", "report_movement_summary", "inventory_recalculation", "inventory_opname"],
            f"mgr_inv_{tag}",
            s1.id,
        )
        t1 = get_now_wib_naive()
        sess1 = StockOpnameSession(
            opname_no=f"SO-1-{tag}",
            store_id=s1.id,
            opname_type=OpnameTypeEnum.FULL_STORE,
            status=OpnameStatusEnum.IN_PROGRESS,
            start_time=t1 - timedelta(minutes=5),
            session_token=f"TOK1_{tag}",
            created_by=mgr1.id,
            created_at=t1 - timedelta(minutes=5),
        )
        sess2 = StockOpnameSession(
            opname_no=f"SO-2-{tag}",
            store_id=s2.id,
            opname_type=OpnameTypeEnum.FULL_STORE,
            status=OpnameStatusEnum.IN_PROGRESS,
            start_time=t1,
            session_token=f"TOK2_{tag}",
            created_by=mgr1.id,
            created_at=t1,
        )
        db.add_all([sess1, sess2])
        db.commit()

        client = TestClient(app)
        hdr1 = _auth_header(mgr1)

        # Cross-store IDOR ditolak (403)
        assert client.get(f"/api/inventory/movements?store_id={s2.id}", headers=hdr1).status_code == 403
        assert client.get(f"/api/inventory/low-stock-alerts?store_id={s2.id}", headers=hdr1).status_code == 403
        assert client.get(f"/api/inventory/stock-card?product_id=1&store_id={s2.id}", headers=hdr1).status_code == 403
        assert client.get(f"/api/inventory/daily-balances?store_id={s2.id}", headers=hdr1).status_code == 403
        assert client.get(f"/api/inventory/monthly-balances?store_id={s2.id}", headers=hdr1).status_code == 403
        assert client.post(f"/api/inventory/recalculate?store_id={s2.id}", headers=hdr1).status_code == 403

        # ?token= pada query URL tidak lagi diterima sebagai kredensial mobile opname
        assert client.get(f"/api/inventory/opname/active?session_id={sess1.id}&token={sess1.session_token}").status_code == 401
        assert client.get(f"/api/inventory/opname/{sess1.id}?token={sess1.session_token}").status_code == 401
        assert client.post(f"/api/inventory/opname/{sess1.id}/count?token={sess1.session_token}", json={"items": []}).status_code == 401
        assert client.post(f"/api/inventory/opname/{sess1.id}/add-item?barcode_or_sku=X&token={sess1.session_token}").status_code == 401
        assert client.post(f"/api/inventory/opname/{sess1.id}/decode-image?token={sess1.session_token}", json={"image_base64": ""}).status_code == 401

        # Multi-branch /opname/active via header menemukan sess1 meskipun sess2 lebih baru & tidak memantulkan session_token
        r_act = client.get("/api/inventory/opname/active", headers={"X-Opname-Token": sess1.session_token})
        assert r_act.status_code == 200, r_act.text
        act = r_act.json()["active_session"]
        assert act["id"] == sess1.id
        assert act["session_token"] is None

        # Detail opname via header tidak membocorkan session_token ke anonim
        r_det = client.get(f"/api/inventory/opname/{sess1.id}", headers={"X-Opname-Token": sess1.session_token})
        assert r_det.status_code == 200
        assert r_det.json()["session"]["session_token"] is None
    finally:
        db.close()


def test_store_and_product_router_store_idor_enforced():
    """Endpoint cabang, rak, produk, bulk-import, & antrean price tag menegakkan batasan cabang."""
    from app.models import PriceTagQueue, PriceTagStatusEnum, RackShelf

    db = SessionLocal()
    tag = uuid.uuid4().hex[:6].upper()
    try:
        s1 = _make_store(db, f"SP1_{tag}")
        s2 = _make_store(db, f"SP2_{tag}")
        _, mgr1 = _make_role_and_user(
            db,
            f"MgrSP_{tag}",
            ["master_racks", "settings_profile", "master_products", "pricetag_manage"],
            f"mgr_sp_{tag}",
            s1.id,
        )
        rack2 = RackShelf(code=f"RK2-{tag}", name="Rak Cabang 2", warehouse_store_id=s2.id)
        prod = db.query(Product).first()
        q2 = PriceTagQueue(
            store_id=s2.id,
            product_id=prod.id,
            old_price=1000,
            new_price=1200,
            status=PriceTagStatusEnum.PENDING,
        )
        db.add_all([rack2, q2])
        db.commit()

        client = TestClient(app)
        hdr1 = _auth_header(mgr1)

        # Store & rack router IDOR
        assert client.get(f"/api/stores/racks?store_id={s2.id}", headers=hdr1).status_code == 403
        assert client.get(f"/api/stores/racks/{rack2.id}/planogram", headers=hdr1).status_code == 403
        assert client.post(
            "/api/stores/racks",
            json={"code": f"RXX-{tag}", "name": "X", "warehouse_store_id": s2.id},
            headers=hdr1,
        ).status_code == 403
        assert client.put(f"/api/stores/{s2.id}", json={"name": "Hack"}, headers=hdr1).status_code == 403
        assert client.put(f"/api/stores/{s1.id}", json={"is_active": False}, headers=hdr1).status_code == 403
        assert client.delete(f"/api/stores/{s2.id}", headers=hdr1).status_code == 403
        assert client.delete(f"/api/stores/{s1.id}", headers=hdr1).status_code == 403

        # Product & pricetag queue IDOR
        assert client.get(f"/api/products?store_id={s2.id}", headers=hdr1).status_code == 403
        assert client.get(f"/api/products/{prod.id}?store_id={s2.id}", headers=hdr1).status_code == 403
        assert client.post(
            "/api/products",
            json={"barcode": f"899{uuid.uuid4().hex[:8]}", "name": f"Prod_{tag}", "buy_price": 1000, "sell_price": 1500, "store_id": s2.id},
            headers=hdr1,
        ).status_code == 403
        assert client.post(
            "/api/products/bulk-import",
            json={"store_id": s2.id, "items": [{"barcode": f"88{tag}", "name": "X", "sell_price": 1000}]},
            headers=hdr1,
        ).status_code == 403
        assert client.post(
            "/api/products/price-tags/queue",
            json={"product_id": prod.id, "store_id": s2.id},
            headers=hdr1,
        ).status_code == 403
        assert client.post(
            "/api/products/price-tags/mark-printed",
            json={"ids": [q2.id]},
            headers=hdr1,
        ).status_code == 403
        assert client.delete(f"/api/products/price-tags/queue/{q2.id}", headers=hdr1).status_code == 403
        assert client.delete(f"/api/products/price-tags/clear-completed?store_id={s2.id}", headers=hdr1).status_code == 403
    finally:
        db.close()


def test_sync_pull_delta_scoping_and_nik_masking_and_upload_boundary(tmp_path):
    """pull-delta membatasi stok/rak ke cabang user & menyamarkan NIK; upload offline menolak cabang lain."""
    from types import SimpleNamespace
    from unittest.mock import MagicMock, patch
    from app import sync_service
    from app.models import Customer, RackShelf

    db = SessionLocal()
    tag = uuid.uuid4().hex[:6].upper()
    try:
        s1 = _make_store(db, f"SY1_{tag}")
        s2 = _make_store(db, f"SY2_{tag}")
        _, cashier1 = _make_role_and_user(db, f"CashSY_{tag}", ["pos"], f"cash_sy_{tag}", s1.id)
        rack1 = RackShelf(code=f"SR1-{tag}", name="Rak 1", warehouse_store_id=s1.id)
        rack2 = RackShelf(code=f"SR2-{tag}", name="Rak 2", warehouse_store_id=s2.id)
        nik_full = f"3299{uuid.uuid4().int % 10**12:012d}"
        cust = Customer(code=f"C-{tag}", name="Budi PII", phone=f"0812{uuid.uuid4().hex[:6]}", id_card_number=nik_full)
        db.add_all([rack1, rack2, cust])
        db.commit()

        client = TestClient(app)
        res = client.get("/api/sync/pull-delta", headers=_auth_header(cashier1))
        assert res.status_code == 200, res.text
        delta = res.json()["delta"]
        store_ids = {s["id"] for s in delta["warehouses_stores"]}
        assert store_ids == {s1.id}
        assert all(r["warehouse_store_id"] == s1.id for r in delta["racks_shelves"])
        assert all(ps["warehouse_store_id"] == s1.id for ps in delta["product_stocks"])
        matched_cust = next(c for c in delta["customers"] if c["id"] == cust.id)
        assert matched_cust["id_card_number"] == f"{nik_full[:4]}********{nik_full[-4:]}"

        # Upload offline dari SQLite lokal milik cabang lain ditolak saat user terikat store 1
        sqlite_file = tmp_path / "offline.db"
        sqlite_file.write_bytes(b"")
        mock_mysql = MagicMock()
        mock_sqlite = MagicMock()
        mock_mysql.query.return_value.filter.return_value.first.return_value = None
        foreign_trx = SimpleNamespace(
            id=1,
            transaction_no=f"OFF-{tag}",
            store_id=s2.id,
            user_id=cashier1.id,
            shift_id=None,
            customer_id=None,
            created_at=get_now_wib_naive(),
            discount_promo=0,
            details=[],
            payments=[],
        )
        mock_sqlite.query.return_value.options.return_value = mock_sqlite.query.return_value
        mock_sqlite.query.return_value.filter.return_value.all.side_effect = [
            [],  # customers
            [],  # shifts
            [],  # cash movements
            [foreign_trx],  # transactions
        ]
        with patch.object(sync_service, "get_mysql_engine", return_value=MagicMock()), \
             patch.object(sync_service, "get_sqlite_engine", return_value=MagicMock()), \
             patch.object(sync_service, "SQLITE_DB_PATH", str(sqlite_file)), \
             patch.object(sync_service, "sessionmaker", side_effect=[lambda: mock_mysql, lambda: mock_sqlite]):
            up_res = sync_service.sync_offline_trxs_to_mysql(current_user=cashier1)
        assert up_res["success"] is False
        assert up_res.get("status_code") == 400
    finally:
        db.close()


def test_main_request_id_sanitized_and_license_verify_rate_limited(caplog):
    """X-Request-ID dibersihkan dari injeksi log dan /api/license/verify dibatasi frekuensinya (429)."""
    import logging
    from app.routers import license_router

    client = TestClient(app)
    with caplog.at_level(logging.INFO, logger="tokoku"):
        r = client.get("/health", headers={"X-Request-ID": "bad\r\nFAKE LOG ENTRY #injected"})
    assert r.status_code == 200
    assert not any("\nFAKE" in rec.message or "\r" in rec.message for rec in caplog.records)

    with license_router._LICENSE_VERIFY_LOCK:
        license_router._LICENSE_VERIFY_ATTEMPTS.clear()

    payload = {"app_code": "TOKOKU", "hwid": "AA:BB:CC:DD", "serial": "0000-0000", "signature": "sig"}
    try:
        statuses = [client.post("/api/license/verify", json=payload).status_code for _ in range(31)]
        assert statuses[:30] == [200] * 30
        assert statuses[30] == 429
    finally:
        with license_router._LICENSE_VERIFY_LOCK:
            license_router._LICENSE_VERIFY_ATTEMPTS.clear()


def test_backup_db_cnf_security_and_sql_restore_guard(tmp_path):
    """create_temp_mysql_option_file menolak injeksi newline & restore_mysql_database menolak SQL berbahaya."""
    import os
    from tools import backup_db

    with pytest.raises(ValueError, match="baris baru"):
        backup_db.create_temp_mysql_option_file({"host": "localhost", "user": "root", "password": "pw\n[mysqld]"})

    cnf_path = backup_db.create_temp_mysql_option_file({"host": "localhost", "user": "root", "password": "secret"})
    try:
        assert ".tokoku" in cnf_path or Path(cnf_path).parent.name.startswith("tokoku_")
        assert Path(cnf_path).exists()
    finally:
        if os.path.exists(cnf_path):
            os.remove(cnf_path)

    bad_sqls = [
        "-- MySQL dump\nDROP DATABASE mysql;\n",
        "-- MySQL dump\nSELECT * FROM users INTO OUTFILE '/tmp/pwn.txt';\n",
        "-- MySQL dump\nCREATE USER 'evil'@'%' IDENTIFIED BY '123';\n",
        "-- MySQL dump\nGRANT ALL PRIVILEGES ON *.* TO 'evil'@'%';\n",
    ]
    for idx, sql_body in enumerate(bad_sqls):
        p = tmp_path / f"bad_{idx}.sql"
        p.write_text(sql_body, encoding="utf-8")
        with pytest.raises(ValueError, match="RESTORE DITOLAK"):
            backup_db.restore_mysql_database(str(p), verify_checksum=False)


def test_inventory_ledger_decimal_valuation_precision():
    """Inventory ledger memakai Decimal quantize_money dan get_now_wib_naive tanpa float multiplication."""
    import inspect
    from app.services import inventory_ledger_service as ils

    src = inspect.getsource(ils.generate_daily_stock_snapshot) + inspect.getsource(ils.generate_monthly_stock_snapshot)
    assert "quantize_money(to_decimal(" in src
    assert "datetime.now()" not in inspect.getsource(ils)


def test_round3_cross_store_idor_fixed_assets_pos_overtime_auth_store():
    """Fixed assets, POS preview/scan/qris, lembur, auth user ops, dan store detail mengisolasi akses cabang."""
    db = SessionLocal()
    tag = uuid.uuid4().hex[:6].upper()
    try:
        s1 = _make_store(db, f"R3A_{tag}")
        s2 = _make_store(db, f"R3B_{tag}")
        _, u1 = _make_role_and_user(
            db,
            f"MgrR3_{tag}",
            ["accounting_fixed_assets", "pos", "hr_leave_approve", "settings_rbac"],
            f"mgr_r3_{tag}",
            s1.id,
        )
        r_cash, u2 = _make_role_and_user(db, f"StaffR3_{tag}", ["pos"], f"staff_r3_{tag}", s2.id)
        _, u_global = _make_role_and_user(db, f"GlbR3_{tag}", ["pos"], f"glb_r3_{tag}", None)
        prod = db.query(Product).first()
        db.commit()

        client = TestClient(app)
        hdr1 = _auth_header(u1)

        # 1. Fixed Assets IDOR
        assert client.get(f"/api/accounting/fixed-assets/summary?store_id={s2.id}", headers=hdr1).status_code == 403
        assert client.get(f"/api/accounting/fixed-assets?store_id={s2.id}", headers=hdr1).status_code == 403
        assert client.post(
            "/api/accounting/fixed-assets",
            json={"name": f"AC {tag}", "acquisition_cost": 1000000, "useful_life_months": 12, "store_id": s2.id},
            headers=hdr1,
        ).status_code == 403
        assert client.post(
            "/api/accounting/fixed-assets/depreciation/post",
            json={"year": 2028, "month": 1, "store_id": s2.id, "create_journal": False},
            headers=hdr1,
        ).status_code == 403

        # 2. POS scan, preview, QRIS IDOR
        assert client.get(f"/api/pos/scan?code=ANY&store_id={s2.id}", headers=hdr1).status_code == 403
        assert client.post(
            "/api/pos/checkout/preview",
            json={"store_id": s2.id, "items": [{"product_id": prod.id, "qty": 1, "sell_price": float(prod.sell_price or 1000)}]},
            headers=hdr1,
        ).status_code == 403
        assert client.post(
            "/api/pos/qris/generate",
            json={"amount": 10000, "store_id": s2.id},
            headers=hdr1,
        ).status_code == 403

        # 3. Attendance overtime IDOR
        assert client.post(
            "/api/attendance/overtimes",
            json={"user_id": u2.id, "overtime_date": "2028-02-01", "start_time": "17:00:00", "end_time": "19:00:00", "reason": "Audit"},
            headers=hdr1,
        ).status_code == 403
        assert client.post(
            "/api/attendance/overtimes",
            json={"store_id": s2.id, "overtime_date": "2028-02-01", "start_time": "17:00:00", "end_time": "19:00:00", "reason": "Audit"},
            headers=hdr1,
        ).status_code == 403

        # 4. Auth RBAC user management cross-store & global protection
        assert client.post(
            "/api/auth/users",
            json={"username": f"new_{tag}", "password": "StrongPass123!", "full_name": "X", "role_id": r_cash.id, "warehouse_store_id": s2.id},
            headers=hdr1,
        ).status_code == 403
        assert client.put(f"/api/auth/users/{u2.id}", json={"full_name": "Hack"}, headers=hdr1).status_code == 403
        assert client.put(f"/api/auth/users/{u_global.id}", json={"full_name": "HackGlb"}, headers=hdr1).status_code == 403
        assert client.post(f"/api/auth/users/{u2.id}/unlock", headers=hdr1).status_code == 403
        assert client.delete(f"/api/auth/users/{u2.id}", headers=hdr1).status_code == 403

        # 5. Store detail cross-store blocked, own-store allowed
        assert client.get(f"/api/stores/{s2.id}", headers=hdr1).status_code == 403
        assert client.get(f"/api/stores/{s1.id}", headers=hdr1).status_code == 200
    finally:
        db.close()


def test_round3_wib_timestamps_license_prune_and_planogram_temp():
    """Memastikan procurement/sync bebas datetime.now(), rate-limit lisensi memangkas key lama, & planogram aman."""
    import inspect
    from app.routers import license_router, procurement_router
    from app import sync_service

    assert "datetime.now()" not in Path(procurement_router.__file__).read_text(encoding="utf-8")
    assert "datetime.now()" not in inspect.getsource(sync_service._sync_ar_and_customer_stats)

    rack_src = Path("desktop/views/master_rack_view.py").read_text(encoding="utf-8")
    assert "tempfile.NamedTemporaryFile(" in rack_src
    assert 'f"plano_{rack[\'code\']}.txt"' not in rack_src

    client = TestClient(app)
    with license_router._LICENSE_VERIFY_LOCK:
        license_router._LICENSE_VERIFY_ATTEMPTS.clear()
        for idx in range(1005):
            license_router._LICENSE_VERIFY_ATTEMPTS[f"198.51.100.{idx}"] = [0.0]
    try:
        r = client.post(
            "/api/license/verify",
            json={"app_code": "TOKOKU", "hwid": "AA:BB:CC:DD", "serial": "0000-0000", "signature": "sig"},
        )
        assert r.status_code == 200
        with license_router._LICENSE_VERIFY_LOCK:
            assert len(license_router._LICENSE_VERIFY_ATTEMPTS) < 10
    finally:
        with license_router._LICENSE_VERIFY_LOCK:
            license_router._LICENSE_VERIFY_ATTEMPTS.clear()


def test_role_ddl_admin_only_and_list_users_branch_scoped():
    """Role DDL hanya untuk Admin & list_users cabang non-Admin hanya mengembalikan staf cabangnya sendiri."""
    db = SessionLocal()
    tag = uuid.uuid4().hex[:6].upper()
    try:
        s1 = _make_store(db, f"RL1_{tag}")
        s2 = _make_store(db, f"RL2_{tag}")
        admin_role = db.query(Role).filter(Role.name == "Admin").first()
        _, admin_u = _make_role_and_user(db, "Admin", ["*"], f"adm_rl_{tag}", None)
        if admin_role and admin_u.role_id != admin_role.id:
            admin_u.role_id = admin_role.id
        r_mgr, u_mgr1 = _make_role_and_user(db, f"MgrRL_{tag}", ["settings_rbac", "pos"], f"mgr_rl1_{tag}", s1.id)
        _, u_s1 = _make_role_and_user(db, f"CashRL_{tag}", ["pos"], f"cash_rl1_{tag}", s1.id)
        _, u_s2 = _make_role_and_user(db, f"CashRL2_{tag}", ["pos"], f"cash_rl2_{tag}", s2.id)
        db.commit()

        client = TestClient(app)
        hdr_mgr1 = _auth_header(u_mgr1)
        hdr_adm = _auth_header(admin_u)

        # Non-Admin dengan settings_rbac ditolak membuat, mengubah, atau menghapus role global
        assert client.post(
            "/api/auth/roles",
            json={"name": f"EscRole_{tag}", "permissions": ["pos", "eom_closing"], "is_manager": True},
            headers=hdr_mgr1,
        ).status_code == 403
        assert client.put(
            f"/api/auth/roles/{r_mgr.id}",
            json={"permissions": ["settings_rbac", "accounting_journal", "eom_closing"], "is_manager": True},
            headers=hdr_mgr1,
        ).status_code == 403
        assert client.delete(f"/api/auth/roles/{r_mgr.id}", headers=hdr_mgr1).status_code == 403

        # list_users untuk kepala cabang hanya mengembalikan user cabangnya sendiri
        r_branch_list = client.get("/api/auth/users", headers=hdr_mgr1)
        assert r_branch_list.status_code == 200
        branch_user_ids = {u["id"] for u in r_branch_list.json()}
        assert u_mgr1.id in branch_user_ids
        assert u_s1.id in branch_user_ids
        assert u_s2.id not in branch_user_ids
        assert admin_u.id not in branch_user_ids

        # Admin tetap bisa melihat seluruh cabang & membuat/mengubah/menghapus role
        r_adm_list = client.get("/api/auth/users", headers=hdr_adm)
        assert r_adm_list.status_code == 200
        adm_user_ids = {u["id"] for u in r_adm_list.json()}
        assert {u_mgr1.id, u_s2.id, admin_u.id}.issubset(adm_user_ids)

        r_cre = client.post(
            "/api/auth/roles",
            json={"name": f"ValidRole_{tag}", "permissions": ["pos"], "is_manager": False},
            headers=hdr_adm,
        )
        assert r_cre.status_code == 200
        new_rid = r_cre.json()["role_id"]
        assert client.put(f"/api/auth/roles/{new_rid}", json={"description": "OK"}, headers=hdr_adm).status_code == 200
        assert client.delete(f"/api/auth/roles/{new_rid}", headers=hdr_adm).status_code == 200
    finally:
        db.close()


def test_no_undefined_global_symbols_and_backup_dir_windows_fallback(tmp_path, monkeypatch):
    """Memastikan tidak ada NameError simbol tak terdefinisi dan _private_runtime_dir aman saat temp gagal."""
    import ast
    import builtins
    import os
    import symtable
    from app.routers import procurement_router
    from tools import backup_db

    assert hasattr(procurement_router, "logger")

    builtin_names = set(dir(builtins))
    extra_ok = {"__file__", "__name__", "__doc__", "__package__", "__cached__", "__builtins__", "WindowsError"}
    found_missing = []
    for root_dir in ("app", "desktop", "tools", "license_tools"):
        for r, dirs, fs in os.walk(root_dir):
            dirs[:] = [d for d in dirs if d != "__pycache__"]
            for fn in fs:
                if not fn.endswith(".py"):
                    continue
                p = os.path.join(r, fn)
                src = open(p, encoding="utf-8-sig").read()
                tree = ast.parse(src, filename=p)
                if any(isinstance(n, ast.ImportFrom) and any(a.name == "*" for a in n.names) for n in ast.walk(tree)):
                    continue
                st = symtable.symtable(src, p, "exec")
                mod_bound = {s.get_name() for s in st.get_symbols() if s.is_assigned() or s.is_imported() or s.is_namespace()}

                def _walk(tbl):
                    for s in tbl.get_symbols():
                        nm = s.get_name()
                        if s.is_referenced() and (s.is_global() or (tbl is st and not s.is_local())):
                            if nm not in builtin_names and nm not in mod_bound and nm not in extra_ok:
                                found_missing.append((p, tbl.get_name(), nm))
                    for ch in tbl.get_children():
                        _walk(ch)

                _walk(st)

    assert found_missing == [], f"Simbol tak terdefinisi ditemukan: {found_missing}"

    # Fallback _private_runtime_dir ketika LOCALAPPDATA dan tempfile.mkdtemp sama-sama gagal
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "blocked_localappdata"))
    monkeypatch.setattr(backup_db, "PROJECT_ROOT", str(tmp_path / "proj"))

    real_makedirs = os.makedirs
    def _deny_local(p, *a, **kw):
        if "blocked_localappdata" in str(p):
            raise PermissionError("simulated win32 0o700 denial")
        return real_makedirs(p, *a, **kw)

    monkeypatch.setattr(os, "makedirs", _deny_local)
    monkeypatch.setattr(backup_db.tempfile, "mkdtemp", lambda *a, **kw: (_ for _ in ()).throw(FileNotFoundError(2, "No usable temporary directory")))

    cnf_path = backup_db.create_temp_mysql_option_file({"host": "localhost", "user": "root", "password": "sec"})
    try:
        assert ".tokoku" in cnf_path and os.path.exists(cnf_path)
    finally:
        if os.path.exists(cnf_path):
            os.remove(cnf_path)



