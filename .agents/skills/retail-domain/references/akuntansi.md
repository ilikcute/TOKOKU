# Akuntansi

Sumber: `services/journal_service.py`, `routers/eod_router.py`, `accounting_router.py`.

## Aturan (WAJIB)
- Penjualan dijurnal **gabungan saat tutup hari** (`post_eod_batch`), bukan per nota. Jangan menambah jurnal per transaksi.
- Penerimaan barang, retur beli dan jual, bayar AP/AR, opname, saldo awal, dan tutup bulan punya fungsi `post_from_*`/`post_*` sendiri. Semua jurnal lewat fungsi itu.
- Debit sama dengan kredit. Jurnal posted tidak diedit; koreksi dengan REVERSED atau jurnal balik.
- Periode LOCKED/CLOSED menolak transaksi (`is_period_locked`). Error database tidak boleh membuat pengecekan lolos.
- Buka kembali hari atau bulan: hanya yang berizin, tercatat, dan jurnal lama dibalik agar tidak ganda.
- Uang `Decimal`. Kode akun dari `account_seed.py`, jangan dikarang.

## Uji
Tutup hari diulang tidak menggandakan jurnal; reopen lalu tutup lagi; neraca seimbang; kas, piutang, utang, dan persediaan di buku besar cocok dengan laporan operasional.
