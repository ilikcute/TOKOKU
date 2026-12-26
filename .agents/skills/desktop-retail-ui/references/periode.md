# Shift dan tutup periode (`shift_view`, `eod_view`, `eom_view`, `closing_archive_view`)

## Umum (WAJIB)
- Tanggal operasional, cabang, station, dan status (Buka/Tutup) selalu terlihat.
- Sebelum eksekusi: ringkasan angka dan daftar penghalang (shift belum ditutup, hari belum tutup), dengan cara menyelesaikannya.
- Konfirmasi menyebut periode dan akibatnya. Tombol nonaktif selama proses agar tidak terkirim ganda.
- Gagal cetak tidak mengulang penutupan, sediakan cetak ulang.
- Buka kembali (reopen): aksi destructive, hanya yang berizin, alasan bila API mendukung.
- Hanya online kecuali kode yang ada sudah mendukung offline.

## Shift
- Buka: kasir, station, modal awal.
- Kas masuk/keluar: jenis, kategori, nominal, keterangan.
- Tutup: uang fisik, angka sistem, selisih, alasan bila selisih. Password supervisor dipertahankan.

## Tutup Hari dan Bulan
- Tampilkan daftar hari yang belum ditutup, urut dari yang terlama.
- Z-Report dan EOM: pratinjau mengikuti cetak.md.

## Arsip
Hanya baca, filter jenis dan periode, cetak ulang.
