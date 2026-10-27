import pytest
import tkinter as tk
from unittest.mock import MagicMock, patch

from desktop.views.station_config_dialog import StationConfigDialog
from desktop.api_client import APIClient

def test_station_config_api_client_methods():
    client = APIClient(base_url="http://localhost:8000")
    assert hasattr(client, "get_terminals")
    assert hasattr(client, "get_terminal")
    assert hasattr(client, "create_terminal")
    assert hasattr(client, "update_terminal")
    assert hasattr(client, "delete_terminal")

def test_station_config_dialog_save_and_update():
    try:
        root_tk = tk.Tk()
        root_tk.withdraw()
    except tk.TclError as e:
        pytest.skip(f"Tkinter display not available: {e}")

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
            "notes": "Test station"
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
    root_tk.destroy()


def test_station_config_hardware_fingerprint_isolation():
    """
    Test bahwa dua mesin dengan MAC address berbeda (seperti LIKIN vs G020-EDP-MGR):
    - Mesin 1 mencocokkan terminal POS-01 miliknya
    - Mesin 2 tidak menimpa terminal POS-01, melainkan inisialisasi sebagai Station Baru (POS-02)
    """
    try:
        root_tk = tk.Tk()
        root_tk.withdraw()
    except tk.TclError as e:
        pytest.skip(f"Tkinter display not available: {e}")

    mock_terminals = [
        {
            "id": 1,
            "code": "POS-01",
            "name": "Kasir Station 1",
            "store_id": 1,
            "mac_address": "B4:0E:DE:54:33:1D",
            "hostname": "LIKIN",
            "is_active": True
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

        # Skenario A: Mesin 1 (LIKIN, MAC: B4:0E:DE:54:33:1D)
        mock_hw.return_value = {
            "hostname": "LIKIN",
            "mac_address": "B4:0E:DE:54:33:1D",
            "ip_address": "192.168.25.182",
            "os_info": "Windows 11",
            "printers": [],
            "default_printer": "EPSON TM-T82 ReceiptSA4",
            "scanner_ports": []
        }
        dlg1 = StationConfigDialog(root_tk)
        # Mesin 1 harus mengenali POS-01 sebagai miliknya
        assert dlg1.selected_terminal is not None
        assert dlg1.selected_terminal["code"] == "POS-01"
        dlg1.destroy()

        # Skenario B: Mesin 2 (G020-EDP-MGR, MAC: C8:6E:08:5B:52:38)
        mock_hw.return_value = {
            "hostname": "G020-EDP-MGR",
            "mac_address": "C8:6E:08:5B:52:38",
            "ip_address": "192.168.25.124",
            "os_info": "Windows 11",
            "printers": [],
            "default_printer": "Microsoft Print to PDF",
            "scanner_ports": []
        }
        dlg2 = StationConfigDialog(root_tk)
        # Mesin 2 TIDAK boleh menimpa POS-01 milik Mesin 1!
        # Harus inisialisasi sebagai station baru (selected_terminal is None) dengan kode POS-02
        assert dlg2.selected_terminal is None
        assert dlg2.ent_code.get() == "POS-02"
        assert "Station 2" in dlg2.ent_name.get()
        dlg2.destroy()

    root_tk.destroy()

