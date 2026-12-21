"""
Modul Migrasi Skema Database TOKOKU.
Menyediakan runner migrasi skema yang tangguh dengan penanganan error terstruktur:
- SUCCESS: Perubahan skema berhasil dieksekusi.
- SKIPPED: Perubahan sudah ada sebelumnya (kolom/indeks duplikat / idempotent).
- FAILED: Terjadi error kritis (syntax error, permission denied, deadlock, corrupt table).
"""
import json
import logging
from dataclasses import dataclass
from enum import Enum
from typing import Callable, List, Optional, Union
from sqlalchemy import text, inspect
from sqlalchemy.engine import Engine, Connection

logger = logging.getLogger("app.migrations")


class MigrationStatus(str, Enum):
    SUCCESS = "SUCCESS"
    SKIPPED = "SKIPPED - already exists"
    FAILED = "FAILED"


@dataclass
class MigrationResult:
    step_id: str
    description: str
    status: MigrationStatus
    detail: Optional[str] = None


def is_idempotent_db_error(exc: Exception) -> bool:
    """
    Memeriksa apakah exception database merupakan kondisi idempotent yang diharapkan,
    seperti:
    - Kolom sudah ada (MySQL: 1060, SQLite: 'duplicate column name')
    - Indeks/key sudah ada (MySQL: 1061, SQLite: 'already exists')
    - Kolom/indeks yang di-drop sudah tidak ada (MySQL: 1091, SQLite: 'no such column' / 'no such index')
    - Tabel sudah ada (MySQL: 1050, SQLite: 'already exists')
    
    Mengembalikan False untuk error fatal seperti:
    - Syntax error (MySQL: 1064)
    - Permission / Access denied (MySQL: 1045, 1142)
    - Deadlock (MySQL: 1213)
    - Lock wait timeout (MySQL: 1205)
    - Connection lost / Server gone away (MySQL: 2006, 2013)
    - Table corrupted / Disconnected
    """
    orig = getattr(exc, "orig", None)
    
    # 1. Periksa kode error numerik MySQL
    err_code = None
    if orig and hasattr(orig, "args") and len(orig.args) > 0:
        if isinstance(orig.args[0], int):
            err_code = orig.args[0]

    # MySQL Idempotent Error Codes:
    # 1050: ER_TABLE_EXISTS_ERROR
    # 1060: ER_DUP_FIELDNAME (Duplicate column name)
    # 1061: ER_DUP_KEYNAME (Duplicate key name / index already exists)
    # 1091: ER_CANT_DROP_FIELD_OR_KEY (Can't DROP; column/key does not exist)
    mysql_idempotent_codes = {1050, 1060, 1061, 1091}
    if err_code in mysql_idempotent_codes:
        return True

    # 2. Periksa pesan teks error (termasuk SQLite)
    err_msg = str(orig or exc).lower()
    sqlite_idempotent_patterns = [
        "duplicate column name",
        "already exists",
        "no such column",
        "no such index"
    ]
    if any(pat in err_msg for pat in sqlite_idempotent_patterns):
        return True

    return False


@dataclass
class MigrationStep:
    step_id: str
    description: str
    action: Union[str, Callable[[Connection, str], None]]
    dialect: str = "all"  # "all", "mysql", atau "sqlite"


def _backfill_product_codes(conn: Connection, dialect: str) -> None:
    """
    Backfill 8-digit unique code for existing products if empty.
    Menggunakan single atomic set-based UPDATE (LPAD untuk MySQL, PRINTF untuk SQLite)
    sehingga eksekusi berlangsung instan (milidetik) tanpa N-queries round-trip.
    """
    try:
        if dialect.startswith("mysql"):
            res = conn.execute(text("""
                UPDATE products
                SET code = LPAD(id, 8, '0')
                WHERE code IS NULL OR TRIM(code) = '';
            """))
        else:
            res = conn.execute(text("""
                UPDATE products
                SET code = PRINTF('%08d', id)
                WHERE code IS NULL OR TRIM(code) = '';
            """))
        conn.commit()
        count = res.rowcount if hasattr(res, "rowcount") and res.rowcount >= 0 else 0
        if count > 0:
            logger.info(f"Backfilled 8-digit code for {count} products (set-based).")
    except Exception as e:
        try:
            conn.rollback()
        except Exception:
            pass
        if is_idempotent_db_error(e):
            logger.debug(f"Backfill product codes skipped (idempotent): {e}")
            return
        logger.error(f"Backfill product codes failed: {e}")
        raise


def _drop_redundant_mysql_pk_indexes(conn: Connection, dialect: str) -> None:
    """Drop redundant secondary indexes on clustered primary key (id) in MySQL."""
    if not dialect.startswith("mysql"):
        return
    try:
        rows = conn.execute(text("""
            SELECT table_name, index_name 
            FROM information_schema.statistics 
            WHERE table_schema = DATABASE() 
              AND index_name != 'PRIMARY'
            GROUP BY table_name, index_name
            HAVING COUNT(*) = 1 AND MAX(column_name) = 'id'
        """)).fetchall()
    except Exception as e:
        if is_idempotent_db_error(e):
            return
        logger.error(f"Gagal memeriksa indeks redundan MySQL: {e}")
        raise

    for tbl, idx in rows:
        try:
            conn.execute(text(f"ALTER TABLE `{tbl}` DROP INDEX `{idx}`;"))
            conn.commit()
        except Exception as e:
            try:
                conn.rollback()
            except Exception:
                pass
            orig = getattr(e, "orig", None)
            err_code = orig.args[0] if orig and hasattr(orig, "args") and len(orig.args) > 0 and isinstance(orig.args[0], int) else None
            if is_idempotent_db_error(e) or err_code == 1553:
                continue
            logger.error(f"Gagal drop redundant index `{idx}` pada `{tbl}`: {e}")
            raise


def _bootstrap_moving_average_costs(conn: Connection, dialect: str) -> None:
    """
    ⚡ HPP-001 (Milestone 1): Backfill unit_cost dan line_cost pada transaksi & mutasi historis,
    serta mengisi tabel product_avg_costs dari kombinasi toko & produk yang ada.
    Merekam waktu cutover resmi ke schema_migrations untuk transparansi audit laporan keuangan.
    """
    try:
        if dialect.startswith("mysql"):
            conn.execute(text("""
                CREATE TABLE IF NOT EXISTS schema_migrations (
                    version VARCHAR(50) PRIMARY KEY,
                    description VARCHAR(255) NULL,
                    applied_at DATETIME DEFAULT CURRENT_TIMESTAMP
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
            """))
            conn.execute(text("""
                UPDATE transaction_details td
                JOIN products p ON td.product_id = p.id
                SET td.unit_cost = COALESCE(p.buy_price, 0.0000),
                    td.line_cost = ROUND(td.qty * COALESCE(p.buy_price, 0.0000), 2)
                WHERE td.unit_cost = 0.0000;
            """))
            conn.execute(text("""
                UPDATE stock_movements sm
                JOIN products p ON sm.product_id = p.id
                SET sm.unit_cost = COALESCE(p.buy_price, 0.0000)
                WHERE sm.unit_cost = 0.0000;
            """))
            conn.execute(text("""
                INSERT IGNORE INTO product_avg_costs (store_id, product_id, qty_on_hand, avg_cost, total_value, updated_at)
                SELECT 
                    ps.warehouse_store_id,
                    ps.product_id,
                    SUM(ps.stock_qty),
                    COALESCE(p.buy_price, 0.0000),
                    ROUND(SUM(ps.stock_qty) * COALESCE(p.buy_price, 0.0000), 2),
                    NOW()
                FROM product_stocks ps
                JOIN products p ON ps.product_id = p.id
                GROUP BY ps.warehouse_store_id, ps.product_id, p.buy_price;
            """))
            conn.execute(text("""
                INSERT IGNORE INTO schema_migrations (version, description, applied_at)
                VALUES ('MIG-127', 'Bootstrap Moving Average Costs and Historical Transaction Details', NOW());
            """))
        else:
            conn.execute(text("""
                CREATE TABLE IF NOT EXISTS schema_migrations (
                    version VARCHAR(50) PRIMARY KEY,
                    description VARCHAR(255) NULL,
                    applied_at DATETIME DEFAULT CURRENT_TIMESTAMP
                );
            """))
            conn.execute(text("""
                UPDATE transaction_details
                SET unit_cost = COALESCE((SELECT buy_price FROM products WHERE products.id = transaction_details.product_id), 0.0),
                    line_cost = ROUND(qty * COALESCE((SELECT buy_price FROM products WHERE products.id = transaction_details.product_id), 0.0), 2)
                WHERE unit_cost = 0.0000;
            """))
            conn.execute(text("""
                UPDATE stock_movements
                SET unit_cost = COALESCE((SELECT buy_price FROM products WHERE products.id = stock_movements.product_id), 0.0)
                WHERE unit_cost = 0.0000;
            """))
            conn.execute(text("""
                INSERT OR IGNORE INTO product_avg_costs (store_id, product_id, qty_on_hand, avg_cost, total_value, updated_at)
                SELECT 
                    ps.warehouse_store_id,
                    ps.product_id,
                    SUM(ps.stock_qty),
                    COALESCE(p.buy_price, 0.0),
                    ROUND(SUM(ps.stock_qty) * COALESCE(p.buy_price, 0.0), 2),
                    DATETIME('now')
                FROM product_stocks ps
                JOIN products p ON ps.product_id = p.id
                GROUP BY ps.warehouse_store_id, ps.product_id;
            """))
            conn.execute(text("""
                INSERT OR IGNORE INTO schema_migrations (version, description, applied_at)
                VALUES ('MIG-127', 'Bootstrap Moving Average Costs and Historical Transaction Details', CURRENT_TIMESTAMP);
            """))
        conn.commit()
    except Exception as e:
        try:
            conn.rollback()
        except Exception:
            pass
        if is_idempotent_db_error(e):
            logger.debug(f"Bootstrap moving average costs skipped (idempotent): {e}")
            return
        logger.error(f"Bootstrap moving average costs failed: {e}")
        raise


def _migrate_ppn_masukan_account_1401(conn: Connection, dialect: str) -> None:
    """
    ⚡ GL-PPN-1401: Memisahkan akun PPN Masukan ke 1401 (Aset Lancar) agar tidak
    bertabrakan dengan 1502 (Akumulasi Penyusutan Peralatan), serta memigrasikan
    baris jurnal historis BPB & Retur Pembelian yang sempat menggunakan 1502.
    """
    from sqlalchemy.orm import Session
    from app.services.account_seed import seed_default_chart_of_accounts
    session = Session(bind=conn)
    try:
        seed_default_chart_of_accounts(session)
        session.commit()
    except Exception:
        session.rollback()
    finally:
        session.close()

    try:
        acc_1401 = conn.execute(text("SELECT id FROM accounts WHERE code = '1401' LIMIT 1;")).fetchone()
        acc_1502 = conn.execute(text("SELECT id FROM accounts WHERE code = '1502' LIMIT 1;")).fetchone()
        if acc_1401 and acc_1502:
            id_1401 = int(acc_1401[0])
            id_1502 = int(acc_1502[0])
            conn.execute(text("""
                UPDATE journal_lines
                SET account_id = :id_1401
                WHERE account_id = :id_1502
                  AND journal_entry_id IN (
                      SELECT id FROM journal_entries
                      WHERE source_type IN ('PURCHASE_RECEIPT', 'PURCHASE_RETURN')
                  );
            """), {"id_1401": id_1401, "id_1502": id_1502})
            conn.commit()
    except Exception as e:
        try:
            conn.rollback()
        except Exception:
            pass
        if not is_idempotent_db_error(e):
            logger.warning(f"Migrasi PPN Masukan 1401 dilewati/peringatan: {e}")


def _seed_chart_of_accounts_action(conn: Connection, dialect: str) -> None:
    """⚡ GL-001 (Milestone 2): Seed Chart of Accounts standar ritel Indonesia jika belum ada."""
    from sqlalchemy.orm import Session
    from app.services.account_seed import seed_default_chart_of_accounts
    session = Session(bind=conn)
    try:
        seed_default_chart_of_accounts(session)
        session.commit()
    except Exception as e:
        session.rollback()
        try:
            conn.rollback()
        except Exception:
            pass
        if is_idempotent_db_error(e):
            logger.debug(f"Seed CoA skipped (idempotent): {e}")
            return
        logger.error(f"Seed CoA failed: {e}")
        raise
    finally:
        session.close()


def _add_cashier_dashboard_permission(conn: Connection, dialect: str) -> None:
    """⚡ MIG-189: Tambahkan default hak akses 'dashboard_analytics' ke role Cashier."""
    try:
        row = conn.execute(text("SELECT id, permissions FROM roles WHERE name = 'Cashier' LIMIT 1;")).fetchone()
        if row and row[1]:
            perms = json.loads(row[1]) if isinstance(row[1], str) else row[1]
            if isinstance(perms, list) and "dashboard_analytics" not in perms:
                perms.append("dashboard_analytics")
                conn.execute(
                    text("UPDATE roles SET permissions = :perms WHERE id = :id;"),
                    {"perms": json.dumps(perms), "id": row[0]}
                )
                conn.commit()
    except Exception as e:
        try:
            conn.rollback()
        except Exception:
            pass
        if is_idempotent_db_error(e):
            return
        logger.warning(f"Pengecekan permissions Cashier dilewati: {e}")


def _sync_hris_default_permissions(conn: Connection, dialect: str) -> None:
    """⚡ MIG-225: Sinkronisasi hak akses HRIS baru (hr_leave_request, hr_leave_approve) ke role bawaan."""
    role_grants = {
        "supervisor": ["hr_leave_request", "hr_leave_approve"],
        "cashier": ["hr_leave_request"],
        "warehouse": ["hr_leave_request"],
    }
    try:
        rows = conn.execute(text("SELECT id, name, permissions FROM roles;")).fetchall()
        changed = False
        for r_id, r_name, r_perms in rows:
            grants = role_grants.get(str(r_name or "").strip().lower())
            if not grants:
                continue
            try:
                perms = json.loads(r_perms) if isinstance(r_perms, str) and r_perms.strip() else []
            except Exception:
                continue
            if not isinstance(perms, list):
                continue
            added = False
            for g in grants:
                if g not in perms:
                    perms.append(g)
                    added = True
            if added:
                conn.execute(
                    text("UPDATE roles SET permissions = :perms WHERE id = :id;"),
                    {"perms": json.dumps(perms), "id": r_id},
                )
                changed = True
        if changed:
            conn.commit()
    except Exception as e:
        try:
            conn.rollback()
        except Exception:
            pass
        if is_idempotent_db_error(e):
            return
        logger.warning(f"Sinkronisasi permissions HRIS default dilewati: {e}")


def _backfill_user_niks(conn: Connection, dialect: str) -> None:
    """⚡ MIG-214: Backfill NIK numerik unik (format YYYYMM + 4 digit urut, misal 2026110001) untuk user lama."""
    try:
        rows = conn.execute(text("SELECT id, created_at FROM users WHERE nik IS NULL OR nik = 0 ORDER BY created_at ASC, id ASC;")).fetchall()
        if not rows:
            return

        from app.utils.timezone import now_wib
        now = now_wib()
        current_year_month = f"{now.year:04d}{now.month:02d}"
        prefix_val = int(current_year_month) * 10000

        max_res = conn.execute(
            text("SELECT MAX(nik) FROM users WHERE nik >= :p_min AND nik <= :p_max;"),
            {"p_min": prefix_val, "p_max": prefix_val + 9999}
        ).scalar()
        counter = int(max_res % 10000) if (max_res and max_res >= prefix_val) else 0

        for r in rows:
            u_id = r[0]
            counter += 1
            new_nik = prefix_val + counter
            conn.execute(
                text("UPDATE users SET nik = :nik WHERE id = :id;"),
                {"nik": new_nik, "id": u_id}
            )
        conn.commit()
        logger.info(f"Backfill {len(rows)} user NIK numerik unik selesai (terakhir: {prefix_val + counter}).")
    except Exception as e:
        try:
            conn.rollback()
        except Exception:
            pass
        if is_idempotent_db_error(e):
            return
        logger.warning(f"Backfill user NIK dilewati: {e}")


def get_all_migration_steps() -> List[MigrationStep]:
    """Mendefinisikan daftar lengkap migrasi skema TOKOKU."""
    steps: List[MigrationStep] = [
        # 1. Products fundamental columns
        MigrationStep("MIG-001", "Add products.code", "ALTER TABLE products ADD COLUMN code VARCHAR(50) NULL;"),
        MigrationStep("MIG-002", "Add products.unit_id", "ALTER TABLE products ADD COLUMN unit_id INT NULL;"),
        MigrationStep("MIG-003", "Add products.rack_id", "ALTER TABLE products ADD COLUMN rack_id INT NULL;"),
        MigrationStep("MIG-004", "Add products.order_fraction", "ALTER TABLE products ADD COLUMN order_fraction INT NOT NULL DEFAULT 1;"),
        MigrationStep("MIG-005", "Add products.min_order_qty", "ALTER TABLE products ADD COLUMN min_order_qty INT NOT NULL DEFAULT 1;"),
        MigrationStep("MIG-006", "Add products.lead_time_days", "ALTER TABLE products ADD COLUMN lead_time_days INT NOT NULL DEFAULT 3;"),
        MigrationStep("MIG-007", "Add products.safety_stock_days", "ALTER TABLE products ADD COLUMN safety_stock_days INT NOT NULL DEFAULT 3;"),
        MigrationStep("MIG-008", "Add products.target_coverage_days", "ALTER TABLE products ADD COLUMN target_coverage_days INT NOT NULL DEFAULT 14;"),
        
        # 2. Suppliers lead time
        MigrationStep("MIG-009", "Add suppliers.lead_time_days", "ALTER TABLE suppliers ADD COLUMN lead_time_days INT NOT NULL DEFAULT 3;"),

        # 3. Product code backfill
        MigrationStep("MIG-010", "Backfill empty product codes with 8-digit numbers", _backfill_product_codes),

        # 4. Stock opname items columns
        MigrationStep("MIG-011", "Add stock_opname_items.initial_physical_qty_display", "ALTER TABLE stock_opname_items ADD COLUMN initial_physical_qty_display INT NOT NULL DEFAULT 0;"),
        MigrationStep("MIG-012", "Add stock_opname_items.initial_physical_qty_warehouse", "ALTER TABLE stock_opname_items ADD COLUMN initial_physical_qty_warehouse INT NOT NULL DEFAULT 0;"),
        MigrationStep("MIG-013", "Add stock_opname_items.initial_total_physical_qty", "ALTER TABLE stock_opname_items ADD COLUMN initial_total_physical_qty INT NOT NULL DEFAULT 0;"),
        MigrationStep("MIG-014", "Add stock_opname_items.is_revised", "ALTER TABLE stock_opname_items ADD COLUMN is_revised TINYINT(1) NOT NULL DEFAULT 0;"),

        # 5. Stock opname sessions status enum (MySQL only)
        MigrationStep(
            "MIG-015", 
            "Modify stock_opname_sessions.status ENUM",
            "ALTER TABLE stock_opname_sessions MODIFY COLUMN status ENUM('IN_PROGRESS', 'DRAFT_RECONCILED', 'FINALIZED', 'CANCELLED') NOT NULL DEFAULT 'IN_PROGRESS';",
            dialect="mysql"
        ),

        # 6. daily_stock_balances cleanup & breakdown columns
        MigrationStep("MIG-016", "Drop daily_stock_balances.in_qty", "ALTER TABLE daily_stock_balances DROP COLUMN in_qty;"),
        MigrationStep("MIG-017", "Drop daily_stock_balances.out_qty", "ALTER TABLE daily_stock_balances DROP COLUMN out_qty;"),
        MigrationStep("MIG-018", "Drop daily_stock_balances.adjustment_qty", "ALTER TABLE daily_stock_balances DROP COLUMN adjustment_qty;"),
        MigrationStep("MIG-019", "Add daily_stock_balances.purchase_qty", "ALTER TABLE daily_stock_balances ADD COLUMN purchase_qty INT NOT NULL DEFAULT 0;"),
        MigrationStep("MIG-020", "Add daily_stock_balances.sales_return_qty", "ALTER TABLE daily_stock_balances ADD COLUMN sales_return_qty INT NOT NULL DEFAULT 0;"),
        MigrationStep("MIG-021", "Add daily_stock_balances.opname_surplus_qty", "ALTER TABLE daily_stock_balances ADD COLUMN opname_surplus_qty INT NOT NULL DEFAULT 0;"),
        MigrationStep("MIG-022", "Add daily_stock_balances.transfer_in_qty", "ALTER TABLE daily_stock_balances ADD COLUMN transfer_in_qty INT NOT NULL DEFAULT 0;"),
        MigrationStep("MIG-023", "Add daily_stock_balances.other_in_qty", "ALTER TABLE daily_stock_balances ADD COLUMN other_in_qty INT NOT NULL DEFAULT 0;"),
        MigrationStep("MIG-024", "Add daily_stock_balances.total_in_qty", "ALTER TABLE daily_stock_balances ADD COLUMN total_in_qty INT NOT NULL DEFAULT 0;"),
        MigrationStep("MIG-025", "Add daily_stock_balances.sales_qty", "ALTER TABLE daily_stock_balances ADD COLUMN sales_qty INT NOT NULL DEFAULT 0;"),
        MigrationStep("MIG-026", "Add daily_stock_balances.purchase_return_qty", "ALTER TABLE daily_stock_balances ADD COLUMN purchase_return_qty INT NOT NULL DEFAULT 0;"),
        MigrationStep("MIG-027", "Add daily_stock_balances.damage_loss_qty", "ALTER TABLE daily_stock_balances ADD COLUMN damage_loss_qty INT NOT NULL DEFAULT 0;"),
        MigrationStep("MIG-028", "Add daily_stock_balances.opname_deficit_qty", "ALTER TABLE daily_stock_balances ADD COLUMN opname_deficit_qty INT NOT NULL DEFAULT 0;"),
        MigrationStep("MIG-029", "Add daily_stock_balances.transfer_out_qty", "ALTER TABLE daily_stock_balances ADD COLUMN transfer_out_qty INT NOT NULL DEFAULT 0;"),
        MigrationStep("MIG-030", "Add daily_stock_balances.other_out_qty", "ALTER TABLE daily_stock_balances ADD COLUMN other_out_qty INT NOT NULL DEFAULT 0;"),
        MigrationStep("MIG-031", "Add daily_stock_balances.total_out_qty", "ALTER TABLE daily_stock_balances ADD COLUMN total_out_qty INT NOT NULL DEFAULT 0;"),

        # 7. monthly_stock_balances cleanup & breakdown columns
        MigrationStep("MIG-032", "Drop monthly_stock_balances.in_qty", "ALTER TABLE monthly_stock_balances DROP COLUMN in_qty;"),
        MigrationStep("MIG-033", "Drop monthly_stock_balances.out_qty", "ALTER TABLE monthly_stock_balances DROP COLUMN out_qty;"),
        MigrationStep("MIG-034", "Drop monthly_stock_balances.adjustment_qty", "ALTER TABLE monthly_stock_balances DROP COLUMN adjustment_qty;"),
        MigrationStep("MIG-035", "Add monthly_stock_balances.purchase_qty", "ALTER TABLE monthly_stock_balances ADD COLUMN purchase_qty INT NOT NULL DEFAULT 0;"),
        MigrationStep("MIG-036", "Add monthly_stock_balances.sales_return_qty", "ALTER TABLE monthly_stock_balances ADD COLUMN sales_return_qty INT NOT NULL DEFAULT 0;"),
        MigrationStep("MIG-037", "Add monthly_stock_balances.opname_surplus_qty", "ALTER TABLE monthly_stock_balances ADD COLUMN opname_surplus_qty INT NOT NULL DEFAULT 0;"),
        MigrationStep("MIG-038", "Add monthly_stock_balances.transfer_in_qty", "ALTER TABLE monthly_stock_balances ADD COLUMN transfer_in_qty INT NOT NULL DEFAULT 0;"),
        MigrationStep("MIG-039", "Add monthly_stock_balances.other_in_qty", "ALTER TABLE monthly_stock_balances ADD COLUMN other_in_qty INT NOT NULL DEFAULT 0;"),
        MigrationStep("MIG-040", "Add monthly_stock_balances.total_in_qty", "ALTER TABLE monthly_stock_balances ADD COLUMN total_in_qty INT NOT NULL DEFAULT 0;"),
        MigrationStep("MIG-041", "Add monthly_stock_balances.sales_qty", "ALTER TABLE monthly_stock_balances ADD COLUMN sales_qty INT NOT NULL DEFAULT 0;"),
        MigrationStep("MIG-042", "Add monthly_stock_balances.purchase_return_qty", "ALTER TABLE monthly_stock_balances ADD COLUMN purchase_return_qty INT NOT NULL DEFAULT 0;"),
        MigrationStep("MIG-043", "Add monthly_stock_balances.damage_loss_qty", "ALTER TABLE monthly_stock_balances ADD COLUMN damage_loss_qty INT NOT NULL DEFAULT 0;"),
        MigrationStep("MIG-044", "Add monthly_stock_balances.opname_deficit_qty", "ALTER TABLE monthly_stock_balances ADD COLUMN opname_deficit_qty INT NOT NULL DEFAULT 0;"),
        MigrationStep("MIG-045", "Add monthly_stock_balances.transfer_out_qty", "ALTER TABLE monthly_stock_balances ADD COLUMN transfer_out_qty INT NOT NULL DEFAULT 0;"),
        MigrationStep("MIG-046", "Add monthly_stock_balances.other_out_qty", "ALTER TABLE monthly_stock_balances ADD COLUMN other_out_qty INT NOT NULL DEFAULT 0;"),
        MigrationStep("MIG-047", "Add monthly_stock_balances.total_out_qty", "ALTER TABLE monthly_stock_balances ADD COLUMN total_out_qty INT NOT NULL DEFAULT 0;"),

        # 8. daily_closings.monthly_closing_id
        MigrationStep("MIG-048", "Add daily_closings.monthly_closing_id", "ALTER TABLE daily_closings ADD COLUMN monthly_closing_id INT NULL;"),

        # 9. products max stock & supplier_id
        MigrationStep("MIG-049", "Add products.max_warehouse_stock", "ALTER TABLE products ADD COLUMN max_warehouse_stock INT NOT NULL DEFAULT 100;"),
        MigrationStep("MIG-050", "Add products.max_display_stock", "ALTER TABLE products ADD COLUMN max_display_stock INT NOT NULL DEFAULT 50;"),
        MigrationStep("MIG-051", "Add products.supplier_id", "ALTER TABLE products ADD COLUMN supplier_id INT NULL;"),

        # 10. suppliers extended columns
        MigrationStep("MIG-052", "Add suppliers.city", "ALTER TABLE suppliers ADD COLUMN city VARCHAR(100) NULL;"),
        MigrationStep("MIG-053", "Add suppliers.npwp", "ALTER TABLE suppliers ADD COLUMN npwp VARCHAR(50) NULL;"),
        MigrationStep("MIG-054", "Add suppliers.is_pkp", "ALTER TABLE suppliers ADD COLUMN is_pkp TINYINT(1) NOT NULL DEFAULT 0;"),
        MigrationStep("MIG-055", "Add suppliers.bank_name", "ALTER TABLE suppliers ADD COLUMN bank_name VARCHAR(50) NULL;"),
        MigrationStep("MIG-056", "Add suppliers.bank_account_no", "ALTER TABLE suppliers ADD COLUMN bank_account_no VARCHAR(50) NULL;"),
        MigrationStep("MIG-057", "Add suppliers.bank_account_name", "ALTER TABLE suppliers ADD COLUMN bank_account_name VARCHAR(100) NULL;"),
        MigrationStep("MIG-058", "Add suppliers.notes", "ALTER TABLE suppliers ADD COLUMN notes TEXT NULL;"),
        MigrationStep("MIG-059", "Add suppliers.updated_at", "ALTER TABLE suppliers ADD COLUMN updated_at DATETIME NULL;"),

        # 11. purchase_requests.supplier_id
        MigrationStep("MIG-060", "Add purchase_requests.supplier_id", "ALTER TABLE purchase_requests ADD COLUMN supplier_id INT NULL;"),

        # 12. transactions.customer_id
        MigrationStep("MIG-061", "Add transactions.customer_id", "ALTER TABLE transactions ADD COLUMN customer_id INT NULL;"),

        # 13. is_synced flags across transactional & customer tables
        MigrationStep("MIG-062", "Add customers.is_synced", "ALTER TABLE customers ADD COLUMN is_synced TINYINT(1) NOT NULL DEFAULT 1;"),
        MigrationStep("MIG-063", "Add shift_logs.is_synced", "ALTER TABLE shift_logs ADD COLUMN is_synced TINYINT(1) NOT NULL DEFAULT 1;"),
        MigrationStep("MIG-064", "Add cash_movements.is_synced", "ALTER TABLE cash_movements ADD COLUMN is_synced TINYINT(1) NOT NULL DEFAULT 1;"),
        MigrationStep("MIG-065", "Add transactions.is_synced", "ALTER TABLE transactions ADD COLUMN is_synced TINYINT(1) NOT NULL DEFAULT 1;"),
        MigrationStep("MIG-066", "Add daily_closings.is_synced", "ALTER TABLE daily_closings ADD COLUMN is_synced TINYINT(1) NOT NULL DEFAULT 1;"),

        # 14. promotions enhanced columns
        MigrationStep("MIG-067", "Add promotions.category_id", "ALTER TABLE promotions ADD COLUMN category_id INT NULL;"),
        MigrationStep("MIG-068", "Add promotions.reward_product_id", "ALTER TABLE promotions ADD COLUMN reward_product_id INT NULL;"),
        MigrationStep("MIG-069", "Add promotions.reward_qty", "ALTER TABLE promotions ADD COLUMN reward_qty INT NOT NULL DEFAULT 1;"),
        MigrationStep("MIG-070", "Add promotions.is_stackable", "ALTER TABLE promotions ADD COLUMN is_stackable TINYINT(1) NOT NULL DEFAULT 0;"),
        MigrationStep("MIG-071", "Add promotions.floor_price_protection", "ALTER TABLE promotions ADD COLUMN floor_price_protection TINYINT(1) NOT NULL DEFAULT 1;"),
        MigrationStep("MIG-072", "Add promotions.target_tier", "ALTER TABLE promotions ADD COLUMN target_tier VARCHAR(30) NOT NULL DEFAULT 'ALL';"),
        MigrationStep("MIG-073", "Add promotions.auto_price_tag", "ALTER TABLE promotions ADD COLUMN auto_price_tag TINYINT(1) NOT NULL DEFAULT 1;"),
        MigrationStep("MIG-074", "Add promotions.updated_at", "ALTER TABLE promotions ADD COLUMN updated_at DATETIME NULL;"),

        # 15. Critical performance indexes
        MigrationStep("MIG-075", "Create unique index ix_products_code", "CREATE UNIQUE INDEX ix_products_code ON products (code);"),
        MigrationStep("MIG-076", "Drop legacy index idx_store_product_rack", "ALTER TABLE product_stocks DROP INDEX idx_store_product_rack;", dialect="mysql"),
        MigrationStep("MIG-077", "Create unique index uq_store_product_rack", "CREATE UNIQUE INDEX uq_store_product_rack ON product_stocks (warehouse_store_id, product_id, rack_shelf_id);"),
        MigrationStep("MIG-078", "Create index idx_mov_prod_created", "CREATE INDEX idx_mov_prod_created ON stock_movements (product_id, created_at);"),
        MigrationStep("MIG-079", "Create index idx_trx_store_created", "CREATE INDEX idx_trx_store_created ON transactions (store_id, created_at);"),
        MigrationStep("MIG-080", "Create index idx_trx_created_id", "CREATE INDEX idx_trx_created_id ON transactions (created_at DESC, id DESC);"),
        MigrationStep("MIG-081", "Create index idx_td_trx_prod", "CREATE INDEX idx_td_trx_prod ON transaction_details (transaction_id, product_id);"),
        MigrationStep("MIG-082", "Drop redundant MySQL primary key secondary indexes", _drop_redundant_mysql_pk_indexes, dialect="mysql"),

        # 16. Idempotency keys for BPB & Purchase Returns
        MigrationStep("MIG-083", "Add goods_receipts.idempotency_key", "ALTER TABLE goods_receipts ADD COLUMN idempotency_key VARCHAR(64) NULL;"),
        MigrationStep("MIG-084", "Create unique index uq_gr_idempotency", "CREATE UNIQUE INDEX uq_gr_idempotency ON goods_receipts (idempotency_key);"),
        MigrationStep("MIG-085", "Add purchase_returns.idempotency_key", "ALTER TABLE purchase_returns ADD COLUMN idempotency_key VARCHAR(64) NULL;"),
        MigrationStep("MIG-086", "Create unique index uq_pret_idempotency", "CREATE UNIQUE INDEX uq_pret_idempotency ON purchase_returns (idempotency_key);"),

        # 17. Cash movements & closing breakdown
        MigrationStep("MIG-087", "Add cash_movements.category", "ALTER TABLE cash_movements ADD COLUMN category VARCHAR(100) NULL;"),
        MigrationStep("MIG-088", "Add cash_movements.voucher_no", "ALTER TABLE cash_movements ADD COLUMN voucher_no VARCHAR(50) NULL;"),
        MigrationStep("MIG-089", "Add cash_movements.person_in_charge", "ALTER TABLE cash_movements ADD COLUMN person_in_charge VARCHAR(100) NULL;"),
        MigrationStep(
            "MIG-090",
            "Modify cash_movements.movement_type ENUM",
            "ALTER TABLE cash_movements MODIFY COLUMN movement_type ENUM('FLOAT_ADD', 'PAID_OUT', 'EXPENSE', 'OTHER_INCOME', 'CASH_DROP') NOT NULL;",
            dialect="mysql"
        ),
        MigrationStep("MIG-091", "Create index idx_cash_mov_voucher", "CREATE INDEX idx_cash_mov_voucher ON cash_movements (voucher_no);"),
        MigrationStep("MIG-092", "Add daily_closings.total_other_income", "ALTER TABLE daily_closings ADD COLUMN total_other_income DECIMAL(15,2) DEFAULT 0.00;"),
        MigrationStep("MIG-093", "Add daily_closings.total_expenses", "ALTER TABLE daily_closings ADD COLUMN total_expenses DECIMAL(15,2) DEFAULT 0.00;"),
        MigrationStep("MIG-094", "Add daily_closings.total_cash_drops", "ALTER TABLE daily_closings ADD COLUMN total_cash_drops DECIMAL(15,2) DEFAULT 0.00;"),
        MigrationStep("MIG-095", "Add daily_closings.total_float_adds", "ALTER TABLE daily_closings ADD COLUMN total_float_adds DECIMAL(15,2) DEFAULT 0.00;"),

        # 18. Users brute-force protection
        MigrationStep("MIG-096", "Add users.failed_login_attempts", "ALTER TABLE users ADD COLUMN failed_login_attempts INT NOT NULL DEFAULT 0;"),
        MigrationStep("MIG-097", "Add users.locked_until", "ALTER TABLE users ADD COLUMN locked_until DATETIME NULL;"),

        # 19. ⚡ PPN / VAT Support — FASE 0 (kolom netral, perilaku transaksi BELUM berubah)
        MigrationStep("MIG-098", "Add products.is_taxable", "ALTER TABLE products ADD COLUMN is_taxable TINYINT(1) NOT NULL DEFAULT 1;"),
        MigrationStep("MIG-099", "Add categories.default_is_taxable", "ALTER TABLE categories ADD COLUMN default_is_taxable TINYINT(1) NOT NULL DEFAULT 1;"),

        # 19b. Header nota.
        MigrationStep("MIG-100", "Add transactions.tax (legacy column backfill)", "ALTER TABLE transactions ADD COLUMN tax DECIMAL(15,2) NULL;"),
        MigrationStep("MIG-101", "Add transactions.dpp", "ALTER TABLE transactions ADD COLUMN dpp DECIMAL(15,2) NOT NULL DEFAULT 0.00;"),

        # 19c. Snapshot pajak per baris detail.
        MigrationStep("MIG-102", "Add transaction_details.is_taxable", "ALTER TABLE transaction_details ADD COLUMN is_taxable TINYINT(1) NOT NULL DEFAULT 0;"),
        MigrationStep("MIG-103", "Add transaction_details.tax_rate", "ALTER TABLE transaction_details ADD COLUMN tax_rate DECIMAL(5,2) NOT NULL DEFAULT 0.00;"),
        MigrationStep("MIG-104", "Add transaction_details.tax_base", "ALTER TABLE transaction_details ADD COLUMN tax_base DECIMAL(15,2) NOT NULL DEFAULT 0.00;"),
        MigrationStep("MIG-105", "Add transaction_details.tax_amount", "ALTER TABLE transaction_details ADD COLUMN tax_amount DECIMAL(15,2) NOT NULL DEFAULT 0.00;"),

        # 19d. Pemisahan pajak pada Z-Report (tutup hari).
        MigrationStep("MIG-106", "Add daily_closings.total_dpp", "ALTER TABLE daily_closings ADD COLUMN total_dpp DECIMAL(15,2) NOT NULL DEFAULT 0.00;"),
        MigrationStep("MIG-107", "Add daily_closings.total_tax", "ALTER TABLE daily_closings ADD COLUMN total_tax DECIMAL(15,2) NOT NULL DEFAULT 0.00;"),
        MigrationStep("MIG-108", "Add daily_closings.total_taxable_net_sales", "ALTER TABLE daily_closings ADD COLUMN total_taxable_net_sales DECIMAL(15,2) NOT NULL DEFAULT 0.00;"),
        MigrationStep("MIG-109", "Add daily_closings.total_non_taxable_sales", "ALTER TABLE daily_closings ADD COLUMN total_non_taxable_sales DECIMAL(15,2) NOT NULL DEFAULT 0.00;"),

        # 19e. Pemisahan pajak pada tutup buku bulanan (EOM).
        MigrationStep("MIG-110", "Add monthly_closings.total_dpp", "ALTER TABLE monthly_closings ADD COLUMN total_dpp DECIMAL(15,2) NOT NULL DEFAULT 0.00;"),
        MigrationStep("MIG-111", "Add monthly_closings.total_tax", "ALTER TABLE monthly_closings ADD COLUMN total_tax DECIMAL(15,2) NOT NULL DEFAULT 0.00;"),
        MigrationStep("MIG-112", "Add monthly_closings.total_taxable_net_sales", "ALTER TABLE monthly_closings ADD COLUMN total_taxable_net_sales DECIMAL(15,2) NOT NULL DEFAULT 0.00;"),
        MigrationStep("MIG-113", "Add monthly_closings.total_non_taxable_sales", "ALTER TABLE monthly_closings ADD COLUMN total_non_taxable_sales DECIMAL(15,2) NOT NULL DEFAULT 0.00;"),

        # 19f. Retur penjualan: porsi PPN yang dikembalikan.
        MigrationStep("MIG-114", "Add sales_returns.tax_amount", "ALTER TABLE sales_returns ADD COLUMN tax_amount DECIMAL(15,2) NOT NULL DEFAULT 0.00;"),
        MigrationStep("MIG-115", "Add sales_return_details.tax_rate", "ALTER TABLE sales_return_details ADD COLUMN tax_rate DECIMAL(5,2) NOT NULL DEFAULT 0.00;"),
        MigrationStep("MIG-116", "Add sales_return_details.tax_base", "ALTER TABLE sales_return_details ADD COLUMN tax_base DECIMAL(15,2) NOT NULL DEFAULT 0.00;"),
        MigrationStep("MIG-117", "Add sales_return_details.tax_amount", "ALTER TABLE sales_return_details ADD COLUMN tax_amount DECIMAL(15,2) NOT NULL DEFAULT 0.00;"),

        # 20. ⚡ PPN-001 (FASE 5): PPN MASUKAN pada penerimaan barang (BPB).
        MigrationStep("MIG-118", "Add goods_receipts.tax_percent", "ALTER TABLE goods_receipts ADD COLUMN tax_percent DECIMAL(5,2) NOT NULL DEFAULT 0.00;"),
        MigrationStep("MIG-119", "Add goods_receipts.tax_amount", "ALTER TABLE goods_receipts ADD COLUMN tax_amount DECIMAL(15,2) NOT NULL DEFAULT 0.00;"),

        # 21. ⚡ PPN-001 (FASE 5): PPN MASUKAN pada retur pembelian (Purchase Returns).
        MigrationStep("MIG-120", "Add purchase_returns.tax_percent", "ALTER TABLE purchase_returns ADD COLUMN tax_percent DECIMAL(5,2) NOT NULL DEFAULT 0.00;"),
        MigrationStep("MIG-121", "Add purchase_returns.tax_amount", "ALTER TABLE purchase_returns ADD COLUMN tax_amount DECIMAL(15,2) NOT NULL DEFAULT 0.00;"),
        MigrationStep("MIG-122", "Add purchase_return_details.tax_amount", "ALTER TABLE purchase_return_details ADD COLUMN tax_amount DECIMAL(15,2) NOT NULL DEFAULT 0.00;"),

        # 22. ⚡ HPP-001 (Milestone 1): MOVING AVERAGE COSTING ENGINE
        MigrationStep(
            "MIG-123",
            "Create product_avg_costs table",
            """CREATE TABLE IF NOT EXISTS product_avg_costs (
                id INT AUTO_INCREMENT PRIMARY KEY,
                store_id INT NOT NULL,
                product_id INT NOT NULL,
                qty_on_hand INT NOT NULL DEFAULT 0,
                avg_cost DECIMAL(15,4) NOT NULL DEFAULT 0.0000,
                total_value DECIMAL(15,2) NOT NULL DEFAULT 0.00,
                updated_at DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
                CONSTRAINT uq_pac_store_product UNIQUE (store_id, product_id),
                INDEX idx_pac_store_prod (store_id, product_id)
            );""",
            dialect="mysql"
        ),
        MigrationStep(
            "MIG-123-SQLITE",
            "Create product_avg_costs table (SQLite)",
            """CREATE TABLE IF NOT EXISTS product_avg_costs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                store_id INTEGER NOT NULL,
                product_id INTEGER NOT NULL,
                qty_on_hand INTEGER NOT NULL DEFAULT 0,
                avg_cost NUMERIC NOT NULL DEFAULT 0.0000,
                total_value NUMERIC NOT NULL DEFAULT 0.00,
                updated_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(store_id, product_id)
            );""",
            dialect="sqlite"
        ),
        MigrationStep("MIG-124", "Add transaction_details.unit_cost", "ALTER TABLE transaction_details ADD COLUMN unit_cost DECIMAL(15,4) NOT NULL DEFAULT 0.0000;"),
        MigrationStep("MIG-125", "Add transaction_details.line_cost", "ALTER TABLE transaction_details ADD COLUMN line_cost DECIMAL(15,2) NOT NULL DEFAULT 0.00;"),
        MigrationStep("MIG-126", "Add stock_movements.unit_cost", "ALTER TABLE stock_movements ADD COLUMN unit_cost DECIMAL(15,4) NOT NULL DEFAULT 0.0000;"),
        MigrationStep("MIG-127", "Bootstrap Moving Average Costs and Historical Transaction Details", _bootstrap_moving_average_costs),

        # 30. General Ledger & Double-Entry Accounting (Milestone 2)
        MigrationStep(
            "MIG-128", 
            "Create accounts table (CoA - MySQL)", 
            """
            CREATE TABLE IF NOT EXISTS accounts (
                id INT PRIMARY KEY AUTO_INCREMENT,
                code VARCHAR(20) NOT NULL UNIQUE,
                name VARCHAR(120) NOT NULL,
                account_type ENUM('ASET','KEWAJIBAN','EKUITAS','PENDAPATAN','BEBAN') NOT NULL,
                normal_balance ENUM('DEBIT','KREDIT') NOT NULL,
                report_group VARCHAR(60) NOT NULL,
                is_cash TINYINT(1) NOT NULL DEFAULT 0,
                is_active TINYINT(1) NOT NULL DEFAULT 1,
                is_system TINYINT(1) NOT NULL DEFAULT 1,
                parent_code VARCHAR(20) NULL,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
            """,
            dialect="mysql"
        ),
        MigrationStep(
            "MIG-128-SQLITE", 
            "Create accounts table (CoA - SQLite)", 
            """
            CREATE TABLE IF NOT EXISTS accounts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                code VARCHAR(20) NOT NULL UNIQUE,
                name VARCHAR(120) NOT NULL,
                account_type VARCHAR(20) NOT NULL,
                normal_balance VARCHAR(10) NOT NULL,
                report_group VARCHAR(60) NOT NULL,
                is_cash INTEGER NOT NULL DEFAULT 0,
                is_active INTEGER NOT NULL DEFAULT 1,
                is_system INTEGER NOT NULL DEFAULT 1,
                parent_code VARCHAR(20) NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            """,
            dialect="sqlite"
        ),
        MigrationStep(
            "MIG-129", 
            "Create journal_entries table (MySQL)", 
            """
            CREATE TABLE IF NOT EXISTS journal_entries (
                id INT PRIMARY KEY AUTO_INCREMENT,
                entry_no VARCHAR(50) NOT NULL UNIQUE,
                store_id INT NOT NULL,
                entry_date DATE NOT NULL,
                period_year INT NOT NULL,
                period_month INT NOT NULL,
                source_type ENUM('EOD_SALES','PURCHASE_RECEIPT','PURCHASE_RETURN','SALES_RETURN','AP_PAYMENT','AR_PAYMENT','CASH_MOVEMENT','STOCK_OPNAME','OPENING_BALANCE','MANUAL_ADJUSTMENT','EOM_CLOSING') NOT NULL,
                source_ref VARCHAR(60) NOT NULL,
                daily_closing_id INT NULL,
                description VARCHAR(255) NOT NULL,
                total_debit DECIMAL(15,2) NOT NULL DEFAULT 0.00,
                total_credit DECIMAL(15,2) NOT NULL DEFAULT 0.00,
                status ENUM('POSTED','REVERSED') NOT NULL DEFAULT 'POSTED',
                is_adjustment TINYINT(1) NOT NULL DEFAULT 0,
                created_by INT NOT NULL,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                UNIQUE KEY uq_je_store_source (store_id, source_type, source_ref),
                INDEX idx_je_period (store_id, period_year, period_month),
                INDEX idx_je_date (store_id, entry_date),
                CONSTRAINT fk_je_store FOREIGN KEY (store_id) REFERENCES warehouses_stores (id),
                CONSTRAINT fk_je_creator FOREIGN KEY (created_by) REFERENCES users (id)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
            """,
            dialect="mysql"
        ),
        MigrationStep(
            "MIG-129-SQLITE", 
            "Create journal_entries table (SQLite)", 
            """
            CREATE TABLE IF NOT EXISTS journal_entries (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                entry_no VARCHAR(50) NOT NULL UNIQUE,
                store_id INTEGER NOT NULL,
                entry_date DATE NOT NULL,
                period_year INTEGER NOT NULL,
                period_month INTEGER NOT NULL,
                source_type VARCHAR(30) NOT NULL,
                source_ref VARCHAR(60) NOT NULL,
                daily_closing_id INTEGER NULL,
                description VARCHAR(255) NOT NULL,
                total_debit DECIMAL(15,2) NOT NULL DEFAULT 0.00,
                total_credit DECIMAL(15,2) NOT NULL DEFAULT 0.00,
                status VARCHAR(20) NOT NULL DEFAULT 'POSTED',
                is_adjustment INTEGER NOT NULL DEFAULT 0,
                created_by INTEGER NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                UNIQUE (store_id, source_type, source_ref)
            );
            """,
            dialect="sqlite"
        ),
        MigrationStep(
            "MIG-130", 
            "Create journal_lines table (MySQL)", 
            """
            CREATE TABLE IF NOT EXISTS journal_lines (
                id INT PRIMARY KEY AUTO_INCREMENT,
                journal_entry_id INT NOT NULL,
                account_id INT NOT NULL,
                store_id INT NOT NULL,
                debit DECIMAL(15,2) NOT NULL DEFAULT 0.00,
                credit DECIMAL(15,2) NOT NULL DEFAULT 0.00,
                description VARCHAR(255) NULL,
                INDEX idx_jl_entry (journal_entry_id),
                INDEX idx_jl_account (account_id, store_id),
                CONSTRAINT fk_jl_entry FOREIGN KEY (journal_entry_id) REFERENCES journal_entries (id) ON DELETE CASCADE,
                CONSTRAINT fk_jl_account FOREIGN KEY (account_id) REFERENCES accounts (id),
                CONSTRAINT fk_jl_store FOREIGN KEY (store_id) REFERENCES warehouses_stores (id)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
            """,
            dialect="mysql"
        ),
        MigrationStep(
            "MIG-130-SQLITE", 
            "Create journal_lines table (SQLite)", 
            """
            CREATE TABLE IF NOT EXISTS journal_lines (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                journal_entry_id INTEGER NOT NULL,
                account_id INTEGER NOT NULL,
                store_id INTEGER NOT NULL,
                debit DECIMAL(15,2) NOT NULL DEFAULT 0.00,
                credit DECIMAL(15,2) NOT NULL DEFAULT 0.00,
                description VARCHAR(255) NULL
            );
            """,
            dialect="sqlite"
        ),
        MigrationStep("MIG-131", "Seed Default Chart of Accounts", _seed_chart_of_accounts_action),
        # 26. ⚡ SHIFT-RECON: Auto-Close & Supervisor Reconciliation Tracking
        MigrationStep("MIG-132", "Add shift_logs.is_auto_closed", "ALTER TABLE shift_logs ADD COLUMN is_auto_closed TINYINT(1) NOT NULL DEFAULT 0;"),
        MigrationStep("MIG-133", "Add shift_logs.is_reconciled", "ALTER TABLE shift_logs ADD COLUMN is_reconciled TINYINT(1) NOT NULL DEFAULT 0;"),
        MigrationStep("MIG-134", "Add shift_logs.reconciled_by", "ALTER TABLE shift_logs ADD COLUMN reconciled_by INT NULL;"),
        MigrationStep("MIG-135", "Add shift_logs.reconciled_at", "ALTER TABLE shift_logs ADD COLUMN reconciled_at DATETIME NULL;"),
        MigrationStep("MIG-136", "Add shift_logs.reconciliation_note", "ALTER TABLE shift_logs ADD COLUMN reconciliation_note TEXT NULL;"),
        # 27. ⚡ VOUCHER-UNIQUE: Unique index pada nomor bukti kas (voucher_no)
        MigrationStep(
            "MIG-137",
            "Add unique index to cash_movements.voucher_no (MySQL)",
            "ALTER TABLE cash_movements ADD UNIQUE INDEX uq_cash_movements_voucher_no (voucher_no);",
            dialect="mysql"
        ),
        MigrationStep(
            "MIG-137-SQLITE",
            "Add unique index to cash_movements.voucher_no (SQLite)",
            "CREATE UNIQUE INDEX IF NOT EXISTS uq_cash_movements_voucher_no ON cash_movements (voucher_no);",
            dialect="sqlite"
        ),
        # 28. ⚡ KKSO-SECURITY: Temporary session token for Mobile LAN Opname
        MigrationStep("MIG-138", "Add stock_opname_sessions.session_token", "ALTER TABLE stock_opname_sessions ADD COLUMN session_token VARCHAR(64) NULL;"),
        # 29. ⚡ KKSO-UNIQUE: Unique index pada nomor KKSO (opname_no)
        MigrationStep(
            "MIG-139",
            "Add unique index to stock_opname_sessions.opname_no (MySQL)",
            "ALTER TABLE stock_opname_sessions ADD UNIQUE INDEX uq_stock_opname_sessions_opname_no (opname_no);",
            dialect="mysql"
        ),
        MigrationStep(
            "MIG-139-SQLITE",
            "Add unique index to stock_opname_sessions.opname_no (SQLite)",
            "CREATE UNIQUE INDEX IF NOT EXISTS uq_stock_opname_sessions_opname_no ON stock_opname_sessions (opname_no);",
            dialect="sqlite"
        ),
        # 30. ⚡ PR-PO-IDEMPOTENCY: Idempotency keys untuk Purchase Request dan Purchase Order
        MigrationStep("MIG-140", "Add purchase_requests.idempotency_key", "ALTER TABLE purchase_requests ADD COLUMN idempotency_key VARCHAR(64) NULL;"),
        MigrationStep("MIG-141", "Create unique index uq_pr_idempotency", "CREATE UNIQUE INDEX uq_pr_idempotency ON purchase_requests (idempotency_key);"),
        MigrationStep("MIG-142", "Add purchase_orders.idempotency_key", "ALTER TABLE purchase_orders ADD COLUMN idempotency_key VARCHAR(64) NULL;"),
        MigrationStep("MIG-143", "Create unique index uq_po_idempotency", "CREATE UNIQUE INDEX uq_po_idempotency ON purchase_orders (idempotency_key);"),
        # 31. ⚡ AP-RETURN-DEDUCTION: Field terpisah pemotongan retur pada Utang Usaha (Accounts Payable)
        MigrationStep("MIG-144", "Add accounts_payable.return_deduction_amount", "ALTER TABLE accounts_payable ADD COLUMN return_deduction_amount NUMERIC(15, 2) DEFAULT 0.00 NOT NULL;"),
        # 32. ⚡ AUDIT-M3: Kolom is_reward pada transaction_details (S2)
        MigrationStep("MIG-145", "Add transaction_details.is_reward", "ALTER TABLE transaction_details ADD COLUMN is_reward TINYINT(1) NOT NULL DEFAULT 0;"),
        # 33. ⚡ QRIS / EDC REFERENCE NO (RRN): Nomor referensi pembayaran non-tunai
        MigrationStep("MIG-146", "Add transactions.reference_no", "ALTER TABLE transactions ADD COLUMN reference_no VARCHAR(100) NULL;"),
        # 34. ⚡ PROCUREMENT-PPN-DPP: Sinkronisasi Nilai DPP & PPN pada alur pengadaan (PR, PO, BPB)
        MigrationStep("MIG-147", "Add purchase_orders.tax_percent", "ALTER TABLE purchase_orders ADD COLUMN tax_percent DECIMAL(5,2) NOT NULL DEFAULT 0.00;"),
        MigrationStep("MIG-148", "Add purchase_orders.dpp", "ALTER TABLE purchase_orders ADD COLUMN dpp DECIMAL(15,2) NOT NULL DEFAULT 0.00;"),
        MigrationStep("MIG-149", "Add purchase_order_details.tax_amount", "ALTER TABLE purchase_order_details ADD COLUMN tax_amount DECIMAL(15,2) NOT NULL DEFAULT 0.00;"),
        MigrationStep("MIG-150", "Add goods_receipts.dpp", "ALTER TABLE goods_receipts ADD COLUMN dpp DECIMAL(15,2) NOT NULL DEFAULT 0.00;"),
        MigrationStep("MIG-151", "Add goods_receipt_details.tax_amount", "ALTER TABLE goods_receipt_details ADD COLUMN tax_amount DECIMAL(15,2) NOT NULL DEFAULT 0.00;"),
        MigrationStep("MIG-152", "Add purchase_requests.subtotal", "ALTER TABLE purchase_requests ADD COLUMN subtotal DECIMAL(15,2) NOT NULL DEFAULT 0.00;"),
        MigrationStep("MIG-153", "Add purchase_requests.dpp", "ALTER TABLE purchase_requests ADD COLUMN dpp DECIMAL(15,2) NOT NULL DEFAULT 0.00;"),
        MigrationStep("MIG-154", "Add purchase_requests.tax_amount", "ALTER TABLE purchase_requests ADD COLUMN tax_amount DECIMAL(15,2) NOT NULL DEFAULT 0.00;"),
        MigrationStep("MIG-155", "Add purchase_requests.grand_total", "ALTER TABLE purchase_requests ADD COLUMN grand_total DECIMAL(15,2) NOT NULL DEFAULT 0.00;"),
        # 35. ⚡ PROCUREMENT-REFERENCE-NO: Kolom nomor referensi eksplisit pada PO (pr_no) dan BPB (po_no)
        MigrationStep("MIG-156", "Add purchase_orders.pr_no", "ALTER TABLE purchase_orders ADD COLUMN pr_no VARCHAR(50) NULL;"),
        MigrationStep("MIG-157", "Create index idx_po_pr_no", "CREATE INDEX idx_po_pr_no ON purchase_orders (pr_no);"),
        MigrationStep("MIG-158", "Add goods_receipts.po_no", "ALTER TABLE goods_receipts ADD COLUMN po_no VARCHAR(50) NULL;"),
        MigrationStep("MIG-159", "Create index idx_gr_po_no", "CREATE INDEX idx_gr_po_no ON goods_receipts (po_no);"),
        MigrationStep("MIG-160", "Backfill purchase_orders.pr_no from purchase_requests", "UPDATE purchase_orders SET pr_no = (SELECT request_no FROM purchase_requests WHERE purchase_requests.id = purchase_orders.request_id) WHERE request_id IS NOT NULL AND (pr_no IS NULL OR pr_no = '');"),
        MigrationStep("MIG-161", "Backfill goods_receipts.po_no from purchase_orders", "UPDATE goods_receipts SET po_no = (SELECT po_no FROM purchase_orders WHERE purchase_orders.id = goods_receipts.po_id) WHERE po_id IS NOT NULL AND (po_no IS NULL OR po_no = '');"),
        MigrationStep("MIG-162", "Seed account 1401 PPN Masukan and remap historical BPB/Return VAT lines from 1502", _migrate_ppn_masukan_account_1401),
        # 36. ⚡ SPLIT-BILL-001: Dukungan Pembayaran Split Bill Multi-Metode pada POS
        MigrationStep(
            "MIG-163",
            "Extend transactions.payment_method ENUM with SPLIT (MySQL)",
            "ALTER TABLE transactions MODIFY COLUMN payment_method ENUM('CASH','QRIS','DEBIT','CREDIT','SPLIT') NOT NULL;",
            dialect="mysql"
        ),
        MigrationStep(
            "MIG-164",
            "Create transaction_payments table for Split Bill (MySQL)",
            """
            CREATE TABLE IF NOT EXISTS transaction_payments (
                id INT PRIMARY KEY AUTO_INCREMENT,
                transaction_id INT NOT NULL,
                payment_method ENUM('CASH','QRIS','DEBIT','CREDIT','SPLIT') NOT NULL,
                amount DECIMAL(15,2) NOT NULL DEFAULT 0.00,
                pay_amount DECIMAL(15,2) NOT NULL DEFAULT 0.00,
                reference_no VARCHAR(100) NULL,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                INDEX idx_tp_trx (transaction_id),
                CONSTRAINT fk_tp_trx FOREIGN KEY (transaction_id) REFERENCES transactions (id) ON DELETE CASCADE
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
            """,
            dialect="mysql"
        ),
        MigrationStep(
            "MIG-164-SQLITE",
            "Create transaction_payments table for Split Bill (SQLite)",
            """
            CREATE TABLE IF NOT EXISTS transaction_payments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                transaction_id INTEGER NOT NULL,
                payment_method VARCHAR(20) NOT NULL,
                amount DECIMAL(15,2) NOT NULL DEFAULT 0.00,
                pay_amount DECIMAL(15,2) NOT NULL DEFAULT 0.00,
                reference_no VARCHAR(100) NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            """,
            dialect="sqlite"
        ),
        MigrationStep(
            "MIG-165-MYSQL",
            "Add batch_no and expiry_date to goods_receipt_details (MySQL)",
            """
            ALTER TABLE goods_receipt_details
            ADD COLUMN batch_no VARCHAR(50) NULL,
            ADD COLUMN expiry_date DATE NULL,
            ADD INDEX idx_grd_expiry (expiry_date),
            ADD INDEX idx_grd_batch (batch_no);
            """,
            dialect="mysql"
        ),
        MigrationStep(
            "MIG-165-SQLITE",
            "Add batch_no and expiry_date to goods_receipt_details (SQLite)",
            """
            ALTER TABLE goods_receipt_details ADD COLUMN batch_no VARCHAR(50) NULL;
            """,
            dialect="sqlite"
        ),
        MigrationStep(
            "MIG-165-SQLITE-2",
            "Add expiry_date to goods_receipt_details (SQLite)",
            """
            ALTER TABLE goods_receipt_details ADD COLUMN expiry_date DATE NULL;
            """,
            dialect="sqlite"
        ),
        # 37. ⚡ DECIMAL-QUANTITY: Dukungan Kuantitas Desimal 3 Angka di Belakang Koma (Barang Curah / Timbangan)
        MigrationStep(
            "MIG-166",
            "Modify transaction_details.qty to DECIMAL(12, 3)",
            "ALTER TABLE transaction_details MODIFY COLUMN qty DECIMAL(12, 3) NOT NULL;",
            dialect="mysql"
        ),
        MigrationStep(
            "MIG-167",
            "Modify product_stocks.stock_qty to DECIMAL(12, 3)",
            "ALTER TABLE product_stocks MODIFY COLUMN stock_qty DECIMAL(12, 3) NOT NULL DEFAULT 0.000;",
            dialect="mysql"
        ),
        MigrationStep(
            "MIG-168",
            "Modify stock_movements.qty to DECIMAL(12, 3)",
            "ALTER TABLE stock_movements MODIFY COLUMN qty DECIMAL(12, 3) NOT NULL;",
            dialect="mysql"
        ),
        MigrationStep(
            "MIG-169",
            "Modify product_avg_costs.qty_on_hand to DECIMAL(12, 3)",
            "ALTER TABLE product_avg_costs MODIFY COLUMN qty_on_hand DECIMAL(12, 3) NOT NULL DEFAULT 0.000;",
            dialect="mysql"
        ),
        MigrationStep(
            "MIG-170",
            "Modify goods_receipt_details.received_qty to DECIMAL(12, 3)",
            "ALTER TABLE goods_receipt_details MODIFY COLUMN received_qty DECIMAL(12, 3) NOT NULL;",
            dialect="mysql"
        ),
        MigrationStep(
            "MIG-171",
            "Modify purchase_order_details.ordered_qty and received_qty to DECIMAL(12, 3)",
            "ALTER TABLE purchase_order_details MODIFY COLUMN ordered_qty DECIMAL(12, 3) NOT NULL, MODIFY COLUMN received_qty DECIMAL(12, 3) NOT NULL DEFAULT 0.000;",
            dialect="mysql"
        ),
        MigrationStep(
            "MIG-172",
            "Modify purchase_return_details.return_qty to DECIMAL(12, 3)",
            "ALTER TABLE purchase_return_details MODIFY COLUMN return_qty DECIMAL(12, 3) NOT NULL;",
            dialect="mysql"
        ),
        MigrationStep(
            "MIG-173",
            "Modify sales_return_details.return_qty to DECIMAL(12, 3)",
            "ALTER TABLE sales_return_details MODIFY COLUMN return_qty DECIMAL(12, 3) NOT NULL;",
            dialect="mysql"
        ),
        MigrationStep(
            "MIG-174",
            "Modify daily_stock_balances qty columns to DECIMAL(12, 3)",
            """
            ALTER TABLE daily_stock_balances
                MODIFY COLUMN opening_qty DECIMAL(12, 3) NOT NULL DEFAULT 0.000,
                MODIFY COLUMN purchase_qty DECIMAL(12, 3) NOT NULL DEFAULT 0.000,
                MODIFY COLUMN sales_return_qty DECIMAL(12, 3) NOT NULL DEFAULT 0.000,
                MODIFY COLUMN opname_surplus_qty DECIMAL(12, 3) NOT NULL DEFAULT 0.000,
                MODIFY COLUMN transfer_in_qty DECIMAL(12, 3) NOT NULL DEFAULT 0.000,
                MODIFY COLUMN other_in_qty DECIMAL(12, 3) NOT NULL DEFAULT 0.000,
                MODIFY COLUMN total_in_qty DECIMAL(12, 3) NOT NULL DEFAULT 0.000,
                MODIFY COLUMN sales_qty DECIMAL(12, 3) NOT NULL DEFAULT 0.000,
                MODIFY COLUMN purchase_return_qty DECIMAL(12, 3) NOT NULL DEFAULT 0.000,
                MODIFY COLUMN damage_loss_qty DECIMAL(12, 3) NOT NULL DEFAULT 0.000,
                MODIFY COLUMN opname_deficit_qty DECIMAL(12, 3) NOT NULL DEFAULT 0.000,
                MODIFY COLUMN transfer_out_qty DECIMAL(12, 3) NOT NULL DEFAULT 0.000,
                MODIFY COLUMN other_out_qty DECIMAL(12, 3) NOT NULL DEFAULT 0.000,
                MODIFY COLUMN total_out_qty DECIMAL(12, 3) NOT NULL DEFAULT 0.000,
                MODIFY COLUMN closing_qty DECIMAL(12, 3) NOT NULL DEFAULT 0.000;
            """,
            dialect="mysql"
        ),
        MigrationStep(
            "MIG-175",
            "Modify stock_opname_items qty columns to DECIMAL(12, 3)",
            """
            ALTER TABLE stock_opname_items
                MODIFY COLUMN captured_system_stock DECIMAL(12, 3) NOT NULL DEFAULT 0.000,
                MODIFY COLUMN initial_physical_qty_display DECIMAL(12, 3) NOT NULL DEFAULT 0.000,
                MODIFY COLUMN initial_physical_qty_warehouse DECIMAL(12, 3) NOT NULL DEFAULT 0.000,
                MODIFY COLUMN initial_total_physical_qty DECIMAL(12, 3) NOT NULL DEFAULT 0.000,
                MODIFY COLUMN physical_qty_display DECIMAL(12, 3) NOT NULL DEFAULT 0.000,
                MODIFY COLUMN physical_qty_warehouse DECIMAL(12, 3) NOT NULL DEFAULT 0.000,
                MODIFY COLUMN total_physical_qty DECIMAL(12, 3) NOT NULL DEFAULT 0.000,
                MODIFY COLUMN sales_out_qty DECIMAL(12, 3) NOT NULL DEFAULT 0.000,
                MODIFY COLUMN received_in_qty DECIMAL(12, 3) NOT NULL DEFAULT 0.000,
                MODIFY COLUMN adjusted_system_stock DECIMAL(12, 3) NOT NULL DEFAULT 0.000,
                MODIFY COLUMN difference_qty DECIMAL(12, 3) NOT NULL DEFAULT 0.000;
            """,
            dialect="mysql"
        ),
        MigrationStep(
            "MIG-176",
            "Modify promotions.min_purchase_qty and reward_qty to DECIMAL(12, 3)",
            """
            ALTER TABLE promotions
                MODIFY COLUMN min_purchase_qty DECIMAL(12, 3) NOT NULL DEFAULT 1.000,
                MODIFY COLUMN reward_qty DECIMAL(12, 3) NOT NULL DEFAULT 1.000;
            """,
            dialect="mysql"
        ),
        MigrationStep(
            "MIG-177",
            "Add token_version to users table for server-side token revocation on logout",
            """
            ALTER TABLE users ADD COLUMN token_version INT NOT NULL DEFAULT 1;
            """,
            dialect="mysql"
        ),
        MigrationStep(
            "MIG-178",
            "Create category_audit_logs table for audit trail of category and bulk PPN mutations",
            """
            CREATE TABLE IF NOT EXISTS category_audit_logs (
                id INT AUTO_INCREMENT PRIMARY KEY,
                category_id INT NULL,
                action VARCHAR(50) NOT NULL,
                field_name VARCHAR(50) NULL,
                old_value VARCHAR(255) NULL,
                new_value VARCHAR(255) NULL,
                user_id INT NULL,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                INDEX ix_cat_audit_cat_id (category_id),
                FOREIGN KEY (category_id) REFERENCES categories(id) ON DELETE SET NULL,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE SET NULL
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
            """,
            dialect="mysql"
        ),
        MigrationStep(
            "MIG-178-sqlite",
            "Create category_audit_logs table for audit trail in SQLite",
            """
            CREATE TABLE IF NOT EXISTS category_audit_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                category_id INTEGER NULL,
                action VARCHAR(50) NOT NULL,
                field_name VARCHAR(50) NULL,
                old_value VARCHAR(255) NULL,
                new_value VARCHAR(255) NULL,
                user_id INTEGER NULL,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (category_id) REFERENCES categories(id),
                FOREIGN KEY (user_id) REFERENCES users(id)
            );
            """,
            dialect="sqlite"
        ),
        MigrationStep(
            "MIG-179",
            "Add buy_price and subtotal to purchase_request_details (MySQL)",
            """
            ALTER TABLE purchase_request_details
                ADD COLUMN buy_price DECIMAL(15,2) NOT NULL DEFAULT 0.00,
                ADD COLUMN subtotal DECIMAL(15,2) NOT NULL DEFAULT 0.00;
            """,
            dialect="mysql"
        ),
        MigrationStep("MIG-179-SQLITE-1", "Add buy_price to purchase_request_details (SQLite)", "ALTER TABLE purchase_request_details ADD COLUMN buy_price NUMERIC(15,2) NOT NULL DEFAULT 0.00;", dialect="sqlite"),
        MigrationStep("MIG-179-SQLITE-2", "Add subtotal to purchase_request_details (SQLite)", "ALTER TABLE purchase_request_details ADD COLUMN subtotal NUMERIC(15,2) NOT NULL DEFAULT 0.00;", dialect="sqlite"),
        MigrationStep(
            "MIG-180",
            "Modify purchase_request_details quantities to DECIMAL(12, 3)",
            """
            ALTER TABLE purchase_request_details
                MODIFY COLUMN requested_qty DECIMAL(12, 3) NOT NULL,
                MODIFY COLUMN approved_qty DECIMAL(12, 3) NOT NULL DEFAULT 0.000;
            """,
            dialect="mysql"
        ),
        MigrationStep("MIG-181", "Add receivable_installments.bank_name", "ALTER TABLE receivable_installments ADD COLUMN bank_name VARCHAR(50) NULL;"),
        MigrationStep("MIG-182", "Add accounts_receivable.return_deduction_amount", "ALTER TABLE accounts_receivable ADD COLUMN return_deduction_amount NUMERIC(15, 2) DEFAULT 0.00 NOT NULL;"),
        MigrationStep("MIG-183", "Add products.tier_silver_min_qty", "ALTER TABLE products ADD COLUMN tier_silver_min_qty INT NOT NULL DEFAULT 0;"),
        MigrationStep("MIG-184", "Add products.tier_silver_price", "ALTER TABLE products ADD COLUMN tier_silver_price DECIMAL(15, 2) NOT NULL DEFAULT 0.00;"),
        MigrationStep("MIG-185", "Add products.tier_gold_min_qty", "ALTER TABLE products ADD COLUMN tier_gold_min_qty INT NOT NULL DEFAULT 0;"),
        MigrationStep("MIG-186", "Add products.tier_gold_price", "ALTER TABLE products ADD COLUMN tier_gold_price DECIMAL(15, 2) NOT NULL DEFAULT 0.00;"),
        MigrationStep("MIG-187", "Add products.tier_platinum_min_qty", "ALTER TABLE products ADD COLUMN tier_platinum_min_qty INT NOT NULL DEFAULT 0;"),
        MigrationStep("MIG-188", "Add products.tier_platinum_price", "ALTER TABLE products ADD COLUMN tier_platinum_price DECIMAL(15, 2) NOT NULL DEFAULT 0.00;"),
        MigrationStep("MIG-189", "Add dashboard_analytics permission to Cashier role", _add_cashier_dashboard_permission),
        MigrationStep("MIG-190", "Add sales_returns.refund_method", "ALTER TABLE sales_returns ADD COLUMN refund_method VARCHAR(20) NOT NULL DEFAULT 'CASH';"),
        MigrationStep("MIG-191", "Add goods_receipts.is_cash_settlement", "ALTER TABLE goods_receipts ADD COLUMN is_cash_settlement TINYINT(1) NOT NULL DEFAULT 0;"),
        MigrationStep("MIG-192", "Add sales_return_details.unit_cost", "ALTER TABLE sales_return_details ADD COLUMN unit_cost DECIMAL(15, 4) NOT NULL DEFAULT 0.0000;"),
        MigrationStep("MIG-193", "Add sales_return_details.line_cost", "ALTER TABLE sales_return_details ADD COLUMN line_cost DECIMAL(15, 2) NOT NULL DEFAULT 0.00;"),
        MigrationStep("MIG-194", "Add roles.is_manager", "ALTER TABLE roles ADD COLUMN is_manager TINYINT(1) NOT NULL DEFAULT 0;"),
        MigrationStep("MIG-195", "Flag default Admin/Supervisor/Owner roles as manager", "UPDATE roles SET is_manager = 1 WHERE LOWER(name) IN ('admin', 'supervisor', 'owner');"),
        MigrationStep("MIG-196", "Add customers.spend_per_point", "ALTER TABLE customers ADD COLUMN spend_per_point DECIMAL(15, 2) NOT NULL DEFAULT 10000.00;"),
        MigrationStep("MIG-197", "Add warehouses_stores.logo", "ALTER TABLE warehouses_stores ADD COLUMN logo TEXT NULL;"),
        MigrationStep("MIG-198", "Add idx_mov_from_store_created on stock_movements", "CREATE INDEX idx_mov_from_store_created ON stock_movements (from_store_id, created_at DESC);"),
        MigrationStep("MIG-199", "Add idx_mov_to_store_created on stock_movements", "CREATE INDEX idx_mov_to_store_created ON stock_movements (to_store_id, created_at DESC);"),
        MigrationStep("MIG-200", "Add idx_shift_store_start on shift_logs", "CREATE INDEX idx_shift_store_start ON shift_logs (store_id, start_time DESC);"),
        MigrationStep("MIG-201", "Add idx_je_store_status_date on journal_entries", "CREATE INDEX idx_je_store_status_date ON journal_entries (store_id, status, entry_date);"),
        MigrationStep("MIG-202", "Add idx_mov_ref_type on stock_movements", "CREATE INDEX idx_mov_ref_type ON stock_movements (reference_no, movement_type);"),
        MigrationStep("MIG-203", "Add idx_trx_store_pay_created on transactions", "CREATE INDEX idx_trx_store_pay_created ON transactions (store_id, payment_method, created_at);"),
        MigrationStep("MIG-204", "Add idx_shift_user_status on shift_logs", "CREATE INDEX idx_shift_user_status ON shift_logs (user_id, status);"),
        MigrationStep("MIG-205", "Add idx_shift_store_status_date on shift_logs", "CREATE INDEX idx_shift_store_status_date ON shift_logs (store_id, status, start_time);"),
        MigrationStep("MIG-206", "Add idx_shift_auto_closed_reconciled on shift_logs", "CREATE INDEX idx_shift_auto_closed_reconciled ON shift_logs (is_auto_closed, is_reconciled);"),
        MigrationStep("MIG-207", "Add idx_trx_shift_id on transactions", "CREATE INDEX idx_trx_shift_id ON transactions (shift_id);"),
        MigrationStep("MIG-208", "Add idx_td_prod_trx on transaction_details", "CREATE INDEX idx_td_prod_trx ON transaction_details (product_id, transaction_id);"),
        MigrationStep("MIG-209", "Add idx_cash_mov_shift_id on cash_movements", "CREATE INDEX idx_cash_mov_shift_id ON cash_movements (shift_id);"),
        MigrationStep(
            "MIG-210",
            "Create fixed_assets table for Fixed Asset Register (MySQL)",
            """
            CREATE TABLE IF NOT EXISTS fixed_assets (
                id INT AUTO_INCREMENT PRIMARY KEY,
                store_id INT NOT NULL,
                asset_code VARCHAR(32) NOT NULL,
                name VARCHAR(128) NOT NULL,
                brand VARCHAR(64) NULL,
                model_type VARCHAR(64) NULL,
                category VARCHAR(64) NOT NULL DEFAULT 'Peralatan',
                acquisition_date DATE NOT NULL,
                acquisition_cost DECIMAL(15, 2) NOT NULL DEFAULT 0.00,
                useful_life_months INT NOT NULL DEFAULT 48,
                salvage_value DECIMAL(15, 2) NOT NULL DEFAULT 0.00,
                depreciation_method VARCHAR(32) NOT NULL DEFAULT 'STRAIGHT_LINE',
                accumulated_depreciation DECIMAL(15, 2) NOT NULL DEFAULT 0.00,
                book_value DECIMAL(15, 2) NOT NULL DEFAULT 0.00,
                status VARCHAR(24) NOT NULL DEFAULT 'ACTIVE',
                last_depreciation_date DATE NULL,
                notes TEXT NULL,
                created_by INT NULL,
                created_at DATETIME NULL,
                updated_at DATETIME NULL,
                UNIQUE KEY uq_fixed_assets_code (asset_code),
                INDEX idx_fa_store_status (store_id, status),
                INDEX idx_fa_category (store_id, category)
            );
            """,
            dialect="mysql"
        ),
        MigrationStep(
            "MIG-210-SQLITE",
            "Create fixed_assets table for Fixed Asset Register (SQLite)",
            """
            CREATE TABLE IF NOT EXISTS fixed_assets (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                store_id INTEGER NOT NULL,
                asset_code VARCHAR(32) NOT NULL UNIQUE,
                name VARCHAR(128) NOT NULL,
                brand VARCHAR(64),
                model_type VARCHAR(64),
                category VARCHAR(64) NOT NULL DEFAULT 'Peralatan',
                acquisition_date DATE NOT NULL,
                acquisition_cost NUMERIC(15, 2) NOT NULL DEFAULT 0.00,
                useful_life_months INTEGER NOT NULL DEFAULT 48,
                salvage_value NUMERIC(15, 2) NOT NULL DEFAULT 0.00,
                depreciation_method VARCHAR(32) NOT NULL DEFAULT 'STRAIGHT_LINE',
                accumulated_depreciation NUMERIC(15, 2) NOT NULL DEFAULT 0.00,
                book_value NUMERIC(15, 2) NOT NULL DEFAULT 0.00,
                status VARCHAR(24) NOT NULL DEFAULT 'ACTIVE',
                last_depreciation_date DATE,
                notes TEXT,
                created_by INTEGER,
                created_at DATETIME,
                updated_at DATETIME
            );
            """,
            dialect="sqlite"
        ),
        MigrationStep(
            "MIG-211",
            "Create employee_attendances table for Staff Attendance QR Scan (MySQL)",
            """
            CREATE TABLE IF NOT EXISTS employee_attendances (
                id INT AUTO_INCREMENT PRIMARY KEY,
                store_id INT NOT NULL,
                user_id INT NOT NULL,
                attendance_date DATE NOT NULL,
                check_in_time DATETIME NULL,
                check_out_time DATETIME NULL,
                work_duration_minutes INT NOT NULL DEFAULT 0,
                status VARCHAR(32) NOT NULL DEFAULT 'PRESENT',
                notes VARCHAR(255) NULL,
                created_at DATETIME NULL,
                updated_at DATETIME NULL,
                UNIQUE KEY uq_user_attendance_date (user_id, attendance_date),
                INDEX idx_att_store_date (store_id, attendance_date),
                INDEX idx_att_user (user_id)
            );
            """,
            dialect="mysql"
        ),
        MigrationStep(
            "MIG-211-SQLITE",
            "Create employee_attendances table for Staff Attendance QR Scan (SQLite)",
            """
            CREATE TABLE IF NOT EXISTS employee_attendances (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                store_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                attendance_date DATE NOT NULL,
                check_in_time DATETIME,
                check_out_time DATETIME,
                work_duration_minutes INTEGER NOT NULL DEFAULT 0,
                status VARCHAR(32) NOT NULL DEFAULT 'PRESENT',
                notes VARCHAR(255),
                created_at DATETIME,
                updated_at DATETIME,
                UNIQUE (user_id, attendance_date)
            );
            """,
            dialect="sqlite"
        ),
        MigrationStep(
            "MIG-212",
            "Add nik column to users table (MySQL)",
            "ALTER TABLE users ADD COLUMN nik VARCHAR(30) NULL AFTER username;",
            dialect="mysql"
        ),
        MigrationStep(
            "MIG-212-SQLITE",
            "Add nik column to users table (SQLite)",
            "ALTER TABLE users ADD COLUMN nik VARCHAR(30);",
            dialect="sqlite"
        ),
        MigrationStep(
            "MIG-213",
            "Alter users.nik to BIGINT NULL (MySQL)",
            "ALTER TABLE users MODIFY COLUMN nik BIGINT NULL;",
            dialect="mysql"
        ),
        MigrationStep(
            "MIG-213-IDX",
            "Add unique index uq_users_nik on users (MySQL)",
            "ALTER TABLE users ADD UNIQUE INDEX uq_users_nik (nik);",
            dialect="mysql"
        ),
        MigrationStep(
            "MIG-213-SQLITE-IDX",
            "Add unique index uq_users_nik on users (SQLite)",
            "CREATE UNIQUE INDEX IF NOT EXISTS uq_users_nik ON users (nik);",
            dialect="sqlite"
        ),
        MigrationStep(
            "MIG-214",
            "Backfill numeric auto-increment NIK (YYYYMM####) for existing users",
            _backfill_user_niks
        ),
        MigrationStep(
            "MIG-215",
            "Create employee_schedules table for Shift Roster Management (MySQL)",
            """
            CREATE TABLE IF NOT EXISTS employee_schedules (
                id INT AUTO_INCREMENT PRIMARY KEY,
                store_id INT NOT NULL,
                user_id INT NOT NULL,
                schedule_date DATE NOT NULL,
                shift_name VARCHAR(50) NOT NULL DEFAULT 'Shift 1 (Pagi)',
                start_time VARCHAR(8) NOT NULL DEFAULT '07:00:00',
                end_time VARCHAR(8) NOT NULL DEFAULT '15:00:00',
                grace_period_minutes INT NOT NULL DEFAULT 5,
                notes VARCHAR(255) NULL,
                created_at DATETIME NULL,
                updated_at DATETIME NULL,
                UNIQUE KEY uq_user_schedule_date (user_id, schedule_date),
                INDEX idx_sch_store_date (store_id, schedule_date),
                INDEX idx_sch_user_date (user_id, schedule_date)
            );
            """,
            dialect="mysql"
        ),
        MigrationStep(
            "MIG-215-SQLITE",
            "Create employee_schedules table for Shift Roster Management (SQLite)",
            """
            CREATE TABLE IF NOT EXISTS employee_schedules (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                store_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                schedule_date DATE NOT NULL,
                shift_name VARCHAR(50) NOT NULL DEFAULT 'Shift 1 (Pagi)',
                start_time VARCHAR(8) NOT NULL DEFAULT '07:00:00',
                end_time VARCHAR(8) NOT NULL DEFAULT '15:00:00',
                grace_period_minutes INTEGER NOT NULL DEFAULT 5,
                notes VARCHAR(255),
                created_at DATETIME,
                updated_at DATETIME,
                UNIQUE (user_id, schedule_date)
            );
            """,
            dialect="sqlite"
        ),
        MigrationStep(
            "MIG-216-A",
            "Add late_minutes to employee_attendances (MySQL)",
            "ALTER TABLE employee_attendances ADD COLUMN late_minutes INT NOT NULL DEFAULT 0;",
            dialect="mysql"
        ),
        MigrationStep(
            "MIG-216-B",
            "Add shift_name to employee_attendances (MySQL)",
            "ALTER TABLE employee_attendances ADD COLUMN shift_name VARCHAR(50) NULL;",
            dialect="mysql"
        ),
        MigrationStep(
            "MIG-216-A-SQLITE",
            "Add late_minutes to employee_attendances (SQLite)",
            "ALTER TABLE employee_attendances ADD COLUMN late_minutes INTEGER NOT NULL DEFAULT 0;",
            dialect="sqlite"
        ),
        MigrationStep(
            "MIG-216-B-SQLITE",
            "Add shift_name to employee_attendances (SQLite)",
            "ALTER TABLE employee_attendances ADD COLUMN shift_name VARCHAR(50);",
            dialect="sqlite"
        ),
        MigrationStep(
            "MIG-217-STATUS",
            "Widen fixed_assets.status enum/varchar to support DAMAGED, LOST, SOLD (MySQL)",
            "ALTER TABLE fixed_assets MODIFY COLUMN status VARCHAR(32) NOT NULL DEFAULT 'ACTIVE';",
            dialect="mysql"
        ),
        MigrationStep(
            "MIG-218-USER-PHOTO",
            "Add photo column to users for employee ID cards (MySQL)",
            "ALTER TABLE users ADD COLUMN photo LONGTEXT NULL AFTER email;",
            dialect="mysql"
        ),
        MigrationStep(
            "MIG-219-USER-PHOTO-SQLITE",
            "Add photo column to users for employee ID cards (SQLite)",
            "ALTER TABLE users ADD COLUMN photo TEXT;",
            dialect="sqlite"
        ),
        MigrationStep(
            "MIG-220-ATT-STATUS",
            "Widen employee_attendances.status to support LEAVE, PERMIT, SICK, ABSENT (MySQL)",
            "ALTER TABLE employee_attendances MODIFY COLUMN status VARCHAR(32) NOT NULL DEFAULT 'PRESENT';",
            dialect="mysql"
        ),
        MigrationStep(
            "MIG-221-USER-LEAVE-QUOTA-MYSQL",
            "Add annual_leave_quota column to users (MySQL)",
            "ALTER TABLE users ADD COLUMN annual_leave_quota INT NOT NULL DEFAULT 12;",
            dialect="mysql"
        ),
        MigrationStep(
            "MIG-222-USER-LEAVE-QUOTA-SQLITE",
            "Add annual_leave_quota column to users (SQLite)",
            "ALTER TABLE users ADD COLUMN annual_leave_quota INTEGER NOT NULL DEFAULT 12;",
            dialect="sqlite"
        ),
        MigrationStep(
            "MIG-223-SCH-LEAVE-MYSQL",
            "Add leave_id FK column to employee_schedules (MySQL)",
            "ALTER TABLE employee_schedules ADD COLUMN leave_id INT NULL;",
            dialect="mysql"
        ),
        MigrationStep(
            "MIG-224-SCH-LEAVE-SQLITE",
            "Add leave_id FK column to employee_schedules (SQLite)",
            "ALTER TABLE employee_schedules ADD COLUMN leave_id INTEGER NULL;",
            dialect="sqlite"
        ),
        MigrationStep("MIG-225-HR-PERMS", "Sync default HRIS leave/overtime permissions to standard roles", _sync_hris_default_permissions),
        MigrationStep("MIG-226-LOYALTY-POINT-ENUM", "Expand payment_method ENUM values to include POINT", _expand_payment_method_enums_with_point, dialect="mysql"),
        MigrationStep("MIG-227-LOYALTY-POINT-COLS", "Ensure loyalty point redemption columns exist cleanly", _ensure_loyalty_point_columns),
        MigrationStep("MIG-228-LOYALTY-UNIFORM-1000", "Normalize untouched member spend_per_point defaults to uniform 1000.00", _normalize_uniform_point_rate),
        MigrationStep("MIG-229-COA-6106", "Ensure CoA 6106 Beban Penukaran Poin Member is seeded", _ensure_point_expense_account),
        MigrationStep("MIG-230-ROLE-PERMS-RESYNC", "Re-sync default Cashier and HRIS role permissions after json import fix", _resync_default_role_permissions),
        MigrationStep(
            "MIG-231-FIX-DEPR-SOURCE-TYPE",
            "Migrate fixed asset depreciation journals from EOM_CLOSING to MANUAL_ADJUSTMENT",
            _migrate_depreciation_journal_source_type
        ),
        MigrationStep(
            "MIG-232-MONTHLY-QTY-DECIMAL",
            "Modify monthly_stock_balances qty columns to DECIMAL(12, 3)",
            """
            ALTER TABLE monthly_stock_balances
                MODIFY COLUMN opening_qty DECIMAL(12, 3) NOT NULL DEFAULT 0.000,
                MODIFY COLUMN purchase_qty DECIMAL(12, 3) NOT NULL DEFAULT 0.000,
                MODIFY COLUMN sales_return_qty DECIMAL(12, 3) NOT NULL DEFAULT 0.000,
                MODIFY COLUMN opname_surplus_qty DECIMAL(12, 3) NOT NULL DEFAULT 0.000,
                MODIFY COLUMN transfer_in_qty DECIMAL(12, 3) NOT NULL DEFAULT 0.000,
                MODIFY COLUMN other_in_qty DECIMAL(12, 3) NOT NULL DEFAULT 0.000,
                MODIFY COLUMN total_in_qty DECIMAL(12, 3) NOT NULL DEFAULT 0.000,
                MODIFY COLUMN sales_qty DECIMAL(12, 3) NOT NULL DEFAULT 0.000,
                MODIFY COLUMN purchase_return_qty DECIMAL(12, 3) NOT NULL DEFAULT 0.000,
                MODIFY COLUMN damage_loss_qty DECIMAL(12, 3) NOT NULL DEFAULT 0.000,
                MODIFY COLUMN opname_deficit_qty DECIMAL(12, 3) NOT NULL DEFAULT 0.000,
                MODIFY COLUMN transfer_out_qty DECIMAL(12, 3) NOT NULL DEFAULT 0.000,
                MODIFY COLUMN other_out_qty DECIMAL(12, 3) NOT NULL DEFAULT 0.000,
                MODIFY COLUMN total_out_qty DECIMAL(12, 3) NOT NULL DEFAULT 0.000,
                MODIFY COLUMN closing_qty DECIMAL(12, 3) NOT NULL DEFAULT 0.000;
            """,
            dialect="mysql"
        ),
        MigrationStep(
            "MIG-233-FIXED-ASSET-OPNAME",
            "Ensure fixed asset opname session and item tables exist",
            _ensure_fixed_asset_opname_tables
        ),
        MigrationStep(
            "MIG-234-STORE-QRIS-STATIC",
            "Add qris_static_payload column to warehouses_stores for static-to-dynamic QRIS",
            _ensure_store_qris_column
        ),
        MigrationStep(
            "MIG-235-OPNAME-BY-CATEGORY",
            "Expand opname_type enum to include BY_CATEGORY and add target_category_id column",
            _ensure_opname_by_category_schema
        ),
        MigrationStep(
            "MIG-236-USER-FORCE-PW-CHANGE",
            "Add must_change_password column on users for first-login password rotation",
            _ensure_user_force_pw_change_column
        ),
        MigrationStep(
            "MIG-237-REVOKE-CASHIER-WH-ATTENDANCE",
            "Remove elevated attendance_manage permission from default Cashier and Warehouse roles",
            _revoke_cashier_wh_attendance_manage
        ),
        MigrationStep(
            "MIG-238-TELEGRAM-BOT-TABLES",
            "Ensure interactive Telegram bot config, binding, OTP pairing, and audit tables exist",
            _ensure_telegram_bot_tables
        ),
        MigrationStep(
            "MIG-239-TELEGRAM-CODEHASH-NONUNIQUE",
            "Drop unique constraint on telegram_pairing_codes.code_hash to prevent OTP birthday collision",
            _ensure_telegram_codehash_nonunique
        ),
        MigrationStep(
            "MIG-240-SALES-RETURN-SHIFT-ID",
            "Add shift_id column and index on sales_returns for supervisor-authorized returns reconciliation",
            _ensure_sales_return_shift_id_column
        ),
        MigrationStep(
            "MIG-241-SMART-ROP-AUTO-PO",
            "Add Auto Draft PO settings on warehouses_stores, is_auto_generated on purchase_orders, and nullable product lead_time_days",
            _ensure_smart_rop_and_auto_po_columns
        ),
        MigrationStep(
            "MIG-242-PAYMENT-METHOD-TRANSFER",
            "Expand payment_method ENUM columns on MySQL to include TRANSFER",
            _expand_payment_method_enums_with_transfer,
            dialect="mysql"
        ),
        MigrationStep(
            "MIG-243-OPNAME-ITEM-UNIQUE",
            "Deduplicate stock_opname_items (session_id, product_id) and enforce unique constraint",
            _ensure_opname_item_unique
        ),
        MigrationStep(
            "MIG-244-PRODUCT-STOCK-NULLSAFE-UQ",
            "Merge NULL-rack product_stocks duplicates and add COALESCE functional unique index on MySQL",
            _ensure_product_stock_nullsafe_unique,
            dialect="mysql"
        ),
        MigrationStep(
            "MIG-245-COMPACT-INDEXES-AND-DECIMAL-PCT",
            "Convert discount_percent to DECIMAL(5,2) and drop redundant secondary indexes on MySQL",
            _compact_mysql_indexes_and_decimal_pct,
            dialect="mysql"
        ),
        MigrationStep(
            "MIG-246-OPNAME-COUNT-SOURCE",
            "Add stock_opname_items.counted_device and counted_by",
            _ensure_opname_count_source_columns
        ),
        MigrationStep(
            "MIG-247-OPNAME-PHASE-FLAGS",
            "Add sequential Warehouse->Display KKSO phase columns and per-location item flags",
            _ensure_opname_phase_flags
        ),
        MigrationStep(
            "MIG-248-SALES-RETURN-AR-REFUND",
            "Add ar_refund_amount column to sales_returns for split-credit return accounting",
            lambda conn, dialect: _ensure_sales_return_ar_refund_col(conn, dialect)
        ),
        MigrationStep(
            "MIG-249-JOURNAL-SOURCE-REF-IDX",
            "Add index on journal_entries(source_ref) to eliminate full scans in document_number_service",
            lambda conn, dialect: _ensure_journal_source_ref_idx(conn, dialect)
        ),
        MigrationStep(
            "MIG-250-OWNER-DECISION-INSIGHTS",
            "Add sales_targets table, transaction_details.promotion_id, and hourly_cost_rate on roles/users",
            lambda conn, dialect: _ensure_owner_decision_insights_schema(conn, dialect)
        ),
        MigrationStep(
            "MIG-251-AUDIT-LOG-AND-PERF-INDEXES",
            "Add audit_logs table, telegram_audit_logs.user_id, nullable stock_opname_revisions.revised_by, and idx_trx_store_eod_created",
            lambda conn, dialect: _ensure_audit_log_and_perf_indexes(conn, dialect)
        ),
        MigrationStep(
            "MIG-252-PURCHASE-RETURN-AP-DEDUCTION",
            "Add ap_deduction_amount column to purchase_returns for accurate GL recalculation on partially paid AP",
            lambda conn, dialect: _ensure_purchase_return_ap_deduction_col(conn, dialect)
        ),
        MigrationStep(
            "MIG-253-REPORT-COMPOSITE-INDEXES",
            "Add composite date/store indexes on goods_receipts, purchase_returns, and sales_returns",
            lambda conn, dialect: _ensure_report_composite_indexes(conn, dialect)
        ),
    ]
    return steps


def _ensure_report_composite_indexes(conn: Connection, dialect: str) -> None:
    from sqlalchemy import inspect as sa_inspect
    dl = (dialect or conn.dialect.name or "").lower()
    insp = sa_inspect(conn)
    targets = [
        ("goods_receipts", "idx_gr_store_date", "store_id, receipt_date"),
        ("purchase_returns", "idx_pret_store_date", "store_id, return_date"),
        ("sales_returns", "idx_sret_store_date", "store_id, return_date, created_at"),
    ]
    for tbl, idx_name, cols in targets:
        if not insp.has_table(tbl):
            continue
        if dl.startswith("mysql"):
            exists = conn.execute(text("""
                SELECT 1 FROM information_schema.statistics
                WHERE table_schema = DATABASE()
                  AND LOWER(table_name) = :tbl
                  AND LOWER(index_name) = :idx
                LIMIT 1;
            """), {"tbl": tbl, "idx": idx_name}).fetchone()
            if not exists:
                conn.execute(text(f"CREATE INDEX {idx_name} ON {tbl} ({cols});"))
        else:
            conn.execute(text(f"CREATE INDEX IF NOT EXISTS {idx_name} ON {tbl} ({cols});"))
    conn.commit()


def _ensure_purchase_return_ap_deduction_col(conn: Connection, dialect: str) -> None:
    dl = (dialect or conn.dialect.name or "").lower()
    if _mig_col_exists(conn, dl, "purchase_returns", "ap_deduction_amount"):
        return
    if dl.startswith("mysql"):
        conn.execute(text("ALTER TABLE purchase_returns ADD COLUMN ap_deduction_amount DECIMAL(15, 2) NULL AFTER tax_amount;"))
    else:
        conn.execute(text("ALTER TABLE purchase_returns ADD COLUMN ap_deduction_amount NUMERIC(15, 2) NULL;"))
    conn.commit()


def _ensure_sales_return_ar_refund_col(conn: Connection, dialect: str) -> None:
    from sqlalchemy import inspect as sa_inspect
    dl = (dialect or conn.dialect.name or "").lower()
    if not sa_inspect(conn).has_table("sales_returns"):
        return
    if _mig_col_exists(conn, dl, "sales_returns", "ar_refund_amount"):
        return
    if dl.startswith("mysql"):
        conn.execute(text("ALTER TABLE sales_returns ADD COLUMN ar_refund_amount DECIMAL(15, 2) NOT NULL DEFAULT 0.00 AFTER point_refund_amount;"))
    else:
        conn.execute(text("ALTER TABLE sales_returns ADD COLUMN ar_refund_amount NUMERIC(15, 2) NOT NULL DEFAULT 0.00;"))
    conn.commit()


def _ensure_journal_source_ref_idx(conn: Connection, dialect: str) -> None:
    from sqlalchemy import inspect as sa_inspect
    dl = (dialect or conn.dialect.name or "").lower()
    if not sa_inspect(conn).has_table("journal_entries"):
        return
    if dl.startswith("mysql"):
        exists = conn.execute(text("""
            SELECT 1 FROM information_schema.statistics
            WHERE table_schema = DATABASE()
              AND LOWER(table_name) = 'journal_entries'
              AND LOWER(index_name) = 'idx_je_source_ref'
            LIMIT 1;
        """)).fetchone()
        if not exists:
            conn.execute(text("CREATE INDEX idx_je_source_ref ON journal_entries (source_ref);"))
            conn.commit()
    else:
        conn.execute(text("CREATE INDEX IF NOT EXISTS idx_je_source_ref ON journal_entries (source_ref);"))
        conn.commit()


def _ensure_owner_decision_insights_schema(conn: Connection, dialect: str) -> None:
    from sqlalchemy import inspect as sa_inspect
    dl = (dialect or conn.dialect.name or "").lower()
    insp = sa_inspect(conn)
    dec_type = "DECIMAL(12, 2)" if dl.startswith("mysql") else "NUMERIC(12, 2)"

    for tbl in ("roles", "users"):
        if insp.has_table(tbl) and not _mig_col_exists(conn, dl, tbl, "hourly_cost_rate"):
            conn.execute(text(f"ALTER TABLE {tbl} ADD COLUMN hourly_cost_rate {dec_type} NOT NULL DEFAULT 0.00;"))

    if insp.has_table("transaction_details"):
        if not _mig_col_exists(conn, dl, "transaction_details", "promotion_id"):
            conn.execute(text("ALTER TABLE transaction_details ADD COLUMN promotion_id INTEGER NULL;"))
        existing_td_idx = {ix.get("name") for ix in insp.get_indexes("transaction_details")}
        if "ix_transaction_details_promotion_id" not in existing_td_idx:
            try:
                conn.execute(text("CREATE INDEX ix_transaction_details_promotion_id ON transaction_details (promotion_id);"))
            except Exception:
                pass

    if not insp.has_table("sales_targets"):
        if dl.startswith("mysql"):
            conn.execute(text(
                "CREATE TABLE IF NOT EXISTS sales_targets ("
                "id INTEGER NOT NULL AUTO_INCREMENT PRIMARY KEY, "
                "store_id INTEGER NOT NULL, "
                "period_year INTEGER NOT NULL, "
                "period_month INTEGER NOT NULL, "
                "target_revenue DECIMAL(15, 2) NOT NULL DEFAULT 0.00, "
                "target_gross_margin_pct DECIMAL(5, 2) NOT NULL DEFAULT 20.00, "
                "max_opex_ratio_pct DECIMAL(5, 2) NOT NULL DEFAULT 15.00, "
                "notes VARCHAR(255) NULL, "
                "updated_by INTEGER NULL, "
                "updated_at DATETIME NULL, "
                "CONSTRAINT uq_sales_target_store_period UNIQUE (store_id, period_year, period_month), "
                "FOREIGN KEY(store_id) REFERENCES warehouses_stores (id) ON DELETE CASCADE, "
                "FOREIGN KEY(updated_by) REFERENCES users (id) ON DELETE SET NULL"
                ") ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;"
            ))
        else:
            conn.execute(text(
                "CREATE TABLE IF NOT EXISTS sales_targets ("
                "id INTEGER PRIMARY KEY AUTOINCREMENT, "
                "store_id INTEGER NOT NULL, "
                "period_year INTEGER NOT NULL, "
                "period_month INTEGER NOT NULL, "
                "target_revenue NUMERIC(15, 2) NOT NULL DEFAULT 0.00, "
                "target_gross_margin_pct NUMERIC(5, 2) NOT NULL DEFAULT 20.00, "
                "max_opex_ratio_pct NUMERIC(5, 2) NOT NULL DEFAULT 15.00, "
                "notes VARCHAR(255), "
                "updated_by INTEGER, "
                "updated_at DATETIME, "
                "CONSTRAINT uq_sales_target_store_period UNIQUE (store_id, period_year, period_month)"
                ");"
            ))
    conn.commit()


def _ensure_audit_log_and_perf_indexes(conn: Connection, dialect: str) -> None:
    from sqlalchemy import inspect as sa_inspect
    dl = (dialect or conn.dialect.name or "").lower()
    insp = sa_inspect(conn)

    if not insp.has_table("audit_logs"):
        if dl.startswith("mysql"):
            conn.execute(text(
                "CREATE TABLE IF NOT EXISTS audit_logs ("
                "id BIGINT NOT NULL AUTO_INCREMENT PRIMARY KEY, "
                "user_id INTEGER NULL, "
                "username VARCHAR(64) NULL, "
                "store_id INTEGER NULL, "
                "action VARCHAR(64) NOT NULL, "
                "entity_type VARCHAR(64) NOT NULL, "
                "entity_id VARCHAR(64) NULL, "
                "detail TEXT NULL, "
                "created_at DATETIME NULL, "
                "INDEX ix_audit_logs_user_id (user_id), "
                "INDEX ix_audit_logs_store_id (store_id), "
                "INDEX ix_audit_logs_action (action), "
                "INDEX ix_audit_logs_created_at (created_at)"
                ") ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;"
            ))
        else:
            conn.execute(text(
                "CREATE TABLE IF NOT EXISTS audit_logs ("
                "id INTEGER PRIMARY KEY AUTOINCREMENT, "
                "user_id INTEGER, username VARCHAR(64), store_id INTEGER, "
                "action VARCHAR(64) NOT NULL, entity_type VARCHAR(64) NOT NULL, "
                "entity_id VARCHAR(64), detail TEXT, created_at DATETIME"
                ");"
            ))

    if insp.has_table("telegram_audit_logs") and not _mig_col_exists(conn, dl, "telegram_audit_logs", "user_id"):
        conn.execute(text("ALTER TABLE telegram_audit_logs ADD COLUMN user_id INTEGER NULL;"))
        try:
            conn.execute(text("CREATE INDEX ix_telegram_audit_logs_user_id ON telegram_audit_logs (user_id);"))
        except Exception:
            pass

    if insp.has_table("stock_opname_revisions") and dl.startswith("mysql"):
        try:
            conn.execute(text("ALTER TABLE stock_opname_revisions MODIFY COLUMN revised_by INTEGER NULL;"))
        except Exception:
            pass

    if insp.has_table("transactions"):
        existing_trx_idx = {ix.get("name") for ix in insp.get_indexes("transactions")}
        if "idx_trx_store_eod_created" not in existing_trx_idx:
            try:
                conn.execute(text(
                    "CREATE INDEX idx_trx_store_eod_created ON transactions (store_id, daily_closing_id, created_at);"
                ))
            except Exception:
                pass

    if insp.has_table("transaction_details"):
        existing_td_idx = {ix.get("name") for ix in insp.get_indexes("transaction_details")}
        if "ix_transaction_details_promotion_id" not in existing_td_idx and _mig_col_exists(conn, dl, "transaction_details", "promotion_id"):
            try:
                conn.execute(text("CREATE INDEX ix_transaction_details_promotion_id ON transaction_details (promotion_id);"))
            except Exception:
                pass

    conn.commit()


def _safe_mysql_drop_index(conn: Connection, table_name: str, index_name: str) -> None:
    exists = conn.execute(text("""
        SELECT 1 FROM information_schema.statistics
        WHERE table_schema = DATABASE()
          AND LOWER(table_name) = LOWER(:tbl)
          AND LOWER(index_name) = LOWER(:idx)
        LIMIT 1;
    """), {"tbl": table_name, "idx": index_name}).fetchone()
    if not exists:
        return
    try:
        conn.execute(text(f"ALTER TABLE `{table_name}` DROP INDEX `{index_name}`;"))
        conn.commit()
    except Exception as e:
        try:
            conn.rollback()
        except Exception:
            pass
        orig = getattr(e, "orig", None)
        err_code = orig.args[0] if orig and hasattr(orig, "args") and orig.args and isinstance(orig.args[0], int) else None
        if is_idempotent_db_error(e) or err_code == 1553:
            return
        raise


def _ensure_opname_item_unique(conn: Connection, dialect: str = "") -> None:
    """Bersihkan duplikat stock_opname_items(session_id, product_id) lalu tegakkan UNIQUE constraint."""
    dl = (dialect or conn.dialect.name or "").lower()
    dup_pairs = conn.execute(text("""
        SELECT session_id, product_id
        FROM stock_opname_items
        GROUP BY session_id, product_id
        HAVING COUNT(*) > 1;
    """)).fetchall()

    for sid, pid in dup_pairs:
        rows = conn.execute(text("""
            SELECT id FROM stock_opname_items
            WHERE session_id = :sid AND product_id = :pid
            ORDER BY is_counted DESC, is_revised DESC, id DESC;
        """), {"sid": sid, "pid": pid}).fetchall()
        if len(rows) <= 1:
            continue
        winner_id = int(rows[0][0])
        for (loser_row,) in rows[1:]:
            loser_id = int(loser_row)
            conn.execute(
                text("UPDATE stock_opname_revisions SET item_id = :win WHERE item_id = :lose;"),
                {"win": winner_id, "lose": loser_id},
            )
            conn.execute(
                text("DELETE FROM stock_opname_items WHERE id = :lose;"),
                {"lose": loser_id},
            )
    if dup_pairs:
        conn.commit()

    if dl.startswith("mysql"):
        has_uq = conn.execute(text("""
            SELECT 1 FROM information_schema.statistics
            WHERE table_schema = DATABASE()
              AND LOWER(table_name) = 'stock_opname_items'
              AND LOWER(index_name) = 'uq_opname_session_product'
            LIMIT 1;
        """)).fetchone()
        if not has_uq:
            conn.execute(text(
                "CREATE UNIQUE INDEX `uq_opname_session_product` "
                "ON `stock_opname_items` (`session_id`, `product_id`);"
            ))
            conn.commit()
        _safe_mysql_drop_index(conn, "stock_opname_items", "ix_stock_opname_items_session_id")
    else:
        has_uq = False
        for row in conn.execute(text("PRAGMA index_list('stock_opname_items');")).fetchall():
            if row[2]:
                cols = [c[2] for c in conn.execute(text(f"PRAGMA index_info('{row[1]}');")).fetchall()]
                if cols == ["session_id", "product_id"]:
                    has_uq = True
                    break
        if not has_uq:
            conn.execute(text(
                "CREATE UNIQUE INDEX IF NOT EXISTS uq_opname_session_product "
                "ON stock_opname_items (session_id, product_id);"
            ))
        conn.execute(text("DROP INDEX IF EXISTS ix_stock_opname_items_session_id;"))
        conn.commit()


def _supports_mysql_functional_index(conn: Connection) -> bool:
    """Functional index ((expr)) hanya didukung di MySQL >= 8.0.13 (bukan 5.7 / MariaDB)."""
    ver = str(conn.execute(text("SELECT VERSION();")).scalar() or "").strip()
    if not ver or "mariadb" in ver.lower():
        return False
    parts = ver.split("-", 1)[0].split(".")
    try:
        return tuple(int(p) for p in (parts + ["0", "0"])[:3]) >= (8, 0, 13)
    except ValueError:
        return False


def _ensure_product_stock_nullsafe_unique(conn: Connection, dialect: str = "") -> None:
    """Gabungkan stok gudang tanpa rak ganda lalu tegakkan functional unique index MySQL."""
    from decimal import Decimal
    dup_pairs = conn.execute(text("""
        SELECT warehouse_store_id, product_id
        FROM product_stocks
        WHERE rack_shelf_id IS NULL
        GROUP BY warehouse_store_id, product_id
        HAVING COUNT(*) > 1;
    """)).fetchall()

    for ws_id, p_id in dup_pairs:
        rows = conn.execute(text("""
            SELECT id, stock_qty
            FROM product_stocks
            WHERE warehouse_store_id = :ws AND product_id = :pid AND rack_shelf_id IS NULL
            ORDER BY id ASC;
        """), {"ws": ws_id, "pid": p_id}).fetchall()
        if len(rows) <= 1:
            continue
        winner_id = int(rows[0][0])
        total_qty = sum((Decimal(str(r[1])) if r[1] is not None else Decimal("0.000")) for r in rows)
        conn.execute(
            text("UPDATE product_stocks SET stock_qty = :qty WHERE id = :wid;"),
            {"qty": total_qty, "wid": winner_id},
        )
        for r in rows[1:]:
            conn.execute(text("DELETE FROM product_stocks WHERE id = :lid;"), {"lid": int(r[0])})
    if dup_pairs:
        conn.commit()

    has_idx = conn.execute(text("""
        SELECT 1 FROM information_schema.statistics
        WHERE table_schema = DATABASE()
          AND LOWER(table_name) = 'product_stocks'
          AND LOWER(index_name) = 'uq_store_product_rack_nullsafe'
        LIMIT 1;
    """)).fetchone()
    if not has_idx and _supports_mysql_functional_index(conn):
        conn.execute(text(
            "ALTER TABLE `product_stocks` "
            "ADD UNIQUE INDEX `uq_store_product_rack_nullsafe` "
            "(`warehouse_store_id`, `product_id`, (COALESCE(`rack_shelf_id`, 0)));"
        ))
        conn.commit()


def _compact_mysql_indexes_and_decimal_pct(conn: Connection, dialect: str = "") -> None:
    """Konversi persentase diskon ke DECIMAL(5,2) dan bersihkan indeks sekunder redundan."""
    for tbl in ("promotions", "customers"):
        row = conn.execute(text("""
            SELECT data_type FROM information_schema.columns
            WHERE table_schema = DATABASE()
              AND LOWER(table_name) = :tbl
              AND LOWER(column_name) = 'discount_percent'
            LIMIT 1;
        """), {"tbl": tbl}).fetchone()
        if row and str(row[0]).lower() != "decimal":
            conn.execute(text(
                f"ALTER TABLE `{tbl}` MODIFY COLUMN `discount_percent` DECIMAL(5, 2) NULL DEFAULT 0.00;"
            ))
            conn.commit()

    _drop_redundant_mysql_pk_indexes(conn, dialect or "mysql")

    redundant_indexes = [
        ("product_stocks", "ix_product_stocks_warehouse_store_id"),
        ("product_avg_costs", "ix_product_avg_costs_store_id"),
        ("product_avg_costs", "idx_pac_store_prod"),
        ("daily_stock_balances", "ix_daily_stock_balances_store_id"),
        ("monthly_stock_balances", "ix_monthly_stock_balances_store_id"),
        ("monthly_closings", "ix_monthly_closings_store_id"),
        ("monthly_closings", "idx_monthly_closing_store_period"),
        ("accounts_payable", "ix_accounts_payable_store_id"),
        ("accounts_receivable", "ix_accounts_receivable_store_id"),
        ("journal_entries", "ix_journal_entries_store_id"),
        ("journal_lines", "ix_journal_lines_account_id"),
        ("fixed_assets", "ix_fixed_assets_store_id"),
        ("employee_attendances", "ix_employee_attendances_store_id"),
        ("employee_attendances", "ix_employee_attendances_user_id"),
        ("employee_leaves", "ix_employee_leaves_store_id"),
        ("employee_leaves", "ix_employee_leaves_user_id"),
        ("employee_overtimes", "ix_employee_overtimes_store_id"),
        ("employee_overtimes", "ix_employee_overtimes_user_id"),
        ("employee_schedules", "ix_employee_schedules_store_id"),
        ("employee_schedules", "ix_employee_schedules_user_id"),
        ("employee_schedules", "idx_sch_user_date"),
    ]
    for tbl, idx in redundant_indexes:
        _safe_mysql_drop_index(conn, tbl, idx)

    has_ix_jl = conn.execute(text("""
        SELECT 1 FROM information_schema.statistics
        WHERE table_schema = DATABASE()
          AND LOWER(table_name) = 'journal_lines'
          AND LOWER(index_name) = 'ix_journal_lines_journal_entry_id'
        LIMIT 1;
    """)).fetchone()
    if has_ix_jl:
        _safe_mysql_drop_index(conn, "journal_lines", "idx_jl_entry")


def _ensure_smart_rop_and_auto_po_columns(conn: Connection, dialect: str = "") -> None:
    dl = (dialect or conn.dialect.name or "").lower()
    if not _mig_col_exists(conn, dl, "warehouses_stores", "auto_draft_po_on_eod"):
        col_def = "TINYINT(1) NOT NULL DEFAULT 0" if dl.startswith("mysql") else "BOOLEAN NOT NULL DEFAULT 0"
        conn.execute(text(f"ALTER TABLE `warehouses_stores` ADD COLUMN `auto_draft_po_on_eod` {col_def};"))
        conn.commit()
    if not _mig_col_exists(conn, dl, "warehouses_stores", "rop_window_days"):
        col_def = "INT NOT NULL DEFAULT 30" if dl.startswith("mysql") else "INTEGER NOT NULL DEFAULT 30"
        conn.execute(text(f"ALTER TABLE `warehouses_stores` ADD COLUMN `rop_window_days` {col_def};"))
        conn.commit()
    if not _mig_col_exists(conn, dl, "purchase_orders", "is_auto_generated"):
        col_def = "TINYINT(1) NOT NULL DEFAULT 0" if dl.startswith("mysql") else "BOOLEAN NOT NULL DEFAULT 0"
        conn.execute(text(f"ALTER TABLE `purchase_orders` ADD COLUMN `is_auto_generated` {col_def};"))
        conn.commit()
    try:
        conn.execute(text("CREATE INDEX ix_purchase_orders_is_auto_generated ON purchase_orders (is_auto_generated);"))
        conn.commit()
    except Exception:
        try:
            conn.rollback()
        except Exception:
            pass
    if dl.startswith("mysql") and _mig_col_exists(conn, dl, "products", "lead_time_days"):
        row = conn.execute(text("""
            SELECT IS_NULLABLE FROM information_schema.COLUMNS
            WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'products' AND COLUMN_NAME = 'lead_time_days';
        """)).fetchone()
        if row and str(row[0]).upper() == "NO":
            conn.execute(text("ALTER TABLE `products` MODIFY COLUMN `lead_time_days` INT NULL DEFAULT NULL;"))
            conn.commit()


def _ensure_sales_return_shift_id_column(conn: Connection, dialect: str = "") -> None:
    dl = (dialect or conn.dialect.name or "").lower()
    if not _mig_col_exists(conn, dl, "sales_returns", "shift_id"):
        col_def = "INT NULL" if dl.startswith("mysql") else "INTEGER NULL"
        conn.execute(text(f"ALTER TABLE `sales_returns` ADD COLUMN `shift_id` {col_def};"))
        conn.commit()
    try:
        conn.execute(text("CREATE INDEX ix_sales_returns_shift_id ON sales_returns (shift_id);"))
        conn.commit()
    except Exception:
        try:
            conn.rollback()
        except Exception:
            pass


def _ensure_telegram_codehash_nonunique(conn: Connection, dialect: str = "") -> None:
    """Lepas unique index pada code_hash agar tumbukan OTP 6-digit historis tidak menyebabkan IntegrityError."""
    dl = (dialect or conn.dialect.name or "").lower()
    if dl.startswith("mysql"):
        idx_rows = conn.execute(text("""
            SELECT DISTINCT index_name
            FROM information_schema.statistics
            WHERE table_schema = DATABASE()
              AND LOWER(table_name) = 'telegram_pairing_codes'
              AND LOWER(column_name) = 'code_hash'
              AND non_unique = 0
              AND index_name != 'PRIMARY';
        """)).fetchall()
        for (idx_name,) in idx_rows:
            conn.execute(text(f"ALTER TABLE `telegram_pairing_codes` DROP INDEX `{idx_name}`;"))
        has_nonuniq = conn.execute(text("""
            SELECT 1 FROM information_schema.statistics
            WHERE table_schema = DATABASE()
              AND LOWER(table_name) = 'telegram_pairing_codes'
              AND LOWER(column_name) = 'code_hash'
              AND non_unique = 1
            LIMIT 1;
        """)).fetchone()
        if not has_nonuniq:
            conn.execute(text("CREATE INDEX `ix_telegram_pairing_codes_code_hash` ON `telegram_pairing_codes` (`code_hash`);"))
        conn.commit()
    else:
        for row in conn.execute(text("PRAGMA index_list('telegram_pairing_codes');")).fetchall():
            idx_name, is_uniq = row[1], row[2]
            if is_uniq:
                cols = [c[2] for c in conn.execute(text(f"PRAGMA index_info('{idx_name}');")).fetchall()]
                if cols == ["code_hash"] and not str(idx_name).startswith("sqlite_autoindex_"):
                    conn.execute(text(f'DROP INDEX IF EXISTS "{idx_name}";'))
        conn.execute(text("CREATE INDEX IF NOT EXISTS ix_telegram_pairing_codes_code_hash ON telegram_pairing_codes (code_hash);"))
        conn.commit()


def _ensure_telegram_bot_tables(conn: Connection, dialect: str = "") -> None:
    """Buat tabel konfigurasi, pairing OTP, binding, dan audit bot Telegram secara idempoten."""
    from app.models import TelegramBotConfig, TelegramBinding, TelegramPairingCode, TelegramAuditLog
    for mdl in (TelegramBotConfig, TelegramBinding, TelegramPairingCode, TelegramAuditLog):
        mdl.__table__.create(bind=conn, checkfirst=True)
    conn.commit()


def _ensure_user_force_pw_change_column(conn: Connection, dialect: str = "") -> None:
    dl = (dialect or conn.dialect.name or "").lower()
    if not _mig_col_exists(conn, dl, "users", "must_change_password"):
        col_def = "TINYINT(1) NOT NULL DEFAULT 0" if dl.startswith("mysql") else "BOOLEAN NOT NULL DEFAULT 0"
        conn.execute(text(f"ALTER TABLE users ADD COLUMN must_change_password {col_def};"))
        conn.commit()


def _revoke_cashier_wh_attendance_manage(conn: Connection, dialect: str = "") -> None:
    rows = conn.execute(text("SELECT id, name, permissions FROM roles;")).fetchall()
    changed = False
    for r_id, r_name, r_perms in rows:
        if str(r_name or "").strip().lower() not in ("cashier", "warehouse"):
            continue
        try:
            perms = json.loads(r_perms) if isinstance(r_perms, str) and r_perms.strip() else []
        except Exception:
            continue
        if isinstance(perms, list) and "attendance_manage" in perms:
            new_perms = [p for p in perms if p != "attendance_manage"]
            conn.execute(
                text("UPDATE roles SET permissions = :perms WHERE id = :id;"),
                {"perms": json.dumps(new_perms), "id": r_id},
            )
            changed = True
    if changed:
        conn.commit()


def _ensure_store_qris_column(conn: Connection, dialect: str = "") -> None:
    """Tambahkan kolom qris_static_payload pada warehouses_stores secara idempoten."""
    dl = (dialect or conn.dialect.name or "").lower()
    if not _mig_col_exists(conn, dl, "warehouses_stores", "qris_static_payload"):
        conn.execute(text("ALTER TABLE warehouses_stores ADD COLUMN qris_static_payload TEXT NULL;"))
        conn.commit()


def _ensure_opname_count_source_columns(conn: Connection, dialect: str = "") -> None:
    """Tambah kolom counted_device dan counted_by pada stock_opname_items."""
    dl = (dialect or conn.dialect.name or "").lower()
    for col, col_len in (("counted_device", 30), ("counted_by", 100)):
        if not _mig_col_exists(conn, dl, "stock_opname_items", col):
            conn.execute(text(f"ALTER TABLE stock_opname_items ADD COLUMN {col} VARCHAR({col_len}) NULL;"))
    conn.commit()


def _ensure_opname_phase_flags(conn: Connection, dialect: str = "") -> None:
    """Tambah kolom penanda fase Gudang/Display di sesi & item KKSO secara idempoten."""
    dl = (dialect or conn.dialect.name or "").lower()
    int_type = "INT NULL" if dl.startswith("mysql") else "INTEGER NULL"
    bool_zero = "TINYINT(1) NOT NULL DEFAULT 0" if dl.startswith("mysql") else "INTEGER NOT NULL DEFAULT 0"

    sess_cols = [
        ("warehouse_count_status", "VARCHAR(20) NOT NULL DEFAULT 'IN_PROGRESS'"),
        ("display_count_status", "VARCHAR(20) NOT NULL DEFAULT 'NOT_STARTED'"),
        ("warehouse_completed_at", "DATETIME NULL"),
        ("warehouse_completed_by", int_type),
        ("display_completed_at", "DATETIME NULL"),
        ("display_completed_by", int_type),
    ]
    added_sess = False
    for col, ddl in sess_cols:
        if not _mig_col_exists(conn, dl, "stock_opname_sessions", col):
            conn.execute(text(f"ALTER TABLE stock_opname_sessions ADD COLUMN {col} {ddl};"))
            added_sess = True

    item_cols = [
        ("is_warehouse_counted", bool_zero),
        ("is_display_counted", bool_zero),
        ("wh_counted_device", "VARCHAR(30) NULL"),
        ("wh_counted_by", "VARCHAR(100) NULL"),
        ("disp_counted_device", "VARCHAR(30) NULL"),
        ("disp_counted_by", "VARCHAR(100) NULL"),
    ]
    added_items = False
    for col, ddl in item_cols:
        if not _mig_col_exists(conn, dl, "stock_opname_items", col):
            conn.execute(text(f"ALTER TABLE stock_opname_items ADD COLUMN {col} {ddl};"))
            added_items = True

    # Idempotent backfill: selalu pastikan sesi lama selesai memiliki fase COMPLETED walau kolom dibuat ensure_orm_columns_exist
    conn.execute(text("""
        UPDATE stock_opname_sessions
        SET warehouse_count_status = 'COMPLETED',
            display_count_status = 'COMPLETED'
        WHERE status IN ('DRAFT_RECONCILED', 'FINALIZED', 'CANCELLED')
          AND (warehouse_count_status != 'COMPLETED' OR display_count_status != 'COMPLETED');
    """))
    conn.execute(text("""
        UPDATE stock_opname_items
        SET is_warehouse_counted = 1,
            is_display_counted = 1
        WHERE is_counted = 1
          AND (is_warehouse_counted = 0 OR is_display_counted = 0);
    """))
    conn.commit()


def _ensure_opname_by_category_schema(conn: Connection, dialect: str = "") -> None:
    """Perluas ENUM opname_type dengan BY_CATEGORY dan tambah kolom target_category_id."""
    dl = (dialect or conn.dialect.name or "").lower()
    if dl.startswith("mysql"):
        row = conn.execute(text("""
            SELECT column_type FROM information_schema.columns
            WHERE table_schema = DATABASE()
              AND LOWER(table_name) = 'stock_opname_sessions'
              AND LOWER(column_name) = 'opname_type'
            LIMIT 1;
        """)).fetchone()
        if row and row[0] and "'BY_CATEGORY'" not in str(row[0]).upper():
            conn.execute(text(
                "ALTER TABLE stock_opname_sessions "
                "MODIFY COLUMN opname_type ENUM('FULL_STORE','BY_RACK','BY_CATEGORY') NOT NULL DEFAULT 'FULL_STORE';"
            ))
    if not _mig_col_exists(conn, dl, "stock_opname_sessions", "target_category_id"):
        col_sql = "INT NULL" if dl.startswith("mysql") else "INTEGER NULL"
        conn.execute(text(f"ALTER TABLE stock_opname_sessions ADD COLUMN target_category_id {col_sql};"))
    conn.commit()


def _ensure_fixed_asset_opname_tables(conn: Connection, dialect: str = "") -> None:
    """Buat tabel Opname Aktiva Tetap secara idempoten pada DB yang sudah berjalan."""
    from app.models import FixedAssetOpnameSession, FixedAssetOpnameItem
    FixedAssetOpnameSession.__table__.create(bind=conn, checkfirst=True)
    FixedAssetOpnameItem.__table__.create(bind=conn, checkfirst=True)
    conn.commit()


def _resync_default_role_permissions(conn: Connection, dialect: str = "") -> None:
    """Jalankan ulang sinkronisasi permission MIG-189 & MIG-225 bagi DB yang sempat gagal sebelum import json."""
    _add_cashier_dashboard_permission(conn, dialect)
    _sync_hris_default_permissions(conn, dialect)


def _migrate_depreciation_journal_source_type(conn: Connection, dialect: str = "") -> None:
    """Ubah source_type jurnal penyusutan EOM-DEP-* agar tercatat di Laba Rugi dan aman saat GL rebuild."""
    rows = conn.execute(text(
        "SELECT id, store_id, source_ref FROM journal_entries "
        "WHERE source_ref LIKE 'EOM-DEP-%' AND source_type = 'EOM_CLOSING';"
    )).fetchall()
    for je_id, s_id, s_ref in rows:
        conflict = conn.execute(text(
            "SELECT id FROM journal_entries "
            "WHERE store_id = :sid AND source_type = 'MANUAL_ADJUSTMENT' AND source_ref = :sref LIMIT 1;"
        ), {"sid": s_id, "sref": s_ref}).fetchone()
        if not conflict:
            conn.execute(
                text("UPDATE journal_entries SET source_type = 'MANUAL_ADJUSTMENT', is_adjustment = 1 WHERE id = :id;"),
                {"id": je_id}
            )
    conn.commit()


def _mig_col_exists(conn: Connection, dialect: str, table_name: str, col_name: str) -> bool:
    if dialect.startswith("mysql"):
        row = conn.execute(text("""
            SELECT 1 FROM information_schema.columns
            WHERE table_schema = DATABASE()
              AND LOWER(table_name) = LOWER(:tbl)
              AND LOWER(column_name) = LOWER(:col)
            LIMIT 1;
        """), {"tbl": table_name, "col": col_name}).fetchone()
        return row is not None
    rows = conn.execute(text(f"PRAGMA table_info(`{table_name}`);")).fetchall()
    return any(str(r[1]).lower() == col_name.lower() for r in rows)


def _expand_payment_method_enums_with_point(conn: Connection, dialect: str = "") -> None:
    """Memperluas kolom ENUM payment_method di MySQL agar mendukung metode pembayaran POINT."""
    _expand_payment_method_enums(conn, required_token="POINT", enum_values="ENUM('CASH','QRIS','DEBIT','CREDIT','SPLIT','POINT')")


def _expand_payment_method_enums_with_transfer(conn: Connection, dialect: str = "") -> None:
    """Memperluas kolom ENUM payment_method di MySQL agar mendukung metode pembayaran TRANSFER."""
    _expand_payment_method_enums(conn, required_token="TRANSFER", enum_values="ENUM('CASH','QRIS','DEBIT','CREDIT','SPLIT','POINT','TRANSFER')")


def _expand_payment_method_enums(conn: Connection, required_token: str, enum_values: str) -> None:
    rows = conn.execute(text("""
        SELECT table_name, column_name, is_nullable, column_default, column_type
        FROM information_schema.columns
        WHERE table_schema = DATABASE()
          AND column_name = 'payment_method'
          AND column_type LIKE 'enum(%'
    """)).fetchall()
    for t_name, c_name, is_null, col_def, col_type in rows:
        if f"'{required_token}'" in (col_type or "").upper():
            continue
        null_sql = "NULL" if str(is_null).upper() == "YES" else "NOT NULL"
        def_sql = f" DEFAULT '{col_def}'" if col_def is not None else ""
        conn.execute(text(
            f"ALTER TABLE `{t_name}` MODIFY COLUMN `{c_name}` "
            f"{enum_values} {null_sql}{def_sql};"
        ))
    conn.commit()


def _ensure_loyalty_point_columns(conn: Connection, dialect: str = "") -> None:
    """Menambahkan kolom tracking poin pada tabel shift, transaksi, retur, closing, dan mutasi poin."""
    dl = (dialect or conn.dialect.name or "").lower()
    targets = [
        ("shift_logs", "total_point_sales", "DECIMAL(15,2) NOT NULL DEFAULT 0.00"),
        ("transactions", "points_earned", "INT NOT NULL DEFAULT 0" if dl.startswith("mysql") else "INTEGER NOT NULL DEFAULT 0"),
        ("transactions", "points_redeemed", "INT NOT NULL DEFAULT 0" if dl.startswith("mysql") else "INTEGER NOT NULL DEFAULT 0"),
        ("daily_closings", "total_point", "DECIMAL(15,2) NOT NULL DEFAULT 0.00"),
        ("monthly_closings", "total_point", "DECIMAL(15,2) NOT NULL DEFAULT 0.00"),
        ("sales_returns", "point_refund_amount", "DECIMAL(15,2) NOT NULL DEFAULT 0.00"),
        ("customer_point_mutations", "mutation_type", "VARCHAR(30) NOT NULL DEFAULT 'ADJUST'"),
        ("customer_point_mutations", "transaction_id", "INT NULL" if dl.startswith("mysql") else "INTEGER NULL"),
    ]
    for tbl, col, ddl in targets:
        if not _mig_col_exists(conn, dl, tbl, col):
            conn.execute(text(f"ALTER TABLE `{tbl}` ADD COLUMN `{col}` {ddl};"))
    conn.commit()


def _normalize_uniform_point_rate(conn: Connection, dialect: str = "") -> None:
    """Menyeragamkan rasio dasar perolehan poin 1 poin per Rp 1.000 untuk seluruh tier."""
    dl = (dialect or conn.dialect.name or "").lower()
    if not _mig_col_exists(conn, dl, "customers", "spend_per_point"):
        return
    if dl.startswith("mysql"):
        conn.execute(text("ALTER TABLE `customers` MODIFY COLUMN `spend_per_point` DECIMAL(15,2) NOT NULL DEFAULT 1000.00;"))
    conn.execute(text(
        "UPDATE `customers` SET `spend_per_point` = 1000.00 "
        "WHERE `spend_per_point` IS NULL OR `spend_per_point` IN (10000.00, 5000.00, 2000.00);"
    ))
    conn.commit()


def _ensure_point_expense_account(conn: Connection, dialect: str = "") -> None:
    """Memastikan akun 6106 Beban Penukaran Poin Member terdaftar pada CoA database."""
    dl = (dialect or conn.dialect.name or "").lower()
    exists = conn.execute(text("SELECT 1 FROM accounts WHERE code = '6106' LIMIT 1;")).fetchone()
    if exists:
        return
    if _mig_col_exists(conn, dl, "accounts", "is_system"):
        conn.execute(text("""
            INSERT INTO accounts (code, name, account_type, normal_balance, report_group, is_cash, is_active, is_system, parent_code, created_at)
            VALUES ('6106', 'Beban Penukaran Poin Member', 'BEBAN', 'DEBIT', 'Beban Usaha', 0, 1, 1, NULL, CURRENT_TIMESTAMP);
        """))
    else:
        conn.execute(text("""
            INSERT INTO accounts (code, name, account_type, normal_balance, report_group, is_cash, is_active, parent_code, created_at)
            VALUES ('6106', 'Beban Penukaran Poin Member', 'BEBAN', 'DEBIT', 'Beban Usaha', 0, 1, NULL, CURRENT_TIMESTAMP);
        """))
    conn.commit()


def _ensure_missing_orm_tables(conn, base, existing_table_names=None) -> int:
    """Create only ORM tables absent from DB to avoid 62-table DESCRIBE scans on warm startups."""
    if existing_table_names is None:
        dialect = conn.dialect.name.lower()
        if dialect.startswith("mysql"):
            rows = conn.execute(text(
                "SELECT LOWER(table_name) FROM information_schema.tables WHERE table_schema = DATABASE()"
            )).fetchall()
            existing_table_names = {str(r[0]).lower() for r in rows if r[0]}
        else:
            existing_table_names = {t.lower() for t in inspect(conn).get_table_names()}

    missing_tables = [
        table for table_name, table in base.metadata.tables.items()
        if table_name.lower() not in existing_table_names
    ]
    if missing_tables:
        base.metadata.create_all(bind=conn, tables=missing_tables)
        conn.commit()
    return len(missing_tables)


def ensure_orm_columns_exist(engine: Engine, check_missing_tables: bool = True) -> int:
    """
    Memastikan seluruh tabel dan kolom yang didefinisikan pada SQLAlchemy Model
    (Base.metadata.tables) benar-benar ada di database aktif (MySQL maupun SQLite).
    Berfungsi sebagai jaring pengaman otomatis apabila file backup SQL dari versi lama
    di-restore atau terdapat kolom yang belum terbentuk meskipun tercatat di schema_migrations.
    """
    import app.models  # noqa: F401
    from app.database import Base

    added_count = 0
    try:
        dialect = engine.dialect.name.lower()

        with engine.connect() as conn:
            existing_cols_by_table = {}
            if dialect.startswith("mysql"):
                rows = conn.execute(text("""
                    SELECT LOWER(table_name), LOWER(column_name)
                    FROM information_schema.columns
                    WHERE table_schema = DATABASE()
                """)).fetchall()
                for t_name, c_name in rows:
                    existing_cols_by_table.setdefault(str(t_name).lower(), set()).add(str(c_name).lower())
            else:
                inspector = inspect(conn)
                for t_name in inspector.get_table_names():
                    cols = {c["name"].lower() for c in inspector.get_columns(t_name)}
                    existing_cols_by_table[t_name.lower()] = cols

            if check_missing_tables:
                _ensure_missing_orm_tables(conn, Base, set(existing_cols_by_table.keys()))

            for table_name, table in Base.metadata.tables.items():
                t_key = table_name.lower()
                if t_key not in existing_cols_by_table:
                    continue
                existing_cols = existing_cols_by_table[t_key]
                for col in table.columns:
                    if col.name.lower() not in existing_cols:
                        try:
                            col_type = col.type.compile(dialect=engine.dialect)
                            default_clause = ""
                            if col.server_default is not None and hasattr(col.server_default, "arg"):
                                raw_arg = col.server_default.arg
                                raw_srv = str(raw_arg).strip()
                                if raw_srv:
                                    is_sql_kw = raw_srv.upper() in ("CURRENT_TIMESTAMP", "NOW()", "NULL", "TRUE", "FALSE") or raw_srv.startswith("'") or raw_srv.replace(".", "", 1).lstrip("-").isdigit()
                                    default_clause = f" DEFAULT {raw_srv}" if is_sql_kw else f" DEFAULT '{raw_srv}'"
                            elif col.default is not None and hasattr(col.default, "arg") and col.default.arg is not None and not callable(col.default.arg):
                                arg = col.default.arg
                                if isinstance(arg, bool):
                                    default_clause = f" DEFAULT {1 if arg else 0}"
                                elif isinstance(arg, (int, float)):
                                    default_clause = f" DEFAULT {arg}"
                                elif isinstance(arg, str):
                                    default_clause = f" DEFAULT '{arg}'"
                                elif hasattr(arg, "value"):
                                    default_clause = f" DEFAULT '{arg.value}'"

                            if not default_clause and not col.nullable:
                                ct_up = col_type.upper()
                                if any(k in ct_up for k in ("INT", "DECIMAL", "NUMERIC", "FLOAT", "BOOL")):
                                    default_clause = " DEFAULT 0"
                                elif any(k in ct_up for k in ("CHAR", "TEXT")):
                                    default_clause = " DEFAULT ''"

                            null_clause = " NULL" if (col.nullable and not default_clause) else (" NOT NULL" if default_clause and not col.nullable else "")
                            alter_sql = f"ALTER TABLE `{table_name}` ADD COLUMN `{col.name}` {col_type}{null_clause}{default_clause};"
                            conn.execute(text(alter_sql))
                            conn.commit()
                            existing_cols.add(col.name.lower())
                            added_count += 1
                            logger.info(f"Auto-healed missing ORM column `{table_name}.{col.name}` ({col_type}{default_clause})")
                        except Exception as col_err:
                            try:
                                conn.rollback()
                            except Exception:
                                pass
                            if not is_idempotent_db_error(col_err):
                                logger.warning(f"Gagal menambahkan kolom `{table_name}.{col.name}`: {col_err}")
    except Exception as e:
        logger.warning(f"Pemeriksaan jaring pengaman kolom ORM dilewati: {e}")

    return added_count


def run_all_migrations(engine: Engine, raise_on_error: bool = True, force_recheck: bool = False) -> List[MigrationResult]:
    """
    Mengeksekusi semua migrasi skema database secara terstruktur.
    Setiap step menghasilkan status SUCCESS, SKIPPED (already exists), atau FAILED.
    Jika force_recheck=True (misal pasca-restore database), seluruh step diverifikasi ulang
    tanpa melewati versi yang sudah tercatat di schema_migrations.
    """
    import app.models  # Pastikan model ORM terdaftar
    from app.database import Base

    dialect = engine.dialect.name.lower()
    results: List[MigrationResult] = []
    steps = get_all_migration_steps()

    with engine.connect() as conn:
        # S4: Cegah migrasi berjalan bersamaan (concurrent) di MySQL dengan advisory lock
        has_lock = False
        if dialect.startswith("mysql"):
            lock_res = conn.execute(text("SELECT GET_LOCK('tokoku_schema_migrations_lock', 120);")).scalar()
            has_lock = (lock_res == 1)
            if not has_lock:
                raise RuntimeError(
                    "Timeout menunggu advisory lock 'tokoku_schema_migrations_lock' (120 detik). "
                    "Migrasi dibatalkan untuk mencegah eksekusi DDL bersamaan."
                )

        try:
            # 1. Pastikan hanya tabel ORM yang belum ada yang dibuat (nol DESCRIBE pada DB warm)
            _ensure_missing_orm_tables(conn, Base)
            # Buat tabel riwayat migrasi jika belum ada
            try:
                if dialect.startswith("mysql"):
                    conn.execute(text("""
                        CREATE TABLE IF NOT EXISTS schema_migrations (
                            version VARCHAR(50) PRIMARY KEY,
                            description VARCHAR(255) NULL,
                            applied_at DATETIME DEFAULT CURRENT_TIMESTAMP
                        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
                    """))
                else:
                    conn.execute(text("""
                        CREATE TABLE IF NOT EXISTS schema_migrations (
                            version VARCHAR(50) PRIMARY KEY,
                            description VARCHAR(255) NULL,
                            applied_at DATETIME DEFAULT CURRENT_TIMESTAMP
                        );
                    """))
                conn.commit()
            except Exception:
                pass

            # S5: Ambil riwayat versi yang sudah pernah diaplikasikan
            applied_versions = set()
            if not force_recheck:
                try:
                    rows = conn.execute(text("SELECT version FROM schema_migrations;")).fetchall()
                    applied_versions = {str(r[0]) for r in rows if r[0]}
                except Exception as e:
                    logger.debug(f"Belum ada data schema_migrations: {e}")

            for step in steps:
                # Filter dialek database
                if step.dialect != "all":
                    if step.dialect == "mysql" and not dialect.startswith("mysql"):
                        continue
                    if step.dialect == "sqlite" and not dialect.startswith("sqlite"):
                        continue

                # S5: Lewati migrasi yang sudah tercatat sukses diterapkan sebelumnya
                if not force_recheck and step.step_id in applied_versions:
                    results.append(MigrationResult(
                        step_id=step.step_id,
                        description=step.description,
                        status=MigrationStatus.SKIPPED,
                        detail="Already applied"
                    ))
                    continue

                try:
                    if callable(step.action):
                        step.action(conn, dialect)
                    else:
                        conn.execute(text(step.action))
                        conn.commit()

                    # Catat ke schema_migrations
                    try:
                        now_sql = "NOW()" if dialect.startswith("mysql") else "CURRENT_TIMESTAMP"
                        ins_sql = "INSERT IGNORE" if dialect.startswith("mysql") else "INSERT OR IGNORE"
                        conn.execute(text(f"""
                            {ins_sql} INTO schema_migrations (version, description, applied_at)
                            VALUES (:ver, :desc, {now_sql});
                        """), {"ver": step.step_id, "desc": step.description})
                        conn.commit()
                    except Exception:
                        pass

                    results.append(MigrationResult(
                        step_id=step.step_id,
                        description=step.description,
                        status=MigrationStatus.SUCCESS
                    ))
                    logger.info(f"[{MigrationStatus.SUCCESS.value}] {step.step_id}: {step.description}")

                except Exception as exc:
                    try:
                        conn.rollback()
                    except Exception:
                        pass
                    if is_idempotent_db_error(exc):
                        # Jika kondisi idempotent terpenuhi, catat ke schema_migrations agar startup berikutnya tidak re-run
                        try:
                            now_sql = "NOW()" if dialect.startswith("mysql") else "CURRENT_TIMESTAMP"
                            ins_sql = "INSERT IGNORE" if dialect.startswith("mysql") else "INSERT OR IGNORE"
                            conn.execute(text(f"""
                                {ins_sql} INTO schema_migrations (version, description, applied_at)
                                VALUES (:ver, :desc, {now_sql});
                            """), {"ver": step.step_id, "desc": step.description})
                            conn.commit()
                        except Exception:
                            pass

                        results.append(MigrationResult(
                            step_id=step.step_id,
                            description=step.description,
                            status=MigrationStatus.SKIPPED,
                            detail=str(exc)
                        ))
                        logger.debug(f"[{MigrationStatus.SKIPPED.value}] {step.step_id}: {step.description}")
                    else:
                        # Error fatal tidak boleh ditelan!
                        err_detail = str(exc)
                        results.append(MigrationResult(
                            step_id=step.step_id,
                            description=step.description,
                            status=MigrationStatus.FAILED,
                            detail=err_detail
                        ))
                        logger.error(f"[{MigrationStatus.FAILED.value}] {step.step_id}: {step.description} -> {err_detail}")
        finally:
            if has_lock and dialect.startswith("mysql"):
                try:
                    conn.execute(text("SELECT RELEASE_LOCK('tokoku_schema_migrations_lock');"))
                    conn.commit()
                except Exception:
                    pass

    # Jaring pengaman akhir: pastikan seluruh kolom di Base.metadata.tables benar-benar ada
    ensure_orm_columns_exist(engine, check_missing_tables=False)

    # Hitung ringkasan
    success_count = sum(1 for r in results if r.status == MigrationStatus.SUCCESS)
    skipped_count = sum(1 for r in results if r.status == MigrationStatus.SKIPPED)
    failed_count = sum(1 for r in results if r.status == MigrationStatus.FAILED)

    logger.info(
        f"Schema migration summary: {len(results)} total | "
        f"{success_count} SUCCESS | {skipped_count} SKIPPED (already up-to-date) | {failed_count} FAILED"
    )

    if failed_count > 0 and raise_on_error:
        failures = [f"- {r.step_id} ({r.description}): {r.detail}" for r in results if r.status == MigrationStatus.FAILED]
        fail_msg = "\n".join(failures)
        raise RuntimeError(
            f"FATAL SCHEMA MIGRATION ERROR: {failed_count} migrasi gagal!\n{fail_msg}\n\n"
            "Server dihentikan untuk mencegah inkonsistensi skema database."
        )

    return results
