"""
Alias runner for tools/cleanup_orphan_transactions.py
"""
import sys
import os

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from tools.cleanup_orphan_transactions import run_cleanup

if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Pembersihan transaksi orphan dan filter bulan Agustus 2026")
    parser.add_argument("--month", default="2026-08", help="Periode bulan yang dipertahankan (format: YYYY-MM), default: 2026-08")
    args = parser.parse_args()
    run_cleanup(filter_month=args.month)
