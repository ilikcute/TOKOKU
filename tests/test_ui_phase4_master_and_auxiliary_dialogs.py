import pytest
import tkinter as tk
from unittest.mock import MagicMock, patch

from desktop.views.modal_helper import StandardModal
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


def test_master_customer_dialogs_structure(root_tk):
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

    # 2. DatabaseConfigDialog
    with patch("desktop.views.database_config_dialog.api_client") as mock_db_api:
        mock_db_api.token = "test-token"
        mock_db_api.get_sync_status.return_value = {"is_offline_mode": False, "mysql_connected": True}
        dlg_db = DatabaseConfigDialog(root_tk)
        assert hasattr(dlg_db, "card_container")
        assert hasattr(dlg_db, "bottom_bar")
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

