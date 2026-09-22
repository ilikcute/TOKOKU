import time
import inspect
import pytest
import tkinter as tk
from unittest.mock import patch, MagicMock

from desktop.api_client import APIError, api_client
from desktop.views.pos_view import POSView


@pytest.fixture(scope="module")
def root_tk():
    try:
        root = tk.Tk()
        root.withdraw()
        yield root
        root.destroy()
    except Exception:
        yield None


def test_scan_product_timeout_parameter():
    sig = inspect.signature(api_client.scan_product)
    assert "timeout" in sig.parameters
    default_timeout = sig.parameters["timeout"].default
    assert 3.0 <= default_timeout <= 5.0, f"Expected timeout between 3 and 5 seconds, got {default_timeout}"


def test_scan_barcode_connection_error_preserves_input(root_tk):
    if not root_tk:
        pytest.skip("Tkinter display not available")
    mock_app = MagicMock()
    mock_app.active_shift = {"id": 1, "status": "OPEN"}

    with patch.object(POSView, "load_catalog", return_value=None), \
         patch.object(POSView, "load_active_promotions", return_value=None):

        pos = POSView(root_tk, mock_app)
        barcode_input = "8992753000111"
        pos.ent_scan.delete(0, "end")
        pos.ent_scan.insert(0, barcode_input)

        # Simulate network timeout / connection error
        with patch("desktop.views.pos_view.api_client.scan_product", side_effect=APIError("Connection timeout", status_code=504)):
            pos._on_enter_pressed()

            # Wait for background thread and UI pump
            t_end = time.time() + 5.0
            while time.time() < t_end and not (pos.scan_alert_banner.winfo_ismapped() and pos.lbl_scan_alert.cget("text")):
                time.sleep(0.02)
                root_tk.update()

            # Must show server unreachability, NOT "TIDAK DITEMUKAN"
            alert_text = pos.lbl_scan_alert.cget("text")
            assert "Server tidak terjangkau" in alert_text
            assert "TIDAK DITEMUKAN" not in alert_text

            # Input MUST NOT be deleted
            assert pos.ent_scan.get() == barcode_input

        pos.destroy()


def test_scan_barcode_404_preserves_input(root_tk):
    if not root_tk:
        pytest.skip("Tkinter display not available")
    mock_app = MagicMock()
    mock_app.active_shift = {"id": 1, "status": "OPEN"}

    with patch.object(POSView, "load_catalog", return_value=None), \
         patch.object(POSView, "load_active_promotions", return_value=None):

        pos = POSView(root_tk, mock_app)
        barcode_input = "8991234567890"
        pos.ent_scan.delete(0, "end")
        pos.ent_scan.insert(0, barcode_input)

        # Simulate 404 from backend (product truly missing)
        with patch("desktop.views.pos_view.api_client.scan_product", side_effect=APIError("Product not found", status_code=404)):
            pos._on_enter_pressed()

            # Wait for background thread and UI pump
            t_end = time.time() + 5.0
            while time.time() < t_end and not (pos.scan_alert_banner.winfo_ismapped() and pos.lbl_scan_alert.cget("text")):
                time.sleep(0.02)
                root_tk.update()

            alert_text = pos.lbl_scan_alert.cget("text")
            assert "TIDAK DITEMUKAN" in alert_text

            # Input MUST NOT be deleted on 404 either
            assert pos.ent_scan.get() == barcode_input

        pos.destroy()
