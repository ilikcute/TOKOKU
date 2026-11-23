import os
import json
import pytest
import tkinter as tk
from pathlib import Path
from unittest.mock import MagicMock
import desktop.views.barcode_print_view as bpv
from desktop.views.barcode_print_view import AddManualBarcodeDialog, BarcodePrintView


@pytest.fixture(scope="module")
def tk_root():
    try:
        root = tk.Tk()
        root.withdraw()
        yield root
        try:
            root.destroy()
        except Exception:
            pass
    except tk.TclError:
        pytest.skip("Headless environment tanpa display GUI")


def test_barcode_dialog_tabs_and_structure(tk_root):
    """Uji struktur 5 tab pada AddManualBarcodeDialog agar seragam dengan Cetak Price Tag."""
    parent_frame = tk.Frame(tk_root)
    parent_frame.catalog_cache = []
    parent_frame.category_cache = []
    parent_frame.queue_data = {}

    dlg = AddManualBarcodeDialog(parent_frame, on_add_product=lambda p, qty=1: None)

    assert hasattr(dlg, "notebook"), "Dialog wajib memiliki widget notebook ttk"
    assert hasattr(dlg, "tab_single"), "Dialog wajib memiliki tab_single (Scan Satuan)"
    assert hasattr(dlg, "tab_cat"), "Dialog wajib memiliki tab_cat (Per Kategori)"
    assert hasattr(dlg, "tab_rack"), "Dialog wajib memiliki tab_rack (Per Rak)"
    assert hasattr(dlg, "tab_promo"), "Dialog wajib memiliki tab_promo (Promosi Aktif)"
    assert hasattr(dlg, "tab_custom"), "Dialog wajib memiliki tab_custom (Input Curah/Custom)"
    assert hasattr(dlg, "tab_catalog"), "Dialog harus mempertahankan alias tab_catalog untuk backward compatibility"
    assert len(dlg.notebook.tabs()) == 5, f"Jumlah tab harus 5, ditemukan {len(dlg.notebook.tabs())}"

    # Uji helper _is_curah_prod
    assert dlg._is_curah_prod({"name": "Beras Rojolele Repack 5kg", "barcode": "0001", "unit": "KG"}) is True
    assert dlg._is_curah_prod({"name": "Susu Kotak Ultra 250ml", "barcode": "8992753210012", "unit": "PCS"}) is False

    dlg.destroy()
    parent_frame.destroy()


def test_barcode_view_batch_add_to_queue(tmp_path, monkeypatch, tk_root):
    """Uji fungsionalitas _add_products_batch_to_queue pada BarcodePrintView."""
    test_queue_file = tmp_path / "test_barcode_queue.json"
    monkeypatch.setattr(bpv, "_BARCODE_QUEUE_FILE", test_queue_file)

    view = BarcodePrintView(tk_root)
    view.queue_data.clear()

    prods_to_add = [
        ({"id": 101, "name": "Produk Batch 1", "barcode": "8990001", "code": "P-101", "sell_price": 5000, "unit": "PCS"}, 3),
        ({"id": 102, "name": "Produk Batch 2", "barcode": "8990002", "code": "P-102", "sell_price": 10000, "unit": "PCS"}, 5),
    ]

    added_cnt = view._add_products_batch_to_queue(prods_to_add)
    assert added_cnt == 2
    assert len(view.queue_data) == 2
    assert view.queue_data[101]["qty"] == 3
    assert view.queue_data[101]["selected"] is True
    assert view.queue_data[102]["qty"] == 5

    # Verifikasi persistensi ke file JSON
    assert test_queue_file.exists()
    with open(test_queue_file, "r", encoding="utf-8") as f:
        saved_data = json.load(f)
    assert "101" in saved_data
    assert saved_data["101"]["qty"] == 3
    assert saved_data["102"]["qty"] == 5

    view.destroy()


def test_barcode_paper_formats_options(tk_root):
    """Uji bahwa format kertas barcode hanya memuat format standar 33x15 mm dan A4."""
    view = BarcodePrintView(tk_root)
    expected_formats = (
        "Label Roll 33x15 mm (3 Line / Kolom)",
        "Label Roll 33x15 mm (2 Line / Kolom)",
        "Handbook Kasir A4 (Grid 4 Kolom)",
        "Handbook Kasir A4 (Grid 3 Kolom)"
    )
    assert view.cb_paper_mode["values"] == expected_formats

    # Buka dialog preview dengan dummy item
    from desktop.views.barcode_print_view import BarcodePrintPreviewDialog
    dummy_items = [
        {"product": {"id": 1, "name": "Produk 1", "barcode": "1111", "sell_price": 5000, "unit": "PCS"}, "qty": 1}
    ]
    dlg = BarcodePrintPreviewDialog(view, dummy_items, mode="Label Roll 33x15 mm (3 Line / Kolom)")
    assert dlg.paper_formats == list(expected_formats)
    assert dlg._paper_kind("Label Roll 33x15 mm (3 Line / Kolom)") == "label"
    assert dlg._paper_kind("Label Roll 33x15 mm (2 Line / Kolom)") == "label"
    assert dlg._paper_kind("Handbook Kasir A4 (Grid 4 Kolom)") == "a4"

    dlg.destroy()
    view.destroy()


def test_barcode_tspl_multiline_generation(monkeypatch):
    """Uji perintah TSPL multi-line (3-Line roll 106mm & 2-Line roll 73mm)."""
    import desktop.thermal_printer as tp

    captured_payloads = []

    def mock_send_raw(printer_name, data, doc_name=""):
        captured_payloads.append((printer_name, data.decode("ascii", errors="replace")))
        return True, "OK"

    monkeypatch.setattr(tp, "send_raw_to_printer", mock_send_raw)

    prods = [
        {"id": 1, "name": "Item A", "barcode": "8990001", "sell_price": 2500, "unit": "PCS"},
        {"id": 2, "name": "Item B", "barcode": "8990002", "sell_price": 5000, "unit": "PCS"},
        {"id": 3, "name": "Item C", "barcode": "8990003", "sell_price": 7500, "unit": "PCS"},
        {"id": 4, "name": "Item D", "barcode": "8990004", "sell_price": 10000, "unit": "PCS"},
    ]

    # 1. Test 3-Line (roll 106 mm)
    captured_payloads.clear()
    ok, msg = tp.print_barcode_labels_to_printer(
        expanded_products=prods,
        printer_name="TSC Label Printer",
        mode="Label Roll 33x15 mm (3 Line / Kolom)"
    )
    assert ok is True
    assert len(captured_payloads) == 1
    content_3line = captured_payloads[0][1]
    assert "SIZE 106 mm, 15 mm" in content_3line
    assert "GAP 2 mm, 0 mm" in content_3line
    # Baris 1 memuat 3 label (X: 18, 298, 578), baris 2 memuat 1 label (X: 18)
    assert "BARCODE 18" in content_3line
    assert "BARCODE 298" in content_3line
    assert "BARCODE 578" in content_3line

    # 2. Test 2-Line (roll 73 mm)
    captured_payloads.clear()
    ok, msg = tp.print_barcode_labels_to_printer(
        expanded_products=prods,
        printer_name="TSC Label Printer",
        mode="Label Roll 33x15 mm (2 Line / Kolom)"
    )
    assert ok is True
    assert len(captured_payloads) == 1
    content_2line = captured_payloads[0][1]
    assert "SIZE 73 mm, 15 mm" in content_2line
    assert "GAP 2 mm, 0 mm" in content_2line
    assert "BARCODE 26" in content_2line
    assert "BARCODE 306" in content_2line
