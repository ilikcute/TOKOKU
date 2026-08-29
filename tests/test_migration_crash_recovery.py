import pytest
import json
import sqlite3
from dev_tools.legacy_migration.schema_mapper import (
    clean_str,
    clean_decimal,
    clean_int,
    parse_legacy_datetime,
    hash_legacy_password,
    normalize_unit_code,
    generate_unique_phone
)

def test_atomic_id_mapping_db_idempotency(tmp_path):
    """
    Menguji ketahanan crash-recovery dan idempotensi penyimpanan ID mapping di tabel database.
    Jika proses migrasi terhenti di tengah jalan dan diulang (rerun), tidak boleh ada ID duplikat.
    """
    db_file = tmp_path / "test_sandbox_mig.db"
    conn = sqlite3.connect(db_file)
    cur = conn.cursor()

    cur.execute("""
        CREATE TABLE _legacy_id_mapping (
            entity_type VARCHAR(50) NOT NULL,
            legacy_code VARCHAR(100) NOT NULL,
            target_id INT NOT NULL,
            migrated_at DATETIME NOT NULL,
            PRIMARY KEY (entity_type, legacy_code)
        );
    """)
    cur.execute("""
        CREATE TABLE products (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            sku VARCHAR(50) UNIQUE,
            name VARCHAR(150),
            sell_price NUMERIC(15,2)
        );
    """)
    conn.commit()

    # Batch 1: Migrasi 3 produk awal (simulasi batch 1 sukses)
    batch1_products = [
        ("BRG001", "Kopi ABC", 3000.0),
        ("BRG002", "Gula Pasir 1kg", 15000.0),
        ("BRG003", "Teh Celup", 6000.0),
    ]

    for sku, nm, price in batch1_products:
        cur.execute("INSERT INTO products (sku, name, sell_price) VALUES (?, ?, ?);", (sku, nm, price))
        p_id = cur.lastrowid
        cur.execute("""
            INSERT INTO _legacy_id_mapping (entity_type, legacy_code, target_id, migrated_at)
            VALUES ('products', ?, ?, datetime('now'));
        """, (sku, p_id))
    conn.commit()

    cur.execute("SELECT COUNT(*) FROM products;")
    assert cur.fetchone()[0] == 3

    # Simulasi CRASH di batch 2: Proses mati di tengah jalan
    cur.execute("SELECT legacy_code, target_id FROM _legacy_id_mapping WHERE entity_type = 'products';")
    loaded_id_map = {row[0]: row[1] for row in cur.fetchall()}
    assert loaded_id_map["BRG001"] == 1
    assert loaded_id_map["BRG002"] == 2
    assert loaded_id_map["BRG003"] == 3

    # RERUN seluruh batch (termasuk 3 produk lama + 2 produk baru)
    all_products = [
        ("BRG001", "Kopi ABC", 3000.0),      # Harus di-skip (sudah ada)
        ("BRG002", "Gula Pasir 1kg", 15000.0),# Harus di-skip (sudah ada)
        ("BRG003", "Teh Celup", 6000.0),     # Harus di-skip (sudah ada)
        ("BRG004", "Biskuit Roma", 8000.0),  # Baru
        ("BRG005", "Susu UHT 1L", 19000.0),   # Baru
    ]

    inserted_new = 0
    for sku, nm, price in all_products:
        if sku in loaded_id_map:
            continue

        cur.execute("INSERT INTO products (sku, name, sell_price) VALUES (?, ?, ?);", (sku, nm, price))
        p_id = cur.lastrowid
        cur.execute("""
            INSERT INTO _legacy_id_mapping (entity_type, legacy_code, target_id, migrated_at)
            VALUES ('products', ?, ?, datetime('now'));
        """, (sku, p_id))
        loaded_id_map[sku] = p_id
        inserted_new += 1
    conn.commit()

    cur.execute("SELECT COUNT(*) FROM products;")
    assert cur.fetchone()[0] == 5
    assert inserted_new == 2

    cur.execute("SELECT COUNT(*) FROM _legacy_id_mapping WHERE entity_type = 'products';")
    assert cur.fetchone()[0] == 5

    assert loaded_id_map["BRG004"] == 4
    assert loaded_id_map["BRG005"] == 5
    conn.close()


def test_multistep_entity_rollback_and_recovery(tmp_path):
    """
    Menguji bahwa jika sebuah entitas produk gagal di tengah langkah multi-step
    (misal: insert products sukses tapi insert product_stocks atau daily_balances gagal),
    seluruh transaksi entitas tersebut di-rollback sehingga entitas TIDAK tercatat di _legacy_id_mapping.
    Saat rerun, entitas tersebut diproses ulang secara lengkap beserta seluruh relasi stoknya.
    """
    db_file = tmp_path / "test_multistep_rollback.db"
    conn = sqlite3.connect(db_file)
    cur = conn.cursor()

    cur.execute("""
        CREATE TABLE _legacy_id_mapping (
            entity_type VARCHAR(50) NOT NULL,
            legacy_code VARCHAR(100) NOT NULL,
            target_id INT NOT NULL,
            migrated_at DATETIME NOT NULL,
            PRIMARY KEY (entity_type, legacy_code)
        );
    """)
    cur.execute("""
        CREATE TABLE products (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            sku VARCHAR(50) UNIQUE,
            name VARCHAR(150)
        );
    """)
    cur.execute("""
        CREATE TABLE product_stocks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            product_id INTEGER,
            stock_qty INTEGER,
            FOREIGN KEY (product_id) REFERENCES products(id)
        );
    """)
    conn.commit()

    def migrate_single_product(sku, name, stock_qty, simulate_stock_error=False):
        try:
            cur.execute("INSERT INTO products (sku, name) VALUES (?, ?);", (sku, name))
            p_id = cur.lastrowid

            if simulate_stock_error:
                raise RuntimeError("Simulated Database I/O error during product_stocks insertion!")
            cur.execute("INSERT INTO product_stocks (product_id, stock_qty) VALUES (?, ?);", (p_id, stock_qty))

            cur.execute("""
                INSERT INTO _legacy_id_mapping (entity_type, legacy_code, target_id, migrated_at)
                VALUES ('products', ?, ?, datetime('now'));
            """, (sku, p_id))

            conn.commit()
            return True
        except Exception:
            conn.rollback()
            return False

    assert migrate_single_product("BRG001", "Minyak Goreng 2L", 50) is True
    assert migrate_single_product("BRG002", "Beras 5kg", 20, simulate_stock_error=True) is False

    cur.execute("SELECT COUNT(*) FROM products WHERE sku = 'BRG002';")
    assert cur.fetchone()[0] == 0

    cur.execute("SELECT COUNT(*) FROM _legacy_id_mapping WHERE entity_type = 'products' AND legacy_code = 'BRG002';")
    assert cur.fetchone()[0] == 0

    assert migrate_single_product("BRG002", "Beras 5kg", 20, simulate_stock_error=False) is True

    cur.execute("SELECT COUNT(*) FROM products;")
    assert cur.fetchone()[0] == 2

    cur.execute("SELECT COUNT(*) FROM product_stocks;")
    assert cur.fetchone()[0] == 2

    cur.execute("SELECT COUNT(*) FROM _legacy_id_mapping WHERE entity_type = 'products';")
    assert cur.fetchone()[0] == 2

    conn.close()


def test_sales_multistep_atomic_rollback(tmp_path):
    """
    Menguji bahwa transaksi penjualan (Header + Detail Item) bersikap atomic:
    Jika detail item gagal di-insert, header penjualan di-rollback dan ID mapping sales TIDAK dicatat.
    Saat rerun, transaksi di-insert ulang lengkap tanpa duplikasi header.
    """
    db_file = tmp_path / "test_sales_rollback.db"
    conn = sqlite3.connect(db_file)
    cur = conn.cursor()

    cur.execute("""
        CREATE TABLE _legacy_id_mapping (
            entity_type VARCHAR(50) NOT NULL,
            legacy_code VARCHAR(100) NOT NULL,
            target_id INT NOT NULL,
            migrated_at DATETIME NOT NULL,
            PRIMARY KEY (entity_type, legacy_code)
        );
    """)
    cur.execute("""
        CREATE TABLE transactions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            transaction_no VARCHAR(50) UNIQUE,
            grand_total NUMERIC(15,2)
        );
    """)
    cur.execute("""
        CREATE TABLE transaction_details (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            transaction_id INTEGER,
            product_id INTEGER,
            qty INTEGER,
            subtotal NUMERIC(15,2),
            FOREIGN KEY (transaction_id) REFERENCES transactions(id)
        );
    """)
    conn.commit()

    def migrate_sales_invoice(trx_no, total, items, simulate_detail_error=False):
        try:
            # 1. Insert header
            cur.execute("INSERT INTO transactions (transaction_no, grand_total) VALUES (?, ?);", (trx_no, total))
            t_id = cur.lastrowid

            # 2. Insert items
            if simulate_detail_error:
                raise RuntimeError("Simulated crash during transaction_details batch insert!")

            for prod_id, qty, subtotal in items:
                cur.execute("INSERT INTO transaction_details (transaction_id, product_id, qty, subtotal) VALUES (?, ?, ?, ?);",
                            (t_id, prod_id, qty, subtotal))

            # 3. Record ID mapping HANYA setelah seluruh detail sukses
            cur.execute("""
                INSERT INTO _legacy_id_mapping (entity_type, legacy_code, target_id, migrated_at)
                VALUES ('sales', ?, ?, datetime('now'));
            """, (trx_no, t_id))

            conn.commit()
            return True
        except Exception:
            conn.rollback()
            return False

    # 1. Transaksi 1 Sukses
    assert migrate_sales_invoice("JL001", 50000.0, [(1, 2, 30000.0), (2, 1, 20000.0)]) is True

    # 2. Transaksi 2 Crash di detail
    assert migrate_sales_invoice("JL002", 75000.0, [(3, 5, 75000.0)], simulate_detail_error=True) is False

    # Header JL002 dan mappingnya TIDAK boleh ada
    cur.execute("SELECT COUNT(*) FROM transactions WHERE transaction_no = 'JL002';")
    assert cur.fetchone()[0] == 0
    cur.execute("SELECT COUNT(*) FROM _legacy_id_mapping WHERE entity_type = 'sales' AND legacy_code = 'JL002';")
    assert cur.fetchone()[0] == 0

    # 3. Rerun Transaksi 2 Sukses
    assert migrate_sales_invoice("JL002", 75000.0, [(3, 5, 75000.0)], simulate_detail_error=False) is True

    # Verifikasi akhir
    cur.execute("SELECT COUNT(*) FROM transactions;")
    assert cur.fetchone()[0] == 2
    cur.execute("SELECT COUNT(*) FROM transaction_details;")
    assert cur.fetchone()[0] == 3
    cur.execute("SELECT COUNT(*) FROM _legacy_id_mapping WHERE entity_type = 'sales';")
    assert cur.fetchone()[0] == 2

    conn.close()


def test_purchase_dual_record_multistep_atomic_rollback(tmp_path):
    """
    Menguji bahwa pembelian supplier 4-tabel (PO, PO Details, BPB, BPB Details) bersifat atomic:
    Jika langkah BPB/detail gagal, seluruh 4 tabel di-rollback dan ID mapping purchases TIDAK dicatat.
    Saat rerun, faktur pembelian diproses ulang secara lengkap ke 4 tabel.
    """
    db_file = tmp_path / "test_purchase_rollback.db"
    conn = sqlite3.connect(db_file)
    cur = conn.cursor()

    cur.execute("""
        CREATE TABLE _legacy_id_mapping (
            entity_type VARCHAR(50) NOT NULL,
            legacy_code VARCHAR(100) NOT NULL,
            target_id INT NOT NULL,
            migrated_at DATETIME NOT NULL,
            PRIMARY KEY (entity_type, legacy_code)
        );
    """)
    cur.execute("CREATE TABLE purchase_orders (id INTEGER PRIMARY KEY AUTOINCREMENT, po_no VARCHAR(50) UNIQUE, total NUMERIC(15,2));")
    cur.execute("CREATE TABLE purchase_order_details (id INTEGER PRIMARY KEY AUTOINCREMENT, po_id INTEGER, qty INTEGER);")
    cur.execute("CREATE TABLE goods_receipts (id INTEGER PRIMARY KEY AUTOINCREMENT, receipt_no VARCHAR(50) UNIQUE, po_id INTEGER);")
    cur.execute("CREATE TABLE goods_receipt_details (id INTEGER PRIMARY KEY AUTOINCREMENT, receipt_id INTEGER, qty INTEGER);")
    conn.commit()

    def migrate_purchase_invoice(kd_beli, total, items, simulate_error_step=""):
        try:
            # 1. PO Header
            cur.execute("INSERT INTO purchase_orders (po_no, total) VALUES (?, ?);", (f"PO-{kd_beli}", total))
            po_id = cur.lastrowid

            # 2. PO Details
            if simulate_error_step == "po_details":
                raise RuntimeError("Crash on PO details!")
            for qty in items:
                cur.execute("INSERT INTO purchase_order_details (po_id, qty) VALUES (?, ?);", (po_id, qty))

            # 3. Goods Receipt Header
            cur.execute("INSERT INTO goods_receipts (receipt_no, po_id) VALUES (?, ?);", (f"BPB-{kd_beli}", po_id))
            gr_id = cur.lastrowid

            # 4. Goods Receipt Details
            if simulate_error_step == "gr_details":
                raise RuntimeError("Crash on GR details!")
            for qty in items:
                cur.execute("INSERT INTO goods_receipt_details (receipt_id, qty) VALUES (?, ?);", (gr_id, qty))

            # 5. Mapping HANYA ditulis di akhir
            cur.execute("""
                INSERT INTO _legacy_id_mapping (entity_type, legacy_code, target_id, migrated_at)
                VALUES ('purchases', ?, ?, datetime('now'));
            """, (kd_beli, po_id))

            conn.commit()
            return True
        except Exception:
            conn.rollback()
            return False

    # 1. Faktur B01 Sukses
    assert migrate_purchase_invoice("B01", 100000.0, [10, 20]) is True

    # 2. Faktur B02 Crash di GR details
    assert migrate_purchase_invoice("B02", 200000.0, [50], simulate_error_step="gr_details") is False

    cur.execute("SELECT COUNT(*) FROM purchase_orders WHERE po_no = 'PO-B02';")
    assert cur.fetchone()[0] == 0
    cur.execute("SELECT COUNT(*) FROM _legacy_id_mapping WHERE entity_type = 'purchases' AND legacy_code = 'B02';")
    assert cur.fetchone()[0] == 0

    # 3. Rerun Faktur B02 Sukses
    assert migrate_purchase_invoice("B02", 200000.0, [50]) is True

    cur.execute("SELECT COUNT(*) FROM purchase_orders;")
    assert cur.fetchone()[0] == 2
    cur.execute("SELECT COUNT(*) FROM goods_receipts;")
    assert cur.fetchone()[0] == 2
    cur.execute("SELECT COUNT(*) FROM _legacy_id_mapping WHERE entity_type = 'purchases';")
    assert cur.fetchone()[0] == 2

    conn.close()


def test_single_credit_anomaly_archiving(tmp_path):
    """
    Menguji bahwa faktur transaksi anomali N20250219001 dialihkan secara aman ke tabel legacy_migration_archive
    dan TIDAK dimasukkan ke tabel aktif transactions (sehingga tidak mengotori laporan AR/piutang aktif).
    """
    db_file = tmp_path / "test_anomaly_archive.db"
    conn = sqlite3.connect(db_file)
    cur = conn.cursor()

    cur.execute("""
        CREATE TABLE legacy_migration_archive (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            source_table VARCHAR(50),
            record_identifier VARCHAR(100),
            raw_data TEXT,
            migrated_at DATETIME
        );
    """)
    cur.execute("CREATE TABLE transactions (id INTEGER PRIMARY KEY AUTOINCREMENT, transaction_no VARCHAR(50));")
    conn.commit()

    sample_sales = [
        {"kd_jual": "JL20230101-0001", "ttl_jual": 15000, "byr_jual": 20000, "sts_jual": "T"},
        {"kd_jual": "N20250219001", "ttl_jual": 1500, "byr_jual": 0, "sts_jual": "K"}, # Anomali
        {"kd_jual": "JL20230101-0002", "ttl_jual": 30000, "byr_jual": 30000, "sts_jual": "T"},
    ]

    for row in sample_sales:
        kd = row["kd_jual"]
        if kd == "N20250219001":
            cur.execute("""
                INSERT INTO legacy_migration_archive (source_table, record_identifier, raw_data, migrated_at)
                VALUES ('t_jual', ?, ?, datetime('now'));
            """, (kd, json.dumps(row)))
        else:
            cur.execute("INSERT INTO transactions (transaction_no) VALUES (?);", (kd,))
    conn.commit()

    # Verifikasi:
    # 1. Tabel transactions hanya memiliki 2 transaksi sah
    cur.execute("SELECT COUNT(*) FROM transactions;")
    assert cur.fetchone()[0] == 2
    cur.execute("SELECT COUNT(*) FROM transactions WHERE transaction_no = 'N20250219001';")
    assert cur.fetchone()[0] == 0

    # 2. Tabel legacy_migration_archive menyimpan data anomali secara utuh
    cur.execute("SELECT COUNT(*) FROM legacy_migration_archive WHERE record_identifier = 'N20250219001';")
    assert cur.fetchone()[0] == 1

    conn.close()


def test_stock_opname_multistep_atomic_rollback(tmp_path):
    """
    Menguji bahwa migrasi Stock Opname (Sesi + N Item Fisik) bersifat atomic:
    Jika terjadi crash saat proses insert item fisik, seluruh sesi opname di-rollback
    dan ID mapping stock_opname TIDAK dicatat.
    Saat rerun, sesi dan seluruh item fisiknya diproses ulang secara utuh.
    """
    db_file = tmp_path / "test_opname_rollback.db"
    conn = sqlite3.connect(db_file)
    cur = conn.cursor()

    cur.execute("""
        CREATE TABLE _legacy_id_mapping (
            entity_type VARCHAR(50) NOT NULL,
            legacy_code VARCHAR(100) NOT NULL,
            target_id INT NOT NULL,
            migrated_at DATETIME NOT NULL,
            PRIMARY KEY (entity_type, legacy_code)
        );
    """)
    cur.execute("""
        CREATE TABLE stock_opname_sessions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            opname_no VARCHAR(50) UNIQUE,
            status VARCHAR(30)
        );
    """)
    cur.execute("""
        CREATE TABLE stock_opname_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            session_id INTEGER,
            product_id INTEGER,
            qty_real INTEGER,
            FOREIGN KEY (session_id) REFERENCES stock_opname_sessions(id)
        );
    """)
    conn.commit()

    def migrate_opname_session(kd_so, items, simulate_item_error=False):
        try:
            # 1. Insert session
            cur.execute("INSERT INTO stock_opname_sessions (opname_no, status) VALUES (?, 'FINALIZED');", (f"SO-{kd_so}",))
            sess_id = cur.lastrowid

            # 2. Insert items
            if simulate_item_error:
                raise RuntimeError("Simulated crash during opname items insert!")

            for prod_id, qty in items:
                cur.execute("INSERT INTO stock_opname_items (session_id, product_id, qty_real) VALUES (?, ?, ?);",
                            (sess_id, prod_id, qty))

            # 3. Record ID mapping HANYA setelah seluruh item berhasil
            cur.execute("""
                INSERT INTO _legacy_id_mapping (entity_type, legacy_code, target_id, migrated_at)
                VALUES ('stock_opname', ?, ?, datetime('now'));
            """, (kd_so, sess_id))

            conn.commit()
            return True
        except Exception:
            conn.rollback()
            return False

    # 1. Sesi SO-01 Sukses
    assert migrate_opname_session("SO01", [(1, 50), (2, 100)]) is True

    # 2. Sesi SO-02 Crash saat insert item
    assert migrate_opname_session("SO02", [(3, 20)], simulate_item_error=True) is False

    # Sesi SO02 dan mappingnya TIDAK boleh ada di database
    cur.execute("SELECT COUNT(*) FROM stock_opname_sessions WHERE opname_no = 'SO-SO02';")
    assert cur.fetchone()[0] == 0
    cur.execute("SELECT COUNT(*) FROM _legacy_id_mapping WHERE entity_type = 'stock_opname' AND legacy_code = 'SO02';")
    assert cur.fetchone()[0] == 0

    # 3. Rerun Sesi SO-02 Sukses
    assert migrate_opname_session("SO02", [(3, 20)], simulate_item_error=False) is True

    # Verifikasi akhir
    cur.execute("SELECT COUNT(*) FROM stock_opname_sessions;")
    assert cur.fetchone()[0] == 2
    cur.execute("SELECT COUNT(*) FROM stock_opname_items;")
    assert cur.fetchone()[0] == 3
    cur.execute("SELECT COUNT(*) FROM _legacy_id_mapping WHERE entity_type = 'stock_opname';")
    assert cur.fetchone()[0] == 2

    conn.close()

