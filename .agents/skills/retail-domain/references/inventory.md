# Inventory

Sumber: `services/inventory_ledger_service.py`, `moving_average_service.py`, `routers/inventory_router.py`, `procurement_router.py`.

## Aturan (WAJIB)
- Semua perubahan stok lewat `record_stock_movement()`. Jangan mengubah `product_stocks` langsung. `stock_movements` adalah sumber kebenaran.
- Jenis mutasi memakai `MovementTypeEnum`; qty positif, kecuali STOCK_OPNAME boleh negatif.
- HPP rata-rata bergerak per cabang dan produk. Barang masuk memperbaruinya (`receive_cost`); barang keluar memakai rata-rata saat itu dan menyimpannya di mutasi.
- Kasir menolak jual bila stok toko tidak cukup. Jangan dilonggarkan tanpa keputusan pemilik.
- Selama KKSO aktif, pindah Gudang ke Display diblokir. Finalisasi butuh hitung Gudang dan Display, izin `inventory_opname_finalize`, dan jurnal selisih.
- Rekalkulasi saldo hanya oleh yang berizin, setelah backup, tidak saat jam transaksi.

## Uji
Saldo = jumlah mutasi; kartu stok = saldo; HPP setelah beli dua harga; retur beli dan jual; opname lebih dan kurang.
