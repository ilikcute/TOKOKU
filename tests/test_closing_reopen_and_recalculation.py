import os
import sys
import time
from datetime import date, datetime
from decimal import Decimal
import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from main import app
from app.database import get_db
from app.models import (
    WarehouseStore, User, Role, ShiftLog, ShiftStatusEnum,
    DailyClosing, MonthlyClosing, Transaction, TransactionDetail,
    PaymentMethodEnum, Product, Category, ClosingStatusEnum
)
from app.auth import get_password_hash, create_access_token

client = TestClient(app)
RUN_TAG = f"{os.getpid() % 1000}_{int(time.time()) % 100000}"


@pytest.fixture(scope="module")
def reopen_fixture():
    db = next(get_db())

    store = WarehouseStore(
        code=f"STR-REOPEN-{RUN_TAG}",
        name=f"Store Reopen {RUN_TAG}",
        type="STORE",
        address="Jl. Reopen Testing",
        phone="08199988877"
    )
    db.add(store)
    db.commit()
    db.refresh(store)

    role_admin = db.query(Role).filter(Role.name == "Admin").first()
    if not role_admin:
        role_admin = Role(name="Admin", description="Administrator")
        db.add(role_admin)
        db.commit()
        db.refresh(role_admin)

    admin_user = User(
        username=f"adm_reopen_{RUN_TAG}",
        password_hash=get_password_hash("admin123"),
        full_name="Admin Reopen",
        role_id=role_admin.id,
        is_active=True
    )
    db.add(admin_user)
    db.commit()
    db.refresh(admin_user)

    admin_token = create_access_token(data={"sub": admin_user.username, "role": "Admin", "store_id": store.id})

    cat = Category(name=f"Cat Reopen {RUN_TAG}")
    db.add(cat)
    db.commit()
    db.refresh(cat)

    prod = Product(
        barcode=f"BC-REOPEN-{RUN_TAG}",
        code=f"PRD-REOPEN-{RUN_TAG}",
        sku=f"SKU-REOPEN-{RUN_TAG}",
        name=f"Produk Reopen {RUN_TAG}",
        category_id=cat.id,
        buy_price=Decimal("10000.00"),
        sell_price=Decimal("15000.00"),
        is_active=True
    )
    db.add(prod)
    db.commit()
    db.refresh(prod)

    yield {
        "store": store,
        "admin": admin_user,
        "token": admin_token,
        "prod": prod
    }


def test_shift_reopen_and_adjust_cash(reopen_fixture):
    store = reopen_fixture["store"]
    user = reopen_fixture["admin"]
    token = reopen_fixture["token"]
    headers = {"Authorization": f"Bearer {token}"}

    # 1. Buka shift baru via API
    open_res = client.post(
        "/api/shifts/open",
        json={
            "store_id": store.id,
            "shift_number": "1",
            "register_no": f"POS-T1-{RUN_TAG}",
            "initial_cash_float": 100000.0
        },
        headers=headers
    )
    assert open_res.status_code == 200, open_res.text
    shift_data = open_res.json()
    shift_id = shift_data["shift_id"]

    # 2. Tutup shift
    close_res = client.post(
        "/api/shifts/close",
        json={
            "shift_id": shift_id,
            "actual_cash_counted": 120000.0,
            "discrepancy_note": "Hitung fisik awal"
        },
        headers=headers
    )
    assert close_res.status_code == 200, close_res.text

    # 3. Adjust cash count tanpa buka shift
    adj_res = client.post(
        f"/api/shifts/{shift_id}/adjust-cash-count",
        json={
            "actual_cash_counted": 125000.0,
            "reason": "Koreksi selisih hitung fisik kasir"
        },
        headers=headers
    )
    assert adj_res.status_code == 200, adj_res.text
    adj_data = adj_res.json()
    assert adj_data["success"] is True
    assert float(adj_data["actual_cash_counted"]) == 125000.0

    # 4. Reopen shift
    reopen_res = client.post(
        f"/api/shifts/{shift_id}/reopen",
        json={"reason": "Kasir ada transaksi susulan"},
        headers=headers
    )
    assert reopen_res.status_code == 200, reopen_res.text
    assert reopen_res.json()["status"] == "OPEN"

    # Verifikasi status di DB dengan fresh session
    db = next(get_db())
    db_shift = db.query(ShiftLog).filter(ShiftLog.id == shift_id).first()
    assert db_shift is not None
    assert db_shift.status == ShiftStatusEnum.OPEN
    assert db_shift.end_time is None

    # Tutup kembali shift untuk kebersihan
    re_close = client.post(
        "/api/shifts/close",
        json={
            "shift_id": shift_id,
            "actual_cash_counted": 125000.0,
            "discrepancy_note": "Tutup kembali setelah koreksi"
        },
        headers=headers
    )
    assert re_close.status_code == 200


def test_reopen_eod_and_fk_unlinking(reopen_fixture):
    db = next(get_db())
    store = reopen_fixture["store"]
    user = reopen_fixture["admin"]
    token = reopen_fixture["token"]
    headers = {"Authorization": f"Bearer {token}"}
    target_date = "2026-10-25"

    # 1. Buat shift historis di target_date
    shift2 = ShiftLog(
        store_id=store.id,
        user_id=user.id,
        shift_number="2",
        register_no=f"POS-T2-{RUN_TAG}",
        start_time=datetime.strptime(f"{target_date} 08:00:00", "%Y-%m-%d %H:%M:%S"),
        end_time=datetime.strptime(f"{target_date} 21:00:00", "%Y-%m-%d %H:%M:%S"),
        initial_cash_float=Decimal("50000.00"),
        actual_cash_counted=Decimal("80000.00"),
        expected_cash_end=Decimal("80000.00"),
        total_cash_sales=Decimal("30000.00"),
        discrepancy_amount=Decimal("0.00"),
        status=ShiftStatusEnum.CLOSED
    )
    db.add(shift2)
    db.commit()
    db.refresh(shift2)
    shift_id = shift2.id

    # Buat transaksi di target_date
    trx = Transaction(
        transaction_no=f"TRX-TEST-REOPEN-{RUN_TAG}-1",
        store_id=store.id,
        user_id=user.id,
        shift_id=shift_id,
        payment_method=PaymentMethodEnum.CASH,
        subtotal=Decimal("30000.00"),
        tax=Decimal("0.00"),
        discount_promo=Decimal("0.00"),
        grand_total=Decimal("30000.00"),
        pay_amount=Decimal("30000.00"),
        change_amount=Decimal("0.00"),
        status="SUCCESS",
        created_at=datetime.strptime(f"{target_date} 10:00:00", "%Y-%m-%d %H:%M:%S")
    )
    db.add(trx)
    db.commit()
    db.refresh(trx)

    # 2. Jalankan Tutup Hari (EOD)
    eod_res = client.post(
        "/api/eod/close-day",
        json={"store_id": store.id, "closing_date": target_date},
        headers=headers
    )
    assert eod_res.status_code == 200, eod_res.text

    # Cek bahwa transaksi terhubung ke daily_closing_id
    db = next(get_db())
    trx_db = db.query(Transaction).filter(Transaction.id == trx.id).first()
    assert trx_db.daily_closing_id is not None
    d_closing_id = trx_db.daily_closing_id

    # 3. Guard: Buka shift harus DITOLAK karena transaksinya terkunci EOD
    shift_reopen_fail = client.post(
        f"/api/shifts/{shift_id}/reopen",
        json={"reason": "Harusnya gagal karena EOD aktif"},
        headers=headers
    )
    assert shift_reopen_fail.status_code == 400
    assert "Tutup Hari" in shift_reopen_fail.text

    # 4. Jalankan Reopen Tutup Hari (reopen-day)
    # Ini mengetes unlinking FK transactions_ibfk_2 tanpa constraint error!
    reopen_day_res = client.post(
        "/api/eod/reopen-day",
        json={
            "store_id": store.id,
            "closing_date": target_date,
            "reason": "Test reopen EOD unlinking"
        },
        headers=headers
    )
    assert reopen_day_res.status_code == 200, reopen_day_res.text
    assert reopen_day_res.json()["success"] is True

    # 5. Verifikasi bahwa trx.daily_closing_id telah NULL dan DailyClosing terhapus
    db = next(get_db())
    trx_rechecked = db.query(Transaction).filter(Transaction.id == trx.id).first()
    assert trx_rechecked.daily_closing_id is None

    deleted_closing = db.query(DailyClosing).filter(DailyClosing.id == d_closing_id).first()
    assert deleted_closing is None

    # 6. Sekarang buka shift kembali -> harus BERHASIL!
    shift_reopen_ok = client.post(
        f"/api/shifts/{shift_id}/reopen",
        json={"reason": "Sekarang bisa dibuka kembali"},
        headers=headers
    )
    assert shift_reopen_ok.status_code == 200
    assert shift_reopen_ok.json()["status"] == "OPEN"


def test_reopen_eom_and_waterfall_unlock(reopen_fixture):
    db = next(get_db())
    store = reopen_fixture["store"]
    user = reopen_fixture["admin"]
    token = reopen_fixture["token"]
    headers = {"Authorization": f"Bearer {token}"}
    target_date = "2026-09-20"
    year = 2026
    month = 9

    # 1. Buat shift historis di September 2026
    shift3 = ShiftLog(
        store_id=store.id,
        user_id=user.id,
        shift_number="3",
        register_no=f"POS-T3-{RUN_TAG}",
        start_time=datetime.strptime(f"{target_date} 08:00:00", "%Y-%m-%d %H:%M:%S"),
        end_time=datetime.strptime(f"{target_date} 20:00:00", "%Y-%m-%d %H:%M:%S"),
        initial_cash_float=Decimal("10000.00"),
        actual_cash_counted=Decimal("10000.00"),
        expected_cash_end=Decimal("10000.00"),
        status=ShiftStatusEnum.CLOSED
    )
    db.add(shift3)
    db.commit()
    db.refresh(shift3)

    # 2. Tutup Hari untuk 2026-09-20
    eod_res = client.post(
        "/api/eod/close-day",
        json={"store_id": store.id, "closing_date": target_date},
        headers=headers
    )
    assert eod_res.status_code == 200, eod_res.text

    db = next(get_db())
    d_closing = db.query(DailyClosing).filter(
        DailyClosing.store_id == store.id,
        DailyClosing.closing_date == target_date
    ).first()
    assert d_closing is not None

    # 3. Tutup Bulan (EOM) untuk 2026-09
    eom_res = client.post(
        "/api/eod/close-month",
        json={"store_id": store.id, "period_year": year, "period_month": month},
        headers=headers
    )
    assert eom_res.status_code == 200, eom_res.text

    # Verifikasi daily closing terhubung ke monthly_closing_id
    db = next(get_db())
    d_closing_refreshed = db.query(DailyClosing).filter(DailyClosing.id == d_closing.id).first()
    assert d_closing_refreshed.monthly_closing_id is not None
    m_closing_id = d_closing_refreshed.monthly_closing_id

    # 4. Guard: Coba buka Tutup Hari saat EOM masih aktif -> harus DITOLAK!
    reopen_day_blocked = client.post(
        "/api/eod/reopen-day",
        json={"store_id": store.id, "closing_date": target_date, "reason": "Coba buka saat EOM aktif"},
        headers=headers
    )
    assert reopen_day_blocked.status_code == 400
    assert "EOM" in reopen_day_blocked.text

    # 5. Jalankan Reopen Tutup Bulan (reopen-month)
    # Ini mengetes unlinking FK daily_closings_ibfk_2 tanpa constraint error!
    reopen_month_res = client.post(
        "/api/eod/reopen-month",
        json={
            "store_id": store.id,
            "period_year": year,
            "period_month": month,
            "reason": "Test reopen EOM unlinking"
        },
        headers=headers
    )
    assert reopen_month_res.status_code == 200, reopen_month_res.text
    assert reopen_month_res.json()["success"] is True

    # 6. Verifikasi d_closing.monthly_closing_id telah di-unlink (menjadi NULL)
    db = next(get_db())
    d_closing_unlinked = db.query(DailyClosing).filter(DailyClosing.id == d_closing.id).first()
    assert d_closing_unlinked.monthly_closing_id is None

    deleted_m = db.query(MonthlyClosing).filter(MonthlyClosing.id == m_closing_id).first()
    assert deleted_m is None

    # 7. Sekarang jalankan reopen Tutup Hari -> harus BERHASIL!
    reopen_day_ok = client.post(
        "/api/eod/reopen-day",
        json={"store_id": store.id, "closing_date": target_date, "reason": "Buka setelah EOM di-reopen"},
        headers=headers
    )
    assert reopen_day_ok.status_code == 200
    assert reopen_day_ok.json()["success"] is True
