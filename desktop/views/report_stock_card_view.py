import tkinter as tk
from tkinter import ttk, messagebox, filedialog
import customtkinter as ctk
import csv
from datetime import date, datetime, timedelta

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
    BG_SUCCESS,
    BG_SURFACE,
    BG_SURFACE_CARD,
    BORDER_DEFAULT,
    COLOR_BLUE,
    COLOR_CYAN,
    COLOR_GREEN,
    COLOR_PRIMARY,
    COLOR_RED,
    COLOR_RED_HOVER,
    FONT_NAME,
    TEXT_MUTED,
    TEXT_ON_DARK,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
    TEXT_SUCCESS,
    format_rupiah,
    get_zebra_tag,
    setup_treeview_zebra_striping,
)
from desktop.spacing import (
    SP_0,
    SP_10,
    SP_12,
    SP_16,
    SP_2,
    SP_4,
    SP_6,
    SP_8,
)
from desktop.api_client import api_client, run_in_background
from desktop.config import client_config
from desktop.views.datepicker_modal import DatePickerModal
from desktop.locale_id import get_today_wib, get_now_wib
from desktop.views.button_helper import (
    create_btn_primary, create_btn_success, create_btn_secondary, create_btn_outline
)
from desktop.views.pagination_helper import TablePaginator
from desktop.views.view_mixins import KPICardMixin
from desktop.design_system import (
    ds_filter_button,
    ds_filter_combobox,
    ds_filter_label,
    ds_search_entry,
)


class ReportStockCardView(KPICardMixin, tk.Frame):
    """
    📋 View Laporan Kartu Stok Persediaan Barang (Inventory Stock Card Report)
    Terbuka di kanvas utama (bukan dialog modal), memuat pergerakan saldo awal,
    mutasi masuk/keluar, dan saldo akhir berjalan untuk setiap barang persediaan.
    """
    def __init__(self, parent, main_app, product_id=None):
        super().__init__(parent, bg=BG_MAIN)
        self.main_app = main_app
        self.product_id = product_id
        self.overview = None

        self.card_data = None
        self.is_loading = False

        self._build_ui()
        self._init_defaults()
        # Pre-select product if product_id provided
        if self.product_id is not None:
            self.after(50, lambda: self.select_product_and_load(self.product_id))

    def select_product_and_load(self, product_id, product_name=None, barcode=None, unit=None):
        """Pilih produk dan langsung muat kartu stoknya."""
        if isinstance(product_id, dict):
            p = product_id
            product_id = p.get("id")
            product_name = p.get("name")
            barcode = p.get("barcode")
            unit = p.get("unit")

        if product_name and barcode:
            self._selected_product = {
                "id": product_id,
                "name": product_name,
                "barcode": barcode,
                "unit": unit or "PCS"
            }
            label = f"{barcode} - {product_name} ({unit or 'PCS'})"
            self.ent_search_prod.delete(0, "end")
            self.ent_search_prod.insert(0, label)
            self._update_action_buttons_state()
            self.load_stock_card()
            return

        def _task():
            res = api_client.search_products_light(query=str(product_id), limit=10)
            if not res:
                res_prod = api_client.get_products(limit=1, query=str(product_id))
                if isinstance(res_prod, dict):
                    res = res_prod.get("items") or []
                elif isinstance(res_prod, list):
                    res = res_prod
            return res

        def _on_done(res):
            if not self.winfo_exists():
                return
            matched = None
            for p in (res or []):
                if p.get("id") == product_id or str(p.get("barcode")) == str(product_id):
                    matched = p
                    break
            if not matched and res:
                matched = res[0]
            if matched:
                self._selected_product = matched
                label = f"{matched.get('barcode', '')} - {matched.get('name', '')} ({matched.get('unit', 'PCS')})"
                self.ent_search_prod.delete(0, "end")
                self.ent_search_prod.insert(0, label)
                self._update_action_buttons_state()
                self.load_stock_card()

        run_in_background(_task, on_done=_on_done)

    set_product_id = select_product_and_load

    def _select_product_by_id(self, product_id):
        """Pilih produk di treeview berdasarkan product_id (legacy helper)."""
        self.select_product_and_load(product_id)

    def _build_ui(self):
        container = tk.Frame(self, bg=BG_MAIN, padx=SP_16, pady=SP_12)
        container.pack(fill="both", expand=True)

        # 1. Header Card
        header_card = ctk.CTkFrame(container, fg_color=BG_SURFACE, corner_radius=10, border_width=1, border_color=BORDER_DEFAULT)
        header_card.pack(fill="x", pady=(SP_0, SP_10))

        head_row = tk.Frame(header_card, bg=BG_SURFACE, padx=SP_16, pady=SP_10)
        head_row.pack(fill="x")

        head_left = tk.Frame(head_row, bg=BG_SURFACE)
        head_left.pack(side="left")

        tk.Label(
            head_left,
            text="LAPORAN KARTU STOK PERSEDIAAN BARANG",
            font=(FONT_NAME, 12, "bold"),
            fg=COLOR_CYAN,
            bg=BG_SURFACE
        ).pack(anchor="w")

        tk.Label(
            head_left,
            text="Buku Besar Pergerakan Persediaan: Saldo Awal Mutasi Masuk/Keluar Saldo Akhir Berjalan",
            font=(FONT_NAME, 9),
            fg=TEXT_SECONDARY,
            bg=BG_SURFACE
        ).pack(anchor="w")

        btn_refresh = create_btn_secondary(
            head_row, text="Segarkan Data", command=self.load_products_and_card, size="sm"
        )
        btn_refresh.pack(side="right")

        # 2. Main Content Card
        main_card = ctk.CTkFrame(container, fg_color=BG_SURFACE_CARD, corner_radius=10, border_width=1, border_color=BORDER_DEFAULT)
        main_card.pack(fill="both", expand=True)

        # Filter Section Box
        filter_frame = tk.Frame(main_card, bg=BG_SURFACE_CARD, padx=SP_16, pady=SP_10)
        filter_frame.pack(fill="x")

        # Row 1: Product Selector (Search-as-you-type)
        row1 = tk.Frame(filter_frame, bg=BG_SURFACE_CARD)
        row1.pack(fill="x", pady=(SP_0, SP_8))

        tk.Label(row1, text="Pilih Produk:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left", padx=(SP_0, SP_6))

        # Search entry with dropdown
        self.search_frame = tk.Frame(row1, bg=BG_SURFACE_CARD)
        self.search_frame.pack(side="left", padx=(SP_0, SP_12))

        self.ent_search_prod = tk.Entry(
            self.search_frame, font=(FONT_NAME, 9), width=45,
            bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, insertbackground=TEXT_PRIMARY,
            relief="solid", bd=1
        )
        self.ent_search_prod.pack(ipady=3)
        self.ent_search_prod.insert(0, "")
        self.ent_search_prod.bind("<KeyRelease>", self._on_search_key)
        self.ent_search_prod.bind("<FocusIn>", lambda e: self._show_dropdown())
        self.ent_search_prod.bind("<Return>", lambda e: self._select_first_dropdown())
        self.ent_search_prod.bind("<Down>", lambda e: self._focus_first_dropdown())

        self.prod_listbox = None
        self._search_debounce_id = None
        self._dropdown_products = []
        self._selected_product = None

        # Bind click outside to close dropdown
        self.bind("<Button-1>", lambda e: self._hide_dropdown())

        # Row 2: Date Filters & Preset Buttons
        row2 = tk.Frame(filter_frame, bg=BG_SURFACE_CARD)
        row2.pack(fill="x")

        tk.Label(row2, text="Periode:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left", padx=(SP_0, SP_4))
        self.ent_start = ctk.CTkEntry(
            row2, font=(FONT_NAME, 10), width=95, height=28,
            fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, border_color=BORDER_DEFAULT, corner_radius=4
        )
        self.ent_start.pack(side="left", padx=(SP_0, SP_2))

        btn_start_cal = create_btn_outline(
            row2, text="Pilih Tgl", size="filter", command=lambda: self._open_datepicker(self.ent_start, companion_entry=self.ent_end)
        )
        btn_start_cal.pack(side="left", padx=(SP_0, SP_6))

        tk.Label(row2, text="s/d", font=(FONT_NAME, 9), fg=TEXT_MUTED, bg=BG_SURFACE_CARD).pack(side="left", padx=(SP_0, SP_6))

        self.ent_end = ctk.CTkEntry(
            row2, font=(FONT_NAME, 10), width=95, height=28,
            fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, border_color=BORDER_DEFAULT, corner_radius=4
        )
        self.ent_end.pack(side="left", padx=(SP_0, SP_2))

        btn_end_cal = create_btn_outline(
            row2, text="Pilih Tgl", size="filter", command=lambda: self._open_datepicker(self.ent_end, companion_entry=self.ent_start)
        )
        btn_end_cal.pack(side="left", padx=(SP_0, SP_10))

        self.btn_query = create_btn_primary(
            row2, text="Tampilkan Kartu Stok", size="filter", command=self.load_stock_card
        )
        self.btn_query.pack(side="left", padx=(SP_0, SP_12))

        # Presets
        tk.Label(row2, text="Preset:", font=(FONT_NAME, 8, "bold"), fg=TEXT_MUTED, bg=BG_SURFACE_CARD).pack(side="left", padx=(SP_6, SP_4))
        self.preset_btns = []
        for label, days in [("Hari Ini", 0), ("Kemarin", "yesterday"), ("7 Hari", 7), ("Minggu Ini", "week"), ("Bulan Ini", "month"), ("30 Hari", 30)]:
            b_p = create_btn_outline(
                row2, text=label, size="filter", command=lambda d=days: self._set_date_preset(d)
            )
            b_p.pack(side="left", padx=SP_2)
            self.preset_btns.append(b_p)

        # Row 3: Movement Type Filter
        row3 = tk.Frame(filter_frame, bg=BG_SURFACE_CARD)
        row3.pack(fill="x", pady=(SP_6, SP_0))

        ds_filter_label(row3, text="Filter Jenis Mutasi:").pack(side="left", padx=(SP_0, SP_6))
        self.cb_movement_type = ds_filter_combobox(
            row3, values=["Semua Mutasi", "Pembelian (BPB)", "Penjualan", "Retur Pembelian", "Retur Penjualan", "Stok Opname (+)", "Stok Opname (-)", "Transfer Masuk", "Transfer Keluar", "Lainnya"],
            width=20,
            command=lambda e: (setattr(self.paginator, "current_page", 1) if hasattr(self, "paginator") else None, self._render_card())
        )
        self.cb_movement_type.current(0)
        self.cb_movement_type.pack(side="left", padx=(SP_0, SP_12))

        # Export Buttons
        self.btn_export_excel = create_btn_success(
            row2, text="Export Excel", command=self._export_excel, size="filter"
        )
        self.btn_export_excel.pack(side="right", padx=(SP_4, SP_0))

        self.btn_export_csv = create_btn_outline(
            row2, text="CSV", command=self._export_csv, size="sm"
        )
        self.btn_export_csv.pack(side="right", padx=(SP_0, SP_4))

        # Product Profile Info Banner
        self.info_banner = tk.Frame(main_card, bg=BG_SUCCESS, relief="solid", bd=1, padx=SP_12, pady=SP_6, highlightbackground=BORDER_DEFAULT)
        self.info_banner.pack(fill="x", padx=SP_16, pady=(SP_6, SP_8))
        self.lbl_prod_info = tk.Label(
            self.info_banner, text="Pilih produk di atas untuk melihat detail pergerakan kartu stok.",
            font=(FONT_NAME, 9, "bold"), fg=TEXT_SUCCESS, bg=BG_SUCCESS
        )
        self.lbl_prod_info.pack(side="left")

        # 4 KPI Summary Cards
        kpi_row = tk.Frame(main_card, bg=BG_SURFACE_CARD, padx=SP_16)
        kpi_row.pack(fill="x", pady=(SP_0, SP_8))
        for i in range(4):
            kpi_row.columnconfigure(i, weight=1)

        self.kpi_opening = self._create_kpi_card(kpi_row, 0, "Saldo Awal Periode", "0 PCS", COLOR_PRIMARY, COLOR_CYAN)
        self.kpi_in = self._create_kpi_card(kpi_row, 1, "Total Masuk (+)", "+0 PCS", COLOR_GREEN, COLOR_GREEN)
        self.kpi_out = self._create_kpi_card(kpi_row, 2, "Total Keluar (-)", "-0 PCS", COLOR_RED, COLOR_RED)
        self.kpi_closing = self._create_kpi_card(kpi_row, 3, "Saldo Akhir Berjalan", "0 PCS", COLOR_BLUE, COLOR_BLUE)

        # Treeview Table Box
        table_frame = tk.Frame(main_card, bg=BG_SURFACE_CARD, padx=SP_16)
        table_frame.pack(fill="both", expand=True, pady=(SP_0, SP_10))

        cols = ("no", "datetime", "doc_no", "type", "qty_in", "qty_out", "running_balance", "user", "notes")
        self.tree = ttk.Treeview(table_frame, columns=cols, show="headings", selectmode="browse")
        self.tree.heading("no", text="No.")
        self.tree.heading("datetime", text="Waktu & Tanggal")
        self.tree.heading("doc_no", text="No. Dokumen / Referensi")
        self.tree.heading("type", text="Jenis Transaksi / Mutasi")
        self.tree.heading("qty_in", text="Masuk (+)")
        self.tree.heading("qty_out", text="Keluar (-)")
        self.tree.heading("running_balance", text="Saldo Berjalan")
        self.tree.heading("user", text="Petugas")
        self.tree.heading("notes", text="Catatan Transaksi")

        self.tree.column("no", width=35, anchor="center")
        self.tree.column("datetime", width=130, anchor="center")
        self.tree.column("doc_no", width=160, anchor="w")
        self.tree.column("type", width=180, anchor="w")
        self.tree.column("qty_in", width=90, anchor="center")
        self.tree.column("qty_out", width=90, anchor="center")
        self.tree.column("running_balance", width=110, anchor="center")
        self.tree.column("user", width=120, anchor="w")
        self.tree.column("notes", width=240, anchor="w")

        setup_treeview_zebra_striping(self.tree)
        self.tree.tag_configure("negative", background=BG_ERROR_CONTAINER, foreground=COLOR_RED_HOVER, font=(FONT_NAME, 9, "bold"))

        scroll_y = ttk.Scrollbar(table_frame, orient="vertical", command=self.tree.yview)
        scroll_x = ttk.Scrollbar(table_frame, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=scroll_y.set, xscrollcommand=scroll_x.set)

        self.tree.pack(side="left", fill="both", expand=True)
        scroll_y.pack(side="right", fill="y")
        scroll_x.pack(side="bottom", fill="x")

        # Paginasi Terpusat
        self.paginator = TablePaginator(
            main_card,
            on_page_changed_callback=self._render_card,
            page_size=25,
            bg=BG_SURFACE_CARD,
            fg=TEXT_PRIMARY,
            compact=False
        )
        self.paginator.pack(fill="x", padx=SP_16, pady=(0, SP_8))



    def _update_action_buttons_state(self):
        has_prod = bool(getattr(self, "_selected_product", None) or getattr(self, "selected_product", None))
        st = "normal" if has_prod else "disabled"
        if hasattr(self, "btn_query"):
            self.btn_query.configure(state=st)
        if hasattr(self, "preset_btns"):
            for b in self.preset_btns:
                b.configure(state=st)
        if hasattr(self, "btn_export_excel"):
            self.btn_export_excel.configure(state=st)
        if hasattr(self, "btn_export_csv"):
            self.btn_export_csv.configure(state=st)

    def _open_datepicker(self, target_entry, companion_entry=None):
        try:
            curr_str = target_entry.get().strip()
            curr_val = datetime.strptime(curr_str, "%Y-%m-%d").date()
        except Exception:
            curr_val = get_today_wib()

        def _on_select(chosen_date):
            target_entry.delete(0, "end")
            target_entry.insert(0, chosen_date.strftime("%Y-%m-%d"))

        DatePickerModal(self, initial_date=curr_val, on_select=_on_select, companion_entry=companion_entry, max_range_days=31)

    def _init_defaults(self):
        today = get_today_wib()
        start_30 = today - timedelta(days=30)
        self.ent_start.delete(0, "end")
        self.ent_start.insert(0, str(start_30))
        self.ent_end.delete(0, "end")
        self.ent_end.insert(0, str(today))
        self._update_action_buttons_state()

    def _set_date_preset(self, preset):
        today = get_today_wib()
        self.ent_end.delete(0, "end")
        self.ent_end.insert(0, str(today))
        self.ent_start.delete(0, "end")

        if preset == 0:
            self.ent_start.insert(0, str(today))
        elif preset == "yesterday":
            yesterday = today - timedelta(days=1)
            self.ent_start.insert(0, str(yesterday))
            self.ent_end.delete(0, "end")
            self.ent_end.insert(0, str(yesterday))
        elif preset == "week":
            start_week = today - timedelta(days=today.weekday())
            self.ent_start.insert(0, str(start_week))
        elif preset == "month":
            self.ent_start.insert(0, str(date(today.year, today.month, 1)))
        else:
            self.ent_start.insert(0, str(today - timedelta(days=preset)))
        self.load_stock_card()

    def load_products_and_card(self):
        if getattr(self, "_selected_product", None):
            self.load_stock_card()
            return
        if getattr(self, "product_id", None):
            self.select_product_and_load(self.product_id)
            return
        self.is_loading = True
        self._selected_product = None
        self._update_action_buttons_state()
        self.ent_search_prod.delete(0, "end")
        self._hide_dropdown()
        self.is_loading = False
        self.ent_search_prod.focus_set()

    def load_data(self):
        """Standardized lifecycle contract (gemini.md Bab 7.1)."""
        self.load_products_and_card()

    def _get_selected_product_id(self):
        if self._selected_product:
            return self._selected_product.get("id")
        return None

    # ---- Search-as-you-type for product combobox ----
    def _on_search_key(self, event=None):
        if not self.ent_search_prod.get().strip():
            self._selected_product = None
            self._update_action_buttons_state()
        if self._search_debounce_id:
            self.after_cancel(self._search_debounce_id)
        self._search_debounce_id = self.after(250, self._do_search)

    def _do_search(self):
        q = self.ent_search_prod.get().strip()
        def _task():
            return api_client.search_products_light(query=q, limit=60)
        def _on_done(results):
            if not self.winfo_exists():
                return
            self._dropdown_products = results or []
            self._populate_dropdown()
        def _on_err(err):
            self._dropdown_products = []
            self._populate_dropdown()
        run_in_background(_task, on_done=_on_done, on_error=_on_err)

    def _populate_dropdown(self):
        self._hide_dropdown()
        if not self._dropdown_products:
            return
        self.prod_listbox = tk.Listbox(
            self.search_frame, font=(FONT_NAME, 8), width=55, height=min(8, len(self._dropdown_products)),
            bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, selectbackground=COLOR_BLUE,
            selectforeground=TEXT_ON_DARK, relief="solid", bd=1, highlightthickness=0
        )
        self.prod_listbox.pack()
        for p in self._dropdown_products:
            label = f"{p.get('barcode', '')} - {p.get('name', '')} ({p.get('unit', 'PCS')})"
            self.prod_listbox.insert("end", label)
        self.prod_listbox.bind("<ButtonRelease-1>", self._on_dropdown_select)
        self.prod_listbox.bind("<Return>", self._on_dropdown_select)
        self.prod_listbox.bind("<Down>", lambda e: self.prod_listbox.focus_set())
        self.prod_listbox.bind("<Escape>", lambda e: self._hide_dropdown())
        self.prod_listbox.focus_set()

    def _hide_dropdown(self):
        if self.prod_listbox:
            self.prod_listbox.destroy()
            self.prod_listbox = None

    def _on_dropdown_select(self, event=None):
        sel = self.prod_listbox.curselection()
        if not sel:
            return
        idx = sel[0]
        if idx < len(self._dropdown_products):
            p = self._dropdown_products[idx]
            self._selected_product = p
            self._update_action_buttons_state()
            label = f"{p.get('barcode', '')} - {p.get('name', '')} ({p.get('unit', 'PCS')})"
            self.ent_search_prod.delete(0, "end")
            self.ent_search_prod.insert(0, label)
        self._hide_dropdown()
        self.load_stock_card()

    def _select_first_dropdown(self):
        if self.prod_listbox and self._dropdown_products:
            self.prod_listbox.selection_set(0)
            self._on_dropdown_select()

    def _focus_first_dropdown(self):
        if self.prod_listbox:
            self.prod_listbox.focus_set()
            self.prod_listbox.selection_set(0)

    def _show_dropdown(self):
        if self.prod_listbox and not self.prod_listbox.winfo_ismapped():
            self.prod_listbox.pack()

    def load_stock_card(self):
        p_id = self._get_selected_product_id()
        if not p_id:
            messagebox.showwarning("Pilih Produk", "Silakan pilih produk dari daftar pencarian.", parent=self)
            return

        store_id = client_config.get("store_id", 1)
        s_date = self.ent_start.get().strip()
        e_date = self.ent_end.get().strip()

        def _task():
            return api_client.get_stock_card(product_id=p_id, store_id=store_id, start_date=s_date, end_date=e_date)

        def _on_done(res):
            self.card_data = res
            if hasattr(self, "paginator"):
                self.paginator.current_page = 1
            self._render_card()

        def _on_err(err):
            messagebox.showerror("Gagal Memuat Kartu Stok", str(err), parent=self)

        run_in_background(_task, on_done=_on_done, on_error=_on_err)

    def _render_card(self):
        if not self.card_data:
            return

        prod = self.card_data.get("product", {})
        unit = prod.get("unit") if (prod and prod.get("unit")) else None
        if not unit and self._selected_product:
            unit = self._selected_product.get("unit")
        if not unit:
            unit = "PCS"

        op_bal = self.card_data.get("opening_balance", 0)
        tot_in = self.card_data.get("total_in", 0)
        tot_out = self.card_data.get("total_out", 0)
        cl_bal = self.card_data.get("closing_balance", 0)
        cost_val = self.card_data.get("total_cost_value", 0.0)

        # Update Info Banner
        info_txt = (
            f"[{prod.get('barcode', '-')}] {prod.get('name', '-')} |"
            f"Kategori: {prod.get('category_name', '-')}  |  "
            f"Harga Beli: {format_rupiah(prod.get('buy_price', 0))}  |  "
            f"Harga Jual: {format_rupiah(prod.get('sell_price', 0))}  |  "
            f"Total Nilai Aset: {format_rupiah(cost_val)}"
        )
        self.lbl_prod_info.configure(text=info_txt)

        # Update KPI Badges
        self.kpi_opening.configure(text=f"{op_bal:,} {unit}".replace(",", "."))
        self.kpi_in.configure(text=f"+{tot_in:,} {unit}".replace(",", "."))
        self.kpi_out.configure(text=f"-{tot_out:,} {unit}".replace(",", "."))
        self.kpi_closing.configure(text=f"{cl_bal:,} {unit}".replace(",", "."))

        # Clear Tree
        for row in self.tree.get_children():
            self.tree.delete(row)

        movements = self.card_data.get("movements", [])
        sel_type = self.cb_movement_type.get()
        filtered_movements = []
        for m in movements:
            movement_type_disp = m.get("movement_type_display", m.get("movement_type", "-"))
            if sel_type != "Semua Mutasi" and not self._matches_movement_type(sel_type, movement_type_disp, m):
                continue
            filtered_movements.append(m)

        if hasattr(self, "paginator"):
            sliced_movements, start_idx = self.paginator.get_slice(filtered_movements)
        else:
            sliced_movements, start_idx = filtered_movements, 0

        for offset, m in enumerate(sliced_movements, start=1):
            idx = start_idx + offset
            movement_type_disp = m.get("movement_type_display", m.get("movement_type", "-"))

            qty_in = m.get('qty_in') or 0
            qty_out = m.get('qty_out') or 0
            qty_in_str = f"+{qty_in}" if qty_in > 0 else "-"
            qty_out_str = f"-{qty_out}" if qty_out > 0 else "-"

            running_balance = m.get('running_balance', 0)
            tag = get_zebra_tag(idx - 1)
            if running_balance < 0:
                tag = "negative"
            self.tree.insert("", "end", values=(
                idx,
                m.get("created_at", "-"),
                m.get("reference_no", "-"),
                movement_type_disp,
                qty_in_str,
                qty_out_str,
                f"{running_balance:,}".replace(",", "."),
                m.get("processed_by", "-"),
                m.get("notes", "-")
            ), tags=(tag,))

    def _matches_movement_type(self, sel_type, display, m):
        disp_low = display.lower()
        key = m.get("movement_type", "").upper()
        if sel_type == "Pembelian (BPB)":
            return "PURCHASE" in key or "COGS" in key and "IN" in key
        if sel_type == "Penjualan":
            return "SALE" in key and "RETURN" not in key
        if sel_type == "Retur Pembelian":
            return "PURCHASE_RETURN" in key or ("RETURN" in key and "PURCHASE" in key)
        if sel_type == "Retur Penjualan":
            return "SALES_RETURN" in key or ("RETURN" in key and "SALE" in key)
        if sel_type == "Stok Opname (+)":
            return "OPNAME" in key and ("SURPLUS" in key or "+" in display)
        if sel_type == "Stok Opname (-)":
            return "OPNAME" in key and ("DEFICIT" in key or "-" in display)
        if sel_type == "Transfer Masuk":
            return "TRANSFER" in key and ("IN" in key or "+" in display)
        if sel_type == "Transfer Keluar":
            return "TRANSFER" in key and ("OUT" in key or "-" in display)
        if sel_type == "Lainnya":
            known = ("PURCHASE", "SALE", "RETURN", "OPNAME", "TRANSFER")
            return not any(k in key for k in known)
        return True

    def _export_excel(self):
        if not self.card_data or not self.card_data.get("movements"):
            messagebox.showinfo("Export", "Tidak ada data kartu stok untuk diekspor!", parent=self)
            return

        if not HAS_OPENPYXL:
            messagebox.showwarning("Info", "Library openpyxl tidak tersedia, beralih ke CSV.", parent=self)
            self._export_csv()
            return

        prod = dict(self.card_data.get("product", {}))
        card_data = dict(self.card_data)
        s_date = self.ent_start.get().strip()
        e_date = self.ent_end.get().strip()
        filename = filedialog.asksaveasfilename(
            parent=self,
            title="Simpan Laporan Kartu Stok",
            defaultextension=".xlsx",
            filetypes=[("Excel Workbook", "*.xlsx")],
            initialfile=f"Kartu_Stok_{prod.get('barcode', 'Barang')}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.xlsx"
        )
        if not filename:
            return

        def _bg_task():
            wb = openpyxl.Workbook()
            ws = wb.active
            ws.title = "Kartu Stok"

            title_font = Font(name="Segoe UI", size=14, bold=True, color="004D40")
            header_font = Font(name="Segoe UI", size=10, bold=True, color="FFFFFF")
            header_fill = PatternFill(start_color="0F766E", end_color="0F766E", fill_type="solid")
            thin_border = Border(
                left=Side(style='thin', color='CCCCCC'), right=Side(style='thin', color='CCCCCC'),
                top=Side(style='thin', color='CCCCCC'), bottom=Side(style='thin', color='CCCCCC')
            )

            ws["A1"] = f"LAPORAN KARTU STOK: [{prod.get('barcode')}] {prod.get('name')}"
            ws["A1"].font = title_font
            ws["A2"] = f"Periode: {s_date} s/d {e_date} | Saldo Awal: {card_data.get('opening_balance', 0)} | Saldo Akhir: {card_data.get('closing_balance', 0)}"
            ws["A2"].font = Font(name="Segoe UI", size=9, italic=True)

            headers = ["No", "Waktu & Tanggal", "No. Dokumen", "Jenis Mutasi", "Masuk (+)", "Keluar (-)", "Saldo Berjalan", "Petugas", "Catatan"]
            ws.append([])
            ws.append(headers)

            for col_num in range(1, len(headers) + 1):
                cell = ws.cell(row=4, column=col_num)
                cell.font = header_font
                cell.fill = header_fill
                cell.alignment = Alignment(horizontal="center", vertical="center")

            movements = card_data.get("movements", [])
            for idx, m in enumerate(movements, start=1):
                ws.append([
                    idx,
                    m.get("created_at", "-"),
                    m.get("reference_no", "-"),
                    m.get("movement_type_display", m.get("movement_type", "-")),
                    m.get("qty_in", 0),
                    m.get("qty_out", 0),
                    m.get("running_balance", 0),
                    m.get("processed_by", "-"),
                    m.get("notes", "-")
                ])
                for col_num in range(1, len(headers) + 1):
                    c = ws.cell(row=4 + idx, column=col_num)
                    c.border = thin_border
                    if col_num in (5, 6, 7):
                        c.alignment = Alignment(horizontal="right")
                    elif col_num in (1, 2):
                        c.alignment = Alignment(horizontal="center")

            for col in ws.columns:
                max_len = max(len(str(cell.value or '')) for cell in col)
                col_letter = get_column_letter(col[0].column)
                ws.column_dimensions[col_letter].width = max(max_len + 3, 11)

            wb.save(filename)
            return filename

        def _on_done(res):
            if res:
                messagebox.showinfo("Export Sukses", f"Laporan Kartu Stok disimpan ke:\n{res}", parent=self)

        def _on_error(err):
            messagebox.showerror("Export Gagal", f"Gagal mengekspor: {err}", parent=self)

        run_in_background(_bg_task, on_done=_on_done, on_error=_on_error, root=self)

    def _export_csv(self):
        if not self.card_data or not self.card_data.get("movements"):
            messagebox.showinfo("Export", "Tidak ada data kartu stok untuk diekspor!", parent=self)
            return

        prod = self.card_data.get("product", {})
        filename = filedialog.asksaveasfilename(
            parent=self,
            title="Simpan Laporan Kartu Stok (CSV)",
            defaultextension=".csv",
            filetypes=[("CSV Files", "*.csv")],
            initialfile=f"Kartu_Stok_{prod.get('barcode', 'Barang')}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
        )
        if not filename:
            return

        try:
            with open(filename, "w", newline="", encoding="utf-8-sig") as f:
                writer = csv.writer(f)
                writer.writerow(["No", "Waktu & Tanggal", "No. Dokumen", "Jenis Mutasi", "Masuk (+)", "Keluar (-)", "Saldo Berjalan", "Petugas", "Catatan"])
                movements = self.card_data.get("movements", [])
                for idx, m in enumerate(movements, start=1):
                    writer.writerow([
                        idx,
                        m.get("created_at", "-"),
                        m.get("reference_no", "-"),
                        m.get("movement_type_display", m.get("movement_type", "-")),
                        m.get("qty_in", 0),
                        m.get("qty_out", 0),
                        m.get("running_balance", 0),
                        m.get("processed_by", "-"),
                        m.get("notes", "-")
                    ])
            messagebox.showinfo("Export Sukses", f"File CSV disimpan ke:\n{filename}", parent=self)
        except Exception as e:
            messagebox.showerror("Export Gagal", f"Gagal mengekspor CSV: {e}", parent=self)
