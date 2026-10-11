import re
from datetime import datetime, date
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.orm import Session
from sqlalchemy import or_, and_, desc

from app.database import get_db
from app.models import Customer, CustomerTierEnum, Transaction, User
from app.schemas import (
    CustomerCreate, CustomerUpdate, CustomerAdjustPoints, CustomerOut
)
from app.auth import get_current_user, require_role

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

def generate_customer_code(db: Session) -> str:
    """Generate next unique customer code in format CUST-XXXX (4 digits)."""
    prefix = "CUST-"
    last_code_row = db.query(Customer.code).filter(Customer.code.like(f"{prefix}%")).order_by(Customer.id.desc()).first()
    if last_code_row and last_code_row[0]:
        try:
            seq = int(str(last_code_row[0]).split("-")[-1]) + 1
        except Exception:
            seq = db.query(Customer.id).count() + 1
    else:
        seq = 1
    
    while True:
        code_candidate = f"{prefix}{seq:04d}"
        exists = db.query(Customer.id).filter(Customer.code == code_candidate).first()
        if not exists:
            return code_candidate
        seq += 1


# =============================================================================
# 1. CUSTOMERS CRUD
# =============================================================================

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
        query = query.filter(
            or_(
                Customer.code.ilike(search_fmt),
                Customer.name.ilike(search_fmt),
                Customer.phone.ilike(phone_search),
                Customer.email.ilike(search_fmt),
                Customer.id_card_number.ilike(search_fmt),
                Customer.city.ilike(search_fmt),
                Customer.address.ilike(search_fmt)
            )
        )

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

    if page is not None:
        total_count = query.count()
        eff_limit = limit or 50
        query = query.offset((page - 1) * eff_limit).limit(eff_limit)
        items = [CustomerOut.model_validate(c) for c in query.all()]
        return {
            "total_count": total_count,
            "page": page,
            "limit": eff_limit,
            "total_pages": max(1, (total_count + eff_limit - 1) // eff_limit),
            "items": items
        }

    return query.all()


@router.get("/lookup/search", response_model=Optional[CustomerOut])
def lookup_customer(
    query_str: str = Query(..., alias="q"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Fast lookup for POS Cashier by phone number, member code, or NIK."""
    clean_q = query_str.strip()
    norm_phone = normalize_phone(clean_q)

    cust = db.query(Customer).filter(
        and_(
            Customer.is_active == True,
            or_(
                Customer.code == clean_q,
                Customer.phone == norm_phone,
                Customer.phone == clean_q,
                Customer.id_card_number == clean_q
            )
        )
    ).first()

    if not cust:
        raise HTTPException(status_code=404, detail="Pelanggan / Member tidak ditemukan")
    return cust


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
    return cust


@router.post("", response_model=CustomerOut)
def create_customer(
    payload: CustomerCreate,
    current_user: User = Depends(require_role(["Admin", "Supervisor", "Cashier"])),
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
    code_clean = payload.code.strip().upper() if payload.code and payload.code.strip() else generate_customer_code(db)
    existing_code = db.query(Customer).filter(Customer.code == code_clean).first()
    if existing_code:
        raise HTTPException(status_code=400, detail=f"Kode/Nomor member '{code_clean}' sudah digunakan!")

    # 3. Check duplicate NIK if provided
    nik_clean = payload.id_card_number.strip() if payload.id_card_number and payload.id_card_number.strip() else None
    if nik_clean:
        existing_nik = db.query(Customer).filter(Customer.id_card_number == nik_clean).first()
        if existing_nik:
            raise HTTPException(status_code=400, detail=f"Nomor KTP/NIK '{nik_clean}' sudah terdaftar atas nama '{existing_nik.name}'!")

    # 4. Resolve tier & default discount
    tier_val = CustomerTierEnum.REGULAR
    if payload.tier:
        try:
            tier_val = CustomerTierEnum(payload.tier.upper())
        except ValueError:
            tier_val = CustomerTierEnum.REGULAR

    discount_val = float(payload.discount_percent or 0.0)
    if discount_val == 0.0:
        if tier_val == CustomerTierEnum.SILVER:
            discount_val = 2.0
        elif tier_val == CustomerTierEnum.GOLD:
            discount_val = 5.0
        elif tier_val == CustomerTierEnum.PLATINUM:
            discount_val = 10.0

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
        points_balance=int(payload.points_balance or 0),
        lifetime_points=int(payload.points_balance or 0),
        total_spent=0.00,
        total_transactions=0,
        join_date=date.today(),
        notes=payload.notes.strip() if payload.notes and payload.notes.strip() else None,
        is_active=True
    )
    db.add(cust)
    db.commit()
    db.refresh(cust)
    return cust


@router.put("/{customer_id}", response_model=CustomerOut)
def update_customer(
    customer_id: int,
    payload: CustomerUpdate,
    current_user: User = Depends(require_role(["Admin", "Supervisor"])),
    db: Session = Depends(get_db)
):
    """Update customer profile with uniqueness checking."""
    cust = db.query(Customer).filter(Customer.id == customer_id).first()
    if not cust:
        raise HTTPException(status_code=404, detail="Data pelanggan tidak ditemukan")

    if payload.name is not None:
        name_clean = payload.name.strip()
        if not name_clean:
            raise HTTPException(status_code=400, detail="Nama pelanggan tidak boleh kosong!")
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
        cust.phone = phone_clean

    if payload.code is not None:
        code_clean = payload.code.strip().upper()
        if not code_clean:
            raise HTTPException(status_code=400, detail="Kode member tidak boleh kosong!")
        existing_code = db.query(Customer).filter(Customer.code == code_clean, Customer.id != customer_id).first()
        if existing_code:
            raise HTTPException(status_code=400, detail=f"Kode member '{code_clean}' sudah digunakan!")
        cust.code = code_clean

    if payload.id_card_number is not None:
        nik_clean = payload.id_card_number.strip() if payload.id_card_number.strip() else None
        if nik_clean:
            existing_nik = db.query(Customer).filter(Customer.id_card_number == nik_clean, Customer.id != customer_id).first()
            if existing_nik:
                raise HTTPException(status_code=400, detail=f"Nomor NIK '{nik_clean}' sudah terdaftar atas nama '{existing_nik.name}'!")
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
            cust.tier = CustomerTierEnum(payload.tier.upper())
        except ValueError:
            pass

    if payload.discount_percent is not None:
        cust.discount_percent = float(payload.discount_percent)

    if payload.points_balance is not None:
        cust.points_balance = int(payload.points_balance)

    if payload.notes is not None:
        cust.notes = payload.notes.strip() if payload.notes and payload.notes.strip() else None

    if payload.is_active is not None:
        cust.is_active = payload.is_active

    cust.updated_at = datetime.now()
    db.commit()
    db.refresh(cust)
    return cust


@router.delete("/{customer_id}")
def delete_customer(
    customer_id: int,
    current_user: User = Depends(require_role(["Admin"])),
    db: Session = Depends(get_db)
):
    """Soft delete customer."""
    cust = db.query(Customer).filter(Customer.id == customer_id).first()
    if not cust:
        raise HTTPException(status_code=404, detail="Data pelanggan tidak ditemukan")

    cust.is_active = False
    cust.updated_at = datetime.now()
    db.commit()
    return {"message": f"Data pelanggan '{cust.name}' ({cust.code}) berhasil dinonaktifkan"}


@router.post("/{customer_id}/adjust-points", response_model=CustomerOut)
def adjust_customer_points(
    customer_id: int,
    payload: CustomerAdjustPoints,
    current_user: User = Depends(require_role(["Admin", "Supervisor"])),
    db: Session = Depends(get_db)
):
    """Adjust customer loyalty points balance with audit reason."""
    cust = db.query(Customer).filter(Customer.id == customer_id).first()
    if not cust:
        raise HTTPException(status_code=404, detail="Data pelanggan tidak ditemukan")

    delta = payload.points_delta
    if delta == 0:
        raise HTTPException(status_code=400, detail="Nilai penyesuaian poin tidak boleh 0!")

    new_balance = cust.points_balance + delta
    if new_balance < 0:
        raise HTTPException(status_code=400, detail=f"Saldo poin tidak mencukupi (Saldo saat ini: {cust.points_balance}, Pengurangan: {abs(delta)})!")

    cust.points_balance = new_balance
    if delta > 0:
        cust.lifetime_points += delta

    log_note = f"\n[{datetime.now().strftime('%Y-%m-%d %H:%M')}] Penyesuaian poin ({'+' if delta > 0 else ''}{delta}): {payload.reason}"
    cust.notes = (cust.notes or "") + log_note
    cust.updated_at = datetime.now()

    db.commit()
    db.refresh(cust)
    return cust


def sync_single_customer_stats(db: Session, cust: Customer) -> Customer:
    """Sinkronisasi total belanja, frekuensi transaksi, tanggal terakhir, dan saldo poin loyalty dari riwayat transaksi."""
    from app.models import Transaction, CustomerTierEnum
    from app.utils.money import to_decimal, ZERO_MONEY

    trxs = db.query(Transaction).filter(
        Transaction.customer_id == cust.id,
        Transaction.status == "COMPLETED"
    ).order_by(Transaction.created_at.asc()).all()

    total_spent = ZERO_MONEY
    total_count = len(trxs)
    last_dt = None

    tier_mult_map = {
        CustomerTierEnum.REGULAR: 1.0,
        CustomerTierEnum.SILVER: 1.2,
        CustomerTierEnum.GOLD: 1.5,
        CustomerTierEnum.PLATINUM: 2.0,
    }
    tier_mult = tier_mult_map.get(cust.tier, 1.0)
    trx_points = 0

    for t in trxs:
        g_total = to_decimal(t.grand_total)
        total_spent += g_total
        last_dt = t.created_at
        trx_points += int((float(g_total) // 10000) * tier_mult)

    cust.total_spent = total_spent
    cust.total_transactions = total_count
    cust.last_transaction_date = last_dt
    if (cust.points_balance or 0) == 0 and trx_points > 0:
        cust.points_balance = trx_points
        cust.lifetime_points = max(cust.lifetime_points or 0, trx_points)
    elif trx_points > 0 and (cust.lifetime_points or 0) < trx_points:
        pts_diff = trx_points - (cust.lifetime_points or 0)
        cust.points_balance = (cust.points_balance or 0) + pts_diff
        cust.lifetime_points = (cust.lifetime_points or 0) + pts_diff

    cust.updated_at = datetime.now()
    return cust


@router.post("/{customer_id}/recalculate-stats", response_model=CustomerOut)
def recalculate_customer_stats(
    customer_id: int,
    current_user: User = Depends(require_role(["Admin", "Supervisor"])),
    db: Session = Depends(get_db)
):
    """Sinkronisasi ulang total belanja, transaksi, dan poin pelanggan dari riwayat transaksi."""
    cust = db.query(Customer).filter(Customer.id == customer_id).with_for_update().first()
    if not cust:
        raise HTTPException(status_code=404, detail="Data pelanggan tidak ditemukan")
    sync_single_customer_stats(db, cust)
    db.commit()
    db.refresh(cust)
    return cust


@router.post("/recalculate-all")
def recalculate_all_customers_stats(
    current_user: User = Depends(require_role(["Admin", "Supervisor"])),
    db: Session = Depends(get_db)
):
    """Sinkronisasi ulang statistik belanja dan poin seluruh pelanggan terdaftar."""
    # Hanya sinkronkan member toko non-dummy (ID != 1 / migrasi placeholder)
    customers = db.query(Customer).filter(Customer.id != 1, Customer.is_active == True).all()
    count = 0
    for cust in customers:
        sync_single_customer_stats(db, cust)
        count += 1
    db.commit()
    return {"message": f"Berhasil menyinkronkan statistik belanja & poin untuk {count} pelanggan."}

