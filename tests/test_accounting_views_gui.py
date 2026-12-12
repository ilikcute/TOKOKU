import os
import sys
from unittest.mock import MagicMock, patch

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import pytest
import tkinter as tk
from desktop.views.accounting_coa_view import AccountingCoAView, AccountFormModal
from desktop.views.accounting_journal_view import AccountingJournalView, ManualJournalModal
from desktop.views.accounting_opening_balance_modal import AccountingOpeningBalanceModal
from desktop.views.accounting_fixed_asset_view import AssetOpnameDialog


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

        # Test filter tipe
        view.cb_filter_type.set("ASET")
        view._apply_filters(reset_page=True)
        assert len(view.tree.get_children()) == 1

        # Test search by report_group (Golongan Laporan)
        view.cb_filter_type.set("Semua Tipe")
        view.ent_search.delete(0, "end")
        view.ent_search.insert(0, "Utang Lancar")
        view._apply_filters(reset_page=True)
        assert len(view.tree.get_children()) == 1

        # Test proteksi hapus akun sistem
        view.cb_filter_type.set("Semua Tipe")
        view.ent_search.delete(0, "end")
        view._apply_filters(reset_page=True)
        view.tree.selection_set("1") # Akun sistem 1101
        with patch("desktop.views.accounting_coa_view.messagebox.showwarning") as mock_warn:
            view._on_delete()
            assert mock_warn.called

        # Test modal field locking in edit mode
        modal = AccountFormModal(root, account_data={
            "id": 99, "code": "6109", "name": "Beban Uji", "account_type": "BEBAN",
            "normal_balance": "DEBIT", "report_group": "Operasional", "is_cash": False,
            "is_system": False, "is_active": True
        })
        assert modal.ent_code.cget("state") == "disabled"
        assert str(modal.cb_type.cget("state")) == "disabled"
        assert str(modal.cb_normal.cget("state")) == "disabled"
        modal.destroy()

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


def test_manual_journal_modal_gui():
    try:
        root = tk.Tk()
        root.withdraw()
    except tk.TclError:
        pytest.skip("Tkinter display not available")

    with patch("desktop.views.accounting_journal_view.api_client") as mock_api, \
         patch("desktop.views.accounting_journal_view.run_in_background", side_effect=_run_now):
        mock_api.get_coa.return_value = [
            {"id": 1, "code": "1101", "name": "Kas Toko"},
            {"id": 4, "code": "4101", "name": "Penjualan"}
        ]

        # 1. Fallback fetch when accounts_list is empty/None
        modal = ManualJournalModal(root, accounts_list=None)
        assert len(modal.accounts_list) == 2
        mock_api.get_coa.assert_called_once_with(is_active=True)

        # 2. Store field is locked (disabled)
        assert modal.ent_store.cget("state") == "disabled"

        # 3. Indonesian Rupiah parsing (_parse_val)
        from decimal import Decimal
        assert modal._parse_val("150.000") == Decimal("150000.0")
        assert modal._parse_val("1.500.000,50") == Decimal("1500000.5")
        assert modal._parse_val("50000") == Decimal("50000.0")
        assert modal._parse_val("") == Decimal("0.00")
        assert modal._parse_val("invalid") == Decimal("0.00")

        modal.destroy()
        root.destroy()


def test_asset_opname_dialog_gui():
    try:
        root = tk.Tk()
        root.withdraw()
    except tk.TclError:
        pytest.skip("Tkinter display not available")

    on_finalized = MagicMock()
    with (
        patch("desktop.views.accounting_fixed_asset_view.api_client") as mock_api,
        patch("desktop.views.accounting_fixed_asset_view.run_in_background", side_effect=_run_now),
        patch("desktop.views.accounting_fixed_asset_view.messagebox.askyesno", return_value=True),
        patch("desktop.views.accounting_fixed_asset_view.messagebox.showinfo"),
    ):
        mock_api.get_active_asset_opname.return_value = {
            "active_session": {"id": 9, "opname_no": "AOP-GUI-01", "store_id": 1, "store_name": "Toko 1", "status": "IN_PROGRESS", "session_token": "TOK123"}
        }
        mock_api.get_asset_opname_detail.return_value = {
            "session": {"id": 9, "opname_no": "AOP-GUI-01", "store_id": 1, "store_name": "Toko 1", "status": "IN_PROGRESS", "session_token": "TOK123"},
            "items": [{
                "id": 101, "asset_id": 1, "asset_code": "FA-GUI-01", "asset_name": "Scanner Uji GUI",
                "category": "Peralatan & POS", "expected_location": "Kasir", "actual_location": "Kasir",
                "book_value_snapshot": 1000000.0, "condition": "UNCHECKED", "is_checked": False, "checked_by": None, "notes": None,
            }],
            "server_time": "2026-07-01T10:00:00",
        }
        mock_api.scan_asset_opname_item.return_value = {
            "item": {
                "id": 101, "asset_id": 1, "asset_code": "FA-GUI-01", "asset_name": "Scanner Uji GUI",
                "category": "Peralatan & POS", "expected_location": "Kasir", "actual_location": "Gudang",
                "book_value_snapshot": 1000000.0, "condition": "FOUND_DAMAGED", "is_checked": True, "checked_by": "Admin", "notes": "Retak",
            }
        }
        mock_api.finalize_asset_opname.return_value = {"status": "success", "message": "Opname selesai."}

        dlg = AssetOpnameDialog(root, on_finalized=on_finalized)
        assert len(dlg.tree.get_children()) == 1
        dlg.ent_scan.insert(0, "FA-GUI-01")
        dlg._on_scan_enter()
        assert dlg.selected_item["id"] == 101

        dlg._mark_selected("FOUND_DAMAGED")
        assert dlg.items[0]["condition"] == "FOUND_DAMAGED"
        assert "Rusak: 1" in dlg.lbl_stats.cget("text")

        dlg._on_finalize()
        mock_api.finalize_asset_opname.assert_called_once()
        on_finalized.assert_called_once()
        root.destroy()


