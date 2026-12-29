# Performa aplikasi dan build

## Klien Tkinter (WAJIB)
- API, database, ekspor, dan cetak di thread latar (`run_in_background`); widget hanya disentuh main thread.
- Pencarian memakai debounce dan `channel` agar hasil lama diabaikan.
- Data yang jarang berubah boleh di-cache dengan batas waktu dan dibuang setelah diubah. Stok dan harga saat bayar diperiksa server.
- Layar ditutup: batalkan timer dan lepaskan binding. Uji buka-tutup berulang, memori tidak terus naik.
- Startup: import berat (`cv2`, `numpy`, `openpyxl`) hanya saat dipakai. Ukur waktu sampai layar login.

## Build EXE (`tools/build_all_distributions.py`)
- Jalankan test sebelum build; gagal = berhenti.
- Folder `dist/TOKOKU_POS` dibersihkan sebelum disalin agar file lama tidak ikut.
- Gagal menyalin file menghentikan build, bukan `except: pass`.
- Tidak membundel `.env`, private key lisensi, database, atau log. Generator lisensi tidak ikut installer toko.
- Nomor versi sama di aplikasi, installer, dan paket update.
- Uji installer di PC bersih tanpa Python: instal, update dari versi lama, data dan konfigurasi tetap ada.
