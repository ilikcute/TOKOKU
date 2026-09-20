"""
Cleanup Script: 
1. Menghapus transaksi dan detail transaksi di luar bulan Agustus 2026 (hanya menyisakan periode 01-08-2026 s.d. 31-08-2026).
2. Menghapus data detail transaksi yang tidak ada di tabel products (orphan details).
3. Menghapus transaksi kosong dan mere-kalkulasi nilai transaksi yang valid.
"""
import sys
import os
import time
import argparse
from sqlalchemy import text

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from app.database import engine

def run_cleanup(filter_month: str = "2026-08"):
    print("=== MEMULAI PROSES PEMBERSIHAN DATA TRANSAKSI ===")
    print(f"Target Periode: Hanya transaksi bulan {filter_month} (Agustus 2026) yang dipertahankan.")
    start_time = time.time()

    with engine.connect() as conn:
        # 1. Audit sebelum pembersihan
        print("\n[1/6] Memeriksa kondisi awal database...")
        tot_p = conn.execute(text("SELECT COUNT(*) FROM products")).scalar()
        tot_td = conn.execute(text("SELECT COUNT(*) FROM transaction_details")).scalar()
        tot_t = conn.execute(text("SELECT COUNT(*) FROM transactions")).scalar()

        start_range = f"{filter_month}-01 00:00:00"
        end_range = f"{filter_month}-31 23:59:59"

        aug_t_count = conn.execute(text(f"""
            SELECT COUNT(*) FROM transactions 
            WHERE created_at >= '{start_range}' AND created_at <= '{end_range}'
        """)).scalar()
        outside_t_count = tot_t - aug_t_count

        print(f"  - Total Produk di Master: {tot_p:,}")
        print(f"  - Total Transaksi Saat Ini: {tot_t:,}")
        print(f"    * Transaksi Bulan Agustus 2026 (Dipertahankan): {aug_t_count:,}")
        print(f"    * Transaksi di Luar Agustus 2026 (Akan Dihapus): {outside_t_count:,}")
        print(f"  - Total Detail Transaksi Saat Ini: {tot_td:,}")

        # 2. Hapus Transaksi & Detail di Luar Bulan Agustus 2026
        if outside_t_count > 0:
            print(f"\n[2/6] Menghapus {outside_t_count:,} transaksi di luar bulan {filter_month}...")
            
            # 2a. Lepaskan FK sales_returns dari transaksi di luar periode
            sr_res = conn.execute(text(f"""
                UPDATE sales_returns sr
                SET sr.transaction_id = NULL
                WHERE sr.transaction_id IN (
                    SELECT t.id FROM transactions t
                    WHERE t.created_at < '{start_range}' 
                       OR t.created_at > '{end_range}' 
                       OR t.created_at IS NULL
                )
            """))
            conn.commit()
            if sr_res.rowcount > 0:
                print(f"  - Melepaskan referensi {sr_res.rowcount:,} sales_returns...")

            # 2b. Hapus transaction_details milik transaksi di luar periode
            td_del_res = conn.execute(text(f"""
                DELETE td FROM transaction_details td
                JOIN transactions t ON td.transaction_id = t.id
                WHERE t.created_at < '{start_range}' 
                   OR t.created_at > '{end_range}' 
                   OR t.created_at IS NULL
            """))
            conn.commit()
            print(f"  - Terhapus {td_del_res.rowcount:,} baris transaction_details di luar periode...")

            # 2c. Hapus transactions di luar periode
            t_del_res = conn.execute(text(f"""
                DELETE FROM transactions
                WHERE created_at < '{start_range}' 
                   OR created_at > '{end_range}' 
                   OR created_at IS NULL
            """))
            conn.commit()
            print(f"  [OK] Selesai menghapus {t_del_res.rowcount:,} transaksi di luar bulan {filter_month}.")
        else:
            print(f"\n[2/6] Tidak ada transaksi di luar bulan {filter_month}.")

        # 3. Hapus transaction_details orphan (produk tidak ada di tabel products)
        print("\n[3/6] Memeriksa detail transaksi orphan terhadap tabel master products...")
        orphan_pids = [r[0] for r in conn.execute(text("""
            SELECT DISTINCT td.product_id 
            FROM transaction_details td
            LEFT JOIN products p ON td.product_id = p.id
            WHERE p.id IS NULL
        """)).fetchall()]

        if orphan_pids:
            print(f"  - Ditemukan {len(orphan_pids):,} ID produk orphan yang tersisa.")
            conn.execute(text("CREATE TEMPORARY TABLE IF NOT EXISTS tmp_orphan_pids (product_id INT PRIMARY KEY)"))
            conn.execute(text("TRUNCATE TABLE tmp_orphan_pids"))
            chunk_size = 5000
            for i in range(0, len(orphan_pids), chunk_size):
                chunk = orphan_pids[i:i+chunk_size]
                values_str = ",".join(f"({pid})" for pid in chunk)
                conn.execute(text(f"INSERT IGNORE INTO tmp_orphan_pids (product_id) VALUES {values_str}"))
            conn.commit()

            res = conn.execute(text("""
                DELETE td FROM transaction_details td
                JOIN tmp_orphan_pids o ON td.product_id = o.product_id
            """))
            conn.commit()
            print(f"  [OK] Berhasil menghapus {res.rowcount:,} detail orphan.")
        else:
            print("  [OK] Semua detail transaksi 100% valid terdaftar di master products.")

        # 4. Hapus Transaksi Kosong (0 item produk)
        print("\n[4/6] Memeriksa transaksi kosong (0 item produk tersisa)...")
        empty_trx_count = conn.execute(text("""
            SELECT COUNT(*) FROM transactions t
            LEFT JOIN transaction_details td ON t.id = td.transaction_id
            WHERE td.id IS NULL
        """)).scalar()

        if empty_trx_count > 0:
            print(f"  - Ditemukan {empty_trx_count:,} transaksi kosong. Menghapus...")
            # Unlink sales_returns
            conn.execute(text("""
                UPDATE sales_returns sr
                SET sr.transaction_id = NULL
                WHERE sr.transaction_id IN (
                    SELECT t.id FROM transactions t
                    LEFT JOIN transaction_details td ON t.id = td.transaction_id
                    WHERE td.id IS NULL
                )
            """))
            conn.commit()
            res_t = conn.execute(text("""
                DELETE t FROM transactions t
                LEFT JOIN transaction_details td ON t.id = td.transaction_id
                WHERE td.id IS NULL
            """))
            conn.commit()
            print(f"  [OK] Berhasil menghapus {res_t.rowcount:,} transaksi kosong.")
        else:
            print("  [OK] Tidak ada transaksi kosong.")

        # 5. Rekalkulasi subtotal & grand_total pada transaksi campuran yang tersisa
        print("\n[5/6] Rekalkulasi subtotal & grand_total pada transaksi tersisa...")
        rec_res = conn.execute(text("""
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
        print(f"  [OK] Selesai rekalkulasi. ({rec_res.rowcount:,} transaksi disinkronkan)")

        # 6. Verifikasi Akhir
        print("\n=== VERIFIKASI AKHIR ===")
        remaining_p = conn.execute(text("SELECT COUNT(*) FROM products")).scalar()
        remaining_t = conn.execute(text("SELECT COUNT(*) FROM transactions")).scalar()
        remaining_td = conn.execute(text("SELECT COUNT(*) FROM transaction_details")).scalar()
        date_bounds = conn.execute(text("SELECT MIN(created_at), MAX(created_at) FROM transactions")).fetchone()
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
        print(f"  - Total Master Produk            : {remaining_p:,}")
        print(f"  - Total Transaksi Tersisa        : {remaining_t:,} (Seluruhnya dari bulan {filter_month})")
        print(f"  - Total Detail Transaksi Tersisa : {remaining_td:,}")
        print(f"  - Rentang Tanggal Transaksi      : {date_bounds[0]} s/d {date_bounds[1]}")
        print(f"  - Sisa Detail Orphan             : {final_orphan} (Target: 0)")
        print(f"  - Sisa Transaksi Kosong          : {final_empty_t} (Target: 0)")
        print(f"\n[SUKSES] Seluruh data di luar bulan {filter_month} berhasil dibersihkan dalam {elapsed:.2f} detik.")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Pembersihan transaksi orphan dan filter bulan Agustus 2026")
    parser.add_argument("--month", default="2026-08", help="Periode bulan yang dipertahankan (format: YYYY-MM), default: 2026-08")
    args = parser.parse_args()
    run_cleanup(filter_month=args.month)
