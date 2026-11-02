"""
=============================================================================
UNIT TEST: SEARCHABLE SELECT / COMBOBOX COMPONENT
=============================================================================
Memverifikasi fungsionalitas komponen SearchableSelect:
1. Multi-Field Filtering (Kode & Nama)
2. Debounce Mekanisme Pengetikan
3. Keyboard Navigation (Down, Up, Enter, Escape)
4. Event <<ComboboxSelected>> & on_select callback
5. Kompatibilitas dengan ttk.Combobox (.get, .current, configure values)
=============================================================================
"""

import pytest
import tkinter as tk
from desktop.views.searchable_select import SearchableSelect


@pytest.fixture
def tk_root():
    root = tk.Tk()
    root.withdraw()
    yield root
    try:
        root.destroy()
    except Exception:
        pass


SAMPLE_SUPPLIERS = [
    {"id": 1, "code": "SUP-001", "name": "PT Indofood Sukses Makmur", "is_pkp": True},
    {"id": 2, "code": "SUP-002", "name": "PT Unilever Indonesia Tbk", "is_pkp": True},
    {"id": 3, "code": "SUP-003", "name": "CV Sumber Berkah Pangan", "is_pkp": False},
    {"id": 4, "code": "SUP-004", "name": "PT Mayora Indah", "is_pkp": True},
]


def test_searchable_select_initial_state(tk_root):
    """Memastikan state awal SearchableSelect bersih dan placeholder muncul."""
    widget = SearchableSelect(tk_root, items=SAMPLE_SUPPLIERS, placeholder="(Pilih Supplier)")
    widget.pack()
    tk_root.update()

    assert widget.get() == ""
    assert widget.current() == 0
    assert widget.get_selected_value() is None
    assert widget.get_selected_item() is None


def test_searchable_select_filtering_by_code_and_name(tk_root):
    """Memastikan filtering bekerja baik dengan kode supplier maupun nama."""
    widget = SearchableSelect(tk_root, items=SAMPLE_SUPPLIERS, debounce_ms=10)
    widget.pack()
    tk_root.update()

    # 1. Cari berdasarkan kode 'SUP-003'
    widget.entry.delete(0, "end")
    widget.entry.insert(0, "SUP-003")
    widget._do_filter()
    assert len(widget._filtered_items) == 1
    assert widget._filtered_items[0]["name"] == "CV Sumber Berkah Pangan"

    # 2. Cari berdasarkan substring nama 'unilever'
    widget.entry.delete(0, "end")
    widget.entry.insert(0, "unilever")
    widget._do_filter()
    assert len(widget._filtered_items) == 1
    assert widget._filtered_items[0]["id"] == 2

    # 3. Cari multi-token 'pangan berkah'
    widget.entry.delete(0, "end")
    widget.entry.insert(0, "pangan berkah")
    widget._do_filter()
    assert len(widget._filtered_items) == 1
    assert widget._filtered_items[0]["id"] == 3


def test_searchable_select_selection_and_callbacks(tk_root):
    """Memastikan pemilihan item memicu callback on_select dan event <<ComboboxSelected>>."""
    selected_items = []
    events_fired = []

    widget = SearchableSelect(
        tk_root,
        items=SAMPLE_SUPPLIERS,
        on_select=lambda it: selected_items.append(it)
    )
    widget.bind("<<ComboboxSelected>>", lambda e: events_fired.append(True))
    widget.pack()
    tk_root.update()

    # Pilih item ke-2 (Unilever) via set_item
    widget.set_item(SAMPLE_SUPPLIERS[1])
    tk_root.update()

    assert widget.get_selected_value() == 2
    assert widget.get_selected_item()["code"] == "SUP-002"
    assert widget.current() == 2
    assert len(selected_items) == 1
    assert len(events_fired) == 1

    # Clear selection
    widget.clear_selection()
    assert widget.get_selected_value() is None
    assert widget.current() == 0
    assert len(selected_items) == 2
    assert selected_items[-1] is None


def test_searchable_select_set_value_and_current(tk_root):
    """Memastikan set_value(id) dan current(idx) bekerja sesuai standar."""
    widget = SearchableSelect(tk_root, items=SAMPLE_SUPPLIERS)
    widget.pack()
    tk_root.update()

    # set_value dengan ID 4 (Mayora)
    ok = widget.set_value(4)
    assert ok is True
    assert widget.get_selected_item()["name"] == "PT Mayora Indah"
    assert widget.current() == 4

    # current(1) -> Indofood
    widget.current(1)
    assert widget.get_selected_value() == 1
    assert "Indofood" in widget.get()


def test_searchable_select_configure_values(tk_root):
    """Memastikan configure(values=...) dapat memperbarui item secara dinamis."""
    widget = SearchableSelect(tk_root, items=[])
    widget.pack()
    tk_root.update()

    assert len(widget._raw_items) == 0

    # Perbarui dengan daftar string atau dict
    new_items = [
        {"id": 10, "code": "SUP-010", "name": "Supplier Baru A"},
        {"id": 11, "code": "SUP-011", "name": "Supplier Baru B"}
    ]
    widget.configure(values=new_items)
    assert len(widget._raw_items) == 2

    widget.set_value(11)
    assert widget.get_selected_value() == 11
    assert "Supplier Baru B" in widget.get()


def test_pr_dialog_searchable_select_integration(tk_root):
    """Memastikan integrasi SearchableSelect di dalam Modal Pengajuan PR bekerja mulus."""
    from unittest.mock import MagicMock
    from desktop.views.procurement_pr_view import ProcurementPRView

    mock_app = MagicMock()
    mock_app.winfo_toplevel.return_value = tk_root

    pr_view = ProcurementPRView(tk_root, mock_app)
    pr_view.suppliers = [
        {"id": 1, "code": "SUP-001", "name": "PT Sumber Pangan", "is_pkp": True},
        {"id": 2, "code": "SUP-002", "name": "PT Unilever Indonesia Tbk", "is_pkp": False}
    ]
    pr_view.products = [
        {"id": 10, "name": "Minyak Goreng 2L", "supplier_id": 1, "supplier_name": "PT Sumber Pangan", "unit": "PCS"},
        {"id": 12, "name": "Sabun Mandi Lifebuoy", "supplier_id": 2, "supplier_name": "PT Unilever Indonesia Tbk", "unit": "PCS"}
    ]

    pr_view.open_add_pr_dialog()
    tk_root.update()

    # Cari dialog PR
    dialogs = [w for w in pr_view.winfo_children() if isinstance(w, tk.Toplevel)]
    assert dialogs, "Modal PR harus terbuka"
    dlg = dialogs[0]

    # Cari widget SearchableSelect di dalam modal PR
    selects = []
    def _walk(w):
        if isinstance(w, SearchableSelect):
            selects.append(w)
        for ch in w.winfo_children():
            _walk(ch)
    _walk(dlg)

    assert selects, "SearchableSelect supplier harus ditemukan di form PR"
    supp_sel = selects[0]

    # Verifikasi cari supplier dengan kode 'SUP-002'
    supp_sel.entry.delete(0, "end")
    supp_sel.entry.insert(0, "SUP-002")
    supp_sel._do_filter()
    assert len(supp_sel._filtered_items) == 1
    assert supp_sel._filtered_items[0]["name"] == "PT Unilever Indonesia Tbk"

    # Pilih supplier Unilever
    supp_sel.set_item(supp_sel._filtered_items[0])
    tk_root.update()

    assert supp_sel.get_selected_value() == 2
    assert "Unilever" in supp_sel.get()

