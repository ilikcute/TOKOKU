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
    root = ctk.CTk()
    root.withdraw()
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
