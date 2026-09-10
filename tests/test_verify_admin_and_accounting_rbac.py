import pytest
from fastapi.testclient import TestClient

from main import app
from app.database import get_db
from app.models import User, Role
from app.auth import get_password_hash

client = TestClient(app)


def get_err(res):
    data = res.json()
    if "error" in data and isinstance(data["error"], dict):
        return data["error"].get("message", "")
    return data.get("detail", "")


# =============================================================================
# REGRESI FAKTA 0.1: POST /api/auth/verify-admin (role gate Admin + bcrypt)
# =============================================================================
def test_verify_admin_rejects_non_admin_role():
    """Kasir tidak boleh mengotorisasi operasi Admin (harus 403, bukan 400/200)."""
    login = client.post("/api/auth/login", json={"username": "kasir1", "password": "kasir123"})
    assert login.status_code == 200
    token = login.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    res = client.post("/api/auth/verify-admin", headers=headers, json={"password": "kasir123"})
    assert res.status_code == 403
    assert "Akses ditolak" in get_err(res)


def test_verify_admin_success_and_wrong_password():
    """Admin dengan password benar -> ok=True; password salah -> 400 + pesan jumlah sisa."""

    def get_admin_token():
        login = client.post("/api/auth/login", json={"username": "admin", "password": "admin123"})
        assert login.status_code == 200
        return {"Authorization": f"Bearer {login.json()['access_token']}"}

    db = next(get_db())
    try:
        admin = db.query(User).filter(User.username == "admin").first()
        admin.failed_login_attempts = 0
        admin.locked_until = None
        db.commit()
    finally:
        db.close()

    headers = get_admin_token()

    # Password benar
    ok = client.post("/api/auth/verify-admin", headers=headers, json={"password": "admin123"})
    assert ok.status_code == 200
    assert ok.json().get("ok") is True
    assert ok.json().get("role") == "Admin"

    # Password salah -> 400 (bukan 401, agar sesi JWT yang masih valid tidak dianggap expired)
    bad = client.post("/api/auth/verify-admin", headers=headers, json={"password": "SalahAdmin123"})
    assert bad.status_code == 400
    assert "Password Administrator tidak cocok" in get_err(bad)

    # Bersihkan counter agar tidak mengganggu test lainnya
    db = next(get_db())
    try:
        admin = db.query(User).filter(User.username == "admin").first()
        admin.failed_login_attempts = 0
        admin.locked_until = None
        db.commit()
    finally:
        db.close()


def test_verify_admin_lockout_after_five_wrong_attempts():
    """5x kegagalan verifikasi berurutan mengunci akun, lalu password benar pun ditolak (423)."""
    db = next(get_db())
    admin_role = db.query(Role).filter(Role.name == "Admin").first()
    ded = db.query(User).filter(User.username == "admin_verify_dedicated").first()
    if not ded:
        ded = User(
            username="admin_verify_dedicated",
            password_hash=get_password_hash("Besl12345"),
            full_name="Admin Dedicated Verify",
            role_id=admin_role.id,
            is_active=True,
            failed_login_attempts=0,
            locked_until=None
        )
        db.add(ded)
        db.commit()
        db.refresh(ded)
    else:
        ded.failed_login_attempts = 0
        ded.locked_until = None
        db.commit()
    db.close()

    login = client.post("/api/auth/login", json={"username": "admin_verify_dedicated", "password": "Besl12345"})
    assert login.status_code == 200
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    for attempt in range(4):
        r = client.post("/api/auth/verify-admin", headers=headers, json={"password": f"Salah{attempt}"})
        assert r.status_code == 400, f"Attempt {attempt + 1} harus gagal 400"

    fifth = client.post("/api/auth/verify-admin", headers=headers, json={"password": "Salah5x"})
    assert fifth.status_code == 423
    assert "dikunci" in get_err(fifth).lower()

    # Password benar pun HARUS ditolak selama masa lockout
    locked = client.post("/api/auth/verify-admin", headers=headers, json={"password": "Besl12345"})
    assert locked.status_code == 423

    # Cleanup: hapus akun dedicated agar tidak mencemari DB test
    db = next(get_db())
    try:
        db.query(User).filter(User.username == "admin_verify_dedicated").delete()
        db.commit()
    finally:
        db.close()


# =============================================================================
# REGRESI FAKTA 0.2: RBAC ketat AP/AR hanya Admin & Supervisor
# =============================================================================
def _login_token(username, password):
    res = client.post("/api/auth/login", json={"username": username, "password": password})
    assert res.status_code == 200
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def test_accounting_rbac_cashier_and_warehouse_forbidden():
    """Kasir & Staff Gudang HARUS ditolak akses seluruh endpoint akuntansi (403)."""
    for username, password in (("kasir1", "kasir123"), ("gudang1", "gudang123")):
        headers = _login_token(username, password)

        r_summary = client.get("/api/accounting/summary", headers=headers)
        assert r_summary.status_code == 403, f"{username}: summary harus 403"

        r_list_ap = client.get("/api/accounting/payables", headers=headers)
        assert r_list_ap.status_code == 403, f"{username}: payables harus 403"

        r_list_ar = client.get("/api/accounting/receivables", headers=headers)
        assert r_list_ar.status_code == 403, f"{username}: receivables harus 403"

        r_ap_inst = client.post("/api/accounting/payables/1/installments", headers=headers, json={"amount": 100, "payment_method": "Cash"})
        assert r_ap_inst.status_code == 403, f"{username}: cicilan AP harus 403"

        r_ar_inst = client.post("/api/accounting/receivables/1/installments", headers=headers, json={"amount": 100, "payment_method": "Cash"})
        assert r_ar_inst.status_code == 403, f"{username}: cicilan AR harus 403"


def test_accounting_rbac_admin_and_supervisor_allowed():
    """Admin & Supervisor tetap boleh mengakses endpoint akuntansi (200)."""
    for username, password in (("admin", "admin123"), ("spv1", "spv12345")):
        headers = _login_token(username, password)

        r_summary = client.get("/api/accounting/summary", headers=headers)
        assert r_summary.status_code == 200, f"{username}: summary harus 200"

        r_list_ap = client.get("/api/accounting/payables", headers=headers)
        assert r_list_ap.status_code == 200, f"{username}: payables harus 200"

        r_list_ar = client.get("/api/accounting/receivables", headers=headers)
        assert r_list_ar.status_code == 200, f"{username}: receivables harus 200"