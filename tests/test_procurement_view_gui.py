import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import tkinter as tk
from desktop.views.procurement_view import ProcurementView

def test_procurement_view_instantiation():
    try:
        root = tk.Tk()
        root.withdraw()
    except tk.TclError:
        import pytest
        pytest.skip("Tkinter / Tcl display environment not available")
    
    # Mock main app
    class MockApp:
        def __init__(self):
            self.user = {"id": 1, "username": "admin", "full_name": "Admin Test", "role": "Admin"}
    
    app_mock = MockApp()
    view = ProcurementView(root, app_mock)
    
    # Check all 4 tabs exist
    assert hasattr(view, "tab_pr")
    assert hasattr(view, "tab_po")
    assert hasattr(view, "tab_gr")
    assert hasattr(view, "tab_ret")
    
    # Check supplier filter comboboxes
    assert hasattr(view, "cb_pr_supp_filter")
    assert hasattr(view, "cb_po_supp_filter")
    assert hasattr(view, "cb_gr_supp_filter")
    assert hasattr(view, "cb_ret_supp_filter")
    
    # Check search CTkEntries
    assert hasattr(view, "ent_search_pr")
    assert hasattr(view, "ent_search_po")
    assert hasattr(view, "ent_search_gr")
    assert hasattr(view, "ent_search_ret")
    
    # Check trees
    assert hasattr(view, "tree_pr")
    assert hasattr(view, "tree_po")
    assert hasattr(view, "tree_gr")
    assert hasattr(view, "tree_ret")
    
    # Test setting mock data and rendering
    view.suppliers = [
        {"id": 1, "code": "SUP-01", "name": "PT Indofood Makmur", "is_pkp": True, "payment_terms_days": 30},
        {"id": 2, "code": "SUP-02", "name": "CV Wings Distributor", "is_pkp": False, "payment_terms_days": 14}
    ]
    view.pr_list = [{
        "id": 1, "request_no": "PR-20260825-0001", "supplier_name": "PT Indofood Makmur",
        "request_date": "2026-08-25", "required_date": "2026-08-26", "requester_name": "Budi",
        "items_count": 2, "approver_name": "Admin", "status": "PENDING", "notes": "Kebutuhan toko"
    }]
    view.po_list = [{
        "id": 1, "po_no": "PO-20260825-0001", "supplier_name": "PT Indofood Makmur",
        "order_date": "2026-08-25", "expected_delivery_date": "2026-08-27",
        "payment_term": "TEMPO", "payment_due_date": "2026-09-24", "grand_total": 140000,
        "status": "ORDERED", "created_by_name": "Admin"
    }]
    view.gr_list = [{
        "id": 1, "receipt_no": "BPB-20260825-0001", "po_no": "PO-20260825-0001",
        "supplier_name": "PT Indofood Makmur", "delivery_note_no": "SJ-9988",
        "receipt_date": "2026-08-25", "total_amount": 140000, "received_by": "Staff Gudang", "notes": "-"
    }]
    view.ret_list = [{
        "id": 1, "return_no": "RET-20260825-0001", "supplier_name": "PT Indofood Makmur",
        "return_date": "2026-08-25", "total_amount": 14000, "reason": "Cacat Pabrik",
        "processed_by": "Staff Gudang", "notes": "Kemasan rusak"
    }]
    
    view._render_pr()
    view._render_po()
    view._render_gr()
    view._render_ret()
    
    assert len(view.tree_pr.get_children()) == 1
    assert len(view.tree_po.get_children()) == 1
    assert len(view.tree_gr.get_children()) == 1
    assert len(view.tree_ret.get_children()) == 1
    
    # Check ttk.Notebook and tabs
    assert hasattr(view, "notebook")
    tabs = view.notebook.tabs()
    assert len(tabs) == 4
    
    # Test tab selection
    view.select_tab("po")
    assert view.notebook.index(view.notebook.select()) == 1
    view.select_tab("gr")
    assert view.notebook.index(view.notebook.select()) == 2
    view.select_tab("ret")
    assert view.notebook.index(view.notebook.select()) == 3
    view.select_tab("pr")
    assert view.notebook.index(view.notebook.select()) == 0
    
    root.destroy()

if __name__ == "__main__":
    test_procurement_view_instantiation()
    print("ProcurementView GUI Tests Passed!")
