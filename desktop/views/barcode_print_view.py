import os
import sys
from pathlib import Path
import json
import tkinter as tk
from tkinter import ttk, messagebox
import customtkinter as ctk
from datetime import datetime
from PIL import Image, ImageDraw, ImageFont, ImageTk

from desktop.styles import (
    BG_INFO,
    BG_INPUT_FIELD,
    BG_INPUT_MUTED,
    BG_MAIN,
    BG_MODAL_HEADER,
    BG_SIDEBAR_TEAL,
    BG_SURFACE_CARD,
    BG_TEAL_TINT,
    BORDER_DEFAULT,
    COLOR_BLUE,
    COLOR_CYAN,
    COLOR_GREEN,
    COLOR_PRIMARY,
    COLOR_SKY,
    COLOR_SUCCESS,
    FONT_MONO,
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
    TEXT_SKY_ACCENT,
    center_window,
    format_rupiah,
    get_zebra_tag,
    setup_treeview_zebra_striping,
)
from desktop.design_system import (
    FONT_SECTION, FONT_SUB_SECTION, FONT_EMPHASIS, FONT_BODY, FONT_LABEL, FONT_CAPTION, FONT_MICRO
)
from desktop.spacing import SP_4, SP_16, SP_32
from desktop.api_client import api_client, run_in_background
from desktop.config import client_config
from desktop.thermal_printer import (
    print_barcode_labels_to_printer, is_thermal_printer, get_default_windows_printer
)
from desktop.views.pagination_helper import TablePaginator
from desktop.views.station_config_dialog import detect_installed_printers
from desktop.views.button_helper import (
    UIButton, create_btn_primary, create_btn_success, create_btn_danger,
    create_btn_secondary, create_btn_warning, create_btn_outline, create_btn_dark,
    create_btn_save, create_btn_cancel
)
from desktop.utils.barcode_generator import Code128Generator

_BARCODE_QUEUE_FILE = Path(os.getenv("APPDATA", Path.home() / "AppData" / "Roaming")) / "TOKOKU" / "barcode_print_queue.json"


class BarcodePrintView(tk.Frame):
    """
    Modul Cetak Barcode Produk & Handbook Kasir POS
    Fokus pada pencetakan barcode khusus untuk produk tanpa barcode pabrikan (barang curah, repack,
    produk lokal/toko) agar kasir dapat memindai langsung pada kemasan atau melalui Buku Katalog Kasir.
    
    Performa Cepat: Tidak memuat seluruh master produk di awal secara otomatis. Antrean dimulai dalam
    keadaan bersih dan produk ditambahkan secara spesifik sesuai kebutuhan pencetakan.
    """
    def __init__(self, parent, main_app):
        super().__init__(parent, bg=BG_MAIN)
        self.main_app = main_app
        self.catalog_cache = None  # Cache on-demand untuk master katalog
        self.category_cache = None
        
        # State antrean cetak: {product_id: {'product': prod, 'qty': int, 'selected': bool}}
        # Dipersistensikan secara aman ke file lokal APPDATA
        self.queue_data = self._load_queue_from_disk()
        self.barcode_img_cache = {}
        self.photo_refs = []

        self.filtered_queue_keys = []
        self._build_ui()

    def _load_queue_from_disk(self) -> dict:
        try:
            if _BARCODE_QUEUE_FILE.exists():
                with open(_BARCODE_QUEUE_FILE, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    if isinstance(data, dict):
                        return data
        except Exception as e:
            print(f"[BarcodeQueue] Gagal memuat antrean cetak dari disk: {e}")
        return {}

    def _save_queue_to_disk(self):
        try:
            _BARCODE_QUEUE_FILE.parent.mkdir(parents=True, exist_ok=True)
            with open(_BARCODE_QUEUE_FILE, "w", encoding="utf-8") as f:
                json.dump(self.queue_data, f, indent=2, ensure_ascii=False)
        except Exception as e:
            print(f"[BarcodeQueue] Gagal menyimpan antrean cetak ke disk: {e}")

    def _build_ui(self):
        container = tk.Frame(self, bg=BG_MAIN, padx=SP_16, pady=10)
        container.pack(fill="both", expand=True)

        # 1. HEADER CONTROL TOOLBAR CARD
        header_card = ctk.CTkFrame(container, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        header_card.pack(fill="x", pady=(0, 8))

        h_inner = tk.Frame(header_card, bg=BG_SURFACE_CARD, padx=12, pady=8)
        h_inner.pack(fill="x")

        # Row 1: Title & Main Action Buttons (PACK BUTTONS FIRST on right to prevent squeezing on 1366x768)
        r1 = tk.Frame(h_inner, bg=BG_SURFACE_CARD)
        r1.pack(fill="x", pady=(0, 6))

        act_frame = tk.Frame(r1, bg=BG_SURFACE_CARD)
        act_frame.pack(side="right")

        btn_print_preview = create_btn_primary(
            act_frame, text="Cetak Barcode", size="sm", command=self._open_print_dialog
        )
        btn_print_preview.pack(side="right", padx=(4, 0))

        btn_add_manual = create_btn_success(
            act_frame, text="Tambah Manual", size="sm", command=self._open_add_manual_dialog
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
            title_box, text="CETAK BARCODE PRODUK & HANDBOOK KASIR",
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
        left_pane = ctk.CTkFrame(body_split, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        left_pane.grid(row=0, column=0, sticky="nsew", padx=(0, 8))

        self._build_left_pane(left_pane)

        # RIGHT PANE: INTERACTIVE PAPER / STICKER PREVIEW
        right_pane = ctk.CTkFrame(body_split, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        right_pane.grid(row=0, column=1, sticky="nsew", padx=(8, 0))

        self._build_right_pane(right_pane)

        # Refresh initial table state
        self._filter_and_render_table()
        self._render_live_mockup()

    def _build_left_pane(self, parent):
        inner = tk.Frame(parent, bg=BG_SURFACE_CARD, padx=10, pady=8)
        inner.pack(fill="both", expand=True)

        # Search Bar for queue
        f_box = tk.Frame(inner, bg=BG_SURFACE_CARD)
        f_box.pack(fill="x", pady=(0, 6))

        tk.Label(f_box, text="Filter Antrean:", font=(FONT_NAME, 8, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left", padx=(0, 4))
        self.ent_search = ctk.CTkEntry(
            f_box, placeholder_text="Cari di antrean...", font=FONT_CAPTION,
            height=26, width=180, fg_color=BG_INPUT_FIELD, border_color=BORDER_DEFAULT,
            border_width=1, corner_radius=4
        )
        self.ent_search.pack(side="left", padx=(0, 6))
        self.ent_search.bind("<KeyRelease>", lambda e: self._filter_and_render_table())

        lbl_hint = tk.Label(
            f_box, text="Klik '+ Tambah Produk Manual' untuk menambahkan item",
            font=(FONT_NAME, 8, "italic"), fg=COLOR_SKY, bg=BG_SURFACE_CARD
        )
        lbl_hint.pack(side="left", padx=4)

        # Batch Selection Bar (split in 2 rows to prevent horizontal squeeze)
        b_bar = tk.Frame(inner, bg=BG_INPUT_MUTED, padx=8, pady=4, relief="solid", bd=1, highlightbackground=BORDER_DEFAULT)
        b_bar.pack(fill="x", pady=(0, 6))

        b_row1 = tk.Frame(b_bar, bg=BG_INPUT_MUTED)
        b_row1.pack(fill="x")

        self.lbl_selected_summary = tk.Label(
            b_row1, text="Antrean: 0 produk (0 label)",
            font=(FONT_NAME, 8, "bold"), fg=BG_SIDEBAR_TEAL, bg=BG_INPUT_MUTED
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

        tk.Label(b_row2, text="Set Qty Terpilih:", font=(FONT_NAME, 8, "bold"), fg=TEXT_SECONDARY, bg=BG_INPUT_MUTED).pack(side="left", padx=(0, 4))
        self.ent_batch_qty = tk.Entry(b_row2, font=(FONT_NAME, 8, "bold"), width=4, justify="center", bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="solid", bd=1)
        self.ent_batch_qty.insert(0, "1")
        self.ent_batch_qty.pack(side="left", padx=(0, 6), ipady=1)

        btn_apply_qty = create_btn_success(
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
        self.tree.column("qty", width=55, anchor="center")

        sb_y = ttk.Scrollbar(tree_frame, orient="vertical", command=self.tree.yview)
        sb_x = ttk.Scrollbar(tree_frame, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=sb_y.set, xscrollcommand=sb_x.set)

        sb_x.pack(side="bottom", fill="x")
        self.tree.pack(side="left", fill="both", expand=True)
        sb_y.pack(side="right", fill="y")

        setup_treeview_zebra_striping(self.tree)

        self.tree.bind("<ButtonRelease-1>", self._on_tree_click)
        self.tree.bind("<Double-1>", self._on_tree_double_click)

    def _build_right_pane(self, parent):
        inner = tk.Frame(parent, bg=BG_SURFACE_CARD, padx=10, pady=8)
        inner.pack(fill="both", expand=True)

        # Header Mockup Controls
        m_top = tk.Frame(inner, bg=BG_SURFACE_CARD)
        m_top.pack(fill="x", pady=(0, 6))

        tk.Label(
            m_top, text="PREVIEW TAMPILAN CETAK",
            font=FONT_EMPHASIS, fg=COLOR_CYAN, bg=BG_SURFACE_CARD
        ).pack(side="left")

        self.cb_paper_mode = ttk.Combobox(
            m_top, state="readonly", font=FONT_MICRO, width=32,
            values=[
                "Handbook Kasir A4 (Grid 4 Kolom)",
                "Handbook Kasir A4 (Grid 3 Kolom)",
                "Stiker Label Thermal 40x30 mm (1 Kolom)",
                "Stiker Label Thermal 50x30 mm (1 Kolom)",
                "Stiker Kertas A4 (Tom & Jerry 108 - 3 Kolom)"
            ]
        )
        self.cb_paper_mode.current(0)
        self.cb_paper_mode.pack(side="right")
        self.cb_paper_mode.bind("<<ComboboxSelected>>", lambda e: self._render_live_mockup())

        # Options Checkboxes Bar
        opt_bar = tk.Frame(inner, bg=BG_INPUT_MUTED, padx=8, pady=4, relief="solid", bd=1)
        opt_bar.pack(fill="x", pady=(0, 6))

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
        p_canvas_frame = tk.Frame(inner, bg=TEXT_MUTED, relief="solid", bd=1)
        p_canvas_frame.pack(fill="both", expand=True)

        self.paper_canvas = tk.Canvas(p_canvas_frame, bg=TEXT_MUTED, highlightthickness=0)
        p_scrollbar_y = ttk.Scrollbar(p_canvas_frame, orient="vertical", command=self.paper_canvas.yview)
        p_scrollbar_x = ttk.Scrollbar(p_canvas_frame, orient="horizontal", command=self.paper_canvas.xview)
        self.paper_canvas.configure(yscrollcommand=p_scrollbar_y.set, xscrollcommand=p_scrollbar_x.set)

        self.paper_canvas.pack(side="left", fill="both", expand=True)
        p_scrollbar_y.pack(side="right", fill="y")
        p_scrollbar_x.pack(side="bottom", fill="x")

        self.paper_sheet = tk.Frame(self.paper_canvas, bg=PRINT_PAPER_WHITE, padx=10, pady=10, relief="solid", bd=1)
        self.paper_window_id = self.paper_canvas.create_window((10, 10), window=self.paper_sheet, anchor="nw")

        self.paper_sheet.bind("<Configure>", lambda e: self.paper_canvas.configure(scrollregion=self.paper_canvas.bbox("all")))

    def load_data(self):
        """Optional reload queue trigger"""
        self._filter_and_render_table()
        self._render_live_mockup()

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
            chk_icon = "" if q_info["selected"] else ""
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

        try:
            p_id = int(item_id)
        except ValueError:
            p_id = item_id

        if col == "#1":  # Checkbox column
            if p_id in self.queue_data:
                self.queue_data[p_id]["selected"] = not self.queue_data[p_id]["selected"]
                chk_icon = "" if self.queue_data[p_id]["selected"] else ""
                vals = list(self.tree.item(item_id, "values"))
                vals[0] = chk_icon
                self.tree.item(item_id, values=vals)
                self._save_queue_to_disk()
                self._update_selected_summary()
                self._render_live_mockup()

    def _on_tree_double_click(self, event):
        item_id = self.tree.identify_row(event.y)
        if not item_id:
            return
        try:
            p_id = int(item_id)
        except ValueError:
            p_id = item_id

        if p_id not in self.queue_data:
            return

        # Prompt input qty cetak
        curr_qty = self.queue_data[p_id]["qty"]
        prod_name = self.queue_data[p_id]["product"].get("name", "Produk")

        dlg = tk.Toplevel(self)
        dlg.title("Atur Jumlah Cetak Stiker")
        dlg.geometry("360x180")
        dlg.resizable(False, False)
        dlg.configure(bg=BG_MODAL_HEADER)
        dlg.transient(self)
        dlg.grab_set()

        card = tk.Frame(dlg, bg=BG_SURFACE_CARD, padx=16, pady=SP_16)
        card.pack(fill="both", expand=True, padx=10, pady=10)

        tk.Label(card, text=f"Jumlah Stiker Barcode:", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(anchor="w")
        tk.Label(card, text=prod_name, font=FONT_MICRO, fg=TEXT_PLACEHOLDER, bg=BG_SURFACE_CARD).pack(anchor="w", pady=(0, 8))

        ent_qty = tk.Entry(card, font=FONT_SECTION, width=8, justify="center", bg=BG_INPUT_MUTED, relief="solid", bd=1)
        ent_qty.insert(0, str(curr_qty))
        ent_qty.pack(pady=4)
        ent_qty.focus()

        def _save():
            try:
                v = int(ent_qty.get().strip())
                if v < 1:
                    v = 1
                self.queue_data[p_id]["qty"] = v
                self.queue_data[p_id]["selected"] = True
                vals = list(self.tree.item(item_id, "values"))
                vals[0] = ""
                vals[8] = f"{v} lembar"
                self.tree.item(item_id, values=vals)
                self._save_queue_to_disk()
                self._update_selected_summary()
                self._render_live_mockup()
                dlg.destroy()
            except Exception:
                messagebox.showerror("Invalid", "Masukkan angka kuantitas yang valid!", parent=dlg)

        btn_f = tk.Frame(card, bg=BG_SURFACE_CARD)
        btn_f.pack(fill="x", pady=(10, 0))

        create_btn_cancel(btn_f, text="Batal", size="sm", command=dlg.destroy).pack(side="right", padx=(4, 0))
        create_btn_save(btn_f, text="Simpan", size="sm", command=_save).pack(side="right")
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
            on_add_product=self._add_product_to_queue
        )

    def _add_product_to_queue(self, prod_dict, qty=1):
        """Menambahkan produk ke antrean cetak barcode secara langsung"""
        p_id = prod_dict.get("id")
        if not p_id:
            p_id = f"custom_{len(self.queue_data) + 1}_{datetime.now().strftime('%M%S')}"
            prod_dict["id"] = p_id

        self.queue_data[p_id] = {
            "product": prod_dict,
            "qty": max(1, qty),
            "selected": True
        }
        self._save_queue_to_disk()

        self._filter_and_render_table()
        self._render_live_mockup()

    def _get_barcode_photo(self, barcode_str: str, module_width: int = 1, height: int = 34):
        if not barcode_str or not str(barcode_str).strip():
            return None
        clean_bc = str(barcode_str).strip()
        key = f"{clean_bc}_{module_width}_{height}"
        if key in self.barcode_img_cache:
            return self.barcode_img_cache[key]
        try:
            pil_img = Code128Generator.generate_image(clean_bc, module_width=module_width, height=height, show_text=False)
            photo = ImageTk.PhotoImage(pil_img)
            self.barcode_img_cache[key] = photo
            self.photo_refs.append(photo)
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
            tk.Label(empty_box, text="Daftar", font=(FONT_NAME, 36), bg=PRINT_PAPER_WHITE).pack(pady=(0, 6))
            tk.Label(empty_box, text="Antrean Cetak Barcode Kosong", font=FONT_SUB_SECTION, fg=TEXT_MUTED, bg=PRINT_PAPER_WHITE).pack()
            tk.Label(
                empty_box,
                text="Klik tombol '+ Tambah Produk Manual' di atas untuk memilih\nproduk curah / tanpa barcode yang ingin dicetak labelnya.",
                font=FONT_MICRO, fg=TEXT_PLACEHOLDER, bg=PRINT_PAPER_WHITE, justify="center"
            ).pack(pady=(6, 12))
            
            btn_add_from_mockup = create_btn_success(
                empty_box, text="Tambah Produk Sekarang", size="md",
                command=self._open_add_manual_dialog
            )
            btn_add_from_mockup.pack()
            return

        mode = self.cb_paper_mode.get()
        show_price = self.var_show_price.get()
        show_store = self.var_show_store.get()
        store_name = client_config.get("store_name", "TOKOKU MART")

        # Flat expanded list based on copies / qty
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
        p_hdr = tk.Frame(self.paper_sheet, bg=BG_INPUT_MUTED, padx=8, pady=4, relief="solid", bd=1)
        p_hdr.pack(fill="x", pady=(0, 8))
        tk.Label(p_hdr, text=f"{mode} - Menampilkan {len(expanded_items)} Label Preview", font=(FONT_NAME, 8, "bold"), fg=COLOR_PRIMARY, bg=BG_INPUT_MUTED).pack(side="left")

        # Grid Card Frame
        grid_frame = tk.Frame(self.paper_sheet, bg=PRINT_PAPER_WHITE)
        grid_frame.pack(fill="both", expand=True)

        if "Grid 4 Kolom" in mode:
            num_cols = 4
        elif "Grid 3 Kolom" in mode or "Tom & Jerry 108" in mode:
            num_cols = 3
        elif "1 Kolom" in mode:
            num_cols = 1
        else:
            num_cols = 3

        for i in range(num_cols):
            grid_frame.columnconfigure(i, weight=1, uniform="mockup_col")

        for idx, prod in enumerate(expanded_items):
            r = idx // num_cols
            c = idx % num_cols

            card = self._create_barcode_label_widget(grid_frame, prod, show_price, show_store, store_name, is_compact=(num_cols >= 3))
            card.grid(row=r, column=c, padx=3, pady=3, sticky="nsew")

    def _create_barcode_label_widget(self, parent, prod, show_price, show_store, store_name, is_compact=False):
        card = tk.Frame(parent, bg=PRINT_PAPER_WHITE, padx=6, pady=5, relief="solid", bd=1)

        p_name = str(prod.get("name", "NAMA PRODUK")).upper()
        p_code = prod.get("code") or prod.get("sku") or (f"{prod.get('id', 1):08d}" if prod.get('id') else "")
        raw_bc = prod.get("barcode")
        barcode_str = str(raw_bc if (raw_bc is not None and str(raw_bc).strip() and str(raw_bc).strip().lower() != "none") else p_code).strip()
        sell_p = float(prod.get("sell_price", 0) or 0)
        unit = str(prod.get("unit", "PCS")).upper()

        # 1. Header: Store Name / Brand
        if show_store:
            tk.Label(
                card, text=store_name,
                font=(FONT_NAME, 6 if is_compact else 7, "bold"), fg=TEXT_PLACEHOLDER, bg=PRINT_PAPER_WHITE
            ).pack(anchor="center")

        # 2. Product Name (Bold & Crisp)
        lbl_name = tk.Label(
            card, text=p_name[:24] + ("..." if len(p_name) > 24 else ""),
            font=(FONT_NAME, 7 if is_compact else 9, "bold"), fg=TEXT_PRIMARY, bg=PRINT_PAPER_WHITE,
            wraplength=140 if is_compact else 220, justify="center"
        )
        lbl_name.pack(anchor="center", pady=(1, 2))

        # 3. Real 1D Barcode Image Graphic
        photo = self._get_barcode_photo(barcode_str, module_width=1, height=28 if is_compact else 36)
        if photo:
            lbl_bc_img = tk.Label(card, image=photo, bg=PRINT_PAPER_WHITE)
            lbl_bc_img.pack(anchor="center", pady=(1, 1))
        else:
            tk.Label(card, text="|||||||||||||||||||||||||||||", font=(FONT_MONO, 8), fg=PRINT_INK_BLACK, bg=PRINT_PAPER_WHITE).pack()

        # 4. Barcode String Human-Readable Text
        tk.Label(
            card, text=f"*{barcode_str}*",
            font=("Consolas", 7 if is_compact else 8, "bold"), fg=PRINT_INK_BLACK, bg=PRINT_PAPER_WHITE
        ).pack(anchor="center")

        # 5. Bottom Metadata Row: 8-Digit Product Code + Price & Unit
        b_frame = tk.Frame(card, bg=PRINT_PAPER_WHITE)
        b_frame.pack(fill="x", pady=(2, 0))

        tk.Label(
            b_frame, text=f"PLU: {p_code}",
            font=("Consolas", 6 if is_compact else 7, "bold"), fg=COLOR_BLUE, bg=PRINT_PAPER_WHITE
        ).pack(side="left")

        if show_price and sell_p > 0:
            price_text = f"{format_rupiah(sell_p)}/{unit}"
            tk.Label(
                b_frame, text=price_text,
                font=(FONT_NAME, 7 if is_compact else 8, "bold"), fg=COLOR_SUCCESS, bg=PRINT_PAPER_WHITE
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


class AddManualBarcodeDialog(tk.Toplevel):
    """
    Dialog untuk menambahkan produk ke antrean cetak barcode secara manual:
    1. Memilih dari katalog master produk dengan visual loading & pencarian cepat
    2. Input produk curah / repack kustom ad-hoc
    """
    def __init__(self, parent_view, on_add_product):
        super().__init__(parent_view)
        self.parent_view = parent_view
        self.on_add_product = on_add_product
        self.products = self.parent_view.catalog_cache or []
        self.categories = self.parent_view.category_cache or []
        self.filtered_prods = list(self.products)
        self._cat_search_token = 0
        self._cat_search_job = None
        self._last_cat_results = []

        self.title("Tambah Produk Manual ke Antrean Barcode")
        self.geometry("720x560")
        self.minsize(620, 480)
        self.resizable(True, True)
        self.configure(bg=BG_MODAL_HEADER)
        self.transient(parent_view)
        self.grab_set()

        self._build_ui()
        center_window(self, 720, 560, parent_view.winfo_toplevel())

        # Load catalog asynchronously if not cached
        if not self.products:
            self._load_catalog_async()

    def _build_ui(self):
        # Header
        header = tk.Frame(self, bg=BG_MODAL_HEADER, height=60, padx=16, pady=10)
        header.pack(fill="x", side="top")

        lbl_badge = tk.Label(
            header, text="Label", font=(FONT_NAME, 16),
            bg=COLOR_SKY, fg=BG_MODAL_HEADER, width=2, height=1, relief="solid", bd=1
        )
        lbl_badge.pack(side="left", padx=(0, 12))

        title_f = tk.Frame(header, bg=BG_MODAL_HEADER)
        title_f.pack(side="left", fill="y")

        tk.Label(
            title_f, text="Tambah Produk Manual ke Antrean Barcode",
            font=FONT_SECTION, fg=TEXT_SKY_ACCENT, bg=BG_MODAL_HEADER
        ).pack(anchor="w")

        tk.Label(
            title_f, text="Pilih produk dari master data atau buat entri kustom barang curah",
            font=FONT_MICRO, fg=TEXT_PLACEHOLDER, bg=BG_MODAL_HEADER
        ).pack(anchor="w")

        # Notebook Tabs
        self.notebook = ttk.Notebook(self)
        self.notebook.pack(fill="both", expand=True, padx=SP_16, pady=8)

        # Tab 1: Pilih dari Master Produk
        self.tab_catalog = tk.Frame(self.notebook, bg=BG_SURFACE_CARD, padx=12, pady=10)
        self.notebook.add(self.tab_catalog, text="Pilih dari Master Data")
        self._build_catalog_tab(self.tab_catalog)

        # Tab 2: Entri Produk Curah / Custom Ad-Hoc
        self.tab_custom = tk.Frame(self.notebook, bg=BG_SURFACE_CARD, padx=16, pady=12)
        self.notebook.add(self.tab_custom, text="Input Produk Curah Baru / Custom")
        self._build_custom_tab(self.tab_custom)

        # Bottom Close Button
        bot = tk.Frame(self, bg=BG_MODAL_HEADER, padx=16, pady=8)
        bot.pack(fill="x", side="bottom")

        create_btn_secondary(
            bot, text="Tutup", size="sm", command=self.destroy
        ).pack(side="right")

    def _build_catalog_tab(self, parent):
        # Loading banner
        self.lbl_loading_banner = tk.Label(
            parent, text="", font=(FONT_NAME, 8, "bold"),
            fg=COLOR_BLUE, bg=BG_INFO, padx=8, pady=SP_4, relief="solid", bd=1
        )

        # Filter row
        f_row = tk.Frame(parent, bg=BG_SURFACE_CARD)
        f_row.pack(fill="x", pady=(0, 6))

        tk.Label(f_row, text="Cari Produk:", font=(FONT_NAME, 8, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left", padx=(0, 4))
        self.ent_cat_search = tk.Entry(f_row, font=FONT_CAPTION, bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="solid", bd=1, width=22)
        self.ent_cat_search.pack(side="left", padx=(0, 6), ipady=3)
        self.ent_cat_search.bind("<KeyRelease>", self._on_cat_search_key)
        self.ent_cat_search.bind("<Return>", self._on_cat_enter)

        self.cb_dialog_cat = ttk.Combobox(f_row, state="readonly", width=14, font=FONT_MICRO)
        self.cb_dialog_cat.set("Semua Kategori")
        self.cb_dialog_cat.pack(side="left", padx=(0, 6))
        self.cb_dialog_cat.bind("<<ComboboxSelected>>", lambda e: self._filter_catalog())

        self.var_curah_filter = tk.BooleanVar(value=True)
        chk_curah = tk.Checkbutton(
            f_row, text="Hanya Barang Curah", variable=self.var_curah_filter,
            font=(FONT_NAME, 8, "bold"), fg=BG_SIDEBAR_TEAL, bg=BG_SURFACE_CARD,
            activebackground=BG_SURFACE_CARD, activeforeground=BG_SIDEBAR_TEAL,
            command=self._filter_catalog
        )
        chk_curah.pack(side="left", padx=(2, 0))

        # Hint default: field kosong sampai pengguna mengetik / scan
        self.lbl_cat_hint = tk.Label(
            parent, text="Default kosong — ketik SKU / kode / barcode / nama (atau scan barcode), hasil muncul otomatis lalu Enter untuk mengunci, atau klik dua kali untuk menambah.",
            font=(FONT_NAME, 8, "italic"), fg=COLOR_SKY, bg=BG_SURFACE_CARD, justify="left", anchor="w", wraplength=680
        )
        self.lbl_cat_hint.pack(fill="x", pady=(0, 6))

        # Table
        t_frame = tk.Frame(parent, bg=BG_SURFACE_CARD)
        t_frame.pack(fill="both", expand=True)

        cols = ("code", "barcode", "name", "category", "unit", "price")
        self.catalog_tree = ttk.Treeview(t_frame, columns=cols, show="headings", selectmode="browse")

        self.catalog_tree.heading("code", text="Kode (8 Digit)")
        self.catalog_tree.heading("barcode", text="Barcode")
        self.catalog_tree.heading("name", text="Nama Produk")
        self.catalog_tree.heading("category", text="Kategori")
        self.catalog_tree.heading("unit", text="Satuan")
        self.catalog_tree.heading("price", text="Harga Jual")

        self.catalog_tree.column("code", width=95, anchor="center")
        self.catalog_tree.column("barcode", width=110, anchor="center")
        self.catalog_tree.column("name", width=200, anchor="w")
        self.catalog_tree.column("category", width=95, anchor="w")
        self.catalog_tree.column("unit", width=55, anchor="center")
        self.catalog_tree.column("price", width=85, anchor="e")

        sb = ttk.Scrollbar(t_frame, orient="vertical", command=self.catalog_tree.yview)
        sb_x = ttk.Scrollbar(t_frame, orient="horizontal", command=self.catalog_tree.xview)
        self.catalog_tree.configure(yscrollcommand=sb.set, xscrollcommand=sb_x.set)

        sb_x.pack(side="bottom", fill="x")
        self.catalog_tree.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")

        setup_treeview_zebra_striping(self.catalog_tree)
        self.catalog_tree.bind("<Double-1>", lambda e: self._submit_from_catalog())

        # Bottom Action Bar
        act_box = tk.Frame(parent, bg=BG_INPUT_MUTED, padx=10, pady=8, relief="solid", bd=1, highlightbackground=BORDER_DEFAULT)
        act_box.pack(fill="x", pady=(8, 0))

        tk.Label(act_box, text="Jumlah Stiker (Qty):", font=FONT_LABEL, fg=TEXT_PRIMARY, bg=BG_INPUT_MUTED).pack(side="left", padx=(0, 6))
        self.ent_cat_qty = tk.Entry(act_box, font=FONT_EMPHASIS, width=5, justify="center", bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="solid", bd=1)
        self.ent_cat_qty.insert(0, "1")
        self.ent_cat_qty.pack(side="left", padx=(0, 12), ipady=2)

        self.lbl_cat_count = tk.Label(act_box, text="0 produk", font=FONT_MICRO, fg=TEXT_MUTED, bg=BG_INPUT_MUTED)
        self.lbl_cat_count.pack(side="left")

        btn_add = create_btn_success(
            act_box, text="Masukkan ke Antrean Cetak", size="md", command=self._submit_from_catalog
        )
        btn_add.pack(side="right")

    def _load_catalog_async(self):
        self.lbl_loading_banner.configure(text="Sedang memuat katalog master produk...")
        self.lbl_loading_banner.pack(fill="x", pady=(0, 6), before=self.tab_catalog.winfo_children()[1])

        store_id = client_config.get("store_id", 1)

        def _fetch():
            prods = api_client.get_all_products(store_id=store_id)
            cats = []
            try:
                cats = api_client.get_categories() or []
            except Exception:
                pass
            return prods, cats

        def _on_done(result):
            if not self.winfo_exists():
                return
            prods, cats = result
            self.products = prods
            self.categories = cats
            self.parent_view.catalog_cache = prods
            self.parent_view.category_cache = cats

            self.lbl_loading_banner.pack_forget()

            cat_names = sorted(list(set([c.get("name") for c in self.categories if isinstance(c, dict) and c.get("name")])))
            self.cb_dialog_cat["values"] = ["Semua Kategori"] + cat_names

            self._filter_catalog()

        def _on_error(err):
            if not self.winfo_exists():
                return
            if hasattr(self, "lbl_loading_banner"):
                self.lbl_loading_banner.pack_forget()
            messagebox.showerror("Gagal Memuat Katalog", f"Gagal memuat katalog produk untuk cetak barcode:\n{err}", parent=self)

        run_in_background(_fetch, on_done=_on_done, on_error=_on_error, root=self)

    def _is_curah_prod(self, p):
        bc = str(p.get("barcode", "")).strip()
        name = str(p.get("name", "")).lower()
        unit = str(p.get("unit", "")).upper()
        
        curah_keywords = ["curah", "timbang", "kiloan", "ecer", "repack", "plastik", "sak", "karung", "bungkus", "beras", "gula", "telur", "minyak"]
        if any(kw in name for kw in curah_keywords):
            return True
        if unit in ("KG", "GRAM", "SAK", "POUCH", "BKS") and len(bc) < 13:
            return True
        if len(bc) <= 8 or bc.startswith("00") or not bc.isdigit():
            return True
        return False

    def _on_cat_search_key(self, event=None):
        keysym = getattr(event, "keysym", "") if event is not None else ""
        if keysym in ("Return", "Up", "Down"):
            return
        if self._cat_search_job is not None:
            try:
                self.after_cancel(self._cat_search_job)
            except Exception:
                pass
            self._cat_search_job = None
        q = self.ent_cat_search.get().strip()
        self._cat_search_job = self.after(320, lambda: self._do_cat_search(q))

    def _do_cat_search(self, q):
        self._clear_cat_search_job()
        token = self._cat_search_token = self._cat_search_token + 1
        cat = self.cb_dialog_cat.get()
        only_curah = self.var_curah_filter.get()

        if not q:
            self._clear_catalog_results()
            return

        def _show_banner():
            if not self.winfo_exists():
                return
            self.lbl_loading_banner.configure(text="Mencari produk...")
            self.lbl_loading_banner.pack(fill="x", pady=(0, 6), before=self.tab_catalog.winfo_children()[1])

        try:
            _show_banner()
        except Exception:
            pass

        def _task():
            return api_client.search_products_light(query=q, limit=50) or []

        def _done(res):
            if not self.winfo_exists() or token != self._cat_search_token:
                return
            try:
                self.lbl_loading_banner.pack_forget()
            except Exception:
                pass
            self._last_cat_results = list(res)
            self._apply_result_filters(res, cat, only_curah)

        def _err(err):
            if not self.winfo_exists() or token != self._cat_search_token:
                return
            try:
                self.lbl_loading_banner.pack_forget()
            except Exception:
                pass
            # Fallback offline: filter katalog yang sudah dimuat di memori
            ql = q.lower()
            res = []
            for p in self.products:
                p_name = str(p.get("name", "")).lower()
                p_code = str(p.get("code") or p.get("sku") or "").lower()
                p_bc = str(p.get("barcode", "")).lower()
                if ql in p_name or ql in p_code or ql in p_bc:
                    res.append(p)
            self._last_cat_results = list(res)
            self._apply_result_filters(res, cat, only_curah)

        run_in_background(_task, on_done=_done, on_error=_err, root=self)

    def _clear_cat_search_job(self):
        if self._cat_search_job is not None:
            try:
                self.after_cancel(self._cat_search_job)
            except Exception:
                pass
            self._cat_search_job = None

    def _apply_result_filters(self, res, cat, only_curah):
        prod_map = {p["id"]: p for p in self.products}
        filtered = []
        for p in res:
            src = prod_map.get(p.get("id"))
            p = dict(p)
            if src and src.get("category_name"):
                p["category_name"] = src.get("category_name")
            if cat and cat != "Semua Kategori" and p.get("category_name") != cat:
                continue
            if only_curah and not self._is_curah_prod(p):
                continue
            filtered.append(p)
        self.filtered_prods = filtered
        self._populate_catalog_tree()
        if filtered:
            self._set_cat_hint(False)
            first_id = str(filtered[0]["id"])
            self.catalog_tree.selection_set(first_id)
            try:
                self.catalog_tree.see(first_id)
            except Exception:
                pass
        else:
            self._set_cat_hint(True)

    def _clear_catalog_results(self):
        self.filtered_prods = []
        self._populate_catalog_tree()
        self._set_cat_hint(True)

    def _set_cat_hint(self, show):
        if getattr(self, "lbl_cat_hint", None) is None:
            return
        if show:
            self.lbl_cat_hint.pack(fill="x", pady=(0, 6))
        else:
            self.lbl_cat_hint.pack_forget()

    def _on_cat_enter(self, event=None):
        q = self.ent_cat_search.get().strip()
        if not q:
            return
        if self.catalog_tree.selection():
            self.catalog_tree.focus_set()
            return
        if getattr(self, "_cat_search_job", None) is not None:
            self._clear_cat_search_job()
        self._do_cat_search(q)
        # Jika belum ada hasil (masih dalam pencarian), tunggu lalu kunci baris pertama
        self.after(400, lambda: self._lock_first_row())

    def _lock_first_row(self):
        if not self.winfo_exists():
            return
        if self.filtered_prods:
            self.catalog_tree.selection_set(str(self.filtered_prods[0]["id"]))
            self.catalog_tree.focus_set()

    def _filter_catalog(self):
        # Dipanggil saat kategori / filter curah berubah → filter ulang hasil terakhir
        q = self.ent_cat_search.get().strip()
        if not q and not self._last_cat_results:
            self._clear_catalog_results()
            return
        self._apply_result_filters(self._last_cat_results, self.cb_dialog_cat.get(), self.var_curah_filter.get())

    def _populate_catalog_tree(self):
        for r in self.catalog_tree.get_children():
            self.catalog_tree.delete(r)

        for idx, p in enumerate(self.filtered_prods[:150]):
            p_id = p["id"]
            p_code = p.get("code") or p.get("sku") or f"{p_id:08d}"
            sell_p = float(p.get("sell_price", 0) or 0)
            raw_bc = p.get("barcode")
            bc_display = str(raw_bc).strip() if (raw_bc is not None and str(raw_bc).strip() and str(raw_bc).strip().lower() != "none") else "-"
            self.catalog_tree.insert("", "end", iid=str(p_id), values=(
                p_code,
                bc_display,
                p.get("name", "-"),
                p.get("category_name", "-"),
                p.get("unit", "PCS"),
                format_rupiah(sell_p)
            ), tags=(get_zebra_tag(idx),))

        self.lbl_cat_count.configure(text=f"Menampilkan {len(self.filtered_prods)} produk")
        if self.filtered_prods:
            first_id = str(self.filtered_prods[0]["id"])
            self.catalog_tree.selection_set(first_id)

    def _submit_from_catalog(self):
        sel = self.catalog_tree.selection()
        if not sel:
            messagebox.showwarning("Peringatan", "Pilih produk dari tabel terlebih dahulu!", parent=self)
            return
        p_id = int(sel[0])
        prod = next((p for p in self.filtered_prods if p["id"] == p_id), None)
        if prod is None:
            prod = next((p for p in self.products if p["id"] == p_id), None)
        if not prod:
            messagebox.showwarning("Peringatan", "Produk tidak ditemukan di hasil pencarian.", parent=self)
            return

        # Pastikan produk memiliki barcode valid atau fallback code
        p_code = prod.get("code") or prod.get("sku") or (f"{prod['id']:08d}" if prod.get('id') else "")
        raw_bc = prod.get("barcode")
        eff_bc = str(raw_bc if (raw_bc is not None and str(raw_bc).strip() and str(raw_bc).strip().lower() != "none") else p_code).strip()
        if not eff_bc:
            messagebox.showerror(
                "Barcode Tidak Valid",
                f"Produk '{prod.get('name')}' tidak memiliki barcode maupun kode produk yang dapat dicetak!",
                parent=self
            )
            return

        try:
            qty = int(self.ent_cat_qty.get().strip())
            if qty < 1:
                qty = 1
        except Exception:
            qty = 1

        self.on_add_product(prod, qty=qty)
        messagebox.showinfo("Berhasil", f"'{prod.get('name')}' berhasil ditambahkan ke antrean cetak ({qty} label)!", parent=self)
        self.destroy()

    def _build_custom_tab(self, parent):
        grid_f = tk.Frame(parent, bg=BG_SURFACE_CARD)
        grid_f.pack(fill="both", expand=True)

        grid_f.columnconfigure(0, weight=0, minsize=140)
        grid_f.columnconfigure(1, weight=1)

        # Row 0: Nama Produk
        tk.Label(grid_f, text="Nama Produk *", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, anchor="w").grid(row=0, column=0, sticky="w", pady=6)
        self.ent_cust_name = tk.Entry(grid_f, font=FONT_BODY, bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="solid", bd=1)
        self.ent_cust_name.grid(row=0, column=1, sticky="ew", pady=6, ipady=3)
        self.ent_cust_name.insert(0, "Beras Ramos Repack 5 Kg")

        # Row 1: Barcode Batang
        tk.Label(grid_f, text="Barcode Batang *", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, anchor="w").grid(row=1, column=0, sticky="w", pady=6)
        self.ent_cust_barcode = tk.Entry(grid_f, font=FONT_BODY, bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="solid", bd=1)
        self.ent_cust_barcode.grid(row=1, column=1, sticky="ew", pady=6, ipady=3)
        self.ent_cust_barcode.insert(0, "8997012300050")

        # Row 2: Kode Produk (8 Digit)
        tk.Label(grid_f, text="Kode Produk (8 Digit)", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, anchor="w").grid(row=2, column=0, sticky="w", pady=6)
        self.ent_cust_code = tk.Entry(grid_f, font=FONT_BODY, bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="solid", bd=1)
        self.ent_cust_code.grid(row=2, column=1, sticky="ew", pady=6, ipady=3)
        self.ent_cust_code.insert(0, f"000000{len(self.parent_view.queue_data) + 1:02d}")

        # Row 3: Harga Jual & Satuan
        tk.Label(grid_f, text="Harga Jual (Rp)", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, anchor="w").grid(row=3, column=0, sticky="w", pady=6)
        
        p_row = tk.Frame(grid_f, bg=BG_SURFACE_CARD)
        p_row.grid(row=3, column=1, sticky="ew", pady=6)

        self.ent_cust_price = tk.Entry(p_row, font=FONT_EMPHASIS, bg=BG_INPUT_FIELD, fg=COLOR_GREEN, width=14, relief="solid", bd=1)
        self.ent_cust_price.pack(side="left", padx=(0, 10), ipady=3)
        self.ent_cust_price.insert(0, "65000")

        tk.Label(p_row, text="Satuan:", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left", padx=(0, 4))
        self.cb_cust_unit = ttk.Combobox(p_row, values=["KG", "PCS", "BKS", "SAK", "POUCH", "BTL", "PACK", "GRAM"], width=8, state="readonly")
        self.cb_cust_unit.current(0)
        self.cb_cust_unit.pack(side="left")

        # Row 4: Jumlah Cetak (Qty Stiker)
        tk.Label(grid_f, text="Jumlah Stiker (Qty) *", font=FONT_LABEL, fg=BG_SIDEBAR_TEAL, bg=BG_SURFACE_CARD, anchor="w").grid(row=4, column=0, sticky="w", pady=6)
        self.ent_cust_qty = tk.Entry(grid_f, font=FONT_SUB_SECTION, width=6, justify="center", bg=BG_TEAL_TINT, fg=BG_SIDEBAR_TEAL, relief="solid", bd=1)
        self.ent_cust_qty.insert(0, "5")
        self.ent_cust_qty.grid(row=4, column=1, sticky="w", pady=6, ipady=3)

        btn_submit_custom = create_btn_success(
            parent, text="Tambahkan Custom Barcode ke Antrean", size="lg", command=self._submit_custom
        )
        btn_submit_custom.pack(side="bottom", fill="x", pady=(10, 0))

    def _submit_custom(self):
        name = self.ent_cust_name.get().strip()
        bc = self.ent_cust_barcode.get().strip()
        code = self.ent_cust_code.get().strip() or f"{len(self.parent_view.queue_data) + 1:08d}"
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

        self.on_add_product(custom_prod, qty=qty)
        messagebox.showinfo("Berhasil", f"'{name}' berhasil ditambahkan ke antrean cetak ({qty} label)!", parent=self)
        self.destroy()


def _load_font(size):
    for name in ("arial.ttf", "segoeui.ttf", "arialbd.ttf", "dejavusans.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except Exception:
            continue
    return ImageFont.load_default()


def _fit_barcode_image(text, target_w, height=100, quiet=8):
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
    card_h = int(0.9 * dpi) if num_cols >= 3 else int(1.3 * dpi)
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
            cy = y0 + 8

            if show_store:
                draw.text((x0 + pad, cy), store_name, font=f_store, fill=text_gray)
                cy += 18

            name_lines = _wrap_text(draw, str(prod.get("name", "PRODUK")).upper(), f_name, inner_w)
            for line in name_lines[:2]:
                draw.text((x0 + pad, cy), line, font=f_name, fill=text_black)
                cy += 20

            barcode = str(prod.get("barcode", "") or "").strip()
            if barcode:
                height = int(0.42 * dpi)
                bc = _fit_barcode_image(barcode, inner_w, height=height)
                bx = x0 + pad + (inner_w - bc.width) // 2
                img.paste(bc, (int(bx), int(cy)), bc.convert("RGBA"))
                cy += bc.height + 6
                code_text = f"*{barcode}*"
                draw.text((x0 + pad, cy), code_text, font=f_code, fill=text_black)
                cy += 20

            if show_price:
                price = float(prod.get("sell_price", 0) or 0)
                if price > 0:
                    price_str = f"Rp {int(price):,}".replace(",", ".")
                    draw.text((x0 + pad, cy), price_str, font=f_price, fill=text_green)
                    cy += 22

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
        self.photo_refs = []
        self.printer_list = detect_installed_printers() or ["Default Windows Printer"]

        # Pastikan format awal sesuai mode yang dikirim dari halaman utama
        self.paper_formats = [
            "Handbook Kasir A4 (Grid 4 Kolom)",
            "Handbook Kasir A4 (Grid 3 Kolom)",
            "Stiker Kertas A4 (Tom & Jerry 108 - 3 Kolom)",
            "Struk Kasir Thermal Roll (58/80 mm)",
            "Stiker Label Thermal 40x30 mm (1 Kolom)",
            "Stiker Label Thermal 50x30 mm (1 Kolom)"
        ]
        if self.mode not in self.paper_formats:
            self.mode = "Handbook Kasir A4 (Grid 4 Kolom)"

        self.title("Dialog Cetak Barcode Produk & Handbook Kasir")
        
        # Responsive geometry & maximize support
        screen_w = self.winfo_screenwidth()
        screen_h = self.winfo_screenheight()
        w = min(1120, max(880, int(screen_w * 0.82)))
        h = min(800, max(640, int(screen_h * 0.85)))

        self.geometry(f"{w}x{h}")
        self.minsize(860, 580)
        self.resizable(True, True)
        self.configure(bg=BG_MODAL_HEADER)
        self.transient(parent)
        self.grab_set()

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
        elif "Grid 3 Kolom" in self.mode:
            self.items_per_page = 18
            self.num_cols = 3
        elif "Tom & Jerry 108" in self.mode:
            self.items_per_page = 30
            self.num_cols = 3
        elif "1 Kolom" in self.mode:
            self.items_per_page = 10
            self.num_cols = 1
        else:
            self.items_per_page = 24
            self.num_cols = 4

        self.total_pages = max(1, (len(self.all_expanded_products) + self.items_per_page - 1) // self.items_per_page)

        self._build_ui()
        self._render_current_page()
        center_window(self, w, h, parent.winfo_toplevel())

    def _build_ui(self):
        # 1. HEADER BAR
        header = tk.Frame(self, bg=BG_MODAL_HEADER, height=58, padx=16, pady=6)
        header.pack(fill="x", side="top")

        title_f = tk.Frame(header, bg=BG_MODAL_HEADER)
        title_f.pack(side="left")

        tk.Label(
            title_f, text="HASIL CETAK BARCODE & HANDBOOK KASIR",
            font=FONT_SECTION, fg=TEXT_SKY_ACCENT, bg=BG_MODAL_HEADER
        ).pack(anchor="w")

        tk.Label(
            title_f, text=f"Total: {len(self.all_expanded_products)} label ({self.total_pages} halaman) | Layout: {self.mode}",
            font=FONT_MICRO, fg=TEXT_PLACEHOLDER, bg=BG_MODAL_HEADER
        ).pack(anchor="w")

        # 2. CONTROL TOOLBAR WITH RESPONSIVE / UNCLIPPED LAYOUT
        ctrl_bar = tk.Frame(self, bg=BG_MODAL_HEADER, padx=12, pady=6)
        ctrl_bar.pack(fill="x")

        # Left Container: Page Navigation
        p_nav = tk.Frame(ctrl_bar, bg=BG_MODAL_HEADER)
        p_nav.grid(row=0, column=0, sticky="w")

        btn_prev = create_btn_dark(
            p_nav, text="◀ Halaman Sebelumnya", size="sm", command=self._prev_page
        )
        btn_prev.pack(side="left", padx=(0, 4))

        self.lbl_page_info = tk.Label(
            p_nav, text=f"Halaman 1 / {self.total_pages}",
            font=FONT_LABEL, fg=TEXT_ON_DARK, bg=BG_MODAL_HEADER
        )
        self.lbl_page_info.pack(side="left", padx=6)

        btn_next = create_btn_dark(
            p_nav, text="Halaman Berikutnya ▶", size="sm", command=self._next_page
        )
        btn_next.pack(side="left", padx=(4, 8))

        # Nomor kolom tidak lagi dibatasi: baris terpisah agar tidak terpotong
        ctrl_bar.columnconfigure(0, weight=1)

        # Right Container: Paper Format + Printer Selection & Action Buttons
        prn_frame = tk.Frame(ctrl_bar, bg=BG_MODAL_HEADER)
        prn_frame.grid(row=1, column=0, sticky="e")

        tk.Label(prn_frame, text="Kertas/Modal:", font=(FONT_NAME, 8, "bold"), fg=TEXT_ON_DARK, bg=BG_MODAL_HEADER).pack(side="left", padx=(0, 4))
        self.cb_paper_format = ttk.Combobox(
            prn_frame, values=self.paper_formats, state="readonly", width=17, font=FONT_MICRO
        )
        self.cb_paper_format.set(self.mode)
        self.cb_paper_format.pack(side="left", padx=(0, 8))
        self.cb_paper_format.bind("<<ComboboxSelected>>", self._on_paper_format_changed)

        tk.Label(prn_frame, text="Printer Tujuan:", font=(FONT_NAME, 8, "bold"), fg=TEXT_ON_DARK, bg=BG_MODAL_HEADER).pack(side="left", padx=(0, 4))

        printers = self.printer_list
        self.cb_printer = ttk.Combobox(prn_frame, values=printers, state="readonly", width=16, font=FONT_MICRO)
        default_p = get_default_windows_printer() or printers[0]
        self.cb_printer.set(default_p if default_p in printers else printers[0])
        self.cb_printer.pack(side="left", padx=(0, 8))
        self.cb_printer.bind("<<ComboboxSelected>>", self._on_target_printer_changed)

        self.btn_pdf_preview = create_btn_outline(
            prn_frame, text="Preview PDF", size="sm", command=self._open_pdf_preview
        )
        self.btn_pdf_preview.pack(side="left", padx=(0, 8))

        btn_do_print = create_btn_success(
            prn_frame, text="Cetak", size="sm", command=self._execute_print
        )
        btn_do_print.pack(side="left")

        # Hint kecocokan kertas & printer di baris terpisah agar tidak
        # mendorong tombol Cetak keluar dari toolbar (baris penuh di bawah)
        self.lbl_printer_paper_hint = tk.Label(
            ctrl_bar, text="", font=(FONT_NAME, 7, "bold"), fg=TEXT_ON_DARK,
            bg=BG_MODAL_HEADER, anchor="e"
        )
        self.lbl_printer_paper_hint.grid(row=2, column=0, sticky="e", pady=(2, 0))

        self._update_printer_paper_hint()

        # 3. MAIN PAPER CONTAINER (CANVAS WITH SCROLLBARS & AUTO-CENTERING)
        body = tk.Frame(self, bg=TEXT_MUTED)
        body.pack(fill="both", expand=True, padx=12, pady=8)

        self.canvas = tk.Canvas(body, bg=TEXT_SECONDARY, highlightthickness=0)
        sb_y = ttk.Scrollbar(body, orient="vertical", command=self.canvas.yview)
        sb_x = ttk.Scrollbar(body, orient="horizontal", command=self.canvas.xview)
        self.canvas.configure(yscrollcommand=sb_y.set, xscrollcommand=sb_x.set)

        self.canvas.pack(side="left", fill="both", expand=True)
        sb_y.pack(side="right", fill="y")
        sb_x.pack(side="bottom", fill="x")

        self.sheet_frame = tk.Frame(self.canvas, bg=PRINT_PAPER_WHITE, padx=16, pady=16, relief="solid", bd=1)
        self.canvas_window_id = self.canvas.create_window((15, 15), window=self.sheet_frame, anchor="nw")
        
        self.sheet_frame.bind("<Configure>", lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas.bind("<Configure>", self._on_canvas_resize)

        # 4. BOTTOM STATUS & CLOSE BUTTON
        bot_bar = tk.Frame(self, bg=BG_MODAL_HEADER, padx=16, pady=8)
        bot_bar.pack(fill="x", side="bottom")

        create_btn_secondary(
            bot_bar, text="Tutup", size="sm",
            command=self.destroy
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
        banner = tk.Frame(self.sheet_frame, bg=BG_INPUT_MUTED, padx=10, pady=6, relief="solid", bd=1)
        banner.pack(fill="x", pady=(0, 10))

        tk.Label(
            banner, text=f"KATALOG BARCODE PRODUK CURAH & HANDBOOK KASIR - {store_name}",
            font=(FONT_NAME, 9, "bold"), fg=COLOR_PRIMARY, bg=BG_INPUT_MUTED
        ).pack(side="left")

        tk.Label(
            banner, text=f"Hal. {self.current_page + 1} dari {self.total_pages} | {datetime.now().strftime('%d-%m-%Y %H:%M')}",
            font=(FONT_NAME, 8), fg=TEXT_PLACEHOLDER, bg=BG_INPUT_MUTED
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
                is_compact=(self.num_cols >= 3)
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
        if "A4" in mode:
            return "a4"
        if "Roll" in mode or "Struk" in mode:
            return "roll"
        return "label"

    def _is_label_printer(self, name):
        if not name:
            return False
        n = name.lower()
        return any(k in n for k in ("label", "tspl", "tsc", "zebra", "godex", "dymo", "labelwriter", "brother"))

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

        # Tombol PDF Preview hanya untuk kertas A4 (printer inkjet / kantor)
        if hasattr(self, "btn_pdf_preview"):
            if kind == "a4":
                self.btn_pdf_preview.pack(side="left", padx=(0, 8))
            else:
                self.btn_pdf_preview.pack_forget()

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
        elif kind == "roll" and is_thermal_p:
            self.lbl_printer_paper_hint.configure(
                text=f"Sesuai: {actual} (Thermal Roll 80/58mm)",
                fg=TEXT_EMERALD_LIGHT
            )
        elif kind == "roll" and not is_thermal_p:
            self.lbl_printer_paper_hint.configure(
                text=f"ℹ Struk Roll dipilih pada {actual} (bukan thermal)",
                fg=TEXT_AMBER_LIGHT
            )
        elif kind == "label" and is_label_p:
            self.lbl_printer_paper_hint.configure(
                text=f"Sesuai: {actual} (Printer Label Stiker)",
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
                f"Printer '{prn}' adalah printer kasir thermal roll (80/58 mm) dan tidak bisa memuat kertas A4.\n\n"
                f"Ubah format kertas ke ' Struk Kasir Thermal Roll (58/80 mm)'?",
                parent=self
            ):
                self.cb_paper_format.set("Struk Kasir Thermal Roll (58/80 mm)")
                self._on_paper_format_changed()
        elif is_label_p and kind != "label":
            if messagebox.askyesno(
                "Sesuaikan Format Kertas",
                f"Printer '{prn}' terdeteksi sebagai printer label/stiker thermal (TSPL).\n\n"
                f"Ubah format kertas ke ' Stiker Label Thermal 50x30 mm (1 Kolom)'?",
                parent=self
            ):
                self.cb_paper_format.set("Stiker Label Thermal 50x30 mm (1 Kolom)")
                self._on_paper_format_changed()
        elif not is_thermal_p and not is_label_p and kind == "roll":
            if messagebox.askyesno(
                "Sesuaikan Format Kertas",
                f"Printer '{prn}' terdeteksi sebagai printer standar/kantor (bukan thermal).\n\n"
                f"Ubah format kertas ke ' Handbook Kasir A4 (Grid 4 Kolom)'?",
                parent=self
            ):
                self.cb_paper_format.set("Handbook Kasir A4 (Grid 4 Kolom)")
                self._on_paper_format_changed()

        self._update_printer_paper_hint()

    def _on_paper_format_changed(self, event=None):
        self.mode = self.cb_paper_format.get()
        if "Grid 4 Kolom" in self.mode:
            self.items_per_page, self.num_cols = 24, 4
        elif "Grid 3 Kolom" in self.mode:
            self.items_per_page, self.num_cols = 18, 3
        elif "Tom & Jerry 108" in self.mode:
            self.items_per_page, self.num_cols = 30, 3
        else:
            self.items_per_page, self.num_cols = 10, 1
        self.total_pages = max(1, (len(self.all_expanded_products) + self.items_per_page - 1) // self.items_per_page)
        self.current_page = min(self.current_page, self.total_pages - 1)
        self.lbl_page_info.configure(text=f"Halaman {self.current_page + 1} / {self.total_pages}")
        self._update_printer_paper_hint()
        self._render_current_page()

    def _open_pdf_preview(self):
        kind = self._paper_kind()
        if kind != "a4":
            messagebox.showinfo("Info", "Preview PDF tersedia untuk kertas A4 (printer inkjet/kantor).", parent=self)
            return
        try:
            pages = generate_barcode_pdf_pages(
                self.all_expanded_products,
                show_price=self.show_price,
                show_store=self.show_store,
                num_cols=self.num_cols
            )
            os.makedirs("receipts", exist_ok=True)
            now_str = datetime.now().strftime("%Y%m%d_%H%M%S")
            pdf_path = os.path.abspath(f"receipts/barcode_handbook_{now_str}.pdf")
            pages[0].save(pdf_path, "PDF", resolution=200, save_all=True, append_images=pages[1:])
            if sys.platform == "win32":
                os.startfile(pdf_path)
            else:
                import webbrowser
                webbrowser.open(f"file:///{pdf_path}")
            messagebox.showinfo("Preview PDF", f"PDF handbook barcode dibuka:\n{pdf_path}", parent=self)
        except Exception as e:
            messagebox.showerror("Gagal Membuat PDF", f"Preview PDF tidak dapat dibuat:\n\n{e}", parent=self)

    def _execute_print(self):
        prn = self.cb_printer.get()
        format_name = self.cb_paper_format.get()
        kind = self._paper_kind(format_name)
        actual = self._resolve_printer()
        is_thermal_p = is_thermal_printer(actual)

        # Validasi kesesuaian kertas & printer (sama seperti halaman cetak price tag)
        if kind == "a4" and is_thermal_p:
            msg = (
                f"PERINGATAN KETIDAKSESUAIAN KERTAS & PRINTER!\n\n"
                f"• Format Kertas Dipilih : {format_name}\n"
                f"• Printer Tujuan        : {actual} (terdeteksi PRINTER KASIR THERMAL ROLL)\n\n"
                f"Printer thermal kasir hanya memakai kertas roll, TIDAK BISA mencetak lembaran A4.\n\n"
                f"Ubah otomatis ke ' Struk Kasir Thermal Roll (58/80 mm)'?"
            )
            resp = messagebox.askyesnocancel("Periksa Printer & Format Kertas", msg, icon="warning", parent=self)
            if resp is True:
                self.cb_paper_format.set("Struk Kasir Thermal Roll (58/80 mm)")
                self._on_paper_format_changed()
            else:
                return
        elif kind == "roll" and not is_thermal_p and actual not in ("", "Default"):
            msg = (
                f"ℹ KONFIRMASI PRINTER TUJUAN:\n\n"
                f"• Format Kertas Dipilih : {format_name}\n"
                f"• Printer Tujuan        : {actual} (Bukan Printer Thermal Roll)\n\n"
                f"Format Struk Roll dipilih pada printer standar/kantor. Lanjutkan mencetak?"
            )
            if not messagebox.askyesno("Konfirmasi Printer", msg, icon="question", parent=self):
                return

        try:
            success, msg = print_barcode_labels_to_printer(
                expanded_products=self.all_expanded_products,
                printer_name=actual or prn,
                mode=format_name,
                show_price=self.show_price,
                show_store=self.show_store
            )
            if success:
                messagebox.showinfo(
                    "Cetak Barcode",
                    f"{msg}\n\n"
                    f"• Printer: {actual or prn}\n"
                    f"• Mode: {format_name}\n\n"
                    f"Silakan periksa printer fisik Anda.",
                    parent=self
                )
            else:
                messagebox.showerror("Gagal Mencetak", msg, parent=self)
        except Exception as e:
            messagebox.showerror("Gagal Mencetak", f"Pencetakan tidak berhasil:\n\n{e}", parent=self)
