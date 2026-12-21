from collections import defaultdict
from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.orm import Session, joinedload
from typing import List, Dict, Tuple, Optional
from datetime import datetime, timedelta
import logging
import json
import threading
import time

from app.database import get_db
from app.models import User, Role, WarehouseStore
from app.schemas import Token, LoginSchema, VerifyAdminSchema, VerifySupervisorSchema, VerifySelfSchema, ChangePasswordSchema, UserCreateSchema, UserUpdateSchema, UserPhotoUpdateSchema, RoleCreateSchema, RoleUpdateSchema, RoleOut, UserOut
from app.auth import (
    verify_password, get_password_hash, create_access_token,
    get_current_user, require_permission, has_permission,
    enforce_store_access, resolve_scoped_store_id, validate_raster_image_data_uri,
    DUMMY_BCRYPT_HASH
)
from app.utils.timezone import get_now_wib_naive
from app.utils.audit import record_audit_log
from app.permissions_registry import (
    APP_MODULE_PERMISSIONS,
    get_all_registered_permissions,
    get_default_role_permissions
)

logger = logging.getLogger("tokoku.security.auth")
router = APIRouter(prefix="/api/auth", tags=["Authentication & Users"])

MAX_USER_PHOTO_CHARS = 600_000
_LOGIN_IP_WINDOW_SEC = 60
_LOGIN_IP_MAX_FAILS = 20
_LOGIN_IP_FAILS: Dict[str, List[float]] = defaultdict(list)
_LOGIN_IP_LOCK = threading.Lock()


def _client_ip(request: Optional[Request]) -> str:
    return request.client.host if (request and request.client and request.client.host) else "unknown"


def _prune_ip_fails(ip: str, now_ts: float) -> List[float]:
    cutoff = now_ts - _LOGIN_IP_WINDOW_SEC
    if len(_LOGIN_IP_FAILS) > 1000:
        stale = [k for k, v in _LOGIN_IP_FAILS.items() if not v or v[-1] <= cutoff]
        for k in stale:
            _LOGIN_IP_FAILS.pop(k, None)
    recent = [ts for ts in _LOGIN_IP_FAILS.get(ip, ()) if ts > cutoff]
    if recent:
        _LOGIN_IP_FAILS[ip] = recent
    else:
        _LOGIN_IP_FAILS.pop(ip, None)
    return recent


def _check_login_ip_rate_limit(request: Optional[Request]) -> str:
    ip = _client_ip(request)
    now_ts = time.monotonic()
    with _LOGIN_IP_LOCK:
        recent = _prune_ip_fails(ip, now_ts)
        if len(recent) >= _LOGIN_IP_MAX_FAILS:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Terlalu banyak percobaan login gagal dari alamat ini. Coba lagi dalam 1 menit."
            )
    return ip


def _record_login_ip_failure(ip: str) -> None:
    now_ts = time.monotonic()
    with _LOGIN_IP_LOCK:
        recent = _prune_ip_fails(ip, now_ts)
        recent.append(now_ts)
        _LOGIN_IP_FAILS[ip] = recent


def _validate_user_photo_data_uri(photo: Optional[str]) -> Optional[str]:
    """Validate and normalize optional employee photo Data URI."""
    return validate_raster_image_data_uri(photo, max_chars=MAX_USER_PHOTO_CHARS, label="foto karyawan")

def _extract_user_perms(user: User) -> Tuple[str, List[str]]:
    role_name = user.role.name if user.role else "Cashier"
    if role_name.lower() == "admin":
        return role_name, [p["key"] for p in get_all_registered_permissions()]
    if user.role and user.role.permissions:
        try:
            perms = json.loads(user.role.permissions) if isinstance(user.role.permissions, str) else user.role.permissions
            if isinstance(perms, list):
                return role_name, perms
        except Exception:
            pass
    return role_name, get_default_role_permissions(role_name)


def _serialize_auth_user(user: User, role_name: str, user_perms: List[str]) -> dict:
    return {
        "id": user.id,
        "username": user.username,
        "full_name": user.full_name,
        "email": user.email,
        "role": role_name,
        "role_id": user.role_id,
        "is_manager": bool(user.role and user.role.is_manager),
        "permissions": user_perms,
        "store_id": user.warehouse_store_id,
        "store_name": user.store.name if user.store else "Semua Cabang",
        "must_change_password": bool(getattr(user, "must_change_password", False)),
    }


def _issue_user_token(user: User) -> Tuple[str, dict]:
    role_name, user_perms = _extract_user_perms(user)
    token_data = {
        "sub": user.username,
        "id": user.id,
        "role": role_name,
        "store_id": user.warehouse_store_id,
        "permissions": user_perms,
        "v": user.token_version or 1,
    }
    return create_access_token(token_data), _serialize_auth_user(user, role_name, user_perms)


# -----------------------------------------------------------------------------
# AUTHENTICATION ENDPOINTS
# -----------------------------------------------------------------------------
@router.post("/login", response_model=Token)
def login(payload: LoginSchema, db: Session = Depends(get_db), request: Request = None):
    client_ip = _check_login_ip_rate_limit(request)
    clean_username = payload.username.strip()
    user = db.query(User).filter(User.username == clean_username).first()
    now = get_now_wib_naive()

    if not user:
        # Mitigasi side-channel timing attack: jalankan verifikasi password dummy
        # agar waktu komputasi identik dengan username yang terdaftar di database
        verify_password(payload.password, DUMMY_BCRYPT_HASH)
        _record_login_ip_failure(client_ip)
        logger.warning(f"[SECURITY] Percobaan login dengan username tidak dikenal: '{clean_username}'")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Username atau password salah!"
        )

    # Cek apakah akun sedang dalam periode penguncian (lockout)
    if user.locked_until:
        if user.locked_until > now:
            remaining_seconds = int((user.locked_until - now).total_seconds())
            remaining_minutes = max(1, (remaining_seconds + 59) // 60)
            logger.warning(
                f"[SECURITY] Percobaan login ke akun terkunci '{user.username}'. "
                f"Terkunci hingga {user.locked_until} (sisa ~{remaining_minutes} menit)."
            )
            raise HTTPException(
                status_code=status.HTTP_423_LOCKED,
                detail=f"Akun terkunci sementara karena 5x kesalahan login berturut-turut. "
                       f"Silakan coba lagi dalam {remaining_minutes} menit atau hubungi Admin/Supervisor."
            )
        else:
            # Masa lockout telah habis, bersihkan status penguncian
            user.locked_until = None
            user.failed_login_attempts = 0
            db.commit()

    # Verifikasi kata sandi
    if not verify_password(payload.password, user.password_hash):
        _record_login_ip_failure(client_ip)
        user.failed_login_attempts = (user.failed_login_attempts or 0) + 1
        max_attempts = 5
        lockout_minutes = 15

        if user.failed_login_attempts >= max_attempts:
            user.locked_until = now + timedelta(minutes=lockout_minutes)
            db.commit()
            logger.warning(
                f"[SECURITY] Akun '{user.username}' DIKUNCI sementara selama {lockout_minutes} menit "
                f"setelah {user.failed_login_attempts}x kegagalan login berturut-turut."
            )
            raise HTTPException(
                status_code=status.HTTP_423_LOCKED,
                detail=f"Akun terkunci sementara selama {lockout_minutes} menit karena {max_attempts}x "
                       f"kesalahan login berturut-turut. Hubungi Admin/Supervisor untuk bantuan."
            )
        else:
            db.commit()
            remaining_attempts = max_attempts - user.failed_login_attempts
            logger.warning(
                f"[SECURITY] Percobaan login gagal untuk '{user.username}' "
                f"({user.failed_login_attempts}/{max_attempts}). Sisa kesempatan: {remaining_attempts} kali."
            )
            # Pesan generik tanpa sisa kesempatan untuk mencegah enumerasi username valid
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Username atau password salah!"
            )

    if not user.is_active:
        raise HTTPException(status_code=400, detail="Akun pengguna ini nonaktif!")

    # Login berhasil: reset counter kegagalan dan status penguncian
    if (user.failed_login_attempts or 0) > 0 or user.locked_until is not None:
        user.failed_login_attempts = 0
        user.locked_until = None
        db.commit()

    token, user_out = _issue_user_token(user)
    return {
        "access_token": token,
        "token_type": "bearer",
        "user": user_out,
    }

@router.post("/token", response_model=Token)
def login_form(form_data: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db), request: Request = None):
    return login(LoginSchema(username=form_data.username, password=form_data.password), db, request=request)

@router.post("/logout")
def logout(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """
    Mencabut sesi token aktif dengan menaikkan token_version pengguna,
    serta mencatat jejak audit logout.
    """
    current_user.token_version = (current_user.token_version or 1) + 1
    db.commit()
    logger.info(f"[AUDIT-AUTH] User '{current_user.username}' (ID: {current_user.id}) berhasil logout dari server. Token lama dicabut.")
    return {"status": "success", "message": "Sesi berhasil ditutup"}

@router.get("/me")
def get_me(current_user: User = Depends(get_current_user)):
    role_name, user_perms = _extract_user_perms(current_user)
    return _serialize_auth_user(current_user, role_name, user_perms)


def verify_user_password_with_lockout(
    db: Session,
    current_user: User,
    password: str,
    context_label: str,
    invalid_prefix: str = "Kata sandi salah!",
) -> None:
    """Shared password re-verification with 5-attempt / 15-minute account lockout."""
    now = get_now_wib_naive()
    if current_user.locked_until:
        if current_user.locked_until > now:
            remaining_seconds = int((current_user.locked_until - now).total_seconds())
            remaining_minutes = max(1, (remaining_seconds + 59) // 60)
            logger.warning(
                f"[SECURITY] Percobaan {context_label} ke akun terkunci '{current_user.username}' "
                f"(sisa ~{remaining_minutes} menit)."
            )
            raise HTTPException(
                status_code=status.HTTP_423_LOCKED,
                detail=f"Akun terkunci sementara. Silakan coba lagi dalam {remaining_minutes} menit."
            )
        current_user.locked_until = None
        current_user.failed_login_attempts = 0
        db.commit()

    if not current_user.is_active:
        raise HTTPException(status_code=400, detail="Akun pengguna ini nonaktif!")

    if not verify_password(password, current_user.password_hash):
        current_user.failed_login_attempts = (current_user.failed_login_attempts or 0) + 1
        max_attempts = 5
        lockout_minutes = 15
        if current_user.failed_login_attempts >= max_attempts:
            current_user.locked_until = now + timedelta(minutes=lockout_minutes)
            db.commit()
            logger.warning(
                f"[SECURITY] Akun '{current_user.username}' DIKUNCI sementara {lockout_minutes} menit "
                f"setelah {current_user.failed_login_attempts}x kegagalan {context_label}."
            )
            raise HTTPException(
                status_code=status.HTTP_423_LOCKED,
                detail=f"Akun dikunci sementara selama {lockout_minutes} menit karena {max_attempts}x "
                       f"kesalahan verifikasi berurutan."
            )
        db.commit()
        remaining_attempts = max_attempts - current_user.failed_login_attempts
        logger.warning(
            f"[SECURITY] {context_label} gagal untuk '{current_user.username}' "
            f"({current_user.failed_login_attempts}/{max_attempts}). Sisa: {remaining_attempts}."
        )
        # 400 (bukan 401) agar sesi JWT aktif tidak dianggap expired oleh klien
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"{invalid_prefix} Sisa percobaan: {remaining_attempts} kali sebelum akun dikunci."
        )

    if (current_user.failed_login_attempts or 0) > 0 or current_user.locked_until is not None:
        current_user.failed_login_attempts = 0
        current_user.locked_until = None
        db.commit()


@router.post("/change-password")
def change_own_password(
    payload: ChangePasswordSchema,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Mengubah kata sandi akun sendiri (termasuk rotasi sandi bawaan saat login pertama)."""
    verify_user_password_with_lockout(
        db, current_user, payload.current_password,
        context_label="change-password",
        invalid_prefix="Kata sandi saat ini tidak cocok!",
    )
    new_pw = payload.new_password.strip()
    if new_pw == payload.current_password.strip():
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Kata sandi baru tidak boleh sama dengan kata sandi lama!")
    current_user.password_hash = get_password_hash(new_pw)
    current_user.must_change_password = False
    current_user.token_version = (current_user.token_version or 1) + 1
    record_audit_log(db, current_user, "CHANGE_PASSWORD", "user", current_user.id, "Rotasi kata sandi akun sendiri")
    db.commit()
    db.refresh(current_user)
    token, user_out = _issue_user_token(current_user)
    return {
        "status": "success",
        "message": "Kata sandi berhasil diperbarui.",
        "access_token": token,
        "token_type": "bearer",
        "user": user_out,
    }

@router.post("/verify-admin")
def verify_admin(
    payload: VerifyAdminSchema,
    current_user: User = Depends(require_permission("settings_database_reset")),
    db: Session = Depends(get_db)
):
    """Re-autentikasi Admin untuk operasi sensitif (mis. restore database).

    Wajib dipanggil dengan token JWT aktif milik akun ber-role 'Admin':
    - Role non-Admin -> 403 (via require_permission + _require_admin_actor).
    - Password salah -> 400 + penghitungan lockout (konsisten dengan /login).
    """
    _require_admin_actor(current_user, "Akses Ditolak: Hanya Administrator yang berhak memverifikasi aksi sensitif ini.")
    verify_user_password_with_lockout(
        db, current_user, payload.password,
        context_label="verify-admin",
        invalid_prefix="Password Administrator tidak cocok!",
    )
    logger.info(f"[SECURITY] Verify-admin sukses untuk '{current_user.username}'.")
    return {
        "ok": True,
        "username": current_user.username,
        "role": current_user.role.name if current_user.role else ""
    }

@router.post("/verify-self")
def verify_self(
    payload: VerifySelfSchema,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Re-autentikasi akun yang sedang login (mis. membuka Mode Siaga / layar terkunci).

    Berbeda dengan /verify-supervisor, endpoint ini menerima kata sandi akun sendiri
    tanpa syarat role Supervisor/Admin.
    """
    verify_user_password_with_lockout(
        db, current_user, payload.password,
        context_label="verify-self",
        invalid_prefix="Kata sandi salah!",
    )
    logger.info(f"[SECURITY] Verify-self sukses untuk '{current_user.username}'.")
    return {
        "ok": True,
        "user_id": current_user.id,
        "username": current_user.username,
        "full_name": current_user.full_name,
        "role": current_user.role.name if current_user.role else ""
    }

# Pelacakan kegagalan verifikasi supervisor terpisah dari lockout login global (mencegah DoS akun Admin)
_supervisor_verify_attempts: Dict[str, Tuple[int, Optional[datetime]]] = {}
_SPV_VERIFY_LOCK = threading.Lock()
_MAX_SPV_ATTEMPT_CACHE = 2000


def _prune_supervisor_attempts(now: datetime) -> None:
    if len(_supervisor_verify_attempts) <= _MAX_SPV_ATTEMPT_CACHE:
        return
    expired = [k for k, (_, locked_until) in _supervisor_verify_attempts.items() if locked_until and locked_until <= now]
    for k in expired:
        _supervisor_verify_attempts.pop(k, None)
    while len(_supervisor_verify_attempts) > _MAX_SPV_ATTEMPT_CACHE:
        _supervisor_verify_attempts.pop(next(iter(_supervisor_verify_attempts)), None)


def authenticate_supervisor_user(
    db: Session,
    username: str,
    password: str,
    required_permission: Optional[str] = None,
    target_store_id: Optional[int] = None,
    allow_manager_role: bool = False,
    require_manager: bool = False,
) -> User:
    """Shared verification for Admin/Supervisor password overrides with lockout & store checks."""
    clean_username = (username or "").strip()
    user = db.query(User).filter(User.username == clean_username).first() if clean_username else None
    now = get_now_wib_naive()

    if not user:
        verify_password(password, DUMMY_BCRYPT_HASH)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Username atau kata sandi tidak valid / tidak cocok!"
        )

    # Verify lockout & password BEFORE role/status/store to prevent account/role enumeration
    if user.locked_until and user.locked_until > now:
        remaining_seconds = int((user.locked_until - now).total_seconds())
        remaining_minutes = max(1, (remaining_seconds + 59) // 60)
        raise HTTPException(
            status_code=status.HTTP_423_LOCKED,
            detail=f"Akun terkunci sementara. Coba lagi dalam {remaining_minutes} menit."
        )

    spv_key = clean_username.lower()
    with _SPV_VERIFY_LOCK:
        spv_attempts, spv_locked_until = _supervisor_verify_attempts.get(spv_key, (0, None))
        if spv_locked_until and spv_locked_until > now:
            remaining_seconds = int((spv_locked_until - now).total_seconds())
            remaining_minutes = max(1, (remaining_seconds + 59) // 60)
            raise HTTPException(
                status_code=status.HTTP_423_LOCKED,
                detail=f"Otorisasi supervisor terkunci sementara karena 5x kesalahan kata sandi. Coba lagi dalam {remaining_minutes} menit."
            )

    if not verify_password(password, user.password_hash):
        with _SPV_VERIFY_LOCK:
            spv_attempts, _ = _supervisor_verify_attempts.get(spv_key, (0, None))
            _prune_supervisor_attempts(now)
            new_attempts = spv_attempts + 1
            new_locked = now + timedelta(minutes=15) if new_attempts >= 5 else None
            _supervisor_verify_attempts[spv_key] = (new_attempts, new_locked)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Username atau kata sandi tidak valid / tidak cocok!"
        )

    with _SPV_VERIFY_LOCK:
        _supervisor_verify_attempts.pop(spv_key, None)

    if not user.is_active:
        raise HTTPException(status_code=400, detail="Akun pengguna ini nonaktif!")

    role_name, user_perms = _extract_user_perms(user)
    role_l = role_name.strip().lower()
    allowed_roles = ("admin", "administrator", "supervisor", "supervisor toko", "superadmin", "owner", "manager") if allow_manager_role else ("admin", "supervisor")
    is_admin_or_spv = role_l in allowed_roles or (allow_manager_role and bool(getattr(user.role, "is_manager", False)))
    req_perm = required_permission.strip() if required_permission else None
    has_req_perm = (req_perm in user_perms) if req_perm else False
    if allow_manager_role and ("*" in user_perms or "settings_rbac" in user_perms):
        is_admin_or_spv = True

    is_super_admin = (role_l == "admin") or ("*" in user_perms)
    if not is_super_admin:
        if require_manager and not is_admin_or_spv:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Pengguna '{user.username}' bukan Supervisor/Admin yang berhak memberikan otorisasi ini."
            )
        if req_perm:
            if not has_req_perm:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail=f"Pengguna '{user.username}' bukan Supervisor/Admin atau tidak memiliki izin otorisasi '{req_perm}' yang dibutuhkan."
                )
        elif not is_admin_or_spv:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Pengguna '{user.username}' bukan Supervisor/Admin atau tidak memiliki izin otorisasi yang dibutuhkan."
            )

    if target_store_id is not None:
        enforce_store_access(
            user, target_store_id,
            "Akses ditolak: Supervisor/Admin cabang lain tidak dapat mengotorisasi cabang ini!"
        )

    return user


@router.post("/verify-supervisor")
def verify_supervisor(
    payload: VerifySupervisorSchema,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Verifikasi otorisasi Supervisor / Administrator untuk aksi cepat di kasir (mis. Void / Diskon).
    
    Tidak mengubah sesi login kasir yang sedang aktif dan tidak mengunci login akun secara global.
    """
    user = authenticate_supervisor_user(
        db,
        payload.username,
        payload.password,
        required_permission=payload.required_permission,
        target_store_id=current_user.warehouse_store_id,
    )
    role_name = user.role.name if user.role else "Cashier"

    logger.info(f"[SECURITY] Quick Supervisor Override disetujui oleh '{user.username}' (Role: {role_name}).")
    return {
        "ok": True,
        "user_id": user.id,
        "username": user.username,
        "full_name": user.full_name,
        "role": role_name
    }

# -----------------------------------------------------------------------------
# PERMISSIONS & RBAC ROLES ENDPOINTS (CENTRALIZED AUTO-DISCOVERY)
# -----------------------------------------------------------------------------

@router.get("/permissions/list")
def list_available_permissions(current_user: User = Depends(get_current_user)):
    """Menyajikan daftar dinamis seluruh hak akses modul aplikasi."""
    return get_all_registered_permissions()

@router.get("/roles")
def list_roles(
    current_user: User = Depends(require_permission("settings_rbac")),
    db: Session = Depends(get_db)
):
    roles = db.query(Role).all()
    if not roles:
        # Auto seed standard roles with dynamic permissions
        std_roles = [
            ("Admin", "Super Admin dengan hak akses penuh ke seluruh modul sistem", True),
            ("Supervisor", "Supervisor Toko dengan akses Master Data, Stok, Koreksi, dan Laporan", True),
            ("Cashier", "Kasir POS dengan hak akses Transaksi Kasir, Buka/Tutup Shift, dan Cetak Struk", False),
            ("Warehouse", "Staf Gudang/Inventori dengan hak akses Penerimaan Barang dan Stock Opname", False)
        ]
        for r_name, r_desc, r_manager in std_roles:
            perms_json = json.dumps(get_default_role_permissions(r_name))
            db.add(Role(name=r_name, description=r_desc, permissions=perms_json, is_manager=r_manager))
        db.commit()
        roles = db.query(Role).all()

    result = []
    for r in roles:
        perms_list = []
        if r.name.lower() == "admin":
            perms_list = [p["key"] for p in APP_MODULE_PERMISSIONS]
        elif r.permissions:
            try:
                perms_list = json.loads(r.permissions)
            except Exception:
                perms_list = get_default_role_permissions(r.name)
        else:
            perms_list = get_default_role_permissions(r.name)

        result.append({
            "id": r.id,
            "name": r.name,
            "description": r.description or "",
            "is_manager": bool(r.is_manager),
            "hourly_cost_rate": float(getattr(r, "hourly_cost_rate", 0) or 0.0),
            "permissions": perms_list
        })
    return result

def _require_admin_actor(current_user: User, detail: str) -> None:
    role_l = (getattr(getattr(current_user, "role", None), "name", None) or "").strip().lower()
    if role_l != "admin" and not has_permission(current_user, "*"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=detail)


@router.post("/roles")
def create_role(
    payload: RoleCreateSchema,
    current_user: User = Depends(require_permission("settings_rbac")),
    db: Session = Depends(get_db)
):
    _require_admin_actor(current_user, "Akses Ditolak: Hanya Administrator yang berhak membuat role sistem.")
    clean_name = payload.name.strip()
    if clean_name.lower() == "admin":
        raise HTTPException(status_code=400, detail="Nama role 'Admin' dicadangkan untuk Super Admin sistem dan tidak dapat dibuat ulang!")

    existing = db.query(Role).filter(Role.name.ilike(clean_name)).first()
    if existing:
        raise HTTPException(status_code=400, detail=f"Role '{payload.name}' sudah ada!")

    # Validasi kunci izin terhadap registry resmi
    if payload.permissions:
        valid_keys = {p["key"] for p in get_all_registered_permissions()}
        invalid = [k for k in payload.permissions if k not in valid_keys]
        if invalid:
            raise HTTPException(status_code=400, detail=f"Daftar izin memuat kunci tidak valid: {', '.join(invalid)}")

    perms_json = json.dumps(payload.permissions or [])
    new_role = Role(
        name=clean_name,
        description=payload.description.strip() if payload.description else "",
        permissions=perms_json,
        is_manager=bool(payload.is_manager),
        hourly_cost_rate=float(payload.hourly_cost_rate or 0.0),
    )
    db.add(new_role)
    db.flush()
    record_audit_log(db, current_user, "ROLE_CREATE", "role", new_role.id, f"Role '{new_role.name}' dibuat")
    db.commit()
    db.refresh(new_role)
    return {"message": "Role berhasil ditambahkan", "role_id": new_role.id}

@router.put("/roles/{role_id}")
def update_role(
    role_id: int,
    payload: RoleUpdateSchema,
    current_user: User = Depends(require_permission("settings_rbac")),
    db: Session = Depends(get_db)
):
    _require_admin_actor(current_user, "Akses Ditolak: Hanya Administrator yang berhak mengubah hak akses role.")
    role = db.query(Role).filter(Role.id == role_id).first()
    if not role:
        raise HTTPException(status_code=404, detail="Role tidak ditemukan!")

    is_admin_role = bool(role.name.lower() == "admin")

    if payload.name:
        clean_name = payload.name.strip()
        if is_admin_role and clean_name.lower() != "admin":
            raise HTTPException(status_code=400, detail="Role 'Admin' sistem bersifat bawaan dan tidak dapat diganti namanya!")
        if not is_admin_role and clean_name.lower() == "admin":
            raise HTTPException(status_code=400, detail="Tidak dapat mengubah nama role lain menjadi 'Admin'!")

        existing = db.query(Role).filter(Role.name.ilike(clean_name), Role.id != role_id).first()
        if existing:
            raise HTTPException(status_code=400, detail=f"Role dengan nama '{clean_name}' sudah ada!")
        role.name = clean_name

    if payload.description is not None:
        role.description = payload.description.strip()

    if payload.permissions is not None:
        if is_admin_role:
            role.permissions = json.dumps([p["key"] for p in APP_MODULE_PERMISSIONS])
        else:
            valid_keys = {p["key"] for p in get_all_registered_permissions()}
            invalid = [k for k in payload.permissions if k not in valid_keys]
            if invalid:
                raise HTTPException(status_code=400, detail=f"Daftar izin memuat kunci tidak valid: {', '.join(invalid)}")
            role.permissions = json.dumps(payload.permissions)

    # Role Admin sistem selalu berlevel manajerial (akses penuh laba/HPP)
    role.is_manager = True if is_admin_role else bool(
        role.is_manager if payload.is_manager is None else payload.is_manager
    )
    if payload.hourly_cost_rate is not None:
        role.hourly_cost_rate = float(payload.hourly_cost_rate)

    # 🛡️ PENCABUTAN SESI: Naikkan token_version pengguna ber-role ini agar izin lama langsung gugur
    db.query(User).filter(User.role_id == role_id).update(
        {User.token_version: User.token_version + 1},
        synchronize_session=False
    )
    record_audit_log(db, current_user, "ROLE_UPDATE", "role", role.id, f"Role '{role.name}' diperbarui")
    db.commit()
    return {"message": "Hak akses role berhasil disimpan", "role_id": role.id}

@router.delete("/roles/{role_id}")
def delete_role(
    role_id: int,
    current_user: User = Depends(require_permission("settings_rbac")),
    db: Session = Depends(get_db)
):
    _require_admin_actor(current_user, "Akses Ditolak: Hanya Administrator yang berhak menghapus role sistem.")
    role = db.query(Role).filter(Role.id == role_id).first()
    if not role:
        raise HTTPException(status_code=404, detail="Role tidak ditemukan!")

    if role.name.lower() == "admin":
        raise HTTPException(status_code=400, detail="Role Super Admin utama tidak dapat dihapus!")

    # Check if any user uses this role
    users_with_role = db.query(User).filter(User.role_id == role_id).count()
    if users_with_role > 0:
        raise HTTPException(status_code=400, detail=f"Tidak dapat menghapus role ini karena masih digunakan oleh {users_with_role} pengguna!")

    role_name_del = role.name
    db.delete(role)
    record_audit_log(db, current_user, "ROLE_DELETE", "role", role_id, f"Role '{role_name_del}' dihapus")
    db.commit()
    return {"message": "Role berhasil dihapus"}

@router.get("/users")
def list_users(
    include_photo: bool = False,
    current_user: User = Depends(require_permission("settings_rbac")),
    db: Session = Depends(get_db)
):
    scoped_store = resolve_scoped_store_id(current_user, None)
    q = db.query(User).options(joinedload(User.role), joinedload(User.store))
    if scoped_store is not None:
        q = q.filter(User.warehouse_store_id == scoped_store)
    users = q.order_by(User.id.asc()).all()
    result = []
    now = get_now_wib_naive()
    for u in users:
        is_locked = bool(u.locked_until and u.locked_until > now)
        remaining_lock_minutes = 0
        if is_locked and u.locked_until:
            remaining_lock_minutes = max(1, (int((u.locked_until - now).total_seconds()) + 59) // 60)

        result.append({
            "id": u.id,
            "username": u.username,
            "nik": u.nik,
            "display_nik": u.display_nik,
            "full_name": u.full_name,
            "email": u.email,
            "photo": u.photo if include_photo else None,
            "has_photo": bool(u.photo),
            "role_id": u.role_id,
            "role_name": u.role.name if u.role else "-",
            "store_id": u.warehouse_store_id,
            "store_name": u.store.name if u.store else "Semua Cabang",
            "is_active": u.is_active,
            "hourly_cost_rate": float(getattr(u, "hourly_cost_rate", 0) or 0.0),
            "failed_login_attempts": u.failed_login_attempts or 0,
            "locked_until": u.locked_until.isoformat() if u.locked_until else None,
            "is_locked": is_locked,
            "remaining_lock_minutes": remaining_lock_minutes
        })
    return result

@router.post("/users")
def create_user(
    payload: UserCreateSchema,
    current_user: User = Depends(require_permission("settings_rbac")),
    db: Session = Depends(get_db)
):
    existing = db.query(User).filter(User.username == payload.username.strip()).first()
    if existing:
        raise HTTPException(status_code=400, detail=f"Username '{payload.username}' sudah digunakan!")

    role = db.query(Role).filter(Role.id == payload.role_id).first()
    if not role:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Role dengan ID {payload.role_id} tidak ditemukan!"
        )

    # 🛡️ PENCABUTAN HAK ESKALASI NON-ADMIN (Temuan Kritis 1 & Audit 2):
    actor_is_admin = bool(current_user.role and current_user.role.name.strip().lower() == "admin") or has_permission(current_user, "*")
    if not actor_is_admin:
        if role.name.strip().lower() == "admin":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Eskalasi Hak Akses Ditolak: Hanya pengguna dengan Role Administrator yang berhak membuat akun dengan Role Admin!"
            )
        actor_perms = set(_extract_user_perms(current_user)[1])
        target_perms_raw = json.loads(role.permissions) if isinstance(role.permissions, str) and role.permissions else (role.permissions or get_default_role_permissions(role.name))
        target_perms = set(target_perms_raw or [])
        if "*" in target_perms or not target_perms.issubset(actor_perms) or (bool(role.is_manager) and not bool(current_user.role and current_user.role.is_manager)):
            logger.warning(f"[SECURITY ALERT] Percobaan eskalasi role oleh '{current_user.username}' -> role '{role.name}'.")
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Eskalasi Hak Akses Ditolak: Anda tidak dapat memberikan role dengan hak akses di luar wewenang Anda."
            )

    target_store_id = resolve_scoped_store_id(
        current_user,
        payload.warehouse_store_id,
        "Akses ditolak: Anda hanya dapat mendaftarkan pengguna untuk cabang Anda sendiri.",
    )

    if target_store_id is not None:
        store = db.query(WarehouseStore).filter(WarehouseStore.id == target_store_id).first()
        if not store:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Cabang/Toko dengan ID {target_store_id} tidak ditemukan!"
            )

    # ⚡ NIK NUMERIK AUTO INCREMENT (YYYYMM####)
    nik_val = None
    if payload.nik is not None and str(payload.nik).strip():
        try:
            nik_val = int(str(payload.nik).strip())
        except ValueError:
            raise HTTPException(status_code=400, detail="NIK harus berupa angka numerik!")
        dup_nik = db.query(User).filter(User.nik == nik_val).first()
        if dup_nik:
            raise HTTPException(status_code=400, detail=f"NIK {nik_val} sudah terdaftar untuk staf '{dup_nik.full_name}'!")
    else:
        # Otomatis generate NIK numerik unik (YYYYMM + 4 digit urutan auto-increment)
        nik_val = User.generate_next_nik(db)

    new_user = User(
        username=payload.username.strip(),
        nik=nik_val,
        password_hash=get_password_hash(payload.password),
        full_name=payload.full_name.strip(),
        email=payload.email,
        photo=_validate_user_photo_data_uri(payload.photo),
        role_id=payload.role_id,
        warehouse_store_id=target_store_id,
        hourly_cost_rate=float(payload.hourly_cost_rate or 0.0),
        is_active=True,
        token_version=1
    )
    db.add(new_user)
    db.flush()
    record_audit_log(
        db,
        current_user,
        "USER_CREATE",
        "user",
        new_user.id,
        f"User '{new_user.username}' didaftarkan (role_id={new_user.role_id}, store_id={target_store_id})",
        store_id=target_store_id,
    )
    db.commit()
    db.refresh(new_user)

    return {"message": "User berhasil didaftarkan", "user_id": new_user.id}

def _assert_actor_can_manage_target_role(current_user: User, target_user: User) -> None:
    """Cegah non-Admin memodifikasi/unlock/hapus akun dengan role lebih tinggi atau Admin."""
    if target_user.id == current_user.id:
        return
    actor_is_super = bool(
        (current_user.role and current_user.role.name.lower() == "admin")
        or has_permission(current_user, "*")
    )
    if actor_is_super:
        return
    target_is_admin = bool(
        target_user.username.lower() == "admin"
        or (target_user.role and target_user.role.name.lower() == "admin")
    )
    if target_is_admin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Akses Ditolak: Hanya Administrator yang berhak mengelola akun Administrator!"
        )
    actor_perms = set(_extract_user_perms(current_user)[1])
    target_perms = set(_extract_user_perms(target_user)[1])
    target_is_mgr = bool(target_user.role and target_user.role.is_manager)
    actor_is_mgr = bool(current_user.role and current_user.role.is_manager)
    if "*" in target_perms or not target_perms.issubset(actor_perms) or (target_is_mgr and not actor_is_mgr):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Eskalasi Hak Akses Ditolak: Anda tidak dapat mengelola akun dengan wewenang di atas akun Anda."
        )


def _enforce_manage_user_store(current_user: User, target_user: User, next_store_id: Optional[int] = None) -> None:
    """Pastikan user non-Admin cabang hanya mengelola akun di cabangnya sendiri."""
    actor_is_admin = bool(current_user.role and current_user.role.name.lower() == "admin")
    actor_store = getattr(current_user, "warehouse_store_id", None)
    if actor_is_admin or actor_store is None:
        return
    enforce_store_access(current_user, target_user.warehouse_store_id, "Akses ditolak: Anda hanya dapat mengelola akun staf cabang Anda sendiri!")
    if target_user.warehouse_store_id is None:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Akses ditolak: User cabang tidak dapat mengelola akun pusat/global!")
    if next_store_id is not None:
        enforce_store_access(current_user, next_store_id, "Akses ditolak: Anda tidak berhak memindahkan pengguna ke cabang lain!")


@router.put("/users/{user_id}")
def update_user(
    user_id: int,
    payload: UserUpdateSchema,
    current_user: User = Depends(require_permission("settings_rbac")),
    db: Session = Depends(get_db)
):
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User tidak ditemukan!")

    actor_is_admin = bool(current_user.role and current_user.role.name.lower() == "admin")
    target_user_is_admin = bool(user.username.lower() == "admin" or (user.role and user.role.name.lower() == "admin"))

    _assert_actor_can_manage_target_role(current_user, user)
    _enforce_manage_user_store(current_user, user, payload.warehouse_store_id)

    # 🛡️ PROTEKSI ADMIN TERAKHIR (Temuan Tinggi 4):
    def get_active_admin_count():
        return db.query(User).join(Role).filter(Role.name.ilike("admin"), User.is_active == True).count()

    # Cegah menonaktifkan diri sendiri
    if payload.is_active is False and user.id == current_user.id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Anda tidak dapat menonaktifkan akun Anda sendiri demi mencegah penguncian sistem!"
        )

    # Cegah menonaktifkan Admin terakhir
    if payload.is_active is False and target_user_is_admin and user.is_active:
        if get_active_admin_count() <= 1:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Operasi Ditolak: Sistem harus memiliki minimal satu akun Administrator yang aktif!"
            )

    token_needs_bump = False

    if payload.role_id is not None:
        role = db.query(Role).filter(Role.id == payload.role_id).first()
        if not role:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Role dengan ID {payload.role_id} tidak ditemukan!"
            )

        # 🛡️ PENCEGAHAN ESKALASI HAK AKSES (Temuan Kritis 1 & Audit 2):
        actor_is_super = actor_is_admin or has_permission(current_user, "*")
        if not actor_is_super:
            if role.name.strip().lower() == "admin":
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Eskalasi Hak Akses Ditolak: Hanya Administrator yang berhak menetapkan Role Admin!"
                )
            actor_perms = set(_extract_user_perms(current_user)[1])
            target_perms_raw = json.loads(role.permissions) if isinstance(role.permissions, str) and role.permissions else (role.permissions or get_default_role_permissions(role.name))
            target_perms = set(target_perms_raw or [])
            if "*" in target_perms or not target_perms.issubset(actor_perms) or (bool(role.is_manager) and not bool(current_user.role and current_user.role.is_manager)):
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Eskalasi Hak Akses Ditolak: Anda tidak dapat menaikkan pengguna ke role dengan izin di atas wewenang Anda."
                )

        if user.username.lower() == "admin" and role.name.lower() != "admin":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Role untuk akun Super Admin utama tidak dapat diubah menjadi non-Admin!"
            )

        # Cegah demosi Admin terakhir ke non-admin
        if target_user_is_admin and role.name.lower() != "admin":
            if get_active_admin_count() <= 1:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Operasi Ditolak: Sistem harus memiliki minimal satu akun Administrator yang aktif!"
                )

        if user.role_id != payload.role_id:
            user.role_id = payload.role_id
            token_needs_bump = True

    fields_set = getattr(payload, "model_fields_set", getattr(payload, "__fields_set__", set()))
    if "warehouse_store_id" in fields_set:
        if payload.warehouse_store_id is None:
            if not (actor_is_admin or getattr(current_user, "warehouse_store_id", None) is None):
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Akses ditolak: Hanya Admin/pusat yang berhak mengatur akun menjadi lintas cabang!"
                )
            if user.warehouse_store_id is not None:
                user.warehouse_store_id = None
                token_needs_bump = True
        else:
            store = db.query(WarehouseStore).filter(WarehouseStore.id == payload.warehouse_store_id).first()
            if not store:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Cabang/Toko dengan ID {payload.warehouse_store_id} tidak ditemukan!"
                )
            if user.warehouse_store_id != payload.warehouse_store_id:
                user.warehouse_store_id = payload.warehouse_store_id
                token_needs_bump = True

    if payload.nik is not None:
        if str(payload.nik).strip():
            try:
                new_nik = int(str(payload.nik).strip())
            except ValueError:
                raise HTTPException(status_code=400, detail="NIK harus berupa angka numerik!")
            dup_nik = db.query(User).filter(User.nik == new_nik, User.id != user_id).first()
            if dup_nik:
                raise HTTPException(status_code=400, detail=f"NIK {new_nik} sudah terdaftar untuk staf '{dup_nik.full_name}'!")
            user.nik = new_nik
        else:
            user.nik = None
    if payload.full_name is not None:
        user.full_name = payload.full_name.strip()
    if payload.email is not None:
        user.email = payload.email
    if "photo" in fields_set:
        user.photo = _validate_user_photo_data_uri(payload.photo)
    if payload.hourly_cost_rate is not None:
        user.hourly_cost_rate = float(payload.hourly_cost_rate)
    if payload.is_active is not None and user.is_active != payload.is_active:
        user.is_active = payload.is_active
        token_needs_bump = True
    if payload.password and payload.password.strip():
        user.password_hash = get_password_hash(payload.password.strip())
        user.must_change_password = False
        token_needs_bump = True

    # 🛡️ PENCABUTAN SESI AKTIF (Temuan Sedang 5):
    # Jika role, cabang, status aktif, atau password berubah, naikkan token_version agar sesi lama gugur
    if token_needs_bump:
        user.token_version = (user.token_version or 1) + 1

    record_audit_log(db, current_user, "USER_UPDATE", "user", user.id, f"User '{user.username}' diperbarui (active={user.is_active}, role_id={user.role_id})")
    db.commit()

    resp = {"message": "Data pengguna berhasil diperbarui", "user_id": user.id}
    if token_needs_bump and user.id == current_user.id:
        new_token, _ = _issue_user_token(user)
        resp["access_token"] = new_token
        resp["token_type"] = "bearer"

    return resp


@router.put("/users/{user_id}/photo")
def update_user_photo(
    user_id: int,
    payload: UserPhotoUpdateSchema,
    current_user: User = Depends(require_permission(["attendance_manage", "settings_rbac"])),
    db: Session = Depends(get_db)
):
    """Simpan atau hapus foto karyawan (Base64 PNG Data URI rasio 6:8 / 3:4) untuk cetak ID Card."""
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User tidak ditemukan!")
    actor_is_admin = bool(current_user.role and current_user.role.name.lower() == "admin")
    target_is_admin = bool(user.username.lower() == "admin" or (user.role and user.role.name.lower() == "admin"))
    if target_is_admin and not actor_is_admin and user.id != current_user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Hanya Administrator yang boleh mengubah foto akun Admin!")
    if user.id != current_user.id:
        _enforce_manage_user_store(current_user, user)
    user.photo = _validate_user_photo_data_uri(payload.photo)
    db.commit()
    db.refresh(user)
    return {"message": "Foto karyawan berhasil diperbarui.", "user_id": user.id, "photo": user.photo}


@router.post("/users/{user_id}/unlock")
def unlock_user(
    user_id: int,
    current_user: User = Depends(require_permission("settings_rbac")),
    db: Session = Depends(get_db)
):
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User tidak ditemukan!")
    _assert_actor_can_manage_target_role(current_user, user)
    _enforce_manage_user_store(current_user, user)

    user.failed_login_attempts = 0
    user.locked_until = None
    record_audit_log(db, current_user, "USER_UNLOCK", "user", user.id, f"Akun '{user.username}' dibuka kuncinya")
    db.commit()
    logger.info(f"[SECURITY] Akun '{user.username}' berhasil dibuka kuncinya oleh {current_user.username}.")
    return {"message": f"Kunci akun untuk user '{user.username}' berhasil dibuka.", "user_id": user.id}

@router.delete("/users/{user_id}")
def delete_user(
    user_id: int,
    current_user: User = Depends(require_permission("settings_rbac")),
    db: Session = Depends(get_db)
):
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User tidak ditemukan!")

    actor_is_admin = bool(current_user.role and current_user.role.name.lower() == "admin")
    target_user_is_admin = bool(user.username.lower() == "admin" or (user.role and user.role.name.lower() == "admin"))

    if user.username.lower() == "admin":
        raise HTTPException(status_code=400, detail="Akun Super Admin utama tidak dapat dihapus!")

    _assert_actor_can_manage_target_role(current_user, user)
    _enforce_manage_user_store(current_user, user)

    if user.id == current_user.id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Anda tidak dapat menghapus akun Anda sendiri yang sedang aktif!"
        )

    # 🛡️ PROTEKSI ADMIN TERAKHIR:
    if target_user_is_admin and user.is_active:
        active_admin_count = db.query(User).join(Role).filter(Role.name.ilike("admin"), User.is_active == True).count()
        if active_admin_count <= 1:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Operasi Ditolak: Tidak dapat menghapus satu-satunya akun Administrator yang aktif!"
            )

    try:
        del_uname = user.username
        db.delete(user)
        record_audit_log(db, current_user, "USER_DELETE", "user", user_id, f"User '{del_uname}' dihapus")
        db.commit()
    except Exception as exc:
        db.rollback()
        from sqlalchemy.exc import IntegrityError
        if isinstance(exc, IntegrityError) or "foreign key" in str(exc).lower():
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    f"Pengguna '{user.username}' tidak dapat dihapus permanen karena memiliki "
                    "riwayat transaksi/dokumen terkait (integritas audit sistem). "
                    "Silakan nonaktifkan akun dengan mengubah status Aktif menjadi Nonaktif."
                )
            )
        logger.exception(f"Gagal menghapus pengguna ID {user_id}: {exc}")
        raise HTTPException(status_code=500, detail="Gagal menghapus pengguna karena kesalahan sistem.")

    return {"message": "User berhasil dihapus"}
