import pytest
import tkinter as tk

def test_main_window_shortcuts_no_f3_collision():
    """
    ⚡ Verifikasi UI-003: main_window tidak lagi merebut shortcut F3
    (F3 sepenuhnya dihibahkan ke Pending Sales POS).
    Toggle sidebar menggunakan Ctrl+B.
    """
    from desktop.main_window import MainWindow

    root = tk.Tk()
    root.withdraw()
    try:
        # Periksa implementasi _bind_global_shortcuts pada class MainWindow
        import inspect
        src = inspect.getsource(MainWindow._bind_global_shortcuts)
        assert '"<F3>"' not in src and "'<F3>'" not in src, "F3 masih ter-bind di main_window!"
        assert "<Control-b>" in src, "Ctrl+B harus ter-bind untuk toggle_sidebar"
    finally:
        root.destroy()

def test_pos_view_shortcuts_and_ergonomics():
    """
    ⚡ Verifikasi UI-003: pos_view memiliki shortcut teratur:
    - F3 untuk pending sales
    - F6 untuk sales return
    - Control-z untuk undo remove cart
    - Alt-t untuk transfer payment
    """
    from desktop.views.pos_view import POSView
    import inspect

    src = inspect.getsource(POSView._bind_pos_shortcuts)
    assert "<F3>" in src, "F3 harus ter-bind ke pending sales"
    assert "<F6>" in src, "F6 harus ter-bind ke sales return"
    assert "<Control-z>" in src, "Ctrl+Z harus ter-bind ke undo remove"
    assert "<Alt-t>" in src, "Alt+T harus ter-bind ke transfer payment"

def test_pos_view_scan_alert_and_undo_helpers():
    """
    ⚡ Verifikasi UI-003: pos_view menyediakan banner scan non-intrusif
    dan mekanisme undo penghapusan keranjang.
    """
    from desktop.views.pos_view import POSView

    # Pastikan method helper banner dan undo tersedia
    assert hasattr(POSView, "show_scan_alert"), "POSView harus memiliki show_scan_alert"
    assert hasattr(POSView, "_hide_scan_alert"), "POSView harus memiliki _hide_scan_alert"
    assert hasattr(POSView, "show_undo_cart_banner"), "POSView harus memiliki show_undo_cart_banner"
    assert hasattr(POSView, "_undo_remove_cart"), "POSView harus memiliki _undo_remove_cart"
    assert hasattr(POSView, "_hide_undo_banner"), "POSView harus memiliki _hide_undo_banner"
