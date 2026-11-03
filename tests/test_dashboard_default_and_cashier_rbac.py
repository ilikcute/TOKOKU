import pytest
from unittest.mock import MagicMock, patch
from app.permissions_registry import (
    DEFAULT_ROLE_PERMISSIONS,
    get_default_role_permissions,
    APP_MODULE_PERMISSIONS
)
from desktop.main_window import MainWindow
from desktop.navigation_registry import LazyViewRegistry


def test_cashier_has_dashboard_analytics_default_permission():
    """Memastikan permission 'dashboard_analytics' aktif secara default untuk role Cashier."""
    # 1. Dari APP_MODULE_PERMISSIONS
    dash_perm = next((p for p in APP_MODULE_PERMISSIONS if p["key"] == "dashboard_analytics"), None)
    assert dash_perm is not None
    assert "Cashier" in dash_perm.get("default_roles", [])

    # 2. Dari get_default_role_permissions
    cashier_perms = get_default_role_permissions("Cashier")
    assert "dashboard_analytics" in cashier_perms

    # 3. Dari DEFAULT_ROLE_PERMISSIONS
    assert "dashboard_analytics" in DEFAULT_ROLE_PERMISSIONS["Cashier"]


def test_login_success_defaults_to_dashboard():
    """Memastikan kasir atau user yang login diarahkan ke dashboard sebagai halaman default, bukan POS."""
    mock_win = MagicMock(spec=MainWindow)
    mock_win.views = {}
    mock_win.has_permission = lambda keys: True

    cashier_user = {
        "id": 2,
        "username": "kasir1",
        "role": "Cashier",
        "permissions": ["pos", "dashboard_analytics"]
    }

    MainWindow._on_login_success(mock_win, cashier_user)

    mock_win.switch_to_tab.assert_called_with("dashboard")


def test_refresh_active_shift_does_not_eagerly_instantiate_pos():
    """Memastikan refresh_active_shift tidak memicu LazyViewRegistry menginstansiasi POSView saat login."""
    mock_win = MagicMock(spec=MainWindow)
    mock_registry = MagicMock(spec=LazyViewRegistry)
    mock_registry.is_instantiated.return_value = False
    mock_win.views = mock_registry
    mock_win.winfo_exists.return_value = True
    mock_win.active_view_key = "dashboard"
    mock_win.lbl_shift_badge = MagicMock()
    mock_win._update_statusbar_user = MagicMock()

    # Panggil refresh_active_shift dengan mock run_in_background
    with patch("desktop.main_window.run_in_background") as mock_bg:
        with patch("desktop.main_window.client_config", {"station_id": "POS-01", "store_id": 1}):
            MainWindow.refresh_active_shift(mock_win)
            assert mock_bg.called
            on_done = mock_bg.call_args[1]["on_done"]
            on_done({"has_active_shift": True, "shift": {"shift_number": "SH-01", "register_no": "POS-01"}})

    # Verifikasi bahwa is_instantiated('pos') dicek dan mock_registry['pos'] TIDAK pernah diakses (__getitem__)
    mock_registry.is_instantiated.assert_any_call("pos")
    mock_registry.__getitem__.assert_not_called()


def test_close_active_view_and_pos_route_to_dashboard():
    """Memastikan penutupan view dan layar POS mengarahkan kembali ke dashboard."""
    mock_win = MagicMock(spec=MainWindow)
    mock_win.current_user = {"id": 2, "role": "Cashier"}
    mock_win.active_view_key = "report_sales"
    mock_win.has_permission = lambda keys: "dashboard_analytics" in keys or "pos" in keys

    MainWindow.close_active_view(mock_win)
    mock_win.switch_to_tab.assert_called_with("dashboard")

    mock_win.switch_to_tab.reset_mock()
    mock_win.is_kiosk_mode = False
    MainWindow.close_pos_view(mock_win)
    mock_win.switch_to_tab.assert_called_with("dashboard")


def test_pos_view_promo_polling_only_when_pos_active():
    """Memastikan _start_promo_polling tidak menembak API promosi jika POSView di background."""
    from desktop.views.pos_view import POSView

    pos = POSView.__new__(POSView)
    mock_app = MagicMock()
    mock_app.current_user = {"id": 1, "username": "admin"}
    mock_app.active_view_key = "dashboard"  # Tab aktif adalah dashboard, bukan pos!
    pos.main_app = mock_app
    pos.load_active_promotions = MagicMock()
    pos.after = MagicMock(return_value="timer-123")

    with patch("desktop.views.pos_view.api_client") as mock_api:
        mock_api.token = "valid-token"
        mock_api.is_maintenance_busy = False
        with patch("desktop.views.pos_view.is_widget_alive", return_value=True):
            POSView._start_promo_polling(pos)

    # Verifikasi bahwa load_active_promotions TIDAK dipanggil karena active_view_key != 'pos'
    pos.load_active_promotions.assert_not_called()
    assert pos._promo_poll_timer == "timer-123"


def test_lazy_view_registry_get_does_not_instantiate():
    """Memastikan LazyViewRegistry.get() tidak memicu instansiasi on-demand."""
    from desktop.navigation_registry import LazyViewRegistry
    mock_stack = MagicMock()
    mock_win = MagicMock()
    registry = LazyViewRegistry(mock_stack, mock_win)

    assert registry.is_instantiated("pos") is False
    val = registry.get("pos")
    assert val is None
    assert registry.is_instantiated("pos") is False
    assert "pos" not in registry._instances

