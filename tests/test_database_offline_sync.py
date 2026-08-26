import pytest
import os
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base, get_db
from app.models import (
    Role, User, WarehouseStore, StoreTypeEnum, Category, Unit,
    Supplier, Customer, CustomerTierEnum, Product, ProductStock
)
from app.auth import get_current_user
from app.sync_service import get_sync_status, sync_mysql_to_sqlite_mirror
from main import app

TEST_DB_PATH = "test_sync_temp.db"
TEST_DATABASE_URL = f"sqlite:///{TEST_DB_PATH}"

engine = create_engine(TEST_DATABASE_URL, connect_args={"check_same_thread": False})
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

def override_get_db():
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()

fake_admin_role = Role(id=1, name="Admin")
fake_admin = User(id=1, username="admin", full_name="Admin Test", role=fake_admin_role, is_active=True)

def override_require_admin():
    return fake_admin

@pytest.fixture(scope="module", autouse=True)
def setup_database():
    Base.metadata.create_all(bind=engine)
    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_current_user] = override_require_admin

    # Seed minimal data if not present
    db = TestingSessionLocal()
    role = db.query(Role).first()
    if not role:
        role = Role(name="Admin", permissions="ALL")
        db.add(role)
        db.commit()

    user = db.query(User).first()
    if not user:
        user = User(username="admin", password_hash="hash123", full_name="Administrator", role_id=role.id)
        db.add(user)

    store = db.query(WarehouseStore).first()
    if not store:
        store = WarehouseStore(code="TKO-01", name="Toko Utama", type=StoreTypeEnum.STORE)
        db.add(store)

    cat = db.query(Category).first()
    if not cat:
        cat = Category(name="Makanan Ringan")
        db.add(cat)

    unit = db.query(Unit).first()
    if not unit:
        unit = Unit(code="PCS", name="Pieces")
        db.add(unit)

    supp = db.query(Supplier).first()
    if not supp:
        supp = Supplier(code="SUP01", name="PT Distributor Makmur", phone="08123456789")
        db.add(supp)

    cust = db.query(Customer).first()
    if not cust:
        cust = Customer(code="CUST-001", name="Budi Santoso", phone="081299998888", tier=CustomerTierEnum.REGULAR)
        db.add(cust)

    prod = db.query(Product).first()
    if not prod:
        prod = Product(
            sku="SKU-SYNC-01", barcode="8991234567899", name="Keripik Singkong Balado",
            category_id=cat.id, unit_id=unit.id, buy_price=5000, sell_price=8000, is_active=True
        )
        db.add(prod)

    db.commit()
    db.close()

    yield

    app.dependency_overrides.pop(get_db, None)
    app.dependency_overrides.pop(get_current_user, None)
    Base.metadata.drop_all(bind=engine)
    engine.dispose()
    if os.path.exists(TEST_DB_PATH):
        try:
            os.remove(TEST_DB_PATH)
        except Exception:
            pass

def test_sync_status_endpoint():
    client = TestClient(app)
    response = client.get("/api/sync/status")
    assert response.status_code == 200, response.text
    data = response.json()
    assert "current_engine" in data
    assert "is_offline_mode" in data
    assert "pending_offline_trxs" in data
    assert "sqlite_path" in data

def test_sync_service_status_function():
    status_data = get_sync_status()
    assert isinstance(status_data, dict)
    assert "current_engine" in status_data
    assert "pending_offline_trxs" in status_data
