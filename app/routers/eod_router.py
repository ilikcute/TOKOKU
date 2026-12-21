import logging
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from sqlalchemy.orm import Session, joinedload
from sqlalchemy import func, case, and_, or_
from typing import List, Optional
from datetime import datetime, date, time, timedelta

logger = logging.getLogger("tokoku.eod")

from decimal import Decimal
from app.database import get_db, SessionLocal
from app.models import (
    DailyClosing,
    MonthlyClosing,
    ShiftLog,
    Transaction,
    TransactionPayment,
    PaymentMethodEnum,
    ShiftStatusEnum,
    ClosingStatusEnum,
    User,
    WarehouseStore,
    MonthlyStockBalance,
    DailyStockBalance,
    CashMovement,
    CashMovementEnum,
    TransactionDetail,
    SalesReturn,
    Product,
    SalesReturnDetail,
    JournalEntry,
    JournalSourceTypeEnum,
)
from app.schemas import CloseTheDaySchema, CloseTheMonthSchema, ReopenTheDaySchema, ReopenTheMonthSchema
from app.auth import get_current_user, require_permission, enforce_store_access, resolve_scoped_store_id, has_permission
from app.services.journal_service import post_eod_batch, post_eom_closing, AP_AR_CASH_CATEGORIES, ex_tax_line_revenue_expr
from app.utils.timezone import get_today_wib, get_now_wib_naive
from app.utils.money import to_decimal, quantize_money, ZERO_MONEY

router = APIRouter(prefix="/api/eod", tags=["End of Day (EOD), End of Month (EOM) & Closing Center"])

def _is_admin_actor(user: User) -> bool:
    return (getattr(getattr(user, "role", None), "name", None) or "").lower() == "admin" or has_permission(user, "*")


def _run_eod_post_commit_tasks(store_id: int, target_date: date, closing_no: str, je_id: Optional[int]) -> None:
    """Jalankan snapshot stok harian & arsip XLSX di background agar respons HTTP Tutup Hari instan."""
    bg_db = SessionLocal()
    try:
        try:
            from app.services.inventory_ledger_service import generate_daily_stock_snapshot
            generate_daily_stock_snapshot(bg_db, store_id, target_date)
            bg_db.commit()
            logger.info(f"[EOD] Stock snapshot harian untuk {closing_no} pada toko #{store_id} berhasil.")
        except Exception as snap_err:
            bg_db.rollback()
            logger.error(
                f"[EOD] Stock snapshot gagal (background) untuk {closing_no} pada toko #{store_id}: {snap_err}",
                exc_info=True
            )
        try:
            from app.services.journal_service import export_eod_journal_archive
            arch_path = export_eod_journal_archive(bg_db, store_id=store_id, closing_date=target_date, journal_entry_id=je_id)
            if arch_path:
                logger.info(f"[EOD] Arsip fisik jurnal harian XLSX tersimpan: {arch_path}")
        except Exception as arch_err:
            logger.error(f"[EOD] Gagal membuat arsip fisik jurnal XLSX untuk {closing_no}: {arch_err}", exc_info=True)
    finally:
        bg_db.close()


def _get_eod_financial_metrics(
    db: Session,
    store_id: int,
    closing_date: date,
    shift_ids: List[int],
    grand_sales: Decimal,
    total_expenses: Decimal,
    total_other_income: Decimal,
    closed_shifts: Optional[List[ShiftLog]] = None,
    daily_closing_id: Optional[int] = None,
) -> dict:
    if daily_closing_id is not None:
        trx_cond = (Transaction.daily_closing_id == daily_closing_id)
    elif shift_ids:
        trx_cond = Transaction.shift_id.in_(shift_ids)
    else:
        trx_cond = None

    active_cond = or_(Transaction.status.is_(None), Transaction.status != "VOID")
    tot_trxs = db.query(func.count(Transaction.id)).filter(
        trx_cond,
        active_cond,
    ).scalar() or 0 if trx_cond is not None else 0

    agg = db.query(
        func.coalesce(func.sum(TransactionDetail.qty * TransactionDetail.sell_price), 0).label("gross_items"),
        func.coalesce(func.sum(TransactionDetail.discount_amount), 0).label("line_discounts"),
        func.coalesce(func.sum(TransactionDetail.subtotal - ex_tax_line_revenue_expr(TransactionDetail)), 0).label("incl_tax"),
        func.coalesce(func.sum(case(
            (and_(TransactionDetail.line_cost.isnot(None), TransactionDetail.line_cost > 0), TransactionDetail.line_cost),
            else_=(TransactionDetail.qty * func.coalesce(Product.buy_price, 0.0)),
        )), 0).label("tot_cogs"),
    ).join(Transaction, Transaction.id == TransactionDetail.transaction_id)\
     .outerjoin(Product, Product.id == TransactionDetail.product_id)\
     .filter(trx_cond, active_cond).first() if trx_cond is not None else None

    promo_disc = db.query(
        func.coalesce(func.sum(Transaction.discount_promo), 0)
    ).filter(trx_cond, active_cond).scalar() or 0 if trx_cond is not None else 0

    gross_items = to_decimal(agg.gross_items if agg else 0)
    line_discounts = to_decimal(agg.line_discounts if agg else 0)
    promo_discounts = to_decimal(promo_disc)
    # Transaction.discount_promo pada header sudah mencakup akumulasi diskon baris (line_discounts).
    # Gunakan nilai maksimum agar tidak terjadi penghitungan ganda (double-counting) diskon.
    total_discount = max(line_discounts, promo_discounts)
    tot_cogs = to_decimal(agg.tot_cogs if agg else 0)

    # Retur pada hari tersebut (hanya retur yang tidak dibatalkan)
    ret_q = db.query(
        func.coalesce(func.sum(SalesReturn.total_amount), 0)
    ).filter(
        SalesReturn.store_id == store_id,
        SalesReturn.return_date == closing_date,
        SalesReturn.status != "CANCELLED"
    )
    return_amount = to_decimal(ret_q.scalar())

    ret_cogs_q = db.query(
        func.coalesce(func.sum(
            case(
                (SalesReturnDetail.line_cost > 0, SalesReturnDetail.line_cost),
                else_=SalesReturnDetail.return_qty * func.coalesce(Product.buy_price, 0.0)
            )
        ), 0).label("ret_cogs"),
        func.coalesce(func.sum(SalesReturnDetail.subtotal), 0).label("ret_line_subtotal"),
        func.coalesce(func.sum(ex_tax_line_revenue_expr(SalesReturnDetail)), 0).label("ret_ex_tax"),
        func.coalesce(func.sum(SalesReturnDetail.subtotal - ex_tax_line_revenue_expr(SalesReturnDetail)), 0).label("incl_ret_tax"),
    ).join(SalesReturn, SalesReturn.id == SalesReturnDetail.return_id)\
     .outerjoin(Product, Product.id == SalesReturnDetail.product_id)\
     .filter(
         SalesReturn.store_id == store_id,
         SalesReturn.return_date == closing_date,
         SalesReturn.status != "CANCELLED"
     ).first()
    return_cogs = to_decimal(ret_cogs_q.ret_cogs if ret_cogs_q else 0)
    ret_line_subtotal = to_decimal(ret_cogs_q.ret_line_subtotal if ret_cogs_q else 0)
    ret_ex_tax = to_decimal(ret_cogs_q.ret_ex_tax if ret_cogs_q else 0)
    effective_return_for_net = ret_line_subtotal if ret_line_subtotal > ZERO_MONEY else return_amount
    incl_net_tax = max(
        ZERO_MONEY,
        to_decimal(agg.incl_tax if agg else 0) - to_decimal(ret_cogs_q.incl_ret_tax if ret_cogs_q else 0),
    )

    net_cogs = max(ZERO_MONEY, tot_cogs - return_cogs)

    if gross_items == ZERO_MONEY and grand_sales > ZERO_MONEY:
        gross_sales = grand_sales
        net_sales = grand_sales
        total_discount = ZERO_MONEY
        net_sales_ex_tax = max(ZERO_MONEY, net_sales - incl_net_tax)
    else:
        gross_sales = gross_items
        net_sales = max(ZERO_MONEY, gross_sales - total_discount - effective_return_for_net)
        ex_tax_sales = max(ZERO_MONEY, gross_sales - total_discount - to_decimal(agg.incl_tax if agg else 0))
        eff_ret_ex_tax = ret_ex_tax if (ret_ex_tax > ZERO_MONEY or ret_line_subtotal > ZERO_MONEY) else return_amount
        net_sales_ex_tax = max(ZERO_MONEY, ex_tax_sales - eff_ret_ex_tax)

    gross_margin = net_sales_ex_tax - net_cogs
    gross_margin_pct = round(float((gross_margin / net_sales_ex_tax) * Decimal("100.0")), 2) if net_sales_ex_tax > ZERO_MONEY else 0.0

    pnl_expenses = total_expenses
    pnl_other_income = total_other_income
    if shift_ids:
        cm_apar = db.query(
            func.coalesce(func.sum(case(
                (CashMovement.movement_type.in_([CashMovementEnum.EXPENSE, CashMovementEnum.PAID_OUT]), CashMovement.amount),
                else_=0,
            )), 0).label("ap_exp"),
            func.coalesce(func.sum(case(
                (CashMovement.movement_type == CashMovementEnum.OTHER_INCOME, CashMovement.amount),
                else_=0,
            )), 0).label("ar_inc"),
        ).filter(
            CashMovement.shift_id.in_(shift_ids),
            CashMovement.category.in_(AP_AR_CASH_CATEGORIES),
        ).first()
        if cm_apar:
            pnl_expenses = max(ZERO_MONEY, total_expenses - to_decimal(cm_apar.ap_exp or 0))
            pnl_other_income = max(ZERO_MONEY, total_other_income - to_decimal(cm_apar.ar_inc or 0))

    net_margin = gross_margin - pnl_expenses + pnl_other_income
    net_margin_pct = round(float((net_margin / net_sales_ex_tax) * Decimal("100.0")), 2) if net_sales_ex_tax > ZERO_MONEY else 0.0

    effective_apc_sales = grand_sales if grand_sales > ZERO_MONEY else net_sales
    apc = quantize_money(effective_apc_sales / Decimal(str(tot_trxs))) if tot_trxs > 0 else ZERO_MONEY

    # Agregasi per Station / Register POS
    if closed_shifts is None and shift_ids:
        closed_shifts = db.query(ShiftLog).filter(ShiftLog.id.in_(shift_ids)).all()
    elif closed_shifts is None:
        closed_shifts = []

    station_map = {}
    for s in closed_shifts:
        reg = (s.register_no or "POS-01").strip()
        station_map.setdefault(reg, []).append(s)

    # ⚡ Batch aggregate eliminasi N+1 per stasiun
    all_closed_sids = [s.id for s in closed_shifts]
    trx_cnt_map = {}
    stn_agg_map = {}
    if all_closed_sids:
        for sid, cnt in db.query(Transaction.shift_id, func.count(Transaction.id))\
            .filter(Transaction.shift_id.in_(all_closed_sids), Transaction.status != "VOID")\
            .group_by(Transaction.shift_id).all():
            trx_cnt_map[sid] = cnt

        for sid, gross, ex_tax_rev, cogs in db.query(
            Transaction.shift_id,
            func.coalesce(func.sum(TransactionDetail.qty * TransactionDetail.sell_price), 0),
            func.coalesce(func.sum(ex_tax_line_revenue_expr(TransactionDetail)), 0),
            func.coalesce(func.sum(case(
                (and_(TransactionDetail.line_cost.isnot(None), TransactionDetail.line_cost > 0), TransactionDetail.line_cost),
                else_=(TransactionDetail.qty * func.coalesce(Product.buy_price, 0.0)),
            )), 0),
        ).join(Transaction, Transaction.id == TransactionDetail.transaction_id)\
         .outerjoin(Product, Product.id == TransactionDetail.product_id)\
         .filter(Transaction.shift_id.in_(all_closed_sids), Transaction.status != "VOID")\
         .group_by(Transaction.shift_id).all():
            stn_agg_map[sid] = (to_decimal(gross), to_decimal(ex_tax_rev), to_decimal(cogs))

    # Kurangi nilai retur ex-PPN & HPP retur per shift untuk gross margin per stasiun
    stn_ret_map = {}
    if all_closed_sids:
        for r_sid, r_uid, r_dt, r_ex_tax, r_cogs in db.query(
            SalesReturn.shift_id,
            SalesReturn.user_id,
            SalesReturn.created_at,
            func.coalesce(func.sum(ex_tax_line_revenue_expr(SalesReturnDetail)), 0),
            func.coalesce(func.sum(
                case(
                    (SalesReturnDetail.line_cost > 0, SalesReturnDetail.line_cost),
                    else_=SalesReturnDetail.return_qty * func.coalesce(Product.buy_price, 0.0)
                )
            ), 0),
        ).join(SalesReturnDetail, SalesReturn.id == SalesReturnDetail.return_id)\
         .outerjoin(Product, Product.id == SalesReturnDetail.product_id)\
         .filter(
             SalesReturn.store_id == store_id,
             SalesReturn.return_date == closing_date,
             SalesReturn.status != "CANCELLED",
         ).group_by(SalesReturn.id, SalesReturn.shift_id, SalesReturn.user_id, SalesReturn.created_at).all():
            target_sid = r_sid
            if target_sid is None:
                for sh_cand in closed_shifts:
                    if sh_cand.user_id == r_uid and (not sh_cand.start_time or not r_dt or r_dt >= sh_cand.start_time) and (not sh_cand.end_time or not r_dt or r_dt <= sh_cand.end_time):
                        target_sid = sh_cand.id
                        break
            if target_sid is not None:
                prev_ex, prev_c = stn_ret_map.get(target_sid, (ZERO_MONEY, ZERO_MONEY))
                stn_ret_map[target_sid] = (prev_ex + to_decimal(r_ex_tax), prev_c + to_decimal(r_cogs))

    station_breakdown = []
    for reg, s_list in sorted(station_map.items()):
        stn_trx = sum(trx_cnt_map.get(s.id, 0) for s in s_list)
        stn_cash = sum(to_decimal(s.total_cash_sales) for s in s_list)
        stn_qris = sum(to_decimal(s.total_qris_sales) for s in s_list)
        stn_debit = sum(to_decimal(s.total_debit_sales) for s in s_list)
        stn_credit = sum(to_decimal(s.total_credit_sales) for s in s_list)
        stn_point = sum(to_decimal(getattr(s, "total_point_sales", 0)) for s in s_list)
        stn_sales = stn_cash + stn_qris + stn_debit + stn_credit + stn_point
        stn_apc = quantize_money(stn_sales / Decimal(str(stn_trx))) if stn_trx > 0 else ZERO_MONEY

        stn_gross = sum(stn_agg_map.get(s.id, (ZERO_MONEY, ZERO_MONEY, ZERO_MONEY))[0] for s in s_list)
        stn_ex_tax = sum(stn_agg_map.get(s.id, (ZERO_MONEY, ZERO_MONEY, ZERO_MONEY))[1] for s in s_list)
        stn_cogs = sum(stn_agg_map.get(s.id, (ZERO_MONEY, ZERO_MONEY, ZERO_MONEY))[2] for s in s_list)
        stn_ret_ex = sum(stn_ret_map.get(s.id, (ZERO_MONEY, ZERO_MONEY))[0] for s in s_list)
        stn_ret_cogs = sum(stn_ret_map.get(s.id, (ZERO_MONEY, ZERO_MONEY))[1] for s in s_list)
        stn_net_ex = max(ZERO_MONEY, stn_ex_tax - stn_ret_ex)
        stn_net_cogs = max(ZERO_MONEY, stn_cogs - stn_ret_cogs)
        effective_stn_gross = stn_gross if stn_gross > ZERO_MONEY else stn_sales
        eff_rev_for_gm = stn_net_ex if (stn_ex_tax > ZERO_MONEY or stn_gross > ZERO_MONEY) else stn_sales
        stn_gm = eff_rev_for_gm - stn_net_cogs
        stn_gm_pct = round(float((stn_gm / eff_rev_for_gm) * Decimal("100.0")), 2) if eff_rev_for_gm > ZERO_MONEY else 0.0

        station_breakdown.append({
            "register_no": reg,
            "total_shifts": len(s_list),
            "total_transactions": stn_trx,
            "total_sales": float(quantize_money(stn_sales)),
            "total_cash": float(quantize_money(stn_cash)),
            "total_non_cash": float(quantize_money(stn_qris + stn_debit + stn_credit + stn_point)),
            "total_point": float(quantize_money(stn_point)),
            "total_gross_sales": float(quantize_money(effective_stn_gross)),
            "total_cogs": float(quantize_money(stn_net_cogs)),
            "gross_margin": float(quantize_money(stn_gm)),
            "gross_margin_pct": stn_gm_pct,
            "apc": float(quantize_money(stn_apc))
        })

    return {
        "total_gross_sales": float(quantize_money(gross_sales)),
        "total_discount": float(quantize_money(total_discount)),
        "total_net_sales": float(quantize_money(net_sales)),
        "total_cogs": float(quantize_money(net_cogs)),
        "gross_margin": float(quantize_money(gross_margin)),
        "gross_margin_pct": gross_margin_pct,
        "net_margin": float(quantize_money(net_margin)),
        "net_margin_pct": net_margin_pct,
        "apc": float(quantize_money(apc)),
        "station_breakdown": station_breakdown,
        "per_station": station_breakdown,
    }

@router.post("/close-day")
def close_the_day(
    payload: CloseTheDaySchema,
    background_tasks: BackgroundTasks = None,
    current_user: User = Depends(require_permission("eod_z_report")),
    db: Session = Depends(get_db)
):
    enforce_store_access(current_user, payload.store_id)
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

    # ⚡ AUDIT-EOM-003: Cek apakah bulan dari tanggal ini sudah pernah di-close permanen (EOM LOCKED)
    from app.services.journal_service import is_period_locked
    if is_period_locked(db, payload.store_id, target_date.year, target_date.month):
        db.rollback()
        raise HTTPException(
            status_code=400,
            detail=f"Tutup Hari (EOD) untuk tanggal {payload.closing_date} DITOLAK! Periode bulan {target_date.year}-{target_date.month:02d} di toko ini sudah ditutup buku permanen (EOM LOCKED)."
        )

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
    s_min = datetime.combine(target_date, time.min)
    s_next = datetime.combine(target_date + timedelta(days=1), time.min)
    all_shifts = db.query(ShiftLog).filter(
        ShiftLog.store_id == payload.store_id,
        ShiftLog.start_time >= s_min,
        ShiftLog.start_time < s_next
    ).with_for_update().all()

    open_shifts = [s for s in all_shifts if s.status == ShiftStatusEnum.OPEN]

    # ⚡ SEC-EOD: Shift kasir yang masih OPEN pada tanggal target DITOLAK KERAS!
    # Mencegah celah manipulasi kas laci. Seluruh shift wajib ditutup manual dengan penghitungan fisik kasir (X-Report).
    if open_shifts:
        db.rollback()
        shift_lines = []
        for s in open_shifts:
            kasir = s.user.full_name if (s.user and s.user.full_name) else (s.user.username if s.user else "Kasir")
            shift_lines.append(f"• Shift #{s.shift_number} ({s.register_no or 'POS'}) - Kasir: {kasir}")
        shifts_summary = "\n".join(shift_lines)
        raise HTTPException(
            status_code=400,
            detail=(
                f"Tutup Hari (EOD) untuk tanggal {payload.closing_date} DITOLAK!\n\n"
                f"Ditemukan {len(open_shifts)} sesi shift yang masih berstatus TERBUKA (OPEN):\n"
                f"{shifts_summary}\n\n"
                f"Demi mencegah kecurangan dan memastikan keabsahan fisik uang kas laci, "
                f"seluruh shift pada tanggal tersebut WAJIB ditutup secara manual melalui menu Tutup Shift (X-Report) "
                f"dengan menghitung fisik uang di laci kasir terlebih dahulu."
            )
        )

    # ⚡ SEC-EOD-002: Shift kasir yang AUTO-CLOSED lintas hari dan BELUM direkonsiliasi DITOLAK KERAS!
    unreconciled_shifts = [
        s for s in all_shifts
        if bool(s.is_auto_closed) and not bool(s.is_reconciled)
    ]
    if unreconciled_shifts:
        db.rollback()
        shift_lines = []
        for s in unreconciled_shifts:
            kasir = s.user.full_name if (s.user and s.user.full_name) else (s.user.username if s.user else "Kasir")
            shift_lines.append(f"• Shift #{s.shift_number} ({s.register_no or 'POS'}) - Kasir: {kasir}")
        shifts_summary = "\n".join(shift_lines)
        raise HTTPException(
            status_code=400,
            detail=(
                f"Tutup Hari (EOD) untuk tanggal {payload.closing_date} DITOLAK!\n\n"
                f"Ditemukan {len(unreconciled_shifts)} sesi shift yang ditutup otomatis oleh sistem (Auto-Closed) "
                f"dan BELUM direkonsiliasi fisik uang kasnya oleh Supervisor:\n"
                f"{shifts_summary}\n\n"
                f"Demi mencegah celah menutupi kehilangan/kelebihan kas laci, "
                f"seluruh shift auto-closed pada tanggal tersebut WAJIB direkonsiliasi terlebih dahulu "
                f"oleh Supervisor melalui menu Rekonsiliasi Shift sebelum Tutup Hari (EOD) dapat diproses."
            )
        )

    closed_shifts = [s for s in all_shifts if s.status in (ShiftStatusEnum.CLOSED, ShiftStatusEnum.VERIFIED)]
    shiftless_trxs = db.query(Transaction).options(joinedload(Transaction.payments)).filter(
        Transaction.store_id == payload.store_id,
        Transaction.daily_closing_id.is_(None),
        Transaction.shift_id.is_(None),
        Transaction.created_at >= s_min,
        Transaction.created_at < s_next,
        or_(Transaction.status.is_(None), Transaction.status != "VOID"),
    ).all()
    if not closed_shifts and not shiftless_trxs:
        db.rollback()
        raise HTTPException(
            status_code=400,
            detail=f"Tidak ditemukan sesi shift yang telah ditutup pada tanggal {payload.closing_date} untuk dikonsolidasi."
        )

    from decimal import Decimal
    total_shifts_count = len(closed_shifts)
    shift_ids = [s.id for s in closed_shifts]

    # ⚡ PERBAIKAN: Sinkronkan akumulasi penjualan pada shift_logs dari transaksi jika belum terisi / nol
    from app.routers.shift_router import recalculate_shift_sales
    for s in closed_shifts:
        s_sales = (
            Decimal(str(s.total_cash_sales or 0)) +
            Decimal(str(s.total_qris_sales or 0)) +
            Decimal(str(s.total_debit_sales or 0)) +
            Decimal(str(s.total_credit_sales or 0)) +
            Decimal(str(getattr(s, "total_point_sales", 0) or 0))
        )
        if s_sales == Decimal("0"):
            recalculate_shift_sales(db, s)
            if s.actual_cash_counted is None:
                s.expected_cash_end = quantize_money(to_decimal(s.initial_cash_float or 0) + to_decimal(s.total_cash_sales or 0))
                s.actual_cash_counted = s.expected_cash_end
                s.discrepancy_amount = Decimal("0.00")
            db.flush()

    # ⚡ CONSOLIDATION: Shift-based + transaksi tanpa shift pada tanggal target
    total_cash = sum((Decimal(str(s.total_cash_sales or 0)) for s in closed_shifts), Decimal("0"))
    total_qris = sum((Decimal(str(s.total_qris_sales or 0)) for s in closed_shifts), Decimal("0"))
    total_debit = sum((Decimal(str(s.total_debit_sales or 0)) for s in closed_shifts), Decimal("0"))
    total_credit = sum((Decimal(str(s.total_credit_sales or 0)) for s in closed_shifts), Decimal("0"))
    total_point = sum((Decimal(str(getattr(s, "total_point_sales", 0) or 0)) for s in closed_shifts), Decimal("0"))
    total_cash_float = sum((Decimal(str(s.initial_cash_float or 0)) for s in closed_shifts), Decimal("0"))
    total_discrepancy = sum((Decimal(str(s.discrepancy_amount or 0)) for s in closed_shifts), Decimal("0"))

    for st_trx in shiftless_trxs:
        g_val = to_decimal(st_trx.grand_total or 0)
        pm = st_trx.payment_method
        st_pays = getattr(st_trx, "payments", None) or []
        if pm == PaymentMethodEnum.SPLIT and st_pays:
            alloc = Decimal("0")
            for sp in st_pays:
                sp_a = to_decimal(sp.amount or 0)
                alloc += sp_a
                if sp.payment_method == PaymentMethodEnum.QRIS:
                    total_qris += sp_a
                elif sp.payment_method == PaymentMethodEnum.DEBIT:
                    total_debit += sp_a
                elif sp.payment_method == PaymentMethodEnum.CREDIT:
                    total_credit += sp_a
                elif sp.payment_method == PaymentMethodEnum.POINT:
                    total_point += sp_a
                else:
                    total_cash += sp_a
            if alloc != g_val:
                total_cash += (g_val - alloc)
        elif pm == PaymentMethodEnum.QRIS:
            total_qris += g_val
        elif pm == PaymentMethodEnum.DEBIT:
            total_debit += g_val
        elif pm == PaymentMethodEnum.CREDIT:
            total_credit += g_val
        elif pm == PaymentMethodEnum.POINT:
            total_point += g_val
        else:
            total_cash += g_val

    grand_sales = total_cash + total_qris + total_debit + total_credit + total_point

    if shift_ids:
        aggr = db.query(
            func.coalesce(func.sum(case(
                (CashMovement.movement_type == CashMovementEnum.OTHER_INCOME, CashMovement.amount), else_=0
            )), 0).label("total_other_income"),
            func.coalesce(func.sum(case(
                (CashMovement.movement_type.in_([CashMovementEnum.PAID_OUT, CashMovementEnum.EXPENSE]),
                 CashMovement.amount), else_=0
            )), 0).label("total_expenses"),
            func.coalesce(func.sum(case(
                (CashMovement.movement_type == CashMovementEnum.CASH_DROP, CashMovement.amount), else_=0
            )), 0).label("total_cash_drops"),
            func.coalesce(func.sum(case(
                (CashMovement.movement_type == CashMovementEnum.FLOAT_ADD, CashMovement.amount), else_=0
            )), 0).label("total_float_adds"),
        ).filter(CashMovement.shift_id.in_(shift_ids)).first()
        total_other_income = Decimal(str(aggr.total_other_income if aggr else 0))
        total_expenses = Decimal(str(aggr.total_expenses if aggr else 0))
        total_cash_drops = Decimal(str(aggr.total_cash_drops if aggr else 0))
        total_float_adds = Decimal(str(aggr.total_float_adds if aggr else 0))
    else:
        total_other_income = Decimal("0")
        total_expenses = Decimal("0")
        total_cash_drops = Decimal("0")
        total_float_adds = Decimal("0")

    shiftless_ids = [t.id for t in shiftless_trxs]
    if shift_ids and shiftless_ids:
        scope_trx_filter = or_(Transaction.shift_id.in_(shift_ids), Transaction.id.in_(shiftless_ids))
    elif shift_ids:
        scope_trx_filter = Transaction.shift_id.in_(shift_ids)
    else:
        scope_trx_filter = Transaction.id.in_(shiftless_ids)

    active_trx_filter = or_(Transaction.status.is_(None), Transaction.status != "VOID")
    total_trxs = db.query(func.count(Transaction.id)).filter(
        scope_trx_filter,
        active_trx_filter
    ).scalar() or 0

    tax_aggr = db.query(
        func.coalesce(func.sum(Transaction.tax), 0).label("tax"),
        func.coalesce(func.sum(Transaction.dpp), 0).label("dpp"),
    ).filter(scope_trx_filter, active_trx_filter).first()
    total_tax_gross = Decimal(str(tax_aggr.tax if tax_aggr else 0))
    total_dpp = Decimal(str(tax_aggr.dpp if tax_aggr else 0))

    net_aggr = db.query(
        func.coalesce(func.sum(case(
            (TransactionDetail.is_taxable == True, TransactionDetail.subtotal), else_=0  # noqa: E712
        )), 0).label("net_kena"),
        func.coalesce(func.sum(case(
            (TransactionDetail.is_taxable == False, TransactionDetail.subtotal), else_=0  # noqa: E712
        )), 0).label("net_bebas"),
    ).join(Transaction, Transaction.id == TransactionDetail.transaction_id)\
     .filter(scope_trx_filter, active_trx_filter).first()
    total_taxable_net_sales = Decimal(str(net_aggr.net_kena if net_aggr else 0))
    total_non_taxable_sales = Decimal(str(net_aggr.net_bebas if net_aggr else 0))

    total_return_tax = Decimal(str(
        db.query(func.coalesce(func.sum(SalesReturn.tax_amount), 0))
        .filter(
            SalesReturn.store_id == payload.store_id,
            SalesReturn.return_date == target_date,
            SalesReturn.status != "CANCELLED"
        )
        .scalar() or 0
    ))
    total_tax = total_tax_gross - total_return_tax
    if total_tax < Decimal("0"):
        total_tax = Decimal("0.00")

    closing_no = f"Z-EOD-{payload.store_id}-{target_date.strftime('%Y%m%d')}"

    from sqlalchemy.exc import IntegrityError
    je_id = None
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
            total_point=float(total_point),
            total_cash_float=float(total_cash_float),
            total_other_income=float(total_other_income),
            total_expenses=float(total_expenses),
            total_cash_drops=float(total_cash_drops),
            total_float_adds=float(total_float_adds),
            total_discrepancy=float(total_discrepancy),
            total_dpp=float(total_dpp),
            total_tax=float(total_tax),
            total_taxable_net_sales=float(total_taxable_net_sales),
            total_non_taxable_sales=float(total_non_taxable_sales),
            closed_by=current_user.id,
            status=ClosingStatusEnum.LOCKED,
            notes=payload.notes
        )
        db.add(new_closing)
        db.flush()

        # Link transaksi ke daily_closing_id (Data Locking: shift + shiftless)
        if shift_ids:
            db.query(Transaction).filter(Transaction.shift_id.in_(shift_ids)).update(
                {"daily_closing_id": new_closing.id}, synchronize_session=False
            )
        if shiftless_ids:
            db.query(Transaction).filter(Transaction.id.in_(shiftless_ids)).update(
                {"daily_closing_id": new_closing.id}, synchronize_session=False
            )
        new_closing_id = new_closing.id

        # ⚡ GL-001 (Milestone 2): Posting Batch Jurnal Penjualan EOD secara atomik
        try:
            je = post_eod_batch(
                db=db,
                store_id=payload.store_id,
                closing_date=target_date,
                daily_closing_id=new_closing.id,
                user_id=current_user.id
            )
            je_id = getattr(je, "id", None)
        except Exception as je_err:
            logger.error(f"[GL-EOD ERROR] Gagal membuat jurnal batch EOD: {je_err}")
            raise HTTPException(status_code=500, detail=f"Gagal posting jurnal EOD ke General Ledger: {je_err}")

        # Simpan representasi string/primitif sebelum commit agar tidak terpengaruh expire_on_commit
        store_name = store.name if store else "-"
        auto_po_enabled = bool(getattr(store, "auto_draft_po_on_eod", False))
        closed_by_name = current_user.full_name if (current_user and current_user.full_name) else (current_user.username if current_user else "-")
        closing_status_val = new_closing.status.value if hasattr(new_closing.status, "value") else str(new_closing.status or "LOCKED")

        # ⚡ COMMIT TRANSASKI UTAMA DAHULU (closing record + data locking)
        # Stock snapshot dijalankan sebagai operasi terpisah di luar transaksi ini
        # agar client tidak timeout menunggu proses snapshot yang berat.
        db.commit()

    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail=f"Tutup Hari (Close The Day) untuk tanggal {payload.closing_date} di toko ini sudah pernah diproses oleh pengguna lain!"
        )

    # ⚡ CONC-004: Stock snapshot & arsip XLSX dijalankan via FastAPI BackgroundTasks agar HTTP response cepat
    if background_tasks is not None:
        background_tasks.add_task(_run_eod_post_commit_tasks, payload.store_id, target_date, closing_no, je_id)
    else:
        _run_eod_post_commit_tasks(payload.store_id, target_date, closing_no, je_id)

    # Smart ROP Auto Draft PO pasca-EOD (best-effort & idempoten per cabang/supplier/tanggal)
    auto_po_res = {"enabled": auto_po_enabled, "created_count": 0, "xlsx_path": None}
    if auto_po_enabled:
        try:
            from app.services.procurement_rop_service import generate_auto_draft_pos_for_store
            po_gen = generate_auto_draft_pos_for_store(
                db=db,
                store_id=payload.store_id,
                user_id=current_user.id,
                target_date=target_date,
                is_eod=True,
                export_xlsx=True,
            )
            auto_po_res = {
                "enabled": True,
                "window_days": po_gen["window_days"],
                "created_count": po_gen["created_count"],
                "po_numbers": [p["po_no"] for p in po_gen["draft_pos"]],
                "skipped_no_supplier_count": len(po_gen["skipped_no_supplier"]),
                "xlsx_path": po_gen["xlsx_path"],
                "filename": po_gen["filename"],
            }
        except Exception as auto_po_err:
            try:
                db.rollback()
            except Exception:
                pass
            logger.error(f"[EOD] Auto Draft PO ROP gagal (best-effort) untuk {closing_no}: {auto_po_err}", exc_info=True)

    fin_metrics = _get_eod_financial_metrics(
        db=db,
        store_id=payload.store_id,
        closing_date=target_date,
        shift_ids=shift_ids,
        grand_sales=grand_sales,
        total_expenses=total_expenses,
        total_other_income=total_other_income,
        closed_shifts=closed_shifts,
        daily_closing_id=new_closing_id,
    )

    return {
        "message": "Tutup Hari (Close The Day) Berhasil Diselesaikan & Data Dikunci",
        "z_report": {
            "closing_no": closing_no,
            "closing_date": payload.closing_date,
            "store_name": store_name,
            "closed_by": closed_by_name,
            "total_shifts_processed": total_shifts_count,
            "total_transactions": total_trxs,
            "grand_total_sales": float(grand_sales),
            "total_cash": float(total_cash),
            "total_qris": float(total_qris),
            "total_debit": float(total_debit),
            "total_credit": float(total_credit),
            "total_point": float(total_point),
            "total_cash_float": float(total_cash_float),
            "total_other_income": float(total_other_income),
            "total_expenses": float(total_expenses),
            "total_cash_drops": float(total_cash_drops),
            "total_float_adds": float(total_float_adds),
            "total_discrepancy": float(total_discrepancy),
            # ⚡ PPN-001 (FASE 4): pemisahan pajak pada Z-Report
            "total_dpp": float(total_dpp),
            "total_tax": float(total_tax),
            "total_taxable_net_sales": float(total_taxable_net_sales),
            "total_non_taxable_sales": float(total_non_taxable_sales),
            "status": closing_status_val,
            "auto_draft_po": auto_po_res,
            **fin_metrics
        }
    }


@router.post("/reopen-day")
def reopen_the_day(
    payload: ReopenTheDaySchema,
    current_user: User = Depends(require_permission("eod_z_report")),
    db: Session = Depends(get_db)
):
    """
    Membatalkan Tutup Hari (EOD / Z-Report) untuk dilakukan penutupan harian ulang:
    1. Memverifikasi periode bulan belum terkunci EOM (monthly_closing_id IS NULL).
    2. Melepaskan tautan FK transaksi (UPDATE transactions SET daily_closing_id = NULL).
    3. Menghapus posting batch jurnal EOD (EOD_SALES) secara atomik.
    4. Menghapus snapshot persediaan harian (DailyStockBalance).
    5. Menghapus record DailyClosing sehingga Z-Report dapat diproses ulang dengan bersih.
    """
    enforce_store_access(current_user, payload.store_id)
    if not _is_admin_actor(current_user):
        raise HTTPException(status_code=403, detail="Hanya Administrator yang diizinkan membuka kembali Tutup Hari (EOD)!")
    if not (payload.reason or "").strip():
        raise HTTPException(status_code=400, detail="Alasan pembukaan kembali Tutup Hari wajib diisi!")
    try:
        target_date = datetime.strptime(payload.closing_date, "%Y-%m-%d").date()
    except ValueError:
        raise HTTPException(status_code=400, detail="Format tanggal tidak valid! Gunakan format YYYY-MM-DD")

    store = db.query(WarehouseStore).filter(WarehouseStore.id == payload.store_id).with_for_update().first()
    if not store:
        db.rollback()
        raise HTTPException(status_code=404, detail="Data toko / cabang tidak ditemukan!")

    d_closing = db.query(DailyClosing).filter(
        DailyClosing.store_id == payload.store_id,
        DailyClosing.closing_date == target_date
    ).with_for_update().first()

    if not d_closing:
        db.rollback()
        raise HTTPException(
            status_code=404,
            detail=f"Data Tutup Hari (Z-Report) untuk tanggal {payload.closing_date} tidak ditemukan di toko ini!"
        )

    # ⚡ GUARD: Cek apakah periode bulan sudah ditutup buku permanen (EOM)
    from app.services.journal_service import is_period_locked
    if d_closing.monthly_closing_id is not None or is_period_locked(db, payload.store_id, target_date.year, target_date.month):
        db.rollback()
        raise HTTPException(
            status_code=400,
            detail=(
                f"Tutup Hari tanggal {payload.closing_date} ({d_closing.closing_no}) DITOLAK untuk dibuka kembali!\n\n"
                f"Periode bulan {target_date.year}-{target_date.month:02d} di toko ini sudah ditutup buku permanen (EOM LOCKED).\n"
                f"Demi menjaga integritas akuntansi, harap buka kembali Tutup Buku Bulanan (Reopen EOM) periode {target_date.year}-{target_date.month:02d} terlebih dahulu."
            )
        )

    closing_no_saved = d_closing.closing_no
    d_closing_id = d_closing.id

    try:
        # 1. Pelepasan Tautan FK Transaksi (Unlink transactions)
        unlinked_trxs = db.query(Transaction).filter(
            Transaction.daily_closing_id == d_closing_id
        ).update({"daily_closing_id": None}, synchronize_session=False)

        # 2. Hapus Batch Jurnal EOD (General Ledger)
        eod_jes = db.query(JournalEntry).filter(
            (JournalEntry.daily_closing_id == d_closing_id) |
            ((JournalEntry.store_id == payload.store_id) &
             (JournalEntry.source_type == JournalSourceTypeEnum.EOD_SALES) &
             (JournalEntry.source_ref == f"EOD-{payload.store_id}-{target_date.strftime('%Y%m%d')}"))
        ).all()
        for je in eod_jes:
            db.delete(je)

        # 3. Hapus Snapshot Stok Harian (DailyStockBalance)
        db.query(DailyStockBalance).filter(
            DailyStockBalance.store_id == payload.store_id,
            DailyStockBalance.balance_date == target_date
        ).delete(synchronize_session=False)

        # 4. Hapus Record DailyClosing (catat snapshot audit terstruktur sebelum hapus)
        logger.warning(
            "[EOD REOPEN AUDIT] closing_no=%s store_id=%s date=%s net_sales=%s unlinked_trxs=%s deleted_jes=%s user=%s reason=%s",
            closing_no_saved, payload.store_id, target_date, float(getattr(d_closing, "grand_total_sales", 0.0) or 0.0),
            unlinked_trxs, [je.entry_no for je in eod_jes], current_user.username, payload.reason or "-"
        )
        from app.utils.audit import record_audit_log
        record_audit_log(
            db, current_user, "EOD_REOPEN", "daily_closing", closing_no_saved,
            detail=f"date={target_date} unlinked_trxs={unlinked_trxs} reason={payload.reason or '-'}",
            store_id=payload.store_id,
        )
        db.delete(d_closing)

        db.commit()
        logger.info(
            f"[EOD REOPEN] Tutup Hari {closing_no_saved} tanggal {target_date} "
            f"berhasil dibuka kembali oleh {current_user.username}. Reason: {payload.reason or '-'}"
        )
    except Exception as err:
        db.rollback()
        logger.exception(f"[EOD REOPEN ERROR] Gagal membuka kembali Tutup Hari {closing_no_saved}: {err}")
        raise HTTPException(status_code=500, detail=f"Gagal membatalkan Tutup Hari: {err}")

    return {
        "success": True,
        "message": (
            f"Tutup Hari ({closing_no_saved}) untuk tanggal {payload.closing_date} berhasil dibuka kembali. "
            f"Sebanyak {unlinked_trxs} transaksi kini telah di-unlock dan siap untuk ditutup ulang."
        ),
        "closing_no": closing_no_saved,
        "closing_date": payload.closing_date,
        "unlinked_transactions": unlinked_trxs
    }

@router.get("/pending-status")
def get_pending_eod_status(
    store_id: Optional[int] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    Cek proaktif apakah ada hari lampau atau shift kasir yang belum di-Tutup Hari (Pending EOD).
    Mengembalikan daftar tanggal operasional di mana pernah ada shift dibuka (ShiftLog)
    tetapi belum dilakukan rekonsiliasi penutupan harian (DailyClosing).
    """
    today_dt = get_today_wib()
    today_str = today_dt.strftime("%Y-%m-%d")
    scoped_store = resolve_scoped_store_id(current_user, store_id)
    target_store_id = scoped_store or 1

    # 1. Kumpulkan tanggal-tanggal yang sudah ditutup di DailyClosing (CLOSED/LOCKED)
    closed_rows = db.query(DailyClosing.closing_date).filter(
        DailyClosing.store_id == target_store_id,
        DailyClosing.status.in_([ClosingStatusEnum.CLOSED, ClosingStatusEnum.LOCKED])
    ).all()
    closed_dates = {
        r[0].isoformat() if hasattr(r[0], "isoformat") else str(r[0])
        for r in closed_rows if r[0]
    }

    # 2. Agregasi data ShiftLog per tanggal operasional yang belum memiliki DailyClosing CLOSED/LOCKED (via NOT EXISTS)
    closed_shift_exists = db.query(DailyClosing.id).filter(
        DailyClosing.store_id == target_store_id,
        DailyClosing.closing_date == func.date(ShiftLog.start_time),
        DailyClosing.status.in_([ClosingStatusEnum.CLOSED, ClosingStatusEnum.LOCKED]),
    )
    shift_summary = db.query(
        func.date(ShiftLog.start_time).label("op_date"),
        func.count(ShiftLog.id).label("total_shifts"),
        func.sum(case((ShiftLog.status == ShiftStatusEnum.OPEN, 1), else_=0)).label("open_shifts"),
        func.sum(case((ShiftLog.status == ShiftStatusEnum.CLOSED, 1), else_=0)).label("closed_shifts"),
        func.sum(
            func.coalesce(ShiftLog.total_cash_sales, 0) +
            func.coalesce(ShiftLog.total_qris_sales, 0) +
            func.coalesce(ShiftLog.total_debit_sales, 0) +
            func.coalesce(ShiftLog.total_credit_sales, 0) +
            func.coalesce(ShiftLog.total_point_sales, 0)
        ).label("total_sales")
    ).filter(
        ShiftLog.store_id == target_store_id,
        ~closed_shift_exists.exists(),
    ).group_by(func.date(ShiftLog.start_time)).all()

    # 3. Hitung total transaksi dan omset per tanggal operasional untuk store target (hanya transaksi yang belum ditutup EOD)
    trx_counts = db.query(
        func.date(Transaction.created_at).label("trx_date"),
        func.count(Transaction.id).label("total_trxs"),
        func.sum(Transaction.grand_total).label("total_sales")
    ).filter(
        Transaction.store_id == target_store_id,
        Transaction.daily_closing_id.is_(None),
        or_(Transaction.status.is_(None), Transaction.status != "VOID"),
    ).group_by(func.date(Transaction.created_at)).all()

    trx_map = {
        (r.trx_date.isoformat() if hasattr(r.trx_date, "isoformat") else str(r.trx_date)): {
            "count": int(r.total_trxs or 0),
            "sales": float(r.total_sales or 0.0)
        }
        for r in trx_counts if r.trx_date
    }

    # 4. Susun daftar pending_dates (hanya tanggal yang belum ada di closed_dates)
    pending_dates = []
    seen_op_dates = set()
    for row in shift_summary:
        if not row.op_date:
            continue
        op_date_str = row.op_date.isoformat() if hasattr(row.op_date, "isoformat") else str(row.op_date)
        seen_op_dates.add(op_date_str)
        if op_date_str in closed_dates:
            continue

        total_shifts = int(row.total_shifts or 0)
        open_shifts = int(row.open_shifts or 0)
        closed_shifts = int(row.closed_shifts or 0)
        shift_sales = float(row.total_sales or 0.0)
        trx_info = trx_map.get(op_date_str, {})
        total_trxs = trx_info.get("count", 0)
        trx_sales = trx_info.get("sales", 0.0)

        # ⚡ Gunakan omset shift log jika ada, fallback ke omset transaksi langsung jika shift_log belum terekap
        total_sales = shift_sales if shift_sales > 0 else trx_sales

        is_today = (op_date_str == today_str)
        is_past = (op_date_str < today_str)

        if open_shifts > 0:
            status_code = "HAS_OPEN_SHIFTS"
            status_label = f"⚠️ {open_shifts} Shift Masih Terbuka"
        else:
            status_code = "READY"
            status_label = "✅ Siap Tutup Hari"

        pending_dates.append({
            "date": op_date_str,
            "is_today": is_today,
            "is_past": is_past,
            "total_shifts": total_shifts,
            "open_shifts": open_shifts,
            "closed_shifts": closed_shifts,
            "total_transactions": total_trxs,
            "total_sales": total_sales,
            "status_code": status_code,
            "status_label": status_label
        })

    for op_date_str, trx_info in trx_map.items():
        if op_date_str in closed_dates or op_date_str in seen_op_dates:
            continue
        pending_dates.append({
            "date": op_date_str,
            "is_today": (op_date_str == today_str),
            "is_past": (op_date_str < today_str),
            "total_shifts": 0,
            "open_shifts": 0,
            "closed_shifts": 0,
            "total_transactions": trx_info.get("count", 0),
            "total_sales": trx_info.get("sales", 0.0),
            "status_code": "READY",
            "status_label": "✅ Siap Tutup Hari (Transaksi Tanpa Shift)"
        })

    # Urutkan secara kronologis (tanggal terlama di paling atas agar penutupan teratur)
    pending_dates.sort(key=lambda x: x["date"])

    # 5. Cek shift OPEN lampau (< today) untuk indikator stale_shifts
    stale_shifts = db.query(ShiftLog).filter(
        ShiftLog.store_id == target_store_id,
        ShiftLog.status == ShiftStatusEnum.OPEN,
        ShiftLog.start_time < datetime.combine(today_dt, time.min)
    ).all()

    # 6. Cek shift auto-closed yang belum direkonsiliasi oleh supervisor
    unreconciled_stale = db.query(ShiftLog).filter(
        ShiftLog.store_id == target_store_id,
        ShiftLog.is_auto_closed == True,
        ShiftLog.is_reconciled == False
    ).all()

    # Tanggal-tanggal lampau yang belum ditutup (untuk popup login di main_window)
    unclosed_past_dates = [p["date"] for p in pending_dates if p["is_past"]]

    has_pending = bool(pending_dates or stale_shifts or unreconciled_stale)
    if unclosed_past_dates:
        message = f"Ditemukan {len(unclosed_past_dates)} tanggal operasional lampau yang belum Tutup Hari (EOD): {', '.join(unclosed_past_dates[:3])}..."
    elif unreconciled_stale:
        message = f"Ditemukan {len(unreconciled_stale)} sesi shift yang ditutup otomatis dan belum direkonsiliasi oleh Supervisor!"
    elif stale_shifts:
        message = f"Ditemukan {len(stale_shifts)} sesi shift kasir dari hari sebelumnya yang belum ditutup!"
    elif pending_dates:
        message = f"Ditemukan {len(pending_dates)} tanggal operasional aktif yang belum Tutup Hari."
    else:
        message = "Semua penutupan harian (EOD) telah terselesaikan dengan baik."

    return {
        "has_pending_eod": has_pending,
        "stale_shifts_count": len(stale_shifts),
        "unreconciled_shifts_count": len(unreconciled_stale),
        "unclosed_dates": unclosed_past_dates,
        "message": message,
        "pending_dates": pending_dates
    }

@router.get("/pending-dates")
def get_pending_eod_dates(
    store_id: Optional[int] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    Endpoint khusus untuk mengambil list tanggal operasional yang belum dilakukan Tutup Harian.
    """
    status_res = get_pending_eod_status(store_id=store_id, current_user=current_user, db=db)
    return status_res.get("pending_dates", [])

@router.get("/history")
def list_daily_closings(
    store_id: Optional[int] = None,
    limit: int = 365,
    current_user: User = Depends(require_permission(["eod_z_report", "period_archive"])),
    db: Session = Depends(get_db)
):
    store_id = resolve_scoped_store_id(current_user, store_id)
    query = db.query(DailyClosing).options(
        joinedload(DailyClosing.store),
        joinedload(DailyClosing.user)
    )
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
            "total_other_income": float(c.total_other_income or 0.0),
            "total_expenses": float(c.total_expenses or 0.0),
            "total_discrepancy": float(c.total_discrepancy),
            # ⚡ PPN-001 (FASE 4): pajak ikut pada daftar arsip tutup hari
            "total_dpp": float(c.total_dpp or 0.0),
            "total_tax": float(c.total_tax or 0.0),
            "closed_by": c.user.full_name if c.user else "-",
            "status": c.status.value,
            "created_at": c.created_at.strftime("%Y-%m-%d %H:%M:%S")
        })
    return results

@router.get("/{closing_no}")
def get_z_report(
    closing_no: str,
    current_user: User = Depends(require_permission(["eod_z_report", "period_archive"])),
    db: Session = Depends(get_db)
):
    query = db.query(DailyClosing).options(
        joinedload(DailyClosing.store),
        joinedload(DailyClosing.user)
    )
    if closing_no.isdigit():
        c = query.filter((DailyClosing.closing_no == closing_no) | (DailyClosing.id == int(closing_no))).first()
    else:
        c = query.filter(DailyClosing.closing_no == closing_no).first()

    if not c:
        raise HTTPException(status_code=404, detail="Data laporan Z-Report tidak ditemukan")
    enforce_store_access(current_user, c.store_id)

    s_min = datetime.combine(c.closing_date, time.min)
    s_max = datetime.combine(c.closing_date, time.max)
    shift_ids = [s.id for s in db.query(ShiftLog.id).filter(
        ShiftLog.store_id == c.store_id,
        ShiftLog.start_time >= s_min,
        ShiftLog.start_time <= s_max
    ).all()]
    if not shift_ids:
        shift_ids = [t.shift_id for t in db.query(Transaction.shift_id).filter(
            Transaction.daily_closing_id == c.id
        ).distinct().all() if t.shift_id]

    fin_metrics = _get_eod_financial_metrics(
        db=db,
        store_id=c.store_id,
        closing_date=c.closing_date,
        shift_ids=shift_ids,
        grand_sales=to_decimal(c.grand_total_sales),
        total_expenses=to_decimal(c.total_expenses or 0),
        total_other_income=to_decimal(c.total_other_income or 0),
        daily_closing_id=c.id,
    )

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
        "total_point": float(getattr(c, "total_point", 0.0) or 0.0),
        "total_cash_float": float(c.total_cash_float),
        "total_other_income": float(c.total_other_income or 0.0),
        "total_expenses": float(c.total_expenses or 0.0),
        "total_cash_drops": float(c.total_cash_drops or 0.0),
        "total_float_adds": float(c.total_float_adds or 0.0),
        "total_discrepancy": float(c.total_discrepancy),
        # ⚡ PPN-001 (FASE 4): agar cetak ulang Z-Report dari arsip tetap memuat pajak
        "total_dpp": float(c.total_dpp or 0.0),
        "total_tax": float(c.total_tax or 0.0),
        "total_taxable_net_sales": float(c.total_taxable_net_sales or 0.0),
        "total_non_taxable_sales": float(c.total_non_taxable_sales or 0.0),
        "status": c.status.value,
        "notes": c.notes,
        "created_at": c.created_at.strftime("%Y-%m-%d %H:%M:%S"),
        **fin_metrics
    }

# =============================================================================
# CLOSE THE MONTH / END OF MONTH (EOM) ENDPOINTS
# =============================================================================
@router.get("/monthly/preview")
def preview_monthly_closing(
    store_id: int,
    period_year: int,
    period_month: int,
    current_user: User = Depends(require_permission(["eom_closing", "period_archive"])),
    db: Session = Depends(get_db)
):
    """
    ⚡ AUDIT-M4 / S1: Preview dan Sanity-Check Tutup Buku Bulanan (EOM).
    Memberikan rincian komprehensif kepada Admin sebelum mengunci EOM:
    - Jumlah hari kalender vs hari operasional toko
    - Tanggal-tanggal operasional yang belum di-EOD (pending EOD)
    - Tanggal toko libur/tutup tanpa transaksi
    - Estimasi agregat penjualan, transaksi, dan pajak yang akan dikonsolidasi
    """
    import calendar
    from decimal import Decimal

    enforce_store_access(current_user, store_id)
    if not (1 <= period_month <= 12):
        raise HTTPException(status_code=400, detail="Bulan harus berupa angka 1 sampai 12!")

    store = db.query(WarehouseStore).filter(WarehouseStore.id == store_id).first()
    if not store:
        raise HTTPException(status_code=404, detail="Data toko tidak ditemukan!")

    existing = db.query(MonthlyClosing).filter(
        MonthlyClosing.store_id == store_id,
        MonthlyClosing.period_year == period_year,
        MonthlyClosing.period_month == period_month
    ).first()

    _, last_day = calendar.monthrange(period_year, period_month)
    first_date = date(period_year, period_month, 1)
    last_date = date(period_year, period_month, last_day)
    first_dt = datetime.combine(first_date, time.min)
    last_dt = datetime.combine(last_date, time.max)

    daily_closings = db.query(DailyClosing).filter(
        DailyClosing.store_id == store_id,
        DailyClosing.closing_date >= first_date,
        DailyClosing.closing_date <= last_date
    ).order_by(DailyClosing.closing_date.asc()).all()

    closed_dates_set = {d.closing_date for d in daily_closings}

    # Cari tanggal yang pernah membuka shift pada periode tersebut (index-friendly range)
    shift_dates_rows = db.query(
        func.date(ShiftLog.start_time).label("op_date")
    ).filter(
        ShiftLog.store_id == store_id,
        ShiftLog.start_time >= first_dt,
        ShiftLog.start_time <= last_dt
    ).group_by(func.date(ShiftLog.start_time)).all()

    # Cari tanggal yang memiliki transaksi penjualan pada periode tersebut (index-friendly range)
    trx_dates_rows = db.query(
        func.date(Transaction.created_at).label("trx_date")
    ).filter(
        Transaction.store_id == store_id,
        Transaction.created_at >= first_dt,
        Transaction.created_at <= last_dt
    ).group_by(func.date(Transaction.created_at)).all()

    active_dates_set = set()
    for r in shift_dates_rows:
        if r.op_date:
            d_val = r.op_date if isinstance(r.op_date, date) else date.fromisoformat(str(r.op_date))
            active_dates_set.add(d_val)
    for r in trx_dates_rows:
        if r.trx_date:
            d_val = r.trx_date if isinstance(r.trx_date, date) else date.fromisoformat(str(r.trx_date))
            active_dates_set.add(d_val)

    unclosed_active_dates = sorted(list(active_dates_set - closed_dates_set))
    all_month_dates = {first_date + timedelta(days=i) for i in range(last_day)}
    unoperated_dates = sorted(list(all_month_dates - closed_dates_set - active_dates_set))

    total_days = len(daily_closings)
    total_shifts = sum(d.total_shifts for d in daily_closings)
    total_trxs = sum(d.total_transactions for d in daily_closings)
    grand_sales = sum(Decimal(str(d.grand_total_sales)) for d in daily_closings)
    total_tax = sum(Decimal(str(d.total_tax or 0)) for d in daily_closings)

    can_close = (existing is None) and (total_days > 0) and (len(unclosed_active_dates) == 0)

    warning = None
    if unclosed_active_dates:
        warning = f"Terdapat {len(unclosed_active_dates)} tanggal dengan transaksi/shift aktif yang belum di-EOD!"
    elif total_days < last_day:
        warning = f"Toko beroperasi {total_days} hari dari total {last_day} hari kalender ({len(unoperated_dates)} hari tanpa operasional)."

    return {
        "store_id": store_id,
        "store_name": store.name,
        "period": f"{period_year}-{period_month:02d}",
        "is_already_closed": existing is not None,
        "existing_closing_no": existing.closing_no if existing else None,
        "calendar_days": last_day,
        "total_days_operated": total_days,
        "unclosed_active_dates": [d.strftime("%Y-%m-%d") for d in unclosed_active_dates],
        "unoperated_dates": [d.strftime("%Y-%m-%d") for d in unoperated_dates],
        "can_close_month": can_close,
        "warning": warning,
        "provisional_summary": {
            "total_shifts": total_shifts,
            "total_transactions": total_trxs,
            "grand_total_sales": float(grand_sales),
            "total_tax": float(total_tax)
        }
    }


@router.post("/close-month")
def close_the_month(
    payload: CloseTheMonthSchema,
    current_user: User = Depends(require_permission("eom_closing")),
    db: Session = Depends(get_db)
):
    """
    Eksekusi Tutup Buku Bulanan (End of Month / EOM):
    Mengkonsolidasi seluruh laporan harian (Z-Report) dalam bulan tersebut,
    mengunci snapshot saldo bulanan (monthly_stock_balances), dan menerbitkan Laporan Resmi EOM.
    """
    from decimal import Decimal
    import calendar

    enforce_store_access(current_user, payload.store_id)
    store = db.query(WarehouseStore).filter(WarehouseStore.id == payload.store_id).with_for_update().first()
    if not store:
        db.rollback()
        raise HTTPException(status_code=404, detail="Data toko tidak ditemukan!")

    if not (1 <= payload.period_month <= 12):
        db.rollback()
        raise HTTPException(status_code=400, detail="Bulan harus berupa angka 1 sampai 12!")

    # 2. Cek apakah bulan ini sudah pernah ditutup
    existing = db.query(MonthlyClosing).filter(
        MonthlyClosing.store_id == payload.store_id,
        MonthlyClosing.period_year == payload.period_year,
        MonthlyClosing.period_month == payload.period_month
    ).first()

    if existing:
        db.rollback()
        raise HTTPException(
            status_code=400,
            detail=f"Tutup Buku Bulanan (EOM) untuk periode {payload.period_year}-{payload.period_month:02d} di toko ini sudah pernah dilakukan (No: {existing.closing_no})!"
        )

    # 3. Cari seluruh DailyClosing di bulan tersebut
    _, last_day = calendar.monthrange(payload.period_year, payload.period_month)
    first_date = date(payload.period_year, payload.period_month, 1)
    last_date = date(payload.period_year, payload.period_month, last_day)
    first_dt = datetime.combine(first_date, time.min)
    last_dt = datetime.combine(last_date, time.max)

    daily_closings = db.query(DailyClosing).filter(
        DailyClosing.store_id == payload.store_id,
        DailyClosing.closing_date >= first_date,
        DailyClosing.closing_date <= last_date
    ).all()

    if not daily_closings:
        db.rollback()
        raise HTTPException(
            status_code=400,
            detail=f"Tidak ditemukan data Tutup Hari (EOD / Z-Report) pada periode {payload.period_year}-{payload.period_month:02d} untuk dikonsolidasi."
        )

    # ⚡ AUDIT-M4 / S1: Verifikasi kelengkapan Tutup Harian dalam periode
    closed_dates_set = {d.closing_date for d in daily_closings}

    # Cari tanggal yang pernah membuka shift pada periode tersebut (index-friendly range)
    shift_dates_rows = db.query(
        func.date(ShiftLog.start_time).label("op_date")
    ).filter(
        ShiftLog.store_id == payload.store_id,
        ShiftLog.start_time >= first_dt,
        ShiftLog.start_time <= last_dt
    ).group_by(func.date(ShiftLog.start_time)).all()

    # Cari tanggal yang memiliki transaksi penjualan pada periode tersebut (index-friendly range)
    trx_dates_rows = db.query(
        func.date(Transaction.created_at).label("trx_date")
    ).filter(
        Transaction.store_id == payload.store_id,
        Transaction.created_at >= first_dt,
        Transaction.created_at <= last_dt
    ).group_by(func.date(Transaction.created_at)).all()

    active_dates_set = set()
    for r in shift_dates_rows:
        if r.op_date:
            d_val = r.op_date if isinstance(r.op_date, date) else date.fromisoformat(str(r.op_date))
            active_dates_set.add(d_val)
    for r in trx_dates_rows:
        if r.trx_date:
            d_val = r.trx_date if isinstance(r.trx_date, date) else date.fromisoformat(str(r.trx_date))
            active_dates_set.add(d_val)

    unclosed_active_dates = sorted(list(active_dates_set - closed_dates_set))
    force_unclosed = bool(getattr(payload, "force_unclosed_days", False))
    if force_unclosed and not _is_admin_actor(current_user):
        db.rollback()
        raise HTTPException(
            status_code=403,
            detail="Hanya Administrator yang dapat menggunakan opsi paksa tutup bulan melewati hari belum EOD."
        )
    if unclosed_active_dates and not force_unclosed:
        db.rollback()
        unclosed_strs = [d.strftime("%Y-%m-%d") for d in unclosed_active_dates]
        preview_list = ", ".join(unclosed_strs[:10])
        extra_len = len(unclosed_strs) - 10
        if extra_len > 0:
            preview_list += f" dan {extra_len} hari lainnya"
        raise HTTPException(
            status_code=400,
            detail=(
                f"Tutup Buku Bulanan (EOM) ditolak! Ditemukan {len(unclosed_strs)} tanggal operasional "
                f"yang memiliki aktivitas transaksi/shift tetapi belum dilakukan Tutup Harian (EOD / Z-Report): [{preview_list}]. "
                f"Harap selesaikan Tutup Harian (EOD) untuk seluruh tanggal tersebut terlebih dahulu."
            )
        )

    # 4. Agregasi Finansial Bulanan & Analisis Kalender
    total_days = len(daily_closings)
    days_in_month = last_day
    all_month_dates = {first_date + timedelta(days=i) for i in range(days_in_month)}
    unoperated_dates = sorted(list(all_month_dates - closed_dates_set))

    eom_warning = None
    if total_days < days_in_month:
        eom_warning = (
            f"Toko beroperasi {total_days} hari dari total {days_in_month} hari kalender "
            f"({len(unoperated_dates)} hari libur/tutup tanpa transaksi)."
        )
    total_shifts = sum(d.total_shifts for d in daily_closings)
    total_trxs = sum(d.total_transactions for d in daily_closings)
    grand_sales = sum(Decimal(str(d.grand_total_sales)) for d in daily_closings)
    total_cash = sum(Decimal(str(d.total_cash)) for d in daily_closings)
    total_qris = sum(Decimal(str(d.total_qris)) for d in daily_closings)
    total_debit = sum(Decimal(str(d.total_debit)) for d in daily_closings)
    total_credit = sum(Decimal(str(d.total_credit)) for d in daily_closings)
    total_point = sum(Decimal(str(getattr(d, "total_point", 0) or 0)) for d in daily_closings)
    total_discrepancy = sum(Decimal(str(d.total_discrepancy)) for d in daily_closings)

    # ⚡ PPN-001 (FASE 4): konsolidasi pajak bulanan dari Z-Report harian.
    total_dpp = sum(Decimal(str(d.total_dpp or 0)) for d in daily_closings)
    total_tax = sum(Decimal(str(d.total_tax or 0)) for d in daily_closings)
    total_taxable_net_sales = sum(Decimal(str(d.total_taxable_net_sales or 0)) for d in daily_closings)
    total_non_taxable_sales = sum(Decimal(str(d.total_non_taxable_sales or 0)) for d in daily_closings)

    # 5. Pastikan snapshot harian periode lengkap (cegah race background EOD) lalu kunci Snapshot Persediaan Bulanan
    try:
        from app.services.inventory_ledger_service import ensure_daily_snapshots_exist, generate_monthly_stock_snapshot
        ensure_daily_snapshots_exist(db, payload.store_id, first_date, last_date)
        generate_monthly_stock_snapshot(db, payload.store_id, payload.period_year, payload.period_month, current_user.id)
    except Exception as snap_err:
        db.rollback()
        logger.exception(f"[EOM SNAPSHOT ERROR] Gagal mengkompilasi snapshot persediaan bulanan: {snap_err}")
        raise HTTPException(
            status_code=500,
            detail=f"Gagal mengkompilasi snapshot saldo persediaan bulanan: {snap_err}"
        )

    # 6. Hitung Total Nilai Aset Persediaan dari MonthlyStockBalance
    inv_stats = db.query(
        func.count(MonthlyStockBalance.id).label("tot_items"),
        func.coalesce(func.sum(MonthlyStockBalance.total_cost_value), 0).label("tot_val")
    ).filter(
        MonthlyStockBalance.store_id == payload.store_id,
        MonthlyStockBalance.period_year == payload.period_year,
        MonthlyStockBalance.period_month == payload.period_month
    ).first()

    total_inv_items = int(inv_stats.tot_items) if inv_stats else 0
    total_inv_cost = float(inv_stats.tot_val) if inv_stats else 0.0

    closing_no = f"EOM-{payload.store_id}-{payload.period_year}{payload.period_month:02d}"

    # 7. Simpan Record MonthlyClosing dengan Proteksi Integritas Konkuren
    from sqlalchemy.exc import IntegrityError
    try:
        closing_notes = payload.notes or ""
        if unclosed_active_dates and getattr(payload, "force_unclosed_days", False):
            unclosed_strs = [d.strftime("%Y-%m-%d") for d in unclosed_active_dates]
            p_list = ", ".join(unclosed_strs[:5])
            if len(unclosed_strs) > 5:
                p_list += f" (+{len(unclosed_strs)-5} lainnya)"
            user_lbl = current_user.username if (current_user and current_user.username) else f"UID#{current_user.id}"
            force_tag = f"[FORCE_UNCLOSED_DAYS user={user_lbl} dates={p_list}]"
            closing_notes = f"{force_tag} {closing_notes}".strip()
            logger.warning(f"[EOM AUDIT] Tutup buku bulanan dipaksa lewat unclosed days: {force_tag}")

        new_m_closing = MonthlyClosing(
            closing_no=closing_no,
            store_id=payload.store_id,
            period_year=payload.period_year,
            period_month=payload.period_month,
            total_days_operated=total_days,
            total_shifts=total_shifts,
            total_transactions=total_trxs,
            grand_total_sales=float(grand_sales),
            total_cash=float(total_cash),
            total_qris=float(total_qris),
            total_debit=float(total_debit),
            total_credit=float(total_credit),
            total_point=float(total_point),
            total_discrepancy=float(total_discrepancy),
            total_inventory_items=total_inv_items,
            total_inventory_cost_value=total_inv_cost,
            # ⚡ PPN-001 (FASE 4): konsolidasi pajak bulanan (EOM)
            total_dpp=float(total_dpp),
            total_tax=float(total_tax),
            total_taxable_net_sales=float(total_taxable_net_sales),
            total_non_taxable_sales=float(total_non_taxable_sales),
            closed_by=current_user.id,
            status=ClosingStatusEnum.LOCKED,
            notes=closing_notes
        )
        db.add(new_m_closing)
        db.flush()

        # Link daily closings to this monthly closing
        db.query(DailyClosing).filter(
            DailyClosing.store_id == payload.store_id,
            DailyClosing.closing_date >= first_date,
            DailyClosing.closing_date <= last_date
        ).update({"monthly_closing_id": new_m_closing.id}, synchronize_session=False)

        # ⚡ ASSET-EOM-001: Otomatis hitung dan posting penyusutan bulanan aktiva tetap secara atomik sebelum EOM Closing
        try:
            from app.routers.accounting_router import execute_fixed_assets_depreciation
            with db.begin_nested():
                execute_fixed_assets_depreciation(
                    db=db,
                    store_id=payload.store_id,
                    year=payload.period_year,
                    month=payload.period_month,
                    user_id=current_user.id,
                    create_journal=True,
                    allow_locked_period=True,
                )
        except HTTPException:
            db.rollback()
            raise
        except Exception as depr_err:
            db.rollback()
            logger.error(f"[EOM] Gagal posting penyusutan aktiva tetap toko #{payload.store_id} ({payload.period_year}-{payload.period_month:02d}): {depr_err}")
            raise HTTPException(status_code=500, detail=f"Gagal memposting penyusutan aktiva tetap EOM: {depr_err}")

        # ⚡ GL-002 (Milestone 2): Posting Jurnal Penutupan Bulanan (EOM Closing Entries)
        try:
            post_eom_closing(
                db=db,
                store_id=payload.store_id,
                year=payload.period_year,
                month=payload.period_month,
                user_id=current_user.id
            )
        except Exception as eom_je_err:
            db.rollback()
            logger.error(f"[GL-EOM ERROR] Gagal memposting jurnal penutupan buku bulanan: {eom_je_err}")
            raise HTTPException(status_code=500, detail=f"Gagal memposting jurnal penutupan buku EOM: {eom_je_err}")

        # Simpan representasi string/primitif sebelum commit agar tidak terpengaruh expire_on_commit
        store_name = store.name if store else "-"
        closed_by_name = current_user.full_name if (current_user and current_user.full_name) else (current_user.username if current_user else "-")
        m_status_val = new_m_closing.status.value if hasattr(new_m_closing.status, "value") else str(new_m_closing.status or "LOCKED")
        created_at_str = new_m_closing.created_at.strftime("%Y-%m-%d %H:%M:%S") if new_m_closing.created_at else get_now_wib_naive().strftime("%Y-%m-%d %H:%M:%S")

        db.commit()

    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail=f"Tutup Buku Bulanan (End of Month / EOM) untuk periode {payload.period_year}-{payload.period_month:02d} di toko ini sudah pernah diproses oleh pengguna lain!"
        )

    return {
        "message": f"Tutup Buku Bulanan (EOM) {payload.period_year}-{payload.period_month:02d} Berhasil & Data Dikunci",
        "eom_report": {
            "closing_no": closing_no,
            "period": f"{payload.period_year}-{payload.period_month:02d}",
            "store_name": store_name,
            "closed_by": closed_by_name,
            "calendar_days": days_in_month,
            "total_days_operated": total_days,
            "unoperated_days_count": len(unoperated_dates),
            "unoperated_dates": [d.strftime("%Y-%m-%d") for d in unoperated_dates],
            "warning": eom_warning,
            "total_shifts_processed": total_shifts,
            "total_transactions": total_trxs,
            "grand_total_sales": float(grand_sales),
            "total_cash": float(total_cash),
            "total_qris": float(total_qris),
            "total_debit": float(total_debit),
            "total_credit": float(total_credit),
            "total_point": float(total_point),
            "total_discrepancy": float(total_discrepancy),
            "total_inventory_items": total_inv_items,
            "total_inventory_cost_value": total_inv_cost,
            # ⚡ PPN-001 (FASE 4): pemisahan pajak pada EOM
            "total_dpp": float(total_dpp),
            "total_tax": float(total_tax),
            "total_taxable_net_sales": float(total_taxable_net_sales),
            "total_non_taxable_sales": float(total_non_taxable_sales),
            "status": m_status_val,
            "created_at": created_at_str
        }
    }


@router.post("/reopen-month")
def reopen_the_month(
    payload: ReopenTheMonthSchema,
    current_user: User = Depends(require_permission("eom_closing")),
    db: Session = Depends(get_db)
):
    """
    Membatalkan Tutup Buku Bulanan (EOM) untuk mengizinkan koreksi / tutup harian susulan:
    1. Memverifikasi periode bulan sesudahnya belum ditutup (aturan reverse chronological).
    2. Melepaskan tautan FK DailyClosing (UPDATE daily_closings SET monthly_closing_id = NULL).
    3. Menghapus posting jurnal penutup EOM (EOM_CLOSING).
    4. Menghapus snapshot saldo bulanan (MonthlyStockBalance).
    5. Menghapus record MonthlyClosing sehingga periode terbuka kembali (UNLOCKED).
    """
    enforce_store_access(current_user, payload.store_id)
    if not _is_admin_actor(current_user):
        raise HTTPException(status_code=403, detail="Hanya Administrator yang diizinkan membuka kembali Tutup Bulan (EOM)!")
    if not (payload.reason or "").strip():
        raise HTTPException(status_code=400, detail="Alasan pembukaan kembali Tutup Bulan wajib diisi!")
    store = db.query(WarehouseStore).filter(WarehouseStore.id == payload.store_id).with_for_update().first()
    if not store:
        db.rollback()
        raise HTTPException(status_code=404, detail="Data toko / cabang tidak ditemukan!")

    m_closing = db.query(MonthlyClosing).filter(
        MonthlyClosing.store_id == payload.store_id,
        MonthlyClosing.period_year == payload.period_year,
        MonthlyClosing.period_month == payload.period_month
    ).with_for_update().first()

    if not m_closing:
        db.rollback()
        raise HTTPException(
            status_code=404,
            detail=f"Data Tutup Buku Bulanan (EOM) untuk periode {payload.period_year}-{payload.period_month:02d} tidak ditemukan di toko ini!"
        )

    # ⚡ AUDIT: Cek apakah periode bulan sesudahnya sudah ditutup buku permanen
    next_month = 1 if payload.period_month == 12 else payload.period_month + 1
    next_year = payload.period_year + 1 if payload.period_month == 12 else payload.period_year
    next_eom = db.query(MonthlyClosing).filter(
        MonthlyClosing.store_id == payload.store_id,
        MonthlyClosing.period_year == next_year,
        MonthlyClosing.period_month == next_month
    ).first()
    if next_eom:
        db.rollback()
        raise HTTPException(
            status_code=400,
            detail=(
                f"Tidak dapat membuka periode {payload.period_year}-{payload.period_month:02d}!\n\n"
                f"Periode bulan setelahnya ({next_year}-{next_month:02d} / {next_eom.closing_no}) sudah ditutup buku permanen.\n"
                f"Demi konsistensi saldo akuntansi dan mutasi stok, pembukaan tutup buku wajib dilakukan berurutan mundur. "
                f"Harap buka Tutup Buku Bulanan periode {next_year}-{next_month:02d} terlebih dahulu."
            )
        )

    closing_no_saved = m_closing.closing_no
    m_closing_id = m_closing.id

    try:
        # 1. Pelepasan Tautan FK DailyClosing (Unlink daily_closings)
        unlinked_days = db.query(DailyClosing).filter(
            DailyClosing.monthly_closing_id == m_closing_id
        ).update({"monthly_closing_id": None}, synchronize_session=False)

        # Cegah inkonsistensi GL 1502 bila aset yang disusutkan pada periode ini sudah di-dispose/dijual
        import calendar
        from app.models import FixedAsset, FixedAssetStatusEnum
        _, _dep_last_day = calendar.monthrange(payload.period_year, payload.period_month)
        _dep_date = date(payload.period_year, payload.period_month, _dep_last_day)
        disposed_after_dep = db.query(FixedAsset.asset_code).filter(
            FixedAsset.store_id == payload.store_id,
            FixedAsset.last_depreciation_date >= _dep_date,
            FixedAsset.status.notin_([FixedAssetStatusEnum.ACTIVE, FixedAssetStatusEnum.FULLY_DEPRECIATED]),
        ).first()
        if disposed_after_dep:
            db.rollback()
            raise HTTPException(
                status_code=400,
                detail=(
                    f"Tidak dapat membuka kembali EOM {payload.period_year}-{payload.period_month:02d}: "
                    f"Aktiva tetap '{disposed_after_dep[0]}' sudah dihapusbukukan/dijual setelah periode penyusutan tersebut."
                ),
            )

        # 2. Hapus Jurnal Penutup EOM (General Ledger) dan jurnal penyusutan bulan tsb
        depr_ref = f"EOM-DEP-{payload.store_id}-{payload.period_year}{payload.period_month:02d}"
        eom_jes = db.query(JournalEntry).filter(
            JournalEntry.store_id == payload.store_id,
            JournalEntry.period_year == payload.period_year,
            JournalEntry.period_month == payload.period_month,
            (JournalEntry.source_type == JournalSourceTypeEnum.EOM_CLOSING) | (JournalEntry.source_ref == depr_ref)
        ).all()
        for je in eom_jes:
            db.delete(je)

        # ⚡ ASSET-EOM-002: Revert akumulasi penyusutan & nilai buku aktiva tetap secara atomik (gagal -> rollback penuh)
        from app.routers.accounting_router import revert_fixed_assets_depreciation
        with db.begin_nested():
            revert_fixed_assets_depreciation(
                db=db,
                store_id=payload.store_id,
                year=payload.period_year,
                month=payload.period_month
            )

        # 3. Hapus Snapshot Stok Bulanan (MonthlyStockBalance)
        db.query(MonthlyStockBalance).filter(
            MonthlyStockBalance.store_id == payload.store_id,
            MonthlyStockBalance.period_year == payload.period_year,
            MonthlyStockBalance.period_month == payload.period_month
        ).delete(synchronize_session=False)

        # 4. Hapus Record MonthlyClosing (catat snapshot audit terstruktur sebelum hapus)
        logger.warning(
            "[EOM REOPEN AUDIT] closing_no=%s store_id=%s period=%s-%02d net_revenue=%s unlinked_days=%s deleted_jes=%s user=%s reason=%s",
            closing_no_saved, payload.store_id, payload.period_year, payload.period_month,
            float(getattr(m_closing, "grand_total_sales", 0.0) or 0.0), unlinked_days, [je.entry_no for je in eom_jes],
            current_user.username, payload.reason or "-"
        )
        from app.utils.audit import record_audit_log
        record_audit_log(
            db, current_user, "EOM_REOPEN", "monthly_closing", closing_no_saved,
            detail=f"period={payload.period_year}-{payload.period_month:02d} unlinked_days={unlinked_days} reason={payload.reason or '-'}",
            store_id=payload.store_id,
        )
        db.delete(m_closing)

        db.commit()
        logger.info(
            f"[EOM REOPEN] Tutup Buku Bulanan {closing_no_saved} ({payload.period_year}-{payload.period_month:02d}) "
            f"berhasil dibuka kembali oleh {current_user.username}. Reason: {payload.reason or '-'}"
        )
    except Exception as err:
        db.rollback()
        logger.exception(f"[EOM REOPEN ERROR] Gagal membuka kembali Tutup Bulan {closing_no_saved}: {err}")
        raise HTTPException(status_code=500, detail=f"Gagal membatalkan Tutup Bulan: {err}")

    return {
        "success": True,
        "message": (
            f"Tutup Buku Bulanan ({closing_no_saved}) periode {payload.period_year}-{payload.period_month:02d} berhasil dibuka kembali. "
            f"Sebanyak {unlinked_days} laporan harian kini berstatus UNLOCKED dan dapat dikoreksi atau ditambah tanggal susulan."
        ),
        "closing_no": closing_no_saved,
        "period": f"{payload.period_year}-{payload.period_month:02d}",
        "unlinked_daily_closings": unlinked_days
    }


@router.get("/monthly/history")
def list_monthly_closings(
    store_id: Optional[int] = None,
    year: Optional[int] = None,
    limit: int = 60,
    current_user: User = Depends(require_permission(["eom_closing", "period_archive"])),
    db: Session = Depends(get_db)
):
    """
    Mengambil arsip riwayat Tutup Buku Bulanan (Monthly Closing History).
    """
    store_id = resolve_scoped_store_id(current_user, store_id)
    query = db.query(MonthlyClosing).options(
        joinedload(MonthlyClosing.store),
        joinedload(MonthlyClosing.user)
    )
    if store_id:
        query = query.filter(MonthlyClosing.store_id == store_id)
    if year:
        query = query.filter(MonthlyClosing.period_year == year)

    closings = query.order_by(MonthlyClosing.period_year.desc(), MonthlyClosing.period_month.desc()).limit(limit).all()
    results = []
    for c in closings:
        results.append({
            "id": c.id,
            "closing_no": c.closing_no,
            "store_name": c.store.name if c.store else "-",
            "period": f"{c.period_year}-{c.period_month:02d}",
            "period_year": c.period_year,
            "period_month": c.period_month,
            "total_days_operated": c.total_days_operated,
            "total_shifts": c.total_shifts,
            "total_transactions": c.total_transactions,
            "grand_total_sales": float(c.grand_total_sales),
            "total_discrepancy": float(c.total_discrepancy),
            "total_inventory_items": c.total_inventory_items,
            "total_inventory_cost_value": float(c.total_inventory_cost_value),
            "closed_by": c.user.full_name if c.user else "-",
            "status": c.status.value,
            "notes": c.notes,
            "created_at": c.created_at.strftime("%Y-%m-%d %H:%M:%S")
        })
    return results


@router.get("/monthly-report/{closing_no}")
def get_monthly_report(
    closing_no: str,
    current_user: User = Depends(require_permission(["eom_closing", "period_archive"])),
    db: Session = Depends(get_db)
):
    """
    Mengambil data laporan lengkap Tutup Buku Bulanan (EOM Report) untuk dicetak / dipratinjau.
    """
    query = db.query(MonthlyClosing).options(
        joinedload(MonthlyClosing.store),
        joinedload(MonthlyClosing.user)
    )
    if closing_no.isdigit():
        c = query.filter((MonthlyClosing.closing_no == closing_no) | (MonthlyClosing.id == int(closing_no))).first()
    else:
        c = query.filter(MonthlyClosing.closing_no == closing_no).first()

    if not c:
        raise HTTPException(status_code=404, detail="Data laporan Tutup Bulan (EOM) tidak ditemukan")
    enforce_store_access(current_user, c.store_id)

    return {
        "closing_no": c.closing_no,
        "period": f"{c.period_year}-{c.period_month:02d}",
        "store_name": c.store.name if c.store else "-",
        "closed_by": c.user.full_name if c.user else "-",
        "total_days_operated": c.total_days_operated,
        "total_shifts_processed": c.total_shifts,
        "total_transactions": c.total_transactions,
        "grand_total_sales": float(c.grand_total_sales),
        "total_cash": float(c.total_cash),
        "total_qris": float(c.total_qris),
        "total_debit": float(c.total_debit),
        "total_credit": float(c.total_credit),
        "total_point": float(getattr(c, "total_point", 0.0) or 0.0),
        "total_discrepancy": float(c.total_discrepancy),
        "total_inventory_items": c.total_inventory_items,
        "total_inventory_cost_value": float(c.total_inventory_cost_value),
        # ⚡ PPN-001 (FASE 4): pajak pada cetak ulang EOM
        "total_dpp": float(c.total_dpp or 0.0),
        "total_tax": float(c.total_tax or 0.0),
        "total_taxable_net_sales": float(c.total_taxable_net_sales or 0.0),
        "total_non_taxable_sales": float(c.total_non_taxable_sales or 0.0),
        "status": c.status.value,
        "notes": c.notes,
        "created_at": c.created_at.strftime("%Y-%m-%d %H:%M:%S")
    }

