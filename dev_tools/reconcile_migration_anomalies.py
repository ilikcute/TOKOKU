"""
dev_tools/reconcile_migration_anomalies.py

Rekonsiliasi anomali transaksi antara SUMBER (db_mytoko) dan TARGET (pos_inventory_db).

Menjawab: apakah 34 transaksi tanpa detail & 213 transaksi grand_total-mismatch
terjadi AKIBAT tool migrasi, atau memang SUDAH ADA di database sumber (db_mytoko).

Logika:
  Untuk setiap transaksi bermasalah di target, bandingkan nilai dengan sumber:
  - Uji-1 (tanpa detail): di db_mytoko apakah t_jual punya header tsb, dan apakah
    t_jual_detail punya baris utk kd itu?
  - Uji-2 (mismatch): di db_mytoko apakah ttl_jual - SUM(total_detail) sama dgn
    selisih di target?

Output:
  - Ringkasan klasifikasi (ASAL_SOURCES vs BARU_DARI_MIGRASI)
  - Tabel detail per transaksi

Baca-saja — tidak mengubah data.
"""

import sys
import csv
import os
from datetime import datetime
import pymysql

SRC = dict(host="localhost", port=3306, user="root", password="", db="db_mytoko")
TGT = dict(host="localhost", port=3306, user="root", password="", db="pos_inventory_db")

OUT_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "audit_reports")


def run():
    os.makedirs(OUT_DIR, exist_ok=True)
    ts = datetime.now().strftime("%Y-%m-%d_%H%M%S")

    s = pymysql.connect(**SRC, cursorclass=pymysql.cursors.DictCursor)
    t = pymysql.connect(**TGT, cursorclass=pymysql.cursors.DictCursor)
    try:
        sc, tc = s.cursor(), t.cursor()

        # ---- 1. Ambil 34 transaksi target tanpa detail ----
        tc.execute("""
            SELECT t.id, t.transaction_no, t.grand_total, t.created_at
            FROM transactions t
            LEFT JOIN transaction_details d ON d.transaction_id = t.id
            WHERE t.status='COMPLETED' AND d.id IS NULL
            ORDER BY t.created_at
        """)
        no_detail_target = tc.fetchall()

        # ---- 2. Ambil 213 transaksi target mismatch ----
        tc.execute("""
            SELECT t.id, t.transaction_no, t.grand_total,
                   COALESCE(x.s,0) AS sum_detail,
                   (t.grand_total - COALESCE(x.s,0)) AS discrepancy,
                   t.created_at
            FROM transactions t
            JOIN (SELECT transaction_id, SUM(subtotal) s FROM transaction_details GROUP BY transaction_id) x
              ON x.transaction_id = t.id
            WHERE t.status='COMPLETED' AND ABS(t.grand_total - x.s) > 0.01
            ORDER BY t.created_at
        """)
        mismatch_target = tc.fetchall()

        # ---- Cek sumber utk NO-DETAIL ----
        print("=== [UJI-1] 34 TRANSAKSI TANPA DETAIL ===")
        no_detail_rows = []
        for tgt in no_detail_target:
            no = tgt["transaction_no"]
            sc.execute("SELECT kd_jual, ttl_jual FROM t_jual WHERE kd_jual=%s", (no,))
            src_hdr = sc.fetchone()
            sc.execute("SELECT COUNT(*) c FROM t_jual_detail WHERE kd_jual=%s", (no,))
            src_cnt = sc.fetchone()["c"]
            no_detail_rows.append({
                "transaction_no": no, "target_id": tgt["id"], "target_grand": float(tgt["grand_total"]),
                "src_header_exists": bool(src_hdr), "src_ttl_jual": float(src_hdr["ttl_jual"]) if src_hdr else None,
                "src_detail_count": src_cnt,
            })
            print(f"  {no:<16} target_grand={float(tgt['grand_total']):>9,.0f} | "
                  f"src_hdr={'Y' if src_hdr else 'N'} ttl_jual={src_hdr['ttl_jual'] if src_hdr else '-'} | "
                  f"src_detail_count={src_cnt}")

        # ---- Cek sumber utk MISMATCH ----
        print("\n=== [UJI-2] 213 TRANSAKSI MISMATCH: bandingkan selisih sumber vs target ===")
        mismatch_rows = []
        same = diff = missing_src = 0
        for tgt in mismatch_target:
            no = tgt["transaction_no"]
            sc.execute("SELECT kd_jual, ttl_jual FROM t_jual WHERE kd_jual=%s", (no,))
            src_hdr = sc.fetchone()
            sc.execute("SELECT COALESCE(SUM(total_detail),0) s FROM t_jual_detail WHERE kd_jual=%s", (no,))
            src_sum = float(sc.fetchone()["s"])
            src_ttl = float(src_hdr["ttl_jual"]) if src_hdr else None

            # selisih sumber
            src_disc = (src_ttl - src_sum) if src_ttl is not None else None
            tgt_disc = float(tgt["discrepancy"])

            if src_ttl is None:
                missing_src += 1
                status = "HEADER TIDAK ADA DI SUMBER"
            elif abs(src_disc - tgt_disc) < 1:
                same += 1
                status = "SELISIH SAMA / SUDAH ADA DI SUMBER"
            else:
                diff += 1
                status = "SELISIH BERBEDA -> DIBUAT OLEH MIGRASI"
            mismatch_rows.append({
                "transaction_no": no, "target_id": tgt["id"],
                "target_grand": float(tgt["grand_total"]), "target_sum_detail": float(tgt["sum_detail"]),
                "target_disc": tgt_disc,
                "src_ttl_jual": src_ttl, "src_sum_detail": src_sum, "src_disc": src_disc,
                "status": status,
            })
            if same <= 8 or diff or missing_src:
                print(f"  {no:<16} T.disc={tgt_disc:>+11,.0f} | S.disc={src_disc if src_disc is None else f'{src_disc:+,.0f}':<12} | {status}")

        print(f"\n  SUMMARY MISMATCH: sama_dgn_sumber={same} | dibedakan_migrasi={diff} | header_tidak_ada={missing_src}")

        # ---- Ekspor CSV ----
        with open(os.path.join(OUT_DIR, f"reconcile_anomalies_{ts}.csv"), "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["kategori", "transaction_no", "target_id", "target_grand_total",
                        "target_sum_detail", "target_discrepancy", "src_ttl_jual", "src_sum_detail",
                        "src_discrepancy", "status"])
            for r in no_detail_rows:
                w.writerow(["TANPA_DETAIL", r["transaction_no"], r["target_id"], r["target_grand"],
                            "", "", r["src_ttl_jual"], "", "", "src_detail_count=%d, src_header=%s" % (r["src_detail_count"], r["src_header_exists"])])
            for r in mismatch_rows:
                w.writerow(["MISMATCH", r["transaction_no"], r["target_id"], r["target_grand"],
                            r["target_sum_detail"], r["target_disc"], r["src_ttl_jual"],
                            r["src_sum_detail"], r["src_disc"], r["status"]])
        print(f"\n[v] Ekspor: {OUT_DIR}/reconcile_anomalies_{ts}.csv")
    finally:
        s.close(); t.close()


if __name__ == "__main__":
    run()
