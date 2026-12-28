import locale
import datetime
from typing import Any, Optional, Union

# -----------------------------------------------------------------------------
# 1. INDONESIAN TIMEZONE (Asia/Jakarta / WIB)
# -----------------------------------------------------------------------------
try:
    import zoneinfo
    TIMEZONE_JKT = zoneinfo.ZoneInfo("Asia/Jakarta")
except Exception:
    TIMEZONE_JKT = datetime.timezone(datetime.timedelta(hours=7), name="WIB")

WIB_TZ = TIMEZONE_JKT

# -----------------------------------------------------------------------------
# 2. LOCALE SETUP (id_ID / indonesian)
# -----------------------------------------------------------------------------
LOCALE_ID = "id_ID"

def setup_indonesian_locale():
    """Menginisialisasi locale sistem ke standar Bahasa Indonesia.
    
    PENTING: LC_NUMERIC wajib dipertahankan/dikembalikan ke 'C' (standar titik '.')
    karena Tkinter dan Tcl parsing screen distance, width, height, canvas, scaling,
    dan koordinat GUI menggunakan parser C runtime standard (strtod).
    Jika LC_NUMERIC diset ke format Indonesia (pemisah desimal koma ','), Tcl
    akan menolak angka float seperti '200.0' dan menimbulkan exception:
    _tkinter.TclError: bad screen distance "200.0"
    """
    candidates = [
        "id_ID.UTF-8", "id_ID", "indonesian", "Indonesian_Indonesia.1252",
        "id", "Indonesia", "id-ID"
    ]
    res = "C"
    for loc in candidates:
        try:
            res = locale.setlocale(locale.LC_ALL, loc)
            break
        except Exception:
            continue

    # Selalu pastikan LC_NUMERIC tetap "C" demi kompatibilitas penuh Tkinter / Tcl / CustomTkinter
    try:
        locale.setlocale(locale.LC_NUMERIC, "C")
    except Exception:
        pass

    return res

# Run setup on import
setup_indonesian_locale()

# -----------------------------------------------------------------------------
# 3. INDONESIAN DICTIONARY TRANSLATIONS (FALLBACK & FORMATTERS)
# -----------------------------------------------------------------------------
DAYS_ID = {
    0: "Senin",
    1: "Selasa",
    2: "Rabu",
    3: "Kamis",
    4: "Jumat",
    5: "Sabtu",
    6: "Minggu"
}

MONTHS_ID = {
    1: "Januari",
    2: "Februari",
    3: "Maret",
    4: "April",
    5: "Mei",
    6: "Juni",
    7: "Juli",
    8: "Agustus",
    9: "September",
    10: "Oktober",
    11: "November",
    12: "Desember"
}

MONTHS_SHORT_ID = {
    1: "Jan", 2: "Feb", 3: "Mar", 4: "Apr", 5: "Mei", 6: "Jun",
    7: "Jul", 8: "Agu", 9: "Sep", 10: "Okt", 11: "Nov", 12: "Des",
}

def get_now_wib() -> datetime.datetime:
    """Mengembalikan waktu saat ini di zona waktu Asia/Jakarta (WIB)."""
    return datetime.datetime.now(TIMEZONE_JKT)

def get_today_wib() -> datetime.date:
    """Mengembalikan tanggal hari ini (date) di zona waktu Asia/Jakarta (WIB)."""
    return get_now_wib().date()

# Alias kemudahan impor
today_wib = get_today_wib
now_wib = get_now_wib

def format_date_id(dt: Optional[Union[datetime.date, datetime.datetime]] = None, short_month: bool = True) -> str:
    """
    Format tanggal standar ui-ux-rules Indonesia: '24 Des 2026' (atau bulan penuh jika short_month=False).
    """
    if dt is None:
        dt = get_now_wib()
    day = dt.day
    month_map = MONTHS_SHORT_ID if short_month else MONTHS_ID
    month_str = month_map.get(dt.month, str(dt.month))
    year = dt.year
    return f"{day} {month_str} {year}"

def format_datetime_id(dt: Optional[Union[datetime.date, datetime.datetime]] = None, with_seconds: bool = True) -> str:
    """
    Format tanggal & jam standar Indonesia: 'Minggu, 23 Agustus 2026 11:20:30 WIB'
    """
    if dt is None:
        dt = get_now_wib()
    weekday_str = DAYS_ID.get(dt.weekday(), "")
    date_str = format_date_id(dt)
    time_fmt = "%H.%M.%S" if with_seconds else "%H.%M"
    time_str = dt.strftime(time_fmt)
    return f"{weekday_str}, {date_str} {time_str} WIB"

def format_rupiah(amount: Optional[Union[int, float, str]]) -> str:
    """
    Format nominal angka ke format mata uang Rupiah: 'Rp 150.000'
    """
    if amount is None or str(amount).strip().lower() in ("", "none", "null"):
        return "Rp 0"
    try:
        val = float(amount)
        formatted = f"{val:,.0f}".replace(",", ".")
        return f"Rp {formatted}"
    except (ValueError, TypeError):
        return f"Rp {amount}"


def format_qty_display(val: Any, signed: bool = False, unit: Optional[str] = None) -> str:
    """Format kuantitas stok: tampilkan bulat tanpa .0 untuk integer, hingga 3 desimal untuk pecahan."""
    suffix = f" {unit}" if unit else ""
    if val is None or val == "":
        return f"0{suffix}"
    try:
        num = round(float(val), 3)
    except (ValueError, TypeError):
        return f"{val}{suffix}"
    if abs(num) < 1e-9:
        return f"0{suffix}"
    body = str(int(num)) if num.is_integer() else f"{num:g}"
    if signed and num > 0:
        return f"+{body}{suffix}"
    return f"{body}{suffix}"


def parse_rupiah_input(raw: Optional[Union[int, float, str]]) -> float:
    """
    Urai input nominal uang dari user menjadi float RUPIAH tanpa risiko inflasi 100x.

    Berbeda dengan `str.replace(",", "").replace(".", "")` yang menghapus titik DAN
    koma secara buta (sehingga "15000.50" menjadi 1500050), fungsi ini membedakan
    pemisah ribuan dari pemisah desimal:

    - "15000"          -> 15000.0
    - "15.000"         -> 15000.0   (titik = pemisah ribuan gaya Indonesia)
    - "15,000"         -> 15000.0   (koma = pemisah ribuan gaya Inggris)
    - "1.500.000"      -> 1500000.0
    - "1,500,000"      -> 1500000.0
    - "15000.50"       -> 15000.5   (2 digit di belakang = desimal, bukan ribuan)
    - "15000,50"       -> 15000.5
    - "1.500.000,50"   -> 1500000.5 (pemisah desimal = tanda baca TERAKHIR)
    - "1,500,000.50"   -> 1500000.5

    Aturan disambiguasi ketika hanya ada satu jenis tanda baca:
    - muncul lebih dari sekali  -> pasti pemisah ribuan (hapus semua)
    - tepat 1 des digit di belakang -> desimal
    - tepat 3 digit di belakang   -> pemisah ribuan (konvensi Indonesia "15.000")
    - 4+ digit di belakang        -> pemisah ribuan

    Mengembalikan float yang sudah dibulatkan 2 desimal.
    Melempar ValueError bila input bukan angka valid.
    """
    if raw is None:
        raise ValueError("Nominal tidak boleh kosong.")

    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        return round(float(raw), 2)

    text = str(raw).strip()
    if not text:
        raise ValueError("Nominal tidak boleh kosong.")

    # Buang mata uang & spasi; izinkan tanda plus/minus di depan
    text = text.replace("Rp", "").replace("rp", "").replace(" ", "").replace("_", "")
    if text.startswith("+"):
        text = text[1:]
    negative = text.startswith("-")
    if negative:
        text = text[1:]

    if not text:
        raise ValueError("Nominal tidak boleh kosong.")

    has_dot = "." in text
    has_comma = "," in text

    def _strip_thousands(candidate: str, sep: str) -> str:
        """Buang pemisah ribuan, tapi hanya bila pengelompokannya valid (1-3 digit utuh)."""
        groups = candidate.split(sep)
        if not (1 <= len(groups[0]) <= 3 and all(len(g) == 3 for g in groups[1:])):
            raise ValueError(f"Nominal tidak valid: '{raw}'")
        return "".join(groups)

    if has_dot and has_comma:
        # Pemisah desimal = tanda baca paling kanan; yang lain = pemisah ribuan
        dec_sep = "," if text.rfind(",") > text.rfind(".") else "."
        thou_sep = "." if dec_sep == "," else ","
        head, _, tail_digits = text.rpartition(dec_sep)
        text = _strip_thousands(head, thou_sep) + "." + tail_digits
    elif has_dot or has_comma:
        sep = "." if has_dot else ","
        occurrences = text.count(sep)
        tail = len(text) - text.rfind(sep) - 1
        if occurrences == 1 and tail in (1, 2):
            # 1-2 digit di belakang pemisah -> desimal, normalkan ke "."
            text = text.replace(sep, ".")
        else:
            # >= 3 digit, atau muncul berkali-kali -> pemisah ribuan
            text = _strip_thousands(text, sep)

    int_part, dot, frac_part = text.partition(".")
    if not (int_part + frac_part) or not int_part.isdigit() or (dot and not frac_part.isdigit()):
        raise ValueError(f"Nominal tidak valid: '{raw}'")

    value = round(float(text), 2)
    return -value if negative else value


# ⚡ SATUAN YANG MENGIZINKAN PECAHAN DESIMAL (SSOT dari app.utils.money.DECIMAL_UNITS)
try:
    from app.utils.money import DECIMAL_UNITS
except Exception:
    DECIMAL_UNITS = {
        "KG", "KILOGRAM", "G", "GRAM", "LTR", "LITER", "L",
        "ML", "MILLILITER", "M", "MTR", "METER", "CM",
    }

def is_decimal_unit(unit: Optional[str]) -> bool:
    """Cek apakah satuan barang mengizinkan pecahan desimal (berat, volume, panjang)."""
    if not unit:
        return False
    u = str(unit).strip().upper()
    return u in DECIMAL_UNITS


def parse_qty_input(
    raw: Optional[Union[int, float, str]],
    unit: Optional[str] = None,
    allow_decimal: Optional[bool] = None,
    min_value: Optional[float] = 0.0,
    max_value: Optional[float] = None,
    default: Optional[Union[int, float]] = None
) -> Union[int, float]:
    """
    Urai input kuantitas barang dari user dengan perlindungan desimal sesuai satuan:
    - Satuan curah/timbang/ukur (KG, GRAM, LTR, METER): mengizinkan desimal (misal 1,5 atau 0,75).
    - Satuan kemasan utuh (PCS, DUS, BOTOL, dll.): WAJIB bilangan bulat. Input pecahan desimal
      (misal 2,5 pcs) ditolak dengan ValueError yang jelas dan tidak diubah menjadi 25.
    - Mencegah inflasi angka 10x-100x akibat .replace('.', '').replace(',', '').

    Contoh:
    - parse_qty_input("2,5", unit="KG")   -> 2.5
    - parse_qty_input("0,75", unit="LTR") -> 0.75
    - parse_qty_input("25", unit="PCS")   -> 25
    - parse_qty_input("2,5", unit="PCS")  -> ValueError ("Satuan 'PCS' adalah satuan hitungan utuh...")
    - parse_qty_input("1.000", unit="PCS")-> 1000
    """
    if raw is None or str(raw).strip() == "":
        if default is not None:
            return default
        raise ValueError("Jumlah kuantitas tidak boleh kosong.")

    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        num_val = float(raw)
    else:
        text = str(raw).strip().replace(" ", "").replace("_", "")
        if not text:
            if default is not None:
                return default
            raise ValueError("Jumlah kuantitas tidak boleh kosong.")

        negative = text.startswith("-")
        if negative:
            text = text[1:]
        elif text.startswith("+"):
            text = text[1:]

        has_dot = "." in text
        has_comma = "," in text

        try:
            if has_dot and has_comma:
                dec_sep = "," if text.rfind(",") > text.rfind(".") else "."
                thou_sep = "." if dec_sep == "," else ","
                head, _, tail_digits = text.rpartition(dec_sep)
                clean_head = head.replace(thou_sep, "")
                num_val = float(f"{clean_head}.{tail_digits}")
            elif has_dot or has_comma:
                sep = "." if has_dot else ","
                parts = text.split(sep)
                if len(parts) == 2:
                    dec_allowed = allow_decimal if allow_decimal is not None else is_decimal_unit(unit)
                    if sep == "." and len(parts[1]) == 3 and not dec_allowed:
                        num_val = float(parts[0] + parts[1])
                    elif sep == "," and len(parts[1]) == 3 and not dec_allowed:
                        num_val = float(parts[0] + parts[1])
                    else:
                        num_val = float(f"{parts[0]}.{parts[1]}")
                else:
                    num_val = float("".join(parts))
            else:
                num_val = float(text)
        except ValueError:
            raise ValueError(f"Format kuantitas tidak valid: '{raw}'")

        if negative:
            num_val = -num_val

    dec_allowed = allow_decimal if allow_decimal is not None else is_decimal_unit(unit)
    if not dec_allowed:
        if not num_val.is_integer():
            u_lbl = unit or "PCS"
            raise ValueError(
                f"Satuan '{u_lbl}' adalah satuan hitungan utuh. Input tidak boleh menggunakan pecahan desimal ({raw})."
            )
        result = int(num_val)
    else:
        result = int(num_val) if num_val.is_integer() else round(num_val, 3)

    if min_value is not None and result < min_value:
        raise ValueError(f"Jumlah kuantitas minimal adalah {min_value}.")
    if max_value is not None and result > max_value:
        raise ValueError(f"Jumlah kuantitas maksimal adalah {max_value}.")

    return result


def parse_date_input(raw: Any) -> Optional["datetime.date"]:
    """Parse tanggal format YYYY-MM-DD, DD/MM/YYYY, DD-MM-YYYY, atau YYYY/MM/DD; None bila kosong."""
    from datetime import datetime as _dt
    val = str(raw or "").strip()
    if not val:
        return None
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%Y/%m/%d"):
        try:
            return _dt.strptime(val, fmt).date()
        except ValueError:
            continue
    raise ValueError(f"Format tanggal tidak valid: '{val}'")


def format_decimal_id(val: Any, decimals: int = 1) -> str:
    """Format angka desimal Indonesia memakai koma (mis. 12,5)."""
    try:
        num = float(val or 0)
    except Exception:
        num = 0.0
    return f"{num:.{decimals}f}".replace(".", ",")


def format_percent_id(val: Any, decimals: int = 1) -> str:
    """Format persentase Indonesia memakai koma (mis. 12,5%)."""
    return f"{format_decimal_id(val, decimals=decimals)}%"


def format_timestamp_short_id(val: Any, with_time: bool = True) -> str:
    """Format ISO timestamp/date ke standar ringkas Indonesia: '27 Des 2026 18.37' atau '27 Des 2026'."""
    if val is None:
        return "-"
    if isinstance(val, datetime.datetime):
        return f"{format_date_id(val)} {val.strftime('%H.%M')}" if with_time else format_date_id(val)
    if isinstance(val, datetime.date):
        return format_date_id(val)
    text = str(val).strip()
    if not text or text == "-":
        return "-"
    try:
        norm = text.replace("Z", "+00:00")
        has_time = ("T" in norm) or (":" in norm and len(norm) > 10)
        if has_time:
            dt = datetime.datetime.fromisoformat(norm[:26] if "+" in norm or "T" in norm else norm[:19])
            return f"{format_date_id(dt)} {dt.strftime('%H.%M')}" if with_time else format_date_id(dt)
        dt = datetime.date.fromisoformat(norm[:10])
        return format_date_id(dt)
    except Exception:
        return text


def mask_nik_display(nik: Any, can_view_full: bool = False) -> str:
    """Masking NIK untuk peran tanpa izin HR penuh (tampilkan 4 digit terakhir saja)."""
    if nik is None:
        return "-"
    s = str(nik).strip()
    if not s or s == "-" or s.lower() == "none":
        return "-"
    if can_view_full or len(s) <= 4:
        return s
    return ("*" * max(4, len(s) - 4)) + s[-4:]



