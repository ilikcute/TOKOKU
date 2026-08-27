import tkinter as tk
from tkinter import messagebox
import re
from PIL import Image, ImageTk

from desktop.styles import (
    TEXT_PRIMARY, TEXT_SECONDARY, TEXT_MUTED,
    FONT_NAME, FONT_MONO_NAME,
    center_window
)
from desktop.config import client_config
from desktop.utils.barcode_generator import Code128Generator

class ReceiptDialog(tk.Toplevel):
    def __init__(self, parent, title, text_content, width=None, height=None):
        super().__init__(parent)
        self.title(title)

        screen_w = self.winfo_screenwidth()
        screen_h = self.winfo_screenheight()

        # Optimal generous size to fit entire receipt without scrolling
        if width is None or width == 540:
            width = min(620, max(560, screen_w - 80))
        if height is None or height == 680:
            height = min(880, max(740, screen_h - 70))

        self.geometry(f"{width}x{height}")
        self.minsize(480, 560)
        self.resizable(True, True)
        self.configure(bg="#009688")
        self.transient(parent)
        try:
            self.grab_set()
        except Exception:
            pass

        self._barcode_photo = None
        self.text_content = text_content
        self._build_ui(title, text_content)
        center_window(self, width, height, parent)

    def _build_ui(self, title, text_content):
        # 1. HEADER (DEEP TEAL WITH BADGE)
        header = tk.Frame(self, bg="#004d40", height=60, padx=20, pady=8)
        header.pack(fill="x", side="top")

        lbl_badge = tk.Label(
            header, text="🧾", font=(FONT_NAME, 18),
            bg="#00b4d8", fg="#004d40", width=2, height=1, relief="solid", bd=1
        )
        lbl_badge.pack(side="left", padx=(0, 14))

        title_box = tk.Frame(header, bg="#004d40")
        title_box.pack(side="left", fill="y")

        tk.Label(
            title_box, text=title[:35],
            font=(FONT_NAME, 14, "bold"), fg="#38bdf8", bg="#004d40"
        ).pack(anchor="w")

        tk.Label(
            title_box, text="Pratinjau Dokumen / Struk Cetak Transaksi",
            font=(FONT_NAME, 9), fg="#94a3b8", bg="#004d40"
        ).pack(anchor="w")

        # 2. MAIN CARD CONTAINER (WHITE CARD ON TEAL BACKGROUND)
        paper_card = tk.Frame(self, bg="#ffffff", padx=12, pady=10, relief="solid", bd=1)
        paper_card.pack(fill="both", expand=True, padx=14, pady=(8, 6))

        text_widget = tk.Text(
            paper_card, font=(FONT_MONO_NAME, 9), bg="#f8fafc", fg="#0f172a",
            wrap="none", relief="solid", bd=1, padx=12, pady=10
        )
        scroll_y = tk.Scrollbar(paper_card, orient="vertical", command=text_widget.yview)
        scroll_x = tk.Scrollbar(paper_card, orient="horizontal", command=text_widget.xview)
        text_widget.configure(yscrollcommand=scroll_y.set, xscrollcommand=scroll_x.set)

        # Mousewheel scroll support
        def _on_mousewheel(event):
            text_widget.yview_scroll(int(-1 * (event.delta / 120)), "units")
        text_widget.bind("<MouseWheel>", _on_mousewheel)

        scroll_x.pack(side="bottom", fill="x")
        text_widget.pack(side="left", fill="both", expand=True)
        scroll_y.pack(side="right", fill="y")

        text_widget.tag_configure("center", justify="center")
        text_widget.insert("1.0", text_content)

        # Detect transaction number for barcode generation
        trx_match = re.search(r"(?:No\.?\s*(?:Trx|Nota|Struk)\s*[:=]\s*|\*)([A-Za-z0-9\-]+)(?:\*|$)", text_content, re.IGNORECASE)
        if trx_match:
            trx_code = trx_match.group(1).strip()
            if len(trx_code) >= 4:
                try:
                    barcode_pil = Code128Generator.generate_image(
                        trx_code, module_width=1, height=42, show_text=True, bg_color="#f8fafc"
                    )
                    self._barcode_photo = ImageTk.PhotoImage(barcode_pil)
                    text_widget.insert("end", "\n\n", "center")
                    text_widget.image_create("end", image=self._barcode_photo)
                    text_widget.insert("end", "\n", "center")
                except Exception:
                    pass

        text_widget.configure(state="disabled")

        # 3. BOTTOM ACTION BUTTONS
        bottom_bar = tk.Frame(self, bg="#009688", padx=16, pady=8)
        bottom_bar.pack(fill="x", side="bottom")

        btn_close = tk.Button(
            bottom_bar, text="Tutup [Esc]", font=(FONT_NAME, 10, "bold"),
            bg="#64748b", fg="#ffffff", activebackground="#475569", activeforeground="#ffffff",
            relief="flat", cursor="hand2", padx=16, pady=5, command=self.destroy
        )
        btn_close.pack(side="left")

        btn_print = tk.Button(
            bottom_bar, text="🖨️ Cetak ke Printer", font=(FONT_NAME, 10, "bold"),
            bg="#059669", fg="#ffffff", activebackground="#047857", activeforeground="#ffffff",
            relief="flat", cursor="hand2", padx=18, pady=5, command=self._do_print
        )
        btn_print.pack(side="right")

        self.bind("<Escape>", lambda e: self.destroy())

    def _do_print(self):
        from desktop.thermal_printer import print_receipt_silent
        target_p = client_config.get("printer_name")
        success, msg = print_receipt_silent(
            self.text_content,
            printer_name=target_p,
            open_drawer=True,
            auto_cut=True
        )
        if success:
            messagebox.showinfo(
                "Cetak Berhasil",
                f"Perintah cetak struk telah berhasil dikirim ke printer kasir thermal!\n\n"
                f"• Status: {msg}\n"
                f"• Printer Tujuan: {target_p or 'Default Windows Printer'}",
                parent=self
            )
            self.destroy()
        else:
            messagebox.showerror(
                "Gagal Cetak",
                f"Gagal mencetak struk ke printer:\n{msg}",
                parent=self
            )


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


from desktop.receipt_formatter import ReceiptFormatter, ReceiptWidth

def format_receipt_text(r):
    tmpl = _get_active_template()
    col_w = tmpl.get("col_width", ReceiptWidth.CHARS_58)
    return ReceiptFormatter.format_sale_receipt(r, width=col_w, template=tmpl)

def format_x_report_text(x):
    tmpl = _get_active_template()
    col_w = tmpl.get("col_width", ReceiptWidth.CHARS_58)
    return ReceiptFormatter.format_z_report(x, width=col_w)

def format_z_report_text(z):
    tmpl = _get_active_template()
    col_w = tmpl.get("col_width", ReceiptWidth.CHARS_58)
    return ReceiptFormatter.format_z_report(z, width=col_w)

def format_eom_report_text(eom):
    from desktop.styles import format_rupiah
    tmpl = _get_active_template()
    col_w = tmpl.get("col_width", ReceiptWidth.CHARS_58)
    sep = "=" * col_w
    sep_sub = "-" * col_w
    lines = []
    lines.append(sep)
    lines.append("LAPORAN TUTUP BULAN (EOM)".center(col_w))
    lines.append(f"PERIODE: {eom.get('period', '-')}".center(col_w))
    lines.append(sep)
    lines.append(f"No Closing: {eom.get('closing_no', '-')}")
    lines.append(f"Toko      : {eom.get('store_name', '-')}")
    lines.append(f"Diproses  : {eom.get('closed_by', '-')}")
    lines.append(f"Waktu     : {eom.get('created_at', '-')[:19]}")
    lines.append(sep_sub)
    lines.append(f"Hari Aktif : {eom.get('total_days_operated', 0)} Hari")
    lines.append(f"Total Shift: {eom.get('total_shifts_processed', eom.get('total_shifts', 0))} Shift")
    lines.append(f"Total Trx  : {eom.get('total_transactions', 0)} Transaksi")
    lines.append(sep_sub)
    lines.append("RINGKASAN PENJUALAN:")
    lines.append(f"• Tunai   : {format_rupiah(eom.get('total_cash', 0))}")
    lines.append(f"• QRIS    : {format_rupiah(eom.get('total_qris', 0))}")
    lines.append(f"• Debit   : {format_rupiah(eom.get('total_debit', 0))}")
    lines.append(f"• Kredit  : {format_rupiah(eom.get('total_credit', 0))}")
    lines.append(f"• Selisih : {format_rupiah(eom.get('total_discrepancy', 0))}")
    lines.append(sep_sub)
    lines.append(f"GRAND OMSET: {format_rupiah(eom.get('grand_total_sales', 0))}")
    lines.append(sep_sub)
    lines.append("VALUASI PERSEDIAAN AKHIR:")
    lines.append(f"• Total SKU: {eom.get('total_inventory_items', 0)} Item")
    lines.append(f"• Nilai Aset: {format_rupiah(eom.get('total_inventory_cost_value', 0))}")
    lines.append(sep)
    lines.append("STATUS: DATA DIKUNCI PERMANEN".center(col_w))
    lines.append(sep)
    return "\n".join(lines)

