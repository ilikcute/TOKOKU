"""
⚡ MANAJEMEN AKTIVA TETAP & PENYUSUTAN (FIXED ASSET REGISTER VIEW)
=============================================================================
Menyediakan pengelolaan buku pembantu aktiva tetap toko:
- Pencatatan nilai perolehan, merk, tipe barang, masa manfaat, nilai residu
- Perhitungan depresiasi otomatis (metode garis lurus)
- Posting otomatis beban penyusutan ke Jurnal Umum & Laporan Keuangan
- Ekspor laporan aktiva tetap ke Excel (XLSX)
- Desain visual konsisten dengan tema desain TOKOKU POS
=============================================================================
"""

import os
import calendar
import tkinter as tk
from tkinter import ttk, messagebox
from datetime import datetime, date
from decimal import Decimal
import customtkinter as ctk

from desktop.styles import (
    BG_MAIN, BG_SURFACE, BG_SURFACE_CARD, BG_INPUT_FIELD,
    TEXT_PRIMARY, TEXT_SECONDARY, TEXT_MUTED, TEXT_PLACEHOLDER,
    BORDER_DEFAULT,
    COLOR_BLUE, COLOR_GREEN, COLOR_PRIMARY, COLOR_CYAN, COLOR_SUCCESS, COLOR_DANGER,
    FONT_NAME, FONT_SUB_SECTION, FONT_MICRO, FONT_LABEL,
    center_window, set_window_icon, setup_treeview_zebra_striping, get_zebra_tag, scale_dpi,
    attach_focus_lifecycle
)
from desktop.spacing import SP_0, SP_2, SP_4, SP_6, SP_8, SP_10, SP_12, SP_16
from desktop.api_client import api_client, run_in_background
from desktop.locale_id import format_rupiah, parse_rupiah_input, format_tanggal_pendek
from desktop.views.button_helper import (
    create_btn_success, create_btn_secondary, create_btn_save, create_btn_cancel, create_btn_primary,
    create_btn_datepicker
)
from desktop.views.pagination_helper import TablePaginator
from desktop.views.view_mixins import KPICardMixin
from desktop.views.modal_helper import setup_modal_window
from desktop.design_system import (
    ds_filter_button,
    ds_filter_combobox,
    ds_filter_label,
    ds_search_entry,
)


ASSET_CATEGORIES = [
    "Peralatan & POS",
    "Pendingin & Freezer",
    "Rak & Display",
    "Kendaraan",
    "Gedung & Bangunan",
    "Perlengkapan Lain"
]


class FixedAssetFormModal(tk.Toplevel):
    """Modal Formulir Tambah / Ubah Aktiva Tetap."""

    def __init__(self, parent, asset_data=None, on_saved=None):
        super().__init__(parent)
        self.parent = parent
        self.asset_data = asset_data
        self.on_saved = on_saved
        self.is_edit = asset_data is not None

        setup_modal_window(
            self, parent, width=620, height=690,
            title="Ubah Data Aktiva Tetap" if self.is_edit else "Tambah Aktiva Tetap Baru",
            resizable=False
        )

        self._build_ui()
        if self.is_edit:
            self._fill_form()

    def _build_ui(self):
        # 1. Header Card
        header_card = ctk.CTkFrame(self, fg_color=BG_SURFACE, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        header_card.pack(fill="x", padx=SP_16, pady=(SP_12, SP_8))

        head_row = tk.Frame(header_card, bg=BG_SURFACE, padx=SP_16, pady=SP_10)
        head_row.pack(fill="x")

        title_text = f"EDIT AKTIVA: {self.asset_data.get('asset_code', '')}" if self.is_edit else "TAMBAH AKTIVA TETAP BARU"
        tk.Label(head_row, text=title_text, font=(FONT_NAME, 11, "bold"), fg=COLOR_CYAN, bg=BG_SURFACE).pack(anchor="w")
        tk.Label(
            head_row, text="Catat detail aktiva tetap, merk, tipe barang, dan parameter penyusutan.",
            font=(FONT_NAME, 9), fg=TEXT_MUTED, bg=BG_SURFACE
        ).pack(anchor="w", pady=(2, 0))

        # 2. Body Form Card (Scrollable frame jika layar kecil)
        body = ctk.CTkFrame(self, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        body.pack(fill="both", expand=True, padx=SP_16, pady=(0, SP_10))

        f_inner = tk.Frame(body, bg=BG_SURFACE_CARD, padx=SP_16, pady=SP_12)
        f_inner.pack(fill="both", expand=True)

        # Baris 1: Kode Aset & Kategori
        r1 = tk.Frame(f_inner, bg=BG_SURFACE_CARD)
        r1.pack(fill="x", pady=(0, SP_8))

        c1 = tk.Frame(r1, bg=BG_SURFACE_CARD)
        c1.pack(side="left", fill="x", expand=True, padx=(0, SP_8))
        tk.Label(c1, text="Kode Aset (Opsional/Auto):", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(anchor="w", pady=(0, 2))
        self.ent_code = ctk.CTkEntry(
            c1, placeholder_text="Otomatis jika kosong (AST-...)", font=(FONT_NAME, 10),
            fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, border_color=BORDER_DEFAULT, corner_radius=6, height=28
        )
        self.ent_code.pack(fill="x")
        attach_focus_lifecycle(self.ent_code)

        c2 = tk.Frame(r1, bg=BG_SURFACE_CARD)
        c2.pack(side="right", fill="x", expand=True)
        tk.Label(c2, text="Kategori Aset:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(anchor="w", pady=(0, 2))
        self.cb_category = ctk.CTkComboBox(
            c2, values=ASSET_CATEGORIES, font=(FONT_NAME, 10),
            fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, border_color=BORDER_DEFAULT, corner_radius=6, height=28
        )
        self.cb_category.set(ASSET_CATEGORIES[0])
        self.cb_category.pack(fill="x")

        # Baris 2: Nama Aset
        tk.Label(f_inner, text="Nama Aset / Barang:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(anchor="w", pady=(0, 2))
        self.ent_name = ctk.CTkEntry(
            f_inner, placeholder_text="Misal: Komputer Kasir POS-01", font=(FONT_NAME, 10),
            fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, border_color=BORDER_DEFAULT, corner_radius=6, height=28
        )
        self.ent_name.pack(fill="x", pady=(0, SP_8))
        attach_focus_lifecycle(self.ent_name)

        # Baris 3: Merk & Tipe Barang (Diminta spesifik oleh user)
        r3 = tk.Frame(f_inner, bg=BG_SURFACE_CARD)
        r3.pack(fill="x", pady=(0, SP_8))

        c3a = tk.Frame(r3, bg=BG_SURFACE_CARD)
        c3a.pack(side="left", fill="x", expand=True, padx=(0, SP_8))
        tk.Label(c3a, text="Merk / Brand:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(anchor="w", pady=(0, 2))
        self.ent_brand = ctk.CTkEntry(
            c3a, placeholder_text="Misal: Asus, LG, Epson, Honda", font=(FONT_NAME, 10),
            fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, border_color=BORDER_DEFAULT, corner_radius=6, height=28
        )
        self.ent_brand.pack(fill="x")
        attach_focus_lifecycle(self.ent_brand)

        c3b = tk.Frame(r3, bg=BG_SURFACE_CARD)
        c3b.pack(side="right", fill="x", expand=True)
        tk.Label(c3b, text="Tipe / Model Barang:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(anchor="w", pady=(0, 2))
        self.ent_model = ctk.CTkEntry(
            c3b, placeholder_text="Misal: Core i5-12400, 2 Pintu Inverter", font=(FONT_NAME, 10),
            fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, border_color=BORDER_DEFAULT, corner_radius=6, height=28
        )
        self.ent_model.pack(fill="x")
        attach_focus_lifecycle(self.ent_model)

        # Baris 4: Tanggal Perolehan (Beli)
        tk.Label(f_inner, text="Tanggal Perolehan (Beli):", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(anchor="w", pady=(0, 2))
        r4 = tk.Frame(f_inner, bg=BG_SURFACE_CARD)
        r4.pack(fill="x", pady=(0, SP_8))

        self.ent_acq_date = ctk.CTkEntry(
            r4, font=(FONT_NAME, 10), width=160,
            fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, border_color=BORDER_DEFAULT, corner_radius=6, height=28
        )
        self.ent_acq_date.insert(0, date.today().strftime("%Y-%m-%d"))
        self.ent_acq_date.pack(side="left", padx=(0, SP_6))
        attach_focus_lifecycle(self.ent_acq_date)

        create_btn_datepicker(r4, target_entry=self.ent_acq_date, parent_modal=self, size="sm").pack(side="left")

        # Baris 5: Nilai Perolehan & Umur Ekonomis (Bulan)
        r5 = tk.Frame(f_inner, bg=BG_SURFACE_CARD)
        r5.pack(fill="x", pady=(0, SP_8))

        c5a = tk.Frame(r5, bg=BG_SURFACE_CARD)
        c5a.pack(side="left", fill="x", expand=True, padx=(0, SP_8))
        tk.Label(c5a, text="Nilai Perolehan (Harga Beli):", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(anchor="w", pady=(0, 2))
        self.ent_cost = ctk.CTkEntry(
            c5a, placeholder_text="Rp 0", font=(FONT_NAME, 10),
            fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, border_color=BORDER_DEFAULT, corner_radius=6, height=28
        )
        self.ent_cost.pack(fill="x")
        attach_focus_lifecycle(self.ent_cost)

        c5b = tk.Frame(r5, bg=BG_SURFACE_CARD)
        c5b.pack(side="right", fill="x", expand=True)
        tk.Label(c5b, text="Masa Manfaat (Bulan):", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(anchor="w", pady=(0, 2))
        self.ent_life = ctk.CTkEntry(
            c5b, placeholder_text="48 (4 tahun)", font=(FONT_NAME, 10),
            fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, border_color=BORDER_DEFAULT, corner_radius=6, height=28
        )
        self.ent_life.insert(0, "48")
        self.ent_life.pack(fill="x")
        attach_focus_lifecycle(self.ent_life)

        # Baris 6: Nilai Residu (Sisa)
        tk.Label(f_inner, text="Nilai Residu / Nilai Sisa Akhir:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(anchor="w", pady=(0, 2))
        self.ent_salvage = ctk.CTkEntry(
            f_inner, placeholder_text="Rp 0 (default 0 jika tidak ada)", font=(FONT_NAME, 10),
            fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, border_color=BORDER_DEFAULT, corner_radius=6, height=28
        )
        self.ent_salvage.insert(0, "0")
        self.ent_salvage.pack(fill="x", pady=(0, SP_8))
        attach_focus_lifecycle(self.ent_salvage)

        # Baris 7: Catatan
        tk.Label(f_inner, text="Catatan / Keterangan:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(anchor="w", pady=(0, 2))
        self.ent_notes = ctk.CTkEntry(
            f_inner, placeholder_text="Lokasi aset, no. seri, atau garansi...", font=(FONT_NAME, 10),
            fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, border_color=BORDER_DEFAULT, corner_radius=6, height=28
        )
        self.ent_notes.pack(fill="x", pady=(0, SP_8))
        attach_focus_lifecycle(self.ent_notes)

        # 3. Action Buttons
        bot_bar = tk.Frame(self, bg=BG_SURFACE, padx=SP_16, pady=SP_12)
        bot_bar.pack(fill="x", side="bottom")

        create_btn_cancel(bot_bar, text="Batal", command=self.destroy, size="md").pack(side="right", padx=(SP_6, 0))
        self.btn_save = create_btn_save(bot_bar, text="Simpan Aktiva", command=self._save, size="md")
        self.btn_save.pack(side="right")

    def _fill_form(self):
        d = self.asset_data or {}
        if d.get("asset_code"):
            self.ent_code.delete(0, "end")
            self.ent_code.insert(0, d["asset_code"])
            self.ent_code.configure(state="disabled")

        if d.get("category") in ASSET_CATEGORIES:
            self.cb_category.set(d["category"])

        if d.get("name"):
            self.ent_name.delete(0, "end")
            self.ent_name.insert(0, d["name"])

        if d.get("brand"):
            self.ent_brand.delete(0, "end")
            self.ent_brand.insert(0, d["brand"])

        if d.get("model_type"):
            self.ent_model.delete(0, "end")
            self.ent_model.insert(0, d["model_type"])

        if d.get("acquisition_date"):
            self.ent_acq_date.delete(0, "end")
            self.ent_acq_date.insert(0, str(d["acquisition_date"]))
            self.ent_acq_date.configure(state="disabled")

        if d.get("acquisition_cost"):
            self.ent_cost.delete(0, "end")
            self.ent_cost.insert(0, str(int(float(d["acquisition_cost"]))))
            self.ent_cost.configure(state="disabled")

        if d.get("useful_life_months"):
            self.ent_life.delete(0, "end")
            self.ent_life.insert(0, str(d["useful_life_months"]))

        if d.get("salvage_value") is not None:
            self.ent_salvage.delete(0, "end")
            self.ent_salvage.insert(0, str(int(float(d["salvage_value"]))))

        if d.get("notes"):
            self.ent_notes.delete(0, "end")
            self.ent_notes.insert(0, d["notes"])

    def _save(self):
        name = self.ent_name.get().strip()
        if not name:
            messagebox.showwarning("Perhatian", "Nama aset wajib diisi!", parent=self)
            return

        brand = self.ent_brand.get().strip() or None
        model_type = self.ent_model.get().strip() or None
        category = self.cb_category.get()
        code = self.ent_code.get().strip() or None

        try:
            life_months = int(self.ent_life.get().strip())
            if life_months <= 0:
                raise ValueError
        except ValueError:
            messagebox.showwarning("Perhatian", "Masa manfaat harus berupa angka bulan > 0!", parent=self)
            return

        try:
            salvage_val = float(parse_rupiah_input(self.ent_salvage.get().strip() or "0"))
        except Exception:
            salvage_val = 0.0

        notes = self.ent_notes.get().strip() or None

        if self.is_edit:
            payload = {
                "name": name,
                "brand": brand,
                "model_type": model_type,
                "category": category,
                "useful_life_months": life_months,
                "salvage_value": salvage_val,
                "notes": notes
            }
        else:
            try:
                cost_val = float(parse_rupiah_input(self.ent_cost.get().strip()))
                if cost_val <= 0:
                    raise ValueError
            except Exception:
                messagebox.showwarning("Perhatian", "Nilai perolehan harus berupa angka positif!", parent=self)
                return

            if salvage_val >= cost_val:
                messagebox.showwarning("Perhatian", "Nilai residu tidak boleh melebihi nilai perolehan!", parent=self)
                return

            acq_date = self.ent_acq_date.get().strip()
            try:
                datetime.strptime(acq_date, "%Y-%m-%d")
            except ValueError:
                messagebox.showwarning("Perhatian", "Format tanggal harus YYYY-MM-DD!", parent=self)
                return

            payload = {
                "asset_code": code,
                "name": name,
                "brand": brand,
                "model_type": model_type,
                "category": category,
                "acquisition_date": acq_date,
                "acquisition_cost": cost_val,
                "useful_life_months": life_months,
                "salvage_value": salvage_val,
                "notes": notes
            }

        self.btn_save.configure(state="disabled", text="Menyimpan...")

        def _do_save():
            if self.is_edit:
                return api_client.update_fixed_asset(self.asset_data["id"], payload)
            return api_client.create_fixed_asset(payload)

        def _on_done(res):
            messagebox.showinfo("Berhasil", f"Aktiva '{name}' berhasil disimpan!", parent=self)
            if self.on_saved:
                self.on_saved()
            self.destroy()

        def _on_error(err):
            self.btn_save.configure(state="normal", text="Simpan Aktiva")
            messagebox.showerror("Gagal Simpan", f"Gagal menyimpan aktiva tetap:\n{err}", parent=self)

        run_in_background(_do_save, on_done=_on_done, on_error=_on_error, root=self)


class DepreciationPostingModal(tk.Toplevel):
    """Modal Posting Beban Penyusutan Bulanan ke Jurnal Umum."""

    def __init__(self, parent, on_posted=None):
        super().__init__(parent)
        self.parent = parent
        self.on_posted = on_posted

        setup_modal_window(
            self, parent, width=500, height=380,
            title="Posting Penyusutan Bulanan Aktiva Tetap",
            resizable=False
        )
        self._build_ui()

    def _build_ui(self):
        # 1. Header Card
        header_card = ctk.CTkFrame(self, fg_color=BG_SURFACE, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        header_card.pack(fill="x", padx=SP_16, pady=(SP_12, SP_8))

        head_row = tk.Frame(header_card, bg=BG_SURFACE, padx=SP_16, pady=SP_10)
        head_row.pack(fill="x")

        tk.Label(head_row, text="POSTING PENYUSUTAN BULANAN", font=(FONT_NAME, 11, "bold"), fg=COLOR_CYAN, bg=BG_SURFACE).pack(anchor="w")
        tk.Label(
            head_row, text="Beban depresiasi bulan terpilih akan diposting ke Jurnal Umum.",
            font=(FONT_NAME, 9), fg=TEXT_MUTED, bg=BG_SURFACE
        ).pack(anchor="w", pady=(2, 0))

        # 2. Body
        body = ctk.CTkFrame(self, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        body.pack(fill="both", expand=True, padx=SP_16, pady=(0, SP_10))

        f_inner = tk.Frame(body, bg=BG_SURFACE_CARD, padx=SP_16, pady=SP_16)
        f_inner.pack(fill="both", expand=True)

        now = date.today()
        # Periode Tahun
        tk.Label(f_inner, text="Tahun Periode:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(anchor="w", pady=(0, 2))
        years = [str(y) for y in range(now.year - 3, now.year + 2)]
        self.cb_year = ctk.CTkComboBox(f_inner, values=years, font=(FONT_NAME, 10), height=28)
        self.cb_year.set(str(now.year))
        self.cb_year.pack(fill="x", pady=(0, SP_10))

        # Periode Bulan
        tk.Label(f_inner, text="Bulan Periode:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(anchor="w", pady=(0, 2))
        month_names = [
            "1 - Januari", "2 - Februari", "3 - Maret", "4 - April",
            "5 - Mei", "6 - Juni", "7 - Juli", "8 - Agustus",
            "9 - September", "10 - Oktober", "11 - November", "12 - Desember"
        ]
        self.cb_month = ctk.CTkComboBox(f_inner, values=month_names, font=(FONT_NAME, 10), height=28)
        self.cb_month.set(month_names[now.month - 1])
        self.cb_month.pack(fill="x", pady=(0, SP_12))

        # Info Box Jurnal
        info_box = tk.Frame(f_inner, bg=BG_MAIN, padx=SP_10, pady=SP_8, relief="solid", bd=1)
        info_box.pack(fill="x")
        tk.Label(
            info_box,
            text="Jurnal Otomatis yang Terbentuk:\n"
                 "• Debit  : 6105 - Beban Penyusutan\n"
                 "• Kredit : 1502 - Akumulasi Penyusutan Peralatan\n"
                 "(Otomatis meng-update Neraca & Laba Rugi)",
            font=(FONT_NAME, 8), fg=TEXT_PRIMARY, bg=BG_MAIN, justify="left"
        ).pack(anchor="w")

        # 3. Action Buttons
        bot_bar = tk.Frame(self, bg=BG_SURFACE, padx=SP_16, pady=SP_12)
        bot_bar.pack(fill="x", side="bottom")

        create_btn_cancel(bot_bar, text="Batal", command=self.destroy, size="md").pack(side="right", padx=(SP_6, 0))
        self.btn_post = create_btn_primary(bot_bar, text="⚡ Posting Jurnal", command=self._do_post, size="md")
        self.btn_post.pack(side="right")

    def _do_post(self):
        try:
            year = int(self.cb_year.get().strip())
            month_str = self.cb_month.get().split("-")[0].strip()
            month = int(month_str)
        except Exception:
            messagebox.showwarning("Perhatian", "Tahun dan bulan tidak valid!", parent=self)
            return

        self.btn_post.configure(state="disabled", text="Memproses...")

        def _call_api():
            return api_client.post_fixed_assets_depreciation(year=year, month=month, create_journal=True)

        def _on_done(res):
            total_assets = res.get("total_assets_processed", 0)
            total_depr = res.get("total_depreciation_amount", 0.0)
            je_no = res.get("journal_entry_no") or "-"

            msg = (
                f"Posting penyusutan periode {year}-{month:02d} selesai!\n\n"
                f"• Aset Diproses: {total_assets} unit\n"
                f"• Total Beban Penyusutan: {format_rupiah(total_depr)}\n"
                f"• No. Jurnal Umum: {je_no}\n\n"
                f"Neraca dan Laporan Laba Rugi telah ter-update otomatis."
            )
            messagebox.showinfo("Posting Berhasil", msg, parent=self)
            if self.on_posted:
                self.on_posted()
            self.destroy()

        def _on_error(err):
            self.btn_post.configure(state="normal", text="⚡ Posting Jurnal")
            messagebox.showerror("Gagal Posting", f"Penyusutan tidak dapat diposting:\n{err}", parent=self)

        run_in_background(_call_api, on_done=_on_done, on_error=_on_error, root=self)


class AccountingFixedAssetView(KPICardMixin, tk.Frame):
    """Tampilan Layar Utama Aktiva Tetap (Fixed Asset Register)."""

    def __init__(self, parent, main_window):
        super().__init__(parent, bg=BG_MAIN)
        self.main_window = main_window

        self.raw_assets = []
        self.summary_data = {}
        self._build_ui()

    def _build_ui(self):
        # 1. Unified Compact Header Card (Title + Actions + Filters)
        header_card = ctk.CTkFrame(self, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        header_card.pack(fill="x", padx=SP_16, pady=(SP_8, SP_4))

        tb = tk.Frame(header_card, bg=BG_SURFACE_CARD, padx=SP_12, pady=SP_8)
        tb.pack(fill="x")

        # Row 1: Judul Modul & Tombol Aksi
        tb_r1 = tk.Frame(tb, bg=BG_SURFACE_CARD)
        tb_r1.pack(fill="x", pady=(0, 6))

        tk.Label(
            tb_r1, text="DAFTAR AKTIVA TETAP (FIXED ASSET REGISTER)",
            font=FONT_SUB_SECTION, fg=COLOR_CYAN, bg=BG_SURFACE_CARD
        ).pack(side="left", padx=(SP_2, SP_10))

        create_btn_secondary(tb_r1, text="Segarkan", command=self.load_data, size="sm").pack(side="right")
        create_btn_secondary(tb_r1, text="🗑️ Hapus", command=self._on_delete, size="sm").pack(side="right", padx=SP_4)
        create_btn_secondary(tb_r1, text="✏️ Edit Aset", command=self._on_edit, size="sm").pack(side="right", padx=SP_4)
        create_btn_secondary(tb_r1, text="📥 Ekspor XLSX", command=self._on_export_excel, size="sm").pack(side="right", padx=SP_4)
        create_btn_secondary(tb_r1, text="⚡ Posting Penyusutan", command=self._on_open_depreciation_modal, size="sm").pack(side="right", padx=SP_4)
        create_btn_success(tb_r1, text="+ Tambah Aset", command=self._on_add, size="sm").pack(side="right", padx=SP_4)

        # Row 2: Filter Controls & Compact Live Metric
        tb_r2 = tk.Frame(tb, bg=BG_SURFACE_CARD)
        tb_r2.pack(fill="x")

        ds_filter_label(tb_r2, text="Kategori:").pack(side="left", padx=(0, SP_4))
        self.cb_filter_category = ds_filter_combobox(
            tb_r2, values=["Semua Kategori"] + ASSET_CATEGORIES,
            width=18, command=lambda _: self._apply_filters(reset_page=True)
        )
        self.cb_filter_category.set("Semua Kategori")
        self.cb_filter_category.pack(side="left", padx=(0, SP_10))

        ds_filter_label(tb_r2, text="Status:").pack(side="left", padx=(0, SP_4))
        self.cb_filter_status = ds_filter_combobox(
            tb_r2, values=["Semua Status", "ACTIVE", "FULLY_DEPRECIATED", "DISPOSED"],
            width=16, command=lambda _: self._apply_filters(reset_page=True)
        )
        self.cb_filter_status.set("Semua Status")
        self.cb_filter_status.pack(side="left", padx=(0, SP_10))

        ds_filter_label(tb_r2, text="Cari:").pack(side="left", padx=(0, SP_4))
        self.ent_search = ds_search_entry(
            tb_r2, placeholder_text="Kode / Nama / Merk / Tipe...", width=210,
            command=lambda: self._apply_filters(reset_page=True)
        )
        self.ent_search.pack(side="left", padx=(0, SP_8))

        ds_filter_button(tb_r2, text="↺ Reset", style="secondary", command=self._reset_filters).pack(side="left")

        # KPI Ringkas di Sisi Kanan Toolbar
        self.lbl_kpi_summary = tk.Label(
            tb_r2, text="Total: 0 Aset | Nilai Buku: Rp 0",
            font=(FONT_NAME, 9, "bold"), fg=COLOR_PRIMARY, bg=BG_SURFACE_CARD
        )
        self.lbl_kpi_summary.pack(side="right", padx=(SP_10, SP_4))

        # 2. Main Table Card & Treeview
        table_card = ctk.CTkFrame(self, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        table_card.pack(fill="both", expand=True, padx=SP_16, pady=(SP_4, SP_8))

        columns = [
            ("no", "No.", 45, "center"),
            ("code", "Kode Aset", 110, "center"),
            ("name", "Nama Aset", 180, "w"),
            ("brand", "Merk", 110, "w"),
            ("model", "Tipe / Model", 130, "w"),
            ("category", "Kategori", 120, "center"),
            ("acq_date", "Tgl Beli", 85, "center"),
            ("cost", "Nilai Perolehan", 110, "e"),
            ("useful_life", "Umur", 65, "center"),
            ("depr", "Akumulasi Susut", 110, "e"),
            ("book_val", "Nilai Buku", 110, "e"),
            ("status", "Status", 95, "center"),
        ]

        tree_box = tk.Frame(table_card, bg=BG_SURFACE_CARD)
        tree_box.pack(fill="both", expand=True, padx=SP_8, pady=(SP_8, SP_4))

        self.tree = ttk.Treeview(
            tree_box, columns=[col[0] for col in columns], show="headings",
            selectmode="browse"
        )
        setup_treeview_zebra_striping(self.tree)

        for col_id, col_name, width, align in columns:
            self.tree.heading(col_id, text=col_name)
            self.tree.column(col_id, width=scale_dpi(width), anchor=align)

        scroll_y = ttk.Scrollbar(tree_box, orient="vertical", command=self.tree.yview)
        scroll_x = ttk.Scrollbar(tree_box, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=scroll_y.set, xscrollcommand=scroll_x.set)

        self.tree.pack(side="left", fill="both", expand=True)
        scroll_y.pack(side="right", fill="y")
        scroll_x.pack(side="bottom", fill="x")

        self.tree.bind("<Double-1>", lambda _: self._on_edit() if self.tree.selection() else None)

        # 3. Paginator
        self.paginator = TablePaginator(
            table_card,
            on_page_changed_callback=lambda: self.load_data(reset_page=False),
            page_size=25,
            bg=BG_SURFACE_CARD,
            fg=TEXT_PRIMARY
        )
        self.paginator.pack(fill="x", side="bottom", padx=SP_8, pady=(SP_2, SP_8))

    def _reset_filters(self):
        self.cb_filter_category.set("Semua Kategori")
        self.cb_filter_status.set("Semua Status")
        self.ent_search.delete(0, "end")
        self.load_data(reset_page=True)

    def _apply_filters(self, reset_page=True):
        self.load_data(reset_page=reset_page)

    def load_data(self, reset_page=True):
        if reset_page:
            self.paginator.current_page = 1
        page = self.paginator.current_page
        limit = None if self.paginator.current_page_size_str == "Semua" else self.paginator.page_size

        cat = self.cb_filter_category.get()
        category = cat if cat != "Semua Kategori" else None

        st = self.cb_filter_status.get()
        status = st if st != "Semua Status" else None

        search = self.ent_search.get().strip() or None

        self.paginator.set_loading(True)

        def _fetch():
            return api_client.get_fixed_assets(
                page=page, limit=limit, category=category, status=status, search=search
            )

        def _on_done(res):
            if not self.winfo_exists():
                return
            if not res or not isinstance(res, dict):
                self._render_table([], 0)
                return

            self.raw_assets = res.get("items", [])
            total_count = res.get("total_count", 0)
            self.summary_data = res.get("summary", {})

            self._update_kpi(self.summary_data)
            self._render_table(self.raw_assets, total_count)

        def _on_error(err):
            if self.winfo_exists():
                messagebox.showerror("Error", f"Gagal memuat data Aktiva Tetap:\n{err}", parent=self)

        run_in_background(_fetch, on_done=_on_done, on_error=_on_error, root=self)

    def _update_kpi(self, summary):
        total_assets = summary.get("total_assets", len(self.raw_assets))
        total_book = summary.get("total_book_value", 0.0)
        self.lbl_kpi_summary.configure(
            text=f"Total: {total_assets} Aset | Nilai Buku: {format_rupiah(total_book)}"
        )

    def _render_table(self, assets, total_count):
        for item in self.tree.get_children():
            self.tree.delete(item)

        page = self.paginator.current_page
        effective_page_size = self.paginator.page_size if self.paginator.current_page_size_str != "Semua" else max(1, total_count)
        start_no = (page - 1) * effective_page_size + 1 if total_count > 0 else 1

        for idx, a in enumerate(assets):
            tag = get_zebra_tag(idx)

            st = str(a.get("status", "ACTIVE")).upper()
            cost_val = float(a.get("acquisition_cost", 0) or 0)
            depr_val = float(a.get("accumulated_depreciation", 0) or 0)
            book_val = float(a.get("book_value", 0) or 0)
            life = f"{a.get('useful_life_months', 48)} bln"

            row_values = (
                start_no + idx,
                a.get("asset_code", "-"),
                a.get("name", "-"),
                a.get("brand") or "-",
                a.get("model_type") or "-",
                a.get("category", "-"),
                str(a.get("acquisition_date", "-")),
                format_rupiah(cost_val),
                life,
                format_rupiah(depr_val),
                format_rupiah(book_val),
                st
            )
            self.tree.insert("", "end", iid=str(a.get("id")), values=row_values, tags=(tag,))

        self.paginator.update_pagination(total_count)

    def _get_selected_asset(self):
        sel = self.tree.selection()
        if not sel:
            return None
        asset_id = int(sel[0])
        for a in self.raw_assets:
            if a.get("id") == asset_id:
                return a
        return None

    def _on_add(self):
        FixedAssetFormModal(self, on_saved=self.load_data)

    def _on_edit(self):
        asset = self._get_selected_asset()
        if not asset:
            messagebox.showinfo("Perhatian", "Pilih aktiva tetap yang akan diubah!", parent=self)
            return
        FixedAssetFormModal(self, asset_data=asset, on_saved=self.load_data)

    def _on_delete(self):
        asset = self._get_selected_asset()
        if not asset:
            messagebox.showinfo("Perhatian", "Pilih aktiva tetap yang akan dihapus!", parent=self)
            return

        name = asset.get("name", "")
        code = asset.get("asset_code", "")
        if not messagebox.askyesno(
            "Konfirmasi Hapus",
            f"Yakin ingin menghapus aktiva tetap:\n[{code}] {name}?\n\n"
            f"Catatan: Jika aktiva sudah pernah didepresiasi, status akan diubah menjadi DISPOSED demi audit trail.",
            parent=self
        ):
            return

        def _do_delete():
            return api_client.delete_fixed_asset(asset["id"])

        def _on_done(res):
            msg = res.get("message") if isinstance(res, dict) else "Aktiva berhasil dihapus."
            messagebox.showinfo("Selesai", msg, parent=self)
            self.load_data()

        def _on_error(err):
            messagebox.showerror("Gagal Hapus", f"Gagal menghapus aktiva tetap:\n{err}", parent=self)

        run_in_background(_do_delete, on_done=_on_done, on_error=_on_error, root=self)

    def _on_open_depreciation_modal(self):
        DepreciationPostingModal(self, on_posted=self.load_data)

    def _on_export_excel(self):
        if not self.raw_assets:
            messagebox.showinfo("Info", "Tidak ada data aktiva tetap untuk diekspor.", parent=self)
            return

        try:
            import openpyxl
            from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
            has_openpyxl = True
        except ImportError:
            has_openpyxl = False

        os.makedirs("reports", exist_ok=True)
        now_str = datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"reports/daftar_aktiva_tetap_{now_str}.xlsx" if has_openpyxl else f"reports/daftar_aktiva_tetap_{now_str}.csv"

        if has_openpyxl:
            wb = openpyxl.Workbook()
            ws = wb.active
            ws.title = "Aktiva Tetap"

            headers = [
                "No", "Kode Aset", "Nama Aset", "Merk", "Tipe/Model", "Kategori",
                "Tgl Perolehan", "Nilai Perolehan", "Masa Manfaat (Bln)",
                "Akumulasi Penyusutan", "Nilai Buku", "Status", "Catatan"
            ]
            ws.append(headers)

            for col_idx in range(1, len(headers) + 1):
                cell = ws.cell(row=1, column=col_idx)
                cell.font = Font(name="Calibri", size=10, bold=True, color="FFFFFF")
                cell.fill = PatternFill(start_color="107C41", end_color="107C41", fill_type="solid")
                cell.alignment = Alignment(horizontal="center", vertical="center")

            for idx, a in enumerate(self.raw_assets, 1):
                cost = float(a.get("acquisition_cost", 0) or 0)
                depr = float(a.get("accumulated_depreciation", 0) or 0)
                book = float(a.get("book_value", 0) or 0)
                ws.append([
                    idx,
                    a.get("asset_code", ""),
                    a.get("name", ""),
                    a.get("brand", "") or "",
                    a.get("model_type", "") or "",
                    a.get("category", ""),
                    str(a.get("acquisition_date", "")),
                    cost,
                    a.get("useful_life_months", 48),
                    depr,
                    book,
                    a.get("status", ""),
                    a.get("notes", "") or ""
                ])

            wb.save(filename)
        else:
            import csv
            with open(filename, "w", newline="", encoding="utf-8-sig") as f:
                writer = csv.writer(f, delimiter=";")
                writer.writerow(["No", "Kode Aset", "Nama Aset", "Merk", "Tipe", "Kategori", "Tgl Beli", "Nilai Perolehan", "Umur", "Akumulasi Susut", "Nilai Buku", "Status"])
                for idx, a in enumerate(self.raw_assets, 1):
                    writer.writerow([
                        idx, a.get("asset_code", ""), a.get("name", ""), a.get("brand", "") or "", a.get("model_type", "") or "",
                        a.get("category", ""), str(a.get("acquisition_date", "")), a.get("acquisition_cost", 0),
                        a.get("useful_life_months", 48), a.get("accumulated_depreciation", 0), a.get("book_value", 0), a.get("status", "")
                    ])

        messagebox.showinfo("Ekspor Berhasil", f"Daftar Aktiva Tetap berhasil diekspor ke:\n{filename}", parent=self)
