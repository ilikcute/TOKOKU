import pytest
import tkinter as tk
from unittest.mock import patch, MagicMock

from desktop.main_window import MainWindow, BG_SIDEBAR_TEAL

@pytest.fixture(scope="module")
def tk_root():
    root = MainWindow()
    root.withdraw()
    yield root
    try:
        root.destroy()
    except Exception:
        pass

def test_menu_and_sidebar_locked_when_logged_out(tk_root):
    app = tk_root
    app.current_user = None
    app._update_auth_ui_state()

    # 1. Verify menubar cascades are disabled
    # Cascades: 1: Pengaturan, 2: Operasional, 3: Master Data, 4: Pembelian, 5: Penjualan, 6: Tutup Periode, 7: Transaksi Lain-lain, 8: Laporan-laporan
    for idx in [1, 2, 3, 4, 5, 6, 7, 8]:
        state = app.menubar.entrycget(idx, "state")
        assert state == "disabled", f"Cascade index {idx} should be disabled when logged out, got {state}"

    # 2. Verify Aplikasi menu
    app_menu_state = app.menu_app.entrycget(0, "state")
    assert app_menu_state == "disabled", "Dashboard command in Aplikasi menu should be disabled when logged out"
    app_login_label = app.menu_app.entrycget(1, "label")
    assert "Login" in app_login_label, f"Item 1 in Aplikasi menu should say 'Login...', got '{app_login_label}'"

    # 3. Verify sidebar navigation buttons are locked/dimmed
    for key, (frame, canvas, lbl) in app.nav_buttons.items():
        if key in ("login", "keluar"):
            assert frame.cget("bg") == BG_SIDEBAR_TEAL
        else:
            assert frame.cget("bg") == "#004040", f"Button '{key}' should have dimmed bg #004040 when logged out"
            assert lbl.cget("fg") == "#4d8080", f"Button '{key}' should have muted text color #4d8080 when logged out"
            assert frame.cget("cursor") == "arrow", f"Button '{key}' should have 'arrow' cursor when logged out"

    # 4. Verify switch_to_tab without login is blocked
    with patch("tkinter.messagebox.showwarning") as mock_warn, patch.object(app, "_open_login_modal") as mock_login_modal:
        app.switch_to_tab("pos")
        assert mock_warn.called, "Switching tab when logged out must display access denied warning"
        assert mock_login_modal.called, "Switching tab when logged out must trigger login modal"
        assert app.active_view_key != "pos", "Active view key should NOT change to 'pos' when logged out"

def test_menu_and_sidebar_unlocked_when_logged_in(tk_root):
    app = tk_root
    
    # Simulate successful login
    fake_user = {
        "id": 1,
        "username": "admin",
        "full_name": "Administrator Toko",
        "role": "Admin"
    }
    with patch.object(app, "_load_stores"), patch.object(app, "refresh_active_shift"):
        app._on_login_success(fake_user)

    assert app.current_user == fake_user

    # 1. Verify menubar cascades are normal
    for idx in [1, 2, 3, 4, 5, 6, 7, 8]:
        state = app.menubar.entrycget(idx, "state")
        assert state == "normal", f"Cascade index {idx} should be enabled when logged in, got {state}"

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

def test_logout_relocks_menus_and_sidebar(tk_root):
    app = tk_root
    
    # 1. Log in
    fake_user = {"id": 1, "username": "admin", "full_name": "Admin", "role": "Admin"}
    with patch.object(app, "_load_stores"), patch.object(app, "refresh_active_shift"):
        app._on_login_success(fake_user)
    assert app.current_user is not None

    # 2. Log out
    with patch.object(app, "_open_login_modal"):
        app._do_logout()

    assert app.current_user is None
    assert app.active_view_key is None

    # 3. Verify re-locked state
    for idx in [1, 2, 3, 4, 5, 6, 7, 8]:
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


def test_login_automatically_opens_pos_kiosk_fullscreen(tk_root):
    app = tk_root
    app.update_idletasks()

    fake_user = {
        "id": 1,
        "username": "kasir1",
        "full_name": "Kasir Satu",
        "role": "Cashier"
    }

    with patch.object(app, "_load_stores"), patch.object(app, "refresh_active_shift"), \
         patch.object(app.views["pos"], "load_catalog"), patch.object(app.views["pos"], "focus_scanner"):
        app._on_login_success(fake_user)

    # 1. Menu Penjualan (POS) must be active immediately after login
    assert app.active_view_key == "pos"

    # 2. Sidebar must be automatically collapsed for maximum cashier width
    assert getattr(app, "is_sidebar_collapsed", False) is True

    # 3. Kiosk Fullscreen mode must be active
    assert bool(app.attributes("-fullscreen")) is True

    # 4. In POS mode, back button should be hidden because POS is the primary home screen
    assert str(app.btn_back_home.winfo_manager()) == ""

    # 5. Toggle Kiosk Fullscreen
    app.toggle_kiosk_fullscreen()
    assert bool(app.attributes("-fullscreen")) is False

    app.toggle_kiosk_fullscreen()
    assert bool(app.attributes("-fullscreen")) is True

    # 6. Closing another view (e.g. Master Products) returns directly to POS
    with patch.object(app.views["master_products"], "load_data"), \
         patch.object(app.views["pos"], "load_catalog"), patch.object(app.views["pos"], "focus_scanner"):
        app.switch_to_tab("master_products")
        assert app.active_view_key == "master_products"
        app.close_active_view()
        assert app.active_view_key == "pos"

