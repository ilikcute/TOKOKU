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
    db = TestingSessionLocal()
    r = Role(id=1, name="Admin", description="Admin Role")
    db.add(r)
    db.commit()
    u = User(id=1, username="admin", full_name="Admin Test", password_hash="dummy", role_id=1, is_active=True)
    db.add(u)
    db.commit()
    db.close()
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
    assert data1["discount_percent"] == 0.0 # Retail member discount is 0.0 (tier benefits are wholesale based)
    assert data1["spend_per_point"] == 5000.0 # Smart hybrid default for SILVER
    assert data1["points_balance"] == 0 # Initial points always 0 for fraud protection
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
    assert data2["discount_percent"] == 0.0 # Retail member discount is 0.0 (tier benefits are wholesale based)
    assert data2["spend_per_point"] == 2000.0 # Smart hybrid default for GOLD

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

    # Update Siti to Platinum with custom spend_per_point
    upd_payload = {
        "tier": "PLATINUM",
        "spend_per_point": 1500.0,
        "discount_percent": 10.0,
        "city": "Jakarta Pusat"
    }
    res_upd = client.put(f"/api/customers/{cust_id}", json=upd_payload)
    assert res_upd.status_code == 200
    assert res_upd.json()["tier"] == "PLATINUM"
    assert res_upd.json()["discount_percent"] == 0.0
    assert res_upd.json()["spend_per_point"] == 1500.0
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

    # 3. Test bulk recalculate endpoint (synchronous & chunked batch mode)
    res_bulk = client.post("/api/customers/recalculate-all?chunk_size=5")
    assert res_bulk.status_code == 200
    assert "Berhasil" in res_bulk.json()["message"]
    assert "count" in res_bulk.json()

    # 4. Test bulk recalculate async background task mode
    res_async = client.post("/api/customers/recalculate-all?async_mode=true")
    assert res_async.status_code == 200
    assert res_async.json()["status"] == "PROCESSING"
    assert res_async.json()["async_mode"] is True
    assert "dijadwalkan" in res_async.json()["message"].lower()


def test_adjust_customer_points_row_lock(monkeypatch):
    """
    Memverifikasi bahwa endpoint adjust_customer_points menggunakan pessimistic row locking (.with_for_update())
    saat mengambil objek Customer untuk mencegah race condition / lost update,
    konsisten dengan recalculate_customer_stats.
    """
    from sqlalchemy.orm import Query

    with_for_update_called = []
    original_with_for_update = Query.with_for_update

    def mocked_with_for_update(self, *args, **kwargs):
        with_for_update_called.append(True)
        return original_with_for_update(self, *args, **kwargs)

    monkeypatch.setattr(Query, "with_for_update", mocked_with_for_update)

    res = client.get("/api/customers?q=budi")
    assert res.status_code == 200
    cust_id = res.json()[0]["id"]

    res_adj = client.post(f"/api/customers/{cust_id}/adjust-points", json={
        "points_delta": 10,
        "reason": "Verifikasi pessimistic row lock"
    })
    assert res_adj.status_code == 200
    assert len(with_for_update_called) >= 1


def test_create_customer_auto_code_retry_on_integrity_error(monkeypatch):
    """
    Memverifikasi ketahanan create_customer saat terjadi benturan kode unik (IntegrityError):
    - Loop retry otomatis meng-generate kode CUST-XXXX baru
    - Request berhasil (200 OK) alih-alih melempar HTTP 500 mentah ke kasir.
    """
    from sqlalchemy.exc import IntegrityError
    from sqlalchemy.orm import Session

    orig_commit = Session.commit
    commit_calls = {"count": 0}

    def flaky_commit(self):
        commit_calls["count"] += 1
        # Simulasi 1x benturan IntegrityError akibat race condition kode duplikat
        if commit_calls["count"] == 1:
            raise IntegrityError("INSERT INTO customers ... duplicate key error 'code'", orig=Exception("code conflict"), params={})
        return orig_commit(self)

    monkeypatch.setattr(Session, "commit", flaky_commit)

    ts = int(datetime.now().timestamp() * 1000)
    payload = {
        "name": f"Member Resilience {ts}",
        "phone": f"0877{ts % 100000000:08d}",
        "tier": "REGULAR"
    }
    res = client.post("/api/customers", json=payload)
    assert res.status_code == 200
    data = res.json()
    assert data["name"] == payload["name"]
    assert data["code"].startswith("CUST-")
    assert commit_calls["count"] >= 2


def test_create_customer_phone_integrity_error_handled_cleanly(monkeypatch):
    """
    Memverifikasi bahwa IntegrityError pada nomor HP akibat race insert
    ditangkap dan dikembalikan sebagai HTTP 400 ramah pengguna, bukan 500 mentah.
    """
    from sqlalchemy.exc import IntegrityError
    from sqlalchemy.orm import Session

    def mock_commit(self):
        raise IntegrityError("Duplicate entry '0812345' for key 'customers.phone'", orig=Exception("Duplicate phone"), params={})

    monkeypatch.setattr(Session, "commit", mock_commit)

    payload = {
        "name": "Member Race Phone",
        "phone": "081234567890",
        "tier": "REGULAR"
    }
    res = client.post("/api/customers", json=payload)
    assert res.status_code == 400
    assert "nomor hp" in get_error_msg(res).lower()


def test_get_next_customer_code_endpoint():
    """Memverifikasi endpoint GET /api/customers/next-code menghasilkan kode auto-increment berurutan."""
    res = client.get("/api/customers/next-code")
    assert res.status_code == 200
    data = res.json()
    assert "next_code" in data
    assert data["next_code"].startswith("CUST-")


def test_invalid_customer_tier_validation():
    """Memverifikasi bahwa tier invalid ditolak dengan HTTP 400 baik saat create maupun update."""
    # 1. Create with invalid tier -> 400
    res_create = client.post("/api/customers", json={
        "name": "Member Invalid Tier",
        "phone": "08999888777",
        "tier": "DIAMOND"
    })
    assert res_create.status_code == 400
    assert "tidak valid" in get_error_msg(res_create).lower()
    assert "REGULAR, SILVER, GOLD, PLATINUM" in get_error_msg(res_create)

    # 2. Create valid customer
    res_ok = client.post("/api/customers", json={
        "name": "Member Valid Tier",
        "phone": "08999888777",
        "tier": "REGULAR"
    })
    assert res_ok.status_code == 200
    cust_id = res_ok.json()["id"]

    # 3. Update with invalid tier -> 400 (not silently ignored)
    res_update_invalid = client.put(f"/api/customers/{cust_id}", json={
        "tier": "SUPER_VIP"
    })
    assert res_update_invalid.status_code == 400
    assert "tidak valid" in get_error_msg(res_update_invalid).lower()

    # 4. Update with valid tier -> 200
    res_update_valid = client.put(f"/api/customers/{cust_id}", json={
        "tier": "GOLD"
    })
    assert res_update_valid.status_code == 200
    assert res_update_valid.json()["tier"] == "GOLD"






