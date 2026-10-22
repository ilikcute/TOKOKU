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
