# shortcut: fat view file with embedded sub-dialogs, extract to dedicated sub-modules when new features are added
import os
from typing import Optional
import tkinter as tk
from tkinter import ttk, messagebox
import customtkinter as ctk
from datetime import datetime
from PIL import ImageTk

from desktop.styles import (
    BG_DARK_AMBER,
    BG_ERROR,
    BG_INFO,
    BG_INPUT_FIELD,
    BG_INPUT_MUTED,
    BG_MAIN,
    BG_MODAL_CARD,
    BG_MODAL_HEADER,
    BG_SIDEBAR_HOVER,
    BG_SIDEBAR_TEAL,
    BG_SUCCESS,
    BG_SURFACE_CARD,
    BG_WARNING,
    BORDER_DEFAULT,
    BORDER_FOCUS,
    COLOR_BLUE,
    COLOR_CYAN,
    COLOR_GREEN,
    COLOR_GREEN_HOVER,
    COLOR_PRIMARY,
    COLOR_RED,
    COLOR_YELLOW,
    COLOR_YELLOW_HOVER,
    FONT_MONO,
    FONT_PAGE_TITLE,
    TEXT_AMBER_LIGHT,
    TEXT_MUTED,
    TEXT_ON_DARK,
    TEXT_PLACEHOLDER,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
    TEXT_SUCCESS,
    TEXT_TEAL_LIGHT,
    attach_focus_lifecycle,
    center_window,
    clamp_window_geometry,
    format_rupiah,
    get_zebra_tag,
    setup_treeview_zebra_striping,
    scale_dpi,
)
from desktop.design_system import (
    FONT_PAGE_TITLE,
    FONT_SECTION,
    FONT_SUB_SECTION,
    FONT_EMPHASIS,
    FONT_BODY,
    FONT_LABEL,
    FONT_CAPTION,
    FONT_MICRO,
    build_page_container,
    build_toolbar,
    build_tree_card,
    auto_wrap_label,
    ds_search_entry,
    ds_filter_label,
    ds_filter_combobox,
)
from desktop.spacing import (
    SP_2,
    SP_4,
    SP_8,
    SP_12,
    SP_16,
    SP_24,
)
from desktop.api_client import api_client, run_in_background
from desktop.config import client_config
from desktop.locale_id import format_qty_display
from desktop.views.button_helper import (
    create_btn_primary,
    create_btn_success,
    create_btn_danger,
    create_btn_secondary,
    create_btn_warning,
    create_btn_outline,
    create_btn_save,
    create_btn_cancel,
)
from desktop.views.modal_helper import StandardModal, attach_toplevel_close_restore, show_error
from desktop.views.pagination_helper import TablePaginator
from desktop.views.view_mixins import SearchDebounceMixin

def _has_perm(widget_or_app, perms) -> bool:
    app = getattr(widget_or_app, "main_app", widget_or_app)
    return not hasattr(app, "has_permission") or bool(app.has_permission(perms))

def _format_kkso_scope(session_data: Optional[dict], short: bool = False) -> str:
    """Format label cakupan KKSO secara seragam untuk banner, dialog, berita acara, dan riwayat."""
    if not session_data:
        return "Full Store" if short else "Seluruh Stok Toko"
    op_type = session_data.get("opname_type")
    if op_type == "BY_RACK":
        return f"Rak: {session_data.get('target_rack_name') or '-'}"
    if op_type == "BY_CATEGORY":
        return f"Kategori: {session_data.get('target_category_name') or '-'}"
    return "Full Store" if short else "Seluruh Stok Toko (Full Store)"


def _format_kkso_item_sources(it: dict) -> tuple[str, str]:
    """Ringkas label perangkat & petugas dari hitungan Gudang dan Display."""
    wh_dev, wh_by = it.get("wh_counted_device"), it.get("wh_counted_by")
    disp_dev, disp_by = it.get("disp_counted_device"), it.get("disp_counted_by")
    if wh_dev and disp_dev:
        dev_str = wh_dev if wh_dev == disp_dev else f"Gdg:{wh_dev} | Dsp:{disp_dev}"
    elif wh_dev or disp_dev:
        dev_str = f"Gdg:{wh_dev}" if wh_dev else f"Dsp:{disp_dev}"
    else:
        dev_str = it.get("counted_device") or "-"

    if wh_by and disp_by:
        by_str = wh_by if wh_by == disp_by else f"Gdg:{wh_by} | Dsp:{disp_by}"
    elif wh_by or disp_by:
        by_str = f"Gdg:{wh_by}" if wh_by else f"Dsp:{disp_by}"
    else:
        by_str = it.get("counted_by") or "-"
    return dev_str, by_str


class InventoryView(SearchDebounceMixin, tk.Frame):
    def __init__(self, parent, main_app, compact: bool = True):
        super().__init__(parent, bg=BG_MAIN)
        self.main_app = main_app
        self.compact = compact
        self.products = []
        self.categories = []
        self.page_items = []
        self.products_total = 0
        self.racks = []
        self.active_kkso = None

        self._build_ui()

    def _build_ui(self):
        self.container = build_page_container(self)

        # 1. Active KKSO Banner Card (Compact)
        self.kkso_banner_frame = ctk.CTkFrame(
            self.container, fg_color=BG_SIDEBAR_TEAL, corner_radius=6, border_width=1, border_color=COLOR_PRIMARY
        )
        self.lbl_kkso_banner = tk.Label(
            self.kkso_banner_frame, text="", font=FONT_EMPHASIS, fg=TEXT_TEAL_LIGHT, bg=BG_SIDEBAR_TEAL
        )
        self.lbl_kkso_banner.pack(side="left", padx=SP_12, pady=4)

        self.btn_kkso_count = create_btn_warning(
            self.kkso_banner_frame, text="Input Fisik KKSO", command=self.open_active_kkso_count
        )
        self.btn_kkso_count.pack(side="right", padx=(4, 8), pady=4)

        self.btn_kkso_reconcile = create_btn_success(
            self.kkso_banner_frame, text="Rekonsiliasi & Finalisasi", command=self.open_active_kkso_reconciliation
        )
        self.btn_kkso_reconcile.pack(side="right", padx=4, pady=4)

        self.btn_kkso_cancel = create_btn_danger(
            self.kkso_banner_frame, text="Batalkan KKSO", command=self._cancel_active_kkso
        )
        self.btn_kkso_cancel.pack(side="right", padx=4, pady=4)

        # 2. Low stock alert banner (Compact)
        self.banner_frame = ctk.CTkFrame(
            self.container, fg_color=BG_DARK_AMBER, corner_radius=6, border_width=1, border_color=COLOR_YELLOW_HOVER
        )
        self.lbl_banner = tk.Label(
            self.banner_frame, text="", font=FONT_EMPHASIS, fg=TEXT_AMBER_LIGHT, bg=BG_DARK_AMBER
        )
        self.lbl_banner.pack(side="left", padx=SP_12, pady=4)

        # 3. Single Unified Control Toolbar Card
        unified_card, u_inner = build_toolbar(self.container)

        # Row 1: Title & Action SO/KKSO Buttons
        r1 = tk.Frame(u_inner, bg=BG_SURFACE_CARD)
        r1.pack(fill="x", pady=(0, 6))

        title_box = tk.Frame(r1, bg=BG_SURFACE_CARD)
        title_box.pack(side="left", anchor="w")

        tk.Label(
            title_box, text="DAFTAR PRODUK & POSISI STOK",
            font=FONT_SUB_SECTION, fg=COLOR_CYAN, bg=BG_SURFACE_CARD
        ).pack(anchor="w")

        tk.Label(
            title_box, text="Ringkasan Stok Gudang/Display, Nilai Aset Persediaan & Status Reorder",
            font=FONT_CAPTION, fg=TEXT_MUTED, bg=BG_SURFACE_CARD
        ).pack(anchor="w")

        # Row 1 Actions on Right (PACK FIRST on right to guarantee layout on narrow screens)
        # 1. Segarkan Data
        self.btn_ref = create_btn_secondary(
            r1, text="Segarkan" if self.compact else "Segarkan Data", size="filter", command=lambda: self.load_data(reset_page=False, reload_metadata=True)
        )
        self.btn_ref.pack(side="right", padx=(4, 0))

        # 2. Koreksi Stok
        self.btn_so_single = create_btn_warning(
            r1, text="Koreksi Stok" if self.compact else "Koreksi Stok Satuan", size="sm", command=self.open_stock_opname_dialog
        )
        self.btn_so_single.pack(side="right", padx=4)
        self.btn_so_single.configure(state="disabled")

        # 3. KKSO
        self.btn_kkso_start = create_btn_primary(
            r1, text="KKSO" if self.compact else "Kertas Kerja SO (KKSO)", size="sm", command=self.handle_kkso_button,
            padx=scale_dpi(14)
        )
        self.btn_kkso_start.pack(side="right", padx=4)

        # Row 2: Search, Category Filter, Rack Filter, Reset, and Live Count
        r2 = tk.Frame(u_inner, bg=BG_SURFACE_CARD)
        r2.pack(fill="x")

        ds_filter_label(r2, text="Cari:").pack(side="left", padx=(2, 4))
        self.ent_search = ds_search_entry(
            r2, placeholder="Filter nama/barcode...", width=160,
            on_change=lambda e: self._debounce_search(lambda: self.load_data(reset_page=True), delay_ms=350)
        )
        self.ent_search.pack(side="left", padx=(0, 8))

        ds_filter_label(r2, text="Kategori:").pack(side="left", padx=(0, 4))
        self.cb_category = ds_filter_combobox(
            r2, values=["Semua Kategori"], width=15,
            on_select=lambda: self.load_data(reset_page=True)
        )
        self.cb_category.current(0)
        self.cb_category.pack(side="left", padx=(0, 8))

        ds_filter_label(r2, text="Rak:").pack(side="left", padx=(0, 4))
        self.cb_rack = ds_filter_combobox(
            r2, values=["Semua Rak"], width=15,
            on_select=lambda: self.load_data(reset_page=True)
        )
        self.cb_rack.current(0)
        self.cb_rack.pack(side="left", padx=(0, 8))

        self.btn_reset_filter = create_btn_secondary(
            r2, text="Reset" if self.compact else "Reset Filter", size="filter",
            command=self._reset_filters
        )
        self.btn_reset_filter.pack(side="left", padx=(0, 6))

        self.lbl_filter_count = tk.Label(
            r2, text="0 produk", font=FONT_LABEL, fg=COLOR_CYAN, bg=BG_SURFACE_CARD
        )
        self.lbl_filter_count.pack(side="right", padx=2)

        # 4. Inventory Table Card
        table_card, table_box = build_tree_card(self.container)

        self.paginator = TablePaginator(table_card, lambda: self.load_data(reset_page=False), page_size=25, bg=BG_SURFACE_CARD, fg=TEXT_PRIMARY, compact=self.compact)
        self.paginator.pack(fill="x", side="bottom", padx=12, pady=(0, 6), before=table_box)

        cols = ("no", "barcode", "name", "category", "supplier", "buy_price", "sell_price", "stock_warehouse", "stock_display", "total_stock", "min_stock", "asset_value", "status")
        self.tree = ttk.Treeview(table_box, columns=cols, show="headings", selectmode="browse", height=10)
        self.tree.heading("no", text="No.")
        self.tree.heading("barcode", text="Barcode / SKU")
        self.tree.heading("name", text="Nama Produk")
        self.tree.heading("category", text="Kategori")
        self.tree.heading("supplier", text="Supplier")
        self.tree.heading("buy_price", text="Harga Beli")
        self.tree.heading("sell_price", text="Harga Jual")
        self.tree.heading("stock_warehouse", text="Stok Gudang")
        self.tree.heading("stock_display", text="Stok Display")
        self.tree.heading("total_stock", text="Total Stok")
        self.tree.heading("min_stock", text="Stok Min.")
        self.tree.heading("asset_value", text="Nilai Aset")
        self.tree.heading("status", text="Status")

        self.tree.column("no", width=35, minwidth=30, anchor="center", stretch=False)
        self.tree.column("barcode", width=120, minwidth=100, anchor="w", stretch=False)
        self.tree.column("name", width=260, minwidth=180, anchor="w", stretch=True)
        self.tree.column("category", width=110, minwidth=90, anchor="w", stretch=False)
        self.tree.column("supplier", width=110, minwidth=90, anchor="w", stretch=False)
        self.tree.column("buy_price", width=95, minwidth=80, anchor="e", stretch=False)
        self.tree.column("sell_price", width=95, minwidth=80, anchor="e", stretch=False)
        self.tree.column("stock_warehouse", width=80, minwidth=70, anchor="center", stretch=False)
        self.tree.column("stock_display", width=80, minwidth=70, anchor="center", stretch=False)
        self.tree.column("total_stock", width=75, minwidth=65, anchor="center", stretch=False)
        self.tree.column("min_stock", width=70, minwidth=60, anchor="center", stretch=False)
        self.tree.column("asset_value", width=110, minwidth=95, anchor="e", stretch=False)
        self.tree.column("status", width=100, minwidth=85, anchor="center", stretch=False)

        scroll_y = ttk.Scrollbar(table_box, orient="vertical", command=self.tree.yview)
        scroll_x = ttk.Scrollbar(table_box, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=scroll_y.set, xscrollcommand=scroll_x.set)
        setup_treeview_zebra_striping(self.tree)

        # Scrollbars must be packed BEFORE tree to ensure proper allocation
        scroll_y.pack(side="right", fill="y")
        scroll_x.pack(side="bottom", fill="x")
        self.tree.pack(side="left", fill="both", expand=True)
        self.tree.bind("<Double-1>", lambda e: self._open_stock_card_dialog(product_id=int(sel[0]) if (sel := self.tree.selection()) else None))
        self.tree.bind("<Return>", lambda e: self._open_stock_card_dialog(product_id=int(sel[0]) if (sel := self.tree.selection()) else None))
        self.tree.bind("<<TreeviewSelect>>", self._on_tree_selection_changed)
        self._apply_button_permissions()

    def set_compact_mode(self, compact: bool):
        """Mengatur mode ringkas (compact) untuk tombol toolbar dan paginator."""
        self.compact = compact
        if hasattr(self, "btn_ref"):
            self.btn_ref.configure(text="Segarkan" if compact else "Segarkan Data")
        if hasattr(self, "btn_so_single"):
            self.btn_so_single.configure(text="Koreksi Stok" if compact else "Koreksi Stok Satuan")
        if hasattr(self, "btn_kkso_start"):
            self.btn_kkso_start.configure(text="KKSO" if compact else "Kertas Kerja SO (KKSO)")
        if hasattr(self, "btn_reset_filter"):
            self.btn_reset_filter.configure(text="Reset" if compact else "Reset Filter")
        if hasattr(self, "paginator") and hasattr(self.paginator, "compact"):
            self.paginator.compact = compact

    def _apply_button_permissions(self):
        if hasattr(self, "btn_kkso_count"):
            self.btn_kkso_count.configure(state="normal" if _has_perm(self.main_app, "inventory_opname_count") else "disabled")
        if hasattr(self, "btn_kkso_reconcile"):
            self.btn_kkso_reconcile.configure(
                state="normal" if _has_perm(self.main_app, ["inventory_opname_finalize", "inventory_opname_count"]) else "disabled"
            )
        if hasattr(self, "btn_kkso_cancel"):
            self.btn_kkso_cancel.configure(state="normal" if _has_perm(self.main_app, "inventory_opname_cancel") else "disabled")
        if hasattr(self, "btn_kkso_start"):
            req = "inventory_opname_count" if self.active_kkso else "inventory_opname_start"
            self.btn_kkso_start.configure(state="normal" if _has_perm(self.main_app, req) else "disabled")

    def _on_tree_selection_changed(self, event=None):
        can_adjust = bool(self.tree.selection()) and _has_perm(self.main_app, "inventory_opname_finalize")
        st = "normal" if can_adjust else "disabled"
        if hasattr(self, "btn_so_single"):
            self.btn_so_single.configure(state=st)

    def load_data(self, reset_page=True, reload_metadata=False):
        store_id = client_config.get("store_id", 1)

        if reset_page:
            self.paginator.current_page = 1
        self.paginator.set_loading(True)

        q = self.ent_search.get().strip()
        sel_cat = self.cb_category.get() if hasattr(self, "cb_category") else "Semua Kategori"
        cat_id = next((c["id"] for c in self.categories if c.get("name") == sel_cat), None) if sel_cat != "Semua Kategori" else None
        sel_rack = self.cb_rack.get() if hasattr(self, "cb_rack") else "Semua Rak"
        rack_id = next((r["id"] for r in self.racks if r.get("name") == sel_rack), None) if sel_rack != "Semua Rak" else None
        page = self.paginator.current_page
        eff_limit = None if self.paginator.current_page_size_str == "Semua" else self.paginator.page_size
        need_meta = reload_metadata or not getattr(self, "categories", None) or not getattr(self, "racks", None)

        def _fetch():
            prods_res = api_client.get_products(
                store_id=store_id, query=q or None, category_id=cat_id, rack_id=rack_id,
                page=page, limit=eff_limit, include_forecasting=False
            ) or {}
            alert_count = None
            if need_meta:
                try:
                    alert_res = api_client.get_low_stock_alerts(store_id=store_id, count_only=True)
                    if isinstance(alert_res, dict):
                        alert_count = alert_res.get("count", 0)
                    elif isinstance(alert_res, list):
                        alert_count = len(alert_res)
                except Exception:
                    alert_count = 0
            try:
                active_kkso_res = api_client.get_active_stock_opname(store_id=store_id)
                active_kkso = active_kkso_res.get("active_session") if active_kkso_res else None
            except Exception:
                active_kkso = None
            racks = None
            cats = None
            if need_meta:
                try:
                    racks = api_client.get_racks(store_id=store_id) or []
                except Exception:
                    racks = []
                try:
                    cats = api_client.get_categories() or []
                except Exception:
                    cats = []
            return {"prods": prods_res, "alert_count": alert_count, "active_kkso": active_kkso, "racks": racks, "categories": cats}

        def _update_ui(data):
            if not data or not self.winfo_exists():
                return
            prods_res = data.get("prods") or {}
            if isinstance(prods_res, dict):
                self.page_items = prods_res.get("items") or []
                self.products_total = prods_res.get("total_count") or len(self.page_items)
            elif isinstance(prods_res, list):
                self.page_items = prods_res
                self.products_total = len(self.page_items)
            else:
                self.page_items = []
                self.products_total = 0
            self.products = self.page_items
            if data.get("racks") is not None:
                self.racks = data["racks"]
            if data.get("categories") is not None:
                self.categories = data["categories"]
                self._update_filter_combos()
            self.active_kkso = data.get("active_kkso")
            self.paginator.set_loading(False)
            self._render_table()

            # Render KKSO Banner
            self._apply_button_permissions()
            kk = self.active_kkso
            if kk:
                target_str = _format_kkso_scope(kk)
                if kk.get("warehouse_count_status", "IN_PROGRESS") != "COMPLETED":
                    phase_txt = f"Tahap 1 Gudang ({kk.get('warehouse_counted_items', 0)}/{kk.get('total_items', 0)}) | Display: Menunggu"
                elif kk.get("display_count_status", "NOT_STARTED") != "COMPLETED":
                    phase_txt = f"Gudang Selesai | Tahap 2 Display ({kk.get('display_counted_items', 0)}/{kk.get('total_items', 0)})"
                else:
                    phase_txt = f"Gudang & Display Selesai ({kk.get('counted_items', 0)}/{kk.get('total_items', 0)} Item)"
                self.lbl_kkso_banner.configure(
                    text=f"Sesi KKSO Aktif: {kk.get('opname_no')} ({target_str}) — {phase_txt}"
                )
                self.kkso_banner_frame.pack(fill="x", pady=(0, 6), before=self.tree.master.master)
            else:
                self.kkso_banner_frame.pack_forget()

            # Render Low Stock Alert Banner
            if "alert_count" in data and data["alert_count"] is not None:
                self._cached_alert_count = data["alert_count"]
            cnt = getattr(self, "_cached_alert_count", 0)
            if cnt > 0:
                self.lbl_banner.configure(text=f"Peringatan: Terdapat {cnt:,} produk dengan stok toko di bawah batas minimum!")
                self.banner_frame.pack(fill="x", pady=(0, 6), before=self.tree.master.master)
            else:
                self.banner_frame.pack_forget()

        def _on_err(err):
            if self.winfo_exists():
                self.paginator.set_loading(False)
                messagebox.showerror("Error", f"Gagal memuat data inventori: {err}", parent=self)

        run_in_background(_fetch, on_done=_update_ui, on_error=_on_err, root=self)

    def _update_filter_combos(self):
        cat_vals = ["Semua Kategori"] + sorted(c["name"] for c in self.categories if c.get("name"))
        cur_cat = self.cb_category.get()
        self.cb_category.configure(values=cat_vals)
        if cur_cat in cat_vals:
            self.cb_category.set(cur_cat)
        else:
            self.cb_category.current(0)

        rack_vals = ["Semua Rak"] + sorted(r["name"] for r in self.racks if r.get("name"))
        cur_rack = self.cb_rack.get()
        self.cb_rack.configure(values=rack_vals)
        if cur_rack in rack_vals:
            self.cb_rack.set(cur_rack)
        else:
            self.cb_rack.current(0)

    def _render_table(self):
        self.tree.delete(*self.tree.get_children())

        if self.paginator.current_page_size_str == "Semua":
            start_num = 0
        else:
            start_num = (self.paginator.current_page - 1) * self.paginator.page_size

        for idx, p in enumerate(self.page_items):
            tot_stock = float(p.get("total_stock") or 0)
            wh_stock = float(p.get("total_warehouse_stock") or 0)
            disp_stock = float(p.get("total_display_stock") or 0)
            min_stk = float(p.get("min_warehouse_stock") or p.get("min_stock") or 5)
            buy_p = float(p.get("buy_price") or 0)
            asset_val = tot_stock * buy_p

            if tot_stock <= 0:
                status_str = "Habis (0)"
            elif tot_stock <= min_stk:
                status_str = "Stok Menipis"
            else:
                status_str = "Stok Aman"

            self.tree.insert("", "end", iid=str(p["id"]), values=(
                start_num + idx + 1,
                p["barcode"],
                p["name"],
                p.get("category_name", "-"),
                p.get("supplier_name", "-"),
                format_rupiah(p["buy_price"]),
                format_rupiah(p["sell_price"]),
                format_qty_display(wh_stock),
                format_qty_display(disp_stock),
                format_qty_display(tot_stock),
                format_qty_display(min_stk),
                format_rupiah(asset_val),
                status_str
            ), tags=(get_zebra_tag(idx),))

        self.paginator.update_pagination(getattr(self, "products_total", len(self.page_items)))
        if hasattr(self, "lbl_filter_count"):
            cnt = getattr(self, "products_total", len(self.page_items))
            self.lbl_filter_count.configure(text=f"{cnt:,} produk".replace(",", "."))
        self._on_tree_selection_changed()

    def _reset_filters(self):
        self.ent_search.delete(0, "end")
        self.cb_category.current(0)
        self.cb_rack.current(0)
        self.load_data()

    # --- KKSO WORKFLOW ACTIONS ---
    def handle_kkso_button(self):
        if self.active_kkso:
            self.open_active_kkso_count()
        else:
            self.open_start_kkso_dialog()

    def open_start_kkso_dialog(self):
        dlg = StartKKSODialog(self, racks=self.racks, categories=self.categories, on_started=self.load_data)
        center_window(dlg, 620, 540, self.winfo_toplevel())

    def open_active_kkso_count(self):
        if not self.active_kkso:
            messagebox.showinfo("KKSO", "Tidak ada sesi KKSO yang sedang aktif.", parent=self)
            return
        KKSOPhysicalCountDialog(self, session_data=self.active_kkso, on_updated=self.load_data)

    def open_active_kkso_reconciliation(self):
        if not self.active_kkso:
            messagebox.showinfo("KKSO", "Tidak ada sesi KKSO yang sedang aktif.", parent=self)
            return
        dlg = KKSOReconciliationDialog(self, session_data=self.active_kkso, on_finalized=self.load_data)
        center_window(dlg, 1180, 750, self.winfo_toplevel())

    def _open_stock_card_dialog(self, product_id=None):
        target_p_id = product_id
        if not target_p_id:
            sel = self.tree.selection()
            if sel:
                try:
                    target_p_id = int(sel[0])
                except Exception:
                    target_p_id = None
        if hasattr(self, "main_app"):
            if hasattr(self.main_app, "_open_stock_card_dialog"):
                self.main_app._open_stock_card_dialog(product_id=target_p_id)
                return
            elif hasattr(self.main_app, "switch_to_tab"):
                self.main_app.switch_to_tab("report_stock_card")
                return

    def _open_recalculation_dialog(self):
        from desktop.views.recalculation_dialog import InventoryRecalculationDialog
        store_id = client_config.get("store_id", 1)
        InventoryRecalculationDialog(self.winfo_toplevel(), store_id=store_id)

    def _cancel_active_kkso(self):
        if not self.active_kkso:
            return
        op_no = self.active_kkso.get("opname_no")
        if not messagebox.askyesno("Batalkan KKSO", f"Yakin ingin membatalkan sesi Stock Opname '{op_no}'?\n\nSaldo stok tidak akan diubah.", parent=self):
            return

        def _task():
            return api_client.cancel_stock_opname(self.active_kkso["id"])

        def _on_done(res):
            messagebox.showinfo("Sukses", f"Sesi Stock Opname '{op_no}' berhasil dibatalkan.", parent=self)
            self.load_data()

        def _on_err(err):
            if self.winfo_exists():
                show_error("Gagal Membatalkan Sesi", err, parent=self)

        run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)

    # --- LEGACY QUICK SINGLE PRODUCT STOCK OPNAME ---
    def open_stock_opname_dialog(self):
        selected = self.tree.selection()
        if not selected:
            messagebox.showinfo("Pilih Produk", "Pilih produk dari tabel yang ingin disesuaikan fisik stoknya!", parent=self)
            return

        prod_id = int(selected[0])
        prod = next((p for p in (self.page_items or self.products) if p["id"] == prod_id), None)
        if not prod:
            return

        dlg = tk.Toplevel(self)
        dlg.title("Quick Stock Opname (Penyesuaian Fisik Satuan)")
        _qw, _qh = clamp_window_geometry(dlg, 580, 460, apply_scale=True)
        dlg.geometry(f"{_qw}x{_qh}")
        dlg.resizable(False, False)
        dlg.configure(bg=BG_MAIN)
        attach_toplevel_close_restore(dlg, getattr(self, "main_app", None) or self.winfo_toplevel(), grab=True)

        # 1. HEADER
        header = tk.Frame(dlg, bg=BG_MODAL_HEADER, height=65, padx=20, pady=10)
        header.pack(fill="x", side="top")

        lbl_badge = tk.Label(
            header, text="SO", font=FONT_PAGE_TITLE,
            bg=BG_SIDEBAR_HOVER, fg=TEXT_ON_DARK, width=3, height=1, relief="solid", bd=1
        )
        lbl_badge.pack(side="left", padx=(0, SP_16))

        title_box = tk.Frame(header, bg=BG_MODAL_HEADER)
        title_box.pack(side="left", fill="y")

        tk.Label(
            title_box, text="Quick Stock Opname Satuan",
            font=FONT_SECTION, fg=TEXT_ON_DARK, bg=BG_MODAL_HEADER
        ).pack(anchor="w")

        tk.Label(
            title_box, text="Audit & Sesuaikan Saldo Stok Produk Tertentu secara Cepat",
            font=FONT_CAPTION, fg=TEXT_TEAL_LIGHT, bg=BG_MODAL_HEADER
        ).pack(anchor="w")

        # 2. BOTTOM BUTTONS (PACK BOTTOM FIRST)
        bottom_bar = tk.Frame(dlg, bg=BG_MAIN, padx=16, pady=10)
        bottom_bar.pack(fill="x", side="bottom")

        btn_cancel = create_btn_cancel(
            bottom_bar, text="Batal", size="sm", command=dlg.destroy
        )
        btn_cancel.pack(side="right")

        btn_save = create_btn_save(
            bottom_bar, text="Simpan Hasil Opname", size="sm"
        )
        btn_save.pack(side="right", padx=(0, 8))

        # 3. MAIN CARD CONTAINER
        card = tk.Frame(dlg, bg=BG_SURFACE_CARD, padx=SP_24, pady=SP_16, relief="solid", bd=1, highlightbackground=BORDER_DEFAULT)
        card.pack(fill="both", expand=True, padx=16, pady=(12, 10))

        info_box = tk.Frame(card, bg=BG_INPUT_MUTED, padx=12, pady=8, relief="solid", bd=1, highlightbackground=BORDER_DEFAULT)
        info_box.pack(fill="x", pady=(0, 10))
        tk.Label(info_box, text=prod["name"], font=FONT_EMPHASIS, fg=TEXT_PRIMARY, bg=BG_INPUT_MUTED).pack(anchor="w")
        unit_lbl = prod.get("unit", "PCS")
        wh_q = prod.get("total_warehouse_stock", prod.get("warehouse_stock_qty", prod.get("stock_warehouse", 0))) or 0
        disp_q = prod.get("total_display_stock", prod.get("display_stock_qty", prod.get("stock_display", 0))) or 0
        tot_q = prod.get("total_stock", 0) or 0
        tk.Label(
            info_box,
            text=f"Barcode: {prod.get('barcode', '-')} | Gudang: {format_qty_display(wh_q)} | Display: {format_qty_display(disp_q)} | Total Sistem: {format_qty_display(tot_q)} {unit_lbl}",
            font=FONT_CAPTION, fg=COLOR_PRIMARY, bg=BG_INPUT_MUTED
        ).pack(anchor="w", pady=(2, 0))

        tk.Label(card, text=f"Jumlah Fisik Sebenarnya ({prod.get('unit', 'PCS')}) *", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(anchor="w", pady=(0, 4))
        ent_act = tk.Entry(
            card, font=FONT_SECTION, bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="solid", bd=1,
            highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_DEFAULT
        )
        ent_act.insert(0, format_qty_display(tot_q))
        ent_act.pack(fill="x", pady=(0, 10), ipady=4)
        attach_focus_lifecycle(ent_act)

        tk.Label(card, text="Catatan / Alasan Penyesuaian", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(anchor="w", pady=(0, 4))
        ent_notes = tk.Entry(
            card, font=FONT_BODY, bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="solid", bd=1,
            highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_DEFAULT
        )
        ent_notes.insert(0, "Penyesuaian Fisik Satuan")
        ent_notes.pack(fill="x", pady=(0, 8), ipady=4)
        attach_focus_lifecycle(ent_notes)

        lbl_loading = tk.Label(card, text="", font=FONT_LABEL, fg=COLOR_YELLOW, bg=BG_SURFACE_CARD)
        lbl_loading.pack(anchor="w", pady=(0, 2))

        def _submit_opname():
            try:
                act_val = float(ent_act.get().strip().replace(",", "."))
                notes = ent_notes.get().strip()
                if act_val < 0:
                    raise Exception("Jumlah fisik tidak boleh negatif!")
            except ValueError:
                messagebox.showerror("Input Salah", "Jumlah fisik harus berupa angka numerik valid!", parent=dlg)
                return
            except Exception as e:
                show_error("Validasi Input", e, parent=dlg)
                return

            btn_save.configure(state="disabled", text="Menyimpan...")
            ent_act.configure(state="disabled")
            ent_notes.configure(state="disabled")
            lbl_loading.configure(text="Sedang menyimpan mutasi stok...")

            store_id = client_config.get("store_id", 1)

            def _task():
                return api_client.stock_opname(prod["id"], store_id, act_val, notes)

            def _on_done(res):
                if not dlg.winfo_exists():
                    return
                messagebox.showinfo("Sukses", f"Stok {prod['name']} berhasil disesuaikan menjadi {format_qty_display(act_val)} {prod.get('unit', 'PCS')}!", parent=dlg)
                dlg.destroy()
                self.load_data()

            def _on_err(err):
                if not dlg.winfo_exists():
                    return
                lbl_loading.configure(text="")
                btn_save.configure(state="normal", text="Simpan Hasil Opname")
                ent_act.configure(state="normal")
                ent_notes.configure(state="normal")
                show_error("Gagal Simpan Penyesuaian", err, parent=dlg)

            run_in_background(_task, on_done=_on_done, on_error=_on_err, root=dlg)

        btn_save.configure(command=_submit_opname)
        center_window(dlg, 580, 460, self.winfo_toplevel())


# =============================================================================
# DIALOG 1: PEMBUATAN KKSO (START SESSION & CAPTURE SALDO AWAL)
# =============================================================================
class StartKKSODialog(StandardModal):
    def __init__(self, parent, racks=None, categories=None, on_started=None):
        self.racks = racks or []
        self.categories = categories or []
        self.on_started = on_started

        super().__init__(
            parent,
            title="Buat Sesi Stock Opname (KKSO)",
            width=620,
            height=560,
            icon_symbol="",
            subtitle="Capture Saldo Komputer Baseline & Siapkan Lembar Hitung Fisik",
            resizable=False
        )

        self._build_ui()

    def _build_ui(self):
        # 1. Action button in bottom bar
        self.btn_submit = create_btn_success(
            self.bottom_bar, text="Mulai & Capture Saldo KKSO", size="sm",
            command=self._submit_start
        )
        self.btn_submit.pack(side="right", padx=(0, 8))

        # 2. Main Card Container
        card = tk.Frame(self.card_container, bg=BG_MODAL_CARD, padx=20, pady=SP_16)
        card.pack(fill="both", expand=True)

        tk.Label(card, text="Cakupan Pelaksanaan Stock Opname *", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_MODAL_CARD).pack(anchor="w", pady=(0, 4))
        self.cb_scope = ttk.Combobox(
            card,
            values=[
                "Keseluruhan Stok Toko (Full Store)",
                "Per Rak Display Tertentu (SKU Rak — Hitung Toko & Gudang)",
                "Per Kategori Produk Tertentu (Category Count)",
            ],
            state="readonly", font=FONT_BODY
        )
        self.cb_scope.current(0)
        self.cb_scope.pack(fill="x", pady=(0, 10), ipady=3)
        self.cb_scope.bind("<<ComboboxSelected>>", self._on_scope_change)

        self.lbl_rack = tk.Label(card, text="Pilih Rak Display Target *", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_MODAL_CARD)
        rack_opts = [f"{r['id']} - {r.get('code', '')} ({r.get('name', '')})" for r in self.racks]
        self.cb_rack = ttk.Combobox(card, values=rack_opts, state="readonly", font=FONT_BODY)
        if rack_opts: self.cb_rack.current(0)

        self.lbl_cat = tk.Label(card, text="Pilih Kategori Produk Target *", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_MODAL_CARD)
        cat_opts = [f"{c['id']} - {c.get('name', '')}" for c in self.categories]
        self.cb_cat = ttk.Combobox(card, values=cat_opts, state="readonly", font=FONT_BODY)
        if cat_opts: self.cb_cat.current(0)

        self.lbl_notes = tk.Label(card, text="Catatan / Keterangan KKSO", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_MODAL_CARD)
        self.lbl_notes.pack(anchor="w", pady=(0, 4))

        self.ent_notes = tk.Entry(
            card, font=FONT_BODY, bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="solid", bd=1,
            highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_DEFAULT
        )
        now_dt_str = datetime.now().strftime("%d-%m-%Y %H:%M")
        self.ent_notes.insert(0, f"Stock Opname Toko ({now_dt_str})")
        self.ent_notes.pack(fill="x", pady=(0, 10), ipady=4)
        attach_focus_lifecycle(self.ent_notes)

        # Operational Rules Note Card
        rule_box = tk.Frame(card, bg=BG_SUCCESS, padx=12, pady=10, relief="solid", bd=1, highlightbackground=BORDER_DEFAULT)
        rule_box.pack(fill="x", pady=(0, 6))
        tk.Label(
            rule_box, text="ℹ Mekanisme Live Audit & Saldo Berjalan:",
            font=FONT_LABEL, fg=TEXT_SUCCESS, bg=BG_SUCCESS
        ).pack(anchor="w")
        rule_text = (
            "1. Sistem akan meng-capture saldo buku on-hand saat ini sebagai baseline awal.\n"
            "2. Penjualan kasir POS & penerimaan barang (BPB) selama KKSO berlangsung akan tetap dihitung otomatis pada tahap rekonsiliasi.\n"
            "3. Petugas menghitung fisik secara terpisah: Lokasi Toko dan Lokasi Gudang."
        )
        tk.Label(
            rule_box, text=rule_text, font=FONT_MICRO, fg=COLOR_GREEN_HOVER, bg=BG_SUCCESS, justify="left", wraplength=490
        ).pack(anchor="w", pady=(4, 0))

        self.lbl_loading = tk.Label(card, text="", font=FONT_LABEL, fg=COLOR_YELLOW, bg=BG_MODAL_CARD)
        self.lbl_loading.pack(anchor="w")

    def _on_scope_change(self, event=None):
        self.lbl_rack.pack_forget()
        self.cb_rack.pack_forget()
        self.lbl_cat.pack_forget()
        self.cb_cat.pack_forget()
        idx = self.cb_scope.current()
        if idx == 1: # BY_RACK
            self.lbl_rack.pack(anchor="w", pady=(0, 4), before=self.lbl_notes)
            self.cb_rack.pack(fill="x", pady=(0, 10), ipady=3, before=self.lbl_notes)
            _w, _h = clamp_window_geometry(self, 620, 620, apply_scale=True)
            self.geometry(f"{_w}x{_h}")
        elif idx == 2: # BY_CATEGORY
            self.lbl_cat.pack(anchor="w", pady=(0, 4), before=self.lbl_notes)
            self.cb_cat.pack(fill="x", pady=(0, 10), ipady=3, before=self.lbl_notes)
            _w, _h = clamp_window_geometry(self, 620, 620, apply_scale=True)
            self.geometry(f"{_w}x{_h}")
        else:
            _w, _h = clamp_window_geometry(self, 620, 560, apply_scale=True)
            self.geometry(f"{_w}x{_h}")

    def _submit_start(self):
        scope_idx = self.cb_scope.current()
        opname_type = "BY_RACK" if scope_idx == 1 else ("BY_CATEGORY" if scope_idx == 2 else "FULL_STORE")
        target_rack_id = None
        target_category_id = None
        if opname_type == "BY_RACK":
            if not self.cb_rack.get():
                messagebox.showerror("Pilih Rak", "Pilih rak display target untuk opname per rak!", parent=self)
                return
            target_rack_id = int(self.cb_rack.get().split()[0])
        elif opname_type == "BY_CATEGORY":
            if not self.cb_cat.get():
                messagebox.showerror("Pilih Kategori", "Pilih kategori produk target untuk opname per kategori!", parent=self)
                return
            target_category_id = int(self.cb_cat.get().split()[0])

        notes = self.ent_notes.get().strip()
        store_id = client_config.get("store_id", 1)

        self.btn_submit.configure(state="disabled", text="Membuat Sesi...")
        self.lbl_loading.configure(text="Sedang meng-capture saldo on-hand produk...")

        def _task():
            return api_client.start_stock_opname(
                store_id=store_id, opname_type=opname_type,
                target_rack_id=target_rack_id, target_category_id=target_category_id, notes=notes
            )

        def _on_done(res):
            if not self.winfo_exists():
                return
            messagebox.showinfo("Sukses", f"Sesi Stock Opname '{res.get('opname_no')}' berhasil dibuat!\n\nSaldo baseline {res.get('total_items', 0)} produk telah dicapture.", parent=self)
            self.close_modal()
            if self.on_started:
                self.on_started()

        def _on_err(err):
            if not self.winfo_exists():
                return
            self.lbl_loading.configure(text="")
            self.btn_submit.configure(state="normal", text="Mulai & Capture Saldo KKSO")
            show_error("Gagal", err, parent=self)

        run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)


# =============================================================================
# DIALOG: QR CODE PAIRING UNTUK MOBILE WEB OPNAME (HP / TABLET)
# =============================================================================
class KKSOQRCodeDialog(StandardModal):
    def __init__(self, parent, session_data):
        self.session_data = session_data
        self.qr_image_tk = None

        super().__init__(
            parent,
            title=f"Buka Lembar Hitung di HP (KKSO: {session_data.get('opname_no')})",
            width=540,
            height=600,
            icon_symbol="",
            subtitle="Scan QR Code dengan kamera HP atau buka tautan di browser",
            resizable=False
        )

        self._build_ui()
        self._load_qr()

    def _build_ui(self):
        # 1. Action Button in Bottom Bar
        self.btn_copy = create_btn_primary(
            self.bottom_bar, text="Salin URL", size="sm",
            command=self._copy_url
        )
        self.btn_copy.pack(side="right", padx=(0, 8))

        # 2. Main Card Content
        card = tk.Frame(self.card_container, bg=BG_MODAL_CARD, padx=20, pady=12)
        card.pack(fill="both", expand=True)

        self.lbl_qr_container = tk.Label(
            card, text="Membuat QR Code...", font=FONT_EMPHASIS,
            bg=BG_MODAL_CARD, fg=TEXT_PLACEHOLDER
        )
        self.lbl_qr_container.pack(pady=(2, 6))

        tk.Label(
            card, text="Alamat URL Web Mobile:", font=FONT_LABEL,
            fg=TEXT_SECONDARY, bg=BG_MODAL_CARD
        ).pack(anchor="w")

        self.ent_url = tk.Entry(
            card, font=FONT_EMPHASIS, bg=BG_INPUT_MUTED, fg=COLOR_PRIMARY,
            relief="solid", bd=1, justify="center",
            highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_DEFAULT
        )
        self.ent_url.pack(fill="x", pady=(3, 8), ipady=3)
        attach_focus_lifecycle(self.ent_url)

        info_box = tk.Frame(card, bg=BG_SUCCESS, padx=12, pady=8, relief="solid", bd=1, highlightbackground=BORDER_DEFAULT)
        info_box.pack(fill="x")
        tk.Label(info_box, text="Petunjuk Penggunaan:", font=FONT_LABEL, fg=TEXT_SUCCESS, bg=BG_SUCCESS).pack(anchor="w")
        info_text = (
            "1. Pastikan Smartphone / Tablet terhubung ke Wi-Fi yang sama dengan PC.\n"
            "2. Arahkan kamera HP ke QR Code di atas, lalu buka link yang muncul.\n"
            "3. Petugas dapat scan barcode pakai kamera HP & simpan hitungan fisik.\n"
            "4. Hasil input dari HP akan otomatis masuk ke monitor PC ini secara live!"
        )
        lbl_info = tk.Label(info_box, text=info_text, font=FONT_MICRO, fg=COLOR_GREEN_HOVER, bg=BG_SUCCESS, justify="left")
        lbl_info.pack(anchor="w", pady=(3, 0))
        auto_wrap_label(lbl_info)

    def _load_qr(self):
        def _task():
            return api_client.get_server_network_info()

        def _on_done(res):
            if not self.winfo_exists():
                return
            base_url = res.get("mobile_opname_url") or f"http://{res.get('server_ip', '127.0.0.1')}:8000/api/inventory/mobile/opname"
            full_url = f"{base_url}?session_id={self.session_data.get('id')}&store_id={self.session_data.get('store_id', 1)}"
            token = self.session_data.get("session_token")
            if token:
                full_url += f"&token={token}"

            self.ent_url.delete(0, "end")
            self.ent_url.insert(0, full_url)

            # Generate QR Code image
            try:
                import qrcode
                qr = qrcode.QRCode(
                    version=1,
                    error_correction=qrcode.constants.ERROR_CORRECT_M,
                    box_size=5,
                    border=2,
                )
                qr.add_data(full_url)
                qr.make(fit=True)
                img = qr.make_image(fill_color=COLOR_PRIMARY, back_color=BG_SURFACE_CARD)
                self.qr_image_tk = ImageTk.PhotoImage(img)
                self.lbl_qr_container.configure(image=self.qr_image_tk, text="")
            except Exception as e:
                self.lbl_qr_container.configure(text=f"QR Code Error: {e}")

        def _on_err(err):
            if not self.winfo_exists():
                return
            self.lbl_qr_container.configure(text=f"Gagal deteksi IP: {err}")

        run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)

    def _copy_url(self):
        url = self.ent_url.get().strip()
        if url:
            self.clipboard_clear()
            self.clipboard_append(url)
            messagebox.showinfo("Tersalin", "Alamat URL Mobile Opname berhasil disalin ke clipboard!", parent=self)


# =============================================================================
# DIALOG 2: WORKSHEET PERHITUNGAN FISIK 2 LOKASI (TOKO & GUDANG)
# =============================================================================
class KKSOPhysicalCountDialog(tk.Toplevel):
    def __init__(self, parent, session_data, on_updated=None):
        super().__init__(parent)
        self.session_data = session_data
        self.on_updated = on_updated
        self.items = []
        self.selected_item = None
        self.sync_timer = None
        self._scan_debounce_id = None
        self._filter_debounce_id = None
        self._suppress_selection_event = False
        self._is_syncing = False
        self._is_saving = False
        self._last_sync_time = None

        self.title(f"Lembar Hitung Fisik KKSO: {session_data.get('opname_no')}")
        sw = self.winfo_screenwidth()
        sh = self.winfo_screenheight()
        dlg_w = max(960, sw)
        dlg_h = max(600, sh - 40)
        self.geometry(f"{dlg_w}x{dlg_h}+0+0")
        self.minsize(min(900, sw - 40), min(480, sh - 80))
        self.resizable(True, True)
        self.configure(bg=BG_MAIN)
        self._close_modal = attach_toplevel_close_restore(self, parent=None, grab=False)

        self._build_ui()
        self._maximize_window()
        self.after(60, self._maximize_window)
        self.load_items()
        self._start_auto_sync_timer()
        self.focus_set()

    def _maximize_window(self):
        if not self.winfo_exists():
            return
        try:
            self.state("zoomed")
        except Exception:
            try:
                self.attributes("-zoomed", True)
            except Exception:
                pass
        try:
            self.lift()
        except Exception:
            pass

    def destroy(self):
        if getattr(self, "_dirty_parent", False) and self.on_updated:
            self._dirty_parent = False
            try:
                self.on_updated()
            except Exception:
                pass
        if self.sync_timer:
            try:
                self.after_cancel(self.sync_timer)
            except Exception:
                pass
            self.sync_timer = None
        if self._scan_debounce_id:
            try:
                self.after_cancel(self._scan_debounce_id)
            except Exception:
                pass
            self._scan_debounce_id = None
        if self._filter_debounce_id:
            try:
                self.after_cancel(self._filter_debounce_id)
            except Exception:
                pass
            self._filter_debounce_id = None
        super().destroy()

    def _start_auto_sync_timer(self):
        if not self.winfo_exists():
            return
        if self.sync_timer:
            try:
                self.after_cancel(self.sync_timer)
            except Exception:
                pass
            self.sync_timer = None

        if hasattr(self, "var_auto_sync") and self.var_auto_sync.get() and not self._is_syncing and not self._is_saving:
            self._silent_sync_items()
        
        if self.winfo_exists():
            self.sync_timer = self.after(4000, self._start_auto_sync_timer)

    def _silent_sync_items(self):
        if self._is_syncing or self._is_saving or not self.winfo_exists():
            return
        self._is_syncing = True

        def _task():
            return api_client.get_stock_opname_detail(
                self.session_data["id"],
                updated_after=self._last_sync_time,
            )

        def _on_done(res):
            self._is_syncing = False
            if self._is_saving or not self.winfo_exists():
                return
            if res.get("session"):
                self.session_data.update(res["session"])
            if res.get("server_time"):
                self._last_sync_time = res.get("server_time")
            new_items = res.get("items", [])
            has_diff = False
            if res.get("is_delta"):
                if new_items:
                    idx_by_id = {it.get("id"): idx for idx, it in enumerate(self.items) if it.get("id") is not None}
                    for upd in new_items:
                        idx = idx_by_id.get(upd.get("id"))
                        if idx is not None:
                            self.items[idx] = upd
                        else:
                            self.items.append(upd)
                    has_diff = True
            else:
                has_diff = (len(new_items) != len(self.items))
                if not has_diff:
                    for n, o in zip(new_items, self.items):
                        if (
                            n.get("total_physical_qty") != o.get("total_physical_qty")
                            or n.get("is_counted") != o.get("is_counted")
                            or n.get("is_warehouse_counted") != o.get("is_warehouse_counted")
                            or n.get("is_display_counted") != o.get("is_display_counted")
                            or n.get("counted_device") != o.get("counted_device")
                            or n.get("counted_by") != o.get("counted_by")
                        ):
                            has_diff = True
                            break
                if has_diff:
                    self.items = new_items

            self._apply_phase_lock()
            if has_diff:
                sel = self.tree.selection()
                self._render_worksheet()
                if sel and self.tree.exists(sel[0]):
                    self._suppress_selection_event = True
                    try:
                        self.tree.selection_set(sel[0])
                    finally:
                        self._suppress_selection_event = False

        def _on_err(err):
            self._is_syncing = False

        run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self, channel="kkso:sync")

    def _build_ui(self):
        # 1. Header
        header = tk.Frame(self, bg=BG_MODAL_HEADER, height=65, padx=20, pady=10)
        header.pack(fill="x", side="top")

        lbl_badge = tk.Label(
            header, text="SO", font=FONT_PAGE_TITLE,
            bg=BG_SIDEBAR_HOVER, fg=TEXT_ON_DARK, width=3, height=1, relief="solid", bd=1
        )
        lbl_badge.pack(side="left", padx=(0, SP_16))

        title_box = tk.Frame(header, bg=BG_MODAL_HEADER)
        title_box.pack(side="left", fill="y")

        tk.Label(
            title_box, text=f"Lembar Hitung Fisik KKSO: {self.session_data.get('opname_no')}",
            font=FONT_SECTION, fg=TEXT_ON_DARK, bg=BG_MODAL_HEADER
        ).pack(anchor="w")

        target_name = _format_kkso_scope(self.session_data, short=False)
        tk.Label(
            title_box, text=f"Cakupan: {target_name} | Input fisik terpisah: Lokasi Toko/Display dan Lokasi Gudang",
            font=FONT_CAPTION, fg=TEXT_TEAL_LIGHT, bg=BG_MODAL_HEADER
        ).pack(anchor="w")

        # 2. Bottom Button Bar (PACK BOTTOM FIRST)
        bottom_bar = tk.Frame(self, bg=BG_MAIN, padx=16, pady=10)
        bottom_bar.pack(fill="x", side="bottom")

        btn_close = create_btn_secondary(
            bottom_bar, text="Tutup Lembar Hitung", size="md", command=self.destroy
        )
        btn_close.pack(side="right")

        btn_reconcile = create_btn_primary(
            bottom_bar, text="Lanjut ke Rekonsiliasi & Finalisasi", size="md",
            command=self._go_to_reconciliation
        )
        btn_reconcile.pack(side="right", padx=(0, 8))

        self.btn_complete_phase = create_btn_warning(
            bottom_bar, text="Selesaikan Hitung Gudang", size="md",
            command=self._complete_active_phase
        )
        self.btn_complete_phase.pack(side="left")

        # 3. Main Card Container
        card = tk.Frame(self, bg=BG_SURFACE_CARD, padx=SP_16, pady=SP_16, relief="solid", bd=1, highlightbackground=BORDER_DEFAULT)
        card.pack(fill="both", expand=True, padx=16, pady=(10, 10))

        self.lbl_phase_banner = tk.Label(
            card, text="", font=FONT_LABEL, fg=COLOR_PRIMARY, bg=BG_INFO,
            padx=10, pady=6, anchor="w", relief="solid", bd=1, highlightbackground=BORDER_DEFAULT
        )
        self.lbl_phase_banner.pack(fill="x", pady=(0, 8))

        # Top Quick Input Form
        input_card = tk.Frame(card, bg=BG_INPUT_MUTED, padx=SP_16, pady=10, relief="solid", bd=1, highlightbackground=BORDER_DEFAULT)
        input_card.pack(fill="x", pady=(0, 10))

        input_card.columnconfigure(0, weight=0, minsize=140)
        input_card.columnconfigure(1, weight=1)
        input_card.columnconfigure(2, weight=0, minsize=120)
        input_card.columnconfigure(3, weight=1)
        input_card.columnconfigure(4, weight=0, minsize=110)

        # Row 0: Barcode scan / search
        tk.Label(input_card, text="Scan Barcode / Cari:", font=FONT_LABEL, fg=COLOR_PRIMARY, bg=BG_INPUT_MUTED).grid(row=0, column=0, sticky="w", pady=4)
        self.ent_scan = tk.Entry(
            input_card, font=FONT_EMPHASIS, bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="solid", bd=1,
            highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_DEFAULT
        )
        self.ent_scan.grid(row=0, column=1, sticky="ew", padx=(0, 12), pady=4, ipady=3)
        self.ent_scan.bind("<Return>", self._on_barcode_scanned)
        self.ent_scan.bind("<KeyRelease>", self._on_scan_key_release)
        attach_focus_lifecycle(self.ent_scan)
        self.ent_scan.focus_set()

        self.lbl_selected_prod = tk.Label(
            input_card, text="[Belum ada produk dipilih / di-scan]", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_INPUT_MUTED, anchor="w"
        )
        self.lbl_selected_prod.grid(row=0, column=2, columnspan=3, sticky="ew", pady=4)

        # Row 1: Physical Gudang & Toko/Display (terkunci sesuai fase aktif)
        tk.Label(input_card, text="1. Fisik Gudang *", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_INPUT_MUTED).grid(row=1, column=0, sticky="w", pady=4)
        self.ent_wh_qty = tk.Entry(
            input_card, font=FONT_SUB_SECTION, bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="solid", bd=1,
            highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_DEFAULT
        )
        self.ent_wh_qty.insert(0, "0")
        self.ent_wh_qty.grid(row=1, column=1, sticky="ew", padx=(0, 12), pady=4, ipady=3)
        self.ent_wh_qty.bind("<Return>", lambda e: self._save_current_item_count())
        attach_focus_lifecycle(self.ent_wh_qty)

        tk.Label(input_card, text="2. Fisik Display/Toko *", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_INPUT_MUTED).grid(row=1, column=2, sticky="w", pady=4)
        self.ent_disp_qty = tk.Entry(
            input_card, font=FONT_SUB_SECTION, bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="solid", bd=1,
            highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_DEFAULT
        )
        self.ent_disp_qty.insert(0, "0")
        self.ent_disp_qty.grid(row=1, column=3, sticky="ew", padx=(0, 12), pady=4, ipady=3)
        self.ent_disp_qty.bind("<Return>", lambda e: self._save_current_item_count())
        attach_focus_lifecycle(self.ent_disp_qty)

        self.btn_save_item = create_btn_success(
            input_card, text="Simpan Hitung", size="sm",
            command=self._save_current_item_count
        )
        self.btn_save_item.grid(row=1, column=4, sticky="ew", pady=4)
        self._apply_phase_lock()

        # Filter, Auto-Sync & QR Code Bar
        mid_bar = tk.Frame(card, bg=BG_SURFACE_CARD)
        mid_bar.pack(fill="x", pady=(0, 6))

        tk.Label(mid_bar, text="Filter:", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left")
        self.ent_filter = tk.Entry(
            mid_bar, font=FONT_CAPTION, bg=BG_INPUT_MUTED, fg=TEXT_PRIMARY, relief="solid", bd=1, width=16,
            highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_DEFAULT
        )
        self.ent_filter.pack(side="left", padx=(4, 8), ipady=2)
        self.ent_filter.bind("<KeyRelease>", self._on_filter_key_release)
        attach_focus_lifecycle(self.ent_filter)

        self.btn_open_qr = create_btn_outline(
            mid_bar, text="Buka di HP (QR Code)", size="sm",
            command=self._open_qr_code_dialog
        )
        self.btn_open_qr.pack(side="left", padx=(0, 8))

        self.var_auto_sync = tk.BooleanVar(value=True)
        self.chk_auto_sync = tk.Checkbutton(
            mid_bar, text="Auto-Sync Live Monitor (4 dtk)", variable=self.var_auto_sync,
            font=FONT_LABEL, fg=COLOR_PRIMARY, bg=BG_SURFACE_CARD, activebackground=BG_SURFACE_CARD,
            selectcolor=BG_SURFACE_CARD
        )
        self.chk_auto_sync.pack(side="left", padx=4)

        self.lbl_progress = tk.Label(mid_bar, text="Progress: 0 / 0 Produk Dihitung", font=FONT_LABEL, fg=COLOR_PRIMARY, bg=BG_SURFACE_CARD)
        self.lbl_progress.pack(side="right", padx=(8, 0))

        # Worksheet Treeview
        tree_box = tk.Frame(card, bg=BG_SURFACE_CARD)
        tree_box.pack(fill="both", expand=True)

        cols = ("no", "barcode", "name", "unit", "disp_qty", "wh_qty", "tot_qty", "status", "device", "counter", "time")
        self.tree = ttk.Treeview(tree_box, columns=cols, show="headings", selectmode="browse", height=11)
        self.tree.heading("no", text="No.")
        self.tree.heading("barcode", text="Barcode")
        self.tree.heading("name", text="Nama Produk")
        self.tree.heading("unit", text="Satuan")
        self.tree.heading("disp_qty", text="Fisik Toko")
        self.tree.heading("wh_qty", text="Fisik Gudang")
        self.tree.heading("tot_qty", text="Total Fisik")
        self.tree.heading("status", text="Status")
        self.tree.heading("device", text="Perangkat")
        self.tree.heading("counter", text="Oleh / Petugas")
        self.tree.heading("time", text="Waktu Hitung")

        self.tree.column("no", width=48, anchor="center", stretch=False)
        self.tree.column("barcode", width=130, anchor="w", stretch=False)
        self.tree.column("name", width=290, anchor="w", stretch=True)
        self.tree.column("unit", width=65, anchor="center", stretch=False)
        self.tree.column("disp_qty", width=95, anchor="center", stretch=False)
        self.tree.column("wh_qty", width=95, anchor="center", stretch=False)
        self.tree.column("tot_qty", width=95, anchor="center", stretch=False)
        self.tree.column("status", width=95, anchor="center", stretch=False)
        self.tree.column("device", width=90, anchor="center", stretch=False)
        self.tree.column("counter", width=155, anchor="w", stretch=False)
        self.tree.column("time", width=95, anchor="center", stretch=False)

        scroll_y = ttk.Scrollbar(tree_box, orient="vertical", command=self.tree.yview)
        scroll_x = ttk.Scrollbar(tree_box, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=scroll_y.set, xscrollcommand=scroll_x.set)
        setup_treeview_zebra_striping(self.tree)

        scroll_x.pack(side="bottom", fill="x")
        self.tree.pack(side="left", fill="both", expand=True)
        scroll_y.pack(side="right", fill="y")

        self.tree.bind("<<TreeviewSelect>>", self._on_row_selected)

    def _open_qr_code_dialog(self):
        dlg = KKSOQRCodeDialog(self, session_data=self.session_data)
        center_window(dlg, 540, 580, self.winfo_toplevel())

    def load_items(self):
        self._last_sync_time = None

        def _task():
            return api_client.get_stock_opname_detail(self.session_data["id"])

        def _on_done(res):
            if not self.winfo_exists():
                return
            if res.get("session"):
                self.session_data.update(res["session"])
            self.items = res.get("items", [])
            self._last_sync_time = res.get("server_time")
            self._apply_phase_lock()
            self._render_worksheet()

        def _on_err(err):
            if not self.winfo_exists():
                return
            show_error("Gagal", err, parent=self)

        run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)

    def _on_filter_key_release(self, event=None):
        if event and event.keysym in ("Return", "Up", "Down", "Left", "Right", "Escape", "Tab"):
            return
        if self._filter_debounce_id:
            try:
                self.after_cancel(self._filter_debounce_id)
            except Exception:
                pass
        self._filter_debounce_id = self.after(300, self._render_worksheet)

    def _on_scan_key_release(self, event=None):
        if event and event.keysym in ("Return", "Up", "Down", "Left", "Right", "Escape", "Tab"):
            return
        if self._scan_debounce_id:
            try:
                self.after_cancel(self._scan_debounce_id)
            except Exception:
                pass
        self._scan_debounce_id = self.after(300, self._on_scan_debounced)

    def _on_scan_debounced(self):
        self._scan_debounce_id = None
        if not self.winfo_exists():
            return
        raw = self.ent_scan.get().strip()

        # Sinkronkan nilai filter dan saring tabel lembar hitung
        self.ent_filter.delete(0, "end")
        if raw:
            self.ent_filter.insert(0, raw)
        self._render_worksheet(query=raw)

        if not raw:
            self.lbl_selected_prod.configure(text="[Belum ada produk dipilih / di-scan]")
            self.selected_item = None
            return

        raw_lower = raw.lower()
        matches = []
        exact_match = None
        for it in self.items:
            bc = (it.get("product_barcode") or "").lower()
            sku = (it.get("product_sku") or "").lower()
            name = (it.get("product_name") or "").lower()

            if raw_lower == bc or raw_lower == sku:
                exact_match = it
                matches.insert(0, it)
            elif raw_lower in name or raw_lower in bc or raw_lower in sku:
                matches.append(it)

        best_match = exact_match or (matches[0] if matches else None)

        if best_match:
            self._set_active_item(best_match, from_tree_click=False)
            p_name = best_match.get("product_name", "-")
            p_bc = best_match.get("product_barcode") or "-"
            unit = best_match.get("unit", "PCS")
            if len(matches) > 1:
                self.lbl_selected_prod.configure(
                    text=f"{p_name} ({p_bc}) — {unit} [{len(matches)} varian cocok — Enter untuk isi fisik / klik tabel]"
                )
            else:
                self.lbl_selected_prod.configure(
                    text=f"{p_name} ({p_bc}) — {unit} [Enter untuk isi fisik]"
                )
        else:
            self.selected_item = None
            self.lbl_selected_prod.configure(
                text=f"'{raw}' tidak ada di lembar KKSO [Tekan Enter untuk cari di Master Produk]"
            )

    def _render_worksheet(self, query=None):
        self._suppress_selection_event = True
        try:
            if query is not None:
                q = query.strip().lower()
            else:
                q = self.ent_filter.get().strip().lower()
            existing_iids = set(self.tree.get_children())
            new_iids = set()

            phase = self._active_phase()
            wh_cnt = 0
            disp_cnt = 0
            counted_cnt = 0
            idx = 1
            max_display = 250 if not q else 500
            for it in self.items:
                if it.get("is_warehouse_counted"):
                    wh_cnt += 1
                if it.get("is_display_counted"):
                    disp_cnt += 1
                if it.get("is_counted"):
                    counted_cnt += 1

                p_name = it.get("product_name", "-")
                p_bc = it.get("product_barcode", "-")
                p_sku = it.get("product_sku", "-")
                p_cat = it.get("category_name", "-") or "-"

                if q and q not in p_name.lower() and q not in p_bc.lower() and q not in p_sku.lower() and q not in p_cat.lower():
                    continue

                if idx <= max_display:
                    iid = str(it["product_id"])
                    new_iids.add(iid)

                    wh_ok = bool(it.get("is_warehouse_counted"))
                    disp_ok = bool(it.get("is_display_counted"))
                    status_str = f"Gdg {'✓' if wh_ok else '·'} | Dsp {'✓' if disp_ok else '·'}"
                    t_str = it.get("counted_at")
                    if t_str and "T" in str(t_str):
                        try:
                            dt = datetime.fromisoformat(str(t_str).replace("Z", ""))
                            t_str = dt.strftime("%H:%M:%S")
                        except Exception:
                            pass
                    else:
                        t_str = "-"

                    dev_str, actor_str = _format_kkso_item_sources(it)
                    vals = (
                        idx,
                        p_bc,
                        p_name,
                        it.get("unit", "PCS"),
                        it.get("physical_qty_display", 0),
                        it.get("physical_qty_warehouse", 0),
                        it.get("total_physical_qty", 0),
                        status_str,
                        dev_str,
                        actor_str,
                        t_str
                    )

                    if self.tree.exists(iid):
                        self.tree.item(iid, values=vals, tags=(get_zebra_tag(idx - 1),))
                    else:
                        self.tree.insert("", "end", iid=iid, values=vals, tags=(get_zebra_tag(idx - 1),))
                idx += 1

            for old_iid in existing_iids - new_iids:
                self.tree.delete(old_iid)

            tot = len(self.items)
            active_cnt = wh_cnt if phase == "WAREHOUSE" else (disp_cnt if phase == "DISPLAY" else counted_cnt)
            phase_lbl = "Gudang" if phase == "WAREHOUSE" else ("Display" if phase == "DISPLAY" else "Total")
            pct = (active_cnt / tot * 100) if tot > 0 else 0
            matched_cnt = idx - 1
            trunc_note = f" — menampilkan {len(new_iids)} dari {matched_cnt}, gunakan Filter untuk mencari" if matched_cnt > max_display else ""
            filter_note = f" (Filter: '{q}', {len(new_iids)} produk)" if q else ""
            self.lbl_progress.configure(text=f"Progress {phase_lbl}: {active_cnt} / {tot} Produk ({pct:.1f}%){filter_note}{trunc_note}")
        finally:
            self._suppress_selection_event = False

    def _on_barcode_scanned(self, event=None):
        if self._scan_debounce_id:
            try:
                self.after_cancel(self._scan_debounce_id)
            except Exception:
                pass
            self._scan_debounce_id = None

        raw = self.ent_scan.get().strip()
        if not raw:
            return "break"

        match_item = None
        for it in self.items:
            if (it.get("product_barcode") and it.get("product_barcode") == raw) or \
               (it.get("product_sku") and it.get("product_sku") == raw) or \
               (raw.lower() in (it.get("product_name") or "").lower()):
                match_item = it
                break

        if not match_item:
            # Prompt user to look up Master Product and add to current KKSO session
            if messagebox.askyesno(
                "Produk Belum Ada di Lembar KKSO",
                f"Produk dengan barcode/nama '{raw}' belum masuk dalam lembar KKSO ini.\n\nApakah Anda ingin mencari di Master Produk dan menambahkannya ke lembar hitung KKSO ini?",
                parent=self
            ):
                self._add_unlisted_product_to_kkso(raw)
            else:
                self.ent_scan.select_range(0, "end")
            return "break"

        self._set_active_item(match_item, from_tree_click=False)
        # Safely focus active phase entry on next tick to avoid key event bleed
        self.after(50, self._focus_active_qty_entry)
        return "break"

    def _add_unlisted_product_to_kkso(self, barcode_or_sku):
        def _task():
            return api_client.add_stock_opname_item(self.session_data["id"], barcode_or_sku)

        def _on_done(res):
            if not self.winfo_exists():
                return
            new_item = res.get("item")
            if new_item:
                if not any(it["product_id"] == new_item["product_id"] for it in self.items):
                    self.items.append(new_item)
                self._render_worksheet()
                self._set_active_item(new_item, from_tree_click=False)
                self.after(50, self._focus_active_qty_entry)
                messagebox.showinfo("Berhasil Ditambahkan", f"Produk '{new_item.get('product_name')}' berhasil ditambahkan ke lembar KKSO!", parent=self)

        def _on_err(err):
            if not self.winfo_exists():
                return
            show_error("Gagal Menambahkan", err, parent=self)
            self.ent_scan.focus_set()
            self.ent_scan.select_range(0, "end")

        run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)


    def _active_phase(self) -> str:
        if (self.session_data.get("warehouse_count_status") or "IN_PROGRESS") != "COMPLETED":
            return "WAREHOUSE"
        if (self.session_data.get("display_count_status") or "NOT_STARTED") != "COMPLETED":
            return "DISPLAY"
        return "COMPLETED"

    def _apply_phase_lock(self):
        if not self.winfo_exists():
            return
        phase = self._active_phase()
        st = self.session_data.get("status", "IN_PROGRESS")
        if st != "IN_PROGRESS":
            phase = "COMPLETED"
        if phase == "WAREHOUSE":
            self.lbl_phase_banner.configure(
                text="TAHAP 1: HITUNG GUDANG [SEDANG PROSES]  |  Display Toko: [MENUNGGU / TERKUNCI]",
                fg=COLOR_PRIMARY, bg=BG_INFO
            )
            self.ent_wh_qty.configure(state="normal")
            self.ent_disp_qty.configure(state="disabled")
            self.btn_save_item.configure(state="normal")
            self.btn_complete_phase.configure(text="Selesaikan Hitung Gudang", state="normal")
        elif phase == "DISPLAY":
            self.lbl_phase_banner.configure(
                text="TAHAP 2: HITUNG DISPLAY TOKO [SEDANG PROSES]  |  Gudang: [SELESAI / TERKUNCI]",
                fg=COLOR_GREEN_HOVER, bg=BG_SUCCESS
            )
            self.ent_wh_qty.configure(state="disabled")
            self.ent_disp_qty.configure(state="normal")
            self.btn_save_item.configure(state="normal")
            self.btn_complete_phase.configure(text="Selesaikan Hitung Display", state="normal")
        else:
            self.lbl_phase_banner.configure(
                text="Gudang: [SELESAI]  |  Display Toko: [SELESAI]  —  Siap Rekonsiliasi & Finalisasi",
                fg=TEXT_PRIMARY, bg=BG_INPUT_MUTED
            )
            self.ent_wh_qty.configure(state="disabled")
            self.ent_disp_qty.configure(state="disabled")
            self.btn_save_item.configure(state="disabled")
            self.btn_complete_phase.configure(text="Tahap Hitung Selesai", state="disabled")

    def _focus_active_qty_entry(self):
        if not self.winfo_exists():
            return
        phase = self._active_phase()
        target = self.ent_wh_qty if phase == "WAREHOUSE" else self.ent_disp_qty
        if str(target.cget("state")) == "normal":
            target.focus_set()
            target.select_range(0, "end")

    def _on_disp_qty_enter(self, event=None):
        self.after(50, self._focus_active_qty_entry)
        return "break"

    def _focus_wh_entry(self):
        self._focus_active_qty_entry()

    def _reset_input_form(self):
        self.selected_item = None
        self.lbl_selected_prod.configure(
            text="[Belum ada produk dipilih / di-scan]"
        )
        for ent in (self.ent_wh_qty, self.ent_disp_qty):
            prev_state = str(ent.cget("state"))
            ent.configure(state="normal")
            ent.delete(0, "end")
            ent.insert(0, "0")
            ent.configure(state=prev_state)
        self.ent_scan.delete(0, "end")
        self.ent_scan.focus_set()

    def _on_row_selected(self, event=None):
        if getattr(self, "_suppress_selection_event", False):
            return
        sel = self.tree.selection()
        if not sel:
            return
        try:
            p_id = int(sel[0])
        except (ValueError, TypeError):
            return
        match_item = next((it for it in self.items if it["product_id"] == p_id), None)
        if match_item:
            self._set_active_item(match_item, from_tree_click=True)
            self.after(50, self._focus_active_qty_entry)

    def _set_active_item(self, it, from_tree_click=False):
        self.selected_item = it
        self.lbl_selected_prod.configure(
            text=f"{it.get('product_name')} ({it.get('product_barcode') or '-'}) — Satuan: {it.get('unit', 'PCS')}"
        )
        for ent, key in ((self.ent_disp_qty, "physical_qty_display"), (self.ent_wh_qty, "physical_qty_warehouse")):
            prev_state = str(ent.cget("state"))
            ent.configure(state="normal")
            ent.delete(0, "end")
            ent.insert(0, str(it.get(key, 0)))
            ent.configure(state=prev_state)

        # Highlight row in tree without recursive event triggering
        if not from_tree_click:
            iid = str(it["product_id"])
            if self.tree.exists(iid):
                self._suppress_selection_event = True
                try:
                    self.tree.selection_set(iid)
                    self.tree.see(iid)
                finally:
                    self._suppress_selection_event = False

    def _save_current_item_count(self):
        if getattr(self, "_is_saving", False):
            return "break"

        phase = self._active_phase()
        if phase == "COMPLETED":
            messagebox.showinfo("Tahap Selesai", "Tahap Gudang dan Display sudah diselesaikan. Gunakan menu Rekonsiliasi untuk koreksi.", parent=self)
            return "break"

        if not self.selected_item:
            messagebox.showwarning("Pilih Produk", "Scan barcode atau pilih produk dari tabel terlebih dahulu!", parent=self)
            self.ent_scan.focus_set()
            return "break"

        p_id = self.selected_item["product_id"]
        try:
            if phase == "WAREHOUSE":
                wh = float(self.ent_wh_qty.get().strip().replace(",", ".") or "0")
                if wh < 0:
                    raise Exception("Jumlah fisik Gudang tidak boleh negatif!")
                disp = float(self.selected_item.get("physical_qty_display") or 0)
                payload_items = [{"product_id": p_id, "physical_qty_warehouse": wh, "notes": "Input Fisik Gudang (PC)"}]
            else:
                disp = float(self.ent_disp_qty.get().strip().replace(",", ".") or "0")
                if disp < 0:
                    raise Exception("Jumlah fisik Display tidak boleh negatif!")
                wh = float(self.selected_item.get("physical_qty_warehouse") or 0)
                payload_items = [{"product_id": p_id, "physical_qty_display": disp, "notes": "Input Fisik Display (PC)"}]
        except ValueError:
            messagebox.showerror("Input Salah", "Jumlah fisik harus berupa angka numerik valid!", parent=self)
            return "break"
        except Exception as e:
            show_error("Validasi Input", e, parent=self)
            return "break"

        self._is_saving = True
        self.btn_save_item.configure(state="disabled")

        def _task():
            return api_client.submit_stock_opname_counts(self.session_data["id"], payload_items)

        def _on_done(res):
            self._is_saving = False
            if not self.winfo_exists():
                return
            self._apply_phase_lock()

            dev_val = (res or {}).get("counted_device") or "Komputer"
            by_val = (res or {}).get("counted_by_label") or (res or {}).get("counted_by") or "-"
            for it in self.items:
                if it["product_id"] == p_id:
                    it["physical_qty_display"] = disp
                    it["physical_qty_warehouse"] = wh
                    it["total_physical_qty"] = disp + wh
                    if phase == "WAREHOUSE":
                        it["is_warehouse_counted"] = True
                        it["wh_counted_device"] = dev_val
                        it["wh_counted_by"] = by_val
                    else:
                        it["is_display_counted"] = True
                        it["disp_counted_device"] = dev_val
                        it["disp_counted_by"] = by_val
                        it["is_counted"] = bool(it.get("is_warehouse_counted", False))
                    it["counted_at"] = datetime.now().isoformat()
                    it["counted_device"] = dev_val
                    it["counted_by"] = by_val
                    break

            self._render_worksheet()
            self._reset_input_form()
            self._dirty_parent = True

        def _on_err(err):
            self._is_saving = False
            if not self.winfo_exists():
                return
            self._apply_phase_lock()
            show_error("Gagal", err, parent=self)
            if "terkunci" in str(err).lower() or "tahap" in str(err).lower():
                self.load_items()

        run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)
        return "break"

    def _complete_active_phase(self):
        phase = self._active_phase()
        if phase == "COMPLETED":
            return
        if phase == "WAREHOUSE":
            uncnt = sum(1 for it in self.items if not it.get("is_warehouse_counted"))
            label_loc, api_fn = "Gudang", api_client.complete_stock_opname_warehouse
            next_msg = "Tahap 2 (Hitung Display/Toko) akan langsung dibuka setelah ini."
        else:
            uncnt = sum(1 for it in self.items if not it.get("is_display_counted"))
            label_loc, api_fn = "Display / Toko", api_client.complete_stock_opname_display
            next_msg = "Sesi KKSO siap dilanjutkan ke Rekonsiliasi & Finalisasi."

        mode = "reject"
        if uncnt > 0:
            if not messagebox.askyesno(
                f"Selesaikan Hitung {label_loc}",
                f"Masih terdapat {uncnt} produk yang belum dihitung di lokasi {label_loc}.\n\n"
                f"Produk yang belum dihitung akan dianggap bernilai 0 di lokasi {label_loc}.\n"
                f"{next_msg}\n\nYakin selesaikan tahap {label_loc}?",
                parent=self,
            ):
                return
            mode = "zero"
        else:
            if not messagebox.askyesno(
                f"Selesaikan Hitung {label_loc}",
                f"Seluruh produk di lokasi {label_loc} sudah dihitung.\n\n{next_msg}\n\nLanjutkan?",
                parent=self,
            ):
                return

        self.btn_complete_phase.configure(state="disabled", text="Menyelesaikan Tahap...")

        def _task():
            return api_fn(self.session_data["id"], uncounted_mode=mode)

        def _on_done(res):
            if not self.winfo_exists():
                return
            if res:
                for k in ("warehouse_count_status", "display_count_status", "active_phase"):
                    if k in res:
                        self.session_data[k] = res[k]
            messagebox.showinfo("Tahap Selesai", res.get("message", f"Tahap {label_loc} selesai."), parent=self)
            self.load_items()
            self._dirty_parent = False
            if self.on_updated:
                self.on_updated()

        def _on_err(err):
            if not self.winfo_exists():
                return
            self._apply_phase_lock()
            show_error("Gagal Menyelesaikan Tahap", err, parent=self)

        run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)

    def _go_to_reconciliation(self):
        if self._active_phase() != "COMPLETED":
            messagebox.showwarning(
                "Tahap Hitung Belum Selesai",
                "Selesaikan perhitungan lokasi Gudang dan lokasi Display terlebih dahulu sebelum masuk ke Draft Rekonsiliasi & Finalisasi.",
                parent=self,
            )
            return
        st = self.session_data.get("status")
        if st == "IN_PROGRESS":
            if messagebox.askyesno(
                "Kunci Hitungan Awal & Masuk Draft Rekonsiliasi",
                "Apakah Anda ingin mengunci hitungan fisik awal (Tahap 1) dan melanjutkan ke Draft Rekonsiliasi?\n\n"
                "• Hitungan fisik awal akan disimpan sebagai baseline permanen untuk analisis ketelitian petugas.\n"
                "• Perbaikan atas selisih setelah ini akan dicatat terpisah pada riwayat audit revisi.\n\n"
                "Lanjutkan ke Draft Rekonsiliasi?",
                parent=self
            ):
                def _task():
                    return api_client.lock_stock_opname_draft(self.session_data["id"])

                def _on_done(res):
                    if not self.winfo_exists():
                        return
                    self.session_data["status"] = "DRAFT_RECONCILED"
                    dlg = KKSOReconciliationDialog(self.master, session_data=self.session_data, on_finalized=self.on_updated)
                    center_window(dlg, 1180, 750, self.winfo_toplevel())
                    self.destroy()

                def _on_err(err):
                    if not self.winfo_exists():
                        return
                    show_error("Gagal Mengunci Draft", err, parent=self)

                run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)
        else:
            dlg = KKSOReconciliationDialog(self.master, session_data=self.session_data, on_finalized=self.on_updated)
            center_window(dlg, 1180, 750, self.winfo_toplevel())
            self.destroy()


# =============================================================================
# DIALOG: INPUT KOREKSI / REVISI HITUNG ULANG SELISIH KKSO
# =============================================================================
class KKSORevisionDialog(StandardModal):
    def __init__(self, parent, session_id, item_data, on_revised=None):
        self.session_id = session_id
        self.item_data = item_data
        self.on_revised = on_revised

        p_name = item_data.get("product_name", "Produk")
        super().__init__(
            parent,
            title=f"Koreksi Hitung Ulang: {p_name[:35]}",
            width=640,
            height=580,
            icon_symbol="",
            subtitle=f"Barcode: {item_data.get('product_barcode', '-')} | Satuan: {item_data.get('unit', 'PCS')}",
            resizable=False
        )

        self._build_ui()
        self._update_calc()

    def _build_ui(self):
        # 1. Action Button in bottom bar
        self.btn_save = create_btn_success(
            self.bottom_bar, text="Simpan Koreksi Revisi", size="sm",
            command=self._submit_revision
        )
        self.btn_save.pack(side="right", padx=(0, 8))

        # 2. Main Card
        card = tk.Frame(self.card_container, bg=BG_MODAL_CARD, padx=16, pady=12)
        card.pack(fill="both", expand=True)

        # Baseline Info Grid (Blind Audit - Pure Physical Reference, No System Stock)
        info_card = tk.Frame(card, bg=BG_INPUT_MUTED, padx=12, pady=10, relief="solid", bd=1, highlightbackground=BORDER_DEFAULT)
        info_card.pack(fill="x", pady=(0, 10))
        info_card.columnconfigure(0, weight=1)
        info_card.columnconfigure(1, weight=1)
        info_card.columnconfigure(2, weight=1)

        init_disp = self.item_data.get("physical_qty_display", 0)
        init_wh = self.item_data.get("physical_qty_warehouse", 0)
        init_tot = self.item_data.get("initial_total_physical_qty") or self.item_data.get("total_physical_qty", 0)
        unit_str = self.item_data.get("unit", "PCS")

        f0 = tk.Frame(info_card, bg=BG_INPUT_MUTED)
        f0.grid(row=0, column=0, sticky="w")
        tk.Label(f0, text="Fisik Toko Awal", font=FONT_MICRO, fg=TEXT_MUTED, bg=BG_INPUT_MUTED).pack(anchor="w")
        tk.Label(f0, text=f"{init_disp} {unit_str}", font=FONT_SUB_SECTION, fg=TEXT_PRIMARY, bg=BG_INPUT_MUTED).pack(anchor="w")

        f1 = tk.Frame(info_card, bg=BG_INPUT_MUTED)
        f1.grid(row=0, column=1, sticky="w")
        tk.Label(f1, text="Fisik Gudang Awal", font=FONT_MICRO, fg=TEXT_MUTED, bg=BG_INPUT_MUTED).pack(anchor="w")
        tk.Label(f1, text=f"{init_wh} {unit_str}", font=FONT_SUB_SECTION, fg=TEXT_PRIMARY, bg=BG_INPUT_MUTED).pack(anchor="w")

        f2 = tk.Frame(info_card, bg=BG_INPUT_MUTED)
        f2.grid(row=0, column=2, sticky="w")
        tk.Label(f2, text="Total Fisik Awal", font=FONT_MICRO, fg=TEXT_MUTED, bg=BG_INPUT_MUTED).pack(anchor="w")
        tk.Label(f2, text=f"{init_tot} {unit_str}", font=FONT_SUB_SECTION, fg=COLOR_PRIMARY, bg=BG_INPUT_MUTED).pack(anchor="w")

        # Form Inputs
        form_box = tk.Frame(card, bg=BG_MODAL_CARD)
        form_box.pack(fill="x", pady=(0, 6))

        tk.Label(form_box, text="Fisik Hasil Hitung Ulang - Display/Toko *", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_MODAL_CARD).pack(anchor="w", pady=(4, 2))
        self.ent_disp = tk.Entry(
            form_box, font=FONT_EMPHASIS, bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="solid", bd=1,
            highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_DEFAULT
        )
        self.ent_disp.insert(0, str(init_disp))
        self.ent_disp.pack(fill="x", ipady=3, pady=(0, 6))
        self.ent_disp.bind("<KeyRelease>", lambda e: self._update_calc())
        attach_focus_lifecycle(self.ent_disp)

        tk.Label(form_box, text="Fisik Hasil Hitung Ulang - Gudang *", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_MODAL_CARD).pack(anchor="w", pady=(2, 2))
        self.ent_wh = tk.Entry(
            form_box, font=FONT_EMPHASIS, bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="solid", bd=1,
            highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_DEFAULT
        )
        self.ent_wh.insert(0, str(init_wh))
        self.ent_wh.pack(fill="x", ipady=3, pady=(0, 6))
        self.ent_wh.bind("<KeyRelease>", lambda e: self._update_calc())
        attach_focus_lifecycle(self.ent_wh)

        tk.Label(form_box, text="Alasan Koreksi / Investigasi Selisih *", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_MODAL_CARD).pack(anchor="w", pady=(2, 2))
        reasons = [
            "Barang terselip di bawah/belakang rak lain",
            "Salah hitung kemasan (Karton/Pack vs Satuan)",
            "Barang rusak / expired belum dibuatkan retur",
            "Salah input kasir / barcode tertukar saat hitung awal",
            "Stok ditemukan di area penerimaan gudang",
            "Stok hilang / selisih murni (Final)",
            "Lainnya (Ketik keterangan)"
        ]
        self.cb_reason = ttk.Combobox(form_box, values=reasons, state="readonly", font=FONT_CAPTION)
        self.cb_reason.set(reasons[0])
        self.cb_reason.pack(fill="x", ipady=3, pady=(0, 4))
        self.cb_reason.bind("<<ComboboxSelected>>", self._on_reason_select)

        self.ent_reason_custom = tk.Entry(
            form_box, font=FONT_CAPTION, bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="solid", bd=1,
            highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_DEFAULT
        )
        self.ent_reason_custom.insert(0, reasons[0])
        self.ent_reason_custom.pack(fill="x", ipady=3, pady=(0, 6))
        attach_focus_lifecycle(self.ent_reason_custom)

        # Live calculation preview (Pure Total Physical)
        self.lbl_calc_preview = tk.Label(
            card, text=f"Total Hitungan Fisik Baru: 0 {unit_str}",
            font=FONT_LABEL, fg=COLOR_PRIMARY, bg=BG_INPUT_MUTED, relief="solid", bd=1, padx=8, pady=6,
            highlightbackground=BORDER_DEFAULT
        )
        self.lbl_calc_preview.pack(fill="x", pady=(4, 0))
        self._update_calc()

    def _on_reason_select(self, event=None):
        if self.cb_reason.get() == "Lainnya (Ketik keterangan)":
            self.ent_reason_custom.delete(0, "end")
            self.ent_reason_custom.focus_set()
        else:
            self.ent_reason_custom.delete(0, "end")
            self.ent_reason_custom.insert(0, self.cb_reason.get())

    def _update_calc(self):
        try:
            d = float(self.ent_disp.get().strip().replace(",", ".") or "0")
            w = float(self.ent_wh.get().strip().replace(",", ".") or "0")
            tot = round(d + w, 3)
            unit_str = self.item_data.get("unit", "PCS")
            tot_str = f"{tot:g}" if isinstance(tot, float) else str(tot)
            self.lbl_calc_preview.configure(
                text=f"Total Hitungan Fisik Baru: {tot_str} {unit_str}"
            )
        except Exception:
            pass

    def _submit_revision(self):
        try:
            d = float(self.ent_disp.get().strip().replace(",", ".") or "0")
            w = float(self.ent_wh.get().strip().replace(",", ".") or "0")
            if d < 0 or w < 0:
                raise Exception("Jumlah fisik tidak boleh negatif!")
        except ValueError:
            messagebox.showerror("Input Salah", "Jumlah fisik harus berupa angka numerik valid!", parent=self)
            return
        except Exception as e:
            show_error("Validasi Input", e, parent=self)
            return

        reason = self.ent_reason_custom.get().strip() or self.cb_reason.get()
        if not reason:
            messagebox.showerror("Wajib Diisi", "Pilih atau isi alasan koreksi selisih!", parent=self)
            return

        self.btn_save.configure(state="disabled", text="Menyimpan Koreksi...")

        def _task():
            return api_client.submit_stock_opname_revision(
                session_id=self.session_id,
                item_id=self.item_data["id"],
                revised_display_qty=d,
                revised_warehouse_qty=w,
                revision_reason=reason
            )

        def _on_done(res):
            if not self.winfo_exists():
                return
            messagebox.showinfo("Koreksi Tersimpan", f"Koreksi hitung ulang produk '{self.item_data.get('product_name')}' berhasil dicatat ke riwayat audit revisi!", parent=self)
            self.close_modal()
            if self.on_revised:
                self.on_revised()

        def _on_err(err):
            if not self.winfo_exists():
                return
            self.btn_save.configure(state="normal", text="Simpan Koreksi Revisi")
            show_error("Gagal", err, parent=self)

        run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)


# =============================================================================
# DIALOG: RIWAYAT LOG AUDIT REVISI KKSO
# =============================================================================
class KKSORevisionHistoryDialog(tk.Toplevel):
    def __init__(self, parent, session_id, opname_no):
        super().__init__(parent)
        self.session_id = session_id
        self.opname_no = opname_no

        self.title(f"Riwayat Log Audit Revisi Selisih: {opname_no}")
        _rw, _rh = clamp_window_geometry(self, 960, 560, apply_scale=True)
        self.geometry(f"{_rw}x{_rh}")
        self.minsize(min(_rw, 860), min(_rh, 480))
        self.resizable(True, True)
        self.configure(bg=BG_MAIN)
        self._close_modal = attach_toplevel_close_restore(self, parent, grab=True)

        self._build_ui()
        center_window(self, _rw, _rh, parent)
        self.load_revisions()
        self.focus_set()

    def _build_ui(self):
        # Header
        header = tk.Frame(self, bg=BG_MODAL_HEADER, height=60, padx=16, pady=10)
        header.pack(fill="x", side="top")

        lbl_badge = tk.Label(header, text="LOG", font=FONT_SECTION, bg=BG_SIDEBAR_HOVER, fg=TEXT_ON_DARK, padx=SP_8, pady=SP_4, relief="solid", bd=1)
        lbl_badge.pack(side="left", padx=(0, 12))

        title_box = tk.Frame(header, bg=BG_MODAL_HEADER)
        title_box.pack(side="left", fill="y")
        tk.Label(title_box, text=f"Riwayat Log Audit Koreksi Revisi KKSO: {self.opname_no}", font=FONT_SECTION, fg=TEXT_ON_DARK, bg=BG_MODAL_HEADER).pack(anchor="w")
        tk.Label(title_box, text="Daftar seluruh investigasi selisih dan hitung ulang yang telah dilakukan beserta alasan", font=FONT_MICRO, fg=TEXT_TEAL_LIGHT, bg=BG_MODAL_HEADER).pack(anchor="w")

        # Bottom bar
        bottom_bar = tk.Frame(self, bg=BG_MAIN, padx=16, pady=10)
        bottom_bar.pack(fill="x", side="bottom")

        btn_close = create_btn_secondary(
            bottom_bar, text="Tutup", size="md", command=self._close_modal
        )
        btn_close.pack(side="right")

        # Table Card
        card = tk.Frame(self, bg=BG_SURFACE_CARD, padx=SP_16, pady=12, relief="solid", bd=1, highlightbackground=BORDER_DEFAULT)
        card.pack(fill="both", expand=True, padx=SP_16, pady=(8, 8))

        cols = ("no", "time", "prod", "init_tot", "rev_tot", "init_diff", "rev_diff", "reason", "user")
        self.tree = ttk.Treeview(card, columns=cols, show="headings", selectmode="browse")
        self.tree.heading("no", text="No.")
        self.tree.heading("time", text="Waktu Revisi")
        self.tree.heading("prod", text="Nama Produk")
        self.tree.heading("init_tot", text="Fisik Awal")
        self.tree.heading("rev_tot", text="Fisik Baru")
        self.tree.heading("init_diff", text="Selisih Awal")
        self.tree.heading("rev_diff", text="Selisih Akhir")
        self.tree.heading("reason", text="Alasan Koreksi")
        self.tree.heading("user", text="Petugas")

        self.tree.column("no", width=35, anchor="center")
        self.tree.column("time", width=125, anchor="center")
        self.tree.column("prod", width=180, anchor="w")
        self.tree.column("init_tot", width=70, anchor="center")
        self.tree.column("rev_tot", width=70, anchor="center")
        self.tree.column("init_diff", width=80, anchor="center")
        self.tree.column("rev_diff", width=85, anchor="center")
        self.tree.column("reason", width=220, anchor="w")
        self.tree.column("user", width=100, anchor="center")

        scroll_y = ttk.Scrollbar(card, orient="vertical", command=self.tree.yview)
        scroll_x = ttk.Scrollbar(card, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=scroll_y.set, xscrollcommand=scroll_x.set)
        setup_treeview_zebra_striping(self.tree)

        scroll_x.pack(side="bottom", fill="x")
        self.tree.pack(side="left", fill="both", expand=True)
        scroll_y.pack(side="right", fill="y")

    def load_revisions(self):
        def _task():
            return api_client.get_stock_opname_revisions(self.session_id)

        def _on_done(res):
            if not self.winfo_exists():
                return
            for row in self.tree.get_children():
                self.tree.delete(row)

            if not res:
                self.tree.insert("", "end", values=("-", "-", "Belum ada riwayat revisi koreksi dicatat.", "-", "-", "-", "-", "-", "-"))
                return

            for idx, r in enumerate(res, 1):
                t_str = r.get("created_at", "")
                if t_str and "T" in str(t_str):
                    try:
                        dt = datetime.fromisoformat(str(t_str).replace("Z", ""))
                        t_str = dt.strftime("%d-%m-%Y %H:%M:%S")
                    except Exception:
                        pass

                i_diff = r.get("initial_variance_qty", 0)
                r_diff = r.get("revised_variance_qty", 0)

                self.tree.insert("", "end", values=(
                    idx,
                    t_str,
                    r.get("product_name", "-"),
                    r.get("initial_total_qty", 0),
                    r.get("revised_total_qty", 0),
                    f"{'+' if i_diff > 0 else ''}{i_diff}",
                    f"{'+' if r_diff > 0 else ''}{r_diff}",
                    r.get("revision_reason", "-"),
                    r.get("revised_by_name", "-")
                ), tags=(get_zebra_tag(idx - 1),))

        def _on_err(err):
            if not self.winfo_exists():
                return
            show_error("Gagal", err, parent=self)

        run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)


# =============================================================================
# DIALOG 3: REKONSILIASI LIVE MOVEMENT & FINALISASI PENYESUAIAN STOK
# =============================================================================
class KKSOReconciliationDialog(tk.Toplevel):
    def __init__(self, parent, session_data, on_finalized=None):
        super().__init__(parent)
        self.session_data = session_data
        self.on_finalized = on_finalized
        self.recon_data = None

        self.title(f"Draft Rekonsiliasi & Finalisasi: {session_data.get('opname_no')}")
        sw = self.winfo_screenwidth()
        sh = self.winfo_screenheight()
        dlg_w = min(1180, max(700, sw - 60))
        dlg_h = min(640, max(480, sh - 95))
        self.geometry(f"{dlg_w}x{dlg_h}")
        self.minsize(min(960, sw - 40), min(480, sh - 80))
        self.resizable(True, True)
        self.configure(bg=BG_MAIN)
        self._close_modal = attach_toplevel_close_restore(self, parent, grab=True)

        self._build_ui()
        center_window(self, dlg_w, dlg_h, parent)
        self.load_reconciliation()
        self.focus_set()

    def _build_ui(self):
        # 1. Header
        header = tk.Frame(self, bg=BG_MODAL_HEADER, height=65, padx=20, pady=10)
        header.pack(fill="x", side="top")

        lbl_badge = tk.Label(
            header, text="SO", font=FONT_PAGE_TITLE,
            bg=BG_SIDEBAR_HOVER, fg=TEXT_ON_DARK, padx=SP_8, pady=SP_2, relief="solid", bd=1
        )
        lbl_badge.pack(side="left", padx=(0, SP_16))

        title_box = tk.Frame(header, bg=BG_MODAL_HEADER)
        title_box.pack(side="left", fill="y")

        tk.Label(
            title_box, text=f"Draft Rekonsiliasi & Finalisasi: {self.session_data.get('opname_no')}",
            font=FONT_SECTION, fg=TEXT_ON_DARK, bg=BG_MODAL_HEADER
        ).pack(anchor="w")

        tk.Label(
            title_box, text="Tahap 2: Investigasi Selisih & Koreksi Hitung Ulang | Hitungan Fisik Awal Terkunci untuk Audit",
            font=FONT_CAPTION, fg=TEXT_TEAL_LIGHT, bg=BG_MODAL_HEADER
        ).pack(anchor="w")

        # 2. Bottom Action Buttons Bar (PACK BOTTOM FIRST)
        bottom_bar = tk.Frame(self, bg=BG_MAIN, padx=16, pady=10)
        bottom_bar.pack(fill="x", side="bottom")

        btn_cancel = create_btn_secondary(
            bottom_bar, text="Tutup Draft", size="md", command=self._close_modal
        )
        btn_cancel.pack(side="right")

        self.btn_finalize = create_btn_success(
            bottom_bar, text="Posting & Finalisasi Penyesuaian Stok", size="md",
            command=self._finalize_opname
        )
        self.btn_finalize.pack(side="right", padx=(0, 8))
        if not _has_perm(self.master, "inventory_opname_finalize"):
            self.btn_finalize.configure(state="disabled")

        btn_print = create_btn_primary(
            bottom_bar, text="Cetak Berita Acara KKSO", size="md",
            command=self._print_preview_kkso
        )
        btn_print.pack(side="left")

        btn_history = create_btn_outline(
            bottom_bar, text="Riwayat Log Revisi", size="md",
            command=self._open_revision_history
        )
        btn_history.pack(side="left", padx=(8, 0))

        # 3. Main Card Container
        card = tk.Frame(self, bg=BG_SURFACE_CARD, padx=16, pady=12, relief="solid", bd=1, highlightbackground=BORDER_DEFAULT)
        card.pack(fill="both", expand=True, padx=16, pady=(10, 10))

        # KPI Summary Mini-Cards Row (5 Cards)
        kpi_row = tk.Frame(card, bg=BG_SURFACE_CARD)
        kpi_row.pack(fill="x", pady=(0, 10))
        kpi_row.columnconfigure(0, weight=1)
        kpi_row.columnconfigure(1, weight=1)
        kpi_row.columnconfigure(2, weight=1)
        kpi_row.columnconfigure(3, weight=1)
        kpi_row.columnconfigure(4, weight=1)

        self.kpi_total = self._create_kpi_card(kpi_row, 0, "Total Produk", "0 Item", COLOR_PRIMARY, BG_INPUT_MUTED)
        self.kpi_accuracy = self._create_kpi_card(kpi_row, 1, "Akurasi Hitung Awal", "0%", COLOR_GREEN, BG_SUCCESS)
        self.kpi_surplus = self._create_kpi_card(kpi_row, 2, "Varian Lebih (+)", "0 Item", COLOR_BLUE, BG_INFO)
        self.kpi_deficit = self._create_kpi_card(kpi_row, 3, "Varian Kurang (-)", "0 Item", COLOR_RED, BG_ERROR)
        self.kpi_revised = self._create_kpi_card(kpi_row, 4, "Item Dikoreksi", "0 Item", COLOR_YELLOW, BG_WARNING)

        # Action and Filter Bar
        info_bar = tk.Frame(card, bg=BG_INPUT_MUTED, padx=10, pady=6, relief="solid", bd=1, highlightbackground=BORDER_DEFAULT)
        info_bar.pack(fill="x", pady=(0, 8))

        self.btn_recount = create_btn_warning(
            info_bar, text="Koreksi / Hitung Ulang Selisih", size="sm",
            command=self._open_revision_dialog
        )
        self.btn_recount.pack(side="left", padx=(0, 12))
        if not _has_perm(self.master, ["inventory_opname_count", "inventory_opname_finalize"]):
            self.btn_recount.configure(state="disabled")

        formula_lbl = tk.Label(
            info_bar,
            text="Rumus: Saldo Disesuaikan = Saldo Awal - Jual Berjalan + Masuk Berjalan | Selisih Final = Total Fisik - Saldo Disesuaikan",
            font=FONT_LABEL, fg=COLOR_PRIMARY, bg=BG_INPUT_MUTED
        )
        formula_lbl.pack(side="left")

        tk.Label(info_bar, text="Filter:", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_INPUT_MUTED).pack(side="left", padx=(20, 4))
        self.ent_filter = tk.Entry(
            info_bar, font=FONT_CAPTION, bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="solid", bd=1, width=16,
            highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_DEFAULT
        )
        self.ent_filter.pack(side="left", ipady=2)
        def _on_filter_changed(event=None):
            if hasattr(self, "paginator"):
                self.paginator.current_page = 1
            self._render_table()
        self.ent_filter.bind("<KeyRelease>", _on_filter_changed)
        attach_focus_lifecycle(self.ent_filter)

        btn_ref_live = create_btn_secondary(
            info_bar, text="Refresh Hitungan", size="sm",
            command=self.load_reconciliation
        )
        btn_ref_live.pack(side="right")

        self.paginator = TablePaginator(card, self._render_table, page_size=25, bg=BG_SURFACE_CARD, fg=TEXT_PRIMARY)
        self.paginator.pack(side="bottom", fill="x", pady=(6, 0))

        # Reconciliation Treeview Table
        tree_box = tk.Frame(card, bg=BG_SURFACE_CARD)
        tree_box.pack(fill="both", expand=True)

        cols = ("no", "barcode", "name", "cap_stk", "sales", "rcvd", "adj_stk", "init_tot", "phys_tot", "diff_qty", "diff_rp", "device", "counter", "status")
        self.tree = ttk.Treeview(tree_box, columns=cols, show="headings", selectmode="browse", height=11)
        self.tree.heading("no", text="No.")
        self.tree.heading("barcode", text="Barcode")
        self.tree.heading("name", text="Nama Produk")
        self.tree.heading("cap_stk", text="Awal (SO)")
        self.tree.heading("sales", text="Jual (-)")
        self.tree.heading("rcvd", text="Masuk (+)")
        self.tree.heading("adj_stk", text="Sistem")
        self.tree.heading("init_tot", text="F.Awal Tot")
        self.tree.heading("phys_tot", text="F.Final Tot")
        self.tree.heading("diff_qty", text="Selisih Final")
        self.tree.heading("diff_rp", text="Selisih (Rp)")
        self.tree.heading("device", text="Perangkat")
        self.tree.heading("counter", text="Dihitung Oleh")
        self.tree.heading("status", text="Status Audit")

        self.tree.column("no", width=35, anchor="center")
        self.tree.column("barcode", width=110, anchor="w")
        self.tree.column("name", width=210, anchor="w")
        self.tree.column("cap_stk", width=65, anchor="center")
        self.tree.column("sales", width=60, anchor="center")
        self.tree.column("rcvd", width=60, anchor="center")
        self.tree.column("adj_stk", width=65, anchor="center")
        self.tree.column("init_tot", width=75, anchor="center")
        self.tree.column("phys_tot", width=75, anchor="center")
        self.tree.column("diff_qty", width=80, anchor="center")
        self.tree.column("diff_rp", width=105, anchor="e")
        self.tree.column("device", width=85, anchor="center")
        self.tree.column("counter", width=145, anchor="w")
        self.tree.column("status", width=105, anchor="center")

        self.tree.tag_configure("surplus", background=BG_INFO, foreground=COLOR_BLUE)
        self.tree.tag_configure("deficit", background=BG_ERROR, foreground=COLOR_RED)
        self.tree.tag_configure("match", foreground=TEXT_PRIMARY)
        self.tree.tag_configure("revised", background=BG_WARNING, foreground=COLOR_YELLOW)
        self.tree.tag_configure("uncounted", background=BG_INPUT_MUTED, foreground=TEXT_MUTED)
        setup_treeview_zebra_striping(self.tree)

        scroll_y = ttk.Scrollbar(tree_box, orient="vertical", command=self.tree.yview)
        scroll_x = ttk.Scrollbar(tree_box, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=scroll_y.set, xscrollcommand=scroll_x.set)

        scroll_y.pack(side="right", fill="y")
        scroll_x.pack(side="bottom", fill="x")
        self.tree.pack(side="left", fill="both", expand=True)

        self.tree.bind("<Double-1>", lambda e: self._open_revision_dialog())
        self.tree.bind("<Return>", lambda e: self._open_revision_dialog())

    def _create_kpi_card(self, parent, col, title, initial_val, text_color, bg_color):
        f = tk.Frame(parent, bg=bg_color, padx=10, pady=8, relief="solid", bd=1, highlightbackground=BORDER_DEFAULT)
        f.grid(row=0, column=col, sticky="ew", padx=SP_4)
        tk.Label(f, text=title, font=FONT_LABEL, fg=TEXT_MUTED, bg=bg_color).pack(anchor="w")
        lbl_val = tk.Label(f, text=initial_val, font=FONT_SUB_SECTION, fg=text_color, bg=bg_color)
        lbl_val.pack(anchor="w", pady=(2, 0))
        return lbl_val

    def load_reconciliation(self):
        def _task():
            return api_client.get_stock_opname_reconciliation(self.session_data["id"])

        def _on_done(res):
            if not self.winfo_exists():
                return
            self.recon_data = res
            if hasattr(self, "paginator"):
                self.paginator.current_page = 1
            self._render_table()

        def _on_err(err):
            if not self.winfo_exists():
                return
            show_error("Gagal", err, parent=self)

        run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)

    def _render_table(self):
        if not self.recon_data:
            return

        summary = self.recon_data.get("summary", {})
        acc_info = self.recon_data.get("accuracy_analysis", {})

        tot_cnt = summary.get("total_items", 0)
        cnt_cnt = summary.get("counted_items", 0)
        surplus_cnt = summary.get("surplus_items", 0)
        deficit_cnt = summary.get("deficit_items", 0)
        net_amt = summary.get("net_difference_amount", 0.0)

        acc_pct = acc_info.get("first_count_accuracy_pct", 100.0)
        init_matched = acc_info.get("initial_matched_items", 0)
        revised_items = acc_info.get("revised_items_count", 0)

        self.kpi_total.configure(text=f"{tot_cnt} Item ({cnt_cnt} Dihitung)")
        self.kpi_accuracy.configure(text=f"{acc_pct:.1f}% ({init_matched}/{tot_cnt} Match)")
        self.kpi_surplus.configure(text=f"{surplus_cnt} Item")
        self.kpi_deficit.configure(text=f"{deficit_cnt} Item (Net: {format_rupiah(net_amt)})")
        self.kpi_revised.configure(text=f"{revised_items} Item Direvisi")

        q = self.ent_filter.get().strip().lower()
        for row in self.tree.get_children():
            self.tree.delete(row)

        items = self.recon_data.get("items", [])
        filtered = [
            it for it in items
            if not q or q in (it.get("product_name", "-") or "").lower()
            or q in (it.get("product_barcode", "-") or "").lower()
            or q in (it.get("product_sku", "-") or "").lower()
            or q in (it.get("category_name", "-") or "-").lower()
            or q in (it.get("counted_device") or "").lower()
            or q in (it.get("counted_by") or "").lower()
            or q in (it.get("wh_counted_device") or "").lower()
            or q in (it.get("wh_counted_by") or "").lower()
            or q in (it.get("disp_counted_device") or "").lower()
            or q in (it.get("disp_counted_by") or "").lower()
        ]
        sliced_items, start_idx = self.paginator.get_slice(filtered) if hasattr(self, "paginator") else (filtered, 0)

        for idx, it in enumerate(sliced_items, start_idx + 1):
            p_name = it.get("product_name", "-")
            p_bc = it.get("product_barcode", "-")
            diff_q = it.get("difference_qty", 0) or 0
            diff_q_str = format_qty_display(diff_q, signed=True)
            diff_rp = it.get("difference_amount", 0.0)
            is_cnt = it.get("is_counted", False)
            is_rev = it.get("is_revised", False)

            init_tot = it.get("initial_total_physical_qty") if is_cnt else it.get("total_physical_qty", 0)

            if not is_cnt:
                tag = "uncounted"
                stat_str = "Belum Hitung"
            elif is_rev:
                tag = "revised"
                stat_str = f"Revisi ({diff_q_str})"
            elif diff_q > 0:
                tag = "surplus"
                stat_str = f"{diff_q_str} (Lebih)"
            elif diff_q < 0:
                tag = "deficit"
                stat_str = f"{diff_q_str} (Kurang)"
            else:
                tag = "match"
                stat_str = "Sesuai"

            dev_str, by_str = _format_kkso_item_sources(it)
            self.tree.insert("", "end", iid=str(it["id"]), values=(
                idx,
                p_bc,
                p_name,
                format_qty_display(it.get("captured_system_stock", 0)),
                format_qty_display(it.get("sales_out_qty", 0)),
                format_qty_display(it.get("received_in_qty", 0)),
                format_qty_display(it.get("adjusted_system_stock", 0)),
                format_qty_display(init_tot),
                format_qty_display(it.get("total_physical_qty", 0)),
                diff_q_str,
                format_rupiah(diff_rp),
                dev_str,
                by_str,
                stat_str
            ), tags=(tag,))

    def _open_revision_dialog(self):
        if not _has_perm(self.master, ["inventory_opname_count", "inventory_opname_finalize"]):
            messagebox.showwarning("Akses Ditolak", "Anda tidak memiliki izin untuk melakukan koreksi / revisi hitungan KKSO.", parent=self)
            return
        sel = self.tree.selection()
        if not sel:
            messagebox.showwarning("Pilih Produk", "Pilih produk yang ingin dikoreksi / dihitung ulang pada tabel terlebih dahulu!", parent=self)
            return

        item_id = int(sel[0])
        items = self.recon_data.get("items", []) if self.recon_data else []
        target_item = next((it for it in items if it["id"] == item_id), None)
        if not target_item:
            messagebox.showerror("Error", "Data produk tidak ditemukan.", parent=self)
            return

        dlg = KKSORevisionDialog(self, session_id=self.session_data["id"], item_data=target_item, on_revised=self.load_reconciliation)

    def _open_revision_history(self):
        dlg = KKSORevisionHistoryDialog(self, session_id=self.session_data["id"], opname_no=self.session_data.get("opname_no", "KKSO"))

    def _finalize_opname(self):
        if not self.recon_data:
            return

        summary = self.recon_data.get("summary", {})
        uncnt = summary.get("uncounted_items", 0)
        cnt_cnt = summary.get("counted_items", 0)
        partial_only = False
        if uncnt > 0:
            if cnt_cnt <= 0:
                messagebox.showerror(
                    "Belum Ada Item Dihitung",
                    "Belum ada satupun produk yang dihitung fisik. Harap input hitungan fisik minimal 1 item terlebih dahulu.",
                    parent=self
                )
                return
            if not messagebox.askyesno(
                "Finalisasi Parsial (Sebagian Item)?",
                f"Terdapat {uncnt} produk yang belum dihitung fisik ({cnt_cnt} item sudah dihitung).\n\n"
                f"Klik YA untuk menyesuaikan & memfinalisasi HANYA {cnt_cnt} item yang SUDAH dihitung saja, atau TIDAK untuk kembali melengkapi hitungan.",
                parent=self
            ):
                return
            partial_only = True

        net_amt = summary.get("net_difference_amount", 0.0)
        net_qty = summary.get("net_difference_qty", 0)
        recon_items = self.recon_data.get("items") or []
        relevant_items = [it for it in recon_items if (not partial_only or it.get("is_counted"))]
        abs_total_diff = (
            sum(abs(float(it.get("difference_amount") or 0.0)) for it in relevant_items)
            if relevant_items else abs(float(net_amt or 0.0))
        )

        confirm_msg = (
            f"Anda akan memposting dan memfinalisasi Sesi KKSO '{self.session_data.get('opname_no')}'.\n\n"
            f"Ringkasan Penyesuaian Stok Toko:\n"
            f"• Cakupan Finalisasi: {'Hanya Item Terhitung (' + str(cnt_cnt) + ' item)' if partial_only else 'Seluruh Item Sesi'}\n"
            f"• Total Selisih Qty: {format_qty_display(net_qty, signed=True)} Unit\n"
            f"• Total Nilai Varian: {format_rupiah(net_amt)}\n\n"
            f"Saldo stok toko akan disesuaikan secara permanen ke database dan riwayat audit Stock Movement akan dicatat.\n\n"
            f"Lanjutkan finalisasi?"
        )

        if not messagebox.askyesno("Konfirmasi Finalisasi KKSO", confirm_msg, parent=self):
            return

        def _execute_finalize(sup_username=None, sup_password=None):
            self.btn_finalize.configure(state="disabled", text="Memposting Penyesuaian...")

            def _task():
                res = api_client.finalize_stock_opname(
                    self.session_data["id"],
                    notes="Finalisasi KKSO Parsial" if partial_only else "Finalisasi KKSO Terverifikasi",
                    force_finalize_high_variance=bool(abs_total_diff > 10_000_000),
                    partial_counted_only=partial_only,
                    supervisor_username=sup_username,
                    supervisor_password=sup_password,
                )
                # Fetch latest finalized reconciliation off the UI thread for Official Final Berita Acara
                try:
                    final_recon = api_client.get_stock_opname_reconciliation(self.session_data["id"])
                except Exception:
                    final_recon = None
                return res, final_recon

            def _on_done(payload_res):
                if not self.winfo_exists():
                    return
                res, final_recon = payload_res
                messagebox.showinfo(
                    "Finalisasi Berhasil",
                    f"Sesi Stock Opname '{self.session_data.get('opname_no')}' berhasil difinalisasi!\n\n"
                    f"{res.get('adjusted_items_count', 0)} item berhasil disesuaikan secara permanen ke saldo stok toko.\n\n"
                    f"Sistem akan menampilkan Berita Acara Resmi Finalisasi Penyesuaian Stok.",
                    parent=self
                )

                final_doc = generate_berita_acara_text(final_recon or self.recon_data, is_final=True)

                doc_dlg = KKSODocumentPreviewDialog(self.master, doc_text=final_doc, opname_no=self.session_data.get("opname_no", "KKSO"))
                center_window(doc_dlg, 1080, 740, self.winfo_toplevel())

                self._close_modal()
                if self.on_finalized:
                    self.on_finalized()

            def _on_err(err):
                if not self.winfo_exists():
                    return
                self.btn_finalize.configure(state="normal", text="Posting & Finalisasi Penyesuaian Stok")
                show_error("Gagal Finalisasi", err, parent=self)

            run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)

        if abs_total_diff > 10_000_000:
            main_app = getattr(self.master, "main_app", None)
            cur_u = getattr(main_app, "current_user", None) or {}
            cur_role = str(cur_u.get("role") or "").strip().lower()
            is_mgr = cur_role in ("admin", "supervisor") or bool(cur_u.get("is_manager"))
            if is_mgr:
                if not messagebox.askyesno(
                    "Persetujuan Varian Selisih Tinggi",
                    f"PERINGATAN: Total nilai varian absolut ({format_rupiah(abs_total_diff)}) melebihi ambang batas pengendalian internal (Rp 10.000.000).\n\nApakah Anda menyetujui penyesuaian nilai tinggi ini?",
                    parent=self
                ):
                    return
                _execute_finalize()
            else:
                from desktop.views.supervisor_override_dialog import SupervisorOverrideDialog
                SupervisorOverrideDialog(
                    self,
                    action_name=f"Finalisasi KKSO Varian Tinggi ({format_rupiah(abs_total_diff)})",
                    required_permission="inventory_opname_finalize",
                    include_credentials=True,
                    on_authorized=lambda res: _execute_finalize(
                        sup_username=res.get("_supervisor_username"),
                        sup_password=res.get("_supervisor_password"),
                    ),
                )
            return

        _execute_finalize()

    def _print_preview_kkso(self):
        if not self.recon_data:
            return
        is_final = (self.session_data.get("status") == "FINALIZED")
        full_doc = generate_berita_acara_text(self.recon_data, is_final=is_final)
        session = self.recon_data.get("session", {})
        dlg = KKSODocumentPreviewDialog(self, doc_text=full_doc, opname_no=session.get("opname_no", "KKSO"))
        center_window(dlg, 1080, 740, self.winfo_toplevel())


# =============================================================================
# HELPER: GENERATE MONOSPACED BERITA ACARA KKSO TEXT
# =============================================================================
def generate_berita_acara_text(recon_data, is_final=False):
    if not recon_data:
        return ""

    session = recon_data.get("session", {})
    items = recon_data.get("items", [])
    summary = recon_data.get("summary", {})
    acc_info = recon_data.get("accuracy_analysis", {})

    now_str = datetime.now().strftime("%d-%m-%Y %H:%M:%S")
    st_str = session.get("start_time", "-")
    if st_str and "T" in str(st_str):
        try:
            dt = datetime.fromisoformat(str(st_str).replace("Z", ""))
            st_str = dt.strftime("%d-%m-%Y %H:%M:%S")
        except Exception:
            st_str = str(st_str)[:19]

    end_str = session.get("end_time", "-")
    if end_str and "T" in str(end_str):
        try:
            dt = datetime.fromisoformat(str(end_str).replace("Z", ""))
            end_str = dt.strftime("%d-%m-%Y %H:%M:%S")
        except Exception:
            end_str = str(end_str)[:19]

    TOTAL_WIDTH = 121
    sep_double = "=" * TOTAL_WIDTH
    sep_single = "-" * TOTAL_WIDTH

    title_doc = "BERITA ACARA RESMI PENYESUAIAN STOK OPNAME (KKSO)" if is_final else "BERITA ACARA STOCK OPNAME (KKSO)"

    lines = []
    lines.append(sep_double)
    lines.append(title_doc.center(TOTAL_WIDTH))
    lines.append("TOKOKU RETAIL SYSTEM".center(TOTAL_WIDTH))
    lines.append(sep_double)

    if is_final:
        lines.append(" STATUS DOKUMEN    : RESMI / FINAL (PENYESUAIAN SALDO STOK TELAH DIBUKUKAN KE DATABASE)")
    else:
        lines.append(" STATUS DOKUMEN    : DRAFT REKONSILIASI / HASIL HITUNGAN AUDIT FISIK")

    lines.append(f" No. KKSO          : {session.get('opname_no', '-')}")
    lines.append(f" Toko / Cabang     : {session.get('store_name', '-')}")
    cakupan_str = _format_kkso_scope(session, short=False)
    lines.append(f" Tipe Cakupan      : {cakupan_str}")
    lines.append(f" Waktu Mulai       : {st_str}")
    if is_final and end_str and end_str != "-":
        lines.append(f" Waktu Finalisasi  : {end_str}")
    lines.append(f" Waktu Cetak       : {now_str}")
    lines.append(f" Petugas Pelaksana : {session.get('created_by_name', '-')}")
    if session.get("counting_devices") and session.get("counting_devices") != "-":
        lines.append(f" Perangkat Hitung  : {session.get('counting_devices')}")
    if session.get("counting_operators") and session.get("counting_operators") != "-":
        lines.append(f" Tim Penghitung    : {session.get('counting_operators')}")
    if is_final and session.get('finalized_by_name'):
        lines.append(f" Supervisor/Final  : {session.get('finalized_by_name')}")
    lines.append(sep_single)

    # Exact 121-character monospaced tabular format
    col_fmt = " {no:>3}  {bc:<14}  {name:<26}  {cap:>5}  {sales:>5}  {rcvd:>5}  {disp:>6}  {wh:>6}  {tot:>6}  {diff:>8}  {val:>16}"

    lines.append(col_fmt.format(
        no="No", bc="Barcode", name="Nama Produk", cap="Awal", sales="Jual", rcvd="Msk",
        disp="F.Toko", wh="F.Gdng", tot="F.Tot", diff="Selisih", val="Nilai Varian"
    ))
    lines.append(sep_single)

    for idx, it in enumerate(items, 1):
        p_name = str(it.get("product_name", "-"))[:26]
        p_bc = str(it.get("product_barcode", "-"))[:14]
        cap = format_qty_display(it.get("captured_system_stock") or 0)
        sales = format_qty_display(it.get("sales_out_qty") or 0)
        rcvd = format_qty_display(it.get("received_in_qty") or 0)
        f_disp = format_qty_display(it.get("physical_qty_display") or 0)
        f_wh = format_qty_display(it.get("physical_qty_warehouse") or 0)
        f_tot = format_qty_display(it.get("total_physical_qty") or 0)
        diff_str = format_qty_display(it.get("difference_qty") or 0, signed=True)
        diff_rp = format_rupiah(it.get("difference_amount") or 0)

        lines.append(col_fmt.format(
            no=idx, bc=p_bc, name=p_name, cap=cap, sales=sales, rcvd=rcvd,
            disp=f_disp, wh=f_wh, tot=f_tot, diff=diff_str, val=diff_rp
        ))

    lines.append(sep_double)
    lines.append(" RINGKASAN & ANALISIS KETELITIAN STOCK OPNAME:")
    lines.append(f" • Total Produk Diaudit          : {summary.get('total_items', 0)} Item")
    lines.append(f" • Akurasi Hitung Pertama        : {float(acc_info.get('first_count_accuracy_pct') or 100.0):.1f}% ({acc_info.get('initial_matched_items', 0)} Item Match Sejak Awal)")
    lines.append(f" • Item Dikoreksi (Revisi Ulang) : {acc_info.get('revised_items_count', 0)} Item")
    lines.append(f" • Varian Lebih Akhir (+)        : {summary.get('surplus_items', 0)} Item")
    lines.append(f" • Varian Kurang Akhir (-)       : {summary.get('deficit_items', 0)} Item")
    net_qty_str = format_qty_display(summary.get('net_difference_qty') or 0, signed=True)
    lines.append(f" • Total Selisih Fisik Final     : {net_qty_str} Unit")
    lines.append(f" • Total Nilai Varian Final      : {format_rupiah(summary.get('net_difference_amount') or 0.0)}")
    if is_final:
        lines.append(" • Catatan Penyesuaian Database  : Saldo stok toko telah disesuaikan dan mutasi audit STOCK_OPNAME dicatat.")
    lines.append(sep_double)
    lines.append("\n" + "TANDA TANGAN & PENGESAHAN HASIL AUDIT".center(TOTAL_WIDTH) + "\n")
    lines.append("        Petugas Pelaksana                      Supervisor Toko                          Store Manager       \n\n\n")
    lines.append("   (                         )        (                         )        (                         )")
    lines.append(sep_double)

    return "\n".join(lines)


# =============================================================================
# DIALOG 4: PRATINJAU CETAK DOKUMEN BERITA ACARA KKSO
# =============================================================================
class KKSODocumentPreviewDialog(tk.Toplevel):
    def __init__(self, parent, doc_text="", opname_no="KKSO"):
        super().__init__(parent)
        self.doc_text = doc_text
        self.opname_no = opname_no

        self.title(f"Pratinjau Dokumen Berita Acara KKSO: {opname_no}")
        sw = self.winfo_screenwidth()
        sh = self.winfo_screenheight()
        dlg_w = min(1080, max(600, sw - 60))
        dlg_h = min(640, max(480, sh - 95))
        self.geometry(f"{dlg_w}x{dlg_h}")
        self.minsize(min(880, sw - 40), min(480, sh - 80))
        self.resizable(True, True)
        self.configure(bg=BG_MAIN)
        self._close_modal = attach_toplevel_close_restore(self, parent, grab=True)

        self._build_ui()
        center_window(self, dlg_w, dlg_h, parent)
        self.focus_set()

    def _build_ui(self):
        # 1. Header
        header = tk.Frame(self, bg=BG_MODAL_HEADER, height=65, padx=20, pady=10)
        header.pack(fill="x", side="top")

        lbl_badge = tk.Label(
            header, text="BA", font=FONT_PAGE_TITLE,
            bg=BG_SIDEBAR_HOVER, fg=TEXT_ON_DARK, padx=SP_8, pady=SP_2, relief="solid", bd=1
        )
        lbl_badge.pack(side="left", padx=(0, SP_16))

        title_box = tk.Frame(header, bg=BG_MODAL_HEADER)
        title_box.pack(side="left", fill="y")

        tk.Label(
            title_box, text=f"Pratinjau Dokumen Berita Acara KKSO: {self.opname_no}",
            font=FONT_SECTION, fg=TEXT_ON_DARK, bg=BG_MODAL_HEADER
        ).pack(anchor="w")

        tk.Label(
            title_box, text="Dokumen Audit Siap Dicetak / Disimpan untuk Arsip & Pengesahan Manajemen Toko",
            font=FONT_CAPTION, fg=TEXT_TEAL_LIGHT, bg=BG_MODAL_HEADER
        ).pack(anchor="w")

        # 2. Bottom Action Bar (PACK BOTTOM FIRST)
        bottom_bar = tk.Frame(self, bg=BG_MAIN, padx=16, pady=10)
        bottom_bar.pack(fill="x", side="bottom")

        btn_close = create_btn_secondary(
            bottom_bar, text="Tutup", size="md", command=self._close_modal
        )
        btn_close.pack(side="right")

        btn_print = create_btn_primary(
            bottom_bar, text="Kirim ke Printer", size="md",
            command=self._do_print
        )
        btn_print.pack(side="right", padx=(0, 8))

        btn_save = create_btn_success(
            bottom_bar, text="Simpan Teks (.txt)", size="md",
            command=self._do_save_file
        )
        btn_save.pack(side="right", padx=(0, 8))

        btn_copy = create_btn_outline(
            bottom_bar, text="Salin Semua Teks", size="md",
            command=self._do_copy
        )
        btn_copy.pack(side="left")

        # 3. Main Card Container (Paper Simulation)
        card = tk.Frame(self, bg=BG_SURFACE_CARD, padx=16, pady=12, relief="solid", bd=1, highlightbackground=BORDER_DEFAULT)
        card.pack(fill="both", expand=True, padx=16, pady=(10, 10))

        txt_frame = tk.Frame(card, bg=TEXT_PRIMARY, relief="solid", bd=1, highlightbackground=BORDER_DEFAULT)
        txt_frame.pack(fill="both", expand=True)

        self.txt = tk.Text(
            txt_frame, font=FONT_MONO, bg=TEXT_PRIMARY, fg=BG_INPUT_MUTED,
            insertbackground=TEXT_ON_DARK, selectbackground=COLOR_BLUE, selectforeground=TEXT_ON_DARK,
            wrap="none", padx=12, pady=12
        )
        self.txt.insert("1.0", self.doc_text)
        self.txt.configure(state="disabled")

        scroll_y = ttk.Scrollbar(txt_frame, orient="vertical", command=self.txt.yview)
        scroll_x = ttk.Scrollbar(txt_frame, orient="horizontal", command=self.txt.xview)
        self.txt.configure(yscrollcommand=scroll_y.set, xscrollcommand=scroll_x.set)

        scroll_y.pack(side="right", fill="y")
        scroll_x.pack(side="bottom", fill="x")
        self.txt.pack(side="left", fill="both", expand=True)

    def _do_copy(self):
        self.clipboard_clear()
        self.clipboard_append(self.doc_text)
        messagebox.showinfo("Tersalin", "Seluruh teks Berita Acara KKSO berhasil disalin ke clipboard!", parent=self)

    def _do_save_file(self):
        from tkinter import filedialog
        default_fname = f"Berita_Acara_{self.opname_no}_{datetime.now().strftime('%Y%m%d')}.txt"
        file_path = filedialog.asksaveasfilename(
            parent=self,
            defaultextension=".txt",
            filetypes=[("Text File", "*.txt"), ("All Files", "*.*")],
            initialfile=default_fname
        )
        if file_path:
            try:
                with open(file_path, "w", encoding="utf-8") as f:
                    f.write(self.doc_text)
                messagebox.showinfo("Tersimpan", f"Dokumen Berita Acara berhasil disimpan ke:\n{file_path}", parent=self)
            except Exception as e:
                messagebox.showerror("Gagal Simpan", f"Gagal menyimpan file: {e}", parent=self)

    def _do_print(self):
        import html
        import tempfile
        import webbrowser

        doc_snapshot = str(self.doc_text or "")
        op_no = str(getattr(self, "opname_no", "KKSO") or "KKSO")

        def _task():
            html_content = (
                "<!DOCTYPE html><html><head><meta charset='utf-8'>"
                f"<title>Berita Acara KKSO - {html.escape(op_no)}</title>"
                "<style>"
                "@page { size: A4 landscape; margin: 10mm; }"
                "body { margin: 0; font-family: Consolas, 'Courier New', monospace; color: #0f172a; }"
                "pre { font-family: Consolas, 'Courier New', monospace; font-size: 9pt; line-height: 1.35; margin: 0; white-space: pre; }"
                "</style></head>"
                "<body>"
                f"<pre>{html.escape(doc_snapshot)}</pre>"
                "<script>window.onload=function(){window.print();};</script>"
                "</body></html>"
            )
            with tempfile.NamedTemporaryFile(mode="w", suffix=".html", delete=False, encoding="utf-8") as tf:
                tf.write(html_content)
                return tf.name

        def _on_done(tmp_path):
            if not self.winfo_exists():
                return
            try:
                webbrowser.open(f"file:///{os.path.abspath(tmp_path).replace(os.sep, '/')}")
            except Exception as ex:
                messagebox.showerror("Gagal Cetak", f"Gagal membuka jendela cetak A4: {ex}", parent=self)

        def _on_err(err):
            if self.winfo_exists():
                messagebox.showerror("Gagal Cetak", f"Pengecualian saat mencetak: {err}", parent=self)

        run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)


