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


def test_pos_indomaret_layout_and_settlement():
    root = get_tk_root()
    mock_app = MagicMock()
    mock_app.active_shift = {"id": 1, "status": "OPEN", "register_no": "REG-01", "shift_number": 1}
    mock_app.current_user = {"full_name": "Kasir Satu", "role": "Cashier"}

    with patch("desktop.views.pos_view.api_client.get_promotions", return_value=[
             {"id": 1, "name": "Diskon Biskuit 10%", "is_active": True, "discount_percent": 10.0, "promo_type": "DIRECT_DISCOUNT"}
         ]), \
         patch("desktop.views.pos_view.api_client.get_customers", return_value=[
             {"id": 10, "name": "Budi Santoso", "phone": "08123456789", "tier": "GOLD", "discount_percent": 3.5}
         ]), \
         patch("desktop.views.pos_view.api_client.get_products", return_value=[]):

        pos = POSView(root, mock_app)

        # 1. Verify Cart Hero Table & Columns
        cart_cols = pos.cart_tree["columns"]
        assert "no" in cart_cols
        assert "barcode" in cart_cols
        assert "name" in cart_cols
        assert "qty" in cart_cols
        assert "price" in cart_cols
        assert "discount" in cart_cols
        assert "subtotal" in cart_cols

        # 2. Verify Left Promo Panel
        assert hasattr(pos, "promo_listbox")
        pos.active_promotions = [
            {"id": 1, "name": "Diskon Biskuit 10%", "is_active": True, "discount_percent": 10.0, "promo_type": "DIRECT_DISCOUNT"}
        ]
        pos.customers = [
            {"id": 10, "name": "Budi Santoso", "phone": "08123456789", "tier": "GOLD", "discount_percent": 3.5}
        ]
        pos._populate_promo_panel()
        assert pos.promo_listbox.size() > 0

        # 3. Verify Bottom Sales Inputs (Barang & Qty)
        assert hasattr(pos, "ent_scan")
        assert hasattr(pos, "ent_qty")
        assert pos.ent_qty.get() == "1"

        # 4. Verify Right Panel Components (Customer, Methods, Totals, Settle)
        assert hasattr(pos, "ent_customer")
        assert hasattr(pos, "lbl_cust_badge")
        assert hasattr(pos, "lbl_grand_total")
        assert hasattr(pos, "ent_cash_paid")
        assert hasattr(pos, "lbl_change")
        assert hasattr(pos, "btn_execute_pay")

        # 5. Test Adding Item to Cart with Qty
        prod = {
            "id": 1,
            "barcode": "899123456",
            "name": "Kopi Susu Mantap",
            "sell_price": 10000.0,
            "unit": "BTL"
        }
        pos.add_to_cart(prod, qty=3)
        assert len(pos.cart) == 1
        assert pos.cart[0]["qty"] == 3
        assert pos._get_grand_total() == 30000.0

        # 6. Test Customer Member Lookup
        pos.ent_customer.delete(0, "end")
        pos.ent_customer.insert(0, "08123456789")
        pos._on_customer_change()
        assert pos.selected_customer is not None
        assert pos.selected_customer["name"] == "Budi Santoso"
        # Gold member discount 3.5% of 30.000 = 1.050 -> Grand Total = 28.950
        assert pos._get_grand_total() == 28950.0

        # 7. Test Quick Cash & Live Change Calculation
        pos.set_payment_method("CASH")
        pos._apply_quick_cash(50000)
        assert pos.ent_cash_paid.get() == "50000"
        # Kembalian 50.000 - 28.950 = 21.050
        assert "21.050" in pos.lbl_change.cget("text")

        # 8. Test Pending Sales Stash & Recall
        pos._toggle_pending_sales()
        assert len(pos.cart) == 0
        assert len(pos.pending_sales) == 1

        # Recall
        pos._toggle_pending_sales()
        assert len(pos.cart) == 1
        assert len(pos.pending_sales) == 0

        # 9. Test In-Place Checkout
        with patch("desktop.views.pos_view.api_client.checkout") as mock_checkout, \
             patch("desktop.views.pos_view.ReceiptDialog"):
            mock_checkout.return_value = {
                "receipt": {
                    "sale_number": "TRX-TEST-001",
                    "store_name": "TOKOKU",
                    "cashier_name": "Kasir",
                    "final_amount": 28950.0
                }
            }
            pos._do_execute_checkout()
            assert mock_checkout.called
            assert len(pos.cart) == 0

        pos.destroy()
        root.destroy()
