import locale
import datetime
from typing import Optional, Union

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

def get_now_wib() -> datetime.datetime:
    """Mengembalikan waktu saat ini di zona waktu Asia/Jakarta (WIB)."""
    return datetime.datetime.now(TIMEZONE_JKT)

def get_today_wib() -> datetime.date:
    """Mengembalikan tanggal hari ini (date) di zona waktu Asia/Jakarta (WIB)."""
    return get_now_wib().date()

# Alias kemudahan impor
today_wib = get_today_wib

def format_date_id(dt: Optional[Union[datetime.date, datetime.datetime]] = None) -> str:
    """
    Format tanggal standar Indonesia: '23 Agustus 2026'
    """
    if dt is None:
        dt = get_now_wib()
    day = dt.day
    month_str = MONTHS_ID.get(dt.month, str(dt.month))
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
    time_fmt = "%H:%M:%S" if with_seconds else "%H:%M"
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


