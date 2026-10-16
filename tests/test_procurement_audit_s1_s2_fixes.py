import pytest
import uuid
from datetime import date, datetime, timedelta
from decimal import Decimal
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from main import app
from app.database import Base, get_db
from app.models import (
    WarehouseStore, User, Product, ProductStock, Supplier,
    GoodsReceipt, GoodsReceiptDetail, PurchaseReturn, PurchaseReturnDetail,
    PurchaseRequest, PurchaseRequestDetail, PRStatusEnum, Role
)
from app.auth import get_password_hash, create_access_token
from app.seed_data import seed_initial_data
from app.permissions_registry import (
    get_all_registered_permissions,
    get_default_role_permissions
)

test_engine = create_engine(
    "sqlite:///:memory:",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=test_engine)


def override_get_db():
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()


@pytest.fixture(scope="module")
def setup_procurement_env():
    app.dependency_overrides[get_db] = override_get_db
    Base.metadata.create_all(bind=test_engine)
    with TestingSessionLocal() as db:
        seed_initial_data(db, include_sample_products=True)
        admin = db.query(User).filter(User.username == "admin").first()
        if admin:
            admin.password_hash = get_password_hash("admin123")
            db.commit()

    client = TestClient(app)
    login_res = client.post("/api/auth/token", data={"username": "admin", "password": "admin123"})
    token = login_res.json()["access_token"]
    admin_headers = {"Authorization": f"Bearer {token}"}

    yield client, admin_headers

    Base.metadata.drop_all(bind=test_engine)
    app.dependency_overrides.pop(get_db, None)


# =============================================================================
# 1. S1 TESTS: PURCHASE RETURN QTY VALIDATION AGAINST GOODS RECEIPT (BPB)
# =============================================================================
def test_s1_purchase_return_qty_validation_against_receipt(setup_procurement_env):
    """
    S1: create_purchase_return memvalidasi return_qty terhadap kuantitas yang sebenarnya
    diterima di BPB (GoodsReceiptDetail.received_qty) dan akumulasi retur sebelumnya.
    """
    client, admin_headers = setup_procurement_env
    with TestingSessionLocal() as db:
        store = db.query(WarehouseStore).first()
        supp = db.query(Supplier).first()
        user = db.query(User).first()
        prods = db.query(Product).limit(2).all()
        prod_a = prods[0]
        prod_b = prods[1]

        # 1. Buat Bukti Penerimaan Barang (BPB) resmi dengan prod_a = 10 unit
        gr = GoodsReceipt(
            receipt_no=f"BPB-TEST-{uuid.uuid4().hex[:6].upper()}",
            store_id=store.id,
            supplier_id=supp.id,
            user_id=user.id,
            receipt_date=date.today(),
            total_amount=Decimal("100000.00"),
            tax_percent=Decimal("0.00"),
            tax_amount=Decimal("0.00")
        )
        db.add(gr)
        db.flush()

        gr_detail = GoodsReceiptDetail(
            receipt_id=gr.id,
            product_id=prod_a.id,
            received_qty=10,
            buy_price=Decimal("10000.00"),
            subtotal=Decimal("100000.00")
        )
        db.add(gr_detail)

        # Pastikan stok toko cukup banyak untuk uji retur (misal 50 unit)
        p_stk = db.query(ProductStock).filter(
            ProductStock.product_id == prod_a.id,
            ProductStock.warehouse_store_id == store.id
        ).first()
        if not p_stk:
            p_stk = ProductStock(
                product_id=prod_a.id,
                warehouse_store_id=store.id,
                stock_qty=50
            )
            db.add(p_stk)
        else:
            p_stk.stock_qty = 50
        db.commit()

        # Kasus A: Coba retur produk yang tidak ada di BPB ini (prod_b)
        res_not_in_bpb = client.post("/api/procurement/returns", json={
            "store_id": store.id,
            "supplier_id": supp.id,
            "receipt_id": gr.id,
            "reason": "Salah kirim",
            "items": [
                {"product_id": prod_b.id, "return_qty": 2, "buy_price": 10000}
            ]
        }, headers=admin_headers)
        assert res_not_in_bpb.status_code == 400
        msg_a = res_not_in_bpb.json().get("detail") or res_not_in_bpb.json().get("error", {}).get("message", "")
        assert "tidak terdapat pada dokumen penerimaan barang" in msg_a.lower()

        # Kasus B: Coba retur melebihi qty diterima di BPB (minta retur 15, diterima hanya 10)
        res_over = client.post("/api/procurement/returns", json={
            "store_id": store.id,
            "supplier_id": supp.id,
            "receipt_id": gr.id,
            "reason": "Barang cacat",
            "items": [
                {"product_id": prod_a.id, "return_qty": 15, "buy_price": 10000}
            ]
        }, headers=admin_headers)
        assert res_over.status_code == 400
        msg_b = res_over.json().get("detail") or res_over.json().get("error", {}).get("message", "")
        assert "melebihi sisa kuantitas yang dapat diretur" in msg_b.lower()
        assert "15" in msg_b and "10" in msg_b

        # Kasus C: Retur parsial yang sah (6 unit dari 10 unit)
        res_ok_1 = client.post("/api/procurement/returns", json={
            "store_id": store.id,
            "supplier_id": supp.id,
            "receipt_id": gr.id,
            "reason": "Kemasan rusak",
            "items": [
                {"product_id": prod_a.id, "return_qty": 6, "buy_price": 10000}
            ]
        }, headers=admin_headers)
        assert res_ok_1.status_code == 200, res_ok_1.text
        assert "RET-" in res_ok_1.json()["return_no"]

        # Kasus D: Coba retur melebihi sisa (sisa 4 unit, dicoba retur 5 unit)
        res_over_remaining = client.post("/api/procurement/returns", json={
            "store_id": store.id,
            "supplier_id": supp.id,
            "receipt_id": gr.id,
            "reason": "Kardus basah",
            "items": [
                {"product_id": prod_a.id, "return_qty": 5, "buy_price": 10000}
            ]
        }, headers=admin_headers)
        assert res_over_remaining.status_code == 400
        msg_d = res_over_remaining.json().get("detail") or res_over_remaining.json().get("error", {}).get("message", "")
        assert "melebihi sisa kuantitas yang dapat diretur" in msg_d.lower()
        assert "sisa" in msg_d.lower() or "4" in msg_d

        # Kasus E: Retur sisa tepat (4 unit dari 4 unit)
        res_ok_2 = client.post("/api/procurement/returns", json={
            "store_id": store.id,
            "supplier_id": supp.id,
            "receipt_id": gr.id,
            "reason": "Sisa barang rusak",
            "items": [
                {"product_id": prod_a.id, "return_qty": 4, "buy_price": 10000}
            ]
        }, headers=admin_headers)
        assert res_ok_2.status_code == 200, res_ok_2.text

        # Kasus F: Setelah 10/10 diretur, retur berikutnya ditolak karena sudah diretur seluruhnya
        res_all_done = client.post("/api/procurement/returns", json={
            "store_id": store.id,
            "supplier_id": supp.id,
            "receipt_id": gr.id,
            "reason": "Coba retur ke-3",
            "items": [
                {"product_id": prod_a.id, "return_qty": 1, "buy_price": 10000}
            ]
        }, headers=admin_headers)
        assert res_all_done.status_code == 400
        msg_f = res_all_done.json().get("detail") or res_all_done.json().get("error", {}).get("message", "")
        assert "sudah diretur seluruhnya" in msg_f.lower()


# =============================================================================
# 2. S2 TESTS: SEGREGATION OF DUTIES FOR PURCHASE REQUEST APPROVAL
# =============================================================================
def test_s2_purchase_request_approval_permission_registered():
    """
    S2: Memastikan permission key 'purchase_request_approval' terdaftar di registry
    dengan default_roles: ['Admin', 'Supervisor'] (tanpa Warehouse).
    """
    all_keys = [p["key"] for p in get_all_registered_permissions()]
    assert "purchase_request_approval" in all_keys

    # Supervisor mendapatkan purchase_request_approval
    supervisor_perms = get_default_role_permissions("Supervisor")
    assert "purchase_request_approval" in supervisor_perms

    # Warehouse TIDAK boleh memiliki purchase_request_approval secara default
    warehouse_perms = get_default_role_permissions("Warehouse")
    assert "purchase_request" in warehouse_perms
    assert "purchase_request_approval" not in warehouse_perms


def test_s2_segregation_of_duties_enforcement(setup_procurement_env):
    """
    S2: Staf Warehouse dapat mengajukan PR tetapi DITOLAK (HTTP 403) saat mencoba menyetujuinya sendiri.
    Hanya Supervisor / Admin yang dapat menyetujui PR tersebut.
    """
    client, _ = setup_procurement_env
    with TestingSessionLocal() as db:
        store = db.query(WarehouseStore).first()
        supp = db.query(Supplier).first()
        prod = db.query(Product).first()

        # 1. Setup Role Warehouse (hanya punya purchase_request)
        role_warehouse = Role(name=f"WarehouseRole_{uuid.uuid4().hex[:6]}", permissions='["purchase_request"]')
        # 2. Setup Role Supervisor (punya purchase_request_approval)
        role_supervisor = Role(name=f"SupervisorRole_{uuid.uuid4().hex[:6]}", permissions='["purchase_request", "purchase_request_approval"]')
        db.add_all([role_warehouse, role_supervisor])
        db.flush()

        warehouse_user = User(
            username=f"warehouse_{uuid.uuid4().hex[:6]}",
            full_name="Staf Gudang",
            password_hash=get_password_hash("pass123"),
            role_id=role_warehouse.id,
            warehouse_store_id=store.id,
            is_active=True
        )
        supervisor_user = User(
            username=f"supervisor_{uuid.uuid4().hex[:6]}",
            full_name="Kepala Toko / Supervisor",
            password_hash=get_password_hash("pass123"),
            role_id=role_supervisor.id,
            warehouse_store_id=store.id,
            is_active=True
        )
        db.add_all([warehouse_user, supervisor_user])
        db.commit()

        warehouse_token = create_access_token(data={"sub": warehouse_user.username})
        warehouse_headers = {"Authorization": f"Bearer {warehouse_token}"}

        supervisor_token = create_access_token(data={"sub": supervisor_user.username})
        supervisor_headers = {"Authorization": f"Bearer {supervisor_token}"}

        # 3. Warehouse mengajukan PR -> Diizinkan (HTTP 200)
        res_create_pr = client.post("/api/procurement/requests", json={
            "store_id": store.id,
            "supplier_id": supp.id,
            "required_date": str(date.today() + timedelta(days=3)),
            "notes": "Pengajuan stok snack",
            "items": [
                {"product_id": prod.id, "requested_qty": 20, "estimated_price": 5000}
            ]
        }, headers=warehouse_headers)
        assert res_create_pr.status_code == 200, res_create_pr.text
        pr_id = res_create_pr.json()["id"]

        # 4. Warehouse mencoba menyetujui (self-approve) PR tersebut -> DITOLAK (HTTP 403 Forbidden)
        res_self_appr = client.put(f"/api/procurement/requests/{pr_id}/approve", json={
            "status": "APPROVED",
            "notes": "Self-approval dilarang!"
        }, headers=warehouse_headers)
        assert res_self_appr.status_code == 403

        # 5. Supervisor menyetujui PR tersebut -> Diizinkan (HTTP 200)
        res_appr_ok = client.put(f"/api/procurement/requests/{pr_id}/approve", json={
            "status": "APPROVED",
            "notes": "Disetujui oleh Supervisor"
        }, headers=supervisor_headers)
        assert res_appr_ok.status_code == 200, res_appr_ok.text

        # Verifikasi status di DB
        db.expire_all()
        pr_record = db.query(PurchaseRequest).filter(PurchaseRequest.id == pr_id).first()
        assert pr_record.status == PRStatusEnum.APPROVED
        assert pr_record.approver_id == supervisor_user.id
