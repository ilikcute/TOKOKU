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

def export_records_to_csv(filepath: str, headers: List[str], rows: List[List[Any]]) -> str:
    """
    Mengekspor data tabel laporan ke file CSV dengan UTF-8-BOM (utf-8-sig).
    Kompatibel langsung dengan Microsoft Excel tanpa kerusakan karakter / desimal.
    """
    parent_dir = os.path.dirname(filepath)
    if parent_dir and not os.path.exists(parent_dir):
        os.makedirs(parent_dir, exist_ok=True)

    with open(filepath, mode="w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f, delimiter=";", quoting=csv.QUOTE_MINIMAL)
        writer.writerow(headers)
        for row in rows:
            clean_row = []
            for cell in row:
                if isinstance(cell, Decimal):
                    clean_row.append(format_decimal_for_export(cell))
                elif isinstance(cell, (datetime, date)):
                    clean_row.append(format_wib_datetime(cell))
                elif cell is None:
                    clean_row.append("")
                else:
                    clean_row.append(str(cell))
            writer.writerow(clean_row)

    return filepath
