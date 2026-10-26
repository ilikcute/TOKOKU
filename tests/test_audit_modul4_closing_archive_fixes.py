import json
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
    DailyClosing, MonthlyClosing, ClosingStatusEnum
)
from app.auth import get_password_hash, create_access_token

client = TestClient(app)
RUN_TAG = f"A{os.getpid() % 100}{int(time.time()) % 10000}"


def extract_err(res):
    body = res.json()
    if isinstance(body, dict):
        if "detail" in body:
            return body["detail"]
        if "error" in body and isinstance(body["error"], dict) and "message" in body["error"]:
            return body["error"]["message"]
    return str(body)


@pytest.fixture(scope="module")
def archive_fixture():
    db = next(get_db())

    # 1. Store
    store = WarehouseStore(
        code=f"S-{RUN_TAG}"[:20],
        name=f"Store Audit Archive {RUN_TAG}",
        type="STORE",
        address="Jl. Audit Archive",
        phone="0812345678"
    )
    db.add(store)
    db.commit()
    db.refresh(store)

    # 2. Roles: Auditor (only period_archive), Cashier (only shift_open), NoPerm (sales_view only)
    role_auditor = Role(
        name=f"Aud_{RUN_TAG}"[:30],
        description="Auditor with period_archive permission",
        permissions=json.dumps(["period_archive"])
    )
    role_cashier = Role(
        name=f"Kas_{RUN_TAG}"[:30],
        description="Cashier role",
        permissions=json.dumps(["shift_open", "shift_close"])
    )
    role_noperm = Role(
        name=f"Gst_{RUN_TAG}"[:30],
        description="No archive perm",
        permissions=json.dumps(["view_reports"])
    )
    db.add_all([role_auditor, role_cashier, role_noperm])
    db.commit()
    db.refresh(role_auditor)
    db.refresh(role_cashier)
    db.refresh(role_noperm)

    # 3. Users
    user_auditor = User(
        username=f"aud_{RUN_TAG}"[:30],
        password_hash=get_password_hash("password123"),
        full_name="Auditor User",
        role_id=role_auditor.id,
        is_active=True
    )
    user_cashier = User(
        username=f"csh_{RUN_TAG}"[:30],
        password_hash=get_password_hash("password123"),
        full_name="Cashier User",
        role_id=role_cashier.id,
        is_active=True
    )
    user_noperm = User(
        username=f"nop_{RUN_TAG}"[:30],
        password_hash=get_password_hash("password123"),
        full_name="No Perm User",
        role_id=role_noperm.id,
        is_active=True
    )
    db.add_all([user_auditor, user_cashier, user_noperm])
    db.commit()
    db.refresh(user_auditor)
    db.refresh(user_cashier)
    db.refresh(user_noperm)

    # 4. Create ShiftLog owned by cashier
    shift = ShiftLog(
        store_id=store.id,
        user_id=user_cashier.id,
        shift_number=f"SFT-{RUN_TAG}"[:20],
        register_no="POS-01",
        start_time=datetime.now() - timedelta(hours=8),
        end_time=datetime.now(),
        initial_cash_float=Decimal("100000.00"),
        total_cash_sales=Decimal("500000.00"),
        actual_cash_counted=Decimal("600000.00"),
        expected_cash_end=Decimal("600000.00"),
        discrepancy_amount=Decimal("0.00"),
        status=ShiftStatusEnum.CLOSED
    )
    db.add(shift)
    db.commit()
    db.refresh(shift)

    # 5. Create DailyClosing
    d_close = DailyClosing(
        store_id=store.id,
        closing_date=date.today() - timedelta(days=2),
        closing_no=f"CLS-{RUN_TAG}-001",
        closed_by=user_auditor.id,
        status=ClosingStatusEnum.CLOSED,
        total_shifts=1,
        total_transactions=10,
        grand_total_sales=Decimal("1500000.00"),
        total_cash=Decimal("1000000.00"),
        total_discrepancy=Decimal("0.00")
    )
    db.add(d_close)
    db.commit()
    db.refresh(d_close)

    # 6. Create MonthlyClosing
    m_close = MonthlyClosing(
        store_id=store.id,
        period_year=2025,
        period_month=11,
        closing_no=f"EOM-{RUN_TAG}-001",
        closed_by=user_auditor.id,
        status=ClosingStatusEnum.CLOSED,
        total_days_operated=30,
        total_shifts=60,
        total_transactions=300,
        grand_total_sales=Decimal("45000000.00"),
        total_inventory_cost_value=Decimal("12000000.00")
    )
    db.add(m_close)
    db.commit()
    db.refresh(m_close)

    token_auditor = create_access_token({"sub": user_auditor.username, "role": role_auditor.name, "user_id": user_auditor.id})
    token_cashier = create_access_token({"sub": user_cashier.username, "role": role_cashier.name, "user_id": user_cashier.id})
    token_noperm = create_access_token({"sub": user_noperm.username, "role": role_noperm.name, "user_id": user_noperm.id})

    return {
        "store_id": store.id,
        "shift_id": shift.id,
        "shift_number": shift.shift_number,
        "daily_closing_id": d_close.id,
        "daily_closing_no": d_close.closing_no,
        "monthly_closing_id": m_close.id,
        "monthly_closing_no": m_close.closing_no,
        "headers_auditor": {"Authorization": f"Bearer {token_auditor}"},
        "headers_cashier": {"Authorization": f"Bearer {token_cashier}"},
        "headers_noperm": {"Authorization": f"Bearer {token_noperm}"}
    }


def test_list_shifts_accessible_by_period_archive_perm(archive_fixture):
    """
    Finding 1: GET /api/shifts mengizinkan user yang hanya memiliki izin 'period_archive'.
    User tanpa permission apapun akan ditolak 403.
    """
    # 1. Auditor with period_archive can access
    res = client.get("/api/shifts", headers=archive_fixture["headers_auditor"], params={"store_id": archive_fixture["store_id"]})
    assert res.status_code == 200, f"Auditor should access shift history, got {res.status_code}: {res.text}"
    items = res.json()
    assert isinstance(items, list)
    assert any(s["id"] == archive_fixture["shift_id"] for s in items)

    # 2. User without archive permission gets 403
    res_noperm = client.get("/api/shifts", headers=archive_fixture["headers_noperm"], params={"store_id": archive_fixture["store_id"]})
    assert res_noperm.status_code == 403, f"Expected 403 for unauthorized user, got {res_noperm.status_code}"


def test_get_x_report_accessible_by_period_archive_perm(archive_fixture):
    """
    Finding 2: GET /api/shifts/{id}/x-report mengizinkan pengguna dengan izin 'period_archive'
    untuk mencetak/melihat X-Report milik kasir lain dari menu arsip.
    """
    shift_id = archive_fixture["shift_id"]

    # 1. Auditor with period_archive can inspect other cashier's shift
    res = client.get(f"/api/shifts/{shift_id}/x-report", headers=archive_fixture["headers_auditor"])
    assert res.status_code == 200, f"Auditor failed to view X-Report: {res.text}"
    data = res.json()
    assert data["shift_number"] == archive_fixture["shift_number"]
    assert "store_name" in data or "store" in data

    # 2. Kasir tanpa period_archive tidak bisa melihat X-Report shift kasir lain jika bukan miliknya
    # (Di fixture, shift_id adalah milik user_cashier, jadi cashier bisa lihat miliknya,
    # tetapi user_noperm tidak bisa)
    res_forbidden = client.get(f"/api/shifts/{shift_id}/x-report", headers=archive_fixture["headers_noperm"])
    assert res_forbidden.status_code == 403


def test_get_z_report_supports_both_closing_no_and_numeric_id(archive_fixture):
    """
    Finding 5 & 6: GET /api/eod/{closing_no} mendukung lookup via closing_no string
    maupun fallback via ID integer tabel, serta eager load store dan user.
    """
    closing_no = archive_fixture["daily_closing_no"]
    closing_id = archive_fixture["daily_closing_id"]

    # 1. Lookup via closing_no string
    res_str = client.get(f"/api/eod/{closing_no}", headers=archive_fixture["headers_auditor"])
    assert res_str.status_code == 200, f"Failed lookup by closing_no: {res_str.text}"
    data_str = res_str.json()
    assert data_str["closing_no"] == closing_no
    assert data_str["store_name"] != ""

    # 2. Lookup via numerical ID
    res_num = client.get(f"/api/eod/{closing_id}", headers=archive_fixture["headers_auditor"])
    assert res_num.status_code == 200, f"Failed lookup by numerical ID: {res_num.text}"
    data_num = res_num.json()
    assert data_num["closing_no"] == closing_no


def test_get_monthly_report_supports_both_closing_no_and_numeric_id(archive_fixture):
    """
    Finding 5 & 6: GET /api/eod/monthly-report/{closing_no} mendukung lookup via closing_no
    maupun fallback via ID integer tabel.
    """
    m_no = archive_fixture["monthly_closing_no"]
    m_id = archive_fixture["monthly_closing_id"]

    # 1. Lookup via closing_no string
    res_str = client.get(f"/api/eod/monthly-report/{m_no}", headers=archive_fixture["headers_auditor"])
    assert res_str.status_code == 200, f"Failed lookup by monthly closing_no: {res_str.text}"
    data_str = res_str.json()
    assert data_str["closing_no"] == m_no
    assert data_str["store_name"] != ""

    # 2. Lookup via numerical ID
    res_num = client.get(f"/api/eod/monthly-report/{m_id}", headers=archive_fixture["headers_auditor"])
    assert res_num.status_code == 200, f"Failed lookup by numerical ID: {res_num.text}"
    data_num = res_num.json()
    assert data_num["closing_no"] == m_no


def test_receipt_dialog_open_drawer_flag():
    """
    Finding 3: ReceiptDialog menerima parameter open_drawer=False sehingga saat
    mencetak ulang arsip laporan, laci kasir fisik TIDAK ikut terbuka secara otomatis.
    """
    import tkinter as tk
    try:
        root = tk.Tk()
        root.withdraw()
    except Exception:
        pytest.skip("Tkinter GUI not available in environment")

    try:
        from desktop.views.receipt_dialog import ReceiptDialog
        dialog = ReceiptDialog(root, "Test Reprint", "Sample Receipt Text", open_drawer=False)
        assert dialog.open_drawer is False
        dialog.destroy()
    finally:
        try:
            root.destroy()
        except Exception:
            pass


def test_closing_archive_view_search_and_mode_switch():
    """
    Finding 4 & 7: ClosingArchiveView handles mode changes by clearing table
    and resetting page, and filters results client-side when ent_search has query.
    """
    import tkinter as tk
    try:
        root = tk.Tk()
        root.withdraw()
    except Exception:
        pytest.skip("Tkinter GUI not available in environment")

    try:
        from desktop.views.closing_archive_view import ClosingArchiveView
        view = ClosingArchiveView(root, None)
        # Mock shift data
        view.shift_history = [
            {"id": 1, "shift_number": "SFT-001", "register_no": "POS-01", "cashier_name": "Budi"},
            {"id": 2, "shift_number": "SFT-002", "register_no": "POS-02", "cashier_name": "Siti"},
        ]
        view._render_table()
        assert len(view.tree.get_children()) == 2

        # Filter by search text
        view.ent_search.insert(0, "Siti")
        view._render_table()
        children = view.tree.get_children()
        assert len(children) == 1
        assert children[0] == "2"

        # Mode changed resets search and clears table
        view.arch_mode_var.set("DAILY")
        view._on_mode_changed()
        assert view.ent_search.get() == ""
        view.destroy()
    finally:
        try:
            root.destroy()
        except Exception:
            pass

