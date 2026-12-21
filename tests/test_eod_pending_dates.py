import pytest
from datetime import datetime, date, timedelta
from decimal import Decimal
from fastapi.testclient import TestClient
import tkinter as tk

from main import app
from app.database import get_db
from app.models import (
    ShiftLog, ShiftStatusEnum, User, Role, WarehouseStore,
    DailyClosing, ClosingStatusEnum, Transaction
)
from app.auth import get_password_hash
from desktop.views.eod_view import EODView

client = TestClient(app)

@pytest.fixture(scope="module")
def setup_pending_test_data():
    db = next(get_db())

    # 1. Store
    store = db.query(WarehouseStore).filter(WarehouseStore.code == "TKO-EOD-PEND").first()
    if not store:
        store = WarehouseStore(code="TKO-EOD-PEND", name="Toko EOD Pending Test", type="STORE", address="-", phone="-")
        db.add(store)
        db.commit()
        db.refresh(store)

    # 2. Roles
    admin_role = db.query(Role).filter(Role.name == "Admin").first()
    if not admin_role:
        admin_role = Role(name="Admin", description="Administrator")
        db.add(admin_role)
        db.commit()
        db.refresh(admin_role)

    # 3. User
    user = db.query(User).filter(User.username == "admin_eod_pending").first()
    if not user:
        user = User(
            username="admin_eod_pending",
            password_hash=get_password_hash("AdminPass123!"),
            full_name="Admin EOD Pending",
            role_id=admin_role.id,
            warehouse_store_id=store.id,
            is_active=True
        )
        db.add(user)
        db.commit()
        db.refresh(user)

    # Login to get token
    login_res = client.post("/api/auth/login", json={"username": "admin_eod_pending", "password": "AdminPass123!"})
    token = login_res.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    # Clean old test data for this store
    db.query(DailyClosing).filter(DailyClosing.store_id == store.id).delete()
    db.query(ShiftLog).filter(ShiftLog.store_id == store.id).delete()
    db.commit()

    # Create shifts for 3 different dates:
    # Day 1: 2026-08-10 (Shift CLOSED, no DailyClosing -> pending READY)
    s1 = ShiftLog(
        shift_number="1",
        register_no="POS-01",
        store_id=store.id,
        user_id=user.id,
        start_time=datetime(2026, 8, 10, 8, 0, 0),
        end_time=datetime(2026, 8, 10, 16, 0, 0),
        initial_cash_float=Decimal("50000.00"),
        total_cash_sales=Decimal("150000.00"),
        status=ShiftStatusEnum.CLOSED
    )

    # Day 2: 2026-08-11 (Shift OPEN, no DailyClosing -> pending HAS_OPEN_SHIFTS)
    s2 = ShiftLog(
        shift_number="1",
        register_no="POS-01",
        store_id=store.id,
        user_id=user.id,
        start_time=datetime(2026, 8, 11, 8, 0, 0),
        end_time=None,
        initial_cash_float=Decimal("50000.00"),
        total_cash_sales=Decimal("75000.00"),
        status=ShiftStatusEnum.OPEN
    )

    # Day 3: 2026-08-12 (Shift CLOSED, and ALREADY has DailyClosing -> NOT pending)
    s3 = ShiftLog(
        shift_number="1",
        register_no="POS-01",
        store_id=store.id,
        user_id=user.id,
        start_time=datetime(2026, 8, 12, 8, 0, 0),
        end_time=datetime(2026, 8, 12, 17, 0, 0),
        initial_cash_float=Decimal("50000.00"),
        total_cash_sales=Decimal("200000.00"),
        status=ShiftStatusEnum.CLOSED
    )

    db.add_all([s1, s2, s3])
    db.commit()

    # Add DailyClosing for Day 3
    dc = DailyClosing(
        closing_no=f"CLS-TEST-{store.id}-20260812",
        store_id=store.id,
        closing_date=date(2026, 8, 12),
        total_shifts=1,
        total_transactions=1,
        grand_total_sales=Decimal("200000.00"),
        total_cash=Decimal("200000.00"),
        closed_by=user.id,
        status=ClosingStatusEnum.CLOSED
    )
    db.add(dc)
    db.commit()

    store_id = store.id
    user_id = user.id

    return {
        "store_id": store_id,
        "user_id": user_id,
        "headers": headers,
        "s1_id": s1.id,
        "s2_id": s2.id,
        "s3_id": s3.id
    }


def test_pending_status_and_dates_endpoints(setup_pending_test_data):
    """Test GET /api/eod/pending-status and /api/eod/pending-dates return unclosed shift dates."""
    data = setup_pending_test_data
    headers = data["headers"]
    store_id = data["store_id"]

    res = client.get(f"/api/eod/pending-status?store_id={store_id}", headers=headers)
    assert res.status_code == 200
    body = res.json()

    assert body["has_pending_eod"] is True
    pending_dates = body["pending_dates"]
    assert len(pending_dates) == 2

    # Should be sorted chronologically: 2026-08-10 first, then 2026-08-11
    dates = [p["date"] for p in pending_dates]
    assert dates == ["2026-08-10", "2026-08-11"]
    assert "2026-08-12" not in dates  # already closed!

    # Day 1: 2026-08-10 is READY
    d1 = pending_dates[0]
    assert d1["date"] == "2026-08-10"
    assert d1["total_shifts"] == 1
    assert d1["open_shifts"] == 0
    assert d1["closed_shifts"] == 1
    assert d1["status_code"] == "READY"
    assert "Siap Tutup Hari" in d1["status_label"]

    # Day 2: 2026-08-11 has open shifts
    d2 = pending_dates[1]
    assert d2["date"] == "2026-08-11"
    assert d2["total_shifts"] == 1
    assert d2["open_shifts"] == 1
    assert d2["closed_shifts"] == 0
    assert d2["status_code"] == "HAS_OPEN_SHIFTS"
    assert "Masih Terbuka" in d2["status_label"]

    # Test /api/eod/pending-dates alias
    res_alias = client.get(f"/api/eod/pending-dates?store_id={store_id}", headers=headers)
    assert res_alias.status_code == 200
    alias_body = res_alias.json()
    assert len(alias_body) == 2
    assert alias_body[0]["date"] == "2026-08-10"


def test_closing_a_pending_date_removes_it_from_pending(setup_pending_test_data):
    """Test closing a pending date immediately removes it from the pending dates list."""
    data = setup_pending_test_data
    headers = data["headers"]
    store_id = data["store_id"]

    # Close day for 2026-08-10
    close_res = client.post("/api/eod/close-day", json={
        "store_id": store_id,
        "closing_date": "2026-08-10",
        "notes": "Testing pending removal"
    }, headers=headers)
    assert close_res.status_code == 200

    # Query pending status again
    res = client.get(f"/api/eod/pending-status?store_id={store_id}", headers=headers)
    assert res.status_code == 200
    pending_dates = res.json()["pending_dates"]

    # 2026-08-10 should now be gone! Only 2026-08-11 remains
    dates = [p["date"] for p in pending_dates]
    assert "2026-08-10" not in dates
    assert dates == ["2026-08-11"]

    # ⚡ SEC-EOD: Attempting to close 2026-08-11 (which has open shift s2) must be REJECTED!
    close_open_res = client.post("/api/eod/close-day", json={
        "store_id": store_id,
        "closing_date": "2026-08-11",
        "notes": "Should be rejected because s2 is open"
    }, headers=headers)
    assert close_open_res.status_code == 400
    err_body = close_open_res.json().get("error", {}).get("message") or close_open_res.json().get("detail", "")
    assert "DITOLAK" in err_body
    assert "TERBUKA (OPEN)" in err_body


def test_eod_view_pending_dates_ui_interaction(session_main_window):
    """Test EODView renders pending dates tree and selection fills ent_eod_date."""
    app = session_main_window
    view = EODView(app, app)

    # Set mock pending dates
    view.pending_dates = [
        {
            "date": "2026-08-01",
            "is_past": True,
            "is_today": False,
            "total_shifts": 2,
            "open_shifts": 0,
            "closed_shifts": 2,
            "total_transactions": 10,
            "total_sales": 250000.0,
            "status_code": "READY",
            "status_label": "✅ Siap Tutup Hari"
        },
        {
            "date": "2026-08-02",
            "is_past": True,
            "is_today": False,
            "total_shifts": 1,
            "open_shifts": 1,
            "closed_shifts": 0,
            "total_transactions": 5,
            "total_sales": 75000.0,
            "status_code": "HAS_OPEN_SHIFTS",
            "status_label": "⚠️ 1 Shift Masih Terbuka"
        }
    ]

    view._render_pending_dates()

    # Check that tree_pending has 2 children
    children = view.tree_pending.get_children()
    assert len(children) == 2
    assert "2026-08-01" in children
    assert "2026-08-02" in children

    # Select the first row (ready)
    view.tree_pending.selection_set("2026-08-01")
    view._on_pending_date_selected()

    # ent_eod_date should now be "2026-08-01"
    assert view.ent_eod_date.get() == "2026-08-01"
    assert "seluruh shift kasir telah selesai" in view.lbl_selected_eod_info.cget("text")

    # Select the second row (has open shift)
    view.tree_pending.selection_set("2026-08-02")
    view._on_pending_date_selected()

    # ent_eod_date should now be "2026-08-02"
    assert view.ent_eod_date.get() == "2026-08-02"
    assert "shift masih terbuka" in view.lbl_selected_eod_info.cget("text")
    # Test datepicker selection callback
    view._on_datepicker_selected("2026-08-01")
    assert "seluruh shift kasir telah selesai" in view.lbl_selected_eod_info.cget("text")
    view._on_datepicker_selected("2026-08-02")
    assert "shift masih terbuka" in view.lbl_selected_eod_info.cget("text")

    # Test proactive rejection and redirection on _do_close_the_day
    from unittest.mock import patch, MagicMock
    mock_shift_view = MagicMock()
    app.views._instances["shift"] = mock_shift_view
    app.views["shift"] = mock_shift_view
    with patch("desktop.views.eod_view.messagebox.askyesno", return_value=True) as mock_ask, \
         patch.object(
             app,
             "switch_to_tab",
             side_effect=lambda tab, on_ready=None: on_ready(app.views[tab]) if callable(on_ready) else None,
         ) as mock_switch:
        view._do_close_the_day()
        assert mock_ask.called
        assert "DITOLAK" in mock_ask.call_args[0][1]
        assert mock_switch.called
        assert mock_switch.call_args[0][0] == "shift"
        assert mock_shift_view.filter_open_shifts_by_date.called
        assert mock_shift_view.filter_open_shifts_by_date.call_args[0][0] == "2026-08-02"

    view.destroy()
