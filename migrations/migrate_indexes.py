#!/usr/bin/env python3
"""
Script Migrasi Mandiri TOKOKU: Penambahan Composite Index Kinerja Tinggi
Mendukung MySQL (Online DDL INPLACE/LOCK=NONE) dan SQLite (test environment).
Aman dijalankan berulang kali (idempotent).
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

    print("[DONE] Migrasi index selesai dengan sukses.")

if __name__ == "__main__":
    migrate()
