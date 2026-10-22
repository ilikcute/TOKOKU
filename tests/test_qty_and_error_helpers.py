import pytest
from desktop.locale_id import parse_qty_input, parse_rupiah_input, is_decimal_unit
from desktop.views.modal_helper import map_user_friendly_error


class TestParseQtyInput:
    def test_decimal_unit_kg(self):
        # 2,5 KG must parse to 2.5 (NOT 25)
        assert parse_qty_input("2,5", unit="KG") == 2.5
        assert parse_qty_input("2.5", unit="KG") == 2.5

    def test_decimal_unit_ltr(self):
        # 0,75 LTR must parse to 0.75 (NOT 75)
        assert parse_qty_input("0,75", unit="LTR") == 0.75
        assert parse_qty_input("0.75", unit="LTR") == 0.75

    def test_discrete_unit_rejects_decimals(self):
        # PCS is discrete, entering 2,5 or 0,75 should raise ValueError, not silently save as 25 or 75
        with pytest.raises(ValueError) as exc:
            parse_qty_input("2,5", unit="PCS")
        assert "satuan hitungan utuh" in str(exc.value)

        with pytest.raises(ValueError) as exc:
            parse_qty_input("0,75", unit="PCS")
        assert "satuan hitungan utuh" in str(exc.value)

    def test_discrete_unit_allows_integers(self):
        assert parse_qty_input("25", unit="PCS") == 25
        assert parse_qty_input(25, unit="PCS") == 25
        assert parse_qty_input("1.000", unit="PCS") == 1000

    def test_min_max_bounds(self):
        with pytest.raises(ValueError) as exc:
            parse_qty_input("0", unit="PCS", min_value=1)
        assert "minimal adalah 1" in str(exc.value)

        with pytest.raises(ValueError) as exc:
            parse_qty_input("150", unit="PCS", max_value=100)
        assert "maksimal adalah 100" in str(exc.value)

    def test_default_value_when_empty(self):
        assert parse_qty_input("", unit="PCS", default=10) == 10
        assert parse_qty_input(None, unit="KG", default=0.0) == 0.0


class TestMapUserFriendlyError:
    def test_connection_refused(self):
        err = Exception("Failed to establish a new connection: [WinError 10061] No connection could be made")
        msg = map_user_friendly_error(err)
        assert "Gagal terhubung ke Server Toko" in msg

    def test_auth_unauthorized(self):
        err = Exception("HTTP 401 Unauthorized: Invalid credentials")
        msg = map_user_friendly_error(err)
        assert "Sesi login Anda telah berakhir" in msg

    def test_duplicate_key(self):
        err = Exception("pymysql.err.IntegrityError: Duplicate entry 'BRG001' for key 'products.sku'")
        msg = map_user_friendly_error(err)
        assert "sudah terdaftar sebelumnya" in msg

    def test_standard_exception(self):
        err = Exception("Barcode dan Nama Produk wajib diisi!")
        msg = map_user_friendly_error(err)
        assert msg == "Barcode dan Nama Produk wajib diisi!"
