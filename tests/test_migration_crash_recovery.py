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
    # Saat RERUN: Muat cache dari _legacy_id_mapping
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
            # Skip karena sudah ada di _legacy_id_mapping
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
    # 1. Total produk harus tepat 5 (tidak ada duplikasi dari BRG001-BRG003)
    cur.execute("SELECT COUNT(*) FROM products;")
    assert cur.fetchone()[0] == 5
    assert inserted_new == 2

    # 2. Total baris pemetaan di _legacy_id_mapping harus tepat 5
    cur.execute("SELECT COUNT(*) FROM _legacy_id_mapping WHERE entity_type = 'products';")
    assert cur.fetchone()[0] == 5

    # 3. ID mapping konsisten 100%
    assert loaded_id_map["BRG004"] == 4
    assert loaded_id_map["BRG005"] == 5

    conn.close()
