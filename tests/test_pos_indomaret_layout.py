import pytest
import tkinter as tk
from unittest.mock import patch, MagicMock
from desktop.views.pos_view import POSView


_ROOT = None

def get_tk_root():
    global _ROOT
    try:
        if _ROOT is None or not _ROOT.winfo_exists():
            _ROOT = tk.Tk()
            _ROOT.withdraw()
        return _ROOT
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

        # 3. Verify Bottom Sales Input (Barang Scanner)
        assert hasattr(pos, "ent_scan")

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
        # MEMBER-001: diskon eceran member ditiadakan -> member Gold 3.5% TIDAK lagi
        # memotong total, jadi Grand Total tetap Rp 30.000 (harga grosir bertingkat
        # di Master Produk yang jadi manfaat tier).
        assert pos._get_grand_total() == 30000.0

        # 7. Test Quick Cash & Live Change Calculation
        pos.set_payment_method("CASH")
        pos._apply_quick_cash(50000)
        assert pos.ent_cash_paid.get() in ("50000", "50.000")
        # Kembalian 50.000 - 30.000 = 20.000 (MEMBER-001: tanpa diskon eceran member)
        assert "20.000" in pos.lbl_change.cget("text")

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
                    "final_amount": 30000.0
                }
            }
            pos._do_execute_checkout()
            import time
            for _ in range(50):
                root.update()
                if not getattr(pos, "is_checking_out", False) and len(pos.cart) == 0:
                    break
                time.sleep(0.02)
            assert mock_checkout.called
            assert len(pos.cart) == 0

        pos.destroy()
        for w in root.winfo_children():
            w.destroy()


def test_product_search_modal_on_f1():
    from desktop.views.pos_view import ProductSearchModal
    root = get_tk_root()
    mock_app = MagicMock()
    mock_app.active_shift = {"id": 1, "status": "OPEN"}

    with patch("desktop.views.pos_view.api_client.get_promotions", return_value=[]), \
         patch("desktop.views.pos_view.api_client.get_customers", return_value=[]), \
         patch("desktop.views.pos_view.api_client.get_products") as mock_get_products:

        mock_get_products.return_value = [
            {"id": 101, "barcode": "899888777", "name": "Biskuit Cokelat Renyah", "category_name": "Snack", "sell_price": 8500, "total_stock": 40, "unit": "BKS"}
        ]

        pos = POSView(root, mock_app)

        # 1. Buka Modal Pencarian via F1
        modal = ProductSearchModal(pos, initial_query="biskuit")
        assert modal.winfo_exists()
        assert modal.ent_search.get() == "biskuit"

        # 2. Verifikasi kolom tabel modal yang luas dan lebar
        tree_cols = modal.tree["columns"]
        assert "barcode" in tree_cols
        assert "name" in tree_cols
        assert "category" in tree_cols
        assert "price" in tree_cols
        assert "stock" in tree_cols

        # 3. Masukkan item via Enter dari Modal
        modal.products_data = [
            {"id": 101, "barcode": "899888777", "name": "Biskuit Cokelat Renyah", "category_name": "Snack", "sell_price": 8500, "total_stock": 40, "unit": "BKS"}
        ]
        modal.tree.insert("", "end", iid="101", values=("899888777", "Biskuit Cokelat Renyah", "Snack", "8.500", "40", "BKS"))
        modal.tree.selection_set("101")
        modal.ent_qty.delete(0, "end")
        modal.ent_qty.insert(0, "2")

        modal._choose_selected()

        # Item harus masuk ke keranjang belanja utama POS
        assert len(pos.cart) == 1
        assert pos.cart[0]["product_id"] == 101
        assert pos.cart[0]["qty"] == 2

        pos.destroy()
        for w in root.winfo_children():
            w.destroy()


def test_pos_async_checkout_error_handling_and_debounce():
    root = get_tk_root()
    mock_app = MagicMock()
    mock_app.active_shift = {"id": 1, "status": "OPEN", "register_no": "REG-01", "shift_number": 1}

    with patch("desktop.views.pos_view.api_client.get_promotions", return_value=[]), \
         patch("desktop.views.pos_view.api_client.get_customers", return_value=[]), \
         patch("desktop.views.pos_view.api_client.get_products", return_value=[]), \
         patch("desktop.views.pos_view.messagebox.showerror") as mock_err:

        pos = POSView(root, mock_app)
        pos.add_to_cart({
            "id": 1, "barcode": "89912345", "name": "Minyak Goreng 2L",
            "sell_price": 35000.0, "unit": "POUCH"
        }, qty=1)

        # Test error handling resets lock and shows error non-blockingly
        with patch("desktop.views.pos_view.api_client.checkout", side_effect=Exception("Database lock timeout")):
            pos.set_payment_method("CASH")
            pos._apply_quick_cash(50000)
            pos._do_execute_checkout()

            import time
            for _ in range(50):
                root.update()
                if not getattr(pos, "is_checking_out", False) and mock_err.called:
                    break
                time.sleep(0.02)

            assert mock_err.called
            assert "Database lock timeout" in str(mock_err.call_args)
            assert not pos.is_checking_out
            assert str(pos.btn_execute_pay.cget("state")) == "normal"
            # Cart is preserved on failure
            assert len(pos.cart) == 1

        pos.destroy()
        for w in root.winfo_children():
            w.destroy()

def test_pos_kiosk_mode_hides_content_topbar():
    root = get_tk_root()
    from desktop.main_window import MainWindow

    class DummyWin:
        def __init__(self):
            self.is_kiosk_mode = False
            self.is_sidebar_collapsed = False
            self.active_view_key = "pos"
            self.content_topbar = tk.Frame(root)
            self.content_topbar.pack()
            self.header = tk.Frame(root)
            self.header.pack()
            self.btn_kiosk_toggle = MagicMock()
        def after(self, ms, fn): pass
        def attributes(self, *args, **kwargs): pass
        def geometry(self, *args): pass
        def state(self, *args): pass
        enter_kiosk_mode = MainWindow.enter_kiosk_mode
        exit_kiosk_mode = MainWindow.exit_kiosk_mode
        toggle_kiosk_fullscreen = MainWindow.toggle_kiosk_fullscreen

    win = DummyWin()

    # 1. Entering kiosk mode in POS view hides content_topbar
    win.enter_kiosk_mode()
    assert win.is_kiosk_mode is True
    assert win.content_topbar.winfo_manager() == ""

    # 2. Exiting kiosk mode restores content_topbar
    win.exit_kiosk_mode()
    assert win.is_kiosk_mode is False
    assert win.content_topbar.winfo_manager() == "pack"

    # 3. Toggling kiosk mode hides content_topbar again
    win.toggle_kiosk_fullscreen()
    assert win.is_kiosk_mode is True
    assert win.content_topbar.winfo_manager() == ""

    root.destroy()


