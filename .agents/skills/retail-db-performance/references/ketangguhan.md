# Ketangguhan dan performa server

## Koneksi (WAJIB)
- Pool: `pool_pre_ping`, `pool_recycle`, `pool_timeout` dipertahankan. Total `pool_size + max_overflow` kali jumlah proses server harus di bawah `max_connections` MySQL.
- Session selalu ditutup. Panggilan API klien punya timeout; ulang otomatis hanya untuk operasi baca atau yang idempoten.
- Server atau MySQL mati lalu hidup: kasir pulih tanpa instal ulang, transaksi tidak hilang atau ganda.

## Server MySQL (DISARANKAN, ukur sebelum mengubah)
- `innodb_buffer_pool_size` disesuaikan RAM; server khusus database bisa 50–70%.
- `slow_query_log` aktif dengan `long_query_time=0.5`.
- Jangan menurunkan `innodb_flush_log_at_trx_commit` dari 1 demi kecepatan; transaksi bisa hilang saat listrik mati.

## Operasional
- Server memakai UPS. Pantau ruang disk, ukuran log, dan hasil backup.
- Log dirotasi. Laporan berat dan backup tidak dijadwalkan pada jam ramai.
- Uji beban: jumlah kasir nyata bertransaksi bersamaan sambil laporan besar dijalankan.
