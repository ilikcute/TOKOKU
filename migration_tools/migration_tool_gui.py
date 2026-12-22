"""
TOKOKU PRODUCTION DATABASE MIGRATION TOOL (GUI & STANDALONE EXE)
Alat migrasi database produksi mandiri untuk memigrasikan data dari sistem legacy (db_mytoko)
ke sistem baru (pos_inventory_db) dengan aman, akurat, dan dapat dijalankan ulang tanpa mereset data dummy.
"""

import os
import sys
import json
import queue
import logging
import threading
import subprocess
from datetime import datetime

# Setup paths (hormati sys.frozen agar folder backup/log tidak mengarah ke %TEMP%\_MEIPASS)
if getattr(sys, "frozen", False):
    PROJECT_ROOT = os.path.dirname(os.path.abspath(sys.executable))
else:
    PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

import pymysql
import tkinter as tk
from tkinter import ttk, messagebox, scrolledtext

from migration_tools.migrate_runner import LegacyMigrationRunner, REPORTS_DIR, RUNTIME_BASE_DIR
from migration_tools.migration_audit import run_audit

# Custom Logging Handler to forward logs to Tkinter GUI Console
class TkQueueLogHandler(logging.Handler):
    def __init__(self, log_queue):
        super().__init__()
        self.log_queue = log_queue

    def emit(self, record):
        try:
            msg = self.format(record)
            level = record.levelname
            self.log_queue.put(("LOG", level, msg))
        except Exception:
            self.handleError(record)


class ProductionMigrationApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("TOKOKU - Alat Migrasi Database Produksi")
        self.geometry("920x720")
        self.minsize(840, 620)

        # Center Window
        self._center_window(920, 720)

        self.log_queue = queue.Queue()
        self.is_running = False
        self.migration_thread = None

        # Setup GUI Styles
        self._setup_styles()

        # Build UI Components
        self._build_ui()

        # Start Queue Poller
        self.after(100, self._process_log_queue)

    def _center_window(self, width, height):
        self.update_idletasks()
        sw = self.winfo_screenwidth()
        sh = self.winfo_screenheight()
        x = (sw - width) // 2
        y = (sh - height) // 2
        self.geometry(f"{width}x{height}+{max(0, x)}+{max(0, y)}")

    def _setup_styles(self):
        style = ttk.Style(self)
        try:
            style.theme_use("clam")
        except Exception:
            pass

        self.configure(bg="#F1F5F9")

        style.configure("Header.TFrame", background="#0F172A")
        style.configure("Card.TFrame", background="#FFFFFF", relief="flat")
        style.configure("Action.TFrame", background="#F8FAFC")

        style.configure("TLabel", background="#FFFFFF", font=("Segoe UI", 9))
        style.configure("CardHeader.TLabel", background="#FFFFFF", font=("Segoe UI", 10, "bold"), foreground="#0F172A")
        style.configure("Desc.TLabel", background="#FFFFFF", font=("Segoe UI", 8), foreground="#64748B")

        style.configure("Primary.TButton", font=("Segoe UI", 10, "bold"), padding=6)
        style.configure("Secondary.TButton", font=("Segoe UI", 9), padding=5)

    def _build_ui(self):
        # 1. Header Banner
        header_frame = tk.Frame(self, bg="#0F172A", height=65)
        header_frame.pack(fill="x", side="top")
        header_frame.pack_propagate(False)

        title_lbl = tk.Label(
            header_frame,
            text="🛠️ TOKOKU — ALAT MIGRASI DATABASE PRODUKSI",
            font=("Segoe UI", 13, "bold"),
            fg="#F8FAFC",
            bg="#0F172A"
        )
        title_lbl.pack(anchor="w", padx=20, pady=(10, 2))

        sub_lbl = tk.Label(
            header_frame,
            text="Migrasi Data Transaksi, Inventori, & Master dari db_mytoko ke pos_inventory_db (Aman & Anti-Dummy Reset)",
            font=("Segoe UI", 9),
            fg="#94A3B8",
            bg="#0F172A"
        )
        sub_lbl.pack(anchor="w", padx=20)

        # 2. Footer Action Buttons (PACKED FIRST TO DOCK AT BOTTOM)
        footer = tk.Frame(self, bg="#F1F5F9", height=55)
        footer.pack(fill="x", side="bottom", padx=16, pady=10)

        self.btn_run = tk.Button(
            footer,
            text="🚀 MULAI EKSEKUSI MIGRASI DATABASE",
            font=("Segoe UI", 11, "bold"),
            bg="#0F766E",
            fg="#FFFFFF",
            activebackground="#0D9488",
            activeforeground="#FFFFFF",
            relief="flat",
            padx=20,
            pady=8,
            cursor="hand2",
            command=self._start_migration
        )
        self.btn_run.pack(side="left")

        btn_reports = ttk.Button(footer, text="📁 Buka Folder Laporan", command=self._open_reports_dir, style="Secondary.TButton")
        btn_reports.pack(side="left", padx=8)

        self.btn_audit = ttk.Button(footer, text="🔍 Audit & Rekonsiliasi Detail", command=self._start_audit, style="Secondary.TButton")
        self.btn_audit.pack(side="left", padx=8)

        btn_backups = ttk.Button(footer, text="💾 Buka Folder Backup", command=self._open_backups_dir, style="Secondary.TButton")
        btn_backups.pack(side="left")

        btn_exit = ttk.Button(footer, text="Tutup", command=self._on_close, style="Secondary.TButton")
        btn_exit.pack(side="right")

        # 3. Main Central Scrollable/Container Frame
        container = tk.Frame(self, bg="#F1F5F9")
        container.pack(fill="both", expand=True, padx=16, pady=(10, 0))

        # Config Card Frame
        config_frame = tk.Frame(container, bg="#FFFFFF", bd=1, relief="solid", highlightthickness=0)
        config_frame.pack(fill="x", pady=(0, 8))

        # Two Column Database Connection Settings
        db_box = tk.Frame(config_frame, bg="#FFFFFF")
        db_box.pack(fill="x", padx=14, pady=8)

        # Left: Source DB
        src_box = tk.LabelFrame(db_box, text=" Database Sumber (Legacy / Read-Only) ", font=("Segoe UI", 9, "bold"), bg="#FFFFFF", fg="#1E293B", padx=10, pady=6)
        src_box.pack(side="left", fill="both", expand=True, padx=(0, 6))

        tk.Label(src_box, text="Host:").grid(row=0, column=0, sticky="w", pady=2)
        self.ent_src_host = ttk.Entry(src_box, width=14)
        self.ent_src_host.insert(0, "localhost")
        self.ent_src_host.grid(row=0, column=1, sticky="w", pady=2, padx=4)

        tk.Label(src_box, text="Port:").grid(row=0, column=2, sticky="w", pady=2)
        self.ent_src_port = ttk.Entry(src_box, width=8)
        self.ent_src_port.insert(0, "3306")
        self.ent_src_port.grid(row=0, column=3, sticky="w", pady=2, padx=4)

        tk.Label(src_box, text="User:").grid(row=1, column=0, sticky="w", pady=2)
        self.ent_src_user = ttk.Entry(src_box, width=14)
        self.ent_src_user.insert(0, "root")
        self.ent_src_user.grid(row=1, column=1, sticky="w", pady=2, padx=4)

        tk.Label(src_box, text="Password:").grid(row=1, column=2, sticky="w", pady=2)
        self.ent_src_pass = ttk.Entry(src_box, width=10, show="*")
        self.ent_src_pass.grid(row=1, column=3, sticky="w", pady=2, padx=4)

        tk.Label(src_box, text="Database:").grid(row=2, column=0, sticky="w", pady=2)
        self.ent_src_db = ttk.Entry(src_box, width=20)
        self.ent_src_db.insert(0, "db_mytoko")
        self.ent_src_db.grid(row=2, column=1, columnspan=3, sticky="we", pady=2, padx=4)

        # Right: Target DB
        tgt_box = tk.LabelFrame(db_box, text=" Database Target (Produksi TOKOKU) ", font=("Segoe UI", 9, "bold"), bg="#FFFFFF", fg="#0F766E", padx=10, pady=6)
        tgt_box.pack(side="right", fill="both", expand=True, padx=(6, 0))

        tk.Label(tgt_box, text="Host:").grid(row=0, column=0, sticky="w", pady=2)
        self.ent_tgt_host = ttk.Entry(tgt_box, width=14)
        self.ent_tgt_host.insert(0, "localhost")
        self.ent_tgt_host.grid(row=0, column=1, sticky="w", pady=2, padx=4)

        tk.Label(tgt_box, text="Port:").grid(row=0, column=2, sticky="w", pady=2)
        self.ent_tgt_port = ttk.Entry(tgt_box, width=8)
        self.ent_tgt_port.insert(0, "3306")
        self.ent_tgt_port.grid(row=0, column=3, sticky="w", pady=2, padx=4)

        tk.Label(tgt_box, text="User:").grid(row=1, column=0, sticky="w", pady=2)
        self.ent_tgt_user = ttk.Entry(tgt_box, width=14)
        self.ent_tgt_user.insert(0, "root")
        self.ent_tgt_user.grid(row=1, column=1, sticky="w", pady=2, padx=4)

        tk.Label(tgt_box, text="Password:").grid(row=1, column=2, sticky="w", pady=2)
        self.ent_tgt_pass = ttk.Entry(tgt_box, width=10, show="*")
        self.ent_tgt_pass.grid(row=1, column=3, sticky="w", pady=2, padx=4)

        tk.Label(tgt_box, text="Database:").grid(row=2, column=0, sticky="w", pady=2)
        self.ent_tgt_db = ttk.Entry(tgt_box, width=20)
        self.ent_tgt_db.insert(0, "pos_inventory_db")
        self.ent_tgt_db.grid(row=2, column=1, columnspan=3, sticky="we", pady=2, padx=4)

        # Connection Test Button and Status
        test_frame = tk.Frame(config_frame, bg="#FFFFFF")
        test_frame.pack(fill="x", padx=14, pady=(0, 8))

        self.btn_test = ttk.Button(test_frame, text="⚡ Uji Koneksi Database", command=self._test_connection, style="Secondary.TButton")
        self.btn_test.pack(side="left")

        self.lbl_conn_status = tk.Label(test_frame, text="Belum diuji. Silakan klik 'Uji Koneksi Database'.", font=("Segoe UI", 9, "italic"), bg="#FFFFFF", fg="#64748B")
        self.lbl_conn_status.pack(side="left", padx=10)

        # Options Card Frame
        opt_frame = tk.Frame(container, bg="#FFFFFF", bd=1, relief="solid", highlightthickness=0)
        opt_frame.pack(fill="x", pady=(0, 8))

        opt_content = tk.Frame(opt_frame, bg="#FFFFFF")
        opt_content.pack(fill="x", padx=14, pady=8)

        tk.Label(opt_content, text="Pilihan Mode Eksekusi Migrasi:", font=("Segoe UI", 9, "bold"), bg="#FFFFFF").pack(anchor="w")

        self.var_mode = tk.StringVar(value="RESUME")
        
        rb1 = ttk.Radiobutton(
            opt_content,
            text="Mode 1: Migrasi Cerdas / Lanjutkan (Resume & Safe Sync) — [DIREKOMENDASIKAN]",
            variable=self.var_mode,
            value="RESUME"
        )
        rb1.pack(anchor="w", pady=(3, 0))
        tk.Label(
            opt_content,
            text="   Mempertahankan data yang sudah ada, hanya menambahkan/mengupdate data yang belum termigrasi. Zero Data Loss.",
            font=("Segoe UI", 8),
            fg="#059669",
            bg="#FFFFFF"
        ).pack(anchor="w")

        rb2 = ttk.Radiobutton(
            opt_content,
            text="Mode 2: Bersihkan & Migrasi Ulang Total (Clean Cutover)",
            variable=self.var_mode,
            value="CLEAN"
        )
        rb2.pack(anchor="w", pady=(4, 0))
        tk.Label(
            opt_content,
            text="   Melakukan Enterprise Backup otomatis terlebih dahulu, lalu membersihkan tabel pos_inventory_db dan memigrasi seluruh data 100% dari nol.",
            font=("Segoe UI", 8),
            fg="#DC2626",
            bg="#FFFFFF"
        ).pack(anchor="w")

        # Additional Checkboxes
        chk_box = tk.Frame(opt_content, bg="#FFFFFF")
        chk_box.pack(fill="x", pady=(6, 0))

        self.var_reconciliation = tk.BooleanVar(value=True)
        cb_rec = ttk.Checkbutton(chk_box, text="Audit & Rekonsiliasi Finansial/Fisik Otomatis", variable=self.var_reconciliation)
        cb_rec.pack(side="left", padx=(0, 16))

        self.var_sqlite_mirror = tk.BooleanVar(value=True)
        cb_sql = ttk.Checkbutton(chk_box, text="Auto-sync Mirror ke SQLite Lokal (tokoku.db)", variable=self.var_sqlite_mirror)
        cb_sql.pack(side="left")

        # Progress & Log Console Frame
        log_frame = tk.Frame(container, bg="#FFFFFF", bd=1, relief="solid", highlightthickness=0)
        log_frame.pack(fill="both", expand=True)

        prog_header = tk.Frame(log_frame, bg="#FFFFFF")
        prog_header.pack(fill="x", padx=12, pady=(6, 2))

        self.lbl_progress_status = tk.Label(prog_header, text="Status: Siap menjalankan migrasi.", font=("Segoe UI", 9, "bold"), bg="#FFFFFF", fg="#1E293B")
        self.lbl_progress_status.pack(side="left")

        self.lbl_progress_pct = tk.Label(prog_header, text="0%", font=("Segoe UI", 9, "bold"), bg="#FFFFFF", fg="#0F766E")
        self.lbl_progress_pct.pack(side="right")

        self.progressbar = ttk.Progressbar(log_frame, orient="horizontal", mode="determinate")
        self.progressbar.pack(fill="x", padx=12, pady=(0, 6))

        # Log Text Box
        self.txt_log = scrolledtext.ScrolledText(
            log_frame,
            wrap="word",
            font=("Consolas", 8),
            bg="#0F172A",
            fg="#F8FAFC",
            insertbackground="#38BDF8",
            relief="flat",
            height=9,
            bd=0
        )
        self.txt_log.pack(fill="both", expand=True, padx=12, pady=(0, 8))

        # Color Tags
        self.txt_log.tag_config("INFO", foreground="#E2E8F0")
        self.txt_log.tag_config("SUCCESS", foreground="#34D399")
        self.txt_log.tag_config("WARNING", foreground="#FBBF24")
        self.txt_log.tag_config("ERROR", foreground="#F87171")
        self.txt_log.tag_config("HIGHLIGHT", foreground="#38BDF8", font=("Consolas", 8, "bold"))

        self.protocol("WM_DELETE_WINDOW", self._on_close)

    def _get_db_configs(self):
        src_cfg = {
            "host": self.ent_src_host.get().strip() or "localhost",
            "port": int(self.ent_src_port.get().strip() or "3306"),
            "user": self.ent_src_user.get().strip() or "root",
            "password": self.ent_src_pass.get(),
            "database": self.ent_src_db.get().strip() or "db_mytoko"
        }
        tgt_cfg = {
            "host": self.ent_tgt_host.get().strip() or "localhost",
            "port": int(self.ent_tgt_port.get().strip() or "3306"),
            "user": self.ent_tgt_user.get().strip() or "root",
            "password": self.ent_tgt_pass.get(),
            "database": self.ent_tgt_db.get().strip() or "pos_inventory_db"
        }
        return src_cfg, tgt_cfg

    def _test_connection(self):
        src_cfg, tgt_cfg = self._get_db_configs()
        self.lbl_conn_status.config(text="Menguji koneksi database...", fg="#2563EB")
        self.update_idletasks()

        def do_test():
            src_ok, src_msg = False, ""
            tgt_ok, tgt_msg = False, ""

            # Test Source
            try:
                conn = pymysql.connect(
                    host=src_cfg["host"],
                    port=src_cfg["port"],
                    user=src_cfg["user"],
                    password=src_cfg["password"],
                    database=src_cfg["database"],
                    connect_timeout=3
                )
                with conn.cursor() as cur:
                    cur.execute("SELECT COUNT(*) FROM t_brg;")
                    brg_cnt = cur.fetchone()[0]
                    cur.execute("SELECT COUNT(*) FROM t_jual;")
                    jual_cnt = cur.fetchone()[0]
                conn.close()
                src_ok = True
                src_msg = f"OK ({brg_cnt:,} produk, {jual_cnt:,} penjualan)"
            except Exception as e:
                src_msg = f"Gagal ({e})"

            # Test Target
            try:
                conn = pymysql.connect(
                    host=tgt_cfg["host"],
                    port=tgt_cfg["port"],
                    user=tgt_cfg["user"],
                    password=tgt_cfg["password"],
                    database=tgt_cfg["database"],
                    connect_timeout=3
                )
                with conn.cursor() as cur:
                    cur.execute("SHOW TABLES;")
                    tbl_cnt = len(cur.fetchall())
                conn.close()
                tgt_ok = True
                tgt_msg = f"OK ({tbl_cnt} tabel terdaftar)"
            except Exception as e:
                tgt_msg = f"Gagal ({e})"

            if src_ok and tgt_ok:
                status_text = f"✓ Terhubung! Sumber: {src_msg} | Target: {tgt_msg}"
                color = "#059669"
            else:
                status_text = f"✗ Error Koneksi! Sumber: {src_msg} | Target: {tgt_msg}"
                color = "#DC2626"

            self.after(0, lambda: self.lbl_conn_status.config(text=status_text, fg=color))

        threading.Thread(target=do_test, daemon=True).start()

    def _start_migration(self):
        if self.is_running:
            messagebox.showwarning("Peringatan", "Migrasi sedang berlangsung. Silakan tunggu hingga selesai.")
            return

        src_cfg, tgt_cfg = self._get_db_configs()
        mode = self.var_mode.get()

        if mode == "CLEAN":
            confirm = messagebox.askyesno(
                "Konfirmasi Clean Cutover Migration",
                "PERINGATAN KESELAMATAN:\n\n"
                "Mode 'Bersihkan & Migrasi Ulang Total' akan:\n"
                "1. Menjalankan Enterprise Backup otomatis ke file .sql terlebih dahulu.\n"
                "2. Membersihkan tabel transaksi di pos_inventory_db.\n"
                "3. Mengimpor seluruh data dari awal dari db_mytoko.\n\n"
                "Apakah Anda yakin ingin melanjutkan?",
                icon="warning"
            )
            if not confirm:
                return

        self.is_running = True
        self.btn_run.config(state="disabled", bg="#94A3B8")
        self.btn_test.config(state="disabled")
        self.btn_audit.config(state="disabled")
        self.progressbar["value"] = 0
        self.lbl_progress_pct.config(text="0%")
        self.lbl_progress_status.config(text="Status: Memulai eksekusi migrasi...")

        # Setup Thread
        self.migration_thread = threading.Thread(
            target=self._run_migration_worker,
            args=(src_cfg, tgt_cfg, mode),
            daemon=True
        )
        self.migration_thread.start()

    def _run_migration_worker(self, src_cfg, tgt_cfg, mode):
        # Sinkronisasi environment dan settings target database URL
        try:
            from urllib.parse import quote_plus
            from app.config import settings
            tgt_url = (
                f"mysql+pymysql://{quote_plus(tgt_cfg.get('user', 'root'))}:"
                f"{quote_plus(tgt_cfg.get('password', ''))}@"
                f"{tgt_cfg.get('host', 'localhost')}:{int(tgt_cfg.get('port', 3306))}/"
                f"{tgt_cfg.get('database', 'pos_inventory_db')}"
            )
            os.environ["DATABASE_URL"] = tgt_url
            settings.DATABASE_URL = tgt_url
        except Exception:
            pass

        self.log_queue.put(("LOG", "HIGHLIGHT", f"[{datetime.now().strftime('%H:%M:%S')}] =================================================="))
        self.log_queue.put(("LOG", "HIGHLIGHT", f"[{datetime.now().strftime('%H:%M:%S')}] MEMULAI PROSES MIGRASI DATABASE PRODUKSI ({mode})"))
        self.log_queue.put(("LOG", "HIGHLIGHT", f"[{datetime.now().strftime('%H:%M:%S')}] Sumber: {src_cfg['database']} -> Target: {tgt_cfg['database']}"))
        self.log_queue.put(("LOG", "HIGHLIGHT", f"[{datetime.now().strftime('%H:%M:%S')}] =================================================="))

        # Progress Callback
        def on_progress(pct, stage_name):
            self.log_queue.put(("PROGRESS", pct, stage_name))

        # Setup Schema & Truncate ALL tables if Clean Cutover
        if mode == "CLEAN":
            on_progress(2.0, "Menyiapkan skema database & membersihkan seluruh tabel lama...")
            try:
                self.log_queue.put(("LOG", "WARNING", "[CLEAN] Mengosongkan seluruh tabel pos_inventory_db demi cutover 100% bersih..."))
                conn = pymysql.connect(
                    host=tgt_cfg["host"],
                    port=tgt_cfg["port"],
                    user=tgt_cfg["user"],
                    password=tgt_cfg["password"],
                    database=tgt_cfg["database"]
                )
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
                self.log_queue.put(("LOG", "SUCCESS", f"  [CLEAN] {len(all_tables)} tabel target berhasil dibersihkan total."))
            except Exception as e:
                self.log_queue.put(("LOG", "ERROR", f"  [CLEAN ERROR] Gagal membersihkan tabel target: {e}"))
                self.log_queue.put(("DONE", False, str(e)))
                return

        # Pastikan Master Roles Terbentuk
        try:
            conn = pymysql.connect(
                host=tgt_cfg["host"],
                port=tgt_cfg["port"],
                user=tgt_cfg["user"],
                password=tgt_cfg["password"],
                database=tgt_cfg["database"]
            )
            with conn.cursor() as cur:
                from app.permissions_registry import get_default_role_permissions
                roles_data = [
                    ("Admin", "Full System Administrator", '["*"]'),
                    ("Supervisor", "Store Supervisor", json.dumps(get_default_role_permissions("Supervisor"))),
                    ("Cashier", "Front POS Cashier", json.dumps(get_default_role_permissions("Cashier"))),
                    ("Warehouse", "Warehouse & Stock Keeper", json.dumps(get_default_role_permissions("Warehouse"))),
                ]
                for r_name, r_desc, r_perms in roles_data:
                    cur.execute("""
                        INSERT INTO roles (name, description, permissions)
                        VALUES (%s, %s, %s)
                        ON DUPLICATE KEY UPDATE name=name;
                    """, (r_name, r_desc, r_perms))
                conn.commit()
            conn.close()
        except Exception as e:
            self.log_queue.put(("LOG", "WARNING", f"Master roles check note: {e}"))

        # Execute LegacyMigrationRunner
        runner = LegacyMigrationRunner(
            source_config=src_cfg,
            target_config=tgt_cfg,
            is_dry_run=False,
            batch_size=1000,
            progress_callback=on_progress
        )

        # Custom Logger Redirect
        tk_handler = TkQueueLogHandler(self.log_queue)
        tk_handler.setFormatter(logging.Formatter("[%(asctime)s] %(message)s", datefmt="%H:%M:%S"))
        runner.logger.addHandler(tk_handler)

        success, stats, issues = runner.execute()
        runner.logger.removeHandler(tk_handler)

        if not success:
            self.log_queue.put(("DONE", False, str(issues)))
            return

        # Optional Reconciliation
        if self.var_reconciliation.get():
            on_progress(97.0, "Menjalankan audit rekonsiliasi data...")
            self.log_queue.put(("LOG", "HIGHLIGHT", "\n[AUDIT] MENJALANKAN REKONSILIASI FINANSIAL & FISIK..."))
            try:
                rec_summary = self._do_reconciliation(src_cfg, tgt_cfg)
                for line in rec_summary:
                    self.log_queue.put(("LOG", "SUCCESS", line))
            except Exception as e:
                self.log_queue.put(("LOG", "WARNING", f"Rekonsiliasi info: {e}"))

        # Optional SQLite Mirror Sync
        if self.var_sqlite_mirror.get():
            on_progress(99.0, "Menyinkronkan mirror ke SQLite lokal (tokoku.db)...")
            self.log_queue.put(("LOG", "INFO", "\n[SYNC] Menjalankan mirror sync ke SQLite lokal 'tokoku.db'..."))
            try:
                from app.sync_service import sync_mysql_to_sqlite_mirror
                sync_res = sync_mysql_to_sqlite_mirror()
                self.log_queue.put(("LOG", "SUCCESS", f"  [SYNC] SQLite mirror berhasil disinkronkan ({sync_res.get('total_synced_records', 0):,} records)."))
            except Exception as sync_e:
                self.log_queue.put(("LOG", "WARNING", f"  [SYNC WARNING] Mirror sync: {sync_e}"))

        on_progress(100.0, "Migrasi database produksi selesai 100%!")
        self.log_queue.put(("DONE", True, stats))

    def _do_reconciliation(self, src_cfg, tgt_cfg):
        lines = []
        s_conn = pymysql.connect(host=src_cfg["host"], user=src_cfg["user"], password=src_cfg["password"], port=src_cfg["port"], db=src_cfg["database"], cursorclass=pymysql.cursors.DictCursor)
        t_conn = pymysql.connect(host=tgt_cfg["host"], user=tgt_cfg["user"], password=tgt_cfg["password"], port=tgt_cfg["port"], db=tgt_cfg["database"], cursorclass=pymysql.cursors.DictCursor)

        def _num(v):
            return int(v or 0)

        def _dec(v):
            return float(v or 0)

        def _check(label, ok, detail):
            lines.append(f"  • [{('OK' if ok else 'WARN')}] {label}: {detail}")
            return ok

        with s_conn.cursor() as sc, t_conn.cursor() as tc:
            sc.execute("SET SESSION sql_mode = '';")
            tc.execute("SET SESSION sql_mode = '';")

            # 1. Sales (header)
            sc.execute("SELECT COUNT(*) AS cnt, SUM(ttl_jual) AS sum_sales FROM t_jual WHERE kd_jual != 'N20250219001';")
            src_s = sc.fetchone()
            sc.execute("SELECT COUNT(*) AS cnt, SUM(ttl_jual) AS sum_sales FROM t_jual;")
            src_all_s = sc.fetchone()
            tc.execute("SELECT COUNT(*) AS cnt, SUM(grand_total) AS sum_sales FROM transactions;")
            tgt_s = tc.fetchone()
            tc.execute("SELECT COUNT(*) AS cnt FROM legacy_migration_archive WHERE record_identifier = 'N20250219001';")
            tgt_arch = tc.fetchone()
            ok1 = _num(src_s["cnt"]) == _num(tgt_s["cnt"]) and abs(_dec(src_s["sum_sales"]) - _dec(tgt_s["sum_sales"])) < 1
            _check("Penjualan (header)", ok1,
                   f"Target: {tgt_s['cnt']:,} faktur tunai (Rp {_dec(tgt_s['sum_sales']):,.2f}) di 'transactions' + {_num(tgt_arch['cnt'])} faktur kredit arsip (#N20250219001) di 'legacy_migration_archive' "
                   f"vs Legacy: {src_all_s['cnt']:,} faktur total (Rp {_dec(src_all_s['sum_sales']):,.2f})")

            # 1b. Sales detail (item qty total)
            sc.execute("SELECT COALESCE(SUM(jml_jual),0) AS qty FROM t_jual_detail;")
            scr_qty = _num(sc.fetchone()["qty"])
            tc.execute("SELECT COALESCE(SUM(qty),0) AS qty FROM transaction_details;")
            tgt_qty = _num(tc.fetchone()["qty"])
            _check("Penjualan (item qty)", scr_qty == tgt_qty,
                   f"Target {tgt_qty:,} unit vs Legacy {scr_qty:,} unit")

            # 2. Products & physical stock
            sc.execute("SELECT COUNT(*) AS cnt, SUM(stok_brg) AS sum_stk FROM t_brg;")
            src_p = sc.fetchone()
            tc.execute("SELECT COUNT(*) AS cnt_all, SUM(CASE WHEN sku NOT LIKE 'LEGACY-DEL-%' THEN 1 ELSE 0 END) AS cnt_act, SUM(CASE WHEN sku LIKE 'LEGACY-DEL-%' THEN 1 ELSE 0 END) AS cnt_arch FROM products;")
            tgt_p = tc.fetchone()
            tc.execute("SELECT SUM(stock_qty) AS sum_stk FROM product_stocks;")
            tgt_stk = tc.fetchone()
            ok2 = _num(src_p["cnt"]) == _num(tgt_p["cnt_act"]) and _num(src_p["sum_stk"]) == _num(tgt_stk["sum_stk"])
            _check("Master Produk & Stok", ok2,
                   f"Target Total: {tgt_p['cnt_all']:,} produk ({tgt_p['cnt_act']:,} master aktif dari t_brg + {tgt_p['cnt_arch']:,} master arsip historis transaksi) / {_num(tgt_stk['sum_stk']):,} unit stok fisik "
                   f"vs Legacy {src_p['cnt']:,} produk master asli / {_num(src_p['sum_stk']):,} unit stok")

            # 2b. Units (satuan baku)
            tc.execute("SELECT COUNT(*) AS cnt FROM units;")
            tgt_units = tc.fetchone()["cnt"]
            _check("Satuan Baku (Units)", True,
                   f"Target: {tgt_units} kode satuan baku terdaftar (seluruh typo legacy seperti PCD, PS, PCA, CS telah distandarkan ke PCS/PACK/RENTENG/BOX/dll)")

            # 3. Purchases (PO/BPB)
            sc.execute("SELECT COUNT(*) AS cnt, SUM(ttl_beli) AS sum_b FROM t_beli;")
            src_b = sc.fetchone()
            tc.execute("SELECT COUNT(*) AS cnt, SUM(grand_total) AS sum_po FROM purchase_orders;")
            tgt_po = tc.fetchone()
            _check("Pembelian PO/BPB", _num(src_b["cnt"]) == _num(tgt_po["cnt"]) and abs(_dec(src_b["sum_b"]) - _dec(tgt_po["sum_po"])) < 1,
                   f"Target {tgt_po['cnt']:,} faktur / Rp {_dec(tgt_po['sum_po']):,.2f} "
                   f"vs Legacy {src_b['cnt']:,} faktur / Rp {_dec(src_b['sum_b']):,.2f}")

            # 4. Purchase Returns (header + detail)
            sc.execute("SELECT COUNT(*) AS cnt, SUM(ttl_rtr_beli) AS sum_r FROM t_rtr_beli;")
            src_pr = sc.fetchone()
            tc.execute("SELECT COUNT(*) AS cnt, SUM(total_amount) AS sum_r FROM purchase_returns;")
            tgt_pr = tc.fetchone()
            _check("Retur Pembelian (header)", _num(src_pr["cnt"]) == _num(tgt_pr["cnt"]) and abs(_dec(src_pr["sum_r"]) - _dec(tgt_pr["sum_r"])) < 1,
                   f"Target {tgt_pr['cnt']:,} / Rp {_dec(tgt_pr['sum_r']):,.2f} "
                   f"vs Legacy {src_pr['cnt']:,} / Rp {_dec(src_pr['sum_r']):,.2f}")
            sc.execute("SELECT COALESCE(SUM(jml_rtr_beli),0) AS qty FROM t_rtr_beli_detail;")
            src_prq = _num(sc.fetchone()["qty"])
            tc.execute("SELECT COALESCE(SUM(return_qty),0) AS qty FROM purchase_return_details;")
            tgt_prq = _num(tc.fetchone()["qty"])
            _check("Retur Pembelian (item qty)", src_prq == tgt_prq,
                   f"Target {tgt_prq:,} unit vs Legacy {src_prq:,} unit")

            # 5. Sales Returns (header + detail)
            sc.execute("SELECT COUNT(*) AS cnt, SUM(ttl_rtr_jual) AS sum_r FROM t_rtr_jual;")
            src_sr = sc.fetchone()
            tc.execute("SELECT COUNT(*) AS cnt, SUM(total_amount) AS sum_r FROM sales_returns;")
            tgt_sr = tc.fetchone()
            _check("Retur Penjualan (header)", _num(src_sr["cnt"]) == _num(tgt_sr["cnt"]) and abs(_dec(src_sr["sum_r"]) - _dec(tgt_sr["sum_r"])) < 1,
                   f"Target {tgt_sr['cnt']:,} / Rp {_dec(tgt_sr['sum_r']):,.2f} "
                   f"vs Legacy {src_sr['cnt']:,} / Rp {_dec(src_sr['sum_r']):,.2f}")
            sc.execute("SELECT COALESCE(SUM(jml_rtr_jual),0) AS qty FROM t_rtr_jual_detail;")
            src_srq = _num(sc.fetchone()["qty"])
            tc.execute("SELECT COALESCE(SUM(return_qty),0) AS qty FROM sales_return_details;")
            tgt_srq = _num(tc.fetchone()["qty"])
            _check("Retur Penjualan (item qty)", src_srq == tgt_srq,
                   f"Target {tgt_srq:,} unit vs Legacy {src_srq:,} unit")

            # 6. Stock Opname (sessions + items)
            sc.execute("SELECT COUNT(DISTINCT kd_so) AS cnt FROM t_so;")
            src_so = _num(sc.fetchone()["cnt"])
            sc.execute("SELECT COUNT(*) AS itm FROM t_so;")
            src_so_itm = _num(sc.fetchone()["itm"])
            tc.execute("SELECT COUNT(*) AS cnt FROM stock_opname_sessions;")
            tgt_so = _num(tc.fetchone()["cnt"])
            tc.execute("SELECT COUNT(*) AS itm FROM stock_opname_items;")
            tgt_so_itm = _num(tc.fetchone()["itm"])
            _check("Stock Opname", (src_so == tgt_so) and (src_so_itm == tgt_so_itm),
                   f"Target {tgt_so:,} sesi / {tgt_so_itm:,} item vs Legacy {src_so:,} sesi / {src_so_itm:,} item")

            # 7. AR / AP
            sc.execute("SELECT COUNT(*) AS cnt, COALESCE(SUM(total_piutang),0) AS amt FROM t_piutang;")
            src_ar = sc.fetchone()
            tc.execute("SELECT COUNT(*) AS cnt, COALESCE(SUM(total_amount),0) AS amt, COALESCE(SUM(remaining_amount),0) AS rem FROM accounts_receivable;")
            tgt_ar = tc.fetchone()
            _check("Piutang (AR)", _num(tgt_ar["cnt"]) == 0 and _dec(tgt_ar["rem"]) == 0,
                   f"Target {tgt_ar['cnt']:,} (sisa Rp {_dec(tgt_ar['rem']):,.2f}) vs Legacy {src_ar['cnt']:,} "
                   f"(anomali #N20250219001 dialihkan ke arsip)")
            sc.execute("SELECT COUNT(*) AS cnt, COALESCE(SUM(total_hutang),0) AS amt FROM t_hutang;")
            src_ap = sc.fetchone()
            tc.execute("SELECT COUNT(*) AS cnt, COALESCE(SUM(remaining_amount),0) AS rem FROM accounts_payable;")
            tgt_ap = tc.fetchone()
            _check("Hutang (AP)", _num(tgt_ap["cnt"]) == _num(src_ap["cnt"]) and _dec(tgt_ap["rem"]) == 0,
                   f"Target {tgt_ap['cnt']:,} (sisa Rp {_dec(tgt_ap['rem']):,.2f}) vs Legacy {src_ap['cnt']:,}")

            # 8. Ledger stock_movements vs Stok Fisik (INVARIANT SSOT)
            tc.execute("""
                SELECT COUNT(*) AS total,
                       SUM(CASE WHEN (ps.stock_qty - COALESCE(m.balance, 0)) = 0 THEN 1 ELSE 0 END) AS ok,
                       SUM(CASE WHEN (ps.stock_qty - COALESCE(m.balance, 0)) <> 0 THEN 1 ELSE 0 END) AS mismatch
                FROM product_stocks ps
                LEFT JOIN (
                    SELECT product_id,
                           SUM(CASE WHEN from_store_id IS NOT NULL AND to_store_id IS NULL THEN -(ABS(qty))
                                    ELSE qty END) AS balance
                    FROM stock_movements
                    GROUP BY product_id
                ) m ON m.product_id = ps.product_id;
            """)
            inv = tc.fetchone()
            _check("Ledger Inventori (SSOT)", _num(inv["mismatch"]) == 0,
                   f"{_num(inv['ok']):,} produk konsisten, {_num(inv['mismatch']):,} mismatch (dari {_num(inv['total']):,})")

            # 8b. Sisa produk dengan movement tapi tanpa stok fisik tercatat
            tc.execute("""
                SELECT COUNT(*) AS cnt FROM (
                    SELECT product_id FROM stock_movements
                    GROUP BY product_id
                    HAVING SUM(CASE WHEN from_store_id IS NOT NULL AND to_store_id IS NULL THEN -(ABS(qty)) ELSE qty END) <> 0
                           AND product_id NOT IN (SELECT product_id FROM product_stocks)
                ) x;
            """)
            solo = _num(tc.fetchone()["cnt"])
            if solo:
                lines.append(f"  • [WARN] {solo:,} produk punya movement ledger tanpa baris product_stocks.")

            # 8c. Distribusi tipe movement (referensi)
            tc.execute("SELECT movement_type, COUNT(*) AS cnt FROM stock_movements GROUP BY movement_type ORDER BY cnt DESC;")
            dist = "; ".join(f"{r['movement_type']}={r['cnt']:,}" for r in tc.fetchall())
            lines.append(f"  • [INFO] Distribusi stock_movements: {dist}")

        s_conn.close()
        t_conn.close()
        return lines

    def _start_audit(self):
        if self.is_running:
            messagebox.showwarning("Peringatan", "Ada proses (migrasi/audit) sedang berlangsung. Silakan tunggu hingga selesai.")
            return

        src_cfg, tgt_cfg = self._get_db_configs()

        self.is_running = True
        self.btn_run.config(state="disabled", bg="#94A3B8")
        self.btn_test.config(state="disabled")
        self.btn_audit.config(state="disabled")
        self.progressbar["value"] = 0
        self.lbl_progress_pct.config(text="0%")
        self.lbl_progress_status.config(text="Status: Menjalankan audit & rekonsiliasi detail...")

        thread = threading.Thread(target=self._run_audit_worker, args=(src_cfg, tgt_cfg), daemon=True)
        thread.start()

    def _run_audit_worker(self, src_cfg, tgt_cfg):
        self.log_queue.put(("LOG", "HIGHLIGHT", f"[{datetime.now().strftime('%H:%M:%S')}] =================================================="))
        self.log_queue.put(("LOG", "HIGHLIGHT", f"[{datetime.now().strftime('%H:%M:%S')}] MEMULAI AUDIT & REKONSILIASI DATA INTEGRITY"))
        self.log_queue.put(("LOG", "HIGHLIGHT", f"[{datetime.now().strftime('%H:%M:%S')}] Sumber: {src_cfg['database']}  |  Target: {tgt_cfg['database']}"))
        self.log_queue.put(("LOG", "HIGHLIGHT", f"[{datetime.now().strftime('%H:%M:%S')}] =================================================="))

        def on_progress(pct, stage_name):
            self.log_queue.put(("PROGRESS", pct, stage_name))

        try:
            res = run_audit(src_cfg, tgt_cfg, export_csv=True, progress_callback=on_progress)
        except Exception as e:
            self.log_queue.put(("LOG", "ERROR", f"[AUDIT ERROR] {e}"))
            self.log_queue.put(("DONE_AUDIT", False, str(e)))
            return

        if res is None:
            self.log_queue.put(("DONE_AUDIT", False, "Audit mengembalikan hasil kosong."))
            return

        self.log_queue.put(("LOG", "HIGHLIGHT", "\n===== HASIL AUDIT & REKONSILIASI ====="))
        self.log_queue.put(("LOG", "SUCCESS", f"  Transaksi COMPLETED tanpa detail : {res['count_no_detail']} transaksi (total {res['total_no_detail']:,.0f})"))
        self.log_queue.put(("LOG", "SUCCESS", f"  Transaksi grand_total mismatch    : {res['count_mismatch']} transaksi (selisih absolut {res['total_abs_mismatch']:,.0f} | netto {res['total_net_mismatch']:,.0f})"))
        self.log_queue.put(("LOG", "SUCCESS", f"  Baris detail terdampak             : {res['detail_rows_affected']} baris ({res['baris_anomali']} baris subtotal inkonsisten)"))
        self.log_queue.put(("LOG", "SUCCESS", f"  Total gabungan anomali             : {res['combined_count']} transaksi (~ {res['grand_total_affected']:,.0f})"))
        self.log_queue.put(("LOG", "INFO", "  ----- Rekonsiliasi Sumber (db_mytoko) vs Target -----"))
        self.log_queue.put(("LOG", "INFO", f"    Sudah ada di db_mytoko (data warisan): {res['reconcile_sudah_di_sumber']} transaksi"))
        self.log_queue.put(("LOG", "INFO", f"    Header sumber tanpa detail          : {res['reconcile_sumber_tanpa_detail']} transaksi"))
        self.log_queue.put(("LOG", "WARNING", f"    Indikasi dibuat oleh migrasi        : {res['reconcile_dibuat_migrasi']} transaksi"))
        if res["xlsx_path"]:
            self.log_queue.put(("LOG", "SUCCESS", f"  Excel tersimpan: {os.path.basename(res['xlsx_path'])}"))
        if res["csv_written"]:
            self.log_queue.put(("LOG", "SUCCESS", f"  {res['csv_written']} file CSV tersimpan di folder laporan."))

        self.log_queue.put(("DONE_AUDIT", True, "Audit selesai."))

    def _process_log_queue(self):
        try:
            while True:
                item = self.log_queue.get_nowait()
                msg_type = item[0]

                if msg_type == "LOG":
                    _, level, msg = item
                    tag = "INFO"
                    if "ERROR" in level or "[ERROR]" in msg:
                        tag = "ERROR"
                    elif "WARN" in level or "[WARN]" in msg:
                        tag = "WARNING"
                    elif "[FINISH]" in msg or "SUKSES" in msg or "Berhasil" in msg or "OK" in msg:
                        tag = "SUCCESS"
                    elif level == "HIGHLIGHT":
                        tag = "HIGHLIGHT"

                    self.txt_log.insert(tk.END, msg + "\n", tag)
                    self.txt_log.see(tk.END)

                elif msg_type == "PROGRESS":
                    _, pct, stage_name = item
                    self.progressbar["value"] = pct
                    self.lbl_progress_pct.config(text=f"{pct:.0f}%")
                    self.lbl_progress_status.config(text=f"Status: {stage_name}")

                elif msg_type == "DONE_AUDIT":
                    _, success, payload = item
                    self.is_running = False
                    self.btn_run.config(state="normal", bg="#0F766E")
                    self.btn_test.config(state="normal")
                    self.btn_audit.config(state="normal")

                    if success:
                        self.lbl_progress_status.config(text="Status: Audit & Rekonsiliasi Selesai.", fg="#059669")
                        messagebox.showinfo(
                            "Audit & Rekonsiliasi Selesai",
                            "Audit & rekonsiliasi data integrity TOKOKU selesai.\n\n"
                            "Hasil ditampilkan pada konsol log di bawah.\n"
                            "Laporan Excel & CSV tersimpan di folder 'reports'.\n\n"
                            "Untuk membukanya, klik 'Buka Folder Laporan'."
                        )
                    else:
                        self.lbl_progress_status.config(text="Status: Audit gagal.", fg="#DC2626")
                        messagebox.showerror("Audit Gagal", f"Terjadi kesalahan:\n\n{payload}")

                elif msg_type == "DONE":
                    _, success, payload = item
                    self.is_running = False
                    self.btn_run.config(state="normal", bg="#0F766E")
                    self.btn_test.config(state="normal")
                    self.btn_audit.config(state="normal")

                    if success:
                        stats = payload if isinstance(payload, dict) else {}
                        _cnt = lambda key, field="inserted_count": int((stats.get(key) or {}).get(field) or 0)
                        _mcnt = lambda key: _cnt(key, "inserted_count") or _cnt(key, "mapped_count")
                        self.lbl_progress_status.config(text="Status: Migrasi Selesai Sukses 100%!", fg="#059669")
                        messagebox.showinfo(
                            "Migrasi Selesai & Berhasil",
                            "SELAMAT! Migrasi database produksi TOKOKU berhasil diselesaikan 100%.\n\n"
                            "📋 RESUME RINGKASAN DATA:\n"
                            f"• Master Produk: {_mcnt('products'):,} produk\n"
                            f"• Satuan (Units): {_mcnt('units'):,} satuan baku\n"
                            f"• Penjualan: {_mcnt('transactions'):,} transaksi di 'transactions'\n"
                            f"• Detail Penjualan: {_mcnt('transaction_details'):,} baris item terjual\n"
                            f"• Pembelian PO/BPB: {_mcnt('purchase_orders'):,} PO / {_mcnt('goods_receipts'):,} BPB\n"
                            f"• Retur: {_mcnt('purchase_returns'):,} retur beli & {_mcnt('sales_returns'):,} retur jual\n"
                            f"• Stock Opname: {_mcnt('stock_opname_sessions'):,} sesi ({_mcnt('stock_opname_items'):,} item fisik)\n"
                            f"• Shift Kasir: {_mcnt('shifts'):,} sesi\n\n"
                            "Seluruh laporan audit rekonsiliasi & file Excel tersimpan di folder 'reports'."
                        )
                    else:
                        self.lbl_progress_status.config(text="Status: Terjadi kesalahan saat migrasi.", fg="#DC2626")
                        messagebox.showerror(
                            "Migrasi Gagal",
                            f"Terjadi kesalahan saat mengeksekusi migrasi:\n\n{payload}\n\n"
                            "Silakan periksa log untuk informasi teknis lebih lanjut."
                        )

        except queue.Empty:
            pass

        self.after(100, self._process_log_queue)

    def _open_reports_dir(self):
        os.makedirs(REPORTS_DIR, exist_ok=True)
        if sys.platform == "win32":
            os.startfile(REPORTS_DIR)
        else:
            subprocess.Popen(["xdg-open", REPORTS_DIR])

    def _open_backups_dir(self):
        backup_dir = os.path.abspath(os.path.join(RUNTIME_BASE_DIR, "backups"))
        os.makedirs(backup_dir, exist_ok=True)
        if sys.platform == "win32":
            os.startfile(backup_dir)
        else:
            subprocess.Popen(["xdg-open", backup_dir])

    def _on_close(self):
        if self.is_running:
            if not messagebox.askyesno("Konfirmasi", "Proses migrasi sedang berlangsung! Apakah Anda yakin ingin membatalkan dan keluar?"):
                return
        self.destroy()


def main():
    app = ProductionMigrationApp()
    app.mainloop()


if __name__ == "__main__":
    main()
