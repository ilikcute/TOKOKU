import tkinter as tk
from tkinter import ttk, messagebox
import customtkinter as ctk

from desktop.styles import (
    BG_MAIN,
    BG_SURFACE_CARD,
    BORDER_DEFAULT,
    COLOR_AMBER,
    COLOR_BLUE,
    COLOR_CYAN,
    COLOR_PRIMARY,
    COLOR_PURPLE,
    FONT_NAME,
    TEXT_MUTED,
    TEXT_ON_DARK,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
    format_rupiah,
    get_zebra_tag,
    setup_treeview_zebra_striping,
)
from desktop.spacing import (
    SP_0,
    SP_10,
    SP_12,
    SP_16,
    SP_4,
    SP_6,
    SP_8,
)
from desktop.api_client import api_client, run_in_background
from desktop.config import client_config
from desktop.views.receipt_dialog import (
    ReceiptDialog, format_x_report_text, format_z_report_text, format_eom_report_text
)
from desktop.views.button_helper import (
    UIButton, create_btn_primary, create_btn_success, create_btn_danger,
    create_btn_secondary, create_btn_warning, create_btn_outline
)
from desktop.views.pagination_helper import TablePaginator
from desktop.design_system import (
    ds_filter_button,
    ds_filter_combobox,
    ds_filter_label,
    ds_search_entry,
)


class ClosingArchiveView(tk.Frame):
    """
    Halaman Khusus Arsip Laporan & Riwayat Penutupan Periode
    Menyimpan dan mencetak ulang laporan resmi:
    1. Z-Report Penutupan Harian
    2. X-Report Sesi Shift Kasir
    3. EOM Report Tutup Buku Bulanan
    """
    def __init__(self, parent, main_app):
        super().__init__(parent, bg=BG_MAIN)
        self.main_app = main_app
        
        self.daily_history = []
        self.shift_history = []
        self.monthly_history = []
        self.arch_mode = "SHIFT"  # "SHIFT", "DAILY", "MONTHLY"

        self._build_ui()

    def _build_ui(self):
        container = tk.Frame(self, bg=BG_MAIN, padx=SP_16, pady=SP_12)
        container.pack(fill="both", expand=True)

        # 1. Header Card
        header_card = ctk.CTkFrame(container, fg_color=BG_SURFACE_CARD, corner_radius=10, border_width=1, border_color=BORDER_DEFAULT)
        header_card.pack(fill="x", pady=(SP_0, SP_10))

        head_inner = tk.Frame(header_card, bg=BG_SURFACE_CARD, padx=SP_16, pady=SP_10)
        head_inner.pack(fill="x")

        lbl_badge = tk.Label(
            head_inner, text="", font=(FONT_NAME, 16),
            bg=COLOR_PRIMARY, fg=TEXT_ON_DARK, width=2, height=1, relief="solid", bd=1
        )
        lbl_badge.pack(side="left", padx=(SP_0, SP_12))

        t_box = tk.Frame(head_inner, bg=BG_SURFACE_CARD)
        t_box.pack(side="left", fill="y")

        tk.Label(
            t_box, text="ARSIP LAPORAN & RIWAYAT PENUTUPAN PERIODE",
            font=(FONT_NAME, 12, "bold"), fg=COLOR_CYAN, bg=BG_SURFACE_CARD
        ).pack(anchor="w")

        tk.Label(
            t_box, text="Pusat arsip dan cetak ulang dokumen resmi: Z-Report Harian, X-Report Shift Kasir, dan EOM Report Bulanan",
            font=(FONT_NAME, 9), fg=TEXT_MUTED, bg=BG_SURFACE_CARD
        ).pack(anchor="w")

        # 2. Filter & Selection Toolbar Card
        filter_card = ctk.CTkFrame(container, fg_color=BG_SURFACE_CARD, corner_radius=10, border_width=1, border_color=BORDER_DEFAULT)
        filter_card.pack(fill="x", pady=(SP_0, SP_10))

        f_inner = tk.Frame(filter_card, bg=BG_SURFACE_CARD, padx=SP_16, pady=SP_10)
        f_inner.pack(fill="x")

        tk.Label(f_inner, text="Kategori Arsip:", font=(FONT_NAME, 10, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left", padx=(SP_0, SP_10))

        self.arch_mode_var = tk.StringVar(value="SHIFT")
        
        rb_shift = tk.Radiobutton(
            f_inner, text="X-Report Shift", variable=self.arch_mode_var, value="SHIFT",
            font=(FONT_NAME, 9, "bold"), bg=BG_SURFACE_CARD, fg=COLOR_AMBER, activebackground=BG_SURFACE_CARD, command=self._on_mode_changed
        )
        rb_shift.pack(side="left", padx=(SP_0, SP_8))

        rb_daily = tk.Radiobutton(
            f_inner, text="Z-Report Harian", variable=self.arch_mode_var, value="DAILY",
            font=(FONT_NAME, 9, "bold"), bg=BG_SURFACE_CARD, fg=COLOR_BLUE, activebackground=BG_SURFACE_CARD, command=self._on_mode_changed
        )
        rb_daily.pack(side="left", padx=(SP_0, SP_8))

        rb_monthly = tk.Radiobutton(
            f_inner, text="EOM Report Bulanan", variable=self.arch_mode_var, value="MONTHLY",
            font=(FONT_NAME, 9, "bold"), bg=BG_SURFACE_CARD, fg=COLOR_PURPLE, activebackground=BG_SURFACE_CARD, command=self._on_mode_changed
        )
        rb_monthly.pack(side="left", padx=(SP_0, SP_16))

        ds_filter_label(f_inner, text="Cari:").pack(side="left", padx=(SP_0, SP_4))
        self.ent_search = ds_search_entry(
            f_inner, placeholder_text="No. Closing / Tanggal / Kasir...", width=200,
            command=self._on_search_changed
        )
        self.ent_search.pack(side="left", padx=(SP_0, SP_8))

        self.btn_view_report = create_btn_primary(
            f_inner, text="Cetak Ulang Laporan Resmi", command=self._view_selected_report
        )
        self.btn_view_report.pack(side="right", padx=(SP_4, SP_0))

        self.btn_refresh = create_btn_secondary(
            f_inner, text="Segarkan Data", command=self.load_data
        )
        self.btn_refresh.pack(side="right")

        self.lbl_loading = tk.Label(f_inner, text="", font=(FONT_NAME, 9, "italic"), fg=COLOR_AMBER, bg=BG_SURFACE_CARD)
        self.lbl_loading.pack(side="right", padx=(SP_0, SP_10))

        # 3. Main Archive Table Card
        table_card = ctk.CTkFrame(container, fg_color=BG_SURFACE_CARD, corner_radius=10, border_width=1, border_color=BORDER_DEFAULT)
        table_card.pack(fill="both", expand=True)

        self.paginator = TablePaginator(table_card, self._render_table, page_size=25, bg=BG_SURFACE_CARD, fg=TEXT_PRIMARY)
        self.paginator.pack(fill="x", side="bottom", padx=SP_16, pady=(SP_0, SP_6))

        table_box = tk.Frame(table_card, bg=BG_SURFACE_CARD)
        table_box.pack(fill="both", expand=True, padx=SP_16, pady=(SP_12, SP_4))

        self.cols_shift = ("no", "shift_no", "register", "cashier", "start_time", "end_time", "grand_total", "discrepancy", "status")
        self.tree = ttk.Treeview(table_box, columns=self.cols_shift, show="headings", selectmode="browse", height=15)

        self._configure_tree_headings_shift()

        scroll_y = ttk.Scrollbar(table_box, orient="vertical", command=self.tree.yview)
        scroll_x = ttk.Scrollbar(table_box, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=scroll_y.set, xscrollcommand=scroll_x.set)
        setup_treeview_zebra_striping(self.tree)

        self.tree.pack(side="left", fill="both", expand=True)
        scroll_y.pack(side="right", fill="y")
        scroll_x.pack(side="bottom", fill="x")

        self.tree.bind("<Double-1>", lambda e: self._view_selected_report())

    def _configure_tree_headings_daily(self):
        cols = ("no", "closing_no", "date", "shifts", "trxs", "grand_total", "discrepancy", "closed_by", "status")
        self.tree.configure(columns=cols)
        self.tree.heading("no", text="No.")
        self.tree.heading("closing_no", text="No. Closing Z-Report")
        self.tree.heading("date", text="Tanggal Closing")
        self.tree.heading("shifts", text="Shift")
        self.tree.heading("trxs", text="Total Trx")
        self.tree.heading("grand_total", text="Grand Total Omset")
        self.tree.heading("discrepancy", text="Selisih Kas Fisik")
        self.tree.heading("closed_by", text="Diproses Oleh")
        self.tree.heading("status", text="Status")

        self.tree.column("no", width=38, anchor="center")
        self.tree.column("closing_no", width=170, anchor="w")
        self.tree.column("date", width=100, anchor="center")
        self.tree.column("shifts", width=75, anchor="center")
        self.tree.column("trxs", width=95, anchor="center")
        self.tree.column("grand_total", width=140, anchor="e")
        self.tree.column("discrepancy", width=120, anchor="e")
        self.tree.column("closed_by", width=130, anchor="w")
        self.tree.column("status", width=90, anchor="center")

    def _configure_tree_headings_shift(self):
        cols = ("no", "shift_no", "register", "cashier", "start_time", "end_time", "grand_total", "discrepancy", "status")
        self.tree.configure(columns=cols)
        self.tree.heading("no", text="No.")
        self.tree.heading("shift_no", text="No. Sesi Shift")
        self.tree.heading("register", text="Register POS")
        self.tree.heading("cashier", text="Kasir")
        self.tree.heading("start_time", text="Waktu Buka")
        self.tree.heading("end_time", text="Waktu Tutup")
        self.tree.heading("grand_total", text="Grand Total Omset")
        self.tree.heading("discrepancy", text="Selisih Kas")
        self.tree.heading("status", text="Status")

        self.tree.column("no", width=38, anchor="center")
        self.tree.column("shift_no", width=160, anchor="w")
        self.tree.column("register", width=100, anchor="center")
        self.tree.column("cashier", width=120, anchor="w")
        self.tree.column("start_time", width=140, anchor="center")
        self.tree.column("end_time", width=140, anchor="center")
        self.tree.column("grand_total", width=140, anchor="e")
        self.tree.column("discrepancy", width=110, anchor="e")
        self.tree.column("status", width=90, anchor="center")

    def _configure_tree_headings_monthly(self):
        cols = ("no", "closing_no", "period", "days", "shifts", "trxs", "grand_total", "inv_val", "closed_by", "status")
        self.tree.configure(columns=cols)
        self.tree.heading("no", text="No.")
        self.tree.heading("closing_no", text="No. Closing EOM")
        self.tree.heading("period", text="Periode Bulan")
        self.tree.heading("days", text="Hari Aktif")
        self.tree.heading("shifts", text="Total Shift")
        self.tree.heading("trxs", text="Total Trx")
        self.tree.heading("grand_total", text="Grand Omset Bulanan")
        self.tree.heading("inv_val", text="Nilai Persediaan")
        self.tree.heading("closed_by", text="Diproses Oleh")
        self.tree.heading("status", text="Status")

        self.tree.column("no", width=38, anchor="center")
        self.tree.column("closing_no", width=170, anchor="w")
        self.tree.column("period", width=100, anchor="center")
        self.tree.column("days", width=75, anchor="center")
        self.tree.column("shifts", width=75, anchor="center")
        self.tree.column("trxs", width=85, anchor="center")
        self.tree.column("grand_total", width=140, anchor="e")
        self.tree.column("inv_val", width=140, anchor="e")
        self.tree.column("closed_by", width=120, anchor="w")
        self.tree.column("status", width=90, anchor="center")

    def _on_mode_changed(self):
        for row in self.tree.get_children():
            self.tree.delete(row)
        mode = self.arch_mode_var.get()
        if mode == "DAILY":
            self._configure_tree_headings_daily()
        elif mode == "SHIFT":
            self._configure_tree_headings_shift()
        else:
            self._configure_tree_headings_monthly()
        self.paginator.current_page = 1
        if hasattr(self, "ent_search"):
            self.ent_search.delete(0, "end")
        self.load_data()

    def _on_search_changed(self):
        self.paginator.current_page = 1
        self._render_table()

    def load_data(self):
        """Memuat arsip data penutupan periode sesuai mode aktif"""
        store_id = client_config.get("store_id", 1)
        mode = self.arch_mode_var.get()

        if hasattr(self, "btn_view_report"):
            self.btn_view_report.configure(state="disabled")
        if hasattr(self, "btn_refresh"):
            self.btn_refresh.configure(state="disabled")
        if hasattr(self, "lbl_loading"):
            self.lbl_loading.configure(text="Memuat arsip...")
        if hasattr(self, "paginator"):
            self.paginator.set_loading(True)

        def _task():
            if mode == "DAILY":
                return api_client.get_eod_history(store_id=store_id, limit=365)
            elif mode == "SHIFT":
                return api_client.get_shift_history(store_id=store_id, limit=500)
            else:
                return api_client.get_monthly_closings(store_id=store_id, limit=60)

        def _on_done(res):
            if not self.winfo_exists():
                return
            if hasattr(self, "btn_view_report"):
                self.btn_view_report.configure(state="normal")
            if hasattr(self, "btn_refresh"):
                self.btn_refresh.configure(state="normal")
            if hasattr(self, "lbl_loading"):
                self.lbl_loading.configure(text="")

            if mode == "DAILY":
                self._configure_tree_headings_daily()
                self.daily_history = res or []
            elif mode == "SHIFT":
                self._configure_tree_headings_shift()
                self.shift_history = res or []
            else:
                self._configure_tree_headings_monthly()
                self.monthly_history = res or []
            self._render_table()

        def _on_err(err):
            if not self.winfo_exists():
                return
            if hasattr(self, "btn_view_report"):
                self.btn_view_report.configure(state="normal")
            if hasattr(self, "btn_refresh"):
                self.btn_refresh.configure(state="normal")
            if hasattr(self, "lbl_loading"):
                self.lbl_loading.configure(text="")
            messagebox.showerror("Error Arsip", str(err), parent=self)

        run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)

    def _render_table(self):
        for row in self.tree.get_children():
            self.tree.delete(row)

        mode = self.arch_mode_var.get()
        if mode == "DAILY":
            raw_list = self.daily_history
        elif mode == "SHIFT":
            raw_list = self.shift_history
        else:
            raw_list = self.monthly_history

        search_q = self.ent_search.get().strip().lower() if hasattr(self, "ent_search") else ""
        if search_q:
            filtered = []
            for item in raw_list:
                item_str = " ".join(str(v).lower() for v in item.values() if v is not None)
                if search_q in item_str:
                    filtered.append(item)
            data_list = filtered
        else:
            data_list = raw_list

        page_items, start_idx = self.paginator.get_slice(data_list)

        for idx, c in enumerate(page_items):
            c_no = str(c.get("closing_no", c.get("id")))
            if mode == "DAILY":
                self.tree.insert("", "end", iid=c_no, values=(
                    start_idx + idx + 1,
                    c.get("closing_no", "-"),
                    c.get("closing_date", "-"),
                    f"{c.get('total_shifts', 0)} Shift",
                    f"{c.get('total_transactions', 0)} Trx",
                    format_rupiah(c.get("grand_total_sales", 0)),
                    format_rupiah(c.get("total_discrepancy", 0)),
                    c.get("closed_by", "-"),
                    c.get("status", "CLOSED")
                ), tags=(get_zebra_tag(idx),))
            elif mode == "SHIFT":
                self.tree.insert("", "end", iid=str(c.get("id")), values=(
                    start_idx + idx + 1,
                    c.get("shift_number", "-"),
                    c.get("register_no", "-"),
                    c.get("cashier_name", "-"),
                    str(c.get("start_time", "-"))[:19],
                    str(c.get("end_time", "-"))[:19],
                    format_rupiah(c.get("grand_total_sales", 0)),
                    format_rupiah(c.get("discrepancy", 0)),
                    c.get("status", "-")
                ), tags=(get_zebra_tag(idx),))
            else:
                self.tree.insert("", "end", iid=c_no, values=(
                    start_idx + idx + 1,
                    c.get("closing_no", "-"),
                    c.get("period", "-"),
                    f"{c.get('total_days_operated', 0)} Hari",
                    f"{c.get('total_shifts', 0)} Shift",
                    f"{c.get('total_transactions', 0)} Trx",
                    format_rupiah(c.get("grand_total_sales", 0)),
                    format_rupiah(c.get("total_inventory_cost_value", 0)),
                    c.get("closed_by", "-"),
                    c.get("status", "CLOSED")
                ), tags=(get_zebra_tag(idx),))

    def _view_selected_report(self):
        selected = self.tree.selection()
        if not selected:
            messagebox.showinfo("Pilih Data", "Pilih salah satu baris laporan dari tabel yang ingin dicetak ulang!", parent=self)
            return

        selected_id = str(selected[0])
        mode = self.arch_mode_var.get()

        if mode == "SHIFT":
            if not selected_id.isdigit():
                messagebox.showwarning("Peringatan", f"ID sesi shift tidak valid: {selected_id}", parent=self)
                return

        if hasattr(self, "btn_view_report"):
            self.btn_view_report.configure(state="disabled")
        if hasattr(self, "lbl_loading"):
            self.lbl_loading.configure(text="Mengambil data...")

        def _task():
            if mode == "DAILY":
                return api_client.get_z_report(selected_id)
            elif mode == "SHIFT":
                return api_client.get_x_report(int(selected_id))
            else:
                return api_client.get_monthly_report(selected_id)

        def _on_done(res):
            if not self.winfo_exists():
                return
            if hasattr(self, "btn_view_report"):
                self.btn_view_report.configure(state="normal")
            if hasattr(self, "lbl_loading"):
                self.lbl_loading.configure(text="")
            if mode == "DAILY":
                txt = format_z_report_text(res)
                ReceiptDialog(self, f"Z-Report #{selected_id}", txt, open_drawer=False)
            elif mode == "SHIFT":
                txt = format_x_report_text(res)
                ReceiptDialog(self, f"X-Report #{res.get('shift_number', selected_id)}", txt, open_drawer=False)
            else:
                txt = format_eom_report_text(res)
                ReceiptDialog(self, f"EOM Report #{selected_id}", txt, open_drawer=False)

        def _on_err(err):
            if not self.winfo_exists():
                return
            if hasattr(self, "btn_view_report"):
                self.btn_view_report.configure(state="normal")
            if hasattr(self, "lbl_loading"):
                self.lbl_loading.configure(text="")
            messagebox.showerror("Error Laporan", str(err), parent=self)

        run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)
