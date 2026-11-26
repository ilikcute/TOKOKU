import pytest
from fastapi.testclient import TestClient
from main import app
from app.database import SessionLocal
from app.models import User, Role
from app.auth import get_password_hash

client = TestClient(app)

@pytest.fixture(scope="module")
def setup_users():
    with SessionLocal() as db:
        # Ensure supervisor role exists
        spv_role = db.query(Role).filter(Role.name == "Supervisor").first()
        if not spv_role:
            spv_role = Role(name="Supervisor", permissions='["pos_void", "pos", "shift_close"]')
            db.add(spv_role)
            db.commit()

        cashier_role = db.query(Role).filter(Role.name == "Cashier").first()
        if not cashier_role:
            cashier_role = Role(name="Cashier", permissions='["pos"]')
            db.add(cashier_role)
            db.commit()

        # Create supervisor user
        spv_user = db.query(User).filter(User.username == "spv_test").first()
        if not spv_user:
            spv_user = User(
                username="spv_test",
                password_hash=get_password_hash("spvpass123"),
                full_name="Budi Supervisor",
                role_id=spv_role.id,
                is_active=True
            )
            db.add(spv_user)
        else:
            spv_user.password_hash = get_password_hash("spvpass123")
            spv_user.is_active = True
            spv_user.role_id = spv_role.id
            spv_user.failed_login_attempts = 0
            spv_user.locked_until = None

        # Create cashier user
        cashier_user = db.query(User).filter(User.username == "kasir_test").first()
        if not cashier_user:
            cashier_user = User(
                username="kasir_test",
                password_hash=get_password_hash("kasirpass123"),
                full_name="Siti Kasir",
                role_id=cashier_role.id,
                is_active=True
            )
            db.add(cashier_user)
        else:
            cashier_user.password_hash = get_password_hash("kasirpass123")
            cashier_user.is_active = True
            cashier_user.role_id = cashier_role.id
            cashier_user.failed_login_attempts = 0
            cashier_user.locked_until = None

        db.commit()
    yield


def _cashier_headers():
    from app.auth import create_access_token
    tok = create_access_token(data={"sub": "kasir_test"})
    return {"Authorization": f"Bearer {tok}"}


def test_verify_supervisor_requires_auth():
    resp = client.post("/api/auth/verify-supervisor", json={
        "username": "spv_test",
        "password": "spvpass123",
    })
    assert resp.status_code == 401


def test_verify_supervisor_success(setup_users):
    """Test Quick Supervisor Override with valid supervisor credentials"""
    resp = client.post("/api/auth/verify-supervisor", json={
        "username": "spv_test",
        "password": "spvpass123",
        "required_permission": "pos_void"
    }, headers=_cashier_headers())
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["ok"] is True
    assert data["username"] == "spv_test"
    assert data["role"] == "Supervisor"

def test_verify_supervisor_admin_success(setup_users):
    """Test Quick Supervisor Override with Admin user credentials"""
    resp = client.post("/api/auth/verify-supervisor", json={
        "username": "admin",
        "password": "admin123",
        "required_permission": "pos_void"
    }, headers=_cashier_headers())
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["ok"] is True
    assert data["username"] == "admin"

def test_verify_supervisor_wrong_password(setup_users):
    """Test Quick Supervisor Override with incorrect password"""
    resp = client.post("/api/auth/verify-supervisor", json={
        "username": "spv_test",
        "password": "wrong_password",
        "required_permission": "pos_void"
    }, headers=_cashier_headers())
    assert resp.status_code == 401
    err_msg = resp.json().get("error", {}).get("message") or resp.json().get("detail", "")
    assert "tidak cocok" in err_msg.lower()

def test_verify_supervisor_lockout_does_not_lock_login(setup_users):
    """5x salah password di verify-supervisor mengunci verify-supervisor tapi TIDAK mengunci login global"""
    hdrs = _cashier_headers()
    for _ in range(5):
        resp = client.post("/api/auth/verify-supervisor", json={
            "username": "spv_test",
            "password": "wrong_password",
            "required_permission": "pos_void"
        }, headers=hdrs)
        assert resp.status_code in (401, 423)

    # Percobaan ke-6 di verify-supervisor harus terkunci (423)
    resp_spv = client.post("/api/auth/verify-supervisor", json={
        "username": "spv_test",
        "password": "spvpass123",
        "required_permission": "pos_void"
    }, headers=hdrs)
    assert resp_spv.status_code == 423

    # Namun login akun utama tetap HARUS BERHASIL (tidak ter-DoS)
    resp_login = client.post("/api/auth/login", json={
        "username": "spv_test",
        "password": "spvpass123"
    })
    assert resp_login.status_code == 200, resp_login.text

def test_verify_supervisor_rejected_for_regular_cashier(setup_users):
    """Test that regular cashier without supervisor role or void perm cannot approve override"""
    hdrs = _cashier_headers()
    resp = client.post("/api/auth/verify-supervisor", json={
        "username": "kasir_test",
        "password": "kasirpass123",
        "required_permission": "pos_void"
    }, headers=hdrs)
    assert resp.status_code == 403
    err_msg = resp.json().get("error", {}).get("message") or resp.json().get("detail", "")
    assert "bukan supervisor" in err_msg.lower()

    # Reject regular cashier even when required_permission is omitted
    resp_empty = client.post("/api/auth/verify-supervisor", json={
        "username": "kasir_test",
        "password": "kasirpass123"
    }, headers=hdrs)
    assert resp_empty.status_code == 403

def test_verify_supervisor_nonexistent_user(setup_users):
    """Test verify supervisor with unknown username"""
    resp = client.post("/api/auth/verify-supervisor", json={
        "username": "user_tidak_ada_xyz",
        "password": "some_password"
    }, headers=_cashier_headers())
    assert resp.status_code == 401
    err_msg = resp.json().get("error", {}).get("message") or resp.json().get("detail", "")
    assert "tidak valid" in err_msg.lower()

def test_dialog_classes_importable():
    """Test that the new dialogs can be imported cleanly in desktop views"""
    from desktop.views.standby_dialog import StandbyDialog
    from desktop.views.supervisor_override_dialog import SupervisorOverrideDialog
    assert StandbyDialog is not None
    assert SupervisorOverrideDialog is not None

def test_pos_view_checkout_idempotency_key_preserved_on_render_cart():
    """Memastikan render_cart (mis. dari server sync preview) TIDAK mereset _active_checkout_key."""
    from unittest.mock import MagicMock
    from desktop.views.pos_view import POSView
    pos = POSView.__new__(POSView)
    pos._active_checkout_key = "idemp-test-key-12345"
    pos.cart = []
    pos.cart_tree = MagicMock()
    pos.cart_tree.get_children.return_value = []
    pos.server_pricing_valid = False
    pos._estimate_tax_local = MagicMock(return_value=(0.0, 0.0))
    pos._estimate_grand_total_local = MagicMock(return_value=0.0)
    pos._render_tax_rows = MagicMock()
    pos._on_cash_paid_change = MagicMock()
    pos.lbl_subtotal = MagicMock()
    pos.lbl_discount = MagicMock()
    pos.lbl_grand_total = MagicMock()

    # render_cart dipanggil (misalnya dari background sync preview diskon/promo)
    pos.render_cart()

    # Key TIDAK boleh direset jadi None
    assert pos._active_checkout_key == "idemp-test-key-12345"

    # Namun saat keranjang dimutasi nyata, key harus direset
    pos._invalidate_checkout_key()
    assert pos._active_checkout_key is None
