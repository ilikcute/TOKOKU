import tkinter as tk
from tkinter import ttk, messagebox
from datetime import datetime

from desktop.styles import (
    BG_INPUT_FIELD,
    BG_INPUT_MUTED,
    BG_MODAL_CANVAS,
    BG_MODAL_CARD,
    BG_MODAL_HEADER,
    BG_SIDEBAR_HOVER,
    BORDER_DEFAULT,
    BORDER_FOCUS,
    COLOR_PRIMARY,
    COLOR_RED,
    POSNET_YELLOW,
    EMOJI_SUPPORTED,
    FONT_NAME,
    TEXT_MUTED,
    TEXT_ON_DARK,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
    TEXT_TEAL_LIGHT,
    center_window,
    scale_dpi,
    set_window_icon,
)
from desktop.design_system import (
    FONT_LABEL, FONT_BODY, FONT_MICRO
)
from desktop.spacing import (
    SP_0,
    SP_10,
    SP_12,
    SP_16,
    SP_2,
    SP_20,
    SP_4,
    SP_6,
)
from desktop.views.button_helper import create_btn_primary, create_btn_outline
from desktop.api_client import api_client, run_in_background

class StandbyDialog(tk.Toplevel):
    """
    Dialog Mode Siaga / Idle Terminal Lock Screen
    Terinspirasi dari modul FrmSiaga / FrmSiagaON POSMain.exe.
    
    Mengunci terminal kasir saat ditinggalkan tanpa aktivitas (idle timeout)
    atau ditekan shortcut Ctrl+L secara manual.
    Seluruh isi keranjang belanja dan status transaksi kasir tetap utuh tersimpan.
    Dapat dibuka kembali menggunakan password kasir aktif atau kredensial supervisor.
    """
    def __init__(self, parent, current_user, active_shift=None, on_unlock=None, on_logout=None):
        super().__init__(parent)
        self.title("Mode Siaga (Standby) - TOKOKU POS")
        self.geometry(f"{scale_dpi(480)}x{scale_dpi(480)}")
        self.resizable(False, False)
        self.configure(bg=BG_MODAL_CANVAS)
        self.transient(parent)
        try:
            self.grab_set()
        except Exception:
            pass

        self.current_user = current_user or {}
        self.active_shift = active_shift or {}
        self.on_unlock = on_unlock
        self.on_logout = on_logout
        self.is_verifying = False

        # Inisialisasi atribut widget secara defensif untuk mencegah AttributeError pada callback
        self.lbl_status = None
        self.ent_username = None
        self.ent_password = None
        self.btn_unlock = None
        self.btn_logout = None
        self.prog_bar = None

        set_window_icon(self)

        self._build_ui()

        # Prevent closing via Alt+F4 or window X button without auth
        self.protocol("WM_DELETE_WINDOW", self._on_close_attempt)

        center_window(self, 480, 480, parent)

    def _on_close_attempt(self):
        # Do not allow closing without unlocking or logging out
        if hasattr(self, "lbl_status") and self.lbl_status and self.lbl_status.winfo_exists():
            self.lbl_status.configure(
                text="Masukkan kata sandi atau klik Logout untuk keluar.",
                fg=COLOR_RED
            )

    def _build_ui(self):
        # 1. Header (Emerald Teal Unified Header with Lock Icon)
        header = tk.Frame(self, bg=BG_MODAL_HEADER, height=scale_dpi(74), padx=SP_16, pady=SP_12)
        header.pack(fill="x", side="top")

        icon_text = "🔒" if EMOJI_SUPPORTED else "[*]"
        lbl_icon = tk.Label(
            header, text=icon_text, font=("Segoe UI Emoji", 20) if EMOJI_SUPPORTED else (FONT_NAME, 12, "bold"),
            bg=BG_SIDEBAR_HOVER, fg=POSNET_YELLOW, width=3, height=1, relief="flat"
        )
        lbl_icon.pack(side="left", padx=(SP_0, SP_12))

        title_box = tk.Frame(header, bg=BG_MODAL_HEADER)
        title_box.pack(side="left", fill="y")

        tk.Label(
            title_box, text="TERMINAL DALAM MODE SIAGA",
            font=(FONT_NAME, 11, "bold"), fg=TEXT_ON_DARK, bg=BG_MODAL_HEADER
        ).pack(anchor="w")

        tk.Label(
            title_box, text="Layar dikunci otomatis demi keamanan transaksi kasir",
            font=(FONT_NAME, 8), fg=TEXT_TEAL_LIGHT, bg=BG_MODAL_HEADER
        ).pack(anchor="w", pady=(SP_2, SP_0))

        # 2. Main Card
        card = tk.Frame(self, bg=BG_MODAL_CARD, padx=SP_20, pady=SP_16, relief="solid", bd=1, highlightbackground=BORDER_DEFAULT)
        card.pack(fill="both", expand=True, padx=SP_16, pady=SP_12)

        # Cashier Info Box
        info_box = tk.Frame(card, bg=BG_INPUT_MUTED, padx=SP_12, pady=SP_10, highlightbackground=BORDER_DEFAULT, highlightthickness=1)
        info_box.pack(fill="x", pady=(SP_0, SP_12))

        c_name = self.current_user.get("full_name") or self.current_user.get("username") or "Kasir"
        c_role = self.current_user.get("role") or "Cashier"
        s_num = self.active_shift.get("shift_number") or "-"

        tk.Label(
            info_box, text=f"Kasir Aktif: {c_name} ({c_role})",
            font=(FONT_NAME, 9, "bold"), fg=TEXT_PRIMARY, bg=BG_INPUT_MUTED
        ).pack(anchor="w")

        time_now = datetime.now().strftime("%H:%M:%S WIB")
        tk.Label(
            info_box, text=f"Waktu Terkunci: {time_now} | Sesi Shift: #{s_num}",
            font=(FONT_NAME, 8), fg=TEXT_MUTED, bg=BG_INPUT_MUTED
        ).pack(anchor="w", pady=(SP_2, SP_0))

        tk.Label(
            card, text="Username (kasir aktif atau Supervisor/Admin):",
            font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_MODAL_CARD
        ).pack(anchor="w", pady=(SP_4, SP_2))

        self.ent_username = tk.Entry(
            card, font=FONT_BODY, bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY,
            relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS
        )
        self.ent_username.pack(fill="x", ipady=4, pady=(SP_2, SP_6))
        self.ent_username.insert(0, self.current_user.get("username", ""))
        self.ent_username.bind("<Return>", lambda e: self.ent_password.focus_set())

        tk.Label(
            card, text="Kata Sandi / PIN Otorisasi:",
            font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_MODAL_CARD
        ).pack(anchor="w", pady=(SP_4, SP_2))

        self.ent_password = tk.Entry(
            card, font=FONT_BODY, bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, show="*",
            relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS
        )
        self.ent_password.pack(fill="x", ipady=4, pady=(SP_2, SP_6))

        # Status Label with auto-wrapping to prevent clipping
        self.lbl_status = tk.Label(
            card, text="Ketik kata sandi Anda untuk melanjutkan transaksi.",
            font=FONT_MICRO, fg=TEXT_MUTED, bg=BG_MODAL_CARD,
            wraplength=scale_dpi(380), justify="center"
        )
        self.lbl_status.pack(fill="x", pady=(SP_0, SP_6))

        # Progress bar
        self.prog_bar = ttk.Progressbar(card, mode="indeterminate")

        # Action Buttons
        btn_box = tk.Frame(card, bg=BG_MODAL_CARD)
        btn_box.pack(fill="x", side="bottom")

        self.btn_logout = create_btn_outline(
            btn_box, text="Ganti Kasir / Logout", size="md", command=self._do_logout_click
        )
        self.btn_logout.pack(side="left", fill="x", expand=True, padx=(SP_0, SP_6))

        self.btn_unlock = create_btn_primary(
            btn_box, text="Buka Kunci [Enter]", size="md", command=self._do_unlock
        )
        self.btn_unlock.pack(side="right", fill="x", expand=True, padx=(SP_6, SP_0))

        # Bindings
        if getattr(self, "ent_password", None):
            self.ent_password.bind("<Return>", lambda e: self._do_unlock())
        self.after(60, lambda: self.ent_password.focus_set() if self.winfo_exists() and self.ent_password else None)

    def _do_logout_click(self):
        if messagebox.askyesno(
            "Konfirmasi Logout",
            "Apakah Anda yakin ingin logout dari sesi kasir saat ini?\n"
            "Pastikan tidak ada transaksi tertunda yang belum tersimpan.",
            parent=self
        ):
            self.destroy()
            if callable(self.on_logout):
                self.on_logout()

    def _do_unlock(self):
        if self.is_verifying:
            return

        password = self.ent_password.get() if self.ent_password else ""
        username = self.ent_username.get().strip() if self.ent_username else ""
        if not username or not password:
            if self.lbl_status and self.lbl_status.winfo_exists():
                self.lbl_status.configure(text="Username dan kata sandi tidak boleh kosong!", fg=COLOR_RED)
            return

        self.is_verifying = True
        if self.lbl_status and self.lbl_status.winfo_exists():
            self.lbl_status.configure(text="Memverifikasi kata sandi...", fg=COLOR_PRIMARY)
        if self.btn_unlock and self.btn_unlock.winfo_exists():
            self.btn_unlock.configure(state="disabled")
        if self.btn_logout and self.btn_logout.winfo_exists():
            self.btn_logout.configure(state="disabled")
        if self.ent_username and self.ent_username.winfo_exists():
            self.ent_username.configure(state="disabled")
        if self.ent_password and self.ent_password.winfo_exists():
            self.ent_password.configure(state="disabled")
        if self.prog_bar and self.btn_unlock and self.btn_unlock.master:
            self.prog_bar.pack(fill="x", pady=(SP_0, SP_6), before=self.btn_unlock.master)
            self.prog_bar.start(10)

        current_username = str(self.current_user.get("username", "")).strip().lower()

        def _task():
            # Akun sendiri diverifikasi tanpa syarat role; akun lain lewat otorisasi supervisor.
            if username.lower() == current_username:
                return api_client.verify_self(password=password)
            return api_client.verify_supervisor(username=username, password=password)

        def _on_done(res):
            if not self.winfo_exists():
                return
            if self.prog_bar:
                self.prog_bar.stop()
            self.destroy()
            if callable(self.on_unlock):
                self.on_unlock()

        def _on_err(err):
            if not self.winfo_exists():
                return
            self.is_verifying = False
            if self.prog_bar:
                self.prog_bar.stop()
                self.prog_bar.pack_forget()
            if self.btn_unlock and self.btn_unlock.winfo_exists():
                self.btn_unlock.configure(state="normal")
            if self.btn_logout and self.btn_logout.winfo_exists():
                self.btn_logout.configure(state="normal")
            if self.ent_username and self.ent_username.winfo_exists():
                self.ent_username.configure(state="normal")
            if self.ent_password and self.ent_password.winfo_exists():
                self.ent_password.configure(state="normal")
                self.ent_password.delete(0, "end")
                self.ent_password.focus_set()
            if self.lbl_status and self.lbl_status.winfo_exists():
                self.lbl_status.configure(text=str(err) or "Verifikasi gagal. Coba lagi.", fg=COLOR_RED)

        run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)
