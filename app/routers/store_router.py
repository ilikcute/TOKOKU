from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.orm import Session
from typing import List, Optional

from app.database import get_db
from app.models import WarehouseStore, RackShelf, Product, ProductStock, User
from app.schemas import StoreCreate, StoreUpdate, StoreOut, RackCreate, RackOut, RackPlanogramOut, RackPlanogramItem
from app.auth import get_current_user, require_permission
from sqlalchemy import func, or_

router = APIRouter(prefix="/api/stores", tags=["Stores & Racks Management"])

# =============================================================================
# 1. RACKS MANAGEMENT (STATIC SUBROUTES MUST BE FIRST BEFORE /{store_id})
# =============================================================================
@router.get("/racks")
def list_racks(
    store_id: Optional[int] = None,
    is_display_rack: Optional[bool] = None,
    q: Optional[str] = None,
    page: Optional[int] = Query(None, ge=1, description="Nomor halaman (1-based)"),
    limit: Optional[int] = Query(None, ge=1, le=500, description="Jumlah data per halaman"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    query = db.query(RackShelf)
    if store_id is not None:
        query = query.filter(RackShelf.warehouse_store_id == store_id)
    if is_display_rack is not None:
        query = query.filter(RackShelf.is_display_rack == is_display_rack)
    if q:
        search_fmt = f"%{q.strip()}%"
        query = query.filter(or_(
            RackShelf.code.ilike(search_fmt),
            RackShelf.name.ilike(search_fmt),
            RackShelf.description.ilike(search_fmt)
        ))
    query = query.order_by(RackShelf.code.asc())

    total_count = None
    eff_limit = limit or 50
    if page is not None:
        total_count = query.count()
        query = query.offset((page - 1) * eff_limit).limit(eff_limit)

    racks = query.all()

    # ⚡ PERF-005: Ganti 2 query COUNT per-rak (N+1) dengan 1 query agregat batch.
    rack_ids = [r.id for r in racks]

    # count produk yang ter-assign langsung ke rak (rack_id)
    direct_map = {}
    if rack_ids:
        direct_rows = db.query(
            Product.rack_id,
            func.count(Product.id)
        ).filter(
            Product.rack_id.in_(rack_ids),
            Product.is_active == True
        ).group_by(Product.rack_id).all()
        direct_map = {rid: cnt for rid, cnt in direct_rows}

    # count produk yang punya stok fisik pada rak (dari ProductStock)
    stock_map = {}
    if rack_ids:
        stock_rows = db.query(
            ProductStock.rack_shelf_id,
            func.count(func.distinct(ProductStock.product_id))
        ).filter(
            ProductStock.rack_shelf_id.in_(rack_ids),
            ProductStock.stock_qty > 0
        ).group_by(ProductStock.rack_shelf_id).all()
        stock_map = {rid: cnt for rid, cnt in stock_rows}

    # Calculate assigned products per rack
    results = []
    for r in racks:
        direct_count = direct_map.get(r.id, 0)
        stock_count = stock_map.get(r.id, 0)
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
    if page is not None:
        return {
            "total_count": total_count,
            "page": page,
            "limit": eff_limit,
            "total_pages": (total_count + eff_limit - 1) // eff_limit if eff_limit else 1,
            "items": results
        }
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

    # ⚡ PERF-005: Ganti 2 query SUM per-produk (N+1) dengan 2 query agregat
    # batch (GROUP BY product_id) untuk seluruh produk pada rak sekaligus.
    product_ids = [p.id for p in products]

    # Display stock: stok pada rak display ini per produk
    disp_stock_map = {}
    if product_ids:
        disp_rows = db.query(
            ProductStock.product_id,
            func.coalesce(func.sum(ProductStock.stock_qty), 0).label("qty")
        ).filter(
            ProductStock.product_id.in_(product_ids),
            ProductStock.rack_shelf_id == rack.id
        ).group_by(ProductStock.product_id).all()
        disp_stock_map = {r.product_id: float(r.qty) for r in disp_rows}

    # Warehouse stock: stok di gudang (rack_shelf_id IS NULL) per produk
    wh_stock_map = {}
    if product_ids:
        wh_rows = db.query(
            ProductStock.product_id,
            func.coalesce(func.sum(ProductStock.stock_qty), 0).label("qty")
        ).filter(
            ProductStock.product_id.in_(product_ids),
            ProductStock.rack_shelf_id.is_(None)
        ).group_by(ProductStock.product_id).all()
        wh_stock_map = {r.product_id: float(r.qty) for r in wh_rows}

    items = []
    for p in products:
        disp_stock = disp_stock_map.get(p.id, 0)
        wh_stock = wh_stock_map.get(p.id, 0)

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
            display_stock_qty=round(float(disp_stock or 0.0), 3),
            warehouse_stock_qty=round(float(wh_stock or 0.0), 3)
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
    current_user: User = Depends(require_permission("master_racks")),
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
    current_user: User = Depends(require_permission("master_racks")),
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
    current_user: User = Depends(require_permission("settings_profile")),
    db: Session = Depends(get_db)
):
    code_clean = payload.code.strip().upper()
    existing = db.query(WarehouseStore).filter(WarehouseStore.code.ilike(code_clean)).first()
    if existing:
        raise HTTPException(status_code=400, detail=f"Kode toko/gudang '{code_clean}' sudah digunakan!")

    st_type = payload.type.value if hasattr(payload.type, "value") else str(payload.type or "STORE")

    new_store = WarehouseStore(
        code=code_clean,
        name=payload.name.strip(),
        type=st_type.upper(),
        address=payload.address.strip() if payload.address else None,
        phone=payload.phone.strip() if payload.phone else None,
        is_active=payload.is_active if payload.is_active is not None else True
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
    current_user: User = Depends(require_permission("settings_profile")),
    db: Session = Depends(get_db)
):
    store = db.query(WarehouseStore).filter(WarehouseStore.id == store_id).first()
    if not store:
        raise HTTPException(status_code=404, detail="Toko/Gudang tidak ditemukan!")

    # 🛡️ PROTEKSI CABANG TERAKHIR (Temuan Kritis 2):
    # Tidak boleh menonaktifkan satu-satunya cabang toko yang aktif
    if payload.is_active is False and store.is_active:
        active_cnt = db.query(WarehouseStore).filter(WarehouseStore.is_active == True).count()
        if active_cnt <= 1:
            raise HTTPException(
                status_code=400,
                detail="Operasi Ditolak: Sistem harus memiliki minimal satu cabang toko yang aktif!"
            )

    if payload.code:
        code_clean = payload.code.strip().upper()
        existing = db.query(WarehouseStore).filter(WarehouseStore.code.ilike(code_clean), WarehouseStore.id != store_id).first()
        if existing:
            raise HTTPException(status_code=400, detail=f"Kode toko '{code_clean}' sudah digunakan oleh cabang lain!")
        store.code = code_clean

    if payload.name:
        store.name = payload.name.strip()
    if payload.type:
        st_type = payload.type.value if hasattr(payload.type, "value") else str(payload.type)
        store.type = st_type.upper()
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
    current_user: User = Depends(require_permission("settings_profile")),
    db: Session = Depends(get_db)
):
    store = db.query(WarehouseStore).filter(WarehouseStore.id == store_id).first()
    if not store:
        raise HTTPException(status_code=404, detail="Toko/Gudang tidak ditemukan!")

    # 🛡️ PROTEKSI CABANG TERAKHIR:
    if store.is_active:
        active_cnt = db.query(WarehouseStore).filter(WarehouseStore.is_active == True).count()
        if active_cnt <= 1:
            raise HTTPException(
                status_code=400,
                detail="Operasi Ditolak: Sistem harus memiliki minimal satu cabang toko yang aktif!"
            )

    store.is_active = False
    db.commit()
    return {"message": "Cabang toko berhasil dinonaktifkan"}
