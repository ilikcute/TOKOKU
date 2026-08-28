import tkinter as tk
from tkinter import ttk, messagebox
import threading
import time

from desktop.styles import (
    BG_MAIN_CANVAS, BG_SIDEBAR_TEAL, BG_SIDEBAR_HOVER, BG_SIDEBAR_ACTIVE,
    BG_HEADER_WHITE, BG_SURFACE_CARD, BG_INPUT_FIELD, BG_INPUT_MUTED,
    BG_MODAL_CANVAS, BG_MODAL_HEADER, BG_MODAL_CARD, COLOR_PRIMARY,
    TEXT_PRIMARY, TEXT_SECONDARY, TEXT_MUTED, TEXT_PLACEHOLDER, TEXT_ON_DARK,
    BORDER_DEFAULT, BORDER_FOCUS,
    COLOR_BLUE, COLOR_GREEN, COLOR_YELLOW, COLOR_RED,
    FONT_NAME, FONT_MONO_NAME, FONT_TITLE, FONT_SUBTITLE, FONT_BOLD, FONT_REGULAR, FONT_SMALL, FONT_MONO,
    set_window_icon, center_window
)
from desktop.api_client import api_client, run_in_background

class LoginDialog(tk.Toplevel):
    """
    Dialog Login Kasir / Staff Toko
    Dilengkapi Proteksi Multi-Click, Animasi Indeterminate Progressbar, & Thread Asinkron
    """
    def __init__(self, parent, on_success_callback):
        super().__init__(parent)
        self.title("Masuk Sistem - TOKOKU POS & Inventory")
        self.geometry("450x480")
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
        center_window(self, 450, 480, parent)

    def _build_ui(self):
        # 1. Header (Deep Emerald Teal Header with Cart Icon)
        header = tk.Frame(self, bg=BG_MODAL_HEADER, height=75, padx=20, pady=12)
        header.pack(fill="x", side="top")

        lbl_icon = tk.Label(
            header, text="🛒", font=(FONT_NAME, 20),
            bg="#115e59", fg="#ffffff", width=2, height=1, relief="flat"
        )
        lbl_icon.pack(side="left", padx=(0, 14))

        title_box = tk.Frame(header, bg=BG_MODAL_HEADER)
        title_box.pack(side="left", fill="y")

        tk.Label(
            title_box, text="TOKOKU POS & INVENTORY",
            font=(FONT_NAME, 13, "bold"), fg="#ffffff", bg=BG_MODAL_HEADER
        ).pack(anchor="w")

        tk.Label(
            title_box, text="Silakan masuk menggunakan akun kasir / staf Anda",
            font=(FONT_NAME, 9), fg="#ccfbf1", bg=BG_MODAL_HEADER
        ).pack(anchor="w")

        # 2. Main Form Card (White Card Container)
        form_card = tk.Frame(self, bg=BG_MODAL_CARD, padx=24, pady=20, relief="solid", bd=1, highlightbackground=BORDER_DEFAULT)
        form_card.pack(fill="both", expand=True, padx=20, pady=16)

        # Username Field
        tk.Label(
            form_card, text="Username Kasir / Pengguna *:",
            font=(FONT_NAME, 10, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD
        ).pack(anchor="w", pady=(4, 4))

        self.ent_username = tk.Entry(
            form_card, font=(FONT_NAME, 11), bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY,
            relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_DEFAULT
        )
        self.ent_username.pack(fill="x", pady=(0, 14), ipady=5)

        # Password Field
        tk.Label(
            form_card, text="Kata Sandi / PIN *:",
            font=(FONT_NAME, 10, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD
        ).pack(anchor="w", pady=(0, 4))

        pwd_frame = tk.Frame(form_card, bg=BG_SURFACE_CARD)
        pwd_frame.pack(fill="x", pady=(0, 6))

        self.ent_password = tk.Entry(
            pwd_frame, font=(FONT_NAME, 11), bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY,
            relief="solid", bd=1, show="•", highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_DEFAULT
        )
        self.ent_password.pack(fill="x", side="left", expand=True, ipady=5)

        # Toggle Show Password
        self.var_show_pwd = tk.BooleanVar(value=False)
        chk_pwd = tk.Checkbutton(
            form_card, text="Lihat Kata Sandi", variable=self.var_show_pwd,
            font=(FONT_NAME, 8), fg=TEXT_MUTED, bg=BG_SURFACE_CARD,
            activebackground=BG_SURFACE_CARD, command=self._toggle_password_visibility
        )
        chk_pwd.pack(anchor="w", pady=(0, 6))

        # Form Legend
        tk.Label(form_card, text="* Wajib diisi", font=(FONT_NAME, 8), fg=TEXT_MUTED, bg=BG_SURFACE_CARD).pack(anchor="w", pady=(0, 8))

        # Animated Progress Bar (Hidden by default)
        self.prog_bar = ttk.Progressbar(form_card, mode="indeterminate", length=200)

        # Status / Loading Text Label
        self.lbl_loading_status = tk.Label(
            form_card, text="", font=(FONT_NAME, 9, "bold"),
            fg=BORDER_FOCUS, bg=BG_SURFACE_CARD
        )
        self.lbl_loading_status.pack(fill="x", pady=(0, 4))

        # Submit Login Button
        self.btn_login = tk.Button(
            form_card, text="MASUK KE SISTEM ->", font=(FONT_NAME, 11, "bold"),
            bg=COLOR_PRIMARY, fg="#ffffff", activebackground="#115e59", activeforeground="#ffffff",
            relief="flat", cursor="hand2", pady=8, command=self._do_login
        )
        self.btn_login.pack(fill="x", pady=(0, 8))

        # Keyboard Bindings
        self.bind("<Return>", lambda e: self._do_login())
        self.after(50, lambda: self.ent_username.focus_set() if self.winfo_exists() else None)

    def _toggle_password_visibility(self):
        if self.var_show_pwd.get():
            self.ent_password.configure(show="")
        else:
            self.ent_password.configure(show="*")

    def _start_loading_animation(self):
        self.is_logging_in = True
        self.btn_login.configure(state="disabled", bg="#94a3b8", cursor="watch")
        self.ent_username.configure(state="disabled")
        self.ent_password.configure(state="disabled")

        # Show & start progressbar
        self.prog_bar.pack(fill="x", pady=(0, 8), before=self.btn_login)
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
            self.btn_login.configure(
                state="normal", text="MASUK KE SISTEM ->",
                bg=COLOR_PRIMARY, cursor="hand2"
            )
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
            self.on_success(user_data)
            self.destroy()

        def _on_err(err):
            if not self.winfo_exists():
                return
            self._stop_loading_animation()
            messagebox.showerror("Gagal Masuk", f"Autentikasi Gagal:\n{err}", parent=self)
            self.ent_password.delete(0, "end")
            self.ent_password.focus_set()

        run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)
