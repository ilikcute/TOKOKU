import pytest
import tkinter as tk
from unittest.mock import patch, MagicMock

from desktop.views.store_profile_dialog import StoreProfileDialog
from desktop.config import client_config

@pytest.fixture(scope="module")
def tk_root():
    try:
        root = tk.Tk()
        root.withdraw()
    except tk.TclError as e:
        pytest.skip(f"Tkinter display not available: {e}")
    yield root
    try:
        root.destroy()
    except Exception:
        pass

def test_store_profile_dialog_access_control(tk_root):
    # Kasir / Staff should be blocked
    cashier_user = {"id": 2, "username": "kasir", "role": "Cashier"}
    with patch("tkinter.messagebox.showwarning") as mock_warn:
        dlg = StoreProfileDialog(tk_root, current_user=cashier_user)
        assert mock_warn.called
        assert not hasattr(dlg, "ent_name")

def test_store_profile_dialog_no_redundant_footer(tk_root):
    admin_user = {"id": 1, "username": "admin", "role": "Admin"}
    with patch("desktop.views.store_profile_dialog.api_client.get_stores", return_value=[]):
        dlg = StoreProfileDialog(tk_root, current_user=admin_user)
        tk_root.update_idletasks()

        # Check essential fields exist
        assert hasattr(dlg, "ent_code")
        assert hasattr(dlg, "ent_name")
        assert hasattr(dlg, "cb_type")
        assert hasattr(dlg, "ent_address")
        assert hasattr(dlg, "ent_phone")
        assert hasattr(dlg, "cb_status")

        # Verify redundant footer field is removed
        assert not hasattr(dlg, "ent_footer"), "ent_footer must not exist in StoreProfileDialog"

        # Check save operation
        dlg.ent_code.delete(0, "end")
        dlg.ent_code.insert(0, "TKO-01")
        dlg.ent_name.delete(0, "end")
        dlg.ent_name.insert(0, "EMS SOFT TEST")
        dlg.ent_address.delete(0, "end")
        dlg.ent_address.insert(0, "Jl. Test No. 1")
        dlg.ent_phone.delete(0, "end")
        dlg.ent_phone.insert(0, "08123456789")

        with patch("desktop.views.store_profile_dialog.api_client.create_store") as mock_create, \
             patch("tkinter.messagebox.showinfo"):
            mock_create.return_value = {"id": 1, "name": "EMS SOFT TEST"}
            dlg._do_save()
            assert mock_create.called
            payload = mock_create.call_args[0][0]
            assert payload["code"] == "TKO-01"
            assert payload["name"] == "EMS SOFT TEST"
            assert "store_footer" not in payload
            assert "footer" not in payload

        dlg.destroy()
