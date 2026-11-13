import tkinter as tk
from tkinter import ttk, messagebox, filedialog
import customtkinter as ctk
import csv
from datetime import datetime, timedelta
from desktop.locale_id import get_today_wib, get_now_wib

try:
    import openpyxl
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
    from openpyxl.utils import get_column_letter
    HAS_OPENPYXL = True
except ImportError:
    openpyxl = None
    HAS_OPENPYXL = False

from desktop.styles import (
    BG_INPUT_FIELD,
    BG_MAIN,
    BG_SURFACE,
    BG_SURFACE_CARD,
    BORDER_DEFAULT,
    COLOR_BLUE,
    COLOR_CYAN,
    COLOR_GREEN,
    COLOR_PRIMARY,
    COLOR_PURPLE,
    COLOR_RED,
    FONT_NAME,
    TEXT_MUTED,
    TEXT_PLACEHOLDER,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
    attach_focus_lifecycle,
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
    SP_20,
    SP_4,
    SP_6,
    SP_8,
)
from desktop.api_client import api_client, run_in_background
from desktop.export_helper import format_export_error
from desktop.config import client_config
from desktop.views.datepicker_modal import DatePickerModal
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


class ReportMovementSummaryView(KPICardMixin, tk.Frame):
    """
    📊 View Laporan Rekapitulasi Mutasi Stok Barang (Stock Movement Summary Report)
    Halaman Tab Utama untuk Matriks Terperinci: Saldo Awal | Pembelian | Retur Jual | Opname (+) |
    Penjualan | Retur Beli | Rusak | Opname (-) | Saldo Akhir.
    """
    def __init__(self, parent, main_app):
        super().__init__(parent, bg=BG_MAIN)
        self.main_app = main_app
        self.overview = None

        self.raw_data = []
        self.filtered_data = []
        self.is_loading = False

        self._build_ui()
        self._init_defaults()
        is_unauth_main = getattr(main_app, "__class__", None).__name__ == "MainWindow" and getattr(main_app, "current_user", None) is None
        if not is_unauth_main:
            self.load_summary_data()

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
            text="LAPORAN REKAPITULASI MUTASI PERSEDIAAN (REKAP TRANSAKSI / LPPTK)",
            font=(FONT_NAME, 12, "bold"),
            fg=COLOR_CYAN,
            bg=BG_SURFACE
        ).pack(anchor="w")

        tk.Label(
            head_left,
            text="Matriks Arus Barang & Valuasi HPP: Saldo Awal | Pembelian | Retur Jual | Opname (+) | Penjualan | Retur Beli | Rusak | Opname (-) | Saldo Akhir",
            font=(FONT_NAME, 9),
            fg=TEXT_SECONDARY,
            bg=BG_SURFACE
        ).pack(anchor="w")

        btn_refresh = create_btn_secondary(
            head_row, text="Segarkan Data", command=self.load_summary_data, size="sm"
        )
        btn_refresh.pack(side="right")

        # 2. Main Content Card
        main_card = ctk.CTkFrame(container, fg_color=BG_SURFACE_CARD, corner_radius=10, border_width=1, border_color=BORDER_DEFAULT)
        main_card.pack(fill="both", expand=True)

        # 3. Filter Section Box
        filter_frame = tk.Frame(main_card, bg=BG_SURFACE_CARD, padx=SP_16, pady=SP_10)
        filter_frame.pack(fill="x")

        # Mode Selection & Date Range
        row1 = tk.Frame(filter_frame, bg=BG_SURFACE_CARD)
        row1.pack(fill="x", pady=(SP_0, SP_8))

        tk.Label(row1, text="Mode Rekap:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left", padx=(SP_0, SP_6))
        self.mode_var = tk.StringVar(value="DAILY")
        rb_month = tk.Radiobutton(
            row1, text="Bulanan (Monthly)", variable=self.mode_var, value="MONTHLY",
            font=(FONT_NAME, 9, "bold"), fg=TEXT_PRIMARY, bg=BG_SURFACE_CARD, activebackground=BG_SURFACE_CARD,
            selectcolor=BG_INPUT_FIELD, command=self._toggle_mode_inputs
        )
        rb_month.pack(side="left", padx=(SP_0, SP_10))
        rb_daily = tk.Radiobutton(
            row1, text="Harian (Daily)", variable=self.mode_var, value="DAILY",
            font=(FONT_NAME, 9, "bold"), fg=TEXT_PRIMARY, bg=BG_SURFACE_CARD, activebackground=BG_SURFACE_CARD,
            selectcolor=BG_INPUT_FIELD, command=self._toggle_mode_inputs
        )
        rb_daily.pack(side="left", padx=(SP_0, SP_20))

        # Monthly inputs frame
        self.f_month_inputs = tk.Frame(row1, bg=BG_SURFACE_CARD)
        self.f_month_inputs.pack(side="left")

        tk.Label(self.f_month_inputs, text="Tahun:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left", padx=(SP_0, SP_4))
        self.ent_year = ctk.CTkEntry(
            self.f_month_inputs, font=(FONT_NAME, 10), width=65, height=28,
            fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, border_color=BORDER_DEFAULT, corner_radius=4
        )
        self.ent_year.pack(side="left", padx=(SP_0, SP_10))

        tk.Label(self.f_month_inputs, text="Bulan (1-12):", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left", padx=(SP_0, SP_4))
        self.ent_month = ctk.CTkEntry(
            self.f_month_inputs, font=(FONT_NAME, 10), width=50, height=28,
            fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, border_color=BORDER_DEFAULT, corner_radius=4
        )
        self.ent_month.pack(side="left", padx=(SP_0, SP_12))

        # Daily inputs frame
        self.f_daily_inputs = tk.Frame(row1, bg=BG_SURFACE_CARD)

        tk.Label(self.f_daily_inputs, text="Dari Tgl:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left", padx=(SP_0, SP_4))
        self.ent_daily_from = ctk.CTkEntry(
            self.f_daily_inputs, font=(FONT_NAME, 10), width=95, height=28,
            fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, border_color=BORDER_DEFAULT, corner_radius=4
        )
        self.ent_daily_from.pack(side="left", padx=(SP_0, SP_2))

        btn_daily_from_cal = create_btn_outline(
            self.f_daily_inputs, text="Pilih Tgl", size="filter", command=lambda: self._open_datepicker(self.ent_daily_from, companion_entry=self.ent_daily_to)
        )
        btn_daily_from_cal.pack(side="left", padx=(SP_0, SP_8))

        tk.Label(self.f_daily_inputs, text="Sampai Tgl:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left", padx=(SP_0, SP_4))
        self.ent_daily_to = ctk.CTkEntry(
            self.f_daily_inputs, font=(FONT_NAME, 10), width=95, height=28,
            fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, border_color=BORDER_DEFAULT, corner_radius=4
        )
        self.ent_daily_to.pack(side="left", padx=(SP_0, SP_2))

        btn_daily_to_cal = create_btn_outline(
            self.f_daily_inputs, text="Pilih Tgl", size="filter", command=lambda: self._open_datepicker(self.ent_daily_to, companion_entry=self.ent_daily_from)
        )
        btn_daily_to_cal.pack(side="left", padx=(SP_0, SP_12))

        btn_load = create_btn_primary(
            row1, text="Tampilkan Rekap Mutasi", size="filter", command=self.load_summary_data
        )
        btn_load.pack(side="left")

        # Row 2: Search Entry & Action Export Buttons
        row2 = tk.Frame(filter_frame, bg=BG_SURFACE_CARD)
        row2.pack(fill="x", pady=(SP_4, SP_0))

        ds_filter_label(row2, text="Cari Produk / Barcode:").pack(side="left", padx=(SP_0, SP_6))
        self.ent_search = ds_search_entry(
            row2, placeholder_text="Pencarian barcode / nama produk...", width=240,
            command=self._filter_table
        )
        self.ent_search.pack(side="left", padx=(SP_0, SP_10))

        self.btn_open_card = create_btn_outline(
            row2, text="Buka Kartu Stok Item", size="filter", command=self._open_selected_stock_card
        )
        self.btn_open_card.pack(side="left", padx=SP_4)
        self.btn_open_card.configure(state="disabled")

        self.show_rp_var = tk.BooleanVar(value=False)
        self.chk_show_rp = ctk.CTkCheckBox(
            row2,
            text="Tampilkan Nilai (Rp) / LPPTK",
            variable=self.show_rp_var,
            command=self._on_toggle_rp_display,
            font=(FONT_NAME, 9, "bold"),
            text_color=TEXT_PRIMARY,
            fg_color=COLOR_PRIMARY,
            border_color=BORDER_DEFAULT,
            corner_radius=4,
            width=20,
            height=20
        )
        self.chk_show_rp.pack(side="left", padx=(SP_10, SP_4))

        btn_export_excel = create_btn_success(
            row2, text="Export Excel", size="sm", command=self._export_excel
        )
        btn_export_excel.pack(side="right", padx=(SP_4, SP_0))

        btn_export_csv = create_btn_outline(
            row2, text="CSV", size="sm", command=self._export_csv
        )
        btn_export_csv.pack(side="right", padx=(SP_0, SP_4))

        # 4. 5 KPI Summary Cards
        kpi_row = tk.Frame(main_card, bg=BG_SURFACE_CARD, padx=SP_16)
        kpi_row.pack(fill="x", pady=(SP_0, SP_8))
        for i in range(5):
            kpi_row.columnconfigure(i, weight=1)

        self.kpi_opening = self._create_kpi_card(kpi_row, 0, "Total Saldo Awal", "0", COLOR_PRIMARY)
        self.kpi_in = self._create_kpi_card(kpi_row, 1, "Total Masuk (+)", "+0", COLOR_GREEN)
        self.kpi_out = self._create_kpi_card(kpi_row, 2, "Total Keluar (-)", "-0", COLOR_RED)
        self.kpi_closing = self._create_kpi_card(kpi_row, 3, "Total Saldo Akhir", "0", COLOR_BLUE)
        self.kpi_cost = self._create_kpi_card(kpi_row, 4, "Total Nilai Persediaan", "Rp 0", COLOR_PURPLE)

        # 5. Treeview Matrix Table
        table_frame = tk.Frame(main_card, bg=BG_SURFACE_CARD, padx=SP_16)
        table_frame.pack(fill="both", expand=True, pady=(SP_0, SP_10))

        cols = (
            "no", "barcode", "name", "opening",
            "p_qty", "s_ret", "op_surp", "tot_in",
            "s_qty", "p_ret", "dmg", "op_def", "tot_out",
            "closing", "unit", "cost_val"
        )
        self.tree = ttk.Treeview(table_frame, columns=cols, show="headings", selectmode="browse")

        self.tree.heading("no", text="No.")
        self.tree.heading("barcode", text="Barcode")
        self.tree.heading("name", text="Nama Produk")
        self.tree.heading("opening", text="Awal")
        self.tree.heading("p_qty", text="Beli(+)")
        self.tree.heading("s_ret", text="Ret.Jual(+)")
        self.tree.heading("op_surp", text="Opn(+)")
        self.tree.heading("tot_in", text="Tot.In")
        self.tree.heading("s_qty", text="Jual(-)")
        self.tree.heading("p_ret", text="Ret.Beli(-)")
        self.tree.heading("dmg", text="Rusak(-)")
        self.tree.heading("op_def", text="Opn(-)")
        self.tree.heading("tot_out", text="Tot.Out")
        self.tree.heading("closing", text="Akhir")
        self.tree.heading("unit", text="Sat")
        self.tree.heading("cost_val", text="Nilai Aset (Rp)")

        self.tree.column("no", width=35, anchor="center")
        self.tree.column("barcode", width=105, anchor="w")
        self.tree.column("name", width=190, anchor="w")
        self.tree.column("opening", width=55, anchor="center")
        self.tree.column("p_qty", width=60, anchor="center")
        self.tree.column("s_ret", width=65, anchor="center")
        self.tree.column("op_surp", width=55, anchor="center")
        self.tree.column("tot_in", width=60, anchor="center")
        self.tree.column("s_qty", width=60, anchor="center")
        self.tree.column("p_ret", width=65, anchor="center")
        self.tree.column("dmg", width=55, anchor="center")
        self.tree.column("op_def", width=55, anchor="center")
        self.tree.column("tot_out", width=60, anchor="center")
        self.tree.column("closing", width=60, anchor="center")
        self.tree.column("unit", width=45, anchor="center")
        self.tree.column("cost_val", width=110, anchor="e")

        setup_treeview_zebra_striping(self.tree)

        scroll_y = ttk.Scrollbar(table_frame, orient="vertical", command=self.tree.yview)
        scroll_x = ttk.Scrollbar(table_frame, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=scroll_y.set, xscrollcommand=scroll_x.set)

        self.tree.pack(side="left", fill="both", expand=True)
        scroll_y.pack(side="right", fill="y")
        scroll_x.pack(side="bottom", fill="x")

        # Paginasi Terpusat
        self.paginator = TablePaginator(
            main_card,
            on_page_changed_callback=self._render_table,
            page_size=25,
            bg=BG_SURFACE_CARD,
            fg=TEXT_PRIMARY,
            compact=False
        )
        self.paginator.pack(fill="x", padx=SP_16, pady=(0, SP_8))

        self.tree.bind("<Double-1>", lambda e: self._open_selected_stock_card())
        self.tree.bind("<<TreeviewSelect>>", lambda e: self._update_open_card_btn())

    def _update_open_card_btn(self):
        has_sel = bool(self.tree.selection())
        st = "normal" if has_sel else "disabled"
        if hasattr(self, "btn_open_card") and self.btn_open_card.winfo_exists():
            self.btn_open_card.configure(state=st)

    def _on_toggle_rp_display(self):
        show_rp = bool(getattr(self, "show_rp_var", None) and self.show_rp_var.get())
        if show_rp:
            self.tree.heading("opening", text="Awal (Rp)")
            self.tree.heading("p_qty", text="Beli(+) (Rp)")
            self.tree.heading("s_ret", text="Ret.Jual(+) (Rp)")
            self.tree.heading("op_surp", text="Opn(+) (Rp)")
            self.tree.heading("tot_in", text="Tot.In (Rp)")
            self.tree.heading("s_qty", text="Jual(-) (Rp)")
            self.tree.heading("p_ret", text="Ret.Beli(-) (Rp)")
            self.tree.heading("dmg", text="Rusak(-) (Rp)")
            self.tree.heading("op_def", text="Opn(-) (Rp)")
            self.tree.heading("tot_out", text="Tot.Out (Rp)")
            self.tree.heading("closing", text="Akhir (Rp)")
        else:
            self.tree.heading("opening", text="Awal")
            self.tree.heading("p_qty", text="Beli(+)")
            self.tree.heading("s_ret", text="Ret.Jual(+)")
            self.tree.heading("op_surp", text="Opn(+)")
            self.tree.heading("tot_in", text="Tot.In")
            self.tree.heading("s_qty", text="Jual(-)")
            self.tree.heading("p_ret", text="Ret.Beli(-)")
            self.tree.heading("dmg", text="Rusak(-)")
            self.tree.heading("op_def", text="Opn(-)")
            self.tree.heading("tot_out", text="Tot.Out")
            self.tree.heading("closing", text="Akhir")
        self._render_table()



    def _toggle_mode_inputs(self):
        mode = self.mode_var.get()
        if mode == "MONTHLY":
            self.f_daily_inputs.pack_forget()
            self.f_month_inputs.pack(side="left")
        else:
            self.f_month_inputs.pack_forget()
            self.f_daily_inputs.pack(side="left")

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
        self.ent_year.delete(0, "end")
        self.ent_year.insert(0, str(today.year))
        self.ent_month.delete(0, "end")
        self.ent_month.insert(0, str(today.month))
        self.ent_daily_from.delete(0, "end")
        self.ent_daily_from.insert(0, str(today - timedelta(days=7)))
        self.ent_daily_to.delete(0, "end")
        self.ent_daily_to.insert(0, str(today))

    def load_data(self):
        self.load_summary_data()

    def load_summary_data(self):
        if self.is_loading:
            return

        store_id = client_config.get("store_id", 1)
        mode = self.mode_var.get()

        # Ekstraksi nilai input widget di Main UI Thread agar thread-safe
        if mode == "MONTHLY":
            try:
                yr = int(self.ent_year.get().strip())
            except (ValueError, AttributeError):
                yr = get_today_wib().year
            try:
                mo = int(self.ent_month.get().strip())
            except (ValueError, AttributeError):
                mo = get_today_wib().month
            d_from, d_to = None, None
        else:
            yr, mo = None, None
            d_from = self.ent_daily_from.get().strip() if hasattr(self, "ent_daily_from") else None
            d_to = self.ent_daily_to.get().strip() if hasattr(self, "ent_daily_to") else None

        self.is_loading = True

        def _task():
            if mode == "MONTHLY":
                return api_client.get_monthly_stock_balances(store_id=store_id, year=yr, month=mo)
            else:
                return api_client.get_daily_stock_balances(store_id=store_id, date_from=d_from, date_to=d_to, limit=None)

        def _on_done(res):
            self.is_loading = False
            if not self.winfo_exists():
                return
            raw = res or []
            # Jika respon berupa baris per-hari unaggregated (memiliki "id" dan "balance_date"):
            # Agregasi urut tanggal ascending agar opening_qty adalah hari pertama & closing_qty hari terakhir
            if raw and "balance_date" in raw[0] and "id" in raw[0]:
                raw_sorted = sorted(raw, key=lambda x: str(x.get("balance_date", "")))
                agg = {}
                for r in raw_sorted:
                    pid = r["product_id"]
                    if pid not in agg:
                        agg[pid] = {
                            "product_id": pid,
                            "product_name": r.get("product_name", "-"),
                            "product_barcode": r.get("product_barcode", "-"),
                            "unit": r.get("unit", "PCS"),
                            "opening_qty": r.get("opening_qty") or 0,
                            "purchase_qty": 0, "sales_return_qty": 0, "opname_surplus_qty": 0,
                            "transfer_in_qty": 0, "other_in_qty": 0, "total_in_qty": 0,
                            "sales_qty": 0, "purchase_return_qty": 0, "damage_loss_qty": 0,
                            "opname_deficit_qty": 0, "transfer_out_qty": 0, "other_out_qty": 0, "total_out_qty": 0,
                            "closing_qty": 0, "total_cost_value": 0.0, "buy_price": 0.0,
                        }
                    a = agg[pid]
                    for fld in ["purchase_qty", "sales_return_qty", "opname_surplus_qty",
                                "transfer_in_qty", "other_in_qty", "total_in_qty",
                                "sales_qty", "purchase_return_qty", "damage_loss_qty",
                                "opname_deficit_qty", "transfer_out_qty", "other_out_qty", "total_out_qty"]:
                        a[fld] += r.get(fld) or 0
                    a["closing_qty"] = r.get("closing_qty") if r.get("closing_qty") is not None else a["closing_qty"]
                    a["total_cost_value"] = float(r.get("total_cost_value") or 0)
                    a["buy_price"] = float(r.get("buy_price") or 0)
                self.raw_data = list(agg.values())
            else:
                self.raw_data = raw
            self._filter_table()

        def _on_err(err):
            self.is_loading = False
            if not self.winfo_exists():
                return
            messagebox.showerror("Gagal Memuat Rekap Mutasi", str(err), parent=self)

        run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)

    def _filter_table(self):
        kw = self.ent_search.get().strip().lower()
        if kw:
            self.filtered_data = [
                r for r in self.raw_data
                if kw in r.get("product_name", "").lower() or kw in r.get("product_barcode", "").lower()
            ]
        else:
            self.filtered_data = list(self.raw_data)

        if hasattr(self, "paginator"):
            self.paginator.current_page = 1

        self._render_table()

    def _render_table(self):
        for row in self.tree.get_children():
            self.tree.delete(row)

        tot_op = 0
        tot_in = 0
        tot_out = 0
        tot_cl = 0
        tot_val = 0.0

        tot_op_rp = 0.0
        tot_in_rp = 0.0
        tot_out_rp = 0.0
        tot_cl_rp = 0.0

        for r in self.filtered_data:
            op = r.get("opening_qty") or 0
            p_q = r.get("purchase_qty") or 0
            s_ret = r.get("sales_return_qty") or 0
            op_surp = r.get("opname_surplus_qty") or 0
            t_in = r.get("total_in_qty") if r.get("total_in_qty") is not None else (p_q + s_ret + op_surp)

            s_q = r.get("sales_qty") or 0
            p_ret = r.get("purchase_return_qty") or 0
            dmg = r.get("damage_loss_qty") or 0
            op_def = r.get("opname_deficit_qty") or 0
            t_out = r.get("total_out_qty") if r.get("total_out_qty") is not None else (s_q + p_ret + dmg + op_def)

            cl = r.get("closing_qty") or 0
            c_val = float(r.get("total_cost_value") or 0.0)
            bp = float(r.get("buy_price") or 0.0)
            if bp == 0.0 and cl > 0 and c_val > 0:
                bp = c_val / cl

            tot_op += op
            tot_in += t_in
            tot_out += t_out
            tot_cl += cl
            tot_val += c_val

            tot_op_rp += op * bp
            tot_in_rp += t_in * bp
            tot_out_rp += t_out * bp
            tot_cl_rp += c_val if c_val > 0 else (cl * bp)

        show_rp = bool(getattr(self, "show_rp_var", None) and self.show_rp_var.get())

        if show_rp:
            self.kpi_opening.configure(text=format_rupiah(tot_op_rp))
            self.kpi_in.configure(text=f"+{format_rupiah(tot_in_rp)}")
            self.kpi_out.configure(text=f"-{format_rupiah(tot_out_rp)}")
            self.kpi_closing.configure(text=format_rupiah(tot_cl_rp))
        else:
            self.kpi_opening.configure(text=f"{tot_op:,}".replace(",", "."))
            self.kpi_in.configure(text=f"+{tot_in:,}".replace(",", "."))
            self.kpi_out.configure(text=f"-{tot_out:,}".replace(",", "."))
            self.kpi_closing.configure(text=f"{tot_cl:,}".replace(",", "."))
        self.kpi_cost.configure(text=format_rupiah(tot_val))

        if hasattr(self, "paginator"):
            sliced_data, start_idx = self.paginator.get_slice(self.filtered_data)
        else:
            sliced_data, start_idx = self.filtered_data, 0

        for offset, r in enumerate(sliced_data, 1):
            idx = start_idx + offset
            op = r.get("opening_qty") or 0
            p_q = r.get("purchase_qty") or 0
            s_ret = r.get("sales_return_qty") or 0
            op_surp = r.get("opname_surplus_qty") or 0
            t_in = r.get("total_in_qty") if r.get("total_in_qty") is not None else (p_q + s_ret + op_surp)

            s_q = r.get("sales_qty") or 0
            p_ret = r.get("purchase_return_qty") or 0
            dmg = r.get("damage_loss_qty") or 0
            op_def = r.get("opname_deficit_qty") or 0
            t_out = r.get("total_out_qty") if r.get("total_out_qty") is not None else (s_q + p_ret + dmg + op_def)

            cl = r.get("closing_qty") or 0
            c_val = float(r.get("total_cost_value") or 0.0)
            unit = r.get("unit", "PCS")
            bp = float(r.get("buy_price") or 0.0)
            if bp == 0.0 and cl > 0 and c_val > 0:
                bp = c_val / cl

            if show_rp:
                v_op = format_rupiah(op * bp)
                v_pq = f"+{format_rupiah(p_q * bp)}" if p_q > 0 else "-"
                v_sret = f"+{format_rupiah(s_ret * bp)}" if s_ret > 0 else "-"
                v_opsurp = f"+{format_rupiah(op_surp * bp)}" if op_surp > 0 else "-"
                v_tin = f"+{format_rupiah(t_in * bp)}" if t_in > 0 else "-"
                v_sq = f"-{format_rupiah(s_q * bp)}" if s_q > 0 else "-"
                v_pret = f"-{format_rupiah(p_ret * bp)}" if p_ret > 0 else "-"
                v_dmg = f"-{format_rupiah(dmg * bp)}" if dmg > 0 else "-"
                v_opdef = f"-{format_rupiah(op_def * bp)}" if op_def > 0 else "-"
                v_tout = f"-{format_rupiah(t_out * bp)}" if t_out > 0 else "-"
                v_cl = format_rupiah(c_val if c_val > 0 else cl * bp)
            else:
                v_op = op
                v_pq = f"+{p_q}" if p_q > 0 else "-"
                v_sret = f"+{s_ret}" if s_ret > 0 else "-"
                v_opsurp = f"+{op_surp}" if op_surp > 0 else "-"
                v_tin = f"+{t_in}" if t_in > 0 else "-"
                v_sq = f"-{s_q}" if s_q > 0 else "-"
                v_pret = f"-{p_ret}" if p_ret > 0 else "-"
                v_dmg = f"-{dmg}" if dmg > 0 else "-"
                v_opdef = f"-{op_def}" if op_def > 0 else "-"
                v_tout = f"-{t_out}" if t_out > 0 else "-"
                v_cl = cl

            self.tree.insert("", "end", iid=str(r.get("product_id", idx)), values=(
                idx,
                r.get("product_barcode", "-"),
                r.get("product_name", "-"),
                v_op,
                v_pq,
                v_sret,
                v_opsurp,
                v_tin,
                v_sq,
                v_pret,
                v_dmg,
                v_opdef,
                v_tout,
                v_cl,
                unit,
                format_rupiah(c_val)
            ), tags=(get_zebra_tag(idx - 1),))

        self._update_open_card_btn()

    def _open_selected_stock_card(self):
        sel = self.tree.selection()
        if not sel:
            messagebox.showwarning("Pilih Produk", "Silakan pilih salah satu produk dari tabel terlebih dahulu.", parent=self)
            return

        try:
            p_id = int(sel[0])
        except (ValueError, TypeError):
            p_id = sel[0]

        matched_item = next((r for r in self.filtered_data if str(r.get("product_id")) == str(p_id)), None)
        p_name = matched_item.get("product_name") if matched_item else None
        p_barcode = matched_item.get("product_barcode") if matched_item else None
        p_unit = matched_item.get("unit") if matched_item else None

        if hasattr(self, "overview") and self.overview and hasattr(self.overview, "switch_to_stock_card"):
            self.overview.switch_to_stock_card(p_id, barcode=p_barcode, name=p_name, unit=p_unit)
            return

        if hasattr(self.main_app, "_open_stock_card_dialog"):
            self.main_app._open_stock_card_dialog(product_id=p_id)
        elif hasattr(self.main_app, "switch_to_tab"):
            self.main_app.switch_to_tab("report_stock_card")

    def _export_excel(self):
        if not self.filtered_data:
            messagebox.showinfo("Export", "Tidak ada data rekap mutasi untuk diekspor!", parent=self)
            return

        if not HAS_OPENPYXL:
            messagebox.showwarning("Info", "Library openpyxl tidak tersedia, beralih ke CSV.", parent=self)
            self._export_csv()
            return

        filename = filedialog.asksaveasfilename(
            parent=self,
            title="Simpan Laporan Rekapitulasi Mutasi",
            defaultextension=".xlsx",
            filetypes=[("Excel Workbook", "*.xlsx")],
            initialfile=f"Rekap_Mutasi_Stok_{get_now_wib().strftime('%Y%m%d_%H%M%S')}.xlsx"
        )
        if not filename:
            return

        filtered_data = list(self.filtered_data)
        show_rp = bool(getattr(self, "show_rp_var", None) and self.show_rp_var.get())
        print_time_str = get_now_wib().strftime('%d/%m/%Y %H:%M:%S')

        def _bg_task():
            wb = openpyxl.Workbook()
            ws = wb.active
            ws.title = "Rekap Mutasi Stok"

            title_font = Font(name="Segoe UI", size=14, bold=True, color="004D40")
            header_font = Font(name="Segoe UI", size=10, bold=True, color="FFFFFF")
            header_fill = PatternFill(start_color="0F766E", end_color="0F766E", fill_type="solid")
            thin_border = Border(
                left=Side(style='thin', color='CCCCCC'), right=Side(style='thin', color='CCCCCC'),
                top=Side(style='thin', color='CCCCCC'), bottom=Side(style='thin', color='CCCCCC')
            )

            ws["A1"] = "LAPORAN REKAPITULASI MUTASI PERSEDIAAN (REKAP TRANSAKSI / LPPTK)"
            ws["A1"].font = title_font
            ws["A2"] = f"Dicetak pada: {print_time_str} | Total Item: {len(filtered_data)}" + (" | Mode: QTY & Nilai Nominal (Rp)" if show_rp else " | Mode: QTY")
            ws["A2"].font = Font(name="Segoe UI", size=9, italic=True)

            if show_rp:
                headers = [
                    "No", "Barcode", "Nama Produk", "HPP (Rp)",
                    "Awal (Qty)", "Awal (Rp)",
                    "Beli (Qty)", "Beli (Rp)",
                    "Ret.Jual (Qty)", "Ret.Jual (Rp)",
                    "Opn(+) (Qty)", "Opn(+) (Rp)",
                    "Tot.In (Qty)", "Tot.In (Rp)",
                    "Jual (Qty)", "Jual (Rp)",
                    "Ret.Beli (Qty)", "Ret.Beli (Rp)",
                    "Rusak (Qty)", "Rusak (Rp)",
                    "Opn(-) (Qty)", "Opn(-) (Rp)",
                    "Tot.Out (Qty)", "Tot.Out (Rp)",
                    "Akhir (Qty)", "Akhir (Rp)", "Satuan"
                ]
            else:
                headers = [
                    "No", "Barcode", "Nama Produk", "Saldo Awal", "Beli (+)", "Ret.Jual (+)", "Opn (+)",
                    "Tot.In", "Jual (-)", "Ret.Beli (-)", "Rusak (-)", "Opn (-)", "Tot.Out", "Saldo Akhir", "Satuan", "Nilai Aset (Rp)"
                ]
            ws.append([])
            ws.append(headers)

            for col_num in range(1, len(headers) + 1):
                cell = ws.cell(row=4, column=col_num)
                cell.font = header_font
                cell.fill = header_fill
                cell.alignment = Alignment(horizontal="center", vertical="center")

            for idx, r in enumerate(filtered_data, start=1):
                op = r.get("opening_qty", 0)
                p_q = r.get("purchase_qty", 0)
                s_ret = r.get("sales_return_qty", 0)
                op_surp = r.get("opname_surplus_qty", 0)
                t_in = r.get("total_in_qty", p_q + s_ret + op_surp)
                s_q = r.get("sales_qty", 0)
                p_ret = r.get("purchase_return_qty", 0)
                dmg = r.get("damage_loss_qty", 0)
                op_def = r.get("opname_deficit_qty", 0)
                t_out = r.get("total_out_qty", s_q + p_ret + dmg + op_def)
                cl = r.get("closing_qty", 0)
                c_val = r.get("total_cost_value", 0.0)

                if show_rp:
                    bp = float(r.get("buy_price") or 0.0)
                    if bp == 0.0 and cl > 0 and c_val > 0:
                        bp = c_val / cl
                    cl_rp = c_val if c_val > 0 else (cl * bp)
                    ws.append([
                        idx,
                        r.get("product_barcode", "-"),
                        r.get("product_name", "-"),
                        bp,
                        op, round(op * bp, 2),
                        p_q, round(p_q * bp, 2),
                        s_ret, round(s_ret * bp, 2),
                        op_surp, round(op_surp * bp, 2),
                        t_in, round(t_in * bp, 2),
                        s_q, round(s_q * bp, 2),
                        p_ret, round(p_ret * bp, 2),
                        dmg, round(dmg * bp, 2),
                        op_def, round(op_def * bp, 2),
                        t_out, round(t_out * bp, 2),
                        cl, round(cl_rp, 2),
                        r.get("unit", "PCS")
                    ])
                else:
                    ws.append([
                        idx,
                        r.get("product_barcode", "-"),
                        r.get("product_name", "-"),
                        op, p_q, s_ret, op_surp, t_in,
                        s_q, p_ret, dmg, op_def, t_out,
                        cl, r.get("unit", "PCS"), c_val
                    ])

                for col_num in range(1, len(headers) + 1):
                    c = ws.cell(row=4 + idx, column=col_num)
                    c.border = thin_border
                    if show_rp:
                        if col_num in (1, 2, len(headers)):
                            c.alignment = Alignment(horizontal="center")
                        elif col_num == 3:
                            c.alignment = Alignment(horizontal="left")
                        else:
                            c.alignment = Alignment(horizontal="right")
                    else:
                        if col_num in range(4, 15):
                            c.alignment = Alignment(horizontal="center")
                        elif col_num == 16:
                            c.alignment = Alignment(horizontal="right")

            for col in ws.columns:
                max_len = max(len(str(cell.value or '')) for cell in col)
                col_letter = get_column_letter(col[0].column)
                ws.column_dimensions[col_letter].width = max(max_len + 3, 10)

            wb.save(filename)
            return filename

        def _on_done(res):
            if res:
                messagebox.showinfo("Export Sukses", f"Laporan Rekap Mutasi disimpan ke:\n{res}", parent=self)

        def _on_error(err):
            messagebox.showerror("Export Gagal", f"Gagal mengekspor Excel:\n{format_export_error(err, filename)}", parent=self)

        run_in_background(_bg_task, on_done=_on_done, on_error=_on_error, root=self)

    def _export_csv(self):
        if not self.filtered_data:
            messagebox.showinfo("Export", "Tidak ada data rekap mutasi untuk diekspor!", parent=self)
            return

        filename = filedialog.asksaveasfilename(
            parent=self,
            title="Simpan Laporan Rekapitulasi Mutasi (CSV)",
            defaultextension=".csv",
            filetypes=[("CSV Files", "*.csv")],
            initialfile=f"Rekap_Mutasi_Stok_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
        )
        if not filename:
            return

        show_rp = bool(getattr(self, "show_rp_var", None) and self.show_rp_var.get())
        try:
            with open(filename, "w", newline="", encoding="utf-8-sig") as f:
                writer = csv.writer(f)
                if show_rp:
                    writer.writerow([
                        "No", "Barcode", "Nama Produk", "HPP (Rp)",
                        "Awal (Qty)", "Awal (Rp)",
                        "Beli (Qty)", "Beli (Rp)",
                        "Ret.Jual (Qty)", "Ret.Jual (Rp)",
                        "Opn(+) (Qty)", "Opn(+) (Rp)",
                        "Tot.In (Qty)", "Tot.In (Rp)",
                        "Jual (Qty)", "Jual (Rp)",
                        "Ret.Beli (Qty)", "Ret.Beli (Rp)",
                        "Rusak (Qty)", "Rusak (Rp)",
                        "Opn(-) (Qty)", "Opn(-) (Rp)",
                        "Tot.Out (Qty)", "Tot.Out (Rp)",
                        "Akhir (Qty)", "Akhir (Rp)", "Satuan"
                    ])
                    for idx, r in enumerate(self.filtered_data, start=1):
                        op = r.get("opening_qty", 0)
                        p_q = r.get("purchase_qty", 0)
                        s_ret = r.get("sales_return_qty", 0)
                        op_surp = r.get("opname_surplus_qty", 0)
                        t_in = r.get("total_in_qty", p_q + s_ret + op_surp)
                        s_q = r.get("sales_qty", 0)
                        p_ret = r.get("purchase_return_qty", 0)
                        dmg = r.get("damage_loss_qty", 0)
                        op_def = r.get("opname_deficit_qty", 0)
                        t_out = r.get("total_out_qty", s_q + p_ret + dmg + op_def)
                        cl = r.get("closing_qty", 0)
                        c_val = r.get("total_cost_value", 0.0)
                        bp = float(r.get("buy_price") or 0.0)
                        if bp == 0.0 and cl > 0 and c_val > 0:
                            bp = c_val / cl
                        cl_rp = c_val if c_val > 0 else (cl * bp)

                        writer.writerow([
                            idx, r.get("product_barcode", "-"), r.get("product_name", "-"), bp,
                            op, round(op * bp, 2),
                            p_q, round(p_q * bp, 2),
                            s_ret, round(s_ret * bp, 2),
                            op_surp, round(op_surp * bp, 2),
                            t_in, round(t_in * bp, 2),
                            s_q, round(s_q * bp, 2),
                            p_ret, round(p_ret * bp, 2),
                            dmg, round(dmg * bp, 2),
                            op_def, round(op_def * bp, 2),
                            t_out, round(t_out * bp, 2),
                            cl, round(cl_rp, 2), r.get("unit", "PCS")
                        ])
                else:
                    writer.writerow([
                        "No", "Barcode", "Nama Produk", "Saldo Awal", "Beli (+)", "Ret.Jual (+)", "Opn (+)",
                        "Tot.In", "Jual (-)", "Ret.Beli (-)", "Rusak (-)", "Opn (-)", "Tot.Out", "Saldo Akhir", "Satuan", "Nilai Aset (Rp)"
                    ])
                    for idx, r in enumerate(self.filtered_data, start=1):
                        op = r.get("opening_qty", 0)
                        p_q = r.get("purchase_qty", 0)
                        s_ret = r.get("sales_return_qty", 0)
                        op_surp = r.get("opname_surplus_qty", 0)
                        t_in = r.get("total_in_qty", p_q + s_ret + op_surp)
                        s_q = r.get("sales_qty", 0)
                        p_ret = r.get("purchase_return_qty", 0)
                        dmg = r.get("damage_loss_qty", 0)
                        op_def = r.get("opname_deficit_qty", 0)
                        t_out = r.get("total_out_qty", s_q + p_ret + dmg + op_def)
                        cl = r.get("closing_qty", 0)
                        c_val = r.get("total_cost_value", 0.0)

                        writer.writerow([
                            idx, r.get("product_barcode", "-"), r.get("product_name", "-"),
                            op, p_q, s_ret, op_surp, t_in, s_q, p_ret, dmg, op_def, t_out, cl, r.get("unit", "PCS"), c_val
                        ])
            messagebox.showinfo("Export Sukses", f"File CSV disimpan ke:\n{filename}", parent=self)
        except Exception as e:
            messagebox.showerror("Export Gagal", f"Gagal mengekspor CSV:\n{format_export_error(e, filename)}", parent=self)
