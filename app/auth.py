import bcrypt
import jwt
from jwt import InvalidTokenError as JWTError
from datetime import datetime, timedelta, timezone
from typing import Dict, Optional, List, Union
import json
import re
import threading
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session, joinedload

from app.config import settings
from app.database import get_db
from app.models import User

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/token", auto_error=False)

# Dummy bcrypt hash valid untuk mitigasi side-channel timing attack pada user enumeration
DUMMY_BCRYPT_HASH = "$2b$12$e8y8k4X6p4V.6Jv4kZ7ybeu8YqXgN8Wq6fS7YnO0VjB8R1z5PjU.S"

def verify_password(plain_password: str, hashed_password: str) -> bool:
    try:
        pw_bytes = plain_password.encode("utf-8")[:72]
        return bcrypt.checkpw(pw_bytes, hashed_password.encode("utf-8"))
    except Exception:
        return False

def get_password_hash(password: str) -> str:
    # Truncate to 72 bytes maximum for bcrypt safety
    pw_bytes = password.encode("utf-8")[:72]
    salt = bcrypt.gensalt()
    return bcrypt.hashpw(pw_bytes, salt).decode("utf-8")

def create_access_token(data: dict, expires_delta: Optional[timedelta] = None) -> str:
    to_encode = data.copy()
    now_utc = datetime.now(timezone.utc)
    if expires_delta:
        expire = now_utc + expires_delta
    else:
        expire = now_utc + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    to_encode.update({"exp": expire})
    encoded_jwt = jwt.encode(to_encode, settings.SECRET_KEY, algorithm=settings.ALGORITHM)
    return encoded_jwt

def _is_token_version_valid(user: User, payload: dict) -> bool:
    expected_v = getattr(user, "token_version", None)
    if expected_v is None:
        return True
    token_v = payload.get("v")
    if token_v is None:
        return int(expected_v) <= 1
    return token_v == expected_v


_PASSWORD_CHANGE_ALLOWED_PATHS = {
    "/api/auth/change-password",
    "/api/auth/logout",
    "/api/auth/me",
}


def get_current_user(
    token: Optional[str] = Depends(oauth2_scheme),
    db: Session = Depends(get_db),
    request: Request = None,
) -> User:
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Sesi telah berakhir atau kredensial otentikasi tidak valid",
        headers={"WWW-Authenticate": "Bearer"},
    )
    if not token:
        raise credentials_exception

    try:
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
        username: str = payload.get("sub")
        if username is None:
            raise credentials_exception
    except JWTError:
        raise credentials_exception

    try:
        user = db.query(User).options(joinedload(User.role)).filter(User.username == username).first()
    except Exception as db_exc:
        try:
            db.rollback()
        except Exception:
            pass
        err_lower = str(db_exc).lower()
        if any(k in err_lower for k in ("1146", "1054", "doesn't exist", "unknown column", "no such table", "no such column")):
            from app.database import is_restore_in_progress, heal_database_schema_if_needed
            if is_restore_in_progress():
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail="Database sedang dalam proses pemulihan (Restore). Mohon tunggu beberapa saat..."
                )
            if heal_database_schema_if_needed(db_exc):
                user = db.query(User).options(joinedload(User.role)).filter(User.username == username).first()
            else:
                raise
        else:
            raise

    if user is None:
        raise credentials_exception
    if not user.is_active:
        raise HTTPException(status_code=400, detail="Pengguna ini sedang nonaktif")
    if not _is_token_version_valid(user, payload):
        raise credentials_exception
    if getattr(user, "must_change_password", False):
        req_path = request.url.path if (request is not None and getattr(request, "url", None)) else ""
        if req_path and req_path not in _PASSWORD_CHANGE_ALLOWED_PATHS:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Wajib mengganti kata sandi default terlebih dahulu sebelum mengakses sistem.",
            )
    return user

def get_current_user_optional(token: Optional[str] = Depends(oauth2_scheme), db: Session = Depends(get_db)) -> Optional[User]:
    if not token:
        return None
    try:
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
        username: str = payload.get("sub")
        if username is None:
            return None
        user = db.query(User).options(joinedload(User.role)).filter(User.username == username, User.is_active == True).first()
        if not user or not _is_token_version_valid(user, payload):
            return None
        if getattr(user, "must_change_password", False):
            return None
        return user
    except Exception:
        return None

def get_user_permissions(user: User) -> List[str]:
    """Mengambil daftar permission keys aktif untuk pengguna."""
    role = getattr(user, "role", None)
    if not role:
        return []
    role_name = getattr(role, "name", None)

    # Admin selalu memiliki akses penuh ke seluruh modul
    if (role_name or "").strip().lower() == "admin":
        from app.permissions_registry import get_default_role_permissions
        return get_default_role_permissions("Admin")

    raw_perms = getattr(role, "permissions", None)
    if raw_perms:
        try:
            perms = json.loads(raw_perms)
            if isinstance(perms, list):
                return perms
        except Exception:
            pass

    from app.permissions_registry import get_default_role_permissions
    return get_default_role_permissions(role_name)


def require_permission(permission_keys: Union[str, List[str]]):
    """
    Dependency RBAC Granular: Memastikan user memiliki minimal salah satu
    dari permission_keys yang diminta (atau merupakan Admin).
    """
    if isinstance(permission_keys, str):
        req_keys = {permission_keys}
    else:
        req_keys = set(permission_keys)

    def perm_checker(current_user: User = Depends(get_current_user)):
        user_role = current_user.role.name if current_user.role else ""
        if user_role.strip().lower() == "admin":
            return current_user

        user_perms = set(get_user_permissions(current_user))
        if "*" in user_perms:
            return current_user
        if not req_keys.intersection(user_perms):
            keys_fmt = ", ".join(repr(k) for k in sorted(req_keys))
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Akses ditolak. Akun Anda ({user_role}) tidak memiliki izin untuk fitur ini ({', '.join(sorted(req_keys))}). Role Anda memerlukan hak akses modul: {keys_fmt}."
            )
        return current_user

    return perm_checker


def has_permission(user: User, perm_key: str) -> bool:
    """Memeriksa apakah objek user memiliki permission key tertentu (Admin selalu True)."""
    if not user:
        return False
    user_role = getattr(user, "role", None)
    if user_role and (getattr(user_role, "name", None) or "").strip().lower() == "admin":
        return True
    perms = get_user_permissions(user)
    return "*" in perms or perm_key in perms


_COST_VIEW_PERMISSIONS = {
    "master_products",
    "master_products_price",
    "report_financial",
    "purchase_order",
    "purchase_receipt",
    "purchase_return",
}


def can_view_cost(user: Optional[User]) -> bool:
    """True jika user berwenang melihat HPP (buy_price), COGS, dan margin laba."""
    if not user:
        return False
    role = getattr(user, "role", None)
    if role and ((getattr(role, "name", "") or "").strip().lower() == "admin" or bool(getattr(role, "is_manager", False))):
        return True
    perms = set(get_user_permissions(user))
    return "*" in perms or bool(perms.intersection(_COST_VIEW_PERMISSIONS))


def _is_global_store_actor(current_user: Optional[User]) -> bool:
    """Admin, wildcard '*', dan akun pusat tanpa warehouse_store_id diizinkan lintas cabang."""
    if not current_user:
        return True
    role_l = str(getattr(getattr(current_user, "role", None), "name", "") or "").strip().lower()
    if role_l == "admin" or has_permission(current_user, "*"):
        return True
    return getattr(current_user, "warehouse_store_id", None) is None


def enforce_store_access(
    current_user: Optional[User],
    store_id: Optional[int],
    detail: str = "Akses ditolak: Anda tidak memiliki izin mengakses data cabang toko lain!",
) -> None:
    """Tolak (403) jika user cabang non-Admin mengakses data milik store_id lain."""
    if store_id is None or _is_global_store_actor(current_user):
        return
    u_store = getattr(current_user, "warehouse_store_id", None)
    if int(u_store) != int(store_id):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=detail)


def validate_raster_image_data_uri(
    raw: Optional[str], max_chars: int = 600_000, label: str = "gambar"
) -> Optional[str]:
    """Validasi Data URI gambar raster (menolak SVG/non-gambar dan batas ukuran)."""
    if raw is None:
        return None
    cleaned = raw.strip()
    if not cleaned:
        return None
    if len(cleaned) > max_chars:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Ukuran {label} terlalu besar (maksimal ~400 KB).",
        )
    if not re.match(r"^data:image/(?:png|jpe?g|webp|gif)[;,]", cleaned, re.IGNORECASE):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Format {label} harus berupa gambar raster (PNG/JPG/WEBP/GIF).",
        )
    return cleaned


def resolve_scoped_store_id(
    current_user: Optional[User],
    requested_store_id: Optional[int],
    detail: str = "Akses ditolak: Anda hanya dapat mengakses data cabang toko Anda sendiri!",
) -> Optional[int]:
    """Kunci filter store_id ke cabang user non-Admin (atau tolak 403 bila meminta cabang lain)."""
    if _is_global_store_actor(current_user):
        return requested_store_id
    raw_store = getattr(current_user, "warehouse_store_id", None)
    if raw_store is None:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=detail)
    u_store = int(raw_store)
    if requested_store_id is not None and int(requested_store_id) != u_store:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=detail)
    return u_store


# Shared rate-limiter untuk token mobile opname (KKSO & Aktiva Tetap):
# Dikunci per (client_ip, scope_key) agar 1 perangkat salah tidak memblokir HP petugas lain di LAN.
_OPNAME_TOKEN_FAIL_LOCK = threading.Lock()
_opname_token_fails: Dict[str, tuple[int, Optional[datetime]]] = {}
_OPNAME_TOKEN_MAX_FAILS = 10
_OPNAME_TOKEN_LOCK_MINUTES = 5


def resolve_request_ip(request: Optional[Request]) -> str:
    if request is not None and getattr(request, "client", None) and request.client.host:
        return str(request.client.host)[:64]
    return "unknown"


def _opname_rate_key(client_ip: str, scope_key: str) -> str:
    return f"{client_ip or 'unknown'}|{scope_key}"


def check_opname_token_rate_limit(scope_key: str, client_ip: str = "unknown", label: str = "opname") -> None:
    now = datetime.now(timezone.utc)
    rkey = _opname_rate_key(client_ip, scope_key)
    with _OPNAME_TOKEN_FAIL_LOCK:
        _, locked_until = _opname_token_fails.get(rkey, (0, None))
        if locked_until and locked_until > now:
            raise HTTPException(
                status_code=429,
                detail=f"Terlalu banyak percobaan token {label} yang gagal dari perangkat ini. Coba lagi dalam beberapa menit.",
            )
        if locked_until and locked_until <= now:
            _opname_token_fails.pop(rkey, None)


def record_opname_token_failure(scope_key: str, client_ip: str = "unknown") -> None:
    now = datetime.now(timezone.utc)
    rkey = _opname_rate_key(client_ip, scope_key)
    with _OPNAME_TOKEN_FAIL_LOCK:
        if len(_opname_token_fails) > 2000:
            expired = [k for k, (_, lu) in _opname_token_fails.items() if lu and lu <= now]
            for k in expired:
                _opname_token_fails.pop(k, None)
            while len(_opname_token_fails) > 2000:
                _opname_token_fails.pop(next(iter(_opname_token_fails)), None)
        count, _ = _opname_token_fails.get(rkey, (0, None))
        count += 1
        locked_until = (now + timedelta(minutes=_OPNAME_TOKEN_LOCK_MINUTES)) if count >= _OPNAME_TOKEN_MAX_FAILS else None
        _opname_token_fails[rkey] = (count, locked_until)


def clear_opname_token_failures(scope_key: str, client_ip: Optional[str] = None) -> None:
    with _OPNAME_TOKEN_FAIL_LOCK:
        if client_ip is not None:
            _opname_token_fails.pop(_opname_rate_key(client_ip, scope_key), None)
        else:
            suffix = f"|{scope_key}"
            for k in [key for key in _opname_token_fails if key == scope_key or key.endswith(suffix)]:
                _opname_token_fails.pop(k, None)


