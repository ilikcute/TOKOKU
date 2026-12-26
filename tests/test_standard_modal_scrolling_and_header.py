import pytest
import tkinter as tk
from unittest.mock import patch
import customtkinter as ctk

from desktop.styles import scale_dpi
from desktop.views.modal_helper import StandardModal, ModalCardFrame, ScrollableCardFrame
from desktop.views.activation_dialog import ActivationDialog
from desktop.views.rbac_dialog import RolePermissionDialog, UserFormDialog
from desktop.views.report_sales_view import SalesDetailModal
from desktop.views.report_purchase_bpb_view import BPBDetailModal
from desktop.views.backup_restore_dialog import BackupRestoreDialog


@pytest.fixture(scope="module")
def root_tk():
    try:
        r = tk.Tk()
        r.withdraw()
        yield r
        r.destroy()
    except Exception:
        yield None


def test_standard_modal_card_types_and_defaults(root_tk):
    """Verifikasi bahwa StandardModal mendukung scrollable=False (ModalCardFrame) dan scrollable=True (ScrollableCardFrame)."""
    if not root_tk:
        pytest.skip("No graphical display available")

    # 1. Non-scrollable (default tanpa pita header, subjudul, maupun bingkai card)
    modal_normal = StandardModal(root_tk, title="Modal Biasa", subtitle="Subtitle Biasa", width=600, height=400, scrollable=False)
    assert isinstance(modal_normal.card, ModalCardFrame)
    assert not isinstance(modal_normal.card, ScrollableCardFrame)
    assert modal_normal.resizable() == (True, True)
    assert modal_normal.header_frame is None
    assert not hasattr(modal_normal, "lbl_modal_subtitle")
    assert int(modal_normal.card.cget("highlightthickness")) == 0
    # Urutan footer otomatis: Batal selalu di kiri tombol aksi utama
    extra_btn = tk.Button(modal_normal.bottom_bar, text="Simpan")
    extra_btn.pack(side="right", padx=(8, 0))
    modal_normal._sync_footer_order()
    modal_normal.update_idletasks()
    assert modal_normal.btn_cancel.winfo_rootx() < extra_btn.winfo_rootx()
    modal_normal.destroy()

    # 2. Scrollable
    modal_scroll = StandardModal(root_tk, title="Modal Scroll", subtitle="Subtitle Scroll", width=600, height=400, scrollable=True)
    assert isinstance(modal_scroll.card, ScrollableCardFrame)
    assert modal_scroll.resizable() == (True, True)
    modal_scroll.destroy()

    # 3. Explicit resizable=False
    modal_fixed = StandardModal(root_tk, title="Modal Tetap", width=500, height=350, resizable=False)
    assert modal_fixed.resizable() == (False, False)
    modal_fixed.destroy()


def test_standard_modal_screen_dimension_clamping(root_tk):
    """Verifikasi bahwa StandardModal menjepit dimensi ke batas aman layar (1024x768)."""
    if not root_tk:
        pytest.skip("No graphical display available")

    # tk.Misc adalah basis dari semua widget Tkinter / CustomTkinter
    with patch.object(tk.Misc, "winfo_screenwidth", return_value=1024), \
         patch.object(tk.Misc, "winfo_screenheight", return_value=768):

        # Modal diminta ukuran raksasa 1400x1000
        modal = StandardModal(root_tk, title="Modal Raksasa", width=1400, height=1000)
        # Ambil lebar dan tinggi dari geometry string (WxH+X+Y)
        geom = modal.geometry()
        w_str, rest = geom.split("x", 1)
        h_str = rest.split("+", 1)[0]
        actual_w = int(w_str)
        actual_h = int(h_str)

        # Harus dijepit di bawah lebar layar 1024 dan tinggi 768
        assert actual_w <= 1024 - 40
        assert actual_h <= 768 - 85
        modal.destroy()


def test_activation_dialog_responsive_and_fits_1024(root_tk):
    """Verifikasi bahwa ActivationDialog muat dalam layar 1024x768 dan resizable."""
    if not root_tk:
        pytest.skip("No graphical display available")

    with patch.object(tk.Misc, "winfo_screenwidth", return_value=1024), \
         patch.object(tk.Misc, "winfo_screenheight", return_value=768):

        dlg = ActivationDialog(root_tk)
        geom = dlg.geometry()
        w_str, rest = geom.split("x", 1)
        h_str = rest.split("+", 1)[0]
        actual_w = int(w_str)
        actual_h = int(h_str)

        # Di layar 1024, jendela aktivasi tidak boleh melebihi 1024 (harus <= 1024 - 40)
        assert actual_w <= 1024 - 40
        assert actual_h <= 768 - 85
        assert dlg.resizable() == (True, True)
        dlg.destroy()


def test_rbac_user_form_dialog_is_compact_and_safe(root_tk):
    """Verifikasi bahwa UserFormDialog di RBAC presisi satu form tanpa scroll (scrollable=False) dan muat di layar."""
    if not root_tk:
        pytest.skip("No graphical display available")

    roles = [{"id": 1, "name": "Admin"}]
    # Mode Tambah Pengguna Baru
    dlg = UserFormDialog(root_tk, user=None, roles=roles, stores=[])
    assert isinstance(dlg.card, ModalCardFrame)
    assert not isinstance(dlg.card, ScrollableCardFrame)
    assert dlg.resizable() == (False, False)
    dlg.destroy()

    # Mode Edit Pengguna
    edit_user = {"id": 10, "username": "admin", "full_name": "Administrator", "role_name": "Admin", "is_active": True}
    dlg_edit = UserFormDialog(root_tk, user=edit_user, roles=roles, stores=[])
    assert isinstance(dlg_edit.card, ModalCardFrame)
    assert not isinstance(dlg_edit.card, ScrollableCardFrame)
    assert dlg_edit.resizable() == (False, False)
    dlg_edit.destroy()


def test_role_permission_dialog_geometry_and_resizable(root_tk):
    """Verifikasi bahwa RolePermissionDialog resizable dan memiliki dimensi yang aman."""
    if not root_tk:
        pytest.skip("No graphical display available")

    dlg = RolePermissionDialog(root_tk, role={"id": 1, "name": "Admin"})
    assert dlg.resizable() == (True, True)
    geom = dlg.geometry()
    w_str, rest = geom.split("x", 1)
    h_str = rest.split("+", 1)[0]
    assert int(w_str) <= scale_dpi(680)
    assert int(h_str) <= scale_dpi(620)
    dlg.destroy()


def test_sales_and_bpb_detail_dialog_fits_screen(root_tk):
    """Verifikasi bahwa SalesDetailModal dan BPBDetailModal muat di layar 1280x720."""
    if not root_tk:
        pytest.skip("No graphical display available")

    with patch.object(tk.Misc, "winfo_screenwidth", return_value=1280), \
         patch.object(tk.Misc, "winfo_screenheight", return_value=720):

        # SalesDetailModal
        trx_data = {
            "transaction_no": "TRX-001",
            "created_at": "2026-09-21T10:00:00",
            "items": [],
            "payment_method": "CASH",
            "total_amount": 50000,
            "cashier_name": "Kasir",
        }
        dlg_sale = SalesDetailModal(root_tk, trx_data=trx_data)
        geom = dlg_sale.geometry()
        w_str, rest = geom.split("x", 1)
        h_str = rest.split("+", 1)[0]
        assert int(w_str) <= 1280 - 40
        assert int(h_str) <= 720 - 85
        assert dlg_sale.resizable() == (True, True)
        dlg_sale.destroy()

        # BPBDetailModal
        gr_data = {
            "receipt_no": "BPB-001",
            "items": [],
            "supplier_name": "Supplier A",
            "total_items": 0,
        }
        dlg_bpb = BPBDetailModal(root_tk, gr_data=gr_data)
        geom = dlg_bpb.geometry()
        w_str, rest = geom.split("x", 1)
        h_str = rest.split("+", 1)[0]
        assert int(w_str) <= 1280 - 40
        assert int(h_str) <= 720 - 85
        assert dlg_bpb.resizable() == (True, True)
        dlg_bpb.destroy()


def test_backup_restore_dialog_resizable(root_tk):
    """Verifikasi bahwa BackupRestoreDialog resizable dan ukuran awalnya proporsional."""
    if not root_tk:
        pytest.skip("No graphical display available")

    dlg = BackupRestoreDialog(root_tk)
    assert dlg.resizable() == (True, True)
    geom = dlg.geometry()
    w_str, rest = geom.split("x", 1)
    h_str = rest.split("+", 1)[0]
    assert int(w_str) <= scale_dpi(860)
    assert int(h_str) <= scale_dpi(600)
    dlg.destroy()
