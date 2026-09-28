import os
import pytest
import tkinter as tk
from desktop.views.pricetag_view import DashedGridCell, DashedCard, PriceTagView
from desktop.thermal_printer import print_pricetag_a4_sheet

def test_dashed_grid_cell_structure_and_solid_border():
    """Memverifikasi bahwa DashedGridCell memiliki garis grid putus-putus dan kartu price tag di dalamnya memiliki border solid (garis lurus)."""
    try:
        root = tk.Tk()
        root.withdraw()
    except Exception as e:
        pytest.skip(f"Tkinter environment not available or closed: {e}")
    try:
        cell = DashedGridCell(root, bg="white", card_bg="yellow", width=100, height=94, cell_pad=2, outline="#777777", dash=(4, 3))
        
        # Canvas item harus memiliki dash=(4, 3)
        dash_val = cell.itemcget(cell.grid_rect, "dash")
        assert "4" in str(dash_val) and "3" in str(dash_val), f"Grid rect harus putus-putus: {dash_val}"
        
        # Kartu price tag di dalamnya harus solid dengan bd=1
        assert cell.card_frame.cget("relief") == "solid"
        assert int(cell.card_frame.cget("bd")) == 1
        assert cell.body == cell.card_frame
    finally:
        root.destroy()

def test_print_pricetag_a4_html_has_solid_tag_and_dashed_grid():
    """Memverifikasi bahwa output HTML lembar A4 memiliki border kartu solid hitam dan garis pemisah grid putus-putus."""
    sample_items = [
        {"id": 1, "product_name": "TEST PRODUK 1", "barcode": "111", "new_price": 5000},
        {"id": 2, "product_name": "TEST PRODUK 2", "barcode": "222", "new_price": 10000}
    ]
    
    # 1. Test Promo Style
    ok, msg = print_pricetag_a4_sheet(sample_items, layout="Grid 6 Kolom", tag_style="PROMOSI KUNING", copies=1)
    assert ok is True
    
    # Cari file HTML yang baru digenerate di folder receipts
    receipts_files = [os.path.join("receipts", f) for f in os.listdir("receipts") if f.startswith("pricetag_a4_") and f.endswith(".html")]
    latest_file = max(receipts_files, key=os.path.getmtime)
    
    with open(latest_file, "r", encoding="utf-8") as f:
        html_promo = f.read()
        
    assert '<div class="grid-cell">' in html_promo, "Setiap label harus dibungkus dalam grid-cell"
    assert "border: 1px solid #000;" in html_promo, "Border kartu price tag harus garis lurus solid hitam"
    assert "border-right: 1px dashed" in html_promo, "Garis grid antar sel harus putus-putus"
    assert "border-bottom: 1px dashed" in html_promo, "Garis grid baris harus putus-putus"
    assert "repeat(6, 1fr)" in html_promo, "Harus menggunakan Grid 6 Kolom"
    
    # 2. Test Standard Style
    ok_std, _ = print_pricetag_a4_sheet(sample_items, layout="Grid 6 Kolom", tag_style="STANDAR PUTIH", copies=1)
    assert ok_std is True
    
    latest_file_std = max([os.path.join("receipts", f) for f in os.listdir("receipts") if f.startswith("pricetag_a4_") and f.endswith(".html")], key=os.path.getmtime)
    with open(latest_file_std, "r", encoding="utf-8") as f:
        html_std = f.read()
        
    assert '<div class="grid-cell">' in html_std
    assert "border: 1px solid #000;" in html_std
    assert "border-right: 1px dashed" in html_std

def test_pricetag_no_promo_price_integrity():
    """Memverifikasi bahwa produk tanpa promosi tetap mempertahankan harga asli (tidak berubah menjadi 17.000 dari 20.000)."""
    rexona_item = {
        "id": 1,
        "product_id": 65,
        "sku": "000123",
        "code": "00000065",
        "barcode": "8999999049461",
        "product_name": "REXONA RO INVISIBLE DRY +FRSH 45ML",
        "sell_price": 20000.0,
        "new_price": 20000.0
    }

    # 1. Test Thermal Printer Item Extraction (tanpa promo)
    from desktop.thermal_printer import _extract_pricetag_item_data
    data = _extract_pricetag_item_data(rexona_item, products=[rexona_item], promotions=[], customers=[])
    assert data["reg_price"] == 20000.0
    assert data["member_price"] == 20000.0
    assert data["period_str"] == "HARGA REGULER"

    # 2. Test A4 Sheet HTML Generation (tidak boleh ada 17.000 atau strike palsu)
    ok, _ = print_pricetag_a4_sheet([rexona_item], layout="Grid 6 Kolom", tag_style="PROMOSI KUNING", copies=1, promotions=[], customers=[])
    assert ok is True

    receipts_files = [os.path.join("receipts", f) for f in os.listdir("receipts") if f.startswith("pricetag_a4_") and f.endswith(".html")]
    latest_file = max(receipts_files, key=os.path.getmtime)
    with open(latest_file, "r", encoding="utf-8") as f:
        html_content = f.read()

    assert "17.000" not in html_content, "Tidak boleh ada harga fiktif 17.000"
    assert "17,000" not in html_content
    assert "20.000" in html_content, "Harga asli 20.000 harus tercetak"
    assert "HARGA PAS" in html_content, "Label harus menampilkan HARGA PAS saat tidak ada promosi"

    # 3. Test dengan Promosi Aktif (misal 15% promo resmi di database)
    promo_db = [{
        "id": 10,
        "product_id": 65,
        "is_active": 1,
        "discount_percent": 15.0,
        "start_date": "2026-09-01",
        "end_date": "2026-09-30"
    }]
    data_promo = _extract_pricetag_item_data(rexona_item, products=[rexona_item], promotions=promo_db, customers=[])
    assert data_promo["reg_price"] == 20000.0
    assert data_promo["member_price"] == 17000.0
    assert "09-01" in data_promo["period_str"]

