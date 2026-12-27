# Laporan (`report_*_view.py`)

## Susunan (WAJIB)
1. Judul.
2. Filter: periode dengan preset (Hari Ini, 7 Hari, Bulan Ini, Bulan Lalu), cabang, filter khusus, tombol Tampilkan.
3. Ringkasan: semua angka yang sudah ada.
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

## Tata letak baku jendela laporan (mengalahkan "Susunan" di atas)
Topbar berasal dari satu tempat (`main_window.py`): judul, "Diperbarui", "Segarkan [F5]", "Tutup Laporan [Esc]". Di bawahnya, urutan tetap:

1. **Tab** (bila ada).
2. **Panel filter.** Baris 1: Periode [dari][kalender] s/d [sampai][kalender], 24px, preset (Hari Ini, Bulan Ini, Bulan Lalu). Baris 2: Cabang, filter khusus, Cari, lalu "Tampilkan" (primary) dan "Reset". Aksi ekspor/cetak rata kanan di baris 1.
3. **Ringkasan:** kartu sama lebar, label 12, angka 24 bold `TEXT_PRIMARY`. Warna hanya untuk kondisi bermasalah.
4. **Tabel.**
5. **Pagination** (komponen.md).

Buat satu helper kerangka laporan dan pakai di semua `report_*` serta buku AP/AR.

- **Judul:** hanya di topbar. Tidak diulang di panel.
- **Segarkan:** hanya topbar (F5). Hapus dari panel setelah dipastikan F5 memuat ulang tab aktif dengan filter yang sama. Status seperti "Terekonsiliasi" tetap.
- **Label:** "Tampilkan" (bukan Filter/Terapkan), "Reset", "Ekspor Excel", "Ekspor CSV", "Cetak / PDF", kalender "Pilih".
- Aksi yang mengubah data (misalnya Rekalkulasi GL) dipisah 24px dari ekspor dan meminta konfirmasi.
- **Tabel:** semua `Treeview` dengan zebra yang sama, font 14 regular. Status dibedakan lewat kolom status berteks; bila baris diberi tag, cukup latar lembut pada baris bermasalah, tanpa bold dan tanpa mewarnai seluruh teks. Ubah `tag_configure(..., font=...)`.
- Kolom kode/barcode cukup lebar, tidak terpotong.
- **Laporan keuangan** yang berupa teks monospace: tetap sampai user menyetujui konversi ke Treeview hierarki, karena ekspor atau cetak bisa bergantung padanya.
- Kosong: `PageStateOverlay` yang sama di semua laporan.
