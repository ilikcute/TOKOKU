import pytest
from unittest.mock import MagicMock, patch
from desktop.api_client import api_client
from desktop.main_window import MainWindow
from desktop.local_server import is_server_online, is_port_in_use


@pytest.fixture(autouse=True)
def restore_api_client_state():
    """Mencegah polusi konfigurasi global api_client ke test lain."""
    orig_cfg = api_client.configured_server_url
    orig_base = api_client.base_url
    orig_off = api_client.is_offline_mode
    yield
    api_client.configured_server_url = orig_cfg
    api_client.base_url = orig_base
    api_client.is_offline_mode = orig_off


def test_api_client_mode_switching():
    """Memastikan APIClient dapat beralih antara online server pusat dan offline lokal."""
    api_client.configured_server_url = "http://192.168.1.100:8000"
    api_client.base_url = "http://192.168.1.100:8000"
    api_client.is_offline_mode = False

    # Beralih ke offline mode
    api_client.switch_to_offline_mode("http://127.0.0.1:8000")
    assert api_client.is_offline_mode is True
    assert api_client.base_url == "http://127.0.0.1:8000"

    # Beralih kembali ke online mode
    api_client.switch_to_online_mode()
    assert api_client.is_offline_mode is False
    assert api_client.base_url == "http://192.168.1.100:8000"


def test_main_window_offline_badge_updates():
    """Memastikan MainWindow memperbarui teks badge dan event klik saat offline vs online."""
    mock_win = MagicMock(spec=MainWindow)
    mock_badge = MagicMock()
    mock_win.lbl_status_station = mock_badge

    # 1. Mode Online
    api_client.is_offline_mode = False
    MainWindow._update_offline_badge(mock_win)
    assert "(Online)" in mock_badge.configure.call_args[1]["text"]
    mock_badge.unbind.assert_called_with("<Button-1>")

    # 2. Mode Offline
    api_client.is_offline_mode = True
    MainWindow._update_offline_badge(mock_win)
    assert "[OFFLINE LOKAL" in mock_badge.configure.call_args[1]["text"]
    mock_badge.bind.assert_called_with("<Button-1>", pytest.approx(mock_badge.bind.call_args[0][1]))


def test_upload_offline_trxs_permission_allows_cashier_pos():
    """Memastikan endpoint /api/sync/upload-offline-trxs dapat diakses kasir dengan izin pos."""
    import inspect
    from app.routers import sync_router

    # Inspeksi parameter dependency require_permission pada api_trigger_upload_offline_trxs
    endpoint = sync_router.api_trigger_upload_offline_trxs
    sig = inspect.signature(endpoint)
    current_user_param = sig.parameters["current_user"]
    
    # Verifikasi dependency memuat 'pos' dan 'settings_db'
    dep = current_user_param.default
    # dependensi require_permission membungkus keys
    closure_vars = inspect.getclosurevars(dep.dependency)
    req_keys = closure_vars.nonlocals.get("req_keys", set())
    assert "pos" in req_keys
    assert "settings_db" in req_keys

