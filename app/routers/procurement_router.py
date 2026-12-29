import logging
import time
import uuid
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session, joinedload, selectinload
from sqlalchemy import or_, desc, func
from sqlalchemy.exc import IntegrityError, OperationalError
from typing import List, Optional, Dict, Any
from datetime import datetime, timedelta
from decimal import Decimal

import re
from app.config import settings
from app.auth import require_permission, enforce_store_access, resolve_scoped_store_id
from app.utils.timezone import get_today_wib, get_now_wib_naive
from app.utils.money import quantize_money, to_decimal, money_to_float, ZERO_MONEY

from app.database import get_db
from app.models import (
    Supplier, SupplierAuditLog, PurchaseRequest, PurchaseRequestDetail, PRStatusEnum,
    PurchaseOrder, PurchaseOrderDetail, POStatusEnum, PaymentTermEnum,
    GoodsReceipt, GoodsReceiptDetail, PurchaseReturn, PurchaseReturnDetail,
    Product, ProductStock, StockMovement, MovementTypeEnum, User,
    AccountsPayable, DebtStatusEnum, DailyStockBalance, WarehouseStore, RackShelf
)

from app.schemas import (
    SupplierCreate, SupplierUpdate, SupplierOut, SupplierAuditLogOut,
    PRCreateSchema, PRApprovalSchema,
    POCreateSchema,
    AutoDraftPORequest,
    GoodsReceiptCreateSchema,
    PurchaseReturnCreateSchema
)
from app.auth import get_current_user, require_permission, has_permission
from app.utils.db_retry import retry_on_db_deadlock
from app.services.moving_average_service import receive_cost, relieve_cost, prefetch_avg_costs
from app.services.journal_service import post_from_goods_receipt, post_from_purchase_return

router = APIRouter(prefix="/api/procurement", tags=["Procurement & Supply Chain Management"])
logger = logging.getLogger("tokoku.procurement")

# =============================================================================
# 1. SUPPLIERS CRUD & AUDIT
# =============================================================================
def mask_npwp(npwp: Optional[str]) -> Optional[str]:
    """Masker Nomor NPWP bagi user tanpa izin bank/keuangan."""
    if not npwp:
        return None
    clean = re.sub(r"[^0-9]", "", str(npwp))
    if len(clean) >= 8:
        return clean[:4] + ("*" * (len(clean) - 8)) + clean[-4:]
    return "****"

def can_access_supplier_bank(user: User) -> bool:
    """Periksa apakah user berhak melihat/mengelola rekening bank & NPWP supplier."""
    role_name = getattr(getattr(user, "role", None), "name", "")
    if role_name == "Admin":
        return True
    if getattr(user, "role", None):
        return has_permission(user, "supplier_bank_manage") or has_permission(user, "accounting_ap")
    return False

def to_supplier_out(s: Supplier, current_user: User, prod_count: int = 0, po_count: int = 0) -> SupplierOut:
    """Format SupplierOut dengan sanitasi field rekening bank dan NPWP sesuai hak akses."""
    can_bank = can_access_supplier_bank(current_user)
    npwp_val = s.npwp if can_bank else mask_npwp(s.npwp)
    bank_n = s.bank_name if can_bank else None
    bank_no = s.bank_account_no if can_bank else None
    bank_an = s.bank_account_name if can_bank else None
    bank_acc = (s.bank_account or (f"{s.bank_name} {s.bank_account_no} a/n {s.bank_account_name}" if s.bank_account_no else None)) if can_bank else None

    return SupplierOut(
        id=s.id,
        code=s.code,
        name=s.name,
        contact_person=s.contact_person,
        phone=s.phone,
        email=s.email,
        address=s.address,
        city=s.city,
        npwp=npwp_val,
        is_pkp=bool(s.is_pkp),
        payment_terms_days=s.payment_terms_days or 0,
        lead_time_days=getattr(s, "lead_time_days", 3) or 3,
        bank_name=bank_n,
        bank_account_no=bank_no,
        bank_account_name=bank_an,
        bank_account=bank_acc,
        notes=s.notes,
        product_count=prod_count,
        active_po_count=po_count,
        is_active=s.is_active,
        created_at=s.created_at
    )

@router.get("/suppliers")
def list_suppliers(
    q: Optional[str] = None,
    is_pkp: Optional[bool] = None,
    terms_mode: Optional[str] = None,
    is_active: Optional[bool] = None,
    sort_by: Optional[str] = "name",
    sort_dir: Optional[str] = "asc",
    page: Optional[int] = Query(None, ge=1, description="Nomor halaman (1-based)"),
    limit: Optional[int] = Query(None, ge=1, le=500, description="Jumlah data per halaman"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    query = db.query(Supplier)
    if is_active is not None:
        query = query.filter(Supplier.is_active == is_active)
    elif not q or not q.strip():
        query = query.filter(Supplier.is_active == True)

    if q and q.strip():
        search_fmt = f"%{q.strip()}%"
        query = query.filter(
            or_(
                Supplier.code.ilike(search_fmt),
                Supplier.name.ilike(search_fmt),
                Supplier.contact_person.ilike(search_fmt),
                Supplier.phone.ilike(search_fmt),
                Supplier.city.ilike(search_fmt)
            )
        )
    if is_pkp is not None:
        query = query.filter(Supplier.is_pkp == is_pkp)
    if terms_mode == "CASH":
        query = query.filter(Supplier.payment_terms_days == 0)
    elif terms_mode == "TEMPO":
        query = query.filter(Supplier.payment_terms_days > 0)

    _SORT_COLUMNS = {
        "code": Supplier.code,
        "name": Supplier.name,
        "contact_person": Supplier.contact_person,
        "phone": Supplier.phone,
        "city": Supplier.city,
        "is_pkp": Supplier.is_pkp,
        "payment_terms_days": Supplier.payment_terms_days,
        "bank_account": Supplier.bank_account_no,
        "bank_account_no": Supplier.bank_account_no,
    }
    if sort_by == "product_count":
        prod_count_subq = (
            db.query(func.count(Product.id))
            .filter(Product.supplier_id == Supplier.id, Product.is_active == True)
            .correlate(Supplier)
            .scalar_subquery()
        )
        sort_col_obj = prod_count_subq
    else:
        sort_col_obj = _SORT_COLUMNS.get(sort_by, Supplier.name)
    if sort_dir == "desc":
        query = query.order_by(desc(sort_col_obj), Supplier.name.asc())
    else:
        query = query.order_by(sort_col_obj.asc(), Supplier.name.asc())

    page_val = page if isinstance(page, int) else None
    limit_val = limit if isinstance(limit, int) else None
    total_count = None
    if page_val is not None:
        total_count = query.count()
        eff_limit = limit_val or 50
        query = query.offset((page_val - 1) * eff_limit).limit(eff_limit)

    suppliers = query.all()
    supplier_ids = [s.id for s in suppliers]

    # APP-002: Batch calculation of product counts and active PO counts
    prod_counts = dict(
        db.query(Product.supplier_id, func.count(Product.id))
        .filter(Product.supplier_id.in_(supplier_ids), Product.is_active == True)
        .group_by(Product.supplier_id)
        .all()
    ) if supplier_ids else {}

    po_counts = dict(
        db.query(PurchaseOrder.supplier_id, func.count(PurchaseOrder.id))
        .filter(
            PurchaseOrder.supplier_id.in_(supplier_ids),
            PurchaseOrder.status.in_([POStatusEnum.DRAFT, POStatusEnum.ORDERED, POStatusEnum.PARTIAL_RECEIVED])
        )
        .group_by(PurchaseOrder.supplier_id)
        .all()
    ) if supplier_ids else {}

    results = [
        to_supplier_out(s, current_user, prod_counts.get(s.id, 0), po_counts.get(s.id, 0))
        for s in suppliers
    ]

    if page_val is not None:
        return {
            "total_count": total_count,
            "page": page_val,
            "limit": eff_limit,
            "total_pages": (total_count + eff_limit - 1) // eff_limit if eff_limit else 1,
            "items": results
        }
    return results

@router.get("/suppliers/{supplier_id}", response_model=SupplierOut)
def get_supplier(
    supplier_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    s = db.query(Supplier).filter(Supplier.id == supplier_id).first()
    if not s:
        raise HTTPException(status_code=404, detail="Supplier tidak ditemukan")

    prod_count = db.query(Product).filter(Product.supplier_id == s.id, Product.is_active == True).count()
    po_count = db.query(PurchaseOrder).filter(
        PurchaseOrder.supplier_id == s.id,
        PurchaseOrder.status.in_([POStatusEnum.DRAFT, POStatusEnum.ORDERED, POStatusEnum.PARTIAL_RECEIVED])
    ).count()

    return to_supplier_out(s, current_user, prod_count, po_count)

@router.post("/suppliers", response_model=SupplierOut)
def create_supplier(
    payload: SupplierCreate,
    current_user: User = Depends(require_permission("master_suppliers")),
    db: Session = Depends(get_db)
):
    code_clean = payload.code.strip().upper()
    existing = db.query(Supplier).filter(Supplier.code == code_clean).first()
    if existing:
        raise HTTPException(status_code=400, detail=f"Kode supplier '{payload.code}' sudah terdaftar!")

    # Guard: Bank & NPWP permission check
    has_bank_or_npwp = any([
        payload.bank_name,
        payload.bank_account_no,
        payload.bank_account_name,
        payload.bank_account,
        payload.npwp
    ])
    if has_bank_or_npwp and not can_access_supplier_bank(current_user):
        raise HTTPException(
            status_code=403,
            detail="Hanya pengguna berizin 'supplier_bank_manage' atau Admin yang berhak mendaftarkan rekening bank atau NPWP supplier!"
        )

    b_name = payload.bank_name.strip() if payload.bank_name else None
    b_no = payload.bank_account_no.strip() if payload.bank_account_no else None
    b_an = payload.bank_account_name.strip() if payload.bank_account_name else None
    bank_combined = None
    if b_no:
        bank_combined = f"{b_name or ''} {b_no}" + (f" a/n {b_an}" if b_an else "")

    supp = Supplier(
        code=code_clean,
        name=payload.name.strip(),
        contact_person=payload.contact_person.strip() if payload.contact_person else None,
        phone=payload.phone.strip() if payload.phone else None,
        email=payload.email.strip() if payload.email else None,
        address=payload.address.strip() if payload.address else None,
        city=payload.city.strip() if payload.city else None,
        npwp=payload.npwp.strip() if payload.npwp else None,
        is_pkp=payload.is_pkp,
        payment_terms_days=payload.payment_terms_days or 0,
        lead_time_days=max(1, payload.lead_time_days or 3),
        bank_name=b_name,
        bank_account_no=b_no,
        bank_account_name=b_an,
        bank_account=bank_combined,
        notes=payload.notes.strip() if payload.notes else None,
        is_active=True
    )
    db.add(supp)
    db.flush()

    db.add(SupplierAuditLog(
        supplier_id=supp.id,
        action="CREATE",
        field_name=None,
        old_value=None,
        new_value=f"{supp.code} - {supp.name}",
        user_id=getattr(current_user, "id", None)
    ))

    db.commit()
    db.refresh(supp)
    return to_supplier_out(supp, current_user)

@router.put("/suppliers/{supplier_id}", response_model=SupplierOut)
def update_supplier(
    supplier_id: int,
    payload: SupplierUpdate,
    current_user: User = Depends(require_permission("master_suppliers")),
    db: Session = Depends(get_db)
):
    supp = db.query(Supplier).filter(Supplier.id == supplier_id).first()
    if not supp:
        raise HTTPException(status_code=404, detail="Supplier tidak ditemukan")

    clean_bank_name = payload.bank_name.strip() if payload.bank_name is not None else None
    clean_bank_no = payload.bank_account_no.strip() if payload.bank_account_no is not None else None
    clean_bank_an = payload.bank_account_name.strip() if payload.bank_account_name is not None else None
    clean_npwp = payload.npwp.strip() if payload.npwp is not None else None

    # Guard: Periksa apakah ada perubahan pada rekening bank atau NPWP
    bank_modified = (
        (clean_bank_name is not None and clean_bank_name != (supp.bank_name or "")) or
        (clean_bank_no is not None and clean_bank_no != (supp.bank_account_no or "")) or
        (clean_bank_an is not None and clean_bank_an != (supp.bank_account_name or "")) or
        (clean_npwp is not None and clean_npwp != (supp.npwp or ""))
    )
    if bank_modified and not can_access_supplier_bank(current_user):
        raise HTTPException(
            status_code=403,
            detail="Hanya pengguna berizin 'supplier_bank_manage' atau Admin yang berhak mengubah rekening bank atau NPWP supplier!"
        )

    if payload.code:
        code_clean = payload.code.strip().upper()
        dup = db.query(Supplier).filter(Supplier.code == code_clean, Supplier.id != supplier_id).first()
        if dup:
            raise HTTPException(status_code=400, detail=f"Kode supplier '{payload.code}' sudah digunakan supplier lain!")
        supp.code = code_clean

    # Audit trail changes
    tracked_fields = [
        ("bank_name", supp.bank_name, clean_bank_name),
        ("bank_account_no", supp.bank_account_no, clean_bank_no),
        ("bank_account_name", supp.bank_account_name, clean_bank_an),
        ("npwp", supp.npwp, clean_npwp),
        ("payment_terms_days", str(supp.payment_terms_days or 0), str(payload.payment_terms_days) if payload.payment_terms_days is not None else None),
        ("is_active", str(supp.is_active), str(payload.is_active) if payload.is_active is not None else None),
    ]
    for field, old_val, new_val in tracked_fields:
        if new_val is not None and str(old_val or "") != str(new_val):
            db.add(SupplierAuditLog(
                supplier_id=supp.id,
                action="UPDATE",
                field_name=field,
                old_value=str(old_val) if old_val is not None else None,
                new_value=str(new_val),
                user_id=getattr(current_user, "id", None)
            ))

    if payload.name is not None: supp.name = payload.name.strip()
    if payload.contact_person is not None: supp.contact_person = payload.contact_person.strip() or None
    if payload.phone is not None: supp.phone = payload.phone.strip() or None
    if payload.email is not None: supp.email = payload.email.strip() or None
    if payload.address is not None: supp.address = payload.address.strip() or None
    if payload.city is not None: supp.city = payload.city.strip() or None
    if payload.npwp is not None: supp.npwp = clean_npwp or None
    if payload.is_pkp is not None: supp.is_pkp = payload.is_pkp
    if payload.payment_terms_days is not None: supp.payment_terms_days = payload.payment_terms_days
    if payload.lead_time_days is not None: supp.lead_time_days = max(1, payload.lead_time_days)
    if payload.bank_name is not None: supp.bank_name = clean_bank_name or None
    if payload.bank_account_no is not None: supp.bank_account_no = clean_bank_no or None
    if payload.bank_account_name is not None: supp.bank_account_name = clean_bank_an or None
    if payload.notes is not None: supp.notes = payload.notes.strip() or None

    # Sinkronisasi field legacy bank_account
    if supp.bank_account_no:
        b_name = supp.bank_name or ""
        b_no = supp.bank_account_no or ""
        b_an = supp.bank_account_name or ""
        supp.bank_account = f"{b_name} {b_no}" + (f" a/n {b_an}" if b_an else "")
    else:
        supp.bank_account = None

    if payload.is_active is not None: supp.is_active = payload.is_active

    db.commit()
    db.refresh(supp)
    return to_supplier_out(supp, current_user)

@router.delete("/suppliers/{supplier_id}")
def delete_supplier(
    supplier_id: int,
    force: bool = Query(False, description="Paksa nonaktifkan meski ada catatan PO/utang terkait"),
    current_user: User = Depends(require_permission("master_suppliers")),
    db: Session = Depends(get_db)
):
    supp = db.query(Supplier).filter(Supplier.id == supplier_id).first()
    if not supp:
        raise HTTPException(status_code=404, detail="Supplier tidak ditemukan")
    if force:
        role_name = (getattr(getattr(current_user, "role", None), "name", "") or "").strip().lower()
        if role_name != "admin" and not has_permission(current_user, "*"):
            raise HTTPException(
                status_code=403,
                detail="Hanya Admin yang berwenang menonaktifkan paksa supplier yang masih memiliki PO atau utang aktif!"
            )
    
    # 1. Periksa PO aktif (DRAFT, ORDERED, PARTIAL_RECEIVED)
    active_pos = db.query(PurchaseOrder).filter(
        PurchaseOrder.supplier_id == supplier_id,
        PurchaseOrder.status.in_([POStatusEnum.DRAFT, POStatusEnum.ORDERED, POStatusEnum.PARTIAL_RECEIVED])
    ).count()
    if active_pos > 0 and not force:
        raise HTTPException(
            status_code=400,
            detail=f"Supplier '{supp.name}' tidak dapat dinonaktifkan karena masih memiliki {active_pos} Purchase Order yang sedang aktif atau draft!"
        )

    # 2. Periksa kewajiban utang AP yang belum lunas
    unpaid_ap = db.query(AccountsPayable).filter(
        AccountsPayable.supplier_id == supplier_id,
        AccountsPayable.status.in_([DebtStatusEnum.UNPAID, DebtStatusEnum.PARTIAL])
    ).all()
    total_unpaid = sum(float(ap.remaining_amount or 0.0) for ap in unpaid_ap)
    if total_unpaid > 0 and not force:
        raise HTTPException(
            status_code=400,
            detail=f"Supplier '{supp.name}' tidak dapat dinonaktifkan karena masih memiliki kewajiban utang belum lunas sebesar Rp {total_unpaid:,.2f} pada {len(unpaid_ap)} faktur AP!"
        )

    supp.is_active = False
    db.add(SupplierAuditLog(
        supplier_id=supp.id,
        action="DEACTIVATE",
        field_name="is_active",
        old_value="True",
        new_value="False",
        user_id=getattr(current_user, "id", None)
    ))
    db.commit()
    return {"message": f"Supplier '{supp.name}' berhasil dinonaktifkan"}

@router.get("/suppliers/{supplier_id}/audit-logs", response_model=List[SupplierAuditLogOut])
def get_supplier_audit_logs(
    supplier_id: int,
    current_user: User = Depends(require_permission("master_suppliers")),
    db: Session = Depends(get_db)
):
    supp = db.query(Supplier).filter(Supplier.id == supplier_id).first()
    if not supp:
        raise HTTPException(status_code=404, detail="Supplier tidak ditemukan")
    
    can_bank = can_access_supplier_bank(current_user)
    sensitive_fields = {"bank_name", "bank_account_no", "bank_account_name", "bank_account", "npwp"}
    logs = (
        db.query(SupplierAuditLog)
        .filter(SupplierAuditLog.supplier_id == supplier_id)
        .order_by(SupplierAuditLog.created_at.desc())
        .limit(100)
        .all()
    )
    return [
        SupplierAuditLogOut(
            id=l.id,
            supplier_id=l.supplier_id,
            action=l.action,
            field_name=l.field_name,
            old_value="***" if (not can_bank and (l.field_name or "") in sensitive_fields and l.old_value) else l.old_value,
            new_value="***" if (not can_bank and (l.field_name or "") in sensitive_fields and l.new_value) else l.new_value,
            user_id=l.user_id,
            username=l.user.username if l.user else None,
            created_at=l.created_at
        )
        for l in logs
    ]


def calculate_procurement_tax(
    db: Session,
    supplier_id: Optional[int],
    items: List[Dict[str, Any]],
    requested_tax_percent: Optional[float] = None,
    default_to_settings: bool = False
) -> Dict[str, Any]:
    """
    Kalkulasi Pajak Pengadaan (PR, PO, BPB) sesuai Regulasi Perpajakan:
    1. Periksa status Supplier. Jika Supplier Non-PKP (is_pkp=False):
       - Supplier tidak berhak memungut PPN / menerbitkan Faktur Pajak.
       - Tarif PPN efektif = 0.0%. PPN Masukan = 0.00. DPP Kena Pajak = 0.00.
    2. Jika Supplier PKP (is_pkp=True):
       - Jika requested_tax_percent diberikan, gunakan nilai tersebut (misal 12.0 atau 11.0 atau 0.0).
       - Jika requested_tax_percent is None:
         - Jika default_to_settings=True, fallback ke settings.PPN_RATE (atau 12.0 jika settings.PPN_RATE <= 0).
         - Jika default_to_settings=False, default 0.0.
    3. Per-Item:
       - Jika is_pkp DAN product.is_taxable DAN effective_tax_rate > 0:
         item_dpp = item_subtotal
         item_tax = round(item_dpp * (effective_tax_rate / 100.0), 2)
       - Jika item tidak kena PPN (Non-BKP / Bebas PPN) atau Non-PKP:
         item_dpp = 0.00
         item_tax = 0.00
    4. Header:
       - subtotal: jumlah seluruh item (qty * buy_price)
       - dpp: jumlah item_dpp (total DPP Barang Kena Pajak)
       - tax_amount: jumlah seluruh item_tax
       - grand_total: subtotal + tax_amount
    """
    supp = None
    is_pkp = False
    if supplier_id:
        supp = db.query(Supplier).filter(Supplier.id == supplier_id).first()
        if supp:
            is_pkp = bool(supp.is_pkp)

    eff_rate = 0.0
    if is_pkp:
        if requested_tax_percent is not None:
            eff_rate = max(0.0, float(requested_tax_percent))
        elif default_to_settings:
            rate_cfg = float(getattr(settings, "PPN_RATE", 0.0) or 0.0)
            eff_rate = rate_cfg if rate_cfg > 0.0 else 12.0

    product_ids = [it.get("product_id") for it in items if it.get("product_id")]
    prod_map = {}
    if product_ids:
        prods = db.query(Product).filter(Product.id.in_(product_ids)).all()
        prod_map = {p.id: p for p in prods}

    processed_items = []
    tot_subtotal = Decimal("0.00")
    tot_dpp = Decimal("0.00")
    tot_tax = Decimal("0.00")

    for itm in items:
        p_id = itm.get("product_id")
        prod = prod_map.get(p_id)
        is_taxable = bool(getattr(prod, "is_taxable", True)) if prod else True

        qty_val = itm.get("qty")
        if qty_val is None:
            qty_val = itm.get("requested_qty") or itm.get("ordered_qty") or itm.get("received_qty") or 0
        qty = Decimal(str(qty_val or 0))

        b_price = itm.get("buy_price")
        if b_price is None or float(b_price) == 0.0:
            if prod:
                b_price = float(prod.buy_price or 0.0)
            else:
                b_price = 0.0
        else:
            b_price = float(b_price)

        line_sub = quantize_money(Decimal(str(qty)) * Decimal(str(b_price)))
        tot_subtotal += line_sub

        if is_pkp and is_taxable and eff_rate > 0.0:
            item_dpp = line_sub
            item_tax = quantize_money(item_dpp * (Decimal(str(eff_rate)) / Decimal("100")))
        else:
            item_dpp = Decimal("0.00")
            item_tax = Decimal("0.00")

        tot_dpp += item_dpp
        tot_tax += item_tax

        processed_items.append({
            "product_id": p_id,
            "product": prod,
            "is_taxable": is_taxable,
            "qty": qty,
            "buy_price": b_price,
            "subtotal": float(line_sub),
            "dpp": float(item_dpp),
            "tax_amount": float(item_tax),
            "notes": itm.get("notes")
        })

    tot_grand = tot_subtotal + tot_tax

    return {
        "supplier": supp,
        "is_pkp": is_pkp,
        "tax_percent": eff_rate,
        "subtotal": float(tot_subtotal),
        "dpp": float(tot_dpp),
        "tax_amount": float(tot_tax),
        "grand_total": float(tot_grand),
        "items": processed_items
    }


# =============================================================================
# 2. PURCHASE REQUESTS (PR)
# =============================================================================
@router.get("/requests")
def list_purchase_requests(
    store_id: Optional[int] = None,
    supplier_id: Optional[int] = None,
    status_filter: Optional[str] = None,
    q: Optional[str] = None,
    page: Optional[int] = Query(None, ge=1, description="Nomor halaman (1-based)"),
    limit: Optional[int] = Query(None, ge=1, le=500, description="Jumlah data per halaman"),
    current_user: User = Depends(require_permission(["purchase_request", "purchase_order"])),
    db: Session = Depends(get_db)
):
    query = db.query(PurchaseRequest).options(
        selectinload(PurchaseRequest.details).joinedload(PurchaseRequestDetail.product).joinedload(Product.supplier),
        joinedload(PurchaseRequest.store),
        joinedload(PurchaseRequest.supplier),
        joinedload(PurchaseRequest.requester),
        joinedload(PurchaseRequest.approver),
        joinedload(PurchaseRequest.purchase_order),
    )
    store_id = resolve_scoped_store_id(current_user, store_id)
    if store_id:
        query = query.filter(PurchaseRequest.store_id == store_id)
    if supplier_id:
        query = query.filter(PurchaseRequest.supplier_id == supplier_id)
    if status_filter and status_filter != "ALL":
        try:
            pr_st = PRStatusEnum(status_filter.strip().upper())
        except ValueError:
            raise HTTPException(status_code=400, detail=f"Status filter PR '{status_filter}' tidak valid!")
        query = query.filter(PurchaseRequest.status == pr_st)

    if q and q.strip():
        search_kw = f"%{q.strip()}%"
        query = query.filter(
            or_(
                PurchaseRequest.request_no.ilike(search_kw),
                PurchaseRequest.notes.ilike(search_kw),
                PurchaseRequest.supplier.has(Supplier.name.ilike(search_kw)),
                PurchaseRequest.supplier.has(Supplier.code.ilike(search_kw)),
                PurchaseRequest.requester.has(User.full_name.ilike(search_kw))
            )
        )

    query = query.order_by(desc(PurchaseRequest.created_at))
    total_count = None
    if page is not None:
        total_count = query.count()
        eff_limit = limit or 50
        query = query.offset((page - 1) * eff_limit).limit(eff_limit)
    else:
        query = query.limit(limit if isinstance(limit, int) and limit > 0 else 1000)

    reqs = query.all()
    results = []
    for r in reqs:
        is_pkp = bool(r.supplier.is_pkp if r.supplier else False)
        items = []
        for d in r.details:
            prod = d.product
            supp = prod.supplier if prod else None
            is_taxable = bool(getattr(prod, "is_taxable", True)) if prod else True
            b_price = float(getattr(d, "buy_price", 0.0) or 0.0)
            if b_price <= 0.0:
                b_price = float(prod.buy_price) if prod else 0.0
            line_sub = float(getattr(d, "subtotal", 0.0) or 0.0)
            if line_sub <= 0.0:
                line_sub = float(float(d.requested_qty or 0.0) * b_price)
            item_dpp = line_sub if (is_pkp and is_taxable and (float(getattr(r, "tax_amount", 0.0) or 0.0) > 0 or is_pkp)) else 0.0
            items.append({
                "id": d.id,
                "product_id": d.product_id,
                "product_name": prod.name if prod else "-",
                "barcode": prod.barcode if prod else "-",
                "supplier_id": prod.supplier_id if prod else None,
                "supplier_name": supp.name if supp else "-",
                "unit": prod.unit if prod else "PCS",
                "is_taxable": is_taxable,
                "buy_price": b_price,
                "requested_qty": d.requested_qty,
                "approved_qty": d.approved_qty,
                "subtotal": line_sub,
                "dpp": item_dpp,
                "notes": d.notes or "-"
            })
        tot_qty = sum(it["requested_qty"] for it in items)
        tot_subtotal = sum(it["subtotal"] for it in items)
        subtotal_val = float(getattr(r, "subtotal", 0.0) or tot_subtotal)
        dpp_val = float(getattr(r, "dpp", 0.0) or 0.0)
        tax_val = float(getattr(r, "tax_amount", 0.0) or 0.0)
        grand_val = float(getattr(r, "grand_total", 0.0) or (subtotal_val + tax_val))

        results.append({
            "id": r.id,
            "request_no": r.request_no,
            "po_no": (r.purchase_order.po_no if r.purchase_order else "-"),
            "store_id": r.store_id,
            "store_name": r.store.name if r.store else "-",
            "supplier_id": r.supplier_id,
            "supplier_name": r.supplier.name if r.supplier else "-",
            "supplier_phone": r.supplier.phone if r.supplier else "-",
            "supplier_is_pkp": is_pkp,
            "requester_id": r.requester_id,
            "requester_name": r.requester.full_name if r.requester else "-",
            "approver_name": (r.approver.full_name if r.status in (PRStatusEnum.APPROVED, PRStatusEnum.CONVERTED_TO_PO) else "-") if r.approver else "-",
            "request_date": str(r.request_date),
            "required_date": str(r.required_date) if r.required_date else "-",
            "status": r.status.value,
            "notes": r.notes or "-",
            "items_count": len(items),
            "total_qty": tot_qty,
            "subtotal": subtotal_val,
            "dpp": dpp_val,
            "tax_amount": tax_val,
            "grand_total": grand_val,
            "total_amount": grand_val,
            "items": items
        })
    if page is not None:
        eff_limit = limit or 50
        total_pages = max(1, (total_count + eff_limit - 1) // eff_limit)
        return {
            "total_count": total_count,
            "page": page,
            "limit": eff_limit,
            "total_pages": total_pages,
            "items": results
        }
    return results

@router.post("/requests")
def create_purchase_request(
    payload: PRCreateSchema,
    current_user: User = Depends(require_permission("purchase_request")),
    db: Session = Depends(get_db)
):
    enforce_store_access(current_user, payload.store_id, "Akses ditolak: Anda hanya dapat membuat PR untuk cabang toko Anda sendiri!")
    # ⚡ CONC-004: Idempotency Protection for Purchase Request
    if payload.idempotency_key:
        existing_pr = db.query(PurchaseRequest).filter(PurchaseRequest.idempotency_key == payload.idempotency_key).first()
        if existing_pr:
            enforce_store_access(current_user, existing_pr.store_id)
            if payload.store_id and existing_pr.store_id != payload.store_id:
                raise HTTPException(status_code=409, detail="Idempotency key sudah digunakan oleh dokumen PR di cabang lain!")
            return {
                "message": f"Pengajuan Pembelian '{existing_pr.request_no}' telah diproses sebelumnya (Idempotent Resolution).",
                "id": existing_pr.id,
                "request_no": existing_pr.request_no,
                "supplier_id": existing_pr.supplier_id
            }

    if not payload.items:
        raise HTTPException(status_code=400, detail="Daftar item pengajuan tidak boleh kosong!")
    req_pids = [it.product_id for it in payload.items]
    if len(req_pids) != len(set(req_pids)):
        raise HTTPException(status_code=400, detail="Produk duplikat dalam satu pengajuan (PR) tidak diperbolehkan. Gabungkan jumlah pada satu baris.")

    # Auto-infer supplier if not given
    supp_id = payload.supplier_id
    if not supp_id and payload.items:
        p_ids = [it.product_id for it in payload.items]
        prods = db.query(Product).filter(Product.id.in_(p_ids)).all()
        supp_set = {p.supplier_id for p in prods if p.supplier_id}
        if len(supp_set) == 1:
            supp_id = next(iter(supp_set))

    # Hitung nilai pajak & total PR
    items_calc_input = [
        {"product_id": itm.product_id, "qty": itm.requested_qty, "buy_price": itm.buy_price, "notes": itm.notes}
        for itm in payload.items
    ]
    calc = calculate_procurement_tax(
        db=db,
        supplier_id=supp_id,
        items=items_calc_input,
        requested_tax_percent=payload.tax_percent,
        default_to_settings=True
    )

    req_date = get_today_wib()
    req_due = None
    if payload.required_date:
        try:
            req_due = datetime.strptime(payload.required_date, "%Y-%m-%d").date()
            if req_due < get_today_wib():
                raise HTTPException(
                    status_code=400,
                    detail="Tanggal dibutuhkan (required_date) tidak boleh di masa lampau!"
                )
        except HTTPException:
            raise
        except Exception:
            raise HTTPException(
                status_code=400,
                detail="Format required_date tidak valid. Gunakan format YYYY-MM-DD."
            )

    from app.services.document_number_service import generate_procurement_number
    max_retries = 4

    for attempt in range(max_retries):
        try:
            req_no = generate_procurement_number(db, "PR", store_id=payload.store_id, with_salt=(attempt >= max_retries - 1))

            new_pr = PurchaseRequest(
                request_no=req_no,
                idempotency_key=payload.idempotency_key,
                store_id=payload.store_id,
                supplier_id=supp_id,
                requester_id=current_user.id,
                request_date=req_date,
                required_date=req_due,
                subtotal=calc["subtotal"],
                dpp=calc["dpp"],
                tax_amount=calc["tax_amount"],
                grand_total=calc["grand_total"],
                notes=payload.notes,
                status=PRStatusEnum.PENDING
            )
            db.add(new_pr)
            db.flush()

            # Pre-fetch buy_prices in batch to eliminate N+1 queries
            pids_to_lookup = [itm.product_id for itm in payload.items if not itm.buy_price or float(itm.buy_price) <= 0.0]
            prod_price_map = {}
            if pids_to_lookup:
                prod_price_map = {
                    p.id: float(p.buy_price or 0.0)
                    for p in db.query(Product.id, Product.buy_price).filter(Product.id.in_(pids_to_lookup)).all()
                }

            for itm in payload.items:
                itm_bprice = float(itm.buy_price or 0.0)
                if itm_bprice <= 0.0:
                    itm_bprice = prod_price_map.get(itm.product_id, 0.0)
                itm_subtotal = float(quantize_money(Decimal(str(itm.requested_qty)) * Decimal(str(itm_bprice))))
                det = PurchaseRequestDetail(
                    request_id=new_pr.id,
                    product_id=itm.product_id,
                    requested_qty=itm.requested_qty,
                    approved_qty=itm.requested_qty,
                    buy_price=itm_bprice,
                    subtotal=itm_subtotal,
                    notes=itm.notes
                )
                db.add(det)

            db.commit()
            db.refresh(new_pr)
            return {
                "message": f"Pengajuan Pembelian '{req_no}' berhasil diajukan",
                "id": new_pr.id,
                "request_no": req_no,
                "supplier_id": supp_id,
                "subtotal": calc["subtotal"],
                "dpp": calc["dpp"],
                "tax_amount": calc["tax_amount"],
                "grand_total": calc["grand_total"]
            }
        except IntegrityError as ie:
            db.rollback()
            if payload.idempotency_key and "idempotency_key" in str(ie).lower():
                winning_pr = db.query(PurchaseRequest).filter(PurchaseRequest.idempotency_key == payload.idempotency_key).first()
                if winning_pr:
                    return {
                        "message": f"Pengajuan Pembelian '{winning_pr.request_no}' telah diproses oleh request simultan (Concurrent Idempotency Resolution).",
                        "id": winning_pr.id,
                        "request_no": winning_pr.request_no,
                        "supplier_id": winning_pr.supplier_id
                    }
            if attempt < max_retries - 1 and any(k in str(ie).lower() for k in ("request_no", "unique", "duplicate entry")):
                continue
            raise HTTPException(
                status_code=409,
                detail="Terjadi benturan data / nomor PR pada database."
            )

@router.put("/requests/{request_id}/approve")
def approve_purchase_request(
    request_id: int,
    payload: PRApprovalSchema,
    current_user: User = Depends(require_permission("purchase_request_approval")),
    db: Session = Depends(get_db)
):
    pr = db.query(PurchaseRequest).filter(PurchaseRequest.id == request_id).with_for_update().first()
    if not pr:
        raise HTTPException(status_code=404, detail="Pengajuan Pembelian tidak ditemukan")
    enforce_store_access(current_user, pr.store_id)

    target_status = payload.status.upper()

    # Rule: Jika sudah APPROVED, tidak boleh di-REJECT
    if pr.status == PRStatusEnum.APPROVED:
        if target_status == "REJECTED":
            raise HTTPException(
                status_code=400,
                detail=f"Pengajuan Pembelian '{pr.request_no}' sudah disetujui (APPROVED), sehingga tidak dapat ditolak (REJECTED)!"
            )
        raise HTTPException(
            status_code=400,
            detail=f"Pengajuan Pembelian '{pr.request_no}' sudah berstatus APPROVED!"
        )

    # Rule: Jika sudah REJECTED, tidak boleh di-APPROVE
    if pr.status == PRStatusEnum.REJECTED:
        if target_status == "APPROVED":
            raise HTTPException(
                status_code=400,
                detail=f"Pengajuan Pembelian '{pr.request_no}' sudah ditolak (REJECTED), sehingga tidak dapat disetujui (APPROVED)!"
            )
        raise HTTPException(
            status_code=400,
            detail=f"Pengajuan Pembelian '{pr.request_no}' sudah berstatus REJECTED!"
        )

    # Rule: Jika sudah CONVERTED_TO_PO
    if pr.status == PRStatusEnum.CONVERTED_TO_PO:
        raise HTTPException(
            status_code=400,
            detail=f"Pengajuan Pembelian '{pr.request_no}' sudah diterbitkan menjadi PO resmi, status tidak dapat diubah!"
        )

    if pr.status != PRStatusEnum.PENDING:
        raise HTTPException(
            status_code=400,
            detail=f"Pengajuan Pembelian '{pr.request_no}' berstatus '{pr.status.value}', hanya status PENDING yang dapat diproses!"
        )

    if target_status == "APPROVED":
        pr.status = PRStatusEnum.APPROVED
        pr.approver_id = current_user.id
        if payload.approved_items:
            appr_map = {}
            for item in payload.approved_items:
                pid = item.get("product_id") if isinstance(item, dict) else getattr(item, "product_id", None)
                aq = item.get("approved_qty", 0) if isinstance(item, dict) else getattr(item, "approved_qty", 0)
                if float(aq or 0) < 0:
                    raise HTTPException(status_code=400, detail="Jumlah disetujui (approved_qty) tidak boleh bernilai negatif!")
                if pid:
                    appr_map[pid] = float(aq or 0)
            for det in pr.details:
                if det.product_id in appr_map:
                    det.approved_qty = appr_map[det.product_id]
                    det.subtotal = float(quantize_money(Decimal(str(det.approved_qty)) * Decimal(str(det.buy_price or 0.0))))
            items_calc_input = [
                {"product_id": det.product_id, "qty": det.approved_qty, "buy_price": float(det.buy_price or 0.0)}
                for det in pr.details
            ]
            if pr.dpp and float(pr.dpp) > 0:
                rate_override = round(float(pr.tax_amount or 0.0) / float(pr.dpp) * 100.0, 2)
            else:
                rate_override = None
            calc = calculate_procurement_tax(
                db=db,
                supplier_id=pr.supplier_id,
                items=items_calc_input,
                requested_tax_percent=rate_override,
                default_to_settings=True
            )
            pr.subtotal = calc["subtotal"]
            pr.dpp = calc["dpp"]
            pr.tax_amount = calc["tax_amount"]
            pr.grand_total = calc["grand_total"]
    elif target_status == "REJECTED":
        pr.status = PRStatusEnum.REJECTED
        pr.approver_id = current_user.id
    else:
        raise HTTPException(status_code=400, detail=f"Status '{payload.status}' tidak valid!")

    if payload.notes:
        pr.notes = f"{pr.notes or ''} [Catatan Approval: {payload.notes}]"

    db.commit()
    return {"message": f"Pengajuan Pembelian '{pr.request_no}' telah di-{pr.status.value}"}


def _format_po_dict(po: PurchaseOrder) -> dict:
    is_pkp = bool(po.supplier.is_pkp if po.supplier else False)
    tax_rate = float(getattr(po, "tax_percent", 0.0) or 0.0)
    items = []
    for d in po.details:
        prod = d.product
        is_taxable = bool(getattr(prod, "is_taxable", True)) if prod else True
        ord_q = float(d.ordered_qty or 0.0)
        rec_q = float(d.received_qty or 0.0)
        rem_q = max(0.0, ord_q - rec_q)
        b_prc = float(d.buy_price or 0.0)
        line_sub = float(d.subtotal if d.subtotal is not None else (ord_q * b_prc))
        item_dpp = line_sub if (is_pkp and is_taxable and tax_rate > 0) else 0.0
        item_tax = float(getattr(d, "tax_amount", 0.0) or 0.0)
        items.append({
            "id": d.id,
            "product_id": d.product_id,
            "product_name": prod.name if prod else "-",
            "barcode": prod.barcode if prod else "-",
            "unit": prod.unit if prod else "PCS",
            "is_taxable": is_taxable,
            "ordered_qty": ord_q,
            "received_qty": rec_q,
            "remaining_qty": rem_q,
            "buy_price": b_prc,
            "subtotal": line_sub,
            "dpp": item_dpp,
            "tax_amount": item_tax
        })
    subtotal_val = float(po.subtotal or 0.0)
    dpp_val = float(getattr(po, "dpp", 0.0) or 0.0)
    tax_val = float(po.tax_amount or 0.0)
    grand_val = float(po.grand_total or (subtotal_val + tax_val))
    pr_number = po.pr_no or (po.purchase_request.request_no if po.purchase_request else "-")
    receipt_nos = [gr.receipt_no for gr in po.goods_receipts] if getattr(po, "goods_receipts", None) else []
    bpb_numbers_str = ", ".join(receipt_nos) if receipt_nos else "-"
    tot_qty = sum(it["ordered_qty"] for it in items)
    tot_rec_qty = sum(it["received_qty"] for it in items)
    tot_rem_qty = sum(it["remaining_qty"] for it in items)

    return {
        "id": po.id,
        "po_no": po.po_no,
        "request_id": po.request_id,
        "pr_no": pr_number,
        "request_no": pr_number,
        "store_id": po.store_id,
        "store_name": po.store.name if po.store else "-",
        "supplier_id": po.supplier_id,
        "supplier_name": po.supplier.name if po.supplier else "-",
        "supplier_phone": po.supplier.phone if po.supplier else "-",
        "supplier_is_pkp": is_pkp,
        "order_date": str(po.order_date),
        "expected_delivery_date": str(po.expected_delivery_date) if po.expected_delivery_date else "-",
        "payment_term": po.payment_term.value if hasattr(po.payment_term, "value") else str(po.payment_term),
        "payment_due_date": str(po.payment_due_date) if po.payment_due_date else "-",
        "subtotal": subtotal_val,
        "dpp": dpp_val,
        "tax_percent": tax_rate,
        "tax_amount": tax_val,
        "grand_total": grand_val,
        "status": po.status.value if hasattr(po.status, "value") else str(po.status),
        "is_auto_generated": bool(getattr(po, "is_auto_generated", False)),
        "notes": po.notes or "-",
        "created_by": po.user.full_name if po.user else "-",
        "items_count": len(items),
        "total_qty": tot_qty,
        "total_received_qty": tot_rec_qty,
        "total_remaining_qty": tot_rem_qty,
        "bpb_no": bpb_numbers_str,
        "bpb_list": receipt_nos,
        "receipt_status": (
            "RECEIVED" if po.status == POStatusEnum.RECEIVED
            else ("PARTIAL" if po.status == POStatusEnum.PARTIAL_RECEIVED
                  else ("PENDING" if po.status == POStatusEnum.ORDERED else (po.status.value if hasattr(po.status, "value") else str(po.status))))
        ),
        "is_received": po.status == POStatusEnum.RECEIVED,
        "can_bpb": po.status in (POStatusEnum.ORDERED, POStatusEnum.PARTIAL_RECEIVED),
        "items": items
    }


# =============================================================================
# 3. PURCHASE ORDERS (PO KE SUPPLIER)
# =============================================================================
@router.get("/orders")
def list_purchase_orders(
    store_id: Optional[int] = None,
    supplier_id: Optional[int] = None,
    status_filter: Optional[str] = None,
    q: Optional[str] = None,
    page: Optional[int] = Query(None, ge=1, description="Nomor halaman (1-based)"),
    limit: Optional[int] = Query(None, ge=1, le=500, description="Jumlah data per halaman"),
    current_user: User = Depends(require_permission(["purchase_order", "purchase_receipt"])),
    db: Session = Depends(get_db)
):
    query = db.query(PurchaseOrder).options(
        selectinload(PurchaseOrder.details).joinedload(PurchaseOrderDetail.product),
        joinedload(PurchaseOrder.store),
        joinedload(PurchaseOrder.supplier),
        joinedload(PurchaseOrder.user),
        joinedload(PurchaseOrder.purchase_request),
        selectinload(PurchaseOrder.goods_receipts)
    )
    store_id = resolve_scoped_store_id(current_user, store_id)
    if store_id:
        query = query.filter(PurchaseOrder.store_id == store_id)
    if supplier_id:
        query = query.filter(PurchaseOrder.supplier_id == supplier_id)
    if status_filter and status_filter != "ALL":
        if status_filter in ("WAITING_GR", "ORDERED", "BELUM_DITERIMA"):
            query = query.filter(PurchaseOrder.status == POStatusEnum.ORDERED)
        elif status_filter in ("PARTIAL_RECEIVED", "PARTIAL", "SEBAGIAN"):
            query = query.filter(PurchaseOrder.status == POStatusEnum.PARTIAL_RECEIVED)
        elif status_filter in ("RECEIVED", "SELESAI", "SUDAH_DITERIMA"):
            query = query.filter(PurchaseOrder.status == POStatusEnum.RECEIVED)
        elif status_filter in ("NOT_FINISHED", "BELUM_SELESAI"):
            query = query.filter(PurchaseOrder.status.in_([POStatusEnum.ORDERED, POStatusEnum.PARTIAL_RECEIVED]))
        else:
            try:
                po_st = POStatusEnum(status_filter.strip().upper())
            except ValueError:
                raise HTTPException(status_code=400, detail=f"Status filter PO '{status_filter}' tidak valid!")
            query = query.filter(PurchaseOrder.status == po_st)
    if q and q.strip():
        search_fmt = f"%{q.strip()}%"
        query = query.filter(or_(
            PurchaseOrder.po_no.ilike(search_fmt),
            PurchaseOrder.pr_no.ilike(search_fmt),
            PurchaseOrder.notes.ilike(search_fmt),
            PurchaseOrder.supplier.has(Supplier.name.ilike(search_fmt)),
            PurchaseOrder.user.has(User.full_name.ilike(search_fmt)),
            PurchaseOrder.goods_receipts.any(GoodsReceipt.receipt_no.ilike(search_fmt))
        ))

    query = query.order_by(desc(PurchaseOrder.created_at))
    total_count = None
    is_paged = isinstance(page, int)
    eff_limit = limit if isinstance(limit, int) else 50
    if is_paged:
        total_count = query.count()
        query = query.offset((page - 1) * eff_limit).limit(eff_limit)
    else:
        query = query.limit(limit if isinstance(limit, int) and limit > 0 else 1000)

    pos = query.all()
    results = [_format_po_dict(po) for po in pos]
    if is_paged:
        total_pages = max(1, (total_count + eff_limit - 1) // eff_limit)
        return {
            "total_count": total_count,
            "page": page,
            "limit": eff_limit,
            "total_pages": total_pages,
            "items": results
        }
    return results

@router.post("/orders/generate-draft")
def generate_smart_rop_draft_pos(
    payload: Optional[AutoDraftPORequest] = None,
    current_user: User = Depends(require_permission("purchase_order")),
    db: Session = Depends(get_db)
):
    """Menghitung ulang Smart ROP (14/30 hari + on-order) dan membuat Draft PO per supplier utama."""
    req = payload or AutoDraftPORequest()
    eff_store_id = resolve_scoped_store_id(
        current_user,
        req.store_id if req.store_id is not None else getattr(current_user, "warehouse_store_id", None) or 1,
    ) or 1
    if req.window_days is not None and req.window_days not in (14, 30):
        raise HTTPException(status_code=400, detail="Jendela moving average ROP hanya mendukung 14 atau 30 hari.")

    from app.services.procurement_rop_service import generate_auto_draft_pos_for_store
    try:
        res = generate_auto_draft_pos_for_store(
            db=db,
            store_id=int(eff_store_id),
            user_id=current_user.id,
            is_eod=False,
            export_xlsx=bool(req.export_xlsx),
            window_days=req.window_days,
        )
    except ValueError as ve:
        raise HTTPException(status_code=404, detail=str(ve))
    return res


@router.get("/orders/{order_id}")
def get_purchase_order_detail(
    order_id: int,
    current_user: User = Depends(require_permission(["purchase_order", "purchase_receipt"])),
    db: Session = Depends(get_db)
):
    po = db.query(PurchaseOrder).filter(PurchaseOrder.id == order_id).options(
        selectinload(PurchaseOrder.details).joinedload(PurchaseOrderDetail.product),
        joinedload(PurchaseOrder.store),
        joinedload(PurchaseOrder.supplier),
        joinedload(PurchaseOrder.user),
        joinedload(PurchaseOrder.purchase_request),
        selectinload(PurchaseOrder.goods_receipts)
    ).first()
    if not po:
        raise HTTPException(status_code=404, detail="Purchase Order tidak ditemukan")
    enforce_store_access(current_user, po.store_id)
    return _format_po_dict(po)

@router.put("/orders/{order_id}/cancel")
def cancel_purchase_order(
    order_id: int,
    payload: Optional[dict] = None,
    current_user: User = Depends(require_permission("purchase_order")),
    db: Session = Depends(get_db)
):
    po = db.query(PurchaseOrder).filter(PurchaseOrder.id == order_id).with_for_update().first()
    if not po:
        raise HTTPException(status_code=404, detail="Purchase Order tidak ditemukan")
    enforce_store_access(current_user, po.store_id)
    if po.status == POStatusEnum.CANCELLED:
        return {"message": f"Purchase Order '{po.po_no}' sudah berstatus DIBATALKAN (CANCELLED)."}
    if po.status not in (POStatusEnum.ORDERED, POStatusEnum.DRAFT):
        raise HTTPException(
            status_code=400,
            detail=f"Purchase Order '{po.po_no}' berstatus '{po.status.value}' dan tidak dapat dibatalkan!"
        )
    if po.goods_receipts:
        raise HTTPException(
            status_code=400,
            detail=f"Purchase Order '{po.po_no}' sudah memiliki dokumen penerimaan barang (BPB), tidak dapat dibatalkan!"
        )

    po.status = POStatusEnum.CANCELLED
    cancel_reason = (payload or {}).get("reason", "").strip() if payload else ""
    if cancel_reason:
        po.notes = f"{po.notes or ''} [Dibatalkan: {cancel_reason}]"

    # Jika PO berasal dari PR, pulihkan status PR kembali ke APPROVED agar bisa diproses ulang
    if po.request_id:
        ref_pr = db.query(PurchaseRequest).filter(PurchaseRequest.id == po.request_id).with_for_update().first()
        if ref_pr:
            ref_pr.status = PRStatusEnum.APPROVED

    from app.utils.audit import record_audit_log
    record_audit_log(
        db, current_user, "PO_CANCEL", "purchase_order", po.id,
        f"PO '{po.po_no}' dibatalkan" + (f": {cancel_reason}" if cancel_reason else ""),
        store_id=po.store_id,
    )
    db.commit()
    return {"message": f"Purchase Order '{po.po_no}' berhasil dibatalkan."}


@router.put("/orders/{order_id}/submit")
def submit_draft_purchase_order(
    order_id: int,
    current_user: User = Depends(require_permission("purchase_order")),
    db: Session = Depends(get_db)
):
    """Mengesahkan Draf PO (DRAFT -> ORDERED) agar siap dikirim ke supplier & diterima di BPB."""
    po = db.query(PurchaseOrder).filter(PurchaseOrder.id == order_id).with_for_update().first()
    if not po:
        raise HTTPException(status_code=404, detail="Purchase Order tidak ditemukan")
    enforce_store_access(current_user, po.store_id)
    if po.status != POStatusEnum.DRAFT:
        raise HTTPException(
            status_code=400,
            detail=f"Hanya PO berstatus DRAFT yang dapat disahkan (status saat ini: '{po.status.value}')."
        )

    today_val = get_today_wib()
    if po.order_date and po.order_date < today_val:
        delta_days = (po.expected_delivery_date - po.order_date).days if po.expected_delivery_date else None
        due_delta = (po.payment_due_date - po.order_date).days if po.payment_due_date else None
        po.order_date = today_val
        if delta_days is not None and delta_days >= 0:
            po.expected_delivery_date = today_val + timedelta(days=delta_days)
        if due_delta is not None and due_delta >= 0:
            po.payment_due_date = today_val + timedelta(days=due_delta)

    po.status = POStatusEnum.ORDERED
    po.user_id = current_user.id
    db.commit()
    db.refresh(po)
    return {
        "message": f"Draft PO '{po.po_no}' berhasil disahkan menjadi ORDERED!",
        "order": _format_po_dict(po),
    }


@router.post("/orders")
def create_purchase_order(
    payload: POCreateSchema,
    current_user: User = Depends(require_permission("purchase_order")),
    db: Session = Depends(get_db)
):
    enforce_store_access(current_user, payload.store_id, "Akses ditolak: Anda hanya dapat menerbitkan PO untuk cabang toko Anda sendiri!")
    # ⚡ CONC-005: Idempotency Protection for Purchase Order
    if payload.idempotency_key:
        existing_po = db.query(PurchaseOrder).filter(PurchaseOrder.idempotency_key == payload.idempotency_key).first()
        if existing_po:
            enforce_store_access(current_user, existing_po.store_id)
            if payload.store_id and existing_po.store_id != payload.store_id:
                raise HTTPException(status_code=409, detail="Idempotency key sudah digunakan oleh dokumen PO di cabang lain!")
            return {
                "message": f"Purchase Order '{existing_po.po_no}' telah diproses sebelumnya (Idempotent Resolution).",
                "id": existing_po.id,
                "po_no": existing_po.po_no
            }

    if not payload.items:
        raise HTTPException(status_code=400, detail="Daftar barang dalam PO tidak boleh kosong!")

    store_obj = db.query(WarehouseStore).filter(WarehouseStore.id == payload.store_id).first()
    if not store_obj or not store_obj.is_active:
        raise HTTPException(status_code=400, detail="Cabang toko tujuan PO tidak ditemukan atau nonaktif!")

    supp = db.query(Supplier).filter(Supplier.id == payload.supplier_id).first()
    if not supp or not supp.is_active:
        raise HTTPException(status_code=404 if not supp else 400, detail="Supplier tidak ditemukan atau nonaktif!")

    # Validasi bahwa produk aktif, terdaftar, tidak duplikat, dan dipasok oleh supplier terkait
    p_ids = [itm.product_id for itm in payload.items]
    if len(p_ids) != len(set(p_ids)):
        raise HTTPException(status_code=400, detail="Produk duplikat dalam satu Purchase Order tidak diperbolehkan. Gabungkan jumlah pada satu baris.")
    existing_prods = db.query(Product).filter(Product.id.in_(p_ids)).all()
    if len(existing_prods) != len(set(p_ids)):
        raise HTTPException(status_code=400, detail="Sebagian produk dalam pesanan tidak ditemukan di database!")
    for p in existing_prods:
        if not p.is_active:
            raise HTTPException(status_code=400, detail=f"Produk '{p.name}' berstatus nonaktif dan tidak dapat dipesan!")
        if p.supplier_id and p.supplier_id != payload.supplier_id:
            raise HTTPException(
                status_code=400,
                detail=f"Produk '{p.name}' dipasok oleh Supplier ID #{p.supplier_id}, tidak cocok dengan Supplier PO #{payload.supplier_id}!"
            )

    ref_pr = None
    if payload.request_id:
        ref_pr = db.query(PurchaseRequest).filter(PurchaseRequest.id == payload.request_id).with_for_update().first()
        if not ref_pr:
            raise HTTPException(status_code=404, detail="Purchase Request acuan tidak ditemukan")
        if ref_pr.status != PRStatusEnum.APPROVED:
            raise HTTPException(
                status_code=400,
                detail=f"Purchase Request '{ref_pr.request_no}' berstatus '{ref_pr.status.value}'. Hanya PR berstatus APPROVED yang dapat diterbitkan menjadi PO!"
            )
        if ref_pr.supplier_id and ref_pr.supplier_id != payload.supplier_id:
            raise HTTPException(
                status_code=400,
                detail=f"Supplier PO tidak cocok dengan target supplier pada PR '{ref_pr.request_no}'!"
            )
        if ref_pr.store_id != payload.store_id:
            raise HTTPException(
                status_code=400,
                detail=f"Toko/Cabang PO tidak cocok dengan PR '{ref_pr.request_no}'!"
            )
        pr_det_map = {d.product_id: d for d in ref_pr.details}
        po_qty_map: Dict[int, Decimal] = {}
        for itm in payload.items:
            po_qty_map[itm.product_id] = po_qty_map.get(itm.product_id, Decimal("0.000")) + to_decimal(itm.ordered_qty)
        for pid_req, qty_req in po_qty_map.items():
            pr_det = pr_det_map.get(pid_req)
            if not pr_det:
                raise HTTPException(status_code=400, detail=f"Produk ID #{pid_req} tidak tercantum dalam PR '{ref_pr.request_no}'!")
            max_pr_qty = to_decimal(pr_det.approved_qty if (pr_det.approved_qty is not None and float(pr_det.approved_qty) > 0) else pr_det.requested_qty)
            if pr_det.approved_qty is not None and float(pr_det.approved_qty) == 0.0 and any(float(x.approved_qty or 0) > 0 for x in ref_pr.details):
                raise HTTPException(status_code=400, detail=f"Produk ID #{pid_req} tidak disetujui (approved_qty=0) pada PR '{ref_pr.request_no}'!")
            if qty_req > max_pr_qty:
                raise HTTPException(
                    status_code=400,
                    detail=f"Jumlah PO produk ID #{pid_req} ({qty_req}) melebihi jumlah disetujui PR ({max_pr_qty})!"
                )

    exp_date = None
    if payload.expected_delivery_date:
        try:
            exp_date = datetime.strptime(payload.expected_delivery_date, "%Y-%m-%d").date()
            if exp_date < get_today_wib():
                raise HTTPException(
                    status_code=400,
                    detail="Tanggal estimasi kirim (expected_delivery_date) tidak boleh di masa lampau!"
                )
        except HTTPException:
            raise
        except Exception:
            raise HTTPException(
                status_code=400,
                detail="Format expected_delivery_date tidak valid. Gunakan format YYYY-MM-DD."
            )

    # Hitung Jatuh Tempo jika tempo
    term_norm = (getattr(payload, "payment_term", None) or "CASH").strip().upper()
    p_term = PaymentTermEnum.TEMPO if term_norm == "TEMPO" else PaymentTermEnum.CASH
    due_date = None
    if p_term == PaymentTermEnum.TEMPO:
        if payload.payment_due_date:
            try:
                due_date = datetime.strptime(payload.payment_due_date, "%Y-%m-%d").date()
                if due_date < get_today_wib():
                    raise HTTPException(
                        status_code=400,
                        detail="Tanggal jatuh tempo (payment_due_date) tidak boleh di masa lampau!"
                    )
            except HTTPException:
                raise
            except Exception:
                raise HTTPException(
                    status_code=400,
                    detail="Format payment_due_date tidak valid. Gunakan format YYYY-MM-DD."
                )
        if not due_date and supp.payment_terms_days:
            due_date = get_today_wib() + timedelta(days=supp.payment_terms_days)

    items_calc_input = [
        {"product_id": itm.product_id, "qty": itm.ordered_qty, "buy_price": itm.buy_price}
        for itm in payload.items
    ]
    calc = calculate_procurement_tax(
        db=db,
        supplier_id=payload.supplier_id,
        items=items_calc_input,
        requested_tax_percent=payload.tax_percent,
        default_to_settings=True
    )

    from app.services.document_number_service import generate_procurement_number
    max_retries = 4

    for attempt in range(max_retries):
        try:
            # Kunci ulang PR di dalam loop retry agar rollback akibat tabrakan po_no tidak melepas lock FOR UPDATE
            if payload.request_id:
                ref_pr = db.query(PurchaseRequest).filter(PurchaseRequest.id == payload.request_id).with_for_update().first()
                if not ref_pr:
                    raise HTTPException(status_code=404, detail="Purchase Request acuan tidak ditemukan")
                if ref_pr.status != PRStatusEnum.APPROVED:
                    raise HTTPException(
                        status_code=400,
                        detail=f"Purchase Request '{ref_pr.request_no}' berstatus '{ref_pr.status.value}'. Hanya PR berstatus APPROVED yang dapat diterbitkan menjadi PO!"
                    )

            po_no = generate_procurement_number(db, "PO", store_id=payload.store_id, with_salt=(attempt >= max_retries - 1))

            pr_ref_no = None
            if ref_pr:
                pr_ref_no = ref_pr.request_no
                ref_pr.status = PRStatusEnum.CONVERTED_TO_PO

            new_po = PurchaseOrder(
                po_no=po_no,
                idempotency_key=payload.idempotency_key,
                request_id=payload.request_id,
                pr_no=pr_ref_no,
                store_id=payload.store_id,
                supplier_id=payload.supplier_id,
                user_id=current_user.id,
                order_date=get_today_wib(),
                expected_delivery_date=exp_date,
                payment_term=p_term,
                payment_due_date=due_date,
                subtotal=calc["subtotal"],
                tax_percent=calc["tax_percent"],
                dpp=calc["dpp"],
                tax_amount=calc["tax_amount"],
                grand_total=calc["grand_total"],
                status=POStatusEnum.ORDERED,
                notes=payload.notes
            )
            db.add(new_po)
            db.flush()

            for itm_res in calc["items"]:
                det = PurchaseOrderDetail(
                    po_id=new_po.id,
                    product_id=itm_res["product_id"],
                    ordered_qty=itm_res["qty"],
                    received_qty=0,
                    buy_price=itm_res["buy_price"],
                    subtotal=itm_res["subtotal"],
                    tax_amount=itm_res["tax_amount"]
                )
                db.add(det)

            db.commit()
            db.refresh(new_po)
            return {
                "message": f"Purchase Order '{po_no}' berhasil diterbitkan",
                "id": new_po.id,
                "po_no": po_no,
                "pr_no": new_po.pr_no,
                "subtotal": calc["subtotal"],
                "dpp": calc["dpp"],
                "tax_percent": calc["tax_percent"],
                "tax_amount": calc["tax_amount"],
                "grand_total": calc["grand_total"]
            }
        except IntegrityError as ie:
            db.rollback()
            if payload.idempotency_key and "idempotency_key" in str(ie).lower():
                winning_po = db.query(PurchaseOrder).filter(PurchaseOrder.idempotency_key == payload.idempotency_key).first()
                if winning_po:
                    return {
                        "message": f"Purchase Order '{winning_po.po_no}' telah diproses oleh request simultan (Concurrent Idempotency Resolution).",
                        "id": winning_po.id,
                        "po_no": winning_po.po_no
                    }
            if attempt < max_retries - 1 and any(k in str(ie).lower() for k in ("po_no", "unique", "duplicate entry")):
                continue
            logger.error(f"[PO] IntegrityError saat membuat PO: {ie}", exc_info=True)
            raise HTTPException(
                status_code=409,
                detail="Terjadi benturan data / nomor Purchase Order pada database. Silakan coba kembali."
            )


def _format_gr_dict(gr: GoodsReceipt) -> Dict[str, Any]:
    is_pkp = bool(gr.supplier.is_pkp if gr.supplier else False)
    tax_rate = float(getattr(gr, "tax_percent", 0.0) or 0.0)
    items = []
    tot_qty = 0.0
    for d in (gr.details or []):
        prod = d.product
        rec_q = float(d.received_qty or 0.0)
        tot_qty += rec_q
        is_taxable = bool(getattr(prod, "is_taxable", True)) if prod else True
        line_sub = float(d.subtotal or 0.0)
        item_dpp = line_sub if (is_pkp and is_taxable and tax_rate > 0) else 0.0
        item_tax = float(getattr(d, "tax_amount", 0.0) or 0.0)
        items.append({
            "id": d.id,
            "product_id": d.product_id,
            "product_name": d.product.name if d.product else "-",
            "barcode": d.product.barcode if d.product else "-",
            "unit": d.product.unit if d.product else "PCS",
            "is_taxable": is_taxable,
            "rack_name": d.rack.name if d.rack else "Gudang Utama",
            "received_qty": rec_q,
            "buy_price": float(d.buy_price or 0.0),
            "subtotal": line_sub,
            "dpp": item_dpp,
            "tax_amount": item_tax,
            "batch_no": d.batch_no or "-",
            "expiry_date": d.expiry_date.strftime("%Y-%m-%d") if d.expiry_date else None,
            "notes": d.notes or "-"
        })
    subtotal_val = float(gr.total_amount or 0.0)
    dpp_val = float(getattr(gr, "dpp", 0.0) or 0.0)
    tax_val = float(getattr(gr, "tax_amount", 0.0) or 0.0)
    grand_val = round(subtotal_val + tax_val, 2)
    return {
        "id": gr.id,
        "receipt_no": gr.receipt_no,
        "po_id": gr.po_id,
        "po_no": gr.po_no or (gr.purchase_order.po_no if gr.purchase_order else "-"),
        "store_id": gr.store_id,
        "store_name": gr.store.name if gr.store else "-",
        "supplier_id": gr.supplier_id,
        "supplier_code": gr.supplier.code if gr.supplier else "-",
        "supplier_name": gr.supplier.name if gr.supplier else "-",
        "supplier_phone": gr.supplier.phone if gr.supplier else "-",
        "supplier_is_pkp": is_pkp,
        "delivery_note_no": gr.delivery_note_no or "-",
        "receipt_date": str(gr.receipt_date),
        "total_qty": tot_qty,
        "item_count": len(items),
        "subtotal": subtotal_val,
        "total_amount": subtotal_val,
        "dpp": dpp_val,
        "tax_percent": tax_rate,
        "tax_amount": tax_val,
        "grand_total": grand_val,
        "received_by": gr.user.full_name if gr.user else "-",
        "notes": gr.notes or "-",
        "items": items
    }


# =============================================================================
# 4. PENERIMAAN BARANG (BPB / LPB) -> MENAMBAH STOK
# =============================================================================
@router.get("/receipts")
def list_goods_receipts(
    store_id: Optional[int] = None,
    supplier_id: Optional[int] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    q: Optional[str] = None,
    page: Optional[int] = Query(None, ge=1, description="Nomor halaman (1-based)"),
    limit: Optional[int] = Query(None, ge=1, le=500, description="Jumlah data per halaman"),
    current_user: User = Depends(require_permission(["purchase_receipt", "report_purchase_bpb"])),
    db: Session = Depends(get_db)
):
    query = db.query(GoodsReceipt).outerjoin(Supplier).outerjoin(PurchaseOrder).options(
        selectinload(GoodsReceipt.details).joinedload(GoodsReceiptDetail.product),
        selectinload(GoodsReceipt.details).joinedload(GoodsReceiptDetail.rack),
        joinedload(GoodsReceipt.store),
        joinedload(GoodsReceipt.supplier),
        joinedload(GoodsReceipt.purchase_order),
        joinedload(GoodsReceipt.user)
    )
    store_id = resolve_scoped_store_id(current_user, store_id)
    if store_id:
        query = query.filter(GoodsReceipt.store_id == store_id)
    if supplier_id:
        query = query.filter(GoodsReceipt.supplier_id == supplier_id)
    if start_date:
        try:
            sd = datetime.strptime(start_date.strip(), "%Y-%m-%d").date()
            query = query.filter(GoodsReceipt.receipt_date >= sd)
        except ValueError:
            raise HTTPException(status_code=400, detail="Format start_date harus YYYY-MM-DD")
    if end_date:
        try:
            ed = datetime.strptime(end_date.strip(), "%Y-%m-%d").date()
            query = query.filter(GoodsReceipt.receipt_date <= ed)
        except ValueError:
            raise HTTPException(status_code=400, detail="Format end_date harus YYYY-MM-DD")
    if q and q.strip():
        search_fmt = f"%{q.strip()}%"
        query = query.filter(
            or_(
                GoodsReceipt.receipt_no.ilike(search_fmt),
                GoodsReceipt.po_no.ilike(search_fmt),
                GoodsReceipt.delivery_note_no.ilike(search_fmt),
                GoodsReceipt.notes.ilike(search_fmt),
                Supplier.name.ilike(search_fmt),
                Supplier.code.ilike(search_fmt),
                PurchaseOrder.po_no.ilike(search_fmt)
            )
        )

    query = query.order_by(desc(GoodsReceipt.receipt_date), desc(GoodsReceipt.created_at))
    total_count = None
    if page is not None:
        total_count = query.count()
        eff_limit = limit or 50
        query = query.offset((page - 1) * eff_limit).limit(eff_limit)
    elif limit is not None and limit > 0:
        query = query.limit(limit)
    else:
        query = query.limit(1000)

    receipts = query.all()
    results = [_format_gr_dict(gr) for gr in receipts]
    if page is not None:
        eff_limit = limit or 50
        total_pages = max(1, (total_count + eff_limit - 1) // eff_limit)
        return {
            "total_count": total_count,
            "page": page,
            "limit": eff_limit,
            "total_pages": total_pages,
            "items": results
        }
    return results

@router.get("/receipts/{receipt_id}")
def get_goods_receipt_detail(
    receipt_id: int,
    current_user: User = Depends(require_permission(["purchase_receipt", "report_purchase_bpb"])),
    db: Session = Depends(get_db)
):
    gr = db.query(GoodsReceipt).options(
        selectinload(GoodsReceipt.details).joinedload(GoodsReceiptDetail.product),
        selectinload(GoodsReceipt.details).joinedload(GoodsReceiptDetail.rack),
        joinedload(GoodsReceipt.store),
        joinedload(GoodsReceipt.supplier),
        joinedload(GoodsReceipt.purchase_order),
        joinedload(GoodsReceipt.user)
    ).filter(GoodsReceipt.id == receipt_id).first()
    if not gr:
        raise HTTPException(status_code=404, detail=f"Bukti Penerimaan Barang (BPB) #{receipt_id} tidak ditemukan")
    enforce_store_access(current_user, gr.store_id)
    return _format_gr_dict(gr)

@router.post("/receipts")
@retry_on_db_deadlock(max_retries=3, base_delay=0.05)
def create_goods_receipt(
    payload: GoodsReceiptCreateSchema,
    current_user: User = Depends(require_permission("purchase_receipt")),
    db: Session = Depends(get_db)
):
    enforce_store_access(current_user, payload.store_id, "Akses ditolak: Anda hanya dapat mencatat BPB untuk cabang toko Anda sendiri!")
    # CONC-003: Idempotency Protection for Goods Receipt (Evaluasi awal sebelum validasi state)
    if payload.idempotency_key:
        existing_gr = db.query(GoodsReceipt).filter(GoodsReceipt.idempotency_key == payload.idempotency_key).first()
        if existing_gr:
            enforce_store_access(current_user, existing_gr.store_id)
            if payload.store_id and existing_gr.store_id != payload.store_id:
                raise HTTPException(status_code=409, detail="Idempotency key sudah digunakan oleh dokumen BPB di cabang lain!")
            return {
                "message": f"Penerimaan Barang '{existing_gr.receipt_no}' telah diproses sebelumnya (Idempotent Resolution).",
                "id": existing_gr.id,
                "receipt_no": existing_gr.receipt_no
            }

    rec_date = get_today_wib()
    if payload.receipt_date:
        try:
            rec_date = datetime.strptime(payload.receipt_date, "%Y-%m-%d").date()
        except Exception:
            raise HTTPException(
                status_code=400,
                detail="Format receipt_date tidak valid. Gunakan format YYYY-MM-DD."
            )
    if rec_date > get_today_wib():
        raise HTTPException(status_code=400, detail="Tanggal penerimaan barang tidak boleh di masa depan!")

    from app.services.journal_service import is_period_locked
    if is_period_locked(db, payload.store_id, rec_date.year, rec_date.month):
        raise HTTPException(
            status_code=400,
            detail=f"Periode {rec_date.year}-{rec_date.month:02d} sudah ditutup buku (EOM LOCKED). Tidak dapat mencatat BPB baru."
        )

    if not payload.delivery_note_no or not payload.delivery_note_no.strip():
        raise HTTPException(status_code=400, detail="Nomor Surat Jalan supplier (delivery_note_no) wajib diisi!")

    store_obj = db.query(WarehouseStore).filter(WarehouseStore.id == payload.store_id).first()
    if not store_obj or not store_obj.is_active:
        raise HTTPException(status_code=400, detail="Cabang toko penerima BPB tidak ditemukan atau nonaktif!")

    po = None
    supplier_id = payload.supplier_id

    if payload.po_id:
        po = db.query(PurchaseOrder).filter(PurchaseOrder.id == payload.po_id).with_for_update().first()
        if not po:
            raise HTTPException(status_code=404, detail=f"Purchase Order (PO) ID #{payload.po_id} tidak ditemukan!")
        enforce_store_access(current_user, po.store_id)
        if payload.store_id and po.store_id != payload.store_id:
            raise HTTPException(
                status_code=400,
                detail=f"BPB ditolak: Cabang penerima (#{payload.store_id}) tidak cocok dengan cabang PO #{po.po_no} (#{po.store_id})!"
            )
        if po.status not in (POStatusEnum.ORDERED, POStatusEnum.PARTIAL_RECEIVED):
            raise HTTPException(status_code=400, detail=f"PO #{po.po_no} memiliki status '{po.status.value}', tidak dapat diproses BPB lagi!")
        if po.order_date and rec_date < po.order_date:
            raise HTTPException(
                status_code=400,
                detail=f"Tanggal penerimaan ({rec_date}) tidak boleh mendahului tanggal PO ({po.order_date})!"
            )
        supplier_id = po.supplier_id
        if po.supplier and not po.supplier.is_active:
            raise HTTPException(status_code=400, detail="Supplier pada PO ini berstatus nonaktif!")
    else:
        # Direct BPB (Tanpa PO): validasi supplier_id wajib terdaftar & aktif
        if not supplier_id:
            raise HTTPException(status_code=400, detail="Untuk penerimaan barang langsung tanpa PO, supplier_id wajib diisi!")
        supp_check = db.query(Supplier).filter(Supplier.id == supplier_id).first()
        if not supp_check or not supp_check.is_active:
            raise HTTPException(status_code=404 if not supp_check else 400, detail=f"Supplier ID #{supplier_id} tidak ditemukan atau nonaktif!")

    if not payload.items:
        raise HTTPException(status_code=400, detail="Daftar barang yang diterima tidak boleh kosong!")

    from app.services.document_number_service import generate_procurement_number
    max_retries = 4

    for attempt in range(max_retries):
        try:
            # Kunci ulang PO di dalam loop retry agar rollback akibat tabrakan receipt_no tidak melepas lock FOR UPDATE
            if payload.po_id:
                po = db.query(PurchaseOrder).filter(PurchaseOrder.id == payload.po_id).with_for_update().first()
                if not po:
                    raise HTTPException(status_code=404, detail=f"Purchase Order (PO) ID #{payload.po_id} tidak ditemukan!")
                if po.status not in (POStatusEnum.ORDERED, POStatusEnum.PARTIAL_RECEIVED):
                    raise HTTPException(status_code=400, detail=f"PO #{po.po_no} memiliki status '{po.status.value}', tidak dapat diproses BPB lagi!")

            use_salt = (attempt >= max_retries - 1)
            receipt_no = generate_procurement_number(
                db, "BPB", store_id=payload.store_id, with_salt=use_salt
            )

            product_ids = list({itm.product_id for itm in payload.items})
            products_map = {}
            if product_ids:
                products_map = {p.id: p for p in db.query(Product).filter(Product.id.in_(product_ids)).all()}
            if not po:
                for pid_chk in product_ids:
                    p_chk = products_map.get(pid_chk)
                    if not p_chk:
                        raise HTTPException(status_code=404, detail=f"Produk ID #{pid_chk} tidak ditemukan!")
                    if not p_chk.is_active:
                        raise HTTPException(status_code=400, detail=f"Produk ID #{pid_chk} berstatus nonaktif!")
            store_rack_ids = {
                r[0] for r in db.query(RackShelf.id).filter(RackShelf.warehouse_store_id == payload.store_id).all()
            }
            for itm in payload.items:
                if itm.rack_shelf_id is not None and itm.rack_shelf_id not in store_rack_ids:
                    raise HTTPException(status_code=400, detail=f"Rak ID #{itm.rack_shelf_id} bukan milik cabang toko #{payload.store_id}!")

            # Menentukan tarif dan perhitungan pajak PPN masukan BPB:
            # 1. Cek status Supplier: Jika Supplier Non-PKP, maka PPN = 0.0 (tidak ada faktur pajak).
            # 2. Jika Supplier PKP:
            #    - Ambil dari payload.tax_percent jika dikirim.
            #    - Jika payload.tax_percent is None, ambil dari po.tax_percent jika ada.
            #    - Jika po.tax_percent juga None / 0, fallback ke settings.PPN_RATE.
            supp_is_pkp = bool(po.supplier.is_pkp) if (po and po.supplier) else False
            if not supp_is_pkp and supplier_id:
                supp_obj = db.query(Supplier).filter(Supplier.id == supplier_id).first()
                if supp_obj:
                    supp_is_pkp = bool(supp_obj.is_pkp)

            target_tax_percent = None
            if not supp_is_pkp:
                target_tax_percent = 0.0
            elif payload.tax_percent is not None:
                target_tax_percent = float(payload.tax_percent)
            elif po and getattr(po, "tax_percent", None) is not None and float(po.tax_percent) > 0:
                target_tax_percent = float(po.tax_percent)
            else:
                target_tax_percent = float(getattr(settings, "PPN_RATE", 0.0) or 0.0)

            # Validasi Barang & Sisa PO (jika ada PO)
            if po:
                po_items_by_pid: Dict[int, List[PurchaseOrderDetail]] = {}
                for det in po.details:
                    po_items_by_pid.setdefault(det.product_id, []).append(det)
                requested_totals: Dict[int, Decimal] = {}
                for itm in payload.items:
                    requested_totals[itm.product_id] = requested_totals.get(itm.product_id, Decimal("0.000")) + Decimal(str(itm.received_qty))

                for p_id, total_rec_qty in requested_totals.items():
                    po_dets = po_items_by_pid.get(p_id, [])
                    prod = products_map.get(p_id)
                    prod_label = prod.name if prod else f"ID {p_id}"
                    if not po_dets:
                        raise HTTPException(
                            status_code=400,
                            detail=f"Barang '{prod_label}' tidak terdaftar dalam Purchase Order #{po.po_no}!"
                        )
                    rem_qty = sum((max(Decimal("0.000"), to_decimal(d.ordered_qty) - to_decimal(d.received_qty)) for d in po_dets), Decimal("0.000"))
                    if total_rec_qty > rem_qty:
                        raise HTTPException(
                            status_code=400,
                            detail=f"Jumlah penerimaan ({total_rec_qty}) melebihi sisa PO ({rem_qty}) untuk barang '{prod_label}'!"
                        )
            else:
                # Direct BPB (Tanpa PO): pastikan seluruh produk terdaftar di database
                for itm in payload.items:
                    if itm.product_id not in products_map:
                        raise HTTPException(
                            status_code=404,
                            detail=f"Produk ID #{itm.product_id} tidak ditemukan di database!"
                        )

            items_calc_input = []
            for itm in payload.items:
                b_price = itm.buy_price or 0.0
                if b_price == 0:
                    prod = products_map.get(itm.product_id)
                    if prod:
                        b_price = float(prod.buy_price)
                items_calc_input.append({
                    "product_id": itm.product_id,
                    "qty": itm.received_qty,
                    "buy_price": b_price,
                    "notes": itm.notes
                })

            calc = calculate_procurement_tax(
                db=db,
                supplier_id=supplier_id,
                items=items_calc_input,
                requested_tax_percent=target_tax_percent,
                default_to_settings=False
            )

            gr_subtotal = calc["subtotal"]
            gr_dpp = calc["dpp"]
            gr_tax_percent = calc["tax_percent"]
            gr_tax_amount = calc["tax_amount"]
            gr_grand_total = calc["grand_total"]

            po_ref_no = po.po_no if po else None

            new_gr = GoodsReceipt(
                receipt_no=receipt_no,
                idempotency_key=payload.idempotency_key,
                po_id=payload.po_id,
                po_no=po_ref_no,
                store_id=payload.store_id,
                supplier_id=supplier_id,
                user_id=current_user.id,
                delivery_note_no=payload.delivery_note_no,
                receipt_date=rec_date,
                total_amount=gr_subtotal,
                dpp=gr_dpp,
                tax_percent=gr_tax_percent,
                tax_amount=gr_tax_amount,
                notes=payload.notes
            )
            db.add(new_gr)
            db.flush()

            # ⚡ LOAD-001: DETERMINISTIC CANONICAL LOCK ORDERING & PROPER RACK FILTER
            # Pair (payload item, calculated item) BEFORE sorting so duplicate product_ids keep their own line calc
            paired_items = sorted(
                zip(payload.items, calc["items"]),
                key=lambda pair: (payload.store_id, pair[0].product_id, pair[0].rack_shelf_id or 0)
            )

            # Batch-lock ProductStock -> ProductAvgCost -> PurchaseOrderDetail in canonical product_id ASC order (INV-004)
            sorted_pids = sorted({itm.product_id for itm, _ in paired_items if itm.product_id in products_map})
            stocks_by_key: Dict[tuple, ProductStock] = {}
            stock_totals_by_pid: Dict[int, Decimal] = {}
            for i in range(0, len(sorted_pids), 500):
                st_rows = db.query(ProductStock).filter(
                    ProductStock.warehouse_store_id == payload.store_id,
                    ProductStock.product_id.in_(sorted_pids[i:i + 500]),
                ).order_by(ProductStock.product_id.asc(), ProductStock.id.asc()).with_for_update().all()
                for s in st_rows:
                    stocks_by_key.setdefault((s.product_id, s.rack_shelf_id), s)
                    stock_totals_by_pid[s.product_id] = stock_totals_by_pid.get(s.product_id, Decimal("0.000")) + to_decimal(s.stock_qty)

            pac_cache = prefetch_avg_costs(
                db=db,
                store_id=payload.store_id,
                product_ids=sorted_pids,
                for_update=True,
                products_map=products_map,
                stock_totals=stock_totals_by_pid,
            )

            po_dets_all: List[PurchaseOrderDetail] = []
            po_dets_by_pid: Dict[int, List[PurchaseOrderDetail]] = {}
            if payload.po_id:
                po_dets_all = db.query(PurchaseOrderDetail).filter(
                    PurchaseOrderDetail.po_id == payload.po_id
                ).order_by(PurchaseOrderDetail.product_id.asc(), PurchaseOrderDetail.id.asc()).with_for_update().all()
                for d in po_dets_all:
                    po_dets_by_pid.setdefault(d.product_id, []).append(d)

            now_gr = get_now_wib_naive()
            dsb_qty_by_pid: Dict[int, Decimal] = {}
            dsb_price_by_pid: Dict[int, Decimal] = {}

            for itm, ci in paired_items:
                prod = products_map.get(itm.product_id)
                if not prod:
                    continue

                b_price = ci.get("buy_price", itm.buy_price or float(prod.buy_price))
                if b_price > 0:
                    prod.buy_price = b_price # Update harga beli terkini

                line_sub = ci.get("subtotal", round(float(itm.received_qty or 0.0) * float(b_price or 0.0), 2))
                item_tax = ci.get("tax_amount", 0.0)

                exp_d = None
                if getattr(itm, "expiry_date", None):
                    try:
                        exp_d = datetime.strptime(str(itm.expiry_date).strip()[:10], "%Y-%m-%d").date()
                    except Exception:
                        exp_d = None

                raw_prod_rack = getattr(prod, "rack_id", None)
                target_rack_id = (
                    itm.rack_shelf_id
                    if itm.rack_shelf_id is not None
                    else (raw_prod_rack if raw_prod_rack in store_rack_ids else None)
                )
                gr_detail = GoodsReceiptDetail(
                    receipt_id=new_gr.id,
                    product_id=itm.product_id,
                    rack_shelf_id=target_rack_id,
                    received_qty=itm.received_qty,
                    buy_price=b_price,
                    subtotal=line_sub,
                    tax_amount=item_tax,
                    batch_no=(getattr(itm, "batch_no", None) or "").strip() or None,
                    expiry_date=exp_d,
                    notes=itm.notes
                )
                db.add(gr_detail)

                # 1. Perbarui rata-rata bergerak & stok dari cache terkunci
                rec_qty_dec = Decimal(str(itm.received_qty))
                receive_cost(
                    db=db,
                    store_id=payload.store_id,
                    product_id=itm.product_id,
                    qty=rec_qty_dec,
                    unit_price=b_price,
                    pac_cache=pac_cache,
                )
                stock_key = (itm.product_id, target_rack_id)
                stock_rec = stocks_by_key.get(stock_key)
                if stock_rec:
                    stock_rec.stock_qty += rec_qty_dec
                    stock_rec.updated_at = now_gr
                else:
                    stock_rec = ProductStock(
                        product_id=itm.product_id,
                        warehouse_store_id=payload.store_id,
                        rack_shelf_id=target_rack_id,
                        stock_qty=rec_qty_dec,
                        updated_at=now_gr
                    )
                    db.add(stock_rec)
                    stocks_by_key[stock_key] = stock_rec

                # 3. Catat Stock Movement (PURCHASE_RECEIPT) - Audit Ledger Invariant
                mov_no = f"MOV-BPB-{now_gr.strftime('%Y%m%d%H%M%S%f')[:17]}-{itm.product_id}-{uuid.uuid4().hex[:6].upper()}"
                db.add(StockMovement(
                    movement_no=mov_no,
                    product_id=itm.product_id,
                    to_store_id=payload.store_id,
                    to_rack_id=target_rack_id,
                    qty=rec_qty_dec,
                    unit_cost=b_price,
                    movement_type=MovementTypeEnum.PURCHASE_RECEIPT,
                    reference_no=receipt_no,
                    notes=f"Penerimaan BPB #{receipt_no} dari Supplier ID {supplier_id}. Surat Jalan: {payload.delivery_note_no or '-'}",
                    created_by=current_user.id
                ))

                dsb_qty_by_pid[itm.product_id] = dsb_qty_by_pid.get(itm.product_id, Decimal("0.000")) + rec_qty_dec
                dsb_price_by_pid[itm.product_id] = Decimal(str(b_price or prod.buy_price or 0.0))

                # 3. Update Qty Received pada PO Detail jika ada (alokasi berurutan agar aman untuk PO dengan baris duplikat)
                if payload.po_id:
                    po_dets = po_dets_by_pid.get(itm.product_id, [])
                    rem_alloc = rec_qty_dec
                    for idx_d, po_det in enumerate(po_dets):
                        if rem_alloc <= Decimal("0.000"):
                            break
                        if idx_d == len(po_dets) - 1:
                            po_det.received_qty += rem_alloc
                            rem_alloc = Decimal("0.000")
                        else:
                            cap = max(Decimal("0.000"), to_decimal(po_det.ordered_qty) - to_decimal(po_det.received_qty))
                            take = min(rem_alloc, cap)
                            if take > Decimal("0.000"):
                                po_det.received_qty += take
                                rem_alloc -= take

            # 3.5 Real-time sinkronisasi snapshot DailyStockBalance hari berjalan (batched)
            if dsb_qty_by_pid:
                try:
                    dsb_pids = sorted(dsb_qty_by_pid.keys())
                    with db.begin_nested():
                        existing_dsb: Dict[int, DailyStockBalance] = {}
                        for i in range(0, len(dsb_pids), 500):
                            for row in db.query(DailyStockBalance).filter(
                                DailyStockBalance.store_id == payload.store_id,
                                DailyStockBalance.product_id.in_(dsb_pids[i:i + 500]),
                                DailyStockBalance.balance_date == rec_date,
                            ).order_by(DailyStockBalance.product_id.asc()).with_for_update().all():
                                existing_dsb[row.product_id] = row

                        for pid, dsb_row in existing_dsb.items():
                            add_q = dsb_qty_by_pid[pid]
                            dsb_row.purchase_qty = to_decimal(dsb_row.purchase_qty or 0) + add_q
                            dsb_row.total_in_qty = to_decimal(dsb_row.total_in_qty or 0) + add_q
                            dsb_row.closing_qty = to_decimal(dsb_row.closing_qty or 0) + add_q
                            dsb_row.total_cost_value = dsb_row.closing_qty * to_decimal(dsb_row.buy_price or 0)
                            dsb_row.updated_at = now_gr

                        missing_dsb_pids = [pid for pid in dsb_pids if pid not in existing_dsb]
                        if missing_dsb_pids:
                            prev_closing: Dict[int, Decimal] = {}
                            for i in range(0, len(missing_dsb_pids), 500):
                                chunk = missing_dsb_pids[i:i + 500]
                                prev_subq = (
                                    db.query(
                                        DailyStockBalance.product_id.label("pid"),
                                        func.max(DailyStockBalance.balance_date).label("max_dt"),
                                    )
                                    .filter(
                                        DailyStockBalance.store_id == payload.store_id,
                                        DailyStockBalance.product_id.in_(chunk),
                                        DailyStockBalance.balance_date < rec_date,
                                    )
                                    .group_by(DailyStockBalance.product_id)
                                    .subquery()
                                )
                                for p_id, cl_val in (
                                    db.query(DailyStockBalance.product_id, DailyStockBalance.closing_qty)
                                    .join(
                                        prev_subq,
                                        (DailyStockBalance.product_id == prev_subq.c.pid)
                                        & (DailyStockBalance.balance_date == prev_subq.c.max_dt),
                                    )
                                    .filter(DailyStockBalance.store_id == payload.store_id)
                                    .all()
                                ):
                                    prev_closing[p_id] = to_decimal(cl_val or 0)

                            db.add_all([
                                DailyStockBalance(
                                    store_id=payload.store_id,
                                    product_id=pid,
                                    balance_date=rec_date,
                                    opening_qty=prev_closing.get(pid, Decimal("0.000")),
                                    purchase_qty=dsb_qty_by_pid[pid],
                                    sales_return_qty=0,
                                    opname_surplus_qty=0,
                                    transfer_in_qty=0,
                                    other_in_qty=0,
                                    total_in_qty=dsb_qty_by_pid[pid],
                                    sales_qty=0,
                                    purchase_return_qty=0,
                                    damage_loss_qty=0,
                                    opname_deficit_qty=0,
                                    transfer_out_qty=0,
                                    other_out_qty=0,
                                    total_out_qty=0,
                                    closing_qty=prev_closing.get(pid, Decimal("0.000")) + dsb_qty_by_pid[pid],
                                    buy_price=dsb_price_by_pid[pid],
                                    total_cost_value=(prev_closing.get(pid, Decimal("0.000")) + dsb_qty_by_pid[pid]) * dsb_price_by_pid[pid],
                                )
                                for pid in missing_dsb_pids
                            ])
                            db.flush()
                except OperationalError:
                    raise
                except Exception as dsb_err:
                    logger.warning(f"[BPB-LEDGER] Gagal update snapshot DailyStockBalance: {dsb_err}")

            # 4. Update status PO jika seluruh item telah diterima (po & po_dets_all sudah dikunci FOR UPDATE)
            po_lock = po
            if po_lock:
                all_received = True
                has_received = False
                for d in po_dets_all:
                    if d.received_qty > 0:
                        has_received = True
                    if d.received_qty < d.ordered_qty:
                        all_received = False

                if all_received:
                    po_lock.status = POStatusEnum.RECEIVED
                elif has_received:
                    po_lock.status = POStatusEnum.PARTIAL_RECEIVED

            # 5. Hook Atomik: Catat Utang Usaha (Accounts Payable) jika termin adalah TEMPO
            is_tempo = False
            po_ref = po_lock or po
            supp = (po_ref.supplier if po_ref else None) or db.query(Supplier).filter(Supplier.id == supplier_id).first()

            if po_ref and po_ref.payment_term:
                term_str = getattr(po_ref.payment_term, "value", str(po_ref.payment_term)).upper()
                if term_str == "TEMPO" or po_ref.payment_term == PaymentTermEnum.TEMPO:
                    is_tempo = True
            elif not po_ref:
                term_str = (getattr(payload, "payment_term", None) or "TEMPO").strip().upper()
                if term_str == "TEMPO":
                    is_tempo = True

            new_gr.is_cash_settlement = not is_tempo

            if is_tempo:
                due_dt = None
                if po_ref and po_ref.payment_due_date:
                    due_dt = po_ref.payment_due_date
                elif getattr(payload, "payment_due_date", None):
                    try:
                        due_dt = datetime.strptime(str(payload.payment_due_date).strip()[:10], "%Y-%m-%d").date()
                    except Exception:
                        due_dt = None

                if not due_dt:
                    terms_days = supp.payment_terms_days if (supp and supp.payment_terms_days) else 30
                    due_dt = rec_date + timedelta(days=terms_days)

                po_str = f" (PO: {po_ref.po_no})" if po_ref else " (Penerimaan Langsung Tanpa PO)"
                ap_record = AccountsPayable(
                    payable_no=f"AP-{receipt_no}",
                    store_id=payload.store_id,
                    supplier_id=supplier_id,
                    purchase_order_id=po_ref.id if po_ref else None,
                    goods_receipt_id=new_gr.id,
                    invoice_date=rec_date,
                    due_date=due_dt,
                    total_amount=gr_grand_total,
                    paid_amount=0.00,
                    discount_amount=0.00,
                    remaining_amount=gr_grand_total,
                    status=DebtStatusEnum.UNPAID,
                    notes=(
                        f"Utang tempo penerimaan barang BPB #{receipt_no}{po_str}"
                        + (f" termasuk PPN masukan {gr_tax_percent:g}% = Rp {gr_tax_amount:,.2f}".replace(",", ".")
                           if gr_tax_amount > 0 else "")
                    ),
                    created_by=current_user.id
                )
                db.add(ap_record)
                db.flush()

            # 6. Auto-Journaling GL Hook (Double-Entry Engine: Persediaan D, PPN Masukan D, Utang K)
            post_from_goods_receipt(db=db, receipt=new_gr, user_id=current_user.id)

            db.commit()
            db.refresh(new_gr)

            return {
                "message": f"Penerimaan Barang '{receipt_no}' berhasil diproses & stok gudang telah bertambah.",
                "id": new_gr.id,
                "receipt_no": receipt_no,
                "po_no": new_gr.po_no,
                "subtotal": gr_subtotal,
                "dpp": gr_dpp,
                "tax_percent": gr_tax_percent,
                "tax_amount": gr_tax_amount,
                "grand_total": gr_grand_total,
            }

        except IntegrityError as ie:
            db.rollback()
            if payload.idempotency_key and "idempotency_key" in str(ie).lower():
                winning_gr = db.query(GoodsReceipt).filter(GoodsReceipt.idempotency_key == payload.idempotency_key).first()
                if winning_gr:
                    return {
                        "message": f"Penerimaan Barang '{winning_gr.receipt_no}' telah diproses oleh request simultan (Concurrent Idempotency Resolution).",
                        "id": winning_gr.id,
                        "receipt_no": winning_gr.receipt_no
                    }
            ie_lower = str(ie).lower()
            if attempt < max_retries - 1 and any(k in ie_lower for k in ("receipt_no", "payable_no", "movement_no", "unique", "duplicate entry")):
                time.sleep(0.05 * (attempt + 1))
                continue
            logger.error(f"[BPB] IntegrityError saat membuat BPB: {ie}", exc_info=True)
            raise HTTPException(status_code=409, detail="Terjadi benturan data / nomor Penerimaan Barang (BPB) pada database. Silakan coba kembali.")
        except ValueError as ve:
            db.rollback()
            raise HTTPException(status_code=400, detail=str(ve))
        except Exception:
            db.rollback()
            raise


def _format_return_dict(ret: PurchaseReturn) -> dict:
    items = []
    for d in ret.details:
        prod = d.product
        items.append({
            "id": d.id,
            "product_id": d.product_id,
            "product_name": prod.name if prod else "-",
            "barcode": prod.barcode if prod else "-",
            "unit": prod.unit if prod else "PCS",
            "return_qty": float(d.return_qty),
            "buy_price": float(d.buy_price),
            "subtotal": float(d.subtotal),
            "tax_amount": float(getattr(d, "tax_amount", 0.0) or 0.0),
            "reason": d.reason or "-"
        })
    ret_tot = float(ret.total_amount or 0.0)
    ret_tax = float(getattr(ret, "tax_amount", 0.0) or 0.0)
    return {
        "id": ret.id,
        "return_no": ret.return_no,
        "receipt_id": ret.receipt_id,
        "receipt_no": ret.goods_receipt.receipt_no if ret.goods_receipt else "-",
        "po_id": ret.po_id,
        "supplier_id": ret.supplier_id,
        "supplier_code": ret.supplier.code if ret.supplier else "-",
        "supplier_name": ret.supplier.name if ret.supplier else "-",
        "supplier_phone": ret.supplier.phone if ret.supplier else "-",
        "return_date": str(ret.return_date),
        "total_amount": ret_tot,
        "tax_percent": float(getattr(ret, "tax_percent", 0.0) or 0.0),
        "tax_amount": ret_tax,
        "grand_total": round(ret_tot + ret_tax, 2),
        "reason": ret.reason or "-",
        "notes": ret.notes or "-",
        "processed_by": ret.user.full_name if ret.user else "-",
        "items": items
    }

@router.get("/returns")
def list_purchase_returns(
    store_id: Optional[int] = None,
    supplier_id: Optional[int] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    q: Optional[str] = None,
    page: Optional[int] = Query(None, ge=1, description="Nomor halaman (1-based)"),
    limit: Optional[int] = Query(None, ge=1, le=500, description="Jumlah data per halaman"),
    summary: bool = False,
    current_user: User = Depends(require_permission(["purchase_return", "report_purchase_return"])),
    db: Session = Depends(get_db)
):
    query = db.query(PurchaseReturn).outerjoin(PurchaseReturn.supplier).outerjoin(PurchaseReturn.user).options(
        selectinload(PurchaseReturn.details).joinedload(PurchaseReturnDetail.product),
        joinedload(PurchaseReturn.goods_receipt),
        joinedload(PurchaseReturn.supplier),
        joinedload(PurchaseReturn.user),
    )
    store_id = resolve_scoped_store_id(current_user, store_id)
    if store_id:
        query = query.filter(PurchaseReturn.store_id == store_id)
    if supplier_id:
        query = query.filter(PurchaseReturn.supplier_id == supplier_id)

    if start_date:
        try:
            sd = datetime.strptime(start_date.strip(), "%Y-%m-%d").date()
            query = query.filter(PurchaseReturn.return_date >= sd)
        except ValueError:
            raise HTTPException(status_code=400, detail="Format start_date harus YYYY-MM-DD")

    if end_date:
        try:
            ed = datetime.strptime(end_date.strip(), "%Y-%m-%d").date()
            query = query.filter(PurchaseReturn.return_date <= ed)
        except ValueError:
            raise HTTPException(status_code=400, detail="Format end_date harus YYYY-MM-DD")

    if q and q.strip():
        search_kw = f"%{q.strip()}%"
        query = query.filter(
            or_(
                PurchaseReturn.return_no.ilike(search_kw),
                PurchaseReturn.notes.ilike(search_kw),
                PurchaseReturn.reason.ilike(search_kw),
                Supplier.name.ilike(search_kw),
                Supplier.code.ilike(search_kw),
                User.full_name.ilike(search_kw)
            )
        )

    if summary:
        base_subq = query.with_entities(
            PurchaseReturn.id.label("id"),
            PurchaseReturn.total_amount.label("total_amount"),
            PurchaseReturn.tax_amount.label("tax_amount"),
        ).subquery()
        agg_hdr = db.query(
            func.count(base_subq.c.id).label("cnt"),
            func.coalesce(func.sum(base_subq.c.total_amount), 0).label("amt"),
            func.coalesce(func.sum(base_subq.c.tax_amount), 0).label("tax"),
        ).first()
        tot_qty = db.query(func.coalesce(func.sum(PurchaseReturnDetail.return_qty), 0)).join(
            base_subq, PurchaseReturnDetail.return_id == base_subq.c.id
        ).scalar() or 0
        tot_cnt = int(agg_hdr.cnt or 0) if agg_hdr else 0
        tot_amt_flt = float(agg_hdr.amt or 0) if agg_hdr else 0.0
        tot_tax_flt = float(agg_hdr.tax or 0) if agg_hdr else 0.0
        return {
            "total_count": tot_cnt,
            "total_qty": float(tot_qty or 0),
            "total_amount": tot_amt_flt,
            "total_tax_amount": tot_tax_flt,
            "grand_total": round(tot_amt_flt + tot_tax_flt, 2)
        }

    query = query.order_by(desc(PurchaseReturn.return_date), desc(PurchaseReturn.id))
    total_count = None
    page_val = page if isinstance(page, int) else None
    limit_val = limit if isinstance(limit, int) else None
    if page_val is not None:
        total_count = query.count()
        eff_limit = limit_val or 50
        query = query.offset((page_val - 1) * eff_limit).limit(eff_limit)
    elif limit_val is not None and limit_val > 0:
        query = query.limit(limit_val)
    else:
        query = query.limit(1000)

    returns = query.all()
    results = [_format_return_dict(ret) for ret in returns]
    if page_val is not None:
        eff_limit = limit_val or 50
        total_pages = max(1, (total_count + eff_limit - 1) // eff_limit)
        return {
            "total_count": total_count,
            "page": page_val,
            "limit": eff_limit,
            "total_pages": total_pages,
            "items": results
        }
    return results

@router.get("/returns/{return_id}")
def get_purchase_return_detail(
    return_id: int,
    current_user: User = Depends(require_permission(["purchase_return", "report_purchase_return"])),
    db: Session = Depends(get_db)
):
    ret = db.query(PurchaseReturn).options(
        selectinload(PurchaseReturn.details).joinedload(PurchaseReturnDetail.product),
        joinedload(PurchaseReturn.goods_receipt),
        joinedload(PurchaseReturn.supplier),
        joinedload(PurchaseReturn.user),
    ).filter(PurchaseReturn.id == return_id).first()
    if not ret:
        raise HTTPException(status_code=404, detail=f"Dokumen Retur Pembelian #{return_id} tidak ditemukan")
    enforce_store_access(current_user, ret.store_id)
    return _format_return_dict(ret)

@router.post("/returns")
@retry_on_db_deadlock(max_retries=3, base_delay=0.05)
def create_purchase_return(
    payload: PurchaseReturnCreateSchema,
    current_user: User = Depends(require_permission("purchase_return")),
    db: Session = Depends(get_db)
):
    enforce_store_access(current_user, payload.store_id, "Akses ditolak: Anda hanya dapat mencatat retur pembelian untuk cabang toko Anda sendiri!")
    # CONC-003: Idempotency Protection for Purchase Return (Evaluasi awal sebelum validasi state)
    if payload.idempotency_key:
        existing_ret = db.query(PurchaseReturn).filter(PurchaseReturn.idempotency_key == payload.idempotency_key).first()
        if existing_ret:
            enforce_store_access(current_user, existing_ret.store_id)
            if payload.store_id and existing_ret.store_id != payload.store_id:
                raise HTTPException(status_code=409, detail="Idempotency key sudah digunakan oleh retur pembelian cabang lain!")
            ext_total = float(existing_ret.total_amount or 0.0)
            ext_tax = float(existing_ret.tax_amount or 0.0)
            return {
                "message": f"Retur Pembelian '{existing_ret.return_no}' telah diproses sebelumnya (Idempotent Resolution).",
                "id": existing_ret.id,
                "return_no": existing_ret.return_no,
                "tax_percent": float(existing_ret.tax_percent or 0.0),
                "tax_amount": ext_tax,
                "grand_total": round(ext_total + ext_tax, 2)
            }

    if not payload.receipt_id:
        raise HTTPException(status_code=400, detail="Retur pembelian wajib merujuk ke dokumen Bukti Penerimaan Barang (BPB) resmi!")

    gr = db.query(GoodsReceipt).filter(GoodsReceipt.id == payload.receipt_id).first()
    if not gr:
        raise HTTPException(status_code=404, detail=f"Dokumen BPB ID #{payload.receipt_id} tidak ditemukan!")
    enforce_store_access(current_user, gr.store_id)

    if not payload.items:
        raise HTTPException(status_code=400, detail="Daftar barang yang diretur tidak boleh kosong!")

    requested_qty_by_prod: Dict[int, Decimal] = {}
    for itm in payload.items:
        if itm.return_qty <= 0:
            raise HTTPException(status_code=400, detail="Jumlah retur harus lebih dari 0!")
        requested_qty_by_prod[itm.product_id] = requested_qty_by_prod.get(itm.product_id, Decimal("0.000")) + Decimal(str(itm.return_qty))

    from app.services.document_number_service import generate_procurement_number
    max_retries = 4

    for attempt in range(max_retries):
        try:
            use_salt = (attempt >= max_retries - 1)
            return_no = generate_procurement_number(
                db, "RET", store_id=payload.store_id, with_salt=use_salt
            )

            # Kunci dokumen BPB di dalam retry loop agar cek sisa retur bebas race condition
            gr = db.query(GoodsReceipt).filter(GoodsReceipt.id == payload.receipt_id).with_for_update().first()
            if not gr:
                raise HTTPException(status_code=404, detail=f"Dokumen BPB ID #{payload.receipt_id} tidak ditemukan!")
            if gr.store_id != payload.store_id:
                raise HTTPException(status_code=400, detail=f"Cabang retur (#{payload.store_id}) tidak cocok dengan cabang BPB (#{gr.store_id})!")

            gr_details = db.query(GoodsReceiptDetail).filter(GoodsReceiptDetail.receipt_id == gr.id).all()
            received_map: Dict[int, Decimal] = {}
            gr_max_price_map = {}
            for d in gr_details:
                received_map[d.product_id] = received_map.get(d.product_id, Decimal("0.000")) + Decimal(str(d.received_qty or 0))
                d_bp = to_decimal(getattr(d, "buy_price", 0) or 0)
                if d_bp > gr_max_price_map.get(d.product_id, ZERO_MONEY):
                    gr_max_price_map[d.product_id] = d_bp

            already_returned_rows = (
                db.query(
                    PurchaseReturnDetail.product_id,
                    func.coalesce(func.sum(PurchaseReturnDetail.return_qty), 0).label("returned_qty")
                )
                .join(PurchaseReturn, PurchaseReturn.id == PurchaseReturnDetail.return_id)
                .filter(
                    PurchaseReturn.receipt_id == gr.id,
                    PurchaseReturn.status != "CANCELLED"
                )
                .group_by(PurchaseReturnDetail.product_id)
                .all()
            )
            already_returned_map = {r.product_id: Decimal(str(r.returned_qty or 0)) for r in already_returned_rows}

            prods = db.query(Product).filter(Product.id.in_(list(requested_qty_by_prod.keys()))).all()
            prod_names = {p.id: p.name for p in prods}

            for prod_id, req_qty in requested_qty_by_prod.items():
                p_name = prod_names.get(prod_id, f"ID #{prod_id}")
                if prod_id not in received_map:
                    raise HTTPException(
                        status_code=400,
                        detail=f"Produk '{p_name}' tidak terdapat pada dokumen penerimaan barang (BPB #{gr.receipt_no})!"
                    )
                already_ret = already_returned_map.get(prod_id, Decimal("0.000"))
                received_qty = received_map[prod_id]
                remaining = received_qty - already_ret
                if remaining <= Decimal("0.000"):
                    raise HTTPException(
                        status_code=400,
                        detail=f"Produk '{p_name}' pada BPB '{gr.receipt_no}' sudah diretur seluruhnya ({already_ret}/{received_qty})!"
                    )
                if req_qty > remaining:
                    raise HTTPException(
                        status_code=400,
                        detail=(
                            f"Jumlah retur ({req_qty}) melebihi sisa kuantitas yang dapat diretur ({remaining}) "
                            f"untuk produk '{p_name}' pada BPB '{gr.receipt_no}' (Diterima: {received_qty}, Sudah diretur: {already_ret})!"
                        )
                    )

            store_rack_ids = {
                r[0] for r in db.query(RackShelf.id).filter(RackShelf.warehouse_store_id == payload.store_id).all()
            }
            for itm in payload.items:
                if itm.rack_shelf_id is not None and itm.rack_shelf_id not in store_rack_ids:
                    raise HTTPException(status_code=400, detail=f"Rak ID #{itm.rack_shelf_id} bukan milik cabang toko #{payload.store_id}!")

            # Sinkronkan supplier & PO dari dokumen BPB terkait
            supplier_id = gr.supplier_id
            po_id = gr.po_id

            ret_dt = get_today_wib()
            if payload.return_date:
                try:
                    ret_dt = datetime.strptime(payload.return_date.strip(), "%Y-%m-%d").date()
                except ValueError:
                    raise HTTPException(status_code=400, detail="Format return_date tidak valid (YYYY-MM-DD)")

            if ret_dt > get_today_wib():
                raise HTTPException(status_code=400, detail="Tanggal retur tidak boleh di masa depan!")

            if gr.receipt_date and ret_dt < gr.receipt_date:
                raise HTTPException(status_code=400, detail="Tanggal retur tidak boleh mendahului tanggal penerimaan barang (BPB)!")

            from app.services.journal_service import is_period_locked
            if is_period_locked(db, payload.store_id, ret_dt.year, ret_dt.month):
                raise HTTPException(
                    status_code=400,
                    detail=f"Periode {ret_dt.year}-{ret_dt.month:02d} sudah ditutup buku (EOM LOCKED). Tidak dapat mencatat Retur Pembelian."
                )

            for itm in payload.items:
                max_bp = gr_max_price_map.get(itm.product_id, ZERO_MONEY)
                if max_bp > ZERO_MONEY and to_decimal(itm.buy_price) > max_bp + Decimal("0.01"):
                    raise HTTPException(
                        status_code=400,
                        detail=f"Harga retur (Rp {to_decimal(itm.buy_price):,.2f}) melebihi harga beli BPB asal (Rp {max_bp:,.2f}) untuk produk ID #{itm.product_id}!"
                    )

            ret_product_ids = list({itm.product_id for itm in payload.items})
            ret_products_map = {}
            if ret_product_ids:
                ret_products_map = {p.id: p for p in db.query(Product).filter(Product.id.in_(ret_product_ids)).all()}

            total_amt = quantize_money(
                sum((to_decimal(itm.return_qty) * to_decimal(itm.buy_price) for itm in payload.items), ZERO_MONEY)
            )

            # ⚡ PPN-001 (FASE 5): PPN MASUKAN yang dibatalkan lewat retur pembelian (Nota Retur).
            # Warisi tarif PPN dari dokumen BPB terkait, namun paksa 0% bila supplier Non-PKP atau BPB asal bebas PPN.
            supp_obj = getattr(gr, "supplier", None) or db.query(Supplier).filter(Supplier.id == supplier_id).first()
            is_pkp_supp = bool(getattr(supp_obj, "is_pkp", False))
            gr_tax_pct = float(getattr(gr, "tax_percent", 0.0) or 0.0)
            if not is_pkp_supp or gr_tax_pct <= 0.0:
                ret_tax_percent = ZERO_MONEY
            else:
                ret_tax_percent = to_decimal(payload.tax_percent if payload.tax_percent is not None else gr_tax_pct)

            # ⚡ LOAD-001: DETERMINISTIC CANONICAL LOCK ORDERING & STRICT INVENTORY VALIDATION (NO SILENT CLIPPING)
            sorted_items = sorted(payload.items, key=lambda x: (payload.store_id, x.product_id, x.rack_shelf_id or 0))
            line_calcs = []
            ret_tax_amount = ZERO_MONEY
            for itm in sorted_items:
                prod = ret_products_map.get(itm.product_id)
                if not prod:
                    db.rollback()
                    raise HTTPException(status_code=400, detail=f"Produk ID {itm.product_id} tidak valid!")
                line_sub = quantize_money(to_decimal(itm.return_qty) * to_decimal(itm.buy_price))
                is_tax_item = bool(getattr(prod, "is_taxable", True))
                line_tax = (
                    quantize_money(line_sub * ret_tax_percent / Decimal("100"))
                    if (is_tax_item and ret_tax_percent > ZERO_MONEY)
                    else ZERO_MONEY
                )
                ret_tax_amount = quantize_money(ret_tax_amount + line_tax)
                line_calcs.append((itm, prod, line_sub, line_tax))
            ret_grand_total = quantize_money(total_amt + ret_tax_amount)

            new_ret = PurchaseReturn(
                return_no=return_no,
                idempotency_key=payload.idempotency_key,
                receipt_id=payload.receipt_id,
                po_id=po_id,
                store_id=payload.store_id,
                supplier_id=supplier_id,
                user_id=current_user.id,
                return_date=ret_dt,
                total_amount=total_amt,
                tax_percent=ret_tax_percent,
                tax_amount=ret_tax_amount,
                reason=payload.reason,
                notes=payload.notes,
                status="COMPLETED"
            )
            db.add(new_ret)
            db.flush()

            # Batch-lock ProductStock -> ProductAvgCost dalam urutan kanonik product_id ASC (INV-004)
            ret_pids = sorted({itm.product_id for itm, *_ in line_calcs})
            stocks_by_pid: Dict[int, List[ProductStock]] = {}
            stock_totals_by_pid: Dict[int, Decimal] = {}
            for i in range(0, len(ret_pids), 500):
                for s in db.query(ProductStock).filter(
                    ProductStock.warehouse_store_id == payload.store_id,
                    ProductStock.product_id.in_(ret_pids[i:i + 500]),
                ).order_by(ProductStock.product_id.asc(), ProductStock.id.asc()).with_for_update().all():
                    stocks_by_pid.setdefault(s.product_id, []).append(s)
                    stock_totals_by_pid[s.product_id] = stock_totals_by_pid.get(s.product_id, Decimal("0.000")) + to_decimal(s.stock_qty or 0)

            pac_cache = prefetch_avg_costs(
                db=db,
                store_id=payload.store_id,
                product_ids=ret_pids,
                for_update=True,
                products_map=ret_products_map,
                stock_totals=stock_totals_by_pid,
            )
            now_ret = get_now_wib_naive()
            ret_dsb_qty_by_pid: Dict[int, Decimal] = {}
            ret_dsb_price_by_pid: Dict[int, Decimal] = {}
            relieved_cost_total = ZERO_MONEY

            for itm, prod, line_sub, line_tax in line_calcs:

                raw_prod_rack = getattr(prod, "rack_id", None)
                target_rack_id = (
                    itm.rack_shelf_id
                    if itm.rack_shelf_id is not None
                    else (raw_prod_rack if raw_prod_rack in store_rack_ids else None)
                )
                ret_detail = PurchaseReturnDetail(
                    return_id=new_ret.id,
                    product_id=itm.product_id,
                    rack_shelf_id=target_rack_id,
                    return_qty=itm.return_qty,
                    buy_price=itm.buy_price,
                    subtotal=line_sub,
                    tax_amount=line_tax,
                    reason=itm.reason or payload.reason
                )
                db.add(ret_detail)

                # 1. Gunakan baris ProductStock terkunci & dukung potong lintas rak
                all_stocks = stocks_by_pid.get(itm.product_id, [])

                ret_qty_dec = Decimal(str(itm.return_qty))
                total_avail = sum((to_decimal(s.stock_qty or 0) for s in all_stocks), Decimal("0.000"))
                if total_avail < ret_qty_dec:
                    db.rollback()
                    raise HTTPException(
                        status_code=400,
                        detail=f"Stok tidak mencukupi untuk retur '{prod.name}' ({prod.barcode})! "
                               f"Tersedia: {total_avail} {prod.unit}, diminta retur: {itm.return_qty} {prod.unit}."
                    )

                # 1.5 Kurangi kuantitas persediaan moving average dari cache terkunci sebelum mutasi ProductStock
                relieved_cost = relieve_cost(
                    db=db,
                    store_id=payload.store_id,
                    product_id=itm.product_id,
                    qty=ret_qty_dec,
                    pac_cache=pac_cache,
                )
                relieved_cost_total = quantize_money(relieved_cost_total + to_decimal(relieved_cost or 0))

                # Prioritaskan rak target (jika ada), lalu potong sisanya dari rak lain yang masih berstok
                ordered_alloc = sorted(
                    all_stocks,
                    key=lambda s: (0 if s.rack_shelf_id == target_rack_id else 1, s.id),
                )
                rem_ret = ret_qty_dec
                for s_row in ordered_alloc:
                    if rem_ret <= Decimal("0.000"):
                        break
                    avail_here = to_decimal(s_row.stock_qty or 0)
                    if avail_here <= Decimal("0.000"):
                        continue
                    take_qty = min(avail_here, rem_ret)
                    s_row.stock_qty = avail_here - take_qty
                    s_row.updated_at = now_ret
                    rem_ret -= take_qty

                    # 2. Catat Stock Movement (SUPPLIER_RETURN) per rak terpotong - Audit Ledger Invariant
                    mov_no = f"MOV-RET-{now_ret.strftime('%Y%m%d%H%M%S%f')[:17]}-{itm.product_id}-{uuid.uuid4().hex[:6].upper()}"
                    db.add(StockMovement(
                        movement_no=mov_no,
                        product_id=itm.product_id,
                        from_store_id=payload.store_id,
                        from_rack_id=s_row.rack_shelf_id,
                        qty=-take_qty,
                        unit_cost=relieved_cost,
                        movement_type=MovementTypeEnum.SUPPLIER_RETURN,
                        reference_no=return_no,
                        notes=f"Retur Pembelian #{return_no} ke Supplier ID {supplier_id}. Alasan: {payload.reason or '-'}",
                        created_by=current_user.id
                    ))

                ret_dsb_qty_by_pid[itm.product_id] = ret_dsb_qty_by_pid.get(itm.product_id, Decimal("0.000")) + ret_qty_dec
                ret_dsb_price_by_pid[itm.product_id] = Decimal(str(itm.buy_price or prod.buy_price or 0.0))

            # 2.5 Real-time sinkronisasi snapshot DailyStockBalance hari berjalan untuk retur pembelian (-) (batched)
            if ret_dsb_qty_by_pid:
                try:
                    dsb_pids = sorted(ret_dsb_qty_by_pid.keys())
                    with db.begin_nested():
                        existing_dsb: Dict[int, DailyStockBalance] = {}
                        for i in range(0, len(dsb_pids), 500):
                            for row in db.query(DailyStockBalance).filter(
                                DailyStockBalance.store_id == payload.store_id,
                                DailyStockBalance.product_id.in_(dsb_pids[i:i + 500]),
                                DailyStockBalance.balance_date == ret_dt,
                            ).order_by(DailyStockBalance.product_id.asc()).with_for_update().all():
                                existing_dsb[row.product_id] = row

                        for pid, dsb_row in existing_dsb.items():
                            sub_q = ret_dsb_qty_by_pid[pid]
                            dsb_row.purchase_return_qty = to_decimal(dsb_row.purchase_return_qty or 0) + sub_q
                            dsb_row.total_out_qty = to_decimal(dsb_row.total_out_qty or 0) + sub_q
                            dsb_row.closing_qty = to_decimal(dsb_row.closing_qty or 0) - sub_q
                            dsb_row.total_cost_value = dsb_row.closing_qty * to_decimal(dsb_row.buy_price or 0)
                            dsb_row.updated_at = now_ret

                        missing_dsb_pids = [pid for pid in dsb_pids if pid not in existing_dsb]
                        if missing_dsb_pids:
                            prev_closing: Dict[int, Decimal] = {}
                            for i in range(0, len(missing_dsb_pids), 500):
                                chunk = missing_dsb_pids[i:i + 500]
                                prev_subq = (
                                    db.query(
                                        DailyStockBalance.product_id.label("pid"),
                                        func.max(DailyStockBalance.balance_date).label("max_dt"),
                                    )
                                    .filter(
                                        DailyStockBalance.store_id == payload.store_id,
                                        DailyStockBalance.product_id.in_(chunk),
                                        DailyStockBalance.balance_date < ret_dt,
                                    )
                                    .group_by(DailyStockBalance.product_id)
                                    .subquery()
                                )
                                for p_id, cl_val in (
                                    db.query(DailyStockBalance.product_id, DailyStockBalance.closing_qty)
                                    .join(
                                        prev_subq,
                                        (DailyStockBalance.product_id == prev_subq.c.pid)
                                        & (DailyStockBalance.balance_date == prev_subq.c.max_dt),
                                    )
                                    .filter(DailyStockBalance.store_id == payload.store_id)
                                    .all()
                                ):
                                    prev_closing[p_id] = to_decimal(cl_val or 0)

                            db.add_all([
                                DailyStockBalance(
                                    store_id=payload.store_id,
                                    product_id=pid,
                                    balance_date=ret_dt,
                                    opening_qty=prev_closing.get(pid, Decimal("0.000")),
                                    purchase_qty=0,
                                    sales_return_qty=0,
                                    opname_surplus_qty=0,
                                    transfer_in_qty=0,
                                    other_in_qty=0,
                                    total_in_qty=0,
                                    sales_qty=0,
                                    purchase_return_qty=ret_dsb_qty_by_pid[pid],
                                    damage_loss_qty=0,
                                    opname_deficit_qty=0,
                                    transfer_out_qty=0,
                                    other_out_qty=0,
                                    total_out_qty=ret_dsb_qty_by_pid[pid],
                                    closing_qty=prev_closing.get(pid, Decimal("0.000")) - ret_dsb_qty_by_pid[pid],
                                    buy_price=ret_dsb_price_by_pid[pid],
                                    total_cost_value=(prev_closing.get(pid, Decimal("0.000")) - ret_dsb_qty_by_pid[pid]) * ret_dsb_price_by_pid[pid],
                                )
                                for pid in missing_dsb_pids
                            ])
                            db.flush()
                except OperationalError:
                    raise
                except Exception as dsb_err:
                    logger.warning(f"[RETUR-LEDGER] Gagal update snapshot DailyStockBalance: {dsb_err}")

            # 3. Potong sisa Utang Usaha (Accounts Payable) jika BPB asal memiliki tagihan tempo
            ap_deduction_val = Decimal("0.00")
            if new_ret.receipt_id:
                ap_rec = db.query(AccountsPayable).filter(
                    AccountsPayable.goods_receipt_id == new_ret.receipt_id,
                    AccountsPayable.status.in_([DebtStatusEnum.UNPAID, DebtStatusEnum.PARTIAL])
                ).with_for_update().first()
                if not ap_rec and new_ret.po_id:
                    ap_rec = db.query(AccountsPayable).filter(
                        AccountsPayable.purchase_order_id == new_ret.po_id,
                        AccountsPayable.status.in_([DebtStatusEnum.UNPAID, DebtStatusEnum.PARTIAL])
                    ).with_for_update().first()
                if ap_rec:
                    ap_ret_curr = quantize_money(to_decimal(ap_rec.return_deduction_amount or 0))
                    ap_rem_curr = quantize_money(to_decimal(ap_rec.remaining_amount or 0))
                    deduction = quantize_money(min(ap_rem_curr, ret_grand_total))
                    ap_deduction_val = deduction
                    ap_rec.return_deduction_amount = quantize_money(ap_ret_curr + deduction)
                    ap_rec.notes = (ap_rec.notes or "") + f" | Retur #{return_no} potong Rp {float(deduction):,.2f}"
                    ap_rec.recalculate_status()
                else:
                    # Cek apakah AP asal sudah lunas (PAID) -> kelebihan/seluruh retur adalah pengembalian kas supplier, bukan utang negatif
                    paid_ap = db.query(AccountsPayable).filter(
                        AccountsPayable.goods_receipt_id == new_ret.receipt_id,
                        AccountsPayable.status == DebtStatusEnum.PAID,
                    ).first()
                    if not paid_ap and new_ret.po_id:
                        paid_ap = db.query(AccountsPayable).filter(
                            AccountsPayable.purchase_order_id == new_ret.po_id,
                            AccountsPayable.status == DebtStatusEnum.PAID,
                        ).first()
                    if paid_ap:
                        ap_deduction_val = Decimal("0.00")

            new_ret.ap_deduction_amount = ap_deduction_val
            db.flush()

            # 4. Auto-Journaling GL Hook (Double-Entry Engine: Utang D / Kas D, Persediaan K, PPN Masukan K, Selisih HPP)
            post_from_purchase_return(
                db=db,
                ret=new_ret,
                user_id=current_user.id,
                ap_deduction=ap_deduction_val,
                relieved_cost_total=relieved_cost_total,
            )

            db.commit()
            db.refresh(new_ret)

            return {
                "message": f"Retur Pembelian '{return_no}' berhasil diproses dan stok telah dipotong!",
                "id": new_ret.id,
                "return_no": return_no,
                "tax_percent": money_to_float(ret_tax_percent),
                "tax_amount": money_to_float(ret_tax_amount),
                "grand_total": money_to_float(ret_grand_total)
            }

        except IntegrityError as ie:
            db.rollback()
            if payload.idempotency_key and "idempotency_key" in str(ie).lower():
                winning_ret = db.query(PurchaseReturn).filter(PurchaseReturn.idempotency_key == payload.idempotency_key).first()
                if winning_ret:
                    win_total = float(winning_ret.total_amount or 0.0)
                    win_tax = float(winning_ret.tax_amount or 0.0)
                    return {
                        "message": f"Retur Pembelian '{winning_ret.return_no}' telah diproses oleh request simultan (Concurrent Idempotency Resolution).",
                        "id": winning_ret.id,
                        "return_no": winning_ret.return_no,
                        "tax_percent": float(winning_ret.tax_percent or 0.0),
                        "tax_amount": win_tax,
                        "grand_total": round(win_total + win_tax, 2)
                    }
            if attempt < max_retries - 1 and any(k in str(ie).lower() for k in ("return_no", "unique", "duplicate entry")):
                time.sleep(0.05 * (attempt + 1))
                continue
            logger.error(f"[RETUR BELI] IntegrityError saat membuat retur pembelian: {ie}", exc_info=True)
            raise HTTPException(status_code=409, detail="Terjadi benturan data / nomor Retur Pembelian pada database. Silakan coba kembali.")
        except ValueError as ve:
            db.rollback()
            raise HTTPException(status_code=400, detail=str(ve))
        except Exception:
            db.rollback()
            raise
