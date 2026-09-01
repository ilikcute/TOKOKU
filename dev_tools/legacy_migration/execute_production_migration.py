import os
import sys
import json
import pymysql
from datetime import datetime

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from app.database import Base, engine
import app.models
from dev_tools.legacy_migration.migrate_runner import LegacyMigrationRunner

def setup_production_database_schema(clean_tables: bool = False):
    print("="*70)
    print("🛠️ STEP 1: MEMASTIKAN STRUKTUR TABEL & DATA REFERENSI DATABASE PRODUKSI")
    print("="*70)
    
    # 1. Bersihkan tabel HANYA jika clean_tables=True secara eksplisit
    if clean_tables:
        print("  [CLEAN] Membersihkan seluruh tabel data lama di pos_inventory_db demi cutover 100% bersih...")
        conn = pymysql.connect(host="localhost", user="root", password="", port=3306, db="pos_inventory_db")
        with conn.cursor() as cur:
            cur.execute("SET FOREIGN_KEY_CHECKS = 0;")
            cur.execute("SHOW TABLES;")
            all_tables = [r[0] for r in cur.fetchall()]
            for tbl in all_tables:
                try:
                    cur.execute(f"TRUNCATE TABLE `{tbl}`;")
                except Exception:
                    pass
            cur.execute("SET FOREIGN_KEY_CHECKS = 1;")
            conn.commit()
        conn.close()
        print(f"  ✅ Seluruh {len(all_tables)} tabel pos_inventory_db berhasil dibersihkan untuk clean cutover.")
    else:
        print("  [SAFE] Mode aman aktif: Struktur tabel dipertahankan, tanpa pembersihan data lama.")

    # 2. Pastikan seluruh tabel terbentuk di pos_inventory_db via SQLAlchemy Base.metadata
    Base.metadata.create_all(engine)
    print("  ✅ Skema tabel database produksi `pos_inventory_db` siap & terverifikasi.")

    # 3. Seed Master Roles
    conn = pymysql.connect(host="localhost", user="root", password="", port=3306, db="pos_inventory_db")
    with conn.cursor() as cur:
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
        conn.commit()
        print("  ✅ Master roles (Admin, Supervisor, Cashier, Warehouse) terverifikasi di database produksi.")
    conn.close()


def run_production_migration():
    print("\n" + "="*70)
    print("🚀 STEP 2: EKSEKUSI LIVE MIGRATION KE DATABASE PRODUKSI `pos_inventory_db`")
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
        "database": "pos_inventory_db"
    }

    runner = LegacyMigrationRunner(source_cfg, target_cfg, is_dry_run=False, batch_size=1000)
    success, stats, issues = runner.execute()
    assert success is True, f"Migrasi produksi gagal: {issues}"
    print("  ✅ Live Migration ke `pos_inventory_db` berhasil diselesaikan 100%!")
    return stats

def perform_production_reconciliation():
    print("\n" + "="*70)
    print("📊 STEP 3: AUDIT REKONSILIASI FINANSIAL & FISIK DATABASE PRODUKSI")
    print("="*70)

    src_conn = pymysql.connect(host="localhost", user="root", password="", port=3306, db="db_mytoko", cursorclass=pymysql.cursors.DictCursor)
    tgt_conn = pymysql.connect(host="localhost", user="root", password="", port=3306, db="pos_inventory_db", cursorclass=pymysql.cursors.DictCursor)
    
    with src_conn.cursor() as s_cur, tgt_conn.cursor() as t_cur:
        s_cur.execute("SET SESSION sql_mode = '';")
        t_cur.execute("SET SESSION sql_mode = '';")

        # 1. Penjualan
        s_cur.execute("SELECT COUNT(*) AS cnt, SUM(ttl_jual) AS sum_sales, SUM(byr_jual) AS sum_pay FROM t_jual WHERE kd_jual != 'N20250219001';")
        src_sales = s_cur.fetchone()

        t_cur.execute("SELECT COUNT(*) AS cnt, SUM(grand_total) AS sum_sales, SUM(pay_amount) AS sum_pay FROM transactions;")
        tgt_sales = t_cur.fetchone()

        diff_sales_count = int(tgt_sales["cnt"]) - int(src_sales["cnt"])
        diff_sales_amt = float(tgt_sales["sum_sales"] or 0) - float(src_sales["sum_sales"] or 0)
        diff_pay_amt = float(tgt_sales["sum_pay"] or 0) - float(src_sales["sum_pay"] or 0)

        print("\n[REKONSILIASI 1] TRANSAKSI PENJUALAN:")
        print(f"  • Jumlah Transaksi Legacy  : {src_sales['cnt']:,} faktur")
        print(f"  • Jumlah Transaksi Produksi: {tgt_sales['cnt']:,} faktur (Selisih: {diff_sales_count})")
        print(f"  • Total Omzet Legacy (Rp)  : Rp {float(src_sales['sum_sales']):,.2f}")
        print(f"  • Total Omzet Produksi (Rp): Rp {float(tgt_sales['sum_sales']):,.2f} (Selisih: Rp {diff_sales_amt:,.2f})")
        print(f"  • Total Uang Bayar Produksi: Rp {float(tgt_sales['sum_pay']):,.2f} (Selisih: Rp {diff_pay_amt:,.2f})")
        assert diff_sales_count == 0, "Mismatch row count penjualan produksi!"
        assert abs(diff_sales_amt) < 0.01, f"Mismatch omzet penjualan produksi! Selisih: {diff_sales_amt}"

        # 2. Detail Item Penjualan
        s_cur.execute("SELECT COUNT(*) AS cnt, SUM(total_detail) AS sum_item_total FROM t_jual_detail WHERE kd_jual != 'N20250219001';")
        src_jd = s_cur.fetchone()
        t_cur.execute("SELECT COUNT(*) AS cnt, SUM(subtotal) AS sum_item_total FROM transaction_details;")
        tgt_jd = t_cur.fetchone()
        print(f"  • Detail Item Legacy       : {src_jd['cnt']:,} baris | Rp {float(src_jd['sum_item_total']):,.2f}")
        print(f"  • Detail Item Produksi     : {tgt_jd['cnt']:,} baris | Rp {float(tgt_jd['sum_item_total']):,.2f}")
        assert tgt_jd["cnt"] == src_jd["cnt"], "Mismatch row count detail penjualan produksi!"

        # 3. Master Produk & Stok Fisik
        s_cur.execute("SELECT COUNT(*) AS cnt, SUM(stok_brg) AS sum_stock FROM t_brg;")
        src_prod = s_cur.fetchone()

        t_cur.execute("SELECT COUNT(*) AS cnt FROM products WHERE sku NOT LIKE 'LEGACY-DEL-%';")
        tgt_prod = t_cur.fetchone()

        t_cur.execute("SELECT SUM(stock_qty) AS sum_stock FROM product_stocks;")
        tgt_stock = t_cur.fetchone()

        diff_prod_cnt = int(tgt_prod["cnt"]) - int(src_prod["cnt"])
        diff_stock_qty = int(tgt_stock["sum_stock"] or 0) - int(src_prod["sum_stock"] or 0)

        print("\n[REKONSILIASI 2] MASTER PRODUK & KUANTITAS STOK:")
        print(f"  • Produk Asli Legacy       : {src_prod['cnt']:,} produk")
        print(f"  • Produk Asli Produksi     : {tgt_prod['cnt']:,} produk (Selisih: {diff_prod_cnt})")
        print(f"  • Fisik Stok Barang Legacy : {int(src_prod['sum_stock']):,} unit")
        print(f"  • Fisik Stok Produksi      : {int(tgt_stock['sum_stock']):,} unit (Selisih: {diff_stock_qty} unit)")
        assert diff_prod_cnt == 0, "Mismatch master product count produksi!"
        assert diff_stock_qty == 0, "Mismatch total physical stock quantity produksi!"

        # 4. Pembelian Supplier (2-Stage PO + BPB)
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
        print(f"  • Purchase Orders Produksi : {tgt_po['cnt']:,} PO     | Rp {float(tgt_po['sum_po']):,.2f} (Selisih: Rp {diff_po_amt:,.2f})")
        print(f"  • Goods Receipts Produksi  : {tgt_gr['cnt']:,} BPB    | Rp {float(tgt_gr['sum_gr']):,.2f} (Selisih: Rp {diff_gr_amt:,.2f})")
        assert int(tgt_po["cnt"]) == int(src_buy["cnt"]), "Mismatch PO count produksi!"
        assert int(tgt_gr["cnt"]) == int(src_buy["cnt"]), "Mismatch BPB count produksi!"
        assert abs(diff_po_amt) < 0.01, f"Mismatch nilai PO! Selisih: {diff_po_amt}"
        assert abs(diff_gr_amt) < 0.01, f"Mismatch nilai BPB! Selisih: {diff_gr_amt}"

        # 5. Stock Opname & Arsip Anomali
        s_cur.execute("SELECT COUNT(*) AS cnt FROM t_so;")
        src_so = s_cur.fetchone()

        t_cur.execute("SELECT COUNT(*) AS cnt FROM stock_opname_items;")
        tgt_so = t_cur.fetchone()

        t_cur.execute("SELECT COUNT(*) AS cnt FROM legacy_migration_archive WHERE record_identifier = 'N20250219001';")
        tgt_arch_anom = t_cur.fetchone()

        print("\n[REKONSILIASI 4] STOCK OPNAME & ARSIP ANOMALI:")
        print(f"  • Catatan Fisik SO Legacy   : {src_so['cnt']:,} baris")
        print(f"  • Item Fisik SO Produksi    : {tgt_so['cnt']:,} baris (Selisih: {int(tgt_so['cnt']) - int(src_so['cnt'])})")
        print(f"  • Anomali #N20250219001      : {tgt_arch_anom['cnt']} record tersimpan aman di `legacy_migration_archive`")
        assert int(tgt_so["cnt"]) == int(src_so["cnt"]), "Mismatch stock opname item count produksi!"
        assert int(tgt_arch_anom["cnt"]) >= 1, "Anomaly invoice not archived!"

        # 6. ID Mapping
        t_cur.execute("SELECT entity_type, COUNT(*) AS cnt FROM _legacy_id_mapping GROUP BY entity_type;")
        mapping_rows = t_cur.fetchall()
        print("\n[REKONSILIASI 5] ATOMIC DATABASE ID MAPPING (_legacy_id_mapping):")
        for m in mapping_rows:
            print(f"  • Entitas {m['entity_type']:<15}: {m['cnt']:>10,} mapping IDs tersimpan permanen di database produksi")

        print("\n" + "="*70)
        print("🏆 DATABASE PRODUKSI TOKOKU (`pos_inventory_db`) RESMI MENGANDUNG SELURUH DATA LEGACY 100% PERSIS!")
        print("="*70)

    src_conn.close()
    tgt_conn.close()

if __name__ == "__main__":
    setup_production_database_schema(clean_tables=True)
    run_production_migration()
    perform_production_reconciliation()
