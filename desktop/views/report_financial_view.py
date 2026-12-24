from desktop.views.table_helper import sync_tree_empty_state
"""
⚡ LAPORAN KEUANGAN BACKOFFICE TOKOKU (FINANCIAL REPORT VIEW)
=============================================================================
Menyajikan 5 Laporan Keuangan Pokok & Catatan Atas Laporan Keuangan:
1. Neraca (Laporan Posisi Keuangan / Balance Sheet)
2. Laba Rugi (Income Statement / P&L)
3. Perubahan Ekuitas (Statement of Changes in Equity)
4. Arus Kas (Cash Flow Statement - Metode Langsung)
5. Neraca Saldo (Trial Balance)
6. Catatan Atas Laporan Keuangan (CALK / Notes)

Fitur: Filter Toko / Konsolidasi, DatePicker cut-off / periode, Ekspor XLSX, & Cetak/PDF.
=============================================================================
"""

from concurrent.futures import ThreadPoolExecutor
import tkinter as tk
from tkinter import ttk, messagebox, filedialog
import os
import html
import webbrowser
from datetime import date
from desktop.export_helper import sanitize_excel_row, has_openpyxl, load_openpyxl

HAS_OPENPYXL = has_openpyxl()

from desktop.styles import (
    BG_APP_CANVAS,
    BG_CARD,
    BG_DARK_AMBER,
    BG_INPUT_MUTED,
    BG_MAIN,
    BG_ROW_EVEN,
    BG_SIDEBAR_TEAL,
    BG_STATUS_BAR,
    BG_SURFACE_CARD,
    BG_WARNING,
    BORDER_DEFAULT,
    BORDER_FOCUS,
    BORDER_WARNING_LIGHT,
    COLOR_BLUE,
    COLOR_CYAN,
    COLOR_GREEN,
    COLOR_PRIMARY,
    COLOR_RED,
    COLOR_WARNING,
    FONT_MONO,
    FONT_NAME,
    TEXT_AMBER_LIGHT,
    TEXT_MUTED,
    TEXT_ON_DARK,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
    TEXT_WARNING,
    format_rupiah,
    get_zebra_tag,
    scale_dpi,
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
from desktop.design_system import FlatCardFrame, ds_search_entry
from desktop.api_client import api_client, run_in_background
from desktop.config import client_config
from desktop.logger import get_logger
from desktop.locale_id import now_wib, parse_date_input, today_wib
from desktop.thermal_printer import get_receipts_dir
from desktop.views.datepicker_modal import DatePickerModal
from desktop.styles import FONT_LABEL, FONT_MICRO, FONT_SMALL
from desktop.views.button_helper import (
    create_btn_secondary, create_btn_success, create_btn_outline,
    create_btn_datepicker
)

logger = get_logger("tokoku.gui.report_financial")


class ReportFinancialView(tk.Frame):
    """Tampilan Layar 5 Laporan Keuangan Pokok & Catatan Berbasis General Ledger."""

    def __init__(self, parent, main_window):
        super().__init__(parent, bg=BG_MAIN)
        self.main_window = main_window

        self.stores_data = []
        self._rendered_tabs = set()
        self._recalculating = False
        self.report_data = {
            "balance_sheet": None,
            "income_statement": None,
            "equity": None,
            "cash_flow": None,
            "trial_balance": None,
            "notes": None
        }

        self._build_ui()
        self._load_stores_and_init()

    def _create_report_textarea(self, parent):
        """Helper untuk membuat Text widget monospaced berscrollbar standar design system."""
        text_container = tk.Frame(parent, bg=BG_CARD)
        text_container.pack(fill="both", expand=True, padx=SP_8, pady=(SP_0, SP_8))

        scroll_y = ttk.Scrollbar(text_container, orient="vertical")
        txt = tk.Text(
            text_container,
            bg=BG_INPUT_MUTED,
            fg=TEXT_PRIMARY,
            font=FONT_MONO,
            relief="flat",
            highlightthickness=1,
            highlightbackground=BORDER_DEFAULT,
            highlightcolor=BORDER_FOCUS,
            padx=SP_12,
            pady=SP_10,
            selectbackground=BG_SIDEBAR_TEAL,
            selectforeground=TEXT_ON_DARK,
            inactiveselectbackground=BG_STATUS_BAR,
            yscrollcommand=scroll_y.set
        )
        scroll_y.configure(command=txt.yview)
        txt.configure(state="disabled")
        txt.pack(side="left", fill="both", expand=True)
        scroll_y.pack(side="right", fill="y")
        return txt

    @staticmethod
    def _set_text_readonly(widget, content: str):
        widget.configure(state="normal")
        widget.delete("1.0", "end")
        widget.insert("1.0", content)
        widget.configure(state="disabled")

    def _can_recalc_gl(self) -> bool:
        mw = getattr(self, "main_window", None)
        if mw and hasattr(mw, "has_permission"):
            return bool(mw.has_permission("accounting_journal"))
        return True

    def _is_admin_or_all_stores(self) -> bool:
        mw = getattr(self, "main_window", None)
        user = (getattr(mw, "current_user", None) or getattr(mw, "active_user", None)) if mw else None
        if not user or not isinstance(user, dict):
            return True
        role_str = str(user.get("role") or user.get("role_name") or "").strip().lower()
        perms = user.get("permissions") or []
        if role_str == "admin" or (isinstance(perms, list) and "*" in perms):
            return True
        return user.get("warehouse_store_id") is None

    def _build_ui(self):
        # 1. Control Toolbar (Unified Single Card)
        toolbar = FlatCardFrame(self, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        toolbar.pack(fill="x", padx=SP_16, pady=(SP_10, SP_8))

        # Row 1: Judul Modul & Tombol Aksi
        tb_r0 = tk.Frame(toolbar, bg=BG_SURFACE_CARD)
        tb_r0.pack(fill="x", padx=SP_12, pady=(SP_8, SP_4))

        tk.Label(
            tb_r0,
            text="LAPORAN KEUANGAN BACKOFFICE (FINANCIAL STATEMENTS)",
            font=FONT_LABEL,
            fg=COLOR_CYAN,
            bg=BG_SURFACE_CARD
        ).pack(side="left")

        btn_print = create_btn_secondary(tb_r0, text="Cetak / PDF", command=self._print_html, size="sm")
        btn_print.pack(side="right", padx=(SP_4, SP_0))

        btn_xlsx = create_btn_success(tb_r0, text="Ekspor XLSX", command=self._export_xlsx, size="sm")
        btn_xlsx.pack(side="right", padx=(SP_4, SP_0))

        self.btn_recalc = create_btn_outline(tb_r0, text="Rekalkulasi GL", command=self._run_financial_recalculation, size="sm")
        if self._can_recalc_gl():
            self.btn_recalc.pack(side="right", padx=(SP_4, SP_0))

        btn_refresh = create_btn_secondary(tb_r0, text="Segarkan", command=self.load_data, size="sm")
        btn_refresh.pack(side="right", padx=(SP_4, SP_0))

        # Baris 2: Filter Toko, Cut-off Neraca, Tahun Buku & Bulan
        tb_row1 = tk.Frame(toolbar, bg=BG_SURFACE_CARD)
        tb_row1.pack(fill="x", padx=SP_12, pady=(SP_4, SP_4))

        # Toko / Cabang
        tk.Label(tb_row1, text="Toko:", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left", padx=(SP_0, SP_4))
        self.cb_store = ttk.Combobox(
            tb_row1,
            values=["Konsolidasi (Semua Toko)"],
            state="readonly",
            width=26,
            font=FONT_MICRO
        )
        self.cb_store.set("Konsolidasi (Semua Toko)")
        self.cb_store.pack(side="left", padx=(SP_0, SP_12), ipady=SP_2)
        self.cb_store.bind("<<ComboboxSelected>>", lambda e: self.load_data())

        # Cut-off Date (Neraca & Neraca Saldo)
        today = today_wib()
        first_day = date(today.year, today.month, 1)

        tk.Label(tb_row1, text="Per Tanggal (Neraca):", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left", padx=(SP_0, SP_4))
        self.ent_as_of = ds_search_entry(
            tb_row1,
            placeholder="",
            width=12,
            font=FONT_SMALL
        )
        self.ent_as_of.insert(0, str(today))
        self.ent_as_of.pack(side="left", padx=(SP_0, SP_2))
        self.ent_as_of.bind("<Return>", lambda e: self.load_data())

        create_btn_datepicker(
            tb_row1,
            size="filter",
            command=lambda: DatePickerModal(self.winfo_toplevel(), target_entry=self.ent_as_of, title="Pilih Tanggal Cut-Off")
        ).pack(side="left", padx=(SP_0, SP_12))

        # Tahun Buku (Ekuitas & CALK) & Pemilih Bulan Historis
        tk.Label(tb_row1, text="Tahun:", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left", padx=(SP_0, SP_4))
        self.sp_year = ttk.Combobox(
            tb_row1,
            values=[str(y) for y in range(today.year - 5, today.year + 4)],
            width=7,
            state="readonly",
            font=FONT_MICRO
        )
        self.sp_year.set(str(today.year))
        self.sp_year.pack(side="left", padx=(SP_0, SP_8), ipady=SP_2)
        self.sp_year.bind("<<ComboboxSelected>>", lambda e: self._on_year_or_month_selected())

        tk.Label(tb_row1, text="Bulan:", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left", padx=(SP_0, SP_4))
        self.MONTH_OPTIONS = [
            "Semua / Kustom",
            "01 - Januari", "02 - Februari", "03 - Maret", "04 - April",
            "05 - Mei", "06 - Juni", "07 - Juli", "08 - Agustus",
            "09 - September", "10 - Oktober", "11 - November", "12 - Desember"
        ]
        self.cb_month = ttk.Combobox(
            tb_row1,
            values=self.MONTH_OPTIONS,
            width=14,
            state="readonly",
            font=FONT_MICRO
        )
        self.cb_month.current(today.month)
        self.cb_month.pack(side="left", padx=(SP_0, SP_8), ipady=SP_2)
        self.cb_month.bind("<<ComboboxSelected>>", lambda e: self._on_year_or_month_selected())

        # Baris 2: Rentang Periode Laba Rugi & Arus Kas + Presets + Status Indicator
        tb_row2 = tk.Frame(toolbar, bg=BG_SURFACE_CARD)
        tb_row2.pack(fill="x", padx=SP_12, pady=(SP_0, SP_8))

        # Sync Status Indicator di kanan
        self.lbl_status_sync = tk.Label(
            tb_row2,
            text="● Siap Memuat GL",
            font=FONT_LABEL,
            fg=COLOR_GREEN,
            bg=BG_SURFACE_CARD
        )
        self.lbl_status_sync.pack(side="right")

        tk.Label(tb_row2, text="Periode (Laba Rugi & Arus Kas):", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left", padx=(SP_0, SP_4))
        self.ent_start = ds_search_entry(
            tb_row2,
            placeholder="",
            width=12,
            font=FONT_SMALL
        )
        self.ent_start.insert(0, str(first_day))
        self.ent_start.pack(side="left", padx=(SP_0, SP_2))
        self.ent_start.bind("<Return>", lambda e: self.load_data())

        create_btn_datepicker(
            tb_row2,
            size="filter",
            command=lambda: DatePickerModal(
                self.winfo_toplevel(),
                target_entry=self.ent_start,
                initial_date_str=self.ent_start.get(),
                companion_entry=self.ent_end,
                on_select=lambda d: self._on_custom_period_changed(start_dt=d),
                title="Pilih Tanggal Awal LR"
            )
        ).pack(side="left", padx=(SP_0, SP_4))

        tk.Label(tb_row2, text="s/d", font=FONT_MICRO, fg=TEXT_MUTED, bg=BG_SURFACE_CARD).pack(side="left", padx=SP_2)

        self.ent_end = ds_search_entry(
            tb_row2,
            placeholder="",
            width=12,
            font=FONT_SMALL
        )
        self.ent_end.insert(0, str(today))
        self.ent_end.pack(side="left", padx=(SP_0, SP_2))
        self.ent_end.bind("<Return>", lambda e: self._on_custom_period_changed())

        create_btn_datepicker(
            tb_row2,
            size="filter",
            command=lambda: DatePickerModal(
                self.winfo_toplevel(),
                target_entry=self.ent_end,
                initial_date_str=self.ent_end.get(),
                companion_entry=self.ent_start,
                on_select=lambda d: self._on_custom_period_changed(end_dt=d),
                title="Pilih Tanggal Akhir LR"
            )
        ).pack(side="left", padx=(SP_0, SP_10))

        # Quick Presets
        create_btn_outline(tb_row2, text="Bulan Lalu", size="sm", command=self._set_last_month).pack(side="left", padx=(SP_0, SP_4))
        create_btn_outline(tb_row2, text="Bulan Ini", size="sm", command=self._set_this_month).pack(side="left", padx=(SP_0, SP_4))
        create_btn_outline(tb_row2, text="Tahun Ini", size="sm", command=self._set_this_year).pack(side="left", padx=(SP_0, SP_8))

        # 3. Main Notebook Tabs (Standard TOKOKU Notebook matching theme design tokens)
        main_card = FlatCardFrame(self, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        main_card.pack(fill="both", expand=True, padx=SP_16, pady=(SP_0, SP_16))

        self.notebook = ttk.Notebook(main_card)
        self.notebook.pack(fill="both", expand=True, padx=SP_8, pady=SP_8)
        self.notebook.bind("<<NotebookTabChanged>>", self._render_active_tab)

        # Tab 1: Neraca
        self.tab_bs = tk.Frame(self.notebook, bg=BG_SURFACE_CARD)
        self.notebook.add(self.tab_bs, text="Neraca")

        # Tab 2: Laba Rugi
        self.tab_is = tk.Frame(self.notebook, bg=BG_SURFACE_CARD)
        self.notebook.add(self.tab_is, text="Laba Rugi")

        # Tab 3: Perubahan Ekuitas
        self.tab_eq = tk.Frame(self.notebook, bg=BG_SURFACE_CARD)
        self.notebook.add(self.tab_eq, text="Perubahan Ekuitas")

        # Tab 4: Arus Kas
        self.tab_cf = tk.Frame(self.notebook, bg=BG_SURFACE_CARD)
        self.notebook.add(self.tab_cf, text="Arus Kas")

        # Tab 5: Neraca Saldo
        self.tab_tb = tk.Frame(self.notebook, bg=BG_SURFACE_CARD)
        self.notebook.add(self.tab_tb, text="Neraca Saldo")

        # Tab 6: CALK
        self.tab_nt = tk.Frame(self.notebook, bg=BG_SURFACE_CARD)
        self.notebook.add(self.tab_nt, text="Catatan (CALK)")

        self._build_tab_balance_sheet()
        self._build_tab_income_statement()
        self._build_tab_equity()
        self._build_tab_cash_flow()
        self._build_tab_trial_balance()
        self._build_tab_notes()

    def _on_year_or_month_selected(self):
        """Menyelaraskan rentang tanggal Laba Rugi, Arus Kas, & Cut-Off Neraca saat Tahun/Bulan dipilih."""
        import calendar
        today = today_wib()
        year_str = self.sp_year.get().strip() if hasattr(self, "sp_year") else str(today.year)
        year_val = int(year_str) if year_str.isdigit() else today.year

        month_str = self.cb_month.get().strip() if hasattr(self, "cb_month") else "Semua / Kustom"
        if month_str and " - " in month_str and month_str.split(" - ")[0].isdigit():
            m_val = int(month_str.split(" - ")[0])
            _, last_day = calendar.monthrange(year_val, m_val)
            s_dt = date(year_val, m_val, 1)
            e_dt = date(year_val, m_val, last_day)
            if year_val == today.year and m_val == today.month:
                e_dt = today
            self.ent_start.delete(0, "end")
            self.ent_start.insert(0, str(s_dt))
            self.ent_end.delete(0, "end")
            self.ent_end.insert(0, str(e_dt))
            self.ent_as_of.delete(0, "end")
            self.ent_as_of.insert(0, str(e_dt))
        else:
            # Mode Semua / Kustom untuk Tahun terpilih
            s_dt = date(year_val, 1, 1)
            e_dt = today if year_val == today.year else date(year_val, 12, 31)
            self.ent_start.delete(0, "end")
            self.ent_start.insert(0, str(s_dt))
            self.ent_end.delete(0, "end")
            self.ent_end.insert(0, str(e_dt))
            self.ent_as_of.delete(0, "end")
            self.ent_as_of.insert(0, str(e_dt))

        self.load_data()

    def _on_custom_period_changed(self, start_dt=None, end_dt=None):
        """Menyelaraskan Cut-Off Neraca & Tahun Buku ketika pengguna memilih rentang tanggal manual."""
        if hasattr(self, "cb_month"):
            self.cb_month.set("Semua / Kustom")
        end_raw = str(end_dt) if end_dt else self.ent_end.get().strip()
        try:
            parsed_end = parse_date_input(end_raw)
            if parsed_end:
                self.ent_as_of.delete(0, "end")
                self.ent_as_of.insert(0, str(parsed_end))
                if hasattr(self, "sp_year"):
                    self.sp_year.set(str(parsed_end.year))
        except Exception:
            pass
        self.load_data()

    def _set_last_month(self):
        import calendar
        today = today_wib()
        if today.month == 1:
            yr, mo = today.year - 1, 12
        else:
            yr, mo = today.year, today.month - 1
        _, last_day = calendar.monthrange(yr, mo)
        first_day = date(yr, mo, 1)
        end_day = date(yr, mo, last_day)
        self.ent_start.delete(0, "end")
        self.ent_start.insert(0, str(first_day))
        self.ent_end.delete(0, "end")
        self.ent_end.insert(0, str(end_day))
        self.ent_as_of.delete(0, "end")
        self.ent_as_of.insert(0, str(end_day))
        if hasattr(self, "sp_year"):
            self.sp_year.set(str(yr))
        if hasattr(self, "cb_month") and hasattr(self, "MONTH_OPTIONS"):
            self.cb_month.current(mo)
        self.load_data()

    def _set_this_month(self):
        today = today_wib()
        first_day = date(today.year, today.month, 1)
        self.ent_start.delete(0, "end")
        self.ent_start.insert(0, str(first_day))
        self.ent_end.delete(0, "end")
        self.ent_end.insert(0, str(today))
        self.ent_as_of.delete(0, "end")
        self.ent_as_of.insert(0, str(today))
        if hasattr(self, "sp_year"):
            self.sp_year.set(str(today.year))
        if hasattr(self, "cb_month"):
            self.cb_month.current(today.month)
        self.load_data()

    def _set_this_year(self):
        today = today_wib()
        first_day = date(today.year, 1, 1)
        self.ent_start.delete(0, "end")
        self.ent_start.insert(0, str(first_day))
        self.ent_end.delete(0, "end")
        self.ent_end.insert(0, str(today))
        self.ent_as_of.delete(0, "end")
        self.ent_as_of.insert(0, str(today))
        if hasattr(self, "sp_year"):
            self.sp_year.set(str(today.year))
        if hasattr(self, "cb_month"):
            self.cb_month.set("Semua / Kustom")
        self.load_data()

    def _run_financial_recalculation(self):
        """Menjalankan rekalkulasi & backfill jurnal buku besar (GL) untuk memulihkan laporan bulan-bulan yang terlewat."""
        if not self._can_recalc_gl():
            messagebox.showwarning("Akses Ditolak", "Akun Anda tidak memiliki izin 'accounting_journal' untuk merekalkulasi Buku Besar.", parent=self)
            return
        if self._recalculating:
            return
        try:
            store_id, consolidated, _, _, _, _ = self._get_filter_params()
        except ValueError as exc:
            messagebox.showwarning("Format Tanggal", str(exc), parent=self)
            return
        target_store = None if consolidated else store_id

        if not messagebox.askyesno(
            "Konfirmasi Rekalkulasi GL",
            "Proses rekalkulasi & backfill jurnal Buku Besar (GL) dapat memakan waktu beberapa menit pada data besar.\n\nLanjutkan sekarang?",
            parent=self,
        ):
            return

        self._recalculating = True
        if hasattr(self, "btn_recalc"):
            self.btn_recalc.configure(state="disabled")
        if hasattr(self, "lbl_status_sync"):
            self.lbl_status_sync.configure(text="Merekalkulasi GL...", fg=COLOR_WARNING)

        def _task():
            return api_client.recalculate_financial_journals(store_id=target_store)

        def _on_done(res):
            if not self.winfo_exists():
                return
            self._recalculating = False
            if hasattr(self, "btn_recalc"):
                self.btn_recalc.configure(state="normal")
            healed_eod = res.get("healed_eod_journals", 0) if isinstance(res, dict) else 0
            healed_doc = res.get("healed_document_journals", 0) if isinstance(res, dict) else 0
            refreshed_eom = res.get("refreshed_eom_journals", 0) if isinstance(res, dict) else 0
            cost_lines = res.get("backfilled_cost_lines", 0) if isinstance(res, dict) else 0
            messagebox.showinfo(
                "Rekalkulasi Laporan Keuangan Selesai",
                f"Rekalkulasi & Sinkronisasi Buku Besar (GL) Berhasil!\n\n"
                f"• Jurnal Penjualan Harian (EOD) Dipulihkan : {healed_eod}\n"
                f"• Jurnal Dokumen (BPB/Retur/AP/AR/Opname) : {healed_doc}\n"
                f"• Jurnal Penutup Bulanan (EOM) Disinkronkan : {refreshed_eom}\n"
                f"• Baris HPP Historis Diperbarui : {cost_lines}\n\n"
                f"Seluruh laporan keuangan bulan-bulan yang terlewat kini siap ditampilkan.",
                parent=self
            )
            self.load_data()

        def _on_err(exc):
            if not self.winfo_exists():
                return
            self._recalculating = False
            if hasattr(self, "btn_recalc"):
                self.btn_recalc.configure(state="normal")
            if hasattr(self, "lbl_status_sync"):
                self.lbl_status_sync.configure(text="Gagal Rekalkulasi", fg=COLOR_RED)
            messagebox.showerror("Gagal Rekalkulasi GL", f"Gagal merekalkulasi jurnal laporan keuangan:\n{exc}", parent=self)

        run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)

    # -------------------------------------------------------------------------
    # TAB 1: NERACA (BALANCE SHEET)
    # -------------------------------------------------------------------------
    def _build_tab_balance_sheet(self):
        # Status Invarian Header
        hdr_frame = tk.Frame(self.tab_bs, bg=BG_SURFACE_CARD)
        hdr_frame.pack(fill="x", padx=SP_12, pady=(SP_8, SP_4))

        self.lbl_bs_status = tk.Label(
            hdr_frame,
            text="Menunggu Data Neraca",
            font=FONT_LABEL,
            fg=COLOR_BLUE,
            bg=BG_SURFACE_CARD
        )
        self.lbl_bs_status.pack(side="left")

        # Split 2 Kolom (Aset vs Liabilitas & Ekuitas)
        cols_frame = tk.Frame(self.tab_bs, bg=BG_SURFACE_CARD)
        cols_frame.pack(fill="both", expand=True, padx=SP_8, pady=(SP_0, SP_8))

        # Kolom Kiri: Aset
        left_card = FlatCardFrame(cols_frame, fg_color=BG_CARD, corner_radius=4, border_width=1, border_color=BORDER_DEFAULT)
        left_card.pack(side="left", fill="both", expand=True, padx=(SP_0, SP_4))

        tk.Label(
            left_card,
            text="ASET (AKTIVA)",
            font=FONT_LABEL,
            fg=COLOR_BLUE,
            bg=BG_CARD
        ).pack(anchor="w", padx=SP_12, pady=(SP_8, SP_4))
        self.txt_bs_assets = self._create_report_textarea(left_card)

        # Kolom Kanan: Liabilitas & Ekuitas
        right_card = FlatCardFrame(cols_frame, fg_color=BG_CARD, corner_radius=4, border_width=1, border_color=BORDER_DEFAULT)
        right_card.pack(side="right", fill="both", expand=True, padx=(SP_4, SP_0))

        tk.Label(
            right_card,
            text="LIABILITAS & EKUITAS (PASIVA)",
            font=FONT_LABEL,
            fg=COLOR_PRIMARY,
            bg=BG_CARD
        ).pack(anchor="w", padx=SP_12, pady=(SP_8, SP_4))
        self.txt_bs_liab_eq = self._create_report_textarea(right_card)

    # -------------------------------------------------------------------------
    # TAB 2: LABA RUGI (INCOME STATEMENT / P&L)
    # -------------------------------------------------------------------------
    def _build_tab_income_statement(self):
        hdr_frame = tk.Frame(self.tab_is, bg=BG_SURFACE_CARD)
        hdr_frame.pack(fill="x", padx=SP_12, pady=(SP_8, SP_4))

        self.lbl_is_summary = tk.Label(
            hdr_frame,
            text="Ringkasan Laba Rugi Periode Berjalan",
            font=FONT_LABEL,
            fg=COLOR_GREEN,
            bg=BG_SURFACE_CARD
        )
        self.lbl_is_summary.pack(side="left", anchor="w")

        # Badge peringatan estimasi HPP
        self.badge_is_estimated = tk.Label(
            hdr_frame,
            text="ESTIMASI HPP",
            font=FONT_LABEL,
            fg=TEXT_AMBER_LIGHT,
            bg=BG_DARK_AMBER,
            padx=SP_8,
            pady=SP_2
        )
        self.badge_is_estimated.pack_forget()

        # Alert banner penjelas
        self.banner_is_estimated = FlatCardFrame(
            self.tab_is,
            fg_color=BG_WARNING,
            corner_radius=4,
            border_width=1,
            border_color=COLOR_WARNING
        )
        self.lbl_banner_is_estimated = tk.Label(
            self.banner_is_estimated,
            text="",
            font=FONT_MICRO,
            fg=TEXT_WARNING,
            bg=BG_WARNING,
            wraplength=scale_dpi(800),
            justify="left"
        )
        self.lbl_banner_is_estimated.pack(fill="x", padx=SP_10, pady=SP_6)
        self.banner_is_estimated.pack_forget()

        self.card_is = FlatCardFrame(self.tab_is, fg_color=BG_CARD, corner_radius=4, border_width=1, border_color=BORDER_DEFAULT)
        self.card_is.pack(fill="both", expand=True, padx=SP_8, pady=(SP_0, SP_8))

        self.txt_is = self._create_report_textarea(self.card_is)

    # -------------------------------------------------------------------------
    # TAB 3: PERUBAHAN EKUITAS (STATEMENT OF CHANGES IN EQUITY)
    # -------------------------------------------------------------------------
    def _build_tab_equity(self):
        hdr_frame = tk.Frame(self.tab_eq, bg=BG_SURFACE_CARD)
        hdr_frame.pack(fill="x", padx=SP_12, pady=(SP_8, SP_4))

        self.lbl_eq_summary = tk.Label(
            hdr_frame,
            text="Rollforward Perubahan Ekuitas Pemilik",
            font=FONT_LABEL,
            fg=COLOR_CYAN,
            bg=BG_SURFACE_CARD
        )
        self.lbl_eq_summary.pack(side="left")

        card = FlatCardFrame(self.tab_eq, fg_color=BG_CARD, corner_radius=4, border_width=1, border_color=BORDER_DEFAULT)
        card.pack(fill="both", expand=True, padx=SP_8, pady=(SP_0, SP_8))

        self.txt_eq = self._create_report_textarea(card)

    # -------------------------------------------------------------------------
    # TAB 4: ARUS KAS (CASH FLOW STATEMENT - METODE LANGSUNG)
    # -------------------------------------------------------------------------
    def _build_tab_cash_flow(self):
        hdr_frame = tk.Frame(self.tab_cf, bg=BG_SURFACE_CARD)
        hdr_frame.pack(fill="x", padx=SP_12, pady=(SP_8, SP_4))

        self.lbl_cf_summary = tk.Label(
            hdr_frame,
            text="Laporan Arus Kas (Metode Langsung)",
            font=FONT_LABEL,
            fg=COLOR_GREEN,
            bg=BG_SURFACE_CARD
        )
        self.lbl_cf_summary.pack(side="left")

        card = FlatCardFrame(self.tab_cf, fg_color=BG_CARD, corner_radius=4, border_width=1, border_color=BORDER_DEFAULT)
        card.pack(fill="both", expand=True, padx=SP_8, pady=(SP_0, SP_8))

        self.txt_cf = self._create_report_textarea(card)

    # -------------------------------------------------------------------------
    # TAB 5: NERACA SALDO (TRIAL BALANCE)
    # -------------------------------------------------------------------------
    def _build_tab_trial_balance(self):
        hdr_frame = tk.Frame(self.tab_tb, bg=BG_SURFACE_CARD)
        hdr_frame.pack(fill="x", padx=SP_12, pady=(SP_8, SP_4))

        self.lbl_tb_summary = tk.Label(
            hdr_frame,
            text="Neraca Saldo Seluruh Akun (Buku Besar)",
            font=FONT_LABEL,
            fg=COLOR_BLUE,
            bg=BG_SURFACE_CARD
        )
        self.lbl_tb_summary.pack(side="left")

        card = FlatCardFrame(self.tab_tb, fg_color=BG_SURFACE_CARD, corner_radius=4, border_width=1, border_color=BORDER_DEFAULT)
        card.pack(fill="both", expand=True, padx=SP_8, pady=(SP_0, SP_8))

        cols = ("code", "name", "type", "normal", "deb_mut", "cred_mut", "end_deb", "end_cred")
        self.tree_tb = ttk.Treeview(card, columns=cols, show="headings", selectmode="browse")

        self.tree_tb.heading("code", text="Kode")
        self.tree_tb.heading("name", text="Nama Akun")
        self.tree_tb.heading("type", text="Tipe")
        self.tree_tb.heading("normal", text="Normal")
        self.tree_tb.heading("deb_mut", text="Mutasi Debit")
        self.tree_tb.heading("cred_mut", text="Mutasi Kredit")
        self.tree_tb.heading("end_deb", text="Saldo Debit")
        self.tree_tb.heading("end_cred", text="Saldo Kredit")

        self.tree_tb.column("code", width=scale_dpi(75), anchor="center")
        self.tree_tb.column("name", width=scale_dpi(250), anchor="w")
        self.tree_tb.column("type", width=scale_dpi(100), anchor="center")
        self.tree_tb.column("normal", width=scale_dpi(80), anchor="center")
        self.tree_tb.column("deb_mut", width=scale_dpi(120), anchor="e")
        self.tree_tb.column("cred_mut", width=scale_dpi(120), anchor="e")
        self.tree_tb.column("end_deb", width=scale_dpi(120), anchor="e")
        self.tree_tb.column("end_cred", width=scale_dpi(120), anchor="e")

        setup_treeview_zebra_striping(self.tree_tb)

        scroll_y = ttk.Scrollbar(card, orient="vertical", command=self.tree_tb.yview)
        scroll_x = ttk.Scrollbar(card, orient="horizontal", command=self.tree_tb.xview)
        self.tree_tb.configure(yscrollcommand=scroll_y.set, xscrollcommand=scroll_x.set)
        scroll_y.pack(side="right", fill="y", padx=(SP_0, SP_4), pady=SP_4)
        scroll_x.pack(side="bottom", fill="x", padx=SP_4, pady=(SP_0, SP_4))
        self.tree_tb.pack(side="left", fill="both", expand=True, padx=(SP_4, SP_0), pady=SP_4)

    # -------------------------------------------------------------------------
    # TAB 6: CATATAN ATAS LAPORAN KEUANGAN (CALK)
    # -------------------------------------------------------------------------
    def _build_tab_notes(self):
        hdr_frame = tk.Frame(self.tab_nt, bg=BG_SURFACE_CARD)
        hdr_frame.pack(fill="x", padx=SP_12, pady=(SP_8, SP_4))

        self.lbl_nt_summary = tk.Label(
            hdr_frame,
            text="Catatan Atas Laporan Keuangan (CALK) & Kebijakan Akuntansi",
            font=FONT_LABEL,
            fg=COLOR_BLUE,
            bg=BG_SURFACE_CARD
        )
        self.lbl_nt_summary.pack(side="left")

        card = FlatCardFrame(self.tab_nt, fg_color=BG_CARD, corner_radius=4, border_width=1, border_color=BORDER_DEFAULT)
        card.pack(fill="both", expand=True, padx=SP_8, pady=(SP_0, SP_8))

        self.txt_notes = self._create_report_textarea(card)

    # -------------------------------------------------------------------------
    # INITIALIZATION & DATA LOADING
    # -------------------------------------------------------------------------
    def _load_stores_and_init(self):
        def _fetch():
            return api_client.get_stores() or []

        def _on_done(stores):
            if not self.winfo_exists():
                return
            self.stores_data = stores or []
            allow_all = self._is_admin_or_all_stores()
            cur_id = client_config.get("store_id") or 1
            if allow_all:
                options = ["Konsolidasi (Semua Toko)"] + [f"{s.get('id')} - {s.get('name')}" for s in self.stores_data]
            else:
                mw = getattr(self, "main_window", None)
                user = (getattr(mw, "current_user", None) or getattr(mw, "active_user", None)) if mw else {}
                scoped_id = (user.get("warehouse_store_id") if isinstance(user, dict) else None) or cur_id
                matched = [f"{s.get('id')} - {s.get('name')}" for s in self.stores_data if s.get("id") == scoped_id]
                options = matched or [f"{scoped_id} - Cabang #{scoped_id}"]
                cur_id = scoped_id

            self.cb_store.configure(values=options)
            for opt in options:
                if opt.startswith(f"{cur_id} -"):
                    self.cb_store.set(opt)
                    break
            else:
                self.cb_store.set(options[0])

            self.load_data()

        def _on_err(exc):
            if not self.winfo_exists():
                return
            logger.warning(f"Gagal memuat daftar toko: {exc}")
            self.stores_data = []
            if self._is_admin_or_all_stores():
                fallback_opts = ["Konsolidasi (Semua Toko)"]
            else:
                scoped_id = client_config.get("store_id") or 1
                fallback_opts = [f"{scoped_id} - Cabang #{scoped_id}"]
            self.cb_store.configure(values=fallback_opts)
            self.cb_store.set(fallback_opts[0])
            self.load_data()

        run_in_background(_fetch, on_done=_on_done, on_error=_on_err, root=self)

    def _get_filter_params(self):
        store_val = (self.cb_store.get() or "").strip()
        is_consolidated = "Konsolidasi" in store_val or not store_val or store_val == "Memuat..."
        store_id = None
        if not is_consolidated:
            parts = store_val.split(" - ")
            if parts and parts[0].strip().isdigit():
                store_id = int(parts[0].strip())
            elif self._is_admin_or_all_stores():
                is_consolidated = True
            else:
                store_id = client_config.get("store_id") or 1
                is_consolidated = False

        cur_today = today_wib()
        as_of_p = parse_date_input(self.ent_as_of.get().strip())
        start_p = parse_date_input(self.ent_start.get().strip())
        end_p = parse_date_input(self.ent_end.get().strip())

        as_of = (as_of_p or cur_today).strftime("%Y-%m-%d")
        start_date = (start_p or date(cur_today.year, cur_today.month, 1)).strftime("%Y-%m-%d")
        end_date = (end_p or cur_today).strftime("%Y-%m-%d")
        year_val = self.sp_year.get().strip() if hasattr(self, "sp_year") and hasattr(self.sp_year, "get") else ""
        year = int(year_val) if year_val.isdigit() else cur_today.year

        return store_id, is_consolidated, as_of, start_date, end_date, year

    def load_data(self):
        """Memuat seluruh data 5 laporan keuangan pokok + CALK secara asinkron."""
        try:
            store_id, consolidated, as_of, start_date, end_date, year = self._get_filter_params()
        except ValueError as exc:
            messagebox.showwarning("Format Tanggal", str(exc), parent=self)
            return

        self._load_seq = getattr(self, "_load_seq", 0) + 1
        req_seq = self._load_seq

        if hasattr(self, "lbl_status_sync"):
            self.lbl_status_sync.configure(text="Memuat data GL...", fg=COLOR_BLUE)

        def _fetch():
            with ThreadPoolExecutor(max_workers=4) as pool:
                f_bs = pool.submit(api_client.get_balance_sheet, store_id=store_id, as_of=as_of, consolidated=consolidated)
                f_pnl = pool.submit(api_client.get_income_statement, store_id=store_id, start_date=start_date, end_date=end_date, consolidated=consolidated)
                f_eq = pool.submit(api_client.get_equity_statement, store_id=store_id, year=year, consolidated=consolidated)
                f_cf = pool.submit(api_client.get_cash_flow_statement, store_id=store_id, start_date=start_date, end_date=end_date, consolidated=consolidated)
                f_tb = pool.submit(api_client.get_trial_balance, store_id=store_id, as_of=as_of)
                f_nt = pool.submit(api_client.get_financial_notes, store_id=store_id, year=year, consolidated=consolidated)
                return f_bs.result(), f_pnl.result(), f_eq.result(), f_cf.result(), f_tb.result(), f_nt.result()

        def _on_done(result):
            if not self.winfo_exists() or getattr(self, "_load_seq", 0) != req_seq:
                return
            bs, pnl, eq, cf, tb, nt = result
            self.report_data["balance_sheet"] = bs
            self.report_data["income_statement"] = pnl
            self.report_data["equity"] = eq
            self.report_data["cash_flow"] = cf
            self.report_data["trial_balance"] = tb
            self.report_data["notes"] = nt

            # Render hanya tab aktif sekarang; tab lain di-render malas saat dipilih user
            self._rendered_tabs.clear()
            self._render_active_tab()

            if hasattr(self, "lbl_status_sync"):
                self.lbl_status_sync.configure(text="● Data GL Terkini", fg=COLOR_GREEN)

        def _on_err(exc):
            if not self.winfo_exists() or getattr(self, "_load_seq", 0) != req_seq:
                return
            if hasattr(self, "lbl_status_sync"):
                self.lbl_status_sync.configure(text="Gagal Memuat", fg=COLOR_RED)
            messagebox.showerror("Error", f"Gagal menyusun laporan keuangan: {exc}", parent=self)

        run_in_background(_fetch, on_done=_on_done, on_error=_on_err, root=self)

    # -------------------------------------------------------------------------
    # RENDERING METHODS
    # -------------------------------------------------------------------------
    def _render_active_tab(self, event=None):
        try:
            idx = self.notebook.index(self.notebook.select())
        except Exception:
            idx = 0
        if idx in self._rendered_tabs:
            return
        renderers = (
            self._render_balance_sheet,
            self._render_income_statement,
            self._render_equity,
            self._render_cash_flow,
            self._render_trial_balance,
            self._render_notes,
        )
        if 0 <= idx < len(renderers) and any(v is not None for v in self.report_data.values()):
            renderers[idx]()
            self._rendered_tabs.add(idx)

    def _render_balance_sheet(self):
        bs = self.report_data.get("balance_sheet")
        if not bs:
            return

        is_bal = bs.get("is_balanced", False)
        disc = float(bs.get("discrepancy", 0.0))
        as_of_str = bs.get("as_of_date", "")

        if is_bal:
            self.lbl_bs_status.configure(
                text=f"NERACA SEIMBANG: Total Aset == Total Liabilitas & Ekuitas (per {as_of_str})",
                fg=COLOR_GREEN
            )
        else:
            self.lbl_bs_status.configure(
                text=f"NERACA TIDAK SEIMBANG! Selisih: {format_rupiah(disc)} (per {as_of_str})",
                fg=COLOR_RED
            )

        # 1. Render Kolom Aset
        assets = bs.get("assets", {})
        cur_assets = assets.get("current_assets", [])
        fix_assets = assets.get("fixed_assets", [])

        lines_a = []
        lines_a.append("ASET LANCAR:")
        lines_a.append("-" * 55)
        for item in cur_assets:
            net_amt = float(item.get("net_amount") if item.get("net_amount") is not None else (item.get("amount") or 0.0))
            name_s = str(item.get("name") or "-")
            lines_a.append(f"  {item.get('code') or '-'} - {name_s:<32} {format_rupiah(net_amt):>14}")
        lines_a.append("." * 55)
        lines_a.append(f"  Total Aset Lancar:{format_rupiah(float(assets.get('total_current_assets') or 0.0)):>37}\n")

        lines_a.append("ASET TETAP (NETO):")
        lines_a.append("-" * 55)
        for item in fix_assets:
            net_amt = float(item.get("net_amount") if item.get("net_amount") is not None else (item.get("amount") or 0.0))
            name_s = str(item.get("name") or "-")
            lines_a.append(f"  {item.get('code') or '-'} - {name_s:<32} {format_rupiah(net_amt):>14}")
        lines_a.append("." * 55)
        lines_a.append(f"  Total Aset Tetap Neto:{format_rupiah(float(assets.get('total_fixed_assets') or 0.0)):>33}\n")

        lines_a.append("=" * 55)
        lines_a.append(f"TOTAL ASET (AKTIVA):{format_rupiah(float(assets.get('total_assets') or 0.0)):>35}")
        lines_a.append("=" * 55)

        self._set_text_readonly(self.txt_bs_assets, "\n".join(lines_a))

        # 2. Render Kolom Liabilitas & Ekuitas
        liabs = bs.get("liabilities", {})
        equity = bs.get("equity", {})

        cur_liabs = liabs.get("current_liabilities", [])
        long_liabs = liabs.get("long_term_liabilities", [])
        eq_items = equity.get("items", [])

        lines_l = []
        lines_l.append("KEWAJIBAN JANGKA PENDEK:")
        lines_l.append("-" * 55)
        for item in cur_liabs:
            name_s = str(item.get("name") or "-")
            lines_l.append(f"  {item.get('code') or '-'} - {name_s:<32} {format_rupiah(float(item.get('amount') or 0.0)):>14}")
        lines_l.append("." * 55)
        lines_l.append(f"  Total Kewajiban Lancar:{format_rupiah(float(liabs.get('total_current_liabilities') or 0.0)):>32}\n")

        if long_liabs:
            lines_l.append("KEWAJIBAN JANGKA PANJANG:")
            lines_l.append("-" * 55)
            for item in long_liabs:
                name_s = str(item.get("name") or "-")
                lines_l.append(f"  {item.get('code') or '-'} - {name_s:<32} {format_rupiah(float(item.get('amount') or 0.0)):>14}")
            lines_l.append("." * 55)
            lines_l.append(f"  Total Kewajiban Jangka Panjang:{format_rupiah(float(liabs.get('total_long_term_liabilities') or 0.0)):>24}\n")

        lines_l.append(f"TOTAL KEWAJIBAN:{format_rupiah(float(liabs.get('total_liabilities') or 0.0)):>39}\n")

        lines_l.append("EKUITAS (MODAL PEMILIK):")
        lines_l.append("-" * 55)
        for item in eq_items:
            net_amt = float(item.get("net_amount") if item.get("net_amount") is not None else (item.get("amount") or 0.0))
            name_s = str(item.get("name") or "-")
            lines_l.append(f"  {str(item.get('code') or '-'):<6} {name_s:<32} {format_rupiah(net_amt):>14}")
        lines_l.append("." * 55)
        lines_l.append(f"TOTAL EKUITAS:{format_rupiah(float(equity.get('total_equity') or 0.0)):>41}\n")

        lines_l.append("=" * 55)
        lines_l.append(f"TOTAL KEWAJIBAN & EKUITAS:{format_rupiah(float(bs.get('total_liabilities_and_equity') or 0.0)):>28}")
        lines_l.append("=" * 55)

        self._set_text_readonly(self.txt_bs_liab_eq, "\n".join(lines_l))

    def _render_income_statement(self):
        pnl = self.report_data.get("income_statement")
        if not pnl:
            return

        s_str = pnl.get("start_date", "")
        e_str = pnl.get("end_date", "")
        self.lbl_is_summary.configure(text=f"Laporan Laba Rugi Komprehensif Periode {s_str} s/d {e_str}")

        is_estimated = pnl.get("is_costing_estimated", False)
        cutover_date = pnl.get("costing_cutover_date")
        cutover_str = cutover_date.strftime("%d/%m/%Y") if hasattr(cutover_date, "strftime") else str(cutover_date or "")

        if is_estimated:
            self.badge_is_estimated.pack(side="right", padx=(SP_8, SP_0))
            self.lbl_banner_is_estimated.configure(
                text=f"PERINGATAN ESTIMASI HPP & LABA KOTOR:\n"
                     f"Periode laporan mencakup transaksi sebelum implementasi sistem Moving Average Costing ({cutover_str}). "
                     f"Nilai HPP dan Laba Kotor untuk transaksi historis dihitung menggunakan estimasi harga beli saat migrasi bootstrap."
            )
            self.banner_is_estimated.pack(fill="x", padx=SP_8, pady=(SP_0, SP_6), before=self.card_is)
        else:
            self.badge_is_estimated.pack_forget()
            self.banner_is_estimated.pack_forget()

        lines = []
        pending_cnt = int(pnl.get("pending_eod_count", 0) or 0)
        if pending_cnt > 0:
            pending_amt = float(pnl.get("pending_eod_sales", 0.0) or 0.0)
            lines.append("!" * 65)
            lines.append(f"[INFO: {pending_cnt} TRANSAKSI ({format_rupiah(pending_amt)}) BELUM TUTUP HARI (EOD)]")
            lines.append("   Penjualan POS & kas shift baru masuk Buku Besar (GL) setelah Tutup Hari.")
            lines.append("!" * 65 + "\n")
        if is_estimated:
            lines.append("=" * 65)
            lines.append(f"[CATATAN ESTIMASI HPP - TRANSAKSI HISTORIS SEBELUM {cutover_str}]")
            lines.append("   Nilai HPP dan Laba Kotor transaksi sebelum tanggal cutover dihitung")
            lines.append("   menggunakan estimasi harga beli master produk saat migrasi sistem.")
            lines.append("=" * 65 + "\n")

        gross_sales = float(pnl.get("gross_sales") or 0.0)
        deductions = pnl.get("sales_deductions") or {}
        net_sales = float(pnl.get("net_sales") or 0.0)
        cogs = float(pnl.get("cogs") or 0.0)
        gross_profit = float(pnl.get("gross_profit") or 0.0)
        op_expenses = pnl.get("operating_expenses") or {}
        op_income = float(pnl.get("operating_income") or 0.0)
        other_inc = pnl.get("other_income") or {}
        other_exp = pnl.get("other_expenses") or {}
        net_income = float(pnl.get("net_income") or 0.0)

        lines.append("I. PENDAPATAN USAHA")
        lines.append("-" * 65)
        lines.append(f"  Penjualan Bruto (4101):{format_rupiah(gross_sales):>40}")
        lines.append("  Dikurangi Potongan & Retur Penjualan:")
        lines.append(f"    - Retur Penjualan (4102):{format_rupiah(float(deductions.get('sales_returns') or 0.0)):>36}")
        lines.append(f"    - Diskon Penjualan (4103):{format_rupiah(float(deductions.get('sales_discounts') or 0.0)):>35}")
        lines.append(f"    - Potongan Harga (4104):{format_rupiah(float(deductions.get('sales_allowance') or 0.0)):>37}")
        lines.append("." * 65)
        lines.append(f"  PENDAPATAN USAHA NETTO:{format_rupiah(net_sales):>39}\n")

        hpp_header = "II. HARGA POKOK PENJUALAN (HPP)" + (" [ESTIMASI HISTORIS]" if is_estimated else "")
        lines.append(hpp_header)
        lines.append("-" * 65)
        lines.append(f"  Harga Pokok Penjualan (5101):{format_rupiah(cogs):>34}")
        lines.append("=" * 65)
        gross_label = "  LABA KOTOR (GROSS PROFIT):"
        if is_estimated:
            lines.append(f"{gross_label}{format_rupiah(gross_profit):>34} *\n")
        else:
            lines.append(f"{gross_label}{format_rupiah(gross_profit):>36}\n")

        lines.append("III. BEBAN OPERASIONAL USAHA")
        lines.append("-" * 65)
        for item in op_expenses.get("items", []):
            name_s = str(item.get("name") or "-")
            lines.append(f"  {item.get('code') or '-'} - {name_s:<32} {format_rupiah(float(item.get('amount') or 0.0)):>20}")
        lines.append("." * 65)
        lines.append(f"  Total Beban Usaha:{format_rupiah(float(op_expenses.get('total') or 0.0)):>44}\n")

        lines.append("=" * 65)
        lines.append(f"  LABA USAHA (OPERATING INCOME):{format_rupiah(op_income):>33}\n")

        lines.append("IV. PENDAPATAN & (BEBAN) LAIN-LAIN")
        lines.append("-" * 65)
        lines.append(f"  Pendapatan Lain-lain (4201, 4202):{format_rupiah(float(other_inc.get('total') or 0.0)):>30}")
        lines.append(f"  Beban Lain-lain (6104, 6201):{format_rupiah(float(other_exp.get('total') or 0.0)):>34}")
        lines.append("=" * 65)
        lines.append(f"  LABA / (RUGI) BERSIH TAHUN BERJALAN:{format_rupiah(net_income):>27}")
        lines.append("=" * 65)

        if is_estimated:
            lines.append("")
            lines.append("  * Catatan: HPP dan Laba Kotor sebagian/seluruhnya mencakup transaksi historis")
            lines.append(f"    sebelum tanggal aktivasi costing ({cutover_str}) berbasis estimasi bootstrap.")

        self._set_text_readonly(self.txt_is, "\n".join(lines))

    def _render_equity(self):
        eq = self.report_data.get("equity")
        if not eq:
            return

        year = eq.get("year", today_wib().year)
        self.lbl_eq_summary.configure(text=f"Laporan Perubahan Ekuitas Pemilik Tahun {year}")

        beg_eq = float(eq.get("beginning_equity") or 0.0)
        add_cap = float(eq.get("additional_capital") or 0.0)
        net_inc = float(eq.get("net_income") or 0.0)
        draws = float(eq.get("withdrawals") or 0.0)
        end_eq = float(eq.get("ending_equity") or 0.0)

        lines = []
        lines.append(f"LAPORAN PERUBAHAN EKUITAS PEMILIK — TAHUN {year}")
        lines.append("=" * 65)
        lines.append(f"1. Modal Awal Pemilik (per 1 Januari {year}):{format_rupiah(beg_eq):>27}")
        lines.append(f"2. (+) Tambahan Setoran Modal Tahun Berjalan:{format_rupiah(add_cap):>25}")
        lines.append(f"3. (+/-) Laba / (Rugi) Bersih Tahun Berjalan:{format_rupiah(net_inc):>24}")
        lines.append(f"4. (-) Pengambilan Prive / Bagi Laba Pemilik:{format_rupiah(-draws):>25}")
        lines.append("=" * 65)
        lines.append(f"5. MODAL AKHIR PEMILIK (per 31 Desember {year}):{format_rupiah(end_eq):>22}")
        lines.append("=" * 65)
        lines.append("\nCatatan Invarian:")
        lines.append("• Modal Akhir WAJIB sama persis dengan Total Ekuitas pada Neraca per 31 Desember.")
        lines.append("• Akun Prive (3401) dan Pembagian Laba (3402) diperhitungkan sebagai pengurang modal.")

        self._set_text_readonly(self.txt_eq, "\n".join(lines))

    def _render_cash_flow(self):
        cf = self.report_data.get("cash_flow")
        if not cf:
            return

        s_str = cf.get("start_date", "")
        e_str = cf.get("end_date", "")
        self.lbl_cf_summary.configure(text=f"Laporan Arus Kas (Metode Langsung) Periode {s_str} s/d {e_str}")

        beg_cash = float(cf.get("beginning_cash") or 0.0)
        op = cf.get("operating_activities") or {}
        inv = cf.get("investing_activities") or {}
        fin = cf.get("financing_activities") or {}
        net_change = float(cf.get("net_change_in_cash") or 0.0)
        end_cash = float(cf.get("ending_cash") or 0.0)

        lines = []
        lines.append(f"SALDO KAS & SETARA KAS AWAL PERIODE:{format_rupiah(beg_cash):>28}\n")

        lines.append("I. ARUS KAS DARI AKTIVITAS OPERASI")
        lines.append("-" * 65)
        lines.append(f"  Penerimaan Kas dari Pelanggan (Penjualan / AR):{format_rupiah(float(op.get('cash_from_sales') or 0.0)):>17}")
        lines.append(f"  Pembayaran Kas ke Pemasok & Persediaan (AP/PB):{format_rupiah(-float(op.get('cash_for_suppliers') or 0.0)):>17}")
        lines.append(f"  Pengembalian Kas Retur Penjualan:{format_rupiah(-float(op.get('cash_for_refunds') or 0.0)):>30}")
        lines.append(f"  Pengeluaran Kas Operasional & Beban Usaha:{format_rupiah(-float(op.get('cash_for_operations') or 0.0)):>22}")
        lines.append("." * 65)
        lines.append(f"  Arus Kas Bersih dari Aktivitas Operasi:{format_rupiah(float(op.get('net_cash') or 0.0)):>24}\n")

        lines.append("II. ARUS KAS DARI AKTIVITAS INVESTASI")
        lines.append("-" * 65)
        lines.append(f"  Perolehan / Pembelian Peralatan & Aset Tetap:{format_rupiah(-float(inv.get('equipment_purchase') or 0.0)):>18}")
        lines.append("." * 65)
        lines.append(f"  Arus Kas Bersih dari Aktivitas Investasi:{format_rupiah(float(inv.get('net_cash') or 0.0)):>23}\n")

        lines.append("III. ARUS KAS DARI AKTIVITAS PENDANAAN")
        lines.append("-" * 65)
        lines.append(f"  Setoran Modal / Prive / Pinjaman Bank:{format_rupiah(float(fin.get('net_cash') or 0.0)):>26}")
        lines.append("." * 65)
        lines.append(f"  Arus Kas Bersih dari Aktivitas Pendanaan:{format_rupiah(float(fin.get('net_cash') or 0.0)):>23}\n")

        lines.append("=" * 65)
        lines.append(f"KENAIKAN / (PENURUNAN) BERSIH KAS:{format_rupiah(net_change):>30}")
        lines.append(f"SALDO KAS & SETARA KAS AKHIR PERIODE:{format_rupiah(end_cash):>27}")
        lines.append("=" * 65)

        self._set_text_readonly(self.txt_cf, "\n".join(lines))

    def _render_trial_balance(self):
        tb = self.report_data.get("trial_balance")
        if not tb:
            return

        self.tree_tb.delete(*self.tree_tb.get_children())

        is_bal = tb.get("is_balanced", False)
        tot_d_mut = float(tb.get("total_debit_mutation") or 0.0)
        tot_c_mut = float(tb.get("total_credit_mutation") or 0.0)
        status_txt = "SEIMBANG" if is_bal else "TIDAK SEIMBANG"
        self.lbl_tb_summary.configure(
            text=f"Neraca Saldo per {tb.get('as_of_date')} — Status: {status_txt} (ΣD: {format_rupiah(tot_d_mut)} == ΣK: {format_rupiah(tot_c_mut)})"
        )

        # shortcut: Neraca Saldo menampilkan rekap saldo per akun CoA (~50-100 baris tetap), tidak membutuhkan paginasi tabel; untuk rincian mutasi gunakan Buku Besar / Jurnal Umum
        rows = tb.get("rows", [])
        for idx, r in enumerate(rows):
            tag = get_zebra_tag(idx)
            deb_m = float(r.get("debit_mutation") or 0.0)
            cred_m = float(r.get("credit_mutation") or 0.0)
            end_d = float(r.get("ending_debit") or 0.0)
            end_c = float(r.get("ending_credit") or 0.0)

            self.tree_tb.insert(
                "", "end", iid=str(r.get("code")),
                values=(
                    r.get("code"),
                    r.get("name"),
                    r.get("account_type"),
                    r.get("normal_balance"),
                    format_rupiah(deb_m) if abs(deb_m) > 0.005 else "-",
                    format_rupiah(cred_m) if abs(cred_m) > 0.005 else "-",
                    format_rupiah(end_d) if abs(end_d) > 0.005 else "-",
                    format_rupiah(end_c) if abs(end_c) > 0.005 else "-"
                ),
                tags=(tag,)
            )

        sync_tree_empty_state(
            self.tree_tb,
            title='Belum ada data neraca saldo',
            subtitle='Pilih periode lain atau klik Muat Ulang untuk memperbarui.',
            action_text='Muat Ulang',
            on_action=self.load_data,
        )

    def _render_notes(self):
        nt = self.report_data.get("notes")
        if not nt:
            return

        lines = []
        lines.append("CATATAN ATAS LAPORAN KEUANGAN (CALK)")
        lines.append("=" * 65)

        # 1. Kebijakan
        pol = nt.get("policies") or {}
        lines.append("1. KEBIJAKAN AKUNTANSI SIGNIFIKAN:")
        lines.append(f"   • Standar Penyusunan : {pol.get('accounting_standard', pol.get('standard', 'Standar Akuntansi Ritel'))}")
        lines.append(f"   • Metode Valuasi HPP : {pol.get('costing_method', 'Moving Average')}")
        cutover_note = nt.get("costing_bootstrap_note") or pol.get("costing_bootstrap_note")
        if cutover_note:
            lines.append(f"   • Transisi Costing   : {cutover_note}")
        lines.append(f"   • Sistem Inventaris  : {pol.get('inventory_system', 'Perpetual')}")
        lines.append(f"   • Pengakuan Omset    : {pol.get('revenue_recognition', 'Akrual Ritel')}\n")

        # 2. Rincian Akun Material (sesuaikan dengan skema financial_report_service)
        lines.append("2. RINCIAN AKUN MATERIAL:")
        cash = nt.get("cash_and_equivalents") or {}
        cash_items = cash.get("items") if cash.get("items") is not None else (cash.get("details") or [])
        lines.append(f"   A. Kas & Setara Kas (Total: {format_rupiah(float(cash.get('total') or 0.0))})")
        for item in cash_items:
            lines.append(f"      - {item.get('code') or '-'} {item.get('name') or '-'}: {format_rupiah(float(item.get('balance') or 0.0))}")

        ap = nt.get("accounts_payable") or {}
        ap_amt = float(ap.get("total_amount") if ap.get("total_amount") is not None else (ap.get("total_outstanding") or 0.0))
        ap_open = int(ap.get("open_invoices_count") if ap.get("open_invoices_count") is not None else (ap.get("count_open") or 0))
        lines.append(f"\n   B. Utang Usaha (Total: {format_rupiah(ap_amt)})")
        lines.append(f"      - Faktur Belum Lunas: {ap_open} dokumen")

        ar = nt.get("accounts_receivable") or {}
        ar_amt = float(ar.get("total_amount") if ar.get("total_amount") is not None else (ar.get("total_outstanding") or 0.0))
        ar_open = int(ar.get("open_invoices_count") if ar.get("open_invoices_count") is not None else (ar.get("count_open") or 0))
        lines.append(f"\n   C. Piutang Usaha (Total: {format_rupiah(ar_amt)})")
        lines.append(f"      - Faktur Belum Lunas: {ar_open} dokumen")

        inv = nt.get("inventory_valuation") or {}
        inv_amt = float(inv.get("gl_inventory_balance") if inv.get("gl_inventory_balance") is not None else (inv.get("total_cost_value") or 0.0))
        lines.append(f"\n   D. Nilai Persediaan Akhir: {format_rupiah(inv_amt)}")

        # 3. Jurnal Koreksi
        adjs = nt.get("adjustments_and_corrections") or []
        lines.append(f"\n3. JURNAL KOREKSI & PENYESUAIAN ({len(adjs)} transaksi tercatat):")
        if adjs:
            for j in adjs[:10]:
                adj_amt = float(j.get("amount") if j.get("amount") is not None else (j.get("total_debit") or 0.0))
                lines.append(f"   • {j.get('entry_no')} ({j.get('entry_date')}): {j.get('description') or '-'} [D=K {format_rupiah(adj_amt)}]")
        else:
            lines.append("   - Tidak ada jurnal penyesuaian khusus pada periode ini.")

        # 4. Integritas
        integ = nt.get("integrity_checks") or {}
        lines.append("\n4. HASIL UJI INTEGRITAS LAPORAN:")
        lines.append(f"   • Keseimbangan Neraca (A = L + E)  : {'Lolos (Seimbang)' if integ.get('balance_sheet_balanced') else 'Terdapat Selisih'}")
        lines.append(f"   • Selisih Neraca                   : {format_rupiah(float(integ.get('balance_sheet_discrepancy') or 0.0))}")
        if "cash_flow_reconciled" in integ:
            lines.append(f"   • Rekonsiliasi Arus Kas == Kas     : {'Lolos' if integ.get('cash_flow_reconciled') else 'Terdapat Selisih'}")
        if "equity_reconciled" in integ:
            lines.append(f"   • Rekonsiliasi Ekuitas == Neraca   : {'Lolos' if integ.get('equity_reconciled') else 'Terdapat Selisih'}")

        self._set_text_readonly(self.txt_notes, "\n".join(lines))

    # -------------------------------------------------------------------------
    # EXPORT XLSX & PRINT HTML
    # -------------------------------------------------------------------------
    def _export_xlsx(self):
        if not HAS_OPENPYXL:
            messagebox.showerror("Error", "Modul 'openpyxl' belum terpasang di sistem python!", parent=self)
            return

        filepath = filedialog.asksaveasfilename(
            parent=self,
            title="Simpan Laporan Keuangan ke Excel",
            defaultextension=".xlsx",
            filetypes=[("Excel Files", "*.xlsx")],
            initialfile=f"Laporan_Keuangan_{today_wib().strftime('%Y%m%d')}.xlsx"
        )
        if not filepath:
            return
        report_data = dict(self.report_data or {})

        def _bg_task():
            openpyxl, *_ = load_openpyxl()
            wb = openpyxl.Workbook()
            # 1. Sheet Neraca
            ws_bs = wb.active
            ws_bs.title = "Neraca"
            ws_bs.append(["LAPORAN POSISI KEUANGAN (NERACA)"])
            ws_bs.append(["Aset (Aktiva)", "Jumlah (Rp)", "", "Kewajiban & Ekuitas (Pasiva)", "Jumlah (Rp)"])

            bs = report_data.get("balance_sheet") or {}
            assets = bs.get("assets", {})
            liabs = bs.get("liabilities", {})
            eq = bs.get("equity", {})

            row_a = [f"{i['code']} - {i['name']}" for i in assets.get("current_assets", []) + assets.get("fixed_assets", [])]
            val_a = [float(i.get('net_amount', i.get('amount', 0.0))) for i in assets.get("current_assets", []) + assets.get("fixed_assets", [])]

            row_l = [f"{i['code']} - {i['name']}" for i in liabs.get("current_liabilities", []) + liabs.get("long_term_liabilities", []) + eq.get("items", [])]
            val_l = [float(i.get('net_amount', i.get('amount', 0.0))) for i in liabs.get("current_liabilities", []) + liabs.get("long_term_liabilities", []) + eq.get("items", [])]

            max_len = max(len(row_a), len(row_l))
            for i in range(max_len):
                na = row_a[i] if i < len(row_a) else ""
                va = val_a[i] if i < len(val_a) else ""
                nl = row_l[i] if i < len(row_l) else ""
                vl = val_l[i] if i < len(val_l) else ""
                ws_bs.append(sanitize_excel_row([na, va, "", nl, vl]))

            ws_bs.append(["TOTAL ASET", float(assets.get("total_assets", 0.0)), "", "TOTAL PASIVA", float(bs.get("total_liabilities_and_equity", 0.0))])

            # 2. Sheet Laba Rugi
            ws_is = wb.create_sheet("Laba Rugi")
            pnl = report_data.get("income_statement") or {}
            ws_is.append(["LAPORAN LABA RUGI KOMPREHENSIF"])
            ws_is.append(["Komponen", "Nilai (Rp)"])
            ws_is.append(["Penjualan Bruto", float(pnl.get("gross_sales", 0.0))])
            ws_is.append(["Penjualan Netto", float(pnl.get("net_sales", 0.0))])
            is_est = pnl.get("is_costing_estimated", False)
            hpp_label = "Harga Pokok Penjualan (HPP) [Estimasi Historis]" if is_est else "Harga Pokok Penjualan (HPP)"
            ws_is.append(sanitize_excel_row([hpp_label, float(pnl.get("cogs", 0.0))]))
            ws_is.append(["Laba Kotor (Gross Profit)", float(pnl.get("gross_profit", 0.0))])
            ws_is.append(["Beban Usaha", float(pnl.get("operating_expenses", {}).get("total", 0.0))])
            ws_is.append(["Laba Usaha (Operasional)", float(pnl.get("operating_income", 0.0))])
            ws_is.append(["Laba / (Rugi) Bersih", float(pnl.get("net_income", 0.0))])

            if is_est:
                c_date = pnl.get("costing_cutover_date", "")
                c_str = c_date.strftime("%d/%m/%Y") if hasattr(c_date, "strftime") else str(c_date or "")
                ws_is.append([])
                ws_is.append(sanitize_excel_row(["* Catatan: Periode mencakup transaksi sebelum aktivasi costing (" + c_str + "). HPP historis dihitung dari estimasi harga beli master saat migrasi bootstrap."]))

            pend_cnt = int(pnl.get("pending_eod_count") or 0)
            pend_amt = float(pnl.get("pending_eod_sales") or 0.0)
            if pend_cnt > 0:
                ws_is.append([f"* Catatan: Periode mencakup {pend_cnt} transaksi kasir yang belum Tutup Hari / EOD (total Rp {pend_amt:,.0f})."])

            # 3. Sheet Arus Kas
            ws_cf = wb.create_sheet("Arus Kas")
            cf = report_data.get("cash_flow") or {}
            ws_cf.append(["LAPORAN ARUS KAS (METODE LANGSUNG)"])
            ws_cf.append(["Aktivitas", "Nilai (Rp)"])
            ws_cf.append(["Saldo Kas Awal", float(cf.get("beginning_cash", 0.0))])
            ws_cf.append(["Arus Kas Aktivitas Operasi", float(cf.get("operating_activities", {}).get("net_cash", 0.0))])
            ws_cf.append(["Arus Kas Aktivitas Investasi", float(cf.get("investing_activities", {}).get("net_cash", 0.0))])
            ws_cf.append(["Arus Kas Aktivitas Pendanaan", float(cf.get("financing_activities", {}).get("net_cash", 0.0))])
            ws_cf.append(["Kenaikan / Penurunan Bersih Kas", float(cf.get("net_change_in_cash", 0.0))])
            ws_cf.append(["Saldo Kas Akhir", float(cf.get("ending_cash", 0.0))])

            wb.save(filepath)
            return filepath

        def _on_done(res):
            if not self.winfo_exists():
                return
            if res:
                messagebox.showinfo("Berhasil", f"Laporan keuangan berhasil diekspor ke:\n{res}", parent=self)

        def _on_error(err):
            if not self.winfo_exists():
                return
            logger.error(f"Gagal ekspor XLSX laporan keuangan: {err}", exc_info=True)
            messagebox.showerror("Gagal", f"Terjadi kesalahan saat ekspor XLSX: {err}", parent=self)

        run_in_background(_bg_task, on_done=_on_done, on_error=_on_error, root=self)

    def _print_html(self):
        """Mencetak dokumen resmi laporan keuangan via HTML printer browser."""
        receipts_dir = get_receipts_dir()
        filename = os.path.join(receipts_dir, "laporan_keuangan_preview.html")

        store_val = self.cb_store.get()
        bs = self.report_data.get("balance_sheet") or {}
        pnl = self.report_data.get("income_statement") or {}
        cf = self.report_data.get("cash_flow") or {}

        is_est = pnl.get("is_costing_estimated", False)
        c_date = pnl.get("costing_cutover_date", "")
        c_str = c_date.strftime("%d/%m/%Y") if hasattr(c_date, "strftime") else str(c_date or "")
        esc_c_str = html.escape(c_str)
        esc_store_val = html.escape(str(store_val))
        printed_at = now_wib().strftime("%d-%m-%Y %H:%M WIB")
        est_banner_html = f"""
    <div style="background:{BG_WARNING}; border:1px solid {BORDER_WARNING_LIGHT}; border-left:4px solid {COLOR_WARNING}; padding:8px 12px; margin-bottom:12px; font-size:9.5pt; color:{TEXT_WARNING}; border-radius:4px;">
        <strong>⚠️ Catatan Transisi Costing (MIG-127):</strong> Periode laporan mencakup transaksi sebelum tanggal aktivasi costing ({esc_c_str}). Nilai HPP dan Laba Kotor untuk transaksi historis disajikan berdasarkan estimasi harga beli saat migrasi bootstrap.
    </div>
        """ if is_est else ""
        est_tag_html = f" <span style='color:{COLOR_WARNING}; font-size:8.5pt; font-weight:normal;'>[Estimasi Historis]</span>" if is_est else ""
        pending_eod_count = int(pnl.get("pending_eod_count") or 0)
        pending_eod_banner_html = f"""
    <div style="background:{BG_WARNING}; border:1px solid {BORDER_WARNING_LIGHT}; border-left:4px solid {COLOR_WARNING}; padding:8px 12px; margin-bottom:12px; font-size:9.5pt; color:{TEXT_WARNING}; border-radius:4px;">
        <strong>⚠️ Catatan Tutup Hari (EOD):</strong> Terdapat {pending_eod_count} tanggal transaksi pada periode ini yang belum diselesaikan EOD-nya. Angka HPP dan penjualan belum mencerminkan jurnal penutup harian untuk tanggal tersebut.
    </div>
        """ if pending_eod_count > 0 else ""

        html_content = f"""<!DOCTYPE html>
<html lang="id">
<head>
<meta charset="UTF-8">
<title>Laporan Keuangan Tokoku</title>
<style>
    @page {{ size: A4 portrait; margin: 12mm; }}
    body {{ font-family: '{FONT_NAME}', Tahoma, Arial, sans-serif; font-size: 11pt; color: {TEXT_PRIMARY}; margin: 0; padding: 12px; }}
    h1 {{ text-align: center; margin: 0; font-size: 16pt; text-transform: uppercase; color: {BG_SIDEBAR_TEAL}; }}
    h2 {{ text-align: center; margin: 4px 0 16px 0; font-size: 12pt; color: {TEXT_MUTED}; }}
    .meta {{ display: flex; justify-content: space-between; border-bottom: 2px solid {BORDER_DEFAULT}; padding-bottom: 8px; margin-bottom: 16px; font-size: 10pt; }}
    table {{ width: 100%; border-collapse: collapse; margin-bottom: 20px; }}
    th, td {{ padding: 6px 8px; font-size: 10pt; border-bottom: 1px solid {BORDER_DEFAULT}; }}
    th {{ background: {BG_ROW_EVEN}; text-align: left; font-weight: 600; border-top: 1px solid {BORDER_DEFAULT}; border-bottom: 2px solid {TEXT_PRIMARY}; }}
    .amount {{ text-align: right; font-variant-numeric: tabular-nums; }}
    .bold {{ font-weight: bold; }}
    .section-title {{ background: {BG_APP_CANVAS}; font-weight: bold; text-transform: uppercase; font-size: 10pt; }}
    .footer-sign {{ margin-top: 40px; display: flex; justify-content: space-between; text-align: center; }}
    .sign-box {{ width: 200px; }}
    .sign-line {{ margin-top: 60px; border-top: 1px solid {BORDER_DEFAULT}; }}
</style>
<script>window.onload = function() {{ window.print(); }};</script>
</head>
<body>
    <h1>TOKOKU RETAIL SYSTEM</h1>
    <h2>LAPORAN KEUANGAN & PEMBUKUAN RESMI</h2>
    <div class="meta">
        <div><strong>Unit Toko:</strong> {esc_store_val}</div>
        <div><strong>Tanggal Cetak:</strong> {printed_at}</div>
    </div>

    <!-- NERACA RINGKAS -->
    <h3 style="margin-bottom: 6px;">1. LAPORAN POSISI KEUANGAN (NERACA)</h3>
    <table>
        <thead>
            <tr><th>Pos Akun</th><th class="amount">Jumlah (Rp)</th></tr>
        </thead>
        <tbody>
            <tr class="section-title"><td colspan="2">ASET</td></tr>
            <tr><td>Total Aset Lancar</td><td class="amount">{format_rupiah(float((bs.get('assets') or {}).get('total_current_assets') or 0.0))}</td></tr>
            <tr><td>Total Aset Tetap Neto</td><td class="amount">{format_rupiah(float((bs.get('assets') or {}).get('total_fixed_assets') or 0.0))}</td></tr>
            <tr class="bold" style="background:{BG_ROW_EVEN};"><td>TOTAL ASET</td><td class="amount">{format_rupiah(float((bs.get('assets') or {}).get('total_assets') or 0.0))}</td></tr>
            
            <tr class="section-title"><td colspan="2">LIABILITAS & EKUITAS</td></tr>
            <tr><td>Total Kewajiban</td><td class="amount">{format_rupiah(float((bs.get('liabilities') or {}).get('total_liabilities') or 0.0))}</td></tr>
            <tr><td>Total Ekuitas Pemilik</td><td class="amount">{format_rupiah(float((bs.get('equity') or {}).get('total_equity') or 0.0))}</td></tr>
            <tr class="bold" style="background:{BG_ROW_EVEN};"><td>TOTAL KEWAJIBAN & EKUITAS</td><td class="amount">{format_rupiah(float(bs.get('total_liabilities_and_equity') or 0.0))}</td></tr>
        </tbody>
    </table>

    <!-- LABA RUGI -->
    <h3 style="margin-bottom: 6px;">2. LAPORAN LABA RUGI KOMPREHENSIF</h3>
    {est_banner_html}
    {pending_eod_banner_html}
    <table>
        <thead>
            <tr><th>Keterangan Komponen</th><th class="amount">Nilai (Rp)</th></tr>
        </thead>
        <tbody>
            <tr><td>Pendapatan Usaha Bruto</td><td class="amount">{format_rupiah(float(pnl.get('gross_sales') or 0.0))}</td></tr>
            <tr><td>Pendapatan Usaha Netto</td><td class="amount">{format_rupiah(float(pnl.get('net_sales') or 0.0))}</td></tr>
            <tr><td>Harga Pokok Penjualan (HPP Moving Average){est_tag_html}</td><td class="amount">{format_rupiah(float(pnl.get('cogs') or 0.0))}</td></tr>
            <tr class="bold"><td>Laba Kotor (Gross Profit)</td><td class="amount">{format_rupiah(float(pnl.get('gross_profit') or 0.0))}</td></tr>
            <tr><td>Total Beban Operasional Usaha</td><td class="amount">{format_rupiah(float((pnl.get('operating_expenses') or {}).get('total') or 0.0))}</td></tr>
            <tr><td>Laba Usaha (Operasional)</td><td class="amount">{format_rupiah(float(pnl.get('operating_income') or 0.0))}</td></tr>
            <tr class="bold" style="background:{BG_ROW_EVEN}; border-top:2px solid {TEXT_PRIMARY}; border-bottom:2px solid {TEXT_PRIMARY};">
                <td>LABA / (RUGI) BERSIH</td>
                <td class="amount">{format_rupiah(float(pnl.get('net_income') or 0.0))}</td>
            </tr>
        </tbody>
    </table>

    <!-- ARUS KAS -->
    <h3 style="margin-bottom: 6px;">3. LAPORAN ARUS KAS (METODE LANGSUNG)</h3>
    <table>
        <thead>
            <tr><th>Aktivitas Kas</th><th class="amount">Nilai (Rp)</th></tr>
        </thead>
        <tbody>
            <tr><td>Saldo Kas Awal</td><td class="amount">{format_rupiah(float(cf.get('beginning_cash') or 0.0))}</td></tr>
            <tr><td>Arus Kas Aktivitas Operasi</td><td class="amount">{format_rupiah(float((cf.get('operating_activities') or {}).get('net_cash') or 0.0))}</td></tr>
            <tr><td>Arus Kas Aktivitas Investasi</td><td class="amount">{format_rupiah(float((cf.get('investing_activities') or {}).get('net_cash') or 0.0))}</td></tr>
            <tr><td>Arus Kas Aktivitas Pendanaan</td><td class="amount">{format_rupiah(float((cf.get('financing_activities') or {}).get('net_cash') or 0.0))}</td></tr>
            <tr class="bold" style="background:{BG_ROW_EVEN};"><td>SALDO KAS AKHIR</td><td class="amount">{format_rupiah(float(cf.get('ending_cash') or 0.0))}</td></tr>
        </tbody>
    </table>

    <div class="footer-sign">
        <div class="sign-box">
            <div>Dipersiapkan Oleh,</div>
            <div class="sign-line">Bagian Akuntansi / Admin</div>
        </div>
        <div class="sign-box">
            <div>Disetujui Oleh,</div>
            <div class="sign-line">Pemilik / Direktur Toko</div>
        </div>
    </div>
</body>
</html>"""

        def _bg_write():
            with open(filename, "w", encoding="utf-8") as f:
                f.write(html_content)
            webbrowser.open(f"file:///{os.path.abspath(filename).replace(os.sep, '/')}")

        def _on_err(e):
            logger.error(f"Gagal mencetak HTML laporan keuangan: {e}", exc_info=True)
            if self.winfo_exists():
                messagebox.showerror("Gagal Cetak", f"Gagal membuka jendela cetak: {e}", parent=self)

        run_in_background(_bg_write, on_done=lambda _: None, on_error=_on_err, root=self)
