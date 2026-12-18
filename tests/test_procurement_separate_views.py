import pytest
import tkinter as tk
from tkinter import ttk
from unittest.mock import MagicMock

from desktop.views.procurement_pr_view import ProcurementPRView, PurchaseRequestView
from desktop.views.procurement_po_view import ProcurementPOView, PurchaseOrderView
from desktop.views.procurement_gr_view import ProcurementGRView, GoodsReceiptView
from desktop.views.procurement_return_view import ProcurementReturnView, PurchaseReturnView
from desktop.views.searchable_select import SearchableSelect


_shared_tk_root = None


def get_safe_tk_root():
    global _shared_tk_root
    if _shared_tk_root is None or not _shared_tk_root.winfo_exists():
        import time
        for _ in range(3):
            try:
                _shared_tk_root = tk.Tk()
                _shared_tk_root.withdraw()
                break
            except tk.TclError:
                time.sleep(0.1)
        else:
            pytest.skip("Tkinter / Tcl display environment temporarily unavailable")
    for w in list(_shared_tk_root.winfo_children()):
        try:
            w.destroy()
        except Exception:
            pass
    return _shared_tk_root


def _open_pr_dialog(pr_view, root):
    dialogs = [w for w in pr_view.winfo_children() if isinstance(w, tk.Toplevel)]
    if not dialogs:
        dialogs = [w for w in root.winfo_children() if isinstance(w, tk.Toplevel)]
    assert dialogs
    return dialogs[-1]


def _wait_for(predicate, timeout=60.0):
    """Aksi simpan berjalan di background thread pool; antreannya bisa lama karena
    test lain meninggalkan request jaringan yang masih retry, jadi tunggu cukup lama."""
    import time
    deadline = time.time() + timeout
    while time.time() < deadline:
        if predicate():
            return True
        time.sleep(0.02)
    return False


def _pr_supplier_combobox(dlg):
    combos = []
    def _walk(w):
        if isinstance(w, (ttk.Combobox, SearchableSelect)):
            combos.append(w)
        for child in w.winfo_children():
            _walk(child)
    _walk(dlg)
    assert combos, "Supplier combobox not found in PR dialog"
    return combos[0]


def _pr_bulk_tree(dlg):
    tvs = []
    def _walk(w):
        if isinstance(w, ttk.Treeview):
            tvs.append(w)
        for child in w.winfo_children():
            _walk(child)
    _walk(dlg)
    assert tvs, "Bulk items Treeview not found in PR dialog"
    return tvs[0]


def _bulk_rows(tree):
    return [tree.item(iid, "values") for iid in tree.get_children()]


def test_procurement_separate_views_instantiation():
    root = get_safe_tk_root()

    mock_app = MagicMock()
    mock_app.winfo_toplevel.return_value = root

    # 1. Test PR View
    pr_view = ProcurementPRView(root, mock_app)
    assert pr_view.cb_pr_filter is not None
    assert pr_view.cb_pr_supp_filter is not None
    assert pr_view.tree_pr is not None
    assert pr_view.paginator_pr is not None

    pr_view.pr_list = [{
        "id": 1, "request_no": "PR-20260826-0001", "supplier_name": "PT Sumber Pangan",
        "request_date": "2026-08-26", "required_date": "2026-08-27", "requester_name": "Admin",
        "items_count": 3, "approver_name": "Manager", "status": "APPROVED", "notes": "Stok gudang"
    }]
    pr_view._render_pr()
    assert len(pr_view.tree_pr.get_children()) == 1

    # 2. Test PO View
    po_view = ProcurementPOView(root, mock_app)
    assert po_view.cb_po_filter is not None
    assert po_view.cb_po_supp_filter is not None
    assert po_view.tree_po is not None
    assert po_view.paginator_po is not None

    po_view.po_list = [{
        "id": 1, "po_no": "PO-20260826-0001", "supplier_name": "PT Sumber Pangan",
        "order_date": "2026-08-26", "expected_delivery_date": "2026-08-28",
        "payment_term": "TEMPO", "payment_due_date": "2026-09-26", "grand_total": 750000.0,
        "status": "ORDERED", "created_by_name": "Admin"
    }]
    po_view._render_po()
    assert len(po_view.tree_po.get_children()) == 1

    # 3. Test GR View
    gr_view = ProcurementGRView(root, mock_app)
    assert gr_view.cb_gr_supp_filter is not None
    assert gr_view.tree_gr is not None
    assert gr_view.paginator_gr is not None

    gr_view.gr_list = [{
        "id": 1, "receipt_no": "BPB-20260826-0001", "po_no": "PO-20260826-0001",
        "supplier_name": "PT Sumber Pangan", "delivery_note_no": "SJ-8899",
        "receipt_date": "2026-08-26", "total_amount": 750000.0, "received_by": "Staff Gudang",
        "notes": "-"
    }]
    gr_view._render_gr()
    assert len(gr_view.tree_gr.get_children()) == 1

    # 4. Test Return View
    ret_view = ProcurementReturnView(root, mock_app)
    assert ret_view.cb_ret_supp_filter is not None
    assert ret_view.tree_ret is not None
    assert ret_view.paginator_ret is not None

    ret_view.ret_list = [{
        "id": 1, "return_no": "RET-20260826-0001", "supplier_name": "PT Sumber Pangan",
        "return_date": "2026-08-26", "total_amount": 50000.0, "reason": "Kemasan Rusak",
        "processed_by": "Staff Gudang", "notes": "Kemasan sobek"
    }]
    ret_view._render_ret()
    assert len(ret_view.tree_ret.get_children()) == 1



def test_pr_supplier_product_dynamic_filter():
    root = get_safe_tk_root()

    mock_app = MagicMock()
    mock_app.winfo_toplevel.return_value = root

    pr_view = ProcurementPRView(root, mock_app)
    pr_view.suppliers = [
        {"id": 1, "name": "PT Sumber Pangan"},
        {"id": 2, "name": "PT Unilever Indonesia Tbk"}
    ]
    pr_view.products = [
        {"id": 10, "name": "Minyak Goreng 2L", "supplier_id": 1, "supplier_name": "PT Sumber Pangan", "unit": "PCS"},
        {"id": 11, "name": "Gula Pasir 1kg", "supplier_id": 1, "supplier_name": "PT Sumber Pangan", "unit": "KG"},
        {"id": 12, "name": "Sabun Mandi Lifebuoy", "supplier_id": 2, "supplier_name": "PT Unilever Indonesia Tbk", "unit": "PCS"},
        {"id": 13, "name": "Shampoo Sunsilk 170ml", "supplier_id": 2, "supplier_name": "PT Unilever Indonesia Tbk", "unit": "BTL"}
    ]

    # Open PR dialog
    pr_view.open_add_pr_dialog()

    dlg = _open_pr_dialog(pr_view, root)
    cb_pr_supp = _pr_supplier_combobox(dlg)
    tree_bulk = _pr_bulk_tree(dlg)

    # Default is Bebas / All -> no supplier selected, tree empty
    assert len(cb_pr_supp.cget("values")) == 3
    assert cb_pr_supp.current() == 0
    assert tree_bulk.get_children() == ()

    # Select Supplier 2 (PT Unilever Indonesia Tbk) -> index 2 in choices
    cb_pr_supp.current(2)
    cb_pr_supp.event_generate("<<ComboboxSelected>>")

    # Now the bulk tree should ONLY have 2 products from PT Unilever
    unilever_vals = [row[2] for row in _bulk_rows(tree_bulk)]
    assert len(unilever_vals) == 2
    assert "Sabun Mandi Lifebuoy" in unilever_vals[0]
    assert "Shampoo Sunsilk 170ml" in unilever_vals[1]

    # Select Supplier 1 (PT Sumber Pangan) -> index 1 in choices
    cb_pr_supp.current(1)
    cb_pr_supp.event_generate("<<ComboboxSelected>>")

    sumber_vals = [row[2] for row in _bulk_rows(tree_bulk)]
    assert len(sumber_vals) == 2
    assert "Minyak Goreng 2L" in sumber_vals[0]
    assert "Gula Pasir 1kg" in sumber_vals[1]

    # Verify DatePicker button exists and dialog is resizable (using OS native maximize, no redundant in-form button)
    buttons = []
    def _find_btns(widget):
        if isinstance(widget, tk.Button):
            buttons.append(widget)
        for child in widget.winfo_children():
            _find_btns(child)
    _find_btns(dlg)

    btn_cal = next((b for b in buttons if any(k in b.cget("text") for k in ("📅", "Pilih Tgl"))), None)
    assert btn_cal is not None, "Calendar DatePicker button must exist in PR dialog!"

    assert dlg.resizable() == (True, True), "Dialog must be natively resizable!"
    btn_max = next((b for b in buttons if "Maximize" in b.cget("text")), None)
    assert btn_max is None, "In-form Maximize button should not exist as OS native controls are used!"

    dlg.destroy()


def test_pr_soh_and_fraction_calculation():
    root = get_safe_tk_root()

    mock_app = MagicMock()
    mock_app.winfo_toplevel.return_value = root

    pr_view = ProcurementPRView(root, mock_app)
    pr_view.suppliers = [{"id": 1, "name": "PT Wings Surya"}]
    pr_view.products = [{
        "id": 16,
        "name": "Kopi Susu Instan",
        "supplier_id": 1,
        "supplier_name": "PT Wings Surya",
        "unit": "PCS",
        "total_stock": 15,
        "total_warehouse_stock": 10,
        "total_display_stock": 5,
        "min_warehouse_stock": 20,
        "max_warehouse_stock": 100,
        "max_display_stock": 50,
        "order_fraction": 10,
        "min_order_qty": 10
    }]

    pr_view.open_add_pr_dialog()

    dlg = _open_pr_dialog(pr_view, root)
    cb_pr_supp = _pr_supplier_combobox(dlg)
    tree_bulk = _pr_bulk_tree(dlg)

    cb_pr_supp.current(1)
    cb_pr_supp.event_generate("<<ComboboxSelected>>")

    rows = _bulk_rows(tree_bulk)
    assert len(rows) == 1
    row = rows[0]
    # SOH column shows 15 PCS
    assert row[4] == "15 PCS", f"SOH not found: {row}"
    # Buffer column shows Min (ROP) - Max
    assert row[5] == "20 - 150", f"Buffer not found: {row}"
    # Fraction column shows Kelipatan / MOQ
    assert row[6] == "Klp 10 | MOQ 10", f"Fraction not found: {row}"
    # Qty column shows suggested order (150 max - 15 SOH = 135 -> rounded to next 10 = 140)
    assert row[7] == "140", f"Suggested order not found: {row}"

    dlg.destroy()


def test_open_add_po_dialog_success_and_centering():
    root = get_safe_tk_root()

    mock_app = MagicMock()
    mock_app.winfo_toplevel.return_value = root
    mock_app.home_canvas = tk.Frame(root, width=1000, height=700)
    mock_app.content_container = mock_app.home_canvas
    mock_app.view_stack = mock_app.home_canvas

    po_view = ProcurementPOView(root, mock_app)
    po_view.suppliers = [{"id": 1, "name": "PT Sumber Pangan", "lead_time_days": 3, "contact_person": "Budi", "phone": "0812345678"}]
    po_view.products = [{"id": 1, "name": "Beras Premium 5kg", "supplier_id": 1, "unit": "SAK", "buy_price": 65000}]
    po_view.pr_list = []

    # Open PO dialog (must NOT throw NameError: timedelta or anything else)
    po_view.open_add_po_dialog()

    dialogs = [w for w in po_view.winfo_children() if isinstance(w, tk.Toplevel)]
    if not dialogs:
        dialogs = [w for w in root.winfo_children() if isinstance(w, tk.Toplevel)]
    assert len(dialogs) >= 1
    dlg = dialogs[-1]

    # Verify dialog title and properties
    assert "Penerbitan Purchase Order" in dlg.title()

    # Find entries
    entries = []
    def _find_entries(w):
        if isinstance(w, tk.Entry):
            entries.append(w)
        for child in w.winfo_children():
            _find_entries(child)
    _find_entries(dlg)

    assert len(entries) >= 1
    # Check that estimated delivery date entry has format YYYY-MM-DD
    exp_date_vals = [e.get() for e in entries]
    has_date = any(len(v) == 10 and v[4] == "-" and v[7] == "-" for v in exp_date_vals)
    assert has_date, f"Expected date YYYY-MM-DD not found in entries: {exp_date_vals}"

    dlg.destroy()


def test_pr_button_states_and_action_guards_on_selection(monkeypatch):
    root = get_safe_tk_root()

    mock_app = MagicMock()
    mock_app.winfo_toplevel.return_value = root

    pr_view = ProcurementPRView(root, mock_app)
    pr_view.pr_list = [
        {"id": 1, "request_no": "PR-001", "supplier_name": "Supp 1", "request_date": "2026-08-26", "required_date": "2026-08-27", "requester_name": "User 1", "items_count": 1, "approver_name": "Admin", "status": "APPROVED", "notes": ""},
        {"id": 2, "request_no": "PR-002", "supplier_name": "Supp 1", "request_date": "2026-08-26", "required_date": "2026-08-27", "requester_name": "User 2", "items_count": 1, "approver_name": "-", "status": "REJECTED", "notes": ""},
        {"id": 3, "request_no": "PR-003", "supplier_name": "Supp 1", "request_date": "2026-08-26", "required_date": "2026-08-27", "requester_name": "User 3", "items_count": 1, "approver_name": "-", "status": "PENDING", "notes": ""},
    ]
    pr_view._render_pr()

    # 1. Select APPROVED row -> both buttons should be disabled
    pr_view.tree_pr.selection_set("1")
    pr_view._update_pr_action_buttons()
    assert str(pr_view.btn_appr.cget("state")) == "disabled"
    assert str(pr_view.btn_rej.cget("state")) == "disabled"

    # Try calling reject_selected_pr on APPROVED -> showwarning must be called
    warn_called = []
    monkeypatch.setattr("desktop.views.procurement_pr_view.messagebox.showwarning", lambda title, msg, parent=None: warn_called.append(msg))
    pr_view.reject_selected_pr()
    assert len(warn_called) == 1
    assert "sudah berstatus APPROVED" in warn_called[0]

    # 2. Select REJECTED row -> both buttons should be disabled
    pr_view.tree_pr.selection_set("2")
    pr_view._update_pr_action_buttons()
    assert str(pr_view.btn_appr.cget("state")) == "disabled"
    assert str(pr_view.btn_rej.cget("state")) == "disabled"

    # Try calling approve_selected_pr on REJECTED -> showwarning must be called
    warn_called.clear()
    pr_view.approve_selected_pr()
    assert len(warn_called) == 1
    assert "sudah berstatus REJECTED" in warn_called[0]

    # 3. Select PENDING row -> both buttons should be normal (enabled)
    pr_view.tree_pr.selection_set("3")
    pr_view._update_pr_action_buttons()
    assert str(pr_view.btn_appr.cget("state")) == "normal"
    assert str(pr_view.btn_rej.cget("state")) == "normal"



def test_po_dialog_auto_populate_from_approved_pr(monkeypatch):
    root = get_safe_tk_root()

    mock_app = MagicMock()
    mock_app.winfo_toplevel.return_value = root
    mock_app.home_canvas = tk.Frame(root, width=1000, height=700)
    mock_app.content_container = mock_app.home_canvas
    mock_app.view_stack = mock_app.home_canvas

    po_view = ProcurementPOView(root, mock_app)
    po_view.suppliers = [{"id": 1, "name": "PT Sumber Pangan", "lead_time_days": 3, "contact_person": "Budi", "phone": "0812345678"}]
    po_view.products = [{"id": 10, "name": "Minyak Goreng 2L", "supplier_id": 1, "unit": "PCS", "buy_price": 30000, "min_order_qty": 5, "order_fraction": 2}]
    po_view.pr_list = [{
        "id": 100,
        "request_no": "PR-20260826-0005",
        "supplier_id": 1,
        "supplier_name": "PT Sumber Pangan",
        "required_date": "2026-08-30",
        "status": "APPROVED",
        "items": [{"product_id": 10, "product_name": "Minyak Goreng 2L", "unit": "PCS", "buy_price": 30000, "approved_qty": 6, "requested_qty": 6}]
    }]

    po_view.open_add_po_dialog()

    dialogs = [w for w in po_view.winfo_children() if isinstance(w, tk.Toplevel)]
    if not dialogs:
        dialogs = [w for w in root.winfo_children() if isinstance(w, tk.Toplevel)]
    assert len(dialogs) >= 1
    dlg = dialogs[-1]

    # Find Comboboxes and Treeview
    combos = []
    trees = []
    def _find_widgets(w):
        if isinstance(w, (ttk.Combobox, SearchableSelect)):
            combos.append(w)
        elif isinstance(w, ttk.Treeview):
            trees.append(w)
        for child in w.winfo_children():
            _find_widgets(child)
    _find_widgets(dlg)

    assert len(trees) >= 1
    tree_items = trees[0]
    assert len(tree_items.get_children()) == 0

    # Verify dialog is resizable and has Maximize button
    assert dlg.resizable() == (True, True) or dlg.resizable() == (1, 1)

    # Find cb_pr_ref by content
    cb_pr_ref = next((c for c in combos if any("PR-" in str(v) for v in c.cget("values"))), None)
    assert cb_pr_ref is not None, "Combobox Ref PR must exist!"
    assert len(cb_pr_ref.cget("values")) >= 2
    # Select the approved PR
    cb_pr_ref.current(1)
    cb_pr_ref.event_generate("<<ComboboxSelected>>")

    # Table should now have the item from PR auto-populated!
    assert len(tree_items.get_children()) == 1
    item_val = tree_items.item(tree_items.get_children()[0])["values"]
    assert "Minyak Goreng 2L" in str(item_val[1])
    assert "6 PCS" in str(item_val[2])

    # Find buttons
    buttons = []
    def _find_btns(w):
        if isinstance(w, tk.Button):
            buttons.append(w)
        for child in w.winfo_children():
            _find_btns(child)
    _find_btns(dlg)

    # Verify dialog is resizable and no redundant in-form Maximize button exists
    assert dlg.resizable() == (True, True), "Dialog must be natively resizable!"
    btn_max = next((b for b in buttons if "Maximize" in b.cget("text")), None)
    assert btn_max is None, "In-form Maximize button should not exist as OS native controls are used!"

    # Verify Calendar DatePicker button exists
    btn_cal = next((b for b in buttons if any(k in b.cget("text") for k in ("📅", "Pilih Tgl"))), None)
    assert btn_cal is not None, "Calendar DatePicker button must exist!"

    btn_edit = next((b for b in buttons if "Ubah Qty" in b.cget("text")), None)
    assert btn_edit is not None, "Button 'Ubah Qty Order' must exist!"

    # Select the row in tree
    tree_items.selection_set("0")

    # Click edit button
    btn_edit.invoke()

    # Find the edit dialog
    edit_dialogs = [w for w in dlg.winfo_children() if isinstance(w, tk.Toplevel)]
    assert len(edit_dialogs) >= 1
    ed_dlg = edit_dialogs[-1]

    # Find entry in ed_dlg
    ed_entries = []
    def _find_ed_entries(w):
        if isinstance(w, tk.Entry):
            ed_entries.append(w)
        for child in w.winfo_children():
            _find_ed_entries(child)
    _find_ed_entries(ed_dlg)
    assert len(ed_entries) >= 1
    ent_q = ed_entries[0]
    assert ent_q.get() == "6"

    # Find buttons in ed_dlg
    ed_btns = []
    def _find_ed_btns(w):
        if isinstance(w, tk.Button):
            ed_btns.append(w)
        for child in w.winfo_children():
            _find_ed_btns(child)
    _find_ed_btns(ed_dlg)
    btn_save = next(b for b in ed_btns if "Simpan" in b.cget("text"))

    # 1. Test MOQ check: set qty = 2 (MOQ is 5)
    ent_q.delete(0, "end")
    ent_q.insert(0, "2")
    warn_calls = []
    monkeypatch.setattr("desktop.views.procurement_po_view.messagebox.showwarning", lambda t, m, parent=None: warn_calls.append(m))
    btn_save.invoke()
    assert len(warn_calls) == 1
    assert "5 PCS" in warn_calls[0]

    # 2. Test Fraction check: set qty = 7 (Fraction is 2, rounded to 8)
    ent_q.delete(0, "end")
    ent_q.insert(0, "7")
    ask_calls = []
    monkeypatch.setattr("desktop.views.procurement_po_view.messagebox.askyesno", lambda t, m, parent=None: ask_calls.append(m) or True)
    btn_save.invoke()
    assert len(ask_calls) == 1
    assert "8 PCS" in ask_calls[0]

    # Verify updated row in tree has 8 PCS
    item_val2 = tree_items.item(tree_items.get_children()[0])["values"]
    assert "8 PCS" in str(item_val2[2])

    dlg.destroy()


def test_view_selected_po_details_gui_dialog_and_print(monkeypatch):
    root = get_safe_tk_root()

    mock_app = MagicMock()
    mock_app.winfo_toplevel.return_value = root

    po_view = ProcurementPOView(root, mock_app)
    po_view.po_list = [{
        "id": 1,
        "po_no": "PO-20260826-0001",
        "supplier_name": "PT Unilever Indonesia Tbk",
        "order_date": "2026-08-26",
        "expected_delivery_date": "2026-09-05",
        "payment_term": "CASH",
        "payment_due_date": "-",
        "subtotal": 18490000.0,
        "tax_amount": 0.0,
        "grand_total": 18490000.0,
        "status": "ORDERED",
        "notes": "Pengisian stok toko",
        "created_by": "Rahmad Solikin",
        "items": [
            {
                "id": 10,
                "product_id": 17,
                "product_name": "Beras Premium 5kg",
                "barcode": "8991234567890",
                "unit": "SAK",
                "ordered_qty": 136,
                "buy_price": 60000.0,
                "subtotal": 8160000.0
            }
        ]
    }]
    po_view._render_po()

    # 1. Select row in tree_po
    assert len(po_view.tree_po.get_children()) == 1
    po_view.tree_po.selection_set("1")

    # 2. Open Detail PO via view_selected_po_details
    po_view.view_selected_po_details()

    dialogs = [w for w in po_view.winfo_children() if isinstance(w, tk.Toplevel)]
    if not dialogs:
        dialogs = [w for w in root.winfo_children() if isinstance(w, tk.Toplevel)]
    assert len(dialogs) >= 1
    detail_dlg = dialogs[-1]

    # Verify dialog title and properties
    assert "Detail Purchase Order" in detail_dlg.title()
    assert "PO-20260826-0001" in detail_dlg.title()

    # Find buttons in detail_dlg
    btns = []
    trees = []
    def _find_w(w):
        if isinstance(w, tk.Button):
            btns.append(w)
        elif isinstance(w, ttk.Treeview):
            trees.append(w)
        for child in w.winfo_children():
            _find_w(child)
    _find_w(detail_dlg)

    assert detail_dlg.resizable() == (True, True), "Detail dialog must be natively resizable!"
    btn_max = next((b for b in btns if "Maximize" in b.cget("text")), None)
    assert btn_max is None, "In-form Maximize button should not exist as OS native controls are used!"

    btn_print_in = next((b for b in btns if "Cetak Lembar PO" in b.cget("text")), None)
    assert btn_print_in is not None, "Print button 'Cetak Lembar PO' must exist inside Detail PO!"

    # Verify Treeview in Detail PO has items
    assert len(trees) >= 1
    tree_items = trees[0]
    assert len(tree_items.get_children()) == 1
    val = tree_items.item(tree_items.get_children()[0])["values"]
    assert "Beras Premium 5kg" in str(val[2])
    assert "136 SAK" in str(val[3])

    # 3. Test clicking 'Cetak Lembar PO' triggers ReceiptDialog
    receipt_opened = []
    monkeypatch.setattr(
        "desktop.views.procurement_po_view.ReceiptDialog",
        lambda parent, title, txt, **kwargs: receipt_opened.append((title, txt))
    )
    btn_print_in.invoke()
    assert len(receipt_opened) == 1
    assert "PO-20260826-0001" in receipt_opened[0][0]
    assert "Beras Premium 5kg" in receipt_opened[0][1]

    detail_dlg.destroy()


def test_open_add_gr_dialog_requires_po_and_general_stock_and_auto_items(monkeypatch):
    from desktop.views.procurement_gr_view import ProcurementGRView

    root = get_safe_tk_root()
    mock_app = MagicMock()
    mock_app.winfo_toplevel.return_value = root

    gr_view = ProcurementGRView(root, mock_app)

    # 1. Test when no active PO exists -> dialog opens gracefully in Direct BPB mode
    gr_view.po_list = []
    gr_view.suppliers = [{"id": 5, "name": "PT Wings Surya"}]
    gr_view.products = [{"id": 20, "name": "Kopi Susu Mantap", "supplier_id": 5, "unit": "DUS", "buy_price": 120000.0}]
    monkeypatch.setattr("desktop.views.procurement_gr_view.api_client.get_purchase_orders", lambda **kw: [])
    monkeypatch.setattr("desktop.views.procurement_gr_view.api_client.get_suppliers", lambda **kw: gr_view.suppliers)
    monkeypatch.setattr("desktop.views.procurement_gr_view.api_client.get_all_products", lambda **kw: gr_view.products)

    gr_view.open_add_gr_dialog()
    dlg_direct = [w for w in gr_view.winfo_children() if isinstance(w, tk.Toplevel)]
    if not dlg_direct:
        dlg_direct = [w for w in root.winfo_children() if isinstance(w, tk.Toplevel)]
    assert len(dlg_direct) >= 1
    dlg_direct[-1].destroy()

    # 2. Test when active PO exists
    gr_view.po_list = [
        {
            "id": 101,
            "po_no": "PO-20260826-0101",
            "supplier_id": 5,
            "supplier_name": "PT Wings Surya",
            "order_date": "2026-08-26",
            "status": "ORDERED",
            "items": [
                {
                    "product_id": 20,
                    "barcode": "899111222333",
                    "product_name": "Kopi Susu Mantap",
                    "unit": "DUS",
                    "ordered_qty": 25,
                    "received_qty": 0,
                    "buy_price": 120000.0,
                    "subtotal": 3000000.0
                }
            ]
        }
    ]

    gr_view.open_add_gr_dialog()

    dialogs = [w for w in gr_view.winfo_children() if isinstance(w, tk.Toplevel)]
    if not dialogs:
        dialogs = [w for w in root.winfo_children() if isinstance(w, tk.Toplevel)]
    assert len(dialogs) >= 1
    dlg = dialogs[-1]

    # Find widgets
    combos = []
    entries = []
    trees = []
    labels = []
    def _find_w(w):
        if isinstance(w, (ttk.Combobox, SearchableSelect)):
            combos.append(w)
        elif isinstance(w, tk.Entry):
            entries.append(w)
        elif isinstance(w, ttk.Treeview):
            trees.append(w)
        elif isinstance(w, tk.Label):
            labels.append(w)
        for child in w.winfo_children():
            _find_w(child)
    _find_w(dlg)

    # A. Verify PO combobox does NOT contain Non-PO
    po_cb = combos[0]
    assert "(Penerimaan Non-PO / Langsung)" not in po_cb["values"]
    assert "PO-20260826-0101" in po_cb["values"][0]

    # B. Verify Supplier is readonly and contains PO supplier
    supp_entry = next((e for e in entries if e.cget("state") == "readonly"), None)
    assert supp_entry is not None, "Supplier entry must be readonly!"
    assert supp_entry.get() == "PT Wings Surya"

    # C. Verify Rak Penempatan combobox is GONE
    assert not any("Rak" in str(c.cget("values")) for c in combos), "Rak Penempatan combobox must be removed!"

    # D. Verify Stok Umum badge is shown
    stok_umum_lbl = next((l for l in labels if "Stok Umum Gudang" in l.cget("text")), None)
    assert stok_umum_lbl is not None, "Stok Umum Gudang badge must be displayed!"

    # E. Verify Treeview is auto-populated with PO items
    assert len(trees) >= 1
    tree_items = trees[0]
    assert len(tree_items.get_children()) == 1
    item_val = tree_items.item(tree_items.get_children()[0])["values"]
    assert str(item_val[1]) == "899111222333"
    assert item_val[2] == "Kopi Susu Mantap"
    assert "25 DUS" in str(item_val[3])  # Qty PO
    assert "25 DUS" in str(item_val[4])  # Qty Diterima default

    # F. Verify payload sent to api_client has rack_shelf_id = None
    submitted_payloads = []
    monkeypatch.setattr(
        "desktop.views.procurement_gr_view.api_client.create_goods_receipt",
        lambda payload: submitted_payloads.append(payload) or {"message": "Sukses", "id": 1, "receipt_no": "BPB-001"}
    )
    monkeypatch.setattr("tkinter.messagebox.showinfo", lambda *a, **k: None)
    # Find Simpan button
    btns = []
    def _find_btns(w):
        if isinstance(w, tk.Button):
            btns.append(w)
        for child in w.winfo_children():
            _find_btns(child)
    _find_btns(dlg)

    btn_save = next(b for b in btns if "Simpan Penerimaan" in b.cget("text"))
    btn_save.invoke()

    assert _wait_for(lambda: len(submitted_payloads) == 1), submitted_payloads
    sp = submitted_payloads[0]
    assert sp["po_id"] == 101
    assert sp["supplier_id"] == 5
    assert len(sp["items"]) == 1
    assert sp["items"][0]["product_id"] == 20
    assert sp["items"][0]["received_qty"] == 25
    assert sp["items"][0]["rack_shelf_id"] is None, "Must strictly be placed in General Stock (None)!"

    dlg.destroy()


def test_open_add_ret_dialog_requires_bpb_and_auto_items(monkeypatch):
    from desktop.views.procurement_return_view import ProcurementReturnView

    root = get_safe_tk_root()
    mock_app = MagicMock()
    mock_app.winfo_toplevel.return_value = root

    ret_view = ProcurementReturnView(root, mock_app)

    # 1. Test when no BPB exists -> warning shown and stops
    ret_view.gr_list = []
    warn_calls = []
    monkeypatch.setattr("desktop.views.procurement_return_view.messagebox.showwarning", lambda t, m, parent=None: warn_calls.append((t, m)))
    ret_view.open_add_ret_dialog()
    assert len(warn_calls) == 1
    assert "Tidak Ada BPB" in warn_calls[0][0]

    # 2. Test when BPB exists
    ret_view.gr_list = [
        {
            "id": 55,
            "receipt_no": "BPB-20260827-0055",
            "po_id": 12,
            "supplier_id": 3,
            "supplier_name": "PT Unilever Indonesia Tbk",
            "delivery_note_no": "SJ-ULV-1122",
            "receipt_date": "2026-08-27",
            "items": [
                {
                    "product_id": 50,
                    "barcode": "899222333444",
                    "product_name": "Beras Premium 5kg",
                    "unit": "SAK",
                    "received_qty": 20,
                    "buy_price": 50000.0,
                    "subtotal": 1000000.0
                }
            ]
        }
    ]

    ret_view.open_add_ret_dialog()

    dialogs = [w for w in ret_view.winfo_children() if isinstance(w, tk.Toplevel)]
    if not dialogs:
        dialogs = [w for w in root.winfo_children() if isinstance(w, tk.Toplevel)]
    assert len(dialogs) >= 1
    dlg = dialogs[-1]

    # Find widgets
    combos = []
    entries = []
    trees = []
    def _find_w(w):
        if isinstance(w, (ttk.Combobox, SearchableSelect)):
            combos.append(w)
        elif isinstance(w, tk.Entry):
            entries.append(w)
        elif isinstance(w, ttk.Treeview):
            trees.append(w)
        for child in w.winfo_children():
            _find_w(child)
    _find_w(dlg)

    # A. Verify BPB combobox exists and contains BPB number
    gr_cb = combos[0]
    assert "BPB-20260827-0055" in gr_cb["values"][0]

    # B. Verify Supplier is readonly and contains BPB supplier
    supp_entry = next((e for e in entries if e.cget("state") == "readonly" and "Unilever" in e.get()), None)
    assert supp_entry is not None, "Supplier entry must be readonly and contain BPB supplier!"

    # C. Verify No manual product selector combobox
    # Comboboxes present: 1 for BPB reference, 1 for Alasan Utama Retur
    assert len(combos) == 2, "Only BPB combobox and Alasan Utama combobox must exist; manual product combobox must be removed!"

    # D. Verify Treeview is auto-populated with BPB items
    assert len(trees) >= 1
    tree_items = trees[0]
    assert len(tree_items.get_children()) == 1
    item_val = tree_items.item(tree_items.get_children()[0])["values"]
    assert str(item_val[1]) == "899222333444"
    assert item_val[2] == "Beras Premium 5kg"
    assert "20 SAK" in str(item_val[3])  # Qty BPB
    assert "20 SAK" in str(item_val[4])  # Qty Diretur default

    # E. Verify submit sends BPB receipt_id and items
    submitted_payloads = []
    monkeypatch.setattr(
        "desktop.views.procurement_return_view.api_client.create_purchase_return",
        lambda payload: submitted_payloads.append(payload) or {"message": "Sukses", "id": 1, "return_no": "RET-001"}
    )
    monkeypatch.setattr("tkinter.messagebox.showinfo", lambda *a, **k: None)
    # Find Proses Retur button
    btns = []
    def _find_btns(w):
        if isinstance(w, tk.Button):
            btns.append(w)
        for child in w.winfo_children():
            _find_btns(child)
    _find_btns(dlg)

    btn_save = next(b for b in btns if "Proses Retur" in b.cget("text"))
    btn_save.invoke()

    assert _wait_for(lambda: len(submitted_payloads) == 1), submitted_payloads
    sp = submitted_payloads[0]
    assert sp["receipt_id"] == 55
    assert sp["po_id"] == 12
    assert sp["supplier_id"] == 3
    assert len(sp["items"]) == 1
    assert sp["items"][0]["product_id"] == 50
    assert sp["items"][0]["return_qty"] == 20
    assert sp["items"][0]["rack_shelf_id"] is None

    dlg.destroy()


def test_gr_view_po_status_tracking_and_recap_and_reprint(monkeypatch):
    root = get_safe_tk_root()
    mock_app = MagicMock()
    mock_app.winfo_toplevel.return_value = root

    gr_view = ProcurementGRView(root, mock_app)
    assert gr_view.active_subtab == "po"
    assert gr_view.tree_po_status is not None
    assert gr_view.paginator_po is not None

    # Test PO Status data rendering
    gr_view.po_status_list = [
        {
            "id": 101,
            "po_no": "PO-20261017-0001",
            "order_date": "2026-10-17",
            "supplier_name": "PT Sumber Rejeki",
            "pr_no": "PR-20261017-0001",
            "status": "ORDERED",
            "items_count": 3,
            "total_qty": 100,
            "total_received_qty": 0,
            "total_remaining_qty": 100,
            "subtotal": 1000000.0,
            "dpp": 1000000.0,
            "tax_amount": 120000.0,
            "grand_total": 1120000.0,
            "bpb_no": "-",
            "bpb_list": [],
            "items": [
                {"product_id": 1, "barcode": "111", "product_name": "Item A", "unit": "PCS", "ordered_qty": 50, "received_qty": 0, "buy_price": 10000.0, "subtotal": 500000.0},
                {"product_id": 2, "barcode": "222", "product_name": "Item B", "unit": "PCS", "ordered_qty": 50, "received_qty": 0, "buy_price": 10000.0, "subtotal": 500000.0}
            ]
        },
        {
            "id": 102,
            "po_no": "PO-20261017-0002",
            "order_date": "2026-10-17",
            "supplier_name": "CV Abadi Makmur",
            "pr_no": "PR-20261017-0002",
            "status": "RECEIVED",
            "items_count": 1,
            "total_qty": 200,
            "total_received_qty": 200,
            "total_remaining_qty": 0,
            "subtotal": 2000000.0,
            "dpp": 2000000.0,
            "tax_amount": 240000.0,
            "grand_total": 2240000.0,
            "bpb_no": "BPB-20261017-0004",
            "bpb_list": ["BPB-20261017-0004"],
            "items": [
                {"product_id": 3, "barcode": "333", "product_name": "Item C", "unit": "PCS", "ordered_qty": 200, "received_qty": 200, "buy_price": 10000.0, "subtotal": 2000000.0}
            ]
        }
    ]

    gr_view._render_po_status()
    children = gr_view.tree_po_status.get_children()
    assert len(children) == 2

    # Check row 1 values
    val1 = gr_view.tree_po_status.item(children[0])["values"]
    assert val1[1] == "[ ]"  # not checked
    assert val1[2] == "PO-20261017-0001"
    assert val1[4] == "PT Sumber Rejeki"
    assert val1[6] == 3  # items count
    assert val1[7] == 100  # total qty
    assert val1[8] == 0  # rec qty
    assert "Belum Diterima" in str(val1[12])  # status bpb
    assert val1[13] == "-"

    # Check row 2 values
    val2 = gr_view.tree_po_status.item(children[1])["values"]
    assert val2[2] == "PO-20261017-0002"
    assert val2[7] == 200
    assert val2[8] == 200
    assert "Sudah Diterima" in str(val2[12])
    assert val2[13] == "BPB-20261017-0004"

    # Test Check / Uncheck
    gr_view.tree_po_status.selection_set(children[0])
    gr_view._toggle_selected_po_check()
    assert 101 in gr_view.po_selected_ids
    val1_chk = gr_view.tree_po_status.item(children[0])["values"]
    assert val1_chk[1] == "[V]"

    gr_view._check_all_pos()
    assert 101 in gr_view.po_selected_ids and 102 in gr_view.po_selected_ids

    gr_view._uncheck_all_pos()
    assert len(gr_view.po_selected_ids) == 0

    # Test Tab Switch
    gr_view._switch_subtab("gr")
    assert gr_view.active_subtab == "gr"
    gr_view._switch_subtab("po")
    assert gr_view.active_subtab == "po"

    # Test open_view_po_recap_dialog
    po_item = gr_view.po_status_list[0]
    gr_view.open_view_po_recap_dialog(po_item)
    dialogs = [w for w in gr_view.winfo_children() if isinstance(w, tk.Toplevel)]
    if not dialogs:
        dialogs = [w for w in root.winfo_children() if isinstance(w, tk.Toplevel)]
    assert len(dialogs) >= 1
    top_dlg = dialogs[-1]
    assert "Detail Rekap PO" in top_dlg.title()
    top_dlg.destroy()

    # Test print_selected_po & open_add_gr_dialog
    monkeypatch.setattr("desktop.views.procurement_gr_view.ReceiptDialog", lambda *a, **k: None)
    monkeypatch.setattr("desktop.views.procurement_gr_view.api_client.get_purchase_orders", lambda **kw: gr_view.po_status_list)
    monkeypatch.setattr("desktop.views.procurement_gr_view.api_client.get_products", lambda **kw: [])
    monkeypatch.setattr("desktop.views.procurement_gr_view.api_client.get_suppliers", lambda **kw: [])
    gr_view.print_selected_po(po_item)

    # Test open_add_gr_dialog with preferred_po_id
    gr_view.open_add_gr_dialog(preferred_po_id=101)
    gr_dialogs = [w for w in gr_view.winfo_children() if isinstance(w, tk.Toplevel)]
    if not gr_dialogs:
        gr_dialogs = [w for w in root.winfo_children() if isinstance(w, tk.Toplevel)]
    assert len(gr_dialogs) >= 1
    gr_dlg = gr_dialogs[-1]
    assert "Penerimaan Barang Supplier (BPB)" in gr_dlg.title()
    gr_dlg.destroy()



def test_po_and_gr_dialogs_open_maximized(monkeypatch):
    import time
    root = get_safe_tk_root()
    mock_app = MagicMock()
    mock_app.winfo_toplevel.return_value = root
    mock_app.home_canvas = tk.Frame(root, width=1000, height=700)
    mock_app.content_container = mock_app.home_canvas
    mock_app.view_stack = mock_app.home_canvas

    # 1. Test PO Dialog opens maximized
    po_view = ProcurementPOView(root, mock_app)
    po_view.suppliers = [{"id": 1, "name": "PT Sumber Pangan"}]
    po_view.products = [{"id": 1, "name": "Beras Premium 5kg", "supplier_id": 1, "unit": "SAK", "buy_price": 65000}]
    po_view.pr_list = []

    po_view.open_add_po_dialog()
    dlg_pos = [w for w in po_view.winfo_children() if isinstance(w, tk.Toplevel)]
    if not dlg_pos:
        dlg_pos = [w for w in root.winfo_children() if isinstance(w, tk.Toplevel)]
    assert dlg_pos, "PO dialog should be opened"
    dlg_po = dlg_pos[-1]
    root.update()
    time.sleep(0.15)
    root.update()
    assert dlg_po.wm_state() == "zoomed", f"Expected PO dialog to be zoomed, got {dlg_po.wm_state()}"
    dlg_po.destroy()

    # 2. Test GR Dialog opens maximized
    from desktop.views.procurement_gr_view import ProcurementGRView
    gr_view = ProcurementGRView(root, mock_app)
    gr_view.po_list = []
    gr_view.suppliers = [{"id": 5, "name": "PT Wings Surya"}]
    gr_view.products = [{"id": 20, "name": "Kopi Susu Mantap", "supplier_id": 5, "unit": "DUS", "buy_price": 120000.0}]
    monkeypatch.setattr("desktop.views.procurement_gr_view.api_client.get_purchase_orders", lambda **kw: [])
    monkeypatch.setattr("desktop.views.procurement_gr_view.api_client.get_suppliers", lambda **kw: gr_view.suppliers)
    monkeypatch.setattr("desktop.views.procurement_gr_view.api_client.get_all_products", lambda **kw: gr_view.products)

    gr_view.open_add_gr_dialog()
    dlg_grs = [w for w in gr_view.winfo_children() if isinstance(w, tk.Toplevel)]
    if not dlg_grs:
        dlg_grs = [w for w in root.winfo_children() if isinstance(w, tk.Toplevel)]
    assert dlg_grs, "GR dialog should be opened"
    dlg_gr = dlg_grs[-1]
    root.update()
    time.sleep(0.15)
    root.update()
    assert dlg_gr.wm_state() == "zoomed", f"Expected GR dialog to be zoomed, got {dlg_gr.wm_state()}"
    dlg_gr.destroy()



def test_edit_gr_item_qty_and_invoice_buy_price(monkeypatch):
    from desktop.views.procurement_gr_view import ProcurementGRView

    root = get_safe_tk_root()
    mock_app = MagicMock()
    mock_app.winfo_toplevel.return_value = root

    gr_view = ProcurementGRView(root, mock_app)
    gr_view.po_list = [
        {
            "id": 105,
            "po_no": "PO-20261123-0005",
            "supplier_id": 10,
            "supplier_name": "CV Sumber Makmur",
            "order_date": "2026-11-23",
            "status": "ORDERED",
            "items": [
                {
                    "product_id": 50,
                    "barcode": "8999888777",
                    "product_name": "Minyak Goreng 2L",
                    "unit": "POUCH",
                    "ordered_qty": 10,
                    "received_qty": 0,
                    "buy_price": 32000.0,
                    "subtotal": 320000.0
                }
            ]
        }
    ]
    gr_view.suppliers = [{"id": 10, "name": "CV Sumber Makmur", "is_pkp": False}]
    # Cegah request jaringan nyata: worker simpan bisa tertahan di antrean executor
    # sampai monkeypatch dilepas, sehingga yang terpanggil malah fungsi asli.
    monkeypatch.setattr("desktop.views.procurement_gr_view.api_client.get_purchase_orders", lambda **kw: gr_view.po_list)
    monkeypatch.setattr("desktop.views.procurement_gr_view.api_client.get_suppliers", lambda **kw: gr_view.suppliers)
    monkeypatch.setattr("desktop.views.procurement_gr_view.api_client.get_all_products", lambda **kw: [])

    gr_view.open_add_gr_dialog()
    dialogs = [w for w in gr_view.winfo_children() if isinstance(w, tk.Toplevel)]
    if not dialogs:
        dialogs = [w for w in root.winfo_children() if isinstance(w, tk.Toplevel)]
    assert dialogs
    dlg = dialogs[-1]

    # Find treeview and button
    trees = []
    btns = []
    def _find(w):
        if isinstance(w, ttk.Treeview): trees.append(w)
        elif isinstance(w, tk.Button): btns.append(w)
        for c in w.winfo_children(): _find(c)
    _find(dlg)

    tree_items = trees[0]
    assert len(tree_items.get_children()) == 1
    tree_items.selection_set("0")

    btn_edit = next(b for b in btns if "Ubah Qty & Harga Faktur" in b.cget("text"))
    btn_edit.invoke()

    eq_dialogs = [w for w in dlg.winfo_children() if isinstance(w, tk.Toplevel)]
    assert eq_dialogs
    eq_dlg = eq_dialogs[-1]
    assert "Ubah Qty & Harga Beli Faktur" in eq_dlg.title()

    # Find entry widgets in eq_dlg
    eq_entries = []
    def _find_entries(w):
        if isinstance(w, tk.Entry): eq_entries.append(w)
        for c in w.winfo_children(): _find_entries(c)
    _find_entries(eq_dlg)
    assert len(eq_entries) == 2

    ent_q, ent_p = eq_entries[0], eq_entries[1]
    # Update qty to 8 and invoice price to 34500 (kenaikan harga dari 32.000)
    ent_q.delete(0, "end")
    ent_q.insert(0, "8")
    ent_p.delete(0, "end")
    ent_p.insert(0, "34500")

    # Find Save button in eq_dlg
    eq_btns = []
    def _find_eq_btns(w):
        if isinstance(w, tk.Button): eq_btns.append(w)
        for c in w.winfo_children(): _find_eq_btns(c)
    _find_eq_btns(eq_dlg)

    btn_save_item = next(b for b in eq_btns if "Simpan Perubahan" in b.cget("text"))
    btn_save_item.invoke()

    # Verify updated row in treeview
    row_val = tree_items.item("0")["values"]
    assert "8 POUCH" in str(row_val[4])  # received qty
    assert "34.500" in str(row_val[5])  # buy_price
    assert "276.000" in str(row_val[6]) # subtotal = 8 * 34500

    # Test submit payload carries updated buy_price
    submitted = []
    monkeypatch.setattr(
        "desktop.views.procurement_gr_view.api_client.create_goods_receipt",
        lambda p: submitted.append(p) or {"message": "Sukses", "id": 1, "receipt_no": "BPB-NEW"}
    )
    monkeypatch.setattr("tkinter.messagebox.showinfo", lambda *a, **k: None)

    btn_save_gr = next(b for b in btns if "Simpan Penerimaan" in b.cget("text"))
    btn_save_gr.invoke()

    assert _wait_for(lambda: len(submitted) == 1), submitted
    sp = submitted[0]
    assert sp["items"][0]["received_qty"] == 8.0
    assert sp["items"][0]["buy_price"] == 34500.0

    dlg.destroy()









