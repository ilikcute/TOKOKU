from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session, joinedload, contains_eager
from sqlalchemy import func, case, and_, or_
from typing import Optional
from datetime import datetime, time, timedelta
import time as time_mod
from decimal import Decimal
from sqlalchemy.exc import IntegrityError
from app.utils.money import to_decimal, quantize_money, ZERO_MONEY
from app.utils.timezone import get_today_wib, get_now_wib_naive

from app.database import get_db
from app.models import (
    ShiftLog, CashMovement, ShiftStatusEnum, CashMovementEnum, Transaction, User,
    DailyClosing, ClosingStatusEnum, WarehouseStore, SalesReturn,
    TransactionDetail, SalesReturnDetail, Product, TransactionPayment, PaymentMethodEnum
)
from app.schemas import (
    OpenShiftSchema,
    CloseShiftSchema,
    ReconcileShiftSchema,
    CashMovementSchema,
    ReopenShiftSchema,
    AdjustShiftCashCountSchema,
)
from app.auth import (
    get_current_user,
    require_permission,
    get_user_permissions,
    enforce_store_access,
    resolve_scoped_store_id,
    has_permission,
    can_view_cost,
)
from app.logger import get_logger

logger = get_logger("tokoku.server.shift")
router = APIRouter(prefix="/api/shifts", tags=["Cashier Shifts & X-Report"])

def _is_admin_or_supervisor(user: Optional[User]) -> bool:
    """Exact role/permission check for Admin/Supervisor shift privileges (no substring match)."""
    if not user or not getattr(user, "role", None):
        return False
    role_l = (user.role.name or "").strip().lower()
    if role_l in ("admin", "administrator", "supervisor", "supervisor toko", "superadmin", "owner", "manager") or bool(getattr(user.role, "is_manager", False)):
        return True
    perms = set(get_user_permissions(user))
    return "*" in perms or "settings_rbac" in perms


def _authorize_shift_supervisor(
    db: Session,
    current_user: User,
    store_id: int,
    supervisor_username: Optional[str],
    supervisor_password: str,
) -> User:
    from app.routers.auth_router import authenticate_supervisor_user
    target_username = (supervisor_username or "").strip() or current_user.username
    try:
        return authenticate_supervisor_user(
            db,
            target_username,
            supervisor_password,
            target_store_id=store_id,
            allow_manager_role=True,
        )
    except HTTPException:
        db.rollback()
        raise


def _safe_float(val, default: float = 0.0) -> float:
    if val is None:
        return default
    try:
        return float(val)
    except Exception:
        return default

def _get_shift_cash_aggregates(db: Session, shift_id: int):
    """
    Menghitung agregasi pergerakan kas untuk shift tertentu secara terperinci:
    - float_adds: Tambah Modal Kasir
    - cash_drops: Setoran ke Brankas
    - expenses: Pengeluaran Kas / Beban Operasional (EXPENSE / PAID_OUT)
    - other_incomes: Penerimaan Kas Lain-lain / Non-POS (OTHER_INCOME)
    """
    # ⚡ PERF-004: Konsolidasi 4 query SUM -> 1 query conditional aggregation.
    # Keempat SUM(CashMovement.amount) memindai baris yang sama (per shift_id),
    # jadi dipecah berdasarkan movement_type dengan CASE WHEN dalam satu read pas.
    from app.services.journal_service import AP_AR_CASH_CATEGORIES
    row = db.query(
        func.coalesce(func.sum(case(
            (CashMovement.movement_type == CashMovementEnum.CASH_DROP, CashMovement.amount), else_=0
        )), 0).label("cash_drops"),
        func.coalesce(func.sum(case(
            (CashMovement.movement_type.in_([CashMovementEnum.PAID_OUT, CashMovementEnum.EXPENSE]),
             CashMovement.amount), else_=0
        )), 0).label("expenses"),
        func.coalesce(func.sum(case(
            (CashMovement.movement_type == CashMovementEnum.FLOAT_ADD, CashMovement.amount), else_=0
        )), 0).label("float_adds"),
        func.coalesce(func.sum(case(
            (CashMovement.movement_type == CashMovementEnum.OTHER_INCOME, CashMovement.amount), else_=0
        )), 0).label("other_incomes"),
        func.coalesce(func.sum(case(
            (and_(
                CashMovement.movement_type.in_([CashMovementEnum.PAID_OUT, CashMovementEnum.EXPENSE]),
                or_(CashMovement.category.is_(None), CashMovement.category.notin_(AP_AR_CASH_CATEGORIES)),
            ), CashMovement.amount), else_=0
        )), 0).label("operating_expenses"),
        func.coalesce(func.sum(case(
            (and_(
                CashMovement.movement_type == CashMovementEnum.OTHER_INCOME,
                or_(CashMovement.category.is_(None), CashMovement.category.notin_(AP_AR_CASH_CATEGORIES)),
            ), CashMovement.amount), else_=0
        )), 0).label("operating_incomes"),
    ).filter(CashMovement.shift_id == shift_id).first()

    return {
        "cash_drops": Decimal(str(row.cash_drops if row else 0)),
        "expenses": Decimal(str(row.expenses if row else 0)),
        "float_adds": Decimal(str(row.float_adds if row else 0)),
        "other_incomes": Decimal(str(row.other_incomes if row else 0)),
        "operating_expenses": Decimal(str(row.operating_expenses if row else 0)),
        "operating_incomes": Decimal(str(row.operating_incomes if row else 0)),
    }

def recalculate_shift_sales(db: Session, shift: ShiftLog, persist: bool = True) -> dict:
    """
    Menghitung ulang total penjualan per metode pembayaran (CASH, QRIS, DEBIT, CREDIT, POINT)
    langsung dari tabel transaksi & split pembayaran untuk memastikan konsistensi 100%.
    """
    if not shift:
        return {"cash": ZERO_MONEY, "qris": ZERO_MONEY, "debit": ZERO_MONEY, "credit": ZERO_MONEY, "point": ZERO_MONEY}

    has_any_trx = db.query(Transaction.id).filter(Transaction.shift_id == shift.id).first() is not None
    legacy_window = [
        SalesReturn.shift_id.is_(None),
        SalesReturn.store_id == shift.store_id,
        SalesReturn.user_id == shift.user_id,
    ]
    if shift.start_time:
        legacy_window.append(SalesReturn.created_at >= shift.start_time)
    if shift.end_time:
        legacy_window.append(SalesReturn.created_at <= shift.end_time)
    ret_filter = [
        SalesReturn.status != "CANCELLED",
        or_(SalesReturn.shift_id == shift.id, and_(*legacy_window)),
    ]
    has_any_return = db.query(SalesReturn.id).filter(*ret_filter).first() is not None

    if not has_any_trx and not has_any_return:
        return {
            "cash": to_decimal(shift.total_cash_sales or 0),
            "qris": to_decimal(shift.total_qris_sales or 0),
            "debit": to_decimal(shift.total_debit_sales or 0),
            "credit": to_decimal(shift.total_credit_sales or 0),
            "point": to_decimal(getattr(shift, "total_point_sales", 0) or 0)
        }

    # 1. Non-SPLIT payments
    non_split = db.query(
        Transaction.payment_method,
        func.coalesce(func.sum(Transaction.grand_total), 0)
    ).filter(
        Transaction.shift_id == shift.id,
        Transaction.status != "VOID",
        Transaction.payment_method != PaymentMethodEnum.SPLIT
    ).group_by(Transaction.payment_method).all()

    c_cash = Decimal("0")
    c_qris = Decimal("0")
    c_debit = Decimal("0")
    c_credit = Decimal("0")
    c_point = Decimal("0")

    for pm, amt in non_split:
        pm_str = getattr(pm, "value", str(pm or "")).upper()
        amt_dec = to_decimal(amt or 0)
        if pm_str == "CASH":
            c_cash += amt_dec
        elif pm_str == "QRIS":
            c_qris += amt_dec
        elif pm_str == "DEBIT":
            c_debit += amt_dec
        elif pm_str == "CREDIT":
            c_credit += amt_dec
        elif pm_str == "POINT":
            c_point += amt_dec

    # 2. SPLIT payments (ambil rincian per metode dari TransactionPayment)
    split_rows = db.query(
        TransactionPayment.payment_method,
        func.coalesce(func.sum(TransactionPayment.amount), 0)
    ).join(Transaction, Transaction.id == TransactionPayment.transaction_id)\
     .filter(
        Transaction.shift_id == shift.id,
        Transaction.status != "VOID",
        Transaction.payment_method == PaymentMethodEnum.SPLIT
    ).group_by(TransactionPayment.payment_method).all()

    for pm, amt in split_rows:
        pm_str = getattr(pm, "value", str(pm or "")).upper()
        amt_dec = to_decimal(amt or 0)
        if pm_str == "CASH":
            c_cash += amt_dec
        elif pm_str == "QRIS":
            c_qris += amt_dec
        elif pm_str == "DEBIT":
            c_debit += amt_dec
        elif pm_str == "CREDIT":
            c_credit += amt_dec
        elif pm_str == "POINT":
            c_point += amt_dec

    # 3. Retur Penjualan per Metode Refund (pisahkan porsi point_refund_amount, ar_refund_amount, & sisa dana)
    ret_q = db.query(
        func.coalesce(SalesReturn.refund_method, "CASH"),
        func.coalesce(func.sum(SalesReturn.total_amount), 0),
        func.coalesce(func.sum(func.coalesce(SalesReturn.point_refund_amount, 0)), 0),
        func.coalesce(func.sum(func.coalesce(SalesReturn.ar_refund_amount, 0)), 0),
    ).filter(*ret_filter)
    ret_rows = ret_q.group_by(SalesReturn.refund_method).all()
    ret_by_method = {}
    for row in ret_rows:
        m_key = str(row[0] or "CASH").upper()
        tot_ret = to_decimal(row[1])
        pt_ret = to_decimal(row[2])
        ar_ret = to_decimal(row[3])
        if m_key == "POINT" and pt_ret == Decimal("0.00"):
            pt_ret = tot_ret
        c_point -= pt_ret
        c_credit -= ar_ret
        cash_rem = max(Decimal("0.00"), tot_ret - pt_ret - ar_ret)
        ret_by_method[m_key] = ret_by_method.get(m_key, Decimal("0.00")) + cash_rem

    c_cash = c_cash - ret_by_method.get("CASH", Decimal("0.00"))
    c_qris = c_qris - ret_by_method.get("QRIS", Decimal("0.00"))
    c_debit = c_debit - ret_by_method.get("DEBIT", Decimal("0.00"))
    c_credit = c_credit - ret_by_method.get("CREDIT", Decimal("0.00"))

    c_cash_q = quantize_money(c_cash)
    c_qris_q = quantize_money(c_qris)
    c_debit_q = quantize_money(c_debit)
    c_credit_q = quantize_money(c_credit)
    c_point_q = quantize_money(c_point)
    if persist:
        # Simpan kembali ke kolom denormalisasi model ShiftLog
        shift.total_cash_sales = c_cash_q
        shift.total_qris_sales = c_qris_q
        shift.total_debit_sales = c_debit_q
        shift.total_credit_sales = c_credit_q
        shift.total_point_sales = c_point_q

    return {
        "cash": c_cash_q,
        "qris": c_qris_q,
        "debit": c_debit_q,
        "credit": c_credit_q,
        "point": c_point_q
    }

@router.get("/active")
def get_active_shift(
    register_no: Optional[str] = None,
    store_id: Optional[int] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    store_id = resolve_scoped_store_id(current_user, store_id)
    base_query = db.query(ShiftLog).filter(
        ShiftLog.user_id == current_user.id,
        ShiftLog.status == ShiftStatusEnum.OPEN
    )
    shift = None
    if register_no:
        q_exact = base_query.filter(ShiftLog.register_no == register_no)
        if store_id:
            q_exact = q_exact.filter(ShiftLog.store_id == store_id)
        shift = q_exact.order_by(ShiftLog.id.desc()).first()
    else:
        # Fallback HANYA jika register_no tidak dispesifikasikan oleh pemanggil (None/kosong):
        # 1. Cari shift OPEN di toko aktif (store_id)
        if store_id:
            shift = base_query.filter(ShiftLog.store_id == store_id).order_by(ShiftLog.id.desc()).first()
        # 2. Ambil shift OPEN terakhir kasir di toko manapun agar kasir tidak deadlock
        if not shift:
            shift = base_query.order_by(ShiftLog.id.desc()).first()

    if not shift:
        return {"has_active_shift": False, "shift": None}

    # ⚡ Rekalkulasi penjualan riil secara read-only tanpa mutasi DB pada request GET
    live_sales = recalculate_shift_sales(db, shift, persist=False)

    # Hitung total cash drops, paid outs, other incomes, float adds berjalan
    aggs = _get_shift_cash_aggregates(db, shift.id)
    cash_drops = aggs["cash_drops"]
    expenses = aggs["expenses"]
    float_adds = aggs["float_adds"]
    other_incomes = aggs["other_incomes"]

    current_expected_cash = (
        Decimal(str(shift.initial_cash_float or 0))
        + live_sales["cash"]
        + float_adds
        + other_incomes
        - cash_drops
        - expenses
    )

    c_sales = _safe_float(live_sales["cash"])
    q_sales = _safe_float(live_sales["qris"])
    d_sales = _safe_float(live_sales["debit"])
    cr_sales = _safe_float(live_sales["credit"])
    pt_sales = _safe_float(live_sales["point"])

    today_dt = get_today_wib()
    shift_start_dt = shift.start_time.date() if shift.start_time else today_dt
    is_cross_day = bool(shift_start_dt != today_dt)
    days_open = max(0, (today_dt - shift_start_dt).days)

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
            "start_date": shift_start_dt.strftime("%Y-%m-%d"),
            "is_cross_day": is_cross_day,
            "days_open": days_open,
            "initial_cash_float": _safe_float(shift.initial_cash_float),
            "total_cash_sales": c_sales,
            "total_qris_sales": q_sales,
            "total_debit_sales": d_sales,
            "total_credit_sales": cr_sales,
            "total_point_sales": pt_sales,
            "total_sales": c_sales + q_sales + d_sales + cr_sales + pt_sales,
            "cash_drops": _safe_float(cash_drops),
            "paid_outs": _safe_float(expenses),
            "expenses": _safe_float(expenses),
            "other_incomes": _safe_float(other_incomes),
            "float_adds": _safe_float(float_adds),
            "expected_cash_drawer": _safe_float(current_expected_cash)
        }
    }

@router.post("/open")
def open_shift(
    payload: OpenShiftSchema,
    current_user: User = Depends(require_permission(["shift_open", "shift_close"])),
    db: Session = Depends(get_db)
):
    enforce_store_access(current_user, payload.store_id)
    today_dt = get_today_wib()

    # ⚡ CONC-003: LEVEL 0 GLOBAL LOCK (Store-Level Canonical Serialization Anchor)
    # Kunci baris toko target dengan with_for_update() secara kontinu hingga commit
    store = db.query(WarehouseStore).filter(
        WarehouseStore.id == payload.store_id
    ).with_for_update().first()

    if not store:
        db.rollback()
        raise HTTPException(status_code=404, detail="Data toko / cabang tidak ditemukan!")

    # 🛡️ Temuan Kritis 2: Cabang nonaktif menolak pembukaan shift baru
    if not store.is_active:
        db.rollback()
        raise HTTPException(
            status_code=400,
            detail=f"Cabang '{store.name}' berstatus nonaktif (tutup). Tidak dapat membuka sesi shift kasir baru!"
        )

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

    from app.services.journal_service import is_period_locked
    if is_period_locked(db, payload.store_id, today_dt.year, today_dt.month):
        db.rollback()
        raise HTTPException(
            status_code=400,
            detail=f"Periode {today_dt.year}-{today_dt.month:02d} sudah ditutup buku (EOM LOCKED). Tidak dapat membuka shift kasir baru."
        )

    # 🛡️ Validasi Collision: Cegah dua kasir berbeda membuka shift di register fisik yang sama secara bersamaan
    station_occupied = db.query(ShiftLog).filter(
        ShiftLog.store_id == payload.store_id,
        ShiftLog.register_no == payload.register_no,
        ShiftLog.status == ShiftStatusEnum.OPEN,
        ShiftLog.user_id != current_user.id
    ).with_for_update().first()

    if station_occupied:
        other_user = station_occupied.user.full_name or station_occupied.user.username if station_occupied.user else "kasir lain"
        db.rollback()
        raise HTTPException(
            status_code=400,
            detail=f"Station register '{payload.register_no}' sedang aktif digunakan oleh {other_user} (#{station_occupied.shift_number}). Tutup sesi kasir tersebut terlebih dahulu!"
        )

    # Satu pengguna boleh bekerja di beberapa register, tetapi tidak membuka shift ganda pada register yang sama.
    active_shift = db.query(ShiftLog).filter(
        ShiftLog.user_id == current_user.id,
        ShiftLog.store_id == payload.store_id,
        ShiftLog.register_no == payload.register_no,
        ShiftLog.status == ShiftStatusEnum.OPEN
    ).with_for_update().first()

    if active_shift:
        # ⚡ F4-OP2: Auto-close shift OPEN lintas hari saat kasir membuka shift baru.
        if active_shift.start_time and active_shift.start_time.date() == today_dt:
            db.rollback()
            raise HTTPException(
                status_code=400,
                detail=f"Kasir masih memiliki shift aktif ({active_shift.shift_number} - {active_shift.register_no}) yang belum ditutup!"
            )

        live_stale_sales = recalculate_shift_sales(db, active_shift, persist=True)
        aggs = _get_shift_cash_aggregates(db, active_shift.id)
        cash_drops = aggs["cash_drops"]
        expenses = aggs["expenses"]
        float_adds = aggs["float_adds"]
        other_incomes = aggs["other_incomes"]

        stale_date = active_shift.start_time.date() if active_shift.start_time else today_dt
        stale_end = datetime.combine(stale_date, time(23, 59, 59))
        expected_cash = (
            Decimal(str(active_shift.initial_cash_float or 0))
            + Decimal(str(live_stale_sales.get("cash", active_shift.total_cash_sales) or 0))
            + float_adds
            + other_incomes
            - cash_drops
            - expenses
        )
        active_shift.end_time = stale_end
        active_shift.expected_cash_end = quantize_money(expected_cash)
        active_shift.actual_cash_counted = None
        active_shift.discrepancy_amount = None
        active_shift.is_auto_closed = True
        active_shift.is_reconciled = False
        active_shift.reconciled_by = None
        active_shift.reconciled_at = None
        active_shift.discrepancy_note = (
            f"Shift lintas hari: ditutup otomatis pada {today_dt} karena kasir membuka "
            f"shift baru tanpa menutup shift {active_shift.shift_number} ({active_shift.register_no}). "
            f"Status: PENDING REKONSILIASI KAS OLEH SUPERVISOR."
        )
        active_shift.status = ShiftStatusEnum.CLOSED

    is_sqlite = (db.bind.dialect.name == "sqlite") if db.bind else False
    new_shift = ShiftLog(
        shift_number=payload.shift_number,
        register_no=payload.register_no,
        store_id=payload.store_id,
        user_id=current_user.id,
        start_time=get_now_wib_naive(),
        initial_cash_float=payload.initial_cash_float,
        status=ShiftStatusEnum.OPEN,
        is_synced=not is_sqlite
    )
    db.add(new_shift)
    db.commit()
    db.refresh(new_shift)

    shift_data = {
        "id": new_shift.id,
        "shift_id": new_shift.id,
        "shift_number": new_shift.shift_number,
        "register_no": new_shift.register_no,
        "store_id": new_shift.store_id,
        "store_name": store.name if store else "-",
        "user_id": current_user.id,
        "user_name": current_user.full_name or current_user.username,
        "start_time": new_shift.start_time,
        "start_date": today_dt.strftime("%Y-%m-%d"),
        "is_cross_day": False,
        "days_open": 0,
        "initial_cash_float": float(payload.initial_cash_float),
        "total_cash_sales": 0.0,
        "total_qris_sales": 0.0,
        "total_debit_sales": 0.0,
        "total_credit_sales": 0.0,
        "total_point_sales": 0.0,
        "total_sales": 0.0,
        "cash_drops": 0.0,
        "paid_outs": 0.0,
        "expenses": 0.0,
        "other_incomes": 0.0,
        "float_adds": 0.0,
        "expected_cash_drawer": float(payload.initial_cash_float)
    }

    return {
        "message": "Shift kasir berhasil dibuka",
        "id": new_shift.id,
        "shift_id": new_shift.id,
        "shift_number": new_shift.shift_number,
        "register_no": new_shift.register_no,
        "initial_float": float(payload.initial_cash_float),
        "shift": shift_data
    }

@router.get("/cash-movements/categories")
def get_cash_movement_categories(current_user: User = Depends(get_current_user)):
    """Mengembalikan daftar kategori standar untuk pengeluaran beban kas dan penerimaan kas lain-lain."""
    return {
        "expense_categories": [
            "💡 Pembayaran Listrik PLN / Token Listrik",
            "🌐 Pembayaran Internet & WiFi Toko",
            "💧 Pembayaran Air PDAM",
            "🧹 Iuran Kebersihan, Keamanan & Sampah",
            "🛍️ Pembelian Plastik Kresek, Lakban & Kertas Thermal",
            "📦 Perlengkapan & ATK Toko",
            "☕ Konsumsi Lembur & Operasional Kasir",
            "🔧 Perbaikan / Pemeliharaan Sarana Toko",
            "📌 Biaya Operasional Kasir Lain-lain"
        ],
        "income_categories": [
            "🏪 Pemasukan Sewa Teras / Lapak Depan Toko",
            "📦 Pemasukan Penjualan Kardus, Jerigen & Botol Bekas",
            "🛵 Pendapatan Parkir Toko / Jasa Titip",
            "🎁 Komisi / Fee Jasa Ekspedisi / PPOB",
            "📌 Pemasukan Kas Lain-lain"
        ]
    }

@router.post("/cash-movement")
def record_cash_movement(
    payload: CashMovementSchema,
    current_user: User = Depends(require_permission(["shift_cash_move", "shift_open", "shift_close"])),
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

    enforce_store_access(current_user, shift.store_id)
    is_admin_or_sup = _is_admin_or_supervisor(current_user)
    if shift.user_id != current_user.id and not is_admin_or_sup:
        db.rollback()
        raise HTTPException(
            status_code=403,
            detail="Akses ditolak: Anda hanya dapat mencatat mutasi kas pada shift milik Anda sendiri!"
        )

    # Validasi saldo kas laci untuk kas keluar / setoran brankas
    if payload.movement_type in (CashMovementEnum.EXPENSE, CashMovementEnum.PAID_OUT, CashMovementEnum.CASH_DROP):
        live_sales = recalculate_shift_sales(db, shift, persist=False)
        aggs = _get_shift_cash_aggregates(db, shift.id)
        current_drawer = (
            Decimal(str(shift.initial_cash_float or 0))
            + Decimal(str(live_sales.get("cash", shift.total_cash_sales) or 0))
            + aggs["float_adds"]
            + aggs["other_incomes"]
            - aggs["cash_drops"]
            - aggs["expenses"]
        )
        if Decimal(str(payload.amount)) > current_drawer and not is_admin_or_sup:
            db.rollback()
            raise HTTPException(
                status_code=400,
                detail=f"Kas di laci tidak mencukupi! Target kas laci saat ini: Rp {float(current_drawer):,.0f}, nominal mutasi: Rp {float(payload.amount):,.0f}."
            )

    # Generate Nomor Bukti Kas Otomatis (KK/KM/CD/FA-YYYYMMDD-XXXX) via document_number_service
    from app.services.document_number_service import generate_voucher_number

    # ⚡ CONC-006: Skema Nomor Bukti Kas Bebas Benturan & Bounded Retry
    max_retries = 3
    movement = None
    for attempt in range(max_retries):
        try:
            voucher_no = generate_voucher_number(
                db=db,
                movement_type=payload.movement_type,
                store_id=shift.store_id
            )

            is_sqlite = (db.bind.dialect.name == "sqlite") if db.bind else False
            movement = CashMovement(
                shift_id=payload.shift_id,
                movement_type=payload.movement_type,
                amount=payload.amount,
                category=payload.category,
                voucher_no=voucher_no,
                person_in_charge=payload.person_in_charge,
                notes=payload.notes,
                created_by=current_user.id,
                is_synced=not is_sqlite
            )
            db.add(movement)
            db.commit()
            db.refresh(movement)
            break
        except IntegrityError as ie:
            db.rollback()
            if attempt < max_retries - 1:
                time_mod.sleep(0.05 * (attempt + 1))
                continue
            raise HTTPException(status_code=400, detail=f"Database integrity error: {str(ie)}")
        except Exception:
            db.rollback()
            raise

    label_map = {
        CashMovementEnum.EXPENSE: "Pengeluaran Beban Operasional",
        CashMovementEnum.PAID_OUT: "Pengeluaran Kas Operasional",
        CashMovementEnum.OTHER_INCOME: "Penerimaan Kas Lain-lain",
        CashMovementEnum.CASH_DROP: "Setoran ke Brankas",
        CashMovementEnum.FLOAT_ADD: "Tambah Modal Kasir"
    }

    return {
        "message": f"Pencatatan kas ({label_map.get(payload.movement_type, payload.movement_type.value)}) berhasil disimpan",
        "movement_id": movement.id,
        "voucher_no": movement.voucher_no,
        "movement_type": movement.movement_type.value,
        "amount": float(payload.amount),
        "category": movement.category,
        "person_in_charge": movement.person_in_charge,
        "notes": movement.notes,
        "created_at": movement.created_at.strftime("%Y-%m-%d %H:%M:%S")
    }

@router.get("/{shift_id}/cash-movements")
def get_shift_cash_movements(
    shift_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Mengembalikan seluruh mutasi kas (Masuk / Keluar) pada shift kasir tertentu."""
    shift = db.query(ShiftLog).filter(ShiftLog.id == shift_id).first()
    if not shift:
        raise HTTPException(status_code=404, detail="Data shift tidak ditemukan")

    enforce_store_access(current_user, shift.store_id)
    is_admin_or_sup = _is_admin_or_supervisor(current_user)
    if shift.user_id != current_user.id and not is_admin_or_sup:
        raise HTTPException(status_code=403, detail="Akses ditolak: Anda hanya dapat melihat mutasi kas shift milik Anda sendiri!")

    movs = (
        db.query(CashMovement)
        .options(joinedload(CashMovement.user))
        .filter(CashMovement.shift_id == shift_id)
        .order_by(CashMovement.id.desc())
        .all()
    )
    results = []
    for m in movs:
        results.append({
            "id": m.id,
            "shift_id": m.shift_id,
            "movement_type": m.movement_type.value,
            "amount": _safe_float(m.amount),
            "category": m.category or "-",
            "voucher_no": m.voucher_no or f"VCH-{m.id:04d}",
            "person_in_charge": m.person_in_charge or "-",
            "notes": m.notes or "-",
            "created_at": m.created_at.strftime("%Y-%m-%d %H:%M:%S") if m.created_at else "-",
            "created_by": m.created_by,
            "user_name": m.user.full_name if m.user else "-"
        })
    return results

@router.get("/cash-movements/history")
def list_cash_movements_history(
    store_id: Optional[int] = None,
    movement_type: Optional[str] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    limit: int = 200,
    current_user: User = Depends(require_permission(["shift_cash_move", "shift_open", "shift_close"])),
    db: Session = Depends(get_db)
):
    """Riwayat mutasi kas masuk dan keluar toko dengan filter tanggal, cabang, dan jenis mutasi."""
    store_id = resolve_scoped_store_id(current_user, store_id)
    query = (
        db.query(CashMovement)
        .join(ShiftLog)
        .options(
            contains_eager(CashMovement.shift),
            joinedload(CashMovement.user),
        )
    )
    if not _is_admin_or_supervisor(current_user) and "period_archive" not in get_user_permissions(current_user):
        query = query.filter(ShiftLog.user_id == current_user.id)
    if store_id:
        query = query.filter(ShiftLog.store_id == store_id)
    if movement_type:
        if movement_type in ("EXPENSE", "PAID_OUT"):
            query = query.filter(CashMovement.movement_type.in_([CashMovementEnum.EXPENSE, CashMovementEnum.PAID_OUT]))
        elif movement_type == "OTHER_INCOME":
            query = query.filter(CashMovement.movement_type == CashMovementEnum.OTHER_INCOME)
        elif hasattr(CashMovementEnum, movement_type):
            query = query.filter(CashMovement.movement_type == CashMovementEnum[movement_type])

    if start_date:
        try:
            sd = datetime.strptime(start_date.strip(), "%Y-%m-%d").date()
        except ValueError:
            raise HTTPException(status_code=400, detail="Format start_date tidak valid (gunakan YYYY-MM-DD)")
        query = query.filter(CashMovement.created_at >= datetime.combine(sd, time.min))
    if end_date:
        try:
            ed = datetime.strptime(end_date.strip(), "%Y-%m-%d").date()
        except ValueError:
            raise HTTPException(status_code=400, detail="Format end_date tidak valid (gunakan YYYY-MM-DD)")
        query = query.filter(CashMovement.created_at <= datetime.combine(ed, time.max))

    movs = query.order_by(CashMovement.id.desc()).limit(limit).all()
    results = []
    for m in movs:
        results.append({
            "id": m.id,
            "shift_id": m.shift_id,
            "shift_number": m.shift.shift_number if m.shift else "-",
            "register_no": m.shift.register_no if m.shift else "-",
            "movement_type": m.movement_type.value,
            "amount": _safe_float(m.amount),
            "category": m.category or "-",
            "voucher_no": m.voucher_no or f"VCH-{m.id:04d}",
            "person_in_charge": m.person_in_charge or "-",
            "notes": m.notes or "-",
            "created_at": m.created_at.strftime("%Y-%m-%d %H:%M:%S") if m.created_at else "-",
            "created_by": m.created_by,
            "user_name": m.user.full_name if m.user else "-"
        })
    return results

def _get_shift_tax_aggregates(db: Session, shift: ShiftLog) -> dict:
    """
    ⚡ PPN-001 (FASE 4): DPP & PPN keluaran satu shift untuk X-Report.

    • DPP & PPN diambil dari HEADER nota (otoritatif, termasuk PPN barang hadiah).
    • Retur penjualan yang diproses selama shift berjalan mengurangi PPN keluaran,
      konsisten dengan cara retur sudah mengurangi akumulasi omset shift kasir.
      sales_returns tidak menyimpan shift_id, sehingga atribusinya memakai jendela
      waktu shift (start_time s.d. end_time) — pola yang sama dengan saat retur
      mengurangi total shift pada proses checkout retur.
    """
    row = db.query(
        func.coalesce(func.sum(Transaction.tax), 0),
        func.coalesce(func.sum(Transaction.dpp), 0),
    ).filter(
        Transaction.shift_id == shift.id,
        or_(Transaction.status.is_(None), Transaction.status != "VOID"),
    ).first()
    tax_gross = to_decimal(row[0]) if row else ZERO_MONEY
    dpp = to_decimal(row[1]) if row else ZERO_MONEY

    legacy_win = [SalesReturn.shift_id.is_(None), SalesReturn.user_id == shift.user_id]
    if shift.start_time:
        legacy_win.append(SalesReturn.created_at >= shift.start_time)
    if shift.end_time:
        legacy_win.append(SalesReturn.created_at <= shift.end_time)
    ret_q = db.query(func.coalesce(func.sum(SalesReturn.tax_amount), 0)).filter(
        SalesReturn.store_id == shift.store_id,
        or_(SalesReturn.status.is_(None), SalesReturn.status != "CANCELLED"),
        or_(SalesReturn.shift_id == shift.id, and_(*legacy_win)),
    )
    return_tax = to_decimal(ret_q.scalar())

    tax_net = tax_gross - return_tax
    if tax_net < ZERO_MONEY:
        tax_net = ZERO_MONEY

    return {
        "total_dpp": float(quantize_money(dpp)),
        "total_tax": float(quantize_money(tax_net)),
        "total_return_tax": float(quantize_money(return_tax)),
    }

def _get_shift_financial_metrics(db: Session, shift: ShiftLog, live_sales: Optional[dict] = None) -> dict:
    """
    Kalkulasi komprehensif metrik penjualan & laba shift kasir untuk X-Report:
    - total_transactions (Total Struk)
    - total_gross_sales (Nilai Penjualan Gross)
    - total_discount (Total Diskon Item & Promo)
    - total_net_sales (Total Penjualan Net)
    - total_cogs (Penjualan HPP)
    - gross_margin & gross_margin_pct (Gross Margin Rp dan %)
    - net_margin & net_margin_pct (Net Margin Rp dan %)
    - apc (Sales Rata-rata per Struk / APC)
    - PPN & DPP
    """
    total_trx = db.query(func.count(Transaction.id)).filter(
        Transaction.shift_id == shift.id,
        or_(Transaction.status.is_(None), Transaction.status != "VOID")
    ).scalar() or 0

    from app.services.journal_service import ex_tax_line_revenue_expr
    agg = db.query(
        func.coalesce(func.sum(TransactionDetail.qty * TransactionDetail.sell_price), 0).label("gross_items"),
        func.coalesce(func.sum(TransactionDetail.discount_amount), 0).label("line_discounts"),
        func.coalesce(func.sum(ex_tax_line_revenue_expr(TransactionDetail)), 0).label("net_ex_tax"),
        func.coalesce(func.sum(case(
            (and_(TransactionDetail.line_cost.isnot(None), TransactionDetail.line_cost > 0), TransactionDetail.line_cost),
            else_=(TransactionDetail.qty * func.coalesce(Product.buy_price, 0.0)),
        )), 0).label("tot_cogs"),
    ).join(Transaction, Transaction.id == TransactionDetail.transaction_id)\
     .outerjoin(Product, Product.id == TransactionDetail.product_id)\
     .filter(Transaction.shift_id == shift.id, Transaction.status != "VOID").first()

    promo_disc = db.query(
        func.coalesce(func.sum(Transaction.discount_promo), 0)
    ).filter(Transaction.shift_id == shift.id, Transaction.status != "VOID").scalar() or 0

    gross_items = to_decimal(agg.gross_items if agg else 0)
    line_discounts = to_decimal(agg.line_discounts if agg else 0)
    promo_discounts = to_decimal(promo_disc)
    # Transaction.discount_promo pada header sudah mencakup akumulasi diskon baris (line_discounts).
    # Gunakan nilai maksimum agar tidak terjadi penghitungan ganda (double-counting) diskon.
    total_discount = max(line_discounts, promo_discounts)
    tot_cogs = to_decimal(agg.tot_cogs if agg else 0)

    # Retur penjualan selama shift berjalan (prioritaskan shift_id, fallback jendela waktu untuk data legacy)
    legacy_ret_win = [SalesReturn.shift_id.is_(None), SalesReturn.user_id == shift.user_id]
    if shift.start_time:
        legacy_ret_win.append(SalesReturn.created_at >= shift.start_time)
    if shift.end_time:
        legacy_ret_win.append(SalesReturn.created_at <= shift.end_time)
    ret_match = [
        SalesReturn.store_id == shift.store_id,
        or_(SalesReturn.status.is_(None), SalesReturn.status != "CANCELLED"),
        or_(SalesReturn.shift_id == shift.id, and_(*legacy_ret_win)),
    ]
    return_amount = to_decimal(
        db.query(func.coalesce(func.sum(SalesReturn.total_amount), 0)).filter(*ret_match).scalar()
    )

    ret_cogs_q = db.query(
        func.coalesce(func.sum(
            case(
                (SalesReturnDetail.line_cost > 0, SalesReturnDetail.line_cost),
                else_=SalesReturnDetail.return_qty * func.coalesce(Product.buy_price, 0.0)
            )
        ), 0)
    ).join(SalesReturn, SalesReturn.id == SalesReturnDetail.return_id)\
     .outerjoin(Product, Product.id == SalesReturnDetail.product_id)\
     .filter(*ret_match)
    return_cogs = to_decimal(ret_cogs_q.scalar())

    net_cogs = max(ZERO_MONEY, tot_cogs - return_cogs)

    if live_sales is not None:
        shift_grand_sales = (
            to_decimal(live_sales["cash"]) +
            to_decimal(live_sales["qris"]) +
            to_decimal(live_sales["debit"]) +
            to_decimal(live_sales["credit"]) +
            to_decimal(live_sales["point"])
        )
    else:
        shift_grand_sales = (
            to_decimal(shift.total_cash_sales) +
            to_decimal(shift.total_qris_sales) +
            to_decimal(shift.total_debit_sales) +
            to_decimal(shift.total_credit_sales) +
            to_decimal(getattr(shift, "total_point_sales", 0) or 0)
        )

    tax_aggs = _get_shift_tax_aggregates(db, shift)
    return_tax_dec = to_decimal(tax_aggs.get("total_return_tax", 0))
    if gross_items == ZERO_MONEY and shift_grand_sales > ZERO_MONEY:
        gross_sales = shift_grand_sales
        net_sales = shift_grand_sales
        margin_revenue_basis = max(ZERO_MONEY, shift_grand_sales - to_decimal(tax_aggs.get("total_tax", 0)))
        total_discount = ZERO_MONEY
    else:
        gross_sales = gross_items
        net_sales = max(ZERO_MONEY, gross_sales - total_discount - return_amount)
        line_ex_tax = to_decimal(getattr(agg, "net_ex_tax", 0) if agg else 0)
        net_return_ex_tax = max(ZERO_MONEY, return_amount - return_tax_dec)
        margin_revenue_basis = max(ZERO_MONEY, line_ex_tax - net_return_ex_tax) if line_ex_tax > ZERO_MONEY else net_sales

    gross_margin = margin_revenue_basis - net_cogs
    gross_margin_pct = round(float((gross_margin / margin_revenue_basis) * Decimal("100.0")), 2) if margin_revenue_basis > ZERO_MONEY else 0.0

    cash_aggs = _get_shift_cash_aggregates(db, shift.id)
    expenses = to_decimal(cash_aggs.get("operating_expenses", cash_aggs["expenses"]))
    other_incomes = to_decimal(cash_aggs.get("operating_incomes", cash_aggs["other_incomes"]))

    net_margin = gross_margin - expenses + other_incomes
    net_margin_pct = round(float((net_margin / margin_revenue_basis) * Decimal("100.0")), 2) if margin_revenue_basis > ZERO_MONEY else 0.0

    effective_apc_sales = shift_grand_sales if shift_grand_sales > ZERO_MONEY else net_sales
    apc = quantize_money(effective_apc_sales / Decimal(str(total_trx))) if total_trx > 0 else ZERO_MONEY

    return {
        "total_transactions": total_trx,
        "total_gross_sales": float(quantize_money(gross_sales)),
        "total_discount": float(quantize_money(total_discount)),
        "total_net_sales": float(quantize_money(net_sales)),
        "total_cogs": float(quantize_money(net_cogs)),
        "gross_margin": float(quantize_money(gross_margin)),
        "gross_margin_pct": gross_margin_pct,
        "net_margin": float(quantize_money(net_margin)),
        "net_margin_pct": net_margin_pct,
        "apc": float(quantize_money(apc)),
        **tax_aggs
    }

@router.post("/close")
def close_shift(
    payload: CloseShiftSchema,
    current_user: User = Depends(require_permission(["shift_close"])),
    db: Session = Depends(get_db)
):
    # ⚡ POS-002: LEVEL 2 GLOBAL LOCK (Pessimistic Row Lock & Linearizable State Transition)
    shift = db.query(ShiftLog).filter(
        ShiftLog.id == payload.shift_id
    ).with_for_update().first()

    if not shift or shift.status != ShiftStatusEnum.OPEN:
        db.rollback()
        raise HTTPException(status_code=400, detail="Sesi shift kasir ini tidak aktif atau sudah ditutup sebelumnya!")

    # Verifikasi Otorisasi: Pemilik shift atau Supervisor/Admin (dibatasi cabang)
    enforce_store_access(current_user, shift.store_id)
    is_admin_or_sup = _is_admin_or_supervisor(current_user)
    is_owner = (shift.user_id == current_user.id)

    today_dt = get_today_wib()
    shift_start_dt = shift.start_time.date() if shift.start_time else today_dt
    is_cross_day = bool(shift_start_dt != today_dt)

    # ⚡ SEC-004: Verifikasi Password Admin / Supervisor jika menutup shift milik kasir lain atau shift lintas hari
    sup_auth_user = None
    if not is_owner or is_cross_day:
        if not payload.supervisor_password:
            db.rollback()
            raise HTTPException(
                status_code=400,
                detail="Wajib memasukkan password Administrator / Supervisor untuk otorisasi penutupan shift ini!"
            )

        sup_auth_user = _authorize_shift_supervisor(
            db, current_user, shift.store_id,
            payload.supervisor_username, payload.supervisor_password,
        )

    # ⚡ Rekalkulasi penjualan riil dari transaksi sebelum penutupan kas
    recalculate_shift_sales(db, shift)

    # Agregasi Cash Movements Terperinci
    aggs = _get_shift_cash_aggregates(db, shift.id)
    cash_drops = aggs["cash_drops"]
    expenses = aggs["expenses"]
    float_adds = aggs["float_adds"]
    other_incomes = aggs["other_incomes"]

    # ⚡ POS-002: DECIMAL-SAFE FINANCIAL ARITHMETIC (NO IEEE-754 ROUNDING DRIFT)
    init_float = Decimal(str(shift.initial_cash_float or 0))
    cash_sales = Decimal(str(shift.total_cash_sales or 0))
    actual_counted = Decimal(str(payload.actual_cash_counted or 0))

    # Formula Kas Laci Lengkap:
    # Target Kas Laci = Modal Awal + Penjualan Tunai + Tambah Modal + Penerimaan Lain - Beban Operasional - Setoran Brankas
    expected_cash = init_float + cash_sales + float_adds + other_incomes - cash_drops - expenses
    discrepancy = actual_counted - expected_cash

    # ⚡ Penyesuaian tanggal dan waktu penutupan shift sesuai pilihan / hari shift berjalan
    now = get_now_wib_naive()
    closing_time = now
    if payload.closing_date and payload.closing_date.strip():
        date_str = payload.closing_date.strip()
        try:
            if " " in date_str:
                closing_time = datetime.strptime(date_str, "%Y-%m-%d %H:%M:%S")
            else:
                c_date = datetime.strptime(date_str, "%Y-%m-%d").date()
                if c_date == today_dt:
                    closing_time = now
                elif c_date <= shift_start_dt:
                    closing_time = datetime.combine(c_date, time(23, 59, 59))
                else:
                    closing_time = datetime.combine(c_date, time(23, 59, 59))
        except ValueError:
            db.rollback()
            raise HTTPException(
                status_code=400,
                detail=f"Format closing_date '{payload.closing_date}' tidak valid. Gunakan format 'YYYY-MM-DD' atau 'YYYY-MM-DD HH:MM:SS'."
            )

        # ⚡ SEC-005: Validasi Batas Wajar closing_date (wajib antara start_time dan sekarang)
        if shift.start_time and closing_time < shift.start_time:
            db.rollback()
            raise HTTPException(
                status_code=400,
                detail=f"Tanggal/waktu penutupan shift ({closing_time.strftime('%Y-%m-%d %H:%M:%S')}) tidak boleh lebih awal dari waktu mulai shift ({shift.start_time.strftime('%Y-%m-%d %H:%M:%S')})!"
            )

        # Toleransi 5 menit untuk clock skew server/klien jika format datetime dikirim
        tolerance = timedelta(minutes=5)
        if closing_time > now + tolerance:
            db.rollback()
            raise HTTPException(
                status_code=400,
                detail=f"Tanggal/waktu penutupan shift ({closing_time.strftime('%Y-%m-%d %H:%M:%S')}) tidak boleh di masa depan (maksimal waktu sekarang: {now.strftime('%Y-%m-%d %H:%M:%S')})!"
            )

    shift.end_time = closing_time
    shift.expected_cash_end = quantize_money(expected_cash)
    shift.actual_cash_counted = quantize_money(actual_counted)
    shift.discrepancy_amount = quantize_money(discrepancy)

    final_note = payload.discrepancy_note or ""
    if sup_auth_user:
        shift.reconciled_by = sup_auth_user.id
        shift.reconciled_at = now
        shift.is_reconciled = True
        sup_tag = f"[Otorisasi Tutup: {sup_auth_user.username}]"
        final_note = f"{final_note} {sup_tag}".strip() if final_note else sup_tag

    shift.discrepancy_note = final_note or None
    shift.status = ShiftStatusEnum.CLOSED
    if db.bind and db.bind.dialect.name == "sqlite":
        shift.is_synced = False

    db.commit()

    fin_metrics = _get_shift_financial_metrics(db, shift)
    if not can_view_cost(current_user):
        for _k in ("total_cogs", "gross_margin", "gross_margin_pct", "net_margin", "net_margin_pct"):
            fin_metrics[_k] = None

    return {
        "message": "Shift kasir berhasil ditutup (X-Report Generated)",
        "shift": {
            "id": shift.id,
            "status": shift.status.value if hasattr(shift.status, "value") else str(shift.status),
            "actual_cash_counted": float(shift.actual_cash_counted or 0),
            "expected_cash_end": float(shift.expected_cash_end or 0),
            "discrepancy_amount": float(shift.discrepancy_amount or 0),
            "discrepancy_note": shift.discrepancy_note,
            "is_reconciled": bool(shift.is_reconciled),
            "reconciled_by": shift.reconciled_by,
            "reconciled_at": shift.reconciled_at.strftime("%Y-%m-%d %H:%M:%S") if shift.reconciled_at else None,
        },
        "x_report": {
            "shift_id": shift.id,
            "shift_number": shift.shift_number,
            "register_no": shift.register_no,
            "cashier_name": shift.user.full_name if shift.user else "-",
            "store_name": shift.store.name if shift.store else "-",
            "start_time": shift.start_time.strftime("%Y-%m-%d %H:%M:%S"),
            "end_time": shift.end_time.strftime("%Y-%m-%d %H:%M:%S") if shift.end_time else "-",
            "initial_float": float(init_float),
            "float_adds": float(float_adds),
            "total_cash_sales": _safe_float(cash_sales),
            "total_qris_sales": _safe_float(shift.total_qris_sales),
            "total_debit_sales": _safe_float(shift.total_debit_sales),
            "total_credit_sales": _safe_float(shift.total_credit_sales),
            "total_point_sales": _safe_float(getattr(shift, "total_point_sales", 0)),
            "grand_total_sales": _safe_float(shift.total_cash_sales) + _safe_float(shift.total_qris_sales) + _safe_float(shift.total_debit_sales) + _safe_float(shift.total_credit_sales) + _safe_float(getattr(shift, "total_point_sales", 0)),
            "cash_drops": _safe_float(cash_drops),
            "paid_outs": _safe_float(expenses),
            "expenses": _safe_float(expenses),
            "other_incomes": _safe_float(other_incomes),
            "expected_cash_in_drawer": _safe_float(expected_cash),
            "actual_cash_counted": _safe_float(actual_counted),
            "discrepancy": _safe_float(discrepancy),
            "discrepancy_note": shift.discrepancy_note,
            **fin_metrics
        }
    }

@router.post("/{shift_id}/reconcile")
def reconcile_shift(
    shift_id: int,
    payload: ReconcileShiftSchema,
    current_user: User = Depends(require_permission(["shift_close", "eod_z_report"])),
    db: Session = Depends(get_db)
):
    """
    ⚡ SHIFT-RECON: Rekonsiliasi fisik kas untuk shift yang ditutup otomatis oleh sistem
    (Auto-Closed) atau yang memerlukan intervensi evaluasi fisik kas oleh Supervisor / Admin.
    """
    # Kunci L0 WarehouseStore terlebih dahulu agar konsisten dengan EOD (cegah race vs close-day)
    shift_store_row = db.query(ShiftLog.store_id).filter(ShiftLog.id == shift_id).first()
    if not shift_store_row:
        raise HTTPException(status_code=404, detail="Data shift kasir tidak ditemukan!")
    db.query(WarehouseStore).filter(WarehouseStore.id == shift_store_row[0]).with_for_update().first()

    shift = db.query(ShiftLog).filter(
        ShiftLog.id == shift_id
    ).with_for_update().first()

    if not shift:
        db.rollback()
        raise HTTPException(status_code=404, detail="Data shift kasir tidak ditemukan!")

    enforce_store_access(current_user, shift.store_id)
    if shift.status != ShiftStatusEnum.CLOSED:
        db.rollback()
        raise HTTPException(
            status_code=400,
            detail="Hanya shift berstatus CLOSED yang dapat direkonsiliasi. Shift yang masih OPEN harus ditutup terlebih dahulu."
        )

    # Periksa apakah tanggal operasional shift ini sudah dikunci oleh EOD atau EOM
    shift_date = shift.start_time.date() if shift.start_time else get_today_wib()
    from app.services.journal_service import is_period_locked
    if is_period_locked(db, shift.store_id, shift_date.year, shift_date.month):
        db.rollback()
        raise HTTPException(
            status_code=400,
            detail=f"Periode bulan {shift_date.month:02d}/{shift_date.year} sudah Tutup Buku Bulanan (EOM). Rekonsiliasi shift tidak dapat diubah."
        )
    locked_eod = db.query(DailyClosing).filter(
        DailyClosing.store_id == shift.store_id,
        DailyClosing.closing_date == shift_date,
        DailyClosing.status.in_([ClosingStatusEnum.LOCKED, ClosingStatusEnum.CLOSED])
    ).first()

    if locked_eod:
        db.rollback()
        raise HTTPException(
            status_code=400,
            detail=f"Tanggal operasional shift ({shift_date}) sudah dilakukan Tutup Hari (EOD No: {locked_eod.closing_no}) dan dikunci permanen. Rekonsiliasi tidak dapat diubah lagi."
        )

    # ⚡ SEC-007: Verifikasi Supervisor / Administrator wajib untuk rekonsiliasi kas
    is_admin_or_sup = _is_admin_or_supervisor(current_user)

    sup_auth_user = None
    if payload.supervisor_password:
        sup_auth_user = _authorize_shift_supervisor(
            db, current_user, shift.store_id,
            payload.supervisor_username, payload.supervisor_password,
        )
    else:
        if not is_admin_or_sup:
            db.rollback()
            raise HTTPException(
                status_code=403,
                detail="Rekonsiliasi kas wajib dilakukan oleh Supervisor/Admin atau disertai password otorisasi Supervisor!"
            )
        sup_auth_user = current_user

    expected_cash = Decimal(str(shift.expected_cash_end or 0))
    actual_counted = Decimal(str(payload.actual_cash_counted or 0))
    discrepancy = actual_counted - expected_cash

    shift.actual_cash_counted = quantize_money(actual_counted)
    shift.discrepancy_amount = quantize_money(discrepancy)
    shift.is_reconciled = True
    shift.reconciled_by = sup_auth_user.id
    shift.reconciled_at = get_now_wib_naive()
    shift.reconciliation_note = payload.notes or ""
    shift.discrepancy_note = (
        f"[REKONSILIASI SUPERVISOR - {sup_auth_user.full_name or sup_auth_user.username}]: "
        f"{payload.notes or 'Hitungan kas fisik diverifikasi'}"
    )

    db.commit()
    db.refresh(shift)

    return {
        "message": f"Rekonsiliasi shift #{shift.shift_number} berhasil disimpan.",
        "shift_id": shift.id,
        "shift_number": shift.shift_number,
        "is_auto_closed": bool(shift.is_auto_closed),
        "is_reconciled": bool(shift.is_reconciled),
        "expected_cash_end": float(expected_cash),
        "actual_cash_counted": float(actual_counted),
        "discrepancy_amount": float(discrepancy),
        "reconciled_by": sup_auth_user.full_name or sup_auth_user.username,
        "reconciled_at": shift.reconciled_at.strftime("%Y-%m-%d %H:%M:%S") if shift.reconciled_at else None,
        "reconciliation_note": shift.reconciliation_note
    }


@router.post("/{shift_id}/reopen")
def reopen_shift(
    shift_id: int,
    payload: Optional[ReopenShiftSchema] = None,
    current_user: User = Depends(require_permission(["shift_close", "eod_z_report"])),
    db: Session = Depends(get_db)
):
    """
    Membuka kembali sesi shift kasir yang sudah ditutup (CLOSED -> OPEN) untuk dilakukan koreksi:
    1. Memverifikasi transaksi pada shift ini belum dikonsolidasi ke dalam Tutup Hari (EOD Z-Report).
    2. Memverifikasi tidak ada sesi shift OPEN lain yang sedang aktif pada terminal register yang sama.
    3. Mengembalikan status shift menjadi OPEN dan membersihkan actual_cash_counted serta discrepancy.
    """
    if not (_is_admin_or_supervisor(current_user) or has_permission(current_user, "eod_z_report") or has_permission(current_user, "settings_rbac")):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Akses ditolak: Hanya Supervisor atau Administrator yang berhak membuka kembali sesi shift kasir!"
        )

    sh_store_row = db.query(ShiftLog.store_id).filter(ShiftLog.id == shift_id).first()
    if not sh_store_row:
        raise HTTPException(status_code=404, detail="Data sesi shift kasir tidak ditemukan!")
    # Kunci L0 WarehouseStore terlebih dahulu (selaras urutan lock close_the_day agar bebas race EOD)
    db.query(WarehouseStore.id).filter(WarehouseStore.id == sh_store_row[0]).with_for_update().first()

    shift = db.query(ShiftLog).filter(
        ShiftLog.id == shift_id
    ).with_for_update().first()

    if not shift:
        db.rollback()
        raise HTTPException(status_code=404, detail="Data sesi shift kasir tidak ditemukan!")

    enforce_store_access(current_user, shift.store_id)
    if shift.status != ShiftStatusEnum.CLOSED:
        db.rollback()
        raise HTTPException(
            status_code=400,
            detail=f"Hanya sesi shift yang berstatus CLOSED yang dapat dibuka kembali (status saat ini: {shift.status.value if hasattr(shift.status, 'value') else shift.status})!"
        )

    # ⚡ GUARD 1: Cek apakah shift/tanggalnya (baik start_time maupun end_time) sudah dikunci EOD/EOM
    locked_trxs = db.query(func.count(Transaction.id)).filter(
        Transaction.shift_id == shift.id,
        Transaction.daily_closing_id.isnot(None)
    ).scalar() or 0
    ref_dates = set()
    if shift.start_time:
        ref_dates.add(shift.start_time.date())
    if shift.end_time:
        ref_dates.add(shift.end_time.date())
    if not ref_dates:
        ref_dates.add(get_now_wib_naive().date())
    eod_closed = db.query(DailyClosing.id).filter(
        DailyClosing.store_id == shift.store_id,
        DailyClosing.closing_date.in_(list(ref_dates)),
    ).with_for_update().first()
    from app.services.journal_service import is_period_locked
    eom_locked = any(is_period_locked(db, shift.store_id, d.year, d.month) for d in ref_dates)

    if locked_trxs > 0 or eod_closed is not None or eom_locked:
        db.rollback()
        raise HTTPException(
            status_code=400,
            detail=(
                f"Shift #{shift.shift_number} ({shift.register_no or 'POS'}) DITOLAK untuk dibuka kembali!\n\n"
                f"Sesi ini berada pada hari/bulan yang sudah Tutup Hari (EOD Z-Report) atau Tutup Buku Bulanan (EOM).\n"
                f"Harap buka kembali Tutup Hari tanggal tersebut terlebih dahulu sebelum membuka shift ini."
            )
        )

    # ⚡ GUARD 2: Cek apakah terminal register saat ini sedang digunakan oleh shift OPEN lain
    station_occupied = db.query(ShiftLog).filter(
        ShiftLog.store_id == shift.store_id,
        ShiftLog.register_no == shift.register_no,
        ShiftLog.status == ShiftStatusEnum.OPEN,
        ShiftLog.id != shift.id
    ).first()

    if station_occupied:
        occ_user = station_occupied.user.full_name or station_occupied.user.username if station_occupied.user else "kasir lain"
        db.rollback()
        raise HTTPException(
            status_code=400,
            detail=(
                f"Terminal register '{shift.register_no}' saat ini sedang memiliki sesi shift aktif lain "
                f"(#{station_occupied.shift_number} oleh {occ_user}).\n"
                f"Tutup sesi shift yang sedang aktif tersebut terlebih dahulu sebelum membuka kembali shift ini!"
            )
        )

    prev_end_time = shift.end_time.strftime("%Y-%m-%d %H:%M:%S") if shift.end_time else "-"
    shift.status = ShiftStatusEnum.OPEN
    shift.end_time = None
    shift.actual_cash_counted = None
    shift.discrepancy_amount = None
    shift.is_reconciled = False
    shift.reconciled_by = None
    shift.reconciled_at = None

    reason_txt = payload.reason.strip() if (payload and payload.reason and payload.reason.strip()) else "Koreksi kasir / transaksi susulan"
    user_lbl = current_user.full_name or current_user.username
    tag = f"[Buka Ulang Shift oleh {user_lbl}: {reason_txt} (tutup sebelumnya: {prev_end_time})]"
    shift.discrepancy_note = f"{shift.discrepancy_note or ''} {tag}".strip()

    from app.utils.audit import record_audit_log
    record_audit_log(
        db, current_user, "SHIFT_REOPEN", "shift", shift.id,
        f"Shift #{shift.shift_number} ({shift.register_no}) dibuka kembali: {reason_txt}",
        store_id=shift.store_id,
    )
    db.commit()
    db.refresh(shift)
    logger.info(f"[SHIFT REOPEN] Shift #{shift.shift_number} ({shift.register_no}) dibuka kembali oleh {current_user.username}. Reason: {reason_txt}")

    return {
        "success": True,
        "message": f"Sesi Shift #{shift.shift_number} ({shift.register_no}) berhasil dibuka kembali ke status TERBUKA (OPEN).",
        "shift_id": shift.id,
        "shift_number": shift.shift_number,
        "register_no": shift.register_no,
        "status": "OPEN"
    }


@router.post("/{shift_id}/adjust-cash-count")
def adjust_shift_cash_count(
    shift_id: int,
    payload: AdjustShiftCashCountSchema,
    current_user: User = Depends(require_permission(["shift_close", "eod_z_report"])),
    db: Session = Depends(get_db)
):
    """
    Koreksi nominal hitungan fisik kas laci pada shift CLOSED tanpa harus membuka ulang shift:
    Sangat berguna jika kasir hanya salah ketik fisik uang laci saat X-Report.
    1. Memverifikasi transaksi shift belum dikunci EOD.
    2. Menghitung ulang selisih kas (discrepancy_amount = actual_cash_counted - expected_cash_end).
    """
    if not (_is_admin_or_supervisor(current_user) or has_permission(current_user, "eod_z_report") or has_permission(current_user, "settings_rbac")):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Akses ditolak: Hanya Supervisor atau Administrator yang berhak mengoreksi hitungan fisik kas shift!"
        )

    sh_store_row = db.query(ShiftLog.store_id).filter(ShiftLog.id == shift_id).first()
    if not sh_store_row:
        raise HTTPException(status_code=404, detail="Data sesi shift kasir tidak ditemukan!")
    # Kunci L0 WarehouseStore terlebih dahulu (selaras urutan lock close_the_day agar bebas race EOD)
    db.query(WarehouseStore.id).filter(WarehouseStore.id == sh_store_row[0]).with_for_update().first()

    shift = db.query(ShiftLog).filter(
        ShiftLog.id == shift_id
    ).with_for_update().first()

    if not shift:
        db.rollback()
        raise HTTPException(status_code=404, detail="Data sesi shift kasir tidak ditemukan!")

    enforce_store_access(current_user, shift.store_id)
    if shift.status != ShiftStatusEnum.CLOSED:
        db.rollback()
        raise HTTPException(
            status_code=400,
            detail="Penyesuaian kas fisik hanya berlaku untuk sesi shift yang berstatus CLOSED!"
        )

    # ⚡ GUARD: Cek apakah shift atau tanggalnya (start_time & end_time) sudah terkunci di EOD/EOM
    locked_trxs = db.query(func.count(Transaction.id)).filter(
        Transaction.shift_id == shift.id,
        Transaction.daily_closing_id.isnot(None)
    ).scalar() or 0
    ref_dates = set()
    if shift.start_time:
        ref_dates.add(shift.start_time.date())
    if shift.end_time:
        ref_dates.add(shift.end_time.date())
    if not ref_dates:
        ref_dates.add(get_now_wib_naive().date())
    eod_closed = db.query(DailyClosing.id).filter(
        DailyClosing.store_id == shift.store_id,
        DailyClosing.closing_date.in_(list(ref_dates)),
    ).with_for_update().first()
    from app.services.journal_service import is_period_locked
    eom_locked = any(is_period_locked(db, shift.store_id, d.year, d.month) for d in ref_dates)

    if locked_trxs > 0 or eod_closed is not None or eom_locked:
        db.rollback()
        raise HTTPException(
            status_code=400,
            detail=(
                f"Shift #{shift.shift_number} DITOLAK untuk dikoreksi!\n\n"
                f"Sesi ini sudah terkunci dalam Tutup Hari (EOD Z-Report) atau Tutup Buku Bulanan (EOM).\n"
                f"Harap buka kembali Tutup Hari tanggal tersebut terlebih dahulu sebelum mengoreksi kas shift ini."
            )
        )

    old_actual = Decimal(str(shift.actual_cash_counted or 0))
    new_actual = quantize_money(Decimal(str(payload.actual_cash_counted)))
    expected_cash = Decimal(str(shift.expected_cash_end or 0))
    new_discrepancy = quantize_money(new_actual - expected_cash)

    shift.actual_cash_counted = new_actual
    shift.discrepancy_amount = new_discrepancy

    reason_txt = payload.reason.strip() if (payload.reason and payload.reason.strip()) else "Koreksi hitungan fisik supervisor"
    user_lbl = current_user.full_name or current_user.username
    tag = f"[Koreksi Kas oleh {user_lbl}: Fisik Lama Rp {old_actual:,.2f} -> Fisik Baru Rp {new_actual:,.2f}, Alasan: {reason_txt}]"
    shift.discrepancy_note = f"{shift.discrepancy_note or ''} {tag}".strip()

    from app.utils.audit import record_audit_log
    record_audit_log(
        db, current_user, "SHIFT_ADJUST_CASH", "shift", shift.id,
        f"Kas fisik Shift #{shift.shift_number} dikoreksi {old_actual} -> {new_actual} ({reason_txt})",
        store_id=shift.store_id,
    )
    db.commit()
    db.refresh(shift)
    logger.info(f"[SHIFT ADJUST CASH] Shift #{shift.shift_number} kas fisik dikoreksi: {old_actual} -> {new_actual} oleh {current_user.username}")

    return {
        "success": True,
        "message": f"Hitungan fisik kas laci Shift #{shift.shift_number} berhasil diperbarui menjadi Rp {float(new_actual):,.2f}.",
        "shift_id": shift.id,
        "shift_number": shift.shift_number,
        "expected_cash_end": float(expected_cash),
        "actual_cash_counted": float(new_actual),
        "discrepancy_amount": float(new_discrepancy)
    }


@router.get("/{shift_id}/x-report")
def get_x_report(
    shift_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    shift = db.query(ShiftLog).options(
        joinedload(ShiftLog.store),
        joinedload(ShiftLog.user)
    ).filter(ShiftLog.id == shift_id).first()
    if not shift:
        raise HTTPException(status_code=404, detail="Data shift tidak ditemukan")

    enforce_store_access(current_user, shift.store_id)
    user_perms = get_user_permissions(current_user)
    is_authorized = bool(
        shift.user_id == current_user.id
        or _is_admin_or_supervisor(current_user)
        or "period_archive" in user_perms
    )
    if not is_authorized:
        raise HTTPException(status_code=403, detail="Akses ditolak: Anda hanya dapat melihat X-Report shift milik Anda sendiri!")

    if shift.status == ShiftStatusEnum.OPEN or (not shift.total_cash_sales and not shift.total_qris_sales):
        live_sales = recalculate_shift_sales(db, shift, persist=False)
    else:
        live_sales = {
            "cash": to_decimal(shift.total_cash_sales or 0),
            "qris": to_decimal(shift.total_qris_sales or 0),
            "debit": to_decimal(shift.total_debit_sales or 0),
            "credit": to_decimal(shift.total_credit_sales or 0),
            "point": to_decimal(getattr(shift, "total_point_sales", 0) or 0),
        }

    aggs = _get_shift_cash_aggregates(db, shift.id)
    cash_drops = aggs["cash_drops"]
    expenses = aggs["expenses"]
    float_adds = aggs["float_adds"]
    other_incomes = aggs["other_incomes"]

    fin_metrics = _get_shift_financial_metrics(db, shift, live_sales=live_sales)
    if not can_view_cost(current_user):
        for _k in ("total_cogs", "gross_margin", "gross_margin_pct", "net_margin", "net_margin_pct"):
            fin_metrics[_k] = None

    c_sales = _safe_float(live_sales["cash"])
    q_sales = _safe_float(live_sales["qris"])
    d_sales = _safe_float(live_sales["debit"])
    cr_sales = _safe_float(live_sales["credit"])
    pt_sales = _safe_float(live_sales["point"])

    if shift.expected_cash_end is not None and shift.status == ShiftStatusEnum.CLOSED:
        expected_cash_drawer = _safe_float(shift.expected_cash_end)
    else:
        init_f = Decimal(str(shift.initial_cash_float or 0))
        c_sales_dec = live_sales["cash"]
        expected_cash_drawer = float(init_f + c_sales_dec + float_adds + other_incomes - cash_drops - expenses)

    return {
        "shift_id": shift.id,
        "shift_number": shift.shift_number,
        "register_no": shift.register_no,
        "cashier_name": shift.user.full_name if shift.user else "-",
        "store_name": shift.store.name if shift.store else "-",
        "start_time": shift.start_time.strftime("%Y-%m-%d %H:%M:%S") if shift.start_time else "-",
        "end_time": shift.end_time.strftime("%Y-%m-%d %H:%M:%S") if shift.end_time else "Masih Terbuka",
        "status": shift.status.value,
        "initial_float": _safe_float(shift.initial_cash_float),
        "float_adds": _safe_float(float_adds),
        "total_cash_sales": c_sales,
        "total_qris_sales": q_sales,
        "total_debit_sales": d_sales,
        "total_credit_sales": cr_sales,
        "total_point_sales": pt_sales,
        "grand_total_sales": c_sales + q_sales + d_sales + cr_sales + pt_sales,
        "cash_drops": _safe_float(cash_drops),
        "paid_outs": _safe_float(expenses),
        "expenses": _safe_float(expenses),
        "other_incomes": _safe_float(other_incomes),
        "expected_cash_in_drawer": expected_cash_drawer,
        "actual_cash_counted": _safe_float(shift.actual_cash_counted),
        "discrepancy": _safe_float(shift.discrepancy_amount),
        "discrepancy_note": shift.discrepancy_note,
        "is_auto_closed": bool(shift.is_auto_closed),
        "is_reconciled": bool(shift.is_reconciled),
        "reconciled_by": shift.reconciled_by,
        "reconciled_at": shift.reconciled_at.strftime("%Y-%m-%d %H:%M:%S") if shift.reconciled_at else None,
        "reconciliation_note": shift.reconciliation_note or "",
        **fin_metrics
    }


@router.get("/{shift_id}")
def get_shift_detail(
    shift_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Mengambil rincian detail dan kalkulasi agregat kas laci untuk suatu shift tertentu."""
    shift = (
        db.query(ShiftLog)
        .options(
            joinedload(ShiftLog.store),
            joinedload(ShiftLog.user),
        )
        .filter(ShiftLog.id == shift_id)
        .first()
    )
    if not shift:
        raise HTTPException(status_code=404, detail="Data shift tidak ditemukan")

    enforce_store_access(current_user, shift.store_id)
    is_admin_or_sup = _is_admin_or_supervisor(current_user)
    if shift.user_id != current_user.id and not is_admin_or_sup:
        raise HTTPException(status_code=403, detail="Akses ditolak: Anda hanya dapat melihat rincian shift milik Anda sendiri!")

    if shift.status == ShiftStatusEnum.OPEN or (not shift.total_cash_sales and not shift.total_qris_sales):
        live_sales = recalculate_shift_sales(db, shift, persist=False)
    else:
        live_sales = {
            "cash": to_decimal(shift.total_cash_sales or 0),
            "qris": to_decimal(shift.total_qris_sales or 0),
            "debit": to_decimal(shift.total_debit_sales or 0),
            "credit": to_decimal(shift.total_credit_sales or 0),
            "point": to_decimal(getattr(shift, "total_point_sales", 0) or 0),
        }

    aggs = _get_shift_cash_aggregates(db, shift.id)
    cash_drops = aggs["cash_drops"]
    expenses = aggs["expenses"]
    float_adds = aggs["float_adds"]
    other_incomes = aggs["other_incomes"]

    total_trx = db.query(func.count(Transaction.id)).filter(
        Transaction.shift_id == shift.id,
        or_(Transaction.status.is_(None), Transaction.status != "VOID")
    ).scalar() or 0

    init_float = Decimal(str(shift.initial_cash_float or 0))
    cash_sales = live_sales["cash"]
    q_sales = live_sales["qris"]
    d_sales = live_sales["debit"]
    cr_sales = live_sales["credit"]
    pt_sales = live_sales["point"]

    if shift.expected_cash_end is not None and shift.status == ShiftStatusEnum.CLOSED:
        expected_cash_val = float(shift.expected_cash_end)
    else:
        expected_cash_val = float(init_float + cash_sales + float_adds + other_incomes - cash_drops - expenses)

    today_dt = get_today_wib()
    shift_start_dt = shift.start_time.date() if shift.start_time else today_dt
    is_cross_day = bool(shift_start_dt != today_dt)
    days_open = max(0, (today_dt - shift_start_dt).days) if shift.status == ShiftStatusEnum.OPEN else 0

    return {
        "id": shift.id,
        "shift_number": shift.shift_number,
        "register_no": shift.register_no,
        "store_id": shift.store_id,
        "store_name": shift.store.name if shift.store else "-",
        "user_id": shift.user_id,
        "cashier_name": shift.user.full_name if shift.user else "-",
        "cashier_username": shift.user.username if shift.user else "-",
        "start_time": shift.start_time.strftime("%Y-%m-%d %H:%M:%S") if shift.start_time else "-",
        "start_date": shift_start_dt.strftime("%Y-%m-%d"),
        "end_time": shift.end_time.strftime("%Y-%m-%d %H:%M:%S") if shift.end_time else "-",
        "status": shift.status.value,
        "is_cross_day": is_cross_day,
        "days_open": days_open,
        "total_transactions": total_trx,
        "initial_float": float(init_float),
        "initial_cash_float": float(init_float),
        "total_cash_sales": float(cash_sales),
        "total_qris_sales": float(q_sales),
        "total_debit_sales": float(d_sales),
        "total_credit_sales": float(cr_sales),
        "total_point_sales": float(pt_sales),
        "grand_total_sales": float(cash_sales + q_sales + d_sales + cr_sales + pt_sales),
        "cash_drops": float(cash_drops),
        "expenses": float(expenses),
        "paid_outs": float(expenses),
        "float_adds": float(float_adds),
        "other_incomes": float(other_incomes),
        "expected_cash_drawer": expected_cash_val,
        "expected_cash_in_drawer": expected_cash_val,
        "expected_cash_end": float(shift.expected_cash_end) if shift.expected_cash_end is not None else expected_cash_val,
        "actual_cash_counted": _safe_float(shift.actual_cash_counted),
        "discrepancy": _safe_float(shift.discrepancy_amount),
        "discrepancy_note": shift.discrepancy_note or "",
        "is_auto_closed": bool(shift.is_auto_closed),
        "is_reconciled": bool(shift.is_reconciled),
        "reconciled_by": shift.reconciled_by,
        "reconciled_at": shift.reconciled_at.strftime("%Y-%m-%d %H:%M:%S") if shift.reconciled_at else None,
        "reconciliation_note": shift.reconciliation_note or ""
    }

@router.get("")
def list_shifts(
    store_id: Optional[int] = None,
    status: Optional[str] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    limit: int = 500,
    current_user: User = Depends(require_permission(["shift_open", "shift_close", "eod_z_report", "period_archive"])),
    db: Session = Depends(get_db)
):
    store_id = resolve_scoped_store_id(current_user, store_id)
    query = db.query(ShiftLog).options(
        joinedload(ShiftLog.store),
        joinedload(ShiftLog.user),
    )
    if not _is_admin_or_supervisor(current_user) and "period_archive" not in get_user_permissions(current_user):
        query = query.filter(ShiftLog.user_id == current_user.id)
    if store_id:
        query = query.filter(ShiftLog.store_id == store_id)
    if status and status.strip():
        status_clean = status.strip().upper()
        if hasattr(ShiftStatusEnum, status_clean):
            query = query.filter(ShiftLog.status == ShiftStatusEnum[status_clean])
    if start_date and start_date.strip():
        s_str = start_date.strip()
        try:
            s_dt = datetime.strptime(s_str, "%Y-%m-%d").date()
            query = query.filter(ShiftLog.start_time >= datetime.combine(s_dt, time.min))
        except ValueError:
            query = query.filter(func.date(ShiftLog.start_time) >= s_str)
    if end_date and end_date.strip():
        e_str = end_date.strip()
        try:
            e_dt = datetime.strptime(e_str, "%Y-%m-%d").date()
            query = query.filter(ShiftLog.start_time <= datetime.combine(e_dt, time.max))
        except ValueError:
            query = query.filter(func.date(ShiftLog.start_time) <= e_str)
    
    shifts = query.order_by(ShiftLog.id.desc()).limit(limit).all()
    shift_ids = [s.id for s in shifts]
    trx_counts = {}
    if shift_ids:
        counts = db.query(
            Transaction.shift_id,
            func.count(Transaction.id)
        ).filter(
            Transaction.shift_id.in_(shift_ids),
            Transaction.status != "VOID"
        ).group_by(Transaction.shift_id).all()
        trx_counts = {sid: cnt for sid, cnt in counts}
    recalc_targets = [
        s for s in shifts
        if s.status == ShiftStatusEnum.OPEN or (
            not s.total_cash_sales and not s.total_qris_sales
            and not s.total_debit_sales and not s.total_credit_sales
            and not getattr(s, "total_point_sales", 0)
        )
    ]
    live_totals_by_shift = {}
    if recalc_targets:
        recalc_ids = [s.id for s in recalc_targets]
        has_trx_sids = set(trx_counts.keys())
        for sid in recalc_ids:
            live_totals_by_shift[sid] = {"CASH": ZERO_MONEY, "QRIS": ZERO_MONEY, "DEBIT": ZERO_MONEY, "CREDIT": ZERO_MONEY, "POINT": ZERO_MONEY}

        non_split_rows = db.query(
            Transaction.shift_id,
            Transaction.payment_method,
            func.coalesce(func.sum(Transaction.grand_total), 0),
        ).filter(
            Transaction.shift_id.in_(recalc_ids),
            Transaction.status != "VOID",
            Transaction.payment_method != PaymentMethodEnum.SPLIT,
        ).group_by(Transaction.shift_id, Transaction.payment_method).all()
        for sid, pm, amt in non_split_rows:
            pm_str = getattr(pm, "value", str(pm or "")).upper()
            if sid in live_totals_by_shift and pm_str in live_totals_by_shift[sid]:
                live_totals_by_shift[sid][pm_str] += to_decimal(amt or 0)

        split_rows = db.query(
            Transaction.shift_id,
            TransactionPayment.payment_method,
            func.coalesce(func.sum(TransactionPayment.amount), 0),
        ).join(Transaction, Transaction.id == TransactionPayment.transaction_id).filter(
            Transaction.shift_id.in_(recalc_ids),
            Transaction.status != "VOID",
            Transaction.payment_method == PaymentMethodEnum.SPLIT,
        ).group_by(Transaction.shift_id, TransactionPayment.payment_method).all()
        for sid, pm, amt in split_rows:
            pm_str = getattr(pm, "value", str(pm or "")).upper()
            if sid in live_totals_by_shift and pm_str in live_totals_by_shift[sid]:
                live_totals_by_shift[sid][pm_str] += to_decimal(amt or 0)

        pair_keys = {(s.store_id, s.user_id) for s in recalc_targets}
        min_start = min((s.start_time for s in recalc_targets if s.start_time), default=None)
        ret_filters = [
            SalesReturn.status != "CANCELLED",
            or_(
                SalesReturn.shift_id.in_(recalc_ids),
                and_(
                    SalesReturn.shift_id.is_(None),
                    SalesReturn.store_id.in_([pk[0] for pk in pair_keys]),
                    SalesReturn.user_id.in_([pk[1] for pk in pair_keys]),
                ),
            ),
        ]
        ret_q = db.query(SalesReturn).filter(*ret_filters)
        if min_start is not None:
            ret_q = ret_q.filter(or_(SalesReturn.shift_id.in_(recalc_ids), SalesReturn.created_at >= min_start))
        all_rets = ret_q.all()
        has_ret_sids = set()
        for s in recalc_targets:
            t_map = live_totals_by_shift[s.id]
            for r in all_rets:
                if r.shift_id is not None:
                    if r.shift_id != s.id:
                        continue
                else:
                    if r.store_id != s.store_id or r.user_id != s.user_id:
                        continue
                    if s.start_time and r.created_at and r.created_at < s.start_time:
                        continue
                    if s.end_time and r.created_at and r.created_at > s.end_time:
                        continue
                has_ret_sids.add(s.id)
                m_key = str(r.refund_method or "CASH").upper()
                tot_ret = to_decimal(r.total_amount or 0)
                pt_ret = to_decimal(r.point_refund_amount or 0)
                ar_ret = to_decimal(getattr(r, "ar_refund_amount", 0) or 0)
                if m_key == "POINT" and pt_ret == Decimal("0.00"):
                    pt_ret = tot_ret
                t_map["POINT"] -= pt_ret
                if ar_ret > Decimal("0.00"):
                    t_map["CREDIT"] -= ar_ret
                rem_ret = max(Decimal("0.00"), tot_ret - pt_ret - ar_ret)
                if rem_ret > Decimal("0.00") and m_key in ("CASH", "QRIS", "DEBIT", "CREDIT"):
                    t_map[m_key] -= rem_ret
            if s.id not in has_trx_sids and s.id not in has_ret_sids:
                live_totals_by_shift.pop(s.id, None)

    results = []
    today_dt = get_today_wib()
    for s in shifts:
        t_map = live_totals_by_shift.get(s.id)
        if t_map is not None:
            c_sales = _safe_float(quantize_money(t_map["CASH"]))
            q_sales = _safe_float(quantize_money(t_map["QRIS"]))
            d_sales = _safe_float(quantize_money(t_map["DEBIT"]))
            cr_sales = _safe_float(quantize_money(t_map["CREDIT"]))
            pt_sales = _safe_float(quantize_money(t_map["POINT"]))
        else:
            c_sales = _safe_float(s.total_cash_sales)
            q_sales = _safe_float(s.total_qris_sales)
            d_sales = _safe_float(s.total_debit_sales)
            cr_sales = _safe_float(s.total_credit_sales)
            pt_sales = _safe_float(getattr(s, "total_point_sales", 0))
        s_date = s.start_time.date() if s.start_time else today_dt
        is_cross_day = bool(s_date != today_dt)
        days_open = max(0, (today_dt - s_date).days) if s.status == ShiftStatusEnum.OPEN else 0
        results.append({
            "id": s.id,
            "shift_number": s.shift_number,
            "register_no": s.register_no,
            "store_id": s.store_id,
            "store_name": s.store.name if s.store else "-",
            "user_id": s.user_id,
            "cashier_name": s.user.full_name if s.user else "-",
            "cashier_username": s.user.username if s.user else "-",
            "start_time": s.start_time.strftime("%Y-%m-%d %H:%M:%S") if s.start_time else "-",
            "start_date": s_date.strftime("%Y-%m-%d"),
            "end_time": s.end_time.strftime("%Y-%m-%d %H:%M:%S") if s.end_time else "-",
            "initial_cash_float": _safe_float(s.initial_cash_float),
            "total_transactions": trx_counts.get(s.id, 0),
            "total_trxs": trx_counts.get(s.id, 0),
            "total_cash_sales": c_sales,
            "total_point_sales": pt_sales,
            "grand_total_sales": c_sales + q_sales + d_sales + cr_sales + pt_sales,
            "discrepancy": _safe_float(s.discrepancy_amount),
            "status": s.status.value,
            "is_cross_day": is_cross_day,
            "days_open": days_open,
            "is_auto_closed": bool(s.is_auto_closed),
            "is_reconciled": bool(s.is_reconciled),
            "reconciled_by": s.reconciled_by,
            "reconciled_at": s.reconciled_at.strftime("%Y-%m-%d %H:%M:%S") if s.reconciled_at else None,
            "reconciliation_note": s.reconciliation_note or ""
        })
    return results
