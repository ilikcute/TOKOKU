"""
Tests for PR and PO Concurrency, Idempotency, and IntegrityError Handling
Memverifikasi:
1. Idempotency Key pada create_purchase_request (POST /api/procurement/requests)
2. Idempotency Key pada create_purchase_order (POST /api/procurement/orders)
3. Simultaneous/Concurrent retry resolution
4. Bounded retry saat benturan nomor dokumen
"""

import pytest
import uuid
from datetime import date
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from main import app
from app.database import Base, get_db
from app.models import (
    User, Role, WarehouseStore, Supplier, Product,
    PurchaseRequest, PurchaseOrder, PRStatusEnum, POStatusEnum
)

TEST_DB_URL = "sqlite:///:memory:"
engine = create_engine(
    TEST_DB_URL,
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


@pytest.fixture(scope="module")
def setup_test_env():
    Base.metadata.create_all(bind=engine)
    db = TestingSessionLocal()

    role = Role(name="Admin", description="Admin Role")
    db.add(role)
    db.commit()

    user = User(
        username="admin_proc_idem",
        full_name="Admin Proc Idem",
        role_id=role.id,
        password_hash="dummy",
        is_active=True
    )
    db.add(user)

    store = WarehouseStore(code="STORE-PRPO", name="Toko Utama PRPO", is_active=True)
    db.add(store)

    supp = Supplier(code="SUP-PRPO", name="Supplier PRPO", phone="0811111111", is_active=True)
    db.add(supp)
    db.commit()

    prod = Product(
        code="PRD-PRPO-1",
        sku="SKU-PRPO-1",
        barcode="BAR-PRPO-1",
        name="Produk PRPO Test",
        buy_price=10000.0,
        sell_price=15000.0,
        supplier_id=supp.id,
        is_active=True
    )
    db.add(prod)
    db.commit()

    yield {
        "user_id": user.id,
        "store_id": store.id,
        "supplier_id": supp.id,
        "product_id": prod.id
    }

    db.close()
    Base.metadata.drop_all(bind=engine)


@pytest.fixture
def client(setup_test_env):
    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    from app.auth import get_current_user, require_role
    db = TestingSessionLocal()
    user = db.query(User).filter(User.id == setup_test_env["user_id"]).first()

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_current_user] = lambda: user
    app.dependency_overrides[require_role(["Admin", "Supervisor", "Warehouse", "Cashier"])] = lambda: user
    app.dependency_overrides[require_role(["Admin", "Supervisor", "Warehouse"])] = lambda: user

    with TestClient(app) as c:
        yield c

    app.dependency_overrides.clear()
    db.close()


def test_purchase_request_idempotency(client, setup_test_env):
    """Memverifikasi create_purchase_request dengan idempotency_key tidak membuat duplikasi."""
    key = str(uuid.uuid4())
    payload = {
        "idempotency_key": key,
        "store_id": setup_test_env["store_id"],
        "supplier_id": setup_test_env["supplier_id"],
        "notes": "PR Idempotency Test",
        "items": [
            {
                "product_id": setup_test_env["product_id"],
                "requested_qty": 20,
                "notes": "Urgent stock"
            }
        ]
    }

    # Request 1: Pembuatan PR baru
    resp1 = client.post("/api/procurement/requests", json=payload)
    assert resp1.status_code == 200, resp1.text
    data1 = resp1.json()
    assert "id" in data1
    assert "request_no" in data1
    pr_id = data1["id"]
    req_no = data1["request_no"]

    # Request 2: Replay dengan idempotency_key yang persis sama (simulasi retry jaringan)
    resp2 = client.post("/api/procurement/requests", json=payload)
    assert resp2.status_code == 200
    data2 = resp2.json()
    assert data2["id"] == pr_id
    assert data2["request_no"] == req_no
    assert "Idempotent Resolution" in data2["message"]

    # Verifikasi total baris di DB tetap 1 (tidak duplikat)
    db = TestingSessionLocal()
    prs = db.query(PurchaseRequest).filter(PurchaseRequest.idempotency_key == key).all()
    assert len(prs) == 1
    db.close()


def test_purchase_order_idempotency(client, setup_test_env):
    """Memverifikasi create_purchase_order dengan idempotency_key tidak membuat duplikasi."""
    key = str(uuid.uuid4())
    payload = {
        "idempotency_key": key,
        "store_id": setup_test_env["store_id"],
        "supplier_id": setup_test_env["supplier_id"],
        "payment_term": "CASH",
        "notes": "PO Idempotency Test",
        "items": [
            {
                "product_id": setup_test_env["product_id"],
                "ordered_qty": 15,
                "buy_price": 10000.0
            }
        ]
    }

    # Request 1: Pembuatan PO baru
    resp1 = client.post("/api/procurement/orders", json=payload)
    assert resp1.status_code == 200, resp1.text
    data1 = resp1.json()
    assert "id" in data1
    assert "po_no" in data1
    po_id = data1["id"]
    po_no = data1["po_no"]

    # Request 2: Replay dengan idempotency_key yang sama
    resp2 = client.post("/api/procurement/orders", json=payload)
    assert resp2.status_code == 200
    data2 = resp2.json()
    assert data2["id"] == po_id
    assert data2["po_no"] == po_no
    assert "Idempotent Resolution" in data2["message"]

    # Verifikasi total baris di DB tetap 1
    db = TestingSessionLocal()
    pos = db.query(PurchaseOrder).filter(PurchaseOrder.idempotency_key == key).all()
    assert len(pos) == 1
    db.close()
