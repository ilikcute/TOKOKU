import pytest
import tkinter as tk
from unittest.mock import patch, MagicMock
from desktop.views.pos_view import POSView


def get_tk_root():
    try:
        root = tk.Tk()
        root.withdraw()
        return root
    except Exception:
        pytest.skip("Tkinter display not available")


def test_pos_unified_scanner_and_limited_lazy_load():
    root = get_tk_root()
    mock_app = MagicMock()
    mock_app.active_shift = {"id": 1, "status": "OPEN"}

    with patch("desktop.views.pos_view.api_client.get_promotions", return_value=[]), \
         patch("desktop.views.pos_view.api_client.get_customers", return_value=[]), \
         patch("desktop.views.pos_view.api_client.get_products") as mock_get_products:

        mock_get_products.return_value = [
            {"id": 1, "barcode": "899999900001", "name": "Beras Premium 5kg", "sell_price": 75000, "total_stock": 150, "unit": "SAK"},
            {"id": 2, "barcode": "899999900002", "name": "Minyak Goreng 2L", "sell_price": 32000, "total_stock": 80, "unit": "POUCH"}
        ]

        pos = POSView(root, mock_app)

        # 1. Verify SINGLE unified input exists
        assert hasattr(pos, "ent_scan")
        assert hasattr(pos, "ent_search")
        assert pos.ent_scan is pos.ent_search, "ent_scan and ent_search must be the unified same widget!"

        # 2. Verify initial loading used limit (not all records dumped at once)
        assert mock_get_products.called
        call_kwargs = mock_get_products.call_args[1]
        assert call_kwargs.get("limit") == 25, "Initial load must have limit=25 to prevent freezing with thousands of items!"
        assert call_kwargs.get("query") is None

        # 3. Test exact barcode scan on Enter adds to cart
        with patch("desktop.views.pos_view.api_client.scan_product") as mock_scan:
            mock_scan.return_value = {
                "id": 1,
                "barcode": "899999900001",
                "name": "Beras Premium 5kg",
                "sell_price": 75000.0,
                "unit": "SAK"
            }
            pos.ent_scan.insert(0, "899999900001")
            pos._on_enter_pressed()

            import time
            t_end = time.time() + 3.0
            while time.time() < t_end and not pos.cart:
                time.sleep(0.02)
                root.update()

            assert len(pos.cart) == 1
            assert pos.cart[0]["product_id"] == 1
            assert pos.cart[0]["qty"] == 1
            assert pos.ent_scan.get() == "", "Input should be cleared after barcode scan"

        # 4. Test search keyword uses limited search (limit=50)
        mock_get_products.reset_mock()
        mock_get_products.return_value = [
            {"id": 3, "barcode": "899111", "name": "Sabun Mandi Wangi", "sell_price": 4500, "total_stock": 20, "unit": "PCS"}
        ]
        pos.load_catalog(query="sabun")
        assert mock_get_products.called
        search_call_kwargs = mock_get_products.call_args[1]
        assert search_call_kwargs.get("query") == "sabun"
        assert search_call_kwargs.get("limit") == 50, "Search must be capped to limit=50 for maximum performance!"

        # 5. Test reset search
        pos.ent_scan.insert(0, "sabun")
        pos._reset_search()
        assert pos.ent_scan.get() == ""

        pos.destroy()
        root.destroy()
