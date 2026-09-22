"""
TOKOKU POS - AUTOMATED CLIENT DISTRIBUTION BUILDER
Skrip otomatis untuk:
1. Meng-compile desktop_app.py menjadi dist/TOKOKU_POS/TOKOKU_POS.exe via PyInstaller
2. Meng-compile tools/installer_wizard.py menjadi Setup_Client.exe (Standalone Installer)
3. Mengemas paket distribusi lengkap ke dist/TOKOKU_POS_Client_Distribution/
4. Mencoba kompilasi Inno Setup jika compiler (ISCC.exe) tersedia
5. Menghasilkan arsip ZIP siap kirim: dist/TOKOKU_POS_Client_Distribution.zip
"""

import os
import sys
import shutil
import zipfile
import subprocess
import time

try:
    if sys.stdout and hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if sys.stderr and hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8")
except Exception:
    pass


PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIST_DIR = os.path.join(PROJECT_ROOT, "dist")
BUILD_DIR = os.path.join(PROJECT_ROOT, "build")
PACKAGE_DIR = os.path.join(DIST_DIR, "TOKOKU_POS_Client_Distribution")

README_CONTENT = """========================================================================
     PANDUAN DISTRIBUSI & INSTALASI TOKOKU POS (CLIENT WORKSTATION)
========================================================================

Paket ini dirancang untuk dipasang pada komputer Kasir / Terminal Client
yang terhubung ke Server Utama TOKOKU melalui jaringan lokal (LAN / Wi-Fi).

------------------------------------------------------------------------
CARA 1: INSTALASI OTOMATIS DENGAN SETUP WIZARD (DIREKOMENDASIKAN)
------------------------------------------------------------------------
1. Salin seluruh folder atau ekstrak file ZIP ini ke komputer Kasir.
2. Klik ganda pada berkas:
      Setup_Client.exe
3. Pada jendela wizard yang muncul:
   - Tentukan folder instalasi (Default: C:\\TOKOKU_POS).
   - Masukkan Alamat URL Server Utama (FastAPI), contoh:
        http://192.168.1.100:8000
   - Klik tombol [Tes Koneksi] untuk memastikan jaringan kasir terhubung ke server.
   - Masukkan ID Terminal Kasir (misal: POS-02, POS-03, dst).
   - Centang opsi Buat Shortcut di Desktop & Start Menu.
   - Klik tombol [Install Sekarang].
4. Selesai! Aplikasi TOKOKU POS siap digunakan melalui icon Desktop.

------------------------------------------------------------------------
CARA 2: INSTALASI MANUAL (PORTABLE)
------------------------------------------------------------------------
1. Salin folder "TOKOKU_POS" ke lokasi tujuan Anda, misalnya:
      C:\\TOKOKU_POS
2. Buka folder C:\\TOKOKU_POS, cari file "station_config.json" (atau salin
   dari station_config.example.json jika belum ada).
3. Buka "station_config.json" dengan Notepad, lalu sesuaikan:
      "server_url": "http://IP_SERVER_ANDA:8000",
      "station_id": "POS-02",
      "station_name": "Kasir Client 02"
4. Simpan file tersebut.
5. Jalankan "TOKOKU_POS.exe" untuk memulai aplikasi.
   (Anda dapat membuat shortcut klik kanan -> Send to Desktop).

------------------------------------------------------------------------
CATATAN TEKNIS & TROUBLESHOOTING:
------------------------------------------------------------------------
- Pastikan Server Utama TOKOKU (Backend & Database) dalam kondisi aktif
  sebelum kasir client dibuka.
- Pastikan port 8000 tidak terblokir oleh Windows Firewall di komputer Server:
  Buka Windows Firewall with Advanced Security -> Inbound Rules ->
  izinkan Port 8000 TCP.
- Jika kasir client butuh printer nota thermal, pastikan driver printer
  sudah diinstall di Windows dan diatur pada menu Pengaturan Sistem di TOKOKU.
========================================================================
"""

BATCH_INSTALLER_CONTENT = """@echo off
title TOKOKU POS - Client Setup Launcher
echo ===================================================
echo   TOKOKU POS - Menjalankan Setup Wizard Client...
echo ===================================================
cd /d "%~dp0"
if exist "Setup_Client.exe" (
    start "" "Setup_Client.exe"
) else (
    echo [!] Setup_Client.exe tidak ditemukan di direktori ini.
    echo Menjalankan TOKOKU_POS.exe langsung dari folder TOKOKU_POS...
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

def find_iscc():
    """Mencari lokasi Inno Setup Compiler jika terpasang."""
    paths = [
        r"C:\Program Files (x86)\Inno Setup 7\ISCC.exe",
        r"C:\Program Files\Inno Setup 7\ISCC.exe",
        r"C:\Program Files (x86)\Inno Setup 6\ISCC.exe",
        r"C:\Program Files\Inno Setup 6\ISCC.exe",
    ]
    for p in paths:
        if os.path.exists(p):
            return p
    # Cek via PATH
    try:
        res = subprocess.run(["where", "ISCC.exe"], capture_output=True, text=True)
        if res.returncode == 0 and res.stdout.strip():
            return res.stdout.strip().splitlines()[0]
    except Exception:
        pass
    return None

def build_pos_app():
    """Meng-compile aplikasi utama TOKOKU POS menggunakan PyInstaller."""
    log("MEMULAI BUILD 1: Kompilasi TOKOKU POS App (tokoku_pos.spec)...")
    spec_path = os.path.join(PROJECT_ROOT, "tokoku_pos.spec")
    if not os.path.exists(spec_path):
        raise FileNotFoundError(f"File spec tidak ditemukan: {spec_path}")

    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        spec_path,
        "--noconfirm",
        "--clean"
    ]
    t0 = time.time()
    res = subprocess.run(cmd, cwd=PROJECT_ROOT)
    if res.returncode != 0:
        raise RuntimeError(f"PyInstaller build failed with exit code {res.returncode}")

    # Salin file terkompilasi dari TOKOKU_POS_Build ke dist/TOKOKU_POS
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

    log(f"Build TOKOKU POS selesai dalam {time.time() - t0:.1f} detik.")

    app_exe = os.path.join(DIST_DIR, "TOKOKU_POS", "TOKOKU_POS.exe")
    if not os.path.exists(app_exe):
        raise FileNotFoundError(f"File executable tidak terbentuk: {app_exe}")
    log(f"Executable terverifikasi: {app_exe} ({os.path.getsize(app_exe):,} bytes)")

def build_installer_wizard():
    """Meng-compile Setup_Client.exe menggunakan PyInstaller."""
    log("MEMULAI BUILD 2: Kompilasi Setup_Client.exe (tools/installer_wizard.py)...")
    wizard_src = os.path.join(PROJECT_ROOT, "tools", "installer_wizard.py")
    icon_path = os.path.join(PROJECT_ROOT, "desktop", "assets", "app_icon.ico")

    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--onefile",
        "--windowed",
        f"--name=Setup_Client",
        f"--distpath={DIST_DIR}",
    ]
    if os.path.exists(icon_path):
        cmd.append(f"--icon={icon_path}")
    cmd.append(wizard_src)

    t0 = time.time()
    res = subprocess.run(cmd, cwd=PROJECT_ROOT)
    if res.returncode != 0:
        raise RuntimeError(f"PyInstaller setup wizard build failed with exit code {res.returncode}")
    log(f"Build Setup_Client selesai dalam {time.time() - t0:.1f} detik.")

    setup_exe = os.path.join(DIST_DIR, "Setup_Client.exe")
    if not os.path.exists(setup_exe):
        raise FileNotFoundError(f"Setup executable tidak terbentuk: {setup_exe}")
    log(f"Setup executable terverifikasi: {setup_exe} ({os.path.getsize(setup_exe):,} bytes)")

def package_distribution():
    """Mengumpulkan seluruh berkas ke folder distribusi dan membuat ZIP."""
    log("MEMULAI TAHAP 3: Pengemasan Distribusi Client...")
    if os.path.exists(PACKAGE_DIR):
        shutil.rmtree(PACKAGE_DIR, ignore_errors=True)
    os.makedirs(PACKAGE_DIR, exist_ok=True)

    # 1. Copy Setup_Client.exe
    setup_src = os.path.join(DIST_DIR, "Setup_Client.exe")
    if os.path.exists(setup_src):
        shutil.copy2(setup_src, os.path.join(PACKAGE_DIR, "Setup_Client.exe"))

    # 2. Copy Setup_Client.bat
    bat_path = os.path.join(PACKAGE_DIR, "Setup_Client.bat")
    with open(bat_path, "w", encoding="utf-8") as f:
        f.write(BATCH_INSTALLER_CONTENT)

    # 3. Copy README panduan
    readme_path = os.path.join(PACKAGE_DIR, "README_PANDUAN_CLIENT.txt")
    with open(readme_path, "w", encoding="utf-8") as f:
        f.write(README_CONTENT)

    # 4. Copy station_config.example.json
    example_cfg = os.path.join(PROJECT_ROOT, "station_config.example.json")
    if os.path.exists(example_cfg):
        shutil.copy2(example_cfg, os.path.join(PACKAGE_DIR, "station_config.example.json"))

    # 5. Copy tokoku_pos_installer.iss
    iss_src = os.path.join(PROJECT_ROOT, "tokoku_pos_installer.iss")
    if os.path.exists(iss_src):
        shutil.copy2(iss_src, os.path.join(PACKAGE_DIR, "tokoku_pos_installer.iss"))

    # 6. Copy full TOKOKU_POS app folder
    pos_dist_src = os.path.join(DIST_DIR, "TOKOKU_POS")
    pos_dist_dst = os.path.join(PACKAGE_DIR, "TOKOKU_POS")
    log(f"Menyalin direktori aplikasi: {pos_dist_src} -> {pos_dist_dst}")
    shutil.copytree(pos_dist_src, pos_dist_dst)

    # 7. Cek Inno Setup compiler
    iscc = find_iscc()
    if iscc:
        log(f"Inno Setup Compiler ditemukan di: {iscc}")
        log("Mengompilasi installer Inno Setup...")
        res = subprocess.run([iscc, iss_src], cwd=PROJECT_ROOT)
        if res.returncode == 0:
            log("Inno Setup installer berhasil dikompilasi ke folder dist/!")
    else:
        log("Inno Setup (ISCC.exe) tidak terdeteksi. Setup_Client.exe mandiri telah siap digunakan.")

    # 8. Buat ZIP Archive
    zip_output_base = os.path.join(DIST_DIR, "TOKOKU_POS_Client_Distribution")
    zip_file = zip_output_base + ".zip"
    if os.path.exists(zip_file):
        os.remove(zip_file)

    log(f"Membuat berkas arsip terkompresi: {zip_file}...")
    shutil.make_archive(zip_output_base, "zip", root_dir=DIST_DIR, base_dir="TOKOKU_POS_Client_Distribution")
    
    zip_size_mb = os.path.getsize(zip_file) / (1024 * 1024)
    log(f"Arsip distribusi siap! Ukuran: {zip_size_mb:.2f} MB")
    log(f"Lokasi: {zip_file}")

def main():
    print("=" * 65)
    print("  TOKOKU POS - CLIENT DISTRIBUTION BUILDER")
    print("=" * 65)
    try:
        build_pos_app()
        build_installer_wizard()
        package_distribution()
        print("=" * 65)
        print("  PROSES BUILD SELESAI DENGAN SUKSES!")
        print("=" * 65)
    except Exception as e:
        error(f"Gagal saat proses build: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)

if __name__ == "__main__":
    main()
