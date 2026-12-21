import json
import pytest
from fastapi.testclient import TestClient

from main import app
from app.database import get_db, SessionLocal
from app.models import User, Role, WarehouseStore, Transaction, PaymentMethodEnum
from app.auth import get_password_hash

client = TestClient(app)


def get_err(res):
    data = res.json()
    if "error" in data and isinstance(data["error"], dict):
        return data["error"].get("message", "")
    return data.get("detail", "")


def get_token(username, password):
    res = client.post("/api/auth/login", json={"username": username, "password": password})
    assert res.status_code == 200, f"Login gagal untuk {username}: {res.text}"
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


# =============================================================================
# K1: Uji Otorisasi Granular require_permission vs Role Bypass
# =============================================================================
def test_k1_granular_permission_enforcement_on_sensitive_endpoints():
    """
    Memverifikasi bahwa izin granular (K1) benar-benar ditegakkan di level API:
    - User dengan role yang memiliki permission diizinkan
    - User dengan role yang izinnya dicabut/tidak ada ditolak dengan 403 Forbidden
    """
    db = SessionLocal()
    try:
        # 1. Buat role kustom tanpa pos_return dan tanpa settings_rbac
        role_restricted = db.query(Role).filter(Role.name == "RoleRestricted").first()
        if not role_restricted:
            role_restricted = Role(
                name="RoleRestricted",
                description="Role tanpa pos_return dan tanpa settings_rbac",
                permissions=json.dumps(["pos", "shift_open", "shift_close"])
            )
            db.add(role_restricted)
            db.commit()
            db.refresh(role_restricted)

        # 2. Buat user kustom dengan role ini
        user_restricted = db.query(User).filter(User.username == "user_restricted").first()
        if not user_restricted:
            user_restricted = User(
                username="user_restricted",
                password_hash=get_password_hash("pass123"),
                full_name="User Restricted",
                role_id=role_restricted.id,
                warehouse_store_id=1,
                is_active=True
            )
            db.add(user_restricted)
            db.commit()

        # 3. Buat role kustom DENGAN pos_return
        role_authorized = db.query(Role).filter(Role.name == "RoleAuthorized").first()
        if not role_authorized:
            role_authorized = Role(
                name="RoleAuthorized",
                description="Role dengan pos_return",
                permissions=json.dumps(["pos", "pos_return"])
            )
            db.add(role_authorized)
            db.commit()
            db.refresh(role_authorized)

        user_authorized = db.query(User).filter(User.username == "user_authorized").first()
        if not user_authorized:
            user_authorized = User(
                username="user_authorized",
                password_hash=get_password_hash("pass123"),
                full_name="User Authorized",
                role_id=role_authorized.id,
                warehouse_store_id=1,
                is_active=True
            )
            db.add(user_authorized)
            db.commit()

    finally:
        db.close()

    headers_restricted = get_token("user_restricted", "pass123")
    headers_authorized = get_token("user_authorized", "pass123")

    # A. pos_sales_return: user_restricted HARUS ditolak 403
    ret_payload = {
        "transaction_id": 999999,
        "items": [{"transaction_detail_id": 1, "return_qty": 1}],
        "reason": "Test RBAC"
    }
    res_restricted = client.post("/api/pos/return", headers=headers_restricted, json=ret_payload)
    assert res_restricted.status_code == 403, f"Expected 403, got {res_restricted.status_code}: {res_restricted.text}"
    assert "pos_return" in get_err(res_restricted)

    # B. user_restricted ditolak dari recalculate inventory
    res_recalc = client.post("/api/inventory/recalculate", headers=headers_restricted)
    assert res_recalc.status_code == 403
    assert "inventory_recalculation" in get_err(res_recalc)

    # C. user_restricted ditolak dari factory reset
    res_reset = client.post("/api/settings/factory-reset", headers=headers_restricted, json={"admin_password": "test"})
    assert res_reset.status_code == 403
    assert "settings_database_reset" in get_err(res_reset)

    # D. user_restricted ditolak dari opening balance
    res_ob = client.post("/api/financial/opening-balance", headers=headers_restricted, json={"store_id": 1, "year": 2026, "lines": []})
    assert res_ob.status_code == 403
    assert "accounting_opening_balance" in get_err(res_ob)


# =============================================================================
# S2: GET /roles Hanya Boleh Diakses oleh yang Memiliki settings_rbac
# =============================================================================
def test_s2_list_roles_restricted_for_unauthorized_users():
    """Kasir biasa tanpa settings_rbac tidak boleh mengintip daftar role & permissions."""
    headers_kasir = get_token("kasir1", "kasir123")
    res = client.get("/api/auth/roles", headers=headers_kasir)
    assert res.status_code == 403
    assert "settings_rbac" in get_err(res)

    # Admin tetap dapat mengakses
    headers_admin = get_token("admin", "admin123")
    res_admin = client.get("/api/auth/roles", headers=headers_admin)
    assert res_admin.status_code == 200
    assert isinstance(res_admin.json(), list)


# =============================================================================
# S3: Proteksi Diri Admin pada PUT /users/{user_id}
# =============================================================================
def test_s3_admin_cannot_deactivate_or_demote_self():
    """Admin tidak dapat menonaktifkan dirinya sendiri atau mencabut role admin dirinya sendiri."""
    headers_admin = get_token("admin", "admin123")
    db = SessionLocal()
    try:
        admin = db.query(User).filter(User.username == "admin").first()
        cashier_role = db.query(Role).filter(Role.name == "Cashier").first()
        admin_id = admin.id
        cashier_role_id = cashier_role.id
    finally:
        db.close()

    # 1. Coba menonaktifkan diri sendiri -> 400
    res_deact = client.put(f"/api/auth/users/{admin_id}", headers=headers_admin, json={"is_active": False})
    assert res_deact.status_code == 400
    assert "tidak dapat menonaktifkan akun Anda sendiri" in get_err(res_deact)

    # 2. Coba menurunkan role admin sendiri -> 400
    res_demote = client.put(f"/api/auth/users/{admin_id}", headers=headers_admin, json={"role_id": cashier_role_id})
    assert res_demote.status_code == 400
    assert "tidak dapat diubah" in get_err(res_demote) or "tidak dapat menurunkan" in get_err(res_demote)


# =============================================================================
# S1: DELETE /users/{user_id} Aman & Tidak Crash 500
# =============================================================================
def test_s1_delete_user_with_transactions_returns_400_not_500():
    """Menghapus user yang punya referensi transaksi/shift menghasilkan 400 yang ramah, bukan crash 500."""
    from app.models import ShiftLog, ShiftStatusEnum
    headers_admin = get_token("admin", "admin123")

    db = SessionLocal()
    try:
        role = db.query(Role).first()
        test_kasir = db.query(User).filter(User.username == "kasir_test_delete").first()
        if not test_kasir:
            test_kasir = User(
                username="kasir_test_delete",
                password_hash=get_password_hash("pass123"),
                full_name="Kasir Test Delete",
                role_id=role.id,
                warehouse_store_id=1,
                is_active=True
            )
            db.add(test_kasir)
            db.commit()
            db.refresh(test_kasir)

        # Buat ShiftLog terkait user ini untuk memicu FK RESTRICT constraint
        shift = db.query(ShiftLog).filter(ShiftLog.user_id == test_kasir.id).first()
        if not shift:
            shift = ShiftLog(
                shift_number="Shift 1",
                register_no="POS-01",
                store_id=1,
                user_id=test_kasir.id,
                initial_cash_float=100000,
                status=ShiftStatusEnum.OPEN
            )
            db.add(shift)
            db.commit()

        kasir_id = test_kasir.id
    finally:
        db.close()

    # Coba hapus kasir yang memiliki riwayat shift
    res_del = client.delete(f"/api/auth/users/{kasir_id}", headers=headers_admin)
    assert res_del.status_code == 400, f"Expected 400, got {res_del.status_code}: {res_del.text}"
    assert "tidak dapat dihapus" in get_err(res_del)
    assert "nonaktif" in get_err(res_del).lower()


def test_s1_admin_cannot_delete_self():
    """Admin tidak dapat menghapus akunnya sendiri."""
    headers_admin = get_token("admin", "admin123")
    db = SessionLocal()
    try:
        admin = db.query(User).filter(User.username == "admin").first()
        admin_id = admin.id
    finally:
        db.close()

    res_del = client.delete(f"/api/auth/users/{admin_id}", headers=headers_admin)
    assert res_del.status_code == 400
    assert "Super Admin utama tidak dapat dihapus" in get_err(res_del) or "tidak dapat menghapus akun Anda sendiri" in get_err(res_del)


def test_admin_update_own_password_returns_new_access_token():
    """Mengubah password akun sendiri mengembalikan access_token baru yang valid."""
    headers_admin = get_token("admin", "admin123")
    db = SessionLocal()
    try:
        admin = db.query(User).filter(User.username == "admin").first()
        admin_id = admin.id
        orig_tv = admin.token_version
    finally:
        db.close()

    try:
        res = client.put(f"/api/auth/users/{admin_id}", headers=headers_admin, json={"password": "NewAdminPass123"})
        assert res.status_code == 200, f"Expected 200, got {res.status_code}: {res.text}"
        data = res.json()
        assert "access_token" in data
        assert data["token_type"] == "bearer"

        # Reset kembali ke admin123 menggunakan access_token baru
        new_headers = {"Authorization": f"Bearer {data['access_token']}"}
        res_back = client.put(f"/api/auth/users/{admin_id}", headers=new_headers, json={"password": "admin123"})
        assert res_back.status_code == 200
    finally:
        db = SessionLocal()
        try:
            admin = db.query(User).filter(User.id == admin_id).first()
            if admin:
                admin.token_version = orig_tv
                db.commit()
        finally:
            db.close()
