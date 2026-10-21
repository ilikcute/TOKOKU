"""
TOKOKU POS - MASTER DISTRIBUTION & INNO SETUP 7 BUILDER
Membangun 2 paket installer EXE mandiri resmi:
1. dist/TOKOKU_POS_Client_Setup.exe (Installer untuk Komputer Kasir Client / Workstation)
2. dist/TOKOKU_POS_Server_Setup.exe (Installer untuk Komputer Server & Kasir Utama POS-01)

Menggunakan PyInstaller dan Inno Setup 7 Compiler (ISCC.exe),
serta membersihkan berkas sementara di folder dist/.
"""

import os
import sys
import shutil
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
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

DIST_DIR = os.path.join(PROJECT_ROOT, "dist")
BUILD_DIR = os.path.join(PROJECT_ROOT, "build")


def log(msg):
    print(f"[*] {msg}", flush=True)


def error(msg):
    print(f"[!] ERROR: {msg}", file=sys.stderr, flush=True)


def find_iscc():
    """Mencari lokasi Inno Setup Compiler jika terpasang."""
    paths = [
        r"C:\Program Files\Inno Setup 7\ISCC.exe",
        r"C:\Program Files (x86)\Inno Setup 7\ISCC.exe",
        r"C:\Program Files\Inno Setup 6\ISCC.exe",
        r"C:\Program Files (x86)\Inno Setup 6\ISCC.exe",
    ]
    for p in paths:
        if os.path.exists(p):
            return p
    try:
        res = subprocess.run(["where.exe", "ISCC.exe"], capture_output=True, text=True)
        if res.returncode == 0 and res.stdout.strip():
            return res.stdout.strip().splitlines()[0]
    except Exception:
        pass
    return None


def clean_dist_temporary(keep_final_setups=True):
    """Membersihkan file dan folder di folder dist/ yang tidak terpakai."""
    log("Membersihkan file dan folder sementara di direktori dist/...")
    if not os.path.exists(DIST_DIR):
        os.makedirs(DIST_DIR, exist_ok=True)
        return

    # Folder-folder sementara yang harus dihapus
    temp_dirs = [
        "TOKOKU_POS_Build",
        "TOKOKU_POS_Client_Distribution",
        "TOKOKU_POS_Server_Distribution",
    ]
    for d in temp_dirs:
        p = os.path.join(DIST_DIR, d)
        if os.path.exists(p):
            shutil.rmtree(p, ignore_errors=True)

    # File-file yang tidak terpakai (arsip zip, temporary installer, loose files)
    for f in os.listdir(DIST_DIR):
        p = os.path.join(DIST_DIR, f)
        if os.path.isfile(p):
            # Jika sedang pembersihan akhir, simpan hanya file installer target
            if keep_final_setups:
                if f in (
                    "TOKOKU_POS_Client_Setup.exe",
                    "TOKOKU_POS_Server_Setup.exe",
                    "TOKOKU_POS_Update_Setup.exe",
                    "TOKOKU_POS_Update.zip",
                    "Migrasi_Database_Produksi_TOKOKU.exe",
                    "TOKOKU_License_Generator.exe",
                ):
                    continue
            if f.endswith(".zip") or f.startswith("Setup_TOKOKU_POS") or f in ("Setup_Client.exe", "Setup_Server.exe", "TOKOKU_POS.exe"):
                try:
                    os.remove(p)
                except Exception:
                    pass


def build_pos_app():
    """Meng-compile aplikasi utama TOKOKU POS menggunakan PyInstaller."""
    log("MEMULAI TAHAP 1: Kompilasi TOKOKU POS App (tokoku_pos.spec)...")
    spec_path = os.path.join(PROJECT_ROOT, "tokoku_pos.spec")
    if not os.path.exists(spec_path):
        raise FileNotFoundError(f"File spec tidak ditemukan: {spec_path}")

    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        spec_path,
        "--noconfirm",
        "--clean",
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

    log(f"Kompilasi TOKOKU POS selesai ({time.time() - t0:.1f}s).")
    app_exe = os.path.join(target_pos, "TOKOKU_POS.exe")
    if not os.path.exists(app_exe):
        raise FileNotFoundError(f"Executable utama tidak ditemukan di: {app_exe}")


def build_server_wizard():
    """Meng-compile Setup_Server.exe untuk disertakan ke dalam paket Server."""
    log("MEMULAI TAHAP 2: Kompilasi Setup_Server.exe (Wizard Database MySQL)...")
    src = os.path.join(PROJECT_ROOT, "tools", "server_installer_wizard.py")
    icon = os.path.join(PROJECT_ROOT, "desktop", "assets", "app_icon.ico")
    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--onefile",
        "--windowed",
        "--name=Setup_Server",
        "--hidden-import=pymysql",
        "--hidden-import=bcrypt",
        f"--distpath={DIST_DIR}",
    ]
    if os.path.exists(icon):
        cmd.append(f"--icon={icon}")
    cmd.append(src)

    t0 = time.time()
    res = subprocess.run(cmd, cwd=PROJECT_ROOT)
    if res.returncode != 0:
        raise RuntimeError("Build Setup_Server.exe gagal!")
    log(f"Setup_Server.exe selesai ({time.time() - t0:.1f}s).")


def build_inno_setup(iscc_path, iss_file, expected_output_name):
    """Mengompilasi script .iss menjadi EXE installer mandiri."""
    log(f"Mengompilasi Inno Setup: {iss_file} -> {expected_output_name}...")
    t0 = time.time()
    res = subprocess.run([iscc_path, iss_file], cwd=PROJECT_ROOT)
    if res.returncode != 0:
        raise RuntimeError(f"Kompilasi Inno Setup gagal untuk {iss_file} (kode keluar: {res.returncode})")

    out_exe = os.path.join(DIST_DIR, expected_output_name)
    if not os.path.exists(out_exe):
        raise FileNotFoundError(f"Hasil output installer tidak ditemukan: {out_exe}")

    size_mb = os.path.getsize(out_exe) / (1024 * 1024)
    log(f"Installer {expected_output_name} berhasil dibuat! Ukuran: {size_mb:.2f} MB ({time.time() - t0:.1f}s)")
    return out_exe


def build_update_zip():
    """
    Membuat TOKOKU_POS_Update.zip — paket update mandiri.
    Berisi TOKOKU_POS.exe + folder _internal dari hasil PyInstaller.
    User cukup extract dan timpa folder instalasi untuk memperbarui aplikasi.
    """
    log("MEMBUAT PAKET UPDATE: TOKOKU_POS_Update.zip...")
    t0 = time.time()

    app_dir = os.path.join(DIST_DIR, "TOKOKU_POS")
    update_zip = os.path.join(DIST_DIR, "TOKOKU_POS_Update.zip")

    if not os.path.exists(app_dir):
        raise FileNotFoundError(f"Direktori build tidak ditemukan: {app_dir}")
    if not os.path.exists(os.path.join(app_dir, "TOKOKU_POS.exe")):
        raise FileNotFoundError("TOKOKU_POS.exe tidak ditemukan di dist/TOKOKU_POS/")

    # Buat zip yang berisi TOKOKU_POS.exe + _internal
    import zipfile
    files_zipped = 0
    with zipfile.ZipFile(update_zip, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for root, dirs, files in os.walk(app_dir):
            # Hanya sertakan TOKOKU_POS.exe dan folder _internal
            rel_root = os.path.relpath(root, app_dir)
            if rel_root != "." and not rel_root.startswith("_internal"):
                dirs.clear()   # jangan masuk subfolder selain _internal
                continue
            for fname in files:
                fpath = os.path.join(root, fname)
                arcname = os.path.join("TOKOKU_POS", rel_root, fname) if rel_root != "." else os.path.join("TOKOKU_POS", fname)
                zf.write(fpath, arcname)
                files_zipped += 1

    if not os.path.exists(update_zip):
        raise FileNotFoundError(f"Gagal membuat ZIP update: {update_zip}")

    size_mb = os.path.getsize(update_zip) / (1024 * 1024)
    log(f"TOKOKU_POS_Update.zip berhasil dibuat! {files_zipped} file, Ukuran: {size_mb:.2f} MB ({time.time() - t0:.1f}s)")
    return update_zip


def main():
    print("=" * 70)
    print("  TOKOKU POS - MASTER REBUILD INSTALLER (INNO SETUP 7)")
    print("=" * 70)
    t_start = time.time()

    iscc = find_iscc()
    if not iscc:
        raise RuntimeError(
            "Inno Setup Compiler (ISCC.exe) tidak ditemukan!\n"
            "Pastikan Inno Setup 7 sudah terpasang di komputer Anda."
        )
    log(f"Inno Setup Compiler terdeteksi: {iscc}")

    # 1. Bersihkan dist dari sisa build lama
    clean_dist_temporary(keep_final_setups=False)

    # 2. Compile Core POS App
    build_pos_app()

    # 3. Compile Setup_Server.exe
    build_server_wizard()

    # 4. Inno Setup Build: TOKOKU_POS_Client_Setup.exe
    log("\n--- KOMPILASI INSTALLER CLIENT ---")
    client_iss = os.path.join(PROJECT_ROOT, "tokoku_pos_client_installer.iss")
    client_exe = build_inno_setup(iscc, client_iss, "TOKOKU_POS_Client_Setup.exe")

    # 5. Inno Setup Build: TOKOKU_POS_Server_Setup.exe
    log("\n--- KOMPILASI INSTALLER SERVER ---")
    server_iss = os.path.join(PROJECT_ROOT, "tokoku_pos_server_installer.iss")
    server_exe = build_inno_setup(iscc, server_iss, "TOKOKU_POS_Server_Setup.exe")

    # 6. Inno Setup Build: TOKOKU_POS_Update_Setup.exe
    log("\n--- KOMPILASI INSTALLER UPDATE ---")
    update_iss = os.path.join(PROJECT_ROOT, "tokoku_pos_update_installer.iss")
    update_exe = build_inno_setup(iscc, update_iss, "TOKOKU_POS_Update_Setup.exe")

    # 7. Buat paket update TOKOKU_POS_Update.zip
    log("\n--- MEMBUAT PAKET UPDATE ZIP ---")
    update_zip = build_update_zip()

    # 8. Pembersihan berkas & direktori tidak terpakai di dist/
    log("\n--- PEMBERSIHAN AKHIR DIREKTORI DIST ---")
    clean_dist_temporary(keep_final_setups=True)
    # Hapus juga folder dist/TOKOKU_POS dan dist/TOKOKU_POS_Build agar dist bersih hanya berisi installer setup EXE
    for d in ["TOKOKU_POS_Build", "TOKOKU_POS"]:
        p = os.path.join(DIST_DIR, d)
        if os.path.exists(p):
            shutil.rmtree(p, ignore_errors=True)

    # Hapus file spesifikasi PyInstaller sementara jika ada
    for spec_file in ["Setup_Client.spec", "Setup_Server.spec"]:
        p = os.path.join(PROJECT_ROOT, spec_file)
        if os.path.exists(p):
            try:
                os.remove(p)
            except Exception:
                pass

    total_time = time.time() - t_start
    c_size = os.path.getsize(client_exe) / (1024 * 1024)
    s_size = os.path.getsize(server_exe) / (1024 * 1024)
    up_exe_size = os.path.getsize(update_exe) / (1024 * 1024)
    u_size = os.path.getsize(update_zip) / (1024 * 1024)

    print("\n" + "=" * 70)
    print("  SELURUH DISTRIBUSI SELESAI DIBANGUN DENGAN SUKSES!")
    print("=" * 70)
    print(f"1. Server + Client   : {server_exe} ({s_size:.2f} MB)")
    print(f"2. Client Workstation: {client_exe} ({c_size:.2f} MB)")
    print(f"3. Installer Update  : {update_exe} ({up_exe_size:.2f} MB)")
    print(f"4. Portable ZIP      : {update_zip} ({u_size:.2f} MB)")
    print(f"Total Waktu Proses   : {total_time:.1f} detik")
    print("Folder dist/ telah dibersihkan dari berkas sementara.")
    print("=" * 70 + "\n")


if __name__ == "__main__":
    main()
