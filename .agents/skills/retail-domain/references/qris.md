# QRIS

## Kondisi sekarang
QRIS merchant statis dari dompet digital, diubah di aplikasi menjadi QR bernominal (`convert_static_qris_to_dynamic`). **Tidak ada payment gateway**, jadi sistem tidak tahu apakah uang sudah masuk. `MidtransQRISAdapter` masih kerangka. QR bernominal bukan bukti bayar.

## Aturan (WAJIB)
- QR hanya dari payload statis asli toko yang lolos validasi (format dan CRC). Bila kosong atau tidak valid: jangan tampilkan QR buatan sendiri, arahkan ke QRIS cetak atau metode lain.
- Nominal pada QR sama dengan total tagihan. Keranjang, diskon, atau metode berubah: QR lama dibuang dan dibuat ulang.
- Selesaikan transaksi hanya setelah kasir melihat dana masuk di **aplikasi/notifikasi merchant**, bukan tangkapan layar dari pembeli.
- Konfirmasi manual eksplisit: nominal ditampilkan, kasir mengisi referensi (`reference_no`, RRN atau 6 digit terakhir), tercatat siapa dan kapan. Enter atau scan barcode tidak boleh langsung mengonfirmasi.
- Referensi yang sama tidak dipakai untuk dua transaksi; beri peringatan.
- Kasir tidak boleh melihat teks "LUNAS" otomatis tanpa verifikasi nyata. Simulasi hanya `DEBUG=True` di database uji.
- Offline: aturan konfirmasi sama.
- Refund QRIS dilakukan di aplikasi penyedia atau tunai sesuai kebijakan pemilik; di sistem dicatat sebagai retur dengan referensi.

## Rekonsiliasi
Laporan per shift dan hari: daftar transaksi QRIS (waktu, nominal, referensi, kasir) untuk dicocokkan dengan mutasi dompet. Selisih ditandai, tidak diubah otomatis. Biaya MDR dan settlement dijurnal saat dana diterima.

## Bila nanti memakai payment gateway
Status `PAID` hanya dari server: webhook dengan verifikasi tanda tangan atau cek API. Cocokkan order, nominal, dan cabang; proses idempoten; tangani kedaluwarsa, bayar setelah batal, dan bayar dobel. Server key hanya di server.
