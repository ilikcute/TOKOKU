from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.orm import Session
from sqlalchemy import or_, and_, func
from typing import List, Optional
from datetime import datetime

from app.database import get_db
from app.models import Product, ProductStock, RackShelf, WarehouseStore, StockMovement, MovementTypeEnum, User
from app.schemas import ReplenishmentRequest, PurchaseReceiptRequest, StockOpnameRequest
from app.auth import get_current_user, require_role

router = APIRouter(prefix="/api/inventory", tags=["Inventory & Replenishment"])

# --- 1. REPLENISHMENT (DISPLAY LOAD DARI GUDANG KE RAK TOKO) ---
# --- 1. REPLENISHMENT (DISPLAY LOAD DARI GUDANG KE RAK TOKO) ---
@router.post("/replenishment")
def load_to_display(
    payload: ReplenishmentRequest,
    current_user: User = Depends(require_role(["Admin", "Supervisor", "Warehouse"])),
    db: Session = Depends(get_db)
):
    if payload.qty <= 0:
        raise HTTPException(status_code=400, detail="Jumlah replenishment harus lebih dari 0!")

    product = db.query(Product).filter(Product.id == payload.product_id).first()
    if not product:
        raise HTTPException(status_code=404, detail="Produk tidak ditemukan")

    target_rack = db.query(RackShelf).filter(
        RackShelf.id == payload.target_rack_id,
        RackShelf.warehouse_store_id == payload.store_id
    ).first()
    if not target_rack or not target_rack.is_display_rack:
        raise HTTPException(status_code=400, detail="Rak tujuan harus berupa Rak Display di toko ini!")

    # ⚡ DETERMINISTIC DUAL-PARTITION LOCK ORDERING (Gudang [0] -> Rak Display [target_rack_id])
    # Kunci 1: Gudang Umum (rack_shelf_id is None)
    wh_stock = db.query(ProductStock).filter(
        ProductStock.product_id == payload.product_id,
        ProductStock.warehouse_store_id == payload.store_id,
        ProductStock.rack_shelf_id.is_(None)
    ).with_for_update().first()

    # Kunci 2: Rak Display Tujuan
    disp_stock = db.query(ProductStock).filter(
        ProductStock.product_id == payload.product_id,
        ProductStock.warehouse_store_id == payload.store_id,
        ProductStock.rack_shelf_id == payload.target_rack_id
    ).with_for_update().first()

    available_wh = wh_stock.stock_qty if wh_stock else 0
    if available_wh < payload.qty:
        db.rollback()
        raise HTTPException(
            status_code=400,
            detail=f"Stok gudang tidak mencukupi! Tersedia di gudang: {available_wh} {product.unit}, diminta: {payload.qty} {product.unit}"
        )

    # 1. Kurangi stok gudang
    wh_stock.stock_qty -= payload.qty

    # 2. Tambah stok di Rak Display
    if disp_stock:
        disp_stock.stock_qty += payload.qty
    else:
        disp_stock = ProductStock(
            product_id=payload.product_id,
            warehouse_store_id=payload.store_id,
            rack_shelf_id=payload.target_rack_id,
            stock_qty=payload.qty
        )
        db.add(disp_stock)

    # 3. Log Stock Movement (Audit Ledger Invariant)
    mov_no = f"DSP-{datetime.now().strftime('%Y%m%d%H%M%S%f')[:17]}-{payload.product_id}"
    movement = StockMovement(
        movement_no=mov_no,
        product_id=payload.product_id,
        from_store_id=payload.store_id,
        from_rack_id=None,
        to_store_id=payload.store_id,
        to_rack_id=payload.target_rack_id,
        qty=payload.qty,
        movement_type=MovementTypeEnum.DISPLAY_LOAD,
        reference_no=mov_no,
        notes=payload.notes or "Replenishment dari Gudang ke Rak Display",
        created_by=current_user.id
    )
    db.add(movement)
    db.commit()

    return {
        "message": f"Berhasil memuat {payload.qty} {product.unit} ke rak '{target_rack.name}'",
        "product_name": product.name,
        "remaining_warehouse_stock": wh_stock.stock_qty,
        "current_display_stock": disp_stock.stock_qty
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
    from sqlalchemy import case, literal

    # Single SQL conditional aggregation query (O(1)) with strict partition rules and store scoping
    disp_expr = func.coalesce(
        func.sum(
            case(
                (and_(ProductStock.rack_shelf_id.isnot(None), RackShelf.is_display_rack == True), ProductStock.stock_qty),
                else_=0
            )
        ), 0
    ).label("display_stock")

    wh_expr = func.coalesce(
        func.sum(
            case(
                (or_(ProductStock.rack_shelf_id.is_(None), and_(ProductStock.rack_shelf_id.isnot(None), RackShelf.is_display_rack == False)), ProductStock.stock_qty),
                else_=0
            )
        ), 0
    ).label("warehouse_stock")

    join_cond = (ProductStock.product_id == Product.id)
    if store_id:
        join_cond = and_(join_cond, ProductStock.warehouse_store_id == store_id)

    rows = db.query(
        Product.id,
        Product.sku,
        Product.barcode,
        Product.name,
        Product.min_display_stock,
        Product.min_warehouse_stock,
        Category.name.label("category_name"),
        disp_expr,
        wh_expr
    ).outerjoin(Category, Category.id == Product.category_id)\
     .outerjoin(ProductStock, join_cond)\
     .outerjoin(RackShelf, RackShelf.id == ProductStock.rack_shelf_id)\
     .filter(Product.is_active == True)\
     .group_by(Product.id, Product.sku, Product.barcode, Product.name, Product.min_display_stock, Product.min_warehouse_stock, Category.name)\
     .all()

    alerts = []
    for r in rows:
        display_stock = int(r.display_stock)
        wh_stock = int(r.warehouse_stock)
        need_replenish = display_stock <= r.min_display_stock
        need_reorder = (wh_stock + display_stock) <= r.min_warehouse_stock

        if need_replenish or need_reorder:
            alerts.append({
                "product_id": r.id,
                "sku": r.sku,
                "barcode": r.barcode,
                "name": r.name,
                "category": r.category_name or "-",
                "display_stock": display_stock,
                "min_display_stock": r.min_display_stock,
                "warehouse_stock": wh_stock,
                "min_warehouse_stock": r.min_warehouse_stock,
                "need_replenishment_to_rack": need_replenish,
                "need_purchase_from_supplier": need_reorder
            })

    return alerts
