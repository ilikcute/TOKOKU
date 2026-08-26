from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.orm import Session
from sqlalchemy import or_, and_, func
from typing import List, Optional
from datetime import datetime

from app.database import get_db
from app.models import (
    Product, Category, Unit, Supplier, ProductStock, RackShelf,
    WarehouseStore, StockMovement, MovementTypeEnum,
    PriceTagQueue, PriceTagStatusEnum, User, Promotion, PromotionTypeEnum
)
from app.schemas import CategoryCreate, CategoryOut, UnitCreate, UnitUpdate, UnitOut, ProductCreate, ProductUpdate, ProductOut, PriceTagQueueOut
from app.auth import get_current_user, require_role

router = APIRouter(prefix="/api/products", tags=["Products & Categories"])

# =============================================================================
# 1. CATEGORIES (STATIC SUBROUTES)
# =============================================================================
@router.get("/categories", response_model=List[CategoryOut])
def list_categories(db: Session = Depends(get_db)):
    return db.query(Category).filter(Category.is_active == True).all()

@router.post("/categories", response_model=CategoryOut)
def create_category(
    payload: CategoryCreate,
    current_user: User = Depends(require_role(["Admin", "Supervisor"])),
    db: Session = Depends(get_db)
):
    existing = db.query(Category).filter(Category.name == payload.name).first()
    if existing:
        raise HTTPException(status_code=400, detail="Nama kategori sudah ada!")
    
    category = Category(name=payload.name, description=payload.description)
    db.add(category)
    db.commit()
    db.refresh(category)
    return category

@router.delete("/categories/{cat_id}")
def delete_category(
    cat_id: int,
    current_user: User = Depends(require_role(["Admin"])),
    db: Session = Depends(get_db)
):
    cat = db.query(Category).filter(Category.id == cat_id).first()
    if not cat:
        raise HTTPException(status_code=404, detail="Kategori tidak ditemukan")
    cat.is_active = False
    db.commit()
    return {"message": f"Kategori '{cat.name}' berhasil dinonaktifkan"}

# =============================================================================
# 1.5. UNITS (SATUAN PRODUK CRUD DENGAN KODE UNIK)
# =============================================================================
@router.get("/units", response_model=List[UnitOut])
def list_units(db: Session = Depends(get_db)):
    return db.query(Unit).filter(Unit.is_active == True).order_by(Unit.code.asc()).all()

@router.post("/units", response_model=UnitOut)
def create_unit(
    payload: UnitCreate,
    current_user: User = Depends(require_role(["Admin", "Supervisor"])),
    db: Session = Depends(get_db)
):
    code_clean = payload.code.strip().upper()
    if not code_clean:
        raise HTTPException(status_code=400, detail="Kode satuan wajib diisi!")
    if not payload.name.strip():
        raise HTTPException(status_code=400, detail="Nama satuan wajib diisi!")

    existing = db.query(Unit).filter(Unit.code == code_clean).first()
    if existing:
        if not existing.is_active:
            existing.is_active = True
            existing.name = payload.name.strip()
            existing.symbol = payload.symbol.strip() if payload.symbol else code_clean.lower()
            existing.description = payload.description
            db.commit()
            db.refresh(existing)
            return existing
        raise HTTPException(status_code=400, detail=f"Kode satuan '{code_clean}' sudah digunakan!")

    unit = Unit(
        code=code_clean,
        name=payload.name.strip(),
        symbol=payload.symbol.strip() if payload.symbol else code_clean.lower(),
        description=payload.description
    )
    db.add(unit)
    db.commit()
    db.refresh(unit)
    return unit

@router.put("/units/{unit_id}", response_model=UnitOut)
def update_unit(
    unit_id: int,
    payload: UnitUpdate,
    current_user: User = Depends(require_role(["Admin", "Supervisor"])),
    db: Session = Depends(get_db)
):
    unit = db.query(Unit).filter(Unit.id == unit_id).first()
    if not unit:
        raise HTTPException(status_code=404, detail="Satuan tidak ditemukan")

    if payload.code is not None:
        code_clean = payload.code.strip().upper()
        if not code_clean:
            raise HTTPException(status_code=400, detail="Kode satuan tidak boleh kosong!")
        dup = db.query(Unit).filter(Unit.code == code_clean, Unit.id != unit_id).first()
        if dup:
            raise HTTPException(status_code=400, detail=f"Kode satuan '{code_clean}' sudah digunakan!")
        unit.code = code_clean

    if payload.name is not None:
        unit.name = payload.name.strip()
    if payload.symbol is not None:
        unit.symbol = payload.symbol.strip()
    if payload.description is not None:
        unit.description = payload.description
    if payload.is_active is not None:
        unit.is_active = payload.is_active

    db.commit()
    db.refresh(unit)
    return unit

@router.delete("/units/{unit_id}")
def delete_unit(
    unit_id: int,
    current_user: User = Depends(require_role(["Admin"])),
    db: Session = Depends(get_db)
):
    unit = db.query(Unit).filter(Unit.id == unit_id).first()
    if not unit:
        raise HTTPException(status_code=404, detail="Satuan tidak ditemukan")
    unit.is_active = False
    db.commit()
    return {"message": f"Satuan '{unit.name}' ({unit.code}) berhasil dinonaktifkan"}


# =============================================================================
# 2. PRICE TAG QUEUE (LABEL HARGA RAK)
# =============================================================================
@router.get("/price-tags/queue", response_model=List[PriceTagQueueOut])
def get_price_tag_queue(status: Optional[str] = None, db: Session = Depends(get_db)):
    query = db.query(PriceTagQueue)
    if status and status != "ALL":
        query = query.filter(PriceTagQueue.status == status)
    
    queues = query.order_by(PriceTagQueue.created_at.desc()).all()
    result = []
    for q in queues:
        result.append(PriceTagQueueOut(
            id=q.id,
            product_id=q.product_id,
            product_name=q.product.name if q.product else "-",
            barcode=q.product.barcode if q.product else "-",
            old_price=float(q.old_price),
            new_price=float(q.new_price),
            status=q.status.value,
            created_at=q.created_at
        ))
    return result

@router.post("/price-tags/queue")
def add_to_price_tag_queue(payload: dict, db: Session = Depends(get_db)):
    product_id = payload.get("product_id")
    prod = db.query(Product).filter(Product.id == product_id).first()
    if not prod:
        raise HTTPException(status_code=404, detail="Produk tidak ditemukan")
    
    new_price = float(payload.get("new_price", prod.sell_price))
    old_price = float(payload.get("old_price", prod.sell_price))

    queue_item = PriceTagQueue(
        product_id=prod.id,
        old_price=old_price,
        new_price=new_price,
        status=PriceTagStatusEnum.PENDING
    )
    db.add(queue_item)
    db.commit()
    db.refresh(queue_item)
    return {"message": f"Produk '{prod.name}' berhasil ditambahkan ke antrean cetak label rak", "id": queue_item.id}

@router.post("/price-tags/mark-printed")
def mark_price_tags_printed(payload: dict, db: Session = Depends(get_db)):
    ids = payload.get("ids", [])
    if ids:
        db.query(PriceTagQueue).filter(PriceTagQueue.id.in_(ids)).update(
            {PriceTagQueue.status: PriceTagStatusEnum.PRINTED},
            synchronize_session=False
        )
        db.commit()
    return {"message": f"{len(ids)} label harga berhasil ditandai telah dicetak"}

@router.delete("/price-tags/queue/{queue_id}")
def delete_price_tag_queue(queue_id: int, db: Session = Depends(get_db)):
    q = db.query(PriceTagQueue).filter(PriceTagQueue.id == queue_id).first()
    if q:
        db.delete(q)
        db.commit()
    return {"message": "Antrean label harga berhasil dihapus"}

@router.delete("/price-tags/clear-completed")
def clear_completed_price_tags(db: Session = Depends(get_db)):
    deleted = db.query(PriceTagQueue).filter(PriceTagQueue.status == PriceTagStatusEnum.PRINTED).delete()
    db.commit()
    return {"message": f"{deleted} riwayat antrean selesai telah dibersihkan"}


# =============================================================================
# 3. UNITS & PROMOTIONS (STATIC SUBROUTES)
# =============================================================================
@router.get("/units/list")
def list_standard_units():
    return ["PCS", "BKS", "BTL", "KOTAK", "SAK", "POUCH", "KG", "GRAM", "LTR", "PACK", "DUS", "RENCENG", "CUP", "TUBE", "ROLL"]

@router.get("/promotions/list")
def list_promotions(db: Session = Depends(get_db)):
    promos = db.query(Promotion).filter(Promotion.is_active == True).all()
    results = []
    for pr in promos:
        results.append({
            "id": pr.id,
            "code": pr.code,
            "name": pr.name,
            "promo_type": pr.promo_type.value,
            "product_id": pr.product_id,
            "product_name": pr.product.name if pr.product else "Seluruh Produk (Nota)",
            "product_barcode": pr.product.barcode if pr.product else "-",
            "discount_percent": pr.discount_percent,
            "discount_amount": float(pr.discount_amount),
            "min_purchase_qty": pr.min_purchase_qty,
            "min_purchase_amount": float(pr.min_purchase_amount),
            "start_date": str(pr.start_date) if pr.start_date else "-",
            "end_date": str(pr.end_date) if pr.end_date else "-",
            "is_active": pr.is_active
        })
    return results

@router.post("/promotions")
def create_promotion(
    payload: dict,
    current_user: User = Depends(require_role(["Admin", "Supervisor"])),
    db: Session = Depends(get_db)
):
    code = payload.get("code")
    name = payload.get("name")
    if not code or not name:
        raise HTTPException(status_code=400, detail="Kode dan nama promo wajib diisi!")

    if db.query(Promotion).filter(Promotion.code == code).first():
        raise HTTPException(status_code=400, detail=f"Kode promo '{code}' sudah digunakan!")

    new_promo = Promotion(
        code=code,
        name=name,
        promo_type=PromotionTypeEnum(payload.get("promo_type", "DIRECT_DISCOUNT")),
        product_id=payload.get("product_id") or None,
        discount_percent=float(payload.get("discount_percent", 0)),
        discount_amount=float(payload.get("discount_amount", 0)),
        min_purchase_qty=int(payload.get("min_purchase_qty", 1)),
        min_purchase_amount=float(payload.get("min_purchase_amount", 0)),
        is_active=True
    )
    db.add(new_promo)
    db.commit()
    db.refresh(new_promo)
    return {"message": "Promosi berhasil dibuat", "id": new_promo.id}

@router.delete("/promotions/{promo_id}")
def delete_promotion(
    promo_id: int,
    current_user: User = Depends(require_role(["Admin", "Supervisor"])),
    db: Session = Depends(get_db)
):
    pr = db.query(Promotion).filter(Promotion.id == promo_id).first()
    if not pr:
        raise HTTPException(status_code=404, detail="Promosi tidak ditemukan")
    pr.is_active = False
    db.commit()
    return {"message": f"Promosi '{pr.name}' dinonaktifkan"}


# =============================================================================
# 4. PRODUCTS CRUD & PARAMETERIZED ROUTES
# =============================================================================
@router.get("", response_model=List[ProductOut])
@router.get("", response_model=List[ProductOut])
def list_products(
    q: Optional[str] = None,
    category_id: Optional[int] = None,
    store_id: Optional[int] = None,
    limit: Optional[int] = None,
    offset: Optional[int] = None,
    db: Session = Depends(get_db)
):
    from sqlalchemy import case

    # Single SQL conditional aggregation query (O(1)) with strict partition rules & store scoping
    disp_expr = func.coalesce(
        func.sum(
            case(
                (and_(ProductStock.rack_shelf_id.isnot(None), RackShelf.is_display_rack == True), ProductStock.stock_qty),
                else_=0
            )
        ), 0
    ).label("total_display_stock")

    wh_expr = func.coalesce(
        func.sum(
            case(
                (or_(ProductStock.rack_shelf_id.is_(None), and_(ProductStock.rack_shelf_id.isnot(None), RackShelf.is_display_rack == False)), ProductStock.stock_qty),
                else_=0
            )
        ), 0
    ).label("total_warehouse_stock")

    disp_rack_expr = func.max(
        case(
            (and_(ProductStock.rack_shelf_id.isnot(None), RackShelf.is_display_rack == True), ProductStock.rack_shelf_id),
            else_=None
        )
    ).label("display_rack_id")

    join_cond = (ProductStock.product_id == Product.id)
    if store_id:
        join_cond = and_(join_cond, ProductStock.warehouse_store_id == store_id)

    query = db.query(
        Product.id,
        Product.category_id,
        Category.name.label("category_name"),
        Product.unit_id,
        Unit.name.label("unit_name"),
        Product.supplier_id,
        Supplier.name.label("supplier_name"),
        Product.code,
        Product.sku,
        Product.barcode,
        Product.name,
        Product.description,
        Product.buy_price,
        Product.sell_price,
        Product.unit,
        Product.min_warehouse_stock,
        Product.min_display_stock,
        Product.max_warehouse_stock,
        Product.max_display_stock,
        Product.is_active,
        disp_expr,
        wh_expr,
        disp_rack_expr
    ).outerjoin(Category, Category.id == Product.category_id)\
     .outerjoin(Unit, Unit.id == Product.unit_id)\
     .outerjoin(Supplier, Supplier.id == Product.supplier_id)\
     .outerjoin(ProductStock, join_cond)\
     .outerjoin(RackShelf, RackShelf.id == ProductStock.rack_shelf_id)\
     .filter(Product.is_active == True)

    if q:
        search_fmt = f"%{q}%"
        query = query.filter(
            or_(
                Product.code.ilike(search_fmt),
                Product.barcode.ilike(search_fmt),
                Product.sku.ilike(search_fmt),
                Product.name.ilike(search_fmt)
            )
        )
    if category_id:
        query = query.filter(Product.category_id == category_id)

    query = query.group_by(
        Product.id,
        Product.category_id,
        Category.name,
        Product.unit_id,
        Unit.name,
        Product.supplier_id,
        Supplier.name,
        Product.code,
        Product.sku,
        Product.barcode,
        Product.name,
        Product.description,
        Product.buy_price,
        Product.sell_price,
        Product.unit,
        Product.min_warehouse_stock,
        Product.min_display_stock,
        Product.max_warehouse_stock,
        Product.max_display_stock,
        Product.is_active
    ).order_by(Product.name.asc())

    if offset:
        query = query.offset(offset)
    if limit:
        query = query.limit(limit)

    rows = query.all()
    results = []
    for r in rows:
        disp_qty = int(r.total_display_stock)
        wh_qty = int(r.total_warehouse_stock)
        buy_p = float(r.buy_price or 0.0)
        sell_p = float(r.sell_price or 0.0)
        margin_amt = round(sell_p - buy_p, 2)
        margin_pct = round(((sell_p - buy_p) / buy_p) * 100.0, 2) if buy_p > 0 else 0.0
        max_wh = getattr(r, "max_warehouse_stock", 100) or 100
        max_disp = getattr(r, "max_display_stock", 50) or 50
        p_code = r.code or r.sku or f"{r.id:08d}"

        results.append(ProductOut(
            id=r.id,
            category_id=r.category_id,
            category_name=r.category_name or "-",
            unit_id=r.unit_id,
            unit_name=r.unit_name or r.unit,
            supplier_id=r.supplier_id,
            supplier_name=r.supplier_name or "-",
            code=p_code,
            sku=r.sku or p_code,
            barcode=r.barcode,
            name=r.name,
            description=r.description,
            buy_price=buy_p,
            sell_price=sell_p,
            margin_amount=margin_amt,
            margin_percentage=margin_pct,
            unit=r.unit,
            min_warehouse_stock=r.min_warehouse_stock,
            min_display_stock=r.min_display_stock,
            max_warehouse_stock=max_wh,
            max_display_stock=max_disp,
            max_stock=max_wh + max_disp,
            total_warehouse_stock=wh_qty,
            total_display_stock=disp_qty,
            total_stock=wh_qty + disp_qty,
            display_rack_id=r.display_rack_id,
            is_active=r.is_active
        ))

    return results

@router.get("/{product_id}", response_model=ProductOut)
def get_product(product_id: int, store_id: Optional[int] = None, db: Session = Depends(get_db)):
    p = db.query(Product).filter(Product.id == product_id).first()
    if not p:
        raise HTTPException(status_code=404, detail="Produk tidak ditemukan")

    stock_query = db.query(ProductStock).filter(ProductStock.product_id == p.id)
    if store_id:
        stock_query = stock_query.filter(ProductStock.warehouse_store_id == store_id)
    
    all_stocks = stock_query.all()
    wh_stock = sum(s.stock_qty for s in all_stocks if not s.rack_shelf_id or (s.rack and not s.rack.is_display_rack))
    display_stock = sum(s.stock_qty for s in all_stocks if s.rack and s.rack.is_display_rack)
    display_rack_id = next((s.rack_shelf_id for s in all_stocks if s.rack and s.rack.is_display_rack), None)

    buy_p = float(p.buy_price or 0.0)
    sell_p = float(p.sell_price or 0.0)
    margin_amt = round(sell_p - buy_p, 2)
    margin_pct = round(((sell_p - buy_p) / buy_p) * 100.0, 2) if buy_p > 0 else 0.0
    max_wh = p.max_warehouse_stock or 100
    max_disp = p.max_display_stock or 50

    p_code = p.code or p.sku or f"{p.id:08d}"

    return ProductOut(
        id=p.id,
        category_id=p.category_id,
        category_name=p.category.name if p.category else "-",
        unit_id=p.unit_id,
        unit_name=p.unit_rel.name if p.unit_rel else p.unit,
        supplier_id=p.supplier_id,
        supplier_name=p.supplier.name if p.supplier else "-",
        code=p_code,
        sku=p.sku or p_code,
        barcode=p.barcode,
        name=p.name,
        description=p.description,
        buy_price=buy_p,
        sell_price=sell_p,
        margin_amount=margin_amt,
        margin_percentage=margin_pct,
        unit=p.unit,
        min_warehouse_stock=p.min_warehouse_stock,
        min_display_stock=p.min_display_stock,
        max_warehouse_stock=max_wh,
        max_display_stock=max_disp,
        max_stock=max_wh + max_disp,
        total_warehouse_stock=wh_stock,
        total_display_stock=display_stock,
        total_stock=wh_stock + display_stock,
        display_rack_id=display_rack_id,
        is_active=p.is_active
    )

@router.post("", response_model=ProductOut)
def create_product(
    payload: ProductCreate,
    current_user: User = Depends(require_role(["Admin", "Supervisor"])),
    db: Session = Depends(get_db)
):
    existing = db.query(Product).filter(Product.barcode == payload.barcode).first()
    if existing:
        raise HTTPException(status_code=400, detail=f"Barcode '{payload.barcode}' sudah digunakan untuk produk '{existing.name}'!")

    # 8-Digit Product Code Validation / Auto-Generation
    if payload.code and payload.code.strip():
        req_code = payload.code.strip()
        existing_code = db.query(Product).filter(Product.code == req_code).first()
        if existing_code:
            raise HTTPException(status_code=400, detail=f"Kode Produk '{req_code}' sudah digunakan!")
        code_val = req_code
    else:
        code_val = Product.generate_next_code(db)

    sku_val = payload.sku.strip() if payload.sku and payload.sku.strip() else code_val
    existing_sku = db.query(Product).filter(Product.sku == sku_val).first()
    if existing_sku:
        sku_val = code_val

    # Resolve Unit Relation
    unit_id = payload.unit_id
    unit_code = payload.unit.strip().upper() if payload.unit else "PCS"
    if unit_id:
        u = db.query(Unit).filter(Unit.id == unit_id).first()
        if u:
            unit_code = u.code
    elif unit_code:
        u = db.query(Unit).filter(or_(Unit.code == unit_code, Unit.name == unit_code)).first()
        if u:
            unit_id = u.id
            unit_code = u.code

    new_prod = Product(
        category_id=payload.category_id,
        unit_id=unit_id,
        supplier_id=payload.supplier_id if payload.supplier_id and payload.supplier_id > 0 else None,
        code=code_val,
        sku=sku_val,
        barcode=payload.barcode,
        name=payload.name,
        description=payload.description,
        buy_price=payload.buy_price,
        sell_price=payload.sell_price,
        unit=unit_code,
        min_warehouse_stock=payload.min_warehouse_stock,
        min_display_stock=payload.min_display_stock,
        max_warehouse_stock=payload.max_warehouse_stock,
        max_display_stock=payload.max_display_stock,
        is_active=True
    )
    db.add(new_prod)
    db.commit()
    db.refresh(new_prod)

    # Initial stock distribution
    store_id = payload.store_id
    if store_id:
        # Gudang stock
        if payload.initial_warehouse_stock > 0:
            wh_stock = ProductStock(
                product_id=new_prod.id,
                warehouse_store_id=store_id,
                rack_shelf_id=None,
                stock_qty=payload.initial_warehouse_stock
            )
            db.add(wh_stock)
            # Log movement
            db.add(StockMovement(
                product_id=new_prod.id,
                warehouse_store_id=store_id,
                movement_type=MovementTypeEnum.PURCHASE_RECEIPT,
                qty=payload.initial_warehouse_stock,
                reference_no="INIT-WH",
                notes="Saldo Stok Awal Gudang"
            ))

        # Display stock
        if payload.initial_display_stock > 0 and payload.initial_display_rack_id:
            disp_stock = ProductStock(
                product_id=new_prod.id,
                warehouse_store_id=store_id,
                rack_shelf_id=payload.initial_display_rack_id,
                stock_qty=payload.initial_display_stock
            )
            db.add(disp_stock)
            # Log movement
            db.add(StockMovement(
                product_id=new_prod.id,
                warehouse_store_id=store_id,
                rack_shelf_id=payload.initial_display_rack_id,
                movement_type=MovementTypeEnum.REPLENISH_TO_DISPLAY,
                qty=payload.initial_display_stock,
                reference_no="INIT-DISP",
                notes="Saldo Stok Awal Rak Display"
            ))
        db.commit()

    return get_product(new_prod.id, store_id, db)

@router.put("/{product_id}", response_model=ProductOut)
def update_product(
    product_id: int,
    payload: ProductUpdate,
    current_user: User = Depends(require_role(["Admin", "Supervisor"])),
    db: Session = Depends(get_db)
):
    prod = db.query(Product).filter(Product.id == product_id).first()
    if not prod:
        raise HTTPException(status_code=404, detail="Produk tidak ditemukan")

    old_sell_price = prod.sell_price

    if payload.category_id is not None:
        prod.category_id = payload.category_id
    if payload.supplier_id is not None:
        prod.supplier_id = payload.supplier_id if payload.supplier_id > 0 else None

    # Resolve Unit Relation on Update
    if payload.unit_id is not None:
        u = db.query(Unit).filter(Unit.id == payload.unit_id).first()
        if u:
            prod.unit_id = u.id
            prod.unit = u.code
    elif payload.unit is not None:
        u_code = payload.unit.strip().upper()
        u = db.query(Unit).filter(or_(Unit.code == u_code, Unit.name == u_code)).first()
        if u:
            prod.unit_id = u.id
            prod.unit = u.code
        else:
            prod.unit = u_code

    if payload.code is not None and payload.code.strip():
        c_req = payload.code.strip()
        dup_c = db.query(Product).filter(Product.code == c_req, Product.id != product_id).first()
        if dup_c:
            raise HTTPException(status_code=400, detail=f"Kode Produk '{c_req}' sudah digunakan produk lain!")
        prod.code = c_req

    if payload.sku is not None:
        prod.sku = payload.sku
    elif payload.code is not None:
        prod.sku = payload.code
    if payload.barcode is not None:
        dup = db.query(Product).filter(Product.barcode == payload.barcode, Product.id != product_id).first()
        if dup:
            raise HTTPException(status_code=400, detail="Barcode sudah digunakan produk lain!")
        prod.barcode = payload.barcode
    if payload.name is not None:
        prod.name = payload.name
    if payload.description is not None:
        prod.description = payload.description
    if payload.buy_price is not None:
        prod.buy_price = payload.buy_price
    if payload.sell_price is not None:
        new_price = payload.sell_price
        if new_price != old_sell_price:
            queue_item = PriceTagQueue(
                product_id=prod.id,
                old_price=old_sell_price,
                new_price=new_price,
                status=PriceTagStatusEnum.PENDING
            )
            db.add(queue_item)
        prod.sell_price = new_price
    if payload.min_warehouse_stock is not None:
        prod.min_warehouse_stock = payload.min_warehouse_stock
    if payload.min_display_stock is not None:
        prod.min_display_stock = payload.min_display_stock
    if payload.max_warehouse_stock is not None:
        prod.max_warehouse_stock = payload.max_warehouse_stock
    if payload.max_display_stock is not None:
        prod.max_display_stock = payload.max_display_stock
    if payload.is_active is not None:
        prod.is_active = payload.is_active

    db.commit()
    db.refresh(prod)
    return get_product(prod.id, None, db)

@router.delete("/{product_id}")
def delete_product(
    product_id: int,
    current_user: User = Depends(require_role(["Admin"])),
    db: Session = Depends(get_db)
):
    prod = db.query(Product).filter(Product.id == product_id).first()
    if not prod:
        raise HTTPException(status_code=404, detail="Produk tidak ditemukan")
    prod.is_active = False
    db.commit()
    return {"message": f"Produk '{prod.name}' berhasil dinonaktifkan"}

# =============================================================================
# 4. BULK IMPORT EXCEL & CSV (UPSERT WITH AUTO-CATEGORY & STOCK INITIALIZATION)
# =============================================================================
@router.post("/bulk-import")
def bulk_import_products(
    payload: dict,
    current_user: User = Depends(require_role(["Admin", "Supervisor"])),
    db: Session = Depends(get_db)
):
    items = payload.get("items", [])
    store_id = payload.get("store_id", 1)
    
    if not items:
        raise HTTPException(status_code=400, detail="Data produk untuk diimport tidak boleh kosong!")

    created_count = 0
    updated_count = 0
    errors = []

    # Cache categories and units to minimize DB queries
    cats = {c.name.strip().lower(): c for c in db.query(Category).all()}
    units_cache = {u.code.strip().upper(): u for u in db.query(Unit).all()}
    for u in db.query(Unit).all():
        units_cache[u.name.strip().lower()] = u

    for idx, row in enumerate(items):
        barcode = str(row.get("barcode", "")).strip()
        sku = str(row.get("sku", "")).strip()
        name = str(row.get("name", "")).strip()

        if not barcode or not name:
            errors.append(f"Baris {idx + 1}: Barcode dan Nama Produk wajib diisi!")
            continue

        if not sku:
            sku = barcode

        cat_name = str(row.get("category_name", "")).strip()
        category_id = None
        if cat_name:
            c_key = cat_name.lower()
            if c_key in cats:
                category_id = cats[c_key].id
            else:
                # Auto-create new category
                new_cat = Category(name=cat_name, description=f"Kategori dibuat otomatis dari Import: {cat_name}")
                db.add(new_cat)
                db.flush()
                cats[c_key] = new_cat
                category_id = new_cat.id

        unit_str = str(row.get("unit", "PCS")).strip().upper() or "PCS"
        unit_id = None
        if unit_str in units_cache:
            unit_obj = units_cache[unit_str]
            unit_id = unit_obj.id
            unit_str = unit_obj.code
        elif unit_str.lower() in units_cache:
            unit_obj = units_cache[unit_str.lower()]
            unit_id = unit_obj.id
            unit_str = unit_obj.code
        else:
            # Auto-create new Unit
            new_unit = Unit(
                code=unit_str,
                name=unit_str,
                symbol=unit_str.lower(),
                description=f"Satuan otomatis dari Import: {unit_str}"
            )
            db.add(new_unit)
            db.flush()
            units_cache[unit_str] = new_unit
            units_cache[unit_str.lower()] = new_unit
            unit_id = new_unit.id

        try:
            buy_price = float(row.get("buy_price", 0) or 0)
            sell_price = float(row.get("sell_price", 0) or 0)
            min_stock = int(row.get("min_stock", 10) or 10)
            max_stock = int(row.get("max_stock", 100) or 100)
            initial_stock = int(row.get("initial_stock", 0) or 0)
        except (ValueError, TypeError) as e:
            errors.append(f"Baris {idx + 1} ({name}): Format harga atau stok tidak valid!")
            continue

        # Check if product exists by barcode or SKU
        existing_prod = db.query(Product).filter(
            or_(Product.barcode == barcode, Product.sku == sku)
        ).first()

        if existing_prod:
            # Update existing product (Upsert)
            existing_prod.name = name
            existing_prod.sku = sku
            existing_prod.barcode = barcode
            if category_id:
                existing_prod.category_id = category_id
            existing_prod.unit_id = unit_id
            existing_prod.unit = unit_str
            existing_prod.buy_price = buy_price
            existing_prod.sell_price = sell_price
            existing_prod.min_warehouse_stock = min_stock
            existing_prod.min_display_stock = min_stock
            existing_prod.max_warehouse_stock = max_stock
            existing_prod.max_display_stock = max_stock // 2
            existing_prod.is_active = True
            updated_count += 1
        else:
            # Create new product
            new_prod = Product(
                sku=sku,
                barcode=barcode,
                name=name,
                category_id=category_id,
                unit_id=unit_id,
                unit=unit_str,
                buy_price=buy_price,
                sell_price=sell_price,
                min_warehouse_stock=min_stock,
                min_display_stock=min_stock,
                max_warehouse_stock=max_stock,
                max_display_stock=max_stock // 2,
                is_active=True
            )
            db.add(new_prod)
            db.flush()

            if initial_stock > 0 and store_id:
                stock_rec = ProductStock(
                    product_id=new_prod.id,
                    warehouse_store_id=store_id,
                    rack_shelf_id=None,
                    stock_qty=initial_stock
                )
                db.add(stock_rec)
                db.add(StockMovement(
                    movement_no=f"IMP-{datetime.now().strftime('%Y%m%d%H%M%S%f')[:17]}-{new_prod.id}",
                    product_id=new_prod.id,
                    to_store_id=store_id,
                    qty=initial_stock,
                    movement_type=MovementTypeEnum.PURCHASE_RECEIPT,
                    reference_no="BULK-IMPORT",
                    notes="Saldo Stok Awal Hasil Import Excel/CSV",
                    created_by=current_user.id
                ))
            created_count += 1

    db.commit()

    return {
        "message": f"Proses import selesai: {created_count} produk baru ditambahkan, {updated_count} produk diperbarui.",
        "total_processed": len(items),
        "created_count": created_count,
        "updated_count": updated_count,
        "errors": errors
    }
