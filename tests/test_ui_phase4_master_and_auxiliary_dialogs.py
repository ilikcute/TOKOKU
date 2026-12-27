import pytest
import tkinter as tk
import customtkinter as ctk
from unittest.mock import MagicMock, patch

from desktop.views.modal_helper import StandardModal, ScrollableCardFrame
from desktop.views.master_product_view import MasterProductView
from desktop.views.master_promo_view import MasterPromoView
from desktop.views.master_customer_view import MasterCustomerView
from desktop.views.store_profile_dialog import StoreProfileDialog
from desktop.views.telegram_config_dialog import TelegramConfigDialog
from desktop.views.station_config_dialog import StationConfigDialog
from desktop.views.rbac_dialog import RolePermissionDialog, UserFormDialog, RBACDialog
from desktop.views.database_config_dialog import DatabaseConfigDialog
from desktop.views.pricetag_view import PriceTagPrintPreviewDialog, AddPriceTagQueueDialog
from desktop.views.receipt_template_dialog import ReceiptTemplateDialog
from desktop.views.receipt_dialog import ReceiptDialog
from desktop.views.recalculation_dialog import InventoryRecalculationDialog
from desktop.views.payment_dialog import PaymentDialog
from desktop.views.activation_dialog import ActivationDialog
from desktop.views.shift_view import ShiftView
from desktop.views.standby_dialog import StandbyDialog

@pytest.fixture(scope="module")
def root_tk():
    try:
        r = tk.Tk()
        r.withdraw()
        yield r
        r.destroy()
    except Exception:
        yield None


def test_master_product_dialogs_structure(root_tk):
    if not root_tk:
        pytest.skip("No graphical display available")

    app_mock = MagicMock()
    view = MasterProductView(root_tk, app_mock)

    # Verify zebra striping tags configured on tree
    tags = view.tree.tag_configure("evenrow")
    assert tags is not None
    tags_odd = view.tree.tag_configure("oddrow")
    assert tags_odd is not None

    view.destroy()


def test_master_product_edit_dialog_color_primary(root_tk):
    if not root_tk:
        pytest.skip("No graphical display available")

    app_mock = MagicMock()
    with patch("desktop.views.master_product_view.api_client") as mock_api:
        mock_api.token = "test-token"
        mock_api.get_units.return_value = [{"id": 1, "code": "PCS", "name": "Pieces"}]
        mock_api.get_suppliers.return_value = [{"id": 1, "name": "Supplier Utama"}]
        view = MasterProductView(root_tk, app_mock)
        view.categories = [{"id": 1, "name": "Makanan"}]
        view.racks = [{"id": 1, "code": "R-01", "name": "Rak Depan"}]

        sample_prod = {
            "id": 101,
            "sku": "12345678",
            "barcode": "8991234567890",
            "name": "Produk Uji Coba",
            "category_id": 1,
            "rack_id": 1,
            "supplier_id": 1,
            "unit": "PCS",
            "buy_price": 5000,
            "sell_price": 7500,
            "min_stock": 5,
            "max_stock": 100,
            "units": []
        }
        # This renders line 942 with COLOR_PRIMARY without NameError
        view.open_edit_product_dialog(sample_prod)
        view.destroy()


def test_master_promo_dialogs_structure(root_tk):
    if not root_tk:
        pytest.skip("No graphical display available")

    app_mock = MagicMock()
    with patch("desktop.views.master_promo_view.api_client") as mock_api:
        mock_api.token = "test-token"
        mock_api.get_promotions.return_value = []
        mock_api.get_products.return_value = []
        mock_api.get_categories.return_value = []
        view = MasterPromoView(root_tk, app_mock)

        tags = view.tree.tag_configure("evenrow")
        assert tags is not None

        view.destroy()


def test_master_promo_product_dropdown_reactive_population(root_tk):
    """Memverifikasi dropdown produk terisi otomatis secara reaktif tanpa harus membuka form 2 kali."""
    if not root_tk:
        pytest.skip("No graphical display available")

    app_mock = MagicMock()
    with patch("desktop.views.master_promo_view.api_client") as mock_api:
        mock_api.token = "test-token"
        mock_api.get_promotions.return_value = []
        mock_api.get_all_products.return_value = [
            {"id": 101, "name": "Minyak Goreng 2L", "barcode": "89912345", "sell_price": 28000, "category_id": 1}
        ]
        mock_api.get_categories.return_value = [
            {"id": 1, "name": "Minyak & Sembako"}
        ]

        view = MasterPromoView(root_tk, app_mock)
        # Buka dialog dengan data metadata awal kosong
        view.products = []
        view.categories = []

        with patch("desktop.views.master_promo_view.StandardModal.close_modal"):
            view._open_promo_form_dialog(promo=None)
            dialogs = [w for w in view.winfo_children() if isinstance(w, StandardModal)]
            assert len(dialogs) > 0
            dlg = dialogs[-1]

            # Simulasikan hasil fetch metadata selesai dan panggil callback
            prods = [
                {"id": 101, "name": "Minyak Goreng 2L", "barcode": "89912345", "sell_price": 28000, "category_id": 1}
            ]
            cats = [{"id": 1, "name": "Minyak & Sembako"}]
            view.products = prods
            view.categories = cats

            for cb in list(view._metadata_callbacks):
                cb(prods, cats)
            root_tk.update()

            # Verifikasi combobox produk terisi otomatis (mendukung layout 2-kolom label-di-atas)
            def _walk(widget):
                for ch in widget.winfo_children():
                    yield ch
                    yield from _walk(ch)

            found_product_combo = False
            for child in dlg.card_container.winfo_children():
                kids = child.winfo_children()
                for idx, sub in enumerate(kids):
                    if isinstance(sub, tk.Label) and "1. Informasi" in sub.cget("text") and idx + 1 < len(kids):
                        sec1 = kids[idx + 1]
                        for w in _walk(sec1):
                            if isinstance(w, tk.ttk.Combobox):
                                vals = list(w["values"])
                                if any("Minyak Goreng 2L" in v for v in vals):
                                    found_product_combo = True
                                    assert len(vals) > 1

            assert found_product_combo is True
            dlg.destroy()

        view.destroy()
    if not root_tk:
        pytest.skip("No graphical display available")

    app_mock = MagicMock()
    view = MasterCustomerView(root_tk, app_mock)

    tags = view.tree.tag_configure("evenrow")
    assert tags is not None

    view.destroy()


def test_auxiliary_dialogs_inherit_standard_modal():
    """Verify that all auxiliary dialogs cleanly inherit from StandardModal."""
    assert issubclass(StoreProfileDialog, StandardModal)
    assert issubclass(TelegramConfigDialog, StandardModal)
    assert issubclass(StationConfigDialog, StandardModal)
    assert issubclass(RolePermissionDialog, StandardModal)
    assert issubclass(UserFormDialog, StandardModal)
    assert issubclass(RBACDialog, StandardModal)
    assert issubclass(DatabaseConfigDialog, StandardModal)
    assert issubclass(PriceTagPrintPreviewDialog, StandardModal)
    assert issubclass(AddPriceTagQueueDialog, StandardModal)
    assert issubclass(ReceiptTemplateDialog, StandardModal)
    assert issubclass(ReceiptDialog, StandardModal)
    assert issubclass(InventoryRecalculationDialog, StandardModal)
    assert issubclass(PaymentDialog, StandardModal)
    assert issubclass(ActivationDialog, StandardModal)


def test_instantiate_dialogs_with_standard_modal_contract(root_tk):
    if not root_tk:
        pytest.skip("No graphical display available")

    # 1. StoreProfileDialog
    admin_user = {"id": 1, "username": "admin", "role": "Admin"}
    with patch("desktop.views.store_profile_dialog.api_client") as mock_api, \
         patch("tkinter.messagebox.showwarning"), patch("tkinter.messagebox.showinfo"):
        mock_api.get_stores.return_value = []
        mock_api.get_store_profile.return_value = {"name": "Toko Tes"}
        dlg = StoreProfileDialog(root_tk, current_user=admin_user)
        assert hasattr(dlg, "card_container")
        assert hasattr(dlg, "bottom_bar")
        dlg.destroy()

    # 2. DatabaseConfigDialog (Anti-Clipping & Scrollable Overflow)
    with patch("desktop.views.database_config_dialog.api_client") as mock_db_api:
        mock_db_api.token = "test-token"
        mock_db_api.get_sync_status.return_value = {"is_offline_mode": False, "mysql_connected": True}
        dlg_db = DatabaseConfigDialog(root_tk)
        assert hasattr(dlg_db, "card_container")
        assert hasattr(dlg_db, "bottom_bar")
        assert isinstance(dlg_db.card_container, ScrollableCardFrame)
        assert hasattr(dlg_db, "btn_mirror_sync")
        assert hasattr(dlg_db, "btn_upload_trxs")
        assert dlg_db.grid_mysql.grid_columnconfigure(0)["minsize"] >= 160
        dlg_db.destroy()

    # 3. UserFormDialog
    dlg_u = UserFormDialog(root_tk)
    assert hasattr(dlg_u, "card_container")
    assert hasattr(dlg_u, "bottom_bar")
    dlg_u.destroy()

    # 4. AddPriceTagQueueDialog
    dlg_pt = AddPriceTagQueueDialog(root_tk, products=[{"id": 1, "name": "Beras", "sell_price": 10000}], on_success=lambda: None)
    assert hasattr(dlg_pt, "card_container")
    assert hasattr(dlg_pt, "bottom_bar")
    dlg_pt.destroy()

    # 5. ReceiptTemplateDialog
    dlg_rt = ReceiptTemplateDialog(root_tk)
    assert hasattr(dlg_rt, "card_container")
    assert hasattr(dlg_rt, "bottom_bar")
    dlg_rt.destroy()

    # 6. ReceiptDialog
    dlg_r = ReceiptDialog(root_tk, "Nota", "Test Receipt")
    assert hasattr(dlg_r, "card_container")
    assert hasattr(dlg_r, "bottom_bar")
    dlg_r.destroy()

    # 7. InventoryRecalculationDialog
    with patch("desktop.views.recalculation_dialog.api_client") as mock_recalc_api:
        mock_recalc_api.get_stores.return_value = [{"id": 1, "name": "Toko Utama"}]
        dlg_recalc = InventoryRecalculationDialog(root_tk)
        assert hasattr(dlg_recalc, "card_container")
        assert hasattr(dlg_recalc, "bottom_bar")
        dlg_recalc.destroy()

    # 8. PaymentDialog
    dlg_pay = PaymentDialog(root_tk, 50000, lambda m, a: None)
    assert hasattr(dlg_pay, "card_container")
    assert hasattr(dlg_pay, "bottom_bar")
    dlg_pay.destroy()


def test_attach_focus_lifecycle_and_set_entry_state(root_tk):
    """Test that attach_focus_lifecycle and set_entry_state work safely without TclError on standard Tkinter Entry"""
    if not root_tk:
        pytest.skip("No graphical display available")

    from desktop.styles import attach_focus_lifecycle, set_entry_state
    import tkinter as tk

    ent = tk.Entry(root_tk)
    ent.pack()

    attach_focus_lifecycle(ent)
    
    # Simulate FocusIn and FocusOut events
    ent.event_generate("<FocusIn>")
    root_tk.update_idletasks()

    ent.event_generate("<FocusOut>")
    root_tk.update_idletasks()

    # Test set_entry_state in all variants
    set_entry_state(ent, "error", error_msg="Test error")
    ent.event_generate("<FocusIn>")
    root_tk.update_idletasks()

    ent.event_generate("<FocusOut>")
    root_tk.update_idletasks()

    set_entry_state(ent, "disabled")
    set_entry_state(ent, "readonly")
    set_entry_state(ent, "normal")

    ent.destroy()


def test_inventory_recalculation_dialog_error_handling_closure(root_tk):
    """Test that InventoryRecalculationDialog handles API errors in worker thread without NameError closure issues"""
    if not root_tk:
        pytest.skip("No graphical display available")

    with patch("desktop.views.recalculation_dialog.api_client") as mock_recalc_api, \
         patch("desktop.views.recalculation_dialog.messagebox.showerror") as mock_err_box, \
         patch("desktop.views.recalculation_dialog.messagebox.askyesno", return_value=True):
        
        mock_recalc_api.get_stores.return_value = [{"id": 1, "name": "Toko Utama"}]
        dlg = InventoryRecalculationDialog(root_tk)
        dlg.update_idletasks()

        # Direct test of _on_error to verify clean error state setting and logging
        dlg._on_error("Database Connection Timeout")
        assert dlg.kpi_box_status.cget("text") == "GAGAL"
        assert mock_err_box.called
        dlg.destroy()


def test_master_promo_product_search_by_name_sku_barcode_code(root_tk):
    """Test product dropdown search functionality in promo dialog based on name, barcode, sku, and code."""
    if not root_tk:
        pytest.skip("No graphical display available")

    app_mock = MagicMock()
    with patch("desktop.views.master_promo_view.api_client") as mock_api:
        mock_api.token = "test-token"
        mock_api.get_promotions.return_value = []
        sample_products = [
            {"id": 101, "name": "Kecap Manis Bango 550ml", "barcode": "8991001", "sku": "SKU-KCP-01", "code": "PRD-KCP", "sell_price": 24000, "category_id": 1},
            {"id": 102, "name": "Minyak Goreng Bimoli 2L", "barcode": "8992002", "sku": "SKU-MYK-02", "code": "PRD-MYK", "sell_price": 36000, "category_id": 1},
            {"id": 103, "name": "Indomie Goreng Spesial", "barcode": "8993003", "sku": "SKU-IND-03", "code": "PRD-IND", "sell_price": 3500, "category_id": 2},
        ]
        mock_api.get_all_products.return_value = sample_products
        mock_api.get_categories.return_value = [
            {"id": 1, "name": "Sembako"},
            {"id": 2, "name": "Mie Instan"},
        ]

        view = MasterPromoView(root_tk, app_mock)
        view.products = sample_products
        view.categories = mock_api.get_categories.return_value

        with patch("desktop.views.master_promo_view.StandardModal.close_modal"):
            view._open_promo_form_dialog(promo=None)
            dialogs = [w for w in view.winfo_children() if isinstance(w, StandardModal)]
            assert len(dialogs) > 0
            dlg = dialogs[-1]

            # Find widgets in card1 (section 1 kini flat Frame)
            card1 = None
            for child in dlg.card_container.winfo_children():
                kids = child.winfo_children()
                for idx, sub in enumerate(kids):
                    if isinstance(sub, tk.Label) and "1. Informasi" in sub.cget("text") and idx + 1 < len(kids):
                        card1 = kids[idx + 1]
                        break

            assert card1 is not None

            # Locate search entry, clear button, and combobox (2-col label-above cell frames)
            def _walk(widget):
                for ch in widget.winfo_children():
                    yield ch
                    yield from _walk(ch)

            ent_search_prod = None
            btn_clear_prod = None
            cb_product = None

            for w in card1.winfo_children():
                gi = w.grid_info()
                if gi.get("row") == 2 and gi.get("column") == 0:
                    for sub_w in _walk(w):
                        if type(sub_w) is tk.Entry:
                            ent_search_prod = sub_w
                        elif isinstance(sub_w, tk.Button):
                            btn_clear_prod = sub_w
                elif gi.get("row") == 2 and gi.get("column") == 1:
                    for sub_w in _walk(w):
                        if isinstance(sub_w, tk.ttk.Combobox):
                            cb_product = sub_w

            assert ent_search_prod is not None
            assert btn_clear_prod is not None
            assert cb_product is not None

            # Initially should contain all 3 products (+ placeholder)
            assert len(cb_product["values"]) == 4

            # 1. Search by Name ("bango")
            ent_search_prod.delete(0, "end")
            ent_search_prod.insert(0, "bango")
            ent_search_prod._trigger_search(auto_select=True)
            dlg.update()

            assert any("Kecap Manis Bango" in v for v in cb_product["values"])
            assert not any("Indomie" in v for v in cb_product["values"])
            # On auto_select, it should auto-select the match
            assert "Kecap Manis Bango" in cb_product.get()

            # 2. Search by Barcode ("8993003" for Indomie)
            ent_search_prod.delete(0, "end")
            ent_search_prod.insert(0, "8993003")
            ent_search_prod._trigger_search(auto_select=True)
            dlg.update()
            assert "Indomie Goreng Spesial" in cb_product.get()

            # 3. Search by SKU ("SKU-MYK-02" for Minyak)
            ent_search_prod.delete(0, "end")
            ent_search_prod.insert(0, "SKU-MYK-02")
            ent_search_prod._trigger_search(auto_select=True)
            dlg.update()
            assert "Minyak Goreng Bimoli" in cb_product.get()

            # 4. Search by Code ("PRD-KCP" for Kecap)
            ent_search_prod.delete(0, "end")
            ent_search_prod.insert(0, "PRD-KCP")
            ent_search_prod._trigger_search(auto_select=True)
            dlg.update()
            assert "Kecap Manis Bango" in cb_product.get()

            # 5. Clear button should restore all products
            btn_clear_prod.invoke()
            dlg.update()
            assert len(cb_product["values"]) == 4

            # 6. Pastikan Filter Kategori / Hadiah sudah ditiadakan & test reward product search di BOGO
            cb_type = None
            cb_reward_prod = None
            ent_search_rew = None
            btn_clear_rew = None

            for w in _walk(card1):
                if isinstance(w, tk.Label):
                    assert "Kategori" not in str(w.cget("text"))
                if isinstance(w, tk.ttk.Combobox):
                    vals = list(w.cget("values") or [])
                    assert not any("Pilih Kategori" in str(v) for v in vals)

            for w in card1.winfo_children():
                gi = w.grid_info()
                r_idx = gi.get("row")
                c_idx = gi.get("column")
                if r_idx == 1:
                    cb_type = next((s for s in _walk(w) if isinstance(s, tk.ttk.Combobox)), cb_type)
                elif r_idx == 3 and c_idx == 0:
                    for inner_w in _walk(w):
                        if type(inner_w) is tk.Entry:
                            ent_search_rew = inner_w
                        elif isinstance(inner_w, tk.Button):
                            btn_clear_rew = inner_w
                elif r_idx == 3 and c_idx == 1:
                    cb_reward_prod = next((s for s in _walk(w) if isinstance(s, tk.ttk.Combobox)), cb_reward_prod)

            assert cb_type is not None
            assert cb_reward_prod is not None
            assert ent_search_rew is not None
            assert btn_clear_rew is not None

            # Switch type to BOGO
            cb_type.current(1)
            # Find and call sync handler
            for cmd in cb_type.bind("<<ComboboxSelected>>").split():
                pass
            cb_type.event_generate("<<ComboboxSelected>>")
            dlg.update()

            assert str(cb_reward_prod.cget("state")) == "readonly"
            assert str(ent_search_rew.cget("state")) == "normal"

            # Search reward by barcode
            ent_search_rew.delete(0, "end")
            ent_search_rew.insert(0, "8993003")
            ent_search_rew._trigger_search(auto_select=True)
            dlg.update()
            assert "Indomie Goreng Spesial" in cb_reward_prod.get()

            # Clear reward search
            btn_clear_rew.invoke()
            dlg.update()
            assert len(cb_reward_prod["values"]) >= 3

            dlg.destroy()
        view.destroy()


def test_master_promo_bogo_scan_target_keeps_reward_empty(root_tk):
    """Scan barcode produk target di Beli X Gratis Y tidak boleh mengisi Item Hadiah atau memicu simulasi rugi prematur."""
    if not root_tk:
        pytest.skip("No graphical display available")

    app_mock = MagicMock()
    with patch("desktop.views.master_promo_view.api_client") as mock_api, \
         patch("desktop.views.master_promo_view.run_in_background") as mock_bg:
        mock_api.token = "test-token"
        mock_api.get_promotions.return_value = []
        sample_products = [
            {"id": 26, "name": "EMPENG SILICONE AKACHAN A-38S", "barcode": "8994202003193", "sku": "SKU-26", "code": "PRD-26", "sell_price": 12000, "category_id": 1},
            {"id": 27, "name": "TISU BASAH MINI", "barcode": "8994202009999", "sku": "SKU-27", "code": "PRD-27", "sell_price": 3000, "category_id": 1},
        ]
        mock_api.get_all_products.return_value = sample_products
        mock_api.get_categories.return_value = [{"id": 1, "name": "Bayi"}]
        mock_api.simulate_promotion.return_value = {
            "success": True,
            "items": [{
                "buy_price": 8000, "normal_sell_price": 12000, "normal_margin_pct": 33.3,
                "total_discount_rp": 3000, "final_sell_price": 9000, "new_margin_rp": 2000,
                "new_margin_pct": 16.7, "margin_status": "SAFE",
                "margin_status_label": "MARGIN AMAN", "reward_info": "Beli 1 gratis 1 TISU BASAH MINI"
            }]
        }
        mock_bg.side_effect = lambda task, on_done=None, on_error=None, root=None: on_done(task()) if on_done else task()

        view = MasterPromoView(root_tk, app_mock)
        view.products = sample_products
        view.categories = [{"id": 1, "name": "Bayi"}]

        with patch("desktop.views.master_promo_view.StandardModal.close_modal"):
            view._open_promo_form_dialog(promo=None)
            dlg = [w for w in view.winfo_children() if isinstance(w, StandardModal)][-1]
            assert isinstance(dlg.card_container, ScrollableCardFrame)

            cards = {}
            for child in dlg.card_container.winfo_children():
                kids = child.winfo_children()
                for idx, sub in enumerate(kids):
                    if isinstance(sub, tk.Label) and idx + 1 < len(kids) and isinstance(kids[idx + 1], tk.Frame):
                        cards[sub.cget("text").strip()] = kids[idx + 1]

            card1 = next(v for k, v in cards.items() if "1. Informasi" in k)
            card4 = next(v for k, v in cards.items() if "4. Simulator" in k)
            lbl_sim_status = next(w for w in card4.winfo_children() if isinstance(w, tk.Label))

            def _walk(widget):
                for ch in widget.winfo_children():
                    yield ch
                    yield from _walk(ch)

            cb_type = cb_product = cb_reward_prod = ent_search_prod = ent_search_rew = None
            for w in card1.winfo_children():
                gi = w.grid_info()
                r_idx = gi.get("row")
                c_idx = gi.get("column")
                if r_idx == 1:
                    cb_type = next((s for s in _walk(w) if isinstance(s, tk.ttk.Combobox)), cb_type)
                elif r_idx == 2 and c_idx == 0:
                    ent_search_prod = next((s for s in _walk(w) if type(s) is tk.Entry), ent_search_prod)
                elif r_idx == 2 and c_idx == 1:
                    cb_product = next((s for s in _walk(w) if isinstance(s, tk.ttk.Combobox)), cb_product)
                elif r_idx == 3 and c_idx == 0:
                    ent_search_rew = next((s for s in _walk(w) if type(s) is tk.Entry), ent_search_rew)
                elif r_idx == 3 and c_idx == 1:
                    cb_reward_prod = next((s for s in _walk(w) if isinstance(s, tk.ttk.Combobox)), cb_reward_prod)

            assert list(view.cb_filter_type["values"]) == ["Semua Tipe", "Potongan Langsung", "Beli X Gratis Y"]
            assert list(cb_type["values"]) == ["Potongan Langsung", "Beli X Gratis Y"]
            assert mock_api.simulate_promotion.call_count == 0
            assert "Pilih produk target" in lbl_sim_status.cget("text")

            # Pilih tipe Beli X Gratis Y lalu scan barcode item target
            cb_type.current(1)
            cb_type.event_generate("<<ComboboxSelected>>")
            dlg.update()

            ent_search_prod.delete(0, "end")
            ent_search_prod.insert(0, "8994202003193")
            ent_search_prod._trigger_search(auto_select=True)
            dlg.update()

            assert "EMPENG SILICONE" in cb_product.get()
            assert cb_reward_prod.get() == "-- Pilih Produk Hadiah --"
            assert "Pilih item hadiah" in lbl_sim_status.cget("text")
            assert mock_api.simulate_promotion.call_count == 0

            # Pilih item hadiah berbeda -> barulah simulasi dijalankan
            ent_search_rew.delete(0, "end")
            ent_search_rew.insert(0, "8994202009999")
            ent_search_rew._trigger_search(auto_select=True)
            dlg.update()

            assert "TISU BASAH MINI" in cb_reward_prod.get()
            assert mock_api.simulate_promotion.call_count >= 1
            assert "MARGIN AMAN" in lbl_sim_status.cget("text")

            dlg.destroy()

        mock_api.get_promotions.reset_mock()
        view.cb_filter_type.set("Beli X Gratis Y")
        view.load_data()
        mock_api.get_promotions.assert_called_once_with(q=None, promo_type="BUY_X_GET_Y", is_active=None, page=1, limit=25)
        view.destroy()


def test_shift_view_reconcile_dialog_structure(root_tk):
    if not root_tk:
        pytest.skip("No graphical display available")

    app_mock = MagicMock()
    view = ShiftView(root_tk, app_mock)

    dummy_shift = {
        "id": 99,
        "shift_number": 1,
        "register_no": "POS-01",
        "cashier_name": "Kasir Test",
        "expected_cash_drawer": 150000,
        "actual_cash_counted": 150000,
        "reconciliation_note": "Semua cocok"
    }

    # Should open modal cleanly without NameError or AttributeError
    view.open_reconcile_dialog(dummy_shift)

    # Find the opened StandardModal child
    modals = [w for w in view.winfo_children() if isinstance(w, StandardModal)]
    assert len(modals) >= 1
    dlg = modals[-1]

    # Verify buttons are in dlg.bottom_bar
    assert hasattr(dlg, "bottom_bar")
    assert hasattr(dlg, "btn_cancel")
    assert str(dlg.bottom_bar) in str(dlg.btn_cancel)

    # Clean up
    dlg.destroy()

    view.destroy()


def test_standby_dialog_resilience_and_close_guard(root_tk):
    """
    Test StandbyDialog resilience against missing attributes, uninitialized close attempts,
    and verify _on_close_attempt updates lbl_status without raising AttributeError.
    """
    if not root_tk:
        pytest.skip("No graphical display available")

    # 1. Test uninitialized instance close attempt (safety guard)
    bare_dialog = StandbyDialog.__new__(StandbyDialog)
    # Should not raise AttributeError when lbl_status does not exist
    bare_dialog._on_close_attempt()

    # 2. Test full instantiation
    user_info = {
        "username": "kasir_test",
        "full_name": "Kasir Satu",
        "role": "Cashier"
    }
    shift_info = {
        "shift_number": 1,
        "register_no": "POS-01"
    }

    dlg = StandbyDialog(root_tk, current_user=user_info, active_shift=shift_info)
    dlg.update()

    # Verify widget attributes exist and are instantiated
    assert hasattr(dlg, "lbl_status") and dlg.lbl_status is not None
    assert hasattr(dlg, "ent_password") and dlg.ent_password is not None
    assert hasattr(dlg, "btn_unlock") and dlg.btn_unlock is not None
    assert hasattr(dlg, "btn_logout") and dlg.btn_logout is not None

    # Verify close attempt updates lbl_status gracefully without AttributeError
    dlg._on_close_attempt()
    dlg.update()
    assert "Masukkan kata sandi atau klik Logout untuk keluar." in dlg.lbl_status.cget("text")

    # Verify empty password submission shows warning
    dlg.ent_password.delete(0, "end")
    dlg._do_unlock()
    dlg.update()
    assert "tidak boleh kosong" in dlg.lbl_status.cget("text")
    assert dlg.ent_username.get() == "kasir_test"

    # Clean up
    dlg.destroy()


def test_kkso_physical_count_dialog_opens_fullscreen_zoomed(root_tk):
    """Pastikan Lembar Hitung Fisik KKSO terbuka dalam mode maximized (zoomed) tanpa dikecilkan caller."""
    if not root_tk:
        pytest.skip("No graphical display available")
    import inspect
    from desktop.views.inventory_view import InventoryView, KKSOPhysicalCountDialog

    src_open = inspect.getsource(InventoryView.open_active_kkso_count)
    assert "center_window" not in src_open, "open_active_kkso_count tidak boleh mengecilkan modal lagi dengan center_window"

    sample_session = {
        "id": 1,
        "opname_no": "KKSO-20261130-001",
        "opname_type": "FULL_STORE",
        "store_id": 1,
        "status": "IN_PROGRESS",
    }
    with patch("desktop.views.inventory_view.api_client.get_stock_opname_detail", return_value={"items": [], "server_time": None}):
        dlg = KKSOPhysicalCountDialog(root_tk, session_data=sample_session)
        dlg.update()
        assert dlg.wm_state() == "zoomed" or bool(dlg.attributes("-zoomed"))
        dlg.destroy()


def test_kkso_ui_float_format_berita_acara_and_permissions(root_tk):
    """Pastikan Berita Acara, konfirmasi finalisasi float (-2.0 / -1.5), & guard RBAC UI aman."""
    if not root_tk:
        pytest.skip("No graphical display available")
    from desktop.views.inventory_view import generate_berita_acara_text, KKSOReconciliationDialog

    recon_payload = {
        "session": {
            "id": 9,
            "opname_no": "KKSO-FLOAT-001",
            "store_name": "TOKOKU",
            "opname_type": "FULL_STORE",
            "start_time": "2026-11-30T09:00:00",
            "end_time": "2026-11-30T10:00:00",
            "created_by_name": "Kasir",
            "finalized_by_name": "Supervisor",
            "status": "FINALIZED",
        },
        "items": [
            {
                "id": 1,
                "product_name": "Gula Pasir Curah",
                "product_barcode": "8990001",
                "captured_system_stock": 10.5,
                "sales_out_qty": 0.0,
                "received_in_qty": 0.0,
                "adjusted_system_stock": 10.5,
                "physical_qty_display": 4.0,
                "physical_qty_warehouse": 5.0,
                "total_physical_qty": 9.0,
                "difference_qty": -1.5,
                "difference_amount": -22500.0,
                "is_counted": True,
                "is_revised": False,
            }
        ],
        "summary": {
            "total_items": 1,
            "counted_items": 1,
            "uncounted_items": 0,
            "surplus_items": 0,
            "deficit_items": 1,
            "net_difference_qty": -2.0,
            "net_difference_amount": -22500.0,
        },
        "accuracy_analysis": {
            "first_count_accuracy_pct": 0.0,
            "initial_matched_items": 0,
            "revised_items_count": 0,
        },
    }

    ba_text = generate_berita_acara_text(recon_payload, is_final=True)
    assert "-1.5" in ba_text
    assert "-2 Unit" in ba_text

    host = tk.Frame(root_tk)
    host.main_app = MagicMock()
    host.main_app.has_permission = MagicMock(side_effect=lambda p: p != "inventory_opname_finalize")

    with patch("desktop.views.inventory_view.api_client.get_stock_opname_reconciliation", return_value=recon_payload):
        dlg = KKSOReconciliationDialog(host, session_data=recon_payload["session"])
        root_tk.update_idletasks()
        assert str(dlg.btn_finalize.cget("state")) == "disabled"
        dlg.destroy()

    host_admin = tk.Frame(root_tk)
    host_admin.main_app = MagicMock()
    host_admin.main_app.has_permission = MagicMock(return_value=True)
    captured_msgs = []

    with patch("desktop.views.inventory_view.api_client.get_stock_opname_reconciliation", return_value=recon_payload), \
         patch("desktop.views.inventory_view.messagebox.askyesno", side_effect=lambda title, msg, **kw: captured_msgs.append(msg) or False):
        dlg = KKSOReconciliationDialog(host_admin, session_data=recon_payload["session"])
        dlg.recon_data = recon_payload
        dlg._finalize_opname()
        recon_payload["summary"]["net_difference_qty"] = -1.5
        dlg._finalize_opname()
        assert len(captured_msgs) == 2
        assert "-2 Unit" in captured_msgs[0]
        assert "-1.5 Unit" in captured_msgs[1]
        dlg.destroy()


def test_database_config_dialog_ui_tokens_static_audit():
    """Audit statis: nol hex literal, nol tuple font literal, nol LabelFrame, nol relief='solid', nol helper lama, nol emoji."""
    import ast
    import re
    from pathlib import Path

    src = Path("desktop/views/database_config_dialog.py").read_text(encoding="utf-8")

    assert re.search(r"#[0-9a-fA-F]{3,8}\b", src) is None, "Ditemukan warna hex literal"
    assert "LabelFrame" not in src, "Ditemukan LabelFrame"
    assert re.search(r'relief\s*=\s*["\']solid["\']', src) is None, "Ditemukan relief='solid'"
    for banned in ("create_btn_save", "create_btn_success", "create_btn_secondary", "create_btn_dark"):
        assert banned not in src, f"Helper tombol lama masih dipakai: {banned}"
    assert not any(ord(ch) > 0x2600 for ch in src), "Ditemukan karakter emoji"

    tree = ast.parse(src)
    for node in ast.walk(tree):
        if isinstance(node, ast.keyword) and node.arg == "font":
            assert not isinstance(node.value, ast.Tuple), f"Literal font tuple di baris {node.lineno}"


def test_database_config_dialog_open_and_save_without_changes_preserves_data(root_tk, tmp_path, monkeypatch):
    """Membuka DatabaseConfigDialog lalu Simpan tanpa perubahan tidak mengubah isi .env."""
    if not root_tk:
        pytest.skip("No graphical display available")

    from desktop.views import database_config_dialog as dcd

    env_file = tmp_path / ".env"
    env_file.write_text(
        'SECRET_KEY=keep_me\n'
        'DATABASE_URL="mysql+pymysql://kasir%40utama:P%40ss%20123%21@192.168.1.50:3307/tokoku_pos"\n'
        'ALLOW_SQLITE_FALLBACK=false\n',
        encoding="utf-8",
    )
    monkeypatch.setattr(dcd, "ENV_PATH", str(env_file))

    before_cfg = dcd.parse_database_url()
    before_offline = dcd.detect_current_mode()

    def _sync_bg(fn, on_done=None, on_error=None, **_kw):
        try:
            res = fn()
            if on_done:
                on_done(res)
        except Exception as exc:
            if on_error:
                on_error(exc)

    with patch("desktop.views.database_config_dialog.api_client") as mock_api, \
         patch("desktop.views.database_config_dialog.test_mysql_connection", return_value=(True, "OK")), \
         patch("desktop.views.database_config_dialog.run_in_background", side_effect=_sync_bg), \
         patch("tkinter.messagebox.showinfo"):
        mock_api.token = "tok-jwt"
        mock_api.get_sync_status.return_value = {"is_offline_mode": False, "mysql_connected": True}
        dlg = DatabaseConfigDialog(root_tk)
        dlg._do_save()

    assert dcd.parse_database_url() == before_cfg
    assert dcd.detect_current_mode() == before_offline
    assert "SECRET_KEY=keep_me" in env_file.read_text(encoding="utf-8")


def test_database_config_dialog_ui_ux_matrix_resolutions_and_dpi(root_tk):
    """Verifikasi runtime DatabaseConfigDialog pada 1366x768 & 1920x1080 skala 100% & 125%."""
    if not root_tk:
        pytest.skip("No graphical display available")

    from tkinter import ttk
    import desktop.styles as _styles
    from desktop.styles import BG_MODAL_CANVAS, BORDER_CONTROL, FONT_SIZE_BODY, MODAL_MAX_HEIGHT_RATIO
    from desktop.views.button_helper import UIButton

    def _walk(w):
        yield w
        for c in w.winfo_children():
            yield from _walk(c)

    scenarios = [
        (1366, 768, 1.0),
        (1366, 768, 1.25),
        (1920, 1080, 1.0),
        (1920, 1080, 1.25),
    ]

    for sw, sh, dpi in scenarios:
        orig_dpi = _styles.DPI_SCALE
        _styles.DPI_SCALE = dpi
        try:
            with patch("desktop.views.database_config_dialog._get_monitor_for_window", return_value=(0, 0, sw, sh)), \
                 patch.object(tk.Misc, "winfo_screenwidth", return_value=sw), \
                 patch.object(tk.Misc, "winfo_screenheight", return_value=sh), \
                 patch("desktop.views.database_config_dialog.api_client") as mock_api, \
                 patch("desktop.views.database_config_dialog.run_in_background"):
                mock_api.token = "tok-jwt"
                dlg = DatabaseConfigDialog(root_tk)
                try:
                    dlg.update_idletasks()
                    dlg.update()

                    assert getattr(dlg, "header_frame", None) is None
                    assert isinstance(dlg.card_container, ScrollableCardFrame)
                    all_widgets = list(_walk(dlg))
                    assert not any(isinstance(w, tk.LabelFrame) for w in all_widgets)
                    # Maksimal 1 area scroll (hanya card_container)
                    assert sum(isinstance(w, ScrollableCardFrame) for w in all_widgets) == 1

                    max_h = int(sh * MODAL_MAX_HEIGHT_RATIO)
                    assert dlg.winfo_height() <= max_h + 2, (
                        f"({sw}x{sh} @{dpi}) tinggi {dlg.winfo_height()} > 90% ({max_h})"
                    )

                    # Urutan footer: Batal < Tes Koneksi MySQL < Simpan Pengaturan & terlihat penuh
                    assert dlg.btn_cancel.winfo_rootx() < dlg.btn_test.winfo_rootx() < dlg.btn_save.winfo_rootx()
                    dlg_bottom = dlg.winfo_rooty() + dlg.winfo_height()
                    for b in (dlg.btn_cancel, dlg.btn_test, dlg.btn_save):
                        assert b.winfo_rooty() + b.winfo_height() <= dlg_bottom + 2

                    # Tepat 1 tombol primary, 0 tombol success/warning, secondary memakai _border_frame
                    ui_buttons = [w for w in all_widgets if isinstance(w, UIButton)]
                    primaries = [b for b in ui_buttons if b.variant_name == "primary"]
                    assert len(primaries) == 1 and primaries[0] is dlg.btn_save
                    assert not any(b.variant_name in ("success", "warning") for b in ui_buttons)
                    for b in ui_buttons:
                        if b.variant_name == "secondary":
                            assert getattr(b, "_border_frame", None) is not None, f"Tombol '{b.cget('text')}' tanpa _border_frame"
                            assert str(b._border_color).lower() == BORDER_CONTROL.lower()

                    # Input Entry memakai _border_wrap & font -14px terskala
                    expected_px = f"-{round(FONT_SIZE_BODY * dpi)}"
                    mysql_entries = [dlg.ent_host, dlg.ent_port, dlg.ent_database, dlg.ent_user, dlg.ent_password]
                    for ent in [w for w in all_widgets if type(w) is tk.Entry]:
                        assert hasattr(ent, "_border_wrap")
                        assert expected_px in str(ent.cget("font")), f"Font Entry tidak sesuai {expected_px}: {ent.cget('font')}"

                    # Toggle mode offline -> disable inputs & btn_test; kembali online -> normal
                    dlg.mode_var.set("offline")
                    dlg._apply_mode_ui()
                    assert all(str(e.cget("state")) == "disabled" for e in mysql_entries)
                    assert str(dlg.btn_test.cget("state")) == "disabled"

                    dlg.mode_var.set("online")
                    dlg._apply_mode_ui()
                    assert all(str(e.cget("state")) == "normal" for e in mysql_entries)
                    assert str(dlg.btn_test.cget("state")) == "normal"

                    # Style checkbox & radiobutton berlatar BG_MODAL_CANVAS
                    st = ttk.Style(dlg)
                    assert st.lookup("DBConfig.TCheckbutton", "background").lower() == BG_MODAL_CANVAS.lower()
                    assert st.lookup("DBConfig.TRadiobutton", "background").lower() == BG_MODAL_CANVAS.lower()
                finally:
                    dlg.close_modal()
        finally:
            _styles.DPI_SCALE = orig_dpi





