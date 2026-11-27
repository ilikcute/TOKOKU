import os
import tempfile
import sqlite3
import pytest
from tools.backup_db import (
    compute_sha256,
    run_sqlite_backup,
    restore_sqlite_database,
    run_database_restore
)

def test_sqlite_restore_with_safety_net():
    """
    Uji Restore SQLite Terisolasi:
    1. Buat source DB (isi data awal)
    2. Backup source DB -> backup_file
    3. Ubah target DB (isi data berbeda)
    4. Eksekusi restore dari backup_file ke target DB
    5. Pastikan data di target DB kembali ke kondisi backup_file
    6. Pastikan safety net backup terbuat di safety_backup_dir
    """
    with tempfile.TemporaryDirectory() as tmp_dir:
        src_db = os.path.join(tmp_dir, "original_tokoku.db")
        target_db = os.path.join(tmp_dir, "current_tokoku.db")
        backup_dir = os.path.join(tmp_dir, "backups")
        safety_dir = os.path.join(tmp_dir, "safety_backups")

        # 1. Source DB data
        c1 = sqlite3.connect(src_db)
        c1.execute("CREATE TABLE products (id INT, name TEXT);")
        c1.execute("INSERT INTO products VALUES (1, 'Barang Versi Backup');")
        c1.commit()
        c1.close()

        # 2. Buat backup
        bk_res = run_sqlite_backup(sqlite_source_path=src_db, output_dir=backup_dir)
        assert bk_res["status"] == "SUCCESS"

        # 3. Target DB saat ini (data yang akan ditimpa)
        c2 = sqlite3.connect(target_db)
        c2.execute("CREATE TABLE products (id INT, name TEXT);")
        c2.execute("INSERT INTO products VALUES (2, 'Barang Sebelum Restore');")
        c2.commit()
        c2.close()

        # 4. Eksekusi Restore
        res = restore_sqlite_database(
            backup_db_filepath=bk_res["backup_file"],
            target_sqlite_path=target_db,
            safety_backup_dir=safety_dir
        )

        assert res["status"] == "SUCCESS"
        assert res["db_type"] == "sqlite"
        assert res["safety_backup_file"] is not None
        assert os.path.exists(res["safety_backup_file"])

        # 5. Verifikasi target DB berisi data versi backup
        c3 = sqlite3.connect(target_db)
        rows = c3.execute("SELECT name FROM products;").fetchall()
        c3.close()
        assert len(rows) == 1
        assert rows[0][0] == "Barang Versi Backup"

def test_restore_rejects_tampered_checksum():
    """Memastikan restore menolak file yang tidak cocok checksum-nya."""
    with tempfile.TemporaryDirectory() as tmp_dir:
        src_db = os.path.join(tmp_dir, "tokoku.db")
        backup_dir = os.path.join(tmp_dir, "backups")

        c = sqlite3.connect(src_db)
        c.execute("CREATE TABLE test (id INT);")
        c.commit()
        c.close()

        bk_res = run_sqlite_backup(sqlite_source_path=src_db, output_dir=backup_dir)
        
        # Rusak checksum file
        with open(bk_res["sha256_file"], "w") as f:
            f.write("wronghash123456789  file.db\n")

        with pytest.raises(ValueError, match="RESTORE DITOLAK"):
            restore_sqlite_database(
                backup_db_filepath=bk_res["backup_file"],
                target_sqlite_path=src_db
            )

def test_restore_rejects_invalid_file_format():
    """Memastikan restore menolak file non-database."""
    with tempfile.TemporaryDirectory() as tmp_dir:
        fake_file = os.path.join(tmp_dir, "fake.db")
        with open(fake_file, "w") as f:
            f.write("Bukan SQLite")

        with pytest.raises(ValueError, match="bukan file database SQLite"):
            restore_sqlite_database(
                backup_db_filepath=fake_file,
                verify_checksum=False
            )


def test_run_database_restore_clean_target_db_parameter(monkeypatch):
    """Memastikan parameter clean_target_db diteruskan dengan benar ke restore handler."""
    calls = []
    def mock_restore_mysql(sql_filepath, target_db_name=None, safety_backup_dir=None, verify_checksum=True, clean_target_db=True):
        calls.append({
            "sql_filepath": sql_filepath,
            "target_db_name": target_db_name,
            "clean_target_db": clean_target_db
        })
        return {"status": "SUCCESS", "db_type": "mysql"}

    with tempfile.NamedTemporaryFile(suffix=".sql", delete=False) as f:
        f.write(b"-- MySQL dump\n")
        dummy_sql = f.name

    try:
        from tools import backup_db
        monkeypatch.setattr(backup_db, "restore_mysql_database", mock_restore_mysql)

        # Call with clean_target_db=True
        run_database_restore(dummy_sql, target_db="test_db", clean_target_db=True)
        assert len(calls) == 1
        assert calls[0]["clean_target_db"] is True

        # Call with clean_target_db=False
        run_database_restore(dummy_sql, target_db="test_db", clean_target_db=False)
        assert len(calls) == 2
        assert calls[1]["clean_target_db"] is False
    finally:
        if os.path.exists(dummy_sql):
            os.remove(dummy_sql)


def test_integrity_checker_handles_none_sum_without_crash():
    """DB-06: Pastikan run_checks tidak crash int(None) saat SUM(...) mengembalikan NULL."""
    from unittest.mock import MagicMock
    from tools.integrity_checker import run_checks

    cur = MagicMock()
    cur.fetchone.side_effect = [
        (0, 0),                    # INV-01
        (0, 0, 0, None, None),     # INV-02 (NULL ketika 0 mismatch)
        (0,),                      # INV-03
        (0,),                      # INV-04
        (0,),                      # INV-05
        (0,),                      # INV-06
        (0,),                      # INV-07
    ]
    checks, overall = run_checks(cur, prev_ts=None)
    assert overall == "OK"
    inv02 = next(c for c in checks if c["code"] == "INV-02")
    assert inv02["header_lebih_kecil"] == 0 and inv02["header_lebih_besar"] == 0


def test_restore_mysql_triggers_safety_rollback_on_subprocess_error(tmp_path, monkeypatch):
    """DB-07: Error saat membaca/menjalankan dump pasca DROP DATABASE tetap harus memicu rollback Safety Net."""
    import subprocess
    from unittest.mock import MagicMock
    from tools import backup_db

    sql_dump = tmp_path / "dump_latin1.sql"
    sql_dump.write_bytes(b"-- MySQL dump\nCREATE TABLE t(a TEXT);\nINSERT INTO t VALUES('\xff');\n")
    safety_sql = tmp_path / "safety.sql"
    safety_sql.write_bytes(b"-- MySQL dump safety\nCREATE TABLE safe_tbl(id INT);\n")

    fake_conn = MagicMock()
    fake_conn.__enter__.return_value = fake_conn
    fake_conn.execute.return_value.fetchall.side_effect = [[("tokoku_test",)], [("t",)]]
    fake_engine = MagicMock()
    fake_engine.connect.return_value = fake_conn

    monkeypatch.setattr(backup_db, "create_engine", lambda *a, **kw: fake_engine)
    monkeypatch.setattr(backup_db, "find_mysql_binary", lambda *a: "mysql")
    monkeypatch.setattr(backup_db, "run_enterprise_backup", lambda **kw: {"backup_file": str(safety_sql)})
    monkeypatch.setattr(backup_db, "create_temp_mysql_option_file", lambda cfg: str(tmp_path / "opt.cnf"))

    sub_calls = []
    def fake_run(cmd, **kw):
        sub_calls.append(kw)
        if len(sub_calls) == 1:
            raise OSError("Simulated dump failure after DROP")
        return MagicMock(returncode=0, stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run)

    with pytest.raises(RuntimeError, match="ROLLBACK SUKSES"):
        backup_db.restore_mysql_database(
            sql_filepath=str(sql_dump),
            target_db_name="tokoku_test",
            safety_backup_dir=str(tmp_path / "safety"),
            verify_checksum=False,
        )
    assert len(sub_calls) == 2


