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
    BG_ERROR,
    BG_INPUT_MUTED,
    BG_MAIN,
    BG_ROW_EVEN,
    BG_SIDEBAR_TEAL,
    BG_STATUS_BAR,
    BG_SUCCESS,
    BG_SURFACE_CARD,
    BG_WARNING,
    BORDER_DEFAULT,
    BORDER_FOCUS,
    BORDER_WARNING_LIGHT,
    COLOR_BLUE,
    COLOR_CYAN,
    COLOR_GREEN,
    COLOR_PRIMARY,
    COLOR_PRIMARY_SOFT,
    COLOR_RED,
    COLOR_WARNING,
    FONT_NAME,
    FONT_SIZE_BODY,
    INPUT_HEIGHT_MD,
    TEXT_ERROR,
    TEXT_MUTED,
    TEXT_ON_DARK,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
    TEXT_SUCCESS,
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
from desktop.design_system import (
    FlatCardFrame,
    create_date_input,
    create_date_range_input,
    ds_search_entry,
)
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

    _FIN_INDENT = "    "
    _DEFAULT_FIN_COLUMNS = (
        ("code", "Kode", 100, 80, False, "w"),
        ("name", "Nama Akun", 220, 140, True, "w"),
        ("amount", "Jumlah", 180, 130, False, "e"),
    )

    @staticmethod
    def _format_financial_amount(amount: float) -> str:
        """Format angka laporan keuangan untuk tampilan saja: negatif dalam kurung (Rp ...)."""
        val = float(amount or 0.0)
        if abs(val) < 0.005:
            return format_rupiah(0.0)
        if val < 0:
            return f"({format_rupiah(abs(val))})"
        return format_rupiah(val)

    def _create_financial_treeview(
        self,
        parent,
        columns=None,
        show_scrollbar: bool = True,
        pad=(SP_8, (SP_0, SP_8)),
    ) -> ttk.Treeview:
        """Helper bersama tabel hierarki laporan keuangan (tanpa zebra striping) untuk Neraca, LR, Ekuitas, Arus Kas, & CALK."""
        cols_spec = columns or self._DEFAULT_FIN_COLUMNS
        container = tk.Frame(parent, bg=BG_SURFACE_CARD)
        if show_scrollbar:
            container.pack(fill="both", expand=True, padx=pad[0], pady=pad[1])
        else:
            container.pack(fill="x", padx=pad[0], pady=pad[1])

        tree_kwargs = {
            "columns": tuple(c[0] for c in cols_spec),
            "show": "headings",
            "selectmode": "browse",
        }
        scroll_y = None
        if show_scrollbar:
            scroll_y = ttk.Scrollbar(container, orient="vertical")
            tree_kwargs["yscrollcommand"] = scroll_y.set

        tree = ttk.Treeview(container, **tree_kwargs)
        if scroll_y is not None:
            scroll_y.configure(command=tree.yview)

        for col_id, heading_text, width, minwidth, stretch, anchor in cols_spec:
            tree.heading(col_id, text=heading_text, anchor=anchor)
            tree.column(
                col_id,
                width=scale_dpi(width),
                minwidth=scale_dpi(minwidth),
                stretch=stretch,
                anchor=anchor,
            )

        tree.tag_configure("group", font=font_px(FONT_SIZE_BODY, "bold"), foreground=TEXT_PRIMARY, background=BG_SURFACE_CARD)
        tree.tag_configure("item", font=font_px(FONT_SIZE_BODY), foreground=TEXT_PRIMARY, background=BG_SURFACE_CARD)
        tree.tag_configure("subtotal", font=font_px(FONT_SIZE_BODY, "bold"), foreground=TEXT_PRIMARY, background=BG_SURFACE_CARD)
        tree.tag_configure("total", font=font_px(FONT_SIZE_BODY, "bold"), foreground=TEXT_PRIMARY, background=COLOR_PRIMARY_SOFT)

        if show_scrollbar:
            tree.pack(side="left", fill="both", expand=True)
            scroll_y.pack(side="right", fill="y")
        else:
            tree.pack(fill="x", expand=True)
        return tree

    def _populate_financial_treeview(
        self,
        tree: ttk.Treeview,
        rows: list[tuple],
        *,
        empty_title: str | None = None,
        empty_subtitle: str | None = None,
        auto_height: bool = False,
    ):
        """Isi ulang tabel hierarki dari daftar tuple (*values, tag)."""
        tree.delete(*tree.get_children())
        for row in rows:
            tree.insert("", "end", values=row[:-1], tags=(row[-1],))
        if auto_height:
            tree.configure(height=max(1, len(rows)))
        if empty_title:
            sync_tree_empty_state(
                tree,
                title=empty_title,
                subtitle=empty_subtitle or "",
                action_text="Muat Ulang",
                on_action=self.load_data,
            )

    @classmethod
    def _build_balance_sheet_rows(cls, bs: dict) -> tuple[list[tuple[str, str, str, str]], list[tuple[str, str, str, str]]]:
        """Bangun baris (code, name, amount_str, tag) Neraca 1:1 dari report_data['balance_sheet']."""
        fmt = cls._format_financial_amount
        indent = cls._FIN_INDENT

        assets = bs.get("assets") or {}
        cur_assets = assets.get("current_assets") or []
        fix_assets = assets.get("fixed_assets") or []

        asset_rows: list[tuple[str, str, str, str]] = [("", "Aset Lancar", "", "group")]
        for item in cur_assets:
            net_amt = float(item.get("net_amount") if item.get("net_amount") is not None else (item.get("amount") or 0.0))
            asset_rows.append((str(item.get("code") or "-"), f"{indent}{item.get('name') or '-'}", fmt(net_amt), "item"))
        asset_rows.append(("", "Total Aset Lancar", fmt(float(assets.get("total_current_assets") or 0.0)), "subtotal"))

        asset_rows.append(("", "Aset Tetap (Neto)", "", "group"))
        for item in fix_assets:
            net_amt = float(item.get("net_amount") if item.get("net_amount") is not None else (item.get("amount") or 0.0))
            asset_rows.append((str(item.get("code") or "-"), f"{indent}{item.get('name') or '-'}", fmt(net_amt), "item"))
        asset_rows.append(("", "Total Aset Tetap Neto", fmt(float(assets.get("total_fixed_assets") or 0.0)), "subtotal"))
        asset_rows.append(("", "Total Aset (Aktiva)", fmt(float(assets.get("total_assets") or 0.0)), "total"))

        liabs = bs.get("liabilities") or {}
        equity = bs.get("equity") or {}
        cur_liabs = liabs.get("current_liabilities") or []
        long_liabs = liabs.get("long_term_liabilities") or []
        eq_items = equity.get("items") or []

        liab_eq_rows: list[tuple[str, str, str, str]] = [("", "Kewajiban Jangka Pendek", "", "group")]
        for item in cur_liabs:
            amt = float(item.get("amount") or 0.0)
            liab_eq_rows.append((str(item.get("code") or "-"), f"{indent}{item.get('name') or '-'}", fmt(amt), "item"))
        liab_eq_rows.append(("", "Total Kewajiban Lancar", fmt(float(liabs.get("total_current_liabilities") or 0.0)), "subtotal"))

        if long_liabs:
            liab_eq_rows.append(("", "Kewajiban Jangka Panjang", "", "group"))
            for item in long_liabs:
                amt = float(item.get("amount") or 0.0)
                liab_eq_rows.append((str(item.get("code") or "-"), f"{indent}{item.get('name') or '-'}", fmt(amt), "item"))
            liab_eq_rows.append(("", "Total Kewajiban Jangka Panjang", fmt(float(liabs.get("total_long_term_liabilities") or 0.0)), "subtotal"))

        liab_eq_rows.append(("", "Total Kewajiban", fmt(float(liabs.get("total_liabilities") or 0.0)), "subtotal"))

        liab_eq_rows.append(("", "Ekuitas (Modal Pemilik)", "", "group"))
        for item in eq_items:
            net_amt = float(item.get("net_amount") if item.get("net_amount") is not None else (item.get("amount") or 0.0))
            liab_eq_rows.append((str(item.get("code") or "-"), f"{indent}{item.get('name') or '-'}", fmt(net_amt), "item"))
        liab_eq_rows.append(("", "Total Ekuitas", fmt(float(equity.get("total_equity") or 0.0)), "subtotal"))
        liab_eq_rows.append(("", "Total Kewajiban & Ekuitas", fmt(float(bs.get("total_liabilities_and_equity") or 0.0)), "total"))

        return asset_rows, liab_eq_rows

    @classmethod
    def _build_income_statement_rows(cls, pnl: dict) -> list[tuple[str, str, str, str]]:
        """Bangun baris (code, name, amount_str, tag) Laba Rugi 1:1 dari report_data['income_statement']."""
        fmt = cls._format_financial_amount
        indent = cls._FIN_INDENT
        is_estimated = bool(pnl.get("is_costing_estimated", False))
        deductions = pnl.get("sales_deductions") or {}
        op_expenses = pnl.get("operating_expenses") or {}
        other_inc = pnl.get("other_income") or {}
        other_exp = pnl.get("other_expenses") or {}

        rows: list[tuple[str, str, str, str]] = [
            ("", "I. Pendapatan Usaha", "", "group"),
            ("4101", f"{indent}Penjualan Bruto", fmt(float(pnl.get("gross_sales") or 0.0)), "item"),
            ("", f"{indent}Dikurangi Potongan & Retur Penjualan", "", "group"),
            ("4102", f"{indent * 2}Retur Penjualan", fmt(float(deductions.get("sales_returns") or 0.0)), "item"),
            ("4103", f"{indent * 2}Diskon Penjualan", fmt(float(deductions.get("sales_discounts") or 0.0)), "item"),
            ("4104", f"{indent * 2}Potongan Harga", fmt(float(deductions.get("sales_allowance") or 0.0)), "item"),
            ("", "Pendapatan Usaha Netto", fmt(float(pnl.get("net_sales") or 0.0)), "subtotal"),
            ("", "II. Harga Pokok Penjualan (HPP)" + (" [Estimasi Historis]" if is_estimated else ""), "", "group"),
            ("5101", f"{indent}Harga Pokok Penjualan", fmt(float(pnl.get("cogs") or 0.0)), "item"),
            ("", "Laba Kotor (Gross Profit)" + (" *" if is_estimated else ""), fmt(float(pnl.get("gross_profit") or 0.0)), "subtotal"),
            ("", "III. Beban Operasional Usaha", "", "group"),
        ]
        for item in op_expenses.get("items") or []:
            rows.append((str(item.get("code") or "-"), f"{indent}{item.get('name') or '-'}", fmt(float(item.get("amount") or 0.0)), "item"))
        rows.extend([
            ("", "Total Beban Usaha", fmt(float(op_expenses.get("total") or 0.0)), "subtotal"),
            ("", "Laba Usaha (Operating Income)", fmt(float(pnl.get("operating_income") or 0.0)), "subtotal"),
            ("", "IV. Pendapatan & (Beban) Lain-lain", "", "group"),
            ("4201, 4202", f"{indent}Pendapatan Lain-lain", fmt(float(other_inc.get("total") or 0.0)), "item"),
            ("6104, 6201", f"{indent}Beban Lain-lain", fmt(float(other_exp.get("total") or 0.0)), "item"),
            ("", "Laba / (Rugi) Bersih Tahun Berjalan", fmt(float(pnl.get("net_income") or 0.0)), "total"),
        ])
        return rows

    @classmethod
    def _build_equity_rows(cls, eq: dict) -> list[tuple[str, str, str, str]]:
        """Bangun baris (code, name, amount_str, tag) Perubahan Ekuitas 1:1 dari report_data['equity']."""
        fmt = cls._format_financial_amount
        year = eq.get("year", today_wib().year)
        beg_eq = float(eq.get("beginning_equity") or 0.0)
        add_cap = float(eq.get("additional_capital") or 0.0)
        net_inc = float(eq.get("net_income") or 0.0)
        draws = float(eq.get("withdrawals") or 0.0)
        end_eq = float(eq.get("ending_equity") or 0.0)

        return [
            ("", f"1. Modal Awal Pemilik (per 1 Januari {year})", fmt(beg_eq), "item"),
            ("", "2. (+) Tambahan Setoran Modal Tahun Berjalan", fmt(add_cap), "item"),
            ("", "3. (+/-) Laba / (Rugi) Bersih Tahun Berjalan", fmt(net_inc), "item"),
            ("", "4. (-) Pengambilan Prive / Bagi Laba Pemilik", fmt(-draws), "item"),
            ("", f"5. Modal Akhir Pemilik (per 31 Desember {year})", fmt(end_eq), "total"),
        ]

    @classmethod
    def _build_cash_flow_rows(cls, cf: dict) -> list[tuple[str, str, str, str]]:
        """Bangun baris (code, name, amount_str, tag) Arus Kas 1:1 dari report_data['cash_flow']."""
        fmt = cls._format_financial_amount
        indent = cls._FIN_INDENT
        op = cf.get("operating_activities") or {}
        inv = cf.get("investing_activities") or {}
        fin = cf.get("financing_activities") or {}

        return [
            ("", "Saldo Kas & Setara Kas Awal Periode", fmt(float(cf.get("beginning_cash") or 0.0)), "subtotal"),
            ("", "I. Arus Kas dari Aktivitas Operasi", "", "group"),
            ("", f"{indent}Penerimaan Kas dari Pelanggan (Penjualan / AR)", fmt(float(op.get("cash_from_sales") or 0.0)), "item"),
            ("", f"{indent}Pembayaran Kas ke Pemasok & Persediaan (AP/PB)", fmt(-float(op.get("cash_for_suppliers") or 0.0)), "item"),
            ("", f"{indent}Pengembalian Kas Retur Penjualan", fmt(-float(op.get("cash_for_refunds") or 0.0)), "item"),
            ("", f"{indent}Pengeluaran Kas Operasional & Beban Usaha", fmt(-float(op.get("cash_for_operations") or 0.0)), "item"),
            ("", "Arus Kas Bersih dari Aktivitas Operasi", fmt(float(op.get("net_cash") or 0.0)), "subtotal"),
            ("", "II. Arus Kas dari Aktivitas Investasi", "", "group"),
            ("", f"{indent}Perolehan / Pembelian Peralatan & Aset Tetap", fmt(-float(inv.get("equipment_purchase") or 0.0)), "item"),
            ("", "Arus Kas Bersih dari Aktivitas Investasi", fmt(float(inv.get("net_cash") or 0.0)), "subtotal"),
            ("", "III. Arus Kas dari Aktivitas Pendanaan", "", "group"),
            ("", f"{indent}Setoran Modal / Prive / Pinjaman Bank", fmt(float(fin.get("net_cash") or 0.0)), "item"),
            ("", "Arus Kas Bersih dari Aktivitas Pendanaan", fmt(float(fin.get("net_cash") or 0.0)), "subtotal"),
            ("", "Kenaikan / (Penurunan) Bersih Kas", fmt(float(cf.get("net_change_in_cash") or 0.0)), "subtotal"),
            ("", "Saldo Kas & Setara Kas Akhir Periode", fmt(float(cf.get("ending_cash") or 0.0)), "total"),
        ]

    @classmethod
    def _build_notes_policy_rows(cls, nt: dict) -> list[tuple[str, str]]:
        """Bangun baris kebijakan akuntansi (Uraian, Keterangan) untuk grid label CALK."""
        pol = nt.get("policies") or {}
        rows = [
            ("Standar Penyusunan", str(pol.get("accounting_standard", pol.get("standard", "Standar Akuntansi Ritel")))),
            ("Metode Valuasi HPP", str(pol.get("costing_method", "Moving Average"))),
        ]
        cutover_note = nt.get("costing_bootstrap_note") or pol.get("costing_bootstrap_note")
        if cutover_note:
            rows.append(("Transisi Costing", str(cutover_note)))
        rows.extend([
            ("Sistem Inventaris", str(pol.get("inventory_system", "Perpetual"))),
            ("Pengakuan Omset", str(pol.get("revenue_recognition", "Akrual Ritel"))),
        ])
        return rows

    @classmethod
    def _build_notes_material_rows(cls, nt: dict) -> list[tuple[str, str, str, str]]:
        """Bangun baris Treeview (Kode, Uraian, Jumlah, tag) akun material CALK."""
        fmt = cls._format_financial_amount
        indent = cls._FIN_INDENT

        cash = nt.get("cash_and_equivalents") or {}
        cash_items = cash.get("items") if cash.get("items") is not None else (cash.get("details") or [])

        ap = nt.get("accounts_payable") or {}
        ap_amt = float(ap.get("total_amount") if ap.get("total_amount") is not None else (ap.get("total_outstanding") or 0.0))
        ap_open = int(ap.get("open_invoices_count") if ap.get("open_invoices_count") is not None else (ap.get("count_open") or 0))

        ar = nt.get("accounts_receivable") or {}
        ar_amt = float(ar.get("total_amount") if ar.get("total_amount") is not None else (ar.get("total_outstanding") or 0.0))
        ar_open = int(ar.get("open_invoices_count") if ar.get("open_invoices_count") is not None else (ar.get("count_open") or 0))

        inv = nt.get("inventory_valuation") or {}
        inv_amt = float(inv.get("gl_inventory_balance") if inv.get("gl_inventory_balance") is not None else (inv.get("total_cost_value") or 0.0))

        rows: list[tuple[str, str, str, str]] = [("", "Kas & Setara Kas", "", "group")]
        for item in cash_items:
            rows.append((
                str(item.get("code") or "-"),
                f"{indent}{item.get('name') or '-'}",
                fmt(float(item.get("balance") or 0.0)),
                "item",
            ))
        rows.extend([
            ("", "Total Kas & Setara Kas", fmt(float(cash.get("total") or 0.0)), "subtotal"),
            ("", "Utang Usaha", "", "group"),
            ("", f"{indent}Utang Usaha (Faktur Belum Lunas: {ap_open} dokumen)", fmt(ap_amt), "item"),
            ("", "Piutang Usaha", "", "group"),
            ("", f"{indent}Piutang Usaha (Faktur Belum Lunas: {ar_open} dokumen)", fmt(ar_amt), "item"),
            ("", "Persediaan", "", "group"),
            ("", f"{indent}Nilai Persediaan Akhir", fmt(inv_amt), "item"),
        ])
        return rows

    @classmethod
    def _build_notes_adjustment_rows(cls, nt: dict) -> tuple[list[tuple[str, str, str, str, str]], int]:
        """Bangun maksimal 10 baris jurnal koreksi CALK beserta total jumlah tercatat."""
        fmt = cls._format_financial_amount
        adjs = nt.get("adjustments_and_corrections") or []
        rows: list[tuple[str, str, str, str, str]] = []
        for j in adjs[:10]:
            adj_amt = float(j.get("amount") if j.get("amount") is not None else (j.get("total_debit") or 0.0))
            rows.append((
                str(j.get("entry_no") or "-"),
                str(j.get("entry_date") or "-"),
                str(j.get("description") or "-"),
                fmt(adj_amt),
                "item",
            ))
        return rows, len(adjs)

    @classmethod
    def _build_notes_integrity_rows(cls, nt: dict) -> list[tuple[str, str, str, str]]:
        """Bangun baris Treeview (Pemeriksaan, Hasil, Selisih, tag) uji integritas CALK."""
        fmt = cls._format_financial_amount
        integ = nt.get("integrity_checks") or {}
        rows: list[tuple[str, str, str, str]] = [
            (
                "Keseimbangan Neraca (A = L + E)",
                "Lolos (Seimbang)" if integ.get("balance_sheet_balanced") else "Terdapat Selisih",
                fmt(float(integ.get("balance_sheet_discrepancy") or 0.0)),
                "item",
            ),
        ]
        if "cash_flow_reconciled" in integ:
            rows.append((
                "Rekonsiliasi Arus Kas == Kas",
                "Lolos" if integ.get("cash_flow_reconciled") else "Terdapat Selisih",
                "-",
                "item",
            ))
        if "equity_reconciled" in integ:
            rows.append((
                "Rekonsiliasi Ekuitas == Neraca",
                "Lolos" if integ.get("equity_reconciled") else "Terdapat Selisih",
                "-",
                "item",
            ))
        return rows

    def _can_recalc_gl(self) -> bool:
        mw = getattr(self, "main_window", None)
        if mw and hasattr(mw, "has_permission"):
            return bool(mw.has_permission("accounting_journal"))
        return True

    def _is_admin_or_all_stores(self) -> bool:
        mw = getattr(self, "main_window", None)
        if mw and hasattr(mw, "has_permission"):
            user = getattr(mw, "current_user", None) or getattr(mw, "active_user", None)
            if not user or not isinstance(user, dict):
                return True
            if mw.has_permission(["settings_rbac"]):
                return True
            return user.get("warehouse_store_id") is None
        user = (getattr(mw, "current_user", None) or getattr(mw, "active_user", None)) if mw else None
        if not user or not isinstance(user, dict):
            return True
        perms = user.get("permissions") or []
        if isinstance(perms, list) and ("*" in perms or "settings_rbac" in perms):
            return True
        return user.get("warehouse_store_id") is None

    def _build_ui(self):
        # 1. Control Toolbar (Unified Single Card)
        toolbar = FlatCardFrame(self, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        toolbar.pack(fill="x", padx=SP_8, pady=(SP_8, SP_8))

        # Baris 1: Toko, Cut-off Neraca + Status Sync, Rekalkulasi GL (pisah 24px), Ekspor/Cetak rata kanan
        tb_row1 = tk.Frame(toolbar, bg=BG_SURFACE_CARD)
        tb_row1.pack(fill="x", padx=SP_12, pady=(SP_8, scale_dpi(SP_8)))

        # Toko / Cabang
        tk.Label(tb_row1, text="Toko:", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left", padx=(SP_0, SP_4))
        self.cb_store = ttk.Combobox(
            tb_row1,
            values=["Konsolidasi (Semua Toko)"],
            state="readonly",
            width=20,
            font=FONT_MICRO
        )
        self.cb_store.set("Konsolidasi (Semua Toko)")
        self.cb_store.pack(side="left", padx=(SP_0, scale_dpi(SP_12)), ipady=SP_4)
        self.cb_store.bind("<<ComboboxSelected>>", lambda e: self.load_data())

        # Cut-off Date (Neraca & Neraca Saldo)
        today = today_wib()
        first_day = date(today.year, today.month, 1)

        tk.Label(
            tb_row1, text="Per Tanggal (Neraca):",
            font=font_px(FONT_SIZE_BODY, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD,
        ).pack(side="left", padx=(SP_0, scale_dpi(SP_8)))
        self.as_of_box, self.ent_as_of, _ = create_date_input(
            tb_row1,
            initial_value=str(today),
            title="Pilih Tanggal Cut-Off",
            bg=BG_SURFACE_CARD,
        )
        self.as_of_box.pack(side="left", padx=(SP_0, scale_dpi(SP_12)))
        self.ent_as_of.bind("<Return>", lambda e: self.load_data())

        btn_print = create_btn_secondary(tb_row1, text="Cetak / PDF", command=self._print_html, size="sm")
        btn_print.pack(side="right", padx=(SP_4, SP_0))

        btn_xlsx = create_btn_secondary(tb_row1, text="Ekspor XLSX", command=self._export_xlsx, size="sm")
        btn_xlsx.pack(side="right", padx=(SP_4, SP_0))

        # Aksi pengubah data dipisah 24px dari grup ekspor (laporan.md)
        self.btn_recalc = create_btn_outline(tb_row1, text="Rekalkulasi GL", command=self._run_financial_recalculation, size="sm")
        if self._can_recalc_gl():
            self.btn_recalc.pack(side="right", padx=(SP_0, scale_dpi(24)))

        self.lbl_status_sync = tk.Label(
            tb_row1,
            text="● Siap Memuat GL",
            font=FONT_LABEL,
            fg=COLOR_GREEN,
            bg=BG_SURFACE_CARD
        )
        self.lbl_status_sync.pack(side="right", padx=(SP_0, scale_dpi(SP_12)))

        # Baris 2: Tahun Buku, Bulan, & Rentang Periode Laba Rugi / Arus Kas + Presets
        tb_row2 = tk.Frame(toolbar, bg=BG_SURFACE_CARD)
        tb_row2.pack(fill="x", padx=SP_8, pady=(SP_0, SP_8))

        tk.Label(tb_row2, text="Tahun:", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left", padx=(SP_0, SP_4))
        self.sp_year = ttk.Combobox(
            tb_row2,
            values=[str(y) for y in range(today.year - 5, today.year + 4)],
            width=4,
            state="readonly",
            font=FONT_MICRO
        )
        self.sp_year.set(str(today.year))
        self.sp_year.pack(side="left", padx=(SP_0, SP_4), ipady=SP_4)
        self.sp_year.bind("<<ComboboxSelected>>", lambda e: self._on_year_or_month_selected())

        tk.Label(tb_row2, text="Bulan:", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left", padx=(SP_0, SP_4))
        self.MONTH_OPTIONS = [
            "Semua / Kustom",
            "01 - Januari", "02 - Februari", "03 - Maret", "04 - April",
            "05 - Mei", "06 - Juni", "07 - Juli", "08 - Agustus",
            "09 - September", "10 - Oktober", "11 - November", "12 - Desember"
        ]
        self.cb_month = ttk.Combobox(
            tb_row2,
            values=self.MONTH_OPTIONS,
            width=10,
            state="readonly",
            font=FONT_MICRO
        )
        self.cb_month.current(today.month)
        self.cb_month.pack(side="left", padx=(SP_0, SP_4), ipady=SP_4)
        self.cb_month.bind("<<ComboboxSelected>>", lambda e: self._on_year_or_month_selected())

        tk.Label(
            tb_row2, text="Periode:",
            font=font_px(FONT_SIZE_BODY, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD,
        ).pack(side="left", padx=(SP_0, SP_4))

        self.date_range_bar, self.ent_start, self.ent_end = create_date_range_input(
            tb_row2,
            start_value=str(first_day),
            end_value=str(today),
            start_title="Pilih Tanggal Awal LR",
            end_title="Pilih Tanggal Akhir LR",
            on_start_select=lambda d: self._on_custom_period_changed(start_dt=d),
            on_end_select=lambda d: self._on_custom_period_changed(end_dt=d),
            presets=[
                ("Bulan Lalu", self._set_last_month),
                ("Bulan Ini", self._set_this_month),
                ("Tahun Ini", self._set_this_year),
            ],
            bg=BG_SURFACE_CARD,
        )
        self.date_range_bar.pack(side="left")
        self.ent_start.bind("<Return>", lambda e: self.load_data())
        self.ent_end.bind("<Return>", lambda e: self._on_custom_period_changed())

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

        run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self, channel="report_financial_view:bg_1")

    # -------------------------------------------------------------------------
    # TAB 1: NERACA (BALANCE SHEET)
    # -------------------------------------------------------------------------
    def _build_tab_balance_sheet(self):
        # Banner status keseimbangan Neraca di atas tabel
        self.bs_status_banner = tk.Frame(
            self.tab_bs,
            bg=BG_SURFACE_CARD,
            highlightthickness=1,
            highlightbackground=BORDER_DEFAULT,
        )
        self.bs_status_banner.pack(fill="x", padx=SP_8, pady=(SP_8, SP_4))

        self.lbl_bs_status = tk.Label(
            self.bs_status_banner,
            text="Menunggu Data Neraca",
            font=font_px(FONT_SIZE_BODY, "bold"),
            fg=TEXT_SECONDARY,
            bg=BG_SURFACE_CARD,
            anchor="w",
        )
        self.lbl_bs_status.pack(fill="x", padx=SP_12, pady=SP_4)

        # Split 2 Kolom sama lebar (Aset | Liabilitas & Ekuitas)
        cols_frame = tk.Frame(self.tab_bs, bg=BG_SURFACE_CARD)
        cols_frame.pack(fill="both", expand=True, padx=SP_8, pady=(SP_0, SP_8))
        cols_frame.columnconfigure(0, weight=1, uniform="bs_col")
        cols_frame.columnconfigure(1, weight=1, uniform="bs_col")
        cols_frame.rowconfigure(0, weight=1)

        # Kolom Kiri: Aset
        left_card = FlatCardFrame(cols_frame, fg_color=BG_SURFACE_CARD, corner_radius=4, border_width=1, border_color=BORDER_DEFAULT)
        left_card.grid(row=0, column=0, sticky="nsew", padx=(SP_0, SP_4))

        tk.Label(
            left_card,
            text="Aset (Aktiva)",
            font=font_px(FONT_SIZE_BODY, "bold"),
            fg=TEXT_PRIMARY,
            bg=BG_SURFACE_CARD,
        ).pack(anchor="w", padx=SP_12, pady=(SP_8, SP_4))

        # Bar total tersemat di bawah agar total akhir selalu terlihat saat daftar akun digulir
        total_assets_bar = tk.Frame(left_card, bg=COLOR_PRIMARY_SOFT)
        total_assets_bar.pack(side="bottom", fill="x", padx=SP_8, pady=(SP_0, SP_8))
        tk.Frame(total_assets_bar, bg=BORDER_DEFAULT, height=1).pack(fill="x")
        total_assets_row = tk.Frame(total_assets_bar, bg=COLOR_PRIMARY_SOFT)
        total_assets_row.pack(fill="x", padx=SP_12, pady=SP_4)
        tk.Label(
            total_assets_row,
            text="Total Aset (Aktiva)",
            font=font_px(FONT_SIZE_BODY, "bold"),
            fg=TEXT_PRIMARY,
            bg=COLOR_PRIMARY_SOFT,
            anchor="w",
        ).pack(side="left")
        self.lbl_bs_total_assets = tk.Label(
            total_assets_row,
            text="Rp 0",
            font=font_px(FONT_SIZE_BODY, "bold"),
            fg=TEXT_PRIMARY,
            bg=COLOR_PRIMARY_SOFT,
            anchor="e",
        )
        self.lbl_bs_total_assets.pack(side="right")

        self.tree_bs_assets = self._create_financial_treeview(left_card)

        # Kolom Kanan: Liabilitas & Ekuitas
        right_card = FlatCardFrame(cols_frame, fg_color=BG_SURFACE_CARD, corner_radius=4, border_width=1, border_color=BORDER_DEFAULT)
        right_card.grid(row=0, column=1, sticky="nsew", padx=(SP_4, SP_0))

        tk.Label(
            right_card,
            text="Liabilitas & Ekuitas (Pasiva)",
            font=font_px(FONT_SIZE_BODY, "bold"),
            fg=TEXT_PRIMARY,
            bg=BG_SURFACE_CARD,
        ).pack(anchor="w", padx=SP_12, pady=(SP_8, SP_4))

        total_liab_eq_bar = tk.Frame(right_card, bg=COLOR_PRIMARY_SOFT)
        total_liab_eq_bar.pack(side="bottom", fill="x", padx=SP_8, pady=(SP_0, SP_8))
        tk.Frame(total_liab_eq_bar, bg=BORDER_DEFAULT, height=1).pack(fill="x")
        total_liab_eq_row = tk.Frame(total_liab_eq_bar, bg=COLOR_PRIMARY_SOFT)
        total_liab_eq_row.pack(fill="x", padx=SP_12, pady=SP_4)
        tk.Label(
            total_liab_eq_row,
            text="Total Kewajiban & Ekuitas",
            font=font_px(FONT_SIZE_BODY, "bold"),
            fg=TEXT_PRIMARY,
            bg=COLOR_PRIMARY_SOFT,
            anchor="w",
        ).pack(side="left")
        self.lbl_bs_total_liab_eq = tk.Label(
            total_liab_eq_row,
            text="Rp 0",
            font=font_px(FONT_SIZE_BODY, "bold"),
            fg=TEXT_PRIMARY,
            bg=COLOR_PRIMARY_SOFT,
            anchor="e",
        )
        self.lbl_bs_total_liab_eq.pack(side="right")

        self.tree_bs_liab_eq = self._create_financial_treeview(right_card)

    # -------------------------------------------------------------------------
    # TAB 2: LABA RUGI (INCOME STATEMENT / P&L)
    # -------------------------------------------------------------------------
    def _build_tab_income_statement(self):
        hdr_frame = tk.Frame(self.tab_is, bg=BG_SURFACE_CARD)
        hdr_frame.pack(fill="x", padx=SP_12, pady=(SP_8, SP_4))

        self.lbl_is_summary = tk.Label(
            hdr_frame,
            text="Ringkasan Laba Rugi Periode Berjalan",
            font=font_px(FONT_SIZE_BODY, "bold"),
            fg=TEXT_PRIMARY,
            bg=BG_SURFACE_CARD,
        )
        self.lbl_is_summary.pack(side="left", anchor="w")

        # Badge peringatan estimasi HPP (memakai token BG_WARNING / TEXT_WARNING)
        self.badge_is_estimated = tk.Label(
            hdr_frame,
            text="ESTIMASI HPP",
            font=font_px(12, "bold"),
            fg=TEXT_WARNING,
            bg=BG_WARNING,
            highlightthickness=1,
            highlightbackground=COLOR_WARNING,
            padx=SP_8,
            pady=SP_4,
        )
        self.badge_is_estimated.pack_forget()

        # Banner peringatan transaksi belum tutup hari (EOD)
        self.banner_is_pending_eod = FlatCardFrame(
            self.tab_is,
            fg_color=BG_WARNING,
            corner_radius=4,
            border_width=1,
            border_color=COLOR_WARNING,
        )
        self.lbl_banner_is_pending_eod = tk.Label(
            self.banner_is_pending_eod,
            text="",
            font=font_px(12),
            fg=TEXT_WARNING,
            bg=BG_WARNING,
            wraplength=scale_dpi(800),
            justify="left",
            anchor="w",
        )
        self.lbl_banner_is_pending_eod.pack(fill="x", padx=SP_12, pady=SP_4)
        self.banner_is_pending_eod.pack_forget()

        # Banner peringatan estimasi HPP historis
        self.banner_is_estimated = FlatCardFrame(
            self.tab_is,
            fg_color=BG_WARNING,
            corner_radius=4,
            border_width=1,
            border_color=COLOR_WARNING,
        )
        self.lbl_banner_is_estimated = tk.Label(
            self.banner_is_estimated,
            text="",
            font=font_px(12),
            fg=TEXT_WARNING,
            bg=BG_WARNING,
            wraplength=scale_dpi(800),
            justify="left",
            anchor="w",
        )
        self.lbl_banner_is_estimated.pack(fill="x", padx=SP_12, pady=SP_4)
        self.banner_is_estimated.pack_forget()

        def _sync_banner_wrap(_evt=None):
            w = max(scale_dpi(320), self.tab_is.winfo_width() - scale_dpi(48))
            self.lbl_banner_is_pending_eod.configure(wraplength=w)
            self.lbl_banner_is_estimated.configure(wraplength=w)

        self.tab_is.bind("<Configure>", _sync_banner_wrap, add="+")

        self.card_is = FlatCardFrame(self.tab_is, fg_color=BG_SURFACE_CARD, corner_radius=4, border_width=1, border_color=BORDER_DEFAULT)
        self.card_is.pack(fill="both", expand=True, padx=SP_8, pady=(SP_0, SP_8))

        self.lbl_is_footnote = tk.Label(
            self.card_is,
            text="",
            font=font_px(12),
            fg=TEXT_SECONDARY,
            bg=BG_SURFACE_CARD,
            anchor="w",
            justify="left",
        )
        self.lbl_is_footnote.pack_forget()

        self.tree_is = self._create_financial_treeview(self.card_is, pad=(SP_8, (SP_8, SP_8)))

    # -------------------------------------------------------------------------
    # TAB 3: PERUBAHAN EKUITAS (STATEMENT OF CHANGES IN EQUITY)
    # -------------------------------------------------------------------------
    def _build_tab_equity(self):
        hdr_frame = tk.Frame(self.tab_eq, bg=BG_SURFACE_CARD)
        hdr_frame.pack(fill="x", padx=SP_12, pady=(SP_8, SP_4))

        self.lbl_eq_summary = tk.Label(
            hdr_frame,
            text="Rollforward Perubahan Ekuitas Pemilik",
            font=font_px(FONT_SIZE_BODY, "bold"),
            fg=TEXT_PRIMARY,
            bg=BG_SURFACE_CARD,
        )
        self.lbl_eq_summary.pack(side="left")

        card = FlatCardFrame(self.tab_eq, fg_color=BG_SURFACE_CARD, corner_radius=4, border_width=1, border_color=BORDER_DEFAULT)
        card.pack(fill="both", expand=True, padx=SP_8, pady=(SP_0, SP_8))

        self.lbl_eq_note = tk.Label(
            card,
            text=(
                "Catatan Invarian:\n"
                "• Modal Akhir WAJIB sama persis dengan Total Ekuitas pada Neraca per 31 Desember.\n"
                "• Akun Prive (3401) dan Pembagian Laba (3402) diperhitungkan sebagai pengurang modal."
            ),
            font=font_px(12),
            fg=TEXT_SECONDARY,
            bg=BG_SURFACE_CARD,
            anchor="w",
            justify="left",
        )
        self.lbl_eq_note.pack(side="bottom", fill="x", padx=SP_12, pady=(SP_0, SP_8))

        self.tree_eq = self._create_financial_treeview(card, pad=(SP_8, (SP_8, SP_8)))

    # -------------------------------------------------------------------------
    # TAB 4: ARUS KAS (CASH FLOW STATEMENT - METODE LANGSUNG)
    # -------------------------------------------------------------------------
    def _build_tab_cash_flow(self):
        hdr_frame = tk.Frame(self.tab_cf, bg=BG_SURFACE_CARD)
        hdr_frame.pack(fill="x", padx=SP_12, pady=(SP_8, SP_4))

        self.lbl_cf_summary = tk.Label(
            hdr_frame,
            text="Laporan Arus Kas (Metode Langsung)",
            font=font_px(FONT_SIZE_BODY, "bold"),
            fg=TEXT_PRIMARY,
            bg=BG_SURFACE_CARD,
        )
        self.lbl_cf_summary.pack(side="left")

        card = FlatCardFrame(self.tab_cf, fg_color=BG_SURFACE_CARD, corner_radius=4, border_width=1, border_color=BORDER_DEFAULT)
        card.pack(fill="both", expand=True, padx=SP_8, pady=(SP_0, SP_8))

        self.tree_cf = self._create_financial_treeview(card, pad=(SP_8, (SP_8, SP_8)))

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
            font=font_px(FONT_SIZE_BODY, "bold"),
            fg=TEXT_PRIMARY,
            bg=BG_SURFACE_CARD,
        )
        self.lbl_nt_summary.pack(side="left")

        card = FlatCardFrame(self.tab_nt, fg_color=BG_SURFACE_CARD, corner_radius=4, border_width=1, border_color=BORDER_DEFAULT)
        card.pack(fill="both", expand=True, padx=SP_8, pady=(SP_0, SP_8))

        self.notes_canvas = tk.Canvas(card, bg=BG_SURFACE_CARD, highlightthickness=0, bd=0)
        notes_scroll_y = ttk.Scrollbar(card, orient="vertical", command=self.notes_canvas.yview)
        self.notes_canvas.configure(yscrollcommand=notes_scroll_y.set)
        notes_scroll_y.pack(side="right", fill="y", padx=(SP_0, SP_4), pady=SP_4)
        self.notes_canvas.pack(side="left", fill="both", expand=True, padx=(SP_4, SP_0), pady=SP_4)

        self.notes_inner = tk.Frame(self.notes_canvas, bg=BG_SURFACE_CARD)
        self._notes_canvas_window = self.notes_canvas.create_window((0, 0), window=self.notes_inner, anchor="nw")
        self._notes_policy_desc_labels: list[tk.Label] = []

        def _on_inner_configure(_evt=None):
            try:
                self.notes_canvas.configure(scrollregion=self.notes_canvas.bbox("all"))
            except Exception:
                pass

        def _on_canvas_configure(evt):
            try:
                self.notes_canvas.itemconfigure(self._notes_canvas_window, width=evt.width)
                wrap_w = max(scale_dpi(200), evt.width - scale_dpi(260))
                for lbl in self._notes_policy_desc_labels:
                    if lbl.winfo_exists():
                        lbl.configure(wraplength=wrap_w)
            except Exception:
                pass

        def _on_notes_wheel(evt):
            try:
                if self.notes_canvas.winfo_exists():
                    self.notes_canvas.yview_scroll(int(-1 * (evt.delta / 120)), "units")
            except Exception:
                pass

        def _bind_wheel(_evt=None):
            self.notes_canvas.bind_all("<MouseWheel>", _on_notes_wheel)

        def _unbind_wheel(_evt=None):
            self.notes_canvas.unbind_all("<MouseWheel>")

        self.notes_inner.bind("<Configure>", _on_inner_configure)
        self.notes_canvas.bind("<Configure>", _on_canvas_configure)
        self.notes_canvas.bind("<Enter>", _bind_wheel)
        self.notes_canvas.bind("<Leave>", _unbind_wheel)

        # Bagian 1: Kebijakan Akuntansi (grid 2 kolom label agar teks panjang membungkus)
        tk.Label(
            self.notes_inner,
            text="1. Kebijakan Akuntansi Signifikan",
            font=font_px(FONT_SIZE_BODY, "bold"),
            fg=TEXT_PRIMARY,
            bg=BG_SURFACE_CARD,
            anchor="w",
        ).pack(fill="x", padx=SP_12, pady=(SP_8, SP_4))

        self.notes_policy_frame = tk.Frame(
            self.notes_inner,
            bg=BG_SURFACE_CARD,
            highlightthickness=1,
            highlightbackground=BORDER_DEFAULT,
        )
        self.notes_policy_frame.pack(fill="x", padx=SP_12, pady=(SP_0, SP_12))
        self.notes_policy_frame.columnconfigure(0, minsize=scale_dpi(200))
        self.notes_policy_frame.columnconfigure(1, weight=1)

        # Bagian 2: Akun Material (Treeview: Kode, Uraian, Jumlah)
        tk.Label(
            self.notes_inner,
            text="2. Rincian Akun Material",
            font=font_px(FONT_SIZE_BODY, "bold"),
            fg=TEXT_PRIMARY,
            bg=BG_SURFACE_CARD,
            anchor="w",
        ).pack(fill="x", padx=SP_12, pady=(SP_0, SP_4))

        self.tree_nt_material = self._create_financial_treeview(
            self.notes_inner,
            columns=(
                ("code", "Kode", 100, 80, False, "w"),
                ("name", "Uraian", 260, 160, True, "w"),
                ("amount", "Jumlah", 180, 130, False, "e"),
            ),
            show_scrollbar=False,
            pad=(SP_12, (SP_0, SP_12)),
        )

        # Bagian 3: Jurnal Koreksi & Penyesuaian
        self.lbl_nt_adj_title = tk.Label(
            self.notes_inner,
            text="3. Jurnal Koreksi & Penyesuaian (0 transaksi tercatat)",
            font=font_px(FONT_SIZE_BODY, "bold"),
            fg=TEXT_PRIMARY,
            bg=BG_SURFACE_CARD,
            anchor="w",
        )
        self.lbl_nt_adj_title.pack(fill="x", padx=SP_12, pady=(SP_0, SP_4))

        self.lbl_nt_adj_empty = tk.Label(
            self.notes_inner,
            text="Tidak ada jurnal penyesuaian khusus pada periode ini.",
            font=font_px(FONT_SIZE_BODY),
            fg=TEXT_SECONDARY,
            bg=BG_SURFACE_CARD,
            anchor="w",
        )
        self.lbl_nt_adj_empty.pack_forget()

        self.tree_nt_adj = self._create_financial_treeview(
            self.notes_inner,
            columns=(
                ("entry_no", "No. Jurnal", 140, 110, False, "w"),
                ("entry_date", "Tanggal", 110, 95, False, "w"),
                ("description", "Keterangan", 260, 160, True, "w"),
                ("amount", "Nilai", 180, 130, False, "e"),
            ),
            show_scrollbar=False,
            pad=(SP_12, (SP_0, SP_12)),
        )

        # Bagian 4: Uji Integritas Laporan
        tk.Label(
            self.notes_inner,
            text="4. Hasil Uji Integritas Laporan",
            font=font_px(FONT_SIZE_BODY, "bold"),
            fg=TEXT_PRIMARY,
            bg=BG_SURFACE_CARD,
            anchor="w",
        ).pack(fill="x", padx=SP_12, pady=(SP_0, SP_4))

        self.tree_nt_integrity = self._create_financial_treeview(
            self.notes_inner,
            columns=(
                ("check", "Pemeriksaan", 280, 180, True, "w"),
                ("result", "Hasil", 180, 140, False, "w"),
                ("discrepancy", "Selisih", 180, 130, False, "e"),
            ),
            show_scrollbar=False,
            pad=(SP_12, (SP_0, SP_12)),
        )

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

        run_in_background(_fetch, on_done=_on_done, on_error=_on_err, root=self, channel="report_financial_view:bg_2")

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

        run_in_background(_fetch, on_done=_on_done, on_error=_on_err, root=self, channel="report_financial_view:bg_3")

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
            self.bs_status_banner.configure(bg=BG_SURFACE_CARD)
            self.lbl_bs_status.configure(text="Menunggu Data Neraca", fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD)
            self.lbl_bs_total_assets.configure(text=self._format_financial_amount(0.0))
            self.lbl_bs_total_liab_eq.configure(text=self._format_financial_amount(0.0))
            for tree in (self.tree_bs_assets, self.tree_bs_liab_eq):
                self._populate_financial_treeview(
                    tree,
                    [],
                    empty_title="Belum ada data neraca",
                    empty_subtitle="Pilih tanggal cut-off lalu muat ulang data.",
                )
            return

        is_bal = bs.get("is_balanced", False)
        disc = float(bs.get("discrepancy", 0.0) or 0.0)
        as_of_str = bs.get("as_of_date", "")

        if is_bal:
            self.bs_status_banner.configure(bg=BG_SUCCESS)
            self.lbl_bs_status.configure(
                text=f"Neraca Seimbang: Total Aset == Total Liabilitas & Ekuitas (per {as_of_str})",
                fg=TEXT_SUCCESS,
                bg=BG_SUCCESS,
            )
        else:
            self.bs_status_banner.configure(bg=BG_ERROR)
            self.lbl_bs_status.configure(
                text=f"Neraca Tidak Seimbang! Selisih: {self._format_financial_amount(disc)} (per {as_of_str})",
                fg=TEXT_ERROR,
                bg=BG_ERROR,
            )

        asset_rows, liab_eq_rows = self._build_balance_sheet_rows(bs)
        self._populate_financial_treeview(
            self.tree_bs_assets,
            asset_rows,
            empty_title="Belum ada data neraca",
            empty_subtitle="Pilih tanggal cut-off lalu muat ulang data.",
        )
        self._populate_financial_treeview(
            self.tree_bs_liab_eq,
            liab_eq_rows,
            empty_title="Belum ada data neraca",
            empty_subtitle="Pilih tanggal cut-off lalu muat ulang data.",
        )

        assets = bs.get("assets") or {}
        self.lbl_bs_total_assets.configure(
            text=self._format_financial_amount(float(assets.get("total_assets") or 0.0))
        )
        self.lbl_bs_total_liab_eq.configure(
            text=self._format_financial_amount(float(bs.get("total_liabilities_and_equity") or 0.0))
        )

    def _render_income_statement(self):
        pnl = self.report_data.get("income_statement")
        if not pnl:
            self.badge_is_estimated.pack_forget()
            self.banner_is_pending_eod.pack_forget()
            self.banner_is_estimated.pack_forget()
            self.lbl_is_footnote.pack_forget()
            self._populate_financial_treeview(
                self.tree_is,
                [],
                empty_title="Belum ada data laba rugi",
                empty_subtitle="Pilih periode lalu muat ulang data.",
            )
            return

        s_str = pnl.get("start_date", "")
        e_str = pnl.get("end_date", "")
        self.lbl_is_summary.configure(text=f"Laporan Laba Rugi Komprehensif Periode {s_str} s/d {e_str}")

        pending_cnt = int(pnl.get("pending_eod_count", 0) or 0)
        if pending_cnt > 0:
            pending_amt = float(pnl.get("pending_eod_sales", 0.0) or 0.0)
            self.lbl_banner_is_pending_eod.configure(
                text=(
                    f"Info: {pending_cnt} transaksi ({self._format_financial_amount(pending_amt)}) belum tutup hari (EOD). "
                    "Penjualan POS & kas shift baru masuk Buku Besar (GL) setelah Tutup Hari."
                )
            )
            self.banner_is_pending_eod.pack(fill="x", padx=SP_8, pady=(SP_0, SP_4), before=self.card_is)
        else:
            self.banner_is_pending_eod.pack_forget()

        is_estimated = bool(pnl.get("is_costing_estimated", False))
        cutover_date = pnl.get("costing_cutover_date")
        cutover_str = cutover_date.strftime("%d/%m/%Y") if hasattr(cutover_date, "strftime") else str(cutover_date or "")

        if is_estimated:
            self.badge_is_estimated.pack(side="right", padx=(SP_8, SP_0))
            self.lbl_banner_is_estimated.configure(
                text=(
                    f"Peringatan Estimasi HPP & Laba Kotor: "
                    f"Periode laporan mencakup transaksi sebelum implementasi sistem Moving Average Costing ({cutover_str}). "
                    "Nilai HPP dan Laba Kotor untuk transaksi historis dihitung menggunakan estimasi harga beli saat migrasi bootstrap."
                )
            )
            self.banner_is_estimated.pack(fill="x", padx=SP_8, pady=(SP_0, SP_4), before=self.card_is)
            self.lbl_is_footnote.configure(
                text=(
                    "* Catatan: HPP dan Laba Kotor sebagian/seluruhnya mencakup transaksi historis "
                    f"sebelum tanggal aktivasi costing ({cutover_str}) berbasis estimasi bootstrap."
                )
            )
            self.lbl_is_footnote.pack(side="bottom", fill="x", padx=SP_12, pady=(SP_0, SP_8))
        else:
            self.badge_is_estimated.pack_forget()
            self.banner_is_estimated.pack_forget()
            self.lbl_is_footnote.pack_forget()

        self._populate_financial_treeview(
            self.tree_is,
            self._build_income_statement_rows(pnl),
            empty_title="Belum ada data laba rugi",
            empty_subtitle="Pilih periode lalu muat ulang data.",
        )

    def _render_equity(self):
        eq = self.report_data.get("equity")
        if not eq:
            self._populate_financial_treeview(
                self.tree_eq,
                [],
                empty_title="Belum ada data perubahan ekuitas",
                empty_subtitle="Pilih tahun buku lalu muat ulang data.",
            )
            return

        year = eq.get("year", today_wib().year)
        self.lbl_eq_summary.configure(text=f"Laporan Perubahan Ekuitas Pemilik Tahun {year}")
        self._populate_financial_treeview(
            self.tree_eq,
            self._build_equity_rows(eq),
            empty_title="Belum ada data perubahan ekuitas",
            empty_subtitle="Pilih tahun buku lalu muat ulang data.",
        )

    def _render_cash_flow(self):
        cf = self.report_data.get("cash_flow")
        if not cf:
            self._populate_financial_treeview(
                self.tree_cf,
                [],
                empty_title="Belum ada data arus kas",
                empty_subtitle="Pilih periode lalu muat ulang data.",
            )
            return

        s_str = cf.get("start_date", "")
        e_str = cf.get("end_date", "")
        self.lbl_cf_summary.configure(text=f"Laporan Arus Kas (Metode Langsung) Periode {s_str} s/d {e_str}")
        self._populate_financial_treeview(
            self.tree_cf,
            self._build_cash_flow_rows(cf),
            empty_title="Belum ada data arus kas",
            empty_subtitle="Pilih periode lalu muat ulang data.",
        )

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
        for child in self.notes_policy_frame.winfo_children():
            child.destroy()
        self._notes_policy_desc_labels = []

        nt = self.report_data.get("notes")
        if not nt:
            self.lbl_nt_adj_title.configure(text="3. Jurnal Koreksi & Penyesuaian (0 transaksi tercatat)")
            self.lbl_nt_adj_empty.pack_forget()
            self._populate_financial_treeview(self.tree_nt_material, [], auto_height=True)
            self._populate_financial_treeview(self.tree_nt_adj, [], auto_height=True)
            self._populate_financial_treeview(self.tree_nt_integrity, [], auto_height=True)
            return

        # 1. Kebijakan Akuntansi (grid label 2 kolom membungkus)
        tk.Label(
            self.notes_policy_frame,
            text="Uraian",
            font=font_px(FONT_SIZE_BODY, "bold"),
            fg=TEXT_PRIMARY,
            bg=BG_STATUS_BAR,
            anchor="w",
            padx=SP_12,
            pady=SP_4,
        ).grid(row=0, column=0, sticky="nsew")
        tk.Label(
            self.notes_policy_frame,
            text="Keterangan",
            font=font_px(FONT_SIZE_BODY, "bold"),
            fg=TEXT_PRIMARY,
            bg=BG_STATUS_BAR,
            anchor="w",
            padx=SP_12,
            pady=SP_4,
        ).grid(row=0, column=1, sticky="nsew")

        wrap_w = max(scale_dpi(260), self.notes_canvas.winfo_width() - scale_dpi(260))
        for r_idx, (label_txt, desc_txt) in enumerate(self._build_notes_policy_rows(nt), start=1):
            tk.Label(
                self.notes_policy_frame,
                text=label_txt,
                font=font_px(FONT_SIZE_BODY, "bold"),
                fg=TEXT_PRIMARY,
                bg=BG_SURFACE_CARD,
                anchor="nw",
                padx=SP_12,
                pady=SP_4,
            ).grid(row=r_idx, column=0, sticky="nsew")
            lbl_desc = tk.Label(
                self.notes_policy_frame,
                text=desc_txt,
                font=font_px(FONT_SIZE_BODY),
                fg=TEXT_PRIMARY,
                bg=BG_SURFACE_CARD,
                anchor="nw",
                justify="left",
                wraplength=wrap_w,
                padx=SP_12,
                pady=SP_4,
            )
            lbl_desc.grid(row=r_idx, column=1, sticky="nsew")
            self._notes_policy_desc_labels.append(lbl_desc)

        # 2. Akun Material
        material_rows = self._build_notes_material_rows(nt)
        self._populate_financial_treeview(self.tree_nt_material, material_rows, auto_height=True)

        # 3. Jurnal Koreksi & Penyesuaian
        adj_rows, adj_total = self._build_notes_adjustment_rows(nt)
        if adj_total > 10:
            self.lbl_nt_adj_title.configure(
                text=f"3. Jurnal Koreksi & Penyesuaian (menampilkan 10 dari {adj_total} transaksi tercatat)"
            )
        else:
            self.lbl_nt_adj_title.configure(
                text=f"3. Jurnal Koreksi & Penyesuaian ({adj_total} transaksi tercatat)"
            )

        if adj_rows:
            self.lbl_nt_adj_empty.pack_forget()
            self.tree_nt_adj.master.pack(fill="x", padx=SP_12, pady=(SP_0, SP_12), after=self.lbl_nt_adj_title)
            self._populate_financial_treeview(self.tree_nt_adj, adj_rows, auto_height=True)
        else:
            self._populate_financial_treeview(self.tree_nt_adj, [], auto_height=True)
            self.tree_nt_adj.master.pack_forget()
            self.lbl_nt_adj_empty.pack(fill="x", padx=SP_12, pady=(SP_0, SP_12), after=self.lbl_nt_adj_title)

        # 4. Uji Integritas
        integrity_rows = self._build_notes_integrity_rows(nt)
        self._populate_financial_treeview(self.tree_nt_integrity, integrity_rows, auto_height=True)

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

        run_in_background(_bg_task, on_done=_on_done, on_error=_on_error, root=self, channel="report_financial_view:bg_4")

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
        <strong>Catatan Transisi Costing (MIG-127):</strong> Periode laporan mencakup transaksi sebelum tanggal aktivasi costing ({esc_c_str}). Nilai HPP dan Laba Kotor untuk transaksi historis disajikan berdasarkan estimasi harga beli saat migrasi bootstrap.
    </div>
        """ if is_est else ""
        est_tag_html = f" <span style='color:{COLOR_WARNING}; font-size:8.5pt; font-weight:normal;'>[Estimasi Historis]</span>" if is_est else ""
        pending_eod_count = int(pnl.get("pending_eod_count") or 0)
        pending_eod_banner_html = f"""
    <div style="background:{BG_WARNING}; border:1px solid {BORDER_WARNING_LIGHT}; border-left:4px solid {COLOR_WARNING}; padding:8px 12px; margin-bottom:12px; font-size:9.5pt; color:{TEXT_WARNING}; border-radius:4px;">
        <strong>Catatan Tutup Hari (EOD):</strong> Terdapat {pending_eod_count} tanggal transaksi pada periode ini yang belum diselesaikan EOD-nya. Angka HPP dan penjualan belum mencerminkan jurnal penutup harian untuk tanggal tersebut.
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

        run_in_background(_bg_write, on_done=lambda _: None, on_error=_on_err, root=self, channel="report_financial_view:bg_5")
