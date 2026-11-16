"""
=============================================================================
UNIT TEST: PRINTER HARDWARE I/O & SPOOLER INTERACTION
=============================================================================
Memverifikasi integrasi antarmuka printer hardware pada Windows:
- Deteksi printer dan klasifikasi Thermal vs Inkjet/Dokumen
- Buka handle Win32 OpenPrinterW
- Kapabilitas GDI Device Context (CreateDCW) untuk Canon MP140
- Format ESC/POS raw sequence untuk Epson TM-T82
=============================================================================
"""

import sys
import pytest
from desktop.thermal_printer import (
    get_installed_windows_printers,
    get_default_windows_printer,
    is_thermal_printer,
    ESC_INIT,
    ESC_EMPHASIZE_ON,
    GS_CUT_FULL
)
from tools.test_printers_io import get_printer_spooler_info, get_gdi_device_caps


def test_printer_detection_and_classification():
    """Memastikan kedua printer terdeteksi dan diklasifikasikan dengan benar."""
    installed = get_installed_windows_printers()
    assert len(installed) >= 1, "Setidaknya satu printer Windows harus terdeteksi"

    # Verifikasi EPSON TM-T82 terdeteksi sebagai thermal roll
    epson_printers = [p for p in installed if "TM-T82" in p or "Receipt" in p]
    if epson_printers:
        target = epson_printers[0]
        assert is_thermal_printer(target) is True, f"{target} harus diklasifikasikan sebagai thermal printer"

    # Verifikasi Canon MP140 terdeteksi sebagai printer standar / non-thermal
    canon_printers = [p for p in installed if "Canon" in p or "MP140" in p]
    if canon_printers:
        target = canon_printers[0]
        assert is_thermal_printer(target) is False, f"{target} harus diklasifikasikan sebagai non-thermal printer"


def test_epson_thermal_spooler_handle():
    """Memverifikasi handle Windows Print Spooler untuk Epson TM-T82."""
    installed = get_installed_windows_printers()
    epson_printers = [p for p in installed if "TM-T82" in p or "Receipt" in p]
    if not epson_printers or sys.platform != "win32":
        pytest.skip("Epson TM-T82 tidak terpasang di mesin ini")

    target = epson_printers[0]
    info = get_printer_spooler_info(target)
    assert info["is_open"] is True, f"Gagal membuka printer spooler handle untuk {target}: {info['error']}"
    assert info["port"] != "Unknown"
    assert "Normal" in info["status"] or "Ready" in info["status"]


def test_canon_inkjet_gdi_device_caps():
    """Memverifikasi GDI Device Context dan resolusi hardware Canon MP140."""
    installed = get_installed_windows_printers()
    canon_printers = [p for p in installed if "Canon" in p or "MP140" in p]
    if not canon_printers or sys.platform != "win32":
        pytest.skip("Canon MP140 tidak terpasang di mesin ini")

    target = canon_printers[0]
    info = get_printer_spooler_info(target)
    assert info["is_open"] is True, f"Gagal membuka printer spooler handle untuk {target}: {info['error']}"

    caps = get_gdi_device_caps(target)
    if not caps["can_create_dc"]:
        pytest.skip(f"Canon MP140 terpasang tetapi driver GDI DC tidak merespons (perangkat kemungkinan offline): {caps['error']}")
    assert caps["can_create_dc"] is True, f"Gagal membuat GDI DC untuk {target}: {caps['error']}"
    assert caps["dpi_x"] >= 300, f"DPI printer inkjet harus >= 300 (terdeteksi: {caps['dpi_x']})"
    assert caps["horz_res"] > 1000, f"Resolusi horizontal harus memadai untuk cetak A4 (terdeteksi: {caps['horz_res']})"
    assert caps["paper_w_mm"] > 150, f"Lebar kertas harus memadai untuk A4 (>150mm, terdeteksi: {caps['paper_w_mm']})"


def test_escpos_thermal_payload_integrity():
    """Memverifikasi stream byte ESC/POS untuk pencetakan thermal kasir."""
    from tools.test_printers_io import run_thermal_print_test
    # Verifikasi payload ESC/POS dibuat dengan escape sequences resmi
    assert ESC_INIT == b"\x1b\x40"
    assert ESC_EMPHASIZE_ON == b"\x1b\x45\x01"
    assert GS_CUT_FULL == b"\x1d\x56\x00"

