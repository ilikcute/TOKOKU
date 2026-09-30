import pytest
import tkinter as tk
from unittest.mock import patch, MagicMock
from desktop.views.pos_view import POSView
from desktop.thermal_printer import (
    print_receipt_silent, ESC_INIT, GS_CUT_FULL, ESC_DRAWER_KICK
)
from desktop.styles import TEXT_PRIMARY


_shared_tk_root = None

def get_tk_root():
    global _shared_tk_root
    try:
        if _shared_tk_root is None or not _shared_tk_root.winfo_exists():
            _shared_tk_root = tk.Tk()
            _shared_tk_root.withdraw()
        return _shared_tk_root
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
        assert b"\x1d\x6b\x49" in raw_bytes  # Hardware Barcode Code-128
        assert b"*TRX-123*" in raw_bytes    # Nomor TRX di ekor struk
        assert b"\x1b\x45\x00" in raw_bytes  # Normal Clear Font (Emphasize Off)
        assert b"\x1b\x47\x00" in raw_bytes  # Normal Clear Font (Double-strike Off)
        assert b"\r\n\r\n\r\n\r\n\r\n\r\n\r\n" in raw_bytes  # Margin feed aman sebelum cutter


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
            import time
            for _ in range(50):
                root.update()
                if not getattr(pos, "is_checking_out", False) and len(pos.cart) == 0 and mock_direct_print.called:
                    break
                time.sleep(0.02)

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


def test_change_return_modal_large_bold_black_font():
    from desktop.views.pos_view import ChangeReturnModal
    root = get_tk_root()

    callback_called = []
    def on_modal_close():
        callback_called.append(True)

    modal = ChangeReturnModal(
        root,
        change_amount=27500,
        grand_total=72500,
        cash_paid=100000,
        on_close=on_modal_close
    )

    # 1. Verify window exists
    assert modal.winfo_exists()

    # 2. Verify large and bold primary-text font (token TEXT_PRIMARY)
    lbl = modal.lbl_big_change
    assert "27.500" in lbl.cget("text")
    assert lbl.cget("fg") == TEXT_PRIMARY  # Tebal Hitam -> TEXT_PRIMARY
    font_conf = lbl.cget("font")
    # Font format can be tuple or string containing '46' and 'bold'
    font_str = str(font_conf)
    assert "46" in font_str
    assert "bold" in font_str

    # 3. Verify denomination breakdown recommendations
    breakdown = modal._get_cash_breakdown(27500)
    assert "20rb" in breakdown
    assert "5rb" in breakdown
    assert "2rb" in breakdown
    assert "500" in breakdown

    # 4. Verify modal closes on Enter and triggers on_close callback
    modal._close_modal()
    assert len(callback_called) == 1



def test_receipt_preview_matches_formatter_and_real_print():
    from desktop.receipt_formatter import ReceiptFormatter
    from desktop.views.receipt_template_dialog import ReceiptTemplateDialog
    from desktop.views.receipt_dialog import ReceiptDialog

    root = get_tk_root()

    tmpl = {
        "paper_size": "80mm",
        "col_width": 42,
        "left_margin": 3,
        "store_name": "EMS SOFT",
        "header_address": "Griya Beringin Asri Block E No 29 Semarang",
        "header_phone": "0822-4331-1441",
        "show_trx_no": True,
        "show_datetime": True,
        "show_cashier": True,
        "show_customer": True,
        "show_item_code": True,
        "show_item_discount": True,
        "footer_1": "TERIMA KASIH ATAS KUNJUNGAN ANDA",
        "footer_2": "Barang sudah dibeli tdk dpt ditukar",
        "footer_3": "WA: 0822-4331-1441",
        "show_barcode": True,
        "auto_cut": True
    }

    sample_receipt = {
        "store_name": "EMS SOFT",
        "sale_number": "TRX-2026-TEST-999",
        "cashier_name": "Rahmad",
        "customer_name": "Umum",
        "items": [
            {"name": "Beras Premium 5kg", "barcode": "89912345", "qty": 1, "sell_price": 72500, "discount_amount": 0, "subtotal": 72500}
        ],
        "subtotal": 72500,
        "total_discount": 0,
        "grand_total": 72500,
        "pay_amount": 100000,
        "change_amount": 27500,
        "payment_method": "CASH"
    }

    # 1. Verify format matches template (42 columns + 3 left margin = 45 total columns, safe from printer wrap)
    txt = ReceiptFormatter.format_sale_receipt(sample_receipt, template=tmpl)
    assert "EMS SOFT" in txt
    assert "Griya Beringin Asri" in txt
    assert "0822-4331-1441" in txt
    assert "TRX-2026-TEST-999" in txt
    assert "Beras Premium 5kg" in txt
    assert "TOTAL AKHIR" in txt
    assert "TERIMA KASIH ATAS KUNJUNGAN ANDA" in txt
    assert "*TRX-2026-TEST-999*" in txt
    assert "   ==========================================" in txt  # 3-spasi simetris presisi tengah tanpa wrap

    # Verify line width guard: if margin is too large, it is capped so total does not exceed 46 columns
    tmpl_overflow = dict(tmpl, col_width=42, left_margin=8)
    txt_overflow = ReceiptFormatter.format_sale_receipt(sample_receipt, template=tmpl_overflow)
    assert "    ==========================================" in txt_overflow  # Capped at 4 spaces to prevent wrap

    # 1b. Test 58mm item wrapping: description is NEVER truncated
    tmpl_58 = {
        "paper_size": "58mm",
        "col_width": 32,
        "left_margin": 0,
        "show_item_code": True,
        "show_trx_no": True
    }
    sample_58 = {
        "sale_number": "TRX-58-001",
        "items": [
            {"name": "Minyak Goreng Bimoli 2L", "barcode": "8991002101", "qty": 1, "sell_price": 28950, "subtotal": 28950}
        ],
        "subtotal": 28950, "grand_total": 28950, "pay_amount": 28950, "change_amount": 0
    }
    txt_58 = ReceiptFormatter.format_sale_receipt(sample_58, template=tmpl_58)
    assert "[8991002101]" in txt_58
    assert "Minyak Goreng Bimoli 2L" in txt_58  # Must not be cut to "Minyak Goreng Bim"

    # 2. Test ReceiptTemplateDialog _do_test_print calls print_receipt_silent
    with patch("desktop.thermal_printer.print_receipt_silent") as mock_print, \
         patch("tkinter.messagebox.showinfo") as mock_info:
        mock_print.return_value = (True, "Printed to EPSON TM-T82")

        dlg = ReceiptTemplateDialog(root)
        dlg._do_test_print()
        assert mock_print.called
        assert mock_info.called
        dlg.destroy()

    # 3. Test ReceiptDialog _do_print calls print_receipt_silent
    with patch("desktop.thermal_printer.print_receipt_silent") as mock_print, \
         patch("tkinter.messagebox.showinfo") as mock_info:
        mock_print.return_value = (True, "Printed to EPSON TM-T82")

        r_dlg = ReceiptDialog(root, "Struk Penjualan", txt)
        r_dlg._do_print()
        assert mock_print.called
        assert mock_info.called

    root.destroy()


def test_thermal_printer_ignores_social_media_footer_asterisks():
    """
    Memastikan barcode struk fisik selalu menggunakan nomor transaksi TRX-...,
    bukan akun sosial media di footer (mis. IG: *tokoku_official*).
    """
    receipt_text = (
        "TOKOKU RETAIL\n"
        "No. Nota  : TRX-20260928-007\n"
        "Total     : Rp 50.000\n"
        "--------------------------------\n"
        "Terima Kasih Atas Kunjungan Anda\n"
        "IG: *tokoku_official*\n"
        "*TRX-20260928-007*\n"
    )

    with patch("desktop.thermal_printer.send_raw_to_printer") as mock_send, \
         patch("desktop.thermal_printer.get_installed_windows_printers", return_value=["POS-58 USB Thermal Printer"]), \
         patch("desktop.thermal_printer.get_default_windows_printer", return_value="POS-58 USB Thermal Printer"):

        mock_send.return_value = (True, "OK")

        # 1. Uji dengan pengiriman eksplisit parameter transaction_no
        success, _ = print_receipt_silent(
            receipt_text,
            printer_name="POS-58 USB Thermal Printer",
            transaction_no="TRX-20260928-007"
        )
        assert success is True
        raw_bytes = mock_send.call_args[0][1]
        assert b"*TRX-20260928-007*" in raw_bytes
        # Baris akhir *TRX-20260928-007* tidak tercetak dobel (dibersihkan dari teks badan sebelum barcode)
        assert raw_bytes.count(b"*TRX-20260928-007*") == 1
        # Baris sosmed tetap aman tercetak di teks nota
        assert b"IG: *tokoku_official*" in raw_bytes

        # 2. Uji fallback tanpa parameter eksplisit (harus mendeteksi TRX-20260928-007, bukan tokoku_official)
        mock_send.reset_mock()
        success, _ = print_receipt_silent(
            receipt_text,
            printer_name="POS-58 USB Thermal Printer",
            transaction_no=None
        )
        assert success is True
        raw_bytes_fallback = mock_send.call_args[0][1]
        assert b"*TRX-20260928-007*" in raw_bytes_fallback
        assert raw_bytes_fallback.count(b"*TRX-20260928-007*") == 1
        # Barcode TIDAK BOLEH mengkodekan tokoku_official
        assert not raw_bytes_fallback.endswith(b"*tokoku_official*\r\n")



