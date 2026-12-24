from fastapi import APIRouter, Depends, HTTPException, Query, Body, status
from sqlalchemy.orm import Session, joinedload
from sqlalchemy import or_, and_, func
from sqlalchemy.exc import IntegrityError
from typing import List, Optional, Union
from app.utils.timezone import now_wib, get_now_wib_naive
from app.utils.money import to_decimal, quantize_money
import logging
import math
import uuid

logger = logging.getLogger("tokoku.products")

from app.database import get_db
from app.services.moving_average_service import receive_cost
from app.utils.db_retry import retry_on_db_deadlock
from app.models import (
    Product, Category, CategoryAuditLog, Unit, Supplier, ProductStock, RackShelf,
    StockMovement, MovementTypeEnum, WarehouseStore,
    PriceTagQueue, PriceTagStatusEnum, User, Promotion, PromotionTypeEnum,
    Transaction, TransactionDetail
)
from app.schemas import (
    CategoryCreate, CategoryUpdate, CategoryOut, CategoryPaginationOut,
    UnitCreate, UnitUpdate, UnitOut,
    ProductCreate, ProductUpdate, ProductOut, ProductTaxableBulkUpdate,
    PriceTagQueueCreate, PriceTagQueueBatchCreate, PriceTagMarkPrintedRequest, PriceTagQueueOut,
    PromotionCreate, PromotionUpdate, PromoSimulationRequest,
    BulkImportProductsRequest
)
from app.auth import get_current_user, require_permission, has_permission, enforce_store_access, resolve_scoped_store_id
from app.routers.pos_router import invalidate_promo_cache
from app.services.document_number_service import generate_promotion_code

router = APIRouter(prefix="/api/products", tags=["Products & Categories"])

# =============================================================================
# 1. CATEGORIES (STATIC SUBROUTES)
# =============================================================================
@router.get("/categories", response_model=Union[CategoryPaginationOut, List[CategoryOut]])
def list_categories(
    q: Optional[str] = None,
    is_active: Optional[bool] = None,
    page: Optional[int] = Query(None, ge=1, description="Nomor halaman (1-based)"),
    limit: Optional[int] = Query(None, ge=1, le=500, description="Jumlah data per halaman"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    query = db.query(Category)
    if is_active is not None:
        query = query.filter(Category.is_active == is_active)
    if q and q.strip():
        search_term = q.strip().replace("%", r"\%").replace("_", r"\_")
        search_fmt = f"%{search_term}%"
        query = query.filter(or_(Category.name.ilike(search_fmt, escape="\\"), Category.description.ilike(search_fmt, escape="\\")))
    query = query.order_by(Category.name.asc())

    total_count = None
    has_page = page is not None and isinstance(page, int)
    has_limit = limit is not None and isinstance(limit, int) and limit > 0
    if has_page:
        total_count = query.count()
        eff_limit = limit if has_limit else 50
        query = query.offset((page - 1) * eff_limit).limit(eff_limit)
    elif has_limit:
        query = query.limit(limit)

    results = query.all()
    if has_page:
        eff_limit = limit if has_limit else 50
        total_pages = max(1, (total_count + eff_limit - 1) // eff_limit) if eff_limit else 1
        return {
            "total_count": total_count,
            "page": page,
            "limit": eff_limit,
            "total_pages": total_pages,
            "items": results
        }
    return results

@router.post("/categories", response_model=CategoryOut)
def create_category(
    payload: CategoryCreate,
    current_user: User = Depends(require_permission("master_categories")),
    db: Session = Depends(get_db)
):
    name_clean = payload.name.strip()
    if not name_clean:
        raise HTTPException(status_code=400, detail="Nama kategori wajib diisi!")

    existing = db.query(Category).filter(func.lower(Category.name) == func.lower(name_clean)).first()
    if existing:
        if not existing.is_active:
            existing.is_active = True
            existing.name = name_clean
            existing.description = payload.description.strip() if payload.description else None
            if payload.default_is_taxable is not None:
                existing.default_is_taxable = payload.default_is_taxable
            db.add(CategoryAuditLog(
                category_id=existing.id,
                action="REACTIVATE",
                field_name="is_active",
                old_value="False",
                new_value="True",
                user_id=getattr(current_user, "id", None)
            ))
            db.commit()
            db.refresh(existing)
            logger.info(f"Kategori '{name_clean}' (ID {existing.id}) direaktivasi oleh '{getattr(current_user, 'username', 'system')}'.")
            return existing
        raise HTTPException(status_code=400, detail=f"Kategori '{name_clean}' sudah ada!")

    category = Category(
        name=name_clean,
        description=payload.description.strip() if payload.description else None,
        default_is_taxable=payload.default_is_taxable if payload.default_is_taxable is not None else True
    )
    db.add(category)
    try:
        db.commit()
        db.refresh(category)
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=400, detail=f"Kategori '{name_clean}' sudah ada!")

    db.add(CategoryAuditLog(
        category_id=category.id,
        action="CREATE",
        field_name="name",
        old_value=None,
        new_value=name_clean,
        user_id=getattr(current_user, "id", None)
    ))
    db.commit()
    return category

@router.put("/categories/{cat_id}", response_model=CategoryOut)
def update_category(
    cat_id: int,
    payload: CategoryUpdate,
    force: bool = False,
    current_user: User = Depends(require_permission("master_categories")),
    db: Session = Depends(get_db)
):
    cat = db.query(Category).filter(Category.id == cat_id).first()
    if not cat:
        raise HTTPException(status_code=404, detail="Kategori tidak ditemukan")

    uid = getattr(current_user, "id", None)

    if payload.name is not None:
        name_clean = payload.name.strip()
        if not name_clean:
            raise HTTPException(status_code=400, detail="Nama kategori tidak boleh kosong!")
        if cat.name.lower() != name_clean.lower():
            dup = db.query(Category).filter(
                func.lower(Category.name) == func.lower(name_clean),
                Category.id != cat_id
            ).first()
            if dup:
                raise HTTPException(status_code=400, detail=f"Kategori '{name_clean}' sudah terdaftar!")
            old_name = cat.name
            cat.name = name_clean
            db.add(CategoryAuditLog(
                category_id=cat.id, action="UPDATE", field_name="name",
                old_value=old_name, new_value=name_clean, user_id=uid
            ))

    if payload.description is not None:
        cat.description = payload.description.strip() if payload.description else None

    # Proteksi penonaktifan jika masih dipakai produk aktif
    if payload.is_active is False and cat.is_active is True:
        used_count = db.query(Product).filter(
            Product.is_active == True,
            Product.category_id == cat.id
        ).count()
        if used_count > 0 and not force:
            raise HTTPException(
                status_code=400,
                detail=f"Kategori '{cat.name}' masih digunakan oleh {used_count} produk aktif! Gunakan force=true jika tetap ingin menonaktifkan."
            )
        cat.is_active = False
        db.add(CategoryAuditLog(
            category_id=cat.id, action="DEACTIVATE", field_name="is_active",
            old_value="True", new_value="False", user_id=uid
        ))
    elif payload.is_active is True:
        if not cat.is_active:
            db.add(CategoryAuditLog(
                category_id=cat.id, action="REACTIVATE", field_name="is_active",
                old_value="False", new_value="True", user_id=uid
            ))
        cat.is_active = True

    if payload.default_is_taxable is not None and payload.default_is_taxable != cat.default_is_taxable:
        old_taxable = cat.default_is_taxable
        cat.default_is_taxable = payload.default_is_taxable
        db.add(CategoryAuditLog(
            category_id=cat.id, action="UPDATE", field_name="default_is_taxable",
            old_value=str(old_taxable), new_value=str(payload.default_is_taxable), user_id=uid
        ))

    # Sinkronisasi atomik ke seluruh produk kategori jika diminta
    if payload.apply_to_products:
        target_taxable = cat.default_is_taxable
        query = db.query(Product).filter(
            Product.category_id == cat.id,
            Product.is_taxable != target_taxable
        )
        updated_count = query.update(
            {Product.is_taxable: target_taxable},
            synchronize_session=False
        )
        db.add(CategoryAuditLog(
            category_id=cat.id, action="BULK_SET_TAXABLE", field_name="is_taxable",
            old_value=f"{updated_count} produk diubah", new_value=str(target_taxable), user_id=uid
        ))
        logger.info(f"User '{getattr(current_user, 'username', 'system')}' memperbarui status PPN kategori '{cat.name}' secara atomik: {updated_count} produk disetel is_taxable={target_taxable}.")

    try:
        db.commit()
        db.refresh(cat)
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=400, detail=f"Nama kategori '{cat.name}' bentrok dengan data lain!")

    return cat

@router.delete("/categories/{cat_id}")
def delete_category(
    cat_id: int,
    force: bool = False,
    current_user: User = Depends(require_permission("master_categories")),
    db: Session = Depends(get_db)
):
    cat = db.query(Category).filter(Category.id == cat_id).first()
    if not cat:
        raise HTTPException(status_code=404, detail="Kategori tidak ditemukan")

    used_count = db.query(Product).filter(
        Product.is_active == True,
        Product.category_id == cat.id
    ).count()
    if used_count > 0 and not force:
        raise HTTPException(
            status_code=400,
            detail=f"Kategori '{cat.name}' masih digunakan oleh {used_count} produk aktif! Gunakan force=true jika tetap ingin menonaktifkan."
        )

    cat.is_active = False
    uid = getattr(current_user, "id", None)
    db.add(CategoryAuditLog(
        category_id=cat.id, action="DEACTIVATE", field_name="is_active",
        old_value="True", new_value="False", user_id=uid
    ))
    db.commit()
    logger.info(f"Kategori '{cat.name}' (ID {cat_id}) dinonaktifkan oleh '{getattr(current_user, 'username', 'system')}' (used_count={used_count}, force={force}).")
    return {
        "message": f"Kategori '{cat.name}' berhasil dinonaktifkan",
        "affected_products": used_count
    }

# =============================================================================
# 1.5. UNITS (SATUAN PRODUK CRUD DENGAN KODE UNIK)
# =============================================================================
@router.get("/units")
def list_units(
    q: Optional[str] = None,
    is_active: Optional[bool] = None,
    page: Optional[int] = Query(None, ge=1, description="Nomor halaman (1-based)"),
    limit: Optional[int] = Query(None, ge=1, le=500, description="Jumlah data per halaman"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    query = db.query(Unit)
    if is_active is not None:
        query = query.filter(Unit.is_active == is_active)
    if q and q.strip():
        search_term = q.strip().replace("%", r"\%").replace("_", r"\_")
        search_fmt = f"%{search_term}%"
        query = query.filter(or_(
            Unit.code.ilike(search_fmt, escape="\\"),
            Unit.name.ilike(search_fmt, escape="\\"),
            Unit.symbol.ilike(search_fmt, escape="\\"),
            Unit.description.ilike(search_fmt, escape="\\")
        ))
    query = query.order_by(Unit.code.asc())

    total_count = None
    eff_limit = limit or 50
    if page is not None:
        total_count = query.count()
        query = query.offset((page - 1) * eff_limit).limit(eff_limit)

    results = query.all()
    if page is not None:
        return {
            "total_count": total_count,
            "page": page,
            "limit": eff_limit,
            "total_pages": (total_count + eff_limit - 1) // eff_limit if eff_limit else 1,
            "items": results
        }
    return results

@router.post("/units", response_model=UnitOut)
def create_unit(
    payload: UnitCreate,
    current_user: User = Depends(require_permission("master_units")),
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
        description=payload.description,
        is_active=bool(payload.is_active) if payload.is_active is not None else True,
    )
    db.add(unit)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail=f"Kode satuan '{code_clean}' sudah digunakan atau bentrok data!")
    db.refresh(unit)
    return unit

@router.put("/units/{unit_id}", response_model=UnitOut)
def update_unit(
    unit_id: int,
    payload: UnitUpdate,
    force: bool = False,
    current_user: User = Depends(require_permission("master_units")),
    db: Session = Depends(get_db)
):
    unit = db.query(Unit).filter(Unit.id == unit_id).first()
    if not unit:
        raise HTTPException(status_code=404, detail="Satuan tidak ditemukan")

    old_code = unit.code
    code_changed = False
    if payload.code is not None:
        code_clean = payload.code.strip().upper()
        if not code_clean:
            raise HTTPException(status_code=400, detail="Kode satuan tidak boleh kosong!")
        if code_clean != old_code:
            dup = db.query(Unit).filter(Unit.code == code_clean, Unit.id != unit_id).first()
            if dup:
                raise HTTPException(status_code=400, detail=f"Kode satuan '{code_clean}' sudah digunakan!")

            used_prod_count = db.query(Product).filter(
                or_(Product.unit_id == unit.id, Product.unit == old_code)
            ).count()
            if used_prod_count > 0 and not force:
                raise HTTPException(
                    status_code=409,
                    detail=f"Kode satuan '{old_code}' digunakan oleh {used_prod_count} produk. Mengubah kode akan memperbarui semua produk terkait. Gunakan force=true untuk konfirmasi."
                )
            unit.code = code_clean
            code_changed = True

    if payload.name is not None:
        name_clean = payload.name.strip()
        if not name_clean:
            raise HTTPException(status_code=400, detail="Nama satuan tidak boleh kosong!")
        unit.name = name_clean
    if payload.symbol is not None:
        unit.symbol = payload.symbol.strip()
    if payload.description is not None:
        unit.description = payload.description

    # Proteksi penonaktifan jika masih dipakai oleh produk aktif
    if payload.is_active is False and unit.is_active is True:
        used_count = db.query(Product).filter(
            Product.is_active == True,
            or_(Product.unit_id == unit.id, Product.unit == unit.code, Product.unit == old_code)
        ).count()
        if used_count > 0 and not force:
            raise HTTPException(
                status_code=409,
                detail=f"Satuan '{unit.name}' ({unit.code}) masih digunakan oleh {used_count} produk aktif! Gunakan force=true jika tetap ingin menonaktifkan."
            )
        unit.is_active = False
    elif payload.is_active is True:
        unit.is_active = True

    # Sinkronisasi ke produk bila kode berubah
    if code_changed:
        db.query(Product).filter(
            or_(Product.unit_id == unit.id, Product.unit == old_code)
        ).update({Product.unit: unit.code, Product.unit_id: unit.id}, synchronize_session=False)

    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Gagal memperbarui satuan karena kode bentrok dengan satuan lain!")
    db.refresh(unit)
    return unit

@router.delete("/units/{unit_id}")
def delete_unit(
    unit_id: int,
    force: bool = False,
    current_user: User = Depends(require_permission("master_units")),
    db: Session = Depends(get_db)
):
    unit = db.query(Unit).filter(Unit.id == unit_id).first()
    if not unit:
        raise HTTPException(status_code=404, detail="Satuan tidak ditemukan")

    used_count = db.query(Product).filter(
        Product.is_active == True,
        or_(Product.unit_id == unit.id, Product.unit == unit.code)
    ).count()
    if used_count > 0 and not force:
        raise HTTPException(
            status_code=400,
            detail=f"Satuan '{unit.name}' ({unit.code}) masih digunakan oleh {used_count} produk aktif! Gunakan force=true jika tetap ingin menonaktifkan."
        )

    unit.is_active = False
    db.commit()
    return {
        "message": f"Satuan '{unit.name}' ({unit.code}) berhasil dinonaktifkan",
        "affected_products": used_count
    }


# =============================================================================
# 2. PRICE TAG QUEUE (LABEL HARGA RAK)
# =============================================================================
@router.get("/price-tags/queue")
def get_price_tag_queue(
    status: Optional[str] = None,
    q: Optional[str] = None,
    store_id: Optional[int] = None,
    page: Optional[int] = Query(None, ge=1, description="Nomor halaman (1-based)"),
    limit: Optional[int] = Query(None, ge=1, le=500, description="Jumlah data per halaman"),
    current_user: User = Depends(require_permission("pricetag_manage")),
    db: Session = Depends(get_db)
):
    store_id = resolve_scoped_store_id(current_user, store_id)
    query = db.query(PriceTagQueue).options(
        joinedload(PriceTagQueue.product).joinedload(Product.rack)
    )
    if status and status != "ALL":
        try:
            st_enum = PriceTagStatusEnum(status.strip().upper())
        except ValueError:
            raise HTTPException(
                status_code=400,
                detail=f"Status price tag '{status}' tidak valid! Pilihan resmi: {[e.value for e in PriceTagStatusEnum]}"
            )
        query = query.filter(PriceTagQueue.status == st_enum)

    if store_id:
        query = query.filter(or_(PriceTagQueue.store_id == store_id, PriceTagQueue.store_id.is_(None)))

    if q and q.strip():
        search_kw = f"%{q.strip()}%"
        query = query.join(PriceTagQueue.product).filter(
            or_(Product.name.ilike(search_kw), Product.barcode.ilike(search_kw), Product.code.ilike(search_kw))
        )

    query = query.order_by(PriceTagQueue.created_at.desc())
    total_count = None
    has_page = page is not None and isinstance(page, int)
    has_limit = limit is not None and isinstance(limit, int) and limit > 0
    if has_page:
        total_count = query.count()
        eff_limit = limit if has_limit else 50
        query = query.offset((page - 1) * eff_limit).limit(eff_limit)
    elif has_limit:
        query = query.limit(limit)

    queues = query.all()
    result = []
    for q_ in queues:
        p = q_.product
        r_name = p.rack.name if (p and p.rack) else None
        result.append(PriceTagQueueOut(
            id=q_.id,
            store_id=q_.store_id,
            product_id=q_.product_id,
            product_name=p.name if p else "-",
            barcode=p.barcode if p else "-",
            code=p.code if p else None,
            sku=p.sku if p else None,
            unit=p.unit if p else "PCS",
            is_taxable=bool(p.is_taxable) if p else False,
            rack_name=r_name,
            old_price=float(q_.old_price),
            new_price=float(q_.new_price),
            sell_price=float(p.sell_price or 0.0) if p else None,
            status=q_.status.value,
            created_at=q_.created_at
        ))
    if has_page:
        eff_limit = limit if has_limit else 50
        total_pages = max(1, (total_count + eff_limit - 1) // eff_limit)
        return {
            "total_count": total_count,
            "page": page,
            "limit": eff_limit,
            "total_pages": total_pages,
            "items": result
        }
    return result

@router.post("/price-tags/queue")
def add_to_price_tag_queue(
    payload: PriceTagQueueCreate,
    current_user: User = Depends(require_permission("pricetag_manage")),
    db: Session = Depends(get_db)
):
    target_store_id = resolve_scoped_store_id(
        current_user,
        payload.store_id,
        "Akses ditolak: Anda tidak berhak menambah antrean label harga untuk cabang lain.",
    )
    prod = db.query(Product).filter(Product.id == payload.product_id).first()
    if not prod:
        raise HTTPException(status_code=404, detail="Produk tidak ditemukan")
    
    new_price = float(payload.new_price if payload.new_price is not None else prod.sell_price)
    old_price = float(payload.old_price if payload.old_price is not None else prod.sell_price)

    queue_item = PriceTagQueue(
        store_id=target_store_id,
        product_id=prod.id,
        old_price=old_price,
        new_price=new_price,
        status=PriceTagStatusEnum.PENDING,
        created_by=getattr(current_user, "id", None)
    )
    db.add(queue_item)
    db.commit()
    db.refresh(queue_item)
    return {"message": f"Produk '{prod.name}' berhasil ditambahkan ke antrean cetak label rak", "id": queue_item.id}

@router.post("/price-tags/queue-batch")
def add_batch_to_price_tag_queue(
    payload: PriceTagQueueBatchCreate,
    current_user: User = Depends(require_permission("pricetag_manage")),
    db: Session = Depends(get_db)
):
    target_store_id = resolve_scoped_store_id(
        current_user,
        payload.store_id,
        "Akses ditolak: Anda tidak berhak menambah antrean label harga untuk cabang lain.",
    )
    
    prod_ids = []
    custom_prices = {}
    if payload.items:
        for it in payload.items:
            pid = it.get("product_id")
            if pid:
                prod_ids.append(pid)
                custom_prices[pid] = (it.get("old_price"), it.get("new_price"))
    elif payload.product_ids:
        prod_ids = list(payload.product_ids)
        
    if not prod_ids:
        raise HTTPException(status_code=400, detail="Daftar ID produk tidak boleh kosong!")
        
    products = db.query(Product).filter(Product.id.in_(prod_ids), Product.is_active == True).all()
    if not products:
        raise HTTPException(status_code=404, detail="Tidak ada produk valid yang ditemukan!")
        
    created_count = 0
    now = now_wib().replace(tzinfo=None)
    user_id = getattr(current_user, "id", None)
    
    # Mencegah duplikasi item antrean yang masih berstatus PENDING
    existing_pending_pids = set(
        r[0] for r in db.query(PriceTagQueue.product_id).filter(
            PriceTagQueue.product_id.in_(prod_ids),
            PriceTagQueue.status == PriceTagStatusEnum.PENDING,
            or_(PriceTagQueue.store_id == target_store_id, PriceTagQueue.store_id.is_(None)) if target_store_id else True
        ).all()
    )
    
    for prod in products:
        if prod.id in existing_pending_pids:
            continue
        if prod.id in custom_prices:
            op, np = custom_prices[prod.id]
            old_p = float(op if op is not None else prod.sell_price)
            new_p = float(np if np is not None else prod.sell_price)
        else:
            old_p = float(prod.sell_price or 0)
            new_p = float(prod.sell_price or 0)
            
        queue_item = PriceTagQueue(
            store_id=target_store_id,
            product_id=prod.id,
            old_price=old_p,
            new_price=new_p,
            status=PriceTagStatusEnum.PENDING,
            created_at=now,
            created_by=user_id
        )
        db.add(queue_item)
        created_count += 1
        
    db.commit()
    msg = f"{created_count} produk berhasil ditambahkan ke antrean cetak label rak"
    if len(existing_pending_pids) > 0:
        msg += f" ({len(existing_pending_pids)} produk dilewati karena sudah ada dalam antrean PENDING)"
    return {"message": msg, "count": created_count}

@router.post("/price-tags/mark-printed")
def mark_price_tags_printed(
    payload: Union[PriceTagMarkPrintedRequest, List[int]] = Body(...),
    current_user: User = Depends(require_permission("pricetag_manage")),
    db: Session = Depends(get_db)
):
    if isinstance(payload, list):
        ids = payload
    elif isinstance(payload, PriceTagMarkPrintedRequest):
        ids = payload.ids
    elif isinstance(payload, dict):
        ids = payload.get("ids", [])
    else:
        ids = []
        
    if ids:
        scoped_store = resolve_scoped_store_id(current_user, None)
        if scoped_store is not None:
            foreign = db.query(PriceTagQueue.id).filter(
                PriceTagQueue.id.in_(ids),
                PriceTagQueue.store_id.isnot(None),
                PriceTagQueue.store_id != scoped_store
            ).first()
            if foreign:
                raise HTTPException(status_code=403, detail="Akses ditolak: Anda tidak berhak mengubah antrean label harga cabang lain.")
        db.query(PriceTagQueue).filter(PriceTagQueue.id.in_(ids)).update(
            {PriceTagQueue.status: PriceTagStatusEnum.PRINTED},
            synchronize_session=False
        )
        db.commit()
    return {"message": f"{len(ids)} label harga berhasil ditandai telah dicetak"}

@router.delete("/price-tags/queue/{queue_id}")
def delete_price_tag_queue(
    queue_id: int,
    current_user: User = Depends(require_permission("pricetag_manage")),
    db: Session = Depends(get_db)
):
    q = db.query(PriceTagQueue).filter(PriceTagQueue.id == queue_id).first()
    if q:
        enforce_store_access(current_user, q.store_id, "Akses ditolak: Anda tidak berhak menghapus antrean label harga cabang lain.")
        db.delete(q)
        db.commit()
    return {"message": "Antrean label harga berhasil dihapus"}

@router.delete("/price-tags/clear-completed")
def clear_completed_price_tags(
    store_id: Optional[int] = None,
    current_user: User = Depends(require_permission("pricetag_manage")),
    db: Session = Depends(get_db)
):
    store_id = resolve_scoped_store_id(
        current_user,
        store_id,
        "Akses ditolak: Anda hanya dapat membersihkan antrean label harga cabang Anda sendiri.",
    )
    query = db.query(PriceTagQueue).filter(PriceTagQueue.status == PriceTagStatusEnum.PRINTED)
    if store_id:
        query = query.filter(or_(PriceTagQueue.store_id == store_id, PriceTagQueue.store_id.is_(None)))
    deleted = query.delete(synchronize_session=False)
    db.commit()
    logger.info(f"Pembersihan antrean label harga selesai: {deleted} item oleh '{current_user.username}' (store_id={store_id}).")
    return {
        "message": f"{deleted} riwayat antrean selesai telah dibersihkan",
        "deleted_count": deleted,
        "cleared_by": current_user.username
    }


# =============================================================================
# 3. UNITS & PROMOTIONS (STATIC SUBROUTES)
# =============================================================================
@router.get("/units/list")
def list_standard_units(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    units = db.query(Unit.code).filter(Unit.is_active == True).order_by(Unit.code.asc()).all()
    if units:
        return [u.code for u in units]
    return ["PCS", "BKS", "BTL", "KOTAK", "SAK", "POUCH", "KG", "GRAM", "LTR", "PACK", "DUS", "RENCENG", "CUP", "TUBE", "ROLL"]

@router.get("/promotions/list")
def list_promotions(
    q: Optional[str] = None,
    promo_type: Optional[str] = None,
    is_active: Optional[bool] = None,
    page: Optional[int] = Query(None, ge=1, description="Nomor halaman (1-based)"),
    limit: Optional[int] = Query(None, ge=1, le=500, description="Jumlah data per halaman"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    query = db.query(Promotion).options(
        joinedload(Promotion.product),
        joinedload(Promotion.category),
        joinedload(Promotion.reward_product)
    )
    if is_active is True:
        query = query.filter(Promotion.is_active == True)
    elif is_active is False:
        query = query.filter(Promotion.is_active == False)

    if promo_type:
        try:
            pt_enum = PromotionTypeEnum(promo_type.strip().upper())
        except ValueError:
            raise HTTPException(
                status_code=400,
                detail=f"Tipe promosi '{promo_type}' tidak valid! Pilihan resmi: {[e.value for e in PromotionTypeEnum]}"
            )
        query = query.filter(Promotion.promo_type == pt_enum)
    if q:
        search_fmt = f"%{q.strip()}%"
        query = query.filter(
            or_(
                Promotion.code.ilike(search_fmt),
                Promotion.name.ilike(search_fmt),
                Promotion.product.has(or_(Product.code.ilike(search_fmt), Product.name.ilike(search_fmt)))
            )
        )
    query = query.order_by(Promotion.id.desc())

    total_count = None
    eff_limit = limit or 50
    if page is not None:
        total_count = query.count()
        query = query.offset((page - 1) * eff_limit).limit(eff_limit)

    promos = query.all()
    results = []
    for pr in promos:
        results.append({
            "id": pr.id,
            "code": pr.code,
            "name": pr.name,
            "promo_type": pr.promo_type.value if hasattr(pr.promo_type, "value") else str(pr.promo_type),
            "product_id": pr.product_id,
            "product_name": pr.product.name if pr.product else ("Per Kategori: " + pr.category.name if pr.category else "Seluruh Produk (Nota)"),
            "product_barcode": pr.product.barcode if pr.product else "-",
            "product_sku": pr.product.code if pr.product else "-",
            "category_id": pr.category_id,
            "category_name": pr.category.name if pr.category else None,
            "reward_product_id": pr.reward_product_id,
            "reward_product_name": pr.reward_product.name if pr.reward_product else None,
            "reward_product_barcode": pr.reward_product.barcode if pr.reward_product else "-",
            "reward_product_sell_price": float(pr.reward_product.sell_price) if pr.reward_product else (float(pr.product.sell_price) if pr.product else 0.0),
            "reward_product_unit": pr.reward_product.unit if pr.reward_product else (pr.product.unit if pr.product else "PCS"),
            "reward_qty": float(pr.reward_qty or 1.0),
            "discount_percent": float(pr.discount_percent or 0.0),
            "discount_amount": float(pr.discount_amount or 0),
            "min_purchase_qty": float(pr.min_purchase_qty or 1.0),
            "min_purchase_amount": float(pr.min_purchase_amount or 0),
            "is_stackable": bool(pr.is_stackable),
            "floor_price_protection": bool(pr.floor_price_protection),
            "target_tier": pr.target_tier or "ALL",
            "auto_price_tag": bool(pr.auto_price_tag),
            "start_date": str(pr.start_date) if pr.start_date else "-",
            "end_date": str(pr.end_date) if pr.end_date else "-",
            "is_active": pr.is_active
        })
    if page is not None:
        return {
            "total_count": total_count,
            "page": page,
            "limit": eff_limit,
            "total_pages": (total_count + eff_limit - 1) // eff_limit if eff_limit else 1,
            "items": results
        }
    return results

@router.post("/promotions/simulate")
def simulate_promotion(
    payload: PromoSimulationRequest,
    current_user: User = Depends(require_permission(["master_promos", "master_products_price"])),
    db: Session = Depends(get_db)
):
    product_id = payload.product_id
    category_id = payload.category_id
    promo_type = payload.promo_type or "DIRECT_DISCOUNT"
    discount_percent = float(payload.discount_percent or 0.0)
    discount_amount = float(payload.discount_amount or 0.0)
    min_purchase_qty = float(payload.min_purchase_qty or 1.0)
    reward_product_id = payload.reward_product_id
    reward_qty = float(payload.reward_qty or 1.0)

    if not product_id and not category_id:
        return {
            "success": False,
            "summary": "Pilih produk target terlebih dahulu untuk disimulasikan.",
            "items": []
        }

    target_products = []
    if product_id:
        p = db.query(Product).filter(Product.id == product_id, Product.is_active == True).first()
        if p:
            target_products.append(p)
    elif category_id:
        target_products = db.query(Product).filter(Product.category_id == category_id, Product.is_active == True).limit(20).all()

    if not target_products:
        return {
            "success": False,
            "summary": "Tidak ada produk target untuk disimulasikan.",
            "items": []
        }

    reward_prod = None
    if promo_type == "BUY_X_GET_Y":
        if not reward_product_id:
            return {
                "success": False,
                "summary": "Pilih item hadiah terlebih dahulu untuk simulasi Beli X Gratis Y.",
                "items": []
            }
        reward_prod = db.query(Product).filter(Product.id == reward_product_id).first()
        if not reward_prod:
            return {
                "success": False,
                "summary": "Item hadiah yang dipilih tidak ditemukan.",
                "items": []
            }

    from app.config import CUSTOMER_TIER_DISCOUNTS
    from app.utils.money import ZERO_MONEY as ZERO, to_decimal, quantize_money
    sim_tier = (getattr(payload, "customer_tier", None) or "REGULAR").strip().upper()
    sim_is_stackable = bool(getattr(payload, "is_stackable", False))
    member_disc_pct = to_decimal(CUSTOMER_TIER_DISCOUNTS.get(sim_tier, 0) or 0)
    d_disc_pct = to_decimal(discount_percent)
    d_disc_amt = to_decimal(discount_amount)
    d_min_qty = to_decimal(min_purchase_qty)
    d_reward_qty = to_decimal(reward_qty)

    results = []
    has_loss = False
    has_low = False
    show_cost = _can_view_product_cost(current_user)

    for prod in target_products:
        buy_price = to_decimal(prod.buy_price or 0)
        normal_sell_price = to_decimal(prod.sell_price or 0)
        normal_margin_rp = quantize_money(normal_sell_price - buy_price)
        normal_margin_pct = (normal_margin_rp / normal_sell_price * to_decimal(100)) if normal_sell_price > ZERO else ZERO

        discount_promo_rp = ZERO
        discount_member_rp = quantize_money((member_disc_pct / to_decimal(100)) * normal_sell_price) if member_disc_pct > ZERO else ZERO
        reward_info = None
        effective_hpp = buy_price

        if promo_type == "BUY_X_GET_Y":
            reward_name = reward_prod.name
            reward_price = to_decimal(reward_prod.sell_price or 0)
            reward_buy_price = to_decimal(reward_prod.buy_price or 0)
            reward_info = f"Beli {min_purchase_qty:g} unit gratis {reward_qty:g} unit '{reward_name}'"

            # Nilai hadiah per unit pemicu, agar normal - diskon = harga akhir tetap konsisten.
            discount_promo_rp = quantize_money((d_reward_qty * reward_price) / d_min_qty) if d_min_qty > ZERO else ZERO
            total_bundle_rev = d_min_qty * normal_sell_price
            if discount_member_rp > ZERO:
                if sim_is_stackable:
                    total_bundle_rev = max(ZERO, total_bundle_rev - (d_min_qty * discount_member_rp))
                else:
                    discount_member_rp = ZERO
            total_bundle_cost = (d_min_qty * buy_price) + (d_reward_qty * reward_buy_price)
            bundle_profit = total_bundle_rev - total_bundle_cost
            new_margin_rp = quantize_money(bundle_profit / d_min_qty) if d_min_qty > ZERO else ZERO
            new_margin_pct = (bundle_profit / total_bundle_rev * to_decimal(100)) if total_bundle_rev > ZERO else ZERO
            total_discount_rp = discount_promo_rp + discount_member_rp
            final_sell_price = quantize_money(max(ZERO, normal_sell_price - total_discount_rp))
            effective_hpp = quantize_money(total_bundle_cost / d_min_qty) if d_min_qty > ZERO else buy_price
        else:
            if promo_type in ("DIRECT_DISCOUNT", "MIN_PURCHASE"):
                if d_disc_pct > ZERO:
                    discount_promo_rp = quantize_money((d_disc_pct / to_decimal(100)) * normal_sell_price)
                elif d_disc_amt > ZERO:
                    discount_promo_rp = quantize_money(d_disc_amt)

            if sim_is_stackable:
                total_discount_rp = discount_promo_rp + discount_member_rp
            elif discount_member_rp > discount_promo_rp:
                discount_promo_rp = ZERO
                total_discount_rp = discount_member_rp
            else:
                discount_member_rp = ZERO
                total_discount_rp = discount_promo_rp
            final_sell_price = quantize_money(max(ZERO, normal_sell_price - total_discount_rp))
            new_margin_rp = quantize_money(final_sell_price - buy_price)
            new_margin_pct = (new_margin_rp / final_sell_price * to_decimal(100)) if final_sell_price > ZERO else ZERO

        warning_msg = None
        if new_margin_rp < ZERO:
            margin_status = "LOSS"
            margin_status_label = "🔴 BAHAYA / JUAL DI BAWAH MODAL"
            warning_msg = (
                f"Harga akhir (Rp {final_sell_price:,.0f}) di bawah modal HPP (Rp {effective_hpp:,.0f}). Toko merugi Rp {abs(new_margin_rp):,.0f}/pcs!"
                if show_cost else "Harga akhir berada di bawah batas modal produk."
            )
            has_loss = True
        elif new_margin_pct < to_decimal(5):
            margin_status = "LOW_MARGIN"
            margin_status_label = "🟡 MARGIN TIPIS (< 5%)"
            warning_msg = (
                f"Sisa margin sangat tipis ({float(new_margin_pct):.1f}% / Rp {new_margin_rp:,.0f})."
                if show_cost else "Margin promo berada di bawah batas aman (< 5%)."
            )
            has_low = True
        else:
            margin_status = "SAFE"
            margin_status_label = "🟢 MARGIN AMAN"

        results.append({
            "product_id": prod.id,
            "product_code": prod.code or prod.sku,
            "product_name": prod.name,
            "buy_price": float(buy_price) if show_cost else 0.0,
            "normal_sell_price": float(normal_sell_price),
            "normal_margin_rp": float(normal_margin_rp) if show_cost else 0.0,
            "normal_margin_pct": float(quantize_money(normal_margin_pct)) if show_cost else 0.0,
            "discount_promo_rp": float(quantize_money(discount_promo_rp)),
            "discount_member_rp": float(quantize_money(discount_member_rp)),
            "total_discount_rp": float(quantize_money(total_discount_rp)),
            "final_sell_price": float(final_sell_price),
            "new_margin_rp": float(new_margin_rp) if show_cost else 0.0,
            "new_margin_pct": float(quantize_money(new_margin_pct)) if show_cost else 0.0,
            "margin_status": margin_status,
            "margin_status_label": margin_status_label,
            "warning_message": warning_msg,
            "reward_info": reward_info
        })

    if has_loss:
        summary = "⚠️ Peringatan: Terdapat produk dengan harga jual promo di bawah modal HPP!"
    elif has_low:
        summary = "Perhatian: Terdapat produk dengan margin laba tipis di bawah 5%."
    else:
        summary = "✓ Simulasi sukses: Semua margin produk berada dalam batas aman (≥ 5%)."

    return {
        "success": True,
        "summary": summary,
        "items": results
    }

@router.post("/promotions")
def create_promotion(
    payload: PromotionCreate,
    current_user: User = Depends(require_permission("master_promos")),
    db: Session = Depends(get_db)
):
    name = (payload.name or "").strip()
    if not name:
        raise HTTPException(status_code=400, detail="Nama promo wajib diisi!")

    raw_code = payload.code
    is_auto_code = not raw_code or not raw_code.strip()
    if is_auto_code:
        code = generate_promotion_code(db)
    else:
        code = raw_code.strip().upper()
        if db.query(Promotion).filter(Promotion.code == code).first():
            raise HTTPException(status_code=400, detail=f"Kode promo '{code}' sudah digunakan!")

    promo_type_str = payload.promo_type or "DIRECT_DISCOUNT"
    try:
        promo_type_enum = PromotionTypeEnum(promo_type_str)
    except (ValueError, KeyError):
        raise HTTPException(
            status_code=400,
            detail=f"Tipe promosi '{promo_type_str}' tidak valid! Pilihan: {[e.value for e in PromotionTypeEnum]}"
        )

    if promo_type_enum == PromotionTypeEnum.MIN_PURCHASE:
        raise HTTPException(
            status_code=400,
            detail="Tipe promosi MIN_PURCHASE tidak lagi didukung. Promosi yang diizinkan hanya Potongan Langsung Item Tertentu atau Beli Item Tertentu Gratis Item Tertentu!"
        )

    prod_id = payload.product_id
    if not prod_id:
        raise HTTPException(
            status_code=400,
            detail="Promosi wajib memilih produk target tertentu (product_id wajib diisi)!"
        )

    target_prod = db.query(Product).filter(Product.id == prod_id).first()
    if not target_prod:
        raise HTTPException(status_code=400, detail=f"Produk target dengan ID {prod_id} tidak ditemukan!")

    reward_prod = None
    reward_prod_id = payload.reward_product_id
    if promo_type_enum == PromotionTypeEnum.BUY_X_GET_Y:
        if not reward_prod_id:
            raise HTTPException(
                status_code=400,
                detail="Promosi Beli X Gratis Y wajib memilih produk hadiah (reward_product_id wajib diisi)!"
            )
        reward_prod = db.query(Product).filter(Product.id == reward_prod_id).first()
        if not reward_prod:
            raise HTTPException(status_code=400, detail=f"Produk hadiah dengan ID {reward_prod_id} tidak ditemukan!")

    start_d = payload.start_date
    end_d = payload.end_date
    if start_d and end_d and end_d < start_d:
        raise HTTPException(
            status_code=400,
            detail="Tanggal akhir promosi tidak boleh lebih awal dari tanggal mulai!"
        )

    disc_pct = float(payload.discount_percent or 0)
    disc_amt = float(payload.discount_amount or 0)
    if disc_pct > 0 and disc_amt > 0:
        raise HTTPException(
            status_code=400,
            detail="Pilih salah satu tipe diskon: diskon persen atau diskon nominal (tidak boleh keduanya sekaligus)!"
        )

    floor_prot = bool(payload.floor_price_protection if payload.floor_price_protection is not None else True)
    if not floor_prot and not has_permission(current_user, "master_products_price"):
        raise HTTPException(
            status_code=403,
            detail="Akses ditolak: Mematikan proteksi harga modal memerlukan izin ubah harga produk (master_products_price)."
        )
    if floor_prot:
        show_cost = _can_view_product_cost(current_user)
        sell_p = float(target_prod.sell_price or 0.0)
        buy_p = float(target_prod.buy_price or 0.0)

        if promo_type_enum == PromotionTypeEnum.DIRECT_DISCOUNT and buy_p > 0:
            disc_val = (disc_pct / 100.0 * sell_p) if disc_pct > 0 else disc_amt
            if (sell_p - disc_val) < buy_p:
                detail_msg = (
                    f"Diskon promosi membuat harga jual (Rp {sell_p - disc_val:,.0f}) di bawah modal HPP (Rp {buy_p:,.0f})! Margin tidak boleh minus saat proteksi harga modal aktif."
                    if show_cost else "Diskon promosi membuat harga jual berada di bawah batas modal produk saat proteksi harga modal aktif."
                )
                raise HTTPException(status_code=400, detail=detail_msg)

        elif promo_type_enum == PromotionTypeEnum.BUY_X_GET_Y and reward_prod:
            min_q = float(payload.min_purchase_qty or 1.0)
            rew_q = float(payload.reward_qty or 1.0)
            rew_buy_p = float(reward_prod.buy_price or 0.0)
            if buy_p > 0 or rew_buy_p > 0:
                bundle_revenue = min_q * sell_p
                bundle_cost = (min_q * buy_p) + (rew_q * rew_buy_p)
                if bundle_revenue < bundle_cost:
                    detail_msg = (
                        f"Paket Beli {min_q:g} Gratis {rew_q:g} menghasilkan margin minus! Pendapatan paket (Rp {bundle_revenue:,.0f}) lebih kecil dari total modal HPP (Rp {bundle_cost:,.0f})."
                        if show_cost else f"Paket Beli {min_q:g} Gratis {rew_q:g} menghasilkan harga jual di bawah batas modal produk."
                    )
                    raise HTTPException(status_code=400, detail=detail_msg)

    auto_pt = bool(payload.auto_price_tag) if payload.auto_price_tag is not None else True
    cat_id = payload.category_id

    new_promo = Promotion(
        code=code.upper(),
        name=name,
        promo_type=promo_type_enum,
        product_id=prod_id,
        category_id=cat_id,
        reward_product_id=reward_prod_id,
        reward_qty=float(payload.reward_qty or 1.0),
        discount_percent=float(payload.discount_percent or 0),
        discount_amount=float(payload.discount_amount or 0),
        min_purchase_qty=float(payload.min_purchase_qty or 1.0),
        min_purchase_amount=float(payload.min_purchase_amount or 0),
        is_stackable=bool(payload.is_stackable or False),
        floor_price_protection=floor_prot,
        target_tier=str(payload.target_tier or "ALL"),
        auto_price_tag=auto_pt,
        start_date=start_d,
        end_date=end_d,
        is_active=payload.is_active if payload.is_active is not None else True
    )

    # Hitung harga promo untuk antrean price tag jika auto_price_tag aktif dan promo DIRECT_DISCOUNT
    pt_data = None
    if auto_pt and prod_id and promo_type_enum == PromotionTypeEnum.DIRECT_DISCOUNT:
        old_p = float(target_prod.sell_price or 0.0)
        disc_pct_val = float(new_promo.discount_percent or 0.0)
        if disc_pct_val > 0:
            new_p = max(0.0, old_p - (disc_pct_val / 100.0 * old_p))
        elif new_promo.discount_amount and new_promo.discount_amount > 0:
            new_p = max(0.0, old_p - float(new_promo.discount_amount))
        else:
            new_p = old_p
        if new_p < old_p:
            pt_data = (old_p, new_p)

    # ⚡ ATOMIC TRANSACTION: Simpan promosi & antrean price tag dalam 1 transaksi DB utuh
    max_attempts = 5
    for attempt in range(max_attempts):
        try:
            db.add(new_promo)
            if pt_data:
                db.add(PriceTagQueue(
                    store_id=getattr(current_user, "warehouse_store_id", None),
                    product_id=prod_id,
                    old_price=pt_data[0],
                    new_price=pt_data[1],
                    status=PriceTagStatusEnum.PENDING,
                    created_by=getattr(current_user, "id", None)
                ))
            db.commit()
            db.refresh(new_promo)
            break
        except IntegrityError:
            db.rollback()
            if is_auto_code and attempt < max_attempts - 1:
                new_promo.code = generate_promotion_code(db)
                continue
            raise HTTPException(status_code=400, detail=f"Kode promo '{new_promo.code}' sudah digunakan!")

    invalidate_promo_cache()
    return {"message": "Promosi berhasil dibuat", "id": new_promo.id, "code": new_promo.code}

@router.put("/promotions/{promo_id}")
def update_promotion(
    promo_id: int,
    payload: PromotionUpdate,
    current_user: User = Depends(require_permission("master_promos")),
    db: Session = Depends(get_db)
):
    pr = db.query(Promotion).filter(Promotion.id == promo_id).first()
    if not pr:
        raise HTTPException(status_code=404, detail="Promosi tidak ditemukan")

    data = payload.model_dump(exclude_unset=True)

    new_start = data.get("start_date", pr.start_date)
    new_end = data.get("end_date", pr.end_date)
    if new_start and new_end and new_end < new_start:
        raise HTTPException(
            status_code=400,
            detail="Tanggal akhir promosi tidak boleh lebih awal dari tanggal mulai!"
        )

    eval_pct = float(data.get("discount_percent", pr.discount_percent or 0) or 0)
    eval_amt = float(data.get("discount_amount", pr.discount_amount or 0) or 0)
    if eval_pct > 0 and eval_amt > 0:
        raise HTTPException(
            status_code=400,
            detail="Pilih salah satu tipe diskon: diskon persen atau diskon nominal (tidak boleh keduanya sekaligus)!"
        )

    if "name" in data and data["name"]:
        pr.name = data["name"]
    if "promo_type" in data and data["promo_type"]:
        try:
            new_pt = PromotionTypeEnum(data["promo_type"])
            if new_pt == PromotionTypeEnum.MIN_PURCHASE:
                raise HTTPException(
                    status_code=400,
                    detail="Tipe promosi MIN_PURCHASE tidak lagi didukung. Promosi yang diizinkan hanya Potongan Langsung Item Tertentu atau Beli Item Tertentu Gratis Item Tertentu!"
                )
            pr.promo_type = new_pt
        except ValueError:
            raise HTTPException(
                status_code=400,
                detail=f"Tipe promosi '{data['promo_type']}' tidak valid! Pilihan: {[e.value for e in PromotionTypeEnum]}"
            )
    if "product_id" in data:
        if not data["product_id"]:
            raise HTTPException(status_code=400, detail="Promosi wajib memilih produk target tertentu (product_id wajib diisi)!")
        if not db.query(Product.id).filter(Product.id == data["product_id"]).first():
            raise HTTPException(status_code=404, detail="Produk target promosi tidak ditemukan!")
        pr.product_id = data["product_id"]
    if "category_id" in data:
        pr.category_id = data["category_id"] or None
    if "reward_product_id" in data:
        if data["reward_product_id"] and not db.query(Product.id).filter(Product.id == data["reward_product_id"]).first():
            raise HTTPException(status_code=404, detail="Produk hadiah promosi tidak ditemukan!")
        pr.reward_product_id = data["reward_product_id"] or None

    effective_pid = pr.product_id
    effective_pt = pr.promo_type
    effective_rid = pr.reward_product_id

    if not effective_pid:
        raise HTTPException(status_code=400, detail="Promosi wajib memilih produk target tertentu (product_id wajib diisi)!")

    if effective_pt == PromotionTypeEnum.BUY_X_GET_Y and not effective_rid:
        raise HTTPException(status_code=400, detail="Promosi Beli X Gratis Y wajib memilih produk hadiah (reward_product_id wajib diisi)!")

    if "floor_price_protection" in data and data["floor_price_protection"] is False and not has_permission(current_user, "master_products_price"):
        raise HTTPException(
            status_code=403,
            detail="Akses ditolak: Mematikan proteksi harga modal memerlukan izin ubah harga produk (master_products_price)."
        )
    eval_floor = data.get("floor_price_protection", pr.floor_price_protection)
    if eval_floor and effective_pid:
        show_cost = _can_view_product_cost(current_user)
        target_prod = db.query(Product).filter(Product.id == effective_pid).first()
        if target_prod:
            sell_p = float(target_prod.sell_price or 0.0)
            buy_p = float(target_prod.buy_price or 0.0)
            if effective_pt == PromotionTypeEnum.DIRECT_DISCOUNT and buy_p > 0:
                disc_val = (eval_pct / 100.0 * sell_p) if eval_pct > 0 else eval_amt
                if (sell_p - disc_val) < buy_p:
                    detail_msg = (
                        f"Diskon promosi membuat harga jual (Rp {sell_p - disc_val:,.0f}) di bawah modal HPP (Rp {buy_p:,.0f})! Margin tidak boleh minus saat proteksi harga modal aktif."
                        if show_cost else "Diskon promosi membuat harga jual berada di bawah batas modal produk saat proteksi harga modal aktif."
                    )
                    raise HTTPException(status_code=400, detail=detail_msg)
            elif effective_pt == PromotionTypeEnum.BUY_X_GET_Y and effective_rid:
                reward_prod = db.query(Product).filter(Product.id == effective_rid).first()
                if reward_prod:
                    min_q = float(data.get("min_purchase_qty", pr.min_purchase_qty or 1.0))
                    rew_q = float(data.get("reward_qty", pr.reward_qty or 1.0))
                    rew_buy_p = float(reward_prod.buy_price or 0.0)
                    if buy_p > 0 or rew_buy_p > 0:
                        bundle_revenue = min_q * sell_p
                        bundle_cost = (min_q * buy_p) + (rew_q * rew_buy_p)
                        if bundle_revenue < bundle_cost:
                            detail_msg = (
                                f"Paket Beli {min_q:g} Gratis {rew_q:g} menghasilkan margin minus! Pendapatan paket (Rp {bundle_revenue:,.0f}) lebih kecil dari total modal HPP (Rp {bundle_cost:,.0f})."
                                if show_cost else f"Paket Beli {min_q:g} Gratis {rew_q:g} menghasilkan harga jual di bawah batas modal produk."
                            )
                            raise HTTPException(status_code=400, detail=detail_msg)
    if "reward_qty" in data and data["reward_qty"] is not None:
        pr.reward_qty = float(data["reward_qty"])
    if "discount_percent" in data and data["discount_percent"] is not None:
        pr.discount_percent = float(data["discount_percent"])
    if "discount_amount" in data and data["discount_amount"] is not None:
        pr.discount_amount = float(data["discount_amount"])
    if "min_purchase_qty" in data and data["min_purchase_qty"] is not None:
        pr.min_purchase_qty = float(data["min_purchase_qty"])
    if "min_purchase_amount" in data and data["min_purchase_amount"] is not None:
        pr.min_purchase_amount = float(data["min_purchase_amount"])
    if "is_stackable" in data and data["is_stackable"] is not None:
        pr.is_stackable = bool(data["is_stackable"])
    if "floor_price_protection" in data and data["floor_price_protection"] is not None:
        pr.floor_price_protection = bool(data["floor_price_protection"])
    if "target_tier" in data and data["target_tier"] is not None:
        pr.target_tier = str(data["target_tier"])
    if "auto_price_tag" in data and data["auto_price_tag"] is not None:
        pr.auto_price_tag = bool(data["auto_price_tag"])

    if "start_date" in data:
        pr.start_date = data["start_date"]

    if "end_date" in data:
        pr.end_date = data["end_date"]

    if "is_active" in data and data["is_active"] is not None:
        pr.is_active = bool(data["is_active"])

    pr.updated_at = get_now_wib_naive()
    db.commit()
    db.refresh(pr)
    invalidate_promo_cache()
    return {"message": f"Data promosi '{pr.name}' berhasil diperbarui", "id": pr.id}

@router.delete("/promotions/{promo_id}")
def delete_promotion(
    promo_id: int,
    current_user: User = Depends(require_permission("master_promos")),
    db: Session = Depends(get_db)
):
    pr = db.query(Promotion).filter(Promotion.id == promo_id).first()
    if not pr:
        raise HTTPException(status_code=404, detail="Promosi tidak ditemukan")
    pr.is_active = False
    pr.updated_at = get_now_wib_naive()
    db.commit()
    invalidate_promo_cache()
    return {"message": f"Promosi '{pr.name}' dinonaktifkan"}


@router.get("/next-code")
def get_next_product_code(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    Menghasilkan Kode Produk unik 8 digit berikutnya secara urut / auto-increment.
    Digunakan oleh modal Tambah Produk desktop untuk menampilkan nomor urut awal.
    """
    code_val = Product.generate_next_code(db)
    return {"next_code": code_val}


# =============================================================================
# 3b. LIGHTWEIGHT PRODUCT SEARCH (for combobox autocomplete)
# =============================================================================
@router.get("/search")
def search_products_light(
    q: str = Query("", min_length=0, description="Search by name, barcode, kode produk, atau SKU"),
    limit: int = Query(50, ge=1, le=200),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    Endpoint ringan untuk autocomplete combobox / scan barcode.
    Pencarian via nama, barcode, kode produk (code), atau SKU.
    Mengembalikan id, name, barcode, code, sku, unit, sell_price — tanpa join/forecasting.
    """
    if not q or len(q.strip()) < 1:
        rows = db.query(Product).filter(Product.is_active == True).order_by(Product.name.asc()).limit(limit).all()
    else:
        pattern = f"%{q.strip()}%"
        rows = db.query(Product).filter(
            Product.is_active == True,
            or_(
                Product.name.ilike(pattern),
                Product.barcode.ilike(pattern),
                Product.code.ilike(pattern),
                Product.sku.ilike(pattern)
            )
        ).order_by(Product.name.asc()).limit(limit).all()
    return [{
        "id": p.id,
        "name": p.name,
        "barcode": p.barcode,
        "code": p.code,
        "sku": p.sku,
        "unit": p.unit or "PCS",
        "sell_price": float(p.sell_price or 0),
        # ⚡ PPN-001 (FASE 3): penanda kena PPN untuk kalkulasi total di kasir
        "is_taxable": bool(p.is_taxable),
    } for p in rows]


def _can_view_product_cost(user: Optional[User]) -> bool:
    """Memeriksa apakah pengguna memiliki hak akses melihat harga pokok (buy_price) dan margin produk."""
    from app.auth import can_view_cost
    return can_view_cost(user)


def _validate_barcode_ascii(barcode_str: Optional[str]) -> Optional[str]:
    """Validasi agar barcode hanya memuat karakter ASCII standar 32-126 (didukung scanner & Code 128)."""
    if not barcode_str:
        return barcode_str
    clean_bc = str(barcode_str).strip()
    if not clean_bc:
        return None
    for ch in clean_bc:
        if not (32 <= ord(ch) <= 126):
            raise HTTPException(
                status_code=400,
                detail=f"Karakter '{ch}' (ASCII {ord(ch)}) pada barcode tidak didukung oleh standar Code128 (hanya mendukung karakter ASCII 32-126)!"
            )
    return clean_bc


# =============================================================================
# 4. PRODUCTS CRUD & PARAMETERIZED ROUTES
# =============================================================================
@router.get("")
def list_products(
    q: Optional[str] = None,
    category_id: Optional[int] = None,
    rack_id: Optional[int] = None,
    supplier_id: Optional[int] = None,
    unit_id: Optional[int] = None,
    store_id: Optional[int] = None,
    limit: Optional[int] = Query(None, ge=1, le=500, description="Jumlah data per halaman (maks 500)"),
    offset: Optional[int] = None,
    page: Optional[int] = Query(None, ge=1, description="Nomor halaman untuk server-side pagination"),
    include_forecasting: bool = Query(True),
    stock_status: Optional[str] = Query(None, description="Filter status stok: empty | low | safe"),
    include_stock_summary: bool = Query(False, description="Sertakan agregat KPI stok SQL untuk laporan posisi stok"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    from sqlalchemy import case
    from sqlalchemy.orm import aliased
    import math
    from datetime import datetime, timedelta

    store_id = resolve_scoped_store_id(
        current_user,
        store_id,
        "Akses ditolak: Anda hanya dapat melihat stok produk cabang Anda sendiri.",
    )

    # Aliased Rack for Product Master Rack vs Stock Rack
    ProdRack = aliased(RackShelf)

    # APP-004: Conditional moving average (14/30d) net sales history subqueries (Smart ROP)
    from app.services.procurement_rop_service import build_net_sales_subqueries, compute_product_rop_metrics

    rop_window = 30
    if store_id:
        st_win = db.query(WarehouseStore.rop_window_days).filter(WarehouseStore.id == store_id).scalar()
        if st_win in (14, 30):
            rop_window = int(st_win)

    if include_forecasting:
        sales_sub, ret_sub = build_net_sales_subqueries(db, store_id=store_id, window_days=rop_window)
        sold_expr = func.coalesce(sales_sub.c.sold_qty, 0).label("total_sold_30d")
        ret_expr = func.coalesce(ret_sub.c.ret_qty, 0).label("total_ret_30d")
    else:
        sales_sub = None
        ret_sub = None
        sold_expr = func.coalesce(0, 0).label("total_sold_30d")
        ret_expr = func.coalesce(0, 0).label("total_ret_30d")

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
        Product.rack_id,
        ProdRack.code.label("rack_code"),
        ProdRack.name.label("rack_name"),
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
        Product.order_fraction,
        Product.min_order_qty,
        Product.lead_time_days,
        Product.safety_stock_days,
        Product.target_coverage_days,
        Product.is_taxable,
        Product.tier_silver_min_qty,
        Product.tier_silver_price,
        Product.tier_gold_min_qty,
        Product.tier_gold_price,
        Product.tier_platinum_min_qty,
        Product.tier_platinum_price,
        Supplier.lead_time_days.label("supplier_lead_time_days"),
        sold_expr,
        ret_expr,
        Product.is_active,
        disp_expr,
        wh_expr,
        disp_rack_expr
    ).outerjoin(Category, Category.id == Product.category_id)\
     .outerjoin(Unit, Unit.id == Product.unit_id)\
     .outerjoin(ProdRack, ProdRack.id == Product.rack_id)\
     .outerjoin(Supplier, Supplier.id == Product.supplier_id)

    if sales_sub is not None:
        query = query.outerjoin(sales_sub, sales_sub.c.product_id == Product.id)
    if ret_sub is not None:
        query = query.outerjoin(ret_sub, ret_sub.c.product_id == Product.id)

    query = query.outerjoin(ProductStock, join_cond)\
                 .outerjoin(RackShelf, RackShelf.id == ProductStock.rack_shelf_id)\
                 .filter(Product.is_active == True)

    filter_exprs = None
    if q:
        clean_q = q.strip()
        search_fmt = f"%{clean_q}%"
        # SQL-005: Fast B-Tree index range / exact lookup for codes & barcodes, partial search for name
        if clean_q.isdigit() and len(clean_q) in (8, 12, 13):
            filter_exprs = or_(
                Product.barcode == clean_q,
                Product.code == clean_q,
                Product.sku == clean_q,
                Product.name.ilike(search_fmt)
            )
        else:
            filter_exprs = or_(
                Product.code.like(f"{clean_q}%"),
                Product.barcode.like(f"{clean_q}%"),
                Product.sku.like(f"{clean_q}%"),
                Product.name.ilike(search_fmt)
            )
    if filter_exprs is not None:
        query = query.filter(filter_exprs)
    if category_id:
        query = query.filter(Product.category_id == category_id)
    if rack_id:
        query = query.filter(Product.rack_id == rack_id)
    if supplier_id:
        query = query.filter(Product.supplier_id == supplier_id)
    if unit_id:
        query = query.filter(Product.unit_id == unit_id)

    stock_status_norm = stock_status.strip().lower() if isinstance(stock_status, str) and stock_status.strip() else None
    want_stock_summary = include_stock_summary is True
    stock_agg_sub = None
    stock_status_filter = None
    if stock_status_norm in ("empty", "low", "safe") or want_stock_summary:
        stock_agg_q = db.query(
            ProductStock.product_id.label("product_id"),
            func.coalesce(func.sum(ProductStock.stock_qty), 0).label("total_stock"),
        )
        if store_id:
            stock_agg_q = stock_agg_q.filter(ProductStock.warehouse_store_id == store_id)
        stock_agg_sub = stock_agg_q.group_by(ProductStock.product_id).subquery()
        tot_stk_col = func.coalesce(stock_agg_sub.c.total_stock, 0)
        min_stk_col = func.coalesce(Product.min_warehouse_stock, 10)
        if stock_status_norm == "empty":
            stock_status_filter = (tot_stk_col <= 0)
        elif stock_status_norm == "low":
            stock_status_filter = and_(tot_stk_col > 0, tot_stk_col <= min_stk_col)
        elif stock_status_norm == "safe":
            stock_status_filter = (tot_stk_col > min_stk_col)

        if stock_status_filter is not None:
            query = query.outerjoin(stock_agg_sub, stock_agg_sub.c.product_id == Product.id).filter(stock_status_filter)

    can_view_cost = _can_view_product_cost(current_user)
    total_count = None
    stock_summary = None
    if page is not None:
        if want_stock_summary and stock_agg_sub is not None:
            tot_stk_col = func.coalesce(stock_agg_sub.c.total_stock, 0)
            min_stk_col = func.coalesce(Product.min_warehouse_stock, 10)
            asset_expr = case(
                (tot_stk_col > 0, tot_stk_col * func.coalesce(Product.buy_price, 0)),
                else_=0
            ) if can_view_cost else 0
            alert_expr = case((tot_stk_col <= min_stk_col, 1), else_=0)
            sum_q = db.query(
                func.count(Product.id).label("total_sku"),
                func.coalesce(func.sum(tot_stk_col), 0).label("total_qty"),
                func.coalesce(func.sum(asset_expr), 0).label("total_asset"),
                func.coalesce(func.sum(alert_expr), 0).label("low_stock_count"),
            ).outerjoin(stock_agg_sub, stock_agg_sub.c.product_id == Product.id).filter(Product.is_active == True)
            if filter_exprs is not None:
                sum_q = sum_q.filter(filter_exprs)
            if category_id:
                sum_q = sum_q.filter(Product.category_id == category_id)
            if rack_id:
                sum_q = sum_q.filter(Product.rack_id == rack_id)
            if supplier_id:
                sum_q = sum_q.filter(Product.supplier_id == supplier_id)
            if unit_id:
                sum_q = sum_q.filter(Product.unit_id == unit_id)
            if stock_status_filter is not None:
                sum_q = sum_q.filter(stock_status_filter)
            s_row = sum_q.first()
            total_count = int(getattr(s_row, "total_sku", 0) or 0)
            stock_summary = {
                "total_sku": total_count,
                "total_qty": float(getattr(s_row, "total_qty", 0) or 0),
                "total_asset": round(float(getattr(s_row, "total_asset", 0) or 0), 2) if can_view_cost else 0.0,
                "low_stock_count": int(getattr(s_row, "low_stock_count", 0) or 0),
            }
        else:
            count_query = db.query(func.count(func.distinct(Product.id))).filter(Product.is_active == True)
            if stock_status_filter is not None and stock_agg_sub is not None:
                count_query = count_query.outerjoin(stock_agg_sub, stock_agg_sub.c.product_id == Product.id).filter(stock_status_filter)
            if filter_exprs is not None:
                count_query = count_query.filter(filter_exprs)
            if category_id:
                count_query = count_query.filter(Product.category_id == category_id)
            if rack_id:
                count_query = count_query.filter(Product.rack_id == rack_id)
            if supplier_id:
                count_query = count_query.filter(Product.supplier_id == supplier_id)
            if unit_id:
                count_query = count_query.filter(Product.unit_id == unit_id)
            total_count = count_query.scalar() or 0

    group_cols = [
        Product.id,
        Product.category_id,
        Category.name,
        Product.unit_id,
        Unit.name,
        Product.rack_id,
        ProdRack.code,
        ProdRack.name,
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
        Product.order_fraction,
        Product.min_order_qty,
        Product.lead_time_days,
        Product.safety_stock_days,
        Product.target_coverage_days,
        Product.is_taxable,
        Product.tier_silver_min_qty,
        Product.tier_silver_price,
        Product.tier_gold_min_qty,
        Product.tier_gold_price,
        Product.tier_platinum_min_qty,
        Product.tier_platinum_price,
        Supplier.lead_time_days,
        Product.is_active
    ]
    if sales_sub is not None:
        group_cols.append(sales_sub.c.sold_qty)
    if ret_sub is not None:
        group_cols.append(ret_sub.c.ret_qty)

    query = query.group_by(*group_cols).order_by(Product.name.asc())

    if page is not None:
        eff_limit = limit or 50
        total_pages = max(1, (total_count + eff_limit - 1) // eff_limit)
        query = query.offset((page - 1) * eff_limit).limit(eff_limit)
    else:
        if offset:
            query = query.offset(offset)
        # ⚡ SAFETY CEILING: Terapkan batas default 500 jika limit kosong agar query unconstrained tidak membebani server
        query = query.limit(limit if limit is not None else 500)

    rows = query.all()
    results = []
    for r in rows:
        disp_qty = round(float(r.total_display_stock or 0.0), 3)
        wh_qty = round(float(r.total_warehouse_stock or 0.0), 3)
        total_stk = round(wh_qty + disp_qty, 3)
        sell_p = float(r.sell_price or 0.0)
        if can_view_cost:
            buy_p = float(r.buy_price or 0.0)
            margin_amt = round(sell_p - buy_p, 2)
            margin_pct = round(((sell_p - buy_p) / buy_p) * 100.0, 2) if buy_p > 0 else 0.0
        else:
            buy_p = 0.0
            margin_amt = 0.0
            margin_pct = 0.0
        min_wh = getattr(r, "min_warehouse_stock", 10) or 10
        max_wh = getattr(r, "max_warehouse_stock", 100) or 100
        max_disp = getattr(r, "max_display_stock", 50) or 50
        static_max = max_wh + max_disp
        p_code = r.code or r.sku or f"{r.id:08d}"
        frac = getattr(r, "order_fraction", 1) or 1
        moq = getattr(r, "min_order_qty", 1) or 1

        # Dynamic Demand Forecasting calculations (APP-004, unified Smart ROP helper)
        supp_lt = getattr(r, "supplier_lead_time_days", None)
        if include_forecasting:
            rop_m = compute_product_rop_metrics(
                total_stock=total_stk,
                sold_qty=float(getattr(r, "total_sold_30d", 0) or 0),
                returned_qty=float(getattr(r, "total_ret_30d", 0) or 0),
                window_days=rop_window,
                prod_lead_time_days=getattr(r, "lead_time_days", None),
                supplier_lead_time_days=supp_lt,
                safety_stock_days=getattr(r, "safety_stock_days", 3),
                target_coverage_days=getattr(r, "target_coverage_days", 14),
                min_warehouse_stock=min_wh,
                max_warehouse_stock=max_wh,
                max_display_stock=max_disp,
                order_fraction=frac,
                min_order_qty=moq,
            )
            ads = rop_m["avg_daily_sales"]
            effective_lead = rop_m["effective_lead_time_days"]
            safety_days = rop_m["safety_stock_days"]
            coverage_days = rop_m["target_coverage_days"]
            dyn_min = rop_m["dynamic_min_stock"]
            dyn_max = rop_m["dynamic_max_stock"]
            suggested = rop_m["suggested_order_qty"]
        else:
            ads = 0.0
            effective_lead = int(getattr(r, "lead_time_days", None) or supp_lt or 3)
            safety_days = getattr(r, "safety_stock_days", 3) or 3
            coverage_days = getattr(r, "target_coverage_days", 14) or 14
            dyn_min = min_wh
            dyn_max = static_max
            suggested = 0

        results.append(ProductOut(
            id=r.id,
            category_id=r.category_id,
            category_name=r.category_name or "-",
            unit_id=r.unit_id,
            unit_name=r.unit_name or r.unit,
            rack_id=r.rack_id,
            rack_code=r.rack_code,
            rack_name=r.rack_name,
            supplier_id=r.supplier_id,
            supplier_name=r.supplier_name or "-",
            code=p_code,
            sku=r.sku or p_code,
            barcode=r.barcode,
            name=r.name,
            description=r.description,
            buy_price=buy_p,
            sell_price=sell_p,
            is_taxable=bool(r.is_taxable),
            tier_silver_min_qty=getattr(r, "tier_silver_min_qty", 0) or 0,
            tier_silver_price=float(getattr(r, "tier_silver_price", 0.0) or 0.0),
            tier_gold_min_qty=getattr(r, "tier_gold_min_qty", 0) or 0,
            tier_gold_price=float(getattr(r, "tier_gold_price", 0.0) or 0.0),
            tier_platinum_min_qty=getattr(r, "tier_platinum_min_qty", 0) or 0,
            tier_platinum_price=float(getattr(r, "tier_platinum_price", 0.0) or 0.0),
            margin_amount=margin_amt,
            margin_percentage=margin_pct,
            unit=r.unit or "PCS",
            min_warehouse_stock=r.min_warehouse_stock if r.min_warehouse_stock is not None else 10,

            min_display_stock=r.min_display_stock if r.min_display_stock is not None else 5,
            max_warehouse_stock=max_wh if max_wh is not None else 100,
            max_display_stock=max_disp if max_disp is not None else 50,

            order_fraction=frac,
            min_order_qty=moq,
            lead_time_days=effective_lead,
            safety_stock_days=safety_days,
            target_coverage_days=coverage_days,
            avg_daily_sales=ads,
            dynamic_min_stock=dyn_min,
            dynamic_max_stock=dyn_max,
            suggested_order_qty=suggested,
            max_stock=static_max,
            total_warehouse_stock=wh_qty,
            total_display_stock=disp_qty,
            total_stock=total_stk,
            display_rack_id=r.display_rack_id,
            is_active=r.is_active
        ))

    if page is not None:
        payload = {
            "total_count": total_count,
            "page": page,
            "limit": eff_limit,
            "total_pages": total_pages,
            "items": results
        }
        if stock_summary is not None:
            payload["summary"] = stock_summary
        return payload
    return results

def _build_product_out(
    db: Session,
    product_id: int,
    store_id: Optional[int],
    current_user: Optional[User],
    *,
    skip_sales_history: bool = False,
    has_initial_stock: bool = True,
    can_view_cost: Optional[bool] = None,
    store_id_resolved: bool = False,
) -> ProductOut:
    from datetime import timedelta
    from app.services.procurement_rop_service import compute_product_rop_metrics, normalize_rop_window_days

    if not store_id_resolved:
        store_id = resolve_scoped_store_id(
            current_user,
            store_id,
            "Akses ditolak: Anda hanya dapat melihat detail stok produk cabang Anda sendiri.",
        )
    p = db.query(Product).options(
        joinedload(Product.category),
        joinedload(Product.unit_rel),
        joinedload(Product.rack),
        joinedload(Product.supplier),
    ).filter(Product.id == product_id).first()
    if not p:
        raise HTTPException(status_code=404, detail="Produk tidak ditemukan")

    if has_initial_stock:
        stock_query = db.query(ProductStock).options(joinedload(ProductStock.rack)).filter(ProductStock.product_id == p.id)
        if store_id:
            stock_query = stock_query.filter(ProductStock.warehouse_store_id == store_id)
        all_stocks = stock_query.all()
        wh_stock = sum(s.stock_qty for s in all_stocks if not s.rack_shelf_id or (s.rack and not s.rack.is_display_rack))
        display_stock = sum(s.stock_qty for s in all_stocks if s.rack and s.rack.is_display_rack)
        display_rack_id = next((s.rack_shelf_id for s in all_stocks if s.rack and s.rack.is_display_rack), None)
    else:
        wh_stock = 0
        display_stock = 0
        display_rack_id = None

    if can_view_cost is None:
        can_view_cost = _can_view_product_cost(current_user)
    sell_p = float(p.sell_price or 0.0)
    if can_view_cost:
        buy_p = float(p.buy_price or 0.0)
        margin_amt = round(sell_p - buy_p, 2)
        margin_pct = round(((sell_p - buy_p) / buy_p) * 100.0, 2) if buy_p > 0 else 0.0
    else:
        buy_p = 0.0
        margin_amt = 0.0
        margin_pct = 0.0
    min_wh = p.min_warehouse_stock or 10
    max_wh = p.max_warehouse_stock or 100
    max_disp = p.max_display_stock or 50
    static_max = max_wh + max_disp
    total_stk = wh_stock + display_stock

    if skip_sales_history:
        rop_window = 30
        sold_qty_val = 0.0
        returned_qty_val = 0.0
    else:
        from app.models import SalesReturn, SalesReturnDetail

        rop_window = 30
        if store_id:
            st_win = db.query(WarehouseStore.rop_window_days).filter(WarehouseStore.id == store_id).scalar()
            rop_window = normalize_rop_window_days(st_win)

        win_ago = now_wib().replace(tzinfo=None) - timedelta(days=rop_window)
        sales_q = db.query(func.coalesce(func.sum(TransactionDetail.qty), 0))\
            .join(Transaction, Transaction.id == TransactionDetail.transaction_id)\
            .filter(
                TransactionDetail.product_id == p.id,
                Transaction.status != "VOID",
                Transaction.created_at >= win_ago
            )
        ret_q = db.query(func.coalesce(func.sum(SalesReturnDetail.return_qty), 0))\
            .join(SalesReturn, SalesReturn.id == SalesReturnDetail.return_id)\
            .filter(
                SalesReturnDetail.product_id == p.id,
                SalesReturn.status != "CANCELLED",
                SalesReturn.created_at >= win_ago
            )
        if store_id:
            sales_q = sales_q.filter(Transaction.store_id == store_id)
            ret_q = ret_q.filter(SalesReturn.store_id == store_id)
        sold_qty_val = float(sales_q.scalar() or 0)
        returned_qty_val = float(ret_q.scalar() or 0)

    supp_lead = p.supplier.lead_time_days if p.supplier and hasattr(p.supplier, "lead_time_days") else 3
    rop_m = compute_product_rop_metrics(
        total_stock=total_stk,
        sold_qty=sold_qty_val,
        returned_qty=returned_qty_val,
        window_days=rop_window,
        prod_lead_time_days=getattr(p, "lead_time_days", None),
        supplier_lead_time_days=supp_lead,
        safety_stock_days=getattr(p, "safety_stock_days", 3),
        target_coverage_days=getattr(p, "target_coverage_days", 14),
        min_warehouse_stock=min_wh,
        max_warehouse_stock=max_wh,
        max_display_stock=max_disp,
        order_fraction=p.order_fraction or 1,
        min_order_qty=p.min_order_qty or 1,
    )
    ads = rop_m["avg_daily_sales"]
    effective_lead = rop_m["effective_lead_time_days"]
    safety_days = rop_m["safety_stock_days"]
    coverage_days = rop_m["target_coverage_days"]
    dyn_min = rop_m["dynamic_min_stock"]
    dyn_max = rop_m["dynamic_max_stock"]
    frac = rop_m["order_fraction"]
    moq = rop_m["min_order_qty"]
    suggested = rop_m["suggested_order_qty"]

    p_code = p.code or p.sku or f"{p.id:08d}"

    return ProductOut(
        id=p.id,
        category_id=p.category_id,
        category_name=p.category.name if p.category else "-",
        unit_id=p.unit_id,
        unit_name=p.unit_rel.name if p.unit_rel else p.unit,
        rack_id=p.rack_id,
        rack_code=p.rack.code if p.rack else None,
        rack_name=p.rack.name if p.rack else None,
        supplier_id=p.supplier_id,
        supplier_name=p.supplier.name if p.supplier else "-",
        code=p_code,
        sku=p.sku or p_code,
        barcode=p.barcode,
        name=p.name,
        description=p.description,
        buy_price=buy_p,
        sell_price=sell_p,
        is_taxable=bool(p.is_taxable),
        tier_silver_min_qty=getattr(p, "tier_silver_min_qty", 0) or 0,
        tier_silver_price=float(getattr(p, "tier_silver_price", 0.0) or 0.0),
        tier_gold_min_qty=getattr(p, "tier_gold_min_qty", 0) or 0,
        tier_gold_price=float(getattr(p, "tier_gold_price", 0.0) or 0.0),
        tier_platinum_min_qty=getattr(p, "tier_platinum_min_qty", 0) or 0,
        tier_platinum_price=float(getattr(p, "tier_platinum_price", 0.0) or 0.0),
        margin_amount=margin_amt,
        margin_percentage=margin_pct,
        unit=p.unit or "PCS",
        min_warehouse_stock=p.min_warehouse_stock if p.min_warehouse_stock is not None else 10,
        min_display_stock=p.min_display_stock if p.min_display_stock is not None else 5,
        max_warehouse_stock=max_wh if max_wh is not None else 100,
        max_display_stock=max_disp if max_disp is not None else 50,

        order_fraction=frac,
        min_order_qty=moq,
        lead_time_days=effective_lead,
        safety_stock_days=safety_days,
        target_coverage_days=coverage_days,
        avg_daily_sales=ads,
        dynamic_min_stock=dyn_min,
        dynamic_max_stock=dyn_max,
        suggested_order_qty=suggested,
        max_stock=static_max,
        total_warehouse_stock=wh_stock,
        total_display_stock=display_stock,
        total_stock=total_stk,
        display_rack_id=display_rack_id,
        is_active=p.is_active
    )


@router.get("/{product_id}", response_model=ProductOut)
def get_product(
    product_id: int,
    store_id: Optional[int] = None,
    db: Session = Depends(get_db),
    current_user: Optional[User] = Depends(get_current_user)
):
    return _build_product_out(db, product_id, store_id, current_user)

@router.post("", response_model=ProductOut)
@retry_on_db_deadlock(max_retries=3)
def create_product(
    payload: ProductCreate,
    current_user: User = Depends(require_permission("master_products")),
    db: Session = Depends(get_db)
):
    # ⚡ CONC: Serialisasi pembuatan produk per toko (row-lock) untuk mencegah deadlock FK/gap lock paralel
    if getattr(payload, 'store_id', None) is not None:
        enforce_store_access(
            current_user,
            payload.store_id,
            "Akses ditolak: Anda tidak berhak menginisialisasi stok produk untuk cabang lain.",
        )
        db.query(WarehouseStore).filter(WarehouseStore.id == payload.store_id).with_for_update().first()

    clean_barcode = _validate_barcode_ascii(payload.barcode)
    req_code = payload.code.strip() if (payload.code and payload.code.strip()) else None
    req_sku = payload.sku.strip() if (payload.sku and payload.sku.strip()) else req_code

    # Single query uniqueness check for barcode + code + sku (preserving exact error precedence)
    uniq_filters = [Product.barcode == clean_barcode]
    if req_code:
        uniq_filters.append(Product.code == req_code)
    if req_sku:
        uniq_filters.append(Product.sku == req_sku)
    conflicts = db.query(Product.barcode, Product.code, Product.sku, Product.name).filter(or_(*uniq_filters)).all()

    for c_bc, _c_code, _c_sku, c_name in conflicts:
        if c_bc == clean_barcode:
            raise HTTPException(status_code=400, detail=f"Barcode '{clean_barcode}' sudah digunakan untuk produk '{c_name}'!")
    if req_code:
        if any(c_code == req_code for _c_bc, c_code, _c_sku, _c_name in conflicts):
            raise HTTPException(status_code=400, detail=f"Kode Produk '{req_code}' sudah digunakan!")
        code_val = req_code
    else:
        code_val = Product.generate_next_code(db)

    sku_val = req_sku or code_val
    if any(c_sku == sku_val for _c_bc, _c_code, c_sku, _c_name in conflicts):
        sku_val = code_val
    elif not req_sku and db.query(Product.id).filter(Product.sku == sku_val).first():
        sku_val = code_val

    # Resolve Unit Relation
    unit_id = payload.unit_id
    unit_code = payload.unit.strip().upper() if payload.unit else "PCS"
    if unit_id:
        u = db.query(Unit).filter(Unit.id == unit_id).first()
        if not u:
            raise HTTPException(status_code=400, detail="Satuan tidak ditemukan!")
        if not u.is_active:
            raise HTTPException(status_code=400, detail=f"Satuan '{u.name}' ({u.code}) sudah tidak aktif!")
        unit_code = u.code
    elif unit_code:
        u = db.query(Unit).filter(or_(Unit.code == unit_code, Unit.name == unit_code)).first()
        if u:
            if not u.is_active:
                raise HTTPException(status_code=400, detail=f"Satuan '{u.name}' ({u.code}) sudah tidak aktif!")
            unit_id = u.id
            unit_code = u.code

    rack_val = payload.rack_id or payload.initial_display_rack_id
    if rack_val and rack_val <= 0:
        rack_val = None

    # ⚡ PPN-001: Status kena PPN — diambil eksplisit dari form, atau mewarisi
    # default_is_taxable kategorinya bila form tidak mengirim nilai.
    if payload.is_taxable is not None:
        is_taxable_val = bool(payload.is_taxable)
    elif payload.category_id:
        _cat = db.query(Category).filter(Category.id == payload.category_id).first()
        is_taxable_val = bool(_cat.default_is_taxable) if _cat else True
    else:
        is_taxable_val = True

    # Permission check for setting retail or wholesale tier prices
    has_price_inputs = any(
        (v or 0) > 0 for v in (
            payload.sell_price, payload.buy_price,
            payload.tier_silver_price, payload.tier_gold_price, payload.tier_platinum_price,
            payload.tier_silver_min_qty, payload.tier_gold_min_qty, payload.tier_platinum_min_qty,
        )
    )
    if has_price_inputs and not has_permission(current_user, "master_products_price"):
        raise HTTPException(
            status_code=403,
            detail="Akun Anda tidak memiliki izin untuk menentukan harga jual / HPP produk baru (dibutuhkan izin 'master_products_price')."
        )

    # Negative margin validation
    if payload.sell_price < payload.buy_price and payload.sell_price > 0:
        if not payload.allow_negative_margin:
            raise HTTPException(
                status_code=400,
                detail=f"Harga jual ({payload.sell_price}) lebih rendah dari HPP ({payload.buy_price}). Margin minus memerlukan konfirmasi eksplisit (allow_negative_margin=True)."
            )

    new_prod = Product(
        category_id=payload.category_id,
        unit_id=unit_id,
        rack_id=rack_val,
        supplier_id=payload.supplier_id if payload.supplier_id and payload.supplier_id > 0 else None,
        code=code_val,
        sku=sku_val,
        barcode=clean_barcode,
        name=payload.name,
        description=payload.description,
        buy_price=payload.buy_price,
        sell_price=payload.sell_price,
        is_taxable=is_taxable_val,
        tier_silver_min_qty=payload.tier_silver_min_qty or 0,
        tier_silver_price=payload.tier_silver_price or 0.0,
        tier_gold_min_qty=payload.tier_gold_min_qty or 0,
        tier_gold_price=payload.tier_gold_price or 0.0,
        tier_platinum_min_qty=payload.tier_platinum_min_qty or 0,
        tier_platinum_price=payload.tier_platinum_price or 0.0,
        unit=unit_code,
        min_warehouse_stock=payload.min_warehouse_stock,
        min_display_stock=payload.min_display_stock,
        max_warehouse_stock=payload.max_warehouse_stock,
        max_display_stock=payload.max_display_stock,
        order_fraction=max(1, payload.order_fraction or 1),
        min_order_qty=max(1, payload.min_order_qty or 1),
        lead_time_days=(max(1, payload.lead_time_days) if payload.lead_time_days is not None else None),
        safety_stock_days=max(1, payload.safety_stock_days or 3),
        target_coverage_days=max(1, payload.target_coverage_days or 14),
        is_active=True
    )
    db.add(new_prod)
    db.flush()

    # Initial stock distribution within same atomic transaction
    store_id = payload.store_id
    tot_init_qty = 0
    if store_id:
        disp_rack_target = payload.initial_display_rack_id or rack_val
        init_cost = float(new_prod.buy_price or 0.0)
        wh_init = payload.initial_warehouse_stock or 0
        disp_init = (payload.initial_display_stock or 0) if disp_rack_target else 0
        tot_init_qty = wh_init + disp_init
        if tot_init_qty > 0 and init_cost >= 0:
            receive_cost(db, store_id, new_prod.id, tot_init_qty, init_cost)

        if wh_init > 0:
            wh_stock = ProductStock(
                product_id=new_prod.id,
                warehouse_store_id=store_id,
                rack_shelf_id=None,
                stock_qty=wh_init
            )
            db.add(wh_stock)
            # Log movement
            db.add(StockMovement(
                movement_no=f"MOV-INIT-{new_prod.id}-WH-{int(get_now_wib_naive().timestamp())}",
                product_id=new_prod.id,
                to_store_id=store_id,
                qty=wh_init,
                unit_cost=init_cost,
                movement_type=MovementTypeEnum.INITIAL_BALANCE,
                reference_no="INIT-WH",
                notes="Saldo Stok Awal Gudang",
                created_by=current_user.id
            ))

        # Display stock
        if disp_init > 0 and disp_rack_target:
            disp_stock = ProductStock(
                product_id=new_prod.id,
                warehouse_store_id=store_id,
                rack_shelf_id=disp_rack_target,
                stock_qty=payload.initial_display_stock
            )
            db.add(disp_stock)
            # Log movement
            db.add(StockMovement(
                movement_no=f"MOV-INIT-{new_prod.id}-DISP-{int(get_now_wib_naive().timestamp())}",
                product_id=new_prod.id,
                to_store_id=store_id,
                to_rack_id=disp_rack_target,
                qty=payload.initial_display_stock,
                unit_cost=init_cost,
                movement_type=MovementTypeEnum.DISPLAY_LOAD,
                reference_no="INIT-DISP",
                notes="Saldo Stok Awal Rak Display",
                created_by=current_user.id
            ))

    # Capture IDs & auth flags BEFORE db.commit() to avoid post-commit expiration reloads
    new_prod_id = new_prod.id
    can_view_cost = _can_view_product_cost(current_user)
    resolved_store_id = resolve_scoped_store_id(
        current_user,
        store_id,
        "Akses ditolak: Anda hanya dapat melihat detail stok produk cabang Anda sendiri.",
    )
    has_initial_stock = bool(store_id and tot_init_qty > 0)

    try:
        db.commit()
    except IntegrityError as ie:
        db.rollback()
        err_str = str(ie.orig).lower() if hasattr(ie, "orig") else str(ie).lower()
        if "barcode" in err_str:
            raise HTTPException(status_code=400, detail=f"Barcode '{clean_barcode}' sudah digunakan untuk produk lain!")
        elif "code" in err_str:
            raise HTTPException(status_code=400, detail=f"Kode Produk '{code_val}' sudah digunakan!")
        elif "sku" in err_str:
            raise HTTPException(status_code=400, detail=f"SKU '{sku_val}' sudah digunakan!")
        else:
            raise HTTPException(status_code=400, detail="Data produk berbenturan dengan produk lain yang sudah ada.")
    except Exception:
        db.rollback()
        raise

    return _build_product_out(
        db,
        new_prod_id,
        resolved_store_id,
        current_user,
        skip_sales_history=True,
        has_initial_stock=has_initial_stock,
        can_view_cost=can_view_cost,
        store_id_resolved=True,
    )

@router.put("/{product_id}", response_model=ProductOut)
def update_product(
    product_id: int,
    payload: ProductUpdate,
    current_user: User = Depends(require_permission("master_products")),
    db: Session = Depends(get_db)
):
    prod = db.query(Product).filter(Product.id == product_id).first()
    if not prod:
        raise HTTPException(status_code=404, detail="Produk tidak ditemukan")

    old_sell_price = prod.sell_price
    old_buy_price = prod.buy_price

    tier_price_changing = any(
        getattr(payload, fld) is not None and (
            quantize_money(to_decimal(getattr(payload, fld) or 0)) != quantize_money(to_decimal(getattr(prod, fld) or 0))
            if "price" in fld else float(getattr(payload, fld) or 0) != float(getattr(prod, fld) or 0)
        )
        for fld in (
            "tier_silver_min_qty", "tier_silver_price",
            "tier_gold_min_qty", "tier_gold_price",
            "tier_platinum_min_qty", "tier_platinum_price",
        )
    )
    sell_changed = (
        payload.sell_price is not None
        and quantize_money(to_decimal(payload.sell_price)) != quantize_money(to_decimal(old_sell_price or 0))
    )
    buy_changed = (
        payload.buy_price is not None
        and quantize_money(to_decimal(payload.buy_price)) != quantize_money(to_decimal(old_buy_price or 0))
    )
    price_changing = sell_changed or buy_changed or tier_price_changing
    if price_changing and not has_permission(current_user, "master_products_price"):
        raise HTTPException(
            status_code=403,
            detail="Akun Anda tidak memiliki izin untuk mengubah harga jual / HPP produk (dibutuhkan izin 'master_products_price')."
        )

    eff_sell = payload.sell_price if payload.sell_price is not None else prod.sell_price
    eff_buy = payload.buy_price if payload.buy_price is not None else prod.buy_price
    if (eff_sell or 0.0) < (eff_buy or 0.0) and (eff_sell or 0.0) > 0:
        if not payload.allow_negative_margin:
            raise HTTPException(
                status_code=400,
                detail=f"Harga jual ({eff_sell}) lebih rendah dari HPP ({eff_buy}). Margin minus memerlukan konfirmasi eksplisit (allow_negative_margin=True)."
            )

    if payload.category_id is not None:
        prod.category_id = payload.category_id
    if payload.rack_id is not None:
        prod.rack_id = payload.rack_id if payload.rack_id > 0 else None
    if payload.supplier_id is not None:
        prod.supplier_id = payload.supplier_id if payload.supplier_id > 0 else None

    # Resolve Unit Relation on Update
    if payload.unit_id is not None:
        u = db.query(Unit).filter(Unit.id == payload.unit_id).first()
        if not u:
            raise HTTPException(status_code=400, detail="Satuan tidak ditemukan!")
        if not u.is_active:
            raise HTTPException(status_code=400, detail=f"Satuan '{u.name}' ({u.code}) sudah tidak aktif!")
        prod.unit_id = u.id
        prod.unit = u.code
    elif payload.unit is not None:
        u_code = payload.unit.strip().upper()
        u = db.query(Unit).filter(or_(Unit.code == u_code, Unit.name == u_code)).first()
        if u:
            if not u.is_active:
                raise HTTPException(status_code=400, detail=f"Satuan '{u.name}' ({u.code}) sudah tidak aktif!")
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
    elif payload.code is not None and payload.code.strip():
        prod.sku = payload.code.strip()
    if payload.barcode is not None:
        clean_bc = _validate_barcode_ascii(payload.barcode)
        dup = db.query(Product).filter(Product.barcode == clean_bc, Product.id != product_id).first()
        if dup:
            raise HTTPException(status_code=400, detail="Barcode sudah digunakan produk lain!")
        prod.barcode = clean_bc
    if payload.name is not None:
        prod.name = payload.name
    if payload.description is not None:
        prod.description = payload.description
    if payload.buy_price is not None:
        prod.buy_price = payload.buy_price
    if payload.sell_price is not None:
        new_price = payload.sell_price
        if sell_changed:
            queue_item = PriceTagQueue(
                store_id=getattr(current_user, "warehouse_store_id", None),
                product_id=prod.id,
                old_price=old_sell_price,
                new_price=new_price,
                status=PriceTagStatusEnum.PENDING,
                created_by=getattr(current_user, "id", None)
            )
            db.add(queue_item)
        prod.sell_price = new_price

    # ⚡ Audit Trail: Catat riwayat perubahan harga (buy_price & sell_price)
    if sell_changed or buy_changed:
        from app.models import ProductPriceHistory
        db.add(ProductPriceHistory(
            product_id=prod.id,
            old_buy_price=old_buy_price or 0.0,
            new_buy_price=prod.buy_price or 0.0,
            old_sell_price=old_sell_price or 0.0,
            new_sell_price=prod.sell_price or 0.0,
            reason=payload.negative_margin_reason or "Perubahan harga via master produk",
            user_id=current_user.id if current_user else None,
            created_at=get_now_wib_naive()
        ))
    if payload.is_taxable is not None:
        prod.is_taxable = bool(payload.is_taxable)
    if payload.tier_silver_min_qty is not None:
        prod.tier_silver_min_qty = payload.tier_silver_min_qty
    if payload.tier_silver_price is not None:
        prod.tier_silver_price = payload.tier_silver_price
    if payload.tier_gold_min_qty is not None:
        prod.tier_gold_min_qty = payload.tier_gold_min_qty
    if payload.tier_gold_price is not None:
        prod.tier_gold_price = payload.tier_gold_price
    if payload.tier_platinum_min_qty is not None:
        prod.tier_platinum_min_qty = payload.tier_platinum_min_qty
    if payload.tier_platinum_price is not None:
        prod.tier_platinum_price = payload.tier_platinum_price
    if payload.min_warehouse_stock is not None:
        prod.min_warehouse_stock = payload.min_warehouse_stock
    if payload.min_display_stock is not None:
        prod.min_display_stock = payload.min_display_stock
    if payload.max_warehouse_stock is not None:
        prod.max_warehouse_stock = payload.max_warehouse_stock
    if payload.max_display_stock is not None:
        prod.max_display_stock = payload.max_display_stock
    if payload.order_fraction is not None:
        prod.order_fraction = max(1, payload.order_fraction)
    if payload.min_order_qty is not None:
        prod.min_order_qty = max(1, payload.min_order_qty)
    u_fields_set = getattr(payload, "model_fields_set", getattr(payload, "__fields_set__", set()))
    if "lead_time_days" in u_fields_set:
        prod.lead_time_days = max(1, payload.lead_time_days) if payload.lead_time_days is not None else None
    elif payload.lead_time_days is not None:
        prod.lead_time_days = max(1, payload.lead_time_days)
    if payload.safety_stock_days is not None:
        prod.safety_stock_days = max(1, payload.safety_stock_days)
    if payload.target_coverage_days is not None:
        prod.target_coverage_days = max(1, payload.target_coverage_days)
    if payload.is_active is not None:
        prod.is_active = payload.is_active

    try:
        db.commit()
        db.refresh(prod)
    except IntegrityError as ie:
        db.rollback()
        err_str = str(ie.orig).lower() if hasattr(ie, "orig") else str(ie).lower()
        if "barcode" in err_str:
            raise HTTPException(status_code=400, detail="Barcode sudah digunakan produk lain!")
        elif "code" in err_str:
            raise HTTPException(status_code=400, detail="Kode produk sudah digunakan produk lain!")
        elif "sku" in err_str:
            raise HTTPException(status_code=400, detail="SKU sudah digunakan produk lain!")
        else:
            raise HTTPException(status_code=400, detail="Data produk berbenturan dengan produk lain yang sudah ada.")
    except Exception:
        db.rollback()
        raise

    return get_product(prod.id, None, db, current_user)

@router.delete("/{product_id}")
def delete_product(
    product_id: int,
    force: bool = Query(False, description="Paksa nonaktifkan meski masih ada sisa stok"),
    reason: Optional[str] = Query(None, description="Alasan penonaktifan paksa produk berstok"),
    current_user: User = Depends(require_permission("master_products")),
    db: Session = Depends(get_db)
):
    prod = db.query(Product).filter(Product.id == product_id).first()
    if not prod:
        raise HTTPException(status_code=404, detail="Produk tidak ditemukan")

    total_stk = db.query(func.coalesce(func.sum(ProductStock.stock_qty), 0)).filter(
        ProductStock.product_id == product_id
    ).scalar() or 0

    if total_stk > 0:
        if not force:
            raise HTTPException(
                status_code=400,
                detail=f"Produk '{prod.name}' masih memiliki sisa stok ({total_stk} unit). Harap kosongkan stok terlebih dahulu atau gunakan konfirmasi paksa (force=true)."
            )

        # 🛡️ Guard Supervisor / Admin untuk penonaktifan paksa produk berstok
        user_role = (current_user.role.name if current_user.role else "").lower()
        if user_role not in ("admin", "supervisor"):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Penonaktifan paksa produk '{prod.name}' yang masih berstok ({total_stk} unit) ditolak! Tindakan ini membutuhkan wewenang Supervisor atau Admin."
            )

        logger.warning(
            f"[AUDIT] FORCE DEACTIVATE: Produk '{prod.name}' (ID #{prod.id}, Barcode: {prod.barcode}) dengan sisa stok {total_stk} unit "
            f"dinonaktifkan paksa oleh '{current_user.username}' ({user_role}). Alasan: {reason or 'Tanpa keterangan'}."
        )

    prod.is_active = False
    db.commit()

    msg = f"Produk '{prod.name}' berhasil dinonaktifkan."
    if total_stk > 0:
        msg += f" Catatan: Masih terdapat sisa stok {total_stk} unit yang tersimpan di sistem."

    return {
        "message": msg,
        "remaining_stock": float(total_stk)
    }

# =============================================================================
# 3.8. BULK SET TAXABLE (PPN MASSAL PRODUK & KATEGORI)
# =============================================================================
@router.post("/bulk-set-taxable")
def bulk_set_product_taxable(
    payload: ProductTaxableBulkUpdate,
    current_user: User = Depends(require_permission(["master_products", "master_categories"])),
    db: Session = Depends(get_db)
):
    """
    ⚡ PPN-001 (FASE 1): Penandaan massal status kena PPN.

    Alat utama alur "default kena PPN, rapikan menyusul": tandai kategori sekali
    (mis. seluruh Sembako → tidak kena PPN) alih-alih mencetang ribuan produk
    satu per satu.
    """
    if payload.product_ids and payload.category_id:
        raise HTTPException(
            status_code=400,
            detail="Pilih salah satu: category_id atau product_ids (jangan kirimkan keduanya sekaligus)!"
        )

    if not payload.product_ids and not payload.category_id:
        raise HTTPException(
            status_code=400,
            detail="Tentukan category_id atau product_ids untuk melakukan penandaan massal!"
        )

    if payload.apply_to_category_default and not payload.category_id:
        raise HTTPException(
            status_code=400,
            detail="apply_to_category_default hanya berlaku jika category_id disertakan!"
        )

    target_bool = bool(payload.is_taxable)
    uid = getattr(current_user, "id", None)

    if payload.category_id:
        cat = db.query(Category).filter(Category.id == payload.category_id).first()
        if not cat:
            raise HTTPException(status_code=404, detail="Kategori tidak ditemukan")

        # Set-based SQL UPDATE cepat untuk produk yang status pajaknya memang berbeda
        query = db.query(Product).filter(
            Product.category_id == payload.category_id,
            Product.is_taxable != target_bool
        )
        updated_count = query.update(
            {Product.is_taxable: target_bool},
            synchronize_session=False
        )

        if payload.apply_to_category_default:
            cat.default_is_taxable = target_bool

        db.add(CategoryAuditLog(
            category_id=payload.category_id,
            action="BULK_SET_TAXABLE",
            field_name="is_taxable",
            old_value=f"{updated_count} produk diubah",
            new_value=str(target_bool),
            user_id=uid
        ))
    else:
        # Set-based SQL UPDATE cepat untuk daftar product_ids tertentu
        query = db.query(Product).filter(
            Product.id.in_(payload.product_ids),
            Product.is_taxable != target_bool
        )
        updated_count = query.update(
            {Product.is_taxable: target_bool},
            synchronize_session=False
        )

        db.add(CategoryAuditLog(
            category_id=None,
            action="BULK_SET_TAXABLE_IDS",
            field_name="is_taxable",
            old_value=f"{updated_count} produk diubah",
            new_value=str(target_bool),
            user_id=uid
        ))

    db.commit()

    label = "KENA" if target_bool else "TIDAK KENA"
    logger.info(
        f"User '{getattr(current_user, 'username', 'system')}' bulk-set PPN: "
        f"{updated_count} produk disetel {label} (category_id={payload.category_id}, product_ids={payload.product_ids})."
    )
    return {
        "message": f"{updated_count} produk ditandai {label} PPN.",
        "updated_count": updated_count,
        "is_taxable": target_bool,
        "category_id": payload.category_id,
        "category_default_updated": bool(payload.apply_to_category_default and payload.category_id)
    }

# =============================================================================
# 4. BULK IMPORT EXCEL & CSV (UPSERT WITH AUTO-CATEGORY & STOCK INITIALIZATION)
# =============================================================================
@router.post("/bulk-import")
def bulk_import_products(
    payload: BulkImportProductsRequest,
    current_user: User = Depends(require_permission("master_products")),
    db: Session = Depends(get_db)
):
    store_id = resolve_scoped_store_id(
        current_user,
        payload.store_id,
        "Akses ditolak: Anda tidak berhak melakukan bulk import produk ke cabang lain.",
    ) or 1
    items = [item.model_dump(exclude_unset=True) for item in payload.items]
    
    if not items:
        raise HTTPException(status_code=400, detail="Data produk untuk diimport tidak boleh kosong!")

    created_count = 0
    updated_count = 0
    errors = []

    # Cache categories, units, racks, and suppliers to minimize DB queries
    cats = {c.name.strip().lower(): c for c in db.query(Category).all()}
    cats_by_id = {c.id: c for c in cats.values()}
    all_units = db.query(Unit).all()
    units_cache = {u.code.strip().upper(): u for u in all_units}
    for u in all_units:
        units_cache[u.name.strip().lower()] = u

    racks_cache = {}
    if store_id:
        for r in db.query(RackShelf).filter(RackShelf.warehouse_store_id == store_id).all():
            racks_cache[r.code.strip().lower()] = r
            racks_cache[r.name.strip().lower()] = r

    all_suppliers = db.query(Supplier).all()
    suppliers_cache = {s.name.strip().lower(): s for s in all_suppliers}
    for s in all_suppliers:
        if s.code:
            suppliers_cache[s.code.strip().lower()] = s

    # ⚡ Batch pre-fetch existing products by barcode and SKU to eliminate 2N queries in loop
    all_barcodes = {str(row.get("barcode") or "").strip() for row in items if row.get("barcode")}
    all_skus = {str(row.get("sku") or row.get("barcode") or "").strip() for row in items if (row.get("sku") or row.get("barcode"))}
    existing_prods_list = []
    if all_barcodes or all_skus:
        seen_pids = set()
        bc_list = list(all_barcodes)
        sku_list = list(all_skus)
        for i in range(0, len(bc_list), 500):
            for p in db.query(Product).filter(Product.barcode.in_(bc_list[i:i + 500])).all():
                if p.id not in seen_pids:
                    seen_pids.add(p.id)
                    existing_prods_list.append(p)
        for i in range(0, len(sku_list), 500):
            for p in db.query(Product).filter(Product.sku.in_(sku_list[i:i + 500])).all():
                if p.id not in seen_pids:
                    seen_pids.add(p.id)
                    existing_prods_list.append(p)
    barcode_map = {p.barcode: p for p in existing_prods_list if p.barcode}
    sku_map = {p.sku: p for p in existing_prods_list if p.sku}
    last_s = db.query(Supplier.id).order_by(Supplier.id.desc()).first()
    next_sup_num = (last_s[0] + 1) if last_s else 1
    existing_sup_codes = {r[0] for r in db.query(Supplier.code).all() if r[0]}

    def _first_num(*vals, default=0.0):
        for v in vals:
            if v is not None and str(v).strip() != "":
                return float(v)
        return float(default)

    for idx, row in enumerate(items):
        barcode = str(row.get("barcode") or "").strip()
        sku = str(row.get("sku") or "").strip()
        name = str(row.get("name") or "").strip()

        if not barcode or not name:
            errors.append(f"Baris {idx + 1}: Barcode dan Nama Produk wajib diisi!")
            continue

        try:
            barcode = _validate_barcode_ascii(barcode)
        except HTTPException as he:
            errors.append(f"Baris {idx + 1} ({name}): {he.detail}")
            continue

        if not sku:
            sku = barcode

        raw_code = row.get("code")
        code = str(raw_code).strip() if (raw_code is not None and str(raw_code).strip() != "") else None

        # 1. Pre-validasi format numerik (SEBELUM menyentuh DB / membuat master pendukung)
        try:
            buy_price = float(row.get("buy_price", 0) or 0)
            sell_price = float(row.get("sell_price", 0) or 0)
            min_disp = int(_first_num(row.get("min_display_stock"), row.get("min_stock"), default=5))
            max_disp = int(_first_num(row.get("max_display_stock"), float(row["max_stock"]) / 2 if row.get("max_stock") not in (None, "") else None, default=50))
            min_wh = int(_first_num(row.get("min_warehouse_stock"), row.get("min_stock"), default=10))
            max_wh = int(_first_num(row.get("max_warehouse_stock"), row.get("max_stock"), default=100))
            initial_stock = float(row.get("initial_stock", 0) or row.get("total_stock", 0) or 0)
            if any(math.isnan(v) or math.isinf(v) or v < 0 for v in (buy_price, sell_price, initial_stock, min_disp, max_disp, min_wh, max_wh)):
                errors.append(f"Baris {idx + 1} ({name}): Harga, stok awal, dan batas stok harus angka valid dan tidak boleh negatif!")
                continue

            order_fraction = max(1, int(float(row.get("order_fraction") or 1)))
            min_order_qty = max(1, int(float(row.get("min_order_qty") or 1)))
            raw_lt = row.get("lead_time_days")
            lead_time_days = max(1, int(float(raw_lt))) if raw_lt not in (None, "") else None
            safety_stock_days = max(1, int(float(row.get("safety_stock_days") or 3)))
            target_coverage_days = max(1, int(float(row.get("target_coverage_days") or 14)))
        except (ValueError, TypeError, OverflowError):
            errors.append(f"Baris {idx + 1} ({name}): Format harga atau nilai numerik tidak valid!")
            continue

        desc_val = row.get("description")
        description = str(desc_val).strip() if (desc_val is not None and str(desc_val).strip() != "") else None

        is_active = True
        if "is_active" in row:
            val_act = row["is_active"]
            if isinstance(val_act, bool):
                is_active = val_act
            elif isinstance(val_act, (int, float)):
                is_active = bool(int(val_act))
            elif isinstance(val_act, str):
                is_active = val_act.strip().lower() not in ("nonaktif", "false", "0", "tidak aktif", "inactive")

        # ⚡ PPN-001: status kena PPN
        row_taxable = None
        if "is_taxable" in row:
            raw_tax = row["is_taxable"]
            if isinstance(raw_tax, bool):
                row_taxable = raw_tax
            elif isinstance(raw_tax, (int, float)):
                row_taxable = bool(int(raw_tax))
            elif isinstance(raw_tax, str):
                row_taxable = raw_tax.strip().lower() in ("ya", "true", "1", "kena", "kena ppn", "taxable")

        # 2. Pre-validasi konflik barcode vs SKU (O(1) dictionary lookup)
        prod_by_barcode = barcode_map.get(barcode) if barcode else None
        prod_by_sku = sku_map.get(sku) if sku else None

        if prod_by_barcode and prod_by_sku and prod_by_barcode.id != prod_by_sku.id:
            errors.append(f"Baris {idx + 1} ({name}): Konflik! Barcode '{barcode}' milik produk '{prod_by_barcode.name}', tetapi SKU '{sku}' milik produk '{prod_by_sku.name}'.")
            continue

        existing_prod = prod_by_barcode or prod_by_sku
        has_price_perm = has_permission(current_user, "master_products_price")

        # 3. Pre-validasi izin harga & margin minus
        if existing_prod:
            if "buy_price" in row or "sell_price" in row:
                if not has_price_perm:
                    errors.append(f"Baris {idx + 1} ({name}): Ditolak! Akun Anda tidak memiliki izin 'master_products_price' untuk mengubah harga.")
                    continue

                eff_sell = sell_price if "sell_price" in row else (existing_prod.sell_price or 0.0)
                eff_buy = buy_price if "buy_price" in row else (existing_prod.buy_price or 0.0)
                if eff_sell < eff_buy and eff_sell > 0:
                    if not (row.get("allow_negative_margin") or payload.allow_negative_margin):
                        errors.append(f"Baris {idx + 1} ({name}): Ditolak! Margin minus (Harga Jual {eff_sell} < HPP {eff_buy}). Sertakan allow_negative_margin jika disetujui.")
                        continue
        else:
            if (buy_price > 0 or sell_price > 0) and not has_price_perm:
                errors.append(f"Baris {idx + 1} ({name}): Ditolak! Akun Anda tidak memiliki izin 'master_products_price' untuk menetapkan harga produk baru.")
                continue

            if sell_price < buy_price and sell_price > 0:
                if not (row.get("allow_negative_margin") or payload.allow_negative_margin):
                    errors.append(f"Baris {idx + 1} ({name}): Ditolak! Margin minus (Harga Jual {sell_price} < HPP {buy_price}). Sertakan allow_negative_margin jika disetujui.")
                    continue

        # ⚡ SAVEPOINT PER-ROW: Hanya dibuka setelah seluruh pre-validasi lulus
        pending_cache = []
        try:
            with db.begin_nested():
                cat_name = str(row.get("category_name") or "").strip()
                category_id = None
                if cat_name and cat_name != "-":
                    c_key = cat_name.lower()
                    if c_key in cats:
                        category_id = cats[c_key].id
                    else:
                        # Auto-create new category
                        new_cat = Category(name=cat_name, description=f"Kategori dibuat otomatis dari Import: {cat_name}")
                        db.add(new_cat)
                        db.flush()
                        pending_cache.append((cats, c_key, new_cat))
                        pending_cache.append((cats_by_id, new_cat.id, new_cat))
                        category_id = new_cat.id

                unit_str = str(row.get("unit") or "PCS").strip().upper() or "PCS"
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
                    pending_cache.append((units_cache, unit_str, new_unit))
                    pending_cache.append((units_cache, unit_str.lower(), new_unit))
                    unit_id = new_unit.id

                # Resolve Rack
                rack_str = str(row.get("rack_code") or row.get("rack_name") or row.get("rack") or "").strip()
                rack_id = None
                if rack_str and rack_str != "-" and store_id:
                    clean_rack_code = rack_str.split(" (")[0].strip().lower()
                    if clean_rack_code in racks_cache:
                        rack_id = racks_cache[clean_rack_code].id
                    elif rack_str.lower() in racks_cache:
                        rack_id = racks_cache[rack_str.lower()].id
                    else:
                        r_code = clean_rack_code[:30].upper()
                        new_rack = RackShelf(
                            warehouse_store_id=store_id,
                            code=r_code,
                            name=rack_str[:100],
                            is_display_rack=True,
                            description=f"Rak otomatis dari Import: {rack_str}"
                        )
                        db.add(new_rack)
                        db.flush()
                        pending_cache.append((racks_cache, r_code.lower(), new_rack))
                        pending_cache.append((racks_cache, rack_str.lower(), new_rack))
                        rack_id = new_rack.id

                # Resolve Supplier
                supp_str = str(row.get("supplier_name") or row.get("supplier") or "").strip()
                supplier_id = None
                if supp_str and supp_str != "-":
                    s_key = supp_str.lower()
                    if s_key in suppliers_cache:
                        supplier_id = suppliers_cache[s_key].id
                    else:
                        sup_code = f"SUP-{next_sup_num:04d}"
                        while sup_code in existing_sup_codes:
                            next_sup_num += 1
                            sup_code = f"SUP-{next_sup_num:04d}"
                        next_sup_num += 1
                        existing_sup_codes.add(sup_code)
                        new_supp = Supplier(
                            code=sup_code,
                            name=supp_str,
                            lead_time_days=lead_time_days or 3,
                            notes=f"Supplier otomatis dari Import: {supp_str}"
                        )
                        db.add(new_supp)
                        db.flush()
                        pending_cache.append((suppliers_cache, s_key, new_supp))
                        supplier_id = new_supp.id

                if existing_prod:
                    # Update existing product (Partial update: hanya field yang tercantum dalam baris)
                    if "name" in row and name:
                        existing_prod.name = name
                    if "sku" in row and sku:
                        existing_prod.sku = sku
                    if "barcode" in row and barcode:
                        existing_prod.barcode = barcode
                    if code:
                        existing_prod.code = code
                    if category_id:
                        existing_prod.category_id = category_id
                    if "unit" in row:
                        existing_prod.unit_id = unit_id
                        existing_prod.unit = unit_str
                    if ("rack_code" in row or "rack_name" in row or "rack" in row) and rack_id:
                        existing_prod.rack_id = rack_id
                    if ("supplier_name" in row or "supplier" in row) and supplier_id:
                        existing_prod.supplier_id = supplier_id

                    old_sell_price = existing_prod.sell_price
                    old_buy_price = existing_prod.buy_price

                    # Price updates
                    if "buy_price" in row:
                        existing_prod.buy_price = buy_price
                    if "sell_price" in row:
                        existing_prod.sell_price = sell_price

                    imp_sell_changed = (
                        "sell_price" in row
                        and quantize_money(to_decimal(existing_prod.sell_price or 0)) != quantize_money(to_decimal(old_sell_price or 0))
                    )
                    imp_buy_changed = (
                        "buy_price" in row
                        and quantize_money(to_decimal(existing_prod.buy_price or 0)) != quantize_money(to_decimal(old_buy_price or 0))
                    )

                    # Price tag queue
                    if imp_sell_changed:
                        queue_item = PriceTagQueue(
                            store_id=store_id,
                            product_id=existing_prod.id,
                            old_price=old_sell_price,
                            new_price=existing_prod.sell_price,
                            status=PriceTagStatusEnum.PENDING,
                            created_by=current_user.id
                        )
                        db.add(queue_item)

                    # Price history audit trail
                    if imp_sell_changed or imp_buy_changed:
                        from app.models import ProductPriceHistory
                        db.add(ProductPriceHistory(
                            product_id=existing_prod.id,
                            old_buy_price=old_buy_price or 0.0,
                            new_buy_price=existing_prod.buy_price or 0.0,
                            old_sell_price=old_sell_price or 0.0,
                            new_sell_price=existing_prod.sell_price or 0.0,
                            reason="Impor massal produk",
                            user_id=current_user.id,
                            created_at=get_now_wib_naive()
                        ))

                    if "min_warehouse_stock" in row or "min_stock" in row:
                        existing_prod.min_warehouse_stock = min_wh
                    if "min_display_stock" in row:
                        existing_prod.min_display_stock = min_disp
                    if "max_warehouse_stock" in row or "max_stock" in row:
                        existing_prod.max_warehouse_stock = max_wh
                    if "max_display_stock" in row:
                        existing_prod.max_display_stock = max_disp

                    if "order_fraction" in row:
                        existing_prod.order_fraction = order_fraction
                    if "min_order_qty" in row:
                        existing_prod.min_order_qty = min_order_qty
                    if "lead_time_days" in row:
                        existing_prod.lead_time_days = lead_time_days
                    if "safety_stock_days" in row:
                        existing_prod.safety_stock_days = safety_stock_days
                    if "target_coverage_days" in row:
                        existing_prod.target_coverage_days = target_coverage_days
                    if description is not None and "description" in row:
                        existing_prod.description = description
                    if "is_active" in row:
                        existing_prod.is_active = is_active
                    if row_taxable is not None:
                        existing_prod.is_taxable = row_taxable

                    db.flush()
                    updated_count += 1
                else:
                    # Create new product
                    if row_taxable is not None:
                        new_is_taxable = row_taxable
                    elif category_id:
                        _cat_obj = cats_by_id.get(category_id)
                        new_is_taxable = bool(_cat_obj.default_is_taxable) if _cat_obj else True
                    else:
                        new_is_taxable = True

                    new_prod = Product(
                        code=code,
                        sku=sku,
                        barcode=barcode,
                        name=name,
                        description=description,
                        category_id=category_id,
                        unit_id=unit_id,
                        rack_id=rack_id,
                        supplier_id=supplier_id,
                        unit=unit_str,
                        buy_price=buy_price,
                        sell_price=sell_price,
                        is_taxable=new_is_taxable,
                        min_warehouse_stock=min_wh,
                        min_display_stock=min_disp,
                        max_warehouse_stock=max_wh,
                        max_display_stock=max_disp,
                        order_fraction=order_fraction,
                        min_order_qty=min_order_qty,
                        lead_time_days=lead_time_days,
                        safety_stock_days=safety_stock_days,
                        target_coverage_days=target_coverage_days,
                        is_active=is_active
                    )
                    db.add(new_prod)
                    db.flush()

                    if initial_stock > 0 and store_id:
                        imp_cost = float(new_prod.buy_price or 0.0)
                        receive_cost(db, store_id, new_prod.id, initial_stock, imp_cost)
                        stock_rec = ProductStock(
                            product_id=new_prod.id,
                            warehouse_store_id=store_id,
                            rack_shelf_id=rack_id,
                            stock_qty=initial_stock
                        )
                        db.add(stock_rec)
                        db.add(StockMovement(
                            movement_no=f"IMP-{get_now_wib_naive().strftime('%Y%m%d%H%M%S%f')[:17]}-{new_prod.id}-{uuid.uuid4().hex[:6].upper()}",
                            product_id=new_prod.id,
                            to_store_id=store_id,
                            to_rack_id=rack_id,
                            qty=initial_stock,
                            unit_cost=imp_cost,
                            movement_type=MovementTypeEnum.INITIAL_BALANCE,
                            reference_no="BULK-IMPORT",
                            notes="Saldo Stok Awal Hasil Import Excel/CSV",
                            created_by=current_user.id
                        ))
                    created_count += 1

                # Flush akhir baris dalam savepoint untuk menangkap constraint violation
                db.flush()

            # Savepoint commit: Update cache in-memory
            for c_dict, c_k, c_obj in pending_cache:
                c_dict[c_k] = c_obj
            if not existing_prod:
                if barcode:
                    barcode_map[barcode] = new_prod
                if sku:
                    sku_map[sku] = new_prod

        except Exception as e:
            err_msg = str(e)
            if "UNIQUE constraint failed" in err_msg or "Duplicate entry" in err_msg or "uq_" in err_msg.lower():
                friendly_err = f"Benturan data unik (Barcode '{barcode}' atau SKU '{sku}' sudah digunakan)"
            else:
                friendly_err = err_msg.split("\n")[0]
            errors.append(f"Baris {idx + 1} ({name or barcode or 'Item'}): Gagal diimpor - {friendly_err}")
            continue

    try:
        db.commit()
    except Exception as e:
        db.rollback()
        logger.exception(f"[BULK-IMPORT] Commit akhir gagal: {e}")
        raise HTTPException(
            status_code=500,
            detail="Gagal melakukan commit akhir import produk. Silakan periksa log server."
        )

    return {
        "message": f"Proses import selesai: {created_count} produk baru ditambahkan, {updated_count} produk diperbarui.",
        "total_processed": len(items),
        "created_count": created_count,
        "updated_count": updated_count,
        "errors": errors
    }
