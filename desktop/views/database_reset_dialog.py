import tkinter as tk
from tkinter import messagebox

from desktop.api_client import api_client, run_in_background
from desktop.design_system import auto_wrap_label, create_text_input
from desktop.spacing import SP_0, SP_4, SP_8, SP_12, SP_16, SP_24
from desktop.styles import (
    safe_after,
    BG_ERROR,
    BG_MODAL_CANVAS,
    BORDER_DEFAULT,
    FONT_SIZE_BODY,
    FONT_SIZE_CAPTION,
    FONT_SIZE_H3,
    INPUT_HEIGHT_MD,
    MODAL_MAX_HEIGHT_RATIO,
    TEXT_ERROR,
    TEXT_MUTED,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
    _get_monitor_for_window,
    center_window,
    font_px,
    scale_dpi,
)
from desktop.views.button_helper import create_bordered_button, create_btn_danger
from desktop.views.modal_helper import StandardModal


class DatabaseResetDialog(StandardModal):
    """
    Modal khusus Admin: Reset Database Toko & Restore Default Roles/Users.
    Tanpa pita header, tanpa subjudul, tanpa bingkai berlapis.
    """

    def __init__(self, parent, main_app=None):
        self.main_app = main_app
        self.is_running = False

        super().__init__(
            parent,
            title="Reset Database Toko (Factory Reset)",
            width=640,
            height=460,
            resizable=False,
            scrollable=False,
        )

        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self._build_content()
        self._fit_dialog_geometry()
        self.after_idle(self._fit_dialog_geometry)

    def _fit_dialog_geometry(self):
        try:
            if not self.winfo_exists():
                return
            self.update_idletasks()
            _mx, _my, _sw, sh = _get_monitor_for_window(self)
            tk_sh = int(self.winfo_screenheight())
            if tk_sh > 0:
                sh = min(sh, tk_sh)
            max_h = max(scale_dpi(380), int(sh * MODAL_MAX_HEIGHT_RATIO))
            req_h = self.card_container.winfo_reqheight() + self.bottom_bar.winfo_reqheight() + scale_dpi(SP_24 + SP_16)
            target_h = min(max(scale_dpi(400), req_h), max_h)
            self.modal_height = target_h
            self.geometry(f"{self.modal_width}x{target_h}")
            center_window(self, self.modal_width, target_h, self.parent)
        except Exception:
            pass

    def _build_content(self):
        body_font = font_px(FONT_SIZE_BODY)
        bold_font = font_px(FONT_SIZE_BODY, "bold")
        caption_font = font_px(FONT_SIZE_CAPTION)
        h3_font = font_px(FONT_SIZE_H3, "bold")

        body = tk.Frame(self.card_container, bg=BG_MODAL_CANVAS)
        body.pack(fill="both", expand=True)

        # 1. Banner peringatan bahaya datar
        warn_box = tk.Frame(
            body,
            bg=BG_ERROR,
            padx=SP_12,
            pady=SP_12,
            relief="flat",
            bd=0,
            highlightthickness=1,
            highlightbackground=BORDER_DEFAULT,
        )
        warn_box.pack(fill="x", pady=(SP_0, SP_12))

        tk.Label(
            warn_box,
            text="Peringatan: Tindakan Tidak Dapat Dibatalkan",
            font=bold_font,
            fg=TEXT_ERROR,
            bg=BG_ERROR,
            anchor="w",
        ).pack(fill="x")

        lbl_warn = tk.Label(
            warn_box,
            text=(
                "- Seluruh transaksi penjualan kasir (POS), riwayat shift, arus kas, dan arsip closing akan dihapus.\n"
                "- Seluruh data pengadaan (PR, PO, BPB/LPB, Retur Pembelian) dan stok opname akan dihapus.\n"
                "- Database dikembalikan ke kondisi awal toko baru hanya dengan Role & User default."
            ),
            font=caption_font,
            fg=TEXT_ERROR,
            bg=BG_ERROR,
            justify="left",
            anchor="w",
        )
        lbl_warn.pack(fill="x", pady=(SP_4, SP_0))
        auto_wrap_label(lbl_warn, margin=SP_12, min_width=200)

        # 2. Ringkasan data standar pasca-reset
        tk.Label(
            body,
            text="Data Standar Pasca-Reset",
            font=h3_font,
            fg=TEXT_PRIMARY,
            bg=BG_MODAL_CANVAS,
            anchor="w",
        ).pack(fill="x", pady=(SP_0, SP_8))

        acc_grid = tk.Frame(body, bg=BG_MODAL_CANVAS)
        acc_grid.pack(fill="x", pady=(SP_0, SP_4))
        acc_grid.columnconfigure(0, weight=1, uniform="rst_acc")
        acc_grid.columnconfigure(1, weight=1, uniform="rst_acc")

        accounts = [
            ("- Administrator: admin (memakai password konfirmasi)", 0, 0),
            ("- Role standar: Admin, Supervisor, Cashier, Warehouse", 1, 0),
            ("- Profil & master: Satuan, Kategori, Rak & Chart of Accounts", 0, 1),
            ("- Akun demo: hanya dibuat bila mode dev/test aktif", 1, 1),
        ]
        for txt, r, c in accounts:
            lbl = tk.Label(
                acc_grid, text=txt, font=caption_font, fg=TEXT_SECONDARY,
                bg=BG_MODAL_CANVAS, anchor="w", justify="left"
            )
            lbl.grid(row=r, column=c, sticky="ew", padx=(SP_0, SP_8) if c == 0 else (SP_8, SP_0), pady=SP_4)
            auto_wrap_label(lbl, margin=SP_8, min_width=140)

        tk.Label(
            body,
            text="Tidak ada seeder data lain (produk sampel & katalog dikosongkan).",
            font=caption_font,
            fg=TEXT_MUTED,
            bg=BG_MODAL_CANVAS,
            anchor="w",
        ).pack(fill="x", pady=(SP_4, SP_12))

        tk.Frame(body, bg=BORDER_DEFAULT, height=1).pack(fill="x", pady=(SP_0, SP_12))

        # 3. Form konfirmasi 2 kolom (label di atas input)
        form_grid = tk.Frame(body, bg=BG_MODAL_CANVAS)
        form_grid.pack(fill="x")
        form_grid.columnconfigure(0, weight=1, uniform="rst_form")
        form_grid.columnconfigure(1, weight=1, uniform="rst_form")

        c_word = tk.Frame(form_grid, bg=BG_MODAL_CANVAS)
        c_word.grid(row=0, column=0, sticky="ew", padx=(SP_0, SP_8))
        tk.Label(
            c_word, text="Ketik Kata 'RESET' *", font=bold_font,
            fg=TEXT_ERROR, bg=BG_MODAL_CANVAS, anchor="w"
        ).pack(fill="x", pady=(SP_0, SP_4))
        w_word, self.ent_confirm_word = create_text_input(
            c_word, font=bold_font, height=INPUT_HEIGHT_MD, pad_x=SP_12
        )
        w_word.pack(fill="x")

        c_pwd = tk.Frame(form_grid, bg=BG_MODAL_CANVAS)
        c_pwd.grid(row=0, column=1, sticky="ew", padx=(SP_8, SP_0))
        tk.Label(
            c_pwd, text="Password Akun Admin Saat Ini *", font=bold_font,
            fg=TEXT_SECONDARY, bg=BG_MODAL_CANVAS, anchor="w"
        ).pack(fill="x", pady=(SP_0, SP_4))
        w_pwd, self.ent_admin_pwd = create_text_input(
            c_pwd, font=body_font, height=INPUT_HEIGHT_MD, pad_x=SP_12
        )
        self.ent_admin_pwd.configure(show="*")
        w_pwd.pack(fill="x")

        self.ent_admin_pwd.bind("<Return>", lambda e: self._submit_reset())

        # 4. Footer: Batal [Esc] kiri -> Reset Database Sekarang (destructive) kanan
        self.btn_cancel.destroy()
        self.btn_submit = create_btn_danger(
            self.bottom_bar,
            text="Reset Database Sekarang",
            command=self._submit_reset,
            size="md",
        )
        self.btn_submit.pack(side="right", padx=(SP_8, SP_0))

        self._cancel_wrap, self.btn_cancel = create_bordered_button(
            self.bottom_bar,
            text="Batal [Esc]",
            variant="secondary",
            size="md",
            command=self._on_close,
        )
        self._cancel_wrap.pack(side="right")

        safe_after(self, 80, lambda: self.ent_confirm_word.focus_set() if self.winfo_exists() else None)

    def _submit_reset(self):
        confirm_word = self.ent_confirm_word.get().strip()
        admin_pwd = self.ent_admin_pwd.get().strip()

        if confirm_word != "RESET":
            messagebox.showerror(
                "Konfirmasi Tidak Valid",
                "Harap ketik kata 'RESET' dengan huruf kapital untuk mengonfirmasi tindakan!",
                parent=self,
            )
            self.ent_confirm_word.focus_set()
            return

        if not admin_pwd:
            messagebox.showerror(
                "Password Diperlukan",
                "Masukkan password akun Administrator Anda untuk otorisasi!",
                parent=self,
            )
            self.ent_admin_pwd.focus_set()
            return

        confirm_msg = (
            "Konfirmasi Terakhir Factory Reset Database\n\n"
            "Anda akan MENGHAPUS SEMUA DATA dan merestore user/role default.\n\n"
            "Apakah Anda benar-benar yakin 100% ingin melanjutkan?"
        )

        if not messagebox.askyesno("Konfirmasi Mutlak", confirm_msg, parent=self, icon="warning"):
            return

        self.is_running = True
        api_client.is_maintenance_busy = True
        self.btn_submit.configure(state="disabled", text="Mereset Database...")
        self.btn_cancel.configure(state="disabled")

        def _task():
            return api_client.factory_reset_database(
                admin_password=admin_pwd,
                include_sample_products=False,
                reset_store_profile=True,
            )

        def _on_done(res):
            self.is_running = False
            api_client.is_maintenance_busy = False
            if not self.winfo_exists():
                return
            acc_list = (res or {}).get("default_accounts") or [{"username": "admin", "role": "Admin"}]
            acc_lines = "\n".join(f"- {a.get('role', '-')}: {a.get('username', '-')}" for a in acc_list)
            messagebox.showinfo(
                "Reset Database Berhasil",
                "Database berhasil direset ke kondisi toko baru!\n\n"
                "Akun & Role yang dipulihkan:\n"
                f"{acc_lines}\n\n"
                "Gunakan password Administrator yang Anda konfirmasi untuk login kembali.\n"
                "Aplikasi akan otomatis logout sekarang.",
                parent=self,
            )
            self.close_modal()
            if self.main_app and hasattr(self.main_app, "_do_logout"):
                self.main_app._do_logout(force=True)

        def _on_err(err):
            self.is_running = False
            api_client.is_maintenance_busy = False
            if not self.winfo_exists():
                return
            self.btn_submit.configure(state="normal", text="Reset Database Sekarang")
            self.btn_cancel.configure(state="normal")
            messagebox.showerror("Gagal Reset Database", str(err), parent=self)

        run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)

    def _on_close(self):
        if self.is_running:
            messagebox.showwarning(
                "Proses Sedang Berjalan",
                "Proses reset database sedang berjalan di server. Harap tunggu hingga selesai demi menjaga konsistensi.",
                parent=self,
            )
            return
        self.close_modal()
