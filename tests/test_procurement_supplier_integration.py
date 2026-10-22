import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import pytest
from datetime import date
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from main import app
from app.database import Base, get_db, ensure_schema_migrations
from app.models import (
    User, Role, WarehouseStore, StoreTypeEnum,
    Supplier, Category, Product, PurchaseRequest, PurchaseOrder,
    GoodsReceipt, PurchaseReturn, ProductStock, StockMovement
)
from app.auth import get_current_user

# Test database
TEST_DB_URL = "sqlite:///./test_procurement_supplier.db"
engine = create_engine(TEST_DB_URL, connect_args={"check_same_thread": False})
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

def override_get_db():
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()

# Mock admin user
mock_admin = User(
    id=1,
    username="admin_proc",
    full_name="Admin Procurement",
    role=Role(name="Admin"),
    is_active=True
)

def override_get_current_user():
    return mock_admin

client = TestClient(app)


@pytest.fixture(scope="module", autouse=True)
def setup_db():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    ensure_schema_migrations()

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_current_user] = override_get_current_user

    db = TestingSessionLocal()
    # Seed Role and User for Foreign Key integrity
    r_admin = Role(id=1, name="Admin", description="Admin")
    db.add(r_admin)
    db.commit()

    user_admin = User(
        id=1,
        username="admin_proc",
        password_hash="dummy_hash",
        full_name="Admin Procurement",
        role_id=r_admin.id,
        is_active=True
    )
    db.add(user_admin)
    db.commit()

    # Seed Store
    st = WarehouseStore(id=1, code="STR-01", name="Toko Utama", type=StoreTypeEnum.STORE, is_active=True)
    db.add(st)

    # Seed Supplier 1 & 2
    s1 = Supplier(
        id=1, code="SUP-001", name="PT Indofood Makmur", contact_person="Budi",
        phone="08123456789", city="Jakarta", is_pkp=True, payment_terms_days=30
    )
    s2 = Supplier(
        id=2, code="SUP-002", name="PT Wings Surya", contact_person="Dewi",
        phone="08198765432", city="Surabaya", is_pkp=False, payment_terms_days=0
    )
    db.add_all([s1, s2])

    # Seed Category
    cat = Category(id=1, name="Makanan Instan")
    db.add(cat)

    # Seed Products
    p1 = Product(
        id=1, sku="SKU-MIE-01", barcode="899123456701", name="Indomie Goreng", category_id=1,
        supplier_id=1, unit="PCS", buy_price=2800, sell_price=3500, is_active=True
    )
    p2 = Product(
        id=2, sku="SKU-MIE-02", barcode="899123456702", name="Mie Sedaap Goreng", category_id=1,
        supplier_id=2, unit="PCS", buy_price=2700, sell_price=3400, is_active=True
    )
    db.add_all([p1, p2])
    db.commit()
    db.close()

    yield

    app.dependency_overrides.pop(get_db, None)
    app.dependency_overrides.pop(get_current_user, None)
    engine.dispose()
    try:
        if os.path.exists("./test_procurement_supplier.db"):
            os.remove("./test_procurement_supplier.db")
    except Exception:
        pass


def test_create_pr_with_supplier():
    # 1. Create PR with explicit supplier_id
    payload = {
        "store_id": 1,
        "supplier_id": 1,
        "required_date": str(date.today()),
        "notes": "Pengajuan Stok Indofood",
        "items": [
            {"product_id": 1, "requested_qty": 50, "notes": "Segera kirim"}
        ]
    }
    resp = client.post("/api/procurement/requests", json=payload)
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert "PR-" in data["request_no"]
    assert data["supplier_id"] == 1
    pr_id = data["id"]

    # 2. List PR and verify supplier info
    resp_list = client.get("/api/procurement/requests?supplier_id=1")
    assert resp_list.status_code == 200
    prs = resp_list.json()
    assert len(prs) == 1
    assert prs[0]["supplier_name"] == "PT Indofood Makmur"
    assert prs[0]["supplier_id"] == 1
    assert prs[0]["items"][0]["supplier_name"] == "PT Indofood Makmur"

    # 3. Approve PR
    resp_appr = client.put(f"/api/procurement/requests/{pr_id}/approve", json={"status": "APPROVED"})
    assert resp_appr.status_code == 200

    # 4. Create PO referencing approved PR
    po_payload = {
        "store_id": 1,
        "supplier_id": 1,
        "request_id": pr_id,
        "expected_delivery_date": str(date.today()),
        "payment_term": "TEMPO",
        "notes": "PO Resmi Indofood",
        "items": [
            {"product_id": 1, "ordered_qty": 50, "buy_price": 2800}
        ]
    }
    resp_po = client.post("/api/procurement/orders", json=po_payload)
    assert resp_po.status_code == 200
    po_data = resp_po.json()
    assert "PO-" in po_data["po_no"]
    po_id = po_data["id"]

    # 5. List PO and verify supplier
    resp_pos = client.get(f"/api/procurement/orders?supplier_id=1")
    assert resp_pos.status_code == 200
    pos = resp_pos.json()
    assert len(pos) >= 1
    assert pos[0]["supplier_name"] == "PT Indofood Makmur"

    # 6. Create BPB (Goods Receipt) referencing PO
    bpb_payload = {
        "po_id": po_id,
        "store_id": 1,
        "supplier_id": 1,
        "delivery_note_no": "SJ-INDF-9988",
        "notes": "Penerimaan Indomie 50 PCS",
        "items": [
            {"product_id": 1, "rack_shelf_id": None, "received_qty": 50, "buy_price": 2800}
        ]
    }
    resp_bpb = client.post("/api/procurement/receipts", json=bpb_payload)
    assert resp_bpb.status_code == 200
    bpb_data = resp_bpb.json()
    assert "BPB-" in bpb_data["receipt_no"]
    bpb_id = bpb_data["id"]

    # Verify Stock increased in DB
    db = TestingSessionLocal()
    stk = db.query(ProductStock).filter(ProductStock.product_id == 1).first()
    assert stk is not None
    assert stk.stock_qty == 50

    # Verify StockMovement ledger
    mov = db.query(StockMovement).filter(StockMovement.product_id == 1).first()
    assert mov is not None
    assert "BPB-" in mov.reference_no
    db.close()

    # 7. List BPB
    resp_grs = client.get("/api/procurement/receipts?supplier_id=1")
    assert resp_grs.status_code == 200
    grs = resp_grs.json()
    assert len(grs) >= 1
    assert grs[0]["supplier_name"] == "PT Indofood Makmur"
    assert grs[0]["delivery_note_no"] == "SJ-INDF-9988"

    # 8. Create Purchase Return (Retur) referencing BPB
    ret_payload = {
        "store_id": 1,
        "supplier_id": 1,
        "receipt_id": bpb_id,
        "reason": "Kemasan Rusak / Cacat Pabrik",
        "notes": "Retur 5 pcs Indomie cacat",
        "items": [
            {"product_id": 1, "return_qty": 5, "buy_price": 2800, "reason": "Kemasan Rusak"}
        ]
    }
    resp_ret = client.post("/api/procurement/returns", json=ret_payload)
    assert resp_ret.status_code == 200
    ret_data = resp_ret.json()
    assert "RET-" in ret_data["return_no"]

    # Verify Stock decreased
    db = TestingSessionLocal()
    stk_after = db.query(ProductStock).filter(ProductStock.product_id == 1).first()
    assert stk_after.stock_qty == 45 # 50 - 5 = 45
    db.close()

    # 9. List Returns
    resp_rets = client.get("/api/procurement/returns?supplier_id=1")
    assert resp_rets.status_code == 200
    rets = resp_rets.json()
    assert len(rets) >= 1
    assert rets[0]["supplier_name"] == "PT Indofood Makmur"
    assert rets[0]["reason"] == "Kemasan Rusak / Cacat Pabrik"


def test_create_pr_auto_infer_supplier():
    # If all items belong to Supplier 2 (Wings), supplier_id should auto-infer to 2
    payload = {
        "store_id": 1,
        "required_date": str(date.today()),
        "notes": "PR Auto Infer Wings",
        "items": [
            {"product_id": 2, "requested_qty": 30}
        ]
    }
    resp = client.post("/api/procurement/requests", json=payload)
    assert resp.status_code == 200
    data = resp.json()
    assert data["supplier_id"] == 2


def test_cannot_reject_approved_pr_and_cannot_approve_rejected_pr():
    # 1. Create a PR
    payload = {
        "store_id": 1,
        "required_date": str(date.today()),
        "notes": "Test State Transitions",
        "items": [{"product_id": 1, "requested_qty": 10}]
    }
    r = client.post("/api/procurement/requests", json=payload)
    assert r.status_code == 200
    pr_id = r.json()["id"]

    # 2. Approve PR
    appr_resp = client.put(f"/api/procurement/requests/{pr_id}/approve", json={"status": "APPROVED"})
    assert appr_resp.status_code == 200

    # 3. Try to Reject the already APPROVED PR -> MUST FAIL (400)
    rej_resp = client.put(f"/api/procurement/requests/{pr_id}/approve", json={"status": "REJECTED"})
    assert rej_resp.status_code == 400
    msg1 = rej_resp.json().get("error", {}).get("message", "") or rej_resp.json().get("detail", "")
    assert "sudah disetujui (APPROVED), sehingga tidak dapat ditolak" in msg1

    # 4. Create another PR to test rejecting first
    r2 = client.post("/api/procurement/requests", json=payload)
    assert r2.status_code == 200
    pr_id_2 = r2.json()["id"]

    # 5. Reject PR
    rej_resp2 = client.put(f"/api/procurement/requests/{pr_id_2}/approve", json={"status": "REJECTED"})
    assert rej_resp2.status_code == 200

    # 6. Try to Approve the already REJECTED PR -> MUST FAIL (400)
    appr_resp2 = client.put(f"/api/procurement/requests/{pr_id_2}/approve", json={"status": "APPROVED"})
    assert appr_resp2.status_code == 400
    msg2 = appr_resp2.json().get("error", {}).get("message", "") or appr_resp2.json().get("detail", "")
    assert "sudah ditolak (REJECTED), sehingga tidak dapat disetujui" in msg2


def test_bpb_and_ret_concurrency_retry_resilience():
    """
    Memverifikasi ketahanan S1: Saat terjadi race condition nomor BPB atau RET
    antara dua station simultan, sistem otomatis melakukan retry (max_retries=3)
    dengan salt sehingga transaksi tetap berhasil tanpa 500 error mentah.
    """
    from unittest.mock import patch
    import app.services.document_number_service as dns_module

    # 1. Terbitkan PO baru
    po_payload = {
        "store_id": 1,
        "supplier_id": 1,
        "expected_delivery_date": str(date.today()),
        "payment_term": "TEMPO",
        "notes": "PO for Concurrency BPB/RET Test",
        "items": [
            {"product_id": 1, "ordered_qty": 20, "buy_price": 2800}
        ]
    }
    resp_po = client.post("/api/procurement/orders", json=po_payload)
    assert resp_po.status_code == 200, resp_po.text
    po_id = resp_po.json()["id"]

    # 2. Catat satu BPB yang sudah ada di DB untuk dijadikan kandidat nomor benturan
    bpb_payload_existing = {
        "po_id": po_id,
        "store_id": 1,
        "supplier_id": 1,
        "delivery_note_no": "SJ-EXISTING-01",
        "notes": "BPB Pre-existing",
        "items": [
            {"product_id": 1, "received_qty": 5, "buy_price": 2800}
        ]
    }
    resp_exist = client.post("/api/procurement/receipts", json=bpb_payload_existing)
    assert resp_exist.status_code == 200, resp_exist.text
    existing_receipt_no = resp_exist.json()["receipt_no"]

    # 3. Buat BPB kedua dengan simulasi benturan nomor pada attempt pertama
    real_gen = dns_module.generate_procurement_number
    bpb_call_count = 0

    def mock_gen_bpb(db, doc_type, date_obj=None, store_id=None, with_salt=False):
        nonlocal bpb_call_count
        if doc_type == "BPB":
            bpb_call_count += 1
            if bpb_call_count == 1:
                # Simulasi tabrakan: kembalikan nomor BPB yang sudah ada di database
                return existing_receipt_no
        return real_gen(db, doc_type, date_obj=date_obj, store_id=store_id, with_salt=with_salt)

    bpb_payload_retry = {
        "po_id": po_id,
        "store_id": 1,
        "supplier_id": 1,
        "delivery_note_no": "SJ-CONCURRENT-02",
        "notes": "BPB With Concurrent Collision Retry",
        "items": [
            {"product_id": 1, "received_qty": 5, "buy_price": 2800}
        ]
    }

    with patch.object(dns_module, "generate_procurement_number", side_effect=mock_gen_bpb):
        resp_retry = client.post("/api/procurement/receipts", json=bpb_payload_retry)
        assert resp_retry.status_code == 200, resp_retry.text
        data_retry = resp_retry.json()
        # Harus berhasil dengan nomor baru yang berbeda dan retry terpanggil
        assert bpb_call_count >= 2
        assert data_retry["receipt_no"] != existing_receipt_no
        new_receipt_id = data_retry["id"]

    # 4. Tes hal serupa untuk Retur Pembelian (RET)
    # Buat satu RET resmi dulu
    ret_payload_exist = {
        "store_id": 1,
        "supplier_id": 1,
        "receipt_id": new_receipt_id,
        "reason": "Kemasan Rusak",
        "items": [
            {"product_id": 1, "return_qty": 1, "buy_price": 2800}
        ]
    }
    resp_ret_exist = client.post("/api/procurement/returns", json=ret_payload_exist)
    assert resp_ret_exist.status_code == 200, resp_ret_exist.text
    existing_return_no = resp_ret_exist.json()["return_no"]

    # Buat RET kedua dengan simulasi benturan nomor pada attempt pertama
    ret_call_count = 0

    def mock_gen_ret(db, doc_type, date_obj=None, store_id=None, with_salt=False):
        nonlocal ret_call_count
        if doc_type == "RET":
            ret_call_count += 1
            if ret_call_count == 1:
                # Simulasi tabrakan: kembalikan nomor RET yang sudah ada di database
                return existing_return_no
        return real_gen(db, doc_type, date_obj=date_obj, store_id=store_id, with_salt=with_salt)

    ret_payload_retry = {
        "store_id": 1,
        "supplier_id": 1,
        "receipt_id": new_receipt_id,
        "reason": "Kemasan Bocor",
        "items": [
            {"product_id": 1, "return_qty": 1, "buy_price": 2800}
        ]
    }

    with patch.object(dns_module, "generate_procurement_number", side_effect=mock_gen_ret):
        resp_ret_retry = client.post("/api/procurement/returns", json=ret_payload_retry)
        assert resp_ret_retry.status_code == 200, resp_ret_retry.text
        data_ret_retry = resp_ret_retry.json()
        assert ret_call_count >= 2
        assert data_ret_retry["return_no"] != existing_return_no


def test_bpb_rejects_unlisted_product_and_over_receiving():
    """Memverifikasi BPB menolak barang di luar PO dan kuantitas melebihi sisa PO."""
    # 1. Terbitkan PO dengan 10 item
    po_payload = {
        "store_id": 1,
        "supplier_id": 1,
        "expected_delivery_date": str(date.today()),
        "payment_term": "CASH",
        "notes": "PO Validasi BPB",
        "items": [{"product_id": 1, "ordered_qty": 10, "buy_price": 2800}]
    }
    resp = client.post("/api/procurement/orders", json=po_payload)
    assert resp.status_code == 200
    po_id = resp.json()["id"]

    # 2. Coba terima item yang tidak ada di PO (product_id 2) -> Tolak 400
    bad_item_payload = {
        "po_id": po_id,
        "store_id": 1,
        "supplier_id": 1,
        "delivery_note_no": "SJ-BAD-01",
        "items": [{"product_id": 2, "received_qty": 5, "buy_price": 3000}]
    }
    resp_bad = client.post("/api/procurement/receipts", json=bad_item_payload)
    assert resp_bad.status_code == 400
    msg_bad = resp_bad.json().get("error", {}).get("message", "") or resp_bad.json().get("detail", "")
    assert "tidak terdaftar dalam Purchase Order" in msg_bad

    # 3. Coba terima kuantitas melebihi ordered_qty (15 > 10) -> Tolak 400
    over_qty_payload = {
        "po_id": po_id,
        "store_id": 1,
        "supplier_id": 1,
        "delivery_note_no": "SJ-OVER-01",
        "items": [{"product_id": 1, "received_qty": 15, "buy_price": 2800}]
    }
    resp_over = client.post("/api/procurement/receipts", json=over_qty_payload)
    assert resp_over.status_code == 400
    msg_over = resp_over.json().get("error", {}).get("message", "") or resp_over.json().get("detail", "")
    assert "melebihi sisa PO" in msg_over


