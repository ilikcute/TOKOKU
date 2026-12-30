"""
Registry Gabungan 67 Skenario Video Tutorial Per Halaman TOKOKU POS
Diurutkan persis mengikuti struktur Menu 1–11 (MENU_CASCADES A–K)
dengan penomoran sub-menu 1.a, 1.b, ..., 11.c.
"""

from __future__ import annotations

from typing import Callable, List, Tuple

from tools.tutorial_pages_a import build_pages_a
from tools.tutorial_pages_b import build_pages_b

# Urutan resmi mengikuti MENU_CASCADES: (menu_name, [(new_tail, old_slug), ...])
MENU_ORDER: List[Tuple[str, List[Tuple[str, str]]]] = [
    ("Aplikasi", [
        ("dashboard", "01_01_dashboard"),
        ("mode_siaga", "01_02_mode_siaga"),
        ("aktivasi_aplikasi", "01_03_aktivasi_aplikasi"),
    ]),
    ("Pengaturan", [
        ("profil_toko", "09_01_profil_toko"),
        ("tampilan_nota_struk", "09_02_tampilan_nota_struk"),
        ("konfigurasi_station", "09_03_konfigurasi_station"),
        ("hak_akses_rbac", "09_04_hak_akses_rbac"),
        ("bot_telegram", "09_05_bot_telegram"),
        ("koneksi_database", "09_06_koneksi_database"),
        ("backup_restore", "09_07_backup_restore"),
        ("reset_database", "09_08_reset_database"),
    ]),
    ("Master Data", [
        ("master_produk", "05_01_master_produk"),
        ("master_kategori", "05_02_master_kategori"),
        ("master_satuan", "05_03_master_satuan"),
        ("master_rak", "05_04_master_rak"),
        ("master_promosi", "05_05_master_promosi"),
        ("master_pelanggan", "05_06_master_pelanggan"),
        ("master_supplier", "05_07_master_supplier"),
    ]),
    ("Pembelian", [
        ("pengadaan_terpadu", "04_01_pengadaan_terpadu"),
        ("purchase_request", "04_02_purchase_request"),
        ("purchase_order", "04_03_purchase_order"),
        ("penerimaan_barang", "04_04_penerimaan_barang"),
        ("retur_pembelian", "04_05_retur_pembelian"),
    ]),
    ("Penjualan", [
        ("kasir_pos", "02_01_kasir_pos"),
        ("retur_penjualan", "02_02_retur_penjualan"),
    ]),
    ("Transaksi Lain-lain", [
        ("kas_masuk_keluar", "02_04_kas_masuk_keluar"),
        ("stock_opname_kkso", "03_01_stock_opname_kkso"),
    ]),
    ("Operasional", [
        ("rekalkulasi_persediaan", "03_02_rekalkulasi_persediaan"),
        ("cetak_price_tag", "03_03_cetak_price_tag"),
        ("cetak_barcode", "03_04_cetak_barcode"),
        ("jadwal_kerja", "03_05_jadwal_kerja"),
        ("cuti_izin_lembur", "03_06_cuti_izin_lembur"),
        ("id_card_karyawan", "03_07_id_card_karyawan"),
        ("absensi_karyawan", "03_08_absensi_karyawan"),
    ]),
    ("Keuangan", [
        ("utang_usaha_ap", "06_01_utang_usaha_ap"),
        ("piutang_dagang_ar", "06_02_piutang_dagang_ar"),
        ("rekap_ppn_efaktur", "06_03_rekap_ppn_efaktur"),
        ("bagan_akun_coa", "06_04_bagan_akun_coa"),
        ("jurnal_umum_gl", "06_05_jurnal_umum_gl"),
        ("aktiva_tetap", "06_06_aktiva_tetap"),
        ("saldo_awal", "06_07_saldo_awal"),
    ]),
    ("Tutup Periode", [
        ("shift_kasir", "02_03_shift_kasir"),
        ("tutup_hari_eod", "07_01_tutup_hari_eod"),
        ("tutup_bulan_eom", "07_02_tutup_bulan_eom"),
        ("arsip_periode", "07_03_arsip_periode"),
    ]),
    ("Laporan-laporan", [
        ("laporan_penjualan_ringkasan", "08_01_laporan_penjualan"),
        ("laporan_penjualan_detail", "08_01b_laporan_penjualan_detail"),
        ("laporan_penjualan_item", "08_01c_laporan_penjualan_item"),
        ("laporan_retur_penjualan", "08_02_laporan_retur_penjualan"),
        ("laporan_penggunaan_promosi", "08_02b_laporan_penggunaan_promosi"),
        ("laporan_pembelian_bpb", "08_03_laporan_pembelian_bpb"),
        ("laporan_retur_pembelian", "08_04_laporan_retur_pembelian"),
        ("laporan_utang_ap", "08_04b_laporan_utang_ap"),
        ("laporan_piutang_ar", "08_04c_laporan_piutang_ar"),
        ("laporan_rekap_ppn", "08_04d_laporan_rekap_ppn"),
        ("laporan_saldo_stok", "08_05_laporan_saldo_stok"),
        ("laporan_hasil_kkso", "08_06_laporan_hasil_kkso"),
        ("laporan_keuangan", "08_07_laporan_keuangan"),
        ("laporan_pareto_abc", "08_08_laporan_pareto_abc"),
        ("laporan_barang_mati", "08_09_laporan_barang_mati"),
        ("laporan_audit_kasir", "08_10_laporan_audit_kasir"),
        ("laporan_pembatalan_pos", "08_10b_laporan_pembatalan_pos"),
        ("laporan_absensi", "08_11_laporan_absensi"),
        ("pusat_keputusan_owner", "08_12_pusat_keputusan_owner"),
    ]),
    ("About", [
        ("tentang_tokoku", "10_01_tentang_tokoku"),
        ("tombol_pintas", "10_02_tombol_pintas"),
        ("pemantau_log", "10_03_pemantau_log"),
    ]),
]


def build_page_chapters(win, helpers: dict) -> List[Tuple[str, str, str, str, Callable]]:
    """Kembalikan seluruh 67 chapter per halaman berurutan sesuai menu 1.a–11.c."""
    by_slug = {
        ch[0]: ch
        for ch in [*build_pages_a(win, helpers), *build_pages_b(win, helpers)]
    }
    ordered: List[Tuple[str, str, str, str, Callable]] = []
    for m_idx, (menu_name, items) in enumerate(MENU_ORDER, 1):
        menu_label = f"{m_idx}. {menu_name}"
        for i_idx, (tail, old_slug) in enumerate(items):
            assert old_slug in by_slug, f"Chapter sumber tidak ditemukan: {old_slug}"
            letter = chr(ord("a") + i_idx)
            _, _, orig_title, summary, fn = by_slug[old_slug]
            slug = f"{m_idx:02d}.{letter}_{tail}"
            title = f"{m_idx}.{letter} {orig_title}"
            ordered.append((slug, menu_label, title, summary, fn))
    assert len(ordered) == 67, f"Jumlah chapter tidak sesuai: {len(ordered)} != 67"
    return ordered
