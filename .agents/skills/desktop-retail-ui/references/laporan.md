# Laporan (`report_*_view.py`)

## Susunan (WAJIB)
1. Judul.
2. Filter: periode dengan preset (Hari Ini, 7 Hari, Bulan Ini, Bulan Lalu), cabang, filter khusus, tombol Tampilkan.
3. Ringkasan maksimal 4 angka.
4. Tabel.
5. Aksi ekspor dan cetak di kanan, hanya yang didukung layar itu.

## Aturan (WAJIB)
- Muat data lewat `run_in_background()` dengan `channel` agar hasil lama tidak menimpa hasil baru.
- Tabel data memakai `TablePaginator`. Laporan keuangan berbentuk hierarki boleh tanpa pagination.
- Total dan ekspor mencakup **seluruh hasil filter**, bukan hanya halaman yang tampil. Verifikasi ini saat audit.
- Teks kiri, angka kanan. Negatif pada laporan keuangan dalam kurung.
- Filter yang dipakai tercantum di hasil ekspor dan cetak.
- Ekspor lewat `desktop/export_helper.py` (termasuk sanitasi sel), jangan menulis penulis file baru.
- Ekspor dan cetak disabled saat memuat atau data kosong. Tampilkan progres dan lokasi file.
- Grafik hanya bila membantu membandingkan, dengan label tidak terpotong.
- Data margin, gaji, dan audit kasir mengikuti hak akses.
