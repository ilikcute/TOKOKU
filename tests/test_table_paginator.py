import pytest
import tkinter as tk
from unittest.mock import patch
from desktop.views.pagination_helper import TablePaginator

@pytest.fixture(scope="module")
def root():
    r = tk.Tk()
    r.withdraw()
    yield r
    try:
        r.destroy()
    except Exception:
        pass


def test_paginator_default_and_slicing(root):
    page_events = []
    def on_change():
        page_events.append(True)

    frame = tk.Frame(root)
    paginator = TablePaginator(frame, on_change, page_size=25)

    data = list(range(100)) # 100 items

    # Initial slice: should be 0..25
    slice_data, offset = paginator.get_slice(data)
    assert len(slice_data) == 25
    assert slice_data[0] == 0
    assert slice_data[-1] == 24
    assert offset == 0
    assert paginator.total_pages == 4
    assert paginator.current_page == 1

    # Go Next -> Hal 2 (25..50)
    paginator.go_next()
    slice_data, offset = paginator.get_slice(data)
    assert len(slice_data) == 25
    assert slice_data[0] == 25
    assert offset == 25
    assert paginator.current_page == 2

    # Go Last -> Hal 4 (75..100)
    paginator.go_last()
    slice_data, offset = paginator.get_slice(data)
    assert len(slice_data) == 25
    assert slice_data[0] == 75
    assert offset == 75
    assert paginator.current_page == 4

    # Go Prev -> Hal 3 (50..75)
    paginator.go_prev()
    slice_data, offset = paginator.get_slice(data)
    assert len(slice_data) == 25
    assert slice_data[0] == 50
    assert offset == 50
    assert paginator.current_page == 3

    # Go First -> Hal 1 (0..25)
    paginator.go_first()
    slice_data, offset = paginator.get_slice(data)
    assert slice_data[0] == 0
    assert paginator.current_page == 1

def test_paginator_change_page_size_options(root):
    frame = tk.Frame(root)
    paginator = TablePaginator(frame, lambda: None, page_size=25)
    data = list(range(120))

    # Switch to 50
    paginator.cb_page_size.set("50")
    paginator._on_page_size_changed()
    slice_data, offset = paginator.get_slice(data)
    assert len(slice_data) == 50
    assert paginator.total_pages == 3
    assert paginator.current_page == 1

    # Switch to 15
    paginator.cb_page_size.set("15")
    paginator._on_page_size_changed()
    slice_data, offset = paginator.get_slice(data)
    assert len(slice_data) == 15
    assert paginator.total_pages == 8

    # Switch to 100
    paginator.cb_page_size.set("100")
    paginator._on_page_size_changed()
    slice_data, offset = paginator.get_slice(data)
    assert len(slice_data) == 100
    assert paginator.total_pages == 2

def test_paginator_option_all_under_threshold(root):
    frame = tk.Frame(root)
    paginator = TablePaginator(frame, lambda: None, page_size=25)
    data = list(range(350)) # 350 items <= 500 threshold

    paginator.get_slice(data) # sets total_items to 350

    # Select "Semua" -> should NOT prompt dialog
    with patch("tkinter.messagebox.askyesno") as mock_ask:
        paginator.cb_page_size.set("Semua")
        paginator._on_page_size_changed()
        mock_ask.assert_not_called()

    slice_data, offset = paginator.get_slice(data)
    assert len(slice_data) == 350
    assert offset == 0
    assert paginator.total_pages == 1

def test_paginator_option_all_over_threshold_confirm_and_cancel(root):
    frame = tk.Frame(root)
    paginator = TablePaginator(frame, lambda: None, page_size=50)
    data = list(range(1200)) # 1200 items > 500 threshold

    paginator.get_slice(data) # sets total_items to 1200

    # Scenario A: User selects "Semua", but clicks CANCEL (False)
    with patch("tkinter.messagebox.askyesno", return_value=False) as mock_ask:
        paginator.cb_page_size.set("Semua")
        paginator._on_page_size_changed()
        mock_ask.assert_called_once()
        assert paginator.cb_page_size.get() == "50" # Restores previous page size!
        assert paginator.page_size == 50

    slice_data, _ = paginator.get_slice(data)
    assert len(slice_data) == 50

    # Scenario B: User selects "Semua" and clicks YES (True)
    with patch("tkinter.messagebox.askyesno", return_value=True) as mock_ask:
        paginator.cb_page_size.set("Semua")
        paginator._on_page_size_changed()
        mock_ask.assert_called_once()
        assert paginator.cb_page_size.get() == "Semua"

    slice_data, _ = paginator.get_slice(data)
    assert len(slice_data) == 1200


def test_paginator_set_compact_updates_buttons_and_page_size_selector(root):
    from desktop.styles import scale_dpi

    frame = tk.Frame(root)
    frame.pack()
    paginator = TablePaginator(frame, lambda: None, page_size=25, compact=True)
    paginator.pack(fill="x")
    paginator.update_pagination(100)
    root.update_idletasks()

    for btn, sym, tip in (
        (paginator.btn_first, "«", "Halaman Pertama"),
        (paginator.btn_prev, "‹", "Halaman Sebelumnya"),
        (paginator.btn_next, "›", "Halaman Berikutnya"),
        (paginator.btn_last, "»", "Halaman Terakhir"),
    ):
        assert btn.cget("text") == sym
        assert getattr(btn, "_tooltip_text", "") == tip
        slot = btn.master.master if getattr(btn, "_owns_border_frame", False) else btn.master
        assert slot.winfo_reqwidth() == scale_dpi(40)
        assert slot.winfo_reqheight() == scale_dpi(40)

    assert paginator._size_box.winfo_manager() == ""
    assert paginator.lbl_page.cget("text") == "Hal 1 / 4"
    assert paginator.lbl_info.cget("text") == "Menampilkan 1-25 dari 100 data"

    paginator.set_compact(False)
    assert paginator.btn_first.cget("text") == "«"
    assert paginator.btn_prev.cget("text") == "‹"
    assert paginator.btn_next.cget("text") == "›"
    assert paginator.btn_last.cget("text") == "»"
    assert paginator._size_box.winfo_manager() == "pack"
    assert paginator.lbl_page.cget("text") == "Hal 1 / 4"
    assert paginator.lbl_info.cget("text") == "Menampilkan 1-25 dari 100 data"

    paginator.update_pagination(15218)
    assert paginator.lbl_page.cget("text") == "Hal 1 / 609"
    assert paginator.lbl_info.cget("text") == "Menampilkan 1-25 dari 15.218 data"

    paginator.set_compact(True)
    assert paginator.btn_first.cget("text") == "«"
    assert paginator.btn_prev.cget("text") == "‹"
    assert paginator.btn_next.cget("text") == "›"
    assert paginator.btn_last.cget("text") == "»"
    assert paginator._size_box.winfo_manager() == ""
    assert paginator.lbl_page.cget("text") == "Hal 1 / 609"
    assert paginator.lbl_info.cget("text") == "Menampilkan 1-25 dari 15.218 data"
