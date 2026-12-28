import os
import json
import logging
from datetime import datetime, date, timedelta
from decimal import Decimal
from enum import Enum
from sqlalchemy import create_engine, text, inspect, func
from sqlalchemy.orm import sessionmaker, selectinload

from app.config import CUSTOMER_TIER_DISCOUNTS, settings
from app.auth import has_permission
from app.utils.timezone import get_now_wib_naive
from app.utils.money import to_decimal, quantize_money, ZERO_MONEY
from app.models import (
    Base, Role, User, WarehouseStore, RackShelf, Category, Unit,
    Supplier, Customer, CustomerTierEnum, Product, ProductStock, ProductPriceHistory,
    Promotion, PromotionTypeEnum, PriceTagQueue,
    DailyStockBalance, ShiftLog, CashMovement, Transaction, TransactionDetail,
    TransactionPayment, PaymentMethodEnum, DailyClosing, StockMovement, MovementTypeEnum, ShiftStatusEnum,
    CashMovementEnum, AccountsReceivable, DebtStatusEnum, AuditLog
)

import sys
logger = logging.getLogger(__name__)
_SYNC_BASE_DIR = (
    os.path.dirname(os.path.abspath(sys.executable))
    if getattr(sys, "frozen", False)
    else os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
)
SQLITE_DB_PATH = os.path.join(_SYNC_BASE_DIR, "tokoku.db")
SQLITE_URL = f"sqlite:///{SQLITE_DB_PATH}"
SYNC_METADATA_FILE = os.path.join(_SYNC_BASE_DIR, "sync_metadata.json")

import threading
from sqlalchemy.pool import NullPool

# Thread-safe lock untuk memastikan hanya satu proses sinkronisasi SQLite yang berjalan dalam satu waktu
_SYNC_LOCK = threading.Lock()

def get_sqlite_engine(enable_fk: bool = True):
    eng = create_engine(SQLITE_URL, connect_args={"check_same_thread": False, "timeout": 60}, poolclass=NullPool)
    from sqlalchemy import event
    import sqlite3

    @event.listens_for(eng, "connect")
    def _configure_sqlite_conn(dbapi_connection, connection_record):
        if isinstance(dbapi_connection, sqlite3.Connection):
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA busy_timeout = 60000;")
            try:
                cursor.execute("PRAGMA journal_mode = WAL;")
            except Exception:
                pass
            if not enable_fk:
                cursor.execute("PRAGMA foreign_keys = OFF;")
            else:
                cursor.execute("PRAGMA foreign_keys = ON;")
            cursor.close()
    return eng


def get_mysql_engine():
    from app.database import engine
    if "mysql" in str(engine.url):
        return engine
    return None


def _safe_dispose_mysql(eng):
    from app.database import engine
    if eng and eng is not engine:
        try:
            eng.dispose()
        except Exception:
            pass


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
            _safe_dispose_mysql(mysql_engine)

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
    Memastikan seluruh tabel dan kolom pada SQLite lokal (tokoku.db) 100% cocok dengan
    definisi SQLAlchemy Model di Base.metadata (menambahkan kolom yang belum ada dengan ALTER TABLE).
    """
    try:
        Base.metadata.create_all(bind=sqlite_engine)

        with sqlite_engine.connect() as conn:
            inspector = inspect(conn)
            existing_tables = set(inspector.get_table_names())
            for table_name, table in Base.metadata.tables.items():
                if table_name in existing_tables:
                    existing_cols = {c["name"] for c in inspector.get_columns(table_name)}
                    for col in table.columns:
                        if col.name not in existing_cols:
                            try:
                                col_type = col.type.compile(dialect=sqlite_engine.dialect)

                                default_clause = ""
                                if col.default is not None and hasattr(col.default, "arg") and col.default.arg is not None:
                                    if isinstance(col.default.arg, bool):
                                        default_clause = f" DEFAULT {1 if col.default.arg else 0}"
                                    elif isinstance(col.default.arg, (int, float)):
                                        default_clause = f" DEFAULT {col.default.arg}"
                                    elif isinstance(col.default.arg, str):
                                        default_clause = f" DEFAULT '{col.default.arg}'"
                                
                                alter_sql = f"ALTER TABLE `{table_name}` ADD COLUMN `{col.name}` {col_type}{default_clause};"
                                conn.execute(text(alter_sql))
                                logger.info(f"SQLite migration: Added missing column `{col.name}` to table `{table_name}`")
                            except Exception as ex_col:
                                logger.warning(f"Could not add column `{col.name}` to `{table_name}`: {ex_col}")
            conn.commit()
    except Exception as e:
        logger.warning(f"Error ensuring SQLite schema migrations: {e}")

def sync_mysql_to_sqlite_mirror(mysql_session=None, mode="full", since_time=None):
    """
    Menyalin Master Data dari MySQL Server ke Database SQLite Lokal (tokoku.db).
    Mode:
      - 'full': Membersihkan dan menyalin seluruh tabel master dari awal.
      - 'delta': Hanya memperbarui baris data yang mengalami perubahan sejak last_sync_time
                 (atau since_time) menggunakan INSERT OR REPLACE INTO di SQLite.
    Sehingga saat koneksi MySQL terputus, seluruh data user, produk, harga, dan stok
    sudah tersedia secara offline.
    Dilengkapi thread lock agar proses tidak pernah berjalan ganda/bentrok.
    """
    if not _SYNC_LOCK.acquire(blocking=False):
        logger.info("Sinkronisasi Master Data ke SQLite sedang berlangsung di thread lain. Permintaan baru dilewati.")
        return {"success": True, "message": "Proses sinkronisasi sedang berlangsung di latar belakang."}

    mysql_db = None
    sqlite_db = None
    should_close_mysql = False
    mysql_engine = None
    sqlite_engine = None

    try:
        mysql_engine = None if mysql_session else get_mysql_engine()
        if not mysql_session and not mysql_engine:
            return {"success": False, "message": "URL Database MySQL tidak dikonfigurasi."}

        sqlite_engine = get_sqlite_engine(enable_fk=False)

        # 1. Pastikan skema tabel MySQL (pasca-restore backup versi lama) dan SQLite sudah sinkron
        try:
            from app.migrations import run_all_migrations, ensure_orm_columns_exist
            target_mysql_bind = mysql_engine or (mysql_session.get_bind() if mysql_session is not None else None)
            if target_mysql_bind is not None:
                added_cols = ensure_orm_columns_exist(target_mysql_bind)
                if added_cols > 0:
                    run_all_migrations(target_mysql_bind, raise_on_error=False, force_recheck=True)
        except Exception as mig_err:
            logger.warning(f"Pemeriksaan skema MySQL sebelum mirror sync: {mig_err}")

        ensure_sqlite_schema_migrations(sqlite_engine)

        if mysql_session is not None:
            mysql_db = mysql_session
            should_close_mysql = False
        else:
            MySQLSession = sessionmaker(bind=mysql_engine)
            mysql_db = MySQLSession()
            should_close_mysql = True

        SQLiteSession = sessionmaker(bind=sqlite_engine)
        sqlite_db = SQLiteSession()

        # Nonaktifkan Foreign Key checks pada sesi SQLite selama proses mirror sync
        sqlite_db.execute(text("PRAGMA foreign_keys = OFF;"))
        sqlite_db.commit()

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
        ]

        # Evaluasi mode sinkronisasi (full vs delta)
        last_info = get_last_sync_info()
        last_sync_time_str = since_time or last_info.get("last_sync_time")
        since_dt = None
        if mode == "delta":
            if not last_sync_time_str or not os.path.exists(SQLITE_DB_PATH):
                logger.info("Database SQLite belum ada atau belum pernah disinkronkan. Mengalihkan delta sync ke full sync.")
                mode = "full"
            else:
                try:
                    since_dt = datetime.strptime(str(last_sync_time_str)[:19], "%Y-%m-%d %H:%M:%S")
                    # ⚡ Toleransi selisih jam (clock drift buffer) 15 menit agar perubahan di server tidak terlewat
                    since_dt = max(datetime.min, since_dt - timedelta(minutes=15))
                except Exception:
                    since_dt = None
                    mode = "full"

        # 3. Bersihkan tabel SQLite lama dengan urutan TERBALIK hanya jika mode == "full"
        if mode == "full":
            # 🛡️ PENCEGAHAN HILANG DATA: Cek apakah ada transaksi atau pelanggan offline yang belum diunggah
            inspector = inspect(sqlite_engine)
            table_names = set(inspector.get_table_names())
            pending_trxs = 0
            pending_custs = 0
            pending_shifts = 0
            pending_cash_movs = 0
            for tbl_name, var_name in (
                ("transactions", "pending_trxs"),
                ("customers", "pending_custs"),
                ("shift_logs", "pending_shifts"),
                ("cash_movements", "pending_cash_movs"),
            ):
                if tbl_name in table_names:
                    try:
                        cnt = sqlite_db.execute(text(f"SELECT COUNT(*) FROM {tbl_name} WHERE is_synced = 0")).scalar() or 0
                        if var_name == "pending_trxs":
                            pending_trxs = cnt
                        elif var_name == "pending_custs":
                            pending_custs = cnt
                        elif var_name == "pending_shifts":
                            pending_shifts = cnt
                        else:
                            pending_cash_movs = cnt
                    except Exception as cnt_err:
                        logger.error(f"[SYNC] Gagal memeriksa data offline tabel '{tbl_name}': {cnt_err}")
                        return {
                            "success": False,
                            "message": f"Mirror Penuh Ditolak: gagal memverifikasi data offline di tabel '{tbl_name}'. Silakan coba ulang atau cek SQLite lokal."
                        }

            if pending_trxs > 0 or pending_custs > 0 or pending_shifts > 0 or pending_cash_movs > 0:
                logger.warning(
                    f"[SYNC] Mirror penuh ditolak: pending transaksi={pending_trxs}, pelanggan={pending_custs}, "
                    f"shift={pending_shifts}, mutasi_kas={pending_cash_movs}."
                )
                return {
                    "success": False,
                    "message": (
                        f"Mirror Penuh Ditolak: Masih terdapat {pending_trxs} transaksi offline, {pending_shifts} shift, "
                        f"{pending_cash_movs} mutasi kas, dan {pending_custs} pelanggan baru "
                        f"di SQLite lokal yang belum diunggah ke MySQL Server!\n\n"
                        f"Silakan jalankan 'Unggah Transaksi Offline' terlebih dahulu agar data kasir tidak terhapus."
                    )
                }

            for model_cls, table_name in reversed(master_models):
                sqlite_db.query(model_cls).delete(synchronize_session=False)
            sqlite_db.commit()

        # 4. Masukkan data master baru dari MySQL ke SQLite secara Dependency Order (parent ke child)
        # ⚡ OPTIMASI 100K+ SKU: Streaming bertahap (yield_per) per 1.000 baris agar konsumsi RAM konstan O(1)
        CHUNK_SIZE = 1000
        from sqlalchemy.dialects.sqlite import insert as sqlite_insert

        for model_cls, table_name in master_models:
            col_names = [col.name for col in model_cls.__table__.columns]
            # SQLite hard cap SQLITE_MAX_VARIABLE_NUMBER=32766; jaga batch delta di bawah 30.000 bind param
            batch_limit = max(1, min(CHUNK_SIZE, 30000 // max(1, len(col_names)))) if mode == "delta" else CHUNK_SIZE
            batch_dicts = []
            total_copied = 0

            # Jika mode delta dan model memiliki updated_at, filter hanya baris yang diperbarui
            if mode == "delta" and since_dt is not None and hasattr(model_cls, "updated_at"):
                query = mysql_db.query(model_cls).filter(model_cls.updated_at >= since_dt)
            else:
                query = mysql_db.query(model_cls)

            for row in query.yield_per(CHUNK_SIZE):
                row_dict = {col_name: getattr(row, col_name, None) for col_name in col_names}
                batch_dicts.append(row_dict)
                if len(batch_dicts) >= batch_limit:
                    if mode == "delta":
                        stmt = sqlite_insert(model_cls).values(batch_dicts)
                        conflict_kw = {
                            "index_elements": [model_cls.id],
                            "set_": {c.name: c for c in stmt.excluded if c.name != "id"}
                        }
                        if hasattr(model_cls, "is_synced"):
                            conflict_kw["where"] = (model_cls.is_synced == True)
                        stmt = stmt.on_conflict_do_update(**conflict_kw)
                        sqlite_db.execute(stmt)
                    else:
                        sqlite_db.bulk_insert_mappings(model_cls, batch_dicts)
                    sqlite_db.commit()
                    total_copied += len(batch_dicts)
                    batch_dicts.clear()

            if batch_dicts:
                if mode == "delta":
                    stmt = sqlite_insert(model_cls).values(batch_dicts)
                    conflict_kw = {
                        "index_elements": [model_cls.id],
                        "set_": {c.name: c for c in stmt.excluded if c.name != "id"}
                    }
                    if hasattr(model_cls, "is_synced"):
                        conflict_kw["where"] = (model_cls.is_synced == True)
                    stmt = stmt.on_conflict_do_update(**conflict_kw)
                    sqlite_db.execute(stmt)
                else:
                    sqlite_db.bulk_insert_mappings(model_cls, batch_dicts)
                sqlite_db.commit()
                total_copied += len(batch_dicts)
                batch_dicts.clear()
            else:
                sqlite_db.commit()

            synced_counts[table_name] = total_copied
            logger.info(f"Synced ({mode}) {total_copied} records into SQLite `{table_name}`.")

        # 5. Aktifkan kembali Foreign Key checks setelah seluruh data master terpasang
        sqlite_db.execute(text("PRAGMA foreign_keys = ON;"))
        sqlite_db.commit()

        now_str = get_now_wib_naive().strftime("%Y-%m-%d %H:%M:%S")
        total_records = sum(synced_counts.values())

        metadata = {
            "last_sync_time": now_str,
            "status": f"Sinkronisasi Berhasil ({'Delta' if mode == 'delta' else 'Penuh'})",
            "mode": mode,
            "total_records": total_records,
            "tables_summary": synced_counts
        }
        save_last_sync_info(metadata)
        logger.info(f"Mirror sync ({mode}) selesai: {total_records} record master data diproses ke SQLite lokal '{SQLITE_DB_PATH}'.")

        return {
            "success": True,
            "mode": mode,
            "message": (
                f"Berhasil menyinkronkan {total_records} data master secara delta (perubahan sejak {last_sync_time_str})."
                if mode == "delta" else
                f"Berhasil menyinkronkan {total_records} data master dari MySQL ke SQLite lokal."
            ),
            "last_sync_time": now_str,
            "synced_tables": synced_counts
        }

    except Exception as e:
        if sqlite_db is not None:
            try:
                sqlite_db.rollback()
            except Exception:
                pass
        logger.error(f"Error during MySQL to SQLite sync: {e}")
        return {"success": False, "message": "Terjadi kesalahan saat sinkronisasi data master ke SQLite lokal."}
    finally:
        if should_close_mysql and mysql_db is not None:
            try:
                mysql_db.close()
            except Exception:
                pass
        if sqlite_db is not None:
            try:
                sqlite_db.close()
            except Exception:
                pass
        _safe_dispose_mysql(mysql_engine)
        if sqlite_engine:
            try:
                sqlite_engine.dispose()
            except Exception:
                pass
        _SYNC_LOCK.release()


def _sync_ar_and_customer_stats(mysql_db, trx_obj, payments_raw):
    """Mencatat piutang tempo (CREDIT/SPLIT) & memperbarui statistik belanja pelanggan."""
    from app.utils.money import to_decimal, quantize_money, ZERO_MONEY
    g_tot = quantize_money(to_decimal(getattr(trx_obj, "grand_total", 0)))

    if getattr(trx_obj, "customer_id", None):
        cust = mysql_db.query(Customer).filter(Customer.id == trx_obj.customer_id).with_for_update().first()
        if cust:
            cust.total_transactions = (cust.total_transactions or 0) + 1
            cust.total_spent = quantize_money(to_decimal(cust.total_spent) + g_tot)
            cust.last_transaction_date = trx_obj.created_at or get_now_wib_naive()

    pm = getattr(trx_obj, "payment_method", None)
    pm_str = (pm.value if hasattr(pm, "value") else str(pm or "")).upper()
    credit_amt = ZERO_MONEY
    point_amt = ZERO_MONEY
    if pm_str == "CREDIT":
        credit_amt = g_tot
    elif pm_str == "POINT":
        point_amt = g_tot
    elif pm_str == "SPLIT" and payments_raw:
        for p in payments_raw:
            p_m = p.get("payment_method") if isinstance(p, dict) else getattr(p, "payment_method", None)
            p_m_str = (p_m.value if hasattr(p_m, "value") else str(p_m or "")).upper()
            amt_v = p.get("amount") if isinstance(p, dict) else getattr(p, "amount", 0)
            if p_m_str == "CREDIT":
                credit_amt += quantize_money(to_decimal(amt_v))
            elif p_m_str == "POINT":
                point_amt += quantize_money(to_decimal(amt_v))
    if pm_str == "POINT" or point_amt > ZERO_MONEY:
        raise ValueError(
            f"Transaksi offline {trx_obj.transaction_no} ditolak: pembayaran Poin Member tidak diizinkan saat offline."
        )

    if credit_amt > ZERO_MONEY:
        exists_ar = mysql_db.query(AccountsReceivable.id).filter(
            (AccountsReceivable.transaction_id == trx_obj.id)
            | (AccountsReceivable.receivable_no == f"AR-{trx_obj.transaction_no}")
        ).first()
        if not exists_ar:
            trx_dt = (trx_obj.created_at or get_now_wib_naive()).date()
            cust_rec = mysql_db.query(Customer).filter(Customer.id == trx_obj.customer_id).first() if trx_obj.customer_id else None
            terms = (cust_rec.payment_terms_days if cust_rec and cust_rec.payment_terms_days else 14)
            mysql_db.add(AccountsReceivable(
                receivable_no=f"AR-{trx_obj.transaction_no}",
                store_id=trx_obj.store_id,
                customer_id=trx_obj.customer_id,
                customer_name=trx_obj.customer_name or (cust_rec.name if cust_rec else "Pelanggan Offline"),
                transaction_id=trx_obj.id,
                transaction_date=trx_dt,
                due_date=trx_dt + timedelta(days=terms),
                total_amount=credit_amt,
                paid_amount=ZERO_MONEY,
                discount_amount=ZERO_MONEY,
                penalty_amount=ZERO_MONEY,
                remaining_amount=credit_amt,
                status=DebtStatusEnum.UNPAID,
                notes=f"Piutang otomatis sinkronisasi offline {trx_obj.transaction_no}",
                created_by=trx_obj.user_id,
            ))


def _load_server_pricing_context(mysql_db, all_prod_ids: set, cutoff_90d: datetime):
    """Muat katalog produk, riwayat harga 90 hari, dan promo aktif untuk validasi server-side transaksi offline."""
    prod_map = {
        p.id: p for p in mysql_db.query(Product).filter(Product.id.in_(all_prod_ids)).all()
    } if all_prod_ids else {}
    hist_price_map = {}
    if all_prod_ids:
        for ph in mysql_db.query(ProductPriceHistory).filter(
            ProductPriceHistory.product_id.in_(all_prod_ids),
            ProductPriceHistory.created_at >= cutoff_90d,
        ).all():
            s = hist_price_map.setdefault(ph.product_id, set())
            if ph.old_sell_price is not None:
                s.add(quantize_money(to_decimal(ph.old_sell_price)))
            if ph.new_sell_price is not None:
                s.add(quantize_money(to_decimal(ph.new_sell_price)))
    active_promos = mysql_db.query(Promotion).filter(
        (Promotion.is_active == True) | (Promotion.end_date.is_(None)) | (Promotion.end_date >= cutoff_90d.date())
    ).all()
    reward_promo_prod_ids = {
        pr.reward_product_id for pr in active_promos
        if pr.promo_type == PromotionTypeEnum.BUY_X_GET_Y and pr.reward_product_id
    }
    return prod_map, hist_price_map, active_promos, reward_promo_prod_ids


def _is_promo_valid_on_date(pr: Promotion, trx_date: date) -> bool:
    if pr.start_date is not None and pr.start_date > trx_date:
        return False
    if pr.end_date is not None and pr.end_date < trx_date:
        return False
    return bool(pr.is_active)


def _validate_server_trx_pricing(
    trx_no: str,
    raw_details: list,
    sum_detail_disc: Decimal,
    hdr_disc: Decimal,
    cust_obj,
    prod_map: dict,
    hist_price_map: dict,
    active_promos: list,
    reward_promo_prod_ids: set,
    trx_date: date = None,
):
    """Validasi otoritatif server atas harga jual (termasuk tier & histori) serta batas diskon promo/member."""
    eff_date = trx_date or get_now_wib_naive().date()
    dated_promos = [pr for pr in active_promos if _is_promo_valid_on_date(pr, eff_date)]
    dated_reward_ids = {
        pr.reward_product_id for pr in dated_promos
        if pr.promo_type == PromotionTypeEnum.BUY_X_GET_Y and pr.reward_product_id
    } if reward_promo_prod_ids else set()

    cust_disc_pct = Decimal(str(getattr(cust_obj, "discount_percent", 0) or 0))
    if cust_disc_pct <= 0 and cust_obj and getattr(cust_obj, "tier", None):
        tier_key = getattr(cust_obj.tier, "value", str(cust_obj.tier))
        cust_disc_pct = Decimal(str(CUSTOMER_TIER_DISCOUNTS.get(tier_key, 0) or 0))

    paid_qty_by_prod: dict = {}
    paid_qty_by_cat: dict = {}
    reward_qty_by_prod: dict = {}
    max_allowed_disc = Decimal("0.00")
    cart_net_base = Decimal("0.00")
    for raw_d in raw_details:
        prod_id = raw_d.get("product_id")
        prod = prod_map.get(prod_id)
        if not prod:
            raise ValueError(f"Produk ID #{prod_id} pada transaksi offline {trx_no} tidak ditemukan di server.")
        dq = _parse_sync_dec(raw_d.get("qty"))
        dp = _parse_sync_dec(raw_d.get("sell_price"))
        if raw_d.get("is_reward"):
            if prod_id not in dated_reward_ids:
                raise ValueError(
                    f"Item hadiah gratis #{prod_id} pada transaksi offline {trx_no} tidak cocok dengan promo BUY_X_GET_Y yang aktif."
                )
            reward_qty_by_prod[prod_id] = reward_qty_by_prod.get(prod_id, ZERO_MONEY) + dq
        else:
            allowed_prices = [quantize_money(to_decimal(prod.sell_price or 0))]
            if prod.tier_silver_min_qty and to_decimal(prod.tier_silver_min_qty) > 0 and dq >= to_decimal(prod.tier_silver_min_qty) and to_decimal(prod.tier_silver_price or 0) > ZERO_MONEY:
                allowed_prices.append(quantize_money(to_decimal(prod.tier_silver_price)))
            if prod.tier_gold_min_qty and to_decimal(prod.tier_gold_min_qty) > 0 and dq >= to_decimal(prod.tier_gold_min_qty) and to_decimal(prod.tier_gold_price or 0) > ZERO_MONEY:
                allowed_prices.append(quantize_money(to_decimal(prod.tier_gold_price)))
            if prod.tier_platinum_min_qty and to_decimal(prod.tier_platinum_min_qty) > 0 and dq >= to_decimal(prod.tier_platinum_min_qty) and to_decimal(prod.tier_platinum_price or 0) > ZERO_MONEY:
                allowed_prices.append(quantize_money(to_decimal(prod.tier_platinum_price)))
            allowed_prices.extend(hist_price_map.get(prod_id, ()))
            min_allowed_sell = min(allowed_prices)
            if dp + Decimal("0.01") < min_allowed_sell:
                raise ValueError(
                    f"Harga jual produk #{prod_id} ({prod.name}) pada transaksi offline {trx_no} di bawah harga resmi server."
                )
            cart_net_base += quantize_money(dq * dp)
            paid_qty_by_prod[prod_id] = paid_qty_by_prod.get(prod_id, ZERO_MONEY) + dq
            if prod.category_id is not None:
                paid_qty_by_cat[prod.category_id] = paid_qty_by_cat.get(prod.category_id, ZERO_MONEY) + dq

        member_disc_line = quantize_money(dq * dp * cust_disc_pct / Decimal("100"))
        best_promo_disc = Decimal("0.00")
        for pr in dated_promos:
            if pr.promo_type in (PromotionTypeEnum.BUY_X_GET_Y, PromotionTypeEnum.MIN_PURCHASE):
                continue
            if pr.product_id is None and pr.category_id is None:
                continue
            if pr.product_id is not None and pr.product_id != prod.id:
                continue
            if pr.category_id is not None and pr.category_id != prod.category_id:
                continue
            pr_pct = Decimal(str(pr.discount_percent or 0))
            pr_amt = to_decimal(pr.discount_amount or 0)
            cand = quantize_money((dq * dp * pr_pct / Decimal("100")) + (pr_amt * dq if pr.product_id else pr_amt))
            if cand > best_promo_disc:
                best_promo_disc = cand
        max_allowed_disc += (best_promo_disc + member_disc_line)

    # Promo MIN_PURCHASE berskop produk/kategori dihitung maksimal sekali per promo setelah syarat minimal belanja terpenuhi
    best_scoped_min_purchase = Decimal("0.00")
    for pr in dated_promos:
        if pr.promo_type != PromotionTypeEnum.MIN_PURCHASE or (pr.product_id is None and pr.category_id is None):
            continue
        eligible_base = ZERO_MONEY
        for raw_d in raw_details:
            if raw_d.get("is_reward"):
                continue
            p_obj = prod_map.get(raw_d.get("product_id"))
            if not p_obj:
                continue
            if pr.product_id is not None and pr.product_id != p_obj.id:
                continue
            if pr.category_id is not None and pr.category_id != p_obj.category_id:
                continue
            eligible_base += quantize_money(_parse_sync_dec(raw_d.get("qty")) * _parse_sync_dec(raw_d.get("sell_price")))
        min_amt = to_decimal(getattr(pr, "min_purchase_amount", 0) or 0)
        if eligible_base <= ZERO_MONEY or (min_amt > ZERO_MONEY and eligible_base < min_amt):
            continue
        pr_pct = Decimal(str(pr.discount_percent or 0))
        pr_amt = to_decimal(pr.discount_amount or 0)
        cand_mp = quantize_money((eligible_base * pr_pct / Decimal("100")) + pr_amt)
        if cand_mp > best_scoped_min_purchase:
            best_scoped_min_purchase = cand_mp
    max_allowed_disc += best_scoped_min_purchase

    # Validasi hak & batas kuantitas hadiah BUY_X_GET_Y berdasarkan item pemicu aktual
    for r_pid, req_r_qty in reward_qty_by_prod.items():
        max_entitled = ZERO_MONEY
        for pr in dated_promos:
            if pr.promo_type != PromotionTypeEnum.BUY_X_GET_Y or pr.reward_product_id != r_pid:
                continue
            min_q = to_decimal(getattr(pr, "min_purchase_qty", 1) or 1)
            if min_q <= ZERO_MONEY:
                min_q = Decimal("1")
            rew_q = to_decimal(getattr(pr, "reward_qty", 1) or 1)
            if pr.product_id is not None:
                trig_qty = paid_qty_by_prod.get(pr.product_id, ZERO_MONEY)
            elif pr.category_id is not None:
                trig_qty = paid_qty_by_cat.get(pr.category_id, ZERO_MONEY)
            else:
                trig_qty = sum(paid_qty_by_prod.values(), ZERO_MONEY)
            bundles = int(trig_qty // min_q)
            if bundles > 0:
                max_entitled += Decimal(str(bundles)) * rew_q
        if req_r_qty > max_entitled + Decimal("0.001"):
            raise ValueError(
                f"Kuantitas item hadiah gratis #{r_pid} pada transaksi offline {trx_no} melebihi hak promo BUY_X_GET_Y."
            )

    best_global_promo = Decimal("0.00")
    for pr in dated_promos:
        if pr.promo_type == PromotionTypeEnum.BUY_X_GET_Y or pr.product_id is not None or pr.category_id is not None:
            continue
        min_amt = to_decimal(getattr(pr, "min_purchase_amount", 0) or 0)
        if min_amt > ZERO_MONEY and cart_net_base < min_amt:
            continue
        pr_pct = Decimal(str(pr.discount_percent or 0))
        pr_amt = to_decimal(pr.discount_amount or 0)
        cand_global = quantize_money((cart_net_base * pr_pct / Decimal("100")) + pr_amt)
        if cand_global > best_global_promo:
            best_global_promo = cand_global
    max_allowed_disc += best_global_promo

    # Header discount_promo di POS sudah mencakup sum(detail.discount_amount) + diskon nota;
    # ambil max agar tidak menghitung ganda diskon item pada transaksi berdiskon yang sah.
    effective_disc = max(sum_detail_disc, hdr_disc)
    if effective_disc > (max_allowed_disc + Decimal("1.00")):
        raise ValueError(
            f"Total diskon transaksi offline {trx_no} melebihi batas promo/member yang sah di server."
        )


def _reject_offline_point_payment(trx_no: str, payment_method: object, payments_raw: list) -> str:
    pm_str = (payment_method.value if hasattr(payment_method, "value") else str(payment_method or "CASH")).upper()
    has_point_leg = False
    for p in (payments_raw or []):
        raw_m = p.get("payment_method") if isinstance(p, dict) else getattr(p, "payment_method", None)
        leg_m = (raw_m.value if hasattr(raw_m, "value") else str(raw_m or "")).upper()
        if leg_m == "POINT":
            has_point_leg = True
            break
    if pm_str == "POINT" or has_point_leg:
        raise ValueError(f"Transaksi offline {trx_no} ditolak: Pembayaran menggunakan Poin Member tidak diizinkan saat offline.")
    return pm_str


def _deduct_offline_sale_stock_and_cost(
    mysql_db,
    store_id: int,
    prod_id: int,
    rack_id: object,
    d_qty_dec: Decimal,
    trx_no: str,
    trx_user_id: int,
    created_at: datetime,
    mov_tag: object,
    dsb: object,
    relieve_cost_fn,
) -> tuple:
    """Potong stok dengan urutan kunci kanonik (store_id, product_id, id ASC) sebelum relieve_cost."""
    now_wib = get_now_wib_naive()
    store_stocks = mysql_db.query(ProductStock).filter(
        ProductStock.warehouse_store_id == store_id,
        ProductStock.product_id == prod_id,
    ).order_by(ProductStock.id.asc()).with_for_update().all()

    if not store_stocks:
        try:
            with mysql_db.begin_nested():
                new_stk = ProductStock(
                    product_id=prod_id,
                    warehouse_store_id=store_id,
                    rack_shelf_id=rack_id,
                    stock_qty=Decimal("0.000"),
                    updated_at=now_wib,
                )
                mysql_db.add(new_stk)
                mysql_db.flush()
            store_stocks = [new_stk]
        except Exception:
            store_stocks = mysql_db.query(ProductStock).filter(
                ProductStock.warehouse_store_id == store_id,
                ProductStock.product_id == prod_id,
            ).order_by(ProductStock.id.asc()).with_for_update().all()

    prioritized = sorted(
        store_stocks,
        key=lambda s: (
            0 if (rack_id is not None and s.rack_shelf_id == rack_id and s.stock_qty > 0) else
            1 if (rack_id is not None and s.rack_shelf_id == rack_id) else
            2 if s.stock_qty >= d_qty_dec else
            3 if s.stock_qty > 0 else 4,
            s.id or 0,
        ),
    )

    # Kunci ProductAvgCost setelah seluruh baris ProductStock dikunci (urutan kanonik anti AB-BA deadlock).
    applied_cost = relieve_cost_fn(mysql_db, store_id, prod_id, d_qty_dec)
    used_rack_id = rack_id
    rem = d_qty_dec
    mov_sub = 0

    for st in prioritized:
        if rem <= Decimal("0.000"):
            break
        avail = max(Decimal("0.000"), to_decimal(st.stock_qty))
        take = min(rem, avail)
        if take <= Decimal("0.000"):
            continue
        st.stock_qty = to_decimal(st.stock_qty) - take
        st.updated_at = now_wib
        rem -= take
        if used_rack_id is None:
            used_rack_id = st.rack_shelf_id
        mov_sub += 1
        mov_no = f"SALE-OFFLINE-{mov_tag}-{mov_sub}-{trx_no}" if mov_sub > 1 else f"SALE-OFFLINE-{mov_tag}-{trx_no}"
        if not mysql_db.query(StockMovement.id).filter(StockMovement.movement_no == mov_no).first():
            mysql_db.add(StockMovement(
                movement_no=mov_no,
                product_id=prod_id,
                from_store_id=store_id,
                from_rack_id=st.rack_shelf_id,
                qty=-take,
                unit_cost=applied_cost,
                movement_type=MovementTypeEnum.CASHIER_SALE,
                reference_no=trx_no,
                notes=f"Penjualan Offline Kasir No. {trx_no}",
                created_by=trx_user_id,
                created_at=created_at or now_wib,
            ))

    if rem > Decimal("0.000") and prioritized:
        fb = prioritized[0]
        fb.stock_qty = to_decimal(fb.stock_qty) - rem
        fb.updated_at = now_wib
        if used_rack_id is None:
            used_rack_id = fb.rack_shelf_id
        mov_no = f"SALE-OFFLINE-{mov_tag}-rem-{trx_no}" if mov_sub > 0 else f"SALE-OFFLINE-{mov_tag}-{trx_no}"
        if not mysql_db.query(StockMovement.id).filter(StockMovement.movement_no == mov_no).first():
            mysql_db.add(StockMovement(
                movement_no=mov_no,
                product_id=prod_id,
                from_store_id=store_id,
                from_rack_id=fb.rack_shelf_id,
                qty=-rem,
                unit_cost=applied_cost,
                movement_type=MovementTypeEnum.CASHIER_SALE,
                reference_no=trx_no,
                notes=f"Penjualan Offline Kasir No. {trx_no}",
                created_by=trx_user_id,
                created_at=created_at or now_wib,
            ))

    if dsb is not None:
        dsb.sales_qty = to_decimal(dsb.sales_qty or 0) + d_qty_dec
        dsb.total_out_qty = to_decimal(dsb.total_out_qty or 0) + d_qty_dec
        dsb.closing_qty = to_decimal(dsb.closing_qty or 0) - d_qty_dec

    return used_rack_id, applied_cost, quantize_money(d_qty_dec * applied_cost)


def _finalize_synced_shifts_and_eod(mysql_db, affected_shifts: set, affected_days: set, post_eod_batch_fn) -> None:
    """Rekalkulasi shift terdampak lalu perbarui jurnal EOD jika hari sudah ditutup."""
    try:
        from app.routers.shift_router import recalculate_shift_sales
        for s_id in sorted(affected_shifts):
            sh = mysql_db.query(ShiftLog).filter(ShiftLog.id == s_id).first()
            if sh:
                recalculate_shift_sales(mysql_db, sh)
        mysql_db.flush()
    except Exception as e_sh_recalc:
        logger.warning(f"[SYNC-OFFLINE] Gagal recalculate_shift_sales: {e_sh_recalc}")

    for s_id, t_date, u_id in sorted(affected_days):
        dc = mysql_db.query(DailyClosing).filter(
            DailyClosing.store_id == s_id,
            DailyClosing.closing_date == t_date
        ).first()
        if dc:
            start_dt = datetime.combine(t_date, datetime.min.time())
            end_dt = datetime.combine(t_date, datetime.max.time())
            mysql_db.query(Transaction).filter(
                Transaction.store_id == s_id,
                Transaction.created_at >= start_dt,
                Transaction.created_at <= end_dt,
                Transaction.daily_closing_id.is_(None)
            ).update({Transaction.daily_closing_id: dc.id}, synchronize_session=False)
            mysql_db.flush()

            # Sinkronkan kembali ringkasan angka pada DailyClosing (eager load payments + kurangi retur penjualan)
            from sqlalchemy.orm import selectinload
            from app.models import SalesReturn
            dc_trxs = mysql_db.query(Transaction).options(selectinload(Transaction.payments)).filter(
                Transaction.daily_closing_id == dc.id,
                (Transaction.status.is_(None) | (Transaction.status != "VOID")),
            ).all()
            if dc_trxs:
                m_tots = {
                    PaymentMethodEnum.CASH: Decimal("0.00"),
                    PaymentMethodEnum.QRIS: Decimal("0.00"),
                    PaymentMethodEnum.DEBIT: Decimal("0.00"),
                    PaymentMethodEnum.CREDIT: Decimal("0.00"),
                    PaymentMethodEnum.POINT: Decimal("0.00"),
                }
                gt_sum = Decimal("0.00")
                dpp_sum = Decimal("0.00")
                tax_sum = Decimal("0.00")
                for t_row in dc_trxs:
                    g_a = quantize_money(to_decimal(t_row.grand_total or 0))
                    gt_sum += g_a
                    dpp_sum += quantize_money(to_decimal(getattr(t_row, "dpp", 0) or 0))
                    tax_sum += quantize_money(to_decimal(getattr(t_row, "tax", 0) or 0))
                    if t_row.payment_method == PaymentMethodEnum.SPLIT and getattr(t_row, "payments", None):
                        for sp_row in t_row.payments:
                            if sp_row.payment_method in m_tots:
                                m_tots[sp_row.payment_method] += quantize_money(to_decimal(sp_row.amount or 0))
                    elif t_row.payment_method in m_tots:
                        m_tots[t_row.payment_method] += g_a
                    else:
                        m_tots[PaymentMethodEnum.CASH] += g_a

                # Kurangkan retur penjualan aktif pada tanggal yang sama agar Z-Report akurat
                ret_rows = mysql_db.query(
                    SalesReturn.refund_method,
                    SalesReturn.total_amount,
                    func.coalesce(SalesReturn.point_refund_amount, 0),
                    func.coalesce(SalesReturn.ar_refund_amount, 0),
                    func.coalesce(SalesReturn.tax_amount, 0),
                ).filter(
                    SalesReturn.store_id == s_id,
                    SalesReturn.return_date == t_date,
                    (SalesReturn.status.is_(None) | (SalesReturn.status != "CANCELLED")),
                ).all()
                pm_lookup = {pm.value: pm for pm in PaymentMethodEnum}
                for r_meth, r_tot, r_pt, r_ar, r_tax in ret_rows:
                    tot_r = quantize_money(to_decimal(r_tot or 0))
                    pt_r = quantize_money(to_decimal(r_pt or 0))
                    ar_r = quantize_money(to_decimal(r_ar or 0))
                    tax_r = quantize_money(to_decimal(r_tax or 0))
                    m_key = str(getattr(r_meth, "value", r_meth) or "CASH").upper()
                    if m_key == "POINT" and pt_r == ZERO_MONEY:
                        pt_r = tot_r
                    gt_sum = max(ZERO_MONEY, gt_sum - tot_r)
                    tax_sum = max(ZERO_MONEY, tax_sum - tax_r)
                    m_tots[PaymentMethodEnum.POINT] = max(ZERO_MONEY, m_tots[PaymentMethodEnum.POINT] - pt_r)
                    m_tots[PaymentMethodEnum.CREDIT] = max(ZERO_MONEY, m_tots[PaymentMethodEnum.CREDIT] - ar_r)
                    rem_r = max(ZERO_MONEY, tot_r - pt_r - ar_r)
                    target_pm = pm_lookup.get(m_key, PaymentMethodEnum.CASH)
                    if target_pm in m_tots:
                        m_tots[target_pm] = max(ZERO_MONEY, m_tots[target_pm] - rem_r)

                dc.total_transactions = len(dc_trxs)
                dc.grand_total_sales = gt_sum
                dc.total_cash = m_tots[PaymentMethodEnum.CASH]
                dc.total_qris = m_tots[PaymentMethodEnum.QRIS]
                dc.total_debit = m_tots[PaymentMethodEnum.DEBIT]
                dc.total_credit = m_tots[PaymentMethodEnum.CREDIT]
                dc.total_point = m_tots[PaymentMethodEnum.POINT]
                dc.total_dpp = dpp_sum
                dc.total_tax = tax_sum
                mysql_db.flush()

            try:
                post_eod_batch_fn(
                    mysql_db,
                    store_id=s_id,
                    closing_date=t_date,
                    daily_closing_id=dc.id,
                    user_id=u_id,
                    rebuild_if_exists=True,
                    allow_locked_period=False
                )
            except Exception as e_jr:
                logger.warning(f"[SYNC-OFFLINE] Gagal update jurnal EOD {t_date}: {e_jr}")


def sync_offline_trxs_to_mysql(current_user=None):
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
        logger.warning(f"[SYNC-OFFLINE] MySQL Server tidak dapat dihubungi: {e}")
        return {"success": False, "message": "MySQL Server masih offline atau tidak dapat dihubungi."}

    if not os.path.exists(SQLITE_DB_PATH):
        return {"success": True, "message": "Tidak ada database offline lokal.", "synced_count": 0}

    if not _SYNC_LOCK.acquire(blocking=False):
        return {"success": False, "status_code": 409, "message": "Proses sinkronisasi SQLite lain sedang berjalan. Coba beberapa saat lagi."}

    sqlite_engine = get_sqlite_engine()
    mysql_db = None
    sqlite_db = None

    try:
        MySQLSession = sessionmaker(bind=mysql_engine)
        SQLiteSession = sessionmaker(bind=sqlite_engine)

        mysql_db = MySQLSession()
        sqlite_db = SQLiteSession()

        synced_trxs = 0
        synced_customers = 0

        is_admin_actor = True
        forced_store_id = None
        forced_user_id = None
        if current_user is not None:
            from app.auth import has_permission
            is_admin_actor = bool(has_permission(current_user, "*"))
            if not is_admin_actor:
                forced_store_id = getattr(current_user, "warehouse_store_id", None)
                forced_user_id = getattr(current_user, "id", None)

        # 1. Sync Pelanggan Baru yang didaftarkan offline
        offline_customers = sqlite_db.query(Customer).filter(Customer.is_synced == False).all()
        cust_id_map = {}
        for cust in offline_customers:
            exist = mysql_db.query(Customer).filter(
                (Customer.phone == cust.phone) | (Customer.code == cust.code)
            ).first()
            if not exist:
                cust_dict = {col.name: getattr(cust, col.name) for col in Customer.__table__.columns if col.name != "id"}
                if not is_admin_actor:
                    cust_dict["tier"] = CustomerTierEnum.REGULAR
                    cust_dict["discount_percent"] = Decimal("0.00")
                    cust_dict["points_balance"] = 0
                    cust_dict["lifetime_points"] = 0
                    cust_dict["total_spent"] = Decimal("0.00")
                    cust_dict["total_transactions"] = 0
                    cust_dict["last_transaction_date"] = None
                cust_dict["is_synced"] = True
                new_c = Customer(**cust_dict)
                mysql_db.add(new_c)
                mysql_db.flush()
                cust_id_map[cust.id] = new_c.id
            else:
                cust_id_map[cust.id] = exist.id
            cust.is_synced = True
            synced_customers += 1

        from app.services.journal_service import is_period_locked, post_eod_batch
        from app.services.moving_average_service import relieve_cost

        # 2. Sync Sesi Shift Offline
        shift_id_map = {}
        offline_shifts = sqlite_db.query(ShiftLog).filter(ShiftLog.is_synced == False).all()
        for sh in offline_shifts:
            if forced_store_id is not None and int(sh.store_id or 0) != int(forced_store_id):
                raise ValueError(f"Shift offline #{sh.id} ditolak: bukan milik cabang toko akun Anda.")
            if sh.start_time and is_period_locked(mysql_db, sh.store_id, sh.start_time.year, sh.start_time.month):
                raise ValueError(f"Shift offline #{sh.id} ditolak: Periode {sh.start_time.year}-{sh.start_time.month:02d} sudah EOM LOCKED.")
            sh_q = mysql_db.query(ShiftLog).filter(
                ShiftLog.store_id == sh.store_id,
                ShiftLog.shift_number == sh.shift_number,
                ShiftLog.register_no == sh.register_no,
            )
            if sh.start_time is not None:
                sh_day_start = datetime.combine(sh.start_time.date(), datetime.min.time())
                sh_day_end = datetime.combine(sh.start_time.date(), datetime.max.time())
                sh_q = sh_q.filter(ShiftLog.start_time >= sh_day_start, ShiftLog.start_time <= sh_day_end)
            else:
                sh_q = sh_q.filter(ShiftLog.status == ShiftStatusEnum.OPEN)
            exist = sh_q.first()
            if not exist:
                sh_dict = {col.name: getattr(sh, col.name) for col in ShiftLog.__table__.columns if col.name != "id"}
                if forced_user_id is not None:
                    sh_dict["user_id"] = forced_user_id
                sh_dict["is_synced"] = True
                new_sh = ShiftLog(**sh_dict)
                mysql_db.add(new_sh)
                mysql_db.flush()
                shift_id_map[sh.id] = new_sh.id
            else:
                shift_id_map[sh.id] = exist.id
            sh.is_synced = True

        # 2.5 Sync Mutasi Kas (Cash In / Out) Offline
        offline_movs = sqlite_db.query(CashMovement).filter(CashMovement.is_synced == False).all()
        for mov in offline_movs:
            exist = None
            if mov.voucher_no:
                exist = mysql_db.query(CashMovement).filter(CashMovement.voucher_no == mov.voucher_no).first()
            if not exist:
                mov_dict = {col.name: getattr(mov, col.name) for col in CashMovement.__table__.columns if col.name != "id"}
                mov_dict["is_synced"] = True
                if mov.shift_id and mov.shift_id in shift_id_map:
                    mov_dict["shift_id"] = shift_id_map[mov.shift_id]
                target_sh_id = mov_dict.get("shift_id")
                sh_row = mysql_db.query(ShiftLog.id, ShiftLog.store_id).filter(ShiftLog.id == target_sh_id).first() if target_sh_id else None
                if forced_store_id is not None and (not sh_row or int(sh_row[1] or 0) != int(forced_store_id)):
                    raise ValueError("Mutasi kas offline ditolak: shift bukan milik cabang toko akun Anda.")
                mov_dt = (mov.created_at or get_now_wib_naive()).date()
                mov_store_chk = sh_row[1] if sh_row else forced_store_id
                if mov_store_chk and is_period_locked(mysql_db, mov_store_chk, mov_dt.year, mov_dt.month):
                    raise ValueError(f"Mutasi kas offline ditolak: Periode {mov_dt.year}-{mov_dt.month:02d} sudah EOM LOCKED.")
                if forced_user_id is not None:
                    mov_dict["created_by"] = forced_user_id
                mysql_db.add(CashMovement(**mov_dict))
            mov.is_synced = True

        # 3. Sync Transaksi Kasir Offline
        offline_trxs = (
            sqlite_db.query(Transaction)
            .options(selectinload(Transaction.details), selectinload(Transaction.payments))
            .filter(Transaction.is_synced == False)
            .all()
        )
        pricing_ctx = None
        cust_map = {}
        if current_user is not None and offline_trxs:
            now_wib = get_now_wib_naive()
            cutoff_90d = now_wib - timedelta(days=90)
            all_prod_ids = {
                getattr(d, "product_id", None)
                for t in offline_trxs
                for d in (getattr(t, "details", None) or [])
                if getattr(d, "product_id", None)
            }
            pricing_ctx = _load_server_pricing_context(mysql_db, all_prod_ids, cutoff_90d)
            all_cust_ids = {
                cust_id_map.get(getattr(t, "customer_id", None), getattr(t, "customer_id", None))
                for t in offline_trxs
                if getattr(t, "customer_id", None)
            }
            if all_cust_ids:
                cust_map = {
                    c.id: c for c in mysql_db.query(Customer).filter(Customer.id.in_(all_cust_ids)).all()
                }
        affected_days = set()
        affected_shifts = set(shift_id_map.values())
        # Pre-fetch transaction_no yang sudah ada sekali di luar loop (anti N+1)
        off_trx_nos = [t.transaction_no for t in offline_trxs if getattr(t, "transaction_no", None)]
        existing_trx_nos = set()
        for i in range(0, len(off_trx_nos), 500):
            existing_trx_nos.update(
                r[0] for r in mysql_db.query(Transaction.transaction_no).filter(
                    Transaction.transaction_no.in_(off_trx_nos[i:i + 500])
                ).all()
            )
        for trx in offline_trxs:
            exist = trx.transaction_no in existing_trx_nos
            if not exist:
                raw_pm_hdr = getattr(trx, "payment_method", None)
                pm_hdr = (raw_pm_hdr.value if hasattr(raw_pm_hdr, "value") else str(raw_pm_hdr or "")).upper()
                if pm_hdr == "TRANSFER":
                    raise ValueError(f"Transaksi offline {trx.transaction_no} ditolak: metode pembayaran TRANSFER tidak didukung di kasir POS.")
                if forced_store_id is not None and int(trx.store_id or 0) != int(forced_store_id):
                    raise ValueError(
                        f"Transaksi offline {trx.transaction_no} ditolak: bukan milik cabang toko akun Anda."
                    )
                _reject_offline_point_payment(trx.transaction_no, raw_pm_hdr, getattr(trx, "payments", []))
                if int(getattr(trx, "points_redeemed", 0) or 0) != 0:
                    raise ValueError(f"Transaksi offline {trx.transaction_no} ditolak: penukaran poin tidak diizinkan saat offline.")
                trx_date = (trx.created_at or get_now_wib_naive()).date()
                if is_period_locked(mysql_db, trx.store_id, trx_date.year, trx_date.month):
                    raise ValueError(
                        f"Transaksi offline {trx.transaction_no} ditolak: Periode {trx_date.year}-{trx_date.month:02d} sudah tutup buku permanen (EOM LOCKED)."
                    )
                trx_dict = {col.name: getattr(trx, col.name) for col in Transaction.__table__.columns if col.name not in ("id", "details", "payments")}
                trx_dict["points_redeemed"] = 0
                trx_dict["points_earned"] = 0
                trx_dict["is_synced"] = True
                if forced_user_id is not None:
                    trx_dict["user_id"] = forced_user_id
                if trx.shift_id and trx.shift_id in shift_id_map:
                    trx_dict["shift_id"] = shift_id_map[trx.shift_id]
                if trx.customer_id and trx.customer_id in cust_id_map:
                    trx_dict["customer_id"] = cust_id_map[trx.customer_id]
                if pricing_ctx is not None:
                    raw_d_list = [
                        {
                            "product_id": getattr(d, "product_id", None),
                            "qty": getattr(d, "qty", 0),
                            "sell_price": getattr(d, "sell_price", 0),
                            "discount_amount": getattr(d, "discount_amount", 0),
                            "is_reward": getattr(d, "is_reward", False),
                        }
                        for d in (trx.details or [])
                    ]
                    if not raw_d_list:
                        raise ValueError(f"Transaksi offline {trx.transaction_no} tidak memiliki rincian item.")
                    sum_d_disc = sum(_parse_sync_dec(x.get("discount_amount")) for x in raw_d_list)
                    hdr_disc = _parse_sync_dec(getattr(trx, "discount_promo", 0))
                    prod_map, hist_price_map, active_promos, reward_promo_prod_ids = pricing_ctx
                    _validate_server_trx_pricing(
                        trx.transaction_no,
                        raw_d_list,
                        sum_d_disc,
                        hdr_disc,
                        cust_map.get(trx_dict.get("customer_id")),
                        prod_map,
                        hist_price_map,
                        active_promos,
                        reward_promo_prod_ids,
                        trx_date=trx_date,
                    )
                new_trx = Transaction(**trx_dict)
                mysql_db.add(new_trx)
                mysql_db.flush()
                if new_trx.shift_id:
                    affected_shifts.add(new_trx.shift_id)

                # Sync details & potong stok di MySQL
                eff_trx_user_id = trx_dict.get("user_id") or trx.user_id or 1
                affected_days.add((trx.store_id, trx_date, eff_trx_user_id))
                trx_pids = list({d.product_id for d in (trx.details or []) if getattr(d, "product_id", None)})
                dsb_map = {
                    dsb.product_id: dsb
                    for dsb in mysql_db.query(DailyStockBalance).filter(
                        DailyStockBalance.store_id == trx.store_id,
                        DailyStockBalance.product_id.in_(trx_pids),
                        DailyStockBalance.balance_date == trx_date
                    ).all()
                } if trx_pids else {}
                # Sort details secara deterministik (product_id asc) agar urutan lock konsisten dengan POS checkout (anti-deadlock)
                sorted_details = sorted(trx.details, key=lambda x: (x.product_id or 0, getattr(x, 'id', 0) or 0))
                for det_idx, d in enumerate(sorted_details, 1):
                    d_dict = {col.name: getattr(d, col.name) for col in TransactionDetail.__table__.columns if col.name != "id"}
                    d_dict["transaction_id"] = new_trx.id
                    d_qty_dec = Decimal(str(d.qty or 0))
                    _, applied_cost, line_cost = _deduct_offline_sale_stock_and_cost(
                        mysql_db=mysql_db,
                        store_id=trx.store_id,
                        prod_id=d.product_id,
                        rack_id=d.rack_shelf_id,
                        d_qty_dec=d_qty_dec,
                        trx_no=trx.transaction_no,
                        trx_user_id=eff_trx_user_id,
                        created_at=trx.created_at or get_now_wib_naive(),
                        mov_tag=getattr(d, "id", None) or det_idx,
                        dsb=dsb_map.get(d.product_id),
                        relieve_cost_fn=relieve_cost,
                    )
                    d_dict["unit_cost"] = applied_cost
                    if "line_cost" in d_dict:
                        d_dict["line_cost"] = line_cost
                    mysql_db.add(TransactionDetail(**d_dict))

                # Sync multi-payment methods (split bill) ke MySQL dengan validasi nominal & metode
                for p in getattr(trx, "payments", []):
                    p_dict = {col.name: getattr(p, col.name) for col in TransactionPayment.__table__.columns if col.name != "id"}
                    pm_p = (p_dict.get("payment_method").value if hasattr(p_dict.get("payment_method"), "value") else str(p_dict.get("payment_method") or "")).upper()
                    if pm_p == "TRANSFER":
                        raise ValueError(f"Pembayaran transaksi offline {trx.transaction_no} ditolak: metode TRANSFER tidak didukung di kasir POS.")
                    for money_field in ("amount", "pay_amount"):
                        if money_field in p_dict and p_dict[money_field] is not None and _parse_sync_dec(p_dict[money_field]) < 0:
                            raise ValueError(f"{money_field} pembayaran transaksi {trx.transaction_no} tidak boleh negatif.")
                    p_dict["transaction_id"] = new_trx.id
                    mysql_db.add(TransactionPayment(**p_dict))
                if trx.transaction_no:
                    existing_trx_nos.add(trx.transaction_no)

                # Pastikan piutang tempo (CREDIT / SPLIT) tercipta di server
                _sync_ar_and_customer_stats(mysql_db, new_trx, getattr(trx, "payments", []))

            trx.is_synced = True
            synced_trxs += 1

        _finalize_synced_shifts_and_eod(mysql_db, affected_shifts, affected_days, post_eod_batch)


        mysql_db.commit()
        ledger_keys = (
            [(f"trx_{t.transaction_no}",) for t in offline_trxs if getattr(t, "transaction_no", None)]
            + [(f"shift_{s.id}",) for s in offline_shifts if getattr(s, "id", None) is not None]
            + [(f"cust_{c.code}",) for c in offline_customers if getattr(c, "code", None)]
            + [(f"mov_{m.voucher_no}",) for m in offline_movs if getattr(m, "voucher_no", None)]
        )
        if ledger_keys:
            sqlite_db.execute(text("CREATE TABLE IF NOT EXISTS _synced_ledger (sync_key TEXT PRIMARY KEY, synced_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP);"))
            for k_val, in ledger_keys:
                sqlite_db.execute(text("INSERT OR IGNORE INTO _synced_ledger (sync_key) VALUES (:k);"), {"k": k_val})
        sqlite_db.commit()

        return {
            "success": True,
            "message": f"Berhasil mengunggah {synced_trxs} transaksi dan {synced_customers} pelanggan offline ke MySQL Server.",
            "synced_trxs_count": synced_trxs,
            "synced_customers_count": synced_customers
        }

    except ValueError as ve:
        if mysql_db:
            try:
                mysql_db.rollback()
            except Exception:
                pass
        if sqlite_db:
            try:
                sqlite_db.rollback()
            except Exception:
                pass
        return {"success": False, "status_code": 400, "message": str(ve)}
    except Exception as e:
        if mysql_db:
            try:
                mysql_db.rollback()
            except Exception:
                pass
        if sqlite_db:
            try:
                sqlite_db.rollback()
            except Exception:
                pass
        logger.error(f"Error syncing offline transactions to MySQL: {e}", exc_info=True)
        return {"success": False, "message": "Gagal mengunggah transaksi offline ke server. Periksa log server."}
    finally:
        if mysql_db:
            try:
                mysql_db.close()
            except Exception:
                pass
        if sqlite_db:
            try:
                sqlite_db.close()
            except Exception:
                pass
        _safe_dispose_mysql(mysql_engine)
        if sqlite_engine:
            sqlite_engine.dispose()
        _SYNC_LOCK.release()


def _parse_sync_dt(val):
    if not val:
        return None
    if isinstance(val, datetime):
        return val
    try:
        return datetime.fromisoformat(str(val)[:19])
    except Exception:
        return None


def _parse_sync_dt_strict(val, field="tanggal"):
    dt = _parse_sync_dt(val)
    if dt is None:
        raise ValueError(f"Format {field} tidak valid: {val!r}")
    return dt


def _parse_sync_dec(val):
    """Parse desimal dari payload client; nilai rusak harus gagal, bukan jadi 0.00."""
    if val is None or str(val).strip() == "":
        return Decimal("0.00")
    try:
        dec = Decimal(str(val))
    except Exception:
        raise ValueError(f"Nilai desimal tidak valid: {val!r}")
    if not dec.is_finite():
        raise ValueError(f"Nilai desimal tidak valid: {val!r}")
    return dec


def process_incoming_client_sync(payload: dict, current_user=None) -> dict:
    """
    Memproses paket transaksi offline yang dikirim oleh workstation kasir client via HTTP API.
    Memasukkan pelanggan, shift, mutasi kas, transaksi, rincian, memotong stok di MySQL,
    dan merekonsiliasi jurnal EOD secara atomik.

    Identitas (store_id, user_id, status) TIDAK dipercaya dari payload: nilainya
    dipaksa dari user yang terautentikasi agar satu kasir tidak bisa menulis ke toko lain.
    """
    mysql_engine = get_mysql_engine()
    if not mysql_engine:
        return {"success": False, "message": "MySQL Server belum dikonfigurasi."}

    forced_user_id = getattr(current_user, "id", None)
    forced_store_id = getattr(current_user, "warehouse_store_id", None)
    is_admin_actor = bool(current_user is not None and has_permission(current_user, "*"))
    actor_role = getattr(current_user, "role", None) if current_user is not None else None
    actor_role_l = (getattr(actor_role, "name", "") or "").strip().lower()
    is_manager_or_admin = is_admin_actor or actor_role_l in ("admin", "supervisor", "manager") or bool(getattr(actor_role, "is_manager", False))

    MySQLSession = sessionmaker(bind=mysql_engine)
    mysql_db = MySQLSession()

    synced_trx_nos = []
    synced_shift_ids = []
    synced_customer_codes = []
    synced_cash_mov_vouchers = []
    synced_audit_log_ids = []

    try:
        # 1. Sync Customers offline
        cust_id_map = {}
        for cust in payload.get("customers", []):
            phone = cust.get("phone")
            code = cust.get("code")
            client_cust_id = cust.get("id")
            exist = mysql_db.query(Customer).filter(
                (Customer.phone == phone) | (Customer.code == code)
            ).first() if (phone or code) else None

            if not exist:
                # Hanya field identitas yang boleh datang dari client. Saldo poin,
                # total belanja, dan counter loyalitas selalu mulai dari nol.
                allowed_cust_fields = {
                    "code", "name", "phone", "email", "id_card_number", "gender",
                    "birth_date", "address", "city",
                    "payment_terms_days", "notes", "is_active",
                }
                cust_dict = {
                    col.name: cust[col.name]
                    for col in Customer.__table__.columns
                    if col.name in cust and col.name in allowed_cust_fields
                }
                cust_dict["tier"] = CustomerTierEnum.REGULAR
                cust_dict["discount_percent"] = Decimal("0.00")
                cust_dict["points_balance"] = 0
                cust_dict["lifetime_points"] = 0
                cust_dict["total_spent"] = Decimal("0.00")
                cust_dict["total_transactions"] = 0
                cust_dict["last_transaction_date"] = None
                cust_dict["is_synced"] = True
                new_cust = Customer(**cust_dict)
                mysql_db.add(new_cust)
                mysql_db.flush()
                if client_cust_id:
                    cust_id_map[client_cust_id] = new_cust.id
            else:
                if client_cust_id:
                    cust_id_map[client_cust_id] = exist.id
            if code:
                synced_customer_codes.append(code)

        from app.services.journal_service import is_period_locked, post_eod_batch
        from app.services.moving_average_service import relieve_cost

        # 2. Sync Shifts offline
        shift_id_map = {}
        affected_shifts = set()
        for sh in payload.get("shifts", []):
            client_shift_id = sh.get("id")
            shift_store_id = forced_store_id or sh.get("store_id")
            shift_user_id = forced_user_id or sh.get("user_id")
            if not shift_store_id or not shift_user_id:
                raise ValueError("Shift offline tidak memiliki store_id/user_id yang sah.")
            sh_start_dt = _parse_sync_dt(sh.get("start_time"))
            if sh_start_dt and is_period_locked(mysql_db, shift_store_id, sh_start_dt.year, sh_start_dt.month):
                raise ValueError(f"Shift offline ditolak: Periode {sh_start_dt.year}-{sh_start_dt.month:02d} sudah EOM LOCKED.")
            q = mysql_db.query(ShiftLog).filter(
                ShiftLog.store_id == shift_store_id,
                ShiftLog.shift_number == str(sh.get("shift_number")),
                ShiftLog.register_no == str(sh.get("register_no"))
            )
            exist = q.filter(func.date(ShiftLog.start_time) == sh_start_dt.date()).first() if sh_start_dt else q.first()

            if not exist:
                sh_dict = {}
                for col in ShiftLog.__table__.columns:
                    if col.name in ("id", "cash_movements", "transactions"):
                        continue
                    if col.name in sh:
                        val = sh[col.name]
                        if col.name in ("initial_cash_float", "expected_cash_end", "actual_cash_counted", "discrepancy_amount", "total_cash_sales", "total_qris_sales", "total_debit_sales", "total_credit_sales"):
                            sh_dict[col.name] = _parse_sync_dec(val)
                        elif col.name in ("start_time", "end_time", "reconciled_at"):
                            sh_dict[col.name] = _parse_sync_dt(val)
                        elif col.name in ("is_synced", "is_auto_closed", "is_reconciled"):
                            sh_dict[col.name] = bool(val)
                        else:
                            sh_dict[col.name] = val
                sh_dict["store_id"] = shift_store_id
                sh_dict["user_id"] = shift_user_id
                # Tolak klaim rekonsiliasi shift dari klien non-Admin (wajib rekonsiliasi di server)
                if forced_user_id is not None or (current_user is not None and not has_permission(current_user, "*")):
                    sh_dict["is_reconciled"] = False
                    sh_dict["reconciled_at"] = None
                sh_dict["reconciled_by"] = None
                try:
                    sh_dict["status"] = ShiftStatusEnum(str(sh_dict.get("status") or "CLOSED").upper())
                except ValueError:
                    sh_dict["status"] = ShiftStatusEnum.CLOSED
                sh_dict["is_synced"] = True
                new_sh = ShiftLog(**sh_dict)
                mysql_db.add(new_sh)
                mysql_db.flush()
                if client_shift_id:
                    shift_id_map[client_shift_id] = new_sh.id
                    affected_shifts.add(new_sh.id)
            else:
                if client_shift_id:
                    shift_id_map[client_shift_id] = exist.id
                    affected_shifts.add(exist.id)
            if client_shift_id:
                synced_shift_ids.append(client_shift_id)

        # 2.5 Sync Cash Movements offline
        if payload.get("cash_movements") and current_user is not None and not is_admin_actor:
            if not has_permission(current_user, "shift_cash_move"):
                raise ValueError("Akses ditolak: Anda tidak memiliki izin mutasi kas shift.")
        for mov in payload.get("cash_movements", []):
            voucher_no = mov.get("voucher_no")
            exist = mysql_db.query(CashMovement).filter(CashMovement.voucher_no == voucher_no).first() if voucher_no else None
            if not exist:
                mov_dict = {}
                for col in CashMovement.__table__.columns:
                    if col.name in ("id", "shift", "user"):
                        continue
                    if col.name in mov:
                        val = mov[col.name]
                        if col.name == "amount":
                            mov_dict[col.name] = _parse_sync_dec(val)
                        elif col.name == "created_at":
                            mov_dict[col.name] = _parse_sync_dt(val) or get_now_wib_naive()
                        else:
                            mov_dict[col.name] = val
                mov_dict["is_synced"] = True
                mov_dict["created_by"] = forced_user_id or mov.get("created_by")
                if not mov_dict.get("created_by"):
                    raise ValueError("Mutasi kas offline tidak memiliki created_by yang sah.")
                if mov_dict.get("amount", Decimal("0")) <= 0:
                    raise ValueError("Nominal mutasi kas harus lebih besar dari 0.")
                try:
                    mov_dict["movement_type"] = CashMovementEnum(str(mov_dict.get("movement_type")).upper())
                except ValueError:
                    raise ValueError(f"Tipe mutasi kas tidak valid: {mov_dict.get('movement_type')!r}")
                mov_store_id = forced_store_id or mov.get("store_id")
                mov_dt_chk = (mov_dict.get("created_at") or get_now_wib_naive()).date()
                if mov.get("shift_id") and mov["shift_id"] in shift_id_map:
                    mov_dict["shift_id"] = shift_id_map[mov["shift_id"]]
                    sh_st = mysql_db.query(ShiftLog.store_id).filter(ShiftLog.id == mov_dict["shift_id"]).first()
                    if sh_st:
                        mov_store_id = sh_st[0]
                elif mov.get("shift_id"):
                    sh_q = mysql_db.query(ShiftLog.id, ShiftLog.store_id).filter(ShiftLog.id == mov["shift_id"])
                    if mov_store_id:
                        sh_q = sh_q.filter(ShiftLog.store_id == mov_store_id)
                    if not is_manager_or_admin and forced_user_id is not None:
                        sh_q = sh_q.filter(ShiftLog.user_id == forced_user_id, ShiftLog.status == ShiftStatusEnum.OPEN)
                    sh_ok = sh_q.first()
                    if not sh_ok:
                        raise ValueError(f"Shift {mov['shift_id']} tidak ditemukan, sudah ditutup, atau bukan milik Anda.")
                    mov_dict["shift_id"] = sh_ok[0]
                    mov_store_id = sh_ok[1]
                else:
                    raise ValueError("Mutasi kas offline tidak memiliki shift_id.")
                if mov_store_id and is_period_locked(mysql_db, mov_store_id, mov_dt_chk.year, mov_dt_chk.month):
                    raise ValueError(f"Mutasi kas offline ditolak: Periode {mov_dt_chk.year}-{mov_dt_chk.month:02d} sudah EOM LOCKED.")
                mysql_db.add(CashMovement(**mov_dict))
            if voucher_no:
                synced_cash_mov_vouchers.append(voucher_no)

        # 3. Sync Transactions offline
        all_trxs = payload.get("transactions", [])
        now_wib = get_now_wib_naive()
        cutoff_90d = now_wib - timedelta(days=90)
        all_prod_ids = {
            d.get("product_id")
            for t in all_trxs
            for d in (t.get("details") or [])
            if d.get("product_id")
        }
        prod_map, hist_price_map, active_promos, reward_promo_prod_ids = _load_server_pricing_context(
            mysql_db, all_prod_ids, cutoff_90d
        )
        all_cust_ids = {
            cust_id_map.get(t.get("customer_id"), t.get("customer_id"))
            for t in all_trxs if t.get("customer_id")
        }
        cust_map = {
            c.id: c for c in mysql_db.query(Customer).filter(Customer.id.in_(all_cust_ids)).all()
        } if all_cust_ids else {}
        has_line_cost_col = "line_cost" in TransactionDetail.__table__.columns

        # Batch pre-fetch idempotency/transaction_no & valid rack_ids sekali di luar loop (anti N+1)
        inc_trx_nos = [t.get("transaction_no") for t in all_trxs if t.get("transaction_no")]
        inc_idem_keys = [t.get("idempotency_key") for t in all_trxs if t.get("idempotency_key")]
        existing_inc_nos = set()
        for i in range(0, len(inc_trx_nos), 500):
            existing_inc_nos.update(
                r[0] for r in mysql_db.query(Transaction.transaction_no).filter(
                    Transaction.transaction_no.in_(inc_trx_nos[i:i + 500])
                ).all()
            )
        existing_inc_idems = set()
        for i in range(0, len(inc_idem_keys), 500):
            existing_inc_idems.update(
                r[0] for r in mysql_db.query(Transaction.idempotency_key).filter(
                    Transaction.idempotency_key.in_(inc_idem_keys[i:i + 500])
                ).all()
            )
        valid_forced_rack_ids = (
            {r[0] for r in mysql_db.query(RackShelf.id).filter(RackShelf.warehouse_store_id == forced_store_id).all()}
            if forced_store_id else None
        )

        affected_days = set()
        for trx in all_trxs:
            trx_no = trx.get("transaction_no")
            idem_key = trx.get("idempotency_key")
            exist = (bool(idem_key) and idem_key in existing_inc_idems) or (bool(trx_no) and trx_no in existing_inc_nos)

            if exist:
                if trx_no:
                    synced_trx_nos.append(trx_no)
                continue

            trx_dict = {}
            for col in Transaction.__table__.columns:
                if col.name in ("id", "details", "payments"):
                    continue
                if col.name in trx:
                    val = trx[col.name]
                    if col.name in ("subtotal", "discount_promo", "tax", "dpp", "grand_total", "pay_amount", "change_amount"):
                        trx_dict[col.name] = _parse_sync_dec(val)
                    elif col.name == "created_at":
                        trx_dict[col.name] = _parse_sync_dt(val) or now_wib
                    elif col.name == "is_synced":
                        trx_dict[col.name] = True
                    else:
                        trx_dict[col.name] = val

            trx_store_id = forced_store_id or trx_dict.get("store_id")
            trx_user_id = forced_user_id or trx_dict.get("user_id")
            if not trx_store_id or not trx_user_id:
                raise ValueError("Transaksi offline tidak memiliki store_id/user_id yang sah.")
            if not forced_store_id:
                store_ok = mysql_db.query(WarehouseStore.id).filter(
                    WarehouseStore.id == trx_store_id,
                    WarehouseStore.is_active == True
                ).first()
                if not store_ok:
                    raise ValueError(f"Cabang/toko ID #{trx_store_id} pada transaksi {trx_no} tidak valid atau nonaktif.")
            trx_dict["store_id"] = trx_store_id
            trx_dict["user_id"] = trx_user_id
            trx_dict["status"] = "COMPLETED"
            trx_dict["daily_closing_id"] = None
            trx_dict["is_synced"] = True
            if int(trx.get("points_redeemed") or 0) != 0:
                raise ValueError(f"Transaksi offline {trx_no} ditolak: penukaran poin tidak diizinkan saat offline.")
            trx_dict["points_redeemed"] = 0
            trx_dict["points_earned"] = 0

            # Validasi konsistensi matematis item & header agar angka dimanipulasi tidak lolos ke DB pusat
            raw_details = trx.get("details", [])
            if not raw_details:
                raise ValueError(f"Transaksi offline {trx_no} tidak memiliki rincian item.")

            sum_detail_sub = Decimal("0.00")
            sum_detail_disc = Decimal("0.00")
            for raw_d in raw_details:
                dq = _parse_sync_dec(raw_d.get("qty"))
                if dq <= 0:
                    raise ValueError(f"Qty detail transaksi {trx_no} harus lebih besar dari 0.")
                dp = _parse_sync_dec(raw_d.get("sell_price"))
                dd = _parse_sync_dec(raw_d.get("discount_amount"))
                ds = _parse_sync_dec(raw_d.get("subtotal"))
                expected_d_sub = (dq * dp - dd).quantize(Decimal("0.01"))
                if not raw_d.get("is_reward") and abs(ds - expected_d_sub) > Decimal("5.00"):
                    raise ValueError(f"Subtotal item transaksi offline {trx_no} tidak konsisten dengan harga x qty.")
                sum_detail_sub += ds
                sum_detail_disc += dd
            hdr_sub = trx_dict.get("subtotal", Decimal("0.00"))
            hdr_disc = trx_dict.get("discount_promo", Decimal("0.00"))
            hdr_grand = trx_dict.get("grand_total", Decimal("0.00"))
            sum_detail_gross = sum_detail_sub + sum_detail_disc
            # POS menyimpan bruto pra-diskon di Transaction.subtotal dan neto pasca-diskon di TransactionDetail.subtotal
            sub_matches = (
                abs(hdr_sub - sum_detail_gross) <= Decimal("5.00")
                or (hdr_disc == ZERO_MONEY and abs(hdr_sub - sum_detail_sub) <= Decimal("5.00"))
            )
            if not sub_matches:
                raise ValueError(f"Subtotal transaksi offline {trx_no} tidak cocok dengan total rincian item.")
            if hdr_grand + Decimal("5.00") < max(Decimal("0.00"), hdr_sub - hdr_disc):
                raise ValueError(f"Grand total transaksi offline {trx_no} lebih rendah dari subtotal dikurangi diskon.")

            created_at = _parse_sync_dt_strict(trx.get("created_at"), "created_at")
            if created_at > now_wib + timedelta(minutes=5):
                raise ValueError(f"created_at transaksi {trx_no} berada di masa depan.")
            if created_at < cutoff_90d:
                raise ValueError(f"created_at transaksi {trx_no} terlalu lama (>90 hari).")
            trx_date_chk = created_at.date()
            if is_period_locked(mysql_db, trx_store_id, trx_date_chk.year, trx_date_chk.month):
                raise ValueError(
                    f"Transaksi offline {trx_no} ditolak: Periode {trx_date_chk.year}-{trx_date_chk.month:02d} sudah tutup buku permanen (EOM LOCKED)."
                )
            trx_dict["created_at"] = created_at

            for money_field in ("subtotal", "discount_promo", "tax", "dpp", "grand_total", "pay_amount", "change_amount"):
                if money_field in trx_dict and trx_dict[money_field] < 0:
                    raise ValueError(f"{money_field} transaksi {trx_no} tidak boleh negatif.")

            if trx.get("shift_id") and trx["shift_id"] in shift_id_map:
                trx_dict["shift_id"] = shift_id_map[trx["shift_id"]]
            elif trx.get("shift_id"):
                sh_q = mysql_db.query(ShiftLog.id).filter(
                    ShiftLog.id == trx["shift_id"],
                    ShiftLog.store_id == trx_store_id
                )
                if not is_manager_or_admin and forced_user_id is not None:
                    sh_q = sh_q.filter(ShiftLog.user_id == forced_user_id, ShiftLog.status == ShiftStatusEnum.OPEN)
                if trx.get("register_no"):
                    sh_q = sh_q.filter(ShiftLog.register_no == trx["register_no"])
                sh_ok = sh_q.first()
                if sh_ok:
                    trx_dict["shift_id"] = sh_ok[0]
                else:
                    fallback_q = mysql_db.query(ShiftLog.id).filter(
                        ShiftLog.store_id == trx_store_id,
                        ShiftLog.user_id == trx_user_id,
                        ShiftLog.status == ShiftStatusEnum.OPEN
                    ).order_by(ShiftLog.id.desc())
                    fallback_sh = fallback_q.first()
                    if not fallback_sh and is_manager_or_admin:
                        fallback_sh = mysql_db.query(ShiftLog.id).filter(
                            ShiftLog.store_id == trx_store_id
                        ).order_by(ShiftLog.id.desc()).first()
                    if fallback_sh:
                        trx_dict["shift_id"] = fallback_sh[0]
                    else:
                        recon_shift = ShiftLog(
                            shift_number="1",
                            register_no="POS-RECON",
                            store_id=trx_store_id,
                            user_id=trx_user_id,
                            start_time=created_at,
                            status=ShiftStatusEnum.CLOSED,
                            is_synced=True,
                            discrepancy_note="Auto-generated shift for offline transaction sync"
                        )
                        mysql_db.add(recon_shift)
                        mysql_db.flush()
                        trx_dict["shift_id"] = recon_shift.id
            else:
                raise ValueError(f"Transaksi offline {trx_no} tidak memiliki shift_id.")

            # Map customer_id sebelum evaluasi batas diskon member
            if trx.get("customer_id") and trx["customer_id"] in cust_id_map:
                trx_dict["customer_id"] = cust_id_map[trx["customer_id"]]
            elif trx.get("customer_id"):
                c_ok = cust_map.get(trx["customer_id"]) or mysql_db.query(Customer).filter(Customer.id == trx["customer_id"]).first()
                if not c_ok:
                    trx_dict["customer_id"] = None
                else:
                    cust_map[c_ok.id] = c_ok

            # Validasi otoritatif server atas harga katalog, promo hadiah, batas diskon & kecukupan pembayaran
            _validate_server_trx_pricing(
                trx_no,
                raw_details,
                sum_detail_disc,
                hdr_disc,
                cust_map.get(trx_dict.get("customer_id")),
                prod_map,
                hist_price_map,
                active_promos,
                reward_promo_prod_ids,
                trx_date=trx_date_chk,
            )

            raw_payments = trx.get("payments") or []
            pay_method_str = _reject_offline_point_payment(trx_no, trx_dict.get("payment_method"), raw_payments)
            if pay_method_str == "TRANSFER":
                raise ValueError(f"Transaksi offline {trx_no} ditolak: metode pembayaran TRANSFER tidak didukung di kasir POS.")
            try:
                PaymentMethodEnum(pay_method_str)
            except ValueError:
                raise ValueError(f"Transaksi offline {trx_no} ditolak: metode pembayaran '{pay_method_str}' tidak valid.")
            has_credit = (pay_method_str == "CREDIT") or any(
                (str(pm.get("payment_method") or "").upper() == "CREDIT") for pm in raw_payments
            )
            if has_credit:
                cust_obj = cust_map.get(trx_dict.get("customer_id"))
                if not cust_obj or not bool(getattr(cust_obj, "is_active", True)):
                    raise ValueError(f"Transaksi kredit offline {trx_no} wajib memilih pelanggan terdaftar yang aktif.")
            paid_cov = (
                sum(_parse_sync_dec(pm.get("amount")) for pm in raw_payments)
                if raw_payments else trx_dict.get("pay_amount", Decimal("0.00"))
            )
            if pay_method_str != "CREDIT" and (paid_cov + Decimal("0.01")) < hdr_grand:
                raise ValueError(f"Total pembayaran transaksi offline {trx_no} kurang dari grand total.")

            # Hitung ulang PPN & DPP secara otoritatif di server agar tidak dapat dipalsukan klien
            srv_ppn_rate = to_decimal(getattr(settings, "PPN_RATE", 0.0) or 0.0)
            srv_price_incl = bool(getattr(settings, "PRICE_INCLUDES_TAX", False))
            auth_dpp_total = ZERO_MONEY
            auth_tax_total = ZERO_MONEY
            auth_detail_tax = {}
            for d_idx_t, d_item_t in enumerate(raw_details):
                p_obj_t = prod_map.get(d_item_t.get("product_id"))
                is_txbl = bool(getattr(p_obj_t, "is_taxable", True)) if p_obj_t is not None else True
                if srv_ppn_rate <= ZERO_MONEY or not is_txbl:
                    auth_detail_tax[d_idx_t] = (is_txbl, ZERO_MONEY, ZERO_MONEY, ZERO_MONEY)
                    continue
                dq_t = _parse_sync_dec(d_item_t.get("qty"))
                dp_t = _parse_sync_dec(d_item_t.get("sell_price"))
                ds_t = _parse_sync_dec(d_item_t.get("subtotal"))
                gross_t = quantize_money(dq_t * dp_t)
                net_t = gross_t if d_item_t.get("is_reward") else ds_t
                if srv_price_incl:
                    div_t = Decimal("1.0") + (srv_ppn_rate / Decimal("100.0"))
                    base_t = quantize_money(net_t / div_t)
                    tax_t = quantize_money(net_t - base_t)
                else:
                    base_t = net_t
                    tax_t = quantize_money(base_t * srv_ppn_rate / Decimal("100.0"))
                auth_detail_tax[d_idx_t] = (is_txbl, srv_ppn_rate, base_t, tax_t)
                auth_dpp_total += base_t
                auth_tax_total += tax_t
            trx_dict["dpp"] = quantize_money(auth_dpp_total)
            trx_dict["tax"] = quantize_money(auth_tax_total)
            if srv_ppn_rate > ZERO_MONEY and not srv_price_incl:
                if hdr_grand + Decimal("5.00") < max(ZERO_MONEY, hdr_sub - hdr_disc + auth_tax_total):
                    raise ValueError(f"Grand total transaksi offline {trx_no} tidak mencakup PPN wajib server.")

            new_trx = Transaction(**trx_dict)
            mysql_db.add(new_trx)
            mysql_db.flush()
            if new_trx.shift_id:
                affected_shifts.add(new_trx.shift_id)

            trx_date = (new_trx.created_at or now_wib).date()
            affected_days.add((new_trx.store_id, trx_date, new_trx.user_id or 1))

            # Batch pre-fetch DailyStockBalance sekali per transaksi (cegah N+1 query per item)
            trx_prod_ids = list({d.get("product_id") for d in raw_details if d.get("product_id")})
            dsb_map = {
                dsb.product_id: dsb
                for dsb in mysql_db.query(DailyStockBalance).filter(
                    DailyStockBalance.store_id == new_trx.store_id,
                    DailyStockBalance.product_id.in_(trx_prod_ids),
                    DailyStockBalance.balance_date == trx_date
                ).all()
            } if trx_prod_ids else {}

            # Details (diurutkan product_id asc untuk canonical locking order)
            indexed_raw_details = sorted(
                enumerate(raw_details),
                key=lambda pair: (pair[1].get("product_id") or 0, pair[1].get("id") or 0)
            )
            for det_idx, (orig_idx, d) in enumerate(indexed_raw_details, 1):
                d_dict = {}
                for col in TransactionDetail.__table__.columns:
                    if col.name in ("id", "transaction_id"):
                        continue
                    if col.name in d:
                        val = d[col.name]
                        if col.name in ("qty", "sell_price", "discount_amount", "subtotal", "tax_rate", "tax_base", "tax_amount", "unit_cost"):
                            d_dict[col.name] = _parse_sync_dec(val)
                        elif col.name == "is_taxable":
                            d_dict[col.name] = bool(val)
                        else:
                            d_dict[col.name] = val
                is_txbl_a, rate_a, base_a, tax_a = auth_detail_tax.get(orig_idx, (True, ZERO_MONEY, ZERO_MONEY, ZERO_MONEY))
                d_dict["is_taxable"] = is_txbl_a
                d_dict["tax_rate"] = rate_a
                d_dict["tax_base"] = base_a
                d_dict["tax_amount"] = tax_a
                if d_dict.get("qty", Decimal("0")) <= 0:
                    raise ValueError(f"Qty detail transaksi {trx_no} harus lebih besar dari 0.")
                for money_field in ("sell_price", "discount_amount", "subtotal", "unit_cost", "tax_rate", "tax_base", "tax_amount"):
                    if money_field in d_dict and d_dict[money_field] < 0:
                        raise ValueError(f"{money_field} detail transaksi {trx_no} tidak boleh negatif.")
                if d_dict.get("rack_shelf_id") and valid_forced_rack_ids is not None:
                    if d_dict["rack_shelf_id"] not in valid_forced_rack_ids:
                        d_dict["rack_shelf_id"] = None
                d_dict["transaction_id"] = new_trx.id

                d_qty_dec = d_dict.get("qty", Decimal("0"))
                prod_id = d.get("product_id")
                rack_id = d_dict.get("rack_shelf_id")
                _, applied_cost, line_cost = _deduct_offline_sale_stock_and_cost(
                    mysql_db=mysql_db,
                    store_id=new_trx.store_id,
                    prod_id=prod_id,
                    rack_id=rack_id,
                    d_qty_dec=d_qty_dec,
                    trx_no=new_trx.transaction_no,
                    trx_user_id=new_trx.user_id,
                    created_at=new_trx.created_at or now_wib,
                    mov_tag=d.get("id") or det_idx,
                    dsb=dsb_map.get(prod_id),
                    relieve_cost_fn=relieve_cost,
                )
                d_dict["unit_cost"] = applied_cost
                if has_line_cost_col:
                    d_dict["line_cost"] = line_cost
                mysql_db.add(TransactionDetail(**d_dict))

            # Payments
            for p in raw_payments:
                p_dict = {}
                for col in TransactionPayment.__table__.columns:
                    if col.name in ("id", "transaction_id"):
                        continue
                    if col.name in p:
                        val = p[col.name]
                        if col.name in ("amount", "pay_amount"):
                            p_dict[col.name] = _parse_sync_dec(val)
                        elif col.name == "created_at":
                            p_dict[col.name] = _parse_sync_dt(val) or now_wib
                        else:
                            p_dict[col.name] = val
                pm_p = (p_dict.get("payment_method").value if hasattr(p_dict.get("payment_method"), "value") else str(p_dict.get("payment_method") or "")).upper()
                if pm_p == "TRANSFER":
                    raise ValueError(f"Pembayaran transaksi offline {trx_no} ditolak: metode TRANSFER tidak didukung di kasir POS.")
                for money_field in ("amount", "pay_amount"):
                    if money_field in p_dict and p_dict[money_field] < 0:
                        raise ValueError(f"{money_field} pembayaran transaksi {trx_no} tidak boleh negatif.")
                p_dict["transaction_id"] = new_trx.id
                mysql_db.add(TransactionPayment(**p_dict))

            _sync_ar_and_customer_stats(mysql_db, new_trx, raw_payments)

            if trx_no:
                existing_inc_nos.add(trx_no)
                synced_trx_nos.append(trx_no)
            if idem_key:
                existing_inc_idems.add(idem_key)

        _finalize_synced_shifts_and_eod(mysql_db, affected_shifts, affected_days, post_eod_batch)

        # 4. Sync Audit Logs pembatalan item/keranjang POS (idempoten via entity_type + entity_id)
        allowed_cv_actions = {"POS_ITEM_REMOVE", "POS_QTY_REDUCE", "POS_CART_CLEAR", "POS_PENDING_DISCARD"}
        for al in payload.get("audit_logs", []) or []:
            act = str(al.get("action") or "").strip().upper()
            ent_type = str(al.get("entity_type") or "").strip().upper()
            if act not in allowed_cv_actions or ent_type != "POS_CART":
                continue
            eid = str(al.get("entity_id") or "").strip()[:64]
            if not eid:
                eid = f"sync:{al.get('id')}:{al.get('created_at') or ''}"[:64]
            exists_al = (
                mysql_db.query(AuditLog.id)
                .filter(AuditLog.entity_type == "POS_CART", AuditLog.entity_id == eid)
                .first()
            )
            if not exists_al:
                mysql_db.add(AuditLog(
                    user_id=forced_user_id or al.get("user_id"),
                    username=getattr(current_user, "username", None) or al.get("username"),
                    store_id=forced_store_id or al.get("store_id"),
                    action=act,
                    entity_type="POS_CART",
                    entity_id=eid,
                    detail=al.get("detail"),
                    created_at=_parse_sync_dt(al.get("created_at")) or get_now_wib_naive(),
                ))
            if al.get("id") is not None:
                synced_audit_log_ids.append(al.get("id"))

        mysql_db.commit()
        return {
            "success": True,
            "message": f"Berhasil sinkronisasi {len(synced_trx_nos)} transaksi offline.",
            "synced_trx_nos": synced_trx_nos,
            "synced_shift_ids": synced_shift_ids,
            "synced_customer_codes": synced_customer_codes,
            "synced_cash_mov_vouchers": synced_cash_mov_vouchers,
            "synced_audit_log_ids": synced_audit_log_ids,
        }
    except ValueError as ve:
        mysql_db.rollback()
        return {"success": False, "status_code": 400, "message": str(ve)}
    except Exception as e:
        mysql_db.rollback()
        logger.error(f"[SYNC-PAYLOAD-ERROR] Gagal memproses sync: {e}", exc_info=True)
        return {"success": False, "message": "Gagal memproses paket sinkronisasi di server. Periksa log server."}
    finally:
        mysql_db.close()
        _safe_dispose_mysql(mysql_engine)


CATALOG_PAGE_SIZE = 1000


def get_catalog_delta(since_time: str = None, cursor: dict = None, current_user=None) -> dict:
    """
    Mengambil data master & katalog barang terbaru dari MySQL Server untuk memperbarui SQLite lokal client.

    Dipaginasi dengan keyset (id > cursor) agar katalog besar (18 ribu+ produk)
    tidak terpotong pada 5.000 baris pertama. Client mengulang sampai has_more=False.
    """
    mysql_engine = get_mysql_engine()
    if not mysql_engine:
        return {"success": False, "message": "MySQL Server belum dikonfigurasi.", "delta": {}}

    MySQLSession = sessionmaker(bind=mysql_engine)
    mysql_db = MySQLSession()
    try:
        scoped_store_id = None
        can_view_nik = True
        user_can_view_cost = True
        if current_user is not None:
            from app.auth import has_permission, can_view_cost
            is_global_actor = has_permission(current_user, "*") or getattr(current_user, "warehouse_store_id", None) is None
            if not is_global_actor:
                scoped_store_id = int(current_user.warehouse_store_id)
            can_view_nik = has_permission(current_user, "*") or (
                bool(getattr(current_user, "role", None)) and has_permission(current_user, "customer_pricing_manage")
            )
            user_can_view_cost = can_view_cost(current_user)

        since_dt = None
        if since_time:
            try:
                since_dt = datetime.strptime(str(since_time)[:19], "%Y-%m-%d %H:%M:%S") - timedelta(minutes=5)
            except Exception:
                since_dt = None

        master_models = [
            (WarehouseStore, "warehouses_stores"),
            (Category, "categories"),
            (Unit, "units"),
            (RackShelf, "racks_shelves"),
            (Product, "products"),
            (ProductStock, "product_stocks"),
            (Promotion, "promotions"),
            (Customer, "customers"),
        ]

        cursor = cursor or {}
        delta = {}
        next_cursor = {}
        has_more = False
        for model_cls, table_name in master_models:
            q = mysql_db.query(model_cls)
            if scoped_store_id is not None:
                if model_cls is WarehouseStore:
                    q = q.filter(WarehouseStore.id == scoped_store_id)
                elif model_cls in (RackShelf, ProductStock):
                    q = q.filter(model_cls.warehouse_store_id == scoped_store_id)
            if since_dt and hasattr(model_cls, "updated_at"):
                q = q.filter(model_cls.updated_at >= since_dt)

            last_id = int(cursor.get(table_name) or 0)
            if last_id:
                q = q.filter(model_cls.id > last_id)

            rows = q.order_by(model_cls.id.asc()).limit(CATALOG_PAGE_SIZE + 1).all()
            page = rows[:CATALOG_PAGE_SIZE]
            if len(rows) > CATALOG_PAGE_SIZE:
                has_more = True
            next_cursor[table_name] = page[-1].id if page else last_id

            serialized = []
            for r in page:
                row_dict = {}
                for col in model_cls.__table__.columns:
                    val = getattr(r, col.name)
                    if isinstance(val, (datetime, date)):
                        row_dict[col.name] = str(val)
                    elif isinstance(val, Decimal):
                        row_dict[col.name] = float(val)
                    elif isinstance(val, Enum):
                        row_dict[col.name] = val.value
                    else:
                        row_dict[col.name] = val
                if model_cls is Customer and not can_view_nik and row_dict.get("id_card_number"):
                    nik = str(row_dict["id_card_number"])
                    if len(nik) >= 8:
                        row_dict["id_card_number"] = nik[:4] + ("*" * (len(nik) - 8)) + nik[-4:]
                if model_cls is Product and not user_can_view_cost and "buy_price" in row_dict:
                    row_dict["buy_price"] = 0.0
                serialized.append(row_dict)
            delta[table_name] = serialized

        return {
            "success": True,
            "delta": delta,
            "server_time": get_now_wib_naive().strftime("%Y-%m-%d %H:%M:%S"),
            "next_cursor": next_cursor,
            "has_more": has_more
        }
    except Exception as e:
        logger.error(f"[SYNC-PULL-DELTA] Error: {e}", exc_info=True)
        return {"success": False, "message": "Gagal mengambil pembaruan katalog dari server.", "delta": {}}
    finally:
        mysql_db.close()
        _safe_dispose_mysql(mysql_engine)

