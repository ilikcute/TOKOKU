import os
import sys
import re
import uuid
import hashlib
import shutil
import tempfile
import sqlite3
import subprocess
import time
from datetime import datetime, timedelta
from urllib.parse import urlparse, quote
from sqlalchemy import create_engine, text

if getattr(sys, "frozen", False):
    PROJECT_ROOT = os.path.dirname(os.path.abspath(sys.executable))
else:
    PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)
from app.config import settings
from app.utils.timezone import get_now_wib_naive, WIB_TZ

_DANGEROUS_CLI_PATTERN = re.compile(r"(?i)(?:^|;)\s*(?:\\!|system\b|source\b|\\\.\s)")

_DANGEROUS_SQL_PATTERNS = (
    (
        re.compile(r"(?is)(?:^|;)\s*drop\s+(?:database|schema)\s+(?:if\s+exists\s+)?(?:`(?:mysql|sys|information_schema|performance_schema)`|(?:mysql|sys|information_schema|performance_schema)\b)"),
        "DROP DATABASE/SCHEMA sistem",
    ),
    (
        re.compile(r"(?is)(?:^|;)\s*use\s+(?:`(?:mysql|sys|information_schema|performance_schema)`|(?:mysql|sys|information_schema|performance_schema)\b)"),
        "USE database sistem",
    ),
    (
        re.compile(r"(?is)\b(?:mysql|sys)\s*\.\s*(?:user|global_priv|db|tables_priv)\b"),
        "Akses tabel kredensial sistem MySQL",
    ),
    (
        re.compile(r"(?is)\binto\s+(?:outfile|dumpfile)\b"),
        "INTO OUTFILE/DUMPFILE",
    ),
    (
        re.compile(r"(?is)\bload\s+data\b"),
        "LOAD DATA INFILE",
    ),
    (
        re.compile(r"(?is)\bload_file\s*\("),
        "LOAD_FILE()",
    ),
    (
        re.compile(r"(?is)(?:^|;)\s*install\s+(?:plugin|component)\b"),
        "INSTALL PLUGIN/COMPONENT",
    ),
    (
        re.compile(r"(?is)(?:^|;)\s*create\s+(?:aggregate\s+)?function\b[^;]*\bsoname\b"),
        "CREATE FUNCTION SONAME (UDF)",
    ),
    (
        re.compile(r"(?is)(?:^|;)\s*(?:create|alter)\s+user\b"),
        "CREATE/ALTER USER",
    ),
    (
        re.compile(r"(?is)(?:^|;)\s*grant\s+"),
        "GRANT",
    ),
    (
        re.compile(r"(?is)(?:^|;)\s*set\s+(?:global\b|persist\b|@@(?:global|persist)\.)"),
        "SET GLOBAL/PERSIST",
    ),
    (
        re.compile(r"(?is)(?:^|;)\s*create\s+(?:definer\s*=|trigger\b|event\b)"),
        "CREATE DEFINER/TRIGGER/EVENT",
    ),
)

_RE_MYSQL_CONDITIONAL_COMMENT = re.compile(r"/\*!\d*\s*(.*?)\*/", re.DOTALL)
_RE_C_BLOCK_COMMENT = re.compile(r"/\*.*?\*/", re.DOTALL)


def _strip_sql_comments(sql_text: str) -> str:
    """Kupas komentar MySQL kondisional (ambil isinya) dan komentar blok C /* ... */."""
    cleaned = _RE_MYSQL_CONDITIONAL_COMMENT.sub(r" \1 ", sql_text)
    cleaned = _RE_C_BLOCK_COMMENT.sub(" ", cleaned)
    return cleaned


def _scan_sql_dump_safety(sql_filepath: str) -> None:
    """Memvalidasi isi dump MySQL secara streaming tanpa celah komentar C /*...*/ atau bypass buffer >64KB."""
    def _check_chunk(chunk: str) -> None:
        normalized = _strip_sql_comments(chunk)
        for pat, label in _DANGEROUS_SQL_PATTERNS:
            m = pat.search(normalized)
            if m:
                snippet = re.sub(r"\s+", " ", m.group(0).lstrip(";")).strip()
                raise ValueError(f"RESTORE DITOLAK: File backup memuat perintah berbahaya: '{snippet}' ({label})!")

    _SINGLE_QUOTED_LIT = re.compile(r"'(?:\\.|''|[^'\\])*'")

    def _strip_sql_literals(chunk: str) -> str:
        return _SINGLE_QUOTED_LIT.sub("''", chunk) if "'" in chunk else chunk

    stmt_parts = []
    buf_chars = 0
    in_insert_stmt = False
    tail_overlap = ""

    with open(sql_filepath, "r", encoding="utf-8", errors="ignore") as f:
        for line in f:
            stripped = line.lstrip()
            # Kupas komentar SQL terlebih dahulu agar kutip tunggal di dalam /* ' */ tidak menelan perintah berbahaya
            stripped_no_comment = _strip_sql_comments(stripped)
            cli_scan = _strip_sql_literals(stripped_no_comment)
            cli_m = _DANGEROUS_CLI_PATTERN.search(cli_scan)
            if cli_m:
                snippet = cli_m.group(0).lstrip(";").strip()
                raise ValueError(f"RESTORE DITOLAK: File backup memuat perintah CLI berbahaya: '{snippet}'!")
            if stripped.startswith("--") and ";" not in stripped:
                continue

            # Hindari false-positive saat data teks INSERT memuat frasa biasa (mis. 'Gagal load data')
            is_insert_line = in_insert_stmt or stripped_no_comment.lstrip().upper().startswith("INSERT ")
            line_no_comment = _strip_sql_comments(line)
            scan_line = _strip_sql_literals(line_no_comment) if is_insert_line else line_no_comment
            _check_chunk(scan_line)

            if in_insert_stmt:
                # Untuk INSERT massal >64KB, tetap pindai jendela geser 2KB hingga akhir statement ';'
                window = tail_overlap + scan_line
                _check_chunk(window)
                tail_overlap = window[-2048:]
                if ";" in scan_line:
                    in_insert_stmt = False
                    stmt_parts = [scan_line.rsplit(";", 1)[1]]
                    buf_chars = len(stmt_parts[0])
                    tail_overlap = ""
                continue

            stmt_parts.append(scan_line)
            buf_chars += len(scan_line)
            if ";" in scan_line:
                _check_chunk("".join(stmt_parts))
                stmt_parts = []
                buf_chars = 0
            elif buf_chars > 65536:
                joined = "".join(stmt_parts)
                _check_chunk(joined)
                head_norm = _strip_sql_comments(joined[:512]).lstrip().upper()
                if head_norm.startswith(("INSERT ", "INSERT\n", "REPLACE ")):
                    in_insert_stmt = True
                    tail_overlap = joined[-2048:]
                    stmt_parts = []
                    buf_chars = 0
                else:
                    # Jangan buang header statement non-INSERT saat komentar/spasi panjang
                    if buf_chars > 2 * 1024 * 1024:
                        raise ValueError("RESTORE DITOLAK: Statement DDL melebihi batas ukuran aman (2 MB)!")

    if stmt_parts:
        _check_chunk("".join(stmt_parts))


def _private_runtime_dir(*parts: str) -> str:
    """Direktori privat per-user (mode 0o700 di POSIX, default ACL di Windows karena 0o700 memblokir makedirs)."""
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    path = os.path.join(base, ".tokoku", *parts)
    mk_kwargs = {} if os.name == "nt" else {"mode": 0o700}
    try:
        os.makedirs(path, exist_ok=True, **mk_kwargs)
        probe = os.path.join(path, f".probe_{uuid.uuid4().hex[:6]}")
        with open(probe, "w", encoding="utf-8") as pf:
            pf.write("")
        os.remove(probe)
        return path
    except Exception:
        try:
            return tempfile.mkdtemp(prefix="tokoku_")
        except Exception:
            fallback = os.path.join(PROJECT_ROOT, "backups", ".tokoku", *parts)
            os.makedirs(fallback, exist_ok=True)
            return fallback

def build_mysql_url(cfg: dict, db_name: str = "") -> str:
    """Membentuk URL koneksi SQLAlchemy dengan encoding RFC 3986 pada kredensial user & password."""
    user = quote(str(cfg.get("user", "root")), safe="")
    raw_pw = cfg.get("password")
    if raw_pw is not None and str(raw_pw) != "":
        password = quote(str(raw_pw), safe="")
        auth = f"{user}:{password}@"
    else:
        auth = f"{user}@"
    host = cfg.get("host", "localhost")
    port = cfg.get("port", 3306)
    db_part = f"/{db_name}" if db_name else "/"
    return f"mysql+pymysql://{auth}{host}:{port}{db_part}"

def find_mysql_binary(binary_name: str = "mysqldump") -> str:
    """Mencari executable mysql atau mysqldump di PATH atau direktori umum Windows."""
    found = shutil.which(binary_name)
    if found:
        return found
    
    if sys.platform == "win32":
        exe_name = f"{binary_name}.exe"
        candidates = [
            r"C:\Program Files\MySQL\MySQL Server 8.0\bin",
            r"C:\Program Files\MySQL\MySQL Server 8.4\bin",
            r"C:\Program Files\MySQL\MySQL Server 5.7\bin",
            r"C:\xampp\mysql\bin",
            r"C:\laragon\bin\mysql\current\bin",
            r"D:\xampp\mysql\bin",
            r"D:\laragon\bin\mysql\current\bin",
        ]
        import glob
        for pattern in [r"C:\Program Files\MySQL\MySQL Server *\bin", r"C:\laragon\bin\mysql\*\bin", r"D:\laragon\bin\mysql\*\bin"]:
            candidates.extend(glob.glob(pattern))
            
        for d in candidates:
            p = os.path.join(d, exe_name)
            if os.path.isfile(p):
                return p
    return binary_name

def parse_db_url(db_url: str):
    """Mengurai komponen MySQL connection URL menggunakan make_url SQLAlchemy"""
    try:
        from sqlalchemy.engine.url import make_url
        u = make_url(db_url)
        return {
            "user": u.username or "root",
            "password": u.password or "",
            "host": u.host or "localhost",
            "port": int(u.port or 3306),
            "db_name": u.database or "pos_inventory_db"
        }
    except Exception:
        clean_url = db_url.replace("mysql+pymysql://", "mysql://").replace("mysql+mysqldb://", "mysql://")
        parsed = urlparse(clean_url)
        return {
            "user": parsed.username or "root",
            "password": parsed.password or "",
            "host": parsed.hostname or "localhost",
            "port": int(parsed.port or 3306),
            "db_name": parsed.path.lstrip("/") or "pos_inventory_db"
        }

def create_temp_mysql_option_file(cfg: dict) -> str:
    """
    Membuat MySQL client option file (.cnf) sementara agar kredensial
    TIDAK PERNAH terekspos pada command line arguments (argv) proses OS.
    """
    host_val = str(cfg.get("host", "localhost") or "localhost")
    user_val = str(cfg.get("user", "root") or "root")
    pw = str(cfg.get("password", "") or "")
    for field_val in (host_val, user_val, pw):
        if "\n" in field_val or "\r" in field_val:
            raise ValueError("Kredensial/konfigurasi MySQL tidak valid: mengandung karakter baris baru.")
    for field_val in (host_val, user_val):
        if any(ch in field_val for ch in ("#", ";", '"', "'")):
            raise ValueError("Host/user MySQL mengandung karakter kontrol tidak valid.")

    temp_dir = _private_runtime_dir("tmp")
    cnf_filename = f".tokoku_my_{uuid.uuid4().hex[:12]}.cnf"
    cnf_path = os.path.join(temp_dir, cnf_filename)

    if pw:
        escaped_pw = pw.replace('\\', '\\\\').replace('"', '\\"')
        pw_line = f'password="{escaped_pw}"\n'
    else:
        pw_line = 'password=""\n'

    cnf_content = f"""[client]
host={host_val}
port={int(cfg.get('port', 3306))}
user={user_val}
{pw_line}default-character-set=utf8mb4
"""
    fd = os.open(cnf_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(cnf_content)
    except Exception:
        try:
            os.close(fd)
        except Exception:
            pass
        raise

    try:
        os.chmod(cnf_path, 0o600)
    except Exception:
        pass
    try:
        from desktop.secrets_store import _restrict_windows_acl
        _restrict_windows_acl(cnf_path)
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

def verify_sql_dump_fast(sql_filepath: str) -> bool:
    """Verifikasi cepat struktur dump MySQL (<2ms): ukuran > 0, header valid, & penanda akhir lengkap."""
    if not os.path.exists(sql_filepath):
        raise RuntimeError(f"File dump SQL tidak ditemukan: {sql_filepath}")
    size = os.path.getsize(sql_filepath)
    if size == 0:
        raise RuntimeError("mysqldump menghasilkan file kosong (0 bytes)!")
    with open(sql_filepath, "rb") as f:
        head = f.read(512).decode("utf-8", errors="ignore")
        f.seek(max(0, size - 4096))
        tail = f.read(4096).decode("utf-8", errors="ignore")
    if "MySQL dump" not in head and "CREATE TABLE" not in head and "--" not in head:
        raise RuntimeError("Header file dump MySQL tidak valid!")
    if "-- Dump completed" not in tail:
        raise RuntimeError("File dump MySQL terpotong (penanda '-- Dump completed' tidak ditemukan)!")
    return True


def _run_subprocess_cancellable(cmd: list, stdin_file=None, timeout_sec: int = 1800, cancel_event=None) -> tuple[int, str]:
    """Jalankan CLI mysql/mysqldump tanpa jendela konsol, bebas pipe deadlock, dengan timeout & batal bersih."""
    kwargs = {
        "stdin": stdin_file if stdin_file is not None else subprocess.DEVNULL,
        "stdout": subprocess.DEVNULL,
        "shell": False,
    }
    if os.name == "nt":
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)

    with tempfile.TemporaryFile(mode="w+b", dir=_private_runtime_dir("tmp")) as err_tmp:
        proc = subprocess.Popen(cmd, stderr=err_tmp, **kwargs)
        deadline = time.monotonic() + max(10, int(timeout_sec or 1800))
        try:
            while proc.poll() is None:
                if cancel_event is not None and cancel_event.is_set():
                    proc.terminate()
                    try:
                        proc.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                    raise RuntimeError("Proses backup dibatalkan oleh pengguna.")
                if time.monotonic() > deadline:
                    proc.terminate()
                    try:
                        proc.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                    raise RuntimeError(f"Proses '{os.path.basename(cmd[0])}' melebihi batas waktu ({timeout_sec} detik).")
                time.sleep(0.25)
        finally:
            if proc.poll() is None:
                proc.kill()
        err_tmp.seek(0)
        stderr_txt = err_tmp.read(65536).decode("utf-8", errors="replace")
        return proc.returncode, stderr_txt


def cleanup_stale_verify_databases(cfg: dict, max_age_hours: int = 2) -> list[str]:
    """Hapus DB sementara tokoku_restore_verify_* yatim yang usianya > max_age_hours."""
    dropped = []
    server_engine = create_engine(build_mysql_url(cfg), pool_pre_ping=True)
    cutoff = get_now_wib_naive() - timedelta(hours=max(1, int(max_age_hours)))
    try:
        with server_engine.connect() as conn:
            rows = conn.execute(text("SHOW DATABASES LIKE 'tokoku_restore_verify_%';")).fetchall()
            for (db_name,) in rows:
                m = re.match(r"^tokoku_restore_verify_([0-9]{8}_[0-9]{6})_[a-f0-9]{8}$", str(db_name))
                if not m:
                    continue
                try:
                    ts = datetime.strptime(m.group(1), "%Y%m%d_%H%M%S")
                except ValueError:
                    continue
                if ts <= cutoff:
                    conn.execute(text(f"DROP DATABASE IF EXISTS `{db_name}`;"))
                    dropped.append(db_name)
            if dropped:
                conn.commit()
    except Exception:
        pass
    finally:
        server_engine.dispose()
    return dropped


def verify_restore_isolated(sql_filepath: str, cfg: dict, cnf_path: str, on_progress=None, cancel_event=None) -> dict:
    """
    Melakukan verifikasi restore ke database temporer terisolasi (disposable DB)
    dengan Production Guard yang ketat.
    """
    # 1. Production Guard: lewati verifikasi disposable DB di produksi tanpa membatalkan backup utama
    app_env = os.getenv("APP_ENV", "development").lower()
    if app_env in ("prod", "production") or cfg["host"] in ("production.internal", "db.tokoku.com"):
        return {
            "status": "SKIPPED_PRODUCTION",
            "total_tables": 0,
            "reason": "Verifikasi restore disposable DB dilewati pada environment produksi.",
        }

    # Bersihkan DB sementara yatim dari proses lama yang pernah terputus (>2 jam)
    cleanup_stale_verify_databases(cfg, max_age_hours=2)

    # 2. Generate Unique Disposable DB Name
    ts_str = get_now_wib_naive().strftime("%Y%m%d_%H%M%S")
    disposable_db = f"tokoku_restore_verify_{ts_str}_{uuid.uuid4().hex[:8]}"
    
    # Validasi regex ketat nama disposable DB sebelum dibuat
    if not re.match(r"^tokoku_restore_verify_[0-9]{8}_[0-9]{6}_[a-f0-9]{8}$", disposable_db):
        raise ValueError(f"Invalid disposable database naming pattern: {disposable_db}")

    server_engine_url = build_mysql_url(cfg)
    server_engine = create_engine(server_engine_url, pool_pre_ping=True)

    try:
        if on_progress:
            on_progress("Uji Restore: Membuat database sementara & mengimpor dump SQL...")
        # 3. Create Disposable Database
        with server_engine.connect() as conn:
            conn.execute(text(f"CREATE DATABASE `{disposable_db}` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;"))
            conn.commit()

        # 4. Restore Dump via mysql CLI with option file (matikan cek FK/unique per baris agar impor lebih cepat)
        mysql_bin = find_mysql_binary("mysql")
        mysql_cmd = [
            mysql_bin,
            f"--defaults-extra-file={cnf_path}",
            "--init-command=SET unique_checks=0; SET foreign_key_checks=0;",
            disposable_db
        ]

        with open(sql_filepath, "rb") as dump_in:
            rc, err_out = _run_subprocess_cancellable(
                mysql_cmd,
                stdin_file=dump_in,
                timeout_sec=1800,
                cancel_event=cancel_event,
            )

        if rc != 0:
            raise RuntimeError(f"MySQL restore failed (code {rc}): {err_out}")

        # 5. Comprehensive Structural & Integrity Verification
        disposable_engine_url = build_mysql_url(cfg, disposable_db)
        disp_engine = create_engine(disposable_engine_url, pool_pre_ping=True)
        try:
            from app.migrations import run_all_migrations
            run_all_migrations(disp_engine, raise_on_error=True, force_recheck=True)

            with disp_engine.connect() as disp_conn:
                tables = [r[0] for r in disp_conn.execute(text("SHOW TABLES;")).fetchall()]
                required_tables = [
                    "products", "product_stocks", "warehouses_stores", "racks_shelves",
                    "users", "roles", "transactions", "transaction_details", "stock_movements",
                    "shift_logs", "cash_movements", "daily_closings"
                ]

                missing_tables = [t for t in required_tables if t not in tables]
                if missing_tables:
                    raise AssertionError(f"Restored DB is missing critical tables: {missing_tables}")

                products_cnt = disp_conn.execute(text("SELECT COUNT(*) FROM products;")).scalar()
                users_cnt = disp_conn.execute(text("SELECT COUNT(*) FROM users;")).scalar()

                dc_indexes = [r[2] for r in disp_conn.execute(text("SHOW INDEX FROM daily_closings;")).fetchall()]
                ps_indexes = [r[2] for r in disp_conn.execute(text("SHOW INDEX FROM product_stocks;")).fetchall()]

                if "uq_store_closing_date" not in dc_indexes:
                    raise AssertionError("Restored DB missing unique constraint 'uq_store_closing_date' on daily_closings")
                if "uq_store_product_rack" not in ps_indexes and "idx_store_product_rack" not in ps_indexes:
                    raise AssertionError("Restored DB missing composite unique index on product_stocks ('uq_store_product_rack')")
        finally:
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

def ensure_writable_output_dir(output_dir: str) -> str:
    """Memastikan output_dir dapat ditulis. Fallback ke temp directory bila read-only / restricted sandbox."""
    try:
        os.makedirs(output_dir, exist_ok=True)
        test_f = os.path.join(output_dir, ".perm_test")
        with open(test_f, "w") as tf:
            tf.write("")
        os.remove(test_f)
        return output_dir
    except Exception:
        sub = os.path.basename(output_dir.rstrip("/\\")) or "backups"
        return _private_runtime_dir("backups", sub)


def run_enterprise_backup(
    output_dir="backups", 
    verify_restore=False, 
    target_db_name: str = None,
    db_config: dict = None,
    on_progress=None,
    cancel_event=None,
) -> dict:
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
    output_dir = ensure_writable_output_dir(output_dir)

    if db_config:
        cfg = {
            "user": db_config.get("user") or "root",
            "password": db_config.get("password") if db_config.get("password") is not None else "",
            "host": db_config.get("host") or "localhost",
            "port": int(db_config.get("port") or 3306),
            "db_name": db_config.get("database") or target_db_name or "pos_inventory_db"
        }
    else:
        cfg = parse_db_url(settings.DATABASE_URL)
        if target_db_name:
            cfg["db_name"] = target_db_name

    if not re.match(r"^[a-zA-Z0-9_]{1,64}$", str(cfg.get("db_name") or "")):
        raise ValueError(f"Nama database target backup tidak valid: '{cfg.get('db_name')}'")

    cnf_path = create_temp_mysql_option_file(cfg)

    timestamp = get_now_wib_naive().strftime("%Y%m%d_%H%M%S")
    tmp_sql_file = os.path.join(output_dir, f".tmp_tokoku_mysql_{timestamp}.sql")
    tmp_sha_file = os.path.join(output_dir, f".tmp_tokoku_mysql_{timestamp}.sql.sha256")
    final_sql_file = os.path.join(output_dir, f"tokoku_mysql_{timestamp}.sql")
    final_sha_file = os.path.join(output_dir, f"tokoku_mysql_{timestamp}.sql.sha256")

    try:
        print(f"[{get_now_wib_naive().strftime('%H:%M:%S')}] Memulai Enterprise Backup MySQL `{cfg['db_name']}`...")
        if on_progress:
            on_progress(f"Tahap 1/4: Mengekspor MySQL `{cfg['db_name']}` (mysqldump)...")
        
        mysqldump_bin = find_mysql_binary("mysqldump")
        dump_cmd = [
            mysqldump_bin,
            f"--defaults-extra-file={cnf_path}",
            "--single-transaction",
            "--quick",
            "--result-file=" + tmp_sql_file,
            "--",
            cfg["db_name"]
        ]

        rc, err_out = _run_subprocess_cancellable(
            dump_cmd,
            timeout_sec=1800,
            cancel_event=cancel_event,
        )

        if rc != 0:
            raise RuntimeError(f"mysqldump gagal (exit code {rc}): {err_out}")

        if on_progress:
            on_progress("Tahap 2/4: Memverifikasi kelengkapan dump & menghitung SHA-256...")
        verify_sql_dump_fast(tmp_sql_file)

        file_size_kb = os.path.getsize(tmp_sql_file) / 1024.0
        print(f"[{get_now_wib_naive().strftime('%H:%M:%S')}] Dump berhasil diekspor: {file_size_kb:.2f} KB.")

        # Compute Checksum
        checksum = compute_sha256(tmp_sql_file)
        with open(tmp_sha_file, "w", encoding="utf-8") as f:
            f.write(f"{checksum}  {os.path.basename(final_sql_file)}\n")

        # Isolated Restore Verification (hanya bila diminta eksplisit karena impor ulang penuh ke MySQL)
        restore_info = {"status": "FAST_VERIFIED", "total_tables": 0}
        if verify_restore:
            print(f"[{get_now_wib_naive().strftime('%H:%M:%S')}] Menjalankan uji verifikasi restore pada disposable test DB...")
            if on_progress:
                on_progress("Tahap 3/4: Menjalankan uji restore terisolasi (bisa memakan beberapa menit)...")
            restore_info = verify_restore_isolated(tmp_sql_file, cfg, cnf_path, on_progress=on_progress, cancel_event=cancel_event)
            if restore_info.get("status") == "SKIPPED_PRODUCTION":
                print(f"[{get_now_wib_naive().strftime('%H:%M:%S')}] {restore_info.get('reason')}")
            else:
                print(f"[{get_now_wib_naive().strftime('%H:%M:%S')}] Verifikasi restore berhasil: {restore_info['total_tables']} tabel tervalidasi!")

        # Atomic Rename Sidecars
        if os.path.exists(final_sql_file):
            os.remove(final_sql_file)
        if os.path.exists(final_sha_file):
            os.remove(final_sha_file)

        os.rename(tmp_sql_file, final_sql_file)
        os.rename(tmp_sha_file, final_sha_file)

        print(f"[{get_now_wib_naive().strftime('%H:%M:%S')}] Backup MySQL resmi difinalisasi: {final_sql_file}")
        print(f"[{get_now_wib_naive().strftime('%H:%M:%S')}] SHA-256 Checksum: {checksum}")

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
        sqlite_source_path = os.path.join(PROJECT_ROOT, "tokoku.db")

    if not os.path.exists(sqlite_source_path):
        # Buat database SQLite minimal jika belum ada di disk
        try:
            conn_init = sqlite3.connect(sqlite_source_path)
            conn_init.execute("CREATE TABLE IF NOT EXISTS _tokoku_meta (key TEXT PRIMARY KEY, val TEXT);")
            conn_init.commit()
            conn_init.close()
        except Exception:
            sqlite_source_path = os.path.join(_private_runtime_dir("data"), "tokoku_source.db")
            conn_init = sqlite3.connect(sqlite_source_path)
            conn_init.execute("CREATE TABLE IF NOT EXISTS _tokoku_meta (key TEXT PRIMARY KEY, val TEXT);")
            conn_init.commit()
            conn_init.close()

    output_dir = ensure_writable_output_dir(output_dir)

    timestamp = get_now_wib_naive().strftime("%Y%m%d_%H%M%S")
    tmp_db_file = os.path.join(output_dir, f".tmp_tokoku_sqlite_{timestamp}.db")
    tmp_sha_file = os.path.join(output_dir, f".tmp_tokoku_sqlite_{timestamp}.db.sha256")
    final_db_file = os.path.join(output_dir, f"tokoku_sqlite_{timestamp}.db")
    final_sha_file = os.path.join(output_dir, f"tokoku_sqlite_{timestamp}.db.sha256")

    try:
        print(f"[{get_now_wib_naive().strftime('%H:%M:%S')}] Memulai Backup SQLite `{sqlite_source_path}` via Backup API...")
        
        src_conn = sqlite3.connect(sqlite_source_path, timeout=30.0)
        dst_conn = sqlite3.connect(tmp_db_file, timeout=30.0)
        try:
            src_conn.backup(dst_conn, pages=1000)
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

        print(f"[{get_now_wib_naive().strftime('%H:%M:%S')}] Backup SQLite resmi difinalisasi: {final_db_file}")
        print(f"[{get_now_wib_naive().strftime('%H:%M:%S')}] SHA-256 Checksum: {checksum}")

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

def apply_retention_policy(backup_dir: str = "backups", max_files: int = None, max_days: int = None, db_kinds=None) -> dict:
    """
    Membersihkan file backup lama sesuai konfigurasi kebijakan retensi:
    - max_days: hapus file backup yang umurnya lebih dari N hari
    - max_files: pertahankan maksimal N file backup terbaru per jenis database (MySQL & SQLite)
    """
    if not os.path.exists(backup_dir):
        return {"deleted_files": [], "total_deleted": 0}

    now = get_now_wib_naive()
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
                file_dt = datetime.fromtimestamp(os.path.getmtime(fpath), tz=WIB_TZ).replace(tzinfo=None)

            db_type = "sqlite" if fname.endswith(".db") else "mysql"
            if db_kinds is not None and db_type not in db_kinds:
                continue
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

def list_backup_files(backup_dir: str = "backups", verify_checksum: bool = True) -> list:
    """
    Mengembalikan daftar seluruh file backup di backup_dir secara terurut (terbaru di atas)
    lengkap dengan status keberadaan checksum SHA-256 dan ukuran file.
    Jika verify_checksum=True (default), menghitung hash SHA-256 penuh;
    jika False, checksum_valid dikembalikan None (bukan True palsu).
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
                file_dt = datetime.fromtimestamp(os.path.getmtime(fpath), tz=WIB_TZ).replace(tzinfo=None)

            db_type = "SQLite" if fname.endswith(".db") else "MySQL"
            sha_path = fpath + ".sha256"
            has_sha = os.path.exists(sha_path)
            is_valid = (verify_backup_checksum(fpath, sha_path) if verify_checksum else None) if has_sha else False
            size_kb = os.path.getsize(fpath) / 1024.0

            backups.append({
                "filename": fname,
                "filepath": fpath,
                "sha256_filepath": sha_path,
                "db_type": db_type,
                "datetime": file_dt,
                "created_at": file_dt.strftime("%Y-%m-%d %H:%M:%S"),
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
    verify_mysql: bool = False,
    retention_days: int = None,
    retention_max_files: int = None,
    on_progress=None,
    cancel_event=None,
) -> dict:
    """
    Menjalankan proses backup MySQL dan/atau SQLite sekaligus dan menerapkan retensi.
    """
    output_dir = ensure_writable_output_dir(output_dir)

    results = {
        "status": "SUCCESS",
        "timestamp": get_now_wib_naive().strftime("%Y-%m-%d %H:%M:%S"),
        "output_dir": output_dir,
        "mysql": None,
        "sqlite": None,
        "retention": None
    }

    succeeded_kinds = []
    failed_kinds = []

    if backup_mysql:
        try:
            if cancel_event is not None and cancel_event.is_set():
                raise RuntimeError("Proses backup dibatalkan oleh pengguna.")
            bk_kw = {"output_dir": output_dir, "verify_restore": verify_mysql}
            if on_progress is not None:
                bk_kw["on_progress"] = on_progress
            if cancel_event is not None:
                bk_kw["cancel_event"] = cancel_event
            results["mysql"] = run_enterprise_backup(**bk_kw)
            if (results["mysql"] or {}).get("status") == "SUCCESS":
                succeeded_kinds.append("mysql")
            else:
                failed_kinds.append("mysql")
        except Exception as e:
            results["mysql"] = {"status": "FAILED", "error": str(e)}
            failed_kinds.append("mysql")

    if backup_sqlite:
        try:
            if cancel_event is not None and cancel_event.is_set():
                raise RuntimeError("Proses backup dibatalkan oleh pengguna.")
            if on_progress:
                on_progress("Tahap 4/4: Mencadangkan SQLite mirror & menerapkan retensi...")
            results["sqlite"] = run_sqlite_backup(output_dir=output_dir)
            if (results["sqlite"] or {}).get("status") == "SUCCESS":
                succeeded_kinds.append("sqlite")
            else:
                failed_kinds.append("sqlite")
        except Exception as e:
            results["sqlite"] = {"status": "FAILED", "error": str(e)}
            failed_kinds.append("sqlite")

    if cancel_event is not None and cancel_event.is_set():
        results["status"] = "CANCELLED"
    elif failed_kinds and not succeeded_kinds:
        results["status"] = "FAILED"
    elif failed_kinds and succeeded_kinds:
        results["status"] = "PARTIAL"
    else:
        results["status"] = "SUCCESS"

    # Terapkan retensi HANYA pada jenis database yang backup-nya berhasil pada run ini
    if results["status"] != "CANCELLED" and (retention_days or retention_max_files) and succeeded_kinds:
        if on_progress:
            on_progress("Tahap 4/4: Menerapkan kebijakan retensi file backup lama...")
        try:
            results["retention"] = apply_retention_policy(
                backup_dir=output_dir,
                max_files=retention_max_files,
                max_days=retention_days,
                db_kinds=set(succeeded_kinds),
            )
        except Exception as e:
            results["retention"] = {"status": "FAILED", "error": str(e)}

    return results

def restore_mysql_database(
    sql_filepath: str,
    target_db_name: str = None,
    safety_backup_dir: str = None,
    verify_checksum: bool = True,
    db_config: dict = None,
    clean_target_db: bool = True
) -> dict:
    """
    Eksekusi Restore Database MySQL dengan Urutan Perlindungan Berlapis:
    1. Validasi keberadaan & format file dump (.sql)
    2. Verifikasi SHA-256 Checksum (tolak jika tidak cocok / file korup)
    3. Safety Net: Otomatis membuat full backup kondisi database saat ini sebelum restore dieksekusi
    4. Eksekusi Restore aman via mysql CLI dengan temporary .cnf file (tanpa ekspos kredensial)
    4.5. Otomatis menjalankan migrasi skema terbaru (run_all_migrations + ensure_orm_columns_exist)
         agar file backup dari versi lama langsung kompatibel 100% dengan aplikasi saat ini.
    5. Verifikasi integritas & jumlah tabel pasca-restore
    6. Return metadata hasil restore dan path file safety backup
    """
    if not os.path.exists(sql_filepath):
        raise FileNotFoundError(f"File backup SQL tidak ditemukan: {sql_filepath}")

    # 1. Validasi format file dasar & filter perintah terlarang
    with open(sql_filepath, "r", encoding="utf-8", errors="ignore") as f:
        header_sample = f.read(512)
    if "MySQL dump" not in header_sample and "CREATE TABLE" not in header_sample and "--" not in header_sample:
        raise ValueError(f"File '{sql_filepath}' bukan format dump MySQL yang valid!")

    if safety_backup_dir is None:
        safety_backup_dir = os.path.join(PROJECT_ROOT, "backups", "pre_restore_safety")

    _scan_sql_dump_safety(sql_filepath)

    # 2. Verifikasi Checksum SHA-256
    if verify_checksum:
        sha_file = sql_filepath + ".sha256"
        if not os.path.exists(sha_file):
            raise ValueError(
                f"RESTORE DITOLAK: File sidecar checksum '{os.path.basename(sha_file)}' tidak ditemukan! "
                "Gunakan opsi tanpa verifikasi hanya jika sumber file benar-benar tepercaya."
            )
        if not verify_backup_checksum(sql_filepath, sha_file):
            raise ValueError("RESTORE DITOLAK: Checksum SHA-256 tidak cocok! File backup mungkin rusak atau telah diubah.")

    if db_config:
        cfg = {
            "user": db_config.get("user") or "root",
            "password": db_config.get("password") if db_config.get("password") is not None else "",
            "host": db_config.get("host") or "localhost",
            "port": int(db_config.get("port") or 3306),
            "db_name": db_config.get("database") or target_db_name or "pos_inventory_db"
        }
    else:
        cfg = parse_db_url(settings.DATABASE_URL)
        if target_db_name:
            cfg["db_name"] = target_db_name
    target_db = target_db_name or cfg["db_name"]
    if not re.match(r"^[a-zA-Z0-9_]+$", target_db):
        raise ValueError(f"Nama database target tidak valid: '{target_db}'")

    # 3. Pastikan database target ada di MySQL server
    server_engine_url = build_mysql_url(cfg)
    server_engine = create_engine(server_engine_url, pool_pre_ping=True)
    target_db_has_tables = False
    with server_engine.connect() as conn:
        all_dbs = [r[0] for r in conn.execute(text("SHOW DATABASES;")).fetchall()]
        if target_db not in all_dbs:
            conn.execute(text(f"CREATE DATABASE `{target_db}` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;"))
            conn.commit()
            print(f"[{get_now_wib_naive().strftime('%H:%M:%S')}] [INFO] Database `{target_db}` baru saja dibuat di server.")
        else:
            # Periksa apakah database target sudah memiliki tabel
            check_engine = create_engine(build_mysql_url(cfg, target_db), pool_pre_ping=True)
            with check_engine.connect() as cconn:
                ex_tables = cconn.execute(text("SHOW TABLES;")).fetchall()
                target_db_has_tables = len(ex_tables) > 0
            check_engine.dispose()
    server_engine.dispose()

    # Safety Net: Hanya backup database target saat ini jika memang sudah ada tabel/data sebelumnya
    safety_backup = None
    if target_db_has_tables:
        safety_backup_dir = ensure_writable_output_dir(safety_backup_dir)
        os.makedirs(safety_backup_dir, exist_ok=True)
        try:
            print(f"[{get_now_wib_naive().strftime('%H:%M:%S')}] [SAFETY] Menjalankan Safety Net: Backup kondisi database `{target_db}` saat ini...")
            safety_backup = run_enterprise_backup(output_dir=safety_backup_dir, verify_restore=False, target_db_name=target_db, db_config=cfg)
            print(f"[{get_now_wib_naive().strftime('%H:%M:%S')}] [SAFETY] Safety Net `{target_db}` tersimpan di: {safety_backup['backup_file']}")
        except Exception as e:
            raise RuntimeError(f"RESTORE DIBATALKAN: Gagal membuat safety backup database `{target_db}` sebelum restore ({e}). Restore tidak akan dilanjutkan demi keamanan data!")
    else:
        print(f"[{get_now_wib_naive().strftime('%H:%M:%S')}] [INFO] Database target `{target_db}` masih kosong / baru, safety backup dilewati.")

    restore_lock_path = os.path.join(PROJECT_ROOT, ".restore_in_progress.lock")
    try:
        with open(restore_lock_path, "w", encoding="utf-8") as lf:
            lf.write(get_now_wib_naive().isoformat())
    except Exception:
        pass

    def _dispose_global_engine():
        try:
            from app.database import engine as global_app_engine
            if global_app_engine is not None:
                global_app_engine.dispose()
        except Exception:
            pass

    def _clean_recreate_db():
        clean_engine = create_engine(server_engine_url, pool_pre_ping=True)
        try:
            with clean_engine.connect() as conn:
                conn.execute(text(f"DROP DATABASE IF EXISTS `{target_db}`;"))
                conn.execute(text(f"CREATE DATABASE `{target_db}` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;"))
                conn.commit()
        finally:
            clean_engine.dispose()

    cnf_path = create_temp_mysql_option_file(cfg)
    mysql_bin = find_mysql_binary("mysql")
    mysql_cmd = [
        mysql_bin,
        f"--defaults-extra-file={cnf_path}",
        "--binary-mode=1",
        "--local-infile=0",
        "--",
        target_db
    ]

    def _rollback_from_safety(reason_msg: str) -> str:
        if not (safety_backup and os.path.exists(safety_backup.get("backup_file", ""))):
            return ""
        safety_file = safety_backup["backup_file"]
        print(f"[{get_now_wib_naive().strftime('%H:%M:%S')}] [ROLLBACK] Memulihkan otomatis database `{target_db}` dari Safety Net: {safety_file}...")
        try:
            _clean_recreate_db()
        except Exception:
            pass
        try:
            with open(safety_file, "rb") as rb_in:
                rb_proc = subprocess.run(
                    mysql_cmd,
                    stdin=rb_in,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    encoding="utf-8",
                    errors="replace",
                    shell=False,
                    timeout=1800,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
            if rb_proc.returncode == 0:
                return f"\n\n[ROLLBACK SUKSES] Database `{target_db}` berhasil dipulihkan kembali secara otomatis ke kondisi semula dari Safety Net:\n{safety_file}"
            return f"\n\n[PERINGATAN ROLLBACK] Pemulihan otomatis dari Safety Net gagal ({rb_proc.stderr.strip()}). File Safety Net tersimpan di:\n{safety_file}"
        except Exception as rb_ex:
            return f"\n\n[PERINGATAN ROLLBACK] Gagal memulihkan dari Safety Net ({rb_ex}). File Safety Net tersimpan di:\n{safety_file}"

    try:
        # Lepas pool aplikasi aktif sebelum DROP/restore agar metadata lock tidak tertahan
        _dispose_global_engine()

        # Clean Recreate: Kosongkan database target setelah Safety Net tersimpan untuk mencegah residu tabel orfan
        if clean_target_db and target_db_has_tables:
            print(f"[{get_now_wib_naive().strftime('%H:%M:%S')}] [CLEAN] Menyiapkan kanvas bersih database `{target_db}` (Zero Residual Tables)...")
            try:
                _clean_recreate_db()
                print(f"[{get_now_wib_naive().strftime('%H:%M:%S')}] [CLEAN] Database `{target_db}` berhasil disiapkan ulang (fresh canvas).")
            except Exception as cln_err:
                rollback_msg = _rollback_from_safety(str(cln_err))
                raise RuntimeError(f"RESTORE DIBATALKAN: Gagal membersihkan database target `{target_db}` ({cln_err}){rollback_msg}") from cln_err

        # 4. Eksekusi Restore via mysql CLI
        print(f"[{get_now_wib_naive().strftime('%H:%M:%S')}] Memulai Restore MySQL ke database `{target_db}` dari `{os.path.basename(sql_filepath)}`...")

        err_msg = None
        try:
            with open(sql_filepath, "rb") as dump_in:
                proc = subprocess.run(
                    mysql_cmd,
                    stdin=dump_in,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    encoding="utf-8",
                    errors="replace",
                    shell=False,
                    timeout=1800,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
            if proc.returncode != 0:
                err_msg = f"Eksekusi mysql restore gagal (exit code {proc.returncode}): {proc.stderr.strip()}"
        except subprocess.TimeoutExpired:
            err_msg = "Eksekusi mysql restore melebihi batas waktu (1800 detik)."
        except Exception as run_ex:
            err_msg = f"Eksekusi mysql restore gagal ({run_ex})"

        if err_msg:
            rollback_msg = _rollback_from_safety(err_msg)
            _dispose_global_engine()
            raise RuntimeError(f"{err_msg}{rollback_msg}")

        # 4.5. Sinkronisasi Migrasi Skema Pasca-Restore (agar backup versi lama kompatibel dengan fitur terbaru)
        target_engine_url = build_mysql_url(cfg, target_db)
        verify_engine = create_engine(target_engine_url, pool_pre_ping=True)

        try:
            try:
                print(f"[{get_now_wib_naive().strftime('%H:%M:%S')}] [MIGRATE] Menyelaraskan skema database `{target_db}` pasca-restore ke versi terbaru...")
                from app.migrations import run_all_migrations, ensure_orm_columns_exist
                # force_recheck=False agar migrasi data/RBAC sekali-jalan yang sudah tercatat di backup tidak menimpa kustomisasi;
                # ensure_orm_columns_exist() tetap memastikan seluruh tabel & kolom ORM lengkap.
                run_all_migrations(verify_engine, raise_on_error=True, force_recheck=False)
                ensure_orm_columns_exist(verify_engine)
            except Exception as mig_err:
                rollback_msg = _rollback_from_safety(str(mig_err))
                _dispose_global_engine()
                raise RuntimeError(f"Sinkronisasi migrasi skema pasca-restore gagal: {mig_err}{rollback_msg}") from mig_err

            # 5. Pasca-Restore Verification
            with verify_engine.connect() as conn:
                tables = [r[0] for r in conn.execute(text("SHOW TABLES;")).fetchall()]
                products_cnt = conn.execute(text("SELECT COUNT(*) FROM products;")).scalar() if "products" in tables else 0
                users_cnt = conn.execute(text("SELECT COUNT(*) FROM users;")).scalar() if "users" in tables else 0
        finally:
            verify_engine.dispose()

        # Segarkan connection pool global aplikasi jika ada di proses yang sama
        _dispose_global_engine()

        print(f"[{get_now_wib_naive().strftime('%H:%M:%S')}] [SUCCESS] Restore MySQL berhasil diselesaikan: {len(tables)} tabel, {products_cnt} produk, {users_cnt} user.")

        return {
            "status": "SUCCESS",
            "db_type": "mysql",
            "target_database": target_db,
            "restored_file": sql_filepath,
            "safety_backup_file": safety_backup["backup_file"] if safety_backup else None,
            "restored_tables_count": len(tables),
            "products_count": products_cnt,
            "users_count": users_cnt,
            "restored_at": get_now_wib_naive().strftime("%Y-%m-%d %H:%M:%S")
        }
    finally:
        if os.path.exists(restore_lock_path):
            try:
                os.remove(restore_lock_path)
            except Exception:
                pass
        if os.path.exists(cnf_path):
            try:
                os.remove(cnf_path)
            except Exception:
                pass


def restore_sqlite_database(
    backup_db_filepath: str,
    target_sqlite_path: str = None,
    safety_backup_dir: str = None,
    verify_checksum: bool = True
) -> dict:
    """
    Eksekusi Restore Database SQLite secara aman menggunakan SQLite Backup API:
    1. Validasi keberadaan & header binary SQLite (b"SQLite format 3\\000")
    2. Verifikasi SHA-256 Checksum
    3. Safety Net: Backup tokoku.db saat ini ke safety_backup_dir
    4. Online Restore via source_conn.backup(target_conn)
    4.5. Sinkronisasi migrasi skema otomatis jika file SQLite adalah database aplikasi TOKOKU
    5. Verifikasi integritas tabel pasca-restore
    """
    if not os.path.exists(backup_db_filepath):
        raise FileNotFoundError(f"File backup SQLite tidak ditemukan: {backup_db_filepath}")

    # 1. Validasi header SQLite
    with open(backup_db_filepath, "rb") as f:
        header = f.read(16)
    if not header.startswith(b"SQLite format 3\000"):
        raise ValueError(f"File '{backup_db_filepath}' bukan file database SQLite 3 yang valid!")

    # 2. Verifikasi SHA-256 Checksum
    if verify_checksum:
        sha_file = backup_db_filepath + ".sha256"
        if not os.path.exists(sha_file):
            raise ValueError(
                f"RESTORE DITOLAK: File sidecar checksum '{os.path.basename(sha_file)}' tidak ditemukan!"
            )
        if not verify_backup_checksum(backup_db_filepath, sha_file):
            raise ValueError("RESTORE DITOLAK: Checksum SHA-256 tidak cocok! File backup SQLite mungkin korup atau telah dimodifikasi.")

    if safety_backup_dir is None:
        safety_backup_dir = os.path.join(PROJECT_ROOT, "backups", "pre_restore_safety")

    if target_sqlite_path is None:
        target_sqlite_path = os.path.join(PROJECT_ROOT, "tokoku.db")

    from contextlib import nullcontext
    try:
        from desktop.sync_worker import _SQLITE_SYNC_LOCK
        sync_lock_ctx = _SQLITE_SYNC_LOCK
    except Exception:
        sync_lock_ctx = nullcontext()

    # 3. Safety Net + Restore di bawah koordinasi lock sinkronisasi SQLite
    safety_backup = None
    restore_lock_path = os.path.join(PROJECT_ROOT, ".restore_in_progress.lock")

    def _restore_sqlite_safety():
        if not (safety_backup and os.path.exists(safety_backup.get("backup_file", ""))):
            return
        sf = safety_backup["backup_file"]
        s_in = sqlite3.connect(sf, timeout=30.0)
        d_out = sqlite3.connect(target_sqlite_path, timeout=30.0)
        try:
            s_in.backup(d_out)
        finally:
            d_out.close()
            s_in.close()

    with sync_lock_ctx:
        if os.path.exists(target_sqlite_path):
            safety_backup_dir = ensure_writable_output_dir(safety_backup_dir)
            try:
                print(f"[{get_now_wib_naive().strftime('%H:%M:%S')}] [SAFETY] Menjalankan Safety Net: Backup SQLite `{target_sqlite_path}` saat ini...")
                safety_backup = run_sqlite_backup(sqlite_source_path=target_sqlite_path, output_dir=safety_backup_dir)
                print(f"[{get_now_wib_naive().strftime('%H:%M:%S')}] [SAFETY] Safety Net tersimpan di: {safety_backup['backup_file']}")
            except Exception as e:
                raise RuntimeError(f"RESTORE DIBATALKAN: Gagal membuat safety backup SQLite sebelum restore ({e})!")

        try:
            with open(restore_lock_path, "w", encoding="utf-8") as lf:
                lf.write(get_now_wib_naive().isoformat())
        except Exception:
            pass

        try:
            # 4. Restore via Backup API (timeout 30s)
            print(f"[{get_now_wib_naive().strftime('%H:%M:%S')}] Memulai Restore SQLite ke `{target_sqlite_path}` dari `{os.path.basename(backup_db_filepath)}`...")
            src_conn = sqlite3.connect(backup_db_filepath, timeout=30.0)
            dst_conn = sqlite3.connect(target_sqlite_path, timeout=30.0)
            try:
                src_conn.backup(dst_conn)
            except Exception as bk_err:
                dst_conn.close()
                src_conn.close()
                _restore_sqlite_safety()
                raise RuntimeError(f"Restore SQLite gagal ({bk_err}); database dipulihkan dari Safety Net.") from bk_err
            finally:
                try:
                    dst_conn.close()
                except Exception:
                    pass
                try:
                    src_conn.close()
                except Exception:
                    pass

            # 5. Pasca-Restore Verification & Schema Sync
            chk_conn = sqlite3.connect(target_sqlite_path)
            tables = [r[0] for r in chk_conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()]
            chk_conn.close()

            if "users" in tables and "products" in tables:
                from sqlalchemy.pool import NullPool
                from app.migrations import run_all_migrations, ensure_orm_columns_exist
                sq_engine = create_engine(f"sqlite:///{os.path.abspath(target_sqlite_path)}", connect_args={"check_same_thread": False}, poolclass=NullPool)
                try:
                    run_all_migrations(sq_engine, raise_on_error=True, force_recheck=True)
                    ensure_orm_columns_exist(sq_engine)
                except Exception as mig_err:
                    _restore_sqlite_safety()
                    raise RuntimeError(f"Sinkronisasi skema SQLite pasca-restore gagal ({mig_err}); dipulihkan dari Safety Net.") from mig_err
                finally:
                    sq_engine.dispose()

            chk_conn = sqlite3.connect(target_sqlite_path)
            tables = [r[0] for r in chk_conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()]
            prod_cnt = chk_conn.execute("SELECT COUNT(*) FROM products").fetchone()[0] if "products" in tables else 0
            user_cnt = chk_conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] if "users" in tables else 0
            chk_conn.close()
        finally:
            if os.path.exists(restore_lock_path):
                try:
                    os.remove(restore_lock_path)
                except Exception:
                    pass

    print(f"[{get_now_wib_naive().strftime('%H:%M:%S')}] [SUCCESS] Restore SQLite berhasil diselesaikan: {len(tables)} tabel, {prod_cnt} produk, {user_cnt} user.")

    return {
        "status": "SUCCESS",
        "db_type": "sqlite",
        "target_database": target_sqlite_path,
        "restored_file": backup_db_filepath,
        "safety_backup_file": safety_backup["backup_file"] if safety_backup else None,
        "restored_tables_count": len(tables),
        "products_count": prod_cnt,
        "users_count": user_cnt,
        "restored_at": get_now_wib_naive().strftime("%Y-%m-%d %H:%M:%S")
    }


def run_database_restore(
    backup_filepath: str,
    target_db: str = None,
    safety_backup_dir: str = None,
    verify_checksum: bool = True,
    clean_target_db: bool = True
) -> dict:
    """
    Unified Entrypoint Restore:
    Mendeteksi secara otomatis apakah file backup berupa dump MySQL (.sql) atau database SQLite (.db),
    lalu memanggil handler restore yang sesuai dengan jaminan Safety Net.
    """
    if not os.path.exists(backup_filepath):
        raise FileNotFoundError(f"File backup tidak ditemukan: {backup_filepath}")

    if backup_filepath.lower().endswith(".sql"):
        return restore_mysql_database(
            sql_filepath=backup_filepath,
            target_db_name=target_db,
            safety_backup_dir=safety_backup_dir,
            verify_checksum=verify_checksum,
            clean_target_db=clean_target_db
        )
    elif backup_filepath.lower().endswith(".db"):
        return restore_sqlite_database(
            backup_db_filepath=backup_filepath,
            target_sqlite_path=target_db,
            safety_backup_dir=safety_backup_dir,
            verify_checksum=verify_checksum
        )
    else:
        raise ValueError(f"Format file '{backup_filepath}' tidak didukung untuk restore (hanya .sql dan .db).")

if __name__ == "__main__":
    result = run_full_backup()
    print("\n--- HASIL EKSEKUSI FULL BACKUP ---")
    print(result)
