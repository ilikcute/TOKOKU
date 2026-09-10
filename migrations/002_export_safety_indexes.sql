-- =============================================================================
-- TOKOKU DATABASE MIGRATION SCRIPT #002
-- Tujuan: Menambahkan Composite Index Pendukung Ekspor/Filter Laporan (Temuan #5)
--  - idx_mov_ref_type  : pencarian StockMovement berdasarkan No. Transaksi/BPB
--                        (sebelumnya full table scan 552.112 baris)
--  - idx_trx_store_pay_created : filter & summary penjualan
--                        (store_id, payment_method, created_at)
-- Catatan: idempotent (skrip Python `migrate_indexes.py` mengecek keberadaan index).
-- =============================================================================

-- 1. Composite Index pada tabel stock_movements (reference_no, movement_type)
ALTER TABLE stock_movements
  ADD INDEX idx_mov_ref_type (reference_no, movement_type),
  ALGORITHM=INPLACE, LOCK=NONE;

-- 2. Composite Index pada tabel transactions (store_id, payment_method, created_at)
ALTER TABLE transactions
  ADD INDEX idx_trx_store_pay_created (store_id, payment_method, created_at),
  ALGORITHM=INPLACE, LOCK=NONE;

-- Verifikasi Index:
-- SHOW INDEX FROM stock_movements WHERE Key_name = 'idx_mov_ref_type';
-- SHOW INDEX FROM transactions WHERE Key_name = 'idx_trx_store_pay_created';