"""
TOKOKU DESKTOP POS & INVENTORY APPLICATION (TKINTER NATIVE)
Entry point utama untuk menjalankan aplikasi Kasir Desktop Station.
"""

import sys
import os
import threading
import time

def check_dependencies():
    """Memeriksa apakah dependensi utama sudah terinstall"""
    missing = []
    try:
        import fastapi
    except ImportError:
        missing.append("fastapi")
    try:
        import uvicorn
    except ImportError:
        missing.append("uvicorn")
    try:
        import sqlalchemy
    except ImportError:
        missing.append("sqlalchemy")
    try:
        import pymysql
    except ImportError:
        missing.append("pymysql")
    try:
        import customtkinter
    except ImportError:
        missing.append("customtkinter")

    if missing:
        print("=" * 65)
        print(" [!] BEBERAPA DEPENDENSI BELUM TERINSTALL DI VIRTUAL ENVIRONMENT")
        print(f"     Modul yang belum ada: {', '.join(missing)}")
        print("=" * 65)
        print(" Silakan jalankan perintah berikut di terminal PowerShell/CMD:")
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
                f"Modul berikut belum terinstall:\n{', '.join(missing)}\n\n"
                "Silakan buka terminal dan jalankan:\npip install -r requirements.txt"
            )
            root.destroy()
        except Exception:
            pass
        sys.exit(1)

check_dependencies()

from desktop.config import client_config
from desktop.api_client import api_client
from desktop.main_window import MainWindow

def is_server_online(url):
    import urllib.request
    try:
        req = urllib.request.Request(f"{url}/api/health", method="GET")
        with urllib.request.urlopen(req, timeout=1.5) as resp:
            return resp.status == 200
    except Exception:
        return False

def start_background_server():
    """Menjalankan server FastAPI backend otomatis di background jika belum aktif"""
    try:
        import uvicorn
        from app.config import settings
        config = uvicorn.Config("main:app", host=settings.HOST, port=settings.PORT, log_level="warning")
        server = uvicorn.Server(config)
        server.run()
    except Exception as e:
        print(f"Background server notice: {e}")

def main():
    server_url = client_config.get("server_url", "http://localhost:8000")

    # Jika server lokal belum aktif, jalankan background server otomatis
    if "localhost" in server_url or "127.0.0.1" in server_url:
        if not is_server_online(server_url):
            print(f"[*] Menyalakan backend server TOKOKU di {server_url}...")
            t = threading.Thread(target=start_background_server, daemon=True)
            t.start()

            # Tunggu server siap hingga selesai proses inisialisasi & sinkronisasi data
            for attempt in range(50):
                time.sleep(0.3)
                if is_server_online(server_url):
                    print(f"[✓] Backend Server Siap ({attempt * 0.3:.1f}s).")
                    break
            else:
                print("[!] Peringatan: Server backend membutuhkan waktu lebih lama untuk inisialisasi.")


    # Jalankan GUI Desktop Tkinter
    print("[*] Membuka Antarmuka Kasir Desktop Tkinter TOKOKU...")
    app = MainWindow()
    app.mainloop()

if __name__ == "__main__":
    main()
