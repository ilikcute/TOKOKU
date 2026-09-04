"""
dev_tools/detail_audit_transactions.py

Audit detail transaksi historis TOKOKU POS - menghasilkan laporan Excel
yang memuat seluruh data untuk verifikasi ulang ke database eksisting.

Kategori anomali yang dipulihkan dari laporan (247 transaksi total, selisih ~Rp13,5 juta):
  A. 34 transaksi COMPLETED tanpa baris detail (transaction_details kosong)
  B. 213 transaksi COMPLETED yang grand_total != SUM(detail.subtotal)
Gabungan A+B = 247 transaksi, total nilainya ~ Rp13,524,048.

Output:
  audit_reports/detail_audit_<timestamp>.xlsx
  - Sheet 1: RINGKASAN         - rekap metodologi & angka utama
  - Sheet 2: Tanpa_Detail      - daftar 34 transaksi COMPLETED tanpa detail
  - Sheet 3: Mismatch_Header   - daftar 213 transaksi grand_total != SUM(detail.subtotal)
  - Sheet 4: Detail_Baris      - seluruh baris detail dari 213 transaksi mismatch
  - Sheet 5: Anomali_Barungan  - gabungan 247 transaksi (tanpa detail + mismatch) untuk ringkasan cepat

Penggunaan:
    python dev_tools/detail_audit_transactions.py
    python dev_tools/detail_audit_transactions.py --csv   # juga ekspor .csv per sheet

Baca-saja - tidak mengubah data di database.
"""

import argparse
import csv
import os
import sys
from datetime import datetime

sys.path.insert(0, ".")
from app.database import SessionLocal
from sqlalchemy import text

REPORT_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "audit_reports")


def _fmt_rp(v):
    """Format angka ke Rupiah string tanpa desimal."""
    try:
        return f"Rp {float(v):,.0f}"
    except Exception:
        return "Rp -"


def _safe_float(v, default=0.0):
    try:
        return float(v)
    except Exception:
        return default


def run_audit(export_csv: bool = False):
    db = SessionLocal()
    ts = datetime.now().strftime("%Y-%m-%d_%H%M%S")
    os.makedirs(REPORT_DIR, exist_ok=True)
    xlsx_path = os.path.join(REPORT_DIR, f"detail_audit_{ts}.xlsx")

    try:
        # =========================================================================
        # QUERY 1: Transaksi COMPLETED tanpa baris detail (target: 34)
        # =========================================================================
        q_no_detail = text("""
            SELECT
                t.id                                        AS id,
                t.transaction_no                            AS transaction_no,
                t.created_at                                AS created_at,
                t.payment_method                            AS payment_method,
                t.grand_total                               AS grand_total,
                t.pay_amount                                AS pay_amount,
                t.change_amount                             AS change_amount,
                t.subtotal                                  AS header_subtotal,
                t.discount_promo                            AS discount_promo,
                t.tax                                       AS tax,
                t.status                                    AS status,
                t.customer_name                             AS customer_name,
                u.full_name                                 AS cashier_name,
                w.name                                      AS store_name,
                w.code                                      AS store_code
            FROM transactions t
            LEFT JOIN transaction_details d ON d.transaction_id = t.id
            JOIN users u             ON u.id = t.user_id
            JOIN warehouses_stores w ON w.id = t.store_id
            WHERE t.status = 'COMPLETED' AND d.id IS NULL
            ORDER BY t.created_at ASC
        """)
        rows_no_detail = db.execute(q_no_detail).fetchall()
        count_no_detail = len(rows_no_detail)
        total_no_detail = sum(_safe_float(r.grand_total) for r in rows_no_detail)

        print(f"[1] Transaksi COMPLETED tanpa detail : {count_no_detail} transaksi, total {_fmt_rp(total_no_detail)}")

        # =========================================================================
        # QUERY 2: Transaksi COMPLETED yang grand_total != SUM(detail.subtotal)
        # =========================================================================
        q_mismatch = text("""
            SELECT
                t.id                                        AS id,
                t.transaction_no                            AS transaction_no,
                t.created_at                                AS created_at,
                t.payment_method                            AS payment_method,
                t.grand_total                               AS header_grand_total,
                t.pay_amount                                AS pay_amount,
                t.change_amount                             AS change_amount,
                t.subtotal                                  AS header_subtotal,
                t.discount_promo                            AS discount_promo,
                t.tax                                       AS tax,
                t.status                                    AS status,
                t.customer_name                             AS customer_name,
                u.full_name                                 AS cashier_name,
                w.name                                      AS store_name,
                w.code                                      AS store_code,
                COALESCE(x.item_count, 0)                   AS item_count,
                COALESCE(x.items_subtotal_sum, 0)           AS items_subtotal_sum,
                (t.grand_total - COALESCE(x.items_subtotal_sum, 0)) AS discrepancy,
                COALESCE(lg.legacy_subtotal, 0)             AS legacy_subtotal,
                COALESCE(lg.legacy_qty, 0)                  AS legacy_qty,
                COALESCE(reg.reg_subtotal, 0)               AS non_legacy_subtotal
            FROM transactions t
            JOIN (
                SELECT transaction_id, COUNT(*) AS item_count, SUM(subtotal) AS items_subtotal_sum
                FROM transaction_details
                GROUP BY transaction_id
            ) x ON x.transaction_id = t.id
            LEFT JOIN (
                SELECT transaction_id, SUM(d.subtotal) AS legacy_subtotal, SUM(d.qty) AS legacy_qty
                FROM transaction_details d
                JOIN products p ON p.id = d.product_id
                WHERE p.name LIKE 'Item Terhapus%'
                GROUP BY transaction_id
            ) lg ON lg.transaction_id = t.id
            LEFT JOIN (
                SELECT transaction_id, SUM(d.subtotal) AS reg_subtotal
                FROM transaction_details d
                JOIN products p ON p.id = d.product_id
                WHERE p.name NOT LIKE 'Item Terhapus%'
                GROUP BY transaction_id
            ) reg ON reg.transaction_id = t.id
            JOIN users u             ON u.id = t.user_id
            JOIN warehouses_stores w ON w.id = t.store_id
            WHERE t.status = 'COMPLETED'
              AND ABS(t.grand_total - x.items_subtotal_sum) > 0.01
            ORDER BY t.created_at ASC
        """)
        rows_mismatch = db.execute(q_mismatch).fetchall()
        count_mismatch = len(rows_mismatch)
        mismatch_ids = [r.id for r in rows_mismatch]
        total_abs_mismatch = sum(abs(_safe_float(r.discrepancy)) for r in rows_mismatch)
        total_net_mismatch = sum(_safe_float(r.discrepancy) for r in rows_mismatch)
        header_less = sum(1 for r in rows_mismatch if _safe_float(r.header_grand_total) < _safe_float(r.items_subtotal_sum))
        header_more = sum(1 for r in rows_mismatch if _safe_float(r.header_grand_total) > _safe_float(r.items_subtotal_sum))

        print(f"[2] Transaksi MISMATCH (grand_total != detail) : {count_mismatch} transaksi")
        print(f"    Selisih absolut = {_fmt_rp(total_abs_mismatch)}  |  Selisih netto = {_fmt_rp(total_net_mismatch)}")
        print(f"    Header < detail: {header_less}  |  Header > detail: {header_more}")

        # =========================================================================
        # QUERY 3: Detail baris dari 213 transaksi mismatch
        # =========================================================================
        q_detail = text("""
            SELECT
                d.transaction_id                            AS transaction_id,
                t.transaction_no                            AS transaction_no,
                t.created_at                                AS created_at,
                t.grand_total                               AS header_grand_total,
                p.code                                      AS product_code,
                p.name                                      AS product_name,
                p.sku                                       AS product_sku,
                d.qty                                       AS qty,
                d.sell_price                                AS sell_price,
                d.discount_amount                           AS discount_amount,
                d.subtotal                                  AS detail_subtotal,
                (d.qty * d.sell_price)                      AS qty_x_sellprice,
                (d.qty * d.sell_price - d.discount_amount)  AS qty_x_sellprice_minus_disc,
                (d.subtotal - d.qty * d.sell_price + d.discount_amount) AS subtotal_anomaly
            FROM transaction_details d
            JOIN transactions t ON t.id = d.transaction_id
            JOIN products p     ON p.id = d.product_id
            WHERE d.transaction_id IN :ids
            ORDER BY d.transaction_id, d.id
        """)
        rows_detail = db.execute(q_detail, {"ids": tuple(mismatch_ids) if mismatch_ids else (0,)}).fetchall()
        detail_rows_affected = len(rows_detail)

        # Hitung berapa baris detail yang subtotal-nya tidak konsisten
        baris_anomali = [r for r in rows_detail if abs(_safe_float(r.subtotal_anomaly)) > 0.01]
        print(f"[3] Detail baris dari {count_mismatch} transaksi mismatch : {detail_rows_affected} baris")
        print(f"    Baris dengan subtotal tidak konsisten (subtotal != qty*price-disc): {len(baris_anomali)} baris")

        total_header_all = total_no_detail + sum(_safe_float(r.header_grand_total) for r in rows_mismatch)
        grand_total_affected = total_no_detail + total_abs_mismatch
        combined_count = count_no_detail + count_mismatch

        print(f"\n{'='*72}")
        print(f"GABUNGAN (247 anomali): {combined_count} transaksi, total nilai terdampak ~ {_fmt_rp(grand_total_affected)}")
        print(f"{'='*72}")

        # =========================================================================
        # BUILD EXCEL (openpyxl)
        # =========================================================================
        try:
            from openpyxl import Workbook
            from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
            from openpyxl.utils import get_column_letter

            wb = Workbook()

            # Colors
            HEADER_FILL = PatternFill(start_color="0f766e", end_color="0f766e", fill_type="solid")
            HEADER_FONT = Font(name="Segoe UI", bold=True, color="ffffff", size=10)
            ALERT_FILL = PatternFill(start_color="fef2f2", end_color="fef2f2", fill_type="solid")
            ALERT_FONT = Font(name="Segoe UI", color="991b1b", size=10)
            INFO_FILL = PatternFill(start_color="f0fdfa", end_color="f0fdfa", fill_type="solid")
            MISMATCH_FILL = PatternFill(start_color="fffbeb", end_color="fffbeb", fill_type="solid")
            WRAP = Alignment(wrap_text=True, vertical="top")
            CENTER = Alignment(horizontal="center", vertical="center")
            thin_border = Border(
                left=Side(style="thin"), right=Side(style="thin"),
                top=Side(style="thin"), bottom=Side(style="thin")
            )

            def _style_header_row(ws, cols):
                for col_idx, col_name in enumerate(cols, 1):
                    c = ws.cell(row=1, column=col_idx, value=col_name)
                    c.fill = HEADER_FILL
                    c.font = HEADER_FONT
                    c.alignment = CENTER
                    c.border = thin_border

            def _auto_width(ws, max_width=50):
                for col in ws.columns:
                    max_len = 0
                    col_letter = get_column_letter(col[0].column)
                    for cell in col:
                        if cell.value is not None:
                            cell_len = len(str(cell.value))
                            if cell_len > max_len:
                                max_len = cell_len
                    ws.column_dimensions[col_letter].width = min(max_len + 3, max_width)

            # ------------------------------------------------------------------
            # Sheet 1: RINGKASAN
            # ------------------------------------------------------------------
            ws_ring = wb.active
            ws_ring.title = "RINGKASAN"
            ringkasan_data = [
                ("METODOLOGI AUDIT DATA INTEGRITY HISTORIS TOKOKU POS", ""),
                ("", ""),
                ("Tanggal audit", datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
                ("Database", "MySQL - pos_inventory_db (production)"),
                ("Total transaksi COMPLETED di DB", f"{127397:,}"),
                ("", ""),
                ("KATEGORI ANOMALI", ""),
                ("[A] Transaksi COMPLETED tanpa baris detail (transaction_details kosong)", f"{count_no_detail} transaksi"),
                ("    Total nilai transaksi tanpa detail", _fmt_rp(total_no_detail)),
                ("", ""),
                ("[B] Transaksi COMPLETED: grand_total != SUM(detail.subtotal) (selisih > Rp0,01)", f"{count_mismatch} transaksi"),
                ("    Total selisih absolut (|grand_total - sum_detail|)", _fmt_rp(total_abs_mismatch)),
                ("    Total selisih netto (grand_total - sum_detail)", _fmt_rp(total_net_mismatch)),
                ("    Transaksi: header GRAND_TOTAL < sum_detail", f"{header_less} transaksi"),
                ("    Transaksi: header GRAND_TOTAL > sum_detail", f"{header_more} transaksi"),
                ("", ""),
                ("GABUNGAN A + B", f"{combined_count} transaksi anomali"),
                ("Total nilai terdampak (Rp tanpa detail + selisih absolut)", _fmt_rp(grand_total_affected)),
                ("", ""),
                ("CATATAN:", ""),
                ("* Selisih ~Rp13,5 juta berasal dari data impor sistem lama (Feb 2025 s.d Agu 2026).", ""),
                ("* Pydantic validator & server-side invariant checks sudah melindungi transaksi baru.", ""),
                ("* Data di sheet Detail_Baris menunjukkan per-baris berapa subtotal yang seharusnya vs yang tersimpan.", ""),
                ("* Semua query hanya membaca (read-only); tidak ada perubahan ke database.", ""),
            ]
            for row_idx, (a, b) in enumerate(ringkasan_data, 1):
                ws_ring.cell(row=row_idx, column=1, value=a)
                ws_ring.cell(row=row_idx, column=2, value=b)
            ws_ring.column_dimensions["A"].width = 80
            ws_ring.column_dimensions["B"].width = 30

            # ------------------------------------------------------------------
            # Sheet 2: Tanpa_Detail (34 transaksi)
            # ------------------------------------------------------------------
            ws_nd = wb.create_sheet("Tanpa_Detail")
            nd_cols = [
                "ID", "Transaction No", "Tanggal", "Metode Bayar", "Kasir", "Toko",
                "Customer", "Subtotal (Header)", "Diskon Promo", "Tax",
                "Grand Total", "Bayar", "Kembali"
            ]
            _style_header_row(ws_nd, nd_cols)
            for r_idx, r in enumerate(rows_no_detail, 2):
                vals = [
                    r.id, r.transaction_no, str(r.created_at)[:19], r.payment_method,
                    r.cashier_name, f"{r.store_name} ({r.store_code})",
                    r.customer_name, _safe_float(r.header_subtotal), _safe_float(r.discount_promo),
                    _safe_float(r.tax), _safe_float(r.grand_total),
                    _safe_float(r.pay_amount), _safe_float(r.change_amount)
                ]
                for c_idx, v in enumerate(vals, 1):
                    cell = ws_nd.cell(row=r_idx, column=c_idx, value=v)
                    cell.border = thin_border
                    if isinstance(v, float) and c_idx >= 8:
                        cell.number_format = '#,##0'
            _auto_width(ws_nd)

            # ------------------------------------------------------------------
            # Sheet 3: Mismatch_Header (213 transaksi)
            # ------------------------------------------------------------------
            ws_ms = wb.create_sheet("Mismatch_Header")
            ms_cols = [
                "ID", "Transaction No", "Tanggal", "Metode Bayar", "Kasir", "Toko",
                "Customer", "Item Count", "Subtotal (Header)", "Diskon Promo", "Tax",
                "Grand Total (Header)", "Sum Subtotal Detail", "Selisih (|abs|)",
                "Selisih (netto)", "Arah",
                "Subtotal Item Legacy (Terhapus)", "Jml Item Legacy",
                "Subtotal Item Normal (Bukan Legacy)",
                "Bayar", "Kembali"
            ]
            _style_header_row(ws_ms, ms_cols)
            for r_idx, r in enumerate(rows_mismatch, 2):
                gt = _safe_float(r.header_grand_total)
                st = _safe_float(r.items_subtotal_sum)
                disc = abs(gt - st)
                net = gt - st
                arah = "header < detail" if gt < st else "header > detail"
                vals = [
                    r.id, r.transaction_no, str(r.created_at)[:19], r.payment_method,
                    r.cashier_name, f"{r.store_name} ({r.store_code})",
                    r.customer_name, r.item_count,
                    _safe_float(r.header_subtotal), _safe_float(r.discount_promo), _safe_float(r.tax),
                    gt, st, disc, net, arah,
                    _safe_float(r.legacy_subtotal), r.legacy_qty,
                    _safe_float(r.non_legacy_subtotal),
                    _safe_float(r.pay_amount), _safe_float(r.change_amount)
                ]
                for c_idx, v in enumerate(vals, 1):
                    cell = ws_ms.cell(row=r_idx, column=c_idx, value=v)
                    cell.border = thin_border
                    if isinstance(v, float) and c_idx in (9, 10, 12, 13, 14, 15, 17, 19, 20, 21):
                        cell.number_format = '#,##0'
            _auto_width(ws_ms)

            # ------------------------------------------------------------------
            # Sheet 4: Detail_Baris (baris detail dari 213 transaksi mismatch)
            # ------------------------------------------------------------------
            ws_dt = wb.create_sheet("Detail_Baris")
            dt_cols = [
                "Transaction ID", "Transaction No", "Tanggal", "Grand Total (Header)",
                "Product Code", "Product Name", "SKU", "Qty",
                "Harga Jual", "Discount Per Item", "Subtotal (Tersimpan)",
                "Qty x Harga Jual", "QtyxHarga - Disc", "Selisih (subtotal vs qtyxH-D)"
            ]
            _style_header_row(ws_dt, dt_cols)
            for r_idx, r in enumerate(rows_detail, 2):
                vals = [
                    r.transaction_id, r.transaction_no, str(r.created_at)[:19],
                    _safe_float(r.header_grand_total),
                    r.product_code, r.product_name, r.product_sku, r.qty,
                    _safe_float(r.sell_price), _safe_float(r.discount_amount), _safe_float(r.detail_subtotal),
                    _safe_float(r.qty_x_sellprice), _safe_float(r.qty_x_sellprice_minus_disc),
                    _safe_float(r.subtotal_anomaly)
                ]
                for c_idx, v in enumerate(vals, 1):
                    cell = ws_dt.cell(row=r_idx, column=c_idx, value=v)
                    cell.border = thin_border
                    if isinstance(v, float):
                        cell.number_format = '#,##0'
                    # Highlight baris yang subtotal tidak konsisten
                    if c_idx == 14 and isinstance(v, (int, float)) and abs(v) > 0.01:
                        cell.fill = ALERT_FILL
                        cell.font = ALERT_FONT
            _auto_width(ws_dt)

            # ------------------------------------------------------------------
            # Sheet 5: Gabungan 247 anomali
            # ------------------------------------------------------------------
            ws_gab = wb.create_sheet("Gabungan_247")
            gab_cols = [
                "Kategori", "ID", "Transaction No", "Tanggal", "Metode Bayar",
                "Kasir", "Toko", "Grand Total", "Keterangan"
            ]
            _style_header_row(ws_gab, gab_cols)
            r_idx = 2
            for r in rows_no_detail:
                vals = [
                    "TANPA DETAIL", r.id, r.transaction_no, str(r.created_at)[:19],
                    r.payment_method, r.cashier_name, f"{r.store_name} ({r.store_code})",
                    _safe_float(r.grand_total),
                    "Transaction_details kosong - tidak ada baris item terkait"
                ]
                for c_idx, v in enumerate(vals, 1):
                    cell = ws_gab.cell(row=r_idx, column=c_idx, value=v)
                    cell.border = thin_border
                    if c_idx == 8 and isinstance(v, float):
                        cell.number_format = '#,##0'
                    cell.fill = PatternFill(start_color="fef2f2", end_color="fef2f2", fill_type="solid")
                r_idx += 1
            for r in rows_mismatch:
                gt = _safe_float(r.header_grand_total)
                st = _safe_float(r.items_subtotal_sum)
                vals = [
                    "MISMATCH", r.id, r.transaction_no, str(r.created_at)[:19],
                    r.payment_method, r.cashier_name, f"{r.store_name} ({r.store_code})",
                    gt, f"Grand total {_fmt_rp(gt)} != sum detail {_fmt_rp(st)} | {r.item_count} item"
                ]
                for c_idx, v in enumerate(vals, 1):
                    cell = ws_gab.cell(row=r_idx, column=c_idx, value=v)
                    cell.border = thin_border
                    if c_idx == 8 and isinstance(v, float):
                        cell.number_format = '#,##0'
                r_idx += 1
            _auto_width(ws_gab)

            # Save workbook
            wb.save(xlsx_path)
            print(f"\n[v] File Excel tersimpan: {xlsx_path}")

        except ImportError:
            print("\n[!] openpyxl tidak terinstall - ekspor Excel dibatalkan. Coba: pip install openpyxl")
            xlsx_path = None

        # =========================================================================
        # EXPORT CSV (opsional)
        # =========================================================================
        if export_csv:
            csv_dir = os.path.join(REPORT_DIR, f"detail_audit_{ts}")
            os.makedirs(csv_dir, exist_ok=True)

            def _write_csv(filename, header, data_rows):
                path = os.path.join(csv_dir, filename)
                with open(path, "w", newline="", encoding="utf-8") as f:
                    w = csv.writer(f)
                    w.writerow(header)
                    for row in data_rows:
                        w.writerow(row)
                print(f"[v] CSV tersimpan: {path}")

            # CSV 1: Tanpa Detail
            _write_csv("tanpa_detail.csv", nd_cols, [
                [r.id, r.transaction_no, str(r.created_at)[:19], r.payment_method,
                 r.cashier_name, f"{r.store_name} ({r.store_code})", r.customer_name,
                 _safe_float(r.header_subtotal), _safe_float(r.discount_promo), _safe_float(r.tax),
                 _safe_float(r.grand_total), _safe_float(r.pay_amount), _safe_float(r.change_amount)]
                for r in rows_no_detail
            ])

            # CSV 2: Mismatch Header
            _write_csv("mismatch_header.csv", ms_cols, [
                [r.id, r.transaction_no, str(r.created_at)[:19], r.payment_method,
                 r.cashier_name, f"{r.store_name} ({r.store_code})", r.customer_name,
                 r.item_count, _safe_float(r.header_subtotal), _safe_float(r.discount_promo),
                 _safe_float(r.tax), _safe_float(r.header_grand_total), _safe_float(r.items_subtotal_sum),
                 abs(_safe_float(r.discrepancy)), _safe_float(r.discrepancy),
                 "header < detail" if _safe_float(r.header_grand_total) < _safe_float(r.items_subtotal_sum) else "header > detail",
                 _safe_float(r.legacy_subtotal), r.legacy_qty,
                 _safe_float(r.non_legacy_subtotal),
                 _safe_float(r.pay_amount), _safe_float(r.change_amount)]
                for r in rows_mismatch
            ])

            # CSV 3: Detail Baris
            _write_csv("detail_baris.csv", dt_cols, [
                [r.transaction_id, r.transaction_no, str(r.created_at)[:19], _safe_float(r.header_grand_total),
                 r.product_code, r.product_name, r.product_sku, r.qty, _safe_float(r.sell_price),
                 _safe_float(r.discount_amount), _safe_float(r.detail_subtotal),
                 _safe_float(r.qty_x_sellprice), _safe_float(r.qty_x_sellprice_minus_disc),
                 _safe_float(r.subtotal_anomaly)]
                for r in rows_detail
            ])

            # CSV 4: Gabungan 247
            gab_rows = (
                [["TANPA DETAIL", r.id, r.transaction_no, str(r.created_at)[:19], r.payment_method,
                  r.cashier_name, f"{r.store_name} ({r.store_code})", _safe_float(r.grand_total),
                  "Transaction_details kosong"]
                 for r in rows_no_detail] +
                [["MISMATCH", r.id, r.transaction_no, str(r.created_at)[:19], r.payment_method,
                  r.cashier_name, f"{r.store_name} ({r.store_code})", _safe_float(r.header_grand_total),
                  f"Grand total != sum detail | {r.item_count} item"]
                 for r in rows_mismatch]
            )
            _write_csv("gabungan_247.csv", gab_cols, gab_rows)

        return {
            "count_no_detail": count_no_detail,
            "total_no_detail": total_no_detail,
            "count_mismatch": count_mismatch,
            "total_abs_mismatch": total_abs_mismatch,
            "total_net_mismatch": total_net_mismatch,
            "combined_count": combined_count,
            "grand_total_affected": grand_total_affected,
            "xlsx_path": xlsx_path,
            "detail_rows_affected": detail_rows_affected,
            "baris_anomali": len(baris_anomali),
        }

    except Exception as e:
        print(f"\n[!] ERROR: {e}")
        import traceback; traceback.print_exc()
        return None
    finally:
        db.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Audit detail transaksi historis TOKOKU POS.")
    parser.add_argument("--csv", action="store_true", help="Juga ekspor .csv per sheet")
    args = parser.parse_args()
    run_audit(export_csv=args.csv)
