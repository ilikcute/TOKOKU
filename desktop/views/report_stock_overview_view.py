import csv
from desktop.export_helper import export_records_to_csv, export_treeview_to_excel, has_openpyxl
from datetime import datetime
import tkinter as tk
from tkinter import ttk, messagebox, filedialog
import customtkinter as ctk

HAS_OPENPYXL = has_openpyxl()

from desktop.styles import (
    safe_after,
    BG_ERROR_CONTAINER,
    BG_INPUT_FIELD,
    BG_MAIN,
    BG_SURFACE,
    BG_SURFACE_CARD,
    BG_WARNING_CONTAINER,
    BORDER_DEFAULT,
    COLOR_BLUE,
    COLOR_CYAN,
    COLOR_GREEN,
    COLOR_PRIMARY,
    COLOR_RED,
    COLOR_RED_HOVER,
    COLOR_WARNING,
    COLOR_YELLOW_HOVER,
    FONT_NAME,
    TEXT_MUTED,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
    format_rupiah,
    get_zebra_tag,
    setup_treeview_zebra_striping,
)
from desktop.spacing import (
    SP_0,
    SP_4,
    SP_8,
    SP_12,
    SP_16,
)
from desktop.api_client import api_client, run_in_background
from desktop.config import client_config
from desktop.locale_id import get_now_wib, format_qty_display
from desktop.export_helper import format_export_error
from desktop.views.button_helper import (
    create_btn_primary,
    create_btn_success,
    create_btn_secondary,
    create_btn_outline,
)
from desktop.views.pagination_helper import TablePaginator
from desktop.views.view_mixins import KPICardMixin
from desktop.design_system import (
    ds_filter_combobox,
    ds_filter_label,
    ds_search_entry,
)
from desktop.views.report_stock_card_view import ReportStockCardView
from desktop.views.report_movement_summary_view import ReportMovementSummaryView
from desktop.styles import FONT_LABEL


class ReportStockPositionTab(KPICardMixin, tk.Frame):
    """
    📦 Sub-Tab 1: Posisi & Saldo Stok Barang (Current Stock Balance & Valuation Report)
    Memuat seluruh katalog barang, posisi stok fisik di gudang & display toko,
    ambang batas minimum, harga pokok (HPP), dan total nilai valuasi aset.
    """
    def __init__(self, parent, main_app, overview=None):
        super().__init__(parent, bg=BG_MAIN)
        self.main_app = main_app
        self.overview = overview

        self.raw_products = []
        self.filtered_products = []
        self.categories = []
        self._cat_name_to_id = {}
        self._server_mode = False
        self._stock_summary = None
        self._search_job = None
        self.is_loading = False

        self._build_ui()
        self._init_defaults()

    def destroy(self):
        if self._search_job:
            try:
                self.after_cancel(self._search_job)
            except Exception:
                pass
            self._search_job = None
        super().destroy()

    def _build_ui(self):
        container = tk.Frame(self, bg=BG_MAIN, padx=SP_12, pady=SP_4)
        container.pack(fill="both", expand=True)

        # 1. Main Content Card
        main_card = ctk.CTkFrame(
            container,
            fg_color=BG_SURFACE_CARD,
            corner_radius=8,
            border_width=1,
            border_color=BORDER_DEFAULT,
        )
        main_card.pack(fill="both", expand=True)

        # 2. Filter Toolbar
        filter_frame = tk.Frame(main_card, bg=BG_SURFACE_CARD, padx=SP_16, pady=SP_8)
        filter_frame.pack(fill="x")

        # Row 1: Search, Category, Status, Reset
        row1 = tk.Frame(filter_frame, bg=BG_SURFACE_CARD)
        row1.pack(fill="x", pady=(SP_0, SP_4))

        ds_filter_label(row1, text="Cari Produk:").pack(side="left", padx=(SP_0, SP_4))
        self.ent_search = ds_search_entry(
            row1,
            placeholder_text="Filter barcode / nama produk...",
            width=230,
            command=self._filter_products,
        )
        self.ent_search.pack(side="left", padx=(SP_0, SP_8))

        ds_filter_label(row1, text="Kategori:").pack(side="left", padx=(SP_0, SP_4))
        self.cb_category = ds_filter_combobox(
            row1,
            values=["Semua Kategori"],
            width=16,
            command=lambda e: self._filter_products(),
        )
        self.cb_category.current(0)
        self.cb_category.pack(side="left", padx=(SP_0, SP_8))

        ds_filter_label(row1, text="Status Stok:").pack(side="left", padx=(SP_0, SP_4))
        self.cb_status = ds_filter_combobox(
            row1,
            values=["Semua Status", "Stok Menipis / Reorder", "Stok Habis (0)", "Stok Aman"],
            width=20,
            command=lambda e: self._filter_products(),
        )
        self.cb_status.current(0)
        self.cb_status.pack(side="left", padx=(SP_0, SP_8))

        self.btn_reset = create_btn_secondary(
            row1, text="Reset Filter", size="filter", command=self._reset_filters
        )
        self.btn_reset.pack(side="left", padx=(SP_0, SP_8))

        # Actions on Right (Export & Lihat Kartu)
        self.btn_export_excel = create_btn_secondary(
            row1, text="Export Excel", size="sm", command=self._export_excel
        )
        self.btn_export_excel.pack(side="right", padx=(SP_4, SP_0))

        self.btn_export_csv = create_btn_outline(
            row1, text="CSV", size="sm", command=self._export_csv
        )
        self.btn_export_csv.pack(side="right", padx=(SP_4, SP_0))

        self.btn_open_card = create_btn_primary(
            row1, text="Lihat Kartu Stok [F2]", size="sm", command=self._open_selected_stock_card
        )
        self.btn_open_card.pack(side="right", padx=(SP_4, SP_0))
        self.btn_open_card.configure(state="disabled")

        # 3. 4 KPI Summary Cards
        kpi_row = tk.Frame(main_card, bg=BG_SURFACE_CARD, padx=SP_16)
        kpi_row.pack(fill="x", pady=(SP_0, SP_8))
        for i in range(4):
            kpi_row.columnconfigure(i, weight=1)

        self.kpi_sku = self._create_kpi_card(kpi_row, 0, "Total SKU Produk", "0 SKU", COLOR_PRIMARY, COLOR_CYAN)
        self.kpi_qty = self._create_kpi_card(kpi_row, 1, "Total Fisik Stok", "0 Unit", COLOR_BLUE, COLOR_BLUE)
        self.kpi_asset = self._create_kpi_card(kpi_row, 2, "Total Nilai Persediaan", "Rp 0", COLOR_GREEN, COLOR_GREEN)
        self.kpi_alert = self._create_kpi_card(kpi_row, 3, "Stok Menipis / Reorder", "0 SKU", COLOR_RED, COLOR_RED)

        # 4. Treeview Table Box
        table_frame = tk.Frame(main_card, bg=BG_SURFACE_CARD, padx=SP_16)
        table_frame.pack(fill="both", expand=True, pady=(SP_0, SP_8))

        cols = (
            "no", "barcode", "name", "category", "unit",
            "stock_wh", "stock_disp", "total_stock", "min_stock",
            "buy_price", "asset_value", "status"
        )
        self.tree = ttk.Treeview(table_frame, columns=cols, show="headings", selectmode="browse")

        self.tree.heading("no", text="No.")
        self.tree.heading("barcode", text="Barcode / SKU")
        self.tree.heading("name", text="Nama Produk")
        self.tree.heading("category", text="Kategori")
        self.tree.heading("unit", text="Sat")
        self.tree.heading("stock_wh", text="Gudang")
        self.tree.heading("stock_disp", text="Display")
        self.tree.heading("total_stock", text="Total Stok")
        self.tree.heading("min_stock", text="Min.")
        self.tree.heading("buy_price", text="HPP / Beli (Rp)")
        self.tree.heading("asset_value", text="Nilai Aset (Rp)")
        self.tree.heading("status", text="Status")

        self.tree.column("no", width=35, anchor="center")
        self.tree.column("barcode", width=120, anchor="w")
        self.tree.column("name", width=240, anchor="w")
        self.tree.column("category", width=115, anchor="w")
        self.tree.column("unit", width=50, anchor="center")
        self.tree.column("stock_wh", width=75, anchor="e")
        self.tree.column("stock_disp", width=75, anchor="e")
        self.tree.column("total_stock", width=85, anchor="e")
        self.tree.column("min_stock", width=65, anchor="e")
        self.tree.column("buy_price", width=110, anchor="e")
        self.tree.column("asset_value", width=125, anchor="e")
        self.tree.column("status", width=105, anchor="center")

        setup_treeview_zebra_striping(self.tree)
        self.tree.tag_configure("warning", background=BG_WARNING_CONTAINER)
        self.tree.tag_configure("danger", background=BG_ERROR_CONTAINER)

        scroll_y = ttk.Scrollbar(table_frame, orient="vertical", command=self.tree.yview)
        scroll_x = ttk.Scrollbar(table_frame, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=scroll_y.set, xscrollcommand=scroll_x.set)

        scroll_y.pack(side="right", fill="y")
        scroll_x.pack(side="bottom", fill="x")
        self.tree.pack(side="left", fill="both", expand=True)

        # 5. Paginator
        self.paginator = TablePaginator(
            main_card,
            on_page_changed_callback=self._on_page_changed,
            page_size=25,
            bg=BG_SURFACE_CARD,
            fg=TEXT_PRIMARY,
            compact=False,
        )
        self.paginator.pack(fill="x", padx=SP_16, pady=(0, SP_8))

        # Event bindings
        self.tree.bind("<Double-1>", lambda e: self._open_selected_stock_card())
        self.tree.bind("<<TreeviewSelect>>", lambda e: self._update_open_card_btn())
        self.bind("<F2>", lambda e: self._open_selected_stock_card())

    def _init_defaults(self):
        self._update_open_card_btn()

    def _update_open_card_btn(self):
        has_sel = bool(self.tree.selection())
        st = "normal" if has_sel else "disabled"
        if hasattr(self, "btn_open_card") and self.btn_open_card.winfo_exists():
            self.btn_open_card.configure(state=st)

    def _on_page_changed(self):
        if self._server_mode:
            self.load_data(reset_page=False)
        else:
            self._render_table()

    def _resolve_stock_status_code(self):
        sel_stat = self.cb_status.get().strip()
        if sel_stat == "Stok Habis (0)":
            return "empty"
        if sel_stat == "Stok Menipis / Reorder":
            return "low"
        if sel_stat == "Stok Aman":
            return "safe"
        return None

    def _reset_filters(self):
        self.ent_search.delete(0, "end")
        self.cb_category.current(0)
        self.cb_status.current(0)
        if self._server_mode:
            self.load_data(reset_page=True)
        else:
            self._filter_products()

    def load_data(self, reset_page: bool = False):
        """Memuat posisi stok dengan server-side pagination + agregat KPI SQL (1 request, bukan 37x full catalog)."""
        self._load_seq = getattr(self, "_load_seq", 0) + 1
        req_seq = self._load_seq
        self._server_mode = True
        if reset_page and hasattr(self, "paginator"):
            self.paginator.current_page = 1
        self.is_loading = True
        store_id = client_config.get("store_id", 1)
        kw = self.ent_search.get().strip() if hasattr(self, "ent_search") else ""
        sel_cat = self.cb_category.get().strip() if hasattr(self, "cb_category") else "Semua Kategori"
        cat_id = self._cat_name_to_id.get(sel_cat) if sel_cat != "Semua Kategori" else None
        stat_code = self._resolve_stock_status_code() if hasattr(self, "cb_status") else None
        cur_page = max(1, int(getattr(self.paginator, "current_page", 1) or 1)) if hasattr(self, "paginator") else 1
        raw_limit = getattr(self.paginator, "page_size", 25) if hasattr(self, "paginator") else 25
        # Batasi maksimal 500 per request server-side (jika user pilih 'Semua', tampilkan hingga 500 di layar)
        eff_limit = 500 if (not raw_limit or int(raw_limit) <= 0) else min(500, int(raw_limit))
        need_cats = not bool(self.categories)

        def _task():
            res = api_client.get_products(
                store_id=store_id,
                query=kw or None,
                category_id=cat_id,
                stock_status=stat_code,
                page=cur_page,
                limit=eff_limit,
                include_forecasting=False,
                include_stock_summary=True,
            )
            cats = api_client.get_categories() if need_cats else None
            return res, cats

        def _on_done(result):
            if getattr(self, "_load_seq", 0) != req_seq:
                return
            self.is_loading = False
            if not self.winfo_exists():
                return
            res, cats = result
            if cats is not None:
                self.categories = cats or []
                self._cat_name_to_id = {
                    c.get("name", ""): c.get("id")
                    for c in self.categories
                    if isinstance(c, dict) and c.get("name") and c.get("id") is not None
                }
                cat_names = ["Semua Kategori"] + list(self._cat_name_to_id.keys())
                curr_cat = self.cb_category.get()
                self.cb_category.configure(values=cat_names)
                if curr_cat in cat_names:
                    self.cb_category.set(curr_cat)
                else:
                    self.cb_category.current(0)

            if isinstance(res, dict) and "items" in res:
                items = res.get("items") or []
                total_count = int(res.get("total_count", len(items)) or 0)
                self._stock_summary = res.get("summary")
                self.raw_products = items
                self.filtered_products = items
                if hasattr(self, "paginator"):
                    self.paginator.update_pagination(total_count)
                self._render_table()
            else:
                # Fallback jika mock/legacy endpoint mengembalikan list datar
                self._server_mode = False
                self._stock_summary = None
                self.raw_products = res if isinstance(res, list) else []
                self._filter_products()

        def _on_err(err):
            if getattr(self, "_load_seq", 0) != req_seq:
                return
            self.is_loading = False
            if not self.winfo_exists():
                return
            messagebox.showerror("Gagal Memuat Posisi Stok", str(err), parent=self)

        run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self, channel="report_stock_overview_view:bg_1")

    def _filter_products(self):
        if self._server_mode:
            if self._search_job:
                try:
                    self.after_cancel(self._search_job)
                except Exception:
                    pass
                self._search_job = None
            self._search_job = safe_after(self, 220, lambda: self.load_data(reset_page=True))
            return

        kw = self.ent_search.get().strip().lower()
        sel_cat = self.cb_category.get().strip()
        sel_stat = self.cb_status.get().strip()

        filtered = []
        for p in self.raw_products:
            name = (p.get("name") or "").lower()
            barcode = (p.get("barcode") or "").lower()
            if kw and (kw not in name and kw not in barcode):
                continue

            cat_name = p.get("category_name") or (p.get("category") or {}).get("name") or "-"
            if sel_cat != "Semua Kategori" and cat_name != sel_cat:
                continue

            tot_stock = float(p.get("total_stock") or 0)
            min_stock = float(p.get("min_stock") if p.get("min_stock") is not None else (p.get("min_warehouse_stock") or 0))

            if sel_stat == "Stok Habis (0)" and tot_stock > 0:
                continue
            elif sel_stat == "Stok Menipis / Reorder" and (tot_stock <= 0 or tot_stock > min_stock):
                continue
            elif sel_stat == "Stok Aman" and tot_stock <= min_stock:
                continue

            filtered.append(p)

        self.filtered_products = filtered
        if hasattr(self, "paginator"):
            self.paginator.current_page = 1
        self._render_table()

    def _render_table(self):
        self.tree.delete(*self.tree.get_children())

        if self._server_mode and isinstance(self._stock_summary, dict):
            tot_sku = int(self._stock_summary.get("total_sku", 0) or 0)
            tot_qty = float(self._stock_summary.get("total_qty", 0) or 0)
            tot_asset = float(self._stock_summary.get("total_asset", 0.0) or 0.0)
            tot_alert = int(self._stock_summary.get("low_stock_count", 0) or 0)
        else:
            tot_sku = len(self.filtered_products)
            tot_qty = 0
            tot_asset = 0.0
            tot_alert = 0

            for p in self.filtered_products:
                stock = float(p.get("total_stock") or 0)
                min_s = float(p.get("min_stock") if p.get("min_stock") is not None else (p.get("min_warehouse_stock") or 0))
                bp = float(p.get("buy_price") or 0.0)
                val = stock * bp if stock > 0 else 0.0

                tot_qty += stock
                tot_asset += val
                if stock <= min_s:
                    tot_alert += 1

        self.kpi_sku.configure(text=f"{tot_sku:,} SKU".replace(",", "."))
        qty_str = f"{int(tot_qty):,}".replace(",", ".") if float(tot_qty).is_integer() else f"{tot_qty:,.2f}".replace(",", "_").replace(".", ",").replace("_", ".")
        self.kpi_qty.configure(text=f"{qty_str} Unit")
        self.kpi_asset.configure(text=format_rupiah(tot_asset))
        self.kpi_alert.configure(text=f"{tot_alert:,} SKU".replace(",", "."))

        if self._server_mode:
            sliced_data = self.filtered_products
            cur_p = max(1, int(getattr(self.paginator, "current_page", 1) or 1)) if hasattr(self, "paginator") else 1
            p_sz = int(getattr(self.paginator, "page_size", 25) or 25) if hasattr(self, "paginator") else 25
            start_idx = (cur_p - 1) * (p_sz if p_sz > 0 else len(sliced_data))
        elif hasattr(self, "paginator"):
            sliced_data, start_idx = self.paginator.get_slice(self.filtered_products)
        else:
            sliced_data, start_idx = self.filtered_products, 0

        for offset, p in enumerate(sliced_data, start=1):
            idx = start_idx + offset
            pid = p.get("id", idx)
            barcode = p.get("barcode", "-")
            name = p.get("name", "-")
            cat_name = p.get("category_name") or (p.get("category") or {}).get("name") or "-"
            unit = p.get("unit") or "PCS"

            wh_s = p.get("stock_warehouse") if p.get("stock_warehouse") is not None else (p.get("total_warehouse_stock") or 0)
            disp_s = p.get("stock_display") if p.get("stock_display") is not None else (p.get("total_display_stock") or 0)
            tot_s = p.get("total_stock") or 0
            min_s = p.get("min_stock") if p.get("min_stock") is not None else (p.get("min_warehouse_stock") or 0)
            bp = float(p.get("buy_price") or 0.0)
            asset_v = float(tot_s) * bp if float(tot_s) > 0 else 0.0

            tag = get_zebra_tag(idx - 1)
            status_text = "Aman"
            if float(tot_s) <= 0:
                tag = "danger"
                status_text = "Habis (0)"
            elif float(tot_s) <= float(min_s):
                tag = "warning"
                status_text = "Menipis"

            self.tree.insert(
                "",
                "end",
                iid=str(pid),
                values=(
                    idx,
                    barcode,
                    name,
                    cat_name,
                    unit,
                    format_qty_display(wh_s),
                    format_qty_display(disp_s),
                    format_qty_display(tot_s),
                    format_qty_display(min_s),
                    format_rupiah(bp),
                    format_rupiah(asset_v),
                    status_text,
                ),
                tags=(tag,),
            )

        self._update_open_card_btn()

    def _open_selected_stock_card(self):
        sel = self.tree.selection()
        if not sel:
            messagebox.showwarning("Pilih Produk", "Silakan pilih salah satu produk dari tabel terlebih dahulu.", parent=self)
            return

        target_pid = sel[0]
        # Temukan data produk
        prod = next((p for p in self.filtered_products if str(p.get("id")) == str(target_pid)), None)
        if not prod:
            return

        if self.overview and hasattr(self.overview, "switch_to_stock_card"):
            self.overview.switch_to_stock_card(
                product_id=prod.get("id"),
                barcode=prod.get("barcode"),
                name=prod.get("name"),
                unit=prod.get("unit")
            )
        elif hasattr(self.main_app, "switch_to_tab"):
            self.main_app.switch_to_tab("report_stock_card")

    def _snapshot_export_filters(self):
        sel_cat = self.cb_category.get().strip() if hasattr(self, "cb_category") else "Semua Kategori"
        return {
            "store_id": client_config.get("store_id", 1),
            "kw": self.ent_search.get().strip() if hasattr(self, "ent_search") else "",
            "cat_id": self._cat_name_to_id.get(sel_cat) if sel_cat != "Semua Kategori" else None,
            "stat_code": self._resolve_stock_status_code() if hasattr(self, "cb_status") else None,
            "server_mode": bool(getattr(self, "_server_mode", False)),
            "fallback_items": list(self.filtered_products),
        }

    @staticmethod
    def _fetch_all_products_for_export(snap):
        if not snap["server_mode"]:
            return snap["fallback_items"]
        all_rows = []
        page = 1
        while True:
            res = api_client.get_products(
                store_id=snap["store_id"],
                query=snap["kw"] or None,
                category_id=snap["cat_id"],
                stock_status=snap["stat_code"],
                page=page,
                limit=500,
                include_forecasting=False,
                include_stock_summary=False,
            )
            if isinstance(res, dict) and "items" in res:
                batch = res.get("items") or []
                all_rows.extend(batch)
                total_count = int(res.get("total_count") or len(all_rows))
                if not batch or len(all_rows) >= total_count or len(batch) < 500:
                    break
                page += 1
            elif isinstance(res, list):
                all_rows.extend(res)
                break
            else:
                break
        return all_rows

    def _export_excel(self):
        if not self.filtered_products:
            messagebox.showinfo("Export", "Tidak ada data produk untuk diekspor!", parent=self)
            return

        if not HAS_OPENPYXL:
            messagebox.showwarning("Info", "Library openpyxl tidak tersedia, beralih ke CSV.", parent=self)
            self._export_csv()
            return

        filename = filedialog.asksaveasfilename(
            parent=self,
            title="Simpan Laporan Posisi & Saldo Stok",
            defaultextension=".xlsx",
            filetypes=[("Excel Workbook", "*.xlsx")],
            initialfile=f"Posisi_Saldo_Stok_{get_now_wib().strftime('%Y%m%d_%H%M%S')}.xlsx",
        )
        if not filename:
            return

        snap = self._snapshot_export_filters()

        def _bg_task():
            prods_to_export = self._fetch_all_products_for_export(snap)
            headers = [
                "No", "Barcode / SKU", "Nama Produk", "Kategori", "Satuan",
                "Stok Gudang", "Stok Display", "Total Stok", "Stok Min",
                "Harga Beli / HPP", "Nilai Aset Persediaan", "Status"
            ]
            rows = []
            for idx, p in enumerate(prods_to_export, start=1):
                wh_s = p.get("stock_warehouse") if p.get("stock_warehouse") is not None else (p.get("total_warehouse_stock") or 0)
                disp_s = p.get("stock_display") if p.get("stock_display") is not None else (p.get("total_display_stock") or 0)
                tot_s = p.get("total_stock") or 0
                min_s = p.get("min_stock") if p.get("min_stock") is not None else (p.get("min_warehouse_stock") or 0)
                bp = float(p.get("buy_price") or 0.0)
                asset_v = float(tot_s) * bp if float(tot_s) > 0 else 0.0
                status_txt = "Aman" if float(tot_s) > float(min_s) else ("Habis (0)" if float(tot_s) <= 0 else "Menipis")
                cat_name = p.get("category_name") or (p.get("category") or {}).get("name") or "-"

                rows.append([
                    idx,
                    p.get("barcode", "-"),
                    p.get("name", "-"),
                    cat_name,
                    p.get("unit", "PCS"),
                    wh_s,
                    disp_s,
                    tot_s,
                    min_s,
                    bp,
                    asset_v,
                    status_txt,
                ])

            export_treeview_to_excel(
                filepath=filename,
                title="Posisi Saldo Stok",
                headers=headers,
                rows=rows
            )
            return filename

        def _on_done(res):
            if self.winfo_exists() and res:
                messagebox.showinfo("Export Sukses", f"Laporan Posisi Stok disimpan ke:\n{res}", parent=self)

        def _on_error(err):
            if self.winfo_exists():
                messagebox.showerror("Export Gagal", f"Gagal mengekspor:\n{format_export_error(err, filename)}", parent=self)

        run_in_background(_bg_task, on_done=_on_done, on_error=_on_error, root=self, channel="report_stock_overview_view:bg_2")

    def _export_csv(self):
        if not self.filtered_products:
            messagebox.showinfo("Export", "Tidak ada data produk untuk diekspor!", parent=self)
            return

        filename = filedialog.asksaveasfilename(
            parent=self,
            title="Simpan Laporan Posisi Stok (CSV)",
            defaultextension=".csv",
            filetypes=[("CSV Files", "*.csv")],
            initialfile=f"Posisi_Saldo_Stok_{get_now_wib().strftime('%Y%m%d_%H%M%S')}.csv",
        )
        if not filename:
            return

        snap = self._snapshot_export_filters()

        def _bg_task():
            prods_to_export = self._fetch_all_products_for_export(snap)
            headers = [
                "No", "Barcode / SKU", "Nama Produk", "Kategori", "Satuan",
                "Stok Gudang", "Stok Display", "Total Stok", "Stok Min",
                "Harga Beli / HPP", "Nilai Aset Persediaan", "Status"
            ]
            rows = []
            for idx, p in enumerate(prods_to_export, start=1):
                wh_s = p.get("stock_warehouse") if p.get("stock_warehouse") is not None else (p.get("total_warehouse_stock") or 0)
                disp_s = p.get("stock_display") if p.get("stock_display") is not None else (p.get("total_display_stock") or 0)
                tot_s = p.get("total_stock") or 0
                min_s = p.get("min_stock") if p.get("min_stock") is not None else (p.get("min_warehouse_stock") or 0)
                bp = float(p.get("buy_price") or 0.0)
                asset_v = float(tot_s) * bp if float(tot_s) > 0 else 0.0
                status_txt = "Aman" if float(tot_s) > float(min_s) else ("Habis (0)" if float(tot_s) <= 0 else "Menipis")
                cat_name = p.get("category_name") or (p.get("category") or {}).get("name") or "-"

                rows.append([
                    idx,
                    p.get("barcode", "-"),
                    p.get("name", "-"),
                    cat_name,
                    p.get("unit", "PCS"),
                    wh_s,
                    disp_s,
                    tot_s,
                    min_s,
                    bp,
                    asset_v,
                    status_txt,
                ])
            export_records_to_csv(filename, headers, rows)
            return filename

        def _on_done(res):
            if self.winfo_exists() and res:
                messagebox.showinfo("Export Sukses", f"File CSV disimpan ke:\n{res}", parent=self)

        def _on_error(err):
            if self.winfo_exists():
                messagebox.showerror("Export Gagal", f"Gagal mengekspor CSV:\n{format_export_error(err, filename)}", parent=self)

        run_in_background(_bg_task, on_done=_on_done, on_error=_on_error, root=self, channel="report_stock_overview_view:bg_3")


class ReportStockOverviewView(KPICardMixin, tk.Frame):
    """
    🏢 View Laporan Persediaan & Mutasi Stok Terpadu (Unified Inventory & Stock Report)
    Menggabungkan 3 Laporan Stok Redundan (Menu 10, 11, dan 12) menjadi 1 Halaman Terpusat:
      Tab 1: 📦 Saldo & Posisi Stok (Posisi Stok Fisik Gudang & Display, Reorder Level, & Valuasi Aset)
      Tab 2: 📋 Kartu Stok Persediaan (Buku Besar Mutasi Masuk/Keluar & Saldo Berjalan per Item)
      Tab 3: 📊 Rekapitulasi Mutasi Stok (LPPTK Bulanan/Harian Arus Masuk & Keluar Lengkap)
    """
    def __init__(self, parent, main_app, product_id=None, active_tab_index=0):
        super().__init__(parent, bg=BG_MAIN)
        self.main_app = main_app
        self.initial_product_id = product_id
        self.initial_tab_index = active_tab_index

        self._build_ui()

    def _build_ui(self):
        container = tk.Frame(self, bg=BG_MAIN, padx=SP_16, pady=SP_4)
        container.pack(fill="both", expand=True)

        # Notebook langsung tanpa header card redundan (judul sudah di title bar window)
        self.notebook = ttk.Notebook(container)
        self.notebook.pack(fill="both", expand=True)

        # Tab 1: Posisi & Saldo Stok
        self.tab_position = ReportStockPositionTab(self.notebook, self.main_app, overview=self)
        self.notebook.add(self.tab_position, text="  1. Saldo & Posisi Stok  ")

        # Tab 2: Kartu Stok Persediaan
        self.tab_card = ReportStockCardView(self.notebook, self.main_app, product_id=self.initial_product_id)
        self.tab_card.overview = self
        self.notebook.add(self.tab_card, text="  2. Kartu Stok Persediaan  ")

        # Tab 3: Rekapitulasi Mutasi Stok (LPPTK) - tunda fetch sampai tab dipilih
        self.tab_movement = ReportMovementSummaryView(self.notebook, self.main_app, defer_load=True)
        self.tab_movement.overview = self
        self.notebook.add(self.tab_movement, text="  3. Rekapitulasi Mutasi (LPPTK)  ")

        self.notebook.bind("<<NotebookTabChanged>>", self._on_tab_changed)

        # Inisialisasi tab aktif awal
        if self.initial_tab_index and 0 <= self.initial_tab_index < 3:
            self.notebook.select(self.initial_tab_index)
            if self.initial_tab_index == 2:
                safe_after(self, 50, self.tab_movement.load_summary_data)
        elif self.initial_product_id is not None:
            self.switch_to_stock_card(self.initial_product_id)
        else:
            safe_after(self, 50, self.tab_position.load_data)

    def _on_tab_changed(self, event=None):
        try:
            curr_idx = self.notebook.index(self.notebook.select())
            if curr_idx == 0:
                if not self.tab_position.raw_products:
                    self.tab_position.load_data()
            elif curr_idx == 1:
                # Tab 2 (Kartu Stok)
                if not self.tab_card.card_data and hasattr(self.tab_card, "ent_search_prod"):
                    self.tab_card.ent_search_prod.focus_set()
            elif curr_idx == 2:
                # Tab 3 (Rekap Mutasi)
                if not self.tab_movement.raw_data:
                    self.tab_movement.load_summary_data()
        except Exception:
            pass

    def switch_to_stock_card(self, product_id=None, barcode=None, name=None, unit=None):
        """Pindah ke Tab 2 (Kartu Stok) dan langsung muat produk tertentu."""
        self.notebook.select(1)
        if product_id is not None and hasattr(self.tab_card, "select_product_and_load"):
            safe_after(self, 50, lambda: self.tab_card.select_product_and_load(
                product_id, product_name=name, barcode=barcode, unit=unit
            ))

    def switch_to_movement_summary(self):
        """Pindah ke Tab 3 (Rekapitulasi Mutasi LPPTK)."""
        self.notebook.select(2)

    def switch_to_position(self):
        """Pindah ke Tab 1 (Saldo & Posisi Stok)."""
        self.notebook.select(0)

    def load_data(self):
        """Standardized lifecycle contract: Segarkan data tab yang sedang aktif."""
        try:
            curr_idx = self.notebook.index(self.notebook.select())
            if curr_idx == 0:
                self.tab_position.load_data()
            elif curr_idx == 1:
                if self.tab_card._get_selected_product_id():
                    self.tab_card.load_stock_card()
                else:
                    self.tab_card.load_data()
            elif curr_idx == 2:
                self.tab_movement.load_summary_data()
        except Exception:
            pass
