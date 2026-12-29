"""
⚡ GENERAL LEDGER & DOUBLE-ENTRY ACCOUNTING ENGINE (BUKU BESAR & JURNAL UMUM)
=============================================================================
Mengimplementasikan sistem akuntansi pembukuan berpasangan (Double-Entry):
1. Bagan Akun Standar (Chart of Accounts / CoA).
2. Engine Validasi Jurnal: Total Debit == Total Kredit (Keseimbangan Mutlak).
3. Posting Batch EOD (Penjualan Kasir, Diskon, Pajak, HPP, Selisih Kas).
4. Posting Real-Time Non-POS (Pembelian BPB, Retur Beli, Pelunasan AP/AR, Retur Jual, Opname).
5. Jurnal Saldo Awal & Jurnal Penutupan Bulanan (EOM Closing).
6. Idempotensi Mutlak: Aman terhadap retry dengan key (store_id, source_type, source_ref).
=============================================================================
"""

import os
import logging
import time
import uuid
from datetime import datetime, date, timedelta
from decimal import Decimal
from typing import List, Dict, Any, Optional

from sqlalchemy.orm import Session
from sqlalchemy import func, and_, or_, case, text
from sqlalchemy.exc import IntegrityError
from app.utils.timezone import get_today_wib, get_now_wib_naive

from app.models import (
    Account,
    JournalEntry,
    JournalLine,
    JournalSourceTypeEnum,
    JournalEntryStatusEnum,
    Transaction,
    TransactionDetail,
    DailyClosing,
    GoodsReceipt,
    PurchaseReturn,
    SalesReturn,
    PayableInstallment,
    ReceivableInstallment,
    StockOpnameSession,
    PaymentMethodEnum,
    PaymentTermEnum,
    PurchaseOrder,
    AccountsPayable,
    AccountsReceivable,
)
from app.utils.money import to_decimal, quantize_money, ZERO_MONEY

logger = logging.getLogger("tokoku.accounting.journal")

AP_AR_CASH_CATEGORIES = ("Pembayaran Utang Supplier", "Penerimaan Piutang Pelanggan")


def ex_tax_line_revenue_expr(model):
    """Ekspresi SQL pendapatan baris ex-PPN untuk mode inklusif, eksklusif, maupun non-PPN."""
    return case(
        (
            and_(
                model.tax_amount > 0,
                model.tax_base > 0,
                model.subtotal > 0,
                func.abs(model.tax_base - model.subtotal) > Decimal("0.05"),
            ),
            case(
                (model.subtotal > model.tax_amount, model.subtotal - model.tax_amount),
                else_=Decimal("0.00"),
            ),
        ),
        else_=model.subtotal,
    )


def inclusive_aware_line_gross_expr(detail_cls):
    """
    Total bruto pelanggan per baris detail transaksi (termasuk PPN) tanpa menghitung ganda
    PPN pada baris inklusif yang mendapat diskon (tax_base + tax_amount == qty * sell_price).
    """
    line_gross = detail_cls.qty * detail_cls.sell_price
    tax_sum = detail_cls.tax_base + detail_cls.tax_amount
    return case(
        (
            and_(
                detail_cls.tax_base > 0,
                detail_cls.tax_amount > 0,
                or_(
                    func.abs(detail_cls.subtotal - tax_sum) <= Decimal("0.05"),
                    and_(
                        func.abs(detail_cls.tax_base - detail_cls.subtotal) > Decimal("0.05"),
                        func.abs(line_gross - tax_sum) <= Decimal("0.05"),
                    ),
                ),
            ),
            detail_cls.subtotal,
        ),
        else_=detail_cls.subtotal + func.coalesce(detail_cls.tax_amount, 0),
    )


def get_account_by_code(db: Session, code: str, allow_inactive: bool = False) -> Account:
    """Mengambil record akun berdasarkan kode atau menyemai akun standar jika belum terdaftar."""
    acc = db.query(Account).filter(Account.code == code).first()
    if not acc:
        from app.services.account_seed import seed_default_chart_of_accounts
        seed_default_chart_of_accounts(db)
        acc = db.query(Account).filter(Account.code == code).first()

    if not acc:
        raise ValueError(f"Akun CoA dengan kode '{code}' tidak ditemukan di sistem!")
    if not allow_inactive and not acc.is_active:
        raise ValueError(f"Akun CoA '{code} - {acc.name}' sedang non-aktif!")
    return acc


def is_period_locked(db: Session, store_id: int, year: int, month: int) -> bool:
    """
    Mengecek apakah periode bulan & tahun tersebut sudah ditutup buku permanen.
    SSOT (Single Source of Truth) adalah tabel MonthlyClosing dengan status LOCKED atau CLOSED.
    Jika ada JournalEntry EOM_CLOSING tanpa adanya MonthlyClosing yang sah, jurnal tersebut
    dianggap orphan/anomali dan tidak memblokir operasional toko.
    """
    try:
        from app.models import MonthlyClosing, ClosingStatusEnum
        closed_mc = db.query(MonthlyClosing.id).filter(
            MonthlyClosing.store_id == store_id,
            MonthlyClosing.period_year == year,
            MonthlyClosing.period_month == month,
            MonthlyClosing.status.in_([ClosingStatusEnum.LOCKED, ClosingStatusEnum.CLOSED])
        ).first()
        return closed_mc is not None
    except Exception as ex_mc:
        err_l = str(ex_mc).lower()
        # Hanya fail-open jika tabel monthly_closings memang belum terbentuk (bootstrap awal);
        # error operasional DB (timeout/deadlock/lost connection) wajib naik agar mutasi tidak menembus EOM LOCKED.
        if "1146" in err_l or "doesn't exist" in err_l or "no such table" in err_l:
            logger.warning(f"[is_period_locked] Tabel monthly_closings belum ada ({ex_mc}); dianggap belum terkunci.")
            return False
        logger.error(f"[is_period_locked] Gagal memeriksa MonthlyClosing toko #{store_id} ({year}-{month:02d}): {ex_mc}")
        raise


def post_entry(
    db: Session,
    store_id: int,
    entry_date: date,
    source_type: JournalSourceTypeEnum,
    source_ref: str,
    description: str,
    lines: List[Dict[str, Any]],
    created_by: int,
    daily_closing_id: Optional[int] = None,
    is_adjustment: bool = False,
    allow_locked_period: bool = False,
    rebuild_if_exists: bool = False,
    allow_inactive_accounts: bool = False,
) -> JournalEntry:
    """
    Engine inti pembukuan ganda (Double-Entry Booking):
    - Memvalidasi Debit == Kredit (Balance Invariant).
    - Memeriksa batas periode penutupan buku (Locked Period).
    - Idempoten: Jika transaksi asal sudah memiliki jurnal, return entry yang ada.
    """
    # 1. Cek Idempotensi (jangan reverse existing sebelum validasi lolos)
    existing = db.query(JournalEntry).filter(
        JournalEntry.store_id == store_id,
        JournalEntry.source_type == source_type,
        JournalEntry.source_ref == source_ref
    ).first()
    if existing and not rebuild_if_exists:
        logger.info(f"Journal entry untuk ({store_id}, {source_type.value}, {source_ref}) sudah ada: {existing.entry_no}. Idempotent pass.")
        return existing

    # 2. Cek Kunci Periode
    p_year = entry_date.year
    p_month = entry_date.month
    if (
        not allow_locked_period
        and source_type != JournalSourceTypeEnum.EOM_CLOSING
        and is_period_locked(db, store_id, p_year, p_month)
    ):
        raise ValueError(
            f"Tidak dapat memposting jurnal ke periode {p_year}-{p_month:02d} karena periode telah ditutup buku (EOM LOCKED)!"
        )

    # 3. Validasi & Pengambilan Akun secara Batch (Anti N+1 Query)
    raw_codes = {str(l.get("account_code")).strip() for l in lines if l.get("account_code")}
    acc_map = {}
    if raw_codes:
        acc_rows = db.query(Account).filter(Account.code.in_(raw_codes)).all()
        if len(acc_rows) < len(raw_codes):
            from app.services.account_seed import seed_default_chart_of_accounts
            seed_default_chart_of_accounts(db)
            acc_rows = db.query(Account).filter(Account.code.in_(raw_codes)).all()
        acc_map = {acc.code: acc for acc in acc_rows}

    active_lines = []
    tot_debit = Decimal("0.00")
    tot_credit = Decimal("0.00")

    for idx, l in enumerate(lines):
        d_val = quantize_money(to_decimal(l.get("debit", 0)))
        c_val = quantize_money(to_decimal(l.get("credit", 0)))

        # Lewati baris nol
        if d_val == Decimal("0.00") and c_val == Decimal("0.00"):
            continue

        if d_val < Decimal("0.00") or c_val < Decimal("0.00"):
            raise ValueError(f"Baris jurnal index {idx} tidak valid: nominal debit maupun kredit tidak boleh bernilai negatif!")

        if d_val > Decimal("0.00") and c_val > Decimal("0.00"):
            raise ValueError(f"Baris jurnal index {idx} tidak valid: tidak boleh memiliki debit dan kredit sekaligus!")

        acc_code = str(l.get("account_code") or "").strip()
        if not acc_code:
            raise ValueError(f"Baris jurnal index {idx} tidak memiliki account_code!")

        acc = acc_map.get(acc_code)
        if not acc:
            # Fallback jika ada akun yang belum terpetakan
            acc = get_account_by_code(db, acc_code, allow_inactive=allow_inactive_accounts)
            acc_map[acc_code] = acc

        if not allow_inactive_accounts and not acc.is_active:
            raise ValueError(f"Akun CoA '{acc_code} - {acc.name}' sedang non-aktif!")

        tot_debit += d_val
        tot_credit += c_val
        active_lines.append({
            "account_id": acc.id,
            "debit": d_val,
            "credit": c_val,
            "description": l.get("description") or description
        })

    if len(active_lines) < 2:
        raise ValueError(f"Jurnal harus memiliki minimal 2 baris akun! Terdeteksi: {len(active_lines)} baris.")

    diff = abs(tot_debit - tot_credit)
    if diff > ZERO_MONEY:
        raise ValueError(
            f"Keseimbangan Jurnal Gagal! Total Debit (Rp {tot_debit:,.2f}) tidak sama dengan "
            f"Total Kredit (Rp {tot_credit:,.2f}). Selisih: Rp {diff:,.2f}"
        )

    # 4. Generate Nomor Dokumen Jurnal Bebas Benturan (Collision-Free, tanpa COUNT(*))
    today_str = entry_date.strftime("%Y%m%d")
    s_code = source_type.value[:3]
    time_ms = int(time.time() * 1000) % 1000
    salt = uuid.uuid4().hex[:6].upper()
    entry_no = f"JE-{store_id}-{today_str}-{s_code}-{time_ms:03d}-{salt}"

    # 5. Persistensi Header & Lines secara atomik dalam savepoint
    new_entry = JournalEntry(
        entry_no=entry_no,
        store_id=store_id,
        entry_date=entry_date,
        period_year=p_year,
        period_month=p_month,
        source_type=source_type,
        source_ref=source_ref,
        daily_closing_id=daily_closing_id,
        description=description,
        total_debit=tot_debit,
        total_credit=tot_credit,
        status=JournalEntryStatusEnum.POSTED,
        is_adjustment=is_adjustment,
        created_by=created_by,
        created_at=get_now_wib_naive()
    )
    savepoint = db.begin_nested()
    try:
        if existing and rebuild_if_exists:
            # Audit Trail: Jangan hapus fisik jurnal POSTED, tandai sebagai REVERSED
            # dan ubah source_ref agar tidak bentrok dengan UniqueConstraint
            existing.status = JournalEntryStatusEnum.REVERSED
            existing.source_ref = f"{(source_ref or '')[:45]}-REV-{existing.id}"[:60]
            existing.description = f"[REVERSED/DIGANTIKAN] {existing.description}"
            db.flush()

        db.add(new_entry)
        db.flush()

        for l_data in active_lines:
            jl = JournalLine(
                journal_entry_id=new_entry.id,
                account_id=l_data["account_id"],
                store_id=store_id,
                debit=l_data["debit"],
                credit=l_data["credit"],
                description=l_data["description"]
            )
            db.add(jl)

        db.flush()
        savepoint.commit()
    except IntegrityError as ie:
        savepoint.rollback()
        # ⚡ CONC-005: Idempotensi race-safe jika dua request simultan memposting dengan source_ref sama
        existing = db.query(JournalEntry).filter(
            JournalEntry.store_id == store_id,
            JournalEntry.source_type == source_type,
            JournalEntry.source_ref == source_ref
        ).first()
        if existing:
            logger.info(
                f"Concurrent journal posting collision terdeteksi untuk ({store_id}, {source_type.value}, {source_ref}). "
                f"Mengembalikan entry pemenang yang sudah ada: {existing.entry_no} (Idempotent Resolution)."
            )
            return existing
        logger.error(f"IntegrityError pada persistensi JournalEntry {entry_no}: {ie}")
        raise

    logger.info(f"Berhasil posting JournalEntry {entry_no} ({source_type.value}): Debit={tot_debit:,.2f}, Kredit={tot_credit:,.2f}")
    return new_entry


# =============================================================================
# A. BATCH EOD SALES POSTING (POSTING PENJUALAN HARIAN ATOMIK SAAT EOD)
# =============================================================================
def post_eod_batch(
    db: Session,
    store_id: int,
    closing_date: date,
    daily_closing_id: Optional[int],
    user_id: int,
    allow_locked_period: bool = False,
    rebuild_if_exists: bool = False
) -> Optional[JournalEntry]:
    """
    Membuat Jurnal Otomatis Batch Penjualan EOD (source_type='EOD_SALES'):
    - Debit: Kas Tunai (1101), QRIS (1103), Kartu Debit/Kredit (1104), Piutang Tempo (1201),
             Diskon Penjualan (4103 - Pendapatan Kontra), HPP (5101),
             Beban Shift (6104), Beban Selisih Kas (6201).
    - Kredit: Penjualan Bruto (4101), Utang Pajak PPN (2103), Persediaan Keluar (1301),
              Pendapatan Lain (4201), Pendapatan Selisih Kas (4202), Kas Keluar Shift (1101).
    """
    ref_key = f"EOD-{store_id}-{closing_date.strftime('%Y%m%d')}"

    # Cek apakah sudah ada jurnal EOD untuk tanggal dan toko ini
    existing = db.query(JournalEntry).filter(
        JournalEntry.store_id == store_id,
        JournalEntry.source_type == JournalSourceTypeEnum.EOD_SALES,
        JournalEntry.source_ref == ref_key
    ).first()
    if existing and not rebuild_if_exists:
        return existing

    # 1. Query Agregat Transaksi Hari Ini (prioritaskan transaksi yang terikat pada closing ini)
    start_dt = datetime.combine(closing_date, datetime.min.time())
    next_day_dt = datetime.combine(closing_date + timedelta(days=1), datetime.min.time())

    from sqlalchemy.orm import selectinload
    trxs = []
    if daily_closing_id:
        trxs = db.query(Transaction).options(selectinload(Transaction.payments)).filter(
            Transaction.daily_closing_id == daily_closing_id,
            or_(Transaction.status.is_(None), Transaction.status != "VOID")
        ).all()

    if not trxs:
        trxs = db.query(Transaction).options(selectinload(Transaction.payments)).filter(
            Transaction.store_id == store_id,
            Transaction.daily_closing_id.is_(None),
            Transaction.created_at >= start_dt,
            Transaction.created_at < next_day_dt,
            or_(Transaction.status.is_(None), Transaction.status != "VOID")
        ).all()

    trx_ids = [t.id for t in trxs]

    sales_by_method = {
        PaymentMethodEnum.CASH: Decimal("0.00"),
        PaymentMethodEnum.QRIS: Decimal("0.00"),
        PaymentMethodEnum.DEBIT: Decimal("0.00"),
        PaymentMethodEnum.CREDIT: Decimal("0.00"),
        PaymentMethodEnum.POINT: Decimal("0.00"),
    }

    tot_grand_total = Decimal("0.00")
    tot_subtotal = Decimal("0.00")
    tot_discount = Decimal("0.00")
    tot_tax = Decimal("0.00")

    for t in trxs:
        g_amt = quantize_money(to_decimal(t.grand_total))
        tot_grand_total += g_amt
        p_meth = t.payment_method
        t_payments = getattr(t, "payments", None) or []
        if p_meth == PaymentMethodEnum.SPLIT and t_payments:
            allocated_sum = Decimal("0.00")
            for sp in t_payments:
                sp_m = sp.payment_method
                sp_a = quantize_money(to_decimal(sp.amount or 0.0))
                if sp_m in sales_by_method:
                    sales_by_method[sp_m] += sp_a
                else:
                    sales_by_method[PaymentMethodEnum.CASH] += sp_a
                allocated_sum += sp_a
            if allocated_sum != g_amt:
                sales_by_method[PaymentMethodEnum.CASH] += quantize_money(g_amt - allocated_sum)
        elif p_meth in sales_by_method:
            sales_by_method[p_meth] += g_amt
        else:
            sales_by_method[PaymentMethodEnum.CASH] += g_amt

        tot_subtotal += quantize_money(to_decimal(t.subtotal))
        d_val = getattr(t, "discount_promo", None)
        if d_val is None:
            d_val = getattr(t, "discount_amount", 0.0)
        tot_discount += quantize_money(to_decimal(d_val or 0.0))

        tx_val = getattr(t, "tax", None)
        if tx_val is None:
            tx_val = getattr(t, "tax_amount", 0.0)
        tot_tax += quantize_money(to_decimal(tx_val or 0.0))

    # 2. Total HPP Hari Ini dari TransactionDetail.line_cost (dengan fallback ke Product.buy_price jika line_cost historis 0)
    tot_cogs = Decimal("0.00")
    if trx_ids:
        from app.models import Product
        # Chunk .in_() by 500 IDs to stay under SQLite's 999 SQL variable limit
        cogs_total = Decimal("0.00")
        for chunk_i in range(0, len(trx_ids), 500):
            chunk_ids = trx_ids[chunk_i:chunk_i + 500]
            cogs_part = db.query(
                func.coalesce(
                    func.sum(
                        case(
                            (
                                and_(TransactionDetail.line_cost != None, TransactionDetail.line_cost > Decimal("0.00")),
                                TransactionDetail.line_cost
                            ),
                            else_=(TransactionDetail.qty * func.coalesce(Product.buy_price, Decimal("0.00")))
                        )
                    ),
                    Decimal("0.00")
                )
            ).outerjoin(
                Product, Product.id == TransactionDetail.product_id
            ).filter(
                TransactionDetail.transaction_id.in_(chunk_ids)
            ).scalar()
            cogs_total += to_decimal(cogs_part or 0.0)
        tot_cogs = quantize_money(cogs_total)

    # 3. Data shift log / cash movement dari DailyClosing (atau fallback langsung ke ShiftLog/CashMovement jika tanggal terlewat belum di-EOD)
    dc = None
    if daily_closing_id:
        dc = db.query(DailyClosing).filter(DailyClosing.id == daily_closing_id).first()
    if not dc:
        dc = db.query(DailyClosing).filter(
            DailyClosing.store_id == store_id,
            DailyClosing.closing_date == closing_date
        ).first()
        if dc and not daily_closing_id:
            daily_closing_id = dc.id

    from app.models import ShiftLog, CashMovement, CashMovementTypeEnum, ShiftStatusEnum
    closed_statuses = [ShiftStatusEnum.CLOSED, ShiftStatusEnum.VERIFIED]
    day_shifts = db.query(ShiftLog).filter(
        ShiftLog.store_id == store_id,
        ShiftLog.status.in_(closed_statuses),
        ShiftLog.start_time >= start_dt,
        ShiftLog.start_time < next_day_dt,
    ).all()
    shift_ids = [s.id for s in day_shifts]
    if shift_ids:
        cm_rows = db.query(CashMovement).filter(CashMovement.shift_id.in_(shift_ids)).all()
    elif not dc:
        cm_rows = db.query(CashMovement).join(
            ShiftLog, ShiftLog.id == CashMovement.shift_id
        ).filter(
            ShiftLog.store_id == store_id,
            ShiftLog.status.in_(closed_statuses),
            CashMovement.created_at >= start_dt,
            CashMovement.created_at < next_day_dt,
        ).all()
    else:
        cm_rows = []

    ap_ar_exp = Decimal("0.00")
    ap_ar_inc = Decimal("0.00")
    raw_exp = Decimal("0.00")
    raw_inc = Decimal("0.00")
    for cm in cm_rows:
        cm_amt = quantize_money(to_decimal(cm.amount or 0.0))
        is_ap_ar = (cm.category or "").strip() in AP_AR_CASH_CATEGORIES
        if cm.movement_type in (CashMovementTypeEnum.EXPENSE, CashMovementTypeEnum.PAID_OUT):
            if is_ap_ar:
                ap_ar_exp += cm_amt
            else:
                raw_exp += cm_amt
        elif cm.movement_type == CashMovementTypeEnum.OTHER_INCOME:
            if is_ap_ar:
                ap_ar_inc += cm_amt
            else:
                raw_inc += cm_amt

    if dc:
        # AP/AR drawer cash already posts AP_PAYMENT/AR_PAYMENT journals in real time.
        shift_expenses = max(Decimal("0.00"), quantize_money(to_decimal(dc.total_expenses or 0.0)) - ap_ar_exp)
        shift_other_income = max(Decimal("0.00"), quantize_money(to_decimal(dc.total_other_income or 0.0)) - ap_ar_inc)
        shift_discrepancy = quantize_money(to_decimal(dc.total_discrepancy or 0.0))
    else:
        shift_expenses = raw_exp
        shift_other_income = raw_inc
        shift_discrepancy = quantize_money(
            sum((to_decimal(s.discrepancy_amount or 0.0) for s in day_shifts if s.status in closed_statuses), Decimal("0.00"))
        )

    # 4. Susun Baris Jurnal
    lines = []

    def _append_signed_line(code: str, signed_debit: Decimal, desc: str) -> None:
        if signed_debit > Decimal("0.00"):
            lines.append({"account_code": code, "debit": signed_debit, "credit": Decimal("0.00"), "description": desc})
        elif signed_debit < Decimal("0.00"):
            lines.append({"account_code": code, "debit": Decimal("0.00"), "credit": abs(signed_debit), "description": f"Koreksi {desc}"})

    # A. Kas & Penerimaan Penjualan (DEBIT, atau KREDIT bila negatif karena pembulatan/koreksi)
    _append_signed_line("1101", sales_by_method[PaymentMethodEnum.CASH], f"Penerimaan Kas Penjualan {closing_date}")
    _append_signed_line("1103", sales_by_method[PaymentMethodEnum.QRIS], f"Penerimaan Settlement QRIS {closing_date}")
    _append_signed_line("1104", sales_by_method[PaymentMethodEnum.DEBIT], f"Kliring Kartu Debit/Kredit {closing_date}")
    _append_signed_line("1201", sales_by_method[PaymentMethodEnum.CREDIT], f"Piutang Usaha Penjualan Tempo {closing_date}")
    _append_signed_line("6106", sales_by_method[PaymentMethodEnum.POINT], f"Beban Penukaran Poin Member Penjualan {closing_date}")

    # B. Diskon Penjualan (DEBIT - Pendapatan Kontra)
    _append_signed_line("4103", tot_discount, f"Diskon & Promosi Penjualan {closing_date}")

    # C. Penjualan Bruto (KREDIT - Akun 4101) & D. Utang PPN (KREDIT - Akun 2103)
    tot_sales_credit = quantize_money((tot_grand_total + tot_discount) - tot_tax)
    if tot_sales_credit > Decimal("0.00"):
        lines.append({
            "account_code": "4101",
            "debit": Decimal("0.00"),
            "credit": tot_sales_credit,
            "description": f"Pendapatan Penjualan Barang Bruto {closing_date}"
        })
    elif tot_sales_credit < Decimal("0.00"):
        lines.append({
            "account_code": "4101",
            "debit": abs(tot_sales_credit),
            "credit": Decimal("0.00"),
            "description": f"Koreksi Pendapatan Penjualan Barang Bruto {closing_date}"
        })

    # D. Pajak Transaksi PPN (KREDIT)
    if tot_tax > Decimal("0.00"):
        lines.append({
            "account_code": "2103",
            "debit": Decimal("0.00"),
            "credit": tot_tax,
            "description": f"Utang PPN Keluaran Transaksi {closing_date}"
        })

    # E. HPP & Persediaan Keluar
    if tot_cogs > Decimal("0.00"):
        lines.append({
            "account_code": "5101",
            "debit": tot_cogs,
            "credit": Decimal("0.00"),
            "description": f"HPP Penjualan Kasir {closing_date}"
        })
        lines.append({
            "account_code": "1301",
            "debit": Decimal("0.00"),
            "credit": tot_cogs,
            "description": f"Persediaan Keluar HPP {closing_date}"
        })

    # F. Beban Operasional Shift (PAID_OUT / EXPENSE)
    if shift_expenses > Decimal("0.00"):
        lines.append({
            "account_code": "6104",
            "debit": shift_expenses,
            "credit": Decimal("0.00"),
            "description": f"Beban Operasional Kasir {closing_date}"
        })
        lines.append({
            "account_code": "1101",
            "debit": Decimal("0.00"),
            "credit": shift_expenses,
            "description": f"Pengeluaran Kas Operasional {closing_date}"
        })

    # G. Pendapatan Lain-lain Shift (OTHER_INCOME)
    if shift_other_income > Decimal("0.00"):
        lines.append({
            "account_code": "1101",
            "debit": shift_other_income,
            "credit": Decimal("0.00"),
            "description": f"Penerimaan Kas Lain-lain {closing_date}"
        })
        lines.append({
            "account_code": "4201",
            "debit": Decimal("0.00"),
            "credit": shift_other_income,
            "description": f"Pendapatan Lain-lain Shift {closing_date}"
        })

    # H. Selisih Kas Fisik (Discrepancy)
    if shift_discrepancy < Decimal("0.00"):
        loss_val = abs(shift_discrepancy)
        lines.append({
            "account_code": "6201",
            "debit": loss_val,
            "credit": Decimal("0.00"),
            "description": f"Beban Selisih Kas Kurang {closing_date}"
        })
        lines.append({
            "account_code": "1101",
            "debit": Decimal("0.00"),
            "credit": loss_val,
            "description": f"Penyesuaian Fisik Kas Kurang {closing_date}"
        })
    elif shift_discrepancy > Decimal("0.00"):
        surplus_val = shift_discrepancy
        lines.append({
            "account_code": "1101",
            "debit": surplus_val,
            "credit": Decimal("0.00"),
            "description": f"Penyesuaian Fisik Kas Lebih {closing_date}"
        })
        lines.append({
            "account_code": "4202",
            "debit": Decimal("0.00"),
            "credit": surplus_val,
            "description": f"Pendapatan Selisih Kas Lebih {closing_date}"
        })

    # Jika hari ini tidak ada transaksi dan tidak ada kas movement sama sekali:
    if not lines:
        logger.info(f"Tidak ada transaksi penjualan atau kas pada tanggal {closing_date}. Lewati jurnal EOD.")
        return None

    return post_entry(
        db=db,
        store_id=store_id,
        entry_date=closing_date,
        source_type=JournalSourceTypeEnum.EOD_SALES,
        source_ref=ref_key,
        description=f"Batch Jurnal Penjualan & HPP EOD {closing_date}",
        lines=lines,
        created_by=user_id,
        daily_closing_id=daily_closing_id,
        allow_locked_period=allow_locked_period,
        rebuild_if_exists=rebuild_if_exists
    )


# =============================================================================
# B. REAL-TIME HOOKS (NON-POS TRANSACTIONS)
# =============================================================================
def _is_cash_goods_receipt(db: Session, receipt: Optional[GoodsReceipt]) -> bool:
    """
    Mengecek apakah penerimaan barang (BPB) berstatus tunai / cash settlement.
    Jika ada record AccountsPayable (utang), maka wajib dicatat ke 2101 Utang Usaha.
    Jika tidak ada record AccountsPayable dan (is_cash_settlement True, atau tanpa PO, atau PO CASH),
    maka dicatat ke 1101 Kas Tunai.
    """
    if not receipt:
        return False

    # Jika sudah ada record AccountsPayable untuk BPB ini, maka wajib ke 2101 Utang Usaha
    if getattr(receipt, "id", None):
        has_ap = db.query(AccountsPayable.id).filter(
            AccountsPayable.goods_receipt_id == receipt.id
        ).first()
        if has_ap:
            return False

    # Default konservatif: tanpa penanda tunai eksplisit, BPB dianggap utang usaha.
    # Penerimaan tanpa PO tidak otomatis tunai — kas hanya berkurang bila is_cash_settlement True.
    if getattr(receipt, "is_cash_settlement", None) is True:
        return True

    if not getattr(receipt, "po_id", None):
        return False

    po_ref = getattr(receipt, "purchase_order", None)
    if not po_ref and receipt.po_id:
        po_ref = db.query(PurchaseOrder).filter(PurchaseOrder.id == receipt.po_id).first()
    if po_ref and po_ref.payment_term:
        term_str = getattr(po_ref.payment_term, "value", str(po_ref.payment_term)).upper()
        if term_str == "CASH" or po_ref.payment_term == PaymentTermEnum.CASH:
            return True
    return False


def post_from_goods_receipt(
    db: Session,
    receipt: GoodsReceipt,
    user_id: int,
    allow_locked_period: bool = False
) -> Optional[JournalEntry]:
    """
    Jurnal Penerimaan Barang Supplier (Goods Receipt / BPB):
    D: 1301 Persediaan Barang Dagang (DPP)
    D: 1401 PPN Masukan (jika ada PPN > 0)
    K: 2101 Utang Usaha (Supplier) (jika TEMPO / default) atau 1101 Kas Tunai (jika PO CASH)
    """
    dpp_val = quantize_money(to_decimal(receipt.total_amount or 0.0))
    tax_val = quantize_money(to_decimal(getattr(receipt, "tax_amount", 0.0) or 0.0))
    grand_val = quantize_money(dpp_val + tax_val)

    if grand_val <= Decimal("0.00"):
        return None

    ref_key = receipt.receipt_no
    entry_dt = receipt.receipt_date.date() if isinstance(receipt.receipt_date, datetime) else (receipt.receipt_date or get_today_wib())

    is_cash_po = _is_cash_goods_receipt(db, receipt)
    credit_acc = "1101" if is_cash_po else "2101"
    credit_desc = (
        f"Pembayaran Tunai Pembelian BPB #{receipt.receipt_no}"
        if is_cash_po
        else f"Utang Usaha Supplier BPB #{receipt.receipt_no}"
    )

    lines = [
        {
            "account_code": "1301",
            "debit": dpp_val,
            "credit": Decimal("0.00"),
            "description": f"Penerimaan Persediaan BPB #{receipt.receipt_no}"
        }
    ]
    if tax_val > Decimal("0.00"):
        lines.append({
            "account_code": "1401",
            "debit": tax_val,
            "credit": Decimal("0.00"),
            "description": f"PPN Masukan BPB #{receipt.receipt_no}"
        })
    lines.append({
        "account_code": credit_acc,
        "debit": Decimal("0.00"),
        "credit": grand_val,
        "description": credit_desc
    })

    return post_entry(
        db=db,
        store_id=receipt.store_id,
        entry_date=entry_dt,
        source_type=JournalSourceTypeEnum.PURCHASE_RECEIPT,
        source_ref=ref_key,
        description=f"Penerimaan BPB #{receipt.receipt_no} dari Supplier ID {receipt.supplier_id}",
        lines=lines,
        created_by=user_id,
        allow_locked_period=allow_locked_period
    )


def post_from_purchase_return(
    db: Session,
    ret: PurchaseReturn,
    user_id: int,
    allow_locked_period: bool = False,
    ap_deduction: Optional[Decimal] = None,
    relieved_cost_total: Optional[Decimal] = None,
) -> Optional[JournalEntry]:
    """
    Jurnal Retur Pembelian ke Supplier:
    D: 2101 Utang Usaha (Supplier) (atau 1101 Kas Tunai jika BPB asal dari PO CASH tanpa AP)
    K: 1301 Persediaan Barang Dagang (DPP)
    K: 1401 PPN Masukan (Pembalikan PPN masukan jika ada > 0)
    """
    dpp_val = quantize_money(to_decimal(ret.total_amount or 0.0))
    tax_val = quantize_money(to_decimal(getattr(ret, "tax_amount", 0.0) or 0.0))
    grand_val = quantize_money(dpp_val + tax_val)

    if grand_val <= Decimal("0.00"):
        return None

    ref_key = ret.return_no
    entry_dt = ret.return_date or get_today_wib()

    gr_ref = getattr(ret, "goods_receipt", None)
    if not gr_ref and getattr(ret, "receipt_id", None):
        gr_ref = db.query(GoodsReceipt).filter(GoodsReceipt.id == ret.receipt_id).first()

    is_cash_ret = _is_cash_goods_receipt(db, gr_ref)
    eff_ap_ded = ap_deduction if ap_deduction is not None else getattr(ret, "ap_deduction_amount", None)
    lines = []
    if is_cash_ret:
        lines.append({
            "account_code": "1101",
            "debit": grand_val,
            "credit": Decimal("0.00"),
            "description": f"Pengembalian Kas Retur Pembelian #{ret.return_no}"
        })
    elif eff_ap_ded is not None:
        ap_cut = quantize_money(min(max(Decimal("0.00"), to_decimal(eff_ap_ded)), grand_val))
        cash_back = quantize_money(grand_val - ap_cut)
        if ap_cut > Decimal("0.00"):
            lines.append({
                "account_code": "2101",
                "debit": ap_cut,
                "credit": Decimal("0.00"),
                "description": f"Pengurangan Utang Retur Pembelian #{ret.return_no}"
            })
        if cash_back > Decimal("0.00"):
            lines.append({
                "account_code": "1101",
                "debit": cash_back,
                "credit": Decimal("0.00"),
                "description": f"Pengembalian Kas Kelebihan Retur Beli #{ret.return_no}"
            })
    else:
        lines.append({
            "account_code": "2101",
            "debit": grand_val,
            "credit": Decimal("0.00"),
            "description": f"Pengurangan Utang Retur Pembelian #{ret.return_no}"
        })

    inv_credit = (
        quantize_money(to_decimal(relieved_cost_total))
        if (relieved_cost_total is not None and to_decimal(relieved_cost_total) > Decimal("0.00"))
        else dpp_val
    )
    lines.append({
        "account_code": "1301",
        "debit": Decimal("0.00"),
        "credit": inv_credit,
        "description": f"Pengurangan Persediaan Retur Beli #{ret.return_no}"
    })
    cost_variance = quantize_money(dpp_val - inv_credit)
    if cost_variance > Decimal("0.00"):
        lines.append({
            "account_code": "5101",
            "debit": Decimal("0.00"),
            "credit": cost_variance,
            "description": f"Selisih HPP Retur Beli #{ret.return_no}"
        })
    elif cost_variance < Decimal("0.00"):
        lines.append({
            "account_code": "5101",
            "debit": abs(cost_variance),
            "credit": Decimal("0.00"),
            "description": f"Selisih HPP Retur Beli #{ret.return_no}"
        })
    if tax_val > Decimal("0.00"):
        lines.append({
            "account_code": "1401",
            "debit": Decimal("0.00"),
            "credit": tax_val,
            "description": f"Pembalikan PPN Masukan Retur Beli #{ret.return_no}"
        })

    return post_entry(
        db=db,
        store_id=ret.store_id,
        entry_date=entry_dt,
        source_type=JournalSourceTypeEnum.PURCHASE_RETURN,
        source_ref=ref_key,
        description=f"Retur Pembelian #{ret.return_no} ke Supplier ID {ret.supplier_id}",
        lines=lines,
        created_by=user_id,
        allow_locked_period=allow_locked_period
    )


def _resolve_payment_account(payment_method) -> tuple[str, str]:
    m_str = (payment_method.value if hasattr(payment_method, "value") else str(payment_method or "TRANSFER")).strip().upper()
    return {
        "CASH": ("1101", "Kas Tunai"),
        "TRANSFER": ("1102", "Bank"),
        "QRIS": ("1103", "Settlement QRIS"),
        "DEBIT": ("1104", "Kliring Kartu Debit/Kredit"),
    }.get(m_str, ("1102", "Bank"))


def _resolve_entry_date(raw_dt) -> date:
    if isinstance(raw_dt, datetime):
        return raw_dt.date()
    if isinstance(raw_dt, date):
        return raw_dt
    return get_today_wib()


def post_from_ap_payment(
    db: Session,
    installment: PayableInstallment,
    user_id: int,
    allow_locked_period: bool = False
) -> Optional[JournalEntry]:
    """
    Jurnal Pembayaran Utang Usaha (Accounts Payable Payment):
    D: 2101 Utang Usaha (Supplier) (sebesar pokok cicilan + diskon pelunasan)
    D: 6104 Beban Lain-lain (jika ada denda keterlambatan > 0)
    K: 1101/1102/1103/1104 sesuai metode bayar (sebesar kas keluar aktual + denda)
    K: 4201 Pendapatan Lain-lain (jika ada potongan/diskon pelunasan dari supplier > 0)
    """
    pay_amount = quantize_money(to_decimal(installment.amount or 0.0))
    disc_amount = quantize_money(to_decimal(getattr(installment, "discount_amount", 0.0) or 0.0))
    penalty_amount = quantize_money(to_decimal(getattr(installment, "penalty_amount", 0.0) or 0.0))

    ap_reduction = quantize_money(pay_amount + disc_amount)
    cash_outflow = quantize_money(pay_amount + penalty_amount)

    if ap_reduction <= Decimal("0.00") and cash_outflow <= Decimal("0.00"):
        return None

    credit_acc, credit_name = _resolve_payment_account(installment.payment_method)

    ap_rec = installment.payable
    if not ap_rec and installment.payable_id:
        ap_rec = db.query(AccountsPayable).filter(AccountsPayable.id == installment.payable_id).first()
    if not ap_rec or not ap_rec.store_id:
        raise ValueError(f"Record AccountsPayable/store_id untuk cicilan AP '{installment.installment_no}' tidak ditemukan!")
    store_id = ap_rec.store_id

    entry_dt = _resolve_entry_date(installment.payment_date)
    ref_key = installment.installment_no

    lines = []
    if ap_reduction > Decimal("0.00"):
        lines.append({
            "account_code": "2101",
            "debit": ap_reduction,
            "credit": Decimal("0.00"),
            "description": f"Pelunasan Utang Usaha No. {ref_key}"
        })
    if penalty_amount > Decimal("0.00"):
        lines.append({
            "account_code": "6104",
            "debit": penalty_amount,
            "credit": Decimal("0.00"),
            "description": f"Beban Denda Keterlambatan Utang No. {ref_key}"
        })
    if cash_outflow > Decimal("0.00"):
        lines.append({
            "account_code": credit_acc,
            "debit": Decimal("0.00"),
            "credit": cash_outflow,
            "description": f"Pengeluaran {credit_name} Bayar Utang No. {ref_key}"
        })
    if disc_amount > Decimal("0.00"):
        lines.append({
            "account_code": "4201",
            "debit": Decimal("0.00"),
            "credit": disc_amount,
            "description": f"Potongan Pelunasan Utang Supplier No. {ref_key}"
        })

    return post_entry(
        db=db,
        store_id=store_id,
        entry_date=entry_dt,
        source_type=JournalSourceTypeEnum.AP_PAYMENT,
        source_ref=ref_key,
        description=f"Pembayaran Utang Usaha #{ref_key}",
        lines=lines,
        created_by=user_id,
        allow_locked_period=allow_locked_period
    )


def post_from_ar_payment(
    db: Session,
    installment: ReceivableInstallment,
    user_id: int,
    allow_locked_period: bool = False
) -> Optional[JournalEntry]:
    """
    Jurnal Penerimaan Pelunasan Piutang Usaha (Accounts Receivable Payment):
    D: 1101 Kas Tunai / 1102 Bank (sebesar uang diterima)
    D: 4104 Potongan Penjualan (jika ada diskon pelunasan piutang > 0)
    K: 1201 Piutang Usaha (sebesar pengurangan pokok piutang: amount + discount_amount)
    Jika ada denda keterlambatan (penalty_amount > 0) yang menambah tagihan piutang:
    D: 1201 Piutang Usaha (sebesar penalty_amount)
    K: 4201 Pendapatan Lain-lain (sebesar penalty_amount)
    """
    pay_amount = quantize_money(to_decimal(installment.amount or 0.0))
    disc_amount = quantize_money(to_decimal(getattr(installment, "discount_amount", 0.0) or 0.0))
    penalty_amount = quantize_money(to_decimal(getattr(installment, "penalty_amount", 0.0) or 0.0))

    ar_reduction = quantize_money(pay_amount + disc_amount)
    if ar_reduction <= Decimal("0.00") and penalty_amount <= Decimal("0.00"):
        return None

    debit_acc, debit_name = _resolve_payment_account(installment.payment_method)

    ar_rec = installment.receivable
    if not ar_rec and installment.receivable_id:
        ar_rec = db.query(AccountsReceivable).filter(AccountsReceivable.id == installment.receivable_id).first()
    if not ar_rec or not ar_rec.store_id:
        raise ValueError(f"Record AccountsReceivable/store_id untuk cicilan AR '{installment.installment_no}' tidak ditemukan!")
    store_id = ar_rec.store_id

    entry_dt = _resolve_entry_date(installment.payment_date)
    ref_key = installment.installment_no

    lines = []
    if pay_amount > Decimal("0.00"):
        lines.append({
            "account_code": debit_acc,
            "debit": pay_amount,
            "credit": Decimal("0.00"),
            "description": f"Penerimaan {debit_name} Pelunasan Piutang No. {ref_key}"
        })
    if disc_amount > Decimal("0.00"):
        lines.append({
            "account_code": "4104",
            "debit": disc_amount,
            "credit": Decimal("0.00"),
            "description": f"Potongan Pelunasan Piutang Pelanggan No. {ref_key}"
        })
    if ar_reduction > Decimal("0.00"):
        lines.append({
            "account_code": "1201",
            "debit": Decimal("0.00"),
            "credit": ar_reduction,
            "description": f"Pengurangan Piutang Usaha No. {ref_key}"
        })
    if penalty_amount > Decimal("0.00"):
        lines.append({
            "account_code": "1201",
            "debit": penalty_amount,
            "credit": Decimal("0.00"),
            "description": f"Pembebanan Denda Keterlambatan Piutang No. {ref_key}"
        })
        lines.append({
            "account_code": "4201",
            "debit": Decimal("0.00"),
            "credit": penalty_amount,
            "description": f"Pendapatan Denda Keterlambatan Piutang No. {ref_key}"
        })

    return post_entry(
        db=db,
        store_id=store_id,
        entry_date=entry_dt,
        source_type=JournalSourceTypeEnum.AR_PAYMENT,
        source_ref=ref_key,
        description=f"Penerimaan Pelunasan Piutang #{ref_key}",
        lines=lines,
        created_by=user_id,
        allow_locked_period=allow_locked_period
    )


def post_from_sales_return(
    db: Session,
    sr: SalesReturn,
    user_id: int = 1,
    allow_locked_period: bool = False,
    point_refund_amount: Optional[Decimal] = None,
    ar_refund_amount: Optional[Decimal] = None,
) -> Optional[JournalEntry]:
    """
    Jurnal Pembalik Retur Penjualan:
    D: 4102 Retur Penjualan (nominal netto DPP retur)
    D: 2103 PPN Keluaran (nominal PPN yg dibatalkan, jika ada)
    K: 6106 Beban Penukaran Poin Member (sebesar pengembalian porsi poin, jika ada)
    K: 1101/1103/1104/1201 (sebesar pengembalian dana tunai/QRIS/EDC/piutang)
    Serta pemulihan persediaan: D 1301 Persediaan, K 5101 HPP
    """
    refund_total = quantize_money(to_decimal(sr.total_amount))
    if refund_total < Decimal("0.00"):
        refund_total = Decimal("0.00")

    pt_refund = quantize_money(
        to_decimal(point_refund_amount if point_refund_amount is not None else getattr(sr, "point_refund_amount", 0) or 0)
    )
    if pt_refund < Decimal("0.00"):
        pt_refund = Decimal("0.00")
    if pt_refund > refund_total:
        pt_refund = refund_total

    tax_return = quantize_money(to_decimal(getattr(sr, "tax_amount", 0.0)))
    # Jaga keseimbangan jurnal pada retur PPN inklusif berdiskon besar (refund_total < tax_return)
    if tax_return > refund_total:
        tax_return = refund_total
    net_revenue_return = max(Decimal("0.00"), quantize_money(refund_total - tax_return))

    # Hitung HPP barang yang kembali dari rincian retur (fallback TransactionDetail -> AvgCost -> Product.buy_price)
    cogs_recovery = Decimal("0.00")
    t_dets = db.query(TransactionDetail.product_id, TransactionDetail.unit_cost).filter(
        TransactionDetail.transaction_id == sr.transaction_id
    ).all() if sr.transaction_id else []
    cost_map = {td.product_id: to_decimal(td.unit_cost) for td in t_dets if td.unit_cost is not None}

    missing_cost_pids = []
    for d in sr.details:
        d_line_cost = getattr(d, "line_cost", None)
        d_u_cost = to_decimal(getattr(d, "unit_cost", 0) or 0)
        td_u_cost = cost_map.get(d.product_id, Decimal("0.00"))
        if (d_line_cost is None or to_decimal(d_line_cost) <= Decimal("0")) and d_u_cost <= Decimal("0") and td_u_cost <= Decimal("0"):
            missing_cost_pids.append(d.product_id)

    fallback_cost_map: Dict[int, Decimal] = {}
    if missing_cost_pids:
        from app.models import Product, ProductAvgCost
        uniq_pids = sorted(set(missing_cost_pids))
        for i in range(0, len(uniq_pids), 500):
            chunk = uniq_pids[i:i + 500]
            fb_rows = (
                db.query(Product.id, Product.buy_price, ProductAvgCost.avg_cost)
                .outerjoin(
                    ProductAvgCost,
                    and_(ProductAvgCost.product_id == Product.id, ProductAvgCost.store_id == sr.store_id),
                )
                .filter(Product.id.in_(chunk))
                .all()
            )
            for pid, bp, avg_c in fb_rows:
                avg_dec = to_decimal(avg_c or 0)
                fallback_cost_map[pid] = avg_dec if avg_dec > Decimal("0") else to_decimal(bp or 0)

    for d in sr.details:
        d_line_cost = getattr(d, "line_cost", None)
        if d_line_cost is not None and to_decimal(d_line_cost) > Decimal("0"):
            cogs_recovery += quantize_money(to_decimal(d_line_cost))
            continue
        d_u_cost = to_decimal(getattr(d, "unit_cost", 0) or 0)
        if d_u_cost > Decimal("0"):
            cogs_recovery += quantize_money(to_decimal(d.return_qty) * d_u_cost)
            continue
        u_cost = cost_map.get(d.product_id, Decimal("0.00"))
        if u_cost <= Decimal("0"):
            u_cost = fallback_cost_map.get(d.product_id, Decimal("0.00"))
        if u_cost > Decimal("0"):
            cogs_recovery += quantize_money(to_decimal(d.return_qty) * u_cost)

    if refund_total <= Decimal("0.00") and cogs_recovery <= Decimal("0.00"):
        return None

    entry_dt = sr.return_date or get_today_wib()
    ref_key = sr.return_no

    refund_meth = getattr(sr, "refund_method", None)
    if refund_meth is None and getattr(sr, "transaction", None) is not None:
        refund_meth = sr.transaction.payment_method
    meth_str = (refund_meth.value if hasattr(refund_meth, "value") else str(refund_meth or "CASH")).strip().upper()

    if meth_str == "POINT" and pt_refund == Decimal("0.00"):
        pt_refund = refund_total

    credit_acc = {
        "CASH": "1101",
        "TRANSFER": "1102",
        "QRIS": "1103",
        "CREDIT": "1201",
        "DEBIT": "1104",
    }.get(meth_str, "1104")

    lines = []
    if net_revenue_return > Decimal("0.00"):
        lines.append({
            "account_code": "4102",
            "debit": net_revenue_return,
            "credit": Decimal("0.00"),
            "description": f"Retur Penjualan Konsumen #{sr.return_no}"
        })
    if tax_return > Decimal("0.00"):
        lines.append({
            "account_code": "2103",
            "debit": tax_return,
            "credit": Decimal("0.00"),
            "description": f"Pembalikan PPN Keluaran Retur Jual #{sr.return_no}"
        })
    if pt_refund > Decimal("0.00"):
        lines.append({
            "account_code": "6106",
            "debit": Decimal("0.00"),
            "credit": pt_refund,
            "description": f"Pembalikan Beban Penukaran Poin Retur #{sr.return_no}"
        })

    non_pt_refund = quantize_money(refund_total - pt_refund)
    ar_raw = ar_refund_amount if ar_refund_amount is not None else (getattr(sr, "ar_refund_amount", 0) or 0)
    ar_ded = quantize_money(to_decimal(ar_raw))
    if ar_ded < Decimal("0.00"):
        ar_ded = Decimal("0.00")
    if ar_ded > non_pt_refund:
        ar_ded = non_pt_refund
    rem_refund = quantize_money(non_pt_refund - ar_ded)
    if ar_ded > Decimal("0.00"):
        lines.append({
            "account_code": "1201",
            "debit": Decimal("0.00"),
            "credit": ar_ded,
            "description": f"Pengurangan Piutang Usaha Retur #{sr.return_no}"
        })
    if rem_refund > Decimal("0.00"):
        lines.append({
            "account_code": credit_acc,
            "debit": Decimal("0.00"),
            "credit": rem_refund,
            "description": (
                f"Pengurangan Piutang Usaha Retur #{sr.return_no}"
                if credit_acc == "1201"
                else f"Pengembalian Kas/Dana Retur #{sr.return_no}"
            )
        })

    # Pemulihan persediaan bila HPP teridentifikasi
    if cogs_recovery > Decimal("0.00"):
        lines.append({
            "account_code": "1301",
            "debit": cogs_recovery,
            "credit": Decimal("0.00"),
            "description": f"Pemulihan Persediaan Masuk Retur #{sr.return_no}"
        })
        lines.append({
            "account_code": "5101",
            "debit": Decimal("0.00"),
            "credit": cogs_recovery,
            "description": f"Pengurangan HPP Retur Jual #{sr.return_no}"
        })

    return post_entry(
        db=db,
        store_id=sr.store_id,
        entry_date=entry_dt,
        source_type=JournalSourceTypeEnum.SALES_RETURN,
        source_ref=ref_key,
        description=f"Retur Penjualan Kasir #{sr.return_no}",
        lines=lines,
        created_by=user_id,
        allow_locked_period=allow_locked_period
    )


def post_from_stock_opname(
    db: Session,
    session_opname: StockOpnameSession,
    diff_amount: Decimal = Decimal("0.00"),
    user_id: int = 1,
    allow_locked_period: bool = False,
    deficit_amount: Optional[Decimal] = None,
    surplus_amount: Optional[Decimal] = None
) -> Optional[JournalEntry]:
    """
    Jurnal Penyesuaian Selisih Stock Opname:
    - Defisit Fisik: D 6201 Beban Selisih Persediaan, K 1301 Persediaan Barang Dagang
    - Surplus Fisik: D 1301 Persediaan Barang Dagang, K 4202 Pendapatan Surplus Persediaan
    """
    def_val = abs(quantize_money(to_decimal(deficit_amount or 0)))
    surp_val = abs(quantize_money(to_decimal(surplus_amount or 0)))

    # Fallback jika hanya diff_amount yang dikirim dari pemanggil legacy
    if def_val <= Decimal("0.00") and surp_val <= Decimal("0.00"):
        val = abs(quantize_money(to_decimal(diff_amount)))
        if val <= Decimal("0.00"):
            return None
        if to_decimal(diff_amount) < Decimal("0.00"):
            def_val = val
        else:
            surp_val = val

    entry_dt = session_opname.end_time.date() if session_opname.end_time else get_today_wib()
    ref_key = session_opname.opname_no

    lines = []
    if def_val > Decimal("0.00"):
        lines.append({
            "account_code": "6201",
            "debit": def_val,
            "credit": Decimal("0.00"),
            "description": f"Beban Defisit Stock Opname #{session_opname.opname_no}"
        })
        lines.append({
            "account_code": "1301",
            "debit": Decimal("0.00"),
            "credit": def_val,
            "description": f"Pengurangan Persediaan Fisik Opname #{session_opname.opname_no}"
        })
    if surp_val > Decimal("0.00"):
        lines.append({
            "account_code": "1301",
            "debit": surp_val,
            "credit": Decimal("0.00"),
            "description": f"Penambahan Persediaan Surplus Opname #{session_opname.opname_no}"
        })
        lines.append({
            "account_code": "4202",
            "debit": Decimal("0.00"),
            "credit": surp_val,
            "description": f"Pendapatan Surplus Stock Opname #{session_opname.opname_no}"
        })

    if not lines:
        return None

    return post_entry(
        db=db,
        store_id=session_opname.store_id,
        entry_date=entry_dt,
        source_type=JournalSourceTypeEnum.STOCK_OPNAME,
        source_ref=ref_key,
        description=f"Penyesuaian Fisik Stock Opname #{session_opname.opname_no}",
        lines=lines,
        created_by=user_id,
        allow_locked_period=allow_locked_period
    )


def post_from_single_stock_opname(
    db: Session,
    store_id: int,
    diff_amount: Decimal,
    reference_no: str,
    user_id: int,
    product_name: Optional[str] = None,
    allow_locked_period: bool = False
) -> Optional[JournalEntry]:
    """
    Jurnal Penyesuaian Selisih Stock Opname Manual (Single Item):
    - Defisit Fisik (diff_amount < 0):
      D: 6201 Beban Selisih Kas (Kerugian Selisih Persediaan)
      K: 1301 Persediaan Barang Dagang
    - Surplus Fisik (diff_amount > 0):
      D: 1301 Persediaan Barang Dagang
      K: 4202 Pendapatan Selisih Kas (Surplus Persediaan)
    """
    val = abs(quantize_money(to_decimal(diff_amount)))
    if val <= Decimal("0.00"):
        return None

    entry_dt = get_today_wib()
    ref_key = reference_no
    prod_label = f" ({product_name})" if product_name else ""

    if to_decimal(diff_amount) < Decimal("0.00"):
        lines = [
            {
                "account_code": "6201",
                "debit": val,
                "credit": Decimal("0.00"),
                "description": f"Beban Defisit Penyesuaian Stok #{reference_no}{prod_label}"
            },
            {
                "account_code": "1301",
                "debit": Decimal("0.00"),
                "credit": val,
                "description": f"Pengurangan Persediaan Fisik #{reference_no}{prod_label}"
            }
        ]
    else:
        lines = [
            {
                "account_code": "1301",
                "debit": val,
                "credit": Decimal("0.00"),
                "description": f"Penambahan Persediaan Surplus #{reference_no}{prod_label}"
            },
            {
                "account_code": "4202",
                "debit": Decimal("0.00"),
                "credit": val,
                "description": f"Pendapatan Surplus Penyesuaian Stok #{reference_no}{prod_label}"
            }
        ]

    return post_entry(
        db=db,
        store_id=store_id,
        entry_date=entry_dt,
        source_type=JournalSourceTypeEnum.STOCK_OPNAME,
        source_ref=ref_key,
        description=f"Penyesuaian Fisik Stok #{reference_no}{prod_label}",
        lines=lines,
        created_by=user_id,
        allow_locked_period=allow_locked_period
    )


# =============================================================================
# C. JURNAL SALDO AWAL (OPENING BALANCE) & TUTUP BUKU (EOM CLOSING)
# =============================================================================
def post_opening_balance(
    db: Session,
    store_id: int,
    year: int,
    lines: List[Dict[str, Any]],
    user_id: int
) -> JournalEntry:
    """
    Membuat Jurnal Saldo Awal per toko per tahun buku (source_type='OPENING_BALANCE'):
    Debit = Kredit (Kas, Bank, Persediaan, Piutang, Peralatan vs Utang, Modal 3101).
    """
    entry_dt = date(year, 1, 1)
    ref_key = f"INIT-{store_id}-{year}"

    return post_entry(
        db=db,
        store_id=store_id,
        entry_date=entry_dt,
        source_type=JournalSourceTypeEnum.OPENING_BALANCE,
        source_ref=ref_key,
        description=f"Saldo Awal Buku Besar Tahun {year}",
        lines=lines,
        created_by=user_id
    )


def post_eom_closing(
    db: Session,
    store_id: int,
    year: int,
    month: int,
    user_id: int,
    lock_store: bool = True,
    rebuild_if_exists: bool = False,
) -> Optional[JournalEntry]:
    """
    Eksekusi Jurnal Penutupan Bulanan (Closing Entries / EOM_CLOSING):
    Menggunakan pola Compound Closing Entry (Jurnal Penutup Majemuk Langsung).
    """
    import calendar
    _, last_day = calendar.monthrange(year, month)
    closing_dt = date(year, month, last_day)
    ref_key = f"EOM-{store_id}-{year}{month:02d}"

    # ⚡ CONC-EOM-001: Serialisasikan eksekusi tutup buku bulanan per toko agar bebas race condition
    if lock_store:
        from app.models import WarehouseStore
        db.query(WarehouseStore.id).filter(WarehouseStore.id == store_id).with_for_update().first()
    else:
        # Panggilan background/recalc: jangan pernah membuat jurnal EOM jika periode belum di-EOM resmi di MonthlyClosing!
        try:
            from app.models import MonthlyClosing, ClosingStatusEnum
            has_mc = db.query(MonthlyClosing.id).filter(
                MonthlyClosing.store_id == store_id,
                MonthlyClosing.period_year == year,
                MonthlyClosing.period_month == month,
                MonthlyClosing.status.in_([ClosingStatusEnum.LOCKED, ClosingStatusEnum.CLOSED])
            ).first() is not None
            if not has_mc:
                logger.info(f"[EOM] Lewati generate jurnal EOM {year}-{month:02d} toko #{store_id}: belum pernah ditutup buku di MonthlyClosing.")
                return None
        except Exception as ex_mc:
            logger.warning(f"[EOM] Gagal cek MonthlyClosing saat recalc toko #{store_id}: {ex_mc}")
            return None

    # Cek jika sudah pernah dibuat (Idempotent check pasca acquire lock)
    existing = db.query(JournalEntry).filter(
        JournalEntry.store_id == store_id,
        JournalEntry.source_type == JournalSourceTypeEnum.EOM_CLOSING,
        JournalEntry.source_ref == ref_key
    ).first()
    if existing and not rebuild_if_exists:
        return existing

    # Hitung saldo kumulatif pendapatan dan beban bulan ini
    start_dt = date(year, month, 1)
    end_dt = closing_dt

    # Ambil baris jurnal selama bulan ini (kecuali EOM_CLOSING)
    month_lines = db.query(
        Account.code,
        Account.account_type,
        Account.normal_balance,
        func.sum(JournalLine.debit).label("tot_debit"),
        func.sum(JournalLine.credit).label("tot_credit")
    ).join(
        JournalEntry, JournalLine.journal_entry_id == JournalEntry.id
    ).join(
        Account, JournalLine.account_id == Account.id
    ).filter(
        JournalLine.store_id == store_id,
        JournalEntry.entry_date >= start_dt,
        JournalEntry.entry_date <= end_dt,
        JournalEntry.source_type != JournalSourceTypeEnum.EOM_CLOSING,
        JournalEntry.status == JournalEntryStatusEnum.POSTED
    ).group_by(
        Account.code, Account.account_type, Account.normal_balance
    ).all()

    lines = []
    net_income = Decimal("0.00")

    for r in month_lines:
        code = r.code
        acc_type = r.account_type.value if hasattr(r.account_type, "value") else str(r.account_type)
        norm_bal = r.normal_balance.value if hasattr(r.normal_balance, "value") else str(r.normal_balance)
        d_val = quantize_money(to_decimal(r.tot_debit or 0))
        c_val = quantize_money(to_decimal(r.tot_credit or 0))

        # Hanya akun nominal (Pendapatan & Beban) yang ditutup pada akhir bulan!
        if acc_type == "PENDAPATAN":
            if norm_bal == "KREDIT":
                bal = c_val - d_val
                if bal > Decimal("0.00"):
                    lines.append({"account_code": code, "debit": bal, "credit": Decimal("0.00"), "description": f"Tutup Pendapatan {code}"})
                    net_income += bal
                elif bal < Decimal("0.00"):
                    lines.append({"account_code": code, "debit": Decimal("0.00"), "credit": abs(bal), "description": f"Tutup Pendapatan Negatif {code}"})
                    net_income += bal
            else:
                bal = d_val - c_val
                if bal > Decimal("0.00"):
                    lines.append({"account_code": code, "debit": Decimal("0.00"), "credit": bal, "description": f"Tutup Pendapatan Kontra {code}"})
                    net_income -= bal
                elif bal < Decimal("0.00"):
                    lines.append({"account_code": code, "debit": abs(bal), "credit": Decimal("0.00"), "description": f"Tutup Pendapatan Kontra Negatif {code}"})
                    net_income -= bal

        elif acc_type == "BEBAN":
            bal = d_val - c_val
            if bal > Decimal("0.00"):
                lines.append({"account_code": code, "debit": Decimal("0.00"), "credit": bal, "description": f"Tutup Beban {code}"})
                net_income -= bal
            elif bal < Decimal("0.00"):
                lines.append({"account_code": code, "debit": abs(bal), "credit": Decimal("0.00"), "description": f"Tutup Beban Negatif {code}"})
                net_income -= bal

    if not lines:
        logger.info(f"Tidak ada akun nominal (Pendapatan/Beban) untuk ditutup pada periode {year}-{month:02d}.")
        return None

    # Tutup saldo bersih laba/rugi ke Laba Ditahan (3301)
    if net_income > Decimal("0.00"):
        lines.append({
            "account_code": "3301",
            "debit": Decimal("0.00"),
            "credit": net_income,
            "description": f"Alokasi Laba Bersih Periode {year}-{month:02d} ke Laba Ditahan"
        })
    elif net_income < Decimal("0.00"):
        loss_val = abs(net_income)
        lines.append({
            "account_code": "3301",
            "debit": loss_val,
            "credit": Decimal("0.00"),
            "description": f"Pembebanan Rugi Bersih Periode {year}-{month:02d} ke Laba Ditahan"
        })

    return post_entry(
        db=db,
        store_id=store_id,
        entry_date=closing_dt,
        source_type=JournalSourceTypeEnum.EOM_CLOSING,
        source_ref=ref_key,
        description=f"Jurnal Penutupan Buku Periode {year}-{month:02d}",
        lines=lines,
        created_by=user_id,
        rebuild_if_exists=rebuild_if_exists,
        allow_inactive_accounts=True,
    )


# =============================================================================
# D. ENGINE REKALKULASI & PEMULIHAN JURNAL BUKU BESAR (GL SELF-HEALING)
# =============================================================================
def _unlock_eom_if_needed(db: Session, store_id: int, year: int, month: int, touched_months: set) -> bool:
    """
    Jika periode (year, month) terdaftar di MonthlyClosing (LOCKED/CLOSED),
    reverse sementara jurnal EOM agar backfill bisa masuk dan kembalikan True agar pemanggil
    menandai (year, month) ke touched_months SETELAH savepoint berhasil di-commit.
    """
    pair = (int(year), int(month))
    if pair in touched_months:
        return False

    from app.models import MonthlyClosing, ClosingStatusEnum
    has_closed_mc = False
    try:
        has_closed_mc = db.query(MonthlyClosing.id).filter(
            MonthlyClosing.store_id == store_id,
            MonthlyClosing.period_year == year,
            MonthlyClosing.period_month == month,
            MonthlyClosing.status.in_([ClosingStatusEnum.LOCKED, ClosingStatusEnum.CLOSED])
        ).first() is not None
    except Exception:
        has_closed_mc = False

    if not has_closed_mc:
        # Periode belum pernah di-EOM secara resmi.
        # Jika ada jurnal EOM orphan (misal sisa recalc sebelumnya), tandai reversed agar tidak memblokir sistem.
        orphan_eoms = db.query(JournalEntry).filter(
            JournalEntry.store_id == store_id,
            JournalEntry.period_year == year,
            JournalEntry.period_month == month,
            JournalEntry.source_type == JournalSourceTypeEnum.EOM_CLOSING,
            JournalEntry.status == JournalEntryStatusEnum.POSTED
        ).all()
        for oe in orphan_eoms:
            oe.status = JournalEntryStatusEnum.REVERSED
            oe.source_ref = f"{(oe.source_ref or '')[:45]}-REV-{oe.id}"[:60]
            oe.description = (oe.description or "") + " [ORPHAN-REVERSED-NO-MONTHLY-CLOSING]"
        if orphan_eoms:
            db.flush()
        return False

    old_eoms = db.query(JournalEntry).filter(
        JournalEntry.store_id == store_id,
        JournalEntry.period_year == year,
        JournalEntry.period_month == month,
        JournalEntry.source_type == JournalSourceTypeEnum.EOM_CLOSING,
        JournalEntry.status == JournalEntryStatusEnum.POSTED
    ).all()
    if old_eoms:
        for oe in old_eoms:
            oe.status = JournalEntryStatusEnum.REVERSED
            oe.source_ref = f"{(oe.source_ref or '')[:45]}-REV-{oe.id}"[:60]
            oe.description = (oe.description or "") + f" [UNLOCKED-REVERSED-FOR-RECALC]"
        db.flush()
    return True


def _iter_by_id_chunks(query, id_col, chunk_size: int = 500):
    """Iterasi keyset berbasis ID agar memori tetap O(chunk_size) dan aman di dalam savepoint."""
    last_id = 0
    while True:
        batch = query.filter(id_col > last_id).order_by(id_col.asc()).limit(chunk_size).all()
        if not batch:
            break
        last_id = batch[-1].id
        for row in batch:
            yield row


def recalculate_and_heal_financial_journals(
    db: Session,
    store_id: Optional[int] = None,
    start_from_date: Optional[date] = None,
    user_id: int = 1
) -> Dict[str, Any]:
    """
    ⚡ ENGINE REKALKULASI & BACKFILL BUKU BESAR (GL) UNTUK BULAN-BULAN YANG TERLEWAT:
    Memulihkan dan merekonstruksi seluruh jurnal akuntansi (JournalEntry & JournalLine)
    untuk transaksi pada bulan-bulan yang terlewat (baik yang sudah maupun belum di-EOD):
    1. Memastikan seluruh CoA default terdaftar.
    2. Mem-backfill HPP (unit_cost & line_cost) pada TransactionDetail historis yang bernilai 0.
    3. Mem-backfill jurnal dokumen non-POS (GoodsReceipt/BPB, PurchaseReturn, SalesReturn,
       PayableInstallment/AP, ReceivableInstallment/AR, StockOpnameSession) yang belum memiliki jurnal.
    4. Mem-backfill & menyinkronkan jurnal penjualan harian (EOD_SALES) untuk seluruh DailyClosing
       MAUPUN tanggal-tanggal di bulan-bulan lalu (< today) yang memiliki transaksi/shift selesai
       tetapi terlewat belum dilakukan EOD.
    5. Menyinkronkan ulang jurnal penutup EOM_CLOSING pada bulan-bulan yang telah ditutup buku
       agar saldo Laba Ditahan (3301) selalu klop dengan seluruh jurnal pada periode tersebut.
    """
    from app.models import (
        WarehouseStore, ShiftLog, ShiftStatusEnum,
        CashMovement, StockOpnameItem, OpnameStatusEnum, MonthlyClosing, ClosingStatusEnum
    )
    from app.services.account_seed import seed_default_chart_of_accounts

    seed_default_chart_of_accounts(db)
    today = get_today_wib()

    if store_id:
        store_ids = [store_id]
    else:
        store_ids = [r.id for r in db.query(WarehouseStore.id).order_by(WarehouseStore.id.asc()).all()]
        if not store_ids:
            store_ids = [1]

    healed_eod_journals = 0
    healed_doc_journals = 0
    refreshed_eom_journals = 0
    backfilled_cost_lines = 0

    bind_engine = db.get_bind()
    is_mysql = (bind_engine.dialect.name == "mysql") if bind_engine else False

    for sid in store_ids:
        # Kunci WarehouseStore selama rekalkulasi berlangsung agar EOD/EOM/POST lain tidak melihat state EOM REVERSED sementara
        db.query(WarehouseStore.id).filter(WarehouseStore.id == sid).with_for_update().first()
        touched_months = set()

        # Bersihkan seluruh JournalEntry EOM_CLOSING orphan (yang bulannya tidak memiliki MonthlyClosing LOCKED/CLOSED)
        try:
            valid_eom_periods = {
                (int(mc.period_year), int(mc.period_month))
                for mc in db.query(MonthlyClosing).filter(
                    MonthlyClosing.store_id == sid,
                    MonthlyClosing.status.in_([ClosingStatusEnum.LOCKED, ClosingStatusEnum.CLOSED])
                ).all()
            }
            posted_eoms = db.query(JournalEntry).filter(
                JournalEntry.store_id == sid,
                JournalEntry.source_type == JournalSourceTypeEnum.EOM_CLOSING,
                JournalEntry.status == JournalEntryStatusEnum.POSTED
            ).all()
            for pe in posted_eoms:
                if (int(pe.period_year), int(pe.period_month)) not in valid_eom_periods:
                    logger.warning(
                        f"[GL RECALC] Menemukan orphan EOM_CLOSING journal #{pe.id} (ref={pe.source_ref}, "
                        f"periode={pe.period_year}-{pe.period_month:02d}) tanpa MonthlyClosing. Melakukan auto-reversal!"
                    )
                    pe.status = JournalEntryStatusEnum.REVERSED
                    pe.source_ref = f"{(pe.source_ref or '')[:45]}-REV-{pe.id}"[:60]
                    pe.description = (pe.description or "") + " [ORPHAN-REVERSED-NO-MONTHLY-CLOSING]"
            db.flush()
        except Exception as ex_orph:
            logger.warning(f"[GL RECALC] Gagal scan orphan EOM_CLOSING toko #{sid}: {ex_orph}")

        # 1. Set-based SQL Backfill untuk TransactionDetail.line_cost == 0 (eksekusi <5ms, bebas loop ORM)
        try:
            if is_mysql:
                res_upd = db.execute(
                    text("""
                        UPDATE transaction_details td
                        JOIN transactions t ON t.id = td.transaction_id
                        JOIN products p ON p.id = td.product_id
                        LEFT JOIN product_avg_costs pac ON pac.product_id = td.product_id AND pac.store_id = t.store_id
                        SET
                          td.unit_cost = COALESCE(NULLIF(td.unit_cost, 0), NULLIF(pac.avg_cost, 0), p.buy_price, 0),
                          td.line_cost = ROUND(td.qty * COALESCE(NULLIF(td.unit_cost, 0), NULLIF(pac.avg_cost, 0), p.buy_price, 0), 2)
                        WHERE t.store_id = :sid AND (td.line_cost IS NULL OR td.line_cost <= 0)
                    """),
                    {"sid": sid}
                )
            else:
                res_upd = db.execute(
                    text("""
                        UPDATE transaction_details
                        SET
                          unit_cost = COALESCE(NULLIF(unit_cost, 0), (SELECT p.buy_price FROM products p WHERE p.id = transaction_details.product_id), 0),
                          line_cost = ROUND(qty * COALESCE(NULLIF(unit_cost, 0), (SELECT p.buy_price FROM products p WHERE p.id = transaction_details.product_id), 0), 2)
                        WHERE (line_cost IS NULL OR line_cost <= 0)
                          AND transaction_id IN (SELECT id FROM transactions WHERE store_id = :sid)
                    """),
                    {"sid": sid}
                )
            backfilled_cost_lines += int(getattr(res_upd, "rowcount", 0) or 0)
            db.flush()
        except Exception as ex_bf:
            logger.exception(f"[GL RECALC] Set-based cost backfill fallback: {ex_bf}")

        # Ambil set source_ref POSTED yang sudah ada per source_type di toko ini (1 query ringan)
        existing_refs_rows = db.query(JournalEntry.source_type, JournalEntry.source_ref).filter(
            JournalEntry.store_id == sid,
            JournalEntry.status == JournalEntryStatusEnum.POSTED,
        ).all()
        existing_refs = {(r.source_type, r.source_ref) for r in existing_refs_rows}

        # 2A. Backfill GoodsReceipt (BPB) — streaming keyset O(500) RAM
        existing_gr_refs = {ref for st, ref in existing_refs if st == JournalSourceTypeEnum.PURCHASE_RECEIPT}
        gr_q = db.query(GoodsReceipt).filter(GoodsReceipt.store_id == sid)
        if start_from_date:
            gr_q = gr_q.filter(GoodsReceipt.receipt_date >= start_from_date)
        for gr in _iter_by_id_chunks(gr_q, GoodsReceipt.id):
            if gr.receipt_no not in existing_gr_refs:
                try:
                    unlocked_pair = None
                    with db.begin_nested():
                        if gr.receipt_date and _unlock_eom_if_needed(db, sid, gr.receipt_date.year, gr.receipt_date.month, touched_months):
                            unlocked_pair = (gr.receipt_date.year, gr.receipt_date.month)
                        gr_user = getattr(gr, "user_id", None) or getattr(gr, "received_by", None) or user_id
                        je = post_from_goods_receipt(db=db, receipt=gr, user_id=gr_user, allow_locked_period=True)
                    if unlocked_pair:
                        touched_months.add(unlocked_pair)
                    if je:
                        existing_refs.add((JournalSourceTypeEnum.PURCHASE_RECEIPT, gr.receipt_no))
                        existing_gr_refs.add(gr.receipt_no)
                        healed_doc_journals += 1
                except Exception as ex_gr:
                    logger.exception(f"[GL RECALC] Skip BPB {gr.receipt_no}: {ex_gr}")

        # 2B. Backfill PurchaseReturn
        pr_q = db.query(PurchaseReturn).filter(PurchaseReturn.store_id == sid)
        if start_from_date:
            pr_q = pr_q.filter(PurchaseReturn.return_date >= start_from_date)
        for pr in _iter_by_id_chunks(pr_q, PurchaseReturn.id):
            if (JournalSourceTypeEnum.PURCHASE_RETURN, pr.return_no) not in existing_refs:
                try:
                    unlocked_pair = None
                    with db.begin_nested():
                        if pr.return_date and _unlock_eom_if_needed(db, sid, pr.return_date.year, pr.return_date.month, touched_months):
                            unlocked_pair = (pr.return_date.year, pr.return_date.month)
                        pr_user = getattr(pr, "user_id", None) or getattr(pr, "created_by", None) or user_id
                        je = post_from_purchase_return(db=db, ret=pr, user_id=pr_user, allow_locked_period=True)
                    if unlocked_pair:
                        touched_months.add(unlocked_pair)
                    if je:
                        existing_refs.add((JournalSourceTypeEnum.PURCHASE_RETURN, pr.return_no))
                        healed_doc_journals += 1
                except Exception as ex_pr:
                    logger.exception(f"[GL RECALC] Skip PurchaseReturn {pr.return_no}: {ex_pr}")

        # 2C. Backfill SalesReturn
        sr_q = db.query(SalesReturn).filter(SalesReturn.store_id == sid)
        if start_from_date:
            sr_q = sr_q.filter(SalesReturn.return_date >= start_from_date)
        for sr in _iter_by_id_chunks(sr_q, SalesReturn.id):
            if (JournalSourceTypeEnum.SALES_RETURN, sr.return_no) not in existing_refs:
                try:
                    unlocked_pair = None
                    with db.begin_nested():
                        if sr.return_date and _unlock_eom_if_needed(db, sid, sr.return_date.year, sr.return_date.month, touched_months):
                            unlocked_pair = (sr.return_date.year, sr.return_date.month)
                        sr_user = getattr(sr, "user_id", None) or getattr(sr, "processed_by", None) or user_id
                        je = post_from_sales_return(db=db, sr=sr, user_id=sr_user, allow_locked_period=True)
                    if unlocked_pair:
                        touched_months.add(unlocked_pair)
                    if je:
                        existing_refs.add((JournalSourceTypeEnum.SALES_RETURN, sr.return_no))
                        healed_doc_journals += 1
                except Exception as ex_sr:
                    logger.exception(f"[GL RECALC] Skip SalesReturn {sr.return_no}: {ex_sr}")

        # 2D. Backfill PayableInstallment (AP Payments)
        ap_inst_q = db.query(PayableInstallment).join(
            AccountsPayable, AccountsPayable.id == PayableInstallment.payable_id
        ).filter(AccountsPayable.store_id == sid)
        if start_from_date:
            ap_inst_q = ap_inst_q.filter(
                PayableInstallment.payment_date >= datetime.combine(start_from_date, datetime.min.time())
            )
        for inst in _iter_by_id_chunks(ap_inst_q, PayableInstallment.id):
            if (JournalSourceTypeEnum.AP_PAYMENT, inst.installment_no) not in existing_refs:
                try:
                    unlocked_pair = None
                    with db.begin_nested():
                        if inst.payment_date and _unlock_eom_if_needed(db, sid, inst.payment_date.year, inst.payment_date.month, touched_months):
                            unlocked_pair = (inst.payment_date.year, inst.payment_date.month)
                        inst_user = getattr(inst, "created_by", None) or user_id
                        je = post_from_ap_payment(db=db, installment=inst, user_id=inst_user, allow_locked_period=True)
                    if unlocked_pair:
                        touched_months.add(unlocked_pair)
                    if je:
                        existing_refs.add((JournalSourceTypeEnum.AP_PAYMENT, inst.installment_no))
                        healed_doc_journals += 1
                except Exception as ex_ap:
                    logger.exception(f"[GL RECALC] Skip AP Installment {inst.installment_no}: {ex_ap}")

        # 2E. Backfill ReceivableInstallment (AR Payments)
        ar_inst_q = db.query(ReceivableInstallment).join(
            AccountsReceivable, AccountsReceivable.id == ReceivableInstallment.receivable_id
        ).filter(AccountsReceivable.store_id == sid)
        if start_from_date:
            ar_inst_q = ar_inst_q.filter(
                ReceivableInstallment.payment_date >= datetime.combine(start_from_date, datetime.min.time())
            )
        for inst in _iter_by_id_chunks(ar_inst_q, ReceivableInstallment.id):
            if (JournalSourceTypeEnum.AR_PAYMENT, inst.installment_no) not in existing_refs:
                try:
                    unlocked_pair = None
                    with db.begin_nested():
                        if inst.payment_date and _unlock_eom_if_needed(db, sid, inst.payment_date.year, inst.payment_date.month, touched_months):
                            unlocked_pair = (inst.payment_date.year, inst.payment_date.month)
                        ar_user = getattr(inst, "created_by", None) or getattr(inst, "received_by", None) or user_id
                        je = post_from_ar_payment(db=db, installment=inst, user_id=ar_user, allow_locked_period=True)
                    if unlocked_pair:
                        touched_months.add(unlocked_pair)
                    if je:
                        existing_refs.add((JournalSourceTypeEnum.AR_PAYMENT, inst.installment_no))
                        healed_doc_journals += 1
                except Exception as ex_ar:
                    logger.exception(f"[GL RECALC] Skip AR Installment {inst.installment_no}: {ex_ar}")

        # 2F. Backfill StockOpnameSession (FINALIZED)
        op_q = db.query(StockOpnameSession).filter(
            StockOpnameSession.store_id == sid,
            StockOpnameSession.status == OpnameStatusEnum.FINALIZED
        )
        if start_from_date:
            op_q = op_q.filter(
                StockOpnameSession.start_time >= datetime.combine(start_from_date, datetime.min.time())
            )
        op_sessions = op_q.order_by(StockOpnameSession.start_time.asc(), StockOpnameSession.id.asc()).all()
        needed_op_ids = [s.id for s in op_sessions if (JournalSourceTypeEnum.STOCK_OPNAME, s.opname_no) not in existing_refs]
        diff_sums_map = {}
        if needed_op_ids:
            for chunk_i in range(0, len(needed_op_ids), 500):
                chunk_ops = needed_op_ids[chunk_i:chunk_i + 500]
                diff_rows = db.query(
                    StockOpnameItem.session_id,
                    func.coalesce(func.sum(case((StockOpnameItem.difference_amount > 0, StockOpnameItem.difference_amount), else_=0.0)), 0.0),
                    func.coalesce(func.sum(case((StockOpnameItem.difference_amount < 0, func.abs(StockOpnameItem.difference_amount)), else_=0.0)), 0.0),
                ).filter(
                    StockOpnameItem.session_id.in_(chunk_ops),
                    StockOpnameItem.is_counted == True
                ).group_by(StockOpnameItem.session_id).all()
                for r in diff_rows:
                    diff_sums_map[r[0]] = (r[1], r[2])

        for sess in op_sessions:
            if (JournalSourceTypeEnum.STOCK_OPNAME, sess.opname_no) not in existing_refs:
                try:
                    surp_raw, def_raw = diff_sums_map.get(sess.id, (0.0, 0.0))
                    surp_dec = quantize_money(to_decimal(surp_raw))
                    def_dec = quantize_money(to_decimal(def_raw))
                    if surp_dec > Decimal("0.00") or def_dec > Decimal("0.00"):
                        dt_op = sess.end_time.date() if sess.end_time else today
                        unlocked_pair = None
                        with db.begin_nested():
                            if _unlock_eom_if_needed(db, sid, dt_op.year, dt_op.month, touched_months):
                                unlocked_pair = (dt_op.year, dt_op.month)
                            je = post_from_stock_opname(
                                db=db,
                                session_opname=sess,
                                diff_amount=surp_dec - def_dec,
                                user_id=sess.finalized_by or sess.created_by or user_id,
                                allow_locked_period=True,
                                deficit_amount=def_dec,
                                surplus_amount=surp_dec,
                            )
                        if unlocked_pair:
                            touched_months.add(unlocked_pair)
                        if je:
                            existing_refs.add((JournalSourceTypeEnum.STOCK_OPNAME, sess.opname_no))
                            healed_doc_journals += 1
                except Exception as ex_op:
                    logger.exception(f"[GL RECALC] Skip StockOpname {sess.opname_no}: {ex_op}")

        # 3. Kumpulkan seluruh tanggal operasional (dari DailyClosing, Transaction, dan CashMovement)
        candidate_dates = set()
        dc_map = {}
        dc_q = db.query(DailyClosing).filter(DailyClosing.store_id == sid)
        if start_from_date:
            dc_q = dc_q.filter(DailyClosing.closing_date >= start_from_date)
        for dc in dc_q.all():
            if dc.closing_date:
                candidate_dates.add(dc.closing_date)
                dc_map[dc.closing_date] = dc.id

        trx_dates_q = db.query(func.date(Transaction.created_at).label("d")).filter(
            Transaction.store_id == sid,
            or_(Transaction.status.is_(None), Transaction.status != "VOID")
        )
        if start_from_date:
            trx_dates_q = trx_dates_q.filter(
                Transaction.created_at >= datetime.combine(start_from_date, datetime.min.time())
            )
        for r in trx_dates_q.group_by(func.date(Transaction.created_at)).all():
            if r.d:
                d_val = r.d if isinstance(r.d, date) else date.fromisoformat(str(r.d))
                if d_val < today or d_val in dc_map:
                    candidate_dates.add(d_val)

        cm_dates_q = db.query(func.date(CashMovement.created_at).label("d")).join(
            ShiftLog, ShiftLog.id == CashMovement.shift_id
        ).filter(
            ShiftLog.store_id == sid
        )
        if start_from_date:
            cm_dates_q = cm_dates_q.filter(
                CashMovement.created_at >= datetime.combine(start_from_date, datetime.min.time())
            )
        for r in cm_dates_q.group_by(func.date(CashMovement.created_at)).all():
            if r.d:
                d_val = r.d if isinstance(r.d, date) else date.fromisoformat(str(r.d))
                if d_val < today or d_val in dc_map:
                    candidate_dates.add(d_val)

        # Cari tanggal yang masih memiliki shift OPEN (jangan sentuh tanggal yang shift-nya masih aktif berjalan)
        open_shift_dates = set()
        for s_open in db.query(ShiftLog.start_time).filter(
            ShiftLog.store_id == sid,
            ShiftLog.status == ShiftStatusEnum.OPEN
        ).all():
            if s_open.start_time:
                open_shift_dates.add(s_open.start_time.date())

        # Batch query: daftar source_ref EOD_SALES POSTED yang sudah ada & yang sudah memiliki baris HPP (5101)
        existing_eod_refs = {ref for st, ref in existing_refs if st == JournalSourceTypeEnum.EOD_SALES}
        eod_refs_with_cogs = {
            r.source_ref
            for r in db.query(JournalEntry.source_ref)
            .join(JournalLine, JournalLine.journal_entry_id == JournalEntry.id)
            .join(Account, Account.id == JournalLine.account_id)
            .filter(
                JournalEntry.store_id == sid,
                JournalEntry.source_type == JournalSourceTypeEnum.EOD_SALES,
                JournalEntry.status == JournalEntryStatusEnum.POSTED,
                Account.code == "5101",
                JournalLine.debit > Decimal("0.00")
            ).all()
        }

        # Batch query: tanggal yang memiliki transaksi dengan HPP > 0
        dates_with_cogs = set()
        dates_with_cogs_q = db.query(
            func.date(Transaction.created_at).label("d"),
            func.coalesce(func.sum(TransactionDetail.line_cost), Decimal("0.00")).label("tot_c")
        ).join(
            Transaction, Transaction.id == TransactionDetail.transaction_id
        ).filter(
            Transaction.store_id == sid,
            or_(Transaction.status.is_(None), Transaction.status != "VOID")
        )
        if start_from_date:
            dates_with_cogs_q = dates_with_cogs_q.filter(
                Transaction.created_at >= datetime.combine(start_from_date, datetime.min.time())
            )
        for r_c in dates_with_cogs_q.group_by(func.date(Transaction.created_at)).all():
            if r_c.d and to_decimal(r_c.tot_c or 0) > Decimal("0.00"):
                d_val = r_c.d if isinstance(r_c.d, date) else date.fromisoformat(str(r_c.d))
                dates_with_cogs.add(d_val)

        for op_date in sorted(candidate_dates):
            if op_date in open_shift_dates and op_date not in dc_map:
                continue
            ref_key = f"EOD-{sid}-{op_date.strftime('%Y%m%d')}"
            need_post = (ref_key not in existing_eod_refs) or (
                (ref_key not in eod_refs_with_cogs) and (op_date in dates_with_cogs)
            )

            if need_post:
                try:
                    unlocked_pair = None
                    with db.begin_nested():
                        if _unlock_eom_if_needed(db, sid, op_date.year, op_date.month, touched_months):
                            unlocked_pair = (op_date.year, op_date.month)
                        je_eod = post_eod_batch(
                            db=db,
                            store_id=sid,
                            closing_date=op_date,
                            daily_closing_id=dc_map.get(op_date),
                            user_id=user_id,
                            allow_locked_period=True,
                            rebuild_if_exists=True
                        )
                    if unlocked_pair:
                        touched_months.add(unlocked_pair)
                    if je_eod:
                        existing_eod_refs.add(ref_key)
                        healed_eod_journals += 1
                except Exception as ex_eod:
                    logger.exception(f"[GL RECALC] Gagal post EOD batch {op_date} (store #{sid}): {ex_eod}")

        # Pastikan seluruh MonthlyClosing yang LOCKED/CLOSED juga memiliki EOM_CLOSING
        try:
            for mc in db.query(MonthlyClosing).filter(
                MonthlyClosing.store_id == sid,
                MonthlyClosing.status.in_([ClosingStatusEnum.LOCKED, ClosingStatusEnum.CLOSED])
            ).all():
                pair = (int(mc.period_year), int(mc.period_month))
                eom_ref = f"EOM-{sid}-{pair[0]}{pair[1]:02d}"
                if (JournalSourceTypeEnum.EOM_CLOSING, eom_ref) not in existing_refs:
                    touched_months.add(pair)
        except Exception as ex_scan:
            logger.warning(f"[GL RECALC] Gagal scan status MonthlyClosing toko #{sid}: {ex_scan}")

        # 4. Re-post EOM_CLOSING hanya untuk bulan yang disentuh DAN sah terdaftar di MonthlyClosing (LOCKED/CLOSED)
        try:
            valid_closed_months = {
                (int(mc.period_year), int(mc.period_month))
                for mc in db.query(MonthlyClosing).filter(
                    MonthlyClosing.store_id == sid,
                    MonthlyClosing.status.in_([ClosingStatusEnum.LOCKED, ClosingStatusEnum.CLOSED])
                ).all()
            }
        except Exception as ex_vcm:
            logger.warning(f"[GL RECALC] Gagal query MonthlyClosing valid toko #{sid}: {ex_vcm}")
            valid_closed_months = set()

        for yr, mo in sorted(touched_months & valid_closed_months):
            try:
                with db.begin_nested():
                    je_eom = post_eom_closing(
                        db=db, store_id=sid, year=yr, month=mo, user_id=user_id,
                        lock_store=False, rebuild_if_exists=True
                    )
                if je_eom:
                    refreshed_eom_journals += 1
            except Exception as ex_eom:
                logger.exception(f"[GL RECALC] Gagal refresh EOM {yr}-{mo:02d} (store #{sid}): {ex_eom}")

        db.commit()

    return {
        "status": "success",
        "store_id": store_id,
        "healed_eod_journals": healed_eod_journals,
        "healed_document_journals": healed_doc_journals,
        "refreshed_eom_journals": refreshed_eom_journals,
        "backfilled_cost_lines": backfilled_cost_lines,
        "total_journals_healed": healed_eod_journals + healed_doc_journals + refreshed_eom_journals
    }


def export_eod_journal_archive(
    db: Session,
    store_id: int,
    closing_date: date,
    journal_entry_id: Optional[int] = None
) -> Optional[str]:
    """
    ⚡ GEMINI.md Bab 6.2: Menyimpan file arsip fisik jurnal umum harian EOD ke format Microsoft Excel (.xlsx).
    Lokasi target: journals/<tahun>/<bulan>/JURNAL_<store_id>_<YYYYMMDD>.xlsx
    Best-effort: jika terjadi kegagalan penulisan file, catat ke log tanpa melempar exception agar EOD tidak rollback.
    """
    try:
        import openpyxl
        from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
        from openpyxl.utils import get_column_letter
    except ImportError:
        logger.warning("[EOD-ARCHIVE] Modul openpyxl tidak tersedia, melewati pembuatan arsip fisik jurnal harian.")
        return None

    try:
        je = None
        if journal_entry_id:
            je = db.query(JournalEntry).filter(JournalEntry.id == journal_entry_id).first()
        if not je:
            ref = f"EOD-{store_id}-{closing_date.strftime('%Y%m%d')}"
            je = db.query(JournalEntry).filter(
                JournalEntry.store_id == store_id,
                JournalEntry.source_ref == ref
            ).first()

        if not je:
            logger.warning(f"[EOD-ARCHIVE] Jurnal EOD untuk store #{store_id} tgl {closing_date} tidak ditemukan untuk diarsipkan.")
            return None

        lines = (
            db.query(JournalLine)
            .filter(JournalLine.journal_entry_id == je.id)
            .order_by(JournalLine.id.asc())
            .all()
        )
        if not lines:
            logger.warning(f"[EOD-ARCHIVE] Baris jurnal {je.entry_no} kosong, arsip tidak dibuat.")
            return None

        # Peta akun untuk nama akun
        account_ids = [l.account_id for l in lines if l.account_id]
        accounts_map = {}
        if account_ids:
            accounts_map = {
                a.id: a for a in db.query(Account).filter(Account.id.in_(account_ids)).all()
            }

        # Susun direktori journals/<tahun>/<bulan>/
        proj_root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
        year_str = f"{closing_date.year:04d}"
        month_str = f"{closing_date.month:02d}"
        target_dir = os.path.join(proj_root, "journals", year_str, month_str)
        try:
            os.makedirs(target_dir, exist_ok=True)
            test_f = os.path.join(target_dir, f".perm_test_{os.getpid()}_{uuid.uuid4().hex[:8]}")
            with open(test_f, "w") as tf:
                tf.write("")
            os.remove(test_f)
        except Exception:
            base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
            target_dir = os.path.join(base, ".tokoku", "journals", year_str, month_str)
            try:
                os.makedirs(target_dir, exist_ok=True, **({} if os.name == "nt" else {"mode": 0o700}))
            except Exception:
                import tempfile
                target_dir = tempfile.mkdtemp(prefix="tokoku_journals_")

        date_compact = closing_date.strftime("%Y%m%d")
        filename = f"JURNAL_{store_id}_{date_compact}.xlsx"
        target_file = os.path.join(target_dir, filename)

        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = f"Jurnal {date_compact}"

        # Styling
        font_title = Font(name="Segoe UI", size=13, bold=True, color="0F172A")
        font_meta = Font(name="Segoe UI", size=9, bold=False, color="475569")
        font_header = Font(name="Segoe UI", size=10, bold=True, color="FFFFFF")
        font_body = Font(name="Segoe UI", size=10, bold=False, color="0F172A")
        font_total = Font(name="Segoe UI", size=10, bold=True, color="0F172A")

        fill_header = PatternFill(start_color="0F766E", end_color="0F766E", fill_type="solid")
        fill_alt = PatternFill(start_color="F8FAFC", end_color="F8FAFC", fill_type="solid")
        fill_total = PatternFill(start_color="E2E8F0", end_color="E2E8F0", fill_type="solid")

        thin_border = Border(
            left=Side(style="thin", color="CBD5E1"),
            right=Side(style="thin", color="CBD5E1"),
            top=Side(style="thin", color="CBD5E1"),
            bottom=Side(style="thin", color="CBD5E1")
        )
        double_bottom_border = Border(
            left=Side(style="thin", color="CBD5E1"),
            right=Side(style="thin", color="CBD5E1"),
            top=Side(style="thin", color="CBD5E1"),
            bottom=Side(style="double", color="0F172A")
        )

        align_center = Alignment(horizontal="center", vertical="center")
        align_left = Alignment(horizontal="left", vertical="center")
        align_right = Alignment(horizontal="right", vertical="center")

        # Header Info Dokumen
        ws.merge_cells("A1:F1")
        ws["A1"] = "TOKOKU — ARSIP JURNAL UMUM TUTUP HARI (EOD)"
        ws["A1"].font = font_title
        ws["A1"].alignment = align_left

        status_val = getattr(je, "status", "POSTED")
        status_str = status_val.value if hasattr(status_val, "value") else str(status_val or "POSTED")
        ws.merge_cells("A2:F2")
        ws["A2"] = (
            f"Nomor Jurnal: {je.entry_no} | Toko ID: {store_id} | Tanggal Tutup: {closing_date.strftime('%Y-%m-%d')} | "
            f"Status: {status_str} | Arsip Dibuat: {get_now_wib_naive().strftime('%Y-%m-%d %H:%M:%S')}"
        )
        ws["A2"].font = font_meta
        ws["A2"].alignment = align_left

        headers = ["No", "Kode Akun", "Nama Akun", "Keterangan", "Debit (Rp)", "Kredit (Rp)"]
        ws.append([])  # Baris 3 kosong
        ws.append(headers)  # Baris 4 header tabel

        for col_idx in range(1, 7):
            cell = ws.cell(row=4, column=col_idx)
            cell.font = font_header
            cell.fill = fill_header
            cell.border = thin_border
            cell.alignment = align_center if col_idx in (1, 2) else (align_right if col_idx in (5, 6) else align_left)

        total_debit = Decimal("0.00")
        total_credit = Decimal("0.00")

        start_row = 5
        for idx, line in enumerate(lines, 1):
            cur_row = start_row + idx - 1
            acct = accounts_map.get(getattr(line, "account_id", None)) or getattr(line, "account", None)
            code_str = (acct.code if acct else "") or getattr(line, "account_code", "")
            name_str = (acct.name if acct else "") or getattr(line, "account_name", "-")
            deb_val = to_decimal(getattr(line, "debit", 0) or 0)
            cred_val = to_decimal(getattr(line, "credit", 0) or 0)
            total_debit += deb_val
            total_credit += cred_val

            from app.utils.spreadsheet import sanitize_spreadsheet_cell
            ws.append([
                idx,
                sanitize_spreadsheet_cell(code_str),
                sanitize_spreadsheet_cell(name_str),
                sanitize_spreadsheet_cell(getattr(line, "description", "-") or "-"),
                float(deb_val),
                float(cred_val)
            ])

            is_alt = (idx % 2 == 0)
            row_fill = fill_alt if is_alt else None

            for col_idx in range(1, 7):
                cell = ws.cell(row=cur_row, column=col_idx)
                cell.font = font_body
                cell.border = thin_border
                if row_fill:
                    cell.fill = row_fill

                if col_idx == 1:
                    cell.alignment = align_center
                elif col_idx == 2:
                    cell.alignment = align_center
                elif col_idx in (3, 4):
                    cell.alignment = align_left
                elif col_idx in (5, 6):
                    cell.alignment = align_right
                    cell.number_format = "#,##0.00"

        # Baris Total
        tot_row = start_row + len(lines)
        ws.append(["TOTAL", "", "", "Keseimbangan Jurnal GL", float(total_debit), float(total_credit)])
        for col_idx in range(1, 7):
            cell = ws.cell(row=tot_row, column=col_idx)
            cell.font = font_total
            cell.fill = fill_total
            cell.border = double_bottom_border
            if col_idx == 1:
                cell.alignment = align_center
            elif col_idx in (5, 6):
                cell.alignment = align_right
                cell.number_format = "#,##0.00"

        # Lebar Kolom Proporsional
        col_widths = {1: 6, 2: 14, 3: 34, 4: 42, 5: 18, 6: 18}
        for c_idx, width in col_widths.items():
            ws.column_dimensions[get_column_letter(c_idx)].width = width

        tmp_file = f"{target_file}.{os.getpid()}.{uuid.uuid4().hex[:8]}.tmp"
        try:
            wb.save(tmp_file)
            os.replace(tmp_file, target_file)
        except Exception:
            if os.path.exists(tmp_file):
                try:
                    os.remove(tmp_file)
                except OSError:
                    pass
            raise
        logger.info(f"[EOD-ARCHIVE] Arsip jurnal harian berhasil disimpan: {target_file}")
        return target_file
    except Exception as ex:
        logger.error(f"[EOD-ARCHIVE] Gagal membuat arsip jurnal fisik harian ({closing_date}): {ex}", exc_info=True)
        return None


# Alias untuk kompatibilitas pemanggilan modul sinkronisasi & EOD
post_eod_sales_journal = post_eod_batch

