"""
TOKOKU DESKTOP POS & INVENTORY APPLICATION (TKINTER NATIVE)
Entry point utama untuk menjalankan aplikasi Kasir Desktop Station.
"""

import sys
import os
import io
import time

# ⚡ WIN-FROZEN: Pada PyInstaller windowed mode (console=False), sys.stdout dan sys.stderr adalah None.
# Uvicorn, Click, dan logging memanggil sys.stdout.isatty() yang menyebabkan:
# AttributeError: 'NoneType' object has no attribute 'isatty' -> ValueError: Unable to configure formatter 'default'
class _NullWriter(io.StringIO):
    def write(self, s):
        pass
    def flush(self):
        pass
    def isatty(self):
        return False

if sys.stdout is None:
    sys.stdout = _NullWriter()
if sys.stderr is None:
    sys.stderr = _NullWriter()


def _dispatch_cli_flags():
    """Jalankan sub-mode CLI headless (Task Scheduler / START_SERVER.bat) sebelum kunci GUI."""
    argv = sys.argv[1:]
    if "--backup-run" in argv:
        from app.logger import setup_logging
        setup_logging("tokoku.backup")
        from tools.scheduled_backup_runner import run_scheduled_backup
        sys.exit(int(run_scheduled_backup()))
    if "--integrity-run" in argv:
        from app.logger import setup_logging
        setup_logging("tokoku.integrity")
        from tools.integrity_checker import run_integrity_check
        sys.exit(int(run_integrity_check(notify=("--notify" in argv), print_table=("--table" in argv))))
    if "--server-only" in argv:
        from app.logger import setup_logging
        setup_logging("tokoku.server")
        from app.config import settings
        import uvicorn
        from main import app as fastapi_app
        uvicorn.Server(
            uvicorn.Config(
                fastapi_app,
                host=settings.HOST,
                port=int(os.environ.get("PORT", settings.PORT)),
                log_level="info",
                log_config=None,
            )
        ).run()
        sys.exit(0)


if __name__ == "__main__":
    _dispatch_cli_flags()

# Inisialisasi logging terpusat dan penanganan exception sebelum modul lain dimuat
from app.logger import setup_logging, install_global_excepthook, install_tkinter_excepthook

logger = setup_logging("tokoku.desktop")
install_global_excepthook(logger)

try:
    from desktop.config import client_config
    from desktop.api_client import api_client
    from desktop.main_window import MainWindow
except ModuleNotFoundError as err:
    missing_mod = err.name or str(err)
    logger.error("Dependensi belum terinstall: %s", missing_mod)
    print("=" * 65)
    print(" [!] DEPENDENSI BELUM TERINSTALL DI VIRTUAL ENVIRONMENT")
    print(f"     Modul yang belum ada: {missing_mod}")
    print("=" * 65)
    print(" Silakan install seluruh dependensi dengan:")
    print("     pip install -r requirements.txt")
    print("=" * 65)
    try:
        import tkinter as tk
        from tkinter import messagebox
        root = tk.Tk()
        root.withdraw()
        messagebox.showerror(
            "Dependensi Belum Terinstall",
            f"Modul '{missing_mod}' belum terinstall di Python environment Anda.\n\n"
            "Silakan jalankan di terminal:\npip install -r requirements.txt"
        )
        root.destroy()
    except Exception:
        pass
    sys.exit(1)

from desktop.local_server import (
    is_port_in_use,
    is_server_online,
    stop_background_server,
    ensure_local_online_server,
    get_last_server_error,
)

def main():
    from desktop.single_instance import ensure_single_instance
    ensure_single_instance(app_name="TOKOKU_POS", window_title_keyword="TOKOKU")

    logger.info("=" * 60)
    logger.info("MEMULAI SESI APLIKASI DESKTOP TOKOKU POS & INVENTORY")
    logger.info(f"Platform: {sys.platform} | Python: {sys.version.split()[0]}")
    logger.info("=" * 60)

    server_url = client_config.get("server_url", "http://localhost:8000")
    is_client_workstation = bool(client_config.get("is_client_workstation", False) or client_config.get("client_mode", False))
    logger.info(f"Target Server URL: {server_url} | Mode Client Workstation: {is_client_workstation}")

    # Hanya komputer Server yang menjalankan background server lokal jika offline
    # Komputer Client Workstation tidak menjalankan server lokal dan langsung menghubungkan ke server IP jaringan
    if not is_client_workstation and ("localhost" in server_url or "127.0.0.1" in server_url):
        try:
            from urllib.parse import urlparse
            target_port = urlparse(server_url).port or 8000
        except Exception:
            target_port = 8000

        if is_server_online(server_url):
            logger.info("Backend server terdeteksi sudah aktif dan responsif.")
        elif is_port_in_use(target_port):
            logger.info(f"Port {target_port} terdeteksi listening. Menunggu server menyelesaikan startup...")
            for attempt in range(30):
                if is_server_online(server_url):
                    logger.info(f"Backend Server Siap ({attempt * 0.2:.1f}s).")
                    break
                time.sleep(0.2)
            else:
                logger.warning("Server terdeteksi di port tetapi belum merespons /api/health dalam 6 detik.")
        else:
            logger.info(f"Menyalakan backend server TOKOKU di {server_url} (Port {target_port})...")
            print(f"[*] Menyalakan backend server TOKOKU di {server_url}...")
            if ensure_local_online_server(server_url=server_url, wait_seconds=12.0):
                logger.info("Backend Server Siap.")
                print("[✓] Backend Server Siap.")
            else:
                err_hint = get_last_server_error()
                if err_hint:
                    logger.warning(f"Backend server berhenti saat startup: {err_hint}")
                else:
                    logger.info("Server backend sedang proses inisialisasi di latar belakang.")

    # High-DPI & widget scaling sudah diterapkan saat import desktop.main_window -> desktop.styles
    logger.info("Menginisialisasi Antarmuka Kasir Desktop Tkinter MainWindow...")
    print("[*] Membuka Antarmuka Kasir Desktop Tkinter TOKOKU...")
    app = MainWindow()
    install_tkinter_excepthook(app, logger)

    try:
        app.mainloop()
    finally:
        logger.info("Aplikasi Desktop TOKOKU ditutup secara normal.")
        stop_background_server()
        try:
            from desktop.single_instance import release_single_instance
            release_single_instance("TOKOKU_POS")
        except Exception:
            pass
        try:
            import logging
            logging.shutdown()
        except Exception:
            pass
        os._exit(0)

if __name__ == "__main__":
    main()

