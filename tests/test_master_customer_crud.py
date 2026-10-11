import pytest
import os
from datetime import date, datetime
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base, get_db
from app.models import Customer, CustomerTierEnum, User, Role
from app.auth import get_current_user, require_role
from main import app

TEST_DB_PATH = "test_customer_temp.db"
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

def override_require_admin():
    return fake_admin

client = TestClient(app)

@pytest.fixture(scope="module", autouse=True)
def setup_database():
    Base.metadata.create_all(bind=engine)
    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_current_user] = override_require_admin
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

def get_error_msg(res):
    body = res.json()
    if isinstance(body, dict):
        if "error" in body and isinstance(body["error"], dict):
            return str(body["error"].get("message", ""))
        return str(body.get("detail", ""))
    return str(body)

def test_create_customer_and_unique_phone_validation():
    # 1. Create first customer (Budi Santoso)
    payload1 = {
        "name": "Budi Santoso",
        "phone": "0812-3456-7890",
        "email": "budi@example.com",
        "id_card_number": "3301012345670001",
        "gender": "L",
        "city": "Semarang",
        "tier": "SILVER",
        "points_balance": 150,
        "notes": "Pelanggan VIP Toko Utama"
    }
    res1 = client.post("/api/customers", json=payload1)
    assert res1.status_code == 200, res1.text
    data1 = res1.json()
    assert data1["name"] == "Budi Santoso"
    assert data1["phone"] == "081234567890" # Normalized
    assert data1["tier"] == "SILVER"
    assert data1["discount_percent"] == 2.0 # Auto default for SILVER
    assert data1["points_balance"] == 150
    assert data1["code"].startswith("CUST-")

    # 2. Attempt to create second customer with SAME phone (+62 format) -> MUST FAIL (Anti-Duplication)
    payload_dup = {
        "name": "Budi Santoso Duplikat",
        "phone": "+6281234567890", # Same phone normalized
        "city": "Semarang"
    }
    res_dup = client.post("/api/customers", json=payload_dup)
    assert res_dup.status_code == 400
    assert "sudah terdaftar" in get_error_msg(res_dup).lower()

    # 3. Create second customer (Siti Rahma - Gold Member)
    payload2 = {
        "name": "Siti Rahma",
        "phone": "0856-9876-5432",
        "email": "siti@example.com",
        "gender": "P",
        "city": "Surabaya",
        "tier": "GOLD",
        "points_balance": 500
    }
    res2 = client.post("/api/customers", json=payload2)
    assert res2.status_code == 200
    data2 = res2.json()
    assert data2["name"] == "Siti Rahma"
    assert data2["tier"] == "GOLD"
    assert data2["discount_percent"] == 5.0 # Auto default for GOLD

def test_list_customers_and_filtering():
    # 1. List all customers
    res = client.get("/api/customers")
    assert res.status_code == 200
    items = res.json()
    assert len(items) >= 2

    # 2. Search query by name
    res_search = client.get("/api/customers?q=siti")
    assert res_search.status_code == 200
    assert len(res_search.json()) == 1
    assert res_search.json()[0]["name"] == "Siti Rahma"

    # 3. Filter by Tier
    res_tier = client.get("/api/customers?tier=SILVER")
    assert res_tier.status_code == 200
    assert len(res_tier.json()) == 1
    assert res_tier.json()[0]["name"] == "Budi Santoso"

def test_lookup_customer_by_phone_and_code():
    # 1. Lookup by phone
    res_phone = client.get("/api/customers/lookup/search?q=081234567890")
    assert res_phone.status_code == 200
    assert res_phone.json()["name"] == "Budi Santoso"

    # 2. Lookup non-existent
    res_none = client.get("/api/customers/lookup/search?q=089999999999")
    assert res_none.status_code == 404

def test_adjust_loyalty_points():
    # 1. Get first customer ID
    res = client.get("/api/customers?q=budi")
    cust_id = res.json()[0]["id"]
    initial_pts = res.json()[0]["points_balance"]

    # 2. Add points (+100)
    adj_payload = {
        "points_delta": 100,
        "reason": "Bonus Ulang Tahun Toko"
    }
    res_adj = client.post(f"/api/customers/{cust_id}/adjust-points", json=adj_payload)
    assert res_adj.status_code == 200
    assert res_adj.json()["points_balance"] == initial_pts + 100

    # 3. Deduct points (-50)
    deduct_payload = {
        "points_delta": -50,
        "reason": "Penukaran Voucher Diskon Rp 50.000"
    }
    res_deduct = client.post(f"/api/customers/{cust_id}/adjust-points", json=deduct_payload)
    assert res_deduct.status_code == 200
    assert res_deduct.json()["points_balance"] == initial_pts + 50

    # 4. Attempt to deduct excessive points -> MUST FAIL
    over_payload = {
        "points_delta": -99999,
        "reason": "Tarik Poin Berlebih"
    }
    res_over = client.post(f"/api/customers/{cust_id}/adjust-points", json=over_payload)
    assert res_over.status_code == 400
    assert "tidak mencukupi" in get_error_msg(res_over).lower()

def test_update_and_delete_customer():
    res = client.get("/api/customers?q=siti")
    cust_id = res.json()[0]["id"]

    # Update Siti to Platinum
    upd_payload = {
        "tier": "PLATINUM",
        "discount_percent": 10.0,
        "city": "Jakarta Pusat"
    }
    res_upd = client.put(f"/api/customers/{cust_id}", json=upd_payload)
    assert res_upd.status_code == 200
    assert res_upd.json()["tier"] == "PLATINUM"
    assert res_upd.json()["discount_percent"] == 10.0
    assert res_upd.json()["city"] == "Jakarta Pusat"

    # Soft Delete
    res_del = client.delete(f"/api/customers/{cust_id}")
    assert res_del.status_code == 200

    # Verify excluded from ACTIVE list by default (soft-deleted -> is_active=False)
    res_active = client.get("/api/customers?is_active=true")
    active_names = [c["name"] for c in res_active.json()]
    assert "Siti Rahma" not in active_names

    # Verify the soft-deleted customer still visible when fetching inactive
    res_inactive = client.get("/api/customers?is_active=false")
    inactive_names = [c["name"] for c in res_inactive.json()]
    assert "Siti Rahma" in inactive_names


def test_recalculate_customer_stats_endpoints():
    # 1. Get first customer
    res = client.get("/api/customers?q=budi")
    cust_id = res.json()[0]["id"]

    # 2. Test single customer recalculation endpoint
    res_recalc = client.post(f"/api/customers/{cust_id}/recalculate-stats")
    assert res_recalc.status_code == 200
    assert "total_spent" in res_recalc.json()
    assert "points_balance" in res_recalc.json()

    # 3. Test bulk recalculate endpoint
    res_bulk = client.post("/api/customers/recalculate-all")
    assert res_bulk.status_code == 200
    assert "Berhasil" in res_bulk.json()["message"]

