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
