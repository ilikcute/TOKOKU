# Integritas transaksi

## Transaksi database (WAJIB)
- Satu kejadian bisnis = satu transaksi: penjualan, stok, mutasi, kas, dan jurnal berhasil atau gagal bersama. `rollback` pada setiap kegagalan.
- Baca-lalu-tulis pada stok, saldo, poin, atau nomor dokumen memakai `with_for_update()` atau update atomik (`qty = qty - :n` dengan syarat cukup).
- Kunci banyak baris dalam urutan tetap (misalnya `product_id` naik) untuk mengurangi deadlock. Deadlock atau lock timeout boleh diulang terbatas, hanya bila operasinya idempoten.
- Transaksi pendek: tanpa panggilan jaringan, cetak, atau menunggu input di dalamnya.
- Operasi tulis yang bisa dikirim ulang memakai `idempotency_key` unik.
- Nomor dokumen lewat `document_number_service`.

## Uang dan qty
- Kolom `Numeric`, perhitungan `Decimal`. Jangan `float` untuk uang, HPP, atau pajak pada kode baru. Kode lama diubah hanya dengan test pembanding angka.

## Sinkron offline
- Tandai tersinkron hanya setelah server mengonfirmasi. Kirim ulang tidak boleh menggandakan.
- Gagal dicatat dan ditampilkan, tidak ditelan.
- `ALLOW_SQLITE_FALLBACK` tidak diaktifkan diam-diam: data bisa terpecah dari pusat.
- SQLite: WAL, `busy_timeout`, satu penulis pada satu waktu.

## Uji
Dua kasir menjual barang yang sama bersamaan (di MySQL, bukan SQLite), kirim ganda, dan server putus di tengah simpan. Cocokkan stok dengan kartu stok, dan debit dengan kredit.

## Transaksi bersamaan dari mesin berbeda
Tiga pengaman yang berbeda, jangan saling menggantikan:

| Risiko | Pengaman |
|---|---|
| Permintaan yang sama terkirim dua kali | `idempotency_key` unik |
| Dua kasir memotong stok, saldo, atau poin yang sama | `with_for_update()` dengan urutan kunci tetap |
| Dua dokumen mendapat nomor yang sama | Constraint `unique` pada kolom nomor |

- Satu `idempotency_key` per niat transaksi, dibuat sebelum kirim pertama dan **dipakai ulang** saat kirim ulang. Ganti hanya untuk transaksi baru.
- Kunci sama, isi sama: kembalikan hasil pertama. Kunci sama, isi berbeda: tolak. Tangani `IntegrityError` untuk dua permintaan yang tiba bersamaan.
- "Cek lalu simpan" bukan pengaman nomor, karena transaksi lain belum terlihat. Bila kena bentrok nomor: `rollback`, buat nomor baru, ulangi terbatas.
- Deadlock (1213) dan lock timeout (1205): ulangi terbatas.
- Pola acuan: checkout di `routers/pos_router.py`.
