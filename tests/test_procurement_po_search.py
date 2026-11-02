import pytest
import tkinter as tk
from tkinter import ttk
from unittest.mock import MagicMock, patch

from desktop.views.procurement_po_view import ProcurementPOView


def test_po_modal_product_search_debounce_and_filter():
    """
    Memastikan modal Penerbitan PO (tanpa PR):
    1. Memiliki input pencarian item (ent_prod_search) dengan binding debounce/scan.
    2. Mendukung pencarian instan via Barcode, PLU / Code, dan Nama produk.
    3. Mengupdate pilihan combobox (cb_prod) dan detail harga beli secara otomatis.
    4. Mengembalikan seluruh produk supplier saat input pencarian dikosongkan.
    """
    try:
        root = tk.Tk()
        root.withdraw()
    except tk.TclError:
        pytest.skip("Tkinter / Tcl display environment not available")

    try:
        mock_app = MagicMock()
        mock_app.winfo_toplevel.return_value = root
        mock_app.has_permission.return_value = True

        po_view = ProcurementPOView(root, mock_app)
        po_view.suppliers = [
            {"id": 107, "code": "SUP-107", "name": "AAN", "is_pkp": False, "payment_terms_days": 0}
        ]
        po_view.pr_list = []

        mock_products = [
            {
                "id": 11240,
                "name": "AOS KAKI AVO FUTSAL 10435",
                "barcode": "899123456001",
                "code": "11240",
                "sku": "SKU-11240",
                "unit": "PCS",
                "buy_price": 15416,
                "min_order_qty": 1,
                "order_fraction": 1,
                "lead_time_days": 3,
                "is_taxable": False,
            },
            {
                "id": 11241,
                "name": "SEPATU BOLA SPECS",
                "barcode": "899123456002",
                "code": "11241",
                "sku": "SKU-11241",
                "unit": "PASANG",
                "buy_price": 150000,
                "min_order_qty": 2,
                "order_fraction": 1,
                "lead_time_days": 5,
                "is_taxable": True,
            },
            {
                "id": 11242,
                "name": "BOLA SEPAK MIKASA",
                "barcode": "899123456003",
                "code": "11242",
                "sku": "SKU-11242",
                "unit": "PCS",
                "buy_price": 220000,
                "min_order_qty": 1,
                "order_fraction": 1,
                "lead_time_days": 2,
                "is_taxable": False,
            },
        ]

        # Intercept api_client.get_products, get_purchase_requests & run_in_background
        with patch("desktop.views.procurement_po_view.api_client.get_products", return_value=mock_products), \
             patch("desktop.views.procurement_po_view.api_client.get_purchase_requests", return_value=[]), \
             patch("desktop.views.procurement_po_view.run_in_background") as mock_rib:

            def _fake_rib(task, on_done=None, on_error=None, root=None):
                res = task()
                if on_done:
                    on_done(res)

            mock_rib.side_effect = _fake_rib

            # Buka modal Add PO
            po_view.open_add_po_dialog()

            # Cari window dialog toplevel
            dialogs = [w for w in po_view.winfo_children() if isinstance(w, tk.Toplevel)]
            if not dialogs:
                dialogs = [w for w in root.winfo_children() if isinstance(w, tk.Toplevel)]
            assert dialogs, "Modal PO dialog tidak ditemukan"
            dlg = dialogs[-1]

            # Pastikan helper & widget terpasang pada dlg
            assert hasattr(dlg, "ent_prod_search")
            assert hasattr(dlg, "cb_prod")
            assert hasattr(dlg, "_do_filter_products")
            assert hasattr(dlg, "_on_prod_search_key")

            ent_search = dlg.ent_prod_search
            cb_prod = dlg.cb_prod

            # Cari entry qty dan price dari dialog
            entries = []
            def _find_entries(w):
                if type(w) is tk.Entry:
                    entries.append(w)
                for child in w.winfo_children():
                    _find_entries(child)
            _find_entries(dlg)

            ent_qty = next((e for e in entries if e.cget("width") == 8), None)
            ent_price = next((e for e in entries if e.cget("width") == 14), None)
            assert ent_qty is not None
            assert ent_price is not None

            # Pastikan 3 produk termuat di combobox saat awal
            assert len(cb_prod["values"]) == 3
            assert "AOS KAKI AVO FUTSAL" in cb_prod["values"][0]

            class FakeKey:
                def __init__(self, sym):
                    self.keysym = sym

            # Test 1: Cari via Nama "SPECS" (simulasikan Return / Enter scan)
            ent_search.delete(0, "end")
            ent_search.insert(0, "SPECS")
            dlg._on_prod_search_key(FakeKey("Return"))

            # Combobox harus terfilter hanya 1 produk (SEPATU BOLA SPECS)
            assert len(cb_prod["values"]) == 1
            assert "SEPATU BOLA SPECS" in cb_prod.get()
            assert ent_price.get() == "150000"

            # Test 2: Cari via Barcode "899123456003" (BOLA SEPAK MIKASA)
            ent_search.delete(0, "end")
            ent_search.insert(0, "899123456003")
            dlg._on_prod_search_key(FakeKey("Return"))

            assert len(cb_prod["values"]) == 1
            assert "BOLA SEPAK MIKASA" in cb_prod.get()
            assert ent_price.get() == "220000"

            # Test 3: Cari via PLU / Code "11240"
            ent_search.delete(0, "end")
            ent_search.insert(0, "11240")
            dlg._on_prod_search_key(FakeKey("Return"))

            assert len(cb_prod["values"]) == 1
            assert "AOS KAKI AVO FUTSAL" in cb_prod.get()
            assert ent_price.get() == "15416"

            # Test 4: Reset pencarian (kosongkan ent_search) -> seluruh 3 produk kembali
            ent_search.delete(0, "end")
            dlg._on_prod_search_key(FakeKey("Return"))
            assert len(cb_prod["values"]) == 3

            # Test 5: Cari produk yang tidak ada (memastikan not-found branch & COLOR_RED tidak crash)
            ent_search.delete(0, "end")
            ent_search.insert(0, "BARANG_TIDAK_ADA_999")
            dlg._on_prod_search_key(FakeKey("Return"))
            assert "(Tidak ditemukan" in cb_prod.get()
            assert ent_price.get() == "0"

            # Bersihkan dialog
            dlg.destroy()

    finally:
        root.destroy()
