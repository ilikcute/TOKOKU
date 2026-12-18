"""
Service analitik pengambilan keputusan Owner (Pusat Keputusan Owner):
1. Target Penjualan, Proyeksi Run-Rate, Pola Kalender, & Segmentasi Member (RFM-lite)
2. Rekomendasi Item Promosi (FIFO Near-Expiry, Overstock, Margin Tinggi, Bundling, ROI Promo)
3. Heatmap Jam Sibuk x Hari vs Kehadiran & Lembur Staf (Efisiensi Jam Kerja)
4. Efisiensi Biaya GL & Kebocoran Laba (Shrinkage, Shortage/Void, Dead Stock, Lembur)
"""

import calendar
from collections import defaultdict
from datetime import date, datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy import and_, asc, case, desc, extract, func, or_
from sqlalchemy.orm import Session, aliased

from app.models import (
    AccountTypeEnum,
    CashMovement,
    CashMovementEnum,
    Category,
    Customer,
    EmployeeAttendance,
    EmployeeOvertime,
    EmployeeSchedule,
    GoodsReceipt,
    GoodsReceiptDetail,
    JournalSourceTypeEnum,
    MovementTypeEnum,
    Product,
    ProductAvgCost,
    ProductStock,
    Promotion,
    RequestStatusEnum,
    Role,
    SalesReturn,
    SalesReturnDetail,
    SalesTarget,
    ShiftLog,
    StockMovement,
    Transaction,
    TransactionDetail,
    Unit,
    User,
)
from app.services.financial_report_service import get_account_balances
from app.services.journal_service import AP_AR_CASH_CATEGORIES, ex_tax_line_revenue_expr
from app.utils.timezone import get_today_wib

_DAY_NAMES_ID = ("Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu", "Minggu")
_EXCLUDED_TRX_STATUSES = ("REFUNDED", "RETUR", "VOID")


def _clamp_window(start_date: Optional[date], end_date: Optional[date], default_days: int = 30, max_days: int = 90) -> tuple[date, date]:
    today = get_today_wib()
    d_end = end_date or today
    d_start = start_date or (d_end - timedelta(days=default_days - 1))
    if d_start > d_end:
        d_start, d_end = d_end, d_start
    if (d_end - d_start).days + 1 > max_days:
        # shortcut: batasi rentang maksimum 90 hari agar query self-join/heatmap tetap cepat di katalog besar
        d_start = d_end - timedelta(days=max_days - 1)
    return d_start, d_end


def _round_up_5000(val: float) -> float:
    if val <= 0:
        return 0.0
    return float(((int(val) + 4999) // 5000) * 5000)


def _active_trx_status_filter():
    return or_(Transaction.status.is_(None), Transaction.status.notin_(_EXCLUDED_TRX_STATUSES))


def _mask_phone(phone: Optional[str]) -> Optional[str]:
    if not phone:
        return phone
    s = str(phone).strip()
    if len(s) <= 4:
        return "*" * len(s)
    if len(s) <= 8:
        return s[:2] + ("*" * (len(s) - 4)) + s[-2:]
    return s[:4] + ("*" * (len(s) - 8)) + s[-4:]


def _build_stock_valuation_subquery(db: Session, store_id: Optional[int]):
    """Subquery stok & nilai HPP tertimbang per cabang (menghindari inflasi MAX(avg_cost) lintas cabang)."""
    per_store_q = db.query(
        ProductStock.warehouse_store_id.label("store_id"),
        ProductStock.product_id.label("product_id"),
        func.coalesce(func.sum(ProductStock.stock_qty), 0).label("s_qty"),
    )
    if store_id:
        per_store_q = per_store_q.filter(ProductStock.warehouse_store_id == store_id)
    per_store_sub = (
        per_store_q.group_by(ProductStock.warehouse_store_id, ProductStock.product_id)
        .having(func.coalesce(func.sum(ProductStock.stock_qty), 0) > 0)
        .subquery()
    )
    eff_unit_cost = func.coalesce(func.nullif(ProductAvgCost.avg_cost, 0), Product.buy_price, 0.0)
    return (
        db.query(
            per_store_sub.c.product_id.label("product_id"),
            func.coalesce(func.sum(per_store_sub.c.s_qty), 0).label("stock_qty"),
            func.coalesce(func.sum(per_store_sub.c.s_qty * eff_unit_cost), 0).label("stock_value"),
        )
        .select_from(per_store_sub)
        .join(Product, Product.id == per_store_sub.c.product_id)
        .outerjoin(
            ProductAvgCost,
            and_(
                ProductAvgCost.product_id == per_store_sub.c.product_id,
                ProductAvgCost.store_id == per_store_sub.c.store_id,
            ),
        )
        .group_by(per_store_sub.c.product_id)
        .subquery()
    )


def _load_user_hourly_rates(db: Session) -> Dict[int, float]:
    return {
        uid: (float(ur or 0) if float(ur or 0) > 0 else float(rr or 0))
        for uid, ur, rr in db.query(User.id, User.hourly_cost_rate, Role.hourly_cost_rate)
        .outerjoin(Role, User.role_id == Role.id)
        .all()
    }


def _compute_approved_overtime(
    db: Session,
    store_id: Optional[int],
    d_start: date,
    d_end: date,
    show_cost: bool,
    user_rates: Optional[Dict[int, float]] = None,
) -> Tuple[float, Optional[float]]:
    ot_q = db.query(EmployeeOvertime.user_id, EmployeeOvertime.planned_minutes).filter(
        EmployeeOvertime.overtime_date >= d_start,
        EmployeeOvertime.overtime_date <= d_end,
        EmployeeOvertime.status == RequestStatusEnum.APPROVED,
    )
    if store_id:
        ot_q = ot_q.filter(EmployeeOvertime.store_id == store_id)
    ot_rows = ot_q.all()
    ot_hours = round(sum(float(m or 0) / 60.0 for _, m in ot_rows), 2)
    if not show_cost:
        return ot_hours, None
    rates = user_rates if user_rates is not None else (_load_user_hourly_rates(db) if ot_rows else {})
    ot_cost = round(sum((float(m or 0) / 60.0) * rates.get(uid, 0.0) for uid, m in ot_rows), 2)
    return ot_hours, ot_cost


def _weighted_target_metrics(targets) -> Tuple[float, float]:
    if not targets:
        return 20.0, 15.0
    weights = [max(0.0, float(t.target_revenue or 0.0)) for t in targets]
    tot_w = sum(weights)
    if tot_w > 0:
        margin_pct = sum(float(t.target_gross_margin_pct or 20.0) * w for t, w in zip(targets, weights)) / tot_w
        opex_pct = sum(float(t.max_opex_ratio_pct or 15.0) * w for t, w in zip(targets, weights)) / tot_w
    else:
        margin_pct = sum(float(t.target_gross_margin_pct or 20.0) for t in targets) / len(targets)
        opex_pct = sum(float(t.max_opex_ratio_pct or 15.0) for t in targets) / len(targets)
    return round(margin_pct, 2), round(opex_pct, 2)


def _period_sales_and_cogs(
    db: Session,
    start_dt: datetime,
    end_dt: datetime,
    store_id: Optional[int],
    include_cogs: bool,
) -> Dict[str, float]:
    trx_filters = [
        Transaction.created_at >= start_dt,
        Transaction.created_at < end_dt,
        _active_trx_status_filter(),
        Transaction.grand_total >= 0,
    ]
    if store_id:
        trx_filters.append(Transaction.store_id == store_id)

    t_row = db.query(
        func.coalesce(func.sum(Transaction.grand_total), 0).label("gross"),
        func.coalesce(func.sum(Transaction.tax), 0).label("tax"),
        func.count(Transaction.id).label("cnt"),
    ).filter(*trx_filters).first()

    ret_filters = [
        SalesReturn.created_at >= start_dt,
        SalesReturn.created_at < end_dt,
        or_(SalesReturn.status.is_(None), SalesReturn.status != "CANCELLED"),
    ]
    if store_id:
        ret_filters.append(SalesReturn.store_id == store_id)
    r_row = db.query(
        func.coalesce(func.sum(SalesReturn.total_amount), 0).label("ret_gross"),
        func.coalesce(func.sum(SalesReturn.tax_amount), 0).label("ret_tax"),
    ).filter(*ret_filters).first()

    gross_sales = float(t_row.gross or 0) - float(r_row.ret_gross or 0)
    net_revenue = (float(t_row.gross or 0) - float(t_row.tax or 0)) - (float(r_row.ret_gross or 0) - float(r_row.ret_tax or 0))
    trx_count = int(t_row.cnt or 0)

    total_cogs = 0.0
    if include_cogs:
        cogs_q = db.query(
            func.coalesce(
                func.sum(case(
                    (and_(TransactionDetail.line_cost.isnot(None), TransactionDetail.line_cost > 0), TransactionDetail.line_cost),
                    else_=(TransactionDetail.qty * func.coalesce(Product.buy_price, 0.0)),
                )),
                0,
            )
        ).select_from(TransactionDetail).join(
            Transaction, TransactionDetail.transaction_id == Transaction.id
        ).join(
            Product, TransactionDetail.product_id == Product.id
        ).filter(*trx_filters)
        ret_cogs_q = db.query(
            func.coalesce(
                func.sum(case(
                    (and_(SalesReturnDetail.line_cost.isnot(None), SalesReturnDetail.line_cost > 0), SalesReturnDetail.line_cost),
                    else_=(SalesReturnDetail.return_qty * func.coalesce(Product.buy_price, 0.0)),
                )),
                0,
            )
        ).select_from(SalesReturnDetail).join(
            SalesReturn, SalesReturnDetail.return_id == SalesReturn.id
        ).join(
            Product, SalesReturnDetail.product_id == Product.id
        ).filter(*ret_filters)
        total_cogs = max(0.0, float(cogs_q.scalar() or 0) - float(ret_cogs_q.scalar() or 0))

    gross_profit = (net_revenue - total_cogs) if include_cogs else 0.0
    gross_margin_pct = round((gross_profit / net_revenue * 100.0), 2) if (include_cogs and net_revenue > 0) else 0.0
    return {
        "gross_sales": round(gross_sales, 2),
        "net_revenue": round(net_revenue, 2),
        "trx_count": trx_count,
        "total_cogs": round(total_cogs, 2),
        "gross_profit": round(gross_profit, 2),
        "gross_margin_pct": gross_margin_pct,
    }


def compute_fifo_expiring_batches(
    db: Session,
    store_id: Optional[int],
    days_threshold: int = 30,
    show_cost: bool = True,
    today: Optional[date] = None,
    limit: int = 100,
) -> Dict[str, Any]:
    """
    Alokasikan sisa ProductStock secara FIFO (stok tersisa dianggap berasal dari penerimaan terbaru)
    agar batch lama yang sudah habis terjual tidak dihitung ganda sebagai risiko kedaluwarsa.
    """
    today = today or get_today_wib()
    max_expiry = today + timedelta(days=days_threshold)

    stock_q = db.query(
        ProductStock.warehouse_store_id.label("store_id"),
        ProductStock.product_id.label("product_id"),
        func.coalesce(func.sum(ProductStock.stock_qty), 0).label("current_stock"),
    )
    if store_id:
        stock_q = stock_q.filter(ProductStock.warehouse_store_id == store_id)
    stock_sub = stock_q.group_by(
        ProductStock.warehouse_store_id, ProductStock.product_id
    ).having(func.coalesce(func.sum(ProductStock.stock_qty), 0) > 0).subquery()

    # Prioritaskan item dengan tanggal kadaluarsa terdekat (termasuk yang sudah lewat/kritis)
    cand_q = db.query(
        GoodsReceiptDetail.product_id,
        func.min(GoodsReceiptDetail.expiry_date).label("earliest_exp"),
    ).join(
        GoodsReceipt, GoodsReceiptDetail.receipt_id == GoodsReceipt.id
    ).join(
        stock_sub,
        and_(
            GoodsReceiptDetail.product_id == stock_sub.c.product_id,
            GoodsReceipt.store_id == stock_sub.c.store_id,
        ),
    ).filter(
        GoodsReceiptDetail.expiry_date.isnot(None),
        GoodsReceiptDetail.expiry_date <= max_expiry,
    )
    if store_id:
        cand_q = cand_q.filter(GoodsReceipt.store_id == store_id)
    cand_pids = [
        r[0] for r in cand_q.group_by(GoodsReceiptDetail.product_id)
        .order_by(asc("earliest_exp")).limit(1000).all()
    ]

    if not cand_pids:
        return {
            "as_of_date": today.strftime("%Y-%m-%d"),
            "days_threshold": days_threshold,
            "summary": {"total_expiring_batches": 0, "total_at_risk_value": 0.0},
            "items": [],
        }

    batch_q = db.query(
        GoodsReceipt.store_id.label("store_id"),
        Product.id.label("product_id"),
        Product.barcode.label("barcode"),
        Product.name.label("name"),
        Product.sell_price.label("sell_price"),
        Category.name.label("category_name"),
        Unit.name.label("unit_name"),
        GoodsReceiptDetail.id.label("grd_id"),
        GoodsReceiptDetail.batch_no,
        GoodsReceiptDetail.expiry_date,
        GoodsReceiptDetail.received_qty,
        GoodsReceiptDetail.buy_price,
        GoodsReceipt.receipt_date,
        stock_sub.c.current_stock,
    ).select_from(GoodsReceiptDetail).join(
        GoodsReceipt, GoodsReceiptDetail.receipt_id == GoodsReceipt.id
    ).join(
        Product, GoodsReceiptDetail.product_id == Product.id
    ).join(
        stock_sub,
        and_(
            GoodsReceiptDetail.product_id == stock_sub.c.product_id,
            GoodsReceipt.store_id == stock_sub.c.store_id,
        ),
    ).outerjoin(
        Category, Product.category_id == Category.id
    ).outerjoin(
        Unit, Product.unit_id == Unit.id
    ).filter(
        GoodsReceiptDetail.product_id.in_(cand_pids)
    )
    if store_id:
        batch_q = batch_q.filter(GoodsReceipt.store_id == store_id)

    all_batches = batch_q.order_by(
        GoodsReceipt.store_id.asc(),
        GoodsReceiptDetail.product_id.asc(),
        GoodsReceipt.receipt_date.desc(),
        GoodsReceiptDetail.id.desc(),
    ).all()

    by_prod: Dict[Tuple[int, int], List[Any]] = defaultdict(list)
    for row in all_batches:
        by_prod[(row.store_id, row.product_id)].append(row)

    items: List[Dict[str, Any]] = []
    for (_sid, pid), rows in by_prod.items():
        remaining = float(rows[0].current_stock or 0.0)
        for r in rows:
            if remaining <= 0:
                break
            rec_qty = max(0.0, float(r.received_qty or 0.0))
            alloc = min(remaining, rec_qty) if rec_qty > 0 else remaining
            remaining = max(0.0, remaining - alloc)
            if r.expiry_date is None or r.expiry_date > max_expiry or alloc <= 0:
                continue
            days_left = (r.expiry_date - today).days
            cost = float(r.buy_price or 0.0) if show_cost else 0.0
            risk_val = round(alloc * cost, 2) if show_cost else 0.0
            status_label = "EXPIRED" if days_left < 0 else ("KRITIS (<7 hr)" if days_left <= 7 else "PERINGATAN")
            suggested_action = (
                "Tarik dari Rak / Retur Supplier"
                if days_left < 0
                else ("Diskon Clearance 30-50%" if days_left <= 7 else ("Diskon 15-25% / Bundling" if days_left <= 30 else "Diskon 10-15%"))
            )
            items.append({
                "product_id": r.product_id,
                "barcode": r.barcode,
                "name": r.name,
                "category": r.category_name or "Umum",
                "unit": r.unit_name or "PCS",
                "batch_no": r.batch_no or "-",
                "expiry_date": r.expiry_date.strftime("%Y-%m-%d"),
                "days_left": days_left,
                "stock_qty": round(alloc, 3),
                "sell_price": float(r.sell_price or 0.0),
                "unit_cost": cost,
                "at_risk_value": risk_val,
                "status": status_label,
                "recommendation": suggested_action,
            })

    items.sort(key=lambda x: (x["days_left"], -x["at_risk_value"]))
    total_batches = len(items)
    total_risk = round(sum(x["at_risk_value"] for x in items), 2)
    items = items[:limit]
    return {
        "as_of_date": today.strftime("%Y-%m-%d"),
        "days_threshold": days_threshold,
        "summary": {
            "total_expiring_batches": total_batches,
            "total_at_risk_value": total_risk,
        },
        "items": items,
    }


def compute_target_planner(
    db: Session,
    store_id: Optional[int],
    year: int,
    month: int,
    show_cost: bool = True,
    show_customer_phone: bool = True,
) -> Dict[str, Any]:
    today = get_today_wib()
    days_in_month = calendar.monthrange(year, month)[1]
    m_start = date(year, month, 1)
    m_end = date(year, month, days_in_month)
    start_dt = datetime.combine(m_start, datetime.min.time())
    end_dt = datetime.combine(m_end + timedelta(days=1), datetime.min.time())

    if today < m_start:
        days_elapsed = 0
        days_remaining = days_in_month
    elif today > m_end:
        days_elapsed = days_in_month
        days_remaining = 0
    else:
        days_elapsed = (today - m_start).days + 1
        days_remaining = max(0, days_in_month - days_elapsed)

    # Target penjualan (per cabang atau agregat semua cabang)
    tq = db.query(SalesTarget).filter(SalesTarget.period_year == year, SalesTarget.period_month == month)
    if store_id:
        tq = tq.filter(SalesTarget.store_id == store_id)
    targets = tq.all()
    target_revenue = round(sum(float(t.target_revenue or 0) for t in targets), 2)
    target_margin_pct, max_opex_pct = _weighted_target_metrics(targets)
    target_notes = targets[0].notes if (len(targets) == 1 and targets[0].notes) else ""

    perf = _period_sales_and_cogs(db, start_dt, end_dt, store_id, include_cogs=show_cost)
    mtd_sales = perf["gross_sales"]
    mtd_trx = perf["trx_count"]
    avg_basket = round(mtd_sales / mtd_trx, 0) if mtd_trx > 0 else 0.0
    daily_avg = round(mtd_sales / days_elapsed, 2) if days_elapsed > 0 else 0.0
    projected_sales = round(daily_avg * days_in_month, 2) if days_elapsed > 0 else 0.0
    gap_to_target = round(max(0.0, target_revenue - mtd_sales), 2) if target_revenue > 0 else 0.0
    required_daily = round(gap_to_target / days_remaining, 2) if (gap_to_target > 0 and days_remaining > 0) else gap_to_target
    achievement_pct = round((mtd_sales / target_revenue * 100.0), 1) if target_revenue > 0 else 0.0

    if target_revenue <= 0:
        pace_status = "BELUM_SET_TARGET"
    elif projected_sales >= target_revenue or mtd_sales >= target_revenue:
        pace_status = "ON_TRACK"
    elif projected_sales >= target_revenue * 0.85:
        pace_status = "PERLU_DORONGAN"
    else:
        pace_status = "TERTINGGAL"

    # Pola kalender 60 hari terakhir hingga akhir periode (Payday vs Mid-Month, Weekday vs Weekend, Senin-Minggu)
    pat_end = min(today, m_end)
    pat_start = pat_end - timedelta(days=59)
    pat_q = db.query(
        func.date(Transaction.created_at).label("d"),
        func.coalesce(func.sum(Transaction.grand_total), 0).label("sales"),
        func.count(Transaction.id).label("cnt"),
    ).filter(
        Transaction.created_at >= datetime.combine(pat_start, datetime.min.time()),
        Transaction.created_at < datetime.combine(pat_end + timedelta(days=1), datetime.min.time()),
        _active_trx_status_filter(),
        Transaction.grand_total >= 0,
    )
    if store_id:
        pat_q = pat_q.filter(Transaction.store_id == store_id)
    pat_rows = pat_q.group_by(func.date(Transaction.created_at)).all()

    dow_totals = {i: {"sales": 0.0, "cnt": 0, "days": 0} for i in range(7)}
    payday_sales, payday_days = 0.0, 0
    mid_sales, mid_days = 0.0, 0
    weekday_sales, weekday_days = 0.0, 0
    weekend_sales, weekend_days = 0.0, 0

    for r in pat_rows:
        if r.d is None:
            continue
        dt_val = datetime.strptime(r.d, "%Y-%m-%d").date() if isinstance(r.d, str) else r.d
        s = float(r.sales or 0)
        c = int(r.cnt or 0)
        wd = dt_val.weekday()
        dow_totals[wd]["sales"] += s
        dow_totals[wd]["cnt"] += c
        dow_totals[wd]["days"] += 1
        if dt_val.day >= 25 or dt_val.day <= 5:
            payday_sales += s
            payday_days += 1
        else:
            mid_sales += s
            mid_days += 1
        if wd >= 5:
            weekend_sales += s
            weekend_days += 1
        else:
            weekday_sales += s
            weekday_days += 1

    day_of_week_stats = []
    for wd in range(7):
        d_cnt = dow_totals[wd]["days"]
        day_of_week_stats.append({
            "weekday": wd,
            "day_name": _DAY_NAMES_ID[wd],
            "avg_sales": round(dow_totals[wd]["sales"] / d_cnt, 2) if d_cnt > 0 else 0.0,
            "avg_trx": round(dow_totals[wd]["cnt"] / d_cnt, 1) if d_cnt > 0 else 0.0,
            "sample_days": d_cnt,
        })
    active_dows = [d for d in day_of_week_stats if d["sample_days"] > 0]
    weakest_day = min(active_dows, key=lambda x: x["avg_sales"]) if active_dows else None
    strongest_day = max(active_dows, key=lambda x: x["avg_sales"]) if active_dows else None

    calendar_pattern = {
        "payday_avg_sales": round(payday_sales / payday_days, 2) if payday_days > 0 else 0.0,
        "mid_month_avg_sales": round(mid_sales / mid_days, 2) if mid_days > 0 else 0.0,
        "weekday_avg_sales": round(weekday_sales / weekday_days, 2) if weekday_days > 0 else 0.0,
        "weekend_avg_sales": round(weekend_sales / weekend_days, 2) if weekend_days > 0 else 0.0,
        "weakest_day": weakest_day["day_name"] if weakest_day else "-",
        "strongest_day": strongest_day["day_name"] if strongest_day else "-",
        "by_day_of_week": day_of_week_stats,
    }

    # Segmentasi Member RFM-lite (agregasi SQL penuh atas seluruh member aktif, lalu detail top 500 -> 150)
    cutoff_30 = today - timedelta(days=30)
    cutoff_60 = today - timedelta(days=60)
    seg_expr = case(
        (Customer.last_transaction_date.is_(None), "NEVER"),
        (func.date(Customer.last_transaction_date) >= cutoff_30, "ACTIVE"),
        (func.date(Customer.last_transaction_date) >= cutoff_60, "COOLING"),
        else_="DORMANT",
    )
    seg_counts = {"ACTIVE": 0, "COOLING": 0, "DORMANT": 0, "NEVER": 0}
    for seg_val, cnt_val in (
        db.query(seg_expr.label("seg"), func.count(Customer.id))
        .filter(Customer.is_active == True)
        .group_by(seg_expr)
        .all()
    ):
        if seg_val in seg_counts:
            seg_counts[seg_val] = int(cnt_val or 0)

    customers = db.query(Customer).filter(Customer.is_active == True).order_by(desc(Customer.total_spent)).limit(500).all()
    target_members = []
    for c in customers:
        if c.last_transaction_date:
            last_d = c.last_transaction_date.date() if isinstance(c.last_transaction_date, datetime) else c.last_transaction_date
            days_idle = max(0, (today - last_d).days)
            last_str = last_d.strftime("%Y-%m-%d")
            if days_idle <= 30:
                seg = "ACTIVE"
                act = "Pertahankan via Poin / Upsell Bundling"
            elif days_idle <= 60:
                seg = "COOLING"
                act = "Kirim Voucher WA Comeback (Diskon 5-10%)"
            else:
                seg = "DORMANT"
                act = "Re-Aktivasi Prioritas: Promo Tebus Murah / Poin Ganda"
        else:
            days_idle = 999
            last_str = "Belum Pernah"
            seg = "NEVER"
            act = "Promo Belanja Pertama Member Baru"
        tier_str = c.tier.value if hasattr(c.tier, "value") else str(c.tier or "REGULAR")
        target_members.append({
            "customer_id": c.id,
            "code": c.code,
            "name": c.name,
            "phone": c.phone if show_customer_phone else _mask_phone(c.phone),
            "tier": tier_str,
            "total_spent": float(c.total_spent or 0),
            "total_transactions": int(c.total_transactions or 0),
            "points_balance": int(c.points_balance or 0),
            "last_transaction_date": last_str,
            "days_inactive": days_idle if days_idle < 999 else None,
            "segment": seg,
            "suggested_action": act,
        })

    seg_priority = {"DORMANT": 1, "COOLING": 2, "ACTIVE": 3, "NEVER": 4}
    target_members.sort(key=lambda x: (seg_priority.get(x["segment"], 9), -x["total_spent"]))
    target_members = target_members[:150]

    # Rekomendasi Event & Kegiatan berbasis angka aktual
    recommendations = []
    if target_revenue <= 0:
        recommendations.append({
            "priority": "TINGGI",
            "event_type": "Penetapan Target",
            "title": "Tetapkan Target Omset Bulanan Cabang",
            "reason": f"Target {month:02d}/{year} belum diisi; realisasi berjalan Rp {mtd_sales:,.0f} ({mtd_trx} transaksi).",
            "action": "Isi Target Omset & Margin di panel atas agar sistem menghitung kekurangan harian otomatis.",
        })
    elif gap_to_target > 0 and days_remaining > 0:
        min_purch_suggest = _round_up_5000(avg_basket * 1.25) if avg_basket > 0 else 50000.0
        recommendations.append({
            "priority": "TINGGI" if pace_status == "TERTINGGAL" else "SEDANG",
            "event_type": "Kejar Target (Basket Lift)",
            "title": f"Promo Minimal Belanja Rp {min_purch_suggest:,.0f}",
            "reason": f"Sisa gap Rp {gap_to_target:,.0f} dalam {days_remaining} hari (butuh Rp {required_daily:,.0f}/hari vs rata-rata Rp {daily_avg:,.0f}/hari).",
            "action": f"Buat promo MIN_PURCHASE minimal Rp {min_purch_suggest:,.0f} (+25% di atas rata-rata keranjang Rp {avg_basket:,.0f}) untuk mendongkrak nilai struk.",
        })

    if weakest_day and strongest_day and weakest_day["avg_sales"] < strongest_day["avg_sales"] * 0.8:
        recommendations.append({
            "priority": "SEDANG",
            "event_type": "Event Hari Sepi",
            "title": f"Flash Sale / Poin Ganda Setiap {weakest_day['day_name']}",
            "reason": f"Rata-rata omset {weakest_day['day_name']} (Rp {weakest_day['avg_sales']:,.0f}) jauh di bawah {strongest_day['day_name']} (Rp {strongest_day['avg_sales']:,.0f}).",
            "action": f"Jalankan promo khusus {weakest_day['day_name']} pada kategori kebutuhan harian untuk meratakan traffic.",
        })

    dormant_cnt = seg_counts["DORMANT"] + seg_counts["COOLING"]
    if dormant_cnt > 0:
        recommendations.append({
            "priority": "TINGGI" if dormant_cnt >= 10 else "SEDANG",
            "event_type": "Re-Aktivasi Member",
            "title": f"Campaign WA Comeback ke {dormant_cnt} Member Pasif",
            "reason": f"Terdapat {seg_counts['DORMANT']} member dormant (>60 hr) dan {seg_counts['COOLING']} mulai pasif (31-60 hr).",
            "action": "Ekspor CSV daftar member di bawah lalu kirim penawaran khusus member atau bonus poin akhir pekan.",
        })

    if calendar_pattern["payday_avg_sales"] > 0 and calendar_pattern["mid_month_avg_sales"] > 0:
        if calendar_pattern["mid_month_avg_sales"] < calendar_pattern["payday_avg_sales"] * 0.85:
            recommendations.append({
                "priority": "SEDANG",
                "event_type": "Event Tengah Bulan",
                "title": "Promo Paket Hemat Tengah Bulan (Tgl 10-20)",
                "reason": f"Rata-rata tengah bulan (Rp {calendar_pattern['mid_month_avg_sales']:,.0f}) turun dibanding periode gajian (Rp {calendar_pattern['payday_avg_sales']:,.0f}).",
                "action": "Tawarkan paket hemat/bundling sembako & snack di minggu ke-2 dan ke-3.",
            })

    return {
        "period_year": year,
        "period_month": month,
        "target": {
            "target_revenue": target_revenue,
            "target_gross_margin_pct": target_margin_pct,
            "max_opex_ratio_pct": max_opex_pct,
            "notes": target_notes,
        },
        "summary": {
            "mtd_sales": mtd_sales,
            "mtd_net_revenue": perf["net_revenue"],
            "mtd_gross_profit": perf["gross_profit"] if show_cost else None,
            "mtd_gross_margin_pct": perf["gross_margin_pct"] if show_cost else None,
            "mtd_transactions": mtd_trx,
            "avg_basket_size": avg_basket,
            "days_in_month": days_in_month,
            "days_elapsed": days_elapsed,
            "days_remaining": days_remaining,
            "daily_avg_sales": daily_avg,
            "projected_sales": projected_sales,
            "gap_to_target": gap_to_target,
            "required_daily_sales": required_daily,
            "achievement_pct": achievement_pct,
            "pace_status": pace_status,
        },
        "calendar_pattern": calendar_pattern,
        "member_segments": seg_counts,
        "target_members": target_members,
        "recommendations": recommendations,
    }


def compute_promo_advisor(
    db: Session,
    store_id: Optional[int],
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    show_cost: bool = True,
    limit: int = 100,
) -> Dict[str, Any]:
    d_start, d_end = _clamp_window(start_date, end_date, default_days=30, max_days=90)
    window_days = max(1, (d_end - d_start).days + 1)
    start_dt = datetime.combine(d_start, datetime.min.time())
    end_dt = datetime.combine(d_end + timedelta(days=1), datetime.min.time())

    # 1. Near-Expiry (FIFO-allocated)
    exp_res = compute_fifo_expiring_batches(db, store_id, days_threshold=45, show_cost=show_cost, limit=limit)

    # 2 & 3. Overstock / Slow-Moving & High-Margin Low-Velocity (valuasi tertimbang per cabang)
    val_sub = _build_stock_valuation_subquery(db, store_id)

    sales_q = db.query(
        TransactionDetail.product_id,
        func.coalesce(func.sum(TransactionDetail.qty), 0).label("sold_qty"),
        func.coalesce(func.sum(TransactionDetail.subtotal), 0).label("sold_rev"),
    ).join(Transaction, TransactionDetail.transaction_id == Transaction.id).filter(
        Transaction.created_at >= start_dt,
        Transaction.created_at < end_dt,
        _active_trx_status_filter(),
        TransactionDetail.is_reward == False,
    )
    if store_id:
        sales_q = sales_q.filter(Transaction.store_id == store_id)
    sales_sub = sales_q.group_by(TransactionDetail.product_id).subquery()

    unit_cost_expr = func.coalesce(val_sub.c.stock_value / func.nullif(val_sub.c.stock_qty, 0), Product.buy_price, 0.0)
    rows = db.query(
        Product.id,
        Product.barcode,
        Product.name,
        Product.sell_price,
        Product.max_display_stock,
        Product.max_warehouse_stock,
        Product.target_coverage_days,
        Category.name.label("cat_name"),
        Unit.name.label("unit_name"),
        val_sub.c.stock_qty,
        val_sub.c.stock_value,
        unit_cost_expr.label("unit_cost"),
        func.coalesce(sales_sub.c.sold_qty, 0).label("sold_qty"),
        func.coalesce(sales_sub.c.sold_rev, 0).label("sold_rev"),
    ).select_from(Product).join(
        val_sub, Product.id == val_sub.c.product_id
    ).outerjoin(
        sales_sub, Product.id == sales_sub.c.product_id
    ).outerjoin(
        Category, Product.category_id == Category.id
    ).outerjoin(
        Unit, Product.unit_id == Unit.id
    ).filter(Product.is_active == True).order_by(
        val_sub.c.stock_value.desc()
    ).limit(1500).all()

    overstock_items = []
    high_margin_items = []
    for r in rows:
        stk = float(r.stock_qty or 0)
        sold = float(r.sold_qty or 0)
        sell_p = float(r.sell_price or 0)
        cost_p = float(r.unit_cost or 0)
        avg_daily = sold / window_days
        dos = round(stk / avg_daily, 1) if avg_daily > 0 else 999.0
        max_cap = float((r.max_display_stock or 0) + (r.max_warehouse_stock or 0))
        cov_target = max(14, int(r.target_coverage_days or 14))
        margin_pct = round(((sell_p - cost_p) / sell_p * 100.0), 1) if (sell_p > 0 and cost_p > 0) else 0.0
        trapped_val = round(float(r.stock_value or 0), 2) if show_cost else 0.0

        is_over_cap = max_cap > 0 and stk > max_cap
        is_slow_dos = dos > max(45.0, cov_target * 2.5)
        if is_over_cap or is_slow_dos:
            if not show_cost:
                rec = "Promo Bundling / Clearance Bertahap"
            else:
                rec = "Promo Bundling / Grosir Bertingkat" if margin_pct >= 20 else "Clearance Diskon 10-20% (Jaga Floor HPP)"
            overstock_items.append({
                "product_id": r.id,
                "barcode": r.barcode,
                "name": r.name,
                "category": r.cat_name or "Umum",
                "unit": r.unit_name or "PCS",
                "stock_qty": round(stk, 3),
                "sold_qty": round(sold, 3),
                "days_of_supply": dos if dos < 999 else None,
                "sell_price": sell_p,
                "unit_cost": cost_p if show_cost else 0.0,
                "margin_pct": margin_pct if show_cost else None,
                "trapped_capital": trapped_val,
                "recommendation": rec,
            })

        if show_cost and margin_pct >= 25.0 and avg_daily <= 0.5 and stk >= 5:
            safe_disc = min(15, max(5, int(margin_pct // 3)))
            high_margin_items.append({
                "product_id": r.id,
                "barcode": r.barcode,
                "name": r.name,
                "category": r.cat_name or "Umum",
                "unit": r.unit_name or "PCS",
                "stock_qty": round(stk, 3),
                "sold_qty": round(sold, 3),
                "sell_price": sell_p,
                "unit_cost": cost_p,
                "margin_pct": margin_pct,
                "trapped_capital": trapped_val,
                "recommendation": f"Aman Diskon {safe_disc}% / Display Kasir (Sisa Margin >= {round(margin_pct - safe_disc, 1)}%)",
            })

    overstock_items.sort(key=lambda x: (-x["trapped_capital"], -(x["days_of_supply"] or 999)))
    high_margin_items.sort(key=lambda x: (-x["margin_pct"], -x["trapped_capital"]))
    overstock_items = overstock_items[:limit]
    high_margin_items = high_margin_items[:limit]

    # 4. Pasangan Bundling (Market Basket Analysis — dibatasi maks 5.000 struk terbaru agar self-join tetap ringan)
    cand_trx_q = db.query(Transaction.id.label("trx_id")).filter(
        Transaction.created_at >= start_dt,
        Transaction.created_at < end_dt,
        _active_trx_status_filter(),
    )
    if store_id:
        cand_trx_q = cand_trx_q.filter(Transaction.store_id == store_id)
    cand_trx_sub = cand_trx_q.order_by(Transaction.id.desc()).limit(5000).subquery()

    d1 = aliased(TransactionDetail)
    d2 = aliased(TransactionDetail)
    p1 = aliased(Product)
    p2 = aliased(Product)
    pair_q = db.query(
        d1.product_id.label("pid_a"),
        p1.name.label("name_a"),
        p1.barcode.label("barcode_a"),
        p1.sell_price.label("price_a"),
        d2.product_id.label("pid_b"),
        p2.name.label("name_b"),
        p2.barcode.label("barcode_b"),
        p2.sell_price.label("price_b"),
        func.count(func.distinct(d1.transaction_id)).label("pair_count"),
        func.avg(Transaction.grand_total).label("avg_basket"),
    ).select_from(d1).join(
        cand_trx_sub, d1.transaction_id == cand_trx_sub.c.trx_id
    ).join(
        d2, and_(d1.transaction_id == d2.transaction_id, d1.product_id < d2.product_id)
    ).join(
        Transaction, d1.transaction_id == Transaction.id
    ).join(
        p1, d1.product_id == p1.id
    ).join(
        p2, d2.product_id == p2.id
    ).filter(
        d1.is_reward == False,
        d2.is_reward == False,
    )
    pair_rows = pair_q.group_by(
        d1.product_id, p1.name, p1.barcode, p1.sell_price,
        d2.product_id, p2.name, p2.barcode, p2.sell_price,
    ).having(func.count(func.distinct(d1.transaction_id)) >= 2).order_by(desc("pair_count")).limit(25).all()

    bundling_pairs = [
        {
            "product_a_id": pr.pid_a,
            "product_a_name": pr.name_a,
            "product_a_barcode": pr.barcode_a,
            "product_b_id": pr.pid_b,
            "product_b_name": pr.name_b,
            "product_b_barcode": pr.barcode_b,
            "pair_count": int(pr.pair_count or 0),
            "combined_price": round(float(pr.price_a or 0) + float(pr.price_b or 0), 2),
            "avg_basket_value": round(float(pr.avg_basket or 0), 2),
            "recommendation": f"Buat Paket Bundling / Dekatkan Rak ({int(pr.pair_count)} struk bersama)",
        }
        for pr in pair_rows
    ]

    # 5. Evaluasi ROI Promosi aktual (berdasarkan TransactionDetail.promotion_id)
    roi_q = db.query(
        Promotion.id.label("promo_id"),
        Promotion.code.label("promo_code"),
        Promotion.name.label("promo_name"),
        Promotion.promo_type.label("promo_type"),
        func.count(func.distinct(TransactionDetail.transaction_id)).label("trx_count"),
        func.coalesce(func.sum(TransactionDetail.qty), 0).label("qty_sold"),
        func.coalesce(func.sum(TransactionDetail.discount_amount), 0).label("total_discount"),
        func.coalesce(func.sum(ex_tax_line_revenue_expr(TransactionDetail)), 0).label("net_revenue"),
        func.coalesce(
            func.sum(case(
                (TransactionDetail.line_cost > 0, TransactionDetail.line_cost),
                else_=TransactionDetail.qty * func.coalesce(Product.buy_price, 0.0),
            )),
            0,
        ).label("total_cogs"),
    ).select_from(TransactionDetail).join(
        Transaction, TransactionDetail.transaction_id == Transaction.id
    ).join(
        Promotion, TransactionDetail.promotion_id == Promotion.id
    ).join(
        Product, TransactionDetail.product_id == Product.id
    ).filter(
        Transaction.created_at >= start_dt,
        Transaction.created_at < end_dt,
        _active_trx_status_filter(),
        TransactionDetail.promotion_id.isnot(None),
    )
    if store_id:
        roi_q = roi_q.filter(Transaction.store_id == store_id)
    roi_rows = roi_q.group_by(Promotion.id, Promotion.code, Promotion.name, Promotion.promo_type).order_by(desc("net_revenue")).all()

    promo_roi = []
    for rr in roi_rows:
        net_rev = float(rr.net_revenue or 0)
        disc_tot = float(rr.total_discount or 0)
        cogs = float(rr.total_cogs or 0) if show_cost else 0.0
        gp = (net_rev - cogs) if show_cost else 0.0
        m_pct = round((gp / net_rev * 100.0), 1) if (show_cost and net_rev > 0) else 0.0
        p_type = rr.promo_type.value if hasattr(rr.promo_type, "value") else str(rr.promo_type)
        verdict = "EFEKTIF" if (not show_cost or m_pct >= 12.0) else ("MARGIN_TIPIS" if gp >= 0 else "RUGI")
        promo_roi.append({
            "promo_id": rr.promo_id,
            "promo_code": rr.promo_code,
            "promo_name": rr.promo_name,
            "promo_type": p_type,
            "trx_count": int(rr.trx_count or 0),
            "qty_sold": round(float(rr.qty_sold or 0), 3),
            "total_discount": round(disc_tot, 2),
            "net_revenue": round(net_rev, 2),
            "total_cogs": round(cogs, 2) if show_cost else None,
            "gross_profit": round(gp, 2) if show_cost else None,
            "post_promo_margin_pct": m_pct if show_cost else None,
            "verdict": verdict,
        })

    # Ringkasan diskon historis tanpa promotion_id (transaksi sebelum MIG-250 / diskon member)
    legacy_disc_q = db.query(
        func.count(Transaction.id),
        func.coalesce(func.sum(Transaction.discount_promo), 0),
    ).filter(
        Transaction.created_at >= start_dt,
        Transaction.created_at < end_dt,
        _active_trx_status_filter(),
        Transaction.discount_promo > 0,
    )
    if store_id:
        legacy_disc_q = legacy_disc_q.filter(Transaction.store_id == store_id)
    ld_cnt, ld_amt = legacy_disc_q.first() or (0, 0)

    return {
        "start_date": d_start.strftime("%Y-%m-%d"),
        "end_date": d_end.strftime("%Y-%m-%d"),
        "summary": {
            "near_expiry_count": exp_res["summary"]["total_expiring_batches"],
            "near_expiry_value": exp_res["summary"]["total_at_risk_value"],
            "overstock_count": len(overstock_items),
            "overstock_capital": round(sum(x["trapped_capital"] for x in overstock_items), 2),
            "high_margin_count": len(high_margin_items),
            "bundling_pairs_count": len(bundling_pairs),
            "tracked_promos_count": len(promo_roi),
            "total_discounted_trxs": int(ld_cnt or 0),
            "total_discount_given": round(float(ld_amt or 0), 2),
        },
        "near_expiry": exp_res["items"],
        "overstock": overstock_items,
        "high_margin_low_vel": high_margin_items,
        "bundling_pairs": bundling_pairs,
        "promo_roi": promo_roi,
    }


def _parse_hh_range(start_str: Optional[str], end_str: Optional[str]) -> List[Tuple[int, int]]:
    """Kembalikan list (day_offset, hour); jam setelah tengah malam pada shift overnight mendapat day_offset=1."""
    try:
        sh = int(str(start_str or "08:00").split(":")[0])
        eh = int(str(end_str or "16:00").split(":")[0])
    except (ValueError, IndexError):
        return []
    sh = max(0, min(23, sh))
    eh = max(0, min(24, eh))
    if eh <= sh:
        return [(0, h) for h in range(sh, 24)] + [(1, h) for h in range(0, eh)]
    return [(0, h) for h in range(sh, eh)]


def compute_staffing_heatmap(
    db: Session,
    store_id: Optional[int],
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    show_cost: bool = True,
) -> Dict[str, Any]:
    d_start, d_end = _clamp_window(start_date, end_date, default_days=30, max_days=90)
    start_dt = datetime.combine(d_start, datetime.min.time())
    end_dt = datetime.combine(d_end + timedelta(days=1), datetime.min.time())

    # Hitung jumlah kemunculan tiap hari (Senin..Minggu) di rentang tanggal
    weekday_occurrences = {i: 0 for i in range(7)}
    cur = d_start
    while cur <= d_end:
        weekday_occurrences[cur.weekday()] += 1
        cur += timedelta(days=1)

    # 1. Traffic transaksi per (tanggal, jam) -> konversi ke (weekday, jam) yang 100% portabel MySQL & SQLite
    trx_q = db.query(
        func.date(Transaction.created_at).label("d"),
        extract("hour", Transaction.created_at).label("h"),
        func.count(Transaction.id).label("cnt"),
        func.coalesce(func.sum(Transaction.grand_total), 0).label("sales"),
    ).filter(
        Transaction.created_at >= start_dt,
        Transaction.created_at < end_dt,
        _active_trx_status_filter(),
        Transaction.grand_total >= 0,
    )
    if store_id:
        trx_q = trx_q.filter(Transaction.store_id == store_id)
    trx_rows = trx_q.group_by(func.date(Transaction.created_at), extract("hour", Transaction.created_at)).all()

    slot_trx = defaultdict(int)
    slot_sales = defaultdict(float)
    for r in trx_rows:
        if r.d is None or r.h is None:
            continue
        dt_val = datetime.strptime(r.d, "%Y-%m-%d").date() if isinstance(r.d, str) else r.d
        key = (dt_val.weekday(), int(r.h))
        slot_trx[key] += int(r.cnt or 0)
        slot_sales[key] += float(r.sales or 0)

    # 2. Peta tarif biaya/jam karyawan (User.hourly_cost_rate fallback Role.hourly_cost_rate)
    user_rates = _load_user_hourly_rates(db)

    # 3. Kehadiran aktual (EmployeeAttendance), fallback EmployeeSchedule bila absensi kosong
    att_q = db.query(EmployeeAttendance).filter(
        EmployeeAttendance.attendance_date >= d_start,
        EmployeeAttendance.attendance_date <= d_end,
        EmployeeAttendance.check_in_time.isnot(None),
    )
    if store_id:
        att_q = att_q.filter(EmployeeAttendance.store_id == store_id)
    att_rows = att_q.all()

    slot_staff_hours = defaultdict(float)
    slot_labor_cost = defaultdict(float)
    covered_dates = set()
    coverage_source = "attendance"

    for att in att_rows:
        if not att.check_in_time:
            continue
        covered_dates.add((att.store_id, att.attendance_date))
        ci = att.check_in_time
        co = att.check_out_time or (ci + timedelta(hours=8))
        if co <= ci:
            co = ci + timedelta(hours=1)
        rate = user_rates.get(att.user_id, 0.0)
        # Iterasi tiap jam dengan prorata durasi aktual (dibatasi max 24 slot per log)
        hr_cursor = ci.replace(minute=0, second=0, microsecond=0)
        steps = 0
        while hr_cursor < co and steps < 24:
            slot_end = hr_cursor + timedelta(hours=1)
            overlap_hrs = max(0.0, (min(co, slot_end) - max(ci, hr_cursor)).total_seconds() / 3600.0)
            if overlap_hrs > 0:
                key = (hr_cursor.weekday(), hr_cursor.hour)
                slot_staff_hours[key] += overlap_hrs
                slot_labor_cost[key] += rate * overlap_hrs
            hr_cursor = slot_end
            steps += 1

    # Fallback jadwal per (store_id, tanggal) yang belum ada scan absensi
    sch_q = db.query(EmployeeSchedule).filter(
        EmployeeSchedule.schedule_date >= d_start,
        EmployeeSchedule.schedule_date <= d_end,
    )
    if store_id:
        sch_q = sch_q.filter(EmployeeSchedule.store_id == store_id)
    sch_rows = sch_q.all()
    if sch_rows and not covered_dates:
        coverage_source = "schedule"
    elif sch_rows:
        coverage_source = "attendance+schedule"

    for sch in sch_rows:
        if (sch.store_id, sch.schedule_date) in covered_dates:
            continue
        wd = sch.schedule_date.weekday()
        rate = user_rates.get(sch.user_id, 0.0)
        for day_off, h in _parse_hh_range(sch.start_time, sch.end_time):
            slot_key = ((wd + day_off) % 7, h)
            slot_staff_hours[slot_key] += 1.0
            slot_labor_cost[slot_key] += rate

    # 4. Lembur yang disetujui (EmployeeOvertime APPROVED)
    total_ot_hours, est_ot_cost = _compute_approved_overtime(db, store_id, d_start, d_end, show_cost, user_rates=user_rates)

    # 5. Bangun slot aktif & klasifikasi rekomendasi
    all_keys = sorted(set(slot_trx.keys()) | set(slot_staff_hours.keys()))
    raw_slots = []
    for wd, hr in all_keys:
        occ = max(1, weekday_occurrences[wd])
        avg_trx = round(slot_trx[(wd, hr)] / occ, 2)
        avg_sales = round(slot_sales[(wd, hr)] / occ, 2)
        avg_staff = round(slot_staff_hours[(wd, hr)] / occ, 2)
        avg_labor_cost = round(slot_labor_cost[(wd, hr)] / occ, 2) if show_cost else 0.0
        trx_per_staff = round(avg_trx / avg_staff, 2) if avg_staff > 0 else avg_trx
        sales_per_staff = round(avg_sales / avg_staff, 2) if avg_staff > 0 else avg_sales
        labor_ratio_pct = round((avg_labor_cost / avg_sales * 100.0), 1) if (show_cost and avg_sales > 0 and avg_labor_cost > 0) else 0.0
        raw_slots.append({
            "weekday": wd,
            "day_name": _DAY_NAMES_ID[wd],
            "hour": hr,
            "hour_label": f"{hr:02d}:00-{hr:02d}:59",
            "total_trx": slot_trx[(wd, hr)],
            "avg_trx": avg_trx,
            "avg_sales": avg_sales,
            "avg_staff": avg_staff,
            "trx_per_staff_hour": trx_per_staff,
            "sales_per_staff_hour": sales_per_staff,
            "est_labor_cost_hour": avg_labor_cost if show_cost else None,
            "labor_cost_ratio_pct": labor_ratio_pct if show_cost else None,
        })

    staffed_loads = [s["trx_per_staff_hour"] for s in raw_slots if s["avg_staff"] > 0 and s["avg_trx"] > 0]
    baseline_load = round(sum(staffed_loads) / len(staffed_loads), 2) if staffed_loads else 6.0
    high_load_cutoff = max(10.0, baseline_load * 1.5)

    understaffed_cnt = 0
    overstaffed_cnt = 0
    for s in raw_slots:
        if (s["avg_staff"] <= 0 and s["avg_trx"] >= 3.0) or (s["avg_trx"] >= 4.0 and s["trx_per_staff_hour"] >= high_load_cutoff):
            s["status"] = "TAMBAH STAF"
            s["recommendation"] = "Tambah 1 kasir / geser jadwal masuk ke jam ini"
            understaffed_cnt += 1
        elif s["avg_staff"] >= 2.0 and s["trx_per_staff_hour"] <= 2.0 and s["avg_trx"] < 4.0:
            s["status"] = "KURANGI JAM"
            s["recommendation"] = "Realokasi staf ke jam sibuk / hindari lembur di slot ini"
            overstaffed_cnt += 1
        else:
            s["status"] = "IDEAL"
            s["recommendation"] = "Komposisi staf sudah seimbang"

    status_rank = {"TAMBAH STAF": 1, "KURANGI JAM": 2, "IDEAL": 3}
    raw_slots.sort(key=lambda x: (status_rank.get(x["status"], 9), -x["avg_trx"], -x["avg_sales"]))

    busiest = max(raw_slots, key=lambda x: (x["avg_trx"], x["avg_sales"])) if raw_slots else None
    quietest_staffed = min(
        [s for s in raw_slots if s["avg_staff"] > 0],
        key=lambda x: (x["avg_trx"], -x["avg_staff"]),
        default=None,
    )

    return {
        "start_date": d_start.strftime("%Y-%m-%d"),
        "end_date": d_end.strftime("%Y-%m-%d"),
        "coverage_source": coverage_source,
        "summary": {
            "busiest_slot": f"{busiest['day_name']} {busiest['hour_label']} ({busiest['avg_trx']} trx/jam)" if busiest else "-",
            "quietest_staffed_slot": (
                f"{quietest_staffed['day_name']} {quietest_staffed['hour_label']} ({quietest_staffed['avg_staff']} staf, {quietest_staffed['avg_trx']} trx)"
                if quietest_staffed
                else "-"
            ),
            "understaffed_slots": understaffed_cnt,
            "overstaffed_slots": overstaffed_cnt,
            "baseline_trx_per_staff_hour": baseline_load,
            "total_overtime_hours": total_ot_hours,
            "estimated_overtime_cost": est_ot_cost,
        },
        "slots": raw_slots,
    }


def compute_cost_efficiency(
    db: Session,
    store_id: Optional[int],
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    show_cost: bool = True,
) -> Dict[str, Any]:
    d_start, d_end = _clamp_window(start_date, end_date, default_days=30, max_days=90)
    span_days = max(1, (d_end - d_start).days + 1)
    prev_end = d_start - timedelta(days=1)
    prev_start = prev_end - timedelta(days=span_days - 1)

    cur_start_dt = datetime.combine(d_start, datetime.min.time())
    cur_end_dt = datetime.combine(d_end + timedelta(days=1), datetime.min.time())
    prev_start_dt = datetime.combine(prev_start, datetime.min.time())
    prev_end_dt = datetime.combine(prev_end + timedelta(days=1), datetime.min.time())

    cur_perf = _period_sales_and_cogs(db, cur_start_dt, cur_end_dt, store_id, include_cogs=show_cost)
    prev_perf = _period_sales_and_cogs(db, prev_start_dt, prev_end_dt, store_id, include_cogs=show_cost)
    net_rev = cur_perf["net_revenue"]

    # 1. Beban Operasional GL (6xxx / BEBAN selain 5101 HPP; kecualikan EOM_CLOSING agar bulan tutup tetap akurat)
    cur_gl = get_account_balances(
        db, start_date=d_start, end_date=d_end, store_id=store_id,
        account_types=[AccountTypeEnum.BEBAN],
        exclude_source_types=[JournalSourceTypeEnum.EOM_CLOSING],
    )
    prev_gl = get_account_balances(
        db, start_date=prev_start, end_date=prev_end, store_id=store_id,
        account_types=[AccountTypeEnum.BEBAN],
        exclude_source_types=[JournalSourceTypeEnum.EOM_CLOSING],
    )

    gl_items = []
    total_gl_opex = 0.0
    prev_gl_opex = 0.0
    for code in sorted(set(cur_gl.keys()) | set(prev_gl.keys())):
        if code == "5101":
            continue
        c_bal = cur_gl.get(code, {})
        p_bal = prev_gl.get(code, {})
        c_amt = max(0.0, float(c_bal.get("normal_balance_amount", 0) or 0))
        p_amt = max(0.0, float(p_bal.get("normal_balance_amount", 0) or 0))
        if c_amt == 0.0 and p_amt == 0.0:
            continue
        total_gl_opex += c_amt
        prev_gl_opex += p_amt
        ratio_pct = round((c_amt / net_rev * 100.0), 2) if net_rev > 0 else 0.0
        mom_pct = round(((c_amt - p_amt) / p_amt * 100.0), 1) if p_amt > 0 else (100.0 if c_amt > 0 else 0.0)
        gl_items.append({
            "source": "GL",
            "code": code,
            "name": c_bal.get("name") or p_bal.get("name") or code,
            "amount": round(c_amt, 2),
            "prev_amount": round(p_amt, 2),
            "ratio_to_sales_pct": ratio_pct,
            "mom_change_pct": mom_pct,
            "alert": bool(p_amt > 0 and mom_pct > 15.0),
        })

    # 2. Pengeluaran Kas Laci (CashMovement non-AP/AR) per kategori sebagai rincian operasional
    cm_q = db.query(
        func.coalesce(CashMovement.category, "Pengeluaran Kasir Lainnya").label("cat"),
        func.coalesce(func.sum(CashMovement.amount), 0).label("amt"),
    ).join(ShiftLog, CashMovement.shift_id == ShiftLog.id).filter(
        CashMovement.created_at >= cur_start_dt,
        CashMovement.created_at < cur_end_dt,
        CashMovement.movement_type.in_([CashMovementEnum.EXPENSE, CashMovementEnum.PAID_OUT]),
        or_(CashMovement.category.is_(None), CashMovement.category.notin_(AP_AR_CASH_CATEGORIES)),
    )
    if store_id:
        cm_q = cm_q.filter(ShiftLog.store_id == store_id)
    drawer_rows = cm_q.group_by("cat").order_by(desc("amt")).all()
    drawer_opex_total = round(sum(float(r.amt or 0) for r in drawer_rows), 2)
    drawer_breakdown = [
        {
            "category": r.cat,
            "amount": round(float(r.amt or 0), 2),
            "ratio_to_sales_pct": round((float(r.amt or 0) / net_rev * 100.0), 2) if net_rev > 0 else 0.0,
        }
        for r in drawer_rows
    ]

    effective_opex = round(total_gl_opex if total_gl_opex > 0 else drawer_opex_total, 2)
    opex_source = "GL" if total_gl_opex > 0 else "CASH_DRAWER"
    opex_ratio_pct = round((effective_opex / net_rev * 100.0), 2) if net_rev > 0 else 0.0

    # 3. Empat sumber kebocoran laba (Cost Leakage)
    # 3a. Stock Shrinkage (DAMAGE_WRITE_OFF + STOCK_OPNAME defisit qty < 0)
    unit_cost_expr = case(
        (and_(StockMovement.unit_cost.isnot(None), StockMovement.unit_cost > 0), StockMovement.unit_cost),
        else_=func.coalesce(Product.buy_price, 0),
    )
    shrink_q = db.query(
        func.coalesce(
            func.sum(
                case(
                    (StockMovement.movement_type == MovementTypeEnum.DAMAGE_WRITE_OFF, func.abs(StockMovement.qty) * unit_cost_expr),
                    (and_(StockMovement.movement_type == MovementTypeEnum.STOCK_OPNAME, StockMovement.qty < 0), func.abs(StockMovement.qty) * unit_cost_expr),
                    else_=0,
                )
            ),
            0,
        )
    ).select_from(StockMovement).join(Product, StockMovement.product_id == Product.id).filter(
        StockMovement.created_at >= cur_start_dt,
        StockMovement.created_at < cur_end_dt,
        StockMovement.movement_type.in_([MovementTypeEnum.DAMAGE_WRITE_OFF, MovementTypeEnum.STOCK_OPNAME]),
    )
    if store_id:
        shrink_q = shrink_q.filter(or_(StockMovement.from_store_id == store_id, StockMovement.to_store_id == store_id))
    shrinkage_value = round(float(shrink_q.scalar() or 0), 2) if show_cost else 0.0

    # 3b. Selisih kas kurang (Shortage) & Void kasir
    short_q = db.query(
        func.coalesce(func.sum(case((ShiftLog.discrepancy_amount < 0, func.abs(ShiftLog.discrepancy_amount)), else_=0)), 0)
    ).filter(ShiftLog.start_time >= cur_start_dt, ShiftLog.start_time < cur_end_dt)
    if store_id:
        short_q = short_q.filter(ShiftLog.store_id == store_id)
    cash_shortage = round(float(short_q.scalar() or 0), 2)

    void_q = db.query(
        func.count(Transaction.id),
        func.coalesce(func.sum(Transaction.grand_total), 0),
    ).filter(
        Transaction.created_at >= cur_start_dt,
        Transaction.created_at < cur_end_dt,
        Transaction.status == "VOID",
    )
    if store_id:
        void_q = void_q.filter(Transaction.store_id == store_id)
    void_count, void_amount = void_q.first() or (0, 0)
    void_count, void_amount = int(void_count or 0), round(float(void_amount or 0), 2)

    # 3c. Modal tertahan di Dead Stock (60+ hari tanpa penjualan hingga akhir periode laporan)
    dead_cutoff = datetime.combine(d_end - timedelta(days=59), datetime.min.time())
    recent_sale_q = db.query(
        TransactionDetail.product_id.label("product_id"),
    ).join(Transaction, TransactionDetail.transaction_id == Transaction.id).filter(
        _active_trx_status_filter(),
        Transaction.created_at >= dead_cutoff,
        Transaction.created_at < cur_end_dt,
    )
    if store_id:
        recent_sale_q = recent_sale_q.filter(Transaction.store_id == store_id)
    recent_sale_sub = recent_sale_q.distinct().subquery()

    dead_val_sub = _build_stock_valuation_subquery(db, store_id)
    dead_cap_q = db.query(
        func.coalesce(func.sum(dead_val_sub.c.stock_value), 0)
    ).select_from(Product).join(dead_val_sub, Product.id == dead_val_sub.c.product_id).outerjoin(
        recent_sale_sub, Product.id == recent_sale_sub.c.product_id
    ).filter(
        Product.is_active == True,
        recent_sale_sub.c.product_id.is_(None),
        func.coalesce(Product.created_at, dead_cutoff) <= dead_cutoff,
    )
    dead_stock_capital = round(float(dead_cap_q.scalar() or 0), 2) if show_cost else 0.0

    # 3d. Lembur disetujui
    ot_hours, ot_cost = _compute_approved_overtime(db, store_id, d_start, d_end, show_cost)
    ot_cost_val = float(ot_cost or 0.0)

    # Target batas rasio OPEX (rata-rata tertimbang target omset)
    tq = db.query(SalesTarget).filter(
        SalesTarget.period_year == d_end.year,
        SalesTarget.period_month == d_end.month,
        *([SalesTarget.store_id == store_id] if store_id else []),
    ).all()
    _, max_opex_budget_pct = _weighted_target_metrics(tq)

    total_direct_leakage = round(shrinkage_value + cash_shortage + ot_cost_val, 2)
    net_profit_est = round(cur_perf["gross_profit"] - effective_opex, 2) if show_cost else None
    net_margin_pct = round((net_profit_est / net_rev * 100.0), 2) if (show_cost and net_rev > 0 and net_profit_est is not None) else None

    # Saran Penghematan terurut berdasarkan dampak rupiah terbesar
    savings_tips = []
    if opex_ratio_pct > max_opex_budget_pct and net_rev > 0:
        excess = round(effective_opex - (net_rev * max_opex_budget_pct / 100.0), 2)
        savings_tips.append({
            "impact_amount": excess,
            "area": "Beban Operasional",
            "finding": f"Rasio OPEX ({opex_ratio_pct}%) melampaui batas target ({max_opex_budget_pct}%).",
            "action": f"Evaluasi pos biaya terbesar untuk memangkas Rp {excess:,.0f} agar kembali sesuai anggaran.",
        })
    for gi in sorted(gl_items, key=lambda x: -x["amount"]):
        if gi["alert"]:
            savings_tips.append({
                "impact_amount": round(gi["amount"] - gi["prev_amount"], 2),
                "area": f"Akun {gi['code']} - {gi['name']}",
                "finding": f"Lonjakan +{gi['mom_change_pct']}% dibanding periode lalu (Rp {gi['prev_amount']:,.0f} -> Rp {gi['amount']:,.0f}).",
                "action": "Audit bukti transaksi jurnal pada pos beban ini dan tetapkan batas pengeluaran mingguan.",
            })
    if shrinkage_value > 0:
        savings_tips.append({
            "impact_amount": shrinkage_value,
            "area": "Shrinkage & Barang Rusak",
            "finding": f"Kerugian stok rusak & defisit opname sebesar Rp {shrinkage_value:,.0f}.",
            "action": "Gunakan Tab Promosi untuk clearance barang mendekati kedaluwarsa lebih awal & jadwalkan KKSO parsial kategori rentan.",
        })
    if cash_shortage > 0 or void_count >= 5:
        savings_tips.append({
            "impact_amount": max(cash_shortage, void_amount),
            "area": "Audit Kasir (Shortage & Void)",
            "finding": f"Selisih kas kurang Rp {cash_shortage:,.0f} dan {void_count} void senilai Rp {void_amount:,.0f}.",
            "action": "Periksa Laporan Audit Kasir dan terapkan verifikasi supervisor ketat untuk transaksi void.",
        })
    if dead_stock_capital > 0:
        savings_tips.append({
            "impact_amount": dead_stock_capital,
            "area": "Modal Tertahan (Dead Stock 60+ hr)",
            "finding": f"Modal Rp {dead_stock_capital:,.0f} mengendap di stok tidak laku >60 hari.",
            "action": "Cairkan modal dengan promo clearance / bundling dan hentikan pembelian ulang item terkait.",
        })
    if ot_hours > 0:
        ot_finding = (
            f"Total {ot_hours} jam lembur disetujui (estimasi biaya Rp {ot_cost_val:,.0f})."
            if show_cost
            else f"Total {ot_hours} jam lembur disetujui dalam periode ini."
        )
        savings_tips.append({
            "impact_amount": ot_cost_val if show_cost else ot_hours,
            "area": "Jam Lembur Karyawan",
            "finding": ot_finding,
            "action": "Cocokkan jadwal lembur dengan Tab Jam Sibuk agar lembur hanya dipakai di slot 'TAMBAH STAF'.",
        })
    savings_tips.sort(key=lambda x: -x["impact_amount"])

    return {
        "start_date": d_start.strftime("%Y-%m-%d"),
        "end_date": d_end.strftime("%Y-%m-%d"),
        "prior_start_date": prev_start.strftime("%Y-%m-%d"),
        "prior_end_date": prev_end.strftime("%Y-%m-%d"),
        "opex_source": opex_source,
        "summary": {
            "net_revenue": net_rev,
            "prior_net_revenue": prev_perf["net_revenue"],
            "gross_profit": cur_perf["gross_profit"] if show_cost else None,
            "gross_margin_pct": cur_perf["gross_margin_pct"] if show_cost else None,
            "effective_opex": effective_opex,
            "gl_opex_total": round(total_gl_opex, 2),
            "prior_gl_opex_total": round(prev_gl_opex, 2),
            "drawer_opex_total": drawer_opex_total,
            "opex_ratio_pct": opex_ratio_pct,
            "max_opex_budget_pct": max_opex_budget_pct,
            "net_profit_est": net_profit_est,
            "net_margin_pct": net_margin_pct,
            "shrinkage_value": shrinkage_value if show_cost else None,
            "cash_shortage": cash_shortage,
            "void_count": void_count,
            "void_amount": void_amount,
            "dead_stock_capital": dead_stock_capital if show_cost else None,
            "overtime_hours": ot_hours,
            "overtime_cost": ot_cost if show_cost else None,
            "total_direct_leakage": total_direct_leakage if show_cost else cash_shortage,
        },
        "gl_expenses": gl_items,
        "drawer_expenses": drawer_breakdown,
        "savings_tips": savings_tips,
    }
