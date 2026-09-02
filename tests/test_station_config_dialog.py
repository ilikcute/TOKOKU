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
