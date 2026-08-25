from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.orm import Session
from sqlalchemy import func, desc, and_, or_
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

    # 1. Query Transaksi Hari Ini (Strictly Today)
    trx_query = db.query(Transaction).filter(
        Transaction.created_at >= today_start,
        Transaction.created_at < tomorrow_start
    )
    if store_id:
        trx_query = trx_query.filter(Transaction.store_id == store_id)

    today_trxs = trx_query.all()
    
    # Transaksi Normal vs Retur Penjualan Hari Ini
    normal_trxs = [t for t in today_trxs if t.status not in ("REFUNDED", "RETUR", "VOID") and float(t.grand_total) >= 0]
    retur_trxs = [t for t in today_trxs if t.status in ("REFUNDED", "RETUR", "VOID") or float(t.grand_total) < 0]
    
    today_sales = sum(float(t.grand_total) for t in normal_trxs)
    today_return_amount = sum(abs(float(t.grand_total)) for t in retur_trxs)
    today_return_count = len(retur_trxs)

    today_cash = sum(float(t.grand_total) for t in normal_trxs if t.payment_method.value == "CASH")
    today_qris = sum(float(t.grand_total) for t in normal_trxs if t.payment_method.value == "QRIS")
    today_edc = sum(float(t.grand_total) for t in normal_trxs if t.payment_method.value in ("DEBIT", "CREDIT"))

    # 2. Hourly Sales Distribution Hari Ini (07:00 to 22:00)
    hourly_dict = {h: {"hour": f"{h:02d}:00", "sales": 0.0, "count": 0} for h in range(7, 23)}
    for t in normal_trxs:
        if t.created_at:
            h = t.created_at.hour
            if h in hourly_dict:
                hourly_dict[h]["sales"] += float(t.grand_total)
                hourly_dict[h]["count"] += 1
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
    recent_trxs = recent_trxs_query.order_by(Transaction.id.desc()).limit(10).all()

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
        "today_transactions": len(normal_trxs),
        "avg_basket_size": round(today_sales / len(normal_trxs), 0) if len(normal_trxs) > 0 else 0.0,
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
