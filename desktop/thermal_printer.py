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
try:
    import ctypes
    from ctypes import wintypes
    _HAS_CTYPES = True
except Exception:
    ctypes = None
    wintypes = None
    _HAS_CTYPES = False

from typing import Any, Optional, List, Tuple
from datetime import datetime
import base64
import io
import re
import html
import shutil
import tempfile
import subprocess
try:
    from PIL import Image, ImageDraw, ImageFont
except Exception:
    Image = None
    ImageDraw = None
    ImageFont = None

from desktop.config import client_config, get_pricetag_member_discount_pct, hitung_harga_bayar
from desktop.styles import (
    PRINT_INK_BLACK, PRINT_PAPER_WHITE, PRINT_PAPER_YELLOW, PRINT_BANNER_RED,
    PRINT_LABEL_OUTLINE, FONT_NAME, FONT_MONO_NAME, COLOR_SUCCESS
)
import logging
logger = logging.getLogger(__name__)

def clean_tspl_text(txt: str) -> str:
    """Membersihkan teks dari karakter/byte kontrol dan backslash yang berpotensi merusak sintaks TSPL."""
    if not txt:
        return ""
    cleaned = re.sub(r"[\x00-\x1f\x7f-\x9f]+", " ", str(txt))
    return cleaned.replace("\\", "/").replace('"', "''").strip()


def _format_safe_prod_id(raw_id: Any, width: int = 8) -> str:
    """Format ID produk aman baik numerik maupun custom string (mis. 'cust_...')."""
    if raw_id is None:
        return ""
    s = str(raw_id).strip()
    if not s:
        return ""
    if s.isdigit():
        return f"{int(s):0{width}d}"
    return s


def _is_promo_active_today(pr: dict, today_iso: Optional[str] = None) -> bool:
    """True bila promo berstatus aktif, bertipe DIRECT_DISCOUNT, dan berada dalam rentang tanggal hari ini."""
    if not isinstance(pr, dict) or not pr.get("is_active"):
        return False
    if pr.get("promo_type", "DIRECT_DISCOUNT") != "DIRECT_DISCOUNT":
        return False
    if today_iso is None:
        try:
            from desktop.locale_id import get_today_wib
            today_iso = get_today_wib().strftime("%Y-%m-%d")
        except Exception:
            today_iso = datetime.now().strftime("%Y-%m-%d")
    start_d = pr.get("start_date")
    end_d = pr.get("end_date")
    if start_d and str(start_d)[:10] > today_iso:
        return False
    if end_d and str(end_d)[:10] < today_iso:
        return False
    return True


def clean_escpos_text(txt: Any) -> str:
    """Membersihkan teks dari byte kontrol ESC/POS (\x00-\x1f, \x7f-\x9f) agar input tidak menyuntikkan perintah printer."""
    if txt is None:
        return ""
    return re.sub(r"[\x00-\x1f\x7f-\x9f]+", " ", str(txt)).strip()


if _HAS_CTYPES:
    class DOC_INFO_1(ctypes.Structure):
        _fields_ = [
            ("pDocName", wintypes.LPCWSTR),
            ("pOutputFile", wintypes.LPCWSTR),
            ("pDatatype", wintypes.LPCWSTR),
        ]
else:
    class DOC_INFO_1:
        pass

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
    if not _HAS_CTYPES or sys.platform != "win32":
        return None
    try:
        winspool = ctypes.WinDLL("winspool.drv")
        buf = ctypes.create_unicode_buffer(260)
        size = ctypes.c_ulong(260)
        if winspool.GetDefaultPrinterW(buf, ctypes.byref(size)):
            return buf.value
    except Exception as e:
        logger.warning(f"[ThermalPrinter] Gagal deteksi default printer: {e}")
    return None


def is_thermal_printer(printer_name: Optional[str]) -> bool:
    """
    Mendeteksi apakah nama printer merupakan printer kasir thermal roll (ESC/POS 58mm/80mm).
    Mengevaluasi kata kunci spesifik model printer kasir POS dan thermal receipt.
    """
    if not printer_name:
        return False
    p = str(printer_name).lower().strip()
    thermal_keywords = [
        "receipt", "pos", "thermal", "tm-", "t82", "t88", "t20", "t10", "t70",
        "58", "80", "57", "xp-", "xprinter", "kassen", "panda", "zijiang",
        "epson tm", "rp326", "minipos", "struk", "kasir", "matrix point",
        "vsc", "iware", "yongli", "senor", "rongta", "sunmi", "gprinter",
        "thermal receipt", "pos-58", "pos-80", "bixolon", "citizen cbm",
        "star micronics", "tsp100", "tsp650"
    ]
    return any(kw in p for kw in thermal_keywords)


if _HAS_CTYPES:
    class PRINTER_INFO_4W(ctypes.Structure):
        _fields_ = [
            ("pPrinterName", wintypes.LPWSTR),
            ("pServerName", wintypes.LPWSTR),
            ("Attributes", wintypes.DWORD),
        ]
else:
    class PRINTER_INFO_4W:
        pass

_PRINTERS_CACHE = {"data": None, "timestamp": 0.0}
_PRINTERS_CACHE_TTL = 60.0  # seconds

def get_installed_windows_printers(force_refresh: bool = False) -> List[str]:
    """IO-001: Mendeteksi printer terpasang di Windows via Win32 EnumPrintersW API (Ultra-fast <1ms)."""
    import time
    global _PRINTERS_CACHE
    now_ts = time.time()
    if not force_refresh and _PRINTERS_CACHE["data"] is not None and (now_ts - _PRINTERS_CACHE["timestamp"]) < _PRINTERS_CACHE_TTL:
        return list(_PRINTERS_CACHE["data"])

    printers = []
    if not _HAS_CTYPES or sys.platform != "win32":
        return printers
    try:
        winspool = ctypes.WinDLL("winspool.drv")
        flags = 0x00000002 | 0x00000004  # PRINTER_ENUM_LOCAL | PRINTER_ENUM_CONNECTIONS
        needed = wintypes.DWORD(0)
        returned = wintypes.DWORD(0)

        # Buffer size determination
        winspool.EnumPrintersW(flags, None, 4, None, 0, ctypes.byref(needed), ctypes.byref(returned))
        if needed.value > 0:
            buf = (ctypes.c_byte * needed.value)()
            if winspool.EnumPrintersW(flags, None, 4, buf, needed.value, ctypes.byref(needed), ctypes.byref(returned)):
                ptr = ctypes.cast(buf, ctypes.POINTER(PRINTER_INFO_4W))
                for i in range(returned.value):
                    p_name = ptr[i].pPrinterName
                    if p_name and p_name not in printers:
                        printers.append(p_name)
    except Exception as e:
        logger.warning(f"[ThermalPrinter] Win32 EnumPrintersW error: {e}")

    # Fallback to default printer if empty
    if not printers:
        def_p = get_default_windows_printer()
        if def_p:
            printers.append(def_p)

    _PRINTERS_CACHE["data"] = printers
    _PRINTERS_CACHE["timestamp"] = now_ts
    return printers


def send_raw_to_printer(printer_name: str, raw_data: bytes, doc_name: str = "Struk POS Tokoku") -> Tuple[bool, str]:
    """Mengirim byte raw ESC/POS langsung ke Windows Print Spooler dengan proteksi AbortPrinter."""
    if not _HAS_CTYPES or sys.platform != "win32":
        return False, "Sistem operasi bukan Windows atau ctypes tidak tersedia"

    try:
        winspool = ctypes.WinDLL("winspool.drv", use_last_error=True)
        h_printer = wintypes.HANDLE()

        if not winspool.OpenPrinterW(printer_name, ctypes.byref(h_printer), None):
            err_code = ctypes.get_last_error()
            return False, f"Gagal membuka koneksi ke printer '{printer_name}' (Kode Win32: {err_code})"

        doc_active = False
        try:
            doc_info = DOC_INFO_1()
            doc_info.pDocName = doc_name
            doc_info.pOutputFile = None
            doc_info.pDatatype = "RAW"

            job_id = winspool.StartDocPrinterW(h_printer, 1, ctypes.byref(doc_info))
            if job_id == 0:
                err_code = ctypes.get_last_error()
                return False, f"Gagal memulai pekerjaan cetak di '{printer_name}' (Kode Win32: {err_code})"
            doc_active = True

            if not winspool.StartPagePrinter(h_printer):
                err_code = ctypes.get_last_error()
                winspool.AbortPrinter(h_printer)
                doc_active = False
                return False, f"Gagal memulai halaman cetak di '{printer_name}' (Kode Win32: {err_code})"

            bytes_written = wintypes.DWORD()
            success = winspool.WritePrinter(
                h_printer,
                raw_data,
                len(raw_data),
                ctypes.byref(bytes_written)
            )
            if not success or bytes_written.value < len(raw_data):
                err_code = ctypes.get_last_error()
                winspool.AbortPrinter(h_printer)
                doc_active = False
                return False, f"Gagal menulis byte data ke spooler printer (Kode Win32: {err_code})"

            winspool.EndPagePrinter(h_printer)
            winspool.EndDocPrinter(h_printer)
            doc_active = False
        finally:
            if doc_active:
                try:
                    winspool.AbortPrinter(h_printer)
                except Exception:
                    pass
            winspool.ClosePrinter(h_printer)

        return True, f"Berhasil dikirim ke printer '{printer_name}'"

    except Exception as err:
        return False, f"Pengecualian sistem cetak: {err}"

_last_receipt_cleanup_ts = 0.0

def get_receipts_dir() -> str:
    receipts_dir = os.path.abspath("receipts")
    try:
        os.makedirs(receipts_dir, exist_ok=True)
        test_file = os.path.join(receipts_dir, ".perm_test")
        with open(test_file, "w") as f:
            f.write("")
        os.remove(test_file)
        return receipts_dir
    except Exception:
        base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
        fallback = os.path.join(base, ".tokoku", "receipts")
        try:
            os.makedirs(fallback, exist_ok=True, **({} if os.name == "nt" else {"mode": 0o700}))
        except Exception:
            fallback = tempfile.mkdtemp(prefix="tokoku_receipts_")
        return fallback


def cleanup_old_receipt_files(max_days: int = 60) -> int:
    """IO-008: Membersihkan file struk (.txt) dan file render HTML lama (> max_days) di folder receipts/."""
    global _last_receipt_cleanup_ts
    import time
    now_ts = time.time()
    if (now_ts - _last_receipt_cleanup_ts) < 86400.0:  # Throttling sehari sekali
        return 0
    _last_receipt_cleanup_ts = now_ts

    deleted = 0
    cutoff = now_ts - (max_days * 86400)
    receipts_dir = get_receipts_dir()
    if not os.path.exists(receipts_dir):
        return 0
    try:
        for root, dirs, files in os.walk(receipts_dir):
            for fname in files:
                if fname.endswith((".txt", ".html", ".png", ".pdf")):
                    fpath = os.path.join(root, fname)
                    try:
                        if os.path.getmtime(fpath) < cutoff:
                            os.remove(fpath)
                            deleted += 1
                    except Exception:
                        pass
    except Exception:
        pass
    return deleted


def generate_escpos_raster_image(
    img_input,
    max_width_dots: int = 360,
    max_height_dots: int = 120,
    paper_width_dots: Optional[int] = None
) -> bytes:
    """
    Mengonversi gambar (PIL Image atau base64 string) menjadi byte sequence perintah
    ESC/POS raster bit image (GS v 0) untuk dicetak langsung pada printer thermal POS.
    Jika paper_width_dots ditentukan, logo otomatis diletakkan persis di tengah kanvas
    selebar kertas agar tercetak simetris di semua printer thermal (termasuk yang mengabaikan ESC a).
    """
    if not img_input or Image is None:
        return b""
    try:
        import io
        import base64
        if isinstance(img_input, str):
            raw_b64 = img_input
            if "," in raw_b64:
                raw_b64 = raw_b64.split(",", 1)[1]
            with Image.open(io.BytesIO(base64.b64decode(raw_b64))) as opened_img:
                opened_img.load()
                img = opened_img.copy()
        else:
            img = img_input

        # Tangani channel transparansi (alpha channel) agar latar belakang menjadi putih
        if img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info):
            bg = Image.new("RGBA", img.size, (255, 255, 255, 255))
            bg.paste(img, (0, 0), img.convert("RGBA"))
            img = bg.convert("RGB")
        else:
            img = img.convert("RGB")

        # Resize proporsional sesuai batas maksimum kertas
        img.thumbnail((max_width_dots, max_height_dots), Image.Resampling.LANCZOS)
        img_gray = img.convert("L")

        w, h = img_gray.size
        # Jika paper_width_dots diberikan, posisikan logo tepat di tengah kanvas selebar kertas
        if paper_width_dots and paper_width_dots > w:
            pad_w = ((paper_width_dots + 7) // 8) * 8
            canvas = Image.new("L", (pad_w, h), 255)
            canvas.paste(img_gray, ((pad_w - w) // 2, 0))
            img_gray = canvas
        else:
            # Lebar harus kelipatan 8 (1 byte = 8 dots)
            pad_w = ((w + 7) // 8) * 8
            if pad_w != w:
                canvas = Image.new("L", (pad_w, h), 255)
                canvas.paste(img_gray, ((pad_w - w) // 2, 0))
                img_gray = canvas

        # Thresholding jernih: piksel gelap (< 160) menjadi titik hitam (1 di ESC/POS)
        mono = img_gray.point(lambda p: 255 if p > 160 else 0, "1")
        raw_bytes = mono.tobytes()
        # Invert: di PIL "1", 0 = hitam, 1 = putih. Di ESC/POS GS v 0, 1 = dot/hitam, 0 = putih.
        esc_data = bytes([b ^ 0xFF for b in raw_bytes])

        xl = (pad_w // 8) % 256
        xh = (pad_w // 8) // 256
        yl = h % 256
        yh = h // 256

        # ESC a 1 (center) + GS v 0 0 (raster) + bytes
        header = b"\x1b\x61\x01\x1d\x76\x30\x00" + bytes([xl, xh, yl, yh])
        footer = b"\r\n\x1b\x61\x00"
        return header + esc_data + footer
    except Exception as e:
        logger.warning(f"[ThermalPrinter] Gagal generate ESC/POS raster logo: {e}")
        return b""


def _resolve_receipt_paper_dots(is_80: bool, active_tmpl: Optional[dict] = None) -> int:
    """Batas lebar dot kertas thermal ESC/POS (58mm=384, 80mm/42-col=512, 80mm/48-col=576)."""
    if not is_80:
        return 384
    try:
        col_w = int((active_tmpl or {}).get("col_width") or 48)
    except Exception:
        col_w = 48
    return 512 if col_w <= 42 else 576


def _extract_receipt_trx_no(text: str, transaction_no: Optional[str] = None) -> Optional[str]:
    """Ekstraksi nomor transaksi aman untuk ekor struk dari parameter eksplisit atau teks nota."""
    if transaction_no:
        cleaned = clean_escpos_text(transaction_no)
        if cleaned:
            return cleaned
    src = text or ""
    m_trx = re.search(
        r"(?:No\.\s*)?(?:Nota|Trx|Struk)\s*:[ \t]*(?:\r?\n)?[ \t]*([A-Za-z0-9\-_]+)",
        src,
        re.IGNORECASE,
    )
    if m_trx:
        return m_trx.group(1).strip()
    for line in reversed(src.splitlines()):
        m = re.match(r"^\*([A-Za-z0-9\-_]+)\*$", line.strip())
        if m:
            return m.group(1).strip()
    return None


def render_receipt_to_image(
    receipt_text: str,
    is_80: bool = False,
    print_logo: bool = True,
    print_barcode: bool = True,
    transaction_no: Optional[str] = None,
    barcode_type: Optional[str] = None,
) -> Optional["Image.Image"]:
    """
    Merender teks struk, logo toko simetris, dan barcode/QR menjadi PIL Image
    untuk dicetak ke printer Inkjet/Standar via Windows GDI Spooler.
    """
    if not receipt_text or Image is None or ImageDraw is None:
        return None
    try:
        from desktop.utils.barcode_generator import generate_receipt_code_image
        
        # Ekstraksi nomor transaksi jika barcode aktif
        trx_no = None
        clean_text = receipt_text
        if print_barcode:
            trx_no = _extract_receipt_trx_no(clean_text, transaction_no)
            if trx_no:
                pattern = re.compile(rf"\r?\n\s*\*{re.escape(trx_no)}\*\s*$", re.MULTILINE)
                clean_text = pattern.sub("", clean_text)

        lines = clean_text.splitlines()
        max_cols = max((len(l) for l in lines), default=40 if not is_80 else 48)

        font_size = 20
        try:
            font = ImageFont.truetype("consola.ttf", font_size)
        except Exception:
            try:
                font = ImageFont.truetype("cour.ttf", font_size)
            except Exception:
                font = ImageFont.load_default()

        bbox = font.getbbox("A")
        char_w = max(10, bbox[2] - bbox[0])
        line_h = int(font_size * 1.35)

        padding_x = 24
        padding_y = 24
        img_w = max_cols * char_w + (padding_x * 2)

        # Siapkan logo jika ada
        logo_img = None
        logo_h = 0
        if print_logo and client_config.get("store_logo"):
            try:
                import io, base64
                raw_b64 = str(client_config["store_logo"])
                if "," in raw_b64:
                    raw_b64 = raw_b64.split(",", 1)[1]
                with Image.open(io.BytesIO(base64.b64decode(raw_b64))) as logo_raw:
                    if logo_raw.mode in ("RGBA", "LA") or (logo_raw.mode == "P" and "transparency" in logo_raw.info):
                        bg_w = Image.new("RGBA", logo_raw.size, (255, 255, 255, 255))
                        bg_w.paste(logo_raw, (0, 0), logo_raw.convert("RGBA"))
                        logo_proc = bg_w.convert("RGB")
                    else:
                        logo_proc = logo_raw.convert("RGB")
                max_logo_w = int(img_w * 0.6)
                logo_proc.thumbnail((max_logo_w, 90), Image.Resampling.LANCZOS)
                logo_img = logo_proc
                logo_h = logo_img.height + 16
            except Exception as e:
                logger.warning(f"[render_receipt_to_image] Logo load error: {e}")

        # Siapkan barcode/QR jika ada
        bc_img = None
        bc_h = 0
        if print_barcode and trx_no and len(trx_no) >= 4:
            try:
                eff_bt = barcode_type or (client_config.get("active_receipt_template") or {}).get("barcode_type") or "auto"
                bc_pil, _ = generate_receipt_code_image(
                    trx_no,
                    barcode_type=eff_bt,
                    max_width_px=max(160, img_w - padding_x * 2),
                    height=48,
                    show_text=True,
                    bg_color="#ffffff",
                )
                bc_img = bc_pil
                bc_h = bc_img.height + 16
            except Exception as e:
                logger.warning(f"[render_receipt_to_image] Barcode error: {e}")

        total_h = padding_y * 2 + logo_h + (len(lines) * line_h) + bc_h
        img = Image.new("RGB", (img_w, total_h), (255, 255, 255))
        draw = ImageDraw.Draw(img)

        curr_y = padding_y
        # Paste Logo Tepat di Tengah (Simetris)
        if logo_img:
            logo_x = (img_w - logo_img.width) // 2
            img.paste(logo_img, (logo_x, curr_y))
            curr_y += logo_h

        # Draw lines of text
        for line in lines:
            draw.text((padding_x, curr_y), line, fill=(0, 0, 0), font=font)
            curr_y += line_h

        # Paste Barcode/QR Tepat di Tengah (Simetris, tidak keluar kanvas)
        if bc_img:
            bc_x = max(0, (img_w - bc_img.width) // 2)
            img.paste(bc_img, (bc_x, curr_y + 8))

        return img
    except Exception as e:
        logger.warning(f"[render_receipt_to_image] Render error: {e}")
        return None


def print_receipt_silent(
    receipt_text: str,
    printer_name: Optional[str] = None,
    open_drawer: bool = True,
    auto_cut: Optional[bool] = None,
    print_barcode: Optional[bool] = None,
    dark_mode: Optional[bool] = None,
    transaction_no: Optional[str] = None,
    paper_size: Optional[str] = None,
    print_logo: Optional[bool] = None,
    barcode_type: Optional[str] = None,
) -> Tuple[bool, str]:
    """
    Mencetak struk kasir secara langsung tanpa pop-up pratinjau (Silent Direct Print).
    """
    if not receipt_text:
        return False, "Teks struk kosong"

    # 🛡️ Temuan 2: Baca pengaturan default dari active_receipt_template jika tidak dioverride pemanggil
    active_tmpl = client_config.get("active_receipt_template") or {}
    if not paper_size:
        paper_size = active_tmpl.get("paper_size") or client_config.get("receipt_paper_size", "58mm")
    if auto_cut is None:
        auto_cut = active_tmpl.get("auto_cut", True)
    if print_barcode is None:
        print_barcode = active_tmpl.get("show_barcode", True)
    if print_logo is None:
        print_logo = active_tmpl.get("show_logo", True)
    eff_barcode_type = (barcode_type or active_tmpl.get("barcode_type") or "auto").strip().lower()

    # 🛡️ Temuan 5: Sanitasi karakter kontrol ASCII non-printable (< 32 kecuali \n, \r, \t)
    # untuk mencegah injeksi sequence ESC/POS liar dari input bebas
    receipt_text = "".join(c for c in receipt_text if ord(c) >= 32 or c in ('\n', '\r', '\t'))
    # Sanitasi karakter Unicode bullet agar tidak tercetak rusak di printer ESC/POS fisik
    receipt_text = receipt_text.replace("•", "-")

    # Deteksi paper_size dari konfigurasi
    is_80 = "80" in str(paper_size).lower()
    paper_dots = _resolve_receipt_paper_dots(is_80, active_tmpl)
    barcode_height = 48 if is_80 else 40

    if dark_mode is None:
        dark_mode = active_tmpl.get("dark_mode", True)

    # 1. Simpan salinan struk dengan presisi mikrodetik dan ID station (mencegah bentrok jaringan antar-kasir)
    try:
        now_dt = datetime.now()
        out_dir = get_receipts_dir()
        month_folder = os.path.join(out_dir, now_dt.strftime("%Y-%m"))
        os.makedirs(month_folder, exist_ok=True)
        station_id = re.sub(r'[^A-Za-z0-9_-]', '', str(client_config.get("station_id") or client_config.get("register_no") or "POS")).strip() or "POS"
        clean_trx = ""
        if transaction_no:
            clean_trx = re.sub(r'[^A-Za-z0-9_-]', '', str(transaction_no)).strip()
        else:
            m_trx = re.search(r'No\.\s*(?:Nota|Trx)\s*:\s*([A-Za-z0-9\-_]+)', receipt_text)
            if m_trx:
                clean_trx = m_trx.group(1).strip()

        now_str = now_dt.strftime("%Y%m%d_%H%M%S_%f")
        if clean_trx:
            file_name = f"struk_{station_id}_{clean_trx}_{now_str}.txt"
        else:
            file_name = f"struk_{station_id}_{now_str}.txt"

        with open(os.path.join(month_folder, file_name), "w", encoding="utf-8") as f:
            f.write(receipt_text)
        cleanup_old_receipt_files(max_days=60)
    except Exception as log_err:
        logger.warning(f"[ThermalPrinter] Gagal simpan salinan struk: {log_err}")

    # 2. Tentukan printer tujuan
    target_printer = printer_name or client_config.get("printer_name")
    installed = get_installed_windows_printers()
    default_p = get_default_windows_printer()

    if not target_printer or target_printer not in installed or target_printer == "POS-58/80 Thermal USB":
        if default_p and default_p in installed:
            target_printer = default_p
        elif installed:
            pos_printers = [p for p in installed if ("Receipt" in p or "POS" in p or "Thermal" in p or "TM-T" in p)]
            target_printer = pos_printers[0] if pos_printers else installed[0]

    if not target_printer:
        target_printer = default_p

    # 3. Susun payload ESC/POS
    payload = bytearray()
    
    # INIT & RESET
    payload.extend(ESC_INIT)
    # IO-004: Pilih Code Page PC437 (USA / Standard Europe) agar karakter garis ─ ═ • tercetak benar
    payload.extend(b"\x1b\x74\x00")
    
    # RESET margin hardware ke default
    payload.extend(b"\x1d\x4c\x00\x00")  # GS L: Left margin = 0
    payload.extend(b"\x1b\x61\x00")      # ESC a: Align left
    
    # Non-aktifkan efek tebal
    payload.extend(ESC_EMPHASIZE_OFF)
    payload.extend(ESC_DOUBLE_STRIKE_OFF)

    # Buka laci kasir
    if open_drawer:
        payload.extend(ESC_DRAWER_KICK)

    # Cetak Logo Toko (ESC/POS Raster Bit Image GS v 0) jika aktif & logo tersedia (Simetris Sempurna)
    if print_logo and client_config.get("store_logo"):
        try:
            target_dots = 576 if is_80 else 384
            max_w_dots = 360 if is_80 else 280
            logo_bytes = generate_escpos_raster_image(
                client_config["store_logo"],
                max_width_dots=max_w_dots,
                max_height_dots=120,
                paper_width_dots=target_dots
            )
            if logo_bytes:
                payload.extend(logo_bytes)
                payload.extend(b"\r\n")
        except Exception as logo_err:
            logger.warning(f"[ThermalPrinter] Gagal generate ESC/POS logo struk: {logo_err}")

    # Normalisasi text & bersihkan karakter kontrol ESC/POS selain whitespace baris
    safe_receipt_text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]", " ", receipt_text or "")
    normalized_text = safe_receipt_text.replace("\r\n", "\n").replace("\n", "\r\n")

    # Ekstraksi nomor transaksi jika barcode aktif
    trx_no = None
    if print_barcode:
        trx_no = _extract_receipt_trx_no(normalized_text, transaction_no)
        if trx_no:
            # Hapus baris *TRX* dari teks agar tidak tercetak dobel (akan dicetak di bawah barcode/QR)
            pattern = re.compile(rf"\r?\n\s*\*{re.escape(trx_no)}\*\s*$", re.MULTILINE)
            normalized_text = pattern.sub("", normalized_text)

    try:
        text_bytes = normalized_text.encode("cp437", errors="replace")
    except Exception:
        text_bytes = normalized_text.encode("ascii", errors="replace")

    payload.extend(text_bytes)
    payload.extend(b"\r\n\r\n")

    # Cetak Barcode / QR Code (auto-fit terhadap batas dot kertas agar tidak dibuang firmware)
    if print_barcode and trx_no:
        try:
            from desktop.utils.barcode_generator import Code128Generator, generate_qr_image

            fit_w = Code128Generator.fit_module_width(
                trx_no, paper_dots, max_module_width=2, quiet_zone_modules=10
            )
            use_code128 = (eff_barcode_type == "code128" and fit_w >= 1) or (
                eff_barcode_type == "auto" and fit_w >= 2
            )

            if use_code128:
                payload.extend(b"\x1b\x61\x01")  # ESC a 1: Center alignment
                bc_bytes = Code128Generator.generate_escpos_bytes(
                    trx_no,
                    height=barcode_height,
                    width=fit_w,
                    max_width_dots=paper_dots,
                )
                payload.extend(bc_bytes)
                payload.extend(b"\r\n")
                payload.extend(f"*{trx_no}*\r\n".encode("ascii", errors="replace"))
                payload.extend(b"\x1b\x61\x00")
            else:
                qr_bytes = b""
                try:
                    qr_target = 200 if is_80 else 176
                    qr_img = generate_qr_image(trx_no, target_size_px=qr_target, border=2, show_text=False)
                    qr_max_dots = min(paper_dots, 224 if is_80 else 192)
                    qr_bytes = generate_escpos_raster_image(
                        qr_img,
                        max_width_dots=qr_max_dots,
                        max_height_dots=qr_max_dots,
                        paper_width_dots=paper_dots,
                    )
                except Exception as qr_err:
                    logger.warning(f"[ThermalPrinter] Gagal generate ESC/POS QR: {qr_err}")

                if qr_bytes:
                    payload.extend(qr_bytes)
                    payload.extend(b"\x1b\x61\x01")
                    payload.extend(f"*{trx_no}*\r\n".encode("ascii", errors="replace"))
                    payload.extend(b"\x1b\x61\x00")
                elif fit_w >= 1:
                    payload.extend(b"\x1b\x61\x01")
                    bc_bytes = Code128Generator.generate_escpos_bytes(
                        trx_no, height=barcode_height, width=fit_w, max_width_dots=paper_dots
                    )
                    payload.extend(bc_bytes)
                    payload.extend(b"\r\n")
                    payload.extend(f"*{trx_no}*\r\n".encode("ascii", errors="replace"))
                    payload.extend(b"\x1b\x61\x00")
                else:
                    payload.extend(b"\x1b\x61\x01")
                    payload.extend(f"*{trx_no}*\r\n".encode("ascii", errors="replace"))
                    payload.extend(b"\x1b\x61\x00")

        except Exception as bc_err:
            logger.warning(f"[ThermalPrinter] Gagal generate ESC/POS barcode/QR: {bc_err}")
            payload.extend(b"\x1b\x61\x01")
            payload.extend(f"*{trx_no}*\r\n".encode("ascii", errors="replace"))
            payload.extend(b"\x1b\x61\x00")

    # FEED sebelum cut (7 baris untuk aman dari cutter)
    payload.extend(b"\r\n\r\n\r\n\r\n\r\n\r\n\r\n")

    if auto_cut:
        # IO-005: Gunakan Partial Cut (ESC/POS: GS V 1) agar struk tetap menggantung rapi dan tidak jatuh ke lantai
        payload.extend(b"\x1d\x56\x01")

    # 4. Kirim ke printer
    if target_printer:
        # Fallback cetak GDI beresolusi tinggi jika printer tujuan bukan printer thermal roll (misal Inkjet/Office printer)
        if not is_thermal_printer(target_printer):
            rendered_img = render_receipt_to_image(
                receipt_text,
                is_80=is_80,
                print_logo=print_logo,
                print_barcode=print_barcode,
                transaction_no=trx_no,
                barcode_type=eff_barcode_type,
            )
            if rendered_img:
                return print_image_via_windows_gdi(
                    target_printer, rendered_img,
                    doc_name=f"Struk - {trx_no or 'TOKOKU'}",
                    is_receipt=True
                )

        success, msg = send_raw_to_printer(target_printer, bytes(payload))
        if success:
            return True, f"Struk berhasil dicetak ke '{target_printer}'"
        else:
            logger.warning(f"[ThermalPrinter] Gagal kirim ke '{target_printer}': {msg}")
            if default_p and default_p != target_printer:
                s2, m2 = send_raw_to_printer(default_p, bytes(payload))
                if s2:
                    return True, f"Struk berhasil dicetak ke default printer '{default_p}'"
                err_detail = f"Printer utama '{target_printer}': {msg}; Default '{default_p}': {m2}"
            else:
                err_detail = f"Printer utama '{target_printer}': {msg}"
            return False, f"Gagal mencetak struk: {err_detail}"

    return False, "Gagal mencetak struk: Tidak ada printer thermal yang terkonfigurasi atau terhubung ke komputer kasir ini."
    

# =============================================================================
# ENGINE PENCETAKAN PRICE TAG / LABEL RAK RITEL (ESC/POS & TSPL & A4 SHEET)
# =============================================================================

def _extract_pricetag_item_data(
    item: dict,
    products=None,
    promotions=None,
    customers=None,
    ppn_rate: float = 0.0,
    price_includes_tax: bool = False,
    harga_bayar_fn=None,
) -> dict:
    """Helper untuk mengekstrak detail harga, promo, dan info produk secara lengkap.

    ⚡ PPN-001 (FASE 3): `ppn_rate` > 0 (saat mode eksklusif) membuat harga yang
    dikembalikan adalah harga yang BENAR-BENAR DIBAYAR konsumen. Konversi dilakukan
    SETELAH diskon promo/member dihitung.
    """
    p_name = str(item.get("product_name") or item.get("name") or "PRODUK").upper()
    barcode = str(item.get("barcode", "0000000")).strip()

    prod = next((p for p in (products or []) if p.get("barcode") == barcode or p.get("id") == item.get("product_id")), None)
    prod_fallback = {
        "id": item.get("product_id") or item.get("id"),
        "barcode": barcode,
        "name": item.get("product_name") or item.get("name"),
        "code": item.get("code"),
        "sku": item.get("sku"),
        "unit": item.get("unit", "PCS"),
        "rack_name": item.get("rack_name"),
        "sell_price": item.get("sell_price") or item.get("old_price") or item.get("new_price") or 0,
    }
    if "is_taxable" in item:
        prod_fallback["is_taxable"] = bool(item.get("is_taxable"))

    prod_info = prod or prod_fallback
    sku = prod_info.get("sku") or prod_info.get("code") or "-"
    rack_loc = prod_info.get("rack_name") or prod_info.get("rack_id") or "-"
    prod_id = item.get("product_id") or (prod.get("id") if prod else None) or item.get("id") or 1
    prod_code = prod_info.get("code")
    code_display = str(prod_code).strip() if (prod_code and str(prod_code).strip()) else (_format_safe_prod_id(prod_id, 7) or str(prod_id))

    active_promo = next(
        (pr for pr in (promotions or []) if _is_promo_active_today(pr) and (
            pr.get("product_id") == prod_id or (prod and pr.get("product_id") == prod.get("id"))
        )),
        None
    )

    raw_new = float(item.get("new_price") or 0)
    raw_old = float(item.get("old_price") or 0)
    prod_sell = float((prod.get("sell_price") if prod else None) or item.get("sell_price") or 0)
    if active_promo:
        # Cegah double-discount bila new_price pada antrean promo sudah berisi harga promo
        if prod_sell > 0 and raw_new > 0 and raw_new < prod_sell:
            reg_price = prod_sell
        elif raw_old > raw_new > 0:
            reg_price = raw_old
        else:
            reg_price = raw_new or raw_old or prod_sell
    else:
        reg_price = raw_new or raw_old or prod_sell

    if active_promo:
        disc_amt = float(active_promo.get("discount_amount") or 0)
        disc_pct = float(active_promo.get("discount_percent") or 0)
        if disc_amt > 0:
            member_price = max(0.0, reg_price - disc_amt)
        elif disc_pct > 0:
            member_price = max(0.0, reg_price * (1.0 - disc_pct / 100.0))
        else:
            member_price = reg_price
        start_d = active_promo.get("start_date")
        end_d = active_promo.get("end_date")
        period_str = f"{str(start_d)[:10]} s.d {str(end_d)[:10]}" if start_d and end_d else "PROMO TERBATAS"
    else:
        member_disc_pct = get_pricetag_member_discount_pct(customers)
        if member_disc_pct > 0:
            member_price = max(0.0, reg_price * (1.0 - member_disc_pct / 100.0))
            period_str = f"MEMBER {int(member_disc_pct)}%"
        else:
            member_price = reg_price
            period_str = "HARGA REGULER"

    prod_for_tax = prod if prod is not None else prod_fallback
    if harga_bayar_fn is not None:
        reg_price = harga_bayar_fn(reg_price, prod_for_tax)
        member_price = harga_bayar_fn(member_price, prod_for_tax)
    else:
        reg_price = hitung_harga_bayar(reg_price, prod_for_tax, ppn_rate, price_includes_tax=price_includes_tax)
        member_price = hitung_harga_bayar(member_price, prod_for_tax, ppn_rate, price_includes_tax=price_includes_tax)

    now_date_str = datetime.now().strftime("%d-%b-%Y")

    return {
        "p_name": p_name,
        "barcode": barcode,
        "sku": sku,
        "rack_loc": rack_loc,
        "code_display": code_display,
        "reg_price": reg_price,
        "member_price": member_price,
        "period_str": period_str,
        "now_date_str": now_date_str,
        "has_promo": bool(active_promo and member_price < reg_price),
    }


def generate_tspl_pricetag(
    item_info: dict,
    store_name: str = "TOKOKU MINIMARKET",
    width_mm: int = 70,
    height_mm: int = 35,
    is_promo: bool = True,
    copies: int = 1
) -> bytes:
    """
    Menghasilkan baris perintah bahasa TSPL (TSC / Xprinter / Panda / Zebra label printer)
    untuk mencetak label stiker rak barcode secara langsung dan presisi.
    """
    w_dots = int(width_mm * 8)
    h_dots = int(height_mm * 8)
    compact = width_mm <= 50

    name_limit = 20 if width_mm <= 40 else (24 if compact else 28)
    p_name = clean_tspl_text(item_info.get("p_name", ""))[:name_limit]
    sku = clean_tspl_text(item_info.get("sku", ""))[:10]
    plu = clean_tspl_text(item_info.get("code_display", ""))[:8]
    rack = clean_tspl_text(item_info.get("rack_loc", ""))[:8]
    reg_val = round(float(item_info.get("reg_price") or 0))
    reg_str = f"Rp {reg_val:,}".replace(",", ".")
    mbr_val = round(float(item_info.get("member_price") or 0))
    mbr_str = f"Rp {mbr_val:,}".replace(",", ".")
    has_discount = mbr_val < reg_val
    show_promo = bool(is_promo and has_discount)

    barcode = clean_tspl_text(item_info.get("barcode", ""))
    period_str = clean_tspl_text(item_info.get("period_str", ""))
    upd_str = clean_tspl_text(item_info.get("now_date_str", ""))
    store_title = clean_tspl_text(store_name)[:(22 if compact else 32)]

    tspl_lines = [
        f"SIZE {width_mm} mm, {height_mm} mm",
        "GAP 2 mm, 0 mm",
        "DIRECTION 1",
        "CLS",
    ]

    if compact:
        x_pad = 12
        tspl_lines.append(f'TEXT {x_pad}, 8, "2", 0, 1, 1, "{store_title}"')
        tspl_lines.append(f'TEXT {x_pad}, 30, "2", 0, 1, 1, "{p_name}"')
        tspl_lines.append(f'TEXT {x_pad}, 54, "1", 0, 1, 1, "SKU:{sku} RAK:{rack}"')
        if show_promo:
            tspl_lines.append(f'TEXT {x_pad}, 74, "1", 0, 1, 1, "{reg_str}"')
            line_end = min(w_dots - x_pad, x_pad + max(60, len(reg_str) * 8))
            tspl_lines.append(f'LINE {x_pad}, 80, {line_end}, 80, 2')
            tspl_lines.append(f'TEXT {x_pad}, 92, "3", 0, 1, 1, "{mbr_str}"')
            bc_y = 124
        else:
            tspl_lines.append(f'TEXT {x_pad}, 78, "3", 0, 1, 1, "{reg_str}"')
            bc_y = 114
        if barcode and barcode != "0000000":
            tspl_lines.append(f'BARCODE {x_pad}, {bc_y}, "128", 34, 1, 0, 1, 2, "{barcode}"')
        y_upd = max(186, h_dots - 24)
        tspl_lines.append(f'TEXT {x_pad}, {y_upd}, "1", 0, 1, 1, "Upd:{upd_str}"')
        if show_promo:
            bx0 = max(170, w_dots - 110)
            bx1 = w_dots - 8
            by0 = max(y_upd - 8, h_dots - 32)
            by1 = h_dots - 6
            tspl_lines.append(f'BOX {bx0}, {by0}, {bx1}, {by1}, 2')
            tspl_lines.append(f'TEXT {bx0 + 10}, {by0 + 5}, "2", 0, 1, 1, "PROMOSI"')
    else:
        tspl_lines.append(f'TEXT 20, 10, "3", 0, 1, 1, "{store_title}"')
        tspl_lines.append(f'TEXT 20, 38, "3", 0, 1, 1, "{p_name}"')
        tspl_lines.append(f'TEXT 20, 68, "2", 0, 1, 1, "SKU:{sku} PLU:{plu} RAK:{rack}"')
        if show_promo:
            tspl_lines.append(f'TEXT 20, 95, "2", 0, 1, 1, "{reg_str}"')
            tspl_lines.append('LINE 20, 102, 140, 102, 2')
            tspl_lines.append(f'TEXT 160, 90, "4", 0, 1, 1, "{mbr_str}"')
            tspl_lines.append(f'TEXT 20, 125, "1", 0, 1, 1, "PROMO: {period_str}"')
        else:
            tspl_lines.append(f'TEXT 20, 95, "4", 0, 2, 2, "{reg_str}"')

        if barcode and barcode != "0000000":
            tspl_lines.append(f'BARCODE 20, 150, "128", 45, 1, 0, 2, 2, "{barcode}"')

        x_upd = max(20, w_dots - 180)
        y_upd = min(210, max(160, h_dots - 68))
        tspl_lines.append(f'TEXT {x_upd}, {y_upd}, "1", 0, 1, 1, "Upd:{upd_str}"')
        if show_promo:
            bx0 = max(260, w_dots - 200)
            bx1 = w_dots - 20
            by0 = min(230, h_dots - 46)
            by1 = min(265, h_dots - 10)
            tspl_lines.append(f'BOX {bx0}, {by0}, {bx1}, {by1}, 2')
            tspl_lines.append(f'TEXT {bx0 + 20}, {by0 + 8}, "2", 0, 1, 1, "PROMOSI"')

    tspl_lines.append(f"PRINT {copies}, 1\r\n")

    return "\r\n".join(tspl_lines).encode("ascii", errors="replace")


def print_pricetag_thermal_pos(
    items: List[dict],
    printer_name: Optional[str] = None,
    paper_size: str = "80mm",
    tag_style: str = "PROMO",
    copies: int = 1,
    products: Optional[List[dict]] = None,
    promotions: Optional[List[dict]] = None,
    customers: Optional[List[dict]] = None,
    ppn_rate: float = 0.0,
    price_includes_tax: bool = False,
    harga_bayar_fn=None,
) -> Tuple[bool, str]:
    """
    Mencetak antrean label harga rak ke printer kasir thermal POS (ESC/POS) continuous roll.
    Mendukung format 80mm (42 kolom) dan 58mm (32 kolom) dengan barcode Code-128 dan garis potong label.
    """
    if not items:
        return False, "Tidak ada item label harga untuk dicetak."

    target_printer = printer_name or client_config.get("printer_name")
    installed = get_installed_windows_printers()
    default_p = get_default_windows_printer()

    if not target_printer or target_printer not in installed or target_printer in ["Default Printer", "Default Windows Printer", "POS-58/80 Thermal USB"]:
        target_printer = default_p or (installed[0] if installed else None)

    if not target_printer:
        return False, "Printer tujuan tidak ditemukan atau belum terhubung."

    store_name = clean_escpos_text(client_config.get("store_name", "TOKOKU MINIMARKET").upper())
    is_promo = "PROMOSI" in tag_style.upper() or "KUNING" in tag_style.upper()
    is_80mm = "80" in str(paper_size) or "80mm" in str(paper_size)
    col_w = 42 if is_80mm else 32
    sep_line = "=" * col_w
    dash_line = "-" * col_w

    payload = bytearray()
    payload.extend(ESC_INIT)
    payload.extend(ESC_EMPHASIZE_OFF)
    payload.extend(ESC_DOUBLE_STRIKE_OFF)

    from desktop.utils.barcode_generator import Code128Generator

    for item in items:
        info = _extract_pricetag_item_data(
            item,
            products,
            promotions,
            customers,
            ppn_rate,
            price_includes_tax=price_includes_tax,
            harga_bayar_fn=harga_bayar_fn,
        )
        p_name = clean_escpos_text(info["p_name"])[:col_w]
        sku = clean_escpos_text(info["sku"])
        code_display = clean_escpos_text(info["code_display"])
        rack_loc = clean_escpos_text(info["rack_loc"])
        reg_price = info["reg_price"]
        member_price = info["member_price"]
        has_discount = member_price < reg_price
        period_str = clean_escpos_text(info["period_str"])
        now_date_str = clean_escpos_text(info["now_date_str"])
        barcode = clean_escpos_text(info["barcode"])

        for _ in range(copies):
            # Center Store Header
            payload.extend(b"\x1b\x61\x01")  # Center
            payload.extend(ESC_EMPHASIZE_ON)
            payload.extend(f"{store_name[:col_w]}\r\n".encode("ascii", errors="replace"))
            payload.extend(ESC_EMPHASIZE_OFF)
            payload.extend(f"{sep_line}\r\n".encode("ascii", errors="replace"))

            # Product Name
            payload.extend(ESC_EMPHASIZE_ON)
            payload.extend(f"{p_name}\r\n".encode("ascii", errors="replace"))
            payload.extend(ESC_EMPHASIZE_OFF)

            # Details
            payload.extend(b"\x1b\x61\x00")  # Left
            if col_w >= 40:
                payload.extend(f"SKU: {sku:<12} PLU: {code_display}\r\n".encode("ascii", errors="replace"))
            else:
                payload.extend(f"SKU:{sku[:10]} PLU:{code_display[:10]}\r\n".encode("ascii", errors="replace"))
            payload.extend(f"Lokasi Rak: {rack_loc}\r\n".encode("ascii", errors="replace"))
            payload.extend(f"{dash_line}\r\n".encode("ascii", errors="replace"))

            if is_promo and has_discount:
                reg_fmt = f"Rp {round(reg_price):,}".replace(",", ".")
                mbr_fmt = f"Rp {round(member_price):,}".replace(",", ".")
                if col_w >= 40:
                    payload.extend(f"HARGA NORMAL : {reg_fmt}\r\n".encode("ascii", errors="replace"))
                    payload.extend(ESC_EMPHASIZE_ON)
                    payload.extend(f"HARGA MEMBER : {mbr_fmt}  [PROMO]\r\n".encode("ascii", errors="replace"))
                    payload.extend(ESC_EMPHASIZE_OFF)
                    payload.extend(f"Periode      : {period_str}\r\n".encode("ascii", errors="replace"))
                else:
                    payload.extend(f"NORMAL : {reg_fmt}\r\n".encode("ascii", errors="replace"))
                    payload.extend(ESC_EMPHASIZE_ON)
                    payload.extend(f"MEMBER : {mbr_fmt} [PROMO]\r\n".encode("ascii", errors="replace"))
                    payload.extend(ESC_EMPHASIZE_OFF)
                    payload.extend(f"Periode: {period_str[:22]}\r\n".encode("ascii", errors="replace"))
            else:
                price_fmt = f"Rp {round(reg_price):,}".replace(",", ".")
                payload.extend(b"HARGA : ")
                payload.extend(ESC_EMPHASIZE_ON)
                payload.extend(f"{price_fmt}\r\n".encode("ascii", errors="replace"))
                payload.extend(ESC_EMPHASIZE_OFF)

            payload.extend(f"{dash_line}\r\n".encode("ascii", errors="replace"))

            # Barcode
            payload.extend(b"\x1b\x61\x01")  # Center
            if barcode and barcode != "0000000":
                try:
                    bc_height = 42 if is_80mm else 34
                    bc_bytes = Code128Generator.generate_escpos_bytes(barcode, height=bc_height)
                    payload.extend(bc_bytes)
                    payload.extend(b"\r\n")
                    payload.extend(f"*{barcode}*\r\n".encode("ascii", errors="replace"))
                except Exception:
                    payload.extend(f"*{barcode}*\r\n".encode("ascii", errors="replace"))

            payload.extend(f"Update: {now_date_str}\r\n".encode("ascii", errors="replace"))
            payload.extend(f"{sep_line}\r\n".encode("ascii", errors="replace"))
            # Feed spasi & gunting label (7 baris aman agar seluruh teks melewati pisau auto-cutter)
            payload.extend(b"\r\n\r\n\r\n\r\n\r\n\r\n\r\n")
            payload.extend(GS_CUT_FULL)

    success, msg = send_raw_to_printer(target_printer, bytes(payload), doc_name="PriceTag Tokoku POS")
    if success:
        return True, f"Berhasil mencetak {len(items)} label harga ke '{target_printer}'"
    return False, f"Gagal mencetak ke printer '{target_printer}': {msg}"


def print_pricetag_label_printer(
    items: List[dict],
    printer_name: Optional[str] = None,
    label_size: str = "70x35",
    tag_style: str = "PROMO",
    copies: int = 1,
    products: Optional[List[dict]] = None,
    promotions: Optional[List[dict]] = None,
    customers: Optional[List[dict]] = None,
    ppn_rate: float = 0.0,
    price_includes_tax: bool = False,
) -> Tuple[bool, str]:
    """
    Mencetak label harga rak ke printer label barcode (TSPL Command).
    """
    if not items:
        return False, "Tidak ada item label harga untuk dicetak."

    target_printer = printer_name or client_config.get("label_printer_name") or client_config.get("printer_name")
    installed = get_installed_windows_printers()
    default_p = get_default_windows_printer()

    if not target_printer or target_printer not in installed or target_printer in ["Default Printer", "Default Windows Printer"]:
        # Cari printer label khusus jika ada di daftar terpasang
        label_printers = [p for p in installed if any(k in p.lower() for k in ["label", "tsc", "xprinter", "barcode", "zebra", "gprinter", "panda"])]
        target_printer = label_printers[0] if label_printers else (default_p or (installed[0] if installed else None))

    if not target_printer:
        return False, "Printer tujuan tidak ditemukan atau belum terhubung."

    # IO-002: Tolak pengiriman perintah TSPL ke printer kasir thermal roll (ESC/POS) agar tidak merusak kertas struk
    p_lower = str(target_printer).lower()
    if is_thermal_printer(target_printer) and not any(k in p_lower for k in ["label", "tsc", "barcode", "sticker", "xp-"]):
        return False, (
            f"Printer '{target_printer}' adalah printer kasir thermal roll (ESC/POS), "
            f"bukan printer label barcode (TSPL). Silakan gunakan opsi 'Thermal POS (ESC/POS)' atau "
            f"pilih printer label yang sesuai di pengaturan."
        )

    store_name = client_config.get("store_name", "TOKOKU MINIMARKET").upper()
    is_promo = "PROMOSI" in tag_style.upper() or "KUNING" in tag_style.upper()

    w_mm = 70
    h_mm = 35
    if "40" in label_size:
        w_mm, h_mm = 40, 30
    elif "50" in label_size:
        w_mm, h_mm = 50, 30

    payload = bytearray()
    for item in items:
        info = _extract_pricetag_item_data(
            item,
            products,
            promotions,
            customers,
            ppn_rate,
            price_includes_tax=price_includes_tax,
        )
        tspl_bytes = generate_tspl_pricetag(
            info, store_name=store_name, width_mm=w_mm, height_mm=h_mm,
            is_promo=is_promo, copies=copies
        )
        payload.extend(tspl_bytes)

    success, msg = send_raw_to_printer(target_printer, bytes(payload), doc_name="PriceTag Label TSPL")
    if success:
        return True, f"Berhasil mengirim {len(items)} label TSPL ke '{target_printer}'"
    return False, f"Gagal mengirim TSPL ke '{target_printer}': {msg}"


# Alias for backward compatibility
print_pricetag_tspl = print_pricetag_label_printer


def print_image_via_windows_gdi(printer_name: str, img: "Image.Image", doc_name: str = "Price Tag A4", is_receipt: bool = False) -> Tuple[bool, str]:
    """
    Mengirim gambar lembar cetak dokumen (A4 / label) langsung ke Windows Print Spooler
    menggunakan Win32 GDI API (gdi32.dll + winspool.drv).
    Mendukung semua printer Windows (Canon, Epson L-Series, HP, Brother, PDF, dsb.).
    """
    if not _HAS_CTYPES or sys.platform != "win32":
        return False, "Sistem operasi bukan Windows atau ctypes tidak tersedia"

    gdi32 = ctypes.WinDLL("gdi32.dll")

    CreateDCW = gdi32.CreateDCW
    CreateDCW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.LPCWSTR, ctypes.c_void_p]
    CreateDCW.restype = wintypes.HDC

    DeleteDC = gdi32.DeleteDC
    DeleteDC.argtypes = [wintypes.HDC]
    DeleteDC.restype = wintypes.BOOL

    class DOCINFO(ctypes.Structure):
        _fields_ = [
            ("cbSize", ctypes.c_int),
            ("lpszDocName", wintypes.LPCWSTR),
            ("lpszOutput", wintypes.LPCWSTR),
            ("lpszDatatype", wintypes.LPCWSTR),
            ("fwType", wintypes.DWORD)
        ]

    StartDocW = gdi32.StartDocW
    StartDocW.argtypes = [wintypes.HDC, ctypes.POINTER(DOCINFO)]
    StartDocW.restype = ctypes.c_int

    EndDoc = gdi32.EndDoc
    EndDoc.argtypes = [wintypes.HDC]
    EndDoc.restype = ctypes.c_int

    StartPage = gdi32.StartPage
    StartPage.argtypes = [wintypes.HDC]
    StartPage.restype = ctypes.c_int

    EndPage = gdi32.EndPage
    EndPage.argtypes = [wintypes.HDC]
    EndPage.restype = ctypes.c_int

    GetDeviceCaps = gdi32.GetDeviceCaps
    GetDeviceCaps.argtypes = [wintypes.HDC, ctypes.c_int]
    GetDeviceCaps.restype = ctypes.c_int

    SetStretchBltMode = gdi32.SetStretchBltMode
    SetStretchBltMode.argtypes = [wintypes.HDC, ctypes.c_int]
    SetStretchBltMode.restype = ctypes.c_int

    class BITMAPINFOHEADER(ctypes.Structure):
        _fields_ = [
            ("biSize", wintypes.DWORD),
            ("biWidth", wintypes.LONG),
            ("biHeight", wintypes.LONG),
            ("biPlanes", wintypes.WORD),
            ("biBitCount", wintypes.WORD),
            ("biCompression", wintypes.DWORD),
            ("biSizeImage", wintypes.DWORD),
            ("biXPelsPerMeter", wintypes.LONG),
            ("biYPelsPerMeter", wintypes.LONG),
            ("biClrUsed", wintypes.DWORD),
            ("biClrImportant", wintypes.DWORD)
        ]

    StretchDIBits = gdi32.StretchDIBits
    StretchDIBits.argtypes = [
        wintypes.HDC,
        ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
        ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
        ctypes.c_void_p, ctypes.c_void_p,
        wintypes.UINT, wintypes.DWORD
    ]
    StretchDIBits.restype = ctypes.c_int

    AbortDoc = gdi32.AbortDoc
    AbortDoc.argtypes = [wintypes.HDC]
    AbortDoc.restype = ctypes.c_int

    hdc = CreateDCW("WINSPOOL", printer_name, None, None)
    if not hdc:
        return False, f"Tidak dapat membuka koneksi GDI ke printer '{printer_name}'"

    doc_started = False
    try:
        pw = GetDeviceCaps(hdc, 8)   # HORZRES
        ph = GetDeviceCaps(hdc, 10)  # VERTRES

        # Konversi gambar ke RGB
        img_rgb = img.convert("RGB")
        w, h = img_rgb.size

        # Windows DIB mensyaratkan scanline bottom-to-top, BGR, dan 4-byte DWORD-aligned
        stride = ((w * 3 + 3) // 4) * 4
        raw_bgr = img_rgb.tobytes("raw", "BGR", stride, -1)

        bmi = BITMAPINFOHEADER()
        bmi.biSize = ctypes.sizeof(BITMAPINFOHEADER)
        bmi.biWidth = w
        bmi.biHeight = h
        bmi.biPlanes = 1
        bmi.biBitCount = 24
        bmi.biCompression = 0  # BI_RGB
        bmi.biSizeImage = len(raw_bgr)

        di = DOCINFO()
        di.cbSize = ctypes.sizeof(DOCINFO)
        di.lpszDocName = doc_name

        job_id = StartDocW(hdc, ctypes.byref(di))
        if job_id <= 0:
            return False, f"Gagal memulai pekerjaan cetak (StartDoc) di printer '{printer_name}'"
        doc_started = True

        if StartPage(hdc) <= 0:
            AbortDoc(hdc)
            doc_started = False
            return False, f"Gagal memulai halaman GDI (StartPage) di printer '{printer_name}'"

        # Mode HALFTONE (4) untuk ketajaman teks & barcode
        SetStretchBltMode(hdc, 4)

        if is_receipt:
            max_w_ratio = 0.45
            scale = min((pw * max_w_ratio) / w, ph / h, 2.5)
            dest_w = int(w * scale)
            dest_h = int(h * scale)
            dest_x = (pw - dest_w) // 2
            dest_y = int(ph * 0.04)
        else:
            scale = min(pw / w, ph / h)
            dest_w = int(w * scale)
            dest_h = int(h * scale)
            dest_x = (pw - dest_w) // 2
            dest_y = (ph - dest_h) // 2

        DIB_RGB_COLORS = 0
        SRCCOPY = 0x00CC0020
        res = StretchDIBits(
            hdc,
            dest_x, dest_y, dest_w, dest_h,
            0, 0, w, h,
            raw_bgr, ctypes.byref(bmi),
            DIB_RGB_COLORS, SRCCOPY
        )
        if res <= 0:
            AbortDoc(hdc)
            doc_started = False
            return False, f"Gagal merender gambar cetak (StretchDIBits) di printer '{printer_name}'"

        EndPage(hdc)
        EndDoc(hdc)
        doc_started = False

        return True, f"Dokumen berhasil dikirim ke printer '{printer_name}'"
    except Exception as e:
        if doc_started:
            try:
                AbortDoc(hdc)
            except Exception:
                pass
        return False, f"Error saat mencetak ke '{printer_name}': {e}"
    finally:
        DeleteDC(hdc)


def print_pricetag_a4_sheet(
    items: List[dict],
    printer_name: Optional[str] = None,
    layout: str = "Grid 6 Kolom",
    tag_style: str = "PROMO",
    copies: int = 1,
    products: Optional[List[dict]] = None,
    promotions: Optional[List[dict]] = None,
    customers: Optional[List[dict]] = None,
    ppn_rate: float = 0.0,
    price_includes_tax: bool = False,
) -> Tuple[bool, str]:
    """
    Mencetak lembar Price Tag A4 (Grid 6 Kolom / +-54 Label per lembar atau Grid 3 Kolom)
    ke printer desktop Windows / Laser.
    Menghasilkan file dokumen cetak HTML responsif dengan garis bantu potong putus-putus
    sebagai acuan pengguntingan rapi sesuai rel rak minimarket/supermarket.
    """
    if not items:
        return False, "Tidak ada item label harga untuk dicetak."

    store_name = client_config.get("store_name", "TOKOKU MINIMARKET").upper()
    is_promo = "PROMOSI" in tag_style.upper() or "KUNING" in tag_style.upper()
    is_6_col = "3" not in str(layout)
    num_cols = 6 if is_6_col else 3

    expanded_items = []
    for it in items:
        info = _extract_pricetag_item_data(
            it,
            products,
            promotions,
            customers,
            ppn_rate,
            price_includes_tax=price_includes_tax,
        )
        for _ in range(copies):
            expanded_items.append(info)

    # Susun file HTML siap cetak
    cards_html = []
    for info in expanded_items:
        reg_val = round(float(info["reg_price"]))
        reg_str = f"Rp {reg_val:,}".replace(",", ".")
        mbr_val = round(float(info["member_price"]))
        mbr_str = f"Rp {mbr_val:,}".replace(",", ".")
        barcode = html.escape(str(info["barcode"]))
        esc_pname = html.escape(str(info["p_name"]))
        esc_sku = html.escape(str(info["sku"]))
        esc_code = html.escape(str(info["code_display"]))
        esc_rack = html.escape(str(info["rack_loc"]))
        esc_period = html.escape(str(info["period_str"]))
        esc_date = html.escape(str(info["now_date_str"]))

        has_discount = mbr_val < reg_val
        if is_promo:
            if is_6_col:
                if has_discount:
                    strike_part = f"""
                        <div class="p-strike-row">
                            <span class="strike-val">{reg_str}</span>
                            <span class="badge-mem">MEMBER</span>
                        </div>
                        <div class="p-mem-price"><strong>{mbr_str}</strong></div>
                    """
                else:
                    strike_part = f"""
                        <div class="p-strike-row">
                            <span style="font-size: 5pt; font-weight: bold; color: {PRINT_INK_BLACK};">HARGA PAS</span>
                        </div>
                        <div class="p-mem-price"><strong>{reg_str}</strong></div>
                    """
                card_code = f"""
                <div class="card-promo">
                    <div class="card-p-body">
                        <div class="p-title">{esc_pname}</div>
                        <div class="p-row-meta">
                            <span>SKU: {esc_sku}</span>
                            <span style="float:right;">{esc_code}</span>
                        </div>
                        {strike_part}
                        <div class="p-period">{esc_period}</div>
                    </div>
                    <div class="banner-promo">{'PROMOSI' if has_discount else 'HARGA PAS'}</div>
                </div>
                """
            else:
                if has_discount:
                    strike_part = f"""
                        <div class="p-strike-row">
                            <span class="strike-val">{reg_str}</span>
                            <span class="badge-mem">KHUSUS MEMBER</span>
                        </div>
                        <div class="p-non-mem">Non-Member: <strong>{reg_str}</strong></div>
                        <div class="p-mem-price">Member: <strong>{mbr_str}</strong></div>
                    """
                else:
                    strike_part = f"""
                        <div class="p-strike-row">
                            <span style="font-size: 7pt; font-weight: bold; color: {PRINT_INK_BLACK};">HARGA PAS REGULER</span>
                        </div>
                        <div class="p-mem-price">Harga: <strong>{reg_str}</strong></div>
                    """
                card_code = f"""
                <div class="card-promo">
                    <div class="card-p-body">
                        <div class="p-title">{esc_pname}</div>
                        <div class="p-row-meta">
                            <span>SKU: {esc_sku}</span>
                            <span style="float:right;">{esc_code} | {esc_rack}</span>
                        </div>
                        {strike_part}
                        <div class="p-period">Update: {esc_date} | {esc_period}</div>
                    </div>
                    <div class="banner-promo">{'P R O M O S I' if has_discount else 'HARGA PAS'}</div>
                </div>
                """
        else:
            card_code = f"""
            <div class="card-std">
                <div class="p-title-std">{esc_pname}</div>
                <div class="p-price-huge">{reg_str}</div>
                <div class="p-meta-std">
                    <span>{esc_code}</span>
                    <span style="float:right;">Upd: {esc_date}</span>
                </div>
            </div>
            """
        card_wrapped = f'<div class="grid-cell">{card_code}</div>'
        cards_html.append(card_wrapped)

    if is_6_col:
        css_layout = f"""
        @page {{ size: A4 portrait; margin: 4mm; }}
        body {{ font-family: {FONT_NAME}, Arial, sans-serif; margin: 0; padding: 0; background: {PRINT_PAPER_WHITE}; }}
        .cut-guide-notice {{ font-size: 7.5pt; color: #555; text-align: center; border-bottom: 1px dashed {PRINT_LABEL_OUTLINE}; padding-bottom: 1.5mm; margin-bottom: 2mm; font-weight: bold; letter-spacing: 0.5px; }}
        .grid-container {{ display: grid; grid-template-columns: repeat(6, 1fr); border-top: 1px dashed {PRINT_LABEL_OUTLINE}; border-left: 1px dashed {PRINT_LABEL_OUTLINE}; }}
        .grid-cell {{ border-right: 1px dashed {PRINT_LABEL_OUTLINE}; border-bottom: 1px dashed {PRINT_LABEL_OUTLINE}; padding: 1.2mm; box-sizing: border-box; display: flex; flex-direction: column; }}
        .card-promo {{ background: {PRINT_PAPER_YELLOW}; border: 1px solid {PRINT_INK_BLACK}; border-radius: 1px; display: flex; flex-direction: column; justify-content: space-between; height: 28.5mm; box-sizing: border-box; overflow: hidden; }}
        .card-p-body {{ padding: 1.2mm 1.5mm; flex: 1; display: flex; flex-direction: column; justify-content: space-between; }}
        .p-title {{ font-size: 6.2pt; font-weight: bold; line-height: 1.1; max-height: 7mm; overflow: hidden; color: {PRINT_INK_BLACK}; text-transform: uppercase; }}
        .p-row-meta {{ font-size: 5pt; font-weight: bold; color: #222; margin-top: 0.5mm; }}
        .p-strike-row {{ font-size: 5.5pt; margin-top: 0.5mm; }}
        .strike-val {{ text-decoration: line-through; color: #444; }}
        .badge-mem {{ float: right; font-size: 4.8pt; font-weight: bold; background: {PRINT_INK_BLACK}; color: {PRINT_PAPER_YELLOW}; padding: 0 2px; border-radius: 1px; }}
        .p-mem-price {{ font-size: 9.5pt; font-weight: bold; color: {PRINT_INK_BLACK}; }}
        .p-period {{ font-size: 4.8pt; color: #222; font-weight: bold; }}
        .banner-promo {{ background: {PRINT_BANNER_RED}; color: {PRINT_PAPER_YELLOW}; font-size: 6pt; font-weight: bold; text-align: center; padding: 1px 0; letter-spacing: 1px; }}

        .card-std {{ background: {PRINT_PAPER_WHITE}; border: 1px solid {PRINT_INK_BLACK}; border-radius: 1px; padding: 1.5mm 2mm; height: 28.5mm; box-sizing: border-box; display: flex; flex-direction: column; justify-content: space-between; overflow: hidden; }}
        .p-title-std {{ font-size: 6.8pt; font-weight: bold; color: {PRINT_INK_BLACK}; line-height: 1.1; max-height: 8mm; overflow: hidden; text-transform: uppercase; }}
        .p-price-huge {{ font-size: 11.5pt; font-weight: bold; color: {PRINT_INK_BLACK}; margin: 1mm 0; }}
        .p-meta-std {{ font-size: 5.2pt; font-weight: bold; color: #444; display: flex; justify-content: space-between; }}
        """
        guide_text = "Garis bantu putus-putus sebagai acuan pengguntingan label harga rak (A4 Grid 6 Kolom)"
    else:
        css_layout = f"""
        @page {{ size: A4 portrait; margin: 6mm; }}
        body {{ font-family: {FONT_NAME}, Arial, sans-serif; margin: 0; padding: 0; background: {PRINT_PAPER_WHITE}; }}
        .cut-guide-notice {{ font-size: 8pt; color: #555; text-align: center; border-bottom: 1px dashed {PRINT_LABEL_OUTLINE}; padding-bottom: 2mm; margin-bottom: 3mm; font-weight: bold; }}
        .grid-container {{ display: grid; grid-template-columns: repeat(3, 1fr); border-top: 1px dashed {PRINT_LABEL_OUTLINE}; border-left: 1px dashed {PRINT_LABEL_OUTLINE}; }}
        .grid-cell {{ border-right: 1px dashed {PRINT_LABEL_OUTLINE}; border-bottom: 1px dashed {PRINT_LABEL_OUTLINE}; padding: 2.5mm; box-sizing: border-box; display: flex; flex-direction: column; }}
        .card-promo {{ background: {PRINT_PAPER_YELLOW}; border: 1px solid {PRINT_INK_BLACK}; border-radius: 2px; display: flex; flex-direction: column; justify-content: space-between; height: 32mm; box-sizing: border-box; overflow: hidden; }}
        .card-p-body {{ padding: 4px 6px; }}
        .p-title {{ font-size: 9pt; font-weight: bold; line-height: 1.1; height: 20px; overflow: hidden; color: {PRINT_INK_BLACK}; }}
        .p-row-meta {{ font-size: 6.5pt; font-weight: bold; color: #333; margin-top: 1px; }}
        .p-strike-row {{ font-size: 7.5pt; margin-top: 2px; }}
        .strike-val {{ text-decoration: line-through; color: #444; font-weight: bold; }}
        .badge-mem {{ float: right; font-size: 6pt; font-weight: bold; background: {PRINT_INK_BLACK}; color: {PRINT_PAPER_YELLOW}; padding: 1px 3px; border-radius: 2px; }}
        .p-non-mem {{ font-size: 7pt; color: {PRINT_INK_BLACK}; }}
        .p-mem-price {{ font-size: 11pt; font-weight: bold; color: {PRINT_INK_BLACK}; }}
        .p-period {{ font-size: 6pt; color: #222; font-weight: bold; }}
        .banner-promo {{ background: {PRINT_BANNER_RED}; color: {PRINT_PAPER_YELLOW}; font-size: 8pt; font-weight: bold; text-align: center; padding: 2px 0; letter-spacing: 2px; }}

        .card-std {{ background: {PRINT_PAPER_WHITE}; border: 1px solid {PRINT_INK_BLACK}; border-radius: 2px; padding: 6px; height: 32mm; box-sizing: border-box; display: flex; flex-direction: column; justify-content: space-between; }}
        .p-title-std {{ font-size: 9.5pt; font-weight: bold; color: {PRINT_INK_BLACK}; }}
        .p-price-huge {{ font-size: 16pt; font-weight: bold; color: {PRINT_INK_BLACK}; }}
        .p-meta-std {{ font-size: 7pt; font-weight: bold; color: #444; }}
        """
        guide_text = "Garis bantu putus-putus sebagai acuan pengguntingan label harga rak (A4 Grid 3 Kolom)"

    html_content = f"""<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8">
<title>Price Tag A4 - {html.escape(str(store_name))}</title>
<style>
{css_layout}
</style>
</head>
<body>
<div class="cut-guide-notice">{guide_text}</div>
<div class="grid-container">
{''.join(cards_html)}
</div>
<script>
window.onload = function() {{ window.print(); }};
</script>
</body>
</html>"""

    out_dir = get_receipts_dir()
    now_str = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    file_path = os.path.join(out_dir, f"pricetag_a4_{now_str}.html")
    with open(file_path, "w", encoding="utf-8") as f:
        f.write(html_content)

    target_p = printer_name or client_config.get("printer_name") or get_default_windows_printer()

    # 1. Cetak fisik langsung ke Windows Spooler via browser headless render + GDI
    if sys.platform == "win32" and target_p:
        browser_paths = [
            r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
            r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
            r"C:\Program Files\Google\Chrome\Application\chrome.exe",
            r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
            r"C:\Program Files\BraveSoftware\Brave-Browser\Application\brave.exe",
            r"C:\Program Files (x86)\BraveSoftware\Brave-Browser\Application\brave.exe",
        ]
        edge_bin = next((p for p in browser_paths if os.path.exists(p)), None)
        if not edge_bin:
            edge_bin = shutil.which("msedge") or shutil.which("chrome") or shutil.which("brave")

        if edge_bin:
            per_page = 54 if is_6_col else 24
            pages = [cards_html[i:i + per_page] for i in range(0, len(cards_html), per_page)] or [cards_html]
            temp_files_cleanup = []
            try:
                all_pages_ok = True
                for p_idx, page_cards in enumerate(pages, start=1):
                    png_path = os.path.join(out_dir, f"pricetag_a4_{now_str}_p{p_idx}.png")
                    temp_files_cleanup.append(png_path)
                    if len(pages) == 1:
                        src_html_path = file_path
                    else:
                        src_html_path = os.path.join(out_dir, f"pricetag_a4_{now_str}_p{p_idx}.html")
                        temp_files_cleanup.append(src_html_path)
                        page_html = f"""<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8">
<title>Price Tag A4 - {html.escape(str(store_name))}</title>
<style>
{css_layout}
</style>
</head>
<body>
<div class="cut-guide-notice">{guide_text} (Hal {p_idx}/{len(pages)})</div>
<div class="grid-container">
{''.join(page_cards)}
</div>
</body>
</html>"""
                        with open(src_html_path, "w", encoding="utf-8") as pf:
                            pf.write(page_html)

                    cmd = [
                        edge_bin,
                        "--headless",
                        "--disable-gpu",
                        "--hide-scrollbars",
                        "--window-size=2480,3508",
                        f"--screenshot={png_path}",
                        src_html_path,
                    ]
                    subprocess.run(
                        cmd,
                        capture_output=True,
                        text=True,
                        timeout=15,
                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                    )

                    if not (os.path.exists(png_path) and os.path.getsize(png_path) > 0):
                        all_pages_ok = False
                        logger.warning(f"[PriceTagA4] Screenshot halaman {p_idx}/{len(pages)} gagal dibuat")
                        break

                    with Image.open(png_path) as img:
                        ok, gdi_msg = print_image_via_windows_gdi(
                            target_p, img, doc_name=f"Price Tag A4 Hal {p_idx}/{len(pages)} - {store_name}"
                        )
                    if not ok:
                        all_pages_ok = False
                        logger.warning(f"[PriceTagA4] Direct GDI print halaman {p_idx}/{len(pages)} gagal: {gdi_msg}")
                        break

                if all_pages_ok:
                    return True, f"Sebanyak {len(expanded_items)} label harga A4 ({len(pages)} halaman) berhasil dicetak ke printer '{target_p}'."
            except Exception as e:
                logger.warning(f"[PriceTagA4] Error direct print via Edge & GDI: {e}")
            finally:
                for tmp_p in temp_files_cleanup:
                    try:
                        if os.path.exists(tmp_p):
                            os.remove(tmp_p)
                    except OSError:
                        pass

        # Fallback jika Edge atau GDI tidak merespons: Buka browser untuk print dialog
        try:
            import webbrowser
            webbrowser.open(f"file:///{file_path}")
            return True, f"Dokumen A4 ({len(expanded_items)} label) siap dicetak. Membuka dialog cetak sistem..."
        except Exception as e:
            return False, f"Gagal mencetak ke printer '{target_p}' dan gagal membuka browser: {e}"

    return True, f"Dokumen Price Tag A4 berhasil disimpan di '{file_path}'"


DEFAULT_BARCODE_LABEL_CALIBRATION = {
    "label_width_mm": 33.0,
    "label_height_mm": 15.0,
    "col_gap_mm": 2.0,
    "row_gap_mm": 2.0,
    "offset_x_mm": 0.0,
    "offset_y_mm": 0.0,
}


def _fmt_tspl_mm(val: float) -> str:
    return f"{round(float(val), 2):g}"


def _estimate_code128_modules(data: str) -> int:
    """Estimasi jumlah modul Code-128 (auto-switch Subset C untuk deret >=4 digit, sesuai TSPL '128')."""
    modules = 11  # Start
    i, n, in_c = 0, len(data), False
    while i < n:
        j = i
        while j < n and data[j].isdigit():
            j += 1
        run = j - i
        if (not in_c and run >= 4) or (in_c and run >= 2):
            pairs = run // 2
            if not in_c and i > 0:
                modules += 11  # Switch B -> C
            in_c = True
            modules += pairs * 11
            i += pairs * 2
        else:
            if in_c:
                modules += 11  # Switch C -> B
                in_c = False
            modules += 11
            i += 1
    return modules + 11 + 13  # Checksum + Stop


def resolve_barcode_label_calibration(calibration: Optional[dict] = None) -> dict:
    """Menggabungkan kalibrasi label dari argumen / client_config dengan batas aman."""
    raw = calibration if calibration is not None else (client_config.get("barcode_label_calibration") or {})
    if not isinstance(raw, dict):
        raw = {}

    def _num(key: str, lo: float, hi: float) -> float:
        try:
            v = float(raw.get(key, DEFAULT_BARCODE_LABEL_CALIBRATION[key]))
        except (TypeError, ValueError):
            v = DEFAULT_BARCODE_LABEL_CALIBRATION[key]
        return max(lo, min(hi, v))

    return {
        "label_width_mm": _num("label_width_mm", 15.0, 100.0),
        "label_height_mm": _num("label_height_mm", 10.0, 100.0),
        "col_gap_mm": _num("col_gap_mm", 0.0, 10.0),
        "row_gap_mm": _num("row_gap_mm", 0.5, 10.0),
        "offset_x_mm": _num("offset_x_mm", -15.0, 15.0),
        "offset_y_mm": _num("offset_y_mm", -10.0, 10.0),
    }


def print_barcode_labels_to_printer(
    expanded_products: List[dict],
    printer_name: Optional[str] = None,
    mode: str = "Thermal Roll",
    show_price: bool = True,
    show_store: bool = True,
    calibration: Optional[dict] = None,
) -> Tuple[bool, str]:
    """
    Mencetak barcode produk ke printer fisik (Thermal Roll ESC/POS, Label TSPL, atau Lembar A4).
    """
    if not expanded_products:
        return False, "Tidak ada produk barcode untuk dicetak."

    target_printer = printer_name or client_config.get("printer_name")
    installed = get_installed_windows_printers()
    default_p = get_default_windows_printer()

    if not target_printer or target_printer not in installed or target_printer in ["Default Printer", "Default Windows Printer", "Default"]:
        target_printer = default_p or (installed[0] if installed else None)

    store_name = client_config.get("store_name", "TOKOKU MART").upper()

    if "Line" in mode or "Label" in mode or "TSPL" in mode or "Sticker" in mode:
        store_title = clean_tspl_text(store_name)
        cal = resolve_barcode_label_calibration(calibration)

        # Cek tipe Roll Label (3 Line vs 2 Line 33x15 mm)
        is_2_line = "2 Line" in mode
        cols_per_line = 2 if is_2_line else 3

        # 203 DPI = 8 dots/mm. SIZE = rentang stiker (tanpa liner kiri/kanan) agar
        # printer center-aligned menyelaraskan x=0 tepat di tepi kiri kolom 1.
        dots_per_mm = 8.0
        label_w_mm = cal["label_width_mm"]
        label_h_mm = cal["label_height_mm"]
        col_gap_mm = cal["col_gap_mm"]
        row_gap_mm = cal["row_gap_mm"]
        roll_width_mm = cols_per_line * label_w_mm + (cols_per_line - 1) * col_gap_mm

        col_w_dots = round(label_w_mm * dots_per_mm)
        col_h_dots = round(label_h_mm * dots_per_mm)
        pitch_dots = round((label_w_mm + col_gap_mm) * dots_per_mm)
        offset_x_dots = round(cal["offset_x_mm"] * dots_per_mm)
        offset_y_dots = round(cal["offset_y_mm"] * dots_per_mm)

        # Header media & reset origin dikirim SEKALI di awal job agar sensor gap stabil antar-baris.
        tspl_lines = [
            f"SIZE {_fmt_tspl_mm(roll_width_mm)} mm, {_fmt_tspl_mm(label_h_mm)} mm",
            f"GAP {_fmt_tspl_mm(row_gap_mm)} mm, 0 mm",
            "DIRECTION 1",
            "REFERENCE 0,0",
            "SHIFT 0",
            "OFFSET 0 mm",
        ]

        def _offset_in_col(elem_w: int, min_pad: int = 8) -> int:
            half_slack = (col_w_dots - elem_w) // 2
            return max(min_pad, half_slack) if half_slack >= min_pad else max(0, half_slack)

        def _center_x(col_left: int, elem_w: int, min_pad: int = 8) -> int:
            return max(0, col_left + _offset_in_col(elem_w, min_pad))

        max_chars_f1 = max(12, (col_w_dots - 24) // 9)
        store_disp = store_title[:max_chars_f1]

        for i in range(0, len(expanded_products), cols_per_line):
            chunk = expanded_products[i : i + cols_per_line]
            tspl_lines.append("CLS")

            # Clamp offset_x negatif terhadap slack terkecil kolom 0 agar pitch antar kolom tetap seragam
            row_offset_x = offset_x_dots
            if row_offset_x < 0 and chunk:
                first_prod = chunk[0]
                f_name = clean_tspl_text(str(first_prod.get("name", "PRODUK")).upper())[:max_chars_f1]
                f_code = first_prod.get("code") or first_prod.get("sku") or _format_safe_prod_id(first_prod.get("id"), 8)
                f_raw_bc = first_prod.get("barcode")
                f_bc = clean_tspl_text(str(f_raw_bc if (f_raw_bc is not None and str(f_raw_bc).strip() and str(f_raw_bc).strip().lower() != "none") else f_code).strip())
                f_price = float(first_prod.get("sell_price", 0) or 0)
                col0_slacks = [_offset_in_col(len(f_name) * 9)]
                if show_store and store_disp:
                    col0_slacks.append(_offset_in_col(len(store_disp) * 9))
                if f_bc and f_bc != "0000000":
                    col0_slacks.append(_offset_in_col(_estimate_code128_modules(f_bc), min_pad=12))
                    col0_slacks.append(_offset_in_col(len(f"*{f_bc}*") * 9))
                if show_price and f_price > 0:
                    col0_slacks.append(_offset_in_col(len(f"Rp {round(f_price):,}".replace(",", ".")) * 13))
                row_offset_x = max(offset_x_dots, -min(col0_slacks))

            for k, prod in enumerate(chunk):
                col_left = (k * pitch_dots) + row_offset_x
                p_name = clean_tspl_text(str(prod.get("name", "PRODUK")).upper())[:max_chars_f1]
                p_code = prod.get("code") or prod.get("sku") or _format_safe_prod_id(prod.get("id"), 8)
                raw_bc = prod.get("barcode")
                barcode_str = str(raw_bc if (raw_bc is not None and str(raw_bc).strip() and str(raw_bc).strip().lower() != "none") else p_code).strip()
                barcode = clean_tspl_text(barcode_str)
                has_barcode = bool(barcode and barcode != "0000000")
                price = float(prod.get("sell_price", 0) or 0)
                has_price = bool(show_price and price > 0)
                price_str = f"Rp {round(price):,}".replace(",", ".")

                # Hitung tinggi total blok agar seimbang atas-bawah di dalam stiker 15 mm (120 dots)
                bc_h = 34
                block_h = 12  # nama produk (Font 1: 8x12)
                if show_store and store_disp:
                    block_h += 14  # 12 + 2 spasi
                if has_barcode:
                    block_h += 3 + bc_h + 3 + 12  # gap + barcode + gap + HRI Font 1
                if has_price:
                    block_h += (2 if has_barcode else 6) + 20  # gap + harga Font 2 (12x20)

                y_cur = max(4, (col_h_dots - block_h) // 2) + offset_y_dots

                if show_store and store_disp:
                    sx = _center_x(col_left, len(store_disp) * 9)
                    tspl_lines.append(f'TEXT {sx}, {max(0, y_cur)}, "1", 0, 1, 1, "{store_disp}"')
                    y_cur += 14

                nx = _center_x(col_left, len(p_name) * 9)
                tspl_lines.append(f'TEXT {nx}, {max(0, y_cur)}, "1", 0, 1, 1, "{p_name}"')
                y_cur += 12

                if has_barcode:
                    y_cur += 3
                    bc_w = _estimate_code128_modules(barcode)
                    bx = _center_x(col_left, bc_w, min_pad=12)
                    tspl_lines.append(f'BARCODE {bx}, {max(0, y_cur)}, "128", {bc_h}, 0, 0, 1, 2, "{barcode}"')
                    y_cur += bc_h + 3
                    hri = f"*{barcode}*"
                    hx = _center_x(col_left, len(hri) * 9)
                    tspl_lines.append(f'TEXT {hx}, {max(0, y_cur)}, "1", 0, 1, 1, "{hri}"')
                    y_cur += 12

                if has_price:
                    y_cur += 2 if has_barcode else 6
                    px = _center_x(col_left, len(price_str) * 13)
                    tspl_lines.append(f'TEXT {px}, {max(0, y_cur)}, "2", 0, 1, 1, "{price_str}"')

            tspl_lines.append("PRINT 1, 1")

        payload = ("\r\n".join(tspl_lines) + "\r\n").encode("ascii", errors="replace")

        if target_printer:
            success, msg = send_raw_to_printer(target_printer, payload, doc_name="Barcode Label TSPL")
            if success:
                return True, f"Berhasil mengirim {len(expanded_products)} label barcode TSPL ke '{target_printer}'"
            return False, f"Gagal kirim ke printer '{target_printer}': {msg}"
        return True, "Data label barcode TSPL berhasil diproses."

    elif "Thermal" in mode or "Roll" in mode or "Struk" in mode or ("Receipt" in (target_printer or "") or "POS" in (target_printer or "")):
        from desktop.utils.barcode_generator import Code128Generator
        payload = bytearray()
        payload.extend(ESC_INIT)
        payload.extend(ESC_EMPHASIZE_OFF)

        esc_store_name = clean_escpos_text(store_name)
        for prod in expanded_products:
            p_name = clean_escpos_text(str(prod.get("name", "PRODUK")).upper())[:32]
            p_code = prod.get("code") or prod.get("sku") or _format_safe_prod_id(prod.get("id"), 8)
            raw_bc = prod.get("barcode")
            barcode = clean_escpos_text(str(raw_bc if (raw_bc is not None and str(raw_bc).strip() and str(raw_bc).strip().lower() != "none") else p_code))
            price = float(prod.get("sell_price", 0) or 0)
            price_str = f"Rp {round(price):,}".replace(",", ".")

            payload.extend(b"\x1b\x61\x01")  # Center
            if show_store:
                payload.extend(ESC_EMPHASIZE_ON)
                payload.extend(f"{esc_store_name}\r\n".encode("ascii", errors="replace"))
                payload.extend(ESC_EMPHASIZE_OFF)

            payload.extend(f"{p_name}\r\n".encode("ascii", errors="replace"))

            if barcode and barcode != "0000000":
                try:
                    bc_bytes = Code128Generator.generate_escpos_bytes(barcode, height=42)
                    payload.extend(bc_bytes)
                    payload.extend(b"\r\n")
                    payload.extend(f"*{barcode}*\r\n".encode("ascii", errors="replace"))
                except Exception:
                    payload.extend(f"*{barcode}*\r\n".encode("ascii", errors="replace"))

            if show_price and price > 0:
                payload.extend(ESC_EMPHASIZE_ON)
                payload.extend(f"{price_str}\r\n".encode("ascii", errors="replace"))
                payload.extend(ESC_EMPHASIZE_OFF)

            payload.extend(b"------------------------------------------\r\n")
            # FEED sebelum cut (7 baris aman agar teks harga & garis pemisah melewati pisau auto-cutter)
            payload.extend(b"\r\n\r\n\r\n\r\n\r\n\r\n\r\n")
            payload.extend(GS_CUT_FULL)

        if target_printer:
            success, msg = send_raw_to_printer(target_printer, bytes(payload), doc_name="Barcode Stiker POS")
            if success:
                return True, f"Berhasil mencetak {len(expanded_products)} label barcode ke '{target_printer}'"
            return False, f"Gagal kirim ke printer '{target_printer}': {msg}"
        return True, "Data barcode thermal berhasil diproses."

    else:
        # A4 Sheet
        from desktop.utils.barcode_generator import Code128Generator
        cols = 3 if "Grid 3 Kolom" in mode else 4
        out_dir = get_receipts_dir()
        now_str = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        file_path = os.path.join(out_dir, f"barcodes_a4_{now_str}.html")
        esc_store = html.escape(store_name)

        cards_html = []
        for prod in expanded_products:
            p_code = prod.get("code") or prod.get("sku") or _format_safe_prod_id(prod.get("id"), 8)
            raw_bc = prod.get("barcode")
            barcode_clean = str(raw_bc if (raw_bc is not None and str(raw_bc).strip() and str(raw_bc).strip().lower() != "none") else p_code).strip()
            esc_pname = html.escape(str(prod.get("name", "PRODUK")).upper())
            esc_barcode = html.escape(barcode_clean)
            price = float(prod.get("sell_price", 0) or 0)
            price_str = f"Rp {round(price):,}".replace(",", ".")

            img_tag = ""
            if barcode_clean and barcode_clean != "0000000":
                try:
                    bc_img = Code128Generator.generate_image(
                        barcode_clean, module_width=2, height=48, show_text=False, quiet_zone=8
                    )
                    buf = io.BytesIO()
                    bc_img.save(buf, format="PNG")
                    b64 = base64.b64encode(buf.getvalue()).decode("ascii")
                    img_tag = f'<img class="bc-img" src="data:image/png;base64,{b64}" alt="{esc_barcode}" />'
                except Exception:
                    img_tag = ""

            card = f"""
            <div class="bc-card">
                {'<div class="bc-store">' + esc_store + '</div>' if show_store else ''}
                <div class="bc-name">{esc_pname}</div>
                {img_tag}
                <div class="bc-code">*{esc_barcode}*</div>
                {'<div class="bc-price">' + price_str + '</div>' if show_price and price > 0 else ''}
            </div>
            """
            cards_html.append(card)

        html_content = f"""<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8">
<title>Katalog Barcode - {esc_store}</title>
<style>
@page {{ size: A4 portrait; margin: 10mm; }}
body {{ font-family: {FONT_NAME}, Arial, sans-serif; margin: 0; padding: 0; background: {PRINT_PAPER_WHITE}; }}
.grid-container {{ display: grid; grid-template-columns: repeat({cols}, 1fr); gap: 4mm; }}
.bc-card {{ border: 1px dashed {PRINT_LABEL_OUTLINE}; border-radius: 4px; padding: 4px; text-align: center; min-height: 25mm; box-sizing: border-box; }}
.bc-store {{ font-size: 7pt; font-weight: bold; color: #555; }}
.bc-name {{ font-size: 8pt; font-weight: bold; margin: 2px 0; color: {PRINT_INK_BLACK}; }}
.bc-img {{ max-width: 100%; height: 12mm; object-fit: contain; display: block; margin: 2px auto; }}
.bc-code {{ font-family: '{FONT_MONO_NAME}', monospace; font-size: 9pt; font-weight: bold; letter-spacing: 1px; color: {PRINT_INK_BLACK}; }}
.bc-price {{ font-size: 8.5pt; font-weight: bold; color: {COLOR_SUCCESS}; margin-top: 2px; }}
</style>
</head>
<body>
<div class="grid-container">
{''.join(cards_html)}
</div>
<script>
window.onload = function() {{ window.print(); }};
</script>
</body>
</html>"""

        with open(file_path, "w", encoding="utf-8") as f:
            f.write(html_content)

        try:
            if sys.platform == "win32":
                import webbrowser
                webbrowser.open(f"file:///{file_path}")
                return True, f"Katalog Barcode A4 ({len(expanded_products)} label) siap dicetak."
        except Exception:
            pass

        return True, f"File Barcode A4 disimpan di '{file_path}'"


def generate_tspl_asset_label(asset: dict, store_name: Optional[str] = None) -> bytes:
    """Menghasilkan perintah TSPL (50x30 mm, 203 DPI) berisi QR Code dan identitas Aktiva Tetap."""
    s_name = clean_tspl_text(store_name or client_config.get("store_name") or "TOKOKU")[:22].upper()
    code = clean_tspl_text(asset.get("asset_code") or "AST-0000")[:30]
    name = clean_tspl_text(asset.get("name") or "AKTIVA TETAP")[:22]
    brand_model = clean_tspl_text(" ".join(x for x in [asset.get("brand"), asset.get("model_type")] if x))[:22]
    loc = clean_tspl_text(asset.get("location") or asset.get("category") or "-")[:22]
    acq = clean_tspl_text(str(asset.get("acquisition_date") or "-"))[:12]

    lines = [
        "SIZE 50 mm, 30 mm",
        "GAP 2 mm, 0 mm",
        "DIRECTION 1",
        "CLS",
        f'TEXT 12, 8, "1", 0, 1, 1, "{s_name}"',
        f'QRCODE 12, 28, L, 4, A, 0, "{code}"',
        f'TEXT 130, 32, "2", 0, 1, 1, "{code[:16]}"',
        f'TEXT 130, 60, "1", 0, 1, 1, "{name}"',
    ]
    if brand_model:
        lines.append(f'TEXT 130, 82, "1", 0, 1, 1, "{brand_model}"')
    lines.append(f'TEXT 130, 104, "1", 0, 1, 1, "Lok: {loc}"')
    lines.append(f'TEXT 130, 126, "1", 0, 1, 1, "Beli: {acq}"')
    lines.append("PRINT 1, 1\r\n")
    return "\r\n".join(lines).encode("ascii", errors="replace")


def print_fixed_asset_labels(
    assets: List[dict],
    mode: str = "A4_HTML",
    target_printer: Optional[str] = None,
    store_name: Optional[str] = None,
    open_browser: bool = True,
) -> Tuple[bool, str]:
    """Mencetak label identifikasi QR Code Aktiva Tetap ke Stiker Thermal (TSPL) atau Lembar A4 HTML."""
    if not assets:
        return False, "Tidak ada aktiva tetap yang dipilih untuk dicetak labelnya."

    eff_store = store_name or client_config.get("store_name") or "TOKOKU POS"

    if mode.upper() == "TSPL":
        payload = bytearray()
        for ast in assets:
            payload.extend(generate_tspl_asset_label(ast, store_name=eff_store))
        if target_printer:
            ok, msg = send_raw_to_printer(target_printer, bytes(payload), doc_name="Label Aktiva Tetap TSPL")
            if ok:
                return True, f"Berhasil mengirim {len(assets)} label aktiva TSPL ke '{target_printer}'."
            return False, f"Gagal mengirim label TSPL ke '{target_printer}': {msg}"
        return True, f"Payload TSPL untuk {len(assets)} label aktiva berhasil disusun."

    # Default: A4 HTML QR Grid (printer kantor/inkjet biasa)
    import io
    import base64
    out_dir = get_receipts_dir()
    now_str = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    file_path = os.path.join(out_dir, f"asset_labels_a4_{now_str}.html")

    try:
        import qrcode
        has_qr = True
    except ImportError:
        qrcode = None
        has_qr = False

    cards_html = []
    esc_store = html.escape(str(eff_store).upper())
    for ast in assets:
        code = str(ast.get("asset_code") or "-")
        esc_code = html.escape(code)
        esc_name = html.escape(str(ast.get("name") or "-"))
        bm = " ".join(x for x in [ast.get("brand"), ast.get("model_type")] if x)
        esc_bm = html.escape(bm or "-")
        esc_loc = html.escape(str(ast.get("location") or "-"))
        esc_ser = html.escape(str(ast.get("serial_no") or "-"))
        esc_acq = html.escape(str(ast.get("acquisition_date") or "-"))

        if has_qr:
            qr = qrcode.QRCode(version=1, box_size=4, border=1)
            qr.add_data(code)
            qr.make(fit=True)
            img = qr.make_image(fill_color="black", back_color="white")
            buf = io.BytesIO()
            img.save(buf, format="PNG")
            b64_qr = base64.b64encode(buf.getvalue()).decode("ascii")
            qr_block = f'<img class="qr" src="data:image/png;base64,{b64_qr}" alt="{esc_code}"/>'
        else:
            qr_block = f'<div class="qr-fallback">{esc_code}</div>'

        cards_html.append(f"""
        <div class="asset-tag">
            <div class="tag-hdr"><span>{esc_store}</span><span>INVENTARIS ASET</span></div>
            <div class="tag-body">
                {qr_block}
                <div class="tag-info">
                    <div class="code">{esc_code}</div>
                    <div class="name">{esc_name}</div>
                    <div class="meta">Merk/Tipe: {esc_bm}</div>
                    <div class="meta">Lokasi: {esc_loc}</div>
                    <div class="meta">SN: {esc_ser} | Beli: {esc_acq}</div>
                </div>
            </div>
        </div>""")

    html_content = f"""<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8">
<title>Label Aktiva Tetap - {esc_store}</title>
<style>
@page {{ size: A4 portrait; margin: 10mm; }}
body {{ font-family: {FONT_NAME}, Arial, sans-serif; margin: 0; padding: 10px; background: #ffffff; }}
.toolbar {{ display: flex; justify-content: space-between; align-items: center; margin-bottom: 12px; padding-bottom: 8px; border-bottom: 1px solid #cbd5e1; }}
.grid {{ display: grid; grid-template-columns: repeat(2, 1fr); gap: 5mm; }}
.asset-tag {{ border: 1px solid #0f766e; border-radius: 6px; padding: 6px 8px; page-break-inside: avoid; background: #ffffff; }}
.tag-hdr {{ display: flex; justify-content: space-between; font-size: 7pt; font-weight: bold; color: #0f766e; border-bottom: 1px solid #ccfbf1; padding-bottom: 3px; margin-bottom: 5px; }}
.tag-body {{ display: flex; gap: 8px; align-items: center; }}
.qr {{ width: 64px; height: 64px; flex-shrink: 0; }}
.qr-fallback {{ width: 64px; height: 64px; border: 1px dashed #64748b; display: flex; align-items: center; justify-content: center; font-size: 7pt; text-align: center; }}
.tag-info {{ font-size: 8pt; line-height: 1.3; overflow: hidden; }}
.code {{ font-family: '{FONT_MONO_NAME}', monospace; font-size: 9pt; font-weight: bold; color: #0f172a; }}
.name {{ font-weight: bold; color: #0f172a; margin-bottom: 2px; }}
.meta {{ font-size: 7.5pt; color: #475569; }}
@media print {{ .toolbar {{ display: none; }} body {{ padding: 0; }} }}
</style>
</head>
<body>
<div class="toolbar">
    <b>Cetak Label Aktiva Tetap ({len(assets)} Unit)</b>
    <button onclick="window.print()">Cetak Sekarang</button>
</div>
<div class="grid">{''.join(cards_html)}</div>
</body>
</html>"""

    with open(file_path, "w", encoding="utf-8") as f:
        f.write(html_content)

    if open_browser:
        try:
            import webbrowser
            webbrowser.open(f"file:///{os.path.abspath(file_path)}")
        except Exception:
            pass

    return True, f"Label Aktiva Tetap ({len(assets)} unit) siap dicetak: {file_path}"