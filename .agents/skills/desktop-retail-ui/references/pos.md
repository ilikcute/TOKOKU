# POS / Kasir
- Alur penuh dengan keyboard, shortcut terlihat di tombol. Ikuti yang sudah ada (`views/shortcuts_dialog.py`), jangan diubah: F1 cari produk, F2 fokus barcode, F3 tahan, F4 tunai, F5 bersihkan keranjang (konfirmasi), F6 retur, F7 debit, F8 QRIS, F9 pelanggan, F10 cetak ulang, F11 layar pelanggan, F12 selesaikan pembayaran, Esc tutup.
- Barcode 48px, fokus otomatis dan kembali setelah item masuk atau dialog ditutup. Enter menambahkan item.
- Kiri 60–65% keranjang, kanan total dan aksi. Total minimal 32px bold, tombol Bayar selalu terlihat.
- Pembayaran: nominal cepat, kembalian besar, Selesai nonaktif bila uang kurang.
- Gagal cetak tidak membatalkan transaksi, sediakan cetak ulang.
- Void, retur, diskon manual: alasan dan otorisasi sesuai role.
- Shift: modal awal, lalu uang fisik, angka sistem, selisih, dan alasan.
- Struk: pratinjau monospace selebar kertas, scrollbar hanya bila perlu.

## Retur penjualan
Cari nota, pilih item, qty tidak melebihi sisa yang bisa diretur, alasan wajib, nilai pengembalian terlihat, otorisasi dipertahankan.

## Layar pelanggan
Hanya item, qty, harga, total, kembalian, dan promo. Tanpa harga beli, margin, atau data pelanggan lain. Terbaca dari jarak jauh.

## Pembayaran
- Metode: CASH, QRIS, DEBIT, CREDIT, TRANSFER, POINT, SPLIT.
- Split: tiap baris metode dan nominal, total dibayar dan sisa selalu terlihat, Selesai nonaktif selama sisa > 0.
- Poin: saldo dan nilai tukar terlihat. PPN inklusif/eksklusif diberi label, tarif dari sistem, bukan teks tetap di UI.
- Enter di kolom bayar atau F12 menyelesaikan, Delete menghapus item keranjang.
