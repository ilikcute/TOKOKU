"""
Regression & Realtime Verification Tests untuk seluruh perbaikan Re-Audit (#1-#16).
"""
import inspect
import os
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from decimal import Decimal
from unittest.mock import MagicMock, patch

import pytest
from fastapi import HTTPException

from app.auth import create_access_token, get_current_user_optional
from app.database import SessionLocal
from app.models import (
    AccountsPayable,
    DailyStockBalance,
    DebtStatusEnum,
    FixedAsset,
    FixedAssetStatusEnum,
    MovementTypeEnum,
    Product,
    ProductStock,
    RackShelf,
    Role,
    ShiftLog,
    ShiftStatusEnum,
    StockMovement,
    Supplier,
    User,
    WarehouseStore,
    CashMovement,
)
from app.utils.money import ZERO_MONEY, to_decimal


def _ensure_store_and_admin(db):
    store = db.query(WarehouseStore).filter(WarehouseStore.id == 1).first()
    if not store:
        store = WarehouseStore(id=1, code="TK-REAUDIT", name="Toko Uji ReAudit", is_active=True)
        db.add(store)
        db.commit()
    role = db.query(Role).filter(Role.name == "Admin").first()
    if not role:
        role = Role(name="Admin", permissions='["*"]')
        db.add(role)
        db.commit()
    user = db.query(User).filter(User.username == "reaudit_admin").first()
    if not user:
        user = User(
            username="reaudit_admin",
            password_hash="x",
            full_name="ReAudit Admin",
            role_id=role.id,
            warehouse_store_id=store.id,
            is_active=True,
        )
        db.add(user)
        db.commit()
    return store, user


def test_fixed_assets_no_double_depreciation_and_validation():
    from app.routers.accounting_router import (
        execute_fixed_assets_depreciation,
        revert_fixed_assets_depreciation,
        update_fixed_asset,
    )
    from app.schemas import FixedAssetUpdate

    db = SessionLocal()
    asset = None
    try:
        from app.models import JournalEntry, JournalLine
        store, user = _ensure_store_and_admin(db)
        asset = FixedAsset(
            store_id=store.id,
            asset_code=f"AST-DBL-{uuid.uuid4().hex[:6]}",
            name="Rak Besi ReAudit",
            category="Peralatan",
            acquisition_date=date(2026, 3, 1),
            acquisition_cost=Decimal("100.00"),
            useful_life_months=7,
            salvage_value=Decimal("0.00"),
            depreciation_method="STRAIGHT_LINE",
            accumulated_depreciation=Decimal("85.74"),
            book_value=Decimal("14.26"),
            status=FixedAssetStatusEnum.ACTIVE,
            created_by=user.id,
        )
        db.add(asset)
        db.commit()
        db.refresh(asset)

        # Bulan terakhir (7/7) terpotong menjadi 14.26 agar mencapai nilai residu 0.00
        res1 = execute_fixed_assets_depreciation(db=db, store_id=store.id, year=2026, month=9, user_id=user.id, create_journal=True)
        db.commit()
        db.refresh(asset)
        assert to_decimal(asset.accumulated_depreciation) == Decimal("100.00")
        assert to_decimal(asset.book_value) == Decimal("0.00")
        assert asset.status == FixedAssetStatusEnum.FULLY_DEPRECIATED

        # Panggil ulang untuk periode yang sama -> idempoten (tidak menambah penyusutan)
        res2 = execute_fixed_assets_depreciation(db=db, store_id=store.id, year=2026, month=9, user_id=user.id, create_journal=True)
        db.refresh(asset)
        assert res2.total_assets_processed == 0
        assert res2.journal_entry_no == res1.journal_entry_no
        assert to_decimal(asset.accumulated_depreciation) == Decimal("100.00")

        # Revert bulan terakhir harus mengembalikan porsi terpotong 14.26 (bukan 14.29)
        revert_fixed_assets_depreciation(db=db, store_id=store.id, year=2026, month=9)
        db.commit()
        db.refresh(asset)
        assert to_decimal(asset.accumulated_depreciation) == Decimal("85.74")
        assert to_decimal(asset.book_value) == Decimal("14.26")
        assert asset.status == FixedAssetStatusEnum.ACTIVE

        # Validasi update_fixed_asset menolak status ngawur dan salvage >= cost
        with pytest.raises(HTTPException) as exc_st:
            update_fixed_asset(asset_id=asset.id, payload=FixedAssetUpdate(status="TIDAK_ADA"), current_user=user, db=db)
        assert exc_st.value.status_code == 400

        with pytest.raises(HTTPException) as exc_sv:
            update_fixed_asset(asset_id=asset.id, payload=FixedAssetUpdate(salvage_value=150.0), current_user=user, db=db)
        assert exc_sv.value.status_code == 400
    finally:
        from app.models import JournalEntry, JournalLine
        je_rows = db.query(JournalEntry).filter(JournalEntry.entry_no == f"JE-1-202609-DEP").all()
        for je in je_rows:
            db.query(JournalLine).filter(JournalLine.journal_entry_id == je.id).delete()
            db.delete(je)
        if asset and asset.id:
            db.query(FixedAsset).filter(FixedAsset.id == asset.id).delete()
        db.commit()
        db.close()


def test_eod_month_depreciation_savepoint_and_factory_reset_sorted_tables():
    import app.routers.eod_router as eod_router
    import app.routers.settings_router as settings_router

    src_close = inspect.getsource(eod_router.close_the_month)
    src_reopen = inspect.getsource(eod_router.reopen_the_month)
    assert "db.begin_nested()" in src_close
    assert "db.begin_nested()" in src_reopen

    src_reset = inspect.getsource(settings_router.execute_database_factory_reset)
    assert "Base.metadata.sorted_tables" in src_reset


def test_daily_stock_balance_mysql_set_order_no_double_add():
    """Verifikasi di MySQL bahwa total_cost_value tidak terhitung ganda pada UPDATE satu statement."""
    db = SessionLocal()
    prod = None
    test_date = date(2026, 11, 20)
    try:
        store, _ = _ensure_store_and_admin(db)
        prod = Product(
            code=f"PRD-DSB-{uuid.uuid4().hex[:6]}",
            sku=f"SKU-DSB-{uuid.uuid4().hex[:6]}",
            barcode=f"899{uuid.uuid4().hex[:9]}",
            name="Produk DSB Set Order",
            buy_price=Decimal("1000.00"),
            sell_price=Decimal("1500.00"),
            is_active=True,
        )
        db.add(prod)
        db.commit()
        db.refresh(prod)

        dsb = DailyStockBalance(
            store_id=store.id,
            product_id=prod.id,
            balance_date=test_date,
            opening_qty=Decimal("10.000"),
            closing_qty=Decimal("10.000"),
            buy_price=Decimal("1000.00"),
            total_cost_value=Decimal("10000.00"),
        )
        db.add(dsb)
        db.commit()

        # Simulasi urutan 2-tahap seperti di procurement_router (+3) lalu pos_router (-2) di MySQL
        qty_in = Decimal("3.000")
        q_in = db.query(DailyStockBalance).filter(DailyStockBalance.id == dsb.id)
        q_in.update(
            {
                DailyStockBalance.purchase_qty: DailyStockBalance.purchase_qty + qty_in,
                DailyStockBalance.total_in_qty: DailyStockBalance.total_in_qty + qty_in,
                DailyStockBalance.closing_qty: DailyStockBalance.closing_qty + qty_in,
            },
            synchronize_session=False,
        )
        q_in.update(
            {DailyStockBalance.total_cost_value: DailyStockBalance.closing_qty * DailyStockBalance.buy_price},
            synchronize_session=False,
        )
        db.commit()
        db.expire_all()
        dsb = db.query(DailyStockBalance).filter(DailyStockBalance.id == dsb.id).first()
        assert to_decimal(dsb.closing_qty) == Decimal("13.000")
        assert to_decimal(dsb.total_cost_value) == Decimal("13000.00")

        qty_out = Decimal("2.000")
        q_out = db.query(DailyStockBalance).filter(DailyStockBalance.id == dsb.id)
        q_out.update(
            {
                DailyStockBalance.sales_qty: DailyStockBalance.sales_qty + qty_out,
                DailyStockBalance.total_out_qty: DailyStockBalance.total_out_qty + qty_out,
                DailyStockBalance.closing_qty: DailyStockBalance.closing_qty - qty_out,
            },
            synchronize_session=False,
        )
        q_out.update(
            {DailyStockBalance.total_cost_value: DailyStockBalance.closing_qty * DailyStockBalance.buy_price},
            synchronize_session=False,
        )
        db.commit()
        db.expire_all()
        dsb = db.query(DailyStockBalance).filter(DailyStockBalance.id == dsb.id).first()
        assert to_decimal(dsb.closing_qty) == Decimal("11.000")
        assert to_decimal(dsb.total_cost_value) == Decimal("11000.00")
    finally:
        if prod and prod.id:
            db.query(DailyStockBalance).filter(DailyStockBalance.product_id == prod.id).delete()
            db.query(Product).filter(Product.id == prod.id).delete()
            db.commit()
        db.close()


def test_stock_movement_unique_and_opname_rack_isolation():
    from app.services.inventory_ledger_service import record_stock_movement

    db = SessionLocal()
    prod = None
    rack1 = rack2 = None
    try:
        store, user = _ensure_store_and_admin(db)
        rack1 = RackShelf(warehouse_store_id=store.id, code=f"R1-{uuid.uuid4().hex[:5]}", name="Rak 1", is_display_rack=True)
        rack2 = RackShelf(warehouse_store_id=store.id, code=f"R2-{uuid.uuid4().hex[:5]}", name="Rak 2", is_display_rack=False)
        db.add_all([rack1, rack2])
        db.flush()

        prod = Product(
            code=f"PRD-MV-{uuid.uuid4().hex[:6]}",
            sku=f"SKU-MV-{uuid.uuid4().hex[:6]}",
            barcode=f"898{uuid.uuid4().hex[:9]}",
            name="Produk Multi Rak",
            buy_price=Decimal("500.00"),
            sell_price=Decimal("900.00"),
            is_active=True,
        )
        db.add(prod)
        db.flush()

        s1 = ProductStock(product_id=prod.id, warehouse_store_id=store.id, rack_shelf_id=rack1.id, stock_qty=Decimal("10.000"))
        s2 = ProductStock(product_id=prod.id, warehouse_store_id=store.id, rack_shelf_id=rack2.id, stock_qty=Decimal("20.000"))
        db.add_all([s1, s2])
        db.commit()

        # Rapid movements same product within 1ms tidak bertabrakan pada unique(movement_no)
        movs = [
            record_stock_movement(db, prod.id, MovementTypeEnum.STOCK_OPNAME, 1, user.id, to_store_id=store.id, to_rack_id=rack2.id)
            for _ in range(5)
        ]
        db.commit()
        assert len({m.movement_no for m in movs}) == 5
        db.refresh(s1)
        db.refresh(s2)
        assert to_decimal(s1.stock_qty) == Decimal("10.000")
        assert to_decimal(s2.stock_qty) == Decimal("25.000")
    finally:
        if prod and prod.id:
            db.query(StockMovement).filter(StockMovement.product_id == prod.id).delete()
            db.query(ProductStock).filter(ProductStock.product_id == prod.id).delete()
            db.query(Product).filter(Product.id == prod.id).delete()
        if rack1 and rack1.id:
            db.query(RackShelf).filter(RackShelf.id == rack1.id).delete()
        if rack2 and rack2.id:
            db.query(RackShelf).filter(RackShelf.id == rack2.id).delete()
        db.commit()
        db.close()


def test_ap_installment_ignores_other_store_shift():
    from app.routers.accounting_router import pay_accounts_payable_installment
    from app.schemas import PayableInstallmentCreate

    db = SessionLocal()
    store2 = supp = ap = shift2 = None
    try:
        store1, user = _ensure_store_and_admin(db)
        store2 = WarehouseStore(code=f"TK2-{uuid.uuid4().hex[:5]}", name="Cabang 2 AP Test", is_active=True)
        supp = Supplier(code=f"SUP-{uuid.uuid4().hex[:6]}", name="Supplier Test AP", is_active=True)
        db.add_all([store2, supp])
        db.flush()

        shift2 = ShiftLog(
            shift_number="S1-OTHER",
            register_no="POS-99",
            store_id=store2.id,
            user_id=user.id,
            initial_cash_float=Decimal("100000.00"),
            status=ShiftStatusEnum.OPEN,
        )
        ap = AccountsPayable(
            payable_no=f"AP-TEST-{uuid.uuid4().hex[:6]}",
            store_id=store1.id,
            supplier_id=supp.id,
            invoice_date=date(2026, 11, 20),
            due_date=date(2026, 12, 20),
            total_amount=Decimal("50000.00"),
            paid_amount=ZERO_MONEY,
            discount_amount=ZERO_MONEY,
            remaining_amount=Decimal("50000.00"),
            status=DebtStatusEnum.UNPAID,
            created_by=user.id,
        )
        db.add_all([shift2, ap])
        db.commit()

        with patch("app.routers.accounting_router.post_from_ap_payment"):
            res = pay_accounts_payable_installment(
                payable_id=ap.id,
                payload=PayableInstallmentCreate(amount=50000.0, payment_method="CASH"),
                current_user=user,
                db=db,
            )
        assert res.shift_id is None
        assert db.query(CashMovement).filter(CashMovement.shift_id == shift2.id).count() == 0
        db.refresh(ap)
        assert ap.status == DebtStatusEnum.PAID
    finally:
        if ap and ap.id:
            from app.models import PayableInstallment
            db.query(PayableInstallment).filter(PayableInstallment.payable_id == ap.id).delete()
            db.query(AccountsPayable).filter(AccountsPayable.id == ap.id).delete()
        if shift2 and shift2.id:
            db.query(ShiftLog).filter(ShiftLog.id == shift2.id).delete()
        if supp and supp.id:
            db.query(Supplier).filter(Supplier.id == supp.id).delete()
        if store2 and store2.id:
            db.query(WarehouseStore).filter(WarehouseStore.id == store2.id).delete()
        db.commit()
        db.close()


def test_sync_rejects_tampered_totals_and_creates_missing_stock_or_remaps_customer():
    from app.sync_service import process_incoming_client_sync, _sync_ar_and_customer_stats

    user_mock = MagicMock(id=1, warehouse_store_id=1)
    bad_payload = {
        "transactions": [
            {
                "transaction_no": f"TRX-TAMPER-{uuid.uuid4().hex[:6]}",
                "store_id": 1,
                "user_id": 1,
                "shift_id": 1,
                "created_at": datetime.now().strftime("%Y-%m-%dT%H:%M:%S"),
                "subtotal": "50000.00",
                "discount_promo": "0.00",
                "tax": "0.00",
                "grand_total": "100.00",  # Dimanipulasi jauh di bawah subtotal - diskon
                "payment_method": "CASH",
                "pay_amount": "100.00",
                "change_amount": "0.00",
                "details": [
                    {"product_id": 1, "qty": "1", "sell_price": "50000.00", "discount_amount": "0.00", "subtotal": "50000.00"}
                ],
                "payments": [],
            }
        ]
    }
    res = process_incoming_client_sync(bad_payload, current_user=user_mock)
    assert res["success"] is False
    assert "lebih rendah" in res["message"].lower() or "shift" in res["message"].lower()

    # Pastikan _sync_ar_and_customer_stats helper callable & handles CREDIT
    mock_db = MagicMock()
    mock_db.query.return_value.filter.return_value.first.return_value = None
    mock_trx = MagicMock(
        id=99, transaction_no="TRX-CRED-1", store_id=1, customer_id=None,
        customer_name="Budi", payment_method="CREDIT", grand_total=Decimal("25000.00"),
        created_at=datetime(2026, 11, 20, 10, 0, 0), user_id=1
    )
    _sync_ar_and_customer_stats(mock_db, mock_trx, [])
    assert mock_db.add.called


def test_optional_auth_token_version_and_supervisor_prune_and_qris_threads():
    from app.routers.auth_router import _prune_supervisor_attempts, _supervisor_verify_attempts, _MAX_SPV_ATTEMPT_CACHE
    from app.services.payment_gateway_adapter import SimulatedQRISAdapter, MidtransQRISAdapter

    db = SessionLocal()
    try:
        _, user = _ensure_store_and_admin(db)
        user.token_version = 5
        db.commit()
        stale_tok = create_access_token(data={"sub": user.username, "v": 4})
        assert get_current_user_optional(token=stale_tok, db=db) is None
    finally:
        db.close()

    _supervisor_verify_attempts.clear()
    now = datetime.now()
    for idx in range(_MAX_SPV_ATTEMPT_CACHE + 25):
        _supervisor_verify_attempts[f"u{idx}"] = (1, None)
    _prune_supervisor_attempts(now)
    assert len(_supervisor_verify_attempts) <= _MAX_SPV_ATTEMPT_CACHE
    _supervisor_verify_attempts.clear()

    sim = SimulatedQRISAdapter()
    def _worker(i):
        oid = f"THREAD-ORD-{i}"
        sim.generate_qris(oid, Decimal("10000"), store_name="TOKOKU")
        return sim.simulate_payment(oid)

    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(_worker, range(12)))
    assert all(results)

    mid = MidtransQRISAdapter(server_key="SB-Mid-server-dummy")
    mid.is_production = True
    assert mid.simulate_payment("ANY-ORDER") is False


def test_mobile_opname_escape_ledger_warning_and_db_heal_cache_symbol():
    from app.services.inventory_ledger_service import recalculate_and_heal_inventory_ledger
    import app.database as app_db

    with open("app/templates/mobile_opname.html", encoding="utf-8") as f:
        html = f.read()
    assert "function escapeHtml(" in html
    assert "escapeHtml(it.product_name)" in html

    assert "invalidate_promo_cache" in inspect.getsource(app_db.heal_database_schema_if_needed)

    db = SessionLocal()
    temp_store = None
    try:
        temp_store = WarehouseStore(code=f"TK-LED-{uuid.uuid4().hex[:5]}", name="Toko Ledger Isolasi", is_active=True)
        db.add(temp_store)
        db.commit()
        db.refresh(temp_store)
        with patch("app.services.journal_service.recalculate_and_heal_financial_journals", side_effect=RuntimeError("Sim GL Fail")):
            out = recalculate_and_heal_inventory_ledger(db=db, store_id=temp_store.id)
        assert out["status"] == "warning"
        assert out["gl_sync_status"] == "warning"
        assert "Sim GL Fail" in (out.get("gl_error") or "")
    finally:
        if temp_store and temp_store.id:
            from app.models import MonthlyStockBalance, ProductAvgCost
            db.query(StockMovement).filter(
                (StockMovement.from_store_id == temp_store.id) | (StockMovement.to_store_id == temp_store.id)
            ).delete(synchronize_session=False)
            db.query(ProductStock).filter(ProductStock.warehouse_store_id == temp_store.id).delete()
            db.query(DailyStockBalance).filter(DailyStockBalance.store_id == temp_store.id).delete()
            db.query(MonthlyStockBalance).filter(MonthlyStockBalance.store_id == temp_store.id).delete()
            db.query(ProductAvgCost).filter(ProductAvgCost.store_id == temp_store.id).delete()
            db.query(WarehouseStore).filter(WarehouseStore.id == temp_store.id).delete()
            db.commit()
        db.close()


def test_gui_realtime_ui_pump_api_threads_and_date_parser():
    import tkinter as tk
    from desktop.api_client import APIClient, post_to_ui, start_ui_pump
    from desktop.locale_id import parse_date_input
    from desktop.views.datepicker_modal import DatePickerModal
    from desktop.views.supervisor_override_dialog import SupervisorOverrideDialog

    assert parse_date_input("26/11/2026") == date(2026, 11, 26)
    assert parse_date_input("2026-11-26") == date(2026, 11, 26)
    assert parse_date_input("") is None

    root = tk.Tk()
    root.withdraw()
    main_tid = threading.get_ident()
    seen_tids = []
    try:
        start_ui_pump(root, interval_ms=10)

        def _bg_trigger():
            post_to_ui(lambda: seen_tids.append(threading.get_ident()))

        t = threading.Thread(target=_bg_trigger, daemon=True)
        t.start()
        t.join(timeout=2)

        import time
        for _ in range(30):
            root.update()
            if seen_tids:
                break
            time.sleep(0.01)
        assert seen_tids == [main_tid]

        # Lepas sisa grab dari test Tkinter sebelumnya bila ada sebelum menguji DatePickerModal
        try:
            cur_grab = root.tk.call("grab", "current")
            if cur_grab:
                root.tk.call("grab", "release", cur_grab)
        except Exception:
            pass

        # Realtime GUI render test untuk DatePickerModal & SupervisorOverrideDialog
        picked = []
        dp = DatePickerModal(root, initial_date="2026-11-26", on_select=picked.append)
        dp._on_day_clicked(27)
        dp._confirm_and_close()
        assert picked == [date(2026, 11, 27)]

        sup_dlg = SupervisorOverrideDialog(root, action_name="Void Test")
        root.update()
        assert sup_dlg.winfo_exists()
        sup_dlg.destroy()

        # Test thread-safety APIClient passing explicit headers per request across parallel worker threads
        client = APIClient(base_url="http://127.0.0.1:8000")
        client.set_token("tok-123", {"username": "kasir1"})
        mock_resp = MagicMock(ok=True, status_code=200, content=b'{"ok":true}')
        mock_resp.json.return_value = {"ok": True}
        with patch("requests.Session.get", return_value=mock_resp) as m_get:
            with ThreadPoolExecutor(max_workers=4) as pool:
                outs = list(pool.map(lambda _: client.request("GET", "/api/stores"), range(8)))
        assert len(outs) == 8
        for _, kw in m_get.call_args_list:
            assert kw["headers"]["Authorization"] == "Bearer tok-123"
    finally:
        root.destroy()


def test_deleted_deprecated_files_absent():
    for path in (
        "desktop/views/master_data_view.py",
        "tools/generate_routingmap_new.py",
        "tools/record_login_demo.py",
        "tools/build_client_distribution.py",
        "tools/installer_wizard.py",
    ):
        assert not os.path.exists(path), f"File usang masih ada: {path}"


def test_live_realtime_uvicorn_and_gui_views(monkeypatch):
    """Test integrasi real-time: Uvicorn live TCP + APIClient + Tkinter GUI Views & MainWindow pump."""
    import socket
    import time
    import tkinter as tk
    import requests as req_lib
    import uvicorn

    from main import app as fastapi_app
    from app.auth import get_password_hash
    from app.config import settings
    from desktop.api_client import api_client, start_ui_pump, run_in_background
    from desktop.views.accounting_fixed_asset_view import AccountingFixedAssetView
    from desktop.views.employee_schedule_view import EmployeeScheduleView

    db = SessionLocal()
    try:
        _, admin_u = _ensure_store_and_admin(db)
        admin_u.password_hash = get_password_hash("reaudit_pass_123")
        admin_u.failed_login_attempts = 0
        admin_u.locked_until = None
        db.commit()
        admin_username = admin_u.username
    finally:
        db.close()

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]

    config = uvicorn.Config(fastapi_app, host="127.0.0.1", port=port, log_level="warning")
    server = uvicorn.Server(config=config)
    srv_thread = threading.Thread(target=server.run, daemon=True)
    srv_thread.start()

    base_url = f"http://127.0.0.1:{port}"
    prev_url = api_client.base_url
    prev_tok = api_client.token
    prev_usr = api_client.user
    root = None
    try:
        for _pk in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy"):
            monkeypatch.delenv(_pk, raising=False)
        no_proxy = {"http": None, "https": None}
        ready = False
        for _ in range(50):
            try:
                r = req_lib.get(f"{base_url}/api/health", timeout=0.5, proxies=no_proxy)
                if r.status_code == 200:
                    ready = True
                    break
            except Exception:
                pass
            time.sleep(0.1)
        assert ready, "Uvicorn server gagal siap tepat waktu"

        # 1. Live HTTP checks atas celah keamanan & endpoint audit
        unauth_spv = req_lib.post(f"{base_url}/api/auth/verify-supervisor", json={"username": admin_username, "password": "reaudit_pass_123"}, timeout=3, proxies=no_proxy)
        assert unauth_spv.status_code == 401

        api_client.base_url = base_url
        if api_client.session is not None:
            monkeypatch.setattr(api_client.session, "trust_env", False)
        login_res = api_client.login(admin_username, "reaudit_pass_123")
        assert login_res.get("access_token")

        ok_spv = api_client.verify_supervisor(admin_username, "reaudit_pass_123")
        assert ok_spv["ok"] is True

        monkeypatch.setattr(settings, "DEBUG", False)
        sim_blocked = req_lib.post(
            f"{base_url}/api/pos/qris/simulate/NONEXISTENT",
            headers={"Authorization": f"Bearer {api_client.token}"},
            timeout=3,
            proxies=no_proxy,
        )
        assert sim_blocked.status_code == 403

        assert api_client.request("GET", "/api/accounting/payables") is not None
        assert api_client.request("GET", "/api/dashboard/analytics/dead-stock", params={"store_id": 1, "days_threshold": 60})["summary"] is not None

        # 2. Live GUI views + background worker pump
        root = tk.Tk()
        root.withdraw()
        start_ui_pump(root, interval_ms=10)

        fa_view = AccountingFixedAssetView(root, main_window=MagicMock(stores=[{"id": 1, "name": "Toko 1"}]))
        fa_view.pack(fill="both", expand=True)
        sch_view = EmployeeScheduleView(root, main_app=MagicMock(stores=[{"id": 1, "name": "Toko 1"}]))
        sch_view.pack(fill="both", expand=True)

        async_ok = []
        run_in_background(
            lambda: api_client.request("GET", "/api/accounting/fixed-assets/summary"),
            on_done=lambda res: async_ok.append(res),
            root=root,
        )
        for _ in range(80):
            root.update()
            if async_ok:
                break
            time.sleep(0.03)
        assert async_ok and "total_assets" in async_ok[0]
    finally:
        if root is not None:
            try:
                root.destroy()
            except Exception:
                pass
        api_client.base_url = prev_url
        api_client.set_token(prev_tok, prev_usr)
        server.should_exit = True
        srv_thread.join(timeout=5)


def test_menu_order_dashboard_quick_actions_and_shortcuts():
    import tkinter as tk
    from desktop.navigation_registry import FEATURE_REGISTRY, MENU_CASCADES, get_feature_permissions
    from desktop.views.dashboard_view import DashboardView
    from desktop.views.shortcuts_dialog import ShortcutsDialog

    # 1. Urutan cascade mengikuti menu lama My Toko (A-F) diikuti menu baru (G-I), Laporan (J), About (K)
    labels = [c["label"] for c in MENU_CASCADES]
    assert labels == [
        "Aplikasi", "Pengaturan", "Master Data", "Pembelian", "Penjualan",
        "Transaksi Lain-lain", "Operasional", "Keuangan", "Tutup Periode",
        "Laporan-laporan", "About"
    ]
    assert FEATURE_REGISTRY["inventory_recalculation"]["category"] == "Operasional"
    assert FEATURE_REGISTRY["cash_movement"]["category"] == "Transaksi Lain-lain"
    assert FEATURE_REGISTRY["inventory"]["category"] == "Transaksi Lain-lain"
    assert FEATURE_REGISTRY["shift_open"]["category"] == "Tutup Periode"
    assert "settings_rbac" in (get_feature_permissions("employee_schedule") or [])

    # 2. Dashboard Quick Actions Manager & Kasir: target tab, tab BPB index=2, & label shortcut valid
    root = tk.Tk()
    root.geometry("1100x800+-30000+-30000")
    try:
        def _collect_widgets(w):
            out = [w]
            for ch in w.winfo_children():
                out.extend(_collect_widgets(ch))
            return out

        mgr_app = MagicMock()
        mgr_app.current_user = {"id": 1, "username": "spv", "role": "Supervisor", "is_manager": True, "permissions": ["report_sales", "report_financial", "purchase_receipt", "eod_z_report"]}
        mgr_app.has_permission = lambda p: any(x in mgr_app.current_user["permissions"] for x in ([p] if isinstance(p, str) else p))
        dash_mgr = DashboardView(root, mgr_app)
        dash_mgr.pack(fill="both", expand=True)
        root.update()
        lbl_texts = [w.cget("text") for w in _collect_widgets(dash_mgr) if isinstance(w, tk.Label)]
        assert "PENERIMAAN BARANG" in lbl_texts
        for w in _collect_widgets(dash_mgr):
            if isinstance(w, tk.Label) and w.cget("text") in ("LABA RUGI & NERACA", "PENERIMAAN BARANG"):
                w.event_generate("<Button-1>")
        root.update()
        mgr_app.switch_to_tab.assert_any_call("report_financial")
        mgr_app._open_procurement_tab.assert_called_with(2)
        dash_mgr.destroy()

        kasir_app = MagicMock()
        kasir_app.current_user = {"id": 2, "username": "kasir", "role": "Cashier", "is_manager": False, "permissions": ["pos", "pos_return", "shift_open", "shift_close", "shift_cash_move", "master_customers"]}
        kasir_app.has_permission = lambda p: any(x in kasir_app.current_user["permissions"] for x in ([p] if isinstance(p, str) else p))
        dash_kasir = DashboardView(root, kasir_app)
        kasir_labels = [w.cget("text") for w in _collect_widgets(dash_kasir) if isinstance(w, tk.Label)]
        assert "RETUR PENJUALAN [F6]" in kasir_labels
        assert "PELANGGAN / MEMBER [F9]" in kasir_labels
        assert "BUKA / TUTUP SHIFT" in kasir_labels
        assert not any("[F2]" in t or "[F3]" in t or "[F4]" in t for t in kasir_labels)

        dlg = ShortcutsDialog(root)
        dlg_texts = [w.cget("text") for w in _collect_widgets(dlg) if isinstance(w, tk.Label)]
        assert "Toggle Sidebar Menu" not in dlg_texts
        assert "Buka Halaman Dashboard" in dlg_texts
        dlg.destroy()
    finally:
        root.destroy()
