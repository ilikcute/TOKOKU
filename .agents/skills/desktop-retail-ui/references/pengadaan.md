# Pengadaan (`procurement_*_view.py`)

Alur: PR → PO → Penerimaan (BPB) → Retur. Nilai status di kode tidak diubah, hanya label tampilannya.

| Status | Label | Warna badge |
|---|---|---|
| DRAFT | Draft | netral |
| PENDING | Menunggu | warning |
| APPROVED | Disetujui | info |
| ORDERED | Dipesan | info |
| PARTIAL, PARTIAL_RECEIVED | Diterima Sebagian | warning |
| RECEIVED | Diterima | success |
| REJECTED | Ditolak | error |
| CANCELLED | Dibatalkan | error |

## Aturan (WAJIB)
- Setiap tab: filter, tabel dengan `TablePaginator`, toolbar aksi. Tab mengikuti hak akses.
- Tombol aksi disabled bila tidak berlaku untuk status baris terpilih.
- Setujui, tolak, batalkan: konfirmasi menyebut nomor dokumen, supplier, dan akibat. Tolak dan batalkan meminta alasan bila API mendukung; bila tidak, laporkan.
- Ganti supplier saat item sudah diisi: konfirmasi karena item bisa hilang.
- Qty yang bukan kelipatan kemasan: konfirmasi dengan angka yang disarankan.
- Tabel item: kode, nama, satuan, qty, harga, subtotal. Total selalu terlihat tanpa scroll.
- Qty diedit di baris, Enter menyimpan dan pindah ke baris berikutnya.
- Penerimaan: tampilkan dipesan, sudah diterima, diterima sekarang, sisa. Cegah kirim ganda (`idempotency_key` dipertahankan).
- Retur: sumber BPB terlihat, qty tidak melebihi yang bisa diretur, alasan wajib.
- Cetak dokumen mengikuti cetak.md.
- Pemisahan tugas: pembuat PR tidak menyetujui PR sendiri. Tombol Setujui nonaktif dengan alasan yang terlihat; server tetap memeriksa.
