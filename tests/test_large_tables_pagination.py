import pytest
import tkinter as tk
import inspect
from unittest.mock import MagicMock, patch

from desktop.views.accounting_journal_view import AccountingJournalView
from desktop.views.report_stock_card_view import ReportStockCardView
from desktop.views.report_movement_summary_view import ReportMovementSummaryView
from desktop.views.report_kkso_view import ReportKKSOView


@pytest.fixture(scope="module")
def root_tk():
    try:
        r = tk.Tk()
        r.withdraw()
        yield r
        r.destroy()
    except Exception:
        yield None


def _run_now(task_fn, on_done=None, on_error=None, root=None, on_complete=None):
    try:
        res = task_fn()
        if on_done:
            sig = inspect.signature(on_done)
            if len(sig.parameters) >= 2:
                on_done(res, None)
            else:
                on_done(res)
    except Exception as e:
        if on_error:
            on_error(e)
        elif on_done:
            sig = inspect.signature(on_done)
            if len(sig.parameters) >= 2:
                on_done(None, e)


def test_accounting_journal_view_has_paginator_and_cutoff_notice(root_tk):
    """Memastikan AccountingJournalView memiliki TablePaginator dan lbl_cutoff_notice."""
    if not root_tk:
        pytest.skip("No graphical display available")

    mock_app = MagicMock()
    with patch("desktop.views.accounting_journal_view.api_client") as mock_api, \
         patch("desktop.views.accounting_journal_view.run_in_background", side_effect=_run_now):
        mock_api.get_coa.return_value = []
        mock_api.get_journal.return_value = {
            "total_count": 650,
            "page": 1,
            "limit": 25,
            "total_pages": 26,
            "items": [{"id": i, "entry_no": f"JRN-{i}", "total_debit": 1000, "total_credit": 1000} for i in range(25)]
        }

        view = AccountingJournalView(root_tk, mock_app)
        assert hasattr(view, "paginator"), "AccountingJournalView harus memiliki atribut paginator"
        assert hasattr(view, "lbl_cutoff_notice"), "AccountingJournalView harus memiliki atribut lbl_cutoff_notice"

        # Simulasi load_data
        view.load_data()
        assert view.paginator.total_items == 650
        assert view.paginator.total_pages == 26
        assert view.paginator.current_page == 1

        # Simulasi opsi Semua dengan total_count > 500 memunculkan peringatan
        view.paginator.current_page_size_str = "Semua"
        mock_api.get_journal.return_value = {
            "total_count": 650,
            "page": 1,
            "limit": 500,
            "total_pages": 2,
            "items": [{"id": i, "entry_no": f"JRN-{i}", "total_debit": 1000, "total_credit": 1000} for i in range(500)]
        }
        view.load_data()
        cutoff_txt = view.lbl_cutoff_notice.cget("text")
        assert "650" in cutoff_txt
        assert "persempit" in cutoff_txt.lower()

        view.destroy()


def test_report_stock_card_view_has_paginator(root_tk):
    """Memastikan ReportStockCardView memiliki TablePaginator dan slicing data berjalan."""
    if not root_tk:
        pytest.skip("No graphical display available")

    mock_app = MagicMock()
    with patch("desktop.views.report_stock_card_view.run_in_background", side_effect=_run_now):
        view = ReportStockCardView(root_tk, mock_app)
        assert hasattr(view, "paginator"), "ReportStockCardView harus memiliki atribut paginator"

        # Mock card_data dengan 120 pergerakan
        sample_movements = [
            {
                "id": i,
                "created_at": "2026-10-01 10:00",
                "reference_no": f"DOC-{i}",
                "movement_type": "SALE",
                "qty_in": 0,
                "qty_out": 2,
                "running_balance": 100 - (i * 2),
                "processed_by": "Kasir",
                "notes": "Test"
            }
            for i in range(120)
        ]
        view.card_data = {
            "product": {"barcode": "899123", "name": "Item Test", "unit": "PCS"},
            "opening_balance": 100,
            "total_in": 0,
            "total_out": 240,
            "closing_balance": -140,
            "movements": sample_movements
        }

        view._render_card()
        # Harus di-slice ke 25 baris per halaman
        children = view.tree.get_children()
        assert len(children) == 25
        assert view.paginator.total_items == 120
        assert view.paginator.total_pages == 5

        # Navigasi ke halaman 2
        view.paginator.go_next()
        assert len(view.tree.get_children()) == 25
        assert view.paginator.current_page == 2

        view.destroy()


def test_report_movement_summary_view_has_paginator(root_tk):
    """Memastikan ReportMovementSummaryView memiliki TablePaginator dan slicing matriks berjalan."""
    if not root_tk:
        pytest.skip("No graphical display available")

    mock_app = MagicMock()
    with patch.object(ReportMovementSummaryView, "load_summary_data"):
        view = ReportMovementSummaryView(root_tk, mock_app)
        assert hasattr(view, "paginator"), "ReportMovementSummaryView harus memiliki atribut paginator"

        # Mock 80 produk dalam filtered_data
        view.filtered_data = [
            {
                "product_id": i,
                "product_barcode": f"899{i:04d}",
                "product_name": f"Barang {i}",
                "opening_qty": 10,
                "total_in_qty": 5,
                "total_out_qty": 3,
                "closing_qty": 12,
                "total_cost_value": 120000.0,
                "unit": "PCS"
            }
            for i in range(80)
        ]

        view._render_table()
        # Harus di-slice ke 25 baris
        assert len(view.tree.get_children()) == 25
        assert view.paginator.total_items == 80
        assert view.paginator.total_pages == 4

        # KPI Summary tetap menghitung SELURUH 80 produk (80 * 10 = 800)
        assert view.kpi_opening.cget("text") == "800"

        view.destroy()


def test_report_kkso_view_has_paginator_and_cutoff_notice(root_tk):
    """Memastikan ReportKKSOView memiliki TablePaginator dan banner cutoff 200 sesi."""
    if not root_tk:
        pytest.skip("No graphical display available")

    mock_app = MagicMock()
    sample_sessions = [
        {
            "id": i,
            "opname_no": f"KKSO-{i:04d}",
            "store_name": "Toko Utama",
            "status": "FINALIZED",
            "total_items": 50,
            "counted_items": 50,
            "total_diff_qty": -2,
            "total_diff_amount": -20000.0
        }
        for i in range(200)
    ]

    orig_load_sessions = ReportKKSOView.load_sessions
    with patch.object(ReportKKSOView, "load_sessions"), \
         patch("desktop.views.report_kkso_view.run_in_background", side_effect=_run_now), \
         patch("desktop.views.report_kkso_view.api_client.get_stock_opname_sessions", return_value=sample_sessions):
        view = ReportKKSOView(root_tk, mock_app)
        assert hasattr(view, "paginator"), "ReportKKSOView harus memiliki atribut paginator"
        assert hasattr(view, "lbl_cutoff_notice"), "ReportKKSOView harus memiliki atribut lbl_cutoff_notice"

        # Panggil method asli load_sessions
        orig_load_sessions(view)

        # Cek bahwa notice cutoff aktif karena pas 200 data
        notice = view.lbl_cutoff_notice.cget("text")
        assert "200" in notice

        # Cek treeview di-slice ke 25 baris
        assert len(view.tree.get_children()) == 25
        assert view.paginator.total_items == 200
        assert view.paginator.total_pages == 8

        view.destroy()
