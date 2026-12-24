import tkinter as tk
from tkinter import messagebox

from desktop.styles import (
    BG_ERROR,
    BG_INPUT_MUTED,
    BG_MODAL_CARD,
    BORDER_DEFAULT,
    COLOR_RED,
    FONT_NAME,
    TEXT_ERROR,
    TEXT_MUTED,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
)
from desktop.design_system import FONT_BODY, FONT_EMPHASIS, FONT_LABEL, FONT_MICRO, auto_wrap_label, ds_search_entry
from desktop.spacing import (
    SP_10,
    SP_12,
    SP_16,
    SP_2,
    SP_4,
    SP_6,
    SP_8,
)
from desktop.api_client import api_client, run_in_background
from desktop.views.modal_helper import StandardModal
from desktop.views.button_helper import create_btn_danger
from desktop.styles import FONT_ITALIC


class DatabaseResetDialog(StandardModal):
    """
    ⚡ ADMIN-ONLY MODAL: Reset Database Toko & Restore Default Roles/Users.
    Menghapus seluruh data operasional/transaksi lama dan mengembalikan kondisi
    database ke titik awal toko baru dengan user default.
    """
    def __init__(self, parent, main_app=None):
        self.main_app = main_app
        self.is_running = False

        super().__init__(
            parent,
            title="Reset Database Toko (Factory Reset)",
            width=650,
            height=495,
            icon_symbol="",
            subtitle="Pembersihan Seluruh Transaksi & Restore User dan Role Default",
            resizable=False
        )

        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self._build_content()

    def _build_content(self):
        # MAIN CARD CONTAINER (FIT 1 HALAMAN TANPA SCROLLBAR)
        card = tk.Frame(self.card_container, bg=BG_MODAL_CARD, padx=SP_16, pady=SP_12)
        card.pack(fill="both", expand=True)

        # 1. Critical Warning Card (Red Danger Alert)
        warn_box = tk.Frame(card, bg=BG_ERROR, padx=SP_16, pady=SP_10, relief="solid", bd=1, highlightbackground=COLOR_RED)
        warn_box.pack(fill="x", pady=(0, SP_8))

        tk.Label(
            warn_box,
            text="PERINGATAN KRUSIAL (TIDAK DAPAT DIBATALKAN):",
            font=FONT_EMPHASIS, fg=TEXT_ERROR, bg=BG_ERROR
        ).pack(anchor="w")

        lbl_warn = tk.Label(
            warn_box,
            text="• Seluruh transaksi penjualan kasir (POS), riwayat shift, arus kas, dan arsip closing akan DIHAPUS.\n"
                 "• Seluruh data pengadaan (PR, PO, BPB/LPB, Retur Pembelian) dan stok opname akan DIHAPUS.\n"
                 "• Database dikembalikan ke kondisi awal (toko baru buka) hanya dengan Role & User default.",
            font=FONT_MICRO, fg=TEXT_ERROR, bg=BG_ERROR, justify="left"
        )
        lbl_warn.pack(anchor="w", pady=(SP_4, 0))
        auto_wrap_label(lbl_warn)

        # 2. Information Box: Default Restored Accounts (Layout 2-Kolom Simetris)
        info_box = tk.Frame(card, bg=BG_INPUT_MUTED, padx=SP_16, pady=SP_10, relief="solid", bd=1, highlightbackground=BORDER_DEFAULT)
        info_box.pack(fill="x", pady=(0, SP_8))

        tk.Label(
            info_box, text="Seeder Pasca-Reset: Role & User Default Saja",
            font=FONT_LABEL, fg=TEXT_PRIMARY, bg=BG_INPUT_MUTED
        ).pack(anchor="w", pady=(0, SP_4))

        acc_grid = tk.Frame(info_box, bg=BG_INPUT_MUTED)
        acc_grid.pack(fill="x", pady=(0, SP_2))
        acc_grid.columnconfigure(0, weight=1)
        acc_grid.columnconfigure(1, weight=1)

        accounts = [
            ("• Administrator : admin (Mempertahankan password konfirmasi reset)", 0, 0),
            ("• Role Standar  : Admin, Supervisor, Cashier, Warehouse", 1, 0),
            ("• Profil & Master : Satuan, Kategori, Rak & Chart of Accounts", 0, 1),
            ("• Akun Demo     : Hanya dibuat bila mode dev/test diaktifkan", 1, 1),
        ]
        for txt, r, c in accounts:
            tk.Label(acc_grid, text=txt, font=FONT_MICRO, fg=TEXT_SECONDARY, bg=BG_INPUT_MUTED, anchor="w").grid(row=r, column=c, sticky="w", pady=(0, SP_2 if r == 0 else 0))

        tk.Label(
            info_box, text="* Tidak ada seeder data lain (produk sampel & katalog dikosongkan).",
            font=FONT_ITALIC, fg=TEXT_MUTED, bg=BG_INPUT_MUTED
        ).pack(anchor="w", pady=(SP_4, 0))

        # 3. Confirmation Form Inputs (Grid Simetris Sejajar)
        form_box = tk.Frame(card, bg=BG_INPUT_MUTED, padx=SP_16, pady=SP_10, relief="solid", bd=1, highlightbackground=BORDER_DEFAULT)
        form_box.pack(fill="x", pady=(0, 0))
        form_box.columnconfigure(0, weight=0, minsize=215)
        form_box.columnconfigure(1, weight=1)

        # Row 0: Ketik kata RESET
        tk.Label(
            form_box, text="Ketik kata 'RESET' *:",
            font=FONT_LABEL, fg=COLOR_RED, bg=BG_INPUT_MUTED
        ).grid(row=0, column=0, sticky="w", pady=SP_4)

        self.ent_confirm_word = ds_search_entry(
            form_box,
            placeholder_text="Ketik RESET dengan huruf kapital...",
            font=FONT_EMPHASIS,
        )
        self.ent_confirm_word.grid(row=0, column=1, sticky="ew", padx=(SP_12, 0), pady=SP_4)

        # Row 1: Password Admin Aktif
        tk.Label(
            form_box, text="Password Akun Admin Saat Ini *:",
            font=FONT_LABEL, fg=TEXT_PRIMARY, bg=BG_INPUT_MUTED
        ).grid(row=1, column=0, sticky="w", pady=SP_4)

        self.ent_admin_pwd = ds_search_entry(
            form_box,
            placeholder_text="Masukkan password akun Admin Anda...",
            font=FONT_BODY,
            show="•",
        )
        self.ent_admin_pwd.grid(row=1, column=1, sticky="ew", padx=(SP_12, 0), pady=SP_4)

        self.ent_admin_pwd.bind("<Return>", lambda e: self._submit_reset())

        # 4. Bottom Bar Actions
        self.btn_submit = create_btn_danger(
            self.bottom_bar,
            text="LAKUKAN RESET DATABASE SEKARANG",
            command=self._submit_reset,
            size="sm"
        )
        self.btn_submit.pack(side="right", padx=(SP_6, 0))

        self.btn_cancel.configure(text="Batal")

        self.after(80, lambda: self.ent_confirm_word.focus_set())

    def _submit_reset(self):
        confirm_word = self.ent_confirm_word.get().strip()
        admin_pwd = self.ent_admin_pwd.get().strip()

        if confirm_word != "RESET":
            messagebox.showerror(
                "Konfirmasi Tidak Valid",
                "Harap ketik kata 'RESET' dengan huruf kapital untuk mengonfirmasi tindakan!",
                parent=self
            )
            self.ent_confirm_word.focus_set()
            return

        if not admin_pwd:
            messagebox.showerror(
                "Password Diperlukan",
                "Masukkan password akun Administrator Anda untuk otorisasi!",
                parent=self
            )
            self.ent_admin_pwd.focus_set()
            return

        confirm_msg = (
            "KONFIRMASI TERAKHIR FACTORY RESET DATABASE \n\n"
            "Anda akan MENGHAPUS SEMUA DATA dan merestore user/role default.\n\n"
            "Apakah Anda benar-benar yakin 100% ingin melanjutkan?"
        )

        if not messagebox.askyesno("Konfirmasi Mutlak", confirm_msg, parent=self, icon="warning"):
            return

        self.is_running = True
        api_client.is_maintenance_busy = True
        self.btn_submit.configure(state="disabled", text="Sedang Backup & Reset Database (Mohon Tunggu)...")
        self.btn_cancel.configure(state="disabled")

        def _task():
            return api_client.factory_reset_database(
                admin_password=admin_pwd,
                include_sample_products=False,
                reset_store_profile=True
            )

        def _on_done(res):
            self.is_running = False
            api_client.is_maintenance_busy = False
            if not self.winfo_exists():
                return
            acc_list = (res or {}).get("default_accounts") or [{"username": "admin", "role": "Admin"}]
            acc_lines = "\n".join(f"• {a.get('role', '-')}: {a.get('username', '-')}" for a in acc_list)
            messagebox.showinfo(
                "Reset Database Berhasil",
                "Database berhasil direset ke kondisi toko baru!\n\n"
                "Akun & Role yang dipulihkan:\n"
                f"{acc_lines}\n\n"
                "Gunakan password Administrator yang Anda konfirmasi untuk login kembali.\n"
                "Aplikasi akan otomatis logout sekarang.",
                parent=self
            )
            self.close_modal()
            if self.main_app and hasattr(self.main_app, "_do_logout"):
                self.main_app._do_logout(force=True)

        def _on_err(err):
            self.is_running = False
            api_client.is_maintenance_busy = False
            if not self.winfo_exists():
                return
            self.btn_submit.configure(state="normal", text="LAKUKAN RESET DATABASE SEKARANG")
            self.btn_cancel.configure(state="normal")
            messagebox.showerror("Gagal Reset Database", str(err), parent=self)

        run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)

    def _on_close(self):
        if self.is_running:
            messagebox.showwarning(
                "Proses Sedang Berjalan",
                "Proses reset database sedang berjalan di server. Harap tunggu hingga selesai demi menjaga konsistensi.",
                parent=self
            )
            return
        self.close_modal()
