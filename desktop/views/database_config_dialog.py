import os
import re
import tkinter as tk
from tkinter import messagebox
from urllib.parse import quote, unquote

import desktop.styles as _styles
from desktop.api_client import api_client, run_in_background
from desktop.config import PROJECT_ROOT
from desktop.design_system import auto_wrap_label, create_text_input
from desktop.spacing import SP_0, SP_2, SP_4, SP_8, SP_12, SP_16, SP_24
from desktop.styles import (
    BG_INFO,
    BG_INPUT_FIELD,
    BG_INPUT_MUTED,
    BG_MODAL_CANVAS,
    BG_WARNING,
    BORDER_CONTROL,
    BORDER_DEFAULT,
    BORDER_FOCUS,
    COLOR_PRIMARY,
    COLOR_SUCCESS,
    COLOR_WARNING,
    FONT_MONO_NAME,
    FONT_SIZE_BODY,
    FONT_SIZE_CAPTION,
    FONT_SIZE_H3,
    INPUT_HEIGHT_MD,
    MODAL_MAX_HEIGHT_RATIO,
    TEXT_INFO,
    TEXT_MUTED,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
    TEXT_WARNING,
    _get_monitor_for_window,
    center_window,
    font_px,
    scale_dpi,
)
from tkinter import ttk
from desktop.views.button_helper import create_bordered_button, create_btn_primary
from desktop.views.modal_helper import StandardModal
ENV_PATH = os.path.join(PROJECT_ROOT, ".env")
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


def _resolve_screen_bounds(widget):
    """Mengembalikan ukuran area monitor aktif dengan batas winfo_screenwidth/height."""
    try:
        _mx, _my, sw, sh = _get_monitor_for_window(widget)
    except Exception:
        sw, sh = 1366, 768
    try:
        tk_sw = int(widget.winfo_screenwidth())
        tk_sh = int(widget.winfo_screenheight())
        if tk_sw > 0:
            sw = min(sw, tk_sw)
        if tk_sh > 0:
            sh = min(sh, tk_sh)
    except Exception:
        pass
    return sw, sh


def _configure_db_styles(widget):
    """Konfigurasi ttk styles terpadu untuk dialog koneksi database berbasis token tema."""
    body_font = font_px(FONT_SIZE_BODY)
    st = ttk.Style(widget)
    st.configure(
        "DBConfig.TCheckbutton",
        background=BG_MODAL_CANVAS,
        foreground=TEXT_PRIMARY,
        font=body_font,
    )
    st.map(
        "DBConfig.TCheckbutton",
        background=[("active", BG_MODAL_CANVAS), ("disabled", BG_MODAL_CANVAS)],
        foreground=[("disabled", TEXT_MUTED)],
    )
    st.configure(
        "DBConfig.TRadiobutton",
        background=BG_MODAL_CANVAS,
        foreground=TEXT_PRIMARY,
        font=body_font,
    )
    st.map(
        "DBConfig.TRadiobutton",
        background=[("active", BG_MODAL_CANVAS), ("disabled", BG_MODAL_CANVAS)],
        foreground=[("disabled", TEXT_MUTED)],
    )


def _set_text_input_disabled(ent, disabled=True):
    """Sinkronkan status disabled pada Entry beserta wrapper bingkainya."""
    wrap = getattr(ent, "_border_wrap", None)
    if disabled:
        ent.configure(
            state="disabled",
            disabledbackground=BG_INPUT_MUTED,
            disabledforeground=TEXT_MUTED,
        )
        if wrap is not None:
            wrap.configure(bg=BG_INPUT_MUTED, highlightbackground=BORDER_DEFAULT, highlightthickness=1)
    else:
        ent.configure(state="normal", bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY)
        if wrap is not None:
            wrap.configure(bg=BG_INPUT_FIELD, highlightbackground=BORDER_CONTROL, highlightthickness=1)


def _field_label(parent, text):
    lbl = tk.Label(
        parent,
        text=text,
        font=font_px(FONT_SIZE_BODY, "bold"),
        fg=TEXT_SECONDARY,
        bg=BG_MODAL_CANVAS,
        anchor="w",
    )
    lbl.pack(fill="x", pady=(SP_0, SP_4))
    return lbl


class DatabaseConfigDialog(StandardModal):
    """
    StandardModal: Dialog Pengaturan Koneksi Database MySQL & Sinkronisasi SQLite Lokal.
    Tanpa pita header, tanpa subjudul, tanpa bingkai berlapis, satu tombol primary.
    """

    _TXT_MIRROR_SYNC = "Sinkron Master Penuh (MySQL ke SQLite)"
    _TXT_UPLOAD_TRXS = "Unggah Transaksi Offline (SQLite ke MySQL)"
    _TXT_DELTA_SYNC = "Sinkron Cepat Delta (Data Berubah)"

    def __init__(self, parent):
        eff_sw, eff_sh = _resolve_screen_bounds(parent)
        dpi = max(1.0, float(_styles.DPI_SCALE))
        dlg_w = min(760, max(640, int((eff_sw - scale_dpi(40)) / dpi)))
        dlg_h = min(720, max(480, int((eff_sh * MODAL_MAX_HEIGHT_RATIO) / dpi)))

        super().__init__(
            parent,
            title="Pengaturan Database & Sinkronisasi Offline",
            width=dlg_w,
            height=dlg_h,
            scrollable=True,
            min_width=640,
            min_height=460,
            resizable=True,
        )

        self.current_cfg = parse_database_url()
        self._is_authenticated = bool(getattr(api_client, "token", None) or getattr(parent, "current_user", None))
        # Deteksi mode awal sesuai logika app/database.py (SQLite murni ATAU fallback diizinkan => offline)
        self.start_offline = detect_current_mode()
        self._build_ui()
        self._fit_dialog_geometry()
        self.after_idle(self._fit_dialog_geometry)
        if api_client.token:
            self.load_sync_status()

    def _fit_dialog_geometry(self):
        try:
            if not self.winfo_exists():
                return
            self.update_idletasks()
            eff_sw, eff_sh = _resolve_screen_bounds(self)
            max_w = max(scale_dpi(600), eff_sw - scale_dpi(40))
            max_h = max(scale_dpi(400), int(eff_sh * MODAL_MAX_HEIGHT_RATIO))
            req_h = (
                self.card_container.winfo_reqheight()
                + self.bottom_bar.winfo_reqheight()
                + scale_dpi(SP_24 + SP_16)
            )
            target_w = min(self.modal_width, max_w)
            target_h = min(max(scale_dpi(440), req_h), max_h)
            self.modal_width = target_w
            self.modal_height = target_h
            self.geometry(f"{target_w}x{target_h}")
            center_window(self, target_w, target_h, self.parent)
            if hasattr(self.card_container, "_sync_scroll"):
                self.card_container._sync_scroll()
        except Exception:
            pass

    def _build_ui(self):
        _configure_db_styles(self)
        body_font = font_px(FONT_SIZE_BODY)
        bold_font = font_px(FONT_SIZE_BODY, "bold")
        caption_font = font_px(FONT_SIZE_CAPTION)
        h3_font = font_px(FONT_SIZE_H3, "bold")
        mono_font = font_px(FONT_SIZE_BODY, family=FONT_MONO_NAME)

        # 1. FOOTER: Batal [Esc] -> Tes Koneksi MySQL -> Simpan Pengaturan (satu primary kanan)
        self.btn_cancel.destroy()
        self.btn_save = create_btn_primary(
            self.bottom_bar,
            text="Simpan Pengaturan",
            size="md",
            command=self._do_save,
        )
        self.btn_save.pack(side="right", padx=(SP_8, SP_0))

        self._test_wrap, self.btn_test = create_bordered_button(
            self.bottom_bar,
            text="Tes Koneksi MySQL",
            variant="secondary",
            size="md",
            command=self._do_test_connection,
        )
        self._test_wrap.pack(side="right", padx=(SP_8, SP_0))

        self._cancel_wrap, self.btn_cancel = create_bordered_button(
            self.bottom_bar,
            text="Batal [Esc]",
            variant="secondary",
            size="md",
            command=self.close_modal,
        )
        self._cancel_wrap.pack(side="right", padx=(SP_0, SP_0))

        # 2. MAIN FORM CONTAINER (langsung di atas BG_MODAL_CANVAS, tanpa bingkai kartu berlapis)
        form = tk.Frame(self.card_container, bg=BG_MODAL_CANVAS, padx=SP_4, pady=SP_0)
        form.pack(fill="both", expand=True)

        # --- SEKSI 1: MODE KONEKSI DATABASE ---
        tk.Label(
            form,
            text="Mode Koneksi Database",
            font=h3_font,
            fg=TEXT_PRIMARY,
            bg=BG_MODAL_CANVAS,
            anchor="w",
        ).pack(fill="x", pady=(SP_0, SP_8))

        self.mode_var = tk.StringVar(value="offline" if self.start_offline else "online")

        def _on_mode_change(*_a):
            self._apply_mode_ui()

        rb_online = ttk.Radiobutton(
            form,
            text="Online - MySQL Terpusat (Fail-Fast)",
            value="online",
            variable=self.mode_var,
            style="DBConfig.TRadiobutton",
            command=_on_mode_change,
        )
        rb_online.pack(anchor="w", pady=(SP_0, SP_4))

        rb_offline = ttk.Radiobutton(
            form,
            text="Offline - SQLite Lokal (Tanpa Sinkron Otomatis)",
            value="offline",
            variable=self.mode_var,
            style="DBConfig.TRadiobutton",
            command=_on_mode_change,
        )
        rb_offline.pack(anchor="w", pady=(SP_0, SP_8))

        self.lbl_mode_warning = tk.Label(
            form,
            text="",
            font=caption_font,
            fg=TEXT_INFO,
            bg=BG_INFO,
            justify="left",
            anchor="w",
            padx=SP_12,
            pady=SP_8,
            relief="flat",
            bd=0,
            highlightthickness=1,
            highlightbackground=BORDER_DEFAULT,
        )
        self.lbl_mode_warning.pack(fill="x", pady=(SP_0, SP_12))
        auto_wrap_label(self.lbl_mode_warning, margin=SP_12, min_width=200)

        tk.Frame(form, bg=BORDER_DEFAULT, height=1).pack(fill="x", pady=(SP_0, SP_12))

        # --- SEKSI 2: KONEKSI SERVER MYSQL (2 kolom, label di atas input) ---
        tk.Label(
            form,
            text="Koneksi Server MySQL",
            font=h3_font,
            fg=TEXT_PRIMARY,
            bg=BG_MODAL_CANVAS,
            anchor="w",
        ).pack(fill="x", pady=(SP_0, SP_8))

        self.grid_mysql = tk.Frame(form, bg=BG_MODAL_CANVAS)
        self.grid_mysql.pack(fill="x", pady=(SP_0, SP_12))
        self.grid_mysql.columnconfigure(0, weight=3, minsize=max(160, scale_dpi(160)))
        self.grid_mysql.columnconfigure(1, weight=2, minsize=scale_dpi(140))

        def _cell(row, col, label_text, *, columnspan=1, pady=(SP_0, SP_8)):
            px = (SP_0, SP_0) if columnspan == 2 else ((SP_0, SP_8) if col == 0 else (SP_8, SP_0))
            c = tk.Frame(self.grid_mysql, bg=BG_MODAL_CANVAS)
            c.grid(row=row, column=col, columnspan=columnspan, sticky="ew", padx=px, pady=pady)
            _field_label(c, label_text)
            return c

        w_host, self.ent_host = create_text_input(
            _cell(0, 0, "IP Server / Host"), font=body_font, height=INPUT_HEIGHT_MD, pad_x=SP_12
        )
        w_host.pack(fill="x")
        self.ent_host.insert(0, self.current_cfg.get("host", "localhost"))

        w_port, self.ent_port = create_text_input(
            _cell(0, 1, "Port MySQL"), font=mono_font, height=INPUT_HEIGHT_MD, pad_x=SP_12
        )
        w_port.pack(fill="x")
        self.ent_port.insert(0, self.current_cfg.get("port", "3306"))

        w_db, self.ent_database = create_text_input(
            _cell(1, 0, "Nama Database"), font=body_font, height=INPUT_HEIGHT_MD, pad_x=SP_12
        )
        w_db.pack(fill="x")
        self.ent_database.insert(0, self.current_cfg.get("database", "pos_inventory_db"))

        w_user, self.ent_user = create_text_input(
            _cell(1, 1, "User Database"), font=body_font, height=INPUT_HEIGHT_MD, pad_x=SP_12
        )
        w_user.pack(fill="x")
        self.ent_user.insert(0, self.current_cfg.get("user", "root"))

        c_pwd = _cell(2, 0, "Password Database", columnspan=2, pady=(SP_0, SP_0))
        pwd_row = tk.Frame(c_pwd, bg=BG_MODAL_CANVAS)
        pwd_row.pack(fill="x")
        pwd_row.columnconfigure(0, weight=1)

        w_pwd, self.ent_password = create_text_input(
            pwd_row, font=body_font, height=INPUT_HEIGHT_MD, pad_x=SP_12
        )
        self.ent_password.configure(show="*")
        w_pwd.grid(row=0, column=0, sticky="ew", padx=(SP_0, SP_8))
        if self._is_authenticated:
            self.ent_password.insert(0, self.current_cfg.get("password", ""))

        self.show_pwd_var = tk.BooleanVar(value=False)
        self.btn_eye = ttk.Checkbutton(
            pwd_row,
            text="Lihat",
            variable=self.show_pwd_var,
            style="DBConfig.TCheckbutton",
            command=self._toggle_pwd_visibility,
        )
        if not self._is_authenticated:
            # Cegah intip password .env saat dialog dibuka dari layar belum login
            self.btn_eye.configure(state="disabled")
        self.btn_eye.grid(row=0, column=1, sticky="e")

        tk.Frame(form, bg=BORDER_DEFAULT, height=1).pack(fill="x", pady=(SP_0, SP_12))

        # --- SEKSI 3: REPLIKA OFFLINE LOKAL (SQLITE MIRROR) ---
        tk.Label(
            form,
            text="Replika Offline Lokal (SQLite Mirror)",
            font=h3_font,
            fg=TEXT_PRIMARY,
            bg=BG_MODAL_CANVAS,
            anchor="w",
        ).pack(fill="x", pady=(SP_0, SP_8))

        sync_strip = tk.Frame(
            form,
            bg=BG_INPUT_MUTED,
            relief="flat",
            bd=0,
            highlightthickness=1,
            highlightbackground=BORDER_DEFAULT,
            padx=SP_12,
            pady=SP_8,
        )
        sync_strip.pack(fill="x", pady=(SP_0, SP_12))

        self.lbl_sync_engine = tk.Label(
            sync_strip,
            text="Status Engine: Memeriksa koneksi...",
            font=bold_font,
            fg=COLOR_PRIMARY,
            bg=BG_INPUT_MUTED,
            anchor="w",
            justify="left",
        )
        self.lbl_sync_engine.pack(fill="x")
        auto_wrap_label(self.lbl_sync_engine, margin=SP_12, min_width=200)

        self.lbl_sync_details = tk.Label(
            sync_strip,
            text="Replika Lokal: tokoku.db | Terakhir Sinkron: -",
            font=caption_font,
            fg=TEXT_SECONDARY,
            bg=BG_INPUT_MUTED,
            anchor="w",
            justify="left",
        )
        self.lbl_sync_details.pack(fill="x", pady=(SP_2, SP_2))
        auto_wrap_label(self.lbl_sync_details, margin=SP_12, min_width=200)

        self.lbl_offline_trxs = tk.Label(
            sync_strip,
            text="Antrian Transaksi Offline: 0 data",
            font=caption_font,
            fg=TEXT_WARNING,
            bg=BG_INPUT_MUTED,
            anchor="w",
            justify="left",
        )
        self.lbl_offline_trxs.pack(fill="x")
        auto_wrap_label(self.lbl_offline_trxs, margin=SP_12, min_width=200)

        sync_btn_bar = tk.Frame(form, bg=BG_MODAL_CANVAS)
        sync_btn_bar.pack(fill="x", pady=(SP_0, SP_4))
        sync_btn_bar.columnconfigure(0, weight=1, uniform="sync_action")
        sync_btn_bar.columnconfigure(1, weight=1, uniform="sync_action")

        mirror_wrap, self.btn_mirror_sync = create_bordered_button(
            sync_btn_bar,
            text=self._TXT_MIRROR_SYNC,
            variant="secondary",
            size="sm",
            command=self._do_mirror_sync,
        )
        mirror_wrap.grid(row=0, column=0, sticky="ew", padx=(SP_0, SP_4))

        upload_wrap, self.btn_upload_trxs = create_bordered_button(
            sync_btn_bar,
            text=self._TXT_UPLOAD_TRXS,
            variant="secondary",
            size="sm",
            command=self._do_upload_offline_trxs,
        )
        upload_wrap.grid(row=0, column=1, sticky="ew", padx=(SP_4, SP_0))

        delta_wrap, self.btn_delta_sync = create_bordered_button(
            sync_btn_bar,
            text=self._TXT_DELTA_SYNC,
            variant="secondary",
            size="sm",
            command=self._do_delta_sync,
        )
        delta_wrap.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(SP_8, SP_0))

        self._apply_mode_ui()

    def _apply_mode_ui(self):
        """Mengaktifkan/menonaktifkan form MySQL sesuai mode yang dipilih, plus peringatan jelas."""
        is_offline = self.mode_var.get() == "offline"

        for ent in (self.ent_host, self.ent_port, self.ent_database, self.ent_user, self.ent_password):
            _set_text_input_disabled(ent, is_offline)

        self.btn_eye.configure(state="disabled" if (is_offline or not self._is_authenticated) else "normal")

        if is_offline:
            self.lbl_mode_warning.configure(
                text=(
                    "PERHATIAN: Mode OFFLINE memakai database SQLite lokal (tokoku.db). "
                    "Data transaksi yang dibuat TIDAK otomatis tersinkron ke database pusat MySQL. "
                    "Mode ini hanya untuk situasi darurat / station terisolasi. "
                    "Untuk kembali ke mode online, pilih \"Online - MySQL Terpusat\" lalu "
                    "lengkapi kredensial MySQL dan simpan."
                ),
                fg=TEXT_WARNING,
                bg=BG_WARNING,
            )
            if hasattr(self, "btn_test"):
                self.btn_test.configure(state="disabled", text="Tes Koneksi MySQL")
        else:
            self.lbl_mode_warning.configure(
                text=(
                    "Mode ONLINE memakai MySQL terpusat (fail-fast). "
                    "Bila koneksi MySQL gagal, aplikasi akan BERHENTI untuk mencegah "
                    "penulisan data ke SQLite yang tidak tersinkron ke pusat. "
                    "Gunakan tombol \"Tes Koneksi MySQL\" untuk memastikan server dapat dijangkau."
                ),
                fg=TEXT_INFO,
                bg=BG_INFO,
            )
            if hasattr(self, "btn_test"):
                self.btn_test.configure(state="normal", text="Tes Koneksi MySQL")

        self.after_idle(self._fit_dialog_geometry)

    def load_sync_status(self):
        if not api_client.token:
            if hasattr(self, "lbl_sync_engine"):
                self.lbl_sync_engine.configure(
                    text="Status Engine: Memerlukan login untuk memantau status sinkronisasi",
                    fg=TEXT_MUTED,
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
                    fg=COLOR_WARNING,
                )
            else:
                status_txt = "ONLINE (Terhubung ke MySQL Server)" if mysql_ok else "MYSQL TERHUBUNG LOKAL"
                self.lbl_sync_engine.configure(
                    text=f"Status Engine: {status_txt}",
                    fg=COLOR_SUCCESS,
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
        if hasattr(self, "_last_status_data") and self._last_status_data:
            pending = self._last_status_data.get("pending_offline_trxs", 0)
            if pending > 0:
                messagebox.showwarning(
                    "Peringatan Antrian Offline",
                    f"Terdapat {pending} transaksi offline yang belum diunggah!\n\n"
                    "Silakan jalankan 'Unggah Transaksi Offline' terlebih dahulu sebelum melakukan Sinkronisasi Master Data Penuh demi mencegah hilangnya data penjualan lokal.",
                    parent=self,
                )
                return

        if not messagebox.askyesno(
            "Konfirmasi Sinkronisasi Penuh",
            "Sinkronisasi Penuh akan menyalin ulang seluruh master data (produk, harga, stok, pelanggan) dari MySQL Server ke SQLite lokal.\n\n"
            "Apakah Anda yakin ingin melanjutkan sinkronisasi?",
            parent=self,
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
            self.btn_mirror_sync.configure(state="normal", text=self._TXT_MIRROR_SYNC)
            if res and res.get("success"):
                messagebox.showinfo(
                    "Sinkronisasi Berhasil",
                    f"Master data berhasil disinkronkan ke SQLite lokal!\n\n{res.get('message', '')}",
                    parent=self,
                )
                self.load_sync_status()
            else:
                err_msg = res.get("message") if res else "Terjadi kesalahan koneksi server."
                messagebox.showerror("Sinkronisasi Gagal", err_msg, parent=self)

        def _on_sync_error(err):
            if not self.winfo_exists():
                return
            self.btn_mirror_sync.configure(state="normal", text=self._TXT_MIRROR_SYNC)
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
            self.btn_delta_sync.configure(state="normal", text=self._TXT_DELTA_SYNC)
            if res and res.get("success"):
                messagebox.showinfo(
                    "Delta Sync Berhasil",
                    f"Master data berhasil disinkronkan secara delta!\n\n{res.get('message', '')}",
                    parent=self,
                )
                self.load_sync_status()
            else:
                err_msg = res.get("message") if res else "Terjadi kesalahan koneksi server."
                messagebox.showerror("Delta Sync Gagal", err_msg, parent=self)

        def _on_sync_error(err):
            if not self.winfo_exists():
                return
            self.btn_delta_sync.configure(state="normal", text=self._TXT_DELTA_SYNC)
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
            self.btn_upload_trxs.configure(state="normal", text=self._TXT_UPLOAD_TRXS)
            if res and res.get("success"):
                messagebox.showinfo(
                    "Unggah Berhasil",
                    f"Transaksi offline berhasil diunggah ke MySQL Server!\n\n{res.get('message', '')}",
                    parent=self,
                )
                self.load_sync_status()
            else:
                err_msg = res.get("message") if res else "Gagal mengunggah transaksi offline."
                messagebox.showerror("Unggah Gagal", err_msg, parent=self)

        def _on_upload_error(err):
            if not self.winfo_exists():
                return
            self.btn_upload_trxs.configure(state="normal", text=self._TXT_UPLOAD_TRXS)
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
                "Pilih \"Online - MySQL Terpusat\" untuk menguji koneksi server MySQL.",
                parent=self,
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
                    f"Berhasil terhubung ke MySQL Server!\n\n- Server: {host}:{port}\n- Database: {database}\n- User: {user}",
                    parent=self,
                )
            else:
                messagebox.showerror(
                    "Tes Koneksi Gagal",
                    f"Gagal terhubung ke MySQL Server:\n\n{msg}\n\nPastikan MySQL Server aktif dan IP/Port dapat dijangkau dari komputer ini.",
                    parent=self,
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
                parent=self,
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
                    "Koneksi Gagal - Tidak Dapat Menyimpan",
                    f"Koneksi ke MySQL Server gagal diuji:\n\n{msg}\n\n"
                    "Pengaturan koneksi yang gagal TIDAK BOLEH disimpan karena akan menyebabkan aplikasi tidak dapat dibuka kembali.\n"
                    "Silakan periksa kembali Host, Port, Database, User, dan Password.",
                    parent=self,
                )
                return

            saved = write_database_config(
                host,
                database,
                user,
                password,
                port,
                force_offline=False,
                fallback_allowed=False,
            )
            if saved:
                messagebox.showinfo(
                    "Pengaturan Disimpan",
                    f"Mode ONLINE (MySQL Terpusat) berhasil disimpan!\n\n- Server: {host}:{port}\n- Database: {database}\n- User: {user}\n\nAplikasi akan berhenti (fail-fast) bila MySQL tidak dapat dijangkau, untuk mencegah data tertulis ke SQLite lokal.\n\nSilakan restart aplikasi agar koneksi baru aktif sepenuhnya.",
                    parent=self,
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
                parent=self,
            )
            return
        if not messagebox.askyesno(
            "Konfirmasi Mode Offline",
            "Anda akan beralih ke MODE OFFLINE (SQLite Lokal / tokoku.db).\n\n"
            "- Data transaksi yang dibuat TIDAK tersinkron ke database pusat MySQL.\n"
            "- Ini hanya disarankan untuk station terisolasi / situasi darurat.\n\n"
            "Lanjutkan ke mode offline?",
            parent=self,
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
                parent=self,
            )
            self.close_modal()
        else:
            messagebox.showerror("Error", "Gagal menyimpan konfigurasi mode offline!", parent=self)
