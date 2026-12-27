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
    """Uji perintah TSPL multi-line (header sekali, reset origin, center-aligned, 3-Line 103mm & 2-Line 68mm)."""
    import re
    import desktop.thermal_printer as tp

    captured_payloads = []

    def mock_send_raw(printer_name, data, doc_name=""):
        captured_payloads.append((printer_name, data.decode("ascii", errors="replace")))
        return True, "OK"

    monkeypatch.setattr(tp, "send_raw_to_printer", mock_send_raw)
    monkeypatch.setitem(tp.client_config, "barcode_label_calibration", dict(tp.DEFAULT_BARCODE_LABEL_CALIBRATION))

    prods = [
        {"id": 1, "name": "Item A", "barcode": "8990001", "sell_price": 2500, "unit": "PCS"},
        {"id": 2, "name": "Item B", "barcode": "8990002", "sell_price": 5000, "unit": "PCS"},
        {"id": 3, "name": "Item C", "barcode": "8990003", "sell_price": 7500, "unit": "PCS"},
        {"id": 4, "name": "Item D", "barcode": "8990004", "sell_price": 10000, "unit": "PCS"},
    ]

    # 1. Test 3-Line (3x33 + 2x2 = 103 mm), 4 produk = 2 baris cetak
    captured_payloads.clear()
    ok, msg = tp.print_barcode_labels_to_printer(
        expanded_products=prods,
        printer_name="TSC Label Printer",
        mode="Label Roll 33x15 mm (3 Line / Kolom)"
    )
    assert ok is True
    assert len(captured_payloads) == 1
    content_3line = captured_payloads[0][1]
    assert content_3line.count("SIZE 103 mm, 15 mm") == 1
    assert content_3line.count("GAP 2 mm, 0 mm") == 1
    assert content_3line.count("DIRECTION 1") == 1
    assert "REFERENCE 0,0" in content_3line
    assert "SHIFT 0" in content_3line
    assert "OFFSET 0 mm" in content_3line
    assert content_3line.count("CLS") == 2
    assert content_3line.count("PRINT 1, 1") == 2

    bc_xs = [int(x) for x in re.findall(r'BARCODE (\d+),', content_3line)]
    assert len(bc_xs) == 4
    # Baris 1: 3 kolom berjarak tepat 280 dots (35 mm), terpusat di dalam stiker 264 dots
    assert bc_xs[1] - bc_xs[0] == 280
    assert bc_xs[2] - bc_xs[1] == 280
    assert bc_xs[3] == bc_xs[0]
    assert 40 <= bc_xs[0] <= 120  # quiet zone kiri aman

    # Margin atas tidak lagi mepet 4 dots (terpusat vertikal di dalam 120 dots)
    text_ys = [int(y) for y in re.findall(r'TEXT \d+, (\d+),', content_3line)]
    assert min(text_ys) >= 10
    assert max(text_ys) <= 96

    # 2. Test 2-Line (2x33 + 2 = 68 mm)
    captured_payloads.clear()
    ok, msg = tp.print_barcode_labels_to_printer(
        expanded_products=prods,
        printer_name="TSC Label Printer",
        mode="Label Roll 33x15 mm (2 Line / Kolom)"
    )
    assert ok is True
    assert len(captured_payloads) == 1
    content_2line = captured_payloads[0][1]
    assert content_2line.count("SIZE 68 mm, 15 mm") == 1
    assert content_2line.count("GAP 2 mm, 0 mm") == 1
    assert content_2line.count("CLS") == 2
    bc_xs_2 = [int(x) for x in re.findall(r'BARCODE (\d+),', content_2line)]
    assert len(bc_xs_2) == 4
    assert bc_xs_2[1] - bc_xs_2[0] == 280
    assert bc_xs_2[2] == bc_xs_2[0]


def test_barcode_tspl_calibration_offsets_and_long_product_name(monkeypatch):
    """Kalibrasi gap kolom/baris & geser X/Y mengatur pitch, ukuran roll, serta aman dari koordinat negatif."""
    import re
    import desktop.thermal_printer as tp

    captured = []
    monkeypatch.setattr(tp, "send_raw_to_printer", lambda p, d, doc_name="": (captured.append(d.decode("ascii")), (True, "OK"))[1])

    prods = [
        {"id": 1, "name": "SAMPOERNA MILD 16", "barcode": "8999909096004", "sell_price": 38500},
        {"id": 2, "name": "SAMPOERNA AVOLUTION", "barcode": "8999909000377", "sell_price": 44500},
        {"id": 3, "name": "SAMPOERNA MENTOL 16", "barcode": "8999909000650", "sell_price": 36000},
    ]

    # Pitch 36 mm (33 + 3 mm gap kolom) + gap baris 3 mm + geser X +1.5 mm (+12 dots)
    ok, _ = tp.print_barcode_labels_to_printer(
        expanded_products=prods,
        printer_name="TSC Label Printer",
        mode="Label Roll 33x15 mm (3 Line / Kolom)",
        calibration={"col_gap_mm": 3.0, "row_gap_mm": 3.0, "offset_x_mm": 1.5, "offset_y_mm": 0.5},
    )
    assert ok is True
    tspl = captured[-1]
    assert "SIZE 105 mm, 15 mm" in tspl
    assert "GAP 3 mm, 0 mm" in tspl
    assert '"SAMPOERNA AVOLUTION"' in tspl
    assert '"SAMPOERNA MENTOL 16"' in tspl

    bc_xs = [int(x) for x in re.findall(r'BARCODE (\d+),', tspl)]
    assert len(bc_xs) == 3
    assert bc_xs[1] - bc_xs[0] == 288  # 36 mm * 8 dots/mm
    assert bc_xs[2] - bc_xs[1] == 288

    # Uji geser negatif ekstrem tetap ter-clamp >= 0 (tidak ada koordinat negatif di TSPL)
    ok2, _ = tp.print_barcode_labels_to_printer(
        expanded_products=prods[:1],
        printer_name="TSC Label Printer",
        mode="Label Roll 33x15 mm (3 Line / Kolom)",
        calibration={"col_gap_mm": 2.0, "row_gap_mm": 2.0, "offset_x_mm": -15.0, "offset_y_mm": -10.0},
    )
    assert ok2 is True
    assert not re.search(r'(?:TEXT|BARCODE)\s+-\d+|(?:TEXT|BARCODE)\s+\d+,\s*-\d+', captured[-1])


def test_barcode_preview_dialog_calibration_controls_and_test_row(monkeypatch, tk_root):
    """Dialog preview menampilkan kalibrasi khusus mode Label, menyimpan config, dan Tes 1 Baris mencetak 1 baris penuh."""
    from desktop.views.barcode_print_view import BarcodePrintPreviewDialog

    saved_updates = []
    printed_calls = []

    monkeypatch.setattr(bpv, "update_client_config", lambda upd, save=True: saved_updates.append(upd) or True)
    monkeypatch.setattr(
        bpv,
        "print_barcode_labels_to_printer",
        lambda **kw: (printed_calls.append(kw), (True, "OK"))[1],
    )
    monkeypatch.setattr(bpv.messagebox, "showinfo", lambda *a, **kw: None)
    monkeypatch.setattr(
        bpv,
        "run_in_background",
        lambda fn, on_done=None, on_error=None, **kw: on_done(fn()) if on_done else fn(),
    )

    view = BarcodePrintView(tk_root)
    dummy_items = [
        {"product": {"id": 1, "name": "SAMPOERNA AVOLUTION", "barcode": "8999909000377", "sell_price": 44500, "unit": "PCS"}, "qty": 1}
    ]
    dlg = BarcodePrintPreviewDialog(view, dummy_items, mode="Label Roll 33x15 mm (3 Line / Kolom)")
    dlg.update_idletasks()

    # Tampil di mode Label, sembunyi saat pindah ke A4
    assert dlg.cal_frame.grid_info() != {}
    dlg.cb_paper_format.set("Handbook Kasir A4 (Grid 4 Kolom)")
    dlg._on_paper_format_changed()
    assert dlg.cal_frame.grid_info() == {}

    # Kembali ke 3-Line, isi koma desimal Indonesia, lalu Tes 1 Baris
    dlg.cb_paper_format.set("Label Roll 33x15 mm (3 Line / Kolom)")
    dlg._on_paper_format_changed()
    assert dlg.cal_frame.grid_info() != {}

    dlg.ent_cal_col_gap.delete(0, "end")
    dlg.ent_cal_col_gap.insert(0, "3")
    dlg.ent_cal_row_gap.delete(0, "end")
    dlg.ent_cal_row_gap.insert(0, "2,5")
    dlg.ent_cal_offset_x.delete(0, "end")
    dlg.ent_cal_offset_x.insert(0, "1,5")
    dlg.ent_cal_offset_y.delete(0, "end")
    dlg.ent_cal_offset_y.insert(0, "-0,5")

    dlg._test_print_one_row()
    assert len(printed_calls) == 1
    assert len(printed_calls[0]["expanded_products"]) == 3  # 1 baris penuh 3 kolom walau antrean 1 item
    cal_sent = printed_calls[0]["calibration"]
    assert cal_sent["col_gap_mm"] == 3.0
    assert cal_sent["row_gap_mm"] == 2.5
    assert cal_sent["offset_x_mm"] == 1.5
    assert cal_sent["offset_y_mm"] == -0.5
    assert saved_updates[-1]["barcode_label_calibration"] == cal_sent

    # Reset mengembalikan nilai default
    dlg._reset_calibration()
    assert dlg.ent_cal_col_gap.get() == "2"
    assert dlg.ent_cal_offset_x.get() == "0"

    dlg.destroy()
    view.destroy()


def test_barcode_preview_horizontal_scrollbar_spans_below_canvas(tk_root):
    """Scrollbar horizontal preview harus ter-pack sebelum canvas agar membentang penuh di bawah preview."""
    from tkinter import ttk
    from desktop.views.barcode_print_view import BarcodePrintPreviewDialog

    view = BarcodePrintView(tk_root)
    dummy_items = [
        {"product": {"id": 1, "name": "Produk 1", "barcode": "8990001", "sell_price": 5000, "unit": "PCS"}, "qty": 1}
    ]
    dlg = BarcodePrintPreviewDialog(view, dummy_items, mode="Label Roll 33x15 mm (3 Line / Kolom)")
    dlg.update_idletasks()
    dlg.update()

    # 1. Verifikasi urutan pack (pack_slaves) di BarcodePrintView (main preview)
    p_slaves = view.paper_canvas.master.pack_slaves()
    sb_x_main = [w for w in p_slaves if isinstance(w, ttk.Scrollbar) and str(w.cget("orient")) == "horizontal"][0]
    assert p_slaves.index(sb_x_main) < p_slaves.index(view.paper_canvas)

    # 2. Verifikasi urutan pack, ukuran, dan posisi aktual di BarcodePrintPreviewDialog
    d_slaves = dlg.canvas.master.pack_slaves()
    sb_x_dlg = [w for w in d_slaves if isinstance(w, ttk.Scrollbar) and str(w.cget("orient")) == "horizontal"][0]
    assert d_slaves.index(sb_x_dlg) < d_slaves.index(dlg.canvas)
    assert sb_x_dlg.winfo_width() >= dlg.canvas.winfo_width() - 2
    assert sb_x_dlg.winfo_y() >= dlg.canvas.winfo_y() + dlg.canvas.winfo_height() - 2

    dlg.destroy()
    view.destroy()


def test_barcode_queue_json_reload_click_and_readd(tmp_path, monkeypatch, tk_root):
    """ID numerik dari JSON string key tetap bisa diklik, tampil [x]/[ ], dan tidak duplikat saat ditambah ulang."""
    test_queue_file = tmp_path / "test_reload_queue.json"
    test_queue_file.write_text(json.dumps({
        "101": {
            "product": {"id": 101, "name": "Beras Curah", "code": "00000101", "sell_price": 15000, "unit": "KG"},
            "qty": 2,
            "selected": True,
        }
    }), encoding="utf-8")
    monkeypatch.setattr(bpv, "_BARCODE_QUEUE_FILE", test_queue_file)

    view = BarcodePrintView(tk_root)
    assert 101 in view.queue_data
    assert view.tree.item("101", "values")[0] == "[x]"

    monkeypatch.setattr(view.tree, "identify", lambda what, x, y: "cell")
    monkeypatch.setattr(view.tree, "identify_column", lambda x: "#1")
    monkeypatch.setattr(view.tree, "identify_row", lambda y: "101")
    view._on_tree_click(type("E", (), {"x": 10, "y": 10})())
    assert view.queue_data[101]["selected"] is False
    assert view.tree.item("101", "values")[0] == "[ ]"

    # Re-add produk yang sama tidak boleh crash TclError (duplicate iid)
    view._add_product_to_queue({"id": 101, "name": "Beras Curah", "code": "00000101", "sell_price": 15000, "unit": "KG"}, qty=4)
    assert view.queue_data[101]["qty"] == 4
    assert list(view.tree.get_children()).count("101") == 1
    view.destroy()


def test_barcode_preview_dialog_unpacks_printer_tuple(monkeypatch, tk_root):
    """detect_installed_printers() mengembalikan tuple (list, default) dan harus di-unpack ke Combobox."""
    from desktop.views.barcode_print_view import BarcodePrintPreviewDialog

    monkeypatch.setattr(bpv, "detect_installed_printers", lambda: (["Printer A", "Printer B"], "Printer B"))
    monkeypatch.setattr(bpv, "get_default_windows_printer", lambda: "Printer B")

    view = BarcodePrintView(tk_root)
    dummy_items = [
        {"product": {"id": 1, "name": "Produk 1", "barcode": "8990001", "sell_price": 5000, "unit": "PCS"}, "qty": 1}
    ]
    dlg = BarcodePrintPreviewDialog(view, dummy_items, mode="Handbook Kasir A4 (Grid 4 Kolom)")
    assert tuple(dlg.cb_printer["values"]) == ("Printer A", "Printer B")
    assert dlg.cb_printer.get() == "Printer B"
    dlg.destroy()
    view.destroy()


def test_generate_barcode_pdf_pages_plu_fallback(monkeypatch):
    """Produk tanpa barcode pabrikan tetap merender barcode dari PLU/kode di Preview PDF."""
    assert bpv._resolve_barcode_str({"id": 77, "code": "00000077", "barcode": None}) == "00000077"
    seen_texts = []
    orig_fit = bpv._fit_barcode_image

    def spy_fit(text, *args, **kwargs):
        seen_texts.append(text)
        return orig_fit(text, *args, **kwargs)

    monkeypatch.setattr(bpv, "_fit_barcode_image", spy_fit)
    pages = bpv.generate_barcode_pdf_pages([
        {"id": 77, "code": "00000077", "barcode": None, "name": "Beras Curah 5KG", "sell_price": 65000}
    ])
    assert len(pages) == 1
    assert seen_texts == ["00000077"]


def test_desktop_has_zero_horizontal_scrollbar_pack_order_bugs():
    """Pastikan tidak ada widget konten side=left yang di-pack sebelum Scrollbar horizontal side=bottom."""
    import ast, pathlib
    views_dir = pathlib.Path(__file__).resolve().parents[1] / "desktop" / "views"
    bugs = []
    for p in sorted(views_dir.glob("*.py")):
        tree = ast.parse(p.read_text(encoding="utf-8", errors="ignore"))
        for node in ast.walk(tree):
            if not isinstance(node, ast.FunctionDef):
                continue
            widgets = {}
            for sub in ast.walk(node):
                if isinstance(sub, ast.Assign) and len(sub.targets) == 1 and isinstance(sub.value, ast.Call):
                    cname = ast.unparse(sub.value.func)
                    parent = ast.unparse(sub.value.args[0]) if sub.value.args else ""
                    if "Scrollbar" in cname:
                        orient = "".join(ast.unparse(k.value) for k in sub.value.keywords if k.arg == "orient")
                        widgets[ast.unparse(sub.targets[0])] = ("Scrollbar", parent, orient)
                    elif any(w in cname for w in ("Treeview", "Canvas", "Text", "Listbox")):
                        widgets[ast.unparse(sub.targets[0])] = (cname, parent, "")
            packs = []
            for sub in ast.walk(node):
                if isinstance(sub, ast.Call) and isinstance(sub.func, ast.Attribute) and sub.func.attr == "pack":
                    tgt = ast.unparse(sub.func.value)
                    kw = {k.arg: ast.unparse(k.value) for k in sub.keywords if k.arg}
                    if tgt in widgets:
                        packs.append((sub.lineno, tgt, widgets[tgt], kw))
            packs.sort(key=lambda x: x[0])
            by_parent = {}
            for item in packs:
                by_parent.setdefault(item[2][1], []).append(item)
            for items in by_parent.values():
                for idx, (ln, tgt, info, _) in enumerate(items):
                    if info[0] == "Scrollbar" and "horizontal" in info[2]:
                        for p_ln, p_tgt, p_info, p_kw in items[:idx]:
                            if p_info[0] != "Scrollbar" and any(s in p_kw.get("side", "top") for s in ("left", "right")):
                                bugs.append(f"{p.name}:{p_ln}->{ln} ({p_tgt} before {tgt})")
    assert not bugs, f"Scrollbar horizontal ter-pack setelah konten: {bugs}"
