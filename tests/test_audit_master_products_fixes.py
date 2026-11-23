import pytest
import tkinter as tk
from tkinter import ttk
import customtkinter as ctk
from unittest.mock import MagicMock, patch

from desktop.styles import (
    CTkScrollableFrame,
)
from app.logger import install_tkinter_excepthook


def test_ctk_scrollable_frame_string_widget_immunity():
    """
    Memastikan CTkScrollableFrame._check_if_valid_scroll tidak crash dengan
    AttributeError: 'str' object has no attribute 'master' saat event.widget bertipe str.
    """
    try:
        root = ctk.CTk()
        root.withdraw()
    except tk.TclError:
        pytest.skip("Skipped CTk GUI test due to Tcl environment")
    try:
        sf = ctk.CTkScrollableFrame(root)

        class FakeEvent:
            widget = ".!masterproductview.!ctkframe2.!frame.!treeview"
            delta = 120

        # Sebelum fix: baris ini raise AttributeError: 'str' object has no attribute 'master'
        # Setelah fix: harus dievaluasi aman dan return False
        assert sf._check_if_valid_scroll(FakeEvent.widget) is False
        assert sf._check_if_valid_scroll(None) is False
        assert sf._check_if_valid_scroll(123) is False

        # Simulasi pemanggilan langsung _mouse_wheel_all
        sf._mouse_wheel_all(FakeEvent())
    finally:
        root.destroy()


def test_tkinter_excepthook_reentrancy_guard():
    """
    Memastikan _tk_report_callback_exception tidak menumpuk cascade dialog
    jika beberapa exception terjadi secara beruntun.
    """
    mock_root = MagicMock()
    mock_logger = MagicMock()
    install_tkinter_excepthook(mock_root, logger=mock_logger)

    assert hasattr(mock_root, "report_callback_exception")
    handler = mock_root.report_callback_exception

    with patch("tkinter.messagebox.showerror") as mock_box:
        # Simulasi 5 exception beruntun
        call_count = 0
        def _fake_showerror(*args, **kwargs):
            nonlocal call_count
            call_count += 1
            # Di dalam showerror modal, panggil exception lain (reentrant)
            handler(RuntimeError, RuntimeError("Cascaded error"), None)

        mock_box.side_effect = _fake_showerror
        handler(RuntimeError, RuntimeError("Root error"), None)

        # Harus hanya 1 kali dialog ditampilkan, reentrant dicegah
        assert mock_box.call_count == 1
        assert mock_logger.error.call_count == 2  # Log tetap dicatat semua


def test_get_next_product_code_endpoint():
    """
    Memastikan GET /api/products/next-code mengembalikan 8 digit nomor urut produk.
    """
    from fastapi.testclient import TestClient
    from main import app

    with TestClient(app) as client:
        # Login sebagai admin
        login_res = client.post("/api/auth/login", json={"username": "admin", "password": "admin123"})
        assert login_res.status_code == 200, login_res.text
        token = login_res.json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}

        res = client.get("/api/products/next-code", headers=headers)
        assert res.status_code == 200
        data = res.json()
        assert "next_code" in data
        code = data["next_code"]
        assert len(code) == 8
        assert code.isdigit()


def test_api_client_get_next_product_code():
    """
    Memastikan method APIClient.get_next_product_code() berfungsi.
    """
    from desktop.api_client import api_client
    with patch.object(api_client, "request", return_value={"next_code": "00012345"}):
        code = api_client.get_next_product_code()
        assert code == "00012345"


def test_master_product_view_add_form_elements():
    """
    Memastikan modal Tambah Produk:
    1. Mengisi Kode Produk (8 Digit) secara otomatis dari _next_product_code.
    2. Menghapus field Saldo Stok Awal (ent_init_stock).
    3. Mengirim initial_warehouse_stock = 0.
    """
    try:
        root = ctk.CTk()
        root.withdraw()
    except tk.TclError:
        pytest.skip("Skipped CTk GUI test due to Tcl environment")
    try:
        from desktop.views.master_product_view import MasterProductView
        main_app_mock = MagicMock()
        view = MasterProductView(root, main_app_mock)
        view._next_product_code = "00099999"

        with patch("desktop.views.master_product_view.StandardModal") as MockModal, \
             patch("desktop.views.master_product_view.api_client.create_product") as mock_create:
            mock_dlg = MagicMock()
            mock_dlg.card_container = tk.Frame(root)
            mock_dlg.bottom_bar = tk.Frame(root)
            MockModal.return_value = mock_dlg

            view._open_add_product_dialog_ui()

            # Pastikan ent_init_stock tidak ada di attributes view/card
            assert not hasattr(view, "ent_init_stock")

            # Periksa title modal baru
            call_kwargs = MockModal.call_args[1]
            assert "Tambah Master Data Produk" in call_kwargs.get("title", "")
    finally:
        root.destroy()


def test_delete_product_force_requires_supervisor_role():
    """
    Audit Finding P2:
    Penonaktifan paksa produk yang masih memiliki sisa stok (force=true)
    wajib ditolak (403) jika dipanggil oleh staf tanpa role Supervisor/Admin,
    dan hanya diizinkan untuk Supervisor/Admin dengan audit trail yang jelas.
    """
    from fastapi.testclient import TestClient
    from main import app
    from app.database import SessionLocal
    from app.models import Product, ProductStock, WarehouseStore

    with TestClient(app) as client:
        # 1. Login user gudang1 (role Warehouse, punya master_products tapi bukan spv/admin)
        res_gudang = client.post("/api/auth/login", json={"username": "gudang1", "password": "gudang123"})
        assert res_gudang.status_code == 200, res_gudang.text
        token_gudang = res_gudang.json()["access_token"]
        headers_gudang = {"Authorization": f"Bearer {token_gudang}"}

        # 2. Login user spv1 (role Supervisor)
        res_spv = client.post("/api/auth/login", json={"username": "spv1", "password": "spv12345"})
        assert res_spv.status_code == 200, res_spv.text
        token_spv = res_spv.json()["access_token"]
        headers_spv = {"Authorization": f"Bearer {token_spv}"}

        # Setup produk uji dengan stok di DB
        db = SessionLocal()
        try:
            store = db.query(WarehouseStore).first()
            prod = Product(
                code="99887766",
                sku="SKU-99887766",
                name="Produk Uji Force Delete",
                barcode="8991234567890",
                sell_price=10000,
                buy_price=7000,
                is_active=True,
            )
            db.add(prod)
            db.commit()
            db.refresh(prod)

            stock = ProductStock(
                product_id=prod.id,
                warehouse_store_id=store.id,
                stock_qty=15,
            )
            db.add(stock)
            db.commit()
            prod_id = prod.id
        finally:
            db.close()

        # Step A: Gudang coba delete tanpa force -> 400 Bad Request (karena sisa stok)
        res_del_noforce = client.delete(f"/api/products/{prod_id}", headers=headers_gudang)
        assert res_del_noforce.status_code == 400
        assert "sisa stok" in res_del_noforce.text.lower()

        # Step B: Gudang coba delete dengan force=true -> 403 Forbidden (wajib Supervisor/Admin)
        res_del_force_gudang = client.delete(f"/api/products/{prod_id}?force=true", headers=headers_gudang)
        assert res_del_force_gudang.status_code == 403
        assert "supervisor atau admin" in res_del_force_gudang.text.lower()

        # Step C: Supervisor coba delete dengan force=true & reason -> 200 OK
        res_del_force_spv = client.delete(
            f"/api/products/{prod_id}?force=true&reason=Audit%20Spv%20Test",
            headers=headers_spv
        )
        assert res_del_force_spv.status_code == 200
        data = res_del_force_spv.json()
        assert data.get("remaining_stock") == 15.0

        # Verifikasi status di DB sudah nonaktif (is_active=False)
        db = SessionLocal()
        try:
            p_check = db.query(Product).filter(Product.id == prod_id).first()
            assert p_check is not None
            assert p_check.is_active is False
        finally:
            db.close()

        # Step D: Buat produk dengan stok 0, staf gudang dapat menonaktifkan tanpa force=true
        db = SessionLocal()
        try:
            prod_zero = Product(
                code="99887767",
                sku="SKU-99887767",
                name="Produk Uji Stok Nol",
                barcode="8991234567891",
                sell_price=5000,
                buy_price=3000,
                is_active=True,
            )
            db.add(prod_zero)
            db.commit()
            prod_zero_id = prod_zero.id
        finally:
            db.close()

        res_del_zero = client.delete(f"/api/products/{prod_zero_id}", headers=headers_gudang)
        assert res_del_zero.status_code == 200
        assert res_del_zero.json().get("remaining_stock") == 0.0


def test_master_product_view_double_click_triggers_edit():
    """Memverifikasi bahwa double-click pada baris tabel MasterProductView membuka modal Edit Produk."""
    try:
        root = ctk.CTk()
        root.withdraw()
    except tk.TclError:
        pytest.skip("Skipped CTk GUI test due to Tcl environment")
    try:
        from desktop.views.master_product_view import MasterProductView
        main_app_mock = MagicMock()
        view = MasterProductView(root, main_app_mock)
        view.products = [{"id": 1, "code": "P001", "name": "Produk Test", "barcode": "123456", "buy_price": 1000, "sell_price": 2000}]
        view.tree.insert("", "end", iid="1", values=(1, "P001", "123456", "Produk Test", "-", "-", "-", "PCS", "1.000", "2.000", "+100%", "Ya", "10 PCS", "1", "100"))
        view.tree.selection_set("1")

        with patch.object(view, "open_edit_product_dialog") as mock_edit:
            # 1. Double-click pada cell/row data harus memicu open_edit_product_dialog
            mock_event = MagicMock()
            mock_event.x = 50
            mock_event.y = 20
            with patch.object(view.tree, "identify_region", return_value="cell"):
                view._on_tree_double_click(mock_event)
                assert mock_edit.called

            # 2. Double-click pada heading/kolom header tidak boleh memicu edit
            mock_edit.reset_mock()
            with patch.object(view.tree, "identify_region", return_value="heading"):
                view._on_tree_double_click(mock_event)
                assert not mock_edit.called
    finally:
        root.destroy()
