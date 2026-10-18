import os
import sys
from unittest.mock import MagicMock, patch

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import pytest
import tkinter as tk
from desktop.views.accounting_coa_view import AccountingCoAView, AccountFormModal
from desktop.views.accounting_journal_view import AccountingJournalView, ManualJournalModal
from desktop.views.accounting_opening_balance_modal import AccountingOpeningBalanceModal


def _run_now(fn, on_done=None, on_error=None, root=None):
    try:
        res = fn()
        if on_done:
            on_done(res)
    except Exception as exc:
        if on_error:
            on_error(exc)


def test_accounting_coa_view_gui():
    try:
        root = tk.Tk()
        root.withdraw()
    except tk.TclError:
        pytest.skip("Tkinter display not available")

    mock_app = MagicMock()
    with patch("desktop.views.accounting_coa_view.api_client") as mock_api, \
         patch("desktop.views.accounting_coa_view.run_in_background", side_effect=_run_now):
        mock_api.get_coa.return_value = [
            {"id": 1, "code": "1101", "name": "Kas Toko", "account_type": "ASET", "normal_balance": "DEBIT", "report_group": "Kas", "is_cash": True, "is_system": True, "is_active": True},
            {"id": 2, "code": "2101", "name": "Utang Usaha", "account_type": "KEWAJIBAN", "normal_balance": "KREDIT", "report_group": "Utang Lancar", "is_cash": False, "is_system": True, "is_active": True},
            {"id": 3, "code": "3101", "name": "Modal Pemilik", "account_type": "EKUITAS", "normal_balance": "KREDIT", "report_group": "Ekuitas", "is_cash": False, "is_system": True, "is_active": True},
            {"id": 4, "code": "4101", "name": "Penjualan Toko", "account_type": "PENDAPATAN", "normal_balance": "KREDIT", "report_group": "Penjualan", "is_cash": False, "is_system": True, "is_active": True},
            {"id": 5, "code": "5101", "name": "HPP", "account_type": "BEBAN", "normal_balance": "DEBIT", "report_group": "HPP", "is_cash": False, "is_system": True, "is_active": True},
        ]

        view = AccountingCoAView(root, mock_app)
        assert hasattr(view, "tree")
        assert hasattr(view, "paginator")
        assert hasattr(view, "kpi_total")
        assert hasattr(view, "kpi_cash")
        assert hasattr(view, "kpi_bs")
        assert hasattr(view, "kpi_pnl")

        view.load_data()
        assert len(view.tree.get_children()) == 5
        assert view.paginator.total_items == 5

        # Test filter
        view.cb_filter_type.set("ASET")
        view._apply_filters(reset_page=True)
        assert len(view.tree.get_children()) == 1

        root.destroy()


def test_accounting_journal_view_gui():
    try:
        root = tk.Tk()
        root.withdraw()
    except tk.TclError:
        pytest.skip("Tkinter display not available")

    mock_app = MagicMock()
    with patch("desktop.views.accounting_journal_view.api_client") as mock_api, \
         patch("desktop.views.accounting_journal_view.run_in_background", side_effect=_run_now):
        mock_api.get_coa.return_value = [
            {"id": 1, "code": "1101", "name": "Kas Toko"},
            {"id": 4, "code": "4101", "name": "Penjualan"}
        ]
        mock_api.get_journal.return_value = {
            "total_count": 1,
            "page": 1,
            "limit": 25,
            "items": [
                {
                    "id": 1,
                    "entry_no": "JRN-20261018-0001",
                    "entry_date": "2026-10-18",
                    "source_type": "EOD_SALES",
                    "source_ref": "EOD-001",
                    "description": "Penjualan POS Harian",
                    "total_debit": 150000.0,
                    "total_credit": 150000.0,
                    "status": "POSTED",
                    "lines": [
                        {"account_code": "1101", "account_name": "Kas Toko", "debit": 150000.0, "credit": 0.0, "notes": "Kas"},
                        {"account_code": "4101", "account_name": "Penjualan", "debit": 0.0, "credit": 150000.0, "notes": "Sales"}
                    ]
                }
            ]
        }

        view = AccountingJournalView(root, mock_app)
        assert hasattr(view, "tree_master")
        assert hasattr(view, "tree_detail")
        assert hasattr(view, "paginator")
        assert hasattr(view, "lbl_cutoff_notice")
        assert hasattr(view, "kpi_count")
        assert hasattr(view, "kpi_debit")
        assert hasattr(view, "kpi_credit")
        assert hasattr(view, "kpi_status")

        view.load_data()
        assert len(view.tree_master.get_children()) == 1
        assert len(view.tree_detail.get_children()) == 2

        root.destroy()


def test_accounting_opening_balance_modal_gui():
    try:
        root = tk.Tk()
        root.withdraw()
    except tk.TclError:
        pytest.skip("Tkinter display not available")

    with patch("desktop.views.accounting_opening_balance_modal.api_client") as mock_api, \
         patch("desktop.views.accounting_opening_balance_modal.run_in_background", side_effect=_run_now):
        mock_api.get_stores.return_value = [{"id": 1, "name": "Toko Utama"}]
        mock_api.get_coa.return_value = [
            {"id": 1, "code": "1101", "name": "Kas Toko", "account_type": "ASET", "normal_balance": "DEBIT", "report_group": "Kas"},
            {"id": 3, "code": "3101", "name": "Modal Pemilik", "account_type": "EKUITAS", "normal_balance": "KREDIT", "report_group": "Modal"}
        ]
        mock_api.get_opening_balance.return_value = None

        dlg = AccountingOpeningBalanceModal(root)
        assert hasattr(dlg, "cb_store")
        assert hasattr(dlg, "sp_year")
        assert hasattr(dlg, "btn_load")
        assert hasattr(dlg, "scroll_frame")
        assert hasattr(dlg, "lbl_tot_debit")
        assert hasattr(dlg, "lbl_tot_credit")
        assert hasattr(dlg, "lbl_diff")
        assert hasattr(dlg, "lbl_status")
        assert hasattr(dlg, "btn_save")

        assert len(dlg.entries_map) == 2
        root.destroy()
