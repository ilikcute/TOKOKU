"""Tests for ReportFinancialView Balance Sheet Treeview conversion."""

import copy
import tkinter as tk
from unittest.mock import MagicMock, patch

import pytest

from desktop.styles import (
    BG_ERROR,
    BG_SUCCESS,
    COLOR_PRIMARY_SOFT,
    TEXT_ERROR,
    TEXT_SUCCESS,
    apply_ttk_theme,
    scale_dpi,
)
from desktop.views.report_financial_view import ReportFinancialView


@pytest.fixture(scope="module")
def root_tk():
    root = tk.Tk()
    root.geometry("1366x768")
    apply_ttk_theme(root)
    yield root
    root.destroy()


def _make_view(
    root_tk,
    balance_sheet_payload=None,
    income_statement_payload=None,
    equity_payload=None,
    cash_flow_payload=None,
    notes_payload=None,
):
    def _run_now(fn, on_done=None, on_error=None, root=None, channel=None):
        res = fn()
        if on_done:
            on_done(res)

    mock_win = MagicMock()
    with (
        patch("desktop.views.report_financial_view.api_client") as mock_api,
        patch("desktop.views.report_financial_view.run_in_background", side_effect=_run_now),
    ):
        mock_api.get_stores.return_value = [{"id": 1, "name": "Toko Pusat"}]
        mock_api.get_balance_sheet.return_value = balance_sheet_payload or {
            "assets": {}, "liabilities": {}, "equity": {}, "is_balanced": True
        }
        mock_api.get_income_statement.return_value = income_statement_payload or {
            "gross_sales": 0.0,
            "sales_deductions": {},
            "net_sales": 0.0,
            "cogs": 0.0,
            "gross_profit": 0.0,
            "operating_expenses": {},
            "operating_income": 0.0,
            "other_income": {},
            "other_expenses": {},
            "net_income": 0.0,
        }
        mock_api.get_equity_statement.return_value = equity_payload or {"year": 2026}
        mock_api.get_cash_flow_statement.return_value = cash_flow_payload or {
            "operating_activities": {},
            "investing_activities": {},
            "financing_activities": {},
        }
        mock_api.get_trial_balance.return_value = {"rows": [], "is_balanced": True}
        mock_api.get_financial_notes.return_value = notes_payload or {
            "policies": {},
            "cash_and_equivalents": {},
            "accounts_payable": {},
            "accounts_receivable": {},
            "inventory_valuation": {},
            "adjustments_and_corrections": [],
            "integrity_checks": {},
        }
        view = ReportFinancialView(root_tk, mock_win)
    return view


def _dump_tree(tree):
    rows = []
    for iid in tree.get_children():
        vals = tuple(tree.item(iid, "values"))
        tags = tuple(tree.item(iid, "tags"))
        rows.append((vals, tags))
    return rows


def test_balance_sheet_treeviews_match_report_data_balanced(root_tk):
    payload = {
        "as_of_date": "2026-12-28",
        "is_balanced": True,
        "discrepancy": 0.0,
        "assets": {
            "current_assets": [
                {"code": "1101", "name": "Kas Besar", "net_amount": 1500000.0, "amount": 999.0},
                {"code": "1102", "name": "Bank BCA", "net_amount": None, "amount": 500000.0},
            ],
            "total_current_assets": 2000000.0,
            "fixed_assets": [
                {"code": "1201", "name": "Peralatan Toko", "net_amount": 1000000.0},
            ],
            "total_fixed_assets": 1000000.0,
            "total_assets": 3000000.0,
        },
        "liabilities": {
            "current_liabilities": [
                {"code": "2101", "name": "Utang Usaha", "amount": 800000.0},
            ],
            "total_current_liabilities": 800000.0,
            "long_term_liabilities": [
                {"code": "2201", "name": "Utang Bank", "amount": 200000.0},
            ],
            "total_long_term_liabilities": 200000.0,
            "total_liabilities": 1000000.0,
        },
        "equity": {
            "items": [
                {"code": "3101", "name": "Modal Pemilik", "net_amount": 2000000.0},
            ],
            "total_equity": 2000000.0,
        },
        "total_liabilities_and_equity": 3000000.0,
    }

    view = _make_view(root_tk, payload)
    try:
        indent = view._FIN_INDENT
        asset_rows = _dump_tree(view.tree_bs_assets)
        liab_rows = _dump_tree(view.tree_bs_liab_eq)

        assert asset_rows == [
            (("", "Aset Lancar", ""), ("group",)),
            (("1101", f"{indent}Kas Besar", "Rp 1.500.000"), ("item",)),
            (("1102", f"{indent}Bank BCA", "Rp 500.000"), ("item",)),
            (("", "Total Aset Lancar", "Rp 2.000.000"), ("subtotal",)),
            (("", "Aset Tetap (Neto)", ""), ("group",)),
            (("1201", f"{indent}Peralatan Toko", "Rp 1.000.000"), ("item",)),
            (("", "Total Aset Tetap Neto", "Rp 1.000.000"), ("subtotal",)),
            (("", "Total Aset (Aktiva)", "Rp 3.000.000"), ("total",)),
        ]
        assert liab_rows == [
            (("", "Kewajiban Jangka Pendek", ""), ("group",)),
            (("2101", f"{indent}Utang Usaha", "Rp 800.000"), ("item",)),
            (("", "Total Kewajiban Lancar", "Rp 800.000"), ("subtotal",)),
            (("", "Kewajiban Jangka Panjang", ""), ("group",)),
            (("2201", f"{indent}Utang Bank", "Rp 200.000"), ("item",)),
            (("", "Total Kewajiban Jangka Panjang", "Rp 200.000"), ("subtotal",)),
            (("", "Total Kewajiban", "Rp 1.000.000"), ("subtotal",)),
            (("", "Ekuitas (Modal Pemilik)", ""), ("group",)),
            (("3101", f"{indent}Modal Pemilik", "Rp 2.000.000"), ("item",)),
            (("", "Total Ekuitas", "Rp 2.000.000"), ("subtotal",)),
            (("", "Total Kewajiban & Ekuitas", "Rp 3.000.000"), ("total",)),
        ]

        # Pastikan tidak ada baris pemisah teks (---, ===, ...)
        for vals, _ in asset_rows + liab_rows:
            joined = " ".join(vals)
            assert "---" not in joined
            assert "===" not in joined
            assert "..." not in joined

        assert view.bs_status_banner.cget("bg") == BG_SUCCESS
        assert view.lbl_bs_status.cget("fg") == TEXT_SUCCESS
        assert "Neraca Seimbang" in view.lbl_bs_status.cget("text")
        assert view.lbl_bs_total_assets.cget("text") == "Rp 3.000.000"
        assert view.lbl_bs_total_liab_eq.cget("text") == "Rp 3.000.000"
        assert str(view.tree_bs_assets.tag_configure("total", "background")) == COLOR_PRIMARY_SOFT
        assert str(view.tree_bs_liab_eq.tag_configure("total", "background")) == COLOR_PRIMARY_SOFT
    finally:
        view.destroy()


def test_balance_sheet_omits_long_term_liabilities_when_empty(root_tk):
    payload = {
        "as_of_date": "2026-12-28",
        "is_balanced": True,
        "discrepancy": 0.0,
        "assets": {
            "current_assets": [{"code": "1101", "name": "Kas", "net_amount": 500000.0}],
            "total_current_assets": 500000.0,
            "fixed_assets": [],
            "total_fixed_assets": 0.0,
            "total_assets": 500000.0,
        },
        "liabilities": {
            "current_liabilities": [{"code": "2101", "name": "Utang Dagang", "amount": 200000.0}],
            "total_current_liabilities": 200000.0,
            "long_term_liabilities": [],
            "total_long_term_liabilities": 0.0,
            "total_liabilities": 200000.0,
        },
        "equity": {
            "items": [{"code": "3101", "name": "Modal", "net_amount": 300000.0}],
            "total_equity": 300000.0,
        },
        "total_liabilities_and_equity": 500000.0,
    }

    view = _make_view(root_tk, payload)
    try:
        liab_names = [vals[1] for vals, _ in _dump_tree(view.tree_bs_liab_eq)]
        assert "Kewajiban Jangka Panjang" not in liab_names
        assert "Total Kewajiban Jangka Panjang" not in liab_names
        assert len(liab_names) == 8
    finally:
        view.destroy()


def test_balance_sheet_unbalanced_shows_discrepancy_and_error_banner(root_tk):
    payload = {
        "as_of_date": "2026-12-28",
        "is_balanced": False,
        "discrepancy": 75000.0,
        "assets": {
            "current_assets": [{"code": "1101", "name": "Kas", "net_amount": 1075000.0}],
            "total_current_assets": 1075000.0,
            "fixed_assets": [],
            "total_fixed_assets": 0.0,
            "total_assets": 1075000.0,
        },
        "liabilities": {
            "current_liabilities": [{"code": "2101", "name": "Utang Usaha", "amount": 400000.0}],
            "total_current_liabilities": 400000.0,
            "long_term_liabilities": [],
            "total_liabilities": 400000.0,
        },
        "equity": {
            "items": [{"code": "3101", "name": "Modal Awal", "net_amount": 600000.0}],
            "total_equity": 600000.0,
        },
        "total_liabilities_and_equity": 1000000.0,
    }

    view = _make_view(root_tk, payload)
    try:
        assert view.bs_status_banner.cget("bg") == BG_ERROR
        assert view.lbl_bs_status.cget("fg") == TEXT_ERROR
        status_text = view.lbl_bs_status.cget("text")
        assert "Tidak Seimbang" in status_text
        assert "Rp 75.000" in status_text

        asset_rows = _dump_tree(view.tree_bs_assets)
        liab_rows = _dump_tree(view.tree_bs_liab_eq)
        assert asset_rows[-1] == (("", "Total Aset (Aktiva)", "Rp 1.075.000"), ("total",))
        assert liab_rows[-1] == (("", "Total Kewajiban & Ekuitas", "Rp 1.000.000"), ("total",))
        assert view.lbl_bs_total_assets.cget("text") == "Rp 1.075.000"
        assert view.lbl_bs_total_liab_eq.cget("text") == "Rp 1.000.000"
    finally:
        view.destroy()


def test_balance_sheet_negative_values_formatted_in_parentheses_without_mutating_data(root_tk):
    payload = {
        "as_of_date": "2026-12-28",
        "is_balanced": False,
        "discrepancy": -50000.0,
        "assets": {
            "current_assets": [{"code": "1101", "name": "Kas Kecil", "net_amount": -0.0}],
            "total_current_assets": 0.0,
            "fixed_assets": [
                {"code": "1209", "name": "Akumulasi Penyusutan", "net_amount": -2500000.0},
            ],
            "total_fixed_assets": -2500000.0,
            "total_assets": -2500000.0,
        },
        "liabilities": {
            "current_liabilities": [],
            "total_current_liabilities": 0.0,
            "long_term_liabilities": [],
            "total_liabilities": 0.0,
        },
        "equity": {
            "items": [
                {"code": "3301", "name": "Rugi Tahun Berjalan", "net_amount": -1250000.0},
            ],
            "total_equity": -1250000.0,
        },
        "total_liabilities_and_equity": -1250000.0,
    }
    snapshot = copy.deepcopy(payload)

    view = _make_view(root_tk, payload)
    try:
        asset_amounts = {vals[0] or vals[1]: vals[2] for vals, _ in _dump_tree(view.tree_bs_assets)}
        liab_amounts = {vals[0] or vals[1]: vals[2] for vals, _ in _dump_tree(view.tree_bs_liab_eq)}

        assert asset_amounts["1101"] == "Rp 0"
        assert asset_amounts["1209"] == "(Rp 2.500.000)"
        assert asset_amounts["Total Aset Tetap Neto"] == "(Rp 2.500.000)"
        assert asset_amounts["Total Aset (Aktiva)"] == "(Rp 2.500.000)"

        assert liab_amounts["3301"] == "(Rp 1.250.000)"
        assert liab_amounts["Total Ekuitas"] == "(Rp 1.250.000)"
        assert liab_amounts["Total Kewajiban & Ekuitas"] == "(Rp 1.250.000)"

        assert "(Rp 50.000)" in view.lbl_bs_status.cget("text")
        assert view.lbl_bs_total_assets.cget("text") == "(Rp 2.500.000)"
        assert view.lbl_bs_total_liab_eq.cget("text") == "(Rp 1.250.000)"

        # Data sumber tidak termutasi (ekspor & cetak tetap menerima float negatif asli)
        assert view.report_data["balance_sheet"] == snapshot
        assert view.report_data["balance_sheet"]["assets"]["fixed_assets"][0]["net_amount"] == -2500000.0
        assert view.report_data["balance_sheet"]["equity"]["total_equity"] == -1250000.0
        assert view.report_data["balance_sheet"]["discrepancy"] == -50000.0
    finally:
        view.destroy()


def test_balance_sheet_layout_columns_and_pinned_totals_visible(root_tk):
    many_assets = [
        {"code": f"11{i:02d}", "name": f"Akun Kas Cabang {i}", "net_amount": 10000.0}
        for i in range(1, 26)
    ]
    payload = {
        "as_of_date": "2026-12-28",
        "is_balanced": True,
        "discrepancy": 0.0,
        "assets": {
            "current_assets": many_assets,
            "total_current_assets": 250000.0,
            "fixed_assets": [],
            "total_fixed_assets": 0.0,
            "total_assets": 250000.0,
        },
        "liabilities": {
            "current_liabilities": [],
            "total_current_liabilities": 0.0,
            "long_term_liabilities": [],
            "total_liabilities": 0.0,
        },
        "equity": {
            "items": [{"code": "3101", "name": "Modal", "net_amount": 250000.0}],
            "total_equity": 250000.0,
        },
        "total_liabilities_and_equity": 250000.0,
    }

    view = _make_view(root_tk, payload)
    try:
        view.pack(fill="both", expand=True)
        root_tk.update_idletasks()
        root_tk.update()

        assert view.tree_bs_assets.column("code", "width") == scale_dpi(100)
        assert view.tree_bs_assets.column("amount", "width") == scale_dpi(180)
        assert view.tree_bs_liab_eq.column("code", "width") == scale_dpi(100)
        assert view.tree_bs_liab_eq.column("amount", "width") == scale_dpi(180)

        assert view.tree_bs_assets.winfo_width() > 0
        assert view.tree_bs_liab_eq.winfo_width() > 0
        assert view.lbl_bs_total_assets.winfo_height() > 0
        assert view.lbl_bs_total_liab_eq.winfo_height() > 0

        # Bar total tersemat berada di bawah area Treeview dan di dalam batas panel masing-masing
        assert view.lbl_bs_total_assets.winfo_rooty() >= view.tree_bs_assets.winfo_rooty() + view.tree_bs_assets.winfo_height()
        assert view.lbl_bs_total_liab_eq.winfo_rooty() >= view.tree_bs_liab_eq.winfo_rooty() + view.tree_bs_liab_eq.winfo_height()
        assert view.lbl_bs_total_assets.winfo_rooty() + view.lbl_bs_total_assets.winfo_height() <= view.tab_bs.winfo_rooty() + view.tab_bs.winfo_height()
        assert view.lbl_bs_total_liab_eq.winfo_rooty() + view.lbl_bs_total_liab_eq.winfo_height() <= view.tab_bs.winfo_rooty() + view.tab_bs.winfo_height()
    finally:
        view.destroy()


def test_income_statement_treeview_banners_and_negative_values(root_tk):
    pnl = {
        "start_date": "2026-12-01",
        "end_date": "2026-12-28",
        "pending_eod_count": 3,
        "pending_eod_sales": 450000.0,
        "is_costing_estimated": True,
        "costing_cutover_date": "2026-11-15",
        "gross_sales": 1000000.0,
        "sales_deductions": {
            "sales_returns": 50000.0,
            "sales_discounts": 25000.0,
            "sales_allowance": 5000.0,
        },
        "net_sales": 920000.0,
        "cogs": 700000.0,
        "gross_profit": 220000.0,
        "operating_expenses": {
            "items": [
                {"code": "6101", "name": "Gaji Karyawan", "amount": 300000.0},
                {"code": "6102", "name": "Listrik & Air", "amount": 50000.0},
            ],
            "total": 350000.0,
        },
        "operating_income": -130000.0,
        "other_income": {"total": 10000.0},
        "other_expenses": {"total": 20000.0},
        "net_income": -140000.0,
    }
    snapshot = copy.deepcopy(pnl)
    view = _make_view(root_tk, income_statement_payload=pnl)
    try:
        view.pack(fill="both", expand=True)
        view.notebook.select(1)
        view._render_active_tab()
        root_tk.update_idletasks()

        rows = _dump_tree(view.tree_is)
        # 17 baris tetap + 2 beban operasional
        assert len(rows) == 19
        assert rows[0] == (("", "I. Pendapatan Usaha", ""), ("group",))
        assert rows[7][0][1] == "II. Harga Pokok Penjualan (HPP) [Estimasi Historis]"
        assert rows[9][0][1] == "Laba Kotor (Gross Profit) *"
        assert rows[14] == (("", "Laba Usaha (Operating Income)", "(Rp 130.000)"), ("subtotal",))
        assert rows[-1] == (("", "Laba / (Rugi) Bersih Tahun Berjalan", "(Rp 140.000)"), ("total",))

        assert view.banner_is_pending_eod.winfo_manager() == "pack"
        assert "3 transaksi" in view.lbl_banner_is_pending_eod.cget("text")
        assert "Rp 450.000" in view.lbl_banner_is_pending_eod.cget("text")

        assert view.banner_is_estimated.winfo_manager() == "pack"
        assert view.badge_is_estimated.winfo_manager() == "pack"
        assert view.lbl_is_footnote.winfo_manager() == "pack"
        assert "2026-11-15" in view.lbl_banner_is_estimated.cget("text")
        assert "2026-11-15" in view.lbl_is_footnote.cget("text")

        assert view.report_data["income_statement"] == snapshot
    finally:
        view.destroy()


def test_equity_statement_treeview_rows_and_negative_withdrawals(root_tk):
    eq = {
        "year": 2026,
        "beginning_equity": 1000000.0,
        "additional_capital": 500000.0,
        "net_income": -140000.0,
        "withdrawals": 200000.0,
        "ending_equity": 1160000.0,
    }
    snapshot = copy.deepcopy(eq)
    view = _make_view(root_tk, equity_payload=eq)
    try:
        view.notebook.select(2)
        view._render_active_tab()
        rows = _dump_tree(view.tree_eq)
        assert len(rows) == 5
        assert rows[0] == (("", "1. Modal Awal Pemilik (per 1 Januari 2026)", "Rp 1.000.000"), ("item",))
        assert rows[2] == (("", "3. (+/-) Laba / (Rugi) Bersih Tahun Berjalan", "(Rp 140.000)"), ("item",))
        assert rows[3] == (("", "4. (-) Pengambilan Prive / Bagi Laba Pemilik", "(Rp 200.000)"), ("item",))
        assert rows[4] == (("", "5. Modal Akhir Pemilik (per 31 Desember 2026)", "Rp 1.160.000"), ("total",))
        assert "3401" in view.lbl_eq_note.cget("text")
        assert view.report_data["equity"] == snapshot
    finally:
        view.destroy()


def test_cash_flow_treeview_rows_and_outflows_in_parentheses(root_tk):
    cf = {
        "start_date": "2026-12-01",
        "end_date": "2026-12-28",
        "beginning_cash": 500000.0,
        "operating_activities": {
            "cash_from_sales": 900000.0,
            "cash_for_suppliers": 600000.0,
            "cash_for_refunds": 50000.0,
            "cash_for_operations": 350000.0,
            "net_cash": -100000.0,
        },
        "investing_activities": {
            "equipment_purchase": 200000.0,
            "net_cash": -200000.0,
        },
        "financing_activities": {
            "net_cash": 150000.0,
        },
        "net_change_in_cash": -150000.0,
        "ending_cash": 350000.0,
    }
    snapshot = copy.deepcopy(cf)
    view = _make_view(root_tk, cash_flow_payload=cf)
    try:
        view.notebook.select(3)
        view._render_active_tab()
        rows = _dump_tree(view.tree_cf)
        assert len(rows) == 15
        assert rows[0] == (("", "Saldo Kas & Setara Kas Awal Periode", "Rp 500.000"), ("subtotal",))
        assert rows[3][0][2] == "(Rp 600.000)"
        assert rows[4][0][2] == "(Rp 50.000)"
        assert rows[5][0][2] == "(Rp 350.000)"
        assert rows[6] == (("", "Arus Kas Bersih dari Aktivitas Operasi", "(Rp 100.000)"), ("subtotal",))
        assert rows[8][0][2] == "(Rp 200.000)"
        assert rows[9] == (("", "Arus Kas Bersih dari Aktivitas Investasi", "(Rp 200.000)"), ("subtotal",))
        assert rows[13] == (("", "Kenaikan / (Penurunan) Bersih Kas", "(Rp 150.000)"), ("subtotal",))
        assert rows[14] == (("", "Saldo Kas & Setara Kas Akhir Periode", "Rp 350.000"), ("total",))
        assert view.report_data["cash_flow"] == snapshot
    finally:
        view.destroy()


def test_notes_calk_four_sections_tables_and_policy_grid(root_tk):
    adjs = [
        {
            "entry_no": f"JRN-{i:03d}",
            "entry_date": "2026-12-20",
            "description": f"Penyesuaian {i}",
            "amount": 10000.0 * i,
        }
        for i in range(1, 15)
    ]
    notes = {
        "policies": {
            "accounting_standard": "SAK EMKM",
            "costing_method": "Moving Average",
            "inventory_system": "Perpetual",
            "revenue_recognition": "Akrual Ritel",
        },
        "costing_bootstrap_note": "Cutover HPP aktif sejak 15 Nov 2026 untuk seluruh transaksi baru.",
        "cash_and_equivalents": {
            "total": 1500000.0,
            "items": [
                {"code": "1101", "name": "Kas Besar", "balance": 1000000.0},
                {"code": "1102", "name": "Bank BCA", "balance": 500000.0},
            ],
        },
        "accounts_payable": {"total_amount": 400000.0, "open_invoices_count": 2},
        "accounts_receivable": {"total_amount": 250000.0, "open_invoices_count": 1},
        "inventory_valuation": {"gl_inventory_balance": 3000000.0},
        "adjustments_and_corrections": adjs,
        "integrity_checks": {
            "balance_sheet_balanced": False,
            "balance_sheet_discrepancy": -25000.0,
            "cash_flow_reconciled": True,
            "equity_reconciled": True,
        },
    }
    view = _make_view(root_tk, notes_payload=notes)
    try:
        view.notebook.select(5)
        view._render_active_tab()

        # Bagian 1: Kebijakan akuntansi pakai grid label (2 header + 5*2 isi = 12 label)
        assert len(view._notes_policy_desc_labels) == 5
        assert len(view.notes_policy_frame.winfo_children()) == 12

        # Bagian 2: Akun material (8 tetap + 2 item kas = 10 baris)
        mat_rows = _dump_tree(view.tree_nt_material)
        assert len(mat_rows) == 10
        assert "2 dokumen" in mat_rows[5][0][1]
        assert "1 dokumen" in mat_rows[7][0][1]
        assert mat_rows[9][0][2] == "Rp 3.000.000"

        # Bagian 3: Jurnal koreksi (>10 menampilkan "10 dari 14")
        adj_rows = _dump_tree(view.tree_nt_adj)
        assert len(adj_rows) == 10
        assert "10 dari 14" in view.lbl_nt_adj_title.cget("text")

        # Bagian 4: Uji integritas (3 baris, selisih negatif dalam kurung)
        int_rows = _dump_tree(view.tree_nt_integrity)
        assert len(int_rows) == 3
        assert int_rows[0] == (("Keseimbangan Neraca (A = L + E)", "Terdapat Selisih", "(Rp 25.000)"), ("item",))

        # Cek kasus 0 jurnal koreksi
        view.report_data["notes"]["adjustments_and_corrections"] = []
        view._render_notes()
        assert len(_dump_tree(view.tree_nt_adj)) == 0
        assert "(0 transaksi tercatat)" in view.lbl_nt_adj_title.cget("text")
        assert view.lbl_nt_adj_empty.winfo_manager() == "pack"
    finally:
        view.destroy()
