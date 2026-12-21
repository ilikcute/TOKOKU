"""
Regression tests for multi-skill re-audit fixes (Wave 1-4):
- SQL backup safety scanner (versionless /*! */, INSTALL COMPONENT, SONAME UDF, CLI directives)
- Spreadsheet formula sanitization & Telegram token/license masking
- Auth hardening (verify-admin role check, verify-supervisor anti-enum & store scope, must_change_password)
- Moving average savepoint isolation
- KKSO 2-phase warehouse integrity & unauthenticated zero-mode guard & historical sparse stock fallback
- Owner insights shrinkage (qty < 0) & return COGS deduction
- Desktop A11y, focus lifecycle (CTkEntry/DSFilterEntry), UIButton hover/configure, StandardModal,
  ReportOwnerInsightsView._open_promo_module, thermal_printer None price & negative offset_x pitch
"""

import json
import re
import uuid
import tkinter as tk
from datetime import date, timedelta
from decimal import Decimal
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

from main import app
from app.auth import create_access_token, get_password_hash
from app.database import SessionLocal
from app.models import (
    Category,
    MovementTypeEnum,
    PaymentMethodEnum,
    Product,
    ProductAvgCost,
    ProductStock,
    Role,
    SalesReturn,
    SalesReturnDetail,
    ShiftLog,
    ShiftStatusEnum,
    StockMovement,
    StockOpnameItem,
    StockOpnameSession,
    Transaction,
    TransactionDetail,
    User,
    WarehouseStore,
)
from app.utils.spreadsheet import sanitize_spreadsheet_cell
from app.utils.timezone import get_now_wib_naive, get_today_wib
from tools.backup_db import _scan_sql_dump_safety


def _auth_header(user: User) -> dict:
    tok = create_access_token({"sub": user.username, "role": user.role.name, "v": user.token_version or 1})
    return {"Authorization": f"Bearer {tok}"}


# =============================================================================
# 1. BACKUP SQL VALIDATOR, SPREADSHEET SANITIZER & TELEGRAM REDACTION
# =============================================================================
@pytest.mark.parametrize(
    "payload",
    [
        "/*! DROP DATABASE mysql */;",
        "/*!50000 SELECT 1 INTO OUTFILE '/tmp/pwn' */;",
        "INSTALL COMPONENT 'file://component_evil';",
        "CREATE FUNCTION sys_exec RETURNS INT SONAME 'lib_mysqludf_sys.so';",
        "SELECT 1;\n  \\! whoami\n",
        "SELECT 1;\n  system calc.exe\n",
        "SELECT 1;\n  source /etc/passwd\n",
    ],
)
def test_backup_sql_validator_blocks_bypass_vectors(tmp_path, payload):
    sql_file = tmp_path / "malicious.sql"
    sql_file.write_text(f"-- MySQL dump\nCREATE TABLE t(id INT);\n{payload}\n", encoding="utf-8")
    with pytest.raises(ValueError):
        _scan_sql_dump_safety(str(sql_file))


def test_spreadsheet_cell_sanitization_and_telegram_redaction(monkeypatch):
    assert sanitize_spreadsheet_cell("  =CMD|' /C calc'!A0").startswith("'")
    assert sanitize_spreadsheet_cell("\t+1+1").startswith("'")
    assert sanitize_spreadsheet_cell("-12345.50") == "-12345.50"
    assert sanitize_spreadsheet_cell("-inf").startswith("'")
    assert sanitize_spreadsheet_cell("inf") == "inf"

    import desktop.telegram_notifier as tn

    # Redact bare bot token (without 'bot' prefix)
    raw = "Error calling token 123456789:AAH_SecretTokenPayload1234567890"
    redacted = tn.redact_telegram_token(raw)
    assert "AAH_SecretTokenPayload" not in redacted
    assert "123456789" not in redacted
    assert "***" in redacted

    # Activation notification masks license key
    captured = []
    monkeypatch.setattr(tn, "send_telegram_broadcast", lambda msg, **kw: captured.append(msg))
    tn.send_activation_notification("Toko Uji", "HWID-1234", "PC-KASIR", "LIC-SECRET-9876-WXYZ")
    assert len(captured) == 1
    assert "LIC-SECRET-9876" not in captured[0]
    assert "****-WXYZ" in captured[0]


# =============================================================================
# 2. AUTH & RBAC HARDENING (VERIFY-ADMIN, VERIFY-SUPERVISOR, MUST_CHANGE_PWD)
# =============================================================================
def test_auth_verify_admin_supervisor_and_must_change_password():
    client = TestClient(app)
    tag = uuid.uuid4().hex[:6]

    with SessionLocal() as db:
        store1 = db.query(WarehouseStore).order_by(WarehouseStore.id.asc()).first()
        assert store1 is not None
        store2 = WarehouseStore(code=f"ST2-{tag}", name=f"Cabang Uji {tag}", is_active=True)
        db.add(store2)
        db.flush()

        role_non_admin = Role(
            name=f"DbResetNonAdmin-{tag}",
            permissions=json.dumps(["settings_database_reset", "pos"]),
        )
        role_sup = Role(name=f"SupervisorTest-{tag}", permissions=json.dumps(["pos", "pos_void"]))
        db.add_all([role_non_admin, role_sup])
        db.flush()

        u_non_admin = User(
            username=f"nonadm_{tag}",
            password_hash=get_password_hash("Pass12345"),
            full_name="Non Admin Reset",
            role_id=role_non_admin.id,
            warehouse_store_id=store1.id,
            is_active=True,
        )
        u_sup_other_store = User(
            username=f"sup2_{tag}",
            password_hash=get_password_hash("SupPass123"),
            full_name="Supervisor Cabang 2",
            role_id=role_sup.id,
            warehouse_store_id=store2.id,
            is_active=True,
        )
        u_must_change = User(
            username=f"mustchg_{tag}",
            password_hash=get_password_hash("TempPass123"),
            full_name="Must Change User",
            role_id=role_sup.id,
            warehouse_store_id=store1.id,
            is_active=True,
            must_change_password=True,
        )
        db.add_all([u_non_admin, u_sup_other_store, u_must_change])
        db.commit()

        h_non_admin = _auth_header(u_non_admin)
        h_must_change = _auth_header(u_must_change)
        non_admin_id = u_non_admin.id
        sup_id = u_sup_other_store.id
        must_id = u_must_change.id
        role_ids = [role_non_admin.id, role_sup.id]
        store2_id = store2.id

    try:
        # 1. verify-admin menolak role non-Admin meski punya permission settings_database_reset
        r_va = client.post("/api/auth/verify-admin", headers=h_non_admin, json={"password": "Pass12345"})
        assert r_va.status_code == 403

        # 2. verify-supervisor: password salah -> 401 (bukan 403 enumerasi)
        r_vs_bad = client.post(
            "/api/auth/verify-supervisor",
            headers=h_non_admin,
            json={"username": f"sup2_{tag}", "password": "WrongPassword!"},
        )
        assert r_vs_bad.status_code == 401

        # 3. verify-supervisor: password benar tapi beda cabang -> 403
        r_vs_cross = client.post(
            "/api/auth/verify-supervisor",
            headers=h_non_admin,
            json={"username": f"sup2_{tag}", "password": "SupPass123"},
        )
        assert r_vs_cross.status_code == 403

        # 4. user must_change_password=True diblok 403 di endpoint biasa & diabaikan (None) di get_current_user_optional
        r_mc = client.get("/api/stores", headers=h_must_change)
        assert r_mc.status_code == 403
        from app.auth import get_current_user_optional
        with SessionLocal() as db:
            tok_mc = h_must_change["Authorization"].split(" ", 1)[1]
            assert get_current_user_optional(token=tok_mc, db=db) is None
    finally:
        with SessionLocal() as db:
            db.query(User).filter(User.id.in_([non_admin_id, sup_id, must_id])).delete(synchronize_session=False)
            db.query(Role).filter(Role.id.in_(role_ids)).delete(synchronize_session=False)
            db.query(WarehouseStore).filter(WarehouseStore.id == store2_id).delete(synchronize_session=False)
            db.commit()


# =============================================================================
# 3. MOVING AVERAGE SAVEPOINT ISOLATION
# =============================================================================
def test_moving_average_savepoint_does_not_corrupt_outer_tx():
    from app.services.moving_average_service import get_or_create_avg_cost

    tag = uuid.uuid4().hex[:6]
    with SessionLocal() as db:
        store = db.query(WarehouseStore).order_by(WarehouseStore.id.asc()).first()
        cat = db.query(Category).first()
        prod = Product(
            code=f"AVG-{tag}",
            sku=f"SKU-AVG-{tag}",
            barcode=f"899AVG{tag}",
            name=f"Produk Avg {tag}",
            category_id=cat.id if cat else None,
            unit="PCS",
            buy_price=Decimal("10000.00"),
            sell_price=Decimal("15000.00"),
            is_active=True,
        )
        db.add(prod)
        db.commit()
        pid = prod.id
        sid = store.id

    try:
        with SessionLocal() as db:
            pac1 = get_or_create_avg_cost(db, sid, pid)
            assert pac1 is not None
            pac2 = get_or_create_avg_cost(db, sid, pid)
            assert pac2.id == pac1.id
            db.commit()
    finally:
        with SessionLocal() as db:
            db.query(ProductAvgCost).filter(ProductAvgCost.product_id == pid).delete()
            db.query(Product).filter(Product.id == pid).delete()
            db.commit()


# =============================================================================
# 4. KKSO 2-PHASE INTEGRITY & SPARSE STOCK HISTORICAL GUARD
# =============================================================================
def test_sparse_stock_fallback_returns_empty_for_past_date():
    from app.routers.inventory_router import _fallback_sparse_stock_rows

    with SessionLocal() as db:
        store = db.query(WarehouseStore).order_by(WarehouseStore.id.asc()).first()
        past_date = date(2000, 1, 1)
        assert _fallback_sparse_stock_rows(db, store.id, as_of_date=past_date) == []


def test_kkso_two_phase_zero_requires_auth_and_preserves_warehouse_flag():
    client = TestClient(app)
    tag = uuid.uuid4().hex[:6]

    with SessionLocal() as db:
        store = db.query(WarehouseStore).order_by(WarehouseStore.id.asc()).first()
        admin = db.query(User).filter(User.username == "admin").first()
        cat = db.query(Category).first()
        headers = _auth_header(admin)
        prod = Product(
            code=f"KKSO-{tag}",
            sku=f"SKU-KKSO-{tag}",
            barcode=f"899KK{tag}",
            name=f"Produk KKSO {tag}",
            category_id=cat.id if cat else None,
            unit="PCS",
            buy_price=Decimal("5000.00"),
            sell_price=Decimal("8000.00"),
            is_active=True,
        )
        db.add(prod)
        db.flush()
        db.add(ProductStock(warehouse_store_id=store.id, product_id=prod.id, stock_qty=Decimal("10.000")))
        db.commit()
        sid = store.id
        pid = prod.id

    session_id = None
    try:
        r_start = client.post(
            "/api/inventory/opname/start",
            headers=headers,
            json={"store_id": sid, "scope_type": "PARTIAL", "product_ids": [pid], "notes": "Uji 2-phase"},
        )
        assert r_start.status_code == 200, r_start.text
        data = r_start.json()
        session_id = data["id"]
        token = data["session_token"]

        # 1. Token-only (tanpa JWT user) ditolak 403 saat meminta mode="zero"
        r_unauth_zero = client.post(
            f"/api/inventory/opname/{session_id}/complete-warehouse",
            headers={"X-Opname-Token": token},
            json={"uncounted_mode": "zero"},
        )
        assert r_unauth_zero.status_code in (401, 403)

        # 2. GET /opname/{id} dengan token-only menyembunyikan system stock & buy_price
        r_blind = client.get(
            f"/api/inventory/opname/{session_id}",
            headers={"X-Opname-Token": token},
        )
        assert r_blind.status_code == 200
        item0 = r_blind.json()["items"][0]
        assert item0["captured_system_stock"] is None
        assert item0["buy_price"] in (None, 0.0)

        # 3. Selesaikan warehouse dengan leave_uncounted (is_warehouse_counted tetap False),
        #    lalu selesaikan display dengan mode="zero" -> is_warehouse_counted TIDAK boleh berubah jadi True!
        r_wh = client.post(
            f"/api/inventory/opname/{session_id}/complete-warehouse",
            headers=headers,
            json={"uncounted_mode": "leave_uncounted"},
        )
        assert r_wh.status_code == 200, r_wh.text

        r_disp = client.post(
            f"/api/inventory/opname/{session_id}/complete-display",
            headers=headers,
            json={"uncounted_mode": "zero"},
        )
        assert r_disp.status_code == 200, r_disp.text

        r_detail = client.get(f"/api/inventory/opname/{session_id}", headers=headers)
        assert r_detail.status_code == 200
        it_after = r_detail.json()["items"][0]
        assert it_after["is_display_counted"] is True
        assert it_after["is_warehouse_counted"] is False
    finally:
        if session_id:
            client.post(f"/api/inventory/opname/{session_id}/cancel", headers=headers)
        with SessionLocal() as db:
            if session_id:
                db.query(StockOpnameItem).filter(StockOpnameItem.session_id == session_id).delete()
                db.query(StockOpnameSession).filter(StockOpnameSession.id == session_id).delete()
            db.query(ProductStock).filter(ProductStock.product_id == pid).delete()
            db.query(Product).filter(Product.id == pid).delete()
            db.commit()


# =============================================================================
# 5. OWNER INSIGHTS: RETURN COGS DEDUCTION & STOCK_OPNAME SHRINKAGE (qty < 0)
# =============================================================================
def test_owner_insights_return_cogs_and_opname_shrinkage():
    from app.services.owner_insights_service import _period_sales_and_cogs, compute_cost_efficiency

    tag = uuid.uuid4().hex[:6]
    today = get_today_wib()
    now_dt = get_now_wib_naive()
    start_dt = datetime_start = get_now_wib_naive().replace(hour=0, minute=0, second=0, microsecond=0)
    end_dt = start_dt + timedelta(days=1)

    with SessionLocal() as db:
        store = WarehouseStore(code=f"OI-ST-{tag}", name=f"Toko Insights {tag}", is_active=True)
        db.add(store)
        db.flush()
        admin = db.query(User).filter(User.username == "admin").first()
        cat = db.query(Category).first()
        prod = Product(
            code=f"OI-{tag}",
            sku=f"SKU-OI-{tag}",
            barcode=f"899OI{tag}",
            name=f"Produk Insights {tag}",
            category_id=cat.id if cat else None,
            unit="PCS",
            buy_price=Decimal("10000.00"),
            sell_price=Decimal("20000.00"),
            is_active=True,
        )
        db.add(prod)
        db.flush()
        shift = None
        trx = None
        td = None
        sret = None
        mv = None

        try:
            baseline = _period_sales_and_cogs(db, start_dt, end_dt, store.id, include_cogs=True)
            base_eff = compute_cost_efficiency(db, store.id, today, today, show_cost=True)

            shift = ShiftLog(
                shift_number=f"SH-OI-{tag}",
                store_id=store.id,
                user_id=admin.id,
                register_no="POS-OI",
                initial_cash_float=Decimal("100000.00"),
                status=ShiftStatusEnum.OPEN,
                start_time=now_dt,
            )
            db.add(shift)
            db.flush()

            trx = Transaction(
                transaction_no=f"TRX-OI-{tag}",
                shift_id=shift.id,
                store_id=store.id,
                user_id=admin.id,
                subtotal=Decimal("40000.00"),
                discount_promo=Decimal("0.00"),
                tax=Decimal("0.00"),
                dpp=Decimal("40000.00"),
                grand_total=Decimal("40000.00"),
                payment_method=PaymentMethodEnum.CASH,
                pay_amount=Decimal("40000.00"),
                change_amount=Decimal("0.00"),
                created_at=now_dt,
            )
            db.add(trx)
            db.flush()
            td = TransactionDetail(
                transaction_id=trx.id,
                product_id=prod.id,
                qty=Decimal("2.000"),
                sell_price=Decimal("20000.00"),
                subtotal=Decimal("40000.00"),
                line_cost=Decimal("20000.00"),
            )
            db.add(td)
            db.flush()

            sret = SalesReturn(
                return_no=f"RET-OI-{tag}",
                store_id=store.id,
                transaction_id=trx.id,
                shift_id=shift.id,
                user_id=admin.id,
                return_date=today,
                total_amount=Decimal("20000.00"),
                refund_method="CASH",
                reason="Uji COGS retur",
                created_at=now_dt,
            )
            db.add(sret)
            db.flush()
            db.add(
                SalesReturnDetail(
                    return_id=sret.id,
                    product_id=prod.id,
                    return_qty=Decimal("1.000"),
                    sell_price=Decimal("20000.00"),
                    subtotal=Decimal("20000.00"),
                    unit_cost=Decimal("10000.0000"),
                    line_cost=Decimal("10000.00"),
                )
            )

            # Negative STOCK_OPNAME shrinkage movement (-3 pcs @ 10,000 = 30,000)
            mv = StockMovement(
                movement_no=f"MV-OI-{tag}",
                from_store_id=store.id,
                product_id=prod.id,
                movement_type=MovementTypeEnum.STOCK_OPNAME,
                qty=Decimal("-3.000"),
                unit_cost=Decimal("10000.0000"),
                reference_no=f"SO-OI-{tag}",
                created_by=admin.id,
                created_at=now_dt,
            )
            db.add(mv)
            db.commit()

            after = _period_sales_and_cogs(db, start_dt, end_dt, store.id, include_cogs=True)
            after_eff = compute_cost_efficiency(db, store.id, today, today, show_cost=True)

            # Delta COGS harus +10,000 (20,000 dijual - 10,000 diretur), bukan +20,000
            assert round(after["total_cogs"] - baseline["total_cogs"], 2) == 10000.0
            # Shrinkage harus naik +30,000 dari STOCK_OPNAME qty < 0
            assert round(after_eff["summary"]["shrinkage_value"] - base_eff["summary"]["shrinkage_value"], 2) == 30000.0
        finally:
            if mv is not None:
                db.query(StockMovement).filter(StockMovement.id == mv.id).delete()
            if sret is not None:
                db.query(SalesReturnDetail).filter(SalesReturnDetail.return_id == sret.id).delete()
                db.query(SalesReturn).filter(SalesReturn.id == sret.id).delete()
            if td is not None:
                db.query(TransactionDetail).filter(TransactionDetail.id == td.id).delete()
            if trx is not None:
                db.query(Transaction).filter(Transaction.id == trx.id).delete()
            if shift is not None:
                db.query(ShiftLog).filter(ShiftLog.id == shift.id).delete()
            db.query(Product).filter(Product.id == prod.id).delete()
            db.query(WarehouseStore).filter(WarehouseStore.id == store.id).delete()
            db.commit()


# =============================================================================
# 6. DESKTOP A11Y, FOCUS, MODAL, OWNER INSIGHTS & THERMAL PRINTER
# =============================================================================
@pytest.fixture(scope="module")
def tk_root():
    try:
        root = tk.Tk()
        root.withdraw()
        yield root
        try:
            root.destroy()
        except Exception:
            pass
    except tk.TclError:
        pytest.skip("Headless environment tanpa display GUI")


def test_desktop_focus_ctkentry_uibutton_and_standard_modal(tk_root):
    import customtkinter as ctk
    from desktop.styles import attach_focus_lifecycle, set_entry_state
    from desktop.design_system import DSFilterEntry
    from desktop.views.button_helper import create_tab_button, TAB_ACTIVE_BG
    from desktop.views.modal_helper import StandardModal

    # 1. CTkEntry & DSFilterEntry tidak crash pada set_entry_state/attach_focus_lifecycle
    ctk_ent = ctk.CTkEntry(tk_root)
    attach_focus_lifecycle(ctk_ent)
    set_entry_state(ctk_ent, "error")
    set_entry_state(ctk_ent, "normal")
    ctk_ent.destroy()

    ds_ent = DSFilterEntry(tk_root, placeholder="Cari...")
    attach_focus_lifecycle(ds_ent)
    set_entry_state(ds_ent, "error")
    assert ds_ent.cget("style") == "Error.TEntry"
    set_entry_state(ds_ent, "normal")
    ds_ent.destroy()

    # 2. UIButton.configure(bg=...) & tab button tidak clobber _normal_bg saat hover
    tab_btn = create_tab_button(tk_root, text="Tab 1", is_active=True)
    assert tab_btn._normal_bg == TAB_ACTIVE_BG
    tab_btn._on_enter()
    tab_btn._on_leave()
    assert tab_btn.cget("bg") == TAB_ACTIVE_BG
    tab_btn.destroy()

    # 3. StandardModal mendaftarkan WM_DELETE_WINDOW & memanggil _finalize_modal_a11y
    closed = []
    modal = StandardModal(tk_root, title="Uji A11y Modal", width=360, height=220)
    orig_close = modal.close_modal
    modal.close_modal = lambda: (closed.append(True), orig_close())
    assert modal.protocol("WM_DELETE_WINDOW") != ""
    modal.close_modal()
    assert closed == [True]


def test_owner_insights_open_promo_calls_switch_to_tab(tk_root):
    from desktop.views.report_owner_insights_view import ReportOwnerInsightsView

    fake_app = MagicMock()
    fake_app.switch_to_tab = MagicMock()
    fake_app.has_permission = MagicMock(return_value=True)
    view = ReportOwnerInsightsView.__new__(ReportOwnerInsightsView)
    view.main_app = fake_app
    view._open_promo_module()
    fake_app.switch_to_tab.assert_called_once_with("master_promos")


def test_thermal_printer_none_price_and_negative_offset_x_pitch(monkeypatch):
    import desktop.thermal_printer as tp

    captured = []
    monkeypatch.setattr(tp, "send_raw_to_printer", lambda p, d, doc_name="": (captured.append(d), (True, "OK"))[1])

    # 1. sell_price=None aman di ESC/POS & TSPL
    ok_esc, _ = tp.print_barcode_labels_to_printer(
        expanded_products=[{"id": 1, "name": "Curah Tanpa Harga", "barcode": "8990001", "sell_price": None}],
        printer_name="POS-58 Receipt",
        mode="Thermal Roll",
    )
    assert ok_esc is True

    # 2. Negative offset_x_mm ekstrem tetap menjaga pitch antar 3 kolom seragam (280 dots)
    captured.clear()
    prods = [
        {"id": 1, "name": "Item A", "barcode": "8990001", "sell_price": 5000},
        {"id": 2, "name": "Item B", "barcode": "8990002", "sell_price": 5000},
        {"id": 3, "name": "Item C", "barcode": "8990003", "sell_price": 5000},
    ]
    ok_tspl, _ = tp.print_barcode_labels_to_printer(
        expanded_products=prods,
        printer_name="TSC Label Printer",
        mode="Label Roll 33x15 mm (3 Line / Kolom)",
        calibration={"col_gap_mm": 2.0, "row_gap_mm": 2.0, "offset_x_mm": -15.0, "offset_y_mm": 0.0},
    )
    assert ok_tspl is True
    tspl = captured[-1].decode("ascii", errors="replace")
    assert not re.search(r"(?:TEXT|BARCODE)\s+-\d+", tspl)
    bc_xs = [int(x) for x in re.findall(r"BARCODE (\d+),", tspl)]
    assert len(bc_xs) == 3
    assert bc_xs[1] - bc_xs[0] == 280
    assert bc_xs[2] - bc_xs[1] == 280


def test_uibutton_init_custom_bg_preserves_hover_contrast(tk_root):
    """UIButton dengan custom bg+activebackground tidak boleh jatuh ke hover dark teal milik variant primary."""
    from desktop.styles import BG_WARNING_CONTAINER, BG_WARNING_LIGHT, COLOR_WARNING
    from desktop.views.button_helper import UIButton

    btn = UIButton(
        tk_root,
        text="Siaga [Ctrl+L]",
        bg=BG_WARNING_CONTAINER,
        fg=COLOR_WARNING,
        activebackground=BG_WARNING_LIGHT,
        activeforeground=COLOR_WARNING,
    )
    assert btn._hover_bg == BG_WARNING_LIGHT
    btn._on_enter()
    assert btn.cget("bg") == BG_WARNING_LIGHT
    btn._on_leave()
    assert btn.cget("bg") == BG_WARNING_CONTAINER
    btn.destroy()


def test_mobile_opname_add_item_masks_cost_and_system_stock():
    """POST /api/inventory/opname/{id}/add-item dengan QR token anonim harus menyembunyikan HPP & stok sistem."""
    client = TestClient(app)
    tag = uuid.uuid4().hex[:6]
    with SessionLocal() as db:
        store = db.query(WarehouseStore).first()
        admin = db.query(User).join(Role).filter(Role.name == "Admin").first()
        cat = db.query(Category).first()
        prod = Product(
            code=f"MA-{tag}",
            sku=f"SKU-MA-{tag}",
            barcode=f"89977{tag}",
            name=f"Produk Blind Count {tag}",
            category_id=cat.id if cat else None,
            unit="PCS",
            buy_price=Decimal("12500.00"),
            sell_price=Decimal("18000.00"),
            is_active=True,
        )
        db.add(prod)
        db.flush()
        db.add(ProductStock(product_id=prod.id, warehouse_store_id=store.id, stock_qty=Decimal("25.000")))
        sess = StockOpnameSession(
            opname_no=f"SO-ADD-{tag}",
            store_id=store.id,
            status="IN_PROGRESS",
            session_token=f"tok_{uuid.uuid4().hex}",
            created_by=admin.id,
            created_at=get_now_wib_naive(),
        )
        db.add(sess)
        db.commit()
        sid, tok, bc, pid = sess.id, sess.session_token, prod.barcode, prod.id

    try:
        res = client.post(
            f"/api/inventory/opname/{sid}/add-item?barcode_or_sku={bc}",
            headers={"X-Opname-Token": tok},
        )
        assert res.status_code == 200, res.text
        item = res.json()["item"]
        assert item["buy_price"] == 0.0
        assert item["captured_system_stock"] is None
        assert item["adjusted_system_stock"] is None
        assert item["difference_qty"] is None
    finally:
        with SessionLocal() as db:
            db.query(StockOpnameItem).filter(StockOpnameItem.session_id == sid).delete()
            db.query(StockOpnameSession).filter(StockOpnameSession.id == sid).delete()
            db.query(ProductStock).filter(ProductStock.product_id == pid).delete()
            db.query(Product).filter(Product.id == pid).delete()
            db.commit()


def test_asset_opname_detail_hides_ended_token_and_rate_limits():
    """GET /fixed-assets/opname/{id} tidak boleh kirim token jika sesi selesai, dan brute-force token dibatasi 429."""
    from app.models import AssetOpnameStatusEnum, FixedAssetOpnameSession
    from app.routers import accounting_router as ar

    client = TestClient(app)
    tag = uuid.uuid4().hex[:6]
    with SessionLocal() as db:
        store = db.query(WarehouseStore).first()
        admin = db.query(User).join(Role).filter(Role.name == "Admin").first()
        admin_hdr = _auth_header(admin)
        sess_active = FixedAssetOpnameSession(
            opname_no=f"AOP-ACT-{tag}",
            store_id=store.id,
            status=AssetOpnameStatusEnum.IN_PROGRESS,
            session_token=f"act_{uuid.uuid4().hex}",
            created_by=admin.id,
            created_at=get_now_wib_naive(),
        )
        sess_done = FixedAssetOpnameSession(
            opname_no=f"AOP-END-{tag}",
            store_id=store.id,
            status=AssetOpnameStatusEnum.FINALIZED,
            session_token=f"end_{uuid.uuid4().hex}",
            created_by=admin.id,
            created_at=get_now_wib_naive(),
        )
        db.add_all([sess_active, sess_done])
        db.commit()
        act_id, done_id = sess_active.id, sess_done.id

    try:
        r_act = client.get(f"/api/accounting/fixed-assets/opname/{act_id}", headers=admin_hdr)
        assert r_act.status_code == 200
        assert r_act.json()["session"].get("session_token") is not None

        r_done = client.get(f"/api/accounting/fixed-assets/opname/{done_id}", headers=admin_hdr)
        assert r_done.status_code == 200
        assert "session_token" not in r_done.json()["session"]

        ar._clear_asset_token_failures(f"sess:{act_id}")
        statuses = [
            client.get(
                f"/api/accounting/fixed-assets/opname/{act_id}",
                headers={"X-Opname-Token": f"wrong-{i}"},
            ).status_code
            for i in range(11)
        ]
        assert statuses[:10] == [403] * 10
        assert statuses[10] == 429
    finally:
        ar._clear_asset_token_failures(f"sess:{act_id}")
        with SessionLocal() as db:
            db.query(FixedAssetOpnameSession).filter(FixedAssetOpnameSession.id.in_([act_id, done_id])).delete(synchronize_session=False)
            db.commit()


def test_purchase_return_persists_ap_deduction_for_gl_recalc():
    """post_from_purchase_return membaca ret.ap_deduction_amount saat ap_deduction=None (rekalkulasi GL)."""
    from app.models import (
        GoodsReceipt,
        JournalEntry,
        JournalLine,
        JournalSourceTypeEnum,
        PaymentTermEnum,
        PurchaseOrder,
        PurchaseReturn,
        Supplier,
    )
    from app.services.journal_service import post_from_purchase_return

    tag = uuid.uuid4().hex[:6]
    with SessionLocal() as db:
        store = db.query(WarehouseStore).first()
        admin = db.query(User).join(Role).filter(Role.name == "Admin").first()
        sup = db.query(Supplier).first()
        if not sup:
            sup = Supplier(code=f"SUP-{tag}", name=f"Supplier {tag}")
            db.add(sup)
            db.flush()
        po = PurchaseOrder(
            po_no=f"PO-AP-{tag}",
            store_id=store.id,
            supplier_id=sup.id,
            user_id=admin.id,
            payment_term=PaymentTermEnum.TEMPO,
            grand_total=Decimal("100000.00"),
        )
        db.add(po)
        db.flush()
        gr = GoodsReceipt(
            receipt_no=f"GR-AP-{tag}",
            po_id=po.id,
            store_id=store.id,
            supplier_id=sup.id,
            user_id=admin.id,
            receipt_date=get_today_wib(),
            total_amount=Decimal("100000.00"),
        )
        db.add(gr)
        db.flush()
        pr = PurchaseReturn(
            return_no=f"RET-AP-{tag}",
            receipt_id=gr.id,
            po_id=po.id,
            store_id=store.id,
            supplier_id=sup.id,
            user_id=admin.id,
            return_date=get_today_wib(),
            total_amount=Decimal("60000.00"),
            tax_amount=Decimal("0.00"),
            ap_deduction_amount=Decimal("20000.00"),
        )
        db.add(pr)
        db.flush()

        # Simulasi GL rebuild: panggil tanpa argumen ap_deduction eksplisit
        je = post_from_purchase_return(db=db, ret=pr, user_id=admin.id, allow_locked_period=True)
        assert je is not None
        by_acc = {ln.account.code: (Decimal(str(ln.debit)), Decimal(str(ln.credit))) for ln in je.lines}
        assert by_acc["2101"] == (Decimal("20000.00"), Decimal("0.00"))
        assert by_acc["1101"] == (Decimal("40000.00"), Decimal("0.00"))
        assert by_acc["1301"] == (Decimal("0.00"), Decimal("60000.00"))
        db.rollback()


def test_audit_log_recorded_for_manual_journal_and_telegram_config():
    """Jurnal manual & perubahan konfigurasi Telegram tercatat pada tabel AuditLog."""
    from app.models import AuditLog, JournalEntry

    client = TestClient(app)
    tag = uuid.uuid4().hex[:6]
    with SessionLocal() as db:
        store = db.query(WarehouseStore).first()
        admin = db.query(User).join(Role).filter(Role.name == "Admin").first()
        admin_hdr = _auth_header(admin)
        sid = store.id

    r_jm = client.post(
        "/api/financial/journal",
        headers=admin_hdr,
        json={
            "store_id": sid,
            "entry_date": get_today_wib().isoformat(),
            "description": f"Penyesuaian Audit {tag}",
            "lines": [
                {"account_code": "1101", "debit": 10000, "credit": 0},
                {"account_code": "4201", "debit": 0, "credit": 10000},
            ],
        },
    )
    assert r_jm.status_code == 200, r_jm.text
    je_id = r_jm.json()["id"]

    r_tg = client.put(
        "/api/settings/telegram/config",
        headers=admin_hdr,
        json={"is_enabled": False, "clear_token": False},
    )
    assert r_tg.status_code == 200, r_tg.text

    with SessionLocal() as db:
        jm_log = db.query(AuditLog).filter(
            AuditLog.action == "MANUAL_JOURNAL_CREATE",
            AuditLog.entity_id == str(je_id),
        ).first()
        tg_log = db.query(AuditLog).filter(AuditLog.action == "TELEGRAM_CONFIG_UPDATE").order_by(AuditLog.id.desc()).first()
        assert jm_log is not None
        assert tg_log is not None

        # Cleanup
        db.query(AuditLog).filter(AuditLog.id.in_([jm_log.id, tg_log.id])).delete(synchronize_session=False)
        db.query(JournalEntry).filter(JournalEntry.id == je_id).delete()
        db.commit()


# =============================================================================
# 7. SECOND-WAVE AUDIT FIXES (GL, e-FAKTUR, IP RATE-LIMIT, SYNC, AUDIT, UI)
# =============================================================================
def test_gl_period_lock_fail_closed_and_source_ref_truncation():
    """is_period_locked wajib fail-closed pada error DB umum, dan source_ref pembalik tidak boleh >60 char."""
    from sqlalchemy.exc import OperationalError
    from app.models import JournalEntry, JournalSourceTypeEnum
    from app.services.journal_service import is_period_locked, post_entry

    # 1. Fail-closed untuk OperationalError non-missing-table
    today = get_today_wib()
    bad_db = MagicMock()
    bad_db.query.side_effect = OperationalError("SELECT 1", {}, Exception("2013 Lost connection"))
    with pytest.raises(OperationalError):
        is_period_locked(bad_db, 1, today.year, today.month)

    # 2. Tetap aman (False) hanya bila tabel monthly_closings belum ada (1146)
    missing_tbl_db = MagicMock()
    missing_tbl_db.query.side_effect = OperationalError(
        "SELECT 1", {}, Exception("1146 Table 'monthly_closings' doesn't exist")
    )
    assert is_period_locked(missing_tbl_db, 1, today.year, today.month) is False

    # 3. source_ref panjang (58 char) saat rebuild menghasilkan reversal source_ref <= 60 char
    long_ref = "LONGREF-" + ("X" * 50)
    with SessionLocal() as db:
        store = db.query(WarehouseStore).first()
        admin = db.query(User).join(Role).filter(Role.name == "Admin").first()
        lines = [
            {"account_code": "1101", "debit": Decimal("5000.00"), "credit": Decimal("0.00")},
            {"account_code": "4201", "debit": Decimal("0.00"), "credit": Decimal("5000.00")},
        ]
        je1 = post_entry(
            db=db, store_id=store.id, entry_date=get_today_wib(),
            source_type=JournalSourceTypeEnum.MANUAL_ADJUSTMENT, source_ref=long_ref,
            description="Uji trunc 1", lines=lines, created_by=admin.id,
            rebuild_if_exists=True, allow_locked_period=True,
        )
        je2 = post_entry(
            db=db, store_id=store.id, entry_date=get_today_wib(),
            source_type=JournalSourceTypeEnum.MANUAL_ADJUSTMENT, source_ref=long_ref,
            description="Uji trunc 2", lines=lines, created_by=admin.id,
            rebuild_if_exists=True, allow_locked_period=True,
        )
        rev = db.query(JournalEntry).filter(
            JournalEntry.store_id == store.id,
            JournalEntry.source_ref.like(f"%-REV-{je1.id}"),
        ).first()
        assert je2 is not None and rev is not None
        assert len(rev.source_ref) <= 60
        db.rollback()


def test_efaktur_csv_sanitizes_leading_space_and_neg_inf():
    """Endpoint /api/accounting/efaktur/export-csv mensterilkan formula berspasi depan dan -inf."""
    from app.models import Customer

    client = TestClient(app)
    tag = uuid.uuid4().hex[:6]
    today_iso = get_today_wib().isoformat()
    now_dt = get_now_wib_naive()

    with SessionLocal() as db:
        store = db.query(WarehouseStore).first()
        admin = db.query(User).join(Role).filter(Role.name == "Admin").first()
        cat = db.query(Category).first()
        admin_hdr = _auth_header(admin)
        cust = Customer(
            code=f"EFK-{tag}",
            name="  =CMD|' /C calc'!A0",
            phone=f"0813{uuid.uuid4().int % 10000000:07d}",
        )
        prod = Product(
            code=f"PEF-{tag}",
            sku=f"SKU-EFK-{tag}",
            barcode=f"899EF{tag}",
            name="-inf",
            category_id=cat.id if cat else None,
            unit="PCS",
            buy_price=Decimal("5000.00"),
            sell_price=Decimal("11100.00"),
            is_active=True,
        )
        shift = ShiftLog(
            shift_number=f"SH-EFK-{tag}",
            store_id=store.id,
            user_id=admin.id,
            register_no="POS-EFK",
            initial_cash_float=Decimal("100000.00"),
            status=ShiftStatusEnum.OPEN,
            start_time=now_dt,
        )
        db.add_all([cust, prod, shift])
        db.flush()
        trx = Transaction(
            transaction_no=f"TRX-EFK-{tag}",
            shift_id=shift.id,
            store_id=store.id,
            user_id=admin.id,
            customer_id=cust.id,
            subtotal=Decimal("11100.00"),
            discount_promo=Decimal("0.00"),
            dpp=Decimal("10000.00"),
            tax=Decimal("1100.00"),
            grand_total=Decimal("11100.00"),
            payment_method=PaymentMethodEnum.CASH,
            pay_amount=Decimal("11100.00"),
            change_amount=Decimal("0.00"),
            created_at=now_dt,
        )
        db.add(trx)
        db.flush()
        td = TransactionDetail(
            transaction_id=trx.id,
            product_id=prod.id,
            qty=Decimal("1.000"),
            sell_price=Decimal("11100.00"),
            subtotal=Decimal("11100.00"),
            is_taxable=True,
            tax_base=Decimal("10000.00"),
            tax_amount=Decimal("1100.00"),
        )
        db.add(td)
        db.commit()
        sid, shid, cid, pid, tid, tdid = store.id, shift.id, cust.id, prod.id, trx.id, td.id

    try:
        r = client.get(
            f"/api/accounting/efaktur/export-csv?store_id={sid}&start_date={today_iso}&end_date={today_iso}&doc_type=keluaran&format=json",
            headers=admin_hdr,
        )
        assert r.status_code == 200, r.text
        csv_body = r.json()["csv_content"]
        assert "'  =CMD|" in csv_body
        assert "'-inf" in csv_body
    finally:
        with SessionLocal() as db:
            db.query(TransactionDetail).filter(TransactionDetail.id == tdid).delete()
            db.query(Transaction).filter(Transaction.id == tid).delete()
            db.query(ShiftLog).filter(ShiftLog.id == shid).delete()
            db.query(Product).filter(Product.id == pid).delete()
            db.query(Customer).filter(Customer.id == cid).delete()
            db.commit()


def test_opname_rate_limit_is_ip_scoped_for_kkso_and_asset():
    """Rate limit token opname terisolasi per IP perangkat agar 1 perangkat salah tidak memblokir HP LAN lain."""
    from fastapi import HTTPException
    from app.auth import (
        check_opname_token_rate_limit,
        clear_opname_token_failures,
        record_opname_token_failure,
    )

    scope = f"kkso:{uuid.uuid4().hex[:8]}"
    ip_bad = "192.168.1.50"
    ip_good = "192.168.1.51"
    try:
        for _ in range(10):
            record_opname_token_failure(scope, ip_bad)

        with pytest.raises(HTTPException) as exc:
            check_opname_token_rate_limit(scope, ip_bad, label="KKSO")
        assert exc.value.status_code == 429

        # Perangkat lain di sesi yang sama tetap boleh lewat
        check_opname_token_rate_limit(scope, ip_good, label="KKSO")
    finally:
        clear_opname_token_failures(scope)


def test_sync_rejects_transfer_and_negative_payment():
    """process_incoming_client_sync menolak metode TRANSFER dan nominal pembayaran negatif."""
    from app.sync_service import process_incoming_client_sync

    tag = uuid.uuid4().hex[:6]
    with SessionLocal() as db:
        store = db.query(WarehouseStore).first()
        admin = db.query(User).join(Role).filter(Role.name == "Admin").first()
        cat = db.query(Category).first()
        prod = Product(
            code=f"SYN-{tag}",
            sku=f"SKU-SYN-{tag}",
            barcode=f"899SYN{tag}",
            name=f"Produk Sync {tag}",
            category_id=cat.id if cat else None,
            unit="PCS",
            buy_price=Decimal("5000.00"),
            sell_price=Decimal("10000.00"),
            is_active=True,
        )
        shift = ShiftLog(
            shift_number=f"SH-SYN-{tag}",
            store_id=store.id,
            user_id=admin.id,
            register_no="POS-SYN",
            initial_cash_float=Decimal("100000.00"),
            status=ShiftStatusEnum.OPEN,
            start_time=get_now_wib_naive(),
        )
        db.add_all([prod, shift])
        db.commit()
        sid, shid, pid, uid = store.id, shift.id, prod.id, admin.id

    try:
        base_trx = {
            "transaction_no": f"OFF-BAD-{tag}",
            "shift_id": shid,
            "store_id": sid,
            "user_id": uid,
            "created_at": get_now_wib_naive().isoformat(),
            "subtotal": 10000,
            "discount_promo": 0,
            "tax": 0,
            "grand_total": 10000,
            "payment_method": "CASH",
            "pay_amount": 10000,
            "change_amount": 0,
            "details": [{"product_id": pid, "qty": 1, "sell_price": 10000, "subtotal": 10000}],
            "payments": [{"payment_method": "TRANSFER", "amount": 10000, "pay_amount": 10000}],
        }
        res_transfer = process_incoming_client_sync({"transactions": [base_trx]})
        assert res_transfer["success"] is False
        assert "TRANSFER" in res_transfer["message"]

        neg_trx = dict(
            base_trx,
            transaction_no=f"OFF-NEG-{tag}",
            payments=[
                {"payment_method": "CASH", "amount": 10100, "pay_amount": 10100},
                {"payment_method": "QRIS", "amount": -100, "pay_amount": 0},
            ],
        )
        res_neg = process_incoming_client_sync({"transactions": [neg_trx]})
        assert res_neg["success"] is False
        assert "negatif" in res_neg["message"].lower()
    finally:
        with SessionLocal() as db:
            db.query(ShiftLog).filter(ShiftLog.id == shid).delete()
            db.query(Product).filter(Product.id == pid).delete()
            db.commit()


def test_audit_logs_recorded_for_customer_points_and_opname_cancel():
    """Mutasi sensitif (adjust-points & cancel KKSO) wajib menulis jejak AuditLog."""
    from app.models import AuditLog, Customer

    client = TestClient(app)
    tag = uuid.uuid4().hex[:6]
    with SessionLocal() as db:
        store = db.query(WarehouseStore).first()
        admin = db.query(User).join(Role).filter(Role.name == "Admin").first()
        admin_hdr = _auth_header(admin)
        cust = Customer(code=f"CM-AU-{tag}", name=f"Member Audit {tag}", phone=f"0812{uuid.uuid4().int % 10000000:07d}")
        sess = StockOpnameSession(
            opname_no=f"SO-CN-{tag}",
            store_id=store.id,
            status="IN_PROGRESS",
            session_token=f"cn_{uuid.uuid4().hex}",
            created_by=admin.id,
            created_at=get_now_wib_naive(),
        )
        db.add_all([cust, sess])
        db.commit()
        cid, sid = cust.id, sess.id

    try:
        r_pt = client.post(
            f"/api/customers/{cid}/adjust-points",
            headers=admin_hdr,
            json={"points_delta": 10, "reason": "Koreksi uji audit"},
        )
        assert r_pt.status_code == 200, r_pt.text

        r_cn = client.post(f"/api/inventory/opname/{sid}/cancel", headers=admin_hdr)
        assert r_cn.status_code == 200, r_cn.text

        with SessionLocal() as db:
            pt_log = db.query(AuditLog).filter(AuditLog.action == "CUSTOMER_POINTS_ADJUST", AuditLog.entity_id == str(cid)).first()
            cn_log = db.query(AuditLog).filter(AuditLog.action == "STOCK_OPNAME_CANCEL", AuditLog.entity_id == str(sid)).first()
            assert pt_log is not None
            assert cn_log is not None
            db.query(AuditLog).filter(AuditLog.id.in_([pt_log.id, cn_log.id])).delete(synchronize_session=False)
            db.commit()
    finally:
        from app.models import CustomerPointMutation
        with SessionLocal() as db:
            db.query(StockOpnameSession).filter(StockOpnameSession.id == sid).delete()
            db.query(CustomerPointMutation).filter(CustomerPointMutation.customer_id == cid).delete()
            db.query(Customer).filter(Customer.id == cid).delete()
            db.commit()


def test_desktop_wcag_contrast_toplevel_lifecycle_mobile_paging_and_installer(tk_root):
    """Memverifikasi kontras WCAG AA, attach_toplevel_close_restore, paginasi mobile aset, dan skrip updater."""
    from pathlib import Path
    import desktop.styles as s
    from desktop.views.modal_helper import attach_toplevel_close_restore

    def _lum(hx: str) -> float:
        hx = hx.lstrip("#")
        rgb = [int(hx[i:i + 2], 16) / 255.0 for i in (0, 2, 4)]
        lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
        return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]

    def _cr(a: str, b: str) -> float:
        l1, l2 = _lum(a), _lum(b)
        return (max(l1, l2) + 0.05) / (min(l1, l2) + 0.05)

    assert _cr(s.TEXT_EMERALD_LIGHT, s.BG_MODAL_HEADER) >= 4.5
    assert _cr(s.COLOR_AMBER, s.BG_SURFACE_CARD) >= 4.5
    assert _cr(s.COLOR_AMBER, s.BG_INPUT_MUTED) >= 4.5

    # attach_toplevel_close_restore respects can_close and binds WM_DELETE_WINDOW
    allow = [False]
    win = tk.Toplevel(tk_root)
    closer = attach_toplevel_close_restore(win, tk_root, grab=True, can_close=lambda: allow[0])
    assert win.protocol("WM_DELETE_WINDOW") != ""
    closer()
    assert win.winfo_exists()  # blocked while allow[0] is False
    allow[0] = True
    closer()
    assert not win.winfo_exists()

    repo_root = Path(__file__).resolve().parent.parent
    mobile_html = (repo_root / "app" / "templates" / "mobile_asset_opname.html").read_text(encoding="utf-8")
    assert "loadMoreItems" in mobile_html and "Muat Lebih Banyak" in mobile_html

    updater_iss = (repo_root / "tokoku_pos_update_installer.iss").read_text(encoding="utf-8")
    assert "PrivilegesRequired=admin" in updater_iss
    assert "GetDefaultInstallDir" in updater_iss
    assert "{E48F959B-13E2-4D39-9A8B-9B0DE5D7F1E2}" in updater_iss
