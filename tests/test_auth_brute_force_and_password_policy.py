import pytest
from datetime import datetime, timedelta
from fastapi.testclient import TestClient
from pydantic import ValidationError

from main import app
from app.database import get_db
from app.models import User, Role, WarehouseStore
from app.schemas import UserCreateSchema, UserUpdateSchema
from app.auth import get_password_hash, create_access_token

client = TestClient(app)


# =============================================================================
# 1. TEST PASSWORD POLICY (SCHEMA VALIDATORS)
# =============================================================================
def test_password_policy_on_user_create():
    # 1. Rejected: too short (< 8 chars)
    with pytest.raises(ValidationError) as exc_info:
        UserCreateSchema(
            username="kasir_pendek",
            password="123",
            full_name="Kasir Pendek",
            role_id=1
        )
    assert "minimal harus 8 karakter" in str(exc_info.value)

    # 2. Rejected: only letters (no digits)
    with pytest.raises(ValidationError) as exc_info:
        UserCreateSchema(
            username="kasir_huruf",
            password="passwordhanyahuruf",
            full_name="Kasir Huruf",
            role_id=1
        )
    assert "kombinasi huruf dan angka" in str(exc_info.value)

    # 3. Rejected: only digits (no letters)
    with pytest.raises(ValidationError) as exc_info:
        UserCreateSchema(
            username="kasir_angka",
            password="1234567890",
            full_name="Kasir Angka",
            role_id=1
        )
    assert "kombinasi huruf dan angka" in str(exc_info.value)

    # 4. Accepted: >= 8 chars and alphanumeric
    valid_user = UserCreateSchema(
        username="kasir_valid",
        password="Password123",
        full_name="Kasir Valid",
        role_id=1
    )
    assert valid_user.password == "Password123"


def test_password_policy_on_user_update():
    # 1. Allowed: None or empty (leaving password unchanged)
    u_update_none = UserUpdateSchema(full_name="Update Name", password=None)
    assert u_update_none.password is None

    u_update_blank = UserUpdateSchema(full_name="Update Name", password="")
    assert u_update_blank.password == ""

    # 2. Rejected: weak new password (< 8 chars)
    with pytest.raises(ValidationError) as exc_info:
        UserUpdateSchema(password="short1")
    assert "minimal harus 8 karakter" in str(exc_info.value)

    # 3. Rejected: weak new password (no numbers)
    with pytest.raises(ValidationError) as exc_info:
        UserUpdateSchema(password="hanyahurufsaja")
    assert "kombinasi huruf dan angka" in str(exc_info.value)

    # 4. Accepted: strong new password
    u_update_valid = UserUpdateSchema(password="PasswordBaru2026")
    assert u_update_valid.password == "PasswordBaru2026"


# =============================================================================
# 2. TEST BRUTE-FORCE PROTECTION & TEMPORARY LOCKOUT
# =============================================================================
@pytest.fixture(scope="module")
def setup_auth_test_users():
    db = next(get_db())

    # Ensure Admin role
    admin_role = db.query(Role).filter(Role.name == "Admin").first()
    if not admin_role:
        admin_role = Role(name="Admin", description="Super Admin")
        db.add(admin_role)
        db.commit()
        db.refresh(admin_role)

    # Admin user for unlocking
    admin = db.query(User).filter(User.username == "admin_unlocker").first()
    if not admin:
        admin = User(
            username="admin_unlocker",
            password_hash=get_password_hash("AdminPass123"),
            full_name="Admin Unlocker",
            role_id=admin_role.id,
            is_active=True
        )
        db.add(admin)
        db.commit()
        db.refresh(admin)

    # Target user for brute-force tests
    target = db.query(User).filter(User.username == "target_kasir_brute").first()
    if not target:
        target = User(
            username="target_kasir_brute",
            password_hash=get_password_hash("BenarPass123"),
            full_name="Target Kasir Brute Force",
            role_id=admin_role.id,
            is_active=True,
            failed_login_attempts=0,
            locked_until=None
        )
        db.add(target)
        db.commit()
        db.refresh(target)
    else:
        target.failed_login_attempts = 0
        target.locked_until = None
        db.commit()

    return {
        "admin_username": str(admin.username),
        "admin_id": int(admin.id),
        "target_username": str(target.username),
        "target_id": int(target.id)
    }


def get_err(res):
    data = res.json()
    if "error" in data and isinstance(data["error"], dict):
        return data["error"].get("message", "")
    return data.get("detail", "")


def test_unknown_username_login():
    res = client.post("/api/auth/login", json={"username": "user_pasti_tidak_ada_xyz", "password": "RandomPassword123"})
    assert res.status_code == 401
    err = get_err(res)
    assert "Username atau password salah!" in err
    assert "Sisa percobaan" not in err


def test_consecutive_failed_logins_trigger_15m_lockout(setup_auth_test_users):
    username = "target_kasir_brute"
    db = next(get_db())

    # Ensure clean slate
    user = db.query(User).filter(User.username == username).first()
    user.failed_login_attempts = 0
    user.locked_until = None
    db.commit()

    # Attempt 1: Failed
    r1 = client.post("/api/auth/login", json={"username": username, "password": "SalahPass1"})
    assert r1.status_code == 401
    assert "Username atau password salah!" in get_err(r1)
    assert "Sisa percobaan" not in get_err(r1)  # Mitigasi user enumeration: sisa percobaan tidak dibocorkan

    # Attempt 2: Failed
    r2 = client.post("/api/auth/login", json={"username": username, "password": "SalahPass2"})
    assert r2.status_code == 401
    assert "Username atau password salah!" in get_err(r2)

    # Attempt 3: Failed
    r3 = client.post("/api/auth/login", json={"username": username, "password": "SalahPass3"})
    assert r3.status_code == 401
    assert "Username atau password salah!" in get_err(r3)

    # Attempt 4: Failed
    r4 = client.post("/api/auth/login", json={"username": username, "password": "SalahPass4"})
    assert r4.status_code == 401
    assert "Username atau password salah!" in get_err(r4)

    # Attempt 5: Failed -> Must LOCK the account for 15 minutes!
    r5 = client.post("/api/auth/login", json={"username": username, "password": "SalahPass5"})
    assert r5.status_code == 423
    assert "Akun terkunci sementara selama 15 menit" in get_err(r5)

    # Verify state in DB
    db.refresh(user)
    assert user.failed_login_attempts == 5
    assert user.locked_until is not None
    assert user.locked_until > datetime.now()

    # Attempt 6: Even with CORRECT password, account is locked!
    r6 = client.post("/api/auth/login", json={"username": username, "password": "BenarPass123"})
    assert r6.status_code == 423
    assert "Akun terkunci sementara" in get_err(r6)


def test_admin_manual_unlock_endpoint(setup_auth_test_users):
    username = "target_kasir_brute"
    db = next(get_db())
    user = db.query(User).filter(User.username == username).first()

    # Ensure locked state
    user.failed_login_attempts = 5
    user.locked_until = datetime.now() + timedelta(minutes=15)
    db.commit()

    # Create admin token
    admin_username = setup_auth_test_users["admin_username"]
    admin_id = setup_auth_test_users["admin_id"]
    token = create_access_token({
        "sub": admin_username,
        "id": admin_id,
        "role": "Admin",
        "permissions": ["all"]
    })
    headers = {"Authorization": f"Bearer {token}"}

    # Admin calls unlock endpoint
    unlock_res = client.post(f"/api/auth/users/{user.id}/unlock", headers=headers)
    assert unlock_res.status_code == 200
    assert f"Kunci akun untuk user '{username}' berhasil dibuka" in unlock_res.json()["message"]

    # Verify user can now log in immediately with correct password
    login_res = client.post("/api/auth/login", json={"username": username, "password": "BenarPass123"})
    assert login_res.status_code == 200
    assert "access_token" in login_res.json()

    # Verify DB counter was reset
    db.close()
    fresh_db = next(get_db())
    fresh_user = fresh_db.query(User).filter(User.username == username).first()
    assert fresh_user.failed_login_attempts == 0
    assert fresh_user.locked_until is None
    fresh_db.close()


def test_lockout_expiration_auto_recovery(setup_auth_test_users):
    username = "target_kasir_brute"
    db = next(get_db())
    user = db.query(User).filter(User.username == username).first()

    # Simulate account locked 16 minutes ago (lockout period expired)
    user.failed_login_attempts = 5
    user.locked_until = datetime.now() - timedelta(minutes=1)
    db.commit()

    # Attempt login with correct password -> should auto-clear expired lock and succeed!
    login_res = client.post("/api/auth/login", json={"username": username, "password": "BenarPass123"})
    assert login_res.status_code == 200
    assert "access_token" in login_res.json()

    db.close()
    fresh_db = next(get_db())
    fresh_user = fresh_db.query(User).filter(User.username == username).first()
    assert fresh_user.failed_login_attempts == 0
    assert fresh_user.locked_until is None
    fresh_db.close()


def test_lockout_expiration_then_wrong_password_resets_counter_cleanly(setup_auth_test_users):
    username = "target_kasir_brute"
    db = next(get_db())
    user = db.query(User).filter(User.username == username).first()

    # Simulate expired lockout
    user.failed_login_attempts = 5
    user.locked_until = datetime.now() - timedelta(minutes=1)
    db.commit()

    # Attempt with wrong password -> expired lock is cleared, failed attempt becomes 1 (remaining 4)
    login_res = client.post("/api/auth/login", json={"username": username, "password": "WrongPassword123"})
    assert login_res.status_code == 401
    assert "Username atau password salah!" in get_err(login_res)
    assert "Sisa percobaan" not in get_err(login_res)

    db.close()
    fresh_db = next(get_db())
    fresh_user = fresh_db.query(User).filter(User.username == username).first()
    assert fresh_user.failed_login_attempts == 1
    assert fresh_user.locked_until is None
    fresh_db.close()


# =============================================================================
# 3. TEST ASYMMETRIC TRUNCATION FIX & USER ENUMERATION PARITY
# =============================================================================
def test_long_password_greater_than_72_bytes_can_hash_verify_and_login():
    """Memastikan password > 72 byte (misal 84 byte passphrase) berhasil di-hash dan diverifikasi login."""
    long_pass = "Saya Suka Belanja Di TokoKu Setiap Hari Karena Murah Dan Lengkap Sekali 2026!"
    assert len(long_pass.encode("utf-8")) > 72

    # Unit check
    h = get_password_hash(long_pass)
    from app.auth import verify_password
    assert verify_password(long_pass, h) is True
    assert verify_password(long_pass + "extra", h) is True or verify_password("SalahPasswordLain123", h) is False
    assert verify_password("SalahPasswordLain123", h) is False

    # Endpoint check
    db = next(get_db())
    try:
        user = db.query(User).filter(User.username == "kasir_passphrase_84").first()
        if not user:
            role = db.query(Role).first()
            user = User(
                username="kasir_passphrase_84",
                password_hash=h,
                full_name="Kasir Passphrase Panjang",
                role_id=role.id if role else 1,
                is_active=True
            )
            db.add(user)
            db.commit()
        else:
            user.password_hash = h
            user.failed_login_attempts = 0
            user.locked_until = None
            db.commit()

        login_res = client.post("/api/auth/login", json={"username": "kasir_passphrase_84", "password": long_pass})
        assert login_res.status_code == 200
        assert "access_token" in login_res.json()
    finally:
        db.close()


def test_user_enumeration_response_parity():
    """Respons error saat username tidak dikenal vs password salah harus identik (mencegah enumerasi)."""
    # 1. Unknown user
    res_unknown = client.post("/api/auth/login", json={"username": "unknown_ghost_user_999", "password": "SalahPassword123"})
    assert res_unknown.status_code == 401
    err_unknown = get_err(res_unknown)

    # 2. Known user, wrong password
    res_known = client.post("/api/auth/login", json={"username": "target_kasir_brute", "password": "SalahPassword123"})
    assert res_known.status_code == 401
    err_known = get_err(res_known)

    assert err_unknown == err_known == "Username atau password salah!"


def test_secret_key_persistence_when_env_readonly(tmp_path, monkeypatch):
    """Memastikan jika penulisan ke .env gagal, SECRET_KEY tetap persisten via fallback user directory."""
    import os
    from app.config import _load_secret_key, _INSECURE_SECRET_KEYS

    fake_home = str(tmp_path / "home")
    monkeypatch.setattr(os.path, "expanduser", lambda x: fake_home if x == "~" else x)
    monkeypatch.setattr("app.config._env_path", str(tmp_path / "missing_dir" / "readonly" / ".env"))
    monkeypatch.setenv("SECRET_KEY", "")

    # Panggilan pertama (first boot): generate dan simpan ke ~/.tokoku/secret_key
    key_run1 = _load_secret_key()
    assert key_run1 not in _INSECURE_SECRET_KEYS
    assert len(key_run1) >= 64

    # Panggilan kedua (simulasi restart aplikasi): harus memakai key yang tersimpan di fallback, bukan generate baru
    monkeypatch.setenv("SECRET_KEY", "")
    key_run2 = _load_secret_key()
    assert key_run2 == key_run1, "SECRET_KEY harus persisten dan tidak berubah antar restart!"


def test_create_and_update_user_invalid_role_id_rejected():
    """Memastikan bahwa role_id yang tidak ada di tabel roles ditolak dengan HTTP 400 ramah."""
    db = next(get_db())
    try:
        admin_user = db.query(User).filter(User.username == "admin").first()
        token = create_access_token({"sub": admin_user.username, "role": "Admin", "id": admin_user.id})
        headers = {"Authorization": f"Bearer {token}"}

        # 1. Create user with invalid role_id
        res_create = client.post("/api/auth/users", json={
            "username": "kasir_role_invalid_999",
            "password": "Password123",
            "full_name": "Kasir Rusak",
            "role_id": 9999
        }, headers=headers)
        assert res_create.status_code == 400
        assert "Role dengan ID 9999 tidak ditemukan!" in get_err(res_create)

        # 2. Update user with invalid role_id
        res_update = client.put(f"/api/auth/users/{admin_user.id}", json={
            "role_id": 9999
        }, headers=headers)
        assert res_update.status_code == 400
        assert "Role dengan ID 9999 tidak ditemukan!" in get_err(res_update)
    finally:
        db.close()


def test_sqlite_foreign_key_enforcement_pragma():
    """Memastikan PRAGMA foreign_keys=ON ditegakkan pada SQLite."""
    from sqlalchemy import create_engine, text
    from sqlalchemy.exc import IntegrityError
    from app.models import Base

    sqlite_engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(sqlite_engine)

    with sqlite_engine.connect() as conn:
        pragma_val = conn.execute(text("PRAGMA foreign_keys;")).scalar()
        assert pragma_val == 1, "PRAGMA foreign_keys harus bernilai 1 (ON)!"

        # Direct INSERT user with invalid role_id must raise IntegrityError
        with pytest.raises(IntegrityError):
            conn.execute(text(
                "INSERT INTO users (username, password_hash, full_name, role_id, is_active) "
                "VALUES ('test_fk', 'hash123', 'Test FK', 9999, 1);"
            ))
            conn.commit()


def test_login_ip_rate_limit_blocks_credential_stuffing():
    """SEC-01: Kegagalan login berulang dari IP yang sama harus dibatasi dengan HTTP 429."""
    from app.routers import auth_router

    with auth_router._LOGIN_IP_LOCK:
        auth_router._LOGIN_IP_FAILS.clear()
    try:
        for idx in range(auth_router._LOGIN_IP_MAX_FAILS):
            r = client.post(
                "/api/auth/login",
                json={"username": f"nonexistent_user_{idx}", "password": "BadPassword123"}
            )
            assert r.status_code == 401

        r_blocked = client.post(
            "/api/auth/login",
            json={"username": "nonexistent_user_overflow", "password": "BadPassword123"}
        )
        assert r_blocked.status_code == 429
    finally:
        with auth_router._LOGIN_IP_LOCK:
            auth_router._LOGIN_IP_FAILS.clear()



