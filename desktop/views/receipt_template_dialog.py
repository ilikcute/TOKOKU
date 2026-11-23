import re
import copy
import tkinter as tk
from tkinter import ttk, messagebox
from PIL import ImageTk

from desktop.styles import (
    BG_INPUT_MUTED,
    BG_MODAL_CANVAS,
    BG_MODAL_CARD,
    BG_MODAL_HEADER,
    BG_SURFACE_CARD,
    COLOR_SUCCESS,
    FONT_MONO_NAME,
    FONT_NAME,
    TEXT_MUTED,
    TEXT_ON_DARK,
    TEXT_PLACEHOLDER,
    TEXT_PRIMARY,
)
from desktop.design_system import (
    FONT_CAPTION,
    FONT_EMPHASIS,
    FONT_LABEL,
    FONT_MICRO,
)
from desktop.spacing import SP_0, SP_10, SP_12, SP_16, SP_2, SP_4, SP_6, SP_8
from desktop.config import client_config, save_client_config
from desktop.views.modal_helper import StandardModal
from desktop.views.button_helper import create_btn_primary, create_btn_success, create_btn_save, create_btn_outline
from desktop.locale_id import get_now_wib, format_date_id, format_rupiah
from desktop.utils.barcode_generator import Code128Generator
from desktop.thermal_printer import get_installed_windows_printers, get_default_windows_printer, print_receipt_silent

# Default Template Settings
DEFAULT_RECEIPT_TEMPLATES = {
    "58mm": {
        "name": "Template Standar 58mm",
        "paper_size": "58mm",
        "col_width": 32,
        "store_name": "TOKOKU MINIMARKET",
        "header_address": "Griya Beringin Asri E/12, Semarang",
        "header_phone": "Telp/WA: 0822-4331-1441",
        "header_npwp": "",
        "show_logo": True,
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
        "auto_cut": True,
        "left_margin": 0
    },
    "80mm": {
        "name": "Template Standar 80mm",
        "paper_size": "80mm",
        "col_width": 48,
        "store_name": "EMS SOFT",
        "header_address": "Jl. Pemuda No. 88, Semarang - Jawa Tengah",
        "header_phone": "Customer Care / WA: 0822-4331-1441",
        "header_npwp": "",
        "show_logo": True,
        "show_trx_no": True,
        "show_datetime": True,
        "show_cashier": True,
        "show_customer": True,
        "show_item_code": True,
        "show_item_discount": True,
        "footer_1": "TERIMA KASIH ATAS KUNJUNGAN ANDA",
        "footer_2": "Barang yang sudah dibeli tidak dapat ditukar/dikembalikan",
        "footer_3": "Follow IG: @tokoku.id | CS: 0822-4331-1441",
        "show_barcode": True,
        "auto_cut": True,
        "left_margin": 0
    }
}

class ReceiptTemplateDialog(StandardModal):
    """
    ⚡ Modern StandardModal: Dialog CRUD Template & Tampilan Nota Kasir Thermal (58mm & 80mm)
    Desain Modern berbasis Design System TOKOKU, Rapi, & Bebas Terpotong
    """
    def __init__(self, parent, on_saved=None):
        self.on_saved = on_saved

        screen_w = parent.winfo_screenwidth() if hasattr(parent, "winfo_screenwidth") else 1280
        screen_h = parent.winfo_screenheight() if hasattr(parent, "winfo_screenheight") else 800

        # Ukuran proporsional & presisi: preview nota pas tanpa terpotong, form kiri lega tanpa scroll
        dlg_w = min(1200, max(1040, screen_w - 40))
        dlg_h = min(710, max(600, screen_h - 60))

        super().__init__(
            parent,
            title="Pengaturan & Desain Tampilan Nota Kasir",
            width=dlg_w,
            height=dlg_h,
            icon_symbol="",
            resizable=True
        )

        # Load active config or default
        self.saved_templates = copy.deepcopy(client_config.get("receipt_templates", DEFAULT_RECEIPT_TEMPLATES))
        active_size = client_config.get("receipt_paper_size", "58mm")
        self.current_template = client_config.get("active_receipt_template", self.saved_templates.get(active_size, DEFAULT_RECEIPT_TEMPLATES["58mm"]))
        self._logo_photo = None
        self._barcode_photo = None

        self._build_ui()
        self._load_template_into_form(self.current_template)

    def _build_ui(self):
        # 1. ACTION BUTTONS IN BOTTOM BAR
        btn_save = create_btn_save(
            self.bottom_bar, text="Simpan Pengaturan Nota", size="sm", command=self._do_save
        )
        btn_save.pack(side="right", padx=(SP_0, SP_8))

        btn_test_print = create_btn_primary(
            self.bottom_bar, text="Tes Cetak ke Printer", size="sm", command=self._do_test_print
        )
        btn_test_print.pack(side="right", padx=(SP_0, SP_8))

        # 2. MAIN SPLIT BODY (FILLS CARD CONTAINER)
        body = tk.Frame(self.card_container, bg=BG_MODAL_CANVAS, padx=SP_8, pady=SP_8)
        body.pack(fill="both", expand=True)

        # --- LEFT SIDE: CONFIGURATION CARD (LEGA, MELEBAR KE KANAN, & BEBAS SCROLL) ---
        left_card = tk.Frame(body, bg=BG_MODAL_CARD, padx=SP_12, pady=SP_6, relief="solid", bd=1)
        left_card.pack(side="left", fill="both", expand=True, padx=(SP_0, SP_8))

        # Canvas & Scrollbar for left form (auto-hide jika konten muat penuh)
        form_canvas = tk.Canvas(left_card, bg=BG_SURFACE_CARD, highlightthickness=0)
        self.form_scrollbar = ttk.Scrollbar(left_card, orient="vertical", command=form_canvas.yview)
        form_content = tk.Frame(form_canvas, bg=BG_SURFACE_CARD)

        def _update_canvas_scroll(event=None):
            form_canvas.configure(scrollregion=form_canvas.bbox("all"))
            bbox = form_canvas.bbox("all")
            c_h = form_canvas.winfo_height()
            if bbox and c_h > 1:
                content_h = bbox[3] - bbox[1]
                if content_h <= c_h:
                    self.form_scrollbar.pack_forget()
                    form_canvas.yview_moveto(0.0)
                else:
                    self.form_scrollbar.pack(side="right", fill="y")

        form_content.bind("<Configure>", _update_canvas_scroll)
        form_window = form_canvas.create_window((0, 0), window=form_content, anchor="nw")

        def _on_c_config(event):
            form_canvas.itemconfig(form_window, width=event.width)
            _update_canvas_scroll(event)

        form_canvas.bind("<Configure>", _on_c_config)
        form_canvas.configure(yscrollcommand=self.form_scrollbar.set)

        # Smooth mousewheel scroll support jika jendela diperkecil
        def _on_mousewheel(event):
            form_canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")

        form_canvas.bind("<Enter>", lambda e: form_canvas.bind_all("<MouseWheel>", _on_mousewheel))
        form_canvas.bind("<Leave>", lambda e: form_canvas.unbind_all("<MouseWheel>"))

        form_canvas.pack(side="left", fill="both", expand=True)
        self.after(60, lambda: form_canvas.yview_moveto(0.0))

        # Top Control: Ukuran Kertas & Format Kolom
        grp_paper = tk.LabelFrame(
            form_content, text="Pilihan Format Kertas & Tata Letak", font=FONT_LABEL,
            fg=BG_MODAL_HEADER, bg=BG_SURFACE_CARD, padx=SP_10, pady=SP_4
        )
        grp_paper.pack(fill="x", pady=(SP_0, SP_4))
        grp_paper.columnconfigure(0, weight=0, minsize=140)
        grp_paper.columnconfigure(1, weight=1)

        tk.Label(grp_paper, text="Format Kertas:", font=FONT_LABEL, fg=TEXT_PRIMARY, bg=BG_SURFACE_CARD).grid(row=0, column=0, sticky="w", pady=SP_2)
        self.cb_paper_size = ttk.Combobox(
            grp_paper, state="readonly", font=FONT_CAPTION
        )
        self.cb_paper_size["values"] = [
            "80mm (Standar 48 Kolom - Lebar Penuh)",
            "80mm (Mode 42 Kolom - Epson TM-T82 / Buffer 42)",
            "58mm / 57mm (Lebar 32 Kolom - Mini Thermal / Bluetooth)"
        ]
        self.cb_paper_size.grid(row=0, column=1, sticky="ew", padx=SP_8, pady=SP_2, ipady=2)
        self.cb_paper_size.bind("<<ComboboxSelected>>", self._on_paper_size_changed)

        # Margin Kiri (Spasi)
        tk.Label(grp_paper, text="Spasi Margin Kiri:", font=FONT_LABEL, fg=TEXT_PRIMARY, bg=BG_SURFACE_CARD).grid(row=1, column=0, sticky="w", pady=SP_2)
        margin_box = tk.Frame(grp_paper, bg=BG_SURFACE_CARD)
        margin_box.grid(row=1, column=1, sticky="w", padx=SP_8, pady=SP_2)

        self.var_left_margin = tk.IntVar(value=3)
        self.spn_left_margin = ttk.Spinbox(
            margin_box, from_=0, to=8, width=3, textvariable=self.var_left_margin, command=self._update_preview
        )
        self.spn_left_margin.pack(side="left", padx=(SP_0, SP_4))
        self.spn_left_margin.bind("<KeyRelease>", lambda e: self._update_preview())

        lbl_spacing = tk.Label(margin_box, text="spasi", font=FONT_MICRO, fg=TEXT_PLACEHOLDER, bg=BG_SURFACE_CARD)
        lbl_spacing.pack(side="left", padx=(SP_0, SP_8))

        btn_center_3 = create_btn_outline(
            margin_box, text="Rata Tengah (3)", size="sm",
            command=lambda: [self.var_left_margin.set(3), self._update_preview()]
        )
        btn_center_3.pack(side="left", padx=(SP_0, SP_6))

        btn_center_5 = create_btn_outline(
            margin_box, text="Roll 80mm (5)", size="sm",
            command=lambda: [self.var_left_margin.set(5), self._update_preview()]
        )
        btn_center_5.pack(side="left", padx=(SP_0, SP_6))

        btn_zero = create_btn_outline(
            margin_box, text="Rata Kiri (0)", size="sm",
            command=lambda: [self.var_left_margin.set(0), self._update_preview()]
        )
        btn_zero.pack(side="left")

        # Row 2: Target Printer Kasir
        tk.Label(grp_paper, text="Printer Thermal POS:", font=FONT_LABEL, fg=TEXT_PRIMARY, bg=BG_SURFACE_CARD).grid(row=2, column=0, sticky="w", pady=SP_2)
        self.cb_printer_name = ttk.Combobox(grp_paper, state="readonly", font=FONT_CAPTION)
        installed_printers = get_installed_windows_printers()
        self.cb_printer_name["values"] = installed_printers if installed_printers else ["Default Windows Printer"]
        curr_p = client_config.get("printer_name")
        def_p = get_default_windows_printer()
        if curr_p and curr_p in self.cb_printer_name["values"]:
            self.cb_printer_name.set(curr_p)
        elif def_p and def_p in self.cb_printer_name["values"]:
            self.cb_printer_name.set(def_p)
        elif self.cb_printer_name["values"]:
            self.cb_printer_name.current(0)
        self.cb_printer_name.grid(row=2, column=1, sticky="ew", padx=SP_8, pady=SP_2, ipady=2)

        # Section 1: Header Nota
        grp_header = tk.LabelFrame(
            form_content, text="Header & Identitas Toko", font=FONT_LABEL,
            fg=BG_MODAL_HEADER, bg=BG_SURFACE_CARD, padx=SP_10, pady=SP_4
        )
        grp_header.pack(fill="x", pady=SP_2)
        grp_header.columnconfigure(0, weight=0, minsize=140)
        grp_header.columnconfigure(1, weight=1)

        tk.Label(grp_header, text="Nama Toko (Baris 1):", font=FONT_CAPTION, fg=TEXT_MUTED, bg=BG_SURFACE_CARD).grid(row=0, column=0, sticky="w", pady=SP_2)
        self.ent_store_name = tk.Entry(grp_header, font=FONT_LABEL, bg=BG_INPUT_MUTED, relief="solid", bd=1)
        self.ent_store_name.grid(row=0, column=1, sticky="ew", padx=SP_6, pady=SP_2, ipady=2)
        self.ent_store_name.bind("<KeyRelease>", lambda e: self._update_preview())

        tk.Label(grp_header, text="Alamat (Baris 2):", font=FONT_CAPTION, fg=TEXT_MUTED, bg=BG_SURFACE_CARD).grid(row=1, column=0, sticky="w", pady=SP_2)
        self.ent_address = tk.Entry(grp_header, font=FONT_CAPTION, bg=BG_INPUT_MUTED, relief="solid", bd=1)
        self.ent_address.grid(row=1, column=1, sticky="ew", padx=SP_6, pady=SP_2, ipady=2)
        self.ent_address.bind("<KeyRelease>", lambda e: self._update_preview())

        tk.Label(grp_header, text="No. Telp/WA (Baris 3):", font=FONT_CAPTION, fg=TEXT_MUTED, bg=BG_SURFACE_CARD).grid(row=2, column=0, sticky="w", pady=SP_2)
        self.ent_phone = tk.Entry(grp_header, font=FONT_CAPTION, bg=BG_INPUT_MUTED, relief="solid", bd=1)
        self.ent_phone.grid(row=2, column=1, sticky="ew", padx=SP_6, pady=SP_2, ipady=2)
        self.ent_phone.bind("<KeyRelease>", lambda e: self._update_preview())

        # Checkboxes Header
        self.var_logo = tk.BooleanVar(value=True)
        self.var_trx_no = tk.BooleanVar(value=True)
        self.var_datetime = tk.BooleanVar(value=True)
        self.var_cashier = tk.BooleanVar(value=True)
        self.var_customer = tk.BooleanVar(value=True)

        tk.Label(grp_header, text="NPWP Toko (opsional):", font=FONT_CAPTION, fg=TEXT_MUTED, bg=BG_SURFACE_CARD).grid(row=3, column=0, sticky="w", pady=SP_2)
        self.ent_npwp = tk.Entry(grp_header, font=FONT_CAPTION, bg=BG_INPUT_MUTED, relief="solid", bd=1)
        self.ent_npwp.grid(row=3, column=1, sticky="ew", padx=SP_6, pady=SP_2, ipady=2)
        self.ent_npwp.bind("<KeyRelease>", lambda e: self._update_preview())

        chk_f = tk.Frame(grp_header, bg=BG_SURFACE_CARD)
        chk_f.grid(row=4, column=0, columnspan=2, sticky="w", pady=(SP_4, SP_0))

        tk.Checkbutton(chk_f, text="Logo Toko", variable=self.var_logo, font=FONT_MICRO, bg=BG_SURFACE_CARD, command=self._update_preview).pack(side="left", padx=(SP_0, SP_8))
        tk.Checkbutton(chk_f, text="No. Struk", variable=self.var_trx_no, font=FONT_MICRO, bg=BG_SURFACE_CARD, command=self._update_preview).pack(side="left", padx=(SP_0, SP_8))
        tk.Checkbutton(chk_f, text="Waktu Trx", variable=self.var_datetime, font=FONT_MICRO, bg=BG_SURFACE_CARD, command=self._update_preview).pack(side="left", padx=(SP_0, SP_8))
        tk.Checkbutton(chk_f, text="Nama Kasir", variable=self.var_cashier, font=FONT_MICRO, bg=BG_SURFACE_CARD, command=self._update_preview).pack(side="left", padx=(SP_0, SP_8))
        tk.Checkbutton(chk_f, text="Nama Pelanggan", variable=self.var_customer, font=FONT_MICRO, bg=BG_SURFACE_CARD, command=self._update_preview).pack(side="left")

        # Section 2: Format Item Belanja
        grp_item = tk.LabelFrame(
            form_content, text="Format Detail Item Belanja", font=FONT_LABEL,
            fg=BG_MODAL_HEADER, bg=BG_SURFACE_CARD, padx=SP_10, pady=SP_4
        )
        grp_item.pack(fill="x", pady=SP_4)

        self.var_item_code = tk.BooleanVar(value=False)
        self.var_item_discount = tk.BooleanVar(value=True)

        chk_item_box = tk.Frame(grp_item, bg=BG_SURFACE_CARD)
        chk_item_box.pack(fill="x", pady=SP_2)
        tk.Checkbutton(chk_item_box, text="Tampilkan Barcode / Kode PLU Barang", variable=self.var_item_code, font=FONT_MICRO, bg=BG_SURFACE_CARD, command=self._update_preview).pack(side="left", padx=(SP_0, SP_16))
        tk.Checkbutton(chk_item_box, text="Tampilkan Rincian Diskon Promosi per Item", variable=self.var_item_discount, font=FONT_MICRO, bg=BG_SURFACE_CARD, command=self._update_preview).pack(side="left")

        # Section 3: Footer & Pesan Struk
        grp_footer = tk.LabelFrame(
            form_content, text="Footer & Pesan Penutup Struk", font=FONT_LABEL,
            fg=BG_MODAL_HEADER, bg=BG_SURFACE_CARD, padx=SP_10, pady=SP_4
        )
        grp_footer.pack(fill="x", pady=SP_2)
        grp_footer.columnconfigure(0, weight=0, minsize=140)
        grp_footer.columnconfigure(1, weight=1)

        tk.Label(grp_footer, text="Pesan Baris 1:", font=FONT_CAPTION, fg=TEXT_MUTED, bg=BG_SURFACE_CARD).grid(row=0, column=0, sticky="w", pady=SP_2)
        self.ent_footer_1 = tk.Entry(grp_footer, font=FONT_CAPTION, bg=BG_INPUT_MUTED, relief="solid", bd=1)
        self.ent_footer_1.grid(row=0, column=1, sticky="ew", padx=SP_6, pady=SP_2, ipady=2)
        self.ent_footer_1.bind("<KeyRelease>", lambda e: self._update_preview())

        tk.Label(grp_footer, text="Pesan Baris 2:", font=FONT_CAPTION, fg=TEXT_MUTED, bg=BG_SURFACE_CARD).grid(row=1, column=0, sticky="w", pady=SP_2)
        self.ent_footer_2 = tk.Entry(grp_footer, font=FONT_CAPTION, bg=BG_INPUT_MUTED, relief="solid", bd=1)
        self.ent_footer_2.grid(row=1, column=1, sticky="ew", padx=SP_6, pady=SP_2, ipady=2)
        self.ent_footer_2.bind("<KeyRelease>", lambda e: self._update_preview())

        tk.Label(grp_footer, text="Pesan Baris 3:", font=FONT_CAPTION, fg=TEXT_MUTED, bg=BG_SURFACE_CARD).grid(row=2, column=0, sticky="w", pady=SP_2)
        self.ent_footer_3 = tk.Entry(grp_footer, font=FONT_CAPTION, bg=BG_INPUT_MUTED, relief="solid", bd=1)
        self.ent_footer_3.grid(row=2, column=1, sticky="ew", padx=SP_6, pady=SP_2, ipady=2)
        self.ent_footer_3.bind("<KeyRelease>", lambda e: self._update_preview())

        # Checkboxes Footer
        self.var_barcode = tk.BooleanVar(value=True)
        self.var_autocut = tk.BooleanVar(value=True)

        chk_ft = tk.Frame(grp_footer, bg=BG_SURFACE_CARD)
        chk_ft.grid(row=3, column=0, columnspan=2, sticky="w", pady=(SP_4, SP_0))

        tk.Checkbutton(chk_ft, text="Cetak Barcode Transaksi (Code-128)", variable=self.var_barcode, font=FONT_MICRO, bg=BG_SURFACE_CARD, command=self._update_preview).pack(side="left", padx=(SP_0, SP_12))
        tk.Checkbutton(chk_ft, text="Auto-Cut Kertas", variable=self.var_autocut, font=FONT_MICRO, bg=BG_SURFACE_CARD, command=self._update_preview).pack(side="left")

        # --- RIGHT SIDE: THERMAL RECEIPT LIVE PREVIEW (PRESISI SEUKURAN STRUK 80mm & 58mm TANPA TERPOTONG) ---
        right_container = tk.Frame(body, bg=BG_MODAL_CARD, width=425, relief="solid", bd=1)
        right_container.pack_propagate(False)
        right_container.pack(side="right", fill="y", expand=False, padx=(SP_8, SP_0))

        preview_header = tk.Frame(right_container, bg=BG_MODAL_HEADER, padx=SP_10, pady=SP_6)
        preview_header.pack(fill="x")

        tk.Label(
            preview_header, text="Live Preview Nota",
            font=FONT_EMPHASIS, fg=TEXT_ON_DARK, bg=BG_MODAL_HEADER
        ).pack(side="left")

        self.lbl_col_indicator = tk.Label(
            preview_header, text="[58mm - 32 Kolom]",
            font=(FONT_NAME, 8, "bold"), fg=BG_INPUT_MUTED, bg=COLOR_SUCCESS, padx=SP_6, pady=SP_2
        )
        self.lbl_col_indicator.pack(side="right")

        # White Simulated Thermal Receipt Paper
        paper_bg = tk.Frame(right_container, bg=BG_MODAL_CANVAS, padx=SP_8, pady=SP_8)
        paper_bg.pack(fill="both", expand=True)

        paper_sheet = tk.Frame(paper_bg, bg=BG_SURFACE_CARD, relief="solid", bd=1, padx=SP_4, pady=SP_6)
        paper_sheet.pack(side="top", anchor="center", fill="y", expand=True, pady=SP_4)

        self.txt_preview = tk.Text(
            paper_sheet, font=(FONT_MONO_NAME, 9), bg=BG_SURFACE_CARD, fg=TEXT_PRIMARY,
            wrap="none", borderwidth=0, padx=SP_4, pady=SP_4, width=46
        )
        scroll_prev_y = ttk.Scrollbar(paper_sheet, orient="vertical", command=self.txt_preview.yview)
        self.txt_preview.configure(yscrollcommand=scroll_prev_y.set)

        self.txt_preview.pack(side="left", fill="y", expand=True)
        scroll_prev_y.pack(side="right", fill="y")

    def _auto_center_margin(self):
        """Hitung margin optimal untuk centering di roll 80mm atau 58mm"""
        self.var_left_margin.set(0)

    def _load_template_into_form(self, t):
        is_80mm = t.get("paper_size") == "80mm"
        col_w = int(t.get("col_width") or (48 if is_80mm else 32))
        if is_80mm:
            self.cb_paper_size.current(1 if col_w <= 42 else 0)
        else:
            self.cb_paper_size.current(2)
        
        # 🛡️ Temuan 3: Prioritaskan profil toko stasiun dari client_config agar struk selaras
        cur_store_name = client_config.get("store_name") or t.get("store_name", "TOKOKU MINIMARKET")
        cur_store_addr = client_config.get("store_address") or t.get("header_address", "")
        cur_store_phone = client_config.get("store_phone") or t.get("header_phone", "")
        cur_store_npwp = client_config.get("store_npwp") or t.get("header_npwp", "")

        self.ent_store_name.delete(0, "end")
        self.ent_store_name.insert(0, cur_store_name)
        self.ent_address.delete(0, "end")
        self.ent_address.insert(0, cur_store_addr)
        self.ent_phone.delete(0, "end")
        self.ent_phone.insert(0, cur_store_phone)
        # ⚡ PPN-001 (FASE 3): NPWP toko untuk struk (syarat PKP / PPN keluaran)
        self.ent_npwp.delete(0, "end")
        self.ent_npwp.insert(0, cur_store_npwp or "")
        
        self.var_logo.set(t.get("show_logo", True))
        self.var_trx_no.set(t.get("show_trx_no", True))
        self.var_datetime.set(t.get("show_datetime", True))
        self.var_cashier.set(t.get("show_cashier", True))
        self.var_customer.set(t.get("show_customer", True))
        self.var_item_code.set(t.get("show_item_code", True if is_80mm else False))
        self.var_item_discount.set(t.get("show_item_discount", True))
        
        self.ent_footer_1.delete(0, "end")
        self.ent_footer_1.insert(0, t.get("footer_1", "TERIMA KASIH ATAS KUNJUNGAN ANDA"))
        self.ent_footer_2.delete(0, "end")
        self.ent_footer_2.insert(0, t.get("footer_2", "Barang yang sudah dibeli tidak dapat ditukar/dikembalikan"))
        self.ent_footer_3.delete(0, "end")
        self.ent_footer_3.insert(0, t.get("footer_3", "Follow IG: @tokoku.id | CS: 0822-4331-1441"))
        
        self.var_barcode.set(t.get("show_barcode", True))
        self.var_autocut.set(t.get("auto_cut", True))
        
        # Default margin optimal: 0 spasi (full-width rata tengah/kanan)
        default_margin = 0
        self.var_left_margin.set(t.get("left_margin", default_margin))
        
        self._update_preview()

    def _on_paper_size_changed(self, event):
        sel = self.cb_paper_size.get()
        is_80mm = "80mm" in sel
        target_key = "80mm" if is_80mm else "58mm"
        preset = copy.deepcopy(self.saved_templates.get(target_key, DEFAULT_RECEIPT_TEMPLATES[target_key]))
        if "42" in sel:
            preset["col_width"] = 42
        elif is_80mm:
            preset["col_width"] = 48
        else:
            preset["col_width"] = 32
        preset["paper_size"] = target_key
        self._load_template_into_form(preset)

    def _generate_receipt_text_from_form(self):
        form_data = self._get_current_form_data()
        active_user = None
        if hasattr(self, "parent") and getattr(self.parent, "current_user", None):
            active_user = self.parent.current_user
        elif hasattr(self, "main_app") and getattr(self.main_app, "current_user", None):
            active_user = self.main_app.current_user
        cashier_name = (active_user.get("full_name") or active_user.get("username")) if active_user else "Kasir"

        sample_receipt = {
            "store_name": form_data.get("store_name"),
            "store_address": form_data.get("header_address"),
            "store_phone": form_data.get("header_phone"),
            "store_npwp": form_data.get("header_npwp"),
            "sale_number": "TRX-TEST-001",
            "created_at": get_now_wib().strftime("%d/%m/%Y %H:%M WIB"),
            "cashier_name": cashier_name,
            "customer_name": "Umum",
            "items": [
                {"name": "Minyak Goreng Bimoli 2L", "barcode": "8991002101", "qty": 1, "sell_price": 28950, "discount_amount": 0, "subtotal": 28950}
            ],
            "subtotal": 28950,
            "total_discount": 0,
            "grand_total": 28950,
            "pay_amount": 28950,
            "change_amount": 0,
            "payment_method": "CASH"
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

        # Hapus baris teks *TRX-TEST-001* jika barcode aktif agar tidak tercetak dobel di atas barcode image
        if self.var_barcode.get():
            pattern = re.compile(r"\r?\n\s*\*TRX-TEST-001\*\s*$", re.MULTILINE)
            receipt_text = pattern.sub("", receipt_text)

        # Font normal jernih dan tajam standar thermal
        self.txt_preview.configure(state="normal", font=(FONT_MONO_NAME, 9, "normal"), width=max(32, col_w + margin_kiri))
        self.txt_preview.delete("1.0", "end")
        self.txt_preview.tag_configure("center", justify="center")
        self.txt_preview.insert("1.0", receipt_text)

        # Sisipkan Logo Toko jika aktif & logo tersedia (Rata Tengah Simetris)
        if self.var_logo.get() and client_config.get("store_logo"):
            try:
                import io, base64
                from PIL import Image
                raw_b64 = str(client_config["store_logo"])
                if "," in raw_b64:
                    raw_b64 = raw_b64.split(",", 1)[1]
                logo_pil = Image.open(io.BytesIO(base64.b64decode(raw_b64)))
                if logo_pil.mode in ("RGBA", "LA") or (logo_pil.mode == "P" and "transparency" in logo_pil.info):
                    bg_w = Image.new("RGBA", logo_pil.size, (255, 255, 255, 255))
                    bg_w.paste(logo_pil, (0, 0), logo_pil.convert("RGBA"))
                    logo_pil = bg_w.convert("RGB")
                else:
                    logo_pil = logo_pil.convert("RGB")
                logo_pil.thumbnail((160, 48), Image.Resampling.LANCZOS)
                self._logo_photo = ImageTk.PhotoImage(logo_pil)
                self.txt_preview.insert("1.0", "\n")
                self.txt_preview.image_create("1.0", image=self._logo_photo)
                self.txt_preview.insert("1.0", "\n")
                self.txt_preview.tag_add("center", "1.0", "3.0")
            except Exception:
                pass

        # Render Barcode Asli Code-128 (Scannable 1D Barcode Rata Tengah)
        if self.var_barcode.get():
            try:
                barcode_pil = Code128Generator.generate_image(
                    "TRX-TEST-001",
                    module_width=1,
                    height=42,
                    show_text=True,
                    bg_color=BG_SURFACE_CARD,
                    fg_color=TEXT_PRIMARY
                )
                self._barcode_photo = ImageTk.PhotoImage(barcode_pil)
                self.txt_preview.insert("end", "\n")
                bc_start = self.txt_preview.index("end-1c")
                self.txt_preview.image_create("end", image=self._barcode_photo)
                self.txt_preview.insert("end", "\n")
                self.txt_preview.tag_add("center", bc_start, "end")
            except Exception as e:
                self.txt_preview.insert("end", f"\n*TRX-TEST-001*\n", "center")

        # Auto-cut simulation
        if self.var_autocut.get():
            self.txt_preview.insert("end", "\n" + "." * (col_w + margin_kiri) + " [GUNTING NOTA]\n")

        self.txt_preview.configure(state="disabled")

    def _get_current_form_data(self):
        sel = self.cb_paper_size.get()
        is_80mm = "80mm" in sel
        is_42 = "42" in sel
        size_key = "80mm" if is_80mm else "58mm"

        try:
            val_margin = int(self.var_left_margin.get())
        except Exception:
            val_margin = 0

        val_margin = max(0, min(8, val_margin))

        if is_80mm:
            base_col = 42 if is_42 else 48
            col_w = max(34, base_col - val_margin) if val_margin > 0 else base_col
        else:
            col_w = 32
            if col_w + val_margin > 48:
                val_margin = max(0, 48 - col_w)

        def _clean(val: str) -> str:
            # 🛡️ Temuan 5: Sanitasi karakter kontrol ASCII non-printable (< 32)
            return "".join(c for c in (val or "").strip() if ord(c) >= 32 or c in ('\n', '\t'))

        return {
            "name": f"Template {size_key}",
            "paper_size": size_key,
            "col_width": col_w,
            "store_name": _clean(self.ent_store_name.get()),
            "header_address": _clean(self.ent_address.get()),
            "header_phone": _clean(self.ent_phone.get()),
            "header_npwp": _clean(self.ent_npwp.get()),
            "show_logo": self.var_logo.get(),
            "show_trx_no": self.var_trx_no.get(),
            "show_datetime": self.var_datetime.get(),
            "show_cashier": self.var_cashier.get(),
            "show_customer": self.var_customer.get(),
            "show_item_code": self.var_item_code.get(),
            "show_item_discount": self.var_item_discount.get(),
            "footer_1": _clean(self.ent_footer_1.get()),
            "footer_2": _clean(self.ent_footer_2.get()),
            "footer_3": _clean(self.ent_footer_3.get()),
            "show_barcode": self.var_barcode.get(),
            "auto_cut": self.var_autocut.get(),
            "left_margin": val_margin
        }

    def _do_save(self):
        form_data = self._get_current_form_data()
        size_key = form_data["paper_size"]

        # 🛡️ Temuan 5: Validasi nama toko wajib diisi
        if not form_data["store_name"]:
            messagebox.showwarning(
                "Validasi Gagal",
                "Nama Toko / Usaha pada nota wajib diisi!",
                parent=self
            )
            return

        # 🛡️ Temuan 5: Validasi format NPWP jika diisi
        if form_data.get("header_npwp"):
            digits_only = re.sub(r'\D', '', form_data["header_npwp"])
            if len(digits_only) not in (15, 16):
                messagebox.showwarning(
                    "Format NPWP Tidak Valid",
                    "Format NPWP Toko harus terdiri dari 15 atau 16 digit angka!\n"
                    "(Contoh: 01.234.567.8-091.000)",
                    parent=self
                )
                return

        if not hasattr(self, "saved_templates") or not isinstance(self.saved_templates, dict):
            self.saved_templates = copy.deepcopy(DEFAULT_RECEIPT_TEMPLATES)

        self.saved_templates[size_key] = form_data

        # Update client_config (termasuk identitas stasiun agar tetap SSOT selaras)
        client_config["receipt_paper_size"] = size_key
        client_config["active_receipt_template"] = form_data
        client_config["receipt_templates"] = self.saved_templates
        client_config["store_name"] = form_data["store_name"]
        client_config["store_address"] = form_data["header_address"]
        client_config["store_phone"] = form_data["header_phone"]
        client_config["store_npwp"] = form_data["header_npwp"]

        if hasattr(self, "cb_printer_name"):
            selected_printer = self.cb_printer_name.get().strip()
            if selected_printer and selected_printer != "Default Windows Printer":
                client_config["printer_name"] = selected_printer

        # 🛡️ Temuan 1: Verifikasi penulisan file config berhasil
        if not save_client_config(client_config):
            messagebox.showerror(
                "Gagal Menyimpan",
                "Gagal menyimpan konfigurasi template nota ke file station_config.json!\n\n"
                "Periksa hak akses tulis (write permissions) atau ruang penyimpanan disk komputer ini.",
                parent=self
            )
            return

        messagebox.showinfo(
            "Template Tersimpan",
            f"Pengaturan tampilan nota [{size_key}] berhasil disimpan!\n\n"
            f"• Format Kertas: {size_key} ({form_data['col_width']} Kolom Karakter)\n"
            f"• Spasi Margin Kiri: {form_data['left_margin']} Spasi\n"
            f"• Barcode Transaksi: {'Code-128 Standar (Scannable)' if form_data['show_barcode'] else 'Nonaktif'}\n"
            f"• Printer Aktif: {client_config.get('printer_name', 'Default Windows')}\n"
            f"• Nama Toko: {form_data['store_name']}\n\n"
            "Struk transaksi kasir POS selanjutnya akan otomatis dicetak menggunakan template ini.",
            parent=self
        )

        if self.on_saved:
            self.on_saved(form_data)
        self.close_modal()

    def _do_test_print(self):
        form_data = self._get_current_form_data()
        receipt_text = self._generate_receipt_text_from_form()

        target_p = self.cb_printer_name.get().strip() if hasattr(self, "cb_printer_name") else client_config.get("printer_name")
        if target_p == "Default Windows Printer":
            target_p = None

        from desktop.thermal_printer import print_receipt_silent, get_default_windows_printer
        from desktop.api_client import run_in_background

        def _task():
            return print_receipt_silent(
                receipt_text,
                printer_name=target_p,
                open_drawer=False,
                auto_cut=form_data.get("auto_cut", True),
                print_barcode=form_data.get("show_barcode", True),
                paper_size=form_data.get("paper_size", "80mm")
            )

        def _on_done(res):
            if not self.winfo_exists():
                return
            success, msg = res
            if success:
                messagebox.showinfo(
                    "Tes Cetak Berhasil",
                    f"Perintah cetak struk telah berhasil dikirim ke printer kasir thermal!\n\n"
                    f"• Status: {msg}\n"
                    f"• Ukuran Kertas: {form_data['paper_size']} ({form_data['col_width']} Kolom)\n"
                    f"• Printer Tujuan: {target_p or get_default_windows_printer() or 'Default Windows Printer'}\n\n"
                    "Silakan periksa kertas struk yang keluar dari printer fisik kasir Anda.",
                    parent=self
                )
            else:
                messagebox.showerror(
                    "Gagal Tes Cetak",
                    f"Gagal mengirim data cetak ke printer:\n{msg}",
                    parent=self
                )

        def _on_err(err):
            if self.winfo_exists():
                messagebox.showerror("Gagal Tes Cetak", f"Pengecualian saat mencetak:\n{err}", parent=self)

        run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)
