import time
import pytest
import tkinter as tk
from unittest.mock import MagicMock, patch

from desktop.api_client import _UI_QUEUE, _ACTIVE_PUMP_ROOTS, start_ui_pump, run_in_background
from desktop.views.login_dialog import LoginDialog


@pytest.fixture(scope="module")
def root_tk():
    try:
        r = tk.Tk()
        r.withdraw()
        yield r
        r.destroy()
    except Exception:
        yield None


def test_start_ui_pump_executes_callbacks(root_tk):
    if not root_tk:
        pytest.skip("No graphical display available")

    _ACTIVE_PUMP_ROOTS.clear()
    while not _UI_QUEUE.empty():
        try:
            _UI_QUEUE.get_nowait()
        except Exception:
            break

    start_ui_pump(root_tk, interval_ms=10)

    executed = []
    _UI_QUEUE.put((lambda: executed.append("ok"), ()))

    # Process events
    time.sleep(0.05)
    root_tk.update()

    assert len(executed) == 1
    assert executed[0] == "ok"


def test_login_dialog_success_flow(root_tk):
    if not root_tk:
        pytest.skip("No graphical display available")

    start_ui_pump(root_tk, interval_ms=10)

    login_success_data = []
    def on_success(user):
        login_success_data.append(user)

    dlg = LoginDialog(root_tk, on_success_callback=on_success)
    dlg.ent_username.insert(0, "admin")
    dlg.ent_password.insert(0, "admin123")

    fake_res = {
        "access_token": "fake-jwt-token",
        "user": {
            "id": 1,
            "username": "admin",
            "role": "Admin",
            "permissions": ["dashboard_analytics", "pos"]
        }
    }

    with patch("desktop.views.login_dialog.api_client.login", return_value=fake_res):
        dlg._do_login()

        # Wait for background thread and UI pump
        timeout = time.time() + 2.0
        while time.time() < timeout and not login_success_data:
            time.sleep(0.02)
            root_tk.update()

        assert len(login_success_data) == 1
        assert login_success_data[0]["username"] == "admin"
        assert not dlg.winfo_exists()


def test_port_conflict_detection_and_message_formatting():
    from desktop import local_server

    sample_netstat = (
        "  TCP    127.0.0.1:8000         0.0.0.0:0              LISTENING       17160\n"
        "  TCP    127.0.0.1:8000         127.0.0.1:51234        TIME_WAIT       0\n"
    )
    assert local_server._parse_netstat_listening_pid(sample_netstat, 8000) == 17160
    assert local_server._parse_netstat_listening_pid(sample_netstat, 8001) is None

    # Sanitasi argumen kredensial pada command line
    safe_cmd = local_server._sanitize_cmdline("php.exe -S 127.0.0.1:8000 --password=rahasia token=abc123 D:\\laragon\\www\\Monjarku\\server.php")
    assert "rahasia" not in safe_cmd
    assert "abc123" not in safe_cmd
    assert "Monjarku" in safe_cmd

    msg = local_server.format_port_conflict_message(
        8000,
        "http://localhost:8000",
        {
            "pid": 17160,
            "name": "php.exe",
            "path": r"D:\laragon\bin\php\php-8.5.0\php.exe",
            "cmdline": safe_cmd,
        },
    )
    assert "Port 8000 dipakai aplikasi lain!" in msg
    assert "php.exe (PID 17160)" in msg
    assert "Monjarku" in msg


def test_login_dialog_shows_clear_port_conflict_on_404(root_tk):
    if not root_tk:
        pytest.skip("No graphical display available")

    from desktop.api_client import APIError
    from desktop import local_server

    start_ui_pump(root_tk, interval_ms=10)
    dlg = LoginDialog(root_tk, on_success_callback=lambda _u: None)
    dlg.ent_username.insert(0, "ADMIN")
    dlg.ent_password.insert(0, "PASSWORD123")

    fake_conflict = {
        "port": 8000,
        "server_url": "http://localhost:8000",
        "owner": {"pid": 17160, "name": "php.exe", "path": r"D:\laragon\bin\php\php.exe", "cmdline": ""},
        "message": local_server.format_port_conflict_message(
            8000,
            "http://localhost:8000",
            {"pid": 17160, "name": "php.exe", "path": r"D:\laragon\bin\php\php.exe"},
        ),
    }

    shown = []
    try:
        with (
            patch("desktop.views.login_dialog.api_client.base_url", "http://localhost:8000"),
            patch("desktop.views.login_dialog.api_client.is_offline_mode", False),
            patch("desktop.views.login_dialog.api_client.login", side_effect=APIError("HTTP Error 404: Not Found", status_code=404)),
            patch("desktop.local_server.probe_local_port_status", return_value="foreign_http"),
            patch("desktop.local_server.record_port_conflict", return_value=fake_conflict),
            patch("desktop.views.login_dialog.messagebox.showerror", side_effect=lambda title, msg, **kw: shown.append((title, msg))),
        ):
            dlg._do_login()
            deadline = time.time() + 2.0
            while time.time() < deadline and not shown:
                time.sleep(0.02)
                root_tk.update()

        assert len(shown) == 1
        title, msg = shown[0]
        assert title == "Port Server Bentrok"
        assert "Port 8000 dipakai aplikasi lain!" in msg
        assert "php.exe (PID 17160)" in msg
    finally:
        if dlg.winfo_exists():
            dlg.destroy()
