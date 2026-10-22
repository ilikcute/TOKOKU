import pytest
from datetime import datetime, date
from decimal import Decimal
from app.models import ShiftLog, ShiftStatusEnum, Customer, CustomerTierEnum
from app.routers.shift_router import get_x_report
from app.routers.customer_router import sync_single_customer_stats
from app.routers.financial_router import recalculate_financial_reports
from app.auth import require_permission


from app.database import get_db

def test_open_shift_x_report_calculates_expected_cash_dynamically():
    """Memastikan X-Report untuk shift berjalan tidak mengembalikan kas laci 0."""
    db = next(get_db())
    shift = ShiftLog(
        shift_number=999,
        register_no="POS-TEST",
        user_id=1,
        store_id=1,
        start_time=datetime.now(),
        status=ShiftStatusEnum.OPEN,
        initial_cash_float=100000.0,
        total_cash_sales=250000.0,
        expected_cash_end=None, # Belum ditutup
        is_synced=True
    )
    db.add(shift)
    db.flush()

    # Mock current_user with Admin
    class MockUser:
        id = 1
        username = "admin"
        full_name = "Admin Test"
        class role:
            name = "Admin"

    res = get_x_report(shift_id=shift.id, current_user=MockUser(), db=db)
    # Target kas: 100.000 + 250.000 = 350.000
    assert res["expected_cash_in_drawer"] == 350000.0
    db.rollback()


def test_customer_recalculate_points_preserves_zero_balance_after_deduction():
    """Memastikan rekalkulasi poin tidak membangkitkan kembali poin yang sudah dikurangi manual ke 0."""
    db = next(get_db())
    cust = Customer(
        code="CUST-DEDUCTED",
        name="Pelanggan Terpotong",
        phone="081234567899",
        tier=CustomerTierEnum.REGULAR,
        points_balance=0,      # Dikurangi manual ke 0
        lifetime_points=50,    # Riwayat pernah dapat 50
        is_synced=True
    )
    db.add(cust)
    db.flush()

    updated = sync_single_customer_stats(db, cust)
    assert updated.points_balance == 0
    assert updated.lifetime_points == 50
    db.rollback()


def test_export_eod_journal_archive_handles_journal_line_objects(tmp_path):
    """Memastikan export_eod_journal_archive tidak melempar AttributeError pada JournalLine.account_code."""
    import os
    from app.models import JournalEntry, JournalLine, Account, JournalSourceTypeEnum, JournalEntryStatusEnum
    from app.services.journal_service import export_eod_journal_archive

    db = next(get_db())
    from app.models import AccountTypeEnum, NormalBalanceEnum
    acct_kas = Account(
        code=f"T1101-{int(datetime.now().timestamp())}",
        name="Kas Tes",
        account_type=AccountTypeEnum.ASET,
        normal_balance=NormalBalanceEnum.DEBIT,
        report_group="NERACA"
    )
    acct_sales = Account(
        code=f"T4101-{int(datetime.now().timestamp())}",
        name="Pendapatan Tes",
        account_type=AccountTypeEnum.PENDAPATAN,
        normal_balance=NormalBalanceEnum.KREDIT,
        report_group="LABA_RUGI"
    )
    db.add_all([acct_kas, acct_sales])
    db.flush()

    je = JournalEntry(
        entry_no=f"JE-TEST-{int(datetime.now().timestamp())}",
        store_id=1,
        entry_date=date.today(),
        period_year=date.today().year,
        period_month=date.today().month,
        source_type=JournalSourceTypeEnum.EOD_SALES,
        source_ref=f"EOD-1-{date.today().strftime('%Y%m%d')}-TEST",
        description="Jurnal Tes Penutupan Harian EOD",
        total_debit=Decimal("150000.00"),
        total_credit=Decimal("150000.00"),
        status=JournalEntryStatusEnum.POSTED,
        created_by=1
    )
    db.add(je)
    db.flush()

    line_debit = JournalLine(
        journal_entry_id=je.id,
        account_id=acct_kas.id,
        store_id=1,
        debit=Decimal("150000.00"),
        credit=Decimal("0.00"),
        description="Penerimaan Kas"
    )
    line_credit = JournalLine(
        journal_entry_id=je.id,
        account_id=acct_sales.id,
        store_id=1,
        debit=Decimal("0.00"),
        credit=Decimal("150000.00"),
        description="Penjualan Barang Dagang"
    )
    db.add_all([line_debit, line_credit])
    db.flush()

    arch_file = export_eod_journal_archive(db, store_id=1, closing_date=date.today(), journal_entry_id=je.id)
    assert arch_file is not None
    assert os.path.exists(arch_file)

    # Clean up test file and rollback DB
    try:
        if os.path.exists(arch_file):
            os.remove(arch_file)
    except Exception:
        pass
    db.rollback()

