"""
SISTEM LOGGING TERPADU TOKOKU POS & RETAIL INVENTORY
Menyediakan dual rotating file handler (tokoku.log dan error.log),
pengambilan log secara thread-safe, penangkapan unhandled exception
(sys.excepthook, threading.excepthook, Tkinter report_callback_exception),
serta utilitas helper untuk GUI desktop.
"""

import os
import sys
import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path
import threading
import subprocess

# Direktori dasar proyek
if getattr(sys, "frozen", False):
    BASE_DIR = Path(sys.executable).resolve().parent
else:
    BASE_DIR = Path(__file__).resolve().parent.parent

def _private_fallback_log_dir() -> Path:
    import tempfile
    base = Path(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")) / ".tokoku" / "logs"
    try:
        base.mkdir(parents=True, exist_ok=True)
        return base
    except Exception:
        return Path(tempfile.mkdtemp(prefix="tokoku_logs_"))


_custom_log_dir = os.getenv("TOKOKU_LOG_DIR")
if _custom_log_dir:
    LOG_DIR = Path(_custom_log_dir).resolve()
else:
    LOG_DIR = BASE_DIR / "logs"
    try:
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        test_f = LOG_DIR / ".perm_test"
        with open(test_f, "w") as tf:
            tf.write("")
        test_f.unlink(missing_ok=True)
    except Exception:
        LOG_DIR = _private_fallback_log_dir()

MAIN_LOG_FILE = LOG_DIR / "tokoku.log"
ERROR_LOG_FILE = LOG_DIR / "error.log"

_IS_CONFIGURED = False
_LOCK = threading.Lock()


class SafeStreamHandler(logging.StreamHandler):
    """Stream handler yang tahan terhadap penutupan stream saat proses exit atau pytest teardown."""
    def emit(self, record):
        try:
            if self.stream is None or getattr(self.stream, "closed", False):
                return
            super().emit(record)
        except (ValueError, OSError):
            pass


def get_log_dir() -> Path:
    """Mengembalikan direktori penyimpanan file log dan memastikannya ada."""
    global LOG_DIR, MAIN_LOG_FILE, ERROR_LOG_FILE
    try:
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        test_f = LOG_DIR / ".perm_test"
        with open(test_f, "w") as tf:
            tf.write("")
        test_f.unlink(missing_ok=True)
    except Exception:
        LOG_DIR = _private_fallback_log_dir()
        MAIN_LOG_FILE = LOG_DIR / "tokoku.log"
        ERROR_LOG_FILE = LOG_DIR / "error.log"
    return LOG_DIR


def get_main_log_file() -> Path:
    """Mengembalikan path file log aktivitas utama (tokoku.log)."""
    get_log_dir()
    return MAIN_LOG_FILE


def get_error_log_file() -> Path:
    """Mengembalikan path file log khusus error (error.log)."""
    get_log_dir()
    return ERROR_LOG_FILE


def setup_logging(app_name: str = "tokoku", level: int = logging.INFO) -> logging.Logger:
    """
    Menginisialisasi konfigurasi logging terpusat:
    - logs/tokoku.log: Mencatat seluruh level INFO ke atas (Rotasi 10MB, 5 backup)
    - logs/error.log: Mencatat khusus ERROR & CRITICAL dengan stack trace (Rotasi 5MB, 5 backup)
    - Console output (StreamHandler)
    """
    global _IS_CONFIGURED

    with _LOCK:
        log_dir = get_log_dir()
        root_logger = logging.getLogger()

        if not _IS_CONFIGURED:
            # Set level terendah pada root logger agar handler dapat memfilter
            root_logger.setLevel(logging.DEBUG)

            formatter = logging.Formatter(
                fmt="[%(asctime)s] [%(levelname)-8s] [%(name)s:%(lineno)d] %(message)s",
                datefmt="%Y-%m-%d %H:%M:%S"
            )

            # 1. Main Application Log File (INFO, WARNING, ERROR, CRITICAL)
            try:
                main_handler = RotatingFileHandler(
                    filename=str(get_main_log_file()),
                    maxBytes=10 * 1024 * 1024,  # 10 MB
                    backupCount=5,
                    encoding="utf-8",
                    delay=True
                )
                main_handler.setLevel(level)
                main_handler.setFormatter(formatter)
                root_logger.addHandler(main_handler)
            except Exception as e:
                print(f"[!] Gagal memasang main log handler: {e}", file=sys.stderr)

            # 2. Dedicated Error Log File (ERROR, CRITICAL only)
            try:
                error_handler = RotatingFileHandler(
                    filename=str(get_error_log_file()),
                    maxBytes=5 * 1024 * 1024,  # 5 MB
                    backupCount=5,
                    encoding="utf-8",
                    delay=False
                )
                error_handler.setLevel(logging.ERROR)
                error_handler.setFormatter(formatter)
                root_logger.addHandler(error_handler)
            except Exception as e:
                print(f"[!] Gagal memasang error log handler: {e}", file=sys.stderr)

            # 3. Console Stream Handler (hanya jika sys.stdout aktif dan valid)
            if sys.stdout is not None:
                try:
                    console_handler = SafeStreamHandler(sys.stdout)
                    console_handler.setLevel(level)
                    console_handler.setFormatter(formatter)
                    root_logger.addHandler(console_handler)
                except Exception:
                    pass

            # Jangan catat URL bot Telegram beserta token pada log INFO httpx/httpcore
            logging.getLogger("httpx").setLevel(logging.WARNING)
            logging.getLogger("httpcore").setLevel(logging.WARNING)

            _IS_CONFIGURED = True

    return logging.getLogger(app_name)


def get_logger(name: str = "tokoku") -> logging.Logger:
    """Mengambil logger instance yang terikat ke konfigurasi TOKOKU."""
    if not _IS_CONFIGURED:
        setup_logging()
    return logging.getLogger(name)


def install_global_excepthook(logger: logging.Logger = None):
    """
    Memasang penangkap unhandled exception global untuk sys.excepthook
    dan threading.excepthook.
    """
    if logger is None:
        logger = get_logger("tokoku.crash")

    def _sys_excepthook(exc_type, exc_value, exc_traceback):
        if issubclass(exc_type, KeyboardInterrupt):
            sys.__excepthook__(exc_type, exc_value, exc_traceback)
            return
        logger.critical(
            f"Unhandled System Exception: {exc_value}",
            exc_info=(exc_type, exc_value, exc_traceback)
        )
        sys.__excepthook__(exc_type, exc_value, exc_traceback)

    sys.excepthook = _sys_excepthook

    if hasattr(threading, "excepthook"):
        def _threading_excepthook(args):
            if issubclass(args.exc_type, KeyboardInterrupt):
                return
            logger.critical(
                f"Unhandled Thread Exception in '{args.thread.name}': {args.exc_value}",
                exc_info=(args.exc_type, args.exc_value, args.exc_traceback)
            )

        threading.excepthook = _threading_excepthook


def install_tkinter_excepthook(root, logger=None):
    """Shim kompatibilitas mundur: delegasikan ke desktop.logger.install_tkinter_excepthook."""
    try:
        from desktop.logger import install_tkinter_excepthook as _real_hook
        return _real_hook(root, logger)
    except ImportError:
        pass


def open_log_folder() -> bool:
    """Membuka folder logs di file explorer bawaan OS (Windows Explorer / macOS / Linux)."""
    log_dir = get_log_dir()
    try:
        if sys.platform == "win32":
            os.startfile(str(log_dir))
            return True
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(log_dir)])
            return True
        else:
            subprocess.Popen(["xdg-open", str(log_dir)])
            return True
    except Exception as e:
        get_logger("tokoku").error(f"Gagal membuka folder log: {e}")
        return False


def read_recent_logs(log_type: str = "main", max_lines: int = 250) -> str:
    """
    Membaca baris-baris terakhir dari file log (main atau error)
    untuk ditampilkan di viewer GUI.
    """
    target_file = get_error_log_file() if log_type == "error" else get_main_log_file()
    if not target_file.exists():
        return f"[Informasi] Belum ada rekaman pada file {target_file.name}."

    try:
        with open(target_file, "r", encoding="utf-8", errors="replace") as f:
            lines = f.readlines()
            if not lines:
                return f"[Informasi] File {target_file.name} masih kosong."
            recent = lines[-max_lines:]
            return "".join(recent)
    except Exception as e:
        return f"[Error] Gagal membaca file log: {e}"
