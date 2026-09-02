from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.orm import Session
from typing import List, Optional

from app.database import get_db
from app.models import WarehouseStore, RackShelf, Product, ProductStock, User
from app.schemas import StoreCreate, StoreUpdate, StoreOut, RackCreate, RackOut, RackPlanogramOut, RackPlanogramItem
from app.auth import get_current_user, require_role
from sqlalchemy import func

router = APIRouter(prefix="/api/stores", tags=["Stores & Racks Management"])

# =============================================================================
# 1. RACKS MANAGEMENT (STATIC SUBROUTES MUST BE FIRST BEFORE /{store_id})
# =============================================================================
@router.get("/racks", response_model=List[RackOut])
def list_racks(
    store_id: Optional[int] = None,
    is_display_rack: Optional[bool] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    query = db.query(RackShelf)
    if store_id is not None:
        query = query.filter(RackShelf.warehouse_store_id == store_id)
    if is_display_rack is not None:
        query = query.filter(RackShelf.is_display_rack == is_display_rack)
    racks = query.all()

    # Calculate assigned products per rack
    results = []
    for r in racks:
        # Count products assigned directly or having stock on this rack
        direct_count = db.query(func.count(Product.id)).filter(Product.rack_id == r.id, Product.is_active == True).scalar() or 0
        stock_count = db.query(func.count(func.distinct(ProductStock.product_id))).filter(ProductStock.rack_shelf_id == r.id, ProductStock.stock_qty > 0).scalar() or 0
        total_p_count = max(direct_count, stock_count)
        
        results.append(RackOut(
            id=r.id,
            warehouse_store_id=r.warehouse_store_id,
            code=r.code,
            name=r.name,
            is_display_rack=r.is_display_rack,
            description=r.description,
            product_count=total_p_count
        ))
    return results

@router.get("/racks/{rack_id}/planogram", response_model=RackPlanogramOut)
def get_rack_planogram(
    rack_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    rack = db.query(RackShelf).filter(RackShelf.id == rack_id).first()
    if not rack:
        raise HTTPException(status_code=404, detail="Rak tidak ditemukan")

    # Fetch all active products placed on this rack
    products = db.query(Product).filter(
        Product.rack_id == rack_id,
        Product.is_active == True
    ).order_by(Product.name.asc()).all()

    items = []
    for p in products:
        # Query current display stock and warehouse stock
        disp_stock = db.query(func.coalesce(func.sum(ProductStock.stock_qty), 0)).filter(
            ProductStock.product_id == p.id,
            ProductStock.rack_shelf_id == rack.id
        ).scalar() or 0

        wh_stock = db.query(func.coalesce(func.sum(ProductStock.stock_qty), 0)).filter(
            ProductStock.product_id == p.id,
            ProductStock.rack_shelf_id.is_(None)
        ).scalar() or 0

        p_code = p.code or p.sku or f"{p.id:08d}"
        items.append(RackPlanogramItem(
            id=p.id,
            code=p_code,
            sku=p.sku or p_code,
            barcode=p.barcode,
            name=p.name,
            unit=p.unit_rel.name if p.unit_rel else p.unit,
            buy_price=float(p.buy_price or 0.0),
            sell_price=float(p.sell_price or 0.0),
            min_display_stock=p.min_display_stock or 5,
            max_display_stock=p.max_display_stock or 50,
            display_stock_qty=int(disp_stock),
            warehouse_stock_qty=int(wh_stock)
        ))

    store_name = rack.store.name if rack.store else "TOKOKU STORE"
    return RackPlanogramOut(
        rack_id=rack.id,
        rack_code=rack.code,
        rack_name=rack.name,
        is_display_rack=rack.is_display_rack,
        description=rack.description,
        store_id=rack.warehouse_store_id,
        store_name=store_name,
        total_products=len(items),
        products=items
    )

@router.post("/racks", response_model=RackOut)
def create_rack(
    payload: RackCreate,
    current_user: User = Depends(require_role(["Admin", "Supervisor"])),
    db: Session = Depends(get_db)
):
    store = db.query(WarehouseStore).filter(WarehouseStore.id == payload.warehouse_store_id).first()
    if not store:
        raise HTTPException(status_code=404, detail="Toko/Gudang tidak ditemukan")

    existing = db.query(RackShelf).filter(
        RackShelf.warehouse_store_id == payload.warehouse_store_id,
        RackShelf.code == payload.code
    ).first()
    if existing:
        raise HTTPException(status_code=400, detail=f"Kode rak '{payload.code}' sudah ada di toko ini!")

    new_rack = RackShelf(
        warehouse_store_id=payload.warehouse_store_id,
        code=payload.code,
        name=payload.name,
        is_display_rack=payload.is_display_rack,
        description=payload.description
    )
    db.add(new_rack)
    db.commit()
    db.refresh(new_rack)
    return new_rack

@router.delete("/racks/{rack_id}")
def delete_rack(
    rack_id: int,
    current_user: User = Depends(require_role(["Admin", "Supervisor"])),
    db: Session = Depends(get_db)
):
    rack = db.query(RackShelf).filter(RackShelf.id == rack_id).first()
    if not rack:
        raise HTTPException(status_code=404, detail="Rak tidak ditemukan")
    
    # Nullify rack_id on products assigned to this rack before deletion
    db.query(Product).filter(Product.rack_id == rack_id).update({"rack_id": None})
    db.delete(rack)
    db.commit()
    return {"message": f"Rak '{rack.name}' berhasil dihapus"}


# =============================================================================
# 2. STORES MANAGEMENT
# =============================================================================
@router.get("", response_model=List[StoreOut])
def list_stores(
    type: Optional[str] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    query = db.query(WarehouseStore).filter(WarehouseStore.is_active == True)
    if type:
        query = query.filter(WarehouseStore.type == type.upper())
    return query.all()

@router.post("", response_model=StoreOut)
def create_store(
    payload: StoreCreate,
    current_user: User = Depends(require_role(["Admin"])),
    db: Session = Depends(get_db)
):
    existing = db.query(WarehouseStore).filter(WarehouseStore.code == payload.code).first()
    if existing:
        raise HTTPException(status_code=400, detail=f"Kode toko/gudang '{payload.code}' sudah digunakan!")

    new_store = WarehouseStore(
        code=payload.code,
        name=payload.name,
        type=payload.type,
        address=payload.address,
        phone=payload.phone,
        is_active=True
    )
    db.add(new_store)
    db.commit()
    db.refresh(new_store)
    return new_store

@router.get("/{store_id}", response_model=StoreOut)
def get_store(
    store_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    store = db.query(WarehouseStore).filter(WarehouseStore.id == store_id).first()
    if not store:
        raise HTTPException(status_code=404, detail="Toko/Gudang tidak ditemukan!")
    return store

@router.put("/{store_id}", response_model=StoreOut)
def update_store(
    store_id: int,
    payload: StoreUpdate,
    current_user: User = Depends(require_role(["Admin"])),
    db: Session = Depends(get_db)
):
    store = db.query(WarehouseStore).filter(WarehouseStore.id == store_id).first()
    if not store:
        raise HTTPException(status_code=404, detail="Toko/Gudang tidak ditemukan!")

    if payload.code:
        # Check duplicate code
        existing = db.query(WarehouseStore).filter(WarehouseStore.code == payload.code, WarehouseStore.id != store_id).first()
        if existing:
            raise HTTPException(status_code=400, detail=f"Kode toko '{payload.code}' sudah digunakan oleh cabang lain!")
        store.code = payload.code.strip()

    if payload.name:
        store.name = payload.name.strip()
    if payload.type:
        store.type = payload.type
    if payload.address is not None:
        store.address = payload.address.strip()
    if payload.phone is not None:
        store.phone = payload.phone.strip()
    if payload.is_active is not None:
        store.is_active = payload.is_active

    db.commit()
    db.refresh(store)
    return store

@router.delete("/{store_id}")
def delete_store(
    store_id: int,
    current_user: User = Depends(require_role(["Admin"])),
    db: Session = Depends(get_db)
):
    store = db.query(WarehouseStore).filter(WarehouseStore.id == store_id).first()
    if not store:
        raise HTTPException(status_code=404, detail="Toko/Gudang tidak ditemukan!")
    
    # Soft delete
    store.is_active = False
    db.commit()
    return {"message": "Cabang toko berhasil dinonaktifkan"}
