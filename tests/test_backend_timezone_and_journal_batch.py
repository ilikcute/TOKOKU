import os
import sys
import time
from datetime import date, datetime, timedelta
from decimal import Decimal
import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.utils.timezone import (
    get_now_wib, get_today_wib, get_now_wib_naive, today_wib, now_wib, TIMEZONE_JKT
)
from app.database import get_db
from app.models import (
    WarehouseStore, User, Role, Account, AccountTypeEnum,
    JournalEntry, JournalLine, JournalSourceTypeEnum
)
from app.services.journal_service import post_entry, get_account_by_code
from app.services.account_seed import seed_default_chart_of_accounts

RUN_TAG = f"{os.getpid() % 1000}_{int(time.time()) % 100000}"


# =============================================================================
# 1. TEST BACKEND TIMEZONE HELPER
# =============================================================================

def test_backend_timezone_helper_functions():
    """
    Pastikan get_now_wib(), get_today_wib(), dan get_now_wib_naive()
    mengembalikan waktu dan tanggal zona waktu Asia/Jakarta (WIB = UTC+7).
    """
    now = get_now_wib()
    assert now.tzinfo is not None, "get_now_wib harus timezone-aware"

    today = get_today_wib()
    assert isinstance(today, date)
    assert today == now.date()

    naive_now = get_now_wib_naive()
    assert naive_now.tzinfo is None, "get_now_wib_naive harus timezone-naive"
    assert naive_now.year == now.year
    assert naive_now.month == now.month
    assert naive_now.day == now.day

    # Verifikasi alias
    assert today_wib() == get_today_wib()
    assert now_wib().date() == get_now_wib().date()


# =============================================================================
# 2. TEST OPTIMASI BATCH QUERY DI post_entry()
# =============================================================================

def test_post_entry_batch_query_account_resolution():
    """
    Memverifikasi bahwa post_entry() berhasil menyelesaikan akun secara batch (in_ query)
    dan memvalidasi multi-line journal entry tanpa kegagalan.
    """
    db = next(get_db())

    # Pastikan CoA tersedia
    seed_default_chart_of_accounts(db)

    # Pastikan ada user dan store untuk posting jurnal
    admin_user = db.query(User).first()
    store = db.query(WarehouseStore).first()
    assert admin_user is not None and store is not None

    entry_date = get_today_wib()

    # Buat entri jurnal 4 baris akun:
    # D: 1101 (Kas Tunai) Rp 100.000
    # D: 1102 (Kas Bank) Rp 50.000
    # K: 4101 (Penjualan) Rp 135.000
    # K: 2102 (PPN Keluaran) Rp 15.000
    lines = [
        {"account_code": "1101", "debit": 100000.0, "credit": 0.0, "description": "Penerimaan Kas"},
        {"account_code": "1102", "debit": 50000.0, "credit": 0.0, "description": "Penerimaan Transfer"},
        {"account_code": "4101", "debit": 0.0, "credit": 135000.0, "description": "Pendapatan Penjualan"},
        {"account_code": "2102", "debit": 0.0, "credit": 15000.0, "description": "Utang PPN Keluaran"},
    ]

    journal = post_entry(
        db=db,
        store_id=store.id,
        entry_date=entry_date,
        source_type=JournalSourceTypeEnum.MANUAL_ADJUSTMENT,
        source_ref=f"TEST-BATCH-{RUN_TAG}",
        description=f"Uji Batch Resolution Akun {RUN_TAG}",
        lines=lines,
        created_by=admin_user.id
    )

    db.commit()

    assert journal is not None
    assert journal.id is not None
    assert len(journal.lines) == 4
    assert float(journal.total_debit) == 150000.0
    assert float(journal.total_credit) == 150000.0

    # Verifikasi keseimbangan debit & kredit
    sum_debit = sum(Decimal(str(l.debit)) for l in journal.lines)
    sum_credit = sum(Decimal(str(l.credit)) for l in journal.lines)
    assert sum_debit == sum_credit == Decimal("150000.00")


def test_post_entry_batch_query_rejects_unknown_account():
    """
    Memverifikasi bahwa jika ada akun yang tidak valid / tidak terdaftar,
    post_entry() tetap melempar ValueError secara teratur.
    """
    db = next(get_db())
    admin_user = db.query(User).first()
    store = db.query(WarehouseStore).first()

    lines = [
        {"account_code": "1101", "debit": 10000.0, "credit": 0.0},
        {"account_code": "9999_NON_EXISTENT", "debit": 0.0, "credit": 10000.0},
    ]

    with pytest.raises(ValueError, match="tidak ditemukan"):
        post_entry(
            db=db,
            store_id=store.id,
            entry_date=get_today_wib(),
            source_type=JournalSourceTypeEnum.MANUAL_ADJUSTMENT,
            source_ref=f"TEST-UNKNOWN-{RUN_TAG}",
            description="Uji Akun Tidak Ada",
            lines=lines,
            created_by=admin_user.id
        )
