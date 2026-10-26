import os
import sys
import time
import uuid
from datetime import date, datetime, timedelta
from decimal import Decimal
import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from main import app
from app.database import get_db
from app.models import (
    WarehouseStore, User, Role, ShiftLog, ShiftStatusEnum,
    DailyClosing, MonthlyClosing, Transaction, TransactionDetail,
    PaymentMethodEnum, Product, Category, ClosingStatusEnum,
    SalesReturn, SalesReturnDetail
)
from app.auth import get_password_hash, create_access_token

client = TestClient(app)
RUN_TAG = f"{os.getpid() % 1000}_{int(time.time()) % 100000}"


def extract_err(res):
    body = res.json()
    if isinstance(body, dict):
        if "detail" in body:
            return body["detail"]
        if "error" in body and isinstance(body["error"], dict) and "message" in body["error"]:
            return body["error"]["message"]
    return str(body)


@pytest.fixture(scope="module")
def audit_m4_fixture():
    db = next(get_db())

    # 1. Store
    store = db.query(WarehouseStore).filter(WarehouseStore.code == f"M4-STR-{RUN_TAG}").first()
    if not store:
        store = WarehouseStore(
            code=f"M4-STR-{RUN_TAG}",
            name=f"Store Audit M4 {RUN_TAG}",
            type="STORE",
            address="Jl. Audit No. 4",
            phone="0812345678"
        )
        db.add(store)
        db.commit()
        db.refresh(store)

    # 2. Roles
    role_admin = db.query(Role).filter(Role.name == "Admin").first()
    if not role_admin:
        role_admin = Role(name="Admin", description="Administrator")
        db.add(role_admin)
        db.commit()
        db.refresh(role_admin)

    role_cashier = db.query(Role).filter(Role.name == "Cashier").first()
    if not role_cashier:
        role_cashier = Role(name="Cashier", description="Kasir")
        db.add(role_cashier)
        db.commit()
        db.refresh(role_cashier)

    # 3. Users
    user_admin = db.query(User).filter(User.username == f"adm_m4_{RUN_TAG}").first()
    if not user_admin:
        user_admin = User(
            username=f"adm_m4_{RUN_TAG}",
            password_hash=get_password_hash("password123"),
            full_name="Admin Audit M4",
            role_id=role_admin.id,
            is_active=True
        )
        db.add(user_admin)
        db.commit()
        db.refresh(user_admin)

    user_cashier = db.query(User).filter(User.username == f"csh_m4_{RUN_TAG}").first()
    if not user_cashier:
        user_cashier = User(
            username=f"csh_m4_{RUN_TAG}",
            password_hash=get_password_hash("password123"),
            full_name="Cashier Audit M4",
            role_id=role_cashier.id,
            is_active=True
        )
        db.add(user_cashier)
        db.commit()
        db.refresh(user_cashier)

    admin_token = create_access_token(data={"sub": user_admin.username})
    cashier_token = create_access_token(data={"sub": user_cashier.username})

    store_id = store.id
    admin_id = user_admin.id
    cashier_id = user_cashier.id

    # 4. Product & Category
    cat = db.query(Category).first()
    if not cat:
        cat = Category(name=f"Cat M4 {RUN_TAG}", default_is_taxable=True)
        db.add(cat)
        db.commit()
        db.refresh(cat)

    prod = Product(
        code=f"PRD-M4-{RUN_TAG}",
        sku=f"SKU-M4-{RUN_TAG}",
        barcode=f"BC-M4-{RUN_TAG}",
        name=f"Produk M4 {RUN_TAG}",
        category_id=cat.id,
        buy_price=10000.0,
        sell_price=20000.0,
        unit="PCS",
        is_taxable=True
    )
    db.add(prod)
    db.commit()
    db.refresh(prod)

    return {
        "store_id": store_id,
        "admin_id": admin_id,
        "cashier_id": cashier_id,
        "admin_headers": {"Authorization": f"Bearer {admin_token}"},
        "cashier_headers": {"Authorization": f"Bearer {cashier_token}"},
        "product_id": prod.id
    }


# =============================================================================
# S1: PREVIEW & CLOSE THE MONTH VERIFICATION
# =============================================================================

def test_preview_monthly_closing_detects_unclosed_active_days(audit_m4_fixture):
    """
    S1 — Pastikan endpoint preview EOM mendeteksi tanggal transaksi/shift
    yang belum di-EOD, menghitung hari kalender vs hari operasional,
    dan menandai can_close_month=False.
    """
    db = next(get_db())
    store_id = audit_m4_fixture["store_id"]
    admin_id = audit_m4_fixture["admin_id"]
    cashier_id = audit_m4_fixture["cashier_id"]
    headers = audit_m4_fixture["admin_headers"]

    # Periode uji: 2023-05 (31 hari)
    # Buat DailyClosing untuk tanggal 2023-05-10
    d_close = DailyClosing(
        store_id=store_id,
        closing_no=f"Z-PREV1-{RUN_TAG}",
        closing_date=date(2023, 5, 10),
        closed_by=admin_id,
        total_shifts=1,
        total_transactions=5,
        grand_total_sales=100000.0,
        total_cash=100000.0,
        total_qris=0.0,
        total_debit=0.0,
        total_credit=0.0,
        total_cash_float=50000.0,
        total_discrepancy=0.0,
        status=ClosingStatusEnum.LOCKED
    )
    db.add(d_close)

    # Buat Shift tertutup di tanggal 2023-05-15
    shift15 = ShiftLog(
        shift_number="Shift 1",
        store_id=store_id,
        user_id=cashier_id,
        start_time=datetime(2023, 5, 15, 8, 0, 0),
        end_time=datetime(2023, 5, 15, 16, 0, 0),
        initial_cash_float=50000.0,
        status=ShiftStatusEnum.CLOSED
    )
    db.add(shift15)
    db.flush()

    # Buat Transaksi di tanggal 2023-05-15 (BELUM DI-EOD)
    trx = Transaction(
        transaction_no=f"TRX-PREV-{RUN_TAG}-1",
        shift_id=shift15.id,
        store_id=store_id,
        user_id=cashier_id,
        subtotal=50000.0,
        grand_total=50000.0,
        payment_method=PaymentMethodEnum.CASH,
        pay_amount=50000.0,
        change_amount=0.0,
        created_at=datetime(2023, 5, 15, 14, 30, 0)
    )
    db.add(trx)
    db.commit()

    # Panggil preview endpoint
    res = client.get(
        f"/api/eod/monthly/preview?store_id={store_id}&period_year=2023&period_month=5",
        headers=headers
    )
    assert res.status_code == 200, res.text
    data = res.json()

    assert data["period"] == "2023-05"
    assert data["calendar_days"] == 31
    assert data["total_days_operated"] == 1  # 1 DailyClosing
    assert "2023-05-15" in data["unclosed_active_dates"]
    assert data["can_close_month"] is False
    assert "belum di-EOD" in data["warning"]
    assert "2023-05-15" not in data["unoperated_dates"]


def test_close_the_month_blocked_when_active_dates_unclosed(audit_m4_fixture):
    """
    S1 — Pastikan close_the_month menolak keras (HTTP 400) bila ada tanggal
    aktif yang belum di-EOD, menyajikan tanggal yang terlewat dalam detail error.
    """
    store_id = audit_m4_fixture["store_id"]
    headers = audit_m4_fixture["admin_headers"]

    payload = {
        "store_id": store_id,
        "period_year": 2023,
        "period_month": 5,
        "notes": "Percobaan EOM dengan hari aktif bolong",
        "force_unclosed_days": False
    }

    res = client.post("/api/eod/close-month", json=payload, headers=headers)
    assert res.status_code == 400, res.text
    err_text = extract_err(res)
    assert "Tutup Buku Bulanan (EOM) ditolak!" in err_text
    assert "2023-05-15" in err_text
    assert "belum dilakukan Tutup Harian" in err_text


def test_close_the_month_allows_force_override_if_explicit(audit_m4_fixture):
    """
    S1 — Jika Admin secara sadar menyertakan force_unclosed_days=True,
    EOM dapat diproses dengan mencantumkan status LOCKED.
    """
    store_id = audit_m4_fixture["store_id"]
    headers = audit_m4_fixture["admin_headers"]

    payload = {
        "store_id": store_id,
        "period_year": 2023,
        "period_month": 5,
        "notes": "Override force EOM",
        "force_unclosed_days": True
    }

    res = client.post("/api/eod/close-month", json=payload, headers=headers)
    assert res.status_code == 200, res.text
    report = res.json()["eom_report"]

    assert report["period"] == "2023-05"
    assert report["calendar_days"] == 31
    assert report["total_days_operated"] == 1
    assert report["unoperated_days_count"] == 30
    assert report["warning"] is not None


def test_close_the_month_clean_flow_and_calendar_analysis(audit_m4_fixture):
    """
    S1 — Alur bersih EOM: seluruh hari operasional sudah di-EOD.
    Respon eom_report memuat calendar_days, unoperated_dates, dan warning informatif.
    """
    db = next(get_db())
    store_id = audit_m4_fixture["store_id"]
    admin_id = audit_m4_fixture["admin_id"]
    headers = audit_m4_fixture["admin_headers"]

    # Periode uji: 2023-08 (31 hari)
    # Buat 2 hari DailyClosing: 2023-08-01 dan 2023-08-02
    d1 = DailyClosing(
        store_id=store_id,
        closing_no=f"Z-CLEAN1-{RUN_TAG}",
        closing_date=date(2023, 8, 1),
        closed_by=admin_id,
        total_shifts=1,
        total_transactions=2,
        grand_total_sales=40000.0,
        total_cash=40000.0,
        total_qris=0.0,
        total_debit=0.0,
        total_credit=0.0,
        total_cash_float=20000.0,
        total_discrepancy=0.0,
        status=ClosingStatusEnum.LOCKED
    )
    d2 = DailyClosing(
        store_id=store_id,
        closing_no=f"Z-CLEAN2-{RUN_TAG}",
        closing_date=date(2023, 8, 2),
        closed_by=admin_id,
        total_shifts=1,
        total_transactions=3,
        grand_total_sales=60000.0,
        total_cash=60000.0,
        total_qris=0.0,
        total_debit=0.0,
        total_credit=0.0,
        total_cash_float=20000.0,
        total_discrepancy=0.0,
        status=ClosingStatusEnum.LOCKED
    )
    db.add(d1)
    db.add(d2)
    db.commit()

    # Tidak ada transaksi atau shift di tanggal lain pada Agustus 2023
    # Panggil preview terlebih dahulu
    prev_res = client.get(
        f"/api/eod/monthly/preview?store_id={store_id}&period_year=2023&period_month=8",
        headers=headers
    )
    assert prev_res.status_code == 200
    prev_data = prev_res.json()
    assert prev_data["can_close_month"] is True
    assert len(prev_data["unclosed_active_dates"]) == 0
    assert prev_data["total_days_operated"] == 2
    assert prev_data["calendar_days"] == 31
    assert "2023-08-03" in prev_data["unoperated_dates"]

    # Eksekusi Tutup Bulan (EOM)
    eom_payload = {
        "store_id": store_id,
        "period_year": 2023,
        "period_month": 8,
        "notes": "EOM Normal Agustus 2023",
        "force_unclosed_days": False
    }
    close_res = client.post("/api/eod/close-month", json=eom_payload, headers=headers)
    assert close_res.status_code == 200, close_res.text
    rep = close_res.json()["eom_report"]

    assert rep["calendar_days"] == 31
    assert rep["total_days_operated"] == 2
    assert rep["unoperated_days_count"] == 29
    assert "2023-08-03" in rep["unoperated_dates"]
    assert "Toko beroperasi 2 hari dari total 31 hari kalender" in rep["warning"]
    assert rep["grand_total_sales"] == 100000.0


def test_close_the_month_duplicate_rejection(audit_m4_fixture):
    """
    Pastikan EOM kedua untuk bulan yang sama ditolak (400 atau 409).
    """
    store_id = audit_m4_fixture["store_id"]
    headers = audit_m4_fixture["admin_headers"]

    eom_payload = {
        "store_id": store_id,
        "period_year": 2023,
        "period_month": 8,
        "notes": "EOM Duplikat Agustus 2023",
        "force_unclosed_days": False
    }
    res = client.post("/api/eod/close-month", json=eom_payload, headers=headers)
    assert res.status_code in [400, 409]
    err_text = extract_err(res)
    assert "sudah pernah dilakukan" in err_text or "sudah pernah diproses" in err_text


# =============================================================================
# SAFEGUARDS: CLOSE THE DAY SHIFT GUARD
# =============================================================================

def test_close_the_day_rejects_open_shift(audit_m4_fixture):
    """
    Memverifikasi kekuatan EOD: close_the_day menolak jika masih ada shift
    dengan status OPEN pada tanggal yang hendak ditutup.
    """
    db = next(get_db())
    store_id = audit_m4_fixture["store_id"]
    cashier_id = audit_m4_fixture["cashier_id"]
    headers = audit_m4_fixture["admin_headers"]

    target_date = date(2023, 9, 20)

    # Buat shift yang masih OPEN
    open_shift = ShiftLog(
        shift_number="Shift 1",
        store_id=store_id,
        user_id=cashier_id,
        start_time=datetime(2023, 9, 20, 8, 0, 0),
        initial_cash_float=50000.0,
        status=ShiftStatusEnum.OPEN
    )
    db.add(open_shift)
    db.commit()

    payload = {
        "store_id": store_id,
        "closing_date": target_date.strftime("%Y-%m-%d"),
        "notes": "EOD coba-coba shift OPEN"
    }

    res = client.post("/api/eod/close-day", json=payload, headers=headers)
    assert res.status_code == 400, res.text
    err_text = extract_err(res)
    assert "TERBUKA (OPEN)" in err_text


def test_eod_excludes_void_transactions_and_cancelled_returns(audit_m4_fixture):
    """
    Memverifikasi bahwa transaksi VOID dan retur CANCELLED
    tidak diikutsertakan dalam penghitungan Z-Report Tutup Hari (EOD).
    """
    db = next(get_db())
    store_id = audit_m4_fixture["store_id"]
    cashier_id = audit_m4_fixture["cashier_id"]
    headers = audit_m4_fixture["admin_headers"]
    prod_id = audit_m4_fixture["product_id"]

    target_date = date(2023, 9, 25)
    s_time = datetime(2023, 9, 25, 8, 0, 0)
    e_time = datetime(2023, 9, 25, 17, 0, 0)

    # 1. Buat shift kasir CLOSED
    shift = ShiftLog(
        shift_number="Shift Audit Void",
        store_id=store_id,
        user_id=cashier_id,
        start_time=s_time,
        end_time=e_time,
        initial_cash_float=Decimal("50000.00"),
        total_cash_sales=Decimal("40000.00"),
        actual_cash_counted=Decimal("90000.00"),
        discrepancy_amount=Decimal("0.00"),
        status=ShiftStatusEnum.CLOSED
    )
    db.add(shift)
    db.commit()
    db.refresh(shift)

    # 2. Transaksi Valid (COMPLETED)
    trx_valid = Transaction(
        transaction_no=f"TRX-VAL-{RUN_TAG}",
        shift_id=shift.id,
        store_id=store_id,
        user_id=cashier_id,
        subtotal=Decimal("40000.00"),
        discount_promo=Decimal("0.00"),
        tax=Decimal("4400.00"),
        dpp=Decimal("40000.00"),
        grand_total=Decimal("44400.00"),
        payment_method=PaymentMethodEnum.CASH,
        pay_amount=Decimal("50000.00"),
        change_amount=Decimal("5600.00"),
        status="COMPLETED",
        created_at=s_time
    )
    db.add(trx_valid)
    db.flush()

    td_valid = TransactionDetail(
        transaction_id=trx_valid.id,
        product_id=prod_id,
        qty=Decimal("2.000"),
        sell_price=Decimal("20000.00"),
        subtotal=Decimal("40000.00"),
        is_taxable=True,
        line_cost=Decimal("20000.00")
    )
    db.add(td_valid)

    # 3. Transaksi Batal (VOID) - Seharusnya TIDAK masuk Z-Report
    trx_void = Transaction(
        transaction_no=f"TRX-VOID-{RUN_TAG}",
        shift_id=shift.id,
        store_id=store_id,
        user_id=cashier_id,
        subtotal=Decimal("60000.00"),
        discount_promo=Decimal("0.00"),
        tax=Decimal("6600.00"),
        dpp=Decimal("60000.00"),
        grand_total=Decimal("66600.00"),
        payment_method=PaymentMethodEnum.CASH,
        pay_amount=Decimal("70000.00"),
        change_amount=Decimal("3400.00"),
        status="VOID",
        created_at=s_time
    )
    db.add(trx_void)
    db.flush()

    td_void = TransactionDetail(
        transaction_id=trx_void.id,
        product_id=prod_id,
        qty=Decimal("3.000"),
        sell_price=Decimal("20000.00"),
        subtotal=Decimal("60000.00"),
        is_taxable=True,
        line_cost=Decimal("30000.00")
    )
    db.add(td_void)

    # 4. Retur Batal (CANCELLED) - Seharusnya TIDAK memotong penjualan/pajak
    sret_cancelled = SalesReturn(
        return_no=f"SRET-CAN-{RUN_TAG}",
        transaction_id=trx_valid.id,
        store_id=store_id,
        user_id=cashier_id,
        return_date=target_date,
        total_amount=Decimal("20000.00"),
        tax_amount=Decimal("2200.00"),
        status="CANCELLED",
        created_at=s_time
    )
    db.add(sret_cancelled)
    db.commit()

    # Eksekusi Tutup Hari
    payload = {
        "store_id": store_id,
        "closing_date": target_date.strftime("%Y-%m-%d"),
        "notes": "EOD test void & cancelled return"
    }
    res = client.post("/api/eod/close-day", json=payload, headers=headers)
    assert res.status_code == 200, res.text
    z_rep = res.json()["z_report"]

    # Validasi: Total transaksi harus 1 (bukan 2 karena void)
    assert z_rep["total_transactions"] == 1
    # Validasi: DPP harus 40000 (bukan 100000)
    assert Decimal(str(z_rep["total_dpp"])) == Decimal("40000.00")
    # Validasi: PPN harus 4400 (bukan 11000, dan tidak dipotong 2200 dari retur cancelled)
    assert Decimal(str(z_rep["total_tax"])) == Decimal("4400.00")

