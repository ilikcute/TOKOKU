from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.orm import Session, joinedload
from sqlalchemy import func, desc, and_, or_, extract
from typing import List, Optional
from datetime import datetime, date, timedelta

from app.database import get_db
from app.models import (
    Transaction, TransactionDetail, Product, ShiftLog, ShiftStatusEnum,
    ProductStock, RackShelf, PriceTagQueue, PriceTagStatusEnum, WarehouseStore, User, Category
)
from app.auth import get_current_user

router = APIRouter(prefix="/api/dashboard", tags=["Dashboard & Analytics"])

@router.get("/summary")
def get_dashboard_summary(
    store_id: Optional[int] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    today = date.today()
    today_start = datetime.combine(today, datetime.min.time())
    tomorrow_start = today_start + timedelta(days=1)

    # 1. SQL-004: Server-Side SQL Aggregation Transaksi Hari Ini (Strictly Today)
    normal_stats = db.query(
        func.coalesce(func.sum(Transaction.grand_total), 0).label("tot_sales"),
        func.count(Transaction.id).label("tot_count")
    ).filter(
        Transaction.created_at >= today_start,
        Transaction.created_at < tomorrow_start,
        Transaction.status.notin_(["REFUNDED", "RETUR", "VOID"]),
        Transaction.grand_total >= 0
    )
    if store_id:
        normal_stats = normal_stats.filter(Transaction.store_id == store_id)
    n_row = normal_stats.first()
    today_sales = float(n_row.tot_sales if n_row else 0.0)
    normal_trxs_count = int(n_row.tot_count if n_row else 0)

    retur_stats = db.query(
        func.coalesce(func.sum(func.abs(Transaction.grand_total)), 0).label("tot_retur"),
        func.count(Transaction.id).label("retur_count")
    ).filter(
        Transaction.created_at >= today_start,
        Transaction.created_at < tomorrow_start,
        or_(Transaction.status.in_(["REFUNDED", "RETUR", "VOID"]), Transaction.grand_total < 0)
    )
    if store_id:
        retur_stats = retur_stats.filter(Transaction.store_id == store_id)
    r_row = retur_stats.first()
    today_return_amount = float(r_row.tot_retur if r_row else 0.0)
    today_return_count = int(r_row.retur_count if r_row else 0)

    pm_stats = db.query(
        Transaction.payment_method,
        func.coalesce(func.sum(Transaction.grand_total), 0).label("tot")
    ).filter(
        Transaction.created_at >= today_start,
        Transaction.created_at < tomorrow_start,
        Transaction.status.notin_(["REFUNDED", "RETUR", "VOID"]),
        Transaction.grand_total >= 0
    )
    if store_id:
        pm_stats = pm_stats.filter(Transaction.store_id == store_id)
    pm_dict = {
        (r[0].value if hasattr(r[0], "value") else str(r[0])): float(r[1])
        for r in pm_stats.group_by(Transaction.payment_method).all()
    }

    today_cash = pm_dict.get("CASH", 0.0)
    today_qris = pm_dict.get("QRIS", 0.0)
    today_edc = pm_dict.get("DEBIT", 0.0) + pm_dict.get("CREDIT", 0.0)

    # 2. Hourly Sales Distribution Hari Ini via SQL extract('hour')
    hour_expr = extract('hour', Transaction.created_at)
    hourly_query = db.query(
        hour_expr.label("h"),
        func.coalesce(func.sum(Transaction.grand_total), 0).label("sales"),
        func.count(Transaction.id).label("cnt")
    ).filter(
        Transaction.created_at >= today_start,
        Transaction.created_at < tomorrow_start,
        Transaction.status.notin_(["REFUNDED", "RETUR", "VOID"]),
        Transaction.grand_total >= 0
    )
    if store_id:
        hourly_query = hourly_query.filter(Transaction.store_id == store_id)
    hourly_rows = hourly_query.group_by(hour_expr).all()
    hourly_dict = {h: {"hour": f"{h:02d}:00", "sales": 0.0, "count": 0} for h in range(7, 23)}
    for r in hourly_rows:
        h_val = int(r.h) if r.h is not None else -1
        if h_val in hourly_dict:
            hourly_dict[h_val]["sales"] = float(r.sales or 0.0)
            hourly_dict[h_val]["count"] = int(r.cnt or 0)
    hourly_sales = list(hourly_dict.values())

    # 3. Daily Trend 7 Hari Terakhir
    seven_days_start = datetime.combine(today - timedelta(days=6), datetime.min.time())
    trend_query = db.query(
        func.date(Transaction.created_at).label("trx_date"),
        func.sum(Transaction.grand_total).label("total_sales"),
        func.count(Transaction.id).label("total_count")
    ).filter(
        Transaction.created_at >= seven_days_start,
        Transaction.created_at < tomorrow_start
    )
    if store_id:
        trend_query = trend_query.filter(Transaction.store_id == store_id)
    trend_data = {row.trx_date: (float(row.total_sales or 0), int(row.total_count or 0)) for row in trend_query.group_by(func.date(Transaction.created_at)).all()}

    daily_trend = []
    for i in range(7):
        d = (today - timedelta(days=6)) + timedelta(days=i)
        d_str = d.strftime("%Y-%m-%d")
        d_lbl = d.strftime("%d/%m")
        s_val, c_val = trend_data.get(d_str, (0.0, 0))
        daily_trend.append({"date": d_lbl, "full_date": d_str, "sales": s_val, "count": c_val})

    # 4. Breakdown Metode Pembayaran Hari Ini
    payment_breakdown = [
        {"method": "CASH (Tunai)", "code": "CASH", "total": today_cash, "pct": round(today_cash / today_sales * 100, 1) if today_sales > 0 else 0.0, "color": "#059669"},
        {"method": "QRIS Dinamis", "code": "QRIS", "total": today_qris, "pct": round(today_qris / today_sales * 100, 1) if today_sales > 0 else 0.0, "color": "#0284c7"},
        {"method": "Debit / EDC", "code": "EDC", "total": today_edc, "pct": round(today_edc / today_sales * 100, 1) if today_sales > 0 else 0.0, "color": "#d97706"},
    ]

    # 5. Distribusi Penjualan Kategori Hari Ini (Strictly Today)
    cat_query = db.query(
        func.coalesce(Category.name, "Umum / Non-Kategori").label("cat_name"),
        func.sum(TransactionDetail.subtotal).label("revenue")
    ).select_from(TransactionDetail)\
     .join(Product, Product.id == TransactionDetail.product_id)\
     .outerjoin(Category, Product.category_id == Category.id)\
     .join(Transaction, Transaction.id == TransactionDetail.transaction_id)\
     .filter(
         Transaction.created_at >= today_start,
         Transaction.created_at < tomorrow_start
     )
    if store_id:
        cat_query = cat_query.filter(Transaction.store_id == store_id)

    cat_rows = cat_query.group_by(func.coalesce(Category.name, "Umum / Non-Kategori"))\
                        .order_by(desc("revenue"))\
                        .limit(5).all()

    category_sales = []
    for row in cat_rows:
        category_sales.append({
            "category": row.cat_name or "Umum",
            "revenue": float(row.revenue or 0)
        })

    # 6. Active Shifts count
    shift_query = db.query(ShiftLog).filter(ShiftLog.status == ShiftStatusEnum.OPEN)
    if store_id:
        shift_query = shift_query.filter(ShiftLog.store_id == store_id)
    active_shifts_count = shift_query.count()

    # 7. Total Products count
    total_products = db.query(Product).filter(Product.is_active == True).count()

    # 8. Low Stock Items Count
    join_cond = (ProductStock.product_id == Product.id)
    if store_id:
        join_cond = and_(join_cond, ProductStock.warehouse_store_id == store_id)

    tot_sum_expr = func.coalesce(func.sum(ProductStock.stock_qty), 0)

    low_stock_count = db.query(Product.id)\
        .outerjoin(ProductStock, join_cond)\
        .filter(Product.is_active == True)\
        .group_by(Product.id, Product.min_warehouse_stock)\
        .having(tot_sum_expr <= Product.min_warehouse_stock)\
        .count()

    # 9. Pending Price Tags count
    pending_price_tags = db.query(PriceTagQueue).filter(PriceTagQueue.status == PriceTagStatusEnum.PENDING).count()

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
         Transaction.created_at >= today_start,
         Transaction.created_at < tomorrow_start
     )
    if store_id:
        top_selling = top_selling.filter(Transaction.store_id == store_id)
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
            "total_sold": int(item.total_qty_sold or 0),
            "revenue": rev,
            "pct": pct
        })

    # 11. Transaksi Terakhir Hari Ini (Strictly Today)
    recent_trxs_query = db.query(Transaction).filter(
        Transaction.created_at >= today_start,
        Transaction.created_at < tomorrow_start
    )
    if store_id:
        recent_trxs_query = recent_trxs_query.filter(Transaction.store_id == store_id)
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

    return {
        "today_date": today.strftime("%d %B %Y"),
        "today_sales": today_sales,
        "today_return_amount": today_return_amount,
        "today_return_count": today_return_count,
        "today_transactions": normal_trxs_count,
        "avg_basket_size": round(today_sales / normal_trxs_count, 0) if normal_trxs_count > 0 else 0.0,
        "today_cash": today_cash,
        "today_qris": today_qris,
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
