import os
import sys
import time

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from main import app
from app.database import get_db
from app.models import Role, User
from app.auth import get_password_hash

client = TestClient(app)
RUN_TAG = f"{os.getpid() % 1000}-{int(time.time()) % 1000000}"
CASHIER_PASSWORD = "kasir12345"


@pytest.fixture(scope="module")
def cashier():
    db = next(get_db())
    try:
        role = db.query(Role).filter(Role.name == "Cashier").first()
        assert role is not None, "Role Cashier harus tersedia dari seed database"

        user = User(
            username=f"kasir_standby_{RUN_TAG}",
            full_name=f"Kasir Standby {RUN_TAG}",
            password_hash=get_password_hash(CASHIER_PASSWORD),
            role_id=role.id,
            is_active=True,
            failed_login_attempts=0,
        )
        db.add(user)
        db.commit()
        db.refresh(user)
        user_id = int(user.id)
    finally:
        db.close()

    login = client.post("/api/auth/login", json={
        "username": f"kasir_standby_{RUN_TAG}",
        "password": CASHIER_PASSWORD,
    })
    assert login.status_code == 200, login.text

    yield {
        "username": f"kasir_standby_{RUN_TAG}",
        "user_id": user_id,
        "headers": {"Authorization": f"Bearer {login.json()['access_token']}"},
    }


def test_verify_self_accepts_own_cashier_password(cashier):
    """Kasir harus bisa membuka Mode Siaga dengan kata sandinya sendiri."""
    res = client.post("/api/auth/verify-self", json={"password": CASHIER_PASSWORD}, headers=cashier["headers"])
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["ok"] is True
    assert body["username"] == cashier["username"]
    assert body["role"] == "Cashier"


def test_verify_self_rejects_wrong_password(cashier):
    res = client.post("/api/auth/verify-self", json={"password": "salah-total-999"}, headers=cashier["headers"])
    assert res.status_code == 400, res.text
    assert "Kata sandi salah" in res.json()["error"]["message"]


def test_verify_self_requires_authenticated_session():
    res = client.post("/api/auth/verify-self", json={"password": CASHIER_PASSWORD})
    assert res.status_code == 401, res.text


def test_verify_supervisor_requires_auth():
    res = client.post("/api/auth/verify-supervisor", json={"username": "admin", "password": "admin123"})
    assert res.status_code == 401


def test_verify_supervisor_still_forbids_cashier_without_permission(cashier):
    """Regresi akar masalah: endpoint supervisor menolak kasir walau password benar."""
    res = client.post(
        "/api/auth/verify-supervisor",
        json={"username": cashier["username"], "password": CASHIER_PASSWORD},
        headers=cashier["headers"],
    )
    assert res.status_code == 403, res.text


def test_verify_supervisor_allows_admin_unlock(cashier):
    """Admin tetap bisa membuka terminal kasir lewat jalur otorisasi supervisor."""
    res = client.post(
        "/api/auth/verify-supervisor",
        json={"username": "admin", "password": "admin123"},
        headers=cashier["headers"],
    )
    assert res.status_code == 200, res.text
    assert res.json()["role"] == "Admin"
