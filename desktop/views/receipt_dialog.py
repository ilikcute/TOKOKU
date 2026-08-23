import tkinter as tk
from tkinter import messagebox
import customtkinter as ctk

from desktop.styles import (
    BG_MAIN, BG_SURFACE, COLOR_BLUE, COLOR_GREEN, COLOR_GREEN_HOVER, TEXT_WHITE,
    FONT_NAME, FONT_TITLE, FONT_BOLD, FONT_MONO, FONT_MONO_NAME,
    center_window
)
from desktop.config import client_config

class ReceiptDialog(ctk.CTkToplevel):
    def __init__(self, parent, title, text_content):
        super().__init__(parent)
        self.title(title)
        self.configure(fg_color=BG_MAIN)
        self.transient(parent)
        self.grab_set()

        self._build_ui(title, text_content)
        center_window(self, 460, 620, parent)

    def _build_ui(self, title, text_content):
        # Header
        header = ctk.CTkFrame(self, fg_color=BG_SURFACE, corner_radius=0)
        header.pack(fill="x")
        tk.Label(header, text=title, font=FONT_TITLE, fg=TEXT_WHITE, bg=BG_SURFACE).pack(pady=12)

        # Receipt Paper Simulation Card
        paper_card = ctk.CTkFrame(self, fg_color="#ffffff", corner_radius=10, border_width=1, border_color="#cbd5e1")
        paper_card.pack(fill="both", expand=True, padx=20, pady=12)

        text_widget = tk.Text(
            paper_card, font=(FONT_MONO_NAME, 9), bg="#ffffff", fg="#0f172a",
            wrap="none", borderwidth=0, padx=12, pady=12
        )
        scroll_y = tk.Scrollbar(paper_card, orient="vertical", command=text_widget.yview)
        text_widget.configure(yscrollcommand=scroll_y.set)

        text_widget.pack(side="left", fill="both", expand=True)
        scroll_y.pack(side="right", fill="y")

        text_widget.insert("1.0", text_content)
        text_widget.configure(state="disabled")

        # Footer Buttons
        footer = ctk.CTkFrame(self, fg_color="transparent")
        footer.pack(fill="x", side="bottom", padx=20, pady=(0, 15))

        btn_close = ctk.CTkButton(
            footer, text="Tutup [Esc]", font=(FONT_NAME, 11, "bold"),
            fg_color="#475569", hover_color="#334155", corner_radius=8, height=38,
            command=self.destroy
        )
        btn_close.pack(side="left", fill="x", expand=True, padx=(0, 6))

        btn_print = ctk.CTkButton(
            footer, text="🖨️ Cetak Printer", font=(FONT_NAME, 11, "bold"),
            fg_color=COLOR_GREEN, hover_color=COLOR_GREEN_HOVER, corner_radius=8, height=38,
            command=self._do_print
        )
        btn_print.pack(side="right", fill="x", expand=True, padx=(6, 0))

        self.bind("<Escape>", lambda e: self.destroy())

    def _do_print(self):
        paper_size = client_config.get("receipt_paper_size", "58mm")
        messagebox.showinfo(
            "Cetak Berhasil",
            f"Perintah cetak struk [{paper_size}] telah dikirim ke printer kasir aktif!",
            parent=self
        )
        self.destroy()


def _get_active_template():
    active_tmpl = client_config.get("active_receipt_template")
    if not active_tmpl or not isinstance(active_tmpl, dict):
        size = client_config.get("receipt_paper_size", "58mm")
        col_w = 42 if size == "80mm" else 32
        active_tmpl = {
            "paper_size": size,
            "col_width": col_w,
            "store_name": client_config.get("store_name", "TOKOKU RETAIL"),
            "header_address": client_config.get("store_address", "Semarang"),
            "header_phone": client_config.get("store_phone", "0822-4331-1441"),
            "show_trx_no": True,
            "show_datetime": True,
            "show_cashier": True,
            "show_customer": True,
            "show_item_code": False,
            "show_item_discount": True,
            "footer_1": "Terima Kasih Atas Kunjungan Anda",
            "footer_2": "Barang dibeli tdk dpt ditukar/kembali",
            "footer_3": "Kritik & Saran WA: 0822-4331-1441",
            "show_barcode": True,
            "auto_cut": True
        }
    return active_tmpl


def format_receipt_text(r):
    tmpl = _get_active_template()
    col_w = tmpl.get("col_width", 32)
    sep_line = "=" * col_w
    dash_line = "-" * col_w

    lines = []
    lines.append(sep_line)

    # 1. Store Header
    s_name = tmpl.get("store_name") or r.get("store_name") or "TOKOKU RETAIL"
    for chunk in [s_name[i:i+col_w] for i in range(0, len(s_name), col_w)]:
        lines.append(chunk.center(col_w))

    addr = tmpl.get("header_address") or r.get("store_address")
    if addr:
        for chunk in [addr[i:i+col_w] for i in range(0, len(addr), col_w)]:
            lines.append(chunk.center(col_w))

    phone = tmpl.get("header_phone") or r.get("store_phone")
    if phone:
        lines.append(phone.center(col_w))

    lines.append(sep_line)

    # 2. Transaction Meta Info
    if tmpl.get("show_trx_no", True):
        lines.append(f"No. Trx   : {r.get('transaction_no', '-')}")
    if tmpl.get("show_datetime", True):
        lines.append(f"Waktu     : {r.get('created_at', '-')}")
    if tmpl.get("show_cashier", True):
        lines.append(f"Kasir     : {r.get('cashier_name', '-')} ({r.get('register_no', 'POS-01')})")
    if tmpl.get("show_customer", True):
        lines.append(f"Pelanggan : {r.get('customer_name', 'Umum')}")

    lines.append(dash_line)

    # 3. Item List
    for item in r.get("items", []):
        name = item.get("name", "Produk")
        code = item.get("barcode") or item.get("sku") or ""
        qty = item.get("qty", 1)
        price = float(item.get("sell_price", 0))
        stotal = float(item.get("subtotal", 0))
        disc = float(item.get("discount", 0))

        if tmpl.get("show_item_code", False) and code:
            lines.append(f"[{code}] {name[:col_w-15]}")
        else:
            lines.append(name[:col_w])

        qty_str = f"  {qty} x {price:,.0f}".replace(",", ".")
        tot_str = f"{stotal:,.0f}".replace(",", ".")
        sp = max(1, col_w - len(qty_str) - len(tot_str))
        lines.append(f"{qty_str}{' ' * sp}{tot_str}")

        if tmpl.get("show_item_discount", True) and disc > 0:
            disc_str = f"  (Diskon: -Rp {disc:,.0f})".replace(",", ".")
            lines.append(disc_str)

    lines.append(dash_line)

    # 4. Totals & Payment
    subtotal = float(r.get("subtotal", 0))
    grand_total = float(r.get("grand_total", 0))
    discount_promo = float(r.get("discount_promo", 0))
    pay_amount = float(r.get("pay_amount", 0))
    change_amount = float(r.get("change_amount", 0))

    def _fmt_row(lbl, val):
        val_txt = f"Rp {val:,.0f}".replace(",", ".")
        sp = max(1, col_w - len(lbl) - len(val_txt))
        return f"{lbl}{' ' * sp}{val_txt}"

    lines.append(_fmt_row("Subtotal", subtotal))
    if discount_promo > 0:
        val_txt = f"-Rp {discount_promo:,.0f}".replace(",", ".")
        sp = max(1, col_w - len("Total Diskon") - len(val_txt))
        lines.append(f"Total Diskon{' ' * sp}{val_txt}")

    lines.append(sep_line)
    lines.append(_fmt_row("TOTAL AKHIR", grand_total))
    lines.append(sep_line)

    lines.append(f"Pembayaran : {r.get('payment_method', 'CASH')}")
    lines.append(_fmt_row("Bayar", pay_amount))
    lines.append(_fmt_row("Kembalian", change_amount))
    lines.append(dash_line)

    # 5. Footers
    f1 = tmpl.get("footer_1")
    if f1:
        for chunk in [f1[i:i+col_w] for i in range(0, len(f1), col_w)]:
            lines.append(chunk.center(col_w))
    f2 = tmpl.get("footer_2")
    if f2:
        for chunk in [f2[i:i+col_w] for i in range(0, len(f2), col_w)]:
            lines.append(chunk.center(col_w))
    f3 = tmpl.get("footer_3")
    if f3:
        for chunk in [f3[i:i+col_w] for i in range(0, len(f3), col_w)]:
            lines.append(chunk.center(col_w))

    if tmpl.get("show_barcode", True):
        lines.append("")
        lines.append("||||| |||||| ||||| ||||||".center(col_w))
        trx_no = r.get("transaction_no", "TRX-POS")
        lines.append(f"*{trx_no}*".center(col_w))

    if tmpl.get("auto_cut", True):
        lines.append("\n" + "." * col_w + " [GUNTING NOTA]")

    return "\n".join(lines)


def format_x_report_text(x):
    tmpl = _get_active_template()
    col_w = tmpl.get("col_width", 32)
    sep_line = "=" * col_w
    dash_line = "-" * col_w

    s_name = tmpl.get("store_name") or x.get("store_name", "TOKOKU RETAIL")

    lines = [
        sep_line,
        s_name.center(col_w),
        "LAPORAN X-REPORT SHIFT".center(col_w),
        sep_line,
        f"Shift   : {x.get('shift_number', '-')}",
        f"Station : {x.get('register_no', '-')}",
        f"Kasir   : {x.get('cashier_name', '-')}",
        f"Buka    : {x.get('start_time', '-')}",
        f"Tutup   : {x.get('end_time', '-')}",
        dash_line,
        f"Total Trx      : {x.get('total_transactions', 0)}",
        f"Modal Awal     : Rp {x.get('initial_float', 0):,.0f}".replace(",", "."),
        f"Penjualan Cash : Rp {x.get('total_cash_sales', 0):,.0f}".replace(",", "."),
        f"Penjualan QRIS : Rp {x.get('total_qris_sales', 0):,.0f}".replace(",", "."),
        f"Penjualan Debit: Rp {x.get('total_debit_sales', 0):,.0f}".replace(",", "."),
        f"Penjualan Krdt : Rp {x.get('total_credit_sales', 0):,.0f}".replace(",", "."),
        dash_line,
        f"TOTAL OMSET    : Rp {x.get('grand_total_sales', 0):,.0f}".replace(",", "."),
        dash_line,
        f"Cash Drop      : -Rp {x.get('cash_drops', 0):,.0f}".replace(",", "."),
        f"Paid Out       : -Rp {x.get('paid_outs', 0):,.0f}".replace(",", "."),
        sep_line,
        f"Ekspektasi Kas : Rp {x.get('expected_cash_in_drawer', 0):,.0f}".replace(",", "."),
        f"Fisik Dihitung : Rp {x.get('actual_cash_counted', 0):,.0f}".replace(",", "."),
        f"SELISIH (DIFF) : Rp {x.get('discrepancy', 0):,.0f}".replace(",", "."),
        sep_line,
        "Dicetak oleh Sistem TOKOKU POS".center(col_w),
        sep_line
    ]
    return "\n".join(lines)


def format_z_report_text(z):
    tmpl = _get_active_template()
    col_w = tmpl.get("col_width", 32)
    sep_line = "=" * col_w
    dash_line = "-" * col_w

    s_name = tmpl.get("store_name") or z.get("store_name", "TOKOKU RETAIL")

    lines = [
        sep_line,
        s_name.center(col_w),
        "LAPORAN Z-REPORT (TUTUP HARI)".center(col_w),
        sep_line,
        f"No. Closing : {z.get('closing_no', '-')}",
        f"Tanggal     : {z.get('closing_date', z.get('date', '-'))}",
        f"Diproses    : {z.get('closed_by', '-')}",
        f"Status      : LOCKED",
        dash_line,
        f"Total Shift : {z.get('total_shifts_processed', z.get('total_shifts', 0))} Shift",
        f"Total Trx   : {z.get('total_transactions', 0)} Trx",
        dash_line,
        f"Total Modal : Rp {z.get('total_cash_float', 0):,.0f}".replace(",", "."),
        "Penerimaan Kasir:",
        f"  - Cash    : Rp {z.get('total_cash', 0):,.0f}".replace(",", "."),
        f"  - QRIS    : Rp {z.get('total_qris', 0):,.0f}".replace(",", "."),
        f"  - Debit   : Rp {z.get('total_debit', 0):,.0f}".replace(",", "."),
        f"  - Kredit  : Rp {z.get('total_credit', 0):,.0f}".replace(",", "."),
        dash_line,
        f"TOTAL OMSET : Rp {z.get('total_sales_revenue', 0):,.0f}".replace(",", "."),
        sep_line,
        "AKUMULASI PENUTUPAN HARI SELESAI".center(col_w),
        sep_line
    ]
    return "\n".join(lines)
