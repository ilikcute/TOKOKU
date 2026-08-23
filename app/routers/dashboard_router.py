from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.orm import Session
from sqlalchemy import func, desc
from typing import List, Optional
from datetime import datetime, date

from app.database import get_db
from app.models import (
    Transaction, TransactionDetail, Product, ShiftLog, ShiftStatusEnum,
    ProductStock, RackShelf, PriceTagQueue, PriceTagStatusEnum, WarehouseStore, User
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

    # Query Transaksi Hari ini
    trx_query = db.query(Transaction).filter(func.date(Transaction.created_at) == today)
    if store_id:
        trx_query = trx_query.filter(Transaction.store_id == store_id)

    today_trxs = trx_query.all()
    today_sales = sum(float(t.grand_total) for t in today_trxs)
    today_cash = sum(float(t.grand_total) for t in today_trxs if t.payment_method.value == "CASH")
    today_qris = sum(float(t.grand_total) for t in today_trxs if t.payment_method.value == "QRIS")
    today_edc = sum(float(t.grand_total) for t in today_trxs if t.payment_method.value in ("DEBIT", "CREDIT"))

    # Active Shifts count
    shift_query = db.query(ShiftLog).filter(ShiftLog.status == ShiftStatusEnum.OPEN)
    if store_id:
        shift_query = shift_query.filter(ShiftLog.store_id == store_id)
    active_shifts_count = shift_query.count()

    # Total Products count
    total_products = db.query(Product).filter(Product.is_active == True).count()

    # Low Stock Items Count (O(1) SQL Aggregation)
    from sqlalchemy import case, and_, or_
    join_cond = (ProductStock.product_id == Product.id)
    if store_id:
        join_cond = and_(join_cond, ProductStock.warehouse_store_id == store_id)

    disp_sum_expr = func.coalesce(
        func.sum(
            case(
                (and_(ProductStock.rack_shelf_id.isnot(None), RackShelf.is_display_rack == True), ProductStock.stock_qty),
                else_=0
            )
        ), 0
    )

    low_stock_count = db.query(Product.id)\
        .outerjoin(ProductStock, join_cond)\
        .outerjoin(RackShelf, RackShelf.id == ProductStock.rack_shelf_id)\
        .filter(Product.is_active == True)\
        .group_by(Product.id, Product.min_display_stock)\
        .having(disp_sum_expr <= Product.min_display_stock)\
        .count()

    # Pending Price Tags count
    pending_price_tags = db.query(PriceTagQueue).filter(PriceTagQueue.status == PriceTagStatusEnum.PENDING).count()

    # Top 5 Best Selling Products (Overall)
    top_selling = db.query(
        Product.id,
        Product.name,
        Product.barcode,
        func.sum(TransactionDetail.qty).label("total_qty_sold"),
        func.sum(TransactionDetail.subtotal).label("total_revenue")
    ).join(TransactionDetail, Product.id == TransactionDetail.product_id)\
     .group_by(Product.id, Product.name, Product.barcode)\
     .order_by(desc("total_qty_sold"))\
     .limit(5).all()

    top_list = []
    for item in top_selling:
        top_list.append({
            "product_id": item.id,
            "name": item.name,
            "barcode": item.barcode,
            "total_sold": int(item.total_qty_sold or 0),
            "revenue": float(item.total_revenue or 0)
        })

    # Recent Transactions (Last 5)
    recent_trxs_query = db.query(Transaction)
    if store_id:
        recent_trxs_query = recent_trxs_query.filter(Transaction.store_id == store_id)
    recent_trxs = recent_trxs_query.order_by(Transaction.id.desc()).limit(5).all()

    recent_list = []
    for t in recent_trxs:
        recent_list.append({
            "transaction_no": t.transaction_no,
            "time": t.created_at.strftime("%H:%M:%S"),
            "customer": t.customer_name,
            "method": t.payment_method.value,
            "grand_total": float(t.grand_total)
        })

    return {
        "today_date": today.strftime("%d %B %Y"),
        "today_sales": today_sales,
        "today_transactions": len(today_trxs),
        "today_cash": today_cash,
        "today_qris": today_qris,
        "today_edc": today_edc,
        "active_shifts": active_shifts_count,
        "total_products": total_products,
        "low_stock_count": low_stock_count,
        "pending_price_tags": pending_price_tags,
        "top_selling_products": top_list,
        "recent_transactions": recent_list
    }
