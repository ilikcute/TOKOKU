import pytest
from datetime import datetime, date, timedelta, time
from fastapi.testclient import TestClient

from main import app
from app.database import get_db, engine
from sqlalchemy import event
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


def test_shift_listing_eager_loading_no_n_plus_one(setup_shift_test_data):
    """
    Memastikan endpoint /api/shifts dan cash movements tidak memicu N+1 query.
    Semua relasi ShiftLog.store, ShiftLog.user, CashMovement.user, CashMovement.shift
    harus dimuat secara eager dalam query awal.
    """
    data = setup_shift_test_data
    headers = data["sup_headers"]
    db = next(get_db())

    # Pastikan terdapat setidaknya 2 shift dan 1 cash movement untuk menguji eager loading
    s1 = db.query(ShiftLog).filter(ShiftLog.store_id == data["store_id"]).first()
    if not s1:
        s1 = ShiftLog(
            shift_number="S-EAGER-1",
            register_no="POS-01",
            store_id=data["store_id"],
            user_id=data["c1_id"],
            start_time=datetime.now(),
            initial_cash_float=100000.0,
            status=ShiftStatusEnum.OPEN
        )
        s2 = ShiftLog(
            shift_number="S-EAGER-2",
            register_no="POS-02",
            store_id=data["store_id"],
            user_id=data["c2_id"],
            start_time=datetime.now(),
            initial_cash_float=150000.0,
            status=ShiftStatusEnum.OPEN
        )
        db.add_all([s1, s2])
        db.commit()
        db.refresh(s1)

    cm = db.query(CashMovement).filter(CashMovement.shift_id == s1.id).first()
    if not cm:
        cm = CashMovement(
            shift_id=s1.id,
            movement_type=CashMovementEnum.EXPENSE,
            amount=25000.0,
            category="Operasional",
            voucher_no=f"VCH-EAGER-{s1.id}",
            person_in_charge="Budi",
            notes="Beli pulsa",
            created_by=data["c1_id"]
        )
        db.add(cm)
        db.commit()

    # 1. Test /api/shifts listing query count
    queries = []
    def _query_listener(conn, cursor, statement, parameters, context, executemany):
        queries.append(statement)

    event.listen(engine, "before_cursor_execute", _query_listener)
    try:
        res = client.get("/api/shifts?limit=50", headers=headers)
        assert res.status_code == 200
        data = res.json()
        assert len(data) >= 1
        # Pastikan data terisi lengkap dari relasi
        for item in data:
            assert "store_name" in item
            assert "cashier_name" in item
            assert "cashier_username" in item

        # Hitung query yang mengakses shift_logs (khusus SELECT, tidak menghitung UPDATE rekalkulasi sales)
        shift_queries = [q for q in queries if q.strip().lower().startswith("select") and "shift_logs" in q.lower()]
        # Eager loading: HANYA 1 query SELECT shift_logs dengan LEFT OUTER JOIN
        assert len(shift_queries) == 1, f"Terjadi N+1 query! Shift queries: {len(shift_queries)}"
    finally:
        event.remove(engine, "before_cursor_execute", _query_listener)

    # 2. Test /api/shifts/cash-movements/history listing query count
    cm_queries = []
    def _cm_listener(conn, cursor, statement, parameters, context, executemany):
        cm_queries.append(statement)

    event.listen(engine, "before_cursor_execute", _cm_listener)
    try:
        res_cm = client.get("/api/shifts/cash-movements/history?limit=50", headers=headers)
        assert res_cm.status_code == 200
        cm_data = res_cm.json()
        if cm_data:
            for item in cm_data:
                assert "shift_number" in item
                assert "register_no" in item
                assert "user_name" in item
        # Cash movement queries harus 1 query dengan contains_eager / joinedload
        target_cm_queries = [q for q in cm_queries if "cash_movements" in q.lower()]
        assert len(target_cm_queries) <= 1, f"Terjadi N+1 query pada cash movements! Queries: {len(target_cm_queries)}"
    finally:
        event.remove(engine, "before_cursor_execute", _cm_listener)


def test_close_shift_closing_date_boundary_validation(setup_shift_test_data):
    """
    Memastikan endpoint /api/shifts/close memvalidasi batas wajar closing_date:
    1. Tidak boleh lebih awal dari start_time
    2. Tidak boleh di masa depan (future date)
    3. Format harus valid
    """
    data = setup_shift_test_data
    db = next(get_db())
    headers = data["c1_headers"]

    # Buat shift yang dimulai 2 hari lalu
    shift_date = date.today() - timedelta(days=2)
    shift = ShiftLog(
        shift_number="S-TEST-BOUNDS",
        register_no="POS-01",
        store_id=data["store_id"],
        user_id=data["c1_id"],
        start_time=datetime.combine(shift_date, time(8, 0, 0)),
        initial_cash_float=100000.0,
        status=ShiftStatusEnum.OPEN
    )
    db.add(shift)
    db.commit()
    db.refresh(shift)

    # 1. Closing date lebih awal dari waktu mulai shift (3 hari lalu vs mulai 2 hari lalu) -> 400
    earlier_date = (date.today() - timedelta(days=3)).strftime("%Y-%m-%d")
    payload_earlier = {
        "shift_id": shift.id,
        "actual_cash_counted": 100000.0,
        "closing_date": earlier_date,
        "supervisor_username": "supervisor_hist_test",
        "supervisor_password": "SupPassword123!"
    }
    res1 = client.post("/api/shifts/close", json=payload_earlier, headers=headers)
    assert res1.status_code == 400
    assert "tidak boleh lebih awal dari waktu mulai shift" in get_err_msg(res1)

    # 2. Closing date di masa depan (besok) -> 400
    future_date = (date.today() + timedelta(days=1)).strftime("%Y-%m-%d")
    payload_future = {
        "shift_id": shift.id,
        "actual_cash_counted": 100000.0,
        "closing_date": future_date,
        "supervisor_username": "supervisor_hist_test",
        "supervisor_password": "SupPassword123!"
    }
    res2 = client.post("/api/shifts/close", json=payload_future, headers=headers)
    assert res2.status_code == 400
    assert "tidak boleh di masa depan" in get_err_msg(res2)

    # 3. Format tanggal ngawur -> 400
    payload_invalid = {
        "shift_id": shift.id,
        "actual_cash_counted": 100000.0,
        "closing_date": "bukan-tanggal-valid",
        "supervisor_username": "supervisor_hist_test",
        "supervisor_password": "SupPassword123!"
    }
    res3 = client.post("/api/shifts/close", json=payload_invalid, headers=headers)
    assert res3.status_code == 400
    assert "Format closing_date" in get_err_msg(res3)

    # 4. Tanggal valid (tepat pada tanggal shift berlangsung) -> 200
    valid_date = shift_date.strftime("%Y-%m-%d")
    payload_valid = {
        "shift_id": shift.id,
        "actual_cash_counted": 100000.0,
        "closing_date": valid_date,
        "supervisor_username": "supervisor_hist_test",
        "supervisor_password": "SupPassword123!"
    }
    res4 = client.post("/api/shifts/close", json=payload_valid, headers=headers)
    assert res4.status_code == 200
    assert res4.json()["x_report"]["shift_id"] == shift.id


