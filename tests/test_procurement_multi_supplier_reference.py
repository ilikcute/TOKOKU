import pytest
from datetime import date
from fastapi.testclient import TestClient
from main import app
from app.database import get_db
from app.models import (
    Supplier, Category, Product, ProductStock,
    PurchaseRequest, PurchaseOrder, GoodsReceipt,
    PRStatusEnum, POStatusEnum, WarehouseStore, User
)

client = TestClient(app)

RUN_TAG = "SIM_REF_20261017"

@pytest.fixture(scope="module")
def setup_multi_supplier():
    db = next(get_db())
    store = db.query(WarehouseStore).first()
    admin = db.query(User).filter(User.username == "admin").first()

    # Buat 2 Supplier Berbeda
    supp_a = db.query(Supplier).filter(Supplier.code == f"SUP-A-{RUN_TAG}").first()
    if not supp_a:
        supp_a = Supplier(code=f"SUP-A-{RUN_TAG}", name=f"Supplier Alfa {RUN_TAG}", payment_terms_days=14, is_pkp=True)
        db.add(supp_a)

    supp_b = db.query(Supplier).filter(Supplier.code == f"SUP-B-{RUN_TAG}").first()
    if not supp_b:
        supp_b = Supplier(code=f"SUP-B-{RUN_TAG}", name=f"Supplier Beta {RUN_TAG}", payment_terms_days=30, is_pkp=False)
        db.add(supp_b)

    db.commit()
    db.refresh(supp_a)
    db.refresh(supp_b)

    cat = db.query(Category).first()
    if not cat:
        cat = Category(name="Kategori Umum", default_is_taxable=True)
        db.add(cat)
        db.commit()
        db.refresh(cat)

    # Buat Produk untuk masing-masing Supplier
    prod_a = db.query(Product).filter(Product.barcode == f"BC-A-{RUN_TAG}").first()
    if not prod_a:
        prod_a = Product(
            code=f"P-A-{RUN_TAG}", sku=f"SKU-A-{RUN_TAG}", barcode=f"BC-A-{RUN_TAG}",
            name="Produk Supplier Alfa", category_id=cat.id, supplier_id=supp_a.id,
            buy_price=50000.0, sell_price=65000.0, is_taxable=True, is_active=True
        )
        db.add(prod_a)

    prod_b = db.query(Product).filter(Product.barcode == f"BC-B-{RUN_TAG}").first()
    if not prod_b:
        prod_b = Product(
            code=f"P-B-{RUN_TAG}", sku=f"SKU-B-{RUN_TAG}", barcode=f"BC-B-{RUN_TAG}",
            name="Produk Supplier Beta", category_id=cat.id, supplier_id=supp_b.id,
            buy_price=80000.0, sell_price=100000.0, is_taxable=False, is_active=True
        )
        db.add(prod_b)

    db.commit()
    db.refresh(prod_a)
    db.refresh(prod_b)

    login = client.post("/api/auth/login", json={"username": "admin", "password": "admin123"})
    assert login.status_code == 200, login.text
    token = login.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    return {
        "store_id": int(store.id),
        "admin_id": int(admin.id),
        "supp_a_id": int(supp_a.id),
        "supp_b_id": int(supp_b.id),
        "prod_a_id": int(prod_a.id),
        "prod_b_id": int(prod_b.id),
        "headers": headers
    }


def test_simulasi_dua_supplier_pr_po_bpb_dan_nomor_referensi(setup_multi_supplier):
    """
    Simulasi lengkap sesuai kendala user:
    1. Membuat 2 PR atas 2 supplier berbeda (PR A & PR B).
    2. Menyetujui dan mengonversi masing-masing menjadi PO (PO A & PO B).
    3. Memverifikasi field referensi `pr_no` tersimpan di PO.
    4. Memproses Goods Receipt (BPB) untuk KEDUA PO (PO A dan PO B).
    5. Memverifikasi field referensi `po_no` tersimpan di BPB.
    """
    ctx = setup_multi_supplier
    headers = ctx["headers"]
    store_id = ctx["store_id"]

    from datetime import timedelta
    from app.utils.timezone import today_wib
    req_date_a = (today_wib() + timedelta(days=5)).isoformat()
    req_date_b = (today_wib() + timedelta(days=6)).isoformat()
    exp_date_a = (today_wib() + timedelta(days=8)).isoformat()
    exp_date_b = (today_wib() + timedelta(days=9)).isoformat()

    # 1. Ajukan PR-A (Supplier A - PKP)
    payload_pr_a = {
        "store_id": store_id,
        "supplier_id": ctx["supp_a_id"],
        "tax_percent": 12.0,
        "required_date": req_date_a,
        "notes": "Pengadaan Alfa",
        "items": [{
            "product_id": ctx["prod_a_id"],
            "requested_qty": 10,
            "buy_price": 50000.0
        }]
    }
    res_pr_a = client.post("/api/procurement/requests", json=payload_pr_a, headers=headers)
    assert res_pr_a.status_code == 200, res_pr_a.text
    data_pr_a = res_pr_a.json()
    pr_no_a = data_pr_a["request_no"]
    pr_id_a = data_pr_a["id"]

    # 2. Ajukan PR-B (Supplier B - Non-PKP)
    payload_pr_b = {
        "store_id": store_id,
        "supplier_id": ctx["supp_b_id"],
        "tax_percent": 0.0,
        "required_date": req_date_b,
        "notes": "Pengadaan Beta",
        "items": [{
            "product_id": ctx["prod_b_id"],
            "requested_qty": 5,
            "buy_price": 80000.0
        }]
    }
    res_pr_b = client.post("/api/procurement/requests", json=payload_pr_b, headers=headers)
    assert res_pr_b.status_code == 200, res_pr_b.text
    data_pr_b = res_pr_b.json()
    pr_no_b = data_pr_b["request_no"]
    pr_id_b = data_pr_b["id"]

    # Approve PR-A & PR-B via PUT endpoint
    appr_a = client.put(f"/api/procurement/requests/{pr_id_a}/approve", json={"status": "APPROVED", "notes": "Approved"}, headers=headers)
    assert appr_a.status_code == 200, appr_a.text
    appr_b = client.put(f"/api/procurement/requests/{pr_id_b}/approve", json={"status": "APPROVED", "notes": "Approved"}, headers=headers)
    assert appr_b.status_code == 200, appr_b.text

    # 3. Terbitkan PO-A dari PR-A
    payload_po_a = {
        "store_id": store_id,
        "supplier_id": ctx["supp_a_id"],
        "request_id": pr_id_a,
        "expected_delivery_date": exp_date_a,
        "payment_term": "TEMPO",
        "tax_percent": 12.0,
        "notes": f"PO Alfa dari {pr_no_a}",
        "items": [{
            "product_id": ctx["prod_a_id"],
            "ordered_qty": 10,
            "buy_price": 50000.0
        }]
    }
    res_po_a = client.post("/api/procurement/orders", json=payload_po_a, headers=headers)
    assert res_po_a.status_code == 200, res_po_a.text
    data_po_a = res_po_a.json()
    po_no_a = data_po_a["po_no"]
    po_id_a = data_po_a["id"]
    # Verifikasi pr_no tersimpan di PO
    assert data_po_a.get("pr_no") == pr_no_a, f"Expected pr_no {pr_no_a}, got {data_po_a.get('pr_no')}"

    # 4. Terbitkan PO-B dari PR-B
    payload_po_b = {
        "store_id": store_id,
        "supplier_id": ctx["supp_b_id"],
        "request_id": pr_id_b,
        "expected_delivery_date": exp_date_b,
        "payment_term": "CASH",
        "tax_percent": 0.0,
        "notes": f"PO Beta dari {pr_no_b}",
        "items": [{
            "product_id": ctx["prod_b_id"],
            "ordered_qty": 5,
            "buy_price": 80000.0
        }]
    }
    res_po_b = client.post("/api/procurement/orders", json=payload_po_b, headers=headers)
    assert res_po_b.status_code == 200, res_po_b.text
    data_po_b = res_po_b.json()
    po_no_b = data_po_b["po_no"]
    po_id_b = data_po_b["id"]
    # Verifikasi pr_no tersimpan di PO
    assert data_po_b.get("pr_no") == pr_no_b, f"Expected pr_no {pr_no_b}, got {data_po_b.get('pr_no')}"

    # 5. List PO harus memuat kedua PO dengan field pr_no
    list_pos = client.get(f"/api/procurement/orders?store_id={store_id}&limit=500", headers=headers).json()
    items_pos = list_pos.get("items", []) if isinstance(list_pos, dict) else list_pos
    po_a_item = next((p for p in items_pos if p["id"] == po_id_a), None)
    po_b_item = next((p for p in items_pos if p["id"] == po_id_b), None)
    assert po_a_item is not None, "PO A harus ada di daftar PO"
    assert po_b_item is not None, "PO B harus ada di daftar PO"
    assert po_a_item.get("pr_no") == pr_no_a
    assert po_b_item.get("pr_no") == pr_no_b

    # 6. Proses BPB untuk PO A
    payload_gr_a = {
        "po_id": po_id_a,
        "store_id": store_id,
        "supplier_id": ctx["supp_a_id"],
        "delivery_note_no": "SJ-ALFA-001",
        "receipt_date": today_wib().isoformat(),
        "tax_percent": 12.0,
        "notes": f"Terima PO A {po_no_a}",
        "items": [{
            "product_id": ctx["prod_a_id"],
            "received_qty": 10,
            "buy_price": 50000.0
        }]
    }
    res_gr_a = client.post("/api/procurement/receipts", json=payload_gr_a, headers=headers)
    assert res_gr_a.status_code == 200, res_gr_a.text
    data_gr_a = res_gr_a.json()
    assert data_gr_a.get("po_no") == po_no_a, f"Expected po_no {po_no_a}, got {data_gr_a.get('po_no')}"

    # 7. Proses BPB untuk PO B (memastikan PO kedua BISA diproses tanpa error)
    payload_gr_b = {
        "po_id": po_id_b,
        "store_id": store_id,
        "supplier_id": ctx["supp_b_id"],
        "delivery_note_no": "SJ-BETA-001",
        "receipt_date": today_wib().isoformat(),
        "tax_percent": 0.0,
        "notes": f"Terima PO B {po_no_b}",
        "items": [{
            "product_id": ctx["prod_b_id"],
            "received_qty": 5,
            "buy_price": 80000.0
        }]
    }
    res_gr_b = client.post("/api/procurement/receipts", json=payload_gr_b, headers=headers)
    assert res_gr_b.status_code == 200, res_gr_b.text
    data_gr_b = res_gr_b.json()
    assert data_gr_b.get("po_no") == po_no_b, f"Expected po_no {po_no_b}, got {data_gr_b.get('po_no')}"

    # 8. List BPB harus memuat nomor referensi po_no
    list_grs = client.get(f"/api/procurement/receipts?store_id={store_id}&limit=500", headers=headers).json()
    items_grs = list_grs.get("items", []) if isinstance(list_grs, dict) else list_grs
    gr_a_item = next((g for g in items_grs if g["id"] == data_gr_a["id"]), None)
    gr_b_item = next((g for g in items_grs if g["id"] == data_gr_b["id"]), None)
    assert gr_a_item is not None
    assert gr_b_item is not None
    assert gr_a_item.get("po_no") == po_no_a
    assert gr_b_item.get("po_no") == po_no_b
