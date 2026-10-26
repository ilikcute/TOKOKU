import os
import sys
import time
from datetime import date, datetime, timedelta
from decimal import Decimal
import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from main import app
from app.database import get_db
from app.models import (
    WarehouseStore, User, Role, ShiftLog, ShiftStatusEnum,
    DailyClosing, MonthlyClosing, ClosingStatusEnum, Product, Category
)
from app.auth import get_password_hash, create_access_token
from desktop.views.receipt_dialog import format_eom_report_text
from desktop.api_client import api_client

client = TestClient(app)
RUN_TAG = f"EOM_{os.getpid() % 1000}_{int(time.time()) % 100000}"


def extract_err(res):
    body = res.json()
    if isinstance(body, dict):
        if "detail" in body:
            return body["detail"]
        if "error" in body and isinstance(body["error"], dict) and "message" in body["error"]:
            return body["error"]["message"]
    return str(body)


@pytest.fixture(scope="module")
def eom_fixture():
    db = next(get_db())

    # 1. Store
    store = WarehouseStore(
        code=f"STR-{RUN_TAG}",
        name=f"Store Audit EOM {RUN_TAG}",
        type="STORE",
        address="Jl. Audit EOM",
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

    # 3. User
    user = User(
        username=f"admin_{RUN_TAG}",
        password_hash=get_password_hash("password123"),
        full_name="Admin EOM Auditor",
        role_id=role_admin.id,
        is_active=True
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    store_id = store.id
    user_id = user.id
    token = create_access_token({"sub": user.username, "role": role_admin.name, "user_id": user.id})

    return {
        "store_id": store_id,
        "user_id": user_id,
        "token": token,
        "headers": {"Authorization": f"Bearer {token}"}
    }


def test_close_the_day_rejected_on_eom_locked_month(eom_fixture):
    """
    Finding 3: Tutup Hari (EOD) DITOLAK dengan status 400 jika bulan target sudah
    pernah ditutup buku bulanan (EOM LOCKED), mencegah 500 downstream journal error.
    """
    db = next(get_db())
    store_id = eom_fixture["store_id"]
    user_id = eom_fixture["user_id"]
    headers = eom_fixture["headers"]

    # Buat MonthlyClosing LOCKED untuk 2025-05
    lock_year = 2025
    lock_month = 5
    m_closing = MonthlyClosing(
        closing_no=f"EOM-TEST-{lock_year}{lock_month:02d}",
        store_id=store_id,
        period_year=lock_year,
        period_month=lock_month,
        total_days_operated=1,
        total_shifts=1,
        total_transactions=1,
        grand_total_sales=100000.0,
        total_cash=100000.0,
        total_qris=0.0,
        total_debit=0.0,
        total_credit=0.0,
        total_discrepancy=0.0,
        total_inventory_items=10,
        total_inventory_cost_value=500000.0,
        total_dpp=90090.0,
        total_tax=9910.0,
        closed_by=user_id,
        status=ClosingStatusEnum.LOCKED,
        notes="Locked test period"
    )
    db.add(m_closing)
    db.commit()

    # Coba tutup hari pada 2025-05-15
    res = client.post(
        "/api/eod/close-day",
        json={"store_id": store_id, "closing_date": "2025-05-15", "notes": "Coba EOD di bulan terkunci"},
        headers=headers
    )
    assert res.status_code == 400
    err_msg = extract_err(res)
    assert "EOM LOCKED" in err_msg or "sudah ditutup buku permanen" in err_msg


def test_month_range_validation_in_preview_and_close(eom_fixture):
    """
    Finding 10: preview_monthly_closing dan close_the_month menolak bulan tidak valid (1-12)
    dengan 400 Bad Request, bukan 500 IllegalMonthError.
    """
    store_id = eom_fixture["store_id"]
    headers = eom_fixture["headers"]

    # Bulan 13 di preview
    res_prev = client.get(
        f"/api/eod/monthly/preview?store_id={store_id}&period_year=2026&period_month=13",
        headers=headers
    )
    assert res_prev.status_code == 400
    assert "1 sampai 12" in extract_err(res_prev)

    # Bulan 0 di close-month
    res_close = client.post(
        "/api/eod/close-month",
        json={"store_id": store_id, "period_year": 2026, "period_month": 0},
        headers=headers
    )
    assert res_close.status_code == 400
    assert "1 sampai 12" in extract_err(res_close)


def test_snapshot_failure_raises_500_and_does_not_swallow(eom_fixture, monkeypatch):
    """
    Finding 1: Jika generate_monthly_stock_snapshot gagal/exception, close_the_month
    wajib rollback dan raise 500 error, tidak menelan error dan tidak mengunci EOM kosong.
    """
    store_id = eom_fixture["store_id"]
    user_id = eom_fixture["user_id"]
    headers = eom_fixture["headers"]
    db = next(get_db())

    # Mock daily closing di 2025-06
    d_close = DailyClosing(
        closing_no=f"Z-TEST-{RUN_TAG}-20250601",
        store_id=store_id,
        closing_date=date(2025, 6, 1),
        total_shifts=1,
        total_transactions=1,
        grand_total_sales=50000.0,
        total_cash=50000.0,
        total_qris=0.0,
        total_debit=0.0,
        total_credit=0.0,
        total_cash_float=0.0,
        total_discrepancy=0.0,
        closed_by=user_id,
        status=ClosingStatusEnum.CLOSED
    )
    db.add(d_close)
    db.commit()

    import app.services.inventory_ledger_service as inv_service

    def _mock_failing_snapshot(*args, **kwargs):
        raise RuntimeError("SIMULATED DATABASE DEADLOCK IN SNAPSHOT")

    monkeypatch.setattr(inv_service, "generate_monthly_stock_snapshot", _mock_failing_snapshot)

    res = client.post(
        "/api/eod/close-month",
        json={"store_id": store_id, "period_year": 2025, "period_month": 6, "force_unclosed_days": True},
        headers=headers
    )
    assert res.status_code == 500
    assert "Gagal mengkompilasi snapshot" in extract_err(res)

    # Pastikan MonthlyClosing TIDAK tersimpan di database
    check_m = db.query(MonthlyClosing).filter(
        MonthlyClosing.store_id == store_id,
        MonthlyClosing.period_year == 2025,
        MonthlyClosing.period_month == 6
    ).first()
    assert check_m is None


def test_list_monthly_closings_joinedload_and_year_filter(eom_fixture):
    """
    Finding 5 & 11: list_monthly_closings eager-load relasi store & user dan
    mendukung filter year serta limit 60.
    """
    store_id = eom_fixture["store_id"]
    headers = eom_fixture["headers"]

    res = client.get(
        f"/api/eod/monthly/history?store_id={store_id}&year=2025&limit=10",
        headers=headers
    )
    assert res.status_code == 200
    data = res.json()
    assert isinstance(data, list)
    if data:
        # Relasi store_name dan closed_by terisi tanpa N+1 error
        assert "store_name" in data[0]
        assert "closed_by" in data[0]
        assert data[0]["period_year"] == 2025


def test_format_eom_report_text_includes_tax_breakdown():
    """
    Finding 7: format_eom_report_text mencetak bagian Rekapitulasi Perpajakan (PPN)
    jika terdapat total_tax atau total_dpp.
    """
    sample_eom = {
        "closing_no": "EOM-1-202610",
        "period": "2026-10",
        "store_name": "TOKOKU UTAMA",
        "closed_by": "Budi Supervisor",
        "created_at": "2026-10-31 23:59:00",
        "total_days_operated": 30,
        "total_shifts": 60,
        "total_transactions": 2500,
        "total_cash": 45000000.0,
        "total_qris": 20000000.0,
        "total_debit": 10000000.0,
        "total_credit": 5000000.0,
        "total_discrepancy": 0.0,
        "grand_total_sales": 80000000.0,
        "total_dpp": 71428571.0,
        "total_tax": 8571429.0,
        "total_non_taxable_sales": 0.0,
        "total_inventory_items": 1500,
        "total_inventory_cost_value": 350000000.0
    }

    report_txt = format_eom_report_text(sample_eom)
    assert "REKAPITULASI PERPAJAKAN (PPN):" in report_txt
    assert "DPP Kena Pajak:" in report_txt
    assert "PPN Terutang  :" in report_txt
    assert "71.428.571" in report_txt
    assert "8.571.429" in report_txt


def test_api_client_preview_monthly_closing_exists():
    """
    Finding 4: api_client memiliki method preview_monthly_closing dan parameter
    pendukung di close_month dan get_monthly_closings.
    """
    assert hasattr(api_client, "preview_monthly_closing")
    assert callable(api_client.preview_monthly_closing)
    assert hasattr(api_client, "close_month")
    assert hasattr(api_client, "get_monthly_closings")
