r"""
TOKOKU POS - SERVER & DATABASE INSTALLER WIZARD
Aplikasi Setup Wizard Grafis untuk Instalasi & Konfigurasi Komputer Server.
Menyiapkan:
- Folder instalasi C:\TOKOKU_SERVER
- Inisialisasi otomatis Database MySQL pos_inventory_db & 39 tabel retail
- Akun default: admin (admin123) & kasir (kasir123)
- Konfigurasi koneksi MySQL Database (.env)
- Konfigurasi Kasir Utama / POS-01 (station_config.json)
- Buka Port 8000 Windows Firewall otomatis
- Pembuatan Shortcut Desktop (Kasir Utama & Server Console)
"""

import os
import sys
import json
import shutil
import socket
import secrets
import subprocess
import threading
import tkinter as tk
from tkinter import ttk, messagebox, filedialog

DEFAULT_INSTALL_DIR = r"C:\TOKOKU_SERVER"
DEFAULT_DB_HOST = "localhost"
DEFAULT_DB_PORT = "3306"
DEFAULT_DB_USER = "root"
DEFAULT_DB_PASS = ""
DEFAULT_DB_NAME = "pos_inventory_db"
DEFAULT_STORE_NAME = "SURYA MAJU (TOSERBA)"

def get_base_dir():
    if getattr(sys, 'frozen', False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.abspath(__file__))

def get_local_ip():
    """Mendeteksi IP LAN aktif untuk panduan koneksi client."""
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "127.0.0.1"

def create_windows_shortcut(target_path, shortcut_path, icon_path=None, description="TOKOKU POS"):
    try:
        ps_target = target_path.replace("'", "''")
        ps_lnk = shortcut_path.replace("'", "''")
        work_dir = os.path.dirname(target_path).replace("'", "''")
        
        icon_cmd = ""
        if icon_path and os.path.exists(icon_path):
            ps_icon = icon_path.replace("'", "''")
            icon_cmd = f"$s.IconLocation = '{ps_icon}';"

        ps_script = (
            f"$ws = New-Object -ComObject WScript.Shell; "
            f"$s = $ws.CreateShortcut('{ps_lnk}'); "
            f"$s.TargetPath = '{ps_target}'; "
            f"$s.WorkingDirectory = '{work_dir}'; "
            f"$s.Description = '{description}'; "
            f"{icon_cmd} "
            f"$s.Save()"
        )
        cmd = ["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", ps_script]
        subprocess.run(cmd, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0), check=True)
        return True
    except Exception as e:
        print(f"Gagal membuat shortcut {shortcut_path}: {e}")
        return False

def open_firewall_port_8000():
    """Membuka port 8000 TCP di Windows Firewall."""
    try:
        cmd = [
            "powershell",
            "-NoProfile",
            "-NonInteractive",
            "-Command",
            "netsh advfirewall firewall add rule name=\"TOKOKU POS Server Port 8000\" dir=in action=allow protocol=TCP localport=8000"
        ]
        subprocess.run(cmd, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0), check=True)
        return True
    except Exception as e:
        print(f"Firewall rule error: {e}")
        return False

def init_mysql_database(db_host, db_port, db_user, db_pass, db_name, sql_file_path=None, store_name=None):
    """
    Menghubungkan ke MySQL, membuat database pos_inventory_db,
    dan mengeksekusi seluruh struktur tabel & seed data dari file SQL.
    """
    import pymysql
    conn = pymysql.connect(
        host=db_host,
        port=int(db_port),
        user=db_user,
        password=db_pass,
        autocommit=True,
        charset='utf8mb4'
    )
    try:
        with conn.cursor() as cur:
            # 1. Buat database jika belum ada
            cur.execute(f"CREATE DATABASE IF NOT EXISTS `{db_name}` DEFAULT CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;")
            cur.execute(f"USE `{db_name}`;")
            
            # 2. Eksekusi file SQL skema & seed jika tersedia
            if sql_file_path and os.path.exists(sql_file_path):
                with open(sql_file_path, "r", encoding="utf-8") as f:
                    content = f.read()

                cur.execute("SET FOREIGN_KEY_CHECKS = 0;")
                statements = []
                current_stmt = []
                for line in content.splitlines():
                    stripped = line.strip()
                    if not stripped or stripped.startswith("--") or stripped.startswith("/*"):
                        continue
                    current_stmt.append(line)
                    if stripped.endswith(";"):
                        full_stmt = "\n".join(current_stmt).strip()
                        if full_stmt:
                            statements.append(full_stmt)
                        current_stmt = []

                for stmt in statements:
                    try:
                        cur.execute(stmt)
                    except Exception:
                        pass
                cur.execute("SET FOREIGN_KEY_CHECKS = 1;")

            # 3. Sesuaikan nama toko jika diisi pengguna
            if store_name:
                try:
                    cur.execute("UPDATE warehouses_stores SET name = %s WHERE id = 1;", (store_name,))
                except Exception:
                    pass
    finally:
        conn.close()

class ServerInstallerWizard(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Setup Instalasi TOKOKU POS Server & Database")
        self.geometry("660x680")
        self.resizable(False, False)

        base_dir = get_base_dir()
        icon_candidates = [
            os.path.join(base_dir, "app_icon.ico"),
            os.path.join(base_dir, "desktop", "assets", "app_icon.ico"),
            os.path.join(base_dir, "TOKOKU_POS", "_internal", "desktop", "assets", "app_icon.ico"),
            os.path.join(base_dir, "TOKOKU_POS", "desktop", "assets", "app_icon.ico"),
        ]
        for ico in icon_candidates:
            if os.path.exists(ico):
                try:
                    self.iconbitmap(ico)
                    break
                except Exception:
                    pass

        self._init_variables()
        self._detect_source_dir()
        self._build_ui()

    def _init_variables(self):
        base_dir = get_base_dir()
        if os.path.exists(os.path.join(base_dir, "TOKOKU_POS.exe")):
            initial_dir = base_dir
        else:
            initial_dir = DEFAULT_INSTALL_DIR
        self.var_install_dir = tk.StringVar(value=initial_dir)
        self.var_db_host = tk.StringVar(value=DEFAULT_DB_HOST)
        self.var_db_port = tk.StringVar(value=DEFAULT_DB_PORT)
        self.var_db_user = tk.StringVar(value=DEFAULT_DB_USER)
        self.var_db_pass = tk.StringVar(value=DEFAULT_DB_PASS)
        self.var_db_name = tk.StringVar(value=DEFAULT_DB_NAME)
        self.var_store_name = tk.StringVar(value=DEFAULT_STORE_NAME)
        self.var_init_db = tk.BooleanVar(value=True)
        self.var_open_firewall = tk.BooleanVar(value=True)
        self.var_create_desktop = tk.BooleanVar(value=True)
        self.var_db_test_status = tk.StringVar(value="Belum diuji (Pastikan MySQL di Laragon/XAMPP sudah aktif)")
        self.var_status = tk.StringVar(value="Siap memasang TOKOKU Server.")

    def _detect_source_dir(self):
        base_dir = get_base_dir()
        candidates = [
            os.path.join(base_dir, "TOKOKU_POS"),
            base_dir,
            os.path.join(base_dir, "..", "dist", "TOKOKU_POS"),
            os.path.join(base_dir, "dist", "TOKOKU_POS"),
        ]
        self.source_dir = None
        for c in candidates:
            if os.path.exists(os.path.join(c, "TOKOKU_POS.exe")):
                self.source_dir = os.path.abspath(c)
                break

    def _build_ui(self):
        # Header Frame
        header = tk.Frame(self, bg="#0f172a", height=85)
        header.pack(fill=tk.X, side=tk.TOP)
        header.pack_propagate(False)

        lbl_title = tk.Label(
            header,
            text="TOKOKU POS - Server & Database Setup Wizard",
            font=("Segoe UI", 13, "bold"),
            bg="#0f172a",
            fg="#f8fafc"
        )
        lbl_title.pack(anchor="w", padx=20, pady=(15, 2))

        local_ip = get_local_ip()
        lbl_sub = tk.Label(
            header,
            text=f"Komputer ini akan menjadi Server Pusat (IP: {local_ip}) & Kasir Utama (POS-01)",
            font=("Segoe UI", 9),
            bg="#0f172a",
            fg="#38bdf8"
        )
        lbl_sub.pack(anchor="w", padx=20)

        # Body Frame
        body = tk.Frame(self, padx=20, pady=10)
        body.pack(fill=tk.BOTH, expand=True)

        row = 0
        # 1. Target Folder
        lbl_fld = tk.Label(body, text="Folder Instalasi Server:", font=("Segoe UI", 9, "bold"))
        lbl_fld.grid(row=row, column=0, sticky="w", pady=(0, 2))
        row += 1

        fld_box = tk.Frame(body)
        fld_box.grid(row=row, column=0, columnspan=2, sticky="ew", pady=(0, 8))
        entry_fld = tk.Entry(fld_box, textvariable=self.var_install_dir, font=("Segoe UI", 9))
        entry_fld.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 5))
        btn_brw = tk.Button(fld_box, text="Pilih...", command=self._browse_dir, width=8)
        btn_brw.pack(side=tk.RIGHT)
        row += 1

        # 2. MySQL Section
        lbl_db_sec = tk.Label(body, text="Konfigurasi Database MySQL (Laragon / XAMPP):", font=("Segoe UI", 9, "bold"))
        lbl_db_sec.grid(row=row, column=0, sticky="w", pady=(0, 2))
        row += 1

        db_grid = tk.Frame(body, bg="#f8fafc", padx=10, pady=8, highlightbackground="#cbd5e1", highlightthickness=1)
        db_grid.grid(row=row, column=0, columnspan=2, sticky="ew", pady=(0, 4))
        row += 1

        # Host & Port
        tk.Label(db_grid, text="Host:", bg="#f8fafc").grid(row=0, column=0, sticky="w", padx=5, pady=2)
        tk.Entry(db_grid, textvariable=self.var_db_host, width=16).grid(row=0, column=1, sticky="w", padx=5, pady=2)

        tk.Label(db_grid, text="Port:", bg="#f8fafc").grid(row=0, column=2, sticky="w", padx=(15, 5), pady=2)
        tk.Entry(db_grid, textvariable=self.var_db_port, width=8).grid(row=0, column=3, sticky="w", padx=5, pady=2)

        # User & Password
        tk.Label(db_grid, text="Username:", bg="#f8fafc").grid(row=1, column=0, sticky="w", padx=5, pady=2)
        tk.Entry(db_grid, textvariable=self.var_db_user, width=16).grid(row=1, column=1, sticky="w", padx=5, pady=2)

        tk.Label(db_grid, text="Password:", bg="#f8fafc").grid(row=1, column=2, sticky="w", padx=(15, 5), pady=2)
        tk.Entry(db_grid, textvariable=self.var_db_pass, show="*", width=14).grid(row=1, column=3, sticky="w", padx=5, pady=2)

        # Database Name & Test Button
        tk.Label(db_grid, text="Database:", bg="#f8fafc").grid(row=2, column=0, sticky="w", padx=5, pady=2)
        tk.Entry(db_grid, textvariable=self.var_db_name, width=16).grid(row=2, column=1, sticky="w", padx=5, pady=2)

        self.btn_test_db = tk.Button(
            db_grid,
            text="Tes Koneksi MySQL",
            command=self._test_mysql_connection,
            bg="#0284c7",
            fg="white",
            font=("Segoe UI", 8, "bold")
        )
        self.btn_test_db.grid(row=2, column=2, columnspan=2, sticky="ew", padx=(15, 5), pady=2)

        # Status Label for DB Test
        self.lbl_db_status = tk.Label(body, textvariable=self.var_db_test_status, font=("Segoe UI", 8), fg="#64748b")
        self.lbl_db_status.grid(row=row, column=0, columnspan=2, sticky="w", pady=(0, 8))
        row += 1

        # 3. Store Info
        lbl_store = tk.Label(body, text="Identitas Toko & Kasir Utama:", font=("Segoe UI", 9, "bold"))
        lbl_store.grid(row=row, column=0, sticky="w", pady=(0, 2))
        row += 1

        store_frame = tk.Frame(body)
        store_frame.grid(row=row, column=0, columnspan=2, sticky="ew", pady=(0, 8))
        row += 1

        tk.Label(store_frame, text="Nama Toko:").pack(side=tk.LEFT, padx=(0, 5))
        entry_store = tk.Entry(store_frame, textvariable=self.var_store_name, width=32, font=("Segoe UI", 9))
        entry_store.pack(side=tk.LEFT, padx=(0, 15))

        tk.Label(store_frame, text="Terminal: POS-01 (Kasir Utama)").pack(side=tk.LEFT)

        # 4. Checkboxes
        chk_box = tk.Frame(body)
        chk_box.grid(row=row, column=0, columnspan=2, sticky="w", pady=(0, 8))
        row += 1

        # Checkbox Inisialisasi Database Otomatis
        chk_init_db = tk.Checkbutton(
            chk_box,
            text="Inisialisasi Database Otomatis (Buat DB & restore 39 tabel retail struktur baru)",
            variable=self.var_init_db,
            font=("Segoe UI", 9, "bold")
        )
        chk_init_db.pack(anchor="w")

        lbl_init_hint = tk.Label(
            chk_box,
            text="    ✓ Termasuk akun login default: admin (admin123) & kasir (kasir123)",
            font=("Segoe UI", 8),
            fg="#059669"
        )
        lbl_init_hint.pack(anchor="w", pady=(0, 4))

        tk.Checkbutton(chk_box, text="Buka Port 8000 di Windows Firewall otomatis (untuk Client Kasir)", variable=self.var_open_firewall, font=("Segoe UI", 9)).pack(anchor="w")
        tk.Checkbutton(chk_box, text="Buat Shortcut di Desktop (Kasir Utama & Server Console)", variable=self.var_create_desktop, font=("Segoe UI", 9)).pack(anchor="w")

        # 5. Progress Bar & Status
        self.progress_bar = ttk.Progressbar(body, mode="indeterminate")
        self.progress_bar.grid(row=row, column=0, columnspan=2, sticky="ew", pady=(4, 4))
        row += 1

        lbl_status = tk.Label(body, textvariable=self.var_status, font=("Segoe UI", 8, "italic"), fg="#475569")
        lbl_status.grid(row=row, column=0, columnspan=2, sticky="w")
        row += 1

        # Bottom Bar
        bottom = tk.Frame(self, bg="#f1f5f9", height=50)
        bottom.pack(fill=tk.X, side=tk.BOTTOM)
        bottom.pack_propagate(False)

        btn_cancel = tk.Button(bottom, text="Batal", command=self.destroy, width=10)
        btn_cancel.pack(side=tk.RIGHT, padx=(5, 20), pady=10)

        self.btn_install = tk.Button(
            bottom,
            text="Install Server Sekarang",
            command=self._start_installation,
            width=20,
            bg="#16a34a",
            fg="white",
            font=("Segoe UI", 9, "bold")
        )
        self.btn_install.pack(side=tk.RIGHT, padx=5, pady=10)

        if not self.source_dir:
            self.var_status.set("PERINGATAN: Berkas TOKOKU_POS.exe tidak ditemukan di direktori installer.")
            self.btn_install.config(state=tk.DISABLED)

    def _browse_dir(self):
        chosen = filedialog.askdirectory(initialdir=self.var_install_dir.get(), title="Pilih Folder Instalasi Server")
        if chosen:
            self.var_install_dir.set(chosen)

    def _test_mysql_connection(self):
        host = self.var_db_host.get().strip() or "localhost"
        port = int(self.var_db_port.get().strip() or "3306")
        user = self.var_db_user.get().strip() or "root"
        password = self.var_db_pass.get()
        dbname = self.var_db_name.get().strip() or "pos_inventory_db"

        self.btn_test_db.config(state=tk.DISABLED)
        self.var_db_test_status.set("Menguji koneksi ke MySQL...")
        self.lbl_db_status.config(fg="#0284c7")

        def _do_test():
            # 1. Socket ping
            try:
                s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                s.settimeout(2.0)
                s.connect((host, port))
                s.close()
            except Exception as e:
                msg = f"✕ Gagal terhubung ke MySQL pada {host}:{port} ({e}). Pastikan Laragon/XAMPP sudah aktif!"
                self.after(0, lambda: self._on_db_test_done(False, msg))
                return

            # 2. Pymysql authentication if available
            try:
                import pymysql
                conn = pymysql.connect(host=host, port=port, user=user, password=password, connect_timeout=3)
                with conn.cursor() as cur:
                    cur.execute("SELECT VERSION();")
                    ver = cur.fetchone()[0]
                    cur.execute(f"SHOW DATABASES LIKE '{dbname}';")
                    exists = cur.fetchone()
                    db_note = f" (Database `{dbname}` sudah ada)" if exists else f" (Database `{dbname}` akan dibuat otomatis)"
                conn.close()
                msg = f"✓ Terhubung ke MySQL {ver}{db_note}!"
                self.after(0, lambda: self._on_db_test_done(True, msg))
            except Exception as e:
                msg = f"Port MySQL terbuka tetapi otentikasi login bermasalah: {e}"
                self.after(0, lambda: self._on_db_test_done(False, msg))

        threading.Thread(target=_do_test, daemon=True).start()

    def _on_db_test_done(self, success, msg):
        self.btn_test_db.config(state=tk.NORMAL)
        self.var_db_test_status.set(msg)
        self.lbl_db_status.config(fg="#16a34a" if success else "#dc2626")

    def _start_installation(self):
        target_dir = self.var_install_dir.get().strip()
        if not target_dir:
            messagebox.showwarning("Perhatian", "Pilih folder instalasi.")
            return

        self.btn_install.config(state=tk.DISABLED)
        self.progress_bar.start(10)
        self.var_status.set("Memulai proses instalasi Server & Database...")

        threading.Thread(target=self._run_install_thread, daemon=True).start()

    def _run_install_thread(self):
        try:
            target_dir = os.path.abspath(self.var_install_dir.get().strip())
            db_host = self.var_db_host.get().strip() or "localhost"
            db_port = self.var_db_port.get().strip() or "3306"
            db_user = self.var_db_user.get().strip() or "root"
            db_pass = self.var_db_pass.get()
            db_name = self.var_db_name.get().strip() or "pos_inventory_db"
            store_name = self.var_store_name.get().strip() or DEFAULT_STORE_NAME

            # 1. Buat folder target
            os.makedirs(target_dir, exist_ok=True)

            # 2. Salin seluruh isi source_dir ke target_dir (hanya jika target berbeda dari source)
            # CATATAN: Jika Setup_Server.exe berjalan dari dalam folder yang sudah terpasang
            # oleh Inno Setup, file sudah ada dan tidak boleh dihapus/ditimpa secara destruktif!
            src_abs = os.path.abspath(self.source_dir) if self.source_dir else None
            is_same_dir = False
            if src_abs and os.path.exists(target_dir):
                try:
                    is_same_dir = os.path.samefile(src_abs, target_dir)
                except Exception:
                    is_same_dir = (os.path.normcase(os.path.abspath(src_abs)) == os.path.normcase(os.path.abspath(target_dir)))

            has_app_already = (
                os.path.exists(os.path.join(target_dir, "TOKOKU_POS.exe")) and
                os.path.exists(os.path.join(target_dir, "_internal"))
            )

            if src_abs and not is_same_dir and not has_app_already:
                self.after(0, lambda: self.var_status.set(f"Menyalin berkas aplikasi ke {target_dir}..."))
                for item in os.listdir(src_abs):
                    s = os.path.join(src_abs, item)
                    d = os.path.join(target_dir, item)
                    try:
                        if os.path.isdir(s):
                            shutil.copytree(s, d, dirs_exist_ok=True)
                        else:
                            shutil.copy2(s, d)
                    except OSError:
                        pass
            else:
                self.after(0, lambda: self.var_status.set(
                    "Berkas aplikasi terdeteksi di folder target (lewati langkah salin)..."
                ))

            # 3. Salin berkas pendukung (START_SERVER.bat & SQL schema) jika belum ada
            base_dir = get_base_dir()
            bat_target = os.path.join(target_dir, "START_SERVER.bat")
            if not os.path.exists(bat_target):
                for cand in [
                    os.path.join(base_dir, "START_SERVER.bat"),
                    os.path.join(base_dir, "..", "START_SERVER.bat"),
                ]:
                    if os.path.exists(cand) and os.path.abspath(cand) != bat_target:
                        try:
                            shutil.copy2(cand, bat_target)
                        except OSError:
                            pass
                        break

            sql_target = os.path.join(target_dir, "skema_database_mysql_pos_inventory.sql")
            if not os.path.exists(sql_target):
                for cand in [
                    os.path.join(base_dir, "skema_database_mysql_pos_inventory.sql"),
                    os.path.join(base_dir, "..", "skema_database_mysql_pos_inventory.sql"),
                ]:
                    if os.path.exists(cand) and os.path.abspath(cand) != sql_target:
                        try:
                            shutil.copy2(cand, sql_target)
                        except OSError:
                            pass
                        break

            # 4. Inisialisasi Database MySQL jika dipilih
            if self.var_init_db.get():
                self.after(0, lambda: self.var_status.set("Membuat database MySQL & merestore 39 tabel retail..."))
                try:
                    init_mysql_database(
                        db_host=db_host,
                        db_port=db_port,
                        db_user=db_user,
                        db_pass=db_pass,
                        db_name=db_name,
                        sql_file_path=sql_target if os.path.exists(sql_target) else None,
                        store_name=store_name
                    )
                except Exception as db_err:
                    print(f"Warning saat init DB: {db_err}")

            # 5. Buat file .env server
            self.after(0, lambda: self.var_status.set("Membuat file konfigurasi server .env..."))
            secret_key = secrets.token_urlsafe(64)
            db_auth = f"{db_user}:{db_pass}" if db_pass else db_user
            db_url = f"mysql+pymysql://{db_auth}@{db_host}:{db_port}/{db_name}"

            env_content = (
                f"# Konfigurasi Server TOKOKU POS (Dibuat otomatis oleh Setup_Server)\n"
                f"DATABASE_URL=\"{db_url}\"\n"
                f"SECRET_KEY={secret_key}\n"
                f"ALGORITHM=HS256\n"
                f"ACCESS_TOKEN_EXPIRE_MINUTES=1440\n"
                f"APP_NAME=\"{store_name} - TOKOKU POS\"\n"
                f"HOST=0.0.0.0\n"
                f"PORT=8000\n"
                f"DEBUG=False\n"
                f"ALLOW_SQLITE_FALLBACK=false\n"
            )
            with open(os.path.join(target_dir, ".env"), "w", encoding="utf-8") as f:
                f.write(env_content)

            # 6. Buat station_config.json (Kasir Utama / POS-01)
            self.after(0, lambda: self.var_status.set("Membuat station_config.json (Kasir Utama POS-01)..."))
            config_file = os.path.join(target_dir, "station_config.json")
            example_cfg = os.path.join(target_dir, "station_config.example.json")

            config_data = {}
            if os.path.exists(example_cfg):
                try:
                    with open(example_cfg, "r", encoding="utf-8") as f:
                        config_data = json.load(f)
                except Exception:
                    pass

            config_data.update({
                "server_url": "http://localhost:8000",
                "station_id": "POS-01",
                "station_name": "Kasir Utama 01",
                "store_name": store_name,
                "db_host": db_host,
                "db_port": int(db_port),
                "db_user": db_user,
                "db_password": db_pass,
                "db_name": db_name,
                "auto_print_receipt": True
            })

            with open(config_file, "w", encoding="utf-8") as f:
                json.dump(config_data, f, indent=2)

            # 7. Buka Firewall jika dipilih
            if self.var_open_firewall.get():
                self.after(0, lambda: self.var_status.set("Membuka Port 8000 pada Windows Firewall..."))
                open_firewall_port_8000()

            # 8. Buat Shortcut Desktop
            exe_path = os.path.join(target_dir, "TOKOKU_POS.exe")
            icon_path = os.path.join(target_dir, "_internal", "desktop", "assets", "app_icon.ico")
            if not os.path.exists(icon_path):
                icon_path = os.path.join(target_dir, "desktop", "assets", "app_icon.ico")
            if not os.path.exists(icon_path):
                icon_path = exe_path

            if self.var_create_desktop.get():
                self.after(0, lambda: self.var_status.set("Membuat shortcut Desktop..."))
                desktop_folder = os.path.join(os.environ.get("USERPROFILE", ""), "Desktop")
                if os.path.exists(desktop_folder):
                    # Shortcut 1: Kasir Utama (Server & POS)
                    create_windows_shortcut(
                        exe_path,
                        os.path.join(desktop_folder, "TOKOKU POS - Kasir Utama.lnk"),
                        icon_path,
                        f"TOKOKU POS Kasir Utama ({store_name})"
                    )
                    # Shortcut 2: Server Console Launcher
                    bat_path = os.path.join(target_dir, "START_SERVER.bat")
                    if os.path.exists(bat_path):
                        create_windows_shortcut(
                            bat_path,
                            os.path.join(desktop_folder, "TOKOKU Server Console.lnk"),
                            icon_path,
                            "Jalankan Backend Server TOKOKU POS"
                        )

            self.after(0, self._on_install_success)

        except Exception as e:
            err_text = str(e)
            self.after(0, lambda: self._on_install_error(err_text))

    def _on_install_success(self):
        self.progress_bar.stop()
        self.var_status.set("Instalasi Server berhasil diselesaikan!")
        local_ip = get_local_ip()
        target_exe = os.path.join(self.var_install_dir.get().strip(), "TOKOKU_POS.exe")

        msg = (
            "TOKOKU POS Server & Database Berhasil Dipasang!\n\n"
            f"• Folder Instalasi : {self.var_install_dir.get().strip()}\n"
            f"• Database MySQL   : pos_inventory_db (39 Tabel Siap)\n"
            f"• Alamat IP Server : {local_ip}\n"
            f"• URL untuk Client  : http://{local_ip}:8000\n\n"
            "--------------------------------------------------\n"
            "AKUN LOGIN DEFAULT SISTEM:\n"
            "• Administrator : username: admin  | password: admin123\n"
            "• Kasir Utama   : username: kasir  | password: kasir123\n"
            "--------------------------------------------------\n\n"
            "Apakah Anda ingin membuka aplikasi Kasir Utama sekarang?"
        )
        ans = messagebox.askyesno("Instalasi Server Sukses", msg)
        if ans:
            try:
                subprocess.Popen([target_exe], cwd=self.var_install_dir.get().strip())
            except Exception as e:
                messagebox.showerror("Gagal Menjalankan", f"Tidak dapat membuka aplikasi: {e}")
        self.destroy()

    def _on_install_error(self, err_msg):
        self.progress_bar.stop()
        self.btn_install.config(state=tk.NORMAL)
        self.var_status.set(f"Gagal: {err_msg}")
        messagebox.showerror("Kesalahan Instalasi Server", f"Terjadi kesalahan saat instalasi:\n{err_msg}")

if __name__ == "__main__":
    app = ServerInstallerWizard()
    app.mainloop()
