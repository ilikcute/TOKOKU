import io
import csv
import secrets
import calendar
import logging
from pathlib import Path
from fastapi import APIRouter, Depends, HTTPException, Query, Header, Request
from fastapi.responses import PlainTextResponse, HTMLResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session, joinedload, selectinload
from sqlalchemy import or_, desc, func, and_, case
from sqlalchemy.exc import IntegrityError
from typing import List, Optional, Union, Dict, Any
from datetime import datetime, date, timedelta
from decimal import Decimal
from urllib.parse import unquote
from app.utils.money import to_decimal, quantize_money, ZERO_MONEY, money_to_float
from app.utils.spreadsheet import sanitize_spreadsheet_cell
from app.auth import (
    enforce_store_access,
    resolve_scoped_store_id,
    resolve_request_ip,
    check_opname_token_rate_limit,
    record_opname_token_failure,
    clear_opname_token_failures,
)

from app.database import get_db
from app.models import (
    AccountsPayable,
    PayableInstallment,
    AccountsReceivable,
    ReceivableInstallment,
    DebtStatusEnum,
    PaymentMethodEnum,
    ShiftStatusEnum,
    Customer,
    Supplier,
    User,
    ShiftLog,
    GoodsReceipt,
    Transaction,
    TransactionDetail,
    SalesReturn,
    PurchaseReturn,
    Account,
    JournalEntry,
    AccountTypeEnum,
    NormalBalanceEnum,
    JournalSourceTypeEnum,
    JournalEntryStatusEnum,
    CashMovement,
    CashMovementEnum,
    FixedAsset,
    FixedAssetStatusEnum,
    WarehouseStore,
    AssetConditionEnum,
    AssetOpnameStatusEnum,
    FixedAssetOpnameSession,
    FixedAssetOpnameItem,
)

from app.schemas import (
    AccountsPayableOut,
    PayableInstallmentCreate,
    PayableInstallmentOut,
    AccountsReceivableOut,
    ReceivableInstallmentCreate,
    ReceivableInstallmentOut,
    PaginatedAccountsPayableOut,
    PaginatedAccountsReceivableOut,
    JournalEntryManualCreate,
    OpeningBalanceCreate,
    JournalEntryOut,
    FixedAssetCreate,
    FixedAssetUpdate,
    FixedAssetOut,
    FixedAssetSummaryOut,
    PaginatedFixedAssetsOut,
    FixedAssetDepreciationRequest,
    FixedAssetDepreciationResult,
    FixedAssetDisposeRequest,
    FixedAssetOpnameStartRequest,
    FixedAssetOpnameScanRequest,
    FixedAssetOpnameFinalizeRequest,
)
from app.auth import get_current_user_optional, has_permission, require_permission
from app.utils.timezone import get_today_wib, get_now_wib_naive, now_wib
from app.services.document_number_service import generate_document_number
from app.services.journal_service import (
    post_from_ap_payment,
    post_from_ar_payment,
    post_entry,
    is_period_locked,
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
    enforce_store_access(current_user, debt.store_id)

    doc_no = debt.payable_no if is_payable else debt.receivable_no
    if debt.status == DebtStatusEnum.PAID:
        raise HTTPException(status_code=400, detail=f"{label} '{doc_no}' sudah lunas penuh!")
    if debt.status == DebtStatusEnum.CANCELLED:
        raise HTTPException(status_code=400, detail=f"{label} '{doc_no}' berstatus dibatalkan (CANCELLED) dan tidak dapat dibayar.")

    pay_amt = quantize_money(to_decimal(payload.amount))
    disc_amt = quantize_money(to_decimal(payload.discount_amount or 0.0))
    penalty_amt = quantize_money(to_decimal(payload.penalty_amount or 0.0))

    if pay_amt <= ZERO_MONEY:
        verb = "pembayaran" if is_payable else "setoran"
        raise HTTPException(status_code=400, detail=f"Nominal {verb} cicilan harus lebih besar dari Rp 0!")
    if penalty_amt < ZERO_MONEY:
        raise HTTPException(status_code=400, detail="Nominal denda/penalti keterlambatan tidak boleh bernilai negatif!")

    current_rem = quantize_money(to_decimal(debt.remaining_amount))
    effective_rem = current_rem if is_payable else quantize_money(current_rem + penalty_amt)
    total_reduction = quantize_money(pay_amt + disc_amt)
    if total_reduction > effective_rem:
        action_lbl = "bayar + diskon" if is_payable else "setoran + potongan"
        raise HTTPException(
            status_code=400,
            detail=f"Jumlah {action_lbl} (Rp {float(total_reduction):,.0f}) melebihi sisa {label.lower()} saat ini (Rp {float(effective_rem):,.0f})!"
        )

    method_enum = PaymentMethodEnum.CASH
    if payload.payment_method:
        raw_pm = str(payload.payment_method).strip().upper()
        if raw_pm in ("SPLIT", "POINT", "CREDIT"):
            raise HTTPException(status_code=400, detail=f"Metode pembayaran '{raw_pm}' tidak valid untuk pelunasan cicilan {label}.")
        try:
            method_enum = PaymentMethodEnum[raw_pm]
        except KeyError as exc:
            raise HTTPException(
                status_code=400,
                detail=f"Metode pembayaran '{payload.payment_method}' tidak valid! Pilih CASH, TRANSFER, DEBIT, atau QRIS."
            ) from exc

    # Cocokkan shift aktif hari ini dengan toko faktur & kunci baris saat tunai agar tidak race dengan close_shift
    shift_q = db.query(ShiftLog).filter(
        ShiftLog.user_id == current_user.id,
        ShiftLog.store_id == debt.store_id,
        ShiftLog.status == ShiftStatusEnum.OPEN
    ).order_by(ShiftLog.id.desc())
    if method_enum == PaymentMethodEnum.CASH:
        shift_q = shift_q.with_for_update()
    active_shift = shift_q.first()
    if active_shift and active_shift.start_time and active_shift.start_time.date() != get_today_wib():
        active_shift = None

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
                "payment_date": get_now_wib_naive(),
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
                    # Untuk AP, kas keluar mencakup denda keterlambatan (konsisten dengan Credit 1101 di post_from_ap_payment).
                    amount=quantize_money(to_decimal(inst.amount) + to_decimal(inst.penalty_amount or 0)) if is_payable else inst.amount,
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
    store_id = resolve_scoped_store_id(current_user, store_id)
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
    enforce_store_access(current_user, ap.store_id)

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
    store_id = resolve_scoped_store_id(current_user, store_id)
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
    enforce_store_access(current_user, ar.store_id)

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
    store_id = resolve_scoped_store_id(current_user, store_id)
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
    store_id = resolve_scoped_store_id(current_user, store_id)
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
    ).filter(or_(Transaction.status.is_(None), Transaction.status != "VOID"))
    if store_id:
        trx_q = trx_q.filter(Transaction.store_id == store_id)
    if t_start is not None:
        trx_q = trx_q.filter(Transaction.created_at >= t_start)
    if t_end is not None:
        trx_q = trx_q.filter(Transaction.created_at < datetime.combine(t_end.date() + timedelta(days=1), datetime.min.time()))
    trx_agg = trx_q.first()

    keluar_gross = to_decimal(trx_agg.tax if trx_agg else 0)
    dpp_keluar = to_decimal(trx_agg.dpp if trx_agg else 0)
    jml_trx = int(trx_agg.jml if trx_agg else 0)

    # --- Retur penjualan (pengurang PPN keluaran) ---
    ret_q = db.query(
        func.coalesce(func.sum(SalesReturn.tax_amount), 0).label("tax"),
        func.coalesce(
            func.sum(case((SalesReturn.tax_amount > 0, SalesReturn.total_amount - SalesReturn.tax_amount), else_=0)),
            0,
        ).label("dpp"),
        func.count(SalesReturn.id).label("jml")
    ).filter(or_(SalesReturn.status.is_(None), SalesReturn.status != "CANCELLED"))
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

    # --- PPN MASUKAN (BRUTO DARI BPB — DPP menjumlahkan nilai seluruh BPB sesuai kontrak PPN-001 Fase 5) ---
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

    # --- Retur pembelian (pengurang PPN masukan — hanya retur kena pajak yang masuk DPP) ---
    pret_q = db.query(
        func.coalesce(func.sum(PurchaseReturn.tax_amount), 0).label("tax"),
        func.coalesce(
            func.sum(case((PurchaseReturn.tax_amount > 0, PurchaseReturn.total_amount), else_=0)),
            0,
        ).label("dpp"),
        func.count(PurchaseReturn.id).label("jml"),
    ).filter(or_(PurchaseReturn.status.is_(None), PurchaseReturn.status != "CANCELLED"))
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
    store_id = resolve_scoped_store_id(current_user, store_id)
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
    ).filter(or_(Transaction.status.is_(None), Transaction.status != "VOID"))
    if store_id:
        trx_q = trx_q.filter(Transaction.store_id == store_id)
    if t_start is not None:
        trx_q = trx_q.filter(Transaction.created_at >= t_start)
    if t_end is not None:
        trx_q = trx_q.filter(Transaction.created_at < datetime.combine(t_end.date() + timedelta(days=1), datetime.min.time()))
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
    sr_q = db.query(SalesReturn).options(joinedload(SalesReturn.transaction)).filter(
        or_(SalesReturn.status.is_(None), SalesReturn.status != "CANCELLED")
    )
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
    ).filter(or_(PurchaseReturn.status.is_(None), PurchaseReturn.status != "CANCELLED"))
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
    store_id = resolve_scoped_store_id(current_user, store_id)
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

    cur_wib = now_wib()
    masa_pajak = t_start.month if t_start else cur_wib.month
    tahun_pajak = t_start.year if t_start else cur_wib.year

    output = io.StringIO()
    writer = csv.writer(output, lineterminator="\r\n")

    total_records = 0
    total_dpp = Decimal("0")
    total_ppn = Decimal("0")
    keluaran_dpp = Decimal("0")
    keluaran_ppn = Decimal("0")
    masukan_dpp = Decimal("0")
    masukan_ppn = Decimal("0")
    retur_keluaran_dpp = Decimal("0")
    retur_keluaran_ppn = Decimal("0")
    retur_masukan_dpp = Decimal("0")
    retur_masukan_ppn = Decimal("0")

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

        trx_id_q = db.query(Transaction.id).filter(
            Transaction.tax > 0,
            or_(Transaction.status.is_(None), Transaction.status != "VOID"),
        )
        if store_id:
            trx_id_q = trx_id_q.filter(Transaction.store_id == store_id)
        if t_start is not None:
            trx_id_q = trx_id_q.filter(Transaction.created_at >= t_start)
        if t_end is not None:
            trx_id_q = trx_id_q.filter(Transaction.created_at < datetime.combine(t_end.date() + timedelta(days=1), datetime.min.time()))
        trx_ids = [r[0] for r in trx_id_q.order_by(Transaction.created_at).all()]

        # Tulis langsung per chunk 500 ID & lepas objek ORM agar RAM konstan pada toko 100k+ transaksi
        for i in range(0, len(trx_ids), 500):
            chunk_ids = trx_ids[i:i + 500]
            trx_chunk = (
                db.query(Transaction).options(
                    joinedload(Transaction.customer),
                    selectinload(Transaction.details).joinedload(TransactionDetail.product)
                ).filter(Transaction.id.in_(chunk_ids)).order_by(Transaction.created_at).all()
            )
            for trx in trx_chunk:
                t_dt = trx.created_at or get_now_wib_naive()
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
                keluaran_dpp += Decimal(str(dpp_round))
                keluaran_ppn += Decimal(str(ppn_round))
                total_dpp += Decimal(str(dpp_round))
                total_ppn += Decimal(str(ppn_round))
                total_records += 1

                # Nomor Faktur: 16 digit sesuai nomor transaksi atau urutan
                no_faktur = f"010{t_tahun % 100:02d}{t_masa:02d}{trx.id:09d}"

                # Baris FK
                writer.writerow([sanitize_spreadsheet_cell(x) for x in [
                    "FK", "01", "0", no_faktur, t_masa, t_tahun, tgl_str,
                    npwp_nik, nama_cust, alamat_cust, dpp_round, ppn_round,
                    0, "", 0, 0, 0, 0, trx.transaction_no
                ]])

                # Baris OF (pastikan HARGA_TOTAL - DISKON == DPP bahkan untuk mode inklusif PPN)
                if trx.details:
                    for d in trx.details:
                        if not bool(getattr(d, "is_taxable", True)):
                            continue
                        item_dpp_dec = to_decimal(d.tax_base if hasattr(d, "tax_base") and d.tax_base is not None else d.subtotal)
                        item_dpp = int(round(float(item_dpp_dec)))
                        if item_dpp <= 0:
                            continue
                        item_ppn_dec = to_decimal(d.tax_amount if hasattr(d, "tax_amount") and d.tax_amount is not None else 0.0)
                        item_ppn = int(round(float(item_ppn_dec)))
                        sub_dec = to_decimal(d.subtotal or 0)
                        is_incl = (
                            item_ppn_dec > ZERO_MONEY
                            and item_dpp_dec > ZERO_MONEY
                            and abs(item_dpp_dec - sub_dec) > Decimal("0.05")
                        )
                        raw_disc = to_decimal(d.discount_amount or 0.0)
                        if is_incl and (item_dpp_dec + item_ppn_dec) > ZERO_MONEY:
                            disc = int(round(float(raw_disc * item_dpp_dec / (item_dpp_dec + item_ppn_dec))))
                        else:
                            disc = int(round(float(raw_disc)))
                        p_code = d.product.barcode or d.product.code if d.product else f"PRD{d.product_id}"
                        p_name = d.product.name if d.product else f"Item #{d.product_id}"
                        qty = float(d.qty)
                        tot_pr = item_dpp + disc
                        sell_pr = int(round(tot_pr / qty)) if qty > 0 else tot_pr

                        writer.writerow([sanitize_spreadsheet_cell(x) for x in [
                            "OF", p_code, p_name, sell_pr, qty,
                            tot_pr, disc, item_dpp, item_ppn, 0, 0
                        ]])
            db.expire_all()

    if doc_type in ("masukan", "semua"):
        # Header e-Faktur Pajak Masukan (FM)
        writer.writerow([
            "FM", "KD_JENIS_TRANSAKSI", "FG_PENGGANTI", "NOMOR_FAKTUR", "MASA_PAJAK",
            "TAHUN_PAJAK", "TANGGAL_FAKTUR", "NPWP", "NAMA", "ALAMAT_LENGKAP",
            "JUMLAH_DPP", "JUMLAH_PPN", "JUMLAH_PPNBM", "IS_CREDITABLE"
        ])

        gr_id_q = db.query(GoodsReceipt.id).filter(GoodsReceipt.tax_amount > 0)
        if store_id:
            gr_id_q = gr_id_q.filter(GoodsReceipt.store_id == store_id)
        if t_start is not None:
            gr_id_q = gr_id_q.filter(GoodsReceipt.receipt_date >= t_start.date())
        if t_end is not None:
            gr_id_q = gr_id_q.filter(GoodsReceipt.receipt_date <= t_end.date())
        gr_ids = [r[0] for r in gr_id_q.order_by(GoodsReceipt.receipt_date).all()]

        for i in range(0, len(gr_ids), 500):
            chunk_ids = gr_ids[i:i + 500]
            gr_chunk = (
                db.query(GoodsReceipt).options(joinedload(GoodsReceipt.supplier))
                .filter(GoodsReceipt.id.in_(chunk_ids)).order_by(GoodsReceipt.receipt_date).all()
            )
            for gr in gr_chunk:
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
                masukan_dpp += Decimal(str(dpp_round))
                masukan_ppn += Decimal(str(ppn_round))
                total_dpp += Decimal(str(dpp_round))
                total_ppn += Decimal(str(ppn_round))
                total_records += 1

                nomor_faktur = gr.delivery_note_no or gr.receipt_no

                writer.writerow([sanitize_spreadsheet_cell(x) for x in [
                    "FM", "01", "0", nomor_faktur, g_masa, g_tahun, tgl_str,
                    supp_npwp, supp_name, supp_address, dpp_round, ppn_round, 0, 1
                ]])
            db.expire_all()

    if doc_type in ("retur", "semua"):
        writer.writerow([
            "NR", "JENIS_RETUR", "NOMOR_RETUR", "TANGGAL_RETUR", "MASA_PAJAK",
            "TAHUN_PAJAK", "NPWP", "NAMA", "JUMLAH_DPP_RETUR", "JUMLAH_PPN_RETUR"
        ])
        sr_id_q = db.query(SalesReturn.id).filter(
            SalesReturn.tax_amount > 0,
            or_(SalesReturn.status.is_(None), SalesReturn.status != "CANCELLED"),
        )
        pr_ret_id_q = db.query(PurchaseReturn.id).filter(
            PurchaseReturn.tax_amount > 0,
            or_(PurchaseReturn.status.is_(None), PurchaseReturn.status != "CANCELLED"),
        )
        if store_id:
            sr_id_q = sr_id_q.filter(SalesReturn.store_id == store_id)
            pr_ret_id_q = pr_ret_id_q.filter(PurchaseReturn.store_id == store_id)
        if t_start is not None:
            sr_id_q = sr_id_q.filter(SalesReturn.return_date >= t_start.date())
            pr_ret_id_q = pr_ret_id_q.filter(PurchaseReturn.return_date >= t_start.date())
        if t_end is not None:
            sr_id_q = sr_id_q.filter(SalesReturn.return_date <= t_end.date())
            pr_ret_id_q = pr_ret_id_q.filter(PurchaseReturn.return_date <= t_end.date())
        sr_ids = [r[0] for r in sr_id_q.order_by(SalesReturn.return_date).all()]
        pr_ret_ids = [r[0] for r in pr_ret_id_q.order_by(PurchaseReturn.return_date).all()]

        for i in range(0, len(sr_ids), 500):
            sr_chunk = (
                db.query(SalesReturn).options(joinedload(SalesReturn.customer))
                .filter(SalesReturn.id.in_(sr_ids[i:i + 500])).order_by(SalesReturn.return_date).all()
            )
            for sr in sr_chunk:
                r_dt = sr.return_date or get_today_wib()
                ppn_r = int(round(float(sr.tax_amount or 0.0)))
                dpp_r = int(round(max(0.0, float(sr.total_amount or 0.0) - float(sr.tax_amount or 0.0))))
                cust_npwp = (sr.customer.id_card_number.strip().replace("-", "").replace(".", "") if (sr.customer and sr.customer.id_card_number) else "000000000000000")
                cust_nm = (sr.customer.name if sr.customer else "Pelanggan Umum") or "Pelanggan Umum"
                retur_keluaran_dpp += Decimal(str(dpp_r))
                retur_keluaran_ppn += Decimal(str(ppn_r))
                total_dpp -= Decimal(str(dpp_r))
                total_ppn -= Decimal(str(ppn_r))
                total_records += 1
                writer.writerow([sanitize_spreadsheet_cell(x) for x in [
                    "NR", "RETUR_KELUARAN", sr.return_no, r_dt.strftime("%d/%m/%Y"),
                    r_dt.month, r_dt.year, cust_npwp, cust_nm, dpp_r, ppn_r
                ]])
            db.expire_all()
        for i in range(0, len(pr_ret_ids), 500):
            pr_chunk = (
                db.query(PurchaseReturn).options(joinedload(PurchaseReturn.supplier))
                .filter(PurchaseReturn.id.in_(pr_ret_ids[i:i + 500])).order_by(PurchaseReturn.return_date).all()
            )
            for pr_r in pr_chunk:
                r_dt = pr_r.return_date or get_today_wib()
                ppn_r = int(round(float(pr_r.tax_amount or 0.0)))
                dpp_r = int(round(float(pr_r.total_amount or 0.0)))
                s_npwp = (pr_r.supplier.npwp.strip().replace("-", "").replace(".", "") if (pr_r.supplier and pr_r.supplier.npwp) else "000000000000000")
                s_nm = (pr_r.supplier.name if pr_r.supplier else "Supplier Umum") or "Supplier Umum"
                retur_masukan_dpp += Decimal(str(dpp_r))
                retur_masukan_ppn += Decimal(str(ppn_r))
                total_dpp += Decimal(str(dpp_r))
                total_ppn += Decimal(str(ppn_r))
                total_records += 1
                writer.writerow([sanitize_spreadsheet_cell(x) for x in [
                    "NR", "RETUR_MASUKAN", pr_r.return_no, r_dt.strftime("%d/%m/%Y"),
                    r_dt.month, r_dt.year, s_npwp, s_nm, dpp_r, ppn_r
                ]])
            db.expire_all()

    if doc_type == "semua":
        net_keluaran_dpp = keluaran_dpp - retur_keluaran_dpp
        net_ppn = (keluaran_ppn - retur_keluaran_ppn) - (masukan_ppn - retur_masukan_ppn)
        total_dpp = net_keluaran_dpp
        total_ppn = net_ppn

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
        "summary_breakdown": {
            "keluaran": {"dpp": float(keluaran_dpp), "ppn": float(keluaran_ppn)},
            "masukan": {"dpp": float(masukan_dpp), "ppn": float(masukan_ppn)},
            "retur_keluaran": {"dpp": float(retur_keluaran_dpp), "ppn": float(retur_keluaran_ppn)},
            "retur_masukan": {"dpp": float(retur_masukan_dpp), "ppn": float(retur_masukan_ppn)},
            "net_ppn": float((keluaran_ppn - retur_keluaran_ppn) - (masukan_ppn - retur_masukan_ppn)),
        },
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
    target_store = resolve_scoped_store_id(
        current_user,
        effective_store,
        "Akses ditolak: Anda hanya dapat melihat ringkasan aktiva tetap cabang Anda sendiri.",
    )
    return _calc_fixed_asset_summary(db, target_store)


def execute_fixed_assets_depreciation(
    db: Session,
    store_id: int,
    year: int,
    month: int,
    user_id: int = 1,
    create_journal: bool = True,
    allow_locked_period: bool = False,
) -> FixedAssetDepreciationResult:
    """
    ⚡ ENGINE PENYUSUTAN AKTIVA TETAP TOKOKU:
    Mengeksekusi penyusutan bulanan (metode garis lurus) untuk seluruh aktiva tetap aktif
    pada toko tertentu dan memposting jurnal umum secara atomik.
    Dipanggil otomatis saat proses Month End (Tutup Buku Bulanan / EOM).
    """
    if month < 1 or month > 12:
        raise HTTPException(status_code=400, detail="Bulan harus antara 1 sampai 12")
    if not allow_locked_period and is_period_locked(db, store_id, year, month):
        raise HTTPException(
            status_code=400,
            detail=f"Penyusutan ditolak: Periode {year}-{month:02d} sudah ditutup buku permanen (EOM LOCKED)!"
        )

    last_day = calendar.monthrange(year, month)[1]
    depr_date = date(year, month, last_day)
    source_ref = f"EOM-DEP-{store_id}-{year}{month:02d}"

    # Idempoten: bila jurnal penyusutan bulan ini sudah pernah diposting, jangan susutkan ulang aset
    if create_journal:
        already_je = db.query(JournalEntry).filter(
            JournalEntry.store_id == store_id,
            JournalEntry.source_type.in_([JournalSourceTypeEnum.MANUAL_ADJUSTMENT, JournalSourceTypeEnum.EOM_CLOSING]),
            JournalEntry.source_ref == source_ref,
            JournalEntry.status == JournalEntryStatusEnum.POSTED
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
        try:
            je = post_entry(
                db=db,
                store_id=store_id,
                entry_date=depr_date,
                source_type=JournalSourceTypeEnum.MANUAL_ADJUSTMENT,
                source_ref=source_ref,
                description=f"Penyusutan Aktiva Tetap Periode {year}-{month:02d} ({len(processed_details)} Aset)",
                lines=[
                    {
                        "account_code": acc_expense.code,
                        "debit": quantize_money(total_depr),
                        "credit": ZERO_MONEY,
                        "description": f"Beban Penyusutan Aktiva Tetap {year}-{month:02d}",
                    },
                    {
                        "account_code": acc_accum.code,
                        "debit": ZERO_MONEY,
                        "credit": quantize_money(total_depr),
                        "description": f"Akumulasi Penyusutan Aktiva Tetap {year}-{month:02d}",
                    },
                ],
                created_by=user_id,
                is_adjustment=True,
                allow_locked_period=allow_locked_period,
            )
            journal_entry_no = je.entry_no
        except ValueError as je_err:
            raise HTTPException(status_code=400, detail=str(je_err)) from je_err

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
    target_store = resolve_scoped_store_id(
        current_user,
        payload.store_id,
        "Akses ditolak: Anda hanya dapat memposting penyusutan aktiva tetap cabang Anda sendiri.",
    ) or getattr(current_user, "warehouse_store_id", None) or 1
    if not payload.create_journal:
        raise HTTPException(
            status_code=400,
            detail="Penyusutan aktiva tetap wajib diposting ke General Ledger (create_journal=True) agar register aset selalu sinkron dengan GL.",
        )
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
    target_store = resolve_scoped_store_id(
        current_user,
        effective_store,
        "Akses ditolak: Anda hanya dapat melihat daftar aktiva tetap cabang Anda sendiri.",
    )
    query = db.query(FixedAsset)
    if target_store:
        query = query.filter(FixedAsset.store_id == target_store)

    if isinstance(category, str) and category and category != "Semua Kategori":
        query = query.filter(FixedAsset.category == category)

    if isinstance(status, str) and status and status != "Semua Status":
        st_raw = status.strip()
        st_enum = None
        for member in FixedAssetStatusEnum:
            if st_raw.upper() in (member.name.upper(), str(member.value).upper()):
                st_enum = member
                break
        if st_enum is None:
            raise HTTPException(status_code=400, detail=f"Status aktiva tetap '{status}' tidak valid!")
        query = query.filter(FixedAsset.status == st_enum)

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
    target_store = resolve_scoped_store_id(
        current_user,
        payload.store_id,
        "Akses ditolak: Anda hanya dapat menambah aktiva tetap di cabang Anda sendiri.",
    ) or getattr(current_user, "warehouse_store_id", None) or 1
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
    if is_period_locked(db, target_store, acq_date.year, acq_date.month):
        raise HTTPException(
            status_code=400,
            detail=f"Periode {acq_date.year}-{acq_date.month:02d} sudah ditutup buku (EOM LOCKED). Tidak dapat menambah aktiva tetap pada periode terkunci."
        )
    try:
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
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail=f"Kode aset '{code}' sudah terdaftar")
    db.refresh(asset)
    return asset


class _AssetImageDecodePayload(BaseModel):
    image_base64: str


def _execute_asset_disposal(
    db: Session,
    asset: FixedAsset,
    dtype: str,
    disp_date: date,
    proceeds: Decimal,
    p_acc_code: str,
    reason: Optional[str],
    user_id: int,
):
    """Menjalankan pelepasan/hapus buku satu aktiva + posting jurnal tanpa commit top-level."""
    if asset.status not in _OWNED_ASSET_STATUSES:
        raise HTTPException(
            status_code=400,
            detail=f"Aktiva '{asset.asset_code}' sudah berstatus {asset.status.value} dan tidak dapat dilepas ulang."
        )

    dtype_norm = (dtype or "").strip().upper()
    status_map = {
        "DAMAGED": FixedAssetStatusEnum.DAMAGED,
        "LOST": FixedAssetStatusEnum.LOST,
        "WRITTEN_OFF": FixedAssetStatusEnum.DISPOSED,
        "SOLD": FixedAssetStatusEnum.SOLD,
    }
    if dtype_norm not in status_map:
        raise HTTPException(
            status_code=400,
            detail=f"Jenis pelepasan '{dtype_norm}' tidak valid! Pilih DAMAGED, LOST, WRITTEN_OFF, atau SOLD."
        )

    proceeds_val = quantize_money(to_decimal(proceeds)) if dtype_norm == "SOLD" else ZERO_MONEY
    if proceeds_val < ZERO_MONEY:
        raise HTTPException(status_code=400, detail="Nominal hasil penjualan aset tidak boleh negatif.")

    acc_code = (p_acc_code or "1101").strip()
    if proceeds_val > ZERO_MONEY and acc_code not in {"1101", "1102"}:
        raise HTTPException(status_code=400, detail="Akun penerima hasil jual harus 1101 (Kas Tunai) atau 1102 (Bank).")

    cost = quantize_money(to_decimal(asset.acquisition_cost))
    accum = quantize_money(to_decimal(asset.accumulated_depreciation))
    cur_book = quantize_money(cost - accum)
    diff = quantize_money(proceeds_val - cur_book)

    lines = []
    if proceeds_val > ZERO_MONEY:
        lines.append({"account_code": acc_code, "debit": proceeds_val, "credit": ZERO_MONEY, "description": f"Penerimaan jual {asset.asset_code}"})
    if accum > ZERO_MONEY:
        lines.append({"account_code": "1502", "debit": accum, "credit": ZERO_MONEY, "description": f"Tutup akumulasi penyusutan {asset.asset_code}"})
    if diff < ZERO_MONEY:
        lines.append({"account_code": "6104", "debit": -diff, "credit": ZERO_MONEY, "description": f"Rugi {dtype_norm.lower()} aset {asset.asset_code}"})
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
            description=f"Pelepasan/Hapus Buku Aktiva [{asset.asset_code}] {asset.name} ({dtype_norm})",
            lines=lines,
            created_by=user_id,
            is_adjustment=True,
        )
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err))

    asset.status = status_map[dtype_norm]
    asset.disposal_type = dtype_norm
    asset.disposal_date = disp_date
    asset.disposal_proceeds = proceeds_val
    asset.disposal_reason = (reason or "").strip() or None
    asset.book_value = ZERO_MONEY
    return je, diff


def _clear_asset_token_failures(scope_key: str) -> None:
    clear_opname_token_failures(f"asset:{scope_key}")


def _authenticate_asset_opname_access(
    session: FixedAssetOpnameSession,
    current_user: Optional[User],
    x_opname_token: Optional[str],
    client_ip: str = "unknown",
):
    """Autentikasi akses opname aset via Desktop JWT (RBAC + store) atau Header X-Opname-Token Mobile LAN."""
    if current_user is not None:
        if not any(has_permission(current_user, p) for p in _FIXED_ASSET_PERMS):
            raise HTTPException(status_code=403, detail="Anda tidak memiliki hak akses opname aktiva tetap")
        enforce_store_access(current_user, session.store_id)
        return

    scope_key = f"asset:sess:{session.id}"
    check_opname_token_rate_limit(scope_key, client_ip=client_ip, label="opname aset")

    effective_token = (x_opname_token or "").strip()
    if not effective_token:
        raise HTTPException(
            status_code=401,
            detail="Akses ditolak: Silakan scan QR Code resmi dari komputer kasir untuk membuka opname aset."
        )
    if not session.session_token or not secrets.compare_digest(session.session_token, effective_token):
        record_opname_token_failure(scope_key, client_ip=client_ip)
        raise HTTPException(status_code=403, detail="Token sesi opname aset tidak sah atau sudah kedaluwarsa.")
    if session.created_at and (get_now_wib_naive() - session.created_at) > timedelta(hours=24):
        raise HTTPException(status_code=403, detail="Token sesi opname aset telah kedaluwarsa (melebihi 24 jam).")
    if session.status != AssetOpnameStatusEnum.IN_PROGRESS:
        raise HTTPException(status_code=403, detail="Sesi opname aset sudah ditutup atau dibatalkan.")
    clear_opname_token_failures(scope_key, client_ip=client_ip)


def _serialize_asset_opname_item(item: FixedAssetOpnameItem, include_book_value: bool = True) -> Dict[str, Any]:
    asset = item.asset
    cond_val = item.physical_status.value if hasattr(item.physical_status, "value") else str(item.physical_status)
    return {
        "id": item.id,
        "session_id": item.session_id,
        "asset_id": item.asset_id,
        "asset_code": asset.asset_code if asset else "-",
        "asset_name": asset.name if asset else "-",
        "brand": asset.brand if asset else None,
        "model_type": asset.model_type if asset else None,
        "serial_no": asset.serial_no if asset else None,
        "category": asset.category if asset else "-",
        "asset_status": asset.status.value if asset else "-",
        "expected_status": item.expected_status,
        "expected_location": item.expected_location or "",
        "actual_location": item.actual_location or "",
        "condition": cond_val,
        "physical_status": cond_val,
        "is_checked": bool(item.is_checked),
        "disposal_applied": bool(item.disposal_applied),
        "book_value_snapshot": (float(asset.book_value or 0) if asset else 0.0) if include_book_value else None,
        "checked_by": item.checked_by_name,
        "checked_at": item.checked_at.isoformat() if item.checked_at else None,
        "notes": item.notes,
    }


def _serialize_asset_opname_session(
    db: Session,
    session: FixedAssetOpnameSession,
    include_token: bool = False,
    store_name: Optional[str] = None,
    counts: Optional[Any] = None,
) -> Dict[str, Any]:
    if store_name is None:
        store = db.query(WarehouseStore).filter(WarehouseStore.id == session.store_id).first()
        resolved_store_name = store.name if store else f"Toko #{session.store_id}"
    else:
        resolved_store_name = store_name
    if counts is None:
        counts = db.query(
            func.count(FixedAssetOpnameItem.id),
            func.coalesce(func.sum(case((FixedAssetOpnameItem.is_checked == True, 1), else_=0)), 0),
            func.coalesce(func.sum(case((FixedAssetOpnameItem.physical_status == AssetConditionEnum.FOUND_GOOD, 1), else_=0)), 0),
            func.coalesce(func.sum(case((FixedAssetOpnameItem.physical_status == AssetConditionEnum.FOUND_DAMAGED, 1), else_=0)), 0),
            func.coalesce(func.sum(case((FixedAssetOpnameItem.physical_status == AssetConditionEnum.MISSING, 1), else_=0)), 0),
        ).filter(FixedAssetOpnameItem.session_id == session.id).first()

    data = {
        "id": session.id,
        "opname_no": session.opname_no,
        "store_id": session.store_id,
        "store_name": resolved_store_name,
        "status": session.status.value if hasattr(session.status, "value") else str(session.status),
        "notes": session.notes,
        "created_by": session.created_by,
        "start_time": session.start_time.isoformat() if session.start_time else None,
        "created_at": session.created_at.isoformat() if session.created_at else None,
        "finalized_at": session.end_time.isoformat() if session.end_time else None,
        "total_assets": int(counts[0] or 0) if counts else 0,
        "checked_assets": int(counts[1] or 0) if counts else 0,
        "good_count": int(counts[2] or 0) if counts else 0,
        "damaged_count": int(counts[3] or 0) if counts else 0,
        "missing_count": int(counts[4] or 0) if counts else 0,
    }
    if include_token:
        data["session_token"] = session.session_token
    return data


@router.get("/fixed-assets/opname/mobile", response_class=HTMLResponse, include_in_schema=False)
def mobile_asset_opname_page():
    """Halaman scanner QR & pengecekan kondisi aktiva tetap untuk browser HP (LAN)."""
    tpl_path = Path(__file__).resolve().parent.parent / "templates" / "mobile_asset_opname.html"
    if not tpl_path.exists():
        raise HTTPException(status_code=404, detail="Template mobile opname aset tidak ditemukan")
    return HTMLResponse(
        content=tpl_path.read_text(encoding="utf-8"),
        headers={"Cache-Control": "no-store, no-cache, must-revalidate, max-age=0"},
    )


@router.get("/fixed-assets/opname/sessions", summary="Daftar Sesi Opname Aktiva Tetap")
def list_asset_opname_sessions(
    store_id: Optional[int] = Query(None),
    status_filter: Optional[str] = Query(None),
    limit: int = Query(50, ge=1, le=200),
    current_user: User = Depends(require_permission(_FIXED_ASSET_PERMS)),
    db: Session = Depends(get_db),
):
    q = db.query(FixedAssetOpnameSession)
    role_name = (getattr(getattr(current_user, "role", None), "name", None) or "").lower()
    user_store_id = getattr(current_user, "warehouse_store_id", None)
    if role_name != "admin" and not has_permission(current_user, "*") and user_store_id is not None:
        q = q.filter(FixedAssetOpnameSession.store_id == int(user_store_id))
    elif store_id is not None:
        q = q.filter(FixedAssetOpnameSession.store_id == store_id)

    if status_filter:
        try:
            st = AssetOpnameStatusEnum(status_filter)
            q = q.filter(FixedAssetOpnameSession.status == st)
        except ValueError:
            raise HTTPException(status_code=400, detail=f"Status opname aset '{status_filter}' tidak valid")

    sessions = q.order_by(desc(FixedAssetOpnameSession.id)).limit(limit).all()
    if not sessions:
        return []
    store_ids = {s.store_id for s in sessions if s.store_id is not None}
    store_map = {
        r[0]: r[1]
        for r in db.query(WarehouseStore.id, WarehouseStore.name).filter(WarehouseStore.id.in_(store_ids)).all()
    } if store_ids else {}
    sess_ids = [s.id for s in sessions]
    agg_rows = db.query(
        FixedAssetOpnameItem.session_id,
        func.count(FixedAssetOpnameItem.id),
        func.coalesce(func.sum(case((FixedAssetOpnameItem.is_checked == True, 1), else_=0)), 0),
        func.coalesce(func.sum(case((FixedAssetOpnameItem.physical_status == AssetConditionEnum.FOUND_GOOD, 1), else_=0)), 0),
        func.coalesce(func.sum(case((FixedAssetOpnameItem.physical_status == AssetConditionEnum.FOUND_DAMAGED, 1), else_=0)), 0),
        func.coalesce(func.sum(case((FixedAssetOpnameItem.physical_status == AssetConditionEnum.MISSING, 1), else_=0)), 0),
    ).filter(FixedAssetOpnameItem.session_id.in_(sess_ids)).group_by(FixedAssetOpnameItem.session_id).all()
    counts_map = {r[0]: r[1:] for r in agg_rows}
    return [
        _serialize_asset_opname_session(
            db,
            s,
            include_token=(s.status == AssetOpnameStatusEnum.IN_PROGRESS),
            store_name=store_map.get(s.store_id, f"Toko #{s.store_id}"),
            counts=counts_map.get(s.id, (0, 0, 0, 0, 0)),
        )
        for s in sessions
    ]


@router.get("/fixed-assets/opname/active", summary="Cek Sesi Opname Aktiva Tetap Aktif")
def get_active_asset_opname_session(
    store_id: Optional[int] = Query(None),
    session_id: Optional[int] = Query(None),
    x_opname_token: Optional[str] = Header(None, alias="X-Opname-Token"),
    request: Request = None,
    current_user: Optional[User] = Depends(get_current_user_optional),
    db: Session = Depends(get_db),
):
    if current_user is None:
        eff_token = (x_opname_token or "").strip()
        if not eff_token:
            raise HTTPException(status_code=401, detail="Sesi mobile memerlukan token QR opname aset.")
        if session_id is None and store_id is None:
            raise HTTPException(status_code=400, detail="Parameter session_id atau store_id wajib disertakan.")
        client_ip = resolve_request_ip(request)
        scope_key = f"asset:active:{session_id or 0}:{store_id or 0}"
        check_opname_token_rate_limit(scope_key, client_ip=client_ip, label="opname aset")
        q = db.query(FixedAssetOpnameSession).filter(FixedAssetOpnameSession.status == AssetOpnameStatusEnum.IN_PROGRESS)
        if session_id is not None:
            q = q.filter(FixedAssetOpnameSession.id == session_id)
        if store_id is not None:
            q = q.filter(FixedAssetOpnameSession.store_id == store_id)
        candidates = q.order_by(desc(FixedAssetOpnameSession.id)).limit(10).all()
        matched = next((s for s in candidates if s.session_token and secrets.compare_digest(s.session_token, eff_token)), None)
        if not matched:
            # Check if session already ended so mobile can show completed/locked summary cleanly
            ended_q = db.query(FixedAssetOpnameSession).filter(FixedAssetOpnameSession.status != AssetOpnameStatusEnum.IN_PROGRESS)
            if session_id is not None:
                ended_q = ended_q.filter(FixedAssetOpnameSession.id == session_id)
            elif store_id is not None:
                ended_q = ended_q.filter(FixedAssetOpnameSession.store_id == store_id)
            for ended in ended_q.order_by(desc(FixedAssetOpnameSession.id)).limit(20).all():
                if ended.session_token and secrets.compare_digest(ended.session_token, eff_token):
                    clear_opname_token_failures(scope_key, client_ip=client_ip)
                    return {"active_session": None}
            record_opname_token_failure(scope_key, client_ip=client_ip)
            raise HTTPException(status_code=403, detail="Token sesi opname aset tidak valid.")
        if matched.created_at and (get_now_wib_naive() - matched.created_at) > timedelta(hours=24):
            raise HTTPException(status_code=403, detail="Token sesi opname aset telah kedaluwarsa (melebihi 24 jam).")
        clear_opname_token_failures(scope_key, client_ip=client_ip)
        return {"active_session": _serialize_asset_opname_session(db, matched, include_token=False)}

    if not any(has_permission(current_user, p) for p in _FIXED_ASSET_PERMS):
        raise HTTPException(status_code=403, detail="Anda tidak memiliki hak akses opname aktiva tetap")

    q = db.query(FixedAssetOpnameSession).filter(FixedAssetOpnameSession.status == AssetOpnameStatusEnum.IN_PROGRESS)
    role_name = (getattr(getattr(current_user, "role", None), "name", None) or "").lower()
    user_store_id = getattr(current_user, "warehouse_store_id", None)
    if session_id is not None:
        q = q.filter(FixedAssetOpnameSession.id == session_id)
    elif role_name != "admin" and not has_permission(current_user, "*") and user_store_id is not None:
        q = q.filter(FixedAssetOpnameSession.store_id == int(user_store_id))
    elif store_id is not None:
        q = q.filter(FixedAssetOpnameSession.store_id == store_id)

    sess = q.order_by(desc(FixedAssetOpnameSession.id)).first()
    if sess and role_name != "admin" and not has_permission(current_user, "*") and user_store_id is not None:
        enforce_store_access(current_user, sess.store_id)
    return {"active_session": _serialize_asset_opname_session(db, sess, include_token=True) if sess else None}


@router.post("/fixed-assets/opname/start", summary="Mulai Sesi Opname Aktiva Tetap")
def start_asset_opname_session(
    payload: FixedAssetOpnameStartRequest,
    current_user: User = Depends(require_permission(_FIXED_ASSET_PERMS)),
    db: Session = Depends(get_db),
):
    target_store_id = payload.store_id or getattr(current_user, "warehouse_store_id", None) or 1
    enforce_store_access(current_user, target_store_id)
    db.query(WarehouseStore.id).filter(WarehouseStore.id == target_store_id).with_for_update().first()

    active_exists = db.query(FixedAssetOpnameSession).filter(
        FixedAssetOpnameSession.store_id == target_store_id,
        FixedAssetOpnameSession.status == AssetOpnameStatusEnum.IN_PROGRESS,
    ).first()
    if active_exists:
        raise HTTPException(
            status_code=400,
            detail=f"Masih ada sesi Opname Aset yang berjalan ({active_exists.opname_no}). Selesaikan atau batalkan sesi tersebut terlebih dahulu."
        )

    asset_q = db.query(FixedAsset).filter(
        FixedAsset.store_id == target_store_id,
        FixedAsset.status.in_(_OWNED_ASSET_STATUSES),
    )
    loc_filter = (payload.location_filter or "").strip() or None
    cat_filter = (payload.category_filter or "").strip() or None
    if loc_filter:
        asset_q = asset_q.filter(FixedAsset.location.ilike(f"%{loc_filter}%"))
    if cat_filter and cat_filter.lower() != "semua":
        asset_q = asset_q.filter(FixedAsset.category == cat_filter)

    assets = asset_q.order_by(FixedAsset.asset_code.asc(), FixedAsset.id.asc()).all()
    if not assets:
        raise HTTPException(status_code=400, detail="Tidak ditemukan aktiva tetap aktif yang sesuai filter untuk diopname.")

    now_wib = get_now_wib_naive()
    opname_no = generate_document_number(
        db=db,
        model=FixedAssetOpnameSession,
        column=FixedAssetOpnameSession.opname_no,
        prefix="AOP",
        store_id=target_store_id,
    )
    scope_notes = []
    if loc_filter:
        scope_notes.append(f"Lokasi: {loc_filter}")
    if cat_filter and cat_filter.lower() != "semua":
        scope_notes.append(f"Kategori: {cat_filter}")
    base_notes = (payload.notes or "").strip()
    combined_notes = " | ".join(scope_notes + ([base_notes] if base_notes else [])) or None

    session = FixedAssetOpnameSession(
        opname_no=opname_no,
        store_id=target_store_id,
        status=AssetOpnameStatusEnum.IN_PROGRESS,
        session_token=secrets.token_hex(16),
        start_time=now_wib,
        notes=combined_notes,
        created_by=current_user.id,
        created_at=now_wib,
    )
    db.add(session)
    db.flush()

    for asset in assets:
        db.add(FixedAssetOpnameItem(
            session_id=session.id,
            asset_id=asset.id,
            expected_status=asset.status.value,
            expected_location=asset.location,
            actual_location=asset.location,
            physical_status=AssetConditionEnum.UNCHECKED,
            is_checked=False,
            disposal_applied=False,
        ))

    db.commit()
    db.refresh(session)
    return {
        "status": "success",
        "message": f"Sesi Opname Aktiva '{opname_no}' dimulai ({len(assets)} aset).",
        "session": _serialize_asset_opname_session(db, session, include_token=True),
    }


@router.get("/fixed-assets/opname/{session_id}", summary="Detail Sesi & Daftar Item Opname Aktiva Tetap")
def get_asset_opname_detail(
    session_id: int,
    updated_after: Optional[datetime] = Query(None),
    x_opname_token: Optional[str] = Header(None, alias="X-Opname-Token"),
    request: Request = None,
    current_user: Optional[User] = Depends(get_current_user_optional),
    db: Session = Depends(get_db),
):
    session = db.query(FixedAssetOpnameSession).filter(FixedAssetOpnameSession.id == session_id).with_for_update(read=True).first()
    if not session:
        raise HTTPException(status_code=404, detail="Sesi Opname Aset tidak ditemukan")

    _authenticate_asset_opname_access(session, current_user, x_opname_token, client_ip=resolve_request_ip(request))
    now_sync = get_now_wib_naive()

    item_q = db.query(FixedAssetOpnameItem).options(joinedload(FixedAssetOpnameItem.asset)).filter(
        FixedAssetOpnameItem.session_id == session_id
    )
    if updated_after is not None:
        ua_naive = updated_after.replace(tzinfo=None) if getattr(updated_after, "tzinfo", None) else updated_after
        item_q = item_q.filter(
            FixedAssetOpnameItem.checked_at.isnot(None),
            FixedAssetOpnameItem.checked_at >= ua_naive,
        )

    rows = item_q.order_by(FixedAssetOpnameItem.id.asc()).all()
    return {
        "session": _serialize_asset_opname_session(
            db,
            session,
            include_token=bool(current_user and session.status == AssetOpnameStatusEnum.IN_PROGRESS),
        ),
        "items": [_serialize_asset_opname_item(r, include_book_value=(current_user is not None)) for r in rows],
        "server_time": now_sync.isoformat(),
        "is_delta": updated_after is not None,
    }


@router.post("/fixed-assets/opname/{session_id}/scan", summary="Catat Hasil Cek Fisik / Scan QR Aktiva Tetap")
def scan_asset_opname_item(
    session_id: int,
    payload: FixedAssetOpnameScanRequest,
    x_opname_token: Optional[str] = Header(None, alias="X-Opname-Token"),
    x_opname_operator: Optional[str] = Header(None, alias="X-Opname-Operator"),
    request: Request = None,
    current_user: Optional[User] = Depends(get_current_user_optional),
    db: Session = Depends(get_db),
):
    session = db.query(FixedAssetOpnameSession).filter(FixedAssetOpnameSession.id == session_id).with_for_update(read=True).first()
    if not session:
        raise HTTPException(status_code=404, detail="Sesi Opname Aset tidak ditemukan")

    _authenticate_asset_opname_access(session, current_user, x_opname_token, client_ip=resolve_request_ip(request))
    if session.status != AssetOpnameStatusEnum.IN_PROGRESS:
        raise HTTPException(status_code=400, detail=f"Sesi Opname Aset berstatus {session.status.value} dan tidak dapat diubah.")

    raw_cond = (payload.physical_status or payload.condition or "").strip().upper()
    try:
        cond = AssetConditionEnum(raw_cond)
    except ValueError:
        raise HTTPException(status_code=400, detail=f"Kondisi aset '{raw_cond}' tidak valid! Pilih FOUND_GOOD, FOUND_DAMAGED, MISSING, atau UNCHECKED.")

    base_q = db.query(FixedAssetOpnameItem).join(FixedAsset, FixedAsset.id == FixedAssetOpnameItem.asset_id).filter(
        FixedAssetOpnameItem.session_id == session_id
    )
    item = None
    if payload.item_id is not None:
        item = base_q.filter(FixedAssetOpnameItem.id == payload.item_id).first()
    elif payload.asset_id is not None:
        item = base_q.filter(FixedAssetOpnameItem.asset_id == payload.asset_id).first()
    elif payload.asset_code and payload.asset_code.strip():
        code_q = payload.asset_code.strip()
        item = base_q.filter(
            or_(
                func.lower(FixedAsset.asset_code) == code_q.lower(),
                func.lower(FixedAsset.serial_no) == code_q.lower(),
            )
        ).first()
    else:
        raise HTTPException(status_code=400, detail="Harap kirim item_id, asset_id, atau asset_code / nomor seri aset.")

    if not item:
        raise HTTPException(status_code=404, detail="Aktiva tidak ditemukan pada lembar Opname Aset sesi ini.")

    now_wib = get_now_wib_naive()
    operator_name = (
        (payload.checked_by or "").strip()
        or (unquote(x_opname_operator).strip() if x_opname_operator else "")
        or (current_user.full_name if current_user else "Petugas HP")
    )

    item.physical_status = cond
    item.is_checked = (cond != AssetConditionEnum.UNCHECKED)
    if payload.actual_location is not None:
        item.actual_location = payload.actual_location.strip() or item.expected_location
    if payload.notes is not None:
        item.notes = payload.notes.strip() or None
    item.checked_by_name = operator_name[:100]
    item.checked_at = now_wib

    db.commit()
    db.refresh(item)
    return {
        "status": "success",
        "message": f"Kondisi '{item.asset.asset_code}' disimpan: {cond.value}",
        "item": _serialize_asset_opname_item(item, include_book_value=(current_user is not None)),
    }


@router.post("/fixed-assets/opname/{session_id}/decode-image", summary="Decode QR/Barcode Aset Secara Lokal (Offline LAN)")
def decode_asset_opname_image(
    session_id: int,
    payload: _AssetImageDecodePayload,
    x_opname_token: Optional[str] = Header(None, alias="X-Opname-Token"),
    request: Request = None,
    current_user: Optional[User] = Depends(get_current_user_optional),
    db: Session = Depends(get_db),
):
    session = db.query(FixedAssetOpnameSession).filter(FixedAssetOpnameSession.id == session_id).with_for_update(read=True).first()
    if not session:
        raise HTTPException(status_code=404, detail="Sesi Opname Aset tidak ditemukan")

    _authenticate_asset_opname_access(session, current_user, x_opname_token, client_ip=resolve_request_ip(request))
    if session.status != AssetOpnameStatusEnum.IN_PROGRESS:
        raise HTTPException(status_code=400, detail="Sesi opname aset sudah selesai/dibatalkan.")

    from app.routers.inventory_router import decode_code_from_base64_image, MAX_DECODE_IMAGE_BASE64_CHARS
    if len((payload.image_base64 or "").strip()) > MAX_DECODE_IMAGE_BASE64_CHARS:
        raise HTTPException(status_code=413, detail="Ukuran gambar terlalu besar (maksimal ~3.5 MB).")
    code = decode_code_from_base64_image(payload.image_base64)
    return {"status": "ok" if code else "not_found", "code": code}


@router.post("/fixed-assets/opname/{session_id}/finalize", summary="Finalisasi Opname Aktiva Tetap & Jurnal Aset Rusak/Hilang")
def finalize_asset_opname_session(
    session_id: int,
    payload: FixedAssetOpnameFinalizeRequest,
    current_user: User = Depends(require_permission(_FIXED_ASSET_PERMS)),
    db: Session = Depends(get_db),
):
    session = db.query(FixedAssetOpnameSession).filter(FixedAssetOpnameSession.id == session_id).with_for_update().first()
    if not session:
        raise HTTPException(status_code=404, detail="Sesi Opname Aset tidak ditemukan")

    enforce_store_access(current_user, session.store_id)
    if session.status != AssetOpnameStatusEnum.IN_PROGRESS:
        raise HTTPException(status_code=400, detail=f"Sesi '{session.opname_no}' sudah berstatus {session.status.value}.")

    rows = (
        db.query(FixedAssetOpnameItem)
        .filter(FixedAssetOpnameItem.session_id == session_id)
        .order_by(FixedAssetOpnameItem.asset_id.asc())
        .all()
    )
    asset_ids = sorted({r.asset_id for r in rows})
    assets_by_id = {}
    if asset_ids:
        locked_assets = (
            db.query(FixedAsset)
            .filter(FixedAsset.id.in_(asset_ids))
            .order_by(FixedAsset.id.asc())
            .with_for_update()
            .all()
        )
        assets_by_id = {a.id: a for a in locked_assets}

    disp_date = payload.disposal_date or get_today_wib()
    now_wib = get_now_wib_naive()
    auto_dispose = (
        payload.auto_dispose_missing_damaged
        if payload.auto_dispose_missing_damaged is not None
        else payload.auto_dispose_damaged_lost
    )
    relocated_count = 0
    disposed_count = 0
    journal_nos: List[str] = []

    for r in rows:
        asset = assets_by_id.get(r.asset_id)
        if not asset:
            continue

        if payload.mark_unchecked_as_missing and r.physical_status == AssetConditionEnum.UNCHECKED:
            r.physical_status = AssetConditionEnum.MISSING
            r.is_checked = True
            r.checked_at = now_wib

        if r.physical_status == AssetConditionEnum.FOUND_GOOD:
            new_loc = (r.actual_location or "").strip()
            if new_loc and new_loc != (asset.location or ""):
                asset.location = new_loc
                relocated_count += 1
        elif r.physical_status in (AssetConditionEnum.FOUND_DAMAGED, AssetConditionEnum.MISSING):
            if auto_dispose and asset.status in _OWNED_ASSET_STATUSES:
                dtype = "DAMAGED" if r.physical_status == AssetConditionEnum.FOUND_DAMAGED else "LOST"
                reason = f"Hasil Opname Aset {session.opname_no}: {r.notes or r.physical_status.value}"
                je, _ = _execute_asset_disposal(
                    db=db,
                    asset=asset,
                    dtype=dtype,
                    disp_date=disp_date,
                    proceeds=ZERO_MONEY,
                    p_acc_code="1101",
                    reason=reason,
                    user_id=current_user.id,
                )
                r.disposal_applied = True
                disposed_count += 1
                journal_nos.append(je.entry_no)

    session.status = AssetOpnameStatusEnum.FINALIZED
    session.finalized_by = current_user.id
    session.end_time = now_wib
    if payload.notes is not None and payload.notes.strip():
        session.notes = payload.notes.strip()

    from app.utils.audit import record_audit_log
    record_audit_log(
        db, current_user, "ASSET_OPNAME_FINALIZE", "asset_opname", session.id,
        f"Finalisasi Opname Aset {session.opname_no}: pindah={relocated_count}, disposal={disposed_count}",
        store_id=session.store_id,
    )
    db.commit()
    return {
        "status": "success",
        "message": (
            f"Opname Aset '{session.opname_no}' difinalisasi: {relocated_count} aset dipindah lokasi, "
            f"{disposed_count} aset rusak/hilang dihapus buku & dijurnal."
        ),
        "relocated_count": relocated_count,
        "disposed_count": disposed_count,
        "journal_entry_nos": journal_nos,
        "session": _serialize_asset_opname_session(db, session, include_token=False),
    }


@router.post("/fixed-assets/opname/{session_id}/cancel", summary="Batalkan Sesi Opname Aktiva Tetap")
def cancel_asset_opname_session(
    session_id: int,
    current_user: User = Depends(require_permission(_FIXED_ASSET_PERMS)),
    db: Session = Depends(get_db),
):
    session = db.query(FixedAssetOpnameSession).filter(FixedAssetOpnameSession.id == session_id).with_for_update().first()
    if not session:
        raise HTTPException(status_code=404, detail="Sesi Opname Aset tidak ditemukan")

    enforce_store_access(current_user, session.store_id)
    if session.status != AssetOpnameStatusEnum.IN_PROGRESS:
        raise HTTPException(status_code=400, detail=f"Sesi '{session.opname_no}' sudah berstatus {session.status.value}.")

    now_wib = get_now_wib_naive()
    session.status = AssetOpnameStatusEnum.CANCELLED
    session.end_time = now_wib
    from app.utils.audit import record_audit_log
    record_audit_log(
        db, current_user, "ASSET_OPNAME_CANCEL", "asset_opname", session.id,
        f"Opname Aset {session.opname_no} dibatalkan",
        store_id=session.store_id,
    )
    db.commit()
    return {
        "status": "success",
        "message": f"Sesi Opname Aset '{session.opname_no}' dibatalkan tanpa mengubah master aktiva.",
    }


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
    enforce_store_access(current_user, asset.store_id)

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
            new_status = FixedAssetStatusEnum(payload.status)
        except ValueError:
            raise HTTPException(status_code=400, detail=f"Status aktiva '{payload.status}' tidak valid!")
        if new_status != asset.status:
            if asset.status not in _OWNED_ASSET_STATUSES:
                raise HTTPException(
                    status_code=400,
                    detail=f"Aktiva '{asset.asset_code}' sudah berstatus {asset.status.value} dan tidak dapat diubah statusnya via Edit."
                )
            if new_status in (
                FixedAssetStatusEnum.DAMAGED,
                FixedAssetStatusEnum.LOST,
                FixedAssetStatusEnum.DISPOSED,
                FixedAssetStatusEnum.SOLD,
            ):
                raise HTTPException(
                    status_code=400,
                    detail="Perubahan status menjadi Rusak/Hilang/Terjual/Dilepas wajib melalui menu 'Rusak / Lepas' atau 'Opname Aset' agar jurnal penghapusan buku tercatat otomatis."
                )
            asset.status = new_status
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
    enforce_store_access(current_user, asset.store_id)

    disp_date = payload.disposal_date or get_today_wib()
    dtype = (payload.disposal_type or "").strip().upper()
    proceeds = quantize_money(to_decimal(payload.proceeds_amount)) if dtype == "SOLD" else ZERO_MONEY
    je, diff = _execute_asset_disposal(
        db=db,
        asset=asset,
        dtype=dtype,
        disp_date=disp_date,
        proceeds=proceeds,
        p_acc_code=payload.proceeds_account_code or "1101",
        reason=payload.reason,
        user_id=current_user.id,
    )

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
    enforce_store_access(current_user, asset.store_id)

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
