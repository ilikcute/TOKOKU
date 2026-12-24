import re
import logging
from datetime import datetime, date
from typing import List, Optional
from collections import defaultdict
from fastapi import APIRouter, Depends, HTTPException, status, Query, BackgroundTasks
from sqlalchemy.orm import Session
from sqlalchemy import or_, and_, desc, func
from sqlalchemy.exc import IntegrityError

from app.database import get_db
from app.models import Customer, CustomerTierEnum, Transaction, User, CustomerAuditLog, CustomerPointMutation
from app.schemas import (
    CustomerCreate, CustomerUpdate, CustomerAdjustPoints, CustomerOut,
    CustomerTierSummaryOut
)
from app.auth import get_current_user, require_permission, has_permission
from app.utils.timezone import get_today_wib, get_now_wib_naive
from app.services.document_number_service import generate_customer_code as svc_generate_customer_code

logger = logging.getLogger("tokoku.customer")

router = APIRouter(prefix="/api/customers", tags=["Customer & Loyalty Management"])

def normalize_phone(phone_str: str) -> str:
    """Normalize phone number to standard format (digits only, e.g. 08123456789)."""
    if not phone_str:
        return ""
    cleaned = re.sub(r"[^0-9+]", "", phone_str.strip())
    if cleaned.startswith("+62"):
        cleaned = "0" + cleaned[3:]
    elif cleaned.startswith("62"):
        cleaned = "0" + cleaned[2:]
    return cleaned

def mask_nik(nik: Optional[str]) -> Optional[str]:
    """Mask NIK to protect PII (misal: 3201********1234)."""
    if not nik or len(nik) < 8:
        return nik
    return nik[:4] + ("*" * (len(nik) - 8)) + nik[-4:]

def _can_view_customer_pii(user: Optional[User]) -> bool:
    role_name = (getattr(getattr(user, "role", None), "name", "") or "").strip().lower()
    return role_name == "admin" or (bool(getattr(user, "role", None)) and has_permission(user, "customer_pricing_manage"))

def sanitize_customer_out(cust: Customer, current_user: User) -> CustomerOut:
    """Serialize Customer ke CustomerOut dengan masking NIK bagi user non-admin / non-pricing."""
    out = CustomerOut.model_validate(cust)
    if not _can_view_customer_pii(current_user) and out.id_card_number:
        out.id_card_number = mask_nik(out.id_card_number)
    return out

def generate_customer_code(db: Session) -> str:
    """Generate next unique customer code in format CUST-XXXX (4 digits) via centralized document number service."""
    return svc_generate_customer_code(db)


# =============================================================================
# 1. CUSTOMERS CRUD
# =============================================================================

@router.get("/tiers/summary", response_model=CustomerTierSummaryOut)
def get_customer_tiers_summary(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Ringkasan tier & diskon member aman tanpa membocorkan NIK / PII pelanggan."""
    from app.config import CUSTOMER_TIER_DISCOUNTS
    has_active = db.query(Customer.id).filter(Customer.is_active == True).first() is not None
    return CustomerTierSummaryOut(
        has_active_members=has_active,
        tiers=CUSTOMER_TIER_DISCOUNTS
    )


@router.get("")
def list_customers(
    q: Optional[str] = None,
    tier: Optional[str] = None,
    is_active: Optional[bool] = None,
    sort_by: Optional[str] = "name",
    sort_dir: Optional[str] = "asc",
    page: Optional[int] = Query(None, ge=1, description="Nomor halaman (1-based)"),
    limit: Optional[int] = Query(None, ge=1, le=500, description="Jumlah data per halaman"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """List customers dengan multi-field search, tier filter, dan pagination server-side."""
    query = db.query(Customer)

    if is_active is not None:
        query = query.filter(Customer.is_active == is_active)

    if tier and tier != "ALL" and tier != "Semua Tier":
        try:
            tier_enum = CustomerTierEnum(tier.upper())
            query = query.filter(Customer.tier == tier_enum)
        except ValueError:
            pass

    if q and q.strip():
        search_fmt = f"%{q.strip()}%"
        phone_clean = normalize_phone(q.strip())
        phone_search = f"%{phone_clean}%" if phone_clean else search_fmt
        search_conds = [
            Customer.code.ilike(search_fmt),
            Customer.name.ilike(search_fmt),
            Customer.phone.ilike(phone_search),
            Customer.email.ilike(search_fmt),
            Customer.city.ilike(search_fmt),
            Customer.address.ilike(search_fmt),
        ]
        if _can_view_customer_pii(current_user):
            search_conds.append(Customer.id_card_number.ilike(search_fmt))
        query = query.filter(or_(*search_conds))

    _SORT_COLUMNS = {
        "code": Customer.code,
        "name": Customer.name,
        "phone": Customer.phone,
        "city": Customer.city,
        "tier": Customer.tier,
        "discount": Customer.discount_percent,
        "points": Customer.points_balance,
        "points_balance": Customer.points_balance,
        "spent": Customer.total_spent,
        "total_spent": Customer.total_spent,
        "transactions": Customer.total_transactions,
        "total_transactions": Customer.total_transactions,
        "last_trx": Customer.last_transaction_date,
        "latest": Customer.created_at,
    }
    sort_col_obj = _SORT_COLUMNS.get(sort_by, Customer.name)
    if sort_dir == "desc":
        query = query.order_by(desc(sort_col_obj), Customer.name.asc())
    else:
        query = query.order_by(sort_col_obj.asc(), Customer.name.asc())

    if page is not None and isinstance(page, int):
        total_count = query.count()
        eff_limit = limit if isinstance(limit, int) and limit > 0 else 50
        query = query.offset((page - 1) * eff_limit).limit(eff_limit)
        items = [sanitize_customer_out(c, current_user) for c in query.all()]
        return {
            "total_count": total_count,
            "page": page,
            "limit": eff_limit,
            "total_pages": max(1, (total_count + eff_limit - 1) // eff_limit),
            "items": items
        }

    eff_limit = min(limit, 500) if isinstance(limit, int) and limit > 0 else 100
    return [sanitize_customer_out(c, current_user) for c in query.limit(eff_limit).all()]


@router.get("/lookup/search", response_model=Optional[CustomerOut])
def lookup_customer(
    query_str: str = Query(..., alias="q"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Fast lookup for POS Cashier by phone number, member code, or NIK."""
    clean_q = query_str.strip()
    norm_phone = normalize_phone(clean_q)
    lookup_conds = [
        Customer.code == clean_q,
        Customer.phone == clean_q,
    ]
    if _can_view_customer_pii(current_user):
        lookup_conds.append(Customer.id_card_number == clean_q)
    if norm_phone:
        lookup_conds.append(Customer.phone == norm_phone)

    cust = db.query(Customer).filter(
        and_(
            Customer.is_active == True,
            or_(*lookup_conds)
        )
    ).first()

    if not cust:
        raise HTTPException(status_code=404, detail="Pelanggan / Member tidak ditemukan")
    return sanitize_customer_out(cust, current_user)


@router.get("/next-code")
def get_next_customer_code(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Menghasilkan kode unik pelanggan/member berikutnya secara urut (CUST-XXXX) via document_number_service."""
    return {"next_code": generate_customer_code(db)}


@router.get("/{customer_id}", response_model=CustomerOut)
def get_customer_detail(
    customer_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Get single customer detail."""
    cust = db.query(Customer).filter(Customer.id == customer_id).first()
    if not cust:
        raise HTTPException(status_code=404, detail="Data pelanggan tidak ditemukan")
    return sanitize_customer_out(cust, current_user)


@router.post("", response_model=CustomerOut)
def create_customer(
    payload: CustomerCreate,
    current_user: User = Depends(require_permission("master_customers")),
    db: Session = Depends(get_db)
):
    """Create new customer with strict uniqueness validation (phone, code, NIK)."""
    name_clean = payload.name.strip()
    phone_clean = normalize_phone(payload.phone)

    if not name_clean:
        raise HTTPException(status_code=400, detail="Nama pelanggan wajib diisi!")
    if not phone_clean:
        raise HTTPException(status_code=400, detail="Nomor HP/WhatsApp pelanggan wajib diisi!")

    # 1. Check duplicate phone
    existing_phone = db.query(Customer).filter(Customer.phone == phone_clean).first()
    if existing_phone:
        raise HTTPException(
            status_code=400,
            detail=f"Nomor HP '{phone_clean}' sudah terdaftar atas nama '{existing_phone.name}' ({existing_phone.code})!"
        )

    # 2. Resolve code
    is_auto_code = not (payload.code and payload.code.strip())
    code_clean = payload.code.strip().upper() if not is_auto_code else generate_customer_code(db)
    if not is_auto_code:
        existing_code = db.query(Customer).filter(Customer.code == code_clean).first()
        if existing_code:
            raise HTTPException(status_code=400, detail=f"Kode/Nomor member '{code_clean}' sudah digunakan!")

    # 3. Check duplicate NIK if provided
    nik_clean = payload.id_card_number.strip() if payload.id_card_number and payload.id_card_number.strip() else None
    if nik_clean:
        existing_nik = db.query(Customer).filter(Customer.id_card_number == nik_clean).first()
        if existing_nik:
            raise HTTPException(status_code=400, detail=f"Nomor KTP/NIK '{nik_clean}' sudah terdaftar atas nama '{existing_nik.name}'!")

    # 4. Resolve tier & default discount (Shielded by customer_pricing_manage)
    target_tier = None
    if payload.tier and payload.tier.strip():
        try:
            target_tier = CustomerTierEnum(payload.tier.strip().upper())
        except ValueError:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Tier pelanggan '{payload.tier}' tidak valid! Pilihan resmi: REGULAR, SILVER, GOLD, PLATINUM."
            )

    is_vip = target_tier is not None and target_tier != CustomerTierEnum.REGULAR
    has_disc = payload.discount_percent and float(payload.discount_percent) > 0.0
    if (is_vip or has_disc) and not has_permission(current_user, "customer_pricing_manage"):
        raise HTTPException(
            status_code=403,
            detail="Penetapan tier member VIP atau diskon khusus memerlukan izin 'customer_pricing_manage' (Admin/Supervisor)!"
        )

    tier_val = target_tier or CustomerTierEnum.REGULAR

    # Diskon khusus member; bila 0, POS memakai default tier (SILVER 2%, GOLD 5%, PLATINUM 10%).
    discount_val = float(payload.discount_percent or 0.0)

    # ⚡ SMART HYBRID POIN: 1 poin per kelipatan Rp 1.000 seragam untuk semua tier
    from app.config import DEFAULT_TIER_SPEND_PER_POINT
    default_spend_ratio = DEFAULT_TIER_SPEND_PER_POINT.get(tier_val, 1000.0)
    if payload.spend_per_point is not None and float(payload.spend_per_point) >= 100.0:
        spend_val = float(payload.spend_per_point)
        if abs(spend_val - default_spend_ratio) > 0.01 and not has_permission(current_user, "customer_pricing_manage"):
            raise HTTPException(
                status_code=403,
                detail="Kustomisasi ketentuan rasio poin belanja pelanggan memerlukan izin 'customer_pricing_manage' (Admin/Supervisor)!"
            )
    else:
        spend_val = default_spend_ratio

    is_sqlite = (db.bind.dialect.name == "sqlite") if db.bind else False
    cust = Customer(
        code=code_clean,
        name=name_clean,
        phone=phone_clean,
        email=payload.email.strip() if payload.email and payload.email.strip() else None,
        id_card_number=nik_clean,
        gender=payload.gender.strip().upper() if payload.gender else "L",
        birth_date=payload.birth_date,
        address=payload.address.strip() if payload.address and payload.address.strip() else None,
        city=payload.city.strip() if payload.city and payload.city.strip() else None,
        tier=tier_val,
        discount_percent=discount_val,
        spend_per_point=spend_val,
        points_balance=0,  # 🛡️ Poin awal selalu 0; penambahan hanya melalui adjust-points tercatat
        lifetime_points=0,
        total_spent=0.00,
        total_transactions=0,
        join_date=get_today_wib(),
        notes=payload.notes.strip() if payload.notes and payload.notes.strip() else None,
        is_active=True,
        is_synced=not is_sqlite
    )

    # ⚡ CONCURRENCY RESILIENCE: Retry otomatis jika terjadi race condition pada auto-generate code & penanganan human-friendly IntegrityError
    max_attempts = 5
    for attempt in range(max_attempts):
        try:
            db.add(cust)
            db.flush()
            valid_uid = current_user.id if getattr(current_user, "id", None) else None
            if valid_uid and not db.query(User.id).filter(User.id == valid_uid).first():
                valid_uid = None
            db.add(CustomerAuditLog(
                customer_id=cust.id,
                action="CREATE",
                field_name="profile",
                old_value=None,
                new_value=f"Tier: {cust.tier.value}, Disc: {float(cust.discount_percent or 0.0)}%",
                user_id=valid_uid
            ))
            db.commit()
            db.refresh(cust)
            return sanitize_customer_out(cust, current_user)
        except IntegrityError as ie:
            db.rollback()
            err_str = str(ie).lower()

            # Benturan nomor telepon (race condition)
            if "phone" in err_str:
                existing_p = db.query(Customer).filter(Customer.phone == phone_clean).first()
                p_name = existing_p.name if existing_p else "pelanggan lain"
                p_code = f" ({existing_p.code})" if existing_p else ""
                raise HTTPException(
                    status_code=400,
                    detail=f"Nomor HP '{phone_clean}' sudah terdaftar atas nama '{p_name}'{p_code}!"
                )

            # Benturan NIK / KTP (race condition)
            if nik_clean and ("id_card_number" in err_str or "nik" in err_str):
                existing_n = db.query(Customer).filter(Customer.id_card_number == nik_clean).first()
                n_name = existing_n.name if existing_n else "pelanggan lain"
                raise HTTPException(
                    status_code=400,
                    detail=f"Nomor KTP/NIK '{nik_clean}' sudah terdaftar atas nama '{n_name}'!"
                )

            # Benturan kode pelanggan: jika auto-code, lakukan retry dengan sequence baru
            if "code" in err_str or "duplicate" in err_str or "unique" in err_str:
                if is_auto_code and attempt < max_attempts - 1:
                    cust.code = generate_customer_code(db)
                    continue
                raise HTTPException(
                    status_code=400,
                    detail=f"Kode/Nomor member '{cust.code}' sudah digunakan!"
                )

            logger.error(f"[Customer Create IntegrityError]: {ie}", exc_info=True)
            raise HTTPException(
                status_code=400,
                detail=f"Gagal menyimpan pelanggan karena benturan data integritas database."
            )


@router.put("/{customer_id}", response_model=CustomerOut)
def update_customer(
    customer_id: int,
    payload: CustomerUpdate,
    current_user: User = Depends(require_permission("master_customers")),
    db: Session = Depends(get_db)
):
    """Update customer profile with uniqueness checking."""
    cust = db.query(Customer).filter(Customer.id == customer_id).with_for_update().first()
    if not cust:
        raise HTTPException(status_code=404, detail="Data pelanggan tidak ditemukan")

    audit_entries = []

    if payload.name is not None:
        name_clean = payload.name.strip()
        if not name_clean:
            raise HTTPException(status_code=400, detail="Nama pelanggan tidak boleh kosong!")
        if name_clean != cust.name:
            audit_entries.append(("UPDATE_PROFILE", "name", cust.name, name_clean))
            cust.name = name_clean

    if payload.phone is not None:
        phone_clean = normalize_phone(payload.phone)
        if not phone_clean:
            raise HTTPException(status_code=400, detail="Nomor HP/WhatsApp tidak boleh kosong!")
        # Check duplicate
        existing = db.query(Customer).filter(Customer.phone == phone_clean, Customer.id != customer_id).first()
        if existing:
            raise HTTPException(
                status_code=400,
                detail=f"Nomor HP '{phone_clean}' sudah digunakan oleh pelanggan '{existing.name}' ({existing.code})!"
            )
        if phone_clean != cust.phone:
            audit_entries.append(("UPDATE_PROFILE", "phone", cust.phone, phone_clean))
            cust.phone = phone_clean

    if payload.code is not None:
        code_clean = payload.code.strip().upper()
        if not code_clean:
            raise HTTPException(status_code=400, detail="Kode member tidak boleh kosong!")
        existing_code = db.query(Customer).filter(Customer.code == code_clean, Customer.id != customer_id).first()
        if existing_code:
            raise HTTPException(status_code=400, detail=f"Kode member '{code_clean}' sudah digunakan!")
        if code_clean != cust.code:
            audit_entries.append(("UPDATE_PROFILE", "code", cust.code, code_clean))
            cust.code = code_clean

    if payload.id_card_number is not None:
        nik_raw = payload.id_card_number.strip()
        if "*" not in nik_raw:  # Abaikan jika client mengirim kembali NIK yang termasker
            nik_clean = nik_raw if nik_raw else None
            if nik_clean != cust.id_card_number:
                if nik_clean:
                    existing_nik = db.query(Customer).filter(Customer.id_card_number == nik_clean, Customer.id != customer_id).first()
                    if existing_nik:
                        raise HTTPException(status_code=400, detail=f"Nomor NIK '{nik_clean}' sudah terdaftar atas nama '{existing_nik.name}'!")
                audit_entries.append(("UPDATE_PROFILE", "id_card_number", mask_nik(cust.id_card_number), mask_nik(nik_clean)))
                cust.id_card_number = nik_clean

    if payload.email is not None:
        cust.email = payload.email.strip() if payload.email and payload.email.strip() else None

    if payload.gender is not None:
        cust.gender = payload.gender.strip().upper() if payload.gender else "L"

    if payload.birth_date is not None:
        cust.birth_date = payload.birth_date

    if payload.address is not None:
        cust.address = payload.address.strip() if payload.address and payload.address.strip() else None

    if payload.city is not None:
        cust.city = payload.city.strip() if payload.city and payload.city.strip() else None

    if payload.tier is not None:
        try:
            target_tier = CustomerTierEnum(payload.tier.strip().upper())
        except ValueError:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Tier pelanggan '{payload.tier}' tidak valid! Pilihan resmi: REGULAR, SILVER, GOLD, PLATINUM."
            )
        if cust.tier != target_tier:
            if not has_permission(current_user, "customer_pricing_manage"):
                raise HTTPException(
                    status_code=403,
                    detail="Perubahan tier member pelanggan memerlukan izin 'customer_pricing_manage' (Admin/Supervisor)!"
                )
            audit_entries.append(("CHANGE_TIER", "tier", cust.tier.value if cust.tier else None, target_tier.value))
            cust.tier = target_tier

    if payload.discount_percent is not None:
        new_disc = float(payload.discount_percent)
        old_disc = float(cust.discount_percent or 0.0)
        if abs(new_disc - old_disc) > 0.01:
            if not has_permission(current_user, "customer_pricing_manage"):
                raise HTTPException(
                    status_code=403,
                    detail="Perubahan diskon khusus pelanggan memerlukan izin 'customer_pricing_manage' (Admin/Supervisor)!"
                )
            audit_entries.append(("CHANGE_DISCOUNT", "discount_percent", str(old_disc), str(new_disc)))
            cust.discount_percent = new_disc

    if payload.spend_per_point is not None:
        new_spend = max(100.0, float(payload.spend_per_point))
        old_spend = float(cust.spend_per_point or 1000.0)
        if abs(new_spend - old_spend) > 0.01:
            if not has_permission(current_user, "customer_pricing_manage"):
                raise HTTPException(
                    status_code=403,
                    detail="Perubahan ketentuan rasio poin belanja pelanggan memerlukan izin 'customer_pricing_manage' (Admin/Supervisor)!"
                )
            audit_entries.append(("CHANGE_SPEND_PER_POINT", "spend_per_point", str(old_spend), str(new_spend)))
            cust.spend_per_point = new_spend

    valid_uid = current_user.id if getattr(current_user, "id", None) else None

    if payload.points_balance is not None and payload.points_balance != cust.points_balance:
        if not has_permission(current_user, "customer_points_adjust"):
            raise HTTPException(
                status_code=403,
                detail="Perubahan saldo poin manual hanya dapat dilakukan oleh Admin/Supervisor melalui fitur Penyesuaian Poin!"
            )
        old_pts = int(cust.points_balance or 0)
        new_pts = int(payload.points_balance)
        cust.points_balance = new_pts
        audit_entries.append(("ADJUST_POINTS", "points_balance", str(old_pts), str(new_pts)))
        db.add(CustomerPointMutation(
            customer_id=cust.id,
            mutation_type="ADJUST",
            points_delta=new_pts - old_pts,
            balance_after=new_pts,
            reason="Penyesuaian poin via Edit Pelanggan",
            user_id=valid_uid,
        ))

    if payload.notes is not None:
        cust.notes = payload.notes.strip() if payload.notes and payload.notes.strip() else None

    if payload.is_active is not None and payload.is_active != cust.is_active:
        if not payload.is_active and cust.is_active:
            role_name = (getattr(getattr(current_user, "role", None), "name", "") or "").strip().lower()
            is_priv = role_name == "admin" or has_permission(current_user, "*")
            if not is_priv:
                if (cust.points_balance or 0) > 0:
                    raise HTTPException(
                        status_code=400,
                        detail=f"Tidak dapat menonaktifkan '{cust.name}'! Pelanggan masih memiliki saldo {cust.points_balance} poin loyalty."
                    )
                from app.models import AccountsReceivable, DebtStatusEnum
                open_ar = db.query(AccountsReceivable).filter(
                    AccountsReceivable.customer_id == customer_id,
                    AccountsReceivable.status.in_([DebtStatusEnum.UNPAID, DebtStatusEnum.PARTIAL]),
                    AccountsReceivable.remaining_amount > 0
                ).first()
                if open_ar:
                    raise HTTPException(
                        status_code=400,
                        detail=f"Tidak dapat menonaktifkan '{cust.name}'! Masih terdapat piutang terbuka senilai Rp {float(open_ar.remaining_amount):,.0f} (No: {open_ar.receivable_no})."
                    )
        action_name = "DEACTIVATE" if not payload.is_active else "ACTIVATE"
        audit_entries.append((action_name, "is_active", str(cust.is_active), str(payload.is_active)))
        cust.is_active = payload.is_active

    cust.updated_at = get_now_wib_naive()
    username = getattr(current_user, "username", "user")
    for action, f_name, o_val, n_val in audit_entries:
        db.add(CustomerAuditLog(
            customer_id=cust.id,
            action=action,
            field_name=f_name,
            old_value=str(o_val) if o_val is not None else None,
            new_value=str(n_val) if n_val is not None else None,
            user_id=valid_uid
        ))
        if f_name != "id_card_number":
            log_line = f"\n[{get_now_wib_naive().strftime('%Y-%m-%d %H:%M')}] {action}: {f_name} diubah dari '{o_val}' ke '{n_val}' oleh {username}"
            cust.notes = (cust.notes or "") + log_line

    try:
        db.commit()
        db.refresh(cust)
        return sanitize_customer_out(cust, current_user)
    except IntegrityError as ie:
        db.rollback()
        err_str = str(ie).lower()
        if "phone" in err_str:
            raise HTTPException(status_code=400, detail="Nomor HP yang dimasukkan sudah digunakan oleh pelanggan lain!")
        if "id_card_number" in err_str or "nik" in err_str:
            raise HTTPException(status_code=400, detail="Nomor KTP/NIK yang dimasukkan sudah terdaftar!")
        if "code" in err_str:
            raise HTTPException(status_code=400, detail="Kode member yang dimasukkan sudah digunakan!")
        raise HTTPException(status_code=400, detail="Gagal memperbarui data pelanggan karena benturan data duplikat.")


@router.delete("/{customer_id}")
def delete_customer(
    customer_id: int,
    force: bool = False,
    current_user: User = Depends(require_permission("master_customers")),
    db: Session = Depends(get_db)
):
    """Soft delete customer dengan proteksi sisa saldo poin dan piutang terbuka."""
    cust = db.query(Customer).filter(Customer.id == customer_id).first()
    if not cust:
        raise HTTPException(status_code=404, detail="Data pelanggan tidak ditemukan")
    if force:
        role_name = (getattr(getattr(current_user, "role", None), "name", "") or "").strip().lower()
        if role_name not in ("admin", "supervisor") and not has_permission(current_user, "*"):
            raise HTTPException(
                status_code=403,
                detail="Hanya Admin atau Supervisor yang berwenang menonaktifkan paksa pelanggan yang masih memiliki poin atau piutang terbuka!"
            )

    # 🛡️ Temuan 8: Cek saldo poin aktif
    if (cust.points_balance or 0) > 0 and not force:
        raise HTTPException(
            status_code=400,
            detail=f"Tidak dapat menonaktifkan '{cust.name}'! Pelanggan masih memiliki saldo {cust.points_balance} poin loyalty. Gunakan opsi penyesuaian poin terlebih dahulu atau konfirmasi force=true."
        )

    # 🛡️ Temuan 8: Cek piutang/kredit aktif
    from app.models import AccountsReceivable, DebtStatusEnum
    open_ar = db.query(AccountsReceivable).filter(
        AccountsReceivable.customer_id == customer_id,
        AccountsReceivable.status.in_([DebtStatusEnum.UNPAID, DebtStatusEnum.PARTIAL]),
        AccountsReceivable.remaining_amount > 0
    ).first()
    if open_ar and not force:
        raise HTTPException(
            status_code=400,
            detail=f"Tidak dapat menonaktifkan '{cust.name}'! Masih terdapat piutang terbuka senilai Rp {float(open_ar.remaining_amount):,.0f} (No: {open_ar.receivable_no}). Selesaikan piutang terlebih dahulu atau konfirmasi force=true."
        )

    cust.is_active = False
    cust.updated_at = get_now_wib_naive()
    username = getattr(current_user, "username", "user")
    log_line = f"\n[{get_now_wib_naive().strftime('%Y-%m-%d %H:%M')}] DEACTIVATE: Pelanggan dinonaktifkan oleh {username}"
    cust.notes = (cust.notes or "") + log_line

    valid_uid = current_user.id if getattr(current_user, "id", None) else None
    db.add(CustomerAuditLog(
        customer_id=cust.id,
        action="DEACTIVATE",
        field_name="is_active",
        old_value="True",
        new_value="False",
        user_id=valid_uid
    ))
    db.commit()
    return {"message": f"Data pelanggan '{cust.name}' ({cust.code}) berhasil dinonaktifkan"}


@router.post("/{customer_id}/adjust-points", response_model=CustomerOut)
def adjust_customer_points(
    customer_id: int,
    payload: CustomerAdjustPoints,
    current_user: User = Depends(require_permission("customer_points_adjust")),
    db: Session = Depends(get_db)
):
    """Adjust customer loyalty points balance with structured audit mutation."""
    cust = db.query(Customer).filter(Customer.id == customer_id).with_for_update().first()
    if not cust:
        raise HTTPException(status_code=404, detail="Data pelanggan tidak ditemukan")

    delta = payload.points_delta
    if delta == 0:
        raise HTTPException(status_code=400, detail="Nilai penyesuaian poin tidak boleh 0!")

    reason_clean = (payload.reason or "").strip()
    if len(reason_clean) < 3:
        raise HTTPException(status_code=400, detail="Alasan penyesuaian poin wajib diisi secara jelas (minimal 3 karakter)!")

    new_balance = cust.points_balance + delta
    if new_balance < 0:
        raise HTTPException(status_code=400, detail=f"Saldo poin tidak mencukupi (Saldo saat ini: {cust.points_balance}, Pengurangan: {abs(delta)})!")

    cust.points_balance = new_balance
    if delta > 0:
        cust.lifetime_points += delta

    log_note = f"\n[{get_now_wib_naive().strftime('%Y-%m-%d %H:%M')}] Penyesuaian poin ({'+' if delta > 0 else ''}{delta}) oleh {current_user.username}: {payload.reason}"
    cust.notes = (cust.notes or "") + log_note
    cust.updated_at = get_now_wib_naive()

    # ⚡ Catat mutasi poin terstruktur
    from app.models import CustomerPointMutation, User
    valid_user_id = None
    if current_user and getattr(current_user, "id", None):
        if db.query(User.id).filter(User.id == current_user.id).first():
            valid_user_id = current_user.id

    db.add(CustomerPointMutation(
        customer_id=cust.id,
        mutation_type="ADJUST",
        points_delta=delta,
        balance_after=new_balance,
        reason=reason_clean,
        user_id=valid_user_id,
        created_at=get_now_wib_naive()
    ))

    from app.utils.audit import record_audit_log
    record_audit_log(
        db, current_user, "CUSTOMER_POINTS_ADJUST", "customer", cust.id,
        f"Penyesuaian poin pelanggan '{cust.name}' delta={delta:+} -> saldo={new_balance} ({reason_clean})",
    )
    db.commit()
    db.refresh(cust)
    return sanitize_customer_out(cust, current_user)


@router.get("/{customer_id}/point-mutations")
def get_customer_point_mutations(
    customer_id: int,
    page: int = 1,
    limit: int = 50,
    current_user: User = Depends(require_permission(["master_customers", "pos"])),
    db: Session = Depends(get_db)
):
    """Riwayat audit mutasi poin loyalty member (EARN, REDEEM, RETURN, ADJUST)."""
    from sqlalchemy.orm import joinedload
    from app.models import CustomerPointMutation, Transaction

    cust = db.query(Customer).filter(Customer.id == customer_id).first()
    if not cust:
        raise HTTPException(status_code=404, detail="Data pelanggan tidak ditemukan")

    safe_page = max(1, int(page or 1))
    safe_limit = min(200, max(1, int(limit or 50)))
    base_q = db.query(CustomerPointMutation).filter(CustomerPointMutation.customer_id == customer_id)
    total_count = base_q.count()

    rows = (
        base_q.options(
            joinedload(CustomerPointMutation.transaction),
        )
        .order_by(CustomerPointMutation.created_at.desc(), CustomerPointMutation.id.desc())
        .offset((safe_page - 1) * safe_limit)
        .limit(safe_limit)
        .all()
    )

    user_ids = {r.user_id for r in rows if r.user_id}
    user_map = {}
    if user_ids:
        from app.models import User as UserModel
        user_map = {
            u.id: (u.full_name or u.username)
            for u in db.query(UserModel.id, UserModel.full_name, UserModel.username).filter(UserModel.id.in_(user_ids)).all()
        }

    items = []
    for r in rows:
        trx_obj = getattr(r, "transaction", None)
        items.append({
            "id": r.id,
            "customer_id": r.customer_id,
            "mutation_type": getattr(r, "mutation_type", "ADJUST") or "ADJUST",
            "points_delta": int(r.points_delta or 0),
            "balance_after": int(r.balance_after or 0),
            "reason": r.reason or "-",
            "transaction_id": getattr(r, "transaction_id", None),
            "transaction_no": trx_obj.transaction_no if trx_obj else "-",
            "user_id": r.user_id,
            "user_name": user_map.get(r.user_id, "-") if r.user_id else "Sistem",
            "created_at": r.created_at.strftime("%Y-%m-%d %H:%M:%S") if r.created_at else "-",
        })

    return {
        "customer": {
            "id": cust.id,
            "code": cust.code,
            "name": cust.name,
            "tier": cust.tier.value if hasattr(cust.tier, "value") else str(cust.tier or "REGULAR"),
            "points_balance": int(cust.points_balance or 0),
            "lifetime_points": int(cust.lifetime_points or 0),
            "spend_per_point": float(cust.spend_per_point or 1000.0),
        },
        "total_count": total_count,
        "page": safe_page,
        "limit": safe_limit,
        "total_pages": max(1, (total_count + safe_limit - 1) // safe_limit),
        "items": items,
    }


def sync_single_customer_stats(db: Session, cust: Customer) -> Customer:
    """Sinkronisasi total belanja, frekuensi transaksi, tanggal terakhir, dan saldo poin loyalty dari riwayat transaksi."""
    from sqlalchemy.orm import selectinload
    from app.models import Transaction, SalesReturn
    from app.utils.money import to_decimal, ZERO_MONEY, calculate_loyalty_points, extract_transaction_point_paid

    trxs = db.query(Transaction).options(
        selectinload(Transaction.payments)
    ).filter(
        Transaction.customer_id == cust.id,
        Transaction.status == "COMPLETED"
    ).order_by(Transaction.created_at.asc()).all()

    total_spent = ZERO_MONEY
    total_count = len(trxs)
    last_dt = None

    spend_ratio = max(100.0, float(getattr(cust, "spend_per_point", 1000.0) or 1000.0))
    trx_points = 0

    for t in trxs:
        g_total = to_decimal(t.grand_total)
        total_spent += g_total
        last_dt = t.created_at
        pt_paid = extract_transaction_point_paid(t)
        eligible = max(ZERO_MONEY, g_total - pt_paid)
        saved_earned = getattr(t, "points_earned", None)
        if saved_earned is not None and int(saved_earned or 0) > 0:
            trx_points += int(saved_earned)
        elif pt_paid > ZERO_MONEY and getattr(t, "points_redeemed", 0):
            # Transaksi bayar poin murni (0 poin baru) atau split: hitung dari porsi non-poin
            trx_points += calculate_loyalty_points(eligible, spend_ratio)
        else:
            trx_points += calculate_loyalty_points(eligible, spend_ratio)

    ret_sum_raw = db.query(func.coalesce(func.sum(SalesReturn.total_amount), 0)).filter(
        SalesReturn.customer_id == cust.id,
        SalesReturn.status == "COMPLETED",
    ).scalar()
    total_spent = max(ZERO_MONEY, total_spent - to_decimal(ret_sum_raw or 0))

    clawback_pts_raw = db.query(func.coalesce(func.sum(CustomerPointMutation.points_delta), 0)).filter(
        CustomerPointMutation.customer_id == cust.id,
        CustomerPointMutation.mutation_type == "EARN_CLAWBACK",
        CustomerPointMutation.points_delta < 0,
    ).scalar()
    trx_points = max(0, trx_points + int(clawback_pts_raw or 0))

    cust.total_spent = total_spent
    cust.total_transactions = total_count
    cust.last_transaction_date = last_dt
    if (cust.lifetime_points or 0) == 0 and (cust.points_balance or 0) == 0 and trx_points > 0:
        cust.points_balance = trx_points
        cust.lifetime_points = trx_points
    elif trx_points > 0 and (cust.lifetime_points or 0) < trx_points:
        pts_diff = trx_points - (cust.lifetime_points or 0)
        cust.points_balance = (cust.points_balance or 0) + pts_diff
        cust.lifetime_points = (cust.lifetime_points or 0) + pts_diff

    cust.updated_at = get_now_wib_naive()
    return cust


@router.post("/{customer_id}/recalculate-stats", response_model=CustomerOut)
def recalculate_customer_stats(
    customer_id: int,
    current_user: User = Depends(require_permission("customer_points_adjust")),
    db: Session = Depends(get_db)
):
    """Sinkronisasi ulang total belanja, transaksi, dan poin pelanggan dari riwayat transaksi."""
    cust = db.query(Customer).filter(Customer.id == customer_id).with_for_update().first()
    if not cust:
        raise HTTPException(status_code=404, detail="Data pelanggan tidak ditemukan")
    sync_single_customer_stats(db, cust)
    db.commit()
    db.refresh(cust)
    return sanitize_customer_out(cust, current_user)


def recalculate_customers_batch_optimized(db: Session, chunk_size: int = 200) -> int:
    """
    Eksekusi batch rekalkulasi statistik belanja dan poin seluruh member terdaftar.
    Menggunakan Single SQL Batch Aggregate & Chunked Processing (Mencegah N+1 Query).
    """
    from app.models import Transaction, TransactionPayment, PaymentMethodEnum, SalesReturn
    from app.utils.money import to_decimal, ZERO_MONEY, calculate_loyalty_points

    ret_rows = db.query(
        SalesReturn.customer_id,
        func.coalesce(func.sum(SalesReturn.total_amount), 0)
    ).filter(
        SalesReturn.status == "COMPLETED",
        SalesReturn.customer_id.isnot(None)
    ).group_by(SalesReturn.customer_id).all()
    ret_spent_map = {r[0]: to_decimal(r[1]) for r in ret_rows if r[0] is not None}

    # 1. Single SQL Aggregate untuk ringkasan belanja seluruh transaksi COMPLETED
    agg_rows = db.query(
        Transaction.customer_id,
        func.coalesce(func.sum(Transaction.grand_total), 0).label("total_spent"),
        func.count(Transaction.id).label("total_transactions"),
        func.max(Transaction.created_at).label("last_transaction_date")
    ).filter(
        Transaction.status == "COMPLETED",
        Transaction.customer_id.isnot(None)
    ).group_by(Transaction.customer_id).all()

    agg_map = {
        row[0]: {
            "total_spent": max(ZERO_MONEY, to_decimal(row[1]) - ret_spent_map.get(row[0], ZERO_MONEY)),
            "total_transactions": int(row[2]),
            "last_transaction_date": row[3]
        }
        for row in agg_rows if row[0] is not None
    }

    # 2. Proses pelanggan per chunk agar tidak memuat seluruh riwayat Transaction ke RAM sekaligus
    total_processed = 0
    now = get_now_wib_naive()
    eff_chunk = max(50, chunk_size)
    cust_ids_all = [row[0] for row in db.query(Customer.id).filter(Customer.id != 1, Customer.is_active == True).all()]

    for i in range(0, len(cust_ids_all), eff_chunk):
        id_chunk = cust_ids_all[i:i + eff_chunk]
        raw_trx_rows = db.query(
            Transaction.id,
            Transaction.customer_id,
            Transaction.grand_total,
            Transaction.payment_method,
            Transaction.points_redeemed,
            Transaction.points_earned,
        ).filter(
            Transaction.status == "COMPLETED",
            Transaction.customer_id.in_(id_chunk)
        ).all()

        split_ids = [r[0] for r in raw_trx_rows if r[3] == PaymentMethodEnum.SPLIT]
        point_split_map = {}
        if split_ids:
            for tid, amt in db.query(
                TransactionPayment.transaction_id,
                func.coalesce(func.sum(TransactionPayment.amount), 0)
            ).filter(
                TransactionPayment.transaction_id.in_(split_ids),
                TransactionPayment.payment_method == PaymentMethodEnum.POINT
            ).group_by(TransactionPayment.transaction_id).all():
                point_split_map[tid] = to_decimal(amt)

        cust_trxs_info = defaultdict(list)
        for tid, c_id, g_total, pm, pts_red, pts_earn in raw_trx_rows:
            if c_id is not None:
                pt_paid = to_decimal(pts_red or 0)
                if pt_paid <= ZERO_MONEY:
                    if pm == PaymentMethodEnum.POINT:
                        pt_paid = to_decimal(g_total)
                    elif pm == PaymentMethodEnum.SPLIT:
                        pt_paid = point_split_map.get(tid, ZERO_MONEY)
                cust_trxs_info[c_id].append((to_decimal(g_total), pt_paid, pts_earn))

        clawback_map = {
            cid: int(delta_sum or 0)
            for cid, delta_sum in db.query(
                CustomerPointMutation.customer_id,
                func.coalesce(func.sum(CustomerPointMutation.points_delta), 0)
            ).filter(
                CustomerPointMutation.customer_id.in_(id_chunk),
                CustomerPointMutation.mutation_type == "EARN_CLAWBACK",
                CustomerPointMutation.points_delta < 0,
            ).group_by(CustomerPointMutation.customer_id).all()
        }

        customers = db.query(Customer).filter(
            Customer.id.in_(sorted(id_chunk))
        ).order_by(Customer.id.asc()).with_for_update().all()
        for cust in customers:
            stats = agg_map.get(cust.id)
            if stats:
                cust.total_spent = stats["total_spent"]
                cust.total_transactions = stats["total_transactions"]
                cust.last_transaction_date = stats["last_transaction_date"]
            else:
                cust.total_spent = ZERO_MONEY
                cust.total_transactions = 0
                cust.last_transaction_date = None

            spend_ratio = max(100.0, float(getattr(cust, "spend_per_point", 1000.0) or 1000.0))
            trx_points = 0
            for g_tot, pt_paid, pts_earn in cust_trxs_info.get(cust.id, []):
                if pts_earn is not None and int(pts_earn or 0) > 0:
                    trx_points += int(pts_earn)
                else:
                    eligible = max(ZERO_MONEY, g_tot - pt_paid)
                    trx_points += calculate_loyalty_points(eligible, spend_ratio)
            trx_points = max(0, trx_points + clawback_map.get(cust.id, 0))

            if (cust.lifetime_points or 0) == 0 and (cust.points_balance or 0) == 0 and trx_points > 0:
                cust.points_balance = trx_points
                cust.lifetime_points = trx_points
            elif trx_points > 0 and (cust.lifetime_points or 0) < trx_points:
                pts_diff = trx_points - (cust.lifetime_points or 0)
                cust.points_balance = (cust.points_balance or 0) + pts_diff
                cust.lifetime_points = (cust.lifetime_points or 0) + pts_diff

            cust.updated_at = now
            total_processed += 1

        db.commit()

    return total_processed


def run_background_customer_recalculate(chunk_size: int = 200):
    """Worker fungsi background task dengan database session independen."""
    from app.database import SessionLocal
    db = SessionLocal()
    try:
        count = recalculate_customers_batch_optimized(db, chunk_size=chunk_size)
        logger.info(f"Background recalculate customer stats selesai untuk {count} pelanggan.")
    except Exception as e:
        logger.error(f"Gagal mengeksekusi background customer recalculate: {e}")
    finally:
        db.close()


@router.post("/recalculate-all")
def recalculate_all_customers_stats(
    background_tasks: BackgroundTasks,
    async_mode: bool = Query(False, description="Jika true, jalankan pemrosesan di background task tanpa memblokir request"),
    chunk_size: int = Query(200, ge=1, le=5000, description="Ukuran batch chunk commit bertahap"),
    current_user: User = Depends(require_permission("customer_points_adjust")),
    db: Session = Depends(get_db)
):
    """
    Sinkronisasi ulang statistik belanja dan poin seluruh pelanggan terdaftar.

    OPTIMASI ENTERPRISE (Audit Low):
    1. Single SQL Batch Aggregate: Mengeliminasi N+1 query transaksi menjadi 1 agregasi SQL tunggal.
    2. Chunked Processing: Commit berkala per chunk_size untuk menjaga konsumsi memori dan lock DB.
    3. Asynchronous Background Task: Opsi async_mode=true untuk database skala enterprise dengan riwayat transaksi masif.
    """
    if async_mode:
        background_tasks.add_task(run_background_customer_recalculate, chunk_size=chunk_size)
        return {
            "message": "Proses sinkronisasi ulang statistik belanja & poin pelanggan telah dijadwalkan di latar belakang (Background Task).",
            "status": "PROCESSING",
            "async_mode": True
        }

    # Mode synchronous (default untuk kompatibilitas penuh dengan desktop client & testing)
    count = recalculate_customers_batch_optimized(db, chunk_size=chunk_size)
    return {
        "message": f"Berhasil menyinkronkan statistik belanja & poin untuk {count} pelanggan.",
        "count": count
    }


