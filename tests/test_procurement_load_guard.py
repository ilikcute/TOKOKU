"""Test guard is_loading dan resolusi supplier ID pada view PO/PR (Batch 2).

Menggunakan satu root Tk per modul (module-scoped) agar tidak merusak interpreter
Tk global saat banyak file test GUI dijalankan dalam satu sesi pytest.
"""
import time
from unittest.mock import MagicMock, patch

import pytest
import tkinter as tk

from desktop.views.procurement_po_view import ProcurementPOView
from desktop.views.procurement_pr_view import ProcurementPRView


@pytest.fixture(scope="module")
def root_tk():
    for _ in range(3):
        try:
            root = tk.Tk()
            root.withdraw()
            yield root
            root.destroy()
            return
        except tk.TclError:
            time.sleep(0.1)
    pytest.skip("Tkinter / Tcl display environment temporarily unavailable")


def test_po_resolve_supplier_id(root_tk):
    view = ProcurementPOView(root_tk, MagicMock())
    view.suppliers = [{"id": 7, "name": "PT Sumber"}]
    assert view._resolve_supplier_id("Semua Supplier") is None
    assert view._resolve_supplier_id("PT Sumber") == 7
    assert view._resolve_supplier_id("7 - PT Sumber") == 7
    assert view._resolve_supplier_id("Tidak Ada") is None
    view.destroy()


def test_pr_resolve_supplier_id(root_tk):
    view = ProcurementPRView(root_tk, MagicMock())
    view.suppliers = [{"id": 12, "name": "CV Maju"}]
    assert view._resolve_supplier_id("Semua Supplier") is None
    assert view._resolve_supplier_id("CV Maju") == 12
    assert view._resolve_supplier_id("12 - CV Maju") == 12
    view.destroy()


def test_po_load_data_guard_blocks_concurrent(root_tk):
    view = ProcurementPOView(root_tk, MagicMock())
    view.is_loading = True
    with patch("desktop.views.procurement_po_view.run_in_background") as m:
        view.load_data()
        assert not m.called, "load_data harus diabaikan saat masih loading"
    view.destroy()


def test_pr_load_data_guard_blocks_concurrent(root_tk):
    view = ProcurementPRView(root_tk, MagicMock())
    view.is_loading = True
    with patch("desktop.views.procurement_pr_view.run_in_background") as m:
        view.load_data()
        assert not m.called, "load_data harus diabaikan saat masih loading"
    view.destroy()


def test_po_load_data_runs_when_idle(root_tk):
    view = ProcurementPOView(root_tk, MagicMock())
    view.is_loading = False
    with patch("desktop.views.procurement_po_view.run_in_background") as m:
        view.load_data()
        assert m.called
    view.destroy()
