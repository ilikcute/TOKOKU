from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.orm import Session
from sqlalchemy import func
from typing import List, Optional
from datetime import datetime, date

from app.database import get_db
from app.models import DailyClosing, ShiftLog, Transaction, ShiftStatusEnum, ClosingStatusEnum, User, WarehouseStore
from app.schemas import CloseTheDaySchema
from app.auth import get_current_user, require_role

router = APIRouter(prefix="/api/eod", tags=["End of Day (EOD) & Z-Report"])

@router.post("/close-day")
def close_the_day(
    payload: CloseTheDaySchema,
    current_user: User = Depends(require_role(["Admin", "Supervisor"])),
    db: Session = Depends(get_db)
):
    try:
        target_date = datetime.strptime(payload.closing_date, "%Y-%m-%d").date()
    except ValueError:
        raise HTTPException(status_code=400, detail="Format tanggal tidak valid! Gunakan format YYYY-MM-DD")

    # ⚡ CONC-003: LEVEL 0 GLOBAL LOCK (Store-Level Canonical Serialization Anchor)
    # Kunci baris toko target dengan with_for_update() secara kontinu hingga commit
    store = db.query(WarehouseStore).filter(
        WarehouseStore.id == payload.store_id
    ).with_for_update().first()

    if not store:
        db.rollback()
        raise HTTPException(status_code=404, detail="Data toko / cabang tidak ditemukan!")

    # Cek apakah tanggal ini sudah pernah di-close di bawah proteksi Store Lock
    existing_closing = db.query(DailyClosing).filter(
        DailyClosing.store_id == payload.store_id,
        DailyClosing.closing_date == target_date
    ).first()

    if existing_closing:
        db.rollback()
        raise HTTPException(
            status_code=400,
            detail=f"Tutup Hari (Close The Day) untuk tanggal {payload.closing_date} di toko ini sudah pernah dilakukan (No: {existing_closing.closing_no})!"
        )

    # ⚡ LEVEL 2 GLOBAL LOCK: Kunci seluruh baris ShiftLog toko pada tanggal target dengan with_for_update()
    all_shifts = db.query(ShiftLog).filter(
        ShiftLog.store_id == payload.store_id,
        func.date(ShiftLog.start_time) == target_date
    ).with_for_update().all()

    open_shifts = [s for s in all_shifts if s.status == ShiftStatusEnum.OPEN]
    if open_shifts:
        db.rollback()
        raise HTTPException(
            status_code=400,
            detail=f"Masih terdapat {len(open_shifts)} shift kasir yang berstatus OPEN. Harap selesaikan dan tutup semua shift kasir terlebih dahulu!"
        )

    closed_shifts = [s for s in all_shifts if s.status == ShiftStatusEnum.CLOSED]
    if not closed_shifts:
        db.rollback()
        raise HTTPException(
            status_code=400,
            detail=f"Tidak ditemukan sesi shift yang telah ditutup pada tanggal {payload.closing_date} untuk dikonsolidasi."
        )

    from decimal import Decimal
    total_shifts_count = len(closed_shifts)
    shift_ids = [s.id for s in closed_shifts]

    # ⚡ EOD-001: DECIMAL-SAFE FINANCIAL AGGREGATION
    grand_sales = sum(
        Decimal(str(s.total_cash_sales or 0)) + Decimal(str(s.total_qris_sales or 0)) + Decimal(str(s.total_debit_sales or 0)) + Decimal(str(s.total_credit_sales or 0))
        for s in closed_shifts
    )
    total_cash = sum(Decimal(str(s.total_cash_sales or 0)) for s in closed_shifts)
    total_qris = sum(Decimal(str(s.total_qris_sales or 0)) for s in closed_shifts)
    total_debit = sum(Decimal(str(s.total_debit_sales or 0)) for s in closed_shifts)
    total_credit = sum(Decimal(str(s.total_credit_sales or 0)) for s in closed_shifts)
    total_cash_float = sum(Decimal(str(s.initial_cash_float or 0)) for s in closed_shifts)
    total_discrepancy = sum(Decimal(str(s.discrepancy_amount or 0)) for s in closed_shifts)

    total_trxs = db.query(func.count(Transaction.id)).filter(Transaction.shift_id.in_(shift_ids)).scalar() or 0

    closing_no = f"Z-EOD-{payload.store_id}-{target_date.strftime('%Y%m%d')}"

    from sqlalchemy.exc import IntegrityError
    try:
        new_closing = DailyClosing(
            closing_no=closing_no,
            store_id=payload.store_id,
            closing_date=target_date,
            total_shifts=total_shifts_count,
            total_transactions=total_trxs,
            grand_total_sales=float(grand_sales),
            total_cash=float(total_cash),
            total_qris=float(total_qris),
            total_debit=float(total_debit),
            total_credit=float(total_credit),
            total_cash_float=float(total_cash_float),
            total_discrepancy=float(total_discrepancy),
            closed_by=current_user.id,
            status=ClosingStatusEnum.LOCKED,
            notes=payload.notes
        )
        db.add(new_closing)
        db.flush()

        # Link transaksi ke daily_closing_id (Data Locking)
        db.query(Transaction).filter(Transaction.shift_id.in_(shift_ids)).update(
            {"daily_closing_id": new_closing.id}, synchronize_session=False
        )

        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail=f"Tutup Hari (Close The Day) untuk tanggal {payload.closing_date} di toko ini sudah pernah diproses oleh pengguna lain!"
        )

    return {
        "message": "Tutup Hari (Close The Day) Berhasil Diselesaikan & Data Dikunci",
        "z_report": {
            "closing_no": closing_no,
            "closing_date": payload.closing_date,
            "store_name": new_closing.store.name if new_closing.store else "-",
            "closed_by": current_user.full_name,
            "total_shifts_processed": total_shifts_count,
            "total_transactions": total_trxs,
            "grand_total_sales": float(grand_sales),
            "total_cash": float(total_cash),
            "total_qris": float(total_qris),
            "total_debit": float(total_debit),
            "total_credit": float(total_credit),
            "total_cash_float": float(total_cash_float),
            "total_discrepancy": float(total_discrepancy),
            "status": new_closing.status.value
        }
    }

@router.get("/history")
def list_daily_closings(
    store_id: Optional[int] = None,
    limit: int = 30,
    current_user: User = Depends(require_role(["Admin", "Supervisor"])),
    db: Session = Depends(get_db)
):
    query = db.query(DailyClosing)
    if store_id:
        query = query.filter(DailyClosing.store_id == store_id)

    closings = query.order_by(DailyClosing.closing_date.desc()).limit(limit).all()
    results = []
    for c in closings:
        results.append({
            "id": c.id,
            "closing_no": c.closing_no,
            "store_name": c.store.name if c.store else "-",
            "closing_date": c.closing_date.strftime("%Y-%m-%d"),
            "total_shifts": c.total_shifts,
            "total_transactions": c.total_transactions,
            "grand_total_sales": float(c.grand_total_sales),
            "total_discrepancy": float(c.total_discrepancy),
            "closed_by": c.user.full_name if c.user else "-",
            "status": c.status.value,
            "created_at": c.created_at.strftime("%Y-%m-%d %H:%M:%S")
        })
    return results

@router.get("/{closing_no}")
def get_z_report(
    closing_no: str,
    current_user: User = Depends(require_role(["Admin", "Supervisor"])),
    db: Session = Depends(get_db)
):
    c = db.query(DailyClosing).filter(DailyClosing.closing_no == closing_no).first()
    if not c:
        raise HTTPException(status_code=404, detail="Data laporan Z-Report tidak ditemukan")

    return {
        "closing_no": c.closing_no,
        "closing_date": c.closing_date.strftime("%Y-%m-%d"),
        "store_name": c.store.name if c.store else "-",
        "closed_by": c.user.full_name if c.user else "-",
        "total_shifts_processed": c.total_shifts,
        "total_transactions": c.total_transactions,
        "grand_total_sales": float(c.grand_total_sales),
        "total_cash": float(c.total_cash),
        "total_qris": float(c.total_qris),
        "total_debit": float(c.total_debit),
        "total_credit": float(c.total_credit),
        "total_cash_float": float(c.total_cash_float),
        "total_discrepancy": float(c.total_discrepancy),
        "status": c.status.value,
        "notes": c.notes,
        "created_at": c.created_at.strftime("%Y-%m-%d %H:%M:%S")
    }
