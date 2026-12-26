from concurrent.futures import ThreadPoolExecutor
import os
import tkinter as tk
from tkinter import ttk, messagebox, filedialog, simpledialog
import customtkinter as ctk
import csv

from desktop.export_helper import has_openpyxl, load_openpyxl
HAS_OPENPYXL = has_openpyxl()
from desktop.styles import (
    BG_ERROR,
    BG_INPUT_FIELD,
    BG_INPUT_MUTED,
    BG_MAIN,
    BG_MODAL_CANVAS,
    BG_MODAL_CARD,
    BG_SUCCESS,
    BG_SURFACE_CARD,
    BG_TEAL_TINT,
    BG_WARNING_LIGHT,
    BORDER_CONTROL,
    BORDER_DEFAULT,
    BORDER_FOCUS,
    COLOR_CYAN,
    COLOR_GREEN,
    COLOR_PRIMARY,
    COLOR_RED,
    COLOR_WARNING,
    COLOR_YELLOW,
    TEXT_MUTED,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
    attach_focus_lifecycle,
    set_entry_state,
    format_rupiah,
    is_widget_alive,
    get_zebra_tag,
    scale_dpi,
    setup_treeview_zebra_striping,
    TEXT_ERROR,
)
from desktop.spacing import SP_0, SP_2, SP_4, SP_6, SP_8, SP_16
from desktop.design_system import (
    FONT_BODY,
    FONT_EMPHASIS,
    FONT_LABEL,
    FONT_MICRO,
    FONT_SUB_SECTION,
    build_page_container,
    build_toolbar,
    build_tree_card,
    ds_search_entry,
    ds_filter_label,
    ds_filter_combobox,
    ds_filter_button,
)
from desktop.api_client import api_client, run_in_background
from desktop.logger import get_logger
from desktop.config import client_config

logger = get_logger("tokoku.gui.master_product")
from desktop.export_helper import export_records_to_csv, sanitize_excel_row
from desktop.views.button_helper import (
    create_btn_primary, create_btn_danger,
    create_btn_secondary, create_btn_outline,
    create_btn_save, create_btn_add,
    create_btn_refresh, create_btn_export
)
from desktop.views.pagination_helper import TablePaginator
from desktop.views.modal_helper import StandardModal, show_error
from desktop.locale_id import parse_rupiah_input, parse_qty_input
from desktop.views.searchable_select import SearchableSelect
from desktop.views.view_mixins import SearchDebounceMixin


def _fmt_price_input(val):
    """Format nominal harga/HPP untuk Entry form tanpa memangkas desimal."""
    num = float(val or 0)
    if num <= 0:
        return "0"
    if num.is_integer():
        return f"{int(num):,}".replace(",", ".")
    return f"{num:,.2f}".replace(",", "_").replace(".", ",").replace("_", ".").rstrip("0").rstrip(",")


class MasterProductView(SearchDebounceMixin, tk.Frame):
    def __init__(self, parent, main_app):
        super().__init__(parent, bg=BG_MAIN)
        self.main_app = main_app
        self.products = []
        self.categories = []
        self.racks = []
        self.units = []
        self.suppliers = []
        self._meta_loaded = False
        self.ppn_rate = float(os.getenv("PPN_RATE", "12.0") or 12.0)
        self.price_includes_tax = os.getenv("PRICE_INCLUDES_TAX", "false").lower() in ("true", "1", "yes")

        self.sort_col = "name"
        self.sort_reverse = False
        self.cols_title = {
            "no": "No.",
            "sku": "PRDCD",
            "barcode": "Barcode",
            "name": "Nama Produk",
            "category": "Kategori",
            "rack": "Lokasi Rak",
            "supplier": "Supplier",
            "unit": "Satuan",
            "buy_price": "Harga Beli",
            "sell_price": "Harga Jual" if self.price_includes_tax else "DPP (Harga Dasar)",
            "margin": "Margin (Profit)",
            "ppn": "PPN",
            "stock": "Stok Fisik",
            "min_stock": "Batas Min",
            "max_stock": "Batas Maks"
        }

        self._build_ui()

    def _can_manage_products(self):
        return not hasattr(self.main_app, "has_permission") or self.main_app.has_permission(["master_products"])

    def _build_ui(self):
        container = build_page_container(self)

        # Single Unified Control Toolbar Card
        unified_card, u_inner = build_toolbar(container)

        # Row 1: Title & Action CRUD Buttons
        r1 = tk.Frame(u_inner, bg=BG_SURFACE_CARD)
        r1.pack(fill="x", pady=(0, 4))

        tk.Label(r1, text="Master Data Produk & Satuan", font=FONT_SUB_SECTION, fg=TEXT_PRIMARY, bg=BG_SURFACE_CARD).pack(side="left", padx=(0, 8))

        btn_refresh = create_btn_refresh(r1, command=lambda: self.load_data(reload_metadata=True))
        btn_refresh.pack(side="right", padx=(0, 0))

        self.btn_import = create_btn_secondary(r1, text="Import", command=self.open_import_dialog)
        self.btn_import.pack(side="right", padx=0)
        if not self._can_manage_products():
            self.btn_import.configure(state="disabled")

        self.btn_export = create_btn_export(r1, command=self.export_products)
        self.btn_export.pack(side="right", padx=0)

        self.btn_del = create_btn_danger(r1, text="Hapus", command=self._delete_selected_product)
        self.btn_del.pack(side="right", padx=0)
        self.btn_del.configure(state="disabled")

        self.btn_edit = create_btn_secondary(r1, text="Edit", command=self.open_edit_product_dialog)
        self.btn_edit.pack(side="right", padx=0)
        self.btn_edit.configure(state="disabled")

        self.btn_add = create_btn_add(r1, text="Tambah Produk", command=self.open_add_product_dialog)
        self.btn_add.pack(side="right", padx=0)
        if not self._can_manage_products():
            self.btn_add.configure(state="disabled")

        # Row 2: Search, Category Filter, Rack Filter, Supplier Filter, Unit Filter, Reset, and Live Count
        r2 = tk.Frame(u_inner, bg=BG_SURFACE_CARD)
        r2.pack(fill="x")

        ds_filter_label(r2, text="Cari:").pack(side="left", padx=(0, 4))
        self.ent_search = ds_search_entry(
            r2, placeholder="Barcode/Nama/SKU...", width=150,
            on_change=lambda e: self._schedule_search_refresh()
        )
        self.ent_search.pack(side="left", padx=(0, 4))

        ds_filter_label(r2, text="Kategori:").pack(side="left", padx=(SP_0, SP_4))
        self.cb_filter_category = ds_filter_combobox(
            r2, width=13,
            on_select=lambda: self.load_data()
        )
        self.cb_filter_category.pack(side="left", padx=(0, 4))
        self.cb_filter_category.set("Semua Kategori")

        ds_filter_label(r2, text="Rak:").pack(side="left", padx=(SP_0, SP_4))
        self.cb_filter_rack = ds_filter_combobox(
            r2, width=13,
            on_select=lambda: self.load_data()
        )
        self.cb_filter_rack.pack(side="left", padx=(0, 4))
        self.cb_filter_rack.set("Semua Rak")

        ds_filter_label(r2, text="Supplier:").pack(side="left", padx=(SP_0, SP_4))
        self.cb_filter_supplier = ds_filter_combobox(
            r2, width=13,
            on_select=lambda: self.load_data()
        )
        self.cb_filter_supplier.pack(side="left", padx=(0, 4))
        self.cb_filter_supplier.set("Semua Supplier")

        ds_filter_label(r2, text="Satuan:").pack(side="left", padx=(SP_0, SP_4))
        self.cb_filter_unit = ds_filter_combobox(
            r2, width=10,
            on_select=lambda: self.load_data()
        )
        self.cb_filter_unit.pack(side="left", padx=(0, 4))
        self.cb_filter_unit.set("Semua Satuan")

        btn_reset_filter = ds_filter_button(r2, text="↺ Reset", command=self._reset_filters)
        btn_reset_filter.pack(side="left", padx=(0, 4))

        self.lbl_sort_info = tk.Label(
            r2, text="Urutan: Nama (A-Z)", font=FONT_MICRO, fg=TEXT_MUTED, bg=BG_SURFACE_CARD
        )
        self.lbl_sort_info.pack(side="left")

        self.lbl_filter_count = tk.Label(
            r2, text="0 produk", font=FONT_LABEL, fg=COLOR_CYAN, bg=BG_SURFACE_CARD
        )
        self.lbl_filter_count.pack(side="right", padx=0)

        # Treeview Card
        tree_card, tree_box = build_tree_card(container)

        # Pagination Bar
        self.paginator = TablePaginator(tree_card, lambda: self.load_data(reset_page=False), page_size=25, bg=BG_SURFACE_CARD, fg=TEXT_PRIMARY)
        self.paginator.pack(fill="x", side="bottom", padx=12, pady=(0, 4), before=tree_box)

        cols = ("no", "sku", "barcode", "name", "category", "rack", "supplier", "unit", "buy_price", "sell_price", "margin", "ppn", "stock", "min_stock", "max_stock")
        self.tree = ttk.Treeview(tree_box, columns=cols, show="headings", selectmode="browse", height=10)

        self._update_tree_headings()

        self.tree.column("no", width=35, anchor="center")
        self.tree.column("sku", width=75, anchor="w")
        self.tree.column("barcode", width=105, anchor="w")
        self.tree.column("name", width=175, anchor="w")
        self.tree.column("category", width=95, anchor="w")
        self.tree.column("rack", width=110, anchor="w")
        self.tree.column("supplier", width=105, anchor="w")
        self.tree.column("unit", width=50, anchor="center")
        self.tree.column("buy_price", width=85, anchor="e")
        self.tree.column("sell_price", width=125, anchor="e")
        self.tree.column("margin", width=115, anchor="center")
        self.tree.column("ppn", width=60, anchor="center")
        self.tree.column("stock", width=85, anchor="e")
        self.tree.column("min_stock", width=70, anchor="e")
        self.tree.column("max_stock", width=70, anchor="e")

        # Treeview row tag colors for margin (produk untung memakai TEXT_PRIMARY agar kontras & terbaca jelas di background zebra)
        self.tree.tag_configure("margin_minus", foreground=COLOR_RED)
        self.tree.tag_configure("margin_bep", foreground=COLOR_WARNING)
        self.tree.tag_configure("margin_plus", foreground=TEXT_PRIMARY)

        scroll_y = ttk.Scrollbar(tree_box, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll_y.set)
        scroll_x = ttk.Scrollbar(tree_box, orient="horizontal", command=self.tree.xview)
        self.tree.configure(xscrollcommand=scroll_x.set)
        setup_treeview_zebra_striping(self.tree)

        scroll_y.pack(side="right", fill="y")
        scroll_x.pack(side="bottom", fill="x")
        self.tree.pack(side="left", fill="both", expand=True)
        self.tree.bind("<<TreeviewSelect>>", self._on_tree_selection_changed)
        self.tree.bind("<Double-1>", self._on_tree_double_click)

    def _on_tree_double_click(self, event=None):
        if event and hasattr(self.tree, "identify_region"):
            region = self.tree.identify_region(event.x, event.y)
            if region not in ("tree", "cell"):
                return
        if self.tree.selection() and self._can_manage_products():
            self.open_edit_product_dialog()

    def _on_tree_selection_changed(self, event=None):
        has_sel = bool(self.tree.selection())
        st = "normal" if (has_sel and self._can_manage_products()) else "disabled"
        if hasattr(self, "btn_edit"):
            self.btn_edit.configure(state=st)
        if hasattr(self, "btn_del"):
            self.btn_del.configure(state=st)

    def _update_tree_headings(self):
        for col, base_title in self.cols_title.items():
            if col == self.sort_col:
                arrow = " ▼" if self.sort_reverse else " ▲"
                title = f"{base_title}{arrow}"
            else:
                title = base_title
            self.tree.heading(col, text=title, command=lambda c=col: self._on_sort_column(c))

    def _on_sort_column(self, col):
        if self.sort_col == col:
            self.sort_reverse = not self.sort_reverse
        else:
            self.sort_col = col
            self.sort_reverse = False
        self._update_tree_headings()
        self._render_table()

    def _reset_filters(self):
        self.ent_search.delete(0, "end")
        self.cb_filter_category.set("Semua Kategori")
        self.cb_filter_rack.set("Semua Rak")
        self.cb_filter_supplier.set("Semua Supplier")
        self.cb_filter_unit.set("Semua Satuan")
        self.sort_col = "name"
        self.sort_reverse = False
        self._update_tree_headings()
        self.load_data()

    def _schedule_search_refresh(self):
        self._debounce_search(self.load_data, delay_ms=350, job_attr="_search_after_id")

    def _resolve_category_id(self):
        sel = self.cb_filter_category.get()
        if not sel or sel == "Semua Kategori":
            return None
        for c in self.categories:
            if isinstance(c, dict) and c.get("name") == sel:
                return c.get("id")
        return None

    def _resolve_rack_id(self):
        sel = self.cb_filter_rack.get()
        if not sel or sel == "Semua Rak":
            return None
        code = sel.split(" (")[0].strip()
        for r in self.racks:
            if isinstance(r, dict) and r.get("code") == code:
                return r.get("id")
        return None

    def _resolve_supplier_id(self):
        sel = self.cb_filter_supplier.get()
        if not sel or sel == "Semua Supplier":
            return None
        for s in self.suppliers:
            if isinstance(s, dict) and s.get("name") == sel:
                return s.get("id")
        return None

    def _resolve_unit_id(self):
        sel = self.cb_filter_unit.get()
        if not sel or sel == "Semua Satuan":
            return None
        for u in self.units:
            if isinstance(u, dict) and u.get("code") == sel:
                return u.get("id")
        return None

    def load_data(self, reset_page=True, reload_metadata=False):
        store_id = client_config.get("store_id", 1)
        # Snapshot filter & pagination on main thread so _fetch never touches Tk from worker thread
        if reset_page:
            self.paginator.current_page = 1
        self._load_seq = getattr(self, "_load_seq", 0) + 1
        req_seq = self._load_seq
        page = self.paginator.current_page
        limit = None if self.paginator.current_page_size_str == "Semua" else self.paginator.page_size
        q = self.ent_search.get().strip() or None
        cat_id = self._resolve_category_id()
        rack_id = self._resolve_rack_id()
        supp_id = self._resolve_supplier_id()
        unit_id = self._resolve_unit_id()
        need_meta = reload_metadata or not getattr(self, "_meta_loaded", False)

        def _fetch():
            meta_errors = []

            def _load_meta(label, fn):
                try:
                    res = fn()
                    return {} if (res is None and label == "PPN") else ([] if res is None else res)
                except Exception as exc:
                    logger.warning(f"Gagal memuat metadata {label} produk: {exc}")
                    meta_errors.append(label)
                    return None

            def _get_prods():
                return api_client.get_products(
                    store_id=store_id,
                    query=q,
                    category_id=cat_id,
                    rack_id=rack_id,
                    supplier_id=supp_id,
                    unit_id=unit_id,
                    page=page,
                    limit=limit,
                    include_forecasting=True,
                )

            with ThreadPoolExecutor(max_workers=4) as pool:
                f_prods = pool.submit(_get_prods)
                f_ppn = pool.submit(_load_meta, "PPN", api_client.get_ppn_config)
                if need_meta:
                    f_cats = pool.submit(_load_meta, "kategori", api_client.get_categories)
                    f_supps = pool.submit(_load_meta, "supplier", api_client.get_suppliers)
                    f_racks = pool.submit(_load_meta, "rak", lambda: api_client.get_racks(store_id=store_id))
                    f_units = pool.submit(_load_meta, "satuan", lambda: api_client.get_units(is_active=True))
                prods = f_prods.result()
                ppn_cfg = f_ppn.result()
                cats = f_cats.result() if need_meta else None
                supps = f_supps.result() if need_meta else None
                racks = f_racks.result() if need_meta else None
                units = f_units.result() if need_meta else None

            return {
                "prods": prods,
                "categories": cats,
                "suppliers": supps,
                "racks": racks,
                "units": units,
                "ppn_cfg": ppn_cfg,
                "meta_errors": meta_errors,
            }

        def _update_ui(payload):
            if not is_widget_alive(self) or getattr(self, "_load_seq", 0) != req_seq:
                return
            if isinstance(payload, dict) and "prods" in payload:
                prods = payload["prods"]
                if payload["categories"] is not None:
                    self.categories = payload["categories"]
                if payload["suppliers"] is not None:
                    self.suppliers = payload["suppliers"]
                if payload["racks"] is not None:
                    self.racks = payload["racks"]
                if payload["units"] is not None:
                    self.units = payload["units"]
                if any(payload.get(k) is not None for k in ("categories", "suppliers", "racks", "units")):
                    self._meta_loaded = True
                ppn_cfg = payload.get("ppn_cfg") or {}
                if "ppn_rate" in ppn_cfg:
                    self.ppn_rate = float(ppn_cfg.get("ppn_rate") or 0.0)
                if "price_includes_tax" in ppn_cfg:
                    self.price_includes_tax = bool(ppn_cfg.get("price_includes_tax", False))
                    self.cols_title["sell_price"] = "Harga Jual" if self.price_includes_tax else "DPP (Harga Dasar)"
                    self._update_tree_headings()
                self._last_meta_errors = payload.get("meta_errors") or []
            else:
                self._last_meta_errors = []
                prods = payload

            if not prods and prods != []:
                return

            if isinstance(prods, dict) and "items" in prods:
                items = prods.get("items", [])
                total_count = prods.get("total_count", len(items))
            else:
                items = prods if isinstance(prods, list) else []
                total_count = len(items)
            self.products = items
            self.paginator.update_pagination(total_count)

            if not isinstance(payload, dict) or payload.get("categories") is not None:
                cat_names = sorted(list(set([c.get("name") for c in self.categories if isinstance(c, dict) and c.get("name")])))
                self.cb_filter_category["values"] = ["Semua Kategori"] + cat_names
                if not self.cb_filter_category.get():
                    self.cb_filter_category.set("Semua Kategori")

            if not isinstance(payload, dict) or payload.get("racks") is not None:
                rack_items = []
                for r in self.racks:
                    if isinstance(r, dict):
                        rack_items.append(f"{r.get('code', '')} ({r.get('name', '')})")
                self.cb_filter_rack["values"] = ["Semua Rak"] + sorted(rack_items)
                if not self.cb_filter_rack.get():
                    self.cb_filter_rack.set("Semua Rak")

            if not isinstance(payload, dict) or payload.get("suppliers") is not None:
                supp_names = sorted(list(set([s.get("name") for s in self.suppliers if isinstance(s, dict) and s.get("name")])))
                self.cb_filter_supplier["values"] = ["Semua Supplier"] + supp_names
                if not self.cb_filter_supplier.get():
                    self.cb_filter_supplier.set("Semua Supplier")

            if not isinstance(payload, dict) or payload.get("units") is not None:
                unit_set = set()
                for u in self.units:
                    if isinstance(u, dict):
                        if u.get("code"): unit_set.add(u["code"])
                    elif isinstance(u, str):
                        unit_set.add(u)
                for p in self.products:
                    if p.get("unit"):
                        unit_set.add(str(p["unit"]).strip())
                self.cb_filter_unit["values"] = ["Semua Satuan"] + sorted(list(unit_set))
                if not self.cb_filter_unit.get():
                    self.cb_filter_unit.set("Semua Satuan")

            self._render_table()

        def _on_error(err):
            if not is_widget_alive(self) or getattr(self, "_load_seq", 0) != req_seq:
                return
            messagebox.showerror("Gagal Memuat Produk", f"Gagal memuat master produk:\n{err}", parent=self)

        run_in_background(_fetch, on_done=_update_ui, on_error=_on_error, root=self)

    def _render_table(self):
        q = self.ent_search.get().strip().lower()
        cat_filter = self.cb_filter_category.get()
        rack_filter = self.cb_filter_rack.get()
        supp_filter = self.cb_filter_supplier.get()
        unit_filter = self.cb_filter_unit.get()

        self.tree.delete(*self.tree.get_children())

        filtered = list(self.products)

        # 6. Sorting
        def _sort_key(item):
            if self.sort_col == "no":
                return item.get("id", 0) or 0
            elif self.sort_col in ("buy_price", "sell_price"):
                return float(item.get(self.sort_col, 0) or 0)
            elif self.sort_col == "margin":
                buy_p = float(item.get("buy_price", 0) or 0)
                sell_p = float(item.get("sell_price", 0) or 0)
                return sell_p - buy_p
            elif self.sort_col == "stock":
                return float(item.get("total_stock", 0) or 0)
            elif self.sort_col == "min_stock":
                return float(item.get("min_warehouse_stock", item.get("min_stock", 0)) or 0)
            elif self.sort_col == "max_stock":
                return float(item.get("max_warehouse_stock", item.get("max_stock", 100)) or 0)
            elif self.sort_col == "category":
                return str(item.get("category_name", "")).lower()
            elif self.sort_col == "rack":
                return str(item.get("rack_code") or item.get("rack_name", "")).lower()
            elif self.sort_col == "supplier":
                return str(item.get("supplier_name", "")).lower()
            elif self.sort_col == "name":
                return str(item.get("name", "")).lower()
            elif self.sort_col == "sku":
                return str(item.get("code") or item.get("sku", "")).lower()
            elif self.sort_col == "barcode":
                return str(item.get("barcode", "")).lower()
            elif self.sort_col == "unit":
                return str(item.get("unit", "")).lower()
            elif self.sort_col == "ppn":
                return bool(item.get("is_taxable", True))
            return str(item.get(self.sort_col, "")).lower()

        filtered.sort(key=_sort_key, reverse=self.sort_reverse)

        # Update UI sort and count indicators
        sort_dir = "Z-A (Menurun)" if self.sort_reverse else "A-Z (Menaik)"
        col_name = self.cols_title.get(self.sort_col, self.sort_col)
        self.lbl_sort_info.configure(text=f"Diurutkan: {col_name} ({sort_dir}) [Klik judul kolom tabel untuk mengubah]")
        self.lbl_filter_count.configure(text=f"Menampilkan {len(filtered)} dari {self.paginator.total_items} produk")

        page_items = filtered
        start_idx = (self.paginator.current_page - 1) * self.paginator.page_size

        for idx, p in enumerate(page_items):
            min_stk = p.get("min_warehouse_stock", p.get("min_stock", 10))
            max_stk = p.get("max_warehouse_stock", p.get("max_stock", 100))
            buy_p = float(p.get("buy_price", 0) or 0)
            sell_p = float(p.get("sell_price", 0) or 0)
            margin_amt = float(p.get("margin_amount", sell_p - buy_p))
            margin_pct = float(p.get("margin_percentage", ((sell_p - buy_p) / buy_p * 100.0) if buy_p > 0 else 0.0))
            p_code_display = str(p.get("code") or p.get("sku") or f"{p['id']:08d}")

            rack_str = "-"
            if p.get("rack_code"):
                rack_str = f"{p['rack_code']} ({p.get('rack_name') or ''})"
            elif p.get("rack_name"):
                rack_str = str(p["rack_name"])

            if sell_p < buy_p:
                margin_str = f"{margin_pct:+.1f}% ({format_rupiah(margin_amt)})"
                tag = "margin_minus"
            elif sell_p == buy_p:
                margin_str = "0.0% (Impas)"
                tag = "margin_bep"
            else:
                margin_str = f"+{margin_pct:.1f}% ({format_rupiah(margin_amt)})"
                tag = "margin_plus"

            ppn_str = "Ya" if p.get("is_taxable", True) else "— Tidak"
            tot_stk = float(p.get("total_stock", 0) or 0)
            stock_str = f"{tot_stk:g} {p.get('unit', 'PCS')}"

            self.tree.insert("", "end", iid=str(p["id"]), values=(
                start_idx + idx + 1,
                p_code_display,
                p["barcode"],
                p["name"],
                p.get("category_name", "-"),
                rack_str,
                p.get("supplier_name", "-"),
                p.get("unit", "PCS"),
                format_rupiah(buy_p),
                format_rupiah(sell_p),
                margin_str,
                ppn_str,
                stock_str,
                f"{min_stk} {p.get('unit', 'PCS')}",
                f"{max_stk} {p.get('unit', 'PCS')}"
            ), tags=(get_zebra_tag(idx), tag))
        self._on_tree_selection_changed()

    def _ensure_metadata(self, callback):
        """Memastikan categories, racks, dan units telah dimuat secara asinkron sebelum membuka dialog."""
        needs_cat = not self.categories
        needs_racks = not self.racks
        needs_units = not self.units or not (isinstance(self.units, list) and self.units and isinstance(self.units[0], dict))

        if not (needs_cat or needs_racks or needs_units):
            callback()
            return

        store_id = client_config.get("store_id", 1)

        def _task():
            cat = self.categories if not needs_cat else (api_client.get_categories() or [])
            racks = self.racks if not needs_racks else (api_client.get_racks(store_id=store_id) or [])
            units = self.units if not needs_units else (api_client.get_units(is_active=True) or [])
            try:
                ppn_cfg = api_client.get_ppn_config() or {}
                ppn_r = float(ppn_cfg.get("ppn_rate", getattr(self, "ppn_rate", 12.0)) or 12.0)
            except Exception:
                ppn_r = float(getattr(self, "ppn_rate", 12.0) or 12.0)
            return cat, racks, units, ppn_r

        def _on_done(result):
            if not self.winfo_exists():
                return
            self.categories, self.racks, self.units, self.ppn_rate = result
            callback()

        def _on_err(err):
            if not self.winfo_exists():
                return
            if needs_cat and not self.categories:
                self.categories = []
            if needs_racks and not self.racks:
                self.racks = []
            if needs_units and not self.units:
                self.units = []
            callback()

        run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)

    def open_add_product_dialog(self):
        def _on_meta():
            def _fetch_code():
                code = ""
                try:
                    code = api_client.get_next_product_code()
                except Exception as exc:
                    logger.warning(f"Gagal mengambil kode produk berikutnya dari server, memakai fallback lokal: {exc}")
                if not code:
                    max_c = 0
                    for p in self.products:
                        c_str = str(p.get("code") or p.get("sku") or "").strip()
                        if c_str.isdigit() and len(c_str) <= 8:
                            val = int(c_str)
                            if val < 90000000 and val > max_c:
                                max_c = val
                    code = f"{max_c + 1:08d}"
                return code

            def _on_code_ready(next_code):
                self._next_product_code = next_code
                self._open_add_product_dialog_ui()

            run_in_background(_fetch_code, on_done=_on_code_ready, on_error=lambda e: self._open_add_product_dialog_ui(), root=self)

        self._ensure_metadata(_on_meta)

    def _default_taxable_for_category(self, cb_cat) -> bool:
        """
         PPN-001: Ambil default_is_taxable dari kategori yang sedang terpilih
        pada combobox, agar form produk baru langsung mewarisi kebijakan PPN
        kategorinya (dan tetap bisa ditimpa manual oleh operator).
        """
        try:
            sel = cb_cat.get()
            if sel:
                cid = int(str(sel).split()[0])
                for c in self.categories:
                    if isinstance(c, dict) and c.get("id") == cid:
                        return bool(c.get("default_is_taxable", True))
        except Exception:
            pass
        return True

    def _open_add_product_dialog_ui(self):
        if not self.winfo_exists():
            return

        """Modern StandardModal: Dialog Tambah Master Produk & Stok Awal."""
        dlg = StandardModal(
            self,
            title="Tambah Master Data Produk",
            width=980,
            height=760,
            icon_symbol="",
            resizable=True
        )

        btn_save = create_btn_save(dlg.bottom_bar, text="Simpan Produk", size="sm")
        btn_save.pack(side="right", padx=(0, 8))

        card = tk.Frame(dlg.card_container, bg=BG_MODAL_CARD, padx=SP_16, pady=12)
        card.pack(fill="both", expand=True)

        card.columnconfigure(0, weight=0, minsize=148)
        card.columnconfigure(1, weight=1, uniform="form_val")
        card.columnconfigure(2, weight=0, minsize=165)
        card.columnconfigure(3, weight=1, uniform="form_val")

        # Row 0: Kode Produk (8 Digit) & Barcode
        tk.Label(card, text="Kode Produk (8 Digit)", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, anchor="w").grid(row=0, column=0, sticky="w", pady=4)
        ent_sku = tk.Entry(card, font=FONT_BODY, bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="flat", bd=0, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_CONTROL)
        init_sku = getattr(self, "_next_product_code", "") or "00000001"
        ent_sku.insert(0, str(init_sku))
        ent_sku.grid(row=0, column=1, sticky="ew", padx=(SP_0, SP_16), pady=4, ipady=3)
        attach_focus_lifecycle(ent_sku)

        tk.Label(card, text="Barcode *", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, anchor="w").grid(row=0, column=2, sticky="w", pady=4)
        ent_bc = tk.Entry(card, font=FONT_BODY, bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="flat", bd=0, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_CONTROL)
        ent_bc.grid(row=0, column=3, sticky="ew", pady=4, ipady=3)
        attach_focus_lifecycle(ent_bc)

        # Row 1: Nama Produk (Spans across)
        tk.Label(card, text="Nama Produk *", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, anchor="w").grid(row=1, column=0, sticky="w", pady=4)
        ent_name = tk.Entry(card, font=FONT_BODY, bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="flat", bd=0, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_CONTROL)
        ent_name.grid(row=1, column=1, columnspan=3, sticky="ew", pady=4, ipady=3)
        attach_focus_lifecycle(ent_name)

        # Row 2: Kategori & Satuan
        tk.Label(card, text="Kategori Produk *", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, anchor="w").grid(row=2, column=0, sticky="w", pady=4)
        cat_vals = [f"{c['id']} - {c['name']}" for c in self.categories]
        cb_cat = ttk.Combobox(card, values=cat_vals, state="readonly")
        if cat_vals: cb_cat.current(0)
        cb_cat.grid(row=2, column=1, sticky="ew", padx=(SP_0, SP_16), pady=4, ipady=3)

        tk.Label(card, text="Satuan Produk *", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, anchor="w").grid(row=2, column=2, sticky="w", pady=4)
        unit_vals = []
        if self.units:
            for u in self.units:
                if isinstance(u, dict):
                    unit_vals.append(f"{u.get('code', '')} - {u.get('name', '')}")
                else:
                    unit_vals.append(str(u))
        if not unit_vals:
            unit_vals = ["PCS", "BKS", "BTL", "KG", "PACK"]

        cb_unit = ttk.Combobox(card, values=unit_vals, state="readonly")
        if unit_vals: cb_unit.current(0)
        cb_unit.grid(row=2, column=3, sticky="ew", pady=4, ipady=3)

        # Row 3: Supplier Utama / Pemasok
        tk.Label(card, text="Supplier Utama", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, anchor="w").grid(row=3, column=0, sticky="w", pady=4)
        active_supps = [s for s in self.suppliers if isinstance(s, dict)]
        cb_supp = SearchableSelect(
            card,
            items=active_supps,
            search_keys=["code", "name"],
            display_fn=lambda s: f"{s['id']} - {s.get('code', '')} {s['name']}".strip() if isinstance(s, dict) and s.get("code") else (f"{s['id']} - {s['name']}" if isinstance(s, dict) else str(s)),
            value_fn=lambda s: s.get("id") if isinstance(s, dict) else s,
            placeholder="-- Tidak Ditentukan (None) --",
            allow_empty=True,
            debounce_ms=200,
            width=30
        )
        cb_supp.grid(row=3, column=1, columnspan=3, sticky="ew", pady=4)

        # Row 4: Harga Beli & Harga Jual
        tk.Label(card, text="Harga Beli (HPP/Modal)", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, anchor="w").grid(row=4, column=0, sticky="w", pady=4)
        ent_buy = tk.Entry(card, font=FONT_BODY, bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="flat", bd=0, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_CONTROL)
        ent_buy.insert(0, "0")
        ent_buy.grid(row=4, column=1, sticky="ew", padx=(SP_0, SP_16), pady=4, ipady=3)
        attach_focus_lifecycle(ent_buy)

        price_inc = bool(getattr(self, "price_includes_tax", True))
        ppn_rate_val = float(getattr(self, "ppn_rate", 12.0) or 12.0)
        rate_str = f"{int(ppn_rate_val)}%" if ppn_rate_val.is_integer() else f"{ppn_rate_val:.1f}%"

        sell_lbl_text = "Harga Jual (Konsumen) *" if price_inc else "DPP (Sebelum PPN) *"
        tk.Label(card, text=sell_lbl_text, font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, anchor="w").grid(row=4, column=2, sticky="w", pady=4)
        ent_sell = tk.Entry(card, font=FONT_EMPHASIS, bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="flat", bd=0, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_CONTROL)
        ent_sell.insert(0, "0")
        ent_sell.grid(row=4, column=3, sticky="ew", pady=4, ipady=3)
        attach_focus_lifecycle(ent_sell)

        def _bind_currency_autoformat(ent):
            def _on_focus_out(e):
                val = ent.get().strip()
                if val:
                    try:
                        num = parse_rupiah_input(val)
                        ent.delete(0, "end")
                        ent.insert(0, _fmt_price_input(num))
                    except Exception:
                        pass
            def _on_focus_in(e):
                val = ent.get().strip()
                if val:
                    try:
                        num = parse_rupiah_input(val)
                        ent.delete(0, "end")
                        ent.insert(0, str(int(num)) if num == int(num) else str(num))
                    except Exception:
                        pass
            ent.bind("<FocusOut>", _on_focus_out, add="+")
            ent.bind("<FocusIn>", _on_focus_in, add="+")

        _bind_currency_autoformat(ent_buy)
        _bind_currency_autoformat(ent_sell)

        # Row 5:  Status PPN & Rincian Dasar Pajak
        tk.Label(card, text="Status PPN", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, anchor="w").grid(row=5, column=0, sticky="w", pady=4)
        f_tax_opt = tk.Frame(card, bg=BG_SURFACE_CARD)
        f_tax_opt.grid(row=5, column=1, sticky="ew", padx=(SP_0, SP_16), pady=4)

        var_is_taxable = tk.BooleanVar(value=self._default_taxable_for_category(cb_cat))
        chk_caption = f"Barang Kena PPN (BKP - Inklusif {rate_str})" if price_inc else f"Barang Kena PPN (BKP - Eksklusif {rate_str})"
        chk_taxable = tk.Checkbutton(
            f_tax_opt, text=chk_caption,
            variable=var_is_taxable, font=FONT_BODY, bg=BG_SURFACE_CARD, fg=TEXT_PRIMARY,
            activebackground=BG_SURFACE_CARD, activeforeground=TEXT_PRIMARY,
            selectcolor=BG_INPUT_FIELD, anchor="w", justify="left",
            wraplength=scale_dpi(220),
        )
        chk_taxable.pack(anchor="w", fill="x")

        rincian_lbl_text = "DPP & Rincian PPN" if price_inc else "Harga Jual (Konsumen)"
        tk.Label(card, text=rincian_lbl_text, font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, anchor="w").grid(row=5, column=2, sticky="w", pady=4)

        f_inc_tax_box = tk.Frame(card, bg=BG_TEAL_TINT, padx=8, pady=6, relief="flat", bd=0, highlightthickness=1, highlightbackground=BORDER_DEFAULT)
        f_inc_tax_box.grid(row=5, column=3, sticky="ew", pady=4)

        f_inc_top = tk.Frame(f_inc_tax_box, bg=BG_TEAL_TINT)
        f_inc_top.pack(fill="x")

        lbl_sell_inc_tax = tk.Label(
            f_inc_top, text="Rp 0", font=FONT_EMPHASIS,
            fg=COLOR_PRIMARY, bg=BG_TEAL_TINT, anchor="w"
        )

        def _calc_helper_price():
            if price_inc:
                val = simpledialog.askstring(
                    "Kalkulator Harga Jual dari Target DPP",
                    "Masukkan Target DPP (Dasar Pengenaan Pajak):\nContoh: 15.000 atau 196429",
                    parent=dlg
                )
                if val:
                    t_dpp = parse_rupiah_input(val)
                    if t_dpp > 0:
                        rate = float(getattr(self, "ppn_rate", 12.0) or 12.0)
                        c_price = round(t_dpp * (1.0 + (rate / 100.0))) if var_is_taxable.get() and rate > 0 else round(t_dpp)
                        ent_sell.delete(0, "end")
                        ent_sell.insert(0, f"{int(c_price):,}".replace(",", "."))
                        _update_margin_indicator()
            else:
                val = simpledialog.askstring(
                    "Kalkulator DPP dari Harga Jual",
                    "Masukkan Target Harga Jual Konsumen (termasuk PPN):\nContoh: 15.000 atau 25000",
                    parent=dlg
                )
                if val:
                    c_price = parse_rupiah_input(val)
                    if c_price > 0:
                        rate = float(getattr(self, "ppn_rate", 12.0) or 12.0)
                        dpp = round(c_price / (1.0 + (rate / 100.0))) if var_is_taxable.get() and rate > 0 else round(c_price)
                        ent_sell.delete(0, "end")
                        ent_sell.insert(0, f"{int(dpp):,}".replace(",", "."))
                        _update_margin_indicator()

        # Pack button BEFORE expanding label so button text is never clipped on narrow widths
        btn_helper_text = "Hitung dari DPP" if price_inc else "Dari Harga Jual"
        btn_from_kasir = create_btn_outline(
            f_inc_top, text=btn_helper_text, size="sm", command=_calc_helper_price
        )
        btn_from_kasir.pack(side="right", padx=(SP_8, SP_0))
        lbl_sell_inc_tax.pack(side="left", fill="x", expand=True)

        lbl_tax_detail = tk.Label(
            f_inc_tax_box, text=f"PPN {rate_str}: Rp 0",
            font=FONT_MICRO, fg=TEXT_SECONDARY, bg=BG_TEAL_TINT, anchor="w",
            justify="left", wraplength=scale_dpi(230),
        )
        lbl_tax_detail.pack(fill="x", pady=(SP_2, 0))

        # Row 6: Live Margin Monitoring & Auto-Calculator Frame
        margin_card = tk.Frame(card, bg=BG_INPUT_MUTED, padx=12, pady=6, relief="flat", bd=0, highlightthickness=1, highlightbackground=BORDER_DEFAULT)
        margin_card.grid(row=6, column=0, columnspan=4, sticky="ew", pady=(4, 4))

        f_calc = tk.Frame(margin_card, bg=BG_INPUT_MUTED)
        f_calc.pack(side="right", padx=(8, 0))

        lbl_margin_badge = tk.Label(
            margin_card, text="Gross Margin: 0,00% (Rp 0) • Net Margin: 0,00% (Rp 0)", font=FONT_LABEL,
            fg=TEXT_PRIMARY, bg=BG_INPUT_MUTED, padx=4, pady=2, anchor="w", justify="left",
            wraplength=scale_dpi(540),
        )
        lbl_margin_badge.pack(side="left", fill="x", expand=True, anchor="w")

        tk.Label(f_calc, text="Target Margin:", font=FONT_LABEL, fg=TEXT_MUTED, bg=BG_INPUT_MUTED).pack(side="left", padx=(SP_0, SP_4))
        ent_target_margin = tk.Entry(f_calc, font=FONT_LABEL, width=4, justify="center", bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="flat", bd=0, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_CONTROL)
        ent_target_margin.insert(0, "25")
        ent_target_margin.pack(side="left", padx=(0, 0), ipady=2)
        attach_focus_lifecycle(ent_target_margin)

        tk.Label(f_calc, text="%", font=FONT_LABEL, fg=TEXT_MUTED, bg=BG_INPUT_MUTED).pack(side="left", padx=(SP_2, SP_6))

        def _apply_target_margin():
            try:
                b = parse_rupiah_input(ent_buy.get())
                t_m = float(ent_target_margin.get().strip() or "0")
                calc_s = round(b * (1.0 + (t_m / 100.0)))
                ent_sell.delete(0, "end")
                ent_sell.insert(0, f"{int(calc_s):,}".replace(",", "."))
                _update_margin_indicator()
            except Exception:
                pass

        btn_apply_margin = create_btn_secondary(
            f_calc, text="Hitung Otomatis", size="sm", command=_apply_target_margin
        )
        btn_apply_margin.pack(side="left")

        def _update_margin_indicator(*args):
            try:
                buy = parse_rupiah_input(ent_buy.get())
                sell = parse_rupiah_input(ent_sell.get())
                diff = sell - buy
                pct = (diff / buy * 100.0) if buy > 0 else 0.0

                rate = float(getattr(self, "ppn_rate", 12.0) or 0.0)
                r_label = f"{int(rate)}%" if rate.is_integer() else f"{rate:.1f}%"
                is_tax = bool(var_is_taxable.get())

                if price_inc:
                    # Mode Ritel Modern: sell adalah Harga Jual Konsumen (Gross)
                    if is_tax and rate > 0:
                        dpp = round(sell / (1.0 + (rate / 100.0)))
                        tax_amt = sell - dpp
                        dpp_diff = dpp - buy
                        dpp_pct = (dpp_diff / buy * 100.0) if buy > 0 else 0.0
                        lbl_sell_inc_tax.configure(text=f"DPP: {format_rupiah(dpp)}")
                        lbl_tax_detail.configure(
                            text=f"PPN {r_label}: {format_rupiah(tax_amt)} (Termasuk di harga jual)"
                        )
                        if diff > 0:
                            s_gross = "+" if pct > 0 else ""
                            s_net = "+" if dpp_pct > 0 else ""
                            if dpp_diff < 0:
                                lbl_margin_badge.configure(
                                    text=f"Gross Margin: {s_gross}{f'{pct:.2f}'.replace('.', ',')}% ({format_rupiah(diff)}) • Net Margin Rugi: {f'{dpp_pct:.2f}'.replace('.', ',')}% ({format_rupiah(dpp_diff)})",
                                    fg=COLOR_WARNING, bg=BG_WARNING_LIGHT
                                )
                            else:
                                lbl_margin_badge.configure(
                                    text=f"Gross Margin: {s_gross}{f'{pct:.2f}'.replace('.', ',')}% ({format_rupiah(diff)}) • Net Margin: {s_net}{f'{dpp_pct:.2f}'.replace('.', ',')}% ({format_rupiah(dpp_diff)})",
                                    fg=COLOR_GREEN, bg=BG_SUCCESS
                                )
                        elif diff == 0:
                            lbl_margin_badge.configure(
                                text="Margin: 0,00% (Impas / BEP - Tanpa Keuntungan)",
                                fg=COLOR_WARNING, bg=BG_WARNING_LIGHT
                            )
                        else:
                            lbl_margin_badge.configure(
                                text=f"PERINGATAN: Margin Minus! ({pct:.2f}%) - Rugi {format_rupiah(abs(diff))} di bawah HPP!",
                                fg=TEXT_ERROR, bg=BG_ERROR
                            )
                    else:
                        lbl_sell_inc_tax.configure(text=f"DPP: {format_rupiah(sell)}")
                        lbl_tax_detail.configure(
                            text="Bebas PPN (Non-BKP) • DPP = Harga Jual"
                        )
                        if diff > 0:
                            lbl_margin_badge.configure(
                                text=f"Margin: +{pct:.2f}% (Profit {format_rupiah(diff)} / item) • Bebas PPN",
                                fg=COLOR_GREEN, bg=BG_SUCCESS
                            )
                        elif diff == 0:
                            lbl_margin_badge.configure(
                                text="Margin: 0.00% (Impas / BEP - Tanpa Keuntungan)",
                                fg=COLOR_WARNING, bg=BG_WARNING_LIGHT
                            )
                        else:
                            lbl_margin_badge.configure(
                                text=f"PERINGATAN: Margin Minus! ({pct:.2f}%) - Rugi {format_rupiah(abs(diff))} di bawah HPP!",
                                fg=TEXT_ERROR, bg=BG_ERROR
                            )
                else:
                    # Mode Eksklusif: sell adalah DPP
                    if is_tax and rate > 0:
                        tax_amt = round(sell * (rate / 100.0))
                        inc_tax = sell + tax_amt
                        lbl_sell_inc_tax.configure(text=format_rupiah(inc_tax))
                        lbl_tax_detail.configure(
                            text=f"PPN {r_label}: +{format_rupiah(tax_amt)} • Konsumen {format_rupiah(inc_tax)}"
                        )
                    else:
                        lbl_sell_inc_tax.configure(text=format_rupiah(sell))
                        lbl_tax_detail.configure(
                            text="Bebas PPN (Non-BKP) • Harga Jual = DPP"
                        )

                    if diff > 0:
                        lbl_margin_badge.configure(
                            text=f"Margin DPP: +{pct:.2f}% (Profit {format_rupiah(diff)} / item)",
                            fg=COLOR_GREEN, bg=BG_SUCCESS
                        )
                    elif diff == 0:
                        lbl_margin_badge.configure(
                            text="Margin: 0.00% (Impas / BEP - Tanpa Keuntungan)",
                            fg=COLOR_WARNING, bg=BG_WARNING_LIGHT
                        )
                    else:
                        lbl_margin_badge.configure(
                            text=f"PERINGATAN: Margin Minus! ({pct:.2f}%) - Rugi {format_rupiah(abs(diff))} di bawah HPP!",
                            fg=TEXT_ERROR, bg=BG_ERROR
                        )
            except Exception:
                lbl_margin_badge.configure(text="Masukkan angka harga beli & harga jual yang valid", fg=TEXT_MUTED, bg=BG_INPUT_MUTED)

        ent_buy.bind("<KeyRelease>", _update_margin_indicator)
        ent_sell.bind("<KeyRelease>", _update_margin_indicator)
        chk_taxable.configure(command=_update_margin_indicator)

        def _sync_taxable_to_category(event=None):
            var_is_taxable.set(self._default_taxable_for_category(cb_cat))
            _update_margin_indicator()

        cb_cat.bind("<<ComboboxSelected>>", _sync_taxable_to_category)

        # Row 7: Batas Min Stok & Batas Maks Stok
        tk.Label(card, text="Batas Min. Stok", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, anchor="w").grid(row=7, column=0, sticky="w", pady=4)
        ent_min_stk = tk.Entry(card, font=FONT_BODY, bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="flat", bd=0, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_CONTROL)
        ent_min_stk.insert(0, "10")
        ent_min_stk.grid(row=7, column=1, sticky="ew", padx=(SP_0, SP_16), pady=4, ipady=3)
        attach_focus_lifecycle(ent_min_stk)

        tk.Label(card, text="Batas Maks. Stok", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, anchor="w").grid(row=7, column=2, sticky="w", pady=4)
        ent_max_stk = tk.Entry(card, font=FONT_BODY, bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="flat", bd=0, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_CONTROL)
        ent_max_stk.insert(0, "100")
        ent_max_stk.grid(row=7, column=3, sticky="ew", pady=4, ipady=3)
        attach_focus_lifecycle(ent_max_stk)

        # Row 8: Kelipatan Order (Fraction) & Min Order Qty (MOQ) Supplier
        tk.Label(card, text="Kelipatan Order", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, anchor="w").grid(row=8, column=0, sticky="w", pady=4)
        ent_fraction = tk.Entry(card, font=FONT_BODY, bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="flat", bd=0, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_CONTROL)
        ent_fraction.insert(0, "1")
        ent_fraction.grid(row=8, column=1, sticky="ew", padx=(SP_0, SP_16), pady=4, ipady=3)
        attach_focus_lifecycle(ent_fraction)

        tk.Label(card, text="Min. Order (MOQ)", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, anchor="w").grid(row=8, column=2, sticky="w", pady=4)
        ent_moq = tk.Entry(card, font=FONT_BODY, bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="flat", bd=0, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_CONTROL)
        ent_moq.insert(0, "1")
        ent_moq.grid(row=8, column=3, sticky="ew", pady=4, ipady=3)
        attach_focus_lifecycle(ent_moq)

        # Row 9: Lokasi Rak Display (Planogram)
        tk.Label(card, text="Lokasi Rak Display", font=FONT_LABEL, fg=COLOR_PRIMARY, bg=BG_SURFACE_CARD, anchor="w").grid(row=9, column=0, sticky="w", pady=4)
        rack_vals = ["-- Tidak Ditentukan (Tanpa Rak) --"] + [f"{r['id']} - {r['code']} ({r['name']})" for r in self.racks if isinstance(r, dict)]
        cb_init_rack = ttk.Combobox(card, values=rack_vals, state="readonly")
        cb_init_rack.current(0)
        cb_init_rack.grid(row=9, column=1, columnspan=3, sticky="ew", pady=4, ipady=3)

        # Row 10: Sub-Card: Harga Grosir Bertingkat Member
        wholesale_card = tk.Frame(card, bg=BG_INPUT_MUTED, padx=12, pady=8, relief="flat", bd=0, highlightthickness=1, highlightbackground=BORDER_DEFAULT)
        wholesale_card.grid(row=10, column=0, columnspan=4, sticky="ew", pady=(8, 4))
        wholesale_card.columnconfigure(0, weight=0, minsize=115)
        wholesale_card.columnconfigure(1, weight=1)
        wholesale_card.columnconfigure(2, weight=0, minsize=115)
        wholesale_card.columnconfigure(3, weight=1)

        tk.Label(
            wholesale_card, text="Pengaturan Harga Grosir Bertingkat (Semua Konsumen - Netto)",
            font=FONT_LABEL, fg=COLOR_CYAN, bg=BG_INPUT_MUTED
        ).grid(row=0, column=0, columnspan=4, sticky="w", pady=(0, 4))

        # Silver Tier
        tk.Label(wholesale_card, text="Tier Silver", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_INPUT_MUTED).grid(row=1, column=0, sticky="w", pady=4)
        f_silver = tk.Frame(wholesale_card, bg=BG_INPUT_MUTED)
        f_silver.grid(row=1, column=1, sticky="w", padx=(0, 12), pady=4)
        tk.Label(f_silver, text="Min:", font=FONT_MICRO, fg=TEXT_MUTED, bg=BG_INPUT_MUTED).pack(side="left")
        ent_silver_qty = tk.Entry(f_silver, font=FONT_BODY, width=5, justify="center", bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="flat", bd=0, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_CONTROL)
        ent_silver_qty.insert(0, "0")
        ent_silver_qty.pack(side="left", padx=4, ipady=2)
        attach_focus_lifecycle(ent_silver_qty)
        tk.Label(f_silver, text="pcs", font=FONT_MICRO, fg=TEXT_MUTED, bg=BG_INPUT_MUTED).pack(side="left")

        tk.Label(wholesale_card, text="Harga Silver (Rp)", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_INPUT_MUTED).grid(row=1, column=2, sticky="w", pady=4)
        ent_silver_price = tk.Entry(wholesale_card, font=FONT_BODY, bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="flat", bd=0, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_CONTROL)
        ent_silver_price.insert(0, "0")
        ent_silver_price.grid(row=1, column=3, sticky="ew", pady=4, ipady=2)
        attach_focus_lifecycle(ent_silver_price)
        _bind_currency_autoformat(ent_silver_price)

        # Gold Tier
        tk.Label(wholesale_card, text="Tier Gold", font=FONT_LABEL, fg=COLOR_WARNING, bg=BG_INPUT_MUTED).grid(row=2, column=0, sticky="w", pady=4)
        f_gold = tk.Frame(wholesale_card, bg=BG_INPUT_MUTED)
        f_gold.grid(row=2, column=1, sticky="w", padx=(0, 12), pady=4)
        tk.Label(f_gold, text="Min:", font=FONT_MICRO, fg=TEXT_MUTED, bg=BG_INPUT_MUTED).pack(side="left")
        ent_gold_qty = tk.Entry(f_gold, font=FONT_BODY, width=5, justify="center", bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="flat", bd=0, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_CONTROL)
        ent_gold_qty.insert(0, "0")
        ent_gold_qty.pack(side="left", padx=4, ipady=2)
        attach_focus_lifecycle(ent_gold_qty)
        tk.Label(f_gold, text="pcs", font=FONT_MICRO, fg=TEXT_MUTED, bg=BG_INPUT_MUTED).pack(side="left")

        tk.Label(wholesale_card, text="Harga Gold (Rp)", font=FONT_LABEL, fg=COLOR_WARNING, bg=BG_INPUT_MUTED).grid(row=2, column=2, sticky="w", pady=4)
        ent_gold_price = tk.Entry(wholesale_card, font=FONT_BODY, bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="flat", bd=0, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_CONTROL)
        ent_gold_price.insert(0, "0")
        ent_gold_price.grid(row=2, column=3, sticky="ew", pady=4, ipady=2)
        attach_focus_lifecycle(ent_gold_price)
        _bind_currency_autoformat(ent_gold_price)

        # Platinum Tier
        tk.Label(wholesale_card, text="Tier Platinum", font=FONT_LABEL, fg=COLOR_CYAN, bg=BG_INPUT_MUTED).grid(row=3, column=0, sticky="w", pady=4)
        f_plat = tk.Frame(wholesale_card, bg=BG_INPUT_MUTED)
        f_plat.grid(row=3, column=1, sticky="w", padx=(0, 12), pady=4)
        tk.Label(f_plat, text="Min:", font=FONT_MICRO, fg=TEXT_MUTED, bg=BG_INPUT_MUTED).pack(side="left")
        ent_plat_qty = tk.Entry(f_plat, font=FONT_BODY, width=5, justify="center", bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="flat", bd=0, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_CONTROL)
        ent_plat_qty.insert(0, "0")
        ent_plat_qty.pack(side="left", padx=4, ipady=2)
        attach_focus_lifecycle(ent_plat_qty)
        tk.Label(f_plat, text="pcs", font=FONT_MICRO, fg=TEXT_MUTED, bg=BG_INPUT_MUTED).pack(side="left")

        tk.Label(wholesale_card, text="Harga Plat (Rp)", font=FONT_LABEL, fg=COLOR_CYAN, bg=BG_INPUT_MUTED).grid(row=3, column=2, sticky="w", pady=4)
        ent_plat_price = tk.Entry(wholesale_card, font=FONT_BODY, bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="flat", bd=0, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_CONTROL)
        ent_plat_price.insert(0, "0")
        ent_plat_price.grid(row=3, column=3, sticky="ew", pady=4, ipady=2)
        attach_focus_lifecycle(ent_plat_price)
        _bind_currency_autoformat(ent_plat_price)

        lbl_loading = tk.Label(card, text="", font=FONT_LABEL, fg=COLOR_YELLOW, bg=BG_MODAL_CARD)
        lbl_loading.grid(row=11, column=0, columnspan=4, sticky="ew", pady=(0, 0))

        _update_margin_indicator()

        def _submit():
            try:
                code = ent_sku.get().strip()
                barcode = ent_bc.get().strip()
                name = ent_name.get().strip()
                has_err = False
                if not barcode:
                    set_entry_state(ent_bc, "error")
                    has_err = True
                else:
                    set_entry_state(ent_bc, "normal")

                if not name:
                    set_entry_state(ent_name, "error")
                    has_err = True
                else:
                    set_entry_state(ent_name, "normal")

                if has_err:
                    lbl_loading.configure(text="Barcode dan Nama Produk wajib diisi!", fg=COLOR_RED)
                    (ent_bc if not barcode else ent_name).focus_set()
                    return

                cat_id = int(cb_cat.get().split()[0]) if cb_cat.get() else None
                supp_id = None
                if cb_supp.get() and not cb_supp.get().startswith("--"):
                    supp_id = int(cb_supp.get().split()[0])

                rack_id = None
                if cb_init_rack.get() and not cb_init_rack.get().startswith("--"):
                    try:
                        rack_id = int(cb_init_rack.get().split()[0])
                    except Exception:
                        rack_id = None

                unit_raw = cb_unit.get().strip()
                unit_code = unit_raw.split()[0] if unit_raw else "PCS"
                unit_id = None
                for u in self.units:
                    if isinstance(u, dict) and u.get("code") == unit_code:
                        unit_id = u.get("id")
                        break

                buy_p = parse_rupiah_input(ent_buy.get())
                sell_p = parse_rupiah_input(ent_sell.get())
                min_stk = int(parse_qty_input(ent_min_stk.get(), unit=unit_code, default=10))
                max_stk = int(parse_qty_input(ent_max_stk.get(), unit=unit_code, default=100))
                frac_val = max(1, int(parse_qty_input(ent_fraction.get(), unit="PCS", default=1)))
                moq_val = max(1, int(parse_qty_input(ent_moq.get(), unit="PCS", default=1)))

                # Wholesale tiers
                s_qty = int(parse_qty_input(ent_silver_qty.get(), unit="PCS", default=0))
                s_price = parse_rupiah_input(ent_silver_price.get())
                g_qty = int(parse_qty_input(ent_gold_qty.get(), unit="PCS", default=0))
                g_price = parse_rupiah_input(ent_gold_price.get())
                p_qty = int(parse_qty_input(ent_plat_qty.get(), unit="PCS", default=0))
                p_price = parse_rupiah_input(ent_plat_price.get())

                if min_stk > max_stk:
                    raise Exception("Batas Minimal Stok tidak boleh lebih besar dari Batas Maksimal Stok!")

                # Margin protection check
                allow_neg = False
                if sell_p < buy_p:
                    sell_type_name = "Harga Jual (Konsumen)" if price_inc else "DPP (Sebelum PPN)"
                    warn_msg = (
                        f"PERINGATAN MARGIN MINUS:\n\n"
                        f"• Harga Beli / HPP : {format_rupiah(buy_p)}\n"
                        f"• {sell_type_name}: {format_rupiah(sell_p)}\n"
                        f"• Potensi Kerugian : {format_rupiah(buy_p - sell_p)} / item\n\n"
                        f"{sell_type_name} lebih rendah dari modal (HPP). Apakah Anda yakin ingin tetap menyimpan produk ini?"
                    )
                    if not messagebox.askyesno("Peringatan Margin Minus", warn_msg, parent=dlg):
                        return
                    allow_neg = True

                for t_name, t_min, t_prc in [("Silver", s_qty, s_price), ("Gold", g_qty, g_price), ("Platinum", p_qty, p_price)]:
                    if t_min > 0 and t_prc > 0 and t_prc < buy_p:
                        warn_msg = (
                            f"PERINGATAN HARGA GROSIR DI BAWAH HPP:\n\n"
                            f"• Tier Member : {t_name} (Minimal Beli: {t_min} item)\n"
                            f"• Harga Beli / HPP : {format_rupiah(buy_p)}\n"
                            f"• Harga Grosir : {format_rupiah(t_prc)}\n"
                            f"• Potensi Kerugian : {format_rupiah(buy_p - t_prc)} / item\n\n"
                            f"Harga grosir {t_name} lebih rendah dari modal (HPP). Apakah Anda yakin ingin tetap menyimpan?"
                        )
                        if not messagebox.askyesno("Peringatan Margin Minus Grosir", warn_msg, parent=dlg):
                            return
                        allow_neg = True

                payload = {
                    "code": code if code else None,
                    "sku": code if code else None,
                    "barcode": barcode,
                    "name": name,
                    "category_id": cat_id,
                    "rack_id": rack_id,
                    "supplier_id": supp_id,
                    "unit_id": unit_id,
                    "unit": unit_code,
                    "buy_price": buy_p,
                    "sell_price": sell_p,
                    "is_taxable": bool(var_is_taxable.get()),
                    "tier_silver_min_qty": s_qty,
                    "tier_silver_price": s_price,
                    "tier_gold_min_qty": g_qty,
                    "tier_gold_price": g_price,
                    "tier_platinum_min_qty": p_qty,
                    "tier_platinum_price": p_price,
                    "min_display_stock": min_stk,
                    "min_warehouse_stock": min_stk,
                    "max_display_stock": max_stk // 2,
                    "max_warehouse_stock": max_stk,
                    "order_fraction": frac_val,
                    "min_order_qty": moq_val,
                    "initial_warehouse_stock": 0,
                    "initial_display_stock": 0,
                    "initial_display_rack_id": rack_id,
                    "store_id": client_config.get("store_id", 1),
                    "allow_negative_margin": allow_neg,
                }
            except Exception as e:
                show_error("Gagal", e, parent=dlg)
                return

            btn_save.configure(state="disabled", text="Menyimpan...")
            ent_sku.configure(state="disabled")
            ent_bc.configure(state="disabled")
            ent_name.configure(state="disabled")
            ent_buy.configure(state="disabled")
            ent_sell.configure(state="disabled")
            ent_silver_qty.configure(state="disabled")
            ent_silver_price.configure(state="disabled")
            ent_gold_qty.configure(state="disabled")
            ent_gold_price.configure(state="disabled")
            ent_plat_qty.configure(state="disabled")
            ent_plat_price.configure(state="disabled")
            lbl_loading.configure(text="Sedang mendaftarkan data produk...")

            def _task():
                return api_client.create_product(payload)

            def _on_done(res):
                if not dlg.winfo_exists():
                    return
                messagebox.showinfo("Sukses", f"Produk '{name}' berhasil didaftarkan!", parent=dlg)
                dlg.close_modal()
                self.load_data()

            def _on_err(err):
                if not dlg.winfo_exists():
                    return
                lbl_loading.configure(text="")
                btn_save.configure(state="normal", text="Simpan Produk")
                ent_sku.configure(state="normal")
                ent_bc.configure(state="normal")
                ent_name.configure(state="normal")
                ent_buy.configure(state="normal")
                ent_sell.configure(state="normal")
                ent_silver_qty.configure(state="normal")
                ent_silver_price.configure(state="normal")
                ent_gold_qty.configure(state="normal")
                ent_gold_price.configure(state="normal")
                ent_plat_qty.configure(state="normal")
                ent_plat_price.configure(state="normal")
                show_error("Gagal", err, parent=dlg)

            run_in_background(_task, on_done=_on_done, on_error=_on_err, root=dlg)

        btn_save.configure(command=_submit)

    def open_edit_product_dialog(self, prod=None):
        if prod is None:
            selected = self.tree.selection()
            if not selected:
                messagebox.showinfo("Pilih Produk", "Pilih produk dari tabel yang ingin diedit!", parent=self)
                return

            prod_id = int(selected[0])
            prod = next((p for p in self.products if p["id"] == prod_id), None)
            if not prod:
                return

        self._ensure_metadata(lambda p=prod: self._open_edit_product_dialog_ui(p))

    def _open_edit_product_dialog_ui(self, prod):
        if not self.winfo_exists() or not prod:
            return

        prod_id = prod.get("id") or prod["id"]

        """Modern StandardModal: Dialog Edit Data Produk."""
        price_inc = bool(getattr(self, "price_includes_tax", True))
        ppn_rate_val = float(getattr(self, "ppn_rate", 12.0) or 12.0)
        rate_str = f"{int(ppn_rate_val)}%" if ppn_rate_val.is_integer() else f"{ppn_rate_val:.1f}%"

        dlg = StandardModal(
            self,
            title=f"Edit Produk: {prod['name']}",
            width=980,
            height=760,
            icon_symbol="",
            resizable=True
        )

        btn_save = create_btn_save(dlg.bottom_bar, text="Simpan Perubahan", size="sm", variant="primary")
        btn_save.pack(side="right", padx=(0, 8))

        card = tk.Frame(dlg.card_container, bg=BG_MODAL_CARD, padx=SP_16, pady=12)
        card.pack(fill="both", expand=True)

        card.columnconfigure(0, weight=0, minsize=148)
        card.columnconfigure(1, weight=1, uniform="form_val")
        card.columnconfigure(2, weight=0, minsize=165)
        card.columnconfigure(3, weight=1, uniform="form_val")

        # Row 0: Kode Produk (8 Digit) & Barcode
        tk.Label(card, text="Kode Produk (8 Digit) *", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, anchor="w").grid(row=0, column=0, sticky="w", pady=4)
        ent_sku = tk.Entry(card, font=FONT_BODY, bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="flat", bd=0, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_CONTROL)
        ent_sku.insert(0, str(prod.get("code") or prod.get("sku", "")))
        ent_sku.grid(row=0, column=1, sticky="ew", padx=(SP_0, SP_16), pady=4, ipady=3)
        attach_focus_lifecycle(ent_sku)

        tk.Label(card, text="Barcode *", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, anchor="w").grid(row=0, column=2, sticky="w", pady=4)
        ent_bc = tk.Entry(card, font=FONT_BODY, bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="flat", bd=0, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_CONTROL)
        ent_bc.insert(0, prod["barcode"])
        ent_bc.grid(row=0, column=3, sticky="ew", pady=4, ipady=3)
        attach_focus_lifecycle(ent_bc)

        # Row 1: Nama
        tk.Label(card, text="Nama Produk *", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, anchor="w").grid(row=1, column=0, sticky="w", pady=4)
        ent_name = tk.Entry(card, font=FONT_BODY, bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="flat", bd=0, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_CONTROL)
        ent_name.insert(0, prod["name"])
        ent_name.grid(row=1, column=1, columnspan=3, sticky="ew", pady=4, ipady=3)
        attach_focus_lifecycle(ent_name)

        # Row 2: Kategori & Satuan
        tk.Label(card, text="Kategori Produk *", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, anchor="w").grid(row=2, column=0, sticky="w", pady=4)
        cat_vals = [f"{c['id']} - {c['name']}" for c in self.categories]
        cb_cat = ttk.Combobox(card, values=cat_vals, state="readonly")
        curr_cat_idx = 0
        for i, c in enumerate(self.categories):
            if c["id"] == prod.get("category_id"):
                curr_cat_idx = i
                break
        if cat_vals: cb_cat.current(curr_cat_idx)
        cb_cat.grid(row=2, column=1, sticky="ew", padx=(SP_0, SP_16), pady=4, ipady=3)

        tk.Label(card, text="Satuan Produk *", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, anchor="w").grid(row=2, column=2, sticky="w", pady=4)
        unit_vals = []
        if self.units:
            for u in self.units:
                if isinstance(u, dict):
                    unit_vals.append(f"{u.get('code', '')} - {u.get('name', '')}")
                else:
                    unit_vals.append(str(u))
        if not unit_vals:
            unit_vals = ["PCS", "BKS", "BTL", "KG", "PACK"]

        cb_unit = ttk.Combobox(card, values=unit_vals, state="readonly")
        curr_u_idx = 0
        target_u = prod.get("unit", "PCS")
        target_uid = prod.get("unit_id")
        for i, u in enumerate(self.units):
            if isinstance(u, dict):
                if u.get("id") == target_uid or u.get("code") == target_u:
                    curr_u_idx = i
                    break
            elif str(u) == target_u:
                curr_u_idx = i
                break
        if unit_vals:
            cb_unit.current(curr_u_idx if curr_u_idx < len(unit_vals) else 0)
        cb_unit.grid(row=2, column=3, sticky="ew", pady=4, ipady=3)

        # Row 3: Supplier Utama / Pemasok
        tk.Label(card, text="Supplier Utama", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, anchor="w").grid(row=3, column=0, sticky="w", pady=4)
        active_supps = [s for s in self.suppliers if isinstance(s, dict)]
        cb_supp = SearchableSelect(
            card,
            items=active_supps,
            search_keys=["code", "name"],
            display_fn=lambda s: f"{s['id']} - {s.get('code', '')} {s['name']}".strip() if isinstance(s, dict) and s.get("code") else (f"{s['id']} - {s['name']}" if isinstance(s, dict) else str(s)),
            value_fn=lambda s: s.get("id") if isinstance(s, dict) else s,
            placeholder="-- Tidak Ditentukan (None) --",
            allow_empty=True,
            debounce_ms=200,
            width=30
        )
        target_supp_id = prod.get("supplier_id")
        if target_supp_id:
            cb_supp.set_value(target_supp_id, trigger_callback=False)
        cb_supp.grid(row=3, column=1, columnspan=3, sticky="ew", pady=4)

        if not self.suppliers:
            def _load_supps():
                return api_client.get_suppliers() or []

            def _on_supps_loaded(supps):
                if not is_widget_alive(dlg):
                    return
                self.suppliers = supps or []
                active = [s for s in self.suppliers if isinstance(s, dict)]
                cb_supp.set_items(active)
                if target_supp_id:
                    cb_supp.set_value(target_supp_id, trigger_callback=False)

            run_in_background(_load_supps, on_done=_on_supps_loaded, root=dlg)

        # Row 4: Lokasi Rak Display (Planogram)
        tk.Label(card, text="Lokasi Rak Display", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, anchor="w").grid(row=4, column=0, sticky="w", pady=4)
        rack_vals = ["-- Tidak Ditentukan (Tanpa Rak) --"] + [f"{r['id']} - {r['code']} ({r['name']})" for r in self.racks if isinstance(r, dict)]
        cb_rack = ttk.Combobox(card, values=rack_vals, state="readonly")
        curr_rack_idx = 0
        target_rack_id = prod.get("rack_id") or prod.get("display_rack_id")
        if target_rack_id:
            for i, r in enumerate(self.racks):
                if isinstance(r, dict) and r.get("id") == target_rack_id:
                    curr_rack_idx = i + 1
                    break
        if rack_vals:
            cb_rack.current(curr_rack_idx if curr_rack_idx < len(rack_vals) else 0)
        cb_rack.grid(row=4, column=1, columnspan=3, sticky="ew", pady=4, ipady=3)

        # Row 5: Harga Beli & Harga Jual
        tk.Label(card, text="Harga Beli (HPP/Modal)", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, anchor="w").grid(row=5, column=0, sticky="w", pady=4)
        ent_buy = tk.Entry(card, font=FONT_BODY, bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="flat", bd=0, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_CONTROL)
        init_buy_val = float(prod.get("buy_price", 0) or 0)
        ent_buy.insert(0, _fmt_price_input(init_buy_val))
        ent_buy.grid(row=5, column=1, sticky="ew", padx=(SP_0, SP_16), pady=4, ipady=3)
        attach_focus_lifecycle(ent_buy)

        sell_lbl_text = "Harga Jual (Konsumen) *" if price_inc else "DPP (Sebelum PPN) *"
        tk.Label(card, text=sell_lbl_text, font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, anchor="w").grid(row=5, column=2, sticky="w", pady=4)
        ent_sell = tk.Entry(card, font=FONT_EMPHASIS, bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="flat", bd=0, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_CONTROL)
        init_sell_val = float(prod.get("sell_price", 0) or 0)
        ent_sell.insert(0, _fmt_price_input(init_sell_val))
        ent_sell.grid(row=5, column=3, sticky="ew", pady=4, ipady=3)
        attach_focus_lifecycle(ent_sell)

        def _bind_currency_autoformat_edit(ent):
            def _on_focus_out(e):
                val = ent.get().strip()
                if val:
                    try:
                        num = parse_rupiah_input(val)
                        ent.delete(0, "end")
                        ent.insert(0, _fmt_price_input(num))
                    except Exception:
                        pass
            def _on_focus_in(e):
                val = ent.get().strip()
                if val:
                    try:
                        num = parse_rupiah_input(val)
                        ent.delete(0, "end")
                        ent.insert(0, str(int(num)) if num == int(num) else str(num))
                    except Exception:
                        pass
            ent.bind("<FocusOut>", _on_focus_out, add="+")
            ent.bind("<FocusIn>", _on_focus_in, add="+")

        _bind_currency_autoformat_edit(ent_buy)
        _bind_currency_autoformat_edit(ent_sell)

        # Row 6:  Status PPN & Rincian Dasar Pajak
        tk.Label(card, text="Status PPN", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, anchor="w").grid(row=6, column=0, sticky="w", pady=4)
        f_tax_opt = tk.Frame(card, bg=BG_SURFACE_CARD)
        f_tax_opt.grid(row=6, column=1, sticky="ew", padx=(SP_0, SP_16), pady=4)

        var_edit_taxable = tk.BooleanVar(value=bool(prod.get("is_taxable", True)))
        chk_caption = f"Barang Kena PPN (BKP - Inklusif {rate_str})" if price_inc else f"Barang Kena PPN (BKP - Eksklusif {rate_str})"
        chk_taxable = tk.Checkbutton(
            f_tax_opt, text=chk_caption,
            variable=var_edit_taxable, font=FONT_BODY, bg=BG_SURFACE_CARD, fg=TEXT_PRIMARY,
            activebackground=BG_SURFACE_CARD, activeforeground=TEXT_PRIMARY,
            selectcolor=BG_INPUT_FIELD, anchor="w", justify="left",
            wraplength=scale_dpi(220),
        )
        chk_taxable.pack(anchor="w", fill="x")

        rincian_lbl_text = "DPP & Rincian PPN" if price_inc else "Harga Jual (Konsumen)"
        tk.Label(card, text=rincian_lbl_text, font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, anchor="w").grid(row=6, column=2, sticky="w", pady=4)

        f_inc_tax_box = tk.Frame(card, bg=BG_TEAL_TINT, padx=8, pady=6, relief="flat", bd=0, highlightthickness=1, highlightbackground=BORDER_DEFAULT)
        f_inc_tax_box.grid(row=6, column=3, sticky="ew", pady=4)

        f_inc_top = tk.Frame(f_inc_tax_box, bg=BG_TEAL_TINT)
        f_inc_top.pack(fill="x")

        lbl_sell_inc_tax = tk.Label(
            f_inc_top, text="Rp 0", font=FONT_EMPHASIS,
            fg=COLOR_PRIMARY, bg=BG_TEAL_TINT, anchor="w"
        )

        def _calc_helper_price_edit():
            if price_inc:
                val = simpledialog.askstring(
                    "Kalkulator Harga Jual dari Target DPP",
                    "Masukkan Target DPP (Dasar Pengenaan Pajak):\nContoh: 15.000 atau 196429",
                    parent=dlg
                )
                if val:
                    t_dpp = parse_rupiah_input(val)
                    if t_dpp > 0:
                        rate = float(getattr(self, "ppn_rate", 12.0) or 12.0)
                        c_price = round(t_dpp * (1.0 + (rate / 100.0))) if var_edit_taxable.get() and rate > 0 else round(t_dpp)
                        ent_sell.delete(0, "end")
                        ent_sell.insert(0, f"{int(c_price):,}".replace(",", "."))
                        _update_margin_indicator_edit()
            else:
                val = simpledialog.askstring(
                    "Kalkulator DPP dari Harga Jual",
                    "Masukkan Target Harga Jual Konsumen (termasuk PPN):\nContoh: 15.000 atau 25000",
                    parent=dlg
                )
                if val:
                    c_price = parse_rupiah_input(val)
                    if c_price > 0:
                        rate = float(getattr(self, "ppn_rate", 12.0) or 12.0)
                        dpp = round(c_price / (1.0 + (rate / 100.0))) if var_edit_taxable.get() and rate > 0 else round(c_price)
                        ent_sell.delete(0, "end")
                        ent_sell.insert(0, f"{int(dpp):,}".replace(",", "."))
                        _update_margin_indicator_edit()

        # Pack button BEFORE expanding label so button text is never clipped on narrow widths
        btn_helper_text = "Hitung dari DPP" if price_inc else "Dari Harga Jual"
        btn_from_kasir = create_btn_outline(
            f_inc_top, text=btn_helper_text, size="sm", command=_calc_helper_price_edit
        )
        btn_from_kasir.pack(side="right", padx=(SP_8, SP_0))
        lbl_sell_inc_tax.pack(side="left", fill="x", expand=True)

        lbl_tax_detail = tk.Label(
            f_inc_tax_box, text=f"PPN {rate_str}: Rp 0",
            font=FONT_MICRO, fg=TEXT_SECONDARY, bg=BG_TEAL_TINT, anchor="w",
            justify="left", wraplength=scale_dpi(230),
        )
        lbl_tax_detail.pack(fill="x", pady=(SP_2, 0))

        # Row 7: Live Margin Monitoring & Auto-Calculator Frame
        margin_card = tk.Frame(card, bg=BG_INPUT_MUTED, padx=12, pady=6, relief="flat", bd=0, highlightthickness=1, highlightbackground=BORDER_DEFAULT)
        margin_card.grid(row=7, column=0, columnspan=4, sticky="ew", pady=(4, 4))

        f_calc = tk.Frame(margin_card, bg=BG_INPUT_MUTED)
        f_calc.pack(side="right", padx=(8, 0))

        lbl_margin_badge = tk.Label(
            margin_card, text="Gross Margin: 0,00% (Rp 0) • Net Margin: 0,00% (Rp 0)", font=FONT_LABEL,
            fg=TEXT_PRIMARY, bg=BG_INPUT_MUTED, padx=4, pady=2, anchor="w", justify="left",
            wraplength=scale_dpi(540),
        )
        lbl_margin_badge.pack(side="left", fill="x", expand=True, anchor="w")

        tk.Label(f_calc, text="Target Margin:", font=FONT_LABEL, fg=TEXT_MUTED, bg=BG_INPUT_MUTED).pack(side="left", padx=(SP_0, SP_4))
        ent_target_margin = tk.Entry(f_calc, font=FONT_LABEL, width=4, justify="center", bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="flat", bd=0, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_CONTROL)
        ent_target_margin.insert(0, "25")
        ent_target_margin.pack(side="left", padx=(0, 0), ipady=2)
        attach_focus_lifecycle(ent_target_margin)

        tk.Label(f_calc, text="%", font=FONT_LABEL, fg=TEXT_MUTED, bg=BG_INPUT_MUTED).pack(side="left", padx=(SP_2, SP_6))

        def _apply_target_margin_edit():
            try:
                b = parse_rupiah_input(ent_buy.get())
                t_m = float(ent_target_margin.get().strip() or "0")
                calc_s = round(b * (1.0 + (t_m / 100.0)))
                ent_sell.delete(0, "end")
                ent_sell.insert(0, f"{int(calc_s):,}".replace(",", "."))
                _update_margin_indicator_edit()
            except Exception:
                pass

        btn_apply_margin = create_btn_secondary(
            f_calc, text="Hitung Otomatis", size="sm", command=_apply_target_margin_edit
        )
        btn_apply_margin.pack(side="left")

        def _update_margin_indicator_edit(*args):
            try:
                buy = parse_rupiah_input(ent_buy.get())
                sell = parse_rupiah_input(ent_sell.get())
                diff = sell - buy
                pct = (diff / buy * 100.0) if buy > 0 else 0.0

                rate = float(getattr(self, "ppn_rate", 12.0) or 0.0)
                r_label = f"{int(rate)}%" if rate.is_integer() else f"{rate:.1f}%"
                is_tax = bool(var_edit_taxable.get())

                if price_inc:
                    # Mode Ritel Modern: sell adalah Harga Jual Konsumen (Gross)
                    if is_tax and rate > 0:
                        dpp = round(sell / (1.0 + (rate / 100.0)))
                        tax_amt = sell - dpp
                        dpp_diff = dpp - buy
                        dpp_pct = (dpp_diff / buy * 100.0) if buy > 0 else 0.0
                        lbl_sell_inc_tax.configure(text=f"DPP: {format_rupiah(dpp)}")
                        lbl_tax_detail.configure(
                            text=f"PPN {r_label}: {format_rupiah(tax_amt)} (Termasuk di harga jual)"
                        )
                        if diff > 0:
                            s_gross = "+" if pct > 0 else ""
                            s_net = "+" if dpp_pct > 0 else ""
                            if dpp_diff < 0:
                                lbl_margin_badge.configure(
                                    text=f"Gross Margin: {s_gross}{f'{pct:.2f}'.replace('.', ',')}% ({format_rupiah(diff)}) • Net Margin Rugi: {f'{dpp_pct:.2f}'.replace('.', ',')}% ({format_rupiah(dpp_diff)})",
                                    fg=COLOR_WARNING, bg=BG_WARNING_LIGHT
                                )
                            else:
                                lbl_margin_badge.configure(
                                    text=f"Gross Margin: {s_gross}{f'{pct:.2f}'.replace('.', ',')}% ({format_rupiah(diff)}) • Net Margin: {s_net}{f'{dpp_pct:.2f}'.replace('.', ',')}% ({format_rupiah(dpp_diff)})",
                                    fg=COLOR_GREEN, bg=BG_SUCCESS
                                )
                        elif diff == 0:
                            lbl_margin_badge.configure(
                                text="Margin: 0,00% (Impas / BEP - Tanpa Keuntungan)",
                                fg=COLOR_WARNING, bg=BG_WARNING_LIGHT
                            )
                        else:
                            lbl_margin_badge.configure(
                                text=f"PERINGATAN: Margin Minus! ({pct:.2f}%) - Rugi {format_rupiah(abs(diff))} di bawah HPP!",
                                fg=TEXT_ERROR, bg=BG_ERROR
                            )
                    else:
                        lbl_sell_inc_tax.configure(text=f"DPP: {format_rupiah(sell)}")
                        lbl_tax_detail.configure(
                            text="Bebas PPN (Non-BKP) • DPP = Harga Jual"
                        )
                        if diff > 0:
                            lbl_margin_badge.configure(
                                text=f"Margin: +{pct:.2f}% (Profit {format_rupiah(diff)} / item) • Bebas PPN",
                                fg=COLOR_GREEN, bg=BG_SUCCESS
                            )
                        elif diff == 0:
                            lbl_margin_badge.configure(
                                text="Margin: 0.00% (Impas / BEP - Tanpa Keuntungan)",
                                fg=COLOR_WARNING, bg=BG_WARNING_LIGHT
                            )
                        else:
                            lbl_margin_badge.configure(
                                text=f"PERINGATAN: Margin Minus! ({pct:.2f}%) - Rugi {format_rupiah(abs(diff))} di bawah HPP!",
                                fg=TEXT_ERROR, bg=BG_ERROR
                            )
                else:
                    # Mode Eksklusif: sell adalah DPP
                    if is_tax and rate > 0:
                        tax_amt = round(sell * (rate / 100.0))
                        inc_tax = sell + tax_amt
                        lbl_sell_inc_tax.configure(text=format_rupiah(inc_tax))
                        lbl_tax_detail.configure(
                            text=f"PPN {r_label}: +{format_rupiah(tax_amt)} • Konsumen {format_rupiah(inc_tax)}"
                        )
                    else:
                        lbl_sell_inc_tax.configure(text=format_rupiah(sell))
                        lbl_tax_detail.configure(
                            text="Bebas PPN (Non-BKP) • Harga Jual = DPP"
                        )

                    if diff > 0:
                        lbl_margin_badge.configure(
                            text=f"Margin DPP: +{pct:.2f}% (Profit {format_rupiah(diff)} / item)",
                            fg=COLOR_GREEN, bg=BG_SUCCESS
                        )
                    elif diff == 0:
                        lbl_margin_badge.configure(
                            text="Margin: 0.00% (Impas / BEP - Tanpa Keuntungan)",
                            fg=COLOR_WARNING, bg=BG_WARNING_LIGHT
                        )
                    else:
                        lbl_margin_badge.configure(
                            text=f"PERINGATAN: Margin Minus! ({pct:.2f}%) - Rugi {format_rupiah(abs(diff))} di bawah HPP!",
                            fg=TEXT_ERROR, bg=BG_ERROR
                        )
            except Exception:
                lbl_margin_badge.configure(text="Masukkan angka harga beli & harga jual yang valid", fg=TEXT_MUTED, bg=BG_INPUT_MUTED)

        ent_buy.bind("<KeyRelease>", _update_margin_indicator_edit)
        ent_sell.bind("<KeyRelease>", _update_margin_indicator_edit)
        chk_taxable.configure(command=_update_margin_indicator_edit)
        _update_margin_indicator_edit()

        # Row 8: Min & Max Stok
        tk.Label(card, text="Batas Min. Stok", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, anchor="w").grid(row=8, column=0, sticky="w", pady=4)
        ent_min_stk = tk.Entry(card, font=FONT_BODY, bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="flat", bd=0, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_CONTROL)
        ent_min_stk.insert(0, str(prod.get("min_warehouse_stock", 10)))
        ent_min_stk.grid(row=8, column=1, sticky="ew", padx=(SP_0, SP_16), pady=4, ipady=3)
        attach_focus_lifecycle(ent_min_stk)

        tk.Label(card, text="Batas Maks. Stok", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, anchor="w").grid(row=8, column=2, sticky="w", pady=4)
        ent_max_stk = tk.Entry(card, font=FONT_BODY, bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="flat", bd=0, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_CONTROL)
        ent_max_stk.insert(0, str(prod.get("max_warehouse_stock", 100)))
        ent_max_stk.grid(row=8, column=3, sticky="ew", pady=4, ipady=3)
        attach_focus_lifecycle(ent_max_stk)

        # Row 9: Kelipatan Order (Fraction) & Min. Order Qty (MOQ)
        tk.Label(card, text="Kelipatan Order", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, anchor="w").grid(row=9, column=0, sticky="w", pady=4)
        ent_fraction = tk.Entry(card, font=FONT_BODY, bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="flat", bd=0, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_CONTROL)
        ent_fraction.insert(0, str(prod.get("order_fraction", 1) or 1))
        ent_fraction.grid(row=9, column=1, sticky="ew", padx=(SP_0, SP_16), pady=4, ipady=3)
        attach_focus_lifecycle(ent_fraction)

        tk.Label(card, text="Min. Order (MOQ)", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, anchor="w").grid(row=9, column=2, sticky="w", pady=4)
        ent_moq = tk.Entry(card, font=FONT_BODY, bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="flat", bd=0, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_CONTROL)
        ent_moq.insert(0, str(prod.get("min_order_qty", 1) or 1))
        ent_moq.grid(row=9, column=3, sticky="ew", pady=4, ipady=3)
        attach_focus_lifecycle(ent_moq)

        # Row 10: Pengaturan Harga Grosir Bertingkat (tanpa card di dalam card)
        wholesale_card = tk.Frame(card, bg=BG_MODAL_CARD, padx=0, pady=8)
        wholesale_card.grid(row=10, column=0, columnspan=4, sticky="ew", pady=(8, 4))
        tk.Frame(wholesale_card, bg=BORDER_DEFAULT, height=1).grid(row=0, column=0, columnspan=4, sticky="ew", pady=(0, 8))
        wholesale_card.columnconfigure(0, weight=0, minsize=148)
        wholesale_card.columnconfigure(1, weight=1)
        wholesale_card.columnconfigure(2, weight=0, minsize=165)
        wholesale_card.columnconfigure(3, weight=1)

        tk.Label(
            wholesale_card, text="Pengaturan Harga Grosir Bertingkat (Semua Konsumen - Netto)",
            font=FONT_LABEL, fg=TEXT_PRIMARY, bg=BG_MODAL_CARD
        ).grid(row=1, column=0, columnspan=4, sticky="w", pady=(0, 4))

        # Silver Tier
        tk.Label(wholesale_card, text="Tier Silver", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_MODAL_CARD).grid(row=2, column=0, sticky="w", pady=4)
        f_silver = tk.Frame(wholesale_card, bg=BG_MODAL_CARD)
        f_silver.grid(row=2, column=1, sticky="w", padx=(0, 12), pady=4)
        tk.Label(f_silver, text="Min:", font=FONT_MICRO, fg=TEXT_MUTED, bg=BG_MODAL_CARD).pack(side="left")
        ent_silver_qty = tk.Entry(f_silver, font=FONT_BODY, width=5, justify="center", bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="flat", bd=0, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_CONTROL)
        ent_silver_qty.insert(0, str(prod.get("tier_silver_min_qty", 0) or 0))
        ent_silver_qty.pack(side="left", padx=4, ipady=2)
        attach_focus_lifecycle(ent_silver_qty)
        tk.Label(f_silver, text="pcs", font=FONT_MICRO, fg=TEXT_MUTED, bg=BG_MODAL_CARD).pack(side="left")

        tk.Label(wholesale_card, text="Harga Silver (Rp)", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_MODAL_CARD).grid(row=2, column=2, sticky="w", pady=4)
        ent_silver_price = tk.Entry(wholesale_card, font=FONT_BODY, bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="flat", bd=0, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_CONTROL)
        s_p_val = float(prod.get("tier_silver_price", 0) or 0)
        ent_silver_price.insert(0, _fmt_price_input(s_p_val))
        ent_silver_price.grid(row=2, column=3, sticky="ew", pady=4, ipady=2)
        attach_focus_lifecycle(ent_silver_price)
        _bind_currency_autoformat_edit(ent_silver_price)

        # Gold Tier
        tk.Label(wholesale_card, text="Tier Gold", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_MODAL_CARD).grid(row=3, column=0, sticky="w", pady=4)
        f_gold = tk.Frame(wholesale_card, bg=BG_MODAL_CARD)
        f_gold.grid(row=3, column=1, sticky="w", padx=(0, 12), pady=4)
        tk.Label(f_gold, text="Min:", font=FONT_MICRO, fg=TEXT_MUTED, bg=BG_MODAL_CARD).pack(side="left")
        ent_gold_qty = tk.Entry(f_gold, font=FONT_BODY, width=5, justify="center", bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="flat", bd=0, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_CONTROL)
        ent_gold_qty.insert(0, str(prod.get("tier_gold_min_qty", 0) or 0))
        ent_gold_qty.pack(side="left", padx=4, ipady=2)
        attach_focus_lifecycle(ent_gold_qty)
        tk.Label(f_gold, text="pcs", font=FONT_MICRO, fg=TEXT_MUTED, bg=BG_MODAL_CARD).pack(side="left")

        tk.Label(wholesale_card, text="Harga Gold (Rp)", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_MODAL_CARD).grid(row=3, column=2, sticky="w", pady=4)
        ent_gold_price = tk.Entry(wholesale_card, font=FONT_BODY, bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="flat", bd=0, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_CONTROL)
        g_p_val = float(prod.get("tier_gold_price", 0) or 0)
        ent_gold_price.insert(0, _fmt_price_input(g_p_val))
        ent_gold_price.grid(row=3, column=3, sticky="ew", pady=4, ipady=2)
        attach_focus_lifecycle(ent_gold_price)
        _bind_currency_autoformat_edit(ent_gold_price)

        # Platinum Tier
        tk.Label(wholesale_card, text="Tier Platinum", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_MODAL_CARD).grid(row=4, column=0, sticky="w", pady=4)
        f_plat = tk.Frame(wholesale_card, bg=BG_MODAL_CARD)
        f_plat.grid(row=4, column=1, sticky="w", padx=(0, 12), pady=4)
        tk.Label(f_plat, text="Min:", font=FONT_MICRO, fg=TEXT_MUTED, bg=BG_MODAL_CARD).pack(side="left")
        ent_plat_qty = tk.Entry(f_plat, font=FONT_BODY, width=5, justify="center", bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="flat", bd=0, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_CONTROL)
        ent_plat_qty.insert(0, str(prod.get("tier_platinum_min_qty", 0) or 0))
        ent_plat_qty.pack(side="left", padx=4, ipady=2)
        attach_focus_lifecycle(ent_plat_qty)
        tk.Label(f_plat, text="pcs", font=FONT_MICRO, fg=TEXT_MUTED, bg=BG_MODAL_CARD).pack(side="left")

        tk.Label(wholesale_card, text="Harga Platinum (Rp)", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_MODAL_CARD).grid(row=4, column=2, sticky="w", pady=4)
        ent_plat_price = tk.Entry(wholesale_card, font=FONT_BODY, bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="flat", bd=0, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_CONTROL)
        p_p_val = float(prod.get("tier_platinum_price", 0) or 0)
        ent_plat_price.insert(0, _fmt_price_input(p_p_val))
        ent_plat_price.grid(row=4, column=3, sticky="ew", pady=4, ipady=2)
        attach_focus_lifecycle(ent_plat_price)
        _bind_currency_autoformat_edit(ent_plat_price)

        lbl_loading = tk.Label(card, text="", font=FONT_LABEL, fg=COLOR_YELLOW, bg=BG_MODAL_CARD)
        lbl_loading.grid(row=11, column=0, columnspan=4, sticky="ew", pady=(0, 0))

        def _submit_edit_prod():
            try:
                sku = ent_sku.get().strip()
                barcode = ent_bc.get().strip()
                name = ent_name.get().strip()
                has_err = False
                if not barcode:
                    set_entry_state(ent_bc, "error")
                    has_err = True
                else:
                    set_entry_state(ent_bc, "normal")

                if not name:
                    set_entry_state(ent_name, "error")
                    has_err = True
                else:
                    set_entry_state(ent_name, "normal")

                if has_err:
                    lbl_loading.configure(text="Barcode dan Nama Produk wajib diisi!", fg=COLOR_RED)
                    (ent_bc if not barcode else ent_name).focus_set()
                    return

                cat_id = None
                if cb_cat.get():
                    cat_id = int(cb_cat.get().split()[0])

                supp_id = None
                if cb_supp.get() and not cb_supp.get().startswith("--"):
                    supp_id = int(cb_supp.get().split()[0])

                rack_id = None
                if cb_rack.get() and not cb_rack.get().startswith("--"):
                    rack_id = int(cb_rack.get().split()[0])

                unit_str = "PCS"
                unit_id = None
                if cb_unit.get():
                    selected_u_text = cb_unit.get()
                    if " - " in selected_u_text:
                        code_part = selected_u_text.split(" - ")[0].strip()
                        unit_str = code_part
                        for u in self.units:
                            if isinstance(u, dict) and u.get("code") == code_part:
                                unit_id = u.get("id")
                                break
                    else:
                        unit_str = selected_u_text.strip()
                        for u in self.units:
                            if isinstance(u, dict) and u.get("code") == unit_str:
                                unit_id = u.get("id")
                                break

                buy_p = parse_rupiah_input(ent_buy.get())
                sell_p = parse_rupiah_input(ent_sell.get())
                min_val = int(parse_qty_input(ent_min_stk.get(), default=0))
                max_val = int(parse_qty_input(ent_max_stk.get(), default=100))
                frac_val = max(1, int(parse_qty_input(ent_fraction.get(), unit="PCS", default=1)))
                moq_val = max(1, int(parse_qty_input(ent_moq.get(), unit="PCS", default=1)))

                if min_val > max_val:
                    raise Exception("Batas Minimal Stok tidak boleh lebih besar dari Batas Maksimal Stok!")

                allow_neg = False
                if sell_p < buy_p:
                    sell_type_name = "Harga Jual (Konsumen)" if price_inc else "DPP (Sebelum PPN)"
                    warn_msg = (
                        f"PERINGATAN MARGIN MINUS:\n\n"
                        f"• Harga Beli / HPP : {format_rupiah(buy_p)}\n"
                        f"• {sell_type_name}: {format_rupiah(sell_p)}\n"
                        f"• Potensi Kerugian : {format_rupiah(buy_p - sell_p)} / item\n\n"
                        f"{sell_type_name} lebih rendah dari modal (HPP). Apakah Anda yakin ingin tetap menyimpan perubahan ini?"
                    )
                    if not messagebox.askyesno("Peringatan Margin Minus", warn_msg, parent=dlg):
                        return
                    allow_neg = True

                # Wholesale tiers
                s_qty = int(parse_qty_input(ent_silver_qty.get(), unit="PCS", default=0))
                s_price = parse_rupiah_input(ent_silver_price.get())
                g_qty = int(parse_qty_input(ent_gold_qty.get(), unit="PCS", default=0))
                g_price = parse_rupiah_input(ent_gold_price.get())
                p_qty = int(parse_qty_input(ent_plat_qty.get(), unit="PCS", default=0))
                p_price = parse_rupiah_input(ent_plat_price.get())

                for t_name, t_min, t_prc in [("Silver", s_qty, s_price), ("Gold", g_qty, g_price), ("Platinum", p_qty, p_price)]:
                    if t_min > 0 and t_prc > 0 and t_prc < buy_p:
                        warn_msg = (
                            f"PERINGATAN HARGA GROSIR DI BAWAH HPP:\n\n"
                            f"• Tier Member : {t_name} (Minimal Beli: {t_min} item)\n"
                            f"• Harga Beli / HPP : {format_rupiah(buy_p)}\n"
                            f"• Harga Grosir : {format_rupiah(t_prc)}\n"
                            f"• Potensi Kerugian : {format_rupiah(buy_p - t_prc)} / item\n\n"
                            f"Harga grosir {t_name} lebih rendah dari modal (HPP). Apakah Anda yakin ingin tetap menyimpan perubahan ini?"
                        )
                        if not messagebox.askyesno("Peringatan Margin Minus Grosir", warn_msg, parent=dlg):
                            return
                        allow_neg = True

                payload = {
                    "code": sku if sku else None,
                    "barcode": barcode,
                    "name": name,
                    "category_id": cat_id,
                    "unit_id": unit_id,
                    "unit": unit_str,
                    "supplier_id": supp_id,
                    "rack_id": rack_id,
                    "buy_price": buy_p,
                    "sell_price": sell_p,
                    "is_taxable": bool(var_edit_taxable.get()),
                    "tier_silver_min_qty": s_qty,
                    "tier_silver_price": s_price,
                    "tier_gold_min_qty": g_qty,
                    "tier_gold_price": g_price,
                    "tier_platinum_min_qty": p_qty,
                    "tier_platinum_price": p_price,
                    "min_display_stock": prod.get("min_display_stock") if prod.get("min_display_stock") is not None else min_val,
                    "min_warehouse_stock": min_val,
                    "max_display_stock": prod.get("max_display_stock") if prod.get("max_display_stock") is not None else (max_val // 2),
                    "max_warehouse_stock": max_val,
                    "order_fraction": frac_val,
                    "min_order_qty": moq_val,
                    "allow_negative_margin": allow_neg,
                }
            except Exception as e:
                show_error("Validasi Input", e, parent=dlg)
                return

            btn_save.configure(state="disabled", text="Menyimpan...")
            ent_sku.configure(state="disabled")
            ent_bc.configure(state="disabled")
            ent_name.configure(state="disabled")
            ent_buy.configure(state="disabled")
            ent_sell.configure(state="disabled")
            ent_silver_qty.configure(state="disabled")
            ent_silver_price.configure(state="disabled")
            ent_gold_qty.configure(state="disabled")
            ent_gold_price.configure(state="disabled")
            ent_plat_qty.configure(state="disabled")
            ent_plat_price.configure(state="disabled")
            lbl_loading.configure(text="Sedang menyimpan perubahan...")

            def _task():
                return api_client.update_product(prod_id, payload)

            def _on_done(res):
                if not dlg.winfo_exists():
                    return
                messagebox.showinfo("Sukses", f"Perubahan produk '{name}' berhasil disimpan!", parent=dlg)
                dlg.close_modal()
                self.load_data()

            def _on_err(err):
                if not dlg.winfo_exists():
                    return
                lbl_loading.configure(text="")
                btn_save.configure(state="normal", text="Simpan Perubahan")
                ent_sku.configure(state="normal")
                ent_bc.configure(state="normal")
                ent_name.configure(state="normal")
                ent_buy.configure(state="normal")
                ent_sell.configure(state="normal")
                ent_silver_qty.configure(state="normal")
                ent_silver_price.configure(state="normal")
                ent_gold_qty.configure(state="normal")
                ent_gold_price.configure(state="normal")
                ent_plat_qty.configure(state="normal")
                ent_plat_price.configure(state="normal")
                show_error("Gagal", err, parent=dlg)

            run_in_background(_task, on_done=_on_done, on_error=_on_err, root=dlg)

        btn_save.configure(command=_submit_edit_prod)

    def _delete_selected_product(self):
        selected = self.tree.selection()
        if not selected:
            messagebox.showinfo("Pilih Produk", "Pilih produk dari tabel yang ingin dinonaktifkan!", parent=self)
            return

        prod_id = int(selected[0])
        prod = next((p for p in self.products if p["id"] == prod_id), None)
        prod_name = prod["name"] if prod else f"ID {prod_id}"

        if messagebox.askyesno("Konfirmasi", f"Anda yakin ingin menonaktifkan produk '{prod_name}'?", parent=self):
            def _task_delete():
                return api_client.delete_product(prod_id)

            def _on_done_delete(_res):
                if not is_widget_alive(self):
                    return
                messagebox.showinfo("Sukses", f"Produk '{prod_name}' telah dinonaktifkan.", parent=self)
                self.load_data()

            def _on_err_delete(e):
                if not is_widget_alive(self):
                    return
                err_msg = str(e)
                if "sisa stok" in err_msg.lower() or "force=true" in err_msg.lower():
                    user_role = ""
                    if hasattr(self, "main_app") and self.main_app and getattr(self.main_app, "current_user", None):
                        user_role = str(self.main_app.current_user.get("role") or "").strip().lower()

                    if user_role in ("admin", "supervisor"):
                        if messagebox.askyesno(
                            "Konfirmasi Nonaktifkan Paksa (Supervisor)",
                            f"{err_msg}\n\nSebagai Supervisor/Admin, apakah Anda yakin ingin menonaktifkan produk ini secara paksa?",
                            parent=self
                        ):
                            reason = simpledialog.askstring(
                                "Alasan Penonaktifan",
                                "Masukkan alasan penonaktifan paksa produk berstok (opsional):",
                                parent=self
                            )
                            reason_note = reason.strip() if reason and reason.strip() else "Konfirmasi langsung Admin/Supervisor"

                            def _task_force():
                                return api_client.delete_product(prod_id, force=True, reason=reason_note)

                            def _on_done_force(_r):
                                if is_widget_alive(self):
                                    messagebox.showinfo("Sukses", f"Produk '{prod_name}' telah dinonaktifkan secara paksa.", parent=self)
                                    self.load_data()

                            def _on_err_force(ex2):
                                if is_widget_alive(self):
                                    show_error("Gagal Menonaktifkan Paksa", ex2, parent=self)

                            run_in_background(_task_force, on_done=_on_done_force, on_error=_on_err_force, root=self)
                            return
                    else:
                        messagebox.showwarning(
                            "Wewenang Terbatas",
                            f"{err_msg}\n\nPenonaktifan paksa produk yang masih memiliki sisa stok hanya dapat dilakukan oleh akun dengan wewenang Supervisor atau Administrator.",
                            parent=self
                        )
                        return
                show_error("Gagal Menonaktifkan Produk", e, parent=self)

            run_in_background(_task_delete, on_done=_on_done_delete, on_error=_on_err_delete, root=self)

    # =========================================================================
    # EXPORT PRODUCTS TO EXCEL / CSV
    # =========================================================================
    def export_products(self):
        if not self.products and getattr(self, "paginator", None) and self.paginator.total_items == 0:
            messagebox.showinfo("Tidak Ada Data", "Tidak ada data produk untuk diekspor!", parent=self)
            return

        filepath = filedialog.asksaveasfilename(
            parent=self,
            title="Export Data Master Produk",
            defaultextension=".xlsx",
            filetypes=[("Excel Workbook (*.xlsx)", "*.xlsx"), ("CSV UTF-8 (*.csv)", "*.csv")]
        )
        if not filepath:
            return

        # Ambil filter yang sedang aktif di UI
        store_id = client_config.get("store_id", 1)
        q = self.ent_search.get().strip() or None
        cat_id = self._resolve_category_id()
        rack_id = self._resolve_rack_id()
        supp_filter = self.cb_filter_supplier.get()
        unit_filter = self.cb_filter_unit.get()
        sort_col = self.sort_col
        sort_reverse = self.sort_reverse

        # Indikasi loading UI
        orig_btn_text = "Export"
        if hasattr(self, "btn_export"):
            try:
                self.btn_export.configure(state="disabled", text="Mengekspor...")
            except Exception:
                pass
        try:
            self.configure(cursor="watch")
        except Exception:
            pass

        def _worker():
            # 1. Fetch seluruh data produk secara chunked (server-side bounded) tanpa forecasting agar cepat
            raw_items = api_client.get_all_products(
                store_id=store_id,
                query=q,
                category_id=cat_id,
                rack_id=rack_id,
                chunk_size=500,
                include_forecasting=False
            )

            # 2. Filter tambahan in-memory (Supplier & Satuan jika dipilih di dropdown)
            items = []
            for p in raw_items:
                if supp_filter and supp_filter != "Semua Supplier":
                    if p.get("supplier_name") != supp_filter:
                        continue
                if unit_filter and unit_filter != "Semua Satuan":
                    p_unit = str(p.get("unit", "")).strip().upper()
                    u_target = unit_filter.strip().upper()
                    if p_unit != u_target:
                        continue
                items.append(p)

            # 3. Urutkan data sesuai kolom sorting yang aktif di tabel
            def _sort_key(item):
                if sort_col == "no":
                    return item.get("id", 0) or 0
                elif sort_col in ("buy_price", "sell_price"):
                    return float(item.get(sort_col, 0) or 0)
                elif sort_col == "margin":
                    buy_p = float(item.get("buy_price", 0) or 0)
                    sell_p = float(item.get("sell_price", 0) or 0)
                    return sell_p - buy_p
                elif sort_col == "stock":
                    return float(item.get("total_stock", 0) or 0)
                elif sort_col == "min_stock":
                    return float(item.get("min_warehouse_stock", item.get("min_stock", 0)) or 0)
                elif sort_col == "max_stock":
                    return float(item.get("max_warehouse_stock", item.get("max_stock", 100)) or 0)
                elif sort_col == "category":
                    return str(item.get("category_name", "")).lower()
                elif sort_col == "rack":
                    return str(item.get("rack_code") or item.get("rack_name", "")).lower()
                elif sort_col == "supplier":
                    return str(item.get("supplier_name", "")).lower()
                elif sort_col == "name":
                    return str(item.get("name", "")).lower()
                elif sort_col == "sku":
                    return str(item.get("code") or item.get("sku", "")).lower()
                elif sort_col == "barcode":
                    return str(item.get("barcode", "")).lower()
                elif sort_col == "unit":
                    return str(item.get("unit", "")).lower()
                elif sort_col == "ppn":
                    return bool(item.get("is_taxable", True))
                return str(item.get(sort_col, "")).lower()

            items.sort(key=_sort_key, reverse=sort_reverse)

            headers = [
                "No", "Kode Produk", "SKU", "Barcode", "Nama Produk", "Kategori", "Satuan",
                "Lokasi Rak", "Supplier Utama", "Harga Beli (HPP)", "Harga Jual", "Margin (Rp)",
                "Margin (%)", "Stok Display", "Stok Gudang", "Total Stok Fisik", "Min. Stok Display",
                "Maks. Stok Display", "Min. Stok Gudang", "Maks. Stok Gudang", "Kelipatan Order",
                "Min. Order (MOQ)", "Lead Time (Hari)", "Safety Stock (Hari)", "Target Coverage (Hari)",
                "Status", "Deskripsi"
            ]

            if filepath.lower().endswith(".xlsx") and HAS_OPENPYXL:
                openpyxl, Font, PatternFill, Alignment, _Border, _Side, _get_col = load_openpyxl()
                wb = openpyxl.Workbook()
                ws = wb.active
                ws.title = "Master Produk"
                ws.freeze_panes = "A2"
                ws.append(headers)

                header_fill = PatternFill(start_color="0284C7", end_color="0284C7", fill_type="solid")
                header_font = Font(name="Segoe UI", size=10, bold=True, color="FFFFFF")

                for col_idx in range(1, len(headers) + 1):
                    cell = ws.cell(row=1, column=col_idx)
                    cell.fill = header_fill
                    cell.font = header_font
                    cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)

                num_curr = "#,##0"
                num_pct = "0.00%"
                align_center = Alignment(horizontal="center", vertical="center")

                for idx, p in enumerate(items, 1):
                    buy_p = float(p.get("buy_price", 0) or 0)
                    sell_p = float(p.get("sell_price", 0) or 0)
                    margin_amt = float(p.get("margin_amount", 0) or (sell_p - buy_p))
                    margin_ratio = ((sell_p - buy_p) / buy_p) if buy_p > 0 else 0.0

                    min_disp = float(p.get("min_display_stock", 0) or 0)
                    max_disp = float(p.get("max_display_stock", 0) or 0)
                    min_wh = float(p.get("min_warehouse_stock", 0) or 0)
                    max_wh = float(p.get("max_warehouse_stock", 0) or 0)
                    disp_stk = float(p.get("total_display_stock", 0) or 0)
                    wh_stk = float(p.get("total_warehouse_stock", 0) or 0)
                    tot_stk = float(p.get("total_stock", 0) or (disp_stk + wh_stk))

                    frac = int(p.get("order_fraction", 1) or 1)
                    moq = int(p.get("min_order_qty", 1) or 1)
                    lt = int(p.get("lead_time_days", 3) or 3)
                    ss = int(p.get("safety_stock_days", 3) or 3)
                    tc = int(p.get("target_coverage_days", 14) or 14)

                    status_str = "Aktif" if p.get("is_active", True) else "Nonaktif"

                    row_data = [
                        idx,
                        str(p.get("code") or ""),
                        str(p.get("sku") or ""),
                        str(p.get("barcode") or ""),
                        str(p.get("name") or ""),
                        str(p.get("category_name") or "-"),
                        str(p.get("unit") or p.get("unit_name") or "PCS"),
                        str(p.get("rack_code") or p.get("rack_name") or "-"),
                        str(p.get("supplier_name") or "-"),
                        buy_p,
                        sell_p,
                        round(margin_amt, 2),
                        margin_ratio,
                        disp_stk,
                        wh_stk,
                        tot_stk,
                        min_disp,
                        max_disp,
                        min_wh,
                        max_wh,
                        frac,
                        moq,
                        lt,
                        ss,
                        tc,
                        status_str,
                        str(p.get("description") or "")
                    ]
                    ws.append(sanitize_excel_row(row_data))
                    row_idx = idx + 1

                    ws.cell(row_idx, 1).alignment = align_center
                    ws.cell(row_idx, 2).alignment = align_center
                    ws.cell(row_idx, 2).number_format = "@"
                    ws.cell(row_idx, 3).alignment = align_center
                    ws.cell(row_idx, 3).number_format = "@"
                    ws.cell(row_idx, 4).alignment = align_center
                    ws.cell(row_idx, 4).number_format = "@"
                    ws.cell(row_idx, 7).alignment = align_center
                    ws.cell(row_idx, 8).alignment = align_center

                    ws.cell(row_idx, 10).number_format = num_curr
                    ws.cell(row_idx, 11).number_format = num_curr
                    ws.cell(row_idx, 12).number_format = num_curr
                    ws.cell(row_idx, 13).number_format = num_pct

                    for c in range(14, 26):
                        ws.cell(row_idx, c).number_format = num_curr

                    ws.cell(row_idx, 26).alignment = align_center

                col_widths = {
                    "A": 7, "B": 14, "C": 16, "D": 18, "E": 35, "F": 18, "G": 10, "H": 15, "I": 22,
                    "J": 16, "K": 16, "L": 16, "M": 14, "N": 14, "O": 14, "P": 16, "Q": 16, "R": 16,
                    "S": 16, "T": 16, "U": 16, "V": 16, "W": 16, "X": 16, "Y": 18, "Z": 12, "AA": 30
                }
                for col_letter, width in col_widths.items():
                    ws.column_dimensions[col_letter].width = width

                wb.save(filepath)

            else:
                out_path = filepath
                if out_path.lower().endswith(".xlsx"):
                    out_path = out_path[:-5] + ".csv"

                csv_rows = []
                for idx, p in enumerate(items, 1):
                    buy_p = float(p.get("buy_price", 0) or 0)
                    sell_p = float(p.get("sell_price", 0) or 0)
                    margin_amt = float(p.get("margin_amount", 0) or (sell_p - buy_p))
                    margin_pct = ((sell_p - buy_p) / buy_p * 100.0) if buy_p > 0 else 0.0

                    min_disp = float(p.get("min_display_stock", 0) or 0)
                    max_disp = float(p.get("max_display_stock", 0) or 0)
                    min_wh = float(p.get("min_warehouse_stock", 0) or 0)
                    max_wh = float(p.get("max_warehouse_stock", 0) or 0)
                    disp_stk = float(p.get("total_display_stock", 0) or 0)
                    wh_stk = float(p.get("total_warehouse_stock", 0) or 0)
                    tot_stk = float(p.get("total_stock", 0) or (disp_stk + wh_stk))

                    frac = int(p.get("order_fraction", 1) or 1)
                    moq = int(p.get("min_order_qty", 1) or 1)
                    lt = int(p.get("lead_time_days", 3) or 3)
                    ss = int(p.get("safety_stock_days", 3) or 3)
                    tc = int(p.get("target_coverage_days", 14) or 14)

                    status_str = "Aktif" if p.get("is_active", True) else "Nonaktif"
                    barcode_val = str(p.get("barcode") or "")
                    csv_barcode = f"'{barcode_val}" if barcode_val else ""

                    csv_rows.append([
                        idx,
                        str(p.get("code") or ""),
                        str(p.get("sku") or ""),
                        csv_barcode,
                        str(p.get("name") or ""),
                        str(p.get("category_name") or "-"),
                        str(p.get("unit") or p.get("unit_name") or "PCS"),
                        str(p.get("rack_code") or p.get("rack_name") or "-"),
                        str(p.get("supplier_name") or "-"),
                        buy_p,
                        sell_p,
                        round(margin_amt, 2),
                        f"{margin_pct:.2f}%",
                        disp_stk,
                        wh_stk,
                        tot_stk,
                        min_disp,
                        max_disp,
                        min_wh,
                        max_wh,
                        frac,
                        moq,
                        lt,
                        ss,
                        tc,
                        status_str,
                        str(p.get("description") or "")
                    ])
                export_records_to_csv(out_path, headers, csv_rows, delimiter=",")

            return len(items), filepath

        def _on_done(result):
            if not is_widget_alive(self):
                return
            try:
                self.configure(cursor="")
            except Exception:
                pass
            if hasattr(self, "btn_export"):
                try:
                    self.btn_export.configure(state="normal", text=orig_btn_text)
                except Exception:
                    pass
            total_count, out_file = result
            messagebox.showinfo(
                "Export Berhasil",
                f"Berhasil mengekspor seluruh {total_count:,} data produk ke:\n{out_file}",
                parent=self
            )

        def _on_error(err):
            if not is_widget_alive(self):
                return
            try:
                self.configure(cursor="")
            except Exception:
                pass
            if hasattr(self, "btn_export"):
                try:
                    self.btn_export.configure(state="normal", text=orig_btn_text)
                except Exception:
                    pass
            messagebox.showerror(
                "Gagal Export",
                f"Terjadi kesalahan saat mengekspor data:\n{err}",
                parent=self
            )

        run_in_background(_worker, on_done=_on_done, on_error=_on_error, root=self)

    # =========================================================================
    # DOWNLOAD SAMPLE TEMPLATE (EXCEL / CSV)
    # =========================================================================
    def download_template(self, parent_dlg=None):
        filepath = filedialog.asksaveasfilename(
            parent=parent_dlg or self,
            title="Unduh Template Import Produk",
            initialfile="Template_Import_Produk.xlsx" if HAS_OPENPYXL else "Template_Import_Produk.csv",
            defaultextension=".xlsx" if HAS_OPENPYXL else ".csv",
            filetypes=[("Excel Workbook (*.xlsx)", "*.xlsx"), ("CSV UTF-8 (*.csv)", "*.csv")]
        )
        if not filepath:
            return

        headers = [
            "Kode Produk", "SKU", "Barcode", "Nama Produk", "Kategori", "Satuan",
            "Lokasi Rak", "Supplier Utama", "Harga Beli (HPP)", "Harga Jual",
            "Min. Stok Display", "Maks. Stok Display", "Min. Stok Gudang", "Maks. Stok Gudang",
            "Stok Awal", "Kelipatan Order", "Min. Order (MOQ)", "Lead Time (Hari)",
            "Safety Stock (Hari)", "Target Coverage (Hari)", "Status", "Deskripsi"
        ]
        samples = [
            ["", "IDM-GRG-85", "8991001100110", "Indomie Goreng Spesial 85g", "Makanan & Snack", "PCS", "RAK-SNACK-01", "PT Indomarco", 2800, 3500, 10, 50, 20, 200, 50, 40, 1, 3, 3, 14, "Aktif", "Mie instan goreng"],
            ["", "ULT-CKL-250", "8992002200220", "Ultra Milk Cokelat 250ml", "Minuman & Juice", "BTL", "RAK-DRINK-02", "PT Ultrajaya", 5500, 7000, 10, 40, 24, 120, 30, 24, 1, 2, 3, 14, "Aktif", "Susu UHT cokelat"],
            ["", "BIM-GRG-2L", "8993003300330", "Minyak Goreng Bimoli 2L", "Sembako & Dapur", "POUCH", "RAK-SMBAKO-01", "PT Salim Ivomas", 32000, 38000, 5, 20, 10, 50, 15, 6, 1, 4, 3, 14, "Aktif", "Minyak goreng pouch 2L"],
            ["", "LFB-TTL-85", "8994004400440", "Sabun Lifebuoy Total 10 85g", "Perawatan Tubuh", "PCS", "RAK-SABUN-03", "PT Unilever", 3500, 4500, 12, 60, 24, 144, 40, 72, 1, 3, 3, 14, "Aktif", "Sabun mandi batangan"],
        ]

        try:
            if filepath.lower().endswith(".xlsx") and HAS_OPENPYXL:
                openpyxl, Font, PatternFill, Alignment, _Border, _Side, get_column_letter = load_openpyxl()
                wb = openpyxl.Workbook()
                ws = wb.active
                ws.title = "Template Import"
                ws.freeze_panes = "A2"

                ws.append(headers)
                header_fill = PatternFill(start_color="16A34A", end_color="16A34A", fill_type="solid")
                header_font = Font(name="Segoe UI", size=10, bold=True, color="FFFFFF")

                for col_idx in range(1, len(headers) + 1):
                    cell = ws.cell(row=1, column=col_idx)
                    cell.fill = header_fill
                    cell.font = header_font
                    cell.alignment = Alignment(horizontal="center", vertical="center")

                align_center = Alignment(horizontal="center", vertical="center")
                num_curr = "#,##0"

                for row_idx, row in enumerate(samples, 2):
                    ws.append(sanitize_excel_row(row))
                    ws.cell(row_idx, 1).alignment = align_center
                    ws.cell(row_idx, 1).number_format = "@"
                    ws.cell(row_idx, 2).alignment = align_center
                    ws.cell(row_idx, 2).number_format = "@"
                    ws.cell(row_idx, 3).alignment = align_center
                    ws.cell(row_idx, 3).number_format = "@"
                    ws.cell(row_idx, 6).alignment = align_center
                    ws.cell(row_idx, 7).alignment = align_center

                    ws.cell(row_idx, 9).number_format = num_curr
                    ws.cell(row_idx, 10).number_format = num_curr

                    for c in range(11, 21):
                        ws.cell(row_idx, c).number_format = num_curr

                    ws.cell(row_idx, 21).alignment = align_center

                for col in ws.columns:
                    col_letter = openpyxl.utils.get_column_letter(col[0].column)
                    max_len = max(len(str(cell.value or '')) for cell in col)
                    ws.column_dimensions[col_letter].width = max(max_len + 4, 13)

                wb.save(filepath)
            else:
                if filepath.lower().endswith(".xlsx"):
                    filepath = filepath[:-5] + ".csv"

                export_records_to_csv(
                    filepath,
                    headers,
                    [[row[0], row[1], f"'{row[2]}"] + row[3:] for row in samples],
                    delimiter=",",
                )

            messagebox.showinfo(
                "Template Berhasil Disimpan",
                f"Template import contoh berhasil disimpan ke:\n{filepath}\n\nSilakan isi data produk sesuai kolom yang tersedia lalu gunakan tombol 'Pilih File' pada dialog Import.",
                parent=parent_dlg or self
            )
        except Exception as e:
            messagebox.showerror("Gagal Simpan Template", f"Terjadi kesalahan saat menyimpan template: {e}", parent=parent_dlg or self)

    # =========================================================================
    # IMPORT PRODUCTS DIALOG (EXCEL / CSV)
    # =========================================================================
    def open_import_dialog(self):
        """Modern StandardModal: Dialog Import Data Master Produk (Excel / CSV)."""
        dlg = StandardModal(
            self,
            title="Import Data Master Produk (Excel / CSV)",
            width=920,
            height=640,
            icon_symbol="",
            resizable=True
        )

        btn_exec = create_btn_primary(
            dlg.bottom_bar, text="Eksekusi Import Produk", size="sm"
        )
        btn_exec.configure(state="disabled")
        btn_exec.pack(side="right", padx=(0, 8))

        parsed_data = []

        card = tk.Frame(dlg.card_container, bg=BG_MODAL_CARD, padx=SP_16, pady=12)
        card.pack(fill="both", expand=True)

        # File Selection & Template Bar
        ctrl_frame = tk.Frame(card, bg=BG_MODAL_CANVAS, padx=12, pady=8, relief="flat", bd=0, highlightthickness=1, highlightbackground=BORDER_DEFAULT)
        ctrl_frame.pack(fill="x", pady=(0, 8))

        btn_pick = create_btn_secondary(
            ctrl_frame, text="Pilih File Excel / CSV...", size="sm"
        )
        btn_pick.pack(side="left", padx=(0, 8))

        btn_dl = create_btn_secondary(
            ctrl_frame, text="Unduh Template Contoh", size="sm",
            command=lambda: self.download_template(dlg)
        )
        btn_dl.pack(side="left", padx=(0, 8))

        lbl_file_info = tk.Label(ctrl_frame, text="Belum ada file yang dipilih", font=FONT_MICRO, fg=TEXT_MUTED, bg=BG_MODAL_CANVAS)
        lbl_file_info.pack(side="left", padx=4)

        # Preview Table Section
        tk.Label(card, text="Preview Data Terdeteksi:", font=FONT_LABEL, fg=TEXT_MUTED, bg=BG_SURFACE_CARD).pack(anchor="w", pady=(0, 4))

        preview_box = tk.Frame(card, bg=BG_SURFACE_CARD)
        preview_box.pack(fill="both", expand=True, pady=(0, 8))

        prev_cols = ("no", "code", "sku", "barcode", "name", "category", "unit", "rack", "supplier", "buy_price", "sell_price", "min_stock", "max_stock", "init_stock")
        tree_prev = ttk.Treeview(preview_box, columns=prev_cols, show="headings", selectmode="browse", height=9)
        tree_prev.heading("no", text="No.")
        tree_prev.heading("code", text="Kode")
        tree_prev.heading("sku", text="SKU")
        tree_prev.heading("barcode", text="Barcode")
        tree_prev.heading("name", text="Nama Produk")
        tree_prev.heading("category", text="Kategori")
        tree_prev.heading("unit", text="Satuan")
        tree_prev.heading("rack", text="Lokasi Rak")
        tree_prev.heading("supplier", text="Supplier Utama")
        tree_prev.heading("buy_price", text="Harga Beli")
        tree_prev.heading("sell_price", text="Harga Jual")
        tree_prev.heading("min_stock", text="Min Gdg")
        tree_prev.heading("max_stock", text="Maks Gdg")
        tree_prev.heading("init_stock", text="Stok Awal")

        tree_prev.column("no", width=35, anchor="center")
        tree_prev.column("code", width=65, anchor="center")
        tree_prev.column("sku", width=75, anchor="w")
        tree_prev.column("barcode", width=105, anchor="w")
        tree_prev.column("name", width=160, anchor="w")
        tree_prev.column("category", width=95, anchor="w")
        tree_prev.column("unit", width=45, anchor="center")
        tree_prev.column("rack", width=80, anchor="w")
        tree_prev.column("supplier", width=105, anchor="w")
        tree_prev.column("buy_price", width=80, anchor="e")
        tree_prev.column("sell_price", width=80, anchor="e")
        tree_prev.column("min_stock", width=55, anchor="e")
        tree_prev.column("max_stock", width=55, anchor="e")
        tree_prev.column("init_stock", width=55, anchor="e")

        scroll_prev_y = ttk.Scrollbar(preview_box, orient="vertical", command=tree_prev.yview)
        scroll_prev_x = ttk.Scrollbar(preview_box, orient="horizontal", command=tree_prev.xview)
        tree_prev.configure(yscrollcommand=scroll_prev_y.set, xscrollcommand=scroll_prev_x.set)
        setup_treeview_zebra_striping(tree_prev)

        scroll_prev_x.pack(side="bottom", fill="x")
        tree_prev.pack(side="left", fill="both", expand=True)
        scroll_prev_y.pack(side="right", fill="y")

        lbl_summary = tk.Label(card, text="Silakan pilih file Excel (.xlsx) atau CSV (.csv) untuk memulai.", font=FONT_BODY, fg=TEXT_MUTED, bg=BG_MODAL_CARD)
        lbl_summary.pack(anchor="w", pady=(0, 0))

        lbl_loading = tk.Label(card, text="", font=FONT_LABEL, fg=COLOR_YELLOW, bg=BG_MODAL_CARD)
        lbl_loading.pack(anchor="w", pady=(0, 0))

        def _pick_file():
            nonlocal parsed_data
            fp = filedialog.askopenfilename(
                parent=dlg,
                title="Pilih File Excel / CSV Master Produk",
                filetypes=[("Semua Format Didukung", "*.xlsx;*.csv"), ("Excel Workbook (*.xlsx)", "*.xlsx"), ("CSV UTF-8 (*.csv)", "*.csv")]
            )
            if not fp:
                return

            btn_pick.configure(state="disabled")
            btn_exec.configure(state="disabled")
            lbl_loading.configure(text="Membaca dan memvalidasi file...", fg=COLOR_YELLOW)

            def _parse_worker():
                raw_rows = []
                if fp.lower().endswith(".xlsx"):
                    if not HAS_OPENPYXL:
                        raise Exception("Modul 'openpyxl' belum terpasang di environment Python untuk membaca file .xlsx.\n\nSilakan pilih file dengan format .CSV (dapat disimpan dari Excel: Save As -> CSV UTF-8) atau jalankan 'pip install openpyxl' di terminal.")
                    openpyxl, *_ = load_openpyxl()
                    wb = openpyxl.load_workbook(fp, data_only=True)
                    ws = wb.active
                    all_rows = list(ws.iter_rows(values_only=True))
                    if not all_rows or len(all_rows) < 2:
                        raise Exception("File Excel kosong atau tidak memiliki baris data!")

                    headers = [str(h or "").strip().lower() for h in all_rows[0]]
                    for r in all_rows[1:]:
                        if not any(r):
                            continue
                        row_dict = {}
                        for idx, h in enumerate(headers):
                            if idx < len(r):
                                row_dict[h] = r[idx]
                        raw_rows.append(row_dict)
                else:
                    # CSV Reader
                    with open(fp, "r", encoding="utf-8-sig", errors="replace") as f:
                        sample = f.read(2048)
                        f.seek(0)
                        delim = ";" if ";" in sample and "," not in sample else ","
                        reader = csv.DictReader(f, delimiter=delim)
                        for r in reader:
                            if not any(r.values()):
                                continue
                            clean_r = {str(k or "").strip().lower(): v for k, v in r.items()}
                            raw_rows.append(clean_r)

                def _parse_num(v, default=0.0):
                    if v is None or v == "":
                        return default
                    try:
                        return parse_rupiah_input(v)
                    except Exception:
                        return default

                items_parsed = []
                for r in raw_rows:
                    bc = r.get("barcode") or r.get("kode barcode") or r.get("kode_barcode") or ""
                    bc = str(bc).strip().lstrip("'")

                    sku = r.get("sku") or r.get("kode barang") or r.get("kode_barang") or bc
                    sku = str(sku).strip()

                    code = r.get("kode produk") or r.get("kode_produk") or r.get("kode") or r.get("code") or ""
                    code = str(code).strip()

                    name = r.get("nama produk") or r.get("nama_produk") or r.get("nama") or r.get("name") or ""
                    name = str(name).strip()

                    cat = r.get("kategori") or r.get("category") or r.get("kategori produk") or ""
                    cat = str(cat).strip()

                    unit = r.get("satuan") or r.get("unit") or "PCS"
                    unit = str(unit).strip().upper() or "PCS"

                    rack = r.get("lokasi rak") or r.get("lokasi_rak") or r.get("rak") or r.get("rack") or ""
                    rack = str(rack).strip()

                    supp = r.get("supplier utama") or r.get("supplier") or r.get("supplier_name") or r.get("vendor") or ""
                    supp = str(supp).strip()

                    buy_p = _parse_num(
                        r.get("harga beli (hpp)") or r.get("harga beli") or r.get("harga_beli") or r.get("buy_price") or r.get("hpp") or 0
                    )
                    sell_p = _parse_num(
                        r.get("harga jual") or r.get("harga_jual") or r.get("sell_price") or 0
                    )

                    min_disp = int(_parse_num(
                        r.get("min. stok display") or r.get("min display") or r.get("min_display_stock") or r.get("min display stock") or 5,
                        default=5
                    ))
                    max_disp = int(_parse_num(
                        r.get("maks. stok display") or r.get("maks display") or r.get("max display") or r.get("max_display_stock") or 50,
                        default=50
                    ))

                    min_wh = int(_parse_num(
                        r.get("min. stok gudang") or r.get("min gudang") or r.get("min stok") or r.get("min_stok") or r.get("min_warehouse_stock") or 10,
                        default=10
                    ))
                    max_wh = int(_parse_num(
                        r.get("maks. stok gudang") or r.get("maks gudang") or r.get("max gudang") or r.get("maks stok") or r.get("max_stok") or r.get("max_warehouse_stock") or 100,
                        default=100
                    ))

                    init_stk = round(float(_parse_num(
                        r.get("stok awal") or r.get("stok_awal") or r.get("total stok fisik") or r.get("total stok") or r.get("initial stock") or r.get("stok") or 0,
                        default=0
                    )), 3)

                    order_frac = max(1, int(_parse_num(
                        r.get("kelipatan order") or r.get("order fraction") or r.get("order_fraction") or r.get("fraction") or 1,
                        default=1
                    )))
                    moq = max(1, int(_parse_num(
                        r.get("min. order (moq)") or r.get("min order") or r.get("min_order_qty") or r.get("moq") or 1,
                        default=1
                    )))
                    lead_time = max(1, int(_parse_num(
                        r.get("lead time (hari)") or r.get("lead time") or r.get("lead_time_days") or 3,
                        default=3
                    )))
                    safety_stk = max(1, int(_parse_num(
                        r.get("safety stock (hari)") or r.get("safety stock") or r.get("safety_stock_days") or 3,
                        default=3
                    )))
                    target_cov = max(1, int(_parse_num(
                        r.get("target coverage (hari)") or r.get("target coverage") or r.get("target_coverage_days") or 14,
                        default=14
                    )))

                    status_val = str(r.get("status") or r.get("is_active") or "Aktif").strip()
                    is_active = status_val.lower() not in ("nonaktif", "false", "0", "tidak aktif", "inactive")

                    desc = str(r.get("deskripsi") or r.get("description") or r.get("keterangan") or "").strip()

                    if bc or name:
                        item_dict = {
                            "barcode": bc,
                            "name": name,
                        }
                        if sku: item_dict["sku"] = sku
                        if code: item_dict["code"] = code
                        if cat: item_dict["category_name"] = cat
                        if unit: item_dict["unit"] = unit
                        if rack: item_dict["rack_code"] = rack
                        if supp: item_dict["supplier_name"] = supp

                        # Hanya sertakan field bila kolomnya benar-benar ada dalam file
                        if any(k in r for k in ["harga beli (hpp)", "harga beli", "harga_beli", "buy_price", "hpp"]):
                            item_dict["buy_price"] = buy_p
                        if any(k in r for k in ["harga jual", "harga_jual", "sell_price"]):
                            item_dict["sell_price"] = sell_p

                        if any(k in r for k in ["min. stok display", "min display", "min_display_stock", "min display stock"]):
                            item_dict["min_display_stock"] = min_disp
                        if any(k in r for k in ["maks. stok display", "maks display", "max display", "max_display_stock"]):
                            item_dict["max_display_stock"] = max_disp
                        if any(k in r for k in ["min. stok gudang", "min gudang", "min stok", "min_stok", "min_warehouse_stock"]):
                            item_dict["min_warehouse_stock"] = min_wh
                            item_dict["min_stock"] = min_wh
                        if any(k in r for k in ["maks. stok gudang", "maks gudang", "max gudang", "maks stok", "max_stok", "max_warehouse_stock"]):
                            item_dict["max_warehouse_stock"] = max_wh
                            item_dict["max_stock"] = max_wh

                        if any(k in r for k in ["stok awal", "stok_awal", "total stok fisik", "total stok", "initial stock", "stok"]):
                            item_dict["initial_stock"] = init_stk

                        if any(k in r for k in ["kelipatan order", "order fraction", "order_fraction", "fraction"]):
                            item_dict["order_fraction"] = order_frac
                        if any(k in r for k in ["min. order (moq)", "min order", "min_order_qty", "moq"]):
                            item_dict["min_order_qty"] = moq
                        if any(k in r for k in ["lead time (hari)", "lead time", "lead_time_days"]):
                            item_dict["lead_time_days"] = lead_time
                        if any(k in r for k in ["safety stock (hari)", "safety stock", "safety_stock_days"]):
                            item_dict["safety_stock_days"] = safety_stk
                        if any(k in r for k in ["target coverage (hari)", "target coverage", "target_coverage_days"]):
                            item_dict["target_coverage_days"] = target_cov

                        if any(k in r for k in ["status", "is_active"]):
                            item_dict["is_active"] = is_active

                        if any(k in r for k in ["deskripsi", "description", "keterangan"]):
                            item_dict["description"] = desc

                        items_parsed.append(item_dict)
                return items_parsed

            def _on_parse_done(items_parsed):
                nonlocal parsed_data
                if not is_widget_alive(dlg):
                    return
                btn_pick.configure(state="normal")
                lbl_loading.configure(text="")
                parsed_data = items_parsed or []

                for row in tree_prev.get_children():
                    tree_prev.delete(row)

                for idx, p in enumerate(parsed_data[:100]):
                    tree_prev.insert("", "end", values=(
                        idx + 1,
                        p.get("code") or "-",
                        p.get("sku") or "-",
                        p.get("barcode") or "-",
                        p.get("name") or "-",
                        p.get("category_name") or "-",
                        p.get("unit") or "-",
                        p.get("rack_code") or "-",
                        p.get("supplier_name") or "-",
                        format_rupiah(p.get("buy_price") or 0),
                        format_rupiah(p.get("sell_price") or 0),
                        p.get("min_warehouse_stock", "-"),
                        p.get("max_warehouse_stock", "-"),
                        p.get("initial_stock", 0)
                    ))

                filename = fp.split("/")[-1].split("\\")[-1]
                lbl_file_info.configure(text=f"{filename} ({len(parsed_data)} baris)")
                lbl_summary.configure(
                    text=f"Siap mengimport {len(parsed_data)} produk. Produk baru akan didaftarkan, produk lama hanya diperbarui kolom yang ada.",
                    fg=COLOR_GREEN
                )
                btn_exec.configure(
                    state="normal" if parsed_data else "disabled",
                    text=f"Eksekusi Import ({len(parsed_data)} Produk)" if parsed_data else "Eksekusi Import Produk",
                )

            def _on_parse_err(e):
                nonlocal parsed_data
                if not is_widget_alive(dlg):
                    return
                btn_pick.configure(state="normal")
                lbl_loading.configure(text="")
                parsed_data = []
                btn_exec.configure(state="disabled")
                messagebox.showerror("Gagal Membaca File", f"Gagal memproses file:\n{e}", parent=dlg)

            run_in_background(_parse_worker, on_done=_on_parse_done, on_error=_on_parse_err, root=dlg)

        btn_pick.configure(command=_pick_file)

        def _execute_import():
            if not parsed_data:
                return

            if not messagebox.askyesno(
                "Konfirmasi Eksekusi Import",
                f"Anda akan mengimpor {len(parsed_data)} baris produk ke database cabang ini.\n\n"
                f"• Produk baru akan didaftarkan.\n"
                f"• Produk yang sudah terdaftar hanya akan diperbarui pada kolom yang ada di file (update parsial).\n"
                f"• Pengaturan yang tidak ada di berkas (status aktif, ambang batas stok, dll.) akan tetap terjaga.\n\n"
                f"Lanjutkan proses import?",
                parent=dlg
            ):
                return

            # Cek margin minus
            neg_margin_count = sum(
                1 for p in parsed_data
                if p.get("buy_price") is not None and p.get("sell_price") is not None
                and float(p["sell_price"]) < float(p["buy_price"]) and float(p["sell_price"]) > 0
            )
            allow_neg = False
            if neg_margin_count > 0:
                if not messagebox.askyesno(
                    "Peringatan Margin Minus",
                    f"Ditemukan {neg_margin_count} produk dengan harga jual lebih rendah dari harga beli/HPP.\n\n"
                    f"Apakah Anda menyetujui impor dengan margin minus untuk produk tersebut?",
                    parent=dlg
                ):
                    return
                allow_neg = True

            btn_exec.configure(state="disabled", text="Sedang Mengimport...")
            btn_pick.configure(state="disabled")
            lbl_loading.configure(text=f"Sedang memproses {len(parsed_data)} produk ke database...")

            store_id = client_config.get("store_id", 1)

            def _task():
                return api_client.bulk_import_products(parsed_data, store_id=store_id, allow_negative_margin=allow_neg)

            def _on_done(res):
                if not dlg.winfo_exists():
                    return
                created = res.get("created_count", 0)
                updated = res.get("updated_count", 0)
                errors = res.get("errors", [])

                err_msg = ""
                if errors:
                    err_msg = "\n\nCatatan Peringatan:\n" + "\n".join(errors[:5])
                    if len(errors) > 5:
                        err_msg += f"\n... dan {len(errors) - 5} kesalahan lainnya."

                messagebox.showinfo(
                    "Import Berhasil!",
                    f"Berhasil memproses data import!\n\n"
                    f"• Produk Baru Dibuat: {created}\n"
                    f"• Produk Diperbarui: {updated}"
                    f"{err_msg}",
                    parent=dlg
                )
                dlg.close_modal()
                self.load_data()

            def _on_err(err):
                if not dlg.winfo_exists():
                    return
                lbl_loading.configure(text="")
                btn_exec.configure(state="normal", text=f"Eksekusi Import ({len(parsed_data)} Produk)")
                btn_pick.configure(state="normal")
                show_error("Gagal Import", err, parent=dlg)

            run_in_background(_task, on_done=_on_done, on_error=_on_err, root=dlg)

        btn_exec.configure(command=_execute_import)
