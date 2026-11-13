import csv
from datetime import datetime
import tkinter as tk
from tkinter import ttk, messagebox, filedialog
import customtkinter as ctk

try:
    import openpyxl
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
    from openpyxl.utils import get_column_letter
    HAS_OPENPYXL = True
except ImportError:
    openpyxl = None
    HAS_OPENPYXL = False

from desktop.styles import (
    BG_ERROR_CONTAINER,
    BG_INPUT_FIELD,
    BG_MAIN,
    BG_SURFACE,
    BG_SURFACE_CARD,
    BORDER_DEFAULT,
    COLOR_BLUE,
    COLOR_CYAN,
    COLOR_GREEN,
    COLOR_PRIMARY,
    COLOR_RED,
    COLOR_RED_HOVER,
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
    SP_2,
    SP_4,
    SP_6,
    SP_8,
    SP_10,
    SP_12,
    SP_16,
)
from desktop.api_client import api_client, run_in_background
from desktop.config import client_config
from desktop.locale_id import get_now_wib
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
        self.is_loading = False

        self._build_ui()
        self._init_defaults()

    def _build_ui(self):
        container = tk.Frame(self, bg=BG_MAIN, padx=SP_12, pady=SP_10)
        container.pack(fill="both", expand=True)

        # 1. Main Content Card
        main_card = ctk.CTkFrame(
            container,
            fg_color=BG_SURFACE_CARD,
            corner_radius=10,
            border_width=1,
            border_color=BORDER_DEFAULT,
        )
        main_card.pack(fill="both", expand=True)

        # 2. Filter Toolbar
        filter_frame = tk.Frame(main_card, bg=BG_SURFACE_CARD, padx=SP_16, pady=SP_10)
        filter_frame.pack(fill="x")

        # Row 1: Search, Category, Status, Reset
        row1 = tk.Frame(filter_frame, bg=BG_SURFACE_CARD)
        row1.pack(fill="x", pady=(SP_0, SP_6))

        ds_filter_label(row1, text="Cari Produk:").pack(side="left", padx=(SP_0, SP_4))
        self.ent_search = ds_search_entry(
            row1,
            placeholder_text="Filter barcode / nama produk...",
            width=230,
            command=self._filter_products,
        )
        self.ent_search.pack(side="left", padx=(SP_0, SP_10))

        ds_filter_label(row1, text="Kategori:").pack(side="left", padx=(SP_0, SP_4))
        self.cb_category = ds_filter_combobox(
            row1,
            values=["Semua Kategori"],
            width=16,
            command=lambda e: self._filter_products(),
        )
        self.cb_category.current(0)
        self.cb_category.pack(side="left", padx=(SP_0, SP_10))

        ds_filter_label(row1, text="Status Stok:").pack(side="left", padx=(SP_0, SP_4))
        self.cb_status = ds_filter_combobox(
            row1,
            values=["Semua Status", "Stok Menipis / Reorder", "Stok Habis (0)", "Stok Aman"],
            width=20,
            command=lambda e: self._filter_products(),
        )
        self.cb_status.current(0)
        self.cb_status.pack(side="left", padx=(SP_0, SP_10))

        self.btn_reset = create_btn_secondary(
            row1, text="Reset Filter", size="filter", command=self._reset_filters
        )
        self.btn_reset.pack(side="left", padx=(SP_0, SP_8))

        # Actions on Right (Export & Lihat Kartu)
        self.btn_export_excel = create_btn_success(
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
        table_frame.pack(fill="both", expand=True, pady=(SP_0, SP_10))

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
        self.tree.column("stock_wh", width=75, anchor="center")
        self.tree.column("stock_disp", width=75, anchor="center")
        self.tree.column("total_stock", width=85, anchor="center")
        self.tree.column("min_stock", width=65, anchor="center")
        self.tree.column("buy_price", width=110, anchor="e")
        self.tree.column("asset_value", width=125, anchor="e")
        self.tree.column("status", width=105, anchor="center")

        setup_treeview_zebra_striping(self.tree)
        self.tree.tag_configure("warning", background="#FEF3C7", foreground="#B45309", font=(FONT_NAME, 9, "bold"))
        self.tree.tag_configure("danger", background=BG_ERROR_CONTAINER, foreground=COLOR_RED_HOVER, font=(FONT_NAME, 9, "bold"))

        scroll_y = ttk.Scrollbar(table_frame, orient="vertical", command=self.tree.yview)
        scroll_x = ttk.Scrollbar(table_frame, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=scroll_y.set, xscrollcommand=scroll_x.set)

        self.tree.pack(side="left", fill="both", expand=True)
        scroll_y.pack(side="right", fill="y")
        scroll_x.pack(side="bottom", fill="x")

        # 5. Paginator
        self.paginator = TablePaginator(
            main_card,
            on_page_changed_callback=self._render_table,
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

    def _reset_filters(self):
        self.ent_search.delete(0, "end")
        self.cb_category.current(0)
        self.cb_status.current(0)
        self._filter_products()

    def load_data(self):
        """Memuat daftar seluruh produk & kategori dari backend."""
        if self.is_loading:
            return
        self.is_loading = True
        store_id = client_config.get("store_id", 1)

        def _task():
            prods = api_client.get_all_products(store_id=store_id)
            cats = api_client.get_categories(store_id=store_id)
            return prods, cats

        def _on_done(result):
            self.is_loading = False
            if not self.winfo_exists():
                return
            prods, cats = result
            self.raw_products = prods or []
            self.categories = cats or []

            # Populate category combobox
            cat_names = ["Semua Kategori"] + [c.get("name", "") for c in self.categories if c.get("name")]
            curr_cat = self.cb_category.get()
            self.cb_category.configure(values=cat_names)
            if curr_cat in cat_names:
                self.cb_category.set(curr_cat)
            else:
                self.cb_category.current(0)

            self._filter_products()

        def _on_err(err):
            self.is_loading = False
            if not self.winfo_exists():
                return
            messagebox.showerror("Gagal Memuat Posisi Stok", str(err), parent=self)

        run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)

    def _filter_products(self):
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
            min_stock = float(p.get("min_stock") or 0)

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
        for row in self.tree.get_children():
            self.tree.delete(row)

        tot_sku = len(self.filtered_products)
        tot_qty = 0
        tot_asset = 0.0
        tot_alert = 0

        for p in self.filtered_products:
            stock = float(p.get("total_stock") or 0)
            min_s = float(p.get("min_stock") or 0)
            bp = float(p.get("buy_price") or 0.0)
            val = stock * bp if stock > 0 else 0.0

            tot_qty += stock
            tot_asset += val
            if stock <= min_s:
                tot_alert += 1

        self.kpi_sku.configure(text=f"{tot_sku:,} SKU".replace(",", "."))
        self.kpi_qty.configure(text=f"{int(tot_qty):,} Unit".replace(",", "."))
        self.kpi_asset.configure(text=format_rupiah(tot_asset))
        self.kpi_alert.configure(text=f"{tot_alert:,} SKU".replace(",", "."))

        if hasattr(self, "paginator"):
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

            wh_s = p.get("stock_warehouse") or 0
            disp_s = p.get("stock_display") or 0
            tot_s = p.get("total_stock") or 0
            min_s = p.get("min_stock") or 0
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
                    f"{wh_s:,}".replace(",", "."),
                    f"{disp_s:,}".replace(",", "."),
                    f"{tot_s:,}".replace(",", "."),
                    f"{min_s:,}".replace(",", "."),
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

        prods_to_export = list(self.filtered_products)
        print_time_str = get_now_wib().strftime("%d/%m/%Y %H:%M:%S")

        def _bg_task():
            wb = openpyxl.Workbook()
            ws = wb.active
            ws.title = "Posisi Saldo Stok"

            title_font = Font(name="Segoe UI", size=14, bold=True, color="004D40")
            header_font = Font(name="Segoe UI", size=10, bold=True, color="FFFFFF")
            header_fill = PatternFill(start_color="0F766E", end_color="0F766E", fill_type="solid")
            thin_border = Border(
                left=Side(style="thin", color="CCCCCC"),
                right=Side(style="thin", color="CCCCCC"),
                top=Side(style="thin", color="CCCCCC"),
                bottom=Side(style="thin", color="CCCCCC"),
            )

            ws["A1"] = "LAPORAN POSISI & SALDO PERSEDIAAN BARANG"
            ws["A1"].font = title_font
            ws["A2"] = f"Dicetak pada: {print_time_str} | Total Item: {len(prods_to_export)}"
            ws["A2"].font = Font(name="Segoe UI", size=9, italic=True)

            headers = [
                "No", "Barcode / SKU", "Nama Produk", "Kategori", "Satuan",
                "Stok Gudang", "Stok Display", "Total Stok", "Stok Min",
                "Harga Beli / HPP", "Nilai Aset Persediaan", "Status"
            ]
            ws.append([])
            ws.append(headers)

            for col_num in range(1, len(headers) + 1):
                cell = ws.cell(row=4, column=col_num)
                cell.font = header_font
                cell.fill = header_fill
                cell.alignment = Alignment(horizontal="center", vertical="center")

            for idx, p in enumerate(prods_to_export, start=1):
                wh_s = p.get("stock_warehouse") or 0
                disp_s = p.get("stock_display") or 0
                tot_s = p.get("total_stock") or 0
                min_s = p.get("min_stock") or 0
                bp = float(p.get("buy_price") or 0.0)
                asset_v = float(tot_s) * bp if float(tot_s) > 0 else 0.0
                status_txt = "Aman" if float(tot_s) > float(min_s) else ("Habis (0)" if float(tot_s) <= 0 else "Menipis")

                cat_name = p.get("category_name") or (p.get("category") or {}).get("name") or "-"

                ws.append([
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

                for col_num in range(1, len(headers) + 1):
                    c = ws.cell(row=4 + idx, column=col_num)
                    c.border = thin_border
                    if col_num in (1, 5, 6, 7, 8, 9, 12):
                        c.alignment = Alignment(horizontal="center")
                    elif col_num in (10, 11):
                        c.alignment = Alignment(horizontal="right")
                    else:
                        c.alignment = Alignment(horizontal="left")

            for col in ws.columns:
                max_len = max(len(str(cell.value or "")) for cell in col)
                col_letter = get_column_letter(col[0].column)
                ws.column_dimensions[col_letter].width = max(max_len + 3, 11)

            wb.save(filename)
            return filename

        def _on_done(res):
            if res:
                messagebox.showinfo("Export Sukses", f"Laporan Posisi Stok disimpan ke:\n{res}", parent=self)

        def _on_error(err):
            messagebox.showerror("Export Gagal", f"Gagal mengekspor:\n{format_export_error(err, filename)}", parent=self)

        run_in_background(_bg_task, on_done=_on_done, on_error=_on_error, root=self)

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

        try:
            with open(filename, "w", newline="", encoding="utf-8-sig") as f:
                writer = csv.writer(f)
                writer.writerow([
                    "No", "Barcode / SKU", "Nama Produk", "Kategori", "Satuan",
                    "Stok Gudang", "Stok Display", "Total Stok", "Stok Min",
                    "Harga Beli / HPP", "Nilai Aset Persediaan", "Status"
                ])
                for idx, p in enumerate(self.filtered_products, start=1):
                    wh_s = p.get("stock_warehouse") or 0
                    disp_s = p.get("stock_display") or 0
                    tot_s = p.get("total_stock") or 0
                    min_s = p.get("min_stock") or 0
                    bp = float(p.get("buy_price") or 0.0)
                    asset_v = float(tot_s) * bp if float(tot_s) > 0 else 0.0
                    status_txt = "Aman" if float(tot_s) > float(min_s) else ("Habis (0)" if float(tot_s) <= 0 else "Menipis")
                    cat_name = p.get("category_name") or (p.get("category") or {}).get("name") or "-"

                    writer.writerow([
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
            messagebox.showinfo("Export Sukses", f"File CSV disimpan ke:\n{filename}", parent=self)
        except Exception as e:
            messagebox.showerror("Export Gagal", f"Gagal mengekspor CSV:\n{format_export_error(e, filename)}", parent=self)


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
        container = tk.Frame(self, bg=BG_MAIN, padx=SP_16, pady=SP_12)
        container.pack(fill="both", expand=True)

        # 1. Header Card Terpadu
        header_card = ctk.CTkFrame(
            container,
            fg_color=BG_SURFACE,
            corner_radius=10,
            border_width=1,
            border_color=BORDER_DEFAULT,
        )
        header_card.pack(fill="x", pady=(SP_0, SP_10))

        head_row = tk.Frame(header_card, bg=BG_SURFACE, padx=SP_16, pady=SP_10)
        head_row.pack(fill="x")

        head_left = tk.Frame(head_row, bg=BG_SURFACE)
        head_left.pack(side="left")

        tk.Label(
            head_left,
            text="LAPORAN PERSEDIAAN & MUTASI STOK BARANG",
            font=(FONT_NAME, 12, "bold"),
            fg=COLOR_CYAN,
            bg=BG_SURFACE,
        ).pack(anchor="w")

        tk.Label(
            head_left,
            text="Pusat Laporan Terpadu: Saldo & Posisi Stok  |  Kartu Riwayat Stok Barang  |  Rekapitulasi Mutasi (LPPTK)",
            font=(FONT_NAME, 9),
            fg=TEXT_SECONDARY,
            bg=BG_SURFACE,
        ).pack(anchor="w")

        btn_refresh = create_btn_secondary(
            head_row, text="Segarkan Data Tab", command=self.load_data, size="sm"
        )
        btn_refresh.pack(side="right")

        # 2. Main Notebook Container
        self.notebook = ttk.Notebook(container)
        self.notebook.pack(fill="both", expand=True)

        # Tab 1: Posisi & Saldo Stok
        self.tab_position = ReportStockPositionTab(self.notebook, self.main_app, overview=self)
        self.notebook.add(self.tab_position, text="  📦 1. Saldo & Posisi Stok  ")

        # Tab 2: Kartu Stok Persediaan
        self.tab_card = ReportStockCardView(self.notebook, self.main_app, product_id=self.initial_product_id)
        self.tab_card.overview = self
        self.notebook.add(self.tab_card, text="  📋 2. Kartu Stok Persediaan  ")

        # Tab 3: Rekapitulasi Mutasi Stok (LPPTK)
        self.tab_movement = ReportMovementSummaryView(self.notebook, self.main_app)
        self.tab_movement.overview = self
        self.notebook.add(self.tab_movement, text="  📊 3. Rekapitulasi Mutasi (LPPTK)  ")

        self.notebook.bind("<<NotebookTabChanged>>", self._on_tab_changed)

        # Inisialisasi tab aktif awal
        if self.initial_tab_index and 0 <= self.initial_tab_index < 3:
            self.notebook.select(self.initial_tab_index)
        elif self.initial_product_id is not None:
            self.switch_to_stock_card(self.initial_product_id)
        else:
            self.after(50, self.tab_position.load_data)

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
            self.after(50, lambda: self.tab_card.select_product_and_load(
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
