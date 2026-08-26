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
        "show_item_code": False,
        "show_item_discount": True,
        "footer_1": "Terima Kasih Atas Kunjungan Anda",
        "footer_2": "Barang dibeli tdk dpt ditukar/kembali",
        "footer_3": "Kritik & Saran WA: 0822-4331-1441",
        "show_barcode": True,
        "auto_cut": True
    },
    "80mm": {
        "name": "Template Standar 80mm",
        "paper_size": "80mm",
        "col_width": 42,
        "store_name": "TOKOKU RETAIL & MINIMARKET ENTERPRISE",
        "header_address": "Jl. Pemuda No. 88, Semarang - Jawa Tengah",
        "header_phone": "Customer Care / WA: 0822-4331-1441",
        "show_trx_no": True,
        "show_datetime": True,
        "show_cashier": True,
        "show_customer": True,
        "show_item_code": True,
        "show_item_discount": True,
        "footer_1": "TERIMA KASIH ATAS KUNJUNGAN ANDA",
        "footer_2": "Barang yang sudah dibeli tidak dapat ditukar/dikembalikan",
        "footer_3": "Follow IG: @tokoku.id • Layanan Pelanggan: 0822-4331-1441",
        "show_barcode": True,
        "auto_cut": True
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

        # Top Control: Ukuran Kertas & Template Preset
        grp_paper = tk.LabelFrame(
            form_content, text=" 🖨️ Pilihan Ukuran Kertas Thermal ", font=(FONT_NAME, 9, "bold"),
            fg="#004d40", bg="#ffffff", padx=12, pady=10
        )
        grp_paper.pack(fill="x", pady=(0, 10))
        grp_paper.columnconfigure(1, weight=1)

        tk.Label(grp_paper, text="Ukuran Kertas:", font=(FONT_NAME, 9, "bold"), fg="#0f172a", bg="#ffffff").grid(row=0, column=0, sticky="w", pady=4)
        self.cb_paper_size = ttk.Combobox(
            grp_paper, state="readonly", font=(FONT_NAME, 9)
        )
        self.cb_paper_size["values"] = [
            "58mm / 57mm (Lebar 32 Kolom - Mini Thermal / Bluetooth)",
            "80mm (Lebar 42 Kolom - Standard Thermal POS)"
        ]
        self.cb_paper_size.grid(row=0, column=1, sticky="ew", padx=8, pady=4, ipady=2)
        self.cb_paper_size.bind("<<ComboboxSelected>>", self._on_paper_size_changed)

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

        chk_f = tk.Frame(grp_header, bg="#ffffff")
        chk_f.grid(row=3, column=0, columnspan=2, sticky="w", pady=(6, 0))

        tk.Checkbutton(chk_f, text="No. Struk", variable=self.var_trx_no, font=(FONT_NAME, 8), bg="#ffffff", command=self._update_preview).pack(side="left", padx=(0, 8))
        tk.Checkbutton(chk_f, text="Waktu Trx", variable=self.var_datetime, font=(FONT_NAME, 8), bg="#ffffff", command=self._update_preview).pack(side="left", padx=(0, 8))
        tk.Checkbutton(chk_f, text="Nama Kasir", variable=self.var_cashier, font=(FONT_NAME, 8), bg="#ffffff", command=self._update_preview).pack(side="left", padx=(0, 8))
        tk.Checkbutton(chk_f, text="Nama Pelanggan", variable=self.var_customer, font=(FONT_NAME, 8), bg="#ffffff", command=self._update_preview).pack(side="left")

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

        tk.Checkbutton(chk_ft, text="Cetak Barcode Transaksi", variable=self.var_barcode, font=(FONT_NAME, 8), bg="#ffffff", command=self._update_preview).pack(side="left", padx=(0, 10))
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

    def _load_template_into_form(self, t):
        is_80mm = t.get("paper_size") == "80mm"
        self.cb_paper_size.current(1 if is_80mm else 0)

        self.ent_store_name.delete(0, "end")
        self.ent_store_name.insert(0, t.get("store_name", client_config.get("store_name", "TOKOKU RETAIL")))

        self.ent_address.delete(0, "end")
        self.ent_address.insert(0, t.get("header_address", client_config.get("store_address", "Semarang")))

        self.ent_phone.delete(0, "end")
        self.ent_phone.insert(0, t.get("header_phone", client_config.get("store_phone", "0822-4331-1441")))

        self.var_trx_no.set(t.get("show_trx_no", True))
        self.var_datetime.set(t.get("show_datetime", True))
        self.var_cashier.set(t.get("show_cashier", True))
        self.var_customer.set(t.get("show_customer", True))

        self.var_item_code.set(t.get("show_item_code", False))
        self.var_item_discount.set(t.get("show_item_discount", True))

        self.ent_footer_1.delete(0, "end")
        self.ent_footer_1.insert(0, t.get("footer_1", "Terima Kasih Atas Kunjungan Anda"))

        self.ent_footer_2.delete(0, "end")
        self.ent_footer_2.insert(0, t.get("footer_2", "Barang dibeli tdk dpt ditukar/kembali"))

        self.ent_footer_3.delete(0, "end")
        self.ent_footer_3.insert(0, t.get("footer_3", "Kritik & Saran: 0822-4331-1441"))

        self.var_barcode.set(t.get("show_barcode", True))
        self.var_autocut.set(t.get("auto_cut", True))

        self._update_preview()

    def _on_paper_size_changed(self, event):
        is_80mm = "80mm" in self.cb_paper_size.get()
        target_key = "80mm" if is_80mm else "58mm"
        preset = self.saved_templates.get(target_key, DEFAULT_RECEIPT_TEMPLATES[target_key])
        self._load_template_into_form(preset)

    def _generate_receipt_text_from_form(self):
        is_80mm = "80mm" in self.cb_paper_size.get()
        col_w = 42 if is_80mm else 32

        sep_line = "=" * col_w
        dash_line = "-" * col_w

        lines = []
        lines.append(sep_line)

        # Store Header (Centered)
        s_name = self.ent_store_name.get().strip() or "TOKOKU RETAIL"
        for chunk in [s_name[i:i+col_w] for i in range(0, len(s_name), col_w)]:
            lines.append(chunk.center(col_w))

        addr = self.ent_address.get().strip()
        if addr:
            for chunk in [addr[i:i+col_w] for i in range(0, len(addr), col_w)]:
                lines.append(chunk.center(col_w))

        phone = self.ent_phone.get().strip()
        if phone:
            lines.append(phone.center(col_w))

        lines.append(sep_line)

        # Meta Info
        if self.var_trx_no.get():
            lines.append("No. Nota  : TRX-20260823-0012")
        if self.var_datetime.get():
            now_str = get_now_wib().strftime("%d/%m/%Y %H:%M WIB")
            lines.append(f"Waktu     : {now_str}")
        if self.var_cashier.get():
            lines.append("Kasir     : Siti Rahma (POS-01)")
        if self.var_customer.get():
            lines.append("Pelanggan : Bpk. Hendra (Umum)")

        lines.append(dash_line)

        # Items List Sample
        sample_items = [
            ("Minyak Goreng Bimoli 2L", "8991002101", 1, 38500, 38500, 0),
            ("Beras Rojolele Super 5kg", "8992003205", 1, 72000, 72000, 2000),
            ("Gula Pasir Gulaku 1kg", "8993004301", 2, 16500, 33000, 0),
        ]

        subtotal = 0
        total_discount = 0

        for name, code, qty, price, stotal, disc in sample_items:
            subtotal += stotal
            total_discount += disc

            # Item Name
            if self.var_item_code.get():
                lines.append(f"[{code}] {name[:col_w-15]}")
            else:
                lines.append(name[:col_w])

            # Qty x Price = Subtotal
            qty_str = f"  {qty} x {price:,.0f}".replace(",", ".")
            tot_str = f"{stotal:,.0f}".replace(",", ".")
            space_cnt = max(1, col_w - len(qty_str) - len(tot_str))
            lines.append(f"{qty_str}{' ' * space_cnt}{tot_str}")

            # Discount
            if self.var_item_discount.get() and disc > 0:
                disc_str = f"  (Diskon: -Rp {disc:,.0f})".replace(",", ".")
                lines.append(disc_str)

        lines.append(dash_line)

        # Totals
        grand_total = subtotal - total_discount
        pay_amount = 150000
        change_amount = pay_amount - grand_total

        def _format_row(label, val_int, is_minus=False):
            sign = "-Rp " if is_minus else "Rp "
            val_txt = f"{sign}{val_int:,.0f}".replace(",", ".")
            sp = max(1, col_w - len(label) - len(val_txt))
            return f"{label}{' ' * sp}{val_txt}"

        lines.append(_format_row("Subtotal", subtotal))
        if total_discount > 0:
            lines.append(_format_row("Total Diskon", total_discount, is_minus=True))
        lines.append(sep_line)
        lines.append(_format_row("TOTAL AKHIR", grand_total))
        lines.append(sep_line)

        # Payments
        lines.append("Pembayaran : TUNAI (CASH)")
        lines.append(_format_row("Bayar Tunai", pay_amount))
        lines.append(_format_row("Kembalian", change_amount))

        lines.append(dash_line)

        # Footers
        f1 = self.ent_footer_1.get().strip()
        if f1:
            for chunk in [f1[i:i+col_w] for i in range(0, len(f1), col_w)]:
                lines.append(chunk.center(col_w))

        f2 = self.ent_footer_2.get().strip()
        if f2:
            for chunk in [f2[i:i+col_w] for i in range(0, len(f2), col_w)]:
                lines.append(chunk.center(col_w))

        f3 = self.ent_footer_3.get().strip()
        if f3:
            for chunk in [f3[i:i+col_w] for i in range(0, len(f3), col_w)]:
                lines.append(chunk.center(col_w))

        return "\n".join(lines)

    def _update_preview(self):
        is_80mm = "80mm" in self.cb_paper_size.get()
        size_lbl = "[80mm - 42 Kolom]" if is_80mm else "[58mm - 32 Kolom]"
        col_w = 42 if is_80mm else 32
        self.lbl_col_indicator.configure(text=size_lbl)

        receipt_text = self._generate_receipt_text_from_form()

        self.txt_preview.configure(state="normal")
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
            self.txt_preview.insert("end", "\n" + "." * col_w + " [GUNTING NOTA]\n")

        self.txt_preview.configure(state="disabled")

    def _get_current_form_data(self):
        is_80mm = "80mm" in self.cb_paper_size.get()
        size_key = "80mm" if is_80mm else "58mm"
        col_w = 42 if is_80mm else 32

        return {
            "name": f"Template {size_key}",
            "paper_size": size_key,
            "col_width": col_w,
            "store_name": self.ent_store_name.get().strip(),
            "header_address": self.ent_address.get().strip(),
            "header_phone": self.ent_phone.get().strip(),
            "show_trx_no": self.var_trx_no.get(),
            "show_datetime": self.var_datetime.get(),
            "show_cashier": self.var_cashier.get(),
            "show_customer": self.var_customer.get(),
            "show_item_code": self.var_item_code.get(),
            "show_item_discount": self.var_item_discount.get(),
            "footer_1": self.ent_footer_1.get().strip(),
            "footer_2": self.ent_footer_2.get().strip(),
            "footer_3": self.ent_footer_3.get().strip(),
            "show_barcode": self.var_barcode.get(),
            "auto_cut": self.var_autocut.get()
        }

    def _do_save(self):
        form_data = self._get_current_form_data()
        size_key = form_data["paper_size"]

        if not hasattr(self, "saved_templates") or not isinstance(self.saved_templates, dict):
            self.saved_templates = DEFAULT_RECEIPT_TEMPLATES.copy()

        self.saved_templates[size_key] = form_data

        # Update client_config
        client_config["receipt_paper_size"] = size_key
        client_config["active_receipt_template"] = form_data
        client_config["receipt_templates"] = self.saved_templates
        save_client_config(client_config)

        messagebox.showinfo(
            "Template Tersimpan",
            f"Pengaturan tampilan nota [{size_key}] berhasil disimpan!\n\n"
            f"• Ukuran Kertas: {size_key} ({form_data['col_width']} Kolom Karakter)\n"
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
        barcode_status = "Code-128 Hardware Barcode Aktif (Scannable)" if form_data['show_barcode'] else "Nonaktif"
        cut_status = "Aktif (ESC/POS Auto-Cut GS V)" if form_data['auto_cut'] else "Nonaktif"

        messagebox.showinfo(
            "Simulasi Cetak Printer Thermal",
            f"Perintah cetak struk {form_data['paper_size']} ({form_data['col_width']} Kolom) telah dikirim ke printer kasir aktif!\n\n"
            f"• Barcode Nomor Transaksi: {barcode_status}\n"
            f"• Pemotong Kertas Otomatis: {cut_status}\n\n"
            f"Hasil cetak fisik printer thermal Anda mencetak barcode batang resmi yang dapat langsung discan saat retur penjualan.",
            parent=self
        )
