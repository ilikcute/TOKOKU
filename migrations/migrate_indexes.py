#!/usr/bin/env python3
"""
Script Migrasi Mandiri TOKOKU: Penambahan Composite Index Kinerja Tinggi
Mendukung MySQL (Online DDL INPLACE/LOCK=NONE) dan SQLite (test environment).
Catatan: Seluruh indeks di bawah ini sudah otomatis dibuat dan dirawat oleh
MIG-080 s/d MIG-209 di app/migrations.py saat server dijalankan.
File ini dipertahankan hanya sebagai utilitas manual eksternal mandiri (idempotent).
"""
import sys
import os

# Tambahkan root path proyek
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from sqlalchemy import text, inspect
from app.database import engine

def migrate():
    print("[INFO] Memulai proses migrasi composite index...")
    db_url = str(engine.url)
    is_mysql = db_url.startswith("mysql")
    
    with engine.connect() as conn:
        inspector = inspect(conn)
        
        # 1. Cek index idx_trx_created_id pada tabel transactions
        trx_indexes = [idx["name"] for idx in inspector.get_indexes("transactions")]
        if "idx_trx_created_id" not in trx_indexes:
            print("[RUN] Menambahkan index idx_trx_created_id pada tabel transactions...")
            if is_mysql:
                sql = "ALTER TABLE transactions ADD INDEX idx_trx_created_id (created_at DESC, id DESC), ALGORITHM=INPLACE, LOCK=NONE;"
            else:
                sql = "CREATE INDEX idx_trx_created_id ON transactions (created_at DESC, id DESC);"
            conn.execute(text(sql))
            conn.commit()
            print("[SUCCESS] Index idx_trx_created_id berhasil dibuat.")
        else:
            print("[INFO] Index idx_trx_created_id sudah ada, dilewati.")

        # 2. Cek index idx_td_trx_prod pada tabel transaction_details
        td_indexes = [idx["name"] for idx in inspector.get_indexes("transaction_details")]
        if "idx_td_trx_prod" not in td_indexes:
            print("[RUN] Menambahkan index idx_td_trx_prod pada tabel transaction_details...")
            if is_mysql:
                sql = "ALTER TABLE transaction_details ADD INDEX idx_td_trx_prod (transaction_id, product_id), ALGORITHM=INPLACE, LOCK=NONE;"
            else:
                sql = "CREATE INDEX idx_td_trx_prod ON transaction_details (transaction_id, product_id);"
            conn.execute(text(sql))
            conn.commit()
            print("[SUCCESS] Index idx_td_trx_prod berhasil dibuat.")
        else:
            print("[INFO] Index idx_td_trx_prod sudah ada, dilewati.")

        # 3. Cek index idx_mov_ref_type pada tabel stock_movements (Temuan #5: pencarian No. Transaksi/BPB sering full-scan 552k baris)
        sm_indexes = [idx["name"] for idx in inspector.get_indexes("stock_movements")]
        if "idx_mov_ref_type" not in sm_indexes:
            print("[RUN] Menambahkan index idx_mov_ref_type pada tabel stock_movements...")
            if is_mysql:
                sql = "ALTER TABLE stock_movements ADD INDEX idx_mov_ref_type (reference_no, movement_type), ALGORITHM=INPLACE, LOCK=NONE;"
            else:
                sql = "CREATE INDEX idx_mov_ref_type ON stock_movements (reference_no, movement_type);"
            conn.execute(text(sql))
            conn.commit()
            print("[SUCCESS] Index idx_mov_ref_type berhasil dibuat.")
        else:
            print("[INFO] Index idx_mov_ref_type sudah ada, dilewati.")

        # 4. Cek index idx_trx_store_pay_created pada tabel transactions (store_id, payment_method, created_at)
        trx_indexes = [idx["name"] for idx in inspector.get_indexes("transactions")]
        if "idx_trx_store_pay_created" not in trx_indexes:
            print("[RUN] Menambahkan index idx_trx_store_pay_created pada tabel transactions...")
            if is_mysql:
                sql = "ALTER TABLE transactions ADD INDEX idx_trx_store_pay_created (store_id, payment_method, created_at), ALGORITHM=INPLACE, LOCK=NONE;"
            else:
                sql = "CREATE INDEX idx_trx_store_pay_created ON transactions (store_id, payment_method, created_at);"
            conn.execute(text(sql))
            conn.commit()
            print("[SUCCESS] Index idx_trx_store_pay_created berhasil dibuat.")
        else:
            print("[INFO] Index idx_trx_store_pay_created sudah ada, dilewati.")

        # 5. Cek index idx_cash_mov_shift_id pada tabel cash_movements (shift_id)
        cm_indexes = [idx["name"] for idx in inspector.get_indexes("cash_movements")]
        if "idx_cash_mov_shift_id" not in cm_indexes:
            print("[RUN] Menambahkan index idx_cash_mov_shift_id pada tabel cash_movements...")
            if is_mysql:
                sql = "ALTER TABLE cash_movements ADD INDEX idx_cash_mov_shift_id (shift_id), ALGORITHM=INPLACE, LOCK=NONE;"
            else:
                sql = "CREATE INDEX idx_cash_mov_shift_id ON cash_movements (shift_id);"
            conn.execute(text(sql))
            conn.commit()
            print("[SUCCESS] Index idx_cash_mov_shift_id berhasil dibuat.")
        else:
            print("[INFO] Index idx_cash_mov_shift_id sudah ada, dilewati.")

    print("[DONE] Migrasi index selesai dengan sukses.")

if __name__ == "__main__":
    migrate()
