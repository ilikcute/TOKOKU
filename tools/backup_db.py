import os
import sys
import re
import uuid
import hashlib
import tempfile
import sqlite3
import subprocess
from datetime import datetime
from urllib.parse import urlparse
from sqlalchemy import create_engine, text

# Add parent directory to sys.path for app config access
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
from app.config import settings

def parse_db_url(db_url: str):
    """Mengurai komponen MySQL connection URL"""
    clean_url = db_url.replace("mysql+pymysql://", "mysql://").replace("mysql+mysqldb://", "mysql://")
    parsed = urlparse(clean_url)
    user = parsed.username or "root"
    password = parsed.password or ""
    host = parsed.hostname or "localhost"
    port = parsed.port or 3306
    db_name = parsed.path.lstrip("/") or "pos_inventory_db"
    return {
        "user": user,
        "password": password,
        "host": host,
        "port": port,
        "db_name": db_name
    }

def create_temp_mysql_option_file(cfg: dict) -> str:
    """
    Membuat MySQL client option file (.cnf) sementara agar kredensial
    TIDAK PERNAH terekspos pada command line arguments (argv) proses OS.
    """
    temp_dir = tempfile.gettempdir()
    cnf_filename = f".tokoku_my_{uuid.uuid4().hex[:12]}.cnf"
    cnf_path = os.path.join(temp_dir, cnf_filename)

    cnf_content = f"""[client]
host={cfg['host']}
port={cfg['port']}
user={cfg['user']}
password="{cfg['password']}"
default-character-set=utf8mb4
"""
    with open(cnf_path, "w", encoding="utf-8") as f:
        f.write(cnf_content)

    try:
        os.chmod(cnf_path, 0o600)
    except Exception:
        pass

    return cnf_path

def compute_sha256(filepath: str) -> str:
    """Menghitung SHA-256 checksum dari file backup"""
    sha256_hash = hashlib.sha256()
    with open(filepath, "rb") as f:
        for byte_block in iter(lambda: f.read(65536), b""):
            sha256_hash.update(byte_block)
    return sha256_hash.hexdigest()

def verify_backup_checksum(filepath: str, sha256_filepath: str = None) -> bool:
    """
    Memeriksa integritas file backup terhadap file .sha256 pendampingnya.
    Mengembalikan True jika cocok, False jika file tidak ada / korup / checksum beda.
    """
    if not os.path.exists(filepath):
        return False
    if sha256_filepath is None:
        sha256_filepath = filepath + ".sha256"
    if not os.path.exists(sha256_filepath):
        return False

    try:
        with open(sha256_filepath, "r", encoding="utf-8") as f:
            content = f.read().strip()
        expected_sha = content.split()[0]
        actual_sha = compute_sha256(filepath)
        return expected_sha.lower() == actual_sha.lower()
    except Exception:
        return False

def verify_restore_isolated(sql_filepath: str, cfg: dict, cnf_path: str) -> dict:
    """
    Melakukan verifikasi restore ke database temporer terisolasi (disposable DB)
    dengan Production Guard yang ketat.
    """
    # 1. Production Guard (Fail-Closed)
    app_env = os.getenv("APP_ENV", "development").lower()
    if app_env in ("prod", "production"):
        raise RuntimeError("RESTORE VERIFICATION ABORTED: Cannot run disposable restore in production environment!")

    if cfg["host"] in ("production.internal", "db.tokoku.com"):
        raise RuntimeError("RESTORE VERIFICATION ABORTED: Target DB Host is marked as production!")

    # 2. Generate Unique Disposable DB Name
    ts_str = datetime.now().strftime("%Y%m%d_%H%M%S")
    disposable_db = f"tokoku_restore_verify_{ts_str}_{uuid.uuid4().hex[:8]}"
    
    # Validasi regex ketat nama disposable DB sebelum dibuat
    if not re.match(r"^tokoku_restore_verify_[0-9]{8}_[0-9]{6}_[a-f0-9]{8}$", disposable_db):
        raise ValueError(f"Invalid disposable database naming pattern: {disposable_db}")

    server_engine_url = f"mysql+pymysql://{cfg['user']}:{cfg['password']}@{cfg['host']}:{cfg['port']}/"
    server_engine = create_engine(server_engine_url, pool_pre_ping=True)

    try:
        # 3. Create Disposable Database
        with server_engine.connect() as conn:
            conn.execute(text(f"CREATE DATABASE `{disposable_db}` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;"))
            conn.commit()

        # 4. Restore Dump via mysql CLI with option file
        mysql_cmd = [
            "mysql",
            f"--defaults-extra-file={cnf_path}",
            disposable_db
        ]

        with open(sql_filepath, "r", encoding="utf-8") as dump_in:
            proc = subprocess.run(
                mysql_cmd,
                stdin=dump_in,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                shell=False
            )

        if proc.returncode != 0:
            raise RuntimeError(f"MySQL restore failed (code {proc.returncode}): {proc.stderr}")

        # 5. Comprehensive Structural & Integrity Verification
        disposable_engine_url = f"mysql+pymysql://{cfg['user']}:{cfg['password']}@{cfg['host']}:{cfg['port']}/{disposable_db}"
        disp_engine = create_engine(disposable_engine_url, pool_pre_ping=True)

        with disp_engine.connect() as disp_conn:
            # Check Table Count
            tables = [r[0] for r in disp_conn.execute(text("SHOW TABLES;")).fetchall()]
            required_tables = [
                "products", "product_stocks", "warehouses_stores", "racks_shelves",
                "users", "roles", "transactions", "transaction_details", "stock_movements",
                "shift_logs", "cash_movements", "daily_closings"
            ]

            missing_tables = [t for t in required_tables if t not in tables]
            if missing_tables:
                raise AssertionError(f"Restored DB is missing critical tables: {missing_tables}")

            # Verify Row Count Sanity
            products_cnt = disp_conn.execute(text("SELECT COUNT(*) FROM products;")).scalar()
            users_cnt = disp_conn.execute(text("SELECT COUNT(*) FROM users;")).scalar()

            # Verify Constraints (Unique Constraint & Composite Index)
            dc_indexes = [r[2] for r in disp_conn.execute(text("SHOW INDEX FROM daily_closings;")).fetchall()]
            ps_indexes = [r[2] for r in disp_conn.execute(text("SHOW INDEX FROM product_stocks;")).fetchall()]

            if "uq_store_closing_date" not in dc_indexes:
                raise AssertionError("Restored DB missing unique constraint 'uq_store_closing_date' on daily_closings")
            if "uq_store_product_rack" not in ps_indexes and "idx_store_product_rack" not in ps_indexes:
                raise AssertionError("Restored DB missing composite unique index on product_stocks ('uq_store_product_rack')")

        disp_engine.dispose()

        return {
            "disposable_db": disposable_db,
            "status": "VERIFIED_SUCCESS",
            "total_tables": len(tables),
            "products_count": products_cnt,
            "users_count": users_cnt
        }

    finally:
        # 6. Drop Disposable Test Database Cleanly
        try:
            if re.match(r"^tokoku_restore_verify_[0-9]{8}_[0-9]{6}_[a-f0-9]{8}$", disposable_db):
                with server_engine.connect() as conn:
                    conn.execute(text(f"DROP DATABASE IF EXISTS `{disposable_db}`;"))
                    conn.commit()
        except Exception as drop_err:
            print(f"[Warning] Failed to drop disposable test db `{disposable_db}`: {drop_err}")
        server_engine.dispose()

def run_enterprise_backup(output_dir="backups", verify_restore=True) -> dict:
    """
    Eksekusi Enterprise Database Backup Lifecycle untuk MySQL:
    1. Kredensial aman via temporary option file (.cnf)
    2. mysqldump --single-transaction --quick --routines --triggers
    3. Ekspor ke .tmp_tokoku_mysql_YYYYMMDD_HHMMSS.sql
    4. Hitung SHA-256 sidecar
    5. Atomic rename ke final tokoku_mysql_YYYYMMDD_HHMMSS.sql & .sql.sha256
    6. Isolated disposable restore test (jika verify_restore=True)
    7. Secure cleanup temporary option file
    """
    if not os.path.exists(output_dir):
        os.makedirs(output_dir, exist_ok=True)

    cfg = parse_db_url(settings.DATABASE_URL)
    cnf_path = create_temp_mysql_option_file(cfg)

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    tmp_sql_file = os.path.join(output_dir, f".tmp_tokoku_mysql_{timestamp}.sql")
    tmp_sha_file = os.path.join(output_dir, f".tmp_tokoku_mysql_{timestamp}.sql.sha256")
    final_sql_file = os.path.join(output_dir, f"tokoku_mysql_{timestamp}.sql")
    final_sha_file = os.path.join(output_dir, f"tokoku_mysql_{timestamp}.sql.sha256")

    try:
        print(f"[{datetime.now().strftime('%H:%M:%S')}] Memulai Enterprise Backup MySQL `{cfg['db_name']}`...")
        
        dump_cmd = [
            "mysqldump",
            f"--defaults-extra-file={cnf_path}",
            "--single-transaction",
            "--quick",
            "--routines",
            "--triggers",
            "--result-file=" + tmp_sql_file,
            cfg["db_name"]
        ]

        proc = subprocess.run(
            dump_cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            shell=False
        )

        if proc.returncode != 0:
            raise RuntimeError(f"mysqldump gagal (exit code {proc.returncode}): {proc.stderr}")

        if not os.path.exists(tmp_sql_file) or os.path.getsize(tmp_sql_file) == 0:
            raise RuntimeError("mysqldump menghasilkan file kosong (0 bytes)!")

        file_size_kb = os.path.getsize(tmp_sql_file) / 1024.0
        print(f"[{datetime.now().strftime('%H:%M:%S')}] Dump berhasil diekspor: {file_size_kb:.2f} KB.")

        # Compute Checksum
        checksum = compute_sha256(tmp_sql_file)
        with open(tmp_sha_file, "w", encoding="utf-8") as f:
            f.write(f"{checksum}  {os.path.basename(final_sql_file)}\n")

        # Isolated Restore Verification
        restore_info = None
        if verify_restore:
            print(f"[{datetime.now().strftime('%H:%M:%S')}] Menjalankan uji verifikasi restore pada disposable test DB...")
            restore_info = verify_restore_isolated(tmp_sql_file, cfg, cnf_path)
            print(f"[{datetime.now().strftime('%H:%M:%S')}] Verifikasi restore berhasil: {restore_info['total_tables']} tabel tervalidasi!")

        # Atomic Rename Sidecars
        if os.path.exists(final_sql_file):
            os.remove(final_sql_file)
        if os.path.exists(final_sha_file):
            os.remove(final_sha_file)

        os.rename(tmp_sql_file, final_sql_file)
        os.rename(tmp_sha_file, final_sha_file)

        print(f"[{datetime.now().strftime('%H:%M:%S')}] Backup MySQL resmi difinalisasi: {final_sql_file}")
        print(f"[{datetime.now().strftime('%H:%M:%S')}] SHA-256 Checksum: {checksum}")

        return {
            "status": "SUCCESS",
            "db_type": "mysql",
            "backup_file": final_sql_file,
            "sha256_file": final_sha_file,
            "checksum": checksum,
            "file_size_kb": file_size_kb,
            "timestamp": timestamp,
            "restore_verification": restore_info
        }

    finally:
        # Secure Cleanup Temporary Option File
        if os.path.exists(cnf_path):
            try:
                os.remove(cnf_path)
            except Exception:
                pass

        # Cleanup dangling .tmp files if failed
        if os.path.exists(tmp_sql_file):
            try:
                os.remove(tmp_sql_file)
            except Exception:
                pass
        if os.path.exists(tmp_sha_file):
            try:
                os.remove(tmp_sha_file)
            except Exception:
                pass

# Alias for consistent naming
run_mysql_backup = run_enterprise_backup

def run_sqlite_backup(sqlite_source_path: str = None, output_dir: str = "backups") -> dict:
    """
    Eksekusi SQLite Database Backup yang aman menggunakan official sqlite3.Connection.backup() API:
    1. Menjamin konsistensi database meski ada transaksi aktif/lock pada tokoku.db
    2. Ekspor ke file temporary .tmp_tokoku_sqlite_YYYYMMDD_HHMMSS.db
    3. Hitung SHA-256 sidecar
    4. Atomic rename ke final tokoku_sqlite_YYYYMMDD_HHMMSS.db & .db.sha256
    """
    if sqlite_source_path is None:
        sqlite_source_path = os.path.abspath("tokoku.db")

    if not os.path.exists(sqlite_source_path):
        # Buat database SQLite minimal jika belum ada di disk
        conn_init = sqlite3.connect(sqlite_source_path)
        conn_init.execute("CREATE TABLE IF NOT EXISTS _tokoku_meta (key TEXT PRIMARY KEY, val TEXT);")
        conn_init.commit()
        conn_init.close()

    if not os.path.exists(output_dir):
        os.makedirs(output_dir, exist_ok=True)

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    tmp_db_file = os.path.join(output_dir, f".tmp_tokoku_sqlite_{timestamp}.db")
    tmp_sha_file = os.path.join(output_dir, f".tmp_tokoku_sqlite_{timestamp}.db.sha256")
    final_db_file = os.path.join(output_dir, f"tokoku_sqlite_{timestamp}.db")
    final_sha_file = os.path.join(output_dir, f"tokoku_sqlite_{timestamp}.db.sha256")

    try:
        print(f"[{datetime.now().strftime('%H:%M:%S')}] Memulai Backup SQLite `{sqlite_source_path}` via Backup API...")
        
        src_conn = sqlite3.connect(sqlite_source_path)
        dst_conn = sqlite3.connect(tmp_db_file)
        try:
            src_conn.backup(dst_conn)
        finally:
            dst_conn.close()
            src_conn.close()

        if not os.path.exists(tmp_db_file) or os.path.getsize(tmp_db_file) == 0:
            raise RuntimeError("SQLite backup menghasilkan file kosong (0 bytes)!")

        file_size_kb = os.path.getsize(tmp_db_file) / 1024.0

        # Compute Checksum
        checksum = compute_sha256(tmp_db_file)
        with open(tmp_sha_file, "w", encoding="utf-8") as f:
            f.write(f"{checksum}  {os.path.basename(final_db_file)}\n")

        # Atomic Rename
        if os.path.exists(final_db_file):
            os.remove(final_db_file)
        if os.path.exists(final_sha_file):
            os.remove(final_sha_file)

        os.rename(tmp_db_file, final_db_file)
        os.rename(tmp_sha_file, final_sha_file)

        print(f"[{datetime.now().strftime('%H:%M:%S')}] Backup SQLite resmi difinalisasi: {final_db_file}")
        print(f"[{datetime.now().strftime('%H:%M:%S')}] SHA-256 Checksum: {checksum}")

        return {
            "status": "SUCCESS",
            "db_type": "sqlite",
            "backup_file": final_db_file,
            "sha256_file": final_sha_file,
            "checksum": checksum,
            "file_size_kb": file_size_kb,
            "timestamp": timestamp
        }
    finally:
        if os.path.exists(tmp_db_file):
            try:
                os.remove(tmp_db_file)
            except Exception:
                pass
        if os.path.exists(tmp_sha_file):
            try:
                os.remove(tmp_sha_file)
            except Exception:
                pass

def apply_retention_policy(backup_dir: str = "backups", max_files: int = None, max_days: int = None) -> dict:
    """
    Membersihkan file backup lama sesuai konfigurasi kebijakan retensi:
    - max_days: hapus file backup yang umurnya lebih dari N hari
    - max_files: pertahankan maksimal N file backup terbaru per jenis database (MySQL & SQLite)
    """
    if not os.path.exists(backup_dir):
        return {"deleted_files": [], "total_deleted": 0}

    now = datetime.now()
    deleted_files = []

    backup_entries = []
    for fname in os.listdir(backup_dir):
        fpath = os.path.join(backup_dir, fname)
        if not os.path.isfile(fpath):
            continue

        if fname.startswith(".tmp") or fname.endswith(".sha256"):
            continue

        m = re.match(r"^tokoku_(mysql_|sqlite_)?(\d{8}_\d{6})\.(sql|db)$", fname)
        if m:
            ts_str = m.group(2)
            try:
                file_dt = datetime.strptime(ts_str, "%Y%m%d_%H%M%S")
            except ValueError:
                file_dt = datetime.fromtimestamp(os.path.getmtime(fpath))

            db_type = "sqlite" if fname.endswith(".db") else "mysql"
            backup_entries.append({
                "filename": fname,
                "filepath": fpath,
                "sha256_path": fpath + ".sha256",
                "datetime": file_dt,
                "db_type": db_type
            })

    to_delete = set()

    # 1. Evaluasi max_days
    if max_days and max_days > 0:
        for entry in backup_entries:
            age_days = (now - entry["datetime"]).total_seconds() / 86400.0
            if age_days > max_days:
                to_delete.add(entry["filepath"])
                if os.path.exists(entry["sha256_path"]):
                    to_delete.add(entry["sha256_path"])

    # 2. Evaluasi max_files (per jenis database)
    if max_files and max_files > 0:
        for db_kind in ("mysql", "sqlite"):
            kind_entries = [e for e in backup_entries if e["db_type"] == db_kind and e["filepath"] not in to_delete]
            kind_entries.sort(key=lambda x: x["datetime"], reverse=True)
            if len(kind_entries) > max_files:
                for overflow_entry in kind_entries[max_files:]:
                    to_delete.add(overflow_entry["filepath"])
                    if os.path.exists(overflow_entry["sha256_path"]):
                        to_delete.add(overflow_entry["sha256_path"])

    # Eksekusi penghapusan
    for del_path in to_delete:
        try:
            if os.path.exists(del_path):
                os.remove(del_path)
                deleted_files.append(os.path.basename(del_path))
        except Exception as e:
            print(f"[Warning] Gagal menghapus file retensi {del_path}: {e}")

    return {
        "deleted_files": deleted_files,
        "total_deleted": len(deleted_files)
    }

def list_backup_files(backup_dir: str = "backups") -> list:
    """
    Mengembalikan daftar seluruh file backup di backup_dir secara terurut (terbaru di atas)
    lengkap dengan status validasi checksum SHA-256 dan ukuran file.
    """
    if not os.path.exists(backup_dir):
        return []

    backups = []
    for fname in os.listdir(backup_dir):
        fpath = os.path.join(backup_dir, fname)
        if not os.path.isfile(fpath) or fname.startswith(".tmp") or fname.endswith(".sha256"):
            continue

        m = re.match(r"^tokoku_(mysql_|sqlite_)?(\d{8}_\d{6})\.(sql|db)$", fname)
        if m:
            ts_str = m.group(2)
            try:
                file_dt = datetime.strptime(ts_str, "%Y%m%d_%H%M%S")
            except ValueError:
                file_dt = datetime.fromtimestamp(os.path.getmtime(fpath))

            db_type = "SQLite" if fname.endswith(".db") else "MySQL"
            sha_path = fpath + ".sha256"
            has_sha = os.path.exists(sha_path)
            is_valid = verify_backup_checksum(fpath, sha_path) if has_sha else False
            size_kb = os.path.getsize(fpath) / 1024.0

            backups.append({
                "filename": fname,
                "filepath": fpath,
                "sha256_filepath": sha_path,
                "db_type": db_type,
                "datetime": file_dt,
                "created_at_str": file_dt.strftime("%Y-%m-%d %H:%M:%S"),
                "file_size_kb": round(size_kb, 2),
                "has_checksum": has_sha,
                "checksum_valid": is_valid
            })

    backups.sort(key=lambda x: x["datetime"], reverse=True)
    return backups

def run_full_backup(
    output_dir: str = "backups",
    backup_mysql: bool = True,
    backup_sqlite: bool = True,
    verify_mysql: bool = True,
    retention_days: int = None,
    retention_max_files: int = None
) -> dict:
    """
    Menjalankan proses backup MySQL dan/atau SQLite sekaligus dan menerapkan retensi.
    """
    if not os.path.exists(output_dir):
        os.makedirs(output_dir, exist_ok=True)

    results = {
        "status": "SUCCESS",
        "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "output_dir": output_dir,
        "mysql": None,
        "sqlite": None,
        "retention": None
    }

    if backup_mysql:
        try:
            results["mysql"] = run_enterprise_backup(output_dir=output_dir, verify_restore=verify_mysql)
        except Exception as e:
            results["mysql"] = {"status": "FAILED", "error": str(e)}
            results["status"] = "PARTIAL" if results["status"] == "SUCCESS" else "FAILED"

    if backup_sqlite:
        try:
            results["sqlite"] = run_sqlite_backup(output_dir=output_dir)
        except Exception as e:
            results["sqlite"] = {"status": "FAILED", "error": str(e)}
            results["status"] = "PARTIAL" if results["status"] == "SUCCESS" else "FAILED"

    if retention_days or retention_max_files:
        try:
            results["retention"] = apply_retention_policy(
                backup_dir=output_dir,
                max_files=retention_max_files,
                max_days=retention_days
            )
        except Exception as e:
            results["retention"] = {"status": "FAILED", "error": str(e)}

    return results

if __name__ == "__main__":
    result = run_full_backup()
    print("\n--- HASIL EKSEKUSI FULL BACKUP ---")
    print(result)
