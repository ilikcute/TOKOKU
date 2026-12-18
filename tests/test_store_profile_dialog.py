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

        def _sync_bg(func, on_done=None, on_error=None, **kwargs):
            try:
                res = func()
                if on_done:
                    on_done(res)
            except Exception as exc:
                if on_error:
                    on_error(exc)

        with patch("desktop.views.store_profile_dialog.run_in_background", side_effect=_sync_bg), \
             patch("desktop.views.store_profile_dialog.api_client.create_store") as mock_create, \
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


def test_store_profile_dialog_logo_handling(tk_root):
    import io
    import base64
    from PIL import Image

    admin_user = {"id": 1, "username": "admin", "role": "Admin"}
    with patch("desktop.views.store_profile_dialog.api_client.get_stores", return_value=[]):
        dlg = StoreProfileDialog(tk_root, current_user=admin_user)
        tk_root.update_idletasks()

        assert hasattr(dlg, "lbl_logo_preview")
        assert hasattr(dlg, "_choose_logo")
        assert hasattr(dlg, "_remove_logo")
        assert dlg.lbl_logo_preview.cget("text") == "Belum Ada Logo"

        # Generate a sample 10x10 red square image base64
        sample_img = Image.new("RGBA", (10, 10), (255, 0, 0, 255))
        buf = io.BytesIO()
        sample_img.save(buf, format="PNG")
        b64 = "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")

        # Simulate setting logo data
        dlg.current_logo_data = b64
        dlg._update_logo_preview()
        tk_root.update_idletasks()
        assert dlg._preview_img_ref is not None

        # Simulate clearing logo
        dlg._remove_logo()
        assert dlg.current_logo_data == ""
        assert dlg.lbl_logo_preview.cget("text") == "Belum Ada Logo"

        dlg.destroy()


def test_store_profile_dialog_qris_static_validation_and_save(tk_root):
    from tests.test_pos_modern_extensions import _make_sample_static_qris

    admin_user = {"id": 1, "username": "admin", "role": "Admin"}
    with patch("desktop.views.store_profile_dialog.api_client.get_stores", return_value=[]):
        dlg = StoreProfileDialog(tk_root, current_user=admin_user)
        tk_root.update_idletasks()

        assert hasattr(dlg, "ent_qris_static")
        dlg.ent_code.delete(0, "end")
        dlg.ent_code.insert(0, "TKO-QR")
        dlg.ent_name.delete(0, "end")
        dlg.ent_name.insert(0, "Toko QRIS Valid")

        # 1. Payload QRIS rusak ditolak sebelum memanggil API
        dlg.ent_qris_static.delete(0, "end")
        dlg.ent_qris_static.insert(0, "0002010102122658INVALID6304A1B2")
        dlg._validate_qris_preview()
        with patch("tkinter.messagebox.showwarning") as mock_warn, \
             patch("desktop.views.store_profile_dialog.api_client.create_store") as mock_create:
            dlg._do_save()
            assert mock_warn.called
            assert not mock_create.called

        # 2. Payload QRIS statis sah diterima dan dikirim ke backend
        valid_qris = _make_sample_static_qris()
        dlg.ent_qris_static.delete(0, "end")
        dlg.ent_qris_static.insert(0, valid_qris)
        dlg._validate_qris_preview()
        def _sync_bg(func, on_done=None, on_error=None, **kwargs):
            try:
                res = func()
                if on_done:
                    on_done(res)
            except Exception as exc:
                if on_error:
                    on_error(exc)

        with patch("desktop.views.store_profile_dialog.run_in_background", side_effect=_sync_bg), \
             patch("desktop.views.store_profile_dialog.api_client.create_store") as mock_create, \
             patch("tkinter.messagebox.showinfo"):
            mock_create.return_value = {"id": 9, "name": "Toko QRIS Valid"}
            dlg._do_save()
            assert mock_create.called
            payload = mock_create.call_args[0][0]
            assert payload["qris_static_payload"] == valid_qris

        dlg.destroy()
