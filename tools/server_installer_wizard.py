r"""
TOKOKU POS - SERVER & DATABASE INSTALLER WIZARD
Aplikasi Setup Wizard Grafis untuk Instalasi & Konfigurasi Komputer Server.
Menyiapkan:
- Folder instalasi D:\TOKOKU_SERVER
- Inisialisasi otomatis Database MySQL pos_inventory_db & 39 tabel retail
- Akun default: admin & kasir (password acak dibuat otomatis per instalasi)
- Konfigurasi koneksi MySQL Database (.env)
- Konfigurasi Kasir Utama / POS-01 (station_config.json)
- Buka Port 8000 Windows Firewall otomatis
- Pembuatan Shortcut Desktop (Kasir Utama & Server Console)
"""

import os
import re
import json
import shutil
import socket
import secrets
import subprocess
import threading
import tkinter as tk
from tkinter import ttk, messagebox, filedialog
from urllib.parse import quote_plus

DEFAULT_INSTALL_DIR = r"D:\TOKOKU_SERVER"
DEFAULT_DB_HOST = "localhost"
DEFAULT_DB_PORT = "3306"
DEFAULT_DB_USER = "root"
DEFAULT_DB_PASS = ""
DEFAULT_DB_NAME = "pos_inventory_db"
DEFAULT_STORE_NAME = "SURYA MAJU (TOSERBA)"

try:
    from tools.installer_common import get_base_dir, create_windows_shortcut
except ImportError:
    from installer_common import get_base_dir, create_windows_shortcut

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

def open_firewall_port_8000():
    """
    Membuka port 8000 pada Windows Firewall untuk profil Private & Domain
    (LAN toko) dan subnet lokal saja - bukan untuk semua profil (termasuk Public)
    dan semua alamat asal seperti sebelumnya. Aturan lama dengan nama yang sama
    dihapus dulu supaya menjalankan installer berulang kali tidak menumpuk
    beberapa rule duplikat untuk port yang sama.
    """
    rule_name = "TOKOKU POS Server Port 8000"
    try:
        # Hapus rule lama bernama sama (idempotent, aman kalau belum ada / gagal dihapus)
        subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command",
             f"netsh advfirewall firewall delete rule name=\"{rule_name}\""],
            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0), check=False
        )
        cmd = [
            "powershell",
            "-NoProfile",
            "-NonInteractive",
            "-Command",
            (
                f"netsh advfirewall firewall add rule name=\"{rule_name}\" "
                "dir=in action=allow protocol=TCP localport=8000 "
                "profile=private,domain remoteip=localsubnet"
            )
        ]
        subprocess.run(cmd, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0), check=True)
        return True
    except Exception as e:
        print(f"Firewall rule error: {e}")
        return False

class DatabaseInitError(Exception):
    """Dilempar saat inisialisasi skema MySQL gagal sebagian atau seluruhnya."""
    def __init__(self, message, failed_statements=None, tables_created=0, tables_expected=0):
        super().__init__(message)
        self.failed_statements = failed_statements or []
        self.tables_created = tables_created
        self.tables_expected = tables_expected


def init_mysql_database(db_host, db_port, db_user, db_pass, db_name, sql_file_path=None, store_name=None):
    """
    Menghubungkan ke MySQL, membuat database db_name,
    dan mengeksekusi seluruh struktur tabel & seed data dari file SQL.

    Setiap statement yang gagal dicatat (bukan ditelan diam-diam), dan di akhir
    proses jumlah tabel yang benar-benar ada di database diverifikasi lewat
    `SHOW TABLES` lalu dibandingkan dengan jumlah statement `CREATE TABLE` pada
    file sumber. Kalau ada kegagalan atau selisih jumlah tabel, `DatabaseInitError`
    dilempar supaya wizard tidak melaporkan "instalasi sukses" padahal skemanya
    tidak lengkap.
    """
    if not sql_file_path or not os.path.exists(sql_file_path):
        raise DatabaseInitError(
            f"File skema database SQL tidak ditemukan di: '{sql_file_path}'. "
            "Pastikan file 'skema_database_mysql_pos_inventory.sql' berada di folder yang sesuai."
        )

    import pymysql
    if not re.match(r"^[a-zA-Z0-9_]{1,64}$", str(db_name or "")):
        raise DatabaseInitError("Nama database tidak valid (hanya huruf, angka, dan underscore, maks 64 karakter).")
    conn = pymysql.connect(
        host=db_host,
        port=int(db_port),
        user=db_user,
        password=db_pass,
        autocommit=True,
        charset='utf8mb4'
    )
    failed_statements = []
    tables_expected = 0
    tables_created = 0
    try:
        with conn.cursor() as cur:
            # 1. Buat database jika belum ada
            cur.execute(f"CREATE DATABASE IF NOT EXISTS `{db_name}` DEFAULT CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;")
            cur.execute(f"USE `{db_name}`;")

            # 2. Eksekusi file SQL skema & seed
            with open(sql_file_path, "r", encoding="utf-8") as f:
                content = f.read()

            cur.execute("SET FOREIGN_KEY_CHECKS = 0;")
            statements = []
            current_stmt = []
            in_single_quote = False
            for line in content.splitlines():
                stripped = line.strip()
                if not current_stmt and (not stripped or stripped.startswith("--") or stripped.startswith("/*")):
                    continue
                current_stmt.append(line)
                # Hitung kutip tunggal non-escaped untuk mendeteksi string multiline
                esc = False
                for ch in line:
                    if esc:
                        esc = False
                    elif ch == "\\":
                        esc = True
                    elif ch == "'":
                        in_single_quote = not in_single_quote
                if not in_single_quote and stripped.endswith(";"):
                    full_stmt = "\n".join(current_stmt).strip()
                    if full_stmt:
                        statements.append(full_stmt)
                    current_stmt = []

            tables_expected = sum(
                1 for s in statements if s.strip().upper().startswith("CREATE TABLE")
            )

            for stmt in statements:
                stripped_upper = stmt.strip().upper()
                # Hindari hardcoded CREATE DATABASE / USE dari file SQL agar database pilihan pengguna tidak tertimpa
                if stripped_upper.startswith("CREATE DATABASE") or stripped_upper.startswith("USE "):
                    continue
                try:
                    cur.execute(stmt)
                except Exception as stmt_err:
                    errno = getattr(stmt_err, "args", [None])[0]
                    # Errno 1050 = ER_TABLE_EXISTS_ERROR: tabel sudah ada dari run sebelumnya
                    # Errno 1061 = ER_DUP_KEYNAME: index sudah ada dari run sebelumnya
                    if errno in (1050, 1061):
                        continue
                    # Catat kegagalan dengan potongan statement supaya mudah dilacak,
                    # tapi tetap lanjutkan statement berikutnya (mis. index/FK yang
                    # saling bergantung urutan tidak boleh menghentikan seluruh proses).
                    preview = " ".join(stmt.split())[:120]
                    failed_statements.append(f"{preview}...  ->  {stmt_err}")
            cur.execute("SET FOREIGN_KEY_CHECKS = 1;")

            # 3. Sesuaikan nama toko jika diisi pengguna
            if store_name:
                try:
                    cur.execute("UPDATE warehouses_stores SET name = %s WHERE id = 1;", (store_name,))
                except Exception as e:
                    failed_statements.append(f"UPDATE warehouses_stores (set nama toko) -> {e}")

            # 4. Verifikasi akhir: hitung tabel yang benar-benar terbentuk
            cur.execute("SHOW TABLES;")
            tables_created = len(cur.fetchall())
    finally:
        conn.close()

    if failed_statements or tables_created == 0 or (tables_expected and tables_created < tables_expected):
        if tables_created == 0 or (tables_expected and tables_created < tables_expected):
            status_desc = f"Jumlah tabel belum lengkap ({tables_created}/{tables_expected} tabel)"
        else:
            status_desc = f"{tables_created} tabel terdeteksi (target {tables_expected} tabel)"
        msg = (
            f"Inisialisasi database mengalami kendala: {status_desc}, "
            f"namun {len(failed_statements)} statement SQL gagal dieksekusi."
        )
        raise DatabaseInitError(
            msg,
            failed_statements=failed_statements,
            tables_created=tables_created,
            tables_expected=tables_expected,
        )

    return tables_created


def generate_strong_password(length=12):
    """Password acak kuat: campuran huruf besar/kecil & angka, tanpa karakter ambigu (0/O/1/l/I)."""
    alphabet = "ABCDEFGHJKMNPQRSTUVWXYZabcdefghijkmnpqrstuvwxyz23456789"
    while True:
        pw = "".join(secrets.choice(alphabet) for _ in range(length))
        if (any(c.islower() for c in pw) and any(c.isupper() for c in pw)
                and any(c.isdigit() for c in pw)):
            return pw


def randomize_default_user_passwords(db_host, db_port, db_user, db_pass, db_name, usernames=("admin", "kasir", "spv"), admin_password=None):
    """
    Mengganti password akun bawaan hasil seed SQL (admin/kasir, default admin123/kasir123)
    dengan password baru (kustom atau acak kuat) sebelum server pernah online.

    Kredensial `admin123`/`kasir123` tertulis di file SQL seed yang ikut didistribusikan
    bersama installer - artinya siapa pun yang punya salinan installer tahu kredensial itu.
    Fungsi ini memastikan password tersebut TIDAK PERNAH aktif di instalasi produksi: begitu
    skema selesai dibuat, hash password akun bawaan langsung ditimpa dengan nilai baru
    (format bcrypt yang sama dengan `app.auth.get_password_hash`, sehingga kompatibel penuh
    dengan proses login server). Password baru dikembalikan ke pemanggil HANYA untuk
    ditampilkan sekali ke operator instalasi di layar - tidak pernah ditulis ke file log,
    .env, maupun station_config.json.
    """
    import pymysql
    import bcrypt

    generated = {}
    conn = pymysql.connect(
        host=db_host, port=int(db_port), user=db_user, password=db_pass,
        autocommit=True, charset='utf8mb4', database=db_name
    )
    try:
        with conn.cursor() as cur:
            # Introspeksi kolom tabel users: di skema awal (fresh install), kolom
            # failed_login_attempts & locked_until belum ada (baru ditambahkan oleh
            # migrasi FastAPI saat server pertama kali start).
            cur.execute("SHOW COLUMNS FROM users;")
            existing_cols = {row[0] for row in cur.fetchall()}

            set_clauses = ["password_hash = %s"]
            if "failed_login_attempts" in existing_cols:
                set_clauses.append("failed_login_attempts = 0")
            if "locked_until" in existing_cols:
                set_clauses.append("locked_until = NULL")
            if "must_change_password" in existing_cols:
                set_clauses.append("must_change_password = 1")
            update_sql = f"UPDATE users SET {', '.join(set_clauses)} WHERE username = %s;"

            for uname in usernames:
                if uname == "admin" and admin_password and admin_password.strip():
                    new_pw = admin_password.strip()
                else:
                    new_pw = generate_strong_password()
                pw_bytes = new_pw.encode("utf-8")[:72]
                pw_hash = bcrypt.hashpw(pw_bytes, bcrypt.gensalt()).decode("utf-8")
                cur.execute(update_sql, (pw_hash, uname))
                if cur.rowcount > 0:
                    generated[uname] = new_pw
    finally:
        conn.close()
    return generated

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
        self.var_admin_pass = tk.StringVar(value="")
        self.generated_credentials = {}
        self.tables_created = 0
        self.use_existing_database = False
        self.existing_tables_count = 0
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
            text="    ✓ Termasuk akun login admin & kasir (password acak dibuat otomatis per instalasi)",
            font=("Segoe UI", 8),
            fg="#059669"
        )
        lbl_init_hint.pack(anchor="w", pady=(0, 2))

        f_admin_pwd = tk.Frame(chk_box)
        f_admin_pwd.pack(anchor="w", padx=(20, 0), pady=(0, 6))
        tk.Label(f_admin_pwd, text="Password Akun Admin (Opsional):", font=("Segoe UI", 8, "bold"), fg="#334155").pack(side=tk.LEFT)
        ent_admin_pwd = tk.Entry(f_admin_pwd, textvariable=self.var_admin_pass, width=16, font=("Segoe UI", 8))
        ent_admin_pwd.pack(side=tk.LEFT, padx=(5, 5))
        tk.Label(f_admin_pwd, text="*Kosongkan untuk acak otomatis", font=("Segoe UI", 8, "italic"), fg="#64748b").pack(side=tk.LEFT)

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
                if not re.match(r"^[a-zA-Z0-9_]{1,64}$", str(dbname or "")):
                    raise ValueError("Nama database hanya boleh huruf, angka, dan underscore (maks 64 karakter).")
                conn = pymysql.connect(host=host, port=port, user=user, password=password, connect_timeout=3)
                with conn.cursor() as cur:
                    cur.execute("SELECT VERSION();")
                    ver = cur.fetchone()[0]
                    cur.execute("SHOW DATABASES LIKE %s;", (dbname,))
                    exists = cur.fetchone()
                    db_note = f" (Database `{dbname}` sudah ada)" if exists else f" (Database `{dbname}` akan dibuat otomatis)"
                conn.close()
                msg = f"✓ Terhubung ke MySQL {ver}{db_note}!"
                self.after(0, lambda: self._on_db_test_done(True, msg))
            except Exception as e:
                err_str = str(e)
                if "1115" in err_str and "utf8mb4" in err_str:
                    msg = (
                        "✕ Gagal: Versi MySQL terlalu lawas (< 5.5.3) atau tidak mendukung 'utf8mb4'. "
                        "TOKOKU membutuhkan MySQL 5.7+, 8.0, atau MariaDB 10.4+ (mis. bawaan Laragon). "
                        "Jika ada service MySQL/XAMPP lawas di background, matikan agar port 3306 tidak bentrok."
                    )
                elif "1045" in err_str:
                    msg = f"✕ Otentikasi ditolak (Error 1045): Username atau Password salah! (Catatan: Default root Laragon/XAMPP biasanya tanpa password)"
                else:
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
            messagebox.showwarning("Perhatian", "Pilih folder instalasi.", parent=self)
            return

        admin_pwd = self.var_admin_pass.get().strip()
        if admin_pwd and len(admin_pwd) < 8:
            messagebox.showwarning("Perhatian", "Password Admin harus minimal 8 karakter (atau kosongkan untuk acak otomatis).", parent=self)
            return

        self.use_existing_database = False
        self.existing_tables_count = 0

        # Pre-flight Existing Database Guard: Lindungi data jika database sudah ada dan berisi tabel
        if self.var_init_db.get():
            db_host = self.var_db_host.get().strip() or "localhost"
            db_port = self.var_db_port.get().strip() or "3306"
            db_user = self.var_db_user.get().strip() or "root"
            db_pass = self.var_db_pass.get()
            db_name = self.var_db_name.get().strip() or DEFAULT_DB_NAME

            try:
                import pymysql
                if not re.match(r"^[a-zA-Z0-9_]{1,64}$", str(db_name or "")):
                    raise ValueError("Nama database hanya boleh huruf, angka, dan underscore.")
                conn = pymysql.connect(
                    host=db_host,
                    port=int(db_port),
                    user=db_user,
                    password=db_pass,
                    connect_timeout=3
                )
                with conn.cursor() as cur:
                    cur.execute("SELECT VERSION();")
                    cur.execute("SHOW DATABASES LIKE %s;", (db_name,))
                    if cur.fetchone():
                        cur.execute(f"USE `{db_name}`;")
                        cur.execute("SHOW TABLES;")
                        self.existing_tables_count = len(cur.fetchall())
                conn.close()
            except Exception:
                self.existing_tables_count = 0

            if self.existing_tables_count > 0:
                guard_msg = (
                    f"⚠️ DATABASE SUDAH TERSEDIA & BERISI DATA ⚠️\n\n"
                    f"Database target '{db_name}' sudah ada di MySQL dan saat ini berisi {self.existing_tables_count} tabel.\n\n"
                    f"PILIHAN TINDAKAN:\n"
                    f"• Klik [YES / YA] : GUNAKAN DATABASE YANG ADA (Direkomendasikan)\n"
                    f"  Melewati pembuatan ulang tabel. Seluruh data transaksi, produk, dan password\n"
                    f"  akun yang sudah berjalan akan TETAP AMAN dan tidak ditimpa.\n\n"
                    f"• Klik [NO / TIDAK] : INISIALISASI ULANG DARI NOL (Destruktif)\n"
                    f"  Membangun ulang seluruh tabel dan mereset password akun bawaan.\n"
                    f"  PERINGATAN: Semua data lama akan ditimpa/dihapus!\n\n"
                    f"• Klik [BATAL] : Hentikan proses instalasi untuk memeriksa kembali.\n\n"
                    f"Apakah Anda ingin MENGGUNAKAN DATABASE YANG ADA?"
                )
                choice = messagebox.askyesnocancel("Database Terdeteksi", guard_msg, parent=self, icon="warning")
                if choice is None:
                    # User klik Batal (Cancel)
                    return
                elif choice is True:
                    # User memilih Gunakan Database yang Ada
                    self.use_existing_database = True
                else:
                    # User memilih Tidak (ingin inisialisasi ulang dari nol) -> Minta konfirmasi mutlak
                    confirm_overwrite = (
                        f"🚨 KONFIRMASI MUTLAK PENIMPAAN DATA 🚨\n\n"
                        f"Anda memilih untuk MENGINISIALISASI ULANG database '{db_name}'.\n"
                        f"Tindakan ini akan MENGHAPUS SEMUA DATA transaksi & master yang ada di {self.existing_tables_count} tabel!\n\n"
                        f"Apakah Anda benar-benar yakin 100% ingin menghapus dan menimpa database ini?"
                    )
                    if not messagebox.askyesno("Konfirmasi Mutlak", confirm_overwrite, parent=self, icon="warning"):
                        return
                    self.use_existing_database = False

        self.btn_install.config(state=tk.DISABLED)
        self.progress_bar.start(10)
        self.var_status.set("Memulai proses instalasi Server & Database...")

        # Baca seluruh Tk variable di main thread agar worker thread bebas pelanggaran thread-safety
        install_params = {
            "target_dir": os.path.abspath(self.var_install_dir.get().strip()),
            "db_host": self.var_db_host.get().strip() or "localhost",
            "db_port": self.var_db_port.get().strip() or "3306",
            "db_user": self.var_db_user.get().strip() or "root",
            "db_pass": self.var_db_pass.get(),
            "db_name": self.var_db_name.get().strip() or "pos_inventory_db",
            "store_name": self.var_store_name.get().strip() or DEFAULT_STORE_NAME,
            "init_db": bool(self.var_init_db.get()),
            "admin_pass": self.var_admin_pass.get().strip() or None,
            "open_firewall": bool(self.var_open_firewall.get()),
        }
        threading.Thread(target=self._run_install_thread, args=(install_params,), daemon=True).start()

    def _run_install_thread(self, params=None):
        try:
            # 0. Hentikan instance TOKOKU_POS.exe yang sedang berjalan agar file & koneksi database tidak terkunci
            self.after(0, lambda: self.var_status.set("Memeriksa dan menutup instance TOKOKU POS yang sedang aktif..."))
            try:
                subprocess.run(
                    ["taskkill", "/F", "/IM", "TOKOKU_POS.exe"],
                    capture_output=True,
                    creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0)
                )
                import time
                time.sleep(1.0)
            except Exception:
                pass

            p = params or {}
            target_dir = p.get("target_dir") or os.path.abspath(self.var_install_dir.get().strip())
            db_host = p.get("db_host", "localhost")
            db_port = p.get("db_port", "3306")
            db_user = p.get("db_user", "root")
            db_pass = p.get("db_pass", "")
            db_name = p.get("db_name", "pos_inventory_db")
            store_name = p.get("store_name") or DEFAULT_STORE_NAME
            do_init_db = bool(p.get("init_db", True))
            admin_pass_opt = p.get("admin_pass")
            do_open_firewall = bool(p.get("open_firewall", False))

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
                    except OSError as copy_err:
                        raise RuntimeError(
                            f"Gagal menyalin berkas aplikasi '{item}' ke '{target_dir}': {copy_err}"
                        ) from copy_err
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
            for cand in [
                os.path.join(base_dir, "skema_database_mysql_pos_inventory.sql"),
                os.path.join(base_dir, "..", "skema_database_mysql_pos_inventory.sql"),
            ]:
                if os.path.exists(cand) and os.path.abspath(cand) != os.path.abspath(sql_target):
                    try:
                        shutil.copy2(cand, sql_target)
                    except OSError:
                        pass
                    break

            # 4. Inisialisasi Database MySQL jika dipilih
            self.generated_credentials = {}
            self.tables_created = 0
            if do_init_db:
                if getattr(self, "use_existing_database", False):
                    self.tables_created = getattr(self, "existing_tables_count", 0)
                    self.after(0, lambda: self.var_status.set(f"Menggunakan database MySQL eksisting ({self.tables_created} tabel)..."))
                    print(f"[DB] Mempertahankan database eksisting: {self.tables_created} tabel.")
                else:
                    self.after(0, lambda: self.var_status.set("Membuat database MySQL & merestore tabel retail..."))
                    try:
                        self.tables_created = init_mysql_database(
                            db_host=db_host,
                            db_port=db_port,
                            db_user=db_user,
                            db_pass=db_pass,
                            db_name=db_name,
                            sql_file_path=sql_target,
                            store_name=store_name
                        )
                        print(f"[DB] Skema berhasil diverifikasi: {self.tables_created} tabel.")
                    except DatabaseInitError as db_err:
                        # Jangan lanjutkan instalasi dengan skema yang rusak/tidak lengkap -
                        # ini akan membuat "instalasi sukses" palsu yang baru ketahuan di kasir.
                        detail = "\n".join(db_err.failed_statements[:10])
                        raise RuntimeError(
                            f"{db_err}\n\nContoh statement yang gagal:\n{detail}\n\n"
                            f"Periksa versi MySQL dan hak akses user '{db_user}', lalu coba instalasi ulang."
                        )

                    # 4b. Ganti password akun bawaan (admin/kasir) HANYA jika database dibuat baru -
                    # mencegah kredensial publik admin123/kasir123 aktif di instalasi produksi,
                    # namun tidak mereset password akun produksi jika memakai database eksisting.
                    self.after(0, lambda: self.var_status.set("Mengamankan akun login bawaan (admin/spv/kasir)..."))
                    try:
                        self.generated_credentials = randomize_default_user_passwords(
                            db_host=db_host, db_port=db_port, db_user=db_user,
                            db_pass=db_pass, db_name=db_name,
                            admin_password=admin_pass_opt
                        )
                    except Exception as cred_err:
                        raise RuntimeError(
                            f"Gagal mengamankan password akun bawaan (admin/spv/kasir): {cred_err}. "
                            "Instalasi dibatalkan agar kredensial default tidak aktif di produksi."
                        ) from cred_err

            # 5. Buat/perbarui file .env server (pertahankan SECRET_KEY & TELEGRAM_ENCRYPTION_KEY eksisting)
            self.after(0, lambda: self.var_status.set("Membuat file konfigurasi server .env..."))
            env_path = os.path.join(target_dir, ".env")
            existing_env_vals = {}
            if os.path.exists(env_path):
                try:
                    with open(env_path, "r", encoding="utf-8") as ef:
                        for raw_line in ef:
                            s_line = raw_line.strip()
                            if not s_line or s_line.startswith("#") or "=" not in s_line:
                                continue
                            k, v = s_line.split("=", 1)
                            existing_env_vals[k.strip()] = v.strip().strip('"').strip("'")
                except Exception:
                    pass

            secret_key = existing_env_vals.get("SECRET_KEY") or secrets.token_urlsafe(64)
            tg_enc_key = existing_env_vals.get("TELEGRAM_ENCRYPTION_KEY", "")
            if not tg_enc_key:
                try:
                    from cryptography.fernet import Fernet
                    tg_enc_key = Fernet.generate_key().decode("ascii")
                except Exception:
                    tg_enc_key = ""
            # URL-encode user & password: karakter seperti @ : / # ? pada password MySQL
            # akan merusak parsing DATABASE_URL kalau ditulis apa adanya.
            db_user_enc = quote_plus(db_user)
            db_auth = f"{db_user_enc}:{quote_plus(db_pass)}" if db_pass else db_user_enc
            db_url = f"mysql+pymysql://{db_auth}@{db_host}:{db_port}/{db_name}"

            safe_store_name = str(store_name or "TOKOKU POS").replace("\r", " ").replace("\n", " ").replace('"', "").replace("\\", "").strip() or "TOKOKU POS"
            env_content = (
                f"# Konfigurasi Server TOKOKU POS (Dibuat otomatis oleh Setup_Server)\n"
                f"DATABASE_URL=\"{db_url}\"\n"
                f"SECRET_KEY={secret_key}\n"
                f"ALGORITHM=HS256\n"
                f"ACCESS_TOKEN_EXPIRE_MINUTES=1440\n"
                f"APP_NAME=\"{safe_store_name} - TOKOKU POS\"\n"
                f"HOST=0.0.0.0\n"
                f"PORT=8000\n"
                f"DEBUG=False\n"
                f"ALLOW_SQLITE_FALLBACK=false\n"
                f"TELEGRAM_ENCRYPTION_KEY={tg_enc_key}\n"
            )
            with open(env_path, "w", encoding="utf-8") as f:
                f.write(env_content)

            # 6. Buat/perbarui station_config.json (pertahankan pengaturan printer & template pada reinstall)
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
            if os.path.exists(config_file):
                try:
                    with open(config_file, "r", encoding="utf-8") as f:
                        existing_cfg = json.load(f)
                    if isinstance(existing_cfg, dict):
                        config_data.update(existing_cfg)
                except Exception:
                    pass

            # Bersihkan field kredensial DB yang mungkin terbawa dari template konfigurasi lama
            for db_key in ("db_host", "db_port", "db_user", "db_password", "db_name"):
                config_data.pop(db_key, None)

            config_data.setdefault("server_url", "http://localhost:8000")
            config_data.setdefault("station_id", "POS-01")
            config_data.setdefault("station_name", "Kasir Utama 01")
            config_data["store_name"] = store_name
            config_data.setdefault("auto_print_receipt", True)

            with open(config_file, "w", encoding="utf-8") as f:
                json.dump(config_data, f, indent=2)

            # 7. Buka Firewall jika dipilih
            if do_open_firewall:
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

        is_existing_db = getattr(self, "use_existing_database", False)
        creds = getattr(self, "generated_credentials", {}) or {}

        if is_existing_db:
            cred_block = (
                "AKUN LOGIN:\n"
                "• Menggunakan akun & password yang SUDAH ADA di database eksisting.\n"
                "  (Password tidak diubah untuk menjaga akses operator yang sudah berjalan)."
            )
        elif creds:
            cred_lines = "\n".join(
                f"• {('Administrator' if u == 'admin' else ('Supervisor' if u == 'spv' else 'Kasir Utama')):<14}: username: {u:<6} | password: {p}"
                for u, p in creds.items()
            )
            # Salin otomatis ke clipboard sistem agar pengguna tidak kehilangan password acak
            try:
                clip_text = (
                    f"KREDENSIAL TOKOKU POS SERVER ({self.var_store_name.get().strip()}):\n"
                    f"URL Server: http://{local_ip}:8000\n"
                    f"{cred_lines}\n"
                )
                self.clipboard_clear()
                self.clipboard_append(clip_text)
                self.update()
            except Exception:
                pass

            cred_block = (
                "AKUN LOGIN (PASSWORD ACAK DIBUAT KHUSUS UNTUK INSTALASI INI):\n"
                f"{cred_lines}\n\n"
                "📋 Kredensial di atas sudah otomatis disalin ke clipboard Anda!\n"
                "⚠️ CATAT & SIMPAN password ini sekarang - tidak akan ditampilkan lagi setelah\n"
                "jendela ini ditutup. Segera ganti lewat menu Hak Akses & Pengguna setelah login pertama."
            )
        else:
            cred_block = (
                "⚠️ Password akun bawaan TIDAK berhasil diacak otomatis (lihat log instalasi).\n"
                "Login sementara memakai kredensial seed default SQL - segera ganti manual\n"
                "lewat menu Hak Akses & Pengguna begitu bisa login."
            )

        db_name = self.var_db_name.get().strip() or DEFAULT_DB_NAME
        tbl_count = getattr(self, "tables_created", 0)
        suffix = " [Database Eksisting]" if is_existing_db else ""
        tbl_status = f" ({tbl_count} Tabel Siap{suffix})" if tbl_count > 0 else ""

        msg = (
            "TOKOKU POS Server & Database Berhasil Dipasang!\n\n"
            f"• Folder Instalasi : {self.var_install_dir.get().strip()}\n"
            f"• Database MySQL   : {db_name}{tbl_status}\n"
            f"• Alamat IP Server : {local_ip}\n"
            f"• URL untuk Client  : http://{local_ip}:8000\n\n"
            "--------------------------------------------------\n"
            f"{cred_block}\n"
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