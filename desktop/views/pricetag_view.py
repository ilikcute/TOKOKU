import tkinter as tk
from tkinter import ttk, messagebox
import customtkinter as ctk
from datetime import datetime
from desktop.locale_id import get_now_wib

from desktop.styles import (
    BG_DARK_TEAL,
    BG_ERROR,
    BG_INPUT_FIELD,
    BG_INPUT_MUTED,
    BG_MAIN,
    BG_MODAL_CARD,
    BG_STATUS_BAR,
    BG_SURFACE,
    BG_SURFACE_CARD,
    BG_WARNING,
    BORDER_DEFAULT,
    BORDER_FOCUS,
    COLOR_BLUE,
    COLOR_CYAN,
    COLOR_RED,
    COLOR_RED_HOVER,
    COLOR_SUCCESS,
    COLOR_WARNING,
    FONT_MONO_NAME,
    FONT_NAME,
    PRINT_BANNER_RED,
    PRINT_INK_BLACK,
    PRINT_LABEL_OUTLINE,
    PRINT_PAPER_WHITE,
    PRINT_PAPER_YELLOW,
    TEXT_MUTED,
    TEXT_ON_DARK,
    TEXT_PLACEHOLDER,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
    TEXT_TEAL_LIGHT,
    TEXT_WARNING,
    attach_focus_lifecycle,
    format_rupiah,
    get_zebra_tag,
    scale_dpi,
    setup_treeview_zebra_striping,
)
from desktop.design_system import (
    FONT_SECTION, FONT_BODY, FONT_LABEL, FONT_CAPTION, FONT_MICRO, FONT_EMPHASIS, FONT_SUB_SECTION, FONT_PAGE_TITLE,
    ds_search_entry, ds_filter_label, ds_filter_combobox
)
from desktop.spacing import SP_2, SP_4, SP_6, SP_8, SP_10, SP_12, SP_16, SP_24
from desktop.api_client import api_client, run_in_background
from desktop.config import (
    client_config, get_pricetag_member_discount_pct,
    hitung_harga_bayar as _hitung_harga_bayar,
    produk_kena_ppn as _produk_kena_ppn,
)
from desktop.views.pagination_helper import TablePaginator
from desktop.views.station_config_dialog import detect_installed_printers
from desktop.thermal_printer import (
    is_thermal_printer, get_default_windows_printer,
    print_pricetag_a4_sheet, print_pricetag_tspl,
    send_raw_to_printer, ESC_INIT, ESC_EMPHASIZE_ON, ESC_EMPHASIZE_OFF, GS_CUT_FULL
)
from desktop.views.button_helper import (
    UIButton, create_btn_primary, create_btn_success, create_btn_danger,
    create_btn_secondary, create_btn_outline, create_btn_add, create_btn_cancel
)
from desktop.views.modal_helper import StandardModal
from desktop.utils.barcode_generator import Code128Generator

# =============================================================================
# ⚡ PPN-001 (FASE 3): HARGA BAYAR KONSUMEN UNTUK LABEL HARGA RAK
# =============================================================================
# products.sell_price di database adalah harga EKSLUSIF PPN (belum termasuk PPN).
# Karena itu label harga rak WAJIB menampilkan harga yang benar-benar dibayar
# konsumen di kasir: harga jual + PPN, dan hanya untuk produk yang bertanda
# products.is_taxable = True.
# Helper ini TIDAK PERNAH mengubah data tersimpan — products.sell_price serta
# new_price/old_price pada antrean tetap EKSKLUSIF PPN; hanya angka yang
# ditampilkan/dicetak yang dikonversi.
#
# Aturan tersebut kini menjadi SUMBER TUNGGAL di desktop/config.py (diimpor di
# atas sebagai _produk_kena_ppn / _hitung_harga_bayar) dan dipakai bersama oleh
# layar kasir, struk, preview label, serta SEMUA jalur cetak label (thermal
# ESC/POS di berkas ini, TSPL, dan lembar A4 di desktop/thermal_printer.py),
# supaya tidak ada dua perhitungan harga yang saling menyimpang.


class DashedGridCell(tk.Canvas):
    """
    Sel Grid Lembar Kertas A4 dengan garis batas putus-putus (dashed grid line)
    di batas luar sel sebagai acuan pemotongan/pengguntingan antar label.
    Di dalam sel, Price Tag ditempatkan dengan batas garis lurus hitam solid (1px solid black border)
    dan memiliki jarak (padding) dari garis potong.
    """
    def __init__(self, parent, bg=PRINT_PAPER_WHITE, card_bg=PRINT_PAPER_WHITE, width=95, height=94, cell_pad=2, outline=PRINT_LABEL_OUTLINE, dash=(4, 3), **kwargs):
        super().__init__(parent, bg=bg, width=width, height=height, highlightthickness=0, **kwargs)
        self.cell_pad = cell_pad
        self.outline = outline
        self.dash = dash
        self.grid_rect = self.create_rectangle(0, 0, width - 1, height - 1, dash=dash, outline=outline, width=1)
        self.card_frame = tk.Frame(self, bg=card_bg, relief="solid", bd=1)
        self.win = self.create_window(
            (cell_pad, cell_pad),
            window=self.card_frame,
            anchor="nw",
            width=max(10, width - (2 * cell_pad)),
            height=max(10, height - (2 * cell_pad))
        )
        self.body = self.card_frame
        self.bind("<Configure>", self._on_configure)

    def _on_configure(self, event):
        w, h = max(10, event.width), max(10, event.height)
        self.coords(self.grid_rect, 0, 0, w - 1, h - 1)
        pad = self.cell_pad
        self.coords(self.win, pad, pad)
        self.itemconfigure(self.win, width=max(6, w - (2 * pad)), height=max(6, h - (2 * pad)))

DashedCard = DashedGridCell


class PriceTagView(tk.Frame):
    """
    Modul Cetak Price Tag (Label Harga Rak Barang Minimarket & Supermarket)
    Menyediakan Antrean Perubahan Harga, Tambah Label Manual, Preview Visual Label Rak, & Cetak.
    """
    def __init__(self, parent, main_app):
        super().__init__(parent, bg=BG_MAIN)
        self.main_app = main_app
        self.queues = []
        self.products = []
        self.promotions = []
        self.customers = []
        self.selected_item = None
        # ⚡ PPN-001 (FASE 3): tarif PPN efektif dari server untuk label rak.
        # Default 0.0 = PPN tidak aktif -> seluruh tampilan tidak berubah sama sekali.
        self.ppn_rate = 0.0

        self._build_ui()
        # Ambil tarif PPN sekali secara asinkron (harga jual produk eksklusif PPN)
        self._load_ppn_config()

    def _build_ui(self):
        container = tk.Frame(self, bg=BG_MAIN, padx=SP_16, pady=10)
        container.pack(fill="both", expand=True)

        # 1. HEADER TITLE BAR
        header = ctk.CTkFrame(container, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        header.pack(fill="x", pady=(0, 8))

        title_box = tk.Frame(header, bg=BG_SURFACE_CARD)
        title_box.pack(side="left", padx=16, pady=10)

        tk.Label(
            title_box, text="CETAK PRICE TAG (LABEL HARGA RAK BARANG)",
            font=FONT_SECTION, fg=COLOR_CYAN, bg=BG_SURFACE_CARD
        ).pack(anchor="w")

        tk.Label(
            title_box, text="Pencetakan Label Rak Toko untuk Display Barang & Informasi Harga Konsumen",
            font=FONT_CAPTION, fg=TEXT_MUTED, bg=BG_SURFACE_CARD
        ).pack(anchor="w")

        act_frame = tk.Frame(header, bg=BG_SURFACE_CARD)
        act_frame.pack(side="right", padx=16, pady=10)

        btn_add_manual = create_btn_add(
            act_frame, text="Tambah Produk Manual", command=self._open_add_manual_dialog
        )
        btn_add_manual.pack(side="left", padx=4)

        btn_clear_done = create_btn_secondary(
            act_frame, text="Bersihkan Selesai", command=self._clear_completed
        )
        btn_clear_done.pack(side="left", padx=4)

        btn_ref = create_btn_secondary(
            act_frame, text="Segarkan", command=self.load_data
        )
        btn_ref.pack(side="left", padx=4)

        # 2. MAIN BODY (GRID SPLIT: LEFT ITEM TABLE & RIGHT PREVIEW/PRINT PANEL)
        body_split = tk.Frame(container, bg=BG_MAIN)
        body_split.pack(fill="both", expand=True)
        body_split.rowconfigure(0, weight=1)
        body_split.columnconfigure(0, weight=1, minsize=480)
        body_split.columnconfigure(1, weight=1, minsize=420)

        # === LEFT PANEL: TABLE & FILTER ===
        left_card = ctk.CTkFrame(body_split, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        left_card.grid(row=0, column=0, sticky="nsew", padx=(0, 8))

        # Filter Bar
        filter_bar = tk.Frame(left_card, bg=BG_SURFACE_CARD, padx=12, pady=8)
        filter_bar.pack(fill="x")

        ds_filter_label(filter_bar, text="Cari:").pack(side="left", padx=(0, 4))
        self.ent_search = ds_search_entry(
            filter_bar, placeholder="Filter barcode / nama...", width=160,
            on_change=self._on_search_key
        )
        self.ent_search.pack(side="left", padx=(0, 8))

        ds_filter_label(filter_bar, text="Status:").pack(side="left", padx=(0, 4))
        self.cb_status_filter = ds_filter_combobox(
            filter_bar,
            values=["Semua Antrean", "PENDING (Belum Dicetak)", "PRINTED (Sudah Dicetak)"],
            width=20,
            on_select=lambda: self.load_data(reset_page=True)
        )
        self.cb_status_filter.current(0)
        self.cb_status_filter.pack(side="left")

        # Bottom Selection Controls (Dipack di bottom terlebih dahulu)
        sel_bar = tk.Frame(left_card, bg=BG_SURFACE_CARD, padx=12, pady=4)
        sel_bar.pack(fill="x", side="bottom")

        btn_sel_all = create_btn_outline(
            sel_bar, text="Pilih Semua", size="sm", command=self._select_all
        )
        btn_sel_all.pack(side="left", padx=(0, 4))

        btn_desel = create_btn_cancel(
            sel_bar, text="Batal Pilihan", size="sm", command=self._deselect_all, variant="outline"
        )
        btn_desel.pack(side="left", padx=(0, 4))

        self.btn_del_sel = create_btn_danger(
            sel_bar, text="Hapus Antrean Terpilih", size="sm", command=self._delete_selected_queue
        )
        self.btn_del_sel.pack(side="right")
        self.btn_del_sel.configure(state="disabled")

        # Pagination Bar (Dipack di bottom sebelum tabel mengembang)
        self.paginator = TablePaginator(left_card, lambda: self.load_data(reset_page=False), page_size=25, bg=BG_SURFACE_CARD, fg=TEXT_PRIMARY)
        self.paginator.pack(fill="x", side="bottom", padx=12, pady=(0, 4))

        # Table Box (Mengisi sisa area)
        table_box = tk.Frame(left_card, bg=BG_SURFACE)
        table_box.pack(fill="both", expand=True, padx=12, pady=(0, 4))

        cols = ("no", "barcode", "name", "old_price", "new_price", "status")
        self.tree = ttk.Treeview(table_box, columns=cols, show="headings", selectmode="extended", height=13)
        self.tree.heading("no", text="No.")
        self.tree.heading("barcode", text="Barcode")
        self.tree.heading("name", text="Nama Produk")
        self.tree.heading("old_price", text="Harga Lama")
        self.tree.heading("new_price", text="Harga Rak Baru")
        self.tree.heading("status", text="Status Cetak")

        self.tree.column("no", width=32, anchor="center")
        self.tree.column("barcode", width=105, anchor="w")
        self.tree.column("name", width=150, anchor="w")
        self.tree.column("old_price", width=90, anchor="e")
        self.tree.column("new_price", width=100, anchor="e")
        self.tree.column("status", width=85, anchor="center")

        scroll_y = ttk.Scrollbar(table_box, orient="vertical", command=self.tree.yview)
        scroll_x = ttk.Scrollbar(table_box, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=scroll_y.set, xscrollcommand=scroll_x.set)

        scroll_x.pack(side="bottom", fill="x")
        self.tree.pack(side="left", fill="both", expand=True)
        scroll_y.pack(side="right", fill="y")
        setup_treeview_zebra_striping(self.tree)
        self.tree.bind("<<TreeviewSelect>>", self._on_tree_selected)

        # === RIGHT PANEL: LIVE SHELF TAG PREVIEW & PRINT STUDIO ===
        right_card = ctk.CTkFrame(body_split, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        right_card.grid(row=0, column=1, sticky="nsew", padx=(8, 0))

        right_content = tk.Frame(right_card, bg=BG_SURFACE_CARD, padx=10, pady=8)
        right_content.pack(fill="both", expand=True)

        # 1. Title Header (Top)
        tk.Label(
            right_content, text="PRATINJAU HASIL CETAK DI KERTAS (REAL PREVIEW)",
            font=FONT_LABEL, fg=COLOR_CYAN, bg=BG_SURFACE_CARD
        ).pack(side="top", anchor="w", pady=(0, 4))

        # 2. BIG PRINT BUTTON (DOCKED AT BOTTOM FIRST TO NEVER BE CUT OFF)
        self.btn_print = create_btn_primary(
            right_content, text="CETAK LABEL HARGA RAK", size="md", command=self._do_print_selected
        )
        self.btn_print.pack(side="bottom", fill="x", pady=(4, 0))
        self.btn_print.configure(state="disabled")

        # 3. PRINT CONFIGURATION SECTION (DOCKED DIRECTLY ABOVE PRINT BUTTON)
        cfg_box = ctk.CTkFrame(right_content, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        cfg_box.pack(side="bottom", fill="x", pady=(4, 2))

        cfg_inner = tk.Frame(cfg_box, bg=BG_SURFACE_CARD, padx=8, pady=4)
        cfg_inner.pack(fill="x")

        # Row 1: Tipe Desain Label Price Tag
        row1 = tk.Frame(cfg_inner, bg=BG_SURFACE_CARD)
        row1.pack(fill="x", pady=(0, 2))
        tk.Label(row1, text="Tipe Desain Label Price Tag:", font=FONT_LABEL, fg=TEXT_MUTED, bg=BG_SURFACE_CARD).pack(anchor="w")
        self.cb_tag_style = ttk.Combobox(
            row1, values=[
                "Label PROMOSI KUNING (Harga Coret, Member & Periode)",
                "Label STANDAR PUTIH (Harga Reguler Ritel)"
            ],
            state="readonly"
        )
        self.cb_tag_style.current(0)
        self.cb_tag_style.pack(fill="x", pady=(1, 0), ipady=1)
        self.cb_tag_style.bind("<<ComboboxSelected>>", self._on_paper_format_changed)

        # Pre-detect default printer and type
        printers, def_printer = detect_installed_printers()
        target_def = def_printer if def_printer in printers else (printers[0] if printers else "")

        # Row 2: Ukuran & Format Layout Kertas
        row2 = tk.Frame(cfg_inner, bg=BG_SURFACE_CARD)
        row2.pack(fill="x", pady=(0, 2))
        tk.Label(row2, text="Ukuran & Format Layout Kertas:", font=FONT_LABEL, fg=TEXT_MUTED, bg=BG_SURFACE_CARD).pack(anchor="w")
        self.cb_paper_format = ttk.Combobox(
            row2, values=[
                "Kertas A4 (Grid 6 Kolom - Garis Potong)",
                "Kertas Stiker A4 (Grid 3 Kolom - 24 Label)",
                "Struk Kasir Thermal Roll (58/80 mm)",
                "Label Rak Standar (70 x 35 mm)",
                "Label Rak Mini (40 x 30 mm)"
            ],
            state="readonly"
        )
        # Smart selection: Jika default printer adalah thermal (e.g. TM-T82), defaultkan ke Thermal Roll
        if is_thermal_printer(target_def):
            self.cb_paper_format.set("Struk Kasir Thermal Roll (58/80 mm)")
        else:
            self.cb_paper_format.set("Kertas A4 (Grid 6 Kolom - Garis Potong)")
        self.cb_paper_format.pack(fill="x", pady=(1, 0), ipady=1)
        self.cb_paper_format.bind("<<ComboboxSelected>>", self._on_paper_format_changed)

        # Row 3: Target Printer (Left) + Quantity of Copies (Right) side-by-side
        row3 = tk.Frame(cfg_inner, bg=BG_SURFACE_CARD)
        row3.pack(fill="x", pady=(0, 1))

        col_prt = tk.Frame(row3, bg=BG_SURFACE_CARD)
        col_prt.pack(side="left", fill="x", expand=True, padx=(0, 6))
        tk.Label(col_prt, text="Printer Tujuan:", font=FONT_LABEL, fg=TEXT_MUTED, bg=BG_SURFACE_CARD).pack(anchor="w")
        self.cb_target_printer = ttk.Combobox(col_prt, values=printers, state="readonly")
        if target_def:
            self.cb_target_printer.set(target_def)
        self.cb_target_printer.pack(fill="x", pady=(1, 0), ipady=1)
        self.cb_target_printer.bind("<<ComboboxSelected>>", self._on_target_printer_changed)

        col_cpy = tk.Frame(row3, bg=BG_SURFACE_CARD)
        col_cpy.pack(side="right")
        tk.Label(col_cpy, text="Salinan:", font=FONT_LABEL, fg=TEXT_MUTED, bg=BG_SURFACE_CARD).pack(anchor="w")
        self.ent_copies = ctk.CTkEntry(
            col_cpy, font=FONT_LABEL, fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY,
            border_color=BORDER_DEFAULT, corner_radius=4, height=24, width=50, justify="center"
        )
        self.ent_copies.insert(0, "1")
        self.ent_copies.pack(pady=(1, 0))
        attach_focus_lifecycle(self.ent_copies)

        # Indicator Status Kecocokan Printer & Kertas
        self.lbl_printer_paper_hint = tk.Label(
            cfg_inner, text="", font=FONT_MICRO, bg=BG_SURFACE_CARD, anchor="w"
        )
        self.lbl_printer_paper_hint.pack(fill="x", pady=(2, 1))
        self._update_printer_paper_hint()

        # 4. SIMULATED PAPER WORKSPACE & SHEET CONTAINER (EXPANDABLE IN MIDDLE)
        self.paper_workspace = tk.Frame(right_content, bg=BORDER_DEFAULT, relief="solid", bd=1, padx=6, pady=6)
        self.paper_workspace.pack(side="top", fill="both", expand=True, pady=(0, 4))

        # Sheet Pagination Toolbar (Pages: |< < [ 1 ] > >|) at bottom of workspace
        self.sheet_footer = tk.Frame(self.paper_workspace, bg=BG_STATUS_BAR, relief="solid", bd=1, padx=4, pady=2)
        self.sheet_footer.pack(side="bottom", fill="x", pady=(3, 0))

        tk.Label(
            self.sheet_footer, text="Pages: ", font=FONT_MICRO,
            fg=TEXT_MUTED, bg=BG_STATUS_BAR
        ).pack(side="left")

        for icon in ["|◀", "◀"]:
            tk.Label(self.sheet_footer, text=icon, font=FONT_MICRO, fg=TEXT_PLACEHOLDER, bg=BG_SURFACE_CARD, relief="solid", bd=1, padx=SP_4).pack(side="left", padx=SP_2)

        self.lbl_page_indicator = tk.Label(
            self.sheet_footer, text=" 1 / 1 ", font=FONT_MICRO,
            fg=TEXT_PRIMARY, bg=BG_SURFACE_CARD, relief="solid", bd=1, padx=6
        )
        self.lbl_page_indicator.pack(side="left", padx=2)

        for icon in ["▶", "▶|"]:
            tk.Label(self.sheet_footer, text=icon, font=FONT_MICRO, fg=TEXT_PLACEHOLDER, bg=BG_SURFACE_CARD, relief="solid", bd=1, padx=SP_4).pack(side="left", padx=SP_2)

        self.lbl_paper_summary = tk.Label(
            self.sheet_footer, text="24 Label/Lembar", font=FONT_MICRO,
            fg=TEXT_PLACEHOLDER, bg=BG_STATUS_BAR
        )
        self.lbl_paper_summary.pack(side="right")

        # Sheet Canvas Container (White Paper Page)
        self.sheet_container = tk.Frame(self.paper_workspace, bg=BG_SURFACE_CARD, relief="solid", bd=1, padx=4, pady=4)
        self.sheet_container.pack(side="top", fill="both", expand=True)

        # Header Info on Sheet
        self.sheet_header = tk.Frame(self.sheet_container, bg=BG_SURFACE_CARD)
        self.sheet_header.pack(side="top", fill="x", pady=(0, 3))

        self.lbl_sheet_title = tk.Label(
            self.sheet_header, text="KERTAS A4 - GRID 3 KOLOM",
            font=FONT_MICRO, fg=TEXT_PLACEHOLDER, bg=BG_SURFACE_CARD
        )
        self.lbl_sheet_title.pack(side="left")

        self.lbl_sheet_store = tk.Label(
            self.sheet_header, text=client_config.get("store_name", "TOKOKU").upper(),
            font=FONT_MICRO, fg=BG_DARK_TEAL, bg=TEXT_TEAL_LIGHT, padx=4, pady=1
        )
        self.lbl_sheet_store.pack(side="right")

        # Scrollable Canvas for Price Tag items inside the sheet
        self.preview_canvas = tk.Canvas(self.sheet_container, bg=BG_SURFACE_CARD, highlightthickness=0)
        self.preview_scroll = ttk.Scrollbar(self.sheet_container, orient="vertical", command=self.preview_canvas.yview)

        self.tags_grid_frame = tk.Frame(self.preview_canvas, bg=BG_SURFACE_CARD)
        self.tags_grid_frame.bind(
            "<Configure>",
            lambda e: self.preview_canvas.configure(scrollregion=self.preview_canvas.bbox("all"))
        )
        self.preview_canvas_win = self.preview_canvas.create_window((0, 0), window=self.tags_grid_frame, anchor="nw")

        def _on_pcanvas_config(event):
            self.preview_canvas.itemconfig(self.preview_canvas_win, width=event.width)

        self.preview_canvas.bind("<Configure>", _on_pcanvas_config)
        self.preview_canvas.configure(yscrollcommand=self.preview_scroll.set)

        self.preview_scroll.pack(side="right", fill="y")
        self.preview_canvas.pack(side="left", fill="both", expand=True)

        def _on_mousewheel(event):
            if self.preview_canvas.winfo_exists():
                self.preview_canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")

        self.preview_canvas.bind("<Enter>", lambda e: self.preview_canvas.bind_all("<MouseWheel>", _on_mousewheel))
        self.preview_canvas.bind("<Leave>", lambda e: self.preview_canvas.unbind_all("<MouseWheel>"))
        self.tags_grid_frame.bind("<Enter>", lambda e: self.preview_canvas.bind_all("<MouseWheel>", _on_mousewheel))
        self.tags_grid_frame.bind("<Leave>", lambda e: self.preview_canvas.unbind_all("<MouseWheel>"))

        self._preview_barcode_photos = []


    def _on_search_key(self, event=None):
        keysym = getattr(event, "keysym", "") if event is not None else ""
        if keysym in ("Return", "Up", "Down"):
            return
        if getattr(self, "_tag_search_job", None) is not None:
            try:
                self.after_cancel(self._tag_search_job)
            except Exception:
                pass
        q = self.ent_search.get().strip()
        self._tag_search_job = self.after(320, lambda: self._do_tag_search(q))

    def _do_tag_search(self, q):
        try:
            self.after_cancel(self._tag_search_job)
        except Exception:
            pass
        self._tag_search_job = None
        self.load_data(reset_page=True)

    def load_data(self, reset_page=True):
        if getattr(self, "_tag_loading", False):
            return
        self._tag_loading = True
        self.paginator.set_loading(True)
        if reset_page:
            self.paginator.current_page = 1

        q = self.ent_search.get().strip() or None
        st_filter = self.cb_status_filter.get()
        if "PENDING" in st_filter:
            status = "PENDING"
        elif "PRINTED" in st_filter:
            status = "PRINTED"
        else:
            status = None
        page = self.paginator.current_page
        eff_limit = None if self.paginator.current_page_size_str == "Semua" else self.paginator.page_size

        def _fetch():
            st_id = client_config.get("store_id")
            page_dict = api_client.get_price_tag_queue(
                status=status, q=q, page=page, limit=eff_limit, store_id=st_id
            ) or {}
            promos = api_client.get_promotions() or []
            # ⚡ Ringkasan tier tanpa membocorkan NIK / PII pelanggan
            tier_info = api_client.get_customer_tiers_summary() or {}
            has_members = bool(tier_info.get("has_active_members", True))
            customers = [{}] if has_members else []
            return page_dict, promos, customers

        def _update_ui(res):
            self._tag_loading = False
            if not self.winfo_exists():
                return
            self.paginator.set_loading(False)
            page_dict, promos, customers = res
            self.products = []
            self.promotions = promos
            self.customers = customers
            if isinstance(page_dict, dict):
                self.queues = page_dict.get("items") or []
                self.total_count = page_dict.get("total_count") or len(self.queues)
            elif isinstance(page_dict, list):
                self.queues = page_dict
                self.total_count = len(self.queues)
            else:
                self.queues = []
                self.total_count = 0
            self._render_table()
            if self.queues:
                self._update_mockup(self.queues[0])
            else:
                self._render_paper_preview()

        def _on_error(err):
            self._tag_loading = False
            if not self.winfo_exists():
                return
            try:
                self.paginator.set_loading(False)
            except Exception:
                pass
            messagebox.showerror("Error", f"Gagal memuat antrean price tag: {err}", parent=self)

        run_in_background(_fetch, on_done=_update_ui, on_error=_on_error, root=self)

    def _render_table(self):
        for row in self.tree.get_children():
            self.tree.delete(row)

        if self.paginator.current_page_size_str == "Semua":
            base_num = 0
        else:
            base_num = (self.paginator.current_page - 1) * self.paginator.page_size

        for idx, item in enumerate(self.queues):
            status_badge = "Menunggu" if item.get("status") == "PENDING" else "Selesai Dicetak"
            self.tree.insert("", "end", iid=str(item["id"]), values=(
                base_num + idx + 1,
                item.get("barcode", "-"),
                item.get("product_name", "-"),
                format_rupiah(item.get("old_price", 0)),
                format_rupiah(item.get("new_price", 0)),
                status_badge
            ), tags=(get_zebra_tag(idx),))
        self.paginator.update_pagination(getattr(self, "total_count", len(self.queues)))
        self._update_selection_buttons()

    def _update_selection_buttons(self):
        has_sel = bool(self.tree.selection())
        st = "normal" if has_sel else "disabled"
        if hasattr(self, "btn_del_sel") and self.btn_del_sel.winfo_exists():
            self.btn_del_sel.configure(state=st)
        if hasattr(self, "btn_print") and self.btn_print.winfo_exists():
            self.btn_print.configure(state=st)

    def _on_tree_selected(self, event=None):
        self._update_selection_buttons()
        sel = self.tree.selection()
        if not sel:
            return
        first_id = int(sel[0])
        item = next((q for q in self.queues if q["id"] == first_id), None)
        if item:
            self._update_mockup(item)

    def _update_printer_paper_hint(self):
        """Memperbarui teks & warna indikator kesesuaian antara printer tujuan dengan jenis kertas."""
        if not hasattr(self, "lbl_printer_paper_hint"):
            return
        printer_name = (self.cb_target_printer.get() or "").strip()
        if not printer_name or printer_name == "Default Printer":
            printer_name = get_default_windows_printer() or "Default Printer"
        format_name = self.cb_paper_format.get()

        is_thermal_p = is_thermal_printer(printer_name)
        is_a4 = "A4" in format_name
        is_roll = "Thermal" in format_name or "Roll" in format_name

        if is_a4 and is_thermal_p:
            self.lbl_printer_paper_hint.configure(
                text="Kertas A4 TIDAK SESUAI untuk Printer Thermal kasir (80/58mm)!",
                fg=COLOR_RED
            )
        elif is_roll and is_thermal_p:
            self.lbl_printer_paper_hint.configure(
                text=f"Sesuai: {printer_name} (Thermal Roll 80/58mm)",
                fg=COLOR_SUCCESS
            )
        elif is_a4 and not is_thermal_p:
            self.lbl_printer_paper_hint.configure(
                text=f"Sesuai: {printer_name} (Kertas Lembar A4)",
                fg=COLOR_BLUE
            )
        elif is_roll and not is_thermal_p:
            self.lbl_printer_paper_hint.configure(
                text=f"ℹ Info: Format Struk Thermal dipilih pada {printer_name}",
                fg=COLOR_WARNING
            )
        else:
            self.lbl_printer_paper_hint.configure(
                text=f"Printer: {printer_name}",
                fg=TEXT_MUTED
            )

    def _on_target_printer_changed(self, event=None):
        """Menangani pergantian printer tujuan dari dropdown & konfirmasi penyesuaian format kertas."""
        printer_name = (self.cb_target_printer.get() or "").strip()
        format_name = self.cb_paper_format.get()
        is_thermal_p = is_thermal_printer(printer_name)
        is_a4 = "A4" in format_name
        is_roll = "Thermal" in format_name or "Roll" in format_name

        if is_thermal_p and is_a4:
            if messagebox.askyesno(
                "Sesuaikan Format Kertas",
                f"Printer '{printer_name}' adalah printer kasir thermal roll (80 mm / 58 mm).\n\n"
                f"Printer thermal kasir tidak dapat memuat kertas lembaran A4.\n\n"
                f"Apakah Anda ingin otomatis mengubah format kertas ke:\n"
                f"' Struk Kasir Thermal Roll (58/80 mm)'?",
                parent=self
            ):
                self.cb_paper_format.set("Struk Kasir Thermal Roll (58/80 mm)")
                self._render_paper_preview()

        elif not is_thermal_p and is_roll and printer_name not in ["Default Printer", ""]:
            if messagebox.askyesno(
                "Sesuaikan Format Kertas",
                f"Printer '{printer_name}' terdeteksi sebagai printer standar / kantor (bukan thermal roll).\n\n"
                f"Apakah Anda ingin mengubah format kertas ke:\n"
                f"' Kertas A4 (Grid 6 Kolom - Garis Potong)'?",
                parent=self
            ):
                self.cb_paper_format.set("Kertas A4 (Grid 6 Kolom - Garis Potong)")
                self._render_paper_preview()

        self._update_printer_paper_hint()

    def _on_paper_format_changed(self, event=None):
        fmt = self.cb_paper_format.get()
        is_a4 = "A4" in fmt
        curr_printer = (self.cb_target_printer.get() or "").strip()

        # Smart switch printer otomatis jika format bertentangan dengan tipe printer
        if is_a4 and is_thermal_printer(curr_printer):
            installed = detect_installed_printers() or []
            office_prt = next((p for p in installed if not is_thermal_printer(p) and p not in ["Default Printer", "Default Windows Printer"]), None)
            if office_prt:
                self.cb_target_printer.set(office_prt)
        elif ("Thermal" in fmt or "Roll" in fmt) and not is_thermal_printer(curr_printer):
            installed = detect_installed_printers() or []
            thermal_prt = next((p for p in installed if is_thermal_printer(p)), None)
            if thermal_prt:
                self.cb_target_printer.set(thermal_prt)

        self._update_printer_paper_hint()
        self._render_paper_preview()

    def _update_mockup(self, item=None):
        if item is not None:
            self.selected_item = item
        self._render_paper_preview()

    def _render_paper_preview(self):
        if not hasattr(self, "tags_grid_frame"):
            return

        for widget in self.tags_grid_frame.winfo_children():
            widget.destroy()

        self._preview_barcode_photos.clear()
        fmt = self.cb_paper_format.get()
        now_date_str = get_now_wib().strftime("%d-%b-%Y")

        # Determine items to display in preview
        sel = self.tree.selection()
        if sel:
            selected_ids = [int(iid) for iid in sel]
            display_items = [q for q in self.queues if q["id"] in selected_ids]
        elif self.selected_item:
            display_items = [self.selected_item]
        elif self.queues:
            display_items = self.queues[:3]
        else:
            display_items = [{
                "id": 0,
                "product_name": "NIU GREEN TEA ORIGINAL 450ML",
                "barcode": "0001044",
                "new_price": 6500
            }]

        if hasattr(self, "preview_canvas"):
            self.preview_canvas.yview_moveto(0.0)

        if "A4" in fmt:
            is_6_col = "3" not in fmt
            num_cols = 6 if is_6_col else 3
            if is_6_col:
                self.lbl_sheet_title.configure(text="LEMBAR KERTAS A4 (GRID 6 KOLOM - GARIS POTONG)")
                self.lbl_paper_summary.configure(text="Grid 6 Kolom (±54 Label/Lembar)")
            else:
                self.lbl_sheet_title.configure(text="LEMBAR KERTAS A4 (24 LABEL - GRID 3 KOLOM)")
                self.lbl_paper_summary.configure(text="24 Label/Lembar (3x8)")

            self.tags_grid_frame.configure(bg=BG_SURFACE_CARD)
            if hasattr(self, "preview_canvas"):
                self.preview_canvas.configure(bg=BG_SURFACE_CARD)

            # Setup columns
            for c in range(num_cols):
                self.tags_grid_frame.columnconfigure(c, weight=1, uniform="a4previewcol")

            # Banner / info panduan potong
            guide_lbl = tk.Label(
                self.tags_grid_frame,
                text="- - - - - Garis bantu putus-putus sebagai acuan pengguntingan label - - - - -",
                font=FONT_MICRO, fg=TEXT_MUTED, bg=BG_SURFACE_CARD
            )
            guide_lbl.grid(row=0, column=0, columnspan=num_cols, pady=(0, 4), sticky="ew")

            # Ensure we show sample tags in the top row like user's sample
            tags_to_show = list(display_items)
            # Add remaining items from queue if available up to num_cols
            if self.queues:
                for q in self.queues:
                    if len(tags_to_show) >= num_cols:
                        break
                    if q not in tags_to_show:
                        tags_to_show.append(q)

            # If still less than num_cols, replicate first item
            if tags_to_show:
                while len(tags_to_show) < num_cols:
                    tags_to_show.append(tags_to_show[0])
            else:
                tags_to_show = [display_items[0]] * num_cols

            for col_idx, item in enumerate(tags_to_show[:num_cols]):
                card = self._build_single_price_tag_card(
                    self.tags_grid_frame, item, now_date_str,
                    is_compact=True, is_6_col=is_6_col
                )
                card.grid(row=1, column=col_idx, padx=1, pady=1, sticky="nsew")

            # Blank spacer simulating rest of A4 page
            spacer = tk.Frame(self.tags_grid_frame, bg=BG_SURFACE_CARD, height=60)
            spacer.grid(row=2, column=0, columnspan=num_cols, sticky="nsew", pady=6)

        elif "Thermal" in fmt:
            self.lbl_sheet_title.configure(text="ROLL KERTAS THERMAL KASIR (58/80 mm)")
            self.lbl_paper_summary.configure(text=f"{len(display_items)} Label di Antrean (Continuous)")
            self.tags_grid_frame.configure(bg=BG_INPUT_MUTED)
            if hasattr(self, "preview_canvas"):
                self.preview_canvas.configure(bg=BG_INPUT_MUTED)

            tags_to_render = display_items[:5] if len(display_items) > 5 else display_items
            for idx, item in enumerate(tags_to_render):
                card = self._build_single_price_tag_card(self.tags_grid_frame, item, now_date_str, is_compact=False)
                card.pack(fill="x", pady=2)
                tk.Label(
                    self.tags_grid_frame, text="- - - - - - - [ GUNTING LABEL ] - - - - - - -",
                    font=FONT_MICRO, fg=TEXT_PLACEHOLDER, bg=BG_INPUT_MUTED
                ).pack(fill="x", pady=1)

            if len(display_items) > 5:
                tk.Label(
                    self.tags_grid_frame, text=f"+ {len(display_items) - 5} label lainnya siap dicetak",
                    font=FONT_MICRO, fg=TEXT_PLACEHOLDER, bg=BG_INPUT_MUTED, pady=4
                ).pack(fill="x")
        else:
            self.lbl_sheet_title.configure(text="LABEL RAK STICKER DIE-CUT (70 x 35 mm)")
            self.lbl_paper_summary.configure(text="Direct Thermal Roll")
            self.tags_grid_frame.configure(bg=BG_SURFACE_CARD)
            if hasattr(self, "preview_canvas"):
                self.preview_canvas.configure(bg=BG_SURFACE_CARD)

            item = display_items[0] if display_items else {}
            card = self._build_single_price_tag_card(self.tags_grid_frame, item, now_date_str, is_compact=False)
            card.pack(fill="both", expand=True, pady=4)

    def _load_ppn_config(self):
        """
        ⚡ PPN-001 (FASE 3): ambil tarif PPN efektif dari server (sumber tunggal)
        SEKALI saat view dibuat. Harga jual produk tersimpan EKSKLUSIF PPN, jadi
        label rak memerlukan tarif ini agar menampilkan harga yang benar-benar
        dibayar konsumen.
        Bila gagal / PPN nonaktif, tarif tetap 0.0 sehingga label rak tampil
        persis seperti sebelum PPN diaktifkan.
        """
        def _fetch():
            return api_client.get_ppn_config()

        def _on_done(res):
            try:
                if not self.winfo_exists():
                    return
            except Exception:
                return
            try:
                self.ppn_rate = float((res or {}).get("ppn_rate") or 0.0)
            except (TypeError, ValueError):
                self.ppn_rate = 0.0
            # Render ulang preview label rak dengan tarif yang baru diketahui
            try:
                self._render_paper_preview()
            except Exception:
                pass

        def _on_error(err):
            self.ppn_rate = 0.0

        run_in_background(_fetch, on_done=_on_done, on_error=_on_error, root=self)

    def _harga_bayar(self, price, product=None):
        """
        Harga yang benar-benar dibayar konsumen (angka yang tampil/dicetak pada
        label rak) dari harga jual eksklusif PPN. Lihat _hitung_harga_bayar():
        PPN ditambahkan SETELAH diskon member dan hanya untuk produk kena PPN.
        """
        return _hitung_harga_bayar(price, product, getattr(self, "ppn_rate", 0.0))

    def _cari_produk_item(self, item):
        """Cari data produk (termasuk penanda is_taxable) untuk sebuah item antrean."""
        barcode = str(item.get("barcode") or "").strip()
        prod_id = item.get("product_id")
        found = next(
            (p for p in (self.products or []) if (
                (barcode and p.get("barcode") == barcode) or
                (prod_id is not None and p.get("id") == prod_id)
            )),
            None
        )
        if found:
            return found
        # Fallback langsung dari field item yang dikembalikan PriceTagQueueOut
        return {
            "id": prod_id,
            "barcode": barcode,
            "name": item.get("product_name"),
            "code": item.get("code"),
            "sku": item.get("sku"),
            "unit": item.get("unit", "PCS"),
            "is_taxable": bool(item.get("is_taxable", False)),
            "rack_name": item.get("rack_name"),
            "sell_price": float(item.get("new_price") or item.get("old_price") or 0)
        }

    def _get_promo_info_for_item(self, item):
        """
        Mengkalkulasi detail promosi & harga member dari database (promotions & customers):
        - Mencari apakah produk memiliki promo aktif di tabel promotions
        - Menghitung diskon member dari tabel customers (Customer Tier / Diskon)
        - Menghitung harga coret (Non-Member) vs harga promo (Member)
        - Mengembalikan periode aktif promo
        """
        p_name = str(item.get("product_name", "NAMA PRODUK")).upper()
        barcode = str(item.get("barcode", "0000000")).strip()
        reg_price = float(item.get("new_price") or item.get("old_price") or 0)

        if hasattr(self, "_cari_produk_item"):
            prod = self._cari_produk_item(item)
        else:
            prod = next((p for p in (getattr(self, "products", []) or []) if p.get("barcode") == barcode or p.get("id") == item.get("product_id")), None)
        if prod and reg_price <= 0:
            reg_price = float(prod.get("sell_price", 0))

        sku = (prod.get("sku") or prod.get("code") or "-") if prod else "-"
        rack_loc = (prod.get("rack_name") or prod.get("rack_id")) if prod else "RT,(E-4B)"
        prod_id = item.get("product_id") or (prod.get("id") if prod else None) or item.get("id") or 1
        prod_code = prod.get("code") if prod else None

        if prod_code and str(prod_code).strip():
            code_display = str(prod_code).strip()
        else:
            try:
                code_display = f"{int(prod_id):08d}"
            except (ValueError, TypeError):
                code_display = str(prod_id)

        # 1. Cek tabel promotions untuk produk ini (hanya promo potongan langsung;
        #    BOGO bukan potongan harga sehingga tidak boleh dicetak sebagai harga promo)
        active_promo = next(
            (pr for pr in (self.promotions or []) if pr.get("is_active") and pr.get("promo_type", "DIRECT_DISCOUNT") == "DIRECT_DISCOUNT" and (
                pr.get("product_id") == prod_id or (prod and pr.get("product_id") == prod.get("id"))
            )),
            None
        )

        if active_promo:
            disc_amt = float(active_promo.get("discount_amount") or 0)
            disc_pct = float(active_promo.get("discount_percent") or 0)
            if disc_amt > 0:
                member_price = max(0.0, reg_price - disc_amt)
            elif disc_pct > 0:
                member_price = max(0.0, reg_price * (1.0 - disc_pct / 100.0))
            else:
                member_price = reg_price

            start_d = active_promo.get("start_date")
            end_d = active_promo.get("end_date")
            if start_d and end_d:
                try:
                    s_str = datetime.strptime(str(start_d)[:10], "%Y-%m-%d").strftime("%d-%m-%y")
                    e_str = datetime.strptime(str(end_d)[:10], "%Y-%m-%d").strftime("%d-%m-%y")
                    period_str = f"{s_str} s.d {e_str}"
                except Exception:
                    period_str = f"{start_d} s.d {end_d}"
            else:
                period_str = "PROMO TERBATAS"

            badge_text = "KHUSUS MEMBER" if member_price < reg_price else "REGULER"
        else:
            # 2. Cek diskon dari customer member table
            member_disc_pct = get_pricetag_member_discount_pct(self.customers)
            if member_disc_pct > 0:
                member_price = max(0.0, reg_price * (1.0 - member_disc_pct / 100.0))
                now_dt = get_now_wib()
                period_str = f"01-{now_dt.strftime('%m-%y')} s.d 31-{now_dt.strftime('%m-%y')}"
                badge_text = "KHUSUS MEMBER"
            else:
                member_price = reg_price
                period_str = "HARGA REGULER"
                badge_text = "REGULER"

        now_date_str = get_now_wib().strftime("%d-%m-%y")

        return {
            "p_name": p_name,
            "sku": sku,
            "code_display": code_display,
            "rack_loc": rack_loc,
            "barcode": barcode,
            # ⚡ PPN-001 (FASE 3): produk yang dipakai menghitung harga di atas,
            # sehingga penanda is_taxable-nya pasti konsisten dengan harganya.
            "product": prod,
            "reg_price": reg_price,
            "member_price": member_price,
            "has_discount": member_price < reg_price,
            "period_str": period_str,
            "badge_text": badge_text,
            "now_date_str": now_date_str
        }

    def _build_single_price_tag_card(self, parent, item, now_date_str, is_compact=True, is_6_col=False):
        """
        Membangun kartu Price Tag ritel:
        - Jika mode PROMOSI KUNING: Tampilan Kuning Merah (Harga Coret, Member vs Non-Member, Periode Promo)
        - Jika mode STANDAR PUTIH: Tampilan Putih Reguler dengan Font Harga Ekstra Besar
        - Jika mode A4 (is_compact): Menggunakan DashedCard dengan garis batas putus-putus untuk acuan potong gunting
        """
        style = self.cb_tag_style.get() if hasattr(self, "cb_tag_style") else "PROMO"
        is_promo = "PROMOSI" in style.upper() or "KUNING" in style.upper()

        if is_promo:
            info = self._get_promo_info_for_item(item)
            # ⚡ PPN-001 (FASE 3): harga di info masih EKSKLUSIF PPN. Konversi ke harga
            # yang benar-benar dibayar konsumen TEPAT sebelum ditampilkan/dicetak.
            # Diskon member tetap dihitung dari harga eksklusif, PPN ditambahkan setelahnya.
            reg_bayar = self._harga_bayar(info["reg_price"], info.get("product"))
            mbr_bayar = self._harga_bayar(info["member_price"], info.get("product"))
            reg_val = int(reg_bayar) if reg_bayar == int(reg_bayar) else reg_bayar
            reg_str = f"{reg_val:,}".replace(",", ".")
            mbr_val = int(mbr_bayar) if mbr_bayar == int(mbr_bayar) else mbr_bayar
            mbr_str = f"{mbr_val:,}".replace(",", ".")

            if is_compact:
                card = DashedGridCell(
                    parent, bg=PRINT_PAPER_WHITE, card_bg=PRINT_PAPER_YELLOW,
                    width=95 if is_6_col else 180,
                    height=94 if is_6_col else 135,
                    cell_pad=2 if is_6_col else 4,
                    outline=PRINT_LABEL_OUTLINE, dash=(4, 3)
                )
                content_parent = card.body
            else:
                card = tk.Frame(parent, bg=PRINT_PAPER_YELLOW, relief="solid", bd=1)
                content_parent = card

            # Inner Yellow Content
            body = tk.Frame(
                content_parent, bg=PRINT_PAPER_YELLOW,
                padx=2 if is_6_col else (4 if is_compact else 6),
                pady=1 if is_6_col else (2 if is_compact else 4)
            )
            body.pack(fill="both", expand=True)

            # 1. Product Name (Top)
            lbl_name = tk.Label(
                body, text=info["p_name"],
                font=(FONT_NAME, 6 if is_6_col else (7 if is_compact else 8), "bold"),
                fg=PRINT_INK_BLACK, bg=PRINT_PAPER_YELLOW,
                wraplength=82 if is_6_col else (115 if is_compact else 340),
                justify="left", anchor="w"
            )
            lbl_name.pack(fill="x", anchor="w")

            # 2. Row 2: SKU (left) & PLU Code / Shelf Location (right)
            r2 = tk.Frame(body, bg=PRINT_PAPER_YELLOW)
            r2.pack(fill="x", pady=(1 if not is_6_col else 0, 0))

            tk.Label(r2, text=info["sku"], font=(FONT_NAME, 5 if is_6_col else (6 if is_compact else 7), "bold"), fg=PRINT_INK_BLACK, bg=PRINT_PAPER_YELLOW).pack(side="left")
            r2_right = tk.Frame(r2, bg=PRINT_PAPER_YELLOW)
            r2_right.pack(side="right")
            tk.Label(r2_right, text=info["code_display"], font=(FONT_MONO_NAME, 5 if is_6_col else (6 if is_compact else 7), "bold"), fg=PRINT_INK_BLACK, bg=PRINT_PAPER_YELLOW).pack(anchor="e")
            if not is_6_col:
                tk.Label(r2_right, text=info["rack_loc"], font=(FONT_NAME, 5 if is_compact else 6, "bold"), fg=PRINT_INK_BLACK, bg=PRINT_PAPER_YELLOW).pack(anchor="e")

            has_discount = mbr_val < reg_val
            if has_discount:
                # 3. Row 3: Strikethrough Regular Price (left) & Badge (right)
                r3 = tk.Frame(body, bg=PRINT_PAPER_YELLOW)
                r3.pack(fill="x", pady=(0, 0))

                lbl_strike = tk.Label(
                    r3, text=f"Rp. {reg_str}",
                    font=(FONT_NAME, 5 if is_6_col else (7 if is_compact else 8), "bold overstrike"),
                    fg=TEXT_SECONDARY, bg=PRINT_PAPER_YELLOW
                )
                lbl_strike.pack(side="left")

                tk.Label(
                    r3, text="MEMBER" if is_6_col else info["badge_text"],
                    font=(FONT_NAME, 4 if is_6_col else (5 if is_compact else 6), "bold"),
                    fg=PRINT_INK_BLACK, bg=PRINT_PAPER_YELLOW
                ).pack(side="right")

                # 4. Row 4: Non-Member Price Row (only in wider modes)
                if not is_6_col:
                    r4 = tk.Frame(body, bg=PRINT_PAPER_YELLOW)
                    r4.pack(fill="x", pady=(0, 0))
                    tk.Label(r4, text="Non-Member    Rp", font=(FONT_NAME, 5 if is_compact else 6), fg=PRINT_INK_BLACK, bg=PRINT_PAPER_YELLOW).pack(side="left")
                    tk.Label(r4, text=f"{reg_str}", font=(FONT_NAME, 7 if is_compact else 10, "bold"), fg=PRINT_INK_BLACK, bg=PRINT_PAPER_YELLOW).pack(side="right")

                # 5. Row 5: Member Price Row (HUGE BOLD PROMO PRICE!)
                r5 = tk.Frame(body, bg=PRINT_PAPER_YELLOW)
                r5.pack(fill="x", pady=(0, 0))
                tk.Label(
                    r5, text="Mbr Rp" if is_6_col else "Member           Rp",
                    font=(FONT_NAME, 5 if is_6_col else (6 if is_compact else 7), "bold"),
                    fg=PRINT_INK_BLACK, bg=PRINT_PAPER_YELLOW
                ).pack(side="left", anchor="s")
                tk.Label(
                    r5, text=f"{mbr_str}",
                    font=(FONT_NAME, 9 if is_6_col else (10 if is_compact else 15), "bold"),
                    fg=PRINT_INK_BLACK, bg=PRINT_PAPER_YELLOW
                ).pack(side="right")

                # 6. Row 6: Update Date (left) & Promo Period (right)
                r6 = tk.Frame(body, bg=PRINT_PAPER_YELLOW)
                r6.pack(fill="x", pady=(0, 1))
                if not is_6_col:
                    tk.Label(r6, text=info["now_date_str"], font=(FONT_NAME, 5 if is_compact else 6), fg=PRINT_INK_BLACK, bg=PRINT_PAPER_YELLOW).pack(side="left")
                tk.Label(
                    r6, text=info["period_str"],
                    font=(FONT_NAME, 4 if is_6_col else (5 if is_compact else 6), "bold" if is_compact else "normal"),
                    fg=PRINT_INK_BLACK, bg=PRINT_PAPER_YELLOW
                ).pack(side="right" if not is_6_col else "left")

                # 7. BOTTOM BANNER: Solid Red Banner with Yellow PROMOSI Text
                banner = tk.Frame(content_parent, bg=PRINT_BANNER_RED, height=12 if is_6_col else 16)
                banner.pack(fill="x", side="bottom")
                lbl_promo_txt = tk.Label(
                    banner, text="PROMOSI" if is_6_col else "P R O M O S I",
                    font=(FONT_NAME, 5 if is_6_col else (6 if is_compact else 9), "bold"),
                    fg=PRINT_PAPER_YELLOW, bg=PRINT_BANNER_RED, pady=1
                )
                lbl_promo_txt.pack(fill="x")
            else:
                # Format Reguler: Tidak ada coret harga dan tidak ada diskon fiktif
                r3 = tk.Frame(body, bg=PRINT_PAPER_YELLOW)
                r3.pack(fill="x", pady=(0, 0))
                tk.Label(
                    r3, text="HARGA PAS",
                    font=(FONT_NAME, 5 if is_6_col else (6 if is_compact else 7), "bold"),
                    fg=PRINT_INK_BLACK, bg=PRINT_PAPER_YELLOW
                ).pack(side="left")
                tk.Label(
                    r3, text="REGULER",
                    font=(FONT_NAME, 4 if is_6_col else (5 if is_compact else 6), "bold"),
                    fg=PRINT_INK_BLACK, bg=PRINT_PAPER_YELLOW
                ).pack(side="right")

                # Row 5: Harga Utama Ekstra Besar
                r5 = tk.Frame(body, bg=PRINT_PAPER_YELLOW)
                r5.pack(fill="x", pady=(0, 0))
                tk.Label(
                    r5, text="Rp",
                    font=(FONT_NAME, 5 if is_6_col else (6 if is_compact else 7), "bold"),
                    fg=PRINT_INK_BLACK, bg=PRINT_PAPER_YELLOW
                ).pack(side="left", anchor="s")
                tk.Label(
                    r5, text=f"{reg_str}",
                    font=(FONT_NAME, 9 if is_6_col else (10 if is_compact else 15), "bold"),
                    fg=PRINT_INK_BLACK, bg=PRINT_PAPER_YELLOW
                ).pack(side="right")

                # Row 6: Update Date
                r6 = tk.Frame(body, bg=PRINT_PAPER_YELLOW)
                r6.pack(fill="x", pady=(0, 1))
                tk.Label(
                    r6, text=f"Update: {info['now_date_str']}",
                    font=(FONT_NAME, 4 if is_6_col else (5 if is_compact else 6)),
                    fg=PRINT_INK_BLACK, bg=PRINT_PAPER_YELLOW
                ).pack(side="left")

                # BOTTOM BANNER: Neutral / Best Price Banner
                banner = tk.Frame(content_parent, bg=BG_DARK_TEAL, height=12 if is_6_col else 16)
                banner.pack(fill="x", side="bottom")
                lbl_promo_txt = tk.Label(
                    banner, text="HARGA PAS" if is_6_col else "H A R G A   P A S",
                    font=(FONT_NAME, 5 if is_6_col else (6 if is_compact else 9), "bold"),
                    fg=TEXT_ON_DARK, bg=BG_DARK_TEAL, pady=1
                )
                lbl_promo_txt.pack(fill="x")

            return card

        else:
            # Standar Putih
            p_name = str(item.get("product_name", "NAMA PRODUK")).upper()
            barcode = str(item.get("barcode", "0000000")).strip()
            price = item.get("new_price", 0)
            # ⚡ PPN-001 (FASE 3): new_price pada antrean EKSKLUSIF PPN -> tampilkan
            # harga yang benar-benar dibayar konsumen (produk tak dikenal = kena PPN).
            price = self._harga_bayar(price, self._cari_produk_item(item))
            prod_id = item.get("product_id") or item.get("id") or 1
            try:
                code_display = f"{int(prod_id):07d}"
            except (ValueError, TypeError):
                code_display = barcode or str(prod_id)

            price_val = int(price) if price == int(price) else price
            price_str = f"{price_val:,}".replace(",", ".")

            if is_compact:
                card = DashedGridCell(
                    parent, bg=PRINT_PAPER_WHITE, card_bg=PRINT_PAPER_WHITE,
                    width=95 if is_6_col else 180,
                    height=94 if is_6_col else 135,
                    cell_pad=2 if is_6_col else 4,
                    outline=PRINT_LABEL_OUTLINE, dash=(4, 3)
                )
                content_parent = card.body
            else:
                card = tk.Frame(parent, bg=PRINT_PAPER_WHITE, relief="solid", bd=1)
                content_parent = card

            inner_frame = tk.Frame(
                content_parent, bg=PRINT_PAPER_WHITE,
                padx=2 if is_6_col else (4 if is_compact else 6),
                pady=2 if is_6_col else (3 if is_compact else 4)
            )
            inner_frame.pack(fill="both", expand=True)

            # 1. Product Name (Top)
            lbl_name = tk.Label(
                inner_frame, text=p_name,
                font=(FONT_NAME, 6 if is_6_col else (7 if is_compact else 9), "bold"),
                fg=PRINT_INK_BLACK, bg=PRINT_PAPER_WHITE,
                wraplength=82 if is_6_col else (120 if is_compact else 340),
                justify="left", anchor="w"
            )
            lbl_name.pack(fill="x", anchor="w", pady=(0, 1 if is_6_col else 2))

            # 2. Giant Price Row (Rp. + Extra Large Bold Price)
            p_row = tk.Frame(inner_frame, bg=PRINT_PAPER_WHITE)
            p_row.pack(fill="both", expand=True, anchor="w", pady=(1 if is_6_col else 2, 1 if is_6_col else 3))

            lbl_rp = tk.Label(
                p_row, text="Rp.",
                font=(FONT_NAME, 6 if is_6_col else (8 if is_compact else 11), "bold"),
                fg=PRINT_INK_BLACK, bg=PRINT_PAPER_WHITE
            )
            lbl_rp.pack(side="left", anchor="s", pady=(0, 1 if is_6_col else 2))

            lbl_val = tk.Label(
                p_row, text=f"{price_str}",
                font=(FONT_NAME, 10 if is_6_col else (14 if is_compact else 22), "bold"),
                fg=PRINT_INK_BLACK, bg=PRINT_PAPER_WHITE
            )
            lbl_val.pack(side="left", anchor="w", padx=(1 if is_6_col else 2, 0))

            # 3. Bottom Row: PLU Code on Left, Update Date on Right
            f_row = tk.Frame(inner_frame, bg=PRINT_PAPER_WHITE)
            f_row.pack(fill="x", side="bottom", pady=(1 if is_6_col else 2, 0))

            lbl_code = tk.Label(
                f_row, text=code_display,
                font=(FONT_MONO_NAME, 5 if is_6_col else (6 if is_compact else 8), "bold"),
                fg=PRINT_INK_BLACK, bg=PRINT_PAPER_WHITE
            )
            lbl_code.pack(side="left")

            lbl_date = tk.Label(
                f_row, text=f"Upd:{now_date_str}" if is_6_col else f"Update :  {now_date_str}",
                font=(FONT_NAME, 4 if is_6_col else (5 if is_compact else 7)),
                fg=PRINT_INK_BLACK, bg=PRINT_PAPER_WHITE
            )
            lbl_date.pack(side="right")

            return card

    def _select_all(self):
        self.tree.selection_set(self.tree.get_children())
        self._update_selection_buttons()

    def _deselect_all(self):
        self.tree.selection_set([])
        self._update_selection_buttons()

    def _open_add_manual_dialog(self):
        AddPriceTagQueueDialog(self, products=self.products, on_success=self.load_data)

    def _clear_completed(self):
        if messagebox.askyesno("Bersihkan Selesai", "Bersihkan seluruh riwayat label harga yang sudah dicetak?", parent=self):
            def _task():
                st_id = client_config.get("store_id")
                return api_client.clear_completed_price_tags(store_id=st_id)

            def _on_done(res):
                if not self.winfo_exists():
                    return
                msg = res.get("message", "Riwayat cetak berhasil dibersihkan.") if isinstance(res, dict) else "Riwayat cetak berhasil dibersihkan."
                messagebox.showinfo("Sukses", msg, parent=self)
                self.load_data()

            def _on_err(err):
                if not self.winfo_exists():
                    return
                messagebox.showerror("Gagal", str(err), parent=self)

            run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)

    def _delete_selected_queue(self):
        sel = self.tree.selection()
        if not sel:
            messagebox.showinfo("Pilih Data", "Pilih label harga dari tabel yang ingin dihapus dari antrean!", parent=self)
            return

        iids = [int(x) for x in sel]
        if messagebox.askyesno("Konfirmasi", f"Hapus {len(iids)} item dari antrean cetak label harga?", parent=self):
            def _task():
                for iid in iids:
                    try:
                        api_client.delete_price_tag_queue(iid)
                    except Exception:
                        pass
                return len(iids)

            def _on_done(count):
                if not self.winfo_exists():
                    return
                messagebox.showinfo("Sukses", f"{count} item terpilih berhasil dihapus dari antrean.", parent=self)
                self.load_data()

            def _on_err(err):
                if not self.winfo_exists():
                    return
                messagebox.showerror("Gagal", str(err), parent=self)

            run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)

    def _print_pricetags_to_thermal(self, items, printer_name, copies=1, tag_style="PROMO"):
        """Mencetak label harga rak langsung ke printer thermal POS dengan ESC/POS & Barcode fisik."""
        try:
            from desktop.thermal_printer import send_raw_to_printer, ESC_INIT, ESC_EMPHASIZE_ON, ESC_EMPHASIZE_OFF, GS_CUT_FULL, get_default_windows_printer
            from desktop.utils.barcode_generator import Code128Generator
            from desktop.config import client_config

            store_name = client_config.get("store_name", "TOKOKU MINIMARKET").upper()
            is_promo = "PROMOSI" in tag_style.upper() or "KUNING" in tag_style.upper()

            payload = bytearray()
            payload.extend(ESC_INIT)

            for item in items:
                p_name = str(item.get("product_name", "PRODUK")).upper()
                barcode = str(item.get("barcode", "0000000")).strip()
                reg_price = float(item.get("new_price") or item.get("old_price") or 0)

                prod = self._cari_produk_item(item)
                if prod and reg_price <= 0:
                    reg_price = float(prod.get("sell_price", 0))

                sku = (prod.get("sku") or prod.get("code") or "-") if prod else "-"
                rack_loc = (prod.get("rack_name") or prod.get("rack_id")) if prod else "RT,(E-4B)"
                prod_id = item.get("product_id") or (prod.get("id") if prod else None) or item.get("id") or 1
                prod_code = prod.get("code") if prod else None
                code_display = str(prod_code).strip() if (prod_code and str(prod_code).strip()) else (f"{int(prod_id):07d}" if str(prod_id).isdigit() else str(prod_id))

                now_date_str = get_now_wib().strftime("%d-%b-%Y")

                active_promo = next(
                    (pr for pr in (self.promotions or []) if pr.get("is_active") and pr.get("promo_type", "DIRECT_DISCOUNT") == "DIRECT_DISCOUNT" and (
                        pr.get("product_id") == prod_id or (prod and pr.get("product_id") == prod.get("id"))
                    )),
                    None
                )
                if active_promo:
                    disc_amt = float(active_promo.get("discount_amount") or 0)
                    disc_pct = float(active_promo.get("discount_percent") or 0)
                    if disc_amt > 0:
                        member_price = max(0.0, reg_price - disc_amt)
                    elif disc_pct > 0:
                        member_price = max(0.0, reg_price * (1.0 - disc_pct / 100.0))
                    else:
                        member_price = reg_price
                    start_d = active_promo.get("start_date")
                    end_d = active_promo.get("end_date")
                    period_str = f"{str(start_d)[:10]} s.d {str(end_d)[:10]}" if start_d and end_d else "PROMO TERBATAS"
                else:
                    member_disc_pct = get_pricetag_member_discount_pct(self.customers)
                    if member_disc_pct > 0:
                        member_price = max(0.0, reg_price * (1.0 - member_disc_pct / 100.0))
                        period_str = f"BULAN {get_now_wib().strftime('%b %Y').upper()}"
                    else:
                        member_price = reg_price
                        period_str = "HARGA REGULER"

                # ⚡ PPN-001 (FASE 3): reg_price/member_price masih EKSKLUSIF PPN.
                # Konversi keduanya ke harga bayar konsumen TEPAT sebelum dicetak
                # (diskon member dihitung dari harga eksklusif, PPN menyusul).
                # Nilai new_price/old_price pada antrean TIDAK diubah.
                reg_price = self._harga_bayar(reg_price, prod)
                member_price = self._harga_bayar(member_price, prod)
                has_discount = member_price < reg_price
                for _ in range(copies):
                    payload.extend(b"\x1b\x61\x01")  # Center
                    payload.extend(ESC_EMPHASIZE_ON)
                    payload.extend(f"  {store_name}  \r\n".encode("ascii", errors="replace"))
                    payload.extend(ESC_EMPHASIZE_OFF)
                    payload.extend(b"==========================================\r\n")

                    payload.extend(ESC_EMPHASIZE_ON)
                    payload.extend(f"{p_name}\r\n".encode("ascii", errors="replace"))
                    payload.extend(ESC_EMPHASIZE_OFF)

                    payload.extend(b"\x1b\x61\x00")  # Left align
                    payload.extend(f"SKU: {sku:<15} PLU: {code_display}\r\n".encode("ascii", errors="replace"))
                    payload.extend(f"Lokasi Rak: {rack_loc}\r\n".encode("ascii", errors="replace"))
                    payload.extend(b"------------------------------------------\r\n")

                    if is_promo and has_discount:
                        reg_fmt = f"Rp {int(reg_price):,}".replace(",", ".")
                        mbr_fmt = f"Rp {int(member_price):,}".replace(",", ".")
                        payload.extend(f"HARGA NON-MEMBER : {reg_fmt}\r\n".encode("ascii", errors="replace"))
                        payload.extend(ESC_EMPHASIZE_ON)
                        payload.extend(f"HARGA MEMBER     : {mbr_fmt}\r\n".encode("ascii", errors="replace"))
                        payload.extend(ESC_EMPHASIZE_OFF)
                        payload.extend(f"Periode Promo    : {period_str}\r\n".encode("ascii", errors="replace"))
                    else:
                        price_fmt = f"Rp {int(reg_price):,}".replace(",", ".")
                        payload.extend(b"HARGA : ")
                        payload.extend(ESC_EMPHASIZE_ON)
                        payload.extend(f"{price_fmt}\r\n".encode("ascii", errors="replace"))
                        payload.extend(ESC_EMPHASIZE_OFF)

                    payload.extend(b"------------------------------------------\r\n")
                    payload.extend(b"\x1b\x61\x01")  # Center
                    if barcode and barcode != "0000000":
                        try:
                            bc_bytes = Code128Generator.generate_escpos_bytes(barcode, height=40)
                            payload.extend(bc_bytes)
                            payload.extend(b"\r\n")
                            payload.extend(f"*{barcode}*\r\n".encode("ascii", errors="replace"))
                        except Exception:
                            payload.extend(f"*{barcode}*\r\n".encode("ascii", errors="replace"))

                    payload.extend(f"Update: {now_date_str}\r\n".encode("ascii", errors="replace"))
                    payload.extend(b"==========================================\r\n")
                    # Feed 7 baris sebelum cut agar teks dan pemisah aman melewati pisau cutter
                    payload.extend(b"\r\n\r\n\r\n\r\n\r\n\r\n\r\n")
                    payload.extend(GS_CUT_FULL)

            target = printer_name if (printer_name and printer_name != "Default Printer") else get_default_windows_printer()
            if not target:
                raise RuntimeError("Tidak ada printer yang terdeteksi atau dipilih di Windows!")

            success, err_msg = send_raw_to_printer(target, bytes(payload), doc_name="Label Rak Tokoku")
            if not success:
                raise RuntimeError(f"Gagal mengirim cetakan thermal ke '{target}':\n{err_msg}")
        except Exception as e:
            print(f"[PriceTag] Gagal direct thermal print: {e}")
            raise

    def _do_print_selected(self):
        sel = self.tree.selection()
        if not sel:
            messagebox.showwarning("Pilih Data", "Pilih minimal 1 label harga dari tabel yang ingin dicetak!", parent=self)
            return

        selected_ids = [int(iid) for iid in sel]
        selected_items = [q for q in self.queues if q["id"] in selected_ids]

        try:
            copies = max(1, int(self.ent_copies.get().strip() or "1"))
        except ValueError:
            copies = 1

        printer_name = (self.cb_target_printer.get() or "").strip() or "Default Printer"
        format_name = self.cb_paper_format.get()

        # Dapatkan nama printer aktual di Windows
        actual_printer = printer_name
        if not actual_printer or actual_printer == "Default Printer":
            actual_printer = get_default_windows_printer() or "Default Printer"

        is_a4 = "A4" in format_name
        is_roll = "Thermal" in format_name or "Roll" in format_name
        is_thermal_p = is_thermal_printer(actual_printer)

        # VALIDASI KETIDAKSESUAIAN KERTAS & PRINTER (Sesuai Permintaan User)
        # Jika kertas A4 dipilih, maka printer seharusnya printer selain thermal
        if is_a4 and is_thermal_p:
            msg = (
                f"PERINGATAN KETIDAKSESUAIAN KERTAS & PRINTER!\n\n"
                f"• Format Kertas Dipilih : {format_name}\n"
                f"• Printer Tujuan        : {actual_printer}\n"
                f"  (Terdeteksi sebagai PRINTER KASIR THERMAL ROLL 58/80 mm)\n\n"
                f"Printer thermal kasir hanya menggunakan kertas roll (80 mm atau 57 mm), "
                f"sehingga TIDAK BISA mencetak lembaran stiker A4.\n\n"
                f"Untuk mencetak kertas A4, gunakan printer kantor/standar selain thermal "
                f"(seperti Canon, HP, Epson L-Series, atau PDF).\n\n"
                f"Apakah Anda ingin otomatis mengubah format kertas ke:\n"
                f"' Struk Kasir Thermal Roll (58/80 mm)' agar sesuai dengan printer {actual_printer}?"
            )
            resp = messagebox.askyesnocancel("Periksa Printer & Format Kertas", msg, icon="warning", parent=self)
            if resp is True:
                self.cb_paper_format.set("Struk Kasir Thermal Roll (58/80 mm)")
                self._on_paper_format_changed()
                format_name = self.cb_paper_format.get()
            else:
                return

        # Jika format Struk Roll dipilih pada printer standar / kantor
        elif is_roll and not is_thermal_p and actual_printer != "Default Printer":
            msg = (
                f"ℹ KONFIRMASI PRINTER TUJUAN:\n\n"
                f"• Format Kertas Dipilih : {format_name}\n"
                f"• Printer Tujuan        : {actual_printer} (Bukan Printer Thermal Roll)\n\n"
                f"Format yang dipilih adalah Struk Thermal Roll (58/80 mm), sedangkan printer yang dipilih terdeteksi sebagai printer standar/kantor.\n\n"
                f"Apakah Anda yakin ingin tetap melanjutkan mencetak ke '{actual_printer}'?"
            )
            if not messagebox.askyesno("Konfirmasi Printer", msg, icon="question", parent=self):
                return

        def _on_confirm_print():
            target_p = printer_name if (printer_name and printer_name != "Default Printer") else get_default_windows_printer()
            if not target_p:
                messagebox.showerror("Printer Tidak Ditemukan", "Tidak ada printer yang terdeteksi atau dipilih di Windows!", parent=self)
                return

            tag_style_val = self.cb_tag_style.get()

            def _bg_print_task():
                # Routing cetak berdasarkan format & printer
                if "Thermal" in format_name or ("A4" not in format_name and is_thermal_printer(target_p)):
                    self._print_pricetags_to_thermal(
                        selected_items, target_p, copies=copies,
                        tag_style=tag_style_val
                    )
                elif "A4" in format_name:
                    ok, msg = print_pricetag_a4_sheet(
                        selected_items, printer_name=target_p,
                        layout=format_name,
                        tag_style=tag_style_val,
                        copies=copies, products=self.products,
                        promotions=self.promotions, customers=self.customers,
                        # ⚡ PPN-001 (FASE 3): lembar A4 juga harus memakai harga bayar
                        ppn_rate=getattr(self, "ppn_rate", 0.0)
                    )
                    if not ok:
                        raise RuntimeError(msg)
                else:
                    ok, msg = print_pricetag_tspl(
                        selected_items, printer_name=target_p,
                        label_size=format_name, tag_style=tag_style_val,
                        copies=copies, products=self.products,
                        promotions=self.promotions, customers=self.customers,
                        # ⚡ PPN-001 (FASE 3): stiker TSPL juga harus memakai harga bayar
                        ppn_rate=getattr(self, "ppn_rate", 0.0)
                    )
                    if not ok:
                        raise RuntimeError(msg)

                # Tandai selesai HANYA jika fisik berhasil dikirim
                api_client.mark_price_tags_printed(selected_ids)
                return target_p

            def _on_print_success(printed_printer):
                messagebox.showinfo(
                    "Cetak Berhasil",
                    f"Sebanyak {len(selected_ids)} label harga rak berhasil dikirim ke printer '{printed_printer}'!\n\n"
                    f"Status antrean telah diperbarui menjadi SELESAI.",
                    parent=self
                )
                self.load_data()

            def _on_print_error(err):
                messagebox.showerror(
                    "Gagal Mencetak",
                    f"Pencetakan tidak berhasil:\n\n{err}\n\nAntrean cetak tetap dipertahankan.",
                    parent=self
                )

            run_in_background(_bg_print_task, on_done=_on_print_success, on_error=_on_print_error, root=self)

        PriceTagPrintPreviewDialog(
            self,
            title=f"Hasil Cetak Price Tag ({len(selected_items)} Label)",
            items=selected_items,
            format_name=format_name,
            tag_style=self.cb_tag_style.get(),
            printer_name=printer_name,
            copies=copies,
            products=self.products,
            promotions=self.promotions,
            customers=self.customers,
            on_print=_on_confirm_print
        )


# =============================================================================
# DIALOG PREVIEW CETAK PRICE TAG (VISUAL PAPER LAYOUT & REAL BARCODE)
# =============================================================================
class PriceTagPrintPreviewDialog(StandardModal):
    """⚡ Modern StandardModal: Dialog Preview Cetak Price Tag."""
    def __init__(self, parent, title, items, format_name, tag_style, printer_name, copies, products, promotions=None, customers=None, on_print=None):
        self.items = items
        self.format_name = format_name
        self.tag_style = tag_style or "PROMO"
        self.printer_name = printer_name
        self.copies = copies
        self.products = products
        self.promotions = promotions or []
        self.customers = customers or []
        self.on_print = on_print
        self._barcode_photos = []
        # ⚡ PPN-001 (FASE 3): tarif PPN untuk harga rak pada preview cetak.
        # Diutamakan dari atribut view induk (PriceTagView sudah mengambilnya
        # sekali dari server); bila induk tidak menyediakannya, dialog mengambil
        # sendiri lewat api_client.get_ppn_config() (lihat _load_ppn_config).
        # Default 0.0 = PPN tidak aktif -> preview tidak berubah sama sekali.
        try:
            self.ppn_rate = float(getattr(parent, "ppn_rate", 0.0) or 0.0)
        except (TypeError, ValueError):
            self.ppn_rate = 0.0

        is_thermal_p = is_thermal_printer(printer_name)
        prt_type_badge = "Thermal Roll 58/80mm" if is_thermal_p else "Standar/A4"
        info_str = f"Kertas: {format_name} | Printer: {printer_name} ({prt_type_badge}) | Total: {len(items)} Label x {copies} Salinan"
        super().__init__(
            parent,
            title=title,
            width=760,
            height=680,
            icon_symbol="",
            subtitle=info_str,
            resizable=True
        )

        self._build_ui()
        # Fallback: hanya bila tarif belum tersedia dari view induk (mis. dialog
        # dibuka dari konteks lain) supaya tidak ada tambahan panggilan server.
        if self.ppn_rate <= 0.0:
            self._load_ppn_config()

    def _load_ppn_config(self):
        """
        ⚡ PPN-001 (FASE 3): fallback pengambilan tarif PPN untuk dialog preview.
        Diambil sekali secara asinkron; preview dirender ulang setelah tarif tiba.
        Bila gagal -> tetap 0.0 sehingga label tampil seperti sebelum PPN aktif.
        """
        def _fetch():
            return api_client.get_ppn_config()

        def _on_done(res):
            try:
                if not self.winfo_exists():
                    return
            except Exception:
                return
            try:
                rate = float((res or {}).get("ppn_rate") or 0.0)
            except (TypeError, ValueError):
                rate = 0.0
            if rate <= 0.0 or rate == self.ppn_rate:
                return
            self.ppn_rate = rate
            # Render ulang isi simulasi kertas dengan harga rak yang benar
            try:
                self._render_paper_content()
            except Exception:
                pass

        def _on_error(err):
            self.ppn_rate = 0.0

        run_in_background(_fetch, on_done=_on_done, on_error=_on_error, root=self)

    def _harga_bayar(self, price, product=None):
        """
        Harga yang benar-benar dibayar konsumen untuk preview label rak.
        Lihat _hitung_harga_bayar(): PPN ditambahkan setelah diskon member.
        """
        return _hitung_harga_bayar(price, product, getattr(self, "ppn_rate", 0.0))

    def _build_ui(self):
        # 1. Action Button in Bottom Bar
        btn_confirm = create_btn_success(
            self.bottom_bar, text="KIRIM KE PRINTER & TANDAI SELESAI", size="sm", command=self._confirm
        )
        btn_confirm.pack(side="right", padx=(0, 8))

        # Warning banner jika format A4 dipilih dengan printer thermal
        if "A4" in self.format_name and is_thermal_printer(self.printer_name):
            warn_banner = tk.Frame(self.card_container, bg=BG_ERROR, relief="solid", bd=1, padx=10, pady=6)
            warn_banner.pack(fill="x", pady=(0, 6))
            tk.Label(
                warn_banner,
                text="PERHATIAN: Printer tujuan terdeteksi sebagai Printer Thermal Kasir.\n"
                     "Printer thermal menggunakan kertas roll (80/58 mm) dan tidak dapat memuat kertas lembaran A4!",
                font=FONT_LABEL, fg=COLOR_RED_HOVER, bg=BG_ERROR, justify="left"
            ).pack(anchor="w")

        # 2. Paper Layout Container (Scrollable Simulated Sheet)
        paper_card = tk.Frame(self.card_container, bg=BG_INPUT_MUTED, padx=10, pady=10, relief="solid", bd=1)
        paper_card.pack(fill="both", expand=True)

        canvas = tk.Canvas(paper_card, bg=BG_INPUT_MUTED, highlightthickness=0)
        scrollbar = ttk.Scrollbar(paper_card, orient="vertical", command=canvas.yview)
        scroll_content = tk.Frame(canvas, bg=BG_INPUT_MUTED, padx=12, pady=12)

        scroll_content.bind(
            "<Configure>",
            lambda e: canvas.configure(scrollregion=canvas.bbox("all"))
        )

        canvas_window = canvas.create_window((0, 0), window=scroll_content, anchor="nw")

        def _on_c_config(event):
            canvas.itemconfig(canvas_window, width=event.width)

        canvas.bind("<Configure>", _on_c_config)
        canvas.configure(yscrollcommand=scrollbar.set)

        def _on_mousewheel(event):
            try:
                if canvas.winfo_exists():
                    canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")
            except Exception:
                pass

        canvas.bind("<Enter>", lambda e: canvas.bind_all("<MouseWheel>", _on_mousewheel))
        canvas.bind("<Leave>", lambda e: canvas.unbind_all("<MouseWheel>"))
        scroll_content.bind("<Enter>", lambda e: canvas.bind_all("<MouseWheel>", _on_mousewheel))
        scroll_content.bind("<Leave>", lambda e: canvas.unbind_all("<MouseWheel>"))

        canvas.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

        # Render labels on simulated paper
        self._scroll_content = scroll_content
        self._render_paper_content()

    def _render_paper_content(self):
        """
        Render isi simulasi kertas (A4 / thermal roll / stiker). Dipisah dari
        _build_ui agar bisa dipanggil ulang saat tarif PPN baru tiba dari server.
        """
        scroll_content = getattr(self, "_scroll_content", None)
        if scroll_content is None:
            return
        for widget in scroll_content.winfo_children():
            widget.destroy()

        is_a4 = "A4" in self.format_name
        is_thermal = "Thermal" in self.format_name

        store_name = client_config.get("store_name", "TOKOKU MINIMARKET").upper()
        now_date = get_now_wib().strftime("%d/%m/%Y")

        if is_a4:
            is_6_col = "3" not in self.format_name
            num_cols = 6 if is_6_col else 3
            # A4 Grid Simulation Notice
            a4_notice = tk.Frame(scroll_content, bg=BG_INPUT_MUTED, relief="solid", bd=1, padx=10, pady=6)
            a4_notice.pack(fill="x", pady=(0, 10))
            if is_6_col:
                notice_text = "LEMBAR KERTAS A4 (Grid 6 Kolom dengan Garis Bantu Potong Putus-Putus):"
            else:
                notice_text = "LEMBAR KERTAS STIKER A4 (Grid 3 Kolom x 8 Baris = 24 Label per Lembar):"
            tk.Label(
                a4_notice, text=notice_text,
                font=FONT_LABEL, fg=COLOR_BLUE, bg=BG_INPUT_MUTED
            ).pack(anchor="w")

            grid_frame = tk.Frame(scroll_content, bg=PRINT_PAPER_WHITE, relief="solid", bd=1, padx=4, pady=4)
            grid_frame.pack(fill="x", pady=4)
            for c in range(num_cols):
                grid_frame.columnconfigure(c, weight=1, uniform="a4col")

            row_idx = 0
            col_idx = 0
            for item in self.items:
                for cp in range(self.copies):
                    card = self._create_label_card(
                        grid_frame, item, store_name, now_date,
                        is_compact=True, is_6_col=is_6_col
                    )
                    card.grid(row=row_idx, column=col_idx, padx=1, pady=1, sticky="nsew")
                    col_idx += 1
                    if col_idx >= num_cols:
                        col_idx = 0
                        row_idx += 1
        elif is_thermal:
            # Thermal Continuous Roll Simulation
            roll_notice = tk.Frame(scroll_content, bg=BG_WARNING, relief="solid", bd=1, padx=10, pady=6)
            roll_notice.pack(fill="x", pady=(0, 10))
            tk.Label(
                roll_notice, text="ROLL KERTAS THERMAL KASIR (58mm / 80mm Continuous Strip):",
                font=FONT_LABEL, fg=TEXT_WARNING, bg=BG_WARNING
            ).pack(anchor="w")

            for idx, item in enumerate(self.items):
                for cp in range(self.copies):
                    card = self._create_label_card(scroll_content, item, store_name, now_date, is_compact=False)
                    card.pack(fill="x", pady=4)
                    
                    # Tear line
                    tk.Label(
                        scroll_content, text="- - - - - - - - - - - - - - - [ GUNTING LABEL ] - - - - - - - - - - - - - - -",
                        font=FONT_MICRO, fg=TEXT_PLACEHOLDER, bg=BG_STATUS_BAR
                    ).pack(fill="x", pady=2)
        else:
            # Standard & Mini Direct Thermal Label Sticker Rolls
            for item in self.items:
                for cp in range(self.copies):
                    card = self._create_label_card(scroll_content, item, store_name, now_date, is_compact=False)
                    card.pack(fill="x", pady=6)

    def _cari_produk_item(self, item):
        barcode = str(item.get("barcode") or "").strip()
        prod_id = item.get("product_id")
        found = next(
            (p for p in (getattr(self, "products", []) or []) if (
                (barcode and p.get("barcode") == barcode) or
                (prod_id is not None and p.get("id") == prod_id)
            )),
            None
        )
        if found:
            return found
        return {
            "id": prod_id,
            "barcode": barcode,
            "name": item.get("product_name"),
            "code": item.get("code"),
            "sku": item.get("sku"),
            "unit": item.get("unit", "PCS"),
            "is_taxable": bool(item.get("is_taxable", False)),
            "rack_name": item.get("rack_name"),
            "sell_price": float(item.get("new_price") or item.get("old_price") or 0)
        }

    def _get_promo_info(self, item):
        p_name = str(item.get("product_name", "PRODUK")).upper()
        barcode = str(item.get("barcode", "0000000")).strip()
        reg_price = float(item.get("new_price") or item.get("old_price") or 0)

        if hasattr(self, "_cari_produk_item"):
            prod = self._cari_produk_item(item)
        else:
            prod = next((p for p in (getattr(self, "products", []) or []) if p.get("barcode") == barcode or p.get("id") == item.get("product_id")), None)
        if prod and reg_price <= 0:
            reg_price = float(prod.get("sell_price", 0))

        sku = (prod.get("sku") or prod.get("code") or "-") if prod else "-"
        rack_loc = (prod.get("rack_name") or prod.get("rack_id")) if prod else "RT,(E-4B)"
        prod_id = item.get("product_id") or (prod.get("id") if prod else None) or item.get("id") or 1
        prod_code = prod.get("code") if prod else None

        if prod_code and str(prod_code).strip():
            code_display = str(prod_code).strip()
        else:
            try:
                code_display = f"{int(prod_id):08d}"
            except (ValueError, TypeError):
                code_display = str(prod_id)

        active_promo = next(
            (pr for pr in (self.promotions or []) if pr.get("is_active") and pr.get("promo_type", "DIRECT_DISCOUNT") == "DIRECT_DISCOUNT" and (
                pr.get("product_id") == prod_id or (prod and pr.get("product_id") == prod.get("id"))
            )),
            None
        )

        if active_promo:
            disc_amt = float(active_promo.get("discount_amount") or 0)
            disc_pct = float(active_promo.get("discount_percent") or 0)
            if disc_amt > 0:
                member_price = max(0.0, reg_price - disc_amt)
            elif disc_pct > 0:
                member_price = max(0.0, reg_price * (1.0 - disc_pct / 100.0))
            else:
                member_price = reg_price

            start_d = active_promo.get("start_date")
            end_d = active_promo.get("end_date")
            if start_d and end_d:
                try:
                    s_str = datetime.strptime(str(start_d)[:10], "%Y-%m-%d").strftime("%d-%m-%y")
                    e_str = datetime.strptime(str(end_d)[:10], "%Y-%m-%d").strftime("%d-%m-%y")
                    period_str = f"{s_str} s.d {e_str}"
                except Exception:
                    period_str = f"{start_d} s.d {end_d}"
            else:
                period_str = "PROMO TERBATAS"

            badge_text = "KHUSUS MEMBER" if member_price < reg_price else "REGULER"
        else:
            member_disc_pct = get_pricetag_member_discount_pct(self.customers)
            if member_disc_pct > 0:
                member_price = max(0.0, reg_price * (1.0 - member_disc_pct / 100.0))
                now_dt = get_now_wib()
                period_str = f"01-{now_dt.strftime('%m-%y')} s.d 31-{now_dt.strftime('%m-%y')}"
                badge_text = "KHUSUS MEMBER"
            else:
                member_price = reg_price
                period_str = "HARGA REGULER"
                badge_text = "REGULER"

        now_date_str = get_now_wib().strftime("%d-%m-%y")

        return {
            "p_name": p_name,
            "sku": sku,
            "code_display": code_display,
            "rack_loc": rack_loc,
            "barcode": barcode,
            # ⚡ PPN-001 (FASE 3): produk yang dipakai menghitung harga di atas,
            # sehingga penanda is_taxable-nya pasti konsisten dengan harganya.
            "product": prod,
            "reg_price": reg_price,
            "member_price": member_price,
            "has_discount": member_price < reg_price,
            "period_str": period_str,
            "badge_text": badge_text,
            "now_date_str": now_date_str
        }

    def _create_label_card(self, parent, item, store_name, now_date, is_compact=False, is_6_col=False):
        is_promo = "PROMOSI" in self.tag_style.upper() or "KUNING" in self.tag_style.upper()

        if is_promo:
            info = self._get_promo_info(item)
            # ⚡ PPN-001 (FASE 3): harga di info masih EKSKLUSIF PPN -> konversi ke
            # harga bayar konsumen tepat sebelum digambar pada preview kertas.
            # Diskon member dihitung dari harga eksklusif, PPN ditambahkan setelahnya.
            reg_bayar = self._harga_bayar(info["reg_price"], info.get("product"))
            mbr_bayar = self._harga_bayar(info["member_price"], info.get("product"))
            reg_val = int(reg_bayar) if reg_bayar == int(reg_bayar) else reg_bayar
            reg_str = f"{reg_val:,}".replace(",", ".")
            mbr_val = int(mbr_bayar) if mbr_bayar == int(mbr_bayar) else mbr_bayar
            mbr_str = f"{mbr_val:,}".replace(",", ".")

            if is_compact:
                card = DashedGridCell(
                    parent, bg=PRINT_PAPER_WHITE, card_bg=PRINT_PAPER_YELLOW,
                    width=95 if is_6_col else 180,
                    height=94 if is_6_col else 135,
                    cell_pad=2 if is_6_col else 4,
                    outline=PRINT_LABEL_OUTLINE, dash=(4, 3)
                )
                content_parent = card.body
            else:
                card = tk.Frame(parent, bg=PRINT_PAPER_YELLOW, relief="solid", bd=1)
                content_parent = card

            body = tk.Frame(
                content_parent, bg=PRINT_PAPER_YELLOW,
                padx=2 if is_6_col else (6 if is_compact else 10),
                pady=1 if is_6_col else (4 if is_compact else 8)
            )
            body.pack(fill="both", expand=True)

            # 1. Product Name (Top)
            lbl_name = tk.Label(
                body, text=info["p_name"],
                font=(FONT_NAME, 6 if is_6_col else (8 if is_compact else 11), "bold"),
                fg=PRINT_INK_BLACK, bg=PRINT_PAPER_YELLOW,
                wraplength=82 if is_6_col else (180 if is_compact else 450),
                justify="left", anchor="w"
            )
            lbl_name.pack(fill="x", anchor="w")

            # 2. Row 2: SKU (left) & PLU Code / Shelf Location (right)
            r2 = tk.Frame(body, bg=PRINT_PAPER_YELLOW)
            r2.pack(fill="x", pady=(1 if not is_6_col else 0, 0))

            tk.Label(r2, text=info["sku"], font=(FONT_NAME, 5 if is_6_col else (7 if is_compact else 9), "bold"), fg=PRINT_INK_BLACK, bg=PRINT_PAPER_YELLOW).pack(side="left")
            r2_right = tk.Frame(r2, bg=PRINT_PAPER_YELLOW)
            r2_right.pack(side="right")
            tk.Label(r2_right, text=info["code_display"], font=(FONT_MONO_NAME, 5 if is_6_col else (7 if is_compact else 9), "bold"), fg=PRINT_INK_BLACK, bg=PRINT_PAPER_YELLOW).pack(anchor="e")
            if not is_6_col:
                tk.Label(r2_right, text=info["rack_loc"], font=(FONT_NAME, 6 if is_compact else 8, "bold"), fg=PRINT_INK_BLACK, bg=PRINT_PAPER_YELLOW).pack(anchor="e")

            has_discount = mbr_val < reg_val
            if has_discount:
                # 3. Row 3: Strikethrough Regular Price (left) & Badge (right)
                r3 = tk.Frame(body, bg=PRINT_PAPER_YELLOW)
                r3.pack(fill="x", pady=(0 if is_6_col else 2, 0 if is_6_col else 2))

                lbl_strike = tk.Label(
                    r3, text=f"Rp. {reg_str}",
                    font=(FONT_NAME, 5 if is_6_col else (8 if is_compact else 11), "bold overstrike"),
                    fg=TEXT_SECONDARY, bg=PRINT_PAPER_YELLOW
                )
                lbl_strike.pack(side="left")

                tk.Label(
                    r3, text="MEMBER" if is_6_col else info["badge_text"],
                    font=(FONT_NAME, 4 if is_6_col else (6 if is_compact else 8), "bold"),
                    fg=PRINT_INK_BLACK, bg=PRINT_PAPER_YELLOW
                ).pack(side="right")

                # 4. Row 4: Non-Member Price Row
                if not is_6_col:
                    r4 = tk.Frame(body, bg=PRINT_PAPER_YELLOW)
                    r4.pack(fill="x", pady=(1, 0))
                    tk.Label(r4, text="Non-Member    Rp", font=(FONT_NAME, 6 if is_compact else 8), fg=PRINT_INK_BLACK, bg=PRINT_PAPER_YELLOW).pack(side="left")
                    tk.Label(r4, text=f"{reg_str}", font=(FONT_NAME, 10 if is_compact else 15, "bold"), fg=PRINT_INK_BLACK, bg=PRINT_PAPER_YELLOW).pack(side="right")

                # 5. Row 5: Member Price Row (HUGE BOLD PROMO PRICE!)
                r5 = tk.Frame(body, bg=PRINT_PAPER_YELLOW)
                r5.pack(fill="x", pady=(0 if is_6_col else 1, 0 if is_6_col else 2))
                tk.Label(
                    r5, text="Mbr Rp" if is_6_col else "Member           Rp",
                    font=(FONT_NAME, 5 if is_6_col else (7 if is_compact else 10), "bold"),
                    fg=PRINT_INK_BLACK, bg=PRINT_PAPER_YELLOW
                ).pack(side="left", anchor="s")
                tk.Label(
                    r5, text=f"{mbr_str}",
                    font=(FONT_NAME, 9 if is_6_col else (14 if is_compact else 22), "bold"),
                    fg=PRINT_INK_BLACK, bg=PRINT_PAPER_YELLOW
                ).pack(side="right")

                # 6. Row 6: Update Date (left) & Promo Period (right)
                r6 = tk.Frame(body, bg=PRINT_PAPER_YELLOW)
                r6.pack(fill="x", pady=(0 if is_6_col else 2, 0 if is_6_col else 2))
                if not is_6_col:
                    tk.Label(r6, text=info["now_date_str"], font=(FONT_NAME, 6 if is_compact else 8), fg=PRINT_INK_BLACK, bg=PRINT_PAPER_YELLOW).pack(side="left")
                tk.Label(
                    r6, text=info["period_str"],
                    font=(FONT_NAME, 4 if is_6_col else (6 if is_compact else 8), "bold" if is_compact else "normal"),
                    fg=PRINT_INK_BLACK, bg=PRINT_PAPER_YELLOW
                ).pack(side="right" if not is_6_col else "left")

                # 7. BOTTOM BANNER: Solid Red Banner with Large Yellow PROMOSI Text
                banner = tk.Frame(content_parent, bg=PRINT_BANNER_RED, height=12 if is_6_col else (16 if is_compact else 22))
                banner.pack(fill="x", side="bottom")
                lbl_promo_txt = tk.Label(
                    banner, text="PROMOSI" if is_6_col else "P R O M O S I",
                    font=(FONT_NAME, 5 if is_6_col else (8 if is_compact else 12), "bold"),
                    fg=PRINT_PAPER_YELLOW, bg=PRINT_BANNER_RED, pady=1 if is_6_col else 2
                )
                lbl_promo_txt.pack(fill="x")
            else:
                # Format Reguler: Tidak ada coret harga dan tidak ada harga diskon fiktif
                r3 = tk.Frame(body, bg=PRINT_PAPER_YELLOW)
                r3.pack(fill="x", pady=(0 if is_6_col else 2, 0 if is_6_col else 2))
                tk.Label(
                    r3, text="HARGA PAS",
                    font=(FONT_NAME, 5 if is_6_col else (7 if is_compact else 9), "bold"),
                    fg=PRINT_INK_BLACK, bg=PRINT_PAPER_YELLOW
                ).pack(side="left")
                tk.Label(
                    r3, text="REGULER",
                    font=(FONT_NAME, 4 if is_6_col else (6 if is_compact else 8), "bold"),
                    fg=PRINT_INK_BLACK, bg=PRINT_PAPER_YELLOW
                ).pack(side="right")

                r5 = tk.Frame(body, bg=PRINT_PAPER_YELLOW)
                r5.pack(fill="x", pady=(0 if is_6_col else 1, 0 if is_6_col else 2))
                tk.Label(
                    r5, text="Rp",
                    font=(FONT_NAME, 5 if is_6_col else (7 if is_compact else 10), "bold"),
                    fg=PRINT_INK_BLACK, bg=PRINT_PAPER_YELLOW
                ).pack(side="left", anchor="s")
                tk.Label(
                    r5, text=f"{reg_str}",
                    font=(FONT_NAME, 9 if is_6_col else (14 if is_compact else 22), "bold"),
                    fg=PRINT_INK_BLACK, bg=PRINT_PAPER_YELLOW
                ).pack(side="right")

                r6 = tk.Frame(body, bg=PRINT_PAPER_YELLOW)
                r6.pack(fill="x", pady=(0 if is_6_col else 2, 0 if is_6_col else 2))
                tk.Label(
                    r6, text=f"Update: {info['now_date_str']}",
                    font=(FONT_NAME, 4 if is_6_col else (6 if is_compact else 8)),
                    fg=PRINT_INK_BLACK, bg=PRINT_PAPER_YELLOW
                ).pack(side="left")

                banner = tk.Frame(content_parent, bg=BG_DARK_TEAL, height=12 if is_6_col else (16 if is_compact else 22))
                banner.pack(fill="x", side="bottom")
                lbl_promo_txt = tk.Label(
                    banner, text="HARGA PAS" if is_6_col else "H A R G A   P A S",
                    font=(FONT_NAME, 5 if is_6_col else (8 if is_compact else 12), "bold"),
                    fg=TEXT_ON_DARK, bg=BG_DARK_TEAL, pady=1 if is_6_col else 2
                )
                lbl_promo_txt.pack(fill="x")

            return card

        else:
            # Standar Putih
            p_name = str(item.get("product_name", "PRODUK")).upper()
            barcode = str(item.get("barcode", "0000000000000")).strip()
            price = item.get("new_price", 0)
            # ⚡ PPN-001 (FASE 3): new_price eksklusif PPN -> gambar harga bayar konsumen
            price = self._harga_bayar(price, self._cari_produk_item(item))
            prod_id = item.get("product_id") or item.get("id") or 1
            try:
                code_display = f"{int(prod_id):07d}"
            except (ValueError, TypeError):
                code_display = barcode or str(prod_id)

            price_val = int(price) if price == int(price) else price
            price_str = f"{price_val:,}".replace(",", ".")
            now_date_str = get_now_wib().strftime("%d-%b-%Y")

            if is_compact:
                card = DashedGridCell(
                    parent, bg=PRINT_PAPER_WHITE, card_bg=PRINT_PAPER_WHITE,
                    width=95 if is_6_col else 180,
                    height=94 if is_6_col else 135,
                    cell_pad=2 if is_6_col else 4,
                    outline=PRINT_LABEL_OUTLINE, dash=(4, 3)
                )
                content_parent = card.body
            else:
                card = tk.Frame(parent, bg=PRINT_PAPER_WHITE, relief="solid", bd=1)
                content_parent = card

            inner_frame = tk.Frame(
                content_parent, bg=PRINT_PAPER_WHITE,
                padx=2 if is_6_col else (4 if is_compact else 8),
                pady=2 if is_6_col else (4 if is_compact else 8)
            )
            inner_frame.pack(fill="both", expand=True)

            # 1. Product Name (Top)
            lbl_name = tk.Label(
                inner_frame, text=p_name,
                font=(FONT_NAME, 6 if is_6_col else (9 if is_compact else 11), "bold"),
                fg=PRINT_INK_BLACK, bg=PRINT_PAPER_WHITE,
                wraplength=82 if is_6_col else (180 if is_compact else 450),
                justify="left", anchor="w"
            )
            lbl_name.pack(fill="x", anchor="w", pady=(0, 1 if is_6_col else 2))

            # 2. Giant Price Row (Rp. + Extra Large Bold Price Number)
            p_row = tk.Frame(inner_frame, bg=PRINT_PAPER_WHITE)
            p_row.pack(fill="both", expand=True, anchor="w", pady=(1 if is_6_col else 2, 1 if is_6_col else 4))

            lbl_rp = tk.Label(
                p_row, text="Rp.",
                font=(FONT_NAME, 6 if is_6_col else (11 if is_compact else 15), "bold"),
                fg=PRINT_INK_BLACK, bg=PRINT_PAPER_WHITE
            )
            lbl_rp.pack(side="left", anchor="s", pady=(0, 1 if is_6_col else 3))

            lbl_val = tk.Label(
                p_row, text=f"{price_str}",
                font=(FONT_NAME, 10 if is_6_col else (16 if is_compact else 30), "bold"),
                fg=PRINT_INK_BLACK, bg=PRINT_PAPER_WHITE
            )
            lbl_val.pack(side="left", anchor="w", padx=(1 if is_6_col else 3, 0))

            # 3. Bottom Row: PLU Code on Left, Update Date on Right
            f_row = tk.Frame(inner_frame, bg=PRINT_PAPER_WHITE)
            f_row.pack(fill="x", side="bottom", pady=(1 if is_6_col else 2, 0))

            lbl_code = tk.Label(
                f_row, text=code_display,
                font=(FONT_MONO_NAME, 5 if is_6_col else (8 if is_compact else 10), "bold"),
                fg=PRINT_INK_BLACK, bg=PRINT_PAPER_WHITE
            )
            lbl_code.pack(side="left")

            lbl_date = tk.Label(
                f_row, text=f"Upd:{now_date_str}" if is_6_col else f"Update :  {now_date_str}",
                font=(FONT_NAME, 4 if is_6_col else (7 if is_compact else 9)),
                fg=PRINT_INK_BLACK, bg=PRINT_PAPER_WHITE
            )
            lbl_date.pack(side="right")

            return card

    def destroy(self):
        try:
            self.unbind_all("<MouseWheel>")
        except Exception:
            pass
        super().destroy()

    def _confirm(self):
        is_thermal_p = is_thermal_printer(self.printer_name)
        type_desc = "Printer Kasir Thermal (Roll 58/80 mm)" if is_thermal_p else "Printer Dokumen Standar / Kantor (A4)"
        total_tags = len(self.items) * self.copies
        confirm_msg = (
            f"Konfirmasi Pengiriman ke Printer:\n\n"
            f"• Printer Tujuan : {self.printer_name}\n"
            f"  ({type_desc})\n"
            f"• Format Kertas  : {self.format_name}\n"
            f"• Total Label    : {len(self.items)} item x {self.copies} salinan ({total_tags} label)\n\n"
            f"Pastikan printer dalam kondisi AKTIF (Ready) dan kertas sudah terpasang.\n\n"
            f"Lanjutkan pengiriman cetakan ke printer sekarang?"
        )
        if not messagebox.askyesno("Konfirmasi Cetak Price Tag", confirm_msg, icon="question", parent=self):
            return

        self.close_modal()
        if self.on_print:
            self.on_print()


# =============================================================================
# DIALOG TAMBAH PRODUK MANUAL KE ANTREAN CETAK PRICE TAG (MULTI-PILIHAN)
# =============================================================================
class AddPriceTagQueueDialog(StandardModal):
    """⚡ Modern StandardModal: Dialog Tambah Produk ke Antrean Cetak Price Tag (Scan Satuan, Kategori, Rak, & Promosi Aktif)."""
    def __init__(self, parent, products=None, on_success=None):
        self.products = products or []
        self.on_success = on_success or (lambda: None)
        self._search_token = 0
        self._search_job = None
        self._last_results = []
        self._selected_prod = None

        # Data lookup & filter batch
        self.categories_list = []
        self.cat_products_raw = []
        self.cat_checked = {}  # prod_id -> bool

        self.racks_list = []
        self.rack_products_raw = []
        self.rack_checked = {}  # prod_id -> bool

        self.promotions_list = []
        self.promo_products_raw = []
        self.promo_checked = {}  # prod_id -> bool

        # ⚡ PPN-001 (FASE 3): tarif PPN untuk pratinjau harga rak di bawah entry harga.
        try:
            self.ppn_rate = float(getattr(parent, "ppn_rate", 0.0) or 0.0)
        except (TypeError, ValueError):
            self.ppn_rate = 0.0

        screen_w = parent.winfo_screenwidth() if hasattr(parent, "winfo_screenwidth") else 1280
        screen_h = parent.winfo_screenheight() if hasattr(parent, "winfo_screenheight") else 800
        dlg_w = min(1040, max(880, screen_w - 60))
        dlg_h = min(720, max(560, screen_h - 80))

        super().__init__(
            parent,
            title="Tambah Produk ke Antrean Cetak Price Tag",
            width=dlg_w,
            height=dlg_h,
            icon_symbol="",
            subtitle="Pilih metode: Scan Manual Satuan, Per Kategori Produk, Per Rak Display, atau Promosi Aktif",
            resizable=True,
            min_width=860,
            min_height=540
        )

        self._build_ui()
        if self.ppn_rate <= 0.0:
            self._load_ppn_config()
        self._load_master_lookups()

    def _load_ppn_config(self):
        """⚡ PPN-001 (FASE 3): fallback pengambilan tarif PPN untuk dialog ini."""
        def _fetch():
            return api_client.get_ppn_config()

        def _on_done(res):
            try:
                if not self.winfo_exists():
                    return
            except Exception:
                return
            try:
                self.ppn_rate = float((res or {}).get("ppn_rate") or 0.0)
            except (TypeError, ValueError):
                self.ppn_rate = 0.0
            self._update_ppn_info_label()

        def _on_error(err):
            self.ppn_rate = 0.0

        run_in_background(_fetch, on_done=_on_done, on_error=_on_error, root=self)

    def _load_master_lookups(self):
        """Memuat daftar kategori, rak, dan promosi aktif secara asinkron."""
        def _fetch():
            cats = api_client.get_categories() or []
            racks = api_client.get_racks() or []
            promos = api_client.get_promotions(is_active=True) or []
            return (
                cats.get("items", cats) if isinstance(cats, dict) else cats,
                racks.get("items", racks) if isinstance(racks, dict) else racks,
                promos.get("items", promos) if isinstance(promos, dict) else promos
            )

        def _on_done(res):
            if not self.winfo_exists():
                return
            cats, racks, promos = res
            self.categories_list = cats or []
            self.racks_list = racks or []
            self.promotions_list = promos or []

            # Populate Kategori Combobox
            cat_vals = ["Semua Kategori"] + [c.get("name", "") for c in self.categories_list if c.get("name")]
            if hasattr(self, "cb_cat"):
                self.cb_cat.configure(values=cat_vals)
                if cat_vals:
                    self.cb_cat.current(0)

            # Populate Rak Combobox
            rack_vals = ["Pilih Rak Display..."] + [f"{r.get('code', '')} - {r.get('name', '')}" for r in self.racks_list if r.get("name")]
            if hasattr(self, "cb_rack"):
                self.cb_rack.configure(values=rack_vals)
                if rack_vals:
                    self.cb_rack.current(0)

            # Populate Promosi Combobox
            promo_vals = ["SEMUA PROMOSI AKTIF"] + [f"[{p.get('code', '')}] {p.get('name', '')}" for p in self.promotions_list if p.get("name")]
            if hasattr(self, "cb_promo"):
                self.cb_promo.configure(values=promo_vals)
                if promo_vals:
                    self.cb_promo.current(0)

        def _on_err(err):
            pass

        run_in_background(_fetch, on_done=_on_done, on_error=_on_err, root=self)

    def _harga_bayar(self, price, product=None):
        return _hitung_harga_bayar(price, product, getattr(self, "ppn_rate", 0.0))

    def _update_ppn_info_label(self):
        if not hasattr(self, "lbl_ppn_info"):
            return
        rate = float(getattr(self, "ppn_rate", 0.0) or 0.0)
        if rate <= 0.0:
            self.lbl_ppn_info.configure(text="")
            self.lbl_ppn_info.pack_forget()
            return
        raw = self.ent_price.get().strip()
        try:
            harga = float(raw)
        except (TypeError, ValueError):
            self.lbl_ppn_info.configure(text="")
            self.lbl_ppn_info.pack_forget()
            return
        bayar = self._harga_bayar(harga, self._selected_prod)
        self.lbl_ppn_info.configure(text=f"Harga rak termasuk PPN: {format_rupiah(bayar)}")
        if not self.lbl_ppn_info.winfo_manager():
            self.lbl_ppn_info.pack(anchor="w", pady=(0, 8), after=self.ent_price)

    def _on_price_changed(self, event=None):
        self._update_ppn_info_label()

    def _value_text(self, p):
        code = str(p.get("code") or p.get("sku") or "-").strip()
        barcode = str(p.get("barcode") or "-").strip()
        desc = str(p.get("name") or "").strip()
        price = float(p.get("sell_price") or 0)
        return f"{code} - {barcode} - {desc} - {format_rupiah(price)}"

    def _build_ui(self):
        # 1. Universal Bottom Bar Action Button
        self.lbl_global_status = tk.Label(
            self.bottom_bar, text="", font=FONT_LABEL, fg=COLOR_CYAN, bg=self.bottom_bar.cget("bg")
        )
        self.lbl_global_status.pack(side="left", padx=SP_4)

        self.btn_submit = create_btn_success(
            self.bottom_bar, text="Masukkan ke Antrean", size="sm", command=self._do_submit
        )
        self.btn_submit.pack(side="right", padx=(0, 8))

        # 2. Main Notebook inside card_container
        self.notebook = ttk.Notebook(self.card_container)
        self.notebook.pack(fill="both", expand=True, padx=SP_4, pady=SP_4)
        self.notebook.bind("<<NotebookTabChanged>>", self._on_tab_changed)

        # Tab 1: Scan / Satuan Manual
        self.tab_single = tk.Frame(self.notebook, bg=BG_SURFACE_CARD)
        self.notebook.add(self.tab_single, text="  🔍 Scan / Item Satuan  ")
        self._build_tab_single()

        # Tab 2: Per Kategori Produk
        self.tab_cat = tk.Frame(self.notebook, bg=BG_SURFACE_CARD)
        self.notebook.add(self.tab_cat, text="  📂 Per Kategori Produk  ")
        self._build_tab_category()

        # Tab 3: Per Rak Display
        self.tab_rack = tk.Frame(self.notebook, bg=BG_SURFACE_CARD)
        self.notebook.add(self.tab_rack, text="  📍 Per Rak Display  ")
        self._build_tab_rack()

        # Tab 4: Promosi Aktif
        self.tab_promo = tk.Frame(self.notebook, bg=BG_SURFACE_CARD)
        self.notebook.add(self.tab_promo, text="  ⚡ Promosi Aktif  ")
        self._build_tab_promo()

    def _on_tab_changed(self, event=None):
        try:
            idx = self.notebook.index(self.notebook.select())
        except Exception:
            idx = 0
        if idx == 0:
            self.btn_submit.configure(text="Masukkan ke Antrean", command=self._do_submit, state="normal")
            if hasattr(self, "ent_prod"):
                self.ent_prod.focus_set()
        elif idx == 1:
            self._update_cat_count()
            if not self.cat_products_raw:
                self._load_cat_products()
        elif idx == 2:
            self._update_rack_count()
        elif idx == 3:
            self._update_promo_count()
            if not self.promo_products_raw:
                self._load_promo_products()

    # -------------------------------------------------------------------------
    # TAB 1: SCAN / ITEM SATUAN MANUAL
    # -------------------------------------------------------------------------
    def _build_tab_single(self):
        card = tk.Frame(self.tab_single, bg=BG_MODAL_CARD, padx=SP_24, pady=SP_16)
        card.pack(fill="both", expand=True)

        tk.Label(
            card, text="Cari Produk — ketik nama, SKU, kode, atau scan barcode *",
            font=FONT_LABEL, fg=TEXT_MUTED, bg=BG_MODAL_CARD
        ).pack(anchor="w", pady=(0, 4))

        self.ent_prod = tk.Entry(
            card, font=FONT_BODY, bg=BG_INPUT_MUTED, fg=TEXT_PRIMARY,
            relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS, insertbackground=TEXT_PRIMARY
        )
        self.ent_prod.pack(fill="x", pady=(0, 2), ipady=4)
        self.ent_prod.bind("<KeyRelease>", self._on_search_key)
        self.ent_prod.bind("<Return>", self._on_enter)

        self.listbox_wrap = tk.Frame(card, bg=BG_MODAL_CARD)
        self.lb_results = tk.Listbox(
            self.listbox_wrap, font=FONT_BODY, bg=BG_SURFACE_CARD, fg=TEXT_PRIMARY,
            relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_DEFAULT,
            activestyle="dotbox", selectmode="single", height=6
        )
        self.lb_scroll = ttk.Scrollbar(self.listbox_wrap, orient="vertical", command=self.lb_results.yview)
        self.lb_results.configure(yscrollcommand=self.lb_scroll.set)
        self.lb_results.pack(side="left", fill="both", expand=True)
        self.lb_scroll.pack(side="right", fill="y")
        self.lb_results.bind("<<ListboxSelect>>", self._on_product_selected)
        self.lb_results.bind("<Double-Button-1>", self._on_listbox_double)
        self.lb_results.bind("<Return>", self._on_enter)

        lbl_hint = tk.Label(
            card,
            text="* Ketik nama/barcode atau scan langsung, lalu tekan Enter. Klik salah satu hasil untuk memilih produk.",
            font=FONT_MICRO, fg=TEXT_MUTED, bg=BG_MODAL_CARD, justify="left", anchor="w"
        )
        lbl_hint.pack(anchor="w", pady=(6, 10))

        tk.Label(card, text="Harga Jual pada Label Rak (Rp) *", font=FONT_LABEL, fg=TEXT_MUTED, bg=BG_MODAL_CARD).pack(anchor="w", pady=(0, 4))
        self.ent_price = tk.Entry(
            card, font=FONT_SECTION, bg=BG_INPUT_MUTED, fg=TEXT_PRIMARY,
            relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS
        )
        self.ent_price.pack(fill="x", pady=(0, 8), ipady=4)
        self.ent_price.bind("<KeyRelease>", self._on_price_changed)

        self.lbl_ppn_info = tk.Label(
            card, text="", font=FONT_LABEL, fg=COLOR_BLUE, bg=BG_MODAL_CARD,
            justify="left", anchor="w"
        )
        self.lbl_ppn_info.pack(anchor="w", pady=(0, 8), after=self.ent_price)
        self._update_ppn_info_label()

        self.lbl_loading = tk.Label(card, text="", font=FONT_LABEL, fg=COLOR_WARNING, bg=BG_MODAL_CARD)
        self.lbl_loading.pack(anchor="w", pady=(0, 4))

        self.ent_prod.focus_set()

    def _apply_results(self, res, prefer_first=False):
        self._last_results = list(res)
        self.listbox_wrap.pack(fill="x", pady=(0, 2))
        self.lb_results.delete(0, "end")
        for p in res:
            self.lb_results.insert("end", self._value_text(p))
        if res:
            if prefer_first:
                self.lb_results.selection_set(0)
                self.lb_results.activate(0)
            else:
                self.lb_results.selection_clear(0, "end")
        else:
            self.lb_results.selection_clear(0, "end")

    def _on_search_key(self, event=None):
        if event is not None and getattr(event, "keysym", "") == "Return":
            return
        if event is not None and getattr(event, "keysym", "") in ("Up", "Down"):
            self._move_listbox_selection(event.keysym)
            return
        self._selected_prod = None
        if self._search_job is not None:
            try:
                self.after_cancel(self._search_job)
            except Exception:
                pass
            self._search_job = None
        q = self.ent_prod.get().strip()
        self._search_job = self.after(320, lambda: self._do_search(q))

    def _move_listbox_selection(self, direction):
        count = self.lb_results.size()
        if count == 0:
            return
        sel = self.lb_results.curselection()
        idx = sel[0] if sel else 0
        new_idx = max(0, idx - 1) if direction == "Up" else min(count - 1, idx + 1)
        self.lb_results.selection_clear(0, "end")
        self.lb_results.selection_set(new_idx)
        self.lb_results.activate(new_idx)
        self.lb_results.see(new_idx)

    def _do_search(self, q):
        token = self._search_token = self._search_token + 1
        if not q:
            self.lbl_loading.configure(text="")
            self.listbox_wrap.pack_forget()
            self._apply_results([], prefer_first=False)
            return

        self.lbl_loading.configure(text="Mencari produk...")

        def _task():
            return api_client.search_products_light(query=q, limit=50) or []

        def _done(res):
            if not self.winfo_exists() or token != self._search_token:
                return
            self.lbl_loading.configure(text="")
            if not res:
                self.listbox_wrap.pack_forget()
                self._apply_results([], prefer_first=False)
                return
            self._apply_results(res, prefer_first=False)

        def _err(err):
            if self.winfo_exists() and token == self._search_token:
                self.lbl_loading.configure(text="")
                self.listbox_wrap.pack_forget()
                self._apply_results([], prefer_first=False)

        run_in_background(_task, on_done=_done, on_error=_err, root=self)

    def _on_listbox_double(self, event=None):
        self._on_enter(event)

    def _on_enter(self, event=None):
        q = self.ent_prod.get().strip()
        if not q:
            return
        if self._selected_prod is not None:
            self.ent_price.focus_set()
            return
        for p in self._last_results:
            for key in ("barcode", "sku", "code"):
                val = str(p.get(key) or "")
                if val and val.lower() == q.lower():
                    self._select_product(p)
                    return
        idx = self.lb_results.curselection()
        if idx:
            self._select_product(self._last_results[idx[0]])
            return

        token = self._search_token = self._search_token + 1

        def _task():
            return api_client.search_products_light(query=q, limit=8) or []

        def _done(res):
            if not self.winfo_exists() or token != self._search_token:
                return
            if not res:
                self.lbl_loading.configure(text="")
                messagebox.showwarning("Tidak Ditemukan", f"Produk dengan kata kunci '{q}' tidak ditemukan.", parent=self)
                return
            self._apply_results(res, prefer_first=True)
            self._select_product(res[0])

        def _err(err):
            if self.winfo_exists() and token == self._search_token:
                self.lbl_loading.configure(text="")
                messagebox.showerror("Gagal Mencari", str(err), parent=self)

        run_in_background(_task, on_done=_done, on_error=_err, root=self)

    def _select_product(self, p):
        self._selected_prod = p
        self.ent_prod.delete(0, "end")
        self.ent_prod.insert(0, self._value_text(p))
        self.ent_price.delete(0, "end")
        self.ent_price.insert(0, str(int(p.get("sell_price", 0))))
        self._update_ppn_info_label()
        self.ent_price.focus_set()

    def _on_product_selected(self, event=None):
        idx = self.lb_results.curselection()
        if idx and 0 <= idx[0] < len(self._last_results):
            self._select_product(self._last_results[idx[0]])

    def _do_submit(self):
        prod = self._selected_prod
        if not prod:
            messagebox.showwarning("Peringatan", "Cari dan pilih produk terlebih dahulu!", parent=self)
            self.ent_prod.focus_set()
            return

        try:
            new_price = float(self.ent_price.get().strip())
            old_price = float(prod.get("sell_price", new_price))
        except ValueError:
            messagebox.showerror("Error", "Format harga jual tidak valid!", parent=self)
            return

        self.btn_submit.configure(state="disabled", text="Memproses...")
        self.ent_prod.configure(state="disabled")
        self.ent_price.configure(state="disabled")
        self.lbl_loading.configure(text="Sedang memasukkan produk ke antrean cetak...")

        def _task():
            st_id = client_config.get("store_id")
            return api_client.add_to_price_tag_queue(prod["id"], old_price, new_price, store_id=st_id)

        def _on_done(res):
            if not self.winfo_exists():
                return
            messagebox.showinfo("Sukses", res["message"], parent=self)
            self.on_success()
            self.close_modal()

        def _on_err(err):
            if not self.winfo_exists():
                return
            self.lbl_loading.configure(text="")
            self.btn_submit.configure(state="normal", text="Masukkan ke Antrean")
            self.ent_prod.configure(state="normal")
            self.ent_price.configure(state="normal")
            messagebox.showerror("Gagal", str(err), parent=self)

        run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)

    # -------------------------------------------------------------------------
    # TAB 2: PER KATEGORI PRODUK (BATCH)
    # -------------------------------------------------------------------------
    def _build_tab_category(self):
        top_bar = tk.Frame(self.tab_cat, bg=BG_SURFACE_CARD, padx=SP_12, pady=SP_8)
        top_bar.pack(fill="x")

        ds_filter_label(top_bar, text="Pilih Kategori:").pack(side="left", padx=(0, SP_4))
        self.cb_cat = ds_filter_combobox(
            top_bar, values=["Semua Kategori"], width=22,
            command=lambda _: self._load_cat_products()
        )
        self.cb_cat.pack(side="left", padx=(0, SP_12))

        ds_filter_label(top_bar, text="Cari:").pack(side="left", padx=(0, SP_4))
        self.ent_cat_q = ds_search_entry(
            top_bar, placeholder="Ketik nama / barcode...", width=160,
            command=self._filter_cat_tree
        )
        self.ent_cat_q.pack(side="left", padx=(0, SP_8))

        create_btn_primary(top_bar, text="Muat Produk", size="filter", command=self._load_cat_products).pack(side="left", padx=(0, SP_6))

        # Bottom Bar Inside Tab
        bot_bar = tk.Frame(self.tab_cat, bg=BG_SURFACE_CARD, padx=SP_12, pady=SP_6)
        bot_bar.pack(fill="x", side="bottom")

        create_btn_outline(bot_bar, text="☑ Pilih Semua", size="sm", command=self._cat_select_all).pack(side="left", padx=(0, SP_4))
        create_btn_secondary(bot_bar, text="☐ Batal Pilihan", size="sm", command=self._cat_deselect_all).pack(side="left", padx=(0, SP_12))

        self.lbl_cat_sel = tk.Label(bot_bar, text="0 produk dipilih", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD)
        self.lbl_cat_sel.pack(side="left", padx=SP_4)

        self.btn_cat_tab_submit = create_btn_success(
            bot_bar, text="+ Masukkan (0) Produk ke Antrean", size="sm", command=self._do_cat_submit
        )
        self.btn_cat_tab_submit.pack(side="right")

        # Treeview Table
        tree_box = tk.Frame(self.tab_cat, bg=BG_SURFACE_CARD, padx=SP_12, pady=SP_4)
        tree_box.pack(fill="both", expand=True)

        cols = ("check", "code", "barcode", "name", "category", "rack", "price")
        self.tree_cat = ttk.Treeview(tree_box, columns=cols, show="headings", selectmode="browse", height=12)
        specs = (
            ("check", "Pilih", scale_dpi(48), "center"),
            ("code", "Kode / SKU", scale_dpi(90), "center"),
            ("barcode", "Barcode", scale_dpi(120), "center"),
            ("name", "Nama Produk", scale_dpi(250), "w"),
            ("category", "Kategori", scale_dpi(120), "w"),
            ("rack", "Lokasi Rak", scale_dpi(95), "center"),
            ("price", "Harga Jual", scale_dpi(105), "e"),
        )
        for col_id, heading, w, anch in specs:
            self.tree_cat.heading(col_id, text=heading)
            self.tree_cat.column(col_id, width=w, anchor=anch)

        setup_treeview_zebra_striping(self.tree_cat)
        sb_y = ttk.Scrollbar(tree_box, orient="vertical", command=self.tree_cat.yview)
        sb_x = ttk.Scrollbar(tree_box, orient="horizontal", command=self.tree_cat.xview)
        self.tree_cat.configure(yscrollcommand=sb_y.set, xscrollcommand=sb_x.set)

        sb_x.pack(fill="x", side="bottom")
        self.tree_cat.pack(side="left", fill="both", expand=True)
        sb_y.pack(side="right", fill="y")

        self.tree_cat.bind("<Button-1>", self._on_cat_tree_click)
        self.tree_cat.bind("<space>", self._on_cat_tree_space)

    def _load_cat_products(self):
        sel_cat_str = self.cb_cat.get().strip()
        cat_id = None
        if sel_cat_str and sel_cat_str != "Semua Kategori":
            for c in self.categories_list:
                if c.get("name") == sel_cat_str:
                    cat_id = c.get("id")
                    break

        self.lbl_global_status.configure(text="Memuat produk kategori...")

        def _task():
            st_id = client_config.get("store_id")
            res = api_client.get_products(store_id=st_id, category_id=cat_id, limit=500, include_forecasting=False)
            return res.get("items", res) if isinstance(res, dict) else (res or [])

        def _done(items):
            if not self.winfo_exists():
                return
            self.lbl_global_status.configure(text="")
            self.cat_products_raw = items or []
            self.cat_checked.clear()
            self._filter_cat_tree()

        def _err(err):
            if self.winfo_exists():
                self.lbl_global_status.configure(text="")
                messagebox.showerror("Error", f"Gagal memuat produk:\n{err}", parent=self)

        run_in_background(_task, on_done=_done, on_error=_err, root=self)

    def _filter_cat_tree(self):
        q = self.ent_cat_q.get().strip().lower()
        self.tree_cat.delete(*self.tree_cat.get_children())
        idx = 0
        for p in self.cat_products_raw:
            p_name = str(p.get("name") or "").lower()
            p_code = str(p.get("code") or p.get("sku") or "").lower()
            p_bar = str(p.get("barcode") or "").lower()
            if q and (q not in p_name and q not in p_code and q not in p_bar):
                continue
            pid = p.get("id")
            chk = self.cat_checked.get(pid, False)
            sym = "☑" if chk else "☐"
            code = p.get("code") or p.get("sku") or "-"
            barcode = p.get("barcode") or "-"
            name = p.get("name") or "-"
            cat_name = p.get("category_name") or "-"
            rack_name = p.get("rack_name") or "-"
            price_str = format_rupiah(float(p.get("sell_price") or 0))
            self.tree_cat.insert("", "end", iid=str(pid), values=(sym, code, barcode, name, cat_name, rack_name, price_str), tags=(get_zebra_tag(idx),))
            idx += 1
        self._update_cat_count()

    def _on_cat_tree_click(self, event):
        row_id = self.tree_cat.identify_row(event.y)
        if row_id:
            try:
                pid = int(row_id)
                self.cat_checked[pid] = not self.cat_checked.get(pid, False)
                self._update_tree_row_symbol(self.tree_cat, row_id, self.cat_checked[pid])
                self._update_cat_count()
            except Exception:
                pass

    def _on_cat_tree_space(self, event):
        sel = self.tree_cat.selection()
        if sel:
            row_id = sel[0]
            try:
                pid = int(row_id)
                self.cat_checked[pid] = not self.cat_checked.get(pid, False)
                self._update_tree_row_symbol(self.tree_cat, row_id, self.cat_checked[pid])
                self._update_cat_count()
            except Exception:
                pass

    def _update_tree_row_symbol(self, tree, row_id, is_checked):
        vals = list(tree.item(row_id, "values"))
        if vals:
            vals[0] = "☑" if is_checked else "☐"
            tree.item(row_id, values=vals)

    def _cat_select_all(self):
        for item_id in self.tree_cat.get_children():
            try:
                pid = int(item_id)
                self.cat_checked[pid] = True
                self._update_tree_row_symbol(self.tree_cat, item_id, True)
            except Exception:
                pass
        self._update_cat_count()

    def _cat_deselect_all(self):
        for item_id in self.tree_cat.get_children():
            try:
                pid = int(item_id)
                self.cat_checked[pid] = False
                self._update_tree_row_symbol(self.tree_cat, item_id, False)
            except Exception:
                pass
        self._update_cat_count()

    def _update_cat_count(self):
        sel_count = sum(1 for chk in self.cat_checked.values() if chk)
        total_shown = len(self.tree_cat.get_children())
        self.lbl_cat_sel.configure(text=f"{sel_count} dari {total_shown} produk dipilih")
        btn_text = f"+ Masukkan ({sel_count}) Produk ke Antrean"
        self.btn_cat_tab_submit.configure(text=btn_text)
        self.btn_submit.configure(text=btn_text, command=self._do_cat_submit)

    def _do_cat_submit(self):
        selected_pids = [pid for pid, chk in self.cat_checked.items() if chk]
        if not selected_pids:
            messagebox.showwarning("Peringatan", "Pilih setidaknya satu produk untuk dimasukkan ke antrean!", parent=self)
            return

        self.btn_cat_tab_submit.configure(state="disabled", text="Memproses...")
        self.btn_submit.configure(state="disabled", text="Memproses...")
        self.lbl_global_status.configure(text=f"Memasukkan {len(selected_pids)} produk ke antrean...")

        def _task():
            st_id = client_config.get("store_id")
            return api_client.add_batch_to_price_tag_queue(product_ids=selected_pids, store_id=st_id)

        def _done(res):
            if not self.winfo_exists():
                return
            messagebox.showinfo("Sukses", res.get("message", "Produk berhasil ditambahkan!"), parent=self)
            self.on_success()
            self.close_modal()

        def _err(err):
            if not self.winfo_exists():
                return
            self.lbl_global_status.configure(text="")
            self.btn_cat_tab_submit.configure(state="normal")
            self.btn_submit.configure(state="normal")
            self._update_cat_count()
            messagebox.showerror("Gagal", str(err), parent=self)

        run_in_background(_task, on_done=_done, on_error=_err, root=self)

    # -------------------------------------------------------------------------
    # TAB 3: PER RAK DISPLAY (BATCH)
    # -------------------------------------------------------------------------
    def _build_tab_rack(self):
        top_bar = tk.Frame(self.tab_rack, bg=BG_SURFACE_CARD, padx=SP_12, pady=SP_8)
        top_bar.pack(fill="x")

        ds_filter_label(top_bar, text="Pilih Rak Display:").pack(side="left", padx=(0, SP_4))
        self.cb_rack = ds_filter_combobox(
            top_bar, values=["Pilih Rak Display..."], width=24,
            command=lambda _: self._load_rack_products()
        )
        self.cb_rack.pack(side="left", padx=(0, SP_12))

        ds_filter_label(top_bar, text="Cari:").pack(side="left", padx=(0, SP_4))
        self.ent_rack_q = ds_search_entry(
            top_bar, placeholder="Ketik nama / barcode...", width=160,
            command=self._filter_rack_tree
        )
        self.ent_rack_q.pack(side="left", padx=(0, SP_8))

        create_btn_primary(top_bar, text="Muat Produk Rak", size="filter", command=self._load_rack_products).pack(side="left", padx=(0, SP_6))

        # Bottom Bar Inside Tab
        bot_bar = tk.Frame(self.tab_rack, bg=BG_SURFACE_CARD, padx=SP_12, pady=SP_6)
        bot_bar.pack(fill="x", side="bottom")

        create_btn_outline(bot_bar, text="☑ Pilih Semua", size="sm", command=self._rack_select_all).pack(side="left", padx=(0, SP_4))
        create_btn_secondary(bot_bar, text="☐ Batal Pilihan", size="sm", command=self._rack_deselect_all).pack(side="left", padx=(0, SP_12))

        self.lbl_rack_sel = tk.Label(bot_bar, text="0 produk dipilih", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD)
        self.lbl_rack_sel.pack(side="left", padx=SP_4)

        self.btn_rack_tab_submit = create_btn_success(
            bot_bar, text="+ Masukkan (0) Produk ke Antrean", size="sm", command=self._do_rack_submit
        )
        self.btn_rack_tab_submit.pack(side="right")

        # Treeview Table
        tree_box = tk.Frame(self.tab_rack, bg=BG_SURFACE_CARD, padx=SP_12, pady=SP_4)
        tree_box.pack(fill="both", expand=True)

        cols = ("check", "code", "barcode", "name", "rack", "unit", "price")
        self.tree_rack = ttk.Treeview(tree_box, columns=cols, show="headings", selectmode="browse", height=12)
        specs = (
            ("check", "Pilih", scale_dpi(48), "center"),
            ("code", "Kode / SKU", scale_dpi(90), "center"),
            ("barcode", "Barcode", scale_dpi(120), "center"),
            ("name", "Nama Produk", scale_dpi(260), "w"),
            ("rack", "Lokasi Rak", scale_dpi(120), "center"),
            ("unit", "Satuan", scale_dpi(80), "center"),
            ("price", "Harga Jual", scale_dpi(105), "e"),
        )
        for col_id, heading, w, anch in specs:
            self.tree_rack.heading(col_id, text=heading)
            self.tree_rack.column(col_id, width=w, anchor=anch)

        setup_treeview_zebra_striping(self.tree_rack)
        sb_y = ttk.Scrollbar(tree_box, orient="vertical", command=self.tree_rack.yview)
        sb_x = ttk.Scrollbar(tree_box, orient="horizontal", command=self.tree_rack.xview)
        self.tree_rack.configure(yscrollcommand=sb_y.set, xscrollcommand=sb_x.set)

        sb_x.pack(fill="x", side="bottom")
        self.tree_rack.pack(side="left", fill="both", expand=True)
        sb_y.pack(side="right", fill="y")

        self.tree_rack.bind("<Button-1>", self._on_rack_tree_click)
        self.tree_rack.bind("<space>", self._on_rack_tree_space)

    def _load_rack_products(self):
        sel_rack_str = self.cb_rack.get().strip()
        rack_id = None
        for r in self.racks_list:
            if f"{r.get('code', '')} - {r.get('name', '')}" == sel_rack_str:
                rack_id = r.get("id")
                break

        if not rack_id:
            messagebox.showinfo("Petunjuk", "Silakan pilih salah satu Rak Display terlebih dahulu.", parent=self)
            return

        self.lbl_global_status.configure(text="Memuat produk di rak...")

        def _task():
            st_id = client_config.get("store_id")
            res = api_client.get_products(store_id=st_id, rack_id=rack_id, limit=500, include_forecasting=False)
            return res.get("items", res) if isinstance(res, dict) else (res or [])

        def _done(items):
            if not self.winfo_exists():
                return
            self.lbl_global_status.configure(text="")
            self.rack_products_raw = items or []
            self.rack_checked.clear()
            self._filter_rack_tree()

        def _err(err):
            if self.winfo_exists():
                self.lbl_global_status.configure(text="")
                messagebox.showerror("Error", f"Gagal memuat produk rak:\n{err}", parent=self)

        run_in_background(_task, on_done=_done, on_error=_err, root=self)

    def _filter_rack_tree(self):
        q = self.ent_rack_q.get().strip().lower()
        self.tree_rack.delete(*self.tree_rack.get_children())
        idx = 0
        for p in self.rack_products_raw:
            p_name = str(p.get("name") or "").lower()
            p_code = str(p.get("code") or p.get("sku") or "").lower()
            p_bar = str(p.get("barcode") or "").lower()
            if q and (q not in p_name and q not in p_code and q not in p_bar):
                continue
            pid = p.get("id")
            chk = self.rack_checked.get(pid, False)
            sym = "☑" if chk else "☐"
            code = p.get("code") or p.get("sku") or "-"
            barcode = p.get("barcode") or "-"
            name = p.get("name") or "-"
            rack_name = p.get("rack_name") or "-"
            unit = p.get("unit") or "PCS"
            price_str = format_rupiah(float(p.get("sell_price") or 0))
            self.tree_rack.insert("", "end", iid=str(pid), values=(sym, code, barcode, name, rack_name, unit, price_str), tags=(get_zebra_tag(idx),))
            idx += 1
        self._update_rack_count()

    def _on_rack_tree_click(self, event):
        row_id = self.tree_rack.identify_row(event.y)
        if row_id:
            try:
                pid = int(row_id)
                self.rack_checked[pid] = not self.rack_checked.get(pid, False)
                self._update_tree_row_symbol(self.tree_rack, row_id, self.rack_checked[pid])
                self._update_rack_count()
            except Exception:
                pass

    def _on_rack_tree_space(self, event):
        sel = self.tree_rack.selection()
        if sel:
            row_id = sel[0]
            try:
                pid = int(row_id)
                self.rack_checked[pid] = not self.rack_checked.get(pid, False)
                self._update_tree_row_symbol(self.tree_rack, row_id, self.rack_checked[pid])
                self._update_rack_count()
            except Exception:
                pass

    def _rack_select_all(self):
        for item_id in self.tree_rack.get_children():
            try:
                pid = int(item_id)
                self.rack_checked[pid] = True
                self._update_tree_row_symbol(self.tree_rack, item_id, True)
            except Exception:
                pass
        self._update_rack_count()

    def _rack_deselect_all(self):
        for item_id in self.tree_rack.get_children():
            try:
                pid = int(item_id)
                self.rack_checked[pid] = False
                self._update_tree_row_symbol(self.tree_rack, item_id, False)
            except Exception:
                pass
        self._update_rack_count()

    def _update_rack_count(self):
        sel_count = sum(1 for chk in self.rack_checked.values() if chk)
        total_shown = len(self.tree_rack.get_children())
        self.lbl_rack_sel.configure(text=f"{sel_count} dari {total_shown} produk dipilih")
        btn_text = f"+ Masukkan ({sel_count}) Produk ke Antrean"
        self.btn_rack_tab_submit.configure(text=btn_text)
        self.btn_submit.configure(text=btn_text, command=self._do_rack_submit)

    def _do_rack_submit(self):
        selected_pids = [pid for pid, chk in self.rack_checked.items() if chk]
        if not selected_pids:
            messagebox.showwarning("Peringatan", "Pilih setidaknya satu produk untuk dimasukkan ke antrean!", parent=self)
            return

        self.btn_rack_tab_submit.configure(state="disabled", text="Memproses...")
        self.btn_submit.configure(state="disabled", text="Memproses...")
        self.lbl_global_status.configure(text=f"Memasukkan {len(selected_pids)} produk ke antrean...")

        def _task():
            st_id = client_config.get("store_id")
            return api_client.add_batch_to_price_tag_queue(product_ids=selected_pids, store_id=st_id)

        def _done(res):
            if not self.winfo_exists():
                return
            messagebox.showinfo("Sukses", res.get("message", "Produk berhasil ditambahkan!"), parent=self)
            self.on_success()
            self.close_modal()

        def _err(err):
            if not self.winfo_exists():
                return
            self.lbl_global_status.configure(text="")
            self.btn_rack_tab_submit.configure(state="normal")
            self.btn_submit.configure(state="normal")
            self._update_rack_count()
            messagebox.showerror("Gagal", str(err), parent=self)

        run_in_background(_task, on_done=_done, on_error=_err, root=self)

    # -------------------------------------------------------------------------
    # TAB 4: PROMOSI AKTIF (BATCH)
    # -------------------------------------------------------------------------
    def _build_tab_promo(self):
        top_bar = tk.Frame(self.tab_promo, bg=BG_SURFACE_CARD, padx=SP_12, pady=SP_8)
        top_bar.pack(fill="x")

        ds_filter_label(top_bar, text="Pilih Promosi:").pack(side="left", padx=(0, SP_4))
        self.cb_promo = ds_filter_combobox(
            top_bar, values=["SEMUA PROMOSI AKTIF"], width=26,
            command=lambda _: self._load_promo_products()
        )
        self.cb_promo.pack(side="left", padx=(0, SP_12))

        ds_filter_label(top_bar, text="Cari:").pack(side="left", padx=(0, SP_4))
        self.ent_promo_q = ds_search_entry(
            top_bar, placeholder="Ketik nama / barcode...", width=160,
            command=self._filter_promo_tree
        )
        self.ent_promo_q.pack(side="left", padx=(0, SP_8))

        create_btn_primary(top_bar, text="Muat Produk Promo", size="filter", command=self._load_promo_products).pack(side="left", padx=(0, SP_6))

        # Bottom Bar Inside Tab
        bot_bar = tk.Frame(self.tab_promo, bg=BG_SURFACE_CARD, padx=SP_12, pady=SP_6)
        bot_bar.pack(fill="x", side="bottom")

        create_btn_outline(bot_bar, text="☑ Pilih Semua", size="sm", command=self._promo_select_all).pack(side="left", padx=(0, SP_4))
        create_btn_secondary(bot_bar, text="☐ Batal Pilihan", size="sm", command=self._promo_deselect_all).pack(side="left", padx=(0, SP_12))

        self.lbl_promo_sel = tk.Label(bot_bar, text="0 produk promo dipilih", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD)
        self.lbl_promo_sel.pack(side="left", padx=SP_4)

        self.btn_promo_tab_submit = create_btn_success(
            bot_bar, text="+ Masukkan (0) Produk Promo ke Antrean", size="sm", command=self._do_promo_submit
        )
        self.btn_promo_tab_submit.pack(side="right")

        # Treeview Table
        tree_box = tk.Frame(self.tab_promo, bg=BG_SURFACE_CARD, padx=SP_12, pady=SP_4)
        tree_box.pack(fill="both", expand=True)

        cols = ("check", "promo", "type", "code", "name", "reg_price", "promo_price", "period")
        self.tree_promo = ttk.Treeview(tree_box, columns=cols, show="headings", selectmode="browse", height=12)
        specs = (
            ("check", "Pilih", scale_dpi(48), "center"),
            ("promo", "Nama Promosi", scale_dpi(170), "w"),
            ("type", "Tipe Promo", scale_dpi(110), "center"),
            ("code", "Kode / SKU", scale_dpi(90), "center"),
            ("name", "Nama Produk", scale_dpi(230), "w"),
            ("reg_price", "Harga Normal", scale_dpi(105), "e"),
            ("promo_price", "Harga Promo", scale_dpi(105), "e"),
            ("period", "Periode Promo", scale_dpi(130), "center"),
        )
        for col_id, heading, w, anch in specs:
            self.tree_promo.heading(col_id, text=heading)
            self.tree_promo.column(col_id, width=w, anchor=anch)

        setup_treeview_zebra_striping(self.tree_promo)
        sb_y = ttk.Scrollbar(tree_box, orient="vertical", command=self.tree_promo.yview)
        sb_x = ttk.Scrollbar(tree_box, orient="horizontal", command=self.tree_promo.xview)
        self.tree_promo.configure(yscrollcommand=sb_y.set, xscrollcommand=sb_x.set)

        sb_x.pack(fill="x", side="bottom")
        self.tree_promo.pack(side="left", fill="both", expand=True)
        sb_y.pack(side="right", fill="y")

        self.tree_promo.bind("<Button-1>", self._on_promo_tree_click)
        self.tree_promo.bind("<space>", self._on_promo_tree_space)

    def _load_promo_products(self):
        sel_promo_str = self.cb_promo.get().strip()

        target_promos = []
        if sel_promo_str == "SEMUA PROMOSI AKTIF" or not sel_promo_str:
            target_promos = self.promotions_list
        else:
            for pr in self.promotions_list:
                if f"[{pr.get('code', '')}] {pr.get('name', '')}" == sel_promo_str:
                    target_promos = [pr]
                    break

        self.lbl_global_status.configure(text="Mengumpulkan produk promosi...")

        def _task():
            promo_items = []
            seen_pids = set()

            for pr in target_promos:
                p_id = pr.get("product_id")
                c_id = pr.get("category_id")
                disc_amt = float(pr.get("discount_amount") or 0)
                disc_pct = float(pr.get("discount_percent") or 0)
                p_name = pr.get("name") or "Promosi"
                p_type = pr.get("promo_type") or "DIRECT_DISCOUNT"
                period_str = f"{str(pr.get('start_date') or '')[:10]} s/d {str(pr.get('end_date') or '')[:10]}"

                prods_to_process = []
                if p_id:
                    p = api_client.get_product(p_id) if hasattr(api_client, "get_product") else None
                    if p:
                        prods_to_process.append(p)
                    elif pr.get("product_name"):
                        prods_to_process.append({
                            "id": p_id,
                            "name": pr.get("product_name"),
                            "code": pr.get("product_sku"),
                            "barcode": pr.get("product_barcode"),
                            "sell_price": float(pr.get("product_sell_price") or pr.get("sell_price") or 0)
                        })
                elif c_id:
                    st_id = client_config.get("store_id")
                    cat_res = api_client.get_products(store_id=st_id, category_id=c_id, limit=200, include_forecasting=False)
                    cat_items = cat_res.get("items", cat_res) if isinstance(cat_res, dict) else (cat_res or [])
                    prods_to_process.extend(cat_items)

                for prod in prods_to_process:
                    pid = prod.get("id")
                    if not pid or pid in seen_pids:
                        continue
                    seen_pids.add(pid)
                    reg_p = float(prod.get("sell_price") or 0)
                    if disc_amt > 0:
                        promo_p = max(0.0, reg_p - disc_amt)
                    elif disc_pct > 0:
                        promo_p = max(0.0, reg_p * (1.0 - (disc_pct / 100.0)))
                    else:
                        promo_p = reg_p

                    promo_items.append({
                        "id": pid,
                        "product_id": pid,
                        "code": prod.get("code") or prod.get("sku") or "-",
                        "barcode": prod.get("barcode") or "-",
                        "name": prod.get("name") or "-",
                        "reg_price": reg_p,
                        "promo_price": promo_p,
                        "promo_name": p_name,
                        "promo_type": p_type,
                        "period": period_str
                    })

            return promo_items

        def _done(items):
            if not self.winfo_exists():
                return
            self.lbl_global_status.configure(text="")
            self.promo_products_raw = items or []
            self.promo_checked.clear()
            self._filter_promo_tree()

        def _err(err):
            if self.winfo_exists():
                self.lbl_global_status.configure(text="")
                messagebox.showerror("Error", f"Gagal memuat produk promosi:\n{err}", parent=self)

        run_in_background(_task, on_done=_done, on_error=_err, root=self)

    def _filter_promo_tree(self):
        q = self.ent_promo_q.get().strip().lower()
        self.tree_promo.delete(*self.tree_promo.get_children())
        idx = 0
        for it in self.promo_products_raw:
            p_name = str(it.get("name") or "").lower()
            p_code = str(it.get("code") or "").lower()
            p_bar = str(it.get("barcode") or "").lower()
            pr_name = str(it.get("promo_name") or "").lower()
            if q and (q not in p_name and q not in p_code and q not in p_bar and q not in pr_name):
                continue
            pid = it.get("product_id")
            chk = self.promo_checked.get(pid, False)
            sym = "☑" if chk else "☐"
            self.tree_promo.insert(
                "", "end", iid=str(pid),
                values=(
                    sym,
                    it.get("promo_name", "-"),
                    it.get("promo_type", "-"),
                    it.get("code", "-"),
                    it.get("name", "-"),
                    format_rupiah(it.get("reg_price", 0)),
                    format_rupiah(it.get("promo_price", 0)),
                    it.get("period", "-")
                ),
                tags=(get_zebra_tag(idx),)
            )
            idx += 1
        self._update_promo_count()

    def _on_promo_tree_click(self, event):
        row_id = self.tree_promo.identify_row(event.y)
        if row_id:
            try:
                pid = int(row_id)
                self.promo_checked[pid] = not self.promo_checked.get(pid, False)
                self._update_tree_row_symbol(self.tree_promo, row_id, self.promo_checked[pid])
                self._update_promo_count()
            except Exception:
                pass

    def _on_promo_tree_space(self, event):
        sel = self.tree_promo.selection()
        if sel:
            row_id = sel[0]
            try:
                pid = int(row_id)
                self.promo_checked[pid] = not self.promo_checked.get(pid, False)
                self._update_tree_row_symbol(self.tree_promo, row_id, self.promo_checked[pid])
                self._update_promo_count()
            except Exception:
                pass

    def _promo_select_all(self):
        for item_id in self.tree_promo.get_children():
            try:
                pid = int(item_id)
                self.promo_checked[pid] = True
                self._update_tree_row_symbol(self.tree_promo, item_id, True)
            except Exception:
                pass
        self._update_promo_count()

    def _promo_deselect_all(self):
        for item_id in self.tree_promo.get_children():
            try:
                pid = int(item_id)
                self.promo_checked[pid] = False
                self._update_tree_row_symbol(self.tree_promo, item_id, False)
            except Exception:
                pass
        self._update_promo_count()

    def _update_promo_count(self):
        sel_count = sum(1 for chk in self.promo_checked.values() if chk)
        total_shown = len(self.tree_promo.get_children())
        self.lbl_promo_sel.configure(text=f"{sel_count} dari {total_shown} produk promo dipilih")
        btn_text = f"+ Masukkan ({sel_count}) Produk Promo ke Antrean"
        self.btn_promo_tab_submit.configure(text=btn_text)
        self.btn_submit.configure(text=btn_text, command=self._do_promo_submit)

    def _do_promo_submit(self):
        selected_pids = {pid for pid, chk in self.promo_checked.items() if chk}
        if not selected_pids:
            messagebox.showwarning("Peringatan", "Pilih setidaknya satu produk promosi untuk dimasukkan ke antrean!", parent=self)
            return

        batch_items = []
        for it in self.promo_products_raw:
            pid = it.get("product_id")
            if pid in selected_pids:
                batch_items.append({
                    "product_id": pid,
                    "old_price": it.get("reg_price"),
                    "new_price": it.get("promo_price")
                })

        self.btn_promo_tab_submit.configure(state="disabled", text="Memproses...")
        self.btn_submit.configure(state="disabled", text="Memproses...")
        self.lbl_global_status.configure(text=f"Memasukkan {len(batch_items)} produk promosi ke antrean...")

        def _task():
            st_id = client_config.get("store_id")
            return api_client.add_batch_to_price_tag_queue(items=batch_items, store_id=st_id)

        def _done(res):
            if not self.winfo_exists():
                return
            messagebox.showinfo("Sukses", res.get("message", "Produk promosi berhasil ditambahkan!"), parent=self)
            self.on_success()
            self.close_modal()

        def _err(err):
            if not self.winfo_exists():
                return
            self.lbl_global_status.configure(text="")
            self.btn_promo_tab_submit.configure(state="normal")
            self.btn_submit.configure(state="normal")
            self._update_promo_count()
            messagebox.showerror("Gagal", str(err), parent=self)

        run_in_background(_task, on_done=_done, on_error=_err, root=self)
