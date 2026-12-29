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
import tempfile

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
    if not keep_final_setups:
        temp_dirs.append("Migrasi_Database_Produksi_TOKOKU")
    for d in temp_dirs:
        p = os.path.join(DIST_DIR, d)
        if os.path.exists(p):
            shutil.rmtree(p, ignore_errors=True)

    target_setups = (
        "TOKOKU_POS_Client_Setup.exe",
        "TOKOKU_POS_Server_Setup.exe",
        "TOKOKU_POS_Update_Setup.exe",
        "TOKOKU_POS_Update.zip",
        "Migrasi_Database_Produksi_TOKOKU.zip",
        "TOKOKU_License_Generator.exe",
    )

    # File-file yang tidak terpakai (arsip zip, temporary installer, loose files)
    for f in os.listdir(DIST_DIR):
        p = os.path.join(DIST_DIR, f)
        if os.path.isfile(p):
            if keep_final_setups and f in target_setups:
                continue
            if not keep_final_setups and f in target_setups:
                try:
                    os.remove(p)
                except Exception:
                    pass
                continue
            if f.endswith(".zip") or f.startswith("Setup_TOKOKU_POS") or f in ("Setup_Client.exe", "Setup_Server.exe", "TOKOKU_POS.exe", "Migrasi_Database_Produksi_TOKOKU.exe", ".dev_config.json", ".dev_private_key"):
                try:
                    os.remove(p)
                except Exception:
                    pass


PREBUILD_TEST_TARGETS = [
    "tests/test_feature_registry_single_source_of_truth.py",
    "tests/test_endpoint_auth_guards.py",
    "tests/test_license_key_generator_dev_tool.py",
]


def run_prebuild_tests():
    """Menjalankan test inti sebelum build EXE; jika gagal, build dihentikan."""
    log("MEMULAI TAHAP 0: Menjalankan pre-build test suite...")
    t0 = time.time()
    cmd = [sys.executable, "-m", "pytest", *PREBUILD_TEST_TARGETS, "-q"]
    res = subprocess.run(cmd, cwd=PROJECT_ROOT)
    if res.returncode != 0:
        raise RuntimeError(f"Pre-build test gagal (exit code {res.returncode}). Build EXE dibatalkan!")
    log(f"Pre-build test lulus ({time.time() - t0:.1f}s).")


def build_pos_app():
    """Meng-compile aplikasi utama TOKOKU POS menggunakan PyInstaller."""
    log("MEMULAI TAHAP 1: Kompilasi TOKOKU POS App (tokoku_pos.spec)...")
    spec_path = os.path.join(PROJECT_ROOT, "tokoku_pos.spec")
    if not os.path.exists(spec_path):
        raise FileNotFoundError(f"File spec tidak ditemukan: {spec_path}")

    # Bersihkan dist/TOKOKU_POS sebelum build agar tidak menyisakan file lama (gagal keras bila terkunci)
    target_pos = os.path.join(DIST_DIR, "TOKOKU_POS")
    if os.path.exists(target_pos):
        log("Membersihkan folder dist/TOKOKU_POS lama...")
        shutil.rmtree(target_pos)

    work_dir = os.path.join(tempfile.gettempdir(), "tokoku_pyi_work", "pos")
    os.makedirs(work_dir, exist_ok=True)
    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        spec_path,
        "--noconfirm",
        "--clean",
        f"--workpath={work_dir}",
    ]
    t0 = time.time()
    res = subprocess.run(cmd, cwd=PROJECT_ROOT)
    if res.returncode != 0:
        raise RuntimeError(f"PyInstaller build failed with exit code {res.returncode}")

    # Salin file terkompilasi dari TOKOKU_POS_Build ke dist/TOKOKU_POS (hentikan build bila gagal)
    build_src = os.path.join(DIST_DIR, "TOKOKU_POS_Build")
    if os.path.exists(build_src):
        if os.path.exists(target_pos):
            shutil.rmtree(target_pos)
        os.makedirs(target_pos, exist_ok=True)
        for root, dirs, files in os.walk(build_src):
            rel = os.path.relpath(root, build_src)
            dest_dir = os.path.join(target_pos, rel) if rel != "." else target_pos
            os.makedirs(dest_dir, exist_ok=True)
            for f in files:
                src_path = os.path.join(root, f)
                dst_path = os.path.join(dest_dir, f)
                try:
                    shutil.copy2(src_path, dst_path)
                except Exception as exc:
                    raise RuntimeError(
                        f"Gagal menyalin file build '{src_path}' ke '{dst_path}': {exc}"
                    ) from exc

    log(f"Kompilasi TOKOKU POS selesai ({time.time() - t0:.1f}s).")
    app_exe = os.path.join(target_pos, "TOKOKU_POS.exe")
    if not os.path.exists(app_exe):
        raise FileNotFoundError(f"Executable utama tidak ditemukan di: {app_exe}")


def build_server_wizard():
    """Meng-compile Setup_Server.exe untuk disertakan ke dalam paket Server."""
    log("MEMULAI TAHAP 2: Kompilasi Setup_Server.exe (Wizard Database MySQL)...")
    src = os.path.join(PROJECT_ROOT, "tools", "server_installer_wizard.py")
    icon = os.path.join(PROJECT_ROOT, "desktop", "assets", "app_icon.ico")
    work_dir = os.path.join(tempfile.gettempdir(), "tokoku_pyi_work", "server_wizard")
    os.makedirs(work_dir, exist_ok=True)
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
        f"--workpath={work_dir}",
    ]
    if os.path.exists(icon):
        cmd.append(f"--icon={icon}")
    cmd.append(src)

    t0 = time.time()
    res = subprocess.run(cmd, cwd=PROJECT_ROOT)
    if res.returncode != 0:
        raise RuntimeError("Build Setup_Server.exe gagal!")
    log(f"Setup_Server.exe selesai ({time.time() - t0:.1f}s).")


def build_production_migrator():
    """Meng-compile Migrasi_Database_Produksi_TOKOKU (--onedir, tanpa ekstraksi %TEMP%) + ZIP portabel."""
    log("MEMULAI TAHAP 3: Kompilasi Migrasi_Database_Produksi_TOKOKU (onedir)...")
    spec_path = os.path.join(PROJECT_ROOT, "tokoku_production_migrator.spec")
    work_dir = os.path.join(tempfile.gettempdir(), "tokoku_pyi_work", "migrator")
    os.makedirs(work_dir, exist_ok=True)
    # Hapus artefak single-file lama agar tidak tertukar
    stale_onefile = os.path.join(DIST_DIR, "Migrasi_Database_Produksi_TOKOKU.exe")
    if os.path.isfile(stale_onefile):
        try:
            os.remove(stale_onefile)
        except OSError:
            pass
    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        spec_path,
        "--noconfirm",
        "--clean",
        f"--distpath={DIST_DIR}",
        f"--workpath={work_dir}",
    ]
    t0 = time.time()
    res = subprocess.run(cmd, cwd=PROJECT_ROOT)
    if res.returncode != 0:
        raise RuntimeError("Build Migrasi_Database_Produksi_TOKOKU gagal!")
    migrator_dir = os.path.join(DIST_DIR, "Migrasi_Database_Produksi_TOKOKU")
    migrator_exe = os.path.join(migrator_dir, "Migrasi_Database_Produksi_TOKOKU.exe")
    if not os.path.exists(migrator_exe):
        raise FileNotFoundError(f"Executable migrator tidak ditemukan di: {migrator_exe}")

    import zipfile
    migrator_zip = os.path.join(DIST_DIR, "Migrasi_Database_Produksi_TOKOKU.zip")
    with zipfile.ZipFile(migrator_zip, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for root, dirs, files in os.walk(migrator_dir):
            rel_root = os.path.relpath(root, migrator_dir)
            if rel_root != "." and not rel_root.startswith("_internal"):
                dirs.clear()
                continue
            for fname in files:
                fpath = os.path.join(root, fname)
                arcname = (
                    os.path.join("Migrasi_Database_Produksi_TOKOKU", rel_root, fname)
                    if rel_root != "."
                    else os.path.join("Migrasi_Database_Produksi_TOKOKU", fname)
                )
                zf.write(fpath, arcname)
    zip_mb = os.path.getsize(migrator_zip) / (1024 * 1024)
    log(f"Migrasi_Database_Produksi_TOKOKU selesai ({time.time() - t0:.1f}s) | ZIP: {zip_mb:.2f} MB.")


def build_license_generator():
    """Meng-compile TOKOKU_License_Generator.exe menggunakan license_tools/license_key_generator.spec."""
    log("MEMULAI TAHAP 4: Kompilasi TOKOKU_License_Generator.exe...")
    spec_path = os.path.join(PROJECT_ROOT, "license_tools", "license_key_generator.spec")
    work_dir = os.path.join(tempfile.gettempdir(), "tokoku_pyi_work", "license_gen")
    os.makedirs(work_dir, exist_ok=True)
    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        spec_path,
        "--noconfirm",
        "--clean",
        f"--distpath={DIST_DIR}",
        f"--workpath={work_dir}",
    ]
    t0 = time.time()
    res = subprocess.run(cmd, cwd=PROJECT_ROOT)
    if res.returncode != 0:
        raise RuntimeError("Build TOKOKU_License_Generator.exe gagal!")
    
    # Pastikan file kunci developer tidak ikut tertinggal di dist/ agar private key Ed25519 tidak bocor
    for stale_name in (".dev_config.json", ".dev_private_key"):
        stale_path = os.path.join(DIST_DIR, stale_name)
        if os.path.exists(stale_path):
            try:
                os.remove(stale_path)
            except OSError:
                pass

    log(f"TOKOKU_License_Generator.exe selesai ({time.time() - t0:.1f}s).")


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

    # 0. Jalankan test inti sebelum build; gagal = berhenti
    run_prebuild_tests()

    # 1. Bersihkan dist dari sisa build lama
    clean_dist_temporary(keep_final_setups=False)

    # 2. Compile Core POS App
    build_pos_app()

    # 3. Compile Setup_Server.exe
    build_server_wizard()

    # 4. Compile Migrasi Database Produksi
    build_production_migrator()

    # 5. Compile TOKOKU License Generator
    build_license_generator()

    # 6. Inno Setup Build: TOKOKU_POS_Client_Setup.exe
    log("\n--- KOMPILASI INSTALLER CLIENT ---")
    client_iss = os.path.join(PROJECT_ROOT, "tokoku_pos_client_installer.iss")
    client_exe = build_inno_setup(iscc, client_iss, "TOKOKU_POS_Client_Setup.exe")

    # 7. Inno Setup Build: TOKOKU_POS_Server_Setup.exe
    log("\n--- KOMPILASI INSTALLER SERVER ---")
    server_iss = os.path.join(PROJECT_ROOT, "tokoku_pos_server_installer.iss")
    server_exe = build_inno_setup(iscc, server_iss, "TOKOKU_POS_Server_Setup.exe")

    # 8. Inno Setup Build: TOKOKU_POS_Update_Setup.exe
    log("\n--- KOMPILASI INSTALLER UPDATE ---")
    update_iss = os.path.join(PROJECT_ROOT, "tokoku_pos_update_installer.iss")
    update_exe = build_inno_setup(iscc, update_iss, "TOKOKU_POS_Update_Setup.exe")

    # 9. Buat paket update TOKOKU_POS_Update.zip
    log("\n--- MEMBUAT PAKET UPDATE ZIP ---")
    update_zip = build_update_zip()

    # 10. Pembersihan berkas & direktori tidak terpakai di dist/
    log("\n--- PEMBERSIHAN AKHIR DIREKTORI DIST ---")
    clean_dist_temporary(keep_final_setups=True)
    # Bersihkan hanya build intermediate
    for d in ["TOKOKU_POS_Build"]:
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

    migrator_exe = os.path.join(DIST_DIR, "Migrasi_Database_Produksi_TOKOKU", "Migrasi_Database_Produksi_TOKOKU.exe")
    migrator_zip = os.path.join(DIST_DIR, "Migrasi_Database_Produksi_TOKOKU.zip")
    mig_size = os.path.getsize(migrator_zip) / (1024 * 1024) if os.path.exists(migrator_zip) else 0.0

    license_exe = os.path.join(DIST_DIR, "TOKOKU_License_Generator.exe")
    lic_size = os.path.getsize(license_exe) / (1024 * 1024) if os.path.exists(license_exe) else 0.0

    print("\n" + "=" * 70)
    print("  SELURUH DISTRIBUSI SELESAI DIBANGUN DENGAN SUKSES!")
    print("=" * 70)
    print(f"1. Update Setup Installer: {update_exe} ({up_exe_size:.2f} MB)")
    print(f"2. Server Setup Installer: {server_exe} ({s_size:.2f} MB)")
    print(f"3. Client Setup Installer: {client_exe} ({c_size:.2f} MB)")
    print(f"4. Migrasi Database Produksi: {migrator_exe} | ZIP: {migrator_zip} ({mig_size:.2f} MB)")
    print(f"5. License Generator Tool: {license_exe} ({lic_size:.2f} MB)")
    print(f"6. Portable Update ZIP   : {update_zip} ({u_size:.2f} MB)")
    print(f"Total Waktu Proses       : {total_time:.1f} detik")
    print("Folder dist/ telah dibersihkan dan siap didistribusikan.")
    print("=" * 70 + "\n")


if __name__ == "__main__":
    main()
