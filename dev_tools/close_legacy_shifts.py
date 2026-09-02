"""
dev_tools/close_legacy_shifts.py

Script untuk merapikan dan menutup shift-shift kasir historis (sebelum hari ini)
yang berstatus 'OPEN' akibat migrasi data lama.

Penggunaan:
    python dev_tools/close_legacy_shifts.py --dry-run
    python dev_tools/close_legacy_shifts.py --apply
"""

import sys
import argparse
from datetime import datetime, date, timedelta
from sqlalchemy import func

sys.path.insert(0, ".")

from app.database import SessionLocal
from app.models import ShiftLog, ShiftStatusEnum, Transaction, PaymentMethodEnum


def close_legacy_shifts(apply_changes: bool = False):
    db = SessionLocal()
    try:
        today_start = datetime.combine(date.today(), datetime.min.time())
        
        # Cari seluruh shift OPEN yang dimulai sebelum hari ini
        legacy_shifts = db.query(ShiftLog).filter(
            ShiftLog.status == ShiftStatusEnum.OPEN,
            ShiftLog.start_time < today_start
        ).order_by(ShiftLog.start_time.asc()).all()

        total_found = len(legacy_shifts)
        print(f"[*] Ditemukan {total_found} shift historis 'OPEN' sebelum {today_start.strftime('%Y-%m-%d %H:%M:%S')}.")

        if total_found == 0:
            print("[+] Tidak ada shift historis yang perlu ditutup.")
            return

        closed_count = 0
        total_cash_calculated = 0.0

        for idx, shift in enumerate(legacy_shifts, 1):
            # Cari transaksi di shift ini
            trxs = db.query(Transaction).filter(
                Transaction.shift_id == shift.id,
                Transaction.status == "COMPLETED"
            ).all()

            total_sales = sum(float(t.grand_total) for t in trxs)
            cash_sales = sum(float(t.grand_total) for t in trxs if t.payment_method == PaymentMethodEnum.CASH)
            non_cash_sales = total_sales - cash_sales
            
            init_cash = float(shift.initial_cash_float or 0.0)
            expected_cash = init_cash + cash_sales
            
            # Tentukan end_time (dari transaksi terakhir atau start_time + 8 jam)
            if trxs:
                last_trx_time = max(t.created_at for t in trxs)
                end_time = last_trx_time + timedelta(minutes=15)
            else:
                end_time = shift.start_time + timedelta(hours=8)

            if apply_changes:
                shift.status = ShiftStatusEnum.CLOSED
                shift.end_time = end_time
                shift.total_cash_sales = cash_sales
                shift.total_non_cash_sales = non_cash_sales
                shift.expected_cash_drawer = expected_cash
                shift.actual_cash_counted = expected_cash
                shift.cash_difference = 0.0
                shift.discrepancy_note = "Auto-closed via legacy shift maintenance tool"
            
            closed_count += 1
            total_cash_calculated += expected_cash

            if idx % 500 == 0 or idx == total_found:
                print(f"    -> Memproses {idx}/{total_found} shift... (Total Tunai: Rp {total_cash_calculated:,.0f})")

        if apply_changes:
            db.commit()
            print(f"\n[✓] SUKSES: Sebanyak {closed_count} shift historis telah berhasil ditutup (CLOSED) di database!")
        else:
            print(f"\n[i] DRY-RUN SELESAI: Sebanyak {closed_count} shift siap ditutup. Jalankan dengan flag '--apply' untuk menyimpan ke database.")

    except Exception as e:
        db.rollback()
        print(f"[!] Terjadi kesalahan: {e}")
        raise
    finally:
        db.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Tutup shift kasir historis sebelum hari ini.")
    parser.add_argument("--apply", action="store_true", help="Terapkan penutupan shift ke database")
    parser.add_argument("--dry-run", action="store_true", help="Simulasi penutupan shift tanpa commit")
    args = parser.parse_args()

    if not args.apply and not args.dry_run:
        print("[!] Tentukan salah satu opsi: '--dry-run' atau '--apply'")
        sys.exit(1)

    close_legacy_shifts(apply_changes=args.apply)
