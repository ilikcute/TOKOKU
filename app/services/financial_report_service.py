"""
⚡ FINANCIAL REPORTING ENGINE (LAPORAN KEUANGAN BACKOFFICE TOKOKU)
=============================================================================
Mengimplementasikan 5 Laporan Keuangan Pokok Berbasis General Ledger (GL):
1. Neraca Saldo (Trial Balance)
2. Laporan Posisi Keuangan (Neraca / Balance Sheet)
3. Laporan Laba Rugi (Income Statement / P&L)
4. Laporan Perubahan Ekuitas (Statement of Changes in Equity)
5. Laporan Arus Kas (Cash Flow Statement - Metode Langsung)
6. Catatan Atas Laporan Keuangan (CALK / Notes to Financial Statements)

Sesuai standar akuntansi ritel Indonesia (ISTILAHAKUNTANSI.md & PLAN_LAPORAN_KEUANGAN_BACKOFFICE.md).
Prinsip: Laporan Keuangan hanya membaca GL (journal_entries & journal_lines).
=============================================================================
"""

import logging
from datetime import date, datetime
from decimal import Decimal
from typing import Dict, List, Any, Optional

from sqlalchemy.orm import Session, selectinload
from sqlalchemy import func, or_, text

from app.models import (
    Account,
    AccountTypeEnum,
    NormalBalanceEnum,
    JournalEntry,
    JournalLine,
    JournalSourceTypeEnum,
    JournalEntryStatusEnum,
    AccountsPayable,
    AccountsReceivable,
    DebtStatusEnum,
    Transaction,
)
from app.utils.money import to_decimal, quantize_money, ZERO_MONEY
from app.utils.timezone import get_today_wib

logger = logging.getLogger("tokoku.accounting.reports")


# =============================================================================
# HELPER: CUTOVER COSTING DATE (TEMUAN #2 TRANSPARANSI ESTIMASI HPP)
# =============================================================================
def get_costing_cutover_date(db: Session) -> date:
    """
    Mengambil tanggal resmi cutover / aktivasi Moving Average Costing (MIG-127).
    Jika periode laporan mencakup transaksi sebelum tanggal ini, nilai HPP & margin
    disajikan dengan catatan/badge estimasi karena menggunakan snapshot harga beli
    saat migrasi dijalankan.

    Prioritas pencarian:
    1. schema_migrations WHERE version = 'MIG-127' -> applied_at.date()
    2. product_avg_costs -> MIN(updated_at).date()
    3. Fallback: date(2026, 10, 12) (tanggal rilis Milestone 1 Costing Engine)
    """
    # 1. Cek dari schema_migrations
    try:
        row = db.execute(text("SELECT applied_at FROM schema_migrations WHERE version = 'MIG-127' LIMIT 1")).fetchone()
        if row and row[0]:
            val = row[0]
            if isinstance(val, (datetime, date)):
                return val.date() if isinstance(val, datetime) else val
            if isinstance(val, str):
                return datetime.fromisoformat(val.replace("Z", "")).date()
    except Exception:
        pass

    # 2. Cek dari product_avg_costs
    try:
        row = db.execute(text("SELECT MIN(updated_at) FROM product_avg_costs")).fetchone()
        if row and row[0]:
            val = row[0]
            if isinstance(val, (datetime, date)):
                return val.date() if isinstance(val, datetime) else val
            if isinstance(val, str):
                return datetime.fromisoformat(val.replace("Z", "")).date()
    except Exception:
        pass

    # 3. Fallback default deployment
    return date(2026, 10, 12)


# =============================================================================
# HELPER: SALDO NORMAL & AGREGASI AKUN
# =============================================================================
def get_account_balances(
    db: Session,
    as_of_date: Optional[date] = None,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    store_id: Optional[int] = None,
    account_types: Optional[List[AccountTypeEnum]] = None,
    exclude_source_types: Optional[List[JournalSourceTypeEnum]] = None
) -> Dict[str, Dict[str, Any]]:
    """
    Menghitung agregat mutasi debit, kredit, dan saldo normal per akun dari journal_lines.
    
    Saldo Normal per akun:
    - DEBIT (Aset, Beban, Akun Kontra Ekuitas/Pendapatan): Σ Debit - Σ Kredit
    - KREDIT (Kewajiban, Ekuitas, Pendapatan, Akun Kontra Aset): Σ Kredit - Σ Debit
    
    Akun kontra (misal 1502 Akumulasi Penyusutan dengan normal_balance KREDIT pada tipe ASET,
    atau 4102 Retur Penjualan dengan normal_balance DEBIT pada tipe PENDAPATAN)
    secara otomatis menghasilkan nilai yang tepat tanpa perhitungan ganda.
    """
    accounts_q = db.query(Account)
    if account_types:
        accounts_q = accounts_q.filter(Account.account_type.in_(account_types))
    accounts = accounts_q.order_by(Account.code.asc()).all()

    # Query sum debit dan sum credit dari journal_lines
    lines_q = db.query(
        JournalLine.account_id,
        func.coalesce(func.sum(JournalLine.debit), Decimal("0.00")).label("total_debit"),
        func.coalesce(func.sum(JournalLine.credit), Decimal("0.00")).label("total_credit")
    ).join(
        JournalEntry, JournalEntry.id == JournalLine.journal_entry_id
    ).filter(
        JournalEntry.status == JournalEntryStatusEnum.POSTED
    )

    if store_id:
        lines_q = lines_q.filter(JournalEntry.store_id == store_id)

    if as_of_date:
        lines_q = lines_q.filter(JournalEntry.entry_date <= as_of_date)

    if start_date:
        lines_q = lines_q.filter(JournalEntry.entry_date >= start_date)

    if end_date:
        lines_q = lines_q.filter(JournalEntry.entry_date <= end_date)

    if exclude_source_types:
        lines_q = lines_q.filter(~JournalEntry.source_type.in_(exclude_source_types))

    lines_agg = lines_q.group_by(JournalLine.account_id).all()
    agg_map = {r.account_id: (to_decimal(r.total_debit), to_decimal(r.total_credit)) for r in lines_agg}

    result = {}
    for acc in accounts:
        tot_deb, tot_cred = agg_map.get(acc.id, (ZERO_MONEY, ZERO_MONEY))
        # Tetap sertakan akun non-aktif bila memiliki mutasi agar Neraca/Laba Rugi tetap seimbang
        if not acc.is_active and tot_deb == ZERO_MONEY and tot_cred == ZERO_MONEY:
            continue
        
        # Hitung saldo normal
        if acc.normal_balance == NormalBalanceEnum.DEBIT:
            balance = quantize_money(tot_deb - tot_cred)
        else:
            balance = quantize_money(tot_cred - tot_deb)

        result[acc.code] = {
            "account_id": acc.id,
            "code": acc.code,
            "name": acc.name,
            "account_type": acc.account_type,
            "normal_balance": acc.normal_balance,
            "report_group": acc.report_group,
            "is_cash": acc.is_cash,
            "debit_mutation": quantize_money(tot_deb),
            "credit_mutation": quantize_money(tot_cred),
            "normal_balance_amount": balance
        }

    return result


# =============================================================================
# 1. NERACA SALDO (TRIAL BALANCE)
# =============================================================================
def get_trial_balance(
    db: Session,
    as_of_date: Optional[date] = None,
    store_id: Optional[int] = None
) -> Dict[str, Any]:
    """
    Menyusun Neraca Saldo per tanggal tertentu:
    Memverifikasi keseimbangan mutlak: Total Mutasi Debit == Total Mutasi Kredit.
    """
    as_of = as_of_date or get_today_wib()
    acc_map = get_account_balances(db, as_of_date=as_of, store_id=store_id)

    rows = []
    tot_debit_mut = ZERO_MONEY
    tot_credit_mut = ZERO_MONEY
    tot_ending_debit = ZERO_MONEY
    tot_ending_credit = ZERO_MONEY

    for code, data in acc_map.items():
        deb_mut = data["debit_mutation"]
        cred_mut = data["credit_mutation"]
        norm_amt = data["normal_balance_amount"]

        tot_debit_mut += deb_mut
        tot_credit_mut += cred_mut

        ending_debit = norm_amt if data["normal_balance"] == NormalBalanceEnum.DEBIT else ZERO_MONEY
        ending_credit = norm_amt if data["normal_balance"] == NormalBalanceEnum.KREDIT else ZERO_MONEY

        tot_ending_debit += ending_debit
        tot_ending_credit += ending_credit

        rows.append({
            "code": data["code"],
            "name": data["name"],
            "account_type": data["account_type"].value,
            "report_group": data["report_group"],
            "debit_mutation": deb_mut,
            "credit_mutation": cred_mut,
            "normal_balance": data["normal_balance"].value,
            "ending_balance": norm_amt,
            "ending_debit": ending_debit,
            "ending_credit": ending_credit,
        })

    is_balanced = abs(tot_debit_mut - tot_credit_mut) <= Decimal("0.01")

    return {
        "as_of_date": as_of,
        "store_id": store_id,
        "total_debit_mutation": quantize_money(tot_debit_mut),
        "total_credit_mutation": quantize_money(tot_credit_mut),
        "total_ending_debit": quantize_money(tot_ending_debit),
        "total_ending_credit": quantize_money(tot_ending_credit),
        "is_balanced": is_balanced,
        "rows": rows
    }


# =============================================================================
# 2. LAPORAN LABA RUGI (INCOME STATEMENT / P&L)
# =============================================================================
def get_income_statement(
    db: Session,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    store_id: Optional[int] = None,
    consolidated: bool = False
) -> Dict[str, Any]:
    """
    Menyusun Laporan Laba Rugi untuk rentang periode tertentu:
    1. Pendapatan Usaha Bruto (4101)
    2. Pendapatan Usaha Kontra: Retur Penjualan (4102), Diskon (4103), Potongan (4104)
    3. Pendapatan Usaha Netto = Bruto - (Retur + Diskon + Potongan)
    4. Harga Pokok Penjualan (HPP 5101)
    5. Laba Kotor = Pendapatan Usaha Netto - HPP
    6. Beban Usaha (Beban Gaji 6101, Sewa 6102, Listrik 6103, Penyusutan 6105)
    7. Laba Usaha (Operasional) = Laba Kotor - Beban Usaha
    8. Pendapatan & Beban Lain-lain (4201, 4202 vs 6104, 6201)
    9. Laba/Rugi Bersih = Laba Usaha + Pendapatan Lain - Beban Lain
    """
    effective_store_id = None if consolidated else store_id
    today = get_today_wib()
    s_date = start_date or date(today.year, today.month, 1)
    e_date = end_date or today

    # Ambil saldo akun nominal (PENDAPATAN dan BEBAN) pada periode berjalan.
    # ⚡ PENTING: Kecualikan jurnal penutup bulanan (EOM_CLOSING) agar laporan Laba Rugi
    # bulan-bulan yang sudah lewat / sudah ditutup buku tetap menampilkan nilai pendapatan,
    # HPP, dan beban operasional riil (tidak ter-nol-kan oleh jurnal penutup EOM).
    acc_map = get_account_balances(
        db=db,
        start_date=s_date,
        end_date=e_date,
        store_id=effective_store_id,
        account_types=[AccountTypeEnum.PENDAPATAN, AccountTypeEnum.BEBAN],
        exclude_source_types=[JournalSourceTypeEnum.EOM_CLOSING]
    )

    # 1. Komponen Pendapatan Usaha
    gross_sales = acc_map.get("4101", {}).get("normal_balance_amount", ZERO_MONEY)
    sales_returns = acc_map.get("4102", {}).get("normal_balance_amount", ZERO_MONEY)  # Debit (kontra)
    sales_discounts = acc_map.get("4103", {}).get("normal_balance_amount", ZERO_MONEY)  # Debit (kontra)
    sales_allowance = acc_map.get("4104", {}).get("normal_balance_amount", ZERO_MONEY)  # Debit (kontra)

    total_sales_deductions = quantize_money(sales_returns + sales_discounts + sales_allowance)
    net_sales = quantize_money(gross_sales - total_sales_deductions)

    # 2. HPP & Laba Kotor (5101 + akun HPP custom 51xx lainnya)
    cogs = acc_map.get("5101", {}).get("normal_balance_amount", ZERO_MONEY)
    for code in sorted(acc_map):
        if code != "5101" and code.startswith("51") and acc_map[code]["account_type"] == AccountTypeEnum.BEBAN:
            d_item = acc_map[code]
            val = -d_item["normal_balance_amount"] if d_item["normal_balance"] == NormalBalanceEnum.KREDIT else d_item["normal_balance_amount"]
            cogs = quantize_money(cogs + val)
    gross_profit = quantize_money(net_sales - cogs)

    # 3. Beban Usaha Operasional (standar + seluruh akun BEBAN custom non-HPP/non-6104/non-62xx)
    opex_std = ["6101", "6102", "6103", "6105", "6106"]
    other_inc_std = ["4201", "4202"]
    other_exp_std = ["6104", "6201"]
    handled_rev = {"4101", "4102", "4103", "4104", *other_inc_std}
    handled_exp = {*opex_std, *other_exp_std}

    def _collect_group(codes):
        rows, total = [], ZERO_MONEY
        for c in codes:
            item = acc_map.get(c)
            if not item:
                continue
            val = item["normal_balance_amount"]
            if item["account_type"] == AccountTypeEnum.PENDAPATAN and item["normal_balance"] == NormalBalanceEnum.DEBIT:
                val = -val
            elif item["account_type"] == AccountTypeEnum.BEBAN and item["normal_balance"] == NormalBalanceEnum.KREDIT:
                val = -val
            total += val
            rows.append({"code": item["code"], "name": item["name"], "amount": val})
        return rows, total

    extra_opex = [
        c for c in sorted(acc_map)
        if acc_map[c]["account_type"] == AccountTypeEnum.BEBAN
        and c not in handled_exp and not c.startswith("51") and not c.startswith("62")
    ]
    operating_expenses_rows, tot_operating_expenses = _collect_group([*opex_std, *extra_opex])
    operating_income = quantize_money(gross_profit - tot_operating_expenses)

    # 4. Pendapatan & Beban Lain-lain (termasuk akun PENDAPATAN / 62xx custom)
    extra_other_inc = [
        c for c in sorted(acc_map)
        if acc_map[c]["account_type"] == AccountTypeEnum.PENDAPATAN and c not in handled_rev
    ]
    other_income_rows, tot_other_income = _collect_group([*other_inc_std, *extra_other_inc])

    extra_other_exp = [
        c for c in sorted(acc_map)
        if acc_map[c]["account_type"] == AccountTypeEnum.BEBAN and c not in handled_exp and c.startswith("62")
    ]
    other_expenses_rows, tot_other_expenses = _collect_group([*other_exp_std, *extra_other_exp])

    net_income = quantize_money(operating_income + tot_other_income - tot_other_expenses)

    # 5. Pengecekan Periode Transisi Costing (Temuan #2)
    cutover_date = get_costing_cutover_date(db)
    is_costing_estimated = bool(s_date < cutover_date)
    costing_disclaimer = (
        f"Catatan: Periode laporan mencakup transaksi sebelum implementasi Moving Average Costing ({cutover_date.strftime('%d/%m/%Y')}). "
        f"Nilai HPP dan Laba Kotor untuk transaksi historis dihitung menggunakan estimasi harga beli produk saat bootstrap migrasi."
        if is_costing_estimated else None
    )

    pending_q = db.query(
        func.count(Transaction.id).label("cnt"),
        func.coalesce(func.sum(Transaction.grand_total), Decimal("0.00")).label("tot"),
    ).filter(
        Transaction.daily_closing_id.is_(None),
        or_(Transaction.status.is_(None), Transaction.status != "VOID"),
        Transaction.created_at >= datetime.combine(s_date, datetime.min.time()),
        Transaction.created_at <= datetime.combine(e_date, datetime.max.time()),
    )
    if effective_store_id:
        pending_q = pending_q.filter(Transaction.store_id == effective_store_id)
    pending_row = pending_q.first()
    pending_eod_count = int(pending_row.cnt or 0) if pending_row else 0
    pending_eod_sales = quantize_money(to_decimal(pending_row.tot if pending_row else 0))

    return {
        "start_date": s_date,
        "end_date": e_date,
        "store_id": effective_store_id,
        "consolidated": consolidated,
        "gross_sales": gross_sales,
        "sales_deductions": {
            "sales_returns": sales_returns,
            "sales_discounts": sales_discounts,
            "sales_allowance": sales_allowance,
            "total_deductions": total_sales_deductions
        },
        "net_sales": net_sales,
        "cogs": cogs,
        "gross_profit": gross_profit,
        "operating_expenses": {
            "items": operating_expenses_rows,
            "total": quantize_money(tot_operating_expenses)
        },
        "operating_income": operating_income,
        "other_income": {
            "items": other_income_rows,
            "total": quantize_money(tot_other_income)
        },
        "other_expenses": {
            "items": other_expenses_rows,
            "total": quantize_money(tot_other_expenses)
        },
        "net_income": net_income,
        "is_costing_estimated": is_costing_estimated,
        "costing_cutover_date": cutover_date,
        "costing_disclaimer": costing_disclaimer,
        "pending_eod_count": pending_eod_count,
        "pending_eod_sales": pending_eod_sales,
    }


# =============================================================================
# 3. LAPORAN POSISI KEUANGAN (NERACA / BALANCE SHEET)
# =============================================================================
def get_balance_sheet(
    db: Session,
    as_of_date: Optional[date] = None,
    store_id: Optional[int] = None,
    consolidated: bool = False,
    income_statement: Optional[Dict[str, Any]] = None
) -> Dict[str, Any]:
    """
    Menyusun Laporan Posisi Keuangan (Neraca) per tanggal tertentu:
    Persamaan Dasar: ASET == LIABILITAS + EKUITAS
    
    ASET:
    - Aset Lancar: Kas Tunai, Bank, QRIS, Kartu, Piutang Usaha, Cadangan Kerugian Piutang (kontra -), Persediaan, PPN Masukan
    - Aset Tetap: Peralatan, Akumulasi Penyusutan (kontra -) -> Disajikan Neto
    
    LIABILITAS (KEWAJIBAN):
    - Liabilitas Jangka Pendek: Utang Usaha, Utang Gaji, Utang Pajak PPN
    - Liabilitas Jangka Panjang: Utang Bank
    
    EKUITAS:
    - Modal Pemilik (3101)
    - Laba Ditahan (3301)
    - Laba Tahun Berjalan (Net Income s.d. as_of_date jika belum tutup buku EOM)
    - Prive / Bagi Laba Pemilik (3401, 3402 - kontra pengurang)
    """
    effective_store_id = None if consolidated else store_id
    as_of = as_of_date or get_today_wib()

    # 1. Ambil saldo akun Neraca (ASET, KEWAJIBAN, EKUITAS) per as_of
    acc_map = get_account_balances(
        db=db,
        as_of_date=as_of,
        store_id=effective_store_id,
        account_types=[AccountTypeEnum.ASET, AccountTypeEnum.KEWAJIBAN, AccountTypeEnum.EKUITAS]
    )

    # 2. Pengelompokan ASET
    current_assets = []
    tot_current_assets = ZERO_MONEY

    fixed_assets = []
    tot_fixed_assets = ZERO_MONEY

    for code, data in acc_map.items():
        if data["account_type"] == AccountTypeEnum.ASET:
            norm_val = data["normal_balance_amount"]
            
            # Jika akun kontra (1202, 1502), saldo normal bernilai Kredit sehingga mengurangi total Aset
            is_contra = data["normal_balance"] == NormalBalanceEnum.KREDIT
            effective_val = -norm_val if is_contra else norm_val

            item_dict = {
                "code": code,
                "name": data["name"],
                "report_group": data["report_group"],
                "is_contra": is_contra,
                "amount": norm_val,
                "net_amount": effective_val
            }

            if (data["report_group"] in ("Aset Lancar", "Aset Kontra")) and (
                code.startswith("11") or code.startswith("12") or code.startswith("13") or code.startswith("14")
            ):
                current_assets.append(item_dict)
                tot_current_assets += effective_val
            elif "Aset Tetap" in data["report_group"] or code.startswith("15"):
                fixed_assets.append(item_dict)
                tot_fixed_assets += effective_val
            else:
                current_assets.append(item_dict)
                tot_current_assets += effective_val

    total_assets = quantize_money(tot_current_assets + tot_fixed_assets)

    # 3. Pengelompokan LIABILITAS (KEWAJIBAN)
    current_liabilities = []
    tot_current_liabilities = ZERO_MONEY

    long_term_liabilities = []
    tot_long_term_liabilities = ZERO_MONEY

    for code, data in acc_map.items():
        if data["account_type"] == AccountTypeEnum.KEWAJIBAN:
            norm_val = data["normal_balance_amount"]
            item_dict = {
                "code": code,
                "name": data["name"],
                "report_group": data["report_group"],
                "amount": norm_val
            }
            if "Jangka Panjang" in data["report_group"] or code.startswith("22"):
                long_term_liabilities.append(item_dict)
                tot_long_term_liabilities += norm_val
            else:
                current_liabilities.append(item_dict)
                tot_current_liabilities += norm_val

    total_liabilities = quantize_money(tot_current_liabilities + tot_long_term_liabilities)

    # 4. Pengelompokan EKUITAS
    equity_items = []
    tot_equity = ZERO_MONEY

    for code, data in acc_map.items():
        if data["account_type"] == AccountTypeEnum.EKUITAS:
            norm_val = data["normal_balance_amount"]
            # Akun kontra ekuitas (3401 Prive, 3402 Dividen dengan normal balance Debit)
            is_contra = data["normal_balance"] == NormalBalanceEnum.DEBIT
            effective_val = -norm_val if is_contra else norm_val

            equity_items.append({
                "code": code,
                "name": data["name"],
                "report_group": data["report_group"],
                "is_contra": is_contra,
                "amount": norm_val,
                "net_amount": effective_val
            })
            tot_equity += effective_val

    # 5. Hitung Laba/Rugi Berjalan (Unclosed Net Income)
    # Karena get_income_statement mengecualikan EOM_CLOSING (agar laporan LR historis tetap utuh),
    # sedangkan akun 3301 (Laba Ditahan) di acc_map sudah menampung laba yang ditutup via EOM_CLOSING,
    # maka laba tahun berjalan yang BELUM ditutup (unclosed_earnings) adalah:
    # total laba bersih tahun berjalan dikurangi laba yang sudah dipindahkan ke 3301 via EOM_CLOSING.
    year_start = date(as_of.year, 1, 1)
    if (
        income_statement is not None
        and income_statement.get("start_date") == year_start
        and income_statement.get("end_date") == as_of
    ):
        income_stmt = income_statement
    else:
        income_stmt = get_income_statement(
            db=db,
            start_date=year_start,
            end_date=as_of,
            store_id=effective_store_id,
            consolidated=consolidated
        )
    current_year_earnings = income_stmt["net_income"]

    closed_eom_in_year_q = db.query(
        func.coalesce(func.sum(JournalLine.credit - JournalLine.debit), Decimal("0.00"))
    ).join(
        JournalEntry, JournalEntry.id == JournalLine.journal_entry_id
    ).join(
        Account, Account.id == JournalLine.account_id
    ).filter(
        Account.code == "3301",
        JournalEntry.status == JournalEntryStatusEnum.POSTED,
        JournalEntry.source_type == JournalSourceTypeEnum.EOM_CLOSING,
        JournalEntry.entry_date >= year_start,
        JournalEntry.entry_date <= as_of
    )
    if effective_store_id:
        closed_eom_in_year_q = closed_eom_in_year_q.filter(JournalEntry.store_id == effective_store_id)
    closed_eom_in_year = quantize_money(to_decimal(closed_eom_in_year_q.scalar() or 0.0))

    # Perhitungkan juga akumulasi laba/rugi tahun-tahun sebelumnya yang belum pernah ditutup EOM (jika ada)
    prior_year_end = date(as_of.year - 1, 12, 31)
    prior_nom_map = get_account_balances(
        db=db,
        as_of_date=prior_year_end,
        store_id=effective_store_id,
        account_types=[AccountTypeEnum.PENDAPATAN, AccountTypeEnum.BEBAN]
    )
    prior_unclosed_earnings = ZERO_MONEY
    for d_nom in prior_nom_map.values():
        val_nom = d_nom["normal_balance_amount"]
        if d_nom["account_type"] == AccountTypeEnum.PENDAPATAN:
            prior_unclosed_earnings += (-val_nom if d_nom["normal_balance"] == NormalBalanceEnum.DEBIT else val_nom)
        elif d_nom["account_type"] == AccountTypeEnum.BEBAN:
            prior_unclosed_earnings -= (-val_nom if d_nom["normal_balance"] == NormalBalanceEnum.KREDIT else val_nom)
    prior_unclosed_earnings = quantize_money(prior_unclosed_earnings)

    if prior_unclosed_earnings != ZERO_MONEY:
        equity_items.append({
            "code": "PRIOR_EARNINGS",
            "name": f"Akumulasi Laba/Rugi Periode Lalu (s.d. {as_of.year - 1})",
            "report_group": "Laba Ditahan",
            "is_contra": prior_unclosed_earnings < ZERO_MONEY,
            "amount": abs(prior_unclosed_earnings),
            "net_amount": prior_unclosed_earnings
        })
        tot_equity += prior_unclosed_earnings

    # Cek apakah akun 3201 Ikhtisar Laba Rugi sudah menampung sebagian
    ikhtisar_balance = acc_map.get("3201", {}).get("normal_balance_amount", ZERO_MONEY)
    unclosed_earnings = quantize_money(current_year_earnings - closed_eom_in_year - ikhtisar_balance)

    if unclosed_earnings != ZERO_MONEY:
        equity_items.append({
            "code": "CURRENT_EARNINGS",
            "name": f"Laba/Rugi Tahun Berjalan ({as_of.year})",
            "report_group": "Laba Tahun Berjalan",
            "is_contra": unclosed_earnings < ZERO_MONEY,
            "amount": abs(unclosed_earnings),
            "net_amount": unclosed_earnings
        })
        tot_equity += unclosed_earnings

    total_equity = quantize_money(tot_equity)
    total_liabilities_and_equity = quantize_money(total_liabilities + total_equity)
    discrepancy = quantize_money(total_assets - total_liabilities_and_equity)
    is_balanced = abs(discrepancy) <= Decimal("0.01")

    return {
        "as_of_date": as_of,
        "store_id": effective_store_id,
        "consolidated": consolidated,
        "assets": {
            "current_assets": current_assets,
            "total_current_assets": quantize_money(tot_current_assets),
            "fixed_assets": fixed_assets,
            "total_fixed_assets": quantize_money(tot_fixed_assets),
            "total_assets": total_assets
        },
        "liabilities": {
            "current_liabilities": current_liabilities,
            "total_current_liabilities": quantize_money(tot_current_liabilities),
            "long_term_liabilities": long_term_liabilities,
            "total_long_term_liabilities": quantize_money(tot_long_term_liabilities),
            "total_liabilities": total_liabilities
        },
        "equity": {
            "items": equity_items,
            "total_equity": total_equity
        },
        "total_liabilities_and_equity": total_liabilities_and_equity,
        "discrepancy": discrepancy,
        "is_balanced": is_balanced
    }


# =============================================================================
# 4. LAPORAN PERUBAHAN EKUITAS (STATEMENT OF CHANGES IN EQUITY)
# =============================================================================
def get_equity_statement(
    db: Session,
    year: int,
    store_id: Optional[int] = None,
    consolidated: bool = False,
    income_statement: Optional[Dict[str, Any]] = None,
    as_of_date: Optional[date] = None
) -> Dict[str, Any]:
    """
    Menyusun Laporan Perubahan Ekuitas untuk tahun buku tertentu:
    1. Modal Awal (per 1 Januari tahun Y)
    2. (+) Tambahan Setoran Modal Pemilik selama tahun Y (mutasi akun 3101)
    3. (+/-) Laba/Rugi Bersih Tahun Berjalan (Laba Ditutup EOM ke 3301 + Laba Belum Ditutup)
    4. (-) Prive / Dividen Pemilik (3401 Prive + 3402 Bagi Laba)
    5. = Modal Akhir (per 31 Desember tahun Y)
       Validasi: Modal Akhir == Total Ekuitas pada Neraca per 31 Desember tahun Y.
    """
    effective_store_id = None if consolidated else store_id
    prior_year_end = date(year - 1, 12, 31)
    current_year_start = date(year, 1, 1)
    current_year_end = as_of_date or date(year, 12, 31)

    # 1. Saldo Ekuitas Awal Tahun (as of prior_year_end + laba tahun lalu yang belum di-EOM + OPENING_BALANCE di tahun berjalan)
    prior_balances = get_account_balances(
        db=db,
        as_of_date=prior_year_end,
        store_id=effective_store_id,
        account_types=[AccountTypeEnum.EKUITAS, AccountTypeEnum.PENDAPATAN, AccountTypeEnum.BEBAN]
    )
    initial_equity = ZERO_MONEY
    for d in prior_balances.values():
        val = d["normal_balance_amount"]
        if d["account_type"] == AccountTypeEnum.EKUITAS:
            is_contra = d["normal_balance"] == NormalBalanceEnum.DEBIT
            initial_equity += (-val if is_contra else val)
        elif d["account_type"] == AccountTypeEnum.PENDAPATAN:
            initial_equity += (-val if d["normal_balance"] == NormalBalanceEnum.DEBIT else val)
        elif d["account_type"] == AccountTypeEnum.BEBAN:
            initial_equity -= (-val if d["normal_balance"] == NormalBalanceEnum.KREDIT else val)

    # Tambahkan ekuitas dari jurnal OPENING_BALANCE pada awal tahun berjalan jika ada
    opening_equity_q = db.query(
        Account.normal_balance,
        func.coalesce(func.sum(JournalLine.credit - JournalLine.debit), Decimal("0.00")).label("net_credit")
    ).join(
        JournalEntry, JournalEntry.id == JournalLine.journal_entry_id
    ).join(
        Account, Account.id == JournalLine.account_id
    ).filter(
        Account.account_type == AccountTypeEnum.EKUITAS,
        JournalEntry.status == JournalEntryStatusEnum.POSTED,
        JournalEntry.source_type == JournalSourceTypeEnum.OPENING_BALANCE,
        JournalEntry.entry_date == current_year_start
    )
    if effective_store_id:
        opening_equity_q = opening_equity_q.filter(JournalEntry.store_id == effective_store_id)
    opening_rows = opening_equity_q.group_by(Account.normal_balance).all()
    for r in opening_rows:
        # credit - debit sudah bertanda negatif untuk akun kontra-ekuitas (Prive/Dividen)
        initial_equity += to_decimal(r.net_credit)
    initial_equity = quantize_money(initial_equity)

    # 2. Mutasi Tambahan Modal Pemilik (Akun 3101) selama tahun Y (di luar Saldo Awal)
    additional_capital_q = db.query(
        func.coalesce(func.sum(JournalLine.credit - JournalLine.debit), Decimal("0.00"))
    ).join(
        JournalEntry, JournalEntry.id == JournalLine.journal_entry_id
    ).join(
        Account, Account.id == JournalLine.account_id
    ).filter(
        Account.code == "3101",
        JournalEntry.status == JournalEntryStatusEnum.POSTED,
        JournalEntry.source_type != JournalSourceTypeEnum.OPENING_BALANCE,
        JournalEntry.entry_date >= current_year_start,
        JournalEntry.entry_date <= current_year_end
    )
    if effective_store_id:
        additional_capital_q = additional_capital_q.filter(JournalEntry.store_id == effective_store_id)
    additional_capital = quantize_money(to_decimal(additional_capital_q.scalar() or 0.0))

    # 3. Laba/Rugi Bersih Tahun Berjalan
    # ⚡ AUDIT-M5 (T1 Fix):
    # a. Akumulasi laba/rugi yang SUDAH ditutup ke akun 3301 (Laba Ditahan) via EOM_CLOSING selama tahun berjalan
    closed_eom_q = db.query(
        func.coalesce(func.sum(JournalLine.credit - JournalLine.debit), Decimal("0.00"))
    ).join(
        JournalEntry, JournalEntry.id == JournalLine.journal_entry_id
    ).join(
        Account, Account.id == JournalLine.account_id
    ).filter(
        Account.code == "3301",
        JournalEntry.status == JournalEntryStatusEnum.POSTED,
        JournalEntry.source_type == JournalSourceTypeEnum.EOM_CLOSING,
        JournalEntry.entry_date >= current_year_start,
        JournalEntry.entry_date <= current_year_end
    )
    if effective_store_id:
        closed_eom_q = closed_eom_q.filter(JournalEntry.store_id == effective_store_id)
    closed_eom_earnings = quantize_money(to_decimal(closed_eom_q.scalar() or 0.0))

    # b. Total Laba/Rugi Bersih Tahun Berjalan (get_income_statement kini mengecualikan EOM_CLOSING,
    #    sehingga income_stmt["net_income"] sudah mencakup seluruh bulan baik yang sudah EOM maupun belum)
    if (
        income_statement is not None
        and income_statement.get("start_date") == current_year_start
        and income_statement.get("end_date") == current_year_end
    ):
        income_stmt = income_statement
    else:
        income_stmt = get_income_statement(
            db=db,
            start_date=current_year_start,
            end_date=current_year_end,
            store_id=effective_store_id,
            consolidated=consolidated
        )
    total_year_net_income = quantize_money(to_decimal(income_stmt["net_income"]))
    unclosed_earnings = quantize_money(total_year_net_income - closed_eom_earnings)
    net_income = quantize_money(closed_eom_earnings + unclosed_earnings)

    # 4. Prive / Dividen Pemilik (3401 & 3402) selama tahun Y
    prive_q = db.query(
        func.coalesce(func.sum(JournalLine.debit - JournalLine.credit), Decimal("0.00"))
    ).join(
        JournalEntry, JournalEntry.id == JournalLine.journal_entry_id
    ).join(
        Account, Account.id == JournalLine.account_id
    ).filter(
        Account.code.in_(["3401", "3402"]),
        JournalEntry.status == JournalEntryStatusEnum.POSTED,
        JournalEntry.source_type != JournalSourceTypeEnum.OPENING_BALANCE,
        JournalEntry.entry_date >= current_year_start,
        JournalEntry.entry_date <= current_year_end
    )
    if effective_store_id:
        prive_q = prive_q.filter(JournalEntry.store_id == effective_store_id)
    withdrawals = quantize_money(to_decimal(prive_q.scalar() or 0.0))

    # 5. Modal Akhir
    ending_equity = quantize_money(initial_equity + additional_capital + net_income - withdrawals)

    return {
        "year": year,
        "store_id": effective_store_id,
        "consolidated": consolidated,
        "beginning_equity": initial_equity,
        "additional_capital": additional_capital,
        "net_income": net_income,
        "closed_eom_earnings": closed_eom_earnings,
        "unclosed_earnings": unclosed_earnings,
        "withdrawals": withdrawals,
        "ending_equity": ending_equity
    }


# =============================================================================
# 5. LAPORAN ARUS KAS (CASH FLOW STATEMENT - METODE LANGSUNG)
# =============================================================================
def get_cash_flow_statement(
    db: Session,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    store_id: Optional[int] = None,
    consolidated: bool = False
) -> Dict[str, Any]:
    """
    Menyusun Laporan Arus Kas dengan Metode Langsung (Direct Method):
    Mengklasifikasikan mutasi pada akun Kas & Setara Kas (accounts.is_cash == True):
    1. Arus Kas dari Aktivitas Operasi (Penjualan tunai, piutang, pemasok, beban operasional)
    2. Arus Kas dari Aktivitas Investasi (Perolehan / Penjualan Aset Tetap)
    3. Arus Kas dari Aktivitas Pendanaan (Setoran Modal, Pinjaman Bank, Prive / Dividen)
    
    Invarian: Mutasi Bersih Kas == Saldo Kas Akhir - Saldo Kas Awal.
    """
    effective_store_id = None if consolidated else store_id
    today = get_today_wib()
    s_date = start_date or date(today.year, today.month, 1)
    e_date = end_date or today

    # 1. Hitung Saldo Kas Awal:
    # Mutasi sebelum start_date + transaksi OPENING_BALANCE tepat pada start_date
    cash_accounts = db.query(Account).filter(Account.is_cash == True).all()
    cash_account_ids = {a.id for a in cash_accounts}

    beg_cash_prior_q = db.query(
        func.coalesce(func.sum(JournalLine.debit - JournalLine.credit), Decimal("0.00"))
    ).join(
        JournalEntry, JournalEntry.id == JournalLine.journal_entry_id
    ).filter(
        JournalLine.account_id.in_(list(cash_account_ids)),
        JournalEntry.status == JournalEntryStatusEnum.POSTED,
        JournalEntry.entry_date < s_date
    )
    if effective_store_id:
        beg_cash_prior_q = beg_cash_prior_q.filter(JournalEntry.store_id == effective_store_id)

    beg_cash_opening_q = db.query(
        func.coalesce(func.sum(JournalLine.debit - JournalLine.credit), Decimal("0.00"))
    ).join(
        JournalEntry, JournalEntry.id == JournalLine.journal_entry_id
    ).filter(
        JournalLine.account_id.in_(list(cash_account_ids)),
        JournalEntry.status == JournalEntryStatusEnum.POSTED,
        JournalEntry.source_type == JournalSourceTypeEnum.OPENING_BALANCE,
        JournalEntry.entry_date == s_date
    )
    if effective_store_id:
        beg_cash_opening_q = beg_cash_opening_q.filter(JournalEntry.store_id == effective_store_id)

    beginning_cash = quantize_money(
        to_decimal(beg_cash_prior_q.scalar() or 0.0) + to_decimal(beg_cash_opening_q.scalar() or 0.0)
    )

    # 2. Query transaksi kas periode berjalan (di luar OPENING_BALANCE)
    cash_entry_ids_subq = db.query(JournalLine.journal_entry_id).filter(
        JournalLine.account_id.in_(list(cash_account_ids))
    ).distinct()

    cash_entries_q = db.query(JournalEntry).options(
        selectinload(JournalEntry.lines).joinedload(JournalLine.account)
    ).filter(
        JournalEntry.id.in_(cash_entry_ids_subq),
        JournalEntry.status == JournalEntryStatusEnum.POSTED,
        JournalEntry.source_type != JournalSourceTypeEnum.OPENING_BALANCE,
        JournalEntry.entry_date >= s_date,
        JournalEntry.entry_date <= e_date
    )
    if effective_store_id:
        cash_entries_q = cash_entries_q.filter(JournalEntry.store_id == effective_store_id)
    cash_entries = cash_entries_q.all()

    # Inisialisasi ember aktivitas
    cash_from_sales = ZERO_MONEY
    cash_for_suppliers = ZERO_MONEY
    cash_for_refunds = ZERO_MONEY
    cash_for_operations = ZERO_MONEY
    equipment_purchase = ZERO_MONEY
    net_investing_cash = ZERO_MONEY
    net_financing_cash = ZERO_MONEY

    for je in cash_entries:
        cash_lines = [l for l in je.lines if l.account_id in cash_account_ids]
        non_cash_lines = [l for l in je.lines if l.account_id not in cash_account_ids]

        c_in = sum((l.debit for l in cash_lines), ZERO_MONEY)
        c_out = sum((l.credit for l in cash_lines), ZERO_MONEY)
        entry_net_cash = c_in - c_out

        if entry_net_cash == ZERO_MONEY:
            continue  # Transfer antar kas internal (misal Kas ke Bank)

        non_cash_codes = [l.account.code for l in non_cash_lines if l.account]
        non_cash_types = [l.account.account_type for l in non_cash_lines if l.account]

        # A. Aktivitas Investasi: Berhubungan dengan Aset Tetap (15xx)
        if any(c.startswith("15") for c in non_cash_codes):
            if entry_net_cash < ZERO_MONEY:
                equipment_purchase += abs(entry_net_cash)
                net_investing_cash -= abs(entry_net_cash)
            else:
                net_investing_cash += entry_net_cash

        # B. Aktivitas Pendanaan: Ekuitas (31xx, 34xx) atau Kewajiban Jangka Panjang (22xx)
        elif any(t == AccountTypeEnum.EKUITAS for t in non_cash_types) or any(c.startswith("22") for c in non_cash_codes):
            net_financing_cash += entry_net_cash

        # C. Aktivitas Operasi: Transaksi Ritel, Supplier, Beban Usaha
        else:
            if je.source_type in (JournalSourceTypeEnum.EOD_SALES, JournalSourceTypeEnum.AR_PAYMENT) or any(c.startswith("4") or c.startswith("12") for c in non_cash_codes):
                if entry_net_cash > ZERO_MONEY:
                    cash_from_sales += entry_net_cash
                else:
                    cash_for_refunds += abs(entry_net_cash)
            elif je.source_type == JournalSourceTypeEnum.SALES_RETURN:
                cash_for_refunds += abs(entry_net_cash)
            elif je.source_type in (JournalSourceTypeEnum.PURCHASE_RECEIPT, JournalSourceTypeEnum.PURCHASE_RETURN, JournalSourceTypeEnum.AP_PAYMENT) or any(c.startswith("2101") or c.startswith("13") for c in non_cash_codes):
                if entry_net_cash < ZERO_MONEY:
                    cash_for_suppliers += abs(entry_net_cash)
                else:
                    cash_for_suppliers -= entry_net_cash
            elif any(c.startswith("6") for c in non_cash_codes) or je.source_type == JournalSourceTypeEnum.CASH_MOVEMENT:
                if entry_net_cash < ZERO_MONEY:
                    cash_for_operations += abs(entry_net_cash)
                else:
                    cash_for_operations -= entry_net_cash
            else:
                if entry_net_cash > ZERO_MONEY:
                    cash_from_sales += entry_net_cash
                else:
                    cash_for_operations += abs(entry_net_cash)

    cash_from_sales = quantize_money(cash_from_sales)
    cash_for_suppliers = quantize_money(cash_for_suppliers)
    cash_for_refunds = quantize_money(cash_for_refunds)
    cash_for_operations = quantize_money(cash_for_operations)
    net_operating_cash = quantize_money(cash_from_sales - cash_for_suppliers - cash_for_refunds - cash_for_operations)

    equipment_purchase = quantize_money(equipment_purchase)
    net_investing_cash = quantize_money(net_investing_cash)
    net_financing_cash = quantize_money(net_financing_cash)

    # Total Perubahan Kas
    net_change_in_cash = quantize_money(net_operating_cash + net_investing_cash + net_financing_cash)
    ending_cash = quantize_money(beginning_cash + net_change_in_cash)

    return {
        "start_date": s_date,
        "end_date": e_date,
        "store_id": effective_store_id,
        "consolidated": consolidated,
        "beginning_cash": beginning_cash,
        "operating_activities": {
            "cash_from_sales": cash_from_sales,
            "cash_for_suppliers": cash_for_suppliers,
            "cash_for_refunds": cash_for_refunds,
            "cash_for_operations": cash_for_operations,
            "net_cash": net_operating_cash
        },
        "investing_activities": {
            "equipment_purchase": equipment_purchase,
            "net_cash": net_investing_cash
        },
        "financing_activities": {
            "net_cash": net_financing_cash
        },
        "net_change_in_cash": net_change_in_cash,
        "ending_cash": ending_cash
    }


# =============================================================================
# 6. CATATAN ATAS LAPORAN KEUANGAN (CALK / NOTES)
# =============================================================================
def get_notes_to_financial_statements(
    db: Session,
    year: int,
    store_id: Optional[int] = None,
    consolidated: bool = False
) -> Dict[str, Any]:
    """
    Menyusun Catatan Atas Laporan Keuangan (CALK) sesuai ISTILAHAKUNTANSI.md §1.5:
    1. Kebijakan Akuntansi Signifikan
    2. Rincian Akun Material (Kas & Setara Kas, Piutang Usaha, Persediaan, Utang Usaha, Aset Tetap)
    3. Daftar Jurnal Penyesuaian / Koreksi (MANUAL_ADJUSTMENT)
    4. Indikator Integritas & Keseimbangan Laporan Keuangan
    """
    effective_store_id = None if consolidated else store_id
    as_of = date(year, 12, 31)

    # 1. Kebijakan Akuntansi
    cutover_date = get_costing_cutover_date(db)
    costing_bootstrap_note = (
        f"Penerapan metode Perpetual Moving Average diberlakukan terhitung sejak {cutover_date.strftime('%d/%m/%Y')} (Migrasi MIG-127). "
        f"Transaksi penjualan sebelum tanggal cutover tersebut menggunakan estimasi harga beli master produk saat bootstrap."
    )

    policies = {
        "accounting_standard": "Standar Akuntansi Keuangan Ritel Indonesia (SAK EMKM / Entitas Mikro Kecil Menengah)",
        "costing_method": "Metode Rata-rata Bergerak (Moving Average Costing) Perpetual",
        "revenue_recognition": "Diakui saat penyerahan barang di kasir POS / penerimaan pesanan (neto diskon & retur)",
        "depreciation_method": "Metode Garis Lurus (Straight-line Method) dengan masa manfaat peralatan",
        "cash_definition": "Kas Tunai di Toko (1101), Rekening Bank (1102), dan Settlement QRIS (1103)",
        "costing_cutover_date": cutover_date.isoformat(),
        "costing_bootstrap_note": costing_bootstrap_note
    }

    # 2. Rincian Kas & Setara Kas
    cash_accounts = db.query(Account).filter(Account.is_cash == True).all()
    cash_details = []
    tot_cash = ZERO_MONEY
    bals = get_account_balances(db, as_of_date=as_of, store_id=effective_store_id)
    for ca in cash_accounts:
        if ca.code not in bals:
            continue
        c_amt = bals.get(ca.code, {}).get("normal_balance_amount", ZERO_MONEY)
        tot_cash += c_amt
        cash_details.append({
            "code": ca.code,
            "name": ca.name,
            "balance": c_amt
        })

    # 3. Rincian Utang Usaha (Accounts Payable)
    ap_q = db.query(
        func.coalesce(func.sum(AccountsPayable.remaining_amount), Decimal("0.00")).label("total_ap"),
        func.count(AccountsPayable.id).label("total_invoices")
    ).filter(
        AccountsPayable.status.in_([DebtStatusEnum.UNPAID, DebtStatusEnum.PARTIAL])
    )
    if effective_store_id:
        ap_q = ap_q.filter(AccountsPayable.store_id == effective_store_id)
    ap_stat = ap_q.first()

    # 4. Rincian Piutang Usaha (Accounts Receivable)
    ar_q = db.query(
        func.coalesce(func.sum(AccountsReceivable.remaining_amount), Decimal("0.00")).label("total_ar"),
        func.count(AccountsReceivable.id).label("total_invoices")
    ).filter(
        AccountsReceivable.status.in_([DebtStatusEnum.UNPAID, DebtStatusEnum.PARTIAL])
    )
    if effective_store_id:
        ar_q = ar_q.filter(AccountsReceivable.store_id == effective_store_id)
    ar_stat = ar_q.first()

    # 5. Daftar Jurnal Penyesuaian / Koreksi (MANUAL_ADJUSTMENT)
    adj_entries_q = db.query(JournalEntry).filter(
        JournalEntry.is_adjustment == True,
        JournalEntry.period_year == year,
        JournalEntry.status == JournalEntryStatusEnum.POSTED
    )
    if effective_store_id:
        adj_entries_q = adj_entries_q.filter(JournalEntry.store_id == effective_store_id)
    adj_entries = adj_entries_q.order_by(JournalEntry.entry_date.asc()).all()

    adj_list = [
        {
            "entry_no": je.entry_no,
            "entry_date": je.entry_date,
            "description": je.description,
            "amount": je.total_debit
        }
        for je in adj_entries
    ]

    # 6. Uji Integritas Keuangan
    # Optimasi: Hitung Laba Rugi 1x untuk dibagikan ke Neraca dan Perubahan Ekuitas (mencegah evaluasi ganda yang redundan)
    shared_income_stmt = get_income_statement(
        db=db,
        start_date=date(year, 1, 1),
        end_date=as_of,
        store_id=effective_store_id,
        consolidated=consolidated
    )
    bs = get_balance_sheet(
        db,
        as_of_date=as_of,
        store_id=effective_store_id,
        consolidated=consolidated,
        income_statement=shared_income_stmt
    )
    cf = get_cash_flow_statement(
        db,
        start_date=date(year, 1, 1),
        end_date=as_of,
        store_id=effective_store_id,
        consolidated=consolidated
    )
    eq = get_equity_statement(
        db,
        year=year,
        store_id=effective_store_id,
        consolidated=consolidated,
        income_statement=shared_income_stmt,
        as_of_date=as_of
    )

    integrity_checks = {
        "balance_sheet_balanced": bs["is_balanced"],
        "balance_sheet_discrepancy": bs["discrepancy"],
        "cash_flow_reconciled": abs(cf["ending_cash"] - tot_cash) <= Decimal("0.01"),
        "equity_reconciled": abs(eq["ending_equity"] - bs["equity"]["total_equity"]) <= Decimal("0.01")
    }

    return {
        "year": year,
        "as_of_date": as_of,
        "store_id": effective_store_id,
        "consolidated": consolidated,
        "policies": policies,
        "cash_and_equivalents": {
            "items": cash_details,
            "total": quantize_money(tot_cash)
        },
        "accounts_payable": {
            "total_amount": quantize_money(to_decimal(ap_stat.total_ap if ap_stat else 0.0)),
            "open_invoices_count": ap_stat.total_invoices if ap_stat else 0
        },
        "accounts_receivable": {
            "total_amount": quantize_money(to_decimal(ar_stat.total_ar if ar_stat else 0.0)),
            "open_invoices_count": ar_stat.total_invoices if ar_stat else 0
        },
        "inventory_valuation": {
            "method": "Perpetual Moving Average",
            "gl_inventory_balance": bals.get("1301", {}).get("normal_balance_amount", ZERO_MONEY)
        },
        "adjustments_and_corrections": adj_list,
        "integrity_checks": integrity_checks,
        "costing_cutover_date": cutover_date,
        "costing_bootstrap_note": costing_bootstrap_note
    }
