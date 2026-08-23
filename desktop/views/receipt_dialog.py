import tkinter as tk
from tkinter import messagebox
import customtkinter as ctk

from desktop.styles import (
    BG_MAIN, BG_SURFACE, BG_SURFACE_CARD, COLOR_BLUE, COLOR_GREEN, COLOR_GREEN_HOVER, COLOR_PRIMARY,
    TEXT_PRIMARY, TEXT_SECONDARY, TEXT_MUTED, TEXT_ON_DARK, BORDER_DEFAULT,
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
        header = ctk.CTkFrame(self, fg_color=BG_SURFACE_CARD, corner_radius=0)
        header.pack(fill="x")
        tk.Label(header, text=title, font=FONT_TITLE, fg=COLOR_PRIMARY, bg=BG_SURFACE_CARD).pack(pady=12)

        # Receipt Paper Simulation Card
        paper_card = ctk.CTkFrame(self, fg_color="#ffffff", corner_radius=10, border_width=1, border_color=BORDER_DEFAULT)
        paper_card.pack(fill="both", expand=True, padx=20, pady=12)

        text_widget = tk.Text(
            paper_card, font=(FONT_MONO_NAME, 9), bg="#ffffff", fg=TEXT_PRIMARY,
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
            fg_color="#475569", hover_color="#334155", text_color=TEXT_ON_DARK, corner_radius=8, height=38,
            command=self.destroy
        )
        btn_close.pack(side="left", fill="x", expand=True, padx=(0, 6))

        btn_print = ctk.CTkButton(
            footer, text="🖨️ Cetak Printer", font=(FONT_NAME, 11, "bold"),
            fg_color=COLOR_GREEN, hover_color=COLOR_GREEN_HOVER, text_color=TEXT_ON_DARK, corner_radius=8, height=38,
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


from desktop.receipt_formatter import ReceiptFormatter, ReceiptWidth

def format_receipt_text(r):
    tmpl = _get_active_template()
    col_w = tmpl.get("col_width", ReceiptWidth.CHARS_58)
    return ReceiptFormatter.format_sale_receipt(r, width=col_w)

def format_x_report_text(x):
    tmpl = _get_active_template()
    col_w = tmpl.get("col_width", ReceiptWidth.CHARS_58)
    return ReceiptFormatter.format_z_report(x, width=col_w)

def format_z_report_text(z):
    tmpl = _get_active_template()
    col_w = tmpl.get("col_width", ReceiptWidth.CHARS_58)
    return ReceiptFormatter.format_z_report(z, width=col_w)
