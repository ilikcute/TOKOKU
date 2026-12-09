import os
import sys
import json
import time
import socket
import subprocess
import threading
import urllib.request
import logging
from urllib.parse import urlparse

logger = logging.getLogger("tokoku.desktop.local_server")

_BG_SERVER = None
_BG_THREAD = None
_OFFLINE_PROC = None
_OFFLINE_SERVER_URL = None
_BG_SERVER_ATTEMPTED = False
_LAST_SERVER_ERROR = None


def get_offline_server_url() -> str:
    """URL server lokal SQLite offline yang aktif."""
    return _OFFLINE_SERVER_URL or "http://127.0.0.1:8000"


def get_last_server_error():
    """Mengembalikan pesan error terakhir saat startup background server (jika ada)."""
    return _LAST_SERVER_ERROR


def has_background_server_attempted() -> bool:
    """Menunjukkan apakah start_background_server pernah dijalankan di sesi ini."""
    return _BG_SERVER_ATTEMPTED


def _sync_runtime_db_settings(database_url=None, allow_fallback=None):
    """Sinkronkan env & app.config.settings in-memory sebelum app.database sempat terimpor."""
    if database_url is not None:
        os.environ["DATABASE_URL"] = database_url
    if allow_fallback is not None:
        os.environ["ALLOW_SQLITE_FALLBACK"] = "true" if allow_fallback else "false"
    if "app.config" in sys.modules and "app.database" not in sys.modules:
        cfg_mod = sys.modules["app.config"]
        if hasattr(cfg_mod, "settings") and os.getenv("DATABASE_URL"):
            cfg_mod.settings.DATABASE_URL = os.environ["DATABASE_URL"]


def is_port_in_use(port, host="127.0.0.1"):
    """Memeriksa apakah port TCP tertentu sudah digunakan/listening oleh proses lain di sistem."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.settimeout(0.5)
            return s.connect_ex((host, int(port))) == 0
    except Exception:
        return False


def get_server_health(url):
    """Mengambil payload JSON /api/health server backend (atau None jika tidak merespons)."""
    try:
        req = urllib.request.Request(f"{url.rstrip('/')}/api/health", method="GET")
        with urllib.request.urlopen(req, timeout=1.5) as resp:
            if resp.status != 200:
                return None
            return json.loads(resp.read().decode("utf-8", errors="ignore") or "{}")
    except Exception:
        return None


def is_server_online(url):
    """Memeriksa apakah server backend merespons endpoint /api/health."""
    return get_server_health(url) is not None


def _is_sqlite_health(health: dict | None) -> bool:
    return bool(health and "sqlite" in str(health.get("database_engine", "")).lower())


def start_background_server(port=None):
    """Menjalankan server FastAPI backend otomatis di background jika belum aktif."""
    global _BG_SERVER, _BG_SERVER_ATTEMPTED, _LAST_SERVER_ERROR
    _BG_SERVER_ATTEMPTED = True
    _LAST_SERVER_ERROR = None
    try:
        from app.config import settings
        bind_port = int(port) if port is not None else int(settings.PORT)
        # Guard ganda sebelum mengikat socket
        if is_port_in_use(bind_port):
            logger.info(f"Port {bind_port} sudah aktif di sistem. Melewati eksekusi background server.")
            return

        logger.info(f"Memulai Background Server FastAPI (Uvicorn) pada port {bind_port}...")
        import uvicorn
        try:
            from main import app as fastapi_app
            config = uvicorn.Config(
                fastapi_app,
                host=settings.HOST,
                port=bind_port,
                log_level="warning",
                log_config=None
            )
        except ImportError:
            config = uvicorn.Config(
                "main:app",
                host=settings.HOST,
                port=bind_port,
                log_level="warning",
                log_config=None
            )
        _BG_SERVER = uvicorn.Server(config)
        _BG_SERVER.run()
    except (SystemExit, KeyboardInterrupt):
        logger.info("Background server thread selesai/dimatikan.")
    except OSError as e:
        _LAST_SERVER_ERROR = str(e)
        if getattr(e, "errno", None) == 10048 or "10048" in str(e):
            logger.warning(f"Port server sudah digunakan oleh proses lain di komputer ini ({e}).")
        else:
            logger.error(f"Background server socket error: {e}", exc_info=True)
    except Exception as e:
        _LAST_SERVER_ERROR = str(e)
        if "FATAL DATABASE CONNECTION" in _LAST_SERVER_ERROR:
            # Hindari duplikasi stacktrace ratusan baris di error.log untuk kegagalan koneksi MySQL fail-fast
            logger.error(f"Background server error: {e}")
        else:
            logger.error(f"Background server error: {e}", exc_info=True)


def stop_background_server():
    """Menghentikan background server Uvicorn & subprocess offline secara bersih saat aplikasi ditutup."""
    global _BG_SERVER, _BG_THREAD, _OFFLINE_PROC
    if _BG_SERVER is not None:
        try:
            _BG_SERVER.should_exit = True
            logger.info("Sinyal penghentian uvicorn server berhasil dikirim.")
        except Exception as e:
            logger.warning(f"Gagal menghentikan background server: {e}")
    if _BG_THREAD is not None and _BG_THREAD.is_alive():
        try:
            _BG_THREAD.join(timeout=3.0)
        except Exception:
            pass
    if _OFFLINE_PROC is not None:
        try:
            if _OFFLINE_PROC.poll() is None:
                _OFFLINE_PROC.terminate()
                _OFFLINE_PROC.wait(timeout=3.0)
        except Exception:
            try:
                _OFFLINE_PROC.kill()
            except Exception:
                pass
        _OFFLINE_PROC = None


def _start_and_wait_server(target_url: str, port: int, thread_name: str, wait_seconds: float = 8.0) -> bool:
    """Menjalankan background server bila belum hidup dan menunggu hingga siap atau thread berhenti."""
    global _BG_THREAD
    if is_server_online(target_url):
        return True

    steps = max(1, int(wait_seconds / 0.2))
    if not is_port_in_use(port) and (_BG_THREAD is None or not _BG_THREAD.is_alive()):
        _BG_THREAD = threading.Thread(
            target=start_background_server,
            kwargs={"port": int(port)},
            daemon=True,
            name=thread_name,
        )
        _BG_THREAD.start()

    for _ in range(steps):
        time.sleep(0.2)
        if is_server_online(target_url):
            return True
        if _BG_THREAD is not None and not _BG_THREAD.is_alive() and not is_port_in_use(port):
            break

    return is_server_online(target_url)


def _refresh_env_db_settings():
    """Sinkronkan ulang DATABASE_URL & ALLOW_SQLITE_FALLBACK dari .env jika DB belum terinisialisasi."""
    if "app.database" in sys.modules:
        return
    env_path = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".env"))
    if not os.path.exists(env_path):
        return
    try:
        from dotenv import dotenv_values
        vals = dotenv_values(env_path)
        db_u = vals.get("DATABASE_URL")
        fb = vals.get("ALLOW_SQLITE_FALLBACK")
        _sync_runtime_db_settings(
            database_url=db_u if db_u else None,
            allow_fallback=(str(fb).strip().lower() in ("true", "1", "yes")) if fb is not None else None,
        )
    except Exception:
        pass


def ensure_local_online_server(server_url: str = "http://127.0.0.1:8000", wait_seconds: float = 10.0) -> bool:
    """Memulai ulang background server lokal mode online jika sebelumnya gagal startup (mis. MySQL baru dinyalakan)."""
    try:
        port = urlparse(server_url).port or 8000
    except Exception:
        port = 8000
    _refresh_env_db_settings()
    ok = _start_and_wait_server(server_url.rstrip("/"), port, "OnlineLocalUvicornServer", wait_seconds=wait_seconds)
    if ok:
        logger.info(f"Local online server siap di {server_url}")
    return ok


def ensure_local_offline_server(port=8000) -> bool:
    """
    Memastikan server lokal FastAPI benar-benar berjalan dalam mode SQLite offline (tokoku.db).
    Jika port utama masih menjalankan engine MySQL (atau app.database sudah terimpor di proses ini),
    luncurkan subprocess SQLite terisolasi di port cadangan (port+1).
    """
    global _OFFLINE_PROC, _OFFLINE_SERVER_URL
    local_url = f"http://127.0.0.1:{port}"
    health = get_server_health(local_url)
    if _is_sqlite_health(health):
        _OFFLINE_SERVER_URL = local_url
        return True

    from desktop.config import SQLITE_DB_PATH
    sqlite_url = f"sqlite:///{SQLITE_DB_PATH}"

    # Jika port utama kosong dan app.database belum terimpor di proses ini, pakai thread internal
    if health is None and not is_port_in_use(port) and "app.database" not in sys.modules:
        _sync_runtime_db_settings(database_url=sqlite_url, allow_fallback=True)
        ok = _start_and_wait_server(local_url, int(port), "OfflineLocalUvicornServer", wait_seconds=5.0)
        if ok and _is_sqlite_health(get_server_health(local_url)):
            _OFFLINE_SERVER_URL = local_url
            logger.info(f"Local offline server siap di {local_url}")
            return True

    # Port utama sedang dipakai server MySQL atau app.database sudah terikat -> pakai subprocess terisolasi
    offline_port = int(port) + 1
    offline_url = f"http://127.0.0.1:{offline_port}"
    if _is_sqlite_health(get_server_health(offline_url)):
        _OFFLINE_SERVER_URL = offline_url
        return True

    env = os.environ.copy()
    env["DATABASE_URL"] = sqlite_url
    env["ALLOW_SQLITE_FALLBACK"] = "true"
    env["HOST"] = "127.0.0.1"
    env["PORT"] = str(offline_port)

    if getattr(sys, "frozen", False):
        cmd = [sys.executable, "--server-only"]
    else:
        entry = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "desktop_app.py"))
        cmd = [sys.executable, entry, "--server-only"]

    try:
        _OFFLINE_PROC = subprocess.Popen(
            cmd,
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except Exception as exc:
        logger.error(f"Gagal memulai subprocess offline SQLite: {exc}")
        return False

    for _ in range(40):
        time.sleep(0.2)
        if _is_sqlite_health(get_server_health(offline_url)):
            _OFFLINE_SERVER_URL = offline_url
            logger.info(f"Local offline SQLite server (terisolasi) siap di {offline_url}")
            return True
        if _OFFLINE_PROC.poll() is not None:
            break
    return False

