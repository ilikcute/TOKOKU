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
- Total dan ekspor mencakup **seluruh hasil filter**, bukan hanya halaman yang tampil. Verifikasi saat audit: ringkasan/total dan ekspor harus memakai dataset penuh (mis. `self.report_data` / hasil API), **bukan** `paginator.get_slice()` atau baris yang sedang tampil di Treeview.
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
- **Laporan keuangan** (`report_financial_view.py`): konversi ke Treeview sudah disetujui user, ikuti bagian di bawah.
- Kosong: `PageStateOverlay` yang sama di semua laporan.

## Laporan keuangan sebagai tabel
Neraca, Laba Rugi, Perubahan Ekuitas, dan Arus Kas memakai `Treeview`. Neraca Saldo sudah tabel. CALK juga tabel, lihat di bawah.
- Data dari `self.report_data` yang sama. Perhitungan, ekspor XLSX, dan cetak tidak diubah.
- Kolom: Kode (100px), Nama Akun (melebar), Jumlah (180px, rata kanan).
- Baris kelompok (Aset Lancar, Kewajiban, Ekuitas) 600 weight; akun diindentasi 16px; subtotal 600; total akhir 700 dengan latar `COLOR_PRIMARY_SOFT`. Ini pengecualian dari aturan tanpa bold.
- Tanpa baris "-----" atau "=====". Hierarki selalu terbuka, tanpa zebra di laporan ini.
- Angka negatif dalam kurung, hanya pada tampilan.
- Neraca: dua tabel berdampingan (Aset | Liabilitas & Ekuitas), total selalu terlihat.
- Semua akun, subtotal, total, status seimbang/selisih, peringatan "belum tutup hari", dan keterangan HPP estimasi tetap tampil. Peringatan menjadi banner di atas tabel.
- Verifikasi: tiap baris dan angka sama dengan tampilan teks sebelumnya dan dengan hasil ekspor.

### Catatan Laporan Keuangan (CALK)
Satu halaman yang bisa di-scroll, empat bagian berjudul:
1. Kebijakan akuntansi: dua kolom (Uraian, Keterangan). Teks panjang membungkus, jadi pakai grid label, bukan Treeview.
2. Akun material: Treeview (Kode, Uraian, Jumlah), dikelompokkan Kas, Utang, Piutang, Persediaan. Jumlah faktur belum lunas tetap ada.
3. Jurnal koreksi: Treeview (No. Jurnal, Tanggal, Keterangan, Nilai). Total jumlah transaksi tercatat tetap ditulis; bila hanya 10 yang ditampilkan, sebutkan "10 dari N".
4. Uji integritas: Treeview (Pemeriksaan, Hasil, Selisih), hasil berupa teks.
