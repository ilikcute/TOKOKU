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
        srv_logger = setup_logging("tokoku.server")
        err_file = os.environ.get("TOKOKU_STARTUP_ERR_FILE")
        try:
            from app.config import settings
            import uvicorn
            from main import app as fastapi_app
            uvicorn.Server(
                uvicorn.Config(
                    fastapi_app,
                    host=settings.HOST,
                    port=int(os.environ.get("PORT", settings.PORT)),
                    log_level="warning",
                    log_config=None,
                )
            ).run()
            sys.exit(0)
        except Exception as exc:
            srv_logger.error("Server subprocess gagal startup: %s", exc)
            if err_file:
                try:
                    with open(err_file, "w", encoding="utf-8") as ef:
                        ef.write(str(exc))
                except Exception:
                    pass
            sys.exit(1)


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
    probe_local_port_status,
    record_port_conflict,
    clear_last_port_conflict,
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

    startup_port_conflict = None
    clear_last_port_conflict()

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
            logger.info(f"Port {target_port} terdeteksi listening. Memeriksa apakah server TOKOKU sedang startup...")
            deadline = time.monotonic() + 6.0
            status = "unreachable"
            while time.monotonic() < deadline:
                status = probe_local_port_status(server_url, timeout=1.0)
                if status == "tokoku_ok":
                    logger.info("Backend Server TOKOKU siap.")
                    break
                if status == "foreign_http":
                    # Port langsung membalas HTTP 404/non-TOKOKU -> terbukti aplikasi lain, hentikan tunggu seketika
                    break
                time.sleep(0.25)

            if status != "tokoku_ok":
                startup_port_conflict = record_port_conflict(target_port, server_url)
                owner = startup_port_conflict.get("owner") or {}
                owner_desc = owner.get("name") or (f"PID {owner.get('pid')}" if owner.get("pid") else "proses lain")
                logger.warning(
                    f"Port {target_port} dipakai aplikasi lain ({owner_desc}, PID={owner.get('pid')}, "
                    f"path={owner.get('path') or '-'}). Backend TOKOKU tidak dapat dijalankan."
                )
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
    if startup_port_conflict:
        from tkinter import messagebox as _mb
        _conflict_msg = startup_port_conflict["message"]
        app.after(
            350,
            lambda m=_conflict_msg: _mb.showerror("Port Server Bentrok", m, parent=app)
            if app.winfo_exists() else None,
        )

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

