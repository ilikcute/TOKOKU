import pytest
from fastapi.testclient import TestClient

from main import app
from app.database import get_db
from app.models import ShiftLog, ShiftStatusEnum, WarehouseStore, User, Role
from app.auth import get_password_hash
from desktop.locale_id import parse_rupiah_input

client = TestClient(app)

@pytest.fixture
def shift_setup():
    db = next(get_db())
    admin_role = db.query(Role).filter(Role.name == "Admin").first()
    if not admin_role:
        admin_role = Role(name="Admin", description="Administrator")
        db.add(admin_role)
        db.commit()
        db.refresh(admin_role)

    # User 1: Cashier A
    cashier_a = db.query(User).filter(User.username == "test_cashier_audit_a").first()
    if not cashier_a:
        cashier_a = User(
            username="test_cashier_audit_a",
            password_hash=get_password_hash("password123"),
            full_name="Kasir Audit A",
            role_id=admin_role.id,
            is_active=True
        )
        db.add(cashier_a)
        db.commit()
        db.refresh(cashier_a)

    # User 2: Cashier B
    cashier_b = db.query(User).filter(User.username == "test_cashier_audit_b").first()
    if not cashier_b:
        cashier_b = User(
            username="test_cashier_audit_b",
            password_hash=get_password_hash("password123"),
            full_name="Kasir Audit B",
            role_id=admin_role.id,
            is_active=True
        )
        db.add(cashier_b)
        db.commit()
        db.refresh(cashier_b)

    # User 3: Cashier C (Non-Admin, regular Cashier role)
    import json
    cashier_role = db.query(Role).filter(Role.name == "Cashier").first()
    if not cashier_role:
        cashier_role = Role(name="Cashier", description="Kasir Toko", permissions=json.dumps(["shift_open", "shift_close", "shift_cash_move", "pos"]))
        db.add(cashier_role)
        db.commit()
        db.refresh(cashier_role)

    cashier_c = db.query(User).filter(User.username == "test_cashier_audit_c").first()
    if not cashier_c:
        cashier_c = User(
            username="test_cashier_audit_c",
            password_hash=get_password_hash("password123"),
            full_name="Kasir Audit C",
            role_id=cashier_role.id,
            is_active=True
        )
        db.add(cashier_c)
        db.commit()
        db.refresh(cashier_c)

    store = db.query(WarehouseStore).filter(WarehouseStore.is_active == True).first()
    if not store:
        store = WarehouseStore(code="TKO-AUDIT-SHIFT", name="Toko Audit Shift", type="STORE", is_active=True)
        db.add(store)
        db.commit()
        db.refresh(store)

    # Clean any OPEN shifts for these test cashiers or on POS-AUDIT-01
    db.query(ShiftLog).filter(
        ShiftLog.register_no == "POS-AUDIT-01",
        ShiftLog.status == ShiftStatusEnum.OPEN
    ).update({ShiftLog.status: ShiftStatusEnum.CLOSED})
    db.query(ShiftLog).filter(
        ShiftLog.user_id.in_([cashier_a.id, cashier_b.id, cashier_c.id]),
        ShiftLog.status == ShiftStatusEnum.OPEN
    ).update({ShiftLog.status: ShiftStatusEnum.CLOSED})
    db.commit()

    token_a = client.post("/api/auth/login", json={"username": "test_cashier_audit_a", "password": "password123"}).json()["access_token"]
    token_b = client.post("/api/auth/login", json={"username": "test_cashier_audit_b", "password": "password123"}).json()["access_token"]
    token_c = client.post("/api/auth/login", json={"username": "test_cashier_audit_c", "password": "password123"}).json()["access_token"]

    store_id = int(store.id)

    return {
        "headers_a": {"Authorization": f"Bearer {token_a}"},
        "headers_b": {"Authorization": f"Bearer {token_b}"},
        "headers_c": {"Authorization": f"Bearer {token_c}"},
        "cashier_a_id": cashier_a.id,
        "cashier_b_id": cashier_b.id,
        "cashier_c_id": cashier_c.id,
        "store_id": store_id
    }


def test_float_parser_indonesian_thousands_dot():
    """Memastikan format nominal ribuan dengan titik diurai sebagai nominal penuh tanpa terpotong."""
    assert parse_rupiah_input("100.000") == 100000.0
    assert parse_rupiah_input("Rp 250.000") == 250000.0
    assert parse_rupiah_input("1.500.000") == 1500000.0
    assert parse_rupiah_input("50000") == 50000.0
    with pytest.raises(ValueError):
        parse_rupiah_input("bukan_angka")


def test_open_shift_success_and_response_schema(shift_setup):
    """Memastikan pembukaan shift berhasil dan mengembalikan objek shift lengkap dengan key 'id' dan 'shift_id'."""
    headers = shift_setup["headers_a"]
    store_id = shift_setup["store_id"]

    payload = {
        "store_id": store_id,
        "shift_number": "Shift 1",
        "register_no": "POS-AUDIT-01",
        "initial_cash_float": 100000.0
    }
    res = client.post("/api/shifts/open", json=payload, headers=headers)
    assert res.status_code == 200, res.text
    data = res.json()

    assert "id" in data, "Respons harus menyertakan key 'id' canonical"
    assert "shift_id" in data
    assert data["id"] == data["shift_id"]
    assert "shift" in data
    assert data["shift"]["id"] == data["id"]
    assert data["shift"]["initial_cash_float"] == 100000.0
    assert data["shift"]["register_no"] == "POS-AUDIT-01"


def test_user_can_open_shifts_on_different_registers(shift_setup):
    headers = shift_setup["headers_a"]
    store_id = shift_setup["store_id"]
    first_shift = client.post("/api/shifts/open", json={
        "store_id": store_id,
        "shift_number": "Shift 1",
        "register_no": "POS-AUDIT-01",
        "initial_cash_float": 100000.0
    }, headers=headers)
    assert first_shift.status_code == 200, first_shift.text

    second_shift = client.post("/api/shifts/open", json={
        "store_id": store_id,
        "shift_number": "Shift 1",
        "register_no": "POS-AUDIT-02",
        "initial_cash_float": 100000.0
    }, headers=headers)
    assert second_shift.status_code == 200, second_shift.text

    first_active_shift = client.get(
        f"/api/shifts/active?register_no=POS-AUDIT-01&store_id={store_id}",
        headers=headers
    )
    second_active_shift = client.get(
        f"/api/shifts/active?register_no=POS-AUDIT-02&store_id={store_id}",
        headers=headers
    )
    assert first_active_shift.status_code == 200
    assert first_active_shift.json()["shift"]["id"] == first_shift.json()["id"]
    assert second_active_shift.status_code == 200
    assert second_active_shift.json()["shift"]["id"] == second_shift.json()["id"]

    duplicate_shift = client.post("/api/shifts/open", json={
        "store_id": store_id,
        "shift_number": "Shift 2",
        "register_no": "POS-AUDIT-02",
        "initial_cash_float": 100000.0
    }, headers=headers)
    assert duplicate_shift.status_code == 400


def test_station_register_collision_prevention(shift_setup):
    """Memastikan dua kasir tidak dapat membuka shift pada register fisik yang sama secara bersamaan."""
    headers_a = shift_setup["headers_a"]
    headers_b = shift_setup["headers_b"]
    store_id = shift_setup["store_id"]

    # Kasir A membuka shift di POS-AUDIT-01
    res_a = client.post("/api/shifts/open", json={
        "store_id": store_id,
        "shift_number": "Shift 1",
        "register_no": "POS-AUDIT-01",
        "initial_cash_float": 100000.0
    }, headers=headers_a)
    assert res_a.status_code == 200

    # Kasir B mencoba membuka shift di POS-AUDIT-01 yang sama -> HARUS DITOLAK
    res_b = client.post("/api/shifts/open", json={
        "store_id": store_id,
        "shift_number": "Shift 2",
        "register_no": "POS-AUDIT-01",
        "initial_cash_float": 50000.0
    }, headers=headers_b)
    assert res_b.status_code == 400
    err_body = res_b.json()
    err_msg = err_body.get("error", {}).get("message") or err_body.get("detail", "")
    assert "sedang aktif digunakan" in err_msg


def test_open_shift_negative_float_rejected(shift_setup):
    """Pydantic schema validation menolak modal awal bernilai negatif."""
    headers = shift_setup["headers_a"]
    store_id = shift_setup["store_id"]

    res = client.post("/api/shifts/open", json={
        "store_id": store_id,
        "shift_number": "Shift 1",
        "register_no": "POS-AUDIT-NEG",
        "initial_cash_float": -50000.0
    }, headers=headers)
    assert res.status_code == 422


def test_close_shift_owner_success(shift_setup):
    """Kasir pemilik shift dapat menutup shift sendiri dengan sukses."""
    headers_a = shift_setup["headers_a"]
    store_id = shift_setup["store_id"]

    # Buka shift
    res_open = client.post("/api/shifts/open", json={
        "store_id": store_id,
        "shift_number": "Shift 1",
        "register_no": "POS-AUDIT-CLOSE-01",
        "initial_cash_float": 100000.0
    }, headers=headers_a)
    assert res_open.status_code == 200
    shift_id = res_open.json()["id"]

    # Tutup shift oleh kasir pemilik
    res_close = client.post("/api/shifts/close", json={
        "shift_id": shift_id,
        "actual_cash_counted": 100000.0,
        "discrepancy_note": "Hitungan kas laci pas"
    }, headers=headers_a)
    assert res_close.status_code == 200
    data = res_close.json()
    assert "x_report" in data
    assert data["shift"]["status"] == ShiftStatusEnum.CLOSED.value
    assert data["shift"]["actual_cash_counted"] == 100000.0
    assert data["shift"]["discrepancy_amount"] == 0.0


def test_close_shift_other_cashier_requires_supervisor_and_audits_trail(shift_setup):
    """Menutup shift milik kasir lain wajib otorisasi supervisor dan mencatat jejak audit."""
    headers_a = shift_setup["headers_a"]
    headers_b = shift_setup["headers_b"]
    cashier_b_id = shift_setup["cashier_b_id"]
    store_id = shift_setup["store_id"]

    # Buka shift oleh Kasir A
    res_open = client.post("/api/shifts/open", json={
        "store_id": store_id,
        "shift_number": "Shift 1",
        "register_no": "POS-AUDIT-CLOSE-02",
        "initial_cash_float": 100000.0
    }, headers=headers_a)
    assert res_open.status_code == 200
    shift_id = res_open.json()["id"]

    # Kasir B menutup tanpa password supervisor -> DITOLAK
    res_no_pw = client.post("/api/shifts/close", json={
        "shift_id": shift_id,
        "actual_cash_counted": 100000.0
    }, headers=headers_b)
    assert res_no_pw.status_code == 400
    err_body = res_no_pw.json()
    err_msg = err_body.get("error", {}).get("message") or err_body.get("detail", "")
    assert "password Administrator / Supervisor" in err_msg

    # Kasir B menutup dengan password supervisor yang salah -> DITOLAK
    res_bad_pw = client.post("/api/shifts/close", json={
        "shift_id": shift_id,
        "actual_cash_counted": 100000.0,
        "supervisor_password": "salah_password"
    }, headers=headers_b)
    assert res_bad_pw.status_code == 401

    # Kasir B menutup dengan password supervisor yang benar -> DITERIMA & AUDIT TRAIL TERCATAT
    res_ok = client.post("/api/shifts/close", json={
        "shift_id": shift_id,
        "actual_cash_counted": 90000.0,
        "discrepancy_note": "Kurang uang receh 10rb",
        "supervisor_password": "password123"
    }, headers=headers_b)
    assert res_ok.status_code == 200
    closed_shift = res_ok.json()["shift"]
    assert closed_shift["status"] == ShiftStatusEnum.CLOSED.value
    assert closed_shift["actual_cash_counted"] == 90000.0
    assert closed_shift["discrepancy_amount"] == -10000.0
    assert closed_shift["is_reconciled"] is True
    assert closed_shift["reconciled_by"] == cashier_b_id
    assert "[Otorisasi Tutup: test_cashier_audit_b]" in closed_shift["discrepancy_note"]


def test_cash_movement_ownership_and_overdraft_protection(shift_setup):
    """Mutasi kas dilarang dimasukkan oleh kasir lain ke shift orang lain, dan dilarang melebihi saldo laci."""
    headers_a = shift_setup["headers_a"]
    headers_b = shift_setup["headers_b"]
    headers_c = shift_setup["headers_c"]
    store_id = shift_setup["store_id"]

    # 1. Kasir A membuka shift dengan modal awal Rp 100.000
    res_open = client.post("/api/shifts/open", json={
        "store_id": store_id,
        "shift_number": "Shift 1",
        "register_no": "POS-AUDIT-MOV-01",
        "initial_cash_float": 100000.0
    }, headers=headers_a)
    assert res_open.status_code == 200
    shift_id = res_open.json()["id"]

    # 2. Kasir C (bukan pemilik & bukan supervisor) mencoba posting mutasi kas ke shift Kasir A -> DITOLAK 403
    res_tamper = client.post("/api/shifts/cash-movement", json={
        "shift_id": shift_id,
        "movement_type": "EXPENSE",
        "amount": 20000.0,
        "category": "Perlengkapan & ATK Toko",
        "notes": "Beli pulpen"
    }, headers=headers_c)
    assert res_tamper.status_code == 403

    # 3. Kasir C membuka shift dengan modal awal Rp 100.000 dan mencoba overdraft Rp 500.000
    res_open_c = client.post("/api/shifts/open", json={
        "store_id": store_id,
        "shift_number": "Shift 2",
        "register_no": "POS-AUDIT-MOV-01C",
        "initial_cash_float": 100000.0
    }, headers=headers_c)
    assert res_open_c.status_code == 200
    shift_id_c = res_open_c.json()["id"]

    res_overdraft = client.post("/api/shifts/cash-movement", json={
        "shift_id": shift_id_c,
        "movement_type": "EXPENSE",
        "amount": 500000.0,
        "category": "Biaya Operasional Kasir Lain-lain",
        "notes": "Pengeluaran besar"
    }, headers=headers_c)
    assert res_overdraft.status_code == 400
    err_body = res_overdraft.json()
    err_msg = err_body.get("error", {}).get("message") or err_body.get("detail", "")
    assert "Kas di laci tidak mencukupi" in err_msg

    # 4. Kasir A posting pengeluaran wajar Rp 25.000 -> BERHASIL
    res_ok = client.post("/api/shifts/cash-movement", json={
        "shift_id": shift_id,
        "movement_type": "EXPENSE",
        "amount": 25000.0,
        "category": "Perlengkapan & ATK Toko",
        "notes": "Beli lakban"
    }, headers=headers_a)
    assert res_ok.status_code == 200
    assert res_ok.json()["amount"] == 25000.0


def test_get_shift_cash_movements_ownership_protection(shift_setup):
    """Log mutasi kas hanya dapat diakses oleh kasir pemilik shift atau Supervisor/Admin."""
    headers_a = shift_setup["headers_a"]
    headers_b = shift_setup["headers_b"]
    headers_c = shift_setup["headers_c"]
    store_id = shift_setup["store_id"]

    res_open = client.post("/api/shifts/open", json={
        "store_id": store_id,
        "shift_number": "Shift 1",
        "register_no": "POS-AUDIT-MOV-02",
        "initial_cash_float": 100000.0
    }, headers=headers_a)
    assert res_open.status_code == 200
    shift_id = res_open.json()["id"]

    # Kasir C (kasir lain) mencoba membaca mutasi kas shift Kasir A -> DITOLAK 403
    res_leak = client.get(f"/api/shifts/{shift_id}/cash-movements", headers=headers_c)
    assert res_leak.status_code == 403

    # Kasir A (pemilik) membaca mutasi kas miliknya -> 200 OK
    res_owner = client.get(f"/api/shifts/{shift_id}/cash-movements", headers=headers_a)
    assert res_owner.status_code == 200

    # Kasir B (Admin / Supervisor) membaca mutasi kas Kasir A -> 200 OK
    res_sup = client.get(f"/api/shifts/{shift_id}/cash-movements", headers=headers_b)
    assert res_sup.status_code == 200


def test_reconcile_shift_cashier_requires_supervisor_auth(shift_setup):
    """Rekonsiliasi shift tertutup oleh kasir biasa wajib otorisasi supervisor."""
    headers_a = shift_setup["headers_a"]
    headers_b = shift_setup["headers_b"]
    headers_c = shift_setup["headers_c"]
    cashier_b_id = shift_setup["cashier_b_id"]
    store_id = shift_setup["store_id"]

    # Buka dan tutup shift oleh Kasir A
    res_open = client.post("/api/shifts/open", json={
        "store_id": store_id,
        "shift_number": "Shift 1",
        "register_no": "POS-AUDIT-RECON-01",
        "initial_cash_float": 100000.0
    }, headers=headers_a)
    shift_id = res_open.json()["id"]

    res_close = client.post("/api/shifts/close", json={
        "shift_id": shift_id,
        "actual_cash_counted": 100000.0
    }, headers=headers_a)
    assert res_close.status_code == 200

    # Kasir C (bukan supervisor) merekonsiliasi tanpa password supervisor -> DITOLAK 403
    res_no_auth = client.post(f"/api/shifts/{shift_id}/reconcile", json={
        "actual_cash_counted": 95000.0,
        "notes": "Rekon kasir tanpa spv"
    }, headers=headers_c)
    assert res_no_auth.status_code == 403

    # Kasir C merekonsiliasi dengan otorisasi supervisor B -> BERHASIL 200
    res_with_auth = client.post(f"/api/shifts/{shift_id}/reconcile", json={
        "actual_cash_counted": 95000.0,
        "notes": "Verifikasi supervisor",
        "supervisor_username": "test_cashier_audit_b",
        "supervisor_password": "password123"
    }, headers=headers_c)
    assert res_with_auth.status_code == 200
    data = res_with_auth.json()
    assert data["is_reconciled"] is True
    assert data["actual_cash_counted"] == 95000.0
    assert data["discrepancy_amount"] == -5000.0
    assert ("test_cashier_audit_b" in data["reconciled_by"]) or ("Kasir Audit B" in data["reconciled_by"])
