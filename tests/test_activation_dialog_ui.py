import tkinter as tk
from unittest.mock import patch

import pytest

from desktop import styles
from desktop.views.activation_dialog import (
    ActivationDialog,
    _format_install_date_display,
    _parse_install_date_iso,
)
from desktop.views.button_helper import UIButton


@pytest.fixture(scope="module")
def root_tk():
    try:
        r = tk.Tk()
        r.withdraw()
        yield r
        r.destroy()
    except Exception:
        yield None


def _walk_widgets(widget):
    yield widget
    for child in widget.winfo_children():
        yield from _walk_widgets(child)


def test_install_date_display_and_iso_roundtrip():
    assert _format_install_date_display("2026-08-29") == "29 Agu 2026"
    assert _parse_install_date_iso("29 Agu 2026") == "2026-08-29"
    assert _parse_install_date_iso("29 Agustus 2026") == "2026-08-29"
    assert _parse_install_date_iso("2026-08-29") == "2026-08-29"


@pytest.mark.parametrize("dpi_scale", [1.0, 1.25])
def test_activation_dialog_activated_summary_only(root_tk, monkeypatch, dpi_scale):
    if not root_tk:
        pytest.skip("No graphical display available")

    orig_scaling = root_tk.tk.call("tk", "scaling")
    monkeypatch.setattr(styles, "DPI_SCALE", dpi_scale)
    root_tk.tk.call("tk", "scaling", 96.0 * dpi_scale / 72.0)

    lic_data = {
        "status": "ACTIVATED",
        "app_code": "MT02",
        "user_name": "LIKIN",
        "phone": "082243311441",
        "install_date": "2026-08-29",
        "serial": "AAAA-BBBB-CCCC-DDDD-EEEE",
        "signature": "0" * 128,
    }
    try:
        with patch("desktop.views.activation_dialog.check_license_status", return_value=lic_data), \
             patch("desktop.views.activation_dialog.get_machine_hardware_id", return_value="HWID-TEST-1234"):
            dlg = ActivationDialog(root_tk)
            dlg.update_idletasks()
            dlg.update()

            assert dlg.title() == "Aktivasi Lisensi"
            assert dlg.header_frame is None
            assert not hasattr(dlg, "lbl_modal_subtitle")
            assert dlg.btn_activate is None
            assert not hasattr(dlg, "ent_user_name")
            assert not hasattr(dlg, "key_entries")

            texts = []
            for w in _walk_widgets(dlg):
                if isinstance(w, tk.Label):
                    texts.append(w.cget("text"))
                elif isinstance(w, UIButton):
                    assert w.variant_name != "primary"
                    assert "Salin Format Pesan WhatsApp" not in w.cget("text")

            assert any("29 Agu 2026" in t for t in texts)
            assert any("Ringkasan Lisensi" in t for t in texts)
            assert not any("FORM REGISTRASI LISENSI" in t for t in texts)

            # Tepi tombol Tutup [Esc] memakai wrapper #6B7280 dan terlihat
            assert dlg._cancel_wrap.cget("bg").lower() == "#6b7280"
            assert dlg.btn_cancel.winfo_ismapped()
            dlg_y = dlg.winfo_rooty()
            dlg_h = dlg.winfo_height()
            btn_rel_y = dlg.btn_cancel.winfo_rooty() - dlg_y
            assert 0 <= btn_rel_y and (btn_rel_y + dlg.btn_cancel.winfo_height()) <= dlg_h + 2

            dlg.destroy()
    finally:
        root_tk.tk.call("tk", "scaling", orig_scaling)


@pytest.mark.parametrize("dpi_scale", [1.0, 1.25])
@pytest.mark.parametrize("status", ["TRIAL", "EXPIRED"])
def test_activation_dialog_inactive_single_column_dpi(root_tk, monkeypatch, dpi_scale, status):
    if not root_tk:
        pytest.skip("No graphical display available")

    orig_scaling = root_tk.tk.call("tk", "scaling")
    monkeypatch.setattr(styles, "DPI_SCALE", dpi_scale)
    root_tk.tk.call("tk", "scaling", 96.0 * dpi_scale / 72.0)

    lic_data = {
        "status": status,
        "days_remaining": 0 if status == "EXPIRED" else 14,
    }
    try:
        with patch("desktop.views.activation_dialog.check_license_status", return_value=lic_data), \
             patch("desktop.views.activation_dialog.get_machine_hardware_id", return_value="HWID-TEST-1234"), \
             patch("desktop.views.activation_dialog.read_license_backup", return_value=None), \
             patch("tkinter.messagebox.showinfo"):
            dlg = ActivationDialog(root_tk)
            dlg.ent_install_date.delete(0, "end")
            dlg.ent_install_date.insert(0, _format_install_date_display("2026-08-29"))
            dlg._refresh_wa_preview()
            dlg.update_idletasks()
            dlg.update()

            # 1. Tanpa pita header & subjudul
            assert dlg.title() == "Aktivasi Lisensi"
            assert dlg.header_frame is None
            assert not hasattr(dlg, "lbl_modal_subtitle")

            # 2. Hanya 1 tombol primary ("Aktifkan Sekarang"), tombol lain secondary wrapper #6B7280
            primary_btns = []
            for w in _walk_widgets(dlg):
                if isinstance(w, UIButton):
                    if w.variant_name == "primary":
                        primary_btns.append(w)
                    else:
                        assert w.variant_name == "secondary"
                        assert w.master.cget("bg").lower() == "#6b7280"
                elif isinstance(w, tk.Entry):
                    assert w.cget("highlightbackground").lower() == "#6b7280"
                    assert w.cget("relief") == "flat"
                elif isinstance(w, tk.Label):
                    txt = w.cget("text")
                    for banned in (
                        "FORM REGISTRASI LISENSI",
                        "PETUNJUK KODE AKTIVASI",
                        "CATATAN KEAMANAN HARDWARE",
                        "STATUS:",
                    ):
                        assert banned not in txt

            assert len(primary_btns) == 1
            assert primary_btns[0] is dlg.btn_activate
            assert dlg.btn_activate.cget("text") == "Aktifkan Sekarang"

            # 3. Tombol "Aktifkan Sekarang" selalu terlihat di batas dialog (100% & 125% DPI)
            assert dlg.btn_activate.winfo_ismapped()
            dlg_x = dlg.winfo_rootx()
            dlg_y = dlg.winfo_rooty()
            dlg_w = dlg.winfo_width()
            dlg_h = dlg.winfo_height()
            btn_rel_x = dlg.btn_activate.winfo_rootx() - dlg_x
            btn_rel_y = dlg.btn_activate.winfo_rooty() - dlg_y
            assert 0 <= btn_rel_x and (btn_rel_x + dlg.btn_activate.winfo_width()) <= dlg_w + 2
            assert 0 <= btn_rel_y and (btn_rel_y + dlg.btn_activate.winfo_height()) <= dlg_h + 2

            # 4. Tanggal tampilan Indonesia, tetapi isi pesan WA tetap format asli YYYY-MM-DD
            assert dlg.ent_install_date.get() == "29 Agu 2026"
            dlg._copy_wa_message()
            expected_wa = "MT02 LIKIN 082243311441 HWID-TEST-1234 2026-08-29"
            assert dlg.clipboard_get() == expected_wa
            assert expected_wa in dlg.lbl_format_preview.cget("text")

            # 5. Teks petunjuk membungkus dinamis mengikuti lebar dialog
            assert len(dlg._wrapped_labels) >= 5
            wrap_before = [int(lbl.cget("wraplength")) for lbl in dlg._wrapped_labels]
            assert all(w > 0 for w in wrap_before)

            narrow_w = max(460, int(dlg_w * 0.8))
            dlg.geometry(f"{narrow_w}x{dlg_h}")
            dlg.update_idletasks()
            dlg.update()
            wrap_after = [int(lbl.cget("wraplength")) for lbl in dlg._wrapped_labels]
            assert any(a < b for a, b in zip(wrap_after, wrap_before))

            dlg.destroy()
    finally:
        root_tk.tk.call("tk", "scaling", orig_scaling)
