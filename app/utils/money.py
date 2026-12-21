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
    Memastikan pembulatan 2 desimal akuntansi (ROUND_HALF_UP) untuk mencegah float drift.
    """
    if val is None or val == "":
        return default
    try:
        return float(quantize_money(val))
    except (ValueError, TypeError, InvalidOperation):
        return default


def calculate_loyalty_points(eligible_amount: Any, spend_per_point: Any = 1000.0) -> int:
    """
    Hitung poin loyalty seragam untuk seluruh tier: 1 poin per kelipatan spend_per_point (default Rp 1.000).
    Menggunakan Decimal floor division untuk menghindari floating-point drift.
    """
    amt = to_decimal(eligible_amount)
    if amt <= ZERO_MONEY:
        return 0
    ratio = max(Decimal("100.00"), to_decimal(spend_per_point, default="1000.00"))
    return int(amt // ratio)


def extract_transaction_point_paid(trx: Any, split_payments: Any = None) -> Decimal:
    """Mengambil nominal tagihan yang dibayar menggunakan Poin Member pada transaksi POS."""
    pm = getattr(trx, "payment_method", None)
    pm_str = (pm.value if hasattr(pm, "value") else str(pm or "")).upper()
    if pm_str in ("POINT", "SPLIT"):
        pts_redeemed = int(getattr(trx, "points_redeemed", 0) or 0)
        if pts_redeemed > 0:
            return quantize_money(pts_redeemed)
    if pm_str == "POINT":
        return quantize_money(to_decimal(getattr(trx, "grand_total", 0)))
    if pm_str == "SPLIT":
        payments = split_payments if split_payments is not None else (getattr(trx, "payments", None) or [])
        pt_sum = ZERO_MONEY
        for sp in payments:
            sp_m = getattr(sp, "payment_method", None)
            sp_str = (sp_m.value if hasattr(sp_m, "value") else str(sp_m or "")).upper()
            if sp_str == "POINT":
                pt_sum += quantize_money(to_decimal(getattr(sp, "amount", 0)))
        return pt_sum
    return ZERO_MONEY


DECIMAL_UNITS = {
    "KG", "KILOGRAM", "G", "GRAM",
    "LTR", "LITER", "L", "ML", "MILLILITER",
    "M", "MTR", "METER", "CM",
}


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


def produk_kena_ppn(product) -> bool:
    """
    True bila produk ini kena PPN.
    Bila produk tidak dapat diresolusi (None) atau penanda is_taxable tidak
    tersedia, produk dianggap KENA PPN (konservatif).
    """
    if not isinstance(product, dict):
        return True
    val = product.get("is_taxable")
    if val is None:
        return True
    if isinstance(val, str):
        return val.strip().lower() not in ("0", "false", "no", "tidak", "")
    return bool(val)


def hitung_harga_bayar(price, product=None, ppn_rate=0.0, price_includes_tax: bool = False) -> float:
    """
    Konversi harga jual EKSKLUSIF PPN menjadi harga yang dibayar konsumen.
    - price_includes_tax True -> harga sudah termasuk PPN, tidak ditambah lagi.
    - ppn_rate <= 0 (PPN nonaktif / tarif belum diketahui) -> harga apa adanya.
    - Produk diketahui & is_taxable False (bebas PPN) -> harga apa adanya.
    - Selain itu -> round(price * (1 + rate/100), 2).
    """
    try:
        nilai = float(price or 0.0)
    except (TypeError, ValueError):
        return 0.0
    if price_includes_tax:
        return nilai
    try:
        rate = float(ppn_rate or 0.0)
    except (TypeError, ValueError):
        rate = 0.0
    if rate <= 0.0:
        return nilai
    if product is not None and not produk_kena_ppn(product):
        return nilai
    return round(nilai * (1.0 + rate / 100.0), 2)


