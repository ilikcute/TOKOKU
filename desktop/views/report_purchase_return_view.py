import tkinter as tk
from tkinter import ttk, messagebox, filedialog
import customtkinter as ctk
from datetime import datetime, timedelta
from desktop.locale_id import get_today_wib, get_now_wib
from desktop.export_helper import export_records_to_csv, export_treeview_to_excel, has_openpyxl
from concurrent.futures import ThreadPoolExecutor

HAS_OPENPYXL = has_openpyxl()

from desktop.styles import (
    BG_DARK_BLUE,
    BG_DARK_PURPLE,
    BG_DARK_RED,
    BG_DARK_TEAL,
    BG_INPUT_MUTED,
    BG_MAIN,
    BG_SIDEBAR_HOVER,
    BG_SURFACE_CARD,
    BORDER_DEFAULT,
    COLOR_CYAN,
    COLOR_GREEN,
    COLOR_PURPLE,
    COLOR_RED,
    COLOR_YELLOW,
    FONT_NAME,
    FONT_SIZE_BODY,
    INPUT_HEIGHT_MD,
    TEXT_MUTED,
    TEXT_ON_DARK,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
    font_px,
    format_rupiah,
    get_zebra_tag,
    scale_dpi,
    setup_treeview_zebra_striping,
)
from desktop.spacing import (
    SP_0,
    SP_8,
    SP_12,
    SP_16,
    SP_4,
)
from desktop.api_client import api_client, run_in_background
from desktop.config import client_config
from desktop.views.datepicker_modal import DatePickerModal
from desktop.views.pagination_helper import TablePaginator
from desktop.views.button_helper import (
    create_btn_primary, create_btn_success, create_btn_secondary, create_btn_outline,
    create_btn_datepicker
)
from desktop.views.modal_helper import StandardModal
from desktop.design_system import (
    build_report_scaffold,
    create_combobox_input,
    create_date_range_input,
    ds_filter_combobox,
    ds_filter_label,
    ds_search_entry,
    make_toolbar_button,
    pack_filter_control,
)
from desktop.views.table_helper import create_scrolled_treeview, sync_tree_empty_state
from desktop.styles import FONT_BOLD, FONT_LABEL, FONT_MICRO, FONT_SECTION, FONT_SMALL
from desktop.styles import FONT_ITALIC


class PurchaseReturnDetailModal(StandardModal):
    """
    Modal Dialog Rincian Dokumen Retur Pembelian ke Supplier (Read-Only).
    Menampilkan detail surat jalan retur, supplier tujuan, dan rincian produk yang dikembalikan.
    """
    def __init__(self, parent, ret_data):
        self.ret_data = ret_data
        ret_no = ret_data.get("return_no", "-")
        super().__init__(
            parent,
            title=f"Rincian Retur Pembelian: {ret_no}",
            subtitle=f"Detail dokumen retur barang ke supplier dan rincian item (No. {ret_no}).",
            width=960,
            height=620,
            resizable=True,
        )
        self._build_ui()

    def _build_ui(self):
        self.btn_cancel.configure(text="Tutup Rincian [Esc]")
        btn_export = create_btn_outline(
            self.bottom_bar, text="Export Detail ke Excel", command=self._export_detail_excel, size="sm"
        )
        btn_export.pack(side="right", padx=(SP_0, SP_8))

        main_frame = tk.Frame(self.card_container, bg=BG_MAIN, padx=SP_12, pady=SP_8)
        main_frame.pack(fill="both", expand=True)

        meta_card = tk.Frame(main_frame, bg=BG_SURFACE_CARD, relief="flat", bd=0, highlightthickness=1, highlightbackground=BORDER_DEFAULT)
        meta_card.pack(fill="x", pady=(SP_0, SP_12))

        meta_grid = tk.Frame(meta_card, bg=BG_SURFACE_CARD, padx=SP_16, pady=SP_12)
        meta_grid.pack(fill="x")
        meta_grid.columnconfigure(1, weight=1)
        meta_grid.columnconfigure(3, weight=1)

        # Row 1
        tk.Label(meta_grid, text="Nomor Dokumen Retur:", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).grid(row=0, column=0, sticky="w", pady=SP_4)
        tk.Label(meta_grid, text=self.ret_data.get("return_no", "-"), font=FONT_LABEL, fg=COLOR_CYAN, bg=BG_SURFACE_CARD).grid(row=0, column=1, sticky="w", padx=SP_8, pady=SP_4)

        tk.Label(meta_grid, text="Tanggal Retur:", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).grid(row=0, column=2, sticky="w", pady=SP_4)
        tk.Label(meta_grid, text=self.ret_data.get("return_date", "-"), font=FONT_MICRO, fg=TEXT_PRIMARY, bg=BG_SURFACE_CARD).grid(row=0, column=3, sticky="w", padx=SP_8, pady=SP_4)

        # Row 2
        tk.Label(meta_grid, text="Supplier Tujuan:", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).grid(row=1, column=0, sticky="w", pady=SP_4)
        tk.Label(meta_grid, text=f"{self.ret_data.get('supplier_name', '-')} ({self.ret_data.get('supplier_code', '-')})", font=FONT_LABEL, fg=TEXT_PRIMARY, bg=BG_SURFACE_CARD).grid(row=1, column=1, sticky="w", padx=SP_8, pady=SP_4)

        tk.Label(meta_grid, text="Rujukan Penerimaan (BPB):", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).grid(row=1, column=2, sticky="w", pady=SP_4)
        tk.Label(meta_grid, text=self.ret_data.get("receipt_no", "-"), font=FONT_MICRO, fg=COLOR_YELLOW, bg=BG_SURFACE_CARD).grid(row=1, column=3, sticky="w", padx=SP_8, pady=SP_4)

        # Row 3
        tk.Label(meta_grid, text="Petugas Input:", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).grid(row=2, column=0, sticky="w", pady=SP_4)
        tk.Label(meta_grid, text=self.ret_data.get("processed_by", "-"), font=FONT_MICRO, fg=TEXT_PRIMARY, bg=BG_SURFACE_CARD).grid(row=2, column=1, sticky="w", padx=SP_8, pady=SP_4)

        tk.Label(meta_grid, text="Alasan Utama:", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).grid(row=2, column=2, sticky="w", pady=SP_4)
        tk.Label(meta_grid, text=self.ret_data.get("reason", "-"), font=FONT_ITALIC, fg=COLOR_RED, bg=BG_SURFACE_CARD).grid(row=2, column=3, sticky="w", padx=SP_8, pady=SP_4)

        # Product Table Card
        prod_card = tk.Frame(main_frame, bg=BG_SURFACE_CARD, relief="flat", bd=0, highlightthickness=1, highlightbackground=BORDER_DEFAULT)
        prod_card.pack(fill="both", expand=True)

        p_inner = tk.Frame(prod_card, bg=BG_SURFACE_CARD, padx=SP_16, pady=SP_12)
        p_inner.pack(fill="both", expand=True)

        tk.Label(p_inner, text="Daftar Barang yang Diretur ke Supplier", font=FONT_LABEL, fg=COLOR_CYAN, bg=BG_SURFACE_CARD).pack(anchor="w", pady=(SP_0, SP_8))

        cols = ("no", "name", "barcode", "qty", "unit", "price", "subtotal", "reason")
        tree = ttk.Treeview(p_inner, columns=cols, show="headings", height=7)
        tree.heading("no", text="No")
        tree.heading("name", text="Deskripsi Produk")
        tree.heading("barcode", text="Barcode / SKU")
        tree.heading("qty", text="Qty Retur")
        tree.heading("unit", text="Satuan")
        tree.heading("price", text="Harga Beli (Rp)")
        tree.heading("subtotal", text="Subtotal Retur (Rp)")
        tree.heading("reason", text="Alasan Item")

        tree.column("no", width=35, anchor="center")
        tree.column("name", width=220, anchor="w")
        tree.column("barcode", width=110, anchor="center")
        tree.column("qty", width=70, anchor="e")
        tree.column("unit", width=65, anchor="center")
        tree.column("price", width=115, anchor="e")
        tree.column("subtotal", width=125, anchor="e")
        tree.column("reason", width=130, anchor="w")

        tree_box = tk.Frame(p_inner, bg=BG_SURFACE_CARD)
        tree_box.pack(fill="both", expand=True)

        scroll_y = ttk.Scrollbar(tree_box, orient="vertical", command=tree.yview)
        scroll_x = ttk.Scrollbar(tree_box, orient="horizontal", command=tree.xview)
        tree.configure(yscrollcommand=scroll_y.set, xscrollcommand=scroll_x.set)
        setup_treeview_zebra_striping(tree)

        scroll_x.pack(side="bottom", fill="x")
        tree.pack(side="left", fill="both", expand=True)
        scroll_y.pack(side="right", fill="y")

        items = self.ret_data.get("items", [])
        for idx, item in enumerate(items, start=1):
            tree.insert("", "end", values=(
                idx,
                item.get("product_name", "-"),
                item.get("barcode", "-"),
                (f"{int(float(item.get('return_qty', 0) or 0)):,}".replace(",", ".") if float(item.get('return_qty', 0) or 0).is_integer() else f"{float(item.get('return_qty', 0) or 0):g}"),
                item.get("unit", "PCS"),
                format_rupiah(item.get("buy_price", 0.0)),
                format_rupiah(item.get("subtotal", 0.0)),
                item.get("reason", "-")
            ), tags=(get_zebra_tag(idx - 1),))

        # Total Card
        tot_card = tk.Frame(p_inner, bg=BG_INPUT_MUTED, padx=SP_12, pady=SP_8, relief="flat", bd=0, highlightthickness=1, highlightbackground=BORDER_DEFAULT)
        tot_card.pack(fill="x", pady=(SP_8, SP_0))

        tot_amount = float(self.ret_data.get("total_amount", sum(float(i.get("subtotal", 0.0)) for i in items)) or 0.0)
        tax_amount = float(self.ret_data.get("tax_amount", 0.0) or 0.0)
        tax_pct = float(self.ret_data.get("tax_percent", 0.0) or 0.0)
        grand_total = float(self.ret_data.get("grand_total", tot_amount + tax_amount) or (tot_amount + tax_amount))

        if tax_amount > 0:
            tk.Label(tot_card, text=f"DPP: {format_rupiah(tot_amount)}  |  PPN Masukan Retur ({tax_pct:g}%): {format_rupiah(tax_amount)}", font=FONT_LABEL, fg=TEXT_MUTED, bg=BG_INPUT_MUTED).pack(side="left")
            tk.Label(tot_card, text=f"GRAND TOTAL: {format_rupiah(grand_total)}", font=FONT_LABEL, fg=COLOR_GREEN, bg=BG_INPUT_MUTED).pack(side="right")
        else:
            tk.Label(tot_card, text="TOTAL NILAI DOKUMEN RETUR PEMBELIAN:", font=FONT_LABEL, fg=TEXT_PRIMARY, bg=BG_INPUT_MUTED).pack(side="left")
            tk.Label(tot_card, text=format_rupiah(tot_amount), font=FONT_BOLD, fg=COLOR_GREEN, bg=BG_INPUT_MUTED).pack(side="right")

    def _export_detail_excel(self):
        items = self.ret_data.get("items", [])
        if not items:
            messagebox.showinfo("Export", "Daftar barang retur kosong!", parent=self)
            return

        if not HAS_OPENPYXL:
            messagebox.showwarning("Info", "Library openpyxl tidak tersedia.", parent=self)
            return

        ret_no = self.ret_data.get("return_no", "RET")
        filename = filedialog.asksaveasfilename(
            parent=self,
            title="Simpan Detail Retur Pembelian",
            defaultextension=".xlsx",
            filetypes=[("Excel Workbook", "*.xlsx")],
            initialfile=f"Detail_Retur_{ret_no}_{get_now_wib().strftime('%Y%m%d')}.xlsx"
        )
        if not filename:
            return

        ret_data = dict(self.ret_data)
        items_list = list(items)

        def _bg_task():
            headers = ["No", "Deskripsi Produk", "Barcode", "Qty Retur", "Satuan", "Harga Beli (Rp)", "Subtotal Retur (Rp)", "Alasan"]
            rows = [
                [
                    idx,
                    item.get("product_name", "-"),
                    item.get("barcode", "-"),
                    item.get("return_qty", 0),
                    item.get("unit", "PCS"),
                    item.get("buy_price", 0.0),
                    item.get("subtotal", 0.0),
                    item.get("reason", "-")
                ]
                for idx, item in enumerate(items_list, start=1)
            ]
            export_treeview_to_excel(
                filepath=filename,
                title=f"Detail Retur {ret_no}",
                headers=headers,
                rows=rows
            )
            return filename

        def _on_done(res):
            if res:
                messagebox.showinfo("Export Sukses", f"File berhasil disimpan ke:\n{res}", parent=self)

        def _on_error(err):
            messagebox.showerror("Export Gagal", f"Gagal mengekspor: {err}", parent=self)

        run_in_background(_bg_task, on_done=_on_done, on_error=_on_error, root=self, channel="report_purchase_return_view:bg_1")


class ReportPurchaseReturnView(tk.Frame):
    """
    📊 View Laporan Retur Pembelian ke Supplier (Purchase Return Report)
    Fitur:
    - 3 KPI Ringkasan: Total Dokumen Retur, Total Barang Diretur, Total Nilai Retur (Rp).
    - Filter Rentang Tanggal dengan DatePickerModal.
    - Filter Supplier & Pencarian Cepat.
    - Tabel Interaktif dengan Zebra Striping & Pagination.
    - Double Click untuk Membuka PurchaseReturnDetailModal.
    - Ekspor Laporan Resmi ke Excel (.xlsx) dan CSV.
    """
    def __init__(self, parent, main_app):
        super().__init__(parent, bg=BG_MAIN)
        self.main_app = main_app

        self.returns_data = []
        self.filtered_data = []
        self.suppliers = []
        self.is_loading = False

        self._build_ui()

    def _build_ui(self):
        self._scaffold = build_report_scaffold(
            self,
            kpi_specs=[
                ("total_count", "Total Dokumen Retur", "0 Dokumen"),
                ("total_qty", "Total Kuantitas Diretur", "0 Unit / PCS"),
                ("total_amount", "Total DPP Retur", "Rp 0"),
                ("total_tax", "PPN Masukan Diretur", "Rp 0"),
            ],
            export_actions=[
                ("Ekspor CSV", self._export_csv),
                ("Ekspor Excel", self._export_excel),
            ],
        )
        self.kpi_cards = self._scaffold.kpi_labels
        self.btn_export_csv = self._scaffold.export_buttons["Ekspor CSV"]
        self.btn_export_excel = self._scaffold.export_buttons["Ekspor Excel"]
        self._scaffold.set_exports_enabled(False)

        # Baris 1 kiri: Periode + Preset (Hari Ini, Bulan Ini, Bulan Lalu)
        r1_left = self._scaffold.filter_row1_left
        tk.Label(
            r1_left, text="Periode:", font=font_px(FONT_SIZE_BODY, "bold"),
            fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD,
        ).pack(side="left", padx=(SP_0, scale_dpi(SP_8)))

        self.date_range_bar, self.ent_start_date, self.ent_end_date = create_date_range_input(
            r1_left,
            start_value=(get_today_wib() - timedelta(days=30)).strftime("%Y-%m-%d"),
            end_value=get_today_wib().strftime("%Y-%m-%d"),
            presets=[
                ("Hari Ini", self._set_today),
                ("Bulan Ini", self._set_this_month),
                ("Bulan Lalu", self._set_last_month),
            ],
            bg=BG_SURFACE_CARD,
        )
        self.date_range_bar.pack(side="left")

        # Baris 2: Supplier, Cari, Tampilkan (primary), Reset
        r2 = self._scaffold.filter_row2
        tk.Label(
            r2, text="Supplier:", font=font_px(FONT_SIZE_BODY, "bold"),
            fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD,
        ).pack(side="left", padx=(SP_0, scale_dpi(SP_8)))
        supp_wrap, self.cb_supplier = create_combobox_input(
            r2, values=["Semua Supplier"], height=INPUT_HEIGHT_MD, bg=BG_SURFACE_CARD,
        )
        self.cb_supplier.current(0)
        self.cb_supplier.bind("<<ComboboxSelected>>", lambda _e: self.load_data(reset_page=True))
        supp_wrap.configure(width=scale_dpi(200))
        supp_wrap.pack(side="left", padx=(SP_0, scale_dpi(SP_12)))

        tk.Label(
            r2, text="Cari:", font=font_px(FONT_SIZE_BODY, "bold"),
            fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD,
        ).pack(side="left", padx=(SP_0, scale_dpi(SP_8)))
        self.ent_search = pack_filter_control(
            r2,
            ds_search_entry,
            placeholder_text="No. Retur / BPB / Supplier...",
            width_px=240,
            height=INPUT_HEIGHT_MD,
            gap=SP_16,
            command=lambda: self.load_data(reset_page=True),
        )

        self.btn_show = make_toolbar_button(
            r2, create_btn_primary, text="Tampilkan", command=self.load_data,
            bg=BG_SURFACE_CARD, height=INPUT_HEIGHT_MD, padx=SP_16, gap=SP_8, size="md",
        )
        self.btn_reset = make_toolbar_button(
            r2, create_btn_secondary, text="Reset", command=self._reset_filters,
            bg=BG_SURFACE_CARD, height=INPUT_HEIGHT_MD, padx=SP_16, gap=0, size="md",
        )

        # Pagination (dipasang side="bottom" sebelum Treeview)
        self.paginator = TablePaginator(
            self._scaffold.table_card,
            on_page_changed_callback=lambda: self.load_data(reset_page=False),
            page_size=25,
            bg=BG_SURFACE_CARD,
            fg=TEXT_PRIMARY,
        )
        self._scaffold.mount_paginator(self.paginator)

        # Tabel data seragam (zebra + font 14 regular + scrollbar aman)
        columns_spec = (
            ("no", "No", 42, "center"),
            ("return_no", "No. Retur Pembelian", 160, "w"),
            ("date", "Tanggal Retur", 105, "center"),
            ("receipt_no", "Ref. BPB / LPB", 145, "center"),
            ("supplier_name", "Nama Supplier", 190, "w"),
            ("total_qty", "Total Qty", 85, "e"),
            ("total_amount", "DPP (Rp)", 120, "e"),
            ("tax_amount", "PPN Retur (Rp)", 120, "e"),
            ("grand_total", "Grand Total (Rp)", 125, "e"),
            ("reason", "Alasan Retur", 150, "w"),
            ("processed_by", "Petugas", 110, "w"),
        )
        self.tree = create_scrolled_treeview(
            self._scaffold.table_frame,
            columns_spec=columns_spec,
            selectmode="browse",
        )
        self.tree.bind(
            "<Double-1>",
            lambda e: self._on_row_double_click() if self.tree.identify_region(e.x, e.y) == "cell" and self.tree.selection() else None,
        )

    def _open_datepicker(self, target_entry, companion_entry=None):
        try:
            curr_str = target_entry.get().strip()
            curr_val = datetime.strptime(curr_str, "%Y-%m-%d").date()
        except Exception:
            curr_val = get_today_wib()

        def _on_select(chosen_date):
            target_entry.delete(0, "end")
            target_entry.insert(0, chosen_date.strftime("%Y-%m-%d"))

        DatePickerModal(self, initial_date=curr_val, on_select=_on_select, companion_entry=companion_entry, max_range_days=31)

    def _set_today(self):
        today_s = get_today_wib().strftime("%Y-%m-%d")
        self.ent_start_date.delete(0, "end")
        self.ent_start_date.insert(0, today_s)
        self.ent_end_date.delete(0, "end")
        self.ent_end_date.insert(0, today_s)
        self.load_data()

    def _set_this_month(self):
        today = get_today_wib()
        self.ent_start_date.delete(0, "end")
        self.ent_start_date.insert(0, today.replace(day=1).strftime("%Y-%m-%d"))
        self.ent_end_date.delete(0, "end")
        self.ent_end_date.insert(0, today.strftime("%Y-%m-%d"))
        self.load_data()

    def _set_last_month(self):
        today = get_today_wib()
        last_prev = today.replace(day=1) - timedelta(days=1)
        first_prev = last_prev.replace(day=1)
        self.ent_start_date.delete(0, "end")
        self.ent_start_date.insert(0, first_prev.strftime("%Y-%m-%d"))
        self.ent_end_date.delete(0, "end")
        self.ent_end_date.insert(0, last_prev.strftime("%Y-%m-%d"))
        self.load_data()

    def _reset_filters(self):
        self.ent_start_date.delete(0, "end")
        self.ent_start_date.insert(0, (get_today_wib() - timedelta(days=30)).strftime("%Y-%m-%d"))
        self.ent_end_date.delete(0, "end")
        self.ent_end_date.insert(0, get_today_wib().strftime("%Y-%m-%d"))
        self.cb_supplier.current(0)
        self.ent_search.delete(0, "end")
        self.load_data()

    def load_data(self, reset_page=True, force=False):
        if self.is_loading:
            return
        self.is_loading = True
        self._scaffold.set_exports_enabled(False)
        self.paginator.set_loading(True)
        if reset_page:
            self.paginator.current_page = 1

        store_id = client_config.get("store_id", 1)
        start_d = self.ent_start_date.get().strip() or None
        end_d = self.ent_end_date.get().strip() or None
        q = self.ent_search.get().strip() or None

        sel_supp = self.cb_supplier.get()
        supp_id = None
        if sel_supp and sel_supp != "Semua Supplier":
            try:
                supp_id = int(sel_supp.split("-")[0].strip())
            except Exception:
                supp_id = None

        page = self.paginator.current_page
        eff_limit = None if self.paginator.current_page_size_str == "Semua" else self.paginator.page_size

        def _task():
            # Ketiga data diambil paralel; get_suppliers() di-cache (TTL 60s).
            with ThreadPoolExecutor(max_workers=3) as pool:
                f_supps = pool.submit(api_client.get_suppliers)
                f_page = pool.submit(
                    api_client.get_purchase_returns,
                    store_id=store_id, supplier_id=supp_id, start_date=start_d, end_date=end_d,
                    q=q, page=page, limit=eff_limit,
                )
                f_summary = pool.submit(
                    api_client.get_purchase_returns,
                    store_id=store_id, supplier_id=supp_id, start_date=start_d, end_date=end_d,
                    q=q, summary=True,
                )
                return f_supps.result() or [], f_page.result() or {}, f_summary.result() or {}

        def _on_success(res):
            if not self.winfo_exists():
                return
            self.is_loading = False
            supps, page_resp, summary = res
            self.suppliers = supps or []
            if isinstance(page_resp, dict):
                self.returns_data = page_resp.get("items") or []
                self.total_count = page_resp.get("total_count") or len(self.returns_data)
            elif isinstance(page_resp, list):
                self.returns_data = page_resp
                self.total_count = len(self.returns_data)
            else:
                self.returns_data = []
                self.total_count = 0
            self.filtered_data = self.returns_data

            # Populate supplier combobox if needed
            s_vals = ["Semua Supplier"] + [f"{s['id']} - {s['name']}" for s in self.suppliers]
            curr_supp = self.cb_supplier.get()
            self.cb_supplier["values"] = s_vals
            if curr_supp in s_vals:
                self.cb_supplier.set(curr_supp)
            else:
                self.cb_supplier.current(0)

            self.paginator.set_loading(False)
            self._update_kpi(summary or {})
            self._render_table_page()

        def _on_error(err):
            self.is_loading = False
            if self.winfo_exists():
                self.paginator.set_loading(False)
                self._scaffold.set_exports_enabled(bool(self.filtered_data))
                messagebox.showerror("Error", f"Gagal memuat data retur pembelian: {err}", parent=self)

        run_in_background(_task, on_done=_on_success, on_error=_on_error, root=self, channel="report_purchase_return_view:bg_2")

    def apply_filter(self):
        self.load_data(reset_page=True)

    def _update_kpi(self, summary):
        tot_count = int(summary.get("total_count", len(self.filtered_data)) or 0)
        tot_qty = float(summary.get("total_qty", 0) or 0)
        tot_amount = float(summary.get("total_amount", 0.0) or 0.0)
        tot_tax = float(summary.get("total_tax_amount", 0.0) or 0.0)

        self.kpi_cards["total_count"].configure(text=f"{tot_count:,} Dokumen".replace(",", "."))
        tot_qty_str = f"{int(tot_qty):,}".replace(",", ".") if float(tot_qty).is_integer() else f"{tot_qty:g}"
        self.kpi_cards["total_qty"].configure(text=f"{tot_qty_str} Unit / PCS")
        self.kpi_cards["total_amount"].configure(text=format_rupiah(tot_amount))
        self.kpi_cards["total_tax"].configure(text=format_rupiah(tot_tax))

    def _render_table_page(self):
        for row in self.tree.get_children():
            self.tree.delete(row)

        if self.paginator.current_page_size_str == "Semua":
            base_num = 0
        else:
            base_num = (self.paginator.current_page - 1) * self.paginator.page_size

        for idx, ret in enumerate(self.filtered_data):
            items = ret.get("items", [])
            total_qty = sum(float(it.get("return_qty", 0)) for it in items)
            tot_amt = float(ret.get("total_amount", 0.0) or 0.0)
            tax_amt = float(ret.get("tax_amount", 0.0) or 0.0)
            g_tot = float(ret.get("grand_total", tot_amt + tax_amt) or (tot_amt + tax_amt))

            self.tree.insert("", "end", iid=str(ret.get("id")), values=(
                base_num + idx + 1,
                ret.get("return_no", "-"),
                ret.get("return_date", "-"),
                ret.get("receipt_no", "-"),
                ret.get("supplier_name", "-"),
                (f"{int(total_qty):,}".replace(",", ".") if float(total_qty).is_integer() else f"{total_qty:g}"),
                format_rupiah(tot_amt),
                format_rupiah(tax_amt) if tax_amt > 0 else "-",
                format_rupiah(g_tot),
                ret.get("reason", "-"),
                ret.get("processed_by", "-")
            ), tags=(get_zebra_tag(idx),))
        self.paginator.update_pagination(getattr(self, "total_count", len(self.filtered_data)))
        self._scaffold.set_exports_enabled(bool(self.filtered_data))
        sync_tree_empty_state(
            self.tree,
            title="Belum ada data retur pembelian",
            subtitle="Ubah periode, supplier, atau kata kunci lalu klik Tampilkan.",
        )


    def _on_row_double_click(self):
        sel = self.tree.selection()
        if not sel:
            return
        row_id = sel[0]
        ret_obj = next((r for r in self.filtered_data if str(r.get("id")) == str(row_id)), None)
        if ret_obj:
            PurchaseReturnDetailModal(self, ret_obj)

    def _get_filter_params(self):
        store_id = client_config.get("store_id") or 1
        start_d = self.ent_start_date.get().strip() or None
        end_d = self.ent_end_date.get().strip() or None
        q = self.ent_search.get().strip() or None
        sel_supp = self.cb_supplier.get()
        supp_id = None
        if sel_supp and sel_supp != "Semua Supplier":
            try:
                supp_id = int(sel_supp.split("-")[0].strip())
            except Exception:
                supp_id = None
        return {"store_id": store_id, "supplier_id": supp_id, "start_date": start_d, "end_date": end_d, "q": q}

    def _export_excel(self):
        if not self.filtered_data:
            messagebox.showinfo("Export", "Tidak ada data retur untuk diekspor!", parent=self)
            return

        if not HAS_OPENPYXL:
            messagebox.showwarning(
                "Info", "Library openpyxl tidak tersedia, beralih ke format CSV.", parent=self
            )
            self._export_csv()
            return

        filename = filedialog.asksaveasfilename(
            parent=self,
            title="Simpan Laporan Retur Pembelian",
            defaultextension=".xlsx",
            filetypes=[("Excel Workbook", "*.xlsx")],
            initialfile=f"Laporan_Retur_Pembelian_{get_now_wib().strftime('%Y%m%d_%H%M%S')}.xlsx"
        )
        if not filename:
            return

        filter_params = self._get_filter_params()

        def _bg_task():
            full = api_client.get_all_purchase_returns(**filter_params)
            if not full:
                return {"empty": True}

            headers = [
                "No", "No. Retur", "Tanggal Retur", "Ref. BPB / LPB", "Nama Supplier",
                "Total Qty", "DPP (Rp)", "PPN Retur (Rp)", "Grand Total (Rp)", "Alasan Retur", "Petugas"
            ]
            rows = []
            for idx, r in enumerate(full, start=1):
                items = r.get("items", [])
                tot_qty = sum(float(it.get("return_qty", 0)) for it in items)
                tot_amt = float(r.get("total_amount", 0.0) or 0.0)
                tax_amt = float(r.get("tax_amount", 0.0) or 0.0)
                g_tot = float(r.get("grand_total", tot_amt + tax_amt) or (tot_amt + tax_amt))
                rows.append([
                    idx,
                    r.get("return_no", "-"),
                    r.get("return_date", "-"),
                    r.get("receipt_no", "-"),
                    r.get("supplier_name", "-"),
                    tot_qty,
                    tot_amt,
                    tax_amt,
                    g_tot,
                    r.get("reason", "-"),
                    r.get("processed_by", "-")
                ])
            export_treeview_to_excel(
                filepath=filename,
                title="Laporan Retur Pembelian",
                headers=headers,
                rows=rows
            )
            return {"empty": False, "filename": filename}

        def _on_done(res):
            if not self.winfo_exists() or not res:
                return
            if res.get("empty"):
                messagebox.showinfo("Export", "Tidak ada data retur untuk dieskpor!", parent=self)
            else:
                messagebox.showinfo("Export Sukses", f"Laporan berhasil disimpan ke:\n{res.get('filename')}", parent=self)

        def _on_error(err):
            if not self.winfo_exists():
                return
            messagebox.showerror("Export Gagal", f"Gagal mengekspor Excel: {err}", parent=self)

        run_in_background(_bg_task, on_done=_on_done, on_error=_on_error, root=self, channel="report_purchase_return_view:bg_3")

    def _export_csv(self):
        if not self.filtered_data:
            messagebox.showinfo("Export", "Tidak ada data retur untuk diekspor!", parent=self)
            return

        filename = filedialog.asksaveasfilename(
            parent=self,
            title="Simpan Laporan Retur Pembelian (CSV)",
            defaultextension=".csv",
            filetypes=[("CSV Files", "*.csv")],
            initialfile=f"Laporan_Retur_Pembelian_{get_now_wib().strftime('%Y%m%d_%H%M%S')}.csv"
        )
        if not filename:
            return

        filter_params = self._get_filter_params()

        def _bg_task():
            full = api_client.get_all_purchase_returns(**filter_params)
            if not full:
                return False
            headers = [
                "No", "No. Retur", "Tanggal Retur", "Ref. BPB / LPB", "Nama Supplier",
                "Total Qty", "DPP (Rp)", "PPN Retur (Rp)", "Grand Total (Rp)", "Alasan Retur", "Petugas"
            ]
            rows = []
            for idx, r in enumerate(full, start=1):
                items = r.get("items", [])
                tot_qty = sum(float(it.get("return_qty", 0)) for it in items)
                tot_amt = float(r.get("total_amount", 0.0) or 0.0)
                tax_amt = float(r.get("tax_amount", 0.0) or 0.0)
                g_tot = float(r.get("grand_total", tot_amt + tax_amt) or (tot_amt + tax_amt))
                rows.append([
                    idx,
                    r.get("return_no", "-"),
                    r.get("return_date", "-"),
                    r.get("receipt_no", "-"),
                    r.get("supplier_name", "-"),
                    tot_qty,
                    tot_amt,
                    tax_amt,
                    g_tot,
                    r.get("reason", "-"),
                    r.get("processed_by", "-")
                ])
            export_records_to_csv(filename, headers, rows)
            return True

        def _on_done(ok):
            if not self.winfo_exists():
                return
            if not ok:
                messagebox.showinfo("Export", "Tidak ada data retur untuk diekspor!", parent=self)
                return
            messagebox.showinfo("Export Sukses", f"Laporan CSV berhasil disimpan ke:\n{filename}", parent=self)

        def _on_error(err):
            if not self.winfo_exists():
                return
            messagebox.showerror("Export Gagal", f"Gagal mengekspor CSV: {err}", parent=self)

        run_in_background(_bg_task, on_done=_on_done, on_error=_on_error, root=self, channel="report_purchase_return_view:bg_4")
