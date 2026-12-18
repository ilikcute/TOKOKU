"""
⚡ ROUTER LAPORAN KEUANGAN BACKOFFICE (FINANCIAL REPORTING ROUTER)
=============================================================================
Menyediakan REST API untuk:
1. Bagan Akun Standar (Chart of Accounts / CoA) CRUD
2. Buku Besar / Jurnal Umum (General Ledger & Journal Entries)
3. Saldo Awal & Modal (Opening Balance)
4. Neraca Saldo (Trial Balance)
5. Neraca (Laporan Posisi Keuangan / Balance Sheet)
6. Laporan Laba Rugi (Income Statement / P&L)
7. Laporan Perubahan Ekuitas (Statement of Changes in Equity)
8. Laporan Arus Kas (Cash Flow Statement - Direct Method)
9. Catatan Atas Laporan Keuangan (CALK / Notes to Financial Statements)
=============================================================================
"""

import logging
from datetime import date, datetime
from decimal import Decimal
from typing import List, Optional, Dict, Any

from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.orm import Session, joinedload, selectinload
from sqlalchemy import or_, desc
from sqlalchemy.exc import IntegrityError

from app.database import get_db
from app.models import (
    Account, JournalEntry, JournalLine, WarehouseStore,
    AccountTypeEnum, NormalBalanceEnum, JournalSourceTypeEnum, JournalEntryStatusEnum,
    User
)
from app.schemas import (
    AccountCreate, AccountUpdate, AccountOut,
    JournalLineCreate, JournalLineOut, JournalEntryManualCreate, OpeningBalanceCreate,
    JournalEntryOut, PaginatedJournalEntriesOut,
    TrialBalanceOut, BalanceSheetOut, IncomeStatementOut, EquityStatementOut,
    CashFlowStatementOut, NotesToFinancialStatementsOut
)
from app.auth import get_current_user, require_permission, enforce_store_access, resolve_scoped_store_id
from app.utils.audit import record_audit_log
from app.utils.timezone import get_now_wib_naive
from app.services.journal_service import (
    post_entry, post_opening_balance, recalculate_and_heal_financial_journals
)
from app.services.financial_report_service import (
    get_trial_balance as svc_get_trial_balance,
    get_balance_sheet as svc_get_balance_sheet,
    get_income_statement as svc_get_income_statement,
    get_equity_statement as svc_get_equity_statement,
    get_cash_flow_statement as svc_get_cash_flow_statement,
    get_notes_to_financial_statements as svc_get_notes
)

logger = logging.getLogger("tokoku.accounting.router")

router = APIRouter(prefix="/api/financial", tags=["Backoffice - Laporan Keuangan"])


# =============================================================================
# HELPER SERIALIZERS
# =============================================================================
def _serialize_journal(entry: JournalEntry) -> dict:
    lines_data = []
    for line in entry.lines:
        lines_data.append({
            "id": line.id,
            "account_id": line.account_id,
            "account_code": line.account.code if line.account else "",
            "account_name": line.account.name if line.account else "",
            "debit": line.debit,
            "credit": line.credit,
            "description": line.description,
        })
    return {
        "id": entry.id,
        "entry_no": entry.entry_no,
        "store_id": entry.store_id,
        "entry_date": entry.entry_date,
        "period_year": entry.period_year,
        "period_month": entry.period_month,
        "source_type": entry.source_type.value if hasattr(entry.source_type, "value") else str(entry.source_type),
        "source_ref": entry.source_ref,
        "daily_closing_id": entry.daily_closing_id,
        "description": entry.description,
        "total_debit": entry.total_debit,
        "total_credit": entry.total_credit,
        "status": entry.status.value if hasattr(entry.status, "value") else str(entry.status),
        "is_adjustment": entry.is_adjustment,
        "created_by": entry.created_by,
        "created_at": entry.created_at,
        "lines": lines_data,
    }


# =============================================================================
# 1. BAGAN AKUN STANDAR (CHART OF ACCOUNTS / CoA)
# =============================================================================
@router.get("/coa", response_model=List[AccountOut])
def get_chart_of_accounts(
    account_type: Optional[str] = None,
    is_active: Optional[bool] = None,
    q: Optional[str] = None,
    current_user: User = Depends(require_permission(["accounting_coa", "accounting_journal", "accounting_opening_balance"])),
    db: Session = Depends(get_db)
):
    """Mengambil seluruh daftar Bagan Akun Standar (CoA)."""
    query = db.query(Account)
    if account_type:
        try:
            acc_t = AccountTypeEnum[account_type.strip().upper()]
        except KeyError:
            raise HTTPException(status_code=400, detail=f"Tipe akun '{account_type}' tidak valid!")
        query = query.filter(Account.account_type == acc_t)
    if is_active is not None:
        query = query.filter(Account.is_active == is_active)
    if q:
        kw = f"%{q.strip()}%"
        query = query.filter(
            or_(
                Account.code.ilike(kw),
                Account.name.ilike(kw),
                Account.report_group.ilike(kw)
            )
        )
    return query.order_by(Account.code.asc()).all()


@router.post("/coa", response_model=AccountOut)
def create_chart_of_account(
    payload: AccountCreate,
    current_user: User = Depends(require_permission("accounting_coa")),
    db: Session = Depends(get_db)
):
    """Menambahkan akun CoA baru (hanya Admin). Akun berstatus non-system."""
    code_clean = payload.code.strip()
    name_clean = payload.name.strip()
    group_clean = payload.report_group.strip()
    if not code_clean or not name_clean or not group_clean:
        raise HTTPException(status_code=400, detail="Kode akun, nama akun, dan golongan laporan tidak boleh kosong!")

    existing = db.query(Account).filter(Account.code == code_clean).first()
    if existing:
        raise HTTPException(status_code=400, detail=f"Akun dengan kode '{code_clean}' sudah ada!")

    parent_val = None
    if payload.parent_code:
        parent_clean = payload.parent_code.strip()
        if parent_clean:
            parent_acc = db.query(Account).filter(Account.code == parent_clean).first()
            if not parent_acc:
                raise HTTPException(status_code=400, detail=f"Akun induk dengan kode '{parent_clean}' tidak ditemukan!")
            parent_val = parent_clean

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
        name=name_clean,
        account_type=acc_type,
        normal_balance=norm_bal,
        report_group=group_clean,
        is_cash=payload.is_cash,
        is_active=bool(getattr(payload, "is_active", True)),
        is_system=False,
        parent_code=parent_val,
        created_at=get_now_wib_naive()
    )
    try:
        db.add(new_acc)
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail=f"Akun dengan kode '{code_clean}' sudah ada!")
    db.refresh(new_acc)
    return new_acc


@router.put("/coa/{account_id}", response_model=AccountOut)
def update_chart_of_account(
    account_id: int,
    payload: AccountUpdate,
    current_user: User = Depends(require_permission("accounting_coa")),
    db: Session = Depends(get_db)
):
    """Mengubah metadata akun CoA (nama, report_group, is_cash, is_active)."""
    acc = db.query(Account).filter(Account.id == account_id).first()
    if not acc:
        raise HTTPException(status_code=404, detail="Akun tidak ditemukan!")

    if payload.name is not None:
        name_clean = payload.name.strip()
        if not name_clean:
            raise HTTPException(status_code=400, detail="Nama akun tidak boleh kosong!")
        acc.name = name_clean

    if payload.report_group is not None:
        group_clean = payload.report_group.strip()
        if not group_clean:
            raise HTTPException(status_code=400, detail="Golongan laporan tidak boleh kosong!")
        acc.report_group = group_clean

    if payload.is_cash is not None:
        if acc.is_system and payload.is_cash != acc.is_cash:
            raise HTTPException(status_code=400, detail="Status akun kas/bank bawaan sistem tidak boleh diubah!")
        acc.is_cash = payload.is_cash

    if payload.is_active is not None:
        if acc.is_system and not payload.is_active:
            raise HTTPException(status_code=400, detail="Akun standar bawaan sistem tidak boleh dinonaktifkan!")
        acc.is_active = payload.is_active

    db.commit()
    db.refresh(acc)
    return acc


@router.delete("/coa/{account_id}")
def delete_chart_of_account(
    account_id: int,
    current_user: User = Depends(require_permission("accounting_coa")),
    db: Session = Depends(get_db)
):
    """Menghapus akun non-sistem (hanya jika belum memiliki transaksi di jurnal dan bukan induk)."""
    acc = db.query(Account).filter(Account.id == account_id).first()
    if not acc:
        raise HTTPException(status_code=404, detail="Akun tidak ditemukan!")
    if acc.is_system:
        raise HTTPException(status_code=400, detail="Akun bawaan sistem tidak boleh dihapus!")

    has_children = db.query(Account).filter(Account.parent_code == acc.code).first()
    if has_children:
        raise HTTPException(status_code=400, detail=f"Akun ini merupakan induk bagi akun '{has_children.code} - {has_children.name}', tidak dapat dihapus!")

    has_transactions = db.query(JournalLine).filter(JournalLine.account_id == acc.id).first()
    if has_transactions:
        raise HTTPException(status_code=400, detail="Akun ini sudah memiliki riwayat mutasi jurnal, tidak dapat dihapus!")

    db.delete(acc)
    db.commit()
    return {"message": f"Akun '{acc.code} - {acc.name}' berhasil dihapus."}


# =============================================================================
# 2. BUKU BESAR / JURNAL UMUM (JOURNAL ENTRIES)
# =============================================================================
@router.get("/journal", response_model=PaginatedJournalEntriesOut)
def list_journals(
    store_id: Optional[int] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    source_type: Optional[str] = None,
    q: Optional[str] = None,
    search: Optional[str] = None,
    page: int = Query(1, ge=1),
    limit: int = Query(50, ge=1, le=500),
    current_user: User = Depends(require_permission("accounting_journal")),
    db: Session = Depends(get_db)
):
    """Mengambil daftar Jurnal Umum dengan envelope pagination."""
    store_id = resolve_scoped_store_id(current_user, store_id)
    query = db.query(JournalEntry).options(
        selectinload(JournalEntry.lines).joinedload(JournalLine.account)
    )

    if store_id:
        query = query.filter(JournalEntry.store_id == store_id)
    if source_type:
        try:
            src_enum = JournalSourceTypeEnum[source_type.strip().upper()]
        except KeyError:
            raise HTTPException(status_code=400, detail=f"Tipe sumber jurnal '{source_type}' tidak valid!")
        query = query.filter(JournalEntry.source_type == src_enum)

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

    eff_q = q or search
    if eff_q:
        kw = f"%{eff_q.strip()}%"
        query = query.filter(
            or_(
                JournalEntry.entry_no.ilike(kw),
                JournalEntry.description.ilike(kw),
                JournalEntry.source_ref.ilike(kw)
            )
        )

    total_count = query.count()
    eff_limit = limit
    offset_val = (page - 1) * eff_limit

    records = query.order_by(
        desc(JournalEntry.entry_date), desc(JournalEntry.id)
    ).offset(offset_val).limit(eff_limit).all()

    serialized_items = [_serialize_journal(r) for r in records]
    total_pages = max(1, (total_count + eff_limit - 1) // eff_limit)

    return {
        "total_count": total_count,
        "page": page,
        "limit": eff_limit,
        "total_pages": total_pages,
        "items": serialized_items,
    }


@router.get("/journal/{identifier}", response_model=JournalEntryOut)
def get_journal_detail(
    identifier: str,
    current_user: User = Depends(require_permission("accounting_journal")),
    db: Session = Depends(get_db)
):
    """Mengambil rincian single Jurnal Umum berdasarkan entry_no atau id."""
    query = db.query(JournalEntry).options(
        selectinload(JournalEntry.lines).joinedload(JournalLine.account)
    )
    if identifier.isdigit():
        entry = query.filter(JournalEntry.id == int(identifier)).first()
    else:
        entry = query.filter(JournalEntry.entry_no == identifier.strip()).first()

    if not entry:
        raise HTTPException(status_code=404, detail=f"Jurnal dengan pengenal '{identifier}' tidak ditemukan!")
    enforce_store_access(current_user, entry.store_id)
    return _serialize_journal(entry)


@router.post("/journal", response_model=JournalEntryOut)
def create_manual_journal(
    payload: JournalEntryManualCreate,
    current_user: User = Depends(require_permission("accounting_journal")),
    db: Session = Depends(get_db)
):
    """Membuat Jurnal Penyesuaian Manual (MANUAL_ADJUSTMENT)."""
    enforce_store_access(current_user, payload.store_id)
    store = db.query(WarehouseStore).filter(WarehouseStore.id == payload.store_id).first()
    if not store:
        raise HTTPException(status_code=400, detail=f"Toko dengan ID '{payload.store_id}' tidak ditemukan!")

    if payload.source_ref and payload.source_ref.strip():
        ref_key = payload.source_ref.strip()
    else:
        ref_key = f"MANUAL-{payload.store_id}-{get_now_wib_naive().strftime('%Y%m%d%H%M%S%f')[:17]}"

    lines_raw = [
        {
            "account_code": l.account_code,
            "debit": l.debit,
            "credit": l.credit,
            "description": l.description or payload.description
        }
        for l in payload.lines
    ]

    try:
        entry = post_entry(
            db=db,
            store_id=payload.store_id,
            entry_date=payload.entry_date,
            source_type=JournalSourceTypeEnum.MANUAL_ADJUSTMENT,
            source_ref=ref_key,
            description=payload.description,
            lines=lines_raw,
            created_by=current_user.id,
            is_adjustment=True
        )
        record_audit_log(
            db,
            current_user,
            "MANUAL_JOURNAL_CREATE",
            "journal_entry",
            entry.id,
            f"Jurnal manual {entry.entry_no} ({payload.entry_date}): {payload.description}",
            store_id=payload.store_id,
        )
        db.commit()
        db.refresh(entry)
        return _serialize_journal(entry)
    except ValueError as ve:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(ve))


# =============================================================================
# 3. SALDO AWAL (OPENING BALANCE)
# =============================================================================
@router.get("/opening-balance")
def get_opening_balance(
    year: int = Query(..., description="Tahun buku (misal 2026)"),
    store_id: int = Query(..., description="ID Toko"),
    current_user: User = Depends(require_permission("accounting_opening_balance")),
    db: Session = Depends(get_db)
):
    """Mengambil record Jurnal Saldo Awal per toko per tahun buku (atau saldo awal inisialisasi pembukaan toko)."""
    enforce_store_access(current_user, store_id)
    ref_key = f"INIT-{store_id}-{year}"
    entry = db.query(JournalEntry).options(
        selectinload(JournalEntry.lines).joinedload(JournalLine.account)
    ).filter(
        JournalEntry.store_id == store_id,
        JournalEntry.source_type == JournalSourceTypeEnum.OPENING_BALANCE,
        JournalEntry.source_ref == ref_key
    ).first()

    # Fallback: jika belum ada di tahun ini, cek apakah toko ini sudah pernah memiliki OPENING_BALANCE tahun lain
    if not entry:
        entry = db.query(JournalEntry).options(
            selectinload(JournalEntry.lines).joinedload(JournalLine.account)
        ).filter(
            JournalEntry.store_id == store_id,
            JournalEntry.source_type == JournalSourceTypeEnum.OPENING_BALANCE,
            JournalEntry.status == JournalEntryStatusEnum.POSTED
        ).order_by(JournalEntry.entry_date.asc()).first()

    if not entry:
        return {
            "exists": False,
            "is_locked": False,
            "year": year,
            "store_id": store_id,
            "entry": None
        }

    return {
        "exists": True,
        "is_locked": True,
        "year": entry.period_year or year,
        "store_id": store_id,
        "entry": _serialize_journal(entry)
    }


@router.post("/opening-balance", response_model=JournalEntryOut)
def set_opening_balance(
    payload: OpeningBalanceCreate,
    current_user: User = Depends(require_permission("accounting_opening_balance")),
    db: Session = Depends(get_db)
):
    """
    Membuat atau menyetel Saldo Awal (OPENING_BALANCE) inisialisasi pembukaan toko.
    Hanya dapat dijalankan satu kali saat pembukaan toko baru demi integritas audit pembukuan.
    """
    enforce_store_access(current_user, payload.store_id)
    db.query(WarehouseStore.id).filter(WarehouseStore.id == payload.store_id).with_for_update().first()
    # Guard: Cek apakah toko sudah pernah memiliki Saldo Awal
    existing_ob = db.query(JournalEntry).filter(
        JournalEntry.store_id == payload.store_id,
        JournalEntry.source_type == JournalSourceTypeEnum.OPENING_BALANCE,
        JournalEntry.status == JournalEntryStatusEnum.POSTED
    ).first()
    if existing_ob:
        raise HTTPException(
            status_code=400,
            detail=f"Saldo Awal dan Modal Usaha toko ini sudah pernah ditetapkan (No. Jurnal: {existing_ob.entry_no}) dan terkunci permanen. Inisialisasi saldo awal hanya dapat dijalankan sekali saat pembukaan toko!"
        )

    lines_raw = [
        {
            "account_code": l.account_code,
            "debit": l.debit,
            "credit": l.credit,
            "description": l.description or f"Saldo Awal Tahun {payload.year}"
        }
        for l in payload.lines
    ]

    try:
        entry = post_opening_balance(
            db=db,
            store_id=payload.store_id,
            year=payload.year,
            lines=lines_raw,
            user_id=current_user.id
        )
        record_audit_log(
            db,
            current_user,
            "OPENING_BALANCE_SET",
            "journal_entry",
            entry.id,
            f"Saldo awal {entry.entry_no} (tahun {payload.year})",
            store_id=payload.store_id,
        )
        db.commit()
        db.refresh(entry)
        return _serialize_journal(entry)
    except ValueError as ve:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(ve))


def _scope_financial_report(current_user: User, store_id: Optional[int], consolidated: bool):
    """Batasi laporan keuangan & opsi konsolidasi untuk akun cabang non-Admin."""
    scoped = resolve_scoped_store_id(current_user, store_id)
    if consolidated and scoped is not None and getattr(current_user, "warehouse_store_id", None) is not None and (getattr(getattr(current_user, "role", None), "name", "") or "").lower() != "admin":
        raise HTTPException(status_code=403, detail="Akses ditolak: Laporan konsolidasi seluruh cabang hanya untuk Administrator/Pusat.")
    return scoped


# =============================================================================
# 4. LAPORAN KEUANGAN POKOK (REPORTS)
# =============================================================================
@router.get("/trial-balance", response_model=TrialBalanceOut)
def get_trial_balance_report(
    as_of: Optional[str] = Query(None, description="Tanggal Neraca Saldo (YYYY-MM-DD)"),
    store_id: Optional[int] = Query(None, description="ID Toko (opsional)"),
    current_user: User = Depends(require_permission(["accounting_journal", "report_financial"])),
    db: Session = Depends(get_db)
):
    """Menampilkan Neraca Saldo (Trial Balance) per tanggal tertentu."""
    store_id = resolve_scoped_store_id(current_user, store_id)
    as_of_dt = None
    if as_of:
        try:
            as_of_dt = datetime.strptime(as_of.strip(), "%Y-%m-%d").date()
        except ValueError:
            raise HTTPException(status_code=400, detail="Format as_of tidak valid (YYYY-MM-DD)!")

    return svc_get_trial_balance(db, as_of_date=as_of_dt, store_id=store_id)


@router.get("/reports/balance-sheet", response_model=BalanceSheetOut)
def get_balance_sheet_report(
    as_of: Optional[str] = Query(None, description="Tanggal Neraca (YYYY-MM-DD)"),
    store_id: Optional[int] = Query(None, description="ID Toko"),
    consolidated: bool = Query(False, description="Konsolidasi seluruh toko"),
    current_user: User = Depends(require_permission("report_financial")),
    db: Session = Depends(get_db)
):
    """Menampilkan Laporan Posisi Keuangan (Neraca / Balance Sheet)."""
    store_id = _scope_financial_report(current_user, store_id, consolidated)
    as_of_dt = None
    if as_of:
        try:
            as_of_dt = datetime.strptime(as_of.strip(), "%Y-%m-%d").date()
        except ValueError:
            raise HTTPException(status_code=400, detail="Format as_of tidak valid (YYYY-MM-DD)!")

    return svc_get_balance_sheet(db, as_of_date=as_of_dt, store_id=store_id, consolidated=consolidated)


@router.get("/reports/income-statement", response_model=IncomeStatementOut)
def get_income_statement_report(
    start_date: Optional[str] = Query(None, description="Tanggal Awal (YYYY-MM-DD)"),
    end_date: Optional[str] = Query(None, description="Tanggal Akhir (YYYY-MM-DD)"),
    store_id: Optional[int] = Query(None, description="ID Toko"),
    consolidated: bool = Query(False, description="Konsolidasi seluruh toko"),
    current_user: User = Depends(require_permission("report_financial")),
    db: Session = Depends(get_db)
):
    """Menampilkan Laporan Laba Rugi (Income Statement / P&L)."""
    store_id = _scope_financial_report(current_user, store_id, consolidated)
    s_dt = None
    e_dt = None
    if start_date:
        try:
            s_dt = datetime.strptime(start_date.strip(), "%Y-%m-%d").date()
        except ValueError:
            raise HTTPException(status_code=400, detail="Format start_date tidak valid (YYYY-MM-DD)!")
    if end_date:
        try:
            e_dt = datetime.strptime(end_date.strip(), "%Y-%m-%d").date()
        except ValueError:
            raise HTTPException(status_code=400, detail="Format end_date tidak valid (YYYY-MM-DD)!")

    return svc_get_income_statement(
        db, start_date=s_dt, end_date=e_dt, store_id=store_id, consolidated=consolidated
    )


@router.get("/reports/equity", response_model=EquityStatementOut)
def get_equity_statement_report(
    year: int = Query(..., description="Tahun Buku (misal 2026)"),
    store_id: Optional[int] = Query(None, description="ID Toko"),
    consolidated: bool = Query(False, description="Konsolidasi seluruh toko"),
    current_user: User = Depends(require_permission("report_financial")),
    db: Session = Depends(get_db)
):
    """Menampilkan Laporan Perubahan Ekuitas (Statement of Changes in Equity)."""
    store_id = _scope_financial_report(current_user, store_id, consolidated)
    return svc_get_equity_statement(db, year=year, store_id=store_id, consolidated=consolidated)


@router.get("/reports/cash-flow", response_model=CashFlowStatementOut)
def get_cash_flow_report(
    start_date: Optional[str] = Query(None, description="Tanggal Awal (YYYY-MM-DD)"),
    end_date: Optional[str] = Query(None, description="Tanggal Akhir (YYYY-MM-DD)"),
    store_id: Optional[int] = Query(None, description="ID Toko"),
    consolidated: bool = Query(False, description="Konsolidasi seluruh toko"),
    current_user: User = Depends(require_permission("report_financial")),
    db: Session = Depends(get_db)
):
    """Menampilkan Laporan Arus Kas Metode Langsung (Cash Flow Statement - Direct Method)."""
    store_id = _scope_financial_report(current_user, store_id, consolidated)
    s_dt = None
    e_dt = None
    if start_date:
        try:
            s_dt = datetime.strptime(start_date.strip(), "%Y-%m-%d").date()
        except ValueError:
            raise HTTPException(status_code=400, detail="Format start_date tidak valid (YYYY-MM-DD)!")
    if end_date:
        try:
            e_dt = datetime.strptime(end_date.strip(), "%Y-%m-%d").date()
        except ValueError:
            raise HTTPException(status_code=400, detail="Format end_date tidak valid (YYYY-MM-DD)!")

    return svc_get_cash_flow_statement(
        db, start_date=s_dt, end_date=e_dt, store_id=store_id, consolidated=consolidated
    )


@router.get("/reports/notes", response_model=NotesToFinancialStatementsOut)
def get_notes_report(
    year: int = Query(..., description="Tahun Buku (misal 2026)"),
    store_id: Optional[int] = Query(None, description="ID Toko"),
    consolidated: bool = Query(False, description="Konsolidasi seluruh toko"),
    current_user: User = Depends(require_permission("report_financial")),
    db: Session = Depends(get_db)
):
    """Menampilkan Catatan Atas Laporan Keuangan (CALK / Notes to Financial Statements)."""
    store_id = _scope_financial_report(current_user, store_id, consolidated)
    return svc_get_notes(db, year=year, store_id=store_id, consolidated=consolidated)


@router.post("/recalculate")
def recalculate_financial_reports(
    store_id: Optional[int] = Query(None, description="ID Toko (kosongkan untuk semua toko)"),
    start_date: Optional[str] = Query(None, description="Tanggal mulai rekalkulasi opsional (YYYY-MM-DD)"),
    current_user: User = Depends(require_permission("accounting_journal")),
    db: Session = Depends(get_db)
):
    """
    ⚡ ENGINE REKALKULASI & SINKRONISASI LAPORAN KEUANGAN (GL BACKFILL):
    Memulihkan seluruh jurnal transaksi, HPP, EOD, dan EOM pada bulan-bulan yang terlewat
    agar laporan keuangan (Neraca, Laba Rugi, Ekuitas, Arus Kas, Neraca Saldo, CALK)
    untuk bulan-bulan yang terlewat dapat dilihat kembali secara akurat.
    """
    store_id = resolve_scoped_store_id(current_user, store_id)
    s_dt = None
    if start_date:
        try:
            s_dt = datetime.strptime(start_date.strip(), "%Y-%m-%d").date()
        except ValueError:
            raise HTTPException(status_code=400, detail="Format start_date tidak valid (YYYY-MM-DD)!")

    try:
        res = recalculate_and_heal_financial_journals(
            db=db,
            store_id=store_id,
            start_from_date=s_dt,
            user_id=current_user.id
        )
        db.commit()
        return res
    except Exception as exc:
        db.rollback()
        logger.error(f"Gagal melakukan rekalkulasi jurnal laporan keuangan: {exc}", exc_info=True)
        raise HTTPException(status_code=500, detail="Gagal melakukan rekalkulasi laporan keuangan karena kesalahan server.")
