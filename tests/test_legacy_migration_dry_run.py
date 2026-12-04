import pytest
from migration_tools.schema_mapper import (
    clean_str,
    clean_decimal,
    clean_int,
    parse_legacy_datetime,
    hash_legacy_password,
    normalize_unit_code,
    generate_unique_phone
)
import bcrypt

def test_schema_mapper_helpers():
    # String and Number Cleaners
    assert clean_str("  Toko Jaya  ", 5) == "Toko "
    assert clean_str(None) == ""
    assert clean_decimal("15000.50") == 15000.50
    assert clean_decimal(None, 0.0) == 0.0
    assert clean_int("42") == 42
    assert clean_int(None, 10) == 10

    # Date parser
    dt = parse_legacy_datetime("2023-05-10", "14:30:00")
    assert dt.year == 2023
    assert dt.month == 5
    assert dt.day == 10
    assert dt.hour == 14
    assert dt.minute == 30

    # Zero date fallback
    dt_zero = parse_legacy_datetime("0000-00-00 00:00:00")
    assert dt_zero is not None
    assert dt_zero.year >= 2020

    # Password hash with bcrypt
    hashed = hash_legacy_password("kasir123")
    assert hashed.startswith("$2b$")
    assert bcrypt.checkpw(b"kasir123", hashed.encode("utf-8")) is True

    # Unit Normalization
    assert normalize_unit_code("  pcs  ") == "PCS"
    assert normalize_unit_code("karton / dus") == "KARTON / DUS"
    assert normalize_unit_code(None) == "PCS"

    # Unique Phone Generator
    p1 = generate_unique_phone("081234567890", "PL01")
    assert p1 == "081234567890"

    p2 = generate_unique_phone("", "PL01")
    assert p2 == "0800-MIG-PL01"

    p3 = generate_unique_phone(None, "PL99")
    assert p3 == "0800-MIG-PL99"


def test_t_jual_detail_streaming_avoids_invalid_show_keys_order_by():
    """Regresi: SHOW KEYS tidak boleh memakai ORDER BY Seq_in_index (MySQL 1064) & sorting PK dilakukan di Python."""
    from migration_tools.migrate_runner import LegacyMigrationRunner

    executed_sql = []

    class _FakeSrcCursor:
        def execute(self, sql, params=None):
            executed_sql.append(sql)

        def fetchall(self):
            last = executed_sql[-1]
            if last.startswith("SHOW KEYS FROM t_jual_detail"):
                # Sengaja terbalik urutannya untuk menguji pengurutan Seq_in_index di Python
                return [
                    {"Column_name": "kd_brg", "Seq_in_index": 2},
                    {"Column_name": "kd_jual", "Seq_in_index": 1},
                ]
            if "OFFSET 0" in last:
                return [{"kd_jual": "J001", "kd_brg": "B001"}]
            return []

    runner = LegacyMigrationRunner(
        {"host": "localhost", "port": 3306, "user": "root", "password": "", "database": "db_mytoko"},
        None,
        is_dry_run=True,
        batch_size=1,
    )
    batches = list(runner._iter_t_jual_detail_batches(_FakeSrcCursor(), 1))

    assert len(batches) == 1
    assert batches[0][0]["kd_jual"] == "J001"
    show_keys_queries = [q for q in executed_sql if q.startswith("SHOW KEYS")]
    assert len(show_keys_queries) == 1
    assert "ORDER BY" not in show_keys_queries[0].upper()
    assert any("ORDER BY `kd_jual` ASC, `kd_brg` ASC LIMIT 1 OFFSET 0" in q for q in executed_sql)


def test_t_jual_detail_uses_ssdict_streaming_for_pymysql_connection(monkeypatch):
    """Pada koneksi PyMySQL nyata, stream t_jual_detail memakai SSDictCursor dalam 1 pass tanpa OFFSET filesort."""
    import pymysql
    from migration_tools.migrate_runner import LegacyMigrationRunner

    executed = []

    class _FakeSSCursor:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def execute(self, sql):
            executed.append(sql)
            self._batches = [
                [{"kd_jual": "J1", "kd_brg": "B1"}, {"kd_jual": "J1", "kd_brg": "B2"}],
                [{"kd_jual": "J2", "kd_brg": "B3"}],
            ]

        def fetchmany(self, size):
            assert size == 2
            return self._batches.pop(0) if self._batches else []

    class _FakeConn(pymysql.connections.Connection):
        def __init__(self):
            self.closed = False

        def cursor(self, *args):
            return _FakeSSCursor()

        def close(self):
            self.closed = True

    fake_conn = _FakeConn()
    fake_src_cur = type("C", (), {"connection": fake_conn})()
    runner = LegacyMigrationRunner(
        {"host": "localhost", "port": 3306, "user": "root", "password": "", "database": "db_mytoko"},
        None,
        is_dry_run=True,
        batch_size=2,
    )
    monkeypatch.setattr(runner, "get_source_connection", lambda cursorclass=None: fake_conn)

    batches = list(runner._iter_t_jual_detail_batches(fake_src_cur, 3))
    assert [len(b) for b in batches] == [2, 1]
    assert executed == ["SELECT * FROM t_jual_detail;"]
    assert fake_conn.closed is True


def test_migrate_runner_error_handlers_have_no_undefined_names(monkeypatch):
    """Pastikan except handler di __init__ & report_progress tidak melempar NameError/AttributeError."""
    from migration_tools.migrate_runner import LegacyMigrationRunner

    runner = LegacyMigrationRunner(
        {"database": "db_mytoko"},
        {"host": "localhost", "port": 3306, "user": "root", "password": "", "database": "pos_inventory_db"},
        is_dry_run=True,
        progress_callback=lambda pct, msg: (_ for _ in ()).throw(RuntimeError("ui closed")),
    )
    # Tidak boleh raise NameError: name 'tbl' is not defined
    runner.report_progress(10.0, "test")
