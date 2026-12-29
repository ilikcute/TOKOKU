# Performa dan responsivitas

## Target (DISARANKAN, ukur pada PC kasir terlemah)
Respons klik/ketik < 100ms, buka layar < 1 detik, hasil pencarian < 300ms setelah debounce.

## Thread (WAJIB)
- Database, jaringan, cetak, ekspor, dan proses file tidak berjalan di main thread.
- Widget hanya disentuh main thread. Worker menaruh hasil di `queue.Queue`, main thread mengambilnya lewat `after()`.
- Koneksi database tidak dibagi antar thread.
- Setiap `run_in_background` yang mengisi list, tabel, atau laporan **wajib** memakai `channel=` (string stabil per layar/aksi, mis. `"report_sales:load"`). Hasil channel yang sama menimpa yang lama; abaikan hasil bila layar sudah ditutup.
- Error worker ditampilkan ke user dan dicatat di log, tidak ditelan.
- Selama proses, tombol pemicu disabled. Transaksi punya ID unik agar tidak tersimpan dua kali.

## Data (WAJIB)
- Pagination, filter, dan sort dilakukan di query. Jangan memuat seluruh tabel.
- Default 25 baris per halaman (dapat dipilih 15/25/50/100/Semua pada TablePaginator).
- Search debounce 300ms (`after` dan `after_cancel`).
- Laporan besar diproses di latar dengan progres dan tombol batal.

## Widget
- Buat layar saat pertama dibuka, pakai ulang, muat ulang hanya datanya.
- Jangan membuat ratusan widget untuk daftar. Pakai Treeview.
- Batalkan `after()` dan lepas binding global saat layar ditutup.

## Verifikasi
Uji dengan data sebesar produksi. Catat waktu buka layar dan pencarian, jangan menebak.
