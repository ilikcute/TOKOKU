import tkinter as tk
from tkinter import ttk, messagebox, filedialog
import customtkinter as ctk

from desktop.export_helper import export_records_to_csv

from desktop.locale_id import get_today_wib, format_date_id
from desktop.styles import (
    BG_ERROR_CONTAINER,
    BG_INPUT_FIELD,
    BG_MAIN,
    BG_SURFACE_CARD,
    BG_WARNING_CONTAINER,
    BORDER_DEFAULT,
    COLOR_BLUE,
    COLOR_DANGER,
    COLOR_PRIMARY,
    COLOR_WARNING,
    FONT_CAPTION,
    FONT_NAME,
    FONT_SECTION,
    FONT_SIZE_BODY,
    INPUT_HEIGHT_MD,
    TEXT_ERROR,
    TEXT_MUTED,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
    TEXT_WARNING,
    font_px,
    format_rupiah,
    get_zebra_tag,
    scale_dpi,
    setup_treeview_zebra_striping,
)
from desktop.spacing import (
    SP_0,
    SP_8,
    SP_12,
    SP_16,
    SP_4,
)
from desktop.api_client import api_client, run_in_background
from desktop.config import client_config
from desktop.views.datepicker_modal import DatePickerModal
from desktop.views.button_helper import (
    create_btn_primary, create_btn_secondary, create_btn_outline, create_btn_datepicker
)
from desktop.views.pagination_helper import TablePaginator
from desktop.styles import FONT_LABEL, FONT_MICRO
from desktop.design_system import (
    create_date_range_input,
    ds_filter_button,
    ds_filter_combobox,
    ds_filter_label,
    ds_search_entry,
    make_toolbar_button,
)


class ReportCashierAuditView(tk.Frame):
    """
    🔍 View Laporan Audit Kinerja Kasir & Deteksi Anomali Transaksi (Loss Prevention).
    Memantau kepatuhan fisik kasir:
    - Selisih kas laci saat tutup shift (Shortage / Overage)
    - Frekuensi & nominal pembatalan transaksi (Void)
    - Klasifikasi tingkat risiko kasir (TINGGI, SEDANG, NORMAL)
    """
    def __init__(self, parent, main_app):
        super().__init__(parent, bg=BG_MAIN)
        self.main_app = main_app

        self.raw_items = []
        self.filtered_items = []
        self.summary_data = {}
        self.is_loading = False

        self._build_ui()
        self._init_defaults()
        self.load_data()

    def _build_ui(self):
        container = tk.Frame(self, bg=BG_MAIN, padx=SP_16, pady=SP_12)
        container.pack(fill="both", expand=True)

        # 1. Filter Bar & Action Card (Unified Single Card)
        filt_card = ctk.CTkFrame(container, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        filt_card.pack(fill="x", pady=(SP_0, SP_8))

        filt_inner = tk.Frame(filt_card, bg=BG_SURFACE_CARD, padx=SP_16, pady=SP_8)
        filt_inner.pack(fill="x")

        # Row 1: Filter Periode & Aksi (+ Ekspor rata kanan)
        tb_r2 = tk.Frame(filt_inner, bg=BG_SURFACE_CARD)
        tb_r2.pack(fill="x", pady=(0, scale_dpi(SP_8)))

        tk.Label(
            tb_r2, text="Periode:", font=font_px(FONT_SIZE_BODY, "bold"),
            fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD,
        ).pack(side="left", padx=(SP_0, scale_dpi(SP_8)))

        self.date_range_bar, self.ent_start_date, self.ent_end_date = create_date_range_input(
            tb_r2,
            bg=BG_SURFACE_CARD,
        )
        self.date_range_bar.pack(side="left")
        self.btn_cal_start = self.date_range_bar.btn_start
        self.btn_cal_end = self.date_range_bar.btn_end

        act_box = tk.Frame(tb_r2, bg=BG_SURFACE_CARD)
        act_box.pack(side="left", padx=(scale_dpi(SP_16), 0))
        make_toolbar_button(
            act_box, create_btn_primary, text="Terapkan Filter", command=self.load_data,
            bg=BG_SURFACE_CARD, height=INPUT_HEIGHT_MD, padx=SP_16, gap=0, size="md",
        )

        self.btn_export_csv = create_btn_outline(
            tb_r2, text="Ekspor CSV", size="sm", command=self._export_csv
        )
        self.btn_export_csv.pack(side="right")

        # Row 3: Search box
        tb_r3 = tk.Frame(filt_inner, bg=BG_SURFACE_CARD)
        tb_r3.pack(fill="x")

        ds_filter_label(tb_r3, text="Cari Kasir:").pack(side="left", padx=(SP_0, SP_4))
        self.ent_search = ds_search_entry(
            tb_r3, width=220, placeholder_text="Username / Nama...",
            command=self._apply_client_filter
        )
        self.ent_search.pack(side="left", padx=(SP_0, SP_4))

        # 3. KPI Summary Row Card
        kpi_card = ctk.CTkFrame(container, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        kpi_card.pack(fill="x", pady=(SP_0, SP_8))

        kpi_inner = tk.Frame(kpi_card, bg=BG_SURFACE_CARD, padx=SP_16, pady=SP_8)
        kpi_inner.pack(fill="x")
        kpi_inner.grid_columnconfigure((0, 1, 2, 3, 4, 5), weight=1)

        self.lbl_kpi_cashiers = self._build_kpi_cell(kpi_inner, 0, "KASIR DIAUDIT", "0 Kasir (0 Shift)", COLOR_BLUE)
        self.lbl_kpi_shortage = self._build_kpi_cell(kpi_inner, 1, "TOTAL SELISIH KURANG", "Rp 0", COLOR_DANGER)
        self.lbl_kpi_overage = self._build_kpi_cell(kpi_inner, 2, "TOTAL SELISIH LEBIH", "Rp 0", COLOR_WARNING)
        self.lbl_kpi_void = self._build_kpi_cell(kpi_inner, 3, "TOTAL TRANSAKSI VOID", "0 Trx (Rp 0)", COLOR_PRIMARY)
        self.lbl_kpi_tax = self._build_kpi_cell(kpi_inner, 4, "TOTAL PPN DIPUNGUT", "Rp 0", COLOR_BLUE)
        self.lbl_kpi_risk = self._build_kpi_cell(kpi_inner, 5, "KASIR RISIKO TINGGI", "0 Kasir", COLOR_DANGER)

        # 4. Table Card
        tbl_card = ctk.CTkFrame(container, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        tbl_card.pack(fill="both", expand=True)

        tbl_inner = tk.Frame(tbl_card, bg=BG_SURFACE_CARD, padx=SP_12, pady=SP_8)
        tbl_inner.pack(fill="both", expand=True)

        cols = (
            "no", "username", "full_name", "shifts", "trxs", "sales", "tax",
            "shortage", "overage", "net_diff", "void_qty", "void_amt", "void_pct",
            "cart_void_qty", "cart_void_amt", "risk"
        )
        self.tree = ttk.Treeview(tbl_inner, columns=cols, show="headings", height=15, selectmode="browse")

        headers = [
            ("no", "#", 35, "center"),
            ("username", "Username", 90, "center"),
            ("full_name", "Nama Lengkap", 130, "w"),
            ("shifts", "Shift", 55, "center"),
            ("trxs", "Total Trx", 65, "e"),
            ("sales", "Total Omset", 110, "e"),
            ("tax", "PPN Dipungut", 95, "e"),
            ("shortage", "Selisih Kurang", 100, "e"),
            ("overage", "Selisih Lebih", 100, "e"),
            ("net_diff", "Net Selisih", 100, "e"),
            ("void_qty", "Void Qty", 60, "e"),
            ("void_amt", "Nominal Void", 95, "e"),
            ("void_pct", "Void %", 65, "center"),
            ("cart_void_qty", "Batal Item", 75, "e"),
            ("cart_void_amt", "Nominal Batal", 105, "e"),
            ("risk", "Tingkat Risiko", 95, "center")
        ]

        for col_id, col_text, col_width, col_align in headers:
            self.tree.heading(col_id, text=col_text, command=lambda c=col_id: self._sort_column(c))
            self.tree.column(col_id, width=col_width, anchor=col_align, stretch=False)

        self.tree.column("full_name", stretch=True)

        scroll_y = ttk.Scrollbar(tbl_inner, orient="vertical", command=self.tree.yview)
        scroll_x = ttk.Scrollbar(tbl_inner, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=scroll_y.set, xscrollcommand=scroll_x.set)

        self.tree.grid(row=0, column=0, sticky="nsew")
        scroll_y.grid(row=0, column=1, sticky="ns")
        scroll_x.grid(row=1, column=0, sticky="ew")

        tbl_inner.grid_rowconfigure(0, weight=1)
        tbl_inner.grid_columnconfigure(0, weight=1)

        setup_treeview_zebra_striping(self.tree)
        self.tree.tag_configure("tag_high_risk", background=BG_ERROR_CONTAINER, foreground=TEXT_ERROR)
        self.tree.tag_configure("tag_med_risk", background=BG_WARNING_CONTAINER, foreground=TEXT_WARNING)
        self.tree.bind("<Double-1>", self._on_row_double_click)

        # Paginator
        self.paginator = TablePaginator(tbl_card, on_page_changed_callback=self._render_current_page, page_size=25)
        self.paginator.frame.pack(fill="x", padx=SP_12, pady=(0, SP_8))

    def _build_kpi_cell(self, parent, col, title, initial_val, color):
        frame = tk.Frame(parent, bg=BG_SURFACE_CARD)
        frame.grid(row=0, column=col, sticky="nsew", padx=SP_4)

        tk.Label(
            frame, text=title, font=FONT_LABEL, fg=TEXT_MUTED, bg=BG_SURFACE_CARD
        ).pack(anchor="center")

        lbl = tk.Label(
            frame, text=initial_val, font=FONT_LABEL, fg=color, bg=BG_SURFACE_CARD
        )
        lbl.pack(anchor="center", pady=(0, 0))
        return lbl

    def _init_defaults(self):
        today = get_today_wib()
        first_day = today.replace(day=1)
        self.ent_start_date.insert(0, first_day.strftime("%Y-%m-%d"))
        self.ent_end_date.insert(0, today.strftime("%Y-%m-%d"))

    def _open_datepicker(self, target_entry):
        current_val = target_entry.get().strip()
        DatePickerModal(
            self,
            initial_date=current_val or None,
            on_select=lambda d: self._set_date(target_entry, d)
        )

    def _set_date(self, entry, date_str):
        entry.delete(0, "end")
        entry.insert(0, date_str)

    def load_data(self):
        if self.is_loading:
            return
        self.is_loading = True

        start_date = self.ent_start_date.get().strip() or None
        end_date = self.ent_end_date.get().strip() or None
        store_id = client_config.get("store_id", 1)

        def do_fetch():
            return api_client.get_cashier_audit(
                store_id=store_id,
                start_date=start_date,
                end_date=end_date
            )

        def on_success(res):
            if not self.winfo_exists():
                return
            self.is_loading = False
            if not res or not isinstance(res, dict):
                self._update_kpis({})
                self.raw_items = []
                self.filtered_items = []
                self.paginator.update_pagination(0)
                return

            self.summary_data = res.get("summary", {})
            self._update_kpis(self.summary_data)

            self.raw_items = res.get("items", [])
            self._apply_client_filter()

        def on_error(err):
            if not self.winfo_exists():
                return
            self.is_loading = False
            messagebox.showerror("Error", f"Gagal memuat data audit kasir: {err}", parent=self)

        run_in_background(do_fetch, on_success, on_error, root=self, channel="report_cashier_audit_view:bg_1")

    def _update_kpis(self, summary):
        total_cashiers = summary.get("total_cashiers_audited", 0)
        total_shifts = summary.get("total_shifts", 0)
        total_shortage = summary.get("total_shortage", 0.0)
        total_overage = summary.get("total_overage", 0.0)
        total_void_amt = summary.get("total_void_amount", 0.0)
        total_void_cnt = summary.get("total_void_count", 0)
        total_tax = summary.get("total_tax_collected", 0.0)
        high_risk = summary.get("high_risk_cashiers", 0)

        self.lbl_kpi_cashiers.configure(text=f"{total_cashiers} Kasir ({total_shifts} Shift)")
        self.lbl_kpi_shortage.configure(text=format_rupiah(total_shortage))
        self.lbl_kpi_overage.configure(text=format_rupiah(total_overage))
        self.lbl_kpi_void.configure(text=f"{total_void_cnt} Trx ({format_rupiah(total_void_amt)})")
        self.lbl_kpi_tax.configure(text=format_rupiah(total_tax))
        self.lbl_kpi_risk.configure(text=f"{high_risk} Kasir Perlu Investigasi" if high_risk > 0 else "0 Kasir (Aman)")

    def _apply_client_filter(self):
        query = self.ent_search.get().strip().lower()
        if not query:
            self.filtered_items = list(self.raw_items)
        else:
            self.filtered_items = [
                i for i in self.raw_items
                if query in str(i.get("username", "")).lower()
                or query in str(i.get("full_name", "")).lower()
            ]

        self.paginator.current_page = 1
        self._render_current_page()

    def _render_current_page(self):
        for item in self.tree.get_children():
            self.tree.delete(item)

        page_records, start_idx = self.paginator.get_slice(self.filtered_items)

        for idx, row in enumerate(page_records, start=start_idx + 1):
            shortage = row.get("shortage", 0.0)
            overage = row.get("overage", 0.0)
            net_diff = row.get("net_difference", 0.0)
            risk = row.get("risk_level", "NORMAL")

            tag = get_zebra_tag(idx)
            if risk == "TINGGI":
                tag = "tag_high_risk"
            elif risk == "SEDANG":
                tag = "tag_med_risk"

            self.tree.insert("", "end", values=(
                idx,
                row.get("username", "-"),
                row.get("full_name", "-"),
                row.get("shifts_count", 0),
                f"{row.get('total_transactions', 0):,}",
                format_rupiah(row.get("total_sales", 0.0)),
                format_rupiah(row.get("total_tax", 0.0)),
                format_rupiah(shortage) if shortage > 0 else "-",
                format_rupiah(overage) if overage > 0 else "-",
                format_rupiah(net_diff),
                row.get("void_count", 0),
                format_rupiah(row.get("void_amount", 0.0)),
                f"{row.get('void_rate_pct', 0.0):.1f}%",
                row.get("cart_void_count", 0),
                format_rupiah(row.get("cart_void_amount", 0.0)),
                f"[!] {risk}" if risk == "TINGGI" else (f"[!] {risk}" if risk == "SEDANG" else "Normal")
            ), tags=(tag,))

    def _on_row_double_click(self, _event=None):
        sel = self.tree.selection()
        if not sel:
            return
        vals = self.tree.item(sel[0]).get("values") or []
        if len(vals) < 2:
            return
        username = str(vals[1] or "").strip()
        if not username or username == "-":
            return
        if self.main_app and hasattr(self.main_app, "_open_report_cart_void"):
            self.main_app._open_report_cart_void(
                initial_cashier=username,
                initial_start=self.ent_start_date.get().strip() or None,
                initial_end=self.ent_end_date.get().strip() or None,
            )

    def _sort_column(self, col_id):
        pass

    def _export_csv(self):
        if not self.filtered_items:
            messagebox.showwarning("Peringatan", "Tidak ada data untuk diekspor.", parent=self)
            return

        filename = filedialog.asksaveasfilename(
            parent=self,
            title="Simpan Laporan Audit Kinerja Kasir",
            defaultextension=".csv",
            filetypes=[("CSV files", "*.csv")]
        )
        if not filename:
            return

        headers = [
            "No", "Username", "Nama Lengkap", "Total Shift", "Total Transaksi",
            "Total Omset Penjualan", "Total PPN Dipungut", "Selisih Kurang (Shortage)", "Selisih Lebih (Overage)",
            "Net Selisih Kas", "Jumlah Void", "Total Nominal Void", "Rasio Void (%)",
            "Jumlah Batal Item/Keranjang", "Nominal Batal Item/Keranjang", "Tingkat Risiko"
        ]
        rows = [
            [
                idx,
                r.get("username", ""),
                r.get("full_name", ""),
                r.get("shifts_count", 0),
                r.get("total_transactions", 0),
                r.get("total_sales", 0.0),
                r.get("total_tax", 0.0),
                r.get("shortage", 0.0),
                r.get("overage", 0.0),
                r.get("net_difference", 0.0),
                r.get("void_count", 0),
                r.get("void_amount", 0.0),
                f"{r.get('void_rate_pct', 0.0):.2f}%",
                r.get("cart_void_count", 0),
                r.get("cart_void_amount", 0.0),
                r.get("risk_level", "NORMAL")
            ]
            for idx, r in enumerate(self.filtered_items, start=1)
        ]

        from desktop.api_client import run_in_background

        def _write():
            export_records_to_csv(filename, headers, rows)
            return filename

        def _done(path, exc):
            if not self.winfo_exists():
                return
            if exc:
                messagebox.showerror("Error", f"Gagal mengekspor CSV: {exc}", parent=self)
                return
            messagebox.showinfo("Sukses", f"Data audit kasir berhasil diekspor ke:\n{path}", parent=self)

        run_in_background(_write, on_complete=_done, root=self, channel="report_cashier_audit_view:bg_2")
