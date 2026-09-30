import sys
import json
import os

from dotenv import load_dotenv

from desktop.secrets_store import load_encrypted_token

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
    "store_id": 1,
    "store_name": "TOKOKU - Cabang Utama Merdeka",
    "auto_print_receipt": True
}

def load_client_config():
    cfg = {**DEFAULT_CONFIG}
    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                disk_cfg = json.load(f)
                for key in list(disk_cfg.keys()):
                    if key == "telegram_bot_token":
                        continue
                    cfg[key] = disk_cfg[key]
        except Exception:
            pass
    if not cfg.get("telegram_bot_token"):
        token = load_encrypted_token()
        if token:
            cfg["telegram_bot_token"] = token
    return cfg

def save_client_config(config_dict):
    try:
        data = {k: v for k, v in config_dict.items() if k != "telegram_bot_token"}
        with open(CONFIG_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
    except Exception as e:
        print(f"Error saving station config: {e}")

client_config = load_client_config()

# Diskon default tier member resmi sistem TOKOKU (sesuai CustomerTierEnum di app/models.py)
CUSTOMER_TIER_DISCOUNTS = {
    "REGULAR": 0.0,
    "SILVER": 2.0,     # Member dasar ritel (2%)
    "GOLD": 5.0,       # Member Gold (5%)
    "PLATINUM": 10.0,  # Member Platinum (10%)
}

def get_pricetag_member_discount_pct(customers=None) -> float:
    """
    Mengambil persentase diskon member untuk label harga rak (shelf price tag).
    Alih-alih mengambil nilai maksimum (max) dari seluruh data pelanggan (yang rentan
    terdistorsi oleh 1 pelanggan VIP atau kesalahan input), sistem merujuk ke diskon tier
    resmi CustomerTierEnum (default: Silver 2.0%) atau konfigurasi aktif toko.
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

    # 2. Cek tier standar yang dipilih untuk label rak (default: SILVER = 2.0%)
    target_tier = str(client_config.get("pricetag_member_tier", "SILVER")).strip().upper()
    return CUSTOMER_TIER_DISCOUNTS.get(target_tier, 2.0)

