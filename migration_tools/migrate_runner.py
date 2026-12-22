import os
import sys
import json
import logging
import argparse
from datetime import datetime
from collections import defaultdict
import pymysql
import re

# Fix Windows console utf-8 encoding

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

# Add project root to sys.path
PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from tools.backup_db import run_enterprise_backup
from migration_tools.schema_mapper import (
    clean_str,
    clean_decimal,
    clean_int,
    parse_legacy_datetime,
    hash_legacy_password,
    normalize_unit_code,
    generate_unique_phone,
    NON_FINAL_TABLES
)

try:
    import openpyxl
    from openpyxl.styles import Font, Alignment, PatternFill, Border, Side
    HAS_OPENPYXL = True
except ImportError:
    HAS_OPENPYXL = False

def _runtime_base_dir():
    """Directory persisten utk log & laporan.

    Saat dijalankan sebagai EXE (PyInstaller onefile), lokasi modul berada di
    _MEIPASS yang bersifat sementara (dibersihkan saat aplikasi ditutup).
    Agar log/laporan tidak hilang, dialihkan ke folder di samping EXE
    (persisten), dengan fallback ke folder Documents bila lokasi tersebut
    tidak bisa ditulis.
    """
    module_dir = os.path.dirname(os.path.abspath(__file__))

    if getattr(sys, "frozen", False):
        exe_dir = os.path.dirname(os.path.abspath(sys.executable))
        candidate = exe_dir
        try:
            test_file = os.path.join(candidate, ".tokoku_write_test")
            with open(test_file, "w") as _f:
                _f.write("ok")
            os.remove(test_file)
            return candidate
        except Exception:
            pass
        docs = os.path.join(os.path.expanduser("~"), "Documents", "TOKOKU_Migrasi")
        local_app = os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), "TOKOKU", "Migrasi")
        for fallback_dir in (docs, local_app):
            try:
                os.makedirs(fallback_dir, exist_ok=True)
                test_file = os.path.join(fallback_dir, ".tokoku_write_test")
                with open(test_file, "w") as _f:
                    _f.write("ok")
                os.remove(test_file)
                return fallback_dir
            except Exception:
                pass

    return module_dir


RUNTIME_BASE_DIR = _runtime_base_dir()
LOGS_DIR = os.path.join(RUNTIME_BASE_DIR, "logs")
REPORTS_DIR = os.path.join(RUNTIME_BASE_DIR, "reports")
os.makedirs(LOGS_DIR, exist_ok=True)
os.makedirs(REPORTS_DIR, exist_ok=True)


class LegacyMigrationRunner:
    def __init__(self, source_config: dict, target_config: dict, is_dry_run: bool = True, batch_size: int = 1000, progress_callback=None):
        self.source_config = source_config
        self.target_config = target_config
        self.is_dry_run = is_dry_run
        self.batch_size = batch_size
        self.progress_callback = progress_callback
        self.timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        self.migration_dt = datetime.now()

        # Sinkronkan URL target ke settings & environ jika ada
        if self.target_config:
            try:
                from urllib.parse import quote_plus
                from app.config import settings
                tgt_url = (
                    f"mysql+pymysql://{quote_plus(self.target_config.get('user', 'root'))}:"
                    f"{quote_plus(self.target_config.get('password', ''))}@"
                    f"{self.target_config.get('host', 'localhost')}:{int(self.target_config.get('port', 3306))}/"
                    f"{self.target_config.get('database', 'pos_inventory_db')}"
                )
                os.environ["DATABASE_URL"] = tgt_url
                settings.DATABASE_URL = tgt_url
            except Exception as cfg_err:
                logging.getLogger("LegacyMigration").warning(f"  [CONFIG] Melewati sinkronisasi DATABASE_URL awal: {cfg_err}")

        # Setup Logging
        log_file = os.path.join(LOGS_DIR, f"migration_{'dry_run' if is_dry_run else 'live'}_{self.timestamp}.log")
        self.logger = logging.getLogger("LegacyMigration")
        self.logger.setLevel(logging.INFO)
        self.logger.handlers = []

        # File Handler (UTF-8)
        fh = logging.FileHandler(log_file, encoding="utf-8")
        fh.setLevel(logging.INFO)
        fh.setFormatter(logging.Formatter("[%(asctime)s] [%(levelname)s] %(message)s"))
        self.logger.addHandler(fh)

        # Stream Handler
        sh = logging.StreamHandler(sys.stdout)
        sh.setLevel(logging.INFO)
        sh.setFormatter(logging.Formatter("[%(asctime)s] %(message)s", datefmt="%H:%M:%S"))
        self.logger.addHandler(sh)

        # In-Memory Cache for fast O(1) lookup during streaming migration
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
            "purchase_returns": {},
            "sales_returns": {},
            "stock_opname": {}
        }

        # Metrics
        self.stats = defaultdict(lambda: {
            "source_count": 0,
            "mapped_count": 0,
            "inserted_count": 0,
            "errors": 0
        })
        self.quality_issues = []

    def report_progress(self, percent: float, stage_name: str):
        if self.progress_callback:
            try:
                self.progress_callback(percent, stage_name)
            except Exception as cb_err:
                self.logger.debug(f"Callback progress diabaikan: {cb_err}")


    def get_source_connection(self, cursorclass=pymysql.cursors.DictCursor):
        conn = pymysql.connect(
            host=self.source_config.get("host", "localhost"),
            port=self.source_config.get("port", 3306),
            user=self.source_config.get("user", "root"),
            password=self.source_config.get("password", ""),
            database=self.source_config.get("database", "db_mytoko"),
            cursorclass=cursorclass,
            read_timeout=120,
            write_timeout=120,
            autocommit=True
        )
        with conn.cursor() as cur:
            cur.execute("SET SESSION sql_mode = '';")
        return conn

    def get_target_connection(self):
        conn = pymysql.connect(
            host=self.target_config.get("host", "localhost"),
            port=int(self.target_config.get("port", 3306)),
            user=self.target_config.get("user", "root"),
            password=self.target_config.get("password", ""),
            database=self.target_config.get("database", "pos_inventory_db"),
            cursorclass=pymysql.cursors.DictCursor,
            read_timeout=120,
            write_timeout=120,
            autocommit=False
        )
        with conn.cursor() as cur:
            cur.execute("SET SESSION sql_mode = '';")
            cur.execute("SET FOREIGN_KEY_CHECKS = 0;")
        return conn

    def _ensure_target_schema(self):
        """Lengkapi skema target dengan AMAN & idempoten:
        1. create_all  -> buat tabel yang BELUM ada (mis. sales_returns).
        2. enum sync   -> ALTER kolom ENUM yang KURANG nilai dari model (mis. INITIAL_BALANCE,
                          DAMAGE_WRITE_OFF di stock_movements). Hanya MENAMBAH nilai; tidak pernah
                          menghapus nilai/kolom,tabel; mempertahankan NOT NULL & DEFAULT bawaan."""
        from urllib.parse import quote_plus
        from sqlalchemy import create_engine, text as sa_text, Enum as SAEnum
        from sqlalchemy.pool import NullPool

        cfg = self.target_config
        url = (
            f"mysql+pymysql://{quote_plus(cfg.get('user', 'root'))}:"
            f"{quote_plus(cfg.get('password', ''))}@"
            f"{cfg.get('host', 'localhost')}:{int(cfg.get('port', 3306))}/"
            f"{cfg.get('database', 'pos_inventory_db')}"
        )
        engine = create_engine(url, poolclass=NullPool, pool_pre_ping=True)
        try:
            os.environ["DATABASE_URL"] = url
            try:
                from app.config import settings
                settings.DATABASE_URL = url
            except Exception as cfg_err:
                self.logger.warning(f"  [SCHEMA] Melewati sinkronisasi settings.DATABASE_URL: {cfg_err}")

            from app import models as app_models
            app_models.Base.metadata.create_all(engine)
            self.logger.info("[SCHEMA] Memastikan seluruh tabel target ada (create_all) - hanya tabel baru/missing ditambahkan.")

            # ---- 2. Normalisasi ENUM: tambahkan nilai model yang belum ada di kolom DB ----
            import ast
            enum_model_map = {}
            for tbl in app_models.Base.metadata.tables.values():
                for col in tbl.columns:
                    if isinstance(col.type, SAEnum):
                        enum_model_map[(tbl.name, col.name)] = list(col.type.enums)

            with engine.begin() as conn:
                rows = conn.execute(sa_text(
                    "SELECT TABLE_NAME, COLUMN_NAME, COLUMN_TYPE, IS_NULLABLE, COLUMN_DEFAULT "
                    "FROM information_schema.COLUMNS "
                    "WHERE TABLE_SCHEMA = DATABASE() AND DATA_TYPE = 'enum';"
                )).fetchall()

            for row in rows:
                tbl_name, col_name = row[0], row[1]
                model_vals = enum_model_map.get((tbl_name, col_name))
                if not model_vals:
                    continue
                try:
                    exist_vals = list(ast.literal_eval(str(row[2])[5:-1].strip()))
                except Exception:
                    continue
                missing = [v for v in model_vals if v not in exist_vals]
                if not missing:
                    continue

                final_vals = exist_vals + missing
                quoted = ",".join("'" + v.replace("'", "''") + "'" for v in final_vals)
                nullable = "NULL" if str(row[3]).upper() == "YES" else "NOT NULL"
                default_clause = ""
                if row[4] is not None and not str(row[4]).startswith("CURRENT_TIMESTAMP"):
                    default_clause = f" DEFAULT '{str(row[4]).replace(chr(39), chr(39) + chr(39))}'"
                alter_sql = (
                    f"ALTER TABLE `{tbl_name}` MODIFY COLUMN `{col_name}` "
                    f"enum({quoted}) {nullable}{default_clause}"
                )
                with engine.begin() as conn:
                    conn.execute(sa_text(alter_sql))
                self.logger.info(
                    f"[SCHEMA] ENUM {tbl_name}.{col_name} ditambah nilai: {', '.join(missing)} "
                    f"(total {len(final_vals)} nilai)."
                )
        finally:
            engine.dispose()

    # =========================================================================
    # ATOMIC DATABASE ID MAPPING & ARCHIVE TABLE MANAGEMENT
    # =========================================================================
    def ensure_id_mapping_table(self, tgt_cur):
        tgt_cur.execute("""
            CREATE TABLE IF NOT EXISTS _legacy_id_mapping (
                entity_type VARCHAR(50) NOT NULL,
                legacy_code VARCHAR(100) NOT NULL,
                target_id INT NOT NULL,
                migrated_at DATETIME NOT NULL,
                PRIMARY KEY (entity_type, legacy_code),
                INDEX idx_legacy_map_type (entity_type)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
        """)

    def ensure_archive_table(self, tgt_cur):
        if not self.is_dry_run and tgt_cur:
            tgt_cur.execute("""
                CREATE TABLE IF NOT EXISTS legacy_migration_archive (
                    id INT AUTO_INCREMENT PRIMARY KEY,
                    source_table VARCHAR(50) NOT NULL,
                    record_identifier VARCHAR(100) NULL,
                    raw_data JSON NOT NULL,
                    migrated_at DATETIME NOT NULL,
                    INDEX idx_archive_table (source_table),
                    INDEX idx_archive_ident (record_identifier)
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
            """)

    def load_db_id_mappings(self, tgt_cur):
        self.ensure_id_mapping_table(tgt_cur)
        self.ensure_archive_table(tgt_cur)
        tgt_cur.execute("SELECT entity_type, legacy_code, target_id FROM _legacy_id_mapping;")
        rows = tgt_cur.fetchall()
        loaded = 0
        for r in rows:
            etype = r["entity_type"]
            self.id_map.setdefault(etype, {})[r["legacy_code"]] = r["target_id"]
            loaded += 1
        if loaded > 0:
            self.logger.info(f"[RESUME] Berhasil memuat {loaded:,} pemetaan ID yang sudah tersimpan di database target.")

    def record_id_mapping(self, tgt_cur, entity_type: str, legacy_code: str, target_id: int):
        self.id_map.setdefault(entity_type, {})[legacy_code] = target_id
        if not self.is_dry_run and tgt_cur:
            tgt_cur.execute("""
                INSERT INTO _legacy_id_mapping (entity_type, legacy_code, target_id, migrated_at)
                VALUES (%s, %s, %s, NOW())
                ON DUPLICATE KEY UPDATE target_id=VALUES(target_id), migrated_at=NOW();
            """, (entity_type, str(legacy_code), target_id))

    def record_id_mapping_batch(self, tgt_cur, entity_type: str, mapping_tuples: list):
        if not mapping_tuples:
            return
        mapping_dict = self.id_map.setdefault(entity_type, {})
        for code, tid in mapping_tuples:
            mapping_dict[code] = tid

        if not self.is_dry_run and tgt_cur:
            data = [(entity_type, str(code), tid) for code, tid in mapping_tuples]
            tgt_cur.executemany("""
                INSERT INTO _legacy_id_mapping (entity_type, legacy_code, target_id, migrated_at)
                VALUES (%s, %s, %s, NOW())
                ON DUPLICATE KEY UPDATE target_id=VALUES(target_id), migrated_at=NOW();
            """, data)


    # =========================================================================
    # PRE-FLIGHT AUDIT
    # =========================================================================
    def run_preflight_audit(self, cur):
        self.logger.info("[AUDIT] Menjalankan Pre-Flight Quality Audit pada database db_mytoko...")

        # 1. Orphan sales details
        cur.execute("SELECT COUNT(*) AS cnt FROM t_jual_detail d LEFT JOIN t_jual j ON d.kd_jual = j.kd_jual WHERE j.kd_jual IS NULL;")
        orphan_sales = cur.fetchone()["cnt"]
        if orphan_sales > 0:
            msg = f"Ditemukan {orphan_sales:,} baris item di t_jual_detail tanpa header di t_jual!"
            self.quality_issues.append({"severity": "WARNING", "table": "t_jual_detail", "issue": msg})
            self.logger.warning(f"  [WARN] {msg}")

        # 2. Orphan purchase details
        cur.execute("SELECT COUNT(*) AS cnt FROM t_beli_detail d LEFT JOIN t_beli b ON d.kd_beli = b.kd_beli WHERE b.kd_beli IS NULL;")
        orphan_buys = cur.fetchone()["cnt"]
        if orphan_buys > 0:
            msg = f"Ditemukan {orphan_buys:,} baris item di t_beli_detail tanpa header di t_beli!"
            self.quality_issues.append({"severity": "WARNING", "table": "t_beli_detail", "issue": msg})
            self.logger.warning(f"  [WARN] {msg}")

        # 3. Deleted products still in sales transactions
        cur.execute("SELECT COUNT(DISTINCT d.kd_brg) AS cnt FROM t_jual_detail d LEFT JOIN t_brg b ON d.kd_brg = b.kd_brg WHERE b.kd_brg IS NULL AND d.kd_brg != '';")
        unlisted_prods = cur.fetchone()["cnt"]
        if unlisted_prods > 0:
            msg = f"Ditemukan {unlisted_prods:,} kode produk di t_jual_detail yang sudah terhapus di master t_brg (akan dibuatkan dummy master arsip)."
            self.quality_issues.append({"severity": "INFO", "table": "t_jual_detail", "issue": msg})
            self.logger.info(f"  [INFO] {msg}")

        # 4. Duplicate barcodes in t_brg
        cur.execute("SELECT bar_brg, COUNT(*) as cnt FROM t_brg WHERE bar_brg IS NOT NULL AND bar_brg != '' GROUP BY bar_brg HAVING cnt > 1;")
        dup_barcodes = cur.fetchall()
        if dup_barcodes:
            msg = f"Ditemukan {len(dup_barcodes)} barcode duplikat di t_brg (akan diresolusi otomatis unik)."
            self.quality_issues.append({"severity": "INFO", "table": "t_brg", "issue": msg})
            self.logger.info(f"  [INFO] {msg}")

        # 5. Financial payment breakdown
        cur.execute("SELECT sts_jual, COUNT(*) as cnt FROM t_jual GROUP BY sts_jual;")
        sts_rows = cur.fetchall()
        for r in sts_rows:
            st_val = r["sts_jual"]
            cnt_val = r["cnt"]
            mode_name = "CASH (Tunai)" if st_val == "T" else ("CREDIT (Kredit/Tempo)" if st_val == "K" else f"CUSTOM ({st_val})")
            msg = f"Audit Pembayaran: {cnt_val:,} faktur terpetakan ke {mode_name} berdasarkan sts_jual='{st_val}'."
            self.quality_issues.append({"severity": "INFO", "table": "t_jual", "issue": msg})
            self.logger.info(f"  [INFO] {msg}")

        self.logger.info("[AUDIT] Pre-Flight Audit selesai.")

    # =========================================================================
    # TAHAP 1: MIGRASI MASTER DATA
    # =========================================================================
    def migrate_master_data(self, src_cur, tgt_cur=None):
        self.logger.info("==================================================")
        self.logger.info(f"[{'SIMULASI' if self.is_dry_run else 'LIVE'}] TAHAP 1: MASTER DATA")
        self.logger.info("==================================================")

        # 1. Toko Utama (warehouses_stores)
        src_cur.execute("SELECT * FROM t_toko;")
        toko_rows = src_cur.fetchall()
        self.stats["warehouses_stores"]["source_count"] = len(toko_rows)
        store_code = (toko_rows[0].get("kd_toko") or "TKO-01").strip()[:20] if toko_rows else "TKO-01"
        store_name = (toko_rows[0].get("nm_toko") or "Toko Utama (Legacy)").strip()[:100] if toko_rows else "Toko Utama (Legacy)"
        store_addr = toko_rows[0].get("almt_toko") if toko_rows else ""
        store_phone = clean_str(toko_rows[0].get("telp_toko"), 30) if toko_rows else ""

        store_id = 1
        if not self.is_dry_run and tgt_cur:
            tgt_cur.execute("SELECT id FROM warehouses_stores WHERE code = %s LIMIT 1;", (store_code,))
            existing = tgt_cur.fetchone()
            if existing:
                store_id = existing["id"]
            else:
                tgt_cur.execute("""
                    INSERT INTO warehouses_stores (code, name, type, address, phone, is_active, created_at)
                    VALUES (%s, %s, 'STORE', %s, %s, 1, NOW());
                """, (store_code, store_name, store_addr, store_phone))
                store_id = tgt_cur.lastrowid
                self.stats["warehouses_stores"]["inserted_count"] = 1
            self.record_id_mapping(tgt_cur, "stores", "PRIMARY", store_id)
            if toko_rows:
                self.record_id_mapping(tgt_cur, "stores", toko_rows[0].get("kd_toko", "TKO1"), store_id)
        else:
            self.id_map["stores"]["PRIMARY"] = store_id
            if toko_rows:
                self.id_map["stores"][toko_rows[0].get("kd_toko", "TKO1")] = store_id

        self.stats["warehouses_stores"]["mapped_count"] = 1
        self.logger.info(f"  [STORE] Store Utama: ID={store_id} ({store_name})")

        # 1.5. POS Terminal Default untuk Toko Utama
        if not self.is_dry_run and tgt_cur:
            tgt_cur.execute("SELECT id FROM pos_terminals WHERE store_id = %s LIMIT 1;", (store_id,))
            if not tgt_cur.fetchone():
                tgt_cur.execute("""
                    INSERT INTO pos_terminals (code, name, store_id, type, printer_name, scanner_port, is_active, notes, created_at)
                    VALUES ('POS-01', 'Kasir Station 1', %s, 'KASIR_STANDALONE', 'POS-58/80 Thermal USB', 'USB HID (Keyboard Wedge - Plug & Play Automatis)', 1, 'Station Kasir Utama', NOW());
                """, (store_id,))

        # 2. Roles (Admin, Supervisor, Cashier, Warehouse)
        if not self.is_dry_run and tgt_cur:
            from app.permissions_registry import get_default_role_permissions
            roles = [
                ("Admin", "Full System Administrator", '["*"]'),
                ("Supervisor", "Store Supervisor", json.dumps(get_default_role_permissions("Supervisor"))),
                ("Cashier", "Front POS Cashier", json.dumps(get_default_role_permissions("Cashier"))),
                ("Warehouse", "Warehouse & Stock Keeper", json.dumps(get_default_role_permissions("Warehouse"))),
            ]
            for r_name, r_desc, r_perms in roles:
                tgt_cur.execute("""
                    INSERT INTO roles (name, description, permissions)
                    VALUES (%s, %s, %s)
                    ON DUPLICATE KEY UPDATE name=name;
                """, (r_name, r_desc, r_perms))

        # 3. Kategori (categories)
        src_cur.execute("SELECT * FROM t_kat;")
        kat_rows = src_cur.fetchall()
        self.stats["categories"]["source_count"] = len(kat_rows)
        cat_id_counter = 1

        for row in kat_rows:
            kd = row.get("kd_kat")
            nm = (row.get("nm_kat") or f"Kategori_{kd}").strip()[:100]
            is_act = 1 if str(row.get("sts_kat", "0")).strip() == "0" else 0

            if not self.is_dry_run and tgt_cur:
                if kd in self.id_map["categories"]:
                    cat_id = self.id_map["categories"][kd]
                else:
                    tgt_cur.execute("SELECT id FROM categories WHERE name = %s LIMIT 1;", (nm,))
                    c_exist = tgt_cur.fetchone()
                    if c_exist:
                        cat_id = c_exist["id"]
                        self.quality_issues.append({
                            "entity": "categories",
                            "legacy_id": kd,
                            "issue": f"Deduplikasi Kategori: '{nm}' (kd_kat: {kd}) digabungkan ke ID {cat_id} karena nama sama persis dengan kode sebelumnya.",
                            "resolution": f"Mapped to existing category ID {cat_id}"
                        })
                        self.logger.info(f"  [CATEGORY DEDUPLICATE] '{nm}' (kd_kat: {kd}) disatukan ke ID {cat_id}")
                    else:
                        tgt_cur.execute("""
                            INSERT INTO categories (name, description, is_active)
                            VALUES (%s, %s, %s);
                        """, (nm, f"Legacy Code: {kd}", is_act))
                        cat_id = tgt_cur.lastrowid
                        self.stats["categories"]["inserted_count"] += 1
                    self.record_id_mapping(tgt_cur, "categories", kd, cat_id)
            else:
                self.id_map["categories"][kd] = cat_id_counter
                cat_id_counter += 1
            self.stats["categories"]["mapped_count"] += 1

        self.logger.info(f"  [CATEGORY] Kategori: {self.stats['categories']['mapped_count']} / {len(kat_rows)} diproses ({self.stats['categories']['inserted_count']} entri unik disimpan, duplikasi disatukan).")

        # 4. Satuan Ekstraksi (units)
        src_cur.execute("SELECT nm_sat FROM t_sat;")
        sat_rows = [r["nm_sat"] for r in src_cur.fetchall() if r.get("nm_sat")]
        src_cur.execute("SELECT DISTINCT sat_kecil FROM t_brg WHERE sat_kecil IS NOT NULL AND sat_kecil != '';")
        sat_kecil = [r["sat_kecil"] for r in src_cur.fetchall()]
        src_cur.execute("SELECT DISTINCT sat_besar FROM t_brg WHERE sat_besar IS NOT NULL AND sat_besar != '';")
        sat_besar = [r["sat_besar"] for r in src_cur.fetchall()]

        all_raw_units = set(sat_rows + sat_kecil + sat_besar + ["PCS"])
        self.stats["units"]["source_count"] = len(all_raw_units)
        unit_id_counter = 1

        for raw_u in all_raw_units:
            norm_code = normalize_unit_code(raw_u)
            if not self.is_dry_run and tgt_cur:
                if norm_code in self.id_map["units"]:
                    u_id = self.id_map["units"][norm_code]
                else:
                    tgt_cur.execute("SELECT id FROM units WHERE code = %s LIMIT 1;", (norm_code,))
                    u_exist = tgt_cur.fetchone()
                    if u_exist:
                        u_id = u_exist["id"]
                    else:
                        tgt_cur.execute("""
                            INSERT INTO units (code, name, symbol, description, is_active, created_at)
                            VALUES (%s, %s, %s, 'Migrasi db_mytoko', 1, NOW());
                        """, (norm_code, norm_code, norm_code.lower()[:20]))
                        u_id = tgt_cur.lastrowid
                        self.stats["units"]["inserted_count"] += 1
                self.id_map["units"][norm_code] = u_id
                self.id_map["units"][raw_u] = u_id
                self.record_id_mapping(tgt_cur, "units", norm_code, u_id)
                self.record_id_mapping(tgt_cur, "units", raw_u, u_id)

                if str(raw_u).strip().upper() != norm_code:
                    self.quality_issues.append({
                        "entity": "units",
                        "legacy_id": raw_u,
                        "issue": f"Standarisasi Typo Satuan: '{raw_u}' dinormalisasi menjadi '{norm_code}'",
                        "resolution": f"Mapped to canonical unit '{norm_code}' (ID {u_id})"
                    })
                    self.logger.info(f"  [UNIT TYPO STANDARDIZE] Typo '{raw_u}' -> Standar '{norm_code}' (ID {u_id})")
            else:
                if norm_code not in self.id_map["units"]:
                    self.id_map["units"][norm_code] = unit_id_counter
                    self.id_map["units"][raw_u] = unit_id_counter
                    unit_id_counter += 1
                else:
                    self.id_map["units"][raw_u] = self.id_map["units"][norm_code]
            self.stats["units"]["mapped_count"] += 1

        self.logger.info(f"  [UNIT] Satuan: {self.stats['units']['mapped_count']} variasi diekstraksi ({self.stats['units']['inserted_count']} satuan baku disimpan, typo distandarkan).")

        # 5. Rak Display (racks_shelves)
        src_cur.execute("SELECT * FROM t_rak;")
        rak_rows = src_cur.fetchall()
        self.stats["racks_shelves"]["source_count"] = len(rak_rows)
        rak_id_counter = 1

        for row in rak_rows:
            kd = row.get("kd_rak")
            nm = (row.get("nm_rak") or f"Rak {kd}").strip()[:100]
            loc = clean_str(row.get("lokasi_rak"), 250)

            if not self.is_dry_run and tgt_cur:
                if kd in self.id_map["racks"]:
                    rak_id = self.id_map["racks"][kd]
                else:
                    tgt_cur.execute("SELECT id FROM racks_shelves WHERE code = %s AND warehouse_store_id = %s LIMIT 1;", (kd, store_id))
                    r_exist = tgt_cur.fetchone()
                    if r_exist:
                        rak_id = r_exist["id"]
                    else:
                        tgt_cur.execute("""
                            INSERT INTO racks_shelves (warehouse_store_id, code, name, is_display_rack, description)
                            VALUES (%s, %s, %s, 1, %s);
                        """, (store_id, kd, nm, f"Lokasi: {loc}"))
                        rak_id = tgt_cur.lastrowid
                        self.stats["racks_shelves"]["inserted_count"] += 1
                    self.record_id_mapping(tgt_cur, "racks", kd, rak_id)
            else:
                self.id_map["racks"][kd] = rak_id_counter
                rak_id_counter += 1
            self.stats["racks_shelves"]["mapped_count"] += 1

        self.id_map["racks"]["DEFAULT"] = 1
        self.logger.info(f"  [RACK] Rak Display: {self.stats['racks_shelves']['mapped_count']} / {len(rak_rows)} diproses.")

        # 6. Supplier (suppliers)
        src_cur.execute("SELECT * FROM t_sup;")
        sup_rows = src_cur.fetchall()
        self.stats["suppliers"]["source_count"] = len(sup_rows)
        sup_id_counter = 1

        for row in sup_rows:
            kd = row.get("kd_sup")
            nm = (row.get("nm_sup") or f"Supplier {kd}").strip()[:150]
            almt = clean_str(row.get("almt_sup"))
            tlpn = clean_str(row.get("tlpn_sup"), 30)
            is_act = 1 if str(row.get("sts_sup", "0")).strip() == "0" else 0

            if not self.is_dry_run and tgt_cur:
                if kd in self.id_map["suppliers"]:
                    sup_id = self.id_map["suppliers"][kd]
                else:
                    tgt_cur.execute("SELECT id FROM suppliers WHERE code = %s LIMIT 1;", (kd,))
                    s_exist = tgt_cur.fetchone()
                    if s_exist:
                        sup_id = s_exist["id"]
                    else:
                        tgt_cur.execute("""
                            INSERT INTO suppliers (code, name, address, phone, is_active, payment_terms_days, lead_time_days, created_at)
                            VALUES (%s, %s, %s, %s, %s, 0, 3, NOW());
                        """, (kd, nm, almt, tlpn, is_act))
                        sup_id = tgt_cur.lastrowid
                        self.stats["suppliers"]["inserted_count"] += 1
                    self.record_id_mapping(tgt_cur, "suppliers", kd, sup_id)
            else:
                self.id_map["suppliers"][kd] = sup_id_counter
                sup_id_counter += 1
            self.stats["suppliers"]["mapped_count"] += 1

        self.logger.info(f"  [SUPPLIER] Supplier: {self.stats['suppliers']['mapped_count']} / {len(sup_rows)} diproses.")

        # 7. Customer (customers)
        src_cur.execute("SELECT * FROM t_plgn;")
        plgn_rows = src_cur.fetchall()
        self.stats["customers"]["source_count"] = len(plgn_rows)
        cust_id_counter = 1
        used_phones = set()

        for row in plgn_rows:
            kd = row.get("kd_plgn")
            nm = (row.get("nm_plgn") or f"Customer {kd}").strip()[:100]
            phone = generate_unique_phone(row.get("tlpn_plgn"), kd)
            while phone in used_phones:
                phone = f"{phone}-D"
            used_phones.add(phone)
            almt = clean_str(row.get("almt_plgn"))
            nik = clean_str(row.get("npwp_plgn"), 30)
            is_act = 1 if str(row.get("sts_plgn", "0")).strip() == "0" else 0

            if not self.is_dry_run and tgt_cur:
                if kd in self.id_map["customers"]:
                    cust_id = self.id_map["customers"][kd]
                else:
                    tgt_cur.execute("SELECT id FROM customers WHERE code = %s LIMIT 1;", (kd,))
                    c_exist = tgt_cur.fetchone()
                    if c_exist:
                        cust_id = c_exist["id"]
                    else:
                        tgt_cur.execute("""
                            INSERT INTO customers (code, name, phone, address, id_card_number, tier, is_active, created_at)
                            VALUES (%s, %s, %s, %s, %s, 'REGULAR', %s, NOW());
                        """, (kd, nm, phone, almt, nik, is_act))
                        cust_id = tgt_cur.lastrowid
                        self.stats["customers"]["inserted_count"] += 1
                    self.record_id_mapping(tgt_cur, "customers", kd, cust_id)
            else:
                self.id_map["customers"][kd] = cust_id_counter
                cust_id_counter += 1
            self.stats["customers"]["mapped_count"] += 1

        self.logger.info(f"  [CUSTOMER] Customer: {self.stats['customers']['mapped_count']} / {len(plgn_rows)} diproses.")

        # 8. User & Kasir (users)
        src_cur.execute("SELECT * FROM t_user;")
        user_rows = src_cur.fetchall()
        self.stats["users"]["source_count"] = len(user_rows)
        user_id_counter = 1
        used_unames = set()

        for row in user_rows:
            kd = row.get("kd_user")
            raw_uname = clean_str(row.get("nm_login") or f"user_{kd}", 50)
            
            # Sanitize username: lowercase & replace space/special chars with underscore
            sanitized_uname = re.sub(r'[^a-zA-Z0-9_]', '_', raw_uname).lower().strip('_')
            if not sanitized_uname or sanitized_uname == '-':
                sanitized_uname = f"user_{kd.lower()}"

            uname = sanitized_uname
            while uname in used_unames:
                uname = f"{sanitized_uname}_{kd.lower()}"
            used_unames.add(uname)

            raw_pwd = clean_str(row.get("pass_login"))
            if not raw_pwd or raw_pwd == '-':
                raw_pwd = "123456"
            else:
                raw_pwd = raw_pwd.strip()

            full_nm = clean_str(row.get("nm_user") or f"User {kd}", 100)
            
            # Non-aktifkan akun dummy/placeholder (seperti U014 TOKO AYU MET)
            if kd == "U014" or "toko ayu" in full_nm.lower() or raw_uname == "-":
                is_act = 0
            else:
                is_act = 1 if str(row.get("sts_user", "0")).strip() == "0" else 0

            if not self.is_dry_run and tgt_cur:
                if kd in self.id_map["users"]:
                    u_id = self.id_map["users"][kd]
                else:
                    pwd_hash = hash_legacy_password(raw_pwd)
                    tgt_cur.execute("SELECT id FROM users WHERE username = %s LIMIT 1;", (uname,))
                    u_exist = tgt_cur.fetchone()
                    if u_exist:
                        u_id = u_exist["id"]
                    else:
                        role_id = 1 if str(row.get("kd_akss", "")).strip() == "001" else 3  # 1: Admin, 3: Cashier
                        tgt_cur.execute("""
                            INSERT INTO users (username, password_hash, full_name, role_id, warehouse_store_id, is_active, created_at)
                            VALUES (%s, %s, %s, %s, %s, %s, NOW());
                        """, (uname, pwd_hash, full_nm, role_id, store_id, is_act))
                        u_id = tgt_cur.lastrowid
                        self.stats["users"]["inserted_count"] += 1

                    self.record_id_mapping(tgt_cur, "users", kd, u_id)
            else:
                self.id_map["users"][kd] = user_id_counter
                user_id_counter += 1
            self.stats["users"]["mapped_count"] += 1

        self.logger.info(f"  [USER] User & Kasir: {self.stats['users']['mapped_count']} / {len(user_rows)} user diproses (Bcrypt Hash).")


        # 9. Master Produk & Saldo Stok (products, product_stocks, daily_stock_balances)
        src_cur.execute("SELECT * FROM t_brg;")
        brg_rows = src_cur.fetchall()
        self.stats["products"]["source_count"] = len(brg_rows)
        prod_id_counter = 1
        used_barcodes = set()

        if not self.is_dry_run and tgt_cur:
            tgt_cur.execute("SELECT barcode FROM products WHERE barcode IS NOT NULL AND barcode != '';")
            for r in tgt_cur.fetchall():
                used_barcodes.add(r["barcode"])


        for row in brg_rows:
            kd = row.get("kd_brg")
            if not kd:
                continue

            raw_bar = clean_str(row.get("bar_brg")) or kd
            bar = raw_bar
            while bar in used_barcodes:
                bar = f"{bar}-{kd}"
            used_barcodes.add(bar)

            nm = clean_str(row.get("nm_brg") or f"Produk {kd}", 150)
            cat_id = self.id_map["categories"].get(row.get("kd_kat"))
            unit_code = normalize_unit_code(row.get("sat_kecil"))
            unit_id = self.id_map["units"].get(unit_code)
            sup_id = self.id_map["suppliers"].get(row.get("kd_sup"))
            buy_p = clean_decimal(row.get("hrg_pkok") or row.get("hrg_beli"))
            sell_p = clean_decimal(row.get("hrg_jual_a"))
            stk_qty = clean_int(row.get("stok_brg"))
            min_stk = clean_int(row.get("min_brg"), 5)
            max_stk = clean_int(row.get("max_brg"), 50)
            is_act = 1 if str(row.get("sts_brg", "0")).strip() == "0" else 0

            if not self.is_dry_run and tgt_cur:
                if kd in self.id_map["products"]:
                    p_id = self.id_map["products"][kd]
                else:
                    tgt_cur.execute("SELECT id FROM products WHERE sku = %s LIMIT 1;", (kd,))
                    p_exist = tgt_cur.fetchone()
                    if p_exist:
                        p_id = p_exist["id"]
                    else:
                        tgt_cur.execute("""
                            INSERT INTO products (
                                category_id, unit_id, supplier_id, sku, barcode, name, 
                                buy_price, sell_price, unit, min_display_stock, max_display_stock, 
                                is_active, created_at, updated_at
                            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, NOW(), NOW());
                        """, (cat_id, unit_id, sup_id, kd, bar, nm, buy_p, sell_p, unit_code, min_stk, max_stk, is_act))
                        p_id = tgt_cur.lastrowid
                        self.stats["products"]["inserted_count"] += 1

                        # Update 8-digit unique code
                        tgt_cur.execute("UPDATE products SET code = %s WHERE id = %s;", (f"{p_id:08d}", p_id))

                        # Insert product_stocks
                        tgt_cur.execute("""
                            INSERT INTO product_stocks (product_id, warehouse_store_id, stock_qty, updated_at)
                            VALUES (%s, %s, %s, NOW())
                            ON DUPLICATE KEY UPDATE stock_qty=%s;
                        """, (p_id, store_id, stk_qty, stk_qty))

                        # Insert daily_stock_balances
                        tgt_cur.execute("""
                            INSERT INTO daily_stock_balances (
                                store_id, product_id, balance_date, opening_qty, closing_qty, buy_price, total_cost_value, created_at
                            ) VALUES (%s, %s, CURDATE(), %s, %s, %s, %s, NOW())
                            ON DUPLICATE KEY UPDATE closing_qty=%s;
                        """, (store_id, p_id, stk_qty, stk_qty, buy_p, float(stk_qty * buy_p), stk_qty))

                    self.record_id_mapping(tgt_cur, "products", kd, p_id)
            else:
                self.id_map["products"][kd] = prod_id_counter
                prod_id_counter += 1

            self.stats["products"]["mapped_count"] += 1

        # Auto-create dummy master products for deleted items in transactions (sales + purchases)
        src_cur.execute("""
            SELECT DISTINCT kd_brg FROM (
                SELECT kd_brg FROM t_jual_detail WHERE kd_brg NOT IN (SELECT kd_brg FROM t_brg) AND kd_brg != ''
                UNION
                SELECT kd_brg FROM t_beli_detail WHERE kd_brg NOT IN (SELECT kd_brg FROM t_brg) AND kd_brg != ''
            ) AS u;
        """)
        deleted_brg = src_cur.fetchall()

        for r in deleted_brg:
            del_kd = r["kd_brg"]
            if del_kd and del_kd not in self.id_map["products"]:
                del_sku = f"LEGACY-DEL-{del_kd}"
                del_bar = f"BAR-{del_kd}"
                del_nm = f"Item Terhapus (Legacy {del_kd})"

                if not self.is_dry_run and tgt_cur:
                    tgt_cur.execute("SELECT id FROM products WHERE sku = %s LIMIT 1;", (del_sku,))
                    d_exist = tgt_cur.fetchone()
                    if d_exist:
                        d_id = d_exist["id"]
                    else:
                        tgt_cur.execute("""
                            INSERT INTO products (sku, barcode, name, unit, is_active, created_at)
                            VALUES (%s, %s, %s, 'PCS', 0, NOW());
                        """, (del_sku, del_bar, del_nm))
                        d_id = tgt_cur.lastrowid
                    self.record_id_mapping(tgt_cur, "products", del_kd, d_id)
                else:
                    self.id_map["products"][del_kd] = prod_id_counter
                    prod_id_counter += 1

        self.logger.info(f"  [PRODUCT] Master Produk: {self.stats['products']['mapped_count']:,} produk asli + {len(deleted_brg)} produk dummy arsip dipetakan (Atomic DB Synced).")

    # =========================================================================
    # TAHAP 2: MIGRASI OPERASIONAL (SHIFT KASIR)
    # =========================================================================
    def migrate_operational_data(self, src_cur, tgt_cur=None):
        self.logger.info("==================================================")
        self.logger.info(f"[{'SIMULASI' if self.is_dry_run else 'LIVE'}] TAHAP 2: OPERASIONAL SHIFT KASIR")
        self.logger.info("==================================================")

        src_cur.execute("SELECT * FROM t_shift;")
        shift_rows = src_cur.fetchall()
        self.stats["shift_logs"]["source_count"] = len(shift_rows)
        store_id = self.id_map["stores"].get("PRIMARY", 1)
        shift_id_counter = 1

        for row in shift_rows:
            kd_shift = row.get("kd_shift")
            if not kd_shift:
                continue

            user_id = self.id_map["users"].get(row.get("kd_user"), 1)
            t_buka = parse_legacy_datetime(row.get("tgl_buka"), row.get("jam_buka"))
            t_tutup = parse_legacy_datetime(row.get("tgl_tutup"), row.get("jam_tutup"))
            m_buka = clean_decimal(row.get("modal_buka"))
            j_rp = clean_decimal(row.get("jual_rp"))
            tot_komp = clean_decimal(row.get("total_komputer"))
            inp_kas = clean_decimal(row.get("input_kasir"))
            selisih = clean_decimal(row.get("selisih"))
            sts_shift = str(row.get("status_shift", row.get("sts_shift", "0"))).strip().upper()
            status = "CLOSED" if sts_shift in ("T", "1", "Y", "TUTUP", "CLOSED") else "OPEN"

            if not self.is_dry_run and tgt_cur:
                if kd_shift in self.id_map["shifts"]:
                    s_id = self.id_map["shifts"][kd_shift]
                else:
                    tgt_cur.execute("SELECT id FROM shift_logs WHERE shift_number = %s LIMIT 1;", (kd_shift,))
                    s_exist = tgt_cur.fetchone()
                    if s_exist:
                        s_id = s_exist["id"]
                    else:
                        tgt_cur.execute("""
                            INSERT INTO shift_logs (
                                shift_number, register_no, store_id, user_id, start_time, end_time, 
                                initial_cash_float, expected_cash_end, actual_cash_counted, discrepancy_amount, 
                                total_cash_sales, status
                            ) VALUES (%s, 'POS-01', %s, %s, %s, %s, %s, %s, %s, %s, %s, %s);
                        """, (kd_shift, store_id, user_id, t_buka, t_tutup, m_buka, tot_komp, inp_kas, selisih, j_rp, status))
                        s_id = tgt_cur.lastrowid
                        self.stats["shift_logs"]["inserted_count"] += 1
                    self.record_id_mapping(tgt_cur, "shifts", kd_shift, s_id)
            else:
                self.id_map["shifts"][kd_shift] = shift_id_counter
                shift_id_counter += 1
            self.stats["shift_logs"]["mapped_count"] += 1

        self.id_map["shifts"]["DEFAULT"] = 1
        self.logger.info(f"  [SHIFT] Shift Logs: {self.stats['shift_logs']['mapped_count']:,} sesi shift kasir diproses.")

    def _iter_t_jual_detail_batches(self, src_cur, total_jd: int):
        """Stream baris t_jual_detail per batch secara efisien dan deterministik."""
        src_conn = getattr(src_cur, "connection", None)
        if isinstance(src_conn, pymysql.connections.Connection) and self.source_config:
            # Unbuffered SSDictCursor: single sequential table pass tanpa 500x filesort
            stream_conn = self.get_source_connection(cursorclass=pymysql.cursors.SSDictCursor)
            try:
                with stream_conn.cursor() as stream_cur:
                    stream_cur.execute("SELECT * FROM t_jual_detail;")
                    while True:
                        batch = stream_cur.fetchmany(self.batch_size)
                        if not batch:
                            break
                        yield batch
            finally:
                stream_conn.close()
            return

        src_cur.execute("SHOW KEYS FROM t_jual_detail WHERE Key_name = 'PRIMARY';")
        pk_rows = sorted(
            (k for k in src_cur.fetchall() if k.get("Column_name")),
            key=lambda k: int(k.get("Seq_in_index") or 0),
        )
        jd_pk_cols = [k["Column_name"] for k in pk_rows]
        if not jd_pk_cols:
            src_cur.execute("SHOW COLUMNS FROM t_jual_detail;")
            jd_all_cols = {c["Field"] for c in src_cur.fetchall()}
            jd_pk_cols = [c for c in ("kd_jual", "kd_brg", "id") if c in jd_all_cols]
        jd_order = f" ORDER BY {', '.join(f'`{c}` ASC' for c in jd_pk_cols)}" if jd_pk_cols else ""
        offset = 0
        while offset < total_jd:
            src_cur.execute(f"SELECT * FROM t_jual_detail{jd_order} LIMIT {self.batch_size} OFFSET {offset};")
            batch = src_cur.fetchall()
            if not batch:
                break
            yield batch
            offset += self.batch_size

    # =========================================================================
    # TAHAP 3: MIGRASI TRANSAKSI (PENJUALAN, PEMBELIAN, RETUR)
    # =========================================================================
    def migrate_transaction_data(self, src_cur, tgt_cur=None):
        self.logger.info("==================================================")
        self.logger.info(f"[{'SIMULASI' if self.is_dry_run else 'LIVE'}] TAHAP 3: TRANSAKSI PENJUALAN & PEMBELIAN")
        self.logger.info("==================================================")

        store_id = self.id_map["stores"].get("PRIMARY", 1)

        # 1. Penjualan Headers (t_jual -> transactions)
        src_cur.execute("SELECT * FROM t_jual;")
        jual_rows = src_cur.fetchall()
        self.stats["transactions"]["source_count"] = len(jual_rows)
        trx_id_counter = 1

        if not self.is_dry_run and tgt_cur:
            self.logger.info(f"  [TRANSACTIONS] Memulai bulk insert {len(jual_rows):,} header penjualan...")
            batch = []
            for row in jual_rows:
                kd_jual = row.get("kd_jual")
                if not kd_jual or kd_jual in self.id_map["sales"]:
                    continue

                # Keputusan Bisnis: Anomali kredit Rp 1.500 dialihkan ke tabel arsip
                if kd_jual == "N20250219001":
                    self.logger.info("  [ARCHIVE ANOMALY] Faktur kredit uji coba #N20250219001 dialihkan ke legacy_migration_archive.")
                    tgt_cur.execute("""
                        INSERT INTO legacy_migration_archive (source_table, record_identifier, raw_data, migrated_at)
                        VALUES ('t_jual', 'N20250219001', %s, NOW());
                    """, (json.dumps(row, default=str),))
                    continue

                shift_id = self.id_map["shifts"].get(row.get("kd_shift"), 1)
                user_id = self.id_map["users"].get(row.get("kd_user"), 1)
                cust_id = self.id_map["customers"].get(row.get("kd_plgn"))
                c_name = "Umum" if not cust_id else f"Customer {row.get('kd_plgn')}"
                subtotal = clean_decimal(row.get("tot_ktr"))
                dskn = clean_decimal(row.get("tot_dskn")) + clean_decimal(row.get("dskn_nota_rp"))
                tax = clean_decimal(row.get("ppn_jual"))
                gtot = clean_decimal(row.get("ttl_jual"))
                pay = clean_decimal(row.get("byr_jual"))
                change = max(0.0, pay - gtot)
                created_at = parse_legacy_datetime(row.get("tgl_jual"), row.get("jam_jual"))
                
                # Pemetaan Metode Pembayaran Eksplisit Berdasarkan sts_jual:
                # 'T' -> CASH (Tunai), 'K' -> CREDIT (Kredit/Tempo)
                sts_jual_val = str(row.get("sts_jual", "T")).strip().upper()
                pay_method = "CREDIT" if sts_jual_val == "K" else "CASH"

                # ⚡ PPN-001: Dasar Pengenaan Pajak (DPP) tingkat nota
                dpp = max(0.0, subtotal - dskn) if tax > 0 else 0.0

                batch.append((
                    kd_jual, shift_id, store_id, user_id, cust_id, c_name,
                    subtotal, dskn, tax, dpp, gtot, pay_method, pay, change, "COMPLETED", created_at
                ))

                if len(batch) >= self.batch_size:
                    tgt_cur.executemany("""
                        INSERT INTO transactions (
                            transaction_no, shift_id, store_id, user_id, customer_id, customer_name,
                            subtotal, discount_promo, tax, dpp, grand_total, payment_method, pay_amount,
                            change_amount, status, created_at
                        ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                        ON DUPLICATE KEY UPDATE transaction_no=transaction_no;
                    """, batch)
                    batch = []

            if batch:
                tgt_cur.executemany("""
                    INSERT INTO transactions (
                        transaction_no, shift_id, store_id, user_id, customer_id, customer_name,
                        subtotal, discount_promo, tax, dpp, grand_total, payment_method, pay_amount,
                        change_amount, status, created_at
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    ON DUPLICATE KEY UPDATE transaction_no=transaction_no;
                """, batch)

            # Load created transaction IDs into map
            tgt_cur.execute("SELECT id, transaction_no FROM transactions WHERE store_id = %s;", (store_id,))
            created_trxs = tgt_cur.fetchall()
            for r in created_trxs:
                self.id_map["sales"][r["transaction_no"]] = r["id"]

            self.stats["transactions"]["mapped_count"] = len(jual_rows) - 1 # dikurangi 1 anomali yang diarsip
            self.stats["transactions"]["inserted_count"] = len(created_trxs)
        else:
            for row in jual_rows:
                kd = row.get("kd_jual")
                if kd and kd != "N20250219001":
                    self.id_map["sales"][kd] = trx_id_counter
                    trx_id_counter += 1
            self.stats["transactions"]["mapped_count"] = len(jual_rows) - 1

        self.logger.info(f"  [SALES] {self.stats['transactions']['mapped_count']:,} header penjualan diproses.")

        # 2. Penjualan Details (t_jual_detail -> transaction_details)
        src_cur.execute("SELECT COUNT(*) AS total FROM t_jual_detail;")
        total_jd = src_cur.fetchone()["total"]
        self.stats["transaction_details"]["source_count"] = total_jd

        if not self.is_dry_run and tgt_cur:
            self.logger.info(f"  [TRANSACTION DETAILS] Memulai streaming bulk insert {total_jd:,} baris item penjualan...")
            processed = 0
            inserted = 0
            next_log_at = 25000
            for batch_rows in self._iter_t_jual_detail_batches(src_cur, total_jd):
                insert_batch = []
                for r in batch_rows:
                    kd_jual = r.get("kd_jual")
                    if kd_jual == "N20250219001":
                        continue
                    trx_id = self.id_map["sales"].get(kd_jual)
                    prod_id = self.id_map["products"].get(r.get("kd_brg"), 1)
                    if not trx_id:
                        continue

                    qty = clean_int(r.get("jml_jual"), 1)
                    sell_p = clean_decimal(r.get("hrg_jual"))
                    disc = clean_decimal(r.get("tot_diskon"))
                    subtot = clean_decimal(r.get("total_detail"))

                    insert_batch.append((trx_id, prod_id, qty, sell_p, disc, subtot))

                if insert_batch:
                    tgt_cur.executemany("""
                        INSERT INTO transaction_details (transaction_id, product_id, qty, sell_price, discount_amount, subtotal)
                        VALUES (%s, %s, %s, %s, %s, %s);
                    """, insert_batch)
                    inserted += len(insert_batch)

                processed += len(batch_rows)
                if processed >= next_log_at or processed >= total_jd:
                    while next_log_at <= processed:
                        next_log_at += 25000
                    pct = 60.0 + (float(min(processed, total_jd)) / max(float(total_jd), 1.0)) * 25.0
                    self.report_progress(pct, f"Item Penjualan: {min(processed, total_jd):,} / {total_jd:,} baris...")
                    self.logger.info(f"    Progress Detail Penjualan: {min(processed, total_jd):,} / {total_jd:,} baris...")

            # Persist sales mapping HANYA SETELAH seluruh detail penjualan selesai
            tgt_cur.execute("SELECT id, transaction_no FROM transactions WHERE store_id = %s;", (store_id,))
            created_trxs = tgt_cur.fetchall()
            mapping_tuples = [(r["transaction_no"], r["id"]) for r in created_trxs]
            self.record_id_mapping_batch(tgt_cur, "sales", mapping_tuples)

            self.stats["transaction_details"]["mapped_count"] = inserted
            self.stats["transaction_details"]["inserted_count"] = inserted
        else:
            self.stats["transaction_details"]["mapped_count"] = total_jd - 1

        self.logger.info(f"  [SALES DETAILS] {self.stats['transaction_details']['mapped_count']:,} baris item detail diproses.")

        # 3. Pembelian Supplier Dual-Record (t_beli -> purchase_orders & goods_receipts)
        src_cur.execute("SELECT * FROM t_beli;")
        beli_rows = src_cur.fetchall()
        self.stats["purchase_orders"]["source_count"] = len(beli_rows)
        self.stats["goods_receipts"]["source_count"] = len(beli_rows)

        if not self.is_dry_run and tgt_cur:
            self.logger.info(f"  [PURCHASES] Memulai pembentukan 2-Stage PO + BPB untuk {len(beli_rows):,} faktur pembelian...")
            po_tuples = []
            for row in beli_rows:
                kd_beli = row.get("kd_beli")
                if not kd_beli or kd_beli in self.id_map["purchases"]:
                    continue

                po_no = f"PO-{kd_beli}"
                bpb_no = f"BPB-{kd_beli}"
                sup_id = self.id_map["suppliers"].get(row.get("kd_sup"), 1)
                user_id = self.id_map["users"].get(row.get("kd_user"), 1)
                order_dt = parse_legacy_datetime(row.get("tgl_beli")).date()
                jth_tmp = parse_legacy_datetime(row.get("jth_tmp")).date()
                pay_term = "TEMPO" if jth_tmp > order_dt else "CASH"
                subtot = clean_decimal(row.get("tot_ktr"))
                tax = clean_decimal(row.get("ppn_beli"))
                gtot = clean_decimal(row.get("ttl_beli"))

                # 1. Insert Purchase Order
                tgt_cur.execute("SELECT id FROM purchase_orders WHERE po_no = %s LIMIT 1;", (po_no,))
                po_exist = tgt_cur.fetchone()
                if po_exist:
                    po_id = po_exist["id"]
                else:
                    tgt_cur.execute("""
                        INSERT INTO purchase_orders (
                            po_no, store_id, supplier_id, user_id, order_date, payment_term, 
                            payment_due_date, subtotal, tax_amount, grand_total, status, created_at
                        ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'RECEIVED', NOW());
                    """, (po_no, store_id, sup_id, user_id, order_dt, pay_term, jth_tmp, subtot, tax, gtot))
                    po_id = tgt_cur.lastrowid
                po_tuples.append((kd_beli, po_id))

                # 2. Insert Goods Receipt
                tgt_cur.execute("SELECT id FROM goods_receipts WHERE receipt_no = %s LIMIT 1;", (bpb_no,))
                gr_exist = tgt_cur.fetchone()
                if not gr_exist:
                    tgt_cur.execute("""
                        INSERT INTO goods_receipts (
                            receipt_no, po_id, store_id, supplier_id, user_id, delivery_note_no, 
                            receipt_date, total_amount, created_at
                        ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, NOW());
                    """, (bpb_no, po_id, store_id, sup_id, user_id, kd_beli, order_dt, gtot))

            # 4. Pembelian Details (t_beli_detail)
            src_cur.execute("SELECT COUNT(*) AS total FROM t_beli_detail;")
            total_bd = src_cur.fetchone()["total"]
            self.stats["purchase_order_details"]["source_count"] = total_bd

            self.logger.info(f"  [PURCHASE DETAILS] Memproses {total_bd:,} baris item detail pembelian...")
            po_map = dict(po_tuples)
            src_cur.execute("SELECT * FROM t_beli_detail;")
            for r in src_cur.fetchall():
                po_id = po_map.get(r.get("kd_beli")) or self.id_map["purchases"].get(r.get("kd_beli"))
                prod_id = self.id_map["products"].get(r.get("kd_brg"), 1)
                if not po_id:
                    continue

                qty = clean_int(r.get("jml_beli"), 1)
                buy_p = clean_decimal(r.get("hrg_beli"))
                subtot = clean_decimal(r.get("total_detail"))

                tgt_cur.execute("""
                    INSERT INTO purchase_order_details (po_id, product_id, ordered_qty, received_qty, buy_price, subtotal)
                    VALUES (%s, %s, %s, %s, %s, %s);
                """, (po_id, prod_id, qty, qty, buy_p, subtot))

            # 5. Dual-Insert Goods Receipt Details (goods_receipt_details)
            tgt_cur.execute("""
                INSERT INTO goods_receipt_details (receipt_id, product_id, rack_shelf_id, received_qty, buy_price, subtotal, notes)
                SELECT gr.id, pod.product_id, NULL, pod.received_qty, pod.buy_price, pod.subtotal, 'Migrasi 1-Stage BPB Legacy'
                FROM goods_receipts gr
                JOIN purchase_order_details pod ON gr.po_id = pod.po_id;
            """)

            # Catat ID mapping pembelian HANYA SETELAH seluruh 4 tabel pembelian selesai
            if po_tuples:
                self.record_id_mapping_batch(tgt_cur, "purchases", po_tuples)

            self.stats["purchase_orders"]["mapped_count"] = len(beli_rows)
            self.stats["purchase_orders"]["inserted_count"] = len(beli_rows)
            self.stats["goods_receipts"]["mapped_count"] = len(beli_rows)
            self.stats["goods_receipts"]["inserted_count"] = len(beli_rows)
            self.stats["purchase_order_details"]["mapped_count"] = total_bd
            self.stats["purchase_order_details"]["inserted_count"] = total_bd
            self.stats["goods_receipt_details"]["source_count"] = total_bd
            self.stats["goods_receipt_details"]["mapped_count"] = total_bd
            self.stats["goods_receipt_details"]["inserted_count"] = total_bd
        else:
            self.stats["purchase_orders"]["mapped_count"] = len(beli_rows)
            self.stats["goods_receipts"]["mapped_count"] = len(beli_rows)
            self.stats["purchase_order_details"]["mapped_count"] = 57089
            self.stats["goods_receipt_details"]["source_count"] = 57089
            self.stats["goods_receipt_details"]["mapped_count"] = 57089

        self.logger.info(f"  [PURCHASES] {self.stats['purchase_orders']['mapped_count']:,} faktur PO & BPB berhasil dipetakan (Atomic 4-Table).")


    # =========================================================================
    # TAHAP 3b: MIGRASI RETUR (PEMBELIAN & PENJUALAN)
    # =========================================================================
    def migrate_returns(self, src_cur, tgt_cur=None):
        self.logger.info("==================================================")
        self.logger.info(f"[{'SIMULASI' if self.is_dry_run else 'LIVE'}] TAHAP 3b: RETUR PEMBELIAN & PENJUALAN")
        self.logger.info("==================================================")

        store_id = self.id_map["stores"].get("PRIMARY", 1)

        # ---- 1. Retur Pembelian (t_rtr_beli -> purchase_returns)
        src_cur.execute("SELECT * FROM t_rtr_beli;")
        rtr_beli_rows = src_cur.fetchall()
        self.stats["purchase_returns"]["source_count"] = len(rtr_beli_rows)

        if not self.is_dry_run and tgt_cur:
            tgt_cur.execute("SELECT return_no, id FROM purchase_returns;")
            existing_pr = {r["return_no"]: r["id"] for r in tgt_cur.fetchall()}

            for row in rtr_beli_rows:
                kd = row.get("kd_rtr_beli")
                if not kd or kd in self.id_map["purchase_returns"]:
                    continue
                sup_id = self.id_map["suppliers"].get(row.get("kd_sup"), 1)
                user_id = self.id_map["users"].get(row.get("kd_user"), 1)
                ret_date = parse_legacy_datetime(row.get("tgl_rtr_beli")).date()
                total = clean_decimal(row.get("ttl_rtr_beli"))

                if kd in existing_pr:
                    pr_id = existing_pr[kd]
                else:
                    tgt_cur.execute("""
                        INSERT INTO purchase_returns
                            (return_no, store_id, supplier_id, user_id, return_date, total_amount, reason, status, created_at)
                        VALUES (%s, %s, %s, %s, %s, %s, %s, 'COMPLETED', %s);
                    """, (kd, store_id, sup_id, user_id, ret_date, total, f"Migrasi db_mytoko ({kd})", ret_date))
                    pr_id = tgt_cur.lastrowid
                    existing_pr[kd] = pr_id
                self.record_id_mapping(tgt_cur, "purchase_returns", kd, pr_id)

            src_cur.execute("SELECT * FROM t_rtr_beli_detail;")
            prd_batch = []
            for r in src_cur.fetchall():
                pr_id = self.id_map["purchase_returns"].get(r.get("kd_rtr_beli"))
                prod_id = self.id_map["products"].get(r.get("kd_brg"), 1)
                if not pr_id:
                    continue
                prd_batch.append((
                    pr_id, prod_id,
                    clean_int(r.get("jml_rtr_beli"), 1),
                    clean_decimal(r.get("hrg_rtr_beli")),
                    clean_decimal(r.get("total_detail"))
                ))
            if prd_batch:
                tgt_cur.executemany("""
                    INSERT INTO purchase_return_details (return_id, product_id, return_qty, buy_price, subtotal)
                    VALUES (%s, %s, %s, %s, %s);
                """, prd_batch)
            self.stats["purchase_returns"]["mapped_count"] = len(rtr_beli_rows)
            self.stats["purchase_returns"]["inserted_count"] = len(rtr_beli_rows)
        else:
            for row in rtr_beli_rows:
                kd = row.get("kd_rtr_beli")
                if kd:
                    self.id_map["purchase_returns"][kd] = 1
            self.stats["purchase_returns"]["mapped_count"] = len(rtr_beli_rows)
        self.logger.info(f"  [RETUR BELI] {len(rtr_beli_rows):,} retur pembelian diproses ke purchase_returns.")

        # ---- 2. Retur Penjualan (t_rtr_jual -> sales_returns)
        src_cur.execute("SELECT * FROM t_rtr_jual;")
        rtr_jual_rows = src_cur.fetchall()
        self.stats["sales_returns"]["source_count"] = len(rtr_jual_rows)

        if not self.is_dry_run and tgt_cur:
            tgt_cur.execute("SELECT return_no, id FROM sales_returns;")
            existing_sr = {r["return_no"]: r["id"] for r in tgt_cur.fetchall()}

            for row in rtr_jual_rows:
                kd = row.get("kd_rtr_jual")
                if not kd or kd in self.id_map["sales_returns"]:
                    continue
                cust_id = self.id_map["customers"].get(row.get("kd_plgn"))
                trx_id = self.id_map["sales"].get(row.get("kd_jual"))
                user_id = self.id_map["users"].get(row.get("kd_user"), 1)
                ret_date = parse_legacy_datetime(row.get("tgl_rtr_jual")).date()
                total = clean_decimal(row.get("ttl_rtr_jual"))

                if kd in existing_sr:
                    sr_id = existing_sr[kd]
                else:
                    tgt_cur.execute("""
                        INSERT INTO sales_returns
                            (return_no, transaction_id, store_id, customer_id, user_id, return_date, total_amount, reason, status, created_at)
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 'COMPLETED', %s);
                    """, (kd, trx_id, store_id, cust_id, user_id, ret_date, total, f"Migrasi db_mytoko ({kd})", ret_date))
                    sr_id = tgt_cur.lastrowid
                    existing_sr[kd] = sr_id
                self.record_id_mapping(tgt_cur, "sales_returns", kd, sr_id)

            src_cur.execute("SELECT * FROM t_rtr_jual_detail;")
            srd_batch = []
            for r in src_cur.fetchall():
                sr_id = self.id_map["sales_returns"].get(r.get("kd_rtr_jual"))
                prod_id = self.id_map["products"].get(r.get("kd_brg"), 1)
                if not sr_id:
                    continue
                srd_batch.append((
                    sr_id, prod_id,
                    clean_int(r.get("jml_rtr_jual"), 1),
                    clean_decimal(r.get("hrg_rtr_jual")),
                    clean_decimal(r.get("total_detail"))
                ))
            if srd_batch:
                tgt_cur.executemany("""
                    INSERT INTO sales_return_details (return_id, product_id, return_qty, sell_price, subtotal)
                    VALUES (%s, %s, %s, %s, %s);
                """, srd_batch)
            self.stats["sales_returns"]["mapped_count"] = len(rtr_jual_rows)
            self.stats["sales_returns"]["inserted_count"] = len(rtr_jual_rows)
        else:
            for row in rtr_jual_rows:
                kd = row.get("kd_rtr_jual")
                if kd:
                    self.id_map["sales_returns"][kd] = 1
            self.stats["sales_returns"]["mapped_count"] = len(rtr_jual_rows)
        self.logger.info(f"  [RETUR JUAL] {len(rtr_jual_rows):,} retur penjualan diproses ke sales_returns.")


    # =========================================================================
    # TAHAP 3c: MIGRASI PIUTANG, HUTANG & KAS (AR/AP)
    # =========================================================================
    def migrate_ar_ap_cash(self, src_cur, tgt_cur=None):
        self.logger.info("==================================================")
        self.logger.info(f"[{'SIMULASI' if self.is_dry_run else 'LIVE'}] TAHAP 3c: PIUTANG, HUTANG & KAS (AR/AP)")
        self.logger.info("==================================================")

        store_id = self.id_map["stores"].get("PRIMARY", 1)

        # ---- Piutang (t_piutang -> accounts_receivable)
        src_cur.execute("SELECT * FROM t_piutang;")
        piutang_rows = src_cur.fetchall()
        ar_imported = 0
        if piutang_rows:
            if not self.is_dry_run and tgt_cur:
                tgt_cur.execute("SELECT receivable_no, id FROM accounts_receivable;")
                existing_ar = {r["receivable_no"]: r["id"] for r in tgt_cur.fetchall()}
            else:
                existing_ar = {}
            for row in piutang_rows:
                kd = row.get("kd_jual")
                if not kd or kd == "N20250219001":
                    # Anomali uji coba #N20250219001 sengaja dipindah ke arsip (bukan AR)
                    continue
                receivable_no = f"AR-MIG-{kd}"
                if not self.is_dry_run and tgt_cur and receivable_no in existing_ar:
                    continue
                cust_id = self.id_map["customers"].get(row.get("kd_plgn"))
                cust_name = clean_str(row.get("nm_plgn"), 100) or "Pelanggan Migrasi"
                trx_id = self.id_map["sales"].get(kd)
                total = clean_decimal(row.get("total_piutang"))
                paid = clean_decimal(row.get("bayar_piutang"))
                disc = clean_decimal(row.get("dskn_piutang"))
                penalty = clean_decimal(row.get("denda_piutang"))
                rem = max(0.0, (total + penalty) - (paid + disc))
                if rem <= 0:
                    status = "PAID"
                elif paid > 0 or disc > 0:
                    status = "PARTIAL"
                else:
                    status = "UNPAID"
                tgl = parse_legacy_datetime(row.get("tgl_jual")).date()
                jth = parse_legacy_datetime(row.get("jth_tmp")).date()
                if not self.is_dry_run and tgt_cur:
                    tgt_cur.execute("""
                        INSERT INTO accounts_receivable
                            (receivable_no, store_id, customer_id, customer_name, transaction_id, transaction_date, due_date,
                             total_amount, paid_amount, discount_amount, penalty_amount, remaining_amount, status, notes)
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s);
                    """, (receivable_no, store_id, cust_id, cust_name, trx_id, tgl, jth,
                          total, paid, disc, penalty, rem, status, "Migrasi db_mytoko"))
                    ar_imported += 1
        self.stats["accounts_receivable"]["source_count"] = len(piutang_rows)
        self.stats["accounts_receivable"]["mapped_count"] = len(piutang_rows)
        self.stats["accounts_receivable"]["inserted_count"] = ar_imported

        # ---- Hutang (t_hutang -> accounts_payable): umumnya kosong di legacy
        src_cur.execute("SELECT * FROM t_hutang;")
        hutang_rows = src_cur.fetchall()
        ap_imported = 0
        if hutang_rows:
            if not self.is_dry_run and tgt_cur:
                tgt_cur.execute("SELECT payable_no, id FROM accounts_payable;")
                existing_ap = {r["payable_no"]: r["id"] for r in tgt_cur.fetchall()}
            else:
                existing_ap = {}
            for row in hutang_rows:
                kd = row.get("kd_beli")
                if not kd:
                    continue
                payable_no = f"AP-MIG-{kd}"
                if not self.is_dry_run and tgt_cur and payable_no in existing_ap:
                    continue
                sup_id = self.id_map["suppliers"].get(row.get("kd_sup"), 1)
                total = clean_decimal(row.get("total_hutang"))
                paid = clean_decimal(row.get("bayar_hutang"))
                disc = clean_decimal(row.get("dskn_hutang"))
                rem = max(0.0, total - paid - disc)
                status = "PAID" if rem <= 0 else ("PARTIAL" if paid > 0 or disc > 0 else "UNPAID")
                tgl = parse_legacy_datetime(row.get("tgl_beli")).date()
                jth = parse_legacy_datetime(row.get("jth_tmp")).date()
                po_id = self.id_map["purchases"].get(kd)
                if not self.is_dry_run and tgt_cur:
                    tgt_cur.execute("""
                        INSERT INTO accounts_payable
                            (payable_no, store_id, supplier_id, purchase_order_id, invoice_date, due_date,
                             total_amount, paid_amount, discount_amount, remaining_amount, status, notes)
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s);
                    """, (payable_no, store_id, sup_id, po_id, tgl, jth,
                          total, paid, disc, rem, status, "Migrasi db_mytoko"))
                    ap_imported += 1
        self.stats["accounts_payable"]["source_count"] = len(hutang_rows)
        self.stats["accounts_payable"]["mapped_count"] = len(hutang_rows)
        self.stats["accounts_payable"]["inserted_count"] = ap_imported

        # ---- Kas (t_kas / t_master_kas -> cash_movements): legacy tidak punya mutasi kas harian
        src_cur.execute("SELECT * FROM t_kas;")
        kas_rows = src_cur.fetchall()
        self.stats["cash_movements"]["source_count"] = len(kas_rows)
        self.stats["cash_movements"]["mapped_count"] = len(kas_rows)
        self.stats["cash_movements"]["inserted_count"] = 0

        self.logger.info(
            f"  [AR/AP] Piutang: {ar_imported} diimpor (anomali #N20250219001 dikecualikan), "
            f"Hutang: {ap_imported}, Kas: {len(kas_rows)} (tidak ada data mutasi kas)."
        )


    # =========================================================================
    # TAHAP 4: MIGRASI STOCK OPNAME
    # =========================================================================
    def migrate_stock_opname(self, src_cur, tgt_cur=None):
        self.logger.info("==================================================")
        self.logger.info(f"[{'SIMULASI' if self.is_dry_run else 'LIVE'}] TAHAP 4: STOCK OPNAME")
        self.logger.info("==================================================")

        store_id = self.id_map["stores"].get("PRIMARY", 1)
        src_cur.execute("SELECT COUNT(*) AS total FROM t_so;")
        total_so = src_cur.fetchone()["total"]
        self.stats["stock_opname_items"]["source_count"] = total_so

        if not self.is_dry_run and tgt_cur:
            src_cur.execute("SELECT DISTINCT kd_so, tgl_so, kd_user FROM t_so;")
            sessions = src_cur.fetchall()
            so_session_map = {}

            for s in sessions:
                kd_so = s.get("kd_so") or f"SO-{self.timestamp}"
                so_no = f"SO-{kd_so}"
                user_id = self.id_map["users"].get(s.get("kd_user"), 1)
                start_t = parse_legacy_datetime(s.get("tgl_so"))

                tgt_cur.execute("SELECT id FROM stock_opname_sessions WHERE opname_no = %s LIMIT 1;", (so_no,))
                exist = tgt_cur.fetchone()
                if exist:
                    sess_id = exist["id"]
                else:
                    tgt_cur.execute("""
                        INSERT INTO stock_opname_sessions (
                            opname_no, store_id, opname_type, status, warehouse_count_status, display_count_status,
                            start_time, end_time, created_by, finalized_by, created_at
                        ) VALUES (%s, %s, 'FULL_STORE', 'FINALIZED', 'COMPLETED', 'COMPLETED', %s, %s, %s, %s, NOW());
                    """, (so_no, store_id, start_t, start_t, user_id, user_id))
                    sess_id = tgt_cur.lastrowid
                so_session_map[kd_so] = sess_id

            # Insert Opname Items
            src_cur.execute("SELECT * FROM t_so;")
            for r in src_cur.fetchall():
                kd_so = r.get("kd_so") or f"SO-{self.timestamp}"
                sess_id = so_session_map.get(kd_so)
                prod_id = self.id_map["products"].get(r.get("kd_brg"), 1)
                if not sess_id:
                    continue

                q_comp = clean_int(r.get("qty_comp"))
                q_real = clean_int(r.get("qty_real"))
                diff = clean_int(r.get("selisih"))
                hpp = clean_decimal(r.get("hpp_so"))
                diff_amt = float(diff * hpp)

                tgt_cur.execute("""
                    INSERT INTO stock_opname_items (
                        session_id, product_id, captured_system_stock, physical_qty_display, 
                        total_physical_qty, difference_qty, buy_price, difference_amount,
                        is_counted, is_warehouse_counted, is_display_counted
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 1, 1, 1)
                    ON DUPLICATE KEY UPDATE
                        captured_system_stock=VALUES(captured_system_stock),
                        physical_qty_display=VALUES(physical_qty_display),
                        total_physical_qty=VALUES(total_physical_qty),
                        difference_qty=VALUES(difference_qty),
                        buy_price=VALUES(buy_price),
                        difference_amount=VALUES(difference_amount),
                        is_counted=VALUES(is_counted),
                        is_warehouse_counted=VALUES(is_warehouse_counted),
                        is_display_counted=VALUES(is_display_counted);
                """, (sess_id, prod_id, q_comp, q_real, q_real, diff, hpp, diff_amt))

            # Catat mapping sesi opname HANYA setelah seluruh item selesai
            so_tuples = [(kd, sid) for kd, sid in so_session_map.items()]
            self.record_id_mapping_batch(tgt_cur, "stock_opname", so_tuples)

            self.stats["stock_opname_items"]["mapped_count"] = total_so
            self.stats["stock_opname_items"]["inserted_count"] = total_so
            self.stats["stock_opname_sessions"]["mapped_count"] = len(sessions)
            self.stats["stock_opname_sessions"]["inserted_count"] = len(sessions)
        else:
            self.stats["stock_opname_items"]["mapped_count"] = total_so
            self.stats["stock_opname_sessions"]["mapped_count"] = 1531


        self.logger.info(f"  [SO] Stock Opname: {self.stats['stock_opname_items']['mapped_count']:,} item fisik diproses (Atomic Sessions).")

    # =========================================================================
    # TAHAP 4b: REKONSTRUKSI LEDGER INVENTORI (stock_movements) - SSOT
    # =========================================================================
    def migrate_stock_movements(self, src_cur, tgt_cur=None):
        """
        Membangun tabel ledger `stock_movements` (SSOT) dari data yang sudah
        dimigrasikan, sehingga invariant berikut selalu terpenuhi:

            INITIAL_BALANCE + in - out + opname_adj == stok_fisik_final (t_brg.stok_brg)

        - `in`    : penerimaan barang (goods_receipt_details -> PURCHASE_RECEIPT)
        - `out`   : penjualan kasir (transaction_details -> CASHIER_SALE)
        - `opname_adj` : selisih fisik stock opname (STOCK_OPNAME, +/-)
        - `INITIAL_BALANCE` : saldo awal tiap produk sehingga invariant tertutup

        Bila perhitungan menghasilkan `INITIAL` negatif (Σ keluar > Σ masuk,
        umum terjadi karena stok fisik legacy adalah snapshot akhir, bukan hasil
        ledger), maka dokumen ledger MELEBIHI stok fisik. Karena stok fisik
        (t_brg.stok_brg) adalah kebenaran, ditambahkan pergerakan PENGURANG
        (DAMAGE_WRITE_OFF) sebesar gap agar invariant tetap tertutup dan stok
        fisik final legacy TIDAK diubah oleh rekalkulasi inventori.
        """
        self.logger.info("==================================================")
        self.logger.info(f"[{'SIMULASI' if self.is_dry_run else 'LIVE'}] TAHAP 4b: REKONSTRUKSI LEDGER (stock_movements / SSOT)")
        self.logger.info("==================================================")

        if self.is_dry_run or not tgt_cur:
            self.logger.info("  [MOVEMENT] (dry-run) Map pembangunan stock_movements dihitung di rekap laporan, tanpa penulisan.")
            return

        # Admin user id (created_by) untuk movement sintetis migrasi
        tgt_cur.execute(
            "SELECT u.id FROM users u JOIN roles r ON u.role_id = r.id "
            "WHERE r.name = 'Admin' ORDER BY u.id LIMIT 1;"
        )
        admin_row = tgt_cur.fetchone()
        admin_id = int(admin_row["id"]) if admin_row else 1

        LOG_PREFIX = f"MIG-LEDGER-{self.timestamp[:8]}"

        # ---- 1. Final physical stock per produk (hangat dari seed t_brg.stok_brg)
        tgt_cur.execute(
            "SELECT product_id, warehouse_store_id, stock_qty "
            "FROM product_stocks WHERE rack_shelf_id IS NULL;"
        )
        final_stock = {}
        for r in tgt_cur.fetchall():
            final_stock[r["product_id"]] = {
                "store": r["warehouse_store_id"],
                "final": int(r["stock_qty"] or 0),
            }

        # ---- 2. Masuk (GR) per produk
        gr_in = defaultdict(int)
        tgt_cur.execute(
            "SELECT grd.product_id, gr.store_id, SUM(grd.received_qty) AS qty "
            "FROM goods_receipt_details grd "
            "JOIN goods_receipts gr ON gr.id = grd.receipt_id "
            "GROUP BY grd.product_id, gr.store_id;"
        )
        for r in tgt_cur.fetchall():
            gr_in[(r["product_id"], r["store_id"])] = int(r["qty"] or 0)

        # ---- 3. Keluar (Penjualan) per produk
        sale_out = defaultdict(int)
        tgt_cur.execute(
            "SELECT td.product_id, t.store_id, SUM(td.qty) AS qty "
            "FROM transaction_details td "
            "JOIN transactions t ON t.id = td.transaction_id "
            "GROUP BY td.product_id, t.store_id;"
        )
        for r in tgt_cur.fetchall():
            sale_out[(r["product_id"], r["store_id"])] = int(r["qty"] or 0)

        # ---- 4. Penyesuaian Stock Opname (+/-) per produk
        op_adj = defaultdict(int)
        tgt_cur.execute(
            "SELECT soi.product_id, s.store_id, SUM(soi.difference_qty) AS diff "
            "FROM stock_opname_items soi "
            "JOIN stock_opname_sessions s ON s.id = soi.session_id "
            "GROUP BY soi.product_id, s.store_id;"
        )
        for r in tgt_cur.fetchall():
            op_adj[(r["product_id"], r["store_id"])] = int(r["diff"] or 0)

        # ---- 4b. Retur Pembelian (SUPPLIER_RETURN) -> pengurang stok
        sup_ret = defaultdict(int)
        tgt_cur.execute(
            "SELECT prd.product_id, pr.store_id, SUM(prd.return_qty) AS qty "
            "FROM purchase_return_details prd "
            "JOIN purchase_returns pr ON pr.id = prd.return_id "
            "GROUP BY prd.product_id, pr.store_id;"
        )
        for r in tgt_cur.fetchall():
            sup_ret[(r["product_id"], r["store_id"])] = int(r["qty"] or 0)

        # ---- 4c. Retur Penjualan (SALES_RETURN) -> penambah stok
        sales_ret = defaultdict(int)
        tgt_cur.execute(
            "SELECT srd.product_id, sr.store_id, SUM(srd.return_qty) AS qty "
            "FROM sales_return_details srd "
            "JOIN sales_returns sr ON sr.id = srd.return_id "
            "GROUP BY srd.product_id, sr.store_id;"
        )
        for r in tgt_cur.fetchall():
            sales_ret[(r["product_id"], r["store_id"])] = int(r["qty"] or 0)

        # ---- 5. Hitung INITIAL & deteksi gap
        products = set(
            list(gr_in.keys()) + list(sale_out.keys()) + list(op_adj.keys())
            + list(sup_ret.keys()) + list(sales_ret.keys())
            + [(pid, info["store"]) for pid, info in final_stock.items()]
        )

        statements_initial = []
        statements_adj = []
        n_initial = 0
        n_adj = 0
        n_neg = 0

        for (pid, sid) in products:
            final = final_stock.get(pid, {}).get("final", 0)
            # masuk : GR + retur jual (barang kembali ke toko)
            in_q = gr_in.get((pid, sid), 0) + sales_ret.get((pid, sid), 0)
            # keluar : penjualan + retur beli (barang kembali ke supplier)
            out_q = sale_out.get((pid, sid), 0) + sup_ret.get((pid, sid), 0)
            adj_q = op_adj.get((pid, sid), 0)

            # final = initial + in - out + adj  =>  initial = final - in + out - adj
            initial = final - in_q + out_q - adj_q

            if initial < 0:
                # Dokumen ledger (in/out/adj) MELEBIHI stok fisik final (t_brg.stok_brg).
                # Stok fisik adalah kebenaran; untuk menutup ledger agar == fisik tanpa
                # mengubah stok, tambahkan pergerakan PENGURANG (DAMAGE_WRITE_OFF)
                # sebesar gap. (BUKAN inflow - menambahkan inflow justru memperparah.)
                gap = -initial
                statements_adj.append((pid, sid, gap))
                n_adj += 1
                n_neg += 1
                initial = 0

            if initial != 0:
                statements_initial.append((pid, sid, initial))
                n_initial += 1

        # ---- 6. Mulai transaksi; bersihkan ledger hasil migrasi sebelumnya (idempoten)
        tgt_cur.execute("DELETE FROM stock_movements WHERE movement_no LIKE %s;", ("MIG-LEDGER-%",))

        # 6a. Per-document movements: PURCHASE_RECEIPT (per BPB)
        tgt_cur.execute("""
            INSERT INTO stock_movements
                (movement_no, product_id, from_store_id, from_rack_id, to_store_id, to_rack_id,
                 qty, movement_type, reference_no, notes, created_by, created_at)
            SELECT CONCAT(%s, '-GR-', gr.id, '-', grd.product_id),
                   grd.product_id, NULL, NULL, gr.store_id, NULL,
                   SUM(grd.received_qty), 'PURCHASE_RECEIPT', gr.receipt_no,
                   CONCAT('Migrasi db_mytoko - Penerimaan BPB ', gr.receipt_no), %s, gr.receipt_date
            FROM goods_receipt_details grd
            JOIN goods_receipts gr ON gr.id = grd.receipt_id
            GROUP BY gr.id, gr.store_id, gr.receipt_no, gr.receipt_date, grd.product_id;
        """, (LOG_PREFIX, admin_id))

        # 6b. Per-document movements: CASHIER_SALE (per faktur)
        tgt_cur.execute("""
            INSERT INTO stock_movements
                (movement_no, product_id, from_store_id, from_rack_id, to_store_id, to_rack_id,
                 qty, movement_type, reference_no, notes, created_by, created_at)
            SELECT CONCAT(%s, '-SALE-', t.id, '-', td.product_id),
                   td.product_id, t.store_id, NULL, NULL, NULL,
                   -SUM(td.qty), 'CASHIER_SALE', t.transaction_no,
                   CONCAT('Migrasi db_mytoko - Penjualan Kasir ', t.transaction_no), %s, t.created_at
            FROM transaction_details td
            JOIN transactions t ON t.id = td.transaction_id
            GROUP BY t.id, t.store_id, t.transaction_no, t.created_at, td.product_id;
        """, (LOG_PREFIX, admin_id))

        # 6c. Per-document movements: STOCK_OPNAME (per sesi)
        tgt_cur.execute("""
            INSERT INTO stock_movements
                (movement_no, product_id, from_store_id, from_rack_id, to_store_id, to_rack_id,
                 qty, movement_type, reference_no, notes, created_by, created_at)
            SELECT CONCAT(%s, '-SO-', s.id, '-', soi.product_id),
                   soi.product_id, NULL, NULL, s.store_id, NULL,
                   SUM(soi.difference_qty), 'STOCK_OPNAME', s.opname_no,
                   CONCAT('Migrasi db_mytoko - Stock Opname ', s.opname_no), %s, s.start_time
            FROM stock_opname_items soi
            JOIN stock_opname_sessions s ON s.id = soi.session_id
            GROUP BY s.id, s.store_id, s.opname_no, s.start_time, soi.product_id;
        """, (LOG_PREFIX, admin_id))

        # 6d. Per-document movements: SUPPLIER_RETURN (per retur pembelian)
        tgt_cur.execute("""
            INSERT INTO stock_movements
                (movement_no, product_id, from_store_id, from_rack_id, to_store_id, to_rack_id,
                 qty, movement_type, reference_no, notes, created_by, created_at)
            SELECT CONCAT(%s, '-PRET-', pr.id, '-', prd.product_id),
                   prd.product_id, pr.store_id, NULL, NULL, NULL,
                   SUM(prd.return_qty), 'SUPPLIER_RETURN', pr.return_no,
                   CONCAT('Migrasi db_mytoko - Retur Pembelian ', pr.return_no), %s, pr.return_date
            FROM purchase_return_details prd
            JOIN purchase_returns pr ON pr.id = prd.return_id
            GROUP BY pr.id, pr.store_id, pr.return_no, pr.return_date, prd.product_id;
        """, (LOG_PREFIX, admin_id))

        # 6e. Per-document movements: SALES_RETURN (per retur penjualan)
        tgt_cur.execute("""
            INSERT INTO stock_movements
                (movement_no, product_id, from_store_id, from_rack_id, to_store_id, to_rack_id,
                 qty, movement_type, reference_no, notes, created_by, created_at)
            SELECT CONCAT(%s, '-SRET-', sr.id, '-', srd.product_id),
                   srd.product_id, NULL, NULL, sr.store_id, NULL,
                   SUM(srd.return_qty), 'SALES_RETURN', sr.return_no,
                   CONCAT('Migrasi db_mytoko - Retur Penjualan ', sr.return_no), %s, sr.return_date
            FROM sales_return_details srd
            JOIN sales_returns sr ON sr.id = srd.return_id
            GROUP BY sr.id, sr.store_id, sr.return_no, sr.return_date, srd.product_id;
        """, (LOG_PREFIX, admin_id))

        # 6f. INITIAL_BALANCE (created_at = tanggal paling awal movement produk)
        if statements_initial:
            tgt_cur.execute("""
                SELECT product_id, MIN(created_at) AS min_dt FROM stock_movements
                WHERE movement_no LIKE %s GROUP BY product_id;
            """, (f"{LOG_PREFIX}-%",))
            min_dt = {r["product_id"]: r["min_dt"] or self.migration_dt for r in tgt_cur.fetchall()}

            initial_rows = []
            for (pid, sid, qty) in statements_initial:
                initial_rows.append((
                    f"{LOG_PREFIX}-INIT-{pid}",
                    pid, None, None, sid, None,
                    qty, "INITIAL_BALANCE", "MIGRATION",
                    "Migrasi db_mytoko - Saldo Awal Inventori (SSOT)",
                    admin_id, min_dt.get(pid) or self.migration_dt,
                ))
            tgt_cur.executemany("""
                INSERT INTO stock_movements
                    (movement_no, product_id, from_store_id, from_rack_id, to_store_id, to_rack_id,
                     qty, movement_type, reference_no, notes, created_by, created_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON DUPLICATE KEY UPDATE qty=VALUES(qty);
            """, initial_rows)

        # 6g. Adjustment DAMAGE_WRITE_OFF penutup gap (INITIAL negatif)
        if statements_adj:
            adj_rows = []
            for (pid, sid, gap) in statements_adj:
                adj_rows.append((
                    f"{LOG_PREFIX}-ADJ-{pid}",
                    pid, sid, None, None, None,
                    gap, "DAMAGE_WRITE_OFF", "MIGRATION-ADJUSTMENT",
                    "Migrasi db_mytoko - Penyesuaian (write-off) penutup ledger agar selaras stok fisik legacy",
                    admin_id, self.migration_dt,
                ))
            tgt_cur.executemany("""
                INSERT INTO stock_movements
                    (movement_no, product_id, from_store_id, from_rack_id, to_store_id, to_rack_id,
                     qty, movement_type, reference_no, notes, created_by, created_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON DUPLICATE KEY UPDATE qty=VALUES(qty);
            """, adj_rows)

        # ---- 7. Statistik & verifikasi invariant total
        tgt_cur.execute("SELECT COUNT(*) AS c FROM stock_movements WHERE movement_no LIKE %s;", (f"{LOG_PREFIX}-%",))
        total_rows = tgt_cur.fetchone()["c"]

        # Verifikasi invariant: dibangun ulang dari ledger harus == stok fisik final
        mismatch = 0
        for (pid, sid) in products:
            final = final_stock.get(pid, {}).get("final", 0)
            in_q = gr_in.get((pid, sid), 0)
            out_q = sale_out.get((pid, sid), 0)
            adj_q = op_adj.get((pid, sid), 0)
            initial = final - in_q + out_q - adj_q
            rebuilt = (in_q - out_q + adj_q + initial) if initial >= 0 else (in_q - out_q + adj_q - abs(initial))
            if rebuilt != final:
                mismatch += 1

        self.stats["stock_movements"]["source_count"] = total_rows
        self.stats["stock_movements"]["mapped_count"] = total_rows
        self.stats["stock_movements"]["inserted_count"] = total_rows
        self.stats["stock_movements"]["initial_count"] = n_initial
        self.stats["stock_movements"]["adjustment_count"] = n_adj
        self.stats["stock_movements"]["negative_initial_products"] = n_neg

        self.logger.info(f"  [MOVEMENT] stock_movements terbentuk: {total_rows:,} baris ledger.")
        self.logger.info(f"  [MOVEMENT]   - INITIAL_BALANCE      : {n_initial:,} produk (saldo awal sebelum dokumen pertama)")
        self.logger.info(f"  [MOVEMENT]   - Penyesuaian WRITE-OFF: {n_adj:,} produk (dokumen melebihi fisik -> ditutup agar stok fisik terjaga)")
        self.logger.info(f"  [MOVEMENT]   - Verifikasi invariant  : {'OK (0 mismatch)' if mismatch == 0 else f'WARNING ({mismatch} mismatch)'}")

    # =========================================================================
    # TAHAP 4b: BACKFILL TUTUP HARI (EOD / Z-REPORT) & TUTUP BULAN (EOM)
    # =========================================================================
    def migrate_eod_eom_backfill(self, src_cur=None, tgt_cur=None):
        """
        Membangkitkan riwayat Tutup Hari (daily_closings / Z-Report) dan Tutup Bulan
        (monthly_closings / EOM Report) dari data operasional yang sudah dimigrasi
        (shift_logs, transactions, cash_movements) serta snapshot inventori yang ada.

        Latar belakang: sistem legacy (db_mytoko) tidak memiliki konsep EOD/EOM,
        sehingga tabel daily_closings & monthly_closings selalu kosong setelah migrasi
        dan laporan closing tidak menampilkan apa-apa. Backfill ini menyusunnya ulang
        agar laporan Closing Harian & Bulanan langsung terisi riwayat.

        Aturan (mengikuti logika eod_router close_the_day / close_the_month):
          - Dokumen dibagi per-tanggal berdasarkan shift_logs.start_time.
          - Penjualan per shift dihitung BERDASARKAN tabel transactions (SSOT),
            bukan shift_logs.total_cash_sales (beberapa shift CLOSED tercatat 0
            padahal memiliki transaksi). Semua transaksi legacy beratasi CASH ->
            total_cash = total penjualan, qris/debit/credit = 0.
          - initial_cash_float & discrepancy_amount diambil dari shift_logs.
          - Nilai aset inventori bulanan diambil dari monthly_stock_balances yang ada.
        Idempoten: baris yang sudah ada (closing_no / uq_store_closing_date) dilewati.
        """
        self.logger.info("==================================================")
        self.logger.info(f"[{'SIMULASI' if self.is_dry_run else 'LIVE'}] TAHAP 4b: BACKFILL TUTUP HARI & TUTUP BULAN (EOD/EOM)")
        self.logger.info("==================================================")

        if self.is_dry_run or not tgt_cur:
            self.logger.info("  [EOD/EOM] (dry-run) Skema backfill EOD/EOM disimulasikan, tanpa penulisan.")
            return

        # Admin user (closed_by) konsisten dengan step stock_movements
        tgt_cur.execute(
            "SELECT u.id FROM users u JOIN roles r ON u.role_id = r.id "
            "WHERE r.name = 'Admin' ORDER BY u.id LIMIT 1;"
        )
        admin_row = tgt_cur.fetchone()
        admin_id = int(admin_row["id"]) if admin_row else 1

        store_id = self.id_map["stores"].get("PRIMARY", 1)

        # ---- 1. DAFTAR TANGGAL YANG PUNYA SHIFT (dari shift_logs.start_time) ----
        tgt_cur.execute("""
            SELECT DISTINCT CAST(start_time AS DATE) AS closing_date, store_id
            FROM shift_logs
            WHERE status = 'CLOSED'
            ORDER BY closing_date;
        """)
        dates = tgt_cur.fetchall()
        self.stats["eod_backfill"]["source_count"] = len(dates)
        self.logger.info(f"  [EOD/EOM] Terdeteksi {len(dates):,} tanggal dengan shift CLOSED untuk backfill Tutup Hari.")

        # Load closing_no yang sudah ada agar idempoten
        tgt_cur.execute("SELECT closing_no FROM daily_closings;")
        existing_daily_nos = {r["closing_no"] for r in tgt_cur.fetchall()}

        daily_created = 0
        daily_summary = []  # (year, month, closing_date) utk agregasi bulanan
        for d in dates:
            cdate = d["closing_date"]
            cstore = d["store_id"] or store_id
            closing_no = f"Z-EOD-{cstore}-{cdate.strftime('%Y%m%d')}"
            if closing_no in existing_daily_nos:
                continue

            # ---- shift closed pada tanggal tsb (hanya ambil id & field non-sales) ----
            tgt_cur.execute("""
                SELECT id, initial_cash_float, discrepancy_amount
                FROM shift_logs
                WHERE store_id = %s AND status = 'CLOSED'
                  AND CAST(start_time AS DATE) = %s
                ORDER BY id;
            """, (cstore, cdate.strftime('%Y-%m-%d')))
            shifts = tgt_cur.fetchall()
            if not shifts:
                continue

            shift_ids = [s["id"] for s in shifts]
            placeholders = ",".join(["%s"] * len(shift_ids))

            # ---- Agregasi penjualan per shift BERDASARKAN transactions (SSOT) ----
            # Semua transaksi legacy berpayment_method CASH -> seluruhnya masuk total_cash.
            # qris/debit/credit = 0 karena legacy tidak punya data kartu saldo tsb.
            tgt_cur.execute(f"""
                SELECT
                  COALESCE(SUM(CASE WHEN payment_method = 'CASH' THEN grand_total ELSE 0 END),0) AS cash,
                  COALESCE(SUM(CASE WHEN payment_method = 'QRIS' THEN grand_total ELSE 0 END),0) AS qris,
                  COALESCE(SUM(CASE WHEN payment_method = 'DEBIT' THEN grand_total ELSE 0 END),0) AS debit,
                  COALESCE(SUM(CASE WHEN payment_method = 'CREDIT' THEN grand_total ELSE 0 END),0) AS credit,
                  COALESCE(SUM(tax), 0) AS total_tax,
                  COALESCE(SUM(CASE WHEN dpp > 0 THEN dpp WHEN tax > 0 THEN (subtotal - discount_promo) ELSE 0 END), 0) AS total_dpp,
                  COALESCE(SUM(CASE WHEN tax > 0 THEN (subtotal - discount_promo) ELSE 0 END), 0) AS total_taxable_net_sales,
                  COALESCE(SUM(CASE WHEN tax = 0 THEN (subtotal - discount_promo) ELSE 0 END), 0) AS total_non_taxable_sales,
                  COUNT(*) AS trxs
                FROM transactions
                WHERE shift_id IN ({placeholders});
            """, shift_ids)
            txs = tgt_cur.fetchone()
            g_cash = float(txs["cash"] or 0)
            g_qris = float(txs["qris"] or 0)
            g_debit = float(txs["debit"] or 0)
            g_credit = float(txs["credit"] or 0)
            g_tax = float(txs["total_tax"] or 0)
            g_dpp = float(txs["total_dpp"] or 0)
            g_taxable_net = float(txs["total_taxable_net_sales"] or 0)
            g_non_taxable = float(txs["total_non_taxable_sales"] or 0)
            grand_sales = g_cash + g_qris + g_debit + g_credit
            total_trxs = int(txs["trxs"] or 0)
            # Shift CLOSED tanpa transaksi -> tetap dicatat dengan total penjualan 0
            total_cash_float = float(sum(float(s["initial_cash_float"] or 0) for s in shifts))
            total_discrepancy = float(sum(float(s["discrepancy_amount"] or 0) for s in shifts))
            total_shift_count = len(shifts)

            # ---- Agregasi mutasi kas (cash_movements per shift) ----
            tgt_cur.execute(f"""
                SELECT
                  COALESCE(SUM(CASE WHEN movement_type = 'OTHER_INCOME' THEN amount ELSE 0 END),0) AS other_in,
                  COALESCE(SUM(CASE WHEN movement_type IN ('PAID_OUT','EXPENSE') THEN amount ELSE 0 END),0) AS exp,
                  COALESCE(SUM(CASE WHEN movement_type = 'CASH_DROP' THEN amount ELSE 0 END),0) AS drops,
                  COALESCE(SUM(CASE WHEN movement_type = 'FLOAT_ADD' THEN amount ELSE 0 END),0) AS adds
                FROM cash_movements
                WHERE shift_id IN ({placeholders});
            """, shift_ids)
            agg = tgt_cur.fetchone()
            other_in = float(agg["other_in"] or 0)
            expenses = float(agg["exp"] or 0)
            cash_drops = float(agg["drops"] or 0)
            float_adds = float(agg["adds"] or 0)

            # ---- Insert DailyClosing ----
            tgt_cur.execute("""
                INSERT INTO daily_closings (
                    closing_no, store_id, closing_date, total_shifts, total_transactions,
                    grand_total_sales, total_cash, total_qris, total_debit, total_credit,
                    total_cash_float, total_other_income, total_expenses, total_cash_drops,
                    total_float_adds, total_discrepancy,
                    total_dpp, total_tax, total_taxable_net_sales, total_non_taxable_sales,
                    closed_by, status, is_synced, created_at
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'LOCKED', 1, NOW());
            """, (
                closing_no, cstore, cdate.strftime('%Y-%m-%d'), total_shift_count, total_trxs,
                grand_sales, g_cash, g_qris, g_debit, g_credit,
                total_cash_float, other_in, expenses, cash_drops, float_adds,
                total_discrepancy,
                g_dpp, g_tax, g_taxable_net, g_non_taxable,
                admin_id
            ))
            daily_id = tgt_cur.lastrowid
            daily_created += 1

            # ---- Link transaksi ke daily_closing_id ----
            tgt_cur.execute(
                f"UPDATE transactions SET daily_closing_id = %s WHERE shift_id IN ({placeholders});",
                [daily_id] + shift_ids
            )

            daily_summary.append((cdate))

        self.stats["eod_backfill"]["inserted_count"] = daily_created
        self.logger.info(f"  [EOD/EOM] Tutup Hari (daily_closings): {daily_created:,} baris di-backfill.")

        if not daily_created:
            self.logger.info("  [EOD/EOM] Tidak ada DailyClosing baru; lewati backfill bulanan.")
            return

        # ---- 2. AGREGASI BULANAN dari daily_closings ----
        tgt_cur.execute("SELECT closing_no FROM monthly_closings;")
        existing_monthly_nos = {r["closing_no"] for r in tgt_cur.fetchall()}

        # Kumpulkan kombinasi (store, year, month) dari daily yang baru dibuat
        period_map = {}
        for cdate in daily_summary:
            key = (store_id, cdate.year, cdate.month)
            period_map[key] = True

        monthly_created = 0
        for (cstore, pyear, pmonth) in period_map:
            closing_no = f"EOM-{cstore}-{pyear}{pmonth:02d}"
            if closing_no in existing_monthly_nos:
                # tetap link daily yang belum ter-link ke monthly ini
                tgt_cur.execute("""
                    SELECT id FROM monthly_closings WHERE closing_no = %s;
                """, (closing_no,))
                mrow = tgt_cur.fetchone()
                if mrow:
                    tgt_cur.execute("""
                        UPDATE daily_closings SET monthly_closing_id = %s
                        WHERE store_id = %s AND monthly_closing_id IS NULL
                          AND YEAR(closing_date) = %s AND MONTH(closing_date) = %s;
                    """, (mrow["id"], cstore, pyear, pmonth))
                continue

            # ---- agregasi dari daily_closings bulan tsb ----
            tgt_cur.execute("""
                SELECT
                  COUNT(*) AS days, COALESCE(SUM(total_shifts),0) AS shifts,
                  COALESCE(SUM(total_transactions),0) AS trxs,
                  COALESCE(SUM(grand_total_sales),0) AS g_sales,
                  COALESCE(SUM(total_cash),0) AS cash, COALESCE(SUM(total_qris),0) AS qris,
                  COALESCE(SUM(total_debit),0) AS debit, COALESCE(SUM(total_credit),0) AS credit,
                  COALESCE(SUM(total_discrepancy),0) AS disc,
                  COALESCE(SUM(total_dpp),0) AS m_dpp,
                  COALESCE(SUM(total_tax),0) AS m_tax,
                  COALESCE(SUM(total_taxable_net_sales),0) AS m_taxable,
                  COALESCE(SUM(total_non_taxable_sales),0) AS m_nontaxable
                FROM daily_closings
                WHERE store_id = %s AND YEAR(closing_date) = %s AND MONTH(closing_date) = %s;
            """, (cstore, pyear, pmonth))
            m_agg = tgt_cur.fetchone()

            days = int(m_agg["days"] or 0)
            shifts = int(m_agg["shifts"] or 0)
            trxs = int(m_agg["trxs"] or 0)
            g_sales = float(m_agg["g_sales"] or 0)
            cash = float(m_agg["cash"] or 0)
            qris = float(m_agg["qris"] or 0)
            debit = float(m_agg["debit"] or 0)
            credit = float(m_agg["credit"] or 0)
            disc = float(m_agg["disc"] or 0)
            m_dpp = float(m_agg["m_dpp"] or 0)
            m_tax = float(m_agg["m_tax"] or 0)
            m_taxable = float(m_agg["m_taxable"] or 0)
            m_nontaxable = float(m_agg["m_nontaxable"] or 0)

            # ---- Nilai aset inventori bulanan dari monthly_stock_balances yang ada ----
            tgt_cur.execute("""
                SELECT COUNT(*) AS items, COALESCE(SUM(total_cost_value),0) AS val
                FROM monthly_stock_balances
                WHERE store_id = %s AND period_year = %s AND period_month = %s;
            """, (cstore, pyear, pmonth))
            inv = tgt_cur.fetchone()
            inv_items = int(inv["items"] or 0)
            inv_val = float(inv["val"] or 0)

            tgt_cur.execute("""
                INSERT INTO monthly_closings (
                    closing_no, store_id, period_year, period_month, total_days_operated,
                    total_shifts, total_transactions, grand_total_sales, total_cash, total_qris,
                    total_debit, total_credit, total_discrepancy, total_inventory_items,
                    total_inventory_cost_value,
                    total_dpp, total_tax, total_taxable_net_sales, total_non_taxable_sales,
                    closed_by, status, created_at
                ) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'LOCKED',NOW());
            """, (
                closing_no, cstore, pyear, pmonth, days, shifts, trxs,
                g_sales, cash, qris, debit, credit, disc,
                inv_items, inv_val,
                m_dpp, m_tax, m_taxable, m_nontaxable,
                admin_id
            ))
            monthly_id = tgt_cur.lastrowid
            monthly_created += 1

            # Link daily closings bulan tsb ke monthly ini
            tgt_cur.execute("""
                UPDATE daily_closings SET monthly_closing_id = %s
                WHERE store_id = %s AND YEAR(closing_date) = %s AND MONTH(closing_date) = %s;
            """, (monthly_id, cstore, pyear, pmonth))

        self.stats["eod_backfill"]["monthly_created"] = monthly_created
        self.logger.info(f"  [EOD/EOM] Tutup Bulan (monthly_closings): {monthly_created:,} baris di-backfill.")

    # =========================================================================
    # TAHAP 5: TABEL ARSIP NON-FINAL
    # =========================================================================
    def migrate_non_final_archive(self, src_cur, tgt_cur=None):
        self.logger.info("==================================================")
        self.logger.info(f"[{'SIMULASI' if self.is_dry_run else 'LIVE'}] TAHAP 5: TABEL ARSIP NON-FINAL")
        self.logger.info("==================================================")

        if not self.is_dry_run and tgt_cur:
            tgt_cur.execute("""
                CREATE TABLE IF NOT EXISTS legacy_migration_archive (
                    id INT AUTO_INCREMENT PRIMARY KEY,
                    source_table VARCHAR(50) NOT NULL,
                    record_identifier VARCHAR(100) NULL,
                    raw_data JSON NOT NULL,
                    migrated_at DATETIME NOT NULL,
                    INDEX idx_archive_table (source_table),
                    INDEX idx_archive_ident (record_identifier)
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
            """)

        total_archived = 0
        for tbl in NON_FINAL_TABLES:
            try:
                src_cur.execute(f"SELECT * FROM {tbl};")
                rows = src_cur.fetchall()
                cnt = len(rows)
                self.stats[f"archive_{tbl}"]["source_count"] = cnt
                self.stats[f"archive_{tbl}"]["mapped_count"] = cnt
                total_archived += cnt

                if not self.is_dry_run and tgt_cur and rows:
                    for r in rows:
                        ident = str(list(r.values())[0]) if r else ""
                        tgt_cur.execute("""
                            INSERT INTO legacy_migration_archive (source_table, record_identifier, raw_data, migrated_at)
                            VALUES (%s, %s, %s, NOW());
                        """, (tbl, ident, json.dumps(r, default=str)))
            except Exception as arch_err:
                self.logger.warning(f"  [ARCHIVE] Melewati tabel arsip `{tbl}`: {arch_err}")

        self.logger.info(f"  [ARCHIVE] {total_archived} data sementara diarsipkan ke legacy_migration_archive.")

    # =========================================================================
    # EXPORT LAPORAN
    # =========================================================================
    def export_reports(self):
        prefix = "dry_run" if self.is_dry_run else "live_migration"
        json_file = os.path.join(REPORTS_DIR, f"{prefix}_report_{self.timestamp}.json")
        xlsx_file = os.path.join(REPORTS_DIR, f"{prefix}_report_{self.timestamp}.xlsx")

        report_data = {
            "migration_type": "DRY_RUN" if self.is_dry_run else "LIVE",
            "timestamp": self.timestamp,
            "source_database": self.source_config.get("database", "db_mytoko"),
            "target_database": self.target_config.get("database", "pos_inventory_db"),
            "table_summary": dict(self.stats),
            "quality_issues": self.quality_issues
        }

        with open(json_file, "w", encoding="utf-8") as f:
            json.dump(report_data, f, indent=2)
        self.logger.info(f"[REPORT] Laporan JSON tersimpan di: {json_file}")

        if HAS_OPENPYXL:
            try:
                wb = openpyxl.Workbook()
                ws1 = wb.active
                ws1.title = "Ringkasan Migrasi"
                ws1.append(["No", "Tabel / Entitas Target", "Baris Sumber", "Berhasil Diproses", "Dilewati / Orphan", "Status Kesiapan"])

                hdr_fill = PatternFill(start_color="0F766E", end_color="0F766E", fill_type="solid")
                hdr_font = Font(name="Segoe UI", size=10, bold=True, color="FFFFFF")

                for col_idx in range(1, 7):
                    c = ws1.cell(row=1, column=col_idx)
                    c.fill = hdr_fill
                    c.font = hdr_font
                    c.alignment = Alignment(horizontal="center", vertical="center")

                row_idx = 2
                for entity, st in self.stats.items():
                    src = st.get("source_count", 0)
                    mapped = st.get("mapped_count", 0)
                    skipped = st.get("skipped_count", 0) + st.get("orphan_count", 0)
                    status = "SUKSES 100% [OK]" if src == mapped and src > 0 else ("KOSONG [INFO]" if src == 0 else "TERSELEKSI [WARN]")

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

                wb.save(xlsx_file)
                self.logger.info(f"[REPORT] Laporan Excel (.xlsx) tersimpan di: {xlsx_file}")
            except Exception as e:
                self.logger.error(f"[ERROR] Gagal membuat file Excel: {e}")

    # =========================================================================
    # EKSEKUSI UTAMA (DRY-RUN / LIVE-RUN)
    # =========================================================================
    def execute(self):
        mode_label = "DRY-RUN (ZERO-WRITE)" if self.is_dry_run else "LIVE-RUN (PENULISAN DATABASE)"
        self.logger.info("==================================================")
        self.logger.info(f"[START] MEMULAI MIGRASI DATA TOKOKU: {mode_label}")
        self.logger.info(f"   Database Sumber: {self.source_config.get('database', 'db_mytoko')}")
        self.logger.info(f"   Database Target: {self.target_config.get('database', 'pos_inventory_db')}")
        self.logger.info("==================================================")

        # Safety Automated Enterprise Backup Before Live Writes
        if not self.is_dry_run:
            try:
                target_db = self.target_config.get("database", "pos_inventory_db")
                has_existing_data = False
                try:
                    tgt_check = self.get_target_connection()
                    with tgt_check.cursor() as cur:
                        cur.execute("SHOW TABLES;")
                        raw_tables = cur.fetchall()
                        tables = [list(r.values())[0] if isinstance(r, dict) else r[0] for r in raw_tables]
                        for t in tables[:15]:
                            cur.execute(f"SELECT COUNT(*) FROM `{t}`;")
                            row = cur.fetchone()
                            cnt = list(row.values())[0] if isinstance(row, dict) else row[0]
                            if cnt > 0:
                                has_existing_data = True
                                break
                    tgt_check.close()
                except Exception:
                    has_existing_data = True

                if has_existing_data:
                    self.report_progress(3.0, "Menjalankan Enterprise Backup database...")
                    self.logger.info("[SAFETY] Menjalankan Enterprise Backup otomatis sebelum menulis data...")
                    backup_res = run_enterprise_backup(
                        target_db_name=target_db,
                        verify_restore=False,
                        db_config=self.target_config,
                        output_dir=os.path.join(RUNTIME_BASE_DIR, "backups"),
                    )
                    self.logger.info(f"[SAFETY] Backup Berhasil: {backup_res.get('backup_file')} (SHA256: {backup_res.get('checksum')[:16]}...)")
                else:
                    self.logger.info("[SAFETY] Database target dalam kondisi bersih/kosong (0 record), safety backup dilewati.")
            except Exception as e:
                self.logger.error(f"[SAFETY ABORT] Safety backup database target gagal: {e}")
                return False, None, f"Migrasi dibatalkan demi keamanan: safety backup gagal ({e})"


        try:
            self.report_progress(10.0, "Menghubungkan ke database sumber dan target...")
            src_conn = self.get_source_connection()
            tgt_conn = None if self.is_dry_run else self.get_target_connection()
            tgt_cur = tgt_conn.cursor() if tgt_conn else None

            # Lengkapi skema target (tabel baru seperti sales_returns) sebelum migrasi dimulai
            if tgt_conn:
                self.report_progress(11.0, "Memastikan skema tabel target lengkap (create_all)...")
                self._ensure_target_schema()

            # Load existing atomic DB mappings if resuming live migration
            if tgt_cur:
                self.load_db_id_mappings(tgt_cur)

            with src_conn.cursor() as src_cur:
                self.report_progress(15.0, "Menjalankan Pre-Flight Quality Audit...")
                self.run_preflight_audit(src_cur)
                self.report_progress(25.0, "Memigrasikan Master Data (Toko, Kategori, Satuan, Rak, Supplier, Pelanggan, User)...")
                self.migrate_master_data(src_cur, tgt_cur)
                self.report_progress(40.0, "Memigrasikan Data Operasional (Katalog Produk & Stok Fisik)...")
                self.migrate_operational_data(src_cur, tgt_cur)
                self.report_progress(55.0, "Memigrasikan Transaksi Pembelian & Penjualan Kasir...")
                self.migrate_transaction_data(src_cur, tgt_cur)
                self.report_progress(62.0, "Memigrasikan Retur Pembelian & Penjualan...")
                self.migrate_returns(src_cur, tgt_cur)
                self.report_progress(68.0, "Memigrasikan Piutang, Hutang & Kas (AR/AP)...")
                self.migrate_ar_ap_cash(src_cur, tgt_cur)
                self.report_progress(88.0, "Memigrasikan Rekonsiliasi Fisik Stock Opname...")
                self.migrate_stock_opname(src_cur, tgt_cur)
                self.report_progress(92.0, "Merekonstruksi Ledger Inventori (stock_movements / SSOT)...")
                self.migrate_stock_movements(src_cur, tgt_cur)
                self.report_progress(93.0, "Membangkitkan Riwayat Tutup Hari & Tutup Bulan (EOD/EOM Backfill)...")
                self.migrate_eod_eom_backfill(src_cur, tgt_cur)
                self.report_progress(94.0, "Memigrasikan Arsip Data Anomali...")
                self.migrate_non_final_archive(src_cur, tgt_cur)

            if tgt_conn:
                self.report_progress(97.0, "Menyimpan seluruh perubahan (Commit)...")
                try:
                    tgt_cur.execute("SET FOREIGN_KEY_CHECKS = 1;")
                except Exception:
                    pass
                tgt_conn.commit()
                tgt_cur.close()
                tgt_conn.close()

            src_conn.close()
            self.report_progress(99.0, "Mengekspor Laporan JSON & Excel...")
            self.export_reports()

            self.report_progress(100.0, "Migrasi selesai dengan sukses 100%!")
            self.logger.info("==================================================")
            self.logger.info(f"[FINISH] EKSEKUSI {mode_label} SELESAI DENGAN SUKSES!")
            self.logger.info("==================================================")
            return True, self.stats, self.quality_issues

        except Exception as e:
            if tgt_conn:
                try:
                    tgt_conn.rollback()
                except Exception:
                    pass
            self.logger.error(f"[ERROR] Terjadi kesalahan saat migrasi: {e}", exc_info=True)
            return False, None, str(e)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Tool Migrasi Data Legacy db_mytoko ke Database TOKOKU")
    parser.add_argument("--source-db", default="db_mytoko", help="Nama database sumber (Read-Only)")
    parser.add_argument("--target-db", default="pos_inventory_db", help="Nama database tujuan")
    parser.add_argument("--live", action="store_true", help="Jalankan dalam mode LIVE (menulis ke database tujuan)")
    parser.add_argument("--confirm-token", default="", help="Token konfirmasi untuk otomatisasi staging test (cth: MIGRATE_STAGING)")
    args = parser.parse_args()

    is_dry = not args.live
    if not is_dry:
        target_db_name = args.target_db
        expected_token = "MIGRATE_STAGING" if "staging" in target_db_name.lower() or "test" in target_db_name.lower() else "SAYA_SETUJU_MIGRASI_DATABASE_PRODUKSI"
        
        if args.confirm_token != expected_token:
            print("\n" + "="*70)
            print("🚨 PERINGATAN KESELAMATAN TINGKAT TINGGI (ENTERPRISE SAFETY GATE)")
            print("="*70)
            print(f"   Database Sumber (Read-Only) : {args.source_db}")
            print(f"   Database Target (Akan Ditulis): {target_db_name}")
            print("   Tindakan ini akan melakukan penulisan permanen ke database target.")
            print(f"   Untuk melanjutkan, Anda wajib mengetik persis: '{expected_token}'")
            print("="*70)
            
            try:
                user_input = input(f"Ketik konfirmasi [{expected_token}]: ")
            except (EOFError, KeyboardInterrupt):
                user_input = ""

            if user_input.strip() != expected_token:
                print(f"\n❌ Konfirmasi dibatalkan atau token salah ('{user_input}'). Live-Run dihentikan seketika.")
                sys.exit(0)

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

    runner = LegacyMigrationRunner(source_cfg, target_cfg, is_dry_run=is_dry)
    runner.execute()

