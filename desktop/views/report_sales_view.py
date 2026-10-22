import tkinter as tk
from tkinter import ttk, messagebox, filedialog
import customtkinter as ctk
from datetime import datetime
from desktop.locale_id import get_today_wib, get_now_wib

try:
    import openpyxl
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
    from openpyxl.utils import get_column_letter
    HAS_OPENPYXL = True
except ImportError:
    openpyxl = None
    HAS_OPENPYXL = False

from desktop.styles import (
    BG_ERROR,
    BG_INFO,
    BG_INFO_CONTAINER,
    BG_INPUT_FIELD,
    BG_INPUT_MUTED,
    BG_MAIN,
    BG_MODAL_HEADER,
    BG_PURPLE_TINT,
    BG_SIDEBAR_ACTIVE,
    BG_SIDEBAR_HOVER,
    BG_SUCCESS,
    BG_SURFACE_CARD,
    BG_TEAL_TINT,
    BG_WARNING_LIGHT,
    BORDER_DEFAULT,
    COLOR_BLUE,
    COLOR_CYAN,
    COLOR_GREEN,
    COLOR_PRIMARY,
    COLOR_PURPLE,
    COLOR_RED,
    COLOR_SUCCESS,
    COLOR_YELLOW,
    FONT_NAME,
    FONT_SMALL,
    TEXT_MUTED,
    TEXT_ON_DARK,
    TEXT_PLACEHOLDER,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
    TEXT_WHITE,
    attach_focus_lifecycle,
    center_window,
    format_rupiah,
    get_zebra_tag,
    scale_dpi,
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
from desktop.api_client import api_client, run_in_background
from desktop.config import client_config
from desktop.logger import get_logger

logger = get_logger("tokoku.gui.report_sales")
from desktop.views.datepicker_modal import DatePickerModal
from desktop.views.pagination_helper import TablePaginator
from desktop.views.button_helper import (
    create_btn_primary, create_btn_success, create_btn_secondary, create_btn_outline, UIButton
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

        # Terapkan High-DPI scaling & batas aman layar (ukuran lega agar tabel muat nyaman tanpa scroll)
        w = scale_dpi(1180)
        h = scale_dpi(720)
        try:
            sw = self.winfo_screenwidth()
            sh = self.winfo_screenheight()
            max_safe_w = max(scale_dpi(600), sw - scale_dpi(40))
            max_safe_h = max(scale_dpi(450), sh - scale_dpi(60))
            w = min(w, max_safe_w)
            h = min(h, max_safe_h)
        except Exception:
            pass

        self.geometry(f"{w}x{h}")
        self.minsize(min(w, scale_dpi(950)), min(h, scale_dpi(550)))
        self.resizable(True, True)
        self.configure(bg=BG_MAIN)
        self.transient(parent)
        try:
            self.grab_set()
        except Exception:
            pass

        self._build_ui()
        center_window(self, w, h, parent)

        # Cek jika data item belum memuat rincian pajak (misal modal dibuka dari dataset ringkas)
        trx_no = self.trx_data.get("transaction_no")
        items = self.trx_data.get("items", [])
        tax_val = float(self.trx_data.get("tax") or self.trx_data.get("tax_amount") or self.trx_data.get("total_tax") or 0.0)
        need_fetch = (not items) or (tax_val > 0 and all(float(it.get("tax_amount", 0.0) or 0.0) == 0.0 for it in items))
        if trx_no and need_fetch:
            self._fetch_full_details_async(trx_no)

    def _build_ui(self):
        # 1. Header Bar
        header = tk.Frame(self, bg=BG_MODAL_HEADER, padx=SP_16, pady=SP_12)
        header.pack(fill="x", side="top")

        tk.Label(
            header, text="RINCIAN STRUK TRANSAKSI PENJUALAN",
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
        tax_val = float(
            self.trx_data.get("tax")
            or self.trx_data.get("tax_amount")
            or self.trx_data.get("total_tax")
            or 0.0
        )
        dpp_val = float(
            self.trx_data.get("dpp")
            or self.trx_data.get("total_dpp")
            or self.trx_data.get("tax_base")
            or 0.0
        )
        items_list = self.trx_data.get("items", [])
        if tax_val <= 0 and items_list:
            tax_val = round(sum(float(it.get("tax_amount") or it.get("tax") or 0.0) for it in items_list), 2)
        if dpp_val <= 0 and items_list:
            dpp_val = round(sum(float(it.get("tax_base") or 0.0) for it in items_list), 2)
        if dpp_val <= 0 and tax_val > 0:
            gt_val = float(self.trx_data.get("grand_total", 0.0) or 0.0)
            dpp_val = max(0.0, round(gt_val - tax_val, 2))

        if tax_val > 0 or dpp_val > 0:
            self.lbl_meta_dpp = self._add_meta_row(col3, "DPP Penjualan", format_rupiah(dpp_val))
            self.lbl_meta_tax = self._add_meta_row(col3, "PPN Keluaran", format_rupiah(tax_val), is_bold=True)
        else:
            gt_val = float(self.trx_data.get("grand_total", 0.0) or 0.0)
            self.lbl_meta_dpp = self._add_meta_row(col3, "DPP Penjualan", format_rupiah(gt_val))
            self.lbl_meta_tax = self._add_meta_row(col3, "PPN Keluaran", "Rp 0 (Non-BKP / Bebas PPN)")
        self._add_meta_row(col3, "Total Pembayaran", format_rupiah(self.trx_data.get("grand_total", 0)), is_green=True)
        if self.trx_data.get("pay_amount"):
            self._add_meta_row(col3, "Nominal Bayar / Kembali", f"{format_rupiah(self.trx_data.get('pay_amount', 0))} / {format_rupiah(self.trx_data.get('change_amount', 0))}")

        # 3. Item List Card (Treeview)
        table_card = ctk.CTkFrame(body, fg_color=BG_SURFACE_CARD, corner_radius=10, border_width=1, border_color=BORDER_DEFAULT)
        table_card.pack(fill="both", expand=True)

        tbl_box = tk.Frame(table_card, bg=BG_SURFACE_CARD, padx=SP_12, pady=SP_10)
        tbl_box.pack(fill="both", expand=True)

        tk.Label(
            tbl_box, text="DAFTAR BARANG YANG DIBELI",
            font=(FONT_NAME, 10, "bold"), fg=COLOR_BLUE, bg=BG_SURFACE_CARD
        ).pack(anchor="w", pady=(SP_0, SP_6))

        cols = ("no", "barcode", "name", "qty", "unit", "sell_price", "discount", "tax_base", "tax_amount", "subtotal")
        self.tree = ttk.Treeview(tbl_box, columns=cols, show="headings", selectmode="browse")

        self.tree.heading("no", text="#")
        self.tree.heading("barcode", text="Barcode SKU")
        self.tree.heading("name", text="Nama Produk / Barang")
        self.tree.heading("qty", text="Qty")
        self.tree.heading("unit", text="Satuan")
        self.tree.heading("sell_price", text="Harga Jual (Rp)")
        self.tree.heading("discount", text="Diskon (Rp)")
        self.tree.heading("tax_base", text="DPP (Rp)")
        self.tree.heading("tax_amount", text="PPN (Rp)")
        self.tree.heading("subtotal", text="Subtotal (Rp)")

        self.tree.column("no", width=36, anchor="center")
        self.tree.column("barcode", width=125, anchor="w")
        self.tree.column("name", width=280, anchor="w")
        self.tree.column("qty", width=55, anchor="center")
        self.tree.column("unit", width=55, anchor="center")
        self.tree.column("sell_price", width=110, anchor="e")
        self.tree.column("discount", width=90, anchor="e")
        self.tree.column("tax_base", width=105, anchor="e")
        self.tree.column("tax_amount", width=95, anchor="e")
        self.tree.column("subtotal", width=120, anchor="e")

        sb_y = ttk.Scrollbar(tbl_box, orient="vertical", command=self.tree.yview)
        sb_x = ttk.Scrollbar(tbl_box, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=sb_y.set, xscrollcommand=sb_x.set)

        sb_x.pack(side="bottom", fill="x")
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
        tot_tax = tax_val
        tot_dpp = dpp_val

        self.lbl_summary = tk.Label(
            bot_bar,
            text=f"Total: {tot_sku} SKU ({tot_qty} Pcs)  |  DPP: {format_rupiah(tot_dpp)}  |  PPN: {format_rupiah(tot_tax)}  |  Grand Total: {format_rupiah(tot_val)}",
            font=(FONT_NAME, 10, "bold"), fg=TEXT_PRIMARY, bg=BG_MAIN
        )
        self.lbl_summary.pack(side="left")

        btn_close = create_btn_secondary(
            bot_bar, text="Tutup Rincian", size="md",
            command=self.destroy
        )
        btn_close.pack(side="right")

        self.btn_reprint = create_btn_primary(
            bot_bar, text="Cetak Ulang Struk", size="md",
            command=self._do_reprint_receipt
        )
        self.btn_reprint.pack(side="right", padx=(SP_0, SP_8))

    def _do_reprint_receipt(self):
        """Mencetak ulang struk transaksi terpilih ke printer thermal dengan watermark cetak ulang."""
        self.btn_reprint.configure(text="Mencetak...", state="disabled")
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
                trx_num = receipt_payload.get("transaction_no") or receipt_payload.get("sale_number")
                print_receipt_silent(
                    final_receipt_text,
                    printer_name=printer_name,
                    open_drawer=False,  # Jangan membuka laci kasir saat hanya cetak ulang
                    auto_cut=True,
                    transaction_no=trx_num
                )

                def _on_success():
                    if self.winfo_exists():
                        self.btn_reprint.configure(text="Cetak Ulang Struk", state="normal")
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
                        self.btn_reprint.configure(text="Cetak Ulang Struk", state="normal")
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
            badge_bg = BG_SUCCESS if val in ("COMPLETED", "SELESAI") else BG_ERROR
            badge_fg = COLOR_SUCCESS if val in ("COMPLETED", "SELESAI") else COLOR_RED
            lbl = tk.Label(
                row, text=f" {val} ", font=(FONT_NAME, 9, "bold"),
                fg=badge_fg, bg=badge_bg, padx=SP_4, pady=SP_2
            )
            lbl.pack(side="left")
        else:
            fg_color = COLOR_GREEN if is_green else (TEXT_PRIMARY if not is_bold else COLOR_PRIMARY)
            fn_weight = "bold" if (is_bold or is_green) else "normal"
            lbl = tk.Label(
                row, text=str(val), font=(FONT_NAME, 9, fn_weight),
                fg=fg_color, bg=BG_SURFACE_CARD, anchor="w"
            )
            lbl.pack(side="left")
        return lbl

    def _fetch_full_details_async(self, trx_no):
        """Mengambil data struk lengkap dari server di background jika data lokal ringkas belum lengkap."""
        def _bg_fetch():
            return api_client.get_pos_transaction(trx_no)

        def _on_done(res):
            if res and self.winfo_exists():
                self._apply_full_transaction_data(res)

        def _on_error(err):
            logger.warning(f"Gagal mengambil detail transaksi {trx_no}: {err}")

        run_in_background(_bg_fetch, on_done=_on_done, on_error=_on_error, root=self)

    def _apply_full_transaction_data(self, full_data):
        """Memperbarui UI modal rincian secara seamless dengan data detail struk terbaru dari server."""
        if not full_data or not isinstance(full_data, dict):
            return
        for k, v in full_data.items():
            if v is not None:
                self.trx_data[k] = v

        tax_val = float(
            self.trx_data.get("tax")
            or self.trx_data.get("tax_amount")
            or self.trx_data.get("total_tax")
            or 0.0
        )
        dpp_val = float(
            self.trx_data.get("dpp")
            or self.trx_data.get("total_dpp")
            or self.trx_data.get("tax_base")
            or 0.0
        )
        items_list = self.trx_data.get("items", [])
        if tax_val <= 0 and items_list:
            tax_val = round(sum(float(it.get("tax_amount") or it.get("tax") or 0.0) for it in items_list), 2)
        if dpp_val <= 0 and items_list:
            dpp_val = round(sum(float(it.get("tax_base") or 0.0) for it in items_list), 2)
        if dpp_val <= 0 and tax_val > 0:
            gt_val = float(self.trx_data.get("grand_total", 0.0) or 0.0)
            dpp_val = max(0.0, round(gt_val - tax_val, 2))

        if hasattr(self, "lbl_meta_dpp") and self.lbl_meta_dpp:
            self.lbl_meta_dpp.configure(text=format_rupiah(dpp_val))
        if hasattr(self, "lbl_meta_tax") and self.lbl_meta_tax:
            tax_text = format_rupiah(tax_val) if tax_val > 0 else "Rp 0 (Non-BKP / Bebas PPN)"
            self.lbl_meta_tax.configure(text=tax_text)

        self._populate_items()

        if hasattr(self, "lbl_summary") and self.lbl_summary:
            tot_sku = len(items_list)
            tot_qty = sum(it.get("qty", 0) for it in items_list)
            tot_val = self.trx_data.get("grand_total", 0)
            self.lbl_summary.configure(
                text=f"Total: {tot_sku} SKU ({tot_qty} Pcs)  |  DPP: {format_rupiah(dpp_val)}  |  PPN: {format_rupiah(tax_val)}  |  Grand Total: {format_rupiah(tot_val)}"
            )

    def _populate_items(self):
        for row in self.tree.get_children():
            self.tree.delete(row)
        items = self.trx_data.get("items", [])
        for idx, item in enumerate(items, 1):
            tag = get_zebra_tag(idx - 1)
            it_tax = float(item.get("tax_amount") or item.get("tax") or 0.0)
            it_base = float(item.get("tax_base") or 0.0)
            if it_base <= 0.0:
                if it_tax > 0.0:
                    it_base = max(0.0, float(item.get("subtotal", 0.0)) - it_tax)
                elif not bool(item.get("is_taxable", False)):
                    it_base = float(item.get("subtotal", 0.0))
            self.tree.insert("", "end", values=(
                idx,
                item.get("barcode", "-"),
                item.get("name") or item.get("product_name", "-"),
                item.get("qty", 0),
                item.get("unit", "PCS"),
                format_rupiah(item.get("sell_price", 0)),
                format_rupiah(item.get("discount") or item.get("discount_amount") or 0),
                format_rupiah(it_base),
                format_rupiah(it_tax),
                format_rupiah(item.get("subtotal", 0))
            ), tags=(tag,))


REPORT_MODES = {
    "summary": {
        "title": "1. Ringkasan per Nota",
        "sheet_title": "Ringkasan per Nota",
        "description": "Laporan Rekapitulasi Struk Penjualan Kasir (1 Baris per Nota)",
        "cols": ("no", "transaction_no", "created_at", "cashier_name", "shift_number", "customer_name", "item_count", "total_qty", "dpp", "tax", "grand_total", "payment_method", "status"),
        "headers": {
            "no": ("#", 30, "center"),
            "transaction_no": ("No. Struk Transaksi", 125, "w"),
            "created_at": ("Tanggal & Jam", 115, "center"),
            "cashier_name": ("Kasir", 95, "w"),
            "shift_number": ("Shift", 60, "center"),
            "customer_name": ("Pelanggan", 95, "w"),
            "item_count": ("Total SKU", 60, "center"),
            "total_qty": ("Total Qty", 60, "center"),
            "dpp": ("DPP (Rp)", 105, "e"),
            "tax": ("PPN (Rp)", 95, "e"),
            "grand_total": ("Total Bayar (Rp)", 115, "e"),
            "payment_method": ("Metode Bayar", 85, "center"),
            "status": ("Status", 75, "center"),
        }
    },
    "details": {
        "title": "2. Detail per Nota",
        "sheet_title": "Detail per Nota",
        "description": "Laporan Rincian Produk / Barang yang Terjual per Struk Transaksi",
        "cols": ("no", "transaction_no", "created_at", "cashier_name", "customer_name", "barcode", "name", "category", "qty", "unit", "sell_price", "discount", "tax_amount", "subtotal", "payment_method"),
        "headers": {
            "no": ("#", 36, "center"),
            "transaction_no": ("No. Struk", 125, "w"),
            "created_at": ("Tanggal & Jam", 125, "center"),
            "cashier_name": ("Kasir", 95, "w"),
            "customer_name": ("Pelanggan", 100, "w"),
            "barcode": ("Barcode SKU", 110, "w"),
            "name": ("Nama Produk / Barang", 200, "w"),
            "category": ("Kategori", 90, "w"),
            "qty": ("Qty", 50, "center"),
            "unit": ("Satuan", 50, "center"),
            "sell_price": ("Harga Jual (Rp)", 100, "e"),
            "discount": ("Diskon (Rp)", 80, "e"),
            "tax_amount": ("PPN (Rp)", 90, "e"),
            "subtotal": ("Subtotal (Rp)", 110, "e"),
            "payment_method": ("Metode Bayar", 85, "center"),
        }
    },
    "items": {
        "title": "3. Fast-Moving & Margin",
        "sheet_title": "Fast Moving & Margin",
        "description": "Laporan Produk Terlaris, Jumlah Struk, Qty, Gross Sales, HPP, Net Sales, PPN, Margin Sales, Margin %, STD, dan SPD",
        "cols": (
            "no", "barcode", "name", "category", "unit",
            "total_trxs", "total_qty", "gross_sales", "total_cogs", "net_sales", "total_tax",
            "margin_amount", "margin_percent", "std", "spd", "contribution_pct"
        ),
        "headers": {
            "no": ("#", 36, "center"),
            "barcode": ("Barcode SKU", 115, "w"),
            "name": ("Nama Produk / Barang", 210, "w"),
            "category": ("Kategori", 100, "w"),
            "unit": ("Satuan", 55, "center"),
            "total_trxs": ("Jml Struk", 70, "center"),
            "total_qty": ("Qty Terjual", 75, "center"),
            "gross_sales": ("Gross Sales (Rp)", 115, "e"),
            "total_cogs": ("HPP Modal (Rp)", 110, "e"),
            "net_sales": ("Net Sales (Rp)", 115, "e"),
            "total_tax": ("PPN (Rp)", 95, "e"),
            "margin_amount": ("Margin Sales (Rp)", 115, "e"),
            "margin_percent": ("Margin (%)", 80, "center"),
            "std": ("STD (Struk/Hr)", 90, "center"),
            "spd": ("SPD (Rp/Hr)", 105, "e"),
            "contribution_pct": ("Kontribusi (%)", 85, "center"),
        }
    }
}


class ReportSalesView(ctk.CTkFrame):
    """
    Halaman Laporan Penjualan & Transaksi Kasir Toko
    Mendukung 3 Mode Laporan:
    1. Ringkasan per Nota (Struk Transaksi Kasir)
    2. Detail per Nota (Rincian Produk per Struk)
    3. Fast-Moving & Margin (Analisis Item Terlaris, Margin Laba, STD & SPD)
    """
    def __init__(self, parent, controller=None, initial_mode="summary"):
        super().__init__(parent, fg_color=BG_MAIN)
        self.controller = controller
        self.report_mode = initial_mode if initial_mode in REPORT_MODES else "summary"

        self.transactions_data = []
        self.filtered_data = []
        self.customers_list = []
        self.shifts_list = []
        self.categories_list = []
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
            title_box, text="LAPORAN TRANSAKSI PENJUALAN KASIR",
            font=(FONT_NAME, 12, "bold"), fg=COLOR_PRIMARY, bg=BG_SURFACE_CARD
        ).pack(anchor="w")

        tk.Label(
            title_box, text="Audit Detail Struk Transaksi, Omzet per Kasir & Shift",
            font=FONT_SMALL, fg=TEXT_MUTED, bg=BG_SURFACE_CARD
        ).pack(anchor="w")

        act_box = tk.Frame(head_inner, bg=BG_SURFACE_CARD)
        act_box.pack(side="right")

        self.btn_refresh = create_btn_secondary(
            act_box, text="Segarkan Data", size="md",
            command=self.load_data
        )
        self.btn_refresh.pack(side="left", padx=(SP_0, SP_8))

        self.btn_excel = create_btn_success(
            act_box, text="Export ke Excel", size="md",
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

        # Baris 1 Filter: Rentang Tanggal + Kategori + Pelanggan + Shift
        filt_row1 = tk.Frame(filt_inner, bg=BG_SURFACE_CARD)
        filt_row1.pack(fill="x", pady=(0, 6))

        # Date Range Start (Default Hari Ini)
        tk.Label(filt_row1, text="Periode:", font=FONT_SMALL, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left", padx=(SP_0, SP_4))
        self.ent_start_date = ctk.CTkEntry(
            filt_row1, width=95, height=28, font=(FONT_NAME, 9),
            fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, border_color=BORDER_DEFAULT, corner_radius=6
        )
        self.ent_start_date.pack(side="left", padx=(SP_0, SP_2))
        self.ent_start_date.insert(0, str(get_today_wib()))
        attach_focus_lifecycle(self.ent_start_date)

        btn_pick_start = create_btn_outline(
            filt_row1, text="Pilih Tgl", size="sm",
            command=lambda: DatePickerModal(self.winfo_toplevel(), self.ent_start_date, initial_date_str=self.ent_start_date.get(), companion_entry=self.ent_end_date, max_range_days=31)
        )
        btn_pick_start.pack(side="left", padx=(SP_0, SP_4))

        tk.Label(filt_row1, text="s.d", font=FONT_SMALL, fg=TEXT_MUTED, bg=BG_SURFACE_CARD).pack(side="left", padx=SP_2)

        # Date Range End (Default Hari Ini)
        self.ent_end_date = ctk.CTkEntry(
            filt_row1, width=95, height=28, font=(FONT_NAME, 9),
            fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, border_color=BORDER_DEFAULT, corner_radius=6
        )
        self.ent_end_date.pack(side="left", padx=(SP_0, SP_2))
        self.ent_end_date.insert(0, str(get_today_wib()))
        attach_focus_lifecycle(self.ent_end_date)

        btn_pick_end = create_btn_outline(
            filt_row1, text="Pilih Tgl", size="sm",
            command=lambda: DatePickerModal(self.winfo_toplevel(), self.ent_end_date, initial_date_str=self.ent_end_date.get(), companion_entry=self.ent_start_date, max_range_days=31)
        )
        btn_pick_end.pack(side="left", padx=(SP_0, SP_10))

        # Kategori Combobox (Filter Kategori Spesifik seperti Rokok, Makanan, dll.)
        tk.Label(filt_row1, text="Kategori:", font=FONT_SMALL, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left", padx=(SP_0, SP_4))
        self.cb_category = ttk.Combobox(filt_row1, values=["Semua Kategori"], state="readonly", width=14, font=(FONT_NAME, 9))
        self.cb_category.current(0)
        self.cb_category.pack(side="left", padx=(SP_0, SP_10), ipady=2)
        self.cb_category.bind("<<ComboboxSelected>>", lambda e: self.load_data(reset_page=True))

        # Pelanggan Combobox
        tk.Label(filt_row1, text="Pelanggan:", font=FONT_SMALL, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left", padx=(SP_0, SP_4))
        self.cb_customer = ttk.Combobox(filt_row1, values=["Semua Pelanggan"], state="readonly", width=14, font=(FONT_NAME, 9))
        self.cb_customer.current(0)
        self.cb_customer.pack(side="left", padx=(SP_0, SP_10), ipady=2)
        self.cb_customer.bind("<<ComboboxSelected>>", lambda e: self.load_data(reset_page=True))

        # Shift Combobox
        tk.Label(filt_row1, text="Shift:", font=FONT_SMALL, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left", padx=(SP_0, SP_4))
        self.cb_shift = ttk.Combobox(filt_row1, values=["Semua Shift"], state="readonly", width=11, font=(FONT_NAME, 9))
        self.cb_shift.current(0)
        self.cb_shift.pack(side="left", padx=(SP_0, SP_8), ipady=2)
        self.cb_shift.bind("<<ComboboxSelected>>", lambda e: self.load_data(reset_page=True))

        # Baris 2 Filter: Search Bar + Filter + Preset Hari Ini / Bulan Ini
        filt_row2 = tk.Frame(filt_inner, bg=BG_SURFACE_CARD)
        filt_row2.pack(fill="x")

        # Search Bar
        self.ent_search = ctk.CTkEntry(
            filt_row2, placeholder_text="Cari No. Struk / Kasir / Pelanggan...", width=260, height=28, font=(FONT_NAME, 9),
            fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, placeholder_text_color=TEXT_PLACEHOLDER,
            border_color=BORDER_DEFAULT, corner_radius=6
        )
        self.ent_search.pack(side="left", padx=(SP_0, SP_8))
        self.ent_search.bind("<Return>", lambda e: self.load_data(reset_page=True))
        attach_focus_lifecycle(self.ent_search)

        # Action Buttons
        btn_filter = create_btn_secondary(
            filt_row2, text="Filter", size="sm",
            command=lambda: self.load_data(reset_page=True)
        )
        btn_filter.pack(side="left", padx=(SP_0, SP_4))

        btn_today = create_btn_outline(
            filt_row2, text="Hari Ini", size="sm",
            command=self._set_filter_today
        )
        btn_today.pack(side="left", padx=(SP_0, SP_4))

        btn_this_month = create_btn_outline(
            filt_row2, text="Bulan Ini", size="sm",
            command=self._set_filter_this_month
        )
        btn_this_month.pack(side="left")

        # ---------------------------------------------------------------------
        # 3. KPI SUMMARY CARDS
        # ---------------------------------------------------------------------
        # 3. KPI SUMMARY CARDS (7 Standardized Cards Grid)
        kpi_frame = tk.Frame(container, bg=BG_MAIN)
        kpi_frame.pack(fill="x", pady=(SP_0, SP_10))
        self.kpi_frame = kpi_frame

        for i in range(7):
            kpi_frame.columnconfigure(i, weight=1)

        # KPI 1: Total Gross Sales (Penjualan Kotor sebelum diskon)
        self.kpi_gross_sales = self._create_kpi_card(
            kpi_frame, 0, "TOTAL GROSS SALES", "Rp 0", COLOR_BLUE, BG_INFO
        )
        # KPI 2: Total Omzet Penjualan (Net Sales setelah diskon)
        self.kpi_total_sales = self._create_kpi_card(
            kpi_frame, 1, "TOTAL NET SALES", "Rp 0", COLOR_GREEN, BG_SUCCESS
        )
        # KPI 3: Total Margin Laba (Rp & %)
        self.kpi_total_margin = self._create_kpi_card(
            kpi_frame, 2, "TOTAL MARGIN LABA", "Rp 0 (0.0%)", COLOR_CYAN, BG_TEAL_TINT
        )
        # KPI 4: Total Struk / Transaksi
        self.kpi_total_trxs = self._create_kpi_card(
            kpi_frame, 3, "TOTAL STRUK TRANSAKSI", "0 Transaksi", COLOR_BLUE, BG_INFO_CONTAINER
        )
        # KPI 5: Total Unit Terjual
        self.kpi_total_qty = self._create_kpi_card(
            kpi_frame, 4, "TOTAL UNIT TERJUAL", "0 Pcs", COLOR_PURPLE, BG_PURPLE_TINT
        )
        # KPI 6: Pelanggan Terlayani
        self.kpi_total_cust = self._create_kpi_card(
            kpi_frame, 5, "PELANGGAN TERLAYANI", "0 Pelanggan", COLOR_YELLOW, BG_WARNING_LIGHT
        )
        # KPI 7: Kecepatan Ritel (SPD & STD)
        self.kpi_speed = self._create_kpi_card(
            kpi_frame, 6, "KECEPATAN (SPD & STD)", "SPD: Rp 0 | STD: 0.0", COLOR_PRIMARY, BG_TEAL_TINT
        )

        # ⚡ PPN-001 (FASE 5): strip ringkas pemisahan pajak.
        # Sengaja TIDAK di-pack di sini — hanya dimunculkan saat periode yang
        # ditampilkan benar-benar memuat PPN, sehingga tampilan toko non-PPN
        # tetap identik dengan sebelumnya.
        self.frame_ppn = tk.Frame(container, bg=BG_SURFACE_CARD, highlightthickness=1, highlightbackground=BORDER_DEFAULT)
        self.lbl_ppn_strip = tk.Label(
            self.frame_ppn, text="", font=(FONT_NAME, 9, "bold"),
            fg=TEXT_PRIMARY, bg=BG_SURFACE_CARD, anchor="w", justify="left"
        )
        self.lbl_ppn_strip.pack(fill="x", padx=10, pady=4)

        # ---------------------------------------------------------------------
        # 4. TABLE CARD & PAGINATION
        # ---------------------------------------------------------------------
        table_card = ctk.CTkFrame(container, fg_color=BG_SURFACE_CARD, corner_radius=10, border_width=1, border_color=BORDER_DEFAULT)
        table_card.pack(fill="both", expand=True)

        # 4.1 Mode Selector Buttons (Segmented Bar)
        mode_header = tk.Frame(table_card, bg=BG_SURFACE_CARD, padx=SP_12, pady=SP_6)
        mode_header.pack(fill="x", pady=(SP_6, SP_0))

        tk.Label(
            mode_header, text="PILIH TAMPILAN:", font=(FONT_NAME, 9, "bold"),
            fg=TEXT_MUTED, bg=BG_SURFACE_CARD
        ).pack(side="left", padx=(SP_0, SP_8))

        self.btn_modes = {}
        for m_key, m_info in REPORT_MODES.items():
            btn = UIButton(
                mode_header, text=m_info["title"], font=(FONT_NAME, 9, "bold"),
                relief="flat", cursor="hand2", padx=SP_10, pady=4,
                command=lambda k=m_key: self.set_report_mode(k)
            )
            btn.pack(side="left", padx=(SP_0, SP_6))
            self.btn_modes[m_key] = btn

        self.lbl_mode_desc = tk.Label(
            mode_header, text="", font=FONT_SMALL, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD
        )
        self.lbl_mode_desc.pack(side="right", padx=(SP_8, SP_0))

        # 5. Pagination Component (Dipasang side="bottom" lebih dulu agar tidak terpotong di layar 1366x768)
        self.paginator = TablePaginator(
            table_card, on_page_changed_callback=self._on_page_changed,
            page_size=25, bg=BG_SURFACE_CARD, fg=TEXT_PRIMARY
        )
        self.paginator.pack(fill="x", side="bottom", padx=SP_12, pady=(SP_0, SP_6))

        tbl_box = tk.Frame(table_card, bg=BG_SURFACE_CARD, padx=SP_12, pady=SP_6)
        tbl_box.pack(fill="both", expand=True, pady=(SP_0, SP_6))

        self.tree = ttk.Treeview(tbl_box, columns=REPORT_MODES["summary"]["cols"], show="headings", selectmode="browse", height=10)
        self._configure_tree_columns()
        self._update_mode_buttons()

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

    def set_report_mode(self, mode):
        """Mengganti mode tampilan laporan antara Summary (per Nota), Details (Detail per Nota), dan Items (Fast-Moving & Margin)"""
        if mode not in REPORT_MODES:
            return
        if mode == self.report_mode:
            return
        self.report_mode = mode
        if mode == "items":
            self.sort_column = "total_qty"
            self.sort_reverse = True
            if hasattr(self, "ent_search"):
                self.ent_search.configure(placeholder_text="Cari nama barang / barcode / kategori...")
        elif mode == "details":
            self.sort_column = "created_at"
            self.sort_reverse = True
            if hasattr(self, "ent_search"):
                self.ent_search.configure(placeholder_text="Cari nama barang / barcode / struk...")
        else:
            self.sort_column = "created_at"
            self.sort_reverse = True
            if hasattr(self, "ent_search"):
                self.ent_search.configure(placeholder_text="Cari No. Struk / Kasir / Pelanggan...")

        self._update_mode_buttons()
        self._configure_tree_columns()
        if getattr(self, "_is_server_paginated", False):
            self.load_data(reset_page=True)
        else:
            self.apply_filters()

    def _update_mode_buttons(self):
        for k, btn in getattr(self, "btn_modes", {}).items():
            if k == self.report_mode:
                btn.configure(
                    bg=COLOR_PRIMARY, fg=TEXT_WHITE,
                    activebackground=BG_SIDEBAR_ACTIVE, activeforeground=TEXT_WHITE
                )
            else:
                btn.configure(
                    bg=BG_INPUT_MUTED, fg=TEXT_PRIMARY,
                    activebackground=BORDER_DEFAULT, activeforeground=TEXT_PRIMARY
                )
        if hasattr(self, "lbl_mode_desc"):
            desc = REPORT_MODES.get(self.report_mode, {}).get("description", "")
            self.lbl_mode_desc.configure(text=desc)

    def _configure_tree_columns(self):
        mode_def = REPORT_MODES.get(self.report_mode, REPORT_MODES["summary"])
        cols = mode_def["cols"]
        self.tree["columns"] = cols
        for col_name in cols:
            hdr_text, w, anch = mode_def["headers"][col_name]
            self.tree.heading(col_name, text=hdr_text, anchor=anch, command=lambda c=col_name: self._sort_by(c))
            self.tree.column(col_name, width=w, anchor=anch)

    def _create_kpi_card(self, parent, col_idx, title, default_val, fg_color, bg_pill):
        card = ctk.CTkFrame(parent, fg_color=BG_SURFACE_CARD, corner_radius=10, border_width=1, border_color=BORDER_DEFAULT)
        card.grid(row=0, column=col_idx, sticky="nsew", padx=SP_4 if col_idx > 0 else (SP_0, SP_4))

        inner = tk.Frame(card, bg=BG_SURFACE_CARD, padx=SP_6, pady=SP_6)
        inner.pack(fill="both", expand=True)

        lbl_title = tk.Label(
            inner, text=title, font=(FONT_NAME, 8, "bold"), fg=TEXT_MUTED, bg=BG_SURFACE_CARD
        )
        lbl_title.pack(anchor="w")

        lbl_val = tk.Label(
            inner, text=default_val, font=(FONT_NAME, 11, "bold"), fg=fg_color, bg=BG_SURFACE_CARD
        )
        lbl_val.pack(anchor="w", pady=(SP_4, SP_0))
        lbl_val.title_label = lbl_title
        return lbl_val

    def _set_filter_today(self):
        t = str(get_today_wib())
        self.ent_start_date.delete(0, "end")
        self.ent_start_date.insert(0, t)
        self.ent_end_date.delete(0, "end")
        self.ent_end_date.insert(0, t)
        self.load_data(reset_page=True)

    def _set_filter_this_month(self):
        today = get_today_wib()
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
        sel_cat = self.cb_category.get() if hasattr(self, "cb_category") else "Semua Kategori"
        q = self.ent_search.get().strip() if hasattr(self, "ent_search") else ""

        page = self.paginator.current_page
        eff_limit = None if self.paginator.current_page_size_str == "Semua" else self.paginator.page_size
        cust_name_param = sel_cust if sel_cust != "Semua Pelanggan" else None
        shift_num_param = sel_shift if sel_shift != "Semua Shift" else None
        cat_name_param = sel_cat if sel_cat != "Semua Kategori" else None
        need_meta = (
            not hasattr(self, "customers_list") or not self.customers_list or
            not hasattr(self, "categories_list") or not self.categories_list
        )
        cur_mode = self.report_mode

        def _fetch():
            # 1. Server-Side SQL Aggregation Summary
            if cur_mode == "details":
                summary = api_client.get_pos_transactions_summary(
                    store_id=store_id, start_date=sd or None, end_date=ed or None,
                    customer_name=cust_name_param, shift_number=shift_num_param,
                    category_name=cat_name_param,
                    q=q or None
                ) or {}
                data_res = api_client.get_pos_transactions_details(
                    store_id=store_id, start_date=sd or None, end_date=ed or None,
                    customer_name=cust_name_param, shift_number=shift_num_param,
                    category_name=cat_name_param,
                    q=q or None, page=page, limit=eff_limit
                ) or {}
            elif cur_mode == "items":
                sort_col = getattr(self, "sort_column", "qty")
                sort_direction = "desc" if getattr(self, "sort_reverse", True) else "asc"
                data_res = api_client.get_pos_sales_by_items(
                    store_id=store_id, start_date=sd or None, end_date=ed or None,
                    customer_name=cust_name_param, shift_number=shift_num_param,
                    category_name=cat_name_param,
                    sort_by=sort_col, sort_dir=sort_direction,
                    q=q or None, page=page, limit=eff_limit
                ) or {}
                summary = data_res if isinstance(data_res, dict) else {}
            else:
                summary = api_client.get_pos_transactions_summary(
                    store_id=store_id, start_date=sd or None, end_date=ed or None,
                    customer_name=cust_name_param, shift_number=shift_num_param,
                    category_name=cat_name_param,
                    q=q or None
                ) or {}
                data_res = api_client.get_pos_transactions(
                    store_id=store_id, start_date=sd or None, end_date=ed or None,
                    customer_name=cust_name_param, shift_number=shift_num_param,
                    q=q or None, page=page, limit=eff_limit
                ) or {}

            # 3. Metadata combobox (di-cache setelah pemanggilan pertama)
            customers = api_client.get_customers(is_active=True) if need_meta else None
            shifts = api_client.get_shift_history(store_id=store_id, limit=100) if need_meta else None
            categories = api_client.get_categories(is_active=True) if need_meta else None

            return summary, data_res, customers, shifts, categories

        def _update_ui(result):
            if not self.winfo_exists():
                return
            self.paginator.set_loading(False)
            summary, data_res, customers, shifts, categories = result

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

            if categories is not None:
                self.categories_list = categories or []
                cat_names = ["Semua Kategori"] + [c.get("name") for c in self.categories_list if c.get("name")]
                cur_cat = self.cb_category.get()
                self.cb_category.configure(values=cat_names)
                if cur_cat in cat_names:
                    self.cb_category.set(cur_cat)
                else:
                    self.cb_category.current(0)

            if isinstance(data_res, dict) and "items" in data_res:
                items = data_res.get("items", [])
                total_count = data_res.get("total_count", len(items))
            elif isinstance(data_res, list):
                items = data_res
                total_count = len(items)
            else:
                items = []
                total_count = 0

            self._is_server_paginated = True
            self.current_page_data = items
            if cur_mode == "summary":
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
            # Fallback ke filter data lokal jika ada
            if hasattr(self, "transactions_data") and self.transactions_data:
                self.apply_filters()

        run_in_background(_fetch, on_done=_update_ui, on_error=_on_error, root=self.winfo_toplevel())

    def _update_kpi_cards_from_summary(self, summary):
        if not summary or not isinstance(summary, dict):
            summary = {}
        gross_sales = float(summary.get("grand_total_gross_sales", summary.get("gross_sales", 0.0)))
        sales = float(summary.get("grand_total_sales", summary.get("total_sales", 0.0)))
        if gross_sales <= 0.0 and sales > 0.0:
            tot_disc = float(summary.get("grand_total_discount", summary.get("total_discount", 0.0)))
            gross_sales = sales + tot_disc
        cogs = float(summary.get("grand_total_cogs", summary.get("total_cogs", 0.0)))
        margin = float(summary.get("grand_total_margin", summary.get("total_margin", sales - cogs)))
        margin_pct = float(summary.get("avg_margin_pct", summary.get("margin_percent", 0.0)))
        trxs = int(summary.get("total_trxs", 0))
        qty = int(summary.get("total_qty", 0))
        custs = int(summary.get("unique_customers", 0))
        spd = float(summary.get("period_spd", 0.0))
        std = float(summary.get("period_std", 0.0))

        # KPI 1: Total Gross Sales
        if hasattr(self, "kpi_gross_sales") and self.kpi_gross_sales:
            self.kpi_gross_sales.configure(text=format_rupiah(gross_sales))

        # KPI 2: Total Net Sales
        if hasattr(self, "kpi_total_sales") and self.kpi_total_sales:
            self.kpi_total_sales.configure(text=format_rupiah(sales))

        # KPI 3: Total Margin Laba
        if hasattr(self, "kpi_total_margin") and self.kpi_total_margin:
            self.kpi_total_margin.configure(text=f"{format_rupiah(margin)} ({margin_pct:.1f}%)")

        # KPI 4: Total Struk Transaksi
        if hasattr(self, "kpi_total_trxs") and self.kpi_total_trxs:
            self.kpi_total_trxs.configure(text=f"{trxs:,} Transaksi".replace(",", "."))

        # KPI 5: Total Unit Terjual
        if hasattr(self, "kpi_total_qty") and self.kpi_total_qty:
            self.kpi_total_qty.configure(text=f"{qty:,} Pcs".replace(",", "."))

        # KPI 6: Pelanggan Terlayani
        if hasattr(self, "kpi_total_cust") and self.kpi_total_cust:
            self.kpi_total_cust.configure(text=f"{custs:,} Pelanggan".replace(",", "."))

        # KPI 7: Kecepatan Ritel (SPD & STD)
        if hasattr(self, "kpi_speed") and self.kpi_speed:
            self.kpi_speed.configure(text=f"SPD: {format_rupiah(spd)} | STD: {std:.1f}")

        # ⚡ PPN-001 (FASE 5): Banner Rekapitulasi Pajak (PPN Keluaran dari Penjualan Kasir)
        tax_val = float(summary.get("total_tax", 0.0) or 0.0)
        dpp_val = float(summary.get("total_dpp", 0.0) or 0.0)
        with_tax = float(summary.get("total_with_tax", sales + tax_val) or (sales + tax_val))
        if hasattr(self, "frame_ppn") and self.frame_ppn:
            if tax_val > 0 or dpp_val > 0:
                net_kena = float(summary.get("total_net_taxable", dpp_val) or dpp_val)
                net_bebas = float(summary.get("total_net_non_taxable", 0.0) or 0.0)
                self.lbl_ppn_strip.configure(
                    text=(
                        f"🏛️ PPN KELUARAN (DIPUNGUT DARI KONSUMEN): {format_rupiah(tax_val)}   |   "
                        f"DPP: {format_rupiah(dpp_val)}   |   "
                        f"Kena PPN: {format_rupiah(net_kena)}   |   "
                        f"Bebas PPN: {format_rupiah(net_bebas)}   |   "
                        f"Total Omset Termasuk PPN: {format_rupiah(with_tax)}"
                    ),
                    fg=COLOR_PRIMARY
                )
            else:
                self.lbl_ppn_strip.configure(
                    text=f"🏛️ STATUS PPN KELUARAN: Rp 0 (Non-BKP / Tidak Ada PPN Periode Ini)   |   DPP Net: {format_rupiah(sales)}",
                    fg=TEXT_MUTED
                )
            if not self.frame_ppn.winfo_ismapped():
                self.frame_ppn.pack(fill="x", pady=(0, SP_10), after=self.kpi_frame)

    def apply_filters(self):
        """Menerapkan filter lokal pada dataset dan merender halaman (kompatibel untuk offline/test)"""
        q = self.ent_search.get().strip().lower()
        sel_cust = self.cb_customer.get() if hasattr(self, "cb_customer") else "Semua Pelanggan"
        sel_shift = self.cb_shift.get() if hasattr(self, "cb_shift") else "Semua Shift"
        sel_cat = self.cb_category.get() if hasattr(self, "cb_category") else "Semua Kategori"

        # 1. Filter dasar transaksi
        base_filtered = []
        for t in self.transactions_data:
            # Filter Pelanggan
            if sel_cust != "Semua Pelanggan" and t.get("customer_name") != sel_cust:
                continue

            # Filter Shift
            if sel_shift != "Semua Shift" and str(t.get("shift_number")) != sel_shift:
                continue

            # Filter Search Bar (untuk summary mode)
            if q and self.report_mode == "summary":
                no_str = str(t.get("transaction_no", "")).lower()
                csh_str = str(t.get("cashier_name", "")).lower()
                cst_str = str(t.get("customer_name", "")).lower()
                if q not in no_str and q not in csh_str and q not in cst_str:
                    continue

            base_filtered.append(t)

        # 2. Update KPI dari dataset lokal
        tot_sales = sum(t.get("grand_total", 0) for t in base_filtered)
        tot_qty = sum(t.get("total_qty", 0) for t in base_filtered)
        tot_tax = sum(float(t.get("tax", 0) or 0) for t in base_filtered)
        tot_dpp = sum(float(t.get("dpp", 0) or 0) for t in base_filtered)
        tot_discount = sum(float(d.get("discount", 0.0)) for t in base_filtered for d in t.get("items", []))
        tot_gross_sales = tot_sales + tot_discount
        tot_cogs = sum(d.get("qty", 0) * d.get("buy_price", 0.0) for t in base_filtered for d in t.get("items", []))
        tot_margin = tot_sales - tot_cogs
        margin_pct = (tot_margin / tot_sales * 100.0) if tot_sales > 0 else 0.0
        unique_custs = len(set(t.get("customer_name", "Umum") for t in base_filtered if t.get("customer_name")))
        p_days = 1
        sd_str = self.ent_start_date.get().strip()
        ed_str = self.ent_end_date.get().strip()
        if sd_str and ed_str:
            try:
                s_d = datetime.strptime(sd_str, "%Y-%m-%d").date()
                e_d = datetime.strptime(ed_str, "%Y-%m-%d").date()
                p_days = max(1, (e_d - s_d).days + 1)
            except Exception:
                p_days = 1
        period_spd = round(tot_sales / p_days, 2)
        period_std = round(len(base_filtered) / p_days, 2)

        self._update_kpi_cards_from_summary({
            "gross_sales": tot_gross_sales,
            "grand_total_gross_sales": tot_gross_sales,
            "total_discount": tot_discount,
            "total_sales": tot_sales,
            "grand_total_sales": tot_sales,
            "total_tax": tot_tax,
            "total_dpp": tot_dpp,
            "total_cogs": tot_cogs,
            "total_margin": tot_margin,
            "margin_percent": margin_pct,
            "total_trxs": len(base_filtered),
            "total_qty": tot_qty,
            "unique_customers": unique_custs,
            "period_days": p_days,
            "period_spd": period_spd,
            "period_std": period_std
        })

        # 3. Bentuk dataset sesuai mode laporan aktif
        if self.report_mode == "details":
            detail_items = []
            for t in base_filtered:
                for it in t.get("items", []):
                    b_code = str(it.get("barcode", "-"))
                    p_name = str(it.get("name") or it.get("product_name", "Produk"))
                    t_no = str(t.get("transaction_no", "-"))
                    csh = str(t.get("cashier_name", "-"))
                    cust = str(t.get("customer_name", "Umum"))
                    cat = str(it.get("category") or it.get("category_name", "-"))

                    if sel_cat != "Semua Kategori" and cat != sel_cat:
                        continue
                    if q:
                        if (q not in b_code.lower() and q not in p_name.lower() and
                            q not in t_no.lower() and q not in csh.lower() and q not in cust.lower() and q not in cat.lower()):
                            continue

                    detail_items.append({
                        "id": it.get("id") or len(detail_items) + 1,
                        "transaction_id": t.get("id"),
                        "transaction_no": t_no,
                        "created_at": t.get("created_at", "-"),
                        "cashier_name": csh,
                        "customer_name": cust,
                        "barcode": b_code,
                        "name": p_name,
                        "product_name": p_name,
                        "category": cat,
                        "category_name": cat,
                        "qty": it.get("qty", 0),
                        "unit": it.get("unit", "PCS"),
                        "sell_price": it.get("sell_price", 0.0),
                        "discount": it.get("discount", 0.0),
                        "tax_amount": it.get("tax_amount", 0.0),
                        "subtotal": it.get("subtotal", 0.0),
                        "payment_method": t.get("payment_method", "CASH")
                    })
            self.filtered_data = detail_items
        elif self.report_mode == "items":
            prod_agg = {}
            p_days = 1
            sd_str = self.ent_start_date.get().strip()
            ed_str = self.ent_end_date.get().strip()
            if sd_str and ed_str:
                try:
                    s_d = datetime.strptime(sd_str, "%Y-%m-%d").date()
                    e_d = datetime.strptime(ed_str, "%Y-%m-%d").date()
                    p_days = max(1, (e_d - s_d).days + 1)
                except Exception:
                    p_days = 1

            for t in base_filtered:
                for it in t.get("items", []):
                    b_code = str(it.get("barcode", "-"))
                    p_name = str(it.get("name") or it.get("product_name", "Produk"))
                    cat = str(it.get("category") or it.get("category_name", "-"))
                    unit = str(it.get("unit", "PCS"))
                    buy_price = float(it.get("buy_price", 0.0))

                    if sel_cat != "Semua Kategori" and cat != sel_cat:
                        continue
                    if q and (q not in b_code.lower() and q not in p_name.lower() and q not in cat.lower()):
                        continue

                    key = (b_code, p_name, unit)
                    if key not in prod_agg:
                        prod_agg[key] = {
                            "barcode": b_code,
                            "name": p_name,
                            "product_name": p_name,
                            "category": cat,
                            "category_name": cat,
                            "unit": unit,
                            "buy_price": buy_price,
                            "total_qty": 0,
                            "total_trxs": 0,
                            "total_discount": 0.0,
                            "total_sales": 0.0,
                            "total_cogs": 0.0,
                            "total_tax": 0.0,
                            "total_dpp": 0.0,
                            "seen_trxs": set()
                        }
                    rec = prod_agg[key]
                    it_qty = int(it.get("qty", 0))
                    rec["total_qty"] += it_qty
                    rec["total_discount"] += float(it.get("discount", 0.0))
                    sub_val = float(it.get("subtotal", 0.0))
                    tax_val = float(it.get("tax_amount", 0.0))
                    dpp_val = float(it.get("tax_base") or (sub_val - tax_val if tax_val > 0 else sub_val))
                    rec["total_sales"] += sub_val
                    rec["total_cogs"] += it_qty * float(it.get("buy_price") or buy_price)
                    rec["total_tax"] += tax_val
                    rec["total_dpp"] += dpp_val
                    rec["seen_trxs"].add(t.get("id"))

            agg_list = []
            grand_omset = sum(r["total_sales"] for r in prod_agg.values())
            for r in prod_agg.values():
                t_trxs = len(r["seen_trxs"])
                r["total_trxs"] = t_trxs
                del r["seen_trxs"]
                t_qty = r["total_qty"]
                t_sales = r["total_sales"]
                t_cogs = r["total_cogs"]
                t_tax = r["total_tax"]
                t_dpp = r.get("total_dpp", 0.0)
                r["gross_sales"] = t_sales
                r["net_sales"] = t_dpp if t_dpp > 0 else (round(t_sales - t_tax, 2) if t_tax > 0 else t_sales)
                r["avg_price"] = (t_sales / t_qty) if t_qty > 0 else 0.0
                r["margin_amount"] = round(t_sales - t_cogs, 2)
                r["margin_percent"] = round((r["margin_amount"] / t_sales * 100.0), 2) if t_sales > 0 else 0.0
                r["std"] = round(t_trxs / p_days, 2)
                r["spd"] = round(t_sales / p_days, 2)
                r["contribution_pct"] = round((t_sales / grand_omset * 100.0), 2) if grand_omset > 0 else 0.0
                agg_list.append(r)
            self.filtered_data = agg_list
        else:
            self.filtered_data = base_filtered

        self._sort_data()
        self.paginator.update_pagination(len(self.filtered_data))
        sliced_data, offset = self.paginator.get_slice(self.filtered_data)
        self._render_rows(sliced_data, start_offset=offset)

    def _update_kpi_cards(self, total_count=None):
        tot_sales = sum(t.get("grand_total", 0) for t in self.filtered_data)
        tot_trxs = total_count if total_count is not None else len(self.filtered_data)
        tot_qty = sum(t.get("total_qty", 0) for t in self.filtered_data)
        tot_tax = sum(float(t.get("tax", 0) or 0) for t in self.filtered_data)
        tot_dpp = sum(float(t.get("dpp", 0) or 0) for t in self.filtered_data)
        unique_custs = len(set(t.get("customer_name", "Umum") for t in self.filtered_data if t.get("customer_name")))

        self._update_kpi_cards_from_summary({
            "total_sales": tot_sales,
            "total_tax": tot_tax,
            "total_dpp": tot_dpp,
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
        numeric_cols = (
            "grand_total", "dpp", "tax", "total_tax", "tax_amount", "total_qty", "item_count", "qty", "sell_price",
            "discount", "subtotal", "total_sales", "gross_sales", "net_sales", "total_discount",
            "avg_price", "total_trxs", "contribution_pct",
            "total_cogs", "buy_price", "margin_amount", "margin_percent",
            "std", "spd"
        )
        def _get_val(x):
            v = x.get(col, "")
            if v is None:
                return 0.0 if col in numeric_cols else ""
            if col in numeric_cols:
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

        for idx, row_data in enumerate(items, start=offset + 1):
            tag = get_zebra_tag(idx - 1)
            if self.report_mode == "details":
                row_id = f"det_{row_data.get('id', idx)}_{idx}"
                self.tree.insert("", "end", iid=row_id, values=(
                    idx,
                    row_data.get("transaction_no", "-"),
                    row_data.get("created_at", "-"),
                    row_data.get("cashier_name", "-"),
                    row_data.get("customer_name", "Umum"),
                    row_data.get("barcode", "-"),
                    row_data.get("product_name") or row_data.get("name", "Produk"),
                    row_data.get("category_name") or row_data.get("category", "-"),
                    f"{int(row_data.get('qty', 0)):,}".replace(",", "."),
                    row_data.get("unit", "PCS"),
                    format_rupiah(row_data.get("sell_price", 0)),
                    format_rupiah(row_data.get("discount", 0)),
                    format_rupiah(row_data.get("tax_amount", 0)),
                    format_rupiah(row_data.get("subtotal", 0)),
                    row_data.get("payment_method", "CASH")
                ), tags=(tag,))
            elif self.report_mode == "items":
                row_id = f"it_{idx}"
                gross_val = float(row_data.get("gross_sales") or row_data.get("total_sales", 0))
                tax_val = float(row_data.get("total_tax", 0))
                dpp_val = float(row_data.get("total_dpp", 0))
                net_val = float(row_data.get("net_sales") or (dpp_val if dpp_val > 0 else (gross_val - tax_val if tax_val > 0 else gross_val)))
                self.tree.insert("", "end", iid=row_id, values=(
                    idx,
                    row_data.get("barcode", "-"),
                    row_data.get("product_name") or row_data.get("name", "Produk"),
                    row_data.get("category_name") or row_data.get("category", "-"),
                    row_data.get("unit", "PCS"),
                    f"{int(row_data.get('total_trxs', 0)):,}".replace(",", "."),
                    f"{int(row_data.get('total_qty', 0)):,}".replace(",", "."),
                    format_rupiah(gross_val),
                    format_rupiah(row_data.get("total_cogs", 0)),
                    format_rupiah(net_val),
                    format_rupiah(tax_val),
                    format_rupiah(row_data.get("margin_amount", 0)),
                    f"{float(row_data.get('margin_percent', 0)):.1f}%",
                    f"{float(row_data.get('std', 0)):.2f}",
                    format_rupiah(row_data.get("spd", 0)),
                    f"{float(row_data.get('contribution_pct', 0)):.2f}%"
                ), tags=(tag,))
            else:
                row_id = str(row_data.get("id", idx))
                self.tree.insert("", "end", iid=row_id, values=(
                    idx,
                    row_data.get("transaction_no", "-"),
                    row_data.get("created_at", "-"),
                    row_data.get("cashier_name", "-"),
                    row_data.get("shift_number", "-"),
                    row_data.get("customer_name", "Umum"),
                    row_data.get("item_count", 0),
                    f"{int(row_data.get('total_qty', 0)):,}".replace(",", "."),
                    format_rupiah(row_data.get("dpp", 0)),
                    format_rupiah(row_data.get("tax", 0)),
                    format_rupiah(row_data.get("grand_total", 0)),
                    row_data.get("payment_method", "CASH"),
                    row_data.get("status", "COMPLETED")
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
        row_id = sel[0]

        if self.report_mode == "summary":
            found = next((t for t in getattr(self, "filtered_data", []) if str(t.get("id")) == str(row_id)), None)
            if not found:
                vals = self.tree.item(row_id, "values")
                if vals and len(vals) > 1:
                    t_no = vals[1]
                    found = next((t for t in getattr(self, "filtered_data", []) if t.get("transaction_no") == t_no), None)
            if found:
                SalesDetailModal(self.winfo_toplevel(), found)
            else:
                vals = self.tree.item(row_id, "values")
                if vals and len(vals) > 1:
                    trx_no = vals[1]
                    def _fetch():
                        return api_client.get_pos_transaction(trx_no)
                    def _on_done(res):
                        if res and self.winfo_exists():
                            SalesDetailModal(self.winfo_toplevel(), res)
                    def _on_error(err):
                        if self.winfo_exists():
                            messagebox.showerror("Gagal Memuat Detail", f"Gagal mengambil detail transaksi {trx_no}:\n{err}", parent=self.winfo_toplevel())
                    run_in_background(_fetch, on_done=_on_done, on_error=_on_error, root=self.winfo_toplevel())

        elif self.report_mode == "details":
            vals = self.tree.item(row_id, "values")
            if vals and len(vals) > 1:
                trx_no = vals[1]
                found = next((t for t in getattr(self, "transactions_data", []) if t.get("transaction_no") == trx_no), None)
                has_item_taxes = found and found.get("items") and any(float(it.get("tax_amount", 0.0) or 0.0) > 0 for it in found.get("items", []))
                if found and has_item_taxes:
                    SalesDetailModal(self.winfo_toplevel(), found)
                else:
                    def _fetch():
                        return api_client.get_pos_transaction(trx_no)
                    def _on_done(res):
                        if res and self.winfo_exists():
                            SalesDetailModal(self.winfo_toplevel(), res)
                    def _on_error(err):
                        if self.winfo_exists():
                            messagebox.showerror("Gagal Memuat Detail", f"Gagal mengambil detail transaksi {trx_no}:\n{err}", parent=self.winfo_toplevel())
                    run_in_background(_fetch, on_done=_on_done, on_error=_on_error, root=self.winfo_toplevel())

    def export_excel(self):
        """Mengekspor hasil laporan penjualan lengkap sesuai mode aktif ke Microsoft Excel (.xlsx)"""
        if not HAS_OPENPYXL:
            messagebox.showwarning(
                "Peringatan Library",
                "Library 'openpyxl' belum terpasang. Silakan install dengan:\npip install openpyxl",
                parent=self.winfo_toplevel()
            )
            return

        cur_mode = self.report_mode
        mode_info = REPORT_MODES.get(cur_mode, REPORT_MODES["summary"])
        sheet_title = mode_info.get("sheet_title", "Laporan Penjualan")

        mode_file_prefix = {
            "summary": "Laporan_Penjualan_Per_Nota",
            "details": "Laporan_Penjualan_Detail_Per_Nota",
            "items": "Laporan_Penjualan_Per_Item"
        }.get(cur_mode, "Laporan_Penjualan")

        default_filename = f"{mode_file_prefix}_{self.ent_start_date.get()}_{self.ent_end_date.get()}.xlsx"
        filepath = filedialog.asksaveasfilename(
            parent=self.winfo_toplevel(),
            defaultextension=".xlsx",
            filetypes=[("Excel Files (*.xlsx)", "*.xlsx")],
            initialfile=default_filename
        )
        if not filepath:
            return

        top_parent = self.winfo_toplevel()
        is_server_paginated = getattr(self, "_is_server_paginated", False)
        sd = self.ent_start_date.get().strip()
        ed = self.ent_end_date.get().strip()
        store_id = client_config.get("store_id", 1)
        sel_cust = self.cb_customer.get() if hasattr(self, "cb_customer") else "Semua Pelanggan"
        sel_shift = self.cb_shift.get() if hasattr(self, "cb_shift") else "Semua Shift"
        sel_cat = self.cb_category.get() if hasattr(self, "cb_category") else "Semua Kategori"
        q = self.ent_search.get().strip() if hasattr(self, "ent_search") else ""
        cached_filtered_data = list(getattr(self, "filtered_data", []))
        sort_col = getattr(self, "sort_column", "qty")
        sort_rev = getattr(self, "sort_reverse", True)
        now_dt_str = get_now_wib().strftime('%Y-%m-%d %H:%M:%S')

        def _bg_export_task():
            if is_server_paginated:
                cust_name_param = sel_cust if sel_cust != "Semua Pelanggan" else None
                shift_num_param = sel_shift if sel_shift != "Semua Shift" else None
                cat_name_param = sel_cat if sel_cat != "Semua Kategori" else None

                if cur_mode == "details":
                    all_data = api_client.get_all_pos_transactions_details(
                        store_id=store_id, start_date=sd or None, end_date=ed or None,
                        customer_name=cust_name_param, shift_number=shift_num_param,
                        category_name=cat_name_param,
                        q=q or None
                    )
                elif cur_mode == "items":
                    all_data = api_client.get_all_pos_sales_by_items(
                        store_id=store_id, start_date=sd or None, end_date=ed or None,
                        customer_name=cust_name_param, shift_number=shift_num_param,
                        category_name=cat_name_param,
                        sort_by=sort_col,
                        sort_dir="desc" if sort_rev else "asc",
                        q=q or None
                    )
                else:
                    all_data = api_client.get_all_pos_transactions(
                        store_id=store_id, start_date=sd or None, end_date=ed or None,
                        customer_name=cust_name_param, shift_number=shift_num_param,
                        q=q or None
                    )
                export_data = all_data if isinstance(all_data, list) else []
            else:
                export_data = cached_filtered_data

            if not export_data:
                return {"empty": True}

            self._build_and_save_sales_excel(
                export_data=export_data,
                filepath=filepath,
                cur_mode=cur_mode,
                sheet_title=sheet_title,
                sd=sd,
                ed=ed,
                sel_cat=sel_cat,
                now_dt_str=now_dt_str
            )
            return {"empty": False, "filepath": filepath}

        def _on_export_done(res):
            if not res:
                return
            if res.get("empty"):
                messagebox.showinfo("Export Excel", "Tidak ada data penjualan untuk diekspor pada filter aktif.", parent=top_parent)
            else:
                messagebox.showinfo("Export Berhasil", f"Laporan Penjualan ({sheet_title}) berhasil diekspor ke:\n{res.get('filepath')}", parent=top_parent)

        def _on_export_error(err):
            messagebox.showerror("Export Gagal", f"Gagal mengekspor data ke Excel:\n{str(err)}", parent=top_parent)

        run_in_background(_bg_export_task, on_done=_on_export_done, on_error=_on_export_error, root=self)

    def _build_and_save_sales_excel(self, export_data, filepath, cur_mode, sheet_title, sd, ed, sel_cat, now_dt_str):
        try:
            wb = openpyxl.Workbook()
            ws = wb.active
            ws.title = sheet_title

            header_fill = PatternFill(start_color="1E3A8A", end_color="1E3A8A", fill_type="solid")
            header_font = Font(name="Arial", size=10, bold=True, color="FFFFFF")
            thin_border = Border(
                left=Side(style='thin', color='CBD5E1'),
                right=Side(style='thin', color='CBD5E1'),
                top=Side(style='thin', color='CBD5E1'),
                bottom=Side(style='thin', color='CBD5E1')
            )
            alt_fill = PatternFill(start_color="F8FAFC", end_color="F8FAFC", fill_type="solid")

            if cur_mode == "details":
                headers = [
                    "No", "No. Struk Transaksi", "Tanggal & Jam", "Kasir", "Pelanggan",
                    "Barcode SKU", "Nama Produk / Barang", "Kategori", "Qty", "Satuan",
                    "Harga Jual (Rp)", "Diskon (Rp)", "PPN (Rp)", "Subtotal (Rp)", "Metode Bayar"
                ]
                last_col_letter = get_column_letter(len(headers))

                # 1. Judul Dokumen
                ws.merge_cells(f"A1:{last_col_letter}1")
                ws["A1"] = "LAPORAN PENJUALAN DETAIL PER NOTA - TOKOKU POS"
                ws["A1"].font = Font(name="Arial", size=14, bold=True, color="1E3A8A")
                ws["A1"].alignment = Alignment(horizontal="center", vertical="center")

                ws.merge_cells(f"A2:{last_col_letter}2")
                ws["A2"] = f"Periode: {sd} s.d {ed}  |  Tanggal Cetak: {now_dt_str} WIB"
                ws["A2"].font = Font(name="Arial", size=10, italic=True, color="475569")
                ws["A2"].alignment = Alignment(horizontal="center", vertical="center")

                ws.append([]) # Row 3
                ws.append(headers) # Row 4

                for col_idx in range(1, len(headers) + 1):
                    cell = ws.cell(row=4, column=col_idx)
                    cell.fill = header_fill
                    cell.font = header_font
                    cell.alignment = Alignment(horizontal="center", vertical="center")
                    cell.border = thin_border

                tot_qty_sum = 0
                tot_subtotal_sum = 0
                tot_disc_sum = 0
                tot_tax_sum = 0

                for idx, d in enumerate(export_data, 1):
                    q = int(d.get("qty", 0))
                    sp = float(d.get("sell_price", 0))
                    disc = float(d.get("discount", 0))
                    tax_val = float(d.get("tax_amount", 0))
                    sub = float(d.get("subtotal", 0))
                    tot_qty_sum += q
                    tot_disc_sum += disc
                    tot_tax_sum += tax_val
                    tot_subtotal_sum += sub

                    row_vals = [
                        idx,
                        d.get("transaction_no", "-"),
                        d.get("created_at", "-"),
                        d.get("cashier_name", "-"),
                        d.get("customer_name", "Umum"),
                        d.get("barcode", "-"),
                        d.get("product_name") or d.get("name", "Produk"),
                        d.get("category_name") or d.get("category", "-"),
                        q,
                        d.get("unit", "PCS"),
                        sp,
                        disc,
                        tax_val,
                        sub,
                        d.get("payment_method", "CASH")
                    ]
                    ws.append(row_vals)
                    row_num = 4 + idx

                    for col_idx in range(1, len(headers) + 1):
                        cell = ws.cell(row=row_num, column=col_idx)
                        cell.border = thin_border
                        if idx % 2 == 0:
                            cell.fill = alt_fill
                        if col_idx in (1, 3, 9, 10, 15):
                            cell.alignment = Alignment(horizontal="center")
                        elif col_idx in (11, 12, 13, 14):
                            cell.alignment = Alignment(horizontal="right")
                            cell.number_format = '#,##0'

                sum_row_num = 5 + len(export_data)
                ws.cell(row=sum_row_num, column=1, value="TOTAL")
                ws.merge_cells(start_row=sum_row_num, start_column=1, end_row=sum_row_num, end_column=8)
                sum_label = ws.cell(row=sum_row_num, column=1)
                sum_label.font = Font(name="Arial", size=10, bold=True)
                sum_label.alignment = Alignment(horizontal="right", vertical="center")

                c_qty = ws.cell(row=sum_row_num, column=9, value=tot_qty_sum)
                c_qty.font = Font(name="Arial", size=10, bold=True)
                c_qty.alignment = Alignment(horizontal="center")
                c_qty.number_format = '#,##0'

                c_disc = ws.cell(row=sum_row_num, column=12, value=tot_disc_sum)
                c_disc.font = Font(name="Arial", size=10, bold=True)
                c_disc.alignment = Alignment(horizontal="right")
                c_disc.number_format = '#,##0'

                c_tax = ws.cell(row=sum_row_num, column=13, value=tot_tax_sum)
                c_tax.font = Font(name="Arial", size=10, bold=True)
                c_tax.alignment = Alignment(horizontal="right")
                c_tax.number_format = '#,##0'

                c_sub = ws.cell(row=sum_row_num, column=14, value=tot_subtotal_sum)
                c_sub.font = Font(name="Arial", size=10, bold=True, color="15803D")
                c_sub.alignment = Alignment(horizontal="right")
                c_sub.number_format = '#,##0'

                for col_idx in range(1, len(headers) + 1):
                    c = ws.cell(row=sum_row_num, column=col_idx)
                    c.border = thin_border
                    c.fill = PatternFill(start_color="E2E8F0", end_color="E2E8F0", fill_type="solid")

            elif cur_mode == "items":
                headers = [
                    "No", "Barcode SKU", "Nama Produk / Barang", "Kategori", "Satuan",
                    "Jml Struk", "Total Qty Terjual", "Gross Sales (Rp)", "HPP Modal (Rp)",
                    "Net Sales (Rp)", "PPN (Rp)", "Margin Sales (Rp)", "Margin (%)",
                    "STD (Struk/Hari)", "SPD (Rp/Hari)", "Kontribusi (%)"
                ]
                last_col_letter = get_column_letter(len(headers))

                # 1. Judul Dokumen
                ws.merge_cells(f"A1:{last_col_letter}1")
                ws["A1"] = "LAPORAN PRODUK TERLARIS & ANALISIS MARGIN PENJUALAN - TOKOKU POS"
                ws["A1"].font = Font(name="Arial", size=14, bold=True, color="1E3A8A")
                ws["A1"].alignment = Alignment(horizontal="center", vertical="center")

                ws.merge_cells(f"A2:{last_col_letter}2")
                cat_info = f"  |  Kategori: {sel_cat}" if sel_cat != "Semua Kategori" else ""
                ws["A2"] = f"Periode: {sd} s.d {ed}{cat_info}  |  Tanggal Cetak: {now_dt_str} WIB"
                ws["A2"].font = Font(name="Arial", size=10, italic=True, color="475569")
                ws["A2"].alignment = Alignment(horizontal="center", vertical="center")

                ws.append([]) # Row 3
                ws.append(headers) # Row 4

                for col_idx in range(1, len(headers) + 1):
                    cell = ws.cell(row=4, column=col_idx)
                    cell.fill = header_fill
                    cell.font = header_font
                    cell.alignment = Alignment(horizontal="center", vertical="center")
                    cell.border = thin_border

                tot_trxs_sum = 0
                tot_qty_sum = 0
                tot_gross_sum = 0
                tot_cogs_sum = 0
                tot_net_sum = 0
                tot_tax_sum = 0
                tot_margin_sum = 0
                tot_std_sum = 0
                tot_spd_sum = 0

                for idx, it in enumerate(export_data, 1):
                    trxs = int(it.get("total_trxs", 0))
                    q = int(it.get("total_qty", 0))
                    gross_val = float(it.get("gross_sales") or it.get("total_sales", 0))
                    cogs = float(it.get("total_cogs", 0))
                    tax_val = float(it.get("total_tax", 0))
                    dpp_val = float(it.get("total_dpp", 0))
                    net_val = float(it.get("net_sales") or (dpp_val if dpp_val > 0 else (gross_val - tax_val if tax_val > 0 else gross_val)))
                    margin_rp = float(it.get("margin_amount", gross_val - cogs))
                    margin_pct = float(it.get("margin_percent", 0))
                    std = float(it.get("std", 0))
                    spd = float(it.get("spd", 0))
                    pct = float(it.get("contribution_pct", 0))

                    tot_trxs_sum += trxs
                    tot_qty_sum += q
                    tot_gross_sum += gross_val
                    tot_cogs_sum += cogs
                    tot_net_sum += net_val
                    tot_tax_sum += tax_val
                    tot_margin_sum += margin_rp
                    tot_std_sum += std
                    tot_spd_sum += spd

                    row_vals = [
                        idx,
                        it.get("barcode", "-"),
                        it.get("product_name") or it.get("name", "Produk"),
                        it.get("category_name") or it.get("category", "-"),
                        it.get("unit", "PCS"),
                        trxs,
                        q,
                        gross_val,
                        cogs,
                        net_val,
                        tax_val,
                        margin_rp,
                        f"{margin_pct:.1f}%",
                        std,
                        spd,
                        f"{pct:.2f}%"
                    ]
                    ws.append(row_vals)
                    row_num = 4 + idx

                    for col_idx in range(1, len(headers) + 1):
                        cell = ws.cell(row=row_num, column=col_idx)
                        cell.border = thin_border
                        if idx % 2 == 0:
                            cell.fill = alt_fill
                        if col_idx in (1, 4, 5, 6, 7, 13, 14, 16):
                            cell.alignment = Alignment(horizontal="center")
                        elif col_idx in (8, 9, 10, 11, 12, 15):
                            cell.alignment = Alignment(horizontal="right")
                            cell.number_format = '#,##0'

                sum_row_num = 5 + len(export_data)
                ws.cell(row=sum_row_num, column=1, value="TOTAL")
                ws.merge_cells(start_row=sum_row_num, start_column=1, end_row=sum_row_num, end_column=5)
                sum_label = ws.cell(row=sum_row_num, column=1)
                sum_label.font = Font(name="Arial", size=10, bold=True)
                sum_label.alignment = Alignment(horizontal="right", vertical="center")

                c_trxs = ws.cell(row=sum_row_num, column=6, value=tot_trxs_sum)
                c_trxs.font = Font(name="Arial", size=10, bold=True)
                c_trxs.alignment = Alignment(horizontal="center")
                c_trxs.number_format = '#,##0'

                c_qty = ws.cell(row=sum_row_num, column=7, value=tot_qty_sum)
                c_qty.font = Font(name="Arial", size=10, bold=True)
                c_qty.alignment = Alignment(horizontal="center")
                c_qty.number_format = '#,##0'

                c_gross = ws.cell(row=sum_row_num, column=8, value=tot_gross_sum)
                c_gross.font = Font(name="Arial", size=10, bold=True, color="15803D")
                c_gross.alignment = Alignment(horizontal="right")
                c_gross.number_format = '#,##0'

                c_cogs = ws.cell(row=sum_row_num, column=9, value=tot_cogs_sum)
                c_cogs.font = Font(name="Arial", size=10, bold=True)
                c_cogs.alignment = Alignment(horizontal="right")
                c_cogs.number_format = '#,##0'

                c_net = ws.cell(row=sum_row_num, column=10, value=tot_net_sum)
                c_net.font = Font(name="Arial", size=10, bold=True, color="047857")
                c_net.alignment = Alignment(horizontal="right")
                c_net.number_format = '#,##0'

                c_tax = ws.cell(row=sum_row_num, column=11, value=tot_tax_sum)
                c_tax.font = Font(name="Arial", size=10, bold=True)
                c_tax.alignment = Alignment(horizontal="right")
                c_tax.number_format = '#,##0'

                c_margin = ws.cell(row=sum_row_num, column=12, value=tot_margin_sum)
                c_margin.font = Font(name="Arial", size=10, bold=True, color="1E3A8A")
                c_margin.alignment = Alignment(horizontal="right")
                c_margin.number_format = '#,##0'

                avg_margin_pct = (tot_margin_sum / tot_gross_sum * 100.0) if tot_gross_sum > 0 else 0.0
                c_margin_pct = ws.cell(row=sum_row_num, column=13, value=f"{avg_margin_pct:.1f}%")
                c_margin_pct.font = Font(name="Arial", size=10, bold=True)
                c_margin_pct.alignment = Alignment(horizontal="center")

                c_std = ws.cell(row=sum_row_num, column=14, value=round(tot_std_sum, 2))
                c_std.font = Font(name="Arial", size=10, bold=True)
                c_std.alignment = Alignment(horizontal="center")
                c_std.number_format = '#,##0.00'

                c_spd = ws.cell(row=sum_row_num, column=15, value=tot_spd_sum)
                c_spd.font = Font(name="Arial", size=10, bold=True)
                c_spd.alignment = Alignment(horizontal="right")
                c_spd.number_format = '#,##0'

                c_pct = ws.cell(row=sum_row_num, column=16, value="100.00%")
                c_pct.font = Font(name="Arial", size=10, bold=True)
                c_pct.alignment = Alignment(horizontal="center")

                for col_idx in range(1, len(headers) + 1):
                    c = ws.cell(row=sum_row_num, column=col_idx)
                    c.border = thin_border
                    c.fill = PatternFill(start_color="E2E8F0", end_color="E2E8F0", fill_type="solid")

            else:
                # Summary (per Nota)
                headers = [
                    "No", "No. Struk Transaksi", "Tanggal & Jam", "Kasir", "Shift",
                    "Pelanggan", "Total SKU", "Total Qty", "DPP (Rp)", "PPN (Rp)", "Grand Total (Rp)", "Metode Bayar", "Status"
                ]
                last_col_letter = get_column_letter(len(headers))

                # 1. Judul Dokumen
                ws.merge_cells(f"A1:{last_col_letter}1")
                ws["A1"] = "LAPORAN TRANSAKSI PENJUALAN KASIR (PER NOTA) - TOKOKU POS"
                ws["A1"].font = Font(name="Arial", size=14, bold=True, color="1E3A8A")
                ws["A1"].alignment = Alignment(horizontal="center", vertical="center")

                ws.merge_cells(f"A2:{last_col_letter}2")
                ws["A2"] = f"Periode: {sd} s.d {ed}  |  Tanggal Cetak: {now_dt_str} WIB"
                ws["A2"].font = Font(name="Arial", size=10, italic=True, color="475569")
                ws["A2"].alignment = Alignment(horizontal="center", vertical="center")

                ws.append([]) # Row 3
                ws.append(headers) # Row 4

                for col_idx in range(1, len(headers) + 1):
                    cell = ws.cell(row=4, column=col_idx)
                    cell.fill = header_fill
                    cell.font = header_font
                    cell.alignment = Alignment(horizontal="center", vertical="center")
                    cell.border = thin_border

                tot_sales_sum = 0
                tot_qty_sum = 0
                tot_dpp_sum = 0
                tot_tax_sum = 0

                for idx, t in enumerate(export_data, 1):
                    gt = float(t.get("grand_total", 0))
                    q = int(t.get("total_qty", 0))
                    dpp_val = float(t.get("dpp", 0) or 0)
                    tax_val = float(t.get("tax", 0) or 0)
                    tot_sales_sum += gt
                    tot_qty_sum += q
                    tot_dpp_sum += dpp_val
                    tot_tax_sum += tax_val

                    row_vals = [
                        idx,
                        t.get("transaction_no", "-"),
                        t.get("created_at", "-"),
                        t.get("cashier_name", "-"),
                        t.get("shift_number", "-"),
                        t.get("customer_name", "Umum"),
                        t.get("item_count", 0),
                        q,
                        dpp_val,
                        tax_val,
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
                        if col_idx in (1, 3, 5, 7, 8, 12, 13):
                            cell.alignment = Alignment(horizontal="center")
                        elif col_idx in (9, 10, 11):
                            cell.alignment = Alignment(horizontal="right")
                            cell.number_format = '#,##0'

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

                cell_dpp = ws.cell(row=sum_row_num, column=9, value=tot_dpp_sum)
                cell_dpp.font = Font(name="Arial", size=10, bold=True)
                cell_dpp.alignment = Alignment(horizontal="right")
                cell_dpp.number_format = '#,##0'

                cell_tax = ws.cell(row=sum_row_num, column=10, value=tot_tax_sum)
                cell_tax.font = Font(name="Arial", size=10, bold=True)
                cell_tax.alignment = Alignment(horizontal="right")
                cell_tax.number_format = '#,##0'

                cell_sales = ws.cell(row=sum_row_num, column=11, value=tot_sales_sum)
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
        except Exception as ex:
            logger.error(f"Gagal generate Excel laporan penjualan: {ex}", exc_info=True)
            raise ex
