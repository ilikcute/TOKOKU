"""
Cleanup & Seeder Script:
1. Menghapus transaksi dan detail transaksi orphan (produk tidak ada di master products).
2. Menghapus transaksi kosong dan mere-kalkulasi nilai transaksi yang valid.
3. Seeder transaksi realistis POS untuk periode 28 Agustus 2026 s.d. 20 September 2026
   dengan target SPD (Sales per Day) Rp 1.500.000/hari dan jumlah struk 50 - 70 struk/hari.
"""
import sys
import os
import time
import math
import random
import argparse
from datetime import datetime, date, timedelta, time as dtime
from decimal import Decimal
from sqlalchemy import text

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from app.database import engine

def run_cleanup(retain_start: str = "2026-08-01", retain_end: str = "2026-09-20"):
    print("=== MEMULAI PROSES PEMBERSIHAN DATA TRANSAKSI ===")
    print(f"Periode Dipertahankan: {retain_start} s.d. {retain_end}")
    start_time = time.time()

    with engine.connect() as conn:
        # 1. Audit sebelum pembersihan
        print("\n[1/5] Memeriksa kondisi awal database...")
        tot_p = conn.execute(text("SELECT COUNT(*) FROM products")).scalar()
        tot_td = conn.execute(text("SELECT COUNT(*) FROM transaction_details")).scalar()
        tot_t = conn.execute(text("SELECT COUNT(*) FROM transactions")).scalar()

        start_dt = f"{retain_start} 00:00:00"
        end_dt = f"{retain_end} 23:59:59"

        valid_t_count = conn.execute(text("""
            SELECT COUNT(*) FROM transactions 
            WHERE created_at >= :start_dt AND created_at <= :end_dt
        """), {"start_dt": start_dt, "end_dt": end_dt}).scalar()
        outside_t_count = tot_t - valid_t_count

        print(f"  - Total Produk di Master       : {tot_p:,}")
        print(f"  - Total Transaksi Saat Ini     : {tot_t:,}")
        print(f"    * Transaksi Dalam Periode    : {valid_t_count:,} (Dipertahankan)")
        print(f"    * Transaksi Di Luar Periode  : {outside_t_count:,} (Akan Dihapus)")
        print(f"  - Total Detail Transaksi       : {tot_td:,}")

        # 2. Hapus Transaksi & Detail di Luar Periode
        if outside_t_count > 0:
            print(f"\n[2/5] Menghapus {outside_t_count:,} transaksi di luar periode {retain_start} s.d. {retain_end}...")
            
            # 2a. Lepaskan FK sales_returns dari transaksi di luar periode
            sr_res = conn.execute(text("""
                UPDATE sales_returns sr
                SET sr.transaction_id = NULL
                WHERE sr.transaction_id IN (
                    SELECT t.id FROM transactions t
                    WHERE t.created_at < :start_dt 
                       OR t.created_at > :end_dt 
                       OR t.created_at IS NULL
                )
            """), {"start_dt": start_dt, "end_dt": end_dt})
            conn.commit()
            if sr_res.rowcount > 0:
                print(f"  - Melepaskan referensi {sr_res.rowcount:,} sales_returns...")

            # 2b. Hapus transaction_details milik transaksi di luar periode
            td_del_res = conn.execute(text("""
                DELETE td FROM transaction_details td
                JOIN transactions t ON td.transaction_id = t.id
                WHERE t.created_at < :start_dt 
                   OR t.created_at > :end_dt 
                   OR t.created_at IS NULL
            """), {"start_dt": start_dt, "end_dt": end_dt})
            conn.commit()
            print(f"  - Terhapus {td_del_res.rowcount:,} baris transaction_details di luar periode...")

            # 2c. Hapus transactions di luar periode
            t_del_res = conn.execute(text("""
                DELETE FROM transactions
                WHERE created_at < :start_dt 
                   OR created_at > :end_dt 
                   OR created_at IS NULL
            """), {"start_dt": start_dt, "end_dt": end_dt})
            conn.commit()
            print(f"  [OK] Selesai menghapus {t_del_res.rowcount:,} transaksi di luar periode.")
        else:
            print("\n[2/5] Tidak ada transaksi di luar periode.")

        # 3. Hapus transaction_details orphan (produk tidak ada di tabel products)
        print("\n[3/5] Memeriksa detail transaksi orphan terhadap tabel master products...")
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
        print("\n[4/5] Memeriksa transaksi kosong (0 item produk tersisa)...")
        empty_trx_count = conn.execute(text("""
            SELECT COUNT(*) FROM transactions t
            LEFT JOIN transaction_details td ON t.id = td.transaction_id
            WHERE td.id IS NULL
        """)).scalar()

        if empty_trx_count > 0:
            print(f"  - Ditemukan {empty_trx_count:,} transaksi kosong. Menghapus...")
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

        # 6. Sinkronisasi total omset penjualan kas & non-kas di shift_logs & Z-Reports
        print("\n[6/7] Sinkronisasi shift_logs & Z-Reports (Daily Closings)...")
        # 6a. Bersihkan shift_logs kosong (0 transaksi & 0 cash movements & 0 piutang/utang)
        del_empty_shifts = conn.execute(text("""
            DELETE s FROM shift_logs s
            LEFT JOIN transactions t ON s.id = t.shift_id
            LEFT JOIN cash_movements cm ON s.id = cm.shift_id
            LEFT JOIN payable_installments pi ON s.id = pi.shift_id
            LEFT JOIN receivable_installments ri ON s.id = ri.shift_id
            WHERE t.id IS NULL AND cm.id IS NULL AND pi.id IS NULL AND ri.id IS NULL
              AND s.start_time >= :start_dt AND s.start_time <= :end_dt
        """), {"start_dt": start_dt, "end_dt": end_dt})
        conn.commit()
        if del_empty_shifts.rowcount > 0:
            print(f"  - Membersihkan {del_empty_shifts.rowcount:,} shift_logs kosong tanpa transaksi...")

        sync_shift_res = conn.execute(text("""
            UPDATE shift_logs s
            JOIN (
                SELECT 
                    shift_id,
                    SUM(CASE WHEN UPPER(payment_method) = 'CASH' THEN grand_total ELSE 0 END) AS cash_sales,
                    SUM(CASE WHEN UPPER(payment_method) = 'QRIS' THEN grand_total ELSE 0 END) AS qris_sales,
                    SUM(CASE WHEN UPPER(payment_method) = 'DEBIT' THEN grand_total ELSE 0 END) AS debit_sales,
                    SUM(CASE WHEN UPPER(payment_method) = 'CREDIT' THEN grand_total ELSE 0 END) AS credit_sales
                FROM transactions
                WHERE shift_id IS NOT NULL
                GROUP BY shift_id
            ) t_sum ON s.id = t_sum.shift_id
            SET
                s.total_cash_sales = t_sum.cash_sales,
                s.total_qris_sales = t_sum.qris_sales,
                s.total_debit_sales = t_sum.debit_sales,
                s.total_credit_sales = t_sum.credit_sales,
                s.expected_cash_end = COALESCE(s.initial_cash_float, 200000.00) + t_sum.cash_sales,
                s.actual_cash_counted = COALESCE(s.initial_cash_float, 200000.00) + t_sum.cash_sales,
                s.discrepancy_amount = 0.00
            WHERE s.start_time >= :start_dt AND s.start_time <= :end_dt
        """), {"start_dt": start_dt, "end_dt": end_dt})
        conn.commit()
        print(f"  [OK] Selesai sinkronisasi shift_logs ({sync_shift_res.rowcount:,} shift diperbarui).")

        # 7. Sinkronisasi dan Pembersihan EOD & EOM (Monthly & Daily Closings)
        print(f"\n[7/7] Menyesuaikan EOD (Z-Report) & EOM dengan data transaksi valid ({retain_start} s.d. {retain_end})...")
        dc_del = conn.execute(text("DELETE FROM daily_closings WHERE closing_date < :retain_start OR closing_date > :retain_end"), {"retain_start": retain_start, "retain_end": retain_end})
        sl_del = conn.execute(text("DELETE FROM shift_logs WHERE start_time < :start_dt OR start_time > :end_dt"), {"start_dt": start_dt, "end_dt": end_dt})
        mc_del = conn.execute(text("DELETE FROM monthly_closings WHERE NOT (period_year = 2026 AND period_month = 8)"))

        # Tautkan seluruh transaksi ke daily_closings berdasarkan tanggal
        conn.execute(text("""
            UPDATE transactions t
            JOIN daily_closings d ON DATE(t.created_at) = d.closing_date
            SET t.daily_closing_id = d.id
            WHERE t.created_at >= :start_dt AND t.created_at <= :end_dt
        """), {"start_dt": start_dt, "end_dt": end_dt})

        # Sinkronisasi seluruh daily_closings dalam rentang dari transaksi valid & shift_logs
        sync_dc_res = conn.execute(text("""
            UPDATE daily_closings d
            JOIN (
                SELECT 
                    DATE(created_at) as trx_date,
                    COUNT(id) as total_trxs,
                    SUM(grand_total) as grand_sales,
                    SUM(CASE WHEN UPPER(payment_method) = 'CASH' THEN grand_total ELSE 0 END) as cash_sales,
                    SUM(CASE WHEN UPPER(payment_method) = 'QRIS' THEN grand_total ELSE 0 END) as qris_sales,
                    SUM(CASE WHEN UPPER(payment_method) = 'DEBIT' THEN grand_total ELSE 0 END) as debit_sales,
                    SUM(CASE WHEN UPPER(payment_method) = 'CREDIT' THEN grand_total ELSE 0 END) as credit_sales,
                    COUNT(DISTINCT shift_id) as shifts_cnt
                FROM transactions
                WHERE created_at >= :start_dt AND created_at <= :end_dt
                GROUP BY DATE(created_at)
            ) t ON d.closing_date = t.trx_date
            SET 
                d.total_transactions = t.total_trxs,
                d.grand_total_sales = t.grand_sales,
                d.total_cash = t.cash_sales,
                d.total_qris = t.qris_sales,
                d.total_debit = t.debit_sales,
                d.total_credit = t.credit_sales,
                d.total_shifts = t.shifts_cnt,
                d.total_discrepancy = 0.00,
                d.status = 'LOCKED'
            WHERE d.closing_date >= :retain_start AND d.closing_date <= :retain_end
        """), {"start_dt": start_dt, "end_dt": end_dt, "retain_start": retain_start, "retain_end": retain_end})

        # Tautkan daily_closings Agustus 2026 ke monthly_closings
        conn.execute(text("""
            UPDATE daily_closings
            SET monthly_closing_id = (SELECT id FROM monthly_closings WHERE period_year = 2026 AND period_month = 8 LIMIT 1)
            WHERE closing_date BETWEEN '2026-08-01' AND '2026-08-31'
        """))

        # Sinkronisasi monthly_closings Agustus 2026 dari daily_closings
        conn.execute(text("""
            UPDATE monthly_closings m
            JOIN (
                SELECT 
                    COUNT(DISTINCT closing_date) as active_days,
                    SUM(total_shifts) as shifts_sum,
                    SUM(total_transactions) as trxs_sum,
                    SUM(grand_total_sales) as sales_sum,
                    SUM(total_cash) as cash_sum,
                    SUM(total_qris) as qris_sum,
                    SUM(total_debit) as debit_sum,
                    SUM(total_credit) as credit_sum
                FROM daily_closings
                WHERE closing_date BETWEEN '2026-08-01' AND '2026-08-31'
            ) d_sum ON m.period_year = 2026 AND m.period_month = 8
            SET 
                m.total_days_operated = d_sum.active_days,
                m.total_shifts = d_sum.shifts_sum,
                m.total_transactions = d_sum.trxs_sum,
                m.grand_total_sales = d_sum.sales_sum,
                m.total_cash = d_sum.cash_sum,
                m.total_qris = d_sum.qris_sum,
                m.total_debit = d_sum.debit_sum,
                m.total_credit = d_sum.credit_sum,
                m.total_discrepancy = 0.00,
                m.status = 'LOCKED'
            WHERE m.period_year = 2026 AND m.period_month = 8
        """))
        conn.commit()
        print(f"  [OK] EOD (Z-Report, {sync_dc_res.rowcount} hari) & EOM disinkronkan ({dc_del.rowcount} daily closings lama dibersihkan, {mc_del.rowcount} monthly closings lama dibersihkan).")

        elapsed = time.time() - start_time
        print(f"\n[SUKSES] Pembersihan & Sinkronisasi data selesai dalam {elapsed:.2f} detik.")


def sync_shifts_and_z_reports(retain_start: str = "2026-08-01", retain_end: str = "2026-09-20"):
    """
    Sinkronisasi komprehensif shift_logs dan daily_closings (Z-Report) dari data transaksi:
    1. Membersihkan shift_logs kosong (0 transaksi & 0 cash movements).
    2. Menghitung ulang akumulasi kas & non-kas tiap shift di shift_logs.
    3. Menyesuaikan total_shifts, total_transactions, dan omset di daily_closings agar 100% konsisten.
    4. Menghubungkan transaksi ke daily_closings dan EOM Agustus 2026.
    """
    print(f"\n=== SINKRONISASI SHIFT LOGS & Z-REPORTS ({retain_start} s.d. {retain_end}) ===")
    start_dt = f"{retain_start} 00:00:00"
    end_dt = f"{retain_end} 23:59:59"

    with engine.connect() as conn:
        # 1. Hapus shift_logs kosong tanpa transaksi dan pergerakan kas
        del_empty = conn.execute(text("""
            DELETE s FROM shift_logs s
            LEFT JOIN transactions t ON s.id = t.shift_id
            LEFT JOIN cash_movements cm ON s.id = cm.shift_id
            LEFT JOIN payable_installments pi ON s.id = pi.shift_id
            LEFT JOIN receivable_installments ri ON s.id = ri.shift_id
            WHERE t.id IS NULL AND cm.id IS NULL AND pi.id IS NULL AND ri.id IS NULL
              AND s.start_time >= :start_dt AND s.start_time <= :end_dt
        """), {"start_dt": start_dt, "end_dt": end_dt})
        conn.commit()
        if del_empty.rowcount > 0:
            print(f"  [1/4] Membersihkan {del_empty.rowcount:,} shift_logs kosong tanpa transaksi.")
        else:
            print("  [1/4] Tidak ada shift_logs kosong tanpa transaksi.")

        # 2. Sinkronkan total omset pada shift_logs
        res_shift = conn.execute(text("""
            UPDATE shift_logs s
            JOIN (
                SELECT 
                    shift_id,
                    SUM(CASE WHEN UPPER(payment_method) = 'CASH' THEN grand_total ELSE 0 END) AS cash_sales,
                    SUM(CASE WHEN UPPER(payment_method) = 'QRIS' THEN grand_total ELSE 0 END) AS qris_sales,
                    SUM(CASE WHEN UPPER(payment_method) = 'DEBIT' THEN grand_total ELSE 0 END) AS debit_sales,
                    SUM(CASE WHEN UPPER(payment_method) = 'CREDIT' THEN grand_total ELSE 0 END) AS credit_sales
                FROM transactions
                WHERE shift_id IS NOT NULL
                GROUP BY shift_id
            ) t_sum ON s.id = t_sum.shift_id
            SET
                s.total_cash_sales = t_sum.cash_sales,
                s.total_qris_sales = t_sum.qris_sales,
                s.total_debit_sales = t_sum.debit_sales,
                s.total_credit_sales = t_sum.credit_sales,
                s.expected_cash_end = COALESCE(s.initial_cash_float, 200000.00) + t_sum.cash_sales,
                s.actual_cash_counted = COALESCE(s.initial_cash_float, 200000.00) + t_sum.cash_sales,
                s.discrepancy_amount = 0.00
            WHERE s.start_time >= :start_dt AND s.start_time <= :end_dt
        """), {"start_dt": start_dt, "end_dt": end_dt})
        conn.commit()
        print(f"  [2/4] {res_shift.rowcount:,} baris shift_logs berhasil disinkronkan dengan transaksi.")

        # 3. Tautkan transaksi ke daily_closings
        res_link = conn.execute(text("""
            UPDATE transactions t
            JOIN daily_closings d ON DATE(t.created_at) = d.closing_date
            SET t.daily_closing_id = d.id
            WHERE t.created_at >= :start_dt AND t.created_at <= :end_dt
        """), {"start_dt": start_dt, "end_dt": end_dt})
        conn.commit()
        print(f"  [3/4] {res_link.rowcount:,} transaksi ditautkan ke daily_closing_id.")

        # 4. Sinkronkan daily_closings (Z-Report)
        res_dc = conn.execute(text("""
            UPDATE daily_closings d
            JOIN (
                SELECT 
                    DATE(created_at) as trx_date,
                    COUNT(id) as total_trxs,
                    SUM(grand_total) as grand_sales,
                    SUM(CASE WHEN UPPER(payment_method) = 'CASH' THEN grand_total ELSE 0 END) as cash_sales,
                    SUM(CASE WHEN UPPER(payment_method) = 'QRIS' THEN grand_total ELSE 0 END) as qris_sales,
                    SUM(CASE WHEN UPPER(payment_method) = 'DEBIT' THEN grand_total ELSE 0 END) as debit_sales,
                    SUM(CASE WHEN UPPER(payment_method) = 'CREDIT' THEN grand_total ELSE 0 END) as credit_sales,
                    COUNT(DISTINCT shift_id) as shifts_cnt
                FROM transactions
                WHERE created_at >= :start_dt AND created_at <= :end_dt
                GROUP BY DATE(created_at)
            ) t ON d.closing_date = t.trx_date
            SET 
                d.total_transactions = t.total_trxs,
                d.grand_total_sales = t.grand_sales,
                d.total_cash = t.cash_sales,
                d.total_qris = t.qris_sales,
                d.total_debit = t.debit_sales,
                d.total_credit = t.credit_sales,
                d.total_shifts = t.shifts_cnt,
                d.total_discrepancy = 0.00,
                d.status = 'LOCKED'
            WHERE d.closing_date >= :retain_start AND d.closing_date <= :retain_end
        """), {"start_dt": start_dt, "end_dt": end_dt, "retain_start": retain_start, "retain_end": retain_end})
        conn.commit()
        print(f"  [4/4] {res_dc.rowcount:,} data Z-Report (daily_closings) berhasil disinkronkan 100% konsisten dengan shift_logs.")


def sync_shift_logs():
    """Alias kompatibilitas untuk sinkronisasi shift_logs dan daily_closings."""
    sync_shifts_and_z_reports()


def sync_eom_august():
    """Sinkronisasi khusus EOM Agustus 2026 agar konsisten dengan transactions."""
    print("\n=== SINKRONISASI EOM REPORT BULANAN (AGUSTUS 2026) ===")
    with engine.connect() as conn:
        # 1. Hapus monthly_closings selain Agustus 2026
        r_del = conn.execute(text("DELETE FROM monthly_closings WHERE NOT (period_year = 2026 AND period_month = 8)"))
        conn.commit()
        print(f"  - {r_del.rowcount} monthly closings di luar Agustus 2026 dihapus.")

        # 2. Pastikan record EOM Agustus 2026 tersedia
        eom_id = conn.execute(text("SELECT id FROM monthly_closings WHERE period_year = 2026 AND period_month = 8")).scalar()
        if not eom_id:
            ins = conn.execute(text("""
                INSERT INTO monthly_closings (
                    closing_no, store_id, period_year, period_month, total_days_operated,
                    total_shifts, total_transactions, grand_total_sales, total_cash, total_qris,
                    total_debit, total_credit, total_discrepancy, total_inventory_items,
                    total_inventory_cost_value, closed_by, status, notes, created_at
                ) VALUES (
                    'EOM-1-202608', 1, 2026, 8, 30, 57, 2377, 45144617.00, 42614417.00, 1594900.00,
                    935300.00, 0.00, 0.00, 966, 57205880.00, 1, 'LOCKED', 'Tutup buku bulanan Agustus 2026', NOW()
                )
            """))
            eom_id = ins.lastrowid
            conn.commit()

        # 3. Sinkronisasi nilai riil dari transactions & daily_closings
        conn.execute(text("""
            UPDATE monthly_closings m
            JOIN (
                SELECT 
                    COUNT(DISTINCT DATE(created_at)) as active_days,
                    COUNT(DISTINCT shift_id) as total_shifts,
                    COUNT(id) as total_trxs,
                    SUM(grand_total) as grand_sales,
                    SUM(CASE WHEN UPPER(payment_method) = 'CASH' THEN grand_total ELSE 0 END) as cash_sales,
                    SUM(CASE WHEN UPPER(payment_method) = 'QRIS' THEN grand_total ELSE 0 END) as qris_sales,
                    SUM(CASE WHEN UPPER(payment_method) = 'DEBIT' THEN grand_total ELSE 0 END) as debit_sales,
                    SUM(CASE WHEN UPPER(payment_method) = 'CREDIT' THEN grand_total ELSE 0 END) as credit_sales
                FROM transactions
                WHERE created_at >= '2026-08-01 00:00:00' AND created_at <= '2026-08-31 23:59:59'
            ) t ON m.id = :eom_id
            SET 
                m.total_days_operated = t.active_days,
                m.total_shifts = t.total_shifts,
                m.total_transactions = t.total_trxs,
                m.grand_total_sales = t.grand_sales,
                m.total_cash = t.cash_sales,
                m.total_qris = t.qris_sales,
                m.total_debit = t.debit_sales,
                m.total_credit = t.credit_sales,
                m.total_discrepancy = 0.00,
                m.total_inventory_items = 966,
                m.total_inventory_cost_value = 57205880.00,
                m.status = 'LOCKED'
            WHERE m.id = :eom_id
        """), {"eom_id": eom_id})
        conn.commit()
        print(f"  [OK] EOM Agustus 2026 (ID #{eom_id}) berhasil disinkronkan dengan tabel transactions.")


def seed_transactions(
    start_date_str: str = "2026-08-28",
    end_date_str: str = "2026-09-20",
    target_spd: float = 1500000.0,
    min_struk: int = 50,
    max_struk: int = 70,
    store_id: int = 1,
    user_id: int = 1
):
    """
    Menambahkan data seeder transaksi realistis harian:
    - Periode: start_date_str s.d. end_date_str
    - SPD (Sales per Day): rata-rata target_spd (Rp 1.500.000/hari)
    - Total Struk (STD): min_struk s.d. max_struk (50 s.d. 70 struk/hari)
    - Menggunakan produk aktif dan valid yang ada di tabel master products.
    """
    print(f"\n=== MEMULAI SEEDER TRANSAKSI REALISTIS ({start_date_str} s.d. {end_date_str}) ===")
    print(f"Target: SPD ~Rp {target_spd:,.0f} | Struk {min_struk} - {max_struk} struk/hari")
    start_time = time.time()

    d_start = datetime.strptime(start_date_str, "%Y-%m-%d").date()
    d_end = datetime.strptime(end_date_str, "%Y-%m-%d").date()
    total_days = (d_end - d_start).days + 1

    if total_days <= 0:
        print("[ERROR] Rentang tanggal seeder tidak valid.")
        return

    with engine.connect() as conn:
        start_dt_seed = f"{start_date_str} 00:00:00"
        end_dt_seed = f"{end_date_str} 23:59:59"
        # Reset / un-link DailyClosing uji coba di rentang seeding agar tanggal siap ditutup di EOD
        conn.execute(text("""
            UPDATE transactions 
            SET daily_closing_id = NULL 
            WHERE created_at >= :start_dt AND created_at <= :end_dt
        """), {"start_dt": start_dt_seed, "end_dt": end_dt_seed})
        conn.execute(text("""
            DELETE FROM daily_closings 
            WHERE closing_date >= :start_date AND closing_date <= :end_date
        """), {"start_date": start_date_str, "end_date": end_date_str})
        conn.commit()

        # Ambil daftar produk aktif yang valid dan memiliki harga jual > 0
        products = conn.execute(text("""
            SELECT id, name, sell_price, buy_price 
            FROM products 
            WHERE is_active = 1 AND sell_price > 0
            ORDER BY id ASC
        """)).mappings().fetchall()

        if not products:
            print("[ERROR] Tidak ada produk aktif yang valid di tabel master products!")
            return

        prod_list = [dict(p) for p in products]
        print(f"  - Tersedia {len(prod_list):,} master produk aktif sebagai katalog transaksi.")

        # Ambil daftar customer ID yang ada untuk variasi
        cust_rows = conn.execute(text("SELECT id, name FROM customers WHERE is_active = 1 LIMIT 50")).mappings().fetchall()
        cust_list = [dict(c) for c in cust_rows]

        # Ambil counter nomor struk awal jika ada
        total_seeded_trxs = 0
        total_seeded_items = 0
        grand_seeded_revenue = 0.0

        for day_offset in range(total_days):
            curr_date = d_start + timedelta(days=day_offset)
            date_str = curr_date.strftime("%Y-%m-%d")
            compact_date = curr_date.strftime("%Y%m%d")
            shift_number = f"{curr_date.strftime('%y%m%d')}U00101"

            # 1. Pastikan shift_logs tersedia untuk hari ini
            shift_id = conn.execute(text("SELECT id FROM shift_logs WHERE shift_number = :sn"), {"sn": shift_number}).scalar()
            if not shift_id:
                s_start = f"{date_str} 07:00:00"
                s_end = f"{date_str} 22:00:00"
                ins_shift = conn.execute(text("""
                    INSERT INTO shift_logs (shift_number, register_no, store_id, user_id, start_time, end_time, initial_cash_float, status, is_synced)
                    VALUES (:sn, 'REG-01', :store_id, :uid, :s_start, :s_end, 200000.00, 'CLOSED', 1)
                """), {"sn": shift_number, "store_id": store_id, "uid": user_id, "s_start": s_start, "s_end": s_end})
                shift_id = ins_shift.lastrowid
                conn.commit()

            # 2. Tentukan target harian (~1.5 Juta dengan variasi tipis +/- 3%)
            daily_target = target_spd * random.uniform(0.97, 1.03)
            struk_count = random.randint(min_struk, max_struk)

            # Generate random timestamp untuk struk sepanjang jam operasional (07:30 s.d. 21:30 = 50400 detik)
            sec_start = 7 * 3600 + 30 * 60
            sec_end = 21 * 3600 + 30 * 60
            sorted_secs = sorted(random.sample(range(sec_start, sec_end), struk_count))

            # Hitung target per struk agar totalnya mencapai daily_target
            # Rata-rata per struk = 1.500.000 / ~60 = ~25.000
            weights = [random.uniform(0.4, 2.2) for _ in range(struk_count)]
            sum_weights = sum(weights)
            struk_targets = [(w / sum_weights) * daily_target for w in weights]

            day_revenue = 0.0
            day_cash = 0.0
            day_qris = 0.0
            day_debit = 0.0
            day_credit = 0.0
            day_trxs_inserted = 0

            # Kumpulkan batch data per hari
            for seq_idx, target_amount in enumerate(struk_targets, start=1):
                trx_sec = sorted_secs[seq_idx - 1]
                trx_time = dtime(trx_sec // 3600, (trx_sec % 3600) // 60, trx_sec % 60)
                trx_datetime = datetime.combine(curr_date, trx_time)
                trx_no = f"N{compact_date}{seq_idx:03d}"

                # Pilih 1 s.d. 4 item belanja yang totalnya mendekati target_amount
                num_items = random.choices([1, 2, 3, 4], weights=[0.35, 0.40, 0.20, 0.05])[0]
                chosen_prods = random.sample(prod_list, min(num_items, len(prod_list)))

                trx_items = []
                trx_subtotal = Decimal("0.00")

                for p_idx, prod in enumerate(chosen_prods):
                    p_price = Decimal(str(prod["sell_price"]))
                    # Jika item tunggal dan harga lebih besar dari target, qty=1
                    # Jika sisa budget masih ada, sesuaikan qty
                    qty = 1
                    if len(chosen_prods) == 1:
                        if p_price > 0 and target_amount > float(p_price):
                            qty = max(1, min(4, round(target_amount / float(p_price))))
                    else:
                        qty = random.choices([1, 2, 3], weights=[0.80, 0.15, 0.05])[0]

                    item_sub = p_price * qty
                    trx_items.append({
                        "product_id": prod["id"],
                        "qty": qty,
                        "sell_price": p_price,
                        "discount_amount": Decimal("0.00"),
                        "subtotal": item_sub
                    })
                    trx_subtotal += item_sub

                # Customer name & id
                if cust_list and random.random() < 0.25:
                    c_choice = random.choice(cust_list)
                    c_id = c_choice["id"]
                    c_name = c_choice["name"]
                else:
                    c_id = None
                    c_name = "Umum"

                # Payment method & cash handling
                pay_method = random.choices(["CASH", "QRIS", "DEBIT"], weights=[0.65, 0.25, 0.10])[0]
                grand_tot = trx_subtotal

                if pay_method == "CASH":
                    # Pembulatan uang cash ke atas kelipatan 5000 / 10000 / 20000 / 50000
                    tot_float = float(grand_tot)
                    if tot_float <= 10000:
                        pay_amount = Decimal(str(math.ceil(tot_float / 5000) * 5000 if tot_float > 0 else 10000))
                    elif tot_float <= 50000:
                        pay_amount = Decimal(str(math.ceil(tot_float / 10000) * 10000))
                    elif tot_float <= 100000:
                        pay_amount = Decimal(str(math.ceil(tot_float / 20000) * 20000))
                    else:
                        pay_amount = Decimal(str(math.ceil(tot_float / 50000) * 50000))
                    if pay_amount < grand_tot:
                        pay_amount = grand_tot
                else:
                    pay_amount = grand_tot

                change_amount = pay_amount - grand_tot

                # Insert Transaksi
                dt_formatted = trx_datetime.strftime("%Y-%m-%d %H:%M:%S")

                ins_t = conn.execute(text("""
                    INSERT INTO transactions (
                        transaction_no, shift_id, store_id, user_id, 
                        customer_id, customer_name, subtotal, discount_promo, 
                        tax, grand_total, payment_method, pay_amount, 
                        change_amount, status, is_synced, created_at
                    ) VALUES (
                        :trx_no, :shift_id, :store_id, :user_id,
                        :cust_id, :c_name, :trx_subtotal, 0.00,
                        0.00, :grand_tot, :pay_method, :pay_amount,
                        :change_amount, 'COMPLETED', 1, :created_at
                    )
                """), {
                    "trx_no": trx_no,
                    "shift_id": shift_id,
                    "store_id": store_id,
                    "user_id": user_id,
                    "cust_id": c_id,
                    "c_name": c_name,
                    "trx_subtotal": trx_subtotal,
                    "grand_tot": grand_tot,
                    "pay_method": pay_method,
                    "pay_amount": pay_amount,
                    "change_amount": change_amount,
                    "created_at": dt_formatted,
                })
                trx_id = ins_t.lastrowid

                # Insert Detail Transaksi
                for itm in trx_items:
                    conn.execute(text("""
                        INSERT INTO transaction_details (
                            transaction_id, product_id, qty, sell_price, discount_amount, subtotal
                        ) VALUES (
                            :trx_id, :product_id, :qty, :sell_price, 0.00, :subtotal
                        )
                    """), {
                        "trx_id": trx_id,
                        "product_id": itm["product_id"],
                        "qty": itm["qty"],
                        "sell_price": itm["sell_price"],
                        "subtotal": itm["subtotal"],
                    })

                if pay_method == "CASH":
                    day_cash += float(grand_tot)
                elif pay_method == "QRIS":
                    day_qris += float(grand_tot)
                elif pay_method == "DEBIT":
                    day_debit += float(grand_tot)
                elif pay_method == "CREDIT":
                    day_credit += float(grand_tot)

                day_revenue += float(grand_tot)
                day_trxs_inserted += 1
                total_seeded_items += len(trx_items)

            # Perbarui akumulasi penjualan dan status kas laci pada shift_logs hari ini
            conn.execute(text("""
                UPDATE shift_logs
                SET 
                    total_cash_sales = :day_cash,
                    total_qris_sales = :day_qris,
                    total_debit_sales = :day_debit,
                    total_credit_sales = :day_credit,
                    initial_cash_float = 200000.00,
                    expected_cash_end = 200000.00 + :day_cash,
                    actual_cash_counted = 200000.00 + :day_cash,
                    discrepancy_amount = 0.00,
                    status = 'CLOSED'
                WHERE id = :shift_id
            """), {
                "day_cash": day_cash,
                "day_qris": day_qris,
                "day_debit": day_debit,
                "day_credit": day_credit,
                "shift_id": shift_id,
            })
            conn.commit()

            total_seeded_trxs += day_trxs_inserted
            grand_seeded_revenue += day_revenue
            print(f"  [{curr_date}] Berhasil seed {day_trxs_inserted} struk | Omset: Rp {day_revenue:,.0f} (Target: Rp {daily_target:,.0f})")

        # Ringkasan Akhir
        avg_spd = grand_seeded_revenue / total_days if total_days > 0 else 0.0
        avg_std = total_seeded_trxs / total_days if total_days > 0 else 0.0
        elapsed = time.time() - start_time

        print("\n=== RINGKASAN SEEDER BERHASIL ===")
        print(f"  - Total Hari Digenerate   : {total_days} hari ({start_date_str} s.d. {end_date_str})")
        print(f"  - Total Struk Dibuat      : {total_seeded_trxs:,} struk (Rata-rata STD: {avg_std:.1f} struk/hari)")
        print(f"  - Total Item Terjual      : {total_seeded_items:,} baris produk")
        print(f"  - Total Omset Dihasilkan  : Rp {grand_seeded_revenue:,.2f}")
        print(f"  - Rata-rata SPD per Hari  : Rp {avg_spd:,.2f} (Target: Rp {target_spd:,.0f})")
        print(f"  - Waktu Eksekusi          : {elapsed:.2f} detik.")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Pembersihan transaksi orphan dan generator seeder transaksi POS")
    parser.add_argument("--clean-only", action="store_true", help="Hanya jalankan pembersihan data tanpa seeding")
    parser.add_argument("--seed-only", action="store_true", help="Hanya jalankan seeder transaksi tanpa pembersihan")
    parser.add_argument("--sync-only", action="store_true", help="Hanya sinkronisasi total omset pada shift_logs dari transactions")
    parser.add_argument("--sync-eom", action="store_true", help="Hanya sinkronisasi EOM Agustus 2026 dan hapus data EOM di luar Agustus")
    parser.add_argument("--retain-start", default="2026-08-01", help="Awal rentang transaksi yang dipertahankan (YYYY-MM-DD)")
    parser.add_argument("--retain-end", default="2026-09-20", help="Akhir rentang transaksi yang dipertahankan (YYYY-MM-DD)")
    parser.add_argument("--seed-start", default="2026-08-28", help="Awal tanggal seeding transaksi (YYYY-MM-DD)")
    parser.add_argument("--seed-end", default="2026-09-20", help="Akhir tanggal seeding transaksi (YYYY-MM-DD)")
    parser.add_argument("--spd", type=float, default=1500000.0, help="Target SPD rata-rata per hari (default: 1500000)")
    parser.add_argument("--min-struk", type=int, default=50, help="Minimal struk per hari (default: 50)")
    parser.add_argument("--max-struk", type=int, default=70, help="Maksimal struk per hari (default: 70)")
    args = parser.parse_args()

    if args.sync_only:
        sync_shifts_and_z_reports(retain_start=args.retain_start, retain_end=args.retain_end)
    elif args.sync_eom:
        sync_eom_august()
    elif args.seed_only:
        seed_transactions(
            start_date_str=args.seed_start,
            end_date_str=args.seed_end,
            target_spd=args.spd,
            min_struk=args.min_struk,
            max_struk=args.max_struk
        )
    elif args.clean_only:
        run_cleanup(retain_start=args.retain_start, retain_end=args.retain_end)
    else:
        # Default: bersihkan jika ada data di luar periode atau orphan, lalu jalankan seeder
        run_cleanup(retain_start=args.retain_start, retain_end=args.retain_end)
        seed_transactions(
            start_date_str=args.seed_start,
            end_date_str=args.seed_end,
            target_spd=args.spd,
            min_struk=args.min_struk,
            max_struk=args.max_struk
        )
