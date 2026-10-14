import bcrypt
import jwt
from jwt import InvalidTokenError as JWTError
from datetime import datetime, timedelta, timezone
from typing import Optional, List, Union
import json
from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models import User, Role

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

def get_current_user(token: Optional[str] = Depends(oauth2_scheme), db: Session = Depends(get_db)) -> User:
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

    user = db.query(User).filter(User.username == username).first()
    if user is None:
        raise credentials_exception
    if not user.is_active:
        raise HTTPException(status_code=400, detail="Pengguna ini sedang nonaktif")
    return user

def get_current_user_optional(token: Optional[str] = Depends(oauth2_scheme), db: Session = Depends(get_db)) -> Optional[User]:
    if not token:
        return None
    try:
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
        username: str = payload.get("sub")
        if username is None:
            return None
        user = db.query(User).filter(User.username == username, User.is_active == True).first()
        return user
    except Exception:
        return None

def require_role(roles: List[str]):
    allowed = set(roles)
    def role_checker(current_user: User = Depends(get_current_user)):
        user_role = current_user.role.name if current_user.role else ""
        # "Admin" diizinkan secara eksplisit untuk semua endpoint (exact match,
        # bukan cek substring yang rawan bypass via role seperti "Sub-Admin").
        if user_role != "Admin" and user_role not in allowed:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Akses ditolak. Fitur ini memerlukan hak akses: {', '.join(roles)}"
            )
        return current_user
    return role_checker


def get_user_permissions(user: User) -> List[str]:
    """Mengambil daftar permission keys aktif untuk pengguna."""
    if not user.role:
        return []
    role_name = user.role.name
    if role_name.lower() == "admin":
        from app.permissions_registry import get_all_registered_permissions
        return [p["key"] for p in get_all_registered_permissions()] + ["*"]

    from app.permissions_registry import get_default_role_permissions
    if user.role.permissions:
        try:
            perms = json.loads(user.role.permissions) if isinstance(user.role.permissions, str) else user.role.permissions
            if isinstance(perms, list) and perms:
                return perms
        except Exception:
            pass
    return get_default_role_permissions(role_name)


def require_permission(permission: Union[str, List[str]]):
    """
    Dependency FastAPI untuk otorisasi berbasis granular permission key (RBAC).
    
    Aturan evaluasi:
    1. Role 'Admin' selalu memiliki hak akses penuh (Super Admin bypass).
    2. Jika pengguna memiliki permission '*', diizinkan.
    3. Jika permission berupa string tunggal atau list, cukup salah satu cocok untuk diizinkan.
    4. Jika tidak memiliki hak akses, melempar HTTP 403 Forbidden.
    """
    needed_permissions = [permission] if isinstance(permission, str) else list(permission)

    def permission_checker(current_user: User = Depends(get_current_user)):
        user_role = current_user.role.name if current_user.role else ""
        if user_role.lower() == "admin":
            return current_user

        user_perms = set(get_user_permissions(current_user))
        if "*" in user_perms or any(p in user_perms for p in needed_permissions):
            return current_user

        perm_desc = ", ".join(needed_permissions)
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Akses ditolak. Fitur ini memerlukan hak akses modul: '{perm_desc}'"
        )
    return permission_checker

