"""
Modul Utilitas Moneter TOKOKU.
Menyediakan kalkulasi presisi tinggi menggunakan decimal.Decimal
untuk mencegah floating-point drift pada POS dan akuntansi keuangan toko.
"""
from decimal import Decimal, ROUND_HALF_UP, InvalidOperation
from typing import Any, Union, Optional

# Konstanta umum
ZERO_MONEY = Decimal("0.00")
CENT_PRECISION = Decimal("0.01")


def to_decimal(val: Any, default: Union[str, Decimal, int] = "0.00") -> Decimal:
    """
    Konversi aman dan terstandarisasi ke decimal.Decimal.
    Mencegah error biner floating-point IEEE 754 dengan mengonversi via string.
    """
    if val is None or val == "":
        return Decimal(str(default))
    if isinstance(val, Decimal):
        return val
    try:
        # Konversi float/int/str lewat str untuk membuang artefak representasi biner
        return Decimal(str(val))
    except (ValueError, InvalidOperation, TypeError):
        return Decimal(str(default))


def quantize_money(val: Any, precision: str = "0.01", rounding: str = ROUND_HALF_UP) -> Decimal:
    """
    Membulatkan nilai moneter ke tempat desimal yang ditentukan
    menggunakan standar akuntansi umum ROUND_HALF_UP.
    """
    d = to_decimal(val)
    return d.quantize(Decimal(precision), rounding=rounding)


def money_to_float(val: Any, default: float = 0.0) -> float:
    """
    Boundary converter: Mengonversi Decimal ke float untuk serialisasi
    response JSON atau grafik visual pada client UI.
    """
    if val is None:
        return default
    try:
        return float(val)
    except (ValueError, TypeError):
        return default


DECIMAL_UNITS = {"KG", "LTR", "MTR", "LITER", "GRAM", "KILOGRAM", "METER"}


def format_qty(val: Any, unit: Optional[str] = None) -> Union[int, float]:
    """
    Format kuantitas sesuai unit dan nilai:
    - Unit desimal (KG, LTR, MTR) atau nilai pecahan tetap dipertahankan sebagai float (3 desimal).
    - Unit hitungan diskrit bulat (PCS, DUS, BOX) dikembalikan sebagai int untuk efisiensi dan tampilan rapi.
    """
    if val is None:
        return 0
    try:
        f = float(val)
    except (ValueError, TypeError):
        return 0
    u = (unit or "").upper().strip()
    if u in DECIMAL_UNITS or not f.is_integer():
        return round(f, 3)
    return int(f)

