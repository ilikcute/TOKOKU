import os
import sys
import json
import logging
import argparse
from datetime import datetime
from collections import defaultdict
import pymysql

# Fix Windows console utf-8 encoding
if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

# Add project root to sys.path
PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from dev_tools.legacy_migration.schema_mapper import (
    clean_str,
    clean_decimal,
    clean_int,
    parse_legacy_datetime,
    hash_legacy_password,
    normalize_unit_code,
    generate_unique_phone,
    NON_FINAL_TABLES,
    MASTER_MAPPINGS,
    TRANSACTION_MAPPINGS
)

try:
    import openpyxl
    from openpyxl.styles import Font, Alignment, PatternFill, Border, Side
    HAS_OPENPYXL = True
except ImportError:
    HAS_OPENPYXL = False

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
LOGS_DIR = os.path.join(BASE_DIR, "logs")
REPORTS_DIR = os.path.join(BASE_DIR, "reports")
os.makedirs(LOGS_DIR, exist_ok=True)
os.makedirs(REPORTS_DIR, exist_ok=True)


class LegacyMigrationRunner:
    def __init__(self, source_config: dict, target_config: dict, is_dry_run: bool = True, batch_size: int = 1000):
        self.source_config = source_config
        self.target_config = target_config
        self.is_dry_run = is_dry_run
        self.batch_size = batch_size
        self.timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

        # Setup Logging
        log_file = os.path.join(LOGS_DIR, f"migration_{'dry_run' if is_dry_run else 'live'}_{self.timestamp}.log")
        self.logger = logging.getLogger("LegacyMigration")
        self.logger.setLevel(logging.INFO)
        self.logger.handlers = []  # Reset handlers

        # File Handler (UTF-8)
        fh = logging.FileHandler(log_file, encoding="utf-8")
        fh.setLevel(logging.INFO)
        fh.setFormatter(logging.Formatter("[%(asctime)s] [%(levelname)s] %(message)s"))
        self.logger.addHandler(fh)

        # Stream Handler (Safe formatting)
        sh = logging.StreamHandler(sys.stdout)
        sh.setLevel(logging.INFO)
        sh.setFormatter(logging.Formatter("[%(asctime)s] %(message)s", datefmt="%H:%M:%S"))
        self.logger.addHandler(sh)

        # In-Memory Simulated ID Mapping
        self.id_map = {
            "stores": {},
            "categories": {},
            "units": {},
            "racks": {},
            "suppliers": {},
            "customers": {},
            "users": {},
            "products": {},
            "shifts": {},
            "sales": {},
            "purchases": {},
            "purchase_returns": {}
        }

        # Data Quality & Audit Metrics
        self.stats = defaultdict(lambda: {
            "source_count": 0,
            "mapped_count": 0,
            "skipped_count": 0,
            "orphan_count": 0,
            "warnings": []
        })
        self.quality_issues = []

    def get_source_connection(self):
        conn = pymysql.connect(
            host=self.source_config.get("host", "localhost"),
            port=int(self.source_config.get("port", 3306)),
            user=self.source_config.get("user", "root"),
            password=self.source_config.get("password", ""),
            database=self.source_config.get("database", "db_mytoko"),
            cursorclass=pymysql.cursors.DictCursor,
            read_timeout=60,
            write_timeout=60
        )
        # Disable strict zero-date mode for legacy compatibility
        with conn.cursor() as cur:
            cur.execute("SET SESSION sql_mode = '';")
        return conn

    # =========================================================================
    # PRE-FLIGHT VALIDATION & DATA QUALITY AUDIT
    # =========================================================================
    def run_preflight_audit(self, cur):
        self.logger.info("[AUDIT] Menjalankan Pre-Flight Quality Audit pada database db_mytoko...")

        # 1. Cek orphan penjualan detail (kd_jual di t_jual_detail tapi tidak ada di t_jual)
        cur.execute("""
            SELECT COUNT(*) AS cnt 
            FROM t_jual_detail d 
            LEFT JOIN t_jual j ON d.kd_jual = j.kd_jual 
            WHERE j.kd_jual IS NULL;
        """)
        orphan_sales = cur.fetchone()["cnt"]
        if orphan_sales > 0:
            msg = f"Ditemukan {orphan_sales:,} baris item di t_jual_detail yang tidak memiliki header di t_jual!"
            self.quality_issues.append({"severity": "WARNING", "table": "t_jual_detail", "issue": msg})
            self.logger.warning(f"  [WARN] {msg}")

        # 2. Cek orphan pembelian detail (kd_beli di t_beli_detail tapi tidak ada di t_beli)
        cur.execute("""
            SELECT COUNT(*) AS cnt 
            FROM t_beli_detail d 
            LEFT JOIN t_beli b ON d.kd_beli = b.kd_beli 
            WHERE b.kd_beli IS NULL;
        """)
        orphan_buys = cur.fetchone()["cnt"]
        if orphan_buys > 0:
            msg = f"Ditemukan {orphan_buys:,} baris item di t_beli_detail yang tidak memiliki header di t_beli!"
            self.quality_issues.append({"severity": "WARNING", "table": "t_beli_detail", "issue": msg})
            self.logger.warning(f"  [WARN] {msg}")

        # 3. Cek produk di transaksi tapi tidak ada di t_brg
        cur.execute("""
            SELECT COUNT(DISTINCT d.kd_brg) AS cnt 
            FROM t_jual_detail d 
            LEFT JOIN t_brg b ON d.kd_brg = b.kd_brg 
            WHERE b.kd_brg IS NULL AND d.kd_brg != '';
        """)
        unlisted_prods = cur.fetchone()["cnt"]
        if unlisted_prods > 0:
            msg = f"Ditemukan {unlisted_prods:,} kode produk di t_jual_detail yang tidak terdaftar di master t_brg!"
            self.quality_issues.append({"severity": "WARNING", "table": "t_jual_detail", "issue": msg})
            self.logger.warning(f"  [WARN] {msg}")

        # 4. Cek barcode duplikat di t_brg
        cur.execute("""
            SELECT bar_brg, COUNT(*) as cnt 
            FROM t_brg 
            WHERE bar_brg IS NOT NULL AND bar_brg != '' 
            GROUP BY bar_brg 
            HAVING cnt > 1;
        """)
        dup_barcodes = cur.fetchall()
        if dup_barcodes:
            msg = f"Ditemukan {len(dup_barcodes)} barcode duplikat di t_brg (akan diresolusi otomatis saat migrasi)."
            self.quality_issues.append({"severity": "INFO", "table": "t_brg", "issue": msg})
            self.logger.info(f"  [INFO] {msg}")

        # 5. Cek tanggal tidak valid (0000-00-00) di t_jual
        cur.execute("""
            SELECT COUNT(*) AS cnt 
            FROM t_jual 
            WHERE tgl_jual IS NULL OR CAST(tgl_jual AS CHAR) LIKE '0000-00-00%';
        """)
        zero_dates = cur.fetchone()["cnt"]
        if zero_dates > 0:
            msg = f"Ditemukan {zero_dates:,} transaksi penjualan dengan tanggal 0000-00-00 (akan difallback ke tanggal aman)."
            self.quality_issues.append({"severity": "INFO", "table": "t_jual", "issue": msg})
            self.logger.info(f"  [INFO] {msg}")

        self.logger.info("[AUDIT] Pre-Flight Audit selesai.")

    # =========================================================================
    # TAHAP 1: SIMULASI MASTER DATA
    # =========================================================================
    def simulate_master_data(self, cur):
        self.logger.info("==================================================")
        self.logger.info("[TAHAP 1] SIMULASI MIGRASI MASTER DATA")
        self.logger.info("==================================================")

        # 1. Toko (t_toko -> warehouses_stores)
        cur.execute("SELECT * FROM t_toko;")
        toko_rows = cur.fetchall()
        self.stats["warehouses_stores"]["source_count"] = len(toko_rows)
        # Ambil 1 toko utama
        store_id = 1
        self.id_map["stores"]["PRIMARY"] = store_id
        if toko_rows:
            kd_toko = toko_rows[0].get("kd_toko", "TKO1")
            self.id_map["stores"][kd_toko] = store_id
        self.stats["warehouses_stores"]["mapped_count"] = 1
        self.logger.info(f"  [STORE] Toko Utama: 1 Store ID ({store_id}) dipetakan untuk seluruh histori.")

        # 2. Kategori (t_kat -> categories)
        cur.execute("SELECT * FROM t_kat;")
        kat_rows = cur.fetchall()
        self.stats["categories"]["source_count"] = len(kat_rows)
        cat_id_counter = 1
        for row in kat_rows:
            kd = row.get("kd_kat")
            nm = clean_str(row.get("nm_kat"))
            if kd:
                self.id_map["categories"][kd] = cat_id_counter
                cat_id_counter += 1
                self.stats["categories"]["mapped_count"] += 1
        self.logger.info(f"  [CATEGORY] Kategori: {self.stats['categories']['mapped_count']} / {len(kat_rows)} baris siap dipetakan.")

        # 3. Satuan Ekstraksi (t_sat + t_brg -> units)
        cur.execute("SELECT nm_sat FROM t_sat;")
        sat_rows = [r["nm_sat"] for r in cur.fetchall() if r.get("nm_sat")]

        cur.execute("SELECT DISTINCT sat_kecil FROM t_brg WHERE sat_kecil IS NOT NULL AND sat_kecil != '';")
        sat_kecil = [r["sat_kecil"] for r in cur.fetchall()]

        cur.execute("SELECT DISTINCT sat_besar FROM t_brg WHERE sat_besar IS NOT NULL AND sat_besar != '';")
        sat_besar = [r["sat_besar"] for r in cur.fetchall()]

        all_raw_units = set(sat_rows + sat_kecil + sat_besar + ["PCS"])
        unit_id_counter = 1
        for raw_u in all_raw_units:
            norm_code = normalize_unit_code(raw_u)
            if norm_code not in self.id_map["units"]:
                self.id_map["units"][norm_code] = unit_id_counter
                self.id_map["units"][raw_u] = unit_id_counter  # Alias
                unit_id_counter += 1
        self.stats["units"]["source_count"] = len(all_raw_units)
        self.stats["units"]["mapped_count"] = unit_id_counter - 1
        self.logger.info(f"  [UNIT] Satuan: {self.stats['units']['mapped_count']} satuan unik berhasil diekstraksi & distandardisasi.")

        # 4. Rak Display (t_rak -> racks_shelves)
        cur.execute("SELECT * FROM t_rak;")
        rak_rows = cur.fetchall()
        self.stats["racks_shelves"]["source_count"] = len(rak_rows)
        rak_id_counter = 1
        for row in rak_rows:
            kd = row.get("kd_rak")
            if kd:
                self.id_map["racks"][kd] = rak_id_counter
                rak_id_counter += 1
                self.stats["racks_shelves"]["mapped_count"] += 1
        # Fallback default display rack jika ada barang tanpa rak
        self.id_map["racks"]["DEFAULT"] = 1
        self.logger.info(f"  [RACK] Rak Display: {self.stats['racks_shelves']['mapped_count']} / {len(rak_rows)} baris siap dipetakan.")

        # 5. Supplier (t_sup -> suppliers)
        cur.execute("SELECT * FROM t_sup;")
        sup_rows = cur.fetchall()
        self.stats["suppliers"]["source_count"] = len(sup_rows)
        sup_id_counter = 1
        for row in sup_rows:
            kd = row.get("kd_sup")
            if kd:
                self.id_map["suppliers"][kd] = sup_id_counter
                sup_id_counter += 1
                self.stats["suppliers"]["mapped_count"] += 1
        self.logger.info(f"  [SUPPLIER] Supplier: {self.stats['suppliers']['mapped_count']} / {len(sup_rows)} baris siap dipetakan.")

        # 6. Customer (t_plgn -> customers)
        cur.execute("SELECT * FROM t_plgn;")
        plgn_rows = cur.fetchall()
        self.stats["customers"]["source_count"] = len(plgn_rows)
        cust_id_counter = 1
        used_phones = set()
        for row in plgn_rows:
            kd = row.get("kd_plgn")
            if kd:
                phone = generate_unique_phone(row.get("tlpn_plgn"), kd)
                while phone in used_phones:
                    phone = f"{phone}-D"
                used_phones.add(phone)

                self.id_map["customers"][kd] = cust_id_counter
                cust_id_counter += 1
                self.stats["customers"]["mapped_count"] += 1
        self.logger.info(f"  [CUSTOMER] Customer: {self.stats['customers']['mapped_count']} / {len(plgn_rows)} baris siap dipetakan.")

        # 7. User (t_user -> users)
        cur.execute("SELECT * FROM t_user;")
        user_rows = cur.fetchall()
        self.stats["users"]["source_count"] = len(user_rows)
        user_id_counter = 1
        used_usernames = set()
        for row in user_rows:
            kd = row.get("kd_user")
            uname = clean_str(row.get("nm_login") or f"user_{kd}")
            while uname in used_usernames:
                uname = f"{uname}_{kd}"
            used_usernames.add(uname)

            if kd:
                self.id_map["users"][kd] = user_id_counter
                user_id_counter += 1
                self.stats["users"]["mapped_count"] += 1
        self.logger.info(f"  [USER] User & Kasir: {self.stats['users']['mapped_count']} / {len(user_rows)} user siap dimigrasikan (dengan bcrypt hash).")

        # 8. Produk & Saldo Stok (t_brg -> products, product_stocks, daily_stock_balances)
        cur.execute("SELECT * FROM t_brg;")
        brg_rows = cur.fetchall()
        self.stats["products"]["source_count"] = len(brg_rows)
        prod_id_counter = 1
        used_barcodes = set()

        for row in brg_rows:
            kd = row.get("kd_brg")
            if not kd:
                self.stats["products"]["skipped_count"] += 1
                continue

            # Resolusi barcode unik
            raw_barcode = clean_str(row.get("bar_brg")) or kd
            barcode = raw_barcode
            while barcode in used_barcodes:
                barcode = f"{barcode}-{kd}"
            used_barcodes.add(barcode)

            self.id_map["products"][kd] = prod_id_counter
            prod_id_counter += 1
            self.stats["products"]["mapped_count"] += 1

        self.stats["product_stocks"]["source_count"] = len(brg_rows)
        self.stats["product_stocks"]["mapped_count"] = self.stats["products"]["mapped_count"]
        self.stats["daily_stock_balances"]["source_count"] = len(brg_rows)
        self.stats["daily_stock_balances"]["mapped_count"] = self.stats["products"]["mapped_count"]

        self.logger.info(f"  [PRODUCT] Master Produk: {self.stats['products']['mapped_count']:,} / {len(brg_rows):,} item siap dipetakan.")
        self.logger.info(f"  [STOCK] Relasi Saldo Stok: {self.stats['product_stocks']['mapped_count']:,} record product_stocks & saldo awal disimulasikan.")

    # =========================================================================
    # TAHAP 2: SIMULASI OPERASIONAL (SHIFT KASIR)
    # =========================================================================
    def simulate_operational_data(self, cur):
        self.logger.info("==================================================")
        self.logger.info("[TAHAP 2] SIMULASI OPERASIONAL SHIFT KASIR")
        self.logger.info("==================================================")

        cur.execute("SELECT * FROM t_shift;")
        shift_rows = cur.fetchall()
        self.stats["shift_logs"]["source_count"] = len(shift_rows)
        shift_id_counter = 1

        for row in shift_rows:
            kd_shift = row.get("kd_shift")
            if not kd_shift:
                self.stats["shift_logs"]["skipped_count"] += 1
                continue

            self.id_map["shifts"][kd_shift] = shift_id_counter
            shift_id_counter += 1
            self.stats["shift_logs"]["mapped_count"] += 1

        # Fallback default shift untuk transaksi tanpa shift
        self.id_map["shifts"]["DEFAULT"] = 1
        self.logger.info(f"  [SHIFT] Shift Logs: {self.stats['shift_logs']['mapped_count']:,} / {len(shift_rows):,} sesi shift kasir siap dipetakan.")

    # =========================================================================
    # TAHAP 3: SIMULASI TRANSAKSI (PENJUALAN, PEMBELIAN, RETUR)
    # =========================================================================
    def simulate_transaction_data(self, cur):
        self.logger.info("==================================================")
        self.logger.info("[TAHAP 3] SIMULASI TRANSAKSI PENJUALAN & PEMBELIAN")
        self.logger.info("==================================================")

        # 1. Header Penjualan (t_jual -> transactions)
        cur.execute("SELECT * FROM t_jual;")
        jual_rows = cur.fetchall()
        self.stats["transactions"]["source_count"] = len(jual_rows)
        trx_id_counter = 1

        for row in jual_rows:
            kd_jual = row.get("kd_jual")
            if not kd_jual:
                self.stats["transactions"]["skipped_count"] += 1
                continue

            self.id_map["sales"][kd_jual] = trx_id_counter
            trx_id_counter += 1
            self.stats["transactions"]["mapped_count"] += 1

        self.logger.info(f"  [SALES HEADER] Penjualan: {self.stats['transactions']['mapped_count']:,} / {len(jual_rows):,} faktur transaksi valid.")

        # 2. Detail Penjualan (t_jual_detail -> transaction_details)
        cur.execute("SELECT COUNT(*) AS total FROM t_jual_detail;")
        total_jd = cur.fetchone()["total"]
        self.stats["transaction_details"]["source_count"] = total_jd

        cur.execute("""
            SELECT 
                COUNT(*) AS valid_cnt,
                SUM(CASE WHEN j.kd_jual IS NULL THEN 1 ELSE 0 END) AS orphan_sales_cnt,
                SUM(CASE WHEN b.kd_brg IS NULL THEN 1 ELSE 0 END) AS orphan_prod_cnt
            FROM t_jual_detail d
            LEFT JOIN t_jual j ON d.kd_jual = j.kd_jual
            LEFT JOIN t_brg b ON d.kd_brg = b.kd_brg;
        """)
        jd_check = cur.fetchone()
        valid_jd = jd_check["valid_cnt"] - (jd_check["orphan_sales_cnt"] or 0)
        self.stats["transaction_details"]["mapped_count"] = valid_jd
        self.stats["transaction_details"]["orphan_count"] = jd_check["orphan_sales_cnt"] or 0

        self.logger.info(f"  [SALES DETAIL] Penjualan Item: {valid_jd:,} / {total_jd:,} baris item valid ({self.stats['transaction_details']['orphan_count']:,} orphan header dilewati).")

        # 3. Pembelian Supplier (t_beli -> purchase_orders & goods_receipts)
        cur.execute("SELECT * FROM t_beli;")
        beli_rows = cur.fetchall()
        self.stats["purchase_orders"]["source_count"] = len(beli_rows)
        self.stats["goods_receipts"]["source_count"] = len(beli_rows)
        po_id_counter = 1

        for row in beli_rows:
            kd_beli = row.get("kd_beli")
            if not kd_beli:
                self.stats["purchase_orders"]["skipped_count"] += 1
                continue

            self.id_map["purchases"][kd_beli] = po_id_counter
            po_id_counter += 1
            self.stats["purchase_orders"]["mapped_count"] += 1
            self.stats["goods_receipts"]["mapped_count"] += 1

        self.logger.info(f"  [PURCHASE HEADER] Pembelian: {self.stats['purchase_orders']['mapped_count']:,} / {len(beli_rows):,} faktur siap dibentuk (2-Stage PO + BPB Otomatis).")

        # 4. Detail Pembelian (t_beli_detail -> purchase_order_details & goods_receipt_details)
        cur.execute("SELECT COUNT(*) AS total FROM t_beli_detail;")
        total_bd = cur.fetchone()["total"]
        self.stats["purchase_order_details"]["source_count"] = total_bd
        self.stats["goods_receipt_details"]["source_count"] = total_bd

        cur.execute("""
            SELECT 
                COUNT(*) AS valid_cnt,
                SUM(CASE WHEN b.kd_beli IS NULL THEN 1 ELSE 0 END) AS orphan_buy_cnt
            FROM t_beli_detail d
            LEFT JOIN t_beli b ON d.kd_beli = b.kd_beli;
        """)
        bd_check = cur.fetchone()
        valid_bd = bd_check["valid_cnt"] - (bd_check["orphan_buy_cnt"] or 0)
        self.stats["purchase_order_details"]["mapped_count"] = valid_bd
        self.stats["goods_receipt_details"]["mapped_count"] = valid_bd
        self.stats["purchase_order_details"]["orphan_count"] = bd_check["orphan_buy_cnt"] or 0

        self.logger.info(f"  [PURCHASE DETAIL] Pembelian Item: {valid_bd:,} / {total_bd:,} baris item detail siap dipetakan.")

        # 5. Retur Pembelian (t_rtr_beli -> purchase_returns)
        cur.execute("SELECT * FROM t_rtr_beli;")
        rtr_beli_rows = cur.fetchall()
        self.stats["purchase_returns"]["source_count"] = len(rtr_beli_rows)
        ret_id_counter = 1
        for row in rtr_beli_rows:
            kd_rtr = row.get("kd_rtr_beli")
            if kd_rtr:
                self.id_map["purchase_returns"][kd_rtr] = ret_id_counter
                ret_id_counter += 1
                self.stats["purchase_returns"]["mapped_count"] += 1

        cur.execute("SELECT COUNT(*) AS total FROM t_rtr_beli_detail;")
        total_rbd = cur.fetchone()["total"]
        self.stats["purchase_return_details"]["source_count"] = total_rbd
        self.stats["purchase_return_details"]["mapped_count"] = total_rbd
        self.logger.info(f"  [RETURN BUY] Retur Beli Supplier: {self.stats['purchase_returns']['mapped_count']:,} faktur & {total_rbd:,} detail item siap dipetakan.")

        # 6. Retur Penjualan (t_rtr_jual -> transactions refunded)
        cur.execute("SELECT COUNT(*) AS total FROM t_rtr_jual;")
        total_rj = cur.fetchone()["total"]
        self.stats["sales_returns"]["source_count"] = total_rj
        self.stats["sales_returns"]["mapped_count"] = total_rj

        cur.execute("SELECT COUNT(*) AS total FROM t_rtr_jual_detail;")
        total_rjd = cur.fetchone()["total"]
        self.stats["sales_return_details"]["source_count"] = total_rjd
        self.stats["sales_return_details"]["mapped_count"] = total_rjd
        self.logger.info(f"  [RETURN SELL] Retur Jual Konsumen: {total_rj:,} faktur & {total_rjd:,} detail item siap dipetakan.")

    # =========================================================================
    # TAHAP 4: SIMULASI STOCK OPNAME
    # =========================================================================
    def simulate_stock_opname(self, cur):
        self.logger.info("==================================================")
        self.logger.info("[TAHAP 4] SIMULASI STOCK OPNAME")
        self.logger.info("==================================================")

        cur.execute("SELECT COUNT(*) AS total FROM t_so;")
        total_so_items = cur.fetchone()["total"]
        self.stats["stock_opname_items"]["source_count"] = total_so_items
        self.stats["stock_opname_items"]["mapped_count"] = total_so_items

        cur.execute("SELECT COUNT(DISTINCT kd_so) AS sessions FROM t_so WHERE kd_so IS NOT NULL AND kd_so != '';")
        session_cnt = cur.fetchone()["sessions"]
        if session_cnt == 0 and total_so_items > 0:
            session_cnt = 1
        self.stats["stock_opname_sessions"]["source_count"] = session_cnt
        self.stats["stock_opname_sessions"]["mapped_count"] = session_cnt

        self.logger.info(f"  [SO] Stock Opname: {session_cnt:,} sesi opname & {total_so_items:,} catatan fisik siap dipetakan ke StockOpnameSession & Items.")

    # =========================================================================
    # TAHAP 5: SIMULASI TABEL NON-FINAL / ARSIP
    # =========================================================================
    def simulate_non_final_archive(self, cur):
        self.logger.info("==================================================")
        self.logger.info("[TAHAP 5] SIMULASI DATA NON-FINAL (TABEL ARSIP)")
        self.logger.info("==================================================")

        total_archive_records = 0
        for tbl in NON_FINAL_TABLES:
            try:
                cur.execute(f"SELECT COUNT(*) AS cnt FROM {tbl};")
                cnt = cur.fetchone()["cnt"]
                self.stats[f"archive_{tbl}"]["source_count"] = cnt
                self.stats[f"archive_{tbl}"]["mapped_count"] = cnt
                total_archive_records += cnt
            except Exception:
                pass

        self.stats["legacy_migration_archive"]["source_count"] = total_archive_records
        self.stats["legacy_migration_archive"]["mapped_count"] = total_archive_records
        self.logger.info(f"  [ARCHIVE] Tabel Arsip Non-Final: {total_archive_records:,} baris data sementara siap diarsipkan ke legacy_migration_archive.")

    # =========================================================================
    # EXPORT LAPORAN DRY-RUN (JSON & EXCEL)
    # =========================================================================
    def export_reports(self):
        json_file = os.path.join(REPORTS_DIR, f"dry_run_report_{self.timestamp}.json")
        xlsx_file = os.path.join(REPORTS_DIR, f"dry_run_report_{self.timestamp}.xlsx")

        report_data = {
            "migration_type": "DRY_RUN",
            "timestamp": self.timestamp,
            "source_database": self.source_config.get("database", "db_mytoko"),
            "target_database": self.target_config.get("database", "pos_inventory_db"),
            "table_summary": dict(self.stats),
            "quality_issues": self.quality_issues
        }

        # 1. Save JSON Report
        with open(json_file, "w", encoding="utf-8") as f:
            json.dump(report_data, f, indent=2)
        self.logger.info(f"[REPORT] Laporan JSON tersimpan di: {json_file}")

        # 2. Save Excel Report (.xlsx)
        if HAS_OPENPYXL:
            try:
                wb = openpyxl.Workbook()
                
                # Sheet 1: Ringkasan Tabel
                ws1 = wb.active
                ws1.title = "Ringkasan Migrasi"
                ws1.append(["No", "Tabel / Entitas Target", "Baris Sumber", "Siap Dimigrasi", "Dilewati / Orphan", "Status Kesiapan"])

                hdr_fill = PatternFill(start_color="0F766E", end_color="0F766E", fill_type="solid")
                hdr_font = Font(name="Segoe UI", size=10, bold=True, color="FFFFFF")

                for col_idx in range(1, 7):
                    c = ws1.cell(row=1, column=col_idx)
                    c.fill = hdr_fill
                    c.font = hdr_font
                    c.alignment = Alignment(horizontal="center", vertical="center")

                row_idx = 2
                for entity, st in self.stats.items():
                    src = st["source_count"]
                    mapped = st["mapped_count"]
                    skipped = st["skipped_count"] + st["orphan_count"]
                    status = "SIAP 100% [OK]" if src == mapped and src > 0 else ("KOSONG [INFO]" if src == 0 else "SELEKSI FILTER [WARN]")

                    ws1.append([row_idx - 1, entity, src, mapped, skipped, status])
                    for col_idx in range(1, 7):
                        cell = ws1.cell(row=row_idx, column=col_idx)
                        cell.font = Font(name="Segoe UI", size=9)
                        if col_idx in [1, 3, 4, 5, 6]:
                            cell.alignment = Alignment(horizontal="center", vertical="center")
                    row_idx += 1

                for col in ws1.columns:
                    max_len = max(len(str(cell.value or "")) for cell in col)
                    col_letter = openpyxl.utils.get_column_letter(col[0].column)
                    ws1.column_dimensions[col_letter].width = max(max_len + 4, 14)

                # Sheet 2: Data Quality Issues
                ws2 = wb.create_sheet(title="Audit Kualitas Data")
                ws2.append(["No", "Tingkat", "Tabel Sumber", "Deskripsi Temuan Audit"])
                for col_idx in range(1, 5):
                    c = ws2.cell(row=1, column=col_idx)
                    c.fill = PatternFill(start_color="B91C1C", end_color="B91C1C", fill_type="solid")
                    c.font = hdr_font
                    c.alignment = Alignment(horizontal="center", vertical="center")

                for q_idx, q in enumerate(self.quality_issues, start=1):
                    ws2.append([q_idx, q["severity"], q["table"], q["issue"]])
                    for col_idx in range(1, 5):
                        cell = ws2.cell(row=q_idx + 1, column=col_idx)
                        cell.font = Font(name="Segoe UI", size=9)
                        if col_idx in [1, 2, 3]:
                            cell.alignment = Alignment(horizontal="center", vertical="center")

                for col in ws2.columns:
                    max_len = max(len(str(cell.value or "")) for cell in col)
                    col_letter = openpyxl.utils.get_column_letter(col[0].column)
                    ws2.column_dimensions[col_letter].width = max(max_len + 4, 14)

                wb.save(xlsx_file)
                self.logger.info(f"[REPORT] Laporan Excel (.xlsx) tersimpan di: {xlsx_file}")
            except Exception as e:
                self.logger.error(f"[ERROR] Gagal membuat file Excel: {e}")

    # =========================================================================
    # EKSEKUSI UTAMA (DRY-RUN RUNNER)
    # =========================================================================
    def execute(self):
        self.logger.info("==================================================")
        self.logger.info("[START] MEMULAI DRY-RUN MIGRASI DATA TOKOKU (ZERO-WRITE)")
        self.logger.info(f"   Database Sumber: {self.source_config.get('database', 'db_mytoko')}")
        self.logger.info(f"   Database Target: {self.target_config.get('database', 'pos_inventory_db')}")
        self.logger.info("==================================================")

        try:
            conn = self.get_source_connection()
            with conn.cursor() as cur:
                self.run_preflight_audit(cur)
                self.simulate_master_data(cur)
                self.simulate_operational_data(cur)
                self.simulate_transaction_data(cur)
                self.simulate_stock_opname(cur)
                self.simulate_non_final_archive(cur)
            conn.close()

            self.export_reports()
            self.logger.info("==================================================")
            self.logger.info("[FINISH] DRY-RUN MIGRASI BERHASIL DISELESAIKAN!")
            self.logger.info("   Status: ZERO WRITES (Database target tidak diubah).")
            self.logger.info("==================================================")
            return True, self.stats, self.quality_issues

        except Exception as e:
            self.logger.error(f"[ERROR] Terjadi kesalahan saat eksekusi Dry-Run: {e}", exc_info=True)
            return False, None, str(e)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Tool Migrasi Data Legacy db_mytoko ke Database TOKOKU")
    parser.add_argument("--source-db", default="db_mytoko", help="Nama database sumber")
    parser.add_argument("--target-db", default="pos_inventory_db", help="Nama database tujuan")
    args = parser.parse_args()

    source_cfg = {
        "host": "localhost",
        "port": 3306,
        "user": "root",
        "password": "",
        "database": args.source_db
    }

    target_cfg = {
        "host": "localhost",
        "port": 3306,
        "user": "root",
        "password": "",
        "database": args.target_db
    }

    runner = LegacyMigrationRunner(source_cfg, target_cfg, is_dry_run=True)
    runner.execute()
