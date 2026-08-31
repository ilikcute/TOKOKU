import pytest
import tkinter as tk
from unittest.mock import patch, MagicMock
from datetime import date, timedelta
from fastapi.testclient import TestClient

from main import app
from app.database import get_db
from app.models import (
    GoodsReceipt, GoodsReceiptDetail, PurchaseOrder, Supplier, WarehouseStore,
    Product, User, Role
)
from desktop.views.report_purchase_bpb_view import ReportPurchaseBPBView, BPBDetailModal

client = TestClient(app)

@pytest.fixture(scope="module")
def setup_bpb_test_data():
    db = next(get_db())

    # 1. Supplier
    supp = db.query(Supplier).filter(Supplier.code == "SUP-TEST-BPB").first()
    if not supp:
        supp = Supplier(
            code="SUP-TEST-BPB",
            name="PT Sumber Pangan Sejahtera",
            phone="08123456789",
            is_active=True
        )
        db.add(supp)
        db.commit()
        db.refresh(supp)

    # 2. Product
    prod = db.query(Product).filter(Product.barcode == "BPB-PROD-001").first()
    if not prod:
        prod = Product(
            code="PRD-BPB-001",
            sku="SKU-BPB-001",
            barcode="BPB-PROD-001",
            name="Beras Premium 5kg",
            buy_price=50000.0,
            sell_price=65000.0,
            unit="SAK",
            is_active=True
        )
        db.add(prod)
        db.commit()
        db.refresh(prod)

    # 3. User & Store
    store = db.query(WarehouseStore).first()
    if not store:
        store = WarehouseStore(code="TKO-01", name="EMS SOFT", type="STORE", address="-", phone="-")
        db.add(store)
        db.commit()
        db.refresh(store)

    user = db.query(User).filter(User.username == "admin").first() or db.query(User).first()

    # 4. GoodsReceipt
    gr = db.query(GoodsReceipt).filter(GoodsReceipt.receipt_no == "BPB-TEST-REPORT-001").first()
    if not gr:
        gr = GoodsReceipt(
            receipt_no="BPB-TEST-REPORT-001",
            store_id=store.id,
            supplier_id=supp.id,
            user_id=user.id,
            delivery_note_no="SJ-SPS-9988",
            receipt_date=date.today(),
            total_amount=500000.0,
            notes="Penerimaan stok beras gudang"
        )
        db.add(gr)
        db.commit()
        db.refresh(gr)

        # Detail
        gr_det = GoodsReceiptDetail(
            receipt_id=gr.id,
            product_id=prod.id,
            received_qty=10,
            buy_price=50000.0,
            subtotal=500000.0,
            notes="Kondisi sak baik & tersegel"
        )
        db.add(gr_det)
        db.commit()
    else:
        gr.receipt_date = date.today()
        db.commit()
        db.refresh(gr)

    yield {
        "supplier": supp,
        "product": prod,
        "receipt": gr
    }


def get_auth_headers(client):
    for pwd in ["123", "GIBRAN", "admin", "admin123", "secret"]:
        res = client.post("/api/auth/token", data={"username": "admin", "password": pwd})
        if res.status_code == 200:
            return {"Authorization": f"Bearer {res.json()['access_token']}"}
    return {}

def test_api_goods_receipts_with_filters(setup_bpb_test_data):
    """Test API GET /api/procurement/receipts dengan filter rentang tanggal dan pencarian kata kunci"""
    headers = get_auth_headers(client)
    today_str = str(date.today())
    res = client.get(f"/api/procurement/receipts?start_date={today_str}&end_date={today_str}&q=BPB-TEST-REPORT-001", headers=headers)
    assert res.status_code == 200
    data = res.json()
    assert len(data) >= 1
    found = next((r for r in data if r["receipt_no"] == "BPB-TEST-REPORT-001"), None)
    assert found is not None
    assert found["supplier_name"] == "PT Sumber Pangan Sejahtera"
    assert found["delivery_note_no"] == "SJ-SPS-9988"
    assert found["total_amount"] == 500000.0
    assert found["total_qty"] == 10
    assert len(found["items"]) == 1
    assert found["items"][0]["product_name"] == "Beras Premium 5kg"


def test_report_purchase_bpb_gui_instantiation(setup_bpb_test_data):
    """Test instansiasi GUI ReportPurchaseBPBView dan pemuatan data read-only"""
    try:
        root = tk.Tk()
        root.withdraw()
    except tk.TclError:
        pytest.skip("Tkinter / Tcl display environment not available")

    mock_app = MagicMock()
    mock_app.winfo_toplevel.return_value = root

    view = ReportPurchaseBPBView(root, mock_app)
    assert view.ent_start_date is not None
    assert view.ent_end_date is not None
    assert view.cb_supplier is not None
    assert view.tree is not None
    assert view.kpi_total_amt is not None

    # Inject mock data
    sample_data = [{
        "id": 1,
        "receipt_no": "BPB-TEST-REPORT-001",
        "receipt_date": str(date.today()),
        "po_no": "PO-20260826-0001",
        "delivery_note_no": "SJ-SPS-9988",
        "supplier_id": 1,
        "supplier_name": "PT Sumber Pangan Sejahtera",
        "store_name": "TOKOKU Store",
        "item_count": 1,
        "total_qty": 10,
        "total_amount": 500000.0,
        "received_by": "Staff Gudang",
        "notes": "Penerimaan beras",
        "items": [{
            "id": 1,
            "product_id": 1,
            "barcode": "BPB-PROD-001",
            "product_name": "Beras Premium 5kg",
            "received_qty": 10,
            "unit": "SAK",
            "buy_price": 50000.0,
            "subtotal": 500000.0,
            "rack_name": "Gudang Utama",
            "notes": "-"
        }]
    }]

    view.receipts_data = sample_data
    view.apply_filters()

    assert len(view.filtered_data) == 1
    assert "500.000" in view.kpi_total_amt.cget("text")
    assert "10 Pcs" in view.kpi_total_qty.cget("text")
    assert "1 Faktur" in view.kpi_total_docs.cget("text")

    # Verify Detail Modal opens and builds UI cleanly
    dlg = BPBDetailModal(root, sample_data[0])
    assert dlg.winfo_exists()
    assert dlg.tree is not None
    dlg.destroy()

    root.destroy()
