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

import logging
import time
import uuid
from datetime import datetime, date
from decimal import Decimal
from typing import List, Dict, Any, Optional

from sqlalchemy.orm import Session
from sqlalchemy import func, and_, or_, case
from sqlalchemy.exc import IntegrityError
from app.timezone import get_today_wib

from app.models import (
    Account, JournalEntry, JournalLine,
    JournalSourceTypeEnum, JournalEntryStatusEnum,
    Transaction, TransactionDetail, DailyClosing, GoodsReceipt, PurchaseReturn,
    SalesReturn, PayableInstallment, ReceivableInstallment, StockOpnameSession,
    PaymentMethodEnum, User
)
from app.utils.money import to_decimal, quantize_money, ZERO_MONEY

logger = logging.getLogger("tokoku.accounting.journal")


def get_account_by_code(db: Session, code: str) -> Account:
    """Mengambil record akun berdasarkan kode atau error jika tidak terdaftar."""
    acc = db.query(Account).filter(Account.code == code).first()
    if not acc:
        # Jika database kosong (misal saat inisialisasi testing baru), semai akun default otomatis
        if db.query(Account).count() == 0:
            from app.services.account_seed import seed_default_chart_of_accounts
            seed_default_chart_of_accounts(db)
            acc = db.query(Account).filter(Account.code == code).first()

    if not acc:
        raise ValueError(f"Akun CoA dengan kode '{code}' tidak ditemukan di sistem!")
    if not acc.is_active:
        raise ValueError(f"Akun CoA '{code} - {acc.name}' sedang non-aktif!")
    return acc


def is_period_locked(db: Session, store_id: int, year: int, month: int) -> bool:
    """Mengecek apakah periode bulan & tahun tersebut sudah ditutup buku (EOM_CLOSING atau MonthlyClosing)."""
    # 1. Cek dari JournalEntry EOM_CLOSING
    closed_je = db.query(JournalEntry.id).filter(
        JournalEntry.store_id == store_id,
        JournalEntry.period_year == year,
        JournalEntry.period_month == month,
        JournalEntry.source_type == JournalSourceTypeEnum.EOM_CLOSING,
        JournalEntry.status == JournalEntryStatusEnum.POSTED
    ).first()
    if closed_je is not None:
        return True

    # 2. Cek dari MonthlyClosing record
    try:
        from app.models import MonthlyClosing, ClosingStatusEnum
        closed_mc = db.query(MonthlyClosing.id).filter(
            MonthlyClosing.store_id == store_id,
            MonthlyClosing.period_year == year,
            MonthlyClosing.period_month == month,
            MonthlyClosing.status.in_([ClosingStatusEnum.LOCKED, ClosingStatusEnum.CLOSED])
        ).first()
        return closed_mc is not None
    except Exception:
        return False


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
    is_adjustment: bool = False
) -> JournalEntry:
    """
    Engine inti pembukuan ganda (Double-Entry Booking):
    - Memvalidasi Debit == Kredit (Balance Invariant).
    - Memeriksa batas periode penutupan buku (Locked Period).
    - Idempoten: Jika transaksi asal sudah memiliki jurnal, return entry yang ada.
    """
    # 1. Cek Idempotensi
    existing = db.query(JournalEntry).filter(
        JournalEntry.store_id == store_id,
        JournalEntry.source_type == source_type,
        JournalEntry.source_ref == source_ref
    ).first()
    if existing:
        logger.info(f"Journal entry untuk ({store_id}, {source_type.value}, {source_ref}) sudah ada: {existing.entry_no}. Idempotent pass.")
        return existing

    # 2. Cek Kunci Periode
    p_year = entry_date.year
    p_month = entry_date.month
    if source_type != JournalSourceTypeEnum.EOM_CLOSING and is_period_locked(db, store_id, p_year, p_month):
        raise ValueError(
            f"Tidak dapat memposting jurnal ke periode {p_year}-{p_month:02d} karena periode telah ditutup buku (EOM LOCKED)!"
        )

    # 3. Validasi & Pengambilan Akun secara Batch (Anti N+1 Query)
    raw_codes = {str(l.get("account_code")).strip() for l in lines if l.get("account_code")}
    acc_map = {}
    if raw_codes:
        acc_rows = db.query(Account).filter(Account.code.in_(raw_codes)).all()
        if not acc_rows and db.query(Account).count() == 0:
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

        if d_val > Decimal("0.00") and c_val > Decimal("0.00"):
            raise ValueError(f"Baris jurnal index {idx} tidak valid: tidak boleh memiliki debit dan kredit sekaligus!")

        acc_code = str(l.get("account_code") or "").strip()
        if not acc_code:
            raise ValueError(f"Baris jurnal index {idx} tidak memiliki account_code!")

        acc = acc_map.get(acc_code)
        if not acc:
            # Fallback jika ada akun yang belum terpetakan
            acc = get_account_by_code(db, acc_code)
            acc_map[acc_code] = acc

        if not acc.is_active:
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

    # 4. Generate Nomor Dokumen Jurnal Bebas Benturan (Collision-Free)
    today_str = entry_date.strftime("%Y%m%d")
    seq_count = db.query(JournalEntry).filter(
        JournalEntry.store_id == store_id,
        JournalEntry.entry_date == entry_date
    ).count() + 1

    s_code = source_type.value[:3]
    time_ms = int(time.time() * 1000) % 1000
    salt = uuid.uuid4().hex[:4].upper()
    entry_no = f"JE-{store_id}-{today_str}-{s_code}-{seq_count:04d}-{time_ms:03d}-{salt}"

    # 5. Persistensi Header & Lines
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
        created_at=datetime.now()
    )
    savepoint = db.begin_nested()
    try:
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
    daily_closing_id: int,
    user_id: int
) -> JournalEntry:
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
    if existing:
        return existing

    # 1. Query Agregat Transaksi Hari Ini (prioritaskan transaksi yang terikat pada closing ini)
    start_dt = datetime.combine(closing_date, datetime.min.time())
    end_dt = datetime.combine(closing_date, datetime.max.time())

    trxs = []
    if daily_closing_id:
        trxs = db.query(Transaction).filter(
            Transaction.daily_closing_id == daily_closing_id
        ).all()

    if not trxs:
        trxs_query = db.query(Transaction).filter(
            Transaction.store_id == store_id,
            Transaction.created_at >= start_dt,
            Transaction.created_at <= end_dt
        )
        trxs = trxs_query.all()

    trx_ids = [t.id for t in trxs]

    sales_by_method = {
        PaymentMethodEnum.CASH: Decimal("0.00"),
        PaymentMethodEnum.QRIS: Decimal("0.00"),
        PaymentMethodEnum.DEBIT: Decimal("0.00"),
        PaymentMethodEnum.CREDIT: Decimal("0.00"),
    }

    tot_grand_total = Decimal("0.00")
    tot_subtotal = Decimal("0.00")
    tot_discount = Decimal("0.00")
    tot_tax = Decimal("0.00")

    for t in trxs:
        g_amt = quantize_money(to_decimal(t.grand_total))
        tot_grand_total += g_amt
        p_meth = t.payment_method
        if p_meth in sales_by_method:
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

    # 2. Total HPP Hari Ini dari TransactionDetail.line_cost
    tot_cogs = Decimal("0.00")
    if trx_ids:
        cogs_sum = db.query(
            func.coalesce(func.sum(TransactionDetail.line_cost), Decimal("0.00"))
        ).filter(
            TransactionDetail.transaction_id.in_(trx_ids)
        ).scalar()
        tot_cogs = quantize_money(to_decimal(cogs_sum or 0.0))

    # 3. Data shift log / cash movement dari DailyClosing
    dc = db.query(DailyClosing).filter(DailyClosing.id == daily_closing_id).first()
    shift_expenses = quantize_money(to_decimal(dc.total_expenses if dc else 0.0))
    shift_other_income = quantize_money(to_decimal(dc.total_other_income if dc else 0.0))
    shift_discrepancy = quantize_money(to_decimal(dc.total_discrepancy if dc else 0.0))

    # 4. Susun Baris Jurnal
    lines = []

    # A. Kas & Penerimaan Penjualan (DEBIT)
    if sales_by_method[PaymentMethodEnum.CASH] > Decimal("0.00"):
        lines.append({
            "account_code": "1101",
            "debit": sales_by_method[PaymentMethodEnum.CASH],
            "credit": Decimal("0.00"),
            "description": f"Penerimaan Kas Penjualan {closing_date}"
        })
    if sales_by_method[PaymentMethodEnum.QRIS] > Decimal("0.00"):
        lines.append({
            "account_code": "1103",
            "debit": sales_by_method[PaymentMethodEnum.QRIS],
            "credit": Decimal("0.00"),
            "description": f"Penerimaan Settlement QRIS {closing_date}"
        })
    if sales_by_method[PaymentMethodEnum.DEBIT] > Decimal("0.00"):
        lines.append({
            "account_code": "1104",
            "debit": sales_by_method[PaymentMethodEnum.DEBIT],
            "credit": Decimal("0.00"),
            "description": f"Kliring Kartu Debit/Kredit {closing_date}"
        })
    if sales_by_method[PaymentMethodEnum.CREDIT] > Decimal("0.00"):
        lines.append({
            "account_code": "1201",
            "debit": sales_by_method[PaymentMethodEnum.CREDIT],
            "credit": Decimal("0.00"),
            "description": f"Piutang Usaha Penjualan Tempo {closing_date}"
        })

    # B. Diskon Penjualan (DEBIT - Pendapatan Kontra)
    if tot_discount > Decimal("0.00"):
        lines.append({
            "account_code": "4103",
            "debit": tot_discount,
            "credit": Decimal("0.00"),
            "description": f"Diskon & Promosi Penjualan {closing_date}"
        })

    # C. Penjualan Bruto (KREDIT - Akun 4101) & D. Utang PPN (KREDIT - Akun 2103)
    # Total hak bruto penerimaan toko = Penerimaan (grand_total) + Diskon Penjualan (discount_promo).
    # Dari total bruto ini, sebesar tot_tax dialokasikan ke Utang PPN Keluaran (2103),
    # dan sisanya adalah Pendapatan Penjualan Barang Bruto (4101) milik toko (DPP).
    # Formulasi ini menjamin Invarian Akuntansi Mutlak (Total Debit == Total Kredit)
    # berlaku konsisten baik untuk mode harga eksklusif maupun inklusif PPN.
    tot_sales_credit = quantize_money((tot_grand_total + tot_discount) - tot_tax)
    if tot_sales_credit > Decimal("0.00"):
        lines.append({
            "account_code": "4101",
            "debit": Decimal("0.00"),
            "credit": tot_sales_credit,
            "description": f"Pendapatan Penjualan Barang Bruto {closing_date}"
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
        daily_closing_id=daily_closing_id
    )


# =============================================================================
# B. REAL-TIME HOOKS (NON-POS TRANSACTIONS)
# =============================================================================
def post_from_goods_receipt(db: Session, receipt: GoodsReceipt, user_id: int) -> Optional[JournalEntry]:
    """
    Jurnal Penerimaan Barang Supplier (Goods Receipt / BPB):
    D: 1301 Persediaan Barang Dagang (DPP)
    D: 1502 PPN Masukan (jika ada PPN > 0)
    K: 2101 Utang Usaha (Supplier) (Grand Total)
    """
    dpp_val = quantize_money(to_decimal(receipt.total_amount or 0.0))
    tax_val = quantize_money(to_decimal(getattr(receipt, "tax_amount", 0.0) or 0.0))
    grand_val = quantize_money(dpp_val + tax_val)

    if grand_val <= Decimal("0.00"):
        return None

    ref_key = receipt.receipt_no
    entry_dt = receipt.receipt_date.date() if isinstance(receipt.receipt_date, datetime) else (receipt.receipt_date or get_today_wib())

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
            "account_code": "1502",
            "debit": tax_val,
            "credit": Decimal("0.00"),
            "description": f"PPN Masukan BPB #{receipt.receipt_no}"
        })
    lines.append({
        "account_code": "2101",
        "debit": Decimal("0.00"),
        "credit": grand_val,
        "description": f"Utang Usaha Supplier BPB #{receipt.receipt_no}"
    })

    return post_entry(
        db=db,
        store_id=receipt.store_id,
        entry_date=entry_dt,
        source_type=JournalSourceTypeEnum.PURCHASE_RECEIPT,
        source_ref=ref_key,
        description=f"Penerimaan BPB #{receipt.receipt_no} dari Supplier ID {receipt.supplier_id}",
        lines=lines,
        created_by=user_id
    )


def post_from_purchase_return(db: Session, ret: PurchaseReturn, user_id: int) -> Optional[JournalEntry]:
    """
    Jurnal Retur Pembelian ke Supplier:
    D: 2101 Utang Usaha (Supplier) (Grand Total)
    K: 1301 Persediaan Barang Dagang (DPP)
    K: 1502 PPN Masukan (Pembalikan PPN masukan jika ada > 0)
    """
    dpp_val = quantize_money(to_decimal(ret.total_amount or 0.0))
    tax_val = quantize_money(to_decimal(getattr(ret, "tax_amount", 0.0) or 0.0))
    grand_val = quantize_money(dpp_val + tax_val)

    if grand_val <= Decimal("0.00"):
        return None

    ref_key = ret.return_no
    entry_dt = ret.return_date or get_today_wib()

    lines = [
        {
            "account_code": "2101",
            "debit": grand_val,
            "credit": Decimal("0.00"),
            "description": f"Pengurangan Utang Retur Pembelian #{ret.return_no}"
        },
        {
            "account_code": "1301",
            "debit": Decimal("0.00"),
            "credit": dpp_val,
            "description": f"Pengurangan Persediaan Retur Beli #{ret.return_no}"
        }
    ]
    if tax_val > Decimal("0.00"):
        lines.append({
            "account_code": "1502",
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
        created_by=user_id
    )


def post_from_ap_payment(db: Session, installment: PayableInstallment, user_id: int) -> Optional[JournalEntry]:
    """
    Jurnal Pembayaran Utang Usaha (Accounts Payable Payment):
    D: 2101 Utang Usaha (Supplier)
    K: 1101 Kas Tunai / 1102 Bank
    """
    pay_amount = quantize_money(to_decimal(installment.amount or 0.0))
    if pay_amount <= Decimal("0.00"):
        return None

    # Tentukan akun kredit (Kas / Bank)
    is_cash = installment.payment_method == PaymentMethodEnum.CASH
    credit_acc = "1101" if is_cash else "1102"
    credit_name = "Kas Tunai" if is_cash else "Bank"

    ap_rec = installment.payable
    if not ap_rec and installment.payable_id:
        from app.models import AccountsPayable
        ap_rec = db.query(AccountsPayable).filter(AccountsPayable.id == installment.payable_id).first()
    store_id = ap_rec.store_id if ap_rec else 1

    entry_dt = installment.payment_date.date() if isinstance(installment.payment_date, datetime) else get_today_wib()
    ref_key = installment.installment_no

    lines = [
        {
            "account_code": "2101",
            "debit": pay_amount,
            "credit": Decimal("0.00"),
            "description": f"Pelunasan Utang Usaha No. {ref_key}"
        },
        {
            "account_code": credit_acc,
            "debit": Decimal("0.00"),
            "credit": pay_amount,
            "description": f"Pengeluaran {credit_name} Bayar Utang No. {ref_key}"
        }
    ]

    return post_entry(
        db=db,
        store_id=store_id,
        entry_date=entry_dt,
        source_type=JournalSourceTypeEnum.AP_PAYMENT,
        source_ref=ref_key,
        description=f"Pembayaran Utang Usaha #{ref_key}",
        lines=lines,
        created_by=user_id
    )


def post_from_ar_payment(db: Session, installment: ReceivableInstallment, user_id: int) -> Optional[JournalEntry]:
    """
    Jurnal Penerimaan Pelunasan Piutang Usaha (Accounts Receivable Payment):
    D: 1101 Kas Tunai / 1102 Bank
    K: 1201 Piutang Usaha
    """
    pay_amount = quantize_money(to_decimal(installment.amount or 0.0))
    if pay_amount <= Decimal("0.00"):
        return None

    is_cash = installment.payment_method == PaymentMethodEnum.CASH
    debit_acc = "1101" if is_cash else "1102"
    debit_name = "Kas Tunai" if is_cash else "Bank"

    ar_rec = installment.receivable
    if not ar_rec and installment.receivable_id:
        from app.models import AccountsReceivable
        ar_rec = db.query(AccountsReceivable).filter(AccountsReceivable.id == installment.receivable_id).first()
    store_id = ar_rec.store_id if ar_rec else 1

    entry_dt = installment.payment_date.date() if isinstance(installment.payment_date, datetime) else get_today_wib()
    ref_key = installment.installment_no

    lines = [
        {
            "account_code": debit_acc,
            "debit": pay_amount,
            "credit": Decimal("0.00"),
            "description": f"Penerimaan {debit_name} Pelunasan Piutang No. {ref_key}"
        },
        {
            "account_code": "1201",
            "debit": Decimal("0.00"),
            "credit": pay_amount,
            "description": f"Pengurangan Piutang Usaha No. {ref_key}"
        }
    ]

    return post_entry(
        db=db,
        store_id=store_id,
        entry_date=entry_dt,
        source_type=JournalSourceTypeEnum.AR_PAYMENT,
        source_ref=ref_key,
        description=f"Penerimaan Pelunasan Piutang #{ref_key}",
        lines=lines,
        created_by=user_id
    )


def post_from_sales_return(db: Session, sr: SalesReturn, user_id: int) -> JournalEntry:
    """
    Jurnal Retur Penjualan Kasir:
    1. Pengembalian Dana / Nilai Jual:
       D: 4102 Retur Penjualan (Pendapatan Kontra)
       K: 1101 Kas Tunai (atau akun sesuai refund_method)
    2. Pemulihan Persediaan & HPP:
       D: 1301 Persediaan Barang Dagang
       K: 5101 Harga Pokok Penjualan (HPP)
    """
    refund_total = quantize_money(to_decimal(sr.total_amount or 0.0))
    if refund_total <= Decimal("0.00"):
        return None

    # Hitung total pemulihan HPP dari detail barang yang diretur
    cogs_recovery = Decimal("0.00")
    for d in sr.details:
        # Ambil unit_cost dari TransactionDetail nota asal jika ada
        t_det = db.query(TransactionDetail).filter(
            TransactionDetail.transaction_id == sr.transaction_id,
            TransactionDetail.product_id == d.product_id
        ).first()
        u_cost = t_det.unit_cost if (t_det and t_det.unit_cost and t_det.unit_cost > Decimal("0")) else Decimal("0.00")
        if u_cost > Decimal("0"):
            cogs_recovery += quantize_money(to_decimal(d.return_qty) * u_cost)

    entry_dt = sr.return_date or get_today_wib()
    ref_key = sr.return_no

    refund_meth = getattr(sr, "refund_method", PaymentMethodEnum.CASH) or PaymentMethodEnum.CASH
    credit_acc = "1101" if refund_meth == PaymentMethodEnum.CASH else ("1103" if refund_meth == PaymentMethodEnum.QRIS else "1104")

    lines = [
        {
            "account_code": "4102",
            "debit": refund_total,
            "credit": Decimal("0.00"),
            "description": f"Retur Penjualan Konsumen #{sr.return_no}"
        },
        {
            "account_code": credit_acc,
            "debit": Decimal("0.00"),
            "credit": refund_total,
            "description": f"Pengembalian Kas/Dana Retur #{sr.return_no}"
        }
    ]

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
        created_by=user_id
    )


def post_from_stock_opname(
    db: Session,
    session_opname: StockOpnameSession,
    diff_amount: Decimal,
    user_id: int
) -> JournalEntry:
    """
    Jurnal Penyesuaian Selisih Stock Opname:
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

    entry_dt = session_opname.end_time.date() if session_opname.end_time else get_today_wib()
    ref_key = session_opname.opname_no

    if diff_amount < Decimal("0.00"):
        lines = [
            {
                "account_code": "6201",
                "debit": val,
                "credit": Decimal("0.00"),
                "description": f"Beban Defisit Stock Opname #{session_opname.opname_no}"
            },
            {
                "account_code": "1301",
                "debit": Decimal("0.00"),
                "credit": val,
                "description": f"Pengurangan Persediaan Fisik Opname #{session_opname.opname_no}"
            }
        ]
    else:
        lines = [
            {
                "account_code": "1301",
                "debit": val,
                "credit": Decimal("0.00"),
                "description": f"Penambahan Persediaan Surplus Opname #{session_opname.opname_no}"
            },
            {
                "account_code": "4202",
                "debit": Decimal("0.00"),
                "credit": val,
                "description": f"Pendapatan Surplus Stock Opname #{session_opname.opname_no}"
            }
        ]

    return post_entry(
        db=db,
        store_id=session_opname.store_id,
        entry_date=entry_dt,
        source_type=JournalSourceTypeEnum.STOCK_OPNAME,
        source_ref=ref_key,
        description=f"Penyesuaian Fisik Stock Opname #{session_opname.opname_no}",
        lines=lines,
        created_by=user_id
    )


def post_from_single_stock_opname(
    db: Session,
    store_id: int,
    diff_amount: Decimal,
    reference_no: str,
    user_id: int,
    product_name: Optional[str] = None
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

    if diff_amount < Decimal("0.00"):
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
        created_by=user_id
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
    user_id: int
) -> JournalEntry:
    """
    Eksekusi Jurnal Penutupan Bulanan (Closing Entries / EOM_CLOSING):
    Menggunakan pola Compound Closing Entry (Jurnal Penutup Majemuk Langsung):
    1. Menutup Akun Pendapatan (4101, 4201, 4202) -> Debit sebesar saldo kredit berjalan.
    2. Menutup Akun Pendapatan Kontra (4102, 4103, 4104) -> Kredit sebesar saldo debit berjalan.
    3. Menutup Akun HPP & Beban (5101, 6101-6105, 6201) -> Kredit sebesar saldo debit berjalan.
    4. Mengalokasikan selisih bersih (Laba/Rugi Bersih) langsung ke Akun 3301 Laba Ditahan
       (Kredit jika Laba Bersih, Debit jika Rugi Bersih).
    
    Catatan Arsitektur:
    Akun perantara 3201 (Ikhtisar Laba Rugi) dipertahankan di CoA untuk kompatibilitas standar
    akuntansi manual/pelaporan, namun sistem terkomputerisasi TOKOKU mengonsolidasikan mutasi
    nominal langsung ke 3301 dalam satu jurnal atomik untuk memastikan efisiensi dan rekonsiliasi
    Laporan Perubahan Ekuitas yang deterministik.
    """
    import calendar
    _, last_day = calendar.monthrange(year, month)
    closing_dt = date(year, month, last_day)
    ref_key = f"EOM-{store_id}-{year}{month:02d}"

    # ⚡ CONC-EOM-001: Serialisasikan eksekusi tutup buku bulanan per toko agar bebas race condition
    from app.models import WarehouseStore
    db.query(WarehouseStore.id).filter(WarehouseStore.id == store_id).with_for_update().first()

    # Cek jika sudah pernah dibuat (Idempotent check pasca acquire lock)
    existing = db.query(JournalEntry).filter(
        JournalEntry.store_id == store_id,
        JournalEntry.source_type == JournalSourceTypeEnum.EOM_CLOSING,
        JournalEntry.source_ref == ref_key
    ).first()
    if existing:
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
                # Saldo pendapatan murni (Kredit > Debit)
                bal = c_val - d_val
                if bal > Decimal("0.00"):
                    lines.append({"account_code": code, "debit": bal, "credit": Decimal("0.00"), "description": f"Tutup Pendapatan {code}"})
                    net_income += bal
            else:
                # Pendapatan kontra (Debit > Kredit, e.g. Retur & Diskon)
                bal = d_val - c_val
                if bal > Decimal("0.00"):
                    lines.append({"account_code": code, "debit": Decimal("0.00"), "credit": bal, "description": f"Tutup Pendapatan Kontra {code}"})
                    net_income -= bal

        elif acc_type == "BEBAN":
            bal = d_val - c_val
            if bal > Decimal("0.00"):
                lines.append({"account_code": code, "debit": Decimal("0.00"), "credit": bal, "description": f"Tutup Beban {code}"})
                net_income -= bal

    if not lines:
        logger.info(f"Tidak ada akun nominal (Pendapatan/Beban) untuk ditutup pada periode {year}-{month:02d}.")
        return None

    # Tutup saldo bersih laba/rugi ke Laba Ditahan (3301)
    if net_income > Decimal("0.00"):
        # Laba Bersih: Kredit ke Laba Ditahan (3301)
        lines.append({
            "account_code": "3301",
            "debit": Decimal("0.00"),
            "credit": net_income,
            "description": f"Alokasi Laba Bersih Periode {year}-{month:02d} ke Laba Ditahan"
        })
    elif net_income < Decimal("0.00"):
        # Rugi Bersih: Debit ke Laba Ditahan (3301)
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
        created_by=user_id
    )
