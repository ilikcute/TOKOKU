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
