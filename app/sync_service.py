import os
import json
import logging
from datetime import datetime, date
from decimal import Decimal
from sqlalchemy import create_engine, text, inspect
from sqlalchemy.orm import sessionmaker

from app.config import settings
from app.models import (
    Base, Role, User, WarehouseStore, RackShelf, Category, Unit,
    Supplier, Customer, Product, ProductStock, Promotion, PriceTagQueue,
    DailyStockBalance, ShiftLog, CashMovement, Transaction, TransactionDetail,
    DailyClosing
)

logger = logging.getLogger(__name__)
SQLITE_DB_PATH = os.path.abspath("tokoku.db")
SQLITE_URL = f"sqlite:///{SQLITE_DB_PATH}"
SYNC_METADATA_FILE = os.path.abspath("sync_metadata.json")

def get_sqlite_engine():
    return create_engine(SQLITE_URL, connect_args={"check_same_thread": False})

def get_mysql_engine():
    mysql_url = settings.DATABASE_URL
    if mysql_url.startswith("mysql"):
        return create_engine(mysql_url, pool_pre_ping=True)
    return None

def get_last_sync_info():
    if os.path.exists(SYNC_METADATA_FILE):
        try:
            with open(SYNC_METADATA_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {"last_sync_time": None, "status": "Belum pernah disinkronkan", "total_records": 0}

def save_last_sync_info(info_dict):
    try:
        with open(SYNC_METADATA_FILE, "w", encoding="utf-8") as f:
            json.dump(info_dict, f, indent=2, default=str)
    except Exception as e:
        logger.warning(f"Gagal menyimpan sync metadata: {e}")

def get_sync_status():
    """
    Mengambil status sinkronisasi, kondisi koneksi MySQL, ukuran file SQLite lokal,
    dan jumlah antrian transaksi offline yang belum diunggah ke MySQL.
    """
    mysql_connected = False
    mysql_engine = get_mysql_engine()
    if mysql_engine:
        try:
            with mysql_engine.connect() as conn:
                conn.execute(text("SELECT 1"))
            mysql_connected = True
        except Exception:
            mysql_connected = False
        finally:
            mysql_engine.dispose()

    sqlite_exists = os.path.exists(SQLITE_DB_PATH)
    sqlite_size_kb = round(os.path.getsize(SQLITE_DB_PATH) / 1024, 1) if sqlite_exists else 0

    pending_offline_count = 0
    if sqlite_exists:
        try:
            sqlite_engine = get_sqlite_engine()
            with sqlite_engine.connect() as conn:
                # Periksa apakah tabel transactions ada
                inspector = inspect(sqlite_engine)
                if "transactions" in inspector.get_table_names():
                    res = conn.execute(text("SELECT COUNT(*) FROM transactions WHERE is_synced = 0")).scalar()
                    pending_offline_count = res or 0
            sqlite_engine.dispose()
        except Exception:
            pass

    sync_info = get_last_sync_info()

    from app.database import engine as current_app_engine
    is_offline = "sqlite" in str(current_app_engine.url)

    return {
        "current_engine": "sqlite" if is_offline else "mysql",
        "is_offline_mode": is_offline,
        "mysql_connected": mysql_connected,
        "sqlite_exists": sqlite_exists,
        "sqlite_size_kb": sqlite_size_kb,
        "sqlite_path": SQLITE_DB_PATH,
        "last_sync_time": sync_info.get("last_sync_time"),
        "status": sync_info.get("status", "Siap"),
        "pending_offline_trxs": pending_offline_count,
        "tables_summary": sync_info.get("tables_summary", {})
    }

def ensure_sqlite_schema_migrations(sqlite_engine):
    """
    Memastikan kolom baru pada SQLite lokal (tokoku.db) ditambahkan dengan ALTER TABLE
    apabila file SQLite sudah ada sebelumnya dari versi skema lama.
    """
    try:
        inspector = inspect(sqlite_engine)
        tables = inspector.get_table_names()
        with sqlite_engine.connect() as conn:
            # 1. products
            if "products" in tables:
                p_cols = [c["name"] for c in inspector.get_columns("products")]
                if "code" not in p_cols:
                    conn.execute(text("ALTER TABLE products ADD COLUMN code VARCHAR(50);"))
                if "unit_id" not in p_cols:
                    conn.execute(text("ALTER TABLE products ADD COLUMN unit_id INTEGER;"))
                if "supplier_id" not in p_cols:
                    conn.execute(text("ALTER TABLE products ADD COLUMN supplier_id INTEGER;"))
                if "min_display_stock" not in p_cols:
                    conn.execute(text("ALTER TABLE products ADD COLUMN min_display_stock INTEGER DEFAULT 5;"))
                if "min_warehouse_stock" not in p_cols:
                    conn.execute(text("ALTER TABLE products ADD COLUMN min_warehouse_stock INTEGER DEFAULT 10;"))
                if "max_display_stock" not in p_cols:
                    conn.execute(text("ALTER TABLE products ADD COLUMN max_display_stock INTEGER DEFAULT 50;"))
                if "max_warehouse_stock" not in p_cols:
                    conn.execute(text("ALTER TABLE products ADD COLUMN max_warehouse_stock INTEGER DEFAULT 100;"))

            # 2. stock_opname_items
            if "stock_opname_items" in tables:
                so_cols = [c["name"] for c in inspector.get_columns("stock_opname_items")]
                if "initial_physical_qty_display" not in so_cols:
                    conn.execute(text("ALTER TABLE stock_opname_items ADD COLUMN initial_physical_qty_display INTEGER DEFAULT 0;"))
                if "initial_physical_qty_warehouse" not in so_cols:
                    conn.execute(text("ALTER TABLE stock_opname_items ADD COLUMN initial_physical_qty_warehouse INTEGER DEFAULT 0;"))
                if "initial_total_physical_qty" not in so_cols:
                    conn.execute(text("ALTER TABLE stock_opname_items ADD COLUMN initial_total_physical_qty INTEGER DEFAULT 0;"))
                if "is_revised" not in so_cols:
                    conn.execute(text("ALTER TABLE stock_opname_items ADD COLUMN is_revised INTEGER DEFAULT 0;"))

            # 3. units
            if "units" in tables:
                u_cols = [c["name"] for c in inspector.get_columns("units")]
                if "symbol" not in u_cols:
                    conn.execute(text("ALTER TABLE units ADD COLUMN symbol VARCHAR(20);"))

            conn.commit()
    except Exception as e:
        logger.warning(f"Error ensuring SQLite schema migrations: {e}")

def sync_mysql_to_sqlite_mirror():
    """
    Menyalin seluruh Master Data dari MySQL Server ke Database SQLite Lokal (tokoku.db).
    Sehingga saat koneksi MySQL terputus, seluruh data user, produk, harga, dan stok
    sudah tersedia secara offline.
    """
    mysql_engine = get_mysql_engine()
    if not mysql_engine:
        return {"success": False, "message": "URL Database MySQL tidak dikonfigurasi."}

    try:
        with mysql_engine.connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception as e:
        return {"success": False, "message": f"Koneksi ke MySQL Server gagal: {e}"}

    sqlite_engine = get_sqlite_engine()

    try:
        # 1. Buat seluruh tabel di SQLite jika belum ada & migrasikan kolom baru
        Base.metadata.create_all(bind=sqlite_engine)
        ensure_sqlite_schema_migrations(sqlite_engine)

        MySQLSession = sessionmaker(bind=mysql_engine)
        SQLiteSession = sessionmaker(bind=sqlite_engine)

        mysql_db = MySQLSession()
        sqlite_db = SQLiteSession()

        synced_counts = {}

        # 2. Daftar Model Master yang Harus Disinkronkan secara Berurutan (Dependency Order)
        master_models = [
            (Role, "roles"),
            (WarehouseStore, "warehouses_stores"),
            (RackShelf, "racks_shelves"),
            (Category, "categories"),
            (Unit, "units"),
            (Supplier, "suppliers"),
            (User, "users"),
            (Customer, "customers"),
            (Product, "products"),
            (ProductStock, "product_stocks"),
            (Promotion, "promotions"),
            (PriceTagQueue, "price_tag_queues"),
            (DailyStockBalance, "daily_stock_balances"),
        ]

        for model_cls, table_name in master_models:
            # Ambil semua data dari MySQL
            src_rows = mysql_db.query(model_cls).all()
            
            # Bersihkan tabel SQLite lama untuk master data agar 100% konsisten
            sqlite_db.query(model_cls).delete()
            
            for row in src_rows:
                # Salin attribute dict bersih (kecuali relationship instance)
                row_dict = {}
                for col in model_cls.__table__.columns:
                    val = getattr(row, col.name, None)
                    row_dict[col.name] = val
                
                # Buat objek baru untuk SQLite
                new_obj = model_cls(**row_dict)
                sqlite_db.add(new_obj)

            sqlite_db.commit()
            synced_counts[table_name] = len(src_rows)
            logger.info(f"Synced {len(src_rows)} records into SQLite `{table_name}`.")

        # Tutup sesi
        mysql_db.close()
        sqlite_db.close()

        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        total_records = sum(synced_counts.values())

        metadata = {
            "last_sync_time": now_str,
            "status": "Sinkronisasi Berhasil",
            "total_records": total_records,
            "tables_summary": synced_counts
        }
        save_last_sync_info(metadata)

        return {
            "success": True,
            "message": f"Berhasil menyinkronkan {total_records} data master dari MySQL ke SQLite lokal.",
            "last_sync_time": now_str,
            "synced_tables": synced_counts
        }

    except Exception as e:
        logger.error(f"Error during MySQL to SQLite sync: {e}")
        return {"success": False, "message": f"Terjadi kesalahan saat sinkronisasi: {e}"}
    finally:
        mysql_engine.dispose()
        sqlite_engine.dispose()

def sync_offline_trxs_to_mysql():
    """
    Mengunggah seluruh transaksi & pelanggan yang dibuat saat offline di SQLite (is_synced = False)
    ke Database MySQL Server saat koneksi MySQL sudah online kembali.
    """
    mysql_engine = get_mysql_engine()
    if not mysql_engine:
        return {"success": False, "message": "MySQL Server belum dikonfigurasi."}

    try:
        with mysql_engine.connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception as e:
        return {"success": False, "message": f"MySQL Server masih offline: {e}"}

    if not os.path.exists(SQLITE_DB_PATH):
        return {"success": True, "message": "Tidak ada database offline lokal.", "synced_count": 0}

    sqlite_engine = get_sqlite_engine()

    try:
        MySQLSession = sessionmaker(bind=mysql_engine)
        SQLiteSession = sessionmaker(bind=sqlite_engine)

        mysql_db = MySQLSession()
        sqlite_db = SQLiteSession()

        synced_trxs = 0
        synced_customers = 0

        # 1. Sync Pelanggan Baru yang didaftarkan offline
        offline_customers = sqlite_db.query(Customer).filter(Customer.is_synced == False).all()
        for cust in offline_customers:
            exist = mysql_db.query(Customer).filter(
                (Customer.phone == cust.phone) | (Customer.code == cust.code)
            ).first()
            if not exist:
                cust_dict = {col.name: getattr(cust, col.name) for col in Customer.__table__.columns}
                cust_dict["is_synced"] = True
                new_c = Customer(**cust_dict)
                mysql_db.add(new_c)
            cust.is_synced = True
            synced_customers += 1
        mysql_db.commit()
        sqlite_db.commit()

        # 2. Sync Sesi Shift Offline
        offline_shifts = sqlite_db.query(ShiftLog).filter(ShiftLog.is_synced == False).all()
        for sh in offline_shifts:
            exist = mysql_db.query(ShiftLog).filter(ShiftLog.shift_number == sh.shift_number).first()
            if not exist:
                sh_dict = {col.name: getattr(sh, col.name) for col in ShiftLog.__table__.columns}
                sh_dict["is_synced"] = True
                mysql_db.add(ShiftLog(**sh_dict))
            sh.is_synced = True
        mysql_db.commit()
        sqlite_db.commit()

        # 3. Sync Transaksi Kasir Offline
        offline_trxs = sqlite_db.query(Transaction).filter(Transaction.is_synced == False).all()
        for trx in offline_trxs:
            exist = mysql_db.query(Transaction).filter(Transaction.transaction_no == trx.transaction_no).first()
            if not exist:
                trx_dict = {col.name: getattr(trx, col.name) for col in Transaction.__table__.columns if col.name != "details"}
                trx_dict["is_synced"] = True
                new_trx = Transaction(**trx_dict)
                mysql_db.add(new_trx)
                mysql_db.flush()

                # Sync details
                for d in trx.details:
                    d_dict = {col.name: getattr(d, col.name) for col in TransactionDetail.__table__.columns if col.name != "id"}
                    d_dict["transaction_id"] = new_trx.id
                    mysql_db.add(TransactionDetail(**d_dict))

            trx.is_synced = True
            synced_trxs += 1

        mysql_db.commit()
        sqlite_db.commit()

        # Tutup sesi
        mysql_db.close()
        sqlite_db.close()

        return {
            "success": True,
            "message": f"Berhasil mengunggah {synced_trxs} transaksi dan {synced_customers} pelanggan offline ke MySQL Server.",
            "synced_trxs_count": synced_trxs,
            "synced_customers_count": synced_customers
        }

    except Exception as e:
        logger.error(f"Error syncing offline transactions to MySQL: {e}")
        return {"success": False, "message": f"Gagal mengunggah transaksi offline: {e}"}
    finally:
        mysql_engine.dispose()
        sqlite_engine.dispose()
