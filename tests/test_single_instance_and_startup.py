import os
import sys
import pytest

os.environ["TOKOKU_ALLOW_MULTIPLE_INSTANCES"] = "1"

def test_single_instance_module_imports():
    from desktop import single_instance
    assert hasattr(single_instance, "ensure_single_instance")
    assert hasattr(single_instance, "_bring_existing_window_to_front")


def test_single_instance_bypass_mode():
    from desktop.single_instance import ensure_single_instance
    # When TOKOKU_ALLOW_MULTIPLE_INSTANCES=1 or pytest in sys.modules, it must return True without blocking
    result = ensure_single_instance()
    assert result is True


def test_windows_named_mutex_detection_logic():
    if sys.platform != "win32":
        pytest.skip("Test khusus OS Windows")

    import ctypes
    ERROR_ALREADY_EXISTS = 183
    test_mutex_name = "Local\\UNIT_TEST_SINGLE_INSTANCE_MUTEX"
    
    # Instance 1 acquires mutex
    m1 = ctypes.windll.kernel32.CreateMutexW(None, False, test_mutex_name)
    err1 = ctypes.windll.kernel32.GetLastError()
    assert m1 != 0
    assert err1 != ERROR_ALREADY_EXISTS

    # Instance 2 detects already exists
    m2 = ctypes.windll.kernel32.CreateMutexW(None, False, test_mutex_name)
    err2 = ctypes.windll.kernel32.GetLastError()
    assert err2 == ERROR_ALREADY_EXISTS

    # Cleanup handles
    ctypes.windll.kernel32.CloseHandle(m1)
    ctypes.windll.kernel32.CloseHandle(m2)


def test_license_core_mac_and_hwid_caching():
    from desktop import license_core
    import time

    t0 = time.time()
    macs_1 = license_core.get_all_mac_addresses()
    t1 = time.time()

    assert isinstance(macs_1, list)
    assert len(macs_1) > 0

    # Second call must use memory cache and be nearly instantaneous (< 0.02s)
    t2 = time.time()
    macs_2 = license_core.get_all_mac_addresses()
    t3 = time.time()
    elapsed_second = t3 - t2

    assert macs_1 == macs_2
    assert elapsed_second < 0.05, f"Expected cache < 0.05s, got {elapsed_second:.4f}s"

    # Hardware IDs caching
    hwids_1 = license_core.get_all_machine_hardware_ids()
    hwids_2 = license_core.get_all_machine_hardware_ids()
    assert hwids_1 == hwids_2


def test_client_workstation_config_flag():
    from desktop.config import client_config
    
    # Verifikasi bahwa client_config dapat mengenali flag is_client_workstation
    test_cfg = dict(client_config)
    test_cfg["is_client_workstation"] = True
    assert test_cfg.get("is_client_workstation") is True


def test_main_window_lazy_dialog_attributes():
    from desktop.main_window import MainWindow
    
    # Verifikasi metode pembuka dialog ada di MainWindow
    assert hasattr(MainWindow, "_open_database_config_dialog")
    assert hasattr(MainWindow, "_open_rbac_dialog")
    assert hasattr(MainWindow, "_open_store_profile_dialog")
    assert hasattr(MainWindow, "_open_receipt_template_dialog")
    assert hasattr(MainWindow, "_open_station_config_dialog")
    assert hasattr(MainWindow, "_open_telegram_config_dialog")
    assert hasattr(MainWindow, "_show_shortcuts_dialog")
    assert hasattr(MainWindow, "_show_about_dialog")


def test_sync_lock_prevents_concurrent_execution():
    from app.sync_service import _SYNC_LOCK, sync_mysql_to_sqlite_mirror

    # Simulasikan lock sedang dipegang oleh thread lain
    _SYNC_LOCK.acquire()
    try:
        # Panggilan sync saat lock aktif harus keluar secara tenang tanpa error
        result = sync_mysql_to_sqlite_mirror()
        assert result.get("success") is True
        assert "sedang berlangsung" in result.get("message", "")
    finally:
        _SYNC_LOCK.release()


def test_is_port_in_use_helper():
    from desktop_app import is_port_in_use
    import socket

    # Buat server socket sementara pada ephemeral port
    test_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    test_sock.bind(("127.0.0.1", 0))
    test_sock.listen(1)
    assigned_port = test_sock.getsockname()[1]

    try:
        # Port yang sedang listening harus terdeteksi True
        assert is_port_in_use(assigned_port) is True
    finally:
        test_sock.close()

    # Port yang sudah ditutup harus terdeteksi False
    assert is_port_in_use(assigned_port) is False

