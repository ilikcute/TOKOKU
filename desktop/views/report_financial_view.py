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

import tkinter as tk
from tkinter import ttk, messagebox, filedialog
import customtkinter as ctk
import os
import webbrowser
from datetime import date, datetime
from decimal import Decimal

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
    BG_MODAL_HEADER, BG_MODAL_CANVAS,
    TEXT_PRIMARY, TEXT_SECONDARY, TEXT_MUTED, TEXT_ON_DARK, TEXT_WHITE,
    BORDER_DEFAULT, BORDER_FOCUS,
    COLOR_BLUE, COLOR_GREEN, COLOR_RED, COLOR_YELLOW, COLOR_PRIMARY, COLOR_CYAN, COLOR_PURPLE,
    BG_SUCCESS, BG_ERROR,
    FONT_NAME, FONT_TITLE, FONT_SUBTITLE, FONT_BOLD, FONT_REGULAR, FONT_SMALL,
    format_rupiah, center_window, set_window_icon, setup_treeview_zebra_striping, get_zebra_tag, scale_dpi
)
from desktop.spacing import SP_2, SP_4, SP_6, SP_8, SP_10, SP_12, SP_16, SP_20
from desktop.api_client import api_client, run_in_background
from desktop.config import client_config
from desktop.logger import get_logger
from desktop.views.datepicker_modal import DatePickerModal
from desktop.views.button_helper import create_btn_primary, create_btn_secondary, create_btn_success

logger = get_logger("tokoku.gui.report_financial")


class ReportFinancialView(ctk.CTkFrame):
    """Tampilan Layar 5 Laporan Keuangan Pokok & Catatan Berbasis General Ledger."""

    def __init__(self, parent, main_window):
        super().__init__(parent, fg_color=BG_MAIN)
        self.main_window = main_window

        self.stores_data = []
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

    def _build_ui(self):
        # 1. Header Card
        header_card = ctk.CTkFrame(self, fg_color=BG_MODAL_HEADER, corner_radius=0)
        header_card.pack(fill="x", padx=0, pady=0)

        ctk.CTkLabel(
            header_card,
            text="📊 LAPORAN KEUANGAN BACKOFFICE (FINANCIAL STATEMENTS)",
            font=ctk.CTkFont(family=FONT_NAME, size=16, weight="bold"),
            text_color=TEXT_WHITE
        ).pack(anchor="w", padx=SP_20, pady=(SP_12, SP_4))

        ctk.CTkLabel(
            header_card,
            text="Laporan murni bersumber dari Buku Besar GL (General Ledger). Menyajikan 5 Laporan Keuangan Pokok & Catatan Atas Laporan Keuangan (CALK) sesuai standar akuntansi ritel.",
            font=ctk.CTkFont(family=FONT_NAME, size=11),
            text_color="#CBD5E1"
        ).pack(anchor="w", padx=SP_20, pady=(0, SP_12))

        # 2. Control Toolbar
        toolbar = ctk.CTkFrame(self, fg_color=BG_SURFACE_CARD, corner_radius=8)
        toolbar.pack(fill="x", padx=SP_16, pady=SP_12)

        # Toko / Cabang
        ctk.CTkLabel(toolbar, text="Toko:", font=ctk.CTkFont(family=FONT_NAME, size=11, weight="bold"), text_color=TEXT_PRIMARY).pack(side="left", padx=(SP_12, SP_4), pady=SP_8)
        self.cb_store = ctk.CTkComboBox(toolbar, values=["Memuat..."], state="readonly", width=scale_dpi(210))
        self.cb_store.pack(side="left", padx=SP_4, pady=SP_8)

        # Cut-off Date (Neraca & Neraca Saldo)
        today = date.today()
        first_day = date(today.year, today.month, 1)

        ctk.CTkLabel(toolbar, text="Per Tanggal:", font=ctk.CTkFont(family=FONT_NAME, size=11, weight="bold"), text_color=TEXT_PRIMARY).pack(side="left", padx=(SP_12, SP_4), pady=SP_8)
        self.ent_as_of = ctk.CTkEntry(toolbar, width=scale_dpi(95), font=ctk.CTkFont(family=FONT_NAME, size=11))
        self.ent_as_of.insert(0, str(today))
        self.ent_as_of.pack(side="left", padx=2, pady=SP_8)
        create_btn_secondary(toolbar, text="📅", command=lambda: DatePickerModal(self, target_entry=self.ent_as_of, title="Pilih Tanggal Cut-Off"), width=scale_dpi(32)).pack(side="left", padx=(0, SP_12), pady=SP_8)

        # Rentang Tanggal (Laba Rugi & Arus Kas)
        ctk.CTkLabel(toolbar, text="Rentang LR/Kas:", font=ctk.CTkFont(family=FONT_NAME, size=11, weight="bold"), text_color=TEXT_PRIMARY).pack(side="left", padx=(0, SP_4), pady=SP_8)
        self.ent_start = ctk.CTkEntry(toolbar, width=scale_dpi(95), font=ctk.CTkFont(family=FONT_NAME, size=11))
        self.ent_start.insert(0, str(first_day))
        self.ent_start.pack(side="left", padx=2, pady=SP_8)
        create_btn_secondary(toolbar, text="📅", command=lambda: DatePickerModal(self, target_entry=self.ent_start, title="Pilih Tanggal Awal LR"), width=scale_dpi(32)).pack(side="left", padx=(0, SP_4), pady=SP_8)

        ctk.CTkLabel(toolbar, text="s/d", font=ctk.CTkFont(family=FONT_NAME, size=11), text_color=TEXT_MUTED).pack(side="left", padx=SP_2, pady=SP_8)
        self.ent_end = ctk.CTkEntry(toolbar, width=scale_dpi(95), font=ctk.CTkFont(family=FONT_NAME, size=11))
        self.ent_end.insert(0, str(today))
        self.ent_end.pack(side="left", padx=2, pady=SP_8)
        create_btn_secondary(toolbar, text="📅", command=lambda: DatePickerModal(self, target_entry=self.ent_end, title="Pilih Tanggal Akhir LR"), width=scale_dpi(32)).pack(side="left", padx=(0, SP_12), pady=SP_8)

        # Tahun Buku (Ekuitas & CALK)
        ctk.CTkLabel(toolbar, text="Tahun:", font=ctk.CTkFont(family=FONT_NAME, size=11, weight="bold"), text_color=TEXT_PRIMARY).pack(side="left", padx=(0, SP_4), pady=SP_8)
        self.sp_year = ctk.CTkComboBox(toolbar, values=[str(y) for y in range(today.year - 4, today.year + 4)], width=scale_dpi(80), state="readonly")
        self.sp_year.set(str(today.year))
        self.sp_year.pack(side="left", padx=(0, SP_12), pady=SP_8)

        # Action Buttons
        btn_box = ctk.CTkFrame(toolbar, fg_color="transparent")
        btn_box.pack(side="right", padx=SP_12, pady=SP_8)

        create_btn_primary(btn_box, text="🔄 Segarkan Laporan", command=self.load_data, width=scale_dpi(140)).pack(side="left", padx=SP_4)
        create_btn_success(btn_box, text="📥 Ekspor XLSX", command=self._export_xlsx, width=scale_dpi(110)).pack(side="left", padx=SP_4)
        create_btn_secondary(btn_box, text="🖨️ Cetak / PDF", command=self._print_html, width=scale_dpi(105)).pack(side="left", padx=SP_4)

        # 3. Tabview Container (5 Laporan + CALK)
        self.tabview = ctk.CTkTabview(self, fg_color=BG_SURFACE_CARD)
        self.tabview.pack(fill="both", expand=True, padx=SP_16, pady=(0, SP_16))

        self.tab_bs = self.tabview.add("🏛️ Neraca")
        self.tab_is = self.tabview.add("📈 Laba Rugi")
        self.tab_eq = self.tabview.add("🔄 Perubahan Ekuitas")
        self.tab_cf = self.tabview.add("💵 Arus Kas")
        self.tab_tb = self.tabview.add("⚖️ Neraca Saldo")
        self.tab_nt = self.tabview.add("📝 Catatan (CALK)")

        self._build_tab_balance_sheet()
        self._build_tab_income_statement()
        self._build_tab_equity()
        self._build_tab_cash_flow()
        self._build_tab_trial_balance()
        self._build_tab_notes()

    # -------------------------------------------------------------------------
    # TAB 1: NERACA (BALANCE SHEET)
    # -------------------------------------------------------------------------
    def _build_tab_balance_sheet(self):
        # Status Invarian Header
        self.lbl_bs_status = ctk.CTkLabel(
            self.tab_bs, text="⚪ Menunggu Data Neraca",
            font=ctk.CTkFont(family=FONT_NAME, size=13, weight="bold"),
            text_color=COLOR_BLUE
        )
        self.lbl_bs_status.pack(anchor="w", padx=SP_12, pady=(SP_6, SP_6))

        # Split 2 Kolom (Aset vs Liabilitas & Ekuitas)
        cols_frame = ctk.CTkFrame(self.tab_bs, fg_color="transparent")
        cols_frame.pack(fill="both", expand=True, padx=SP_8, pady=(0, SP_8))

        # Kolom Kiri: Aset
        left_card = ctk.CTkFrame(cols_frame, fg_color=BG_CARD, corner_radius=8)
        left_card.pack(side="left", fill="both", expand=True, padx=(0, SP_4))

        ctk.CTkLabel(left_card, text="🔷 ASET (AKTIVA)", font=ctk.CTkFont(family=FONT_NAME, size=13, weight="bold"), text_color=COLOR_BLUE).pack(anchor="w", padx=SP_12, pady=(SP_8, SP_4))
        self.txt_bs_assets = tk.Text(left_card, bg=BG_SURFACE, fg=TEXT_PRIMARY, font=(FONT_NAME, 10), relief="flat", padx=10, pady=10)
        self.txt_bs_assets.pack(fill="both", expand=True, padx=SP_8, pady=(0, SP_8))

        # Kolom Kanan: Liabilitas & Ekuitas
        right_card = ctk.CTkFrame(cols_frame, fg_color=BG_CARD, corner_radius=8)
        right_card.pack(side="right", fill="both", expand=True, padx=(SP_4, 0))

        ctk.CTkLabel(right_card, text="🔶 LIABILITAS & EKUITAS (PASIVA)", font=ctk.CTkFont(family=FONT_NAME, size=13, weight="bold"), text_color=COLOR_PRIMARY).pack(anchor="w", padx=SP_12, pady=(SP_8, SP_4))
        self.txt_bs_liab_eq = tk.Text(right_card, bg=BG_SURFACE, fg=TEXT_PRIMARY, font=(FONT_NAME, 10), relief="flat", padx=10, pady=10)
        self.txt_bs_liab_eq.pack(fill="both", expand=True, padx=SP_8, pady=(0, SP_8))

    # -------------------------------------------------------------------------
    # TAB 2: LABA RUGI (INCOME STATEMENT)
    # -------------------------------------------------------------------------
    # TAB 2: LABA RUGI (INCOME STATEMENT / P&L)
    # -------------------------------------------------------------------------
    def _build_tab_income_statement(self):
        hdr_frame = ctk.CTkFrame(self.tab_is, fg_color="transparent")
        hdr_frame.pack(fill="x", padx=SP_12, pady=(SP_6, SP_4))

        self.lbl_is_summary = ctk.CTkLabel(
            hdr_frame, text="📈 Ringkasan Laba Rugi Periode Berjalan",
            font=ctk.CTkFont(family=FONT_NAME, size=13, weight="bold"),
            text_color=COLOR_GREEN
        )
        self.lbl_is_summary.pack(side="left", anchor="w")

        # Badge peringatan estimasi HPP
        self.badge_is_estimated = ctk.CTkLabel(
            hdr_frame,
            text="⚠️ ESTIMASI HPP",
            font=ctk.CTkFont(family=FONT_NAME, size=10, weight="bold"),
            text_color="#FDE047",
            fg_color="#78350F",
            corner_radius=6,
            padx=8,
            pady=2
        )
        # Default tersembunyi
        self.badge_is_estimated.pack_forget()

        # Alert banner penjelas
        self.banner_is_estimated = ctk.CTkFrame(
            self.tab_is,
            fg_color="#3E2005",
            corner_radius=6,
            border_width=1,
            border_color="#B45309"
        )
        self.lbl_banner_is_estimated = ctk.CTkLabel(
            self.banner_is_estimated,
            text="",
            font=ctk.CTkFont(family=FONT_NAME, size=10),
            text_color="#FEF3C7",
            wraplength=760,
            justify="left"
        )
        self.lbl_banner_is_estimated.pack(fill="x", padx=10, pady=6)
        self.banner_is_estimated.pack_forget()

        self.card_is = ctk.CTkFrame(self.tab_is, fg_color=BG_CARD, corner_radius=8)
        self.card_is.pack(fill="both", expand=True, padx=SP_8, pady=(0, SP_8))

        self.txt_is = tk.Text(self.card_is, bg=BG_SURFACE, fg=TEXT_PRIMARY, font=(FONT_NAME, 10), relief="flat", padx=14, pady=12)
        self.txt_is.pack(fill="both", expand=True, padx=SP_8, pady=SP_8)

    # -------------------------------------------------------------------------
    # TAB 3: PERUBAHAN EKUITAS (STATEMENT OF CHANGES IN EQUITY)
    # -------------------------------------------------------------------------
    def _build_tab_equity(self):
        self.lbl_eq_summary = ctk.CTkLabel(
            self.tab_eq, text="🔄 Rollforward Perubahan Ekuitas Pemilik",
            font=ctk.CTkFont(family=FONT_NAME, size=13, weight="bold"),
            text_color=COLOR_CYAN
        )
        self.lbl_eq_summary.pack(anchor="w", padx=SP_12, pady=(SP_6, SP_6))

        card = ctk.CTkFrame(self.tab_eq, fg_color=BG_CARD, corner_radius=8)
        card.pack(fill="both", expand=True, padx=SP_8, pady=(0, SP_8))

        self.txt_eq = tk.Text(card, bg=BG_SURFACE, fg=TEXT_PRIMARY, font=(FONT_NAME, 11), relief="flat", padx=16, pady=14)
        self.txt_eq.pack(fill="both", expand=True, padx=SP_8, pady=SP_8)

    # -------------------------------------------------------------------------
    # TAB 4: ARUS KAS (CASH FLOW STATEMENT - METODE LANGSUNG)
    # -------------------------------------------------------------------------
    def _build_tab_cash_flow(self):
        self.lbl_cf_summary = ctk.CTkLabel(
            self.tab_cf, text="💵 Laporan Arus Kas (Metode Langsung)",
            font=ctk.CTkFont(family=FONT_NAME, size=13, weight="bold"),
            text_color=COLOR_GREEN
        )
        self.lbl_cf_summary.pack(anchor="w", padx=SP_12, pady=(SP_6, SP_6))

        card = ctk.CTkFrame(self.tab_cf, fg_color=BG_CARD, corner_radius=8)
        card.pack(fill="both", expand=True, padx=SP_8, pady=(0, SP_8))

        self.txt_cf = tk.Text(card, bg=BG_SURFACE, fg=TEXT_PRIMARY, font=(FONT_NAME, 10), relief="flat", padx=14, pady=12)
        self.txt_cf.pack(fill="both", expand=True, padx=SP_8, pady=SP_8)

    # -------------------------------------------------------------------------
    # TAB 5: NERACA SALDO (TRIAL BALANCE)
    # -------------------------------------------------------------------------
    def _build_tab_trial_balance(self):
        self.lbl_tb_summary = ctk.CTkLabel(
            self.tab_tb, text="⚖️ Neraca Saldo Seluruh Akun (Buku Besar)",
            font=ctk.CTkFont(family=FONT_NAME, size=13, weight="bold"),
            text_color=COLOR_BLUE
        )
        self.lbl_tb_summary.pack(anchor="w", padx=SP_12, pady=(SP_6, SP_6))

        card = ctk.CTkFrame(self.tab_tb, fg_color=BG_SURFACE_CARD, corner_radius=8)
        card.pack(fill="both", expand=True, padx=SP_8, pady=(0, SP_8))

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
        self.tree_tb.configure(yscrollcommand=scroll_y.set)
        self.tree_tb.pack(side="left", fill="both", expand=True, padx=(SP_4, 0), pady=SP_4)
        scroll_y.pack(side="right", fill="y", padx=(0, SP_4), pady=SP_4)

    # -------------------------------------------------------------------------
    # TAB 6: CATATAN ATAS LAPORAN KEUANGAN (CALK)
    # -------------------------------------------------------------------------
    def _build_tab_notes(self):
        self.lbl_nt_summary = ctk.CTkLabel(
            self.tab_nt, text="📝 Catatan Atas Laporan Keuangan (CALK) & Kebijakan Akuntansi",
            font=ctk.CTkFont(family=FONT_NAME, size=13, weight="bold"),
            text_color=COLOR_BLUE
        )
        self.lbl_nt_summary.pack(anchor="w", padx=SP_12, pady=(SP_6, SP_6))

        card = ctk.CTkFrame(self.tab_nt, fg_color=BG_CARD, corner_radius=8)
        card.pack(fill="both", expand=True, padx=SP_8, pady=(0, SP_8))

        self.txt_notes = tk.Text(card, bg=BG_SURFACE, fg=TEXT_PRIMARY, font=(FONT_NAME, 10), relief="flat", padx=14, pady=12)
        self.txt_notes.pack(fill="both", expand=True, padx=SP_8, pady=SP_8)

    # -------------------------------------------------------------------------
    # INITIALIZATION & DATA LOADING
    # -------------------------------------------------------------------------
    def _load_stores_and_init(self):
        def _fetch():
            return api_client.get_stores() or []

        def _on_done(stores, exc):
            if exc:
                logger.warning(f"Gagal memuat daftar toko: {exc}")
                stores = []

            self.stores_data = stores
            options = ["🌐 Konsolidasi (Semua Toko)"] + [f"{s.get('id')} - {s.get('name')}" for s in stores]
            self.cb_store.configure(values=options)

            cur_id = client_config.get("store_id", 1)
            for opt in options:
                if opt.startswith(f"{cur_id} -"):
                    self.cb_store.set(opt)
                    break
            else:
                self.cb_store.set(options[0])

            self.load_data()

        run_in_background(_fetch, on_done=_on_done, root=self)

    def _get_filter_params(self):
        store_val = self.cb_store.get()
        is_consolidated = "Konsolidasi" in store_val
        store_id = None if is_consolidated else int(store_val.split(" - ")[0])

        as_of = self.ent_as_of.get().strip() or str(date.today())
        start_date = self.ent_start.get().strip() or str(date(date.today().year, date.today().month, 1))
        end_date = self.ent_end.get().strip() or str(date.today())
        year = int(self.sp_year.get() or date.today().year)

        return store_id, is_consolidated, as_of, start_date, end_date, year

    def load_data(self):
        """Memuat seluruh data 5 laporan keuangan pokok + CALK secara asinkron."""
        store_id, consolidated, as_of, start_date, end_date, year = self._get_filter_params()

        def _fetch():
            bs = api_client.get_balance_sheet(store_id=store_id, as_of=as_of, consolidated=consolidated)
            pnl = api_client.get_income_statement(store_id=store_id, start_date=start_date, end_date=end_date, consolidated=consolidated)
            eq = api_client.get_equity_statement(store_id=store_id, year=year, consolidated=consolidated)
            cf = api_client.get_cash_flow_statement(store_id=store_id, start_date=start_date, end_date=end_date, consolidated=consolidated)
            tb = api_client.get_trial_balance(store_id=store_id, as_of=as_of)
            nt = api_client.get_financial_notes(store_id=store_id, year=year, consolidated=consolidated)
            return bs, pnl, eq, cf, tb, nt

        def _on_done(result, exc):
            if exc:
                messagebox.showerror("Error", f"Gagal menyusun laporan keuangan: {exc}", parent=self)
                return

            bs, pnl, eq, cf, tb, nt = result
            self.report_data["balance_sheet"] = bs
            self.report_data["income_statement"] = pnl
            self.report_data["equity"] = eq
            self.report_data["cash_flow"] = cf
            self.report_data["trial_balance"] = tb
            self.report_data["notes"] = nt

            self._render_balance_sheet()
            self._render_income_statement()
            self._render_equity()
            self._render_cash_flow()
            self._render_trial_balance()
            self._render_notes()

        run_in_background(_fetch, on_done=_on_done, root=self)

    # -------------------------------------------------------------------------
    # RENDERING METHODS
    # -------------------------------------------------------------------------
    def _render_balance_sheet(self):
        bs = self.report_data.get("balance_sheet")
        if not bs:
            return

        is_bal = bs.get("is_balanced", False)
        disc = float(bs.get("discrepancy", 0.0))
        as_of_str = bs.get("as_of_date", "")

        if is_bal:
            self.lbl_bs_status.configure(
                text=f"🟢 NERACA SEIMBANG: Total Aset == Total Liabilitas & Ekuitas (per {as_of_str})",
                text_color=COLOR_GREEN
            )
        else:
            self.lbl_bs_status.configure(
                text=f"🔴 NERACA TIDAK SEIMBANG! Selisih: {format_rupiah(disc)} (per {as_of_str})",
                text_color=COLOR_RED
            )

        # 1. Render Kolom Aset
        self.txt_bs_assets.delete("1.0", "end")
        assets = bs.get("assets", {})
        cur_assets = assets.get("current_assets", [])
        fix_assets = assets.get("fixed_assets", [])

        lines_a = []
        lines_a.append("ASET LANCAR:")
        lines_a.append("-" * 55)
        for item in cur_assets:
            net_amt = float(item.get("net_amount", item.get("amount", 0.0)))
            lines_a.append(f"  {item.get('code')} - {item.get('name'):<32} {format_rupiah(net_amt):>14}")
        lines_a.append("." * 55)
        lines_a.append(f"  Total Aset Lancar:{format_rupiah(float(assets.get('total_current_assets', 0.0))):>37}\n")

        lines_a.append("ASET TETAP (NETO):")
        lines_a.append("-" * 55)
        for item in fix_assets:
            net_amt = float(item.get("net_amount", item.get("amount", 0.0)))
            lines_a.append(f"  {item.get('code')} - {item.get('name'):<32} {format_rupiah(net_amt):>14}")
        lines_a.append("." * 55)
        lines_a.append(f"  Total Aset Tetap Neto:{format_rupiah(float(assets.get('total_fixed_assets', 0.0))):>33}\n")

        lines_a.append("=" * 55)
        lines_a.append(f"TOTAL ASET (AKTIVA):{format_rupiah(float(assets.get('total_assets', 0.0))):>35}")
        lines_a.append("=" * 55)

        self.txt_bs_assets.insert("1.0", "\n".join(lines_a))

        # 2. Render Kolom Liabilitas & Ekuitas
        self.txt_bs_liab_eq.delete("1.0", "end")
        liabs = bs.get("liabilities", {})
        equity = bs.get("equity", {})

        cur_liabs = liabs.get("current_liabilities", [])
        long_liabs = liabs.get("long_term_liabilities", [])
        eq_items = equity.get("items", [])

        lines_l = []
        lines_l.append("KEWAJIBAN JANGKA PENDEK:")
        lines_l.append("-" * 55)
        for item in cur_liabs:
            lines_l.append(f"  {item.get('code')} - {item.get('name'):<32} {format_rupiah(float(item.get('amount', 0.0))):>14}")
        lines_l.append("." * 55)
        lines_l.append(f"  Total Kewajiban Lancar:{format_rupiah(float(liabs.get('total_current_liabilities', 0.0))):>32}\n")

        if long_liabs:
            lines_l.append("KEWAJIBAN JANGKA PANJANG:")
            lines_l.append("-" * 55)
            for item in long_liabs:
                lines_l.append(f"  {item.get('code')} - {item.get('name'):<32} {format_rupiah(float(item.get('amount', 0.0))):>14}")
            lines_l.append("." * 55)
            lines_l.append(f"  Total Kewajiban Jangka Panjang:{format_rupiah(float(liabs.get('total_long_term_liabilities', 0.0))):>24}\n")

        lines_l.append(f"TOTAL KEWAJIBAN:{format_rupiah(float(liabs.get('total_liabilities', 0.0))):>39}\n")

        lines_l.append("EKUITAS (MODAL PEMILIK):")
        lines_l.append("-" * 55)
        for item in eq_items:
            net_amt = float(item.get("net_amount", item.get("amount", 0.0)))
            lines_l.append(f"  {item.get('code'):<6} {item.get('name'):<32} {format_rupiah(net_amt):>14}")
        lines_l.append("." * 55)
        lines_l.append(f"TOTAL EKUITAS:{format_rupiah(float(equity.get('total_equity', 0.0))):>41}\n")

        lines_l.append("=" * 55)
        lines_l.append(f"TOTAL KEWAJIBAN & EKUITAS:{format_rupiah(float(bs.get('total_liabilities_and_equity', 0.0))):>28}")
        lines_l.append("=" * 55)

        self.txt_bs_liab_eq.insert("1.0", "\n".join(lines_l))

    def _render_income_statement(self):
        pnl = self.report_data.get("income_statement")
        if not pnl:
            return

        s_str = pnl.get("start_date", "")
        e_str = pnl.get("end_date", "")
        self.lbl_is_summary.configure(text=f"📈 Laporan Laba Rugi Komprehensif Periode {s_str} s/d {e_str}")

        is_estimated = pnl.get("is_costing_estimated", False)
        cutover_date = pnl.get("costing_cutover_date")
        cutover_str = cutover_date.strftime("%d/%m/%Y") if hasattr(cutover_date, "strftime") else str(cutover_date or "")

        if is_estimated:
            self.badge_is_estimated.pack(side="right", padx=(8, 0))
            self.lbl_banner_is_estimated.configure(
                text=f"⚠️ PERINGATAN ESTIMASI HPP & LABA KOTOR:\n"
                     f"Periode laporan mencakup transaksi sebelum implementasi sistem Moving Average Costing ({cutover_str}). "
                     f"Nilai HPP dan Laba Kotor untuk transaksi historis dihitung menggunakan estimasi harga beli saat migrasi bootstrap."
            )
            self.banner_is_estimated.pack(fill="x", padx=SP_8, pady=(0, SP_6), before=self.card_is)
        else:
            self.badge_is_estimated.pack_forget()
            self.banner_is_estimated.pack_forget()

        lines = []
        if is_estimated:
            lines.append("=" * 65)
            lines.append(f"⚠️ [CATATAN ESTIMASI HPP - TRANSAKSI HISTORIS SEBELUM {cutover_str}]")
            lines.append("   Nilai HPP dan Laba Kotor transaksi sebelum tanggal cutover dihitung")
            lines.append("   menggunakan estimasi harga beli master produk saat migrasi sistem.")
            lines.append("=" * 65 + "\n")

        gross_sales = float(pnl.get("gross_sales", 0.0))
        deductions = pnl.get("sales_deductions", {})
        net_sales = float(pnl.get("net_sales", 0.0))
        cogs = float(pnl.get("cogs", 0.0))
        gross_profit = float(pnl.get("gross_profit", 0.0))
        op_expenses = pnl.get("operating_expenses", {})
        op_income = float(pnl.get("operating_income", 0.0))
        other_inc = pnl.get("other_income", {})
        other_exp = pnl.get("other_expenses", {})
        net_income = float(pnl.get("net_income", 0.0))

        lines.append("I. PENDAPATAN USAHA")
        lines.append("-" * 65)
        lines.append(f"  Penjualan Bruto (4101):{format_rupiah(gross_sales):>40}")
        lines.append("  Dikurangi Potongan & Retur Penjualan:")
        lines.append(f"    - Retur Penjualan (4102):{format_rupiah(float(deductions.get('sales_returns', 0.0))):>36}")
        lines.append(f"    - Diskon Penjualan (4103):{format_rupiah(float(deductions.get('sales_discounts', 0.0))):>35}")
        lines.append(f"    - Potongan Harga (4104):{format_rupiah(float(deductions.get('sales_allowance', 0.0))):>37}")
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
            lines.append(f"  {item.get('code')} - {item.get('name'):<32} {format_rupiah(float(item.get('amount', 0.0))):>20}")
        lines.append("." * 65)
        lines.append(f"  Total Beban Usaha:{format_rupiah(float(op_expenses.get('total', 0.0))):>44}\n")

        lines.append("=" * 65)
        lines.append(f"  LABA USAHA (OPERATING INCOME):{format_rupiah(op_income):>33}\n")

        lines.append("IV. PENDAPATAN & (BEBAN) LAIN-LAIN")
        lines.append("-" * 65)
        lines.append(f"  Pendapatan Lain-lain (4201, 4202):{format_rupiah(float(other_inc.get('total', 0.0))):>30}")
        lines.append(f"  Beban Lain-lain (6104, 6201):{format_rupiah(float(other_exp.get('total', 0.0))):>34}")
        lines.append("=" * 65)
        lines.append(f"  LABA / (RUGI) BERSIH TAHUN BERJALAN:{format_rupiah(net_income):>27}")
        lines.append("=" * 65)

        if is_estimated:
            lines.append("")
            lines.append("  * Catatan: HPP dan Laba Kotor sebagian/seluruhnya mencakup transaksi historis")
            lines.append(f"    sebelum tanggal aktivasi costing ({cutover_str}) berbasis estimasi bootstrap.")

        self.txt_is.delete("1.0", "end")
        self.txt_is.insert("1.0", "\n".join(lines))

    def _render_equity(self):
        eq = self.report_data.get("equity")
        if not eq:
            return

        year = eq.get("year", date.today().year)
        self.lbl_eq_summary.configure(text=f"🔄 Laporan Perubahan Ekuitas Pemilik Tahun {year}")

        beg_eq = float(eq.get("beginning_equity", 0.0))
        add_cap = float(eq.get("additional_capital", 0.0))
        net_inc = float(eq.get("net_income", 0.0))
        draws = float(eq.get("withdrawals", 0.0))
        end_eq = float(eq.get("ending_equity", 0.0))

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

        self.txt_eq.delete("1.0", "end")
        self.txt_eq.insert("1.0", "\n".join(lines))

    def _render_cash_flow(self):
        cf = self.report_data.get("cash_flow")
        if not cf:
            return

        s_str = cf.get("start_date", "")
        e_str = cf.get("end_date", "")
        self.lbl_cf_summary.configure(text=f"💵 Laporan Arus Kas (Metode Langsung) Periode {s_str} s/d {e_str}")

        beg_cash = float(cf.get("beginning_cash", 0.0))
        op = cf.get("operating_activities", {})
        inv = cf.get("investing_activities", {})
        fin = cf.get("financing_activities", {})
        net_change = float(cf.get("net_change_in_cash", 0.0))
        end_cash = float(cf.get("ending_cash", 0.0))

        lines = []
        lines.append(f"SALDO KAS & SETARA KAS AWAL PERIODE:{format_rupiah(beg_cash):>28}\n")

        lines.append("I. ARUS KAS DARI AKTIVITAS OPERASI")
        lines.append("-" * 65)
        lines.append(f"  Penerimaan Kas dari Pelanggan (Penjualan / AR):{format_rupiah(float(op.get('cash_from_sales', 0.0))):>17}")
        lines.append(f"  Pembayaran Kas ke Pemasok & Persediaan (AP/PB):{format_rupiah(-float(op.get('cash_for_suppliers', 0.0))):>17}")
        lines.append(f"  Pengembalian Kas Retur Penjualan:{format_rupiah(-float(op.get('cash_for_refunds', 0.0))):>30}")
        lines.append(f"  Pengeluaran Kas Operasional & Beban Usaha:{format_rupiah(-float(op.get('cash_for_operations', 0.0))):>22}")
        lines.append("." * 65)
        lines.append(f"  Arus Kas Bersih dari Aktivitas Operasi:{format_rupiah(float(op.get('net_cash', 0.0))):>24}\n")

        lines.append("II. ARUS KAS DARI AKTIVITAS INVESTASI")
        lines.append("-" * 65)
        lines.append(f"  Perolehan / Pembelian Peralatan & Aset Tetap:{format_rupiah(-float(inv.get('equipment_purchase', 0.0))):>18}")
        lines.append("." * 65)
        lines.append(f"  Arus Kas Bersih dari Aktivitas Investasi:{format_rupiah(float(inv.get('net_cash', 0.0))):>23}\n")

        lines.append("III. ARUS KAS DARI AKTIVITAS PENDANAAN")
        lines.append("-" * 65)
        lines.append(f"  Setoran Modal / Prive / Pinjaman Bank:{format_rupiah(float(fin.get('net_cash', 0.0))):>26}")
        lines.append("." * 65)
        lines.append(f"  Arus Kas Bersih dari Aktivitas Pendanaan:{format_rupiah(float(fin.get('net_cash', 0.0))):>23}\n")

        lines.append("=" * 65)
        lines.append(f"KENAIKAN / (PENURUNAN) BERSIH KAS:{format_rupiah(net_change):>30}")
        lines.append(f"SALDO KAS & SETARA KAS AKHIR PERIODE:{format_rupiah(end_cash):>27}")
        lines.append("=" * 65)

        self.txt_cf.delete("1.0", "end")
        self.txt_cf.insert("1.0", "\n".join(lines))

    def _render_trial_balance(self):
        tb = self.report_data.get("trial_balance")
        if not tb:
            return

        for item in self.tree_tb.get_children():
            self.tree_tb.delete(item)

        is_bal = tb.get("is_balanced", False)
        tot_d_mut = float(tb.get("total_debit_mutation", 0.0))
        tot_c_mut = float(tb.get("total_credit_mutation", 0.0))
        status_txt = "🟢 SEIMBANG" if is_bal else "🔴 TIDAK SEIMBANG"
        self.lbl_tb_summary.configure(
            text=f"⚖️ Neraca Saldo per {tb.get('as_of_date')} — Status: {status_txt} (ΣD: {format_rupiah(tot_d_mut)} == ΣK: {format_rupiah(tot_c_mut)})"
        )

        rows = tb.get("rows", [])
        for idx, r in enumerate(rows):
            tag = get_zebra_tag(idx)
            deb_m = float(r.get("debit_mutation", 0.0))
            cred_m = float(r.get("credit_mutation", 0.0))
            end_d = float(r.get("ending_debit", 0.0))
            end_c = float(r.get("ending_credit", 0.0))

            self.tree_tb.insert(
                "", "end", iid=str(r.get("code")),
                values=(
                    r.get("code"),
                    r.get("name"),
                    r.get("account_type"),
                    r.get("normal_balance"),
                    format_rupiah(deb_m) if deb_m > 0 else "-",
                    format_rupiah(cred_m) if cred_m > 0 else "-",
                    format_rupiah(end_d) if end_d > 0 else "-",
                    format_rupiah(end_c) if end_c > 0 else "-"
                ),
                tags=(tag,)
            )

    def _render_notes(self):
        nt = self.report_data.get("notes")
        if not nt:
            return

        lines = []
        lines.append("CATATAN ATAS LAPORAN KEUANGAN (CALK)")
        lines.append("=" * 65)

        # 1. Kebijakan
        pol = nt.get("policies", {})
        lines.append("1. KEBIJAKAN AKUNTANSI SIGNIFIKAN:")
        lines.append(f"   • Standar Penyusunan : {pol.get('accounting_standard', pol.get('standard', 'Standar Akuntansi Ritel'))}")
        lines.append(f"   • Metode Valuasi HPP : {pol.get('costing_method', 'Moving Average')}")
        cutover_note = nt.get("costing_bootstrap_note") or pol.get("costing_bootstrap_note")
        if cutover_note:
            lines.append(f"   • Transisi Costing   : {cutover_note}")
        lines.append(f"   • Sistem Inventaris  : {pol.get('inventory_system', 'Perpetual')}")
        lines.append(f"   • Pengakuan Omset    : {pol.get('revenue_recognition', 'Akrual Ritel')}\n")

        # 2. Rincian Akun Material
        lines.append("2. RINCIAN AKUN MATERIAL:")
        cash = nt.get("cash_and_equivalents", {})
        lines.append(f"   A. Kas & Setara Kas (Total: {format_rupiah(float(cash.get('total', 0.0)))})")
        for item in cash.get("details", []):
            lines.append(f"      - {item.get('code')} {item.get('name')}: {format_rupiah(float(item.get('balance', 0.0)))}")

        ap = nt.get("accounts_payable", {})
        lines.append(f"\n   B. Utang Usaha (Total: {format_rupiah(float(ap.get('total_outstanding', 0.0)))})")
        lines.append(f"      - Terbuka: {ap.get('count_open', 0)} dokumen | Jatuh Tempo: {ap.get('count_overdue', 0)} dokumen")

        ar = nt.get("accounts_receivable", {})
        lines.append(f"\n   C. Piutang Usaha (Total: {format_rupiah(float(ar.get('total_outstanding', 0.0)))})")
        lines.append(f"      - Belum Lunas: {ar.get('count_open', 0)} dokumen | Jatuh Tempo: {ar.get('count_overdue', 0)} dokumen")

        inv = nt.get("inventory_valuation", {})
        lines.append(f"\n   D. Nilai Persediaan Akhir: {format_rupiah(float(inv.get('total_cost_value', 0.0)))}")

        # 3. Jurnal Koreksi
        adjs = nt.get("adjustments_and_corrections", [])
        lines.append(f"\n3. JURNAL KOREKSI & PENYESUAIAN ({len(adjs)} transaksi tercatat):")
        if adjs:
            for j in adjs[:10]:
                lines.append(f"   • {j.get('entry_no')} ({j.get('entry_date')}): {j.get('description')} [D=K {format_rupiah(float(j.get('total_debit', 0.0)))}]")
        else:
            lines.append("   - Tidak ada jurnal penyesuaian khusus pada periode ini.")

        # 4. Integritas
        integ = nt.get("integrity_checks", {})
        lines.append("\n4. HASIL UJI INTEGRITAS LAPORAN:")
        lines.append(f"   • Keseimbangan Neraca (A = L + E): {'✅ Lolos (Seimbang)' if integ.get('balance_sheet_balanced') else '❌ Terdapat Selisih'}")
        lines.append(f"   • Selisih Neraca: {format_rupiah(float(integ.get('balance_sheet_discrepancy', 0.0)))}")

        self.txt_notes.delete("1.0", "end")
        self.txt_notes.insert("1.0", "\n".join(lines))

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
            initialfile=f"Laporan_Keuangan_{date.today().strftime('%Y%m%d')}.xlsx"
        )
        if not filepath:
            return

        try:
            wb = openpyxl.Workbook()
            # 1. Sheet Neraca
            ws_bs = wb.active
            ws_bs.title = "Neraca"
            ws_bs.append(["LAPORAN POSISI KEUANGAN (NERACA)"])
            ws_bs.append(["Aset (Aktiva)", "Jumlah (Rp)", "", "Kewajiban & Ekuitas (Pasiva)", "Jumlah (Rp)"])

            bs = self.report_data.get("balance_sheet") or {}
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
                ws_bs.append([na, va, "", nl, vl])

            ws_bs.append(["TOTAL ASET", float(assets.get("total_assets", 0.0)), "", "TOTAL PASIVA", float(bs.get("total_liabilities_and_equity", 0.0))])

            # 2. Sheet Laba Rugi
            ws_is = wb.create_sheet("Laba Rugi")
            pnl = self.report_data.get("income_statement") or {}
            ws_is.append(["LAPORAN LABA RUGI KOMPREHENSIF"])
            ws_is.append(["Komponen", "Nilai (Rp)"])
            ws_is.append(["Penjualan Bruto", float(pnl.get("gross_sales", 0.0))])
            ws_is.append(["Penjualan Netto", float(pnl.get("net_sales", 0.0))])
            is_est = pnl.get("is_costing_estimated", False)
            hpp_label = "Harga Pokok Penjualan (HPP) [Estimasi Historis]" if is_est else "Harga Pokok Penjualan (HPP)"
            ws_is.append([hpp_label, float(pnl.get("cogs", 0.0))])
            ws_is.append(["Laba Kotor (Gross Profit)", float(pnl.get("gross_profit", 0.0))])
            ws_is.append(["Beban Usaha", float(pnl.get("operating_expenses", {}).get("total", 0.0))])
            ws_is.append(["Laba Usaha (Operasional)", float(pnl.get("operating_income", 0.0))])
            ws_is.append(["Laba / (Rugi) Bersih", float(pnl.get("net_income", 0.0))])

            if is_est:
                c_date = pnl.get("costing_cutover_date", "")
                c_str = c_date.strftime("%d/%m/%Y") if hasattr(c_date, "strftime") else str(c_date or "")
                ws_is.append([])
                ws_is.append(["* Catatan: Periode mencakup transaksi sebelum aktivasi costing (" + c_str + "). HPP historis dihitung dari estimasi harga beli master saat migrasi bootstrap."])

            # 3. Sheet Arus Kas
            ws_cf = wb.create_sheet("Arus Kas")
            cf = self.report_data.get("cash_flow") or {}
            ws_cf.append(["LAPORAN ARUS KAS (METODE LANGSUNG)"])
            ws_cf.append(["Aktivitas", "Nilai (Rp)"])
            ws_cf.append(["Saldo Kas Awal", float(cf.get("beginning_cash", 0.0))])
            ws_cf.append(["Arus Kas Aktivitas Operasi", float(cf.get("operating_activities", {}).get("net_cash", 0.0))])
            ws_cf.append(["Arus Kas Aktivitas Investasi", float(cf.get("investing_activities", {}).get("net_cash", 0.0))])
            ws_cf.append(["Arus Kas Aktivitas Pendanaan", float(cf.get("financing_activities", {}).get("net_cash", 0.0))])
            ws_cf.append(["Kenaikan / Penurunan Bersih Kas", float(cf.get("net_change_in_cash", 0.0))])
            ws_cf.append(["Saldo Kas Akhir", float(cf.get("ending_cash", 0.0))])

            wb.save(filepath)
            messagebox.showinfo("Berhasil", f"Laporan keuangan berhasil diekspor ke:\n{filepath}", parent=self)
        except Exception as e:
            logger.error(f"Gagal ekspor XLSX laporan keuangan: {e}", exc_info=True)
            messagebox.showerror("Gagal", f"Terjadi kesalahan saat ekspor XLSX: {e}", parent=self)

    def _print_html(self):
        """Mencetak dokumen resmi laporan keuangan via HTML printer browser."""
        os.makedirs("receipts", exist_ok=True)
        filename = f"receipts/laporan_keuangan_{datetime.now().strftime('%Y%m%d_%H%M%S')}.html"

        store_val = self.cb_store.get()
        bs = self.report_data.get("balance_sheet") or {}
        pnl = self.report_data.get("income_statement") or {}
        cf = self.report_data.get("cash_flow") or {}
        eq = self.report_data.get("equity") or {}

        is_est = pnl.get("is_costing_estimated", False)
        c_date = pnl.get("costing_cutover_date", "")
        c_str = c_date.strftime("%d/%m/%Y") if hasattr(c_date, "strftime") else str(c_date or "")
        est_banner_html = f"""
    <div style="background:#FFFBEB; border:1px solid #F59E0B; border-left:4px solid #D97706; padding:8px 12px; margin-bottom:12px; font-size:9.5pt; color:#92400E; border-radius:4px;">
        <strong>⚠️ Catatan Transisi Costing (MIG-127):</strong> Periode laporan mencakup transaksi sebelum tanggal aktivasi costing ({c_str}). Nilai HPP dan Laba Kotor untuk transaksi historis disajikan berdasarkan estimasi harga beli saat migrasi bootstrap.
    </div>
        """ if is_est else ""
        est_tag_html = " <span style='color:#D97706; font-size:8.5pt; font-weight:normal;'>[Estimasi Historis]</span>" if is_est else ""

        html_content = f"""<!DOCTYPE html>
<html lang="id">
<head>
<meta charset="UTF-8">
<title>Laporan Keuangan Tokoku</title>
<style>
    @page {{ size: A4 portrait; margin: 12mm; }}
    body {{ font-family: 'Segoe UI', Tahoma, Arial, sans-serif; font-size: 11pt; color: #1E293B; margin: 0; padding: 12px; }}
    h1 {{ text-align: center; margin: 0; font-size: 16pt; text-transform: uppercase; }}
    h2 {{ text-align: center; margin: 4px 0 16px 0; font-size: 12pt; color: #475569; }}
    .meta {{ display: flex; justify-content: space-between; border-bottom: 2px solid #0F172A; padding-bottom: 8px; margin-bottom: 16px; font-size: 10pt; }}
    table {{ width: 100%; border-collapse: collapse; margin-bottom: 20px; }}
    th, td {{ padding: 6px 8px; font-size: 10pt; border-bottom: 1px solid #E2E8F0; }}
    th {{ background: #F8FAFC; text-align: left; font-weight: 600; border-top: 1px solid #0F172A; border-bottom: 2px solid #0F172A; }}
    .amount {{ text-align: right; font-variant-numeric: tabular-nums; }}
    .bold {{ font-weight: bold; }}
    .section-title {{ background: #F1F5F9; font-weight: bold; text-transform: uppercase; font-size: 10pt; }}
    .footer-sign {{ margin-top: 40px; display: flex; justify-content: space-between; text-align: center; }}
    .sign-box {{ width: 200px; }}
    .sign-line {{ margin-top: 60px; border-top: 1px solid #0F172A; }}
</style>
<script>window.onload = function() {{ window.print(); }};</script>
</head>
<body>
    <h1>TOKOKU RETAIL SYSTEM</h1>
    <h2>LAPORAN KEUANGAN & PEMBUKUAN RESMI</h2>
    <div class="meta">
        <div><strong>Unit Toko:</strong> {store_val}</div>
        <div><strong>Tanggal Cetak:</strong> {datetime.now().strftime('%d-%m-%Y %H:%M')}</div>
    </div>

    <!-- NERACA RINGKAS -->
    <h3 style="margin-bottom: 6px;">1. LAPORAN POSISI KEUANGAN (NERACA)</h3>
    <table>
        <thead>
            <tr><th>Pos Akun</th><th class="amount">Jumlah (Rp)</th></tr>
        </thead>
        <tbody>
            <tr class="section-title"><td colspan="2">ASET</td></tr>
            <tr><td>Total Aset Lancar</td><td class="amount">{format_rupiah(float(bs.get('assets', {}).get('total_current_assets', 0.0)))}</td></tr>
            <tr><td>Total Aset Tetap Neto</td><td class="amount">{format_rupiah(float(bs.get('assets', {}).get('total_fixed_assets', 0.0)))}</td></tr>
            <tr class="bold" style="background:#F8FAFC;"><td>TOTAL ASET</td><td class="amount">{format_rupiah(float(bs.get('assets', {}).get('total_assets', 0.0)))}</td></tr>
            
            <tr class="section-title"><td colspan="2">LIABILITAS & EKUITAS</td></tr>
            <tr><td>Total Kewajiban</td><td class="amount">{format_rupiah(float(bs.get('liabilities', {}).get('total_liabilities', 0.0)))}</td></tr>
            <tr><td>Total Ekuitas Pemilik</td><td class="amount">{format_rupiah(float(bs.get('equity', {}).get('total_equity', 0.0)))}</td></tr>
            <tr class="bold" style="background:#F8FAFC;"><td>TOTAL KEWAJIBAN & EKUITAS</td><td class="amount">{format_rupiah(float(bs.get('total_liabilities_and_equity', 0.0)))}</td></tr>
        </tbody>
    </table>

    <!-- LABA RUGI -->
    <h3 style="margin-bottom: 6px;">2. LAPORAN LABA RUGI KOMPREHENSIF</h3>
    {est_banner_html}
    <table>
        <thead>
            <tr><th>Keterangan Komponen</th><th class="amount">Nilai (Rp)</th></tr>
        </thead>
        <tbody>
            <tr><td>Pendapatan Usaha Bruto</td><td class="amount">{format_rupiah(float(pnl.get('gross_sales', 0.0)))}</td></tr>
            <tr><td>Pendapatan Usaha Netto</td><td class="amount">{format_rupiah(float(pnl.get('net_sales', 0.0)))}</td></tr>
            <tr><td>Harga Pokok Penjualan (HPP Moving Average){est_tag_html}</td><td class="amount">{format_rupiah(float(pnl.get('cogs', 0.0)))}</td></tr>
            <tr class="bold"><td>Laba Kotor (Gross Profit)</td><td class="amount">{format_rupiah(float(pnl.get('gross_profit', 0.0)))}</td></tr>
            <tr><td>Total Beban Operasional Usaha</td><td class="amount">{format_rupiah(float(pnl.get('operating_expenses', {}).get('total', 0.0)))}</td></tr>
            <tr><td>Laba Usaha (Operasional)</td><td class="amount">{format_rupiah(float(pnl.get('operating_income', 0.0)))}</td></tr>
            <tr class="bold" style="background:#F8FAFC; border-top:2px solid #0F172A; border-bottom:2px solid #0F172A;">
                <td>LABA / (RUGI) BERSIH</td>
                <td class="amount">{format_rupiah(float(pnl.get('net_income', 0.0)))}</td>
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
            <tr><td>Saldo Kas Awal</td><td class="amount">{format_rupiah(float(cf.get('beginning_cash', 0.0)))}</td></tr>
            <tr><td>Arus Kas Aktivitas Operasi</td><td class="amount">{format_rupiah(float(cf.get('operating_activities', {}).get('net_cash', 0.0)))}</td></tr>
            <tr><td>Arus Kas Aktivitas Investasi</td><td class="amount">{format_rupiah(float(cf.get('investing_activities', {}).get('net_cash', 0.0)))}</td></tr>
            <tr><td>Arus Kas Aktivitas Pendanaan</td><td class="amount">{format_rupiah(float(cf.get('financing_activities', {}).get('net_cash', 0.0)))}</td></tr>
            <tr class="bold" style="background:#F8FAFC;"><td>SALDO KAS AKHIR</td><td class="amount">{format_rupiah(float(cf.get('ending_cash', 0.0)))}</td></tr>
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

        try:
            with open(filename, "w", encoding="utf-8") as f:
                f.write(html_content)
            webbrowser.open(f"file:///{os.path.abspath(filename).replace(os.sep, '/')}")
        except Exception as e:
            logger.error(f"Gagal mencetak HTML laporan keuangan: {e}", exc_info=True)
            messagebox.showerror("Gagal Cetak", f"Gagal membuka jendela cetak: {e}", parent=self)
