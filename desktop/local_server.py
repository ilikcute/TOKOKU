import os
import sys
import time
import socket
import threading
import urllib.request
import logging

logger = logging.getLogger("tokoku.desktop.local_server")

_BG_SERVER = None
_BG_THREAD = None


def is_port_in_use(port, host="127.0.0.1"):
    """Memeriksa apakah port TCP tertentu sudah digunakan/listening oleh proses lain di sistem."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.settimeout(0.5)
            return s.connect_ex((host, int(port))) == 0
    except Exception:
        return False


def is_server_online(url):
    """Memeriksa apakah server backend merespons endpoint /api/health."""
    try:
        req = urllib.request.Request(f"{url.rstrip('/')}/api/health", method="GET")
        with urllib.request.urlopen(req, timeout=1.5) as resp:
            return resp.status == 200
    except Exception:
        return False


def start_background_server():
    """Menjalankan server FastAPI backend otomatis di background jika belum aktif."""
    global _BG_SERVER
    try:
        from app.config import settings
        # Guard ganda sebelum mengikat socket
        if is_port_in_use(settings.PORT):
            logger.info(f"Port {settings.PORT} sudah aktif di sistem. Melewati eksekusi background server.")
            return

        logger.info("Memulai Background Server FastAPI (Uvicorn)...")
        import uvicorn
        try:
            from main import app as fastapi_app
            config = uvicorn.Config(
                fastapi_app,
                host=settings.HOST,
                port=settings.PORT,
                log_level="warning",
                log_config=None
            )
        except Exception:
            config = uvicorn.Config(
                "main:app",
                host=settings.HOST,
                port=settings.PORT,
                log_level="warning",
                log_config=None
            )
        _BG_SERVER = uvicorn.Server(config)
        _BG_SERVER.run()
    except (SystemExit, KeyboardInterrupt):
        logger.info("Background server thread selesai/dimatikan.")
    except OSError as e:
        if getattr(e, "errno", None) == 10048 or "10048" in str(e):
            logger.warning(f"Port server sudah digunakan oleh proses lain di komputer ini ({e}).")
        else:
            logger.error(f"Background server socket error: {e}", exc_info=True)
    except Exception as e:
        logger.error(f"Background server error: {e}", exc_info=True)


def stop_background_server():
    """Menghentikan background server Uvicorn secara bersih saat aplikasi desktop ditutup."""
    global _BG_SERVER
    if _BG_SERVER is not None:
        try:
            _BG_SERVER.should_exit = True
            logger.info("Sinyal penghentian uvicorn server berhasil dikirim.")
        except Exception as e:
            logger.warning(f"Gagal menghentikan background server: {e}")


def ensure_local_offline_server(port=8000) -> bool:
    """
    Memastikan server lokal FastAPI berjalan dalam mode SQLite offline (tokoku.db).
    Mengembalikan True jika server lokal siap menerima request.
    """
    global _BG_THREAD
    local_url = f"http://127.0.0.1:{port}"
    if is_server_online(local_url):
        return True

    from desktop.config import SQLITE_DB_PATH
    # Set environment agar backend FastAPI otomatis mengarah ke SQLite lokal
    os.environ["ALLOW_SQLITE_FALLBACK"] = "true"
    os.environ["DATABASE_URL"] = f"sqlite:///{SQLITE_DB_PATH}"

    if _BG_THREAD is None or not _BG_THREAD.is_alive():
        _BG_THREAD = threading.Thread(
            target=start_background_server,
            daemon=True,
            name="OfflineLocalUvicornServer"
        )
        _BG_THREAD.start()

    # Tunggu respons server siap (maksimal 5 detik)
    for _ in range(25):
        time.sleep(0.2)
        if is_server_online(local_url):
            logger.info(f"Local offline server siap di {local_url}")
            return True

    return is_server_online(local_url)

