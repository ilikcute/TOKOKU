import pytest
import tkinter as tk
from unittest.mock import patch, MagicMock

from desktop.views.inventory_view import InventoryView


def get_tk_root():
    try:
        root = tk.Tk()
        root.withdraw()
        return root
    except Exception:
        pytest.skip("Tkinter display not available")


def test_inventory_view_compact_mode_and_buttons():
    root = get_tk_root()
    mock_app = MagicMock()
    mock_app.current_user = {"full_name": "Admin Toko", "role": "Admin"}

    with patch("desktop.views.inventory_view.api_client.get_products", return_value={"items": [], "total": 0}), \
         patch("desktop.views.inventory_view.api_client.get_categories", return_value=[]), \
         patch("desktop.views.inventory_view.api_client.get_racks", return_value=[]), \
         patch("desktop.views.inventory_view.api_client.get_low_stock_alerts", return_value=[]):

        # 1. Default Compact Mode (compact=True)
        inv = InventoryView(root, mock_app, compact=True)
        root.update_idletasks()

        # Tombol Segarkan dihapus (diganti F5); KKSO, Koreksi Stok, dan Reset harus dalam label ringkas
        assert not hasattr(inv, "btn_ref")
        assert inv.btn_kkso_start.cget("text") == "KKSO"
        assert inv.btn_so_single.cget("text") == "Koreksi Stok"
        assert inv.btn_reset_filter.cget("text") == "Reset"
        assert inv.paginator.compact is True

        # 2. Toggle to Full / Non-compact mode
        inv.set_compact_mode(False)
        assert not hasattr(inv, "btn_ref")
        assert inv.btn_kkso_start.cget("text") == "Kertas Kerja SO (KKSO)"
        assert inv.btn_so_single.cget("text") == "Koreksi Stok Satuan"
        assert inv.btn_reset_filter.cget("text") == "Reset Filter"
        assert inv.paginator.compact is False
        assert inv.paginator.btn_first.cget("text") == "Awal"
        assert inv.paginator.btn_last.cget("text") == "Akhir"
        assert inv.paginator._size_box.winfo_manager() == "pack"

        # 3. Toggle back to Compact mode
        inv.set_compact_mode(True)
        assert not hasattr(inv, "btn_ref")
        assert inv.btn_kkso_start.cget("text") == "KKSO"
        assert inv.btn_so_single.cget("text") == "Koreksi Stok"
        assert inv.btn_reset_filter.cget("text") == "Reset"
        assert inv.paginator.compact is True

        # Clean up
        inv.destroy()
        root.destroy()


def test_inventory_load_data_force_reloads_metadata():
    root = get_tk_root()
    mock_app = MagicMock()
    mock_app.current_user = {"full_name": "Admin Toko", "role": "Admin"}

    captured = []

    def _run_sync(fn, on_done=None, on_error=None, root=None):
        res = fn()
        captured.append(res)
        if on_done:
            on_done(res)

    with patch("desktop.views.inventory_view.run_in_background", side_effect=_run_sync), \
         patch("desktop.views.inventory_view.api_client.get_products", return_value={"items": [], "total_count": 0}), \
         patch("desktop.views.inventory_view.api_client.get_categories", return_value=[{"id": 1, "name": "Minuman"}]) as mock_cat, \
         patch("desktop.views.inventory_view.api_client.get_racks", return_value=[{"id": 1, "name": "Rak A"}]) as mock_rack, \
         patch("desktop.views.inventory_view.api_client.get_low_stock_alerts", return_value={"count": 0}) as mock_alert, \
         patch("desktop.views.inventory_view.api_client.get_active_stock_opname", return_value=None):
        inv = InventoryView(root, mock_app, compact=True)
        inv.categories = [{"id": 1, "name": "Minuman"}]
        inv.racks = [{"id": 1, "name": "Rak A"}]
        inv.load_data(reset_page=False, force=False)
        assert mock_cat.call_count == 0
        assert mock_rack.call_count == 0
        assert mock_alert.call_count == 0

        inv.load_data(reset_page=False, force=True)
        assert mock_cat.call_count == 1
        assert mock_rack.call_count == 1
        assert mock_alert.call_count == 1

        inv.destroy()
        root.destroy()


def test_inventory_view_geometry_and_pack_order():
    root = get_tk_root()
    mock_app = MagicMock()
    mock_app.current_user = {"full_name": "Admin Toko", "role": "Admin"}

    # Set root geometry to 1366x768
    root.geometry("1366x768+0+0")
    root.deiconify()
    root.update_idletasks()

    with patch("desktop.views.inventory_view.api_client.get_products", return_value={"items": [], "total": 0}), \
         patch("desktop.views.inventory_view.api_client.get_categories", return_value=[]), \
         patch("desktop.views.inventory_view.api_client.get_racks", return_value=[]), \
         patch("desktop.views.inventory_view.api_client.get_low_stock_alerts", return_value=[]):

        inv = InventoryView(root, mock_app, compact=True)
        inv.pack(fill="both", expand=True)
        root.update_idletasks()
        root.update()

        # Verifikasi bahwa tombol KKSO, Koreksi Stok, dan Reset terpetakan (mapped=1) dan btn_ref dihapus
        assert not hasattr(inv, "btn_ref")
        assert inv.btn_kkso_start.winfo_ismapped() == 1
        assert inv.btn_so_single.winfo_ismapped() == 1
        assert inv.btn_reset_filter.winfo_ismapped() == 1

        # Verifikasi lebar tombol tidak terpotong (lebar harus > 40px)
        assert inv.btn_kkso_start.winfo_width() >= 60
        assert inv.btn_so_single.winfo_width() >= 80

        # Verifikasi Treeview terpasang dan memiliki kolom lengkap serta kolom name stretchable
        cols = inv.tree["columns"]
        assert "barcode" in cols
        assert "name" in cols
        assert "total_stock" in cols
        assert inv.tree.column("name", "stretch") in (True, 1, "1")
        assert int(inv.tree.column("name", "width")) >= 240

        # Verifikasi kontrol filter dan indikator jumlah produk terpetakan
        assert inv.ent_search.winfo_ismapped() == 1
        assert inv.cb_category.winfo_ismapped() == 1
        assert inv.cb_rack.winfo_ismapped() == 1
        assert inv.lbl_filter_count.winfo_ismapped() == 1

        # Clean up
        inv.destroy()
        root.destroy()


def test_inventory_load_data_force_reloads_metadata():
    root = get_tk_root()
    mock_app = MagicMock()
    mock_app.current_user = {"full_name": "Admin Toko", "role": "Admin"}

    captured = []

    def _run_sync(fn, on_done=None, on_error=None, root=None):
        res = fn()
        captured.append(res)
        if on_done:
            on_done(res)

    with patch("desktop.views.inventory_view.run_in_background", side_effect=_run_sync), \
         patch("desktop.views.inventory_view.api_client.get_products", return_value={"items": [], "total_count": 0}), \
         patch("desktop.views.inventory_view.api_client.get_categories", return_value=[{"id": 1, "name": "Minuman"}]) as mock_cat, \
         patch("desktop.views.inventory_view.api_client.get_racks", return_value=[{"id": 1, "name": "Rak A"}]) as mock_rack, \
         patch("desktop.views.inventory_view.api_client.get_low_stock_alerts", return_value={"count": 0}) as mock_alert, \
         patch("desktop.views.inventory_view.api_client.get_active_stock_opname", return_value=None):
        inv = InventoryView(root, mock_app, compact=True)
        inv.categories = [{"id": 1, "name": "Minuman"}]
        inv.racks = [{"id": 1, "name": "Rak A"}]
        inv.load_data(reset_page=False, force=False)
        assert mock_cat.call_count == 0
        assert mock_rack.call_count == 0
        assert mock_alert.call_count == 0

        inv.load_data(reset_page=False, force=True)
        assert mock_cat.call_count == 1
        assert mock_rack.call_count == 1
        assert mock_alert.call_count == 1

        inv.destroy()
        root.destroy()

