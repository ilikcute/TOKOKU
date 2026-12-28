import base64
import copy
import io
import re
import tkinter as tk
from tkinter import messagebox, ttk

from PIL import Image, ImageTk

from desktop.config import client_config, save_client_config
from desktop.design_system import (
    bind_readonly_combobox,
    clear_combobox_selection,
    create_text_input,
)
from desktop.locale_id import format_date_id, get_now_wib
from desktop.spacing import SP_0, SP_4, SP_8, SP_12, SP_16
from desktop.styles import (
    BG_INPUT_FIELD,
    BG_MODAL_CANVAS,
    BG_SURFACE_CARD,
    BORDER_CONTROL,
    BORDER_DEFAULT,
    BORDER_FOCUS,
    FONT_MONO_NAME,
    FONT_SIZE_BODY,
    FONT_SIZE_CAPTION,
    FONT_SIZE_H3,
    MODAL_MAX_HEIGHT_RATIO,
    TEXT_MUTED,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
    _get_monitor_for_window,
    center_window,
    font_px,
    scale_dpi,
)
import desktop.styles as _styles
from desktop.thermal_printer import (
    get_default_windows_printer,
    get_installed_windows_printers,
)
from desktop.views.button_helper import create_bordered_button, create_btn_primary
from desktop.views.modal_helper import ScrollableCardFrame, StandardModal

SAMPLE_TRX_NO = "TRX-20261228112607-1-2-163-30C8"
_BARCODE_TYPE_OPTIONS = ("QR Code (Direkomendasikan)", "Barcode Code-128 (1D)")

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
        "barcode_type": "qr",
        "auto_cut": True,
        "left_margin": 0,
    },
    "80mm": {
        "name": "Template Standar 80mm",
        "paper_size": "80mm",
        "col_width": 48,
        "store_name": "TOKOKU SUPERMARKET",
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
        "barcode_type": "qr",
        "auto_cut": True,
        "left_margin": 0,
    },
}


class ReceiptTemplateDialog(StandardModal):
    """
    StandardModal: Dialog Pengaturan Tampilan Nota Kasir Thermal (58mm & 80mm).
    Tanpa pita header, tanpa subjudul, tanpa LabelFrame/bingkai berlapis,
    satu tombol primary, dan satu area scroll auto-hide pada panel form.
    """

    def __init__(self, parent, on_saved=None):
        self.on_saved = on_saved

        eff_sw, eff_sh = self._resolve_screen_bounds(parent)
        dpi = max(1.0, float(_styles.DPI_SCALE))
        dlg_w = min(1120, max(960, int((eff_sw - scale_dpi(40)) / dpi)))
        dlg_h = min(900, int((eff_sh * MODAL_MAX_HEIGHT_RATIO) / dpi))

        super().__init__(
            parent,
            title="Pengaturan Tampilan Nota Kasir",
            width=dlg_w,
            height=dlg_h,
            resizable=True,
            scrollable=False,
        )

        # Load active config or default
        self.saved_templates = copy.deepcopy(client_config.get("receipt_templates", DEFAULT_RECEIPT_TEMPLATES))
        active_size = client_config.get("receipt_paper_size", "58mm")
        self.current_template = client_config.get(
            "active_receipt_template",
            self.saved_templates.get(active_size, DEFAULT_RECEIPT_TEMPLATES["58mm"]),
        )
        self._logo_photo = None
        self._barcode_photo = None

        self._build_ui()
        self._load_template_into_form(self.current_template)
        self._fit_dialog_geometry()
        self.after_idle(self._fit_dialog_geometry)

    @staticmethod
    def _resolve_screen_bounds(widget):
        try:
            _mx, _my, sw, sh = _get_monitor_for_window(widget)
        except Exception:
            sw, sh = 1366, 768
        try:
            tk_sw = int(widget.winfo_screenwidth())
            tk_sh = int(widget.winfo_screenheight())
            if tk_sw > 0:
                sw = min(sw, tk_sw)
            if tk_sh > 0:
                sh = min(sh, tk_sh)
        except Exception:
            pass
        return sw, sh

    def _fit_dialog_geometry(self):
        try:
            if not self.winfo_exists():
                return
            self.update_idletasks()
            eff_sw, eff_sh = self._resolve_screen_bounds(self)
            max_w = max(scale_dpi(640), eff_sw - scale_dpi(40))
            max_h = max(scale_dpi(420), int(eff_sh * MODAL_MAX_HEIGHT_RATIO))
            target_w = min(self.modal_width, max_w)
            ideal_h = self.modal_height
            if hasattr(self, "_left_scroll"):
                req_h = self._left_scroll.winfo_reqheight() + self.bottom_bar.winfo_reqheight() + scale_dpi(SP_16 * 2)
                ideal_h = max(scale_dpi(480), req_h)
            target_h = min(ideal_h, max_h)
            self.modal_width = target_w
            self.modal_height = target_h
            self.geometry(f"{target_w}x{target_h}")
            center_window(self, target_w, target_h, self.parent)
            if hasattr(self, "_left_scroll"):
                self._left_scroll._sync_scroll()
        except Exception:
            pass

    def _section_title(self, parent, text, *, top_pad=SP_12):
        if top_pad > SP_0:
            tk.Frame(parent, bg=BORDER_DEFAULT, height=1).pack(fill="x", pady=(top_pad, SP_8))
        tk.Label(
            parent,
            text=text,
            font=font_px(FONT_SIZE_H3, "bold"),
            fg=TEXT_PRIMARY,
            bg=BG_MODAL_CANVAS,
            anchor="w",
        ).pack(fill="x", pady=(SP_0, SP_8))

    def _field_label(self, parent, text):
        tk.Label(
            parent,
            text=text,
            font=font_px(FONT_SIZE_BODY, "bold"),
            fg=TEXT_PRIMARY,
            bg=BG_MODAL_CANVAS,
            anchor="w",
        ).pack(fill="x", pady=(SP_0, SP_4))

    def _build_ui(self):
        body_font = font_px(FONT_SIZE_BODY)
        bold_font = font_px(FONT_SIZE_BODY, "bold")
        mono_font = font_px(FONT_SIZE_CAPTION, family=FONT_MONO_NAME)
        self.option_add("*TCombobox*Listbox.font", body_font)

        st = ttk.Style(self)
        st.configure(
            "ReceiptTemplate.TCombobox",
            padding=[scale_dpi(SP_12), scale_dpi(SP_4)],
            font=body_font,
            fieldbackground=BG_INPUT_FIELD,
            background=BG_INPUT_FIELD,
            foreground=TEXT_PRIMARY,
            bordercolor=BORDER_CONTROL,
            lightcolor=BORDER_CONTROL,
            darkcolor=BORDER_CONTROL,
            arrowcolor=TEXT_PRIMARY,
            relief="flat",
            borderwidth=1,
        )
        st.map(
            "ReceiptTemplate.TCombobox",
            bordercolor=[("focus", BORDER_FOCUS), ("active", BORDER_FOCUS)],
            lightcolor=[("focus", BORDER_FOCUS), ("active", BORDER_FOCUS)],
            fieldbackground=[("readonly", BG_INPUT_FIELD)],
            selectbackground=[("readonly", BG_INPUT_FIELD)],
            selectforeground=[("readonly", TEXT_PRIMARY)],
            borderwidth=[("focus", 2), ("!focus", 1)],
        )
        st.configure(
            "ReceiptTemplate.TCheckbutton",
            background=BG_MODAL_CANVAS,
            foreground=TEXT_PRIMARY,
            font=body_font,
        )
        st.map(
            "ReceiptTemplate.TCheckbutton",
            background=[("active", BG_MODAL_CANVAS), ("disabled", BG_MODAL_CANVAS)],
            foreground=[("disabled", TEXT_MUTED)],
        )
        st.configure(
            "ReceiptTemplate.TSpinbox",
            padding=[scale_dpi(SP_8), scale_dpi(SP_4)],
            font=body_font,
            fieldbackground=BG_INPUT_FIELD,
            background=BG_SURFACE_CARD,
            foreground=TEXT_PRIMARY,
            bordercolor=BORDER_CONTROL,
            lightcolor=BORDER_CONTROL,
            darkcolor=BORDER_CONTROL,
            arrowcolor=TEXT_PRIMARY,
            relief="flat",
            borderwidth=1,
        )
        st.map(
            "ReceiptTemplate.TSpinbox",
            bordercolor=[("focus", BORDER_FOCUS), ("active", BORDER_FOCUS)],
            lightcolor=[("focus", BORDER_FOCUS), ("active", BORDER_FOCUS)],
        )

        # 1. FOOTER: Batal -> Tes Cetak -> Simpan (satu primary tunggal)
        self.btn_cancel.destroy()
        self.btn_save = create_btn_primary(
            self.bottom_bar, text="Simpan Pengaturan Nota", size="md", command=self._do_save
        )
        self._test_print_wrap, self.btn_test_print = create_bordered_button(
            self.bottom_bar, text="Tes Cetak ke Printer", command=self._do_test_print,
            variant="secondary", size="md",
        )
        self._cancel_wrap, self.btn_cancel = create_bordered_button(
            self.bottom_bar, text="Batal [Esc]", command=self.close_modal,
            variant="secondary", size="md",
        )
        self.btn_save.pack(side="right", padx=(SP_8, SP_0))
        self._test_print_wrap.pack(side="right", padx=(SP_8, SP_0))
        self._cancel_wrap.pack(side="right", padx=(SP_0, SP_0))
        self._sync_footer_order()

        # 2. MAIN SPLIT BODY (grid penuh sticky="nsew", weight=1)
        body = tk.Frame(self.card_container, bg=BG_MODAL_CANVAS)
        body.pack(fill="both", expand=True)
        body.rowconfigure(0, weight=1)
        body.columnconfigure(0, weight=1)
        body.columnconfigure(1, weight=0)
        self._body = body

        # --- PANEL KIRI: FORM (satu area scroll auto-hide, tanpa LabelFrame) ---
        self._left_scroll = ScrollableCardFrame(body, bg=BG_MODAL_CANVAS, border_width=0)
        self._left_scroll.outer_frame.grid(row=0, column=0, sticky="nsew", padx=(SP_0, SP_16))
        self.form_scrollbar = self._left_scroll.scrollbar
        form = tk.Frame(self._left_scroll, bg=BG_MODAL_CANVAS, padx=SP_4, pady=SP_0)
        form.pack(fill="both", expand=True)
        self.after_idle(lambda: self._left_scroll.canvas.yview_moveto(0.0) if self.winfo_exists() else None)

        def _grid_2col(parent, pady=(SP_0, SP_8)):
            g = tk.Frame(parent, bg=BG_MODAL_CANVAS)
            g.pack(fill="x", pady=pady)
            g.columnconfigure(0, weight=1, uniform="col2")
            g.columnconfigure(1, weight=1, uniform="col2")
            return g

        def _cell(parent, row, col, label_text, *, columnspan=1, pady=(SP_0, SP_8)):
            px = (SP_0, SP_0) if columnspan == 2 else ((SP_0, SP_8) if col == 0 else (SP_8, SP_0))
            c = tk.Frame(parent, bg=BG_MODAL_CANVAS)
            c.grid(row=row, column=col, columnspan=columnspan, sticky="ew", padx=px, pady=pady)
            self._field_label(c, label_text)
            return c

        # Seksi 1: Format Kertas & Printer
        self._section_title(form, "Format Kertas & Printer", top_pad=SP_0)
        g_paper = _grid_2col(form, pady=(SP_0, SP_4))

        c_paper = _cell(g_paper, 0, 0, "Format Kertas")
        self.cb_paper_size = ttk.Combobox(
            c_paper, state="readonly", font=body_font, style="ReceiptTemplate.TCombobox",
            values=[
                "80mm (Standar 48 Kolom - Lebar Penuh)",
                "80mm (Mode 42 Kolom - Epson TM-T82 / Buffer 42)",
                "58mm / 57mm (Lebar 32 Kolom - Mini Thermal / Bluetooth)",
            ],
        )
        self.cb_paper_size.pack(fill="x")
        self.cb_paper_size.bind("<<ComboboxSelected>>", self._on_paper_size_changed)
        bind_readonly_combobox(self.cb_paper_size)

        c_printer = _cell(g_paper, 0, 1, "Printer Thermal POS")
        installed_printers = get_installed_windows_printers()
        printers = installed_printers if installed_printers else ["Default Windows Printer"]
        self.cb_printer_name = ttk.Combobox(
            c_printer, state="readonly", font=body_font, style="ReceiptTemplate.TCombobox",
            values=printers,
        )
        curr_p = client_config.get("printer_name")
        def_p = get_default_windows_printer()
        if curr_p and curr_p in printers:
            self.cb_printer_name.set(curr_p)
        elif def_p and def_p in printers:
            self.cb_printer_name.set(def_p)
        elif printers:
            self.cb_printer_name.current(0)
        self.cb_printer_name.pack(fill="x")
        bind_readonly_combobox(self.cb_printer_name)

        self._field_label(form, "Spasi Margin Kiri")
        margin_box = tk.Frame(form, bg=BG_MODAL_CANVAS)
        margin_box.pack(fill="x", pady=(SP_0, SP_4))

        self.var_left_margin = tk.IntVar(value=0)
        self.spn_left_margin = ttk.Spinbox(
            margin_box, from_=0, to=8, width=4, textvariable=self.var_left_margin,
            style="ReceiptTemplate.TSpinbox", font=body_font, command=self._update_preview,
        )
        self.spn_left_margin.pack(side="left", padx=(SP_0, SP_4))
        self.spn_left_margin.bind("<KeyRelease>", lambda _e: self._update_preview())

        tk.Label(
            margin_box, text="spasi", font=body_font, fg=TEXT_SECONDARY, bg=BG_MODAL_CANVAS
        ).pack(side="left", padx=(SP_0, SP_12))

        for preset_lbl, preset_val in (
            ("Rata Tengah (3)", 3),
            ("Roll 80mm (5)", 5),
            ("Rata Kiri (0)", 0),
        ):
            p_wrap, _ = create_bordered_button(
                margin_box,
                text=preset_lbl,
                variant="secondary",
                size="sm",
                command=lambda v=preset_val: (self.var_left_margin.set(v), self._update_preview()),
            )
            p_wrap.pack(side="left", padx=(SP_0, SP_8))

        # Seksi 2: Identitas Toko & Header Nota
        self._section_title(form, "Identitas Toko & Header Nota")
        g_head = _grid_2col(form, pady=(SP_0, SP_4))

        w_name, self.ent_store_name = create_text_input(_cell(g_head, 0, 0, "Nama Toko (Baris 1)"), font=bold_font)
        w_name.pack(fill="x")
        self.ent_store_name.bind("<KeyRelease>", lambda _e: self._update_preview())

        w_phone, self.ent_phone = create_text_input(_cell(g_head, 0, 1, "No. Telp/WA (Baris 3)"), font=body_font)
        w_phone.pack(fill="x")
        self.ent_phone.bind("<KeyRelease>", lambda _e: self._update_preview())

        w_addr, self.ent_address = create_text_input(_cell(g_head, 1, 0, "Alamat (Baris 2)", pady=(SP_0, SP_4)), font=body_font)
        w_addr.pack(fill="x")
        self.ent_address.bind("<KeyRelease>", lambda _e: self._update_preview())

        w_npwp, self.ent_npwp = create_text_input(_cell(g_head, 1, 1, "NPWP Toko (Opsional)", pady=(SP_0, SP_4)), font=body_font)
        w_npwp.pack(fill="x")
        self.ent_npwp.bind("<KeyRelease>", lambda _e: self._update_preview())

        self.var_logo = tk.BooleanVar(value=True)
        self.var_trx_no = tk.BooleanVar(value=True)
        self.var_datetime = tk.BooleanVar(value=True)
        self.var_cashier = tk.BooleanVar(value=True)
        self.var_customer = tk.BooleanVar(value=True)

        chk_head = tk.Frame(form, bg=BG_MODAL_CANVAS)
        chk_head.pack(fill="x", pady=(SP_4, SP_4))
        for col_idx in range(3):
            chk_head.columnconfigure(col_idx, weight=1, uniform="chkh")
        for idx, (label, var) in enumerate((
            ("Logo Toko", self.var_logo),
            ("No. Struk", self.var_trx_no),
            ("Waktu Trx", self.var_datetime),
            ("Nama Kasir", self.var_cashier),
            ("Nama Pelanggan", self.var_customer),
        )):
            ttk.Checkbutton(
                chk_head, text=label, variable=var,
                style="ReceiptTemplate.TCheckbutton", command=self._update_preview,
            ).grid(row=idx // 3, column=idx % 3, sticky="w", pady=(SP_0, SP_4))

        # Seksi 3: Detail Item Belanja
        self._section_title(form, "Detail Item Belanja")
        self.var_item_code = tk.BooleanVar(value=False)
        self.var_item_discount = tk.BooleanVar(value=True)

        ttk.Checkbutton(
            form, text="Tampilkan Barcode / Kode PLU Barang",
            variable=self.var_item_code, style="ReceiptTemplate.TCheckbutton",
            command=self._update_preview,
        ).pack(anchor="w", pady=(SP_0, SP_4))
        ttk.Checkbutton(
            form, text="Tampilkan Rincian Diskon Promosi per Item",
            variable=self.var_item_discount, style="ReceiptTemplate.TCheckbutton",
            command=self._update_preview,
        ).pack(anchor="w", pady=(SP_0, SP_4))

        # Seksi 4: Footer & Opsi Cetak
        self._section_title(form, "Footer & Opsi Cetak")
        g_foot = _grid_2col(form, pady=(SP_0, SP_4))

        w_f1, self.ent_footer_1 = create_text_input(_cell(g_foot, 0, 0, "Pesan Baris 1"), font=body_font)
        w_f1.pack(fill="x")
        self.ent_footer_1.bind("<KeyRelease>", lambda _e: self._update_preview())

        w_f2, self.ent_footer_2 = create_text_input(_cell(g_foot, 0, 1, "Pesan Baris 2"), font=body_font)
        w_f2.pack(fill="x")
        self.ent_footer_2.bind("<KeyRelease>", lambda _e: self._update_preview())

        w_f3, self.ent_footer_3 = create_text_input(_cell(g_foot, 1, 0, "Pesan Baris 3", columnspan=2, pady=(SP_0, SP_4)), font=body_font)
        w_f3.pack(fill="x")
        self.ent_footer_3.bind("<KeyRelease>", lambda _e: self._update_preview())

        self.var_barcode = tk.BooleanVar(value=True)
        self.var_autocut = tk.BooleanVar(value=True)

        chk_ft = tk.Frame(form, bg=BG_MODAL_CANVAS)
        chk_ft.pack(fill="x", pady=(SP_4, SP_0))
        ttk.Checkbutton(
            chk_ft, text="Cetak Kode Transaksi",
            variable=self.var_barcode, style="ReceiptTemplate.TCheckbutton",
            command=self._on_barcode_toggle,
        ).pack(side="left", padx=(SP_0, SP_8))
        self.cb_barcode_type = ttk.Combobox(
            chk_ft,
            state="readonly",
            font=body_font,
            style="ReceiptTemplate.TCombobox",
            width=25,
            values=_BARCODE_TYPE_OPTIONS,
        )
        self.cb_barcode_type.current(0)
        self.cb_barcode_type.pack(side="left", padx=(SP_0, SP_12))
        self.cb_barcode_type.bind("<<ComboboxSelected>>", lambda _e: self._update_preview())
        bind_readonly_combobox(self.cb_barcode_type)
        ttk.Checkbutton(
            chk_ft, text="Auto-Cut Kertas",
            variable=self.var_autocut, style="ReceiptTemplate.TCheckbutton",
            command=self._update_preview,
        ).pack(side="left")

        # --- PANEL KANAN: PRATINJAU NOTA (tanpa pita warna, tanpa bingkai berlapis, tanpa scrollbar ganda) ---
        right_panel = tk.Frame(body, bg=BG_MODAL_CANVAS)
        right_panel.grid(row=0, column=1, sticky="nsew")
        self._right_panel = right_panel

        prev_head = tk.Frame(right_panel, bg=BG_MODAL_CANVAS)
        prev_head.pack(fill="x", pady=(SP_0, SP_8))

        tk.Label(
            prev_head, text="Pratinjau Nota",
            font=font_px(FONT_SIZE_H3, "bold"), fg=TEXT_PRIMARY, bg=BG_MODAL_CANVAS,
        ).pack(side="left")

        self.lbl_col_indicator = tk.Label(
            prev_head, text="58mm - 32 Kolom",
            font=font_px(FONT_SIZE_CAPTION), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD,
            padx=SP_8, pady=SP_4, relief="flat", bd=0,
            highlightthickness=1, highlightbackground=BORDER_DEFAULT,
        )
        self.lbl_col_indicator.pack(side="right")

        self.txt_preview = tk.Text(
            right_panel,
            font=mono_font,
            bg=BG_SURFACE_CARD,
            fg=TEXT_PRIMARY,
            wrap="none",
            relief="flat",
            bd=0,
            highlightthickness=1,
            highlightbackground=BORDER_DEFAULT,
            padx=SP_12,
            pady=SP_12,
            width=48,
        )
        self.txt_preview.pack(fill="both", expand=True)

    def _auto_center_margin(self):
        """Hitung margin optimal untuk centering di roll 80mm atau 58mm."""
        self.var_left_margin.set(0)

    def _sync_barcode_type_state(self):
        self.cb_barcode_type.configure(state="readonly" if self.var_barcode.get() else "disabled")
        clear_combobox_selection(self.cb_barcode_type)

    def _on_barcode_toggle(self):
        self._sync_barcode_type_state()
        self._update_preview()

    def _load_template_into_form(self, t):
        is_80mm = t.get("paper_size") == "80mm"
        col_w = int(t.get("col_width") or (48 if is_80mm else 32))
        if is_80mm:
            self.cb_paper_size.current(1 if col_w <= 42 else 0)
        else:
            self.cb_paper_size.current(2)

        # Prioritaskan profil toko stasiun dari client_config agar struk selaras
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
        b_type = (t.get("barcode_type") or "qr").strip().lower()
        self.cb_barcode_type.current(1 if b_type == "code128" else 0)
        self._sync_barcode_type_state()
        self.var_autocut.set(t.get("auto_cut", True))
        self.var_left_margin.set(t.get("left_margin", 0))

        clear_combobox_selection(self.cb_paper_size)
        clear_combobox_selection(self.cb_printer_name)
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

        now_dt = get_now_wib()
        sample_receipt = {
            "store_name": form_data.get("store_name"),
            "store_address": form_data.get("header_address"),
            "store_phone": form_data.get("header_phone"),
            "store_npwp": form_data.get("header_npwp"),
            "sale_number": SAMPLE_TRX_NO,
            "created_at": f"{format_date_id(now_dt)} {now_dt.strftime('%H.%M')} WIB",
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
            "payment_method": "CASH",
        }
        from desktop.receipt_formatter import ReceiptFormatter
        return ReceiptFormatter.format_sale_receipt(sample_receipt, template=form_data)

    def _update_preview(self):
        form_data = self._get_current_form_data()
        col_w = form_data["col_width"]
        margin_kiri = form_data["left_margin"]
        size_lbl = f"{form_data['paper_size']} - {col_w} Kolom" + (f" (+{margin_kiri} Spasi)" if margin_kiri > 0 else "")
        self.lbl_col_indicator.configure(text=size_lbl)

        receipt_text = self._generate_receipt_text_from_form()

        if self.var_barcode.get():
            pattern = re.compile(rf"\r?\n\s*\*{re.escape(SAMPLE_TRX_NO)}\*\s*$", re.MULTILINE)
            receipt_text = pattern.sub("", receipt_text)

        self.txt_preview.configure(
            state="normal",
            font=font_px(FONT_SIZE_CAPTION, family=FONT_MONO_NAME),
            width=max(32, col_w + margin_kiri),
        )
        self.txt_preview.delete("1.0", "end")
        self.txt_preview.tag_configure("center", justify="center")
        self.txt_preview.insert("1.0", receipt_text)

        if self.var_logo.get() and client_config.get("store_logo"):
            try:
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
                self._logo_photo = ImageTk.PhotoImage(logo_pil, master=self)
                self.txt_preview.insert("1.0", "\n")
                self.txt_preview.image_create("1.0", image=self._logo_photo)
                self.txt_preview.insert("1.0", "\n")
                self.txt_preview.tag_add("center", "1.0", "3.0")
            except Exception:
                pass

        if self.var_barcode.get():
            try:
                from desktop.utils.barcode_generator import generate_receipt_code_image
                barcode_pil, _ = generate_receipt_code_image(
                    SAMPLE_TRX_NO,
                    barcode_type=form_data["barcode_type"],
                    max_width_px=260 if form_data["paper_size"] == "80mm" else 200,
                    height=42,
                    show_text=True,
                    bg_color=BG_SURFACE_CARD,
                    fg_color=TEXT_PRIMARY,
                )
                self._barcode_photo = ImageTk.PhotoImage(barcode_pil, master=self)
                self.txt_preview.insert("end", "\n")
                bc_start = self.txt_preview.index("end-1c")
                self.txt_preview.image_create("end", image=self._barcode_photo)
                self.txt_preview.insert("end", "\n")
                self.txt_preview.tag_add("center", bc_start, "end")
            except Exception:
                self.txt_preview.insert("end", f"\n*{SAMPLE_TRX_NO}*\n", "center")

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
            return "".join(c for c in (val or "").strip() if ord(c) >= 32 or c in ("\n", "\t"))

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
            "barcode_type": "code128" if "Code-128" in self.cb_barcode_type.get() else "qr",
            "auto_cut": self.var_autocut.get(),
            "left_margin": val_margin,
        }

    def _do_save(self):
        form_data = self._get_current_form_data()
        size_key = form_data["paper_size"]

        if not form_data["store_name"]:
            messagebox.showwarning(
                "Validasi Gagal",
                "Nama Toko / Usaha pada nota wajib diisi!",
                parent=self,
            )
            return

        if form_data.get("header_npwp"):
            digits_only = re.sub(r"\D", "", form_data["header_npwp"])
            if len(digits_only) not in (15, 16):
                messagebox.showwarning(
                    "Format NPWP Tidak Valid",
                    "Format NPWP Toko harus terdiri dari 15 atau 16 digit angka!\n"
                    "(Contoh: 01.234.567.8-091.000)",
                    parent=self,
                )
                return

        if not hasattr(self, "saved_templates") or not isinstance(self.saved_templates, dict):
            self.saved_templates = copy.deepcopy(DEFAULT_RECEIPT_TEMPLATES)

        self.saved_templates[size_key] = form_data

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

        if not save_client_config(client_config):
            messagebox.showerror(
                "Gagal Menyimpan",
                "Gagal menyimpan konfigurasi template nota ke file station_config.json!\n\n"
                "Periksa hak akses tulis (write permissions) atau ruang penyimpanan disk komputer ini.",
                parent=self,
            )
            return

        messagebox.showinfo(
            "Template Tersimpan",
            f"Pengaturan tampilan nota [{size_key}] berhasil disimpan!\n\n"
            f"• Format Kertas: {size_key} ({form_data['col_width']} Kolom Karakter)\n"
            f"• Spasi Margin Kiri: {form_data['left_margin']} Spasi\n"
            f"• Kode Transaksi: {('Code-128 Standar (Scannable)' if form_data['barcode_type'] == 'code128' else 'QR Code (Scannable)') if form_data['show_barcode'] else 'Nonaktif'}\n"
            f"• Printer Aktif: {client_config.get('printer_name', 'Default Windows')}\n"
            f"• Nama Toko: {form_data['store_name']}\n\n"
            "Struk transaksi kasir POS selanjutnya akan otomatis dicetak menggunakan template ini.",
            parent=self,
        )

        if self.on_saved:
            self.on_saved(form_data)
        self.close_modal()

    def _do_test_print(self):
        if getattr(self, "_is_test_printing", False):
            return
        self._is_test_printing = True
        if getattr(self, "btn_test_print", None) and self.btn_test_print.winfo_exists():
            self.btn_test_print.configure(state="disabled", text="Mencetak...")
        form_data = self._get_current_form_data()
        receipt_text = self._generate_receipt_text_from_form()

        target_p = self.cb_printer_name.get().strip() if hasattr(self, "cb_printer_name") else client_config.get("printer_name")
        if target_p == "Default Windows Printer":
            target_p = None

        from desktop.thermal_printer import is_thermal_printer, print_receipt_silent
        from desktop.api_client import run_in_background

        if target_p and not is_thermal_printer(target_p):
            proceed = messagebox.askyesno(
                "Printer Tidak Sesuai Format Thermal",
                f"Printer '{target_p}' terdeteksi bukan printer thermal roll ({form_data['paper_size']}).\n"
                "Cetakan akan dikirim sebagai gambar GDI.\n\nLanjutkan tes cetak?",
                parent=self,
            )
            if not proceed:
                self._is_test_printing = False
                if self.winfo_exists() and getattr(self, "btn_test_print", None) and self.btn_test_print.winfo_exists():
                    self.btn_test_print.configure(state="normal", text="Tes Cetak ke Printer")
                return

        def _task():
            return print_receipt_silent(
                receipt_text,
                printer_name=target_p,
                open_drawer=False,
                auto_cut=form_data.get("auto_cut", True),
                print_barcode=form_data.get("show_barcode", True),
                paper_size=form_data.get("paper_size", "80mm"),
                barcode_type=form_data.get("barcode_type", "qr"),
                transaction_no=SAMPLE_TRX_NO,
            )

        def _reset_test_btn():
            self._is_test_printing = False
            if self.winfo_exists() and getattr(self, "btn_test_print", None) and self.btn_test_print.winfo_exists():
                self.btn_test_print.configure(state="normal", text="Tes Cetak ke Printer")

        def _on_done(res):
            _reset_test_btn()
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
                    parent=self,
                )
            else:
                messagebox.showerror(
                    "Gagal Tes Cetak",
                    f"Gagal mengirim data cetak ke printer:\n{msg}",
                    parent=self,
                )

        def _on_err(err):
            _reset_test_btn()
            if self.winfo_exists():
                messagebox.showerror("Gagal Tes Cetak", f"Pengecualian saat mencetak:\n{err}", parent=self)

        run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)
