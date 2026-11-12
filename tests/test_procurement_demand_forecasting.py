import pytest
from datetime import datetime, timedelta
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
import tkinter as tk
from tkinter import ttk
from unittest.mock import MagicMock

from main import app
from app.database import Base, get_db
from app.models import (
    User, Role, WarehouseStore, Supplier, Product, ProductStock,
    Transaction, TransactionDetail, PaymentMethodEnum, ShiftLog, ShiftStatusEnum
)
from desktop.views.procurement_pr_view import ProcurementPRView


# In-memory SQLite Database for testing
SQLALCHEMY_DATABASE_URL = "sqlite:///:memory:"
engine = create_engine(
    SQLALCHEMY_DATABASE_URL,
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


@pytest.fixture(scope="function")
def db_session():
    Base.metadata.create_all(bind=engine)
    db = TestingSessionLocal()
    try:
        # Seed Initial Data
        role_admin = Role(name="Admin", description="Administrator")
        db.add(role_admin)
        db.commit()

        user = User(
            username="admin_proc",
            full_name="Admin Procurement",
            role_id=role_admin.id,
            password_hash="hashed_pw_dummy",
            is_active=True
        )
        db.add(user)

        store = WarehouseStore(code="TK-01", name="Toko Pusat", is_active=True)
        db.add(store)
        db.commit()

        shift = ShiftLog(
            shift_number="Shift 1",
            register_no="POS-01",
            store_id=store.id,
            user_id=user.id,
            status=ShiftStatusEnum.OPEN
        )
        db.add(shift)

        supp1 = Supplier(
            code="SUP-WINGS",
            name="PT Wings Surya",
            contact_person="Bpk Surya",
            phone="08123456789",
            lead_time_days=4,
            is_active=True
        )
        db.add(supp1)
        db.commit()

        # Product 1: Fast Moving Product (e.g. Sabun Cuci 800ml)
        prod_fast = Product(
            code="00000001",
            sku="00000001",
            barcode="8991234567891",
            name="Deterjen Bubuk 800g",
            supplier_id=supp1.id,
            buy_price=15000,
            sell_price=18500,
            unit="BKS",
            min_warehouse_stock=20,
            max_warehouse_stock=100,
            max_display_stock=50,
            order_fraction=12,   # 1 Lusin / Karton
            min_order_qty=12,
            lead_time_days=4,
            safety_stock_days=3,
            target_coverage_days=14,
            is_active=True
        )
        db.add(prod_fast)

        # Product 2: Slow Moving Product
        prod_slow = Product(
            code="00000002",
            sku="00000002",
            barcode="8991234567892",
            name="Pewangi Pakaian Premium 1L",
            supplier_id=supp1.id,
            buy_price=45000,
            sell_price=55000,
            unit="BTL",
            min_warehouse_stock=5,
            max_warehouse_stock=20,
            max_display_stock=10,
            order_fraction=6,
            min_order_qty=6,
            lead_time_days=4,
            safety_stock_days=3,
            target_coverage_days=14,
            is_active=True
        )
        db.add(prod_slow)
        db.commit()

        # Add Stock
        stk1 = ProductStock(product_id=prod_fast.id, warehouse_store_id=store.id, stock_qty=15)
        stk2 = ProductStock(product_id=prod_slow.id, warehouse_store_id=store.id, stock_qty=12)
        db.add_all([stk1, stk2])
        db.commit()

        # Seed Sales Transactions in last 30 days
        # Fast moving: 300 units sold in 30 days -> ADS = 10.0/day
        # Slow moving: 6 units sold in 30 days -> ADS = 0.2/day
        t1 = Transaction(
            transaction_no="TRX-FAST-01",
            shift_id=shift.id,
            store_id=store.id,
            user_id=user.id,
            subtotal=5550000,
            grand_total=5550000,
            pay_amount=5550000,
            payment_method=PaymentMethodEnum.CASH,
            created_at=datetime.now() - timedelta(days=5)
        )
        db.add(t1)
        db.commit()

        d1 = TransactionDetail(
            transaction_id=t1.id,
            product_id=prod_fast.id,
            qty=300,
            sell_price=18500,
            subtotal=5550000
        )
        db.add(d1)

        t2 = Transaction(
            transaction_no="TRX-SLOW-01",
            shift_id=shift.id,
            store_id=store.id,
            user_id=user.id,
            subtotal=330000,
            grand_total=330000,
            pay_amount=330000,
            payment_method=PaymentMethodEnum.CASH,
            created_at=datetime.now() - timedelta(days=10)
        )
        db.add(t2)
        db.commit()

        d2 = TransactionDetail(
            transaction_id=t2.id,
            product_id=prod_slow.id,
            qty=6,
            sell_price=55000,
            subtotal=330000
        )
        db.add(d2)
        db.commit()

        yield db
    finally:
        db.close()
        Base.metadata.drop_all(bind=engine)


from app.auth import get_current_user

@pytest.fixture(scope="function")
def client(db_session):
    def override_get_db():
        try:
            yield db_session
        finally:
            pass

    admin_user = db_session.query(User).filter(User.username == "admin_proc").first()
    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_current_user] = lambda: admin_user
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


def test_api_product_dynamic_forecasting_calculations(client):
    # Retrieve product list
    response = client.get("/api/products")
    assert response.status_code == 200
    data = response.json()
    assert len(data) == 2

    # Find fast moving and slow moving products
    fast_p = next(p for p in data if p["barcode"] == "8991234567891")
    slow_p = next(p for p in data if p["barcode"] == "8991234567892")

    # 1. Verify Fast Moving Product:
    # 300 units sold in 30 days -> ADS = 10.0
    assert fast_p["avg_daily_sales"] == 10.0
    assert fast_p["lead_time_days"] == 4
    assert fast_p["safety_stock_days"] == 3
    assert fast_p["target_coverage_days"] == 14

    # Lead Time Demand = 10 * 4 = 40
    # Safety Stock = 10 * 3 = 30
    # Dynamic Min (ROP) = 40 + 30 = 70
    assert fast_p["dynamic_min_stock"] == 70

    # Dynamic Max = (10 * 14) + 30 = 170
    assert fast_p["dynamic_max_stock"] == 170

    # Current SOH = 15. Since 15 <= Min(70), Deficit = 170 - 15 = 155.
    # Fraction = 12 -> ceil(155 / 12) * 12 = 13 * 12 = 156.
    assert fast_p["suggested_order_qty"] == 156

    # 2. Verify Slow Moving Product:
    # 6 units sold in 30 days -> ADS = 0.2
    assert slow_p["avg_daily_sales"] == 0.2
    # Lead Time Demand = 0.2 * 4 = 0.8
    # Safety Stock = 0.2 * 3 = 0.6
    # Dynamic Min = ceil(0.8 + 0.6) = 2 (fallback to min_warehouse_stock = 5)
    assert slow_p["dynamic_min_stock"] == 5
    # Dynamic Max = ceil((0.2 * 14) + 0.6) = 4 (fallback to max_stock = 30)
    assert slow_p["dynamic_max_stock"] == 30

    # Current SOH = 12 > Min(5) -> Suggested Qty is 18 (30 - 12 = 18 = 3 dus of 6) or 0 if above min
    assert slow_p["suggested_order_qty"] == 18


def test_pr_dialog_gui_with_forecasting_indicators():
    try:
        root = tk.Tk()
        root.withdraw()
    except tk.TclError as e:
        pytest.skip(f"Tkinter environment not available: {e}")

    mock_app = MagicMock()
    mock_app.winfo_toplevel.return_value = root

    pr_view = ProcurementPRView(root, mock_app)
    pr_view.suppliers = [{"id": 1, "name": "PT Wings Surya"}]
    pr_view.products = [{
        "id": 101,
        "name": "Deterjen Bubuk 800g",
        "supplier_id": 1,
        "supplier_name": "PT Wings Surya",
        "unit": "BKS",
        "total_stock": 15,
        "total_warehouse_stock": 10,
        "total_display_stock": 5,
        "min_warehouse_stock": 20,
        "max_stock": 150,
        "lead_time_days": 4,
        "avg_daily_sales": 10.0,
        "dynamic_min_stock": 70,
        "dynamic_max_stock": 170,
        "suggested_order_qty": 156,
        "order_fraction": 12,
        "min_order_qty": 12
    }]

    pr_view.open_add_pr_dialog()

    dialogs = [w for w in pr_view.winfo_children() if isinstance(w, tk.Toplevel)]
    if not dialogs:
        dialogs = [w for w in root.winfo_children() if isinstance(w, tk.Toplevel)]
    assert len(dialogs) >= 1
    dlg = dialogs[-1]

    tvs = []
    def _find_tree(w):
        if isinstance(w, ttk.Treeview):
            tvs.append(w)
        for child in w.winfo_children():
            _find_tree(child)
    _find_tree(dlg)
    assert tvs
    tree_bulk = tvs[0]

    from desktop.views.searchable_select import SearchableSelect
    combos = []
    def _find_combos(w):
        if isinstance(w, SearchableSelect):
            combos.append(w)
        for child in w.winfo_children():
            _find_combos(child)
    _find_combos(dlg)
    assert combos
    cb_pr_supp = combos[0]

    cb_pr_supp.current(1)
    cb_pr_supp.event_generate("<<ComboboxSelected>>")

    rows = [tree_bulk.item(iid, "values") for iid in tree_bulk.get_children()]
    assert len(rows) == 1
    row = rows[0]
    # ADS column shows avg daily sales
    assert row[3] == "10.0 BKS/hr", f"ADS not found: {row}"
    # SOH column shows stock on hand
    assert row[4] == "15 BKS", f"SOH not found: {row}"
    # Buffer column shows Dynamic Buffer ROP
    assert row[5] == "70 - 170", f"Dynamic buffer not found: {row}"
    # Fraction column shows Kelipatan / MOQ
    assert row[6] == "Klp 12 | MOQ 12", f"Fraction not found: {row}"
    # Qty column shows Smart Suggested Order
    assert row[7] == "156", f"Suggested order not found: {row}"

    dlg.destroy()
    root.destroy()


def test_pr_detail_dialog_with_recap_and_rupiah():
    try:
        root = tk.Tk()
        root.withdraw()
    except tk.TclError as e:
        pytest.skip(f"Tkinter environment not available: {e}")
    mock_app = MagicMock()
    mock_app.winfo_toplevel.return_value = root

    pr_view = ProcurementPRView(root, mock_app)
    pr_view.pr_list = [{
        "id": 101,
        "request_no": "PR-20260826-0001",
        "supplier_name": "PT Unilever Indonesia Tbk",
        "request_date": "2026-08-26",
        "required_date": "2026-09-01",
        "requester_name": "Rahmat Solikin",
        "approver_name": "Manager",
        "status": "PENDING",
        "notes": "Pengisian stok reguler toko",
        "items_count": 2,
        "items": [
            {
                "product_id": 1,
                "product_name": "Beras Premium 5kg",
                "barcode": "899999900001",
                "requested_qty": 136,
                "unit": "SAK",
                "buy_price": 65000.0
            },
            {
                "product_id": 2,
                "product_name": "Indomie Goreng Spesial 85g",
                "barcode": "8998866200213",
                "requested_qty": 40,
                "unit": "DUS",
                "buy_price": 112250.0
            }
        ]
    }]

    pr_view._render_pr()
    pr_view.tree_pr.selection_set("101")
    pr_view.view_selected_pr_details()

    dialogs = [w for w in pr_view.winfo_children() if isinstance(w, tk.Toplevel)]
    if not dialogs:
        dialogs = [w for w in root.winfo_children() if isinstance(w, tk.Toplevel)]
    assert len(dialogs) >= 1
    dlg = dialogs[-1]

    text_widgets = []
    def _find_text(w):
        if isinstance(w, tk.Text):
            text_widgets.append(w)
        for c in w.winfo_children():
            _find_text(c)
    _find_text(dlg)

    assert len(text_widgets) >= 1
    content = text_widgets[0].get("1.0", "end")

    # Assertions
    # 1. Rekapan atas:
    assert "REKAPAN ESTIMASI PENGADAAN (TOTAL ITEM, QTY & NILAI RUPIAH)" in content
    assert "Total Macam Item : 2 Produk" in content
    assert "Total Kuantitas  : 176" in content
    assert "Rp 13.330.000" in content

    # 2. Kolom Harga Beli dan Nilai Rupiah:
    assert "HARGA BELI" in content
    assert "TOTAL NILAI (RP)" in content
    assert "65.000" in content
    assert "8.840.000" in content
    assert "112.250" in content
    assert "4.490.000" in content

    dlg.destroy()
    root.destroy()

