# Arsitektur data: FastAPI, MySQL, SQLite

## Jalur data (WAJIB)
- Layar memanggil `api_client` lewat `run_in_background()`. Offline memakai server FastAPI lokal (`local_server.py`) dengan SQLite.
- Pengecualian yang sudah ada: `sync_worker.py` membaca SQLite langsung. Jangan menambah akses SQLite atau MySQL baru dari layar.
- Kredensial MySQL tidak ada di PC kasir.
- Validasi, izin role, dan cabang diperiksa di server.

## Panggilan API (WAJIB)
- Berjalan di worker thread lewat `run_in_background` (lihat performa.md), dengan timeout.
- Load list, tabel, dan report **wajib** `channel=` agar respons lama tidak menimpa respons baru.
- Bedakan pesan: server tidak terjangkau, sesi habis, tidak berizin, data tidak valid, error server.
- Daftar data memakai pagination dan filter di server.

## Offline dan sinkronisasi (WAJIB)
- Mode (Online/Offline) selalu terlihat, beserta jumlah transaksi belum tersinkron dan waktu sinkron terakhir.
- Pertahankan mekanisme yang ada (`is_synced` dan `_synced_ledger`). Jangan diganti tanpa diminta.
- Transaksi memakai `idempotency_key` sehingga kirim ulang tidak menggandakan data.
- Ditandai tersinkron hanya setelah server mengonfirmasi.
- Gagal sinkron dan konflik stok atau harga ditampilkan, tidak dibuang atau ditimpa diam-diam.

## Skema
- Perubahan tabel MySQL dicek dampaknya ke SQLite, dengan migrasi berversi untuk keduanya.
- Perhatikan beda tipe data: uang dan tanggal di SQLite harus kembali sebagai Decimal dan tanggal yang benar.

## Uji
Putuskan server di tengah transaksi, sambungkan lagi, pastikan tidak ada data hilang atau ganda.
