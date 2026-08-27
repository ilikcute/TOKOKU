import tkinter as tk
from tkinter import ttk, messagebox
import json
from PIL import Image, ImageTk

from desktop.styles import (
    BG_MAIN_CANVAS, BG_SIDEBAR_TEAL, BG_SIDEBAR_HOVER, BG_SIDEBAR_ACTIVE,
    BG_HEADER_WHITE, TEXT_DARK, TEXT_WHITE, TEXT_MUTED,
    COLOR_BLUE, COLOR_GREEN, COLOR_YELLOW, COLOR_RED,
    FONT_NAME, FONT_MONO_NAME, FONT_TITLE, FONT_SUBTITLE, FONT_BOLD, FONT_REGULAR, FONT_SMALL, FONT_MONO,
    center_window
)
from desktop.config import client_config, save_client_config
from desktop.locale_id import get_now_wib, format_date_id, format_rupiah
from desktop.utils.barcode_generator import Code128Generator

# Default Template Settings
DEFAULT_RECEIPT_TEMPLATES = {
    "58mm": {
        "name": "Template Standar 58mm",
        "paper_size": "58mm",
        "col_width": 32,
        "store_name": "TOKOKU MINIMARKET",
        "header_address": "Griya Beringin Asri E/12, Semarang",
        "header_phone": "Telp/WA: 0822-4331-1441",
        "show_trx_no": True,
        "show_datetime": True,
        "show_cashier": True,
        "show_customer": True,
        "large_header": False,
        "show_item_code": False,
        "show_item_discount": True,
        "footer_1": "Terima Kasih Atas Kunjungan Anda",
        "footer_2": "Barang dibeli tdk dpt ditukar/kembali",
        "footer_3": "Kritik & Saran WA: 0822-4331-1441",
        "show_barcode": True,
        "auto_cut": True,
        "left_margin": 0
    },
    "80mm": {
        "name": "Template Standar 80mm (Lebar Penuh)",
        "paper_size": "80mm",
        "col_width": 48,
        "store_name": "EMS SOFT",
        "header_address": "Jl. Pemuda No. 88, Semarang - Jawa Tengah",
        "header_phone": "Customer Care / WA: 0822-4331-1441",
        "show_trx_no": True,
        "show_datetime": True,
        "show_cashier": True,
        "show_customer": True,
        "large_header": True,
        "show_item_code": True,
        "show_item_discount": True,
        "footer_1": "TERIMA KASIH ATAS KUNJUNGAN ANDA",
        "footer_2": "Barang yang sudah dibeli tidak dapat ditukar/dikembalikan",
        "footer_3": "Follow IG: @tokoku.id • Layanan Pelanggan: 0822-4331-1441",
        "show_barcode": True,
        "auto_cut": True,
        "left_margin": 0
    },
    "80mm_compact": {
        "name": "Template 80mm (Kompak Center)",
        "paper_size": "80mm",
        "col_width": 42,
        "store_name": "EMS SOFT",
        "header_address": "Jl. Pemuda No. 88, Semarang - Jawa Tengah",
        "header_phone": "Customer Care / WA: 0822-4331-1441",
        "show_trx_no": True,
        "show_datetime": True,
        "show_cashier": True,
        "show_customer": True,
        "large_header": False,
        "show_item_code": True,
        "show_item_discount": True,
        "footer_1": "TERIMA KASIH ATAS KUNJUNGAN ANDA",
        "footer_2": "Barang yang sudah dibeli tidak dapat ditukar/dikembalikan",
        "footer_3": "Follow IG: @tokoku.id • Layanan Pelanggan: 0822-4331-1441",
        "show_barcode": True,
        "auto_cut": True,
        "left_margin": 6
    }
}

class ReceiptTemplateDialog(tk.Toplevel):
    """
    Dialog CRUD Template & Tampilan Nota Kasir Thermal (58mm & 80mm)
    Desain Modern, Rapi, & Bebas Terpotong (Fixed Bottom Bar Layout)
    """
    def __init__(self, parent, on_saved=None):
        super().__init__(parent)
        self.on_saved = on_saved

        self.title("Pengaturan & Template Tampilan Nota Kasir")
        self.geometry("1020x680")
        self.minsize(960, 620)
        self.resizable(False, False)
        self.configure(bg="#009688")
        self.transient(parent)
        self.grab_set()

        # Load active config or default
        self.saved_templates = client_config.get("receipt_templates", DEFAULT_RECEIPT_TEMPLATES)
        active_size = client_config.get("receipt_paper_size", "58mm")
        self.current_template = client_config.get("active_receipt_template", self.saved_templates.get(active_size, DEFAULT_RECEIPT_TEMPLATES["58mm"]))

        self._build_ui()
        self._load_template_into_form(self.current_template)

        center_window(self, 1020, 680, parent)

    def _build_ui(self):
        # =====================================================================
        # 1. HEADER (TOP PINNED)
        # =====================================================================
        header = tk.Frame(self, bg="#004d40", height=65, padx=20, pady=10)
        header.pack(fill="x", side="top")

        lbl_icon = tk.Label(
            header, text="🧾", font=(FONT_NAME, 18),
            bg="#00b4d8", fg="#004d40", width=2, height=1, relief="solid", bd=1
        )
        lbl_icon.pack(side="left", padx=(0, 14))

        title_box = tk.Frame(header, bg="#004d40")
        title_box.pack(side="left", fill="y")

        tk.Label(
            title_box, text="Pengaturan & Desain Tampilan Nota Kasir",
            font=(FONT_NAME, 15, "bold"), fg="#38bdf8", bg="#004d40"
        ).pack(anchor="w")

        tk.Label(
            title_box, text="Kustomisasi Format Struk Printer Thermal POS (Ukuran Kertas 58mm & 80mm)",
            font=(FONT_NAME, 9), fg="#94a3b8", bg="#004d40"
        ).pack(anchor="w")

        # =====================================================================
        # 2. BOTTOM ACTION TOOLBAR (BOTTOM PINNED BEFORE BODY)
        # =====================================================================
        bottom_bar = tk.Frame(self, bg="#004d40", padx=20, pady=12)
        bottom_bar.pack(fill="x", side="bottom")

        btn_cancel = tk.Button(
            bottom_bar, text="Tutup", font=(FONT_NAME, 10, "bold"),
            bg="#64748b", fg="#ffffff", activebackground="#475569", activeforeground="#ffffff",
            relief="flat", cursor="hand2", padx=18, pady=6, command=self.destroy
        )
        btn_cancel.pack(side="right")

        btn_save = tk.Button(
            bottom_bar, text="💾 Simpan Pengaturan Nota", font=(FONT_NAME, 10, "bold"),
            bg="#059669", fg="#ffffff", activebackground="#047857", activeforeground="#ffffff",
            relief="flat", cursor="hand2", padx=18, pady=6, command=self._do_save
        )
        btn_save.pack(side="right", padx=(0, 10))

        btn_test_print = tk.Button(
            bottom_bar, text="🖨️ Tes Cetak ke Printer", font=(FONT_NAME, 10, "bold"),
            bg="#0284c7", fg="#ffffff", activebackground="#0369a1", activeforeground="#ffffff",
            relief="flat", cursor="hand2", padx=18, pady=6, command=self._do_test_print
        )
        btn_test_print.pack(side="right", padx=(0, 10))

        # =====================================================================
        # 3. MAIN SPLIT BODY (FILLS REMAINING SPACE)
        # =====================================================================
        body = tk.Frame(self, bg="#009688", padx=16, pady=8)
        body.pack(fill="both", expand=True, pady=(0, 4))

        # --- LEFT SIDE: CONFIGURATION CARD ---
        left_card = tk.Frame(body, bg="#ffffff", padx=16, pady=12, relief="solid", bd=1)
        left_card.pack(side="left", fill="both", expand=True, padx=(0, 8))

        # Canvas & Scrollbar for left form
        form_canvas = tk.Canvas(left_card, bg="#ffffff", highlightthickness=0)
        form_scrollbar = ttk.Scrollbar(left_card, orient="vertical", command=form_canvas.yview)
        form_content = tk.Frame(form_canvas, bg="#ffffff")

        form_content.bind(
            "<Configure>",
            lambda e: form_canvas.configure(scrollregion=form_canvas.bbox("all"))
        )
        form_window = form_canvas.create_window((0, 0), window=form_content, anchor="nw")

        def _on_c_config(event):
            form_canvas.itemconfig(form_window, width=event.width)

        form_canvas.bind("<Configure>", _on_c_config)
        form_canvas.configure(yscrollcommand=form_scrollbar.set)

        form_canvas.pack(side="left", fill="both", expand=True)
        form_scrollbar.pack(side="right", fill="y")

        # Top Control: Ukuran Kertas & Format Kolom
        grp_paper = tk.LabelFrame(
            form_content, text=" 🖨️ Pilihan Format Kertas & Tata Letak ", font=(FONT_NAME, 9, "bold"),
            fg="#004d40", bg="#ffffff", padx=12, pady=10
        )
        grp_paper.pack(fill="x", pady=(0, 10))
        grp_paper.columnconfigure(1, weight=1)

        tk.Label(grp_paper, text="Format Kertas:", font=(FONT_NAME, 9, "bold"), fg="#0f172a", bg="#ffffff").grid(row=0, column=0, sticky="w", pady=4)
        self.cb_paper_size = ttk.Combobox(
            grp_paper, state="readonly", font=(FONT_NAME, 9)
        )
        self.cb_paper_size["values"] = [
            "80mm (Lebar Penuh 48 Kolom - Rekomendasi EPSON TM-T82)",
            "80mm (Kompak 42 Kolom - Presisi Tengah)",
            "58mm / 57mm (Lebar 32 Kolom - Mini Thermal / Bluetooth)"
        ]
        self.cb_paper_size.grid(row=0, column=1, sticky="ew", padx=8, pady=4, ipady=2)
        self.cb_paper_size.bind("<<ComboboxSelected>>", self._on_paper_size_changed)

        # Margin Kiri (Spasi) & Tombol Quick Alignment
        tk.Label(grp_paper, text="Spasi Margin Kiri:", font=(FONT_NAME, 9, "bold"), fg="#0f172a", bg="#ffffff").grid(row=1, column=0, sticky="w", pady=4)
        margin_box = tk.Frame(grp_paper, bg="#ffffff")
        margin_box.grid(row=1, column=1, sticky="w", padx=8, pady=4)

        self.var_left_margin = tk.IntVar(value=0)
        self.spn_left_margin = ttk.Spinbox(
            margin_box, from_=0, to=20, width=4, textvariable=self.var_left_margin, command=self._update_preview
        )
        self.spn_left_margin.pack(side="left", padx=(0, 6))
        self.spn_left_margin.bind("<KeyRelease>", lambda e: self._update_preview())

        tk.Label(margin_box, text="spasi", font=(FONT_NAME, 8), fg="#64748b", bg="#ffffff").pack(side="left", padx=(0, 10))

        btn_center = tk.Button(
            margin_box, text="🎯 Presisi Tengah", font=(FONT_NAME, 8, "bold"),
            bg="#f1f5f9", fg="#0369a1", activebackground="#e0f2fe", relief="solid", bd=1,
            padx=8, pady=1, cursor="hand2", command=self._auto_center_margin
        )
        btn_center.pack(side="left", padx=(0, 6))

        btn_full = tk.Button(
            margin_box, text="↔️ Lebar Penuh 80mm", font=(FONT_NAME, 8, "bold"),
            bg="#f1f5f9", fg="#059669", activebackground="#d1fae5", relief="solid", bd=1,
            padx=8, pady=1, cursor="hand2", command=self._set_full_width_80mm
        )
        btn_full.pack(side="left")

        # Section 1: Header Nota
        grp_header = tk.LabelFrame(
            form_content, text=" 🏢 Header & Identitas Toko ", font=(FONT_NAME, 9, "bold"),
            fg="#004d40", bg="#ffffff", padx=12, pady=10
        )
        grp_header.pack(fill="x", pady=6)
        grp_header.columnconfigure(1, weight=1)

        tk.Label(grp_header, text="Nama Toko (Baris 1):", font=(FONT_NAME, 9), fg="#334155", bg="#ffffff").grid(row=0, column=0, sticky="w", pady=3)
        self.ent_store_name = tk.Entry(grp_header, font=(FONT_NAME, 9, "bold"), bg="#f8fafc", relief="solid", bd=1)
        self.ent_store_name.grid(row=0, column=1, sticky="ew", padx=6, pady=3, ipady=3)
        self.ent_store_name.bind("<KeyRelease>", lambda e: self._update_preview())

        tk.Label(grp_header, text="Alamat (Baris 2):", font=(FONT_NAME, 9), fg="#334155", bg="#ffffff").grid(row=1, column=0, sticky="w", pady=3)
        self.ent_address = tk.Entry(grp_header, font=(FONT_NAME, 9), bg="#f8fafc", relief="solid", bd=1)
        self.ent_address.grid(row=1, column=1, sticky="ew", padx=6, pady=3, ipady=3)
        self.ent_address.bind("<KeyRelease>", lambda e: self._update_preview())

        tk.Label(grp_header, text="No. Telp/WA (Baris 3):", font=(FONT_NAME, 9), fg="#334155", bg="#ffffff").grid(row=2, column=0, sticky="w", pady=3)
        self.ent_phone = tk.Entry(grp_header, font=(FONT_NAME, 9), bg="#f8fafc", relief="solid", bd=1)
        self.ent_phone.grid(row=2, column=1, sticky="ew", padx=6, pady=3, ipady=3)
        self.ent_phone.bind("<KeyRelease>", lambda e: self._update_preview())

        # Checkboxes Header
        self.var_trx_no = tk.BooleanVar(value=True)
        self.var_datetime = tk.BooleanVar(value=True)
        self.var_cashier = tk.BooleanVar(value=True)
        self.var_customer = tk.BooleanVar(value=True)
        self.var_large_header = tk.BooleanVar(value=True)

        chk_f = tk.Frame(grp_header, bg="#ffffff")
        chk_f.grid(row=3, column=0, columnspan=2, sticky="w", pady=(6, 0))

        tk.Checkbutton(chk_f, text="No. Struk", variable=self.var_trx_no, font=(FONT_NAME, 8), bg="#ffffff", command=self._update_preview).pack(side="left", padx=(0, 6))
        tk.Checkbutton(chk_f, text="Waktu Trx", variable=self.var_datetime, font=(FONT_NAME, 8), bg="#ffffff", command=self._update_preview).pack(side="left", padx=(0, 6))
        tk.Checkbutton(chk_f, text="Nama Kasir", variable=self.var_cashier, font=(FONT_NAME, 8), bg="#ffffff", command=self._update_preview).pack(side="left", padx=(0, 6))
        tk.Checkbutton(chk_f, text="Nama Pelanggan", variable=self.var_customer, font=(FONT_NAME, 8), bg="#ffffff", command=self._update_preview).pack(side="left", padx=(0, 6))
        tk.Checkbutton(chk_f, text="Nama Toko Diperbesar (Spaced)", variable=self.var_large_header, font=(FONT_NAME, 8, "bold"), fg="#004d40", bg="#ffffff", command=self._update_preview).pack(side="left")

        # Section 2: Format Item Belanja
        grp_item = tk.LabelFrame(
            form_content, text=" 🛒 Format Detail Item Belanja ", font=(FONT_NAME, 9, "bold"),
            fg="#004d40", bg="#ffffff", padx=12, pady=10
        )
        grp_item.pack(fill="x", pady=6)

        self.var_item_code = tk.BooleanVar(value=False)
        self.var_item_discount = tk.BooleanVar(value=True)

        tk.Checkbutton(grp_item, text="Tampilkan Barcode / Kode PLU Barang", variable=self.var_item_code, font=(FONT_NAME, 8), bg="#ffffff", command=self._update_preview).pack(anchor="w", pady=2)
        tk.Checkbutton(grp_item, text="Tampilkan Rincian Diskon Promosi per Item", variable=self.var_item_discount, font=(FONT_NAME, 8), bg="#ffffff", command=self._update_preview).pack(anchor="w", pady=2)

        # Section 3: Footer & Pesan Struk
        grp_footer = tk.LabelFrame(
            form_content, text=" 🧾 Footer & Pesan Penutup Struk ", font=(FONT_NAME, 9, "bold"),
            fg="#004d40", bg="#ffffff", padx=12, pady=10
        )
        grp_footer.pack(fill="x", pady=6)
        grp_footer.columnconfigure(1, weight=1)

        tk.Label(grp_footer, text="Pesan Baris 1:", font=(FONT_NAME, 9), fg="#334155", bg="#ffffff").grid(row=0, column=0, sticky="w", pady=3)
        self.ent_footer_1 = tk.Entry(grp_footer, font=(FONT_NAME, 9), bg="#f8fafc", relief="solid", bd=1)
        self.ent_footer_1.grid(row=0, column=1, sticky="ew", padx=6, pady=3, ipady=3)
        self.ent_footer_1.bind("<KeyRelease>", lambda e: self._update_preview())

        tk.Label(grp_footer, text="Pesan Baris 2:", font=(FONT_NAME, 9), fg="#334155", bg="#ffffff").grid(row=1, column=0, sticky="w", pady=3)
        self.ent_footer_2 = tk.Entry(grp_footer, font=(FONT_NAME, 9), bg="#f8fafc", relief="solid", bd=1)
        self.ent_footer_2.grid(row=1, column=1, sticky="ew", padx=6, pady=3, ipady=3)
        self.ent_footer_2.bind("<KeyRelease>", lambda e: self._update_preview())

        tk.Label(grp_footer, text="Pesan Baris 3:", font=(FONT_NAME, 9), fg="#334155", bg="#ffffff").grid(row=2, column=0, sticky="w", pady=3)
        self.ent_footer_3 = tk.Entry(grp_footer, font=(FONT_NAME, 9), bg="#f8fafc", relief="solid", bd=1)
        self.ent_footer_3.grid(row=2, column=1, sticky="ew", padx=6, pady=3, ipady=3)
        self.ent_footer_3.bind("<KeyRelease>", lambda e: self._update_preview())

        # Checkboxes Footer
        self.var_barcode = tk.BooleanVar(value=True)
        self.var_autocut = tk.BooleanVar(value=True)

        chk_ft = tk.Frame(grp_footer, bg="#ffffff")
        chk_ft.grid(row=3, column=0, columnspan=2, sticky="w", pady=(6, 0))

        tk.Checkbutton(chk_ft, text="Cetak Barcode Transaksi (Code-128)", variable=self.var_barcode, font=(FONT_NAME, 8), bg="#ffffff", command=self._update_preview).pack(side="left", padx=(0, 12))
        tk.Checkbutton(chk_ft, text="Auto-Cut Kertas", variable=self.var_autocut, font=(FONT_NAME, 8), bg="#ffffff", command=self._update_preview).pack(side="left")

        # --- RIGHT SIDE: THERMAL RECEIPT LIVE PREVIEW ---
        right_container = tk.Frame(body, bg="#004d40", width=420, relief="solid", bd=1)
        right_container.pack(side="right", fill="both", expand=False, padx=(8, 0))

        preview_header = tk.Frame(right_container, bg="#00382f", padx=12, pady=8)
        preview_header.pack(fill="x")

        tk.Label(
            preview_header, text="🖨️ Live Preview Nota Thermal",
            font=(FONT_NAME, 10, "bold"), fg="#38bdf8", bg="#00382f"
        ).pack(side="left")

        self.lbl_col_indicator = tk.Label(
            preview_header, text="[58mm - 32 Kolom]",
            font=(FONT_NAME, 8, "bold"), fg="#f8fafc", bg="#059669", padx=8, pady=2
        )
        self.lbl_col_indicator.pack(side="right")

        # White Simulated Thermal Receipt Paper
        paper_bg = tk.Frame(right_container, bg="#f1f5f9", padx=12, pady=10)
        paper_bg.pack(fill="both", expand=True)

        paper_sheet = tk.Frame(paper_bg, bg="#ffffff", relief="solid", bd=1, padx=6, pady=8)
        paper_sheet.pack(fill="both", expand=True)

        self.txt_preview = tk.Text(
            paper_sheet, font=(FONT_MONO_NAME, 9), bg="#ffffff", fg="#0f172a",
            wrap="none", borderwidth=0, padx=6, pady=4
        )
        scroll_prev_y = ttk.Scrollbar(paper_sheet, orient="vertical", command=self.txt_preview.yview)
        self.txt_preview.configure(yscrollcommand=scroll_prev_y.set)

        self.txt_preview.pack(side="left", fill="both", expand=True)
        scroll_prev_y.pack(side="right", fill="y")

    def _auto_center_margin(self):
        sel = self.cb_paper_size.get()
        if "42 Kolom" in sel:
            self.var_left_margin.set(6)
        elif "48 Kolom" in sel:
            self.var_left_margin.set(0)
        else:
            self.var_left_margin.set(0)
        self._update_preview()

    def _set_full_width_80mm(self):
        self.cb_paper_size.current(0)
        self.var_left_margin.set(0)
        self._on_paper_size_changed(None)

    def _load_template_into_form(self, t):
        is_80mm = t.get("paper_size") == "80mm"
        col_w = t.get("col_width", 48 if is_80mm else 32)
        if is_80mm:
            if col_w >= 48:
                self.cb_paper_size.current(0)
            else:
                self.cb_paper_size.current(1)
        else:
            self.cb_paper_size.current(2)

        self.ent_store_name.delete(0, "end")
        self.ent_store_name.insert(0, t.get("store_name", client_config.get("store_name", "EMS SOFT")))

        self.ent_address.delete(0, "end")
        self.ent_address.insert(0, t.get("header_address", client_config.get("store_address", "Jl. Pemuda No. 88, Semarang")))

        self.ent_phone.delete(0, "end")
        self.ent_phone.insert(0, t.get("header_phone", client_config.get("store_phone", "0822-4331-1441")))

        self.var_trx_no.set(t.get("show_trx_no", True))
        self.var_datetime.set(t.get("show_datetime", True))
        self.var_cashier.set(t.get("show_cashier", True))
        self.var_customer.set(t.get("show_customer", True))
        self.var_large_header.set(t.get("large_header", True if is_80mm else False))

        self.var_item_code.set(t.get("show_item_code", True if is_80mm else False))
        self.var_item_discount.set(t.get("show_item_discount", True))

        self.ent_footer_1.delete(0, "end")
        self.ent_footer_1.insert(0, t.get("footer_1", "TERIMA KASIH ATAS KUNJUNGAN ANDA"))

        self.ent_footer_2.delete(0, "end")
        self.ent_footer_2.insert(0, t.get("footer_2", "Barang yang sudah dibeli tidak dapat ditukar/dikembalikan"))

        self.ent_footer_3.delete(0, "end")
        self.ent_footer_3.insert(0, t.get("footer_3", "Follow IG: @tokoku.id • Layanan Pelanggan: 0822-4331-1441"))

        self.var_barcode.set(t.get("show_barcode", True))
        self.var_autocut.set(t.get("auto_cut", True))
        self.var_left_margin.set(t.get("left_margin", 0 if (is_80mm and col_w >= 48) else (6 if is_80mm else 0)))

        self._update_preview()

    def _on_paper_size_changed(self, event):
        sel = self.cb_paper_size.get()
        if "48 Kolom" in sel:
            target_key = "80mm"
        elif "42 Kolom" in sel:
            target_key = "80mm_compact"
        else:
            target_key = "58mm"

        preset = self.saved_templates.get(target_key, DEFAULT_RECEIPT_TEMPLATES.get(target_key, DEFAULT_RECEIPT_TEMPLATES["80mm"]))
        self._load_template_into_form(preset)

    def _generate_receipt_text_from_form(self):
        form_data = self._get_current_form_data()
        sample_receipt = {
            "store_name": form_data.get("store_name"),
            "store_address": form_data.get("header_address"),
            "store_phone": form_data.get("header_phone"),
            "sale_number": "TRX-20260823-0012",
            "created_at": get_now_wib().strftime("%d/%m/%Y %H:%M WIB"),
            "cashier_name": "Siti Rahma (POS-01)",
            "customer_name": "Bpk. Hendra (Umum)",
            "items": [
                {"name": "Minyak Goreng Bimoli 2L", "barcode": "8991002101", "qty": 1, "sell_price": 38500, "discount_amount": 0, "subtotal": 38500},
                {"name": "Beras Rojolele Super 5kg", "barcode": "8992003205", "qty": 1, "sell_price": 72000, "discount_amount": 2000, "subtotal": 70000},
                {"name": "Gula Pasir Gulaku 1kg", "barcode": "8993004301", "qty": 2, "sell_price": 16500, "discount_amount": 0, "subtotal": 33000},
            ],
            "subtotal": 143500,
            "total_discount": 2000,
            "grand_total": 141500,
            "pay_amount": 150000,
            "change_amount": 8500,
            "payment_method": "TUNAI (CASH)"
        }
        from desktop.receipt_formatter import ReceiptFormatter
        return ReceiptFormatter.format_sale_receipt(sample_receipt, template=form_data)

    def _update_preview(self):
        form_data = self._get_current_form_data()
        col_w = form_data["col_width"]
        margin_kiri = form_data["left_margin"]
        size_lbl = f"[{form_data['paper_size']} - {col_w} Kolom" + (f" + {margin_kiri} Spasi Kiri]" if margin_kiri > 0 else "]")
        self.lbl_col_indicator.configure(text=size_lbl)

        receipt_text = self._generate_receipt_text_from_form()

        # Font normal jernih dan tajam standar thermal
        self.txt_preview.configure(state="normal", font=(FONT_MONO_NAME, 9, "normal"))
        self.txt_preview.delete("1.0", "end")
        self.txt_preview.tag_configure("center", justify="center")
        self.txt_preview.insert("1.0", receipt_text)

        # Render Barcode Asli Code-128 (Scannable 1D Barcode)
        if self.var_barcode.get():
            try:
                barcode_pil = Code128Generator.generate_image(
                    "TRX-20260823-0012",
                    module_width=1,
                    height=42,
                    show_text=True,
                    bg_color="#ffffff",
                    fg_color="#000000"
                )
                self._barcode_photo = ImageTk.PhotoImage(barcode_pil)
                self.txt_preview.insert("end", "\n\n", "center")
                self.txt_preview.image_create("end", image=self._barcode_photo)
                self.txt_preview.insert("end", "\n", "center")
            except Exception as e:
                self.txt_preview.insert("end", f"\n*TRX-20260823-0012*\n", "center")

        # Auto-cut simulation
        if self.var_autocut.get():
            self.txt_preview.insert("end", "\n" + "." * (col_w + margin_kiri) + " [GUNTING NOTA]\n")

        self.txt_preview.configure(state="disabled")

    def _get_current_form_data(self):
        sel = self.cb_paper_size.get()
        if "48 Kolom" in sel:
            size_key = "80mm"
            col_w = 48
        elif "42 Kolom" in sel:
            size_key = "80mm"
            col_w = 42
        else:
            size_key = "58mm"
            col_w = 32

        try:
            val_margin = int(self.var_left_margin.get())
        except Exception:
            val_margin = 0 if col_w >= 48 else (6 if size_key == "80mm" else 0)

        return {
            "name": f"Template {size_key} ({col_w} Kolom)",
            "paper_size": size_key,
            "col_width": col_w,
            "store_name": self.ent_store_name.get().strip(),
            "header_address": self.ent_address.get().strip(),
            "header_phone": self.ent_phone.get().strip(),
            "show_trx_no": self.var_trx_no.get(),
            "show_datetime": self.var_datetime.get(),
            "show_cashier": self.var_cashier.get(),
            "show_customer": self.var_customer.get(),
            "large_header": self.var_large_header.get(),
            "show_item_code": self.var_item_code.get(),
            "show_item_discount": self.var_item_discount.get(),
            "footer_1": self.ent_footer_1.get().strip(),
            "footer_2": self.ent_footer_2.get().strip(),
            "footer_3": self.ent_footer_3.get().strip(),
            "show_barcode": self.var_barcode.get(),
            "auto_cut": self.var_autocut.get(),
            "left_margin": val_margin
        }

    def _do_save(self):
        form_data = self._get_current_form_data()
        size_key = form_data["paper_size"]
        col_w = form_data["col_width"]
        preset_key = "80mm" if (size_key == "80mm" and col_w >= 48) else ("80mm_compact" if size_key == "80mm" else "58mm")

        if not hasattr(self, "saved_templates") or not isinstance(self.saved_templates, dict):
            self.saved_templates = DEFAULT_RECEIPT_TEMPLATES.copy()

        self.saved_templates[preset_key] = form_data

        # Update client_config
        client_config["receipt_paper_size"] = size_key
        client_config["active_receipt_template"] = form_data
        client_config["receipt_templates"] = self.saved_templates
        save_client_config(client_config)

        messagebox.showinfo(
            "Template Tersimpan",
            f"Pengaturan tampilan nota [{size_key}] berhasil disimpan!\n\n"
            f"• Format Kertas: {size_key} ({col_w} Kolom Karakter)\n"
            f"• Spasi Margin Kiri: {form_data['left_margin']} Spasi\n"
            f"• Nama Toko Menonjol: {'Aktif (Spaced/Besar)' if form_data.get('large_header') else 'Standar'}\n"
            f"• Barcode Transaksi: {'Code-128 Standar (Scannable)' if form_data['show_barcode'] else 'Nonaktif'}\n"
            f"• Nama Toko: {form_data['store_name']}\n\n"
            "Struk transaksi kasir POS selanjutnya akan otomatis dicetak menggunakan template ini.",
            parent=self
        )

        if self.on_saved:
            self.on_saved(form_data)
        self.destroy()

    def _do_test_print(self):
        form_data = self._get_current_form_data()
        receipt_text = self._generate_receipt_text_from_form()
        from desktop.thermal_printer import print_receipt_silent

        target_p = client_config.get("printer_name")
        success, msg = print_receipt_silent(
            receipt_text,
            printer_name=target_p,
            open_drawer=True,
            auto_cut=form_data.get("auto_cut", True),
            print_barcode=form_data.get("show_barcode", True)
        )
        if success:
            messagebox.showinfo(
                "Tes Cetak Berhasil",
                f"Perintah cetak struk telah berhasil dikirim ke printer kasir thermal!\n\n"
                f"• Status: {msg}\n"
                f"• Ukuran Kertas: {form_data['paper_size']} ({form_data['col_width']} Kolom)\n"
                f"• Printer Tujuan: {target_p or 'Default Windows Printer'}\n\n"
                "Silakan periksa kertas struk yang keluar dari printer fisik kasir Anda.",
                parent=self
            )
        else:
            messagebox.showerror(
                "Gagal Tes Cetak",
                f"Gagal mengirim data cetak ke printer:\n{msg}",
                parent=self
            )
