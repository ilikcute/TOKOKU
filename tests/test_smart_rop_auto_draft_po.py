from __future__ import annotations

from datetime import date, datetime, timedelta
from decimal import Decimal
import os
from unittest.mock import patch

from fastapi.testclient import TestClient
from openpyxl import load_workbook
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.auth import get_current_user, get_password_hash
from app.database import Base, get_db
from app.models import (
    Category,
    POStatusEnum,
    PaymentMethodEnum,
    Product,
    ProductStock,
    PurchaseOrder,
    PurchaseOrderDetail,
    Role,
    SalesReturn,
    SalesReturnDetail,
    ShiftLog,
    ShiftStatusEnum,
    Supplier,
    Transaction,
    TransactionDetail,
    User,
    WarehouseStore,
)
from app.services.account_seed import seed_default_accounts
from app.services.procurement_rop_service import (
    compute_product_rop_metrics,
    generate_auto_draft_pos_for_store,
)
from main import app


@pytest.fixture
def rop_env(tmp_path):
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSession = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)
    db = TestingSession()
    try:
        seed_default_accounts(db)
        role_admin = Role(name="Admin", permissions='["*"]', is_manager=True)
        role_cashier = Role(name="Cashier", permissions='["pos","eod_z_report"]', is_manager=False)
        db.add_all([role_admin, role_cashier])
        db.flush()

        store = WarehouseStore(
            code="TKO-ROP1",
            name="Toko Smart ROP",
            auto_draft_po_on_eod=True,
            rop_window_days=14,
            is_active=True,
        )
        db.add(store)
        db.flush()

        admin = User(
            username="admin_rop",
            full_name="Admin ROP",
            password_hash=get_password_hash("AdminPass123!"),
            role_id=role_admin.id,
            warehouse_store_id=store.id,
            is_active=True,
        )
        cashier = User(
            username="kasir_rop",
            full_name="Kasir ROP",
            password_hash=get_password_hash("KasirPass123!"),
            role_id=role_cashier.id,
            warehouse_store_id=store.id,
            is_active=True,
        )
        db.add_all([admin, cashier])
        db.flush()

        cat = Category(name="Sembako", description="Uji ROP")
        supp_a = Supplier(code="SUP-A", name="=SUM(1+1) PT Supplier A", lead_time_days=5, payment_terms_days=14, is_pkp=False, is_active=True)
        supp_b = Supplier(code="SUP-B", name="PT Supplier B", lead_time_days=3, payment_terms_days=0, is_pkp=True, is_active=True)
        db.add_all([cat, supp_a, supp_b])
        db.flush()

        # SKU 1 (Supplier A): inherit Supplier.lead_time_days=5 (prod lead_time=None), terjual 140 dlm 14h (ADS=10)
        # ROP = ceil(10*5 + 10*3) = 80, Max = ceil(10*14 + 30) = 170. Stok 20 <= 80 -> beli 156 (kelipatan 12)
        p_crit_a = Product(
            code="ROP00001", sku="ROP00001", barcode="8990000000001", name="Produk Kritis A",
            category_id=cat.id, supplier_id=supp_a.id, buy_price=10000, sell_price=12500,
            min_warehouse_stock=10, max_warehouse_stock=50, max_display_stock=20,
            order_fraction=12, min_order_qty=12, lead_time_days=None, safety_stock_days=3, target_coverage_days=14,
        )
        # SKU 2 (Supplier B): kritis, stok 5 <= 40
        p_crit_b = Product(
            code="ROP00002", sku="ROP00002", barcode="8990000000002", name="Produk Kritis B",
            category_id=cat.id, supplier_id=supp_b.id, buy_price=20000, sell_price=25000,
            min_warehouse_stock=10, max_warehouse_stock=30, max_display_stock=10,
            order_fraction=6, min_order_qty=6, lead_time_days=3, safety_stock_days=3, target_coverage_days=14,
        )
        # SKU 3 (Supplier B): antara min(5) & max(50), stok 20 > min(5) -> TIDAK boleh masuk Auto Draft PO
        p_non_crit = Product(
            code="ROP00003", sku="ROP00003", barcode="8990000000003", name="Produk Belum Kritis",
            category_id=cat.id, supplier_id=supp_b.id, buy_price=5000, sell_price=7000,
            min_warehouse_stock=5, max_warehouse_stock=30, max_display_stock=20,
            order_fraction=1, min_order_qty=1, lead_time_days=3, safety_stock_days=3, target_coverage_days=14,
        )
        # SKU 4: kritis tetapi supplier_id=None -> masuk skipped_no_supplier, tidak bikin crash PO
        p_no_supp = Product(
            code="ROP00004", sku="ROP00004", barcode="8990000000004", name="Produk Tanpa Supplier",
            category_id=cat.id, supplier_id=None, buy_price=3000, sell_price=4000,
            min_warehouse_stock=15, max_warehouse_stock=40, max_display_stock=10,
            order_fraction=1, min_order_qty=1, lead_time_days=None, safety_stock_days=3, target_coverage_days=14,
        )
        db.add_all([p_crit_a, p_crit_b, p_non_crit, p_no_supp])
        db.flush()

        db.add_all([
            ProductStock(product_id=p_crit_a.id, warehouse_store_id=store.id, stock_qty=20),
            ProductStock(product_id=p_crit_b.id, warehouse_store_id=store.id, stock_qty=5),
            ProductStock(product_id=p_non_crit.id, warehouse_store_id=store.id, stock_qty=20),
            ProductStock(product_id=p_no_supp.id, warehouse_store_id=store.id, stock_qty=2),
        ])

        sh = ShiftLog(
            shift_number="SH-ROP-1",
            store_id=store.id,
            user_id=admin.id,
            status=ShiftStatusEnum.CLOSED,
            start_time=datetime(2026, 12, 3, 8, 0, 0),
            end_time=datetime(2026, 12, 3, 21, 0, 0),
        )
        db.add(sh)
        db.flush()

        trx = Transaction(
            transaction_no="TRX-ROP-01",
            shift_id=sh.id,
            store_id=store.id,
            user_id=admin.id,
            subtotal=Decimal("2500000.00"),
            grand_total=Decimal("2500000.00"),
            pay_amount=Decimal("2500000.00"),
            payment_method=PaymentMethodEnum.CASH,
            status="COMPLETED",
            created_at=datetime.now() - timedelta(days=2),
        )
        db.add(trx)
        db.flush()
        # SKU 1 terjual 150 lalu diretur 10 -> net sold 140 dalam 14 hari -> ADS = 10.0
        db.add(TransactionDetail(transaction_id=trx.id, product_id=p_crit_a.id, qty=150, sell_price=12500, subtotal=1875000))
        db.add(TransactionDetail(transaction_id=trx.id, product_id=p_crit_b.id, qty=70, sell_price=25000, subtotal=1750000))
        ret = SalesReturn(
            return_no="SRET-ROP-01", transaction_id=trx.id, shift_id=sh.id,
            store_id=store.id, user_id=admin.id, total_amount=Decimal("125000.00"),
            status="COMPLETED", created_at=datetime.now() - timedelta(days=1),
        )
        db.add(ret)
        db.flush()
        db.add(SalesReturnDetail(return_id=ret.id, product_id=p_crit_a.id, return_qty=10, sell_price=12500, subtotal=125000))
        db.commit()

        yield {
            "db": db,
            "store": store,
            "admin": admin,
            "cashier": cashier,
            "supp_a": supp_a,
            "supp_b": supp_b,
            "p_crit_a": p_crit_a,
            "p_crit_b": p_crit_b,
            "p_non_crit": p_non_crit,
            "p_no_supp": p_no_supp,
            "tmp_path": tmp_path,
        }
    finally:
        db.close()
        Base.metadata.drop_all(bind=engine)


def test_compute_product_rop_metrics_window_returns_and_on_order():
    # Net sold = 150 - 10 = 140 dlm 14h -> ADS = 10; inherit supplier lead_time=5 -> ROP = 10*5 + 10*3 = 80
    m = compute_product_rop_metrics(
        total_stock=20,
        sold_qty=150,
        returned_qty=10,
        window_days=14,
        prod_lead_time_days=None,
        supplier_lead_time_days=5,
        safety_stock_days=3,
        target_coverage_days=14,
        order_fraction=12,
        min_order_qty=12,
        on_order_qty=0,
    )
    assert m["avg_daily_sales"] == 10.0
    assert m["effective_lead_time_days"] == 5
    assert m["dynamic_min_stock"] == 80
    assert m["dynamic_max_stock"] == 170
    assert m["is_critical"] is True
    assert m["auto_order_qty"] == 156

    # Jika sudah ada PO berjalan on_order=100 (effective_stock=120 > 80) -> tidak boleh beli lagi
    m_on_order = compute_product_rop_metrics(
        total_stock=20, sold_qty=150, returned_qty=10, window_days=14,
        prod_lead_time_days=None, supplier_lead_time_days=5, safety_stock_days=3,
        target_coverage_days=14, order_fraction=12, min_order_qty=12, on_order_qty=100,
    )
    assert m_on_order["effective_stock"] == 120.0
    assert m_on_order["is_critical"] is False
    assert m_on_order["auto_order_qty"] == 0

    # Stok di antara ROP Min (5) dan Target Max (50) -> bukan kritis untuk Auto Draft PO
    m_mid = compute_product_rop_metrics(
        total_stock=20, sold_qty=0, window_days=30,
        min_warehouse_stock=5, max_warehouse_stock=30, max_display_stock=20,
    )
    assert m_mid["is_critical"] is False
    assert m_mid["auto_order_qty"] == 0


def test_generate_auto_draft_po_grouping_idempotency_and_xlsx(rop_env):
    db = rop_env["db"]
    store = rop_env["store"]
    admin = rop_env["admin"]
    tmp_path = rop_env["tmp_path"]
    target_day = date(2026, 12, 3)

    with patch("app.services.procurement_rop_service._resolve_server_draft_po_dir", return_value=str(tmp_path)):
        res = generate_auto_draft_pos_for_store(
            db=db, store_id=store.id, user_id=admin.id, target_date=target_day, is_eod=True, export_xlsx=True
        )

    assert res["created_count"] == 2
    assert res["window_days"] == 14
    assert len(res["skipped_no_supplier"]) == 1
    assert res["skipped_no_supplier"][0]["product_id"] == rop_env["p_no_supp"].id

    # Verifikasi pengelompokan supplier & non-critical tidak ikut masuk
    by_supp = {po["supplier_id"]: po for po in res["draft_pos"]}
    assert set(by_supp.keys()) == {rop_env["supp_a"].id, rop_env["supp_b"].id}
    assert by_supp[rop_env["supp_a"].id]["items"][0]["ordered_qty"] == 156
    assert [it["product_id"] for it in by_supp[rop_env["supp_b"].id]["items"]] == [rop_env["p_crit_b"].id]

    # Cek flag DB PurchaseOrder
    po_rows = db.query(PurchaseOrder).filter(PurchaseOrder.store_id == store.id).all()
    assert len(po_rows) == 2
    assert all(po.status == POStatusEnum.DRAFT and po.is_auto_generated is True for po in po_rows)

    # Verifikasi file XLSX standar KONSTANTA_STORE_DDMMYY.xlsx + sanitasi formula Excel
    assert res["filename"] == "DRAFT_PO_TKO-ROP1_031226.xlsx"
    assert res["xlsx_path"] and os.path.exists(res["xlsx_path"])
    wb = load_workbook(res["xlsx_path"])
    assert "Ringkasan Draft PO" in wb.sheetnames
    assert "Detail Item ROP" in wb.sheetnames
    assert "Tanpa Supplier" in wb.sheetnames
    ws_sum = wb["Ringkasan Draft PO"]
    supp_names_xl = [ws_sum.cell(row=r, column=5).value for r in range(5, ws_sum.max_row + 1)]
    assert any(str(v).startswith("'=SUM(1+1)") for v in supp_names_xl if v)

    # Panggil ulang (manual & EOD) saat stok sudah ter-cover DRAFT on_order -> tidak boleh duplikasi
    with patch("app.services.procurement_rop_service._resolve_server_draft_po_dir", return_value=str(tmp_path)):
        res_dup_man = generate_auto_draft_pos_for_store(
            db=db, store_id=store.id, user_id=admin.id, target_date=target_day, is_eod=False, export_xlsx=False
        )
        res_dup_eod = generate_auto_draft_pos_for_store(
            db=db, store_id=store.id, user_id=admin.id, target_date=target_day, is_eod=True, export_xlsx=False
        )
    assert res_dup_man["created_count"] == 0
    assert res_dup_eod["created_count"] == 0


def test_store_settings_eod_auto_po_and_draft_lifecycle_endpoints(rop_env):
    db = rop_env["db"]
    store = rop_env["store"]
    admin = rop_env["admin"]
    cashier = rop_env["cashier"]
    tmp_path = rop_env["tmp_path"]
    active_user = {"u": admin}

    def _override_db():
        yield db

    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[get_current_user] = lambda: active_user["u"]
    try:
        client = TestClient(app)

        # 1. Validasi window ROP pada store endpoint (hanya 14 atau 30)
        r_bad = client.put(f"/api/stores/{store.id}", json={"rop_window_days": 21})
        assert r_bad.status_code == 400
        r_ok = client.put(f"/api/stores/{store.id}", json={"auto_draft_po_on_eod": True, "rop_window_days": 14})
        assert r_ok.status_code == 200
        assert r_ok.json()["auto_draft_po_on_eod"] is True
        assert r_ok.json()["rop_window_days"] == 14

        # 2. Kasir tanpa purchase_order ditolak klik Generate Draft PO manual
        active_user["u"] = cashier
        r_forbid = client.post("/api/procurement/orders/generate-draft", json={"store_id": store.id})
        assert r_forbid.status_code == 403

        # 3. EOD close-day memicu Auto Draft PO secara otomatis jika diaktifkan
        with patch("app.services.procurement_rop_service._resolve_server_draft_po_dir", return_value=str(tmp_path)), \
             patch("app.services.journal_service.export_eod_journal_archive", return_value=None):
            r_eod = client.post("/api/eod/close-day", json={"store_id": store.id, "closing_date": "2026-12-03"})
        assert r_eod.status_code == 200, r_eod.text
        auto_info = r_eod.json()["z_report"]["auto_draft_po"]
        assert auto_info["enabled"] is True
        assert auto_info["created_count"] == 2
        assert auto_info["filename"] == "DRAFT_PO_TKO-ROP1_031226.xlsx"

        # 4. List DRAFT -> Submit DRAFT menjadi ORDERED -> Cancel PO
        active_user["u"] = admin
        r_list = client.get("/api/procurement/orders", params={"store_id": store.id, "status_filter": "DRAFT"})
        assert r_list.status_code == 200
        drafts = r_list.json()
        assert len(drafts) == 2
        assert all(d["is_auto_generated"] is True for d in drafts)

        po_first_id = drafts[0]["id"]
        po_second_id = drafts[1]["id"]

        r_sub = client.put(f"/api/procurement/orders/{po_first_id}/submit")
        assert r_sub.status_code == 200, r_sub.text
        assert r_sub.json()["order"]["status"] == "ORDERED"

        # Draft kedua juga boleh dibatalkan langsung tanpa harus di-ORDERED dulu
        r_cancel_draft = client.put(f"/api/procurement/orders/{po_second_id}/cancel", json={"reason": "Cek batal draft"})
        assert r_cancel_draft.status_code == 200, r_cancel_draft.text
    finally:
        app.dependency_overrides.clear()
