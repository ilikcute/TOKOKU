import pytest
import os
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from datetime import datetime, date

from app.database import Base, get_db
from app.models import (
    User, Role, WarehouseStore, StoreTypeEnum, Transaction, TransactionDetail,
    Product, PaymentMethodEnum, ShiftLog, ShiftStatusEnum
)
from app.auth import get_current_user
from main import app

TEST_DB_PATH = "test_dashboard_temp.db"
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
fake_admin = User(id=1, username="admin", full_name="Administrator", is_active=True, role=fake_admin_role)

def override_get_current_user():
    return fake_admin

@pytest.fixture(scope="module", autouse=True)
def setup_db():
    if os.path.exists(TEST_DB_PATH):
        try:
            os.remove(TEST_DB_PATH)
        except Exception:
            pass
    Base.metadata.create_all(bind=engine)
    db = TestingSessionLocal()

    # Create Role & User
    role = Role(id=1, name="Admin", description="Admin Role", permissions="ALL")
    db.add(role)
    db.commit()

    user = User(
        id=1,
        username="admin",
        password_hash="xxx",
        full_name="Administrator",
        role_id=role.id,
        is_active=True
    )
    db.add(user)

    store = WarehouseStore(id=1, code="TK01", name="Toko Utama", address="Jl. Utama", type=StoreTypeEnum.STORE)
    db.add(store)
    db.commit()

    shift = ShiftLog(
        id=1,
        shift_number="SH-001",
        user_id=user.id,
        store_id=store.id,
        register_no="POS-01",
        initial_cash_float=100000,
        status=ShiftStatusEnum.OPEN
    )
    db.add(shift)
    db.commit()

    product = Product(
        id=1,
        sku="PRD-001",
        barcode="8991234567890",
        name="Kopi Susu Espresso",
        category_id=None,
        unit_id=None,
        buy_price=8000,
        sell_price=12000,
        is_active=True
    )
    db.add(product)
    db.commit()

    trx = Transaction(
        id=1,
        transaction_no="TRX-20260825-0001",
        shift_id=shift.id,
        store_id=store.id,
        user_id=user.id,
        subtotal=24000,
        discount_promo=0,
        tax=0,
        grand_total=24000,
        payment_method=PaymentMethodEnum.CASH,
        pay_amount=50000,
        change_amount=26000,
        status="COMPLETED",
        created_at=datetime.now()
    )
    db.add(trx)
    db.commit()

    detail = TransactionDetail(
        transaction_id=trx.id,
        product_id=product.id,
        qty=2,
        sell_price=12000,
        discount_amount=0,
        subtotal=24000
    )
    db.add(detail)
    db.commit()
    db.close()

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_current_user] = override_get_current_user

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

def test_get_dashboard_summary_endpoint():
    client = TestClient(app)
    response = client.get("/api/dashboard/summary?store_id=1")
    assert response.status_code == 200, response.text
    data = response.json()
    assert "today_sales" in data
    assert data["today_sales"] == 24000.0
    assert "today_return_amount" in data
    assert data["today_return_amount"] == 0.0
    assert "today_return_count" in data
    assert data["today_return_count"] == 0
    assert "hourly_sales" in data
    assert len(data["hourly_sales"]) == 16
    assert "top_selling_products" in data
    assert len(data["top_selling_products"]) >= 1
    assert "recent_transactions" in data
    assert len(data["recent_transactions"]) == 1
    assert data["recent_transactions"][0]["transaction_no"] == "TRX-20260825-0001"
    assert data["recent_transactions"][0]["discount"] == 0.0
