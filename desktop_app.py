"""
TOKOKU DESKTOP POS & INVENTORY APPLICATION (TKINTER NATIVE)
Entry point utama untuk menjalankan aplikasi Kasir Desktop Station.
"""

import sys
import os
import io
import threading
import time

# 1. Single Instance Check (Wajib paling awal sebelum memuat modul berat)
from desktop.single_instance import ensure_single_instance
ensure_single_instance(app_name="TOKOKU_POS", window_title_keyword="TOKOKU")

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

# Inisialisasi logging terpusat dan penanganan exception sebelum modul lain dimuat
from app.logger import (
    setup_logging,
    get_logger,
    install_global_excepthook,
    install_tkinter_excepthook
)

logger = setup_logging("tokoku.desktop")
install_global_excepthook(logger)

def check_dependencies():
    """Memeriksa apakah seluruh dependensi utama sudah terinstall (khusus mode development non-frozen)"""
    checks = [
        ("fastapi", "fastapi"),
        ("uvicorn", "uvicorn"),
        ("sqlalchemy", "sqlalchemy"),
        ("pymysql", "pymysql"),
        ("pydantic", "pydantic"),
        ("jwt", "pyjwt"),
        ("bcrypt", "bcrypt"),
        ("requests", "requests"),
        ("customtkinter", "customtkinter"),
        ("PIL", "pillow"),
        ("openpyxl", "openpyxl"),
        ("qrcode", "qrcode"),
    ]
    missing = []
    for mod_name, pkg_name in checks:
        try:
            __import__(mod_name)
        except ImportError:
            missing.append(pkg_name)

    if missing:
        msg = f"Beberapa dependensi belum terinstall: {', '.join(missing)}"
        logger.error(msg)
        print("=" * 65)
        print(" [!] BEBERAPA DEPENDENSI BELUM TERINSTALL DI VIRTUAL ENVIRONMENT")
        print(f"     Paket yang belum ada: {', '.join(missing)}")
        print("=" * 65)
        print(" Silakan jalankan perintah berikut di terminal virtual environment Anda:")
        print(f"     pip install {' '.join(missing)}")
        print(" atau install seluruh dependensi:")
        print("     pip install -r requirements.txt")
        print("=" * 65)
        
        # Show a friendly Tkinter alert if Tkinter is available
        try:
            import tkinter as tk
            from tkinter import messagebox
            root = tk.Tk()
            root.withdraw()
            messagebox.showerror(
                "Dependensi Belum Terinstall",
                f"Modul berikut belum terinstall di Python environment Anda:\n• " + "\n• ".join(missing) +
                f"\n\nSilakan jalankan di terminal:\npip install {' '.join(missing)}"
            )
            root.destroy()
        except Exception:
            pass
        sys.exit(1)

# Hanya periksa dependensi pada mode development (lewati pada binary EXE PyInstaller ter-bundle)
if not getattr(sys, "frozen", False):
    check_dependencies()

from desktop.config import client_config
from desktop.api_client import api_client
from desktop.main_window import MainWindow

def is_port_in_use(port, host="127.0.0.1"):
    """Memeriksa apakah port TCP tertentu sudah digunakan/listening oleh proses lain di sistem."""
    import socket
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.settimeout(0.5)
            return s.connect_ex((host, int(port))) == 0
    except Exception:
        return False

def is_server_online(url):
    import urllib.request
    try:
        req = urllib.request.Request(f"{url}/api/health", method="GET")
        with urllib.request.urlopen(req, timeout=1.5) as resp:
            return resp.status == 200
    except Exception:
        return False

def start_background_server():
    """Menjalankan server FastAPI backend otomatis di background jika belum aktif (khusus Server Utama)"""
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
        server = uvicorn.Server(config)
        server.run()
    except (SystemExit, KeyboardInterrupt):
        logger.info("Background server thread selesai/dimatikan.")
    except OSError as e:
        if getattr(e, "errno", None) == 10048 or "10048" in str(e):
            logger.warning(f"Port server sudah digunakan oleh proses lain di komputer ini ({e}).")
        else:
            logger.error(f"Background server socket error: {e}", exc_info=True)
    except Exception as e:
        logger.error(f"Background server error: {e}", exc_info=True)

def main():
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
            logger.info(f"Port {target_port} terdeteksi sudah digunakan/listening. Melewati inisialisasi background server ganda.")
        else:
            logger.info(f"Menyalakan backend server TOKOKU di {server_url} (Port {target_port})...")
            print(f"[*] Menyalakan backend server TOKOKU di {server_url}...")
            t = threading.Thread(target=start_background_server, daemon=True, name="BackgroundUvicornServer")
            t.start()

            # Tunggu server siap secara adaptif (maksimal 6 detik jika sedang inisialisasi database)
            for attempt in range(30):
                time.sleep(0.2)
                if is_server_online(server_url) or is_port_in_use(target_port):
                    logger.info(f"Backend Server Siap ({attempt * 0.2:.1f}s).")
                    print(f"[✓] Backend Server Siap ({attempt * 0.2:.1f}s).")
                    break
            else:
                logger.info("Server backend sedang proses inisialisasi di latar belakang.")

    # Jalankan GUI Desktop Tkinter
    # High-DPI Adaptation: Aktifkan Per-Monitor High-DPI Awareness di Windows
    # agar aplikasi mengisi 100% layar monitor pada semua resolusi (1080p, 2K, 4K)
    # dan skala DPI Windows (100%, 125%, 150%, 200%).
    def _setup_windows_dpi():
        if sys.platform == "win32":
            try:
                import ctypes
                try:
                    ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))  # Per-Monitor V2
                    return
                except Exception:
                    pass
                try:
                    ctypes.windll.shcore.SetProcessDpiAwareness(2)  # Per-Monitor V1
                    return
                except Exception:
                    pass
                try:
                    ctypes.windll.user32.SetProcessDPIAware()  # System DPI
                    return
                except Exception:
                    pass
            except Exception:
                pass

    _setup_windows_dpi()

    import customtkinter as ctk
    from desktop.styles import DPI_SCALE
    # Widget scaling disinkronkan dengan DPI_SCALE sistem (Windows Per-Monitor DPI aware).
    # CustomTkinter font & widget scaling aman dari bug float ("bad screen distance") karena
    # styles.py telah mem-patch _apply_widget_scaling dengan pembulatan integer int(round()).
    ctk.set_widget_scaling(DPI_SCALE)
    ctk.set_window_scaling(1.0)

    logger.info("Menginisialisasi Antarmuka Kasir Desktop Tkinter MainWindow...")
    print("[*] Membuka Antarmuka Kasir Desktop Tkinter TOKOKU...")
    app = MainWindow()
    install_tkinter_excepthook(app, logger)

    try:
        app.mainloop()
    finally:
        logger.info("Aplikasi Desktop TOKOKU ditutup secara normal.")

if __name__ == "__main__":
    main()

