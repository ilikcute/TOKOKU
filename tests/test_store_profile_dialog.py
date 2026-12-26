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


@pytest.mark.parametrize("dpi_scale", [1.0, 1.25])
def test_store_profile_dialog_ui_ux_1366x768(tk_root, monkeypatch, dpi_scale):
    import io
    import base64
    from tkinter import ttk
    from PIL import Image
    from desktop import styles

    orig_scaling = tk_root.tk.call("tk", "scaling")
    monkeypatch.setattr(styles, "DPI_SCALE", dpi_scale)
    tk_root.tk.call("tk", "scaling", 96.0 * dpi_scale / 72.0)

    admin_user = {"id": 1, "username": "admin", "role": "Admin"}
    try:
        with patch.object(styles, "_get_monitor_for_window", return_value=(0, 0, 1366, 768)), \
             patch.object(tk.Misc, "winfo_screenwidth", return_value=1366), \
             patch.object(tk.Misc, "winfo_screenheight", return_value=768), \
             patch("desktop.views.store_profile_dialog.api_client.get_stores", return_value=[]):
            dlg = StoreProfileDialog(tk_root, current_user=admin_user)
            dlg.update()
            dlg.update_idletasks()

            # 1. Tanpa pita header, subjudul, dan bingkai card
            assert dlg.title() == "Profil Toko & Cabang"
            assert dlg.header_frame is None
            assert not hasattr(dlg, "lbl_modal_subtitle")
            assert int(dlg.card_container.outer_frame.cget("highlightthickness")) == 0
            assert int(dlg.card_container.outer_frame.cget("bd")) == 0

            # 2. Form 2 kolom berkelompok & label di atas input & alamat selebar penuh
            assert dlg.ent_code.winfo_rootx() < dlg.ent_name.winfo_rootx()
            assert dlg.cb_type.winfo_rootx() < dlg.cb_status.winfo_rootx()
            assert dlg.ent_qris_static.winfo_rootx() < dlg.cb_rop_window.winfo_rootx()
            assert dlg.ent_address.winfo_width() > int(dlg.ent_code._border_wrap.winfo_width() * 1.7)
            for lbl in dlg.ent_code._border_wrap.master.winfo_children():
                if isinstance(lbl, tk.Label):
                    assert lbl.winfo_rooty() < dlg.ent_code.winfo_rooty()

            # 3. Tepi input #6B7280 (tetap #6B7280 setelah FocusIn -> FocusOut) & padding dalam 12px
            min_pad = styles.scale_dpi(12)
            for inp in (dlg.ent_code, dlg.ent_name, dlg.ent_phone):
                wrap = inp._border_wrap
                assert (inp.winfo_rootx() - wrap.winfo_rootx()) >= min_pad
                assert str(wrap.cget("highlightbackground")).lower() == "#6b7280"
                inp.event_generate("<FocusIn>")
                dlg.update_idletasks()
                inp.event_generate("<FocusOut>")
                dlg.update_idletasks()
                assert str(wrap.cget("highlightbackground")).lower() == "#6b7280"

            for inp in (dlg.ent_address, dlg.ent_qris_static):
                assert int(inp.cget("padx")) >= min_pad
                assert str(inp.cget("highlightbackground")).lower() == "#6b7280"
                inp.event_generate("<FocusIn>")
                dlg.update_idletasks()
                inp.event_generate("<FocusOut>")
                dlg.update_idletasks()
                assert str(inp.cget("highlightbackground")).lower() == "#6b7280"

            # 3b. Font semua input & dropdown 14px (-scale_dpi(14)) & latar checkbox sama dengan dialog
            expected_font_px = -styles.scale_dpi(14)
            for w in (
                dlg.ent_code, dlg.ent_name, dlg.ent_phone, dlg.ent_address, dlg.ent_qris_static,
                dlg.cb_store_select, dlg.cb_type, dlg.cb_status, dlg.cb_rop_window,
            ):
                assert str(expected_font_px) in str(w.cget("font")), f"Font {w} bukan {expected_font_px}: {w.cget('font')}"
            chk_bg = ttk.Style(dlg).lookup(dlg.chk_auto_draft_po.cget("style"), "background")
            assert chk_bg.lower() == styles.BG_MODAL_CANVAS.lower()

            # 4. Varian tombol & tepi #6B7280
            assert dlg.btn_save.variant_name == "primary"
            assert dlg.btn_save.cget("text") == "Simpan"
            assert dlg.btn_new_branch.variant_name == "secondary"
            assert dlg.btn_new_branch.cget("text") == "Tambah Cabang"
            for btn in (dlg.btn_new_branch, dlg.btn_choose_logo, dlg.btn_cancel):
                assert btn._border_frame.cget("bg").lower() == "#6b7280"

            # 5. Urutan footer: Batal di kiri Simpan, keduanya terlihat & tinggi dialog <= 90% layar
            assert dlg.winfo_height() <= int(768 * 0.90)
            assert dlg.btn_cancel.winfo_ismapped()
            assert dlg.btn_save.winfo_ismapped()
            assert dlg.btn_cancel.winfo_rootx() < dlg.btn_save.winfo_rootx()
            dlg_right = dlg.winfo_rootx() + dlg.winfo_width()
            dlg_bottom = dlg.winfo_rooty() + dlg.winfo_height()
            assert dlg.btn_save.winfo_rootx() + dlg.btn_save.winfo_width() <= dlg_right + 2
            assert dlg.btn_save.winfo_rooty() + dlg.btn_save.winfo_height() <= dlg_bottom + 2

            # 6. Teks bantuan QRIS membungkus & tidak terpotong
            assert int(dlg.lbl_qris_status.cget("wraplength")) > 0
            assert dlg.lbl_qris_status.winfo_reqwidth() <= dlg._qris_col.winfo_width() + 4

            # 7. Combobox Moving Avg readonly tanpa sorotan teks & tidak terpotong
            assert str(dlg.cb_rop_window.cget("state")) == "readonly"
            assert dlg.cb_rop_window.selection_present() is False
            assert dlg.cb_rop_window.winfo_width() >= 90
            assert dlg.cb_rop_window.winfo_rootx() + dlg.cb_rop_window.winfo_width() <= dlg_right + 2

            # 8. "Hapus Logo" disabled bila belum ada logo, enabled bila ada logo
            assert str(dlg.btn_remove_logo.cget("state")) == "disabled"
            assert dlg.btn_remove_logo._border_frame.cget("bg").lower() == "#e5e7eb"
            sample_img = Image.new("RGBA", (10, 10), (255, 0, 0, 255))
            buf = io.BytesIO()
            sample_img.save(buf, format="PNG")
            dlg.current_logo_data = "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")
            dlg._update_logo_preview()
            assert str(dlg.btn_remove_logo.cget("state")) == "normal"
            assert dlg.btn_remove_logo._border_frame.cget("bg").lower() == "#6b7280"
            dlg._remove_logo()
            assert str(dlg.btn_remove_logo.cget("state")) == "disabled"

            dlg.destroy()

        # 9. Pada layar tinggi (1920x1080), tinggi mengikuti isi & tidak memunculkan scrollbar
        if dpi_scale == 1.0:
            with patch.object(styles, "_get_monitor_for_window", return_value=(0, 0, 1920, 1080)), \
                 patch.object(tk.Misc, "winfo_screenwidth", return_value=1920), \
                 patch.object(tk.Misc, "winfo_screenheight", return_value=1080), \
                 patch("desktop.views.store_profile_dialog.api_client.get_stores", return_value=[]):
                dlg_tall = StoreProfileDialog(tk_root, current_user=admin_user)
                dlg_tall.update()
                dlg_tall.update_idletasks()
                assert dlg_tall.winfo_height() <= int(1080 * 0.90)
                assert dlg_tall.card_container._scrollbar_visible is False
                dlg_tall.destroy()
    finally:
        tk_root.tk.call("tk", "scaling", orig_scaling)


def test_store_profile_dialog_open_and_save_without_changes_preserves_db(tk_root):
    admin_user = {"id": 1, "username": "admin", "role": "Admin"}
    stores_db = [
        {
            "id": 1,
            "code": "T001",
            "name": "Toko Utama",
            "type": "STORE",
            "address": "Jl. Merdeka 1",
            "phone": "08123",
            "logo": None,
            "qris_static_payload": None,
            "is_active": True,
            "auto_draft_po_on_eod": True,
            "rop_window_days": 14,
        },
        {
            "id": 2,
            "code": "GD01",
            "name": "Gudang Lama",
            "type": "WAREHOUSE",
            "address": "Jl. Gudang 9",
            "phone": "08999",
            "logo": None,
            "qris_static_payload": None,
            "is_active": False,
            "auto_draft_po_on_eod": False,
            "rop_window_days": 30,
        },
    ]

    def _sync_bg(func, on_done=None, on_error=None, **kwargs):
        try:
            res = func()
            if on_done:
                on_done(res)
        except Exception as exc:
            if on_error:
                on_error(exc)

    with patch("desktop.views.store_profile_dialog.client_config", {"store_id": 1}), \
         patch("desktop.views.store_profile_dialog.save_client_config"), \
         patch("desktop.views.store_profile_dialog.run_in_background", side_effect=_sync_bg), \
         patch("desktop.views.store_profile_dialog.api_client.invalidate_cache"), \
         patch("desktop.views.store_profile_dialog.api_client.get_stores", return_value=stores_db) as mock_get, \
         patch("desktop.views.store_profile_dialog.api_client.update_store", side_effect=lambda sid, p: {"id": sid, **p}) as mock_upd, \
         patch("tkinter.messagebox.showinfo"), \
         patch("tkinter.messagebox.askyesno", return_value=True):
        # Cabang A (aktif, Auto Draft PO True, Moving Avg 14 Hari)
        dlg = StoreProfileDialog(tk_root, current_user=admin_user)
        tk_root.update_idletasks()
        mock_get.assert_called_with(include_inactive=True)
        assert dlg.cb_status.current() == 0
        assert dlg.var_auto_draft_po.get() is True
        assert dlg.cb_rop_window.get() == "14 Hari"
        assert dlg.cb_type.current() == 0
        assert dlg.ent_code.get() == "T001"
        assert dlg.ent_name.get() == "Toko Utama"
        assert dlg.ent_address.get() == "Jl. Merdeka 1"
        assert dlg.ent_phone.get() == "08123"

        dlg._do_save()
        sid_a, payload_a = mock_upd.call_args[0]
        assert sid_a == 1
        for k in ("code", "name", "type", "address", "phone", "logo", "qris_static_payload",
                  "is_active", "auto_draft_po_on_eod", "rop_window_days"):
            assert payload_a[k] == stores_db[0][k], f"Field {k} berubah: {payload_a[k]} vs {stores_db[0][k]}"

        # Cabang B (nonaktif, WAREHOUSE, Auto Draft PO False, Moving Avg 30 Hari)
        dlg2 = StoreProfileDialog(tk_root, current_user=admin_user)
        tk_root.update_idletasks()
        dlg2.cb_store_select.current(1)
        dlg2._on_store_selected()
        assert dlg2.cb_status.current() == 1
        assert dlg2.var_auto_draft_po.get() is False
        assert dlg2.cb_rop_window.get() == "30 Hari"
        assert dlg2.cb_type.current() == 1
        assert dlg2.ent_code.get() == "GD01"
        assert dlg2.ent_name.get() == "Gudang Lama"
        assert dlg2.ent_address.get() == "Jl. Gudang 9"
        assert dlg2.ent_phone.get() == "08999"

        dlg2._do_save()
        sid_b, payload_b = mock_upd.call_args[0]
        assert sid_b == 2
        for k in ("code", "name", "type", "address", "phone", "logo", "qris_static_payload",
                  "is_active", "auto_draft_po_on_eod", "rop_window_days"):
            assert payload_b[k] == stores_db[1][k], f"Field {k} berubah: {payload_b[k]} vs {stores_db[1][k]}"


def test_store_profile_dialog_close_keeps_parent_alive_no_recursion(tk_root):
    from desktop.views.button_helper import create_bordered_button

    callback_errors = []
    orig_hook = tk_root.report_callback_exception
    tk_root.report_callback_exception = lambda exc, val, tb: callback_errors.append((exc, val))
    admin_user = {"id": 1, "username": "admin", "role": "Admin"}
    try:
        with patch("desktop.views.store_profile_dialog.api_client.get_stores", return_value=[]):
            dlg = StoreProfileDialog(tk_root, current_user=admin_user)
            dlg.update()
            dlg.btn_cancel.invoke()
            tk_root.update()
            assert dlg.winfo_exists() == 0

            dlg2 = StoreProfileDialog(tk_root, current_user=admin_user)
            dlg2.update()
            dlg2.close_modal()
            tk_root.update()
            assert dlg2.winfo_exists() == 0

        wrap1, _btn1 = create_bordered_button(tk_root, text="A")
        wrap1.pack()
        wrap1.destroy()
        assert wrap1.winfo_exists() == 0

        wrap2, btn2 = create_bordered_button(tk_root, text="B")
        wrap2.pack()
        btn2.destroy()
        assert wrap2.winfo_exists() == 0

        assert tk_root.winfo_exists() == 1
        assert callback_errors == [], f"Callback exception saat menutup modal: {callback_errors}"
    finally:
        tk_root.report_callback_exception = orig_hook
