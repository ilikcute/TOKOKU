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

import tkinter as tk
from tkinter import ttk, messagebox, filedialog
import customtkinter as ctk
from PIL import Image, ImageTk

from desktop.styles import (
    safe_after,
    BG_MAIN,
    BG_SURFACE,
    BG_SURFACE_CARD,
    BG_MODAL_CARD,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
    TEXT_MUTED,
    BORDER_DEFAULT,
    COLOR_PRIMARY,
    COLOR_CYAN,
    COLOR_WARNING,
    FONT_NAME,
    FONT_SUB_SECTION,
    FONT_LABEL,
    FONT_SMALL,
    FONT_BOLD,
    INPUT_HEIGHT_MD,
    scale_dpi,
)
from desktop.spacing import (
    SP_4,
    SP_8,
    SP_12,
    SP_16,
)
from desktop.config import client_config
from desktop.api_client import api_client, non_blocking_busy, run_in_background
from desktop.export_helper import export_treeview_to_excel
from desktop.locale_id import format_rupiah, parse_rupiah_input, parse_date_input, today_wib, now_wib
from desktop.thermal_printer import get_installed_windows_printers, print_fixed_asset_labels
from desktop.views.button_helper import (
    create_btn_success, create_btn_secondary, create_btn_save, create_btn_cancel, create_btn_primary,
    create_btn_datepicker, create_btn_danger, create_btn_delete_outline, create_btn_warning
)
from desktop.views.pagination_helper import TablePaginator
from desktop.views.table_helper import create_scrolled_treeview
from desktop.views.view_mixins import SearchDebounceMixin
from desktop.views.modal_helper import setup_modal_window, StandardModal, show_error
from desktop.styles import FONT_MICRO
from desktop.design_system import (
    build_list_header,
    make_toolbar_button,
    pack_filter_control,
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

_ACQ_SOURCES = [
    "SALDO_AWAL — Aset Lama / Saldo Awal (Tanpa Jurnal Baru)",
    "CASH — Beli Tunai (D: 1501 / K: 1101 Kas Tunai)",
    "BANK — Transfer Bank (D: 1501 / K: 1102 Bank)",
    "CREDIT_AP — Beli Kredit / Utang Supplier (D: 1501 / K: 2101 AP)",
]

_DISPOSAL_TYPES = [
    "DAMAGED — Rusak Total (Hapus Buku / Kerugian)",
    "LOST — Hilang (Hapus Buku / Kerugian)",
    "WRITTEN_OFF — Afkir / Tidak Layak Pakai",
    "SOLD — Dijual ke Pihak Lain",
]


class FixedAssetFormModal(StandardModal):
    """Modal Formulir Tambah / Ubah Aktiva Tetap (Seragam dengan Design System TOKOKU)."""

    def __init__(self, parent, asset_data=None, on_saved=None):
        self.asset_data = asset_data
        self.on_saved = on_saved
        self.is_edit = asset_data is not None

        title = "Ubah Data Aktiva Tetap" if self.is_edit else "Tambah Aktiva Tetap Baru"
        subtitle = (
            f"Kode Aset: {asset_data.get('asset_code', '-')}" if self.is_edit
            else "Catat detail aktiva tetap, merk, tipe barang, dan parameter penyusutan."
        )

        super().__init__(
            parent,
            title=title,
            subtitle=subtitle,
            icon_symbol="",
            width=700,
            height=720,
            resizable=False,
            scrollable=True
        )

        self._suppliers_map = {}
        self._build_form()
        if self.is_edit:
            self._fill_form()
        else:
            self._load_suppliers_async()

    def _build_form(self):
        f_inner = tk.Frame(self.card, bg=self.card.cget("fg_color"), padx=SP_16, pady=SP_12)
        f_inner.pack(fill="both", expand=True)

        card_bg = self.card.cget("fg_color")

        # Baris 1: Kode Aset & Kategori
        r1 = tk.Frame(f_inner, bg=card_bg)
        r1.pack(fill="x", pady=(0, SP_8))

        c1 = tk.Frame(r1, bg=card_bg)
        c1.pack(side="left", fill="x", expand=True, padx=(0, SP_8))
        tk.Label(c1, text="Kode Aset (Opsional/Auto):", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=card_bg).pack(anchor="w", pady=(0, 0))
        self.ent_code = ds_search_entry(
            c1, placeholder_text="Otomatis jika kosong (AST-...)", font=FONT_SMALL, width=22
        )
        self.ent_code.pack(fill="x")

        c2 = tk.Frame(r1, bg=card_bg)
        c2.pack(side="right", fill="x", expand=True)
        tk.Label(c2, text="Kategori Aset:", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=card_bg).pack(anchor="w", pady=(0, 0))
        self.cb_category = ds_filter_combobox(
            c2, values=ASSET_CATEGORIES, font=FONT_SMALL, width=22
        )
        self.cb_category.set(ASSET_CATEGORIES[0])
        self.cb_category.pack(fill="x")

        # Baris 2: Nama Aset
        tk.Label(f_inner, text="Nama Aset / Barang:", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=card_bg).pack(anchor="w", pady=(0, 0))
        self.ent_name = ds_search_entry(
            f_inner, placeholder_text="Misal: Komputer Kasir POS-01", font=FONT_SMALL, width=40
        )
        self.ent_name.pack(fill="x", pady=(0, SP_8))

        # Baris 3: Merk & Tipe Barang (Diminta spesifik oleh user)
        r3 = tk.Frame(f_inner, bg=card_bg)
        r3.pack(fill="x", pady=(0, SP_8))

        c3a = tk.Frame(r3, bg=card_bg)
        c3a.pack(side="left", fill="x", expand=True, padx=(0, SP_8))
        tk.Label(c3a, text="Merk / Brand:", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=card_bg).pack(anchor="w", pady=(0, 0))
        self.ent_brand = ds_search_entry(
            c3a, placeholder_text="Misal: Asus, LG, Epson, Honda", font=FONT_SMALL, width=22
        )
        self.ent_brand.pack(fill="x")

        c3b = tk.Frame(r3, bg=card_bg)
        c3b.pack(side="right", fill="x", expand=True)
        tk.Label(c3b, text="Tipe / Model Barang:", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=card_bg).pack(anchor="w", pady=(0, 0))
        self.ent_model = ds_search_entry(
            c3b, placeholder_text="Misal: Core i5-12400, 2 Pintu Inverter", font=FONT_SMALL, width=22
        )
        self.ent_model.pack(fill="x")

        # Baris 3b: No. Seri Pabrikan & Lokasi Penempatan Fisik
        r3b = tk.Frame(f_inner, bg=card_bg)
        r3b.pack(fill="x", pady=(0, SP_8))

        c3c = tk.Frame(r3b, bg=card_bg)
        c3c.pack(side="left", fill="x", expand=True, padx=(0, SP_8))
        tk.Label(c3c, text="No. Seri Pabrikan (SN):", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=card_bg).pack(anchor="w", pady=(0, 0))
        self.ent_serial = ds_search_entry(
            c3c, placeholder_text="Opsional (untuk pelacakan garansi & label)", font=FONT_SMALL, width=22
        )
        self.ent_serial.pack(fill="x")

        c3d = tk.Frame(r3b, bg=card_bg)
        c3d.pack(side="right", fill="x", expand=True)
        tk.Label(c3d, text="Lokasi Penempatan:", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=card_bg).pack(anchor="w", pady=(0, 0))
        self.ent_location = ds_search_entry(
            c3d, placeholder_text="Misal: Meja Kasir 1, Gudang Belakang", font=FONT_SMALL, width=22
        )
        self.ent_location.pack(fill="x")

        # Baris 4: Tanggal Perolehan (Beli) & Sumber Perolehan (2 kolom, label di atas)
        r4 = tk.Frame(f_inner, bg=card_bg)
        r4.pack(fill="x", pady=(0, scale_dpi(SP_8)))
        r4.columnconfigure(0, weight=1, uniform="fa4")
        r4.columnconfigure(1, weight=1, uniform="fa4")

        c4a = tk.Frame(r4, bg=card_bg)
        c4a.grid(row=0, column=0, sticky="ew", padx=(0, scale_dpi(SP_8)))
        tk.Label(c4a, text="Tanggal Perolehan (Beli):", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=card_bg, anchor="w").pack(fill="x", pady=(0, scale_dpi(SP_4)))
        d4_row = tk.Frame(c4a, bg=card_bg)
        d4_row.pack(fill="x")
        self.ent_acq_date = ds_search_entry(d4_row, placeholder="", font=FONT_SMALL, width=14)
        self.ent_acq_date.insert(0, today_wib().strftime("%Y-%m-%d"))
        self.ent_acq_date.pack(side="left", fill="x", expand=True, padx=(0, scale_dpi(SP_4)))
        create_btn_datepicker(d4_row, target_entry=self.ent_acq_date, parent_modal=self, size="sm").pack(side="left")

        c4b = tk.Frame(r4, bg=card_bg)
        c4b.grid(row=0, column=1, sticky="ew", padx=(scale_dpi(SP_8), 0))
        tk.Label(c4b, text="Sumber Perolehan:", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=card_bg, anchor="w").pack(fill="x", pady=(0, scale_dpi(SP_4)))
        self.cb_acq_source = ds_filter_combobox(
            c4b, values=_ACQ_SOURCES, font=FONT_MICRO, width=36,
            command=lambda _: self._toggle_acq_source_fields()
        )
        self.cb_acq_source.set(_ACQ_SOURCES[0])
        self.cb_acq_source.pack(fill="x")

        # Sub-frame dinamis untuk Ref Faktur / Pembelian Kredit (Utang Supplier AP)
        r4_holder = tk.Frame(f_inner, bg=card_bg)
        r4_holder.pack(fill="x")
        self.frm_acq_extra = tk.Frame(r4_holder, bg=card_bg)
        self.ent_purchase_ref = ds_search_entry(
            self.frm_acq_extra, placeholder_text="No. Faktur / Nota / PO Pembelian (opsional)", font=FONT_SMALL, width=36
        )
        self.frm_ap_row = tk.Frame(self.frm_acq_extra, bg=card_bg)
        self.frm_ap_row.columnconfigure(0, weight=1, uniform="faap")
        self.frm_ap_row.columnconfigure(1, weight=1, uniform="faap")

        tk.Label(self.frm_acq_extra, text="No. Faktur / Ref Beli:", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=card_bg).pack(anchor="w")
        self.ent_purchase_ref.pack(fill="x", pady=(0, SP_4))

        c_ap_sup = tk.Frame(self.frm_ap_row, bg=card_bg)
        c_ap_sup.grid(row=0, column=0, sticky="ew", padx=(0, scale_dpi(SP_8)))
        tk.Label(c_ap_sup, text="Supplier (AP):", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=card_bg, anchor="w").pack(fill="x", pady=(0, scale_dpi(SP_4)))
        self.cb_supplier = ds_filter_combobox(
            c_ap_sup, values=["-- Memuat Supplier --"], font=FONT_SMALL, width=28
        )
        self.cb_supplier.pack(fill="x")

        c_ap_due = tk.Frame(self.frm_ap_row, bg=card_bg)
        c_ap_due.grid(row=0, column=1, sticky="ew", padx=(scale_dpi(SP_8), 0))
        tk.Label(c_ap_due, text="Jatuh Tempo:", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=card_bg, anchor="w").pack(fill="x", pady=(0, scale_dpi(SP_4)))
        due_row = tk.Frame(c_ap_due, bg=card_bg)
        due_row.pack(fill="x")
        self.ent_due_date = ds_search_entry(due_row, placeholder="", font=FONT_SMALL, width=12)
        self.ent_due_date.insert(0, today_wib().strftime("%Y-%m-%d"))
        self.ent_due_date.pack(side="left", fill="x", expand=True, padx=(0, scale_dpi(SP_4)))
        create_btn_datepicker(due_row, target_entry=self.ent_due_date, parent_modal=self, size="sm").pack(side="left")

        # Baris 5: Nilai Perolehan & Umur Ekonomis (Bulan)
        r5 = tk.Frame(f_inner, bg=card_bg)
        r5.pack(fill="x", pady=(0, SP_8))

        c5a = tk.Frame(r5, bg=card_bg)
        c5a.pack(side="left", fill="x", expand=True, padx=(0, SP_8))
        tk.Label(c5a, text="Nilai Perolehan (Harga Beli):", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=card_bg).pack(anchor="w", pady=(0, 0))
        self.ent_cost = ds_search_entry(
            c5a, placeholder_text="Rp 0", font=FONT_SMALL, width=20
        )
        self.ent_cost.pack(fill="x")

        c5b = tk.Frame(r5, bg=card_bg)
        c5b.pack(side="right", fill="x", expand=True)
        tk.Label(c5b, text="Masa Manfaat (Bulan):", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=card_bg).pack(anchor="w", pady=(0, 0))
        self.ent_life = ds_search_entry(
            c5b, placeholder_text="48 (4 tahun)", font=FONT_SMALL, width=20
        )
        self.ent_life.insert(0, "48")
        self.ent_life.pack(fill="x")

        # Baris 6: Nilai Residu (Sisa)
        tk.Label(f_inner, text="Nilai Residu / Nilai Sisa Akhir:", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=card_bg).pack(anchor="w", pady=(0, 0))
        self.ent_salvage = ds_search_entry(
            f_inner, placeholder_text="Rp 0 (default 0 jika tidak ada)", font=FONT_SMALL, width=40
        )
        self.ent_salvage.insert(0, "0")
        self.ent_salvage.pack(fill="x", pady=(0, SP_8))

        # Baris 7: Catatan
        tk.Label(f_inner, text="Catatan / Keterangan:", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=card_bg).pack(anchor="w", pady=(0, 0))
        self.ent_notes = ds_search_entry(
            f_inner, placeholder_text="Lokasi aset, no. seri, atau garansi...", font=FONT_SMALL, width=40
        )
        self.ent_notes.pack(fill="x", pady=(0, SP_8))

        # Tombol Simpan di bottom action bar terstandar
        self.btn_save = create_btn_save(self.bottom_bar, text="Simpan Aktiva", command=self._save, size="sm")
        self.btn_save.pack(side="right", padx=(scale_dpi(6), 0))

    def _get_acq_source_code(self) -> str:
        return (self.cb_acq_source.get() or "SALDO_AWAL").split(" — ")[0].strip()

    def _toggle_acq_source_fields(self):
        code = self._get_acq_source_code()
        if code == "SALDO_AWAL":
            self.frm_ap_row.pack_forget()
            self.frm_acq_extra.pack_forget()
        else:
            self.frm_acq_extra.pack(fill="x", pady=(0, SP_8))
            if code == "CREDIT_AP" and not self.is_edit:
                self.frm_ap_row.pack(fill="x", pady=(SP_4, 0))
            else:
                self.frm_ap_row.pack_forget()

    def _load_suppliers_async(self):
        def _fetch():
            res = api_client.get_suppliers(is_active=True, limit=200)
            return res.get("items", res) if isinstance(res, dict) else (res or [])

        def _done(rows):
            if not self.winfo_exists():
                return
            self._suppliers_map = {f"{s.get('id')} - {s.get('name', '-')}": s.get("id") for s in rows if isinstance(s, dict) and s.get("id")}
            vals = list(self._suppliers_map.keys()) or ["-- Belum ada Supplier Aktif --"]
            self.cb_supplier.configure(values=vals)
            self.cb_supplier.set(vals[0])

        with non_blocking_busy():
            run_in_background(_fetch, on_done=_done, on_error=lambda _: None, root=self)

    def _fill_form(self):
        d = self.asset_data or {}
        if d.get("asset_code"):
            self.ent_code.delete(0, "end")
            self.ent_code.insert(0, d["asset_code"])
            self.ent_code.configure(state="disabled")

        cat = d.get("category")
        if cat:
            if cat not in ASSET_CATEGORIES:
                self.cb_category.configure(values=ASSET_CATEGORIES + [cat])
            self.cb_category.set(cat)

        for attr, key in (("ent_name", "name"), ("ent_brand", "brand"), ("ent_model", "model_type"), ("ent_serial", "serial_no"), ("ent_location", "location"), ("ent_purchase_ref", "purchase_ref"), ("ent_notes", "notes")):
            if d.get(key):
                w = getattr(self, attr)
                w.delete(0, "end")
                w.insert(0, d[key])

        src = (d.get("acquisition_source") or "SALDO_AWAL").upper()
        matched_src = next((s for s in _ACQ_SOURCES if s.startswith(src)), _ACQ_SOURCES[0])
        self.cb_acq_source.set(matched_src)
        self.cb_acq_source.configure(state="disabled")
        self._toggle_acq_source_fields()

        if d.get("acquisition_date"):
            self.ent_acq_date.delete(0, "end")
            self.ent_acq_date.insert(0, str(d["acquisition_date"]))
            self.ent_acq_date.configure(state="disabled")

        def _fmt_num(val) -> str:
            fval = float(val)
            return str(int(fval)) if fval.is_integer() else f"{fval:.2f}".rstrip("0").rstrip(".")

        if d.get("acquisition_cost") is not None:
            self.ent_cost.delete(0, "end")
            self.ent_cost.insert(0, _fmt_num(d["acquisition_cost"]))
            self.ent_cost.configure(state="disabled")

        if d.get("useful_life_months"):
            self.ent_life.delete(0, "end")
            self.ent_life.insert(0, str(d["useful_life_months"]))

        if d.get("salvage_value") is not None:
            self.ent_salvage.delete(0, "end")
            self.ent_salvage.insert(0, _fmt_num(d["salvage_value"]))

    def _save(self):
        name = self.ent_name.get().strip()
        if not name:
            messagebox.showwarning("Perhatian", "Nama aset wajib diisi!", parent=self)
            return

        brand = self.ent_brand.get().strip() or None
        model_type = self.ent_model.get().strip() or None
        serial_no = self.ent_serial.get().strip() or None
        location = self.ent_location.get().strip() or None
        purchase_ref = self.ent_purchase_ref.get().strip() or None
        category = self.cb_category.get()
        code = self.ent_code.get().strip() or None

        try:
            life_months = int(self.ent_life.get().strip())
            if life_months <= 0:
                raise ValueError
        except ValueError:
            messagebox.showwarning("Perhatian", "Masa manfaat harus berupa angka bulan > 0!", parent=self)
            return

        raw_salvage = self.ent_salvage.get().strip()
        try:
            salvage_val = float(parse_rupiah_input(raw_salvage or "0"))
        except Exception as exc:
            messagebox.showwarning("Perhatian", f"Nilai residu tidak valid:\n{exc}", parent=self)
            return
        if salvage_val < 0:
            messagebox.showwarning("Perhatian", "Nilai residu tidak boleh bernilai negatif!", parent=self)
            return

        notes = self.ent_notes.get().strip() or None

        if self.is_edit:
            payload = {
                "name": name,
                "brand": brand,
                "model_type": model_type,
                "serial_no": serial_no,
                "location": location,
                "purchase_ref": purchase_ref,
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

            try:
                acq_dt = parse_date_input(self.ent_acq_date.get().strip())
            except ValueError:
                acq_dt = None
            if not acq_dt:
                messagebox.showwarning("Perhatian", "Format tanggal perolehan harus YYYY-MM-DD atau DD/MM/YYYY!", parent=self)
                return

            acq_source = self._get_acq_source_code()
            supplier_id = None
            due_date_str = None
            if acq_source == "CREDIT_AP":
                supplier_id = self._suppliers_map.get(self.cb_supplier.get())
                if not supplier_id:
                    messagebox.showwarning("Perhatian", "Pembelian kredit (Utang Supplier) wajib memilih Supplier!", parent=self)
                    return
                try:
                    due_dt = parse_date_input(self.ent_due_date.get().strip())
                except ValueError:
                    due_dt = None
                if not due_dt:
                    messagebox.showwarning("Perhatian", "Format tanggal jatuh tempo tidak valid!", parent=self)
                    return
                due_date_str = due_dt.strftime("%Y-%m-%d")

            payload = {
                "store_id": client_config.get("store_id") or 1,
                "asset_code": code,
                "name": name,
                "brand": brand,
                "model_type": model_type,
                "serial_no": serial_no,
                "location": location,
                "category": category,
                "acquisition_date": acq_dt.strftime("%Y-%m-%d"),
                "acquisition_cost": cost_val,
                "acquisition_source": acq_source,
                "supplier_id": supplier_id,
                "due_date": due_date_str,
                "purchase_ref": purchase_ref,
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
            if not self.winfo_exists():
                return
            messagebox.showinfo("Berhasil", f"Aktiva '{name}' berhasil disimpan!", parent=self)
            cb = self.on_saved
            self.close_modal()
            if cb:
                cb()

        def _on_error(err):
            if not self.winfo_exists():
                return
            self.btn_save.configure(state="normal", text="Simpan Aktiva")
            messagebox.showerror("Gagal Simpan", f"Gagal menyimpan aktiva tetap:\n{err}", parent=self)

        run_in_background(_do_save, on_done=_on_done, on_error=_on_error, root=self)


class DepreciationPostingModal(StandardModal):
    """Modal Posting Beban Penyusutan Bulanan ke Jurnal Umum."""

    def __init__(self, parent, on_posted=None):
        self.on_posted = on_posted
        super().__init__(
            parent,
            title="Posting Penyusutan Bulanan Aktiva Tetap",
            subtitle="Beban depresiasi bulan terpilih akan diposting otomatis ke Jurnal Umum.",
            width=500,
            height=380,
            resizable=False,
        )
        self._build_ui()

    def _build_ui(self):
        f_inner = tk.Frame(self.card_container, bg=BG_SURFACE_CARD, padx=SP_16, pady=SP_16)
        f_inner.pack(fill="both", expand=True)

        now = today_wib()
        # Periode Tahun
        tk.Label(f_inner, text="Tahun Periode:", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(anchor="w", pady=(0, 0))
        years = [str(y) for y in range(now.year - 3, now.year + 2)]
        self.cb_year = ds_filter_combobox(f_inner, values=years, font=FONT_SMALL, width=24)
        self.cb_year.set(str(now.year))
        self.cb_year.pack(fill="x", pady=(0, SP_8))

        # Periode Bulan
        tk.Label(f_inner, text="Bulan Periode:", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(anchor="w", pady=(0, 0))
        month_names = [
            "1 - Januari", "2 - Februari", "3 - Maret", "4 - April",
            "5 - Mei", "6 - Juni", "7 - Juli", "8 - Agustus",
            "9 - September", "10 - Oktober", "11 - November", "12 - Desember"
        ]
        self.cb_month = ds_filter_combobox(f_inner, values=month_names, font=FONT_SMALL, width=24)
        self.cb_month.set(month_names[now.month - 1])
        self.cb_month.pack(fill="x", pady=(0, SP_12))

        # Info Box Jurnal
        info_box = tk.Frame(f_inner, bg=BG_MAIN, padx=SP_8, pady=SP_8, relief="flat", bd=0, highlightthickness=1, highlightbackground=BORDER_DEFAULT)
        info_box.pack(fill="x")
        tk.Label(
            info_box,
            text="Jurnal Otomatis yang Terbentuk:\n"
                 "• Debit  : 6105 - Beban Penyusutan\n"
                 "• Kredit : 1502 - Akumulasi Penyusutan Peralatan\n"
                 "(Otomatis meng-update Neraca & Laba Rugi)",
            font=FONT_MICRO, fg=TEXT_PRIMARY, bg=BG_MAIN, justify="left"
        ).pack(anchor="w")

        # 3. Action Buttons pada bottom_bar StandardModal
        self.btn_post = create_btn_primary(self.bottom_bar, text="Posting Jurnal", command=self._do_post, size="sm")
        self.btn_post.pack(side="right", padx=(SP_4, 0))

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
            return api_client.post_fixed_assets_depreciation(
                year=year, month=month, store_id=client_config.get("store_id") or 1, create_journal=True
            )

        def _on_done(res):
            if not self.winfo_exists():
                return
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
            cb = self.on_posted
            self.close_modal()
            if cb:
                cb()

        def _on_error(err):
            if not self.winfo_exists():
                return
            self.btn_post.configure(state="normal", text="Posting Jurnal")
            messagebox.showerror("Gagal Posting", f"Penyusutan tidak dapat diposting:\n{err}", parent=self)

        run_in_background(_call_api, on_done=_on_done, on_error=_on_error, root=self)


class AssetDisposalModal(StandardModal):
    """Modal Pelepasan / Penghapusan Aktiva Tetap (Rusak, Hilang, Afkir, atau Dijual)."""

    def __init__(self, parent, asset_data: dict, on_disposed=None):
        self.asset_data = asset_data
        self.on_disposed = on_disposed
        super().__init__(
            parent,
            title="Pelepasan / Penghapusan Aktiva Tetap",
            subtitle=f"[{asset_data.get('asset_code', '-')}] {asset_data.get('name', '-')}",
            icon_symbol="",
            width=560,
            height=520,
            resizable=False,
            scrollable=True
        )
        self._build_ui()

    def _build_ui(self):
        bg = self.card.cget("fg_color")
        f = tk.Frame(self.card, bg=bg, padx=SP_16, pady=SP_12)
        f.pack(fill="both", expand=True)

        from decimal import Decimal
        cost = Decimal(str(self.asset_data.get("acquisition_cost") or 0))
        accum = Decimal(str(self.asset_data.get("accumulated_depreciation") or 0))
        book = Decimal(str(self.asset_data.get("book_value") or 0))

        info = tk.Frame(f, bg=BG_MAIN, padx=SP_8, pady=SP_8, relief="flat", bd=0, highlightthickness=1, highlightbackground=BORDER_DEFAULT)
        info.pack(fill="x", pady=(0, SP_8))
        tk.Label(
            info,
            text=f"Perolehan: {format_rupiah(cost)}  |  Akum. Susut: {format_rupiah(accum)}\nNilai Buku Saat Ini: {format_rupiah(book)}",
            font=FONT_LABEL, fg=COLOR_WARNING, bg=BG_MAIN, justify="left"
        ).pack(anchor="w")

        tk.Label(f, text="Jenis Perlakuan / Kejadian:", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=bg).pack(anchor="w", pady=(0, 0))
        self.cb_type = ds_filter_combobox(
            f, values=_DISPOSAL_TYPES, font=FONT_SMALL, width=32,
            command=lambda _: self._toggle_sold_fields()
        )
        self.cb_type.set(_DISPOSAL_TYPES[0])
        self.cb_type.pack(fill="x", pady=(0, SP_8))

        tk.Label(f, text="Tanggal Kejadian:", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=bg).pack(anchor="w", pady=(0, 0))
        d_row = tk.Frame(f, bg=bg)
        d_row.pack(fill="x", pady=(0, SP_8))
        self.ent_date = ds_search_entry(d_row, placeholder="", font=FONT_SMALL, width=16)
        self.ent_date.insert(0, today_wib().strftime("%Y-%m-%d"))
        self.ent_date.pack(side="left", padx=(0, SP_4))
        create_btn_datepicker(d_row, target_entry=self.ent_date, parent_modal=self, size="sm").pack(side="left")

        self.sold_holder = tk.Frame(f, bg=bg)
        self.sold_holder.pack(fill="x")
        self.frm_sold = tk.Frame(self.sold_holder, bg=bg)
        tk.Label(self.frm_sold, text="Nominal Harga Jual:", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=bg).pack(anchor="w", pady=(0, 0))
        self.ent_proceeds = ds_search_entry(self.frm_sold, placeholder_text="Rp 0", font=FONT_SMALL, width=30)
        self.ent_proceeds.insert(0, "0")
        self.ent_proceeds.pack(fill="x", pady=(0, SP_4))
        tk.Label(self.frm_sold, text="Masuk ke Akun:", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=bg).pack(anchor="w", pady=(0, 0))
        self.cb_cash_acc = ds_filter_combobox(self.frm_sold, values=["1101 - Kas Tunai", "1102 - Bank"], font=FONT_SMALL, width=30)
        self.cb_cash_acc.set("1101 - Kas Tunai")
        self.cb_cash_acc.pack(fill="x", pady=(0, SP_8))

        tk.Label(f, text="Berita Acara / Alasan:", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=bg).pack(anchor="w", pady=(0, 0))
        self.ent_reason = ds_search_entry(f, placeholder_text="Kronologi rusak/hilang atau nama pembeli...", font=FONT_SMALL, width=32)
        self.ent_reason.pack(fill="x", pady=(0, SP_8))

        self.lbl_journal_info = tk.Label(
            f, text="Jurnal otomatis menutup akun 1501 & 1502 serta membukukan Laba/Rugi ke Buku Besar.",
            font=FONT_MICRO, fg=TEXT_MUTED, bg=bg, anchor="w", wraplength=490, justify="left"
        )
        self.lbl_journal_info.pack(fill="x")

        self.btn_confirm = create_btn_save(self.bottom_bar, text="Proses Pelepasan & Jurnal", command=self._submit, size="sm")
        self.btn_confirm.pack(side="right", padx=(scale_dpi(6), 0))
        self._toggle_sold_fields()

    def _toggle_sold_fields(self):
        dtype = (self.cb_type.get() or "DAMAGED").split(" — ")[0].strip()
        if dtype == "SOLD":
            self.frm_sold.pack(fill="x")
        else:
            self.frm_sold.pack_forget()

    def _submit(self):
        dtype = (self.cb_type.get() or "DAMAGED").split(" — ")[0].strip()
        try:
            dt = parse_date_input(self.ent_date.get().strip())
        except ValueError:
            dt = None
        if not dt:
            messagebox.showwarning("Perhatian", "Format tanggal kejadian tidak valid!", parent=self)
            return
        if dtype == "SOLD":
            raw_proceeds = self.ent_proceeds.get().strip()
            try:
                proceeds = float(parse_rupiah_input(raw_proceeds or "0"))
            except Exception as exc:
                messagebox.showwarning("Perhatian", f"Nominal hasil jual tidak valid:\n{exc}", parent=self)
                return
            if proceeds < 0:
                messagebox.showwarning("Perhatian", "Nominal hasil jual tidak boleh negatif!", parent=self)
                return
        else:
            proceeds = 0.0

        payload = {
            "disposal_type": dtype,
            "disposal_date": dt.strftime("%Y-%m-%d"),
            "proceeds_amount": proceeds,
            "proceeds_account_code": (self.cb_cash_acc.get() or "1101").split(" - ")[0].strip(),
            "reason": self.ent_reason.get().strip() or None,
        }
        self.btn_confirm.configure(state="disabled", text="Memproses...")

        def _call():
            return api_client.dispose_fixed_asset(self.asset_data["id"], payload)

        def _done(res):
            if not self.winfo_exists():
                return
            msg = res.get("message", "Aktiva berhasil dilepas.") if isinstance(res, dict) else "Aktiva berhasil dilepas."
            messagebox.showinfo("Berhasil", msg, parent=self)
            cb = self.on_disposed
            self.close_modal()
            if cb:
                cb()

        def _err(err):
            if not self.winfo_exists():
                return
            self.btn_confirm.configure(state="normal", text="Proses Pelepasan & Jurnal")
            messagebox.showerror("Gagal", f"Gagal memproses pelepasan aktiva:\n{err}", parent=self)

        run_in_background(_call, on_done=_done, on_error=_err, root=self)


class AssetLabelPrintModal(StandardModal):
    """Modal Cetak Label QR & Identitas Aktiva Tetap (A4 HTML / Printer Label Thermal TSPL)."""

    def __init__(self, parent, assets: list):
        self.assets = assets
        super().__init__(
            parent,
            title="Cetak Label & QR Aktiva Tetap",
            subtitle=f"{len(assets)} unit aktiva dipilih untuk pelabelan fisik",
            icon_symbol="",
            width=480,
            height=340,
            resizable=False,
        )
        self._build_ui()

    def _build_ui(self):
        bg = self.card.cget("fg_color")
        f = tk.Frame(self.card, bg=bg, padx=SP_16, pady=SP_12)
        f.pack(fill="both", expand=True)

        tk.Label(f, text="Format Output Cetak:", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=bg).pack(anchor="w", pady=(0, 4))
        self.cb_mode = ds_filter_combobox(
            f, values=["Lembar Stiker A4 (QR Code Print)", "Printer Label Thermal (TSPL 50x30mm)"],
            font=FONT_SMALL, width=32, command=lambda _: self._toggle_printer()
        )
        self.cb_mode.set("Lembar Stiker A4 (QR Code Print)")
        self.cb_mode.pack(fill="x", pady=(0, SP_8))

        self.frm_prn = tk.Frame(f, bg=bg)
        tk.Label(self.frm_prn, text="Pilih Printer Label TSPL:", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=bg).pack(anchor="w", pady=(0, 4))
        printers = get_installed_windows_printers() or ["(Tidak ada printer terdeteksi)"]
        self.cb_printer = ds_filter_combobox(self.frm_prn, values=printers, font=FONT_SMALL, width=32)
        self.cb_printer.set(printers[0])
        self.cb_printer.pack(fill="x", pady=(0, SP_8))

        self.btn_print = create_btn_primary(self.bottom_bar, text="Cetak Label", command=self._do_print, size="sm")
        self.btn_print.pack(side="right", padx=(scale_dpi(6), 0))

    def _toggle_printer(self):
        if "TSPL" in self.cb_mode.get():
            self.frm_prn.pack(fill="x")
        else:
            self.frm_prn.pack_forget()

    def _do_print(self):
        is_tspl = "TSPL" in self.cb_mode.get()
        printer = self.cb_printer.get() if is_tspl and "Tidak ada" not in self.cb_printer.get() else None
        if is_tspl and not printer:
            messagebox.showwarning("Perhatian", "Pilih printer label thermal TSPL yang valid!", parent=self)
            return

        self.btn_print.configure(state="disabled", text="Mencetak...")

        def _work():
            return print_fixed_asset_labels(self.assets, mode="TSPL" if is_tspl else "A4_HTML", target_printer=printer)

        def _done(res):
            if not self.winfo_exists():
                return
            ok, msg = res
            self.btn_print.configure(state="normal", text="Cetak Label")
            if ok:
                messagebox.showinfo("Selesai", msg, parent=self)
                self.close_modal()
            else:
                messagebox.showerror("Gagal Cetak", msg, parent=self)

        def _err(err):
            if not self.winfo_exists():
                return
            self.btn_print.configure(state="normal", text="Cetak Label")
            messagebox.showerror("Error Cetak", str(err), parent=self)

        run_in_background(_work, on_done=_done, on_error=_err, root=self)


class AccountingFixedAssetView(tk.Frame, SearchDebounceMixin):
    """Tampilan Layar Utama Aktiva Tetap (Fixed Asset Register)."""

    def __init__(self, parent, main_window):
        super().__init__(parent, bg=BG_MAIN)
        self.main_window = main_window

        self.raw_assets = []
        self.summary_data = {}
        self._load_seq = 0
        self._asset_total_count = 0
        self._last_book_value = 0.0
        self._build_ui()

    def _build_ui(self):
        # 1. Unified Compact Header Card (2 baris, tanpa judul di atas toolbar, padding 16px, tinggi kontrol 40px)
        (
            header_card,
            self._action_bar,
            grp_primary,
            grp_selection,
            grp_data,
            tb_r2,
            self.lbl_kpi_summary,
        ) = build_list_header(self, noun="aset")
        header_card.pack_configure(padx=SP_16, pady=(SP_8, SP_4))
        self._toolbar_groups = self._action_bar._toolbar_groups

        # Row 1: Kelompok primary / seleksi / data
        make_toolbar_button(
            grp_primary, create_btn_primary, text="Tambah Aset", command=self._on_add
        )

        self.btn_edit = make_toolbar_button(
            grp_selection, create_btn_secondary, text="Edit", command=self._on_edit, gap=SP_8
        )
        self.btn_edit.configure(state="disabled")
        self.btn_print_lbl = make_toolbar_button(
            grp_selection, create_btn_secondary, text="Cetak Label", command=self._on_print_labels, gap=SP_8
        )
        self.btn_print_lbl.configure(state="disabled")
        self.btn_dispose = make_toolbar_button(
            grp_selection, create_btn_secondary, text="Rusak / Lepas", command=self._on_dispose, gap=SP_8
        )
        self.btn_dispose.configure(state="disabled")
        self.btn_del = make_toolbar_button(
            grp_selection, create_btn_delete_outline, text="Hapus", command=self._on_delete
        )
        self.btn_del.configure(state="disabled")

        self.btn_depr = make_toolbar_button(
            grp_data, create_btn_secondary, text="Penyusutan", command=self._on_open_depreciation_modal, gap=SP_8
        )
        self.btn_opname = make_toolbar_button(
            grp_data, create_btn_secondary, text="Opname Aset", command=self._on_open_asset_opname, gap=SP_8
        )
        self.btn_export = make_toolbar_button(
            grp_data, create_btn_secondary, text="Ekspor XLSX", command=self._on_export_excel
        )

        # Row 2: Filter Controls (tinggi seragam 40px)
        ds_filter_label(tb_r2, text="Kategori:").pack(side="left", padx=(0, SP_4))
        self.cb_filter_category = pack_filter_control(
            tb_r2,
            ds_filter_combobox,
            values=["Semua Kategori"] + ASSET_CATEGORIES,
            width=18,
            command=lambda _: self._apply_filters(reset_page=True),
            width_px=180,
        )
        self.cb_filter_category.set("Semua Kategori")

        ds_filter_label(tb_r2, text="Status:").pack(side="left", padx=(0, SP_4))
        self.cb_filter_status = pack_filter_control(
            tb_r2,
            ds_filter_combobox,
            values=["Semua Status", "ACTIVE", "FULLY_DEPRECIATED", "DAMAGED", "LOST", "SOLD", "DISPOSED"],
            width=18,
            command=lambda _: self._apply_filters(reset_page=True),
            width_px=180,
        )
        self.cb_filter_status.set("Semua Status")

        ds_filter_label(tb_r2, text="Cari:").pack(side="left", padx=(0, SP_4))
        self.ent_search = pack_filter_control(
            tb_r2,
            ds_search_entry,
            placeholder_text="Kode / Nama / Merk / Tipe / SN / Lokasi...",
            width=230,
            on_change=lambda: self._debounce_search(lambda: self._apply_filters(reset_page=True), delay_ms=300),
            width_px=240,
        )

        pack_filter_control(
            tb_r2, ds_filter_button, text="↺ Reset", style="secondary", command=self._reset_filters, gap=0
        )

        self.lbl_kpi_summary.configure(text="Menampilkan 0 dari 0 aset | Nilai Buku: Rp 0", fg=TEXT_SECONDARY)

        # 2. Main Table Card & Treeview (Auto-Fit + Zebra Striping Global via table_helper)
        table_card = ctk.CTkFrame(self, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        table_card.pack(fill="both", expand=True, padx=SP_16, pady=(SP_4, SP_8))

        columns = [
            ("no", "No.", 45, "center"),
            ("code", "Kode Aset", 115, "center"),
            ("name", "Nama Aset", 170, "w"),
            ("brand", "Merk", 100, "w"),
            ("model", "Tipe / Model", 120, "w"),
            ("location", "Lokasi", 115, "w"),
            ("category", "Kategori", 115, "center"),
            ("acq_date", "Tgl Beli", 85, "center"),
            ("cost", "Nilai Perolehan", 110, "e"),
            ("useful_life", "Umur", 65, "center"),
            ("depr", "Akumulasi Susut", 110, "e"),
            ("book_val", "Nilai Buku", 110, "e"),
            ("status", "Status", 105, "center"),
        ]

        tree_box = tk.Frame(table_card, bg=BG_SURFACE_CARD)
        tree_box.pack(fill="both", expand=True, padx=SP_8, pady=(SP_8, SP_4))

        self.tree = create_scrolled_treeview(
            tree_box,
            columns_spec=columns,
            selectmode="extended",
            flex_cols=("name", "brand", "model", "location"),
            fixed_cols=("no", "code", "category", "acq_date", "cost", "useful_life", "depr", "book_val", "status"),
        )
        self.tree.bind(
            "<Double-1>",
            lambda e: self._on_edit() if self.tree.identify_region(e.x, e.y) == "cell" and self.tree.selection() else None,
        )
        self.tree.bind("<<TreeviewSelect>>", lambda _e: self._sync_selection_buttons())

        # 3. Paginator
        self.paginator = TablePaginator(
            table_card,
            on_page_changed_callback=lambda: self.load_data(reset_page=False),
            page_size=25,
            bg=BG_SURFACE_CARD,
            fg=TEXT_PRIMARY
        )
        self.paginator.pack(fill="x", side="bottom", padx=SP_8, pady=(SP_4, SP_8), before=tree_box)

    def _sync_selection_buttons(self):
        st = "normal" if self.tree.selection() else "disabled"
        for attr in ("btn_edit", "btn_print_lbl", "btn_dispose", "btn_del"):
            btn = getattr(self, attr, None)
            if btn is not None and btn.winfo_exists():
                btn.configure(state=st)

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
        limit = 200 if self.paginator.current_page_size_str == "Semua" else self.paginator.page_size

        cat = self.cb_filter_category.get()
        category = cat if cat != "Semua Kategori" else None

        st = self.cb_filter_status.get()
        status = st if st != "Semua Status" else None

        search = self.ent_search.get().strip() or None
        store_id = client_config.get("store_id") or 1

        self._load_seq += 1
        req_seq = self._load_seq
        self.paginator.set_loading(True)

        def _fetch():
            return api_client.get_fixed_assets(
                page=page, limit=limit, category=category, status=status, search=search, store_id=store_id
            )

        def _on_done(res):
            if not self.winfo_exists() or req_seq != self._load_seq:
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
            if not self.winfo_exists() or req_seq != self._load_seq:
                return
            self.paginator.set_loading(False)
            messagebox.showerror("Error", f"Gagal memuat data Aktiva Tetap:\n{err}", parent=self)

        run_in_background(_fetch, on_done=_on_done, on_error=_on_error, root=self)

    def _update_kpi(self, summary):
        self._last_book_value = (summary or {}).get("total_book_value", 0.0)
        if hasattr(self, "lbl_kpi_summary") and self.lbl_kpi_summary.winfo_exists():
            self.lbl_kpi_summary.configure(
                text=f"Menampilkan {len(self.raw_assets)} dari {getattr(self, '_asset_total_count', len(self.raw_assets))} aset | Nilai Buku: {format_rupiah(self._last_book_value)}",
                fg=TEXT_SECONDARY,
            )
            if hasattr(self.lbl_kpi_summary.master, "_reflow_filters"):
                self.lbl_kpi_summary.master.after_idle(self.lbl_kpi_summary.master._reflow_filters)

    def _render_table(self, assets, total_count):
        self._asset_total_count = total_count
        for item in self.tree.get_children():
            self.tree.delete(item)

        page = self.paginator.current_page
        effective_page_size = self.paginator.page_size if self.paginator.current_page_size_str != "Semua" else max(1, total_count)
        start_no = (page - 1) * effective_page_size + 1 if total_count > 0 else 1

        for idx, a in enumerate(assets):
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
                a.get("location") or "-",
                a.get("category", "-"),
                str(a.get("acquisition_date", "-")),
                format_rupiah(cost_val),
                life,
                format_rupiah(depr_val),
                format_rupiah(book_val),
                st
            )
            self.tree.insert("", "end", iid=str(a.get("id")), values=row_values)

        self.paginator.update_pagination(total_count)
        if hasattr(self, "lbl_kpi_summary") and self.lbl_kpi_summary.winfo_exists():
            self.lbl_kpi_summary.configure(
                text=f"Menampilkan {len(assets)} dari {total_count} aset | Nilai Buku: {format_rupiah(getattr(self, '_last_book_value', 0.0))}",
                fg=TEXT_SECONDARY,
            )
            if hasattr(self.lbl_kpi_summary.master, "_reflow_filters"):
                self.lbl_kpi_summary.master.after_idle(self.lbl_kpi_summary.master._reflow_filters)
        self._sync_selection_buttons()

    def _get_selected_assets(self):
        sel_ids = {int(i) for i in self.tree.selection()}
        return [a for a in self.raw_assets if a.get("id") in sel_ids]

    def _get_selected_asset(self):
        items = self._get_selected_assets()
        return items[0] if items else None

    def _on_add(self):
        FixedAssetFormModal(self, on_saved=self.load_data)

    def _on_edit(self):
        asset = self._get_selected_asset()
        if not asset:
            messagebox.showinfo("Perhatian", "Pilih aktiva tetap yang akan diubah!", parent=self)
            return
        FixedAssetFormModal(self, asset_data=asset, on_saved=self.load_data)

    def _on_dispose(self):
        asset = self._get_selected_asset()
        if not asset:
            messagebox.showinfo("Perhatian", "Pilih aktiva tetap yang rusak, hilang, afkir, atau dijual!", parent=self)
            return
        if str(asset.get("status", "ACTIVE")).upper() not in ("ACTIVE", "FULLY_DEPRECIATED"):
            messagebox.showinfo("Informasi", f"Aktiva '{asset.get('name')}' sudah berstatus {asset.get('status')}.", parent=self)
            return
        AssetDisposalModal(self, asset_data=asset, on_disposed=self.load_data)

    def _on_print_labels(self):
        assets = self._get_selected_assets()
        if not assets:
            if not self.raw_assets:
                messagebox.showinfo("Info", "Tidak ada data aktiva untuk dicetak labelnya.", parent=self)
                return
            if messagebox.askyesno("Cetak Semua di Halaman?", f"Tidak ada baris yang disorot.\nCetak label QR untuk seluruh {len(self.raw_assets)} aset pada halaman ini?", parent=self):
                assets = list(self.raw_assets)
            else:
                return
        AssetLabelPrintModal(self, assets=assets)

    def _on_delete(self):
        asset = self._get_selected_asset()
        if not asset:
            messagebox.showinfo("Perhatian", "Pilih aktiva tetap yang akan dihapus!", parent=self)
            return

        name = asset.get("name", "")
        code = asset.get("asset_code", "")
        if not messagebox.askyesno(
            "Konfirmasi Hapus Draft Aset",
            f"Yakin ingin menghapus aktiva tetap:\n[{code}] {name}?\n\n"
            f"Catatan: Hapus hanya berlaku untuk draft salah input tanpa jurnal/penyusutan.\n"
            f"Untuk aset rusak, hilang, atau dijual, gunakan tombol 'Rusak / Lepas'.",
            parent=self
        ):
            return

        def _do_delete():
            return api_client.delete_fixed_asset(asset["id"])

        def _on_done(res):
            if not self.winfo_exists():
                return
            msg = res.get("message") if isinstance(res, dict) else "Aktiva berhasil dihapus."
            messagebox.showinfo("Selesai", msg, parent=self)
            self.load_data()

        def _on_error(err):
            if not self.winfo_exists():
                return
            messagebox.showerror("Gagal Hapus", f"Gagal menghapus aktiva tetap:\n{err}", parent=self)

        run_in_background(_do_delete, on_done=_on_done, on_error=_on_error, root=self)

    def _on_open_depreciation_modal(self):
        DepreciationPostingModal(self, on_posted=self.load_data)

    def _on_export_excel(self):
        if not self.raw_assets:
            messagebox.showinfo("Info", "Tidak ada data aktiva tetap untuk diekspor.", parent=self)
            return

        filename = filedialog.asksaveasfilename(
            parent=self,
            title="Simpan Daftar Aktiva Tetap ke Excel",
            defaultextension=".xlsx",
            filetypes=[("Excel Workbook", "*.xlsx")],
            initialfile=f"daftar_aktiva_tetap_{now_wib().strftime('%Y%m%d_%H%M%S')}.xlsx",
        )
        if not filename:
            return

        cat = self.cb_filter_category.get()
        category = cat if cat != "Semua Kategori" else None
        st = self.cb_filter_status.get()
        status = st if st != "Semua Status" else None
        search = self.ent_search.get().strip() or None
        store_id = client_config.get("store_id") or 1

        headers = [
            "No", "Kode Aset", "Nama Aset", "Merk", "Tipe/Model", "No Seri", "Lokasi",
            "Kategori", "Sumber Beli", "Tgl Perolehan", "Nilai Perolehan",
            "Masa Manfaat (Bln)", "Akumulasi Penyusutan", "Nilai Buku", "Status", "Catatan"
        ]

        def _export():
            all_assets = []
            page = 1
            while True:
                res = api_client.get_fixed_assets(
                    page=page, limit=200, category=category, status=status, search=search, store_id=store_id
                ) or {}
                chunk = res.get("items", []) if isinstance(res, dict) else (res if isinstance(res, list) else [])
                total_count = res.get("total_count", len(chunk)) if isinstance(res, dict) else len(chunk)
                all_assets.extend(chunk)
                if not chunk or len(all_assets) >= total_count:
                    break
                page += 1

            rows = [
                [
                    idx, a.get("asset_code", ""), a.get("name", ""), a.get("brand") or "",
                    a.get("model_type") or "", a.get("serial_no") or "", a.get("location") or "",
                    a.get("category", ""), a.get("acquisition_source") or "SALDO_AWAL",
                    str(a.get("acquisition_date", "")), float(a.get("acquisition_cost") or 0),
                    a.get("useful_life_months", 48), float(a.get("accumulated_depreciation") or 0),
                    float(a.get("book_value") or 0), a.get("status", ""), a.get("notes") or ""
                ]
                for idx, a in enumerate(all_assets, 1)
            ]
            return export_treeview_to_excel(None, filepath=filename, title="DAFTAR AKTIVA TETAP (FIXED ASSET REGISTER)", headers=headers, rows=rows)

        run_in_background(
            _export,
            on_done=lambda p: self.winfo_exists() and messagebox.showinfo("Ekspor Berhasil", f"Daftar Aktiva Tetap berhasil diekspor ke:\n{p}", parent=self),
            on_error=lambda err: self.winfo_exists() and messagebox.showerror("Gagal Ekspor", str(err), parent=self),
            root=self,
        )

    def _on_open_asset_opname(self):
        AssetOpnameDialog(self, on_finalized=self.load_data)


class AssetOpnameDialog(StandardModal):
    """Dialog Opname Aktiva Tetap (Desktop & QR Scanner HP) dengan opsi hapus buku & jurnal otomatis."""

    _COND_LABELS = {
        "UNCHECKED": "Belum Dicek",
        "FOUND_GOOD": "Baik",
        "FOUND_DAMAGED": "Rusak",
        "MISSING": "Hilang",
    }

    def __init__(self, parent, on_finalized=None):
        self.on_finalized = on_finalized
        self._store_id = int(client_config.get("store_id") or 1)
        self.session_data = None
        self.items = []
        self.selected_item = None
        self._last_sync_time = None
        self._sync_timer = None
        self._is_syncing = False
        self._suppress_select = False
        self._qr_img_ref = None
        super().__init__(
            parent,
            title="Opname Aktiva Tetap (Audit Fisik Aset)",
            width=1060,
            height=650,
            icon_symbol="",
            subtitle="Scan QR label aset, catat kondisi (Baik/Rusak/Hilang) & lokasi aktual, lalu finalisasi",
        )
        self.btn_cancel.configure(text="Tutup [Esc]")
        self._build_body()
        self._check_active_session()

    def destroy(self):
        if self._sync_timer:
            try:
                self.after_cancel(self._sync_timer)
            except Exception:
                pass
            self._sync_timer = None
        super().destroy()

    def _build_body(self):
        # 1. Header Sesi / Kontrol Mulai
        sess_frame = tk.Frame(self.card, bg=BG_MODAL_CARD)
        sess_frame.pack(fill="x", padx=SP_12, pady=(SP_8, SP_4))

        self.lbl_sess_info = tk.Label(
            sess_frame,
            text="Memeriksa sesi opname aset aktif...",
            font=FONT_LABEL,
            fg=TEXT_PRIMARY,
            bg=BG_MODAL_CARD,
            anchor="w",
        )
        self.lbl_sess_info.pack(side="left", fill="x", expand=True)

        self.btn_qr = create_btn_secondary(sess_frame, text="QR Scan HP", command=self._open_qr_popup, size="sm")
        self.btn_refresh = create_btn_secondary(sess_frame, text="Segarkan", command=self._manual_refresh, size="sm")
        self.btn_refresh.pack(side="right", padx=(SP_4, 0))
        self.btn_qr.pack(side="right", padx=(SP_4, 0))
        self.btn_qr.configure(state="disabled")

        # Baris Start Session Baru (tampil saat belum ada sesi aktif)
        self.start_bar = tk.Frame(self.card, bg=BG_SURFACE, padx=SP_8, pady=SP_8, relief="groove", bd=1)
        tk.Label(self.start_bar, text="Filter Lokasi:", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_SURFACE).pack(side="left", padx=(0, SP_4))
        self.ent_loc_filter = ds_search_entry(self.start_bar, width=18, placeholder_text="Semua lokasi...")
        self.ent_loc_filter.pack(side="left", padx=(0, SP_8))
        tk.Label(self.start_bar, text="Kategori:", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_SURFACE).pack(side="left", padx=(0, SP_4))
        self.cb_cat_filter = ds_filter_combobox(
            self.start_bar, values=["Semua"] + ASSET_CATEGORIES, width=22, state="readonly"
        )
        self.cb_cat_filter.set("Semua")
        self.cb_cat_filter.pack(side="left", padx=(0, SP_8))
        self.btn_start = create_btn_primary(self.start_bar, text="+ Mulai Sesi Opname Aset", command=self._on_start_session, size="sm")
        self.btn_start.pack(side="left")

        # Stats & Scan Bar
        self.lbl_stats = tk.Label(
            self.card, text="Belum ada sesi aktif.", font=FONT_SMALL, fg=TEXT_MUTED, bg=BG_MODAL_CARD, anchor="w"
        )
        self.lbl_stats.pack(fill="x", padx=SP_12, pady=(0, SP_4))

        scan_bar = tk.Frame(self.card, bg=BG_SURFACE_CARD, padx=SP_8, pady=SP_8, highlightbackground=BORDER_DEFAULT, highlightthickness=1)
        scan_bar.pack(fill="x", padx=SP_12, pady=(0, SP_4))

        tk.Label(scan_bar, text="Scan / Cari:", font=FONT_LABEL, fg=TEXT_PRIMARY, bg=BG_SURFACE_CARD).pack(side="left", padx=(0, SP_4))
        self.ent_scan = ds_search_entry(scan_bar, width=24, placeholder_text="Kode Aset (FA-...) / No Seri")
        self.ent_scan.pack(side="left", padx=(0, SP_8))
        self.ent_scan.bind("<Return>", self._on_scan_enter)
        self.ent_scan.bind("<KeyRelease>", lambda e: self._render_tree())

        tk.Label(scan_bar, text="Lokasi Aktual:", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left", padx=(SP_4, SP_4))
        self.ent_actual_loc = ds_search_entry(scan_bar, width=18, placeholder_text="Lokasi fisik...")
        self.ent_actual_loc.pack(side="left", padx=(0, SP_8))

        tk.Label(scan_bar, text="Catatan:", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left", padx=(0, SP_4))
        self.ent_notes = ds_search_entry(scan_bar, width=18, placeholder_text="Catatan kondisi")
        self.ent_notes.pack(side="left", padx=(0, SP_8))

        self.btn_mark_good = create_btn_secondary(scan_bar, text="Baik", command=lambda: self._mark_selected("FOUND_GOOD"), size="sm")
        self.btn_mark_good.pack(side="left", padx=SP_4)
        self.btn_mark_dmg = create_btn_secondary(scan_bar, text="Rusak", command=lambda: self._mark_selected("FOUND_DAMAGED"), size="sm")
        self.btn_mark_dmg.pack(side="left", padx=SP_4)
        self.btn_mark_miss = create_btn_danger(scan_bar, text="Hilang", command=lambda: self._mark_selected("MISSING"), size="sm")
        self.btn_mark_miss.pack(side="left", padx=SP_4)

        # Treeview Aset
        cols_spec = [
            ("asset_code", "Kode Aset", 105, "w"),
            ("name", "Nama Aktiva Tetap", 210, "w"),
            ("category", "Kategori", 125, "w"),
            ("expected_loc", "Lokasi Sistem", 120, "w"),
            ("actual_loc", "Lokasi Aktual", 120, "w"),
            ("book_value", "Nilai Buku", 105, "e"),
            ("condition", "Kondisi Fisik", 105, "center"),
            ("checked_by", "Petugas", 95, "w"),
            ("notes", "Catatan", 140, "w"),
        ]
        tree_wrap = tk.Frame(self.card, bg=BG_MODAL_CARD)
        tree_wrap.pack(fill="both", expand=True, padx=SP_12, pady=(0, SP_8))
        self.tree = create_scrolled_treeview(tree_wrap, cols_spec)
        self.tree.bind("<<TreeviewSelect>>", self._on_tree_select)

        # Footer Actions (di bottom_bar StandardModal)
        self.var_auto_dispose = tk.BooleanVar(value=True)
        bar_bg = self.bottom_bar.cget("bg")
        self.chk_auto_dispose = tk.Checkbutton(
            self.bottom_bar,
            text="Otomatis Hapus Buku & Jurnal Aset Rusak/Hilang saat Finalisasi",
            variable=self.var_auto_dispose,
            font=FONT_LABEL,
            fg=TEXT_PRIMARY,
            bg=bar_bg,
            activebackground=bar_bg,
            activeforeground=TEXT_PRIMARY,
            selectcolor=BG_MODAL_CARD,
            highlightthickness=1,
            highlightcolor=COLOR_PRIMARY,
            takefocus=1,
        )
        self.chk_auto_dispose.pack(side="left", padx=(0, SP_8))

        self.btn_finalize = create_btn_primary(self.bottom_bar, text="Finalisasi Opname", command=self._on_finalize, size="sm")
        self.btn_finalize.pack(side="right", padx=(SP_4, 0))
        self.btn_cancel_sess = create_btn_danger(self.bottom_bar, text="Batalkan Sesi", command=self._on_cancel_session, size="sm")
        self.btn_cancel_sess.pack(side="right", padx=(SP_4, 0))
        self._set_action_buttons_state(False)

    def _set_action_buttons_state(self, active: bool):
        st = "normal" if active else "disabled"
        for b in (self.btn_qr, self.btn_mark_good, self.btn_mark_dmg, self.btn_mark_miss, self.btn_finalize, self.btn_cancel_sess):
            b.configure(state=st)

    def _check_active_session(self):
        run_in_background(
            lambda: api_client.get_active_asset_opname(store_id=self._store_id),
            on_done=self._on_active_checked,
            on_error=lambda err: self.winfo_exists() and show_error("Gagal Memuat Sesi", err, parent=self),
            root=self,
        )

    def _on_active_checked(self, res):
        if not self.winfo_exists():
            return
        active = (res or {}).get("active_session")
        if active:
            self.start_bar.pack_forget()
            self._load_detail(active["id"])
        else:
            self.session_data = None
            self.items = []
            self._last_sync_time = None
            self._set_action_buttons_state(False)
            self.lbl_sess_info.configure(text="Tidak ada sesi Opname Aset aktif — Mulai sesi baru:")
            self.start_bar.pack(fill="x", padx=SP_12, pady=(0, SP_4), after=self.lbl_sess_info.master)
            self._render_tree()

    def _on_start_session(self):
        loc = self.ent_loc_filter.get().strip() or None
        cat = self.cb_cat_filter.get().strip()
        cat_val = None if not cat or cat == "Semua" else cat
        self.btn_start.configure(state="disabled")

        def _task():
            return api_client.start_asset_opname(
                store_id=self._store_id, location_filter=loc, category_filter=cat_val
            )

        def _done(res):
            if not self.winfo_exists():
                return
            self.btn_start.configure(state="normal")
            sess = (res or {}).get("session")
            if sess:
                self.start_bar.pack_forget()
                self._load_detail(sess["id"])

        def _err(err):
            if self.winfo_exists():
                self.btn_start.configure(state="normal")
                show_error("Gagal Memulai Opname Aset", err, parent=self)

        run_in_background(_task, on_done=_done, on_error=_err, root=self)

    def _load_detail(self, session_id: int):
        self._last_sync_time = None
        run_in_background(
            lambda: api_client.get_asset_opname_detail(session_id),
            on_done=self._on_detail_loaded,
            on_error=lambda err: self.winfo_exists() and show_error("Gagal Memuat Detail Opname", err, parent=self),
            root=self,
        )

    def _on_detail_loaded(self, res):
        if not self.winfo_exists():
            return
        self.session_data = (res or {}).get("session")
        self.items = (res or {}).get("items", [])
        self._last_sync_time = (res or {}).get("server_time")
        is_active = bool(self.session_data and self.session_data.get("status") == "IN_PROGRESS")
        self._set_action_buttons_state(is_active)
        self._render_tree()
        if is_active and not self._sync_timer:
            self._sync_timer = safe_after(self, 4000, self._auto_sync_loop)

    def _manual_refresh(self):
        if self.session_data:
            self._load_detail(self.session_data["id"])
        else:
            self._check_active_session()

    def _auto_sync_loop(self):
        self._sync_timer = None
        if not self.winfo_exists() or not self.session_data or self.session_data.get("status") != "IN_PROGRESS":
            return
        if not self._is_syncing:
            self._is_syncing = True
            sid = self.session_data["id"]

            def _task():
                return api_client.get_asset_opname_detail(sid, updated_after=self._last_sync_time)

            def _done(res):
                self._is_syncing = False
                if not self.winfo_exists() or not res:
                    return
                if res.get("session"):
                    self.session_data = res["session"]
                if res.get("server_time"):
                    self._last_sync_time = res["server_time"]
                incoming = res.get("items", [])
                changed = False
                if res.get("is_delta"):
                    if incoming:
                        by_id = {it.get("id"): idx for idx, it in enumerate(self.items)}
                        for upd in incoming:
                            idx = by_id.get(upd.get("id"))
                            if idx is not None:
                                self.items[idx] = upd
                            else:
                                self.items.append(upd)
                        changed = True
                elif incoming != self.items:
                    self.items = incoming
                    changed = True
                if changed:
                    self._render_tree()

            def _err(_err):
                self._is_syncing = False

            with non_blocking_busy():
                run_in_background(_task, on_done=_done, on_error=_err, root=self)
        if self.winfo_exists():
            self._sync_timer = safe_after(self, 4000, self._auto_sync_loop)

    def _render_tree(self):
        if self.session_data:
            s = self.session_data
            self.lbl_sess_info.configure(
                text=f"Sesi Aktif: {s.get('opname_no')} | {s.get('store_name', '-')} | Status: {s.get('status')}"
            )
        total = len(self.items)
        checked = sum(1 for it in self.items if it.get("is_checked"))
        good = sum(1 for it in self.items if it.get("condition") == "FOUND_GOOD")
        dmg = sum(1 for it in self.items if it.get("condition") == "FOUND_DAMAGED")
        miss = sum(1 for it in self.items if it.get("condition") == "MISSING")
        self.lbl_stats.configure(
            text=f"Total Aset: {total}  |  Dicek: {checked}/{total}  |  Baik: {good}  |  Rusak: {dmg}  |  Hilang: {miss}"
        )

        q = self.ent_scan.get().strip().lower()
        sel = self.tree.selection()
        self._suppress_select = True
        try:
            self.tree.delete(*self.tree.get_children())
            for it in self.items:
                hay = f"{it.get('asset_code','')} {it.get('asset_name','')} {it.get('serial_no','')}".lower()
                if q and q not in hay:
                    continue
                cond = it.get("condition", "UNCHECKED")
                self.tree.insert(
                    "", "end", iid=str(it["id"]),
                    values=(
                        it.get("asset_code", "-"),
                        it.get("asset_name", "-"),
                        it.get("category", "-"),
                        it.get("expected_location") or "-",
                        it.get("actual_location") or "-",
                        format_rupiah(it.get("book_value_snapshot", 0)),
                        self._COND_LABELS.get(cond, cond),
                        it.get("checked_by") or "-",
                        it.get("notes") or "-",
                    ),
                )
            if sel and self.tree.exists(sel[0]):
                self.tree.selection_set(sel[0])
        finally:
            self._suppress_select = False

    def _on_tree_select(self, event=None):
        if self._suppress_select:
            return
        sel = self.tree.selection()
        if not sel:
            return
        item_id = int(sel[0])
        it = next((x for x in self.items if x["id"] == item_id), None)
        if it:
            self.selected_item = it
            self.ent_actual_loc.delete(0, "end")
            self.ent_actual_loc.insert(0, it.get("actual_location") or it.get("expected_location") or "")
            self.ent_notes.delete(0, "end")
            self.ent_notes.insert(0, it.get("notes") or "")

    def _on_scan_enter(self, event=None):
        q = self.ent_scan.get().strip().lower()
        if not q or not self.items:
            return "break"
        match = next(
            (x for x in self.items if (x.get("asset_code") or "").lower() == q or (x.get("serial_no") or "").lower() == q),
            None,
        ) or next((x for x in self.items if q in (x.get("asset_name") or "").lower()), None)
        if match:
            self.selected_item = match
            iid = str(match["id"])
            if self.tree.exists(iid):
                self.tree.selection_set(iid)
                self.tree.see(iid)
            self.ent_actual_loc.delete(0, "end")
            self.ent_actual_loc.insert(0, match.get("actual_location") or match.get("expected_location") or "")
            self.ent_notes.delete(0, "end")
            self.ent_notes.insert(0, match.get("notes") or "")
            self.ent_actual_loc.focus_set()
        else:
            messagebox.showwarning("Tidak Ditemukan", f"Aset '{q}' tidak ada pada sesi opname ini.", parent=self)
        return "break"

    def _mark_selected(self, condition: str):
        if not self.session_data or not self.selected_item:
            messagebox.showwarning("Pilih Aset", "Pilih atau scan kode aset pada tabel terlebih dahulu.", parent=self)
            return
        payload = {
            "item_id": self.selected_item["id"],
            "condition": condition,
            "actual_location": self.ent_actual_loc.get().strip() or None,
            "notes": self.ent_notes.get().strip() or None,
        }
        sid = self.session_data["id"]

        def _done(res):
            if not self.winfo_exists():
                return
            upd = (res or {}).get("item")
            if upd:
                for idx, it in enumerate(self.items):
                    if it["id"] == upd["id"]:
                        self.items[idx] = upd
                        break
            self.ent_scan.delete(0, "end")
            self._render_tree()
            nxt = next((it for it in self.items if not it.get("is_checked")), None)
            if nxt and self.tree.exists(str(nxt["id"])):
                self.selected_item = nxt
                self.tree.selection_set(str(nxt["id"]))
                self.tree.see(str(nxt["id"]))

        run_in_background(
            lambda: api_client.scan_asset_opname_item(sid, payload),
            on_done=_done,
            on_error=lambda err: self.winfo_exists() and show_error("Gagal Simpan Kondisi", err, parent=self),
            root=self,
        )

    def _open_qr_popup(self):
        if not self.session_data:
            return
        sid = self.session_data["id"]
        tok = self.session_data.get("session_token") or ""
        opname_no = self.session_data.get("opname_no")

        def _task():
            net = api_client.get_server_network_info()
            base_url = (net or {}).get("mobile_asset_opname_url") or f"http://{(net or {}).get('server_ip', '127.0.0.1')}:8000/api/accounting/fixed-assets/opname/mobile"
            full_url = f"{base_url}?session_id={sid}&token={tok}"
            try:
                import qrcode
            except ImportError as exc:
                raise RuntimeError("Pustaka 'qrcode' belum terpasang di Python lokal.") from exc
            img = qrcode.make(full_url).resize((260, 260), Image.Resampling.LANCZOS)
            return full_url, img

        def _done(result):
            if not self.winfo_exists():
                return
            full_url, img = result
            qr_win = tk.Toplevel(self)
            setup_modal_window(qr_win, parent=self, width=420, height=500, title=f"QR Opname Aset: {opname_no}")
            self._qr_img_ref = ImageTk.PhotoImage(img)
            tk.Label(qr_win, text="Scan QR Code dari HP (Wi-Fi LAN Toko):", font=FONT_BOLD, bg=BG_MODAL_CARD, fg=TEXT_PRIMARY, pady=8).pack(fill="x", padx=SP_12, pady=(SP_8, 4))
            tk.Label(qr_win, image=self._qr_img_ref, bg=BG_MODAL_CARD, pady=8).pack(pady=SP_8)
            tk.Label(qr_win, text=f"Token Sesi: {tok}", font=FONT_BOLD, fg=COLOR_PRIMARY, bg=BG_MODAL_CARD, pady=4).pack(fill="x", padx=SP_12)
            ent_url = tk.Entry(qr_win, justify="center")
            ent_url.insert(0, full_url)
            ent_url.configure(state="readonly")
            ent_url.pack(fill="x", padx=SP_12, pady=SP_8)

        run_in_background(
            _task,
            on_done=_done,
            on_error=lambda err: self.winfo_exists() and show_error("Gagal Membuat QR Opname", err, parent=self),
            root=self,
        )

    def _on_finalize(self):
        if not self.session_data:
            return
        dmg = sum(1 for it in self.items if it.get("condition") == "FOUND_DAMAGED")
        miss = sum(1 for it in self.items if it.get("condition") == "MISSING")
        auto_disp = bool(self.var_auto_dispose.get())
        msg = (
            f"Finalisasi sesi {self.session_data.get('opname_no')}?\n\n"
            f"• Aset Rusak: {dmg}\n"
            f"• Aset Hilang: {miss}\n"
            f"• Hapus Buku & Jurnal Otomatis: {'YA (D: 1502/6104, K: 1501)' if auto_disp else 'TIDAK'}"
        )
        if not messagebox.askyesno("Konfirmasi Finalisasi Opname Aset", msg, parent=self):
            return
        sid = self.session_data["id"]
        self.btn_finalize.configure(state="disabled")

        def _done(res):
            if not self.winfo_exists():
                return
            messagebox.showinfo("Opname Aset Selesai", (res or {}).get("message", "Opname selesai."), parent=self)
            if self.on_finalized:
                self.on_finalized()
            self.close_modal()

        def _err(err):
            if self.winfo_exists():
                self.btn_finalize.configure(state="normal")
                show_error("Gagal Finalisasi", err, parent=self)

        run_in_background(
            lambda: api_client.finalize_asset_opname(sid, auto_dispose_missing_damaged=auto_disp),
            on_done=_done,
            on_error=_err,
            root=self,
        )

    def _on_cancel_session(self):
        if not self.session_data:
            return
        if not messagebox.askyesno("Batalkan Sesi", f"Batalkan sesi {self.session_data.get('opname_no')} tanpa mengubah data aktiva?", parent=self):
            return
        sid = self.session_data["id"]

        def _done(res):
            if not self.winfo_exists():
                return
            messagebox.showinfo("Sesi Dibatalkan", (res or {}).get("message", "Dibatalkan."), parent=self)
            self.close_modal()

        run_in_background(
            lambda: api_client.cancel_asset_opname(sid),
            on_done=_done,
            on_error=lambda err: self.winfo_exists() and show_error("Gagal Membatalkan", err, parent=self),
            root=self,
        )

