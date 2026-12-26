import tkinter as tk
from tkinter import ttk, messagebox, filedialog
import customtkinter as ctk
from datetime import timedelta
from desktop.locale_id import get_today_wib, get_now_wib
from desktop.export_helper import sanitize_csv_cell, has_openpyxl, load_openpyxl
from concurrent.futures import ThreadPoolExecutor

HAS_OPENPYXL = has_openpyxl()

from desktop.styles import (
    BG_INFO_CONTAINER,
    BG_INPUT_MUTED,
    BG_MAIN,
    BG_PURPLE_CONTAINER,
    BG_SIDEBAR_HOVER,
    BG_SUCCESS_LIGHT,
    BG_SURFACE_CARD,
    BG_WARNING_CONTAINER,
    BORDER_DEFAULT,
    COLOR_BLUE,
    COLOR_CYAN,
    COLOR_GREEN,
    COLOR_PRIMARY,
    COLOR_PURPLE,
    COLOR_YELLOW,
    FONT_NAME,
    FONT_SMALL,
    TEXT_MUTED,
    TEXT_ON_DARK,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
    format_rupiah,
    get_zebra_tag,
    setup_treeview_zebra_striping,
)
from desktop.spacing import (
    SP_0,
    SP_10,
    SP_12,
    SP_16,
    SP_2,
    SP_4,
    SP_6,
    SP_8,
)
from desktop.design_system import ds_filter_combobox, ds_filter_label, ds_search_entry
from desktop.api_client import api_client, run_in_background
from desktop.config import client_config
from desktop.views.datepicker_modal import DatePickerModal
from desktop.views.pagination_helper import TablePaginator
from desktop.views.view_mixins import KPICardMixin
from desktop.views.modal_helper import StandardModal
from desktop.views.button_helper import (
    create_btn_primary,
    create_btn_secondary,
    create_btn_success,
    create_btn_outline,
    create_btn_datepicker,
)
from desktop.design_system import auto_wrap_label
from desktop.styles import FONT_BOLD, FONT_LABEL, FONT_MICRO


class BPBDetailModal(StandardModal):
    """
    Modal Dialog Rincian Dokumen BPB / LPB (Read-Only)
    Menampilkan detail lengkap surat jalan, supplier, dan daftar produk yang diterima.
    """
    def __init__(self, parent, gr_data):
        self.gr_data = gr_data
        rcpt_no = gr_data.get("receipt_no", "-")
        super().__init__(
            parent,
            title=f"Bukti Penerimaan Barang (BPB): {rcpt_no}",
            subtitle=f"Detail surat jalan, supplier, pajak masukan, dan daftar barang diterima (No. {rcpt_no}).",
            width=980,
            height=620,
            resizable=True,
        )
        self._build_ui()

    def _build_ui(self):
        self.btn_cancel.configure(text="Tutup Rincian [Esc]")
        btn_export = create_btn_outline(
            self.bottom_bar, text="Export Excel",
            command=self._export_detail_excel, size="sm"
        )
        btn_export.pack(side="right", padx=(SP_0, SP_10))

        main_frame = tk.Frame(self.card_container, bg=BG_MAIN, padx=SP_12, pady=SP_10)
        main_frame.pack(fill="both", expand=True)

        # Meta Info Card (Structured 4-Column Grid)
        meta_card = tk.Frame(main_frame, bg=BG_SURFACE_CARD, relief="flat", bd=0, highlightthickness=1, highlightbackground=BORDER_DEFAULT)
        meta_card.pack(fill="x", pady=(SP_0, SP_10))

        meta_grid = tk.Frame(meta_card, bg=BG_SURFACE_CARD, padx=SP_16, pady=SP_12)
        meta_grid.pack(fill="x")

        meta_grid.columnconfigure(1, weight=1)
        meta_grid.columnconfigure(3, weight=1)

        subtotal_val = float(self.gr_data.get("total_amount", 0) or 0)
        dpp_val = float(self.gr_data.get("dpp", 0) or 0)
        tax_amt_val = float(self.gr_data.get("tax_amount", 0) or 0)
        tax_pct_val = float(self.gr_data.get("tax_percent", 0) or 0)
        grand_total_val = subtotal_val + tax_amt_val

        # Row 0
        self._add_grid_field(meta_grid, 0, 0, "No. BPB / LPB:", self.gr_data.get("receipt_no", "-"), is_bold=True, fg_val=COLOR_BLUE)
        self._add_grid_field(meta_grid, 0, 2, "Supplier:", f"{self.gr_data.get('supplier_name', '-')} ({self.gr_data.get('supplier_code', '-')})", is_bold=True)

        # Row 1
        self._add_grid_field(meta_grid, 1, 0, "Tanggal Terima:", self.gr_data.get("receipt_date", "-"))
        self._add_grid_field(meta_grid, 1, 2, "No. Surat Jalan / Faktur:", self.gr_data.get("delivery_note_no", "-"))

        # Row 2
        self._add_grid_field(meta_grid, 2, 0, "No. PO Referensi:", self.gr_data.get("po_no", "-"))
        self._add_grid_field(meta_grid, 2, 2, "Gudang / Cabang:", self.gr_data.get("store_name", "-"))

        # Row 3
        self._add_grid_field(meta_grid, 3, 0, "Penerima Barang:", self.gr_data.get("received_by", "-"))
        if tax_amt_val > 0 or dpp_val > 0:
            self._add_grid_field(meta_grid, 3, 2, "Subtotal Barang:", format_rupiah(subtotal_val), is_bold=True)
            # Row 4
            self._add_grid_field(meta_grid, 4, 0, "DPP (Kena Pajak):", format_rupiah(dpp_val), is_bold=True)
            self._add_grid_field(meta_grid, 4, 2, f"PPN Masukan ({tax_pct_val:g}%):", format_rupiah(tax_amt_val), is_bold=True, fg_val=COLOR_BLUE)
            # Row 5
            self._add_grid_field(meta_grid, 5, 0, "Status Pajak:", "Supplier PKP (Faktur Pajak)", fg_val=COLOR_GREEN)
            self._add_grid_field(meta_grid, 5, 2, "Total Tagihan (Grand Total):", format_rupiah(grand_total_val), is_bold=True, fg_val=COLOR_GREEN)
            next_row = 6
        else:
            self._add_grid_field(meta_grid, 3, 2, "Total Pembelian (Non-PKP):", format_rupiah(subtotal_val), is_bold=True, fg_val=COLOR_GREEN)
            next_row = 4

        # Notes if present
        notes_val = self.gr_data.get("notes")
        if notes_val and notes_val != "-":
            self._add_grid_field(meta_grid, next_row, 0, "Catatan Dokumen:", notes_val, span_val=3)

        # Items Table Card
        table_card = tk.Frame(main_frame, bg=BG_SURFACE_CARD, relief="flat", bd=0, highlightthickness=1, highlightbackground=BORDER_DEFAULT)
        table_card.pack(fill="both", expand=True)

        tk.Label(
            table_card, text="DAFTAR BARANG YANG DITERIMA (READ-ONLY)",
            font=FONT_LABEL, fg=COLOR_CYAN, bg=BG_SURFACE_CARD,
padx=SP_16, pady=SP_8
        ).pack(anchor="w")

        tbl_box = tk.Frame(table_card, bg=BG_SURFACE_CARD, padx=SP_12)
        tbl_box.pack(fill="both", expand=True, pady=(SP_0, SP_8))
        tbl_box.grid_rowconfigure(0, weight=1)
        tbl_box.grid_columnconfigure(0, weight=1)

        cols = ("no", "barcode", "name", "qty", "unit", "price", "subtotal", "batch", "exp", "rack", "notes")
        self.tree = ttk.Treeview(tbl_box, columns=cols, show="headings", selectmode="browse")
        
        self.tree.heading("no", text="#")
        self.tree.heading("barcode", text="Barcode SKU")
        self.tree.heading("name", text="Nama Produk / Barang")
        self.tree.heading("qty", text="Qty Terima")
        self.tree.heading("unit", text="Satuan")
        self.tree.heading("price", text="Harga Beli (Rp)")
        self.tree.heading("subtotal", text="Subtotal (Rp)")
        self.tree.heading("batch", text="No. Batch")
        self.tree.heading("exp", text="Kedaluwarsa")
        self.tree.heading("rack", text="Lokasi Rak Simpan")
        self.tree.heading("notes", text="Catatan Item")

        self.tree.column("no", width=35, anchor="center")
        self.tree.column("barcode", width=120, anchor="w")
        self.tree.column("name", width=200, anchor="w")
        self.tree.column("qty", width=70, anchor="e")
        self.tree.column("unit", width=55, anchor="center")
        self.tree.column("price", width=105, anchor="e")
        self.tree.column("subtotal", width=115, anchor="e")
        self.tree.column("batch", width=85, anchor="center")
        self.tree.column("exp", width=90, anchor="center")
        self.tree.column("rack", width=100, anchor="w")
        self.tree.column("notes", width=110, anchor="w")

        scroll_y = ttk.Scrollbar(tbl_box, orient="vertical", command=self.tree.yview)
        scroll_x = ttk.Scrollbar(tbl_box, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=scroll_y.set, xscrollcommand=scroll_x.set)
        setup_treeview_zebra_striping(self.tree)

        self.tree.grid(row=0, column=0, sticky="nsew")
        scroll_y.grid(row=0, column=1, sticky="ns")
        scroll_x.grid(row=1, column=0, sticky="ew")

        # Populate rows
        items = self.gr_data.get("items", [])
        total_qty = 0
        for idx, itm in enumerate(items, 1):
            qty = itm.get("received_qty", 0)
            total_qty += qty
            self.tree.insert("", "end", values=(
                idx,
                itm.get("barcode", "-"),
                itm.get("product_name", "-"),
                f"{qty:,}",
                itm.get("unit", "PCS"),
                format_rupiah(itm.get("buy_price", 0)),
                format_rupiah(itm.get("subtotal", 0)),
                itm.get("batch_no", "-"),
                itm.get("expiry_date") or "-",
                itm.get("rack_name", "Gudang Utama"),
                itm.get("notes", "-")
            ), tags=(get_zebra_tag(idx - 1),))

        # Bottom Summary inside Card
        sum_box = tk.Frame(table_card, bg=BG_SURFACE_CARD, padx=SP_16, pady=SP_8)
        sum_box.pack(fill="x")

        if tax_amt_val > 0 or dpp_val > 0:
            sum_txt = f"Total Item: {len(items)} SKU  |  Total Qty: {total_qty:,} Pcs  |  Subtotal: {format_rupiah(subtotal_val)}  |  DPP: {format_rupiah(dpp_val)}  |  PPN ({tax_pct_val:g}%): {format_rupiah(tax_amt_val)}  |  Grand Total: {format_rupiah(grand_total_val)}"
        else:
            sum_txt = f"Total Item: {len(items)} SKU  |  Total Qty: {total_qty:,} Pcs  |  Total Pembelian (Non-PKP): {format_rupiah(subtotal_val)}"

        lbl_bpb_summary = tk.Label(
            sum_box,
            text=sum_txt,
            font=FONT_LABEL, fg=COLOR_PRIMARY, bg=BG_INPUT_MUTED,
            padx=SP_12, pady=SP_6, relief="flat", bd=0, highlightthickness=1, highlightbackground=BORDER_DEFAULT
        )
        lbl_bpb_summary.pack(side="right")
        auto_wrap_label(lbl_bpb_summary)

    def _add_grid_field(self, parent, row, col, label, val, is_bold=False, fg_val=TEXT_PRIMARY, span_val=1):
        tk.Label(
            parent, text=label, font=FONT_LABEL,
            fg=TEXT_MUTED, bg=BG_SURFACE_CARD, anchor="w"
        ).grid(row=row, column=col, sticky="w", padx=(SP_0 if col == 0 else SP_16, SP_6), pady=SP_4)

        tk.Label(
            parent, text=str(val), font=FONT_LABEL if is_bold else FONT_CAPTION,
            fg=fg_val, bg=BG_SURFACE_CARD, anchor="w", wraplength=340, justify="left"
        ).grid(row=row, column=col + 1, columnspan=span_val, sticky="w", pady=SP_4)

    def _export_detail_excel(self):
        items = self.gr_data.get("items", [])
        if not items:
            messagebox.showinfo("Informasi", "Tidak ada item untuk diexport", parent=self)
            return

        if not HAS_OPENPYXL:
            messagebox.showerror(
                "Error Modul",
                "Library 'openpyxl' belum terpasang di environment Python.\nSilakan jalankan 'pip install openpyxl' untuk mengekspor ke format Excel.",
                parent=self
            )
            return

        raw_no = self.gr_data.get("receipt_no", "BPB")
        clean_no = "".join(c for c in str(raw_no) if c.isalnum() or c in ("-", "_")).strip()
        fn = f"Rincian_BPB_{clean_no}.xlsx"

        path = filedialog.asksaveasfilename(
            defaultextension=".xlsx",
            initialfile=fn,
            filetypes=[("Excel Files (*.xlsx)", "*.xlsx"), ("All Files (*.*)", "*.*")],
            parent=self
        )
        if not path:
            return

        gr_data = dict(self.gr_data)
        items = list(gr_data.get("items", []))

        def _bg_task():
            openpyxl, Font, PatternFill, Alignment, Border, Side, get_column_letter = load_openpyxl()
            wb = openpyxl.Workbook()
            ws = wb.active
            ws.title = "Rincian BPB"

            # 1. Header Information Block (Rows 1 - 5)
            ws.merge_cells("A1:I1")
            ws["A1"] = "BUKTI PENERIMAAN BARANG (BPB / LPB)"
            ws["A1"].font = Font(name="Arial", size=13, bold=True, color="004D40")
            ws["A1"].alignment = Alignment(horizontal="left", vertical="center")

            ws["A2"] = "No. BPB / LPB"
            ws["B2"] = sanitize_csv_cell(f": {self.gr_data.get('receipt_no', '-')}")
            ws["B2"].font = Font(name="Arial", size=10, bold=True, color="0284C7")
            
            ws["D2"] = "Supplier"
            ws["E2"] = sanitize_csv_cell(f": {self.gr_data.get('supplier_name', '-')} ({self.gr_data.get('supplier_code', '-')})")
            ws["E2"].font = Font(name="Arial", size=10, bold=True)

            ws["A3"] = "Tanggal Terima"
            ws["B3"] = sanitize_csv_cell(f": {self.gr_data.get('receipt_date', '-')}")
            ws["D3"] = "Surat Jalan / Faktur"
            ws["E3"] = sanitize_csv_cell(f": {self.gr_data.get('delivery_note_no', '-')}")

            ws["A4"] = "No. PO Ref"
            ws["B4"] = sanitize_csv_cell(f": {self.gr_data.get('po_no', '-')}")
            ws["D4"] = "Gudang / Cabang"
            ws["E4"] = sanitize_csv_cell(f": {self.gr_data.get('store_name', '-')}")

            ws["A5"] = "Penerima"
            ws["B5"] = sanitize_csv_cell(f": {self.gr_data.get('received_by', '-')}")

            subtotal_val = float(self.gr_data.get("total_amount", 0) or 0)
            dpp_val = float(self.gr_data.get("dpp", 0) or 0)
            tax_amt_val = float(self.gr_data.get("tax_amount", 0) or 0)
            tax_pct_val = float(self.gr_data.get("tax_percent", 0) or 0)
            grand_total_val = subtotal_val + tax_amt_val

            if tax_amt_val > 0 or dpp_val > 0:
                ws["D5"] = "Subtotal Barang"
                ws["E5"] = f": {format_rupiah(subtotal_val)}"
                ws["A6"] = "DPP (Kena Pajak)"
                ws["B6"] = f": {format_rupiah(dpp_val)}"
                ws["D6"] = f"PPN Masukan ({tax_pct_val:g}%)"
                ws["E6"] = f": {format_rupiah(tax_amt_val)}"
                ws["D7"] = "Total Tagihan (Grand Total)"
                ws["E7"] = f": {format_rupiah(grand_total_val)}"
                ws["E7"].font = Font(name="Arial", size=10, bold=True, color="15803D")
                last_hdr_row = 7
            else:
                ws["D5"] = "Total Nilai Pembelian"
                ws["E5"] = f": {format_rupiah(subtotal_val)}"
                ws["E5"].font = Font(name="Arial", size=10, bold=True, color="15803D")
                last_hdr_row = 5

            notes_val = self.gr_data.get("notes")
            if notes_val and notes_val != "-":
                ws[f"A{last_hdr_row + 1}"] = "Catatan"
                ws[f"B{last_hdr_row + 1}"] = sanitize_csv_cell(f": {notes_val}")
                start_table_row = last_hdr_row + 3
            else:
                start_table_row = last_hdr_row + 2

            for r in range(2, start_table_row - 1):
                if ws[f"A{r}"].value:
                    ws[f"A{r}"].font = Font(name="Arial", size=9, bold=True, color="475569")
                if ws[f"D{r}"].value:
                    ws[f"D{r}"].font = Font(name="Arial", size=9, bold=True, color="475569")

            # 2. Table Column Headers
            headers = [
                "No", "Barcode SKU", "Nama Produk / Barang", "Qty Terima", "Satuan",
                "Harga Beli (Rp)", "Subtotal (Rp)", "No. Batch", "Kedaluwarsa", "Lokasi Rak Simpan", "Catatan Item"
            ]

            header_fill = PatternFill(start_color="0F766E", end_color="0F766E", fill_type="solid")
            header_font = Font(name="Arial", size=10, bold=True, color="FFFFFF")
            border_thin = Border(
                left=Side(style="thin", color="CBD5E1"),
                right=Side(style="thin", color="CBD5E1"),
                top=Side(style="thin", color="CBD5E1"),
                bottom=Side(style="thin", color="CBD5E1")
            )
            border_total = Border(
                top=Side(style="thin", color="0F172A"),
                bottom=Side(style="double", color="0F172A"),
                left=Side(style="thin", color="CBD5E1"),
                right=Side(style="thin", color="CBD5E1")
            )

            for col_idx, h_text in enumerate(headers, 1):
                cell = ws.cell(row=start_table_row, column=col_idx, value=h_text)
                cell.fill = header_fill
                cell.font = header_font
                cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
                cell.border = border_thin
            ws.row_dimensions[start_table_row].height = 26

            # 3. Table Rows
            row_fill_alt = PatternFill(start_color="F8FAFC", end_color="F8FAFC", fill_type="solid")
            row_fill_white = PatternFill(start_color="FFFFFF", end_color="FFFFFF", fill_type="solid")

            curr_row = start_table_row + 1
            total_qty_sum = 0
            total_subtotal_sum = 0

            for idx, itm in enumerate(items, 1):
                fill_color = row_fill_alt if idx % 2 == 0 else row_fill_white
                qty = float(itm.get("received_qty") or 0)
                buy_price = float(itm.get("buy_price") or 0)
                subtotal = float(itm.get("subtotal") or (qty * buy_price))

                total_qty_sum += qty
                total_subtotal_sum += subtotal

                row_vals = [
                    (idx, "center", None),
                    (itm.get("barcode", "-"), "left", "@"),
                    (itm.get("product_name", "-"), "left", None),
                    (qty, "center", "#,##0"),
                    (itm.get("unit", "PCS"), "center", None),
                    (buy_price, "right", "#,##0"),
                    (subtotal, "right", "#,##0"),
                    (itm.get("batch_no", "-"), "center", "@"),
                    (itm.get("expiry_date") or "-", "center", None),
                    (itm.get("rack_name", "Gudang Utama"), "left", None),
                    (itm.get("notes", "-"), "left", None)
                ]

                for col_idx, (val, align_h, num_fmt) in enumerate(row_vals, 1):
                    safe_val = sanitize_csv_cell(val) if isinstance(val, str) else val
                    c = ws.cell(row=curr_row, column=col_idx, value=safe_val)
                    c.fill = fill_color
                    c.font = Font(name="Arial", size=9)
                    c.border = border_thin
                    c.alignment = Alignment(horizontal=align_h, vertical="center")
                    if num_fmt:
                        c.number_format = num_fmt

                ws.row_dimensions[curr_row].height = 20
                curr_row += 1

            # 4. Total Summary Row
            ws.merge_cells(start_row=curr_row, start_column=1, end_row=curr_row, end_column=3)
            for c_idx in range(1, 12):
                c = ws.cell(row=curr_row, column=c_idx)
                c.fill = PatternFill(start_color="F1F5F9", end_color="F1F5F9", fill_type="solid")
                c.font = Font(name="Arial", size=10, bold=True, color="0F172A")
                c.border = border_total
                c.alignment = Alignment(vertical="center")

            ws.cell(row=curr_row, column=1, value="TOTAL KESELURUHAN").alignment = Alignment(horizontal="center", vertical="center")
            c_qty = ws.cell(row=curr_row, column=4, value=total_qty_sum)
            c_qty.alignment = Alignment(horizontal="center", vertical="center")
            c_qty.number_format = "#,##0"

            c_subtot = ws.cell(row=curr_row, column=7, value=total_subtotal_sum)
            c_subtot.alignment = Alignment(horizontal="right", vertical="center")
            c_subtot.number_format = "#,##0"
            ws.row_dimensions[curr_row].height = 24

            # 5. Column Widths
            ws.column_dimensions["A"].width = 6
            ws.column_dimensions["B"].width = 18
            ws.column_dimensions["C"].width = 34
            ws.column_dimensions["D"].width = 14
            ws.column_dimensions["E"].width = 10
            ws.column_dimensions["F"].width = 18
            ws.column_dimensions["G"].width = 20
            ws.column_dimensions["H"].width = 18
            ws.column_dimensions["I"].width = 22
            ws.column_dimensions["J"].width = 16
            ws.column_dimensions["K"].width = 20

            wb.save(path)
            return path

        def _on_done(res):
            if not self.winfo_exists():
                return
            if res:
                messagebox.showinfo("Sukses", f"Detail BPB berhasil diexport ke Excel:\n{res}", parent=self)

        def _on_error(err):
            if not self.winfo_exists():
                return
            messagebox.showerror("Error", f"Gagal mengexport ke Excel: {err}", parent=self)

        run_in_background(_bg_task, on_done=_on_done, on_error=_on_error, root=self)


class ReportPurchaseBPBView(KPICardMixin, tk.Frame):
    """
    Halaman Laporan Pembelian & Penerimaan Barang (BPB / LPB)
    Sifat: READ-ONLY (Tanpa fungsi ubah/hapus)
    Fitur:
    - Filter Periode Tanggal (Mulai & Sampai) dengan DatePickerModal
    - Filter Supplier & Filter Cabang
    - Pencarian Cepat (No BPB, PO, Surat Jalan, Supplier)
    - KPI Ringkasan: Total Pembelian, Total Qty, Total Dokumen BPB, Supplier
    - Tabel Interaktif dengan Pagination & Multi-kolom
    - Dialog Rincian Dokumen BPB (Double click / View button)
    - Export Rekap ke CSV / Excel
    """
    def __init__(self, parent, main_app):
        super().__init__(parent, bg=BG_MAIN)
        self.main_app = main_app

        self.receipts_data = []
        self.filtered_data = []
        self.suppliers_list = []
        self.is_loading = False

        # Sorting state
        self.sort_col = "receipt_date"
        self.sort_reverse = True

        self._build_ui()

    def _build_ui(self):
        container = tk.Frame(self, bg=BG_MAIN, padx=SP_16, pady=SP_12)
        container.pack(fill="both", expand=True)

        # ---------------------------------------------------------------------
        # 1. HEADER & FILTER CARD (Single Compact Card)
        # ---------------------------------------------------------------------
        top_card = ctk.CTkFrame(container, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        top_card.pack(fill="x", pady=(SP_0, SP_10))

        top_inner = tk.Frame(top_card, bg=BG_SURFACE_CARD, padx=SP_16, pady=SP_12)
        top_inner.pack(fill="x")

        # Top Bar: Title & Export Actions
        title_bar = tk.Frame(top_inner, bg=BG_SURFACE_CARD)
        title_bar.pack(fill="x", pady=(SP_0, SP_10))

        lbl_icon = tk.Label(
            title_bar, text="BPB", font=FONT_LABEL,
            bg=BG_SIDEBAR_HOVER, fg=TEXT_ON_DARK, padx=SP_6, pady=SP_2, relief="flat", bd=0, highlightthickness=1, highlightbackground=BORDER_DEFAULT
        )
        lbl_icon.pack(side="left", padx=(SP_0, SP_12))

        t_box = tk.Frame(title_bar, bg=BG_SURFACE_CARD)
        t_box.pack(side="left", fill="y")

        tk.Label(
            t_box, text="LAPORAN PEMBELIAN & PENERIMAAN BARANG (BPB / LPB)",
            font=FONT_BOLD, fg=COLOR_CYAN, bg=BG_SURFACE_CARD
        ).pack(anchor="w")

        lbl_bpb_subtitle = tk.Label(
            t_box, text="Arsip historis seluruh faktur pembelian dan barang masuk yang sudah diterbitkan BPB (Read-Only)",
            font=FONT_SMALL, fg=TEXT_MUTED, bg=BG_SURFACE_CARD
        )
        lbl_bpb_subtitle.pack(anchor="w")
        auto_wrap_label(lbl_bpb_subtitle)

        # Top Right Buttons
        btn_box = tk.Frame(title_bar, bg=BG_SURFACE_CARD)
        btn_box.pack(side="right")

        self.btn_detail = create_btn_primary(
            btn_box, text="Lihat Rincian BPB",
            command=self._view_selected_detail, padx=SP_16, pady=SP_6
        )
        self.btn_detail.pack(side="right", padx=(SP_6, SP_0))
        self.btn_detail.configure(state="disabled")

        btn_export = create_btn_secondary(
            btn_box, text="Export Excel",
            command=self._export_summary_excel, padx=SP_12, pady=SP_6
        )
        btn_export.pack(side="right")

        # Filter Controls Row
        filt_row = tk.Frame(top_inner, bg=BG_SURFACE_CARD)
        filt_row.pack(fill="x", pady=(SP_2, SP_0))

        # Periode Mulai
        tk.Label(filt_row, text="Periode:", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left", padx=(SP_0, SP_4))
        
        today_wib = get_today_wib()
        self.ent_start_date = ds_search_entry(
            filt_row, placeholder="", width=12, font=FONT_MICRO
        )
        self.ent_start_date.pack(side="left", padx=(SP_0, SP_2))
        today_30_days_ago = today_wib - timedelta(days=30)
        self.ent_start_date.insert(0, str(today_30_days_ago))

        btn_pick_start = create_btn_datepicker(
            filt_row, size="filter",
            command=lambda: DatePickerModal(self.winfo_toplevel(), self.ent_start_date, initial_date_str=self.ent_start_date.get(), companion_entry=self.ent_end_date, max_range_days=31)
        )
        btn_pick_start.pack(side="left", padx=(SP_0, SP_6))

        tk.Label(filt_row, text="s.d", font=FONT_SMALL, fg=TEXT_MUTED, bg=BG_SURFACE_CARD).pack(side="left", padx=(SP_0, SP_6))

        # Periode Sampai
        self.ent_end_date = ds_search_entry(
            filt_row, placeholder="", width=12, font=FONT_MICRO
        )
        self.ent_end_date.pack(side="left", padx=(SP_0, SP_2))
        self.ent_end_date.insert(0, str(today_wib))

        btn_pick_end = create_btn_datepicker(
            filt_row, size="filter",
            command=lambda: DatePickerModal(self.winfo_toplevel(), self.ent_end_date, initial_date_str=self.ent_end_date.get(), companion_entry=self.ent_start_date, max_range_days=31)
        )
        btn_pick_end.pack(side="left", padx=(SP_0, SP_10))

        # Supplier Combobox
        ds_filter_label(filt_row, text="Supplier:").pack(side="left", padx=(SP_0, SP_4))
        self.cb_supplier = ds_filter_combobox(filt_row, values=["Semua Supplier"], width=18, command=lambda e: self.apply_filters())
        self.cb_supplier.current(0)
        self.cb_supplier.bind("<<ComboboxSelected>>", lambda _e: self.load_data())
        self.cb_supplier.pack(side="left", padx=(SP_0, SP_10))

        # Search Bar
        self.ent_search = ds_search_entry(
            filt_row, placeholder_text="Cari No. BPB / PO / Surat Jalan...", width=200,
            command=self._schedule_bpb_search
        )
        self.ent_search.pack(side="left", padx=(SP_0, SP_6))

        # Action Buttons
        btn_filter = create_btn_secondary(
            filt_row, text="Filter", size="filter",
            command=self.load_data
        )
        btn_filter.pack(side="left", padx=(SP_0, SP_4))

        btn_today = create_btn_outline(
            filt_row, text="Hari Ini", size="filter",
            command=self._set_filter_today
        )
        btn_today.pack(side="left", padx=(SP_0, SP_4))

        btn_this_month = create_btn_outline(
            filt_row, text="Bulan Ini", size="filter",
            command=self._set_filter_this_month
        )
        btn_this_month.pack(side="left")

        # ---------------------------------------------------------------------
        # 2. KPI SUMMARY CARDS
        # ---------------------------------------------------------------------
        kpi_frame = tk.Frame(container, bg=BG_MAIN)
        kpi_frame.pack(fill="x", pady=(SP_0, SP_10))

        # 5 KPI Cards in a Grid
        for i in range(5):
            kpi_frame.columnconfigure(i, weight=1)

        # KPI 1: Total Nilai Pembelian
        self.kpi_total_amt = self._create_kpi_card(
            kpi_frame, 0, "TOTAL PEMBELIAN (BPB)", "Rp 0", COLOR_GREEN, BG_SUCCESS_LIGHT
        )
        # KPI 2: Total PPN Masukan
        self.kpi_total_tax = self._create_kpi_card(
            kpi_frame, 1, "PPN MASUKAN (PAJAK)", "Rp 0", COLOR_CYAN, BG_INFO_CONTAINER
        )
        # KPI 3: Total Qty Masuk
        self.kpi_total_qty = self._create_kpi_card(
            kpi_frame, 2, "TOTAL QTY MASUK", "0 Pcs", COLOR_BLUE, BG_INFO_CONTAINER
        )
        # KPI 4: Total Faktur BPB
        self.kpi_total_docs = self._create_kpi_card(
            kpi_frame, 3, "TOTAL FAKTUR BPB", "0 Dokumen", COLOR_PURPLE, BG_PURPLE_CONTAINER
        )
        # KPI 5: Total Supplier
        self.kpi_total_supp = self._create_kpi_card(
            kpi_frame, 4, "SUPPLIER TERLIBAT", "0 Supplier", COLOR_YELLOW, BG_WARNING_CONTAINER
        )

        # ---------------------------------------------------------------------
        # 3. TABLE CARD & PAGINATION
        # ---------------------------------------------------------------------
        table_card = ctk.CTkFrame(container, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        table_card.pack(fill="both", expand=True)

        # Pagination Bar (Dipasang side="bottom" lebih dulu agar tidak terpotong di layar 1366x768)
        self.paginator = TablePaginator(table_card, lambda: self.load_data(reset_page=False), page_size=25, bg=BG_SURFACE_CARD, fg=TEXT_PRIMARY)
        self.paginator.pack(fill="x", side="bottom", padx=SP_12, pady=(SP_0, SP_8))

        tbl_box = tk.Frame(table_card, bg=BG_SURFACE_CARD, padx=SP_12, pady=SP_10)
        tbl_box.pack(fill="both", expand=True)

        cols = ("no", "receipt_no", "receipt_date", "po_no", "delivery_note_no", "supplier_name", "store_name", "item_count", "total_qty", "dpp", "tax_amount", "total_amount", "received_by")
        self.tree = ttk.Treeview(tbl_box, columns=cols, show="headings", selectmode="browse")

        self.tree.heading("no", text="#")
        self.tree.heading("receipt_no", text="No. BPB / LPB", command=lambda: self._sort_by("receipt_no"))
        self.tree.heading("receipt_date", text="Tanggal Terima", command=lambda: self._sort_by("receipt_date"))
        self.tree.heading("po_no", text="No. PO Ref", command=lambda: self._sort_by("po_no"))
        self.tree.heading("delivery_note_no", text="No. Surat Jalan / Faktur", command=lambda: self._sort_by("delivery_note_no"))
        self.tree.heading("supplier_name", text="Supplier", command=lambda: self._sort_by("supplier_name"))
        self.tree.heading("store_name", text="Toko / Cabang", command=lambda: self._sort_by("store_name"))
        self.tree.heading("item_count", text="SKU", command=lambda: self._sort_by("item_count"))
        self.tree.heading("total_qty", text="Total Qty", command=lambda: self._sort_by("total_qty"))
        self.tree.heading("dpp", text="DPP (Rp)", command=lambda: self._sort_by("dpp"))
        self.tree.heading("tax_amount", text="PPN Masukan (Rp)", command=lambda: self._sort_by("tax_amount"))
        self.tree.heading("total_amount", text="Total Tagihan (Rp)", command=lambda: self._sort_by("total_amount"))
        self.tree.heading("received_by", text="Penerima", command=lambda: self._sort_by("received_by"))

        self.tree.column("no", width=36, anchor="center")
        self.tree.column("receipt_no", width=130, anchor="w")
        self.tree.column("receipt_date", width=95, anchor="center")
        self.tree.column("po_no", width=120, anchor="w")
        self.tree.column("delivery_note_no", width=130, anchor="w")
        self.tree.column("supplier_name", width=160, anchor="w")
        self.tree.column("store_name", width=110, anchor="w")
        self.tree.column("item_count", width=45, anchor="center")
        self.tree.column("total_qty", width=70, anchor="e")
        self.tree.column("dpp", width=110, anchor="e")
        self.tree.column("tax_amount", width=110, anchor="e")
        self.tree.column("total_amount", width=120, anchor="e")
        self.tree.column("received_by", width=100, anchor="w")

        scroll_y = ttk.Scrollbar(tbl_box, orient="vertical", command=self.tree.yview)
        scroll_x = ttk.Scrollbar(tbl_box, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=scroll_y.set, xscrollcommand=scroll_x.set)
        setup_treeview_zebra_striping(self.tree)

        scroll_y.pack(side="right", fill="y")
        scroll_x.pack(side="bottom", fill="x")
        self.tree.pack(side="left", fill="both", expand=True)

        self.tree.bind("<Double-1>", lambda e: self._view_selected_detail())
        self.tree.bind("<Return>", lambda e: self._view_selected_detail())
        self.tree.bind("<<TreeviewSelect>>", lambda e: self._update_detail_btn())

    def _update_detail_btn(self):
        has_sel = bool(self.tree.selection())
        st = "normal" if has_sel else "disabled"
        if hasattr(self, "btn_detail") and self.btn_detail.winfo_exists():
            self.btn_detail.configure(state=st)



    @staticmethod
    def _gr_grand_total(rec: dict) -> float:
        if rec.get("grand_total") is not None:
            return float(rec.get("grand_total") or 0.0)
        return float(rec.get("total_amount") or 0.0) + float(rec.get("tax_amount") or 0.0)

    def _schedule_bpb_search(self):
        job = getattr(self, "_bpb_search_job", None)
        if job:
            try:
                self.after_cancel(job)
            except Exception:
                pass
        self._bpb_search_job = self.after(300, lambda: self.load_data() if self.winfo_exists() else None)

    def _selected_supplier_id(self):
        sel = self.cb_supplier.get() if hasattr(self, "cb_supplier") else ""
        if not sel or sel == "Semua Supplier":
            return None
        for s in getattr(self, "suppliers_list", []) or []:
            if s.get("name") == sel:
                return s.get("id")
        return None

    def load_data(self, reset_page=True):
        """Memuat data supplier dan data BPB dari backend API secara asinkron dengan server-side pagination"""
        if getattr(self, "is_loading", False):
            self._needs_reload = True
            return
        self.is_loading = True
        self._needs_reload = False

        if reset_page:
            self.paginator.current_page = 1

        self.paginator.set_loading(True)

        sd = self.ent_start_date.get().strip()
        ed = self.ent_end_date.get().strip()
        store_id = client_config.get("store_id") or 1
        page = self.paginator.current_page
        limit = 500 if self.paginator.current_page_size_str == "Semua" else self.paginator.page_size
        q = self.ent_search.get().strip() or None
        supp_id = self._selected_supplier_id()

        def _fetch():
            # Data utama + master supplier diambil paralel; get_suppliers() di-cache (TTL 60s).
            with ThreadPoolExecutor(max_workers=2) as pool:
                f_receipts = pool.submit(
                    api_client.get_goods_receipts,
                    store_id=store_id, supplier_id=supp_id, start_date=sd or None, end_date=ed or None,
                    q=q, page=page, limit=limit,
                )
                f_suppliers = pool.submit(api_client.get_suppliers)
                return f_receipts.result() or {}, f_suppliers.result() or []

        def _update_ui(result):
            self.is_loading = False
            if not self.winfo_exists():
                return
            receipts_res, suppliers = result

            if isinstance(receipts_res, dict) and "items" in receipts_res:
                items = receipts_res.get("items", [])
                total_count = receipts_res.get("total_count", len(items))
                self._server_paginated = True
            else:
                items = receipts_res if isinstance(receipts_res, list) else []
                total_count = len(items)
                self._server_paginated = False

            self.receipts_data = items
            self.filtered_data = items
            self.suppliers_list = suppliers

            # Update supplier combobox
            supp_names = ["Semua Supplier"] + [s.get("name") for s in suppliers if s.get("name")]
            cur_supp = self.cb_supplier.get()
            self.cb_supplier.configure(values=supp_names)
            if cur_supp in supp_names:
                self.cb_supplier.set(cur_supp)
            else:
                self.cb_supplier.current(0)

            self._server_total_count = total_count
            self.paginator.update_pagination(total_count)
            self.apply_filters()
            if getattr(self, "_needs_reload", False):
                self._needs_reload = False
                self.load_data()

        def _on_error(err):
            self.is_loading = False
            if not self.winfo_exists():
                return
            self.paginator.update_pagination(getattr(self, "paginator", None) and self.paginator.total_items or 0)
            messagebox.showerror("Gagal Memuat Laporan", f"Gagal memuat rekap penerimaan barang:\n{err}", parent=self)

        run_in_background(_fetch, on_done=_update_ui, on_error=_on_error, root=self)

    def apply_filters(self):
        """Menerapkan filter pencarian teks dan supplier pada dataset yang ada di memori"""
        q = self.ent_search.get().strip().lower()
        selected_supp = self.cb_supplier.get()

        res = []
        for r in self.receipts_data:
            # Supplier Filter
            if selected_supp and selected_supp != "Semua Supplier":
                if r.get("supplier_name") != selected_supp:
                    continue

            # Search text filter
            if q:
                r_no = str(r.get("receipt_no", "")).lower()
                p_no = str(r.get("po_no", "")).lower()
                sj_no = str(r.get("delivery_note_no", "")).lower()
                s_name = str(r.get("supplier_name", "")).lower()
                rec_by = str(r.get("received_by", "")).lower()
                if not (q in r_no or q in p_no or q in sj_no or q in s_name or q in rec_by):
                    continue

            res.append(r)

        # Sort
        def _get_sort_val(item):
            val = item.get(self.sort_col, "")
            if isinstance(val, (int, float)):
                return val
            return str(val).lower()

        res.sort(key=_get_sort_val, reverse=self.sort_reverse)
        self.filtered_data = res

        # Update KPI Summary Cards (pakai grand_total inklusif PPN)
        tot_amount = sum(self._gr_grand_total(r) for r in res)
        tot_tax = sum(float(r.get("tax_amount") or 0) for r in res)
        tot_qty = sum(float(r.get("total_qty") or 0) for r in res)
        unique_supps = len(set(r.get("supplier_id") for r in res if r.get("supplier_id")))
        docs_count = getattr(self, "_server_total_count", len(res)) if getattr(self, "_server_paginated", False) else len(res)

        self.kpi_total_amt.configure(text=format_rupiah(tot_amount))
        self.kpi_total_tax.configure(text=format_rupiah(tot_tax))
        self.kpi_total_qty.configure(text=f"{tot_qty:g} Pcs")
        self.kpi_total_docs.configure(text=f"{docs_count:,} Faktur")
        self.kpi_total_supp.configure(text=f"{unique_supps:,} Supplier")

        self._render_current_page()

    def _render_current_page(self):
        for widget in self.tree.get_children():
            self.tree.delete(widget)

        if getattr(self, "_server_paginated", False):
            page_data = self.filtered_data
            ps = 500 if self.paginator.current_page_size_str == "Semua" else (self.paginator.page_size or 25)
            start_idx = (max(1, self.paginator.current_page) - 1) * ps
        else:
            page_data, start_idx = self.paginator.get_slice(self.filtered_data)

        for idx, r in enumerate(page_data):
            self.tree.insert("", "end", iid=str(r.get("id")), values=(
                start_idx + idx + 1,
                r.get("receipt_no", "-"),
                r.get("receipt_date", "-"),
                r.get("po_no", "-"),
                r.get("delivery_note_no", "-"),
                r.get("supplier_name", "-"),
                r.get("store_name", "-"),
                r.get("item_count", len(r.get("items", []))),
                f"{float(r.get('total_qty') or 0):g}",
                format_rupiah(r.get("dpp", 0)),
                format_rupiah(r.get("tax_amount", 0)),
                format_rupiah(self._gr_grand_total(r)),
                r.get("received_by", "-")
            ), tags=(get_zebra_tag(idx),))
        self._update_detail_btn()

    def _sort_by(self, col_key):
        if self.sort_col == col_key:
            self.sort_reverse = not self.sort_reverse
        else:
            self.sort_col = col_key
            self.sort_reverse = False
        self.apply_filters()

    def _set_filter_today(self):
        t = str(get_today_wib())
        self.ent_start_date.delete(0, "end")
        self.ent_start_date.insert(0, t)
        self.ent_end_date.delete(0, "end")
        self.ent_end_date.insert(0, t)
        self.load_data()

    def _set_filter_this_month(self):
        t = get_today_wib()
        first_day = str(t.replace(day=1))
        self.ent_start_date.delete(0, "end")
        self.ent_start_date.insert(0, first_day)
        self.ent_end_date.delete(0, "end")
        self.ent_end_date.insert(0, str(t))
        self.load_data()

    def _view_selected_detail(self):
        selected = self.tree.selection()
        if not selected:
            messagebox.showinfo("Pilih Data", "Silakan klik salah satu baris BPB untuk melihat rincian", parent=self)
            return

        rec_id = int(selected[0])
        gr_data = next((r for r in self.filtered_data if r.get("id") == rec_id), None)
        if not gr_data:
            messagebox.showerror("Error", "Data BPB tidak ditemukan", parent=self)
            return

        BPBDetailModal(self.winfo_toplevel(), gr_data)

    def _export_summary_excel(self):
        if not self.filtered_data:
            messagebox.showinfo("Informasi", "Tidak ada data untuk diexport", parent=self)
            return

        if not HAS_OPENPYXL:
            messagebox.showerror(
                "Error Modul",
                "Library 'openpyxl' belum terpasang di environment Python.\nSilakan jalankan 'pip install openpyxl' untuk mengekspor ke format Excel.",
                parent=self
            )
            return

        sd = self.ent_start_date.get().strip() or "Awal"
        ed = self.ent_end_date.get().strip() or "Akhir"
        fn = f"Laporan_Pembelian_BPB_{sd}_sd_{ed}.xlsx"
        path = filedialog.asksaveasfilename(
            defaultextension=".xlsx",
            initialfile=fn,
            filetypes=[("Excel Files (*.xlsx)", "*.xlsx"), ("All Files (*.*)", "*.*")],
            parent=self
        )
        if not path:
            return

        kpi_amt_str = self.kpi_total_amt.cget('text')
        kpi_tax_str = self.kpi_total_tax.cget('text')
        kpi_qty_str = self.kpi_total_qty.cget('text')
        kpi_docs_str = self.kpi_total_docs.cget('text')
        kpi_supp_str = self.kpi_total_supp.cget('text')
        kpi_text = f"Total Tagihan: {kpi_amt_str}   |   PPN Masukan: {kpi_tax_str}   |   Total Qty Masuk: {kpi_qty_str}   |   Total Faktur: {kpi_docs_str}   |   Supplier: {kpi_supp_str}"
        now_time_str = get_now_wib().strftime('%d-%m-%Y %H:%M:%S')
        store_id = client_config.get("store_id") or 1
        supp_id = self._selected_supplier_id()
        q_filter = self.ent_search.get().strip() or None
        sd_param = None if sd == "Awal" else sd
        ed_param = None if ed == "Akhir" else ed
        is_server = getattr(self, "_server_paginated", False)
        fallback_rows = list(self.filtered_data)

        def _bg_task():
            if is_server:
                data_to_export = []
                p_num = 1
                while True:
                    res_p = api_client.get_goods_receipts(
                        store_id=store_id, supplier_id=supp_id, start_date=sd_param, end_date=ed_param,
                        q=q_filter, page=p_num, limit=500,
                    )
                    if isinstance(res_p, dict) and "items" in res_p:
                        chunk = res_p.get("items") or []
                        data_to_export.extend(chunk)
                        tot_p = int(res_p.get("total_pages") or 1)
                        if p_num >= tot_p or not chunk:
                            break
                        p_num += 1
                    elif isinstance(res_p, list):
                        data_to_export = res_p
                        break
                    else:
                        break
            else:
                data_to_export = fallback_rows
            openpyxl, Font, PatternFill, Alignment, Border, Side, get_column_letter = load_openpyxl()
            wb = openpyxl.Workbook()
            ws = wb.active
            ws.title = "Rekap BPB"

            # 1. Header Information
            ws.merge_cells("A1:N1")
            ws["A1"] = "LAPORAN REKAPITULASI PEMBELIAN & PENERIMAAN BARANG (BPB / LPB)"
            ws["A1"].font = Font(name="Arial", size=14, bold=True, color="004D40")
            ws["A1"].alignment = Alignment(horizontal="center", vertical="center")

            ws.merge_cells("A2:N2")
            ws["A2"] = f"Periode: {sd} s.d {ed}   |   Waktu Export: {now_time_str} WIB"
            ws["A2"].font = Font(name="Arial", size=9, italic=True, color="475569")
            ws["A2"].alignment = Alignment(horizontal="center", vertical="center")

            ws.merge_cells("A3:N3")
            ws["A3"] = kpi_text
            ws["A3"].font = Font(name="Arial", size=10, bold=True, color="0F766E")
            ws["A3"].alignment = Alignment(horizontal="center", vertical="center")

            # 2. Table Column Headers (Row 5)
            headers = [
                "No", "No. BPB / LPB", "Tanggal Terima", "No. PO Ref", "No. Surat Jalan / Faktur",
                "Supplier", "Toko / Cabang", "SKU", "Total Qty", "DPP (Rp)", "PPN Masukan (Rp)", "Total Tagihan (Rp)", "Penerima", "Catatan"
            ]

            header_fill = PatternFill(start_color="0F766E", end_color="0F766E", fill_type="solid")
            header_font = Font(name="Arial", size=10, bold=True, color="FFFFFF")
            border_thin = Border(
                left=Side(style="thin", color="CBD5E1"),
                right=Side(style="thin", color="CBD5E1"),
                top=Side(style="thin", color="CBD5E1"),
                bottom=Side(style="thin", color="CBD5E1")
            )
            border_total = Border(
                top=Side(style="thin", color="0F172A"),
                bottom=Side(style="double", color="0F172A"),
                left=Side(style="thin", color="CBD5E1"),
                right=Side(style="thin", color="CBD5E1")
            )

            start_table_row = 5
            for col_idx, h_text in enumerate(headers, 1):
                cell = ws.cell(row=start_table_row, column=col_idx, value=h_text)
                cell.fill = header_fill
                cell.font = header_font
                cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
                cell.border = border_thin
            ws.row_dimensions[start_table_row].height = 26

            # 3. Table Rows
            row_fill_alt = PatternFill(start_color="F8FAFC", end_color="F8FAFC", fill_type="solid")
            row_fill_white = PatternFill(start_color="FFFFFF", end_color="FFFFFF", fill_type="solid")

            curr_row = start_table_row + 1
            total_qty_sum = 0
            total_dpp_sum = 0
            total_tax_sum = 0
            total_amount_sum = 0

            for idx, r in enumerate(data_to_export, 1):
                fill_color = row_fill_alt if idx % 2 == 0 else row_fill_white
                qty = float(r.get("total_qty") or 0)
                dpp = float(r.get("dpp") or 0)
                tax_amt = float(r.get("tax_amount") or 0)
                amt = self._gr_grand_total(r)
                item_cnt = int(r.get("item_count") or len(r.get("items", [])))

                total_qty_sum += qty
                total_dpp_sum += dpp
                total_tax_sum += tax_amt
                total_amount_sum += amt

                row_vals = [
                    (idx, "center", None),
                    (r.get("receipt_no", "-"), "left", None),
                    (r.get("receipt_date", "-"), "center", None),
                    (r.get("po_no", "-"), "left", None),
                    (r.get("delivery_note_no", "-"), "left", None),
                    (r.get("supplier_name", "-"), "left", None),
                    (r.get("store_name", "-"), "left", None),
                    (item_cnt, "center", "#,##0"),
                    (qty, "center", "#,##0"),
                    (dpp, "right", "#,##0"),
                    (tax_amt, "right", "#,##0"),
                    (amt, "right", "#,##0"),
                    (r.get("received_by", "-"), "left", None),
                    (r.get("notes", "-"), "left", None)
                ]

                for col_idx, (val, align_h, num_fmt) in enumerate(row_vals, 1):
                    safe_val = sanitize_csv_cell(val) if isinstance(val, str) else val
                    c = ws.cell(row=curr_row, column=col_idx, value=safe_val)
                    c.fill = fill_color
                    c.font = Font(name="Arial", size=9)
                    c.border = border_thin
                    c.alignment = Alignment(horizontal=align_h, vertical="center")
                    if num_fmt:
                        c.number_format = num_fmt

                ws.row_dimensions[curr_row].height = 20
                curr_row += 1

            # 4. Total Summary Row
            ws.merge_cells(start_row=curr_row, start_column=1, end_row=curr_row, end_column=7)
            for c_idx in range(1, 15):
                c = ws.cell(row=curr_row, column=c_idx)
                c.fill = PatternFill(start_color="F1F5F9", end_color="F1F5F9", fill_type="solid")
                c.font = Font(name="Arial", size=10, bold=True, color="0F172A")
                c.border = border_total
                c.alignment = Alignment(vertical="center")

            ws.cell(row=curr_row, column=1, value="TOTAL KESELURUHAN").alignment = Alignment(horizontal="center", vertical="center")
            
            c_qty = ws.cell(row=curr_row, column=9, value=total_qty_sum)
            c_qty.alignment = Alignment(horizontal="center", vertical="center")
            c_qty.number_format = "#,##0"

            c_dpp = ws.cell(row=curr_row, column=10, value=total_dpp_sum)
            c_dpp.alignment = Alignment(horizontal="right", vertical="center")
            c_dpp.number_format = "#,##0"

            c_tax = ws.cell(row=curr_row, column=11, value=total_tax_sum)
            c_tax.alignment = Alignment(horizontal="right", vertical="center")
            c_tax.number_format = "#,##0"

            c_amt = ws.cell(row=curr_row, column=12, value=total_amount_sum)
            c_amt.alignment = Alignment(horizontal="right", vertical="center")
            c_amt.number_format = "#,##0"
            ws.row_dimensions[curr_row].height = 24

            # 5. Column Widths
            ws.column_dimensions["A"].width = 6
            ws.column_dimensions["B"].width = 18
            ws.column_dimensions["C"].width = 15
            ws.column_dimensions["D"].width = 16
            ws.column_dimensions["E"].width = 22
            ws.column_dimensions["F"].width = 24
            ws.column_dimensions["G"].width = 16
            ws.column_dimensions["H"].width = 8
            ws.column_dimensions["I"].width = 14
            ws.column_dimensions["J"].width = 18
            ws.column_dimensions["K"].width = 18
            ws.column_dimensions["L"].width = 22
            ws.column_dimensions["M"].width = 16
            ws.column_dimensions["N"].width = 20

            wb.save(path)
            return path

        def _on_done(res):
            if not self.winfo_exists():
                return
            if res:
                messagebox.showinfo("Sukses", f"Laporan Pembelian BPB berhasil diexport ke Excel:\n{res}", parent=self)

        def _on_error(err):
            if not self.winfo_exists():
                return
            messagebox.showerror("Error", f"Gagal mengexport ke Excel: {err}", parent=self)

        run_in_background(_bg_task, on_done=_on_done, on_error=_on_error, root=self)
