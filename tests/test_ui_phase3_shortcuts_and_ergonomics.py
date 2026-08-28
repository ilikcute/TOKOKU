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


def test_pos_add_to_cart_stock_guard():
    """
    ⚡ Verifikasi Stock Guard POS:
    - Produk dengan stok 0 langsung ditolak saat scan/add_to_cart (tidak masuk keranjang).
    - Produk dengan stok terbatas tidak boleh melebihi batas stok toko.
    """
    from desktop.views.pos_view import POSView
    from unittest.mock import MagicMock

    root = tk.Tk()
    root.withdraw()
    try:
        mock_app = MagicMock()
        mock_app.active_shift = {"id": 1, "register_no": "REG-01"}
        mock_app.current_user = {"id": 1, "full_name": "Kasir Test"}

        pos = POSView(root, mock_app)

        # 1. Produk dengan stok 0 -> Ditolak masuk keranjang
        prod_zero = {
            "id": 101,
            "name": "Beras Premium 5kg",
            "sell_price": 65000.0,
            "unit": "SAK",
            "total_stock_qty": 0
        }
        res_zero = pos.add_to_cart(prod_zero, qty=1)
        assert res_zero is False, "Produk dengan stok 0 harus ditolak masuk keranjang!"
        assert len(pos.cart) == 0, "Keranjang harus tetap kosong!"

        # 2. Produk dengan stok 2 -> Bisa tambah 2, tapi ditolak jika minta 3
        prod_two = {
            "id": 102,
            "name": "Minyak Goreng 2L",
            "sell_price": 35000.0,
            "unit": "POUCH",
            "total_stock_qty": 2
        }
        res_ok1 = pos.add_to_cart(prod_two, qty=1)
        assert res_ok1 is True
        assert len(pos.cart) == 1
        assert pos.cart[0]["qty"] == 1

        res_ok2 = pos.add_to_cart(prod_two, qty=1)
        assert res_ok2 is True
        assert pos.cart[0]["qty"] == 2

        # Tambah ke-3 (melebihi stok 2) -> Ditolak
        res_overflow = pos.add_to_cart(prod_two, qty=1)
        assert res_overflow is False
        assert pos.cart[0]["qty"] == 2
    finally:
        root.destroy()

