import os
import pytest
from unittest.mock import patch, MagicMock
from desktop.thermal_printer import (
    print_receipt_silent, ESC_INIT, GS_CUT_FULL, GS_CUT_PARTIAL, ESC_DRAWER_KICK
)
from desktop.styles import (
    TEXT_PRIMARY, PRINT_INK_BLACK, PRINT_PAPER_WHITE, PRINT_PAPER_YELLOW,
    PRINT_BANNER_RED, PRINT_LABEL_OUTLINE, FONT_NAME, FONT_MONO_NAME, COLOR_SUCCESS
)

_shared_tk_root = None

def get_tk_root():
    global _shared_tk_root
    try:
        import tkinter as tk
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
        assert (GS_CUT_FULL in raw_bytes or GS_CUT_PARTIAL in raw_bytes)
        assert b"EMS SOFT" in raw_bytes
        assert b"\x1d\x6b\x49" in raw_bytes  # Hardware Barcode Code-128
        assert b"*TRX-123*" in raw_bytes    # Nomor TRX di ekor struk
        assert b"\x1b\x45\x00" in raw_bytes  # Normal Clear Font (Emphasize Off)
        assert b"\x1b\x47\x00" in raw_bytes  # Normal Clear Font (Double-strike Off)
        assert b"\r\n\r\n\r\n\r\n\r\n\r\n\r\n" in raw_bytes  # Margin feed aman sebelum cutter


def test_pos_checkout_direct_thermal_print_without_dialog():
    root = get_tk_root()
    from desktop.views.pos_view import POSView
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
        "col_width": 38,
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

    # 1. Verify format matches template (38 columns + 3 left margin = 41 total columns, safe from printer wrap)
    txt = ReceiptFormatter.format_sale_receipt(sample_receipt, template=tmpl)
    assert "EMS SOFT" in txt
    assert "Griya Beringin Asri" in txt
    assert "0822-4331-1441" in txt
    assert "TRX-2026-TEST-999" in txt
    assert "Beras Premium 5kg" in txt
    assert "TOTAL AKHIR" in txt
    assert "TERIMA KASIH ATAS KUNJUNGAN ANDA" in txt
    assert "*TRX-2026-TEST-999*" in txt
    assert "   ======================================" in txt  # 3-spasi simetris presisi tengah tanpa wrap

    # Verify line width guard: if margin is too large, it is capped so total does not exceed 42 columns
    tmpl_overflow = dict(tmpl, col_width=38, left_margin=8)
    txt_overflow = ReceiptFormatter.format_sale_receipt(sample_receipt, template=tmpl_overflow)
    assert "    ======================================" in txt_overflow  # Capped at 4 spaces to prevent wrap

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
         patch("desktop.api_client.run_in_background", side_effect=lambda fn, **kw: (kw.get("on_done") or kw.get("on_complete"))(fn()) if (kw.get("on_done") or kw.get("on_complete")) else fn()), \
         patch("tkinter.messagebox.showinfo") as mock_info:
        mock_print.return_value = (True, "Printed to EPSON TM-T82")

        dlg = ReceiptTemplateDialog(root)
        dlg._do_test_print()
        assert mock_print.called
        assert mock_info.called
        dlg.destroy()

    # 3. Test ReceiptDialog _do_print calls print_receipt_silent
    with patch("desktop.thermal_printer.print_receipt_silent") as mock_print, \
         patch("desktop.api_client.run_in_background", side_effect=lambda fn, **kw: (kw.get("on_done") or kw.get("on_complete"))(fn()) if (kw.get("on_done") or kw.get("on_complete")) else fn()), \
         patch("tkinter.messagebox.showinfo") as mock_info:
        mock_print.return_value = (True, "Printed to EPSON TM-T82")

        r_dlg = ReceiptDialog(root, "Struk Penjualan", txt)
        r_dlg._do_print()
        assert mock_print.called
        assert mock_info.called
        r_dlg.destroy()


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


def test_qris_slip_string_generation_58mm_and_80mm():
    from desktop.receipt_formatter import generate_qris_slip_string, ReceiptFormatter

    qris_payload = {
        "store_name": "TOKOKU EXPRESS",
        "store_address": "Jl. Kaliurang KM 5, Sleman",
        "nmid": "ID1020023849182",
        "acquirer": "BCA / ASPI",
        "terminal_id": "TID-POS-01",
        "transaction_no": "TRX-20261015-001",
        "reference_no": "261015112254",
        "amount": 45000,
        "customer_pan": "9360 0898 **** 1234",
        "status": "BERHASIL / APPROVED"
    }

    # 1. 58mm test (max width = 32)
    slip_58 = generate_qris_slip_string(qris_payload, paper_size="58mm")
    assert "QRIS STANDAR PEMBAYARAN" in slip_58
    assert "ID1020023849182" in slip_58
    assert "BCA / ASPI" in slip_58
    assert "261015112254" in slip_58
    assert "Rp 45.000" in slip_58
    assert "BERHASIL / APPROVED" in slip_58
    for line in slip_58.splitlines():
        assert len(line) <= 32, f"Line exceeds 32 chars: {line}"

    # 2. 80mm test (max width = 48)
    slip_80 = ReceiptFormatter.format_qris_slip(qris_payload, paper_size="80mm")
    assert "TOKOKU EXPRESS" in slip_80
    for line in slip_80.splitlines():
        assert len(line) <= 48, f"Line exceeds 48 chars: {line}"


def test_cup_sticker_string_generation():
    from desktop.receipt_formatter import generate_cup_sticker_string, ReceiptFormatter

    item = {
        "name": "Iced Caffe Latte",
        "variant": "Large",
        "temperature": "Cold",
        "modifiers": ["Less Sugar (50%)", "Less Ice", "Extra Coffee Jelly"],
        "notes": "Tanpa sedotan plastik",
        "item_index": 1,
        "total_items": 2
    }
    order_info = {
        "store_name": "TOKOKU CAFE",
        "order_no": "A-012",
        "customer_name": "Budi",
        "service_type": "TAKE AWAY"
    }

    sticker_txt = generate_cup_sticker_string(item, order_info, width=32)
    assert "TOKOKU CAFE" in sticker_txt
    assert "A-012" in sticker_txt
    assert "[1/2]" in sticker_txt
    assert "Budi" in sticker_txt
    assert "TAKE AWAY" in sticker_txt
    assert "ICED CAFFE LATTE" in sticker_txt
    assert "Less Sugar (50%)" in sticker_txt
    assert "Extra Coffee Jelly" in sticker_txt
    assert "Tanpa sedotan plastik" in sticker_txt
    for line in sticker_txt.splitlines():
        assert len(line) <= 32, f"Sticker line exceeds 32 chars: {line}"

    # Via ReceiptFormatter static method
    via_class = ReceiptFormatter.format_cup_sticker(item, order_info, width=32)
    assert via_class == sticker_txt


def test_receipt_formatter_renders_reference_no():
    from desktop.receipt_formatter import ReceiptFormatter, generate_receipt_string

    receipt_data = {
        "transaction_no": "TRX-20261015-888",
        "store_name": "TOKOKU SUPERMARKET",
        "created_at": "2026-10-15 11:20:00",
        "cashier_name": "Andi",
        "customer_name": "Umum",
        "payment_method": "QRIS",
        "reference_no": "RRN-QRIS-991122",
        "items": [
            {"name": "Gula Pasir 1kg", "qty": 1, "sell_price": 17500, "discount_amount": 0, "subtotal": 17500}
        ],
        "subtotal": 17500,
        "discount_promo": 0,
        "tax": 0,
        "dpp": 17500,
        "grand_total": 17500,
        "pay_amount": 17500,
        "change_amount": 0,
        "price_includes_tax": True
    }

    # 1. ReceiptFormatter.format_sale_receipt
    text_out = ReceiptFormatter.format_sale_receipt(receipt_data, width=32)
    assert "RRN QRIS  :" in text_out
    assert "RRN-QRIS-991122" in text_out

    # 2. Jinja2 template generate_receipt_string
    jinja_out = generate_receipt_string(receipt_data, paper_size="58mm", max_width=32)
    assert "RRN-QRIS-991122" in jinja_out


def test_thermal_printer_pricetag_and_barcode_print_tokens():
    """Memastikan thermal_printer.py dan pricetag_view.py mengadopsi semantic print & font tokens."""
    import desktop.thermal_printer as tp

    # 1. Pastikan thermal_printer mengimpor token cetak
    assert hasattr(tp, "PRINT_INK_BLACK")
    assert hasattr(tp, "PRINT_PAPER_WHITE")
    assert hasattr(tp, "PRINT_PAPER_YELLOW")
    assert hasattr(tp, "PRINT_BANNER_RED")
    assert hasattr(tp, "PRINT_LABEL_OUTLINE")
    assert hasattr(tp, "FONT_NAME")
    assert hasattr(tp, "FONT_MONO_NAME")
    assert hasattr(tp, "COLOR_SUCCESS")

    # 2. Uji HTML generation katalog barcode menyertakan token semantic
    import glob
    sample_prods = [{"name": "Teh Kotak 200ml", "barcode": "89923456", "sell_price": 4000}]
    with patch("webbrowser.open"):
        ok, msg = tp.print_barcode_labels_to_printer(sample_prods, mode="A4 Sheet")
    assert ok is True
    files = glob.glob("receipts/barcodes_a4_*.html")
    if files:
        latest_file = sorted(files)[-1]
        with open(latest_file, "r", encoding="utf-8") as f:
            html = f.read()
        assert FONT_MONO_NAME in html
        assert PRINT_INK_BLACK in html
        assert COLOR_SUCCESS in html
        assert PRINT_LABEL_OUTLINE in html

    # 3. Pastikan pricetag_view tidak lagi menggunakan hardcoded 'Arial' atau 'Consolas'
    view_path = os.path.join(os.path.dirname(__file__), "..", "desktop", "views", "pricetag_view.py")
    with open(view_path, "r", encoding="utf-8") as f:
        view_code = f.read()
    assert '"Arial"' not in view_code, "pricetag_view.py tidak boleh memiliki string 'Arial' hardcoded"
    assert '"Consolas"' not in view_code, "pricetag_view.py tidak boleh memiliki string 'Consolas' hardcoded"

    # 4. Uji Direct Thermal Roll barcode label memiliki 7 baris feed aman sebelum GS_CUT_FULL
    with patch("desktop.thermal_printer.send_raw_to_printer", return_value=(True, "OK")) as mock_raw:
        ok, msg = tp.print_barcode_labels_to_printer(sample_prods, printer_name="POS-80", mode="Thermal Roll")
        assert ok is True
        assert mock_raw.called
        raw_payload = mock_raw.call_args[0][1]
        assert b"------------------------------------------\r\n" in raw_payload
        assert b"\r\n\r\n\r\n\r\n\r\n\r\n\r\n" in raw_payload
        assert tp.GS_CUT_FULL in raw_payload
        idx_price = raw_payload.find(b"Rp 4.000")
        idx_feed = raw_payload.find(b"\r\n\r\n\r\n\r\n\r\n\r\n\r\n")
        assert idx_price != -1
        assert idx_price < idx_feed


def test_thermal_printer_logo_raster_generation_and_payload():
    """Memverifikasi pembangkitan perintah ESC/POS GS v 0 raster bit image untuk logo toko."""
    import io
    import base64
    from PIL import Image
    from desktop.thermal_printer import generate_escpos_raster_image, print_receipt_silent
    from desktop.config import client_config

    # Buat gambar uji 16x8
    img = Image.new("RGBA", (16, 8), (0, 0, 0, 255))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    b64_logo = "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")

    # 1. Uji fungsi konversi raster
    raster_bytes = generate_escpos_raster_image(b64_logo, max_width_dots=360, max_height_dots=120)
    assert b"\x1d\x76\x30\x00" in raster_bytes
    assert raster_bytes.startswith(b"\x1b\x61\x01")  # Rata tengah
    assert raster_bytes.endswith(b"\r\n\x1b\x61\x00")  # Reset rata kiri

    # 2. Uji injeksi logo ke print_receipt_silent
    orig_logo = client_config.get("store_logo")
    client_config["store_logo"] = b64_logo
    try:
        with patch("desktop.thermal_printer.send_raw_to_printer") as mock_send, \
             patch("desktop.thermal_printer.get_installed_windows_printers", return_value=["POS-58 USB Thermal Printer"]):
            mock_send.return_value = (True, "OK")

            # Cetak dengan logo aktif
            dummy_text = "TOKOKU RETAIL\nNo. Trx : TRX-999\nTotal : Rp 10.000\n"
            ok, _ = print_receipt_silent(dummy_text, printer_name="POS-58 USB Thermal Printer", print_logo=True)
            assert ok is True
            raw_payload = mock_send.call_args[0][1]
            assert b"\x1d\x76\x30\x00" in raw_payload
            # Posisi logo harus SEBELUM teks nama toko
            idx_logo = raw_payload.find(b"\x1d\x76\x30\x00")
            idx_text = raw_payload.find(b"TOKOKU RETAIL")
            assert idx_logo < idx_text, "Logo raster harus dicetak di atas teks header toko"

            # Cetak dengan logo dinonaktifkan
            mock_send.reset_mock()
            ok2, _ = print_receipt_silent(dummy_text, printer_name="POS-58 USB Thermal Printer", print_logo=False)
            assert ok2 is True
            raw_payload2 = mock_send.call_args[0][1]
            assert b"\x1d\x76\x30\x00" not in raw_payload2
    finally:
        client_config["store_logo"] = orig_logo


def test_logo_symmetry_thermal_inkjet_and_dialog_preview():
    """Memastikan logo diposisikan simetris (rata tengah) pada ESC/POS thermal, Inkjet GDI, dan dialog preview."""
    import io, base64
    from PIL import Image
    from desktop.thermal_printer import generate_escpos_raster_image, render_receipt_to_image
    from desktop.receipt_formatter import ReceiptFormatter
    from desktop.views.receipt_dialog import ReceiptDialog
    from desktop.config import client_config

    test_img = Image.new("RGB", (120, 50), (100, 100, 100))
    buf = io.BytesIO()
    test_img.save(buf, format="PNG")
    b64_logo = "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")

    # 1. ESC/POS 58mm (384 dots) & 80mm (576 dots)
    raster_58 = generate_escpos_raster_image(b64_logo, max_width_dots=280, max_height_dots=100, paper_width_dots=384)
    assert len(raster_58) > 0
    header_58 = raster_58[:11]
    dots_58 = (header_58[8] * 256 + header_58[7]) * 8
    assert dots_58 == 384, f"Lebar raster 58mm harus 384 dots untuk simetri penuh, didapat {dots_58}"

    raster_80 = generate_escpos_raster_image(b64_logo, max_width_dots=360, max_height_dots=100, paper_width_dots=576)
    header_80 = raster_80[:11]
    dots_80 = (header_80[8] * 256 + header_80[7]) * 8
    assert dots_80 == 576, f"Lebar raster 80mm harus 576 dots untuk simetri penuh, didapat {dots_80}"

    # 2. Inkjet / GDI image rendering
    orig_logo = client_config.get("store_logo")
    client_config["store_logo"] = b64_logo
    try:
        sample_x_report = (
            "           SURYA MAJU (TOSERBA)         \n"
            "       LAPORAN TUTUP SHIFT (X-REPORT)   \n"
            "          SESI: Shift 1 (POS-01)        \n"
            "========================================\n"
            "Kasir      :                    ADMIN   \n"
        )
        img = render_receipt_to_image(sample_x_report, is_80=False, print_logo=True)
        assert img is not None
        assert img.width > 300

        # 3. HTML receipt container & logo
        html_out = ReceiptFormatter.format_sale_receipt_html(
            {"sale_number": "TRX-101", "store_logo": b64_logo, "items": []}
        )
        assert "receipt-container" in html_out
        assert "receipt-logo" in html_out
        assert "width: fit-content" in html_out

        # 4. ReceiptDialog paper card sizing & ui-ux-rules checks
        from desktop.views.modal_helper import ScrollableCardFrame
        root = get_tk_root()
        r_dlg = ReceiptDialog(root, "Z-Report #Z-EOD-1", sample_x_report)
        r_dlg.update()
        r_dlg.update_idletasks()
        assert not isinstance(r_dlg.card_container, ScrollableCardFrame), "ReceiptDialog tidak boleh memakai nested ScrollableCardFrame"
        assert not hasattr(r_dlg, "lbl_modal_subtitle"), "ReceiptDialog tidak boleh menampilkan subjudul redundan"
        # Pastikan text_widget dibuat dengan lebar target kolom sesuai lebar laporan & paper_card tanpa border ganda
        text_widget = None
        paper_card = None
        for child in r_dlg.card_container.winfo_children():
            for sub in child.winfo_children():
                import tkinter as tk
                if isinstance(sub, tk.Text):
                    paper_card = child
                    text_widget = sub
                    break
        assert text_widget is not None, "Text widget receipt preview harus ada"
        assert int(paper_card.cget("highlightthickness")) == 0 and int(paper_card.cget("bd")) == 0
        assert int(text_widget.cget("width")) == 40, f"Lebar text widget harus 40 kolom, didapat {text_widget.cget('width')}"
        assert text_widget.winfo_height() >= int(r_dlg.card_container.winfo_height() * 0.65), (
            f"Area struk menyusut: {text_widget.winfo_height()} vs card {r_dlg.card_container.winfo_height()}"
        )
        assert r_dlg.btn_cancel.cget("text") == "Tutup [Esc]"
        assert str(r_dlg.btn_cancel.cget("bg")).lower() == "#ffffff", "Tombol Tutup harus gaya secondary latar putih"
        h_cancel = r_dlg.btn_cancel.winfo_height()
        h_print = r_dlg.btn_print.winfo_height()
        assert h_cancel >= 36 and h_print >= 36, f"Tinggi tombol harus ~40px (got {h_cancel}, {h_print})"
        assert abs(h_cancel - h_print) <= 4, f"Tinggi tombol tidak seimbang: {h_cancel} vs {h_print}"
        assert r_dlg.btn_cancel.winfo_rootx() < r_dlg.btn_print.winfo_rootx(), "Tombol sekunder harus di kiri tombol primary"
        r_dlg.destroy()

        # 5. Format tanggal/waktu & persentase Indonesia pada X-Report dan Z-Report
        x_id = ReceiptFormatter.format_x_report({
            "store_name": "TOKOKU RETAIL",
            "shift_number": "Shift 1",
            "register_no": "POS-01",
            "cashier_name": "ADMIN",
            "start_time": "2026-12-24 09:50:55",
            "end_time": "2026-12-24 23:59:59",
            "total_cogs": 0,
            "gross_margin_pct": 0.0,
            "net_margin_pct": 0.0,
        }, width=40)
        assert "24 Des 2026 09.50" in x_id
        assert "24 Des 2026 23.59" in x_id
        assert "(0,0%)" in x_id
        assert "2026-12-24" not in x_id

        z_id = ReceiptFormatter.format_z_report({
            "store_name": "TOKOKU RETAIL",
            "closing_no": "Z-EOD-1",
            "closing_date": "2026-12-24",
            "closed_by": "ADMIN",
            "gross_margin_pct": 30.14,
            "net_margin_pct": 28.77,
        }, width=40)
        assert "24 Des 2026" in z_id
        assert "(30,1%)" in z_id
        assert "(28,8%)" in z_id
        assert "2026-12-24" not in z_id
        import re
        assert not re.search(r"Waktu Cetak:\s*\d{4}-\d{2}-\d{2}", z_id)
    finally:
        client_config["store_logo"] = orig_logo


def test_receipt_template_dialog_no_hardcoded_hex_or_font_sizes():
    import pathlib
    import re

    src = pathlib.Path("desktop/views/receipt_template_dialog.py").read_text(encoding="utf-8")
    assert not re.search(r'["\']#[0-9a-fA-F]{3,8}["\']', src), "Tidak boleh ada hex literal di receipt_template_dialog.py"
    assert not re.search(r"\(\s*FONT_[A-Z_]+(?:\s*,\s*\d+)", src), "Tidak boleh ada tuple font literal angka"
    assert "tk.LabelFrame" not in src and "ttk.LabelFrame" not in src, "Tidak boleh ada LabelFrame (bingkai di dalam bingkai)"
    assert "BG_MODAL_HEADER" not in src, "Tidak boleh ada pita header berwarna"
    assert "COLOR_SUCCESS" not in src, "Tidak boleh ada badge/tombol hijau dekoratif"
    assert 'relief="solid"' not in src, "Tidak boleh ada relief=solid hitam Win32"


def test_receipt_template_dialog_open_and_save_without_changes_preserves_config():
    import copy
    import tkinter as tk
    from desktop.config import client_config
    from desktop.views.receipt_template_dialog import DEFAULT_RECEIPT_TEMPLATES, ReceiptTemplateDialog

    orig_cfg = copy.deepcopy(client_config)
    sample_tmpl = copy.deepcopy(DEFAULT_RECEIPT_TEMPLATES["80mm"])
    sample_tmpl["col_width"] = 48
    sample_tmpl["left_margin"] = 0
    sample_tmpl["store_name"] = "TOKO STABIL"
    sample_tmpl["header_address"] = "Jl. Uji No. 10"
    sample_tmpl["header_phone"] = "08123456789"
    sample_tmpl["header_npwp"] = "01.234.567.8-091.000"
    sample_tmpl["show_item_code"] = True
    sample_tmpl["show_barcode"] = True
    sample_tmpl["auto_cut"] = False

    seed_cfg = {
        "receipt_paper_size": "80mm",
        "active_receipt_template": copy.deepcopy(sample_tmpl),
        "receipt_templates": {"58mm": copy.deepcopy(DEFAULT_RECEIPT_TEMPLATES["58mm"]), "80mm": copy.deepcopy(sample_tmpl)},
        "store_name": "TOKO STABIL",
        "store_address": "Jl. Uji No. 10",
        "store_phone": "08123456789",
        "store_npwp": "01.234.567.8-091.000",
        "printer_name": "Default Windows Printer",
    }
    client_config.update(seed_cfg)

    saved_snapshot = {}

    def _capture_save(cfg):
        saved_snapshot.update(copy.deepcopy(cfg))
        return True

    root = get_tk_root()
    try:
        with patch("desktop.views.receipt_template_dialog.save_client_config", side_effect=_capture_save), \
             patch("desktop.views.receipt_template_dialog.get_installed_windows_printers", return_value=["Default Windows Printer"]), \
             patch("tkinter.messagebox.showinfo"):
            dlg = ReceiptTemplateDialog(root)
            dlg.update_idletasks()
            dlg._do_save()

        for key in ("receipt_paper_size", "store_name", "store_address", "store_phone", "store_npwp", "printer_name"):
            assert saved_snapshot[key] == seed_cfg[key], f"Field {key} berubah"
        assert saved_snapshot["active_receipt_template"] == {
            **seed_cfg["active_receipt_template"],
            "name": "Template 80mm",
        }
    finally:
        client_config.clear()
        client_config.update(orig_cfg)


@pytest.mark.parametrize(
    "screen_w,screen_h,dpi_scale",
    [
        (1366, 768, 1.0),
        (1366, 768, 1.25),
        (1920, 1080, 1.0),
        (1920, 1080, 1.25),
    ],
)
def test_receipt_template_dialog_ui_ux_matrix_1366_1920_dpi_100_125(monkeypatch, screen_w, screen_h, dpi_scale):
    import re
    import tkinter as tk
    from tkinter import ttk
    from desktop import styles
    from desktop.views.button_helper import UIButton
    from desktop.views.receipt_template_dialog import ReceiptTemplateDialog

    def _walk(w):
        yield w
        for c in w.winfo_children():
            yield from _walk(c)

    root = get_tk_root()
    orig_scaling = root.tk.call("tk", "scaling")
    monkeypatch.setattr(styles, "DPI_SCALE", dpi_scale)
    root.tk.call("tk", "scaling", 96.0 * dpi_scale / 72.0)

    callback_errors = []
    orig_hook = root.report_callback_exception
    root.report_callback_exception = lambda exc, val, tb: callback_errors.append((exc, val))
    try:
        with patch("desktop.views.receipt_template_dialog._get_monitor_for_window", return_value=(0, 0, screen_w, screen_h)), \
             patch.object(styles, "_get_monitor_for_window", return_value=(0, 0, screen_w, screen_h)), \
             patch.object(tk.Misc, "winfo_screenwidth", return_value=screen_w), \
             patch.object(tk.Misc, "winfo_screenheight", return_value=screen_h), \
             patch("desktop.views.receipt_template_dialog.get_installed_windows_printers", return_value=["EPSON TM-T82"]):
            dlg = ReceiptTemplateDialog(root)
            dlg.update()
            dlg.update_idletasks()

            assert dlg.header_frame is None
            assert not hasattr(dlg, "lbl_modal_subtitle")
            assert not any(isinstance(w, tk.LabelFrame) for w in _walk(dlg))

            # Satu tombol primary (bukan hijau); sisanya secondary bertepi #6B7280
            primary_btns = []
            for w in _walk(dlg):
                if isinstance(w, UIButton):
                    if w.variant_name == "primary":
                        primary_btns.append(w)
                    else:
                        assert w.variant_name == "secondary"
                        assert w._border_frame.cget("bg").lower() == styles.BORDER_CONTROL.lower()
            assert len(primary_btns) == 1
            assert primary_btns[0] is dlg.btn_save

            # Urutan footer: Batal -> Tes Cetak -> Simpan, semuanya terlihat
            assert dlg.btn_cancel.winfo_ismapped()
            assert dlg.btn_test_print.winfo_ismapped()
            assert dlg.btn_save.winfo_ismapped()
            assert dlg.btn_cancel.winfo_rootx() < dlg.btn_test_print.winfo_rootx() < dlg.btn_save.winfo_rootx()
            assert dlg.winfo_height() <= int(screen_h * 0.90)
            assert dlg.winfo_width() <= screen_w - styles.scale_dpi(40)

            # Panel kiri & kanan mengisi ruang vertikal area konten
            card_h = dlg.card_container.winfo_height()
            assert dlg._left_scroll.outer_frame.winfo_height() >= int(card_h * 0.85)
            assert dlg._right_panel.winfo_height() >= int(card_h * 0.85)

            # Tidak ada scrollbar kedua di pratinjau; di 1920x1080 100% scrollbar form auto-hide
            scrollbars = [w for w in _walk(dlg) if isinstance(w, ttk.Scrollbar)]
            assert len(scrollbars) == 1
            if (screen_w, screen_h, dpi_scale) == (1920, 1080, 1.0):
                assert dlg._left_scroll._scrollbar_visible is False

            # Font input -14px, padding 12px, tepi #6B7280, combobox readonly tanpa sorotan, latar checkbox seragam
            expected_px = -styles.scale_dpi(14)
            min_pad = styles.scale_dpi(12)
            for ent in (dlg.ent_store_name, dlg.ent_phone, dlg.ent_address, dlg.ent_npwp, dlg.ent_footer_1, dlg.ent_footer_2, dlg.ent_footer_3):
                assert str(expected_px) in str(ent.cget("font"))
                assert (ent.winfo_rootx() - ent._border_wrap.winfo_rootx()) >= min_pad
                assert str(ent._border_wrap.cget("highlightbackground")).lower() == styles.BORDER_CONTROL.lower()
            for cb in (dlg.cb_paper_size, dlg.cb_printer_name, dlg.cb_barcode_type):
                assert str(cb.cget("state")) == "readonly"
                assert cb.selection_present() is False
            chk_bg = ttk.Style(dlg).lookup("ReceiptTemplate.TCheckbutton", "background")
            assert chk_bg.lower() == styles.BG_MODAL_CANVAS.lower()

            # Format tanggal sampel pratinjau memakai Indonesia (bukan dd/mm/YYYY)
            prev_txt = dlg.txt_preview.get("1.0", "end")
            assert not re.search(r"\b\d{2}/\d{2}/\d{4}\b", prev_txt)

            # Tutup dialog tanpa error/rekursi dan root tetap hidup
            dlg.btn_cancel.invoke()
            root.update()
            assert dlg.winfo_exists() == 0
            assert root.winfo_exists() == 1
            assert callback_errors == []
    finally:
        root.report_callback_exception = orig_hook
        root.tk.call("tk", "scaling", orig_scaling)


def test_long_production_transaction_no_prints_qr_or_fitted_code128_without_overflow():
    import copy
    from desktop.config import client_config
    from desktop.receipt_formatter import ReceiptFormatter
    from desktop.thermal_printer import _extract_receipt_trx_no, render_receipt_to_image

    long_trx = "TRX-20261228112607-1-2-163-30C8"
    assert len(long_trx) == 31

    sample = {
        "store_name": "SURYA MAJU",
        "sale_number": long_trx,
        "cashier_name": "KASIR",
        "customer_name": "Umum",
        "items": [{"name": "Produk Uji", "barcode": "8991", "qty": 1, "sell_price": 10000, "subtotal": 10000}],
        "subtotal": 10000,
        "grand_total": 10000,
        "pay_amount": 10000,
        "change_amount": 0,
    }

    # Format 42 kolom dan 32 kolom tetap mempertahankan tanda ':' dan nomor utuh
    txt_42 = ReceiptFormatter.format_sale_receipt(sample, width=42, template={"col_width": 42, "show_barcode": True})
    assert "Nota:" in txt_42 and long_trx in txt_42
    assert _extract_receipt_trx_no(txt_42, None) == long_trx

    txt_32 = ReceiptFormatter.format_sale_receipt(sample, width=32, template={"col_width": 32, "show_barcode": True})
    assert "No. Nota  :" in txt_32 and long_trx in txt_32
    assert _extract_receipt_trx_no(txt_32, None) == long_trx

    def _raster_width_bytes(raw: bytes) -> int:
        marker = b"\x1d\x76\x30\x00"
        idx = raw.index(marker)
        return raw[idx + 4] + raw[idx + 5] * 256

    orig_cfg = copy.deepcopy(client_config)
    try:
        client_config["active_receipt_template"] = {"paper_size": "80mm", "col_width": 42, "show_barcode": True}
        client_config["store_logo"] = None

        with patch("desktop.thermal_printer.send_raw_to_printer", return_value=(True, "OK")) as mock_send, \
             patch("desktop.thermal_printer.get_installed_windows_printers", return_value=["EPSON TM-T82III Receipt6"]), \
             patch("desktop.thermal_printer.get_default_windows_printer", return_value="EPSON TM-T82III Receipt6"):

            # 1. Config lama (auto): nomor panjang 31 karakter -> QR raster <= 512 dots (64 byte)
            ok, _ = print_receipt_silent(txt_42, printer_name="EPSON TM-T82III Receipt6", paper_size="80mm", barcode_type="auto")
            assert ok is True
            raw_auto = mock_send.call_args[0][1]
            assert b"\x1d\x76\x30\x00" in raw_auto
            assert _raster_width_bytes(raw_auto) <= 512 // 8
            assert raw_auto.count(f"*{long_trx}*".encode()) == 1

            # 2. Mode eksplisit qr
            mock_send.reset_mock()
            ok, _ = print_receipt_silent(txt_42, printer_name="EPSON TM-T82III Receipt6", paper_size="80mm", barcode_type="qr")
            assert ok is True
            raw_qr = mock_send.call_args[0][1]
            assert b"\x1d\x76\x30\x00" in raw_qr
            assert _raster_width_bytes(raw_qr) <= 512 // 8

            # 3. Mode eksplisit code128 di 80mm/42-col -> module_width=1 (bukan 3)
            mock_send.reset_mock()
            ok, _ = print_receipt_silent(txt_42, printer_name="EPSON TM-T82III Receipt6", paper_size="80mm", barcode_type="code128")
            assert ok is True
            raw_c128 = mock_send.call_args[0][1]
            assert b"\x1d\x6b\x49" in raw_c128
            assert b"\x1d\x77\x01" in raw_c128
            assert b"\x1d\x77\x03" not in raw_c128

            # 4. Mode eksplisit code128 di 58mm (384 dots) -> fallback otomatis ke QR raster <= 48 byte
            mock_send.reset_mock()
            ok, _ = print_receipt_silent(txt_32, printer_name="EPSON TM-T82III Receipt6", paper_size="58mm", barcode_type="code128")
            assert ok is True
            raw_58 = mock_send.call_args[0][1]
            assert b"\x1d\x76\x30\x00" in raw_58
            assert _raster_width_bytes(raw_58) <= 384 // 8

        # 5. Jalur GDI dengan transaction_no=None tetap menyisipkan gambar kode tanpa terpotong
        img_no_code = render_receipt_to_image(txt_42, is_80=True, print_logo=False, print_barcode=False, transaction_no=None)
        img_with_code = render_receipt_to_image(txt_42, is_80=True, print_logo=False, print_barcode=True, transaction_no=None)
        assert img_no_code is not None and img_with_code is not None
        assert img_with_code.height > img_no_code.height

        # 6. HTML struk menyisipkan gambar kode base64 dan menghapus duplikat *long_trx* di <pre>
        html_out = ReceiptFormatter.format_sale_receipt_html(sample, template={"col_width": 42, "show_barcode": True, "barcode_type": "qr"})
        assert "receipt-barcode" in html_out
        assert "data:image/png;base64," in html_out
        assert f"*{long_trx}*" not in html_out
    finally:
        client_config.clear()
        client_config.update(orig_cfg)


if __name__ == "__main__":
    test_thermal_printer_silent_direct_print_bytes()
    test_thermal_printer_ignores_social_media_footer_asterisks()
    test_qris_slip_string_generation_58mm_and_80mm()
    test_cup_sticker_string_generation()
    test_receipt_formatter_renders_reference_no()
    test_thermal_printer_pricetag_and_barcode_print_tokens()
    print("Semua pengujian thermal direct printing & token print/font BERHASIL!")





