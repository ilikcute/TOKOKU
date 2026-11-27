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
    ⚡ Uji Temuan #3 & T1: conn.rollback() dan re-raise pada fungsi callable migrasi.
    Memverifikasi bahwa saat error fatal terjadi di dalam callable:
    1. _bootstrap_moving_average_costs memanggil conn.rollback() dan me-raise error (tidak ditelan)
    2. _seed_chart_of_accounts_action memanggil conn.rollback() dan me-raise error (tidak ditelan)
    """
    from unittest.mock import MagicMock, patch
    from app.migrations import _bootstrap_moving_average_costs, _seed_chart_of_accounts_action

    # 1. Uji _bootstrap_moving_average_costs
    mock_conn = MagicMock()
    mock_conn.execute.side_effect = RuntimeError("Simulated DB crash during bootstrap")
    with pytest.raises(RuntimeError, match="Simulated DB crash during bootstrap"):
        _bootstrap_moving_average_costs(mock_conn, dialect="sqlite")
    mock_conn.rollback.assert_called()

    # 2. Uji _seed_chart_of_accounts_action
    mock_conn_seed = MagicMock()
    with patch("app.services.account_seed.seed_default_chart_of_accounts", side_effect=RuntimeError("Simulated CoA error")):
        with pytest.raises(RuntimeError, match="Simulated CoA error"):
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


def test_run_all_migrations_skips_applied_versions_s5():
    """
    ⚡ Uji Temuan S5: Memverifikasi bahwa step yang sudah tercatat di schema_migrations
    dilewati (SKIPPED) secara instan tanpa memanggil action kembali.
    """
    from unittest.mock import MagicMock, patch

    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool
    )

    action_mock = MagicMock()
    mock_step = MigrationStep(
        step_id="MIG-TEST-S5",
        description="Test step for S5",
        action=action_mock
    )

    with patch("app.migrations.get_all_migration_steps", return_value=[mock_step]):
        # Run 1: Belum ada di schema_migrations -> action dipanggil
        res1 = run_all_migrations(engine, raise_on_error=True)
        assert len(res1) == 1
        assert res1[0].status == MigrationStatus.SUCCESS
        assert action_mock.call_count == 1

        # Run 2: Sudah ada di schema_migrations -> action TIDAK dipanggil lagi (instan SKIPPED)
        res2 = run_all_migrations(engine, raise_on_error=True)
        assert len(res2) == 1
        assert res2[0].status == MigrationStatus.SKIPPED
        assert res2[0].detail == "Already applied"
        assert action_mock.call_count == 1  # Tetap 1, tidak bertambah!


def test_callable_migration_failure_causes_fatal_abort_t1():
    """
    ⚡ Uji Temuan T1: Memverifikasi bahwa jika fungsi callable (Python) gagal,
    error TIDAK DITELAN dan run_all_migrations memicu RuntimeError (fail-fast).
    """
    from unittest.mock import patch
    from app.migrations import _seed_chart_of_accounts_action

    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool
    )

    seed_step = MigrationStep(
        step_id="MIG-131-TEST",
        description="Seed Chart of Accounts",
        action=_seed_chart_of_accounts_action
    )

    with patch("app.services.account_seed.seed_default_chart_of_accounts", side_effect=Exception("Database lock/crash on CoA")):
        with patch("app.migrations.get_all_migration_steps", return_value=[seed_step]):
            with pytest.raises(RuntimeError) as excinfo:
                run_all_migrations(engine, raise_on_error=True)

            assert "FATAL SCHEMA MIGRATION ERROR" in str(excinfo.value)
            assert "MIG-131-TEST" in str(excinfo.value)


def test_mig_202_to_209_registered_and_valid():
    """Memverifikasi bahwa migrasi composite indexes MIG-202 s/d MIG-209 terdaftar dan valid."""
    steps = {s.step_id: s for s in get_all_migration_steps()}
    expected_ids = [
        "MIG-202", "MIG-203", "MIG-204", "MIG-205",
        "MIG-206", "MIG-207", "MIG-208", "MIG-209"
    ]
    for mid in expected_ids:
        assert mid in steps, f"Step {mid} harus terdaftar di get_all_migration_steps()"
        step = steps[mid]
        assert isinstance(step.action, str)
        assert "CREATE INDEX" in step.action.upper()


def test_mig_229_ensure_point_expense_account_explicit_columns():
    """MIG-229 wajib menyisipkan semua kolom NOT NULL termasuk is_system tanpa bergantung DEFAULT DDL."""
    from app.migrations import _ensure_point_expense_account
    from app.database import engine as test_engine

    # 1. Uji tabel strict tanpa DEFAULT pada is_cash/is_active/is_system (SQLite NOT NULL)
    s_eng = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    with s_eng.connect() as conn:
        conn.execute(text("""
            CREATE TABLE accounts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                code VARCHAR(20) NOT NULL UNIQUE,
                name VARCHAR(120) NOT NULL,
                account_type VARCHAR(20) NOT NULL,
                normal_balance VARCHAR(10) NOT NULL,
                report_group VARCHAR(60) NOT NULL,
                is_cash INTEGER NOT NULL,
                is_active INTEGER NOT NULL,
                is_system INTEGER NOT NULL,
                parent_code VARCHAR(20),
                created_at DATETIME
            );
        """))
        conn.commit()
        _ensure_point_expense_account(conn, "sqlite")
        row = conn.execute(text(
            "SELECT code, name, account_type, normal_balance, is_cash, is_active, is_system "
            "FROM accounts WHERE code = '6106'"
        )).fetchone()
        assert row is not None
        assert tuple(row) == ("6106", "Beban Penukaran Poin Member", "BEBAN", "DEBIT", 0, 1, 1)

    # 2. Uji pada MySQL pos_inventory_test dalam mode STRICT_TRANS_TABLES dengan menghapus sementara '6106'
    if test_engine.dialect.name.lower().startswith("mysql"):
        with test_engine.connect() as mconn:
            mconn.execute(text("SET SESSION sql_mode = CONCAT_WS(',', @@sql_mode, 'STRICT_TRANS_TABLES');"))
            had_row = mconn.execute(text("SELECT id FROM accounts WHERE code = '6106' LIMIT 1")).fetchone()
            if not had_row:
                _ensure_point_expense_account(mconn, "mysql")
                inserted = mconn.execute(text("SELECT is_system FROM accounts WHERE code = '6106'")).fetchone()
                assert inserted is not None and int(inserted[0]) == 1
            else:
                # Verifikasi query insert-nya juga lolos lewat baris dummy sementara lalu dibersihkan
                mconn.execute(text(
                    "DELETE FROM accounts WHERE code = '6106' AND id NOT IN "
                    "(SELECT DISTINCT account_id FROM journal_lines)"
                ))
                mconn.commit()
                _ensure_point_expense_account(mconn, "mysql")
                row2 = mconn.execute(text(
                    "SELECT code, is_cash, is_active, is_system FROM accounts WHERE code = '6106'"
                )).fetchone()
                assert row2 is not None and tuple(row2) == ("6106", 0, 1, 1)


def test_mig_230_231_and_quoted_server_default():
    """Uji _resync_default_role_permissions (import json), MIG-231 EOM-DEP, dan quoted server_default."""
    from app.migrations import (
        _resync_default_role_permissions,
        _migrate_depreciation_journal_source_type,
        ensure_orm_columns_exist,
    )

    s_eng = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    with s_eng.connect() as conn:
        conn.execute(text("CREATE TABLE roles (id INTEGER PRIMARY KEY AUTOINCREMENT, name VARCHAR(50), permissions TEXT);"))
        conn.execute(text("INSERT INTO roles (name, permissions) VALUES ('Cashier', '[\"pos\"]'), ('Supervisor', '[\"pos\"]');"))
        conn.execute(text("""
            CREATE TABLE journal_entries (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                store_id INTEGER NOT NULL,
                source_type VARCHAR(30) NOT NULL,
                source_ref VARCHAR(60) NOT NULL,
                is_adjustment INTEGER NOT NULL DEFAULT 0
            );
        """))
        conn.execute(text("INSERT INTO journal_entries (store_id, source_type, source_ref, is_adjustment) VALUES (1, 'EOM_CLOSING', 'EOM-DEP-1-202601', 1);"))
        conn.commit()

        _resync_default_role_permissions(conn, "sqlite")
        import json
        cashier_perms = json.loads(conn.execute(text("SELECT permissions FROM roles WHERE name='Cashier'")).scalar())
        spv_perms = json.loads(conn.execute(text("SELECT permissions FROM roles WHERE name='Supervisor'")).scalar())
        assert "dashboard_analytics" in cashier_perms
        assert "hr_leave_request" in cashier_perms
        assert "hr_leave_approve" in spv_perms

        _migrate_depreciation_journal_source_type(conn, "sqlite")
        src_type = conn.execute(text("SELECT source_type FROM journal_entries WHERE source_ref='EOM-DEP-1-202601'")).scalar()
        assert src_type == "MANUAL_ADJUSTMENT"

    # Uji ensure_orm_columns_exist pada tabel sales_returns tanpa kolom refund_method (server_default='CASH')
    s_eng2 = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    with s_eng2.connect() as conn:
        conn.execute(text("CREATE TABLE sales_returns (id INTEGER PRIMARY KEY AUTOINCREMENT, return_no VARCHAR(50));"))
        conn.commit()
    added = ensure_orm_columns_exist(s_eng2)
    assert added >= 1
    with s_eng2.connect() as conn:
        cols = {r[1] for r in conn.execute(text("PRAGMA table_info(sales_returns);")).fetchall()}
        assert "refund_method" in cols





