import pytest
from datetime import datetime, timezone, timedelta
from unittest.mock import MagicMock, patch

from desktop.locale_id import get_now_wib, get_today_wib, WIB_TZ
from desktop.telegram_notifier import parse_telegram_error


def test_telegram_error_parsing_user_friendly():
    # Technical JSON error (e.g. line 1 column 1)
    raw_err1 = "Expecting value: line 1 column 1 (char 0)"
    friendly1 = parse_telegram_error(raw_err1)
    assert "Respons dari server Telegram tidak valid" in friendly1
    assert "koneksi internet" in friendly1.lower()
    assert "line 1 column 1" not in friendly1

    # Technical encryption key error
    raw_err2 = "TELEGRAM_ENCRYPTION_KEY belum di-set di file .env"
    friendly2 = parse_telegram_error(raw_err2)
    assert "Kunci keamanan enkripsi Telegram" in friendly2
    assert "administrator sistem" in friendly2
    assert "TELEGRAM_ENCRYPTION_KEY belum di-set" not in friendly2

    # Unauthorized / invalid token error
    raw_err3 = "Unauthorized: 401"
    friendly3 = parse_telegram_error(raw_err3)
    assert "token bot" in friendly3.lower()


def test_wib_timezone_consistency():
    now_wib = get_now_wib()
    today_wib = get_today_wib()
    
    # Verify timezone offset is exactly +7 hours (25200 seconds)
    offset = now_wib.utcoffset()
    assert offset == timedelta(hours=7)
    assert now_wib.date() == today_wib

    # Verify that in a simulated UTC environment at 23:30 UTC, WIB date is 1 day ahead
    utc_night = datetime(2026, 9, 20, 23, 30, 0, tzinfo=timezone.utc)
    wib_time = utc_night.astimezone(WIB_TZ)
    assert wib_time.year == 2026
    assert wib_time.month == 9
    assert wib_time.day == 21
    assert wib_time.hour == 6
    assert wib_time.minute == 30


def test_stock_card_presets_disable_without_selection():
    try:
        import tkinter as tk
        root = tk.Tk()
        root.withdraw()
    except Exception:
        pytest.skip("No graphical display available")

    try:
        from desktop.views.report_stock_card_view import ReportStockCardView
        app_mock = MagicMock()
        with patch("desktop.views.report_stock_card_view.api_client"):
            view = ReportStockCardView(root, app_mock)
            
            # Before product is selected, query and preset buttons must be disabled
            assert view.btn_query.cget("state") == "disabled"
            for b in view.preset_btns:
                assert b.cget("state") == "disabled"
            assert view.btn_export_excel.cget("state") == "disabled"
            assert view.btn_export_csv.cget("state") == "disabled"

            # Select a product
            view.selected_product = {"id": 1, "name": "Test Prod", "barcode": "123"}
            view._update_action_buttons_state()

            # Now buttons should be normal
            assert view.btn_query.cget("state") == "normal"
            for b in view.preset_btns:
                assert b.cget("state") == "normal"
            assert view.btn_export_excel.cget("state") == "normal"
            assert view.btn_export_csv.cget("state") == "normal"

            view.destroy()
    finally:
        root.destroy()


def test_eod_view_has_datepicker():
    try:
        import tkinter as tk
        root = tk.Tk()
        root.withdraw()
    except Exception:
        pytest.skip("No graphical display available")

    try:
        from desktop.views.eod_view import EODView
        app_mock = MagicMock()
        with patch("desktop.views.eod_view.api_client"):
            view = EODView(root, app_mock)
            assert hasattr(view, "btn_eod_cal")
            assert hasattr(view, "ent_eod_date")
            view.destroy()
    finally:
        root.destroy()


def test_master_product_edit_dialog_prod_id_defined():
    try:
        import tkinter as tk
        root = tk.Tk()
        root.withdraw()
    except Exception:
        pytest.skip("No graphical display available")

    try:
        from desktop.views.master_product_view import MasterProductView
        app_mock = MagicMock()
        with patch("desktop.views.master_product_view.api_client") as mock_api:
            mock_api.token = "test-token"
            mock_api.get_units.return_value = [{"id": 1, "code": "PCS", "name": "Pieces"}]
            mock_api.get_suppliers.return_value = [{"id": 1, "name": "Supplier Utama"}]
            mock_api.update_product.return_value = {"status": "ok"}
            view = MasterProductView(root, app_mock)
            view.categories = [{"id": 1, "name": "Makanan"}]
            view.racks = [{"id": 1, "code": "R-01", "name": "Rak Depan"}]

            sample_prod = {
                "id": 99,
                "sku": "SKU99",
                "barcode": "899999999",
                "name": "Produk 99",
                "category_id": 1,
                "unit": "PCS",
                "buy_price": 1000,
                "sell_price": 2000,
            }
            # Open the dialog
            view._open_edit_product_dialog_ui(sample_prod)
            view.destroy()
    finally:
        root.destroy()
