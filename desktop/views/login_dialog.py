import os
import tkinter as tk
from tkinter import ttk, messagebox

from desktop.styles import (
    safe_after,
    BG_INPUT_FIELD,
    BG_MODAL_CANVAS,
    BG_SURFACE_CARD,
    BG_WARNING,
    BORDER_CONTROL,
    BORDER_ERROR,
    BORDER_FOCUS,
    FONT_REGULAR,
    FONT_SMALL,
    TEXT_ERROR,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
    TEXT_WARNING,
    center_window,
    clamp_window_geometry,
    scale_dpi,
    set_window_icon,
)
from desktop.design_system import FONT_CAPTION, FONT_LABEL, FONT_SECTION
from desktop.spacing import SP_0, SP_4, SP_8, SP_12, SP_16, SP_24
from desktop.views.button_helper import create_btn_primary
from desktop.views.modal_helper import attach_toplevel_close_restore
from desktop.api_client import api_client, run_in_background, APIError


class LoginDialog(tk.Toplevel):
    """
    Dialog Login Kasir / Staff Toko
    Dilengkapi Proteksi Multi-Click, Indeterminate Progressbar, & Thread Asinkron
    """
    def __init__(self, parent, on_success_callback):
        super().__init__(parent)
        self.title("Masuk Sistem - TOKOKU POS & Inventory")
        _lw, _lh = clamp_window_geometry(self, 420, 440, apply_scale=True)
        self.geometry(f"{_lw}x{_lh}")
        self.resizable(False, False)
        self.configure(bg=BG_MODAL_CANVAS)
        self.on_success = on_success_callback
        self.is_logging_in = False
        self._close_modal = attach_toplevel_close_restore(
            self, parent, grab=True, can_close=lambda: not self.is_logging_in
        )

        set_window_icon(self)

        self._build_ui()
        center_window(self, _lw, _lh, parent)

    def _bind_input_focus(self, entry_widget):
        def _on_in(_e):
            if getattr(entry_widget, "_is_error", False):
                entry_widget.configure(highlightthickness=2, highlightbackground=BORDER_ERROR, highlightcolor=BORDER_ERROR)
            else:
                entry_widget.configure(highlightthickness=2, highlightbackground=BORDER_FOCUS, highlightcolor=BORDER_FOCUS)

        def _on_out(_e):
            if getattr(entry_widget, "_is_error", False):
                entry_widget.configure(highlightthickness=2, highlightbackground=BORDER_ERROR, highlightcolor=BORDER_ERROR)
            else:
                entry_widget.configure(highlightthickness=1, highlightbackground=BORDER_CONTROL, highlightcolor=BORDER_FOCUS)

        entry_widget.bind("<FocusIn>", _on_in, add="+")
        entry_widget.bind("<FocusOut>", _on_out, add="+")

    def _set_input_error(self, entry_widget, is_err: bool):
        entry_widget._is_error = is_err
        if is_err:
            entry_widget.configure(highlightthickness=2, highlightbackground=BORDER_ERROR, highlightcolor=BORDER_ERROR)
        else:
            is_focused = self.focus_get() is entry_widget
            entry_widget.configure(
                highlightthickness=2 if is_focused else 1,
                highlightbackground=BORDER_FOCUS if is_focused else BORDER_CONTROL,
                highlightcolor=BORDER_FOCUS,
            )

    def _set_error(self, msg: str = "", *, user_err: bool = False, pwd_err: bool = False):
        self._set_input_error(self.ent_username, user_err)
        self._set_input_error(self.ent_password, pwd_err)
        if msg:
            self.lbl_error.configure(text=msg)
            if not self.lbl_error.winfo_manager():
                self.lbl_error.pack(fill="x", pady=(SP_0, SP_8), before=self.btn_box)
        else:
            self.lbl_error.configure(text="")
            if self.lbl_error.winfo_manager():
                self.lbl_error.pack_forget()

    def _sync_mode_info_style(self, is_offline: bool):
        if is_offline:
            self.lbl_mode_info.configure(
                text="[!] Mode Offline Lokal (tokoku.db)",
                fg=TEXT_WARNING,
                bg=BG_WARNING,
                padx=SP_8,
                pady=SP_4,
            )
            if not self.lbl_mode_info.winfo_manager():
                self.lbl_mode_info.pack(fill="x", pady=(SP_4, SP_8), before=self.btn_box)
        else:
            self.lbl_mode_info.configure(text="")
            if self.lbl_mode_info.winfo_manager():
                self.lbl_mode_info.pack_forget()

    def _build_ui(self):
        # Kontainer frameless tanpa pita header biru maupun bingkai card
        form_card = tk.Frame(
            self, bg=BG_MODAL_CANVAS, padx=SP_24, pady=SP_24,
            relief="flat", bd=0, highlightthickness=0
        )
        form_card.pack(fill="both", expand=True)

        tk.Label(
            form_card, text="Masuk — TOKOKU POS",
            font=FONT_SECTION, fg=TEXT_PRIMARY, bg=BG_MODAL_CANVAS, anchor="w"
        ).pack(anchor="w", pady=(SP_0, SP_16))

        # Username Field (tinggi tetap 48px)
        tk.Label(
            form_card, text="Username",
            font=FONT_LABEL, fg=TEXT_PRIMARY, bg=BG_MODAL_CANVAS, anchor="w"
        ).pack(anchor="w", pady=(SP_0, SP_4))

        user_wrap = tk.Frame(form_card, height=scale_dpi(48), bg=BG_MODAL_CANVAS)
        user_wrap.pack_propagate(False)
        user_wrap.pack(fill="x", pady=(SP_0, SP_12))
        self.ent_username = tk.Entry(
            user_wrap, font=FONT_REGULAR, bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY,
            relief="flat", bd=0, highlightthickness=1,
            highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_CONTROL
        )
        self.ent_username.pack(fill="both", expand=True)
        self._bind_input_focus(self.ent_username)

        # Password Field (tinggi tetap 48px)
        tk.Label(
            form_card, text="Kata Sandi / PIN",
            font=FONT_LABEL, fg=TEXT_PRIMARY, bg=BG_MODAL_CANVAS, anchor="w"
        ).pack(anchor="w", pady=(SP_0, SP_4))

        pwd_wrap = tk.Frame(form_card, height=scale_dpi(48), bg=BG_MODAL_CANVAS)
        pwd_wrap.pack_propagate(False)
        pwd_wrap.pack(fill="x", pady=(SP_0, SP_8))
        self.ent_password = tk.Entry(
            pwd_wrap, font=FONT_REGULAR, bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY,
            relief="flat", bd=0, show="•", highlightthickness=1,
            highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_CONTROL
        )
        self.ent_password.pack(fill="both", expand=True)
        self._bind_input_focus(self.ent_password)

        # Clear inline error when typing
        self.ent_username.bind("<KeyRelease>", lambda e: self._set_error() if getattr(e, "keysym", "") not in ("Return", "Tab") else None, add="+")
        self.ent_password.bind("<KeyRelease>", lambda e: self._set_error() if getattr(e, "keysym", "") not in ("Return", "Tab") else None, add="+")

        # Show password checkbox (ttk agar status awal pasti kosong di Windows Tk)
        chk_style = ttk.Style(self)
        chk_style.configure(
            "Login.TCheckbutton",
            background=BG_MODAL_CANVAS,
            foreground=TEXT_SECONDARY,
            font=FONT_SMALL,
        )
        chk_style.map("Login.TCheckbutton", background=[("active", BG_MODAL_CANVAS)])
        self.var_show_pwd = tk.BooleanVar(master=self, value=False)
        self.chk_pwd = ttk.Checkbutton(
            form_card, text="Lihat Kata Sandi", style="Login.TCheckbutton",
            variable=self.var_show_pwd, onvalue=True, offvalue=False,
            command=self._toggle_password_visibility, cursor="hand2"
        )
        self.chk_pwd.state(["!alternate", "!selected"])
        self.chk_pwd.pack(anchor="w", pady=(SP_0, SP_12))

        # Mode Koneksi Selector: Online (Server) vs Offline (SQLite)
        mode_box = tk.Frame(form_card, bg=BG_MODAL_CANVAS)
        mode_box.pack(fill="x", pady=(SP_0, SP_4))

        tk.Label(
            mode_box, text="Basis Data", font=FONT_SMALL,
            fg=TEXT_SECONDARY, bg=BG_MODAL_CANVAS
        ).pack(side="left", padx=(SP_0, SP_8))

        is_offline = bool(getattr(api_client, "is_offline_mode", False))
        self.mode_var = tk.StringVar(master=self, value="offline" if is_offline else "online")

        rb_online = tk.Radiobutton(
            mode_box, text="Online (Server)", value="online", variable=self.mode_var,
            font=FONT_SMALL, fg=TEXT_PRIMARY, bg=BG_MODAL_CANVAS,
            activebackground=BG_MODAL_CANVAS, selectcolor=BG_SURFACE_CARD,
            command=self._on_mode_toggled, cursor="hand2"
        )
        rb_online.pack(side="left", padx=(SP_0, SP_8))

        rb_offline = tk.Radiobutton(
            mode_box, text="Offline (SQLite Lokal)", value="offline", variable=self.mode_var,
            font=FONT_SMALL, fg=TEXT_PRIMARY, bg=BG_MODAL_CANVAS,
            activebackground=BG_MODAL_CANVAS, selectcolor=BG_SURFACE_CARD,
            command=self._on_mode_toggled, cursor="hand2"
        )
        rb_offline.pack(side="left")

        # Banner info mode Offline (disembunyikan saat mode Online)
        self.lbl_mode_info = tk.Label(
            form_card, text="", font=FONT_CAPTION, anchor="w", justify="left"
        )

        # Inline error label (hidden by default)
        self.lbl_error = tk.Label(
            form_card, text="", font=FONT_CAPTION,
            fg=TEXT_ERROR, bg=BG_MODAL_CANVAS, anchor="w", justify="left",
            wraplength=scale_dpi(360)
        )

        # Status / Loading Text Label (hidden by default)
        self.lbl_loading_status = tk.Label(
            form_card, text="", font=FONT_LABEL,
            fg=BORDER_FOCUS, bg=BG_MODAL_CANVAS, anchor="w"
        )

        # Animated Progress Bar (hidden by default)
        self.prog_bar = ttk.Progressbar(form_card, mode="indeterminate", length=200)

        # Action Button selebar form (Esc & X tetap menutup dialog)
        self.btn_box = tk.Frame(form_card, bg=BG_MODAL_CANVAS)
        self.btn_box.pack(fill="x", pady=(SP_16, SP_0))

        self.btn_login = create_btn_primary(
            self.btn_box, text="Masuk [Enter]", size="md",
            command=self._do_login
        )
        self.btn_login.pack(fill="x")

        self._sync_mode_info_style(is_offline)

        # Keyboard Bindings
        self.bind("<Return>", lambda e: self._do_login())
        safe_after(self, 50, lambda: self.ent_username.focus_set() if self.winfo_exists() else None)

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
            self._sync_mode_info_style(False)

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
        self._start_loading_animation(custom_msg="Menyiapkan server lokal...")

        def _bg():
            return ensure_local_offline_server()

        def _done(ok):
            self._stop_loading_animation()
            if ok:
                api_client.switch_to_offline_mode(get_offline_server_url())
                self._sync_mode_info_style(True)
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
        self.is_logging_in = True
        self._set_error()
        loading_txt = custom_msg or "Memverifikasi..."
        self.btn_login.set_loading(True, loading_txt)
        self.ent_username.configure(state="disabled")
        self.ent_password.configure(state="disabled")

        self.lbl_loading_status.configure(text=custom_msg or "Menghubungkan ke server...")
        self.lbl_loading_status.pack(fill="x", pady=(SP_0, SP_4), before=self.btn_box)
        self.prog_bar.pack(fill="x", pady=(SP_0, SP_8), before=self.btn_box)
        self.prog_bar.start(10)

    def _stop_loading_animation(self):
        self.is_logging_in = False
        if self.winfo_exists():
            self.prog_bar.stop()
            self.prog_bar.pack_forget()
            self.lbl_loading_status.configure(text="")
            self.lbl_loading_status.pack_forget()
            self.btn_login.set_loading(False)
            self.ent_username.configure(state="normal")
            self.ent_password.configure(state="normal")

    def _do_login(self):
        if self.is_logging_in:
            return  # Prevent multiple clicks

        username = self.ent_username.get().strip()
        password = self.ent_password.get()

        if not username and not password:
            self._set_error("Username dan kata sandi wajib diisi.", user_err=True, pwd_err=True)
            self.ent_username.focus_set()
            return
        if not username:
            self._set_error("Username wajib diisi.", user_err=True)
            self.ent_username.focus_set()
            return
        if not password:
            self._set_error("Kata sandi wajib diisi.", pwd_err=True)
            self.ent_password.focus_set()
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
                self._set_error("Username atau kata sandi salah. Periksa kembali dan coba lagi.", pwd_err=True)
            self.ent_password.delete(0, "end")
            self.ent_password.focus_set()

        run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)
