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


def test_verify_sql_dump_fast_valid_and_truncated():
    from tools.backup_db import verify_sql_dump_fast

    with tempfile.TemporaryDirectory() as tmp_dir:
        good_sql = os.path.join(tmp_dir, "good.sql")
        with open(good_sql, "w", encoding="utf-8") as f:
            f.write("-- MySQL dump 10.13\nCREATE TABLE t (id INT);\n-- Dump completed on 2026-12-09 21:00:00\n")
        assert verify_sql_dump_fast(good_sql) is True

        trunc_sql = os.path.join(tmp_dir, "trunc.sql")
        with open(trunc_sql, "w", encoding="utf-8") as f:
            f.write("-- MySQL dump 10.13\nINSERT INTO t VALUES (1);\n")
        with pytest.raises(RuntimeError, match="Dump completed"):
            verify_sql_dump_fast(trunc_sql)


def test_cleanup_stale_verify_databases_filters_age(monkeypatch):
    from tools import backup_db

    now = backup_db.get_now_wib_naive()
    stale_name = f"tokoku_restore_verify_{(now - timedelta(hours=5)).strftime('%Y%m%d_%H%M%S')}_a1b2c3d4"
    fresh_name = f"tokoku_restore_verify_{(now - timedelta(minutes=10)).strftime('%Y%m%d_%H%M%S')}_deadbeef"
    dropped = []

    class _FakeRes:
        def fetchall(self):
            return [(stale_name,), (fresh_name,), ("pos_inventory_db",)]

    class _FakeConn:
        def execute(self, stmt):
            s = str(stmt)
            if s.startswith("DROP DATABASE"):
                dropped.append(s)
            return _FakeRes()
        def commit(self):
            pass
        def __enter__(self):
            return self
        def __exit__(self, *a):
            return False

    class _FakeEngine:
        def connect(self):
            return _FakeConn()
        def dispose(self):
            pass

    monkeypatch.setattr(backup_db, "create_engine", lambda *a, **kw: _FakeEngine())
    res = backup_db.cleanup_stale_verify_databases(
        {"host": "localhost", "port": 3306, "user": "root", "password": ""}, max_age_hours=2
    )
    assert res == [stale_name]
    assert len(dropped) == 1 and stale_name in dropped[0]


def test_run_full_backup_cancel_and_progress(monkeypatch):
    import threading
    from tools import backup_db

    ev = threading.Event()
    ev.set()
    with tempfile.TemporaryDirectory() as tmp_dir:
        res = run_full_backup(output_dir=tmp_dir, backup_mysql=True, backup_sqlite=True, cancel_event=ev)
        assert res["status"] == "CANCELLED"
        assert res["retention"] is None

    stages = []
    with tempfile.TemporaryDirectory() as tmp_dir:
        src_db = os.path.join(tmp_dir, "src.db")
        c = sqlite3.connect(src_db)
        c.execute("CREATE TABLE x (id INT);")
        c.commit()
        c.close()
        monkeypatch.setattr(backup_db, "run_sqlite_backup", lambda output_dir="backups": {"status": "SUCCESS", "db_type": "sqlite"})
        res2 = run_full_backup(
            output_dir=tmp_dir,
            backup_mysql=False,
            backup_sqlite=True,
            on_progress=stages.append,
        )
        assert res2["status"] == "SUCCESS"
        assert any("SQLite" in s for s in stages)


def test_sparse_daily_stock_snapshot_and_compact_idle_rows():
    from app.database import SessionLocal
    from app.models import DailyStockBalance, Product, StockMovement, MovementTypeEnum
    from app.services.inventory_ledger_service import (
        generate_daily_stock_snapshot,
        compact_idle_daily_stock_balances,
    )
    from app.utils.timezone import get_today_wib

    db = SessionLocal()
    try:
        prod = db.query(Product).filter(Product.is_active == True).first()
        if not prod:
            pytest.skip("Produk seed tidak tersedia")

        quiet_day = get_today_wib() - timedelta(days=95)
        moved_day = get_today_wib() - timedelta(days=94)
        db.query(DailyStockBalance).filter(
            DailyStockBalance.store_id == 1,
            DailyStockBalance.balance_date.in_([quiet_day, moved_day]),
        ).delete(synchronize_session=False)
        db.commit()

        # Hari sepi tanpa mutasi -> mode sparse menulis 0 baris baru
        res_quiet = generate_daily_stock_snapshot(db, store_id=1, closing_date=quiet_day)
        db.commit()
        assert res_quiet["products_processed"] == 0
        assert db.query(DailyStockBalance).filter(
            DailyStockBalance.store_id == 1, DailyStockBalance.balance_date == quiet_day
        ).count() == 0

        # Masukkan 1 baris idle lama & 1 baris bermutasi lama -> compact hanya menghapus baris idle
        db.add(DailyStockBalance(
            store_id=1, product_id=prod.id, balance_date=quiet_day,
            opening_qty=5, total_in_qty=0, total_out_qty=0, closing_qty=5, buy_price=1000, total_cost_value=5000,
        ))
        db.add(DailyStockBalance(
            store_id=1, product_id=prod.id, balance_date=moved_day,
            opening_qty=5, purchase_qty=2, total_in_qty=2, total_out_qty=0, closing_qty=7, buy_price=1000, total_cost_value=7000,
        ))
        db.commit()

        comp = compact_idle_daily_stock_balances(db, keep_days=30, batch_size=500)
        assert comp["deleted_rows"] >= 1
        assert db.query(DailyStockBalance).filter(
            DailyStockBalance.store_id == 1, DailyStockBalance.product_id == prod.id, DailyStockBalance.balance_date == quiet_day
        ).count() == 0
        assert db.query(DailyStockBalance).filter(
            DailyStockBalance.store_id == 1, DailyStockBalance.product_id == prod.id, DailyStockBalance.balance_date == moved_day
        ).count() == 1
    finally:
        db.query(DailyStockBalance).filter(
            DailyStockBalance.store_id == 1,
            DailyStockBalance.balance_date.in_([quiet_day, moved_day]),
        ).delete(synchronize_session=False)
        db.commit()
        db.close()


def test_run_subprocess_cancellable_uses_private_runtime_tmp_when_os_temp_unusable(tmp_path, monkeypatch):
    import sys
    from tools import backup_db

    safe_tmp = tmp_path / "safe_tmp"
    safe_tmp.mkdir()
    monkeypatch.setattr(backup_db, "_private_runtime_dir", lambda *parts: str(safe_tmp))
    monkeypatch.setattr(backup_db.tempfile, "gettempdir", lambda: (_ for _ in ()).throw(FileNotFoundError("No usable temporary directory")))

    rc, err_out = backup_db._run_subprocess_cancellable(
        [sys.executable, "-c", "import sys; sys.stderr.write('ok')"]
    )
    assert rc == 0
    assert err_out == "ok"
