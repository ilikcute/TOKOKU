import os
import sys
from pathlib import Path
import json
import tkinter as tk
from tkinter import ttk, messagebox
from datetime import datetime
from PIL import Image, ImageDraw, ImageFont, ImageTk

from desktop.styles import (
    BG_INPUT_FIELD,
    BG_INPUT_MUTED,
    BG_MAIN,
    BG_MODAL_CANVAS,
    BG_MODAL_CARD,
    BG_SIDEBAR_TEAL,
    BG_SURFACE_CARD,
    BG_TEAL_TINT,
    BORDER_CONTROL,
    BORDER_DEFAULT,
    BORDER_FOCUS,
    COLOR_BLUE,
    COLOR_CYAN,
    COLOR_GREEN,
    COLOR_PRIMARY,
    COLOR_SUCCESS,
    COLOR_WARNING,
    FONT_MONO,
    FONT_MONO_NAME,
    FONT_NAME,
    PRINT_INK_BLACK,
    PRINT_PAPER_WHITE,
    TEXT_AMBER_LIGHT,
    TEXT_EMERALD_LIGHT,
    TEXT_MUTED,
    TEXT_ON_DARK,
    TEXT_PLACEHOLDER,
    TEXT_PRIMARY,
    TEXT_RED_LIGHT,
    TEXT_SECONDARY,
    TEXT_TEAL_LIGHT,
    attach_focus_lifecycle,
    center_window,
    format_rupiah,
    get_zebra_tag,
    scale_dpi,
    setup_treeview_zebra_striping,
)
from desktop.design_system import (
    FONT_SECTION, FONT_SUB_SECTION, FONT_EMPHASIS, FONT_BODY, FONT_LABEL, FONT_MICRO,
    FlatCardFrame, ds_filter_label, ds_search_entry, ds_filter_combobox
)
from desktop.spacing import SP_4, SP_6, SP_8, SP_12, SP_16, SP_24, SP_32
from desktop.api_client import api_client, run_in_background
from desktop.config import client_config, update_client_config
from desktop.thermal_printer import (
    _format_safe_prod_id,
    DEFAULT_BARCODE_LABEL_CALIBRATION,
    resolve_barcode_label_calibration,
    print_barcode_labels_to_printer,
    is_thermal_printer,
    get_default_windows_printer,
    get_receipts_dir,
)
from desktop.views.modal_helper import StandardModal, attach_toplevel_close_restore, bind_local_mousewheel
from desktop.views.pagination_helper import TablePaginator
from desktop.views.station_config_dialog import detect_installed_printers
from desktop.views.button_helper import (
    create_btn_primary, create_btn_danger,
    create_btn_secondary, create_btn_outline,
    create_btn_save, create_btn_cancel
)
from desktop.views.view_mixins import ManualQueuePickerMixin
import logging
from desktop.styles import FONT_HERO, FONT_ITALIC
logger = logging.getLogger(__name__)

_BARCODE_QUEUE_FILE = Path(os.getenv("APPDATA", Path.home() / "AppData" / "Roaming")) / "TOKOKU" / "barcode_print_queue.json"


def _resolve_barcode_str(prod: dict) -> str:
    raw_bc = prod.get("barcode")
    s_bc = str(raw_bc).strip() if raw_bc is not None else ""
    if s_bc and s_bc.lower() != "none":
        return s_bc
    p_code = prod.get("code") or prod.get("sku") or _format_safe_prod_id(prod.get("id"), 8)
    return str(p_code).strip()


def _normalize_queue_key(raw_key):
    if isinstance(raw_key, str) and raw_key.isdigit():
        return int(raw_key)
    return raw_key


def _setup_scrolled_canvas(parent, canvas, sheet, pad: int = 10):
    """Pack scrollbars sebelum canvas agar scrollbar horizontal membentang penuh di bawah preview."""
    sb_y = ttk.Scrollbar(parent, orient="vertical", command=canvas.yview)
    sb_x = ttk.Scrollbar(parent, orient="horizontal", command=canvas.xview)
    canvas.configure(yscrollcommand=sb_y.set, xscrollcommand=sb_x.set)
    sb_y.pack(side="right", fill="y")
    sb_x.pack(side="bottom", fill="x")
    canvas.pack(side="left", fill="both", expand=True)

    def _sync_scrollregion(_=None):
        bbox = canvas.bbox("all")
        if bbox:
            canvas.configure(scrollregion=(0, 0, bbox[2] + pad, bbox[3] + pad))

    sheet.bind("<Configure>", _sync_scrollregion)
    bind_local_mousewheel(sheet, canvas, shift_x=True)


class BarcodePrintView(tk.Frame):
    """
    Modul Cetak Barcode Produk & Handbook Kasir POS
    Fokus pada pencetakan barcode khusus untuk produk tanpa barcode pabrikan (barang curah, repack,
    produk lokal/toko) agar kasir dapat memindai langsung pada kemasan atau melalui Buku Katalog Kasir.
    
    Performa Cepat: Tidak memuat seluruh master produk di awal secara otomatis. Antrean dimulai dalam
    keadaan bersih dan produk ditambahkan secara spesifik sesuai kebutuhan pencetakan.
    """
    def __init__(self, parent, main_app=None):
        super().__init__(parent, bg=BG_MAIN)
        self.main_app = main_app
        self.catalog_cache = None  # Cache on-demand untuk master katalog
        self.category_cache = None
        
        # State antrean cetak: {product_id: {'product': prod, 'qty': int, 'selected': bool}}
        # Dipersistensikan secara aman ke file lokal APPDATA
        self.queue_data = self._load_queue_from_disk()
        self.barcode_img_cache = {}

        self.filtered_queue_keys = []
        self._mockup_job = None
        self._build_ui()

    def destroy(self):
        if getattr(self, "_mockup_job", None) is not None:
            try:
                self.after_cancel(self._mockup_job)
            except Exception:
                pass
            self._mockup_job = None
        if hasattr(self, "barcode_img_cache"):
            self.barcode_img_cache.clear()
        super().destroy()

    def _load_queue_from_disk(self) -> dict:
        try:
            if _BARCODE_QUEUE_FILE.exists():
                with open(_BARCODE_QUEUE_FILE, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    if isinstance(data, dict):
                        return {_normalize_queue_key(k): v for k, v in data.items()}
        except Exception as e:
            logger.warning(f"[BarcodeQueue] Gagal memuat antrean cetak dari disk: {e}")
        return {}

    def _find_queue_key(self, item_id):
        norm = _normalize_queue_key(item_id)
        if norm in self.queue_data:
            return norm
        if item_id in self.queue_data:
            return item_id
        return None

    def _save_queue_to_disk(self):
        try:
            _BARCODE_QUEUE_FILE.parent.mkdir(parents=True, exist_ok=True)
            with open(_BARCODE_QUEUE_FILE, "w", encoding="utf-8") as f:
                json.dump(self.queue_data, f, indent=2, ensure_ascii=False)
        except Exception as e:
            logger.warning(f"[BarcodeQueue] Gagal menyimpan antrean cetak ke disk: {e}")

    def _build_ui(self):
        container = tk.Frame(self, bg=BG_MAIN, padx=SP_16, pady=8)
        container.pack(fill="both", expand=True)

        # 1. HEADER CONTROL TOOLBAR CARD
        header_card = FlatCardFrame(container, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        header_card.pack(fill="x", pady=(0, 8))

        h_inner = tk.Frame(header_card, bg=BG_SURFACE_CARD, padx=12, pady=8)
        h_inner.pack(fill="x")

        # Row 1: Title & Main Action Buttons (PACK BUTTONS FIRST on right to prevent squeezing on 1366x768)
        r1 = tk.Frame(h_inner, bg=BG_SURFACE_CARD)
        r1.pack(fill="x", pady=(0, 4))

        act_frame = tk.Frame(r1, bg=BG_SURFACE_CARD)
        act_frame.pack(side="right")

        btn_print_preview = create_btn_primary(
            act_frame, text="Cetak Barcode", size="sm", command=self._open_print_dialog
        )
        btn_print_preview.pack(side="right", padx=(4, 0))

        btn_add_manual = create_btn_secondary(
            act_frame, text="Tambah Produk Manual", size="sm", command=self._open_add_manual_dialog
        )
        btn_add_manual.pack(side="right", padx=SP_4)

        btn_delete_sel = create_btn_danger(
            act_frame, text="Hapus Item", size="sm", command=self._delete_selected_from_queue
        )
        btn_delete_sel.pack(side="right", padx=SP_4)

        btn_clear = create_btn_outline(
            act_frame, text="Kosongkan Antrean", size="sm", command=self._clear_all_selections
        )
        btn_clear.pack(side="right", padx=SP_4)

        title_box = tk.Frame(r1, bg=BG_SURFACE_CARD)
        title_box.pack(side="left")

        tk.Label(
            title_box, text="Cetak Barcode Produk & Handbook Kasir",
            font=FONT_SUB_SECTION, fg=COLOR_CYAN, bg=BG_SURFACE_CARD
        ).pack(anchor="w")

        tk.Label(
            title_box, text="Barcode 1D (Code 128) & Buku Saku POS Kasir",
            font=FONT_MICRO, fg=TEXT_MUTED, bg=BG_SURFACE_CARD
        ).pack(anchor="w")

        # 2. MAIN SPLIT CONTENT (LEFT: TABLE & SELECTOR, RIGHT: LIVE PAPER MOCKUP)
        body_split = tk.Frame(container, bg=BG_MAIN)
        body_split.pack(fill="both", expand=True)
        body_split.rowconfigure(0, weight=1)
        body_split.columnconfigure(0, weight=1, minsize=480)
        body_split.columnconfigure(1, weight=1, minsize=420)

        # LEFT PANE: QUEUE TABLE & BATCH CONTROLS
        left_pane = FlatCardFrame(body_split, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        left_pane.grid(row=0, column=0, sticky="nsew", padx=(0, 8))

        self._build_left_pane(left_pane)

        # RIGHT PANE: INTERACTIVE PAPER / STICKER PREVIEW
        right_pane = FlatCardFrame(body_split, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        right_pane.grid(row=0, column=1, sticky="nsew", padx=(8, 0))

        self._build_right_pane(right_pane)

        # Refresh initial table state
        self._filter_and_render_table()
        self._render_live_mockup()

    def _build_left_pane(self, parent):
        inner = tk.Frame(parent, bg=BG_SURFACE_CARD, padx=8, pady=8)
        inner.pack(fill="both", expand=True)

        # Search Bar for queue
        f_box = tk.Frame(inner, bg=BG_SURFACE_CARD)
        f_box.pack(fill="x", pady=(0, 4))

        ds_filter_label(f_box, text="Filter Antrean:").pack(side="left", padx=(0, 4))
        self.ent_search = ds_search_entry(
            f_box, placeholder_text="Cari di antrean...", width=180,
            command=self._filter_and_render_table
        )
        self.ent_search.pack(side="left", padx=(0, 4))

        lbl_hint = tk.Label(
            f_box, text="Klik '+ Tambah Produk Manual' untuk menambahkan item",
            font=FONT_ITALIC, fg=COLOR_BLUE, bg=BG_SURFACE_CARD
        )
        lbl_hint.pack(side="left", padx=4)

        # Batch Selection Bar (split in 2 rows to prevent horizontal squeeze)
        b_bar = tk.Frame(inner, bg=BG_INPUT_MUTED, padx=8, pady=4, relief="flat", bd=0, highlightthickness=1, highlightbackground=BORDER_DEFAULT)
        b_bar.pack(fill="x", pady=(0, 4))

        b_row1 = tk.Frame(b_bar, bg=BG_INPUT_MUTED)
        b_row1.pack(fill="x")

        self.lbl_selected_summary = tk.Label(
            b_row1, text="Antrean: 0 produk (0 label)",
            font=FONT_LABEL, fg=BG_SIDEBAR_TEAL, bg=BG_INPUT_MUTED
        )
        self.lbl_selected_summary.pack(side="right")

        btn_sel_all = create_btn_primary(
            b_row1, text="Pilih Semua", size="sm", command=self._select_all_visible
        )
        btn_sel_all.pack(side="left", padx=(0, 4))

        btn_desel_all = create_btn_cancel(
            b_row1, text="Batal Pilih", size="sm", command=self._deselect_all_visible
        )
        btn_desel_all.pack(side="left")

        b_row2 = tk.Frame(b_bar, bg=BG_INPUT_MUTED)
        b_row2.pack(fill="x", pady=(4, 0))

        tk.Label(b_row2, text="Set Qty Terpilih:", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_INPUT_MUTED).pack(side="left", padx=(0, 4))
        self.ent_batch_qty = tk.Entry(b_row2, font=FONT_LABEL, width=4, justify="center", bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="flat", bd=0, highlightthickness=1, highlightbackground=BORDER_DEFAULT)
        self.ent_batch_qty.insert(0, "1")
        self.ent_batch_qty.pack(side="left", padx=(0, 4), ipady=1)
        attach_focus_lifecycle(self.ent_batch_qty)

        btn_apply_qty = create_btn_secondary(
            b_row2, text="Terapkan", size="sm", command=self._apply_batch_qty
        )
        btn_apply_qty.pack(side="left")

        # Bottom Pagination (PACK SIDE="BOTTOM" FIRST to guarantee space on 1366x768, compact=True)
        p_frame = tk.Frame(inner, bg=BG_SURFACE_CARD)
        p_frame.pack(fill="x", side="bottom", pady=(4, 0))

        self.paginator = TablePaginator(p_frame, self._render_table_page, page_size=20, bg=BG_SURFACE_CARD, compact=True)
        self.paginator.frame.pack(fill="x", expand=True)

        # Treeview Table
        tree_frame = tk.Frame(inner, bg=BG_SURFACE_CARD)
        tree_frame.pack(fill="both", expand=True)

        cols = ("check", "no", "code", "barcode", "name", "category", "unit", "sell_price", "qty")
        self.tree = ttk.Treeview(tree_frame, columns=cols, show="headings", selectmode="browse")

        self.tree.heading("check", text="Pilih")
        self.tree.heading("no", text="No.")
        self.tree.heading("code", text="Kode (8 Digit)")
        self.tree.heading("barcode", text="Barcode Batang")
        self.tree.heading("name", text="Nama Produk")
        self.tree.heading("category", text="Kategori")
        self.tree.heading("unit", text="Satuan")
        self.tree.heading("sell_price", text="Harga Jual")
        self.tree.heading("qty", text="Qty Cetak")

        self.tree.column("check", width=38, anchor="center")
        self.tree.column("no", width=32, anchor="center")
        self.tree.column("code", width=80, anchor="center")
        self.tree.column("barcode", width=92, anchor="center")
        self.tree.column("name", width=130, anchor="w")
        self.tree.column("category", width=85, anchor="w")
        self.tree.column("unit", width=45, anchor="center")
        self.tree.column("sell_price", width=75, anchor="e")
        self.tree.column("qty", width=55, anchor="e")

        sb_y = ttk.Scrollbar(tree_frame, orient="vertical", command=self.tree.yview)
        sb_x = ttk.Scrollbar(tree_frame, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=sb_y.set, xscrollcommand=sb_x.set)

        sb_x.pack(side="bottom", fill="x")
        self.tree.pack(side="left", fill="both", expand=True)
        sb_y.pack(side="right", fill="y")

        setup_treeview_zebra_striping(self.tree)

        self.tree.bind("<ButtonRelease-1>", self._on_tree_click)
        self.tree.bind("<Double-1>", self._on_tree_double_click)
        self.tree.bind("<space>", self._on_tree_space_toggle)
        self.tree.bind("<Return>", self._on_tree_return_edit)

    def _build_right_pane(self, parent):
        inner = tk.Frame(parent, bg=BG_SURFACE_CARD, padx=8, pady=8)
        inner.pack(fill="both", expand=True)

        # Header Mockup Controls
        m_top = tk.Frame(inner, bg=BG_SURFACE_CARD)
        m_top.pack(fill="x", pady=(0, 4))

        tk.Label(
            m_top, text="PREVIEW TAMPILAN CETAK",
            font=FONT_EMPHASIS, fg=COLOR_CYAN, bg=BG_SURFACE_CARD
        ).pack(side="left")

        self.cb_paper_mode = ttk.Combobox(
            m_top, state="readonly", font=FONT_MICRO, width=36,
            values=[
                "Label Roll 33x15 mm (3 Line / Kolom)",
                "Label Roll 33x15 mm (2 Line / Kolom)",
                "Handbook Kasir A4 (Grid 4 Kolom)",
                "Handbook Kasir A4 (Grid 3 Kolom)"
            ]
        )
        self.cb_paper_mode.current(0)
        self.cb_paper_mode.pack(side="right")
        self.cb_paper_mode.bind("<<ComboboxSelected>>", lambda e: self._render_live_mockup())

        # Options Checkboxes Bar
        opt_bar = tk.Frame(inner, bg=BG_INPUT_MUTED, padx=8, pady=4, relief="flat", bd=0, highlightthickness=1, highlightbackground=BORDER_DEFAULT)
        opt_bar.pack(fill="x", pady=(0, 4))

        self.var_show_price = tk.BooleanVar(value=True)
        chk_price = tk.Checkbutton(
            opt_bar, text="Harga & Satuan", variable=self.var_show_price,
            font=FONT_MICRO, bg=BG_INPUT_MUTED, command=self._render_live_mockup
        )
        chk_price.pack(side="left", padx=(0, 8))

        self.var_show_store = tk.BooleanVar(value=True)
        chk_store = tk.Checkbutton(
            opt_bar, text="Nama Toko", variable=self.var_show_store,
            font=FONT_MICRO, bg=BG_INPUT_MUTED, command=self._render_live_mockup
        )
        chk_store.pack(side="left")

        # Scrollable Paper Preview Canvas
        p_canvas_frame = tk.Frame(inner, bg=TEXT_MUTED, relief="flat", bd=0, highlightthickness=1, highlightbackground=BORDER_DEFAULT)
        p_canvas_frame.pack(fill="both", expand=True)

        self.paper_canvas = tk.Canvas(p_canvas_frame, bg=TEXT_MUTED, highlightthickness=0)
        self.paper_sheet = tk.Frame(self.paper_canvas, bg=PRINT_PAPER_WHITE, padx=8, pady=8, relief="flat", bd=0, highlightthickness=1, highlightbackground=BORDER_DEFAULT)
        self.paper_window_id = self.paper_canvas.create_window((10, 10), window=self.paper_sheet, anchor="nw")
        _setup_scrolled_canvas(p_canvas_frame, self.paper_canvas, self.paper_sheet, pad=10)

    def _schedule_live_mockup(self):
        """Jadwalkan render preview barcode di idle frame agar transisi tab tetap instan (<20ms)."""
        if getattr(self, "_mockup_job", None) is not None:
            try:
                self.after_cancel(self._mockup_job)
            except Exception:
                pass
            self._mockup_job = None

        def _run():
            self._mockup_job = None
            if self.winfo_exists():
                self._render_live_mockup()

        self._mockup_job = self.after_idle(_run)

    def load_data(self):
        """Optional reload queue trigger"""
        self._filter_and_render_table()
        self._schedule_live_mockup()

    def _filter_and_render_table(self):
        q = self.ent_search.get().strip().lower()

        self.filtered_queue_keys = []
        for p_id, item in self.queue_data.items():
            p = item["product"]
            p_name = str(p.get("name", "")).lower()
            p_code = str(p.get("code") or p.get("sku") or "").lower()
            p_barcode = str(p.get("barcode", "")).lower()

            if q and (q not in p_name and q not in p_code and q not in p_barcode):
                continue

            self.filtered_queue_keys.append(p_id)

        self._render_table_page()
        self._update_selected_summary()

    def _render_table_page(self):
        for row in self.tree.get_children():
            self.tree.delete(row)

        keys_to_show = getattr(self, "filtered_queue_keys", None)
        if keys_to_show is None:
            keys_to_show = list(self.queue_data.keys())

        page_keys, start_idx = self.paginator.get_slice(keys_to_show)

        for idx, p_id in enumerate(page_keys):
            q_info = self.queue_data.get(p_id)
            if not q_info:
                continue
            p = q_info["product"]
            chk_icon = "[x]" if q_info["selected"] else "[ ]"
            p_code = p.get("code") or p.get("sku") or (f"{p.get('id', 1):08d}" if p.get("id") else "-")
            sell_p = float(p.get("sell_price", 0) or 0)
            raw_bc = p.get("barcode")
            bc_display = str(raw_bc).strip() if (raw_bc is not None and str(raw_bc).strip() and str(raw_bc).strip().lower() != "none") else "-"

            self.tree.insert("", "end", iid=str(p_id), values=(
                chk_icon,
                start_idx + idx + 1,
                p_code,
                bc_display,
                p.get("name", "-"),
                p.get("category_name", "Curah / Kustom"),
                p.get("unit", "PCS"),
                format_rupiah(sell_p),
                f"{q_info['qty']} lembar"
            ), tags=(get_zebra_tag(idx),))

    def _on_tree_click(self, event):
        region = self.tree.identify("region", event.x, event.y)
        if region != "cell":
            return
        col = self.tree.identify_column(event.x)
        item_id = self.tree.identify_row(event.y)
        if not item_id:
            return

        p_id = self._find_queue_key(item_id)
        if col == "#1" and p_id is not None:
            self._toggle_queue_selection(item_id, p_id)

    def _toggle_queue_selection(self, item_id, p_id):
        self.queue_data[p_id]["selected"] = not self.queue_data[p_id]["selected"]
        chk_icon = "[x]" if self.queue_data[p_id]["selected"] else "[ ]"
        vals = list(self.tree.item(item_id, "values"))
        vals[0] = chk_icon
        self.tree.item(item_id, values=vals)
        self._save_queue_to_disk()
        self._update_selected_summary()
        self._render_live_mockup()

    def _on_tree_space_toggle(self, event=None):
        sel = self.tree.selection()
        if not sel:
            return
        item_id = sel[0]
        p_id = self._find_queue_key(item_id)
        if p_id is not None:
            self._toggle_queue_selection(item_id, p_id)
        return "break"

    def _on_tree_return_edit(self, event=None):
        sel = self.tree.selection()
        if not sel:
            return
        self._open_qty_edit_dialog(sel[0])
        return "break"

    def _on_tree_double_click(self, event):
        if event and hasattr(self.tree, "identify_region"):
            if self.tree.identify_region(event.x, event.y) not in ("tree", "cell"):
                return
        item_id = self.tree.identify_row(event.y)
        if not item_id:
            return
        self._open_qty_edit_dialog(item_id)

    def _open_qty_edit_dialog(self, item_id):
        p_id = self._find_queue_key(item_id)
        if p_id is None:
            return

        # Prompt input qty cetak
        curr_qty = self.queue_data[p_id]["qty"]
        prod_name = self.queue_data[p_id]["product"].get("name", "Produk")

        dlg = tk.Toplevel(self)
        dlg.title("Atur Jumlah Cetak Stiker")
        dlg.geometry("360x180")
        dlg.resizable(False, False)
        dlg.configure(bg=BG_MODAL_CANVAS)
        _close_qty_dlg = attach_toplevel_close_restore(dlg, self, grab=True)

        card = tk.Frame(dlg, bg=BG_SURFACE_CARD, padx=16, pady=SP_16)
        card.pack(fill="both", expand=True, padx=8, pady=8)

        tk.Label(card, text=f"Jumlah Stiker Barcode:", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(anchor="w")
        tk.Label(card, text=prod_name, font=FONT_MICRO, fg=TEXT_PLACEHOLDER, bg=BG_SURFACE_CARD).pack(anchor="w", pady=(0, 8))

        ent_qty = tk.Entry(card, font=FONT_SECTION, width=8, justify="center", bg=BG_INPUT_MUTED, relief="flat", bd=0, highlightthickness=1, highlightbackground=BORDER_CONTROL, highlightcolor=BORDER_FOCUS)
        ent_qty.insert(0, str(curr_qty))
        ent_qty.pack(pady=4)
        attach_focus_lifecycle(ent_qty)
        ent_qty.focus()

        def _save():
            try:
                v = int(ent_qty.get().strip())
                if v < 1:
                    v = 1
                self.queue_data[p_id]["qty"] = v
                self.queue_data[p_id]["selected"] = True
                vals = list(self.tree.item(item_id, "values"))
                vals[0] = "[x]"
                vals[8] = f"{v} lembar"
                self.tree.item(item_id, values=vals)
                self._save_queue_to_disk()
                self._update_selected_summary()
                self._render_live_mockup()
                _close_qty_dlg()
            except Exception:
                messagebox.showerror("Invalid", "Masukkan angka kuantitas yang valid!", parent=dlg)

        btn_f = tk.Frame(card, bg=BG_SURFACE_CARD)
        btn_f.pack(fill="x", pady=(8, 0))

        create_btn_cancel(btn_f, text="Batal", size="sm", command=_close_qty_dlg).pack(side="right", padx=(4, 0))
        create_btn_save(btn_f, text="Simpan", size="sm", command=_save).pack(side="right")
        ent_qty.bind("<Return>", lambda e: _save())
        dlg.bind("<Escape>", lambda e: _close_qty_dlg())
        center_window(dlg, 360, 180, self.winfo_toplevel())

    def _select_all_visible(self):
        keys = getattr(self, "filtered_queue_keys", None) or list(self.queue_data.keys())
        for p_id in keys:
            if p_id in self.queue_data:
                self.queue_data[p_id]["selected"] = True
        self._save_queue_to_disk()
        self._render_table_page()
        self._update_selected_summary()
        self._render_live_mockup()

    def _deselect_all_visible(self):
        keys = getattr(self, "filtered_queue_keys", None) or list(self.queue_data.keys())
        for p_id in keys:
            if p_id in self.queue_data:
                self.queue_data[p_id]["selected"] = False
        self._save_queue_to_disk()
        self._render_table_page()
        self._update_selected_summary()
        self._render_live_mockup()

    def _delete_selected_from_queue(self):
        sel_keys = [p_id for p_id, item in self.queue_data.items() if item["selected"]]
        if not sel_keys:
            messagebox.showwarning("Peringatan", "Pilih produk di antrean yang ingin dihapus!", parent=self)
            return
        
        if not messagebox.askyesno("Konfirmasi", f"Hapus {len(sel_keys)} produk dari antrean cetak?", parent=self):
            return

        for p_id in sel_keys:
            if p_id in self.queue_data:
                del self.queue_data[p_id]

        self._save_queue_to_disk()
        self._filter_and_render_table()
        self._render_live_mockup()

    def _clear_all_selections(self):
        if not self.queue_data:
            return
        if messagebox.askyesno("Konfirmasi", "Kosongkan seluruh produk dari antrean cetak?", parent=self):
            self.queue_data.clear()
            self._save_queue_to_disk()
            self._filter_and_render_table()
            self._render_live_mockup()

    def _apply_batch_qty(self):
        try:
            val = int(self.ent_batch_qty.get().strip())
            if val < 1:
                val = 1
        except Exception:
            val = 1
        for p_id, item in self.queue_data.items():
            if item["selected"]:
                item["qty"] = val
        self._save_queue_to_disk()
        self._render_table_page()
        self._update_selected_summary()
        self._render_live_mockup()

    def _update_selected_summary(self):
        sel_prods = [item for item in self.queue_data.values() if item["selected"]]
        tot_labels = sum(item["qty"] for item in sel_prods)
        tot_queue = len(self.queue_data)
        self.lbl_selected_summary.configure(
            text=f"Antrean: {tot_queue} produk (Terpilih: {len(sel_prods)} produk / {tot_labels} label)"
        )

    def _open_add_manual_dialog(self):
        """Membuka dialog tambah produk manual (on-demand loading)"""
        AddManualBarcodeDialog(
            self,
            on_add_product=self._add_product_to_queue,
            on_add_batch=self._add_products_batch_to_queue
        )

    def _add_product_to_queue(self, prod_dict, qty=1):
        """Menambahkan produk ke antrean cetak barcode secara langsung"""
        p_id = _normalize_queue_key(prod_dict.get("id"))
        if not p_id:
            p_id = f"custom_{len(self.queue_data) + 1}_{datetime.now().strftime('%M%S')}"
            prod_dict["id"] = p_id
        elif isinstance(p_id, int):
            self.queue_data.pop(str(p_id), None)

        self.queue_data[p_id] = {
            "product": prod_dict,
            "qty": max(1, qty),
            "selected": True
        }
        self._save_queue_to_disk()

        self._filter_and_render_table()
        self._render_live_mockup()

    def _add_products_batch_to_queue(self, prod_list, default_qty=1):
        """Menambahkan banyak produk sekaligus ke antrean cetak barcode secara batch"""
        added_count = 0
        for item in prod_list:
            if isinstance(item, (list, tuple)) and len(item) == 2:
                prod_dict, q = item
            else:
                prod_dict, q = item, default_qty
            p_id = _normalize_queue_key(prod_dict.get("id"))
            if not p_id:
                p_id = f"custom_{len(self.queue_data) + 1}_{datetime.now().strftime('%M%S%f')}"
                prod_dict["id"] = p_id
            elif isinstance(p_id, int):
                self.queue_data.pop(str(p_id), None)

            self.queue_data[p_id] = {
                "product": prod_dict,
                "qty": max(1, int(q or 1)),
                "selected": True
            }
            added_count += 1

        self._save_queue_to_disk()
        self._filter_and_render_table()
        self._render_live_mockup()
        return added_count

    def _get_barcode_photo(self, barcode_str: str, module_width: int = 1, height: int = 34):
        if not barcode_str or not str(barcode_str).strip():
            return None
        clean_bc = str(barcode_str).strip()
        key = f"{clean_bc}_{module_width}_{height}"
        if key in self.barcode_img_cache:
            return self.barcode_img_cache[key]
        try:
            from desktop.utils.barcode_generator import Code128Generator
            pil_img = Code128Generator.generate_image(clean_bc, module_width=module_width, height=height, show_text=False)
            photo = ImageTk.PhotoImage(pil_img, master=self)
            # Batasi cache PhotoImage agar memori Tk tidak tumbuh tak terbatas
            while len(self.barcode_img_cache) >= 128:
                self.barcode_img_cache.pop(next(iter(self.barcode_img_cache)))
            self.barcode_img_cache[key] = photo
            return photo
        except Exception:
            return None

    def _render_live_mockup(self):
        """Merender lembar kertas live preview pada panel kanan"""
        for w in self.paper_sheet.winfo_children():
            w.destroy()

        selected_items = [item for item in self.queue_data.values() if item["selected"]]
        if not selected_items:
            empty_box = tk.Frame(self.paper_sheet, bg=PRINT_PAPER_WHITE, padx=SP_32, pady=SP_32)
            empty_box.pack(fill="both", expand=True)
            tk.Label(empty_box, text="Daftar", font=FONT_HERO, bg=PRINT_PAPER_WHITE).pack(pady=(0, 4))
            tk.Label(empty_box, text="Antrean Cetak Barcode Kosong", font=FONT_SUB_SECTION, fg=TEXT_MUTED, bg=PRINT_PAPER_WHITE).pack()
            tk.Label(
                empty_box,
                text="Klik tombol '+ Tambah Produk Manual' di atas untuk memilih\nproduk curah / tanpa barcode yang ingin dicetak labelnya.",
                font=FONT_MICRO, fg=TEXT_PLACEHOLDER, bg=PRINT_PAPER_WHITE, justify="center"
            ).pack(pady=(4, 12))
            
            btn_add_from_mockup = create_btn_secondary(
                empty_box, text="Tambah Produk Sekarang", size="md",
                command=self._open_add_manual_dialog
            )
            btn_add_from_mockup.pack()
            return

        mode = self.cb_paper_mode.get()
        show_price = self.var_show_price.get()
        show_store = self.var_show_store.get()
        store_name = client_config.get("store_name", "TOKOKU MART")

        # Flat expanded list based on copies / qty (preview dibatasi 36 label)
        total_labels = sum(max(1, item.get("qty", 1)) for item in selected_items)
        expanded_items = []
        for item in selected_items:
            qty = max(1, item.get("qty", 1))
            for _ in range(qty):
                expanded_items.append(item["product"])
                if len(expanded_items) >= 36:
                    break
            if len(expanded_items) >= 36:
                break

        # Paper container header info
        p_hdr = tk.Frame(self.paper_sheet, bg=BG_INPUT_MUTED, padx=8, pady=4, relief="flat", bd=0, highlightthickness=1, highlightbackground=BORDER_DEFAULT)
        p_hdr.pack(fill="x", pady=(0, 8))
        preview_note = (
            f"Menampilkan {len(expanded_items)} dari {total_labels} Label (Preview)"
            if total_labels > len(expanded_items) else
            f"Menampilkan {len(expanded_items)} Label Preview"
        )
        tk.Label(p_hdr, text=f"{mode} - {preview_note}", font=FONT_LABEL, fg=COLOR_PRIMARY, bg=BG_INPUT_MUTED).pack(side="left")

        # Grid Card Frame
        grid_frame = tk.Frame(self.paper_sheet, bg=PRINT_PAPER_WHITE)
        grid_frame.pack(fill="both", expand=True)

        if "Grid 4 Kolom" in mode:
            num_cols = 4
        elif "2 Line" in mode:
            num_cols = 2
        elif "3 Line" in mode:
            num_cols = 3
        elif "Grid 3 Kolom" in mode:
            num_cols = 3
        else:
            num_cols = 3

        for i in range(num_cols):
            grid_frame.columnconfigure(i, weight=1, uniform="mockup_col")

        is_mini = "33x15" in mode or "Line" in mode
        for idx, prod in enumerate(expanded_items):
            r = idx // num_cols
            c = idx % num_cols

            card = self._create_barcode_label_widget(
                grid_frame, prod, show_price, show_store, store_name,
                is_compact=(num_cols >= 3),
                is_mini_sticker=is_mini
            )
            card.grid(row=r, column=c, padx=4, pady=4, sticky="nsew")
        bind_local_mousewheel(self.paper_sheet, self.paper_canvas, shift_x=True)

    def _create_barcode_label_widget(self, parent, prod, show_price, show_store, store_name, is_compact=False, is_mini_sticker=False):
        pad_x = 4 if is_mini_sticker else 6
        pad_y = 3 if is_mini_sticker else 5
        card = tk.Frame(parent, bg=PRINT_PAPER_WHITE, padx=pad_x, pady=pad_y, relief="flat", bd=0, highlightthickness=1, highlightbackground=BORDER_DEFAULT)

        p_name = str(prod.get("name", "NAMA PRODUK")).upper()
        p_code = prod.get("code") or prod.get("sku") or _format_safe_prod_id(prod.get("id", 1), 8)
        barcode_str = _resolve_barcode_str(prod)
        sell_p = float(prod.get("sell_price", 0) or 0)
        unit = str(prod.get("unit", "PCS")).upper()

        # 1. Header: Store Name / Brand
        if show_store:
            tk.Label(
                card, text=store_name,
                font=(FONT_NAME, -(5 if is_mini_sticker else (6 if is_compact else 7) + 2), "bold"),
                fg=TEXT_PLACEHOLDER, bg=PRINT_PAPER_WHITE
            ).pack(anchor="center")

        # 2. Product Name (Bold & Crisp)
        max_name_len = 18 if is_mini_sticker else (24 if is_compact else 32)
        wrap_w = 110 if is_mini_sticker else (140 if is_compact else 220)
        lbl_name = tk.Label(
            card, text=p_name[:max_name_len] + ("..." if len(p_name) > max_name_len else ""),
            font=(FONT_NAME, -(6 if is_mini_sticker else (7 if is_compact else 9) + 2), "bold"),
            fg=TEXT_PRIMARY, bg=PRINT_PAPER_WHITE,
            wraplength=wrap_w, justify="center"
        )
        lbl_name.pack(anchor="center", pady=(1, 1 if is_mini_sticker else 2))

        # 3. Real 1D Barcode Image Graphic
        bc_h = 22 if is_mini_sticker else (28 if is_compact else 36)
        photo = self._get_barcode_photo(barcode_str, module_width=1, height=bc_h)
        if photo:
            lbl_bc_img = tk.Label(card, image=photo, bg=PRINT_PAPER_WHITE)
            lbl_bc_img.pack(anchor="center", pady=(0, 0))
        else:
            tk.Label(card, text="|||||||||||||||||||||||||||||", font=(FONT_MONO_NAME, -(7 if is_mini_sticker else 8) - 2), fg=PRINT_INK_BLACK, bg=PRINT_PAPER_WHITE).pack()

        # 4. Barcode String Human-Readable Text
        tk.Label(
            card, text=f"*{barcode_str}*",
            font=(FONT_MONO_NAME, -(6 if is_mini_sticker else (7 if is_compact else 8) + 2), "bold"),
            fg=PRINT_INK_BLACK, bg=PRINT_PAPER_WHITE
        ).pack(anchor="center")

        # 5. Bottom Metadata Row: 8-Digit Product Code + Price & Unit
        b_frame = tk.Frame(card, bg=PRINT_PAPER_WHITE)
        b_frame.pack(fill="x", pady=(1 if is_mini_sticker else 2, 0))

        tk.Label(
            b_frame, text=f"PLU:{p_code}",
            font=(FONT_MONO_NAME, -(5 if is_mini_sticker else (6 if is_compact else 7) + 2), "bold"),
            fg=COLOR_BLUE, bg=PRINT_PAPER_WHITE
        ).pack(side="left")

        if show_price and sell_p > 0:
            price_text = f"{format_rupiah(sell_p)}/{unit}"
            tk.Label(
                b_frame, text=price_text,
                font=(FONT_NAME, -(6 if is_mini_sticker else (7 if is_compact else 8) + 2), "bold"),
                fg=COLOR_SUCCESS, bg=PRINT_PAPER_WHITE
            ).pack(side="right")

        return card

    def _open_print_dialog(self):
        """Membuka dialog cetak multi-halaman lengkap dengan opsi printer dan layout kertas"""
        selected_items = [item for item in self.queue_data.values() if item["selected"]]
        if not selected_items:
            messagebox.showwarning(
                "Pilih Produk",
                "Silakan tambahkan dan pilih setidaknya 1 produk di antrean untuk dicetak!",
                parent=self
            )
            return

        BarcodePrintPreviewDialog(
            self,
            items=selected_items,
            mode=self.cb_paper_mode.get(),
            show_price=self.var_show_price.get(),
            show_store=self.var_show_store.get()
        )


class AddManualBarcodeDialog(ManualQueuePickerMixin, StandardModal):
    """
     Modern StandardModal: Dialog Tambah Produk ke Antrean Cetak Barcode.
    Mendukung 5 Tab seragam dengan Cetak Price Tag:
    1.  Scan / Item Satuan
    2.  Per Kategori Produk (Multi-Select Batch)
    3.  Per Rak Display (Multi-Select Batch)
    4.  Promosi Aktif (Multi-Select Batch)
    5.  Input Curah / Custom (Ad-hoc Repack)
    """
    def __init__(self, parent_view, on_add_product=None, on_add_batch=None):
        self.parent_view = parent_view
        self.on_add_product = on_add_product or getattr(parent_view, "_add_product_to_queue", None)
        self.on_add_batch = on_add_batch or getattr(parent_view, "_add_products_batch_to_queue", None)
        self.products = getattr(self.parent_view, "catalog_cache", None) or []
        self.categories = getattr(self.parent_view, "category_cache", None) or []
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

        screen_w = parent_view.winfo_screenwidth() if hasattr(parent_view, "winfo_screenwidth") else 1280
        screen_h = parent_view.winfo_screenheight() if hasattr(parent_view, "winfo_screenheight") else 800
        dlg_w = min(1040, max(880, screen_w - 60))
        dlg_h = min(720, max(560, screen_h - 80))

        super().__init__(
            parent_view,
            title="Tambah Produk ke Antrean Cetak Barcode",
            width=dlg_w,
            height=dlg_h,
            icon_symbol="",
            subtitle="Pilih metode: Scan Manual Satuan, Per Kategori Produk, Per Rak Display, Promosi Aktif, atau Input Curah/Custom",
            resizable=True,
            scrollable=False,
            min_width=860,
            min_height=540
        )

        self._build_ui()
        self._load_master_lookups()

    def _load_master_lookups(self):
        """Memuat master kategori, rak, dan promosi aktif secara asinkron."""
        def _fetch():
            cats = api_client.get_categories() or []
            racks = api_client.get_racks(store_id=client_config.get("store_id")) or []
            promos = api_client.get_promotions(is_active=True) or []
            return (
                cats.get("items", cats) if isinstance(cats, dict) else cats,
                racks.get("items", racks) if isinstance(racks, dict) else racks,
                promos.get("items", promos) if isinstance(promos, dict) else promos
            )

        def _on_done(res):
            if not self.winfo_exists():
                return
            self._apply_master_lookups(*res)

        def _on_err(err):
            pass

        run_in_background(_fetch, on_done=_on_done, on_error=_on_err, root=self)

    def _is_curah_prod(self, p):
        bc = str(p.get("barcode", "") or "").strip()
        name = str(p.get("name", "") or "").lower()
        unit = str(p.get("unit", "") or "").upper()
        curah_keywords = ["curah", "timbang", "kiloan", "ecer", "repack", "plastik", "sak", "karung", "bungkus", "beras", "gula", "telur", "minyak"]
        if any(kw in name for kw in curah_keywords):
            return True
        if unit in ("KG", "GRAM", "SAK", "POUCH", "BKS") and len(bc) < 13:
            return True
        if len(bc) <= 8 or bc.startswith("00") or not bc.isdigit():
            return True
        return False

    def _build_ui(self):
        # 1. Universal Bottom Bar Action Button
        self.lbl_global_status = tk.Label(
            self.bottom_bar, text="", font=FONT_LABEL, fg=COLOR_CYAN, bg=self.bottom_bar.cget("bg")
        )
        self.lbl_global_status.pack(side="left", padx=SP_4)

        self.btn_submit = create_btn_primary(
            self.bottom_bar, text="Masukkan ke Antrean", size="sm", command=self._submit_single
        )
        self.btn_submit.pack(side="right", padx=(0, 8))

        # 2. Main Notebook inside card_container
        self.notebook = ttk.Notebook(self.card_container)
        self.notebook.pack(fill="both", expand=True, padx=SP_4, pady=SP_4)
        self.notebook.bind("<<NotebookTabChanged>>", self._on_tab_changed)

        # Tab 1: Scan / Satuan Manual
        self.tab_single = tk.Frame(self.notebook, bg=BG_SURFACE_CARD)
        self.notebook.add(self.tab_single, text="Scan / Item Satuan  ")
        self._build_tab_single()

        # Tab 2: Per Kategori Produk
        self.tab_cat = tk.Frame(self.notebook, bg=BG_SURFACE_CARD)
        self.notebook.add(self.tab_cat, text="Per Kategori Produk  ")
        self._build_tab_category()

        # Tab 3: Per Rak Display
        self.tab_rack = tk.Frame(self.notebook, bg=BG_SURFACE_CARD)
        self.notebook.add(self.tab_rack, text="Per Rak Display  ")
        self._build_tab_rack()

        # Tab 4: Promosi Aktif
        self.tab_promo = tk.Frame(self.notebook, bg=BG_SURFACE_CARD)
        self.notebook.add(self.tab_promo, text="Promosi Aktif  ")
        self._build_tab_promo()

        # Tab 5: Input Produk Curah Baru / Custom
        self.tab_custom = tk.Frame(self.notebook, bg=BG_SURFACE_CARD, padx=16, pady=12)
        self.notebook.add(self.tab_custom, text="Input Curah / Custom  ")
        self._build_tab_custom()

        # Alias backward-compatibility
        self.tab_catalog = self.tab_single

    def _on_tab_changed(self, event=None):
        try:
            idx = self.notebook.index(self.notebook.select())
        except Exception:
            idx = 0
        if idx == 0:
            self.btn_submit.configure(text="Masukkan ke Antrean", command=self._submit_single, state="normal")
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
        elif idx == 4:
            self.btn_submit.configure(text="+ Tambahkan Custom Barcode", command=self._submit_custom, state="normal")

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
            relief="flat", bd=0, highlightthickness=1, highlightbackground=BORDER_CONTROL, highlightcolor=BORDER_FOCUS, insertbackground=TEXT_PRIMARY
        )
        self.ent_prod.pack(fill="x", pady=(0, 0), ipady=4)
        self.ent_prod.bind("<KeyRelease>", self._on_search_key)
        self.ent_prod.bind("<Return>", self._on_enter)

        self.listbox_wrap = tk.Frame(card, bg=BG_MODAL_CARD)
        self.lb_results = tk.Listbox(
            self.listbox_wrap, font=FONT_BODY, bg=BG_SURFACE_CARD, fg=TEXT_PRIMARY,
            relief="flat", bd=0, highlightthickness=1, highlightbackground=BORDER_DEFAULT,
            activestyle="dotbox", selectmode="single", height=6
        )
        self.lb_scroll = ttk.Scrollbar(self.listbox_wrap, orient="vertical", command=self.lb_results.yview)
        self.lb_results.configure(yscrollcommand=self.lb_scroll.set)
        self.lb_results.pack(side="left", fill="both", expand=True)
        self.lb_scroll.pack(side="right", fill="y")
        self.lb_results.bind("<<ListboxSelect>>", self._on_product_selected)
        self.lb_results.bind("<Double-Button-1>", lambda e: self._on_enter())
        self.lb_results.bind("<Return>", self._on_enter)

        lbl_hint = tk.Label(
            card,
            text="* Ketik nama/barcode atau scan langsung, lalu tekan Enter untuk memilih produk.",
            font=FONT_MICRO, fg=TEXT_MUTED, bg=BG_MODAL_CARD, justify="left", anchor="w"
        )
        lbl_hint.pack(anchor="w", pady=(4, 8))

        # Selected product info card
        info_card = tk.Frame(card, bg=BG_INPUT_MUTED, padx=12, pady=8, relief="flat", bd=0, highlightthickness=1, highlightbackground=BORDER_DEFAULT)
        info_card.pack(fill="x", pady=(0, 12))

        self.lbl_selected_info = tk.Label(
            info_card, text="Belum ada produk dipilih. Silakan scan barcode atau cari di atas.",
            font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_INPUT_MUTED, justify="left", anchor="w"
        )
        self.lbl_selected_info.pack(fill="x")

        # Qty row
        q_row = tk.Frame(card, bg=BG_MODAL_CARD)
        q_row.pack(fill="x", pady=(0, 8))

        tk.Label(q_row, text="Jumlah Stiker Barcode (Qty) * :", font=FONT_LABEL, fg=TEXT_PRIMARY, bg=BG_MODAL_CARD).pack(side="left", padx=(0, 8))
        self.ent_single_qty = tk.Entry(
            q_row, font=FONT_EMPHASIS, width=6, justify="center",
            bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="flat", bd=0,
            highlightthickness=1, highlightbackground=BORDER_DEFAULT, highlightcolor=BORDER_FOCUS,
        )
        self.ent_single_qty.insert(0, "1")
        self.ent_single_qty.pack(side="left", ipady=3)
        attach_focus_lifecycle(self.ent_single_qty)
        self.ent_single_qty.bind("<Return>", lambda e: self._submit_single())

        self.lbl_loading = tk.Label(card, text="", font=FONT_LABEL, fg=COLOR_WARNING, bg=BG_MODAL_CARD)
        self.lbl_loading.pack(anchor="w", pady=(4, 0))

        self.ent_prod.focus_set()

    def _apply_results(self, res, prefer_first=False):
        self._last_results = list(res)
        self.listbox_wrap.pack(fill="x", pady=(0, 0))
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

    def _on_enter(self, event=None):
        q = self.ent_prod.get().strip()
        if not q:
            return
        if self._selected_prod is not None:
            self.ent_single_qty.focus_set()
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

        p_name = p.get("name", "-")
        p_code = p.get("code") or p.get("sku") or (f"{p['id']:08d}" if p.get('id') else "-")
        raw_bc = p.get("barcode")
        bc_disp = str(raw_bc).strip() if (raw_bc is not None and str(raw_bc).strip() and str(raw_bc).strip().lower() != "none") else "-"
        cat_disp = p.get("category_name", "-")
        unit_disp = p.get("unit", "PCS")
        price_disp = format_rupiah(float(p.get("sell_price") or 0))

        info_txt = (
            f"• Nama Produk : {p_name}\n"
            f"• Kode / Barcode : {p_code} | {bc_disp}\n"
            f"• Kategori / Satuan : {cat_disp} ({unit_disp})\n"
            f"• Harga Jual : {price_disp}"
        )
        self.lbl_selected_info.configure(text=info_txt, fg=TEXT_PRIMARY)
        self.ent_single_qty.focus_set()

    def _on_product_selected(self, event=None):
        idx = self.lb_results.curselection()
        if idx and 0 <= idx[0] < len(self._last_results):
            self._select_product(self._last_results[idx[0]])

    def _submit_single(self):
        prod = self._selected_prod
        if not prod:
            messagebox.showwarning("Peringatan", "Cari dan pilih produk terlebih dahulu!", parent=self)
            self.ent_prod.focus_set()
            return

        eff_bc = _resolve_barcode_str(prod)
        if not eff_bc:
            messagebox.showerror(
                "Barcode Tidak Valid",
                f"Produk '{prod.get('name')}' tidak memiliki barcode maupun kode produk yang dapat dicetak!",
                parent=self
            )
            return

        try:
            qty = int(self.ent_single_qty.get().strip() or "1")
            if qty < 1:
                qty = 1
        except Exception:
            qty = 1

        if self.on_add_product:
            self.on_add_product(prod, qty=qty)

        messagebox.showinfo("Berhasil", f"'{prod.get('name')}' berhasil ditambahkan ke antrean cetak ({qty} label)!", parent=self)
        self.ent_prod.delete(0, "end")
        self._selected_prod = None
        self.lbl_selected_info.configure(text="Produk berhasil ditambahkan! Silakan cari produk berikutnya atau tutup jendela.", fg=COLOR_GREEN)
        self.ent_prod.focus_set()

    # -------------------------------------------------------------------------
    # TAB 2: PER KATEGORI PRODUK (BATCH)
    # -------------------------------------------------------------------------
    def _build_tab_category(self):
        top_bar = tk.Frame(self.tab_cat, bg=BG_SURFACE_CARD, padx=SP_12, pady=SP_8)
        top_bar.pack(fill="x")

        ds_filter_label(top_bar, text="Pilih Kategori:").pack(side="left", padx=(0, SP_4))
        self.cb_cat = ds_filter_combobox(
            top_bar, values=["Semua Kategori"], width=20,
            command=lambda _: self._load_cat_products()
        )
        self.cb_cat.pack(side="left", padx=(0, SP_8))

        ds_filter_label(top_bar, text="Cari:").pack(side="left", padx=(0, SP_4))
        self.ent_cat_q = ds_search_entry(
            top_bar, placeholder="Ketik nama / barcode...", width=140,
            command=self._filter_cat_tree
        )
        self.ent_cat_q.pack(side="left", padx=(0, SP_8))

        self.var_curah_filter = tk.BooleanVar(value=False)
        chk_curah = tk.Checkbutton(
            top_bar, text="Hanya Barang Curah", variable=self.var_curah_filter,
            font=FONT_LABEL, fg=BG_SIDEBAR_TEAL, bg=BG_SURFACE_CARD,
            activebackground=BG_SURFACE_CARD, activeforeground=BG_SIDEBAR_TEAL,
            command=self._filter_cat_tree
        )
        chk_curah.pack(side="left", padx=(0, SP_8))

        ds_filter_label(top_bar, text="Qty/Item:").pack(side="left", padx=(0, 0))
        self.ent_cat_qty = tk.Entry(top_bar, font=FONT_EMPHASIS, width=4, justify="center", bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="flat", bd=0, highlightthickness=1, highlightbackground=BORDER_DEFAULT)
        self.ent_cat_qty.insert(0, "1")
        self.ent_cat_qty.pack(side="left", padx=(0, SP_8), ipady=1)

        create_btn_primary(top_bar, text="Muat Produk", size="filter", command=self._load_cat_products).pack(side="left")

        # Bottom Bar Inside Tab
        bot_bar = tk.Frame(self.tab_cat, bg=BG_SURFACE_CARD, padx=SP_12, pady=SP_6)
        bot_bar.pack(fill="x", side="bottom")

        create_btn_outline(bot_bar, text="Pilih Semua", size="sm", command=lambda: self._set_all_tree_checked(self.tree_cat, self.cat_checked, True, self._update_cat_count)).pack(side="left", padx=(0, SP_4))
        create_btn_secondary(bot_bar, text="Batal Pilihan", size="sm", command=lambda: self._set_all_tree_checked(self.tree_cat, self.cat_checked, False, self._update_cat_count)).pack(side="left", padx=(0, SP_12))

        self.lbl_cat_sel = tk.Label(bot_bar, text="0 produk dipilih", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD)
        self.lbl_cat_sel.pack(side="left", padx=SP_4)

        self.btn_cat_tab_submit = create_btn_primary(
            bot_bar, text="+ Masukkan (0) Produk ke Antrean", size="sm", command=self._do_cat_submit
        )
        self.btn_cat_tab_submit.pack(side="right")

        # Treeview Table
        tree_box = tk.Frame(self.tab_cat, bg=BG_SURFACE_CARD, padx=SP_12, pady=SP_4)
        tree_box.pack(fill="both", expand=True)

        cols = ("check", "code", "barcode", "name", "category", "unit", "price")
        self.tree_cat = ttk.Treeview(tree_box, columns=cols, show="headings", selectmode="browse", height=12)
        specs = (
            ("check", "Pilih", scale_dpi(48), "center"),
            ("code", "Kode (8 Digit)", scale_dpi(95), "center"),
            ("barcode", "Barcode", scale_dpi(120), "center"),
            ("name", "Nama Produk", scale_dpi(250), "w"),
            ("category", "Kategori", scale_dpi(120), "w"),
            ("unit", "Satuan", scale_dpi(65), "center"),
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

        self.tree_cat.bind("<Button-1>", lambda e: self._toggle_tree_checked(self.tree_cat, self.cat_checked, self.tree_cat.identify_row(e.y), self._update_cat_count))
        self.tree_cat.bind("<space>", lambda _e: self._toggle_selected_tree_checked(self.tree_cat, self.cat_checked, self._update_cat_count))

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
        only_curah = self.var_curah_filter.get()
        self.tree_cat.delete(*self.tree_cat.get_children())
        idx = 0
        for p in self.cat_products_raw:
            if only_curah and not self._is_curah_prod(p):
                continue
            p_name = str(p.get("name") or "").lower()
            p_code = str(p.get("code") or p.get("sku") or "").lower()
            p_bar = str(p.get("barcode") or "").lower()
            if q and (q not in p_name and q not in p_code and q not in p_bar):
                continue
            pid = p.get("id")
            chk = self.cat_checked.get(pid, False)
            sym = "[x]" if chk else "[ ]"
            code = p.get("code") or p.get("sku") or f"{pid:08d}"
            raw_bc = p.get("barcode")
            barcode = str(raw_bc).strip() if (raw_bc is not None and str(raw_bc).strip() and str(raw_bc).strip().lower() != "none") else "-"
            name = p.get("name") or "-"
            cat_name = p.get("category_name") or "-"
            unit = p.get("unit") or "PCS"
            price_str = format_rupiah(float(p.get("sell_price") or 0))
            self.tree_cat.insert("", "end", iid=str(pid), values=(sym, code, barcode, name, cat_name, unit, price_str), tags=(get_zebra_tag(idx),))
            idx += 1
        self._update_cat_count()

    def _update_cat_count(self):
        sel_count = sum(1 for chk in self.cat_checked.values() if chk)
        total_shown = len(self.tree_cat.get_children())
        self.lbl_cat_sel.configure(text=f"{sel_count} dari {total_shown} produk dipilih")
        btn_text = f"+ Masukkan ({sel_count}) Produk ke Antrean"
        self.btn_cat_tab_submit.configure(text=btn_text)
        self.btn_submit.configure(text=btn_text, command=self._do_cat_submit)

    def _do_cat_submit(self):
        selected_prods = [p for p in self.cat_products_raw if self.cat_checked.get(p.get("id"), False)]
        if not selected_prods:
            messagebox.showwarning("Peringatan", "Pilih setidaknya satu produk untuk dimasukkan ke antrean!", parent=self)
            return

        try:
            qty = int(self.ent_cat_qty.get().strip() or "1")
            if qty < 1:
                qty = 1
        except Exception:
            qty = 1

        items = [(p, qty) for p in selected_prods]
        if self.on_add_batch:
            self.on_add_batch(items)
        elif self.on_add_product:
            for p in selected_prods:
                self.on_add_product(p, qty=qty)

        messagebox.showinfo(
            "Berhasil",
            f"Sebanyak {len(selected_prods)} produk ({len(selected_prods) * qty} label) berhasil dimasukkan ke antrean cetak!",
            parent=self
        )
        self.close_modal()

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
        self.cb_rack.pack(side="left", padx=(0, SP_8))

        ds_filter_label(top_bar, text="Cari:").pack(side="left", padx=(0, SP_4))
        self.ent_rack_q = ds_search_entry(
            top_bar, placeholder="Ketik nama / barcode...", width=140,
            command=self._filter_rack_tree
        )
        self.ent_rack_q.pack(side="left", padx=(0, SP_8))

        ds_filter_label(top_bar, text="Qty/Item:").pack(side="left", padx=(0, 0))
        self.ent_rack_qty = tk.Entry(top_bar, font=FONT_EMPHASIS, width=4, justify="center", bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="flat", bd=0, highlightthickness=1, highlightbackground=BORDER_DEFAULT)
        self.ent_rack_qty.insert(0, "1")
        self.ent_rack_qty.pack(side="left", padx=(0, SP_8), ipady=1)

        create_btn_primary(top_bar, text="Muat Produk Rak", size="filter", command=self._load_rack_products).pack(side="left")

        # Bottom Bar Inside Tab
        bot_bar = tk.Frame(self.tab_rack, bg=BG_SURFACE_CARD, padx=SP_12, pady=SP_6)
        bot_bar.pack(fill="x", side="bottom")

        create_btn_outline(bot_bar, text="Pilih Semua", size="sm", command=lambda: self._set_all_tree_checked(self.tree_rack, self.rack_checked, True, self._update_rack_count)).pack(side="left", padx=(0, SP_4))
        create_btn_secondary(bot_bar, text="Batal Pilihan", size="sm", command=lambda: self._set_all_tree_checked(self.tree_rack, self.rack_checked, False, self._update_rack_count)).pack(side="left", padx=(0, SP_12))

        self.lbl_rack_sel = tk.Label(bot_bar, text="0 produk dipilih", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD)
        self.lbl_rack_sel.pack(side="left", padx=SP_4)

        self.btn_rack_tab_submit = create_btn_primary(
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
            ("code", "Kode (8 Digit)", scale_dpi(95), "center"),
            ("barcode", "Barcode", scale_dpi(120), "center"),
            ("name", "Nama Produk", scale_dpi(260), "w"),
            ("rack", "Lokasi Rak", scale_dpi(120), "center"),
            ("unit", "Satuan", scale_dpi(75), "center"),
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

        self.tree_rack.bind("<Button-1>", lambda e: self._toggle_tree_checked(self.tree_rack, self.rack_checked, self.tree_rack.identify_row(e.y), self._update_rack_count))
        self.tree_rack.bind("<space>", lambda _e: self._toggle_selected_tree_checked(self.tree_rack, self.rack_checked, self._update_rack_count))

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
            sym = "[x]" if chk else "[ ]"
            code = p.get("code") or p.get("sku") or f"{pid:08d}"
            raw_bc = p.get("barcode")
            barcode = str(raw_bc).strip() if (raw_bc is not None and str(raw_bc).strip() and str(raw_bc).strip().lower() != "none") else "-"
            name = p.get("name") or "-"
            rack_name = p.get("rack_name") or "-"
            unit = p.get("unit") or "PCS"
            price_str = format_rupiah(float(p.get("sell_price") or 0))
            self.tree_rack.insert("", "end", iid=str(pid), values=(sym, code, barcode, name, rack_name, unit, price_str), tags=(get_zebra_tag(idx),))
            idx += 1
        self._update_rack_count()

    def _update_rack_count(self):
        sel_count = sum(1 for chk in self.rack_checked.values() if chk)
        total_shown = len(self.tree_rack.get_children())
        self.lbl_rack_sel.configure(text=f"{sel_count} dari {total_shown} produk dipilih")
        btn_text = f"+ Masukkan ({sel_count}) Produk ke Antrean"
        self.btn_rack_tab_submit.configure(text=btn_text)
        self.btn_submit.configure(text=btn_text, command=self._do_rack_submit)

    def _do_rack_submit(self):
        selected_prods = [p for p in self.rack_products_raw if self.rack_checked.get(p.get("id"), False)]
        if not selected_prods:
            messagebox.showwarning("Peringatan", "Pilih setidaknya satu produk untuk dimasukkan ke antrean!", parent=self)
            return

        try:
            qty = int(self.ent_rack_qty.get().strip() or "1")
            if qty < 1:
                qty = 1
        except Exception:
            qty = 1

        items = [(p, qty) for p in selected_prods]
        if self.on_add_batch:
            self.on_add_batch(items)
        elif self.on_add_product:
            for p in selected_prods:
                self.on_add_product(p, qty=qty)

        messagebox.showinfo(
            "Berhasil",
            f"Sebanyak {len(selected_prods)} produk ({len(selected_prods) * qty} label) berhasil dimasukkan ke antrean cetak!",
            parent=self
        )
        self.close_modal()

    # -------------------------------------------------------------------------
    # TAB 4: PROMOSI AKTIF (BATCH)
    # -------------------------------------------------------------------------
    def _build_tab_promo(self):
        top_bar = tk.Frame(self.tab_promo, bg=BG_SURFACE_CARD, padx=SP_12, pady=SP_8)
        top_bar.pack(fill="x")

        ds_filter_label(top_bar, text="Pilih Promosi:").pack(side="left", padx=(0, SP_4))
        self.cb_promo = ds_filter_combobox(
            top_bar, values=["SEMUA PROMOSI AKTIF"], width=24,
            command=lambda _: self._load_promo_products()
        )
        self.cb_promo.pack(side="left", padx=(0, SP_8))

        ds_filter_label(top_bar, text="Cari:").pack(side="left", padx=(0, SP_4))
        self.ent_promo_q = ds_search_entry(
            top_bar, placeholder="Ketik nama / barcode...", width=140,
            command=self._filter_promo_tree
        )
        self.ent_promo_q.pack(side="left", padx=(0, SP_8))

        ds_filter_label(top_bar, text="Qty/Item:").pack(side="left", padx=(0, 0))
        self.ent_promo_qty = tk.Entry(top_bar, font=FONT_EMPHASIS, width=4, justify="center", bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="flat", bd=0, highlightthickness=1, highlightbackground=BORDER_DEFAULT)
        self.ent_promo_qty.insert(0, "1")
        self.ent_promo_qty.pack(side="left", padx=(0, SP_8), ipady=1)

        create_btn_primary(top_bar, text="Muat Produk Promo", size="filter", command=self._load_promo_products).pack(side="left")

        # Bottom Bar Inside Tab
        bot_bar = tk.Frame(self.tab_promo, bg=BG_SURFACE_CARD, padx=SP_12, pady=SP_6)
        bot_bar.pack(fill="x", side="bottom")

        create_btn_outline(bot_bar, text="Pilih Semua", size="sm", command=lambda: self._set_all_tree_checked(self.tree_promo, self.promo_checked, True, self._update_promo_count)).pack(side="left", padx=(0, SP_4))
        create_btn_secondary(bot_bar, text="Batal Pilihan", size="sm", command=lambda: self._set_all_tree_checked(self.tree_promo, self.promo_checked, False, self._update_promo_count)).pack(side="left", padx=(0, SP_12))

        self.lbl_promo_sel = tk.Label(bot_bar, text="0 produk promo dipilih", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD)
        self.lbl_promo_sel.pack(side="left", padx=SP_4)

        self.btn_promo_tab_submit = create_btn_primary(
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
            ("promo", "Nama Promosi", scale_dpi(160), "w"),
            ("type", "Tipe Promo", scale_dpi(105), "center"),
            ("code", "Kode (8 Digit)", scale_dpi(95), "center"),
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

        self.tree_promo.bind("<Button-1>", lambda e: self._toggle_tree_checked(self.tree_promo, self.promo_checked, self.tree_promo.identify_row(e.y), self._update_promo_count))
        self.tree_promo.bind("<space>", lambda _e: self._toggle_selected_tree_checked(self.tree_promo, self.promo_checked, self._update_promo_count))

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
            return self._collect_promo_items(target_promos, api_client, client_config.get("store_id"))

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
            sym = "[x]" if chk else "[ ]"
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

    def _update_promo_count(self):
        sel_count = sum(1 for chk in self.promo_checked.values() if chk)
        total_shown = len(self.tree_promo.get_children())
        self.lbl_promo_sel.configure(text=f"{sel_count} dari {total_shown} produk promo dipilih")
        btn_text = f"+ Masukkan ({sel_count}) Produk Promo ke Antrean"
        self.btn_promo_tab_submit.configure(text=btn_text)
        self.btn_submit.configure(text=btn_text, command=self._do_promo_submit)

    def _do_promo_submit(self):
        selected_items = [it for it in self.promo_products_raw if self.promo_checked.get(it.get("product_id"), False)]
        if not selected_items:
            messagebox.showwarning("Peringatan", "Pilih setidaknya satu produk promosi untuk dimasukkan ke antrean!", parent=self)
            return

        try:
            qty = int(self.ent_promo_qty.get().strip() or "1")
            if qty < 1:
                qty = 1
        except Exception:
            qty = 1

        batch_list = []
        for it in selected_items:
            p_dict = dict(it.get("product_raw") or {})
            p_dict["id"] = it.get("product_id")
            p_dict["name"] = it.get("name")
            p_dict["code"] = it.get("code")
            p_dict["barcode"] = it.get("barcode") if it.get("barcode") != "-" else None
            p_dict["sell_price"] = it.get("promo_price")
            p_dict["unit"] = it.get("unit", "PCS")
            batch_list.append((p_dict, qty))

        if self.on_add_batch:
            self.on_add_batch(batch_list)
        elif self.on_add_product:
            for p, q in batch_list:
                self.on_add_product(p, qty=q)

        messagebox.showinfo(
            "Berhasil",
            f"Sebanyak {len(selected_items)} produk promo ({len(selected_items) * qty} label) berhasil dimasukkan ke antrean cetak!",
            parent=self
        )
        self.close_modal()

    # -------------------------------------------------------------------------
    # TAB 5: INPUT PRODUK CURAH / CUSTOM AD-HOC
    # -------------------------------------------------------------------------
    def _build_tab_custom(self):
        parent = self.tab_custom
        grid_f = tk.Frame(parent, bg=BG_SURFACE_CARD)
        grid_f.pack(fill="both", expand=True)

        grid_f.columnconfigure(0, weight=0, minsize=140)
        grid_f.columnconfigure(1, weight=1)

        # Row 0: Nama Produk
        tk.Label(grid_f, text="Nama Produk *", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, anchor="w").grid(row=0, column=0, sticky="w", pady=4)
        self.ent_cust_name = tk.Entry(grid_f, font=FONT_BODY, bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="flat", bd=0, highlightthickness=1, highlightbackground=BORDER_DEFAULT)
        self.ent_cust_name.grid(row=0, column=1, sticky="ew", pady=4, ipady=3)
        self.ent_cust_name.insert(0, "Beras Ramos Repack 5 Kg")

        # Row 1: Barcode Batang
        tk.Label(grid_f, text="Barcode Batang *", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, anchor="w").grid(row=1, column=0, sticky="w", pady=4)
        self.ent_cust_barcode = tk.Entry(grid_f, font=FONT_BODY, bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="flat", bd=0, highlightthickness=1, highlightbackground=BORDER_DEFAULT)
        self.ent_cust_barcode.grid(row=1, column=1, sticky="ew", pady=4, ipady=3)
        self.ent_cust_barcode.insert(0, "8997012300050")

        # Row 2: Kode Produk (8 Digit)
        tk.Label(grid_f, text="Kode Produk (8 Digit)", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, anchor="w").grid(row=2, column=0, sticky="w", pady=4)
        self.ent_cust_code = tk.Entry(grid_f, font=FONT_BODY, bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="flat", bd=0, highlightthickness=1, highlightbackground=BORDER_DEFAULT)
        self.ent_cust_code.grid(row=2, column=1, sticky="ew", pady=4, ipady=3)
        queue_len = len(getattr(self.parent_view, "queue_data", {}) or {})
        self.ent_cust_code.insert(0, f"000000{queue_len + 1:02d}")

        # Row 3: Harga Jual & Satuan
        tk.Label(grid_f, text="Harga Jual (Rp)", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, anchor="w").grid(row=3, column=0, sticky="w", pady=4)

        p_row = tk.Frame(grid_f, bg=BG_SURFACE_CARD)
        p_row.grid(row=3, column=1, sticky="ew", pady=4)

        self.ent_cust_price = tk.Entry(p_row, font=FONT_EMPHASIS, bg=BG_INPUT_FIELD, fg=COLOR_GREEN, width=14, relief="flat", bd=0, highlightthickness=1, highlightbackground=BORDER_DEFAULT)
        self.ent_cust_price.pack(side="left", padx=(0, 8), ipady=3)
        self.ent_cust_price.insert(0, "65000")

        tk.Label(p_row, text="Satuan:", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left", padx=(0, 4))
        self.cb_cust_unit = ttk.Combobox(p_row, values=["KG", "PCS", "BKS", "SAK", "POUCH", "BTL", "PACK", "GRAM"], width=8, state="readonly")
        self.cb_cust_unit.current(0)
        self.cb_cust_unit.pack(side="left")

        # Row 4: Jumlah Cetak (Qty Stiker)
        tk.Label(grid_f, text="Jumlah Stiker (Qty) *", font=FONT_LABEL, fg=BG_SIDEBAR_TEAL, bg=BG_SURFACE_CARD, anchor="w").grid(row=4, column=0, sticky="w", pady=4)
        self.ent_cust_qty = tk.Entry(grid_f, font=FONT_SUB_SECTION, width=6, justify="center", bg=BG_TEAL_TINT, fg=BG_SIDEBAR_TEAL, relief="flat", bd=0, highlightthickness=1, highlightbackground=BORDER_DEFAULT)
        self.ent_cust_qty.insert(0, "5")
        self.ent_cust_qty.grid(row=4, column=1, sticky="w", pady=4, ipady=3)

        btn_submit_custom = create_btn_primary(
            parent, text="Tambahkan Custom Barcode ke Antrean", size="lg", command=self._submit_custom
        )
        btn_submit_custom.pack(side="bottom", fill="x", pady=(8, 0))

    def _submit_custom(self):
        name = self.ent_cust_name.get().strip()
        bc = self.ent_cust_barcode.get().strip()
        queue_len = len(getattr(self.parent_view, "queue_data", {}) or {})
        code = self.ent_cust_code.get().strip() or f"{queue_len + 1:08d}"
        unit = self.cb_cust_unit.get().strip() or "PCS"

        if not name or not bc:
            messagebox.showerror("Error", "Nama Produk dan Barcode Batang wajib diisi!", parent=self)
            return

        for ch in bc:
            if not (32 <= ord(ch) <= 126):
                messagebox.showerror(
                    "Barcode Tidak Valid",
                    f"Karakter '{ch}' pada barcode tidak didukung oleh standar Code128 (hanya ASCII 32-126)!",
                    parent=self
                )
                return

        try:
            price = float(self.ent_cust_price.get().strip() or "0")
            qty = int(self.ent_cust_qty.get().strip() or "1")
            if qty < 1:
                qty = 1
        except Exception:
            messagebox.showerror("Error", "Format harga atau jumlah stiker tidak valid!", parent=self)
            return

        custom_prod = {
            "id": f"cust_{datetime.now().strftime('%M%S%f')}",
            "name": name,
            "barcode": bc,
            "code": code,
            "sku": code,
            "sell_price": price,
            "unit": unit,
            "category_name": "Barang Curah / Kustom"
        }

        if self.on_add_product:
            self.on_add_product(custom_prod, qty=qty)
        messagebox.showinfo("Berhasil", f"'{name}' berhasil ditambahkan ke antrean cetak ({qty} label)!", parent=self)
        self.close_modal()


def _load_font(size):
    for name in ("arial.ttf", "segoeui.ttf", "arialbd.ttf", "dejavusans.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except Exception:
            continue
    return ImageFont.load_default()


def _fit_barcode_image(text, target_w, height=100, quiet=8):
    from desktop.utils.barcode_generator import Code128Generator
    modules = Code128Generator.encode_text_to_modules(text)
    mw = max(1, (max(20, target_w) - 2 * quiet) // max(1, len(modules)))
    img = Code128Generator.generate_image(
        text, module_width=mw, height=height, show_text=False, quiet_zone=quiet
    )
    if img.width > target_w:
        ratio = target_w / img.width
        img = img.resize((target_w, max(1, int(img.height * ratio))), Image.LANCZOS)
    return img


def _wrap_text(draw, text, font, max_w):
    words = text.split()
    lines = []
    cur = ""
    for w in words:
        if draw.textlength(w, font=font) > max_w:
            if cur:
                lines.append(cur)
                cur = ""
            chunk = ""
            for ch in w:
                if chunk and draw.textlength(chunk + ch, font=font) > max_w:
                    lines.append(chunk)
                    chunk = ch
                else:
                    chunk += ch
            cur = chunk
            continue
        trial = (cur + " " + w).strip()
        if draw.textlength(trial, font=font) <= max_w:
            cur = trial
        else:
            if cur:
                lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def generate_barcode_pdf_pages(items, show_price=True, show_store=True, num_cols=4):
    """
    Menghasilkan halaman-halaman A4 (PIL Image) berisi label barcode Code 128
    untuk preview PDF / handout kasir pada printer inkjet (kertas A4).
    """
    dpi = 200
    page_w = int(8.27 * dpi)
    page_h = int(11.69 * dpi)
    margin = int(0.4 * dpi)
    gap = int(0.1 * dpi)
    banner_h = int(0.35 * dpi)

    avail_w = page_w - 2 * margin
    avail_h = page_h - margin - banner_h - int(0.5 * dpi)

    card_w = (avail_w - (num_cols - 1) * gap) // num_cols
    card_h = int(1.05 * dpi) if num_cols >= 3 else int(1.3 * dpi)
    rows = max(1, avail_h // card_h)
    per_page = rows * num_cols

    store_name = (client_config.get("store_name", "TOKOKU MART") or "TOKOKU MART").upper()
    title = "KATALOG BARCODE PRODUK CURAH & HANDBOOK KASIR"

    pages = []
    for start in range(0, len(items), per_page):
        chunk = items[start:start + per_page]
        img = Image.new("RGB", (page_w, page_h), PRINT_PAPER_WHITE)
        draw = ImageDraw.Draw(img)
        page_no = (start // per_page) + 1
        total_pages = max(1, (len(items) + per_page - 1) // per_page)

        # Banner
        f_title = _load_font(26)
        f_sub = _load_font(15)
        draw.rectangle([margin, margin - 8, page_w - margin, margin + banner_h], fill=BG_TEAL_TINT)
        draw.rectangle([margin, margin - 8, page_w - margin, margin + banner_h], outline=COLOR_PRIMARY, width=1)
        draw.text((margin + 14, margin + 8), title, font=f_title, fill=COLOR_PRIMARY)
        draw.text(
            (page_w - margin - 14, margin + 10),
            f"{store_name}  •  Hal. {page_no} dari {total_pages}",
            font=f_sub, fill=TEXT_PLACEHOLDER, anchor="ra"
        )

        # Grid Cards
        pad = 12
        f_store = _load_font(13)
        f_name = _load_font(16)
        f_code = _load_font(13)
        f_price = _load_font(17)
        text_gray = TEXT_MUTED
        text_black = PRINT_INK_BLACK
        text_green = COLOR_SUCCESS

        for i, prod in enumerate(chunk):
            r = i // num_cols
            c = i % num_cols
            x0 = margin + c * (card_w + gap)
            y0 = margin + banner_h + r * (card_h + gap)
            x1 = x0 + card_w
            y1 = y0 + card_h
            draw.rectangle([x0, y0, x1, y1], outline=BORDER_DEFAULT, width=1)

            inner_w = card_w - 2 * pad
            cy = y0 + 6

            if show_store:
                draw.text((x0 + pad, cy), store_name, font=f_store, fill=text_gray)
                cy += 16

            name_lines = _wrap_text(draw, str(prod.get("name", "PRODUK")).upper(), f_name, inner_w)
            for line in name_lines[:2]:
                draw.text((x0 + pad, cy), line, font=f_name, fill=text_black)
                cy += 18

            barcode = _resolve_barcode_str(prod)
            if barcode:
                try:
                    height = int(0.32 * dpi)
                    bc = _fit_barcode_image(barcode, inner_w, height=height)
                    bx = x0 + pad + (inner_w - bc.width) // 2
                    img.paste(bc, (int(bx), int(cy)), bc.convert("RGBA"))
                    cy += bc.height + 4
                except ValueError:
                    pass
                code_text = f"*{barcode}*"
                draw.text((x0 + pad, cy), code_text, font=f_code, fill=text_black)
                cy += 16

            if show_price:
                price = float(prod.get("sell_price", 0) or 0)
                if price > 0:
                    price_str = f"Rp {int(price):,}".replace(",", ".")
                    draw.text((x0 + pad, cy), price_str, font=f_price, fill=text_green)
                    cy += 20

        pages.append(img)

    return pages or [Image.new("RGB", (page_w, page_h), PRINT_PAPER_WHITE)]


class BarcodePrintPreviewDialog(tk.Toplevel):
    """
    Dialog Preview & Eksekusi Cetak Barcode Produk / Handbook Kasir A4
    Mendukung Maximaze Window, navigasi multi-halaman yang rapi tanpa tombol terpotong,
    serta pemilihan printer Windows dan eksekusi cetak langsung.
    """
    def __init__(self, parent, items, mode, show_price=True, show_store=True):
        super().__init__(parent)
        self.parent_view = parent
        self.items = items
        self.mode = mode
        self.show_price = show_price
        self.show_store = show_store
        self.current_page = 0
        detected = detect_installed_printers()
        raw_printers, def_printer = detected if isinstance(detected, tuple) else (detected, "")
        self.printer_list = list(raw_printers or []) or ["Default Windows Printer"]
        self._detected_default_printer = def_printer or ""

        # Format kertas standar: Roll Label (3-Line & 2-Line 33x15 mm) dan Kertas Lembaran A4
        self.paper_formats = [
            "Label Roll 33x15 mm (3 Line / Kolom)",
            "Label Roll 33x15 mm (2 Line / Kolom)",
            "Handbook Kasir A4 (Grid 4 Kolom)",
            "Handbook Kasir A4 (Grid 3 Kolom)"
        ]
        if self.mode not in self.paper_formats:
            self.mode = "Label Roll 33x15 mm (3 Line / Kolom)"

        self.title("Dialog Cetak Barcode Produk & Handbook Kasir")
        
        # Responsive geometry & maximize support
        screen_w = self.winfo_screenwidth()
        screen_h = self.winfo_screenheight()
        w = min(1120, max(880, int(screen_w * 0.82)))
        h = min(800, max(640, int(screen_h * 0.85)))

        self.geometry(f"{w}x{h}")
        self.minsize(860, 580)
        self.resizable(True, True)
        self.configure(bg=BG_MODAL_CANVAS)
        self._close_modal = attach_toplevel_close_restore(self, parent, grab=True)

        # Build expanded items
        self.all_expanded_products = []
        for item in self.items:
            qty = max(1, item.get("qty", 1))
            for _ in range(qty):
                self.all_expanded_products.append(item["product"])

        # Determine items per page based on layout mode
        if "Grid 4 Kolom" in self.mode:
            self.items_per_page = 24
            self.num_cols = 4
        elif "2 Line" in self.mode:
            self.items_per_page = 20
            self.num_cols = 2
        elif "3 Line" in self.mode:
            self.items_per_page = 30
            self.num_cols = 3
        elif "Grid 3 Kolom" in self.mode:
            self.items_per_page = 18
            self.num_cols = 3
        else:
            self.items_per_page = 30
            self.num_cols = 3

        self.total_pages = max(1, (len(self.all_expanded_products) + self.items_per_page - 1) // self.items_per_page)

        self._build_ui()
        self._render_current_page()
        center_window(self, w, h, parent.winfo_toplevel())

    def _build_ui(self):
        # 1. HEADER BAR
        header = tk.Frame(self, bg=BG_MODAL_CANVAS, height=58, padx=16, pady=4)
        header.pack(fill="x", side="top")

        title_f = tk.Frame(header, bg=BG_MODAL_CANVAS)
        title_f.pack(side="left")

        tk.Label(
            title_f, text="Hasil Cetak Barcode & Handbook Kasir",
            font=FONT_SECTION, fg=TEXT_PRIMARY, bg=BG_MODAL_CANVAS
        ).pack(anchor="w")

        tk.Label(
            title_f, text=f"Total: {len(self.all_expanded_products)} label ({self.total_pages} halaman) | Layout: {self.mode}",
            font=FONT_MICRO, fg=TEXT_SECONDARY, bg=BG_MODAL_CANVAS
        ).pack(anchor="w")

        # 2. CONTROL TOOLBAR WITH RESPONSIVE / UNCLIPPED LAYOUT
        ctrl_bar = tk.Frame(self, bg=BG_MODAL_CANVAS, padx=12, pady=4)
        ctrl_bar.pack(fill="x")

        # Left Container: Page Navigation
        p_nav = tk.Frame(ctrl_bar, bg=BG_MODAL_CANVAS)
        p_nav.grid(row=0, column=0, sticky="w")

        btn_prev = create_btn_secondary(
            p_nav, text="◀ Halaman Sebelumnya", size="sm", command=self._prev_page
        )
        btn_prev.pack(side="left", padx=(0, 4))

        self.lbl_page_info = tk.Label(
            p_nav, text=f"Halaman 1 / {self.total_pages}",
            font=FONT_LABEL, fg=TEXT_PRIMARY, bg=BG_MODAL_CANVAS
        )
        self.lbl_page_info.pack(side="left", padx=4)

        btn_next = create_btn_secondary(
            p_nav, text="Halaman Berikutnya ▶", size="sm", command=self._next_page
        )
        btn_next.pack(side="left", padx=(4, 8))

        # Nomor kolom tidak lagi dibatasi: baris terpisah agar tidak terpotong
        ctrl_bar.columnconfigure(0, weight=1)

        # Right Container: Paper Format + Printer Selection & Action Buttons
        prn_frame = tk.Frame(ctrl_bar, bg=BG_MODAL_CANVAS)
        prn_frame.grid(row=1, column=0, sticky="e")

        tk.Label(prn_frame, text="Kertas/Modal:", font=FONT_LABEL, fg=TEXT_PRIMARY, bg=BG_MODAL_CANVAS).pack(side="left", padx=(0, 4))
        self.cb_paper_format = ttk.Combobox(
            prn_frame, values=self.paper_formats, state="readonly", width=17, font=FONT_MICRO
        )
        self.cb_paper_format.set(self.mode)
        self.cb_paper_format.pack(side="left", padx=(0, 8))
        self.cb_paper_format.bind("<<ComboboxSelected>>", self._on_paper_format_changed)

        tk.Label(prn_frame, text="Printer Tujuan:", font=FONT_LABEL, fg=TEXT_PRIMARY, bg=BG_MODAL_CANVAS).pack(side="left", padx=(0, 4))

        printers = self.printer_list
        self.cb_printer = ttk.Combobox(prn_frame, values=printers, state="readonly", width=16, font=FONT_MICRO)
        default_p = get_default_windows_printer() or self._detected_default_printer or printers[0]
        self.cb_printer.set(default_p if default_p in printers else printers[0])
        self.cb_printer.pack(side="left", padx=(0, 8))
        self.cb_printer.bind("<<ComboboxSelected>>", self._on_target_printer_changed)

        self.btn_pdf_preview = create_btn_outline(
            prn_frame, text="Preview PDF", size="sm", command=self._open_pdf_preview
        )
        self.btn_pdf_preview.pack(side="left", padx=(0, 8))

        self.btn_do_print = create_btn_primary(
            prn_frame, text="Cetak", size="sm", command=self._execute_print
        )
        self.btn_do_print.pack(side="left")

        # Hint kecocokan kertas & printer di baris terpisah agar tidak
        # mendorong tombol Cetak keluar dari toolbar (baris penuh di bawah)
        self.lbl_printer_paper_hint = tk.Label(
            ctrl_bar, text="", font=FONT_LABEL, fg=TEXT_ON_DARK,
            bg=BG_MODAL_CANVAS, anchor="e"
        )
        self.lbl_printer_paper_hint.grid(row=2, column=0, sticky="e", pady=(0, 0))

        # Baris kalibrasi stiker TSPL (tampil khusus saat format Label Roll dipilih)
        cal = resolve_barcode_label_calibration()
        self.cal_frame = tk.Frame(ctrl_bar, bg=BG_MODAL_CANVAS)
        self.cal_frame.grid(row=3, column=0, sticky="e", pady=(4, 0))

        tk.Label(
            self.cal_frame, text="Kalibrasi Stiker (mm):",
            font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_MODAL_CANVAS
        ).pack(side="left", padx=(0, 4))

        def _make_cal_field(label_txt: str, key: str, width: int = 5):
            tk.Label(
                self.cal_frame, text=label_txt, font=FONT_MICRO,
                fg=TEXT_PRIMARY, bg=BG_MODAL_CANVAS
            ).pack(side="left", padx=(0, 0))
            ent = tk.Entry(
                self.cal_frame, font=FONT_MICRO, width=width, justify="center",
                bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="flat", bd=0,
                highlightthickness=1, highlightbackground=BORDER_DEFAULT, highlightcolor=BORDER_FOCUS,
            )
            ent.insert(0, f"{cal[key]:g}")
            ent.pack(side="left", padx=(0, 4), ipady=1)
            attach_focus_lifecycle(ent)
            return ent

        self.ent_cal_col_gap = _make_cal_field("Gap Kolom:", "col_gap_mm", width=4)
        self.ent_cal_row_gap = _make_cal_field("Gap Baris:", "row_gap_mm", width=4)
        self.ent_cal_offset_x = _make_cal_field("Geser X:", "offset_x_mm", width=5)
        self.ent_cal_offset_y = _make_cal_field("Geser Y:", "offset_y_mm", width=5)

        self.btn_test_print = create_btn_outline(
            self.cal_frame, text="Tes 1 Baris", size="sm", command=self._test_print_one_row
        )
        self.btn_test_print.pack(side="left", padx=(0, 4))
        create_btn_secondary(
            self.cal_frame, text="Reset", size="sm", command=self._reset_calibration
        ).pack(side="left")

        self._update_printer_paper_hint()

        # 3. MAIN PAPER CONTAINER (CANVAS WITH SCROLLBARS & AUTO-CENTERING)
        body = tk.Frame(self, bg=TEXT_MUTED)
        body.pack(fill="both", expand=True, padx=12, pady=8)

        self.canvas = tk.Canvas(body, bg=TEXT_SECONDARY, highlightthickness=0)
        self.sheet_frame = tk.Frame(self.canvas, bg=PRINT_PAPER_WHITE, padx=16, pady=16, relief="flat", bd=0, highlightthickness=1, highlightbackground=BORDER_DEFAULT)
        self.canvas_window_id = self.canvas.create_window((15, 15), window=self.sheet_frame, anchor="nw")
        _setup_scrolled_canvas(body, self.canvas, self.sheet_frame, pad=15)
        self.canvas.bind("<Configure>", self._on_canvas_resize)

        # 4. BOTTOM STATUS & CLOSE BUTTON
        bot_bar = tk.Frame(self, bg=BG_MODAL_CANVAS, padx=16, pady=8)
        bot_bar.pack(fill="x", side="bottom")

        create_btn_secondary(
            bot_bar, text="Tutup", size="sm",
            command=self._close_modal
        ).pack(side="right")

    def _on_canvas_resize(self, event):
        canvas_w = event.width
        sheet_w = self.sheet_frame.winfo_reqwidth()
        x = max(15, (canvas_w - sheet_w) // 2) if canvas_w > sheet_w else 15
        self.canvas.coords(self.canvas_window_id, x, 15)

    def _render_current_page(self):
        for w in self.sheet_frame.winfo_children():
            w.destroy()

        start_idx = self.current_page * self.items_per_page
        end_idx = min(len(self.all_expanded_products), start_idx + self.items_per_page)
        page_items = self.all_expanded_products[start_idx:end_idx]

        self.lbl_page_info.configure(text=f"Halaman {self.current_page + 1} / {self.total_pages}")

        store_name = client_config.get("store_name", "TOKOKU MART")

        # Page Title Banner
        banner = tk.Frame(self.sheet_frame, bg=BG_INPUT_MUTED, padx=8, pady=4, relief="flat", bd=0, highlightthickness=1, highlightbackground=BORDER_DEFAULT)
        banner.pack(fill="x", pady=(0, 8))

        tk.Label(
            banner, text=f"KATALOG BARCODE PRODUK CURAH & HANDBOOK KASIR - {store_name}",
            font=FONT_LABEL, fg=COLOR_PRIMARY, bg=BG_INPUT_MUTED
        ).pack(side="left")

        tk.Label(
            banner, text=f"Hal. {self.current_page + 1} dari {self.total_pages} | {datetime.now().strftime('%d-%m-%Y %H:%M')}",
            font=FONT_MICRO, fg=TEXT_PLACEHOLDER, bg=BG_INPUT_MUTED
        ).pack(side="right")

        # Grid Cards
        grid = tk.Frame(self.sheet_frame, bg=PRINT_PAPER_WHITE)
        grid.pack(fill="both", expand=True)

        for c in range(self.num_cols):
            grid.columnconfigure(c, weight=1, uniform="dialog_col")

        for idx, prod in enumerate(page_items):
            r = idx // self.num_cols
            c = idx % self.num_cols

            card = self.parent_view._create_barcode_label_widget(
                grid, prod, self.show_price, self.show_store, store_name,
                is_compact=(self.num_cols >= 3),
                is_mini_sticker=("33x15" in self.mode or "Line" in self.mode)
            )
            card.grid(row=r, column=c, padx=4, pady=4, sticky="nsew")

    def _prev_page(self):
        if self.current_page > 0:
            self.current_page -= 1
            self._render_current_page()

    def _next_page(self):
        if self.current_page < self.total_pages - 1:
            self.current_page += 1
            self._render_current_page()

    def _paper_kind(self, mode=None):
        mode = mode or self.mode
        return "a4" if "A4" in mode else "label"

    def _is_label_printer(self, name):
        if not name:
            return False
        n = name.lower()
        return any(k in n for k in (
            "label", "tspl", "tsc", "zebra", "godex", "dymo", "labelwriter", "brother",
            "xprinter", "blueprint", "kassen", "gprinter", "rongta", "argox", "honeywell",
            "sato", "panda", "barcode", "sticker",
        ))

    def _resolve_printer(self):
        prn = (self.cb_printer.get() or "").strip()
        if not prn or prn in ("Default Windows Printer", "Default Printer", "Default"):
            prn = get_default_windows_printer() or ""
        return prn

    def _update_printer_paper_hint(self):
        if not hasattr(self, "lbl_printer_paper_hint"):
            return
        prn = self.cb_printer.get() or ""
        actual = self._resolve_printer() or "Default Printer"
        format_name = self.cb_paper_format.get()
        kind = self._paper_kind(format_name)
        is_thermal_p = is_thermal_printer(actual)
        is_label_p = self._is_label_printer(prn or actual)

        # Tombol PDF Preview hanya untuk kertas A4; bar Kalibrasi khusus Label Roll TSPL
        if hasattr(self, "btn_pdf_preview"):
            if kind == "a4":
                self.btn_pdf_preview.pack(side="left", padx=(0, 8))
            else:
                self.btn_pdf_preview.pack_forget()
        if hasattr(self, "cal_frame"):
            if kind == "label":
                self.cal_frame.grid()
            else:
                self.cal_frame.grid_remove()

        if kind == "a4" and is_thermal_p:
            self.lbl_printer_paper_hint.configure(
                text="Kertas A4 TIDAK SESUAI utk Printer Thermal (roll 58/80mm)!",
                fg=TEXT_RED_LIGHT
            )
        elif kind == "a4" and is_label_p:
            self.lbl_printer_paper_hint.configure(
                text="A4 TIDAK SESUAI utk Printer Label — pilih kertas label/stiker!",
                fg=TEXT_RED_LIGHT
            )
        elif kind == "a4":
            self.lbl_printer_paper_hint.configure(
                text=f"Sesuai: {actual} (Kertas A4 / Inkjet) — bisa Preview PDF",
                fg=TEXT_EMERALD_LIGHT
            )
        elif kind == "label" and is_label_p:
            self.lbl_printer_paper_hint.configure(
                text=f"Sesuai: {actual} (Printer Label Stiker TSPL)",
                fg=TEXT_EMERALD_LIGHT
            )
        elif kind == "label" and is_thermal_p:
            self.lbl_printer_paper_hint.configure(
                text=f"ℹ Kertas Label pada {actual} (thermal) — pastikan stiker thermal",
                fg=TEXT_AMBER_LIGHT
            )
        elif kind == "label":
            self.lbl_printer_paper_hint.configure(
                text=f"ℹ Kertas Label Stiker dipilih pada {actual}",
                fg=TEXT_AMBER_LIGHT
            )
        else:
            self.lbl_printer_paper_hint.configure(text=f"Printer: {actual}", fg=TEXT_ON_DARK)

    def _on_target_printer_changed(self, event=None):
        prn = (self.cb_printer.get() or "").strip()
        actual = self._resolve_printer()
        format_name = self.cb_paper_format.get()
        kind = self._paper_kind(format_name)
        is_thermal_p = is_thermal_printer(actual)
        is_label_p = self._is_label_printer(prn or actual)

        if is_thermal_p and kind == "a4":
            if messagebox.askyesno(
                "Sesuaikan Format Kertas",
                f"Printer '{prn}' adalah printer kasir thermal roll dan tidak bisa memuat kertas A4.\n\n"
                f"Ubah format kertas ke 'Label Roll 33x15 mm (3 Line / Kolom)'?",
                parent=self
            ):
                self.cb_paper_format.set("Label Roll 33x15 mm (3 Line / Kolom)")
                self._on_paper_format_changed()
        elif is_label_p and kind != "label":
            if messagebox.askyesno(
                "Sesuaikan Format Kertas",
                f"Printer '{prn}' terdeteksi sebagai printer label/stiker thermal (TSPL).\n\n"
                f"Ubah format kertas ke 'Label Roll 33x15 mm (3 Line / Kolom)'?",
                parent=self
            ):
                self.cb_paper_format.set("Label Roll 33x15 mm (3 Line / Kolom)")
                self._on_paper_format_changed()
        elif not is_thermal_p and not is_label_p and kind == "label":
            if messagebox.askyesno(
                "Sesuaikan Format Kertas",
                f"Printer '{prn}' terdeteksi sebagai printer standar/kantor (bukan printer label roll).\n\n"
                f"Ubah format kertas ke 'Handbook Kasir A4 (Grid 4 Kolom)'?",
                parent=self
            ):
                self.cb_paper_format.set("Handbook Kasir A4 (Grid 4 Kolom)")
                self._on_paper_format_changed()

        self._update_printer_paper_hint()

    def _on_paper_format_changed(self, event=None):
        self.mode = self.cb_paper_format.get()
        if "Grid 4 Kolom" in self.mode:
            self.items_per_page, self.num_cols = 24, 4
        elif "2 Line" in self.mode:
            self.items_per_page, self.num_cols = 20, 2
        elif "3 Line" in self.mode:
            self.items_per_page, self.num_cols = 30, 3
        elif "Grid 3 Kolom" in self.mode:
            self.items_per_page, self.num_cols = 18, 3
        else:
            self.items_per_page, self.num_cols = 30, 3
        self.total_pages = max(1, (len(self.all_expanded_products) + self.items_per_page - 1) // self.items_per_page)
        self.current_page = min(self.current_page, self.total_pages - 1)
        self.lbl_page_info.configure(text=f"Halaman {self.current_page + 1} / {self.total_pages}")
        self._update_printer_paper_hint()
        self._render_current_page()

    def _set_print_actions_state(self, state: str):
        for attr in ("btn_pdf_preview", "btn_do_print", "btn_test_print"):
            btn = getattr(self, attr, None)
            if btn is not None and btn.winfo_exists():
                try:
                    btn.configure(state=state)
                except Exception:
                    pass

    def _open_pdf_preview(self):
        kind = self._paper_kind()
        if kind != "a4":
            messagebox.showinfo("Info", "Preview PDF tersedia untuk kertas A4 (printer inkjet/kantor).", parent=self)
            return
        products_snap = list(self.all_expanded_products)
        show_price = self.show_price
        show_store = self.show_store
        num_cols = self.num_cols
        self._set_print_actions_state("disabled")

        def _task():
            pages = generate_barcode_pdf_pages(
                products_snap,
                show_price=show_price,
                show_store=show_store,
                num_cols=num_cols,
            )
            now_str = datetime.now().strftime("%Y%m%d_%H%M%S")
            pdf_path = os.path.abspath(os.path.join(get_receipts_dir(), f"barcode_handbook_{now_str}.pdf"))
            pages[0].save(pdf_path, "PDF", resolution=200, save_all=True, append_images=pages[1:])
            if sys.platform == "win32":
                os.startfile(pdf_path)
            else:
                import webbrowser
                webbrowser.open(f"file:///{pdf_path}")
            return pdf_path

        def _on_done(pdf_path):
            if not self.winfo_exists():
                return
            self._set_print_actions_state("normal")
            messagebox.showinfo("Preview PDF", f"PDF handbook barcode dibuka:\n{pdf_path}", parent=self)

        def _on_err(e):
            if not self.winfo_exists():
                return
            self._set_print_actions_state("normal")
            messagebox.showerror("Gagal Membuat PDF", f"Preview PDF tidak dapat dibuat:\n\n{e}", parent=self)

        run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)

    def _read_and_save_calibration(self):
        """Membaca nilai kalibrasi stiker dari input toolbar, validasi, dan simpan ke station_config."""
        base = resolve_barcode_label_calibration()
        fields = [
            ("Gap Kolom", self.ent_cal_col_gap, "col_gap_mm", 0.0, 10.0),
            ("Gap Baris", self.ent_cal_row_gap, "row_gap_mm", 0.5, 10.0),
            ("Geser X", self.ent_cal_offset_x, "offset_x_mm", -15.0, 15.0),
            ("Geser Y", self.ent_cal_offset_y, "offset_y_mm", -10.0, 10.0),
        ]
        cal = dict(base)
        for label_txt, widget, key, lo, hi in fields:
            raw = widget.get().strip().replace(",", ".")
            try:
                val = float(raw)
            except ValueError:
                messagebox.showerror(
                    "Kalibrasi Tidak Valid",
                    f"Nilai '{label_txt}' harus berupa angka (mm), contoh: 2, 3, -1.5, atau 1.5.",
                    parent=self,
                )
                widget.focus_set()
                return None
            if not (lo <= val <= hi):
                messagebox.showerror(
                    "Kalibrasi Di Luar Batas",
                    f"Nilai '{label_txt}' harus berada di antara {lo:g} sampai {hi:g} mm.",
                    parent=self,
                )
                widget.focus_set()
                return None
            cal[key] = round(val, 2)

        update_client_config({"barcode_label_calibration": cal})
        return cal

    def _reset_calibration(self):
        defaults = dict(DEFAULT_BARCODE_LABEL_CALIBRATION)
        for widget, key in (
            (self.ent_cal_col_gap, "col_gap_mm"),
            (self.ent_cal_row_gap, "row_gap_mm"),
            (self.ent_cal_offset_x, "offset_x_mm"),
            (self.ent_cal_offset_y, "offset_y_mm"),
        ):
            widget.delete(0, "end")
            widget.insert(0, f"{defaults[key]:g}")
        update_client_config({"barcode_label_calibration": defaults})

    def _test_print_one_row(self):
        """Mencetak tepat 1 baris penuh (2 atau 3 kolom) untuk mengecek presisi stiker tanpa boros roll."""
        if not self.all_expanded_products:
            return
        cal = self._read_and_save_calibration()
        if cal is None:
            return
        prn = self.cb_printer.get()
        actual = self._resolve_printer()
        target_prn = actual or prn
        format_name = self.cb_paper_format.get()
        cols = 2 if "2 Line" in format_name else 3
        sample_row = [self.all_expanded_products[i % len(self.all_expanded_products)] for i in range(cols)]
        show_price = self.show_price
        show_store = self.show_store
        self._set_print_actions_state("disabled")

        def _task():
            return print_barcode_labels_to_printer(
                expanded_products=sample_row,
                printer_name=target_prn,
                mode=format_name,
                show_price=show_price,
                show_store=show_store,
                calibration=cal,
            )

        def _on_done(res):
            if not self.winfo_exists():
                return
            self._set_print_actions_state("normal")
            success, msg = res
            if success:
                messagebox.showinfo(
                    "Tes Kalibrasi 1 Baris",
                    f"1 baris uji ({cols} stiker) dikirim ke '{target_prn}'.\n\n"
                    f"• Gap Kolom: {cal['col_gap_mm']:g} mm | Gap Baris: {cal['row_gap_mm']:g} mm\n"
                    f"• Geser X: {cal['offset_x_mm']:g} mm | Geser Y: {cal['offset_y_mm']:g} mm\n\n"
                    f"Jika kolom 2-3 masih bergeser kiri/kanan, ubah Gap Kolom; "
                    f"jika semua kolom geser seragam, ubah Geser X/Y.",
                    parent=self,
                )
            else:
                messagebox.showerror("Gagal Tes Cetak", msg, parent=self)

        def _on_err(e):
            if not self.winfo_exists():
                return
            self._set_print_actions_state("normal")
            messagebox.showerror("Gagal Tes Cetak", f"Tes cetak tidak berhasil:\n\n{e}", parent=self)

        run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)

    def _execute_print(self):
        prn = self.cb_printer.get()
        format_name = self.cb_paper_format.get()
        kind = self._paper_kind(format_name)
        actual = self._resolve_printer()
        is_thermal_p = is_thermal_printer(actual)
        is_label_p = self._is_label_printer(prn or actual)

        # Validasi kesesuaian kertas & printer (sama seperti halaman cetak price tag)
        if kind == "a4" and (is_thermal_p or is_label_p):
            msg = (
                f"PERINGATAN KETIDAKSESUAIAN KERTAS & PRINTER!\n\n"
                f"• Format Kertas Dipilih : {format_name}\n"
                f"• Printer Tujuan        : {actual} (terdeteksi PRINTER THERMAL / LABEL ROLL)\n\n"
                f"Printer label/thermal hanya memakai kertas roll, TIDAK BISA mencetak lembaran A4.\n\n"
                f"Ubah otomatis ke 'Label Roll 33x15 mm (3 Line / Kolom)'?"
            )
            resp = messagebox.askyesnocancel("Periksa Printer & Format Kertas", msg, icon="warning", parent=self)
            if resp is True:
                self.cb_paper_format.set("Label Roll 33x15 mm (3 Line / Kolom)")
                self._on_paper_format_changed()
                format_name = self.cb_paper_format.get()
                kind = self._paper_kind(format_name)
            else:
                return
        elif kind == "label" and not is_thermal_p and not is_label_p and actual not in ("", "Default"):
            msg = (
                f"ℹ KONFIRMASI PRINTER TUJUAN:\n\n"
                f"• Format Kertas Dipilih : {format_name}\n"
                f"• Printer Tujuan        : {actual} (Bukan Printer Label Stiker)\n\n"
                f"Format Roll Label dipilih pada printer standar/kantor. Lanjutkan mencetak?"
            )
            if not messagebox.askyesno("Konfirmasi Printer", msg, icon="question", parent=self):
                return

        cal = None
        if kind == "label":
            cal = self._read_and_save_calibration()
            if cal is None:
                return

        target_prn = actual or prn
        products_snap = list(self.all_expanded_products)
        show_price = self.show_price
        show_store = self.show_store
        self._set_print_actions_state("disabled")

        def _task():
            return print_barcode_labels_to_printer(
                expanded_products=products_snap,
                printer_name=target_prn,
                mode=format_name,
                show_price=show_price,
                show_store=show_store,
                calibration=cal,
            )

        def _on_done(res):
            if not self.winfo_exists():
                return
            self._set_print_actions_state("normal")
            success, msg = res
            if success:
                messagebox.showinfo(
                    "Cetak Barcode",
                    f"{msg}\n\n"
                    f"• Printer: {target_prn}\n"
                    f"• Mode: {format_name}\n\n"
                    f"Silakan periksa printer fisik Anda.",
                    parent=self
                )
            else:
                messagebox.showerror("Gagal Mencetak", msg, parent=self)

        def _on_err(e):
            if not self.winfo_exists():
                return
            self._set_print_actions_state("normal")
            messagebox.showerror("Gagal Mencetak", f"Pencetakan tidak berhasil:\n\n{e}", parent=self)

        run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)
