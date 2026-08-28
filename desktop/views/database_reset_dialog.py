import tkinter as tk
from tkinter import messagebox
import customtkinter as ctk

from desktop.styles import (
    BG_MAIN, BG_SURFACE, BG_CARD, BG_SURFACE_CARD, BG_INPUT_FIELD, BG_INPUT_MUTED,
    BG_MODAL_CARD, TEXT_PRIMARY, TEXT_SECONDARY, TEXT_MUTED, TEXT_PLACEHOLDER,
    BORDER_DEFAULT, BORDER_FOCUS,
    COLOR_PRIMARY, COLOR_BLUE, COLOR_GREEN, COLOR_RED, COLOR_RED_HOVER, COLOR_YELLOW,
    FONT_NAME, FONT_TITLE, FONT_SUBTITLE, FONT_BOLD, FONT_REGULAR, FONT_SMALL,
    attach_focus_lifecycle
)
from desktop.api_client import api_client, run_in_background
from desktop.views.modal_helper import StandardModal
from desktop.views.button_helper import create_btn_danger, create_btn_outline


class DatabaseResetDialog(StandardModal):
    """
    ⚡ ADMIN-ONLY MODAL: Reset Database Toko & Restore Default Roles/Users.
    Menghapus seluruh data operasional/transaksi lama dan mengembalikan kondisi
    database ke titik awal toko baru dengan user default.
    """
    def __init__(self, parent, main_app=None):
        self.main_app = main_app

        super().__init__(
            parent,
            title="Reset Database Toko (Factory Reset)",
            width=640,
            height=580,
            icon_symbol="🧹",
            subtitle="Pembersihan Seluruh Transaksi & Restore User dan Role Default",
            resizable=False
        )

        self._build_content()

    def _build_content(self):
        card = self.card_container

        # 1. Critical Warning Card (Red Danger Alert)
        warn_box = tk.Frame(card, bg="#fef2f2", padx=14, pady=10, relief="solid", bd=1, highlightbackground=COLOR_RED)
        warn_box.pack(fill="x", padx=14, pady=(10, 8))

        tk.Label(
            warn_box,
            text="⚠️ PERINGATAN KRUSIAL (TIDAK DAPAT DIBATALKAN):",
            font=(FONT_NAME, 10, "bold"), fg=COLOR_RED, bg="#fef2f2"
        ).pack(anchor="w")

        tk.Label(
            warn_box,
            text="• Seluruh transaksi penjualan kasir (POS), riwayat shift, arus kas, dan arsip closing akan DIHAPUS.\n"
                 "• Seluruh data pengadaan (PR, PO, BPB/LPB, Retur Pembelian) dan stok opname akan DIHAPUS.\n"
                 "• Database dikembalikan ke kondisi awal (toko baru buka) dengan Role & User default.",
            font=(FONT_NAME, 8), fg="#7f1d1d", bg="#fef2f2", justify="left"
        ).pack(anchor="w", pady=(4, 0))

        # 2. Information Box: Default Restored Accounts
        info_box = tk.Frame(card, bg=BG_INPUT_MUTED, padx=14, pady=8, relief="solid", bd=1, highlightbackground=BORDER_DEFAULT)
        info_box.pack(fill="x", padx=14, pady=(0, 8))

        tk.Label(
            info_box, text="🔑 Akun Default yang Akan Direstore Otomatis:",
            font=(FONT_NAME, 9, "bold"), fg=TEXT_PRIMARY, bg=BG_INPUT_MUTED
        ).pack(anchor="w")

        acc_text = (
            "• Administrator   : admin (Password: admin123)\n"
            "• Kasir 1         : kasir1 (Password: kasir123)\n"
            "• Supervisor      : spv1 (Password: spv12345)\n"
            "• Staff Gudang    : gudang1 (Password: gudang123)"
        )
        tk.Label(
            info_box, text=acc_text,
            font=(FONT_NAME, 8), fg=TEXT_SECONDARY, bg=BG_INPUT_MUTED, justify="left"
        ).pack(anchor="w", pady=(2, 0))

        # 3. Checkbox Options
        opt_box = tk.Frame(card, bg=BG_MODAL_CARD, padx=14, pady=4)
        opt_box.pack(fill="x", padx=14, pady=(0, 6))

        self.var_sample_products = tk.BooleanVar(value=True)
        chk_products = ctk.CTkCheckBox(
            opt_box,
            text="Sertakan Data Produk Sampel Retail (25 SKU Standar)",
            variable=self.var_sample_products,
            font=(FONT_NAME, 9, "bold"),
            text_color=TEXT_PRIMARY,
            fg_color="#0f766e",
            hover_color="#0d5f58"
        )
        chk_products.pack(anchor="w", pady=2)

        tk.Label(
            opt_box,
            text="* Hapus centang di atas jika Anda ingin katalog produk kosong (0 SKU) untuk input manual barang baru toko.",
            font=(FONT_NAME, 8, "italic"), fg=TEXT_MUTED, bg=BG_MODAL_CARD
        ).pack(anchor="w", padx=(26, 0))

        # 4. Confirmation Form Inputs
        form_box = tk.Frame(card, bg=BG_INPUT_MUTED, padx=14, pady=10, relief="solid", bd=1, highlightbackground=BORDER_DEFAULT)
        form_box.pack(fill="x", padx=14, pady=(2, 8))
        form_box.columnconfigure(1, weight=1)

        # Row 0: Ketik kata RESET
        tk.Label(
            form_box, text="Ketik kata 'RESET' *:",
            font=(FONT_NAME, 9, "bold"), fg=COLOR_RED, bg=BG_INPUT_MUTED
        ).grid(row=0, column=0, sticky="w", pady=6)

        self.ent_confirm_word = ctk.CTkEntry(
            form_box,
            placeholder_text="Ketik RESET dengan huruf kapital...",
            font=(FONT_NAME, 10, "bold"),
            fg_color=BG_INPUT_FIELD,
            text_color=COLOR_RED,
            border_color=BORDER_DEFAULT,
            height=32
        )
        self.ent_confirm_word.grid(row=0, column=1, sticky="ew", padx=(10, 0), pady=6)
        attach_focus_lifecycle(self.ent_confirm_word)

        # Row 1: Password Admin Aktif
        tk.Label(
            form_box, text="Password Akun Admin Saat Ini *:",
            font=(FONT_NAME, 9, "bold"), fg=TEXT_PRIMARY, bg=BG_INPUT_MUTED
        ).grid(row=1, column=0, sticky="w", pady=6)

        self.ent_admin_pwd = ctk.CTkEntry(
            form_box,
            placeholder_text="Masukkan password akun Admin Anda...",
            font=(FONT_NAME, 10),
            fg_color=BG_INPUT_FIELD,
            text_color=TEXT_PRIMARY,
            border_color=BORDER_DEFAULT,
            show="•",
            height=32
        )
        self.ent_admin_pwd.grid(row=1, column=1, sticky="ew", padx=(10, 0), pady=6)
        attach_focus_lifecycle(self.ent_admin_pwd)

        self.ent_admin_pwd.bind("<Return>", lambda e: self._submit_reset())

        # 5. Bottom Bar Actions
        self.btn_submit = create_btn_danger(
            self.bottom_bar,
            text="💥 LAKUKAN RESET DATABASE SEKARANG",
            command=self._submit_reset,
            size="md"
        )
        self.btn_submit.pack(side="right", padx=(6, 0))

        self.btn_cancel.configure(text="❌ Batal")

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

        include_products = self.var_sample_products.get()
        prod_desc = "Disertakan 25 SKU produk sampel standar." if include_products else "Katalog produk kosong (0 SKU)."

        confirm_msg = (
            "🚨 KONFIRMASI TERAKHIR FACTORY RESET DATABASE 🚨\n\n"
            "Anda akan MENGHAPUS SEMUA DATA TRANSAKSI dan merestore user/role default.\n"
            f"Pilihan katalog: {prod_desc}\n\n"
            "Apakah Anda benar-benar yakin 100% ingin melanjutkan?"
        )

        if not messagebox.askyesno("Konfirmasi Mutlak", confirm_msg, parent=self, icon="warning"):
            return

        self.btn_submit.configure(state="disabled", text="Sedang Mereset Database...")

        def _task():
            return api_client.factory_reset_database(
                admin_password=admin_pwd,
                include_sample_products=include_products,
                reset_store_profile=True
            )

        def _on_done(res):
            if not self.winfo_exists():
                return
            messagebox.showinfo(
                "Reset Database Berhasil",
                "✓ Database berhasil direset ke kondisi toko baru!\n\n"
                "Seluruh Role & User default telah direstore:\n"
                "• Admin: admin (Password: admin123)\n"
                "• Kasir: kasir1 (Password: kasir123)\n\n"
                "Aplikasi akan otomatis logout sekarang. Silakan login kembali menggunakan akun default.",
                parent=self
            )
            self.close_modal()
            if self.main_app and hasattr(self.main_app, "_do_logout"):
                self.main_app._do_logout()

        def _on_err(err):
            if not self.winfo_exists():
                return
            self.btn_submit.configure(state="normal", text="💥 LAKUKAN RESET DATABASE SEKARANG")
            messagebox.showerror("Gagal Reset Database", str(err), parent=self)

        run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)
