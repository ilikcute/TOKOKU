# Query dan index

## Skala acuan
Sekitar 15 ribu produk; `stock_movements` pernah tercatat 552 ribu baris. Uji dengan volume setara atau lebih.

## Target (DISARANKAN, di jaringan toko)
Scan barcode < 200ms, simpan transaksi < 1s, halaman daftar < 500ms, laporan bulanan < 5s.

## Aturan (WAJIB)
- Daftar: filter, urut, dan pagination di server. Tanpa `.all()` pada tabel yang terus tumbuh tanpa batas.
- Total dan agregasi dihitung di database (`SUM`, `GROUP BY`), bukan memuat semua baris.
- Hindari N+1: `selectinload` untuk koleksi, `joinedload` untuk relasi tunggal. Ambil hanya kolom yang dipakai pada laporan besar.
- Filter tanggal memakai rentang: `created_at >= awal AND created_at < akhir_plus_1`. Jangan `func.date(kolom)` di `WHERE` karena index tidak dipakai.
- `LIKE '%x%'` tidak memakai index B-tree. Untuk barcode dan kode pakai pencocokan persis atau awalan; pencarian nama dibatasi `limit`.
- Index mengikuti pola nyata: kolom kesetaraan dulu, lalu rentang atau urutan. Buktikan dengan `EXPLAIN` (`type`, `key`, `rows`). Cek index yang sudah ada agar tidak ganda.
- Ekspor dan impor besar diproses per batch dengan progres. Satu commit per batch hanya bila sebagian berhasil memang aman.

## Mengukur
Aktifkan log query di lingkungan uji dan hitung query per endpoint. DISARANKAN: catat query di atas 500ms tanpa menulis parameter sensitif.

## Index yang sudah ada pada tabel besar (cek `models.py` untuk yang terbaru)
- `transactions`: (store_id, created_at), (created_at, id), (store_id, payment_method, created_at), (store_id, daily_closing_id, created_at), (shift_id)
- `transaction_details`: (transaction_id, product_id), (product_id, transaction_id)
- `stock_movements`: (product_id, created_at), (from_store_id, created_at), (to_store_id, created_at), (reference_no, movement_type)

Index tambahan memperlambat simpan transaksi, jadi tambah hanya bila `EXPLAIN` membuktikan perlu.
