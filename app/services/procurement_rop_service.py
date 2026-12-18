from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, timedelta
from decimal import Decimal
import logging
import math
import os
import re
import tempfile
from typing import Any, Dict, List, Optional
import uuid

from sqlalchemy import and_, case, func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import (
    PRStatusEnum,
    POStatusEnum,
    PaymentTermEnum,
    Product,
    ProductStock,
    PurchaseOrder,
    PurchaseOrderDetail,
    PurchaseRequest,
    PurchaseRequestDetail,
    SalesReturn,
    SalesReturnDetail,
    Supplier,
    Transaction,
    TransactionDetail,
    WarehouseStore,
)
from app.services.document_number_service import generate_procurement_number
from app.utils.money import quantize_money
from app.utils.timezone import get_now_wib_naive, get_today_wib

from app.utils.spreadsheet import sanitize_spreadsheet_cell

logger = logging.getLogger(__name__)


def _sanitize_excel_cell(val: Any) -> Any:
    return sanitize_spreadsheet_cell(val)


def normalize_rop_window_days(days: Optional[int]) -> int:
    return 14 if int(days or 30) == 14 else 30


def compute_product_rop_metrics(
    *,
    total_stock: float,
    sold_qty: float,
    returned_qty: float = 0.0,
    window_days: int = 30,
    prod_lead_time_days: Optional[int] = None,
    supplier_lead_time_days: Optional[int] = None,
    safety_stock_days: Optional[int] = None,
    target_coverage_days: Optional[int] = None,
    min_warehouse_stock: Optional[int] = None,
    max_warehouse_stock: Optional[int] = None,
    max_display_stock: Optional[int] = None,
    order_fraction: Optional[int] = None,
    min_order_qty: Optional[int] = None,
    on_order_qty: float = 0.0,
) -> Dict[str, Any]:
    """Single source of truth kalkulasi ADS (moving average 14/30h), ROP dinamis, dan saran qty."""
    win_days = normalize_rop_window_days(window_days)
    net_sold = max(0.0, float(sold_qty or 0.0) - float(returned_qty or 0.0))
    ads = round(net_sold / float(win_days), 2)

    effective_lead = (
        int(prod_lead_time_days)
        if (prod_lead_time_days is not None and int(prod_lead_time_days) > 0)
        else int(supplier_lead_time_days or 3)
    )
    safety_days = max(1, int(safety_stock_days or 3))
    coverage_days = max(1, int(target_coverage_days or 14))

    min_wh = int(min_warehouse_stock if min_warehouse_stock is not None else 10)
    max_wh = int(max_warehouse_stock if max_warehouse_stock is not None else 100)
    max_disp = int(max_display_stock if max_display_stock is not None else 50)
    static_max = max_wh + max_disp
    frac = max(1, int(order_fraction or 1))
    moq = max(1, int(min_order_qty or 1))

    if ads > 0:
        lead_demand = ads * effective_lead
        safety_stk = ads * safety_days
        dyn_min = max(int(math.ceil(lead_demand + safety_stk)), min_wh)
        dyn_max = max(int(math.ceil((ads * coverage_days) + safety_stk)), static_max)
    else:
        dyn_min = min_wh
        dyn_max = static_max

    soh = float(total_stock or 0.0)
    deficit_soh = max(0.0, float(dyn_max) - soh)
    if soh <= dyn_min:
        legacy_suggested = max(int(math.ceil(deficit_soh / frac) * frac), moq) if deficit_soh > 0 else moq
    elif deficit_soh > 0:
        legacy_suggested = int(math.ceil(deficit_soh / frac) * frac)
    else:
        legacy_suggested = 0

    on_order = max(0.0, float(on_order_qty or 0.0))
    effective_stock = round(soh + on_order, 3)
    is_critical = effective_stock <= float(dyn_min)
    if is_critical:
        deficit_net = max(0.0, float(dyn_max) - effective_stock)
        rounded = int(math.ceil(deficit_net / frac) * frac) if deficit_net > 0 else 0
        auto_order_qty = max(rounded, moq)
    else:
        auto_order_qty = 0

    return {
        "window_days": win_days,
        "avg_daily_sales": ads,
        "effective_lead_time_days": effective_lead,
        "safety_stock_days": safety_days,
        "target_coverage_days": coverage_days,
        "dynamic_min_stock": dyn_min,
        "dynamic_max_stock": dyn_max,
        "static_max_stock": static_max,
        "order_fraction": frac,
        "min_order_qty": moq,
        "suggested_order_qty": legacy_suggested,
        "on_order_qty": round(on_order, 3),
        "effective_stock": effective_stock,
        "is_critical": is_critical,
        "auto_order_qty": auto_order_qty,
    }


def build_net_sales_subqueries(db: Session, store_id: Optional[int], window_days: int):
    cutoff_dt = get_now_wib_naive() - timedelta(days=normalize_rop_window_days(window_days))

    sales_q = (
        db.query(
            TransactionDetail.product_id.label("product_id"),
            func.coalesce(func.sum(TransactionDetail.qty), 0).label("sold_qty"),
        )
        .join(Transaction, Transaction.id == TransactionDetail.transaction_id)
        .filter(Transaction.created_at >= cutoff_dt, Transaction.status != "VOID")
    )
    ret_q = (
        db.query(
            SalesReturnDetail.product_id.label("product_id"),
            func.coalesce(func.sum(SalesReturnDetail.return_qty), 0).label("ret_qty"),
        )
        .join(SalesReturn, SalesReturn.id == SalesReturnDetail.return_id)
        .filter(SalesReturn.created_at >= cutoff_dt, SalesReturn.status != "CANCELLED")
    )
    if store_id:
        sales_q = sales_q.filter(Transaction.store_id == store_id)
        ret_q = ret_q.filter(SalesReturn.store_id == store_id)

    return (
        sales_q.group_by(TransactionDetail.product_id).subquery(),
        ret_q.group_by(SalesReturnDetail.product_id).subquery(),
    )


def _build_on_order_subqueries(db: Session, store_id: int):
    rem_expr = case(
        (
            PurchaseOrderDetail.ordered_qty > func.coalesce(PurchaseOrderDetail.received_qty, 0),
            PurchaseOrderDetail.ordered_qty - func.coalesce(PurchaseOrderDetail.received_qty, 0),
        ),
        else_=0,
    )
    po_sub = (
        db.query(
            PurchaseOrderDetail.product_id.label("product_id"),
            func.coalesce(func.sum(rem_expr), 0).label("po_qty"),
        )
        .join(PurchaseOrder, PurchaseOrder.id == PurchaseOrderDetail.po_id)
        .filter(
            PurchaseOrder.store_id == store_id,
            PurchaseOrder.status.in_([POStatusEnum.DRAFT, POStatusEnum.ORDERED, POStatusEnum.PARTIAL_RECEIVED]),
        )
        .group_by(PurchaseOrderDetail.product_id)
        .subquery()
    )

    pr_qty_expr = case(
        (func.coalesce(PurchaseRequestDetail.approved_qty, 0) > 0, PurchaseRequestDetail.approved_qty),
        else_=PurchaseRequestDetail.requested_qty,
    )
    pr_sub = (
        db.query(
            PurchaseRequestDetail.product_id.label("product_id"),
            func.coalesce(func.sum(pr_qty_expr), 0).label("pr_qty"),
        )
        .join(PurchaseRequest, PurchaseRequest.id == PurchaseRequestDetail.request_id)
        .filter(
            PurchaseRequest.store_id == store_id,
            PurchaseRequest.status == PRStatusEnum.APPROVED,
        )
        .group_by(PurchaseRequestDetail.product_id)
        .subquery()
    )
    return po_sub, pr_sub


def _resolve_server_draft_po_dir(target_date: date) -> str:
    proj_root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
    year_str = f"{target_date.year:04d}"
    month_str = f"{target_date.month:02d}"
    candidate = os.path.join(proj_root, "draft_po", year_str, month_str)
    try:
        os.makedirs(candidate, exist_ok=True)
        probe = os.path.join(candidate, ".perm_test")
        with open(probe, "w", encoding="utf-8") as fh:
            fh.write("")
        os.remove(probe)
        return candidate
    except Exception:
        base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
        fallback = os.path.join(base, ".tokoku", "draft_po", year_str, month_str)
        try:
            os.makedirs(fallback, exist_ok=True, **({} if os.name == "nt" else {"mode": 0o700}))
            return fallback
        except Exception:
            return tempfile.mkdtemp(prefix="tokoku_draft_po_")


def export_draft_po_workbook(
    draft_pos: List[Dict[str, Any]],
    skipped_no_supplier: List[Dict[str, Any]],
    store_code: str,
    target_date: date,
    window_days: int,
    target_dir: Optional[str] = None,
) -> Optional[str]:
    """Menulis file Excel standar <KONSTANTA>_<STORE>_<DDMMYY>.xlsx (best-effort)."""
    try:
        import openpyxl
        from openpyxl.styles import Font, PatternFill
        from openpyxl.utils import get_column_letter
    except ImportError:
        logger.warning("[AUTO-PO] Modul openpyxl tidak tersedia, file XLSX tidak dibuat.")
        return None

    clean_code = re.sub(r"[^A-Za-z0-9_-]", "", str(store_code or "STORE").upper()) or "STORE"
    filename = f"DRAFT_PO_{clean_code}_{target_date:%d%m%y}.xlsx"
    out_dir = target_dir or _resolve_server_draft_po_dir(target_date)
    os.makedirs(out_dir, exist_ok=True)
    filepath = os.path.join(out_dir, filename)

    wb = openpyxl.Workbook()
    ws_sum = wb.active
    ws_sum.title = "Ringkasan Draft PO"

    bold_font = Font(name="Segoe UI", size=10, bold=True, color="FFFFFF")
    title_font = Font(name="Segoe UI", size=12, bold=True, color="0F172A")
    hdr_fill = PatternFill(start_color="0F766E", end_color="0F766E", fill_type="solid")

    ws_sum["A1"] = f"DRAF PURCHASE ORDER OTOMATIS (SMART ROP {window_days} HARI)"
    ws_sum["A1"].font = title_font
    ws_sum["A2"] = f"Cabang: {clean_code} | Tanggal: {target_date:%d-%m-%Y} | Dibuat: {get_now_wib_naive():%d-%m-%Y %H:%M} WIB"

    sum_headers = [
        "No. PO", "Penanda", "Tanggal", "Kode Supplier", "Nama Supplier",
        "Lead Time (Hari)", "Termin", "Jatuh Tempo", "Jumlah SKU", "Total Qty",
        "Subtotal (Rp)", "PPN (Rp)", "Grand Total (Rp)"
    ]
    ws_sum.append([])
    ws_sum.append(sum_headers)
    for col_idx in range(1, len(sum_headers) + 1):
        c = ws_sum.cell(row=4, column=col_idx)
        c.font = bold_font
        c.fill = hdr_fill

    for po in draft_pos:
        ws_sum.append([
            _sanitize_excel_cell(po["po_no"]),
            "AUTO-EOD" if po.get("is_eod") else "AUTO-ROP",
            po["order_date"],
            _sanitize_excel_cell(po.get("supplier_code") or "-"),
            _sanitize_excel_cell(po["supplier_name"]),
            po.get("lead_time_days", 3),
            po["payment_term"],
            po.get("payment_due_date") or "-",
            po["items_count"],
            po["total_qty"],
            po["subtotal"],
            po["tax_amount"],
            po["grand_total"],
        ])

    ws_det = wb.create_sheet(title="Detail Item ROP")
    det_headers = [
        "No. PO", "Nama Supplier", "SKU", "Barcode", "Nama Produk", "Satuan",
        "Stok Fisik", "On-Order", "Stok Efektif", f"ADS ({window_days}h)",
        "Lead Time", "ROP (Min)", "Target Max", "Qty Rekomendasi", "Harga Beli", "Subtotal"
    ]
    ws_det.append(det_headers)
    for col_idx in range(1, len(det_headers) + 1):
        c = ws_det.cell(row=1, column=col_idx)
        c.font = bold_font
        c.fill = hdr_fill

    for po in draft_pos:
        for it in po.get("items", []):
            ws_det.append([
                _sanitize_excel_cell(po["po_no"]),
                _sanitize_excel_cell(po["supplier_name"]),
                _sanitize_excel_cell(it["sku"]),
                _sanitize_excel_cell(it["barcode"]),
                _sanitize_excel_cell(it["product_name"]),
                _sanitize_excel_cell(it["unit"]),
                it["stock_on_hand"],
                it["on_order_qty"],
                it["effective_stock"],
                it["avg_daily_sales"],
                it["lead_time_days"],
                it["dynamic_min_stock"],
                it["dynamic_max_stock"],
                it["ordered_qty"],
                it["buy_price"],
                it["subtotal"],
            ])

    if skipped_no_supplier:
        ws_skip = wb.create_sheet(title="Tanpa Supplier")
        skip_headers = ["SKU", "Barcode", "Nama Produk", "Stok Efektif", "ROP Min", "Saran Beli", "Alasan"]
        ws_skip.append(skip_headers)
        for col_idx in range(1, len(skip_headers) + 1):
            c = ws_skip.cell(row=1, column=col_idx)
            c.font = bold_font
            c.fill = hdr_fill
        for sk in skipped_no_supplier:
            ws_skip.append([
                _sanitize_excel_cell(sk["sku"]),
                _sanitize_excel_cell(sk["barcode"]),
                _sanitize_excel_cell(sk["product_name"]),
                sk["effective_stock"],
                sk["dynamic_min_stock"],
                sk["auto_order_qty"],
                _sanitize_excel_cell(sk["reason"]),
            ])

    for ws in wb.worksheets:
        for col_idx, col_cells in enumerate(ws.columns, start=1):
            max_len = max((len(str(cell.value or "")) for cell in col_cells), default=10)
            ws.column_dimensions[get_column_letter(col_idx)].width = min(max(max_len + 3, 12), 42)

    try:
        wb.save(filepath)
        return filepath
    except Exception as exc:
        logger.warning(f"[AUTO-PO] Gagal menyimpan arsip XLSX {filepath}: {exc}")
        return None


def generate_auto_draft_pos_for_store(
    db: Session,
    store_id: int,
    user_id: int,
    target_date: Optional[date] = None,
    is_eod: bool = False,
    export_xlsx: bool = True,
    window_days: Optional[int] = None,
) -> Dict[str, Any]:
    """
    Menghitung SKU kritis (stok fisik + on-order <= ROP dinamis) berbasis moving average 14/30 hari,
    mengelompokkan per supplier utama, membuat PO berstatus DRAFT (is_auto_generated=True), dan menulis XLSX.
    """
    from app.routers.procurement_router import calculate_procurement_tax

    store = db.query(WarehouseStore).filter(WarehouseStore.id == store_id).first()
    if not store:
        raise ValueError(f"Toko/Cabang ID #{store_id} tidak ditemukan")
    store_code_val = store.code

    eff_window = normalize_rop_window_days(
        window_days if window_days is not None else getattr(store, "rop_window_days", 30)
    )
    op_date = target_date or get_today_wib()

    sales_sub, ret_sub = build_net_sales_subqueries(db, store_id=store_id, window_days=eff_window)
    po_sub, pr_sub = _build_on_order_subqueries(db, store_id=store_id)

    stock_sub = (
        db.query(
            ProductStock.product_id.label("product_id"),
            func.coalesce(func.sum(ProductStock.stock_qty), 0).label("stock_qty"),
        )
        .filter(ProductStock.warehouse_store_id == store_id)
        .group_by(ProductStock.product_id)
        .subquery()
    )

    rows = (
        db.query(
            Product.id,
            Product.code,
            Product.sku,
            Product.barcode,
            Product.name,
            Product.unit,
            Product.buy_price,
            Product.supplier_id,
            Product.min_warehouse_stock,
            Product.max_warehouse_stock,
            Product.max_display_stock,
            Product.order_fraction,
            Product.min_order_qty,
            Product.lead_time_days,
            Product.safety_stock_days,
            Product.target_coverage_days,
            Supplier.code.label("supplier_code"),
            Supplier.name.label("supplier_name"),
            Supplier.lead_time_days.label("supplier_lead_time_days"),
            Supplier.payment_terms_days.label("supplier_payment_terms_days"),
            Supplier.is_active.label("supplier_is_active"),
            func.coalesce(stock_sub.c.stock_qty, 0).label("stock_qty"),
            func.coalesce(sales_sub.c.sold_qty, 0).label("sold_qty"),
            func.coalesce(ret_sub.c.ret_qty, 0).label("ret_qty"),
            func.coalesce(po_sub.c.po_qty, 0).label("po_onorder_qty"),
            func.coalesce(pr_sub.c.pr_qty, 0).label("pr_onorder_qty"),
        )
        .outerjoin(Supplier, Supplier.id == Product.supplier_id)
        .outerjoin(stock_sub, stock_sub.c.product_id == Product.id)
        .outerjoin(sales_sub, sales_sub.c.product_id == Product.id)
        .outerjoin(ret_sub, ret_sub.c.product_id == Product.id)
        .outerjoin(po_sub, po_sub.c.product_id == Product.id)
        .outerjoin(pr_sub, pr_sub.c.product_id == Product.id)
        .filter(Product.is_active == True)
        .order_by(Product.id.asc())
        .yield_per(1000)
    )

    grouped_items: Dict[int, List[Dict[str, Any]]] = defaultdict(list)
    supplier_meta: Dict[int, Dict[str, Any]] = {}
    skipped_no_supplier: List[Dict[str, Any]] = []

    for r in rows:
        on_order = float(r.po_onorder_qty or 0) + float(r.pr_onorder_qty or 0)
        metrics = compute_product_rop_metrics(
            total_stock=float(r.stock_qty or 0),
            sold_qty=float(r.sold_qty or 0),
            returned_qty=float(r.ret_qty or 0),
            window_days=eff_window,
            prod_lead_time_days=r.lead_time_days,
            supplier_lead_time_days=r.supplier_lead_time_days,
            safety_stock_days=r.safety_stock_days,
            target_coverage_days=r.target_coverage_days,
            min_warehouse_stock=r.min_warehouse_stock,
            max_warehouse_stock=r.max_warehouse_stock,
            max_display_stock=r.max_display_stock,
            order_fraction=r.order_fraction,
            min_order_qty=r.min_order_qty,
            on_order_qty=on_order,
        )
        if not metrics["is_critical"] or metrics["auto_order_qty"] <= 0:
            continue

        item_payload = {
            "product_id": r.id,
            "sku": r.sku or r.code or f"{r.id:08d}",
            "barcode": r.barcode or "-",
            "product_name": r.name,
            "unit": r.unit or "PCS",
            "buy_price": float(r.buy_price or 0.0),
            "stock_on_hand": round(float(r.stock_qty or 0.0), 3),
            "on_order_qty": metrics["on_order_qty"],
            "effective_stock": metrics["effective_stock"],
            "avg_daily_sales": metrics["avg_daily_sales"],
            "lead_time_days": metrics["effective_lead_time_days"],
            "dynamic_min_stock": metrics["dynamic_min_stock"],
            "dynamic_max_stock": metrics["dynamic_max_stock"],
            "auto_order_qty": metrics["auto_order_qty"],
        }

        if not r.supplier_id or r.supplier_is_active is False:
            skipped_no_supplier.append({
                **item_payload,
                "reason": "Supplier utama nonaktif" if r.supplier_id else "Supplier utama belum diisi",
            })
            continue

        grouped_items[int(r.supplier_id)].append(item_payload)
        if int(r.supplier_id) not in supplier_meta:
            supplier_meta[int(r.supplier_id)] = {
                "code": r.supplier_code or "-",
                "name": r.supplier_name or f"Supplier #{r.supplier_id}",
                "lead_time_days": int(r.supplier_lead_time_days or 3),
                "payment_terms_days": int(r.supplier_payment_terms_days or 0),
            }

    created_pos_summary: List[Dict[str, Any]] = []
    source_tag = "AUTO-EOD" if is_eod else "AUTO-ROP"
    if grouped_items:
        # Kunci WarehouseStore hanya saat menulis Draft PO agar scan 100k SKU read-only tidak menahan kasir
        db.query(WarehouseStore.id).filter(WarehouseStore.id == store_id).with_for_update().first()

    for supp_id in sorted(grouped_items.keys()):
        items_for_supp = grouped_items[supp_id]
        s_meta = supplier_meta[supp_id]
        if is_eod:
            idem_key = f"AUTO-PO-EOD-{store_id}-{supp_id}-{op_date:%Y%m%d}"
            if db.query(PurchaseOrder.id).filter(PurchaseOrder.idempotency_key == idem_key).first():
                continue
        else:
            idem_key = f"AUTO-PO-{store_id}-{supp_id}-{uuid.uuid4().hex[:20]}"

        calc = calculate_procurement_tax(
            db=db,
            supplier_id=supp_id,
            items=[{"product_id": it["product_id"], "qty": it["auto_order_qty"], "buy_price": it["buy_price"]} for it in items_for_supp],
            requested_tax_percent=None,
            default_to_settings=True,
        )
        max_lead = max(it["lead_time_days"] for it in items_for_supp)
        exp_date = op_date + timedelta(days=max_lead)
        term_days = s_meta["payment_terms_days"]
        p_term = PaymentTermEnum.TEMPO if term_days > 0 else PaymentTermEnum.CASH
        due_date = (op_date + timedelta(days=term_days)) if p_term == PaymentTermEnum.TEMPO else None

        po_obj = None
        for attempt in range(3):
            sp = db.begin_nested()
            try:
                po_no = generate_procurement_number(db, "PO", date_obj=op_date, store_id=store_id, with_salt=(attempt > 0))
                po_obj = PurchaseOrder(
                    po_no=po_no,
                    idempotency_key=idem_key,
                    store_id=store_id,
                    supplier_id=supp_id,
                    user_id=user_id,
                    order_date=op_date,
                    expected_delivery_date=exp_date,
                    payment_term=p_term,
                    payment_due_date=due_date,
                    subtotal=calc["subtotal"],
                    tax_percent=calc["tax_percent"],
                    dpp=calc["dpp"],
                    tax_amount=calc["tax_amount"],
                    grand_total=calc["grand_total"],
                    status=POStatusEnum.DRAFT,
                    is_auto_generated=True,
                    notes=f"[{source_tag} {eff_window}H] Draf PO otomatis berdasarkan ROP stok kritis ({len(items_for_supp)} SKU).",
                )
                db.add(po_obj)
                db.flush()

                tax_by_pid = {it_c["product_id"]: it_c for it_c in calc["items"]}
                det_rows = []
                for it in items_for_supp:
                    c_it = tax_by_pid.get(it["product_id"], {})
                    b_p = float(c_it.get("buy_price", it["buy_price"]))
                    sub_v = float(c_it.get("subtotal", quantize_money(Decimal(str(it["auto_order_qty"])) * Decimal(str(b_p)))))
                    db.add(PurchaseOrderDetail(
                        po_id=po_obj.id,
                        product_id=it["product_id"],
                        ordered_qty=it["auto_order_qty"],
                        received_qty=0.0,
                        buy_price=b_p,
                        subtotal=sub_v,
                        tax_amount=float(c_it.get("tax_amount", 0.0)),
                    ))
                    det_rows.append({**it, "ordered_qty": it["auto_order_qty"], "buy_price": b_p, "subtotal": sub_v})
                db.flush()
                sp.commit()

                created_pos_summary.append({
                    "id": po_obj.id,
                    "po_no": po_obj.po_no,
                    "store_id": store_id,
                    "supplier_id": supp_id,
                    "supplier_code": s_meta["code"],
                    "supplier_name": s_meta["name"],
                    "lead_time_days": max_lead,
                    "order_date": str(op_date),
                    "expected_delivery_date": str(exp_date),
                    "payment_term": p_term.value,
                    "payment_due_date": str(due_date) if due_date else "-",
                    "is_eod": is_eod,
                    "is_auto_generated": True,
                    "status": POStatusEnum.DRAFT.value,
                    "items_count": len(det_rows),
                    "total_qty": sum(d["ordered_qty"] for d in det_rows),
                    "subtotal": float(po_obj.subtotal),
                    "tax_amount": float(po_obj.tax_amount),
                    "grand_total": float(po_obj.grand_total),
                    "items": det_rows,
                })
                break
            except IntegrityError:
                sp.rollback()
                po_obj = None
                if is_eod and db.query(PurchaseOrder.id).filter(PurchaseOrder.idempotency_key == idem_key).first():
                    break

    if created_pos_summary:
        db.commit()
    elif grouped_items:
        db.rollback()

    xlsx_path = None
    if export_xlsx and (created_pos_summary or skipped_no_supplier):
        xlsx_path = export_draft_po_workbook(
            draft_pos=created_pos_summary,
            skipped_no_supplier=skipped_no_supplier,
            store_code=store_code_val,
            target_date=op_date,
            window_days=eff_window,
        )

    return {
        "store_id": store_id,
        "store_code": store_code_val,
        "window_days": eff_window,
        "created_count": len(created_pos_summary),
        "draft_pos": created_pos_summary,
        "skipped_no_supplier": skipped_no_supplier,
        "xlsx_path": xlsx_path,
        "filename": os.path.basename(xlsx_path) if xlsx_path else None,
    }
