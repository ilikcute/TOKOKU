import os
import sys
import json
import logging

if getattr(sys, "frozen", False):
    PROJECT_ROOT = os.path.dirname(os.path.abspath(sys.executable))
else:
    PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)
from app.utils.timezone import get_now_wib_naive

CONFIG_PATH = os.path.join(PROJECT_ROOT, "backup_schedule_config.json")
LOG_DIR = os.path.join(PROJECT_ROOT, "logs")
LOG_FILE = os.path.join(LOG_DIR, "scheduled_backup.log")

def setup_runner_logging():
    """Mengonfigurasi logging file runner hanya saat dijalankan aktif (bukan saat diimpor)."""
    try:
        os.makedirs(LOG_DIR, exist_ok=True)
        logging.basicConfig(
            level=logging.INFO,
            format="%(asctime)s [%(levelname)s] %(message)s",
            handlers=[
                logging.FileHandler(LOG_FILE, encoding="utf-8"),
                logging.StreamHandler(sys.stdout)
            ]
        )
    except Exception:
        logging.basicConfig(level=logging.INFO, stream=sys.stdout)

def load_schedule_config() -> dict:
    default_cfg = {
        "enabled": True,
        "frequency": "DAILY",
        "time": "23:00",
        "backup_mysql": True,
        "backup_sqlite": True,
        "verify_mysql": False,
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

def save_schedule_config(cfg: dict) -> bool:
    try:
        with open(CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump(cfg, f, indent=2)
        return True
    except Exception as e:
        logging.error(f"Gagal menyimpan status backup ke `{CONFIG_PATH}`: {e}")
        return False

def check_mysql_connection_preflight() -> tuple[bool, str]:
    """
    Menguji koneksi langsung ke MySQL Server via PyMySQL sebelum mysqldump dijalankan.
    Mengembalikan (is_connected: bool, message: str).
    """
    import pymysql
    from app.config import settings
    from tools.backup_db import parse_db_url

    try:
        cfg = parse_db_url(settings.DATABASE_URL)
        conn = pymysql.connect(
            host=cfg["host"],
            user=cfg["user"],
            password=cfg["password"],
            port=int(cfg["port"]) if str(cfg["port"]).isdigit() else 3306,
            database=cfg["db_name"],
            connect_timeout=4
        )
        conn.close()
        return True, "Koneksi MySQL aktif dan dapat diakses."
    except Exception as e:
        return False, str(e)

def run_scheduled_backup():
    setup_runner_logging()
    logging.info("=" * 60)
    logging.info("MEMULAI RUNNER BACKUP TERJADWAL TOKOKU")
    logging.info("=" * 60)

    cfg = load_schedule_config()
    if not cfg.get("enabled", True):
        logging.info("Penjadwalan backup berstatus NON-AKTIF (enabled=False). Eksekusi dilewati.")
        return 0

    import tempfile
    from tools.backup_db import run_full_backup, ensure_writable_output_dir, _private_runtime_dir

    try:
        with tempfile.TemporaryFile(mode="w+b"):
            pass
    except Exception:
        # Proses Task Scheduler Low Integrity tidak bisa menulis Temp OS; alihkan ke dir aman proyek
        safe_tmp = _private_runtime_dir("tmp")
        tempfile.tempdir = safe_tmp
        os.environ["TEMP"] = safe_tmp
        os.environ["TMP"] = safe_tmp

    dest_dir = cfg.get("destination_dir", "backups")
    if not os.path.isabs(dest_dir):
        dest_dir = os.path.join(PROJECT_ROOT, dest_dir)
    dest_dir = ensure_writable_output_dir(dest_dir)

    ret_days = cfg.get("retention_days", 30) if cfg.get("retention_enabled", True) else None
    ret_files = cfg.get("retention_max_files", 14) if cfg.get("retention_enabled", True) else None

    # Pre-Flight Check untuk MySQL
    should_backup_mysql = cfg.get("backup_mysql", True)
    mysql_preflight_failed = False
    mysql_preflight_error = ""

    if should_backup_mysql:
        is_mysql_ok, preflight_msg = check_mysql_connection_preflight()
        if not is_mysql_ok:
            mysql_preflight_failed = True
            mysql_preflight_error = f"MySQL service tidak aktif - kemungkinan Laragon belum dibuka manual (Detail: {preflight_msg})"
            logging.error(f"[PRE-FLIGHT ERROR] {mysql_preflight_error}")
            # Nonaktifkan eksekusi MySQL dump agar tidak error fatal / hanging
            should_backup_mysql = False

    try:
        res = run_full_backup(
            output_dir=dest_dir,
            backup_mysql=should_backup_mysql,
            backup_sqlite=cfg.get("backup_sqlite", True),
            verify_mysql=cfg.get("verify_mysql", False),
            retention_days=None if mysql_preflight_failed else ret_days,
            retention_max_files=None if mysql_preflight_failed else ret_files
        )

        # Jika MySQL gagal di pre-flight, masukkan status gagal ke payload hasil
        if mysql_preflight_failed:
            res["mysql"] = {
                "status": "FAILED",
                "error": mysql_preflight_error
            }
            # Sesuaikan status keseluruhan
            if (res.get("sqlite") or {}).get("status") == "SUCCESS":
                res["status"] = "PARTIAL"
            else:
                res["status"] = "FAILED"

        cfg["last_run"] = get_now_wib_naive().strftime("%Y-%m-%d %H:%M:%S")
        cfg["last_status"] = res.get("status", "UNKNOWN")
        if res.get("status") == "SUCCESS":
            cfg["last_error"] = None
        elif mysql_preflight_failed:
            cfg["last_error"] = mysql_preflight_error
        else:
            cfg["last_error"] = str(res)
        save_schedule_config(cfg)

        logging.info(f"Hasil Eksekusi: Status={res.get('status')}")
        if res.get("mysql"):
            logging.info(f"MySQL Backup: {res['mysql'].get('status')} -> {res['mysql'].get('backup_file', res['mysql'].get('error'))}")
        if res.get("sqlite"):
            logging.info(f"SQLite Backup: {res['sqlite'].get('status')} -> {res['sqlite'].get('backup_file')}")
        if res.get("retention"):
            logging.info(f"Retensi File: Terhapus={res['retention'].get('total_deleted')} file")

        # Notifikasi Telegram jika aktif (tunggu selesai agar thread daemon tidak terpotong sys.exit)
        if cfg.get("telegram_notification", True):
            try:
                from desktop.telegram_notifier import send_backup_notification
                send_backup_notification(res, wait=True)
            except Exception as tg_err:
                logging.warning(f"Notifikasi Telegram gagal dikirim: {tg_err}")

        if res.get("status") == "SUCCESS":
            logging.info("Runner backup terjadwal selesai dengan status SUCCESS.")
            return 0
        else:
            logging.warning(f"Runner backup terjadwal selesai dengan status {res.get('status')}.")
            return 1

    except Exception as err:
        logging.error(f"FATAL ERROR saat menjalankan backup terjadwal: {err}", exc_info=True)
        cfg["last_run"] = get_now_wib_naive().strftime("%Y-%m-%d %H:%M:%S")
        cfg["last_status"] = "FAILED"
        cfg["last_error"] = str(err)
        save_schedule_config(cfg)
        return 1

if __name__ == "__main__":
    exit_code = run_scheduled_backup()
    sys.exit(exit_code)
