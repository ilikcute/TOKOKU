# Master Data (`master_*_view.py`)

## Umum (WAJIB)
- Search, filter, tabel dengan `TablePaginator`, tombol Tambah sebagai primary, Edit dan Hapus aktif bila ada baris terpilih.
- Form dua kolom berkelompok. Kode unik divalidasi, pesan di field.
- Hapus menyebut kode dan nama. Bila data sudah dipakai, tawarkan nonaktif jika didukung.
- Aksi mengikuti permission key.

## Per modul
- **Produk:** identitas, satuan, harga, stok. Margin terlihat, peringatan margin minus (termasuk grosir) dipertahankan. Ubah harga mengikuti izin. Impor: template, pratinjau, baris bermasalah, ringkasan hasil.
- **Kategori, Satuan:** form ringkas, jumlah pemakaian bila tersedia.
- **Rak:** lokasi dan isi rak terlihat.
- **Promo:** periode, produk, syarat, nilai, status Akan Datang/Berjalan/Berakhir. Tanggal akhir tidak sebelum mulai.
- **Pelanggan:** data, tipe harga, poin dan riwayatnya. Penyesuaian poin mengikuti izin.
- **Supplier:** kontak, tempo, rekening. Rekening mengikuti izin.
