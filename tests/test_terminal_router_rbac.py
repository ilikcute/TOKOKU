"""
Unit Tests for POS Terminal Router RBAC & Security (app/routers/terminal_router.py)
Memverifikasi:
1. Kasir / role non-Admin/Supervisor ditolak (HTTP 403 Forbidden) saat membaca info jaringan stasiun.
2. Admin & Supervisor diizinkan (HTTP 200 OK) mengakses daftar dan detail stasiun.
"""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from main import app
from app.database import Base, get_db
from app.models import POSTerminal, WarehouseStore, User, Role
from app.auth import get_current_user

TEST_DB_URL = "sqlite:///:memory:"
engine = create_engine(TEST_DB_URL, connect_args={"check_same_thread": False}, poolclass=StaticPool)
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

def override_get_db():
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()


@pytest.fixture(scope="module")
def setup_terminal_env():
    Base.metadata.create_all(bind=engine)
    db = TestingSessionLocal()

    role_admin = Role(id=1, name="Admin", description="Administrator")
    role_spv = Role(id=2, name="Supervisor", description="Supervisor")
    role_cashier = Role(id=3, name="Cashier", description="Kasir Toko")

    user_admin = User(id=1, username="admin_term", password_hash="hash1", full_name="Admin Term", role_id=1, role=role_admin, is_active=True)
    user_spv = User(id=2, username="spv_term", password_hash="hash2", full_name="Spv Term", role_id=2, role=role_spv, is_active=True)
    user_cashier = User(id=3, username="cashier_term", password_hash="hash3", full_name="Cashier Term", role_id=3, role=role_cashier, is_active=True)

    store = WarehouseStore(id=1, code="STORE-01", name="Toko Pusat Term", is_active=True)
    db.add(store)

    term = POSTerminal(
        id=1,
        code="POS-01",
        name="Kasir Utama",
        store_id=1,
        type="KASIR_STANDALONE",
        hostname="POS-STATION-01",
        ip_address="192.168.1.101",
        mac_address="00:1A:2B:3C:4D:5E",
        is_active=True
    )
    db.add(term)
    db.commit()
    db.close()

    app.dependency_overrides[get_db] = override_get_db
    yield {
        "admin": user_admin,
        "spv": user_spv,
        "cashier": user_cashier
    }
    app.dependency_overrides.pop(get_db, None)
    app.dependency_overrides.pop(get_current_user, None)
    Base.metadata.drop_all(bind=engine)


def test_cashier_denied_from_reading_terminals_network_info(setup_terminal_env):
    """Memverifikasi role Kasir ditolak saat mencoba membaca info terminal / jaringan stasiun POS."""
    cashier_user = setup_terminal_env["cashier"]
    app.dependency_overrides[get_current_user] = lambda: cashier_user
    client = TestClient(app)

    # 1. GET all terminals -> 403 Forbidden
    res_list = client.get("/api/terminals")
    assert res_list.status_code == 403

    # 2. GET terminal detail -> 403 Forbidden
    res_detail = client.get("/api/terminals/1")
    assert res_detail.status_code == 403


def test_admin_and_supervisor_allowed_to_read_terminals(setup_terminal_env):
    """Memverifikasi Admin & Supervisor dapat mengakses data stasiun POS."""
    client = TestClient(app)

    # 1. Test Admin
    admin_user = setup_terminal_env["admin"]
    app.dependency_overrides[get_current_user] = lambda: admin_user

    res_admin_list = client.get("/api/terminals")
    assert res_admin_list.status_code == 200
    assert len(res_admin_list.json()) >= 1
    assert res_admin_list.json()[0]["ip_address"] == "192.168.1.101"

    res_admin_detail = client.get("/api/terminals/1")
    assert res_admin_detail.status_code == 200
    assert res_admin_detail.json()["mac_address"] == "00:1A:2B:3C:4D:5E"

    # 2. Test Supervisor
    spv_user = setup_terminal_env["spv"]
    app.dependency_overrides[get_current_user] = lambda: spv_user

    res_spv_list = client.get("/api/terminals")
    assert res_spv_list.status_code == 200

    res_spv_detail = client.get("/api/terminals/1")
    assert res_spv_detail.status_code == 200
