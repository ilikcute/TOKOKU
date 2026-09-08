import logging
import os
import re
from sqlalchemy import create_engine, text
from sqlalchemy.orm import declarative_base, sessionmaker
from app.config import settings

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)

db_url = settings.DATABASE_URL
engine = None

# Auto-create MySQL database if it doesn't exist
if db_url.startswith("mysql"):
    try:
        # Ekstrak base URL tanpa database name untuk koneksi awal
        match = re.match(r"(mysql\+pymysql://[^/]+)/([^?]+)", db_url)
        if match:
            server_url = match.group(1)
            db_name = match.group(2)
            temp_engine = create_engine(server_url, pool_pre_ping=True)
            with temp_engine.connect() as conn:
                conn.execute(text(f"CREATE DATABASE IF NOT EXISTS `{db_name}` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;"))
                conn.commit()
            temp_engine.dispose()
            logger.info(f"Database MySQL `{db_name}` siap digunakan.")

        # ⚡ PERF-002: Connection Pool Tuning (configurable via .env, default 10+20=max 30)
        # Nilai default tidak terlalu agresif agar tidak menghabiskan max_connections MySQL
        # (default 151), terutama jika aplikasi berjalan multi-instance / di cloud RDS
        # yang seringkali menetapkan wait_timeout rendah (mis. 600s).
        engine = create_engine(
            db_url,
            pool_pre_ping=True,
            pool_size=settings.DB_POOL_SIZE,
            max_overflow=settings.DB_MAX_OVERFLOW,
            pool_recycle=settings.DB_POOL_RECYCLE,
            pool_timeout=settings.DB_POOL_TIMEOUT
        )
        # Test connection
        with engine.connect() as conn:
            pass
        logger.info("Berhasil terhubung ke MySQL database.")
    except Exception as e:
        # ⚠️ DB-FAIL-FAST: JANGAN pernah diam-diam terjatuh ke SQLite lokal.
        # Bila aplikasi dikonfigurasi MySQL (mode multi-station / database pusat),
        # kegagalan koneksi TIDAK boleh lakukan silent-fallback ke tokoku.db —
        # karena setiap station akan menulis terpisah ke SQLite lokalnya sendiri
        # yang TIDAK ter-sinkron ke pusat, menyebabkan data transaksi hilang/terpecah.
        # Fallback senyap hanya diizinkan melalui flag eksplisit ALLOW_SQLITE_FALLBACK=true
        # (mode offline yang disengaja) DAN tetap disertai notifikasi keras.
        allow_fallback = os.getenv("ALLOW_SQLITE_FALLBACK", "").strip().lower() in ("true", "1", "yes")
        if not allow_fallback:
            db_name_hint = settings.DATABASE_URL.split("?")[0].split("@")[-1]
            raise RuntimeError(
                "FATAL DATABASE CONNECTION: Tidak dapat terhubung ke server MySQL "
                f"({db_name_hint}): {e}\n\n"
                "Aplikasi BERHENTI untuk mencegah penulisan data ke database SQLite "
                "lokal yang tidak tersinkron ke pusat (data multi-station bisa hilang/terpecah).\n"
                "PERBAIKI koneksi MySQL (cek server, kredensial, jaringan) lalu jalankan ulang.\n"
                "Jika Anda MEMANG berniat menjalankan mode offline SQLite lokal secara disengaja, "
                "set env ALLOW_SQLITE_FALLBACK=true (transparan, bukan senyap)."
            )
        logger.error(
            f"Koneksi MySQL GAGAL ({e}). MODE OFFLINE SQLITE LOKAL DIAKTIFKAN "
            f"karena ALLOW_SQLITE_FALLBACK=true. PERHATIAN: data yang ditulis di "
            f"tokoku.db tidak ter-sinkron ke database pusat secara otomatis."
        )
        db_url = "sqlite:///./tokoku.db"
        # ⚡ PERF-002: SQLite harus memakai StaticPool (koneksi tunggal dibagikan),
        # bukan QueuePool (default) yang akan memperbanyak koneksi file dan memicu
        # error "database is locked" saat ada concurrent writes.
        from sqlalchemy.pool import StaticPool
        engine = create_engine(
            db_url,
            connect_args={"check_same_thread": False},
            poolclass=StaticPool
        )
else:
    if db_url.startswith("sqlite"):
        # ⚡ PERF-002: SQLite memakai StaticPool (koneksi tunggal dibagikan) agar
        # tidak memicu error "database is locked" pada concurrent writes.
        from sqlalchemy.pool import StaticPool
        engine = create_engine(
            db_url,
            connect_args={"check_same_thread": False},
            poolclass=StaticPool
        )
    else:
        engine = create_engine(db_url, connect_args={})

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()

def ensure_schema_migrations():
    """Ensure newly added columns and tables exist in existing database without breaking data."""
    try:
        # Import models so Base.metadata knows about all tables including stock_opname_revisions
        import app.models
        Base.metadata.create_all(bind=engine)

        with engine.connect() as conn:
            # 1. products.code (Kode Produk 8 Digit) & products.unit_id
            try:
                conn.execute(text("ALTER TABLE products ADD COLUMN code VARCHAR(50) NULL;"))
                conn.commit()
            except Exception:
                pass

            try:
                conn.execute(text("ALTER TABLE products ADD COLUMN unit_id INT NULL;"))
                conn.commit()
            except Exception:
                pass

            try:
                conn.execute(text("ALTER TABLE products ADD COLUMN rack_id INT NULL;"))
                conn.commit()
            except Exception:
                pass

            try:
                conn.execute(text("ALTER TABLE products ADD COLUMN order_fraction INT NOT NULL DEFAULT 1;"))
                conn.commit()
            except Exception:
                pass

            try:
                conn.execute(text("ALTER TABLE products ADD COLUMN min_order_qty INT NOT NULL DEFAULT 1;"))
                conn.commit()
            except Exception:
                pass

            try:
                conn.execute(text("ALTER TABLE products ADD COLUMN lead_time_days INT NOT NULL DEFAULT 3;"))
                conn.commit()
            except Exception:
                pass

            try:
                conn.execute(text("ALTER TABLE products ADD COLUMN safety_stock_days INT NOT NULL DEFAULT 3;"))
                conn.commit()
            except Exception:
                pass

            try:
                conn.execute(text("ALTER TABLE products ADD COLUMN target_coverage_days INT NOT NULL DEFAULT 14;"))
                conn.commit()
            except Exception:
                pass

            try:
                conn.execute(text("ALTER TABLE suppliers ADD COLUMN lead_time_days INT NOT NULL DEFAULT 3;"))
                conn.commit()
            except Exception:
                pass

            # Backfill 8-digit unique code for existing products if empty
            try:
                rows = conn.execute(text("SELECT id, code, sku FROM products;")).fetchall()
                for r in rows:
                    p_id, p_code, p_sku = r[0], r[1], r[2]
                    if not p_code or str(p_code).strip() == "":
                        new_c = f"{p_id:08d}"
                        conn.execute(text(f"UPDATE products SET code = '{new_c}' WHERE id = {p_id};"))
                conn.commit()
            except Exception:
                pass

            # 2. stock_opname_items initial baseline & revised flags
            for col, col_type in [
                ("initial_physical_qty_display", "INT NOT NULL DEFAULT 0"),
                ("initial_physical_qty_warehouse", "INT NOT NULL DEFAULT 0"),
                ("initial_total_physical_qty", "INT NOT NULL DEFAULT 0"),
                ("is_revised", "TINYINT(1) NOT NULL DEFAULT 0")
            ]:
                try:
                    conn.execute(text(f"ALTER TABLE stock_opname_items ADD COLUMN {col} {col_type};"))
                    conn.commit()
                except Exception:
                    pass

            # 3. stock_opname_sessions status enum modification on MySQL
            try:
                conn.execute(text("ALTER TABLE stock_opname_sessions MODIFY COLUMN status ENUM('IN_PROGRESS', 'DRAFT_RECONCILED', 'FINALIZED', 'CANCELLED') NOT NULL DEFAULT 'IN_PROGRESS';"))
                conn.commit()
            except Exception:
                pass

            # 4. daily_stock_balances cleanup & breakdown columns
            for old_col in ["in_qty", "out_qty", "adjustment_qty"]:
                try:
                    conn.execute(text(f"ALTER TABLE daily_stock_balances DROP COLUMN {old_col};"))
                    conn.commit()
                except Exception:
                    pass

            daily_cols = [
                "purchase_qty INT NOT NULL DEFAULT 0",
                "sales_return_qty INT NOT NULL DEFAULT 0",
                "opname_surplus_qty INT NOT NULL DEFAULT 0",
                "transfer_in_qty INT NOT NULL DEFAULT 0",
                "other_in_qty INT NOT NULL DEFAULT 0",
                "total_in_qty INT NOT NULL DEFAULT 0",
                "sales_qty INT NOT NULL DEFAULT 0",
                "purchase_return_qty INT NOT NULL DEFAULT 0",
                "damage_loss_qty INT NOT NULL DEFAULT 0",
                "opname_deficit_qty INT NOT NULL DEFAULT 0",
                "transfer_out_qty INT NOT NULL DEFAULT 0",
                "other_out_qty INT NOT NULL DEFAULT 0",
                "total_out_qty INT NOT NULL DEFAULT 0"
            ]
            for col_def in daily_cols:
                try:
                    conn.execute(text(f"ALTER TABLE daily_stock_balances ADD COLUMN {col_def};"))
                    conn.commit()
                except Exception:
                    pass

            # 5. monthly_stock_balances cleanup & breakdown columns
            for old_col in ["in_qty", "out_qty", "adjustment_qty"]:
                try:
                    conn.execute(text(f"ALTER TABLE monthly_stock_balances DROP COLUMN {old_col};"))
                    conn.commit()
                except Exception:
                    pass

            for col_def in daily_cols:
                try:
                    conn.execute(text(f"ALTER TABLE monthly_stock_balances ADD COLUMN {col_def};"))
                    conn.commit()
                except Exception:
                    pass

            # 6. daily_closings.monthly_closing_id
            try:
                conn.execute(text("ALTER TABLE daily_closings ADD COLUMN monthly_closing_id INT NULL;"))
                conn.commit()
            except Exception:
                pass

            # 7. products.max_warehouse_stock, products.max_display_stock & products.supplier_id
            try:
                conn.execute(text("ALTER TABLE products ADD COLUMN max_warehouse_stock INT NOT NULL DEFAULT 100;"))
                conn.commit()
            except Exception:
                pass
            try:
                conn.execute(text("ALTER TABLE products ADD COLUMN max_display_stock INT NOT NULL DEFAULT 50;"))
                conn.commit()
            except Exception:
                pass
            try:
                conn.execute(text("ALTER TABLE products ADD COLUMN supplier_id INT NULL;"))
                conn.commit()
            except Exception:
                pass

            # 8. suppliers enhanced columns (PKP, NPWP, City, Bank Details, Notes, Updated_at)
            supplier_cols = [
                "city VARCHAR(100) NULL",
                "npwp VARCHAR(50) NULL",
                "is_pkp TINYINT(1) NOT NULL DEFAULT 0",
                "bank_name VARCHAR(50) NULL",
                "bank_account_no VARCHAR(50) NULL",
                "bank_account_name VARCHAR(100) NULL",
                "notes TEXT NULL",
                "updated_at DATETIME NULL"
            ]
            for col_def in supplier_cols:
                try:
                    conn.execute(text(f"ALTER TABLE suppliers ADD COLUMN {col_def};"))
                    conn.commit()
                except Exception:
                    pass

            # 9. purchase_requests.supplier_id
            try:
                conn.execute(text("ALTER TABLE purchase_requests ADD COLUMN supplier_id INT NULL;"))
                conn.commit()
            except Exception:
                pass

            # 10. transactions.customer_id
            try:
                conn.execute(text("ALTER TABLE transactions ADD COLUMN customer_id INT NULL;"))
                conn.commit()
            except Exception:
                pass

            # 11. is_synced flags across transactional & customer tables
            for tbl in ["customers", "shift_logs", "cash_movements", "transactions", "daily_closings"]:
                try:
                    conn.execute(text(f"ALTER TABLE {tbl} ADD COLUMN is_synced TINYINT(1) NOT NULL DEFAULT 1;"))
                    conn.commit()
                except Exception:
                    pass

            # 12. promotions enhanced columns
            promo_cols = [
                "category_id INT NULL",
                "reward_product_id INT NULL",
                "reward_qty INT NOT NULL DEFAULT 1",
                "is_stackable TINYINT(1) NOT NULL DEFAULT 0",
                "floor_price_protection TINYINT(1) NOT NULL DEFAULT 1",
                "target_tier VARCHAR(30) NOT NULL DEFAULT 'ALL'",
                "auto_price_tag TINYINT(1) NOT NULL DEFAULT 1",
                "updated_at DATETIME NULL"
            ]
            for col_def in promo_cols:
                try:
                    conn.execute(text(f"ALTER TABLE promotions ADD COLUMN {col_def};"))
                    conn.commit()
                except Exception:
                    pass

            # 13. PHASE 2 OPTIMIZATIONS: Critical Indexes & Redundant Index Cleanup
            # DB-001: Unique Index on products.code (eliminates Full Table Scan on barcode scan)
            try:
                conn.execute(text("CREATE UNIQUE INDEX ix_products_code ON products (code);"))
                conn.commit()
            except Exception:
                pass

            # DB-002: Unique Index on product_stocks(warehouse_store_id, product_id, rack_shelf_id)
            try:
                # First drop old non-unique index if present
                try:
                    conn.execute(text("ALTER TABLE product_stocks DROP INDEX idx_store_product_rack;"))
                    conn.commit()
                except Exception:
                    pass
                conn.execute(text("CREATE UNIQUE INDEX uq_store_product_rack ON product_stocks (warehouse_store_id, product_id, rack_shelf_id);"))
                conn.commit()
            except Exception:
                pass

            # DB-003: Composite Index on stock_movements(product_id, created_at) (eliminates filesort)
            try:
                conn.execute(text("CREATE INDEX idx_mov_prod_created ON stock_movements (product_id, created_at);"))
                conn.commit()
            except Exception:
                pass

            # DB-005: Composite Index on transactions(store_id, created_at)
            try:
                conn.execute(text("CREATE INDEX idx_trx_store_created ON transactions (store_id, created_at);"))
                conn.commit()
            except Exception:
                pass

            # DB-006: Composite Index on transactions(created_at DESC, id DESC)
            try:
                conn.execute(text("CREATE INDEX idx_trx_created_id ON transactions (created_at DESC, id DESC);"))
                conn.commit()
            except Exception:
                pass

            # DB-007: Composite Index on transaction_details(transaction_id, product_id)
            try:
                conn.execute(text("CREATE INDEX idx_td_trx_prod ON transaction_details (transaction_id, product_id);"))
                conn.commit()
            except Exception:
                pass

            # DB-004: Drop redundant secondary indexes on clustered primary key (id) in MySQL
            if db_url.startswith("mysql"):
                try:
                    rows = conn.execute(text("""
                        SELECT table_name, index_name 
                        FROM information_schema.statistics 
                        WHERE table_schema = DATABASE() 
                          AND index_name != 'PRIMARY'
                        GROUP BY table_name, index_name
                        HAVING COUNT(*) = 1 AND MAX(column_name) = 'id'
                    """)).fetchall()
                    for tbl, idx in rows:
                        try:
                            conn.execute(text(f"ALTER TABLE `{tbl}` DROP INDEX `{idx}`;"))
                        except Exception:
                            pass
                    conn.commit()
                except Exception:
                    pass

            # 14. PHASE 4 CONCURRENCY: Idempotency Keys for BPB & Purchase Returns (CONC-003)
            for tbl, uq_name in [("goods_receipts", "uq_gr_idempotency"), ("purchase_returns", "uq_pret_idempotency")]:
                try:
                    conn.execute(text(f"ALTER TABLE `{tbl}` ADD COLUMN idempotency_key VARCHAR(64) NULL;"))
                    conn.commit()
                except Exception:
                    pass
                try:
                    conn.execute(text(f"CREATE UNIQUE INDEX `{uq_name}` ON `{tbl}` (idempotency_key);"))
                    conn.commit()
                except Exception:
                    pass

            # 15. CASH MOVEMENTS (NON-POS CASH IN & CASH OUT) & CLOSING BREAKDOWN
            cash_mov_cols = [
                ("category", "VARCHAR(100) NULL"),
                ("voucher_no", "VARCHAR(50) NULL"),
                ("person_in_charge", "VARCHAR(100) NULL")
            ]
            for col_name, col_type in cash_mov_cols:
                try:
                    conn.execute(text(f"ALTER TABLE cash_movements ADD COLUMN {col_name} {col_type};"))
                    conn.commit()
                except Exception:
                    pass

            if db_url.startswith("mysql"):
                try:
                    conn.execute(text("ALTER TABLE cash_movements MODIFY COLUMN movement_type ENUM('FLOAT_ADD', 'PAID_OUT', 'EXPENSE', 'OTHER_INCOME', 'CASH_DROP') NOT NULL;"))
                    conn.commit()
                except Exception:
                    pass

            try:
                conn.execute(text("CREATE INDEX idx_cash_mov_voucher ON cash_movements (voucher_no);"))
                conn.commit()
            except Exception:
                pass

            daily_close_cols = [
                ("total_other_income", "DECIMAL(15,2) DEFAULT 0.00"),
                ("total_expenses", "DECIMAL(15,2) DEFAULT 0.00"),
                ("total_cash_drops", "DECIMAL(15,2) DEFAULT 0.00"),
                ("total_float_adds", "DECIMAL(15,2) DEFAULT 0.00")
            ]
            for col_name, col_type in daily_close_cols:
                try:
                    conn.execute(text(f"ALTER TABLE daily_closings ADD COLUMN {col_name} {col_type};"))
                    conn.commit()
                except Exception:
                    pass

            # 16. USERS: Brute-force protection columns
            try:
                conn.execute(text("ALTER TABLE users ADD COLUMN failed_login_attempts INT NOT NULL DEFAULT 0;"))
                conn.commit()
            except Exception:
                pass
            try:
                conn.execute(text("ALTER TABLE users ADD COLUMN locked_until DATETIME NULL;"))
                conn.commit()
            except Exception:
                pass
    except Exception as e:
        logger.warning(f"Schema migration info: {e}")

def get_db():
    db = SessionLocal()
    try:
        yield db
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
