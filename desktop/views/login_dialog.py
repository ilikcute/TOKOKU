import os
import tkinter as tk
from tkinter import ttk, messagebox

from desktop.styles import (
    BG_INPUT_FIELD,
    BG_MODAL_CANVAS,
    BG_MODAL_CARD,
    BG_MODAL_HEADER,
    BG_SIDEBAR_HOVER,
    BG_SURFACE_CARD,
    BORDER_DEFAULT,
    BORDER_FOCUS,
    COLOR_WARNING,
    FONT_NAME,
    TEXT_MUTED,
    TEXT_ON_DARK,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
    TEXT_TEAL_LIGHT,
    attach_focus_lifecycle,
    center_window,
    clamp_window_geometry,
    set_window_icon,
)
from desktop.design_system import FONT_CAPTION, FONT_EMPHASIS, FONT_LABEL, FONT_MICRO, FONT_SECTION
from desktop.spacing import SP_0, SP_12, SP_16, SP_20, SP_24, SP_4, SP_6, SP_8
from desktop.views.button_helper import create_btn_primary, create_btn_outline
from desktop.views.modal_helper import attach_toplevel_close_restore
from desktop.api_client import api_client, run_in_background, APIError
from desktop.styles import FONT_SMALL
from desktop.styles import FONT_ICON_MD

class LoginDialog(tk.Toplevel):
    """
    Dialog Login Kasir / Staff Toko
    Dilengkapi Proteksi Multi-Click, Animasi Indeterminate Progressbar, & Thread Asinkron
    """
    def __init__(self, parent, on_success_callback):
        super().__init__(parent)
        self.title("Masuk Sistem - TOKOKU POS & Inventory")
        _lw, _lh = clamp_window_geometry(self, 500, 580, apply_scale=True)
        self.geometry(f"{_lw}x{_lh}")
        self.resizable(False, False)
        self.configure(bg=BG_MODAL_CANVAS)
        self.on_success = on_success_callback
        self.is_logging_in = False
        self._anim_timer = None
        self._anim_step = 0
        self._close_modal = attach_toplevel_close_restore(
            self, parent, grab=True, can_close=lambda: not self.is_logging_in
        )

        set_window_icon(self)

        self._build_ui()
        center_window(self, _lw, _lh, parent)

    def _build_ui(self):
        # 1. Header (Deep Emerald Teal Header with Cart Icon)
        header = tk.Frame(self, bg=BG_MODAL_HEADER, padx=SP_20, pady=SP_12)
        header.pack(fill="x", side="top")

        lbl_icon = tk.Label(
            header, text="", font=FONT_ICON_MD,
            bg=BG_SIDEBAR_HOVER, fg=TEXT_ON_DARK, width=2, height=1, relief="flat"
        )
        lbl_icon.pack(side="left", padx=(SP_0, SP_16))

        title_box = tk.Frame(header, bg=BG_MODAL_HEADER)
        title_box.pack(side="left", fill="both", expand=True)

        tk.Label(
            title_box, text="TOKOKU POS & INVENTORY",
            font=FONT_SECTION, fg=TEXT_ON_DARK, bg=BG_MODAL_HEADER
        ).pack(anchor="w")

        tk.Label(
            title_box, text="Silakan masuk menggunakan akun kasir / staf Anda",
            font=FONT_CAPTION, fg=TEXT_TEAL_LIGHT, bg=BG_MODAL_HEADER,
            wraplength=380, justify="left"
        ).pack(anchor="w")

        # 2. Main Form Card (White Card Container)
        form_card = tk.Frame(self, bg=BG_MODAL_CARD, padx=SP_24, pady=SP_20, relief="solid", bd=1, highlightbackground=BORDER_DEFAULT)
        form_card.pack(fill="both", expand=True, padx=SP_20, pady=SP_16)

        # Username Field
        tk.Label(
            form_card, text="Username Kasir / Pengguna *:",
            font=FONT_EMPHASIS, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD
        ).pack(anchor="w", pady=(SP_0, SP_4))

        self.ent_username = tk.Entry(
            form_card, font=FONT_SMALL, bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY,
            relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_DEFAULT
        )
        self.ent_username.pack(fill="x", pady=(SP_0, SP_12), ipady=5)
        attach_focus_lifecycle(self.ent_username)

        # Password Field
        tk.Label(
            form_card, text="Kata Sandi / PIN *:",
            font=FONT_EMPHASIS, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD
        ).pack(anchor="w", pady=(SP_0, SP_4))

        pwd_frame = tk.Frame(form_card, bg=BG_SURFACE_CARD)
        pwd_frame.pack(fill="x", pady=(SP_0, SP_8))

        self.ent_password = tk.Entry(
            pwd_frame, font=FONT_SMALL, bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY,
            relief="solid", bd=1, show="•", highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_DEFAULT
        )
        self.ent_password.pack(fill="x", side="left", expand=True, ipady=5)
        attach_focus_lifecycle(self.ent_password)

        # Options Row: "Lihat Kata Sandi" on left, "* Wajib diisi" on right
        opts_row = tk.Frame(form_card, bg=BG_SURFACE_CARD)
        opts_row.pack(fill="x", pady=(SP_0, SP_12))

        self.var_show_pwd = tk.BooleanVar(value=False)
        chk_pwd = tk.Checkbutton(
            opts_row, text="Lihat Kata Sandi", variable=self.var_show_pwd,
            font=FONT_MICRO, fg=TEXT_MUTED, bg=BG_SURFACE_CARD,
            activebackground=BG_SURFACE_CARD, command=self._toggle_password_visibility,
            cursor="hand2"
        )
        chk_pwd.pack(side="left")

        tk.Label(opts_row, text="* Wajib diisi", font=FONT_MICRO, fg=TEXT_MUTED, bg=BG_SURFACE_CARD).pack(side="right")

        # Mode Koneksi Selector: Online (Server) vs Offline (SQLite)
        mode_box = tk.Frame(form_card, bg=BG_SURFACE_CARD)
        mode_box.pack(fill="x", pady=(SP_0, SP_4))

        tk.Label(
            mode_box, text="Basis Data:", font=FONT_MICRO,
            fg=TEXT_MUTED, bg=BG_SURFACE_CARD
        ).pack(side="left", padx=(0, SP_6))

        self.mode_var = tk.StringVar(value="offline" if getattr(api_client, "is_offline_mode", False) else "online")

        rb_online = tk.Radiobutton(
            mode_box, text="Online (Server)", value="online", variable=self.mode_var,
            font=FONT_MICRO, fg=TEXT_PRIMARY, bg=BG_SURFACE_CARD,
            activebackground=BG_SURFACE_CARD, selectcolor=BG_SURFACE_CARD,
            command=self._on_mode_toggled, cursor="hand2"
        )
        rb_online.pack(side="left", padx=(0, SP_6))

        rb_offline = tk.Radiobutton(
            mode_box, text="Offline (SQLite Lokal)", value="offline", variable=self.mode_var,
            font=FONT_MICRO, fg=COLOR_WARNING, bg=BG_SURFACE_CARD,
            activebackground=BG_SURFACE_CARD, selectcolor=BG_SURFACE_CARD,
            command=self._on_mode_toggled, cursor="hand2"
        )
        rb_offline.pack(side="left")

        self.lbl_mode_info = tk.Label(
            form_card,
            text=f"Server: {api_client.base_url}" if not getattr(api_client, "is_offline_mode", False) else "⚠️ Mode: Basis Data Lokal Offline (tokoku.db)",
            font=FONT_MICRO,
            fg=TEXT_MUTED if not getattr(api_client, "is_offline_mode", False) else COLOR_WARNING,
            bg=BG_SURFACE_CARD
        )
        self.lbl_mode_info.pack(anchor="w", pady=(0, SP_8))

        # Action Buttons Frame (Batal [Esc] & Masuk ke Sistem [Enter])
        # Pinned to bottom of card so they are never clipped
        self.btn_box = tk.Frame(form_card, bg=BG_MODAL_CARD)
        self.btn_box.pack(fill="x", side="bottom", pady=(SP_8, SP_0))

        self.btn_cancel = create_btn_outline(
            self.btn_box, text="Batal [Esc]", size="md",
            command=self._do_cancel
        )
        self.btn_cancel.pack(side="left", fill="x", expand=True, padx=(SP_0, SP_6))

        self.btn_login = create_btn_primary(
            self.btn_box, text="Masuk ke Sistem [Enter]", size="md",
            command=self._do_login
        )
        self.btn_login.pack(side="right", fill="x", expand=True, padx=(SP_6, SP_0))

        # Status / Loading Text Label (Hidden by default)
        self.lbl_loading_status = tk.Label(
            form_card, text="", font=FONT_LABEL,
            fg=BORDER_FOCUS, bg=BG_SURFACE_CARD
        )

        # Animated Progress Bar (Hidden by default)
        self.prog_bar = ttk.Progressbar(form_card, mode="indeterminate", length=200)

        # Keyboard Bindings
        self.bind("<Return>", lambda e: self._do_login())
        self.after(50, lambda: self.ent_username.focus_set() if self.winfo_exists() else None)

    def _do_cancel(self):
        self._close_modal()

    def _toggle_password_visibility(self):
        if self.var_show_pwd.get():
            self.ent_password.configure(show="")
        else:
            self.ent_password.configure(show="•")

    def _on_mode_toggled(self):
        val = self.mode_var.get()
        if val == "offline":
            self._activate_offline_mode()
        else:
            api_client.switch_to_online_mode()
            self.lbl_mode_info.configure(
                text=f"Server: {api_client.base_url}",
                fg=TEXT_MUTED
            )

    def _activate_offline_mode(self):
        from desktop.config import SQLITE_DB_PATH
        if not os.path.exists(SQLITE_DB_PATH):
            messagebox.showerror(
                "Database Offline Tidak Ditemukan",
                f"File database lokal '{SQLITE_DB_PATH}' belum ada.\n"
                "Aplikasi harus pernah tersinkronisasi minimal satu kali ke Server saat online.",
                parent=self
            )
            self.mode_var.set("online")
            return

        from desktop.local_server import ensure_local_offline_server, get_offline_server_url
        self._start_loading_animation(custom_msg="Menyiapkan Server Lokal")

        def _bg():
            return ensure_local_offline_server()

        def _done(ok):
            self._stop_loading_animation()
            if ok:
                api_client.switch_to_offline_mode(get_offline_server_url())
                self.lbl_mode_info.configure(
                    text="⚠️ Mode: Basis Data Lokal Offline (tokoku.db)",
                    fg=COLOR_WARNING
                )
            else:
                messagebox.showerror(
                    "Gagal Memulai Server Lokal",
                    "Tidak dapat menginisialisasi server lokal SQLite.\nSilakan periksa izin sistem atau restart aplikasi.",
                    parent=self
                )
                self.mode_var.set("online")

        def _on_error(exc):
            if not self.winfo_exists():
                return
            self._stop_loading_animation()
            self.mode_var.set("online")
            messagebox.showerror(
                "Gagal Mode Offline",
                f"Terjadi kesalahan saat menginisialisasi server lokal SQLite:\n{exc}",
                parent=self,
            )

        run_in_background(_bg, on_done=_done, on_error=_on_error, root=self)

    def _start_loading_animation(self, custom_msg=None):
        self._custom_loading_msg = custom_msg
        self.is_logging_in = True
        self.btn_login.configure(state="disabled")
        self.btn_cancel.configure(state="disabled")
        self.ent_username.configure(state="disabled")
        self.ent_password.configure(state="disabled")

        # Show & start progressbar & status label above btn_box
        self.lbl_loading_status.pack(fill="x", pady=(SP_0, SP_4), before=self.btn_box)
        self.prog_bar.pack(fill="x", pady=(SP_0, SP_8), before=self.btn_box)
        self.prog_bar.start(10)

        # Start text dot animation
        self._anim_step = 0
        self._update_anim_text()

    def _update_anim_text(self):
        if not self.is_logging_in or not self.winfo_exists():
            return
        dots = "." * ((self._anim_step % 4) + 1)
        btn_txt = getattr(self, "_custom_loading_msg", None) or "Memverifikasi Akun"
        lbl_txt = getattr(self, "_custom_loading_msg", None) or "Menghubungkan ke server sistem"
        self.btn_login.configure(text=f"{btn_txt}{dots}")
        self.lbl_loading_status.configure(text=f"{lbl_txt}{dots}")
        self._anim_step += 1
        self._anim_timer = self.after(300, self._update_anim_text)

    def _stop_loading_animation(self):
        self.is_logging_in = False
        if self._anim_timer:
            self.after_cancel(self._anim_timer)
            self._anim_timer = None

        if self.winfo_exists():
            self.prog_bar.stop()
            self.prog_bar.pack_forget()
            self.lbl_loading_status.configure(text="")
            self.lbl_loading_status.pack_forget()
            self.btn_login.configure(
                state="normal", text="Masuk ke Sistem [Enter]"
            )
            self.btn_cancel.configure(state="normal")
            self.ent_username.configure(state="normal")
            self.ent_password.configure(state="normal")

    def _do_login(self):
        if self.is_logging_in:
            return  # Prevent multiple clicks

        username = self.ent_username.get().strip()
        password = self.ent_password.get()

        if not username or not password:
            messagebox.showwarning("Peringatan", "Username dan kata sandi wajib diisi!", parent=self)
            return

        self._start_loading_animation()

        def _task():
            # Run login API call in background thread; retry lokal jika MySQL baru dinyalakan
            try:
                return api_client.login(username, password)
            except APIError as err:
                is_local_online = (
                    not getattr(api_client, "is_offline_mode", False)
                    and ("localhost" in api_client.base_url or "127.0.0.1" in api_client.base_url)
                )
                if getattr(err, "status_code", None) in (503, 504) and is_local_online:
                    from desktop.local_server import has_background_server_attempted, ensure_local_online_server
                    if has_background_server_attempted() and ensure_local_online_server(api_client.base_url):
                        return api_client.login(username, password)
                if getattr(err, "status_code", None) == 404 and is_local_online:
                    from urllib.parse import urlparse
                    from desktop.local_server import probe_local_port_status, record_port_conflict
                    if probe_local_port_status(api_client.base_url) == "foreign_http":
                        port = urlparse(api_client.base_url).port or 8000
                        conflict = record_port_conflict(port, api_client.base_url)
                        err._port_conflict_msg = conflict["message"]
                raise

        def _on_done(res):
            if not self.winfo_exists():
                return
            self._stop_loading_animation()
            user_data = res.get("user") if isinstance(res, dict) else res
            try:
                self.on_success(user_data)
            finally:
                if self.winfo_exists():
                    self.destroy()

        def _on_err(err):
            if not self.winfo_exists():
                return
            self._stop_loading_animation()
            conflict_msg = getattr(err, "_port_conflict_msg", None)
            if conflict_msg:
                messagebox.showerror("Port Server Bentrok", conflict_msg, parent=self)
                self.ent_password.delete(0, "end")
                self.ent_password.focus_set()
                return
            err_str = str(err)
            if "Tidak dapat terhubung ke Server" in err_str or "10061" in err_str or "Connection" in err_str or "Timeout" in err_str:
                from desktop.config import SQLITE_DB_PATH
                if os.path.exists(SQLITE_DB_PATH) and not getattr(api_client, "is_offline_mode", False):
                    msg = (
                        f"Tidak dapat terhubung ke Server Backend TOKOKU ({api_client.base_url}).\n\n"
                        "Apakah Anda ingin beralih ke Mode Kasir Offline (SQLite Lokal)?\n\n"
                        "• Kasir tetap dapat login dan melakukan transaksi penjualan.\n"
                        "• Data transaksi tersimpan aman di database lokal komputer ini.\n"
                        "• Transaksi dapat disinkronkan kembali saat server pusat menyala."
                    )
                    if messagebox.askyesno("Server Offline — Beralih ke Mode Lokal?", msg, icon="warning", parent=self):
                        self.mode_var.set("offline")
                        self._activate_offline_mode()
                        self.ent_password.delete(0, "end")
                        self.ent_password.focus_set()
                        return
                from desktop.local_server import get_last_server_error
                srv_err = get_last_server_error() or ""
                db_hint = ""
                if "FATAL DATABASE CONNECTION" in srv_err:
                    db_hint = f"\nPenyebab terdeteksi:\n{srv_err.splitlines()[0]}\n"
                msg = (
                    "Tidak dapat terhubung ke Server Backend TOKOKU:\n"
                    f"{db_hint}\n"
                    "• Pastikan database MySQL aktif (sudah di-Start di Laragon/XAMPP).\n"
                    "• Jika aplikasi baru dibuka, tunggu 5-10 detik lalu coba lagi.\n"
                    "• Jika ini komputer Kasir Client terpisah, pastikan IP Server di Pengaturan Stasiun sudah benar.\n\n"
                    "Apakah Anda ingin membuka Pengaturan Database MySQL sekarang untuk memeriksa koneksi?"
                )
                if messagebox.askyesno("Server Belum Siap / Offline", msg, icon="warning", parent=self):
                    from desktop.views.database_config_dialog import DatabaseConfigDialog
                    DatabaseConfigDialog(self)
            else:
                messagebox.showerror("Gagal Masuk", f"Autentikasi Gagal:\n{err}", parent=self)
            self.ent_password.delete(0, "end")
            self.ent_password.focus_set()

        run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)
