from __future__ import annotations

import calendar
from datetime import date, datetime, timedelta
from io import BytesIO
from typing import Iterable

from openpyxl import Workbook

from app.utils.timezone import get_today_wib

_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def _safe_excel_cell(val):
    if isinstance(val, str) and val.startswith(_FORMULA_PREFIXES):
        return f"'{val}"
    return val


def build_excel_bytes(
    headers: list[str],
    rows_iter: Iterable[Iterable[object]],
    sheet_name: str = "Laporan",
) -> BytesIO:
    """Bangun workbook Excel in-memory secara streaming (write_only=True)."""
    wb = Workbook(write_only=True)
    ws = wb.create_sheet(title=(sheet_name or "Laporan")[:31])
    ws.append([_safe_excel_cell(h) for h in headers])
    for row in rows_iter:
        ws.append([_safe_excel_cell(cell) for cell in row])
    buf = BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf


def parse_export_date_range(period_token: str | None) -> tuple[date, date, str]:
    """
    Parse periode ekspor ('today', 'week', 'month', 'YYYY-MM', atau 'YYYY-MM-DD:YYYY-MM-DD')
    dengan batas maksimal 90 hari agar tidak membebani server POS.
    """
    today = get_today_wib()
    raw = (period_token or "today").strip().lower()

    if raw in ("today", "hari", "hari_ini"):
        return today, today, today.strftime("%Y-%m-%d")
    if raw in ("week", "minggu", "minggu_ini", "7d"):
        start_d = today - timedelta(days=6)
        return start_d, today, f"{start_d:%Y-%m-%d}_sd_{today:%Y-%m-%d}"
    if raw in ("month", "bulan", "bulan_ini", "mtd"):
        start_d = today.replace(day=1)
        return start_d, today, f"{today:%Y-%m}"

    if ":" in raw:
        parts = [p.strip() for p in raw.split(":", 1)]
        try:
            start_d = datetime.strptime(parts[0], "%Y-%m-%d").date()
            end_d = datetime.strptime(parts[1], "%Y-%m-%d").date()
        except ValueError as exc:
            raise ValueError("Format rentang tanggal harus YYYY-MM-DD:YYYY-MM-DD.") from exc
        if end_d < start_d:
            raise ValueError("Tanggal akhir tidak boleh lebih awal dari tanggal mulai.")
        if (end_d - start_d).days + 1 > 90:
            raise ValueError("Ekspor via Telegram dibatasi maksimal 90 hari. Untuk rentang lebih panjang, gunakan menu Laporan di TOKOKU Desktop.")
        return start_d, end_d, f"{start_d:%Y-%m-%d}_sd_{end_d:%Y-%m-%d}"

    # Format YYYY-MM
    if len(raw) == 7 and raw[4] == "-":
        try:
            yr, mo = int(raw[:4]), int(raw[5:7])
            last_day = calendar.monthrange(yr, mo)[1]
            start_d = date(yr, mo, 1)
            end_d = date(yr, mo, last_day)
            return start_d, end_d, f"{yr:04d}-{mo:02d}"
        except Exception as exc:
            raise ValueError("Format bulan harus YYYY-MM (contoh: 2026-11).") from exc

    # Format tanggal tunggal YYYY-MM-DD
    if len(raw) == 10 and raw[4] == "-" and raw[7] == "-":
        try:
            d = datetime.strptime(raw, "%Y-%m-%d").date()
            return d, d, d.strftime("%Y-%m-%d")
        except ValueError as exc:
            raise ValueError("Format tanggal harus YYYY-MM-DD.") from exc

    raise ValueError(
        "Periode tidak dikenali. Gunakan: today, week, month, YYYY-MM, atau YYYY-MM-DD:YYYY-MM-DD (maks. 90 hari)."
    )
