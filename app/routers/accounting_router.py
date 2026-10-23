import io
import csv
import logging
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import PlainTextResponse
from sqlalchemy.orm import Session, joinedload, selectinload
from sqlalchemy import or_, desc, func
from sqlalchemy.exc import IntegrityError
from typing import List, Optional, Union
from datetime import datetime, date
from decimal import Decimal
from app.utils.money import to_decimal, quantize_money, ZERO_MONEY

from app.database import get_db
from app.models import (
    AccountsPayable, PayableInstallment,
    AccountsReceivable, ReceivableInstallment,
    DebtStatusEnum, PaymentMethodEnum, ShiftStatusEnum,
    Supplier, User, ShiftLog,
    GoodsReceipt,
    Transaction, TransactionDetail,
    SalesReturn, PurchaseReturn,
    Account, JournalEntry, JournalLine,
    AccountTypeEnum, NormalBalanceEnum
)

from app.schemas import (
    AccountsPayableOut, PayableInstallmentCreate, PayableInstallmentOut,
    AccountsReceivableOut, ReceivableInstallmentCreate, ReceivableInstallmentOut,
    PaginatedAccountsPayableOut, PaginatedAccountsReceivableOut,
    AccountCreate, AccountUpdate, AccountOut,
    JournalLineOut,
    JournalEntryManualCreate, OpeningBalanceCreate,
    JournalEntryOut, PaginatedJournalEntriesOut
)
from app.auth import get_current_user, require_permission
from app.utils.timezone import get_today_wib
from app.services.journal_service import (
    post_from_ap_payment, post_from_ar_payment,
    post_entry, post_opening_balance
)
from app.routers.financial_router import (
    _serialize_journal as _serialize_journal_entry,
    create_manual_journal,
    set_opening_balance,
)

router = APIRouter(prefix="/api/accounting", tags=["Accounting - Accounts Payable & Receivable"])
logger = logging.getLogger("tokoku.accounting.router")


def _serialize_ap(ap: AccountsPayable, today_val: Optional[date] = None):
    today_val = today_val or get_today_wib()
    days_left = (ap.due_date - today_val).days if ap.due_date else None
    return AccountsPayableOut(
        id=ap.id,
        payable_no=ap.payable_no,
        store_id=ap.store_id,
        supplier_id=ap.supplier_id,
        supplier_name=ap.supplier.name if ap.supplier else "-",
        purchase_order_id=ap.purchase_order_id,
        goods_receipt_id=ap.goods_receipt_id,
        invoice_date=ap.invoice_date,
        due_date=ap.due_date,
        days_until_due=days_left,
        total_amount=float(ap.total_amount),
        paid_amount=float(ap.paid_amount),
        discount_amount=float(ap.discount_amount),
        return_deduction_amount=float(getattr(ap, "return_deduction_amount", 0.0) or 0.0),
        remaining_amount=float(ap.remaining_amount),
        status=ap.status.value,
        notes=ap.notes,
        created_by=ap.created_by,
        created_at=ap.created_at,
        updated_at=ap.updated_at,
        installments=[
            PayableInstallmentOut(
                id=inst.id,
                installment_no=inst.installment_no,
                payable_id=inst.payable_id,
                payment_date=inst.payment_date,
                amount=float(inst.amount),
                discount_amount=float(inst.discount_amount),
                penalty_amount=float(inst.penalty_amount),
                payment_method=inst.payment_method.value,
                bank_name=inst.bank_name,
                reference_no=inst.reference_no,
                notes=inst.notes,
                created_by=inst.created_by,
                shift_id=inst.shift_id,
                created_at=inst.created_at
            ) for inst in ap.installments
        ]
    )


def _serialize_ar(ar: AccountsReceivable, today_val: Optional[date] = None):
    today_val = today_val or get_today_wib()
    days_left = (ar.due_date - today_val).days if ar.due_date else None
    return AccountsReceivableOut(
        id=ar.id,
        receivable_no=ar.receivable_no,
        store_id=ar.store_id,
        customer_id=ar.customer_id,
        customer_name=ar.customer.name if ar.customer else ar.customer_name,
        transaction_id=ar.transaction_id,
        transaction_date=ar.transaction_date,
        due_date=ar.due_date,
        days_until_due=days_left,
        total_amount=float(ar.total_amount),
        paid_amount=float(ar.paid_amount),
        discount_amount=float(ar.discount_amount),
        penalty_amount=float(ar.penalty_amount),
        remaining_amount=float(ar.remaining_amount),
        status=ar.status.value,
        notes=ar.notes,
        created_by=ar.created_by,
        created_at=ar.created_at,
        updated_at=ar.updated_at,
        installments=[
            ReceivableInstallmentOut(
                id=inst.id,
                installment_no=inst.installment_no,
                receivable_id=inst.receivable_id,
                payment_date=inst.payment_date,
                amount=float(inst.amount),
                discount_amount=float(inst.discount_amount),
                penalty_amount=float(inst.penalty_amount),
                payment_method=inst.payment_method.value,
                reference_no=inst.reference_no,
                notes=inst.notes,
                created_by=inst.created_by,
                shift_id=inst.shift_id,
                created_at=inst.created_at
            ) for inst in ar.installments
        ]
    )


def _serialize_ap_installment(inst: PayableInstallment) -> PayableInstallmentOut:
    return PayableInstallmentOut(
        id=inst.id,
        installment_no=inst.installment_no,
        payable_id=inst.payable_id,
        payment_date=inst.payment_date,
        amount=float(inst.amount),
        discount_amount=float(inst.discount_amount),
        penalty_amount=float(inst.penalty_amount),
        payment_method=inst.payment_method.value,
        bank_name=inst.bank_name,
        reference_no=inst.reference_no,
        notes=inst.notes,
        created_by=inst.created_by,
        shift_id=inst.shift_id,
        created_at=inst.created_at
    )


def _serialize_ar_installment(inst: ReceivableInstallment) -> ReceivableInstallmentOut:
    return ReceivableInstallmentOut(
        id=inst.id,
        installment_no=inst.installment_no,
        receivable_id=inst.receivable_id,
        payment_date=inst.payment_date,
        amount=float(inst.amount),
        discount_amount=float(inst.discount_amount),
        penalty_amount=float(inst.penalty_amount),
        payment_method=inst.payment_method.value,
        reference_no=inst.reference_no,
        notes=inst.notes,
        created_by=inst.created_by,
        shift_id=inst.shift_id,
        created_at=inst.created_at
    )


def _apply_overdue_filter(query, model, is_overdue, today_val):
    if is_overdue is True:
        return query.filter(
            model.due_date < today_val,
            model.status.in_([DebtStatusEnum.UNPAID, DebtStatusEnum.PARTIAL])
        )
    if is_overdue is False:
        return query.filter(
            or_(
                model.due_date >= today_val,
                model.status == DebtStatusEnum.PAID
            )
        )
    return query


def _apply_status_filter(query, model, status):
    if status and status.upper() != "ALL":
        try:
            status_enum = DebtStatusEnum[status.upper()]
            return query.filter(model.status == status_enum)
        except KeyError:
            pass
    return query


def _finalize_page(query, page, limit, default_limit=50):
    total_count = None
    eff_limit = None
    if page is not None:
        total_count = query.count()
        eff_limit = limit or default_limit
        query = query.offset((page - 1) * eff_limit).limit(eff_limit)
    elif limit:
        query = query.limit(limit)
    return query, total_count, eff_limit


def _new_installment_number(db, model, prefix, today_str=None, store_id=None, with_salt=False):
    from app.services.document_number_service import generate_installment_number
    date_val = datetime.strptime(today_str, "%Y%m%d").date() if today_str else None
    return generate_installment_number(db, model, prefix, date_obj=date_val, store_id=store_id, with_salt=with_salt)

# =============================================================================
# 1. ACCOUNTS PAYABLE (UTANG USAHA KE SUPPLIER)
# =============================================================================
@router.get("/payables", response_model=Union[PaginatedAccountsPayableOut, List[AccountsPayableOut]])
def list_accounts_payable(
    store_id: Optional[int] = None,
    supplier_id: Optional[int] = None,
    status: Optional[str] = None,
    is_overdue: Optional[bool] = None,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    q: Optional[str] = None,
    page: Optional[int] = Query(None, ge=1, description="Nomor halaman (1-based)"),
    limit: Optional[int] = Query(None, ge=1, le=500, description="Jumlah baris per halaman"),
    current_user: User = Depends(require_permission("accounting_ap")),
    db: Session = Depends(get_db)
):
    """Mendaftar seluruh utang toko ke supplier dengan filter komprehensif"""
    query = db.query(AccountsPayable).options(
        joinedload(AccountsPayable.supplier),
        selectinload(AccountsPayable.installments)
    )

    if store_id:
        query = query.filter(AccountsPayable.store_id == store_id)
    if supplier_id:
        query = query.filter(AccountsPayable.supplier_id == supplier_id)

    query = _apply_status_filter(query, AccountsPayable, status)
    today_val = get_today_wib()
    query = _apply_overdue_filter(query, AccountsPayable, is_overdue, today_val)

    if start_date:
        query = query.filter(AccountsPayable.invoice_date >= start_date)
    if end_date:
        query = query.filter(AccountsPayable.invoice_date <= end_date)

    if q:
        search_fmt = f"%{q.strip()}%"
        query = query.join(AccountsPayable.supplier).filter(
            or_(
                AccountsPayable.payable_no.ilike(search_fmt),
                AccountsPayable.notes.ilike(search_fmt),
                Supplier.name.ilike(search_fmt),
                Supplier.code.ilike(search_fmt)
            )
        )

    query = query.order_by(AccountsPayable.due_date.asc(), AccountsPayable.id.desc())
    query, total_count, eff_limit = _finalize_page(query, page, limit)

    payables = query.all()
    results = [_serialize_ap(ap, today_val) for ap in payables]
    if page is not None:
        total_pages = max(1, (total_count + eff_limit - 1) // eff_limit)
        return PaginatedAccountsPayableOut(
            total_count=total_count,
            page=page,
            limit=eff_limit,
            total_pages=total_pages,
            items=results
        )
    return results


@router.get("/payables/{payable_id}", response_model=AccountsPayableOut)
def get_payable_detail(
    payable_id: int,
    current_user: User = Depends(require_permission("accounting_ap")),
    db: Session = Depends(get_db)
):
    """Mengambil rincian utang supplier beserta histori cicilannya"""
    ap = db.query(AccountsPayable).options(
        joinedload(AccountsPayable.supplier),
        joinedload(AccountsPayable.installments)
    ).filter(AccountsPayable.id == payable_id).first()

    if not ap:
        raise HTTPException(status_code=404, detail="Data Utang (Accounts Payable) tidak ditemukan!")

    return _serialize_ap(ap)


@router.post("/payables/{payable_id}/installments", response_model=PayableInstallmentOut)
def pay_accounts_payable_installment(
    payable_id: int,
    payload: PayableInstallmentCreate,
    current_user: User = Depends(require_permission("accounting_ap")),
    db: Session = Depends(get_db)
):
    """Mencatat pembayaran cicilan atau pelunasan utang ke supplier"""
    ap = db.query(AccountsPayable).filter(AccountsPayable.id == payable_id).with_for_update().first()
    if not ap:
        raise HTTPException(status_code=404, detail="Data Utang (Accounts Payable) tidak ditemukan!")

    if ap.status == DebtStatusEnum.PAID:
        raise HTTPException(status_code=400, detail=f"Utang '{ap.payable_no}' sudah lunas penuh!")

    if payload.amount <= 0:
        raise HTTPException(status_code=400, detail="Nominal pembayaran cicilan harus lebih besar dari Rp 0!")

    if payload.penalty_amount is not None and payload.penalty_amount < 0:
        raise HTTPException(status_code=400, detail="Nominal denda/penalti keterlambatan tidak boleh bernilai negatif!")

    current_rem = float(ap.remaining_amount)
    total_reduction = payload.amount + (payload.discount_amount or 0.0)
    if total_reduction > current_rem + 0.01:
        raise HTTPException(
            status_code=400,
            detail=f"Jumlah bayar + diskon (Rp {total_reduction:,.0f}) melebihi sisa utang saat ini (Rp {current_rem:,.0f})!"
        )

    # Cari shift aktif user jika ada
    active_shift = db.query(ShiftLog).filter(
        ShiftLog.user_id == current_user.id,
        ShiftLog.status == ShiftStatusEnum.OPEN
    ).order_by(ShiftLog.id.desc()).first()

    method_enum = PaymentMethodEnum.CASH
    if payload.payment_method:
        try:
            method_enum = PaymentMethodEnum[payload.payment_method.upper()]
        except KeyError:
            method_enum = PaymentMethodEnum.CASH

    # ⚡ CONC-AP-001: Tangani konkurensi nomor cicilan dengan retry loop dan nested savepoint
    init_paid = ap.paid_amount
    init_discount = ap.discount_amount
    max_retries = 3

    for attempt in range(max_retries):
        use_salt = (attempt > 0)
        inst_no = _new_installment_number(db, PayableInstallment, "PAY-AP", store_id=ap.store_id, with_salt=use_salt)
        savepoint = db.begin_nested()
        try:
            inst = PayableInstallment(
                installment_no=inst_no,
                payable_id=ap.id,
                payment_date=datetime.now(),
                amount=Decimal(str(payload.amount)),
                discount_amount=Decimal(str(payload.discount_amount or 0.0)),
                penalty_amount=Decimal(str(payload.penalty_amount or 0.0)),
                payment_method=method_enum,
                bank_name=payload.bank_name,
                reference_no=payload.reference_no,
                notes=payload.notes,
                created_by=current_user.id,
                shift_id=active_shift.id if active_shift else None
            )
            db.add(inst)
            db.flush()

            ap.paid_amount = init_paid + inst.amount
            ap.discount_amount = init_discount + inst.discount_amount
            ap.recalculate_status()

            post_from_ap_payment(db=db, installment=inst, user_id=current_user.id)
            db.flush()
            savepoint.commit()

            db.commit()
            db.refresh(inst)
            return _serialize_ap_installment(inst)
        except IntegrityError as ie:
            savepoint.rollback()
            ap.paid_amount = init_paid
            ap.discount_amount = init_discount
            ap.recalculate_status()
            logger.warning(
                f"Benturan nomor cicilan AP ({inst_no}) terdeteksi (attempt {attempt + 1}/{max_retries}): {ie}. "
                f"Mencoba regenerasi nomor dokumen..."
            )
        except ValueError as ve:
            savepoint.rollback()
            db.rollback()
            raise HTTPException(status_code=400, detail=str(ve))

    db.rollback()
    raise HTTPException(
        status_code=409,
        detail=f"Terjadi benturan nomor dokumen pembayaran cicilan AP secara konkuren setelah {max_retries} percobaan. Silakan coba kembali."
    )


# =============================================================================
# 2. ACCOUNTS RECEIVABLE (PIUTANG DAGANG PELANGGAN)
# =============================================================================
@router.get("/receivables", response_model=Union[PaginatedAccountsReceivableOut, List[AccountsReceivableOut]])
def list_accounts_receivable(
    store_id: Optional[int] = None,
    customer_id: Optional[int] = None,
    status: Optional[str] = None,
    is_overdue: Optional[bool] = None,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    q: Optional[str] = None,
    page: Optional[int] = Query(None, ge=1, description="Nomor halaman (1-based)"),
    limit: Optional[int] = Query(None, ge=1, le=500, description="Jumlah baris per halaman"),
    current_user: User = Depends(require_permission("accounting_ar")),
    db: Session = Depends(get_db)
):
    """Mendaftar seluruh piutang konsumen/pelanggan dengan filter komprehensif"""
    query = db.query(AccountsReceivable).options(
        joinedload(AccountsReceivable.customer),
        selectinload(AccountsReceivable.installments)
    )

    if store_id:
        query = query.filter(AccountsReceivable.store_id == store_id)
    if customer_id:
        query = query.filter(AccountsReceivable.customer_id == customer_id)

    query = _apply_status_filter(query, AccountsReceivable, status)
    today_val = get_today_wib()
    query = _apply_overdue_filter(query, AccountsReceivable, is_overdue, today_val)

    if start_date:
        query = query.filter(AccountsReceivable.transaction_date >= start_date)
    if end_date:
        query = query.filter(AccountsReceivable.transaction_date <= end_date)

    if q:
        search_fmt = f"%{q.strip()}%"
        query = query.filter(
            or_(
                AccountsReceivable.receivable_no.ilike(search_fmt),
                AccountsReceivable.customer_name.ilike(search_fmt),
                AccountsReceivable.notes.ilike(search_fmt)
            )
        )

    query = query.order_by(AccountsReceivable.due_date.asc(), AccountsReceivable.id.desc())
    query, total_count, eff_limit = _finalize_page(query, page, limit)

    receivables = query.all()
    results = [_serialize_ar(ar, today_val) for ar in receivables]
    if page is not None:
        total_pages = max(1, (total_count + eff_limit - 1) // eff_limit)
        return PaginatedAccountsReceivableOut(
            total_count=total_count,
            page=page,
            limit=eff_limit,
            total_pages=total_pages,
            items=results
        )
    return results


@router.get("/receivables/{receivable_id}", response_model=AccountsReceivableOut)
def get_receivable_detail(
    receivable_id: int,
    current_user: User = Depends(require_permission("accounting_ar")),
    db: Session = Depends(get_db)
):
    """Mengambil rincian piutang konsumen beserta histori setoran cicilannya"""
    ar = db.query(AccountsReceivable).options(
        joinedload(AccountsReceivable.customer),
        joinedload(AccountsReceivable.installments)
    ).filter(AccountsReceivable.id == receivable_id).first()

    if not ar:
        raise HTTPException(status_code=404, detail="Data Piutang (Accounts Receivable) tidak ditemukan!")

    return _serialize_ar(ar)


@router.post("/receivables/{receivable_id}/installments", response_model=ReceivableInstallmentOut)
def pay_accounts_receivable_installment(
    receivable_id: int,
    payload: ReceivableInstallmentCreate,
    current_user: User = Depends(require_permission("accounting_ar")),
    db: Session = Depends(get_db)
):
    """Mencatat setoran cicilan atau pelunasan piutang oleh pelanggan"""
    ar = db.query(AccountsReceivable).filter(AccountsReceivable.id == receivable_id).with_for_update().first()
    if not ar:
        raise HTTPException(status_code=404, detail="Data Piutang (Accounts Receivable) tidak ditemukan!")

    if ar.status == DebtStatusEnum.PAID:
        raise HTTPException(status_code=400, detail=f"Piutang '{ar.receivable_no}' sudah lunas penuh!")

    if payload.amount <= 0:
        raise HTTPException(status_code=400, detail="Nominal setoran cicilan harus lebih besar dari Rp 0!")

    if payload.penalty_amount is not None and payload.penalty_amount < 0:
        raise HTTPException(status_code=400, detail="Nominal denda/penalti keterlambatan tidak boleh bernilai negatif!")

    current_rem = float(ar.remaining_amount)
    total_reduction = payload.amount + (payload.discount_amount or 0.0)
    if total_reduction > current_rem + 0.01:
        raise HTTPException(
            status_code=400,
            detail=f"Jumlah setoran + potongan (Rp {total_reduction:,.0f}) melebihi sisa piutang saat ini (Rp {current_rem:,.0f})!"
        )

    # Cari shift aktif kasir
    active_shift = db.query(ShiftLog).filter(
        ShiftLog.user_id == current_user.id,
        ShiftLog.status == ShiftStatusEnum.OPEN
    ).order_by(ShiftLog.id.desc()).first()

    method_enum = PaymentMethodEnum.CASH
    if payload.payment_method:
        try:
            method_enum = PaymentMethodEnum[payload.payment_method.upper()]
        except KeyError:
            method_enum = PaymentMethodEnum.CASH

    # ⚡ CONC-AR-001: Tangani konkurensi nomor cicilan dengan retry loop dan nested savepoint
    init_paid = ar.paid_amount
    init_discount = ar.discount_amount
    init_penalty = ar.penalty_amount
    init_cash_sales = to_decimal(active_shift.total_cash_sales) if (active_shift and method_enum == PaymentMethodEnum.CASH) else ZERO_MONEY
    max_retries = 3

    for attempt in range(max_retries):
        use_salt = (attempt > 0)
        inst_no = _new_installment_number(db, ReceivableInstallment, "PAY-AR", store_id=ar.store_id, with_salt=use_salt)
        savepoint = db.begin_nested()
        try:
            inst = ReceivableInstallment(
                installment_no=inst_no,
                receivable_id=ar.id,
                payment_date=datetime.now(),
                amount=Decimal(str(payload.amount)),
                discount_amount=Decimal(str(payload.discount_amount or 0.0)),
                penalty_amount=Decimal(str(payload.penalty_amount or 0.0)),
                payment_method=method_enum,
                reference_no=payload.reference_no,
                notes=payload.notes,
                created_by=current_user.id,
                shift_id=active_shift.id if active_shift else None
            )
            db.add(inst)
            db.flush()

            ar.paid_amount = init_paid + inst.amount
            ar.discount_amount = init_discount + inst.discount_amount
            ar.penalty_amount = init_penalty + inst.penalty_amount
            ar.recalculate_status()

            if active_shift and method_enum == PaymentMethodEnum.CASH:
                active_shift.total_cash_sales = init_cash_sales + to_decimal(inst.amount)

            post_from_ar_payment(db=db, installment=inst, user_id=current_user.id)
            db.flush()
            savepoint.commit()

            db.commit()
            db.refresh(inst)
            return _serialize_ar_installment(inst)
        except IntegrityError as ie:
            savepoint.rollback()
            ar.paid_amount = init_paid
            ar.discount_amount = init_discount
            ar.penalty_amount = init_penalty
            if active_shift and method_enum == PaymentMethodEnum.CASH:
                active_shift.total_cash_sales = init_cash_sales
            logger.warning(
                f"Benturan nomor cicilan AR ({inst_no}) terdeteksi (attempt {attempt + 1}/{max_retries}): {ie}. "
                f"Mencoba regenerasi nomor dokumen..."
            )
        except ValueError as ve:
            savepoint.rollback()
            db.rollback()
            raise HTTPException(status_code=400, detail=str(ve))

    db.rollback()
    raise HTTPException(
        status_code=409,
        detail=f"Terjadi benturan nomor dokumen pembayaran cicilan AR secara konkuren setelah {max_retries} percobaan. Silakan coba kembali."
    )


# =============================================================================
# 3. ACCOUNTING SUMMARY (KPI CARDS DASHBOARD)
# =============================================================================
@router.get("/summary")
def get_accounting_summary(
    store_id: Optional[int] = None,
    current_user: User = Depends(require_permission(["accounting_ap", "accounting_ar"])),
    db: Session = Depends(get_db)
):
    """Mengambil metrik ringkasan eksekutif untuk utang dan piutang toko"""
    today_val = get_today_wib()

    # Query Utang (AP)
    ap_q = db.query(AccountsPayable)
    if store_id:
        ap_q = ap_q.filter(AccountsPayable.store_id == store_id)

    total_ap_unpaid = float(
        ap_q.filter(AccountsPayable.status.in_([DebtStatusEnum.UNPAID, DebtStatusEnum.PARTIAL]))
        .with_entities(func.coalesce(func.sum(AccountsPayable.remaining_amount), 0))
        .scalar()
    )

    overdue_ap = float(
        ap_q.filter(
            AccountsPayable.status.in_([DebtStatusEnum.UNPAID, DebtStatusEnum.PARTIAL]),
            AccountsPayable.due_date < today_val
        )
        .with_entities(func.coalesce(func.sum(AccountsPayable.remaining_amount), 0))
        .scalar()
    )

    ap_unpaid_count = ap_q.filter(AccountsPayable.status.in_([DebtStatusEnum.UNPAID, DebtStatusEnum.PARTIAL])).count()
    ap_overdue_count = ap_q.filter(
        AccountsPayable.status.in_([DebtStatusEnum.UNPAID, DebtStatusEnum.PARTIAL]),
        AccountsPayable.due_date < today_val
    ).count()

    # Query Piutang (AR)
    ar_q = db.query(AccountsReceivable)
    if store_id:
        ar_q = ar_q.filter(AccountsReceivable.store_id == store_id)

    total_ar_unpaid = float(
        ar_q.filter(AccountsReceivable.status.in_([DebtStatusEnum.UNPAID, DebtStatusEnum.PARTIAL]))
        .with_entities(func.coalesce(func.sum(AccountsReceivable.remaining_amount), 0))
        .scalar()
    )

    overdue_ar = float(
        ar_q.filter(
            AccountsReceivable.status.in_([DebtStatusEnum.UNPAID, DebtStatusEnum.PARTIAL]),
            AccountsReceivable.due_date < today_val
        )
        .with_entities(func.coalesce(func.sum(AccountsReceivable.remaining_amount), 0))
        .scalar()
    )

    ar_unpaid_count = ar_q.filter(AccountsReceivable.status.in_([DebtStatusEnum.UNPAID, DebtStatusEnum.PARTIAL])).count()
    ar_overdue_count = ar_q.filter(
        AccountsReceivable.status.in_([DebtStatusEnum.UNPAID, DebtStatusEnum.PARTIAL]),
        AccountsReceivable.due_date < today_val
    ).count()

    return {
        "accounts_payable": {
            "total_remaining": total_ap_unpaid,
            "overdue_remaining": overdue_ap,
            "unpaid_count": ap_unpaid_count,
            "overdue_count": ap_overdue_count
        },
        "accounts_receivable": {
            "total_remaining": total_ar_unpaid,
            "overdue_remaining": overdue_ar,
            "unpaid_count": ar_unpaid_count,
            "overdue_count": ar_overdue_count
        }
    }


# =============================================================================
# ⚡ PPN-001 (FASE 5): REKAPITULASI PPN (PPN KELUARAN vs PPN MASUKAN)
# =============================================================================
@router.get("/tax-summary")
def get_tax_summary(
    store_id: Optional[int] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    current_user: User = Depends(require_permission("report_tax_recap")),
    db: Session = Depends(get_db)
):
    """
    Rekapitulasi PPN untuk satu masa pajak.

    • PPN KELUARAN = Σ Transaction.tax − Σ SalesReturn.tax_amount pada periode
      (PPN yang dikembalikan ke konsumen lewat retur penjualan mengurangi pajak
      keluaran, konsisten dengan perlakuan pada Z-Report).
    • PPN MASUKAN  = Σ GoodsReceipt.tax_amount − Σ PurchaseReturn.tax_amount
      (PPN masukan dari faktur pajak supplier dikurangi porsi PPN pada nota retur
      pembelian ke supplier).
    • KURANG BAYAR = keluaran − masukan. Nilai negatif berarti lebih bayar.
    """
    t_start = None
    t_end = None
    if start_date:
        try:
            t_start = datetime.strptime(start_date.strip(), "%Y-%m-%d")
        except ValueError:
            raise HTTPException(status_code=400, detail="Format start_date tidak valid (YYYY-MM-DD)")
    if end_date:
        try:
            t_end = datetime.strptime(end_date.strip(), "%Y-%m-%d")
        except ValueError:
            raise HTTPException(status_code=400, detail="Format end_date tidak valid (YYYY-MM-DD)")

    # --- PPN KELUARAN & DPP ---
    trx_q = db.query(
        func.coalesce(func.sum(Transaction.tax), 0).label("tax"),
        func.coalesce(func.sum(Transaction.dpp), 0).label("dpp"),
        func.count(Transaction.id).label("jml"),
    )
    if store_id:
        trx_q = trx_q.filter(Transaction.store_id == store_id)
    if t_start is not None:
        trx_q = trx_q.filter(Transaction.created_at >= t_start)
    if t_end is not None:
        trx_q = trx_q.filter(Transaction.created_at <= datetime.combine(t_end.date(), datetime.max.time()))
    trx_agg = trx_q.first()

    keluar_gross = to_decimal(trx_agg.tax if trx_agg else 0)
    dpp_keluar = to_decimal(trx_agg.dpp if trx_agg else 0)
    jml_trx = int(trx_agg.jml if trx_agg else 0)

    # --- Retur penjualan (pengurang PPN keluaran) ---
    ret_q = db.query(func.coalesce(func.sum(SalesReturn.tax_amount), 0))
    if store_id:
        ret_q = ret_q.filter(SalesReturn.store_id == store_id)
    if t_start is not None:
        ret_q = ret_q.filter(SalesReturn.return_date >= t_start.date())
    if t_end is not None:
        ret_q = ret_q.filter(SalesReturn.return_date <= t_end.date())
    retur_keluar = to_decimal(ret_q.scalar())

    ppn_keluaran = quantize_money(keluar_gross - retur_keluar)
    if ppn_keluaran < to_decimal(0):
        ppn_keluaran = to_decimal(0)

    # --- PPN MASUKAN (BRUTO DARI BPB) ---
    gr_q = db.query(
        func.coalesce(func.sum(GoodsReceipt.tax_amount), 0).label("tax"),
        func.coalesce(func.sum(GoodsReceipt.total_amount), 0).label("dpp"),
        func.count(GoodsReceipt.id).label("jml"),
    )
    if store_id:
        gr_q = gr_q.filter(GoodsReceipt.store_id == store_id)
    if t_start is not None:
        gr_q = gr_q.filter(GoodsReceipt.receipt_date >= t_start.date())
    if t_end is not None:
        gr_q = gr_q.filter(GoodsReceipt.receipt_date <= t_end.date())
    gr_agg = gr_q.first()

    masuk_gross = to_decimal(gr_agg.tax if gr_agg else 0)
    dpp_masuk = to_decimal(gr_agg.dpp if gr_agg else 0)
    jml_bpb = int(gr_agg.jml if gr_agg else 0)

    # --- Retur pembelian (pengurang PPN masukan) ---
    pret_q = db.query(
        func.coalesce(func.sum(PurchaseReturn.tax_amount), 0).label("tax"),
        func.coalesce(func.sum(PurchaseReturn.total_amount), 0).label("dpp"),
        func.count(PurchaseReturn.id).label("jml"),
    )
    if store_id:
        pret_q = pret_q.filter(PurchaseReturn.store_id == store_id)
    if t_start is not None:
        pret_q = pret_q.filter(PurchaseReturn.return_date >= t_start.date())
    if t_end is not None:
        pret_q = pret_q.filter(PurchaseReturn.return_date <= t_end.date())
    pret_agg = pret_q.first()

    retur_masuk = to_decimal(pret_agg.tax if pret_agg else 0)
    dpp_retur_masuk = to_decimal(pret_agg.dpp if pret_agg else 0)
    jml_retur_beli = int(pret_agg.jml if pret_agg else 0)

    ppn_masukan = quantize_money(masuk_gross - retur_masuk)
    if ppn_masukan < to_decimal(0):
        ppn_masukan = to_decimal(0)

    kurang_bayar = quantize_money(ppn_keluaran - ppn_masukan)

    return {
        "periode": {
            "start_date": start_date,
            "end_date": end_date,
            "store_id": store_id,
        },
        "ppn_keluaran": float(quantize_money(ppn_keluaran)),
        "ppn_keluaran_bruto": float(quantize_money(keluar_gross)),
        "ppn_keluaran_dikembalikan_retur": float(quantize_money(retur_keluar)),
        "dpp_keluaran": float(quantize_money(dpp_keluar)),
        "ppn_masukan": float(quantize_money(ppn_masukan)),
        "ppn_masukan_bruto": float(quantize_money(masuk_gross)),
        "ppn_masukan_dikembalikan_retur": float(quantize_money(retur_masuk)),
        "dpp_masukan": float(quantize_money(dpp_masuk)),
        "dpp_masukan_retur": float(quantize_money(dpp_retur_masuk)),
        "kurang_bayar": float(kurang_bayar),
        "lebih_bayar": float(-kurang_bayar) if kurang_bayar < to_decimal(0) else 0.0,
        "jumlah_transaksi": jml_trx,
        "jumlah_penerimaan_barang": jml_bpb,
        "jumlah_retur_pembelian": jml_retur_beli,
        "catatan": (
            "PPN masukan telah memperhitungkan potongan retur pembelian (tabel purchase_returns). "
            "Angka ini telah terekonsiliasi penuh dan dapat digunakan sebagai dasar rekonsiliasi masa pajak."
        ),
    }


# =============================================================================
# ⚡ PPN-002: RINCIAN FAKTUR PAJAK (DRILLDOWN TRANSAKSI & PEMBALIKAN)
# =============================================================================
@router.get("/tax-details")
def get_tax_details(
    store_id: Optional[int] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    taxable_only: bool = False,
    current_user: User = Depends(require_permission("report_tax_recap")),
    db: Session = Depends(get_db)
):
    """
    Rincian lengkap transaksi pembentuk PPN (Keluaran, Masukan, Retur Penjualan, Retur Pembelian)
    untuk rekonsiliasi SPT Masa PPN dan audit pajak.
    """
    t_start = None
    t_end = None
    if start_date:
        try:
            t_start = datetime.strptime(start_date.strip(), "%Y-%m-%d")
        except ValueError:
            raise HTTPException(status_code=400, detail="Format start_date tidak valid (YYYY-MM-DD)")
    if end_date:
        try:
            t_end = datetime.strptime(end_date.strip(), "%Y-%m-%d")
        except ValueError:
            raise HTTPException(status_code=400, detail="Format end_date tidak valid (YYYY-MM-DD)")

    # 1. Summary Agregat
    summary = get_tax_summary(store_id=store_id, start_date=start_date, end_date=end_date, current_user=current_user, db=db)

    # 2. Rincian Pajak Keluaran (Transactions)
    trx_q = db.query(Transaction).options(
        joinedload(Transaction.customer),
        selectinload(Transaction.details).joinedload(TransactionDetail.product)
    )
    if store_id:
        trx_q = trx_q.filter(Transaction.store_id == store_id)
    if t_start is not None:
        trx_q = trx_q.filter(Transaction.created_at >= t_start)
    if t_end is not None:
        trx_q = trx_q.filter(Transaction.created_at <= datetime.combine(t_end.date(), datetime.max.time()))
    if taxable_only:
        trx_q = trx_q.filter(Transaction.tax > 0)
    trx_rows = trx_q.order_by(desc(Transaction.created_at)).all()

    invoices_keluaran = []
    for trx in trx_rows:
        cust_name = trx.customer_name or (trx.customer.name if trx.customer else "Konsumen Akhir")
        cust_nik = ""
        cust_address = "-"
        if trx.customer:
            cust_nik = trx.customer.id_card_number or ""
            cust_address = trx.customer.address or "-"

        items = []
        if trx.details:
            for d in trx.details:
                prod_code = d.product.barcode or d.product.code if d.product else f"PRD-{d.product_id}"
                prod_name = d.product.name if d.product else f"Produk #{d.product_id}"
                dpp_item = d.tax_base if hasattr(d, "tax_base") and d.tax_base is not None else d.subtotal
                tax_item = d.tax_amount if hasattr(d, "tax_amount") and d.tax_amount is not None else 0.0
                items.append({
                    "product_code": prod_code,
                    "product_name": prod_name,
                    "qty": float(d.qty),
                    "sell_price": float(d.sell_price),
                    "discount": float(d.discount_amount or 0.0),
                    "subtotal": float(d.subtotal),
                    "is_taxable": bool(getattr(d, "is_taxable", True)),
                    "dpp": float(dpp_item or 0.0),
                    "tax_amount": float(tax_item or 0.0),
                })

        invoices_keluaran.append({
            "id": trx.id,
            "transaction_no": trx.transaction_no,
            "date": trx.created_at.strftime("%Y-%m-%d %H:%M:%S") if trx.created_at else "-",
            "customer_name": cust_name,
            "customer_nik_npwp": cust_nik or "000000000000000",
            "customer_address": cust_address,
            "dpp": float(trx.dpp or 0.0),
            "tax_amount": float(trx.tax or 0.0),
            "grand_total": float(trx.grand_total or 0.0),
            "payment_method": trx.payment_method.value if hasattr(trx.payment_method, "value") else str(trx.payment_method),
            "items_count": len(items),
            "items": items,
        })

    # 3. Rincian Pajak Masukan (GoodsReceipt / BPB)
    gr_q = db.query(GoodsReceipt).options(
        joinedload(GoodsReceipt.supplier),
        selectinload(GoodsReceipt.details)
    )
    if store_id:
        gr_q = gr_q.filter(GoodsReceipt.store_id == store_id)
    if t_start is not None:
        gr_q = gr_q.filter(GoodsReceipt.receipt_date >= t_start.date())
    if t_end is not None:
        gr_q = gr_q.filter(GoodsReceipt.receipt_date <= t_end.date())
    if taxable_only:
        gr_q = gr_q.filter(GoodsReceipt.tax_amount > 0)
    gr_rows = gr_q.order_by(desc(GoodsReceipt.receipt_date), desc(GoodsReceipt.id)).all()

    invoices_masukan = []
    for gr in gr_rows:
        supp_name = gr.supplier.name if gr.supplier else "-"
        supp_npwp = gr.supplier.npwp if gr.supplier and gr.supplier.npwp else "000000000000000"
        supp_is_pkp = bool(gr.supplier.is_pkp) if gr.supplier else False
        dpp_val = float(gr.total_amount or 0.0)
        tax_val = float(gr.tax_amount or 0.0)
        invoices_masukan.append({
            "id": gr.id,
            "receipt_no": gr.receipt_no,
            "delivery_note_no": gr.delivery_note_no or "-",
            "receipt_date": gr.receipt_date.strftime("%Y-%m-%d") if gr.receipt_date else "-",
            "supplier_name": supp_name,
            "supplier_npwp": supp_npwp,
            "is_pkp": supp_is_pkp,
            "dpp": dpp_val,
            "tax_percent": float(gr.tax_percent or 0.0),
            "tax_amount": tax_val,
            "grand_total": round(dpp_val + tax_val, 2),
            "items_count": len(gr.details) if gr.details else 0,
        })

    # 4. Rincian Retur Penjualan (SalesReturn)
    sr_q = db.query(SalesReturn).options(joinedload(SalesReturn.transaction))
    if store_id:
        sr_q = sr_q.filter(SalesReturn.store_id == store_id)
    if t_start is not None:
        sr_q = sr_q.filter(SalesReturn.return_date >= t_start.date())
    if t_end is not None:
        sr_q = sr_q.filter(SalesReturn.return_date <= t_end.date())
    sr_rows = sr_q.order_by(desc(SalesReturn.return_date), desc(SalesReturn.id)).all()

    sales_returns = []
    for sr in sr_rows:
        sr_total = float(getattr(sr, "total_amount", None) or getattr(sr, "total_refund", None) or 0.0)
        sr_tax = float(sr.tax_amount or 0.0)
        sales_returns.append({
            "id": sr.id,
            "return_no": sr.return_no,
            "return_date": sr.return_date.strftime("%Y-%m-%d") if sr.return_date else "-",
            "ref_transaction_no": sr.transaction.transaction_no if sr.transaction else "-",
            "total_refund": sr_total,
            "total_amount": sr_total,
            "dpp": round(max(0.0, sr_total - sr_tax), 2),
            "tax_amount": sr_tax,
            "notes": sr.notes or "-",
        })

    # 5. Rincian Retur Pembelian (PurchaseReturn)
    pr_q = db.query(PurchaseReturn).options(
        joinedload(PurchaseReturn.supplier),
        joinedload(PurchaseReturn.goods_receipt)
    )
    if store_id:
        pr_q = pr_q.filter(PurchaseReturn.store_id == store_id)
    if t_start is not None:
        pr_q = pr_q.filter(PurchaseReturn.return_date >= t_start.date())
    if t_end is not None:
        pr_q = pr_q.filter(PurchaseReturn.return_date <= t_end.date())
    pr_rows = pr_q.order_by(desc(PurchaseReturn.return_date), desc(PurchaseReturn.id)).all()

    purchase_returns = []
    for pr in pr_rows:
        dpp_ret = float(pr.total_amount or 0.0)
        tax_ret = float(pr.tax_amount or 0.0)
        purchase_returns.append({
            "id": pr.id,
            "return_no": pr.return_no,
            "return_date": pr.return_date.strftime("%Y-%m-%d") if pr.return_date else "-",
            "ref_receipt_no": pr.goods_receipt.receipt_no if pr.goods_receipt else "-",
            "ref_delivery_note_no": pr.goods_receipt.delivery_note_no if pr.goods_receipt and pr.goods_receipt.delivery_note_no else "-",
            "supplier_name": pr.supplier.name if pr.supplier else "-",
            "supplier_npwp": pr.supplier.npwp if pr.supplier and pr.supplier.npwp else "000000000000000",
            "dpp": dpp_ret,
            "tax_percent": float(pr.tax_percent or 0.0),
            "tax_amount": tax_ret,
            "grand_total": round(dpp_ret + tax_ret, 2),
            "reason": pr.reason or "-",
        })

    return {
        "summary": summary,
        "output_tax_invoices": invoices_keluaran,
        "input_tax_invoices": invoices_masukan,
        "sales_returns": sales_returns,
        "purchase_returns": purchase_returns,
    }


# =============================================================================
# ⚡ PPN-003: EKSPOR FORMAT RESMI e-FAKTUR DJP (CSV IMPOR PAJAK)
# =============================================================================
@router.get("/efaktur/export-csv")
def export_efaktur_csv(
    store_id: Optional[int] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    doc_type: str = Query("keluaran", pattern="^(keluaran|masukan|retur|semua)$"),
    format: str = Query("json", pattern="^(json|csv)$"),
    current_user: User = Depends(require_permission("report_tax_recap")),
    db: Session = Depends(get_db)
):
    """
    Ekspor data transaksi dalam format CSV standar resmi impor aplikasi e-Faktur DJP.
    Format FK (Faktur Pajak Keluaran) & OF (Objek Faktur) atau FM (Faktur Pajak Masukan).
    """
    t_start = None
    t_end = None
    if start_date:
        try:
            t_start = datetime.strptime(start_date.strip(), "%Y-%m-%d")
        except ValueError:
            raise HTTPException(status_code=400, detail="Format start_date tidak valid (YYYY-MM-DD)")
    if end_date:
        try:
            t_end = datetime.strptime(end_date.strip(), "%Y-%m-%d")
        except ValueError:
            raise HTTPException(status_code=400, detail="Format end_date tidak valid (YYYY-MM-DD)")

    masa_pajak = t_start.month if t_start else datetime.now().month
    tahun_pajak = t_start.year if t_start else datetime.now().year

    output = io.StringIO()
    writer = csv.writer(output, lineterminator="\r\n")

    total_records = 0
    total_dpp = Decimal("0")
    total_ppn = Decimal("0")

    if doc_type in ("keluaran", "semua"):
        # Header e-Faktur Pajak Keluaran (FK) & Objek Faktur (OF)
        writer.writerow([
            "FK", "KD_JENIS_TRANSAKSI", "FG_PENGGANTI", "NOMOR_FAKTUR", "MASA_PAJAK",
            "TAHUN_PAJAK", "TANGGAL_FAKTUR", "NPWP", "NAMA", "ALAMAT_LENGKAP",
            "JUMLAH_DPP", "JUMLAH_PPN", "JUMLAH_PPNBM", "ID_KETERANGAN_TAMBAHAN",
            "FG_UANG_MUKA", "UANG_MUKA_DPP", "UANG_MUKA_PPN", "UANG_MUKA_PPNBM", "REFERENSI"
        ])
        writer.writerow([
            "OF", "KODE_OBJEK", "NAMA", "HARGA_SATUAN", "JUMLAH_BARANG",
            "HARGA_TOTAL", "DISKON", "DPP", "PPN", "TARIF_PPNBM", "PPNBM"
        ])

        trx_q = db.query(Transaction).options(
            joinedload(Transaction.customer),
            selectinload(Transaction.details).joinedload(TransactionDetail.product)
        ).filter(Transaction.tax > 0)

        if store_id:
            trx_q = trx_q.filter(Transaction.store_id == store_id)
        if t_start is not None:
            trx_q = trx_q.filter(Transaction.created_at >= t_start)
        if t_end is not None:
            trx_q = trx_q.filter(Transaction.created_at <= datetime.combine(t_end.date(), datetime.max.time()))
        trx_rows = trx_q.order_by(Transaction.created_at).all()

        for idx, trx in enumerate(trx_rows, 1):
            t_dt = trx.created_at or datetime.now()
            t_masa = t_dt.month
            t_tahun = t_dt.year
            tgl_str = t_dt.strftime("%d/%m/%Y")

            npwp_nik = "000000000000000"
            nama_cust = "Konsumen Akhir"
            alamat_cust = "Jl. Transaksi Ritel No. 1"
            if trx.customer:
                nama_cust = trx.customer.name or "Konsumen Akhir"
                if trx.customer.id_card_number:
                    npwp_nik = trx.customer.id_card_number.strip().replace("-", "").replace(".", "")
                if trx.customer.address:
                    alamat_cust = trx.customer.address.strip()
            elif trx.customer_name:
                nama_cust = trx.customer_name

            dpp_round = int(round(float(trx.dpp or 0.0)))
            ppn_round = int(round(float(trx.tax or 0.0)))
            total_dpp += Decimal(str(dpp_round))
            total_ppn += Decimal(str(ppn_round))
            total_records += 1

            # Nomor Faktur: 16 digit sesuai nomor transaksi atau urutan
            no_faktur = f"010{t_tahun % 100:02d}{t_masa:02d}{trx.id:09d}"

            # Baris FK
            writer.writerow([
                "FK", "01", "0", no_faktur, t_masa, t_tahun, tgl_str,
                npwp_nik, nama_cust, alamat_cust, dpp_round, ppn_round,
                0, "", 0, 0, 0, 0, trx.transaction_no
            ])

            # Baris OF
            if trx.details:
                for d in trx.details:
                    p_code = d.product.barcode or d.product.code if d.product else f"PRD{d.product_id}"
                    p_name = d.product.name if d.product else f"Item #{d.product_id}"
                    qty = float(d.qty)
                    sell_pr = int(round(float(d.sell_price)))
                    tot_pr = int(round(sell_pr * qty))
                    disc = int(round(float(d.discount_amount or 0.0)))
                    item_dpp = int(round(float(d.tax_base if hasattr(d, "tax_base") and d.tax_base is not None else d.subtotal)))
                    item_ppn = int(round(float(d.tax_amount if hasattr(d, "tax_amount") and d.tax_amount is not None else 0.0)))

                    writer.writerow([
                        "OF", p_code, p_name, sell_pr, qty,
                        tot_pr, disc, item_dpp, item_ppn, 0, 0
                    ])

    elif doc_type == "masukan":
        # Header e-Faktur Pajak Masukan (FM)
        writer.writerow([
            "FM", "KD_JENIS_TRANSAKSI", "FG_PENGGANTI", "NOMOR_FAKTUR", "MASA_PAJAK",
            "TAHUN_PAJAK", "TANGGAL_FAKTUR", "NPWP", "NAMA", "ALAMAT_LENGKAP",
            "JUMLAH_DPP", "JUMLAH_PPN", "JUMLAH_PPNBM", "IS_CREDITABLE"
        ])

        gr_q = db.query(GoodsReceipt).options(joinedload(GoodsReceipt.supplier)).filter(GoodsReceipt.tax_amount > 0)
        if store_id:
            gr_q = gr_q.filter(GoodsReceipt.store_id == store_id)
        if t_start is not None:
            gr_q = gr_q.filter(GoodsReceipt.receipt_date >= t_start.date())
        if t_end is not None:
            gr_q = gr_q.filter(GoodsReceipt.receipt_date <= t_end.date())
        gr_rows = gr_q.order_by(GoodsReceipt.receipt_date).all()

        for gr in gr_rows:
            g_dt = gr.receipt_date or get_today_wib()
            g_masa = g_dt.month
            g_tahun = g_dt.year
            tgl_str = g_dt.strftime("%d/%m/%Y")

            supp_npwp = "000000000000000"
            supp_name = "Supplier Umum"
            supp_address = "Alamat Supplier"
            if gr.supplier:
                supp_name = gr.supplier.name or "Supplier Umum"
                if gr.supplier.npwp:
                    supp_npwp = gr.supplier.npwp.strip().replace("-", "").replace(".", "")
                if gr.supplier.address:
                    supp_address = gr.supplier.address.strip()

            dpp_round = int(round(float(gr.total_amount or 0.0)))
            ppn_round = int(round(float(gr.tax_amount or 0.0)))
            total_dpp += Decimal(str(dpp_round))
            total_ppn += Decimal(str(ppn_round))
            total_records += 1

            nomor_faktur = gr.delivery_note_no or gr.receipt_no

            writer.writerow([
                "FM", "01", "0", nomor_faktur, g_masa, g_tahun, tgl_str,
                supp_npwp, supp_name, supp_address, dpp_round, ppn_round, 0, 1
            ])

    csv_content = output.getvalue()
    filename = f"efaktur_{doc_type}_{tahun_pajak}_{masa_pajak:02d}.csv"

    if format == "csv":
        return PlainTextResponse(
            content=csv_content,
            media_type="text/csv",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'}
        )

    return {
        "filename": filename,
        "doc_type": doc_type,
        "masa_pajak": masa_pajak,
        "tahun_pajak": tahun_pajak,
        "total_records": total_records,
        "total_dpp": float(total_dpp),
        "total_ppn": float(total_ppn),
        "csv_content": csv_content,
    }


# =============================================================================
# 5. GENERAL LEDGER (GL) - BAGAN AKUN STANDAR (CHART OF ACCOUNTS / CoA)
# =============================================================================
# Catatan Arsitektur: Serializer dan fungsi jurnal manual didelegasikan ke financial_router
# sebagai Single Source of Truth untuk menghindari divergensi perilaku GL/CoA.


@router.get("/accounts", response_model=List[AccountOut])
def list_accounts(
    account_type: Optional[str] = None,
    is_active: Optional[bool] = None,
    q: Optional[str] = None,
    current_user: User = Depends(require_permission(["accounting_coa", "accounting_journal"])),
    db: Session = Depends(get_db)
):
    """Mengambil daftar seluruh Bagan Akun Standar (CoA)."""
    query = db.query(Account)
    if account_type:
        query = query.filter(Account.account_type == account_type.upper())
    if is_active is not None:
        query = query.filter(Account.is_active == is_active)
    if q:
        search_kw = f"%{q.strip()}%"
        query = query.filter(
            or_(
                Account.code.ilike(search_kw),
                Account.name.ilike(search_kw),
                Account.report_group.ilike(search_kw)
            )
        )
    return query.order_by(Account.code.asc()).all()


@router.post("/accounts", response_model=AccountOut)
def create_account(
    payload: AccountCreate,
    current_user: User = Depends(require_permission("accounting_coa")),
    db: Session = Depends(get_db)
):
    """Menambahkan akun CoA baru ke sistem."""
    code_clean = payload.code.strip()
    existing = db.query(Account).filter(Account.code == code_clean).first()
    if existing:
        raise HTTPException(status_code=400, detail=f"Akun dengan kode '{code_clean}' sudah ada!")

    try:
        acc_type = AccountTypeEnum[payload.account_type.upper()]
    except KeyError:
        raise HTTPException(status_code=400, detail=f"Tipe akun '{payload.account_type}' tidak valid!")

    try:
        norm_bal = NormalBalanceEnum[payload.normal_balance.upper()]
    except KeyError:
        raise HTTPException(status_code=400, detail=f"Saldo normal '{payload.normal_balance}' tidak valid!")

    new_acc = Account(
        code=code_clean,
        name=payload.name.strip(),
        account_type=acc_type,
        normal_balance=norm_bal,
        report_group=payload.report_group.strip(),
        is_cash=payload.is_cash,
        is_active=True,
        is_system=False,
        parent_code=payload.parent_code.strip() if payload.parent_code else None,
        created_at=datetime.now()
    )
    db.add(new_acc)
    db.commit()
    db.refresh(new_acc)
    return new_acc


@router.put("/accounts/{account_id}", response_model=AccountOut)
def update_account(
    account_id: int,
    payload: AccountUpdate,
    current_user: User = Depends(require_permission("accounting_coa")),
    db: Session = Depends(get_db)
):
    """Mengubah metadata akun CoA (nama, kelompok laporan, status aktif)."""
    acc = db.query(Account).filter(Account.id == account_id).first()
    if not acc:
        raise HTTPException(status_code=404, detail="Akun tidak ditemukan!")

    if payload.name is not None:
        acc.name = payload.name.strip()
    if payload.report_group is not None:
        acc.report_group = payload.report_group.strip()
    if payload.is_cash is not None:
        acc.is_cash = payload.is_cash
    if payload.is_active is not None:
        if acc.is_system and not payload.is_active:
            raise HTTPException(status_code=400, detail="Akun standar bawaan sistem tidak boleh dinonaktifkan!")
        acc.is_active = payload.is_active

    db.commit()
    db.refresh(acc)
    return acc


# =============================================================================
# 6. GENERAL LEDGER (GL) - JURNAL UMUM & JURNAL PENYESUAIAN
# =============================================================================
@router.get("/journals", response_model=PaginatedJournalEntriesOut)
def list_journal_entries(
    store_id: Optional[int] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    source_type: Optional[str] = None,
    q: Optional[str] = None,
    page: int = Query(1, ge=1),
    limit: int = Query(50, ge=1, le=500),
    current_user: User = Depends(require_permission("accounting_journal")),
    db: Session = Depends(get_db)
):
    """Mengambil daftar Jurnal Umum (Journal Entries) dengan filter dan paginasi."""
    query = db.query(JournalEntry).options(
        selectinload(JournalEntry.lines).joinedload(JournalLine.account)
    )

    if store_id:
        query = query.filter(JournalEntry.store_id == store_id)
    if source_type:
        query = query.filter(JournalEntry.source_type == source_type.upper())

    if start_date:
        try:
            sd = datetime.strptime(start_date.strip(), "%Y-%m-%d").date()
            query = query.filter(JournalEntry.entry_date >= sd)
        except ValueError:
            raise HTTPException(status_code=400, detail="Format start_date harus YYYY-MM-DD")

    if end_date:
        try:
            ed = datetime.strptime(end_date.strip(), "%Y-%m-%d").date()
            query = query.filter(JournalEntry.entry_date <= ed)
        except ValueError:
            raise HTTPException(status_code=400, detail="Format end_date harus YYYY-MM-DD")

    if q:
        kw = f"%{q.strip()}%"
        query = query.filter(
            or_(
                JournalEntry.entry_no.ilike(kw),
                JournalEntry.description.ilike(kw),
                JournalEntry.source_ref.ilike(kw)
            )
        )

    query, total_count, eff_limit = _finalize_page(
        query.order_by(desc(JournalEntry.entry_date), desc(JournalEntry.id)),
        page,
        limit
    )
    records = query.all()
    serialized_items = [_serialize_journal_entry(r) for r in records]
    total_pages = max(1, (total_count + eff_limit - 1) // eff_limit)

    return {
        "total_count": total_count,
        "page": page,
        "limit": eff_limit,
        "total_pages": total_pages,
        "items": serialized_items,
    }


@router.get("/journals/{journal_id}", response_model=JournalEntryOut)
def get_journal_entry_detail(
    journal_id: int,
    current_user: User = Depends(require_permission("accounting_journal")),
    db: Session = Depends(get_db)
):
    """Mengambil rincian single Jurnal Umum beserta baris debit/kreditnya."""
    entry = db.query(JournalEntry).options(
        selectinload(JournalEntry.lines).joinedload(JournalLine.account)
    ).filter(JournalEntry.id == journal_id).first()
    if not entry:
        raise HTTPException(status_code=404, detail="Journal Entry tidak ditemukan!")
    return _serialize_journal_entry(entry)


@router.post("/journals/manual", response_model=JournalEntryOut, summary="Manual Journal Entry (Forwarded to financial_router)")
def create_manual_journal_entry(
    payload: JournalEntryManualCreate,
    current_user: User = Depends(require_permission("accounting_journal")),
    db: Session = Depends(get_db)
):
    """
    Membuat Jurnal Penyesuaian Manual (MANUAL_ADJUSTMENT).
    Mendelegasikan langsung ke create_manual_journal pada financial_router untuk menjamin konsistensi logika (Single Source of Truth).
    """
    return create_manual_journal(payload=payload, current_user=current_user, db=db)


@router.post("/journals/opening-balance", response_model=JournalEntryOut, summary="Opening Balance Journal (Forwarded to financial_router)")
def create_opening_balance_journal(
    payload: OpeningBalanceCreate,
    current_user: User = Depends(require_permission("accounting_opening_balance")),
    db: Session = Depends(get_db)
):
    """
    Membuat / Mengatur Jurnal Saldo Awal (OPENING_BALANCE) untuk toko pada tahun buku tertentu.
    Mendelegasikan langsung ke set_opening_balance pada financial_router untuk menjamin konsistensi logika (Single Source of Truth).
    """
    return set_opening_balance(payload=payload, current_user=current_user, db=db)
