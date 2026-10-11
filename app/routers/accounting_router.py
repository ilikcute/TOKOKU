from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.orm import Session, joinedload, selectinload
from sqlalchemy import or_, and_, desc, func
from typing import List, Optional, Dict, Any, Union
from datetime import datetime, date, timedelta
from decimal import Decimal
from app.utils.money import to_decimal, quantize_money

from app.database import get_db
from app.models import (
    AccountsPayable, PayableInstallment,
    AccountsReceivable, ReceivableInstallment,
    DebtStatusEnum, PaymentMethodEnum, ShiftStatusEnum,
    Supplier, Customer, User, ShiftLog, WarehouseStore,
    PurchaseOrder, GoodsReceipt, Transaction, SalesReturn
)

from app.schemas import (
    AccountsPayableOut, PayableInstallmentCreate, PayableInstallmentOut,
    AccountsReceivableOut, ReceivableInstallmentCreate, ReceivableInstallmentOut,
    PaginatedAccountsPayableOut, PaginatedAccountsReceivableOut
)
from app.auth import get_current_user, require_role

router = APIRouter(prefix="/api/accounting", tags=["Accounting - Accounts Payable & Receivable"])


def _serialize_ap(ap: AccountsPayable, today_val: Optional[date] = None):
    today_val = today_val or date.today()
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
    today_val = today_val or date.today()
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


def _new_installment_number(db, model, prefix, today_str=None):
    today_str = today_str or datetime.now().strftime("%Y%m%d")
    count_today = db.query(model).filter(
        model.installment_no.like(f"{prefix}-{today_str}-%")
    ).count() + 1
    return f"{prefix}-{today_str}-{count_today:04d}"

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
    current_user: User = Depends(require_role(["Admin", "Supervisor"])),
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
    today_val = date.today()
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
    current_user: User = Depends(require_role(["Admin", "Supervisor"])),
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
    current_user: User = Depends(require_role(["Admin", "Supervisor"])),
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

    # Generate Nomor Bukti Kas Keluar
    inst_no = _new_installment_number(db, PayableInstallment, "PAY-AP")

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

    # Update saldo utang dan status
    ap.paid_amount += inst.amount
    ap.discount_amount += inst.discount_amount
    ap.recalculate_status()

    db.commit()
    db.refresh(inst)

    return _serialize_ap_installment(inst)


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
    current_user: User = Depends(require_role(["Admin", "Supervisor"])),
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
    today_val = date.today()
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
    current_user: User = Depends(require_role(["Admin", "Supervisor"])),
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
    current_user: User = Depends(require_role(["Admin", "Supervisor"])),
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

    # Generate Nomor Bukti Kas Masuk
    inst_no = _new_installment_number(db, ReceivableInstallment, "PAY-AR")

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

    # Update saldo piutang dan status
    ar.paid_amount += inst.amount
    ar.discount_amount += inst.discount_amount
    ar.penalty_amount += inst.penalty_amount
    ar.recalculate_status()

    # Tambah omset kas masuk ke shift kasir aktif jika cash
    if active_shift and method_enum == PaymentMethodEnum.CASH:
        active_shift.total_cash_sales = to_decimal(active_shift.total_cash_sales) + to_decimal(inst.amount)

    db.commit()
    db.refresh(inst)

    return _serialize_ar_installment(inst)


# =============================================================================
# 3. ACCOUNTING SUMMARY (KPI CARDS DASHBOARD)
# =============================================================================
@router.get("/summary")
def get_accounting_summary(
    store_id: Optional[int] = None,
    current_user: User = Depends(require_role(["Admin", "Supervisor"])),
    db: Session = Depends(get_db)
):
    """Mengambil metrik ringkasan eksekutif untuk utang dan piutang toko"""
    today_val = date.today()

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
    current_user: User = Depends(require_role(["Admin", "Supervisor"])),
    db: Session = Depends(get_db)
):
    """
    Rekapitulasi PPN untuk satu masa pajak.

    • PPN KELUARAN = Σ Transaction.tax − Σ SalesReturn.tax_amount pada periode
      (PPN yang dikembalikan ke konsumen lewat retur penjualan mengurangi pajak
      keluaran, konsisten dengan perlakuan pada Z-Report).
    • PPN MASUKAN  = Σ GoodsReceipt.tax_amount (dari faktur pajak supplier yang
      diisi saat penerimaan barang).
    • KURANG BAYAR = keluaran − masukan. Nilai negatif berarti lebih bayar.

    CATATAN PENTING: retur pembelian ke supplier BELUM mengurangi PPN masukan,
    karena tabel purchase_returns belum menyimpan nilai pajaknya. Selama itu
    belum ada, PPN masukan pada periode yang memuat retur pembelian akan
    tercatat lebih besar dari seharusnya — jangan jadikan angka ini dasar
    pelaporan tanpa memperhitungkan hal tersebut.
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

    # --- PPN MASUKAN ---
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

    ppn_masukan = to_decimal(gr_agg.tax if gr_agg else 0)
    dpp_masuk = to_decimal(gr_agg.dpp if gr_agg else 0)
    jml_bpb = int(gr_agg.jml if gr_agg else 0)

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
        "dpp_masukan": float(quantize_money(dpp_masuk)),
        "kurang_bayar": float(kurang_bayar),
        "lebih_bayar": float(-kurang_bayar) if kurang_bayar < to_decimal(0) else 0.0,
        "jumlah_transaksi": jml_trx,
        "jumlah_penerimaan_barang": jml_bpb,
        "catatan": (
            "PPN masukan BELUM dikurangi retur pembelian (tabel purchase_returns "
            "belum menyimpan nilai pajak). Perhitungkan hal ini sebelum memakai "
            "angka ini sebagai dasar pelaporan masa pajak."
        ),
    }
