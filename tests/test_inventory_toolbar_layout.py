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

        # Tombol Segarkan, KKSO, Koreksi Stok, dan Reset harus dalam label ringkas
        assert inv.btn_ref.cget("text") == "Segarkan"
        assert inv.btn_kkso_start.cget("text") == "KKSO"
        assert inv.btn_so_single.cget("text") == "Koreksi Stok"
        assert inv.btn_reset_filter.cget("text") == "Reset"
        assert inv.paginator.compact is True

        # 2. Toggle to Full / Non-compact mode
        inv.set_compact_mode(False)
        assert inv.btn_ref.cget("text") == "Segarkan Data"
        assert inv.btn_kkso_start.cget("text") == "Kertas Kerja SO (KKSO)"
        assert inv.btn_so_single.cget("text") == "Koreksi Stok Satuan"
        assert inv.btn_reset_filter.cget("text") == "Reset Filter"
        assert inv.paginator.compact is False

        # 3. Toggle back to Compact mode
        inv.set_compact_mode(True)
        assert inv.btn_ref.cget("text") == "Segarkan"
        assert inv.btn_kkso_start.cget("text") == "KKSO"
        assert inv.btn_so_single.cget("text") == "Koreksi Stok"
        assert inv.btn_reset_filter.cget("text") == "Reset"
        assert inv.paginator.compact is True

        # Clean up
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

        # Verifikasi bahwa tombol Segarkan, KKSO, dan Koreksi Stok terpetakan (mapped=1)
        assert inv.btn_ref.winfo_ismapped() == 1
        assert inv.btn_kkso_start.winfo_ismapped() == 1
        assert inv.btn_so_single.winfo_ismapped() == 1
        assert inv.btn_reset_filter.winfo_ismapped() == 1

        # Verifikasi lebar tombol tidak terpotong (lebar harus > 40px)
        assert inv.btn_ref.winfo_width() >= 60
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

