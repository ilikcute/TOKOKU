import tkinter as tk
from tkinter import ttk

from desktop.styles import (
    BG_ERROR,
    BG_INPUT_FIELD,
    BG_MODAL_CANVAS,
    BG_MODAL_CARD,
    BG_MODAL_HEADER,
    BG_SIDEBAR_HOVER,
    BORDER_DEFAULT,
    BORDER_ERROR,
    BORDER_TEAL_ACCENT,
    COLOR_PRIMARY,
    COLOR_RED,
    FONT_NAME,
    TEXT_ERROR,
    TEXT_ON_DARK,
    TEXT_PRIMARY,
    center_window,
    set_window_icon,
)
from desktop.spacing import SP_0, SP_2, SP_4, SP_6, SP_8, SP_10, SP_12, SP_16, SP_20
from desktop.views.button_helper import create_btn_primary, create_btn_danger, create_btn_outline
from desktop.api_client import api_client, run_in_background

class SupervisorOverrideDialog(tk.Toplevel):
    """
    Dialog Otorisasi Cepat Supervisor / Asisten Toko (Quick Supervisor Override)
    Terinspirasi dari modul FrmLoginAS POSMain.exe.
    
    Digunakan saat kasir membutuhkan persetujuan supervisor untuk tindakan sensitif
    (seperti Void Transaksi, Void Item, Diskon Khusus, atau Retur) tanpa harus
    melakukan logout dari sesi kasir yang sedang aktif.
    """
    def __init__(self, parent, action_name="Void / Batal Transaksi", required_permission="pos_void", on_authorized=None):
        super().__init__(parent)
        self.title("Otorisasi Supervisor - TOKOKU POS")
        self.geometry("440x360")
        self.resizable(False, False)
        self.configure(bg=BG_MODAL_CANVAS)
        self.transient(parent)
        try:
            self.grab_set()
        except Exception:
            pass

        set_window_icon(self)

        self.action_name = action_name
        self.required_permission = required_permission
        self.on_authorized = on_authorized
        self.is_verifying = False

        self._build_ui()
        center_window(self, 440, 360, parent)

    def _build_ui(self):
        # 1. Header (Emerald Teal Header with Shield / Key Icon)
        header = tk.Frame(self, bg=BG_MODAL_HEADER, height=70, padx=SP_16, pady=SP_12)
        header.pack(fill="x", side="top")

        lbl_icon = tk.Label(
            header, text="", font=("Segoe UI Emoji", 18),
            bg=BG_SIDEBAR_HOVER, fg=TEXT_ON_DARK, width=2, height=1, relief="flat"
        )
        lbl_icon.pack(side="left", padx=(SP_0, SP_12))

        title_box = tk.Frame(header, bg=BG_MODAL_HEADER)
        title_box.pack(side="left", fill="y")

        tk.Label(
            title_box, text="OTORISASI SUPERVISOR",
            font=(FONT_NAME, 11, "bold"), fg=TEXT_ON_DARK, bg=BG_MODAL_HEADER
        ).pack(anchor="w")

        tk.Label(
            title_box, text="Persetujuan Asisten Toko / Supervisor Diperlukan",
            font=(FONT_NAME, 8), fg=BORDER_TEAL_ACCENT, bg=BG_MODAL_HEADER
        ).pack(anchor="w")

        # 2. Main Form Card
        card = tk.Frame(self, bg=BG_MODAL_CARD, padx=SP_20, pady=SP_16, relief="solid", bd=1, highlightbackground=BORDER_DEFAULT)
        card.pack(fill="both", expand=True, padx=SP_16, pady=SP_12)

        # Action description notice
        notice_box = tk.Frame(card, bg=BG_ERROR, padx=SP_10, pady=SP_8, highlightbackground=BORDER_ERROR, highlightthickness=1)
        notice_box.pack(fill="x", pady=(SP_0, SP_12))

        tk.Label(
            notice_box,
            text=f"Aksi Memerlukan Izin:\n▶ {self.action_name}",
            font=(FONT_NAME, 8, "bold"), fg=TEXT_ERROR, bg=BG_ERROR, justify="left"
        ).pack(anchor="w")

        # Form Inputs
        tk.Label(card, text="Username / NIK Supervisor:", font=(FONT_NAME, 8, "bold"), fg=TEXT_PRIMARY, bg=BG_MODAL_CARD).pack(anchor="w")
        self.ent_username = tk.Entry(
            card, font=(FONT_NAME, 10), bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY,
            relief="solid", bd=1, highlightthickness=1, highlightcolor=COLOR_PRIMARY
        )
        self.ent_username.pack(fill="x", ipady=SP_4, pady=(SP_2, SP_8))

        tk.Label(card, text="Password / PIN Otorisasi:", font=(FONT_NAME, 8, "bold"), fg=TEXT_PRIMARY, bg=BG_MODAL_CARD).pack(anchor="w")
        self.ent_password = tk.Entry(
            card, font=(FONT_NAME, 10), bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, show="*",
            relief="solid", bd=1, highlightthickness=1, highlightcolor=COLOR_PRIMARY
        )
        self.ent_password.pack(fill="x", ipady=SP_4, pady=(SP_2, SP_6))

        # Status & Error Message Label
        self.lbl_status = tk.Label(card, text="", font=(FONT_NAME, 8), fg=COLOR_RED, bg=BG_MODAL_CARD)
        self.lbl_status.pack(fill="x", pady=(SP_0, SP_6))

        # Progress bar (hidden initially)
        self.prog_bar = ttk.Progressbar(card, mode="indeterminate")

        # Buttons Frame
        btn_box = tk.Frame(card, bg=BG_MODAL_CARD)
        btn_box.pack(fill="x", side="bottom")

        self.btn_cancel = create_btn_outline(
            btn_box, text="Batal [Esc]", size="md", command=self._do_cancel
        )
        self.btn_cancel.pack(side="left", fill="x", expand=True, padx=(SP_0, SP_6))

        self.btn_submit = create_btn_primary(
            btn_box, text="Setujui Aksi [Enter]", size="md", command=self._do_verify
        )
        self.btn_submit.pack(side="right", fill="x", expand=True, padx=(SP_6, SP_0))

        # Bindings
        self.bind("<Return>", lambda e: self._do_verify())
        self.bind("<Escape>", lambda e: self._do_cancel())
        self.after(60, lambda: self.ent_username.focus_set() if self.winfo_exists() else None)

    def _do_cancel(self):
        if not self.is_verifying:
            self.destroy()

    def _do_verify(self):
        if self.is_verifying:
            return

        username = self.ent_username.get().strip()
        password = self.ent_password.get()

        if not username or not password:
            self.lbl_status.configure(text="Username dan kata sandi supervisor wajib diisi!")
            return

        self.is_verifying = True
        self.lbl_status.configure(text="Memverifikasi hak akses supervisor...", fg=COLOR_PRIMARY)
        self.btn_submit.configure(state="disabled")
        self.btn_cancel.configure(state="disabled")
        self.ent_username.configure(state="disabled")
        self.ent_password.configure(state="disabled")
        self.prog_bar.pack(fill="x", pady=(0, 6), before=self.btn_submit.master)
        self.prog_bar.start(10)

        def _task():
            return api_client.verify_supervisor(
                username=username,
                password=password,
                required_permission=self.required_permission
            )

        def _on_done(res):
            if not self.winfo_exists():
                return
            self.prog_bar.stop()
            self.destroy()
            if callable(self.on_authorized):
                self.on_authorized(res)

        def _on_err(err):
            if not self.winfo_exists():
                return
            self.is_verifying = False
            self.prog_bar.stop()
            self.prog_bar.pack_forget()
            self.btn_submit.configure(state="normal")
            self.btn_cancel.configure(state="normal")
            self.ent_username.configure(state="normal")
            self.ent_password.configure(state="normal")
            self.lbl_status.configure(text=f"Gagal: {err}", fg=COLOR_RED)
            self.ent_password.delete(0, "end")
            self.ent_password.focus_set()

        run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)
