import tkinter as tk
from tkinter import ttk

from desktop.styles import (
    BG_ERROR,
    BG_INPUT_FIELD,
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
)
from desktop.spacing import SP_0, SP_2, SP_4, SP_6, SP_8, SP_10, SP_12, SP_16
from desktop.views.button_helper import create_btn_primary, create_btn_outline
from desktop.views.modal_helper import StandardModal
from desktop.api_client import api_client, run_in_background
from desktop.styles import FONT_LABEL, FONT_MICRO, FONT_SMALL

class SupervisorOverrideDialog(StandardModal):
    """
    Dialog Otorisasi Cepat Supervisor / Asisten Toko (Quick Supervisor Override)
    Terinspirasi dari modul FrmLoginAS POSMain.exe.
    """
    def __init__(self, parent, action_name="Void / Batal Transaksi", required_permission="pos_void", on_authorized=None, include_credentials=False):
        self.action_name = action_name
        self.required_permission = required_permission
        self.on_authorized = on_authorized
        self.include_credentials = include_credentials
        self.is_verifying = False

        super().__init__(
            parent,
            title="Otorisasi Supervisor",
            subtitle="Persetujuan Asisten Toko / Supervisor diperlukan untuk aksi sensitif ini.",
            width=440,
            height=370,
            resizable=False,
        )
        self._build_ui()

    def close_modal(self):
        if not self.is_verifying:
            super().close_modal()

    def _build_ui(self):
        card = tk.Frame(self.card_container, bg=BG_MODAL_CARD, padx=SP_16, pady=SP_12)
        card.pack(fill="both", expand=True)

        # Action description notice
        notice_box = tk.Frame(card, bg=BG_ERROR, padx=SP_10, pady=SP_8, highlightbackground=BORDER_ERROR, highlightthickness=1)
        notice_box.pack(fill="x", pady=(SP_0, SP_12))

        tk.Label(
            notice_box,
            text=f"Aksi Memerlukan Izin:\n▶ {self.action_name}",
            font=FONT_LABEL, fg=TEXT_ERROR, bg=BG_ERROR, justify="left"
        ).pack(anchor="w")

        # Form Inputs
        tk.Label(card, text="Username / NIK Supervisor:", font=FONT_LABEL, fg=TEXT_PRIMARY, bg=BG_MODAL_CARD).pack(anchor="w")
        self.ent_username = tk.Entry(
            card, font=FONT_SMALL, bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY,
            relief="solid", bd=1, highlightthickness=1, highlightcolor=COLOR_PRIMARY
        )
        self.ent_username.pack(fill="x", ipady=SP_4, pady=(SP_2, SP_8))

        tk.Label(card, text="Password / PIN Otorisasi:", font=FONT_LABEL, fg=TEXT_PRIMARY, bg=BG_MODAL_CARD).pack(anchor="w")
        self.ent_password = tk.Entry(
            card, font=FONT_SMALL, bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, show="*",
            relief="solid", bd=1, highlightthickness=1, highlightcolor=COLOR_PRIMARY
        )
        self.ent_password.pack(fill="x", ipady=SP_4, pady=(SP_2, SP_6))

        # Status & Error Message Label
        self.lbl_status = tk.Label(card, text="", font=FONT_MICRO, fg=COLOR_RED, bg=BG_MODAL_CARD)
        self.lbl_status.pack(fill="x", pady=(SP_0, SP_6))

        # Progress bar (hidden initially)
        self.prog_bar = ttk.Progressbar(card, mode="indeterminate")

        # Action buttons pada bottom_bar StandardModal
        self.btn_submit = create_btn_primary(
            self.bottom_bar, text="Setujui Aksi [Enter]", size="sm", command=self._do_verify
        )
        self.btn_submit.pack(side="right", padx=(SP_6, SP_0))

        # Bindings
        self.ent_username.bind("<Return>", lambda e: self._do_verify())
        self.ent_password.bind("<Return>", lambda e: self._do_verify())
        self.bind("<Escape>", lambda e: self._do_cancel())
        self.after(60, lambda: self.ent_username.focus_set() if self.winfo_exists() else None)

    def _do_cancel(self):
        self.close_modal()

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
        self.prog_bar.pack(fill="x", pady=(0, 4))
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
            self.is_verifying = False
            self.close_modal()
            if callable(self.on_authorized):
                if self.include_credentials and isinstance(res, dict):
                    res = {**res, "_supervisor_username": username, "_supervisor_password": password}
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
