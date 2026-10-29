import pytest
import os
from datetime import date
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base, get_db
from app.models import User, Role
from app.auth import get_current_user, require_role
from app.schemas import CustomerCreate, CustomerUpdate
from main import app

TEST_DB_PATH = "test_date_picker_temp.db"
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
fake_admin = User(id=1, username="admin", full_name="Admin Test", is_active=True, role=fake_admin_role)

def mock_get_current_user():
    return fake_admin

client = TestClient(app)

@pytest.fixture(autouse=True)
def setup_and_teardown():
    Base.metadata.create_all(bind=engine)
    db = TestingSessionLocal()
    if not db.query(Role).filter(Role.id == 1).first():
        db.add(Role(id=1, name="Admin"))
    if not db.query(User).filter(User.id == 1).first():
        db.add(User(id=1, username="admin", password_hash="fakehash", full_name="Admin Test", is_active=True, role_id=1))
    db.commit()
    db.close()
    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_current_user] = mock_get_current_user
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

def test_customer_schema_birth_date_flexible_formats():
    # Test 1: None or empty string -> None
    c1 = CustomerCreate(name="Test", phone="081234567801", birth_date="")
    assert c1.birth_date is None

    # Test 2: Standard YYYY-MM-DD
    c2 = CustomerCreate(name="Test", phone="081234567802", birth_date="1995-08-24")
    assert c2.birth_date == date(1995, 8, 24)

    # Test 3: Indonesian DD-MM-YYYY
    c3 = CustomerCreate(name="Test", phone="081234567803", birth_date="24-08-1995")
    assert c3.birth_date == date(1995, 8, 24)

    # Test 4: Slash format DD/MM/YYYY
    c4 = CustomerCreate(name="Test", phone="081234567804", birth_date="24/08/1995")
    assert c4.birth_date == date(1995, 8, 24)

    # Test 5: CustomerUpdate empty string -> None
    u1 = CustomerUpdate(birth_date="")
    assert u1.birth_date is None

def test_customer_api_birth_date_creation():
    payload = {
        "name": "Testing Date Picker",
        "phone": "089911223344",
        "birth_date": "15-05-1992",
        "tier": "REGULAR"
    }
    res = client.post("/api/customers", json=payload)
    assert res.status_code == 200, res.text
    data = res.json()
    assert data["birth_date"] == "1992-05-15"
    assert data["code"].startswith("CUST-")
