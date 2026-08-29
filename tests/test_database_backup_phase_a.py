import os
import tempfile
import sqlite3
import pytest
from datetime import datetime, timedelta
from tools.backup_db import (
    compute_sha256,
    verify_backup_checksum,
    run_sqlite_backup,
    apply_retention_policy,
    list_backup_files,
    run_full_backup
)

def test_compute_and_verify_sha256():
    with tempfile.TemporaryDirectory() as tmp_dir:
        test_file = os.path.join(tmp_dir, "test_file.txt")
        with open(test_file, "w", encoding="utf-8") as f:
            f.write("TOKOKU ENTERPRISE DATABASE BACKUP TEST")

        checksum = compute_sha256(test_file)
        assert len(checksum) == 64

        sha_file = test_file + ".sha256"
        with open(sha_file, "w", encoding="utf-8") as f:
            f.write(f"{checksum}  test_file.txt\n")

        assert verify_backup_checksum(test_file, sha_file) is True

        # Tampered content
        with open(test_file, "w", encoding="utf-8") as f:
            f.write("TAMPERED CONTENT")
        assert verify_backup_checksum(test_file, sha_file) is False

def test_run_sqlite_backup_lifecycle():
    with tempfile.TemporaryDirectory() as tmp_dir:
        src_db = os.path.join(tmp_dir, "tokoku_source.db")
        backup_dir = os.path.join(tmp_dir, "backups")

        # Create dummy source DB with tables & rows
        conn = sqlite3.connect(src_db)
        conn.execute("CREATE TABLE products (id INTEGER PRIMARY KEY, name TEXT, price REAL);")
        conn.execute("INSERT INTO products VALUES (1, 'Beras 5kg', 65000.0);")
        conn.execute("INSERT INTO products VALUES (2, 'Minyak 2L', 35000.0);")
        conn.commit()
        conn.close()

        res = run_sqlite_backup(sqlite_source_path=src_db, output_dir=backup_dir)
        assert res["status"] == "SUCCESS"
        assert res["db_type"] == "sqlite"
        assert os.path.exists(res["backup_file"])
        assert os.path.exists(res["sha256_file"])
        assert "tokoku_sqlite_" in os.path.basename(res["backup_file"])

        # Verify integrity of backup database
        b_conn = sqlite3.connect(res["backup_file"])
        rows = b_conn.execute("SELECT name, price FROM products ORDER BY id;").fetchall()
        b_conn.close()
        assert len(rows) == 2
        assert rows[0][0] == "Beras 5kg"
        assert rows[1][0] == "Minyak 2L"

        # Verify sidecar checksum
        assert verify_backup_checksum(res["backup_file"], res["sha256_file"]) is True

def test_list_backup_files():
    with tempfile.TemporaryDirectory() as tmp_dir:
        backup_dir = os.path.join(tmp_dir, "backups")
        src_db = os.path.join(tmp_dir, "tokoku_source.db")

        conn = sqlite3.connect(src_db)
        conn.execute("CREATE TABLE test (id INT);")
        conn.commit()
        conn.close()

        run_sqlite_backup(sqlite_source_path=src_db, output_dir=backup_dir)
        
        backups = list_backup_files(backup_dir)
        assert len(backups) == 1
        assert backups[0]["db_type"] == "SQLite"
        assert backups[0]["has_checksum"] is True
        assert backups[0]["checksum_valid"] is True
        assert backups[0]["file_size_kb"] > 0

def test_retention_policy():
    with tempfile.TemporaryDirectory() as tmp_dir:
        backup_dir = os.path.join(tmp_dir, "backups")
        os.makedirs(backup_dir, exist_ok=True)

        # Create dummy historical backup files
        # 5 MySQL backups, 5 SQLite backups
        base_time = datetime.now() - timedelta(days=10)
        for i in range(5):
            t_str = (base_time + timedelta(days=i * 2)).strftime("%Y%m%d_%H%M%S")
            
            # MySQL file + sha
            my_f = os.path.join(backup_dir, f"tokoku_mysql_{t_str}.sql")
            with open(my_f, "w") as f:
                f.write(f"-- MySQL dump {i}")
            with open(my_f + ".sha256", "w") as f:
                f.write(f"fakehash{i}  tokoku_mysql_{t_str}.sql")

            # SQLite file + sha
            sq_f = os.path.join(backup_dir, f"tokoku_sqlite_{t_str}.db")
            with open(sq_f, "w") as f:
                f.write(f"SQLite binary {i}")
            with open(sq_f + ".sha256", "w") as f:
                f.write(f"fakehash{i}  tokoku_sqlite_{t_str}.db")

        # Total 10 backup files + 10 sha files = 20 files
        assert len(os.listdir(backup_dir)) == 20

        # Apply retention max_files=2
        ret = apply_retention_policy(backup_dir, max_files=2)
        assert ret["total_deleted"] > 0

        # Remaining backup files per type should be 2 + 2 = 4 (plus 4 sidecars = 8 files)
        remaining = list_backup_files(backup_dir)
        assert len(remaining) == 4
