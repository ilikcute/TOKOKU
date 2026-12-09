"""
Penyimpanan kredensial station yang dienkripsi (terutama Telegram Bot Token).

Menggantikan penyimpanan token plaintext di `station_config.json`.
Blob terenkripsi disimpan di `station_secrets.enc` (git-ignored) sebagai JSON:
    {"v": 1, "payload": "<Fernet-token>"}

Kunci enkripsi dibaca dari `TELEGRAM_ENCRYPTION_KEY` (baris di `.env` / environment),
format kunci Fernet standar (base64 url-safe, 32 byte).
"""

import json
import os
import sys

from dotenv import load_dotenv
import logging
logger = logging.getLogger(__name__)

if getattr(sys, "frozen", False):
    PROJECT_ROOT = os.path.dirname(os.path.abspath(sys.executable))
else:
    PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

load_dotenv(os.path.join(PROJECT_ROOT, ".env"))

SECRETS_FILE = os.path.join(PROJECT_ROOT, "station_secrets.enc")


def _get_encryption_key():
    return os.getenv("TELEGRAM_ENCRYPTION_KEY", "").strip() or None


def _fernet():
    try:
        from cryptography.fernet import Fernet

        key = _get_encryption_key()
        if not key:
            return None
        return Fernet(key.encode())
    except Exception:
        return None


def has_encryption_key() -> bool:
    return _get_encryption_key() is not None


def load_encrypted_token() -> str:
    """Mengembalikan token Telegram terdekripsi, atau None bila tidak ada/ketidaksesuaian kunci."""
    if not os.path.exists(SECRETS_FILE):
        return None
    try:
        with open(SECRETS_FILE, "r", encoding="utf-8") as f:
            blob = json.load(f)
        if blob.get("v") != 1:
            return None
        fernet = _fernet()
        if fernet is None:
            logger.warning("[SecretsStore] station_secrets.enc ada namun TELEGRAM_ENCRYPTION_KEY tidak valid/tidak tersedia.")
            return None
        return fernet.decrypt(blob["payload"].encode()).decode("utf-8")
    except Exception as e:
        logger.warning(f"[SecretsStore] Gagal membaca {SECRETS_FILE}: {e}")
        return None


def _restrict_windows_acl(path: str) -> None:
    """Batasi izin NTFS agar file secret hanya dapat diakses user Windows aktif."""
    if os.name != "nt":
        return
    try:
        import subprocess
        username = os.environ.get("USERNAME") or ""
        if not username:
            return
        domain = os.environ.get("USERDOMAIN") or ""
        principal = f"{domain}\\{username}" if domain else username
        subprocess.run(
            ["icacls", path, "/inheritance:r", "/grant:r", f"{principal}:(F)"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            timeout=5,
        )
    except Exception:
        pass


def save_encrypted_token(token: str) -> bool:
    """Menyimpan token secara terenkripsi. Melempar RuntimeError bila kunci belum di-set."""
    fernet = _fernet()
    if fernet is None:
        raise RuntimeError(
            "Kunci enkripsi keamanan (TELEGRAM_ENCRYPTION_KEY) belum dikonfigurasi di sistem kasir ini."
        )
    blob = {"v": 1, "payload": fernet.encrypt(token.encode()).decode("utf-8")}
    tmp_file = SECRETS_FILE + ".tmp"
    with open(tmp_file, "w", encoding="utf-8") as f:
        json.dump(blob, f)
    try:
        os.chmod(tmp_file, 0o600)
    except OSError:
        pass
    os.replace(tmp_file, SECRETS_FILE)
    try:
        os.chmod(SECRETS_FILE, 0o600)
    except OSError:
        pass
    _restrict_windows_acl(SECRETS_FILE)
    return True


def clear_encrypted_token():
    if os.path.exists(SECRETS_FILE):
        os.remove(SECRETS_FILE)