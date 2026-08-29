import os
import sys
import json
import logging
from datetime import datetime

# Set Project Root in sys.path
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

CONFIG_PATH = os.path.join(PROJECT_ROOT, "backup_schedule_config.json")
LOG_DIR = os.path.join(PROJECT_ROOT, "logs")
os.makedirs(LOG_DIR, exist_ok=True)
LOG_FILE = os.path.join(LOG_DIR, "scheduled_backup.log")

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.FileHandler(LOG_FILE, encoding="utf-8"),
        logging.StreamHandler(sys.stdout)
    ]
)

def load_schedule_config() -> dict:
    default_cfg = {
        "enabled": True,
        "frequency": "DAILY",
        "time": "23:00",
        "backup_mysql": True,
        "backup_sqlite": True,
        "verify_mysql": True,
        "destination_dir": "backups",
        "retention_enabled": True,
        "retention_max_files": 14,
        "retention_days": 30,
        "telegram_notification": True,
        "last_run": None,
        "last_status": None,
        "last_error": None
    }
    if os.path.exists(CONFIG_PATH):
        try:
            with open(CONFIG_PATH, "r", encoding="utf-8") as f:
                loaded = json.load(f)
                default_cfg.update(loaded)
        except Exception as e:
            logging.warning(f"Gagal membaca `{CONFIG_PATH}`: {e}. Menggunakan konfigurasi default.")
    return default_cfg

def save_schedule_config(cfg: dict):
    try:
        with open(CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump(cfg, f, indent=2)
    except Exception as e:
        logging.error(f"Gagal menyimpan status backup ke `{CONFIG_PATH}`: {e}")

def run_scheduled_backup():
    logging.info("=" * 60)
    logging.info("MEMULAI RUNNER BACKUP TERJADWAL TOKOKU")
    logging.info("=" * 60)

    cfg = load_schedule_config()
    if not cfg.get("enabled", True):
        logging.info("Penjadwalan backup berstatus NON-AKTIF (enabled=False). Eksekusi dilewati.")
        return 0

    dest_dir = cfg.get("destination_dir", "backups")
    if not os.path.isabs(dest_dir):
        dest_dir = os.path.join(PROJECT_ROOT, dest_dir)
    os.makedirs(dest_dir, exist_ok=True)

    ret_days = cfg.get("retention_days", 30) if cfg.get("retention_enabled", True) else None
    ret_files = cfg.get("retention_max_files", 14) if cfg.get("retention_enabled", True) else None

    from tools.backup_db import run_full_backup

    try:
        res = run_full_backup(
            output_dir=dest_dir,
            backup_mysql=cfg.get("backup_mysql", True),
            backup_sqlite=cfg.get("backup_sqlite", True),
            verify_mysql=cfg.get("verify_mysql", True),
            retention_days=ret_days,
            retention_max_files=ret_files
        )

        cfg["last_run"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        cfg["last_status"] = res.get("status", "UNKNOWN")
        cfg["last_error"] = None if res.get("status") == "SUCCESS" else str(res)
        save_schedule_config(cfg)

        logging.info(f"Hasil Eksekusi: Status={res.get('status')}")
        if res.get("mysql"):
            logging.info(f"MySQL Backup: {res['mysql'].get('status')} -> {res['mysql'].get('backup_file')}")
        if res.get("sqlite"):
            logging.info(f"SQLite Backup: {res['sqlite'].get('status')} -> {res['sqlite'].get('backup_file')}")
        if res.get("retention"):
            logging.info(f"Retensi File: Terhapus={res['retention'].get('total_deleted')} file")

        # Notifikasi Telegram jika aktif
        if cfg.get("telegram_notification", True):
            try:
                from desktop.telegram_notifier import send_backup_notification
                send_backup_notification(res)
            except Exception as tg_err:
                logging.warning(f"Notifikasi Telegram gagal dikirim: {tg_err}")

        logging.info("Runner backup terjadwal selesai dengan sukses.")
        return 0 if res.get("status") == "SUCCESS" else 1

    except Exception as err:
        logging.error(f"FATAL ERROR saat menjalankan backup terjadwal: {err}", exc_info=True)
        cfg["last_run"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        cfg["last_status"] = "FAILED"
        cfg["last_error"] = str(err)
        save_schedule_config(cfg)
        return 1

if __name__ == "__main__":
    exit_code = run_scheduled_backup()
    sys.exit(exit_code)
