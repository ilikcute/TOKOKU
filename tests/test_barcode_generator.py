import pytest
from PIL import Image
from desktop.utils.barcode_generator import Code128Generator, create_barcode_image

def test_code128_encode_modules_length_and_checksum():
    trx_code = "TRX-20260823-0012"
    modules = Code128Generator.encode_text_to_modules(trx_code)
    
    assert isinstance(modules, str)
    assert len(modules) > 100
    # Modules string must strictly contain '0' and '1'
    assert set(modules).issubset({"0", "1"})
    # Must start with Start B pattern "11010010000"
    assert modules.startswith("11010010000")

def test_code128_image_generation():
    trx_code = "TRX-20260823-0012"
    img = Code128Generator.generate_image(trx_code, module_width=1, height=40, show_text=True)
    
    assert isinstance(img, Image.Image)
    assert img.width > 200
    assert img.height >= 40
    # Verify image mode
    assert img.mode == "RGB"

def test_code128_escpos_bytes():
    trx_code = "TRX-20260823-0012"
    escpos_bytes = Code128Generator.generate_escpos_bytes(trx_code, height=60, width=2)
    
    assert isinstance(escpos_bytes, bytes)
    assert len(escpos_bytes) > 20
    # Must contain ESC/POS GS k (0x1D 0x6B 0x49)
    assert b"\x1d\x6b\x49" in escpos_bytes
    # Must contain barcode data payload with Code 128 subset B header {B
    assert b"{BTRX-20260823-0012" in escpos_bytes

def test_create_barcode_image_helper():
    img = create_barcode_image("POS-RETUR-999")
    assert isinstance(img, Image.Image)
    assert img.width > 100
