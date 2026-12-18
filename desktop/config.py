import sys
import json
import os
import threading

from dotenv import load_dotenv

from desktop.secrets_store import has_encryption_key, load_encrypted_token, save_encrypted_token
import logging
logger = logging.getLogger(__name__)

CONFIG_LOCK = threading.RLock()

load_dotenv()

if getattr(sys, "frozen", False):
    PROJECT_ROOT = os.path.dirname(os.path.abspath(sys.executable))
else:
    PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

CONFIG_FILE = os.path.join(PROJECT_ROOT, "station_config.json")
SQLITE_DB_PATH = os.path.join(PROJECT_ROOT, "tokoku.db")

DEFAULT_CONFIG = {
    "server_url": "http://localhost:8000",
    "station_id": "POS-01",
    "register_no": "POS-01",
    "store_id": 1,
    "store_name": "TOKOKU - Cabang Utama Merdeka",
    "store_logo": None,
    "qris_static_payload": None,
    "auto_print_receipt": True
}

def load_client_config():
    cfg = {**DEFAULT_CONFIG}
    has_legacy_token = False
    disk_cfg = {}
    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                disk_cfg = json.load(f)
                if "telegram_bot_token" in disk_cfg:
                    has_legacy_token = True
                for key in list(disk_cfg.keys()):
                    if key == "telegram_bot_token":
                        continue
                    cfg[key] = disk_cfg[key]
        except Exception:
            pass

        # 🛡️ Temuan 3: Enkripsi (jika memungkinkan) lalu bersihkan token Telegram plaintext warisan secara atomik
        if has_legacy_token and disk_cfg:
            legacy_tok = str(disk_cfg.get("telegram_bot_token") or "").strip()
            if legacy_tok and has_encryption_key() and not load_encrypted_token():
                try:
                    save_encrypted_token(legacy_tok)
                except Exception:
                    pass
            try:
                cleaned_disk = {k: v for k, v in disk_cfg.items() if k != "telegram_bot_token"}
                with CONFIG_LOCK:
                    tmp_file = f"{CONFIG_FILE}.tmp"
                    with open(tmp_file, "w", encoding="utf-8") as f:
                        json.dump(cleaned_disk, f, indent=2)
                    os.replace(tmp_file, CONFIG_FILE)
                logger.warning("[SECURITY NOTICE] Token Telegram plaintext warisan berhasil dihapus dari station_config.json.")
            except Exception as scrub_err:
                logger.warning(f"[SECURITY NOTICE] Gagal membersihkan token warisan: {scrub_err}")
    if not cfg.get("telegram_bot_token"):
        token = load_encrypted_token()
        if token:
            cfg["telegram_bot_token"] = token

    # Penyelarasan identitas kasir station_id dan register_no (gemini.md Bab 5.3)
    station = cfg.get("station_id") or cfg.get("register_no") or "POS-01"
    cfg["station_id"] = station
    cfg["register_no"] = station
    return cfg

def save_client_config(config_dict) -> bool:
    try:
        with CONFIG_LOCK:
            # Sinkronkan kedua key station_id dan register_no saat konfigurasi station disimpan (gemini.md Bab 5.3)
            station = config_dict.get("station_id") or config_dict.get("register_no") or "POS-01"
            config_dict["station_id"] = station
            config_dict["register_no"] = station

            data = {k: v for k, v in config_dict.items() if k != "telegram_bot_token"}
            data["station_id"] = station
            data["register_no"] = station
            tmp_file = f"{CONFIG_FILE}.tmp"
            with open(tmp_file, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2)
            os.replace(tmp_file, CONFIG_FILE)
        return True
    except Exception as e:
        logger.warning(f"Error saving station config: {e}")
        return False


def update_client_config(updates: dict, save: bool = True) -> bool:
    """Memperbarui client_config secara thread-safe di bawah CONFIG_LOCK."""
    with CONFIG_LOCK:
        client_config.update(updates)
        if save:
            return save_client_config(client_config)
        return True

def get_station_id(cfg=None) -> str:
    """Mengambil identifier station/register POS secara konsisten (gemini.md Bab 5.3)."""
    c = cfg if cfg is not None else client_config
    return str(c.get("station_id") or c.get("register_no") or "POS-01")

client_config = load_client_config()

# Diskon default tier member resmi sistem TOKOKU (sesuai app/config.py & CustomerTierEnum)
try:
    from app.config import CUSTOMER_TIER_DISCOUNTS, DEFAULT_TIER_SPEND_PER_POINT
except ImportError:
    CUSTOMER_TIER_DISCOUNTS = {
        "REGULAR": 0.0,
        "SILVER": 2.0,
        "GOLD": 5.0,
        "PLATINUM": 10.0,
    }
    DEFAULT_TIER_SPEND_PER_POINT = {
        "REGULAR": 1000.0,
        "SILVER": 1000.0,
        "GOLD": 1000.0,
        "PLATINUM": 1000.0,
    }

def get_pricetag_member_discount_pct(customers=None) -> float:
    """
    Mengambil persentase diskon member untuk label harga rak (shelf price tag)
    mengikuti CUSTOMER_TIER_DISCOUNTS (default tier Silver 2% kecuali diatur di config).
    Jika tidak ada data pelanggan sama sekali (customers kosong []), diskon adalah 0.0.
    """
    if customers is not None and len(customers) == 0:
        return 0.0

    # 1. Cek konfigurasi eksplisit jika toko mengatur persentase khusus label rak
    cfg_disc = client_config.get("pricetag_member_discount_percent")
    if cfg_disc is None:
        cfg_disc = client_config.get("member_discount_percent")
    if cfg_disc is not None:
        try:
            return float(cfg_disc)
        except (ValueError, TypeError):
            pass

    # 2. Cek tier standar yang dipilih untuk label rak (default SILVER -> 2.0%)
    target_tier = str(client_config.get("pricetag_member_tier", "SILVER")).strip().upper()
    return CUSTOMER_TIER_DISCOUNTS.get(target_tier, 0.0)


# ⚡ PPN-001: ATURAN HARGA BAYAR KONSUMEN (SUMBER TUNGGAL)
# Diimpor dari domain model app.utils.money untuk menjamin konsistensi
try:
    from app.utils.money import produk_kena_ppn, hitung_harga_bayar
except ImportError:
    def produk_kena_ppn(product) -> bool:
        if not isinstance(product, dict):
            return True
        val = product.get("is_taxable")
        if val is None:
            return True
        if isinstance(val, str):
            return val.strip().lower() not in ("0", "false", "no", "tidak", "")
        return bool(val)

    def hitung_harga_bayar(price, product=None, ppn_rate=0.0, price_includes_tax: bool = False) -> float:
        try:
            nilai = float(price or 0.0)
        except (TypeError, ValueError):
            return 0.0
        if price_includes_tax:
            return nilai
        try:
            rate = float(ppn_rate or 0.0)
        except (TypeError, ValueError):
            rate = 0.0
        if rate <= 0.0:
            return nilai
        if product is not None and not produk_kena_ppn(product):
            return nilai
        return round(nilai * (1.0 + rate / 100.0), 2)

