import pytest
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

    # Buat tabel _legacy_id_mapping
    cur.execute("""
        CREATE TABLE _legacy_id_mapping (
            entity_type VARCHAR(50) NOT NULL,
            legacy_code VARCHAR(100) NOT NULL,
            target_id INT NOT NULL,
            migrated_at DATETIME NOT NULL,
            PRIMARY KEY (entity_type, legacy_code)
        );
    """)

    # Buat tabel dummy products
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

    # Cek jumlah produk setelah batch 1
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

    # Verifikasi Integritas Data Pasca Crash-Recovery:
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
    Menguji bahwa jika sebuah entitas gagal di tengah langkah multi-step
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

    # Simulasi Fungsi Migrasi 1 Produk Multi-Step
    def migrate_single_product(sku, name, stock_qty, simulate_stock_error=False):
        try:
            # 1. Insert product
            cur.execute("INSERT INTO products (sku, name) VALUES (?, ?);", (sku, name))
            p_id = cur.lastrowid

            # 2. Insert product_stocks (efek samping)
            if simulate_stock_error:
                raise RuntimeError("Simulated Database I/O error during product_stocks insertion!")
            cur.execute("INSERT INTO product_stocks (product_id, stock_qty) VALUES (?, ?);", (p_id, stock_qty))

            # 3. Catat di _legacy_id_mapping HANYA SETELAH seluruh efek samping selesai
            cur.execute("""
                INSERT INTO _legacy_id_mapping (entity_type, legacy_code, target_id, migrated_at)
                VALUES ('products', ?, ?, datetime('now'));
            """, (sku, p_id))

            conn.commit()
            return True
        except Exception:
            conn.rollback()
            return False

    # 1. Migrasi Produk 1 (Normal)
    assert migrate_single_product("BRG001", "Minyak Goreng 2L", 50) is True

    # 2. Migrasi Produk 2 (Simulasi Crash di tengah-tengah saat insert stok)
    assert migrate_single_product("BRG002", "Beras 5kg", 20, simulate_stock_error=True) is False

    # Verifikasi DB State setelah crash:
    # Produk 2 TIDAK boleh ada di tabel products, product_stocks, maupun _legacy_id_mapping
    cur.execute("SELECT COUNT(*) FROM products WHERE sku = 'BRG002';")
    assert cur.fetchone()[0] == 0

    cur.execute("SELECT COUNT(*) FROM _legacy_id_mapping WHERE entity_type = 'products' AND legacy_code = 'BRG002';")
    assert cur.fetchone()[0] == 0

    # 3. RERUN / RESUME: Jalankan kembali Produk 2 setelah sistem pulih (tanpa error)
    assert migrate_single_product("BRG002", "Beras 5kg", 20, simulate_stock_error=False) is True

    # Verifikasi Akhir: Kedua produk ter-migrasi utuh beserta stoknya
    cur.execute("SELECT COUNT(*) FROM products;")
    assert cur.fetchone()[0] == 2

    cur.execute("SELECT COUNT(*) FROM product_stocks;")
    assert cur.fetchone()[0] == 2

    cur.execute("SELECT COUNT(*) FROM _legacy_id_mapping WHERE entity_type = 'products';")
    assert cur.fetchone()[0] == 2

    conn.close()
