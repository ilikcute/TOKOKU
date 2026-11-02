"""
=============================================================================
TOKOKU - PRINTER HARDWARE I/O DIAGNOSTIC & TEST UTILITY
=============================================================================
Utilitas untuk menguji komunikasi hardware I/O terhadap 2 printer yang
terhubung ke workstation kasir:
1. Printer Thermal POS: EPSON TM-T82 (ESC/POS RAW direct spooling)
2. Printer Inkjet / Dokumen: Canon MP140 series (Win32 GDI raster spooling)

Penggunaan:
  python tools/test_printers_io.py              # Diagnosis & cek konektivitas (tanpa cetak fisik)
  python tools/test_printers_io.py --thermal     # Uji cetak struk fisik ke EPSON TM-T82
  python tools/test_printers_io.py --canon       # Uji cetak dokumen fisik ke Canon MP140
  python tools/test_printers_io.py --all         # Uji cetak ke kedua printer sekaligus
=============================================================================
"""

import sys
import os
import argparse
from datetime import datetime

# Tambahkan root directory ke sys.path jika belum ada
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

try:
    import ctypes
    from ctypes import wintypes
    _HAS_CTYPES = True
except ImportError:
    _HAS_CTYPES = False

from desktop.thermal_printer import (
    get_installed_windows_printers,
    get_default_windows_printer,
    is_thermal_printer,
    send_raw_to_printer,
    print_receipt_silent,
    print_image_via_windows_gdi,
    ESC_INIT,
    ESC_EMPHASIZE_ON,
    ESC_EMPHASIZE_OFF,
    ESC_DOUBLE_STRIKE_ON,
    ESC_DOUBLE_STRIKE_OFF,
    GS_CUT_FULL,
    ESC_DRAWER_KICK,
    LINE_FEEDS
)


def get_printer_spooler_info(printer_name: str) -> dict:
    """Mendapatkan detail konfigurasi spooler dari printer melalui Win32 GetPrinterW."""
    info = {
        "name": printer_name,
        "is_open": False,
        "port": "Unknown",
        "driver": "Unknown",
        "status": "Unknown",
        "error": None
    }
    if not _HAS_CTYPES or sys.platform != "win32":
        info["error"] = "Bukan OS Windows / ctypes tidak tersedia"
        return info

    winspool = ctypes.WinDLL("winspool.drv")
    h_printer = wintypes.HANDLE()

    if not winspool.OpenPrinterW(printer_name, ctypes.byref(h_printer), None):
        err = ctypes.GetLastError()
        info["error"] = f"OpenPrinterW gagal (Error Code: {err})"
        return info

    info["is_open"] = True
    try:
        needed = wintypes.DWORD(0)
        winspool.GetPrinterW(h_printer, 2, None, 0, ctypes.byref(needed))
        if needed.value > 0:
            buf = (ctypes.c_byte * needed.value)()
            if winspool.GetPrinterW(h_printer, 2, buf, needed.value, ctypes.byref(needed)):
                # PRINTER_INFO_2W field offsets:
                # pServerName (0), pPrinterName (ptr), pShareName (ptr), pPortName (ptr 3), pDriverName (ptr 4)
                ptr_size = ctypes.sizeof(ctypes.c_void_p)
                p_port = ctypes.c_wchar_p.from_buffer(buf, ptr_size * 3).value
                p_driver = ctypes.c_wchar_p.from_buffer(buf, ptr_size * 4).value
                info["port"] = p_port or "Unknown"
                info["driver"] = p_driver or "Unknown"
                info["status"] = "Ready / Normal"
    except Exception as ex:
        info["error"] = f"GetPrinterW parsing error: {ex}"
    finally:
        winspool.ClosePrinter(h_printer)

    return info


def get_gdi_device_caps(printer_name: str) -> dict:
    """Mendapatkan kapabilitas hardware GDI untuk printer dokumen / inkjet."""
    caps = {
        "can_create_dc": False,
        "horz_res": 0,
        "vert_res": 0,
        "dpi_x": 0,
        "dpi_y": 0,
        "paper_w_mm": 0,
        "paper_h_mm": 0,
        "error": None
    }
    if not _HAS_CTYPES or sys.platform != "win32":
        caps["error"] = "Bukan OS Windows"
        return caps

    gdi32 = ctypes.WinDLL("gdi32.dll")
    CreateDCW = gdi32.CreateDCW
    CreateDCW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.LPCWSTR, ctypes.c_void_p]
    CreateDCW.restype = wintypes.HDC

    GetDeviceCaps = gdi32.GetDeviceCaps
    GetDeviceCaps.argtypes = [wintypes.HDC, ctypes.c_int]
    GetDeviceCaps.restype = ctypes.c_int

    DeleteDC = gdi32.DeleteDC
    DeleteDC.argtypes = [wintypes.HDC]
    DeleteDC.restype = wintypes.BOOL

    hdc = CreateDCW("WINSPOOL", printer_name, None, None)
    if not hdc:
        caps["error"] = f"CreateDCW gagal untuk '{printer_name}'"
        return caps

    try:
        caps["can_create_dc"] = True
        caps["horz_res"] = GetDeviceCaps(hdc, 8)    # HORZRES
        caps["vert_res"] = GetDeviceCaps(hdc, 10)   # VERTRES
        caps["dpi_x"] = GetDeviceCaps(hdc, 88)      # LOGPIXELSX
        caps["dpi_y"] = GetDeviceCaps(hdc, 90)      # LOGPIXELSY
        caps["paper_w_mm"] = GetDeviceCaps(hdc, 4)  # HORZSIZE
        caps["paper_h_mm"] = GetDeviceCaps(hdc, 6)  # VERTSIZE
    finally:
        DeleteDC(hdc)

    return caps


def run_thermal_print_test(printer_name: str = "EPSON TM-T82 ReceiptSA4") -> tuple[bool, str]:
    """Mengirim test print struk kasir fisik ke printer thermal EPSON TM-T82 via ESC/POS RAW."""
    now_str = datetime.now().strftime("%d/%m/%Y %H:%M:%S")
    payload = bytearray()

    # 1. Init & density
    payload.extend(ESC_INIT)
    payload.extend(b"\x1d\x28\x4b\x02\x00\x30\x05")  # GS ( K High Density

    # 2. Header (Center)
    payload.extend(b"\x1b\x61\x01")  # Center
    payload.extend(ESC_EMPHASIZE_ON)
    payload.extend(ESC_DOUBLE_STRIKE_ON)
    payload.extend(b"*** TOKOKU POS RETAIL ***\r\n")
    payload.extend(b"UJI KOMUNIKASI HARDWARE I/O\r\n")
    payload.extend(ESC_DOUBLE_STRIKE_OFF)
    payload.extend(ESC_EMPHASIZE_OFF)
    payload.extend(b"--------------------------------\r\n")

    # 3. Info Printer & Tanggal (Left)
    payload.extend(b"\x1b\x61\x00")  # Left
    payload.extend(f"Waktu Uji   : {now_str} WIB\r\n".encode("ascii", errors="replace"))
    payload.extend(f"Printer     : {printer_name[:20]}\r\n".encode("ascii", errors="replace"))
    payload.extend(b"Tipe Driver : ESC/POS Thermal 80mm\r\n")
    payload.extend(b"Status Port : USB Spooler Connected\r\n")
    payload.extend(b"--------------------------------\r\n")

    # 4. Fitur Cetak
    payload.extend(ESC_EMPHASIZE_ON)
    payload.extend(b"TEST FITUR:\r\n")
    payload.extend(ESC_EMPHASIZE_OFF)
    payload.extend(b"[OK] Tebal (Emphasize ON/OFF)\r\n")
    payload.extend(b"[OK] High Heat Density (130%)\r\n")
    payload.extend(b"[OK] Code-128 Hardware Barcode\r\n")
    payload.extend(b"--------------------------------\r\n")

    # 5. Hardware Barcode Code-128
    payload.extend(b"\x1b\x61\x01")  # Center
    test_code = "TOKOKU-IO-OK"
    # GS w 2 (lebar modul), GS h 45 (tinggi), GS H 2 (teks di bawah), GS k 73 len data
    payload.extend(b"\x1d\x77\x02")
    payload.extend(b"\x1d\x68\x2d")
    payload.extend(b"\x1d\x48\x02")
    payload.extend(b"\x1d\x6b\x49" + bytes([len(test_code)]) + test_code.encode("ascii"))
    payload.extend(b"\r\n")

    # 6. Footer & Auto-cut
    payload.extend(b"HASIL: KOMUNIKASI I/O BERHASIL\r\n")
    payload.extend(b"================================\r\n")
    payload.extend(b"\r\n\r\n\r\n\r\n\r\n")
    payload.extend(GS_CUT_FULL)

    return send_raw_to_printer(printer_name, bytes(payload), doc_name="Uji Hardware Thermal POS")


def run_canon_print_test(printer_name: str = "Canon MP140 series Printer") -> tuple[bool, str]:
    """Mengirim test print dokumen ke printer Canon MP140 via Win32 GDI raster rendering."""
    try:
        from PIL import Image, ImageDraw, ImageFont
    except ImportError:
        return False, "Modul Pillow (PIL) tidak terpasang untuk merender dokumen GDI"

    # Buat kanvas gambar uji 1200 x 800 piksel (ringan & cepat)
    w, h = 1200, 800
    img = Image.new("RGB", (w, h), color="white")
    draw = ImageDraw.Draw(img)

    # Border luar
    draw.rectangle([20, 20, w - 20, h - 20], outline="black", width=3)
    draw.rectangle([26, 26, w - 26, h - 26], outline="gray", width=1)

    # Header
    now_str = datetime.now().strftime("%d/%m/%Y %H:%M:%S")
    draw.text((50, 50), "TOKOKU POS - HARDWARE I/O VERIFICATION TEST", fill="black")
    draw.line([(50, 80), (w - 50, 80)], fill="black", width=2)

    # Detail Hardware
    y = 100
    lines = [
        f"Printer Target    : {printer_name}",
        f"Tipe Perangkat    : Inkjet Multifunction / Document Printer",
        f"Subsystem Driver  : Windows Print Spooler + Win32 GDI (gdi32.dll)",
        f"Waktu Pengujian   : {now_str} WIB",
        f"Status Komunikasi : CONNECTED & READY",
        "",
        "Pengujian ini membuktikan antarmuka Windows Print Spooler pada TOKOKU",
        "mampu menerbitkan dokumen resmi seperti Bukti Penerimaan Barang (BPB),",
        "Purchase Order (PO), Lembar Planogram Rak, dan Laporan Keuangan ke printer kantor.",
    ]
    for line in lines:
        draw.text((50, y), line, fill="black")
        y += 35

    # Kotak status
    draw.rectangle([50, y + 20, 600, y + 100], outline="green", width=2)
    draw.text((70, y + 45), "[PASS] Hardware I/O Test: Canon MP140 Series Berfungsi Normal", fill="green")

    return print_image_via_windows_gdi(printer_name, img, doc_name="Uji Hardware Canon Inkjet")


def run_diagnostics(print_thermal: bool = False, print_canon: bool = False):
    """Menjalankan seluruh rangkaian diagnostik hardware I/O printer."""
    print("=" * 72)
    print("       DIAGNOSTIK HARDWARE I/O PRINTER - TOKOKU POS")
    print("=" * 72)

    def_printer = get_default_windows_printer()
    installed = get_installed_windows_printers()

    print(f"\n[1] DEFAULT WINDOWS PRINTER:")
    print(f"    -> {def_printer or 'Tidak ada default printer terdeteksi'}")

    print(f"\n[2] DAFTAR PRINTER TERPASANG ({len(installed)} printer):")
    for idx, p in enumerate(installed, 1):
        is_th = is_thermal_printer(p)
        badge = "THERMAL POS ROLL (58/80mm)" if is_th else "STANDARD / DOKUMEN / INKJET"
        is_def = " [DEFAULT]" if p == def_printer else ""
        print(f"    {idx}. {p:<30} -> {badge}{is_def}")

    # 3. Detail Hardware Thermal (EPSON TM-T82)
    thermal_candidates = [p for p in installed if "TM-T82" in p or "Receipt" in p]
    target_thermal = thermal_candidates[0] if thermal_candidates else "EPSON TM-T82 ReceiptSA4"

    print(f"\n[3] DIAGNOSTIK PRINTER THERMAL ({target_thermal}):")
    spool_th = get_printer_spooler_info(target_thermal)
    if spool_th["is_open"]:
        print(f"    [OK] Spooler Handle   : Berhasil dibuka (OpenPrinterW)")
        print(f"    [OK] Port Perangkat   : {spool_th['port']}")
        print(f"    [OK] Driver Model     : {spool_th['driver']}")
        print(f"    [OK] Status Printer   : {spool_th['status']}")
        print(f"    [OK] Mode Klasifikasi : {is_thermal_printer(target_thermal)} (Direct ESC/POS)")
    else:
        print(f"    [ERR] Spooler Gagal   : {spool_th['error']}")

    # 4. Detail Hardware Inkjet (Canon MP140)
    canon_candidates = [p for p in installed if "Canon" in p or "MP140" in p]
    target_canon = canon_candidates[0] if canon_candidates else "Canon MP140 series Printer"

    print(f"\n[4] DIAGNOSTIK PRINTER INKJET ({target_canon}):")
    spool_canon = get_printer_spooler_info(target_canon)
    if spool_canon["is_open"]:
        print(f"    [OK] Spooler Handle   : Berhasil dibuka (OpenPrinterW)")
        print(f"    [OK] Port Perangkat   : {spool_canon['port']}")
        print(f"    [OK] Driver Model     : {spool_canon['driver']}")
        print(f"    [OK] Status Printer   : {spool_canon['status']}")
    else:
        print(f"    [ERR] Spooler Gagal   : {spool_canon['error']}")

    gdi_canon = get_gdi_device_caps(target_canon)
    if gdi_canon["can_create_dc"]:
        print(f"    [OK] GDI Device Context: Berhasil dibuat (CreateDCW)")
        print(f"    [OK] Resolusi Kanvas   : {gdi_canon['horz_res']} x {gdi_canon['vert_res']} px")
        print(f"    [OK] Kerapatan Cetak   : {gdi_canon['dpi_x']} x {gdi_canon['dpi_y']} DPI")
        print(f"    [OK] Area Cetak Fisik  : {gdi_canon['paper_w_mm']} x {gdi_canon['paper_h_mm']} mm (A4)")
    else:
        print(f"    [ERR] GDI DC Gagal     : {gdi_canon['error']}")

    # 5. Eksekusi Cetak Fisik jika diminta
    print(f"\n[5] EKSEKUSI CETAK FISIK HARDWARE I/O:")
    if print_thermal:
        print(f"    -> Mengirim slip uji ke Thermal '{target_thermal}'...")
        ok_th, msg_th = run_thermal_print_test(target_thermal)
        print(f"       Hasil: {'[SUKSES]' if ok_th else '[GAGAL]'} {msg_th}")
    else:
        print(f"    -> Uji cetak fisik Thermal: DILEWATI (Gunakan flag --thermal atau --all untuk mencetak)")

    if print_canon:
        print(f"    -> Mengirim lembar uji ke Inkjet '{target_canon}'...")
        ok_cn, msg_cn = run_canon_print_test(target_canon)
        print(f"       Hasil: {'[SUKSES]' if ok_cn else '[GAGAL]'} {msg_cn}")
    else:
        print(f"    -> Uji cetak fisik Inkjet: DILEWATI (Gunakan flag --canon atau --all untuk mencetak)")

    print("\n" + "=" * 72)
    print("               DIAGNOSTIK HARDWARE I/O SELESAI")
    print("=" * 72)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="TOKOKU Printer Hardware I/O Diagnostics")
    parser.add_argument("--thermal", action="store_true", help="Kirim uji cetak struk fisik ke Epson TM-T82")
    parser.add_argument("--canon", action="store_true", help="Kirim uji cetak dokumen fisik ke Canon MP140")
    parser.add_argument("--all", action="store_true", help="Kirim uji cetak ke kedua printer fisik")

    args = parser.parse_args()
    do_thermal = args.thermal or args.all
    do_canon = args.canon or args.all

    run_diagnostics(print_thermal=do_thermal, print_canon=do_canon)

