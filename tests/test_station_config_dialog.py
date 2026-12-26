import copy
import pathlib
import re
import tkinter as tk
from tkinter import ttk
from unittest.mock import patch

import pytest

from desktop import styles
from desktop.api_client import APIClient
from desktop.views.button_helper import UIButton
from desktop.views.station_config_dialog import StationConfigDialog


@pytest.fixture(scope="module")
def root_tk():
    try:
        r = tk.Tk()
        r.withdraw()
        yield r
        r.destroy()
    except tk.TclError as e:
        pytest.skip(f"Tkinter display not available: {e}")


def test_station_config_api_client_methods():
    client = APIClient(base_url="http://localhost:8000")
    assert hasattr(client, "get_terminals")
    assert hasattr(client, "get_terminal")
    assert hasattr(client, "create_terminal")
    assert hasattr(client, "update_terminal")
    assert hasattr(client, "delete_terminal")


def test_station_config_dialog_save_and_update(root_tk):
    mock_terminals = [
        {
            "id": 1,
            "code": "POS-01",
            "name": "Kasir Station 1",
            "store_id": 1,
            "store_name": "SURYA MAJU (TOSERBA)",
            "type": "KASIR_STANDALONE",
            "printer_name": "EPSON TM-T82 ReceiptSA4",
            "scanner_port": "USB HID",
            "is_active": True,
            "notes": "Test station",
        }
    ]
    mock_stores = [
        {"id": 1, "code": "T001", "name": "SURYA MAJU (TOSERBA)"}
    ]

    with patch("desktop.views.station_config_dialog.api_client") as mock_api, \
         patch("desktop.views.station_config_dialog.run_in_background", side_effect=lambda fn, **kwargs: fn()), \
         patch("tkinter.messagebox.showinfo"), \
         patch("tkinter.messagebox.showwarning"), \
         patch("tkinter.messagebox.showerror"):

        mock_api.get_stores.return_value = mock_stores
        mock_api.get_terminals.return_value = mock_terminals
        mock_api.update_terminal.return_value = mock_terminals[0]
        mock_api.create_terminal.return_value = mock_terminals[0]

        dlg = StationConfigDialog(root_tk)
        dlg.stores_list = mock_stores
        dlg.cb_store["values"] = [f"{s['id']} - {s['name']} ({s['code']})" for s in mock_stores]
        dlg.terminals_list = mock_terminals

        # Select terminal and test update
        dlg._fill_form(mock_terminals[0])
        dlg._do_save_station()
        assert mock_api.update_terminal.called

        # Reset to new and test create
        dlg._reset_to_new_station()
        dlg._do_save_station()
        assert mock_api.create_terminal.called

        dlg.destroy()


def test_station_config_hardware_fingerprint_isolation(root_tk):
    """
    Test bahwa dua mesin dengan MAC address berbeda (seperti LIKIN vs G020-EDP-MGR):
    - Mesin 1 mencocokkan terminal POS-01 miliknya
    - Mesin 2 tidak menimpa terminal POS-01, melainkan inisialisasi sebagai Station Baru (POS-02)
    """
    mock_terminals = [
        {
            "id": 1,
            "code": "POS-01",
            "name": "Kasir Station 1",
            "store_id": 1,
            "mac_address": "B4:0E:DE:54:33:1D",
            "hostname": "LIKIN",
            "is_active": True,
        }
    ]
    mock_stores = [{"id": 1, "code": "T001", "name": "SURYA MAJU (TOSERBA)"}]

    def mock_run_bg(fn, on_done=None, on_error=None, **kwargs):
        try:
            res = fn()
            if on_done:
                on_done(res)
            return res
        except Exception as e:
            if on_error:
                on_error(e)

    with patch("desktop.views.station_config_dialog.api_client") as mock_api, \
         patch("desktop.views.station_config_dialog.run_in_background", side_effect=mock_run_bg), \
         patch("desktop.views.station_config_dialog.get_hardware_info") as mock_hw, \
         patch("tkinter.messagebox.showinfo"), \
         patch("tkinter.messagebox.showwarning"), \
         patch("tkinter.messagebox.showerror"):

        mock_api.get_stores.return_value = mock_stores
        mock_api.get_terminals.return_value = mock_terminals

        mock_hw.return_value = {
            "hostname": "LIKIN",
            "mac_address": "B4:0E:DE:54:33:1D",
            "ip_address": "192.168.25.182",
            "os_info": "Windows 11",
            "printers": [],
            "default_printer": "EPSON TM-T82 ReceiptSA4",
            "scanner_ports": [],
        }
        dlg1 = StationConfigDialog(root_tk)
        assert dlg1.selected_terminal is not None
        assert dlg1.selected_terminal["code"] == "POS-01"
        dlg1.destroy()

        mock_hw.return_value = {
            "hostname": "G020-EDP-MGR",
            "mac_address": "C8:6E:08:5B:52:38",
            "ip_address": "192.168.25.124",
            "os_info": "Windows 11",
            "printers": [],
            "default_printer": "Microsoft Print to PDF",
            "scanner_ports": [],
        }
        dlg2 = StationConfigDialog(root_tk)
        assert dlg2.selected_terminal is None
        assert dlg2.ent_code.get() == "POS-02"
        assert "Station 2" in dlg2.ent_name.get()
        dlg2.destroy()


def test_station_config_dialog_no_hardcoded_hex_or_font_sizes():
    src = pathlib.Path("desktop/views/station_config_dialog.py").read_text(encoding="utf-8")
    assert not re.search(r'["\']#[0-9a-fA-F]{3,8}["\']', src)
    assert not re.search(r"\(\s*FONT_[A-Z_]+(?:\s*,\s*\d+)", src)
    assert "tk.LabelFrame" not in src and "ttk.LabelFrame" not in src
    assert 'relief="solid"' not in src
    assert "COLOR_GREEN" not in src and "COLOR_BLUE" not in src


def test_station_config_dialog_open_and_save_without_changes_preserves_data(root_tk):
    from desktop.config import client_config

    orig_cfg = copy.deepcopy(client_config)
    hw = {
        "hostname": "POS-PC-01",
        "mac_address": "AA:BB:CC:DD:EE:FF",
        "ip_address": "192.168.1.10",
        "os_info": "Windows 11 (AMD64)",
        "printers": ["EPSON TM-T82 Receipt"],
        "default_printer": "EPSON TM-T82 Receipt",
        "scanner_ports": ["USB HID (Keyboard Wedge - Plug & Play Automatis)"],
    }
    term = {
        "id": 7,
        "code": "POS-01",
        "name": "Kasir Utama",
        "store_id": 1,
        "store_name": "TOKO UTAMA",
        "type": "KASIR_STANDALONE",
        "hostname": "POS-PC-01",
        "mac_address": "AA:BB:CC:DD:EE:FF",
        "ip_address": "192.168.1.10",
        "os_info": "Windows 11 (AMD64)",
        "printer_name": "EPSON TM-T82 Receipt",
        "scanner_port": "USB HID (Keyboard Wedge - Plug & Play Automatis)",
        "is_active": True,
        "notes": "Catatan awal",
    }
    stores = [{"id": 1, "code": "T001", "name": "TOKO UTAMA"}]

    def _sync_bg(fn, on_done=None, on_error=None, **kwargs):
        try:
            res = fn()
            if on_done:
                on_done(res)
            return res
        except Exception as e:
            if on_error:
                on_error(e)

    captured_local = {}
    try:
        client_config["station_id"] = "POS-01"
        client_config["store_id"] = 1
        with patch("desktop.views.station_config_dialog.api_client") as mock_api, \
             patch("desktop.views.station_config_dialog.run_in_background", side_effect=_sync_bg), \
             patch("desktop.views.station_config_dialog.get_hardware_info", return_value=hw), \
             patch("desktop.views.station_config_dialog.save_client_config", side_effect=lambda cfg: (captured_local.update(copy.deepcopy(cfg)), True)[1]), \
             patch("tkinter.messagebox.showinfo"):
            mock_api.get_stores.return_value = stores
            mock_api.get_terminals.return_value = [term]
            mock_api.update_terminal.return_value = term

            dlg = StationConfigDialog(root_tk)
            dlg.update_idletasks()
            dlg._do_save_station()

            tid, payload = mock_api.update_terminal.call_args[0]
            assert tid == 7
            for k in (
                "code", "name", "store_id", "type", "hostname", "mac_address",
                "ip_address", "os_info", "printer_name", "scanner_port", "is_active", "notes",
            ):
                assert payload[k] == term[k], f"Field {k} berubah: {payload[k]} vs {term[k]}"

            captured_local.clear()
            dlg._apply_local_station()
            assert captured_local["station_id"] == "POS-01"
            assert captured_local["station_name"] == "Kasir Utama"
            assert captured_local["store_id"] == 1
            assert captured_local["printer_name"] == "EPSON TM-T82 Receipt"
            dlg.destroy()
    finally:
        client_config.clear()
        client_config.update(orig_cfg)


@pytest.mark.parametrize(
    "screen_w,screen_h,dpi_scale",
    [
        (1366, 768, 1.0),
        (1366, 768, 1.25),
        (1920, 1080, 1.0),
        (1920, 1080, 1.25),
    ],
)
def test_station_config_dialog_ui_ux_matrix_1366_1920_dpi_100_125(root_tk, monkeypatch, screen_w, screen_h, dpi_scale):
    def _walk(w):
        yield w
        for c in w.winfo_children():
            yield from _walk(c)

    orig_scaling = root_tk.tk.call("tk", "scaling")
    monkeypatch.setattr(styles, "DPI_SCALE", dpi_scale)
    root_tk.tk.call("tk", "scaling", 96.0 * dpi_scale / 72.0)

    long_os = "Windows 11 Enterprise Build 26100 (AMD64)"
    hw = {
        "hostname": "POS-TEST-01",
        "mac_address": "AA:BB:CC:DD:EE:11",
        "ip_address": "192.168.1.25",
        "os_info": long_os,
        "printers": ["EPSON TM-T82 Receipt"],
        "default_printer": "EPSON TM-T82 Receipt",
        "scanner_ports": ["USB HID (Keyboard Wedge - Plug & Play Automatis)"],
    }

    callback_errors = []
    orig_hook = root_tk.report_callback_exception
    root_tk.report_callback_exception = lambda exc, val, tb: callback_errors.append((exc, val))
    try:
        with patch("desktop.views.station_config_dialog._get_monitor_for_window", return_value=(0, 0, screen_w, screen_h)), \
             patch.object(styles, "_get_monitor_for_window", return_value=(0, 0, screen_w, screen_h)), \
             patch.object(tk.Misc, "winfo_screenwidth", return_value=screen_w), \
             patch.object(tk.Misc, "winfo_screenheight", return_value=screen_h), \
             patch("desktop.views.station_config_dialog.get_hardware_info", return_value=hw), \
             patch("desktop.views.station_config_dialog.run_in_background"):
            dlg = StationConfigDialog(root_tk)
            dlg.update()
            dlg.update_idletasks()

            assert dlg.header_frame is None
            assert not hasattr(dlg, "lbl_modal_subtitle")
            assert not any(isinstance(w, tk.LabelFrame) for w in _walk(dlg))
            assert dlg.lbl_hw_os.cget("text") == long_os

            # Hanya 1 primary (Simpan); Hapus danger; sisanya secondary bertepi #6B7280
            primary_btns = []
            for w in _walk(dlg):
                if isinstance(w, UIButton):
                    if w.variant_name == "primary":
                        primary_btns.append(w)
                    elif w.variant_name == "danger":
                        assert w is dlg.btn_del_st
                    else:
                        if w.cget("text") in ("«", "◀", "▶", "»"):
                            assert w.variant_name in ("secondary", "outline")
                            continue
                        assert w.variant_name == "secondary"
                        assert w._border_frame.cget("bg").lower() == styles.BORDER_CONTROL.lower()
            assert len(primary_btns) == 1
            assert primary_btns[0] is dlg.btn_save

            # Urutan footer & terlihat dalam batas dialog <= 90% layar
            assert dlg.btn_set_active.winfo_ismapped()
            assert dlg.btn_cancel.winfo_ismapped()
            assert dlg.btn_save.winfo_ismapped()
            assert dlg.btn_set_active.winfo_rootx() < dlg.btn_cancel.winfo_rootx() < dlg.btn_save.winfo_rootx()
            assert dlg.winfo_height() <= int(screen_h * 0.90)
            assert dlg.winfo_width() <= screen_w - styles.scale_dpi(40)

            # Panel kiri & kanan mengisi tinggi area konten
            card_h = dlg.card_container.winfo_height()
            assert dlg._left_scroll.outer_frame.winfo_height() >= int(card_h * 0.85)
            assert dlg._right_panel.winfo_height() >= int(card_h * 0.85)

            # Input font -14px, padding 12px, tepi #6B7280, combobox readonly tanpa sorotan, latar checkbox seragam
            expected_px = -styles.scale_dpi(14)
            min_pad = styles.scale_dpi(12)
            for ent in (dlg.ent_code, dlg.ent_name, dlg.ent_notes):
                assert str(expected_px) in str(ent.cget("font"))
                assert (ent.winfo_rootx() - ent._border_wrap.winfo_rootx()) >= min_pad
                assert str(ent._border_wrap.cget("highlightbackground")).lower() == styles.BORDER_CONTROL.lower()
            for cb in (dlg.cb_store, dlg.cb_type, dlg.cb_status):
                assert str(cb.cget("state")) == "readonly"
                assert cb.selection_present() is False
            chk_bg = ttk.Style(dlg).lookup("StationConfig.TCheckbutton", "background")
            assert chk_bg.lower() == styles.BG_MODAL_CANVAS.lower()

            # Tutup dialog tanpa error/rekursi dan root tetap hidup
            dlg.btn_cancel.invoke()
            root_tk.update()
            assert dlg.winfo_exists() == 0
            assert root_tk.winfo_exists() == 1
            assert callback_errors == []
    finally:
        root_tk.report_callback_exception = orig_hook
        root_tk.tk.call("tk", "scaling", orig_scaling)
