import os
import json
import logging
import sqlite3
import threading
from desktop.config import SQLITE_DB_PATH, PROJECT_ROOT
from desktop.api_client import api_client

logger = logging.getLogger("tokoku.desktop.sync_worker")
SYNC_META_PATH = os.path.join(PROJECT_ROOT, "sync_metadata.json")
_SQLITE_SYNC_LOCK = threading.RLock()
_SYNC_CYCLE_LOCK = threading.Lock()
_ALLOWED_CATALOG_TABLES = frozenset({
    "warehouses_stores", "categories", "units", "racks_shelves",
    "products", "product_stocks", "promotions", "customers",
})


def _connect_sqlite() -> sqlite3.Connection:
    return sqlite3.connect(SQLITE_DB_PATH, timeout=15.0)


def get_last_client_sync_time():
    """Membaca timestamp sinkronisasi katalog terakhir dari metadata lokal."""
    with _SQLITE_SYNC_LOCK:
        if os.path.exists(SYNC_META_PATH):
            try:
                with open(SYNC_META_PATH, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    return data.get("last_sync_time")
            except Exception:
                pass
    return None


def get_local_stores_offline() -> list:
    """Membaca daftar toko aktif dari SQLite mirror lokal (terpusat di sync_worker)."""
    if not os.path.exists(SQLITE_DB_PATH):
        logger.warning(f"File database SQLite lokal '{SQLITE_DB_PATH}' tidak ditemukan.")
        return []
    with _SQLITE_SYNC_LOCK:
        conn = None
        try:
            conn = _connect_sqlite()
            conn.row_factory = sqlite3.Row
            cur = conn.cursor()
            try:
                cur.execute(
                    "SELECT id, code, name, address, phone, qris_static_payload "
                    "FROM warehouses_stores WHERE is_active = 1;"
                )
            except sqlite3.OperationalError:
                cur.execute(
                    "SELECT id, code, name, address, phone "
                    "FROM warehouses_stores WHERE is_active = 1;"
                )
            rows = [dict(r) for r in cur.fetchall()]
            if rows:
                logger.info(f"Berhasil memuat {len(rows)} toko dari SQLite lokal mirror ({SQLITE_DB_PATH}).")
            return rows
        except Exception as e:
            logger.warning(f"Gagal memuat profil toko dari SQLite lokal mirror ({SQLITE_DB_PATH}): {e}")
            return []
        finally:
            if conn is not None:
                try:
                    conn.close()
                except Exception:
                    pass


def get_offline_sync_summary() -> dict:
    """Ringkasan antrean offline yang belum tersinkron dan waktu sinkronisasi terakhir."""
    summary = {
        "pending_transactions": 0,
        "pending_shifts": 0,
        "pending_cash_movements": 0,
        "pending_total": 0,
        "last_sync_time": get_last_client_sync_time(),
    }
    if not os.path.exists(SQLITE_DB_PATH):
        return summary
    with _SQLITE_SYNC_LOCK:
        conn = None
        try:
            conn = _connect_sqlite()
            cur = conn.cursor()
            for table, key in (
                ("transactions", "pending_transactions"),
                ("shift_logs", "pending_shifts"),
                ("cash_movements", "pending_cash_movements"),
            ):
                cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name=?;", (table,))
                if cur.fetchone():
                    try:
                        cur.execute(f"SELECT COUNT(*) FROM {table} WHERE is_synced = 0;")
                        summary[key] = int(cur.fetchone()[0] or 0)
                    except sqlite3.OperationalError:
                        pass
            summary["pending_total"] = (
                summary["pending_transactions"]
                + summary["pending_shifts"]
                + summary["pending_cash_movements"]
            )
        except Exception as e:
            logger.debug(f"Gagal membaca ringkasan antrean offline: {e}")
        finally:
            if conn is not None:
                try:
                    conn.close()
                except Exception:
                    pass
    return summary


def save_last_client_sync_time(ts):
    """Menyimpan timestamp sinkronisasi katalog terakhir secara atomik."""
    with _SQLITE_SYNC_LOCK:
        try:
            data = {}
            if os.path.exists(SYNC_META_PATH):
                try:
                    with open(SYNC_META_PATH, "r", encoding="utf-8") as f:
                        data = json.load(f)
                except Exception:
                    pass
            data["last_sync_time"] = ts
            tmp_path = f"{SYNC_META_PATH}.tmp"
            with open(tmp_path, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2)
            os.replace(tmp_path, SYNC_META_PATH)
        except Exception as e:
            logger.warning(f"Gagal menyimpan sync_metadata: {e}")


def collect_unsynced_offline_data():
    """
    Mengekstrak seluruh transaksi, shift, mutasi kas, dan pelanggan offline
    dari SQLite lokal (tokoku.db) yang belum terunggah ke MySQL (is_synced = 0).
    """
    if not os.path.exists(SQLITE_DB_PATH):
        return None

    with _SQLITE_SYNC_LOCK:
        conn = _connect_sqlite()
        try:
            conn.row_factory = sqlite3.Row
            cur = conn.cursor()

            cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='transactions';")
            if not cur.fetchone():
                return None

            # ⚡ Ledger pengakuan sinkronisasi: memastikan transaksi offline lokal yang belum tercatat diakui & disinkronkan
            cur.execute("CREATE TABLE IF NOT EXISTS _synced_ledger (sync_key TEXT PRIMARY KEY, synced_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP);")
            cur.execute("""
                UPDATE transactions SET is_synced = 0 
                WHERE ('trx_' || transaction_no) NOT IN (SELECT sync_key FROM _synced_ledger);
            """)
            cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='shift_logs';")
            if cur.fetchone():
                cur.execute("""
                    UPDATE shift_logs SET is_synced = 0 
                    WHERE ('shift_' || CAST(id AS TEXT)) NOT IN (SELECT sync_key FROM _synced_ledger);
                """)
            cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='cash_movements';")
            if cur.fetchone():
                cur.execute("""
                    UPDATE cash_movements SET is_synced = 0 
                    WHERE ('mov_' || voucher_no) NOT IN (SELECT sync_key FROM _synced_ledger);
                """)
            conn.commit()

            # 1. Transaksi
            cur.execute("SELECT * FROM transactions WHERE is_synced = 0 LIMIT 100;")
            trxs = [dict(r) for r in cur.fetchall()]

            for t in trxs:
                cur.execute("SELECT * FROM transaction_details WHERE transaction_id = ?;", (t["id"],))
                t["details"] = [dict(d) for d in cur.fetchall()]

                cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='transaction_payments';")
                if cur.fetchone():
                    cur.execute("SELECT * FROM transaction_payments WHERE transaction_id = ?;", (t["id"],))
                    t["payments"] = [dict(p) for p in cur.fetchall()]
                else:
                    t["payments"] = []

            # 2. Shifts
            shifts = []
            cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='shift_logs';")
            if cur.fetchone():
                cur.execute("SELECT * FROM shift_logs WHERE is_synced = 0;")
                shifts = [dict(r) for r in cur.fetchall()]

            # 3. Cash movements
            cash_movements = []
            cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='cash_movements';")
            if cur.fetchone():
                cur.execute("SELECT * FROM cash_movements WHERE is_synced = 0;")
                cash_movements = [dict(r) for r in cur.fetchall()]

            # 4. Customers
            customers = []
            cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='customers';")
            if cur.fetchone():
                cur.execute("SELECT * FROM customers WHERE is_synced = 0;")
                customers = [dict(r) for r in cur.fetchall()]

            # 5. Audit Logs pembatalan item/keranjang POS (offline -> MySQL)
            audit_logs = []
            cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='audit_logs';")
            if cur.fetchone():
                cur.execute("""
                    SELECT * FROM audit_logs
                    WHERE entity_type = 'POS_CART'
                      AND ('audit_' || CAST(id AS TEXT)) NOT IN (SELECT sync_key FROM _synced_ledger)
                    LIMIT 200;
                """)
                audit_logs = [dict(r) for r in cur.fetchall()]

            total = len(trxs) + len(shifts) + len(cash_movements) + len(customers) + len(audit_logs)
            if total == 0:
                return None

            return {
                "transactions": trxs,
                "shifts": shifts,
                "cash_movements": cash_movements,
                "customers": customers,
                "audit_logs": audit_logs,
            }
        finally:
            conn.close()


def mark_offline_data_as_synced(sync_result):
    """
    Menandai data di SQLite lokal sudah tersinkronkan (is_synced = 1)
    setelah menerima konfirmasi sukses dari server.
    """
    if not os.path.exists(SQLITE_DB_PATH) or not sync_result:
        return

    trx_nos = sync_result.get("synced_trx_nos", [])
    shift_ids = sync_result.get("synced_shift_ids", [])
    cust_codes = sync_result.get("synced_customer_codes", [])
    mov_vouchers = sync_result.get("synced_cash_mov_vouchers", [])
    audit_ids = sync_result.get("synced_audit_log_ids", [])

    with _SQLITE_SYNC_LOCK:
        conn = _connect_sqlite()
        try:
            cur = conn.cursor()

            cur.execute("CREATE TABLE IF NOT EXISTS _synced_ledger (sync_key TEXT PRIMARY KEY, synced_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP);")

            def _mark_table_chunked(table_name: str, col_name: str, key_prefix: str, values: list):
                for i in range(0, len(values), 500):
                    chunk = values[i:i + 500]
                    q = f"UPDATE {table_name} SET is_synced = 1 WHERE {col_name} IN ({','.join(['?']*len(chunk))});"
                    cur.execute(q, chunk)
                    cur.executemany(
                        "INSERT OR IGNORE INTO _synced_ledger (sync_key) VALUES (?);",
                        [(f"{key_prefix}{x}",) for x in chunk],
                    )

            if trx_nos:
                _mark_table_chunked("transactions", "transaction_no", "trx_", trx_nos)
            if shift_ids:
                _mark_table_chunked("shift_logs", "id", "shift_", shift_ids)
            if cust_codes:
                _mark_table_chunked("customers", "code", "cust_", cust_codes)
            if mov_vouchers:
                _mark_table_chunked("cash_movements", "voucher_no", "mov_", mov_vouchers)
            if audit_ids:
                for i in range(0, len(audit_ids), 500):
                    chunk = audit_ids[i:i + 500]
                    cur.executemany(
                        "INSERT OR IGNORE INTO _synced_ledger (sync_key) VALUES (?);",
                        [(f"audit_{aid}",) for aid in chunk],
                    )

            conn.commit()
        finally:
            conn.close()


def apply_catalog_delta(delta) -> bool:
    """
    Menerapkan pembaruan master data & harga dari server ke SQLite lokal (tokoku.db).
    Mengembalikan True jika seluruh batch berhasil diterapkan, False jika ada baris yang gagal.
    """
    if not os.path.exists(SQLITE_DB_PATH) or not delta:
        return True

    all_ok = True
    with _SQLITE_SYNC_LOCK:
        conn = _connect_sqlite()
        try:
            cur = conn.cursor()

            for table_name, rows in delta.items():
                if table_name not in _ALLOWED_CATALOG_TABLES or not rows:
                    continue
                cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name=?;", (table_name,))
                if not cur.fetchone():
                    continue

                cur.execute(f'PRAGMA table_info("{table_name}");')
                valid_cols = {r[1] for r in cur.fetchall()}
                cols = [c for c in rows[0].keys() if c in valid_cols]
                if not cols:
                    continue
                placeholders = ", ".join(["?"] * len(cols))
                col_str = ", ".join([f'"{c}"' for c in cols])
                update_set = ", ".join([f'"{c}"=excluded."{c}"' for c in cols if c != "id"])
                if "id" in cols and update_set:
                    if table_name == "customers":
                        # Proteksi agar pelanggan lokal offline (is_synced = 0) tidak tertimpa delta server
                        sql = f'INSERT INTO "{table_name}" ({col_str}) VALUES ({placeholders}) ON CONFLICT(id) DO UPDATE SET {update_set} WHERE is_synced = 1;'
                    else:
                        sql = f'INSERT INTO "{table_name}" ({col_str}) VALUES ({placeholders}) ON CONFLICT(id) DO UPDATE SET {update_set};'
                else:
                    sql = f'INSERT OR IGNORE INTO "{table_name}" ({col_str}) VALUES ({placeholders});'

                vals = [[r.get(c) for c in cols] for r in rows]
                try:
                    cur.executemany(sql, vals)
                except Exception as err:
                    logger.warning(f"[SYNC-APPLY-DELTA] Batch {table_name} konflik ({err}), fallback per-baris...")
                    for row_val in vals:
                        try:
                            cur.execute(sql, row_val)
                        except Exception as row_err:
                            all_ok = False
                            logger.warning(f"[SYNC-APPLY-DELTA] Gagal baris di {table_name}: {row_err}")

            conn.commit()
        finally:
            conn.close()
    return all_ok


def pull_catalog_delta(full=False):
    """
    Menarik SELURUH halaman delta katalog dari server sampai has_more=False.
    Tanpa loop ini, hanya 1.000 baris pertama per tabel yang sampai ke SQLite.
    """
    since = None if full else get_last_client_sync_time()
    cursor = {}
    pages = 0
    server_time = None
    all_applied = True

    while True:
        params = {}
        if since:
            params["since_time"] = since
        if cursor:
            params["cursor"] = json.dumps(cursor)

        res = api_client.request("GET", "/api/sync/pull-delta", params=params)
        if not res or not res.get("success"):
            return False, (res or {}).get("message", "Gagal mengunduh master data dari server."), pages

        delta = res.get("delta") or {}
        if delta and not apply_catalog_delta(delta):
            all_applied = False
        pages += 1
        server_time = res.get("server_time") or server_time

        if not res.get("has_more"):
            break
        cursor = res.get("next_cursor") or {}
        if not cursor or pages >= 10000:  # safety: cegah loop tak berujung
            break

    if not all_applied:
        return False, f"Sebagian data katalog gagal diterapkan ke SQLite lokal ({pages} halaman); last_sync_time ditahan.", pages

    if server_time:
        save_last_client_sync_time(server_time)
    return True, f"Master data tersinkron ({pages} halaman).", pages


def run_sync_cycle() -> dict:
    """
    Eksekusi 1 siklus sinkronisasi dua arah otomatis:
    1. PUSH: Kirim seluruh batch transaksi & shift offline dari SQLite lokal ke server MySQL.
    2. PULL: Ambil katalog & harga terbaru dari server MySQL ke SQLite lokal.
    Mengembalikan dict status agar pemanggil UI dapat menampilkan hasil/error aktual.
    """
    result = {
        "ok": True,
        "busy": False,
        "pushed_batches": 0,
        "pushed_trxs": 0,
        "push_error": None,
        "pull_ok": True,
        "pull_message": "",
    }
    if getattr(api_client, "is_offline_mode", False) or not getattr(api_client, "token", None):
        result["ok"] = False
        result["push_error"] = "Client masih dalam mode offline atau belum login."
        return result
    if getattr(api_client, "is_maintenance_busy", False):
        result["ok"] = False
        result["busy"] = True
        result["push_error"] = "Sinkronisasi ditunda sementara selama pemeliharaan database."
        return result
    if not _SYNC_CYCLE_LOCK.acquire(blocking=False):
        result["ok"] = False
        result["busy"] = True
        result["push_error"] = "Siklus sinkronisasi lain sedang berjalan."
        return result

    try:
        # 1. PUSH OFFLINE TRANSACTIONS (loop sampai seluruh antrean habis, maks 50 batch = 5.000 nota)
        try:
            for _ in range(50):
                payload = collect_unsynced_offline_data()
                if not payload:
                    break
                n_trx = len(payload.get("transactions", []))
                n_sh = len(payload.get("shifts", []))
                logger.info(f"[SYNC] Mengirim {n_trx} transaksi & {n_sh} shift offline ke server...")
                res = api_client.request("POST", "/api/sync/push-trxs", data=payload)
                if res and res.get("success"):
                    mark_offline_data_as_synced(res)
                    synced_cnt = len(res.get("synced_trx_nos") or []) + len(res.get("synced_shift_ids") or []) + len(res.get("synced_customer_codes") or []) + len(res.get("synced_cash_mov_vouchers") or [])
                    result["pushed_batches"] += 1
                    result["pushed_trxs"] += len(res.get("synced_trx_nos") or [])
                    logger.info(f"[SYNC] Push transaksi berhasil: {res.get('message')}")
                    if synced_cnt == 0:
                        break
                else:
                    msg = (res or {}).get("message", str(res))
                    result["ok"] = False
                    result["push_error"] = msg
                    logger.warning(f"[SYNC] Push transaksi offline ditolak server: {res}")
                    break
        except Exception as e:
            result["ok"] = False
            result["push_error"] = str(e)
            logger.warning(f"[SYNC] Push transaksi gagal (server/koneksi): {e}")

        # 2. PULL DELTA MASTER (semua halaman)
        try:
            ok, message, pages = pull_catalog_delta()
            result["pull_ok"] = ok
            result["pull_message"] = message
            if ok:
                logger.info(f"[SYNC] Pull delta katalog barang berhasil: {message}")
            else:
                result["ok"] = False
                logger.warning(f"[SYNC] Pull delta ditolak/parsial: {message}")
        except Exception as e:
            result["pull_ok"] = False
            result["pull_message"] = str(e)
            result["ok"] = False
            logger.debug(f"[SYNC] Pull delta dilewati (server/koneksi): {e}")
    finally:
        _SYNC_CYCLE_LOCK.release()
    return result

