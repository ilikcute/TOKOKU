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
    BG_MAIN, BG_SURFACE, BG_CARD, BG_INPUT, BG_SURFACE_CARD, BG_INPUT_FIELD, BG_INPUT_MUTED,
    BG_MODAL_HEADER, BG_SIDEBAR_HOVER, BG_SIDEBAR_TEAL,
    TEXT_PRIMARY, TEXT_SECONDARY, TEXT_MUTED, TEXT_PLACEHOLDER, TEXT_ON_DARK,
    BORDER_DEFAULT, BORDER_FOCUS,
    COLOR_BLUE, COLOR_CYAN, COLOR_GREEN, COLOR_YELLOW, COLOR_RED, COLOR_PRIMARY, COLOR_PURPLE,
    FONT_NAME, FONT_TITLE, FONT_SUBTITLE, FONT_BOLD, FONT_REGULAR, FONT_SMALL,
    format_rupiah, center_window, setup_treeview_zebra_striping, get_zebra_tag
)
from desktop.api_client import api_client, run_in_background
from desktop.config import client_config
from desktop.views.datepicker_modal import DatePickerModal
from desktop.views.pagination_helper import TablePaginator
from desktop.views.button_helper import (
    create_btn_primary, create_btn_success, create_btn_secondary, create_btn_outline, create_btn_danger
)
from desktop.views.accounting_installment_modal import InstallmentPaymentModal


class ARDetailModal(tk.Toplevel):
    """
    Modal Dialog Rincian Lengkap Piutang Pelanggan & Histori Setoran Cicilan
    """
    def __init__(self, parent, ar_data: dict, on_refresh_callback=None):
        super().__init__(parent)
        self.ar_data = ar_data
        self.on_refresh_callback = on_refresh_callback
        self.title(f"Rincian Piutang: {ar_data.get('receivable_no', '-')}")
        self.geometry("980x620")
        self.minsize(880, 500)
        self.configure(bg=BG_MAIN)
        self.transient(parent)
        try:
            self.grab_set()
        except Exception:
            pass

        self._build_ui()
        center_window(self, 980, 620, parent)

    def _build_ui(self):
        # 1. Header
        header = tk.Frame(self, bg=BG_MODAL_HEADER, padx=18, pady=12)
        header.pack(fill="x", side="top")

        tk.Label(
            header, text="📄 RINCIAN PIUTANG PELANGGAN & HISTORI SETORAN",
            font=(FONT_NAME, 13, "bold"), fg=COLOR_CYAN, bg=BG_MODAL_HEADER
        ).pack(side="left")

        ar_no = self.ar_data.get("receivable_no", "-")
        lbl_code = tk.Label(
            header, text=f"No. {ar_no}",
            font=(FONT_NAME, 10, "bold"), fg=TEXT_ON_DARK, bg=BG_SIDEBAR_HOVER,
            padx=10, pady=3, relief="solid", bd=1
        )
        lbl_code.pack(side="right")

        # 2. Bottom Action Bar
        bottom_bar = tk.Frame(self, bg=BG_MAIN, padx=18, pady=12)
        bottom_bar.pack(fill="x", side="bottom")

        btn_close = create_btn_secondary(
            bottom_bar, text="✕ Tutup Rincian", command=self.destroy, padx=16, pady=6
        )
        btn_close.pack(side="right")

        if self.ar_data.get("status") != "PAID" and float(self.ar_data.get("remaining_amount", 0)) > 0:
            btn_pay = create_btn_success(
                bottom_bar, text="💵 Terima Setoran Cicilan",
                command=self._open_pay_modal, padx=14, pady=6
            )
            btn_pay.pack(side="right", padx=(0, 10))

        # 3. Main Container
        main_frame = tk.Frame(self, bg=BG_MAIN, padx=16, pady=12)
        main_frame.pack(fill="both", expand=True)

        # Meta Info Card
        meta_card = ctk.CTkFrame(main_frame, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        meta_card.pack(fill="x", pady=(0, 10))

        grid = tk.Frame(meta_card, bg=BG_SURFACE_CARD, padx=16, pady=12)
        grid.pack(fill="x")
        grid.columnconfigure(1, weight=1)
        grid.columnconfigure(3, weight=1)

        cust_name = self.ar_data.get("customer_name", "-")
        trx_dt = str(self.ar_data.get("transaction_date", "-"))
        due_dt = str(self.ar_data.get("due_date", "-"))
        tot_amt = float(self.ar_data.get("total_amount", 0))
        paid_amt = float(self.ar_data.get("paid_amount", 0))
        rem_amt = float(self.ar_data.get("remaining_amount", 0))
        sts_val = self.ar_data.get("status", "-")
        notes_val = self.ar_data.get("notes", "-")

        # Row 0
        tk.Label(grid, text="Pelanggan:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).grid(row=0, column=0, sticky="w", pady=2)
        tk.Label(grid, text=cust_name, font=(FONT_NAME, 10, "bold"), fg=COLOR_PRIMARY, bg=BG_SURFACE_CARD).grid(row=0, column=1, sticky="w", padx=(6, 12), pady=2)

        tk.Label(grid, text="Status Piutang:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).grid(row=0, column=2, sticky="w", pady=2)
        sts_color = COLOR_GREEN if sts_val == "PAID" else (COLOR_YELLOW if sts_val == "PARTIAL" else COLOR_RED)
        tk.Label(grid, text=sts_val, font=(FONT_NAME, 10, "bold"), fg=sts_color, bg=BG_SURFACE_CARD).grid(row=0, column=3, sticky="w", padx=(6, 0), pady=2)

        # Row 1
        tk.Label(grid, text="Tgl Transaksi Kasir:", font=(FONT_NAME, 9), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).grid(row=1, column=0, sticky="w", pady=2)
        tk.Label(grid, text=trx_dt, font=(FONT_NAME, 9), fg=TEXT_PRIMARY, bg=BG_SURFACE_CARD).grid(row=1, column=1, sticky="w", padx=(6, 12), pady=2)

        tk.Label(grid, text="Jatuh Tempo:", font=(FONT_NAME, 9), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).grid(row=1, column=2, sticky="w", pady=2)
        tk.Label(grid, text=due_dt, font=(FONT_NAME, 9, "bold"), fg=TEXT_PRIMARY, bg=BG_SURFACE_CARD).grid(row=1, column=3, sticky="w", padx=(6, 0), pady=2)

        # Row 2
        tk.Label(grid, text="Total Piutang:", font=(FONT_NAME, 9), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).grid(row=2, column=0, sticky="w", pady=2)
        tk.Label(grid, text=format_rupiah(tot_amt), font=(FONT_NAME, 9, "bold"), fg=TEXT_PRIMARY, bg=BG_SURFACE_CARD).grid(row=2, column=1, sticky="w", padx=(6, 12), pady=2)

        tk.Label(grid, text="Sudah Disetor:", font=(FONT_NAME, 9), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).grid(row=2, column=2, sticky="w", pady=2)
        tk.Label(grid, text=format_rupiah(paid_amt), font=(FONT_NAME, 9, "bold"), fg=COLOR_GREEN, bg=BG_SURFACE_CARD).grid(row=2, column=3, sticky="w", padx=(6, 0), pady=2)

        # Row 3
        tk.Label(grid, text="Sisa Tagihan:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).grid(row=3, column=0, sticky="w", pady=2)
        tk.Label(grid, text=format_rupiah(rem_amt), font=(FONT_NAME, 11, "bold"), fg=COLOR_RED if rem_amt > 0 else COLOR_GREEN, bg=BG_SURFACE_CARD).grid(row=3, column=1, sticky="w", padx=(6, 12), pady=2)

        tk.Label(grid, text="Catatan:", font=(FONT_NAME, 9), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).grid(row=3, column=2, sticky="w", pady=2)
        tk.Label(grid, text=notes_val, font=(FONT_NAME, 9, "italic"), fg=TEXT_MUTED, bg=BG_SURFACE_CARD).grid(row=3, column=3, sticky="w", padx=(6, 0), pady=2)

        # Histori Setoran Table Section
        lbl_hist = tk.Label(main_frame, text="📋 Histori Setoran Pembayaran Piutang & Kas Masuk:", font=(FONT_NAME, 10, "bold"), fg=TEXT_PRIMARY, bg=BG_MAIN)
        lbl_hist.pack(anchor="w", pady=(4, 4))

        tbl_card = ctk.CTkFrame(main_frame, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        tbl_card.pack(fill="both", expand=True)

        cols = ("no", "inst_no", "date", "amount", "discount", "penalty", "method", "ref_no", "notes")
        self.tree_inst = ttk.Treeview(tbl_card, columns=cols, show="headings", height=8)

        self.tree_inst.heading("no", text="No.")
        self.tree_inst.heading("inst_no", text="No. Bukti Kas")
        self.tree_inst.heading("date", text="Tanggal Setor")
        self.tree_inst.heading("amount", text="Nominal Setoran")
        self.tree_inst.heading("discount", text="Potongan")
        self.tree_inst.heading("penalty", text="Denda")
        self.tree_inst.heading("method", text="Metode")
        self.tree_inst.heading("ref_no", text="No. Referensi")
        self.tree_inst.heading("notes", text="Keterangan")

        self.tree_inst.column("no", width=35, anchor="center")
        self.tree_inst.column("inst_no", width=140, anchor="w")
        self.tree_inst.column("date", width=120, anchor="center")
        self.tree_inst.column("amount", width=120, anchor="e")
        self.tree_inst.column("discount", width=90, anchor="e")
        self.tree_inst.column("penalty", width=80, anchor="e")
        self.tree_inst.column("method", width=80, anchor="center")
        self.tree_inst.column("ref_no", width=110, anchor="w")
        self.tree_inst.column("notes", width=160, anchor="w")

        sb = ttk.Scrollbar(tbl_card, orient="vertical", command=self.tree_inst.yview)
        self.tree_inst.configure(yscrollcommand=sb.set)
        setup_treeview_zebra_striping(self.tree_inst)

        self.tree_inst.pack(fill="both", expand=True, side="left", padx=(8, 0), pady=8)
        sb.pack(fill="y", side="right", padx=(0, 8), pady=8)

        self._render_installments()

    def _render_installments(self):
        for r in self.tree_inst.get_children():
            self.tree_inst.delete(r)

        installments = self.ar_data.get("installments", [])
        if not installments:
            self.tree_inst.insert("", "end", values=("-", "(Belum ada riwayat setoran)", "-", "-", "-", "-", "-", "-", "-"))
            return

        for idx, it in enumerate(installments):
            p_dt = str(it.get("payment_date", "-"))[:16]
            self.tree_inst.insert("", "end", values=(
                idx + 1,
                it.get("installment_no", "-"),
                p_dt,
                format_rupiah(it.get("amount", 0)),
                format_rupiah(it.get("discount_amount", 0)),
                format_rupiah(it.get("penalty_amount", 0)),
                it.get("payment_method", "CASH"),
                it.get("reference_no", "-") or "-",
                it.get("notes", "-") or "-"
            ), tags=(get_zebra_tag(idx),))

    def _open_pay_modal(self):
        def _on_success(res):
            self.destroy()
            if self.on_refresh_callback:
                self.on_refresh_callback()

        InstallmentPaymentModal(self, self.ar_data, mode="AR", on_success_callback=_on_success)


class AccountingARView(tk.Frame):
    """
    Tampilan Utama Manajemen Piutang Dagang Pelanggan (Accounts Receivable / Piutang Konsumen)
    Menyediakan Rekapitulasi Piutang, Filter Jatuh Tempo, Pencatatan Setoran Cicilan Kasir, dan Ekspor Laporan.
    """
    def __init__(self, parent, main_window=None):
        super().__init__(parent, bg=BG_MAIN)
        self.main_window = main_window
        self.receivables_list = []
        self.customers_list = []
        self.summary_data = {}

        self._build_ui()


    def _build_ui(self):
        # 1. Header Title & Top Summary Cards
        top_container = tk.Frame(self, bg=BG_MAIN, padx=14, pady=6)
        top_container.pack(fill="x", side="top", pady=(4, 2))


        title_box = tk.Frame(top_container, bg=BG_MAIN)
        title_box.pack(side="left", fill="y")

        tk.Label(
            title_box, text="💳 BUKU PIUTANG DAGANG (ACCOUNTS RECEIVABLE)",
            font=(FONT_NAME, 14, "bold"), fg=COLOR_PRIMARY, bg=BG_MAIN
        ).pack(anchor="w")

        tk.Label(
            title_box, text="Pengendalian Tagihan Kredit Konsumen, Setoran Cicilan Kasir & Monitoring Jatuh Tempo",
            font=(FONT_NAME, 9), fg=TEXT_MUTED, bg=BG_MAIN
        ).pack(anchor="w")

        # 4 KPI Summary Cards
        cards_frame = tk.Frame(top_container, bg=BG_MAIN)
        cards_frame.pack(side="right")

        self.card_overdue = self._create_kpi_card(cards_frame, "🔴 PIUTANG JATUH TEMPO", "Rp 0", COLOR_RED)
        self.card_unpaid = self._create_kpi_card(cards_frame, "🟡 SISA PIUTANG AKTIF", "Rp 0", COLOR_YELLOW)
        self.card_count = self._create_kpi_card(cards_frame, "👥 DEBITUR AKTIF", "0 Pelanggan", COLOR_CYAN)

        # 2. Filter Bar
        flt_card = ctk.CTkFrame(self, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        flt_card.pack(fill="x", padx=14, pady=(0, 8))

        flt_bar = tk.Frame(flt_card, bg=BG_SURFACE_CARD, padx=12, pady=8)
        flt_bar.pack(fill="x")

        # Row 1: Status, Customer, Search
        tk.Label(flt_bar, text="Status:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left")
        self.cb_status = ttk.Combobox(
            flt_bar, values=["SEMUA", "BELUM LUNAS", "SEBAGIAN", "LUNAS", "JATUH TEMPO"],
            state="readonly", width=13
        )
        self.cb_status.current(0)
        self.cb_status.pack(side="left", padx=(4, 12), ipady=2)
        self.cb_status.bind("<<ComboboxSelected>>", lambda e: self._render_table())

        tk.Label(flt_bar, text="Pelanggan:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left")
        self.cb_cust = ttk.Combobox(flt_bar, values=["Semua Pelanggan"], state="readonly", width=22)
        self.cb_cust.current(0)
        self.cb_cust.pack(side="left", padx=(4, 12), ipady=2)
        self.cb_cust.bind("<<ComboboxSelected>>", lambda e: self._render_table())

        tk.Label(flt_bar, text="Cari:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left")
        self.ent_search = tk.Entry(flt_bar, font=(FONT_NAME, 10), bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="solid", bd=1, width=18)
        self.ent_search.pack(side="left", padx=(4, 8), ipady=2)
        self.ent_search.bind("<KeyRelease>", lambda e: self._render_table())

        # Date Range Filters
        tk.Label(flt_bar, text="Dari:", font=(FONT_NAME, 9), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left")
        self.ent_start_date = tk.Entry(flt_bar, font=(FONT_NAME, 9), bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="solid", bd=1, width=10, justify="center")
        self.ent_start_date.pack(side="left", padx=(2, 2), ipady=2)
        create_btn_outline(flt_bar, text="📅", size="sm", command=lambda: DatePickerModal(self, self.ent_start_date, self.ent_start_date.get(), title="Pilih Tanggal Awal")).pack(side="left", padx=(0, 6))

        tk.Label(flt_bar, text="s/d:", font=(FONT_NAME, 9), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left")
        self.ent_end_date = tk.Entry(flt_bar, font=(FONT_NAME, 9), bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="solid", bd=1, width=10, justify="center")
        self.ent_end_date.pack(side="left", padx=(2, 2), ipady=2)
        create_btn_outline(flt_bar, text="📅", size="sm", command=lambda: DatePickerModal(self, self.ent_end_date, self.ent_end_date.get(), title="Pilih Tanggal Akhir")).pack(side="left", padx=(0, 10))

        btn_filter = create_btn_primary(flt_bar, text="🔍 Terapkan", size="sm", command=self.load_data)
        btn_filter.pack(side="left", padx=(0, 6))

        btn_reset = create_btn_secondary(flt_bar, text="🔄 Reset", size="sm", command=self._reset_filters)
        btn_reset.pack(side="left")

        # 3. Main Table Container
        tbl_card = ctk.CTkFrame(self, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        tbl_card.pack(fill="both", expand=True, padx=14, pady=(0, 6))

        cols = ("no", "receivable_no", "trx_date", "customer", "due_date", "days_left", "total_amt", "paid_amt", "rem_amt", "status", "created_by")
        self.tree = ttk.Treeview(tbl_card, columns=cols, show="headings", height=15)

        self.tree.heading("no", text="No.")
        self.tree.heading("receivable_no", text="No. Piutang (AR)")
        self.tree.heading("trx_date", text="Tgl Transaksi")
        self.tree.heading("customer", text="Pelanggan")
        self.tree.heading("due_date", text="Jatuh Tempo")
        self.tree.heading("days_left", text="Status Tempo")
        self.tree.heading("total_amt", text="Total Piutang")
        self.tree.heading("paid_amt", text="Sudah Disetor")
        self.tree.heading("rem_amt", text="Sisa Tagihan")
        self.tree.heading("status", text="Status")
        self.tree.heading("created_by", text="Kasir")

        self.tree.column("no", width=35, anchor="center")
        self.tree.column("receivable_no", width=140, anchor="w")
        self.tree.column("trx_date", width=95, anchor="center")
        self.tree.column("customer", width=170, anchor="w")
        self.tree.column("due_date", width=95, anchor="center")
        self.tree.column("days_left", width=120, anchor="center")
        self.tree.column("total_amt", width=120, anchor="e")
        self.tree.column("paid_amt", width=120, anchor="e")
        self.tree.column("rem_amt", width=125, anchor="e")
        self.tree.column("status", width=100, anchor="center")
        self.tree.column("created_by", width=90, anchor="center")

        sb = ttk.Scrollbar(tbl_card, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        setup_treeview_zebra_striping(self.tree)

        self.tree.pack(fill="both", expand=True, side="left", padx=(10, 0), pady=(10, 6))
        sb.pack(fill="y", side="right", padx=(0, 10), pady=(10, 6))

        self.tree.bind("<Double-1>", lambda e: self._view_selected_detail())

        # Pagination & Action Toolbar Bar
        bottom_frame = tk.Frame(self, bg=BG_MAIN, padx=14, pady=4)
        bottom_frame.pack(fill="x", side="bottom", pady=(0, 8))


        # Action Buttons on Left
        btn_box = tk.Frame(bottom_frame, bg=BG_MAIN)
        btn_box.pack(side="left")

        self.btn_pay = create_btn_success(
            btn_box, text="💵 Terima Setoran Cicilan",
            command=self._open_selected_pay_modal, size="sm"
        )
        self.btn_pay.pack(side="left", padx=(0, 8))

        self.btn_detail = create_btn_primary(
            btn_box, text="📑 Rincian & Histori Setoran",
            command=self._view_selected_detail, size="sm"
        )
        self.btn_detail.pack(side="left", padx=(0, 8))

        self.btn_export = create_btn_outline(
            btn_box, text="📊 Export Excel",
            command=self._export_to_excel, size="sm"
        )
        self.btn_export.pack(side="left")

        # Pagination on Right
        self.paginator = TablePaginator(bottom_frame, self._render_table, page_size=25, bg=BG_MAIN, fg=TEXT_PRIMARY)
        self.paginator.pack(side="right")

    def _create_kpi_card(self, parent, title: str, default_val: str, color: str):
        card = ctk.CTkFrame(parent, fg_color=BG_SURFACE_CARD, corner_radius=6, border_width=1, border_color=BORDER_DEFAULT, width=170, height=52)
        card.pack(side="left", padx=4)
        card.pack_propagate(False)

        lbl_t = tk.Label(card, text=title, font=(FONT_NAME, 7, "bold"), fg=TEXT_MUTED, bg=BG_SURFACE_CARD)
        lbl_t.pack(anchor="w", padx=8, pady=(4, 0))

        lbl_v = tk.Label(card, text=default_val, font=(FONT_NAME, 10, "bold"), fg=color, bg=BG_SURFACE_CARD)
        lbl_v.pack(anchor="w", padx=8, pady=(0, 4))
        return lbl_v

    def _reset_filters(self):
        self.cb_status.set("SEMUA")
        self.cb_cust.set("Semua Pelanggan")
        self.ent_search.delete(0, "end")
        self.ent_start_date.delete(0, "end")
        self.ent_end_date.delete(0, "end")
        self.load_data()

    def load_data(self):
        """Memuat data piutang pelanggan dan KPI metrik secara asinkron"""
        store_id = client_config.get("store_id", 1)
        st_date = self.ent_start_date.get().strip() or None
        end_dt = self.ent_end_date.get().strip() or None

        def _task():
            ar_data = api_client.get_accounts_receivable(
                store_id=store_id,
                start_date=st_date,
                end_date=end_dt
            ) or []
            cust_data = api_client.get_customers() or []
            summary = api_client.get_accounting_summary(store_id=store_id) or {}
            return ar_data, cust_data, summary

        def _on_done(result):
            if not self.winfo_exists():
                return
            ar_data, cust_data, summary = result
            self.receivables_list = ar_data
            self.customers_list = cust_data
            self.summary_data = summary

            cust_names = ["Semua Pelanggan"] + [c["name"] for c in cust_data if c.get("name")]
            self.cb_cust.configure(values=cust_names)

            # Update KPI Cards
            ar_summary = summary.get("accounts_receivable", {})
            self.card_overdue.configure(text=format_rupiah(ar_summary.get("overdue_remaining", 0)))
            self.card_unpaid.configure(text=format_rupiah(ar_summary.get("total_remaining", 0)))
            self.card_count.configure(text=f"{ar_summary.get('unpaid_count', 0)} Debitur")

            self._render_table()

        def _on_err(err):
            if self.winfo_exists():
                messagebox.showerror("Error", f"Gagal memuat data Piutang Pelanggan: {err}", parent=self)

        run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)

    def _render_table(self):
        for r in self.tree.get_children():
            self.tree.delete(r)

        sts_flt = self.cb_status.get()
        cust_flt = self.cb_cust.get()
        q = self.ent_search.get().strip().lower()
        today_val = date.today()

        filtered = []
        for ar in self.receivables_list:
            # Filter Status
            cur_sts = ar.get("status", "UNPAID")
            due_str = ar.get("due_date")
            is_overdue = False
            if due_str and cur_sts != "PAID":
                try:
                    d_obj = datetime.strptime(str(due_str)[:10], "%Y-%m-%d").date()
                    if d_obj < today_val:
                        is_overdue = True
                except Exception:
                    pass

            if sts_flt == "JATUH TEMPO" and not is_overdue:
                continue
            elif sts_flt == "BELUM LUNAS" and cur_sts != "UNPAID":
                continue
            elif sts_flt == "SEBAGIAN" and cur_sts != "PARTIAL":
                continue
            elif sts_flt == "LUNAS" and cur_sts != "PAID":
                continue

            if cust_flt != "Semua Pelanggan" and ar.get("customer_name") != cust_flt:
                continue

            if q:
                r_no = str(ar.get("receivable_no", "")).lower()
                c_name = str(ar.get("customer_name", "")).lower()
                notes = str(ar.get("notes", "")).lower()
                if q not in r_no and q not in c_name and q not in notes:
                    continue

            filtered.append(ar)

        page_items, start_idx = self.paginator.get_slice(filtered)
        for idx, ar in enumerate(page_items):
            cur_sts = ar.get("status", "UNPAID")
            due_str = ar.get("due_date", "-")
            days_left = ar.get("days_until_due")

            if cur_sts == "PAID":
                tempo_badge = "🟢 LUNAS"
            elif days_left is not None:
                if days_left < 0:
                    tempo_badge = f"🔴 Terlambat {abs(days_left)} hari"
                elif days_left == 0:
                    tempo_badge = "🔴 Hari Ini Jatuh Tempo"
                elif days_left <= 3:
                    tempo_badge = f"🟡 {days_left} hari lagi"
                else:
                    tempo_badge = f"🟢 {days_left} hari lagi"
            else:
                tempo_badge = "-"

            self.tree.insert("", "end", iid=str(ar["id"]), values=(
                start_idx + idx + 1,
                ar.get("receivable_no", "-"),
                str(ar.get("transaction_date", "-")),
                ar.get("customer_name", "-"),
                str(due_str),
                tempo_badge,
                format_rupiah(ar.get("total_amount", 0)),
                format_rupiah(ar.get("paid_amount", 0)),
                format_rupiah(ar.get("remaining_amount", 0)),
                cur_sts,
                ar.get("created_by", "Kasir")
            ), tags=(get_zebra_tag(idx),))

    def _get_selected_ar(self):
        sel = self.tree.selection()
        if not sel:
            messagebox.showinfo("Pilih Data", "Silakan pilih baris piutang pelanggan yang ingin diproses!", parent=self)
            return None
        ar_id = int(sel[0])
        return next((a for a in self.receivables_list if a["id"] == ar_id), None)

    def _view_selected_detail(self):
        ar = self._get_selected_ar()
        if ar:
            ARDetailModal(self, ar, on_refresh_callback=self.load_data)

    def _open_selected_pay_modal(self):
        ar = self._get_selected_ar()
        if not ar:
            return

        if ar.get("status") == "PAID" or float(ar.get("remaining_amount", 0)) <= 0:
            messagebox.showinfo("Sudah Lunas", f"Piutang '{ar.get('receivable_no')}' sudah lunas penuh!", parent=self)
            return

        InstallmentPaymentModal(self, ar, mode="AR", on_success_callback=lambda res: self.load_data())

    def _export_to_excel(self):
        if not self.receivables_list:
            messagebox.showwarning("Peringatan", "Tidak ada data piutang untuk diekspor!", parent=self)
            return

        file_path = filedialog.asksaveasfilename(
            defaultextension=".xlsx" if HAS_OPENPYXL else ".csv",
            filetypes=[("Excel File", "*.xlsx"), ("CSV File", "*.csv")] if HAS_OPENPYXL else [("CSV File", "*.csv")],
            initialfile=f"Laporan_Piutang_Pelanggan_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
        )
        if not file_path:
            return

        try:
            if file_path.endswith(".xlsx") and HAS_OPENPYXL:
                wb = openpyxl.Workbook()
                ws = wb.active
                ws.title = "Piutang Pelanggan"

                headers = ["No", "No. Piutang (AR)", "Tgl Transaksi", "Pelanggan", "Jatuh Tempo", "Total Piutang (Rp)", "Sudah Disetor (Rp)", "Sisa Tagihan (Rp)", "Status", "Catatan"]
                ws.append(headers)

                for idx, a in enumerate(self.receivables_list):
                    ws.append([
                        idx + 1,
                        a.get("receivable_no", "-"),
                        str(a.get("transaction_date", "-")),
                        a.get("customer_name", "-"),
                        str(a.get("due_date", "-")),
                        float(a.get("total_amount", 0)),
                        float(a.get("paid_amount", 0)),
                        float(a.get("remaining_amount", 0)),
                        a.get("status", "-"),
                        a.get("notes", "-")
                    ])
                wb.save(file_path)
            else:
                with open(file_path, "w", newline="", encoding="utf-8") as f:
                    writer = csv.writer(f)
                    writer.writerow(["No", "No. Piutang (AR)", "Tgl Transaksi", "Pelanggan", "Jatuh Tempo", "Total Piutang", "Sudah Disetor", "Sisa Tagihan", "Status", "Catatan"])
                    for idx, a in enumerate(self.receivables_list):
                        writer.writerow([
                            idx + 1, a.get("receivable_no"), str(a.get("transaction_date")), a.get("customer_name"),
                            str(a.get("due_date")), a.get("total_amount"), a.get("paid_amount"),
                            a.get("remaining_amount"), a.get("status"), a.get("notes")
                        ])

            messagebox.showinfo("Sukses", f"Data piutang pelanggan berhasil diekspor ke:\n{file_path}", parent=self)
        except Exception as e:
            messagebox.showerror("Error", f"Gagal mengekspor data: {e}", parent=self)
