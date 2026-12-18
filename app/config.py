import os
import sys
import secrets
from dotenv import load_dotenv

if getattr(sys, "frozen", False):
    _env_path = os.path.join(os.path.dirname(os.path.abspath(sys.executable)), ".env")
    if os.path.exists(_env_path):
        load_dotenv(_env_path)
    else:
        load_dotenv()
else:
    _env_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".env")
    if os.path.exists(_env_path):
        load_dotenv(_env_path)
    else:
        load_dotenv()

# Nilai default/kunci yang TAMPAK di source code maupun riwayat git mana pun
# TIDAK PERNAH sah dipakai sebagai SECRET_KEY produksi.
_INSECURE_SECRET_KEYS = {
    "",
    "your_secret_key_here",
    "tokoku_super_secure_key_2026_default",
    "tokoku_retail_super_secret_jwt_key_2026_tokoku_retail",
}

def _restrict_secret_file_acl(path: str) -> None:
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    if os.name == "nt":
        try:
            import subprocess
            user = os.getenv("USERNAME")
            if user:
                subprocess.run(
                    ["icacls", path, "/inheritance:r", "/grant:r", f"{user}:(R,W)"],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False, timeout=5,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
        except Exception:
            pass


def _read_secret_from_env_file(path: str) -> str:
    if not os.path.exists(path):
        return ""
    with open(path, "r", encoding="utf-8") as rf:
        for line in rf.read().splitlines():
            s = line.strip()
            if s.startswith("SECRET_KEY="):
                val = s.split("=", 1)[1].strip().strip('"').strip("'")
                if val and val not in _INSECURE_SECRET_KEYS:
                    return val
    return ""


def _load_secret_key() -> str:
    secret = os.getenv("SECRET_KEY", "").strip()
    if secret in _INSECURE_SECRET_KEYS:
        # 1. Cek fallback file di direktori user (jika pernah dibuat saat .env tidak bisa ditulis)
        user_fallback_dir = os.path.join(os.path.expanduser("~"), ".tokoku")
        user_fallback_file = os.path.join(user_fallback_dir, "secret_key")
        if os.path.exists(user_fallback_file):
            try:
                with open(user_fallback_file, "r", encoding="utf-8") as f:
                    cached_key = f.read().strip()
                if cached_key and cached_key not in _INSECURE_SECRET_KEYS:
                    os.environ["SECRET_KEY"] = cached_key
                    return cached_key
            except Exception:
                pass

        # 2. Otomatis buat secret key acak yang kuat & aman agar aplikasi tidak crash (cegah duplikat saat startup paralel)
        generated = secrets.token_urlsafe(64)
        saved = False
        write_error = None
        try:
            target_env = _env_path
            existing_val = _read_secret_from_env_file(target_env)
            if existing_val:
                os.environ["SECRET_KEY"] = existing_val
                return existing_val
            lock_path = f"{target_env}.lock"
            if os.path.exists(lock_path):
                try:
                    import time
                    if time.time() - os.path.getmtime(lock_path) > 30:
                        os.remove(lock_path)
                except OSError:
                    pass
            fd = os.open(lock_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            try:
                if os.path.exists(target_env):
                    with open(target_env, "r", encoding="utf-8") as rf:
                        lines = rf.read().splitlines()
                    replaced = False
                    new_lines = []
                    for ln in lines:
                        if ln.strip().startswith("SECRET_KEY=") and not replaced:
                            new_lines.append(f"SECRET_KEY={generated}")
                            replaced = True
                        else:
                            new_lines.append(ln)
                    if not replaced:
                        new_lines.extend(["", "# Auto-generated Production Secret Key", f"SECRET_KEY={generated}"])
                    with open(target_env, "w", encoding="utf-8") as wf:
                        wf.write("\n".join(new_lines) + "\n")
                else:
                    with open(target_env, "w", encoding="utf-8") as wf:
                        wf.write(f"# Auto-generated Production Secret Key\nSECRET_KEY={generated}\n")
                _restrict_secret_file_acl(target_env)
                saved = True
            finally:
                os.close(fd)
                try:
                    os.remove(lock_path)
                except OSError:
                    pass
        except FileExistsError:
            # Concurrent startup: wait briefly for peer process to finish writing .env
            import time
            for _ in range(10):
                time.sleep(0.1)
                existing_val = _read_secret_from_env_file(target_env)
                if existing_val:
                    os.environ["SECRET_KEY"] = existing_val
                    return existing_val
            saved = False
            write_error = "lock file exists (concurrent startup)"
        except Exception as exc:
            saved = False
            write_error = exc

        # 3. Jika gagal menulis ke .env (misal izin read-only pada instalasi Program Files),
        # simpan ke fallback directory user agar tidak berubah acak setiap kali aplikasi di-restart.
        if not saved:
            try:
                os.makedirs(user_fallback_dir, exist_ok=True)
                with open(user_fallback_file, "w", encoding="utf-8") as f:
                    f.write(generated)
                _restrict_secret_file_acl(user_fallback_file)
                print(
                    f"[SECURITY] Peringatan: Berkas .env tidak dapat ditulis ({write_error}). "
                    f"SECRET_KEY berhasil dipersistenkan di '{user_fallback_file}' agar sesi login tidak invalid saat restart."
                )
            except Exception as e_user:
                print(f"[SECURITY] PERINGATAN KRITIS: Gagal menyimpan SECRET_KEY ke direktori user: {e_user}")

        os.environ["SECRET_KEY"] = generated
        return generated
    return secret

class Settings:
    DATABASE_URL: str = os.getenv("DATABASE_URL", "mysql+pymysql://root:@localhost:3306/pos_inventory_db")
    AUTO_CREATE_DB: bool = os.getenv("AUTO_CREATE_DB", "true").lower() in ("true", "1", "yes")
    SECRET_KEY: str = _load_secret_key()
    ALGORITHM: str = os.getenv("ALGORITHM", "HS256")
    ACCESS_TOKEN_EXPIRE_MINUTES: int = int(os.getenv("ACCESS_TOKEN_EXPIRE_MINUTES") or "1440")
    APP_NAME: str = os.getenv("APP_NAME") or "TOKOKU POS & Retail Inventory"
    HOST: str = os.getenv("HOST") or "127.0.0.1"
    PORT: int = int(os.getenv("PORT") or "8000")
    ALLOWED_ORIGINS: list = [
        orig.strip() for orig in (os.getenv(
            "ALLOWED_ORIGINS",
            "http://localhost:8000,http://127.0.0.1:8000,http://localhost:3000,http://127.0.0.1:3000"
        ) or "").split(",") if orig.strip()
    ]
    DEBUG: bool = (os.getenv("DEBUG") or "False").lower() in ("true", "1", "yes")

    # ⚡ PPN-001 (FASE 2): Tarif PPN keluaran dalam persen.
    #   0.0  = PPN tidak dihitung (perilaku sebelum Fase 2; default aman)
    #  11.0  = PPN 11% untuk produk yang bertanda products.is_taxable = True
    #
    # Harga jual produk (products.sell_price) adalah EKSKLUSIF PPN, sehingga:
    #   grand_total = subtotal - diskon + tax
    #
    # CATATAN URUTAN AKTIVASI: jangan menyalakan tarif ini sebelum layar kasir
    # (desktop/views/pos_view.py) ikut menghitung pajak. Layar kasir masih
    # menghitung total tagihan sendiri tanpa pajak dan mengirim pay_amount dari
    # angka itu, sehingga server akan menolak pembayaran TUNAI dengan pesan
    # "Nominal pembayaran kurang" begitu tarif ini aktif.
    PPN_RATE: float = float(os.getenv("PPN_RATE") or "0.0")
    PRICE_INCLUDES_TAX: bool = (os.getenv("PRICE_INCLUDES_TAX") or "false").lower() in ("true", "1", "yes")

    # ⚡ PERF-002: Connection Pool Tuning (configurable via .env).
    # Default 10 + 20 overflow = max 30 koneksi, agar tidak menghabiskan
    # max_connections MySQL (default 151) terutama jika multi-instance.
    DB_POOL_SIZE: int = int(os.getenv("DB_POOL_SIZE") or "10")
    DB_MAX_OVERFLOW: int = int(os.getenv("DB_MAX_OVERFLOW") or "20")
    DB_POOL_TIMEOUT: int = int(os.getenv("DB_POOL_TIMEOUT") or "30")
    DB_POOL_RECYCLE: int = int(os.getenv("DB_POOL_RECYCLE") or "1800")

settings = Settings()

# Diskon default tier member resmi sistem TOKOKU (sesuai CustomerTierEnum di app/models.py)
CUSTOMER_TIER_DISCOUNTS = {
    "REGULAR": 0.0,
    "SILVER": 2.0,     # Potongan harga member; harga grosir bertingkat berlaku untuk semua konsumen
    "GOLD": 5.0,
    "PLATINUM": 10.0,
}

# Standar perolehan poin belanja per tier member (Smart Hybrid: belanja per Rp X = 1 Poin)
DEFAULT_TIER_SPEND_PER_POINT = {
    "REGULAR": 1000.0,
    "SILVER": 1000.0,
    "GOLD": 1000.0,
    "PLATINUM": 1000.0,
}
