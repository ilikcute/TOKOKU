import pytest
import tkinter as tk
from unittest.mock import patch, MagicMock
from desktop.views.pos_view import POSView
from desktop.thermal_printer import (
    print_receipt_silent, ESC_INIT, GS_CUT_FULL, ESC_DRAWER_KICK
)


def get_tk_root():
    try:
        root = tk.Tk()
        root.withdraw()
        return root
    except Exception:
        pytest.skip("Tkinter display not available")


def test_thermal_printer_silent_direct_print_bytes():
    dummy_text = "EMS SOFT\nNo. Trx : TRX-123\nTotal : Rp 50.000\n"

    with patch("desktop.thermal_printer.send_raw_to_printer") as mock_send, \
         patch("desktop.thermal_printer.get_installed_windows_printers", return_value=["POS-58 USB Thermal Printer"]), \
         patch("desktop.thermal_printer.get_default_windows_printer", return_value="POS-58 USB Thermal Printer"):

        mock_send.return_value = (True, "OK")

        success, msg = print_receipt_silent(dummy_text, printer_name="POS-58 USB Thermal Printer", open_drawer=True, auto_cut=True)
        assert success is True
        assert mock_send.called

        args = mock_send.call_args[0]
        target_name = args[0]
        raw_bytes = args[1]

        assert target_name == "POS-58 USB Thermal Printer"
        # Check ESC/POS byte sequence
        assert raw_bytes.startswith(ESC_INIT)
        assert ESC_DRAWER_KICK in raw_bytes
        assert GS_CUT_FULL in raw_bytes
        assert b"EMS SOFT" in raw_bytes


def test_pos_checkout_direct_thermal_print_without_dialog():
    root = get_tk_root()
    mock_app = MagicMock()
    mock_app.active_shift = {"id": 1, "status": "OPEN", "register_no": "REG-01", "shift_number": 1}

    with patch("desktop.views.pos_view.api_client.get_promotions", return_value=[]), \
         patch("desktop.views.pos_view.api_client.get_customers", return_value=[]), \
         patch("desktop.views.pos_view.api_client.get_products", return_value=[]), \
         patch("desktop.thermal_printer.print_receipt_silent") as mock_direct_print, \
         patch("desktop.views.pos_view.ReceiptDialog") as mock_dialog:

        mock_direct_print.return_value = (True, "Printed")

        pos = POSView(root, mock_app)

        # Add item to cart
        pos.add_to_cart({
            "id": 1,
            "barcode": "89912345",
            "name": "Minyak Goreng 2L",
            "sell_price": 35000.0,
            "unit": "POUCH"
        }, qty=1)
        assert len(pos.cart) == 1

        # Simulate Checkout
        pos.set_payment_method("CASH")
        pos._apply_quick_cash(50000)

        with patch("desktop.views.pos_view.api_client.checkout") as mock_api_checkout:
            mock_api_checkout.return_value = {
                "receipt": {
                    "sale_number": "TRX-2026-DIRECT-001",
                    "store_name": "EMS SOFT",
                    "cashier_name": "Kasir",
                    "final_amount": 35000.0
                }
            }

            pos._do_execute_checkout()

            # 1. Verify checkout API was called
            assert mock_api_checkout.called

            # 2. Verify direct thermal print was invoked silently
            assert mock_direct_print.called
            print_call_args = mock_direct_print.call_args[0]
            receipt_text_sent = print_call_args[0]
            assert "TRX-2026-DIRECT-001" in receipt_text_sent or "Minyak Goreng" in receipt_text_sent

            # 3. CRITICAL: Verify ReceiptDialog pop-up was NEVER called!
            assert not mock_dialog.called, "ReceiptDialog pop-up must NOT appear on sales screen!"

            # 4. Verify cart cleared and ready for next customer
            assert len(pos.cart) == 0
            assert pos.ent_cash_paid.get() == ""
            assert "SELESAI" in pos.lbl_catalog_status.cget("text")

            # 5. Test F10 reprint last receipt
            mock_direct_print.reset_mock()
            pos.reprint_last_receipt()
            assert mock_direct_print.called

        pos.destroy()
        root.destroy()
