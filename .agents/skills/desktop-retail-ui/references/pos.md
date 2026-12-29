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
- Metode di tombol kasir saat ini: CASH, QRIS, DEBIT, CREDIT, POINT, SPLIT (lihat `pos_view.py`). Jangan menambah metode (mis. TRANSFER) di UI tanpa diminta dan tanpa ada di kode.
- Split: tiap baris metode dan nominal, total dibayar dan sisa selalu terlihat, Selesai nonaktif selama sisa > 0.
- Poin: saldo dan nilai tukar terlihat. PPN inklusif/eksklusif diberi label, tarif dari sistem, bukan teks tetap di UI.
- Enter di kolom bayar atau F12 menyelesaikan, Delete menghapus item keranjang.

## Tata letak layar kasir (`views/pos_view.py`)

### Input (barcode F2, pelanggan F9, uang diterima)
- Satu bingkai fokus saja. `CTkEntry` menggambar tepinya sendiri, jadi `tk.Entry` di dalamnya tidak boleh diberi ring oleh `install_global_keyboard_focus_ring`.
- Tinggi: barcode 48px, pelanggan dan uang diterima 40px. Tombol di sebelahnya sama tinggi.
- Label dan input sejajar di tengah, jarak 8px. Bingkai panel memberi padding 8px di semua sisi.
- Ketiga input memakai radius, warna tepi, dan padding teks yang sama.

### Tombol
- Aksi bawah (F1, F6, F3, F5, Del): tinggi 40px, jarak 8px. Del di ujung, dipisah 24px, gaya bingkai merah.
- Metode bayar: grid 2 kolom, lebar sama (`uniform`), jarak 8px antar kolom dan baris, tinggi 40px. Metode terpilih memakai latar `COLOR_PRIMARY_SOFT`, teks dan tepi `COLOR_PRIMARY`.
- Nominal cepat: 4 kolom lebar sama, jarak 8px, tinggi 40px.
- Bayar 48px, Batal 40px, jarak 8px.
- Dilarang `padx=0` atau `padx=1` antar tombol.

### Panel
- Kolom promo: teks membungkus sesuai lebar, tidak terpotong. "Segarkan" tidak menempel ke tepi.
- Antar bagian panel kanan 16px.
- Semua shortcut, tombol, dan urutan fokus barcode dipertahankan.
