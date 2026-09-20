"""
Alias runner for tools/cleanup_orphan_transactions.py
"""
import sys
import os

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from tools.cleanup_orphan_transactions import run_cleanup, seed_transactions, sync_shift_logs, sync_eom_august, sync_shifts_and_z_reports

if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Pembersihan transaksi orphan dan generator seeder transaksi POS")
    parser.add_argument("--clean-only", action="store_true", help="Hanya jalankan pembersihan data tanpa seeding")
    parser.add_argument("--seed-only", action="store_true", help="Hanya jalankan seeder transaksi tanpa pembersihan")
    parser.add_argument("--sync-only", action="store_true", help="Hanya sinkronisasi total omset pada shift_logs dan Z-Reports dari transactions")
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
        run_cleanup(retain_start=args.retain_start, retain_end=args.retain_end)
        seed_transactions(
            start_date_str=args.seed_start,
            end_date_str=args.seed_end,
            target_spd=args.spd,
            min_struk=args.min_struk,
            max_struk=args.max_struk
        )
