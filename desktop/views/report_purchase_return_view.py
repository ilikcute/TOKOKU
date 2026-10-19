import tkinter as tk
from tkinter import ttk, messagebox, filedialog
import customtkinter as ctk
import csv
from datetime import date, datetime, timedelta
from desktop.locale_id import get_today_wib, get_now_wib
from concurrent.futures import ThreadPoolExecutor

try:
    import openpyxl
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
    from openpyxl.utils import get_column_letter
    HAS_OPENPYXL = True
except ImportError:
    openpyxl = None
    HAS_OPENPYXL = False

from desktop.styles import (
    BG_MAIN, BG_SURFACE, BG_CARD, BG_INPUT, BG_SURFACE_CARD, BG_INPUT_FIELD, BG_INPUT_MUTED,
    BG_MODAL_HEADER, BG_SIDEBAR_HOVER,
    TEXT_PRIMARY, TEXT_SECONDARY, TEXT_MUTED, TEXT_PLACEHOLDER, TEXT_ON_DARK,
    BORDER_DEFAULT, BORDER_FOCUS,
    COLOR_BLUE, COLOR_CYAN, COLOR_GREEN, COLOR_YELLOW, COLOR_RED, COLOR_PRIMARY, COLOR_PURPLE,
    BG_DARK_RED, BG_DARK_BLUE, BG_DARK_TEAL, BG_DARK_PURPLE,
    FONT_NAME, FONT_TITLE, FONT_SUBTITLE, FONT_BOLD, FONT_REGULAR, FONT_SMALL,
    format_rupiah, center_window, attach_focus_lifecycle,
    setup_treeview_zebra_striping, get_zebra_tag
)
from desktop.spacing import (
    SP_0, SP_2, SP_4, SP_6, SP_8, SP_10, SP_12, SP_16, SP_20, SP_24, SP_32
)
from desktop.api_client import api_client, run_in_background
from desktop.config import client_config
from desktop.views.datepicker_modal import DatePickerModal
from desktop.views.pagination_helper import TablePaginator
from desktop.views.button_helper import (
    create_btn_primary, create_btn_success, create_btn_secondary, create_btn_outline
)


class PurchaseReturnDetailModal(tk.Toplevel):
    """
    Modal Dialog Rincian Dokumen Retur Pembelian ke Supplier (Read-Only).
    Menampilkan detail surat jalan retur, supplier tujuan, dan rincian produk yang dikembalikan.
    """
    def __init__(self, parent, ret_data):
        super().__init__(parent)
        self.ret_data = ret_data
        self.title(f"Rincian Retur Pembelian: {ret_data.get('return_no', '-')}")
        self.geometry("960x620")
        self.minsize(850, 520)
        self.configure(bg=BG_MAIN)
        self.transient(parent)
        try:
            self.grab_set()
        except Exception:
            pass

        self._build_ui()
        center_window(self, 960, 620, parent)

    def _build_ui(self):
        # 1. Header Bar
        header = tk.Frame(self, bg=BG_MODAL_HEADER, padx=SP_16, pady=SP_12)
        header.pack(fill="x", side="top")

        tk.Label(
            header, text="RINCIAN RETUR PEMBELIAN KE SUPPLIER",
            font=(FONT_NAME, 12, "bold"), fg=COLOR_CYAN, bg=BG_MODAL_HEADER
        ).pack(side="left")

        lbl_no = tk.Label(
            header, text=f"No. {self.ret_data.get('return_no', '-')}",
            font=(FONT_NAME, 11, "bold"), fg=TEXT_ON_DARK, bg=BG_SIDEBAR_HOVER,
            padx=SP_12, pady=SP_4, relief="solid", bd=1
        )
        lbl_no.pack(side="right")

        # Bottom Action Bar
        bottom_bar = tk.Frame(self, bg=BG_MAIN, padx=SP_16, pady=SP_12)
        bottom_bar.pack(fill="x", side="bottom")

        btn_close = create_btn_secondary(
            bottom_bar, text="Tutup Rincian", command=self.destroy, padx=SP_16, pady=SP_6
        )
        btn_close.pack(side="right")

        btn_export = create_btn_outline(
            bottom_bar, text="Export Detail ke Excel", command=self._export_detail_excel, padx=SP_16, pady=SP_6
        )
        btn_export.pack(side="right", padx=(SP_0, SP_10))

        # Main Container
        main_frame = tk.Frame(self, bg=BG_MAIN, padx=SP_16, pady=SP_12)
        main_frame.pack(fill="both", expand=True)

        # Meta Info Card
        meta_card = ctk.CTkFrame(main_frame, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        meta_card.pack(fill="x", pady=(SP_0, SP_12))

        meta_grid = tk.Frame(meta_card, bg=BG_SURFACE_CARD, padx=SP_16, pady=SP_12)
        meta_grid.pack(fill="x")
        meta_grid.columnconfigure(1, weight=1)
        meta_grid.columnconfigure(3, weight=1)

        # Row 1
        tk.Label(meta_grid, text="Nomor Dokumen Retur:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).grid(row=0, column=0, sticky="w", pady=SP_4)
        tk.Label(meta_grid, text=self.ret_data.get("return_no", "-"), font=(FONT_NAME, 9, "bold"), fg=COLOR_CYAN, bg=BG_SURFACE_CARD).grid(row=0, column=1, sticky="w", padx=SP_8, pady=SP_4)

        tk.Label(meta_grid, text="Tanggal Retur:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).grid(row=0, column=2, sticky="w", pady=SP_4)
        tk.Label(meta_grid, text=self.ret_data.get("return_date", "-"), font=(FONT_NAME, 9), fg=TEXT_PRIMARY, bg=BG_SURFACE_CARD).grid(row=0, column=3, sticky="w", padx=SP_8, pady=SP_4)

        # Row 2
        tk.Label(meta_grid, text="Supplier Tujuan:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).grid(row=1, column=0, sticky="w", pady=SP_4)
        tk.Label(meta_grid, text=f"{self.ret_data.get('supplier_name', '-')} ({self.ret_data.get('supplier_code', '-')})", font=(FONT_NAME, 9, "bold"), fg=TEXT_PRIMARY, bg=BG_SURFACE_CARD).grid(row=1, column=1, sticky="w", padx=SP_8, pady=SP_4)

        tk.Label(meta_grid, text="Rujukan Penerimaan (BPB):", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).grid(row=1, column=2, sticky="w", pady=SP_4)
        tk.Label(meta_grid, text=self.ret_data.get("receipt_no", "-"), font=(FONT_NAME, 9), fg=COLOR_YELLOW, bg=BG_SURFACE_CARD).grid(row=1, column=3, sticky="w", padx=SP_8, pady=SP_4)

        # Row 3
        tk.Label(meta_grid, text="Petugas Input:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).grid(row=2, column=0, sticky="w", pady=SP_4)
        tk.Label(meta_grid, text=self.ret_data.get("processed_by", "-"), font=(FONT_NAME, 9), fg=TEXT_PRIMARY, bg=BG_SURFACE_CARD).grid(row=2, column=1, sticky="w", padx=SP_8, pady=SP_4)

        tk.Label(meta_grid, text="Alasan Utama:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).grid(row=2, column=2, sticky="w", pady=SP_4)
        tk.Label(meta_grid, text=self.ret_data.get("reason", "-"), font=(FONT_NAME, 9, "italic"), fg=COLOR_RED, bg=BG_SURFACE_CARD).grid(row=2, column=3, sticky="w", padx=SP_8, pady=SP_4)

        # Product Table Card
        prod_card = ctk.CTkFrame(main_frame, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        prod_card.pack(fill="both", expand=True)

        p_inner = tk.Frame(prod_card, bg=BG_SURFACE_CARD, padx=SP_16, pady=SP_12)
        p_inner.pack(fill="both", expand=True)

        tk.Label(p_inner, text="DAFTAR BARANG YANG DIRETUR KE SUPPLIER", font=(FONT_NAME, 10, "bold"), fg=COLOR_CYAN, bg=BG_SURFACE_CARD).pack(anchor="w", pady=(SP_0, SP_8))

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
        tree.column("qty", width=70, anchor="center")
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
                f"{item.get('return_qty', 0):,.0f}".replace(",", "."),
                item.get("unit", "PCS"),
                format_rupiah(item.get("buy_price", 0.0)),
                format_rupiah(item.get("subtotal", 0.0)),
                item.get("reason", "-")
            ), tags=(get_zebra_tag(idx - 1),))

        # Total Card
        tot_card = tk.Frame(p_inner, bg=BG_INPUT_MUTED, padx=SP_12, pady=SP_8, relief="solid", bd=1)
        tot_card.pack(fill="x", pady=(SP_10, SP_0))

        tot_amount = float(self.ret_data.get("total_amount", sum(float(i.get("subtotal", 0.0)) for i in items)) or 0.0)
        tax_amount = float(self.ret_data.get("tax_amount", 0.0) or 0.0)
        tax_pct = float(self.ret_data.get("tax_percent", 0.0) or 0.0)
        grand_total = float(self.ret_data.get("grand_total", tot_amount + tax_amount) or (tot_amount + tax_amount))

        if tax_amount > 0:
            tk.Label(tot_card, text=f"DPP: {format_rupiah(tot_amount)}  |  PPN Masukan Retur ({tax_pct:g}%): {format_rupiah(tax_amount)}", font=(FONT_NAME, 9, "bold"), fg=TEXT_MUTED, bg=BG_INPUT_MUTED).pack(side="left")
            tk.Label(tot_card, text=f"GRAND TOTAL: {format_rupiah(grand_total)}", font=(FONT_NAME, 11, "bold"), fg=COLOR_GREEN, bg=BG_INPUT_MUTED).pack(side="right")
        else:
            tk.Label(tot_card, text="TOTAL NILAI DOKUMEN RETUR PEMBELIAN:", font=(FONT_NAME, 10, "bold"), fg=TEXT_PRIMARY, bg=BG_INPUT_MUTED).pack(side="left")
            tk.Label(tot_card, text=format_rupiah(tot_amount), font=(FONT_NAME, 12, "bold"), fg=COLOR_GREEN, bg=BG_INPUT_MUTED).pack(side="right")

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
            wb = openpyxl.Workbook()
            ws = wb.active
            ws.title = "Detail Retur"

            ws["A1"] = f"DOKUMEN RETUR PEMBELIAN: {ret_no}"
            ws["A1"].font = Font(name="Segoe UI", size=13, bold=True, color="004D40")
            tot_amount = float(ret_data.get("total_amount", sum(float(i.get("subtotal", 0.0)) for i in items_list)) or 0.0)
            tax_amount = float(ret_data.get("tax_amount", 0.0) or 0.0)
            tax_pct = float(ret_data.get("tax_percent", 0.0) or 0.0)
            grand_total = float(ret_data.get("grand_total", tot_amount + tax_amount) or (tot_amount + tax_amount))
            ws["A2"] = f"Supplier: {ret_data.get('supplier_name', '-')} | Tgl: {ret_data.get('return_date', '-')} | DPP: Rp {tot_amount:,.2f} | PPN ({tax_pct:g}%): Rp {tax_amount:,.2f} | Grand Total: Rp {grand_total:,.2f}"

            headers = ["No", "Deskripsi Produk", "Barcode", "Qty Retur", "Satuan", "Harga Beli (Rp)", "Subtotal Retur (Rp)", "Alasan"]
            ws.append([])
            ws.append(headers)

            for idx, item in enumerate(items_list, start=1):
                ws.append([
                    idx,
                    item.get("product_name", "-"),
                    item.get("barcode", "-"),
                    item.get("return_qty", 0),
                    item.get("unit", "PCS"),
                    item.get("buy_price", 0.0),
                    item.get("subtotal", 0.0),
                    item.get("reason", "-")
                ])

            wb.save(filename)
            return filename

        def _on_done(res):
            if res:
                messagebox.showinfo("Export Sukses", f"File berhasil disimpan ke:\n{res}", parent=self)

        def _on_error(err):
            messagebox.showerror("Export Gagal", f"Gagal mengekspor: {err}", parent=self)

        run_in_background(_bg_task, on_done=_on_done, on_error=_on_error, root=self)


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
        container = tk.Frame(self, bg=BG_MAIN, padx=SP_16, pady=SP_12)
        container.pack(fill="both", expand=True)

        # 1. Header Card
        header_card = ctk.CTkFrame(container, fg_color=BG_SURFACE, corner_radius=10, border_width=1, border_color=BORDER_DEFAULT)
        header_card.pack(fill="x", pady=(SP_0, SP_10))

        head_row = tk.Frame(header_card, bg=BG_SURFACE, padx=SP_16, pady=SP_10)
        head_row.pack(fill="x")

        tk.Label(
            head_row,
            text="LAPORAN RETUR PEMBELIAN KE SUPPLIER",
            font=(FONT_NAME, 12, "bold"),
            fg=COLOR_CYAN,
            bg=BG_SURFACE
        ).pack(side="left")

        btn_refresh = create_btn_secondary(
            head_row, text="Refresh Data", command=self.load_data, size="sm"
        )
        btn_refresh.pack(side="right")

        # 2. KPI Cards Frame (4 Kolom Ringkasan)
        kpi_frame = tk.Frame(container, bg=BG_MAIN)
        kpi_frame.pack(fill="x", pady=(SP_0, SP_10))
        for i in range(4):
            kpi_frame.columnconfigure(i, weight=1)

        self.kpi_cards = {}
        cards_cfg = [
            ("total_count", "TOTAL DOKUMEN RETUR", "0 Dokumen", BG_DARK_RED, COLOR_RED),
            ("total_qty", "TOTAL KUANTITAS DIRETUR", "0 Unit / PCS", BG_DARK_BLUE, COLOR_CYAN),
            ("total_amount", "TOTAL DPP RETUR", "Rp 0", BG_DARK_TEAL, COLOR_GREEN),
            ("total_tax", "PPN MASUKAN DIRETUR", "Rp 0", BG_DARK_PURPLE, COLOR_PURPLE),
        ]
        for col_idx, (key, title, default_val, border_col, text_col) in enumerate(cards_cfg):
            card = ctk.CTkFrame(kpi_frame, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
            card.grid(row=0, column=col_idx, sticky="ew", padx=SP_4 if 0 < col_idx < 3 else SP_0)

            inner = tk.Frame(card, bg=BG_SURFACE_CARD, padx=SP_12, pady=SP_10)
            inner.pack(fill="both", expand=True)

            tk.Label(inner, text=title, font=(FONT_NAME, 8, "bold"), fg=TEXT_MUTED, bg=BG_SURFACE_CARD).pack(anchor="w")
            lbl_val = tk.Label(inner, text=default_val, font=(FONT_NAME, 14, "bold"), fg=text_col, bg=BG_SURFACE_CARD)
            lbl_val.pack(anchor="w", pady=(SP_4, SP_0))
            self.kpi_cards[key] = lbl_val

        # 3. Main Content Card
        main_card = ctk.CTkFrame(container, fg_color=BG_SURFACE_CARD, corner_radius=10, border_width=1, border_color=BORDER_DEFAULT)
        main_card.pack(fill="both", expand=True)

        # 4. Toolbar Filter
        tb = tk.Frame(main_card, bg=BG_SURFACE_CARD, padx=SP_16, pady=SP_10)
        tb.pack(fill="x")

        # Start Date
        tk.Label(tb, text="Periode:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left", padx=(SP_0, SP_4))
        self.ent_start_date = ctk.CTkEntry(
            tb, font=(FONT_NAME, 10), width=95, height=28,
            fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, border_color=BORDER_DEFAULT, corner_radius=4
        )
        self.ent_start_date.pack(side="left", padx=(SP_0, SP_2))
        self.ent_start_date.insert(0, (get_today_wib() - timedelta(days=30)).strftime("%Y-%m-%d"))

        btn_start_cal = create_btn_outline(
            tb, text="Pilih Tgl", size="sm", command=lambda: self._open_datepicker(self.ent_start_date, companion_entry=self.ent_end_date)
        )
        btn_start_cal.pack(side="left", padx=(SP_0, SP_6))

        tk.Label(tb, text="s/d", font=(FONT_NAME, 9), fg=TEXT_MUTED, bg=BG_SURFACE_CARD).pack(side="left", padx=(SP_0, SP_6))

        # End Date
        self.ent_end_date = ctk.CTkEntry(
            tb, font=(FONT_NAME, 10), width=95, height=28,
            fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, border_color=BORDER_DEFAULT, corner_radius=4
        )
        self.ent_end_date.pack(side="left", padx=(SP_0, SP_2))
        self.ent_end_date.insert(0, get_today_wib().strftime("%Y-%m-%d"))

        btn_end_cal = create_btn_outline(
            tb, text="Pilih Tgl", size="sm", command=lambda: self._open_datepicker(self.ent_end_date, companion_entry=self.ent_start_date)
        )
        btn_end_cal.pack(side="left", padx=(SP_0, SP_10))

        # Supplier Filter
        tk.Label(tb, text="Supplier:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left", padx=(SP_0, SP_4))
        self.cb_supplier = ttk.Combobox(tb, values=["Semua Supplier"], state="readonly", width=18)
        self.cb_supplier.current(0)
        self.cb_supplier.pack(side="left", padx=(SP_0, SP_10), ipady=2)
        self.cb_supplier.bind("<<ComboboxSelected>>", lambda e: self.load_data(reset_page=True))

        # Search Query
        tk.Label(tb, text="Cari:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left", padx=(SP_0, SP_4))
        self.ent_search = ctk.CTkEntry(
            tb, placeholder_text="No. Retur / BPB / Supplier...", font=(FONT_NAME, 10), width=180, height=28,
            fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, placeholder_text_color=TEXT_PLACEHOLDER,
            border_color=BORDER_DEFAULT, corner_radius=4
        )
        self.ent_search.pack(side="left", padx=(SP_0, SP_8))
        self.ent_search.bind("<Return>", lambda e: self.load_data(reset_page=True))
        attach_focus_lifecycle(self.ent_search)

        btn_filter = create_btn_primary(
            tb, text="Terapkan Filter", command=self.load_data, size="sm"
        )
        btn_filter.pack(side="left", padx=SP_2)

        btn_reset = create_btn_secondary(
            tb, text="Reset", command=self._reset_filters, size="sm"
        )
        btn_reset.pack(side="left", padx=SP_2)

        # Export Buttons
        btn_export_excel = create_btn_success(
            tb, text="Export Excel", command=self._export_excel, size="sm"
        )
        btn_export_excel.pack(side="right", padx=(SP_4, SP_0))

        btn_export_csv = create_btn_outline(
            tb, text="CSV", command=self._export_csv, size="sm"
        )
        btn_export_csv.pack(side="right", padx=(SP_0, SP_4))

        # 6. Pagination Footer (Dipasang side="bottom" lebih dulu agar tidak terpotong di layar 1366x768)
        self.paginator = TablePaginator(
            main_card, on_page_changed_callback=lambda: self.load_data(reset_page=False),
            page_size=25, bg=BG_SURFACE_CARD, fg=TEXT_PRIMARY
        )
        self.paginator.pack(fill="x", side="bottom", padx=SP_12, pady=SP_6)

        # 5. Treeview Table & Scrollbars
        table_frame = tk.Frame(main_card, bg=BG_SURFACE_CARD, padx=SP_12)
        table_frame.pack(fill="both", expand=True, pady=(SP_0, SP_6))

        columns = (
            "no", "return_no", "date", "receipt_no", "supplier_name", "total_qty",
            "total_amount", "tax_amount", "grand_total", "reason", "processed_by"
        )
        self.tree = ttk.Treeview(table_frame, columns=columns, show="headings", selectmode="browse")

        self.tree.heading("no", text="No")
        self.tree.heading("return_no", text="No. Retur Pembelian")
        self.tree.heading("date", text="Tanggal Retur")
        self.tree.heading("receipt_no", text="Ref. BPB / LPB")
        self.tree.heading("supplier_name", text="Nama Supplier")
        self.tree.heading("total_qty", text="Total Qty")
        self.tree.heading("total_amount", text="DPP (Rp)")
        self.tree.heading("tax_amount", text="PPN Retur (Rp)")
        self.tree.heading("grand_total", text="Grand Total (Rp)")
        self.tree.heading("reason", text="Alasan Retur")
        self.tree.heading("processed_by", text="Petugas")

        self.tree.column("no", width=35, anchor="center")
        self.tree.column("return_no", width=140, anchor="w")
        self.tree.column("date", width=95, anchor="center")
        self.tree.column("receipt_no", width=120, anchor="center")
        self.tree.column("supplier_name", width=180, anchor="w")
        self.tree.column("total_qty", width=75, anchor="center")
        self.tree.column("total_amount", width=115, anchor="e")
        self.tree.column("tax_amount", width=115, anchor="e")
        self.tree.column("grand_total", width=115, anchor="e")
        self.tree.column("reason", width=140, anchor="w")
        self.tree.column("processed_by", width=100, anchor="w")

        setup_treeview_zebra_striping(self.tree)

        v_scroll = ttk.Scrollbar(table_frame, orient="vertical", command=self.tree.yview)
        h_scroll = ttk.Scrollbar(table_frame, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=v_scroll.set, xscrollcommand=h_scroll.set)

        self.tree.pack(side="left", fill="both", expand=True)
        v_scroll.pack(side="right", fill="y")
        self.tree.bind("<Double-1>", lambda e: self._on_row_double_click())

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

    def _reset_filters(self):
        self.ent_start_date.delete(0, "end")
        self.ent_start_date.insert(0, (get_today_wib() - timedelta(days=30)).strftime("%Y-%m-%d"))
        self.ent_end_date.delete(0, "end")
        self.ent_end_date.insert(0, get_today_wib().strftime("%Y-%m-%d"))
        self.cb_supplier.current(0)
        self.ent_search.delete(0, "end")
        self.load_data()

    def load_data(self, reset_page=True):
        if self.is_loading:
            return
        self.is_loading = True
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
                messagebox.showerror("Error", f"Gagal memuat data retur pembelian: {err}", parent=self)

        run_in_background(_task, on_done=_on_success, on_error=_on_error)

    def apply_filter(self):
        self.load_data(reset_page=True)

    def _update_kpi(self, summary):
        tot_count = int(summary.get("total_count", len(self.filtered_data)) or 0)
        tot_qty = float(summary.get("total_qty", 0) or 0)
        tot_amount = float(summary.get("total_amount", 0.0) or 0.0)
        tot_tax = float(summary.get("total_tax_amount", 0.0) or 0.0)

        self.kpi_cards["total_count"].configure(text=f"{tot_count:,} Dokumen".replace(",", "."))
        self.kpi_cards["total_qty"].configure(text=f"{tot_qty:,.0f} Unit / PCS".replace(",", "."))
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
                f"{total_qty:,.0f}".replace(",", "."),
                format_rupiah(tot_amt),
                format_rupiah(tax_amt) if tax_amt > 0 else "-",
                format_rupiah(g_tot),
                ret.get("reason", "-"),
                ret.get("processed_by", "-")
            ), tags=(get_zebra_tag(idx),))
        self.paginator.update_pagination(getattr(self, "total_count", len(self.filtered_data)))


    def _on_row_double_click(self):
        sel = self.tree.selection()
        if not sel:
            return
        row_id = sel[0]
        ret_obj = next((r for r in self.filtered_data if str(r.get("id")) == str(row_id)), None)
        if ret_obj:
            PurchaseReturnDetailModal(self, ret_obj)

    def _fetch_full_snapshot(self):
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
        return api_client.get_all_purchase_returns(
            store_id=store_id, supplier_id=supp_id, start_date=start_d, end_date=end_d, q=q
        )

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

        store_id = client_config.get("store_id", 1)
        start_d = self.ent_start_date.get().strip() or None
        end_d = self.ent_end_date.get().strip() or None
        supp_id = self.selected_supplier_id
        q = self.ent_search.get().strip() or None
        print_time_str = get_now_wib().strftime('%d/%m/%Y %H:%M:%S')

        def _bg_task():
            full = api_client.get_all_purchase_returns(
                store_id=store_id, start_date=start_d, end_date=end_d,
                supplier_id=supp_id, q=q
            )
            if not full:
                return {"empty": True}

            wb = openpyxl.Workbook()
            ws = wb.active
            ws.title = "Retur Pembelian"

            # Header Styling
            title_font = Font(name="Segoe UI", size=14, bold=True, color="004D40")
            header_font = Font(name="Segoe UI", size=10, bold=True, color="FFFFFF")
            header_fill = PatternFill(start_color="0F766E", end_color="0F766E", fill_type="solid")
            thin_border = Border(
                left=Side(style='thin', color='CCCCCC'), right=Side(style='thin', color='CCCCCC'),
                top=Side(style='thin', color='CCCCCC'), bottom=Side(style='thin', color='CCCCCC')
            )

            # Title Block
            ws["A1"] = "LAPORAN RETUR PEMBELIAN KE SUPPLIER"
            ws["A1"].font = title_font
            ws["A2"] = f"Dicetak pada: {print_time_str} WIB | Total Dokumen: {len(full)}"
            ws["A2"].font = Font(name="Segoe UI", size=9, italic=True)

            headers = [
                "No", "No. Retur", "Tanggal Retur", "Ref. BPB / LPB", "Nama Supplier",
                "Total Qty", "DPP (Rp)", "PPN Retur (Rp)", "Grand Total (Rp)", "Alasan Retur", "Petugas"
            ]
            ws.append([])
            ws.append(headers)

            for col_num in range(1, len(headers) + 1):
                cell = ws.cell(row=4, column=col_num)
                cell.font = header_font
                cell.fill = header_fill
                cell.alignment = Alignment(horizontal="center", vertical="center")

            for idx, r in enumerate(full, start=1):
                items = r.get("items", [])
                tot_qty = sum(float(it.get("return_qty", 0)) for it in items)
                tot_amt = float(r.get("total_amount", 0.0) or 0.0)
                tax_amt = float(r.get("tax_amount", 0.0) or 0.0)
                g_tot = float(r.get("grand_total", tot_amt + tax_amt) or (tot_amt + tax_amt))
                row_vals = [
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
                ]
                ws.append(row_vals)
                for col_num in range(1, len(headers) + 1):
                    c = ws.cell(row=4 + idx, column=col_num)
                    c.border = thin_border
                    if col_num in (6, 7, 8, 9):
                        c.alignment = Alignment(horizontal="right")
                    elif col_num in (1, 3, 4):
                        c.alignment = Alignment(horizontal="center")

            for col in ws.columns:
                max_len = max(len(str(cell.value or '')) for cell in col)
                col_letter = get_column_letter(col[0].column)
                ws.column_dimensions[col_letter].width = max(max_len + 3, 12)

            wb.save(filename)
            return {"empty": False, "filename": filename}

        def _on_done(res):
            if not res:
                return
            if res.get("empty"):
                messagebox.showinfo("Export", "Tidak ada data retur untuk dieskpor!", parent=self)
            else:
                messagebox.showinfo("Export Sukses", f"Laporan berhasil disimpan ke:\n{res.get('filename')}", parent=self)

        def _on_error(err):
            messagebox.showerror("Export Gagal", f"Gagal mengekspor Excel: {err}", parent=self)

        run_in_background(_bg_task, on_done=_on_done, on_error=_on_error, root=self)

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

        full = self._fetch_full_snapshot()
        if not full:
            messagebox.showinfo("Export", "Tidak ada data retur untuk dieskpor!", parent=self)
            return

        try:
            with open(filename, "w", newline="", encoding="utf-8-sig") as f:
                writer = csv.writer(f)
                writer.writerow([
                    "No", "No. Retur", "Tanggal Retur", "Ref. BPB / LPB", "Nama Supplier",
                    "Total Qty", "DPP (Rp)", "PPN Retur (Rp)", "Grand Total (Rp)", "Alasan Retur", "Petugas"
                ])
                for idx, r in enumerate(full, start=1):
                    items = r.get("items", [])
                    tot_qty = sum(float(it.get("return_qty", 0)) for it in items)
                    tot_amt = float(r.get("total_amount", 0.0) or 0.0)
                    tax_amt = float(r.get("tax_amount", 0.0) or 0.0)
                    g_tot = float(r.get("grand_total", tot_amt + tax_amt) or (tot_amt + tax_amt))
                    writer.writerow([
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
            messagebox.showinfo("Export Sukses", f"Laporan CSV berhasil disimpan ke:\n{filename}", parent=self)
        except Exception as e:
            messagebox.showerror("Export Gagal", f"Gagal mengekspor CSV: {e}", parent=self)
