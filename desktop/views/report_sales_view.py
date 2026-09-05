import tkinter as tk
from tkinter import ttk, messagebox, filedialog
import customtkinter as ctk
import csv
from datetime import date, datetime, timedelta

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


class SalesDetailModal(tk.Toplevel):
    """
    Modal Dialog Rincian Dokumen Struk Transaksi Penjualan (Read-Only)
    Menampilkan informasi lengkap kasir, shift, pelanggan, metode bayar, dan rincian produk yang terjual.
    """
    def __init__(self, parent, trx_data):
        super().__init__(parent)
        self.trx_data = trx_data
        self.title(f"Rincian Struk Transaksi: {trx_data.get('transaction_no', '-')}")
        self.geometry("1120x700")
        self.minsize(1000, 580)
        self.configure(bg=BG_MAIN)
        self.transient(parent)
        try:
            self.grab_set()
        except Exception:
            pass

        self._build_ui()
        center_window(self, 1120, 700, parent)

    def _build_ui(self):
        # 1. Header Bar
        header = tk.Frame(self, bg=BG_MODAL_HEADER, padx=SP_16, pady=SP_12)
        header.pack(fill="x", side="top")

        tk.Label(
            header, text="🧾 RINCIAN STRUK TRANSAKSI PENJUALAN",
            font=(FONT_NAME, 12, "bold"), fg=COLOR_CYAN, bg=BG_MODAL_HEADER
        ).pack(side="left")

        lbl_no = tk.Label(
            header, text=f"No. {self.trx_data.get('transaction_no', '-')}",
            font=(FONT_NAME, 11, "bold"), fg=TEXT_ON_DARK, bg=BG_SIDEBAR_HOVER,
            padx=SP_12, pady=SP_4, relief="solid", bd=1
        )
        lbl_no.pack(side="right")

        # Main Container with Padding
        body = tk.Frame(self, bg=BG_MAIN, padx=SP_16, pady=SP_12)
        body.pack(fill="both", expand=True)

        # 2. Metadata Cards (3 Kolom Ringkasan Informasi)
        meta_card = ctk.CTkFrame(body, fg_color=BG_SURFACE_CARD, corner_radius=10, border_width=1, border_color=BORDER_DEFAULT)
        meta_card.pack(fill="x", pady=(SP_0, SP_10))

        meta_inner = tk.Frame(meta_card, bg=BG_SURFACE_CARD, padx=SP_16, pady=SP_10)
        meta_inner.pack(fill="x")

        for col_idx in range(3):
            meta_inner.columnconfigure(col_idx, weight=1)

        # Kolom 1: Transaksi & Waktu
        col1 = tk.Frame(meta_inner, bg=BG_SURFACE_CARD)
        col1.grid(row=0, column=0, sticky="nw", padx=(SP_0, SP_10))
        self._add_meta_row(col1, "No. Struk", self.trx_data.get("transaction_no", "-"), is_bold=True)
        self._add_meta_row(col1, "Waktu Transaksi", self.trx_data.get("created_at", "-"))
        self._add_meta_row(col1, "Status Transaksi", self.trx_data.get("status", "COMPLETED"), is_badge=True)

        # Kolom 2: Petugas Kasir & Pelanggan
        col2 = tk.Frame(meta_inner, bg=BG_SURFACE_CARD)
        col2.grid(row=0, column=1, sticky="nw", padx=SP_10)
        self._add_meta_row(col2, "Kasir Bertugas", self.trx_data.get("cashier_name", "-"))
        self._add_meta_row(col2, "Shift Kerja", self.trx_data.get("shift_number", "-"))
        self._add_meta_row(col2, "Pelanggan / Member", self.trx_data.get("customer_name", "Umum"))

        # Kolom 3: Pembayaran & Grand Total
        col3 = tk.Frame(meta_inner, bg=BG_SURFACE_CARD)
        col3.grid(row=0, column=2, sticky="nw", padx=(SP_10, SP_0))
        pm = self.trx_data.get("payment_method", "CASH")
        self._add_meta_row(col3, "Metode Pembayaran", pm, is_bold=True)
        self._add_meta_row(col3, "Total Pembayaran", format_rupiah(self.trx_data.get("grand_total", 0)), is_green=True)
        if self.trx_data.get("pay_amount"):
            self._add_meta_row(col3, "Nominal Bayar / Kembali", f"{format_rupiah(self.trx_data.get('pay_amount', 0))} / {format_rupiah(self.trx_data.get('change_amount', 0))}")

        # 3. Item List Card (Treeview)
        table_card = ctk.CTkFrame(body, fg_color=BG_SURFACE_CARD, corner_radius=10, border_width=1, border_color=BORDER_DEFAULT)
        table_card.pack(fill="both", expand=True)

        tbl_box = tk.Frame(table_card, bg=BG_SURFACE_CARD, padx=SP_12, pady=SP_10)
        tbl_box.pack(fill="both", expand=True)

        tk.Label(
            tbl_box, text="📦 DAFTAR BARANG YANG DIBELI",
            font=(FONT_NAME, 10, "bold"), fg=COLOR_BLUE, bg=BG_SURFACE_CARD
        ).pack(anchor="w", pady=(SP_0, SP_6))

        cols = ("no", "barcode", "name", "qty", "unit", "sell_price", "discount", "subtotal")
        self.tree = ttk.Treeview(tbl_box, columns=cols, show="headings", selectmode="browse")

        self.tree.heading("no", text="#")
        self.tree.heading("barcode", text="Barcode SKU")
        self.tree.heading("name", text="Nama Produk / Barang")
        self.tree.heading("qty", text="Qty")
        self.tree.heading("unit", text="Satuan")
        self.tree.heading("sell_price", text="Harga Jual (Rp)")
        self.tree.heading("discount", text="Diskon (Rp)")
        self.tree.heading("subtotal", text="Subtotal (Rp)")

        self.tree.column("no", width=36, anchor="center")
        self.tree.column("barcode", width=120, anchor="w")
        self.tree.column("name", width=360, anchor="w")
        self.tree.column("qty", width=60, anchor="center")
        self.tree.column("unit", width=65, anchor="center")
        self.tree.column("sell_price", width=110, anchor="e")
        self.tree.column("discount", width=95, anchor="e")
        self.tree.column("subtotal", width=130, anchor="e")

        sb_y = ttk.Scrollbar(tbl_box, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb_y.set)

        self.tree.pack(side="left", fill="both", expand=True)
        sb_y.pack(side="right", fill="y")

        setup_treeview_zebra_striping(self.tree)
        self._populate_items()

        # 4. Bottom Summary & Close Action
        bot_bar = tk.Frame(self, bg=BG_MAIN, padx=SP_16, pady=SP_10)
        bot_bar.pack(fill="x", side="bottom")

        tot_sku = len(self.trx_data.get("items", []))
        tot_qty = sum(it.get("qty", 0) for it in self.trx_data.get("items", []))
        tot_val = self.trx_data.get("grand_total", 0)

        lbl_summary = tk.Label(
            bot_bar,
            text=f"Total Item: {tot_sku} SKU  |  Total Unit: {tot_qty} Pcs  |  Grand Total: {format_rupiah(tot_val)}",
            font=(FONT_NAME, 10, "bold"), fg=TEXT_PRIMARY, bg=BG_MAIN
        )
        lbl_summary.pack(side="left")

        btn_close = create_btn_secondary(
            bot_bar, text="Tutup Rincian", size="md",
            command=self.destroy
        )
        btn_close.pack(side="right")

        self.btn_reprint = create_btn_primary(
            bot_bar, text="🖨️ Cetak Ulang Struk", size="md",
            command=self._do_reprint_receipt
        )
        self.btn_reprint.pack(side="right", padx=(SP_0, SP_8))

    def _do_reprint_receipt(self):
        """Mencetak ulang struk transaksi terpilih ke printer thermal dengan watermark cetak ulang."""
        self.btn_reprint.configure(text="⏳ Mencetak...", state="disabled")
        self.update_idletasks()

        def _worker():
            try:
                from desktop.receipt_formatter import ReceiptFormatter
                from desktop.thermal_printer import print_receipt_silent

                # Siapkan payload struk dengan metadata toko
                receipt_payload = dict(self.trx_data)
                if not receipt_payload.get("store_name"):
                    receipt_payload["store_name"] = client_config.get("store_name", "TOKOKU POS")
                if not receipt_payload.get("store_address"):
                    receipt_payload["store_address"] = client_config.get("store_address", "")
                if not receipt_payload.get("store_phone"):
                    receipt_payload["store_phone"] = client_config.get("store_phone", "")

                tmpl = client_config.get("active_receipt_template") or {}
                col_w = tmpl.get("col_width") or (42 if tmpl.get("paper_size") == "80mm" else 32)

                # Format struk standar
                base_text = ReceiptFormatter.format_sale_receipt(receipt_payload, width=col_w, template=tmpl)

                # Tambahkan penanda resmi *** SALINAN / CETAK ULANG *** di bagian atas
                sep = "=" * col_w
                reprint_banner = f"{sep}\n{'*** SALINAN / CETAK ULANG ***'.center(col_w)}\n"
                final_receipt_text = reprint_banner + base_text

                printer_name = client_config.get("printer_name")
                print_receipt_silent(
                    final_receipt_text,
                    printer_name=printer_name,
                    open_drawer=False,  # Jangan membuka laci kasir saat hanya cetak ulang
                    auto_cut=True
                )

                def _on_success():
                    if self.winfo_exists():
                        self.btn_reprint.configure(text="🖨️ Cetak Ulang Struk", state="normal")
                        trx_no = self.trx_data.get("transaction_no", "-")
                        messagebox.showinfo(
                            "Cetak Ulang Berhasil",
                            f"Struk transaksi {trx_no} berhasil dikirim ke printer thermal.",
                            parent=self
                        )

                try:
                    if self.winfo_exists():
                        self.after(0, _on_success)
                except Exception:
                    pass

            except Exception as ex:
                def _on_error(err=str(ex)):
                    if self.winfo_exists():
                        self.btn_reprint.configure(text="🖨️ Cetak Ulang Struk", state="normal")
                        messagebox.showerror(
                            "Gagal Mencetak Struk",
                            f"Terjadi kesalahan saat mencetak struk:\n{err}\n\nPastikan printer thermal terhubung dan driver printer terpasang.",
                            parent=self
                        )

                try:
                    if self.winfo_exists():
                        self.after(0, _on_error)
                except Exception:
                    pass


        import threading
        threading.Thread(target=_worker, daemon=True).start()


    def _add_meta_row(self, parent, label, val, is_bold=False, is_green=False, is_badge=False):
        row = tk.Frame(parent, bg=BG_SURFACE_CARD)
        row.pack(fill="x", pady=SP_2)

        tk.Label(
            row, text=f"{label}:", font=(FONT_NAME, 9), fg=TEXT_MUTED, bg=BG_SURFACE_CARD, width=16, anchor="w"
        ).pack(side="left")

        if is_badge:
            badge_bg = "#dcfce7" if val in ("COMPLETED", "SELESAI") else "#fee2e2"
            badge_fg = "#15803d" if val in ("COMPLETED", "SELESAI") else "#b91c1c"
            lbl = tk.Label(
                row, text=f" {val} ", font=(FONT_NAME, 9, "bold"),
                fg=badge_fg, bg=badge_bg, padx=SP_4, pady=SP_2
            )
            lbl.pack(side="left")
        else:
            fg_color = COLOR_GREEN if is_green else (TEXT_PRIMARY if not is_bold else COLOR_PRIMARY)
            fn_weight = "bold" if (is_bold or is_green) else "normal"
            tk.Label(
                row, text=str(val), font=(FONT_NAME, 9, fn_weight),
                fg=fg_color, bg=BG_SURFACE_CARD, anchor="w"
            ).pack(side="left")

    def _populate_items(self):
        items = self.trx_data.get("items", [])
        for idx, item in enumerate(items, 1):
            tag = get_zebra_tag(idx - 1)
            self.tree.insert("", "end", values=(
                idx,
                item.get("barcode", "-"),
                item.get("name", "-"),
                item.get("qty", 0),
                item.get("unit", "PCS"),
                format_rupiah(item.get("sell_price", 0)),
                format_rupiah(item.get("discount", 0)),
                format_rupiah(item.get("subtotal", 0))
            ), tags=(tag,))


class ReportSalesView(ctk.CTkFrame):
    """
    Halaman Laporan Penjualan & Transaksi Kasir Toko
    Memungkinkan audit struk transaksi, filter rentang tanggal, shift, pelanggan, serta ekspor Excel.
    """
    def __init__(self, parent, controller=None):
        super().__init__(parent, fg_color=BG_MAIN)
        self.controller = controller

        self.transactions_data = []
        self.filtered_data = []
        self.customers_list = []
        self.shifts_list = []
        self._is_server_paginated = False

        self.sort_column = "created_at"
        self.sort_reverse = True

        self._build_ui()
        is_unauth_main = getattr(controller, "__class__", None).__name__ == "MainWindow" and getattr(controller, "current_user", None) is None
        if not is_unauth_main:
            self.load_data()

    def _build_ui(self):
        # Main Outer Padding Container
        container = tk.Frame(self, bg=BG_MAIN, padx=SP_16, pady=SP_16)
        container.pack(fill="both", expand=True)

        # ---------------------------------------------------------------------
        # 1. HEADER BANNER & ACTIONS
        # ---------------------------------------------------------------------
        head_card = ctk.CTkFrame(container, fg_color=BG_SURFACE_CARD, corner_radius=10, border_width=1, border_color=BORDER_DEFAULT)
        head_card.pack(fill="x", pady=(SP_0, SP_10))

        head_inner = tk.Frame(head_card, bg=BG_SURFACE_CARD, padx=SP_16, pady=SP_10)
        head_inner.pack(fill="x")

        title_box = tk.Frame(head_inner, bg=BG_SURFACE_CARD)
        title_box.pack(side="left")

        tk.Label(
            title_box, text="📊 LAPORAN TRANSAKSI PENJUALAN KASIR",
            font=(FONT_NAME, 12, "bold"), fg=COLOR_PRIMARY, bg=BG_SURFACE_CARD
        ).pack(anchor="w")

        tk.Label(
            title_box, text="Audit Detail Struk Transaksi, Analisis Omzet per Kasir & Shift, dan Rincian Penjualan Barang",
            font=FONT_SMALL, fg=TEXT_MUTED, bg=BG_SURFACE_CARD
        ).pack(anchor="w")

        act_box = tk.Frame(head_inner, bg=BG_SURFACE_CARD)
        act_box.pack(side="right")

        self.btn_refresh = create_btn_secondary(
            act_box, text="🔄 Segarkan Data", size="md",
            command=self.load_data
        )
        self.btn_refresh.pack(side="left", padx=(SP_0, SP_8))

        self.btn_excel = create_btn_success(
            act_box, text="📊 Export ke Excel", size="md",
            command=self.export_excel
        )
        self.btn_excel.pack(side="left")

        # ---------------------------------------------------------------------
        # 2. FILTER & SEARCH CONTROLS CARD
        # ---------------------------------------------------------------------
        filt_card = ctk.CTkFrame(container, fg_color=BG_SURFACE_CARD, corner_radius=10, border_width=1, border_color=BORDER_DEFAULT)
        filt_card.pack(fill="x", pady=(SP_0, SP_10))

        filt_inner = tk.Frame(filt_card, bg=BG_SURFACE_CARD, padx=SP_16, pady=SP_10)
        filt_inner.pack(fill="x")

        # Baris 1 Filter: Rentang Tanggal + Preset + Pelanggan + Shift + Search
        filt_row = tk.Frame(filt_inner, bg=BG_SURFACE_CARD)
        filt_row.pack(fill="x")

        # Date Range Start (Default Hari Ini)
        tk.Label(filt_row, text="Periode:", font=FONT_SMALL, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left", padx=(SP_0, SP_4))
        self.ent_start_date = ctk.CTkEntry(
            filt_row, width=95, height=28, font=(FONT_NAME, 9),
            fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, border_color=BORDER_DEFAULT, corner_radius=6
        )
        self.ent_start_date.pack(side="left", padx=(SP_0, SP_2))
        self.ent_start_date.insert(0, str(date.today()))
        attach_focus_lifecycle(self.ent_start_date)

        btn_pick_start = create_btn_outline(
            filt_row, text="📅", size="sm",
            command=lambda: DatePickerModal(self.winfo_toplevel(), self.ent_start_date, initial_date_str=self.ent_start_date.get(), companion_entry=self.ent_end_date, max_range_days=31)
        )
        btn_pick_start.pack(side="left", padx=(SP_0, SP_4))

        tk.Label(filt_row, text="s.d", font=FONT_SMALL, fg=TEXT_MUTED, bg=BG_SURFACE_CARD).pack(side="left", padx=SP_2)

        # Date Range End (Default Hari Ini)
        self.ent_end_date = ctk.CTkEntry(
            filt_row, width=95, height=28, font=(FONT_NAME, 9),
            fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, border_color=BORDER_DEFAULT, corner_radius=6
        )
        self.ent_end_date.pack(side="left", padx=(SP_0, SP_2))
        self.ent_end_date.insert(0, str(date.today()))
        attach_focus_lifecycle(self.ent_end_date)

        btn_pick_end = create_btn_outline(
            filt_row, text="📅", size="sm",
            command=lambda: DatePickerModal(self.winfo_toplevel(), self.ent_end_date, initial_date_str=self.ent_end_date.get(), companion_entry=self.ent_start_date, max_range_days=31)
        )
        btn_pick_end.pack(side="left", padx=(SP_0, SP_8))

        # Pelanggan Combobox
        tk.Label(filt_row, text="Pelanggan:", font=FONT_SMALL, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left", padx=(SP_0, SP_4))
        self.cb_customer = ttk.Combobox(filt_row, values=["Semua Pelanggan"], state="readonly", width=15, font=(FONT_NAME, 9))
        self.cb_customer.current(0)
        self.cb_customer.pack(side="left", padx=(SP_0, SP_8), ipady=2)
        self.cb_customer.bind("<<ComboboxSelected>>", lambda e: self.load_data(reset_page=True))

        # Shift Combobox
        tk.Label(filt_row, text="Shift:", font=FONT_SMALL, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left", padx=(SP_0, SP_4))
        self.cb_shift = ttk.Combobox(filt_row, values=["Semua Shift"], state="readonly", width=12, font=(FONT_NAME, 9))
        self.cb_shift.current(0)
        self.cb_shift.pack(side="left", padx=(SP_0, SP_8), ipady=2)
        self.cb_shift.bind("<<ComboboxSelected>>", lambda e: self.load_data(reset_page=True))

        # Search Bar
        self.ent_search = ctk.CTkEntry(
            filt_row, placeholder_text="🔍 Cari No. Struk / Kasir / Pelanggan...", width=180, height=28, font=(FONT_NAME, 9),
            fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, placeholder_text_color=TEXT_PLACEHOLDER,
            border_color=BORDER_DEFAULT, corner_radius=6
        )
        self.ent_search.pack(side="left", padx=(SP_0, SP_6))
        self.ent_search.bind("<Return>", lambda e: self.load_data(reset_page=True))
        attach_focus_lifecycle(self.ent_search)

        # Action Buttons
        btn_filter = create_btn_secondary(
            filt_row, text="🔄 Filter", size="sm",
            command=lambda: self.load_data(reset_page=True)
        )
        btn_filter.pack(side="left", padx=(SP_0, SP_4))

        btn_today = create_btn_outline(
            filt_row, text="Hari Ini", size="sm",
            command=self._set_filter_today
        )
        btn_today.pack(side="left", padx=(SP_0, SP_4))

        btn_this_month = create_btn_outline(
            filt_row, text="Bulan Ini", size="sm",
            command=self._set_filter_this_month
        )
        btn_this_month.pack(side="left")

        # ---------------------------------------------------------------------
        # 3. KPI SUMMARY CARDS
        # ---------------------------------------------------------------------
        kpi_frame = tk.Frame(container, bg=BG_MAIN)
        kpi_frame.pack(fill="x", pady=(SP_0, SP_10))

        for i in range(4):
            kpi_frame.columnconfigure(i, weight=1)

        # KPI 1: Total Omzet Penjualan
        self.kpi_total_sales = self._create_kpi_card(
            kpi_frame, 0, "💰 TOTAL OMSET PENJUALAN", "Rp 0", COLOR_GREEN, "#dcfce7"
        )
        # KPI 2: Total Struk / Transaksi
        self.kpi_total_trxs = self._create_kpi_card(
            kpi_frame, 1, "🧾 TOTAL STRUK TRANSAKSI", "0 Transaksi", COLOR_BLUE, "#e0f2fe"
        )
        # KPI 3: Total Unit Terjual
        self.kpi_total_qty = self._create_kpi_card(
            kpi_frame, 2, "📦 TOTAL UNIT TERJUAL", "0 Pcs", COLOR_PURPLE, "#f3e8ff"
        )
        # KPI 4: Pelanggan Terlayani
        self.kpi_total_cust = self._create_kpi_card(
            kpi_frame, 3, "👥 PELANGGAN TERLAYANI", "0 Pelanggan", COLOR_YELLOW, "#fef3c7"
        )

        # ---------------------------------------------------------------------
        # 4. TABLE CARD & PAGINATION
        # ---------------------------------------------------------------------
        table_card = ctk.CTkFrame(container, fg_color=BG_SURFACE_CARD, corner_radius=10, border_width=1, border_color=BORDER_DEFAULT)
        table_card.pack(fill="both", expand=True)

        tbl_box = tk.Frame(table_card, bg=BG_SURFACE_CARD, padx=SP_12, pady=SP_10)
        tbl_box.pack(fill="both", expand=True)

        cols = ("no", "transaction_no", "created_at", "cashier_name", "shift_number", "customer_name", "item_count", "total_qty", "grand_total", "payment_method", "status")
        self.tree = ttk.Treeview(tbl_box, columns=cols, show="headings", selectmode="browse")

        self.tree.heading("no", text="#")
        self.tree.heading("transaction_no", text="No. Struk Transaksi", command=lambda: self._sort_by("transaction_no"))
        self.tree.heading("created_at", text="Tanggal & Jam", command=lambda: self._sort_by("created_at"))
        self.tree.heading("cashier_name", text="Kasir", command=lambda: self._sort_by("cashier_name"))
        self.tree.heading("shift_number", text="Shift", command=lambda: self._sort_by("shift_number"))
        self.tree.heading("customer_name", text="Pelanggan", command=lambda: self._sort_by("customer_name"))
        self.tree.heading("item_count", text="Total SKU", command=lambda: self._sort_by("item_count"))
        self.tree.heading("total_qty", text="Total Qty", command=lambda: self._sort_by("total_qty"))
        self.tree.heading("grand_total", text="Total Rupiah (Rp)", command=lambda: self._sort_by("grand_total"))
        self.tree.heading("payment_method", text="Metode Bayar", command=lambda: self._sort_by("payment_method"))
        self.tree.heading("status", text="Status", command=lambda: self._sort_by("status"))

        self.tree.column("no", width=36, anchor="center")
        self.tree.column("transaction_no", width=140, anchor="w")
        self.tree.column("created_at", width=135, anchor="center")
        self.tree.column("cashier_name", width=130, anchor="w")
        self.tree.column("shift_number", width=100, anchor="center")
        self.tree.column("customer_name", width=130, anchor="w")
        self.tree.column("item_count", width=70, anchor="center")
        self.tree.column("total_qty", width=70, anchor="center")
        self.tree.column("grand_total", width=130, anchor="e")
        self.tree.column("payment_method", width=95, anchor="center")
        self.tree.column("status", width=85, anchor="center")

        sb_y = ttk.Scrollbar(tbl_box, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb_y.set)
        sb_x = ttk.Scrollbar(tbl_box, orient="horizontal", command=self.tree.xview)
        self.tree.configure(xscrollcommand=sb_x.set)

        self.tree.pack(side="left", fill="both", expand=True)
        sb_y.pack(side="right", fill="y")
        sb_x.pack(side="bottom", fill="x")

        setup_treeview_zebra_striping(self.tree)
        self.tree.bind("<Double-1>", self._on_row_double_click)
        self.tree.bind("<Return>", self._on_row_double_click)

        # 5. Pagination Component (Selectable 15/25/50/100/Semua)
        self.paginator = TablePaginator(
            table_card, on_page_changed_callback=self._on_page_changed,
            page_size=25, bg=BG_SURFACE_CARD, fg=TEXT_PRIMARY
        )
        self.paginator.pack(fill="x", padx=SP_12, pady=(SP_0, SP_6))

    def _create_kpi_card(self, parent, col_idx, title, default_val, fg_color, bg_pill):
        card = ctk.CTkFrame(parent, fg_color=BG_SURFACE_CARD, corner_radius=10, border_width=1, border_color=BORDER_DEFAULT)
        card.grid(row=0, column=col_idx, sticky="nsew", padx=SP_4 if col_idx > 0 else (SP_0, SP_4))

        inner = tk.Frame(card, bg=BG_SURFACE_CARD, padx=SP_12, pady=SP_10)
        inner.pack(fill="both", expand=True)

        tk.Label(
            inner, text=title, font=(FONT_NAME, 8, "bold"), fg=TEXT_MUTED, bg=BG_SURFACE_CARD
        ).pack(anchor="w")

        lbl_val = tk.Label(
            inner, text=default_val, font=(FONT_NAME, 12, "bold"), fg=fg_color, bg=BG_SURFACE_CARD
        )
        lbl_val.pack(anchor="w", pady=(SP_4, SP_0))
        return lbl_val

    def _set_filter_today(self):
        t = str(date.today())
        self.ent_start_date.delete(0, "end")
        self.ent_start_date.insert(0, t)
        self.ent_end_date.delete(0, "end")
        self.ent_end_date.insert(0, t)
        self.load_data(reset_page=True)

    def _set_filter_this_month(self):
        today = date.today()
        first_day = today.replace(day=1)
        self.ent_start_date.delete(0, "end")
        self.ent_start_date.insert(0, str(first_day))
        self.ent_end_date.delete(0, "end")
        self.ent_end_date.insert(0, str(today))
        self.load_data(reset_page=True)

    def load_data(self, reset_page=True):
        """Memuat data transaksi dari API secara asinkron dengan True Server-Side Pagination & SQL Aggregation"""
        if reset_page:
            self.paginator.current_page = 1

        self.paginator.set_loading(True)

        sd = self.ent_start_date.get().strip()
        ed = self.ent_end_date.get().strip()
        store_id = client_config.get("store_id", 1)
        sel_cust = self.cb_customer.get() if hasattr(self, "cb_customer") else "Semua Pelanggan"
        sel_shift = self.cb_shift.get() if hasattr(self, "cb_shift") else "Semua Shift"
        q = self.ent_search.get().strip() if hasattr(self, "ent_search") else ""

        page = self.paginator.current_page
        eff_limit = None if self.paginator.current_page_size_str == "Semua" else self.paginator.page_size
        cust_name_param = sel_cust if sel_cust != "Semua Pelanggan" else None
        shift_num_param = sel_shift if sel_shift != "Semua Shift" else None
        need_meta = not hasattr(self, "customers_list") or not self.customers_list

        def _fetch():
            # 1. Server-Side SQL Aggregation Summary (instan <10ms untuk seluruh transaksi aktif)
            summary = api_client.get_pos_transactions_summary(
                store_id=store_id, start_date=sd or None, end_date=ed or None,
                customer_name=cust_name_param, shift_number=shift_num_param,
                q=q or None
            ) or {}

            # 2. Server-Side Paginated Transactions (hanya mengambil data untuk halaman aktif)
            trxs_res = api_client.get_pos_transactions(
                store_id=store_id, start_date=sd or None, end_date=ed or None,
                customer_name=cust_name_param, shift_number=shift_num_param,
                q=q or None,
                page=page,
                limit=eff_limit
            ) or {}

            # 3. Metadata combobox (di-cache setelah pemanggilan pertama)
            customers = api_client.get_customers() if need_meta else None
            shifts = api_client.get_shift_history(store_id=store_id, limit=100) if need_meta else None

            return summary, trxs_res, customers, shifts

        def _update_ui(result):
            if not self.winfo_exists():
                return
            self.paginator.set_loading(False)
            summary, trxs_res, customers, shifts = result

            if customers is not None:
                self.customers_list = customers or []
                cust_names = ["Semua Pelanggan"] + [c.get("name") for c in self.customers_list if c.get("name")]
                cur_cust = self.cb_customer.get()
                self.cb_customer.configure(values=cust_names)
                if cur_cust in cust_names:
                    self.cb_customer.set(cur_cust)
                else:
                    self.cb_customer.current(0)

            if shifts is not None:
                self.shifts_list = shifts or []
                shift_numbers = ["Semua Shift"] + sorted(list(set(str(s.get("shift_number")) for s in self.shifts_list if s.get("shift_number"))))
                cur_shift = self.cb_shift.get()
                self.cb_shift.configure(values=shift_numbers)
                if cur_shift in shift_numbers:
                    self.cb_shift.set(cur_shift)
                else:
                    self.cb_shift.current(0)

            if isinstance(trxs_res, dict) and "items" in trxs_res:
                items = trxs_res.get("items", [])
                total_count = trxs_res.get("total_count", summary.get("total_trxs", len(items)))
            elif isinstance(trxs_res, list):
                items = trxs_res
                total_count = summary.get("total_trxs", len(items))
            else:
                items = []
                total_count = 0

            self._is_server_paginated = True
            self.current_page_data = items
            self.transactions_data = items
            self.filtered_data = items

            # Update KPI Cards via Server SQL Summary
            self._update_kpi_cards_from_summary(summary)

            # Update Paginator state
            self.paginator.update_pagination(total_count)

            # Render tabel baris
            self._render_rows(items)

        def _on_error(err):
            if not self.winfo_exists():
                return
            self.paginator.set_loading(False)
            logger.error(f"Gagal memuat data laporan transaksi penjualan: {err}")

        run_in_background(_fetch, on_done=_update_ui, on_error=_on_error, root=self.winfo_toplevel())

    def _update_kpi_cards_from_summary(self, summary):
        tot_sales = summary.get("total_sales", 0.0)
        tot_trxs = summary.get("total_trxs", 0)
        tot_qty = summary.get("total_qty", 0)
        unique_custs = summary.get("unique_customers", 0)

        self.kpi_total_sales.configure(text=format_rupiah(tot_sales))
        self.kpi_total_trxs.configure(text=f"{tot_trxs:,} Transaksi".replace(",", "."))
        self.kpi_total_qty.configure(text=f"{tot_qty:,} Pcs".replace(",", "."))
        self.kpi_total_cust.configure(text=f"{unique_custs:,} Pelanggan".replace(",", "."))

    def apply_filters(self):
        """Menerapkan filter lokal pada dataset dan merender halaman (kompatibel untuk offline/test)"""
        q = self.ent_search.get().strip().lower()
        sel_cust = self.cb_customer.get()
        sel_shift = self.cb_shift.get()

        filtered = []
        for t in self.transactions_data:
            # Filter Pelanggan
            if sel_cust != "Semua Pelanggan" and t.get("customer_name") != sel_cust:
                continue

            # Filter Shift
            if sel_shift != "Semua Shift" and str(t.get("shift_number")) != sel_shift:
                continue

            # Filter Search Bar (No Struk, Kasir, Pelanggan)
            if q:
                no_str = str(t.get("transaction_no", "")).lower()
                csh_str = str(t.get("cashier_name", "")).lower()
                cst_str = str(t.get("customer_name", "")).lower()
                if q not in no_str and q not in csh_str and q not in cst_str:
                    continue

            filtered.append(t)

        self.filtered_data = filtered
        self._sort_data()

        # Update KPI dari dataset lokal
        tot_sales = sum(t.get("grand_total", 0) for t in filtered)
        tot_qty = sum(t.get("total_qty", 0) for t in filtered)
        unique_custs = len(set(t.get("customer_name", "Umum") for t in filtered if t.get("customer_name")))
        self._update_kpi_cards_from_summary({
            "total_sales": tot_sales,
            "total_trxs": len(filtered),
            "total_qty": tot_qty,
            "unique_customers": unique_custs
        })

        sliced_data, offset = self.paginator.get_slice(self.filtered_data)
        self._render_rows(sliced_data, start_offset=offset)

    def _update_kpi_cards(self, total_count=None):
        tot_sales = sum(t.get("grand_total", 0) for t in self.filtered_data)
        tot_trxs = total_count if total_count is not None else len(self.filtered_data)
        tot_qty = sum(t.get("total_qty", 0) for t in self.filtered_data)
        unique_custs = len(set(t.get("customer_name", "Umum") for t in self.filtered_data if t.get("customer_name")))

        self._update_kpi_cards_from_summary({
            "total_sales": tot_sales,
            "total_trxs": tot_trxs,
            "total_qty": tot_qty,
            "unique_customers": unique_custs
        })

    def _sort_by(self, col):
        if self.sort_column == col:
            self.sort_reverse = not self.sort_reverse
        else:
            self.sort_column = col
            self.sort_reverse = False
        self._sort_data()
        self._render_rows(self.filtered_data)

    def _sort_data(self):
        col = self.sort_column
        def _get_val(x):
            v = x.get(col, "")
            if v is None:
                return ""
            if col in ("grand_total", "total_qty", "item_count"):
                try:
                    return float(v)
                except Exception:
                    return 0.0
            return str(v).lower()

        self.filtered_data.sort(key=_get_val, reverse=self.sort_reverse)

    def _render_table_page(self):
        self._render_rows(self.filtered_data)

    def _render_rows(self, items, start_offset=None):
        # Bersihkan baris tabel
        for row in self.tree.get_children():
            self.tree.delete(row)

        if start_offset is not None:
            offset = start_offset
        else:
            eff_size = self.paginator.page_size if self.paginator.current_page_size_str != "Semua" else len(items)
            offset = (self.paginator.current_page - 1) * eff_size if self.paginator.current_page_size_str != "Semua" else 0

        for idx, t in enumerate(items, start=offset + 1):
            tag = get_zebra_tag(idx - 1)
            self.tree.insert("", "end", iid=str(t.get("id")), values=(
                idx,
                t.get("transaction_no", "-"),
                t.get("created_at", "-"),
                t.get("cashier_name", "-"),
                t.get("shift_number", "-"),
                t.get("customer_name", "Umum"),
                t.get("item_count", 0),
                f"{t.get('total_qty', 0):,}".replace(",", "."),
                format_rupiah(t.get("grand_total", 0)),
                t.get("payment_method", "CASH"),
                t.get("status", "COMPLETED")
            ), tags=(tag,))

    def _on_page_changed(self):
        if getattr(self, "_is_server_paginated", False):
            self.load_data(reset_page=False)
        else:
            sliced_data, offset = self.paginator.get_slice(self.filtered_data)
            self._render_rows(sliced_data, start_offset=offset)

    def _on_row_double_click(self, event=None):
        sel = self.tree.selection()
        if not sel:
            return
        trx_id = sel[0]
        # Cari data transaksi berdasarkan ID
        found = None
        for t in getattr(self, "filtered_data", []):
            if str(t.get("id")) == str(trx_id):
                found = t
                break

        if found:
            SalesDetailModal(self.winfo_toplevel(), found)

    def export_excel(self):
        """Mengekspor hasil laporan penjualan lengkap ke file Microsoft Excel (.xlsx)"""
        if not HAS_OPENPYXL:
            messagebox.showwarning(
                "Peringatan Library",
                "Library 'openpyxl' belum terpasang. Silakan install dengan:\npip install openpyxl",
                parent=self.winfo_toplevel()
            )
            return

        default_filename = f"Laporan_Penjualan_{self.ent_start_date.get()}_{self.ent_end_date.get()}.xlsx"
        filepath = filedialog.asksaveasfilename(
            parent=self.winfo_toplevel(),
            defaultextension=".xlsx",
            filetypes=[("Excel Files (*.xlsx)", "*.xlsx")],
            initialfile=default_filename
        )
        if not filepath:
            return

        # Ambil dataset lengkap untuk filter aktif jika dalam mode server pagination
        if getattr(self, "_is_server_paginated", False):
            sd = self.ent_start_date.get().strip()
            ed = self.ent_end_date.get().strip()
            store_id = client_config.get("store_id", 1)
            sel_cust = self.cb_customer.get() if hasattr(self, "cb_customer") else "Semua Pelanggan"
            sel_shift = self.cb_shift.get() if hasattr(self, "cb_shift") else "Semua Shift"
            q = self.ent_search.get().strip() if hasattr(self, "ent_search") else ""

            cust_name_param = sel_cust if sel_cust != "Semua Pelanggan" else None
            shift_num_param = sel_shift if sel_shift != "Semua Shift" else None

            all_trxs = api_client.get_pos_transactions(
                store_id=store_id, start_date=sd or None, end_date=ed or None,
                customer_name=cust_name_param, shift_number=shift_num_param,
                q=q or None
            )
            if isinstance(all_trxs, dict) and "items" in all_trxs:
                export_data = all_trxs.get("items", [])
            elif isinstance(all_trxs, list):
                export_data = all_trxs
            else:
                export_data = []
        else:
            export_data = getattr(self, "filtered_data", [])

        if not export_data:
            messagebox.showinfo("Export Excel", "Tidak ada data penjualan untuk diekspor pada filter aktif.", parent=self.winfo_toplevel())
            return

        try:
            wb = openpyxl.Workbook()
            ws = wb.active
            ws.title = "Laporan Penjualan"

            # 1. Judul & Header Dokumen
            ws.merge_cells("A1:K1")
            ws["A1"] = "LAPORAN TRANSAKSI PENJUALAN KASIR - TOKOKU POS"
            ws["A1"].font = Font(name="Arial", size=14, bold=True, color="1E3A8A")
            ws["A1"].alignment = Alignment(horizontal="center", vertical="center")

            ws.merge_cells("A2:K2")
            ws["A2"] = f"Periode: {self.ent_start_date.get()} s.d {self.ent_end_date.get()}  |  Tanggal Cetak: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}"
            ws["A2"].font = Font(name="Arial", size=10, italic=True, color="475569")
            ws["A2"].alignment = Alignment(horizontal="center", vertical="center")

            # 2. Table Column Headers
            headers = [
                "No", "No. Struk Transaksi", "Tanggal & Jam", "Kasir", "Shift",
                "Pelanggan", "Total SKU", "Total Qty", "Grand Total (Rp)", "Metode Bayar", "Status"
            ]
            ws.append([]) # Baris kosong (Row 3)
            ws.append(headers) # Row 4

            header_fill = PatternFill(start_color="1E3A8A", end_color="1E3A8A", fill_type="solid")
            header_font = Font(name="Arial", size=10, bold=True, color="FFFFFF")
            thin_border = Border(
                left=Side(style='thin', color='CBD5E1'),
                right=Side(style='thin', color='CBD5E1'),
                top=Side(style='thin', color='CBD5E1'),
                bottom=Side(style='thin', color='CBD5E1')
            )

            for col_idx in range(1, len(headers) + 1):
                cell = ws.cell(row=4, column=col_idx)
                cell.fill = header_fill
                cell.font = header_font
                cell.alignment = Alignment(horizontal="center", vertical="center")
                cell.border = thin_border

            # 3. Data Rows
            alt_fill = PatternFill(start_color="F8FAFC", end_color="F8FAFC", fill_type="solid")
            tot_sales_sum = 0
            tot_qty_sum = 0

            for idx, t in enumerate(export_data, 1):
                gt = float(t.get("grand_total", 0))
                q = int(t.get("total_qty", 0))
                tot_sales_sum += gt
                tot_qty_sum += q

                row_vals = [
                    idx,
                    t.get("transaction_no", "-"),
                    t.get("created_at", "-"),
                    t.get("cashier_name", "-"),
                    t.get("shift_number", "-"),
                    t.get("customer_name", "Umum"),
                    t.get("item_count", 0),
                    q,
                    gt,
                    t.get("payment_method", "CASH"),
                    t.get("status", "COMPLETED")
                ]
                ws.append(row_vals)
                row_num = 4 + idx

                for col_idx in range(1, len(headers) + 1):
                    cell = ws.cell(row=row_num, column=col_idx)
                    cell.border = thin_border
                    if idx % 2 == 0:
                        cell.fill = alt_fill

                    # Format angka & alignment
                    if col_idx in (1, 5, 7, 8, 10, 11):
                        cell.alignment = Alignment(horizontal="center")
                    elif col_idx in (3,):
                        cell.alignment = Alignment(horizontal="center")
                    elif col_idx == 9:
                        cell.alignment = Alignment(horizontal="right")
                        cell.number_format = '#,##0'

            # 4. Summary Row at Bottom
            sum_row_num = 5 + len(export_data)
            ws.cell(row=sum_row_num, column=1, value="TOTAL")
            ws.merge_cells(start_row=sum_row_num, start_column=1, end_row=sum_row_num, end_column=7)

            sum_label = ws.cell(row=sum_row_num, column=1)
            sum_label.font = Font(name="Arial", size=10, bold=True)
            sum_label.alignment = Alignment(horizontal="right", vertical="center")

            cell_qty = ws.cell(row=sum_row_num, column=8, value=tot_qty_sum)
            cell_qty.font = Font(name="Arial", size=10, bold=True)
            cell_qty.alignment = Alignment(horizontal="center")
            cell_qty.number_format = '#,##0'

            cell_sales = ws.cell(row=sum_row_num, column=9, value=tot_sales_sum)
            cell_sales.font = Font(name="Arial", size=10, bold=True, color="15803D")
            cell_sales.alignment = Alignment(horizontal="right")
            cell_sales.number_format = '#,##0'

            for col_idx in range(1, len(headers) + 1):
                c = ws.cell(row=sum_row_num, column=col_idx)
                c.border = thin_border
                c.fill = PatternFill(start_color="E2E8F0", end_color="E2E8F0", fill_type="solid")

            # 5. Auto-Fit Column Widths
            for col in ws.columns:
                max_len = 0
                col_letter = get_column_letter(col[0].column)
                for cell in col:
                    if cell.row > 2 and cell.value:
                        val_str = str(cell.value)
                        if len(val_str) > max_len:
                            max_len = len(val_str)
                ws.column_dimensions[col_letter].width = max(max_len + 4, 12)

            wb.save(filepath)
            messagebox.showinfo("Export Berhasil", f"Laporan Penjualan berhasil diekspor ke:\n{filepath}", parent=self.winfo_toplevel())

        except Exception as ex:
            messagebox.showerror("Export Gagal", f"Gagal mengekspor data ke Excel:\n{str(ex)}", parent=self.winfo_toplevel())
