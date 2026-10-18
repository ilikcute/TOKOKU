import tkinter as tk
from tkinter import ttk, messagebox
import threading
import time

from desktop.styles import (
    BG_HEADER_WHITE,
    BG_INPUT_FIELD,
    BG_INPUT_MUTED,
    BG_MAIN_CANVAS,
    BG_MODAL_CANVAS,
    BG_MODAL_CARD,
    BG_MODAL_HEADER,
    BG_SIDEBAR_ACTIVE,
    BG_SIDEBAR_HOVER,
    BG_SIDEBAR_TEAL,
    BG_SURFACE_CARD,
    BORDER_DEFAULT,
    BORDER_FOCUS,
    COLOR_BLUE,
    COLOR_CYAN,
    COLOR_GREEN,
    COLOR_PRIMARY,
    COLOR_RED,
    COLOR_YELLOW,
    TEXT_TEAL_LIGHT,
    FONT_BOLD,
    FONT_MONO,
    FONT_MONO_NAME,
    FONT_NAME,
    FONT_REGULAR,
    FONT_SMALL,
    FONT_SUBTITLE,
    FONT_TITLE,
    TEXT_MUTED,
    TEXT_ON_DARK,
    TEXT_PLACEHOLDER,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
    attach_focus_lifecycle,
    center_window,
    set_window_icon,
)
from desktop.design_system import FONT_CAPTION, FONT_EMPHASIS, FONT_LABEL, FONT_MICRO, FONT_SECTION
from desktop.spacing import SP_0, SP_12, SP_16, SP_20, SP_24, SP_4, SP_6, SP_8
from desktop.views.button_helper import create_btn_primary, create_btn_outline
from desktop.api_client import api_client, run_in_background

class LoginDialog(tk.Toplevel):
    """
    Dialog Login Kasir / Staff Toko
    Dilengkapi Proteksi Multi-Click, Animasi Indeterminate Progressbar, & Thread Asinkron
    """
    def __init__(self, parent, on_success_callback):
        super().__init__(parent)
        self.title("Masuk Sistem - TOKOKU POS & Inventory")
        self.geometry("500x540")
        self.resizable(False, False)
        self.configure(bg=BG_MODAL_CANVAS)
        self.transient(parent)
        self.grab_set()

        set_window_icon(self)

        self.on_success = on_success_callback
        self.is_logging_in = False
        self._anim_timer = None
        self._anim_step = 0

        self._build_ui()
        center_window(self, 500, 540, parent)

    def _build_ui(self):
        # 1. Header (Deep Emerald Teal Header with Cart Icon)
        header = tk.Frame(self, bg=BG_MODAL_HEADER, padx=SP_20, pady=SP_12)
        header.pack(fill="x", side="top")

        lbl_icon = tk.Label(
            header, text="", font=("Segoe UI Emoji", 20),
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
            form_card, font=(FONT_NAME, 11), bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY,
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
            pwd_frame, font=(FONT_NAME, 11), bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY,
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
        self.bind("<Escape>", lambda e: self._do_cancel())
        self.after(50, lambda: self.ent_username.focus_set() if self.winfo_exists() else None)

    def _do_cancel(self):
        if not self.is_logging_in and self.winfo_exists():
            self.destroy()

    def _toggle_password_visibility(self):
        if self.var_show_pwd.get():
            self.ent_password.configure(show="")
        else:
            self.ent_password.configure(show="•")

    def _start_loading_animation(self):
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
        self.btn_login.configure(text=f"Memverifikasi Akun{dots}")
        self.lbl_loading_status.configure(text=f"Menghubungkan ke server sistem{dots}")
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
            # Run login API call in background thread
            return api_client.login(username, password)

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
            err_str = str(err)
            if "Tidak dapat terhubung ke Server" in err_str or "10061" in err_str or "Connection" in err_str:
                msg = (
                    "Tidak dapat terhubung ke Server Backend TOKOKU:\n\n"
                    "• Jika aplikasi baru dibuka, server backend sedang memuat migrasi data. Silakan tunggu 5-10 detik lalu tekan tombol Masuk lagi.\n"
                    "• Pastikan database MySQL aktif (sudah di-Start di Laragon/XAMPP).\n"
                    "• Di komputer server utama, Anda juga dapat menjalankan 'START_SERVER.bat'.\n"
                    "• Jika ini komputer Kasir Client terpisah, pastikan IP Komputer Server di Pengaturan Stasiun sudah benar."
                )
                messagebox.showerror("Server Belum Siap / Offline", msg, parent=self)
            else:
                messagebox.showerror("Gagal Masuk", f"Autentikasi Gagal:\n{err}", parent=self)
            self.ent_password.delete(0, "end")
            self.ent_password.focus_set()

        run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)
