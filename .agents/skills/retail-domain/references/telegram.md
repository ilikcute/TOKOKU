# Laporan Telegram

Sumber: `services/telegram/`.

## Aturan (WAJIB)
- Hanya chat yang sudah pairing. Peran OWNER, MANAGER, AUDITOR; akses dibatasi cabang yang diizinkan.
- HPP dan margin hanya OWNER dan AUDITOR (`can_view_margin_and_hpp`), termasuk di file ekspor.
- Rate limit dan pencatatan audit dipertahankan.
- Laporan hanya baca. Jangan menambah perintah yang mengubah data tanpa persetujuan.
- Token bot tidak masuk Git, log, atau pesan.
- Karyawan keluar atau HP hilang: akses dicabut segera; uji bahwa chat tersebut ditolak.
- Angka menyebut cabang, periode, dan waktu data. Data belum tersinkron atau hari belum ditutup diberi keterangan.
