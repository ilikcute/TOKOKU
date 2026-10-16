import csv
import os
from decimal import Decimal, ROUND_HALF_UP
from datetime import datetime, date
from typing import List, Any, Dict, Optional

def format_decimal_for_export(val: Any) -> str:
    """
    Format angka moneter untuk CSV Excel deterministik.
    Contoh:
      Decimal("3500") -> "3500.00"
      Decimal("3500.5") -> "3500.50"
      Decimal("0") -> "0.00"
      Decimal("-3500") -> "-3500.00"
    """
    if val is None:
        return "0.00"
    try:
        d = Decimal(str(val)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        return f"{d:.2f}"
    except Exception:
        return "0.00"

def format_wib_datetime(dt_val: Any) -> str:
    """Format tanggal & jam ke zona waktu Asia/Jakarta (WIB)"""
    if dt_val is None:
        return "-"
    if isinstance(dt_val, str):
        return dt_val.replace("T", " ").split(".")[0]
    if isinstance(dt_val, (datetime, date)):
        return dt_val.strftime("%Y-%m-%d %H:%M:%S") if isinstance(dt_val, datetime) else dt_val.strftime("%Y-%m-%d")
    return str(dt_val)

def sanitize_csv_cell(cell: Any) -> str:
    """
    Sanitasi sel teks dari potensi CSV / Formula Injection (CWE-1236).
    Mencegah eksekusi formula di Excel jika sel teks diawali '=', '+', '-', '@', '\\t', atau '\\r'.
    Jika nilai adalah angka numerik sah, nilai tidak di-escape.
    """
    if cell is None:
        return ""
    if isinstance(cell, Decimal):
        return format_decimal_for_export(cell)
    if isinstance(cell, (datetime, date)):
        return format_wib_datetime(cell)
    if isinstance(cell, (int, float)):
        return str(cell)

    s = str(cell)
    if s and s[0] in ("=", "+", "-", "@", "\t", "\r"):
        # Jika string diawali tanda + atau - namun sebenarnya angka valid (misal "-1500" atau "+25.5")
        if s[0] in ("+", "-"):
            try:
                float(s)
                return s
            except ValueError:
                pass
        return f"'{s}"
    return s


def export_records_to_csv(filepath: str, headers: List[str], rows: List[List[Any]]) -> str:
    """
    Mengekspor data tabel laporan ke file CSV dengan UTF-8-BOM (utf-8-sig).
    Kompatibel langsung dengan Microsoft Excel tanpa kerusakan karakter / desimal
    dan aman dari kerentanan CSV / Formula Injection (CWE-1236).
    """
    parent_dir = os.path.dirname(filepath)
    if parent_dir and not os.path.exists(parent_dir):
        os.makedirs(parent_dir, exist_ok=True)

    with open(filepath, mode="w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f, delimiter=";", quoting=csv.QUOTE_MINIMAL)
        writer.writerow([sanitize_csv_cell(h) for h in headers])
        for row in rows:
            clean_row = [sanitize_csv_cell(c) for c in row]
            writer.writerow(clean_row)

    return filepath
