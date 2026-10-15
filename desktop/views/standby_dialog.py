import tkinter as tk
from tkinter import ttk, messagebox
from datetime import datetime

from desktop.styles import (
    BG_MODAL_CANVAS, BG_MODAL_CARD, BG_MODAL_HEADER,
    BG_SIDEBAR_TEAL, BG_SIDEBAR_HOVER, BG_INPUT_FIELD,
    BORDER_DEFAULT, BORDER_FOCUS, COLOR_PRIMARY, COLOR_RED, COLOR_YELLOW,
    TEXT_ON_DARK, TEXT_PRIMARY, TEXT_SECONDARY, TEXT_MUTED,
    FONT_NAME, FONT_TITLE, FONT_SUBTITLE, FONT_BOLD, FONT_REGULAR, FONT_SMALL,
    center_window, set_window_icon
)
from desktop.views.button_helper import create_btn_primary, create_btn_danger, create_btn_outline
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
        self.geometry("460x420")
        self.resizable(False, False)
        self.configure(bg=BG_MODAL_CANVAS)
        self.transient(parent)
        self.grab_set()

        # Prevent closing via Alt+F4 or window X button without auth
        self.protocol("WM_DELETE_WINDOW", self._on_close_attempt)

        set_window_icon(self)

        self.current_user = current_user or {}
        self.active_shift = active_shift or {}
        self.on_unlock = on_unlock
        self.on_logout = on_logout
        self.is_verifying = False

        self._build_ui()
        center_window(self, 460, 420, parent)

    def _on_close_attempt(self):
        # Do not allow closing without unlocking or logging out
        self.lbl_status.configure(text="Masukkan kata sandi atau klik Logout untuk keluar.")

    def _build_ui(self):
        # 1. Header (Deep Slate / Dark Teal with Lock Icon)
        header = tk.Frame(self, bg="#0f172a", height=80, padx=20, pady=14)
        header.pack(fill="x", side="top")

        lbl_icon = tk.Label(
            header, text="🔒", font=("Segoe UI Emoji", 24),
            bg="#1e293b", fg="#fbbf24", width=2, height=1, relief="flat"
        )
        lbl_icon.pack(side="left", padx=(0, 14))

        title_box = tk.Frame(header, bg="#0f172a")
        title_box.pack(side="left", fill="y")

        tk.Label(
            title_box, text="TERMINAL DALAM MODE SIAGA",
            font=(FONT_NAME, 11, "bold"), fg="#ffffff", bg="#0f172a"
        ).pack(anchor="w")

        tk.Label(
            title_box, text="Layar dikunci otomatis demi keamanan transaksi kasir",
            font=(FONT_NAME, 8), fg="#94a3b8", bg="#0f172a"
        ).pack(anchor="w")

        # 2. Main Card
        card = tk.Frame(self, bg=BG_MODAL_CARD, padx=24, pady=16, relief="solid", bd=1, highlightbackground=BORDER_DEFAULT)
        card.pack(fill="both", expand=True, padx=16, pady=12)

        # Cashier Info Box
        info_box = tk.Frame(card, bg="#f8fafc", padx=12, pady=10, highlightbackground="#e2e8f0", highlightthickness=1)
        info_box.pack(fill="x", pady=(0, 12))

        c_name = self.current_user.get("full_name") or self.current_user.get("username") or "Kasir"
        c_role = self.current_user.get("role") or "Cashier"
        s_num = self.active_shift.get("shift_number") or "-"

        tk.Label(
            info_box, text=f"👤 Kasir Aktif: {c_name} ({c_role})",
            font=(FONT_NAME, 8, "bold"), fg=TEXT_PRIMARY, bg="#f8fafc"
        ).pack(anchor="w")

        time_now = datetime.now().strftime("%H:%M:%S WIB")
        tk.Label(
            info_box, text=f"⏱️ Waktu Terkunci: {time_now} | Sesi Shift: #{s_num}",
            font=(FONT_NAME, 8), fg=TEXT_MUTED, bg="#f8fafc"
        ).pack(anchor="w", pady=(2, 0))

        tk.Label(
            card, text="Kata Sandi Kasir / PIN Supervisor:",
            font=(FONT_NAME, 8, "bold"), fg=TEXT_PRIMARY, bg=BG_MODAL_CARD
        ).pack(anchor="w", pady=(4, 2))

        self.ent_password = tk.Entry(
            card, font=(FONT_NAME, 11), bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, show="*",
            relief="solid", bd=1, highlightthickness=1, highlightcolor=COLOR_PRIMARY
        )
        self.ent_password.pack(fill="x", ipady=4, pady=(2, 6))

        # Status Label
        self.lbl_status = tk.Label(card, text="Ketik kata sandi Anda untuk melanjutkan transaksi.", font=(FONT_NAME, 8), fg=TEXT_MUTED, bg=BG_MODAL_CARD)
        self.lbl_status.pack(fill="x", pady=(0, 6))

        # Progress bar
        self.prog_bar = ttk.Progressbar(card, mode="indeterminate")

        # Action Buttons
        btn_box = tk.Frame(card, bg=BG_MODAL_CARD)
        btn_box.pack(fill="x", side="bottom")

        self.btn_logout = create_btn_outline(
            btn_box, text="Ganti Kasir / Logout", size="md", command=self._do_logout_click
        )
        self.btn_logout.pack(side="left", fill="x", expand=True, padx=(0, 6))

        self.btn_unlock = create_btn_primary(
            btn_box, text="🔓 Buka Kunci [Enter]", size="md", command=self._do_unlock
        )
        self.btn_unlock.pack(side="right", fill="x", expand=True, padx=(6, 0))

        # Bindings
        self.bind("<Return>", lambda e: self._do_unlock())
        self.after(60, lambda: self.ent_password.focus_set() if self.winfo_exists() else None)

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

        password = self.ent_password.get()
        if not password:
            self.lbl_status.configure(text="Kata sandi tidak boleh kosong!", fg=COLOR_RED)
            return

        self.is_verifying = True
        self.lbl_status.configure(text="Memverifikasi kata sandi...", fg=COLOR_PRIMARY)
        self.btn_unlock.configure(state="disabled")
        self.btn_logout.configure(state="disabled")
        self.ent_password.configure(state="disabled")
        self.prog_bar.pack(fill="x", pady=(0, 6), before=self.btn_unlock.master)
        self.prog_bar.start(10)

        username = self.current_user.get("username", "")

        def _task():
            # First attempt: verify supervisor endpoint (works for current user or supervisor)
            return api_client.verify_supervisor(username=username, password=password)

        def _on_done(res):
            if not self.winfo_exists():
                return
            self.prog_bar.stop()
            self.destroy()
            if callable(self.on_unlock):
                self.on_unlock()

        def _on_err(err):
            if not self.winfo_exists():
                return
            self.is_verifying = False
            self.prog_bar.stop()
            self.prog_bar.pack_forget()
            self.btn_unlock.configure(state="normal")
            self.btn_logout.configure(state="normal")
            self.ent_password.configure(state="normal")
            self.lbl_status.configure(text="Kata sandi salah! Coba lagi atau gunakan PIN Supervisor.", fg=COLOR_RED)
            self.ent_password.delete(0, "end")
            self.ent_password.focus_set()

        run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)
