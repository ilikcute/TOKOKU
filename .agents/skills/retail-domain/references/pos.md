# POS dan shift

Sumber: `routers/pos_router.py`, `shift_router.py`, `desktop/views/pos_view.py`. Pembayaran: pembayaran.md.

## Aturan (WAJIB)
- Harga, promo, diskon member, pajak, dan total dihitung server.
- Transaksi butuh shift terbuka (verifikasi di kode). Tutup shift: uang fisik, angka sistem, selisih, otorisasi supervisor.
- Void keranjang dicatat (`cart-void-log`) dan bisa dilaporkan. Jangan menghapus pencatatan ini.
- Retur merujuk nota asal, qty tidak melebihi sisa yang belum diretur, stok dan dana dikembalikan lewat transaksi balik.
- Nota tersimpan tidak diedit atau dihapus.
- Offline: aturan yang ditolak server offline (misalnya poin) tidak boleh dilewati klien.

## Belum diputuskan pemilik
Batas diskon manual, siapa boleh void dan retur, batas hari retur, toleransi selisih kas.
