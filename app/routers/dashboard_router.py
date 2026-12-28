from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session, joinedload
from sqlalchemy import func, desc, and_, or_, extract, case
from typing import Optional
from datetime import datetime, date, timedelta

from app.database import get_db
from app.models import (
    Transaction,
    TransactionDetail,
    TransactionPayment,
    Product,
    ShiftLog,
    ShiftStatusEnum,
    ProductStock,
    RackShelf,
    PriceTagQueue,
    PriceTagStatusEnum,
    User,
    Category,
    PaymentMethodEnum,
    Unit,
    ProductAvgCost,
    SalesReturn,
    SalesReturnDetail,
    CashMovement,
    CashMovementEnum,
    GoodsReceipt,
    GoodsReceiptDetail,
    AccountsPayable,
    AccountsReceivable,
    DebtStatusEnum,
    AuditLog,
)
from app.auth import require_permission, resolve_scoped_store_id, can_view_cost, has_permission
from app.schemas import SalesTargetUpsertSchema
from app.services.journal_service import AP_AR_CASH_CATEGORIES, ex_tax_line_revenue_expr, inclusive_aware_line_gross_expr
from app.utils.timezone import get_today_wib, get_now_wib_naive

router = APIRouter(prefix="/api/dashboard", tags=["Dashboard & Analytics"])

def _parse_dash_date(raw: str, label: str) -> date:
    try:
        return datetime.strptime(raw.strip(), "%Y-%m-%d").date()
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=f"Format {label} tidak valid (gunakan YYYY-MM-DD).") from exc


def _apply_store_scope_filter(filters: list, column, store_ids: Optional[list[int]]) -> None:
    if store_ids is None:
        return
    if len(store_ids) == 1:
        filters.append(column == store_ids[0])
    else:
        filters.append(column.in_(store_ids))


def compute_period_financial_totals(
    db: Session,
    period: str = "today",
    store_ids: Optional[list[int]] = None,
    cashier_user_id: Optional[int] = None,
    include_cogs: bool = True,
) -> dict:
    """Agregasi metrik penjualan, retur, breakdown pembayaran, dan HPP/laba per periode (SSOT)."""
    today = get_today_wib()
    today_start = datetime.combine(today, datetime.min.time())
    tomorrow_start = today_start + timedelta(days=1)

    if period == "week":
        period_start = datetime.combine(today - timedelta(days=6), datetime.min.time())
        period_end = tomorrow_start
        period_label = "7 Hari Terakhir"
        prior_start = datetime.combine(today - timedelta(days=13), datetime.min.time())
        prior_end = period_start
        prior_label = "7 Hari Sebelumnya"
    elif period == "month":
        period_start = datetime.combine(today.replace(day=1), datetime.min.time())
        period_end = tomorrow_start
        period_label = "Bulan Ini"
        days_so_far = max(1, (today - period_start.date()).days + 1)
        # Apple-to-apple perbandingan MTD tanggal 1 s.d. N bulan lalu
        if period_start.month > 1:
            last_m_start = period_start.replace(month=period_start.month - 1)
        else:
            last_m_start = period_start.replace(year=period_start.year - 1, month=12)
        prior_start = last_m_start
        prior_end = min(period_start, prior_start + timedelta(days=days_so_far))
        prior_label = "Bulan Lalu"
    else:
        period = "today"
        period_start = today_start
        period_end = tomorrow_start
        period_label = "Hari Ini"
        prior_start = datetime.combine(today - timedelta(days=1), datetime.min.time())
        prior_end = today_start
        prior_label = "Kemarin"

    base_filter = [
        Transaction.created_at >= period_start,
        Transaction.created_at < period_end,
    ]
    _apply_store_scope_filter(base_filter, Transaction.store_id, store_ids)
    if cashier_user_id is not None:
        base_filter.append(Transaction.user_id == cashier_user_id)

    if store_ids is not None and len(store_ids) == 0:
        return {
            "today": today, "today_start": today_start, "tomorrow_start": tomorrow_start,
            "period": period, "period_start": period_start, "period_end": period_end,
            "period_label": period_label, "prior_start": prior_start, "prior_end": prior_end,
            "prior_label": prior_label, "base_filter": base_filter,
            "gross_sales": 0.0, "discount_total": 0.0, "today_sales": 0.0,
            "today_net_revenue": 0.0, "normal_trxs_count": 0, "today_return_amount": 0.0,
            "today_return_count": 0, "today_void_amount": 0.0, "today_void_count": 0,
            "today_cash": 0.0, "today_qris": 0.0, "today_debit": 0.0,
            "today_credit": 0.0, "today_point": 0.0, "today_edc": 0.0,
            "returned_cogs": 0.0,
            "total_cogs": 0.0 if include_cogs else None,
            "gross_profit": 0.0 if include_cogs else None,
            "gross_margin_pct": 0.0 if include_cogs else None,
        }

    # Status NULL diperlakukan sebagai transaksi normal agar konsisten dengan EOD
    non_ret_void_cond = or_(Transaction.status.is_(None), Transaction.status.notin_(["REFUNDED", "RETUR", "VOID"]))
    aggreg_stats = db.query(
        # Normal (non-retur & non-void)
        func.coalesce(func.sum(
            case(
                (and_(non_ret_void_cond,
                      Transaction.grand_total >= 0), Transaction.grand_total),
                else_=0
            )
        ), 0).label("tot_sales"),
        # Revenue sebelum PPN (ex-PPN, berlaku untuk mode PPN inklusif, eksklusif, maupun non-PPN)
        func.coalesce(func.sum(
            case(
                (and_(non_ret_void_cond,
                      Transaction.grand_total >= 0),
                 Transaction.grand_total - func.coalesce(Transaction.tax, 0)),
                else_=0
            )
        ), 0).label("tot_net_revenue"),
        func.coalesce(func.sum(
            case(
                (and_(non_ret_void_cond,
                      Transaction.grand_total >= 0), func.coalesce(Transaction.discount_promo, 0)),
                else_=0
            )
        ), 0).label("tot_discount"),
        func.coalesce(func.sum(
            case(
                (and_(non_ret_void_cond,
                      Transaction.grand_total >= 0), 1),
                else_=0
            )
        ), 0).label("tot_count"),
        # Retur murni (bukan pembatalan kasir VOID)
        func.coalesce(func.sum(
            case(
                (or_(Transaction.status.in_(["REFUNDED", "RETUR"]),
                     Transaction.grand_total < 0), func.abs(Transaction.grand_total)),
                else_=0
            )
        ), 0).label("tot_retur"),
        func.coalesce(func.sum(
            case(
                (or_(Transaction.status.in_(["REFUNDED", "RETUR"]),
                     Transaction.grand_total < 0), 1),
                else_=0
            )
        ), 0).label("retur_count"),
        # Pembatalan kasir (VOID)
        func.coalesce(func.sum(
            case((Transaction.status == "VOID", func.abs(Transaction.grand_total)), else_=0)
        ), 0).label("tot_void"),
        func.coalesce(func.sum(
            case((Transaction.status == "VOID", 1), else_=0)
        ), 0).label("void_count"),
        # Payment method breakdown non-SPLIT (CASH / QRIS / DEBIT / CREDIT / POINT)
        func.coalesce(func.sum(case(
            (and_(Transaction.payment_method == PaymentMethodEnum.CASH,
                  non_ret_void_cond,
                  Transaction.grand_total >= 0), Transaction.grand_total),
            else_=0
        )), 0).label("cash_tot"),
        func.coalesce(func.sum(case(
            (and_(Transaction.payment_method == PaymentMethodEnum.QRIS,
                  non_ret_void_cond,
                  Transaction.grand_total >= 0), Transaction.grand_total),
            else_=0
        )), 0).label("qris_tot"),
        func.coalesce(func.sum(case(
            (and_(Transaction.payment_method == PaymentMethodEnum.DEBIT,
                  non_ret_void_cond,
                  Transaction.grand_total >= 0), Transaction.grand_total),
            else_=0
        )), 0).label("debit_tot"),
        func.coalesce(func.sum(case(
            (and_(Transaction.payment_method == PaymentMethodEnum.CREDIT,
                  non_ret_void_cond,
                  Transaction.grand_total >= 0), Transaction.grand_total),
            else_=0
        )), 0).label("credit_tot"),
        func.coalesce(func.sum(case(
            (and_(Transaction.payment_method == PaymentMethodEnum.POINT,
                  non_ret_void_cond,
                  Transaction.grand_total >= 0), Transaction.grand_total),
            else_=0
        )), 0).label("point_tot"),
    ).filter(*base_filter).first()

    raw_sales = float(aggreg_stats.tot_sales) if aggreg_stats else 0.0
    discount_total = float(aggreg_stats.tot_discount) if aggreg_stats else 0.0
    gross_sales = raw_sales + discount_total
    today_net_revenue = float(aggreg_stats.tot_net_revenue) if aggreg_stats and aggreg_stats.tot_net_revenue is not None else raw_sales
    normal_trxs_count = int(aggreg_stats.tot_count) if aggreg_stats else 0
    today_void_amount = float(aggreg_stats.tot_void) if aggreg_stats else 0.0
    today_void_count = int(aggreg_stats.void_count) if aggreg_stats else 0

    today_cash = float(aggreg_stats.cash_tot) if aggreg_stats else 0.0
    today_qris = float(aggreg_stats.qris_tot) if aggreg_stats else 0.0
    today_debit = float(aggreg_stats.debit_tot) if aggreg_stats else 0.0
    today_credit = float(aggreg_stats.credit_tot) if aggreg_stats else 0.0
    today_point = float(aggreg_stats.point_tot) if aggreg_stats else 0.0

    # Ambil rincian multi-metode bayar dari transaksi SPLIT via TransactionPayment
    split_rows = db.query(
        TransactionPayment.payment_method,
        func.coalesce(func.sum(TransactionPayment.amount), 0)
    ).join(Transaction, Transaction.id == TransactionPayment.transaction_id)\
     .filter(
         *base_filter,
         Transaction.payment_method == PaymentMethodEnum.SPLIT,
         non_ret_void_cond,
         Transaction.grand_total >= 0
     ).group_by(TransactionPayment.payment_method).all()

    for sp_m, sp_v in split_rows:
        sp_str = getattr(sp_m, "value", str(sp_m or "")).upper()
        v_flt = float(sp_v or 0.0)
        if sp_str == "CASH":
            today_cash += v_flt
        elif sp_str == "QRIS":
            today_qris += v_flt
        elif sp_str == "DEBIT":
            today_debit += v_flt
        elif sp_str == "CREDIT":
            today_credit += v_flt
        elif sp_str == "POINT":
            today_point += v_flt
        else:
            today_cash += v_flt

    today_edc = today_debit

    ret_base = [
        SalesReturn.created_at >= period_start,
        SalesReturn.created_at < period_end,
        SalesReturn.status != "CANCELLED",
    ]
    _apply_store_scope_filter(ret_base, SalesReturn.store_id, store_ids)
    if cashier_user_id is not None:
        ret_base.append(SalesReturn.user_id == cashier_user_id)

    ret_amount, ret_count = db.query(
        func.coalesce(func.sum(SalesReturn.total_amount), 0),
        func.count(SalesReturn.id)
    ).filter(*ret_base).first()
    today_return_amount = float(ret_amount or 0.0)
    today_return_count = int(ret_count or 0)

    ret_detail_q = db.query(
        func.coalesce(func.sum(ex_tax_line_revenue_expr(SalesReturnDetail)), 0),
        func.coalesce(func.sum(
            case(
                (SalesReturnDetail.line_cost > 0, SalesReturnDetail.line_cost),
                else_=SalesReturnDetail.return_qty * func.coalesce(Product.buy_price, 0.0)
            )
        ), 0)
    ).join(SalesReturn, SalesReturnDetail.return_id == SalesReturn.id)\
     .outerjoin(Product, Product.id == SalesReturnDetail.product_id)\
     .filter(*ret_base)
    returned_net, returned_cogs = ret_detail_q.first()
    returned_net = float(returned_net or 0.0)
    returned_cogs = float(returned_cogs or 0.0)

    today_sales = max(0.0, raw_sales - today_return_amount)
    today_net_revenue = max(0.0, today_net_revenue - returned_net)

    ret_rows_m = db.query(
        SalesReturn.refund_method,
        func.coalesce(func.sum(SalesReturn.total_amount), 0),
        func.coalesce(func.sum(func.coalesce(SalesReturn.point_refund_amount, 0)), 0),
        func.coalesce(func.sum(func.coalesce(SalesReturn.ar_refund_amount, 0)), 0),
    ).filter(*ret_base).group_by(SalesReturn.refund_method).all()
    if ret_rows_m:
        ret_by_method = {}
        for r_m, r_tot, r_pt, r_ar in ret_rows_m:
            m_str = str(r_m or "CASH").upper()
            pt_flt = float(r_pt or 0.0)
            ar_flt = float(r_ar or 0.0)
            tot_flt = float(r_tot or 0.0)
            if m_str == "POINT" and pt_flt <= 0:
                pt_flt = tot_flt
            today_point = max(0.0, today_point - pt_flt)
            if ar_flt > 0:
                today_credit = max(0.0, today_credit - ar_flt)
            rem_flt = max(0.0, tot_flt - pt_flt - ar_flt)
            ret_by_method[m_str] = ret_by_method.get(m_str, 0.0) + rem_flt
        today_cash = max(0.0, today_cash - ret_by_method.get("CASH", 0.0))
        today_qris = max(0.0, today_qris - ret_by_method.get("QRIS", 0.0))
        today_debit = max(0.0, today_debit - ret_by_method.get("DEBIT", 0.0))
        today_credit = max(0.0, today_credit - ret_by_method.get("CREDIT", 0.0))
        today_edc = today_debit

    total_cogs = None
    gross_profit = None
    gross_margin_pct = None
    if include_cogs:
        cogs_query = db.query(
            func.coalesce(func.sum(
                case(
                    (TransactionDetail.line_cost > 0, TransactionDetail.line_cost),
                    else_=TransactionDetail.qty * func.coalesce(Product.buy_price, 0.0)
                )
            ), 0)
        ).select_from(TransactionDetail)\
         .join(Transaction, TransactionDetail.transaction_id == Transaction.id)\
         .outerjoin(Product, TransactionDetail.product_id == Product.id)\
         .filter(
             Transaction.created_at >= period_start,
             Transaction.created_at < period_end,
             non_ret_void_cond,
             Transaction.grand_total >= 0
         )
        if store_ids:
            cogs_query = cogs_query.filter(Transaction.store_id.in_(store_ids))
        if cashier_user_id is not None:
            cogs_query = cogs_query.filter(Transaction.user_id == cashier_user_id)
        total_cogs = max(0.0, float(cogs_query.scalar() or 0.0) - returned_cogs)
        gross_profit = today_net_revenue - total_cogs
        gross_margin_pct = round((gross_profit / today_net_revenue * 100), 1) if today_net_revenue > 0 else 0.0

    return {
        "today": today,
        "today_start": today_start,
        "tomorrow_start": tomorrow_start,
        "period": period,
        "period_start": period_start,
        "period_end": period_end,
        "period_label": period_label,
        "prior_start": prior_start,
        "prior_end": prior_end,
        "prior_label": prior_label,
        "base_filter": base_filter,
        "gross_sales": gross_sales,
        "discount_total": discount_total,
        "today_sales": today_sales,
        "today_net_revenue": today_net_revenue,
        "normal_trxs_count": normal_trxs_count,
        "today_return_amount": today_return_amount,
        "today_return_count": today_return_count,
        "today_void_amount": today_void_amount,
        "today_void_count": today_void_count,
        "today_cash": today_cash,
        "today_qris": today_qris,
        "today_debit": today_debit,
        "today_credit": today_credit,
        "today_point": today_point,
        "today_edc": today_edc,
        "returned_cogs": returned_cogs,
        "total_cogs": total_cogs,
        "gross_profit": gross_profit,
        "gross_margin_pct": gross_margin_pct,
    }


@router.get("/summary")
def get_dashboard_summary(
    store_id: Optional[int] = None,
    period: Optional[str] = Query("today", pattern="^(today|week|month)$"),
    current_user: User = Depends(require_permission("dashboard_analytics")),
    db: Session = Depends(get_db)
):
    # Evaluasi Hak Akses Role dari tabel roles (kolom is_manager), bukan dari nama role
    is_manager = False
    try:
        is_manager = bool(current_user.role and current_user.role.is_manager)
    except Exception:
        # Menangani detached instance: muat Role via db session jika objek detached
        if getattr(current_user, "role_id", None) and db:
            from app.models import Role
            r = db.query(Role).filter(Role.id == current_user.role_id).first()
            is_manager = is_manager or bool(r and r.is_manager)

    # 1. SQL-004: Server-Side SQL Aggregation Transaksi Sesuai Periode
    store_id = resolve_scoped_store_id(current_user, store_id)
    period_totals = compute_period_financial_totals(
        db,
        period=period or "today",
        store_ids=[store_id] if store_id else None,
        cashier_user_id=None if is_manager else current_user.id,
        include_cogs=is_manager,
    )
    today = period_totals["today"]
    today_start = period_totals["today_start"]
    tomorrow_start = period_totals["tomorrow_start"]
    period = period_totals["period"]
    period_start = period_totals["period_start"]
    period_end = period_totals["period_end"]
    period_label = period_totals["period_label"]
    prior_start = period_totals["prior_start"]
    prior_end = period_totals["prior_end"]
    prior_label = period_totals["prior_label"]
    base_filter = period_totals["base_filter"]

    today_sales = period_totals["today_sales"]
    today_net_revenue = period_totals["today_net_revenue"]
    normal_trxs_count = period_totals["normal_trxs_count"]
    today_return_amount = period_totals["today_return_amount"]
    today_return_count = period_totals["today_return_count"]
    today_void_amount = period_totals["today_void_amount"]
    today_void_count = period_totals["today_void_count"]

    today_cash = period_totals["today_cash"]
    today_qris = period_totals["today_qris"]
    today_debit = period_totals["today_debit"]
    today_credit = period_totals["today_credit"]
    today_point = period_totals["today_point"]
    today_edc = period_totals["today_edc"]
    returned_cogs = period_totals["returned_cogs"]

    # 2. Hourly Sales Distribution (Hanya jika periode == 'today')
    hourly_sales = []
    if period == "today":
        hour_expr = extract('hour', Transaction.created_at)
        hourly_query = db.query(
            hour_expr.label("h"),
            func.coalesce(func.sum(Transaction.grand_total), 0).label("sales"),
            func.count(Transaction.id).label("cnt")
        ).filter(
            Transaction.created_at >= period_start,
            Transaction.created_at < period_end,
            Transaction.status.notin_(["REFUNDED", "RETUR", "VOID"]),
            Transaction.grand_total >= 0
        )
        if store_id:
            hourly_query = hourly_query.filter(Transaction.store_id == store_id)
        if not is_manager:
            hourly_query = hourly_query.filter(Transaction.user_id == current_user.id)
        hourly_rows = hourly_query.group_by(hour_expr).all()
        hourly_dict = {h: {"hour": f"{h:02d}:00", "sales": 0.0, "count": 0} for h in range(0, 24)}
        for r in hourly_rows:
            h_val = int(r.h) if r.h is not None else -1
            if h_val in hourly_dict:
                hourly_dict[h_val]["sales"] = float(r.sales or 0.0)
                hourly_dict[h_val]["count"] = int(r.cnt or 0)
        hourly_sales = list(hourly_dict.values())

    # 3. Daily Trend Sesuai Periode
    if period == "month":
        trend_days = max(1, (today - period_start.date()).days + 1)
        trend_start = period_start
    else:
        trend_days = 7
        trend_start = datetime.combine(today - timedelta(days=6), datetime.min.time())

    day_key = func.date(Transaction.created_at).label("d")
    trend_query = db.query(
        day_key,
        func.coalesce(func.sum(Transaction.grand_total), 0).label("total_sales"),
        func.count(Transaction.id).label("total_count")
    ).filter(
        Transaction.created_at >= trend_start,
        Transaction.created_at < tomorrow_start,
        Transaction.status.notin_(["REFUNDED", "RETUR", "VOID"]),
        Transaction.grand_total >= 0
    )
    if store_id:
        trend_query = trend_query.filter(Transaction.store_id == store_id)
    if not is_manager:
        trend_query = trend_query.filter(Transaction.user_id == current_user.id)
    trend_rows = trend_query.group_by(day_key).all()
    # Normalisasi kunci tanggal string (YYYY-MM-DD) agar konsisten antara MySQL dan SQLite
    trend_data = {}
    for r in trend_rows:
        if r.d is not None:
            k = r.d if isinstance(r.d, str) else r.d.strftime("%Y-%m-%d")
            trend_data[k] = (float(r.total_sales or 0), int(r.total_count or 0))

    daily_trend = []
    for i in range(trend_days):
        d = trend_start.date() + timedelta(days=i)
        d_lbl = d.strftime("%d/%m")
        d_str = d.strftime("%Y-%m-%d")
        s_val, c_val = trend_data.get(d_str, (0.0, 0))
        daily_trend.append({"date": d_lbl, "full_date": d_str, "sales": s_val, "count": c_val})

    # 4. Breakdown Metode Pembayaran (CASH / QRIS / DEBIT / CREDIT / POINT)
    payment_breakdown = [
        {"method": "CASH (Tunai)", "code": "CASH", "total": today_cash, "pct": round(today_cash / today_sales * 100, 1) if today_sales > 0 else 0.0, "color": "#059669"},
        {"method": "QRIS Dinamis", "code": "QRIS", "total": today_qris, "pct": round(today_qris / today_sales * 100, 1) if today_sales > 0 else 0.0, "color": "#0284c7"},
        {"method": "Debit / EDC", "code": "DEBIT", "total": today_debit, "pct": round(today_debit / today_sales * 100, 1) if today_sales > 0 else 0.0, "color": "#d97706"},
        {"method": "Piutang / Bon", "code": "CREDIT", "total": today_credit, "pct": round(today_credit / today_sales * 100, 1) if today_sales > 0 else 0.0, "color": "#7c3aed"},
        {"method": "Poin Member", "code": "POINT", "total": today_point, "pct": round(today_point / today_sales * 100, 1) if today_sales > 0 else 0.0, "color": "#db2777"},
    ]

    # 5. Distribusi Penjualan Kategori
    cat_query = db.query(
        func.coalesce(Category.name, "Umum / Non-Kategori").label("cat_name"),
        func.sum(TransactionDetail.subtotal).label("revenue")
    ).select_from(TransactionDetail)\
     .join(Product, Product.id == TransactionDetail.product_id)\
     .outerjoin(Category, Product.category_id == Category.id)\
     .join(Transaction, Transaction.id == TransactionDetail.transaction_id)\
     .filter(
         Transaction.created_at >= period_start,
         Transaction.created_at < period_end,
         Transaction.status.notin_(["REFUNDED", "RETUR", "VOID"]),
         Transaction.grand_total >= 0
     )
    if store_id:
        cat_query = cat_query.filter(Transaction.store_id == store_id)
    if not is_manager:
        cat_query = cat_query.filter(Transaction.user_id == current_user.id)

    cat_rows = cat_query.group_by(func.coalesce(Category.name, "Umum / Non-Kategori"))\
                        .order_by(desc("revenue"))\
                        .limit(5).all()

    category_sales = []
    for row in cat_rows:
        category_sales.append({
            "category": row.cat_name or "Umum",
            "revenue": float(row.revenue or 0)
        })

    # 6. Active Shifts count (manager reuses open_shifts from block 15)
    active_shifts_count = None
    if not is_manager:
        shift_q = db.query(func.count(ShiftLog.id)).filter(ShiftLog.status == ShiftStatusEnum.OPEN)
        if store_id:
            shift_q = shift_q.filter(ShiftLog.store_id == store_id)
        active_shifts_count = int(shift_q.scalar() or 0)

    # 7. Total Products count
    total_products = int(db.query(func.count(Product.id)).filter(Product.is_active == True).scalar() or 0)

    # 8. Low Stock Items Count (pre-aggregated stock subquery avoids outer-join GROUP BY subquery scan)
    stk_sub_q = db.query(
        ProductStock.product_id.label("pid"),
        func.sum(ProductStock.stock_qty).label("qty"),
    )
    if store_id:
        stk_sub_q = stk_sub_q.filter(ProductStock.warehouse_store_id == store_id)
    stk_sub = stk_sub_q.group_by(ProductStock.product_id).subquery()

    low_stock_count = int(
        db.query(func.count(Product.id))
        .outerjoin(stk_sub, stk_sub.c.pid == Product.id)
        .filter(
            Product.is_active == True,
            func.coalesce(stk_sub.c.qty, 0) <= Product.min_warehouse_stock,
        )
        .scalar()
        or 0
    )

    # 9. Pending Price Tags count (filter cabang bila store_id aktif)
    pt_q = db.query(func.count(PriceTagQueue.id)).filter(PriceTagQueue.status == PriceTagStatusEnum.PENDING)
    if store_id:
        pt_q = pt_q.filter(or_(PriceTagQueue.store_id == store_id, PriceTagQueue.store_id.is_(None)))
    pending_price_tags = int(pt_q.scalar() or 0)

    # 10. Top 10 Produk Terlaris Hari Ini (Strictly Today)
    top_selling = db.query(
        Product.id,
        Product.name,
        Product.barcode,
        Category.name.label("category_name"),
        func.sum(TransactionDetail.qty).label("total_qty_sold"),
        func.sum(TransactionDetail.subtotal).label("total_revenue")
    ).outerjoin(Category, Product.category_id == Category.id)\
     .join(TransactionDetail, Product.id == TransactionDetail.product_id)\
     .join(Transaction, Transaction.id == TransactionDetail.transaction_id)\
     .filter(
         Transaction.created_at >= period_start,
         Transaction.created_at < period_end,
         Transaction.status.notin_(["REFUNDED", "RETUR", "VOID"]),
         Transaction.grand_total >= 0
     )
    if store_id:
        top_selling = top_selling.filter(Transaction.store_id == store_id)
    if not is_manager:
        top_selling = top_selling.filter(Transaction.user_id == current_user.id)
    top_selling = top_selling.group_by(Product.id, Product.name, Product.barcode, Category.name)\
     .order_by(desc("total_qty_sold"))\
     .limit(10).all()

    top_list = []
    for item in top_selling:
        rev = float(item.total_revenue or 0)
        pct = round(rev / today_sales * 100, 1) if today_sales > 0 else 0.0
        top_list.append({
            "product_id": item.id,
            "name": item.name,
            "barcode": item.barcode,
            "category": item.category_name or "Umum",
            "total_sold": float(item.total_qty_sold or 0),
            "revenue": rev,
            "pct": pct
        })

    # 11. Transaksi Terakhir Sesuai Periode
    recent_trxs_query = db.query(Transaction).filter(
        Transaction.created_at >= period_start,
        Transaction.created_at < period_end
    )
    if store_id:
        recent_trxs_query = recent_trxs_query.filter(Transaction.store_id == store_id)
    if not is_manager:
        recent_trxs_query = recent_trxs_query.filter(Transaction.user_id == current_user.id)
    # APP-003: Eager load details, customer, and user to prevent 3N lazy loading queries
    recent_trxs = recent_trxs_query.options(
        joinedload(Transaction.details),
        joinedload(Transaction.customer),
        joinedload(Transaction.user)
    ).order_by(Transaction.id.desc()).limit(10).all()

    recent_list = []
    for t in recent_trxs:
        items_qty = sum(d.qty for d in t.details) if t.details else 1
        recent_list.append({
            "transaction_no": t.transaction_no,
            "time": t.created_at.strftime("%H:%M:%S") if t.created_at else "-",
            "customer": t.customer.name if t.customer else (t.customer_name or "Umum"),
            "cashier": t.user.username if t.user else "KASIR",
            "method": t.payment_method.value,
            "items_count": items_qty,
            "discount": float(t.discount_promo or 0),
            "grand_total": float(t.grand_total)
        })

    # 12. Perbandingan Periode Sebelumnya (Growth Analysis)
    prior_filter = [
        Transaction.created_at >= prior_start,
        Transaction.created_at < prior_end,
    ]
    if store_id:
        prior_filter.append(Transaction.store_id == store_id)
    if not is_manager:
        prior_filter.append(Transaction.user_id == current_user.id)

    prior_stats = db.query(
        func.coalesce(func.sum(
            case(
                (and_(Transaction.status.notin_(["REFUNDED", "RETUR", "VOID"]),
                      Transaction.grand_total >= 0), Transaction.grand_total),
                else_=0
            )
        ), 0).label("tot_sales"),
        func.coalesce(func.sum(
            case(
                (and_(Transaction.status.notin_(["REFUNDED", "RETUR", "VOID"]),
                      Transaction.grand_total >= 0), 1),
                else_=0
            )
        ), 0).label("tot_count"),
    ).filter(*prior_filter).first()

    prior_ret_filter = [
        SalesReturn.created_at >= prior_start,
        SalesReturn.created_at < prior_end,
        or_(SalesReturn.status.is_(None), SalesReturn.status != "CANCELLED"),
    ]
    if store_id:
        prior_ret_filter.append(SalesReturn.store_id == store_id)
    if not is_manager:
        prior_ret_filter.append(SalesReturn.user_id == current_user.id)
    prior_ret_total = float(db.query(func.coalesce(func.sum(SalesReturn.total_amount), 0)).filter(*prior_ret_filter).scalar() or 0.0)

    prior_sales = max(0.0, (float(prior_stats.tot_sales) if prior_stats else 0.0) - prior_ret_total)
    prior_count = int(prior_stats.tot_count) if prior_stats else 0

    if is_manager:
        sales_growth_pct = round(((today_sales - prior_sales) / prior_sales * 100), 1) if prior_sales > 0 else 0.0
        trx_growth_pct = round(((normal_trxs_count - prior_count) / prior_count * 100), 1) if prior_count > 0 else 0.0

        # Indikator Pertumbuhan Tekstual (Growth Indicator)
        if prior_sales > 0:
            if sales_growth_pct > 0:
                sales_growth_text = f"▲ Naik {sales_growth_pct}% dari {prior_label.lower()}"
            elif sales_growth_pct < 0:
                sales_growth_text = f"▼ Turun {abs(sales_growth_pct)}% dari {prior_label.lower()}"
            else:
                sales_growth_text = f"▶ Stabil (0%) vs {prior_label.lower()}"
        else:
            sales_growth_text = f"Data {prior_label.lower()}: Rp 0"

        # Rasio Retur (% retur terhadap omzet kotor sebelum retur)
        gross_sales_base = today_sales + today_return_amount
        return_ratio_pct = round((today_return_amount / gross_sales_base * 100), 1) if gross_sales_base > 0 else 0.0

        # 13. Kalkulasi HPP, Laba Kotor, Biaya Operasional Kas, dan Laba Bersih (Khusus Manager / Supervisor)
        total_cogs = float(period_totals["total_cogs"] or 0.0)

        # Beban operasional & pendapatan lain kas laci (kecualikan pelunasan AP/AR)
        drawer_q = db.query(
            func.coalesce(func.sum(case(
                (CashMovement.movement_type.in_([CashMovementEnum.PAID_OUT, CashMovementEnum.EXPENSE]), CashMovement.amount),
                else_=0,
            )), 0).label("opex"),
            func.coalesce(func.sum(case(
                (CashMovement.movement_type == CashMovementEnum.OTHER_INCOME, CashMovement.amount),
                else_=0,
            )), 0).label("other_inc"),
        ).join(ShiftLog, CashMovement.shift_id == ShiftLog.id).filter(
            CashMovement.created_at >= period_start,
            CashMovement.created_at < period_end,
            or_(CashMovement.category.is_(None), CashMovement.category.notin_(AP_AR_CASH_CATEGORIES)),
        )
        if store_id:
            drawer_q = drawer_q.filter(ShiftLog.store_id == store_id)
        drawer_row = drawer_q.first()
        operating_expenses = float(drawer_row.opex or 0.0) if drawer_row else 0.0
        other_income = float(drawer_row.other_inc or 0.0) if drawer_row else 0.0

        # Laba kotor riil berbasis omzet sebelum PPN (tanpa max() agar kerugian tidak tersembunyi)
        gross_revenue = today_net_revenue
        gross_profit = float(period_totals["gross_profit"] or 0.0)
        gross_margin_pct = float(period_totals["gross_margin_pct"] or 0.0)
        net_profit = gross_profit - operating_expenses + other_income
        net_margin_pct = round((net_profit / gross_revenue * 100), 1) if gross_revenue > 0 else 0.0

        # 14. Peringatan Produk Mendekati Kedaluwarsa (< 30 Hari) dengan Sisa Stok > 0
        exp_q = db.query(func.count(func.distinct(GoodsReceiptDetail.product_id)))\
            .join(GoodsReceipt, GoodsReceipt.id == GoodsReceiptDetail.receipt_id)\
            .join(ProductStock, ProductStock.product_id == GoodsReceiptDetail.product_id)\
            .filter(
                GoodsReceiptDetail.expiry_date.isnot(None),
                GoodsReceiptDetail.expiry_date >= today,
                GoodsReceiptDetail.expiry_date <= today + timedelta(days=30),
                ProductStock.stock_qty > 0
            )
        if store_id:
            exp_q = exp_q.filter(
                GoodsReceipt.store_id == store_id,
                ProductStock.warehouse_store_id == store_id,
            )
        expiring_soon_count = exp_q.scalar() or 0

        # 15. Posisi Kas Laci Aktual (Cash in Drawer) - Khusus Manager
        # Rumus: Modal Awal Shift + Tunai Masuk - Pengeluaran/Kasbon/Setoran
        open_shifts_q = db.query(ShiftLog).filter(ShiftLog.status == ShiftStatusEnum.OPEN)
        if store_id:
            open_shifts_q = open_shifts_q.filter(ShiftLog.store_id == store_id)
        open_shifts = open_shifts_q.all()
        active_shifts_count = len(open_shifts)

        total_initial_cash = sum(float(s.initial_cash_float or 0.0) for s in open_shifts)
        open_shift_ids = [s.id for s in open_shifts]

        total_float_in = 0.0
        total_cash_out = 0.0
        if open_shift_ids:
            movements = db.query(
                CashMovement.movement_type,
                func.coalesce(func.sum(CashMovement.amount), 0)
            ).filter(CashMovement.shift_id.in_(open_shift_ids))\
             .group_by(CashMovement.movement_type).all()
            for m_type, m_amt in movements:
                amt = float(m_amt or 0.0)
                if m_type in [CashMovementEnum.FLOAT_ADD, CashMovementEnum.OTHER_INCOME]:
                    total_float_in += amt
                elif m_type in [CashMovementEnum.PAID_OUT, CashMovementEnum.EXPENSE, CashMovementEnum.CASH_DROP]:
                    total_cash_out += amt

        from app.services.telegram.adapter import _compute_shift_cash_metrics
        shift_cash_map = _compute_shift_cash_metrics(db, open_shifts)
        open_cash_sales = sum(float(shift_cash_map.get(int(s.id), (0, 0, 0, 0))[1]) for s in open_shifts)
        expected_cash_drawer = max(0.0, total_initial_cash + open_cash_sales + total_float_in - total_cash_out)
        cash_in_drawer = {
            "initial_cash": total_initial_cash,
            "cash_sales": open_cash_sales,
            "cash_in_other": total_float_in,
            "cash_out": total_cash_out,
            "expected_cash": expected_cash_drawer,
            "active_shifts_count": len(open_shifts)
        }

        # 16. Peringatan Tagihan Supplier (AP) & Piutang Konsumen (AR) Jatuh Tempo (1 query per tabel)
        ap_q = db.query(
            func.count(AccountsPayable.id),
            func.coalesce(func.sum(AccountsPayable.remaining_amount), 0),
            func.coalesce(func.sum(case((AccountsPayable.due_date == today, 1), else_=0)), 0),
        ).filter(
            AccountsPayable.status.in_([DebtStatusEnum.UNPAID, DebtStatusEnum.PARTIAL]),
            AccountsPayable.remaining_amount > 0,
            AccountsPayable.due_date <= today,
        )
        if store_id:
            ap_q = ap_q.filter(AccountsPayable.store_id == store_id)
        ap_row = ap_q.first()
        ap_due_count = int(ap_row[0] or 0) if ap_row else 0
        ap_due_amount = float(ap_row[1] or 0.0) if ap_row else 0.0
        ap_today_count = int(ap_row[2] or 0) if ap_row else 0

        ar_q = db.query(
            func.count(AccountsReceivable.id),
            func.coalesce(func.sum(AccountsReceivable.remaining_amount), 0),
            func.coalesce(func.sum(case((AccountsReceivable.due_date == today, 1), else_=0)), 0),
        ).filter(
            AccountsReceivable.status.in_([DebtStatusEnum.UNPAID, DebtStatusEnum.PARTIAL]),
            AccountsReceivable.remaining_amount > 0,
            AccountsReceivable.due_date <= today,
        )
        if store_id:
            ar_q = ar_q.filter(AccountsReceivable.store_id == store_id)
        ar_row = ar_q.first()
        ar_due_count = int(ar_row[0] or 0) if ar_row else 0
        ar_due_amount = float(ar_row[1] or 0.0) if ar_row else 0.0
        ar_today_count = int(ar_row[2] or 0) if ar_row else 0

        due_alerts = {
            "ap_due_count": ap_due_count,
            "ap_due_amount": ap_due_amount,
            "ap_today_count": ap_today_count,
            "ap_overdue_count": max(0, ap_due_count - ap_today_count),
            "ar_due_count": ar_due_count,
            "ar_due_amount": ar_due_amount,
            "ar_today_count": ar_today_count,
            "ar_overdue_count": max(0, ar_due_count - ar_today_count),
        }

        # 17. Jam Sibuk / Puncak Transaksi
        peak_hour_info = None
        if hourly_sales:
            peak_entry = max(hourly_sales, key=lambda x: x.get("sales", 0.0))
            if peak_entry.get("sales", 0.0) > 0:
                peak_hour_info = {
                    "hour": peak_entry["hour"],
                    "sales": peak_entry["sales"],
                    "count": peak_entry["count"],
                    "text": f"Puncak: Jam {peak_entry['hour']} ({int(peak_entry['sales']):,} | {peak_entry['count']} Trx)".replace(",", ".")
                }

        cashier_shift = None
    else:
        # Kasir (Non-Manager): Redact informasi finansial sensitif & sertakan status shift aktif kasir
        sales_growth_pct = None
        sales_growth_text = None
        trx_growth_pct = None
        prior_sales = None
        prior_count = None
        total_cogs = None
        gross_profit = None
        gross_margin_pct = None
        operating_expenses = None
        net_profit = None
        net_margin_pct = None
        return_ratio_pct = None
        expiring_soon_count = None
        cash_in_drawer = None
        due_alerts = None
        peak_hour_info = None

        active_shift = db.query(ShiftLog).filter(
            ShiftLog.user_id == current_user.id,
            ShiftLog.status == ShiftStatusEnum.OPEN
        ).order_by(ShiftLog.id.desc()).first()
        if active_shift:
            start_flt = float(getattr(active_shift, "start_cash", None) or getattr(active_shift, "initial_cash_float", None) or 0.0)
            cashier_shift = {
                "id": active_shift.id,
                "shift_number": active_shift.shift_number,
                "register_no": active_shift.register_no or "POS-01",
                "opened_at": active_shift.start_time.strftime("%H:%M:%S") if active_shift.start_time else "-",
                "starting_cash": start_flt,
                "status": "OPEN"
            }
        else:
            cashier_shift = None

    non_cash_details = {
        "qris": today_qris,
        "debit": today_debit,
        "credit": today_credit,
        "total": today_qris + today_debit + today_credit
    }

    return {
        "today_date": today.strftime("%d %B %Y"),
        "server_time": get_now_wib_naive().strftime("%H:%M:%S"),
        "period": period,
        "period_label": period_label,
        "prior_period_label": prior_label,
        "is_manager": is_manager,
        "cashier_shift": cashier_shift,
        "sales_growth_pct": sales_growth_pct,
        "sales_growth_text": sales_growth_text,
        "trx_growth_pct": trx_growth_pct,
        "prior_sales": prior_sales,
        "prior_count": prior_count,
        "total_cogs": round(total_cogs, 2) if total_cogs is not None else None,
        "gross_profit": round(gross_profit, 2) if gross_profit is not None else None,
        "gross_margin_pct": gross_margin_pct,
        "operating_expenses": round(operating_expenses, 2) if operating_expenses is not None else None,
        "net_profit": round(net_profit, 2) if net_profit is not None else None,
        "net_margin_pct": net_margin_pct,
        "return_ratio_pct": return_ratio_pct,
        "expiring_soon_count": int(expiring_soon_count) if expiring_soon_count is not None else None,
        "cash_in_drawer": cash_in_drawer,
        "due_alerts": due_alerts,
        "peak_hour": peak_hour_info,
        "non_cash_details": non_cash_details,
        "today_sales": today_sales,
        "today_net_revenue": today_net_revenue,
        "today_return_amount": today_return_amount,
        "today_return_count": today_return_count,
        "today_void_amount": today_void_amount,
        "today_void_count": today_void_count,
        "today_transactions": normal_trxs_count,
        "avg_basket_size": round(today_sales / normal_trxs_count, 0) if normal_trxs_count > 0 else 0.0,
        "today_cash": today_cash,
        "today_qris": today_qris,
        "today_debit": today_debit,
        "today_credit": today_credit,
        "today_edc": today_edc,
        "hourly_sales": hourly_sales,
        "daily_trend": daily_trend,
        "payment_breakdown": payment_breakdown,
        "category_sales": category_sales,
        "active_shifts": active_shifts_count,
        "total_products": total_products,
        "low_stock_count": low_stock_count,
        "pending_price_tags": pending_price_tags,
        "top_selling_products": top_list,
        "recent_transactions": recent_list
    }


# =============================================================================
# RETAIL BUSINESS INTELLIGENCE & MANAGERIAL DECISION REPORTS
# =============================================================================

@router.get("/analytics/abc-analysis")
def get_product_abc_analysis(
    store_id: Optional[int] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    category_id: Optional[int] = None,
    current_user: User = Depends(require_permission(["report_sales", "report_financial"])),
    db: Session = Depends(get_db)
):
    """
    📊 Laporan Analisis Pareto ABC & Kontribusi Margin Produk.
    Mengklasifikasikan produk berdasarkan kontribusi kumulatif pendapatan:
    - Kelas A: Produk pilar utama (kumulatif s.d. 80% omset)
    - Kelas B: Produk pendukung (kumulatif 80% - 95% omset)
    - Kelas C: Produk ekor panjang / long-tail (kumulatif 95% - 100% omset)
    """
    today = get_today_wib()
    store_id = resolve_scoped_store_id(current_user, store_id)
    if not start_date:
        start_dt = datetime.combine(today.replace(day=1), datetime.min.time())
    else:
        start_dt = datetime.combine(_parse_dash_date(start_date, "start_date"), datetime.min.time())
    
    if not end_date:
        end_dt = datetime.combine(today + timedelta(days=1), datetime.min.time())
    else:
        end_dt = datetime.combine(_parse_dash_date(end_date, "end_date") + timedelta(days=1), datetime.min.time())

    query = db.query(
        Product.id.label("product_id"),
        Product.barcode.label("barcode"),
        Product.name.label("name"),
        Category.name.label("category_name"),
        Unit.name.label("unit_name"),
        func.coalesce(func.sum(TransactionDetail.qty), 0).label("qty_sold"),
        func.coalesce(func.sum(ex_tax_line_revenue_expr(TransactionDetail)), 0).label("gross_sales"),
        func.coalesce(func.sum(TransactionDetail.tax_amount), 0).label("total_tax"),
        func.coalesce(func.sum(TransactionDetail.tax_base), 0).label("total_dpp"),
        func.coalesce(func.sum(inclusive_aware_line_gross_expr(TransactionDetail)), 0).label("total_with_tax"),
        func.coalesce(func.sum(case(
            (and_(TransactionDetail.line_cost.isnot(None), TransactionDetail.line_cost > 0), TransactionDetail.line_cost),
            else_=(TransactionDetail.qty * func.coalesce(Product.buy_price, 0.0)),
        )), 0).label("total_cogs")
    ).select_from(TransactionDetail)\
     .join(Transaction, TransactionDetail.transaction_id == Transaction.id)\
     .join(Product, TransactionDetail.product_id == Product.id)\
     .outerjoin(Category, Product.category_id == Category.id)\
     .outerjoin(Unit, Product.unit_id == Unit.id)\
     .filter(
         Transaction.created_at >= start_dt,
         Transaction.created_at < end_dt,
         Transaction.status.notin_(["REFUNDED", "RETUR", "VOID"])
     )
    
    if store_id:
        query = query.filter(Transaction.store_id == store_id)
    if category_id:
        query = query.filter(Product.category_id == category_id)
        
    results = query.group_by(Product.id, Product.barcode, Product.name, Category.name, Unit.name)\
                   .order_by(desc("gross_sales")).all()

    show_cost = can_view_cost(current_user)
    total_sales = sum(float(r.gross_sales or 0) for r in results)
    total_tax = sum(float(r.total_tax or 0) for r in results)
    total_dpp = sum(float(r.total_dpp or 0) for r in results)
    total_with_tax = sum(float(r.total_with_tax or 0) for r in results)
    total_qty = round(sum(float(r.qty_sold or 0) for r in results), 3)
    total_cogs = sum(float(r.total_cogs or 0) for r in results) if show_cost else 0.0
    total_profit = (total_sales - total_cogs) if show_cost else 0.0
    overall_margin = (round((total_profit / total_sales * 100), 2) if total_sales > 0 else 0.0) if show_cost else 0.0

    items = []
    cum_sales = 0.0
    class_a_count = 0
    class_b_count = 0
    class_c_count = 0
    class_a_sales = 0.0
    class_b_sales = 0.0
    class_c_sales = 0.0

    for idx, r in enumerate(results):
        sales = float(r.gross_sales or 0)
        cogs = float(r.total_cogs or 0) if show_cost else 0.0
        profit = (sales - cogs) if show_cost else 0.0
        margin_pct = (round((profit / sales * 100), 2) if sales > 0 else 0.0) if show_cost else 0.0
        
        cum_sales += sales
        cum_pct = round((cum_sales / total_sales * 100), 2) if total_sales > 0 else 100.0

        if cum_pct <= 80.0 or idx == 0:
            abc_class = "A"
            class_a_count += 1
            class_a_sales += sales
        elif cum_pct <= 95.0:
            abc_class = "B"
            class_b_count += 1
            class_b_sales += sales
        else:
            abc_class = "C"
            class_c_count += 1
            class_c_sales += sales

        items.append({
            "product_id": r.product_id,
            "barcode": r.barcode,
            "name": r.name,
            "category": r.category_name or "Umum",
            "unit": r.unit_name or "PCS",
            "qty_sold": float(r.qty_sold or 0),
            "gross_sales": sales,
            "total_tax": round(float(r.total_tax or 0), 2),
            "total_dpp": round(float(r.total_dpp or 0), 2),
            "total_cogs": cogs,
            "gross_profit": profit,
            "margin_pct": margin_pct,
            "cum_sales": round(cum_sales, 2),
            "cum_pct": cum_pct,
            "abc_class": abc_class
        })

    return {
        "start_date": start_dt.strftime("%Y-%m-%d"),
        "end_date": (end_dt - timedelta(days=1)).strftime("%Y-%m-%d"),
        "summary": {
            "total_skus": len(items),
            "total_qty": total_qty,
            "total_sales": round(total_sales, 2),
            "total_tax": round(total_tax, 2),
            "total_dpp": round(total_dpp, 2),
            "total_with_tax": round(total_with_tax, 2),
            "total_cogs": round(total_cogs, 2),
            "total_profit": round(total_profit, 2),
            "overall_margin_pct": overall_margin,
            "class_a_count": class_a_count,
            "class_a_sales": round(class_a_sales, 2),
            "class_a_pct": round(class_a_sales / total_sales * 100, 1) if total_sales > 0 else 0.0,
            "class_b_count": class_b_count,
            "class_b_sales": round(class_b_sales, 2),
            "class_b_pct": round(class_b_sales / total_sales * 100, 1) if total_sales > 0 else 0.0,
            "class_c_count": class_c_count,
            "class_c_sales": round(class_c_sales, 2),
            "class_c_pct": round(class_c_sales / total_sales * 100, 1) if total_sales > 0 else 0.0,
        },
        "items": items
    }


@router.get("/analytics/dead-stock")
def get_dead_stock_analysis(
    store_id: Optional[int] = None,
    days_threshold: int = Query(60, ge=7, le=365),
    category_id: Optional[int] = None,
    limit: int = Query(500, ge=1, le=5000),
    current_user: User = Depends(require_permission(["report_stock_card", "inventory_opname", "report_financial"])),
    db: Session = Depends(get_db)
):
    """
    📦 Laporan Barang Mati & Slow-Moving Inventory (Modal Tertahan).
    Mengidentifikasi barang dengan stok fisik > 0 yang tidak bergerak selama N hari.
    Memberikan rekomendasi aksi bisnis (Clearance, Bundle Promo, Retur Supplier, Delisting).
    """
    today = get_today_wib()
    store_id = resolve_scoped_store_id(current_user, store_id)
    cutoff_dt = datetime.combine(today - timedelta(days=days_threshold - 1), datetime.min.time())
    # Scan hanya transaksi >= cutoff_dt (bukan seluruh sejarah) untuk menyaring produk yang bergerak baru-baru ini
    recent_sale_sub = db.query(
        TransactionDetail.product_id.label("product_id"),
    ).join(Transaction, TransactionDetail.transaction_id == Transaction.id)\
     .filter(
         Transaction.status.notin_(["REFUNDED", "RETUR", "VOID"]),
         Transaction.created_at >= cutoff_dt,
     )
    if store_id:
        recent_sale_sub = recent_sale_sub.filter(Transaction.store_id == store_id)
    recent_sale_sub = recent_sale_sub.distinct().subquery()

    stock_sub = db.query(
        ProductStock.product_id,
        func.sum(ProductStock.stock_qty).label("total_stock_qty")
    ).filter(ProductStock.stock_qty > 0)
    if store_id:
        stock_sub = stock_sub.filter(ProductStock.warehouse_store_id == store_id)
    stock_sub = stock_sub.group_by(ProductStock.product_id).subquery()

    cost_sub = db.query(
        ProductAvgCost.product_id,
        func.max(ProductAvgCost.avg_cost).label("avg_cost")
    )
    if store_id:
        cost_sub = cost_sub.filter(ProductAvgCost.store_id == store_id)
    cost_sub = cost_sub.group_by(ProductAvgCost.product_id).subquery()

    query = db.query(
        Product.id.label("product_id"),
        Product.barcode.label("barcode"),
        Product.name.label("name"),
        Product.created_at.label("product_created_at"),
        Category.name.label("category_name"),
        Unit.name.label("unit_name"),
        RackShelf.code.label("rack_code"),
        func.coalesce(stock_sub.c.total_stock_qty, 0).label("stock_qty"),
        func.coalesce(cost_sub.c.avg_cost, Product.buy_price, 0.0).label("unit_cost"),
    ).select_from(Product)\
     .join(stock_sub, Product.id == stock_sub.c.product_id)\
     .outerjoin(Category, Product.category_id == Category.id)\
     .outerjoin(Unit, Product.unit_id == Unit.id)\
     .outerjoin(RackShelf, Product.rack_id == RackShelf.id)\
     .outerjoin(cost_sub, Product.id == cost_sub.c.product_id)\
     .outerjoin(recent_sale_sub, Product.id == recent_sale_sub.c.product_id)\
     .filter(
         Product.is_active == True,
         recent_sale_sub.c.product_id.is_(None),
         func.coalesce(Product.created_at, cutoff_dt) <= cutoff_dt,
     )

    if category_id:
        query = query.filter(Product.category_id == category_id)

    cand_rows = query.order_by(
        (stock_sub.c.total_stock_qty * func.coalesce(cost_sub.c.avg_cost, Product.buy_price, 0.0)).desc(),
        stock_sub.c.total_stock_qty.desc(),
    ).limit(limit).all()

    # Ambil tanggal jual terakhir hanya untuk <= limit produk pemenang (terindeks lewat idx_td_prod_trx)
    last_sold_map = {}
    if cand_rows:
        cand_pids = [r.product_id for r in cand_rows]
        ls_q = db.query(
            TransactionDetail.product_id,
            func.max(Transaction.created_at).label("last_sold_at"),
        ).join(Transaction, TransactionDetail.transaction_id == Transaction.id).filter(
            TransactionDetail.product_id.in_(cand_pids),
            Transaction.status.notin_(["REFUNDED", "RETUR", "VOID"]),
        )
        if store_id:
            ls_q = ls_q.filter(Transaction.store_id == store_id)
        last_sold_map = {pid: dt for pid, dt in ls_q.group_by(TransactionDetail.product_id).all()}

    show_cost = can_view_cost(current_user)
    items = []
    total_dead_capital = 0.0
    total_dead_qty = 0.0
    category_trapped = {}
    tier_counts = {"30_days": 0, "60_days": 0, "90_days": 0, "never_sold": 0}

    for r in cand_rows:
        last_dt = last_sold_map.get(r.product_id)
        if last_dt is not None:
            last_date = last_dt.date() if isinstance(last_dt, datetime) else last_dt
            days_inactive = (today - last_date).days
            never_sold = False
            last_sold_str = last_date.strftime("%Y-%m-%d")
        else:
            created_dt = r.product_created_at or datetime.combine(today - timedelta(days=days_threshold + 1), datetime.min.time())
            created_date = created_dt.date() if isinstance(created_dt, datetime) else created_dt
            days_inactive = max(1, (today - created_date).days)
            never_sold = True
            last_sold_str = "Belum Pernah"

        if days_inactive < days_threshold:
            continue

        stock_qty = float(r.stock_qty or 0)
        unit_cost = float(r.unit_cost or 0) if show_cost else 0.0
        trapped_val = round(stock_qty * unit_cost, 2) if show_cost else 0.0

        total_dead_capital += trapped_val
        total_dead_qty += stock_qty

        cat_name = r.category_name or "Umum"
        category_trapped[cat_name] = category_trapped.get(cat_name, 0.0) + trapped_val

        if never_sold:
            recommendation = "Evaluasi Display / Delisting"
            tier_counts["never_sold"] += 1
        elif days_inactive >= 90:
            recommendation = "Clearance Sale / Retur Supplier"
            tier_counts["90_days"] += 1
        elif days_inactive >= 60:
            recommendation = "Bundle Promo / Diskon Khusus"
            tier_counts["60_days"] += 1
        else:
            recommendation = "Reposisi Rak / Cek Visibilitas"
            tier_counts["30_days"] += 1

        items.append({
            "product_id": r.product_id,
            "barcode": r.barcode,
            "name": r.name,
            "category": cat_name,
            "unit": r.unit_name or "PCS",
            "rack_code": r.rack_code or "-",
            "stock_qty": stock_qty,
            "unit_cost": unit_cost,
            "trapped_capital": trapped_val,
            "last_sold_date": last_sold_str,
            "days_inactive": days_inactive,
            "never_sold": never_sold,
            "recommendation": recommendation
        })

    items.sort(key=lambda x: x["trapped_capital"], reverse=True)
    top_cat = max(category_trapped.items(), key=lambda x: x[1])[0] if category_trapped else "-"

    return {
        "days_threshold": days_threshold,
        "as_of_date": today.strftime("%Y-%m-%d"),
        "summary": {
            "total_dead_skus": len(items),
            "total_dead_qty": total_dead_qty,
            "total_trapped_capital": round(total_dead_capital, 2),
            "top_trapped_category": top_cat,
            "tier_counts": tier_counts
        },
        "items": items
    }


@router.get("/analytics/cashier-audit")
def get_cashier_audit_analysis(
    store_id: Optional[int] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    current_user: User = Depends(require_permission(["eod_z_report", "report_sales", "report_financial", "settings_rbac"])),
    db: Session = Depends(get_db)
):
    """
    🔍 Laporan Audit Anomali Kasir & Pencegahan Kebocoran (Loss Prevention).
    Memantau variansi fisik kas laci (shortage/overage), frekuensi pembatalan transaksi (void),
    dan retur penjualan per kasir untuk mitigasi risiko kecurangan.
    """
    today = get_today_wib()
    store_id = resolve_scoped_store_id(current_user, store_id)
    if not start_date:
        start_dt = datetime.combine(today.replace(day=1), datetime.min.time())
    else:
        start_dt = datetime.combine(_parse_dash_date(start_date, "start_date"), datetime.min.time())
    
    if not end_date:
        end_dt = datetime.combine(today + timedelta(days=1), datetime.min.time())
    else:
        end_dt = datetime.combine(_parse_dash_date(end_date, "end_date") + timedelta(days=1), datetime.min.time())

    shift_total_sales_expr = (
        func.coalesce(ShiftLog.total_cash_sales, 0) +
        func.coalesce(ShiftLog.total_qris_sales, 0) +
        func.coalesce(ShiftLog.total_debit_sales, 0) +
        func.coalesce(ShiftLog.total_credit_sales, 0)
    )

    shift_q = db.query(
        ShiftLog.user_id,
        func.count(ShiftLog.id).label("shift_count"),
        func.coalesce(func.sum(shift_total_sales_expr), 0).label("shift_sales"),
        func.coalesce(func.sum(case((ShiftLog.discrepancy_amount < 0, func.abs(ShiftLog.discrepancy_amount)), else_=0)), 0).label("shortage"),
        func.coalesce(func.sum(case((ShiftLog.discrepancy_amount > 0, ShiftLog.discrepancy_amount), else_=0)), 0).label("overage"),
        func.coalesce(func.sum(ShiftLog.discrepancy_amount), 0).label("net_diff")
    ).filter(
        ShiftLog.start_time >= start_dt,
        ShiftLog.start_time < end_dt
    )
    if store_id:
        shift_q = shift_q.filter(ShiftLog.store_id == store_id)
    shift_results = {r.user_id: r for r in shift_q.group_by(ShiftLog.user_id).all()}

    trx_q = db.query(
        Transaction.user_id.label("cashier_id"),
        func.count(Transaction.id).label("total_trxs"),
        func.coalesce(func.sum(case((Transaction.status.notin_(["REFUNDED", "RETUR", "VOID"]), Transaction.grand_total), else_=0)), 0).label("normal_sales"),
        func.coalesce(func.sum(case((Transaction.status.notin_(["REFUNDED", "RETUR", "VOID"]), Transaction.tax), else_=0)), 0).label("total_tax"),
        func.coalesce(func.sum(case((Transaction.status.notin_(["REFUNDED", "RETUR", "VOID"]), Transaction.dpp), else_=0)), 0).label("total_dpp"),
        func.coalesce(func.sum(case((Transaction.status == "VOID", 1), else_=0)), 0).label("void_count"),
        func.coalesce(func.sum(case((Transaction.status == "VOID", Transaction.grand_total), else_=0)), 0).label("void_amount")
    ).filter(
        Transaction.created_at >= start_dt,
        Transaction.created_at < end_dt
    )
    if store_id:
        trx_q = trx_q.filter(Transaction.store_id == store_id)
    trx_results = {r.cashier_id: r for r in trx_q.group_by(Transaction.user_id).all()}

    from app.routers.pos_router import POS_CART_VOID_ACTIONS, parse_cart_void_audit_row

    cv_q = db.query(AuditLog).filter(
        AuditLog.entity_type == "POS_CART",
        AuditLog.action.in_(POS_CART_VOID_ACTIONS),
        AuditLog.created_at >= start_dt,
        AuditLog.created_at < end_dt,
    )
    if store_id:
        cv_q = cv_q.filter(AuditLog.store_id == store_id)
    cart_void_by_user = {}
    for al_row in cv_q.all():
        if al_row.user_id is None:
            continue
        parsed_cv = parse_cart_void_audit_row(al_row)
        bucket = cart_void_by_user.setdefault(al_row.user_id, {"count": 0, "amount": 0.0})
        bucket["count"] += 1
        bucket["amount"] += float(parsed_cv.get("void_amount") or 0.0)

    all_user_ids = set(shift_results.keys()) | set(trx_results.keys()) | set(cart_void_by_user.keys())
    users = db.query(User).filter(User.id.in_(all_user_ids)).all() if all_user_ids else []
    user_map = {u.id: u for u in users}

    items = []
    total_shortage = 0.0
    total_overage = 0.0
    total_void_amount = 0.0
    total_void_count = 0
    total_cart_void_count = 0
    total_cart_void_amount = 0.0
    total_tax_collected = 0.0
    total_dpp_collected = 0.0
    high_risk_count = 0

    for uid in all_user_ids:
        u = user_map.get(uid)
        username = u.username if u else f"User#{uid}"
        full_name = u.full_name if u else username

        sr = shift_results.get(uid)
        tr = trx_results.get(uid)
        cv = cart_void_by_user.get(uid)

        shift_count = int(sr.shift_count or 0) if sr else 0
        shortage = float(sr.shortage or 0) if sr else 0.0
        overage = float(sr.overage or 0) if sr else 0.0
        net_diff = float(sr.net_diff or 0) if sr else 0.0

        total_trxs = int(tr.total_trxs or 0) if tr else 0
        normal_sales = float(tr.normal_sales or 0) if tr else 0.0
        tax_amt = float(tr.total_tax or 0) if tr else 0.0
        dpp_amt = float(tr.total_dpp or 0) if tr else 0.0
        void_count = int(tr.void_count or 0) if tr else 0
        void_amt = float(tr.void_amount or 0) if tr else 0.0
        cart_void_count = int(cv["count"]) if cv else 0
        cart_void_amt = round(float(cv["amount"]), 2) if cv else 0.0

        void_rate = round((void_count / total_trxs * 100), 2) if total_trxs > 0 else 0.0

        total_shortage += shortage
        total_overage += overage
        total_void_amount += void_amt
        total_void_count += void_count
        total_cart_void_count += cart_void_count
        total_cart_void_amount += cart_void_amt
        total_tax_collected += tax_amt
        total_dpp_collected += dpp_amt

        if void_rate >= 5.0 or shortage >= 100000 or cart_void_count >= 25 or cart_void_amt >= 1000000:
            risk_level = "TINGGI"
            high_risk_count += 1
        elif void_rate >= 2.0 or shortage >= 25000 or cart_void_count >= 10 or cart_void_amt >= 250000:
            risk_level = "SEDANG"
        else:
            risk_level = "NORMAL"

        items.append({
            "user_id": uid,
            "username": username,
            "full_name": full_name,
            "shifts_count": shift_count,
            "total_transactions": total_trxs,
            "total_sales": normal_sales,
            "total_tax": tax_amt,
            "total_dpp": dpp_amt,
            "shortage": shortage,
            "overage": overage,
            "net_difference": net_diff,
            "void_count": void_count,
            "void_amount": void_amt,
            "void_rate_pct": void_rate,
            "cart_void_count": cart_void_count,
            "cart_void_amount": cart_void_amt,
            "risk_level": risk_level
        })

    risk_rank = {"TINGGI": 1, "SEDANG": 2, "NORMAL": 3}
    items.sort(key=lambda x: (risk_rank.get(x["risk_level"], 9), -x["shortage"], -x["cart_void_amount"], -x["void_amount"]))

    return {
        "start_date": start_dt.strftime("%Y-%m-%d"),
        "end_date": (end_dt - timedelta(days=1)).strftime("%Y-%m-%d"),
        "summary": {
            "total_cashiers_audited": len(items),
            "total_shifts": sum(i["shifts_count"] for i in items),
            "total_tax_collected": round(total_tax_collected, 2),
            "total_dpp_collected": round(total_dpp_collected, 2),
            "total_shortage": round(total_shortage, 2),
            "total_overage": round(total_overage, 2),
            "total_void_amount": round(total_void_amount, 2),
            "total_void_count": total_void_count,
            "total_cart_void_count": total_cart_void_count,
            "total_cart_void_amount": round(total_cart_void_amount, 2),
            "high_risk_cashiers": high_risk_count
        },
        "items": items
    }


@router.get("/analytics/expiring-batches")
def get_expiring_batches_report(
    store_id: Optional[int] = None,
    days_threshold: int = Query(30, ge=1, le=180),
    current_user: User = Depends(require_permission(["report_stock_card", "inventory_opname", "report_financial"])),
    db: Session = Depends(get_db)
):
    """
    ⚠️ Laporan Batch Produk Mendekati Tanggal Kedaluwarsa (FIFO-allocated Near Expiry Alert).
    """
    from app.services.owner_insights_service import compute_fifo_expiring_batches

    store_id = resolve_scoped_store_id(current_user, store_id)
    return compute_fifo_expiring_batches(
        db=db,
        store_id=store_id,
        days_threshold=days_threshold,
        show_cost=can_view_cost(current_user),
    )


@router.get("/analytics/sales-targets")
def get_sales_targets(
    store_id: Optional[int] = None,
    year: Optional[int] = Query(None, ge=2020, le=2100),
    month: Optional[int] = Query(None, ge=1, le=12),
    current_user: User = Depends(require_permission(["dashboard_analytics", "report_sales", "report_financial"])),
    db: Session = Depends(get_db),
):
    from app.models import SalesTarget

    today = get_today_wib()
    eff_store = resolve_scoped_store_id(current_user, store_id)
    q = db.query(SalesTarget).filter(
        SalesTarget.period_year == (year or today.year),
        SalesTarget.period_month == (month or today.month),
    )
    if eff_store is not None:
        q = q.filter(SalesTarget.store_id == eff_store)
    rows = q.order_by(SalesTarget.store_id.asc()).all()
    return [
        {
            "id": r.id,
            "store_id": r.store_id,
            "period_year": r.period_year,
            "period_month": r.period_month,
            "target_revenue": float(r.target_revenue or 0),
            "target_gross_margin_pct": float(r.target_gross_margin_pct or 20.0),
            "max_opex_ratio_pct": float(r.max_opex_ratio_pct or 15.0),
            "notes": r.notes or "",
        }
        for r in rows
    ]


@router.put("/analytics/sales-targets")
def upsert_sales_target(
    payload: SalesTargetUpsertSchema,
    current_user: User = Depends(require_permission(["report_financial", "settings_profile"])),
    db: Session = Depends(get_db),
):
    from app.models import SalesTarget, WarehouseStore
    from app.utils.money import quantize_money, to_decimal

    target_store = resolve_scoped_store_id(current_user, payload.store_id)
    if target_store is None:
        first_store = db.query(WarehouseStore.id).order_by(WarehouseStore.id.asc()).first()
        if not first_store:
            raise HTTPException(status_code=400, detail="Belum ada cabang toko terdaftar.")
        target_store = int(first_store[0])

    existing = db.query(SalesTarget).filter(
        SalesTarget.store_id == target_store,
        SalesTarget.period_year == payload.period_year,
        SalesTarget.period_month == payload.period_month,
    ).first()
    if existing:
        existing.target_revenue = quantize_money(to_decimal(payload.target_revenue))
        existing.target_gross_margin_pct = quantize_money(to_decimal(payload.target_gross_margin_pct))
        existing.max_opex_ratio_pct = quantize_money(to_decimal(payload.max_opex_ratio_pct))
        existing.notes = (payload.notes or "").strip() or None
        existing.updated_by = current_user.id
        existing.updated_at = get_now_wib_naive()
        rec = existing
    else:
        rec = SalesTarget(
            store_id=target_store,
            period_year=payload.period_year,
            period_month=payload.period_month,
            target_revenue=quantize_money(to_decimal(payload.target_revenue)),
            target_gross_margin_pct=quantize_money(to_decimal(payload.target_gross_margin_pct)),
            max_opex_ratio_pct=quantize_money(to_decimal(payload.max_opex_ratio_pct)),
            notes=(payload.notes or "").strip() or None,
            updated_by=current_user.id,
            updated_at=get_now_wib_naive(),
        )
        db.add(rec)
    db.commit()
    db.refresh(rec)
    return {
        "id": rec.id,
        "store_id": rec.store_id,
        "period_year": rec.period_year,
        "period_month": rec.period_month,
        "target_revenue": float(rec.target_revenue or 0),
        "target_gross_margin_pct": float(rec.target_gross_margin_pct or 20.0),
        "max_opex_ratio_pct": float(rec.max_opex_ratio_pct or 15.0),
        "notes": rec.notes or "",
    }


@router.get("/analytics/target-planner")
def get_owner_target_planner(
    store_id: Optional[int] = None,
    year: Optional[int] = Query(None, ge=2020, le=2100),
    month: Optional[int] = Query(None, ge=1, le=12),
    current_user: User = Depends(require_permission(["report_sales", "report_financial"])),
    db: Session = Depends(get_db),
):
    """🎯 Perencanaan Target Bulanan, Proyeksi Run-Rate, Pola Kalender, & Segmentasi Member."""
    from app.services.owner_insights_service import compute_target_planner

    today = get_today_wib()
    eff_store = resolve_scoped_store_id(current_user, store_id)
    return compute_target_planner(
        db=db,
        store_id=eff_store,
        year=year or today.year,
        month=month or today.month,
        show_cost=can_view_cost(current_user),
        show_customer_phone=has_permission(current_user, "master_customers"),
    )


@router.get("/analytics/promo-advisor")
def get_owner_promo_advisor(
    store_id: Optional[int] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    limit: int = Query(100, ge=1, le=500),
    current_user: User = Depends(require_permission(["report_sales", "report_financial", "master_promos"])),
    db: Session = Depends(get_db),
):
    """🏷️ Rekomendasi Item Promosi (Near-Expiry, Overstock, Margin Tinggi, Bundling) & ROI Promo."""
    from app.services.owner_insights_service import compute_promo_advisor

    eff_store = resolve_scoped_store_id(current_user, store_id)
    d_start = _parse_dash_date(start_date, "start_date") if start_date else None
    d_end = _parse_dash_date(end_date, "end_date") if end_date else None
    return compute_promo_advisor(
        db=db,
        store_id=eff_store,
        start_date=d_start,
        end_date=d_end,
        show_cost=can_view_cost(current_user),
        limit=limit,
    )


@router.get("/analytics/staffing-heatmap")
def get_owner_staffing_heatmap(
    store_id: Optional[int] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    current_user: User = Depends(require_permission(["report_sales", "report_financial", "attendance_manage"])),
    db: Session = Depends(get_db),
):
    """⏰ Matriks Jam Sibuk x Hari vs Kehadiran & Lembur Staf untuk Optimasi Jadwal Kerja."""
    from app.services.owner_insights_service import compute_staffing_heatmap

    eff_store = resolve_scoped_store_id(current_user, store_id)
    d_start = _parse_dash_date(start_date, "start_date") if start_date else None
    d_end = _parse_dash_date(end_date, "end_date") if end_date else None
    return compute_staffing_heatmap(
        db=db,
        store_id=eff_store,
        start_date=d_start,
        end_date=d_end,
        show_cost=can_view_cost(current_user),
    )


@router.get("/analytics/cost-efficiency")
def get_owner_cost_efficiency(
    store_id: Optional[int] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    current_user: User = Depends(require_permission(["report_financial"])),
    db: Session = Depends(get_db),
):
    """💰 Analisis Efisiensi Biaya GL & Kebocoran Laba (Shrinkage, Shortage, Dead Stock, Lembur)."""
    from app.services.owner_insights_service import compute_cost_efficiency

    eff_store = resolve_scoped_store_id(current_user, store_id)
    d_start = _parse_dash_date(start_date, "start_date") if start_date else None
    d_end = _parse_dash_date(end_date, "end_date") if end_date else None
    return compute_cost_efficiency(
        db=db,
        store_id=eff_store,
        start_date=d_start,
        end_date=d_end,
        show_cost=can_view_cost(current_user),
    )

