import pytest
from datetime import datetime
from fastapi.testclient import TestClient

from main import app
from app.database import get_db
from app.models import ShiftLog, ShiftStatusEnum, WarehouseStore, User, Role
from app.auth import get_password_hash

client = TestClient(app)

@pytest.fixture
def auth_headers():
    db = next(get_db())
    role = db.query(Role).filter(Role.name == "Admin").first()
    if not role:
        role = Role(name="Admin", description="Administrator")
        db.add(role)
        db.commit()
        db.refresh(role)

    user = db.query(User).filter(User.username == "test_resilience_cashier").first()
    if not user:
        user = User(
            username="test_resilience_cashier",
            password_hash=get_password_hash("password123"),
            full_name="Cashier Resilience Test",
            role_id=role.id,
            is_active=True
        )
        db.add(user)
        db.commit()
        db.refresh(user)

    store = db.query(WarehouseStore).first()
    if not store:
        store = WarehouseStore(code="TKO-RESIL", name="Toko Resilience Test", type="STORE", address="-", phone="-")
        db.add(store)
        db.commit()
        db.refresh(store)

    token_res = client.post("/api/auth/login", json={"username": "test_resilience_cashier", "password": "password123"})
    assert token_res.status_code == 200
    token = token_res.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    return {
        "headers": headers,
        "user_id": user.id,
        "store_id": store.id
    }

def test_active_shift_register_mismatch_fallback(auth_headers):
    """
    Test bahwa GET /api/shifts/active tetap mengembalikan shift aktif kasir
    meskipun ada perbedaan register_no (misal dibuka di POS-01 tapi station client membaca POS-02),
    mencegah deadlock kasir terkunci antara status Open di database dan Closed di UI.
    """
    headers = auth_headers["headers"]
    user_id = auth_headers["user_id"]
    store_id = auth_headers["store_id"]
    db = next(get_db())

    # Pastikan shift OPEN sebelumnya ditutup dulu
    db.query(ShiftLog).filter(
        ShiftLog.user_id == user_id,
        ShiftLog.status == ShiftStatusEnum.OPEN
    ).update({"status": ShiftStatusEnum.CLOSED})
    db.commit()

    # Buka shift dengan register_no POS-01
    shift = ShiftLog(
        user_id=user_id,
        store_id=store_id,
        register_no="POS-01",
        shift_number=1,
        initial_cash_float=100000.0,
        start_time=datetime.now(),
        status=ShiftStatusEnum.OPEN
    )
    db.add(shift)
    db.commit()
    db.refresh(shift)

    # 1. Query dengan register_no yang sama persis (POS-01)
    res_exact = client.get("/api/shifts/active?register_no=POS-01", headers=headers)
    assert res_exact.status_code == 200
    data_exact = res_exact.json()
    assert data_exact["has_active_shift"] is True
    assert data_exact["shift"]["id"] == shift.id
    assert data_exact["shift"]["register_no"] == "POS-01"

    # 2. Query dengan register_no berbeda (misal POS-02 pada komputer kasir workstation)
    # Harus tetap mengembalikan shift aktif kasir via fallback resiliency
    res_diff = client.get("/api/shifts/active?register_no=POS-02", headers=headers)
    assert res_diff.status_code == 200
    data_diff = res_diff.json()
    assert data_diff["has_active_shift"] is True
    assert data_diff["shift"]["id"] == shift.id
    assert data_diff["shift"]["register_no"] == "POS-01"

    # 3. Query tanpa parameter register_no
    res_none = client.get("/api/shifts/active", headers=headers)
    assert res_none.status_code == 200
    data_none = res_none.json()
    assert data_none["has_active_shift"] is True
    assert data_none["shift"]["id"] == shift.id

    # Cleanup
    shift.status = ShiftStatusEnum.CLOSED
    db.commit()
