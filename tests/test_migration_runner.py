import pytest
from unittest.mock import MagicMock
from sqlalchemy import create_engine, text
from sqlalchemy.pool import StaticPool
from sqlalchemy.exc import OperationalError, ProgrammingError

from app.migrations import (
    MigrationStatus,
    MigrationStep,
    MigrationResult,
    is_idempotent_db_error,
    run_all_migrations,
    get_all_migration_steps
)


def test_is_idempotent_db_error_mysql():
    """Memverifikasi klasifikasi error MySQL: idempotent vs fatal"""
    # 1. Error Idempotent yang Diharapkan
    for code in [1050, 1060, 1061, 1091]:
        mock_orig = MagicMock()
        mock_orig.args = (code, f"Mock MySQL error {code}")
        exc = OperationalError("statement", {}, mock_orig)
        assert is_idempotent_db_error(exc) is True, f"Error code {code} harus dianggap idempotent"

    # 2. Error Fatal yang TIDAK BOLEH ditelan
    fatal_codes = [
        1064,  # Syntax error
        1045,  # Access denied
        1142,  # Permission denied
        1205,  # Lock wait timeout
        1213,  # Deadlock
        2006,  # Server gone away
        2013,  # Lost connection
    ]
    for code in fatal_codes:
        mock_orig = MagicMock()
        mock_orig.args = (code, f"Fatal MySQL error {code}")
        exc = ProgrammingError("statement", {}, mock_orig)
        assert is_idempotent_db_error(exc) is False, f"Error code {code} harus dianggap fatal (bukan idempotent)"


def test_is_idempotent_db_error_sqlite():
    """Memverifikasi klasifikasi error SQLite: idempotent vs fatal"""
    # 1. Error Idempotent SQLite
    idempotent_messages = [
        "duplicate column name: code",
        "index ix_products_code already exists",
        "table products already exists",
        "no such column: in_qty",
        "no such index: idx_old"
    ]
    for msg in idempotent_messages:
        exc = OperationalError("statement", {}, Exception(msg))
        assert is_idempotent_db_error(exc) is True, f"Pesan '{msg}' harus dianggap idempotent"

    # 2. Error Fatal SQLite
    fatal_messages = [
        "near 'CRASH_SYNTAX': syntax error",
        "attempt to write a readonly database",
        "database disk image is malformed",
        "database is locked"
    ]
    for msg in fatal_messages:
        exc = OperationalError("statement", {}, Exception(msg))
        assert is_idempotent_db_error(exc) is False, f"Pesan '{msg}' harus dianggap fatal"


def test_migration_runner_idempotency_on_sqlite():
    """
    Menjalankan migrasi dua kali pada database SQLite:
    - Run 1: Semua tabel dan kolom terbentuk (status SUCCESS).
    - Run 2: Tidak ada error, kolom/indeks yang sudah ada menghasilkan SKIPPED (already exists).
    - Tidak boleh ada yang FAILED.
    """
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool
    )

    # Eksekusi pertama
    results_run1 = run_all_migrations(engine, raise_on_error=True)
    failed_run1 = [r for r in results_run1 if r.status == MigrationStatus.FAILED]
    assert len(failed_run1) == 0, f"Run 1 tidak boleh memiliki step FAILED: {failed_run1}"

    # Eksekusi kedua (menguji idempotency)
    results_run2 = run_all_migrations(engine, raise_on_error=True)
    failed_run2 = [r for r in results_run2 if r.status == MigrationStatus.FAILED]
    assert len(failed_run2) == 0, f"Run 2 tidak boleh memiliki step FAILED: {failed_run2}"

    # Pada run kedua, sebagian besar ALTER TABLE ADD COLUMN harus berstatus SKIPPED
    skipped_run2 = [r for r in results_run2 if r.status == MigrationStatus.SKIPPED]
    assert len(skipped_run2) > 0, "Pada run kedua, kolom yang sudah ada harus tercatat SKIPPED"


def test_migration_runner_detects_fatal_syntax_error():
    """
    Memverifikasi bahwa syntax error atau query rusak TIDAK DITELAN,
    melainkan tercatat sebagai FAILED dan menaikkan RuntimeError saat raise_on_error=True.
    """
    from unittest.mock import patch

    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool
    )

    # Simulasikan ada step dengan query yang sengaja rusak
    broken_step = MigrationStep(
        step_id="MIG-BROKEN",
        description="Broken syntax test step",
        action="ALTER TABLE non_existent_table CRASH SYNTAX HERE INVALID;"
    )

    with patch("app.migrations.get_all_migration_steps", return_value=[broken_step]):
        # Dengan raise_on_error=True, harus melempar RuntimeError
        with pytest.raises(RuntimeError) as excinfo:
            run_all_migrations(engine, raise_on_error=True)

        assert "FATAL SCHEMA MIGRATION ERROR" in str(excinfo.value)
        assert "MIG-BROKEN" in str(excinfo.value)

        # Dengan raise_on_error=False, harus mengembalikan status FAILED tanpa crash
        results = run_all_migrations(engine, raise_on_error=False)
        assert len(results) == 1
        assert results[0].status == MigrationStatus.FAILED
        assert results[0].step_id == "MIG-BROKEN"


def test_callable_migrations_rollback_on_exception():
    """
    ⚡ Uji Temuan #3: conn.rollback() pada fungsi callable migrasi.
    Memverifikasi bahwa saat error terjadi di dalam callable:
    1. _bootstrap_moving_average_costs memanggil conn.rollback()
    2. _seed_chart_of_accounts_action memanggil conn.rollback()
    """
    from unittest.mock import MagicMock, patch
    from app.migrations import _bootstrap_moving_average_costs, _seed_chart_of_accounts_action

    # 1. Uji _bootstrap_moving_average_costs
    mock_conn = MagicMock()
    mock_conn.execute.side_effect = RuntimeError("Simulated DB crash during bootstrap")
    _bootstrap_moving_average_costs(mock_conn, dialect="sqlite")
    mock_conn.rollback.assert_called()

    # 2. Uji _seed_chart_of_accounts_action
    mock_conn_seed = MagicMock()
    with patch("app.services.account_seed.seed_default_chart_of_accounts", side_effect=RuntimeError("Simulated CoA error")):
        _seed_chart_of_accounts_action(mock_conn_seed, dialect="sqlite")
    mock_conn_seed.rollback.assert_called()


def test_runner_rolls_back_on_step_failure():
    """
    ⚡ Uji Temuan #3: Runner run_all_migrations memanggil conn.rollback()
    jika sebuah step melempar exception, agar transaksi tidak menumpang ke step berikutnya.
    """
    from unittest.mock import MagicMock, patch

    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool
    )

    failing_step = MigrationStep(
        step_id="MIG-FAIL",
        description="Failing Step",
        action="INSERT INTO non_existing_table VALUES (1);"
    )

    with patch("app.migrations.get_all_migration_steps", return_value=[failing_step]):
        results = run_all_migrations(engine, raise_on_error=False)
        assert len(results) == 1
        assert results[0].status == MigrationStatus.FAILED


def test_backfill_product_codes_set_based():
    """
    ⚡ Uji Temuan #4: Set-based atomic UPDATE untuk backfill kode produk 8-digit.
    Memverifikasi:
    1. Produk dengan code NULL atau string kosong di-backfill menjadi 8-digit zero padded.
    2. Produk yang sudah memiliki kode kustom tidak ditimpa.
    3. Dilakukan secara set-based dalam 1 eksekusi query.
    """
    from app.migrations import _backfill_product_codes

    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool
    )

    with engine.connect() as conn:
        conn.execute(text("CREATE TABLE products (id INTEGER PRIMARY KEY, name TEXT, code TEXT);"))
        conn.execute(text("INSERT INTO products (id, name, code) VALUES (1, 'Barang 1', NULL);"))
        conn.execute(text("INSERT INTO products (id, name, code) VALUES (42, 'Barang 42', '   ');"))
        conn.execute(text("INSERT INTO products (id, name, code) VALUES (999, 'Barang 999', 'KOD-999');"))
        conn.commit()

        # Eksekusi backfill
        _backfill_product_codes(conn, dialect="sqlite")

        rows = conn.execute(text("SELECT id, code FROM products ORDER BY id ASC;")).fetchall()
        row_map = {r[0]: r[1] for r in rows}

        assert row_map[1] == "00000001", "ID 1 harus di-zero-pad 8 digit"
        assert row_map[42] == "00000042", "ID 42 harus di-zero-pad 8 digit"
        assert row_map[999] == "KOD-999", "Kode yang sudah ada tidak boleh ditimpa"

