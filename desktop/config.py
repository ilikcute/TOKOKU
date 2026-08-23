import os
import json

CONFIG_FILE = "station_config.json"

DEFAULT_CONFIG = {
    "server_url": "http://localhost:8000",
    "station_id": "POS-01",
    "store_id": 1,
    "store_name": "TOKOKU - Cabang Utama Merdeka",
    "auto_print_receipt": True
}

def load_client_config():
    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                cfg = json.load(f)
                return {**DEFAULT_CONFIG, **cfg}
        except Exception:
            pass
    return DEFAULT_CONFIG.copy()

def save_client_config(config_dict):
    try:
        with open(CONFIG_FILE, "w", encoding="utf-8") as f:
            json.dump(config_dict, f, indent=2)
    except Exception as e:
        print(f"Error saving station config: {e}")

client_config = load_client_config()
