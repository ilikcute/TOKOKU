import io
import csv
import calendar
import logging
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import PlainTextResponse
from sqlalchemy.orm import Session, joinedload, selectinload
from sqlalchemy import or_, desc, func, and_, case
from sqlalchemy.exc import IntegrityError
from typing import List, Optional, Union, Dict, Any
from datetime import datetime, date
from decimal import Decimal
from app.utils.money import to_decimal, quantize_money, ZERO_MONEY, money_to_float

from app.database import get_db
from app.models import (
    AccountsPayable, PayableInstallment,
    AccountsReceivable, ReceivableInstallment,
    DebtStatusEnum, PaymentMethodEnum, ShiftStatusEnum,
    Customer, Supplier, User, ShiftLog,
    GoodsReceipt,
    Transaction, TransactionDetail,
    SalesReturn, PurchaseReturn,
    Account, JournalEntry, JournalLine,
    AccountTypeEnum, NormalBalanceEnum,
    JournalSourceTypeEnum, JournalEntryStatusEnum,
    CashMovement, CashMovementEnum,
    FixedAsset, FixedAssetStatusEnum
)

from app.schemas import (
    AccountsPayableOut, PayableInstallmentCreate, PayableInstallmentOut,
    AccountsReceivableOut, ReceivableInstallmentCreate, ReceivableInstallmentOut,
    PaginatedAccountsPayableOut, PaginatedAccountsReceivableOut,
    JournalLineOut,
    JournalEntryManualCreate, OpeningBalanceCreate,
    JournalEntryOut, PaginatedJournalEntriesOut,
    FixedAssetCreate, FixedAssetUpdate, FixedAssetOut,
    FixedAssetSummaryOut, PaginatedFixedAssetsOut,
    FixedAssetDepreciationRequest, FixedAssetDepreciationResult, FixedAssetDisposeRequest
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
    list_journals as list_journal_entries,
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
        total_amount=money_to_float(ap.total_amount),
        paid_amount=money_to_float(ap.paid_amount),
        discount_amount=money_to_float(ap.discount_amount),
        return_deduction_amount=money_to_float(getattr(ap, "return_deduction_amount", 0.0) or 0.0),
        remaining_amount=money_to_float(ap.remaining_amount),
        status=ap.status.value,
        notes=ap.notes,
        created_by=ap.created_by,
        created_by_name=(ap.creator.username or ap.creator.full_name) if getattr(ap, "creator", None) else "Admin",
        created_at=ap.created_at,
        updated_at=ap.updated_at,
        installments=[
            PayableInstallmentOut(
                id=inst.id,
                installment_no=inst.installment_no,
                payable_id=inst.payable_id,
                payment_date=inst.payment_date,
                amount=money_to_float(inst.amount),
                discount_amount=money_to_float(inst.discount_amount),
                penalty_amount=money_to_float(inst.penalty_amount),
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
        total_amount=money_to_float(ar.total_amount),
        paid_amount=money_to_float(ar.paid_amount),
        discount_amount=money_to_float(ar.discount_amount),
        penalty_amount=money_to_float(ar.penalty_amount),
        return_deduction_amount=money_to_float(getattr(ar, "return_deduction_amount", 0.0) or 0.0),
        remaining_amount=money_to_float(ar.remaining_amount),
        status=ar.status.value,
        notes=ar.notes,
        created_by=ar.created_by,
        created_by_name=(ar.creator.username or ar.creator.full_name) if getattr(ar, "creator", None) else "Admin",
        created_at=ar.created_at,
        updated_at=ar.updated_at,
        installments=[
            ReceivableInstallmentOut(
                id=inst.id,
                installment_no=inst.installment_no,
                receivable_id=inst.receivable_id,
                payment_date=inst.payment_date,
                amount=money_to_float(inst.amount),
                discount_amount=money_to_float(inst.discount_amount),
                penalty_amount=money_to_float(inst.penalty_amount),
                payment_method=inst.payment_method.value,
                bank_name=inst.bank_name,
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
        amount=money_to_float(inst.amount),
        discount_amount=money_to_float(inst.discount_amount),
        penalty_amount=money_to_float(inst.penalty_amount),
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
        amount=money_to_float(inst.amount),
        discount_amount=money_to_float(inst.discount_amount),
        penalty_amount=money_to_float(inst.penalty_amount),
        payment_method=inst.payment_method.value,
        bank_name=inst.bank_name,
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


def _finalize_page(query, page, limit, default_limit=50, default_unpaged_cap=1000):
    total_count = None
    eff_limit = None
    if page is not None:
        total_count = query.count()
        eff_limit = limit or default_limit
        query = query.offset((page - 1) * eff_limit).limit(eff_limit)
    elif limit:
        query = query.limit(limit)
    else:
        query = query.limit(default_unpaged_cap)
    return query, total_count, eff_limit


def _new_installment_number(db, model, prefix, today_str=None, store_id=None, with_salt=False):
    from app.services.document_number_service import generate_installment_number
    date_val = datetime.strptime(today_str, "%Y%m%d").date() if today_str else None
    return generate_installment_number(db, model, prefix, date_obj=date_val, store_id=store_id, with_salt=with_salt)

def _record_debt_installment(
    *,
    db: Session,
    current_user: User,
    is_payable: bool,
    debt_id: int,
    payload: Any,
):
    """Shared atomic handler untuk cicilan utang (AP) maupun piutang (AR)."""
    model_cls = AccountsPayable if is_payable else AccountsReceivable
    inst_cls = PayableInstallment if is_payable else ReceivableInstallment
    label = "Utang" if is_payable else "Piutang"
    prefix = "PAY-AP" if is_payable else "PAY-AR"

    debt = db.query(model_cls).filter(model_cls.id == debt_id).with_for_update().first()
    if not debt:
        full_label = "Utang (Accounts Payable)" if is_payable else "Piutang (Accounts Receivable)"
        raise HTTPException(status_code=404, detail=f"Data {full_label} tidak ditemukan!")

    doc_no = debt.payable_no if is_payable else debt.receivable_no
    if debt.status == DebtStatusEnum.PAID:
        raise HTTPException(status_code=400, detail=f"{label} '{doc_no}' sudah lunas penuh!")

    pay_amt = quantize_money(to_decimal(payload.amount))
    disc_amt = quantize_money(to_decimal(payload.discount_amount or 0.0))
    penalty_amt = quantize_money(to_decimal(payload.penalty_amount or 0.0))

    if pay_amt <= ZERO_MONEY:
        verb = "pembayaran" if is_payable else "setoran"
        raise HTTPException(status_code=400, detail=f"Nominal {verb} cicilan harus lebih besar dari Rp 0!")
    if penalty_amt < ZERO_MONEY:
        raise HTTPException(status_code=400, detail="Nominal denda/penalti keterlambatan tidak boleh bernilai negatif!")

    current_rem = quantize_money(to_decimal(debt.remaining_amount))
    total_reduction = quantize_money(pay_amt + disc_amt)
    if total_reduction > current_rem + Decimal("0.01"):
        action_lbl = "bayar + diskon" if is_payable else "setoran + potongan"
        raise HTTPException(
            status_code=400,
            detail=f"Jumlah {action_lbl} (Rp {float(total_reduction):,.0f}) melebihi sisa {label.lower()} saat ini (Rp {float(current_rem):,.0f})!"
        )

    # Cocokkan shift aktif dengan toko faktur agar kas laci antar cabang tidak tertukar
    active_shift = db.query(ShiftLog).filter(
        ShiftLog.user_id == current_user.id,
        ShiftLog.store_id == debt.store_id,
        ShiftLog.status == ShiftStatusEnum.OPEN
    ).order_by(ShiftLog.id.desc()).first()

    method_enum = PaymentMethodEnum.CASH
    if payload.payment_method:
        try:
            method_enum = PaymentMethodEnum[payload.payment_method.upper()]
        except KeyError:
            method_enum = PaymentMethodEnum.CASH

    init_paid = debt.paid_amount
    init_discount = debt.discount_amount
    init_penalty = getattr(debt, "penalty_amount", ZERO_MONEY)
    max_retries = 3

    for attempt in range(max_retries):
        inst_no = _new_installment_number(db, inst_cls, prefix, store_id=debt.store_id, with_salt=(attempt > 0))
        savepoint = db.begin_nested()
        try:
            inst_kwargs = {
                "installment_no": inst_no,
                "payment_date": datetime.now(),
                "amount": pay_amt,
                "discount_amount": disc_amt,
                "penalty_amount": penalty_amt,
                "payment_method": method_enum,
                "bank_name": payload.bank_name,
                "reference_no": payload.reference_no,
                "notes": payload.notes,
                "created_by": current_user.id,
                "shift_id": active_shift.id if active_shift else None,
            }
            if is_payable:
                inst_kwargs["payable_id"] = debt.id
            else:
                inst_kwargs["receivable_id"] = debt.id
            inst = inst_cls(**inst_kwargs)
            db.add(inst)
            db.flush()

            debt.paid_amount = to_decimal(init_paid) + inst.amount
            debt.discount_amount = to_decimal(init_discount) + inst.discount_amount
            if not is_payable:
                debt.penalty_amount = to_decimal(init_penalty) + inst.penalty_amount
            debt.recalculate_status()

            if active_shift and method_enum == PaymentMethodEnum.CASH:
                cash_mov = CashMovement(
                    shift_id=active_shift.id,
                    movement_type=CashMovementEnum.PAID_OUT if is_payable else CashMovementEnum.OTHER_INCOME,
                    amount=inst.amount + inst.penalty_amount,
                    category="Pembayaran Utang Supplier" if is_payable else "Penerimaan Piutang Pelanggan",
                    voucher_no=f"{'KK' if is_payable else 'KM'}-{inst.installment_no}",
                    person_in_charge=(
                        (debt.supplier.name if debt.supplier else "Supplier")
                        if is_payable
                        else (debt.customer.name if debt.customer else (debt.customer_name or "Pelanggan"))
                    ),
                    notes=f"{'Bayar Utang' if is_payable else 'Penerimaan Piutang'} {doc_no} ({inst.installment_no})",
                    created_by=current_user.id
                )
                db.add(cash_mov)

            if is_payable:
                post_from_ap_payment(db=db, installment=inst, user_id=current_user.id)
            else:
                post_from_ar_payment(db=db, installment=inst, user_id=current_user.id)
            db.flush()
            savepoint.commit()
            db.commit()
            db.refresh(inst)
            return _serialize_ap_installment(inst) if is_payable else _serialize_ar_installment(inst)
        except IntegrityError as ie:
            savepoint.rollback()
            debt.paid_amount = init_paid
            debt.discount_amount = init_discount
            if not is_payable:
                debt.penalty_amount = init_penalty
            debt.recalculate_status()
            code_tag = "AP" if is_payable else "AR"
            logger.warning(f"Benturan nomor cicilan {code_tag} ({inst_no}) attempt {attempt + 1}/{max_retries}: {ie}")
        except ValueError as ve:
            savepoint.rollback()
            db.rollback()
            raise HTTPException(status_code=400, detail=str(ve))

    db.rollback()
    code_tag = "AP" if is_payable else "AR"
    raise HTTPException(
        status_code=409,
        detail=f"Terjadi benturan nomor dokumen pembayaran cicilan {code_tag} secara konkuren setelah {max_retries} percobaan. Silakan coba kembali."
    )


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
        joinedload(AccountsPayable.creator),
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
        query = query.outerjoin(AccountsPayable.supplier).filter(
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
    return _record_debt_installment(
        db=db, current_user=current_user, is_payable=True, debt_id=payable_id, payload=payload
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
        joinedload(AccountsReceivable.creator),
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
        query = query.outerjoin(AccountsReceivable.customer).filter(
            or_(
                AccountsReceivable.receivable_no.ilike(search_fmt),
                AccountsReceivable.customer_name.ilike(search_fmt),
                Customer.code.ilike(search_fmt),
                Customer.phone.ilike(search_fmt),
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
    return _record_debt_installment(
        db=db, current_user=current_user, is_payable=False, debt_id=receivable_id, payload=payload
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

    # ⚡ PERF-AP-002: Konsolidasi 4 query AP -> 1 single conditional aggregation pass
    ap_unpaid_cond = AccountsPayable.status.in_([DebtStatusEnum.UNPAID, DebtStatusEnum.PARTIAL])
    ap_overdue_cond = and_(ap_unpaid_cond, AccountsPayable.due_date < today_val)
    ap_q = db.query(
        func.coalesce(func.sum(case((ap_unpaid_cond, AccountsPayable.remaining_amount), else_=0)), 0).label("tot_unpaid"),
        func.coalesce(func.sum(case((ap_overdue_cond, AccountsPayable.remaining_amount), else_=0)), 0).label("overdue_rem"),
        func.coalesce(func.sum(case((ap_unpaid_cond, 1), else_=0)), 0).label("unpaid_cnt"),
        func.coalesce(func.sum(case((ap_overdue_cond, 1), else_=0)), 0).label("overdue_cnt"),
    )
    if store_id:
        ap_q = ap_q.filter(AccountsPayable.store_id == store_id)
    ap_res = ap_q.first()

    # ⚡ PERF-AR-002: Konsolidasi 4 query AR -> 1 single conditional aggregation pass
    ar_unpaid_cond = AccountsReceivable.status.in_([DebtStatusEnum.UNPAID, DebtStatusEnum.PARTIAL])
    ar_overdue_cond = and_(ar_unpaid_cond, AccountsReceivable.due_date < today_val)
    ar_q = db.query(
        func.coalesce(func.sum(case((ar_unpaid_cond, AccountsReceivable.remaining_amount), else_=0)), 0).label("tot_unpaid"),
        func.coalesce(func.sum(case((ar_overdue_cond, AccountsReceivable.remaining_amount), else_=0)), 0).label("overdue_rem"),
        func.coalesce(func.sum(case((ar_unpaid_cond, 1), else_=0)), 0).label("unpaid_cnt"),
        func.coalesce(func.sum(case((ar_overdue_cond, 1), else_=0)), 0).label("overdue_cnt"),
    )
    if store_id:
        ar_q = ar_q.filter(AccountsReceivable.store_id == store_id)
    ar_res = ar_q.first()

    return {
        "accounts_payable": {
            "total_remaining": float(ap_res.tot_unpaid if ap_res else 0),
            "overdue_remaining": float(ap_res.overdue_rem if ap_res else 0),
            "unpaid_count": int(ap_res.unpaid_cnt if ap_res else 0),
            "overdue_count": int(ap_res.overdue_cnt if ap_res else 0)
        },
        "accounts_receivable": {
            "total_remaining": float(ar_res.tot_unpaid if ar_res else 0),
            "overdue_remaining": float(ar_res.overdue_rem if ar_res else 0),
            "unpaid_count": int(ar_res.unpaid_cnt if ar_res else 0),
            "overdue_count": int(ar_res.overdue_cnt if ar_res else 0)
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
    ret_q = db.query(
        func.coalesce(func.sum(SalesReturn.tax_amount), 0).label("tax"),
        func.coalesce(func.sum(SalesReturn.total_amount - SalesReturn.tax_amount), 0).label("dpp"),
        func.count(SalesReturn.id).label("jml")
    )
    if store_id:
        ret_q = ret_q.filter(SalesReturn.store_id == store_id)
    if t_start is not None:
        ret_q = ret_q.filter(SalesReturn.return_date >= t_start.date())
    if t_end is not None:
        ret_q = ret_q.filter(SalesReturn.return_date <= t_end.date())
    ret_agg = ret_q.first()
    retur_keluar = to_decimal(ret_agg.tax if ret_agg else 0)
    dpp_retur_keluar = to_decimal(ret_agg.dpp if ret_agg else 0)
    jml_retur_jual = int(ret_agg.jml if ret_agg else 0)

    ppn_keluaran = quantize_money(keluar_gross - retur_keluar)
    if ppn_keluaran < to_decimal(0):
        ppn_keluaran = to_decimal(0)

    # --- PPN MASUKAN (BRUTO DARI BPB) ---
    gr_q = db.query(
        func.coalesce(func.sum(GoodsReceipt.tax_amount), 0).label("tax"),
        func.coalesce(func.sum(case((GoodsReceipt.dpp > 0, GoodsReceipt.dpp), else_=GoodsReceipt.total_amount)), 0).label("dpp"),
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
        "dpp_keluaran_retur": float(quantize_money(dpp_retur_keluar)),
        "ppn_masukan": float(quantize_money(ppn_masukan)),
        "ppn_masukan_bruto": float(quantize_money(masuk_gross)),
        "ppn_masukan_dikembalikan_retur": float(quantize_money(retur_masuk)),
        "dpp_masukan": float(quantize_money(dpp_masuk)),
        "dpp_masukan_retur": float(quantize_money(dpp_retur_masuk)),
        "kurang_bayar": float(kurang_bayar),
        "lebih_bayar": float(-kurang_bayar) if kurang_bayar < to_decimal(0) else 0.0,
        "jumlah_transaksi": jml_trx,
        "jumlah_penerimaan_barang": jml_bpb,
        "jumlah_retur_penjualan": jml_retur_jual,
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
    trx_rows = trx_q.order_by(desc(Transaction.created_at)).limit(1000).all()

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
                    "sell_price": money_to_float(d.sell_price),
                    "discount": money_to_float(d.discount_amount or 0.0),
                    "subtotal": money_to_float(d.subtotal),
                    "is_taxable": bool(getattr(d, "is_taxable", True)),
                    "dpp": money_to_float(dpp_item or 0.0),
                    "tax_amount": money_to_float(tax_item or 0.0),
                })

        invoices_keluaran.append({
            "id": trx.id,
            "transaction_no": trx.transaction_no,
            "date": trx.created_at.strftime("%Y-%m-%d %H:%M:%S") if trx.created_at else "-",
            "customer_name": cust_name,
            "customer_nik_npwp": cust_nik or "000000000000000",
            "customer_address": cust_address,
            "dpp": money_to_float(trx.dpp or 0.0),
            "tax_amount": money_to_float(trx.tax or 0.0),
            "grand_total": money_to_float(trx.grand_total or 0.0),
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
    gr_rows = gr_q.order_by(desc(GoodsReceipt.receipt_date), desc(GoodsReceipt.id)).limit(1000).all()

    invoices_masukan = []
    for gr in gr_rows:
        supp_name = gr.supplier.name if gr.supplier else "-"
        supp_npwp = gr.supplier.npwp if gr.supplier and gr.supplier.npwp else "000000000000000"
        supp_is_pkp = bool(gr.supplier.is_pkp) if gr.supplier else False
        dpp_val = money_to_float(gr.dpp if gr.dpp and gr.dpp > 0 else (gr.total_amount or 0.0))
        tax_val = money_to_float(gr.tax_amount or 0.0)
        invoices_masukan.append({
            "id": gr.id,
            "receipt_no": gr.receipt_no,
            "delivery_note_no": gr.delivery_note_no or "-",
            "receipt_date": gr.receipt_date.strftime("%Y-%m-%d") if gr.receipt_date else "-",
            "supplier_name": supp_name,
            "supplier_npwp": supp_npwp,
            "is_pkp": supp_is_pkp,
            "dpp": dpp_val,
            "tax_percent": money_to_float(gr.tax_percent or 0.0),
            "tax_amount": tax_val,
            "grand_total": money_to_float(dpp_val + tax_val),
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
        sr_total = money_to_float(getattr(sr, "total_amount", None) or getattr(sr, "total_refund", None) or 0.0)
        sr_tax = money_to_float(sr.tax_amount or 0.0)
        sales_returns.append({
            "id": sr.id,
            "return_no": sr.return_no,
            "return_date": sr.return_date.strftime("%Y-%m-%d") if sr.return_date else "-",
            "ref_transaction_no": sr.transaction.transaction_no if sr.transaction else "-",
            "total_refund": sr_total,
            "total_amount": sr_total,
            "dpp": money_to_float(max(0.0, sr_total - sr_tax)),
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
        dpp_ret = money_to_float(pr.total_amount or 0.0)
        tax_ret = money_to_float(pr.tax_amount or 0.0)
        purchase_returns.append({
            "id": pr.id,
            "return_no": pr.return_no,
            "return_date": pr.return_date.strftime("%Y-%m-%d") if pr.return_date else "-",
            "ref_receipt_no": pr.goods_receipt.receipt_no if pr.goods_receipt else "-",
            "ref_delivery_note_no": pr.goods_receipt.delivery_note_no if pr.goods_receipt and pr.goods_receipt.delivery_note_no else "-",
            "supplier_name": pr.supplier.name if pr.supplier else "-",
            "supplier_npwp": pr.supplier.npwp if pr.supplier and pr.supplier.npwp else "000000000000000",
            "dpp": dpp_ret,
            "tax_percent": money_to_float(pr.tax_percent or 0.0),
            "tax_amount": tax_ret,
            "grand_total": money_to_float(dpp_ret + tax_ret),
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

        trx_id_q = db.query(Transaction.id).filter(Transaction.tax > 0)
        if store_id:
            trx_id_q = trx_id_q.filter(Transaction.store_id == store_id)
        if t_start is not None:
            trx_id_q = trx_id_q.filter(Transaction.created_at >= t_start)
        if t_end is not None:
            trx_id_q = trx_id_q.filter(Transaction.created_at <= datetime.combine(t_end.date(), datetime.max.time()))
        trx_ids = [r[0] for r in trx_id_q.order_by(Transaction.created_at).all()]

        trx_rows = []
        for i in range(0, len(trx_ids), 500):
            chunk_ids = trx_ids[i:i + 500]
            trx_rows.extend(
                db.query(Transaction).options(
                    joinedload(Transaction.customer),
                    selectinload(Transaction.details).joinedload(TransactionDetail.product)
                ).filter(Transaction.id.in_(chunk_ids)).order_by(Transaction.created_at).all()
            )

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
                    if not bool(getattr(d, "is_taxable", True)):
                        continue
                    item_dpp = int(round(float(d.tax_base if hasattr(d, "tax_base") and d.tax_base is not None else d.subtotal)))
                    if item_dpp <= 0:
                        continue
                    item_ppn = int(round(float(d.tax_amount if hasattr(d, "tax_amount") and d.tax_amount is not None else 0.0)))
                    p_code = d.product.barcode or d.product.code if d.product else f"PRD{d.product_id}"
                    p_name = d.product.name if d.product else f"Item #{d.product_id}"
                    qty = float(d.qty)
                    sell_pr = int(round(float(d.sell_price)))
                    tot_pr = int(round(sell_pr * qty))
                    disc = int(round(float(d.discount_amount or 0.0)))

                    writer.writerow([
                        "OF", p_code, p_name, sell_pr, qty,
                        tot_pr, disc, item_dpp, item_ppn, 0, 0
                    ])

    if doc_type in ("masukan", "semua"):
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

            dpp_round = int(round(float(gr.dpp if gr.dpp and gr.dpp > 0 else (gr.total_amount or 0.0))))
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
# Catatan Arsitektur: Manajemen Bagan Akun Standar (CoA CRUD) didelegasikan
# sepenuhnya ke financial_router (/api/financial/coa) sebagai Single Source of Truth.
# =============================================================================


# =============================================================================
# 6. GENERAL LEDGER (GL) - JURNAL UMUM & JURNAL PENYESUAIAN
# =============================================================================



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


# =============================================================================
# 7. AKTIVA TETAP & PENYUSUTAN (FIXED ASSET REGISTER)
# =============================================================================

_FIXED_ASSET_PERMS = ["accounting_fixed_asset", "accounting_coa", "accounting_journal"]
_OWNED_ASSET_STATUSES = (FixedAssetStatusEnum.ACTIVE, FixedAssetStatusEnum.FULLY_DEPRECIATED)


def _calc_fixed_asset_summary(db: Session, store_id: Optional[int] = None) -> FixedAssetSummaryOut:
    # Agregasi langsung di SQL dan kecualikan aset yang sudah dilepas/rusak/hilang dari total aktif
    row_q = db.query(
        func.count(FixedAsset.id).label("total_assets"),
        func.coalesce(func.sum(case((FixedAsset.status == FixedAssetStatusEnum.ACTIVE, 1), else_=0)), 0).label("active_assets"),
        func.coalesce(func.sum(case((FixedAsset.status == FixedAssetStatusEnum.FULLY_DEPRECIATED, 1), else_=0)), 0).label("fully_depr"),
        func.coalesce(func.sum(case((~FixedAsset.status.in_(_OWNED_ASSET_STATUSES), 1), else_=0)), 0).label("disposed_assets"),
        func.coalesce(func.sum(case((FixedAsset.status.in_(_OWNED_ASSET_STATUSES), FixedAsset.acquisition_cost), else_=ZERO_MONEY)), ZERO_MONEY).label("total_cost"),
        func.coalesce(func.sum(case((FixedAsset.status.in_(_OWNED_ASSET_STATUSES), FixedAsset.accumulated_depreciation), else_=ZERO_MONEY)), ZERO_MONEY).label("total_depr"),
        func.coalesce(func.sum(case((FixedAsset.status.in_(_OWNED_ASSET_STATUSES), FixedAsset.book_value), else_=ZERO_MONEY)), ZERO_MONEY).label("total_book"),
    )
    if store_id:
        row_q = row_q.filter(FixedAsset.store_id == store_id)
    r = row_q.first()

    return FixedAssetSummaryOut(
        total_assets=int(r.total_assets or 0),
        active_assets=int(r.active_assets or 0),
        fully_depreciated_assets=int(r.fully_depr or 0),
        disposed_assets=int(r.disposed_assets or 0),
        total_acquisition_cost=quantize_money(to_decimal(r.total_cost)),
        total_accumulated_depreciation=quantize_money(to_decimal(r.total_depr)),
        total_book_value=quantize_money(to_decimal(r.total_book))
    )


@router.get("/fixed-assets/summary", response_model=FixedAssetSummaryOut, summary="Ringkasan Aktiva Tetap")
def get_fixed_assets_summary(
    store_id: Optional[int] = Query(None),
    current_user: User = Depends(require_permission(_FIXED_ASSET_PERMS)),
    db: Session = Depends(get_db)
):
    effective_store = store_id if isinstance(store_id, int) else None
    target_store = effective_store or getattr(current_user, "warehouse_store_id", None) or getattr(current_user, "store_id", None)
    return _calc_fixed_asset_summary(db, target_store)


def execute_fixed_assets_depreciation(
    db: Session,
    store_id: int,
    year: int,
    month: int,
    user_id: int = 1,
    create_journal: bool = True
) -> FixedAssetDepreciationResult:
    """
    ⚡ ENGINE PENYUSUTAN AKTIVA TETAP TOKOKU:
    Mengeksekusi penyusutan bulanan (metode garis lurus) untuk seluruh aktiva tetap aktif
    pada toko tertentu dan memposting jurnal umum secara atomik.
    Dipanggil otomatis saat proses Month End (Tutup Buku Bulanan / EOM).
    """
    if month < 1 or month > 12:
        raise HTTPException(status_code=400, detail="Bulan harus antara 1 sampai 12")

    last_day = calendar.monthrange(year, month)[1]
    depr_date = date(year, month, last_day)
    source_ref = f"EOM-DEP-{store_id}-{year}{month:02d}"

    # Idempoten: bila jurnal penyusutan bulan ini sudah pernah diposting, jangan susutkan ulang aset
    if create_journal:
        already_je = db.query(JournalEntry).filter(
            JournalEntry.store_id == store_id,
            JournalEntry.source_type == JournalSourceTypeEnum.EOM_CLOSING,
            JournalEntry.source_ref == source_ref
        ).first()
        if already_je:
            return FixedAssetDepreciationResult(
                year=year,
                month=month,
                store_id=store_id,
                total_assets_processed=0,
                total_depreciation_amount=ZERO_MONEY,
                journal_entry_no=already_je.entry_no,
                details=[]
            )

    # Ambil & kunci aset aktif yang dibeli s.d. akhir bulan dan belum disusutkan untuk periode ini
    assets = db.query(FixedAsset).filter(
        FixedAsset.store_id == store_id,
        FixedAsset.status == FixedAssetStatusEnum.ACTIVE,
        FixedAsset.acquisition_date <= depr_date,
        or_(FixedAsset.last_depreciation_date.is_(None), FixedAsset.last_depreciation_date < depr_date)
    ).order_by(FixedAsset.id.asc()).with_for_update().all()

    processed_details = []
    total_depr = ZERO_MONEY

    for asset in assets:
        cost = to_decimal(asset.acquisition_cost)
        salvage = to_decimal(asset.salvage_value or ZERO_MONEY)
        useful_months = max(1, asset.useful_life_months)
        cur_book = to_decimal(asset.book_value)

        depreciable = max(ZERO_MONEY, cost - salvage)
        monthly_rate = quantize_money(depreciable / Decimal(useful_months))
        allowed_depr = max(ZERO_MONEY, cur_book - salvage)
        actual_depr = min(monthly_rate, allowed_depr)

        if actual_depr > ZERO_MONEY:
            asset.accumulated_depreciation = quantize_money(to_decimal(asset.accumulated_depreciation) + actual_depr)
            asset.book_value = quantize_money(cost - to_decimal(asset.accumulated_depreciation))
            asset.last_depreciation_date = depr_date
            if asset.book_value <= salvage:
                asset.status = FixedAssetStatusEnum.FULLY_DEPRECIATED

            total_depr += actual_depr
            processed_details.append({
                "asset_id": asset.id,
                "asset_code": asset.asset_code,
                "name": asset.name,
                "depreciation_amount": float(actual_depr),
                "ending_book_value": float(asset.book_value)
            })

    journal_entry_no = None
    if total_depr > ZERO_MONEY and create_journal:
        # Posting Jurnal ke General Ledger:
        # Debit 6105 Beban Penyusutan, Kredit 1502 Akumulasi Penyusutan Peralatan
        acc_expense = db.query(Account).filter(Account.code == "6105").first()
        acc_accum = db.query(Account).filter(Account.code == "1502").first()

        if not acc_expense:
            acc_expense = Account(
                code="6105", name="Beban Penyusutan", account_type=AccountTypeEnum.BEBAN,
                normal_balance=NormalBalanceEnum.DEBIT, report_group="Beban Usaha", is_cash=False, is_system=True
            )
            db.add(acc_expense)
            db.flush()

        if not acc_accum:
            acc_accum = Account(
                code="1502", name="Akumulasi Penyusutan Peralatan", account_type=AccountTypeEnum.ASET,
                normal_balance=NormalBalanceEnum.KREDIT, report_group="Aset Kontra", is_cash=False, is_system=True
            )
            db.add(acc_accum)
            db.flush()

        source_ref = f"EOM-DEP-{store_id}-{year}{month:02d}"
        existing_je = db.query(JournalEntry).filter(
            JournalEntry.store_id == store_id,
            JournalEntry.source_type == JournalSourceTypeEnum.EOM_CLOSING,
            JournalEntry.source_ref == source_ref
        ).first()

        entry_no = f"JE-{store_id}-{year}{month:02d}-DEP"
        if existing_je:
            journal_entry_no = existing_je.entry_no
        else:
            je = JournalEntry(
                entry_no=entry_no,
                store_id=store_id,
                entry_date=depr_date,
                period_year=year,
                period_month=month,
                source_type=JournalSourceTypeEnum.EOM_CLOSING,
                source_ref=source_ref,
                description=f"Penyusutan Aktiva Tetap Periode {year}-{month:02d} ({len(processed_details)} Aset)",
                total_debit=quantize_money(total_depr),
                total_credit=quantize_money(total_depr),
                status=JournalEntryStatusEnum.POSTED,
                is_adjustment=True,
                created_by=user_id
            )
            db.add(je)
            db.flush()

            line_dr = JournalLine(
                journal_entry_id=je.id,
                account_id=acc_expense.id,
                store_id=store_id,
                debit=quantize_money(total_depr),
                credit=ZERO_MONEY,
                description=f"Beban Penyusutan Aktiva Tetap {year}-{month:02d}"
            )
            line_cr = JournalLine(
                journal_entry_id=je.id,
                account_id=acc_accum.id,
                store_id=store_id,
                debit=ZERO_MONEY,
                credit=quantize_money(total_depr),
                description=f"Akumulasi Penyusutan Aktiva Tetap {year}-{month:02d}"
            )
            db.add_all([line_dr, line_cr])
            journal_entry_no = je.entry_no

    return FixedAssetDepreciationResult(
        year=year,
        month=month,
        store_id=store_id,
        total_assets_processed=len(processed_details),
        total_depreciation_amount=quantize_money(total_depr),
        journal_entry_no=journal_entry_no,
        details=processed_details
    )


def revert_fixed_assets_depreciation(
    db: Session,
    store_id: int,
    year: int,
    month: int
) -> int:
    """
    Mengembalikan posisi penyusutan aktiva tetap toko saat pembatalan EOM (Reopen Month):
    - Mengurangi akumulasi depresiasi sebesar rate 1 bulan
    - Mengembalikan book_value
    - Mengembalikan status ke ACTIVE jika sebelumnya FULLY_DEPRECIATED
    """
    last_day = calendar.monthrange(year, month)[1]
    depr_date = date(year, month, last_day)

    assets = db.query(FixedAsset).filter(
        FixedAsset.store_id == store_id,
        FixedAsset.status.in_(_OWNED_ASSET_STATUSES),
        FixedAsset.last_depreciation_date == depr_date
    ).order_by(FixedAsset.id.asc()).with_for_update().all()

    reverted_count = 0
    for asset in assets:
        cost = to_decimal(asset.acquisition_cost)
        salvage = to_decimal(asset.salvage_value or ZERO_MONEY)
        useful_months = max(1, asset.useful_life_months)
        depreciable = max(ZERO_MONEY, cost - salvage)
        monthly_rate = quantize_money(depreciable / Decimal(useful_months))

        cur_accum = to_decimal(asset.accumulated_depreciation)
        step = monthly_rate
        if asset.status == FixedAssetStatusEnum.FULLY_DEPRECIATED and depreciable > ZERO_MONEY and monthly_rate > ZERO_MONEY:
            rem = depreciable % monthly_rate
            if ZERO_MONEY < rem < monthly_rate and cur_accum <= depreciable:
                step = rem
        new_accum = max(ZERO_MONEY, cur_accum - step)
        asset.accumulated_depreciation = new_accum
        asset.book_value = quantize_money(cost - new_accum)

        # Cari tanggal penyusutan sebelumnya (akhir bulan lalu)
        prev_month = 12 if month == 1 else month - 1
        prev_year = year - 1 if month == 1 else year
        prev_last_day = calendar.monthrange(prev_year, prev_month)[1]
        prev_depr_date = date(prev_year, prev_month, prev_last_day)

        if asset.acquisition_date <= prev_depr_date and new_accum > ZERO_MONEY:
            asset.last_depreciation_date = prev_depr_date
        else:
            asset.last_depreciation_date = None

        if asset.status == FixedAssetStatusEnum.FULLY_DEPRECIATED and asset.book_value > salvage:
            asset.status = FixedAssetStatusEnum.ACTIVE

        reverted_count += 1

    return reverted_count


@router.post("/fixed-assets/depreciation/post", response_model=FixedAssetDepreciationResult, summary="Posting Penyusutan Bulanan Aktiva Tetap")
def post_fixed_assets_depreciation(
    payload: FixedAssetDepreciationRequest,
    current_user: User = Depends(require_permission(_FIXED_ASSET_PERMS)),
    db: Session = Depends(get_db)
):
    target_store = payload.store_id or getattr(current_user, "warehouse_store_id", None) or getattr(current_user, "store_id", None) or 1
    result = execute_fixed_assets_depreciation(
        db=db,
        store_id=target_store,
        year=payload.year,
        month=payload.month,
        user_id=current_user.id,
        create_journal=payload.create_journal
    )
    db.commit()
    return result


@router.get("/fixed-assets", response_model=PaginatedFixedAssetsOut, summary="Daftar Aktiva Tetap")
def list_fixed_assets(
    page: int = Query(1, ge=1),
    limit: int = Query(25, ge=1, le=200),
    category: Optional[str] = Query(None),
    status: Optional[str] = Query(None),
    search: Optional[str] = Query(None),
    store_id: Optional[int] = Query(None),
    current_user: User = Depends(require_permission(_FIXED_ASSET_PERMS)),
    db: Session = Depends(get_db)
):
    effective_store = store_id if isinstance(store_id, int) else None
    target_store = effective_store or getattr(current_user, "warehouse_store_id", None) or getattr(current_user, "store_id", None)
    query = db.query(FixedAsset)
    if target_store:
        query = query.filter(FixedAsset.store_id == target_store)

    if isinstance(category, str) and category and category != "Semua Kategori":
        query = query.filter(FixedAsset.category == category)

    if isinstance(status, str) and status and status != "Semua Status":
        query = query.filter(FixedAsset.status == status)

    if isinstance(search, str) and search.strip():
        s = f"%{search.strip()}%"
        query = query.filter(
            or_(
                FixedAsset.name.ilike(s),
                FixedAsset.asset_code.ilike(s),
                FixedAsset.brand.ilike(s),
                FixedAsset.model_type.ilike(s),
                FixedAsset.serial_no.ilike(s),
                FixedAsset.location.ilike(s),
            )
        )

    total_count = query.count()
    total_pages = max(1, (total_count + limit - 1) // limit)
    offset = (page - 1) * limit
    items = query.order_by(desc(FixedAsset.acquisition_date), desc(FixedAsset.id)).offset(offset).limit(limit).all()

    summary = _calc_fixed_asset_summary(db, target_store)

    return PaginatedFixedAssetsOut(
        total_count=total_count,
        page=page,
        limit=limit,
        total_pages=total_pages,
        summary=summary,
        items=items
    )


@router.post("/fixed-assets", response_model=FixedAssetOut, summary="Tambah Aktiva Tetap")
def create_fixed_asset(
    payload: FixedAssetCreate,
    current_user: User = Depends(require_permission(_FIXED_ASSET_PERMS)),
    db: Session = Depends(get_db)
):
    target_store = payload.store_id or getattr(current_user, "warehouse_store_id", None) or getattr(current_user, "store_id", None) or 1
    cost = quantize_money(to_decimal(payload.acquisition_cost))
    if cost <= ZERO_MONEY:
        raise HTTPException(status_code=400, detail="Nilai perolehan harus lebih besar dari 0")

    salvage = quantize_money(to_decimal(payload.salvage_value))
    if salvage < ZERO_MONEY or salvage >= cost:
        raise HTTPException(status_code=400, detail="Nilai residu tidak boleh melebihi nilai perolehan")

    acq_source = (payload.acquisition_source or "SALDO_AWAL").strip().upper()
    if acq_source not in {"SALDO_AWAL", "CASH", "BANK", "CREDIT_AP"}:
        raise HTTPException(status_code=400, detail=f"Sumber perolehan '{acq_source}' tidak valid!")

    supplier = None
    if acq_source == "CREDIT_AP":
        if not payload.supplier_id:
            raise HTTPException(status_code=400, detail="Pembelian aset secara kredit (Utang Usaha) wajib memilih Supplier!")
        supplier = db.query(Supplier).filter(Supplier.id == payload.supplier_id).first()
        if not supplier:
            raise HTTPException(status_code=404, detail="Supplier untuk utang pembelian aset tidak ditemukan!")

    useful_months = max(1, payload.useful_life_months)
    acq_date = payload.acquisition_date or get_today_wib()

    code = (payload.asset_code or "").strip()
    if not code:
        yr = acq_date.year
        cnt = db.query(func.count(FixedAsset.id)).filter(FixedAsset.store_id == target_store).scalar() or 0
        code = f"AST-{target_store}-{yr}-{cnt + 1:04d}"
        while db.query(FixedAsset).filter(FixedAsset.asset_code == code).first():
            cnt += 1
            code = f"AST-{target_store}-{yr}-{cnt + 1:04d}"

    existing = db.query(FixedAsset).filter(FixedAsset.asset_code == code).first()
    if existing:
        raise HTTPException(status_code=409, detail=f"Kode aset '{code}' sudah terdaftar")

    asset = FixedAsset(
        store_id=target_store,
        asset_code=code,
        name=payload.name.strip(),
        brand=(payload.brand or "").strip() or None,
        model_type=(payload.model_type or "").strip() or None,
        serial_no=(payload.serial_no or "").strip() or None,
        location=(payload.location or "").strip() or None,
        category=(payload.category or "Peralatan").strip(),
        acquisition_date=acq_date,
        acquisition_cost=cost,
        acquisition_source=acq_source,
        supplier_id=supplier.id if supplier else payload.supplier_id,
        purchase_ref=(payload.purchase_ref or "").strip() or None,
        useful_life_months=useful_months,
        salvage_value=salvage,
        depreciation_method="STRAIGHT_LINE",
        accumulated_depreciation=ZERO_MONEY,
        book_value=cost,
        status=FixedAssetStatusEnum.ACTIVE,
        notes=payload.notes,
        created_by=current_user.id
    )
    db.add(asset)
    db.flush()

    if acq_source != "SALDO_AWAL":
        credit_code = {"CASH": "1101", "BANK": "1102", "CREDIT_AP": "2101"}[acq_source]
        try:
            post_entry(
                db=db,
                store_id=target_store,
                entry_date=acq_date,
                source_type=JournalSourceTypeEnum.MANUAL_ADJUSTMENT,
                source_ref=f"FA-ACQ-{asset.id}",
                description=f"Perolehan Aktiva Tetap [{asset.asset_code}] {asset.name} ({acq_source})",
                lines=[
                    {"account_code": "1501", "debit": cost, "credit": ZERO_MONEY, "description": f"Kapitalisasi {asset.name}"},
                    {"account_code": credit_code, "debit": ZERO_MONEY, "credit": cost, "description": f"Sumber dana/utang {asset.asset_code}"},
                ],
                created_by=current_user.id,
                is_adjustment=True,
            )
        except ValueError as err:
            raise HTTPException(status_code=400, detail=str(err))

        if acq_source == "CREDIT_AP":
            ref_info = f" (Ref: {asset.purchase_ref})" if asset.purchase_ref else ""
            db.add(AccountsPayable(
                payable_no=f"AP-{asset.asset_code}",
                store_id=target_store,
                supplier_id=supplier.id,
                invoice_date=acq_date,
                due_date=payload.due_date or acq_date,
                total_amount=cost,
                paid_amount=ZERO_MONEY,
                discount_amount=ZERO_MONEY,
                remaining_amount=cost,
                status=DebtStatusEnum.UNPAID,
                notes=f"Pembelian Aktiva Tetap [{asset.asset_code}] {asset.name}{ref_info}",
                created_by=current_user.id,
            ))

    db.commit()
    db.refresh(asset)
    return asset


@router.put("/fixed-assets/{asset_id}", response_model=FixedAssetOut, summary="Update Aktiva Tetap")
def update_fixed_asset(
    asset_id: int,
    payload: FixedAssetUpdate,
    current_user: User = Depends(require_permission(_FIXED_ASSET_PERMS)),
    db: Session = Depends(get_db)
):
    asset = db.query(FixedAsset).filter(FixedAsset.id == asset_id).first()
    if not asset:
        raise HTTPException(status_code=404, detail="Aktiva tetap tidak ditemukan")

    if payload.name is not None and payload.name.strip():
        asset.name = payload.name.strip()
    if payload.brand is not None:
        asset.brand = payload.brand.strip() or None
    if payload.model_type is not None:
        asset.model_type = payload.model_type.strip() or None
    if payload.serial_no is not None:
        asset.serial_no = payload.serial_no.strip() or None
    if payload.location is not None:
        asset.location = payload.location.strip() or None
    if payload.purchase_ref is not None:
        asset.purchase_ref = payload.purchase_ref.strip() or None
    if payload.category is not None and payload.category.strip():
        asset.category = payload.category.strip()
    if payload.useful_life_months is not None and payload.useful_life_months > 0:
        asset.useful_life_months = payload.useful_life_months
    if payload.salvage_value is not None:
        new_salvage = quantize_money(to_decimal(payload.salvage_value))
        if new_salvage < ZERO_MONEY or new_salvage >= to_decimal(asset.acquisition_cost):
            raise HTTPException(status_code=400, detail="Nilai residu harus >= 0 dan lebih kecil dari nilai perolehan")
        asset.salvage_value = new_salvage
    if payload.status is not None:
        try:
            asset.status = FixedAssetStatusEnum(payload.status)
        except ValueError:
            raise HTTPException(status_code=400, detail=f"Status aktiva '{payload.status}' tidak valid!")
    if payload.notes is not None:
        asset.notes = payload.notes

    db.commit()
    db.refresh(asset)
    return asset


@router.post("/fixed-assets/{asset_id}/dispose", summary="Pelepasan / Penghapusan Aktiva Tetap (Rusak / Hilang / Dijual)")
def dispose_fixed_asset(
    asset_id: int,
    payload: FixedAssetDisposeRequest,
    current_user: User = Depends(require_permission(_FIXED_ASSET_PERMS)),
    db: Session = Depends(get_db)
):
    asset = db.query(FixedAsset).filter(FixedAsset.id == asset_id).with_for_update().first()
    if not asset:
        raise HTTPException(status_code=404, detail="Aktiva tetap tidak ditemukan")

    if asset.status not in _OWNED_ASSET_STATUSES:
        raise HTTPException(status_code=400, detail=f"Aktiva '{asset.asset_code}' sudah berstatus {asset.status.value} dan tidak dapat dilepas ulang.")

    dtype = (payload.disposal_type or "").strip().upper()
    status_map = {
        "DAMAGED": FixedAssetStatusEnum.DAMAGED,
        "LOST": FixedAssetStatusEnum.LOST,
        "WRITTEN_OFF": FixedAssetStatusEnum.DISPOSED,
        "SOLD": FixedAssetStatusEnum.SOLD,
    }
    if dtype not in status_map:
        raise HTTPException(status_code=400, detail=f"Jenis pelepasan '{dtype}' tidak valid! Pilih DAMAGED, LOST, WRITTEN_OFF, atau SOLD.")

    disp_date = payload.disposal_date or get_today_wib()
    proceeds = quantize_money(to_decimal(payload.proceeds_amount)) if dtype == "SOLD" else ZERO_MONEY
    if proceeds < ZERO_MONEY:
        raise HTTPException(status_code=400, detail="Nominal hasil penjualan aset tidak boleh negatif.")

    p_acc_code = (payload.proceeds_account_code or "1101").strip()
    if proceeds > ZERO_MONEY and p_acc_code not in {"1101", "1102"}:
        raise HTTPException(status_code=400, detail="Akun penerima hasil jual harus 1101 (Kas Tunai) atau 1102 (Bank).")

    cost = quantize_money(to_decimal(asset.acquisition_cost))
    accum = quantize_money(to_decimal(asset.accumulated_depreciation))
    cur_book = quantize_money(cost - accum)
    diff = quantize_money(proceeds - cur_book)

    lines = []
    if proceeds > ZERO_MONEY:
        lines.append({"account_code": p_acc_code, "debit": proceeds, "credit": ZERO_MONEY, "description": f"Penerimaan jual {asset.asset_code}"})
    if accum > ZERO_MONEY:
        lines.append({"account_code": "1502", "debit": accum, "credit": ZERO_MONEY, "description": f"Tutup akumulasi penyusutan {asset.asset_code}"})
    if diff < ZERO_MONEY:
        lines.append({"account_code": "6104", "debit": -diff, "credit": ZERO_MONEY, "description": f"Rugi {dtype.lower()} aset {asset.asset_code}"})
    elif diff > ZERO_MONEY:
        lines.append({"account_code": "4201", "debit": ZERO_MONEY, "credit": diff, "description": f"Laba pelepasan aset {asset.asset_code}"})
    lines.append({"account_code": "1501", "debit": ZERO_MONEY, "credit": cost, "description": f"Hapus nilai perolehan {asset.asset_code}"})

    try:
        je = post_entry(
            db=db,
            store_id=asset.store_id,
            entry_date=disp_date,
            source_type=JournalSourceTypeEnum.MANUAL_ADJUSTMENT,
            source_ref=f"FA-DISP-{asset.id}",
            description=f"Pelepasan/Hapus Buku Aktiva [{asset.asset_code}] {asset.name} ({dtype})",
            lines=lines,
            created_by=current_user.id,
            is_adjustment=True,
        )
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err))

    asset.status = status_map[dtype]
    asset.disposal_type = dtype
    asset.disposal_date = disp_date
    asset.disposal_proceeds = proceeds
    asset.disposal_reason = (payload.reason or "").strip() or None
    asset.book_value = ZERO_MONEY

    db.commit()
    db.refresh(asset)
    return {
        "status": "success",
        "message": f"Aktiva '{asset.name}' ({dtype}) berhasil dilepas dan dijurnal ({je.entry_no}).",
        "journal_entry_no": je.entry_no,
        "loss_or_gain": float(diff),
        "asset": FixedAssetOut.model_validate(asset).model_dump() if hasattr(FixedAssetOut, "model_validate") else None,
    }


@router.delete("/fixed-assets/{asset_id}", summary="Hapus Draft Aktiva Tetap")
def delete_fixed_asset(
    asset_id: int,
    current_user: User = Depends(require_permission(_FIXED_ASSET_PERMS)),
    db: Session = Depends(get_db)
):
    asset = db.query(FixedAsset).filter(FixedAsset.id == asset_id).first()
    if not asset:
        raise HTTPException(status_code=404, detail="Aktiva tetap tidak ditemukan")

    has_acq_je = db.query(JournalEntry.id).filter(
        JournalEntry.store_id == asset.store_id,
        JournalEntry.source_type == JournalSourceTypeEnum.MANUAL_ADJUSTMENT,
        JournalEntry.source_ref == f"FA-ACQ-{asset.id}",
    ).first()
    if to_decimal(asset.accumulated_depreciation) > ZERO_MONEY or asset.status not in _OWNED_ASSET_STATUSES or has_acq_je:
        raise HTTPException(
            status_code=400,
            detail="Aktiva yang sudah disusutkan, terjurnal perolehan, atau sudah dilepas tidak dapat dihapus permanen. Gunakan tombol 'Lepas / Rusak / Hilang' demi menjaga audit trail akuntansi."
        )

    db.delete(asset)
    db.commit()
    return {"status": "success", "message": f"Aktiva '{asset.name}' berhasil dihapus."}
