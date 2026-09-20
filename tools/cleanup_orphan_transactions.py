"""
Cleanup Script: Menghapus data transaksi dan detail transaksi yang tidak ada di tabel products.
"""
import sys
import os
import time
from sqlalchemy import text

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from app.database import engine

def run_cleanup():
    print("=== MEMULAI PROSES PEMBERSIHAN DATA TRANSAKSI ORPHAN ===")
    start_time = time.time()

    with engine.connect() as conn:
        # 1. Audit sebelum pembersihan
        print("\n[1/5] Memeriksa kondisi awal database...")
        tot_p = conn.execute(text("SELECT COUNT(*) FROM products")).scalar()
        tot_td = conn.execute(text("SELECT COUNT(*) FROM transaction_details")).scalar()
        orphan_td_count = conn.execute(text("""
            SELECT COUNT(*) FROM transaction_details td
            LEFT JOIN products p ON td.product_id = p.id
            WHERE p.id IS NULL
        """)).scalar()
        tot_t = conn.execute(text("SELECT COUNT(*) FROM transactions")).scalar()

        print(f"  - Total Produk di Master: {tot_p:,}")
        print(f"  - Total Transaction Detail: {tot_td:,}")
        print(f"  - Transaction Detail Tanpa Produk (Orphan): {orphan_td_count:,}")
        print(f"  - Total Transaksi: {tot_t:,}")

        if orphan_td_count == 0:
            print("\n[OK] Tidak ada data detail transaksi orphan yang perlu dihapus!")
            return

        # 2. Hapus transaction_details orphan (secara bertahap/batching agar aman & cepat)
        print(f"\n[2/5] Menghapus {orphan_td_count:,} baris detail transaksi orphan...")
        deleted_td_total = 0
        batch_size = 25000

        # Gunakan temporary table atau langsung batch DELETE berdasarkan orphan product_id
        # Kumpulkan distinct product_id yang tidak ada di products
        orphan_pids = [r[0] for r in conn.execute(text("""
            SELECT DISTINCT td.product_id 
            FROM transaction_details td
            LEFT JOIN products p ON td.product_id = p.id
            WHERE p.id IS NULL
        """)).fetchall()]
        print(f"  - Ditemukan {len(orphan_pids):,} ID produk orphan di transaction_details.")

        # Buat temporary table untuk ID produk orphan agar join DELETE berjalan instan
        conn.execute(text("CREATE TEMPORARY TABLE IF NOT EXISTS tmp_orphan_pids (product_id INT PRIMARY KEY)"))
        conn.execute(text("TRUNCATE TABLE tmp_orphan_pids"))
        
        # Insert orphan_pids in chunks
        chunk_size = 5000
        for i in range(0, len(orphan_pids), chunk_size):
            chunk = orphan_pids[i:i+chunk_size]
            values_str = ",".join(f"({pid})" for pid in chunk)
            conn.execute(text(f"INSERT IGNORE INTO tmp_orphan_pids (product_id) VALUES {values_str}"))
        conn.commit()

        # Delete transaction_details yang product_id-nya ada di tmp_orphan_pids
        res = conn.execute(text("""
            DELETE td FROM transaction_details td
            JOIN tmp_orphan_pids o ON td.product_id = o.product_id
        """))
        conn.commit()
        deleted_td_total = res.rowcount
        print(f"  [OK] Selesai menghapus {deleted_td_total:,} baris transaction_details.")

        # 3. Tangani Sales Returns yang merujuk transaksi kosong (set transaction_id = NULL)
        print("\n[3/5] Memeriksa relasi Foreign Key (sales_returns)...")
        sr_updated = conn.execute(text("""
            UPDATE sales_returns sr
            SET sr.transaction_id = NULL
            WHERE sr.transaction_id IN (
                SELECT t.id FROM transactions t
                LEFT JOIN transaction_details td ON t.id = td.transaction_id
                WHERE td.id IS NULL
            )
        """))
        conn.commit()
        if sr_updated.rowcount > 0:
            print(f"  - Berhasil melepaskan referensi {sr_updated.rowcount:,} sales_returns dari transaksi kosong.")

        # 4. Hapus Transaksi yang sudah tidak memiliki detail item belanja sama sekali
        print("\n[4/5] Menghapus transaksi yang kosong (0 item produk)...")
        empty_trx_count = conn.execute(text("""
            SELECT COUNT(*) FROM transactions t
            LEFT JOIN transaction_details td ON t.id = td.transaction_id
            WHERE td.id IS NULL
        """)).scalar()
        print(f"  - Ditemukan {empty_trx_count:,} transaksi kosong yang akan dihapus.")

        res_t = conn.execute(text("""
            DELETE t FROM transactions t
            LEFT JOIN transaction_details td ON t.id = td.transaction_id
            WHERE td.id IS NULL
        """))
        conn.commit()
        deleted_t_total = res_t.rowcount
        print(f"  [OK] Selesai menghapus {deleted_t_total:,} transaksi kosong.")

        # 5. Rekalkulasi subtotal & grand_total pada transaksi campuran yang tersisa
        print("\n[5/5] Rekalkulasi subtotal & grand_total pada transaksi tersisa...")
        conn.execute(text("""
            UPDATE transactions t
            JOIN (
                SELECT transaction_id, SUM(subtotal) AS valid_subtotal
                FROM transaction_details
                GROUP BY transaction_id
            ) td_sum ON t.id = td_sum.transaction_id
            SET 
                t.subtotal = td_sum.valid_subtotal,
                t.grand_total = GREATEST(0, td_sum.valid_subtotal - COALESCE(t.discount_promo, 0) + COALESCE(t.tax, 0))
            WHERE t.subtotal != td_sum.valid_subtotal
        """))
        conn.commit()
        print("  [OK] Selesai rekalkulasi nilai transaksi campuran.")

        # 6. Verifikasi Akhir
        print("\n=== VERIFIKASI AKHIR ===")
        remaining_p = conn.execute(text("SELECT COUNT(*) FROM products")).scalar()
        remaining_t = conn.execute(text("SELECT COUNT(*) FROM transactions")).scalar()
        remaining_td = conn.execute(text("SELECT COUNT(*) FROM transaction_details")).scalar()
        final_orphan = conn.execute(text("""
            SELECT COUNT(*) FROM transaction_details td
            LEFT JOIN products p ON td.product_id = p.id
            WHERE p.id IS NULL
        """)).scalar()
        final_empty_t = conn.execute(text("""
            SELECT COUNT(*) FROM transactions t
            LEFT JOIN transaction_details td ON t.id = td.transaction_id
            WHERE td.id IS NULL
        """)).scalar()

        elapsed = time.time() - start_time
        print(f"  - Total Produk: {remaining_p:,}")
        print(f"  - Total Transaksi Tersisa: {remaining_t:,}")
        print(f"  - Total Detail Transaksi Tersisa: {remaining_td:,}")
        print(f"  - Detail Transaksi Orphan (Sisa): {final_orphan} (Target: 0)")
        print(f"  - Transaksi Kosong (Sisa): {final_empty_t} (Target: 0)")
        print(f"\n[SUKSES] Proses pembersihan selesai dalam {elapsed:.2f} detik.")

if __name__ == "__main__":
    run_cleanup()
