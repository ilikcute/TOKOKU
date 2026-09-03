import os
import pytest
from decimal import Decimal
from datetime import date, datetime
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from main import app
from app.database import Base, engine, get_db, ensure_schema_migrations
from app.models import (
    User, StoreTypeEnum, WarehouseStore, Supplier, Customer, Product, ProductStock,
    AccountsPayable, AccountsReceivable, DebtStatusEnum, PaymentMethodEnum
)
from app.auth import get_password_hash
from app.seed_data import seed_initial_data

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
def auth_client():
    app.dependency_overrides[get_db] = override_get_db
    Base.metadata.create_all(bind=test_engine)
    with TestingSessionLocal() as db:
        seed_initial_data(db, include_sample_products=True)
        admin_user = db.query(User).filter(User.username == "admin").first()
        if admin_user:
            admin_user.password_hash = get_password_hash("admin123")
            db.commit()

    client = TestClient(app)
    login_res = client.post("/api/auth/token", data={"username": "admin", "password": "admin123"})
    if login_res.status_code == 200:
        token = login_res.json()["access_token"]
        yield client, {"Authorization": f"Bearer {token}"}
    else:
        raise RuntimeError(f"Failed to obtain admin auth token in fixture: {login_res.text}")

    Base.metadata.drop_all(bind=test_engine)
    app.dependency_overrides.pop(get_db, None)


def test_composite_indexes_exist():
    """Memverifikasi bahwa composite index idx_trx_created_id dan idx_td_trx_prod terdaftar pada skema database"""
    ensure_schema_migrations()
    with engine.connect() as conn:
        inspector = inspect(conn)
        trx_indexes = [idx["name"] for idx in inspector.get_indexes("transactions")]
        assert "idx_trx_created_id" in trx_indexes, f"idx_trx_created_id tidak ditemukan di transactions: {trx_indexes}"

        td_indexes = [idx["name"] for idx in inspector.get_indexes("transaction_details")]
        assert "idx_td_trx_prod" in td_indexes, f"idx_td_trx_prod tidak ditemukan di transaction_details: {td_indexes}"


def test_dead_code_endpoints_removed(auth_client):
    """Memverifikasi bahwa legacy dead code endpoints /replenishment dan /purchase-receipt telah dihapus (404/405)"""
    client, headers = auth_client
    res_repl = client.post("/api/inventory/replenishment", json={}, headers=headers)
    assert res_repl.status_code in (404, 405), f"Expected 404/405, got {res_repl.status_code}"

    res_rcpt = client.post("/api/inventory/purchase-receipt", json={"items": []}, headers=headers)
    assert res_rcpt.status_code in (404, 405), f"Expected 404/405, got {res_rcpt.status_code}"


def test_negative_penalty_amount_rejected_on_ap_and_ar(auth_client):
    """Memverifikasi bahwa penalty_amount bernilai negatif ditolak dengan HTTP 400 Bad Request"""
    client, headers = auth_client
    with TestingSessionLocal() as db:
        # Setup AP
        store = db.query(WarehouseStore).first()
        supp = db.query(Supplier).first()
        cust = db.query(Customer).first()
        user = db.query(User).filter(User.username == "admin").first()

        ap = AccountsPayable(
            payable_no=f"AP-TEST-PENALTY-{datetime.now().strftime('%Y%m%d%H%M%S')}",
            store_id=store.id,
            supplier_id=supp.id,
            invoice_date=date.today(),
            due_date=date.today(),
            total_amount=Decimal("500000.00"),
            paid_amount=Decimal("0.00"),
            discount_amount=Decimal("0.00"),
            remaining_amount=Decimal("500000.00"),
            status=DebtStatusEnum.UNPAID,
            created_by=user.id
        )
        db.add(ap)

        ar = AccountsReceivable(
            receivable_no=f"AR-TEST-PENALTY-{datetime.now().strftime('%Y%m%d%H%M%S')}",
            store_id=store.id,
            customer_id=cust.id if cust else None,
            customer_name="Customer Test Penalty",
            transaction_date=date.today(),
            due_date=date.today(),
            total_amount=Decimal("300000.00"),
            paid_amount=Decimal("0.00"),
            discount_amount=Decimal("0.00"),
            penalty_amount=Decimal("0.00"),
            remaining_amount=Decimal("300000.00"),
            status=DebtStatusEnum.UNPAID,
            created_by=user.id
        )
        db.add(ar)
        db.commit()
        db.refresh(ap)
        db.refresh(ar)
        ap_id = ap.id
        ar_id = ar.id

    # 1. Test AP Negative Penalty (Ditolak oleh Pydantic/Router dengan 400 atau 422 Unprocessable Entity)
    pay_res = client.post(f"/api/accounting/payables/{ap_id}/installments", json={
        "amount": 100000.0,
        "penalty_amount": -5000.0
    }, headers=headers)
    assert pay_res.status_code in (400, 422)

    # 2. Test AR Negative Penalty (Ditolak oleh Pydantic/Router dengan 400 atau 422 Unprocessable Entity)
    rec_res = client.post(f"/api/accounting/receivables/{ar_id}/installments", json={
        "amount": 100000.0,
        "penalty_amount": -10000.0
    }, headers=headers)
    assert rec_res.status_code in (400, 422)


def test_pos_transactions_server_side_pagination(auth_client):
    """Memverifikasi server-side pagination pada GET /api/pos/transactions"""
    client, headers = auth_client

    # 1. Default without page parameter -> backward compatible flat list
    res_flat = client.get("/api/pos/transactions?store_id=173", headers=headers)
    assert res_flat.status_code == 200
    data_flat = res_flat.json()
    assert isinstance(data_flat, list)

    # 2. Paginated with page & limit parameter -> Paginated Envelope
    res_page = client.get("/api/pos/transactions?store_id=173&page=1&limit=5", headers=headers)
    assert res_page.status_code == 200
    data_page = res_page.json()
    assert isinstance(data_page, dict)
    assert "total_count" in data_page
    assert "page" in data_page
    assert "limit" in data_page
    assert "total_pages" in data_page
    assert "items" in data_page
    assert data_page["page"] == 1
    assert data_page["limit"] == 5
    assert len(data_page["items"]) <= 5


def test_products_server_side_pagination(auth_client):
    """Memverifikasi server-side pagination pada GET /api/products"""
    client, headers = auth_client

    res_flat = client.get("/api/products?limit=5", headers=headers)
    assert res_flat.status_code == 200
    assert isinstance(res_flat.json(), list)

    res_page = client.get("/api/products?page=1&limit=5", headers=headers)
    assert res_page.status_code == 200
    data_page = res_page.json()
    assert isinstance(data_page, dict)
    assert "total_count" in data_page
    assert "page" in data_page
    assert "limit" in data_page
    assert "total_pages" in data_page
    assert "items" in data_page
    assert data_page["page"] == 1
    assert data_page["limit"] == 5
    assert len(data_page["items"]) <= 5


def test_procurement_receipts_server_side_pagination(auth_client):
    """Memverifikasi server-side pagination pada GET /api/procurement/receipts"""
    client, headers = auth_client

    # 1. Without page parameter -> backward compatible flat list
    res_flat = client.get("/api/procurement/receipts", headers=headers)
    assert res_flat.status_code == 200
    assert isinstance(res_flat.json(), list)

    # 2. With page & limit parameter -> Paginated Envelope
    res_page = client.get("/api/procurement/receipts?page=1&limit=5", headers=headers)
    assert res_page.status_code == 200
    data_page = res_page.json()
    assert isinstance(data_page, dict)
    assert "total_count" in data_page
    assert "page" in data_page
    assert "limit" in data_page
    assert "total_pages" in data_page
    assert "items" in data_page
    assert data_page["page"] == 1
    assert data_page["limit"] == 5


def test_accounting_payables_and_receivables_pagination(auth_client):
    """Memverifikasi server-side pagination pada GET /api/accounting/payables & /receivables"""
    client, headers = auth_client

    # AP Pagination
    res_ap = client.get("/api/accounting/payables?page=1&limit=5", headers=headers)
    assert res_ap.status_code == 200
    data_ap = res_ap.json()
    assert isinstance(data_ap, dict)
    assert "total_count" in data_ap
    assert "page" in data_ap
    assert "items" in data_ap
    assert len(data_ap["items"]) <= 5

    # AR Pagination
    res_ar = client.get("/api/accounting/receivables?page=1&limit=5", headers=headers)
    assert res_ar.status_code == 200
    data_ar = res_ar.json()
    assert isinstance(data_ar, dict)
    assert "total_count" in data_ar
    assert "page" in data_ar
    assert "items" in data_ar
    assert len(data_ar["items"]) <= 5


def test_pagination_edge_cases_validation(auth_client):
    """Memverifikasi validasi parameter paginasi edge-case (page=0, page < 0, limit=0, limit > 500) -> 422 Unprocessable Entity"""
    client, headers = auth_client

    # 1. page=0
    res_zero = client.get("/api/pos/transactions?page=0&limit=10", headers=headers)
    assert res_zero.status_code == 422, f"Expected 422, got {res_zero.status_code}"

    # 2. negative page
    res_neg = client.get("/api/procurement/receipts?page=-1&limit=10", headers=headers)
    assert res_neg.status_code == 422, f"Expected 422, got {res_neg.status_code}"

    # 3. limit=0
    res_lim_zero = client.get("/api/accounting/payables?page=1&limit=0", headers=headers)
    assert res_lim_zero.status_code == 422, f"Expected 422, got {res_lim_zero.status_code}"

    # 4. limit exceeding maximum (le=500)
    res_lim_max = client.get("/api/accounting/receivables?page=1&limit=501", headers=headers)
    assert res_lim_max.status_code == 422, f"Expected 422, got {res_lim_max.status_code}"


def test_pagination_edge_cases_defaults_and_boundaries(auth_client):
    """Memverifikasi perilaku default paginasi:
    - page dikirim tanpa limit -> default limit=50 dan format envelope
    - limit dikirim tanpa page -> flat list terpotong
    - page melebihi total_pages -> items kosong [] dengan total_count & total_pages akurat
    """
    client, headers = auth_client

    # 1. page dikirim tanpa limit -> default ke limit=50 & envelope
    res_no_limit = client.get("/api/pos/transactions?store_id=173&page=1", headers=headers)
    assert res_no_limit.status_code == 200
    data = res_no_limit.json()
    assert isinstance(data, dict)
    assert data["page"] == 1
    assert data["limit"] == 50
    assert "total_count" in data
    assert "total_pages" in data
    assert isinstance(data["items"], list)

    # 2. limit dikirim tanpa page -> format flat list
    res_limit_only = client.get("/api/pos/transactions?store_id=173&limit=2", headers=headers)
    assert res_limit_only.status_code == 200
    data_list = res_limit_only.json()
    assert isinstance(data_list, list)
    assert len(data_list) <= 2

    # 3. page jauh melebihi batas (misal page=999999) -> items=[]
    res_out_bounds = client.get("/api/pos/transactions?store_id=173&page=999999&limit=10", headers=headers)
    assert res_out_bounds.status_code == 200
    data_oob = res_out_bounds.json()
    assert data_oob["page"] == 999999
    assert data_oob["items"] == []
    assert data_oob["total_count"] >= 0

