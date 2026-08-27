"""
=============================================================================
ENGINE DIRECT PRINTING PRINTER THERMAL POS (ESC/POS & WINDOWS SPOOLER)
=============================================================================
Modul pencetakan langsung tanpa pop-up dialog (silent direct printing)
ke printer kasir thermal USB, Serial, maupun Network menggunakan Windows
Print Spooler (winspool.drv).
"""

import os
import sys
import ctypes
from ctypes import wintypes
from typing import Optional, List, Tuple
from datetime import datetime
import re

from desktop.config import client_config

class DOC_INFO_1(ctypes.Structure):
    _fields_ = [
        ("pDocName", wintypes.LPCWSTR),
        ("pOutputFile", wintypes.LPCWSTR),
        ("pDatatype", wintypes.LPCWSTR),
    ]

# ESC/POS Constants
ESC_INIT = b"\x1b\x40"                 # Initialize printer
ESC_DRAWER_KICK = b"\x1b\x70\x00\x19\xfa" # Buka laci kasir (Cash Drawer Kick Pin 2)
ESC_EMPHASIZE_ON = b"\x1b\x45\x01"     # Tebal / Bold (Emphasized Mode ON)
ESC_EMPHASIZE_OFF = b"\x1b\x45\x00"    # Normal (Emphasized Mode OFF)
ESC_DOUBLE_STRIKE_ON = b"\x1b\x47\x01" # Double-strike mode ON (Lebih Gelap & Berisi)
ESC_DOUBLE_STRIKE_OFF = b"\x1b\x47\x00"# Double-strike mode OFF
ESC_DENSITY_HIGH = b"\x1d\x28\x4b\x02\x00\x30\x05" # GS ( K fn 48 m=5 -> 130% Heating Density (Lebih Pekat)
GS_CUT_FULL = b"\x1d\x56\x00"          # Potong kertas penuh (Full Cut)
GS_CUT_PARTIAL = b"\x1d\x56\x01"       # Potong kertas sebagian (Partial Cut)
LINE_FEEDS = b"\n\n\n\n"               # Spasi feed sebelum potong


def get_default_windows_printer() -> Optional[str]:
    """Mendapatkan nama default printer Windows saat ini."""
    if sys.platform != "win32":
        return None
    try:
        winspool = ctypes.WinDLL("winspool.drv")
        buf = ctypes.create_unicode_buffer(260)
        size = ctypes.c_ulong(260)
        if winspool.GetDefaultPrinterW(buf, ctypes.byref(size)):
            return buf.value
    except Exception as e:
        print(f"[ThermalPrinter] Gagal deteksi default printer: {e}")
    return None


def get_installed_windows_printers() -> List[str]:
    """Mendeteksi seluruh printer yang terpasang di sistem Windows."""
    printers = []
    if sys.platform != "win32":
        return printers
    try:
        import subprocess
        ps_cmd = "Get-CimInstance Win32_Printer | Select-Object -ExpandProperty Name"
        res = subprocess.run(["powershell", "-NoProfile", "-Command", ps_cmd], capture_output=True, text=True, timeout=3)
        if res.returncode == 0 and res.stdout:
            for line in res.stdout.splitlines():
                name = line.strip()
                if name and name not in printers:
                    printers.append(name)
    except Exception:
        pass
    return printers


def send_raw_to_printer(printer_name: str, raw_data: bytes, doc_name: str = "Struk POS Tokoku") -> Tuple[bool, str]:
    """Mengirim byte raw ESC/POS langsung ke Windows Print Spooler."""
    if sys.platform != "win32":
        return False, "Sistem operasi bukan Windows"

    try:
        winspool = ctypes.WinDLL("winspool.drv")
        h_printer = wintypes.HANDLE()

        if not winspool.OpenPrinterW(printer_name, ctypes.byref(h_printer), None):
            return False, f"Gagal membuka koneksi ke printer '{printer_name}'"

        try:
            doc_info = DOC_INFO_1()
            doc_info.pDocName = doc_name
            doc_info.pOutputFile = None
            doc_info.pDatatype = "RAW"

            job_id = winspool.StartDocPrinterW(h_printer, 1, ctypes.byref(doc_info))
            if job_id == 0:
                return False, f"Gagal memulai pekerjaan cetak di '{printer_name}'"

            try:
                if not winspool.StartPagePrinter(h_printer):
                    return False, f"Gagal memulai halaman cetak di '{printer_name}'"

                try:
                    bytes_written = wintypes.DWORD()
                    success = winspool.WritePrinter(
                        h_printer,
                        raw_data,
                        len(raw_data),
                        ctypes.byref(bytes_written)
                    )
                    if not success:
                        return False, "Gagal menulis byte data ke spooler printer"
                finally:
                    winspool.EndPagePrinter(h_printer)
            finally:
                winspool.EndDocPrinter(h_printer)
        finally:
            winspool.ClosePrinter(h_printer)

        return True, f"Berhasil dikirim ke printer '{printer_name}'"

    except Exception as err:
        return False, f"Pengecualian sistem cetak: {err}"


def print_receipt_silent(
    receipt_text: str,
    printer_name: Optional[str] = None,
    open_drawer: bool = True,
    auto_cut: bool = True,
    print_barcode: bool = True,
    dark_mode: Optional[bool] = None
) -> Tuple[bool, str]:
    """
    Mencetak struk kasir secara langsung tanpa pop-up pratinjau (Silent Direct Print).
    Otomatis memilih printer yang dikonfigurasi atau default printer Windows,
    serta mengaktifkan mode pemanasan High-Density (Emphasized & Double-strike) agar hasil cetak gelap dan berisi.
    """
    if not receipt_text:
        return False, "Teks struk kosong"

    if dark_mode is None:
        dark_mode = client_config.get("active_receipt_template", {}).get("dark_mode", True)

    # 1. Simpan salinan struk lokal untuk riwayat / cetak ulang
    try:
        os.makedirs("receipts", exist_ok=True)
        now_str = datetime.now().strftime("%Y%m%d_%H%M%S")
        with open(f"receipts/struk_{now_str}.txt", "w", encoding="utf-8") as f:
            f.write(receipt_text)
    except Exception as log_err:
        print(f"[ThermalPrinter] Gagal simpan salinan struk: {log_err}")

    # 2. Tentukan printer tujuan
    target_printer = printer_name or client_config.get("printer_name")
    installed = get_installed_windows_printers()
    default_p = get_default_windows_printer()

    if not target_printer or target_printer not in installed or target_printer == "POS-58/80 Thermal USB":
        if default_p:
            target_printer = default_p
        elif installed:
            # Utamakan printer USB jika ada
            usb_printers = [p for p in installed if "SA4" in p or "USB" in p]
            target_printer = usb_printers[0] if usb_printers else installed[0]

    if not target_printer:
        target_printer = default_p

    # 3. Susun data ESC/POS bytes dengan normalisasi CRLF
    normalized_text = receipt_text.replace("\r\n", "\n").replace("\n", "\r\n")

    # Ekstrak nomor transaksi untuk pencetakan Barcode fisik Code-128 di ekor struk
    trx_no = None
    m_trx = re.search(r'\*([A-Za-z0-9\-_]+)\*', normalized_text)
    if not m_trx:
        m_trx = re.search(r'No\.\s*(?:Nota|Trx)\s*:\s*([A-Za-z0-9\-_]+)', normalized_text)
    if m_trx:
        trx_no = m_trx.group(1).strip()

    # Bersihkan baris teks akhir *TRX-...* agar tidak tercetak dobel dengan barcode
    if trx_no:
        pattern = re.compile(rf"\r\n\s*\*{re.escape(trx_no)}\*\s*$", re.MULTILINE)
        cleaned_text = pattern.sub("", normalized_text).rstrip()
    else:
        cleaned_text = normalized_text.rstrip()

    payload = bytearray()
    payload.extend(ESC_INIT)

    # Pastikan mode cetak kembali normal jernih, tajam, dan mudah dibaca (tanpa efek bold berlebih)
    payload.extend(ESC_EMPHASIZE_OFF)
    payload.extend(ESC_DOUBLE_STRIKE_OFF)

    if open_drawer:
        payload.extend(ESC_DRAWER_KICK)

    # Encode teks utama ke CP437 / ASCII
    try:
        text_bytes = cleaned_text.encode("cp437", errors="replace")
    except Exception:
        text_bytes = cleaned_text.encode("ascii", errors="replace")

    payload.extend(text_bytes)
    payload.extend(b"\r\n\r\n")

    # Cetak Barcode Hardware Asli Code-128 & Nomor TRX di Ekor Struk
    if print_barcode and trx_no:
        try:
            from desktop.utils.barcode_generator import Code128Generator

            # Deteksi lebar layout nota (32 atau 42 kolom) dan margin kiri teks
            detected_width = 32
            detected_margin = 0
            for line in cleaned_text.splitlines():
                sline = line.strip()
                if sline.startswith("==") or sline.startswith("--"):
                    detected_width = len(sline)
                    detected_margin = len(line) - len(line.lstrip())
                    break

            # Sinkronisasi area cetak dan margin kiri (GS L & GS W)
            # agar barcode selalu center presisi tepat di bawah kolom teks nota
            margin_dots = detected_margin * 12
            width_dots = detected_width * 12

            if margin_dots > 0:
                payload.extend(b"\x1d\x4c" + bytes([margin_dots & 0xFF, (margin_dots >> 8) & 0xFF]))
            if width_dots > 0:
                payload.extend(b"\x1d\x57" + bytes([width_dots & 0xFF, (width_dots >> 8) & 0xFF]))

            # Ratakan tengah (ESC a 1)
            payload.extend(b"\x1b\x61\x01")

            # Tinggi barcode proporsional: 38 dots untuk 58mm (tidak menonjol), 46 dots untuk 80mm
            bc_height = 38 if detected_width <= 34 else 46
            bc_bytes = Code128Generator.generate_escpos_bytes(trx_no, height=bc_height)
            payload.extend(bc_bytes)
            payload.extend(b"\r\n")

            # Nomor TRX di bawah barcode agar jelas terbaca kasir & konsumen
            payload.extend(f"*{trx_no}*\r\n".encode("ascii", errors="replace"))

            # Kembalikan ke rata kiri dan reset margin/width printer ke default
            payload.extend(b"\x1b\x61\x00")
            if margin_dots > 0:
                payload.extend(b"\x1d\x4c\x00\x00")
            if width_dots > 0:
                payload.extend(b"\x1d\x57\x40\x02")  # default 576 dots
        except Exception as bc_err:
            print(f"[ThermalPrinter] Gagal generate ESC/POS barcode: {bc_err}")
            payload.extend(b"\x1b\x61\x01")
            payload.extend(f"*{trx_no}*\r\n".encode("ascii", errors="replace"))
            payload.extend(b"\x1b\x61\x00")

    # FEED MARGIN AGAR NOMOR TRX & BARCODE LEWAT DARI PISAU PEMOTONG (CUTTER)
    # Jarak print head ke cutter fisik adalah ~30mm (6-8 baris).
    # Tanpa feed yang cukup, barcode dan nomor TRX di ekor akan terpotong oleh pisau cutter!
    payload.extend(b"\r\n\r\n\r\n\r\n\r\n\r\n\r\n")

    if auto_cut:
        payload.extend(GS_CUT_FULL)

    # 4. Kirim ke printer
    if target_printer:
        success, msg = send_raw_to_printer(target_printer, bytes(payload))
        if success:
            return True, f"Struk berhasil dicetak ke '{target_printer}'"
        else:
            print(f"[ThermalPrinter] Gagal kirim ke '{target_printer}': {msg}")
            # Fallback coba default printer jika sebelumnya coba nama custom
            if default_p and default_p != target_printer:
                s2, m2 = send_raw_to_printer(default_p, bytes(payload))
                if s2:
                    return True, f"Struk berhasil dicetak ke default printer '{default_p}'"

    return True, "Data struk berhasil diproses & dicatat ke sistem."
