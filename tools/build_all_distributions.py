"""
TOKOKU POS - MASTER DISTRIBUTION BUILDER (CLIENT & SERVER)
Membangun 2 paket distribusi mandiri:
1. dist/TOKOKU_POS_Server_Setup.zip (Paket untuk Komputer Server & Kasir Utama)
2. dist/TOKOKU_POS_Client_Setup.zip (Paket untuk Komputer Kasir Client / Cabang)
"""

import os
import sys
import shutil
import subprocess
import time

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

DIST_DIR = os.path.join(PROJECT_ROOT, "dist")
CLIENT_PKG_DIR = os.path.join(DIST_DIR, "TOKOKU_POS_Client_Distribution")
SERVER_PKG_DIR = os.path.join(DIST_DIR, "TOKOKU_POS_Server_Distribution")

README_SERVER = """========================================================================
     PANDUAN DISTRIBUSI & INSTALASI TOKOKU POS (SERVER & KASIR UTAMA)
========================================================================

Paket ini dirancang untuk dipasang pada KOMPUTER SERVER TOKO yang bertindak
sebagai Pusat Database, Server API, dan Kasir Utama (POS-01).

------------------------------------------------------------------------
SYARAT WAJIB SEBELUM INSTALASI:
------------------------------------------------------------------------
Komputer Server HARUS sudah terinstall database MySQL (misal via Laragon,
XAMPP, atau MySQL Server standalone).
- Pastikan service MySQL sudah dalam kondisi AKTIF (Running/Hijau).
- Port default MySQL adalah 3306.

------------------------------------------------------------------------
LANGKAH INSTALASI OTOMATIS:
------------------------------------------------------------------------
1. Salin seluruh isi folder atau ekstrak ZIP ini di komputer Server.
2. Klik ganda pada berkas:
      Setup_Server.exe
3. Pada wizard yang muncul:
   - Tentukan folder tujuan instalasi (Default: C:\\TOKOKU_SERVER).
   - Masukkan info koneksi MySQL (Host: localhost, Port: 3306,
     User: root, Password jika ada, Database: pos_inventory_db).
   - Klik tombol [Tes Koneksi MySQL] untuk memastikan database siap.
   - Masukkan Nama Toko Anda (contoh: SURYA MAJU (TOSERBA)).
   - Pastikan opsi "Buka Port 8000 di Firewall" dan "Buat Shortcut" tercentang.
   - Klik [Install Server Sekarang].
4. Selesai!
   - Shortcut "TOKOKU POS - Kasir Utama" akan muncul di Desktop.
   - Catat Alamat URL Server (contoh: http://192.168.x.x:8000) yang
     ditampilkan untuk dimasukkan ke komputer kasir Client lainnya.

------------------------------------------------------------------------
CARA MENGHUBUNGKAN KASIR CLIENT LAIN:
------------------------------------------------------------------------
Di komputer kasir client (POS-02, POS-03, dst):
1. Buka paket TOKOKU_POS_Client_Setup.zip.
2. Jalankan Setup_Client.exe.
3. Masukkan Alamat URL Server di atas.
4. Klik Tes Koneksi -> Install Sekarang.
========================================================================
"""

README_CLIENT = """========================================================================
     PANDUAN DISTRIBUSI & INSTALASI TOKOKU POS (CLIENT WORKSTATION)
========================================================================

Paket ini dirancang untuk dipasang pada komputer Kasir / Terminal Client
yang terhubung ke Server Utama TOKOKU melalui jaringan lokal (LAN / Wi-Fi).

------------------------------------------------------------------------
CARA INSTALASI OTOMATIS DENGAN SETUP WIZARD (DIREKOMENDASIKAN):
------------------------------------------------------------------------
1. Salin seluruh folder atau ekstrak file ZIP ini ke komputer Kasir.
2. Klik ganda pada berkas:
      Setup_Client.exe
3. Pada jendela wizard yang muncul:
   - Tentukan folder instalasi (Default: C:\\TOKOKU_POS).
   - Masukkan Alamat URL Server Utama (FastAPI), contoh:
        http://192.168.25.182:8000
   - Klik tombol [Tes Koneksi] untuk memastikan jaringan kasir terhubung ke server.
   - Masukkan ID Terminal Kasir (misal: POS-02, POS-03, dst).
   - Centang opsi Buat Shortcut di Desktop & Start Menu.
   - Klik tombol [Install Sekarang].
4. Selesai! Aplikasi TOKOKU POS siap digunakan melalui icon Desktop.
========================================================================
"""

CLIENT_BAT_CONTENT = """@echo off
title TOKOKU POS - Client Setup Launcher
cd /d "%~dp0"
if exist "Setup_Client.exe" (
    start "" "Setup_Client.exe"
) else (
    if exist "TOKOKU_POS\\TOKOKU_POS.exe" (
        start "" "TOKOKU_POS\\TOKOKU_POS.exe"
    ) else (
        pause
    )
)
"""

def log(msg):
    print(f"[*] {msg}", flush=True)

def error(msg):
    print(f"[!] ERROR: {msg}", file=sys.stderr, flush=True)

def safe_make_archive(source_dir, zip_base_name):
    """Membuat arsip zip secara aman tanpa terhambat file lock."""
    target_zip = os.path.join(DIST_DIR, f"{zip_base_name}.zip")
    if os.path.exists(target_zip):
        try:
            os.remove(target_zip)
        except Exception:
            target_zip = os.path.join(DIST_DIR, f"{zip_base_name}_{int(time.time())}.zip")
            zip_base_name = os.path.splitext(os.path.basename(target_zip))[0]

    log(f"Membuat arsip terkompresi: {target_zip}...")
    base_name = os.path.join(DIST_DIR, zip_base_name)
    shutil.make_archive(
        base_name,
        "zip",
        root_dir=DIST_DIR,
        base_dir=os.path.basename(source_dir)
    )
    actual_zip = base_name + ".zip"
    size_mb = os.path.getsize(actual_zip) / (1024 * 1024)
    log(f"Arsip siap: {actual_zip} ({size_mb:.2f} MB)")
    return actual_zip

def build_pos_app(clean=False):
    """Meng-compile aplikasi utama TOKOKU POS menggunakan PyInstaller."""
    log("MEMULAI: Kompilasi TOKOKU POS App (tokoku_pos.spec)...")
    spec_path = os.path.join(PROJECT_ROOT, "tokoku_pos.spec")
    cmd = [sys.executable, "-m", "PyInstaller", spec_path, "--noconfirm"]
    if clean:
        cmd.append("--clean")
    t0 = time.time()
    res = subprocess.run(cmd, cwd=PROJECT_ROOT)
    if res.returncode != 0:
        raise RuntimeError(f"PyInstaller build failed with exit code {res.returncode}")

    # Salin file terkompilasi dari TOKOKU_POS_Build ke dist/TOKOKU_POS tanpa rmdir
    build_src = os.path.join(DIST_DIR, "TOKOKU_POS_Build")
    target_pos = os.path.join(DIST_DIR, "TOKOKU_POS")
    if os.path.exists(build_src):
        os.makedirs(target_pos, exist_ok=True)
        for root, dirs, files in os.walk(build_src):
            rel = os.path.relpath(root, build_src)
            dest_dir = os.path.join(target_pos, rel) if rel != "." else target_pos
            os.makedirs(dest_dir, exist_ok=True)
            for f in files:
                try:
                    shutil.copy2(os.path.join(root, f), os.path.join(dest_dir, f))
                except Exception:
                    pass
    log(f"Build TOKOKU POS selesai ({time.time() - t0:.1f}s).")

def build_client_wizard():
    """Meng-compile Setup_Client.exe."""
    log("MEMULAI: Kompilasi Setup_Client.exe...")
    src = os.path.join(PROJECT_ROOT, "tools", "installer_wizard.py")
    icon = os.path.join(PROJECT_ROOT, "desktop", "assets", "app_icon.ico")
    cmd = [
        sys.executable, "-m", "PyInstaller", "--noconfirm", "--onefile", "--windowed",
        "--name=Setup_Client", f"--distpath={DIST_DIR}"
    ]
    if os.path.exists(icon):
        cmd.append(f"--icon={icon}")
    cmd.append(src)
    res = subprocess.run(cmd, cwd=PROJECT_ROOT)
    if res.returncode != 0:
        raise RuntimeError("Build Setup_Client.exe gagal!")
    log("Setup_Client.exe selesai.")

def build_server_wizard():
    """Meng-compile Setup_Server.exe."""
    log("MEMULAI: Kompilasi Setup_Server.exe...")
    src = os.path.join(PROJECT_ROOT, "tools", "server_installer_wizard.py")
    icon = os.path.join(PROJECT_ROOT, "desktop", "assets", "app_icon.ico")
    cmd = [
        sys.executable, "-m", "PyInstaller", "--noconfirm", "--onefile", "--windowed",
        "--name=Setup_Server", f"--distpath={DIST_DIR}"
    ]
    if os.path.exists(icon):
        cmd.append(f"--icon={icon}")
    cmd.append(src)
    res = subprocess.run(cmd, cwd=PROJECT_ROOT)
    if res.returncode != 0:
        raise RuntimeError("Build Setup_Server.exe gagal!")
    log("Setup_Server.exe selesai.")

def package_client_distribution():
    """Mengemas paket distribusi client."""
    log("Mengemas TOKOKU_POS_Client_Distribution...")
    if os.path.exists(CLIENT_PKG_DIR):
        shutil.rmtree(CLIENT_PKG_DIR, ignore_errors=True)
    os.makedirs(CLIENT_PKG_DIR, exist_ok=True)

    # Setup_Client.exe
    setup_exe = os.path.join(DIST_DIR, "Setup_Client.exe")
    if os.path.exists(setup_exe):
        shutil.copy2(setup_exe, os.path.join(CLIENT_PKG_DIR, "Setup_Client.exe"))

    # Setup_Client.bat
    with open(os.path.join(CLIENT_PKG_DIR, "Setup_Client.bat"), "w", encoding="utf-8") as f:
        f.write(CLIENT_BAT_CONTENT)

    # README
    with open(os.path.join(CLIENT_PKG_DIR, "README_PANDUAN_CLIENT.txt"), "w", encoding="utf-8") as f:
        f.write(README_CLIENT)

    # station_config.example.json
    example_cfg = os.path.join(PROJECT_ROOT, "station_config.example.json")
    if os.path.exists(example_cfg):
        shutil.copy2(example_cfg, os.path.join(CLIENT_PKG_DIR, "station_config.example.json"))

    # Copy TOKOKU_POS folder
    pos_src = os.path.join(DIST_DIR, "TOKOKU_POS_Build")
    if not os.path.exists(pos_src):
        pos_src = os.path.join(DIST_DIR, "TOKOKU_POS")
    pos_dst = os.path.join(CLIENT_PKG_DIR, "TOKOKU_POS")
    log(f"Menyalin aplikasi ke client package: {pos_dst}...")
    shutil.copytree(pos_src, pos_dst)

    # Buat ZIP Client
    safe_make_archive(CLIENT_PKG_DIR, "TOKOKU_POS_Client_Setup")

def package_server_distribution():
    """Mengemas paket distribusi server."""
    log("Mengemas TOKOKU_POS_Server_Distribution...")
    if os.path.exists(SERVER_PKG_DIR):
        shutil.rmtree(SERVER_PKG_DIR, ignore_errors=True)
    os.makedirs(SERVER_PKG_DIR, exist_ok=True)

    # Setup_Server.exe
    setup_exe = os.path.join(DIST_DIR, "Setup_Server.exe")
    if os.path.exists(setup_exe):
        shutil.copy2(setup_exe, os.path.join(SERVER_PKG_DIR, "Setup_Server.exe"))

    # START_SERVER.bat
    start_bat = os.path.join(PROJECT_ROOT, "START_SERVER.bat")
    if os.path.exists(start_bat):
        shutil.copy2(start_bat, os.path.join(SERVER_PKG_DIR, "START_SERVER.bat"))

    # INISIALISASI_DATABASE_MYSQL.bat
    init_bat = os.path.join(PROJECT_ROOT, "tools", "INISIALISASI_DATABASE_MYSQL.bat")
    if os.path.exists(init_bat):
        shutil.copy2(init_bat, os.path.join(SERVER_PKG_DIR, "INISIALISASI_DATABASE_MYSQL.bat"))

    # README
    with open(os.path.join(SERVER_PKG_DIR, "README_PANDUAN_SERVER.txt"), "w", encoding="utf-8") as f:
        f.write(README_SERVER)

    # SQL Schema
    sql_path = os.path.join(PROJECT_ROOT, "skema_database_mysql_pos_inventory.sql")
    if os.path.exists(sql_path):
        shutil.copy2(sql_path, os.path.join(SERVER_PKG_DIR, "skema_database_mysql_pos_inventory.sql"))

    # station_config.example.json
    cfg_ex = os.path.join(PROJECT_ROOT, "station_config.example.json")
    if os.path.exists(cfg_ex):
        shutil.copy2(cfg_ex, os.path.join(SERVER_PKG_DIR, "station_config.example.json"))

    # Copy TOKOKU_POS folder
    pos_src = os.path.join(DIST_DIR, "TOKOKU_POS_Build")
    if not os.path.exists(pos_src):
        pos_src = os.path.join(DIST_DIR, "TOKOKU_POS")
    pos_dst = os.path.join(SERVER_PKG_DIR, "TOKOKU_POS")
    log(f"Menyalin aplikasi ke server package: {pos_dst}...")
    shutil.copytree(pos_src, pos_dst)

    # Buat ZIP Server
    safe_make_archive(SERVER_PKG_DIR, "TOKOKU_POS_Server_Setup")

def main():
    print("=" * 65)
    print("  TOKOKU POS - MASTER DUAL DISTRIBUTION BUILDER")
    print("=" * 65)
    t0 = time.time()
    try:
        # Check if TOKOKU_POS.exe already exists, if so reuse to be fast
        pos_exe = os.path.join(DIST_DIR, "TOKOKU_POS", "TOKOKU_POS.exe")
        build_pos_app(clean=False)

        # Build installers
        client_exe = os.path.join(DIST_DIR, "Setup_Client.exe")
        if not os.path.exists(client_exe):
            build_client_wizard()
        else:
            log("Setup_Client.exe sudah siap.")

        # Re-build server wizard with latest database auto-init
        build_server_wizard()

        package_client_distribution()
        package_server_distribution()

        # Bersihkan folder build sementara
        build_src = os.path.join(DIST_DIR, "TOKOKU_POS_Build")
        if os.path.exists(build_src):
            shutil.rmtree(build_src, ignore_errors=True)

        # Bersihkan file installer standalone di root folder dist/ agar rapi
        for standalone in ["Setup_Client.exe", "Setup_Server.exe"]:
            p = os.path.join(DIST_DIR, standalone)
            if os.path.exists(p):
                try:
                    os.remove(p)
                except Exception:
                    pass

        print("=" * 65)
        print(f"  SEMUA DISTRIBUSI SELESAI DIBANGUN DALAM {time.time() - t0:.1f} DETIK!")
        print("=" * 65)
    except Exception as e:
        error(f"Gagal saat proses build: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)

if __name__ == "__main__":
    main()
