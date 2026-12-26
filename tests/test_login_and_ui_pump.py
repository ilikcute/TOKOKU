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


def test_login_dialog_ui_ux_rules_and_inline_validation(root_tk):
    if not root_tk:
        pytest.skip("No graphical display available")

    from desktop.api_client import APIError
    from desktop.styles import BG_MODAL_HEADER, scale_dpi

    def _collect(w, cls_type):
        out = [w] if isinstance(w, cls_type) else []
        for c in w.winfo_children():
            out.extend(_collect(c, cls_type))
        return out

    start_ui_pump(root_tk, interval_ms=10)
    dlg = LoginDialog(root_tk, on_success_callback=lambda _u: None)
    try:
        dlg.update()
        dlg.update_idletasks()

        # 1. Tanpa pita header biru & tanpa bingkai card
        frames = _collect(dlg, tk.Frame)
        assert not any(str(f.cget("bg")).lower() == BG_MODAL_HEADER.lower() for f in frames)
        assert not any(int(f.cget("highlightthickness") or 0) > 0 or int(f.cget("bd") or 0) > 0 for f in frames)

        # 2. Tanpa tanda * pada label & baris Server disembunyikan saat Online
        labels = _collect(dlg, tk.Label)
        assert not any("*" in str(l.cget("text")) for l in labels)
        assert not any("Server:" in str(l.cget("text")) and l.winfo_ismapped() for l in labels)

        # 3. Tinggi input tepat 48px (terverifikasi via winfo_height())
        expected_h = scale_dpi(48)
        for ent in (dlg.ent_username, dlg.ent_password):
            assert str(ent.cget("relief")) == "flat"
            assert int(ent.cget("bd")) == 0
            assert ent.winfo_height() == expected_h, f"Tinggi input {ent.winfo_height()} != {expected_h}"

        # 4. Tanpa tombol Batal, "Masuk [Enter]" selebar form & muat di dalam dialog
        assert not hasattr(dlg, "btn_cancel")
        assert dlg.btn_login.cget("text") == "Masuk [Enter]"
        assert dlg.btn_login.winfo_width() >= dlg.ent_username.winfo_width() - 4
        assert dlg.btn_login.winfo_rooty() + dlg.btn_login.winfo_height() <= dlg.winfo_rooty() + dlg.winfo_height() + 2

        # 5. "Lihat Kata Sandi" tidak tercentang saat dibuka
        assert dlg.var_show_pwd.get() is False
        assert not dlg.chk_pwd.instate(["selected"])
        assert not dlg.chk_pwd.instate(["alternate"])
        assert dlg.ent_password.cget("show") == "•"

        # 6. Validasi kosong -> error inline tanpa popup warning & tanpa call API
        with patch("desktop.views.login_dialog.api_client.login") as mock_login, \
             patch("desktop.views.login_dialog.messagebox.showwarning") as mock_warn:
            dlg._do_login()
            dlg.update_idletasks()
            mock_login.assert_not_called()
            mock_warn.assert_not_called()
            assert "wajib diisi" in dlg.lbl_error.cget("text").lower()

        # 7. Gagal autentikasi 401 -> pesan netral inline tanpa bocor detail mentah / popup error
        dlg.ent_username.insert(0, "admin")
        dlg.ent_password.insert(0, "salah")
        with patch("desktop.views.login_dialog.api_client.login", side_effect=APIError("DETAIL_RAHASIA_USER_TIDAK_ADA", status_code=401)), \
             patch("desktop.views.login_dialog.messagebox.showerror") as mock_err:
            dlg._do_login()
            deadline = time.time() + 2.0
            while time.time() < deadline and "salah" not in dlg.lbl_error.cget("text").lower():
                time.sleep(0.02)
                root_tk.update()
            mock_err.assert_not_called()
            err_txt = dlg.lbl_error.cget("text")
            assert "Username atau kata sandi salah" in err_txt
            assert "DETAIL_RAHASIA" not in err_txt

        # 8. Esc & tombol X jendela tetap terikat untuk menutup dialog
        assert bool(dlg.bind("<Escape>"))
        assert bool(dlg.protocol("WM_DELETE_WINDOW"))
        dlg._close_modal()
        root_tk.update()
        assert not dlg.winfo_exists()
    finally:
        if dlg.winfo_exists():
            dlg.destroy()
