import pytest
import tkinter as tk
from unittest.mock import patch, MagicMock
from desktop.views.pos_view import POSView


_ROOT = None

def get_tk_root():
    global _ROOT
    try:
        try:
            alive = _ROOT is not None and bool(_ROOT.winfo_exists())
        except tk.TclError:
            alive = False
        if not alive:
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
        # Member mendapat potongan harga sesuai discount_percent pelanggan (3.5%)
        # -> 30.000 - 1.050 = 28.950.
        assert pos._get_grand_total() == 28950.0

        # 7. Test Quick Cash & Live Change Calculation
        pos.set_payment_method("CASH")
        pos._apply_quick_cash(50000)
        assert pos.ent_cash_paid.get() in ("50000", "50.000")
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

    for w in root.winfo_children():
        w.destroy()


def test_pos_inline_qty_edit_and_scan_qty_shortcuts():
    """Verifikasi inline edit Qty di cart_tree (tanpa tombol +/-) serta pintasan *5 dan 5*barcode."""
    import time
    from desktop.views.pos_view import _parse_pos_scan_input

    assert _parse_pos_scan_input("*5") == ("set_last_qty", "5")
    assert _parse_pos_scan_input("*1,5") == ("set_last_qty", "1,5")
    assert _parse_pos_scan_input("5*8991389138120") == ("scan", ("8991389138120", "5"))
    assert _parse_pos_scan_input("*12345*") == ("scan", ("*12345*", None))
    assert _parse_pos_scan_input("8991389138120") == ("scan", ("8991389138120", None))

    root = get_tk_root()
    mock_app = MagicMock()
    mock_app.active_shift = {"id": 1, "status": "OPEN", "register_no": "REG-01", "shift_number": 1}
    mock_app.current_user = {"full_name": "Kasir Satu", "role": "Cashier"}

    with patch("desktop.views.pos_view.api_client.get_promotions", return_value=[]), \
         patch("desktop.views.pos_view.api_client.get_customers", return_value=[]), \
         patch("desktop.views.pos_view.api_client.get_products", return_value=[]):

        pos = POSView(root, mock_app)
        pos.pack(fill="both", expand=True)
        root.geometry("1200x720")
        root.update_idletasks()

        # 1. Tombol [+] Qty dan [-] Qty sudah dihapus
        all_texts = []
        def _collect_text(w):
            try:
                all_texts.append(str(w.cget("text")))
            except Exception:
                pass
            for c in w.winfo_children():
                _collect_text(c)
        _collect_text(pos)
        assert "[+] Qty" not in all_texts
        assert "[-] Qty" not in all_texts

        # 2. Pintasan 5*barcode langsung masuk Qty=5
        with patch("desktop.views.pos_view.api_client.scan_product", return_value={
            "id": 11, "barcode": "899111222", "name": "Kertas HVS F4",
            "sell_price": 54500.0, "unit": "BOX", "total_stock_qty": 10.0,
        }):
            pos.ent_scan.delete(0, "end")
            pos.ent_scan.insert(0, "5*899111222")
            pos._on_enter_pressed()
            t_end = time.time() + 3.0
            while time.time() < t_end and not pos.cart:
                time.sleep(0.02)
                root.update()
            assert len(pos.cart) == 1
            assert pos.cart[0]["qty"] == 5.0

        # 3. Pintasan *3 ubah Qty item utama terakhir (lewati baris reward bila ada)
        pos.cart.append({
            "product_id": 99, "barcode": "RWD", "name": "Hadiah BOGO", "unit": "PCS",
            "sell_price": 0.0, "base_price": 0.0, "qty": 1.0, "discount_amount": 0.0, "is_reward": True,
        })
        pos.render_cart()
        pos.ent_scan.delete(0, "end")
        pos.ent_scan.insert(0, "*3")
        pos._on_enter_pressed()
        assert pos.cart[0]["qty"] == 3.0

        # 4. Validasi stok & desimal pada satuan utuh (BOX)
        assert pos._set_cart_qty(0, "2,5") is False
        assert pos.cart[0]["qty"] == 3.0
        assert pos._set_cart_qty(0, "99") is False
        assert pos.cart[0]["qty"] == 3.0
        assert pos._set_cart_qty(1, "2") is False  # reward row ditolak

        # 5. Inline editor buka, Esc membatalkan tanpa mengosongkan keranjang, lalu commit ubah Qty
        with patch.object(pos.cart_tree, "bbox", return_value=(10, 10, 58, 24)):
            assert pos._start_inline_qty_edit(idx=0) is True
            assert pos._qty_editor is not None
            pos._qty_editor.delete(0, "end")
            pos._qty_editor.insert(0, "7")
            pos._on_escape_pressed()  # harus tutup editor, BUKAN clear cart
            assert pos._qty_editor is None
            assert pos.cart[0]["qty"] == 3.0

            assert pos._start_inline_qty_edit(idx=0) is True
            pos._qty_editor.delete(0, "end")
            pos._qty_editor.insert(0, "6")
            assert pos._close_qty_editor(commit=True, refocus_scanner=False) is True
            assert pos.cart[0]["qty"] == 6.0

        # 6. Isi 0 menghapus item & menyiapkan Undo
        assert pos._set_cart_qty(0, "0") is True
        assert all(i["product_id"] != 11 for i in pos.cart)
        assert pos.last_removed_cart_item is not None

        pos.destroy()
        for w in root.winfo_children():
            w.destroy()


