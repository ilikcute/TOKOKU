from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.orm import Session
from sqlalchemy import func
from typing import List, Optional
from datetime import datetime, date, time
from decimal import Decimal

from app.database import get_db
from app.models import ShiftLog, CashMovement, ShiftStatusEnum, CashMovementEnum, Transaction, User, DailyClosing, ClosingStatusEnum, WarehouseStore
from app.schemas import OpenShiftSchema, CloseShiftSchema, CashMovementSchema
from app.auth import get_current_user, require_role

router = APIRouter(prefix="/api/shifts", tags=["Cashier Shifts & X-Report"])

def _safe_float(val, default: float = 0.0) -> float:
    if val is None:
        return default
    try:
        return float(val)
    except Exception:
        return default

@router.get("/active")
def get_active_shift(
    register_no: Optional[str] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    query = db.query(ShiftLog).filter(
        ShiftLog.user_id == current_user.id,
        ShiftLog.status == ShiftStatusEnum.OPEN
    )
    if register_no:
        query = query.filter(ShiftLog.register_no == register_no)

    shift = query.first()
    if not shift:
        return {"has_active_shift": False, "shift": None}

    # Hitung total cash drops & paid outs berjalan
    cash_drops = db.query(func.sum(CashMovement.amount)).filter(
        CashMovement.shift_id == shift.id,
        CashMovement.movement_type == CashMovementEnum.CASH_DROP
    ).scalar() or Decimal("0.00")

    paid_outs = db.query(func.sum(CashMovement.amount)).filter(
        CashMovement.shift_id == shift.id,
        CashMovement.movement_type == CashMovementEnum.PAID_OUT
    ).scalar() or Decimal("0.00")

    float_adds = db.query(func.sum(CashMovement.amount)).filter(
        CashMovement.shift_id == shift.id,
        CashMovement.movement_type == CashMovementEnum.FLOAT_ADD
    ).scalar() or Decimal("0.00")

    current_expected_cash = (
        Decimal(str(shift.initial_cash_float or 0))
        + Decimal(str(shift.total_cash_sales or 0))
        + Decimal(str(float_adds))
        - Decimal(str(cash_drops))
        - Decimal(str(paid_outs))
    )

    c_sales = _safe_float(shift.total_cash_sales)
    q_sales = _safe_float(shift.total_qris_sales)
    d_sales = _safe_float(shift.total_debit_sales)
    cr_sales = _safe_float(shift.total_credit_sales)

    return {
        "has_active_shift": True,
        "shift": {
            "id": shift.id,
            "shift_number": shift.shift_number,
            "register_no": shift.register_no,
            "store_id": shift.store_id,
            "store_name": shift.store.name if shift.store else "-",
            "user_id": shift.user_id,
            "user_name": shift.user.full_name if shift.user else "-",
            "start_time": shift.start_time,
            "initial_cash_float": _safe_float(shift.initial_cash_float),
            "total_cash_sales": c_sales,
            "total_qris_sales": q_sales,
            "total_debit_sales": d_sales,
            "total_credit_sales": cr_sales,
            "total_sales": c_sales + q_sales + d_sales + cr_sales,
            "cash_drops": _safe_float(cash_drops),
            "paid_outs": _safe_float(paid_outs),
            "float_adds": _safe_float(float_adds),
            "expected_cash_drawer": _safe_float(current_expected_cash)
        }
    }


@router.post("/open")
def open_shift(
    payload: OpenShiftSchema,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    today_dt = date.today()

    # ⚡ CONC-003: LEVEL 0 GLOBAL LOCK (Store-Level Canonical Serialization Anchor)
    # Kunci baris toko target dengan with_for_update() secara kontinu hingga commit
    store = db.query(WarehouseStore).filter(
        WarehouseStore.id == payload.store_id
    ).with_for_update().first()

    if not store:
        db.rollback()
        raise HTTPException(status_code=404, detail="Data toko / cabang tidak ditemukan!")

    # ⚡ EOD-001: POST-EOD MUTATION LOCKOUT
    # Evaluasi status DailyClosing di bawah proteksi Store Lock
    locked_eod = db.query(DailyClosing).filter(
        DailyClosing.store_id == payload.store_id,
        DailyClosing.closing_date == today_dt,
        DailyClosing.status.in_([ClosingStatusEnum.LOCKED, ClosingStatusEnum.CLOSED])
    ).first()

    if locked_eod:
        db.rollback()
        raise HTTPException(
            status_code=400,
            detail=f"Tutup Hari (Close The Day) untuk tanggal hari ini ({today_dt}) di toko ini sudah selesai dan data dikunci (No: {locked_eod.closing_no}). Tidak dapat membuka shift kasir baru."
        )

    active_shift = db.query(ShiftLog).filter(
        ShiftLog.user_id == current_user.id,
        ShiftLog.status == ShiftStatusEnum.OPEN
    ).with_for_update().first()

    if active_shift:
        # ⚡ F4-OP2: Auto-close shift OPEN lintas hari saat kasir membuka shift baru.
        # Shift yang masih OPEN di hari yang sama tetap ditolak (wajib ditutup manual,
        # atau melalui proses EOD yang menutup otomatis sesi harian).
        if active_shift.start_time and active_shift.start_time.date() == today_dt:
            db.rollback()
            raise HTTPException(
                status_code=400,
                detail=f"Kasir masih memiliki shift aktif ({active_shift.shift_number} - {active_shift.register_no}) yang belum ditutup!"
            )

        cash_drops = db.query(func.sum(CashMovement.amount)).filter(
            CashMovement.shift_id == active_shift.id,
            CashMovement.movement_type == CashMovementEnum.CASH_DROP
        ).scalar() or Decimal("0.00")

        paid_outs = db.query(func.sum(CashMovement.amount)).filter(
            CashMovement.shift_id == active_shift.id,
            CashMovement.movement_type == CashMovementEnum.PAID_OUT
        ).scalar() or Decimal("0.00")

        float_adds = db.query(func.sum(CashMovement.amount)).filter(
            CashMovement.shift_id == active_shift.id,
            CashMovement.movement_type == CashMovementEnum.FLOAT_ADD
        ).scalar() or Decimal("0.00")

        stale_date = active_shift.start_time.date() if active_shift.start_time else today_dt
        stale_end = datetime.combine(stale_date, time(23, 59, 59))
        expected_cash = (
            Decimal(str(active_shift.initial_cash_float or 0))
            + Decimal(str(active_shift.total_cash_sales or 0))
            + Decimal(str(float_adds))
            - Decimal(str(cash_drops))
            - Decimal(str(paid_outs))
        )
        active_shift.end_time = stale_end
        active_shift.expected_cash_end = float(expected_cash)
        active_shift.actual_cash_counted = float(expected_cash)
        active_shift.discrepancy_amount = 0.00
        active_shift.discrepancy_note = (
            f"Shift lintas hari: ditutup otomatis pada {today_dt} karena kasir membuka "
            f"shift baru tanpa menutup shift {active_shift.shift_number} ({active_shift.register_no})."
        )
        active_shift.status = ShiftStatusEnum.CLOSED

    new_shift = ShiftLog(
        shift_number=payload.shift_number,
        register_no=payload.register_no,
        store_id=payload.store_id,
        user_id=current_user.id,
        start_time=datetime.now(),
        initial_cash_float=payload.initial_cash_float,
        status=ShiftStatusEnum.OPEN
    )
    db.add(new_shift)
    db.commit()
    db.refresh(new_shift)

    return {
        "message": "Shift kasir berhasil dibuka",
        "shift_id": new_shift.id,
        "shift_number": new_shift.shift_number,
        "register_no": new_shift.register_no,
        "initial_float": float(payload.initial_cash_float)
    }

@router.post("/cash-movement")
def record_cash_movement(
    payload: CashMovementSchema,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    if payload.amount <= 0:
        raise HTTPException(status_code=400, detail="Nominal kas harus lebih dari 0!")

    # ⚡ LEVEL 2 GLOBAL LOCK: Lock ShiftLog with with_for_update()
    shift = db.query(ShiftLog).filter(
        ShiftLog.id == payload.shift_id
    ).with_for_update().first()

    if not shift or shift.status != ShiftStatusEnum.OPEN:
        db.rollback()
        raise HTTPException(status_code=400, detail="Sesi shift aktif tidak ditemukan atau sudah ditutup!")

    movement = CashMovement(
        shift_id=payload.shift_id,
        movement_type=payload.movement_type,
        amount=payload.amount,
        notes=payload.notes,
        created_by=current_user.id
    )
    db.add(movement)
    db.commit()

    return {
        "message": f"Pencatatan kas ({payload.movement_type.value}) berhasil disimpan",
        "amount": payload.amount,
        "notes": payload.notes
    }

@router.post("/close")
def close_shift(
    payload: CloseShiftSchema,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    # ⚡ POS-002: LEVEL 2 GLOBAL LOCK (Pessimistic Row Lock & Linearizable State Transition)
    shift = db.query(ShiftLog).filter(
        ShiftLog.id == payload.shift_id
    ).with_for_update().first()

    if not shift or shift.status != ShiftStatusEnum.OPEN:
        db.rollback()
        raise HTTPException(status_code=400, detail="Sesi shift kasir ini tidak aktif atau sudah ditutup sebelumnya!")

    # Verifikasi Otorisasi: Pemilik shift atau Supervisor/Admin
    user_role = current_user.role.name if current_user.role else ""
    if shift.user_id != current_user.id and "Admin" not in user_role and "Supervisor" not in user_role:
        db.rollback()
        raise HTTPException(status_code=403, detail="Akses ditolak: Anda hanya dapat menutup shift milik Anda sendiri!")

    # Agregasi Cash Movements
    cash_drops = db.query(func.sum(CashMovement.amount)).filter(
        CashMovement.shift_id == shift.id,
        CashMovement.movement_type == CashMovementEnum.CASH_DROP
    ).scalar() or Decimal("0.00")

    paid_outs = db.query(func.sum(CashMovement.amount)).filter(
        CashMovement.shift_id == shift.id,
        CashMovement.movement_type == CashMovementEnum.PAID_OUT
    ).scalar() or Decimal("0.00")

    float_adds = db.query(func.sum(CashMovement.amount)).filter(
        CashMovement.shift_id == shift.id,
        CashMovement.movement_type == CashMovementEnum.FLOAT_ADD
    ).scalar() or Decimal("0.00")

    # ⚡ POS-002: DECIMAL-SAFE FINANCIAL ARITHMETIC (NO IEEE-754 ROUNDING DRIFT)
    init_float = Decimal(str(shift.initial_cash_float or 0))
    cash_sales = Decimal(str(shift.total_cash_sales or 0))
    f_adds = Decimal(str(float_adds))
    c_drops = Decimal(str(cash_drops))
    p_outs = Decimal(str(paid_outs))
    actual_counted = Decimal(str(payload.actual_cash_counted or 0))

    expected_cash = init_float + cash_sales + f_adds - c_drops - p_outs
    discrepancy = actual_counted - expected_cash

    shift.end_time = datetime.now()
    shift.expected_cash_end = float(expected_cash)
    shift.actual_cash_counted = float(actual_counted)
    shift.discrepancy_amount = float(discrepancy)
    shift.discrepancy_note = payload.discrepancy_note
    shift.status = ShiftStatusEnum.CLOSED

    db.commit()

    total_trx = db.query(func.count(Transaction.id)).filter(Transaction.shift_id == shift.id).scalar() or 0

    return {
        "message": "Shift kasir berhasil ditutup (X-Report Generated)",
        "x_report": {
            "shift_id": shift.id,
            "shift_number": shift.shift_number,
            "register_no": shift.register_no,
            "cashier_name": shift.user.full_name if shift.user else "-",
            "store_name": shift.store.name if shift.store else "-",
            "start_time": shift.start_time.strftime("%Y-%m-%d %H:%M:%S"),
            "end_time": shift.end_time.strftime("%Y-%m-%d %H:%M:%S") if shift.end_time else "-",
            "total_transactions": total_trx,
            "initial_float": float(init_float),
            "float_adds": float(f_adds),
            "total_cash_sales": _safe_float(cash_sales),
            "total_qris_sales": _safe_float(shift.total_qris_sales),
            "total_debit_sales": _safe_float(shift.total_debit_sales),
            "total_credit_sales": _safe_float(shift.total_credit_sales),
            "grand_total_sales": _safe_float(shift.total_cash_sales) + _safe_float(shift.total_qris_sales) + _safe_float(shift.total_debit_sales) + _safe_float(shift.total_credit_sales),
            "cash_drops": _safe_float(c_drops),
            "paid_outs": _safe_float(p_outs),
            "expected_cash_in_drawer": _safe_float(expected_cash),
            "actual_cash_counted": _safe_float(actual_counted),
            "discrepancy": _safe_float(discrepancy),
            "discrepancy_note": payload.discrepancy_note
        }
    }

@router.get("/{shift_id}/x-report")
def get_x_report(
    shift_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    shift = db.query(ShiftLog).filter(ShiftLog.id == shift_id).first()
    if not shift:
        raise HTTPException(status_code=404, detail="Data shift tidak ditemukan")

    user_role = current_user.role.name if current_user.role else ""
    if shift.user_id != current_user.id and "Admin" not in user_role and "Supervisor" not in user_role:
        raise HTTPException(status_code=403, detail="Akses ditolak: Anda hanya dapat melihat X-Report shift milik Anda sendiri!")

    cash_drops = db.query(func.sum(CashMovement.amount)).filter(
        CashMovement.shift_id == shift.id,
        CashMovement.movement_type == CashMovementEnum.CASH_DROP
    ).scalar() or 0.0

    paid_outs = db.query(func.sum(CashMovement.amount)).filter(
        CashMovement.shift_id == shift.id,
        CashMovement.movement_type == CashMovementEnum.PAID_OUT
    ).scalar() or 0.0

    float_adds = db.query(func.sum(CashMovement.amount)).filter(
        CashMovement.shift_id == shift.id,
        CashMovement.movement_type == CashMovementEnum.FLOAT_ADD
    ).scalar() or 0.0

    total_trx = db.query(func.count(Transaction.id)).filter(Transaction.shift_id == shift.id).scalar() or 0

    c_sales = _safe_float(shift.total_cash_sales)
    q_sales = _safe_float(shift.total_qris_sales)
    d_sales = _safe_float(shift.total_debit_sales)
    cr_sales = _safe_float(shift.total_credit_sales)

    return {
        "shift_id": shift.id,
        "shift_number": shift.shift_number,
        "register_no": shift.register_no,
        "cashier_name": shift.user.full_name if shift.user else "-",
        "store_name": shift.store.name if shift.store else "-",
        "start_time": shift.start_time.strftime("%Y-%m-%d %H:%M:%S") if shift.start_time else "-",
        "end_time": shift.end_time.strftime("%Y-%m-%d %H:%M:%S") if shift.end_time else "Masih Terbuka",
        "status": shift.status.value,
        "total_transactions": total_trx,
        "initial_float": _safe_float(shift.initial_cash_float),
        "float_adds": _safe_float(float_adds),
        "total_cash_sales": c_sales,
        "total_qris_sales": q_sales,
        "total_debit_sales": d_sales,
        "total_credit_sales": cr_sales,
        "grand_total_sales": c_sales + q_sales + d_sales + cr_sales,
        "cash_drops": _safe_float(cash_drops),
        "paid_outs": _safe_float(paid_outs),
        "expected_cash_in_drawer": _safe_float(shift.expected_cash_end),
        "actual_cash_counted": _safe_float(shift.actual_cash_counted),
        "discrepancy": _safe_float(shift.discrepancy_amount),
        "discrepancy_note": shift.discrepancy_note
    }

@router.get("")
def list_shifts(
    store_id: Optional[int] = None,
    limit: int = 200,
    current_user: User = Depends(require_role(["Admin", "Supervisor", "Cashier"])),
    db: Session = Depends(get_db)
):
    query = db.query(ShiftLog)
    if store_id:
        query = query.filter(ShiftLog.store_id == store_id)
    
    shifts = query.order_by(ShiftLog.id.desc()).limit(limit).all()
    results = []
    for s in shifts:
        c_sales = _safe_float(s.total_cash_sales)
        q_sales = _safe_float(s.total_qris_sales)
        d_sales = _safe_float(s.total_debit_sales)
        cr_sales = _safe_float(s.total_credit_sales)
        results.append({
            "id": s.id,
            "shift_number": s.shift_number,
            "register_no": s.register_no,
            "store_name": s.store.name if s.store else "-",
            "cashier_name": s.user.full_name if s.user else "-",
            "start_time": s.start_time.strftime("%Y-%m-%d %H:%M:%S") if s.start_time else "-",
            "end_time": s.end_time.strftime("%Y-%m-%d %H:%M:%S") if s.end_time else "-",
            "grand_total_sales": c_sales + q_sales + d_sales + cr_sales,
            "discrepancy": _safe_float(s.discrepancy_amount),
            "status": s.status.value
        })
    return results

