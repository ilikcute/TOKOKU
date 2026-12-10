import os
import re
import tkinter as tk
from tkinter import messagebox
from urllib.parse import quote, unquote

from desktop.styles import (
    BG_INPUT_MUTED,
    BG_MODAL_CARD,
    BG_SIDEBAR_TEAL,
    BG_STATUS_BAR,
    BG_TEAL_TINT,
    BG_WARNING_LIGHT,
    BORDER_FOCUS,
    COLOR_PRIMARY,
    COLOR_SUCCESS,
    COLOR_WARNING,
    FONT_NAME,
    TEXT_MUTED,
    TEXT_PLACEHOLDER,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
)
from desktop.design_system import (
    FONT_BODY,
    FONT_CAPTION,
    FONT_LABEL,
    auto_wrap_label,
)
from desktop.spacing import SP_0, SP_10, SP_12, SP_16, SP_2, SP_4, SP_6, SP_8
from desktop.api_client import api_client, run_in_background
from desktop.views.modal_helper import StandardModal
from desktop.views.button_helper import create_btn_primary, create_btn_success, create_btn_secondary, create_btn_save, create_btn_dark
ENV_PATH = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".env"))
SQLITE_URL_DEFAULT = "sqlite:///./tokoku.db"
FLAG_FALLBACK = "ALLOW_SQLITE_FALLBACK"


def parse_database_url():
    """Membaca DATABASE_URL dari file .env secara aman dengan URL-decoding"""
    cfg = {
        "host": "localhost",
        "port": "3306",
        "user": "root",
        "password": "",
        "database": "pos_inventory_db"
    }

    if not os.path.exists(ENV_PATH):
        return cfg

    try:
        with open(ENV_PATH, "r", encoding="utf-8") as f:
            lines = f.readlines()

        for line in lines:
            line = line.strip()
            if line.startswith("DATABASE_URL="):
                val = line.split("=", 1)[1].strip().strip('"').strip("'")
                try:
                    from sqlalchemy.engine.url import make_url
                    u = make_url(val)
                    if "mysql" in u.drivername:
                        cfg["user"] = u.username or "root"
                        cfg["password"] = u.password or ""
                        cfg["host"] = u.host or "localhost"
                        cfg["port"] = str(u.port or 3306)
                        cfg["database"] = u.database or "pos_inventory_db"
                        break
                except Exception:
                    pass
                match = re.match(r"mysql\+pymysql://([^:@]+)(?::([^@]*)?)?@([^:/]+)(?::(\d+))?/([^?]+)", val)
                if match:
                    cfg["user"] = unquote(match.group(1)) or "root"
                    cfg["password"] = unquote(match.group(2) or "")
                    cfg["host"] = match.group(3) or "localhost"
                    cfg["port"] = match.group(4) or "3306"
                    cfg["database"] = match.group(5) or "pos_inventory_db"
                break
    except Exception:
        pass

    return cfg


def read_env_flag(flag_name):
    """Membaca nilai flag boolean dari file .env (true/1/yes) tanpa mengubah file."""
    if not os.path.exists(ENV_PATH):
        return False
    try:
        with open(ENV_PATH, "r", encoding="utf-8") as f:
            for line in f:
                if line.strip().startswith(f"{flag_name}="):
                    val = line.split("=", 1)[1].strip().strip('"').strip("'").strip().lower()
                    return val in ("true", "1", "yes")
    except Exception:
        pass
    return False


def read_current_database_url():
    """Membaca DATABASE_URL mentah dari file .env (None jika belum ada)."""
    if not os.path.exists(ENV_PATH):
        return None
    try:
        with open(ENV_PATH, "r", encoding="utf-8") as f:
            for line in f:
                if line.strip().startswith("DATABASE_URL="):
                    val = line.split("=", 1)[1].strip().strip('"').strip("'").strip()
                    return val
    except Exception:
        pass
    return None


def detect_current_mode():
    """
    Mendeteksi mode engine aktif yang PERSIS sesuai dengan logika app/database.py:
      - Sepenuhnya offline (DATABASE_URL=sqlite...)  -> "offline"
      - MySQL + ALLOW_SQLITE_FALLBACK=true            -> "offline" (fallback diizinkan)
      - MySQL tanpa flag                              -> "online"
    Mengembalikan True jika offline aktif.
    """
    raw_url = (read_current_database_url() or "").strip()
    if raw_url.startswith("sqlite"):
        return True
    if raw_url.startswith("mysql") and read_env_flag(FLAG_FALLBACK):
        return True
    return False


def write_database_config(host=None, database=None, user=None, password=None, port=None,
                          force_offline=False, fallback_allowed=False):
    """
    Menulis konfigurasi DATABASE_URL dan ALLOW_SQLITE_FALLBACK ke file .env secara atomik.
    Menggunakan URL-encoding RFC 3986 (quote safe='') pada user dan password agar karakter khusus
    seperti '@', ':', atau spasi tidak merusak parsing connection string SQLAlchemy.
    """
    if force_offline:
        db_url = SQLITE_URL_DEFAULT
    else:
        def _clean_env_val(val: str) -> str:
            return str(val or "").replace("\r", "").replace("\n", "").replace('"', "").strip()

        raw_u = _clean_env_val(user if user is not None else "root")
        raw_h = _clean_env_val(host if host is not None else "localhost")
        raw_p = _clean_env_val(port if port is not None else "3306")
        raw_d = _clean_env_val(database if database is not None else "pos_inventory_db")
        if not raw_p.isdigit() or not (1 <= int(raw_p) <= 65535):
            return False

        enc_user = quote(raw_u, safe="")
        clean_pw = str(password or "").replace("\r", "").replace("\n", "")
        if clean_pw:
            enc_pass = quote(clean_pw, safe="")
            db_url = f"mysql+pymysql://{enc_user}:{enc_pass}@{raw_h}:{raw_p}/{raw_d}"
        else:
            db_url = f"mysql+pymysql://{enc_user}@{raw_h}:{raw_p}/{raw_d}"

    fallback_val = "true" if fallback_allowed else "false"

    lines = []
    if os.path.exists(ENV_PATH):
        with open(ENV_PATH, "r", encoding="utf-8") as f:
            lines = f.readlines()

    wrote_db, wrote_flag = False, False
    new_lines = []
    for line in lines:
        stripped = line.strip()
        if stripped.startswith("DATABASE_URL="):
            new_lines.append(f'DATABASE_URL="{db_url}"\n')
            wrote_db = True
        elif stripped.startswith(f"{FLAG_FALLBACK}="):
            new_lines.append(f'{FLAG_FALLBACK}={fallback_val}\n')
            wrote_flag = True
        else:
            new_lines.append(line)

    if not wrote_db:
        new_lines.append(f'DATABASE_URL="{db_url}"\n')
    if not wrote_flag:
        new_lines.append(f"\n# Mode koneksi database (lihat app/database.py untuk fail-fast DB)\n{FLAG_FALLBACK}={fallback_val}\n")

    tmp_env = f"{ENV_PATH}.tmp"
    try:
        with open(tmp_env, "w", encoding="utf-8") as f:
            f.writelines(new_lines)
        try:
            os.chmod(tmp_env, 0o600)
        except OSError:
            pass
        os.replace(tmp_env, ENV_PATH)
        try:
            os.chmod(ENV_PATH, 0o600)
        except OSError:
            pass
        try:
            from desktop.secrets_store import _restrict_windows_acl
            _restrict_windows_acl(ENV_PATH)
        except Exception:
            pass
        return True
    except Exception:
        if os.path.exists(tmp_env):
            try:
                os.remove(tmp_env)
            except Exception:
                pass
        return False


def test_mysql_connection(host, database, user, password, port):
    """Menguji koneksi langsung ke MySQL Server via PyMySQL"""
    try:
        import pymysql
        conn = pymysql.connect(
            host=host,
            user=user,
            password=password,
            port=int(port) if port.isdigit() else 3306,
            database=database,
            connect_timeout=4
        )
        conn.close()
        return True, "Koneksi ke Database MySQL Berhasil!"
    except Exception as e:
        err_str = str(e)
        if "1115" in err_str and "utf8mb4" in err_str:
            return False, "Versi MySQL terlalu lawas (< 5.5.3) atau tidak mendukung utf8mb4. Gunakan MySQL 5.7+ / 8.0 / MariaDB 10.4+."
        if "1045" in err_str:
            return False, "Username atau Password MySQL salah (Error 1045). Cek kembali akun database Anda."
        return False, str(e)


class DatabaseConfigDialog(StandardModal):
    """
    ⚡ Modern StandardModal: Dialog Pengaturan Koneksi Database MySQL & Sinkronisasi SQLite Lokal (Offline Mirror).
    Desain Modern berbasis Card Container dengan Manajemen Status Dual-Engine.
    """
    def __init__(self, parent):
        super().__init__(
            parent,
            title="Pengaturan Database & Sinkronisasi Offline",
            subtitle="Konfigurasi server MySQL terpusat, mode darurat offline, dan sinkronisasi replika SQLite lokal.",
            width=760,
            height=670,
            icon_symbol="",
            scrollable=True,
            min_width=720,
            min_height=520,
            resizable=True
        )

        self.current_cfg = parse_database_url()
        self._is_authenticated = bool(getattr(api_client, "token", None) or getattr(parent, "current_user", None))
        # Deteksi mode awal sesuai logika app/database.py (SQLite murni ATAU fallback diizinkan => offline)
        self.start_offline = detect_current_mode()
        self._build_ui()
        if api_client.token:
            self.load_sync_status()

    def _build_ui(self):
        # 1. BOTTOM ACTION BUTTONS (BOTTOM PINNED)
        self.btn_save = create_btn_save(
            self.bottom_bar, text="Simpan Pengaturan", size="sm", command=self._do_save
        )
        self.btn_save.pack(side="right", padx=(SP_0, SP_6))

        self.btn_test = create_btn_primary(
            self.bottom_bar, text="Tes Koneksi MySQL", size="sm", command=self._do_test_connection
        )
        self.btn_test.pack(side="right", padx=(SP_0, SP_6))

        # 2. MAIN CARD CONTAINER
        card_container = tk.Frame(self.card_container, bg=BG_MODAL_CARD, padx=SP_16, pady=SP_10)
        card_container.pack(fill="x", expand=True)

        # --- MODE SELECTOR: ONLINE (MySQL Pusat) / OFFLINE (SQLite Lokal) ---
        mode_box = tk.LabelFrame(
            card_container, text="Mode Koneksi Database",
            font=FONT_LABEL, fg=COLOR_PRIMARY, bg=BG_MODAL_CARD, padx=SP_12, pady=SP_8
        )
        mode_box.pack(fill="x", pady=(SP_0, SP_10))

        mode_bar = tk.Frame(mode_box, bg=BG_MODAL_CARD)
        mode_bar.pack(fill="x", pady=(SP_0, SP_6))

        self.mode_var = tk.StringVar(value="offline" if self.start_offline else "online")

        def _on_mode_change(*_a):
            self._apply_mode_ui()

        rb_online = tk.Radiobutton(
            mode_bar, text="Online — MySQL Terpusat (fail-fast)", value="online",
            variable=self.mode_var, font=FONT_LABEL, bg=BG_MODAL_CARD, fg=TEXT_PRIMARY,
            activebackground=BG_MODAL_CARD, selectcolor=BG_MODAL_CARD, anchor="w", padx=SP_4,
            command=_on_mode_change
        )
        rb_online.grid(row=0, column=0, sticky="w", pady=SP_2)

        rb_offline = tk.Radiobutton(
            mode_bar, text="Offline — SQLite Lokal (tak ter-sync ke pusat)", value="offline",
            variable=self.mode_var, font=FONT_LABEL, bg=BG_MODAL_CARD, fg=TEXT_PRIMARY,
            activebackground=BG_MODAL_CARD, selectcolor=BG_MODAL_CARD, anchor="w", padx=SP_4,
            command=_on_mode_change
        )
        rb_offline.grid(row=1, column=0, sticky="w", pady=SP_2)
        auto_wrap_label(rb_online)
        auto_wrap_label(rb_offline)

        self.lbl_mode_warning = tk.Label(
            mode_box,
            text="",
            font=(FONT_NAME, 8, "bold"), fg=COLOR_WARNING, bg=BG_WARNING_LIGHT, justify="left",
            anchor="w", padx=SP_10, pady=SP_8, relief="solid", bd=1
        )
        self.lbl_mode_warning.pack(fill="x", pady=(SP_2, SP_0))
        auto_wrap_label(self.lbl_mode_warning)

        # --- SECTION A: MYSQL SERVER CONFIGURATION ---
        grid_mysql = tk.LabelFrame(
            card_container, text="Koneksi Database Utama (MySQL Server)",
            font=FONT_LABEL, fg=COLOR_PRIMARY, bg=BG_MODAL_CARD, padx=SP_10, pady=SP_8
        )
        grid_mysql.pack(fill="x", pady=(SP_0, SP_10))
        grid_mysql.columnconfigure(0, weight=0, minsize=160)
        grid_mysql.columnconfigure(1, weight=1)
        self.grid_mysql = grid_mysql

        # Row 0: IP Address Server
        tk.Label(grid_mysql, text="IP Server / Host", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_MODAL_CARD, anchor="w").grid(row=0, column=0, sticky="w", padx=(SP_6, SP_10), pady=SP_4)
        self.ent_host = tk.Entry(grid_mysql, font=FONT_BODY, bg=BG_INPUT_MUTED, fg=TEXT_PRIMARY, relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS)
        self.ent_host.grid(row=0, column=1, sticky="ew", padx=(SP_0, SP_6), pady=SP_4, ipady=4)
        self.ent_host.insert(0, self.current_cfg.get("host", "localhost"))

        # Row 1: Database
        tk.Label(grid_mysql, text="Nama Database", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_MODAL_CARD, anchor="w").grid(row=1, column=0, sticky="w", padx=(SP_6, SP_10), pady=SP_4)
        self.ent_database = tk.Entry(grid_mysql, font=FONT_BODY, bg=BG_INPUT_MUTED, fg=TEXT_PRIMARY, relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS)
        self.ent_database.grid(row=1, column=1, sticky="ew", padx=(SP_0, SP_6), pady=SP_4, ipady=4)
        self.ent_database.insert(0, self.current_cfg.get("database", "pos_inventory_db"))

        # Row 2: User
        tk.Label(grid_mysql, text="User Database", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_MODAL_CARD, anchor="w").grid(row=2, column=0, sticky="w", padx=(SP_6, SP_10), pady=SP_4)
        self.ent_user = tk.Entry(grid_mysql, font=FONT_BODY, bg=BG_INPUT_MUTED, fg=TEXT_PRIMARY, relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS)
        self.ent_user.grid(row=2, column=1, sticky="ew", padx=(SP_0, SP_6), pady=SP_4, ipady=4)
        self.ent_user.insert(0, self.current_cfg.get("user", "root"))

        # Row 3: Password (with Show/Hide Toggle)
        tk.Label(grid_mysql, text="Password Database", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_MODAL_CARD, anchor="w").grid(row=3, column=0, sticky="w", padx=(SP_6, SP_10), pady=SP_4)
        pwd_box = tk.Frame(grid_mysql, bg=BG_MODAL_CARD)
        pwd_box.grid(row=3, column=1, sticky="ew", padx=(SP_0, SP_6), pady=SP_4)
        pwd_box.columnconfigure(0, weight=1)

        self.ent_password = tk.Entry(pwd_box, font=FONT_BODY, bg=BG_INPUT_MUTED, fg=TEXT_PRIMARY, relief="solid", bd=1, show="*", highlightthickness=1, highlightcolor=BORDER_FOCUS)
        self.ent_password.grid(row=0, column=0, sticky="ew", padx=(SP_0, SP_6), ipady=4)
        if self._is_authenticated:
            self.ent_password.insert(0, self.current_cfg.get("password", ""))

        self.show_pwd_var = tk.BooleanVar(value=False)
        btn_eye = tk.Checkbutton(
            pwd_box, text="Lihat", variable=self.show_pwd_var, font=FONT_LABEL,
            bg=BG_MODAL_CARD, fg=TEXT_MUTED, selectcolor=BG_MODAL_CARD, activebackground=BG_MODAL_CARD,
            activeforeground=TEXT_PRIMARY, command=self._toggle_pwd_visibility
        )
        if not self._is_authenticated:
            # Cegah intip password .env saat dialog dibuka dari layar belum login
            btn_eye.configure(state="disabled")
        self.btn_eye = btn_eye
        btn_eye.grid(row=0, column=1, sticky="e")

        # Row 4: Port
        tk.Label(grid_mysql, text="Port MySQL", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_MODAL_CARD, anchor="w").grid(row=4, column=0, sticky="w", padx=(SP_6, SP_10), pady=SP_4)
        self.ent_port = tk.Entry(grid_mysql, font=FONT_BODY, bg=BG_INPUT_MUTED, fg=TEXT_PRIMARY, relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS)
        self.ent_port.grid(row=4, column=1, sticky="ew", padx=(SP_0, SP_6), pady=SP_4, ipady=4)
        self.ent_port.insert(0, self.current_cfg.get("port", "3306"))

        # --- SECTION B: SQLITE OFFLINE MIRROR & SYNC CONTROLS ---
        sync_box = tk.LabelFrame(
            card_container, text="Basis Data Replika Offline Lokal (SQLite Mirror)",
            font=FONT_LABEL, fg=COLOR_PRIMARY, bg=BG_MODAL_CARD, padx=SP_10, pady=SP_8
        )
        sync_box.pack(fill="x", pady=(SP_0, SP_8))

        sync_card = tk.Frame(sync_box, bg=BG_TEAL_TINT, relief="solid", bd=1, padx=SP_12, pady=SP_10)
        sync_card.pack(fill="x", pady=(SP_0, SP_8))

        self.lbl_sync_engine = tk.Label(
            sync_card, text="Status Engine: Memeriksa koneksi...",
            font=(FONT_NAME, 9, "bold"), fg=COLOR_PRIMARY, bg=BG_TEAL_TINT
        )
        self.lbl_sync_engine.pack(anchor="w")

        self.lbl_sync_details = tk.Label(
            sync_card, text="Replika Lokal: tokoku.db | Terakhir Disinkronkan: -",
            font=FONT_CAPTION, fg=TEXT_MUTED, bg=BG_TEAL_TINT
        )
        self.lbl_sync_details.pack(anchor="w", pady=(SP_2, SP_2))

        self.lbl_offline_trxs = tk.Label(
            sync_card, text="Antrian Transaksi Offline: 0 data",
            font=(FONT_NAME, 9, "bold"), fg=COLOR_WARNING, bg=BG_TEAL_TINT
        )
        self.lbl_offline_trxs.pack(anchor="w", pady=(SP_0, SP_2))

        # Sync Action Buttons Grid (Rata 2 Kolom Simetris, Tidak Terputus)
        sync_btn_bar = tk.Frame(sync_box, bg=BG_MODAL_CARD)
        sync_btn_bar.pack(fill="x", pady=(SP_2, SP_2))
        sync_btn_bar.columnconfigure(0, weight=1, uniform="sync_action")
        sync_btn_bar.columnconfigure(1, weight=1, uniform="sync_action")

        self.btn_mirror_sync = create_btn_dark(
            sync_btn_bar, text="Sinkron Master Penuh (MySQL ➔ SQLite)", size="sm",
            command=self._do_mirror_sync
        )
        self.btn_mirror_sync.grid(row=0, column=0, sticky="ew", padx=(SP_0, SP_4), ipady=2)

        self.btn_upload_trxs = create_btn_primary(
            sync_btn_bar, text="Unggah Transaksi (SQLite ➔ MySQL)", size="sm",
            command=self._do_upload_offline_trxs
        )
        self.btn_upload_trxs.grid(row=0, column=1, sticky="ew", padx=(SP_4, SP_0), ipady=2)

        self.btn_delta_sync = create_btn_secondary(
            sync_btn_bar, text="⚡ Sinkron Cepat Delta (Hanya Data Berubah)", size="sm",
            command=self._do_delta_sync
        )
        self.btn_delta_sync.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(SP_6, SP_0), ipady=2)

        self._apply_mode_ui()

    def _apply_mode_ui(self):
        """Mengaktifkan/menonaktifkan form MySQL sesuai mode yang dipilih, plus peringatan jelas."""
        is_offline = self.mode_var.get() == "offline"

        def _set_widget_state(widget):
            try:
                if isinstance(widget, (tk.Entry, tk.Checkbutton)):
                    widget.configure(state="disabled" if is_offline else "normal")
            except Exception:
                pass

        # Traversal rekursif agar menandai semua Entry (termasuk di dalam pwd_box)
        stack = [getattr(self, "grid_mysql", None)]
        while stack:
            node = stack.pop()
            if node is None:
                continue
            try:
                children = node.winfo_children()
            except Exception:
                continue
            for w in children:
                _set_widget_state(w)
                try:
                    if w.winfo_children():
                        stack.append(w)
                except Exception:
                    pass

        if is_offline:
            self.lbl_mode_warning.configure(
                text=("PERHATIAN: Mode OFFLINE memakai database SQLite lokal (tokoku.db). "
                      "Data transaksi yang dibuat TIDAK otomatis tersinkron ke database pusat MySQL. "
                      "Mode ini hanya untuk situasi darurat / station terisolasi. "
                      "Untuk kembali ke mode online, pilih \"Online — MySQL Terpusat\" lalu "
                      "lengkapi kredensial MySQL dan simpan."),
                fg=COLOR_WARNING, bg=BG_WARNING_LIGHT
            )
            if hasattr(self, "btn_test"):
                try:
                    self.btn_test.configure(state="disabled", text="Tes Koneksi (Nonaktif di OFFLINE)")
                except Exception:
                    pass
        else:
            self.lbl_mode_warning.configure(
                text=("Mode ONLINE memakai MySQL terpusat (fail-fast). "
                      "Bila koneksi MySQL gagal, aplikasi akan BERHENTI untuk mencegah "
                      "penulisan data ke SQLite yang tidak tersinkron ke pusat. "
                      "Gunakan tombol \"Tes Koneksi MySQL\" untuk memastikan server dapat dijangkau."),
                fg=COLOR_PRIMARY, bg=BG_TEAL_TINT
            )
            if hasattr(self, "btn_test"):
                try:
                    self.btn_test.configure(state="normal", text="Tes Koneksi MySQL")
                except Exception:
                    pass

    def load_sync_status(self):
        if not api_client.token:
            if hasattr(self, "lbl_sync_engine"):
                self.lbl_sync_engine.configure(
                    text="Status Engine: Memerlukan login untuk memantau status sinkronisasi",
                    fg=TEXT_PLACEHOLDER
                )
            return

        def _fetch():
            return api_client.get_sync_status()

        def _update_ui(res):
            if not res or not self.winfo_exists():
                return
            self._last_status_data = res

            is_offline = res.get("is_offline_mode", False)
            mysql_ok = res.get("mysql_connected", False)
            last_sync = res.get("last_sync_time") or "Belum pernah"
            sqlite_size = res.get("sqlite_size_kb", 0)
            pending_trxs = res.get("pending_offline_trxs", 0)

            if is_offline:
                self.lbl_sync_engine.configure(
                    text="Status Engine: MODE OFFLINE AKTIF (Menggunakan SQLite Lokal)",
                    fg=COLOR_WARNING
                )
            else:
                status_txt = "ONLINE (Terhubung ke MySQL Server)" if mysql_ok else "MYSQL TERHUBUNG LOKAL"
                self.lbl_sync_engine.configure(
                    text=f"Status Engine: {status_txt}",
                    fg=COLOR_SUCCESS
                )

            self.lbl_sync_details.configure(
                text=f"Replika Lokal: tokoku.db ({sqlite_size} KB) | Terakhir Sinkron: {last_sync}"
            )
            self.lbl_offline_trxs.configure(
                text=f"Antrian Transaksi Offline: {pending_trxs} transaksi belum diunggah"
            )

        def _on_error(err):
            if not self.winfo_exists():
                return
            self.lbl_sync_details.configure(text=f"Gagal membaca status sinkronisasi: {err}")

        run_in_background(_fetch, on_done=_update_ui, on_error=_on_error, root=self)

    def _do_mirror_sync(self):
        # 1. Peringatan antrean transaksi offline belum terunggah
        if hasattr(self, "_last_status_data") and self._last_status_data:
            pending = self._last_status_data.get("pending_offline_trxs", 0)
            if pending > 0:
                messagebox.showwarning(
                    "Peringatan Antrian Offline",
                    f"Terdapat {pending} transaksi offline yang belum diunggah!\n\n"
                    "Silakan jalankan 'Unggah Transaksi Offline' terlebih dahulu sebelum melakukan Sinkronisasi Master Data Penuh demi mencegah hilangnya data penjualan lokal.",
                    parent=self
                )
                return

        # 2. Konfirmasi tindakan
        if not messagebox.askyesno(
            "Konfirmasi Sinkronisasi Penuh",
            "Sinkronisasi Penuh akan menyalin ulang seluruh master data (produk, harga, stok, pelanggan) dari MySQL Server ke SQLite lokal.\n\n"
            "Apakah Anda yakin ingin melanjutkan sinkronisasi?",
            parent=self
        ):
            return

        self.btn_mirror_sync.configure(state="disabled", text="Menyinkronkan...")

        def _worker():
            from desktop.sync_worker import pull_catalog_delta
            ok, message, pages = pull_catalog_delta(full=True)
            return {
                "success": ok,
                "message": f"Seluruh master data berhasil disinkronkan ke SQLite lokal ({pages} halaman)." if ok else message,
            }

        def _on_done(res):
            if not self.winfo_exists():
                return
            self.btn_mirror_sync.configure(state="normal", text="Sinkronkan Master Data (MySQL SQLite)")
            if res and res.get("success"):
                messagebox.showinfo(
                    "Sinkronisasi Berhasil",
                    f"Master data berhasil disinkronkan ke SQLite lokal!\n\n{res.get('message', '')}",
                    parent=self
                )
                self.load_sync_status()
            else:
                err_msg = res.get("message") if res else "Terjadi kesalahan koneksi server."
                messagebox.showerror("Sinkronisasi Gagal", err_msg, parent=self)

        def _on_sync_error(err):
            if not self.winfo_exists():
                return
            self.btn_mirror_sync.configure(state="normal", text="Sinkronkan Master Data (MySQL SQLite)")
            messagebox.showerror("Sinkronisasi Gagal", f"Terjadi kesalahan koneksi server:\n{err}", parent=self)

        run_in_background(_worker, on_done=_on_done, on_error=_on_sync_error, root=self)

    def _do_delta_sync(self):
        self.btn_delta_sync.configure(state="disabled", text="Menyinkronkan Delta...")

        def _worker():
            from desktop.sync_worker import pull_catalog_delta
            ok, message, pages = pull_catalog_delta(full=False)
            return {
                "success": ok,
                "message": f"Delta master data berhasil disinkronkan ({pages} halaman)." if ok else message,
            }

        def _on_done(res):
            if not self.winfo_exists():
                return
            self.btn_delta_sync.configure(state="normal", text="⚡ Sinkron Cepat Delta (Hanya Data Berubah)")
            if res and res.get("success"):
                messagebox.showinfo(
                    "Delta Sync Berhasil",
                    f"Master data berhasil disinkronkan secara delta!\n\n{res.get('message', '')}",
                    parent=self
                )
                self.load_sync_status()
            else:
                err_msg = res.get("message") if res else "Terjadi kesalahan koneksi server."
                messagebox.showerror("Delta Sync Gagal", err_msg, parent=self)

        def _on_sync_error(err):
            if not self.winfo_exists():
                return
            self.btn_delta_sync.configure(state="normal", text="⚡ Sinkron Cepat Delta (Hanya Data Berubah)")
            messagebox.showerror("Delta Sync Gagal", f"Terjadi kesalahan koneksi server:\n{err}", parent=self)

        run_in_background(_worker, on_done=_on_done, on_error=_on_sync_error, root=self)

    def _do_upload_offline_trxs(self):
        self.btn_upload_trxs.configure(state="disabled", text="Mengunggah...")

        def _worker():
            from desktop.sync_worker import collect_unsynced_offline_data, mark_offline_data_as_synced
            payload = collect_unsynced_offline_data()
            if not payload:
                return {"success": True, "message": "Semua transaksi lokal (tokoku.db) sudah tersinkronkan.", "synced_count": 0}
            res = api_client.request("POST", "/api/sync/push-trxs", data=payload)
            if res and res.get("success"):
                mark_offline_data_as_synced(res)
            return res

        def _on_done(res):
            if not self.winfo_exists():
                return
            self.btn_upload_trxs.configure(state="normal", text="⬆ Unggah Transaksi Offline (SQLite MySQL)")
            if res and res.get("success"):
                messagebox.showinfo(
                    "Unggah Berhasil",
                    f"Transaksi offline berhasil diunggah ke MySQL Server!\n\n{res.get('message', '')}",
                    parent=self
                )
                self.load_sync_status()
            else:
                err_msg = res.get("message") if res else "Gagal mengunggah transaksi offline."
                messagebox.showerror("Unggah Gagal", err_msg, parent=self)

        def _on_upload_error(err):
            if not self.winfo_exists():
                return
            self.btn_upload_trxs.configure(state="normal", text="⬆ Unggah Transaksi Offline (SQLite MySQL)")
            messagebox.showerror("Unggah Gagal", f"Gagal mengunggah transaksi offline:\n{err}", parent=self)

        run_in_background(_worker, on_done=_on_done, on_error=_on_upload_error, root=self)

    def _effective_mysql_password(self, host: str, database: str, user: str) -> str:
        typed = self.ent_password.get()
        if typed or self._is_authenticated:
            return typed
        if (
            host == (self.current_cfg.get("host") or "localhost")
            and database == (self.current_cfg.get("database") or "pos_inventory_db")
            and user == (self.current_cfg.get("user") or "root")
        ):
            return self.current_cfg.get("password", "")
        return ""

    def _toggle_pwd_visibility(self):
        if not self._is_authenticated:
            self.show_pwd_var.set(False)
            self.ent_password.configure(show="*")
            return
        if self.show_pwd_var.get():
            self.ent_password.configure(show="")
        else:
            self.ent_password.configure(show="*")

    def _do_test_connection(self):
        if self.mode_var.get() == "offline":
            messagebox.showwarning(
                "Mode Offline Aktif",
                "Tes koneksi MySQL tidak berlaku dalam mode OFFLINE (SQLite lokal).\n\n"
                "Pilih \"Online — MySQL Terpusat\" untuk menguji koneksi server MySQL.",
                parent=self
            )
            return

        host = self.ent_host.get().strip() or "localhost"
        database = self.ent_database.get().strip() or "pos_inventory_db"
        user = self.ent_user.get().strip() or "root"
        password = self._effective_mysql_password(host, database, user)
        port = self.ent_port.get().strip() or "3306"

        self.btn_test.configure(state="disabled", text="Menguji...")
        self.btn_save.configure(state="disabled")

        def _worker():
            return test_mysql_connection(host, database, user, password, port)

        def _on_done(res):
            if not self.winfo_exists():
                return
            self.btn_test.configure(state="normal", text="Tes Koneksi MySQL")
            self.btn_save.configure(state="normal")
            ok, msg = res
            if ok:
                messagebox.showinfo(
                    "Tes Koneksi Sukses",
                    f"Berhasil terhubung ke MySQL Server!\n\n• Server: {host}:{port}\n• Database: {database}\n• User: {user}",
                    parent=self
                )
            else:
                messagebox.showerror(
                    "Tes Koneksi Gagal",
                    f"Gagal terhubung ke MySQL Server:\n\n{msg}\n\nPastikan MySQL Server aktif dan IP/Port dapat dijangkau dari komputer ini.",
                    parent=self
                )

        def _on_err(err):
            if not self.winfo_exists():
                return
            self.btn_test.configure(state="normal", text="Tes Koneksi MySQL")
            self.btn_save.configure(state="normal")
            messagebox.showerror("Tes Koneksi Gagal", f"Gagal menguji koneksi: {err}", parent=self)

        run_in_background(_worker, on_done=_on_done, on_error=_on_err, root=self)

    def _do_save(self):
        if self.mode_var.get() == "offline":
            self._save_offline_mode()
            return
        if not self._is_authenticated and os.path.exists(ENV_PATH):
            messagebox.showerror(
                "Akses Ditolak",
                "Perubahan konfigurasi server MySQL (.env) hanya dapat dilakukan setelah login sebagai Administrator/Supervisor.",
                parent=self
            )
            return

        host = self.ent_host.get().strip() or "localhost"
        database = self.ent_database.get().strip() or "pos_inventory_db"
        user = self.ent_user.get().strip() or "root"
        password = self._effective_mysql_password(host, database, user)
        port = self.ent_port.get().strip() or "3306"

        self.btn_save.configure(state="disabled", text="Menguji & Menyimpan...")
        self.btn_test.configure(state="disabled")

        def _worker():
            return test_mysql_connection(host, database, user, password, port)

        def _on_done(res):
            if not self.winfo_exists():
                return
            self.btn_save.configure(state="normal", text="Simpan Pengaturan")
            self.btn_test.configure(state="normal")
            ok, msg = res
            if not ok:
                messagebox.showerror(
                    "Koneksi Gagal — Tidak Dapat Menyimpan",
                    f"Koneksi ke MySQL Server gagal diuji:\n\n{msg}\n\n"
                    "Pengaturan koneksi yang gagal TIDAK BOLEH disimpan karena akan menyebabkan aplikasi tidak dapat dibuka kembali.\n"
                    "Silakan periksa kembali Host, Port, Database, User, dan Password.",
                    parent=self
                )
                return

            saved = write_database_config(host, database, user, password, port,
                                          force_offline=False, fallback_allowed=False)
            if saved:
                messagebox.showinfo(
                    "Pengaturan Disimpan",
                    f"Mode ONLINE (MySQL Terpusat) berhasil disimpan!\n\n• Server: {host}:{port}\n• Database: {database}\n• User: {user}\n\nAplikasi akan berhenti (fail-fast) bila MySQL tidak dapat dijangkau, untuk mencegah data tertulis ke SQLite lokal.\n\nSilakan restart aplikasi agar koneksi baru aktif sepenuhnya.",
                    parent=self
                )
                self.close_modal()
            else:
                messagebox.showerror("Error", "Gagal menyimpan konfigurasi database!", parent=self)

        def _on_err(err):
            if not self.winfo_exists():
                return
            self.btn_save.configure(state="normal", text="Simpan Pengaturan")
            self.btn_test.configure(state="normal")
            messagebox.showerror("Error", f"Gagal menguji koneksi MySQL: {err}", parent=self)

        run_in_background(_worker, on_done=_on_done, on_error=_on_err, root=self)

    def _save_offline_mode(self):
        """Menyimpan mode OFFLINE: DATABASE_URL=sqlite + ALLOW_SQLITE_FALLBACK=false (engine lokal murni)."""
        if not self._is_authenticated:
            messagebox.showerror(
                "Akses Ditolak",
                "Pengalihan permanen ke Mode Offline (.env) hanya dapat dilakukan setelah login sebagai Administrator/Supervisor.",
                parent=self
            )
            return
        if not messagebox.askyesno(
            "Konfirmasi Mode Offline",
            "Anda akan beralih ke MODE OFFLINE (SQLite Lokal / tokoku.db).\n\n"
            "• Data transaksi yang dibuat TIDAK tersinkron ke database pusat MySQL.\n"
            "• Ini hanya disarankan untuk station terisolasi / situasi darurat.\n\n"
            "Lanjutkan ke mode offline?",
            parent=self
        ):
            return

        saved = write_database_config(force_offline=True, fallback_allowed=False)
        if saved:
            messagebox.showinfo(
                "Pengaturan Disimpan",
                "Mode OFFLINE (SQLite Lokal) berhasil disimpan!\n\n"
                "DATABASE_URL kini menunjuk ke tokoku.db (SQLite lokal).\n\n"
                "Data di mode ini tidak ter-sync ke MySQL pusat secara otomatis.\n\n"
                "Silakan restart aplikasi agar mode offline aktif sepenuhnya.",
                parent=self
            )
            self.close_modal()
        else:
            messagebox.showerror("Error", "Gagal menyimpan konfigurasi mode offline!", parent=self)
