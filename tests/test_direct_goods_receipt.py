import os
import sys
import time
from datetime import date, timedelta
from decimal import Decimal
import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from main import app
from app.database import get_db
from app.models import (
    AccountsPayable, Category, GoodsReceipt, JournalEntry,
    Product, ProductStock, StockMovement, MovementTypeEnum,
    Supplier, User, WarehouseStore
)

client = TestClient(app)

RUN_TAG = f"{os.getpid() % 1000}-{int(time.time()) % 1000000}"
TGL_UJI = date.today() - timedelta(days=2)


@pytest.fixture(scope="module")
def setup_direct_bpb_data():
    db = next(get_db())
    store = db.query(WarehouseStore).first()
    admin = db.query(User).filter(User.username == "admin").first()
    assert store and admin

    # Supplier
    supp = db.query(Supplier).filter(Supplier.code == f"SUP-DIR-{RUN_TAG}").first()
    if not supp:
        supp = Supplier(
            code=f"SUP-DIR-{RUN_TAG}",
            name=f"Supplier Direct DSD {RUN_TAG}",
            payment_terms_days=14,
            is_pkp=False,
            is_active=True
        )
        db.add(supp)
        db.commit()
        db.refresh(supp)

    # Category
    cat = db.query(Category).filter(Category.name == f"KAT-DIR-{RUN_TAG}").first()
    if not cat:
        cat = Category(name=f"KAT-DIR-{RUN_TAG}", default_is_taxable=False)
        db.add(cat)
        db.commit()
        db.refresh(cat)

    # Product
    p = db.query(Product).filter(Product.barcode == f"DIR-BC-{RUN_TAG}").first()
    if not p:
        p = Product(
            code=f"DIR-PRD-{RUN_TAG}",
            sku=f"DIR-SKU-{RUN_TAG}",
            barcode=f"DIR-BC-{RUN_TAG}",
            name=f"Roti DSD {RUN_TAG}",
            category_id=cat.id,
            supplier_id=supp.id,
            buy_price=10000.0,
            sell_price=15000.0,
            unit="BKS",
            is_taxable=False,
            is_active=True
        )
        db.add(p)
        db.commit()
        db.refresh(p)
        db.add(ProductStock(
            product_id=p.id,
            warehouse_store_id=store.id,
            rack_shelf_id=None,
            stock_qty=Decimal("5.000")
        ))
        db.commit()

    store_id = int(store.id)
    admin_id = int(admin.id)
    supp_id = int(supp.id)
    prod_id = int(p.id)
    db.close()

    login = client.post("/api/auth/login", json={"username": "admin", "password": "admin123"})
    assert login.status_code == 200, login.text

    yield {
        "store_id": store_id,
        "user_id": admin_id,
        "supplier_id": supp_id,
        "product_id": prod_id,
        "headers": {"Authorization": f"Bearer {login.json()['access_token']}"},
    }


def test_direct_goods_receipt_tempo(setup_direct_bpb_data):
    """Direct BPB tanpa PO dengan termin TEMPO: menghasilkan AP dan jurnal Utang 2101."""
    data = setup_direct_bpb_data

    db1 = next(get_db())
    initial_stock = db1.query(ProductStock).filter(
        ProductStock.product_id == data["product_id"],
        ProductStock.warehouse_store_id == data["store_id"]
    ).first().stock_qty
    db1.close()

    payload = {
        "po_id": None,
        "store_id": data["store_id"],
        "supplier_id": data["supplier_id"],
        "delivery_note_no": f"SJ-DSD-TEMPO-{RUN_TAG}",
        "receipt_date": TGL_UJI.strftime("%Y-%m-%d"),
        "payment_term": "TEMPO",
        "notes": "Penerimaan langsung DSD Roti Tempo",
        "items": [
            {
                "product_id": data["product_id"],
                "received_qty": 10.0,
                "buy_price": 10000.0
            }
        ]
    }

    res = client.post("/api/procurement/receipts", json=payload, headers=data["headers"])
    assert res.status_code == 200, res.text
    res_data = res.json()
    receipt_no = res_data["receipt_no"]
    gr_id = res_data["id"]

    db = next(get_db())
    try:
        # 1. Cek BPB tercatat dengan po_id=None
        gr = db.query(GoodsReceipt).filter(GoodsReceipt.id == gr_id).first()
        assert gr is not None
        assert gr.po_id is None
        assert gr.po_no is None
        assert float(gr.total_amount) == 100000.0

        # 2. Cek stok bertambah
        updated_stock = db.query(ProductStock).filter(
            ProductStock.product_id == data["product_id"],
            ProductStock.warehouse_store_id == data["store_id"]
        ).first().stock_qty
        assert updated_stock == initial_stock + Decimal("10.000")

        # 3. Cek StockMovement
        mov = db.query(StockMovement).filter(
            StockMovement.reference_no == receipt_no,
            StockMovement.movement_type == MovementTypeEnum.PURCHASE_RECEIPT
        ).first()
        assert mov is not None
        assert mov.product_id == data["product_id"]

        # 4. Cek AccountsPayable terbit untuk TEMPO
        ap = db.query(AccountsPayable).filter(AccountsPayable.goods_receipt_id == gr_id).first()
        assert ap is not None
        assert ap.purchase_order_id is None
        assert float(ap.total_amount) == 100000.0

        # 5. Cek Jurnal tercatat ke 2101 Utang Usaha
        j_entry = db.query(JournalEntry).filter(JournalEntry.source_ref == receipt_no).first()
        assert j_entry is not None
        credit_codes = [line.account.code for line in j_entry.lines if line.credit > 0]
        assert "2101" in credit_codes
    finally:
        db.close()


def test_direct_goods_receipt_cash(setup_direct_bpb_data):
    """Direct BPB tanpa PO dengan termin CASH: TIDAK membuat AP, jurnal ke Kas 1101."""
    data = setup_direct_bpb_data

    payload = {
        "po_id": None,
        "store_id": data["store_id"],
        "supplier_id": data["supplier_id"],
        "delivery_note_no": f"SJ-DSD-CASH-{RUN_TAG}",
        "receipt_date": TGL_UJI.strftime("%Y-%m-%d"),
        "payment_term": "CASH",
        "notes": "Penerimaan langsung DSD Roti Tunai/COD",
        "items": [
            {
                "product_id": data["product_id"],
                "received_qty": 5.0,
                "buy_price": 10000.0
            }
        ]
    }

    res = client.post("/api/procurement/receipts", json=payload, headers=data["headers"])
    assert res.status_code == 200, res.text
    res_data = res.json()
    receipt_no = res_data["receipt_no"]
    gr_id = res_data["id"]

    db = next(get_db())
    try:
        # 1. Cek AccountsPayable TIDAK DIBUAT untuk pembayaran tunai/COD
        ap = db.query(AccountsPayable).filter(AccountsPayable.goods_receipt_id == gr_id).first()
        assert ap is None

        # 2. Cek Jurnal mengkredit Kas 1101
        j_entry = db.query(JournalEntry).filter(JournalEntry.source_ref == receipt_no).first()
        assert j_entry is not None
        credit_codes = [line.account.code for line in j_entry.lines if line.credit > 0]
        assert "1101" in credit_codes
    finally:
        db.close()


def test_direct_goods_receipt_validations(setup_direct_bpb_data):
    """Validasi kesalahan: supplier_id kosong, produk tidak ada, nomor surat jalan kosong."""
    data = setup_direct_bpb_data

    # 1. delivery_note_no kosong
    res = client.post("/api/procurement/receipts", json={
        "po_id": None,
        "store_id": data["store_id"],
        "supplier_id": data["supplier_id"],
        "delivery_note_no": "",
        "items": [{"product_id": data["product_id"], "received_qty": 1.0}]
    }, headers=data["headers"])
    assert res.status_code == 400

    # 2. supplier_id tidak valid
    res = client.post("/api/procurement/receipts", json={
        "po_id": None,
        "store_id": data["store_id"],
        "supplier_id": 9999999,
        "delivery_note_no": "SJ-TEST",
        "items": [{"product_id": data["product_id"], "received_qty": 1.0}]
    }, headers=data["headers"])
    assert res.status_code == 404

    # 3. item produk tidak ada di katalog
    res = client.post("/api/procurement/receipts", json={
        "po_id": None,
        "store_id": data["store_id"],
        "supplier_id": data["supplier_id"],
        "delivery_note_no": "SJ-TEST-NONEXIST",
        "items": [{"product_id": 8888888, "received_qty": 1.0}]
    }, headers=data["headers"])
    assert res.status_code == 404


def test_procurement_gr_view_direct_mode_dialog(monkeypatch):
    """Memastikan dialog BPB desktop dapat dibuka dan mendukung mode Penerimaan Langsung (DIRECT) meski tidak ada PO aktif."""
    import tkinter as tk
    from unittest.mock import MagicMock
    try:
        root = tk.Tk()
        root.withdraw()
    except Exception:
        pytest.skip("Tkinter display environment not available")

    # Mock api_client agar cepat dan tidak network retry
    monkeypatch.setattr("desktop.views.procurement_gr_view.api_client.get_purchase_orders", lambda **kw: [])
    monkeypatch.setattr("desktop.views.procurement_gr_view.api_client.get_suppliers", lambda **kw: [])
    monkeypatch.setattr("desktop.views.procurement_gr_view.api_client.get_all_products", lambda **kw: [])

    from desktop.views.procurement_gr_view import ProcurementGRView

    mock_app = MagicMock()
    mock_app.winfo_toplevel.return_value = root

    view = ProcurementGRView(root, mock_app)
    view.po_list = []  # Tidak ada PO aktif
    view.suppliers = [{"id": 1, "name": "PT Pangan Mandiri", "is_active": True, "is_pkp": False}]
    view.products = [{"id": 101, "name": "Roti Sisir", "barcode": "ROT-01", "buy_price": 5000.0, "unit": "BKS"}]

    # Buka dialog BPB tanpa PO
    view.open_add_gr_dialog()

    dialogs = [w for w in view.winfo_children() if isinstance(w, tk.Toplevel)]
    assert len(dialogs) >= 1
    dlg = dialogs[-1]

    # Pastikan dialog terbuka dengan title yang benar
    assert "Penerimaan Barang" in dlg.title()

    dlg.destroy()
    root.destroy()
