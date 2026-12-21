import pytest
import tkinter as tk

def test_main_window_shortcuts_no_f3_collision():
    """
    ⚡ Verifikasi UI-003: main_window tidak lagi merebut shortcut F3
    (F3 sepenuhnya dihibahkan ke Pending Sales POS).
    Toggle sidebar menggunakan Ctrl+B.
    """
    from desktop.main_window import MainWindow

    # Periksa implementasi _bind_global_shortcuts pada class MainWindow
    import inspect
    src = inspect.getsource(MainWindow._bind_global_shortcuts)
    assert '"<F3>"' not in src and "'<F3>'" not in src, "F3 masih ter-bind di main_window!"
    assert "<Control-b>" in src, "Ctrl+B harus ter-bind untuk toggle_sidebar"

def test_pos_view_shortcuts_and_ergonomics():
    """
    ⚡ Verifikasi UI-003: pos_view memiliki shortcut teratur:
    - F3 untuk pending sales
    - F6 untuk sales return
    - Control-z untuk undo remove cart
    - Alt-t (TRANSFER) tidak ter-bind karena ditolak backend checkout
    """
    from desktop.views.pos_view import POSView
    import inspect

    src = inspect.getsource(POSView._bind_pos_shortcuts)
    assert "<F3>" in src, "F3 harus ter-bind ke pending sales"
    assert "<F6>" in src, "F6 harus ter-bind ke sales return"
    assert "<Control-z>" in src, "Ctrl+Z harus ter-bind ke undo remove"
    assert "<Alt-t>" not in src, "Alt+T (TRANSFER) tidak boleh ter-bind karena ditolak backend"
    assert "<Escape>" in src, "Escape harus ter-bind ke _clear_cart"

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


def test_no_bind_all_in_pos_view():
    """
    ⚡ Verifikasi Fase 2: pos_view tidak lagi memakai bind_all() untuk shortcut
    (mencegah kebocoran shortcut ke seluruh window aplikasi).
    """
    from desktop.views.pos_view import POSView
    import inspect
    src = inspect.getsource(POSView._bind_pos_shortcuts)
    assert ".bind_all(" not in src, "POSView._bind_pos_shortcuts tidak boleh memanggil .bind_all()!"
    assert hasattr(POSView, "_apply_pos_bindtag"), "POSView harus memiliki helper _apply_pos_bindtag"


def test_main_window_pos_guards_and_no_double_fire():
    """
    ⚡ Verifikasi Fase 2: MainWindow memiliki guard saat tab POS aktif,
    sehingga F1, F2, F4, F8 tidak double-fire.
    """
    from desktop.main_window import MainWindow
    import inspect
    src_f1 = inspect.getsource(MainWindow._shortcut_f1)
    src_f2 = inspect.getsource(MainWindow._shortcut_scanner)
    src_f4 = inspect.getsource(MainWindow._shortcut_pay)
    src_f8 = inspect.getsource(MainWindow._shortcut_pay_qris)

    assert 'self.active_view_key == "pos"' in src_f1, "Guard active_view_key == pos hilang di _shortcut_f1"
    assert 'self.active_view_key == "pos"' in src_f2, "Guard active_view_key == pos hilang di _shortcut_scanner"
    assert 'self.active_view_key == "pos"' in src_f4, "Guard active_view_key == pos hilang di _shortcut_pay"
    assert 'self.active_view_key == "pos"' in src_f8, "Guard active_view_key == pos hilang di _shortcut_pay_qris"


def test_shortcut_behavior_pos_vs_non_pos():
    """
    ⚡ Verifikasi Fase 2 Runtime Behavior:
    - Saat tab aktif adalah 'dashboard', F1 memanggil switch_to_tab('pos').
    - Saat tab aktif adalah 'pos', F1, F2, F4, F8 di-skip oleh MainWindow (pos_view yang menangani).
    """
    from desktop.main_window import MainWindow
    from unittest.mock import MagicMock

    mock_win = MagicMock(spec=MainWindow)
    mock_win.active_view_key = "dashboard"
    mock_win.current_user = {"id": 1, "username": "admin"}
    mock_win.views = {"pos": MagicMock()}

    # 1. Non-POS tab (dashboard): F1 memicu switch_to_tab("pos")
    MainWindow._shortcut_f1(mock_win)
    mock_win.switch_to_tab.assert_called_once_with("pos")

    # 2. POS tab active: F1 di-skip (tidak memanggil switch_to_tab lagi)
    mock_win.switch_to_tab.reset_mock()
    mock_win.active_view_key = "pos"
    MainWindow._shortcut_f1(mock_win)
    mock_win.switch_to_tab.assert_not_called()

    # 3. POS tab active: F2 di-skip (tidak memanggil switch_to_tab lagi)
    mock_win.switch_to_tab.reset_mock()
    MainWindow._shortcut_scanner(mock_win)
    mock_win.switch_to_tab.assert_not_called()

    # 4. POS tab active: F4 di-skip (tidak memanggil open_checkout dari global)
    mock_win.views["pos"].open_checkout.reset_mock()
    MainWindow._shortcut_pay(mock_win)
    mock_win.views["pos"].open_checkout.assert_not_called()

    # 5. POS tab active: F8 di-skip (tidak memanggil open_checkout dari global)
    mock_win.views["pos"].open_checkout.reset_mock()
    MainWindow._shortcut_pay_qris(mock_win)
    mock_win.views["pos"].open_checkout.assert_not_called()


def test_cross_day_shift_message_no_misleading_f7():
    """
    ⚡ Verifikasi H2: Pesan shift lintas hari tidak boleh mencantumkan '[F7]'
    karena F7 adalah Kartu Debit di POS dan shift diarahkan secara otomatis.
    """
    from desktop.main_window import MainWindow
    import inspect

    src = inspect.getsource(MainWindow.switch_to_tab)
    assert "Shift Kasir [F7]" not in src, "Pesan shift lintas hari masih menyebut 'Shift Kasir [F7]'!"
    assert "menu Shift Kasir" in src


def test_payment_dialog_shortcuts_consistency():
    """
    ⚡ Verifikasi H2: PaymentDialog harus memetakan F7 ke DEBIT dan Escape ke destroy,
    bukan F9 ke DEBIT.
    """
    from desktop.views.payment_dialog import PaymentDialog
    import inspect

    src = inspect.getsource(PaymentDialog._bind_keys)
    assert "<F7>" in src, "F7 harus ter-bind ke DEBIT di PaymentDialog"
    assert "<F9>" not in src, "F9 tidak boleh ter-bind ke DEBIT di PaymentDialog!"
    assert "<Escape>" in src, "Escape harus ter-bind ke destroy di PaymentDialog"


def test_main_window_close_active_view_pos_guard():
    """
    ⚡ Verifikasi H2: close_active_view tidak boleh melakukan switch_to_tab('pos')
    jika active_view_key sudah 'pos'.
    """
    from desktop.main_window import MainWindow
    from unittest.mock import MagicMock

    mock_win = MagicMock(spec=MainWindow)
    mock_win.active_view_key = "pos"
    mock_win.current_user = {"id": 1, "username": "kasir"}

    MainWindow.close_active_view(mock_win)
    mock_win.switch_to_tab.assert_not_called()



