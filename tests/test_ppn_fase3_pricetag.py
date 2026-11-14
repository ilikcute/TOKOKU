"""
⚡ PPN-001 FASE 3 — Uji label harga rak (price tag).

Harga jual produk EKSKLUSIF PPN, sehingga label rak harus menampilkan harga yang
benar-benar dibayar konsumen (harga jual + PPN untuk produk kena pajak), tanpa
mengubah nilai yang tersimpan di antrean price tag.

Uji ini fokus pada fungsi murni + memastikan konversi benar-benar dipanggil pada
jalur tampilan/cetak, sehingga tidak bisa hilang tanpa terdeteksi.
"""
import inspect
import os
import sys

import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from desktop.views import pricetag_view as ptv  # noqa: E402


def test_produk_kena_ppn_membaca_penanda():
    assert ptv._produk_kena_ppn({"is_taxable": True}) is True
    assert ptv._produk_kena_ppn({"is_taxable": False}) is False
    # Produk tanpa penanda dianggap KENA PPN (konservatif): label tidak boleh
    # menampilkan harga lebih rendah daripada yang ditagih kasir.
    assert ptv._produk_kena_ppn({}) is True
    assert ptv._produk_kena_ppn(None) is True


def test_harga_bayar_tanpa_ppn_tidak_berubah():
    """PPN nonaktif => perilaku lama, tidak boleh ada perubahan sama sekali."""
    assert ptv._hitung_harga_bayar(10000, {"is_taxable": True}, 0.0) == 10000
    assert ptv._hitung_harga_bayar(28950, {"is_taxable": True}, 0.0) == 28950


def test_harga_bayar_produk_kena_ppn():
    # 10.000 + PPN 11% = 11.100
    assert ptv._hitung_harga_bayar(10000, {"is_taxable": True}, 11.0) == 11100.0
    # 28.950 + 11% = 32.134,5
    assert ptv._hitung_harga_bayar(28950, {"is_taxable": True}, 11.0) == round(28950 * 1.11, 2)


def test_harga_bayar_produk_bebas_ppn_tidak_ditambah():
    assert ptv._hitung_harga_bayar(10000, {"is_taxable": False}, 11.0) == 10000
    assert ptv._hitung_harga_bayar(28950, {"is_taxable": False}, 11.0) == 28950


def test_harga_bayar_produk_tidak_diketahui_dianggap_kena_ppn():
    assert ptv._hitung_harga_bayar(10000, None, 11.0) == 11100.0


def test_tarif_negatif_diabaikan():
    assert ptv._hitung_harga_bayar(10000, {"is_taxable": True}, -5.0) == 10000


# ---------------------------------------------------------------------------
# Konversi harus benar-benar dipakai di jalur tampilan & cetak
# ---------------------------------------------------------------------------
def _source_of(obj) -> str:
    return inspect.getsource(obj)


def test_kartu_label_rak_memakai_harga_bayar():
    """Kartu label (tampilan layar & A4) harus mengonversi harga konsumen."""
    src = _source_of(ptv.PriceTagView._build_single_price_tag_card)
    assert "_harga_bayar(" in src, (
        "Kartu label rak harus memakai _harga_bayar() agar harga yang tampil "
        "adalah harga yang dibayar konsumen (termasuk PPN)."
    )


def test_cetak_thermal_label_memakai_harga_bayar():
    src = _source_of(ptv.PriceTagView._print_pricetags_to_thermal)
    assert "_harga_bayar(" in src, "Cetak label thermal harus memakai _harga_bayar()"


def test_pratinjau_cetak_label_memakai_harga_bayar():
    src = _source_of(ptv.PriceTagPrintPreviewDialog._create_label_card)
    assert "_harga_bayar(" in src, "Pratinjau cetak label harus memakai _harga_bayar()"


def test_aturan_harga_adalah_sumber_tunggal():
    """
    Aturan harga bayar hanya boleh ada SATU definisi (desktop/config.py) dan
    dipakai bersama layar kasir, label rak, serta semua jalur cetak. Dua salinan
    yang menyimpang akan membuat label rak beda dari yang ditagih kasir.
    """
    from desktop.config import hitung_harga_bayar, produk_kena_ppn
    from desktop import thermal_printer as tp

    assert ptv._hitung_harga_bayar is hitung_harga_bayar
    assert ptv._produk_kena_ppn is produk_kena_ppn
    assert tp.hitung_harga_bayar is hitung_harga_bayar


# ---------------------------------------------------------------------------
# Jalur cetak FISIK: A4 & stiker TSPL harus memakai harga bayar yang sama
# ---------------------------------------------------------------------------
def test_ekstraksi_data_label_menambahkan_ppn():
    from desktop import thermal_printer as tp

    produk_kena = [{"id": 7, "barcode": "899", "is_taxable": True, "sell_price": 10000}]
    produk_bebas = [{"id": 8, "barcode": "898", "is_taxable": False, "sell_price": 10000}]

    # PPN nonaktif -> harga apa adanya (perilaku lama)
    info = tp._extract_pricetag_item_data({"new_price": 10000, "barcode": "899"}, produk_kena)
    assert info["reg_price"] == 10000

    # PPN aktif + produk kena PPN -> harga bayar
    info = tp._extract_pricetag_item_data({"new_price": 10000, "barcode": "899"}, produk_kena, ppn_rate=11.0)
    assert info["reg_price"] == 11100.0
    # MEMBER-001: diskon eceran member (tier) tidak lagi berlaku, jadi harga member
    # sama dengan harga regular. Urutan "diskon dulu, baru PPN" diuji terpisah di
    # test_ekstraksi_data_label_menghitung_ppn_setelah_diskon (lewat diskon promo).
    assert info["member_price"] == 11100.0

    # PPN aktif + produk bebas PPN -> tidak ditambah
    info = tp._extract_pricetag_item_data({"new_price": 10000, "barcode": "898"}, produk_bebas, ppn_rate=11.0)
    assert info["reg_price"] == 10000


def test_ekstraksi_data_label_menghitung_ppn_setelah_diskon():
    """
    Urutan harus diskon DULU, baru PPN. Kalau terbalik, harga member jadi berbeda
    (16.350 vs 16.317 pada contoh ini) dan label rak tidak cocok dengan kasir.
    """
    from desktop import thermal_printer as tp

    produk = [{"id": 9, "barcode": "897", "is_taxable": True, "sell_price": 15000}]
    promo = [{"is_active": True, "product_id": 9, "discount_amount": 300}]

    info = tp._extract_pricetag_item_data(
        {"new_price": 15000, "barcode": "897", "product_id": 9},
        produk, promo, None, ppn_rate=11.0
    )
    assert info["reg_price"] == 16650.0            # 15.000 + 11%
    assert info["member_price"] == 16317.0         # (15.000 - 300) + 11%, BUKAN 16.350


def test_fungsi_cetak_fisik_menerima_tarif_ppn():
    """A4 & TSPL harus punya parameter ppn_rate supaya tidak lagi eksklusif PPN."""
    import inspect
    from desktop import thermal_printer as tp

    for fn in (tp.print_pricetag_a4_sheet, tp.print_pricetag_label_printer, tp.print_pricetag_thermal_pos):
        params = inspect.signature(fn).parameters
        assert "ppn_rate" in params, f"{fn.__name__} harus menerima ppn_rate"


def test_pemanggil_cetak_meneruskan_tarif_ppn():
    """View harus benar-benar mengoper tarifnya ke jalur cetak A4 & TSPL."""
    src = _source_of(ptv.PriceTagView._do_print_selected)
    assert src.count("ppn_rate=getattr(self, \"ppn_rate\", 0.0)") >= 2, (
        "Pemanggilan cetak A4 dan TSPL harus meneruskan ppn_rate"
    )


def test_dialog_tambah_antrean_menampilkan_info_harga_rak():
    """Operator harus melihat harga rak final saat mengetik harga eksklusif."""
    assert hasattr(ptv.AddPriceTagQueueDialog, "_update_ppn_info_label"), (
        "Dialog tambah antrean harus menampilkan info harga rak termasuk PPN"
    )
    src = _source_of(ptv.AddPriceTagQueueDialog._update_ppn_info_label)
    assert "_harga_bayar(" in src


def test_antrean_tidak_menyimpan_harga_berpajak():
    """
    Nilai yang DISIMPAN ke antrean tetap harga eksklusif (sell_price), supaya
    data master & antrean tidak tercampur pajak. Yang berubah hanya tampilan.
    """
    src = _source_of(ptv.AddPriceTagQueueDialog)
    assert "add_to_price_tag_queue" in src
    # Tidak boleh ada pemanggilan penyimpanan yang memakai hasil konversi pajak
    import re
    for call in re.findall(r"add_to_price_tag_queue\(([^)]*)\)", src):
        assert "_harga_bayar" not in call, (
            "Harga yang disimpan ke antrean TIDAK boleh sudah termasuk PPN"
        )
