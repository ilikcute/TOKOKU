from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.orm import Session
from sqlalchemy import or_, and_, func
from typing import List, Optional
from datetime import datetime

from app.database import get_db
from app.models import Product, ProductStock, RackShelf, WarehouseStore, StockMovement, MovementTypeEnum, User
from app.schemas import ReplenishmentRequest, PurchaseReceiptRequest, StockOpnameRequest
from app.auth import get_current_user, require_role

router = APIRouter(prefix="/api/inventory", tags=["Inventory & Stock Opname"])

# --- 1. REPLENISHMENT (DEPRECATED - DISATUKAN KE INVENTORI TUNGGAL TOKO) ---
@router.post("/replenishment", deprecated=True)
def load_to_display(
    payload: Optional[ReplenishmentRequest] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    return {
        "message": "Fitur replenishment telah disatukan ke dalam manajemen stok toko tunggal (Single Store Stock).",
        "status": "deprecated"
    }

# --- 2. PENERIMAAN BARANG DARI SUPPLIER (PURCHASE RECEIPT) ---
@router.post("/purchase-receipt")
def receive_purchase(
    payload: PurchaseReceiptRequest,
    current_user: User = Depends(require_role(["Admin", "Supervisor", "Warehouse"])),
    db: Session = Depends(get_db)
):
    if not payload.items:
        raise HTTPException(status_code=400, detail="Daftar item penerimaan tidak boleh kosong!")

    # Deterministic lock ordering
    sorted_items = sorted(payload.items, key=lambda x: (payload.store_id, x.product_id, payload.target_rack_id or 0))

    results = []
    for item in sorted_items:
        prod = db.query(Product).filter(Product.id == item.product_id).first()
        if not prod:
            continue

        if item.buy_price and item.buy_price > 0:
            prod.buy_price = item.buy_price

        # Kunci dan tambah stok di Gudang atau Rak yang ditentukan
        stock_rec = db.query(ProductStock).filter(
            ProductStock.product_id == item.product_id,
            ProductStock.warehouse_store_id == payload.store_id,
            ProductStock.rack_shelf_id == payload.target_rack_id
        ).with_for_update().first()

        if stock_rec:
            stock_rec.stock_qty += item.qty
        else:
            stock_rec = ProductStock(
                product_id=item.product_id,
                warehouse_store_id=payload.store_id,
                rack_shelf_id=payload.target_rack_id,
                stock_qty=item.qty
            )
            db.add(stock_rec)

        # Log Movement - Audit Ledger Invariant
        mov_no = f"PO-{datetime.now().strftime('%Y%m%d%H%M%S%f')[:17]}-{item.product_id}"
        movement = StockMovement(
            movement_no=mov_no,
            product_id=item.product_id,
            to_store_id=payload.store_id,
            to_rack_id=payload.target_rack_id,
            qty=item.qty,
            movement_type=MovementTypeEnum.PURCHASE_RECEIPT,
            reference_no=payload.reference_no,
            notes=f"Penerimaan dari Supplier {payload.supplier_name}. {payload.notes or ''}",
            created_by=current_user.id
        )
        db.add(movement)
        results.append({"product_id": prod.id, "name": prod.name, "added_qty": item.qty})

    db.commit()
    return {"message": f"Penerimaan barang ({len(results)} items) berhasil diproses", "data": results}

# --- 3. STOCK OPNAME / PENYESUAIAN FISIK ---
@router.post("/stock-opname")
def stock_opname(
    payload: StockOpnameRequest,
    current_user: User = Depends(require_role(["Admin", "Supervisor"])),
    db: Session = Depends(get_db)
):
    prod = db.query(Product).filter(Product.id == payload.product_id).first()
    if not prod:
        raise HTTPException(status_code=404, detail="Produk tidak ditemukan")

    # Kunci partisi stok spesifik dengan with_for_update()
    stock_rec = db.query(ProductStock).filter(
        ProductStock.product_id == payload.product_id,
        ProductStock.warehouse_store_id == payload.store_id,
        ProductStock.rack_shelf_id == payload.rack_id
    ).with_for_update().first()

    old_qty = stock_rec.stock_qty if stock_rec else 0
    diff_qty = payload.actual_qty - old_qty

    if stock_rec:
        stock_rec.stock_qty = payload.actual_qty
    else:
        stock_rec = ProductStock(
            product_id=payload.product_id,
            warehouse_store_id=payload.store_id,
            rack_shelf_id=payload.rack_id,
            stock_qty=payload.actual_qty
        )
        db.add(stock_rec)

    # Log Movement - Audit Ledger Invariant
    mov_no = f"SO-{datetime.now().strftime('%Y%m%d%H%M%S%f')[:17]}-{prod.id}"
    movement = StockMovement(
        movement_no=mov_no,
        product_id=prod.id,
        to_store_id=payload.store_id,
        to_rack_id=payload.rack_id,
        qty=diff_qty,
        movement_type=MovementTypeEnum.STOCK_OPNAME,
        reference_no=mov_no,
        notes=f"Stock Opname: Sistem={old_qty}, Fisik={payload.actual_qty}, Selisih={diff_qty}. Catatan: {payload.notes}",
        created_by=current_user.id
    )
    db.add(movement)
    db.commit()

    return {
        "message": "Stock Opname berhasil disimpan",
        "product_name": prod.name,
        "old_qty": old_qty,
        "actual_qty": payload.actual_qty,
        "difference": diff_qty
    }

# --- 4. RIWAYAT PERGERAKAN STOK (STOCK MOVEMENTS) ---
@router.get("/movements")
def list_stock_movements(
    product_id: Optional[int] = None,
    store_id: Optional[int] = None,
    movement_type: Optional[str] = None,
    limit: int = 50,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    query = db.query(StockMovement)
    if product_id:
        query = query.filter(StockMovement.product_id == product_id)
    if store_id:
        query = query.filter(
            or_(StockMovement.from_store_id == store_id, StockMovement.to_store_id == store_id)
        )
    if movement_type:
        query = query.filter(StockMovement.movement_type == movement_type)

    movements = query.order_by(StockMovement.created_at.desc()).limit(limit).all()
    results = []
    for m in movements:
        results.append({
            "id": m.id,
            "movement_no": m.movement_no,
            "product_id": m.product_id,
            "product_name": m.product.name if m.product else "-",
            "product_barcode": m.product.barcode if m.product else "-",
            "qty": m.qty,
            "movement_type": m.movement_type.value,
            "reference_no": m.reference_no,
            "notes": m.notes,
            "created_by": m.user.full_name if m.user else "-",
            "created_at": m.created_at
        })
    return results

# --- 5. PERINGATAN STOK KRITIS (LOW STOCK ALERTS - O(1) SQL AGGREGATION) ---
@router.get("/low-stock-alerts")
def get_low_stock_alerts(
    store_id: Optional[int] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    from app.models import Category

    tot_stock_expr = func.coalesce(func.sum(ProductStock.stock_qty), 0).label("total_stock")

    join_cond = (ProductStock.product_id == Product.id)
    if store_id:
        join_cond = and_(join_cond, ProductStock.warehouse_store_id == store_id)

    rows = db.query(
        Product.id,
        Product.sku,
        Product.barcode,
        Product.name,
        Product.min_warehouse_stock,
        Category.name.label("category_name"),
        tot_stock_expr
    ).outerjoin(Category, Category.id == Product.category_id)\
     .outerjoin(ProductStock, join_cond)\
     .filter(Product.is_active == True)\
     .group_by(Product.id, Product.sku, Product.barcode, Product.name, Product.min_warehouse_stock, Category.name)\
     .all()

    alerts = []
    for r in rows:
        total_stock = int(r.total_stock)
        min_stock = r.min_warehouse_stock if r.min_warehouse_stock is not None else 5

        if total_stock <= min_stock:
            alerts.append({
                "product_id": r.id,
                "sku": r.sku,
                "barcode": r.barcode,
                "name": r.name,
                "category": r.category_name or "-",
                "total_stock": total_stock,
                "min_stock": min_stock,
                "need_purchase_from_supplier": True
            })

    return alerts
