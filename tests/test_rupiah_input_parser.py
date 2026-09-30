"""
Parser input nominal uang (`desktop/locale_id.parse_rupiah_input`).

Temuan audit: pemanggilan `str.replace(",", "").replace(".", "")` menghapus TITIK
DAN KOMA secara buta. Untuk input desimal gaya Indonesia/Inggris seperti
"15000.50" atau "15000,50" beide tanda baca dihapus sehingga hasilnya menjadi
1500050 - nilai 100x lebih besar dari yang diketik user. Parser ini
membedakan pemisah ribuan dari pemisah desimal.
"""
import pytest

from desktop.locale_id import parse_rupiah_input


@pytest.mark.parametrize("raw,expected", [
    # polos
    ("15000", 15000.0),
    ("0", 0.0),
    ("007", 7.0),
    # pemisah ribuan gaya Indonesia (titik)
    ("15.000", 15000.0),
    ("1.500.000", 1500000.0),
    ("1.234.567", 1234567.0),
    # pemisah ribuan gaya Inggris (koma)
    ("15,000", 15000.0),
    ("1,500,000", 1500000.0),
    # desimal 1-2 digit -> titik/koma sebagai pemisah desimal
    ("15000.50", 15000.5),
    ("15000,50", 15000.5),
    ("15000.5", 15000.5),
    ("15000,5", 15000.5),
    # kombinasi ribuan + desimal, desimal = tanda baca paling kanan
    ("1.500.000,50", 1500000.5),
    ("1,500,000.50", 1500000.5),
    ("1.234.567,89", 1234567.89),
    ("1,234,567.89", 1234567.89),
    # prefiks mata uang & spasi
    ("Rp 15.000", 15000.0),
    ("rp15.000", 15000.0),
    ("  15.000  ", 15000.0),
    ("15 . 000", 15000.0),
    # tanda
    ("-15.000", -15000.0),
    ("+15.000", 15000.0),
    ("-1.500.000,50", -1500000.5),
])
def test_parse_valid_amounts(raw, expected):
    assert parse_rupiah_input(raw) == pytest.approx(expected)


@pytest.mark.parametrize("raw,expected", [
    (15000, 15000.0),
    (15000.5, 15000.5),
    (0, 0.0),
])
def test_parse_numeric_input_passthrough(raw, expected):
    """int/float tidak boleh diserialisasi ulang lalu diurai ulang."""
    assert parse_rupiah_input(raw) == pytest.approx(expected)


def test_no_hundred_times_inflation():
    """
    Regresi inti: input desimal tidak boleh diperbesar 100x.

    Pendekatan lama `str.replace(",", "").replace(".", "")` menghasilkan 1500050
    untuk "15000.50" (100x). Parser harus mengembalikan 15000.5.
    """
    for raw in ("15000.50", "15000,50"):
        naive = float(str(raw).replace(",", "").replace(".", ""))
        assert naive == 1500050.0, "fixture naïf tidak mereproduksi bug 100x"
        assert parse_rupiah_input(raw) == 15000.5


def test_result_rounded_to_two_decimals():
    assert parse_rupiah_input(1234.5678) == 1234.57
    assert parse_rupiah_input("1.500.000,567") == 1500000.57


def test_three_digits_after_separator_is_thousands_not_decimal():
    """
    Aturan disambiguasi: 3 digit di belakang separator dianggap pemisah ribuan
    gaya Indonesia ("15.000"), bukan desimal. Karena itu "1234.567" ditolak
    (kelompok depan 4 digit, pengelompokan tidak valid).
    """
    assert parse_rupiah_input("123.456") == 123456.0
    with pytest.raises(ValueError):
        parse_rupiah_input("1234.567")


@pytest.mark.parametrize("raw", [
    None, "", "   ", "abc", "15.000.00a", "1.2.3", "1.2345", "15.", ".500",
    "1,2345", "1.00.000", "12 34 56x", "Rp",
])
def test_invalid_input_raises_value_error(raw):
    with pytest.raises(ValueError):
        parse_rupiah_input(raw)


def test_reachable_from_styles_module():
    """`desktop.styles` harus mengekspor parser yang sama (dipakai modal AP/AR)."""
    from desktop import styles

    assert styles.parse_rupiah_input is parse_rupiah_input
    assert styles.parse_rupiah_input("1.500.000,50") == 1500000.5
