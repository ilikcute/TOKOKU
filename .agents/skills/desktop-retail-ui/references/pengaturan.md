# Pengaturan, Hak Akses, dan operasi berisiko

## Operasi berisiko (WAJIB)
Pengaman yang ada (kata konfirmasi, password admin, otorisasi supervisor, dialog konfirmasi) tidak boleh dikurangi demi tampilan.
- Pisahkan area berbahaya, tombol destructive, default fokus pada Batal.
- Sebutkan database atau toko tujuan, data yang hilang atau ditimpa, dan data yang dipertahankan.
- Selama proses: progres, tombol nonaktif, dialog tidak bisa ditutup. Hasil berhasil atau gagal tetap tampil.
- Enter tidak boleh langsung mengeksekusi.

## Hak Akses dan Pengguna (`rbac_dialog.py`)
- Daftar pengguna: nama, role, status, terkunci. Password selalu tersembunyi.
- Izin dikelompokkan per modul, dengan pencarian dan pilih semua per modul. Label bahasa awam, key tetap.
- Perubahan belum disimpan ditandai dan diperingatkan saat ditutup.
- Hapus role atau pengguna: sebutkan nama dan dampaknya. Admin terakhir dan akun sendiri tidak boleh terhapus; bila belum dicegah server, laporkan.

## Backup, Restore, Reset
- Backup: tujuan file, ukuran, dan waktu ditampilkan.
- Restore: tampilkan nama dan tanggal file, sarankan backup dulu, pertahankan otorisasi.
- Reset: pertahankan kata konfirmasi, password admin, dan konfirmasi akhir.

## Koneksi, Telegram, Station, Aktivasi
- Password dan token tersembunyi, bisa ditampilkan sementara, tidak ditulis ke log.
- Tombol Tes Koneksi atau Tes Kirim sebelum Simpan bila didukung, hasilnya tampil di dialog.
- Station: printer dan perangkat terpilih terlihat, ada tes cetak.
- Aktivasi: tampilan aktif berbeda dari tampilan belum aktif.

## Akun dan data sensitif
- Wajib ganti password (`must_change_password`): jelaskan alasannya, tidak bisa dilewati.
- HPP dan margin hanya tampil bagi yang berizin, termasuk di ekspor, cetak, dan Telegram (`can_view_hpp`).
- Pairing Telegram: kode, masa berlaku, dan status binding terlihat.
