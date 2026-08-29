import os
import sys
import json
import pymysql
from sqlalchemy import create_engine
from datetime import datetime

# Add project root to sys.path
PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from app.database import Base
import app.models  # Load all models for metadata
from dev_tools.legacy_migration.migrate_runner import LegacyMigrationRunner

def setup_staging_database():
    print("="*70)
    print("🛠️ STEP 1: SETUP DATABASE STAGING `pos_inventory_staging_test`")
    print("="*70)
    
    # 1. Connect to MySQL server and recreate pos_inventory_staging_test
    root_conn = pymysql.connect(host="localhost", user="root", password="", port=3306)
    with root_conn.cursor() as cur:
        cur.execute("DROP DATABASE IF EXISTS pos_inventory_staging_test;")
        cur.execute("CREATE DATABASE pos_inventory_staging_test CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;")
        print("  ✅ Database `pos_inventory_staging_test` berhasil dibuat ulang (bersih/fresh).")
    root_conn.close()

    # 2. Build tables via SQLAlchemy Base.metadata
    staging_engine = create_engine("mysql+pymysql://root:@localhost:3306/pos_inventory_staging_test?charset=utf8mb4")
    Base.metadata.create_all(staging_engine)
    print("  ✅ Seluruh skema tabel SQLAlchemy terkini berhasil dibentuk di database staging.")

    # 3. Seed Reference Data (Roles)
    staging_conn = pymysql.connect(host="localhost", user="root", password="", port=3306, db="pos_inventory_staging_test")
    with staging_conn.cursor() as cur:
        roles_data = [
            ("Admin", "Full System Administrator", '["*"]'),
            ("Supervisor", "Store Supervisor", '["pos:access", "inventory:access", "reports:access"]'),
            ("Cashier", "Front POS Cashier", '["pos:access"]'),
            ("Warehouse", "Warehouse & Stock Keeper", '["inventory:access"]')
        ]
        for r_name, r_desc, r_perms in roles_data:
            cur.execute("""
                INSERT INTO roles (name, description, permissions)
                VALUES (%s, %s, %s)
                ON DUPLICATE KEY UPDATE name=name;
            """, (r_name, r_desc, r_perms))
        staging_conn.commit()
        print("  ✅ Data referensi master roles (Admin/Supervisor/Cashier/Warehouse) berhasil di-seed.")
    staging_conn.close()

def run_staging_migration():
    print("\n" + "="*70)
    print("🚀 STEP 2: MENJALANKAN LIVE MIGRATION KE DATABASE STAGING")
    print("="*70)

    source_cfg = {
        "host": "localhost",
        "port": 3306,
        "user": "root",
        "password": "",
        "database": "db_mytoko"
    }

    target_cfg = {
        "host": "localhost",
        "port": 3306,
        "user": "root",
        "password": "",
        "database": "pos_inventory_staging_test"
    }

    runner = LegacyMigrationRunner(source_cfg, target_cfg, is_dry_run=False, batch_size=1000)
    success, stats, issues = runner.execute()
    assert success is True, f"Migrasi staging gagal: {issues}"
    print("  ✅ Live Migration ke `pos_inventory_staging_test` selesai tanpa error!")
    return stats

def perform_financial_and_data_reconciliation():
    print("\n" + "="*70)
    print("📊 STEP 3: AUDIT REKONSILIASI FINANSIAL & KUANTITAS PASCA-MIGRASI")
    print("="*70)

    src_conn = pymysql.connect(host="localhost", user="root", password="", port=3306, db="db_mytoko", cursorclass=pymysql.cursors.DictCursor)
    tgt_conn = pymysql.connect(host="localhost", user="root", password="", port=3306, db="pos_inventory_staging_test", cursorclass=pymysql.cursors.DictCursor)
    
    with src_conn.cursor() as s_cur, tgt_conn.cursor() as t_cur:
        s_cur.execute("SET SESSION sql_mode = '';")
        t_cur.execute("SET SESSION sql_mode = '';")

        # ---------------------------------------------------------------------
        # 1. REKONSILIASI OMZET PENJUALAN (SALES RECONCILIATION)
        # ---------------------------------------------------------------------
        # Total omzet di db_mytoko dikurangi faktur anomali #N20250219001 (Rp 1.500)
        s_cur.execute("SELECT COUNT(*) AS cnt, SUM(ttl_jual) AS sum_sales, SUM(byr_jual) AS sum_pay FROM t_jual WHERE kd_jual != 'N20250219001';")
        src_sales = s_cur.fetchone()

        t_cur.execute("SELECT COUNT(*) AS cnt, SUM(grand_total) AS sum_sales, SUM(pay_amount) AS sum_pay FROM transactions;")
        tgt_sales = t_cur.fetchone()

        diff_sales_count = int(tgt_sales["cnt"]) - int(src_sales["cnt"])
        diff_sales_amt = float(tgt_sales["sum_sales"] or 0) - float(src_sales["sum_sales"] or 0)
        diff_pay_amt = float(tgt_sales["sum_pay"] or 0) - float(src_sales["sum_pay"] or 0)

        print("\n[REKONSILIASI 1] TRANSAKSI PENJUALAN:")
        print(f"  • Jumlah Transaksi Legacy  : {src_sales['cnt']:,} faktur")
        print(f"  • Jumlah Transaksi Staging : {tgt_sales['cnt']:,} faktur (Selisih: {diff_sales_count})")
        print(f"  • Total Omzet Legacy (Rp)  : Rp {float(src_sales['sum_sales']):,.2f}")
        print(f"  • Total Omzet Staging (Rp) : Rp {float(tgt_sales['sum_sales']):,.2f} (Selisih: Rp {diff_sales_amt:,.2f})")
        print(f"  • Total Uang Bayar Staging : Rp {float(tgt_sales['sum_pay']):,.2f} (Selisih: Rp {diff_pay_amt:,.2f})")
        assert diff_sales_count == 0, "Mismatch row count penjualan!"
        assert abs(diff_sales_amt) < 0.01, f"Mismatch omzet penjualan! Selisih: {diff_sales_amt}"

        # Cek detail item penjualan
        s_cur.execute("SELECT COUNT(*) AS cnt, SUM(total_detail) AS sum_item_total FROM t_jual_detail WHERE kd_jual != 'N20250219001';")
        src_jd = s_cur.fetchone()
        t_cur.execute("SELECT COUNT(*) AS cnt, SUM(subtotal) AS sum_item_total FROM transaction_details;")
        tgt_jd = t_cur.fetchone()
        print(f"  • Baris Detail Item Legacy : {src_jd['cnt']:,} baris | Rp {float(src_jd['sum_item_total']):,.2f}")
        print(f"  • Baris Detail Item Staging: {tgt_jd['cnt']:,} baris | Rp {float(tgt_jd['sum_item_total']):,.2f}")
        assert tgt_jd["cnt"] == src_jd["cnt"], "Mismatch row count detail penjualan!"

        # ---------------------------------------------------------------------
        # 2. REKONSILIASI MASTER PRODUK & KUANTITAS STOK (INVENTORY RECONCILIATION)
        # ---------------------------------------------------------------------
        s_cur.execute("SELECT COUNT(*) AS cnt, SUM(stok_brg) AS sum_stock FROM t_brg;")
        src_prod = s_cur.fetchone()

        t_cur.execute("SELECT COUNT(*) AS cnt FROM products WHERE sku NOT LIKE 'LEGACY-DEL-%';")
        tgt_prod = t_cur.fetchone()

        t_cur.execute("SELECT SUM(stock_qty) AS sum_stock FROM product_stocks;")
        tgt_stock = t_cur.fetchone()

        diff_prod_cnt = int(tgt_prod["cnt"]) - int(src_prod["cnt"])
        diff_stock_qty = int(tgt_stock["sum_stock"] or 0) - int(src_prod["sum_stock"] or 0)

        print("\n[REKONSILIASI 2] MASTER PRODUK & KUANTITAS STOK:")
        print(f"  • Jumlah Produk Asli Legacy : {src_prod['cnt']:,} produk")
        print(f"  • Jumlah Produk Asli Staging: {tgt_prod['cnt']:,} produk (Selisih: {diff_prod_cnt})")
        print(f"  • Total Fisik Stok Legacy   : {int(src_prod['sum_stock']):,} unit")
        print(f"  • Total Fisik Stok Staging  : {int(tgt_stock['sum_stock']):,} unit (Selisih: {diff_stock_qty} unit)")
        assert diff_prod_cnt == 0, "Mismatch master product count!"
        assert diff_stock_qty == 0, "Mismatch total physical stock quantity!"

        # ---------------------------------------------------------------------
        # 3. REKONSILIASI PEMBELIAN SUPPLIER (PURCHASING RECONCILIATION)
        # ---------------------------------------------------------------------
        s_cur.execute("SELECT COUNT(*) AS cnt, SUM(ttl_beli) AS sum_buy FROM t_beli;")
        src_buy = s_cur.fetchone()

        t_cur.execute("SELECT COUNT(*) AS cnt, SUM(grand_total) AS sum_po FROM purchase_orders;")
        tgt_po = t_cur.fetchone()

        t_cur.execute("SELECT COUNT(*) AS cnt, SUM(total_amount) AS sum_gr FROM goods_receipts;")
        tgt_gr = t_cur.fetchone()

        diff_po_amt = float(tgt_po["sum_po"] or 0) - float(src_buy["sum_buy"] or 0)
        diff_gr_amt = float(tgt_gr["sum_gr"] or 0) - float(src_buy["sum_buy"] or 0)

        print("\n[REKONSILIASI 3] PEMBELIAN SUPPLIER (2-STAGE PO + BPB):")
        print(f"  • Faktur Pembelian Legacy  : {src_buy['cnt']:,} faktur | Rp {float(src_buy['sum_buy']):,.2f}")
        print(f"  • Purchase Orders Staging  : {tgt_po['cnt']:,} PO     | Rp {float(tgt_po['sum_po']):,.2f} (Selisih: Rp {diff_po_amt:,.2f})")
        print(f"  • Goods Receipts Staging   : {tgt_gr['cnt']:,} BPB    | Rp {float(tgt_gr['sum_gr']):,.2f} (Selisih: Rp {diff_gr_amt:,.2f})")
        assert int(tgt_po["cnt"]) == int(src_buy["cnt"]), "Mismatch PO count!"
        assert int(tgt_gr["cnt"]) == int(src_buy["cnt"]), "Mismatch BPB count!"
        assert abs(diff_po_amt) < 0.01, f"Mismatch nilai PO! Selisih: {diff_po_amt}"
        assert abs(diff_gr_amt) < 0.01, f"Mismatch nilai BPB! Selisih: {diff_gr_amt}"

        # ---------------------------------------------------------------------
        # 4. REKONSILIASI STOCK OPNAME & TABEL ARSIP
        # ---------------------------------------------------------------------
        s_cur.execute("SELECT COUNT(*) AS cnt FROM t_so;")
        src_so = s_cur.fetchone()

        t_cur.execute("SELECT COUNT(*) AS cnt FROM stock_opname_items;")
        tgt_so = t_cur.fetchone()

        t_cur.execute("SELECT COUNT(*) AS cnt FROM legacy_migration_archive WHERE record_identifier = 'N20250219001';")
        tgt_arch_anom = t_cur.fetchone()

        print("\n[REKONSILIASI 4] STOCK OPNAME & ARSIP ANOMALI:")
        print(f"  • Catatan Fisik SO Legacy   : {src_so['cnt']:,} baris")
        print(f"  • Item Fisik SO Staging     : {tgt_so['cnt']:,} baris (Selisih: {int(tgt_so['cnt']) - int(src_so['cnt'])})")
        print(f"  • Anomali #N20250219001      : {tgt_arch_anom['cnt']} record tersimpan aman di `legacy_migration_archive`")
        assert int(tgt_so["cnt"]) == int(src_so["cnt"]), "Mismatch stock opname item count!"
        assert int(tgt_arch_anom["cnt"]) >= 1, "Anomaly invoice not archived!"

        # ---------------------------------------------------------------------
        # 5. ATOMIC ID MAPPING TABLE INTEGRITY
        # ---------------------------------------------------------------------
        t_cur.execute("SELECT entity_type, COUNT(*) AS cnt FROM _legacy_id_mapping GROUP BY entity_type;")
        mapping_rows = t_cur.fetchall()
        print("\n[REKONSILIASI 5] ATOMIC DATABASE ID MAPPING (_legacy_id_mapping):")
        for m in mapping_rows:
            print(f"  • Entitas {m['entity_type']:<15}: {m['cnt']:>10,} mapping IDs tersimpan permanen di database")

        print("\n" + "="*70)
        print("🎉 SELURUH AUDIT REKONSILIASI FINANSIAL & DATA PASCA-MIGRASI 100% COCOK (PASSED)!")
        print("="*70)

    src_conn.close()
    tgt_conn.close()

if __name__ == "__main__":
    setup_staging_database()
    run_staging_migration()
    perform_financial_and_data_reconciliation()
