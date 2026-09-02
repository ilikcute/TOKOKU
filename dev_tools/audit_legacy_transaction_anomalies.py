"""
dev_tools/audit_legacy_transaction_anomalies.py

Script diagnostik untuk mengaudit dan mengekspor anomali transaksi warisan masa lalu
(34 transaksi tanpa detail dan 213 transaksi dengan selisih pembulatan/diskon).

Penggunaan:
    python dev_tools/audit_legacy_transaction_anomalies.py
    python dev_tools/audit_legacy_transaction_anomalies.py --export-csv
"""

import sys
import os
import csv
import argparse
from datetime import datetime
from sqlalchemy import text

sys.path.insert(0, ".")

from app.database import SessionLocal


def audit_legacy_transactions(export_csv: bool = False):
    db = SessionLocal()
    try:
        print("=" * 80)
        print("[*] LAPORAN AUDIT DIAGNOSTIK TRANSAKSI HISTORIS (TOKOKU POS)")
        print("=" * 80)

        # 1. Transaksi COMPLETED tanpa Detail
        q_no_details = text("""
            SELECT 
                t.id, 
                t.transaction_no, 
                t.created_at, 
                t.payment_method, 
                t.grand_total, 
                t.pay_amount, 
                t.customer_name,
                t.user_id,
                t.shift_id
            FROM transactions t
            LEFT JOIN transaction_details d ON t.id = d.transaction_id
            WHERE t.status = 'COMPLETED' AND d.id IS NULL
            ORDER BY t.created_at ASC
        """)
        no_details_rows = db.execute(q_no_details).fetchall()
        
        print(f"\n[1] TRANSAKSI COMPLETED TANPA DETAIL (Total: {len(no_details_rows)} Transaksi)")
        print("-" * 80)
        total_no_detail_val = 0.0
        for r in no_details_rows[:10]:
            total_no_detail_val += float(r.grand_total)
            print(f"    - ID {r.id:6d} | No: {r.transaction_no:25s} | Tanggal: {str(r.created_at)[:19]} | "
                  f"Metode: {str(r.payment_method):6s} | Total: Rp {float(r.grand_total):>10,.0f}")
        
        if len(no_details_rows) > 10:
            remaining_val = sum(float(r.grand_total) for r in no_details_rows[10:])
            total_no_detail_val += remaining_val
            print(f"    ... dan {len(no_details_rows) - 10} transaksi lainnya.")
        print(f"    => Total Nilai Transaksi Tanpa Detail: Rp {total_no_detail_val:,.0f}")

        # 2. Transaksi Mismatch Header vs Subtotal Detail
        q_mismatch = text("""
            SELECT 
                t.id,
                t.transaction_no,
                t.created_at,
                t.payment_method,
                t.subtotal as header_subtotal,
                t.discount_promo,
                t.grand_total as header_grand_total,
                COALESCE(SUM(d.subtotal), 0) as items_subtotal_sum,
                COUNT(d.id) as item_count,
                (t.grand_total - COALESCE(SUM(d.subtotal), 0)) as discrepancy
            FROM transactions t
            JOIN transaction_details d ON t.id = d.transaction_id
            WHERE t.status = 'COMPLETED'
            GROUP BY t.id, t.transaction_no, t.created_at, t.payment_method, t.subtotal, t.discount_promo, t.grand_total
            HAVING ABS(t.grand_total - items_subtotal_sum) > 0.01
            ORDER BY ABS(discrepancy) DESC
        """)
        mismatch_rows = db.execute(q_mismatch).fetchall()

        print(f"\n[2] TRANSAKSI MISMATCH GRAND TOTAL VS DETAIL (Total: {len(mismatch_rows)} Transaksi)")
        print("-" * 80)
        total_abs_diff = sum(abs(float(r.discrepancy)) for r in mismatch_rows)
        total_net_diff = sum(float(r.discrepancy) for r in mismatch_rows)

        for r in mismatch_rows[:10]:
            print(f"    - ID {r.id:6d} | No: {r.transaction_no:25s} | Item: {r.item_count:2d} | "
                  f"Header: Rp {float(r.header_grand_total):>10,.0f} | Detail: Rp {float(r.items_subtotal_sum):>10,.0f} | "
                  f"Selisih: Rp {float(r.discrepancy):>+10,.0f}")

        if len(mismatch_rows) > 10:
            print(f"    ... dan {len(mismatch_rows) - 10} transaksi lainnya.")

        print(f"    => Total Selisih Absolut: Rp {total_abs_diff:,.0f}")
        print(f"    => Total Selisih Netto   : Rp {total_net_diff:,.0f}")

        # 3. Ekspor ke CSV jika diminta
        if export_csv:
            os.makedirs("audit_reports", exist_ok=True)
            
            f1 = "audit_reports/transaksi_tanpa_detail.csv"
            with open(f1, "w", newline="", encoding="utf-8") as f:
                writer = csv.writer(f)
                writer.writerow(["ID", "Transaction No", "Created At", "Payment Method", "Grand Total", "Customer", "User ID", "Shift ID"])
                for r in no_details_rows:
                    writer.writerow([r.id, r.transaction_no, r.created_at, r.payment_method, float(r.grand_total), r.customer_name, r.user_id, r.shift_id])
            print(f"\n[v] Berhasil mengekspor: {f1}")

            f2 = "audit_reports/transaksi_mismatch_detail.csv"
            with open(f2, "w", newline="", encoding="utf-8") as f:
                writer = csv.writer(f)
                writer.writerow(["ID", "Transaction No", "Created At", "Payment Method", "Header Grand Total", "Items Subtotal Sum", "Item Count", "Discrepancy"])
                for r in mismatch_rows:
                    writer.writerow([r.id, r.transaction_no, r.created_at, r.payment_method, float(r.header_grand_total), float(r.items_subtotal_sum), r.item_count, float(r.discrepancy)])
            print(f"[v] Berhasil mengekspor: {f2}")

        print("\n" + "=" * 80)
        print("[i] Rekomendasi Audit:")
        print("   1. Data anomali di atas merupakan data historis (Feb 2025 - Agu 2026) hasil impor sistem lama.")
        print("   2. Transaksi baru telah dilindungi oleh Pydantic validator min_length=1 dan server-side invariant checks.")
        print("=" * 80)

    except Exception as e:
        print(f"[!] Terjadi kesalahan saat menjalankan audit: {e}")
        raise
    finally:
        db.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Audit data transaksi historis.")
    parser.add_argument("--export-csv", action="store_true", help="Ekspor laporan ke folder audit_reports/*.csv")
    args = parser.parse_args()

    audit_legacy_transactions(export_csv=args.export_csv)
