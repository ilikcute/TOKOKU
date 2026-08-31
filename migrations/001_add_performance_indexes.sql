-- =============================================================================
-- TOKOKU DATABASE MIGRATION SCRIPT #001
-- Tujuan: Menambahkan Composite Index pada Tabel `transactions` dan `transaction_details`
-- Target: Optimasi Query Laporan Penjualan (Eliminasi "Using filesort")
-- =============================================================================

-- 1. Composite Index pada tabel transactions (created_at DESC, id DESC)
-- Menggunakan ALGORITHM=INPLACE, LOCK=NONE untuk eksekusi online tanpa downtime/table-lock di MySQL 8.0+
ALTER TABLE transactions 
  ADD INDEX idx_trx_created_id (created_at DESC, id DESC), 
  ALGORITHM=INPLACE, LOCK=NONE;

-- 2. Composite Index pada tabel transaction_details (transaction_id, product_id)
-- Mengoptimalkan relasi join dan agregasi item produk per transaksi
ALTER TABLE transaction_details 
  ADD INDEX idx_td_trx_prod (transaction_id, product_id), 
  ALGORITHM=INPLACE, LOCK=NONE;

-- Verifikasi Index:
-- SHOW INDEX FROM transactions WHERE Key_name = 'idx_trx_created_id';
-- SHOW INDEX FROM transaction_details WHERE Key_name = 'idx_td_trx_prod';
