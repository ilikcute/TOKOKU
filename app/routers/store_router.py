from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.orm import Session, joinedload
from sqlalchemy.exc import IntegrityError
from typing import List, Optional

from app.database import get_db
from app.models import (
    WarehouseStore, StoreTypeEnum, RackShelf, Product, ProductStock, User,
    StockMovement, TransactionDetail, GoodsReceiptDetail, SalesReturnDetail, PurchaseReturnDetail
)
from app.schemas import (
    StoreCreate, StoreUpdate, StoreOut,
    RackCreate, RackUpdate, RackOut, RackPlanogramOut, RackPlanogramItem
)
from app.auth import (
    get_current_user, require_permission, get_user_permissions,
    enforce_store_access, resolve_scoped_store_id, has_permission, can_view_cost,
    validate_raster_image_data_uri,
)
from app.utils.audit import record_audit_log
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
    store_id = resolve_scoped_store_id(current_user, store_id)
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
    query = query.order_by(RackShelf.code.asc(), RackShelf.id.asc())

    total_count = None
    eff_limit = limit or 50
    if page is not None:
        total_count = query.count()
        query = query.offset((page - 1) * eff_limit).limit(eff_limit)

    racks = query.all()

    # ⚡ PERF-005 & Konsistensi Planogram: Hitung produk unik per rak (assigned ke rak ATAU berstok di rak toko tersebut)
    rack_ids = [r.id for r in racks]
    rack_products_map = {rid: set() for rid in rack_ids}
    if rack_ids:
        # direct assignment
        direct_rows = db.query(Product.rack_id, Product.id).filter(
            Product.rack_id.in_(rack_ids),
            Product.is_active == True
        ).all()
        for rid, pid in direct_rows:
            rack_products_map[rid].add(pid)

        # physical stock on rack
        stock_rows = db.query(ProductStock.rack_shelf_id, ProductStock.product_id).join(
            Product, ProductStock.product_id == Product.id
        ).filter(
            ProductStock.rack_shelf_id.in_(rack_ids),
            ProductStock.stock_qty > 0,
            Product.is_active == True,
        ).all()
        for rid, pid in stock_rows:
            rack_products_map[rid].add(pid)

    results = []
    for r in racks:
        total_p_count = len(rack_products_map.get(r.id, set()))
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
    enforce_store_access(current_user, rack.warehouse_store_id, "Akses ditolak: Anda tidak berhak melihat planogram rak cabang lain.")

    # Fetch all active products placed or stocked on this rack (konsisten dengan list_racks)
    stocked_pids = [
        row[0] for row in db.query(ProductStock.product_id).filter(
            ProductStock.warehouse_store_id == rack.warehouse_store_id,
            ProductStock.rack_shelf_id == rack.id,
            ProductStock.stock_qty > 0
        ).distinct().all()
    ]
    p_conds = [Product.rack_id == rack.id]
    if stocked_pids:
        p_conds.append(Product.id.in_(stocked_pids))

    products = db.query(Product).options(
        joinedload(Product.category),
        joinedload(Product.unit_rel),
    ).filter(
        or_(*p_conds),
        Product.is_active == True
    ).order_by(Product.name.asc()).all()

    product_ids = [p.id for p in products]

    # Display stock: stok pada rak display ini per produk khusus di toko rak berada
    disp_stock_map = {}
    if product_ids:
        disp_rows = db.query(
            ProductStock.product_id,
            func.coalesce(func.sum(ProductStock.stock_qty), 0).label("qty")
        ).filter(
            ProductStock.product_id.in_(product_ids),
            ProductStock.warehouse_store_id == rack.warehouse_store_id,
            ProductStock.rack_shelf_id == rack.id
        ).group_by(ProductStock.product_id).all()
        disp_stock_map = {r.product_id: float(r.qty) for r in disp_rows}

    # Warehouse stock: stok di gudang toko ini (rack_shelf_id IS NULL) per produk
    wh_stock_map = {}
    if product_ids:
        wh_rows = db.query(
            ProductStock.product_id,
            func.coalesce(func.sum(ProductStock.stock_qty), 0).label("qty")
        ).filter(
            ProductStock.product_id.in_(product_ids),
            ProductStock.warehouse_store_id == rack.warehouse_store_id,
            ProductStock.rack_shelf_id.is_(None)
        ).group_by(ProductStock.product_id).all()
        wh_stock_map = {r.product_id: float(r.qty) for r in wh_rows}

    # Proteksi HPP terpusat melalui app.auth.can_view_cost()
    can_see_cost = can_view_cost(current_user)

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
            category_name=(p.category.name if p.category else None),
            unit=p.unit_rel.name if p.unit_rel else p.unit,
            buy_price=float(p.buy_price or 0.0) if can_see_cost else 0.0,
            sell_price=float(p.sell_price or 0.0),
            min_display_stock=p.min_display_stock if p.min_display_stock is not None else 5,
            max_display_stock=p.max_display_stock if p.max_display_stock is not None else 50,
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
    enforce_store_access(current_user, payload.warehouse_store_id, "Akses ditolak: Anda tidak berhak membuat rak untuk cabang lain.")
    code_clean = payload.code.strip().upper()
    name_clean = payload.name.strip()
    if not code_clean or not name_clean:
        raise HTTPException(status_code=400, detail="Kode dan nama rak tidak boleh kosong atau hanya spasi!")

    store = db.query(WarehouseStore).filter(WarehouseStore.id == payload.warehouse_store_id).first()
    if not store:
        raise HTTPException(status_code=404, detail="Toko/Gudang tidak ditemukan")
    if not store.is_active:
        raise HTTPException(status_code=400, detail="Tidak dapat mendaftarkan rak pada toko/cabang yang nonaktif!")

    store_type_val = store.type.value if hasattr(store.type, "value") else str(store.type)
    if store_type_val == "WAREHOUSE" and payload.is_display_rack:
        raise HTTPException(
            status_code=400,
            detail="Lokasi bertipe GUDANG tidak dapat memiliki rak Display Toko. Gunakan tipe Rak Gudang Cadangan (is_display_rack=False)."
        )

    existing = db.query(RackShelf).filter(
        RackShelf.warehouse_store_id == payload.warehouse_store_id,
        func.lower(RackShelf.code) == code_clean.lower()
    ).first()
    if existing:
        raise HTTPException(status_code=400, detail=f"Kode rak '{code_clean}' sudah ada di toko ini!")

    new_rack = RackShelf(
        warehouse_store_id=payload.warehouse_store_id,
        code=code_clean,
        name=name_clean,
        is_display_rack=payload.is_display_rack,
        description=payload.description.strip() if payload.description else None
    )
    try:
        db.add(new_rack)
        db.commit()
        db.refresh(new_rack)
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=400, detail=f"Kode rak '{code_clean}' sudah digunakan di toko ini!")

    return new_rack

@router.put("/racks/{rack_id}", response_model=RackOut)
def update_rack(
    rack_id: int,
    payload: RackUpdate,
    current_user: User = Depends(require_permission("master_racks")),
    db: Session = Depends(get_db)
):
    rack = db.query(RackShelf).filter(RackShelf.id == rack_id).first()
    if not rack:
        raise HTTPException(status_code=404, detail="Rak tidak ditemukan")
    enforce_store_access(current_user, rack.warehouse_store_id, "Akses ditolak: Anda tidak berhak mengubah rak cabang lain.")

    store = rack.store or db.query(WarehouseStore).filter(WarehouseStore.id == rack.warehouse_store_id).first()
    store_type_val = store.type.value if (store and hasattr(store.type, "value")) else (str(store.type) if store else "STORE")

    if payload.code is not None:
        code_clean = payload.code.strip().upper()
        if not code_clean:
            raise HTTPException(status_code=400, detail="Kode rak tidak boleh kosong atau hanya spasi!")
        existing = db.query(RackShelf).filter(
            RackShelf.warehouse_store_id == rack.warehouse_store_id,
            func.lower(RackShelf.code) == code_clean.lower(),
            RackShelf.id != rack_id
        ).first()
        if existing:
            raise HTTPException(status_code=400, detail=f"Kode rak '{code_clean}' sudah digunakan oleh rak lain di toko ini!")
        rack.code = code_clean

    if payload.name is not None:
        name_clean = payload.name.strip()
        if not name_clean:
            raise HTTPException(status_code=400, detail="Nama rak tidak boleh kosong atau hanya spasi!")
        rack.name = name_clean

    if payload.is_display_rack is not None:
        if store_type_val == "WAREHOUSE" and payload.is_display_rack:
            raise HTTPException(
                status_code=400,
                detail="Lokasi bertipe GUDANG tidak dapat memiliki rak Display Toko. Gunakan tipe Rak Gudang Cadangan (is_display_rack=False)."
            )
        if bool(payload.is_display_rack) != bool(rack.is_display_rack):
            stock_on_rack = db.query(ProductStock).filter(
                ProductStock.rack_shelf_id == rack_id,
                ProductStock.stock_qty > 0
            ).count()
            if stock_on_rack > 0:
                raise HTTPException(
                    status_code=400,
                    detail=f"Tipe rak '{rack.name}' tidak dapat diubah karena masih menampung {stock_on_rack} item berstok! Kosongkan stok rak terlebih dahulu."
                )
        rack.is_display_rack = payload.is_display_rack

    if payload.description is not None:
        rack.description = payload.description.strip() if payload.description else None

    try:
        db.commit()
        db.refresh(rack)
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=400, detail="Gagal memperbarui rak karena pelanggaran batasan data.")

    return rack

@router.delete("/racks/{rack_id}")
def delete_rack(
    rack_id: int,
    current_user: User = Depends(require_permission("master_racks")),
    db: Session = Depends(get_db)
):
    rack = db.query(RackShelf).filter(RackShelf.id == rack_id).first()
    if not rack:
        raise HTTPException(status_code=404, detail="Rak tidak ditemukan")
    enforce_store_access(current_user, rack.warehouse_store_id, "Akses ditolak: Anda tidak berhak menghapus rak cabang lain.")

    # 1. Tolak jika masih ada stok fisik > 0 di rak ini
    stock_count = db.query(ProductStock).filter(
        ProductStock.rack_shelf_id == rack_id,
        ProductStock.stock_qty > 0
    ).count()
    if stock_count > 0:
        raise HTTPException(
            status_code=400,
            detail=f"Rak '{rack.name}' tidak dapat dihapus karena masih menampung {stock_count} item produk berstok! Kosongkan stok terlebih dahulu melalui mutasi/penyesuaian stok."
        )

    # 2. Tolak jika rak memiliki riwayat transaksi atau pergerakan stok
    has_history = (
        db.query(StockMovement.id).filter(
            or_(StockMovement.from_rack_id == rack_id, StockMovement.to_rack_id == rack_id)
        ).first() is not None or
        db.query(TransactionDetail.id).filter(TransactionDetail.rack_shelf_id == rack_id).first() is not None or
        db.query(GoodsReceiptDetail.id).filter(GoodsReceiptDetail.rack_shelf_id == rack_id).first() is not None or
        db.query(SalesReturnDetail.id).filter(SalesReturnDetail.rack_shelf_id == rack_id).first() is not None or
        db.query(PurchaseReturnDetail.id).filter(PurchaseReturnDetail.rack_shelf_id == rack_id).first() is not None
    )
    if has_history:
        raise HTTPException(
            status_code=400,
            detail=f"Rak '{rack.name}' ({rack.code}) tidak dapat dihapus karena memiliki riwayat transaksi atau mutasi stok fisik."
        )

    # 3. Bersihkan record ProductStock dengan qty <= 0 agar tidak menjadi baris yatim (rack_shelf_id=None ganda)
    db.query(ProductStock).filter(
        ProductStock.rack_shelf_id == rack_id,
        ProductStock.stock_qty <= 0
    ).delete(synchronize_session=False)

    # 4. Lepaskan relasi rack_id pada produk yang di-assign ke rak ini
    db.query(Product).filter(Product.rack_id == rack_id).update({"rack_id": None})

    try:
        db.delete(rack)
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=400,
            detail=f"Rak '{rack.name}' tidak dapat dihapus karena masih terhubung dengan data transaksi lain di database."
        )

    return {"message": f"Rak '{rack.name}' berhasil dihapus"}


# =============================================================================
# 2. STORES MANAGEMENT
# =============================================================================
@router.get("", response_model=List[StoreOut])
def list_stores(
    type: Optional[str] = None,
    include_inactive: bool = False,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    query = db.query(WarehouseStore)
    scoped_store_id = resolve_scoped_store_id(current_user, None)
    if scoped_store_id is not None:
        query = query.filter(WarehouseStore.id == scoped_store_id)
    if not include_inactive:
        query = query.filter(WarehouseStore.is_active == True)
    if type:
        try:
            st_enum = StoreTypeEnum(type.strip().upper())
        except ValueError:
            raise HTTPException(
                status_code=400,
                detail=f"Tipe lokasi '{type}' tidak valid! Pilihan resmi: {[e.value for e in StoreTypeEnum]}"
            )
        query = query.filter(WarehouseStore.type == st_enum)
    return query.all()

def _validate_rop_window(days: int) -> int:
    if days not in (14, 30):
        raise HTTPException(status_code=400, detail="Jendela moving average ROP hanya mendukung 14 atau 30 hari.")
    return days


@router.post("", response_model=StoreOut)
def create_store(
    payload: StoreCreate,
    current_user: User = Depends(require_permission("settings_profile")),
    db: Session = Depends(get_db)
):
    if not has_permission(current_user, "*"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Akses ditolak: Hanya Admin yang berhak menambahkan cabang toko baru.")
    code_clean = payload.code.strip().upper()
    existing = db.query(WarehouseStore).filter(WarehouseStore.code.ilike(code_clean)).first()
    if existing:
        raise HTTPException(status_code=400, detail=f"Kode toko/gudang '{code_clean}' sudah digunakan!")

    st_type = payload.type.value if hasattr(payload.type, "value") else str(payload.type or "STORE")
    qris_clean = (payload.qris_static_payload or "").strip() or None
    if qris_clean:
        from app.services.payment_gateway_adapter import validate_emvco_qris_payload
        try:
            validate_emvco_qris_payload(qris_clean, require_static_merchant=True)
        except ValueError as ve:
            raise HTTPException(status_code=400, detail=f"Format QRIS statis toko tidak valid: {ve}")

    logo_clean = validate_raster_image_data_uri(payload.logo, max_chars=700_000, label="logo toko")
    new_store = WarehouseStore(
        code=code_clean,
        name=payload.name.strip(),
        type=st_type.upper(),
        address=payload.address.strip() if payload.address else None,
        phone=payload.phone.strip() if payload.phone else None,
        logo=logo_clean,
        qris_static_payload=qris_clean,
        auto_draft_po_on_eod=bool(payload.auto_draft_po_on_eod),
        rop_window_days=_validate_rop_window(int(payload.rop_window_days or 30)),
        is_active=payload.is_active if payload.is_active is not None else True
    )
    db.add(new_store)
    try:
        db.flush()
        record_audit_log(
            db, current_user, "STORE_CREATE", "warehouse_store", new_store.id,
            f"Cabang '{new_store.code}' ({new_store.name}) didaftarkan", store_id=new_store.id,
        )
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail=f"Kode toko/gudang '{code_clean}' sudah terdaftar atau bentrok dengan data yang ada.")
    db.refresh(new_store)
    return new_store

@router.get("/{store_id}", response_model=StoreOut)
def get_store(
    store_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    enforce_store_access(current_user, store_id, "Akses ditolak: Anda tidak berhak melihat detail profil cabang lain.")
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
    enforce_store_access(current_user, store_id, "Akses ditolak: Anda tidak berhak mengubah profil cabang lain.")
    if payload.is_active is False and not has_permission(current_user, "*"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Akses ditolak: Hanya Admin yang berhak menonaktifkan cabang toko."
        )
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
    if payload.logo is not None:
        store.logo = validate_raster_image_data_uri(payload.logo, max_chars=700_000, label="logo toko")
    if payload.qris_static_payload is not None:
        qris_clean = payload.qris_static_payload.strip() or None
        if qris_clean:
            from app.services.payment_gateway_adapter import validate_emvco_qris_payload
            try:
                validate_emvco_qris_payload(qris_clean, require_static_merchant=True)
            except ValueError as ve:
                raise HTTPException(status_code=400, detail=f"Format QRIS statis toko tidak valid: {ve}")
        store.qris_static_payload = qris_clean
    if payload.auto_draft_po_on_eod is not None:
        store.auto_draft_po_on_eod = bool(payload.auto_draft_po_on_eod)
    if payload.rop_window_days is not None:
        store.rop_window_days = _validate_rop_window(int(payload.rop_window_days))
    if payload.is_active is not None:
        store.is_active = payload.is_active

    try:
        record_audit_log(
            db, current_user, "STORE_UPDATE", "warehouse_store", store.id,
            f"Profil cabang '{store.code}' ({store.name}) diperbarui", store_id=store.id,
        )
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Gagal memperbarui data toko/gudang karena kode sudah digunakan atau bentrok data.")
    db.refresh(store)
    return store

@router.delete("/{store_id}")
def delete_store(
    store_id: int,
    current_user: User = Depends(require_permission("settings_profile")),
    db: Session = Depends(get_db)
):
    enforce_store_access(current_user, store_id, "Akses ditolak: Anda tidak berhak menonaktifkan cabang lain.")
    if not has_permission(current_user, "*"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Akses ditolak: Hanya Admin yang berhak menonaktifkan cabang toko."
        )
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
    record_audit_log(
        db, current_user, "STORE_DEACTIVATE", "warehouse_store", store.id,
        f"Cabang '{store.code}' ({store.name}) dinonaktifkan", store_id=store.id,
    )
    db.commit()
    return {"message": "Cabang toko berhasil dinonaktifkan"}
