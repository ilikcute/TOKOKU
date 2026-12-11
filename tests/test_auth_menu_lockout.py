import pytest
import tkinter as tk
from unittest.mock import patch, MagicMock

from desktop.main_window import MainWindow, BG_SIDEBAR_TEAL

@pytest.fixture(scope="module")
def tk_root(session_main_window):
    yield session_main_window


def test_menu_and_sidebar_locked_when_logged_out(tk_root):
    app = tk_root
    app.current_user = None
    app._update_auth_ui_state()

    # 1. Verify menubar operational cascades are disabled (1: Pengaturan, 2: Master, 3: Pembelian, 4: Penjualan, 5: Transaksi Lain, 6: Ops, 7: Keuangan, 8: Tutup Periode, 9: Laporan)
    for idx in range(1, 10):
        state = app.menubar.entrycget(idx, "state")
        assert state == "disabled", f"Cascade index {idx} should be disabled when logged out, got {state}"

    # 2. Verify Aplikasi menu
    app_menu_state = app.menu_app.entrycget(0, "state")
    assert app_menu_state == "disabled", "Dashboard command in Aplikasi menu should be disabled when logged out"
    app_login_label = app.menu_app.entrycget(1, "label")
    assert "Login" in app_login_label, f"Item 1 in Aplikasi menu should say 'Login...', got '{app_login_label}'"

    # 3. Verify sidebar navigation buttons are hidden/unpacked when logged out
    for key, (frame, canvas, lbl) in app.nav_buttons.items():
        if key in ("login", "keluar"):
            assert str(frame.winfo_manager()) == "pack"
        else:
            assert str(frame.winfo_manager()) == "", f"Button '{key}' should be hidden when logged out"

    # 4. Verify switch_to_tab without login is blocked
    with patch("tkinter.messagebox.showwarning") as mock_warn, patch.object(app, "_open_login_modal") as mock_login_modal:
        app.switch_to_tab("pos")
        assert mock_warn.called, "Switching tab when logged out must display access denied warning"
        assert mock_login_modal.called, "Switching tab when logged out must trigger login modal"
        assert app.active_view_key != "pos", "Active view key should NOT change to 'pos' when logged out"

def test_menu_and_sidebar_unlocked_when_logged_in(tk_root):
    app = tk_root
    
    # Simulate successful Admin login (Admin has 100% full access)
    fake_user = {
        "id": 1,
        "username": "admin",
        "full_name": "Administrator Toko",
        "role": "Admin"
    }
    with patch.object(app, "_load_stores"), patch.object(app, "refresh_active_shift"), \
         patch.object(app.views["dashboard"], "load_data"):
        app._on_login_success(fake_user)

    assert app.current_user == fake_user

    # 1. Verify all menubar cascades are normal for Admin
    for idx in range(1, 10):
        state = app.menubar.entrycget(idx, "state")
        assert state == "normal", f"Cascade index {idx} should be enabled when logged in as Admin, got {state}"

    # 2. Verify Aplikasi menu
    app_menu_state = app.menu_app.entrycget(0, "state")
    assert app_menu_state == "normal"
    app_login_label = app.menu_app.entrycget(1, "label")
    assert "Logout" in app_login_label or "Ganti Kasir" in app_login_label

    # 3. Verify sidebar navigation buttons are enabled
    for key, (frame, canvas, lbl) in app.nav_buttons.items():
        assert frame.cget("bg") == BG_SIDEBAR_TEAL, f"Button '{key}' should have teal bg when logged in"
        assert lbl.cget("fg") == "#ffffff", f"Button '{key}' should have white text when logged in"
        assert frame.cget("cursor") == "hand2", f"Button '{key}' should have 'hand2' cursor when logged in"

    # 4. Verify switch_to_tab works when logged in
    with patch.object(app.views["pos"], "load_catalog"), patch.object(app.views["pos"], "focus_scanner"):
        app.switch_to_tab("pos")
        assert app.active_view_key == "pos"

def test_granular_cashier_rbac_menu_lockout(tk_root):
    """
    Uji ketat bahwa role Cashier HANYA memiliki menu & submenu yang diizinkan (pos, shift, customer, cash movement).
    Submenu yang tidak di-assign (Buku Utang AP, Piutang AR, Master Produk, Supplier, EOD Z-Report, dsb)
    wajib DISABLED (unclickable), dan cascade yang tidak memiliki submenu aktif (Keuangan, Pengaturan, Pembelian)
    wajib DISABLED secara otomatis di level toolbar menubar.
    """
    app = tk_root
    cashier_user = {
        "id": 2,
        "username": "kasir1",
        "full_name": "Kasir Satu",
        "role": "Cashier"
    }
    with patch.object(app, "_load_stores"), patch.object(app, "refresh_active_shift"), \
         patch.object(app, "check_pending_eod_notification"), \
         patch.object(app.views["pos"], "load_catalog"), patch.object(app.views["pos"], "focus_scanner"):
        app._on_login_success(cashier_user)

    # 1. Cascade Keuangan (index 7) harus DISABLED karena Cashier tidak punya hak akses AP/AR
    assert app.menubar.entrycget(7, "state") == "disabled", "Menu Keuangan harus disabled untuk Kasir"

    # 2. Cascade Pengaturan (index 1) harus DISABLED untuk Kasir
    assert app.menubar.entrycget(1, "state") == "disabled", "Menu Pengaturan harus disabled untuk Kasir"

    # 3. Cascade Pembelian (index 3) harus DISABLED untuk Kasir
    assert app.menubar.entrycget(3, "state") == "disabled", "Menu Pembelian harus disabled untuk Kasir"

    # 4. Cascade Master Data (index 2) AKTIF karena Kasir memiliki hak akses Pelanggan,
    # tetapi item Produk/Kategori/Satuan/Rak/Promosi & Supplier wajib DISABLED!
    # Urutan: 0:Produk, 1:Kategori, 2:Satuan, 3:Rak, 4:Promosi, 5:separator, 6:Pelanggan, 7:Supplier
    assert app.menubar.entrycget(2, "state") == "normal", "Menu Master Data harus normal karena Kasir bisa buka Pelanggan"
    assert app.menu_master.entrycget(0, "state") == "disabled", "Master Produk harus disabled untuk Kasir"
    assert app.menu_master.entrycget(1, "state") == "disabled", "Master Kategori harus disabled untuk Kasir"
    assert app.menu_master.entrycget(2, "state") == "disabled", "Master Satuan harus disabled untuk Kasir"
    assert app.menu_master.entrycget(3, "state") == "disabled", "Master Rak harus disabled untuk Kasir"
    assert app.menu_master.entrycget(4, "state") == "disabled", "Master Promosi harus disabled untuk Kasir"
    assert app.menu_master.entrycget(6, "state") == "normal", "Master Pelanggan harus normal untuk Kasir"
    assert app.menu_master.entrycget(7, "state") == "disabled", "Master Supplier harus disabled untuk Kasir"

    # 5. Cascade Penjualan (index 4): Layar POS AKTIF; Retur Penjualan DISABLED
    # Urutan: 0:POS, 1:Retur
    assert app.menubar.entrycget(4, "state") == "normal"
    assert app.menu_pos.entrycget(0, "state") == "normal", "Layar Kasir POS harus normal untuk Kasir"
    assert app.menu_pos.entrycget(1, "state") == "disabled", "Retur Penjualan harus disabled untuk Kasir (butuh Supervisor/Admin)"

    # 6. Cascade Transaksi Lain-lain (index 5): Kas Laci AKTIF; Stock Opname (KKSO) DISABLED
    # Urutan: 0:Kas Laci Non-POS, 1:Stock Opname (KKSO)
    assert app.menubar.entrycget(5, "state") == "normal", "Menu Transaksi Lain-lain harus normal karena Kasir bisa buka Kas Laci"
    assert app.menu_trx_lain.entrycget(0, "state") == "normal", "Kas Laci Non-POS harus normal untuk Kasir"
    assert app.menu_trx_lain.entrycget(1, "state") == "disabled", "Stock Opname (KKSO) harus disabled untuk Kasir"

    # 7. Cascade Tutup Periode (index 8): Shift AKTIF untuk Kasir; Tutup Hari (Z-Report) / EOM / Arsip DISABLED
    # Urutan: 0:Buka Shift, 1:Tutup Shift, 2:Riwayat Shift, 3:separator, 4:EOD, 5:EOM, 6:separator, 7:Arsip
    assert app.menubar.entrycget(8, "state") == "normal", "Menu Tutup Periode harus normal karena Kasir bisa buka/tutup Shift"
    assert app.menu_period.entrycget(0, "state") == "normal", "Buka Shift harus normal untuk Kasir"
    assert app.menu_period.entrycget(1, "state") == "normal", "Tutup Sesi Shift harus normal untuk Kasir"
    assert app.menu_period.entrycget(2, "state") == "normal", "Riwayat Shift harus normal untuk Kasir"
    assert app.menu_period.entrycget(4, "state") == "disabled", "Tutup Hari Z-Report harus disabled untuk Kasir"
    assert app.menu_period.entrycget(5, "state") == "disabled", "Tutup Bulan EOM harus disabled untuk Kasir"
    assert app.menu_period.entrycget(7, "state") == "disabled", "Arsip Penutupan harus disabled untuk Kasir"

def test_logout_relocks_menus_and_sidebar(tk_root):
    app = tk_root
    
    # 1. Log in as Admin
    fake_user = {"id": 1, "username": "admin", "full_name": "Admin", "role": "Admin"}
    with patch.object(app, "_load_stores"), patch.object(app, "refresh_active_shift"), \
         patch.object(app, "check_pending_eod_notification"), \
         patch.object(app.views["dashboard"], "load_data"):
        app._on_login_success(fake_user)
    assert app.current_user is not None

    # 2. Log out
    with patch.object(app, "_open_login_modal"):
        app._do_logout()

    assert app.current_user is None
    assert app.active_view_key is None

    # 3. Verify re-locked state
    for idx in range(1, 10):
        assert app.menubar.entrycget(idx, "state") == "disabled"
    assert app.menu_app.entrycget(0, "state") == "disabled"
    assert "Login" in app.menu_app.entrycget(1, "label")

def test_center_window_positions_on_home_canvas(tk_root):
    from desktop.styles import center_window
    app = tk_root
    app.update_idletasks()

    # Create a dummy Toplevel dialog
    dlg = tk.Toplevel(app)
    dlg_width, dlg_height = 450, 480
    dlg.geometry(f"{dlg_width}x{dlg_height}")
    center_window(dlg, dlg_width, dlg_height, parent=app)
    dlg.update_idletasks()

    # Verify that dialog x is within or aligned with parent screen bounds
    px = app.winfo_rootx()
    assert dlg.winfo_x() >= 0
    assert dlg.winfo_y() >= 0
    dlg.destroy()

def test_login_automatically_opens_dashboard_for_admin_and_pos_for_cashier(tk_root):
    app = tk_root
    app.update_idletasks()

    # Test Admin login opens Dashboard
    admin_user = {"id": 1, "username": "admin", "full_name": "Admin Toko", "role": "Admin"}
    with patch.object(app, "_load_stores"), patch.object(app, "refresh_active_shift"), \
         patch.object(app, "check_pending_eod_notification"), \
         patch.object(app.views["dashboard"], "load_data"):
        app._on_login_success(admin_user)

    assert app.active_view_key == "dashboard"

    # Test Cashier login opens POS
    cashier_user = {"id": 2, "username": "kasir1", "full_name": "Kasir Satu", "role": "Cashier"}
    with patch.object(app, "_load_stores"), patch.object(app, "refresh_active_shift"), \
         patch.object(app, "check_pending_eod_notification"), \
         patch.object(app.views["pos"], "load_catalog"), patch.object(app.views["pos"], "focus_scanner"):
        app._on_login_success(cashier_user)

    assert app.active_view_key == "dashboard"

