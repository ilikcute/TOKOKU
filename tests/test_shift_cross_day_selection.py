import pytest
from datetime import datetime, date, timedelta
from fastapi.testclient import TestClient

from main import app
from app.database import get_db
from app.models import (
    ShiftLog, ShiftStatusEnum, User, Role, WarehouseStore,
    CashMovement, CashMovementEnum
)
from app.auth import get_password_hash

client = TestClient(app)

def get_err_msg(res):
    try:
        body = res.json()
        if isinstance(body, dict):
            if "error" in body and isinstance(body["error"], dict):
                return body["error"].get("message", "")
            if "detail" in body:
                return str(body["detail"])
        return str(body)
    except Exception:
        return res.text

@pytest.fixture(scope="module")
def setup_shift_test_data():
    db = next(get_db())

    # 1. Store
    store = db.query(WarehouseStore).filter(WarehouseStore.code == "TKO-HIST-TEST").first()
    if not store:
        store = WarehouseStore(code="TKO-HIST-TEST", name="Toko Riwayat Shift Test", type="STORE", address="-", phone="-")
        db.add(store)
        db.commit()
        db.refresh(store)

    # 2. Roles
    admin_role = db.query(Role).filter(Role.name == "Admin").first()
    if not admin_role:
        admin_role = Role(name="Admin", description="Administrator")
        db.add(admin_role)
        db.commit()
        db.refresh(admin_role)

    cashier_role = db.query(Role).filter(Role.name == "Cashier").first()
    if not cashier_role:
        cashier_role = Role(name="Cashier", description="Kasir")
        db.add(cashier_role)
        db.commit()
        db.refresh(cashier_role)

    # 3. Users
    sup_user = db.query(User).filter(User.username == "supervisor_hist_test").first()
    if not sup_user:
        sup_user = User(
            username="supervisor_hist_test",
            password_hash=get_password_hash("SupPassword123!"),
            full_name="Supervisor Riwayat Test",
            role_id=admin_role.id,
            is_active=True
        )
        db.add(sup_user)
        db.commit()
        db.refresh(sup_user)

    cashier1 = db.query(User).filter(User.username == "cashier1_hist_test").first()
    if not cashier1:
        cashier1 = User(
            username="cashier1_hist_test",
            password_hash=get_password_hash("CashierPass123!"),
            full_name="Kasir Satu Test",
            role_id=cashier_role.id,
            is_active=True
        )
        db.add(cashier1)
        db.commit()
        db.refresh(cashier1)

    cashier2 = db.query(User).filter(User.username == "cashier2_hist_test").first()
    if not cashier2:
        cashier2 = User(
            username="cashier2_hist_test",
            password_hash=get_password_hash("CashierPass123!"),
            full_name="Kasir Dua Test",
            role_id=cashier_role.id,
            is_active=True
        )
        db.add(cashier2)
        db.commit()
        db.refresh(cashier2)

    # Login tokens
    tok_sup = client.post("/api/auth/login", json={"username": "supervisor_hist_test", "password": "SupPassword123!"}).json()["access_token"]
    tok_c1 = client.post("/api/auth/login", json={"username": "cashier1_hist_test", "password": "CashierPass123!"}).json()["access_token"]
    tok_c2 = client.post("/api/auth/login", json={"username": "cashier2_hist_test", "password": "CashierPass123!"}).json()["access_token"]

    return {
        "store_id": int(store.id),
        "sup_id": int(sup_user.id),
        "c1_id": int(cashier1.id),
        "c2_id": int(cashier2.id),
        "sup_headers": {"Authorization": f"Bearer {tok_sup}"},
        "c1_headers": {"Authorization": f"Bearer {tok_c1}"},
        "c2_headers": {"Authorization": f"Bearer {tok_c2}"},
    }

def test_list_shifts_filters(setup_shift_test_data):
    """Test GET /api/shifts with status and date filters."""
    data = setup_shift_test_data
    db = next(get_db())
    headers = data["sup_headers"]
    store_id = data["store_id"]

    # Buat shift dummy lampau dan hari ini
    past_date = date.today() - timedelta(days=5)
    past_shift = ShiftLog(
        shift_number="S-TEST-PAST",
        register_no="POS-01",
        store_id=store_id,
        user_id=data["c1_id"],
        start_time=datetime.combine(past_date, datetime.min.time()) + timedelta(hours=8),
        initial_cash_float=100000.0,
        status=ShiftStatusEnum.OPEN
    )
    closed_shift = ShiftLog(
        shift_number="S-TEST-CLOSED",
        register_no="POS-02",
        store_id=store_id,
        user_id=data["c2_id"],
        start_time=datetime.combine(past_date, datetime.min.time()) + timedelta(hours=9),
        end_time=datetime.combine(past_date, datetime.min.time()) + timedelta(hours=17),
        initial_cash_float=100000.0,
        actual_cash_counted=150000.0,
        status=ShiftStatusEnum.CLOSED
    )
    db.add_all([past_shift, closed_shift])
    db.commit()

    # 1. Filter status=OPEN
    res_open = client.get(f"/api/shifts?store_id={store_id}&status=OPEN", headers=headers)
    assert res_open.status_code == 200
    items_open = res_open.json()
    assert any(s["id"] == past_shift.id for s in items_open)
    assert all(s["status"] == "OPEN" for s in items_open)

    # 2. Filter status=CLOSED
    res_closed = client.get(f"/api/shifts?store_id={store_id}&status=CLOSED", headers=headers)
    assert res_closed.status_code == 200
    items_closed = res_closed.json()
    assert any(s["id"] == closed_shift.id for s in items_closed)
    assert all(s["status"] == "CLOSED" for s in items_closed)

    # 3. Filter tanggal
    date_str = past_date.strftime("%Y-%m-%d")
    res_date = client.get(f"/api/shifts?store_id={store_id}&start_date={date_str}&end_date={date_str}", headers=headers)
    assert res_date.status_code == 200
    items_date = res_date.json()
    assert len(items_date) >= 2
    assert all(s["start_date"] == date_str for s in items_date)

def test_get_shift_detail(setup_shift_test_data):
    """Test GET /api/shifts/{shift_id} retrieves details, cash aggregates, and cross-day info."""
    data = setup_shift_test_data
    db = next(get_db())
    headers = data["sup_headers"]
    store_id = data["store_id"]

    past_date = date.today() - timedelta(days=3)
    shift = ShiftLog(
        shift_number="S-TEST-DETAIL",
        register_no="POS-01",
        store_id=store_id,
        user_id=data["c1_id"],
        start_time=datetime.combine(past_date, datetime.min.time()) + timedelta(hours=7),
        initial_cash_float=200000.0,
        total_cash_sales=300000.0,
        status=ShiftStatusEnum.OPEN
    )
    db.add(shift)
    db.commit()
    db.refresh(shift)

    # Tambah cash movement (Expense 50.000)
    mov = CashMovement(
        shift_id=shift.id,
        movement_type=CashMovementEnum.EXPENSE,
        amount=50000.0,
        notes="Beli ATK kasir",
        created_by=data["c1_id"]
    )
    db.add(mov)
    db.commit()

    res = client.get(f"/api/shifts/{shift.id}", headers=headers)
    assert res.status_code == 200
    detail = res.json()
    assert detail["id"] == shift.id
    assert detail["is_cross_day"] is True
    assert detail["days_open"] == 3
    assert detail["initial_cash_float"] == 200000.0
    assert detail["total_cash_sales"] == 300000.0
    assert detail["expenses"] == 50000.0
    # Expected: 200.000 + 300.000 - 50.000 = 450.000
    assert detail["expected_cash_drawer"] == 450000.0

def test_close_cross_day_shift_requires_supervisor_password(setup_shift_test_data):
    """Test closing a cross-day shift requires supervisor password and rejects wrong password."""
    data = setup_shift_test_data
    db = next(get_db())
    c1_headers = data["c1_headers"]
    store_id = data["store_id"]

    past_date = date.today() - timedelta(days=2)
    shift = ShiftLog(
        shift_number="S-TEST-CROSS-AUTH",
        register_no="POS-01",
        store_id=store_id,
        user_id=data["c1_id"],
        start_time=datetime.combine(past_date, datetime.min.time()) + timedelta(hours=8),
        initial_cash_float=100000.0,
        total_cash_sales=150000.0,
        status=ShiftStatusEnum.OPEN
    )
    db.add(shift)
    db.commit()
    db.refresh(shift)

    # 1. Coba tutup tanpa password supervisor -> 400
    payload_no_pwd = {
        "shift_id": shift.id,
        "actual_cash_counted": 250000.0,
        "discrepancy_note": "Tutup tanpa auth"
    }
    res_fail = client.post("/api/shifts/close", json=payload_no_pwd, headers=c1_headers)
    assert res_fail.status_code == 400
    assert "Wajib memasukkan password" in get_err_msg(res_fail)

    # 2. Coba tutup dengan password supervisor salah -> 401
    payload_wrong_pwd = {
        "shift_id": shift.id,
        "actual_cash_counted": 250000.0,
        "discrepancy_note": "Password salah",
        "supervisor_username": "supervisor_hist_test",
        "supervisor_password": "WrongPassword999!"
    }
    res_wrong = client.post("/api/shifts/close", json=payload_wrong_pwd, headers=c1_headers)
    assert res_wrong.status_code == 401
    assert "tidak valid" in get_err_msg(res_wrong)

    # 3. Tutup dengan password supervisor benar dan penyesuaian tanggal shift -> Sukses 200
    closing_date_str = past_date.strftime("%Y-%m-%d")
    payload_ok = {
        "shift_id": shift.id,
        "actual_cash_counted": 250000.0,
        "discrepancy_note": "Tutup susulan disetujui SPV",
        "closing_date": closing_date_str,
        "supervisor_username": "supervisor_hist_test",
        "supervisor_password": "SupPassword123!"
    }
    res_ok = client.post("/api/shifts/close", json=payload_ok, headers=c1_headers)
    assert res_ok.status_code == 200
    report = res_ok.json()["x_report"]
    assert report["shift_id"] == shift.id
    assert report["discrepancy"] == 0.0
    # Verifikasi end_time disesuaikan dengan tanggal shift asli (23:59:59)
    assert report["end_time"].startswith(closing_date_str)

    # Verifikasi status shift CLOSED via endpoint detail
    res_detail = client.get(f"/api/shifts/{shift.id}", headers=c1_headers)
    assert res_detail.status_code == 200
    assert res_detail.json()["status"] == "CLOSED"

def test_close_other_cashier_shift_requires_supervisor_password(setup_shift_test_data):
    """Test closing another cashier's shift requires supervisor auth and rejects unauthorized users."""
    data = setup_shift_test_data
    db = next(get_db())
    c2_headers = data["c2_headers"] # Kasir 2 mencoba menutup shift kasir 1
    store_id = data["store_id"]

    # Shift hari ini milik kasir 1
    shift = ShiftLog(
        shift_number="S-TEST-OTHER-CASHIER",
        register_no="POS-01",
        store_id=store_id,
        user_id=data["c1_id"],
        start_time=datetime.now(),
        initial_cash_float=100000.0,
        total_cash_sales=50000.0,
        status=ShiftStatusEnum.OPEN
    )
    db.add(shift)
    db.commit()
    db.refresh(shift)

    # 1. Kasir 2 coba tutup tanpa supervisor auth -> 400
    payload = {
        "shift_id": shift.id,
        "actual_cash_counted": 150000.0
    }
    res1 = client.post("/api/shifts/close", json=payload, headers=c2_headers)
    assert res1.status_code == 400
    assert "Wajib memasukkan password" in get_err_msg(res1)

    # 2. Kasir 2 coba tutup dengan akun non-supervisor sebagai supervisor -> 403
    payload_fake_sup = {
        "shift_id": shift.id,
        "actual_cash_counted": 150000.0,
        "supervisor_username": "cashier2_hist_test",
        "supervisor_password": "CashierPass123!"
    }
    res2 = client.post("/api/shifts/close", json=payload_fake_sup, headers=c2_headers)
    assert res2.status_code == 403
    assert "bukan Administrator atau Supervisor" in get_err_msg(res2)

    # 3. Kasir 2 tutup dengan username & password Supervisor yang sah -> 200
    payload_valid = {
        "shift_id": shift.id,
        "actual_cash_counted": 150000.0,
        "discrepancy_note": "Kasir 1 berhalangan hadir, ditutup dengan approval SPV",
        "supervisor_username": "supervisor_hist_test",
        "supervisor_password": "SupPassword123!"
    }
    res3 = client.post("/api/shifts/close", json=payload_valid, headers=c2_headers)
    assert res3.status_code == 200
    assert res3.json()["x_report"]["shift_id"] == shift.id
