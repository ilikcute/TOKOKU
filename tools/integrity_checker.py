"""
Pemeriksa Invariant Data Harian — TOKOKU POS & Retail Inventory (Baca-saja).

Menjalankan serangkaian query invariant terhadap database MySQL aktif dan melaporkan
anomali (termasuk anomali BARU sejak eksekusi terakhir). Tidak pernah menulis/mengubah
data — murni auditor.

Cara pakai:
    python -m tools.integrity_checker                # jalankan sekali, tulis laporan JSON
    python -m tools.integrity_checker --notify       # + kirim notifikasi Telegram bila anomali
    python -m tools.integrity_checker --table        # cetak ringkasan per INV dalam tabel

Exit code:
    0 = OK   (tidak ada anomali maupun anomali baru)
    2 = anomali terdeteksi (baru atau lama yang masih tercatat)
    1 = error operasional (koneksi/query gagal)

Keluaran:
    - Laporan JSON:  integrity_reports/integrity_<timestamp>.json
    - Log terstruktur: logs/integrity_check.log
    - State terakhir: integrity_reports/integrity_state.json (basis perbandingan anomali baru)
"""

import argparse
import json
import logging
import os
import sys
from datetime import datetime

if getattr(sys, "frozen", False):
    PROJECT_ROOT = os.path.dirname(os.path.abspath(sys.executable))
else:
    PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)
from app.utils.timezone import get_now_wib_naive
from app.logger import get_log_dir
from tools.backup_db import ensure_writable_output_dir

LOG_DIR = str(get_log_dir())
REPORT_DIR = ensure_writable_output_dir(os.path.join(PROJECT_ROOT, "integrity_reports"))
STATE_FILE = os.path.join(REPORT_DIR, "integrity_state.json")

LOG_FILE = os.path.join(LOG_DIR, "integrity_check.log")

_log_handlers = [logging.StreamHandler(sys.stdout)]
try:
    _log_handlers.append(logging.FileHandler(LOG_FILE, encoding="utf-8", delay=True))
except Exception:
    pass

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=_log_handlers,
)


def get_connection():
    import pymysql
    from app.config import settings
    from tools.backup_db import parse_db_url

    cfg = parse_db_url(settings.DATABASE_URL)
    conn = pymysql.connect(
        host=cfg["host"],
        user=cfg["user"],
        password=cfg["password"],
        port=int(cfg["port"]) if str(cfg["port"]).isdigit() else 3306,
        database=cfg["db_name"],
        charset="utf8mb4",
        connect_timeout=8,
        read_timeout=30,
    )
    return conn


def load_state():
    if os.path.exists(STATE_FILE):
        try:
            with open(STATE_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {"checked_at": None}


def save_state(ts: str):
    try:
        with open(STATE_FILE, "w", encoding="utf-8") as f:
            json.dump({"checked_at": ts}, f, indent=2)
    except Exception as e:
        logging.warning(f"Gagal menyimpan state integrity: {e}")


def run_checks(cur, prev_ts):
    """Menjalankan seluruh invariant. Mengembalikan (checks: list, overall: str)."""
    checks = []

    # --- INV-01: transaksi COMPLETED tanpa baris detail ---
    q = """
        SELECT COUNT(*), COALESCE(SUM(t.grand_total), 0)
        FROM transactions t
        LEFT JOIN transaction_details d ON d.transaction_id = t.id
        WHERE d.id IS NULL AND t.status = 'COMPLETED'
    """
    cur.execute(q)
    cnt, total = cur.fetchone()
    checks.append({
        "code": "INV-01", "name": "Transaksi COMPLETED tanpa detail",
        "count": int(cnt), "total_rupiah": float(total),
        "severity": "TINGGI", "baseline_harap": 0,
    })
    if prev_ts:
        cur.execute(
            q + " AND t.created_at >= %s",
            (prev_ts,),
        )
        new_cnt = cur.fetchone()[0]
        checks[-1]["count_baru"] = int(new_cnt)

    # --- INV-02: subtotal header (gross) <> SUM(subtotal + discount_amount) detail ---
    q2 = """
        SELECT COUNT(*),
               COALESCE(SUM(t.subtotal - x.s), 0),
               COALESCE(SUM(ABS(t.subtotal - x.s)), 0),
               COALESCE(SUM(t.subtotal < x.s), 0),
               COALESCE(SUM(t.subtotal > x.s), 0)
        FROM (SELECT transaction_id t_id, SUM(subtotal + COALESCE(discount_amount, 0)) s
              FROM transaction_details GROUP BY transaction_id) x
        JOIN transactions t ON t.id = x.t_id
        WHERE ABS(t.subtotal - x.s) > 0.05
    """
    cur.execute(q2)
    c, net, ab, h_less, h_more = cur.fetchone()
    checks.append({
        "code": "INV-02", "name": "subtotal header tidak konsisten dgn SUM(subtotal) detail",
        "count": int(c or 0), "selisih_net": float(net or 0.0), "selisih_abs": float(ab or 0.0),
        "header_lebih_kecil": int(h_less or 0), "header_lebih_besar": int(h_more or 0),
        "severity": "TINGGI", "baseline_harap": 0,
    })
    if prev_ts:
        cur.execute(
            """
            SELECT COUNT(*)
            FROM (SELECT transaction_id t_id, SUM(subtotal + COALESCE(discount_amount, 0)) s
                  FROM transaction_details GROUP BY transaction_id) x
            JOIN transactions t ON t.id = x.t_id
            WHERE ABS(t.subtotal - x.s) > 0.05 AND t.created_at >= %s
            """,
            (prev_ts,),
        )
        checks[-1]["count_baru"] = int(cur.fetchone()[0])

    # --- INV-03: duplikat transaction_no ---
    cur.execute(
        "SELECT COUNT(*) FROM (SELECT transaction_no FROM transactions GROUP BY transaction_no HAVING COUNT(*) > 1) x"
    )
    checks.append({
        "code": "INV-03", "name": "Duplikat transaction_no",
        "count": int(cur.fetchone()[0]), "severity": "TINGGI", "baseline_harap": 0,
    })

    # --- INV-04: duplikat idempotency_key (non-NULL) ---
    cur.execute(
        "SELECT COUNT(*) FROM (SELECT idempotency_key FROM transactions "
        "WHERE idempotency_key IS NOT NULL GROUP BY idempotency_key HAVING COUNT(*) > 1) x"
    )
    checks.append({
        "code": "INV-04", "name": "Duplikat idempotency_key",
        "count": int(cur.fetchone()[0]), "severity": "TINGGI", "baseline_harap": 0,
    })

    # --- INV-05: referensi shift yatim (transactions.shift_id tidak ada di shift_logs) ---
    cur.execute(
        "SELECT COUNT(*) FROM transactions t LEFT JOIN shift_logs s ON s.id = t.shift_id WHERE s.id IS NULL"
    )
    checks.append({
        "code": "INV-05", "name": "Shift reference yatim",
        "count": int(cur.fetchone()[0]), "severity": "SEDANG", "baseline_harap": 0,
    })

    # --- INV-06: total GR (goods_receipts) tidak sama dgn PO (purchase_orders) ---
    cur.execute(
        "SELECT COUNT(*) FROM (SELECT po_id, SUM(total_amount + COALESCE(tax_amount, 0)) tot_gr "
        "FROM goods_receipts WHERE po_id IS NOT NULL GROUP BY po_id) g "
        "JOIN purchase_orders p ON p.id = g.po_id "
        "WHERE p.status = 'RECEIVED' AND ABS(g.tot_gr - p.grand_total) > 1.0"
    )
    checks.append({
        "code": "INV-06", "name": "Total GR tidak sama dgn grand_total PO (PO Selesai)",
        "count": int(cur.fetchone()[0]), "severity": "SEDANG", "baseline_harap": 0,
    })

    # --- INV-07: stock_movement CASHIER_SALE dengan reference_no yang tidak ada di transactions ---
    cur.execute(
        """
        SELECT COUNT(*) FROM stock_movements m
        LEFT JOIN transactions t ON t.transaction_no = m.reference_no
        WHERE m.movement_type = 'CASHIER_SALE' AND t.id IS NULL
        """
    )
    checks.append({
        "code": "INV-07", "name": "Stock movement CASHIER_SALE yatim",
        "count": int(cur.fetchone()[0]), "severity": "SEDANG", "baseline_harap": 0,
    })

    # Anomali BARU hanya perhitungan berbasis waktu (INV-01/02) di atas; sisanya snapshot.
    has_anomaly = any(
        c["count"] > c["baseline_harap"] or c.get("count_baru", 0) > 0 for c in checks
    )
    overall = "ANOMALI" if has_anomaly else "OK"
    return checks, overall


def summarize(checks, overall):
    lines = ["=" * 66, "HASIL INVARIANT CHECK HARIAN", "=" * 66]
    for c in checks:
        detail = f"count={c['count']}"
        if "count_baru" in c:
            detail += f" | baru={c['count_baru']}"
        if "total_rupiah" in c:
            detail += f" | total=Rp{c['total_rupiah']:,.0f}"
        if "selisih_net" in c:
            detail += f" | net=Rp{c['selisih_net']:,.0f} | abs=Rp{c['selisih_abs']:,.0f}"
        if "header_lebih_kecil" in c:
            detail += f" | header<detail={c['header_lebih_kecil']} | header>detail={c['header_lebih_besar']}"
        lines.append(f"[{c['code']}] {c['name']:<48} {detail}")
    lines.append("=" * 66)
    lines.append(f"Status Keseluruhan: {overall}")
    return "\n".join(lines)


def write_report(report: dict):
    path = os.path.join(REPORT_DIR, f"integrity_{get_now_wib_naive():%Y-%m-%d_%H%M%S}.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2, ensure_ascii=False)
    return path


def run_integrity_check(notify: bool = False, print_table: bool = False) -> int:
    now = get_now_wib_naive()
    checked_at = now.strftime("%Y-%m-%d %H:%M:%S")
    prev_ts = None
    logging.info("=" * 60)
    logging.info("MEMULAI INVARIANT CHECK HARIAN TOKOKU")
    logging.info("=" * 60)

    conn = None
    try:
        state = load_state()
        prev_ts = state.get("checked_at")

        conn = get_connection()
        cur = conn.cursor()
        checks, overall = run_checks(cur, prev_ts)

        report = {
            "checked_at": checked_at,
            "sebelumnya": prev_ts,
            "database": conn.get_server_info(),
            "overall": overall,
            "checks": checks,
            "exit_rekomendasi": (0 if overall == "OK" else 2),
        }
        report_path = write_report(report)
        listing = summarize(checks, overall)
        logging.info("\n" + listing)
        logging.info(f"Laporan: {report_path}")
        save_state(checked_at)

        if print_table:
            print("\n" + "=" * 76)
            print(f"{'KODE':<8} | {'SEVERITY':<10} | {'COUNT':<8} | {'NAMA INVARIANT':<42}")
            print("-" * 76)
            for c in checks:
                print(f"{c['code']:<8} | {c['severity']:<10} | {c['count']:<8} | {c['name'][:42]:<42}")
            print("=" * 76)
            print(f"Status Keseluruhan: {overall}\n")

        if notify and overall == "ANOMALI":
            try:
                from desktop.telegram_notifier import (
                    esc,
                    get_active_bot_token,
                    get_telegram_recipients,
                    is_configured_bot_token,
                    send_telegram_msg,
                )
                bot_token = get_active_bot_token()
                if not is_configured_bot_token(bot_token):
                    logging.warning("Notifikasi Telegram dilewati: Token Bot Telegram belum dikonfigurasi.")
                else:
                    lines = [f"<b>TOKOKU Integrity Check</b> {esc(checked_at)}", f"Status: <b>{esc(overall)}</b>"]
                    for c in checks:
                        line = f"• <code>{esc(c['code'])}</code>: {int(c['count'])}"
                        if c.get("count_baru", 0) > 0:
                            line += f" (baru: {int(c['count_baru'])})"
                        lines.append(line)
                    summary = "\n".join(lines)

                    target_chats = []
                    for r in get_telegram_recipients():
                        if r.get("is_active", True) and r.get("notify_backup_restore", True):
                            cid = str(r.get("chat_id") or "").strip()
                            if cid and cid != "000000000" and cid not in target_chats:
                                target_chats.append(cid)

                    if not target_chats:
                        ok, msg = send_telegram_msg(summary, token=bot_token)
                        if not ok:
                            logging.warning(f"Notifikasi Telegram gagal dikirim: {msg}")
                    else:
                        for cid in target_chats:
                            ok, msg = send_telegram_msg(summary, chat_id=cid, token=bot_token)
                            if not ok:
                                logging.warning(f"Notifikasi Telegram ke {cid} gagal: {msg}")
            except Exception as tg_err:
                logging.warning(f"Notifikasi Telegram gagal dikirim: {tg_err}")

        return 0 if overall == "OK" else 2
    except Exception as err:
        logging.error(f"FATAL ERROR menjalankan invariant check: {err}", exc_info=True)
        try:
            write_report({
                "checked_at": checked_at,
                "sebelumnya": prev_ts,
                "overall": "ERROR",
                "error": str(err),
                "exit_rekomendasi": 1,
            })
        except Exception:
            pass
        return 1
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Invariant Check Harian TOKOKU (read-only)")
    parser.add_argument("--notify", action="store_true", help="Kirim notifikasi Telegram bila ada anomali")
    parser.add_argument("--table", action="store_true", help="Cetak ringkasan per INV dalam tabel")
    args = parser.parse_args()
    sys.exit(run_integrity_check(notify=args.notify, print_table=args.table))