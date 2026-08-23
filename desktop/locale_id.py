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

# -----------------------------------------------------------------------------
# 2. LOCALE SETUP (id_ID / indonesian)
# -----------------------------------------------------------------------------
LOCALE_ID = "id_ID"

def setup_indonesian_locale():
    """Menginisialisasi locale sistem ke standar Bahasa Indonesia."""
    candidates = [
        "id_ID.UTF-8", "id_ID", "indonesian", "Indonesian_Indonesia.1252",
        "id", "Indonesia", "id-ID"
    ]
    for loc in candidates:
        try:
            res = locale.setlocale(locale.LC_ALL, loc)
            return res
        except Exception:
            continue
    return "C"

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

def format_rupiah(amount: Union[int, float, str]) -> str:
    """
    Format nominal angka ke format mata uang Rupiah: 'Rp 150.000'
    """
    try:
        val = float(amount)
        formatted = f"{val:,.0f}".replace(",", ".")
        return f"Rp {formatted}"
    except (ValueError, TypeError):
        return f"Rp {amount}"
