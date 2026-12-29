# Metode pembayaran POS

QRIS ada di [qris.md](qris.md). Enum: `PaymentMethodEnum`; alur: `routers/pos_router.py`; jurnal: `services/journal_service.py`.

| Metode | Arti di proyek | Akun | Syarat |
|---|---|---|---|
| CASH | Tunai | 1101 | Uang diterima cukup, kembalian hanya dari tunai, masuk kas laci shift |
| DEBIT | Kartu lewat mesin EDC (belum terintegrasi) | 1104 | Kasir memastikan struk EDC berhasil, kode approval dicatat |
| CREDIT | **Tempo/piutang pelanggan**, bukan kartu kredit | 1201 | Pelanggan terdaftar aktif, membuat AR dengan jatuh tempo |
| POINT | Tukar poin member, 1 poin = Rp 1 | cek di `journal_service.py` | Saldo cukup, ditolak saat offline |
| SPLIT | Gabungan | sesuai porsi | Total porsi = tagihan; porsi CREDIT wajib pelanggan |
| TRANSFER | **Ditolak di POS**, hanya pelunasan AP/AR | - | - |

## Aturan (WAJIB)
- Server menentukan tagihan dan memvalidasi tiap porsi. Klien tidak dipercaya.
- Kas laci shift hanya bertambah dari porsi tunai dikurangi kembalian.
- Poin tidak diperoleh dari porsi yang dibayar dengan poin.
- Satu checkout = satu `idempotency_key`; stok, AR, poin, dan kas dalam satu transaksi database.
- Periode yang sudah ditutup menolak transaksi.

## Retur dan pengembalian dana
- Refund CREDIT hanya untuk transaksi asal tempo, mengurangi sisa AR; kelebihan di atas sisa AR dikembalikan tunai.
- Poin yang diperoleh atau ditukar disesuaikan proporsional (verifikasi di kode).
- DEBIT dan QRIS: cara pengembalian mengikuti kebijakan pemilik, dicatat dengan referensi.

## Belum diputuskan pemilik (tanyakan, jangan dikarang)
Limit piutang per pelanggan, lama tempo, siapa boleh menjual tempo, minimum tukar poin, masa berlaku poin, biaya EDC.

## Uji
Tiap metode dan split, retur tiap metode, lalu cocokkan struk, laporan shift (kas), jurnal tutup hari, AR, dan saldo poin.
