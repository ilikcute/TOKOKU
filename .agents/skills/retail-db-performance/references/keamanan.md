# Keamanan

## Database (WAJIB)
- Aplikasi memakai user MySQL khusus berpassword, bukan `root`. Proyek ini menjalankan migrasi saat startup, reset (`TRUNCATE`), restore, dan backup, jadi mulai dengan hak penuh pada database aplikasi saja (`pos_inventory_db.*`), tanpa hak global dan tanpa `GRANT OPTION`. Persempit hanya setelah semua fitur itu diuji dengan user baru.
- MySQL hanya menerima koneksi dari server API. Port 3306 tidak dibuka ke jaringan kasir.
- Query memakai parameter. Nama tabel atau kolom dinamis hanya dari daftar tetap.

## API
- Izin, cabang, dan harga diperiksa di server. Jangan percaya nilai dari klien.
- `SECRET_KEY` unik per instalasi. `DEBUG=False` di produksi.
- Rate limit login dan token mobile dipertahankan; password di-hash bcrypt; password bawaan wajib diganti.
- Port API hanya untuk jaringan lokal, tidak diekspos ke internet. HTTP tanpa TLS dapat disadap di jaringan yang sama; untuk antar cabang pakai HTTPS atau VPN.

## Rahasia dan data
- Kredensial, token, private key tidak masuk Git, EXE, atau log. Private key lisensi tidak ada di PC toko.
- Pesan error ke user tanpa query atau stack trace.
- Gaji, NIK, HPP, data pelanggan mengikuti izin, termasuk di ekspor.
- Backup berisi seluruh data: akses dibatasi, disimpan juga di luar server, dienkripsi bila keluar toko.
- Aksi sensitif (void, retur, ubah harga, koreksi stok, restore, reset) masuk audit trail.

## Perubahan keamanan
Audit dan laporkan dulu. Mengubah kredensial, port, atau token bisa memutus kasir: minta persetujuan dan sediakan cara kembali.
