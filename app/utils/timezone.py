"""
⚡ TOKOKU BACKEND TIMEZONE HELPER (Asia/Jakarta / WIB)
=============================================================================
Menyediakan helper zona waktu sentral untuk seluruh backend TOKOKU:
- Menjamin konsistensi tanggal dan waktu operasi (WIB = UTC+7).
- Mencegah diskrepansi tanggal saat backend berjalan di server VPS/cloud dengan
  default timezone non-WIB (misal UTC), terutama di sekitar tengah malam (00:00 - 06:59 WIB).
=============================================================================
"""

import datetime
from typing import Optional, Union

try:
    import zoneinfo
    TIMEZONE_JKT = zoneinfo.ZoneInfo("Asia/Jakarta")
except Exception:
    TIMEZONE_JKT = datetime.timezone(datetime.timedelta(hours=7), name="WIB")

WIB_TZ = TIMEZONE_JKT


def get_now_wib() -> datetime.datetime:
    """
    Mengembalikan datetime saat ini dengan timezone-aware Asia/Jakarta (WIB).
    """
    return datetime.datetime.now(TIMEZONE_JKT)


def get_today_wib() -> datetime.date:
    """
    Mengembalikan date hari ini berdasarkan waktu kalender Asia/Jakarta (WIB).
    Gunakan fungsi ini menggantikan `date.today()` di seluruh backend.
    """
    return get_now_wib().date()


def get_now_wib_naive() -> datetime.datetime:
    """
    Mengembalikan datetime saat ini dalam waktu WIB tetapi tanpa tzinfo (naive).
    Cocok untuk kolom database SQL standar (MySQL/SQLite DATETIME) yang tidak menyimpan timezone offset
    namun mengharapkan waktu lokal WIB yang konsisten.
    """
    return get_now_wib().replace(tzinfo=None)


# Alias untuk kemudahan dan fleksibilitas pemanggilan
today_wib = get_today_wib
now_wib = get_now_wib
now_wib_naive = get_now_wib_naive
