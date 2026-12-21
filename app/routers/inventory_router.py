import os
import uuid
import socket
import logging
import secrets
import hmac
import hashlib
from fastapi import APIRouter, Depends, HTTPException, status, Query, Header, Request
from fastapi.responses import HTMLResponse
from sqlalchemy.orm import Session, joinedload
from sqlalchemy import or_, and_, func, case
from sqlalchemy.exc import IntegrityError
from typing import List, Optional
from datetime import datetime, date, timedelta
from urllib.parse import unquote

logger = logging.getLogger("tokoku.inventory")

from app.config import settings
from app.database import get_db
from app.models import (
    Product, ProductStock, ProductAvgCost, WarehouseStore, RackShelf, StockMovement, MovementTypeEnum,
    Category, DailyStockBalance,
    User, StockOpnameSession, StockOpnameItem, StockOpnameRevision, OpnameTypeEnum, OpnameStatusEnum
)
from app.schemas import (
    StockOpnameRequest,
    StockOpnameStartRequest, StockOpnameCountBatchRequest, StockOpnamePhaseCompleteRequest,
    StockOpnameFinalizeRequest, StockOpnameItemOut, StockOpnameSessionOut,
    StockOpnameReconciliationOut, StockOpnameRevisionCreate, StockOpnameRevisionOut
)
from app.auth import (
    get_current_user, get_current_user_optional, require_permission, has_permission,
    enforce_store_access, resolve_scoped_store_id, can_view_cost,
    resolve_request_ip, check_opname_token_rate_limit, record_opname_token_failure, clear_opname_token_failures,
)
from decimal import Decimal
from pydantic import BaseModel
from app.utils.money import to_decimal, format_qty, DECIMAL_UNITS
from app.utils.timezone import get_now_wib_naive, get_today_wib
from app.services.moving_average_service import receive_cost, relieve_cost, get_avg_cost, prefetch_avg_costs, quantize_cost
from app.services.journal_service import post_from_stock_opname, post_from_single_stock_opname, quantize_money

router = APIRouter(prefix="/api/inventory", tags=["Inventory & Stock Opname"])

# --- TOKEN AUTHENTICATION HELPER UNTUK MOBILE KKSO ---

def get_session_token_for_opname(session: StockOpnameSession) -> str:
    """
    Mengambil session_token dari sesi KKSO.
    Jika sesi legacy belum memiliki session_token (NULL), hasilkan token deterministik
    berdasarkan SECRET_KEY agar sesi tetap kompatibel dan tidak putus di tengah jalan.
    """
    if getattr(session, "session_token", None):
        return session.session_token
    secret = settings.SECRET_KEY
    msg = f"tokoku-opname-session:{session.id}:{session.opname_no}".encode("utf-8")
    return hmac.new(secret.encode("utf-8"), msg, hashlib.sha256).hexdigest()[:32]

def verify_session_token_for_opname(session: StockOpnameSession, token_candidate: Optional[str]) -> bool:
    if not token_candidate:
        return False
    valid_token = get_session_token_for_opname(session)
    return hmac.compare_digest(str(token_candidate).strip(), str(valid_token).strip())

def _check_store_access(current_user: Optional[User], store_id: int) -> None:
    """Pastikan pengguna non-Admin hanya mengakses cabang toko miliknya."""
    enforce_store_access(
        current_user,
        store_id,
        detail="Akun Anda tidak memiliki akses ke sesi Stock Opname cabang toko lain."
    )


def authenticate_opname_session_access(
    session: StockOpnameSession,
    current_user: Optional[User],
    token_param: Optional[str],
    token_header: Optional[str],
    client_ip: str = "unknown",
):
    """
    Memvalidasi akses ke sesi KKSO:
    1. Jika user terotentikasi (JWT Bearer), pastikan memiliki izin 'inventory_opname_count' atau 'inventory_opname'.
    2. Jika anonim (Mobile Web LAN di HP petugas), WAJIB menyertakan token sesi KKSO yang sah dan belum kedaluwarsa.
    """
    # Validasi status sesi
    if session.status not in (OpnameStatusEnum.IN_PROGRESS, OpnameStatusEnum.DRAFT_RECONCILED):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Sesi Stock Opname '{session.opname_no}' tidak lagi aktif (status: {session.status.value})."
        )

    # 1. Jalur User Terotentikasi: verifikasi izin RBAC & isolasi cabang
    if current_user:
        if not (has_permission(current_user, "inventory_opname_count") or has_permission(current_user, "inventory_opname")):
            u_role = current_user.role.name if getattr(current_user, "role", None) else "User"
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Akun Anda ({u_role}) tidak memiliki izin untuk mengakses sesi KKSO ini (dibutuhkan izin 'inventory_opname_count')."
            )
        _check_store_access(current_user, session.store_id)
        return

    # 2. Jalur Anonim (Mobile Web LAN via Token QR Code):
    scope_key = f"kkso:sess:{session.id}"
    check_opname_token_rate_limit(scope_key, client_ip=client_ip, label="sesi KKSO")

    # Cek masa berlaku sesi (maksimal 24 jam sejak sesi dibuat)
    if session.created_at:
        created_naive = session.created_at.replace(tzinfo=None) if getattr(session.created_at, "tzinfo", None) else session.created_at
        age_seconds = (get_now_wib_naive() - created_naive).total_seconds()
        if age_seconds > 86400:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Token sesi KKSO telah kedaluwarsa (> 24 jam). Silakan buka kembali sesi KKSO pada komputer kasir/gudang."
            )

    token_candidate = token_header or token_param
    if not token_candidate:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Autentikasi diperlukan. Akses sesi KKSO memerlukan login akun atau token sesi dari QR Code yang sah."
        )
    if not verify_session_token_for_opname(session, token_candidate):
        record_opname_token_failure(scope_key, client_ip=client_ip)
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Token sesi KKSO tidak valid atau sesi telah berakhir."
        )
    clear_opname_token_failures(scope_key, client_ip=client_ip)

def _session_scope_fields(session: StockOpnameSession) -> dict:
    return {
        "target_rack_id": session.target_rack_id,
        "target_rack_name": f"{session.rack.code} ({session.rack.name})" if getattr(session, "rack", None) else None,
        "target_category_id": getattr(session, "target_category_id", None),
        "target_category_name": session.category.name if getattr(session, "category", None) else None,
    }


def _resolve_opname_device(
    explicit_device: Optional[str],
    header_device: Optional[str],
    user_agent: Optional[str],
    current_user: Optional[User],
) -> str:
    """Normalisasi sumber perangkat hitung KKSO menjadi 'HP' atau 'Komputer'."""
    raw = (explicit_device or header_device or "").strip()
    if raw:
        low = raw.lower()
        if low in ("hp", "mobile", "phone", "smartphone", "android", "ios", "lan"):
            return "HP"
        if low in ("komputer", "computer", "pc", "desktop", "workstation", "laptop"):
            return "Komputer"
        return raw[:30]
    ua = (user_agent or "").lower()
    if any(tok in ua for tok in ("android", "iphone", "ipad", "ipod", "mobile", "okhttp")):
        return "HP"
    if current_user is None:
        return "HP"
    return "Komputer"


def _resolve_opname_actor(
    current_user: Optional[User],
    explicit_name: Optional[str],
    header_operator: Optional[str],
) -> tuple[str, str]:
    """Kembalikan (actor_name_log, counter_label_bersih) untuk pengguna Desktop maupun HP LAN."""
    if current_user:
        actor_name = f"{current_user.full_name} ({current_user.username})"
        return actor_name, actor_name[:100]
    raw_name = (explicit_name or (unquote(header_operator) if header_operator else "") or "Petugas HP LAN").strip()
    return f"[LAN] {raw_name[:30]}", raw_name[:100]


def _active_opname_phase(session: StockOpnameSession) -> str:
    if (getattr(session, "warehouse_count_status", "IN_PROGRESS") or "IN_PROGRESS") != "COMPLETED":
        return "WAREHOUSE"
    if (getattr(session, "display_count_status", "NOT_STARTED") or "NOT_STARTED") != "COMPLETED":
        return "DISPLAY"
    return "COMPLETED"


def _session_phase_fields(session: StockOpnameSession) -> dict:
    return {
        "warehouse_count_status": getattr(session, "warehouse_count_status", "IN_PROGRESS") or "IN_PROGRESS",
        "display_count_status": getattr(session, "display_count_status", "NOT_STARTED") or "NOT_STARTED",
        "active_phase": _active_opname_phase(session),
        "warehouse_completed_at": getattr(session, "warehouse_completed_at", None),
        "display_completed_at": getattr(session, "display_completed_at", None),
    }


def _opname_item_dict(it: StockOpnameItem, show_cost: bool = True, hide_system_stock: bool = False) -> dict:
    p = it.product
    return {
        "id": it.id,
        "session_id": it.session_id,
        "product_id": it.product_id,
        "product_name": p.name if p else "-",
        "product_sku": p.sku if p else "-",
        "product_barcode": p.barcode if p else "-",
        "category_name": p.category.name if p and p.category else "-",
        "unit": p.unit or "PCS" if p else "PCS",
        "captured_system_stock": None if hide_system_stock else it.captured_system_stock,
        "physical_qty_display": it.physical_qty_display,
        "physical_qty_warehouse": it.physical_qty_warehouse,
        "total_physical_qty": it.total_physical_qty,
        "sales_out_qty": it.sales_out_qty,
        "received_in_qty": it.received_in_qty,
        "adjusted_system_stock": None if hide_system_stock else it.adjusted_system_stock,
        "difference_qty": None if hide_system_stock else it.difference_qty,
        "buy_price": float(it.buy_price or 0.0) if show_cost else 0.0,
        "difference_amount": float(it.difference_amount or 0.0) if show_cost else 0.0,
        "is_counted": it.is_counted,
        "is_warehouse_counted": bool(getattr(it, "is_warehouse_counted", False)),
        "is_display_counted": bool(getattr(it, "is_display_counted", False)),
        "counted_at": it.counted_at,
        "counted_device": it.counted_device,
        "counted_by": it.counted_by,
        "wh_counted_device": getattr(it, "wh_counted_device", None),
        "wh_counted_by": getattr(it, "wh_counted_by", None),
        "disp_counted_device": getattr(it, "disp_counted_device", None),
        "disp_counted_by": getattr(it, "disp_counted_by", None),
        "notes": it.notes,
    }


def _summarize_opname_sources(pairs) -> tuple[str, str]:
    """Ringkas daftar unik perangkat dan petugas penghitung dari pasangan (device, operator)."""
    devs, ops = [], []
    for dev, op in pairs:
        if dev and dev not in devs:
            devs.append(dev)
        if op and op not in ops:
            ops.append(op)
    return (", ".join(devs) if devs else "-"), (", ".join(ops) if ops else "-")


def _collect_opname_movements(db: Session, session: StockOpnameSession, product_id: Optional[int] = None):
    """Hitung mutasi keluar & masuk stok di toko selama sesi KKSO berjalan."""
    out_filters = [
        StockMovement.from_store_id == session.store_id,
        or_(StockMovement.to_store_id.is_(None), StockMovement.to_store_id != session.store_id),
        StockMovement.movement_type.in_([
            MovementTypeEnum.CASHIER_SALE,
            MovementTypeEnum.SUPPLIER_RETURN,
            MovementTypeEnum.DAMAGE_WRITE_OFF,
            MovementTypeEnum.INTER_STORE_TRANSFER,
        ]),
        StockMovement.created_at >= session.start_time,
    ]
    in_filters = [
        StockMovement.to_store_id == session.store_id,
        or_(StockMovement.from_store_id.is_(None), StockMovement.from_store_id != session.store_id),
        StockMovement.movement_type.in_([
            MovementTypeEnum.PURCHASE_RECEIPT,
            MovementTypeEnum.SALES_RETURN,
            MovementTypeEnum.INTER_STORE_TRANSFER,
        ]),
        StockMovement.created_at >= session.start_time,
    ]
    if product_id is not None:
        out_filters.append(StockMovement.product_id == product_id)
        in_filters.append(StockMovement.product_id == product_id)
    if session.end_time is not None:
        out_filters.append(StockMovement.created_at <= session.end_time)
        in_filters.append(StockMovement.created_at <= session.end_time)

    out_rows = db.query(
        StockMovement.product_id,
        func.coalesce(func.sum(func.abs(StockMovement.qty)), 0).label("qty")
    ).filter(*out_filters).group_by(StockMovement.product_id).all()

    in_rows = db.query(
        StockMovement.product_id,
        func.coalesce(func.sum(func.abs(StockMovement.qty)), 0).label("qty")
    ).filter(*in_filters).group_by(StockMovement.product_id).all()

    return (
        {r.product_id: to_decimal(r.qty) for r in out_rows},
        {r.product_id: to_decimal(r.qty) for r in in_rows},
    )


def _distribute_qty_across_rows(rows: list, old_sub: Decimal, target_sub: Decimal, is_discrete: bool) -> None:
    if len(rows) == 1:
        rows[0].stock_qty = target_sub
        return
    if old_sub <= Decimal("0.000") or target_sub == Decimal("0.000"):
        rows[0].stock_qty = target_sub
        for extra_row in rows[1:]:
            extra_row.stock_qty = Decimal("0.000")
        return
    if is_discrete and target_sub == int(target_sub):
        target_int = int(target_sub)
        raw = [to_decimal(r.stock_qty or 0) / old_sub * Decimal(target_int) for r in rows]
        floors = [int(v) for v in raw]
        rem = target_int - sum(floors)
        order = sorted(range(len(raw)), key=lambda idx: -(raw[idx] - floors[idx]))
        for idx in order[:max(0, rem)]:
            floors[idx] += 1
        for r, sh in zip(rows, floors):
            r.stock_qty = Decimal(sh)
        return
    raw_fractions = [to_decimal(r.stock_qty or 0) / old_sub * target_sub for r in rows]
    shares = [to_decimal(round(v, 3)) for v in raw_fractions[:-1]]
    shares.append(target_sub - sum(shares))
    for r, sh in zip(rows, shares):
        r.stock_qty = sh


def _apply_stock_rows_total(
    db: Session,
    store_id: int,
    product_id: int,
    stock_rows: list,
    old_total: Decimal,
    new_total: Decimal,
    default_rack_id: Optional[int] = None,
    target_display: Optional[Decimal] = None,
    target_warehouse: Optional[Decimal] = None,
    is_discrete: bool = False,
) -> None:
    """Menyesuaikan 1 atau multi baris ProductStock secara deterministik hingga totalnya persis == new_total."""
    if not stock_rows:
        db.add(ProductStock(
            product_id=product_id,
            warehouse_store_id=store_id,
            rack_shelf_id=default_rack_id,
            stock_qty=new_total,
        ))
        return
    if len(stock_rows) == 1:
        stock_rows[0].stock_qty = new_total
        return

    if target_display is not None and target_warehouse is not None:
        disp_rows = [r for r in stock_rows if r.rack_shelf_id is not None]
        wh_rows = [r for r in stock_rows if r.rack_shelf_id is None]
        t_disp = to_decimal(target_display)
        t_wh = to_decimal(target_warehouse)
        if disp_rows and wh_rows and (t_disp + t_wh) == new_total:
            if default_rack_id is not None:
                disp_rows.sort(key=lambda r: (0 if r.rack_shelf_id == default_rack_id else 1, r.id))
            _distribute_qty_across_rows(
                disp_rows, sum((to_decimal(r.stock_qty or 0) for r in disp_rows), Decimal("0.000")), t_disp, is_discrete
            )
            _distribute_qty_across_rows(
                wh_rows, sum((to_decimal(r.stock_qty or 0) for r in wh_rows), Decimal("0.000")), t_wh, is_discrete
            )
            return

    _distribute_qty_across_rows(stock_rows, old_total, new_total, is_discrete)


def _sync_daily_stock_balance_after_opname(
    db: Session,
    store_id: int,
    product_id: int,
    actual_diff: Decimal,
    unit_cost: Decimal,
    action_dt: datetime,
    dsb_cache: Optional[dict] = None,
) -> None:
    """Sinkronkan snapshot DailyStockBalance hari berjalan bila barisnya sudah ada."""
    if actual_diff == Decimal("0.000"):
        return
    if dsb_cache is not None:
        dsb = dsb_cache.get(product_id)
    else:
        dsb = db.query(DailyStockBalance).filter(
            DailyStockBalance.store_id == store_id,
            DailyStockBalance.product_id == product_id,
            DailyStockBalance.balance_date == action_dt.date(),
        ).first()
    if not dsb:
        return
    if actual_diff > Decimal("0.000"):
        dsb.opname_surplus_qty = to_decimal(dsb.opname_surplus_qty or 0) + actual_diff
        dsb.total_in_qty = to_decimal(dsb.total_in_qty or 0) + actual_diff
        dsb.closing_qty = to_decimal(dsb.closing_qty or 0) + actual_diff
    else:
        loss = abs(actual_diff)
        dsb.opname_deficit_qty = to_decimal(dsb.opname_deficit_qty or 0) + loss
        dsb.total_out_qty = to_decimal(dsb.total_out_qty or 0) + loss
        dsb.closing_qty = max(Decimal("0.000"), to_decimal(dsb.closing_qty or 0) - loss)
    eff_cost = Decimal(str(dsb.buy_price or unit_cost or 0))
    dsb.total_cost_value = quantize_money(dsb.closing_qty * eff_cost)
    dsb.updated_at = action_dt


# --- KERTAS KERJA STOCK OPNAME (KKSO) SISTEM ENTERPRISE ---

@router.post("/opname/start", response_model=StockOpnameSessionOut)
def start_stock_opname_session(
    payload: StockOpnameStartRequest,
    current_user: User = Depends(require_permission("inventory_opname_start")),
    db: Session = Depends(get_db)
):
    _check_store_access(current_user, payload.store_id)
    # ⚡ CONC-007: Kunci baris toko dengan with_for_update() untuk mencegah benturan start sesi KKSO paralel
    store = db.query(WarehouseStore).filter(WarehouseStore.id == payload.store_id).with_for_update().first()
    if not store:
        raise HTTPException(status_code=404, detail="Toko / Gudang tidak ditemukan.")

    # Cek apakah ada sesi yang masih aktif (IN_PROGRESS atau DRAFT_RECONCILED) untuk toko ini
    # FIX CONC-007: with_for_update locking read agar tembus snapshot MVCC REPEATABLE READ saat request paralel
    active_session = db.query(StockOpnameSession).filter(
        StockOpnameSession.store_id == payload.store_id,
        StockOpnameSession.status.in_([OpnameStatusEnum.IN_PROGRESS, OpnameStatusEnum.DRAFT_RECONCILED])
    ).with_for_update().first()

    if active_session:
        raise HTTPException(
            status_code=400,
            detail=f"Masih terdapat sesi Stock Opname aktif ({active_session.opname_no}). Selesaikan (Finalize) atau batalkan (Cancel) sesi tersebut terlebih dahulu."
        )

    op_type_str = (payload.opname_type or "FULL_STORE").strip().upper()
    if op_type_str not in ("FULL_STORE", "BY_RACK", "BY_CATEGORY"):
        raise HTTPException(status_code=400, detail="Tipe cakupan Stock Opname tidak valid (pilih FULL_STORE, BY_RACK, atau BY_CATEGORY).")
    if op_type_str == "BY_RACK":
        if not payload.target_rack_id:
            raise HTTPException(status_code=400, detail="Pilih rak display target untuk Stock Opname per rak.")
        rack_obj = db.query(RackShelf).filter(
            RackShelf.id == payload.target_rack_id,
            RackShelf.warehouse_store_id == payload.store_id
        ).first()
        if not rack_obj:
            raise HTTPException(status_code=404, detail="Rak display target tidak ditemukan pada cabang toko ini.")
    if op_type_str == "BY_CATEGORY":
        if not payload.target_category_id:
            raise HTTPException(status_code=400, detail="Pilih kategori target untuk Stock Opname per kategori.")
        cat_obj = db.query(Category).filter(Category.id == payload.target_category_id).first()
        if not cat_obj:
            raise HTTPException(status_code=404, detail="Kategori produk target tidak ditemukan.")

    # ⚡ STANDAR GENERATOR NOMOR DOKUMEN AMAN-KONKURENSI (app.services.document_number_service)
    from app.services.document_number_service import generate_kkso_number
    max_retries = 3
    session = None

    for attempt in range(max_retries):
        try:
            with db.begin_nested():
                opname_no = generate_kkso_number(db)
                session_token = secrets.token_hex(16)

                session = StockOpnameSession(
                    opname_no=opname_no,
                    session_token=session_token,
                    store_id=payload.store_id,
                    opname_type=OpnameTypeEnum(op_type_str),
                    target_rack_id=payload.target_rack_id if op_type_str == "BY_RACK" else None,
                    target_category_id=payload.target_category_id if op_type_str == "BY_CATEGORY" else None,
                    status=OpnameStatusEnum.IN_PROGRESS,
                    warehouse_count_status="IN_PROGRESS",
                    display_count_status="NOT_STARTED",
                    start_time=get_now_wib_naive(),
                    notes=payload.notes,
                    created_by=current_user.id
                )
                db.add(session)
                db.flush() # Mendapatkan session.id
            break
        except IntegrityError as ie:
            if attempt < max_retries - 1:
                continue
            db.rollback()
            raise HTTPException(
                status_code=409,
                detail=f"Terjadi benturan nomor KKSO pada database. Silakan coba kembali: {str(ie)}"
            )

    # ⚡ OPTIMASI 100K+ SKU: Stream tuple ringan via yield_per & proses stok/insert per chunk O(2000) RAM
    if op_type_str == "BY_RACK" and payload.target_rack_id:
        prods_q = db.query(Product.id, Product.buy_price).filter(
            Product.is_active == True,
            or_(
                Product.rack_id == payload.target_rack_id,
                Product.id.in_(
                    db.query(ProductStock.product_id).filter(
                        ProductStock.warehouse_store_id == payload.store_id,
                        ProductStock.rack_shelf_id == payload.target_rack_id
                    )
                )
            )
        )
    elif op_type_str == "BY_CATEGORY" and payload.target_category_id:
        prods_q = db.query(Product.id, Product.buy_price).filter(
            Product.is_active == True,
            Product.category_id == payload.target_category_id
        )
    else:
        prods_q = db.query(Product.id, Product.buy_price).filter(Product.is_active == True)

    CHUNK_SIZE = 2000
    total_prods_count = 0
    chunk_rows = []

    def _flush_opname_chunk(rows_chunk):
        c_pids = [r.id for r in rows_chunk]
        stk_map = {}
        stk_q = db.query(
            ProductStock.product_id,
            func.coalesce(func.sum(ProductStock.stock_qty), 0).label("tot_qty")
        ).filter(
            ProductStock.product_id.in_(c_pids),
            ProductStock.warehouse_store_id == payload.store_id
        )
        for sr in stk_q.group_by(ProductStock.product_id).all():
            stk_map[sr.product_id] = to_decimal(sr.tot_qty)

        objs = []
        for p_id, p_buy_price in rows_chunk:
            tot_stock_val = to_decimal(stk_map.get(p_id, Decimal("0.000")))
            bp_val = float(p_buy_price or 0.0)
            objs.append(StockOpnameItem(
                session_id=session.id,
                product_id=p_id,
                captured_system_stock=tot_stock_val,
                physical_qty_display=0,
                physical_qty_warehouse=0,
                total_physical_qty=0,
                sales_out_qty=0,
                received_in_qty=0,
                adjusted_system_stock=tot_stock_val,
                difference_qty=0 - tot_stock_val,
                buy_price=bp_val,
                difference_amount=float(0 - tot_stock_val) * bp_val,
                is_counted=False
            ))
        if objs:
            db.bulk_save_objects(objs)

    for row in prods_q.yield_per(CHUNK_SIZE):
        chunk_rows.append(row)
        if len(chunk_rows) >= CHUNK_SIZE:
            _flush_opname_chunk(chunk_rows)
            total_prods_count += len(chunk_rows)
            chunk_rows.clear()
    if chunk_rows:
        _flush_opname_chunk(chunk_rows)
        total_prods_count += len(chunk_rows)
        chunk_rows.clear()

    if total_prods_count == 0:
        db.rollback()
        raise HTTPException(status_code=400, detail="Tidak ada produk aktif yang ditemukan untuk cakupan Stock Opname ini.")

    db.commit()
    db.refresh(session)
    session = db.query(StockOpnameSession).options(
        joinedload(StockOpnameSession.store),
        joinedload(StockOpnameSession.rack),
        joinedload(StockOpnameSession.category),
    ).filter(StockOpnameSession.id == session.id).first()

    return StockOpnameSessionOut(
        id=session.id,
        opname_no=session.opname_no,
        session_token=session.session_token,
        store_id=session.store_id,
        store_name=session.store.name if session.store else "-",
        opname_type=session.opname_type.value,
        **_session_scope_fields(session),
        status=session.status.value,
        **_session_phase_fields(session),
        start_time=session.start_time,
        end_time=session.end_time,
        notes=session.notes,
        created_by_name=current_user.full_name,
        total_items=total_prods_count,
        counted_items=0,
        total_diff_qty=0,
        total_diff_amount=0.0,
        created_at=session.created_at
    )

@router.get("/opname/active")
def get_active_stock_opname_session(
    store_id: Optional[int] = Query(None, description="ID Toko yang diaudit (opsional)"),
    session_id: Optional[int] = Query(None, description="ID Sesi KKSO spesifik (opsional)"),
    x_opname_token: Optional[str] = Header(None, alias="X-Opname-Token"),
    request: Request = None,
    current_user: Optional[User] = Depends(get_current_user_optional),
    db: Session = Depends(get_db)
):
    scoped_store_id = (
        resolve_scoped_store_id(
            current_user,
            store_id,
            "Akses ditolak: Anda hanya dapat melihat sesi Stock Opname cabang Anda sendiri.",
        )
        if current_user is not None
        else store_id
    )
    query = db.query(StockOpnameSession).options(
        joinedload(StockOpnameSession.store),
        joinedload(StockOpnameSession.rack),
        joinedload(StockOpnameSession.category),
        joinedload(StockOpnameSession.creator),
        joinedload(StockOpnameSession.finalizer),
    ).filter(
        StockOpnameSession.status.in_([OpnameStatusEnum.IN_PROGRESS, OpnameStatusEnum.DRAFT_RECONCILED])
    )
    if session_id:
        query = query.filter(StockOpnameSession.id == session_id)
    elif scoped_store_id:
        query = query.filter(StockOpnameSession.store_id == scoped_store_id)
    candidates = query.order_by(StockOpnameSession.created_at.desc()).limit(20).all()

    if not candidates:
        return {"active_session": None}

    if current_user is None:
        req_ip = resolve_request_ip(request)
        session = next((s for s in candidates if verify_session_token_for_opname(s, x_opname_token)), None)
        if not session:
            authenticate_opname_session_access(candidates[0], None, None, x_opname_token, client_ip=req_ip)
        else:
            authenticate_opname_session_access(session, None, None, x_opname_token, client_ip=req_ip)
    else:
        session = candidates[0]
        authenticate_opname_session_access(session, current_user, None, x_opname_token)

    item_stats = db.query(
        func.count(StockOpnameItem.id).label("tot"),
        func.sum(case((StockOpnameItem.is_counted == True, 1), else_=0)).label("cnt"),
        func.sum(case((StockOpnameItem.is_warehouse_counted == True, 1), else_=0)).label("wh_cnt"),
        func.sum(case((StockOpnameItem.is_display_counted == True, 1), else_=0)).label("disp_cnt"),
    ).filter(StockOpnameItem.session_id == session.id).first()
    total_items = int(item_stats.tot or 0) if item_stats else 0
    counted_items = int(item_stats.cnt or 0) if item_stats else 0
    wh_counted_items = int(item_stats.wh_cnt or 0) if item_stats else 0
    disp_counted_items = int(item_stats.disp_cnt or 0) if item_stats else 0

    return {
        "active_session": {
            "id": session.id,
            "opname_no": session.opname_no,
            "session_token": get_session_token_for_opname(session) if current_user is not None else None,
            "store_id": session.store_id,
            "store_name": session.store.name if session.store else "-",
            "opname_type": session.opname_type.value,
            **_session_scope_fields(session),
            "status": session.status.value,
            **_session_phase_fields(session),
            "start_time": session.start_time,
            "notes": session.notes,
            "created_by_name": session.creator.full_name if session.creator else "-",
            "total_items": total_items,
            "counted_items": counted_items,
            "warehouse_counted_items": wh_counted_items,
            "display_counted_items": disp_counted_items,
            "created_at": session.created_at
        }
    }

@router.get("/opname/sessions")
def list_stock_opname_sessions(
    store_id: Optional[int] = None,
    status_filter: Optional[str] = None,
    limit: int = 100,
    current_user: User = Depends(require_permission(["inventory_opname", "inventory_kkso_report"])),
    db: Session = Depends(get_db)
):
    if store_id is not None:
        _check_store_access(current_user, store_id)
    else:
        u_role_l = str(getattr(getattr(current_user, "role", None), "name", "") or "").lower()
        u_store_id = getattr(current_user, "warehouse_store_id", None)
        if u_store_id is not None and u_role_l != "admin":
            store_id = u_store_id

    can_expose_token = has_permission(current_user, "inventory_opname") or has_permission(current_user, "inventory_opname_count")
    query = db.query(StockOpnameSession).options(
        joinedload(StockOpnameSession.store),
        joinedload(StockOpnameSession.rack),
        joinedload(StockOpnameSession.category),
        joinedload(StockOpnameSession.creator),
        joinedload(StockOpnameSession.finalizer),
    )
    if store_id:
        query = query.filter(StockOpnameSession.store_id == store_id)
    if status_filter and status_filter != "ALL":
        try:
            st_enum = OpnameStatusEnum(status_filter.strip().upper())
        except ValueError:
            raise HTTPException(status_code=400, detail=f"Status filter KKSO '{status_filter}' tidak valid!")
        query = query.filter(StockOpnameSession.status == st_enum)

    sessions = query.order_by(StockOpnameSession.created_at.desc()).limit(limit).all()
    session_ids = [s.id for s in sessions]

    stats_map = {}
    if session_ids:
        stats_rows = db.query(
            StockOpnameItem.session_id,
            func.count(StockOpnameItem.id).label("tot"),
            func.sum(case((StockOpnameItem.is_counted == True, 1), else_=0)).label("cnt"),
            func.coalesce(func.sum(case((StockOpnameItem.is_counted == True, StockOpnameItem.difference_qty), else_=0)), 0).label("tot_diff_qty"),
            func.coalesce(func.sum(case((StockOpnameItem.is_counted == True, StockOpnameItem.difference_amount), else_=0.0)), 0.0).label("tot_diff_amt"),
        ).filter(StockOpnameItem.session_id.in_(session_ids)).group_by(StockOpnameItem.session_id).all()
        stats_map = {r.session_id: r for r in stats_rows}

    sources_by_sid = {}
    if session_ids:
        src_rows = db.query(
            StockOpnameItem.session_id,
            StockOpnameItem.wh_counted_device,
            StockOpnameItem.wh_counted_by,
            StockOpnameItem.disp_counted_device,
            StockOpnameItem.disp_counted_by,
            StockOpnameItem.counted_device,
            StockOpnameItem.counted_by,
        ).filter(
            StockOpnameItem.session_id.in_(session_ids),
            or_(
                StockOpnameItem.is_counted == True,
                StockOpnameItem.is_warehouse_counted == True,
                StockOpnameItem.is_display_counted == True,
            ),
        ).distinct().all()
        for sid, wh_dev, wh_by, disp_dev, disp_by, c_dev, c_by in src_rows:
            bucket = sources_by_sid.setdefault(sid, [])
            if wh_dev or wh_by:
                bucket.append((wh_dev, wh_by))
            if disp_dev or disp_by:
                bucket.append((disp_dev, disp_by))
            if c_dev or c_by:
                bucket.append((c_dev, c_by))

    results = []
    for s in sessions:
        st = stats_map.get(s.id)
        tot = int(st.tot) if st else 0
        cnt = int(st.cnt) if st else 0
        devs_str, ops_str = _summarize_opname_sources(sources_by_sid.get(s.id, []))
        results.append({
            "id": s.id,
            "opname_no": s.opname_no,
            "session_token": get_session_token_for_opname(s) if (can_expose_token and s.status in (OpnameStatusEnum.IN_PROGRESS, OpnameStatusEnum.DRAFT_RECONCILED)) else None,
            "store_id": s.store_id,
            "store_name": s.store.name if s.store else "-",
            "opname_type": s.opname_type.value,
            "target_rack_id": s.target_rack_id,
            "target_rack_name": f"{s.rack.code} ({s.rack.name})" if s.rack else "-",
            "target_category_id": getattr(s, "target_category_id", None),
            "target_category_name": s.category.name if getattr(s, "category", None) else "-",
            "status": s.status.value,
            **_session_phase_fields(s),
            "start_time": s.start_time,
            "end_time": s.end_time,
            "notes": s.notes,
            "created_by_name": s.creator.full_name if s.creator else "-",
            "finalized_by_name": s.finalizer.full_name if s.finalizer else None,
            "counting_devices": devs_str,
            "counting_operators": ops_str,
            "total_items": tot,
            "counted_items": cnt,
            "total_diff_qty": float(st.tot_diff_qty) if st and st.tot_diff_qty is not None else 0.0,
            "total_diff_amount": float(st.tot_diff_amt) if st else 0.0,
            "created_at": s.created_at
        })
    return results

@router.get("/opname/{session_id}")
def get_stock_opname_detail(
    session_id: int,
    q: Optional[str] = Query(None, description="Filter pencarian nama/SKU/barcode produk"),
    only_uncounted: bool = Query(False, description="Hanya tampilkan item yang belum dihitung"),
    updated_after: Optional[datetime] = Query(None, description="Hanya ambil item yang diperbarui sejak waktu ini"),
    page: Optional[int] = Query(None, ge=1, description="Nomor halaman opsional untuk katalog besar"),
    limit: Optional[int] = Query(None, ge=1, le=5000, description="Jumlah item per halaman opsional"),
    x_opname_token: Optional[str] = Header(None, alias="X-Opname-Token"),
    request: Request = None,
    current_user: Optional[User] = Depends(get_current_user_optional),
    db: Session = Depends(get_db)
):
    session = db.query(StockOpnameSession).options(
        joinedload(StockOpnameSession.store),
        joinedload(StockOpnameSession.rack),
        joinedload(StockOpnameSession.category),
        joinedload(StockOpnameSession.creator),
        joinedload(StockOpnameSession.finalizer),
    ).filter(StockOpnameSession.id == session_id).first()
    if not session:
        raise HTTPException(status_code=404, detail="Sesi Stock Opname tidak ditemukan.")

    authenticate_opname_session_access(session, current_user, None, x_opname_token, client_ip=resolve_request_ip(request))
    now_sync = get_now_wib_naive()

    item_stats = db.query(
        func.count(StockOpnameItem.id).label("tot"),
        func.sum(case((StockOpnameItem.is_counted == True, 1), else_=0)).label("cnt"),
        func.sum(case((StockOpnameItem.is_warehouse_counted == True, 1), else_=0)).label("wh_cnt"),
        func.sum(case((StockOpnameItem.is_display_counted == True, 1), else_=0)).label("disp_cnt"),
    ).filter(StockOpnameItem.session_id == session.id).first()
    tot_items = int(item_stats.tot or 0) if item_stats else 0
    cnt_items = int(item_stats.cnt or 0) if item_stats else 0
    wh_cnt_items = int(item_stats.wh_cnt or 0) if item_stats else 0
    disp_cnt_items = int(item_stats.disp_cnt or 0) if item_stats else 0

    items_query = db.query(StockOpnameItem).options(
        joinedload(StockOpnameItem.product).joinedload(Product.category),
    ).filter(StockOpnameItem.session_id == session.id)

    if updated_after is not None:
        ua_naive = updated_after.replace(tzinfo=None) if getattr(updated_after, "tzinfo", None) else updated_after
        items_query = items_query.filter(StockOpnameItem.counted_at.isnot(None), StockOpnameItem.counted_at >= ua_naive)

    if only_uncounted:
        phase = _active_opname_phase(session)
        if phase == "WAREHOUSE":
            items_query = items_query.filter(StockOpnameItem.is_warehouse_counted == False)
        elif phase == "DISPLAY":
            items_query = items_query.filter(StockOpnameItem.is_display_counted == False)
        else:
            items_query = items_query.filter(StockOpnameItem.is_counted == False)

    if q and q.strip():
        kw = f"%{q.strip()}%"
        items_query = items_query.join(Product, Product.id == StockOpnameItem.product_id).outerjoin(Category, Category.id == Product.category_id).filter(
            or_(
                Product.name.ilike(kw),
                Product.sku.ilike(kw),
                Product.barcode.ilike(kw),
                Product.code.ilike(kw),
                Category.name.ilike(kw),
            )
        )

    if limit is not None:
        page_num = page or 1
        items_query = items_query.offset((page_num - 1) * limit).limit(limit)

    items = items_query.all()
    show_cost_item = can_view_cost(current_user) if current_user is not None else False
    hide_sys_stock = (current_user is None)
    item_list = [_opname_item_dict(it, show_cost=show_cost_item, hide_system_stock=hide_sys_stock) for it in items]

    return {
        "session": {
            "id": session.id,
            "opname_no": session.opname_no,
            "session_token": get_session_token_for_opname(session) if current_user is not None else None,
            "store_id": session.store_id,
            "store_name": session.store.name if session.store else "-",
            "opname_type": session.opname_type.value,
            **_session_scope_fields(session),
            "status": session.status.value,
            **_session_phase_fields(session),
            "start_time": session.start_time,
            "end_time": session.end_time,
            "notes": session.notes,
            "created_by_name": session.creator.full_name if session.creator else "-",
            "finalized_by_name": session.finalizer.full_name if session.finalizer else None,
            "total_items": tot_items,
            "counted_items": cnt_items,
            "warehouse_counted_items": wh_cnt_items,
            "display_counted_items": disp_cnt_items,
            "created_at": session.created_at
        },
        "server_time": now_sync.isoformat(),
        "is_delta": updated_after is not None,
        "items": item_list
    }

@router.post("/opname/{session_id}/count")
def submit_stock_opname_counts(
    session_id: int,
    payload: StockOpnameCountBatchRequest,
    x_opname_token: Optional[str] = Header(None, alias="X-Opname-Token"),
    x_opname_operator: Optional[str] = Header(None, alias="X-Opname-Operator"),
    x_opname_device: Optional[str] = Header(None, alias="X-Opname-Device"),
    user_agent: Optional[str] = Header(None, alias="User-Agent"),
    request: Request = None,
    current_user: Optional[User] = Depends(get_current_user_optional),
    db: Session = Depends(get_db)
):
    # Shared lock (FOR SHARE) mengizinkan scan HP paralel sambil tetap memblokir complete-*/lock-draft/finalize eksklusif
    session = db.query(StockOpnameSession).filter(StockOpnameSession.id == session_id).with_for_update(read=True).first()
    if not session:
        raise HTTPException(status_code=404, detail="Sesi Stock Opname tidak ditemukan.")
    authenticate_opname_session_access(session, current_user, None, x_opname_token, client_ip=resolve_request_ip(request))
    if session.status != OpnameStatusEnum.IN_PROGRESS:
        raise HTTPException(status_code=400, detail="Hanya sesi berstatus IN_PROGRESS yang dapat menerima input hitungan fisik.")

    phase = _active_opname_phase(session)
    if phase == "COMPLETED":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Tahap perhitungan Gudang dan Display sudah diselesaikan. Gunakan menu Revisi untuk mengoreksi hitungan.",
        )

    for item_input in payload.items:
        if phase == "WAREHOUSE":
            if item_input.physical_qty_display is not None:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Tahap aktif adalah Hitung Gudang. Lokasi Display masih terkunci sampai perhitungan Gudang diselesaikan.",
                )
            if item_input.physical_qty_warehouse is None:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Tahap aktif adalah Hitung Gudang; kuantitas fisik Gudang wajib diisi.",
                )
        elif phase == "DISPLAY":
            if item_input.physical_qty_warehouse is not None:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Tahap Hitung Gudang sudah selesai dan dikunci. Silakan input lokasi Display (atau gunakan Koreksi/Revisi untuk mengubah Gudang).",
                )
            if item_input.physical_qty_display is None:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Tahap aktif adalah Hitung Display; kuantitas fisik Display wajib diisi.",
                )

    device_label = _resolve_opname_device(payload.counted_device, x_opname_device, user_agent, current_user)
    actor_name, counter_label = _resolve_opname_actor(current_user, payload.counted_by, x_opname_operator)

    updated_count = 0
    now_time = get_now_wib_naive()

    # ⚡ CONC-002: Deterministic canonical lock ordering (product_id ASC) & batch fetch to eliminate N+1
    unique_pids = sorted({item_input.product_id for item_input in payload.items})

    op_items = (
        db.query(StockOpnameItem)
        .filter(
            StockOpnameItem.session_id == session.id,
            StockOpnameItem.product_id.in_(unique_pids)
        )
        .order_by(StockOpnameItem.product_id.asc())
        .with_for_update()
        .all()
    ) if unique_pids else []
    op_items_map = {item.product_id: item for item in op_items}

    wh_done = (session.warehouse_count_status == "COMPLETED")
    for item_input in payload.items:
        op_item = op_items_map.get(item_input.product_id)
        if not op_item:
            continue

        prev_disp = to_decimal(op_item.physical_qty_display or 0)
        prev_wh = to_decimal(op_item.physical_qty_warehouse or 0)
        adj_sys_cur = to_decimal(op_item.adjusted_system_stock or op_item.captured_system_stock or Decimal("0.000"))
        buy_p = float(op_item.buy_price or 0.0)

        if phase == "WAREHOUSE":
            new_disp = prev_disp
            new_wh = max(Decimal("0.000"), to_decimal(item_input.physical_qty_warehouse))
            new_tot = new_disp + new_wh
            if not op_item.is_warehouse_counted:
                op_item.initial_physical_qty_warehouse = new_wh
                op_item.initial_total_physical_qty = to_decimal(op_item.initial_physical_qty_display or 0) + new_wh
                op_item.is_warehouse_counted = True
            elif prev_wh != new_wh:
                prev_tot = to_decimal(op_item.total_physical_qty)
                db.add(StockOpnameRevision(
                    session_id=session.id,
                    item_id=op_item.id,
                    product_id=op_item.product_id,
                    initial_display_qty=prev_disp,
                    initial_warehouse_qty=prev_wh,
                    initial_total_qty=prev_tot,
                    initial_variance_qty=prev_tot - adj_sys_cur,
                    initial_variance_amount=float(prev_tot - adj_sys_cur) * buy_p,
                    revised_display_qty=new_disp,
                    revised_warehouse_qty=new_wh,
                    revised_total_qty=new_tot,
                    revised_variance_qty=new_tot - adj_sys_cur,
                    revised_variance_amount=float(new_tot - adj_sys_cur) * buy_p,
                    revision_reason=f"Koreksi hitungan fisik Gudang oleh {actor_name}" + (f": {item_input.notes}" if item_input.notes else ""),
                    revised_by=current_user.id if current_user else None,
                    created_at=now_time
                ))
                op_item.is_revised = True
            op_item.wh_counted_device = device_label
            op_item.wh_counted_by = counter_label
        else:
            new_disp = max(Decimal("0.000"), to_decimal(item_input.physical_qty_display))
            new_wh = prev_wh
            new_tot = new_disp + new_wh
            if not op_item.is_display_counted:
                op_item.initial_physical_qty_display = new_disp
                op_item.initial_total_physical_qty = new_disp + to_decimal(op_item.initial_physical_qty_warehouse or 0)
                op_item.is_display_counted = True
            elif prev_disp != new_disp:
                prev_tot = to_decimal(op_item.total_physical_qty)
                db.add(StockOpnameRevision(
                    session_id=session.id,
                    item_id=op_item.id,
                    product_id=op_item.product_id,
                    initial_display_qty=prev_disp,
                    initial_warehouse_qty=prev_wh,
                    initial_total_qty=prev_tot,
                    initial_variance_qty=prev_tot - adj_sys_cur,
                    initial_variance_amount=float(prev_tot - adj_sys_cur) * buy_p,
                    revised_display_qty=new_disp,
                    revised_warehouse_qty=new_wh,
                    revised_total_qty=new_tot,
                    revised_variance_qty=new_tot - adj_sys_cur,
                    revised_variance_amount=float(new_tot - adj_sys_cur) * buy_p,
                    revision_reason=f"Koreksi hitungan fisik Display oleh {actor_name}" + (f": {item_input.notes}" if item_input.notes else ""),
                    revised_by=current_user.id if current_user else None,
                    created_at=now_time
                ))
                op_item.is_revised = True
            op_item.disp_counted_device = device_label
            op_item.disp_counted_by = counter_label

        op_item.physical_qty_display = new_disp
        op_item.physical_qty_warehouse = new_wh
        op_item.total_physical_qty = new_tot
        diff_q_cur = new_tot - adj_sys_cur
        op_item.difference_qty = diff_q_cur
        op_item.difference_amount = float(diff_q_cur) * buy_p
        op_item.is_counted = bool(op_item.is_warehouse_counted and op_item.is_display_counted)
        op_item.counted_at = now_time
        op_item.counted_device = device_label
        op_item.counted_by = counter_label
        if item_input.notes:
            op_item.notes = f"{item_input.notes} ({actor_name})" if not current_user else item_input.notes
        elif not current_user:
            op_item.notes = f"Dihitung oleh: {actor_name}"
        updated_count += 1

    db.commit()

    logger.info(f"[STOCK_OPNAME] Hitungan fisik ({phase}) {updated_count} item tersimpan untuk sesi {session.opname_no} (Perangkat: {device_label} | Aktor: {actor_name})")

    return {
        "message": f"Berhasil memperbarui {updated_count} hitungan fisik produk ({'Gudang' if phase == 'WAREHOUSE' else 'Display'}).",
        "updated_items": updated_count,
        "counted_by": actor_name,
        "counted_by_label": counter_label,
        "counted_device": device_label,
        **_session_phase_fields(session),
    }

@router.post("/opname/{session_id}/add-item")
def add_product_to_stock_opname(
    session_id: int,
    barcode_or_sku: str = Query(..., description="Barcode, SKU, atau Nama Produk"),
    x_opname_token: Optional[str] = Header(None, alias="X-Opname-Token"),
    x_opname_operator: Optional[str] = Header(None, alias="X-Opname-Operator"),
    request: Request = None,
    current_user: Optional[User] = Depends(get_current_user_optional),
    db: Session = Depends(get_db)
):
    session_meta = db.query(StockOpnameSession).filter(StockOpnameSession.id == session_id).first()
    if not session_meta:
        raise HTTPException(status_code=404, detail="Sesi Stock Opname tidak ditemukan.")
    authenticate_opname_session_access(session_meta, current_user, None, x_opname_token, client_ip=resolve_request_ip(request))
    if session_meta.status != OpnameStatusEnum.IN_PROGRESS:
        raise HTTPException(status_code=400, detail="Hanya sesi berstatus IN_PROGRESS yang dapat menambahkan item.")

    raw = (barcode_or_sku or "").strip()
    if not raw:
        raise HTTPException(status_code=400, detail="Barcode atau kata kunci pencarian produk tidak boleh kosong.")

    # Cari produk di luar row lock sesi agar tidak memblokir scan HP paralel
    scope_filters = [Product.is_active == True]  # noqa: E712
    if session_meta.opname_type == OpnameTypeEnum.BY_CATEGORY and session_meta.target_category_id:
        scope_filters.append(Product.category_id == session_meta.target_category_id)

    product = db.query(Product).filter(
        *scope_filters,
        or_(Product.barcode == raw, Product.sku == raw, Product.code == raw),
    ).first()
    if not product:
        product = db.query(Product).filter(
            *scope_filters,
            or_(Product.name.ilike(f"%{raw}%"), Product.sku.ilike(f"%{raw}%"), Product.code.ilike(f"%{raw}%")),
        ).first()

    if not product:
        raise HTTPException(status_code=404, detail=f"Produk aktif dengan barcode/kode '{raw}' tidak ditemukan atau di luar cakupan KKSO.")

    session = db.query(StockOpnameSession).filter(StockOpnameSession.id == session_id).with_for_update(read=True).first()
    if not session or session.status != OpnameStatusEnum.IN_PROGRESS:
        raise HTTPException(status_code=400, detail="Hanya sesi berstatus IN_PROGRESS yang dapat menambahkan item.")

    op_item = db.query(StockOpnameItem).filter(
        StockOpnameItem.session_id == session.id,
        StockOpnameItem.product_id == product.id
    ).first()

    if not op_item:
        live_raw = db.query(func.coalesce(func.sum(ProductStock.stock_qty), 0)).filter(
            ProductStock.product_id == product.id,
            ProductStock.warehouse_store_id == session.store_id
        ).scalar()
        live_qty = to_decimal(live_raw or 0)
        sales_map, receipts_map = _collect_opname_movements(db, session, product_id=product.id)
        sales_out = sales_map.get(product.id, Decimal("0.000"))
        received_in = receipts_map.get(product.id, Decimal("0.000"))
        cap_qty = max(Decimal("0.000"), live_qty + sales_out - received_in)
        bp_val = float(product.buy_price or 0.0)

        op_item = StockOpnameItem(
            session_id=session.id,
            product_id=product.id,
            captured_system_stock=cap_qty,
            physical_qty_display=0,
            physical_qty_warehouse=0,
            total_physical_qty=0,
            sales_out_qty=sales_out,
            received_in_qty=received_in,
            adjusted_system_stock=live_qty,
            difference_qty=-live_qty,
            buy_price=bp_val,
            difference_amount=float(-live_qty) * bp_val,
            is_counted=False,
            is_warehouse_counted=(session.warehouse_count_status == "COMPLETED"),
            is_display_counted=False,
        )
        db.add(op_item)
        try:
            db.commit()
            db.refresh(op_item)
        except IntegrityError:
            db.rollback()
            op_item = db.query(StockOpnameItem).filter(
                StockOpnameItem.session_id == session.id,
                StockOpnameItem.product_id == product.id
            ).first()
            if not op_item:
                raise

    p = op_item.product
    decoded_op = (unquote(x_opname_operator) if x_opname_operator else "") or "Petugas HP LAN"
    actor_name = f"{current_user.full_name} ({current_user.username})" if current_user else f"[LAN] {decoded_op.strip()[:30]}"
    logger.info(f"[STOCK_OPNAME] Menambahkan produk '{p.name if p else raw}' ke KKSO {session.opname_no} (Aktor: {actor_name})")

    show_cost_item = can_view_cost(current_user) if current_user is not None else False
    hide_sys_stock = current_user is None
    return {
        "message": f"Produk '{p.name}' berhasil ditambahkan ke lembar KKSO.",
        "item": _opname_item_dict(op_item, show_cost=show_cost_item, hide_system_stock=hide_sys_stock)
    }


def _complete_opname_phase(
    session_id: int,
    target_phase: str,
    payload: StockOpnamePhaseCompleteRequest,
    x_opname_token: Optional[str],
    x_opname_operator: Optional[str],
    x_opname_device: Optional[str],
    user_agent: Optional[str],
    current_user: Optional[User],
    db: Session,
    client_ip: str = "unknown",
) -> dict:
    session = db.query(StockOpnameSession).filter(StockOpnameSession.id == session_id).with_for_update().first()
    if not session:
        raise HTTPException(status_code=404, detail="Sesi Stock Opname tidak ditemukan.")
    authenticate_opname_session_access(session, current_user, None, x_opname_token, client_ip=client_ip)
    if session.status != OpnameStatusEnum.IN_PROGRESS:
        raise HTTPException(status_code=400, detail="Hanya sesi berstatus IN_PROGRESS yang dapat menyelesaikan tahap hitung.")

    mode = (payload.uncounted_mode or "reject").strip().lower()
    if mode not in ("reject", "zero", "leave_uncounted"):
        raise HTTPException(status_code=400, detail="Mode penyelesaian tidak valid (gunakan reject, zero, atau leave_uncounted).")
    if mode == "zero" and (current_user is None or not has_permission(current_user, "inventory_opname_count")):
        raise HTTPException(
            status_code=403,
            detail="Mode 'zero' (menolkan sisa produk yang belum dihitung) hanya boleh dijalankan oleh pengguna terautentikasi dengan izin Stock Opname."
        )

    now_time = get_now_wib_naive()
    device_label = _resolve_opname_device(payload.counted_device, x_opname_device, user_agent, current_user)
    actor_name, counter_label = _resolve_opname_actor(current_user, payload.counted_by, x_opname_operator)
    zeroed_count = 0

    if target_phase == "WAREHOUSE":
        if session.warehouse_count_status == "COMPLETED":
            raise HTTPException(status_code=409, detail="Tahap perhitungan lokasi Gudang sudah diselesaikan sebelumnya.")
        uncounted_items = db.query(StockOpnameItem).filter(
            StockOpnameItem.session_id == session.id,
            StockOpnameItem.is_warehouse_counted == False,
        ).order_by(StockOpnameItem.product_id.asc()).with_for_update().all()
        if uncounted_items and mode == "reject":
            raise HTTPException(
                status_code=400,
                detail=f"Masih ada {len(uncounted_items)} produk yang belum dihitung di lokasi Gudang.",
            )
        if mode == "zero":
            for it in uncounted_items:
                it.physical_qty_warehouse = Decimal("0.000")
                it.initial_physical_qty_warehouse = Decimal("0.000")
                it.is_warehouse_counted = True
                it.wh_counted_device = device_label
                it.wh_counted_by = counter_label
                it.counted_device = device_label
                it.counted_by = counter_label
                it.counted_at = it.counted_at or now_time
                zeroed_count += 1
        session.warehouse_count_status = "COMPLETED"
        session.warehouse_completed_at = now_time
        session.warehouse_completed_by = current_user.id if current_user else None
        session.display_count_status = "IN_PROGRESS"
        msg = f"Tahap hitung GUDANG sesi '{session.opname_no}' selesai. Tahap Display sekarang terbuka."
    else:
        if session.warehouse_count_status != "COMPLETED":
            raise HTTPException(status_code=409, detail="Selesaikan perhitungan lokasi Gudang terlebih dahulu sebelum menyelesaikan Display.")
        if session.display_count_status == "COMPLETED":
            raise HTTPException(status_code=409, detail="Tahap perhitungan lokasi Display sudah diselesaikan sebelumnya.")
        uncounted_items = db.query(StockOpnameItem).filter(
            StockOpnameItem.session_id == session.id,
            StockOpnameItem.is_display_counted == False,
        ).order_by(StockOpnameItem.product_id.asc()).with_for_update().all()
        if uncounted_items and mode == "reject":
            raise HTTPException(
                status_code=400,
                detail=f"Masih ada {len(uncounted_items)} produk yang belum dihitung di lokasi Display.",
            )
        if mode == "zero":
            for it in uncounted_items:
                wh_q = to_decimal(it.physical_qty_warehouse or 0)
                init_wh_q = to_decimal(it.initial_physical_qty_warehouse or 0)
                adj_sys_cur = to_decimal(it.adjusted_system_stock or it.captured_system_stock or Decimal("0.000"))
                buy_p = float(it.buy_price or 0.0)
                it.physical_qty_display = Decimal("0.000")
                it.initial_physical_qty_display = Decimal("0.000")
                it.total_physical_qty = wh_q
                it.initial_total_physical_qty = init_wh_q
                diff_q = wh_q - adj_sys_cur
                it.difference_qty = diff_q
                it.difference_amount = float(diff_q) * buy_p
                # Jangan timpa is_warehouse_counted=True bila item dibiarkan uncounted di tahap Gudang
                it.is_display_counted = True
                it.is_counted = bool(it.is_warehouse_counted and it.is_display_counted)
                it.disp_counted_device = device_label
                it.disp_counted_by = counter_label
                it.counted_device = device_label
                it.counted_by = counter_label
                it.counted_at = it.counted_at or now_time
                zeroed_count += 1
        session.display_count_status = "COMPLETED"
        session.display_completed_at = now_time
        session.display_completed_by = current_user.id if current_user else None
        msg = f"Tahap hitung DISPLAY sesi '{session.opname_no}' selesai. Sesi siap masuk Rekonsiliasi & Finalisasi."

    db.commit()
    logger.info(f"[STOCK_OPNAME] {target_phase} completed untuk {session.opname_no} (mode={mode}, zeroed={zeroed_count}, aktor={actor_name})")
    return {
        "message": msg,
        "zeroed_items_count": zeroed_count,
        **_session_phase_fields(session),
    }


@router.post("/opname/{session_id}/complete-warehouse")
def complete_warehouse_opname_phase(
    session_id: int,
    payload: StockOpnamePhaseCompleteRequest = StockOpnamePhaseCompleteRequest(),
    x_opname_token: Optional[str] = Header(None, alias="X-Opname-Token"),
    x_opname_operator: Optional[str] = Header(None, alias="X-Opname-Operator"),
    x_opname_device: Optional[str] = Header(None, alias="X-Opname-Device"),
    user_agent: Optional[str] = Header(None, alias="User-Agent"),
    request: Request = None,
    current_user: Optional[User] = Depends(get_current_user_optional),
    db: Session = Depends(get_db)
):
    return _complete_opname_phase(
        session_id, "WAREHOUSE", payload, x_opname_token, x_opname_operator, x_opname_device, user_agent, current_user, db,
        client_ip=resolve_request_ip(request),
    )


@router.post("/opname/{session_id}/complete-display")
def complete_display_opname_phase(
    session_id: int,
    payload: StockOpnamePhaseCompleteRequest = StockOpnamePhaseCompleteRequest(),
    x_opname_token: Optional[str] = Header(None, alias="X-Opname-Token"),
    x_opname_operator: Optional[str] = Header(None, alias="X-Opname-Operator"),
    x_opname_device: Optional[str] = Header(None, alias="X-Opname-Device"),
    user_agent: Optional[str] = Header(None, alias="User-Agent"),
    request: Request = None,
    current_user: Optional[User] = Depends(get_current_user_optional),
    db: Session = Depends(get_db)
):
    return _complete_opname_phase(
        session_id, "DISPLAY", payload, x_opname_token, x_opname_operator, x_opname_device, user_agent, current_user, db,
        client_ip=resolve_request_ip(request),
    )


@router.post("/opname/{session_id}/lock-draft")
def lock_stock_opname_to_draft(
    session_id: int,
    current_user: User = Depends(require_permission("inventory_opname_count")),
    db: Session = Depends(get_db)
):
    """
    Kunci hitungan fisik awal (Tahap 1) dan alihkan sesi KKSO ke status DRAFT_RECONCILED.
    Hitungan awal disimpan sebagai baseline permanen untuk analisis ketelitian user.
    """
    session = db.query(StockOpnameSession).filter(StockOpnameSession.id == session_id).with_for_update().first()
    if not session:
        raise HTTPException(status_code=404, detail="Sesi Stock Opname tidak ditemukan.")
    _check_store_access(current_user, session.store_id)
    if session.status not in (OpnameStatusEnum.IN_PROGRESS, OpnameStatusEnum.DRAFT_RECONCILED):
        raise HTTPException(status_code=400, detail="Sesi ini tidak dapat dikunci ke status Draft.")
    if _active_opname_phase(session) != "COMPLETED":
        raise HTTPException(
            status_code=400,
            detail="Tahap hitung Gudang dan Display harus diselesaikan terlebih dahulu sebelum masuk Draft Rekonsiliasi.",
        )

    # Simpan snapshot hitungan awal untuk seluruh item
    items = db.query(StockOpnameItem).filter(StockOpnameItem.session_id == session.id).all()
    for it in items:
        if not it.is_revised and it.initial_total_physical_qty == 0 and it.total_physical_qty > 0:
            it.initial_physical_qty_display = it.physical_qty_display
            it.initial_physical_qty_warehouse = it.physical_qty_warehouse
            it.initial_total_physical_qty = it.total_physical_qty

    session.status = OpnameStatusEnum.DRAFT_RECONCILED
    db.commit()

    return {
        "message": f"Sesi KKSO '{session.opname_no}' berhasil dikunci ke Tahap Draft Rekonsiliasi.",
        "status": session.status.value
    }

@router.post("/opname/{session_id}/revisions", response_model=StockOpnameRevisionOut)
def submit_stock_opname_revision(
    session_id: int,
    payload: StockOpnameRevisionCreate,
    x_opname_device: Optional[str] = Header(None, alias="X-Opname-Device"),
    user_agent: Optional[str] = Header(None, alias="User-Agent"),
    current_user: User = Depends(require_permission("inventory_opname_count")),
    db: Session = Depends(get_db)
):
    """
    Menyimpan koreksi hitung ulang atas item selisih pada tahap Draft Rekonsiliasi ke tabel `stock_opname_revisions`.
    """
    session = db.query(StockOpnameSession).filter(StockOpnameSession.id == session_id).with_for_update().first()
    if not session:
        raise HTTPException(status_code=404, detail="Sesi Stock Opname tidak ditemukan.")
    _check_store_access(current_user, session.store_id)
    if session.status not in (OpnameStatusEnum.IN_PROGRESS, OpnameStatusEnum.DRAFT_RECONCILED):
        raise HTTPException(status_code=400, detail="Revisi hanya dapat dilakukan pada sesi aktif / Draft Rekonsiliasi.")

    op_item = db.query(StockOpnameItem).filter(
        StockOpnameItem.session_id == session.id,
        StockOpnameItem.id == payload.item_id
    ).first()
    if not op_item:
        raise HTTPException(status_code=404, detail="Item KKSO tidak ditemukan.")

    p = op_item.product
    buy_price = float(p.buy_price or op_item.buy_price or 0.0) if p else float(op_item.buy_price or 0.0)

    # Sinkronkan saldo buku berjalan sebelum menghitung selisih revisi
    sales_map, receipts_map = _collect_opname_movements(db, session, product_id=op_item.product_id)
    sales_out = sales_map.get(op_item.product_id, Decimal("0.000"))
    received_in = receipts_map.get(op_item.product_id, Decimal("0.000"))
    adj_sys = to_decimal(op_item.captured_system_stock) - sales_out + received_in
    op_item.sales_out_qty = sales_out
    op_item.received_in_qty = received_in
    op_item.adjusted_system_stock = adj_sys

    # Baseline sebelum revisi
    init_disp = to_decimal(op_item.physical_qty_display or 0)
    init_wh = to_decimal(op_item.physical_qty_warehouse or 0)
    init_tot = to_decimal(op_item.total_physical_qty or 0)
    init_var_qty = init_tot - adj_sys
    init_var_amt = float(init_var_qty) * buy_price

    # Data setelah revisi
    rev_disp = max(Decimal("0.000"), to_decimal(payload.revised_display_qty))
    rev_wh = max(Decimal("0.000"), to_decimal(payload.revised_warehouse_qty))
    rev_tot = rev_disp + rev_wh
    rev_var_qty = rev_tot - adj_sys
    rev_var_amt = float(rev_var_qty) * buy_price

    now_time = get_now_wib_naive()
    user_id = current_user.id if current_user else (session.created_by or 1)

    revision = StockOpnameRevision(
        session_id=session.id,
        item_id=op_item.id,
        product_id=op_item.product_id,
        initial_display_qty=init_disp,
        initial_warehouse_qty=init_wh,
        initial_total_qty=init_tot,
        initial_variance_qty=init_var_qty,
        initial_variance_amount=init_var_amt,
        revised_display_qty=rev_disp,
        revised_warehouse_qty=rev_wh,
        revised_total_qty=rev_tot,
        revised_variance_qty=rev_var_qty,
        revised_variance_amount=rev_var_amt,
        revision_reason=payload.revision_reason.strip(),
        revised_by=user_id,
        created_at=now_time
    )
    db.add(revision)

    # Update objek item ke kuantiti hasil revisi terbaru
    if not op_item.is_counted:
        op_item.initial_physical_qty_display = rev_disp
        op_item.initial_physical_qty_warehouse = rev_wh
        op_item.initial_total_physical_qty = rev_tot
    op_item.physical_qty_display = rev_disp
    op_item.physical_qty_warehouse = rev_wh
    op_item.total_physical_qty = rev_tot
    op_item.difference_qty = rev_var_qty
    op_item.difference_amount = rev_var_amt
    op_item.is_counted = True
    op_item.is_warehouse_counted = True
    op_item.is_display_counted = True
    op_item.counted_at = now_time
    rev_dev = _resolve_opname_device(None, x_opname_device, user_agent, current_user)
    rev_by = f"{current_user.full_name} ({current_user.username})"[:100] if current_user else "Supervisor"
    if init_wh != rev_wh or not op_item.wh_counted_by:
        op_item.wh_counted_device = rev_dev
        op_item.wh_counted_by = rev_by
    if init_disp != rev_disp or not op_item.disp_counted_by:
        op_item.disp_counted_device = rev_dev
        op_item.disp_counted_by = rev_by
    op_item.counted_device = rev_dev
    op_item.counted_by = rev_by
    op_item.is_revised = True
    op_item.notes = f"Koreksi: {payload.revision_reason.strip()}"

    db.commit()
    db.refresh(revision)

    return StockOpnameRevisionOut(
        id=revision.id,
        session_id=revision.session_id,
        item_id=revision.item_id,
        product_id=revision.product_id,
        product_name=p.name if p else "-",
        product_barcode=p.barcode if p else "-",
        initial_display_qty=revision.initial_display_qty,
        initial_warehouse_qty=revision.initial_warehouse_qty,
        initial_total_qty=revision.initial_total_qty,
        initial_variance_qty=revision.initial_variance_qty,
        initial_variance_amount=float(revision.initial_variance_amount),
        revised_display_qty=revision.revised_display_qty,
        revised_warehouse_qty=revision.revised_warehouse_qty,
        revised_total_qty=revision.revised_total_qty,
        revised_variance_qty=revision.revised_variance_qty,
        revised_variance_amount=float(revision.revised_variance_amount),
        revision_reason=revision.revision_reason,
        revised_by_name=current_user.full_name if current_user else "Supervisor",
        created_at=revision.created_at
    )

@router.get("/opname/{session_id}/revisions", response_model=List[StockOpnameRevisionOut])
def get_stock_opname_revisions(
    session_id: int,
    current_user: User = Depends(require_permission(["inventory_opname", "inventory_kkso_report"])),
    db: Session = Depends(get_db)
):
    session = db.query(StockOpnameSession).filter(StockOpnameSession.id == session_id).first()
    if not session:
        raise HTTPException(status_code=404, detail="Sesi Stock Opname tidak ditemukan.")
    _check_store_access(current_user, session.store_id)

    revisions = db.query(StockOpnameRevision).options(
        joinedload(StockOpnameRevision.product),
        joinedload(StockOpnameRevision.reviser),
    ).filter(
        StockOpnameRevision.session_id == session_id
    ).order_by(StockOpnameRevision.created_at.desc()).all()

    show_cost = can_view_cost(current_user)
    res = []
    for r in revisions:
        p = r.product
        u = r.reviser
        res.append(StockOpnameRevisionOut(
            id=r.id,
            session_id=r.session_id,
            item_id=r.item_id,
            product_id=r.product_id,
            product_name=p.name if p else "-",
            product_barcode=p.barcode if p else "-",
            initial_display_qty=r.initial_display_qty,
            initial_warehouse_qty=r.initial_warehouse_qty,
            initial_total_qty=r.initial_total_qty,
            initial_variance_qty=r.initial_variance_qty,
            initial_variance_amount=float(r.initial_variance_amount) if show_cost else 0.0,
            revised_display_qty=r.revised_display_qty,
            revised_warehouse_qty=r.revised_warehouse_qty,
            revised_total_qty=r.revised_total_qty,
            revised_variance_qty=r.revised_variance_qty,
            revised_variance_amount=float(r.revised_variance_amount) if show_cost else 0.0,
            revision_reason=r.revision_reason,
            revised_by_name=u.full_name if u else "-",
            created_at=r.created_at
        ))
    return res


@router.get("/opname/{session_id}/reconciliation", response_model=StockOpnameReconciliationOut)
def get_stock_opname_reconciliation(
    session_id: int,
    current_user: User = Depends(require_permission(["inventory_opname", "inventory_kkso_report"])),
    db: Session = Depends(get_db)
):
    session = db.query(StockOpnameSession).options(
        joinedload(StockOpnameSession.store),
        joinedload(StockOpnameSession.rack),
        joinedload(StockOpnameSession.category),
        joinedload(StockOpnameSession.creator),
        joinedload(StockOpnameSession.finalizer),
    ).filter(StockOpnameSession.id == session_id).first()
    if not session:
        raise HTTPException(status_code=404, detail="Sesi Stock Opname tidak ditemukan.")
    _check_store_access(current_user, session.store_id)

    items = db.query(StockOpnameItem).options(
        joinedload(StockOpnameItem.product).joinedload(Product.category),
    ).filter(StockOpnameItem.session_id == session.id).all()
    revisions_list = db.query(StockOpnameRevision).options(
        joinedload(StockOpnameRevision.product),
        joinedload(StockOpnameRevision.reviser),
    ).filter(StockOpnameRevision.session_id == session.id).order_by(StockOpnameRevision.created_at.desc()).all()

    show_cost = can_view_cost(current_user)
    is_closed = session.status in (OpnameStatusEnum.FINALIZED, OpnameStatusEnum.CANCELLED)
    # Jangan menimpa snapshot audit historis pada sesi yang sudah FINALIZED / CANCELLED
    sales_map, receipts_map = ({}, {}) if is_closed else _collect_opname_movements(db, session)

    reconciled_items = []
    total_diff_qty = 0.0
    total_diff_amount = 0.0
    surplus_count = 0
    deficit_count = 0
    matched_count = 0
    counted_count = 0
    initial_matched_count = 0
    revised_count = 0

    for it in items:
        p = it.product
        p_id = it.product_id

        buy_price = float(p.buy_price or it.buy_price or 0.0) if p else float(it.buy_price or 0.0)
        if is_closed:
            sales_out = to_decimal(it.sales_out_qty)
            received_in = to_decimal(it.received_in_qty)
            adjusted_system_stock = to_decimal(it.adjusted_system_stock)
            diff_qty = to_decimal(it.difference_qty)
            diff_amount = float(it.difference_amount or 0.0)
        else:
            sales_out = sales_map.get(p_id, Decimal("0.000"))
            received_in = receipts_map.get(p_id, Decimal("0.000"))

            cap_stock = to_decimal(it.captured_system_stock)
            adjusted_system_stock = cap_stock - sales_out + received_in
            tot_phys = to_decimal(it.total_physical_qty)
            diff_qty = tot_phys - adjusted_system_stock
            diff_amount = float(diff_qty) * buy_price

        # Baseline check untuk analisis ketelitian awal
        if it.is_counted:
            init_tot = to_decimal(it.initial_total_physical_qty)
            if (init_tot - adjusted_system_stock) == 0:
                initial_matched_count += 1

        if it.is_revised:
            revised_count += 1

        if it.is_counted:
            counted_count += 1
            if diff_qty > 0:
                surplus_count += 1
            elif diff_qty < 0:
                deficit_count += 1
            else:
                matched_count += 1

            total_diff_qty += float(diff_qty)
            total_diff_amount += diff_amount

        reconciled_items.append(StockOpnameItemOut(
            id=it.id,
            session_id=it.session_id,
            product_id=it.product_id,
            product_name=p.name if p else "-",
            product_sku=p.sku if p else "-",
            product_barcode=p.barcode if p else "-",
            category_name=p.category.name if p and p.category else "-",
            unit=p.unit or "PCS" if p else "PCS",
            captured_system_stock=it.captured_system_stock,
            initial_physical_qty_display=it.initial_physical_qty_display if it.is_counted else it.physical_qty_display,
            initial_physical_qty_warehouse=it.initial_physical_qty_warehouse if it.is_counted else it.physical_qty_warehouse,
            initial_total_physical_qty=it.initial_total_physical_qty if it.is_counted else it.total_physical_qty,
            physical_qty_display=it.physical_qty_display,
            physical_qty_warehouse=it.physical_qty_warehouse,
            total_physical_qty=it.total_physical_qty,
            sales_out_qty=sales_out,
            received_in_qty=received_in,
            adjusted_system_stock=adjusted_system_stock,
            difference_qty=diff_qty,
            buy_price=buy_price if show_cost else 0.0,
            difference_amount=diff_amount if show_cost else 0.0,
            is_counted=it.is_counted,
            is_warehouse_counted=bool(getattr(it, "is_warehouse_counted", False)),
            is_display_counted=bool(getattr(it, "is_display_counted", False)),
            is_revised=it.is_revised,
            counted_at=it.counted_at,
            counted_device=it.counted_device,
            counted_by=it.counted_by,
            wh_counted_device=getattr(it, "wh_counted_device", None),
            wh_counted_by=getattr(it, "wh_counted_by", None),
            disp_counted_device=getattr(it, "disp_counted_device", None),
            disp_counted_by=getattr(it, "disp_counted_by", None),
            notes=it.notes
        ))

    tot_items_cnt = len(items)
    accuracy_pct = (initial_matched_count / tot_items_cnt * 100.0) if tot_items_cnt > 0 else 100.0

    summary = {
        "total_items": tot_items_cnt,
        "counted_items": counted_count,
        "uncounted_items": tot_items_cnt - counted_count,
        "matched_items": matched_count,
        "surplus_items": surplus_count,
        "deficit_items": deficit_count,
        "net_difference_qty": total_diff_qty,
        "net_difference_amount": total_diff_amount if show_cost else 0.0
    }

    accuracy_analysis = {
        "first_count_accuracy_pct": round(accuracy_pct, 1),
        "initial_matched_items": initial_matched_count,
        "revised_items_count": revised_count,
        "total_revisions_logged": len(revisions_list)
    }

    rev_outs = []
    for r in revisions_list:
        rp = r.product
        ru = r.reviser
        rev_outs.append(StockOpnameRevisionOut(
            id=r.id,
            session_id=r.session_id,
            item_id=r.item_id,
            product_id=r.product_id,
            product_name=rp.name if rp else "-",
            product_barcode=rp.barcode if rp else "-",
            initial_display_qty=r.initial_display_qty,
            initial_warehouse_qty=r.initial_warehouse_qty,
            initial_total_qty=r.initial_total_qty,
            initial_variance_qty=r.initial_variance_qty,
            initial_variance_amount=float(r.initial_variance_amount) if show_cost else 0.0,
            revised_display_qty=r.revised_display_qty,
            revised_warehouse_qty=r.revised_warehouse_qty,
            revised_total_qty=r.revised_total_qty,
            revised_variance_qty=r.revised_variance_qty,
            revised_variance_amount=float(r.revised_variance_amount) if show_cost else 0.0,
            revision_reason=r.revision_reason,
            revised_by_name=ru.full_name if ru else "-",
            created_at=r.created_at
        ))

    src_pairs = []
    for it in items:
        if it.is_counted or getattr(it, "is_warehouse_counted", False) or getattr(it, "is_display_counted", False):
            if getattr(it, "wh_counted_device", None) or getattr(it, "wh_counted_by", None):
                src_pairs.append((it.wh_counted_device, it.wh_counted_by))
            if getattr(it, "disp_counted_device", None) or getattr(it, "disp_counted_by", None):
                src_pairs.append((it.disp_counted_device, it.disp_counted_by))
            if it.counted_device or it.counted_by:
                src_pairs.append((it.counted_device, it.counted_by))
    devs_str, ops_str = _summarize_opname_sources(src_pairs)
    session_out = StockOpnameSessionOut(
        id=session.id,
        opname_no=session.opname_no,
        store_id=session.store_id,
        store_name=session.store.name if session.store else "-",
        opname_type=session.opname_type.value,
        **_session_scope_fields(session),
        status=session.status.value,
        **_session_phase_fields(session),
        start_time=session.start_time,
        end_time=session.end_time,
        notes=session.notes,
        created_by_name=session.creator.full_name if session.creator else "-",
        finalized_by_name=session.finalizer.full_name if session.finalizer else None,
        counting_devices=devs_str,
        counting_operators=ops_str,
        total_items=len(items),
        counted_items=counted_count,
        total_diff_qty=total_diff_qty,
        total_diff_amount=total_diff_amount if show_cost else 0.0,
        created_at=session.created_at
    )

    return StockOpnameReconciliationOut(
        session=session_out,
        items=reconciled_items,
        summary=summary,
        revisions=rev_outs,
        accuracy_analysis=accuracy_analysis
    )

@router.post("/opname/{session_id}/finalize")
def finalize_stock_opname_session(
    session_id: int,
    payload: StockOpnameFinalizeRequest,
    current_user: User = Depends(require_permission("inventory_opname_finalize")),
    db: Session = Depends(get_db)
):
    session = db.query(StockOpnameSession).filter(StockOpnameSession.id == session_id).with_for_update().first()
    if not session:
        raise HTTPException(status_code=404, detail="Sesi Stock Opname tidak ditemukan.")
    _check_store_access(current_user, session.store_id)
    if session.status not in (OpnameStatusEnum.IN_PROGRESS, OpnameStatusEnum.DRAFT_RECONCILED):
        raise HTTPException(status_code=400, detail="Hanya sesi berstatus IN_PROGRESS atau DRAFT_RECONCILED yang dapat difinalisasi.")
    if _active_opname_phase(session) != "COMPLETED":
        raise HTTPException(
            status_code=400,
            detail="Tahap hitung Gudang dan Display harus diselesaikan terlebih dahulu sebelum finalisasi KKSO.",
        )

    # CONC-002: Deterministic canonical lock ordering (product_id ASC) to eliminate deadlock cycles with POS checkout
    # and eager load product to eliminate N+1 queries during reconciliation
    items = db.query(StockOpnameItem).options(
        joinedload(StockOpnameItem.product)
    ).filter(
        StockOpnameItem.session_id == session.id
    ).order_by(StockOpnameItem.product_id.asc()).all()
    uncounted = [it for it in items if not it.is_counted]
    partial_mode = bool(getattr(payload, "partial_counted_only", False))
    if not partial_mode and uncounted:
        raise HTTPException(
            status_code=400,
            detail=f"Terdapat {len(uncounted)} produk yang belum dihitung fisik. Harap lengkapi perhitungan seluruh item terlebih dahulu sebelum finalisasi."
        )
    if partial_mode and not any(it.is_counted for it in items):
        raise HTTPException(
            status_code=400,
            detail="Minimal 1 produk harus sudah dihitung fisik sebelum finalisasi parsial."
        )

    # Hitung mutasi keluar & masuk stok yang relevan selama KKSO berjalan
    sales_map, receipts_map = _collect_opname_movements(db, session)
    item_pids = sorted({it.product_id for it in items})
    avg_cost_map = {}
    for i in range(0, len(item_pids), 500):
        for r in db.query(ProductAvgCost.product_id, ProductAvgCost.avg_cost).filter(
            ProductAvgCost.store_id == session.store_id,
            ProductAvgCost.product_id.in_(item_pids[i:i + 500]),
        ).all():
            if r[1] and float(r[1]) > 0:
                avg_cost_map[r[0]] = float(r[1])

    adjusted_count = 0
    now_time = get_now_wib_naive()
    abs_total_diff = Decimal("0.00")
    reconciled_items = []

    for it in items:
        p_id = it.product_id
        sales_out = sales_map.get(p_id, Decimal("0.000"))
        received_in = receipts_map.get(p_id, Decimal("0.000"))

        # Saldo buku terhitung = captured - sales_out + received_in
        cap_stock = to_decimal(it.captured_system_stock)
        adjusted_system = cap_stock - sales_out + received_in
        it.sales_out_qty = sales_out
        it.received_in_qty = received_in
        it.adjusted_system_stock = adjusted_system

        if partial_mode and not it.is_counted:
            it.difference_qty = Decimal("0.000")
            it.difference_amount = 0.0
            continue

        tot_phys = to_decimal(it.total_physical_qty)
        diff_qty = tot_phys - adjusted_system
        fallback_bp = float(it.product.buy_price or it.buy_price or 0.0) if it.product else float(it.buy_price or 0.0)
        item_buy_price = avg_cost_map.get(p_id) or fallback_bp
        diff_amount = float(diff_qty) * item_buy_price

        it.difference_qty = diff_qty
        it.difference_amount = diff_amount
        abs_total_diff += abs(Decimal(str(diff_amount)))
        reconciled_items.append((it, diff_qty, p_id, item_buy_price))

    # Ambang batas pengendalian internal untuk selisih varian tinggi (> Rp 10 Juta)
    MAX_UNCONFIRMED_VARIANCE_AMT = Decimal("10000000.00")
    user_role = (current_user.role.name if getattr(current_user, "role", None) else "").lower()
    is_manager_actor = user_role in ("admin", "supervisor") or bool(getattr(getattr(current_user, "role", None), "is_manager", False))
    if abs_total_diff > MAX_UNCONFIRMED_VARIANCE_AMT and not is_manager_actor:
        sup_u = (getattr(payload, "supervisor_username", None) or "").strip()
        sup_p = getattr(payload, "supervisor_password", None) or ""
        if not sup_u or not sup_p:
            raise HTTPException(
                status_code=400,
                detail=f"Total nilai selisih opname (Rp {int(abs_total_diff):,}) melebihi ambang batas pengendalian internal (Rp 10.000.000). Otorisasi kredensial supervisor diperlukan untuk finalisasi."
            )
        from app.routers.auth_router import authenticate_supervisor_user
        sup_user = authenticate_supervisor_user(
            db, sup_u, sup_p, required_permission="inventory_opname_finalize",
            target_store_id=session.store_id, allow_manager_role=True, require_manager=True,
        )
        if sup_user.id == current_user.id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Persetujuan ganda ditolak: Anda tidak dapat menyetujui selisih opname Anda sendiri!"
            )
        sup_tag = f"[ApprovedHighVar:{sup_user.username}]"
        session.notes = f"{session.notes or ''} {sup_tag}".strip()

    # Pre-fetch & lock ProductStock -> ProductAvgCost -> DailyStockBalance in deterministic canonical order (INV-004)
    diff_pids = sorted({p_id for it, diff_qty, p_id, _bp in reconciled_items if diff_qty != 0})
    stock_rows_by_pid = {}
    pac_cache = {}
    dsb_by_pid = {}
    if diff_pids:
        for i in range(0, len(diff_pids), 500):
            batch_pids = diff_pids[i:i + 500]
            all_diff_stocks = db.query(ProductStock).filter(
                ProductStock.product_id.in_(batch_pids),
                ProductStock.warehouse_store_id == session.store_id
            ).order_by(ProductStock.product_id.asc(), ProductStock.id.asc()).with_for_update().all()
            for s in all_diff_stocks:
                stock_rows_by_pid.setdefault(s.product_id, []).append(s)

        pac_cache = prefetch_avg_costs(
            db=db,
            store_id=session.store_id,
            product_ids=diff_pids,
            for_update=True,
            products_map={it.product_id: it.product for it, dq, _pid, _bp in reconciled_items if dq != 0 and it.product},
            stock_totals={
                pid: sum((to_decimal(r.stock_qty or 0) for r in stock_rows_by_pid.get(pid, [])), Decimal("0.000"))
                for pid in diff_pids
            },
        )

        opname_date = now_time.date()
        for i in range(0, len(diff_pids), 500):
            for row in db.query(DailyStockBalance).filter(
                DailyStockBalance.store_id == session.store_id,
                DailyStockBalance.product_id.in_(diff_pids[i:i + 500]),
                DailyStockBalance.balance_date == opname_date,
            ).order_by(DailyStockBalance.product_id.asc()).with_for_update().all():
                dsb_by_pid[row.product_id] = row

    for it, diff_qty, p_id, item_buy_price in reconciled_items:
        # Jika ada selisih, posting penyesuaian stok toko
        if diff_qty != 0:
            stock_rows = stock_rows_by_pid.get(p_id, [])

            old_total = sum((to_decimal(r.stock_qty) or Decimal("0.000")) for r in stock_rows)
            # Cegah saldo stok negatif; catat selisih murni vs penyesuaian efektif
            actual_diff = diff_qty if (old_total + diff_qty) >= Decimal("0.000") else -old_total
            unadjusted_shortage = abs(diff_qty) - abs(actual_diff)
            if unadjusted_shortage > Decimal("0.000"):
                it.notes = f"{it.notes or ''} [Peringatan: Selisih kekurangan fisik melebihi saldo sistem sebesar {unadjusted_shortage} unit]".strip()
            new_total = old_total + actual_diff

            # Update moving average costing persediaan dari cache terkunci sebelum mutasi ProductStock
            if actual_diff > 0:
                pac_obj = pac_cache.get(p_id)
                opname_cost = (
                    quantize_cost(pac_obj.avg_cost)
                    if (pac_obj and pac_obj.avg_cost and pac_obj.avg_cost > Decimal("0"))
                    else Decimal(str(item_buy_price))
                )
                receive_cost(db, session.store_id, p_id, actual_diff, opname_cost, pac_cache=pac_cache)
            elif actual_diff < 0:
                opname_cost = relieve_cost(db, session.store_id, p_id, abs(actual_diff), pac_cache=pac_cache)
                if opname_cost <= Decimal("0"):
                    opname_cost = Decimal(str(item_buy_price))
            else:
                opname_cost = Decimal("0")

            unit_str = (it.product.unit if it.product and it.product.unit else "PCS").upper().strip()
            _apply_stock_rows_total(
                db, session.store_id, p_id, stock_rows, old_total, new_total,
                default_rack_id=session.target_rack_id,
                target_display=it.physical_qty_display,
                target_warehouse=it.physical_qty_warehouse,
                is_discrete=(unit_str not in DECIMAL_UNITS),
            )

            # Sinkronkan difference_amount ke nilai selisih stok efektif agar GL cocok dengan kartu stok
            it.difference_amount = float(quantize_money(actual_diff * opname_cost)) if actual_diff != 0 else 0.0

            # Catat mutasi audit STOCK_OPNAME
            mov_no = f"SO-{session.opname_no}-{p_id}-{now_time.strftime('%H%M%S%f')[:8]}-{uuid.uuid4().hex[:4].upper()}"[:50]
            movement = StockMovement(
                movement_no=mov_no,
                product_id=p_id,
                to_store_id=session.store_id,
                to_rack_id=session.target_rack_id,
                qty=actual_diff,
                unit_cost=opname_cost,
                movement_type=MovementTypeEnum.STOCK_OPNAME,
                reference_no=session.opname_no,
                notes=f"KKSO {session.opname_no}: Fisik={it.total_physical_qty}, Sistem={it.adjusted_system_stock}, Selisih={actual_diff}" + (f" (Kekurangan tak terserap: {unadjusted_shortage})" if unadjusted_shortage > Decimal("0.000") else ""),
                created_by=current_user.id if current_user else (session.created_by or 1),
                created_at=now_time
            )
            db.add(movement)
            _sync_daily_stock_balance_after_opname(
                db, session.store_id, p_id, actual_diff, opname_cost, now_time, dsb_cache=dsb_by_pid
            )
            adjusted_count += 1

    session.status = OpnameStatusEnum.FINALIZED
    session.end_time = now_time
    session.finalized_by = current_user.id if current_user else (session.created_by or 1)
    if payload.notes:
        session.notes = f"{session.notes or ''} | Finalisasi: {payload.notes}".strip(" | ")

    # Auto-Journaling GL Hook (Double-Entry Engine: Beban Selisih D / Persediaan K atau sebaliknya)
    total_deficit_amt = Decimal("0.00")
    total_surplus_amt = Decimal("0.00")
    for it in items:
        diff_val = Decimal(str(it.difference_amount or 0.0))
        if diff_val < Decimal("0.00"):
            total_deficit_amt += abs(diff_val)
        elif diff_val > Decimal("0.00"):
            total_surplus_amt += diff_val

    if total_deficit_amt > Decimal("0.00") or total_surplus_amt > Decimal("0.00"):
        try:
            post_from_stock_opname(
                db=db,
                session_opname=session,
                diff_amount=total_surplus_amt - total_deficit_amt,
                user_id=current_user.id if current_user else (session.created_by or 1),
                deficit_amount=total_deficit_amt,
                surplus_amount=total_surplus_amt
            )
        except ValueError as ve:
            db.rollback()
            raise HTTPException(status_code=400, detail=str(ve))

    from app.utils.audit import record_audit_log
    record_audit_log(
        db, current_user, "STOCK_OPNAME_FINALIZE", "stock_opname", session.id,
        f"Finalisasi KKSO {session.opname_no}: {adjusted_count} item disesuaikan (surplus={total_surplus_amt}, deficit={total_deficit_amt})",
        store_id=session.store_id,
    )
    db.commit()

    return {
        "message": f"Sesi Stock Opname {session.opname_no} berhasil difinalisasi dan saldo stok toko telah disesuaikan.",
        "opname_no": session.opname_no,
        "adjusted_items_count": adjusted_count
    }

@router.post("/opname/{session_id}/cancel")
def cancel_stock_opname_session(
    session_id: int,
    current_user: User = Depends(require_permission("inventory_opname_cancel")),
    db: Session = Depends(get_db)
):
    session = db.query(StockOpnameSession).filter(StockOpnameSession.id == session_id).with_for_update().first()
    if not session:
        raise HTTPException(status_code=404, detail="Sesi Stock Opname tidak ditemukan.")
    _check_store_access(current_user, session.store_id)
    if session.status not in (OpnameStatusEnum.IN_PROGRESS, OpnameStatusEnum.DRAFT_RECONCILED):
        raise HTTPException(status_code=400, detail="Hanya sesi berstatus IN_PROGRESS atau DRAFT_RECONCILED yang dapat dibatalkan.")

    session.status = OpnameStatusEnum.CANCELLED
    session.end_time = get_now_wib_naive()
    from app.utils.audit import record_audit_log
    record_audit_log(
        db, current_user, "STOCK_OPNAME_CANCEL", "stock_opname", session.id,
        f"Sesi KKSO {session.opname_no} dibatalkan",
        store_id=session.store_id,
    )
    db.commit()

    return {"message": f"Sesi Stock Opname {session.opname_no} telah dibatalkan."}

# --- 4. LEGACY STOCK OPNAME / PENYESUAIAN FISIK SATUAN ---
@router.post("/stock-opname")
def stock_opname(
    payload: StockOpnameRequest,
    current_user: User = Depends(require_permission("inventory_opname_finalize")),
    db: Session = Depends(get_db)
):
    _check_store_access(current_user, payload.store_id)
    store = db.query(WarehouseStore).filter(WarehouseStore.id == payload.store_id).first()
    if not store:
        raise HTTPException(status_code=404, detail="Toko/Gudang tidak ditemukan")
    prod = db.query(Product).filter(Product.id == payload.product_id).first()
    if not prod:
        raise HTTPException(status_code=404, detail="Produk tidak ditemukan")
    if payload.rack_id is not None:
        rack_ok = db.query(RackShelf.id).filter(
            RackShelf.id == payload.rack_id,
            RackShelf.warehouse_store_id == payload.store_id,
        ).first()
        if not rack_ok:
            raise HTTPException(status_code=400, detail="Rak tidak ditemukan atau bukan milik cabang toko ini.")

    # CONC-005: Cegah penyesuaian stok manual jika ada sesi KKSO aktif untuk toko ini
    active_so = db.query(StockOpnameSession).filter(
        StockOpnameSession.store_id == payload.store_id,
        StockOpnameSession.status.in_([OpnameStatusEnum.IN_PROGRESS, OpnameStatusEnum.DRAFT_RECONCILED])
    ).with_for_update().first()
    if active_so:
        raise HTTPException(
            status_code=400,
            detail=f"Toko sedang memiliki sesi Stock Opname aktif ({active_so.opname_no}). Penyesuaian fisik satuan manual diblokir untuk menjaga integritas KKSO."
        )

    # Jika rack_id eksplisit diberikan, kunci baris rak tersebut saja; bila None, sesuaikan total seluruh baris stok toko
    stk_q = db.query(ProductStock).filter(
        ProductStock.product_id == payload.product_id,
        ProductStock.warehouse_store_id == payload.store_id,
    )
    if payload.rack_id is not None:
        stk_q = stk_q.filter(ProductStock.rack_shelf_id == payload.rack_id)
    stock_rows = stk_q.order_by(ProductStock.id.asc()).with_for_update().all()

    old_qty = sum((to_decimal(r.stock_qty) or Decimal("0.000")) for r in stock_rows)
    act_dec = to_decimal(payload.actual_qty)
    diff_qty = act_dec - old_qty

    # Update moving average costing persediaan sebelum mutasi ProductStock
    if diff_qty > 0:
        opname_cost = get_avg_cost(db, payload.store_id, prod.id)
        if opname_cost <= Decimal("0"):
            opname_cost = Decimal(str(prod.buy_price or 0.0))
        receive_cost(db, payload.store_id, prod.id, diff_qty, opname_cost)
    elif diff_qty < 0:
        opname_cost = relieve_cost(db, payload.store_id, prod.id, abs(diff_qty))
        if opname_cost <= Decimal("0"):
            opname_cost = Decimal(str(prod.buy_price or 0.0))
    else:
        opname_cost = get_avg_cost(db, payload.store_id, prod.id)
        if opname_cost <= Decimal("0"):
            opname_cost = Decimal(str(prod.buy_price or 0.0))

    unit_str = (prod.unit or "PCS").upper().strip()
    _apply_stock_rows_total(
        db, payload.store_id, payload.product_id, stock_rows, old_qty, act_dec,
        default_rack_id=payload.rack_id,
        is_discrete=(unit_str not in DECIMAL_UNITS),
    )

    # Log Movement - Audit Ledger Invariant
    now_time = get_now_wib_naive()
    mov_no = f"SO-{now_time.strftime('%Y%m%d%H%M%S%f')[:17]}-{prod.id}-{uuid.uuid4().hex[:6].upper()}"
    movement = StockMovement(
        movement_no=mov_no,
        product_id=prod.id,
        to_store_id=payload.store_id,
        to_rack_id=payload.rack_id,
        qty=diff_qty,
        unit_cost=opname_cost,
        movement_type=MovementTypeEnum.STOCK_OPNAME,
        reference_no=mov_no,
        notes=f"Stock Opname: Sistem={old_qty}, Fisik={payload.actual_qty}, Selisih={diff_qty}. Catatan: {payload.notes}",
        created_by=current_user.id
    )
    db.add(movement)
    _sync_daily_stock_balance_after_opname(db, payload.store_id, prod.id, diff_qty, opname_cost, now_time)

    # ⚡ S2: Auto-Journaling GL Hook untuk Penyesuaian Fisik Satuan
    diff_amount = quantize_money(Decimal(str(diff_qty)) * opname_cost)
    if diff_amount != Decimal("0.00"):
        try:
            post_from_single_stock_opname(
                db=db,
                store_id=payload.store_id,
                diff_amount=diff_amount,
                reference_no=mov_no,
                user_id=current_user.id if current_user else 1,
                product_name=prod.name
            )
        except ValueError as ve:
            db.rollback()
            raise HTTPException(status_code=400, detail=str(ve))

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
    limit: int = Query(50, ge=1, le=500),
    current_user: User = Depends(require_permission(["report_stock_card", "report_movement_summary", "inventory_opname", "inventory_recalculation"])),
    db: Session = Depends(get_db)
):
    store_id = resolve_scoped_store_id(
        current_user,
        store_id,
        "Akses ditolak: Anda hanya dapat melihat mutasi stok cabang Anda sendiri.",
    )
    if movement_type:
        try:
            movement_type = MovementTypeEnum(movement_type.strip().upper())
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=f"Tipe mutasi stok '{movement_type}' tidak valid.") from exc
    if store_id and not product_id and not movement_type:
        # ⚡ OPT-001: 2-step indexed ID lookup (idx_mov_from_store_created & idx_mov_to_store_created)
        # Menghindari full table scan 557k baris (mempercepat eksekusi dari ~800ms menjadi ~1ms)
        from_ids = [r[0] for r in db.query(StockMovement.id).filter(StockMovement.from_store_id == store_id).order_by(StockMovement.created_at.desc()).limit(limit).all()]
        to_ids = [r[0] for r in db.query(StockMovement.id).filter(StockMovement.to_store_id == store_id).order_by(StockMovement.created_at.desc()).limit(limit).all()]
        target_ids = list(set(from_ids + to_ids))
        if not target_ids:
            return []
        query = db.query(StockMovement).filter(StockMovement.id.in_(target_ids))
    else:
        query = db.query(StockMovement)
        if product_id:
            query = query.filter(StockMovement.product_id == product_id)
        if store_id:
            query = query.filter(
                or_(StockMovement.from_store_id == store_id, StockMovement.to_store_id == store_id)
            )
    if movement_type:
        query = query.filter(StockMovement.movement_type == movement_type)
    # APP-006: Eager load product and user to eliminate 2N lazy loading queries
    movements = query.options(
        joinedload(StockMovement.product),
        joinedload(StockMovement.user)
    ).order_by(StockMovement.created_at.desc()).limit(limit).all()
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
def query_low_stock_rows(
    db: Session,
    store_ids: Optional[list[int]] = None,
    limit: Optional[int] = None,
) -> list[dict]:
    """Query agregasi stok kritis tunggal untuk REST API dan Telegram Bot."""
    from app.models import Category

    if store_ids is not None and len(store_ids) == 0:
        return []

    join_cond = (ProductStock.product_id == Product.id)
    if store_ids:
        if len(store_ids) == 1:
            join_cond = and_(join_cond, ProductStock.warehouse_store_id == store_ids[0])
        else:
            join_cond = and_(join_cond, ProductStock.warehouse_store_id.in_(store_ids))

    tot_stock_expr = func.coalesce(func.sum(ProductStock.stock_qty), 0)
    q = db.query(
        Product.id,
        Product.sku,
        Product.barcode,
        Product.name,
        Product.unit,
        Product.min_warehouse_stock,
        Category.name.label("category_name"),
        tot_stock_expr.label("total_stock")
    ).outerjoin(Category, Category.id == Product.category_id)\
     .outerjoin(ProductStock, join_cond)\
     .filter(Product.is_active == True)\
     .group_by(
         Product.id, Product.sku, Product.barcode, Product.name,
         Product.unit, Product.min_warehouse_stock, Category.name
     )\
     .having(tot_stock_expr <= func.coalesce(Product.min_warehouse_stock, 5))\
     .order_by(
         case((func.count(ProductStock.id) > 0, 0), else_=1).asc(),
         tot_stock_expr.asc(),
         Product.id.asc(),
     )

    if limit is not None:
        q = q.limit(limit)

    alerts = []
    for r in q.all():
        total_stock = float(r.total_stock or 0.0)
        min_stock = float(r.min_warehouse_stock if r.min_warehouse_stock is not None else 5)
        alerts.append({
            "product_id": r.id,
            "sku": r.sku,
            "barcode": r.barcode,
            "name": r.name,
            "unit": r.unit or "pcs",
            "category": r.category_name or "-",
            "total_stock": total_stock,
            "min_stock": min_stock,
            "need_purchase_from_supplier": True
        })
    return alerts


@router.get("/low-stock-alerts")
def get_low_stock_alerts(
    store_id: Optional[int] = None,
    count_only: bool = False,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    store_id = resolve_scoped_store_id(
        current_user,
        store_id,
        "Akses ditolak: Anda hanya dapat melihat peringatan stok cabang Anda sendiri.",
    )
    if count_only:
        join_cond = (ProductStock.product_id == Product.id)
        if store_id:
            join_cond = and_(join_cond, ProductStock.warehouse_store_id == store_id)
        tot_stock_expr = func.coalesce(func.sum(ProductStock.stock_qty), 0)
        # Ringkas & cepat (50ms): subquery count untuk banner peringatan UI desktop
        subq = db.query(
            Product.id
        ).outerjoin(ProductStock, join_cond)\
         .filter(Product.is_active == True)\
         .group_by(Product.id, Product.min_warehouse_stock)\
         .having(tot_stock_expr <= func.coalesce(Product.min_warehouse_stock, 5))\
         .subquery()
        cnt = db.query(func.count()).select_from(subq).scalar() or 0
        return {"count": int(cnt)}

    alerts = query_low_stock_rows(db, store_ids=[store_id] if store_id else None)
    # Pertahankan format output lama (tanpa field ekstra yang tak diminta jika tak perlu, atau aman)
    for row in alerts:
        row.pop("unit", None)
    return alerts

class ImageDecodePayload(BaseModel):
    image_base64: str


MAX_DECODE_IMAGE_BASE64_CHARS = 5_000_000


def _extract_barcode_from_candidates(bd, clahe_obj, img) -> Optional[str]:
    """Decode barcode 1D across scales, 4 orientations, CLAHE, & ROI crop upscaling."""
    import cv2

    def _first_valid(ok, decoded_info):
        if ok and decoded_info:
            for code_str in decoded_info:
                if code_str and str(code_str).strip():
                    return str(code_str).strip()
        return None

    h0, w0 = img.shape[:2]
    max0 = max(h0, w0)
    scales = [img]
    for target_max in (900, 560, 360, 240):
        if max0 > target_max * 1.15:
            r = target_max / float(max0)
            scales.append(cv2.resize(img, (max(1, int(w0 * r)), max(1, int(h0 * r))), interpolation=cv2.INTER_AREA))

    def _rotations(src):
        return (
            src,
            cv2.rotate(src, cv2.ROTATE_90_CLOCKWISE),
            cv2.rotate(src, cv2.ROTATE_90_COUNTERCLOCKWISE),
            cv2.rotate(src, cv2.ROTATE_180),
        )

    # Pass 1: Fast multi-scale x 4 rotations (handles close-up & medium barcodes ~26-80ms)
    for base in scales:
        for cand_img in _rotations(base):
            ok, decoded_info, _, _ = bd.detectAndDecodeWithType(cand_img)
            hit = _first_valid(ok, decoded_info)
            if hit:
                return hit

    # Pass 2: CLAHE contrast + ROI detect/crop/upscale/sharpen for small, blurry, or curved barcodes
    for base in scales[:2]:
        for cand_img in _rotations(base):
            gray = cv2.cvtColor(cand_img, cv2.COLOR_BGR2GRAY) if len(cand_img.shape) == 3 else cand_img
            clahe = clahe_obj.apply(gray)
            ok_c, info_c, _, _ = bd.detectAndDecodeWithType(clahe)
            hit = _first_valid(ok_c, info_c)
            if hit:
                return hit

            det_ok, pts = bd.detect(cand_img)
            if not det_ok or pts is None or len(pts) == 0:
                det_ok, pts = bd.detect(clahe)
            if not det_ok or pts is None or len(pts) == 0:
                continue

            ih, iw = clahe.shape[:2]
            for box in pts[:4]:
                xs = [int(p[0]) for p in box]
                ys = [int(p[1]) for p in box]
                x1, x2 = max(0, min(xs) - 24), min(iw, max(xs) + 24)
                y1, y2 = max(0, min(ys) - 24), min(ih, max(ys) + 24)
                if x2 <= x1 or y2 <= y1:
                    continue
                roi = clahe[y1:y2, x1:x2]
                up = cv2.resize(roi, None, fx=2.0, fy=2.0, interpolation=cv2.INTER_CUBIC)
                sharp = cv2.addWeighted(up, 1.8, cv2.GaussianBlur(up, (0, 0), 2), -0.8, 0)
                blur = cv2.GaussianBlur(roi, (3, 3), 0)
                for variant in (up, sharp, blur):
                    ok_r, info_r, _, _ = bd.detectAndDecodeWithType(variant)
                    hit = _first_valid(ok_r, info_r)
                    if hit:
                        return hit
    return None


def decode_code_from_base64_image(image_base64: str) -> Optional[str]:
    """Decode QR Code atau 1D barcode dari data URL/base64 gambar secara offline memakai OpenCV."""
    import base64
    raw = (image_base64 or "").strip()
    if "," in raw and raw.lower().startswith("data:"):
        raw = raw.split(",", 1)[1]
    if not raw or len(raw) > MAX_DECODE_IMAGE_BASE64_CHARS:
        return None
    try:
        img_bytes = base64.b64decode(raw, validate=False)
        import cv2
        import numpy as np
        arr = np.frombuffer(img_bytes, dtype=np.uint8)
        img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
        if img is None:
            return None
        val, _, _ = cv2.QRCodeDetector().detectAndDecode(img)
        if val and val.strip():
            return val.strip()
        if hasattr(cv2, "barcode") and hasattr(cv2.barcode, "BarcodeDetector"):
            bd = cv2.barcode.BarcodeDetector()
            clahe_obj = cv2.createCLAHE(clipLimit=2.5, tileGridSize=(8, 8))
            return _extract_barcode_from_candidates(bd, clahe_obj, img)
        return None
    except Exception:
        return None


@router.post("/opname/{session_id}/decode-image")
def decode_opname_barcode_image(
    session_id: int,
    payload: ImageDecodePayload,
    x_opname_token: Optional[str] = Header(None, alias="X-Opname-Token"),
    request: Request = None,
    current_user: Optional[User] = Depends(get_current_user_optional),
    db: Session = Depends(get_db)
):
    session = db.query(StockOpnameSession).filter(StockOpnameSession.id == session_id).first()
    if not session:
        raise HTTPException(status_code=404, detail="Sesi Stock Opname tidak ditemukan.")
    authenticate_opname_session_access(session, current_user, None, x_opname_token, client_ip=resolve_request_ip(request))
    if len((payload.image_base64 or "").strip()) > MAX_DECODE_IMAGE_BASE64_CHARS:
        raise HTTPException(status_code=413, detail="Ukuran gambar terlalu besar (maksimal ~3.5 MB).")
    code = decode_code_from_base64_image(payload.image_base64)
    return {"code": code}


# --- 6. MOBILE WEB STOCK OPNAME & LAN NETWORK DISCOVERY ---
@router.get("/mobile/opname", response_class=HTMLResponse)
def get_mobile_opname_page():
    template_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), "templates", "mobile_opname.html")
    if os.path.exists(template_path):
        with open(template_path, "r", encoding="utf-8") as f:
            return HTMLResponse(
                content=f.read(),
                headers={"Cache-Control": "no-store, no-cache, must-revalidate, max-age=0"},
            )
    return HTMLResponse(content="<h1>Template Mobile KKSO tidak ditemukan</h1>", status_code=404)

@router.get("/server-info")
def get_server_network_info(
    current_user: User = Depends(get_current_user)
):
    """
    Mengambil alamat IP lokal LAN / Wi-Fi server untuk keperluan QR code pairing HP.
    """
    local_ip = "127.0.0.1"
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        local_ip = s.getsockname()[0]
        s.close()
    except Exception:
        try:
            local_ip = socket.gethostbyname(socket.gethostname())
        except Exception:
            local_ip = "127.0.0.1"

    from app.config import settings
    return {
        "server_ip": local_ip,
        "port": settings.PORT,
        "base_url": f"http://{local_ip}:{settings.PORT}",
        "mobile_opname_url": f"http://{local_ip}:{settings.PORT}/api/inventory/mobile/opname",
        "mobile_asset_opname_url": f"http://{local_ip}:{settings.PORT}/api/accounting/fixed-assets/opname/mobile",
    }

# =============================================================================
# 7. UNIFIED INVENTORY LEDGER, STOCK CARD & RECALCULATION ENGINE
# =============================================================================
@router.get("/stock-card")
def get_stock_card(
    product_id: int,
    store_id: Optional[int] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    current_user: User = Depends(require_permission(["report_stock_card", "inventory_opname"])),
    db: Session = Depends(get_db)
):
    """
    Menghasilkan data Kartu Stok terpadu untuk satu produk pada rentang tanggal tertentu.
    """
    from app.services.inventory_ledger_service import get_stock_card_report
    store_id = resolve_scoped_store_id(
        current_user,
        store_id,
        "Akses ditolak: Anda hanya dapat melihat kartu stok cabang Anda sendiri.",
    ) or 1
    today = get_today_wib()
    show_cost = can_view_cost(current_user)
    try:
        s_date = datetime.strptime(start_date, "%Y-%m-%d").date() if start_date else (today - timedelta(days=30))
    except ValueError:
        s_date = today - timedelta(days=30)

    try:
        e_date = datetime.strptime(end_date, "%Y-%m-%d").date() if end_date else today
    except ValueError:
        e_date = today

    try:
        res = get_stock_card_report(db, store_id=store_id, product_id=product_id, start_date=s_date, end_date=e_date)
        if not can_view_cost(current_user):
            if isinstance(res.get("product"), dict):
                res["product"]["buy_price"] = 0.0
            res["total_cost_value"] = 0.0
        return res
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        logger.exception(f"[STOCK-CARD] Gagal mengambil kartu stok prod #{product_id} toko #{store_id}: {e}")
        raise HTTPException(status_code=500, detail="Gagal mengambil kartu stok. Silakan periksa log server.")


def _mask_balance_cost_rows(rows: list, show_cost: bool) -> list:
    if not show_cost:
        for row in rows:
            row["buy_price"] = 0.0
            row["total_cost_value"] = 0.0
    return rows


def _fallback_sparse_stock_rows(
    db: Session,
    store_id: int,
    as_of_date: date,
    product_id: Optional[int] = None,
    limit: Optional[int] = None,
    monthly_period: Optional[tuple] = None,
    show_cost: bool = True,
):
    """Fallback read-only saat periode tidak punya mutasi di `daily_stock_balances` (mode sparse)."""
    from app.models import DailyStockBalance, Product

    cap = limit or 200
    latest_sq = db.query(
        DailyStockBalance.product_id.label("pid"),
        func.max(DailyStockBalance.balance_date).label("max_dt"),
    ).filter(
        DailyStockBalance.store_id == store_id,
        DailyStockBalance.balance_date <= as_of_date,
    )
    if product_id:
        latest_sq = latest_sq.filter(DailyStockBalance.product_id == product_id)
    latest_sq = latest_sq.group_by(DailyStockBalance.product_id).subquery()

    snap_rows = db.query(DailyStockBalance).options(
        joinedload(DailyStockBalance.product)
    ).join(
        latest_sq,
        and_(
            DailyStockBalance.product_id == latest_sq.c.pid,
            DailyStockBalance.balance_date == latest_sq.c.max_dt,
        ),
    ).filter(DailyStockBalance.store_id == store_id).order_by(
        DailyStockBalance.closing_qty.desc(), DailyStockBalance.product_id.asc()
    ).limit(cap).all()

    out = []
    if snap_rows:
        for r in snap_rows:
            p = r.product
            p_unit = p.unit if p and p.unit else "PCS"
            cl = format_qty(r.closing_qty or 0, p_unit)
            bp = float(r.buy_price or (p.buy_price if p else 0.0) or 0.0)
            row = {
                "product_id": r.product_id,
                "product_name": p.name if p else f"Produk #{r.product_id}",
                "product_barcode": p.barcode if p else "-",
                "unit": p_unit,
                "opening_qty": cl,
                "purchase_qty": 0, "sales_return_qty": 0, "opname_surplus_qty": 0,
                "transfer_in_qty": 0, "other_in_qty": 0, "total_in_qty": 0,
                "sales_qty": 0, "purchase_return_qty": 0, "damage_loss_qty": 0,
                "opname_deficit_qty": 0, "transfer_out_qty": 0, "other_out_qty": 0,
                "total_out_qty": 0, "closing_qty": cl,
                "buy_price": bp, "total_cost_value": round(float(cl) * bp, 2),
            }
            if monthly_period:
                row.update({"period_year": monthly_period[0], "period_month": monthly_period[1], "is_locked": False, "closed_at": None})
            else:
                row["balance_date"] = str(as_of_date)
            out.append(row)
        return _mask_balance_cost_rows(out, show_cost)

    # Fallback terakhir: hanya baca saldo live ProductStock untuk tanggal hari ini / masa depan
    # (untuk tanggal masa lalu tanpa snapshot/mutasi, kembalikan kosong agar tidak menayangkan stok hari ini).
    if as_of_date < get_today_wib():
        return []
    stk_q = db.query(
        Product.id, Product.name, Product.barcode, Product.unit, Product.buy_price,
        func.coalesce(func.sum(ProductStock.stock_qty), 0).label("qty"),
    ).outerjoin(
        ProductStock,
        and_(ProductStock.product_id == Product.id, ProductStock.warehouse_store_id == store_id),
    ).filter(Product.is_active == True)
    if product_id:
        stk_q = stk_q.filter(Product.id == product_id)
    stk_rows = stk_q.group_by(
        Product.id, Product.name, Product.barcode, Product.unit, Product.buy_price
    ).order_by(func.coalesce(func.sum(ProductStock.stock_qty), 0).desc(), Product.id.asc()).limit(cap).all()

    for r in stk_rows:
        p_unit = r.unit or "PCS"
        cl = format_qty(r.qty or 0, p_unit)
        bp = float(r.buy_price or 0.0)
        row = {
            "product_id": r.id, "product_name": r.name or f"Produk #{r.id}",
            "product_barcode": r.barcode or "-", "unit": p_unit,
            "opening_qty": cl,
            "purchase_qty": 0, "sales_return_qty": 0, "opname_surplus_qty": 0,
            "transfer_in_qty": 0, "other_in_qty": 0, "total_in_qty": 0,
            "sales_qty": 0, "purchase_return_qty": 0, "damage_loss_qty": 0,
            "opname_deficit_qty": 0, "transfer_out_qty": 0, "other_out_qty": 0,
            "total_out_qty": 0, "closing_qty": cl,
            "buy_price": bp, "total_cost_value": round(float(cl) * bp, 2),
        }
        if monthly_period:
            row.update({"period_year": monthly_period[0], "period_month": monthly_period[1], "is_locked": False, "closed_at": None})
        else:
            row["balance_date"] = str(as_of_date)
        out.append(row)
    return _mask_balance_cost_rows(out, show_cost)


@router.get("/daily-balances")
def get_daily_stock_balances_api(
    store_id: Optional[int] = None,
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
    product_id: Optional[int] = None,
    limit: Optional[int] = None,
    summary: bool = True,
    auto_heal: bool = True,
    current_user: User = Depends(require_permission(["report_stock_card", "report_movement_summary", "inventory_recalculation"])),
    db: Session = Depends(get_db)
):
    """
    Mengambil daftar snapshot saldo harian / rekapitulasi mutasi persediaan barang.
    Secara default (summary=True), mengagregasi pergerakan barang dalam rentang tanggal
    menjadi matriks per produk lengkap dengan Saldo Awal, Rincian Mutasi Masuk/Keluar, dan Saldo Akhir.
    Menyelaraskan mutasi hari berjalan (live today) secara otomatis.
    """
    from app.models import DailyStockBalance, Product
    from app.services.inventory_ledger_service import sync_today_daily_stock_balances
    from sqlalchemy import func

    store_id = resolve_scoped_store_id(
        current_user,
        store_id,
        "Akses ditolak: Anda hanya dapat melihat saldo stok harian cabang Anda sendiri.",
    ) or 1
    today = get_today_wib()
    show_cost = can_view_cost(current_user)
    try:
        d_from = datetime.strptime(date_from.strip(), "%Y-%m-%d").date() if date_from else (today - timedelta(days=7))
        d_to = datetime.strptime(date_to.strip(), "%Y-%m-%d").date() if date_to else today
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Format date_from / date_to tidak valid (gunakan YYYY-MM-DD).") from exc
    if d_from > d_to:
        d_from, d_to = d_to, d_from

    # ⚡ Batasi auto-backfill di endpoint baca GET agar rentang >31 hari tidak memicu tulis massal sinkron
    if auto_heal and (d_to - d_from).days <= 31:
        try:
            from app.services.inventory_ledger_service import ensure_daily_snapshots_exist
            ensure_daily_snapshots_exist(db, store_id, d_from, d_to)
            db.commit()
        except Exception as e:
            logger.warning(f"[DAILY BALANCES] Gagal auto-heal snapshot harian: {e}")
            db.rollback()

    # ⚡ Real-time synchronization: jika rentang memuat hari ini, selaraskan snapshot today
    if auto_heal and d_to >= today:
        try:
            sync_today_daily_stock_balances(db, store_id)
            db.commit()
        except IntegrityError:
            db.rollback()
            logger.info("[DAILY BALANCES] Snapshot hari ini sudah disinkronkan oleh sesi konkuren lain.")
        except Exception as e:
            logger.exception(f"[DAILY BALANCES] Gagal auto-sync live balance hari ini: {e}")
            db.rollback()

    if summary:
        if d_from == d_to:
            query = db.query(DailyStockBalance).options(
                joinedload(DailyStockBalance.product)
            ).filter(
                DailyStockBalance.store_id == store_id,
                DailyStockBalance.balance_date == d_to
            )
            if product_id:
                query = query.filter(DailyStockBalance.product_id == product_id)
            if limit:
                query = query.limit(limit)
            records = query.all()
            results = []
            for r in records:
                results.append({
                    "product_id": r.product_id,
                    "product_name": r.product.name if r.product else "-",
                    "product_barcode": r.product.barcode if r.product else "-",
                    "unit": r.product.unit if r.product and r.product.unit else "PCS",
                    "balance_date": str(r.balance_date),
                    "opening_qty": r.opening_qty,
                    "purchase_qty": r.purchase_qty,
                    "sales_return_qty": r.sales_return_qty,
                    "opname_surplus_qty": r.opname_surplus_qty,
                    "transfer_in_qty": r.transfer_in_qty,
                    "other_in_qty": r.other_in_qty,
                    "total_in_qty": r.total_in_qty,
                    "sales_qty": r.sales_qty,
                    "purchase_return_qty": r.purchase_return_qty,
                    "damage_loss_qty": r.damage_loss_qty,
                    "opname_deficit_qty": r.opname_deficit_qty,
                    "transfer_out_qty": r.transfer_out_qty,
                    "other_out_qty": r.other_out_qty,
                    "total_out_qty": r.total_out_qty,
                    "closing_qty": r.closing_qty,
                    "buy_price": float(r.buy_price or 0.0) if show_cost else 0.0,
                    "total_cost_value": float(r.total_cost_value or 0.0) if show_cost else 0.0,
                })
            if not results:
                results = _fallback_sparse_stock_rows(db, store_id, d_to, product_id=product_id, limit=limit, show_cost=show_cost)
        else:
            # Rentang multi-hari: Agregasi per produk
            agg_query = db.query(
                DailyStockBalance.product_id,
                func.sum(DailyStockBalance.purchase_qty).label("purchase_qty"),
                func.sum(DailyStockBalance.sales_return_qty).label("sales_return_qty"),
                func.sum(DailyStockBalance.opname_surplus_qty).label("opname_surplus_qty"),
                func.sum(DailyStockBalance.transfer_in_qty).label("transfer_in_qty"),
                func.sum(DailyStockBalance.other_in_qty).label("other_in_qty"),
                func.sum(DailyStockBalance.total_in_qty).label("total_in_qty"),
                func.sum(DailyStockBalance.sales_qty).label("sales_qty"),
                func.sum(DailyStockBalance.purchase_return_qty).label("purchase_return_qty"),
                func.sum(DailyStockBalance.damage_loss_qty).label("damage_loss_qty"),
                func.sum(DailyStockBalance.opname_deficit_qty).label("opname_deficit_qty"),
                func.sum(DailyStockBalance.transfer_out_qty).label("transfer_out_qty"),
                func.sum(DailyStockBalance.other_out_qty).label("other_out_qty"),
                func.sum(DailyStockBalance.total_out_qty).label("total_out_qty"),
            ).filter(
                DailyStockBalance.store_id == store_id,
                DailyStockBalance.balance_date >= d_from,
                DailyStockBalance.balance_date <= d_to
            )
            if product_id:
                agg_query = agg_query.filter(DailyStockBalance.product_id == product_id)
            agg_rows = agg_query.group_by(DailyStockBalance.product_id).all()

            # Closing stock pada tanggal d_to
            closing_rows = db.query(
                DailyStockBalance.product_id,
                DailyStockBalance.closing_qty,
                DailyStockBalance.buy_price,
                DailyStockBalance.total_cost_value
            ).filter(
                DailyStockBalance.store_id == store_id,
                DailyStockBalance.balance_date == d_to
            )
            if product_id:
                closing_rows = closing_rows.filter(DailyStockBalance.product_id == product_id)
            closing_map = {r.product_id: r for r in closing_rows.all()}

            # Batch load metadata product
            pids = [r.product_id for r in agg_rows]
            product_map = {}
            if pids:
                CHUNK = 2000
                for i in range(0, len(pids), CHUNK):
                    chunk_prods = db.query(Product).filter(Product.id.in_(pids[i:i + CHUNK])).all()
                    product_map.update({p.id: p for p in chunk_prods})

            # Fallback ke snapshot penutup terakhir <= d_to bila tepat di tanggal d_to belum ada
            missing_cl_pids = [pid for pid in pids if pid not in closing_map]
            if missing_cl_pids:
                CHUNK = 2000
                for i in range(0, len(missing_cl_pids), CHUNK):
                    c_pids = missing_cl_pids[i:i + CHUNK]
                    latest_sq = db.query(
                        DailyStockBalance.product_id.label("pid"),
                        func.max(DailyStockBalance.balance_date).label("max_dt"),
                    ).filter(
                        DailyStockBalance.store_id == store_id,
                        DailyStockBalance.product_id.in_(c_pids),
                        DailyStockBalance.balance_date <= d_to,
                    ).group_by(DailyStockBalance.product_id).subquery()
                    latest_rows = db.query(
                        DailyStockBalance.product_id,
                        DailyStockBalance.closing_qty,
                        DailyStockBalance.buy_price,
                        DailyStockBalance.total_cost_value,
                    ).join(
                        latest_sq,
                        (DailyStockBalance.product_id == latest_sq.c.pid)
                        & (DailyStockBalance.balance_date == latest_sq.c.max_dt),
                    ).filter(DailyStockBalance.store_id == store_id).all()
                    for r in latest_rows:
                        closing_map[r.product_id] = r
                missing_cl_pids = [pid for pid in pids if pid not in closing_map]

            # Fallback live ProductStock jika closing_map pada d_to belum lengkap
            fallback_stock_map = {}
            if missing_cl_pids and d_to >= today:
                CHUNK = 2000
                for i in range(0, len(missing_cl_pids), CHUNK):
                    c_pids = missing_cl_pids[i:i + CHUNK]
                    stk_rows = db.query(
                        ProductStock.product_id,
                        func.coalesce(func.sum(ProductStock.stock_qty), 0)
                    ).filter(
                        ProductStock.warehouse_store_id == store_id,
                        ProductStock.product_id.in_(c_pids)
                    ).group_by(ProductStock.product_id).all()
                    fallback_stock_map.update(dict(stk_rows))

            results = []
            for a in agg_rows:
                pid = a.product_id
                prod = product_map.get(pid)
                cl = closing_map.get(pid)
                p_unit = prod.unit if prod and prod.unit else "PCS"
                tot_in = format_qty(a.total_in_qty or 0, p_unit)
                tot_out = format_qty(a.total_out_qty or 0, p_unit)
                if cl and cl.closing_qty is not None:
                    raw_closing = cl.closing_qty
                elif pid in fallback_stock_map:
                    raw_closing = fallback_stock_map[pid]
                else:
                    raw_closing = 0
                closing_qty = format_qty(raw_closing, p_unit)
                opening_qty = format_qty(to_decimal(closing_qty) - to_decimal(tot_in) + to_decimal(tot_out), p_unit)
                buy_price = float((cl.buy_price if cl and cl.buy_price is not None else (prod.buy_price if prod else 0.0)) or 0.0)
                cost_val = round(float(closing_qty) * buy_price, 2)

                results.append({
                    "product_id": pid,
                    "product_name": prod.name if prod else f"Produk #{pid}",
                    "product_barcode": prod.barcode if prod else "-",
                    "unit": p_unit,
                    "balance_date": str(d_to),
                    "opening_qty": opening_qty,
                    "purchase_qty": format_qty(a.purchase_qty or 0, p_unit),
                    "sales_return_qty": format_qty(a.sales_return_qty or 0, p_unit),
                    "opname_surplus_qty": format_qty(a.opname_surplus_qty or 0, p_unit),
                    "transfer_in_qty": format_qty(a.transfer_in_qty or 0, p_unit),
                    "other_in_qty": format_qty(a.other_in_qty or 0, p_unit),
                    "total_in_qty": tot_in,
                    "sales_qty": format_qty(a.sales_qty or 0, p_unit),
                    "purchase_return_qty": format_qty(a.purchase_return_qty or 0, p_unit),
                    "damage_loss_qty": format_qty(a.damage_loss_qty or 0, p_unit),
                    "opname_deficit_qty": format_qty(a.opname_deficit_qty or 0, p_unit),
                    "transfer_out_qty": format_qty(a.transfer_out_qty or 0, p_unit),
                    "other_out_qty": format_qty(a.other_out_qty or 0, p_unit),
                    "total_out_qty": tot_out,
                    "closing_qty": closing_qty,
                    "buy_price": buy_price,
                    "total_cost_value": cost_val
                })
            if not results:
                results = _fallback_sparse_stock_rows(db, store_id, d_to, product_id=product_id, limit=limit, show_cost=show_cost)

        # Urutkan: Produk yang bergerak (sales/purchase/return/opname) berada paling atas!
        results.sort(key=lambda x: (-(x["total_in_qty"] + x["total_out_qty"]), -x["closing_qty"], x["product_name"]))
        if limit:
            results = results[:limit]
        return _mask_balance_cost_rows(results, show_cost)

    # Unaggregated detailed daily rows mode
    query = db.query(DailyStockBalance).options(
        joinedload(DailyStockBalance.product),
    ).filter(
        DailyStockBalance.store_id == store_id,
        DailyStockBalance.balance_date >= d_from,
        DailyStockBalance.balance_date <= d_to
    )
    if product_id:
        query = query.filter(DailyStockBalance.product_id == product_id)

    query = query.order_by(
        (DailyStockBalance.total_in_qty + DailyStockBalance.total_out_qty > 0).desc(),
        DailyStockBalance.balance_date.desc(),
        DailyStockBalance.id.desc()
    )
    if limit:
        query = query.limit(limit)
    else:
        query = query.limit(1000)
    records = query.all()
    results = []
    for r in records:
        results.append({
            "id": r.id,
            "store_id": r.store_id,
            "product_id": r.product_id,
            "product_name": r.product.name if r.product else "-",
            "product_barcode": r.product.barcode if r.product else "-",
            "unit": r.product.unit if r.product and r.product.unit else "PCS",
            "balance_date": str(r.balance_date),
            "opening_qty": r.opening_qty,
            "purchase_qty": r.purchase_qty,
            "sales_return_qty": r.sales_return_qty,
            "opname_surplus_qty": r.opname_surplus_qty,
            "transfer_in_qty": r.transfer_in_qty,
            "other_in_qty": r.other_in_qty,
            "total_in_qty": r.total_in_qty,
            "sales_qty": r.sales_qty,
            "purchase_return_qty": r.purchase_return_qty,
            "damage_loss_qty": r.damage_loss_qty,
            "opname_deficit_qty": r.opname_deficit_qty,
            "transfer_out_qty": r.transfer_out_qty,
            "other_out_qty": r.other_out_qty,
            "total_out_qty": r.total_out_qty,
            "closing_qty": r.closing_qty,
            "buy_price": float(r.buy_price) if show_cost else 0.0,
            "total_cost_value": float(r.total_cost_value) if show_cost else 0.0,
            "created_at": r.created_at
        })
    return results


@router.get("/monthly-balances")
def get_monthly_stock_balances_api(
    store_id: Optional[int] = None,
    year: Optional[int] = None,
    month: Optional[int] = None,
    current_user: User = Depends(require_permission(["report_movement_summary", "report_stock_card", "inventory_recalculation"])),
    db: Session = Depends(get_db)
):
    """
    Mengambil daftar snapshot saldo bulanan (Major Checkpoint) dengan rincian breakdown lengkap.
    Jika bulan berjalan atau monthly_stock_balances belum dikunci, hitung on-the-fly dari daily_stock_balances.
    """
    from app.models import MonthlyStockBalance, DailyStockBalance, Product
    from app.services.inventory_ledger_service import sync_today_daily_stock_balances
    store_id = resolve_scoped_store_id(
        current_user,
        store_id,
        "Akses ditolak: Anda hanya dapat melihat saldo stok bulanan cabang Anda sendiri.",
    ) or 1
    today = get_today_wib()
    show_cost = can_view_cost(current_user)
    target_year = year or today.year
    target_month = month or today.month
    if not (1 <= target_month <= 12):
        raise HTTPException(status_code=400, detail=f"Bulan harus bernilai 1 sampai 12 (diterima: {target_month}).")

    import calendar
    last_day = calendar.monthrange(target_year, target_month)[1]
    d_from = date(target_year, target_month, 1)
    d_to = date(target_year, target_month, last_day)

    # ⚡ Auto-heal missing snapshots untuk bulan yang diminta
    try:
        from app.services.inventory_ledger_service import ensure_daily_snapshots_exist
        ensure_daily_snapshots_exist(db, store_id, d_from, d_to)
        db.commit()
    except Exception as e:
        logger.warning(f"[MONTHLY BALANCES] Gagal auto-heal snapshot bulanan: {e}")
        db.rollback()

    # ⚡ Real-time synchronization: jika periode adalah bulan berjalan, selaraskan snapshot today
    is_current_month = (target_year == today.year and target_month == today.month)
    if is_current_month:
        try:
            sync_today_daily_stock_balances(db, store_id)
            db.commit()
        except IntegrityError:
            db.rollback()
            logger.info("[MONTHLY BALANCES] Snapshot hari ini sudah disinkronkan oleh sesi konkuren lain.")
        except Exception as e:
            logger.exception(f"[MONTHLY BALANCES] Gagal auto-sync live balance hari ini: {e}")
            db.rollback()

    records = db.query(MonthlyStockBalance).options(
        joinedload(MonthlyStockBalance.product),
    ).filter(
        MonthlyStockBalance.store_id == store_id,
        MonthlyStockBalance.period_year == target_year,
        MonthlyStockBalance.period_month == target_month
    ).all()

    # Jika record kosong atau belum dikunci (is_locked=False), hitung on-the-fly dari daily_stock_balances
    should_recalculate = (not records) or any(not r.is_locked for r in records)

    if should_recalculate:
        from sqlalchemy import func
        agg_q = db.query(
            DailyStockBalance.product_id.label("product_id"),
            func.coalesce(func.sum(DailyStockBalance.purchase_qty), 0).label("purchase_qty"),
            func.coalesce(func.sum(DailyStockBalance.sales_return_qty), 0).label("sales_return_qty"),
            func.coalesce(func.sum(DailyStockBalance.opname_surplus_qty), 0).label("opname_surplus_qty"),
            func.coalesce(func.sum(DailyStockBalance.transfer_in_qty), 0).label("transfer_in_qty"),
            func.coalesce(func.sum(DailyStockBalance.other_in_qty), 0).label("other_in_qty"),
            func.coalesce(func.sum(DailyStockBalance.total_in_qty), 0).label("total_in_qty"),
            func.coalesce(func.sum(DailyStockBalance.sales_qty), 0).label("sales_qty"),
            func.coalesce(func.sum(DailyStockBalance.purchase_return_qty), 0).label("purchase_return_qty"),
            func.coalesce(func.sum(DailyStockBalance.damage_loss_qty), 0).label("damage_loss_qty"),
            func.coalesce(func.sum(DailyStockBalance.opname_deficit_qty), 0).label("opname_deficit_qty"),
            func.coalesce(func.sum(DailyStockBalance.transfer_out_qty), 0).label("transfer_out_qty"),
            func.coalesce(func.sum(DailyStockBalance.other_out_qty), 0).label("other_out_qty"),
            func.coalesce(func.sum(DailyStockBalance.total_out_qty), 0).label("total_out_qty"),
            func.max(DailyStockBalance.balance_date).label("last_date"),
        ).filter(
            DailyStockBalance.store_id == store_id,
            DailyStockBalance.balance_date >= d_from,
            DailyStockBalance.balance_date <= d_to,
        ).group_by(DailyStockBalance.product_id).subquery("dsb_agg")

        last_rows = db.query(
            agg_q.c.product_id,
            agg_q.c.purchase_qty, agg_q.c.sales_return_qty, agg_q.c.opname_surplus_qty,
            agg_q.c.transfer_in_qty, agg_q.c.other_in_qty, agg_q.c.total_in_qty,
            agg_q.c.sales_qty, agg_q.c.purchase_return_qty, agg_q.c.damage_loss_qty,
            agg_q.c.opname_deficit_qty, agg_q.c.transfer_out_qty, agg_q.c.other_out_qty,
            agg_q.c.total_out_qty,
            DailyStockBalance.closing_qty,
            DailyStockBalance.buy_price,
            Product.name.label("product_name"),
            Product.barcode.label("product_barcode"),
            Product.unit.label("unit"),
        ).join(
            DailyStockBalance,
            and_(
                DailyStockBalance.store_id == store_id,
                DailyStockBalance.product_id == agg_q.c.product_id,
                DailyStockBalance.balance_date == agg_q.c.last_date,
            ),
        ).outerjoin(Product, Product.id == agg_q.c.product_id).all()

        if last_rows:
            results = []
            for r in last_rows:
                t_in = r.total_in_qty or 0
                t_out = r.total_out_qty or 0
                closing = r.closing_qty if r.closing_qty is not None else 0
                buy_p = float(r.buy_price or 0)
                results.append({
                    "product_id": r.product_id,
                    "product_name": r.product_name or f"Produk #{r.product_id}",
                    "product_barcode": r.product_barcode or "-",
                    "unit": (r.unit or "PCS"),
                    "period_year": target_year,
                    "period_month": target_month,
                    "opening_qty": closing - t_in + t_out,
                    "purchase_qty": r.purchase_qty or 0,
                    "sales_return_qty": r.sales_return_qty or 0,
                    "opname_surplus_qty": r.opname_surplus_qty or 0,
                    "transfer_in_qty": r.transfer_in_qty or 0,
                    "other_in_qty": r.other_in_qty or 0,
                    "total_in_qty": t_in,
                    "sales_qty": r.sales_qty or 0,
                    "purchase_return_qty": r.purchase_return_qty or 0,
                    "damage_loss_qty": r.damage_loss_qty or 0,
                    "opname_deficit_qty": r.opname_deficit_qty or 0,
                    "transfer_out_qty": r.transfer_out_qty or 0,
                    "other_out_qty": r.other_out_qty or 0,
                    "total_out_qty": t_out,
                    "closing_qty": closing,
                    "buy_price": buy_p,
                    "total_cost_value": round(float(closing) * buy_p, 2),
                    "is_locked": False,
                    "closed_at": None
                })
            results.sort(key=lambda x: (-(x["total_in_qty"] + x["total_out_qty"]), -x["closing_qty"], x["product_name"]))
            return _mask_balance_cost_rows(results, show_cost)
        if not records:
            return _fallback_sparse_stock_rows(db, store_id, min(d_to, today), monthly_period=(target_year, target_month), show_cost=show_cost)

    results = []
    for r in records:
        results.append({
            "id": r.id,
            "store_id": r.store_id,
            "product_id": r.product_id,
            "product_name": r.product.name if r.product else "-",
            "product_barcode": r.product.barcode if r.product else "-",
            "unit": r.product.unit if r.product and r.product.unit else "PCS",
            "period_year": r.period_year,
            "period_month": r.period_month,
            "opening_qty": r.opening_qty,
            # Mutasi Masuk (+)
            "purchase_qty": r.purchase_qty,
            "sales_return_qty": r.sales_return_qty,
            "opname_surplus_qty": r.opname_surplus_qty,
            "transfer_in_qty": r.transfer_in_qty,
            "other_in_qty": r.other_in_qty,
            "total_in_qty": r.total_in_qty,
            # Mutasi Keluar (-)
            "sales_qty": r.sales_qty,
            "purchase_return_qty": r.purchase_return_qty,
            "damage_loss_qty": r.damage_loss_qty,
            "opname_deficit_qty": r.opname_deficit_qty,
            "transfer_out_qty": r.transfer_out_qty,
            "other_out_qty": r.other_out_qty,
            "total_out_qty": r.total_out_qty,
            # Saldo Akhir
            "closing_qty": r.closing_qty,
            "buy_price": float(r.buy_price) if show_cost else 0.0,
            "total_cost_value": float(r.total_cost_value) if show_cost else 0.0,
            "is_locked": r.is_locked,
            "closed_at": r.closed_at
        })
    results.sort(key=lambda x: (-(x["total_in_qty"] + x["total_out_qty"]), -x["closing_qty"], x["product_name"]))
    return results


@router.post("/recalculate")
def recalculate_inventory(
    store_id: Optional[int] = None,
    start_date: Optional[str] = None,
    current_user: User = Depends(require_permission("inventory_recalculation")),
    db: Session = Depends(get_db)
):
    """
    Menjalankan Engine Rekalkulasi & Pemulihan Integritas Saldo Inventori (Self-Healing).
    """
    store_id = resolve_scoped_store_id(
        current_user,
        store_id,
        "Akses ditolak: Anda hanya berhak menjalankan rekalkulasi inventori untuk cabang Anda sendiri.",
    ) or 1
    # 🛡️ Validasi keberadaan dan status toko + Lock baris toko dengan with_for_update
    # untuk mencegah pembukaan sesi shift kasir baru saat rekalkulasi sedang berlangsung
    store = db.query(WarehouseStore).filter(WarehouseStore.id == store_id).with_for_update().first()
    if not store:
        raise HTTPException(status_code=404, detail=f"Cabang Toko dengan ID {store_id} tidak ditemukan!")
    if not store.is_active:
        raise HTTPException(
            status_code=400,
            detail=f"Cabang Toko '{store.name}' berstatus nonaktif! Rekalkulasi hanya dapat dijalankan pada cabang aktif."
        )

    s_date = None
    if start_date:
        try:
            s_date = datetime.strptime(start_date.strip(), "%Y-%m-%d").date()
        except ValueError:
            raise HTTPException(status_code=400, detail="Format start_date harus YYYY-MM-DD")

        if s_date > get_today_wib():
            raise HTTPException(
                status_code=400,
                detail=f"Tanggal awal audit ({s_date}) tidak boleh berada di masa depan!"
            )

    # ⚡ S3: Validasi shift terbuka di level endpoint sebelum memulai transaksi rekalkulasi
    from app.models import ShiftLog, ShiftStatusEnum
    open_shifts = db.query(ShiftLog).filter(
        ShiftLog.store_id == store_id,
        ShiftLog.status == ShiftStatusEnum.OPEN
    ).all()
    if open_shifts:
        shift_details = ", ".join([f"Shift #{s.shift_number} (POS: {s.register_no or 'POS'})" for s in open_shifts])
        raise HTTPException(
            status_code=400,
            detail=f"Rekalkulasi inventori tidak dapat dijalankan saat ada shift kasir aktif ({shift_details}). Tutup seluruh shift terlebih dahulu untuk mencegah race condition mutasi stok."
        )

    from app.services.inventory_ledger_service import recalculate_and_heal_inventory_ledger

    range_desc = s_date.strftime("%Y-%m-%d") if s_date else "Awal Inception"
    logger.info(
        f"[INVENTORY RECALCULATE START] Dijalankan oleh user '{current_user.username}' "
        f"untuk Toko #{store_id} ('{store.name}'), cakupan: {range_desc}"
    )

    try:
        res = recalculate_and_heal_inventory_ledger(db, store_id=store_id, start_from_date=s_date)
        logger.info(
            f"[INVENTORY RECALCULATE FINISHED] Sukses untuk Toko #{store_id}: "
            f"{res.get('days_rebuilt', 0)} hari direkonstruksi, {res.get('discrepancies_healed', 0)} selisih stok dipulihkan."
        )
        return res
    except ValueError as ve:
        db.rollback()
        logger.warning(f"[INVENTORY RECALCULATE REJECTED] Toko #{store_id}: {ve}")
        raise HTTPException(status_code=400, detail=str(ve))
    except Exception as e:
        db.rollback()
        logger.exception(f"[INVENTORY RECALCULATE ERROR] Toko #{store_id} gagal diproses: {e}")
        raise HTTPException(status_code=500, detail="Gagal melakukan rekalkulasi inventori. Silakan periksa log server.")

