"""
migration_tools/migration_audit.py

Modul AUDIT & REKONSILIASI DATA INTEGRITY TOKOKU POS — terintegrasi ke dalam
Alat Migrasi Database Produksi (GUI / EXE).

Modul ini menggabungkan dua jenis pemeriksaan yang sebelumnya terpisah:

  [A] DETAIL AUDIT (terhadap DB Target = pos_inventory_db)
      - Transaksi COMPLETED tanpa baris detail (transaction_details kosong)
      - Transaksi COMPLETED yang grand_total != SUM(detail.subtotal)
      - Baris detail dari transaksi mismatch (termasuk item "Item Terhapus (Legacy)")

  [B] REKONSILIASI SUMBER vs TARGET (db_mytoko vs pos_inventory_db)
      - Untuk setiap transaksi bermasalah di target, bandingkan dengan sumber untuk
        menentukan apakah anomali SUDAH ADA di db_mytoko (data warisan) atau
        DIBUAT OLEH MIGRASI (indikasi bug tool).

Output:
  - Excel (openpyxl, beberapa sheet) ke REPORTS_DIR
  - CSV per sheet (opsional)
  - Dict ringkasan untuk ditampilkan di GUI console

Baca-saja: tidak mengubah data di database manapun.
"""

import csv
import os
import sys
from datetime import datetime

import pymysql

# Ensure project root on path (for reusable when run standalone)
_PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if _PROJECT_ROOT not in sys.path:
    sys.path.insert(0, _PROJECT_ROOT)

from migration_tools.migrate_runner import REPORTS_DIR  # noqa: E402


def _fmt_rp(v):
    try:
        return f"Rp {float(v):,.0f}"
    except Exception:
        return "Rp -"


def _dec(v, default=0.0):
    try:
        return float(v)
    except Exception:
        return default


def _int(v, default=0):
    try:
        return int(v)
    except Exception:
        return default


def _connect(cfg, db=None):
    return pymysql.connect(
        host=cfg.get("host", "localhost"),
        port=int(cfg.get("port", 3306)),
        user=cfg.get("user", "root"),
        password=cfg.get("password", ""),
        database=db or cfg.get("database", ""),
        cursorclass=pymysql.cursors.DictCursor,
    )


def run_audit(source_cfg, target_cfg, export_csv=False, progress_callback=None):
    """Jalankan audit detail + rekonsiliasi. Kembalikan dict ringkasan."""
    def _prog(pct, stage):
        if progress_callback:
            try:
                progress_callback(pct, stage)
            except Exception:
                pass

    ts = datetime.now().strftime("%Y-%m-%d_%H%M%S")
    os.makedirs(REPORTS_DIR, exist_ok=True)
    xlsx_path = os.path.join(REPORTS_DIR, f"migration_audit_{ts}.xlsx")

    _prog(5, "Membuka koneksi database sumber & target...")
    s_conn = _connect(source_cfg, source_cfg.get("database"))
    t_conn = _connect(target_cfg, target_cfg.get("database"))
    try:
        s_conn.cursor().execute("SET SESSION sql_mode='';")
        t_conn.cursor().execute("SET SESSION sql_mode='';")
        sc = s_conn.cursor()
        tc = t_conn.cursor()

        # =====================================================================
        # BAGIAN A - DETAIL AUDIT pada TARGET
        # =====================================================================
        _prog(10, "Audit transaksi COMPLETED tanpa detail...")
        tc.execute("""
            SELECT t.id, t.transaction_no, t.created_at, t.payment_method,
                   t.grand_total, t.pay_amount, t.change_amount,
                   t.subtotal AS header_subtotal, t.discount_promo, t.tax,
                   t.status, t.customer_name, u.full_name AS cashier_name,
                   w.name AS store_name, w.code AS store_code
            FROM transactions t
            LEFT JOIN transaction_details d ON d.transaction_id = t.id
            JOIN users u             ON u.id = t.user_id
            JOIN warehouses_stores w ON w.id = t.store_id
            WHERE t.status = 'COMPLETED' AND d.id IS NULL
            ORDER BY t.created_at ASC
        """)
        no_detail = tc.fetchall()
        count_no_detail = len(no_detail)
        total_no_detail = sum(_dec(r["grand_total"]) for r in no_detail)

        _prog(20, "Audit transaksi grand_total mismatch terhadap detail...")
        tc.execute("""
            SELECT t.id, t.transaction_no, t.created_at, t.payment_method,
                   t.grand_total AS header_grand_total, t.pay_amount, t.change_amount,
                   t.subtotal AS header_subtotal, t.discount_promo, t.tax,
                   t.customer_name, u.full_name AS cashier_name,
                   w.name AS store_name, w.code AS store_code,
                   COALESCE(x.item_count,0) AS item_count,
                   COALESCE(x.items_subtotal_sum,0) AS items_subtotal_sum,
                   (t.grand_total - (COALESCE(x.items_subtotal_sum,0) - COALESCE(t.discount_promo,0) + COALESCE(t.tax,0))) AS discrepancy,
                   COALESCE(lg.legacy_subtotal,0) AS legacy_subtotal,
                   COALESCE(lg.legacy_qty,0)      AS legacy_qty,
                   COALESCE(rg.reg_subtotal,0)    AS non_legacy_subtotal
            FROM transactions t
            JOIN (SELECT transaction_id, COUNT(*) AS item_count, SUM(subtotal) AS items_subtotal_sum
                  FROM transaction_details GROUP BY transaction_id) x ON x.transaction_id = t.id
            LEFT JOIN (SELECT transaction_id, SUM(d.subtotal) AS legacy_subtotal, SUM(d.qty) AS legacy_qty
                       FROM transaction_details d JOIN products p ON p.id = d.product_id
                       WHERE p.name LIKE 'Item Terhapus%' GROUP BY transaction_id) lg ON lg.transaction_id = t.id
            LEFT JOIN (SELECT transaction_id, SUM(d.subtotal) AS reg_subtotal
                       FROM transaction_details d JOIN products p ON p.id = d.product_id
                       WHERE p.name NOT LIKE 'Item Terhapus%' GROUP BY transaction_id) rg ON rg.transaction_id = t.id
            JOIN users u             ON u.id = t.user_id
            JOIN warehouses_stores w ON w.id = t.store_id
            WHERE t.status = 'COMPLETED' AND ABS(t.grand_total - (x.items_subtotal_sum - COALESCE(t.discount_promo,0) + COALESCE(t.tax,0))) > 0.01
            ORDER BY t.created_at ASC
        """)
        mismatch = tc.fetchall()
        count_mismatch = len(mismatch)
        mismatch_ids = [r["id"] for r in mismatch]
        total_abs_mismatch = sum(abs(_dec(r["discrepancy"])) for r in mismatch)
        total_net_mismatch = sum(_dec(r["discrepancy"]) for r in mismatch)
        header_less = sum(1 for r in mismatch if _dec(r["header_grand_total"]) < _dec(r["items_subtotal_sum"]))
        header_more = sum(1 for r in mismatch if _dec(r["header_grand_total"]) > _dec(r["items_subtotal_sum"]))

        detail_rows = []
        baris_anomali = 0
        for chunk in _chunks(mismatch_ids, 500):
            if not chunk:
                break
            ph = ",".join(["%s"] * len(chunk))
            tc.execute(f"""
                SELECT d.transaction_id, t.transaction_no, t.created_at, t.grand_total AS header_grand_total,
                       p.code AS product_code, p.name AS product_name, p.sku AS product_sku,
                       d.qty, d.sell_price, d.discount_amount, d.subtotal AS detail_subtotal,
                       (d.qty * d.sell_price) AS qty_x_sellprice,
                       (d.qty * d.sell_price - d.discount_amount) AS qty_x_sellprice_minus_disc,
                       (d.subtotal - d.qty*d.sell_price + d.discount_amount) AS subtotal_anomaly
                FROM transaction_details d
                JOIN transactions t ON t.id = d.transaction_id
                JOIN products p     ON p.id = d.product_id
                WHERE d.transaction_id IN ({ph})
                ORDER BY d.transaction_id, d.id
            """, chunk)
            detail_rows.extend(tc.fetchall())
        detail_rows_affected = len(detail_rows)
        baris_anomali = sum(1 for r in detail_rows if abs(_dec(r["subtotal_anomaly"])) > 0.01)

        combined_count = count_no_detail + count_mismatch
        grand_total_affected = total_no_detail + total_abs_mismatch

        # =====================================================================
        # BAGIAN B - REKONSILIASI SUMBER vs TARGET
        # =====================================================================
        _prog(50, "Rekonsiliasi sumber (db_mytoko) vs target per transaksi...")
        all_nos = list(dict.fromkeys([r["transaction_no"] for r in no_detail] + [r["transaction_no"] for r in mismatch]))
        src_headers = {}
        src_detail_sum = {}
        src_detail_count = {}
        for c in _chunks(all_nos, 500):
            ph = ",".join(["%s"] * len(c))
            sc.execute(f"SELECT kd_jual, ttl_jual, tot_dskn, dskn_nota_rp, ppn_jual FROM t_jual WHERE kd_jual IN ({ph})", c)
            for r in sc.fetchall():
                src_headers[r["kd_jual"]] = {
                    "ttl_jual": _dec(r["ttl_jual"]),
                    "disc": _dec(r.get("tot_dskn")) + _dec(r.get("dskn_nota_rp")),
                    "tax": _dec(r.get("ppn_jual"))
                }
            sc.execute(f"SELECT kd_jual, SUM(total_detail) s, COUNT(*) c FROM t_jual_detail WHERE kd_jual IN ({ph}) GROUP BY kd_jual", c)
            for r in sc.fetchall():
                src_detail_sum[r["kd_jual"]] = _dec(r["s"])
                src_detail_count[r["kd_jual"]] = _int(r["c"])

        reconcile_rows = []

        def _reconcile(no, tgt_disc, target_id):
            src_info = src_headers.get(no)
            src_ttl = src_info["ttl_jual"] if src_info else None
            src_disc_val = src_info["disc"] if src_info else 0.0
            src_tax_val = src_info["tax"] if src_info else 0.0
            src_sum = src_detail_sum.get(no, 0.0)
            src_cnt = src_detail_count.get(no, 0)
            src_expected = (src_sum - src_disc_val + src_tax_val) if src_ttl is not None else None
            src_disc = (src_ttl - src_expected) if src_ttl is not None else None
            if src_ttl is None:
                status = "SUMBER_TIDAK_ADA" if src_cnt == 0 else "DETAIL_AZIMUT"
            elif src_ttl is not None and src_cnt == 0:
                status = "HEADER_SUMBER_TANPA_DETAIL"
            elif src_disc is not None and abs(src_disc - (tgt_disc or 0.0)) < 1:
                status = "SUDAH_ADA_DI_SUMBER"
            else:
                status = "DIBUAT_OLEH_MIGRASI"
            return {
                "transaction_no": no, "target_id": target_id,
                "src_ttl_jual": src_ttl, "src_sum_detail": src_sum,
                "src_detail_count": src_cnt, "src_disc": src_disc,
                "status": status,
            }

        for r in no_detail:
            rec = _reconcile(r["transaction_no"], None, r["id"])
            rec["kategori"] = "TANPA_DETAIL"
            rec["target_grand_total"] = _dec(r["grand_total"])
            rec["target_sum_detail"] = None
            rec["target_disc"] = None
            reconcile_rows.append(rec)
        for r in mismatch:
            rec = _reconcile(r["transaction_no"], _dec(r["discrepancy"]), r["id"])
            rec["kategori"] = "MISMATCH"
            rec["target_grand_total"] = _dec(r["header_grand_total"])
            rec["target_sum_detail"] = _dec(r["items_subtotal_sum"])
            rec["target_disc"] = _dec(r["discrepancy"])
            reconcile_rows.append(rec)

        stat_sumber = sum(1 for r in reconcile_rows if r["status"] == "SUDAH_ADA_DI_SUMBER")
        stat_generated = sum(1 for r in reconcile_rows if r["status"] == "DIBUAT_OLEH_MIGRASI")
        stat_nd_src = sum(1 for r in reconcile_rows if r["status"] == "HEADER_SUMBER_TANPA_DETAIL")

        # =====================================================================
        # BUAT OUTPUT EXCEL
        # =====================================================================
        _prog(70, "Menyusun laporan Excel & CSV...")
        xlsx_ok = _write_excel(xlsx_path, no_detail, mismatch, detail_rows, count_no_detail,
                               total_no_detail, count_mismatch, total_abs_mismatch,
                               total_net_mismatch, header_less, header_more,
                               combined_count, grand_total_affected, reconcile_rows,
                               stat_sumber, stat_generated, stat_nd_src)

        csv_written = 0
        if export_csv:
            csv_written = _write_csvs(ts, no_detail, mismatch, detail_rows, reconcile_rows)

        _prog(100, "Audit & rekonsiliasi selesai.")
        return {
            "count_no_detail": count_no_detail,
            "total_no_detail": total_no_detail,
            "count_mismatch": count_mismatch,
            "total_abs_mismatch": total_abs_mismatch,
            "total_net_mismatch": total_net_mismatch,
            "header_less": header_less,
            "header_more": header_more,
            "combined_count": combined_count,
            "grand_total_affected": grand_total_affected,
            "detail_rows_affected": detail_rows_affected,
            "baris_anomali": baris_anomali,
            "reconcile_sudah_di_sumber": stat_sumber,
            "reconcile_dibuat_migrasi": stat_generated,
            "reconcile_sumber_tanpa_detail": stat_nd_src,
            "xlsx_path": xlsx_path if xlsx_ok else None,
            "csv_written": csv_written,
            "reconcile_rows": reconcile_rows,
        }
    finally:
        try:
            s_conn.close()
        except Exception:
            pass
        try:
            t_conn.close()
        except Exception:
            pass


def _chunks(lst, n):
    if not lst:
        return iter([])
    for i in range(0, len(lst), n):
        yield lst[i:i + n]


# =============================================================================
# EXCEL WRITER
# =============================================================================
def _write_excel(xlsx_path, rows_no_detail, rows_mismatch, rows_detail,
                 count_no_detail, total_no_detail, count_mismatch, total_abs_mismatch,
                 total_net_mismatch, header_less, header_more, combined_count,
                 grand_total_affected, reconcile_rows, stat_sumber, stat_generated,
                 stat_nd_src):
    try:
        from openpyxl import Workbook
        from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
        from openpyxl.utils import get_column_letter
    except ImportError:
        return False

    HEADER_FILL = PatternFill("solid", start_color="0f766e", end_color="0f766e")
    HEADER_FONT = Font(name="Segoe UI", bold=True, color="ffffff", size=10)
    ALERT_FILL = PatternFill("solid", start_color="fef2f2", end_color="fef2f2")
    ALERT_FONT = Font(name="Segoe UI", color="991b1b", size=10)
    OK_FILL = PatternFill("solid", start_color="ecfdf5", end_color="ecfdf5")
    WARN_FILL = PatternFill("solid", start_color="fffbeb", end_color="fffbeb")
    CENTER = Alignment(horizontal="center", vertical="center")
    thin = Border(left=Side(style="thin"), right=Side(style="thin"),
                  top=Side(style="thin"), bottom=Side(style="thin"))

    def _hdr(ws, cols):
        for i, name in enumerate(cols, 1):
            c = ws.cell(row=1, column=i, value=name)
            c.fill = HEADER_FILL
            c.font = HEADER_FONT
            c.alignment = CENTER
            c.border = thin

    def _auto(ws, maxw=50):
        for col in ws.columns:
            m = 0
            letter = get_column_letter(col[0].column)
            for cell in col:
                if cell.value is not None:
                    m = max(m, len(str(cell.value)))
            ws.column_dimensions[letter].width = min(m + 3, maxw)

    wb = Workbook()

    # Sheet RINGKASAN
    ws = wb.active
    ws.title = "RINGKASAN"
    data = [
        ("AUDIT & REKONSILIASI DATA INTEGRITY TOKOKU POS", ""),
        ("", ""),
        ("Tanggal audit", datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
        ("Database sumber (legacy)", "db_mytoko (MySQL)"),
        ("Database target (produksi)", "pos_inventory_db (MySQL)"),
        ("", ""),
        ("KATEGORI ANOMALI (TARGET)", ""),
        ("[A] Transaksi COMPLETED tanpa baris detail", f"{count_no_detail} transaksi"),
        ("    Total nilai transaksi tanpa detail", _fmt_rp(total_no_detail)),
        ("[B] Transaksi COMPLETED: grand_total != SUM(detail.subtotal)", f"{count_mismatch} transaksi"),
        ("    Total selisih absolut", _fmt_rp(total_abs_mismatch)),
        ("    Total selisih netto", _fmt_rp(total_net_mismatch)),
        ("    Header < detail", f"{header_less} transaksi"),
        ("    Header > detail", f"{header_more} transaksi"),
        ("", ""),
        ("GABUNGAN A + B", f"{combined_count} transaksi anomali"),
        ("Total nilai terdampak", _fmt_rp(grand_total_affected)),
        ("", ""),
        ("REKONSILIASI SUMBER vs TARGET", ""),
        ("Anomali sudah ada di db_mytoko (data warisan)", f"{stat_sumber} transaksi"),
        ("Header sumber tanpa detail (di t_jual_detail)", f"{stat_nd_src} transaksi"),
        ("Indikasi dibuat oleh migrasi (PERLU CEK)", f"{stat_generated} transaksi"),
        ("", ""),
        ("CATATAN:", ""),
        ("* Semua pemeriksaan read-only; tidak mengubah data apapun.", ""),
    ]
    for i, (a, b) in enumerate(data, 1):
        ws.cell(row=i, column=1, value=a)
        ws.cell(row=i, column=2, value=b)
    ws.column_dimensions["A"].width = 72
    ws.column_dimensions["B"].width = 40

    # Sheet Tanpa_Detail
    ws = wb.create_sheet("Tanpa_Detail")
    nd_cols = ["ID", "Transaction No", "Tanggal", "Metode Bayar", "Kasir", "Toko",
               "Customer", "Subtotal (Header)", "Diskon Promo", "Tax", "Grand Total", "Bayar", "Kembali"]
    _hdr(ws, nd_cols)
    for i, r in enumerate(rows_no_detail, 2):
        vals = [r["id"], r["transaction_no"], str(r["created_at"])[:19], r["payment_method"],
                r["cashier_name"], f"{r['store_name']} ({r['store_code']})", r["customer_name"],
                _dec(r["header_subtotal"]), _dec(r["discount_promo"]), _dec(r["tax"]),
                _dec(r["grand_total"]), _dec(r["pay_amount"]), _dec(r["change_amount"])]
        for j, v in enumerate(vals, 1):
            cell = ws.cell(row=i, column=j, value=v)
            cell.border = thin
            if isinstance(v, float) and j >= 8:
                cell.number_format = "#,##0"
    _auto(ws)

    # Sheet Mismatch_Header
    ws = wb.create_sheet("Mismatch_Header")
    ms_cols = ["ID", "Transaction No", "Tanggal", "Metode Bayar", "Kasir", "Toko", "Customer",
               "Item Count", "Subtotal (Header)", "Diskon Promo", "Tax", "Grand Total (Header)",
               "Sum Subtotal Detail", "Selisih (|abs|)", "Selisih (netto)", "Arah",
               "Subtotal Item Legacy (Terhapus)", "Jml Item Legacy",
               "Subtotal Item Normal (Bukan Legacy)", "Bayar", "Kembali"]
    _hdr(ws, ms_cols)
    for i, r in enumerate(rows_mismatch, 2):
        gt = _dec(r["header_grand_total"]); st = _dec(r["items_subtotal_sum"])
        vals = [r["id"], r["transaction_no"], str(r["created_at"])[:19], r["payment_method"],
                r["cashier_name"], f"{r['store_name']} ({r['store_code']})", r["customer_name"],
                _int(r["item_count"]), _dec(r["header_subtotal"]), _dec(r["discount_promo"]),
                _dec(r["tax"]), gt, st, abs(gt - st), gt - st,
                "header < detail" if gt < st else "header > detail",
                _dec(r["legacy_subtotal"]), _int(r["legacy_qty"]), _dec(r["non_legacy_subtotal"]),
                _dec(r["pay_amount"]), _dec(r["change_amount"])]
        for j, v in enumerate(vals, 1):
            cell = ws.cell(row=i, column=j, value=v)
            cell.border = thin
            if isinstance(v, float) and j in (9, 10, 12, 13, 14, 15, 17, 19, 20, 21):
                cell.number_format = "#,##0"
    _auto(ws)

    # Sheet Detail_Baris
    ws = wb.create_sheet("Detail_Baris")
    dt_cols = ["Transaction ID", "Transaction No", "Tanggal", "Grand Total (Header)",
               "Product Code", "Product Name", "SKU", "Qty", "Harga Jual", "Discount Per Item",
               "Subtotal (Tersimpan)", "Qty x Harga Jual", "QtyxHarga - Disc",
               "Selisih (subtotal vs qtyxH-D)"]
    _hdr(ws, dt_cols)
    for i, r in enumerate(rows_detail, 2):
        vals = [r["transaction_id"], r["transaction_no"], str(r["created_at"])[:19],
                _dec(r["header_grand_total"]), r["product_code"], r["product_name"],
                r["product_sku"], _int(r["qty"]), _dec(r["sell_price"]),
                _dec(r["discount_amount"]), _dec(r["detail_subtotal"]),
                _dec(r["qty_x_sellprice"]), _dec(r["qty_x_sellprice_minus_disc"]),
                _dec(r["subtotal_anomaly"])]
        for j, v in enumerate(vals, 1):
            cell = ws.cell(row=i, column=j, value=v)
            cell.border = thin
            if isinstance(v, float):
                cell.number_format = "#,##0"
            if j == 14 and isinstance(v, (int, float)) and abs(v) > 0.01:
                cell.fill = ALERT_FILL
                cell.font = ALERT_FONT
    _auto(ws)

    # Sheet Rekonsiliasi
    ws = wb.create_sheet("Rekonsiliasi_Sumber")
    rc_cols = ["Kategori", "Transaction No", "Target ID", "Target Grand Total",
               "Target Sum Detail", "Target Selisih", "Sumber TTL_JUAL",
               "Sumber SUM total_detail", "Sumber Jml Detail", "Sumber Selisih", "Status"]
    _hdr(ws, rc_cols)
    for i, r in enumerate(reconcile_rows, 2):
        vals = [r["kategori"], r["transaction_no"], r["target_id"],
                r["target_grand_total"], r["target_sum_detail"], r["target_disc"],
                r["src_ttl_jual"], r["src_sum_detail"], r["src_detail_count"],
                r["src_disc"], r["status"]]
        for j, v in enumerate(vals, 1):
            cell = ws.cell(row=i, column=j, value=v)
            cell.border = thin
            if isinstance(v, float):
                cell.number_format = "#,##0"
        status = r["status"]
        if status == "SUDAH_ADA_DI_SUMBER":
            ws.cell(row=i, column=11).fill = OK_FILL
        elif status in ("DIBUAT_OLEH_MIGRASI", "SUMBER_TIDAK_ADA"):
            ws.cell(row=i, column=11).fill = ALERT_FILL
        else:
            ws.cell(row=i, column=11).fill = WARN_FILL
    _auto(ws)

    # Sheet Gabungan_247
    ws = wb.create_sheet("Gabungan")
    gab_cols = ["Kategori", "ID", "Transaction No", "Tanggal", "Metode Bayar", "Kasir", "Toko",
                "Grand Total", "Keterangan"]
    _hdr(ws, gab_cols)
    i = 2
    for r in rows_no_detail:
        vals = ["TANPA DETAIL", r["id"], r["transaction_no"], str(r["created_at"])[:19],
                r["payment_method"], r["cashier_name"], f"{r['store_name']} ({r['store_code']})",
                _dec(r["grand_total"]), "Transaction_details kosong"]
        for j, v in enumerate(vals, 1):
            ws.cell(row=i, column=j, value=v).fill = PatternFill("solid", start_color="fef2f2", end_color="fef2f2")
        i += 1
    for r in rows_mismatch:
        gt = _dec(r["header_grand_total"]); st = _dec(r["items_subtotal_sum"])
        vals = ["MISMATCH", r["id"], r["transaction_no"], str(r["created_at"])[:19],
                r["payment_method"], r["cashier_name"], f"{r['store_name']} ({r['store_code']})",
                gt, f"Grand total {_fmt_rp(gt)} != sum detail {_fmt_rp(st)} | {_int(r['item_count'])} item"]
        for j, v in enumerate(vals, 1):
            ws.cell(row=i, column=j, value=v).border = thin
        i += 1
    _auto(ws)

    wb.save(xlsx_path)
    return True


# =============================================================================
# CSV WRITER
# =============================================================================
def _write_csvs(ts, rows_no_detail, rows_mismatch, rows_detail, reconcile_rows):
    csv_dir = os.path.join(REPORTS_DIR, f"migration_audit_{ts}")
    os.makedirs(csv_dir, exist_ok=True)
    written = 0

    def _dump(name, header, rows):
        nonlocal written
        path = os.path.join(csv_dir, name)
        with open(path, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(header)
            for row in rows:
                w.writerow(row)
        written += 1

    _dump("tanpa_detail.csv",
          ["ID", "Transaction No", "Tanggal", "Metode Bayar", "Kasir", "Toko", "Customer",
           "Subtotal (Header)", "Diskon Promo", "Tax", "Grand Total", "Bayar", "Kembali"],
          [[r["id"], r["transaction_no"], str(r["created_at"])[:19], r["payment_method"],
            r["cashier_name"], f"{r['store_name']} ({r['store_code']})", r["customer_name"],
            _dec(r["header_subtotal"]), _dec(r["discount_promo"]), _dec(r["tax"]),
            _dec(r["grand_total"]), _dec(r["pay_amount"]), _dec(r["change_amount"])]
           for r in rows_no_detail])

    _dump("mismatch_header.csv",
          ["ID", "Transaction No", "Tanggal", "Metode Bayar", "Kasir", "Toko", "Customer",
           "Item Count", "Subtotal (Header)", "Diskon Promo", "Tax", "Grand Total (Header)",
           "Sum Subtotal Detail", "Selisih (|abs|)", "Selisih (netto)", "Arah",
           "Subtotal Item Legacy (Terhapus)", "Jml Item Legacy",
           "Subtotal Item Normal (Bukan Legacy)", "Bayar", "Kembali"],
          [[r["id"], r["transaction_no"], str(r["created_at"])[:19], r["payment_method"],
            r["cashier_name"], f"{r['store_name']} ({r['store_code']})", r["customer_name"],
            _int(r["item_count"]), _dec(r["header_subtotal"]), _dec(r["discount_promo"]),
            _dec(r["tax"]), _dec(r["header_grand_total"]), _dec(r["items_subtotal_sum"]),
            abs(_dec(r["header_grand_total"]) - _dec(r["items_subtotal_sum"])),
            _dec(r["header_grand_total"]) - _dec(r["items_subtotal_sum"]),
            "header < detail" if _dec(r["header_grand_total"]) < _dec(r["items_subtotal_sum"]) else "header > detail",
            _dec(r["legacy_subtotal"]), _int(r["legacy_qty"]), _dec(r["non_legacy_subtotal"]),
            _dec(r["pay_amount"]), _dec(r["change_amount"])]
           for r in rows_mismatch])

    _dump("detail_baris.csv",
          ["Transaction ID", "Transaction No", "Tanggal", "Grand Total (Header)",
           "Product Code", "Product Name", "SKU", "Qty", "Harga Jual", "Discount Per Item",
           "Subtotal (Tersimpan)", "Qty x Harga Jual", "QtyxHarga - Disc", "Selisih"],
          [[r["transaction_id"], r["transaction_no"], str(r["created_at"])[:19],
            _dec(r["header_grand_total"]), r["product_code"], r["product_name"], r["product_sku"],
            _int(r["qty"]), _dec(r["sell_price"]), _dec(r["discount_amount"]),
            _dec(r["detail_subtotal"]), _dec(r["qty_x_sellprice"]),
            _dec(r["qty_x_sellprice_minus_disc"]), _dec(r["subtotal_anomaly"])]
           for r in rows_detail])

    _dump("rekonsiliasi_sumber.csv",
          ["Kategori", "Transaction No", "Target ID", "Target Grand Total", "Target Sum Detail",
           "Target Selisih", "Sumber TTL_JUAL", "Sumber SUM total_detail", "Sumber Jml Detail",
           "Sumber Selisih", "Status"],
          [[r["kategori"], r["transaction_no"], r["target_id"], r["target_grand_total"],
            r["target_sum_detail"], r["target_disc"], r["src_ttl_jual"], r["src_sum_detail"],
            r["src_detail_count"], r["src_disc"], r["status"]]
           for r in reconcile_rows])

    _dump("gabungan.csv",
          ["Kategori", "ID", "Transaction No", "Tanggal", "Metode Bayar", "Kasir", "Toko",
           "Grand Total", "Keterangan"],
          ([[ "TANPA DETAIL", r["id"], r["transaction_no"], str(r["created_at"])[:19],
              r["payment_method"], r["cashier_name"], f"{r['store_name']} ({r['store_code']})",
              _dec(r["grand_total"]), "Transaction_details kosong"]
             for r in rows_no_detail] +
           [["MISMATCH", r["id"], r["transaction_no"], str(r["created_at"])[:19],
             r["payment_method"], r["cashier_name"], f"{r['store_name']} ({r['store_code']})",
             _dec(r["header_grand_total"]), f"{_int(r['item_count'])} item"]
             for r in rows_mismatch]))
    return written


if __name__ == "__main__":
    src_cfg = {"host": "localhost", "port": 3306, "user": "root", "password": "",
               "database": "db_mytoko"}
    tgt_cfg = {"host": "localhost", "port": 3306, "user": "root", "password": "",
               "database": "pos_inventory_db"}
    res = run_audit(src_cfg, tgt_cfg, export_csv=True)
    if res:
        print("\n=== HASIL AUDIT ===")
        print(f"Tanpa detail       : {res['count_no_detail']}")
        print(f"Mismatch           : {res['count_mismatch']}")
        print(f"Selisih absolut    : {_fmt_rp(res['total_abs_mismatch'])}")
        print(f"Rekonsiliasi sumber: sudah-di-sumber={res['reconcile_sudah_di_sumber']}, dibuat-migrasi={res['reconcile_dibuat_migrasi']}, header-sumber-tanpa-detail={res['reconcile_sumber_tanpa_detail']}")
        print(f"Excel              : {res['xlsx_path']}")
        print(f"CSV                : {res['csv_written']} file")
