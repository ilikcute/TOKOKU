import pytest
from datetime import datetime, date, timedelta
from unittest.mock import patch, MagicMock
from fastapi.testclient import TestClient

from main import app
from app.database import get_db
from app.models import (
    Product, Category, ShiftLog, ShiftStatusEnum, User, Role,
    ProductStock, WarehouseStore, Transaction
)
from app.auth import get_password_hash

client = TestClient(app)


@pytest.fixture(scope="module")
def setup_stale_shift_data():
    db = next(get_db())

    # 1. Store
    store = db.query(WarehouseStore).first()
    if not store:
        store = WarehouseStore(code="TKO-STALE", name="Toko Stale Shift Test", type="STORE", address="-", phone="-")
        db.add(store)
        db.commit()
        db.refresh(store)

    # 2. Role & User
    role = db.query(Role).filter(Role.name == "Admin").first()
    if not role:
        role = Role(name="Admin", description="Administrator")
        db.add(role)
        db.commit()
        db.refresh(role)

    user = db.query(User).filter(User.username == "admin_stale_test").first()
    if not user:
        user = User(
            username="admin_stale_test",
            password_hash=get_password_hash("password123"),
            full_name="Admin Stale Test",
            role_id=role.id,
            is_active=True
        )
        db.add(user)
        db.commit()
        db.refresh(user)

    # 3. Category & Product
    cat = db.query(Category).first()
    prod = db.query(Product).filter(Product.barcode == "PROD-STALE-001").first()
    if not prod:
        prod = Product(
            code="PRD-STALE-001",
            sku="SKU-STALE-001",
            barcode="PROD-STALE-001",
            name="Sabun Cuci Test Stale",
            buy_price=5000.0,
            sell_price=10000.0,
            category_id=cat.id if cat else 1,
            unit="PCS",
            is_active=True
        )
        db.add(prod)
        db.commit()
        db.refresh(prod)

    # Stock
    stk = db.query(ProductStock).filter(
        ProductStock.product_id == prod.id,
        ProductStock.warehouse_store_id == store.id
    ).first()
    if not stk:
        stk = ProductStock(product_id=prod.id, warehouse_store_id=store.id, stock_qty=50.0)
        db.add(stk)
    else:
        stk.stock_qty = 50.0
    db.commit()

    token_res = client.post("/api/auth/login", json={"username": "admin_stale_test", "password": "password123"})
    assert token_res.status_code == 200
    token = token_res.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    return {
        "store_id": int(store.id),
        "user_id": int(user.id),
        "prod_id": int(prod.id),
        "prod_price": float(prod.sell_price),
        "headers": headers
    }


def test_active_shift_detects_cross_day_and_days_open(setup_stale_shift_data):
    """Test that GET /api/shifts/active detects cross-day shifts and calculates days_open."""
    data = setup_stale_shift_data
    headers = data["headers"]
    store_id = data["store_id"]
    user_id = data["user_id"]
    db = next(get_db())

    # Close any existing open shift for this user & station
    db.query(ShiftLog).filter(
        ShiftLog.user_id == user_id,
        ShiftLog.status == ShiftStatusEnum.OPEN
    ).update({"status": ShiftStatusEnum.CLOSED})
    db.commit()

    # 1. Create a stale shift opened 2 days ago
    two_days_ago = datetime.now() - timedelta(days=2)
    stale_shift = ShiftLog(
        user_id=user_id,
        store_id=store_id,
        register_no="REG-STALE-01",
        shift_number=1,
        initial_cash_float=100000.0,
        start_time=two_days_ago,
        status=ShiftStatusEnum.OPEN
    )
    db.add(stale_shift)
    db.commit()
    db.refresh(stale_shift)

    res = client.get("/api/shifts/active?register_no=REG-STALE-01", headers=headers)
    assert res.status_code == 200
    shift_info = res.json()["shift"]
    assert shift_info["is_cross_day"] is True
    assert shift_info["days_open"] >= 2
    assert shift_info["start_date"] == two_days_ago.strftime("%Y-%m-%d")

    # 2. Now close this stale shift and create a fresh shift opened today
    stale_shift.status = ShiftStatusEnum.CLOSED
    db.commit()

    fresh_shift = ShiftLog(
        user_id=user_id,
        store_id=store_id,
        register_no="REG-STALE-01",
        shift_number=2,
        initial_cash_float=100000.0,
        start_time=datetime.now(),
        status=ShiftStatusEnum.OPEN
    )
    db.add(fresh_shift)
    db.commit()
    db.refresh(fresh_shift)

    res_fresh = client.get("/api/shifts/active?register_no=REG-STALE-01", headers=headers)
    assert res_fresh.status_code == 200
    fresh_info = res_fresh.json()["shift"]
    assert fresh_info["is_cross_day"] is False
    assert fresh_info["days_open"] == 0


def test_pos_checkout_rejected_on_cross_day_shift(setup_stale_shift_data):
    """Test that pos_checkout rejects transactions on shifts opened on a previous date."""
    data = setup_stale_shift_data
    headers = data["headers"]
    store_id = data["store_id"]
    user_id = data["user_id"]
    prod_id = data["prod_id"]
    prod_price = data["prod_price"]
    db = next(get_db())

    # Create stale shift (opened yesterday)
    yesterday = datetime.now() - timedelta(days=1)
    stale_shift = ShiftLog(
        user_id=user_id,
        store_id=store_id,
        register_no="REG-STALE-02",
        shift_number=99,
        initial_cash_float=50000.0,
        start_time=yesterday,
        status=ShiftStatusEnum.OPEN
    )
    db.add(stale_shift)
    db.commit()
    db.refresh(stale_shift)

    payload = {
        "shift_id": stale_shift.id,
        "store_id": store_id,
        "customer_name": "Umum",
        "payment_method": "CASH",
        "pay_amount": 20000.0,
        "items": [
            {
                "product_id": prod_id,
                "qty": 1,
                "sell_price": prod_price,
                "discount_amount": 0.0
            }
        ]
    }

    res = client.post("/api/pos/checkout", json=payload, headers=headers)
    assert res.status_code == 400
    err_body = res.json()
    msg = err_body.get("error", {}).get("message", "") or err_body.get("detail", "")
    assert "Transaksi ditolak" in msg
    assert "shift lintas tanggal tidak dapat digunakan" in msg

    # Clean up stale shift
    stale_shift.status = ShiftStatusEnum.CLOSED
    db.commit()


def test_pos_checkout_accepted_on_today_shift(setup_stale_shift_data):
    """Test that pos_checkout processes normally when shift start_time is today."""
    data = setup_stale_shift_data
    headers = data["headers"]
    store_id = data["store_id"]
    user_id = data["user_id"]
    prod_id = data["prod_id"]
    prod_price = data["prod_price"]
    db = next(get_db())

    today_shift = ShiftLog(
        user_id=user_id,
        store_id=store_id,
        register_no="REG-STALE-03",
        shift_number=1,
        initial_cash_float=50000.0,
        start_time=datetime.now(),
        status=ShiftStatusEnum.OPEN
    )
    db.add(today_shift)
    db.commit()
    db.refresh(today_shift)

    payload = {
        "shift_id": today_shift.id,
        "store_id": store_id,
        "customer_name": "Umum",
        "payment_method": "CASH",
        "pay_amount": 20000.0,
        "items": [
            {
                "product_id": prod_id,
                "qty": 1,
                "sell_price": prod_price,
                "discount_amount": 0.0
            }
        ]
    }

    res = client.post("/api/pos/checkout", json=payload, headers=headers)
    assert res.status_code == 200
    receipt = res.json()["receipt"]
    assert receipt["grand_total"] > 0

    # Clean up
    today_shift.status = ShiftStatusEnum.CLOSED
    db.commit()


def test_eod_pending_status_endpoint(setup_stale_shift_data):
    """Test GET /api/eod/pending-status detects pending closings or stale shifts."""
    data = setup_stale_shift_data
    headers = data["headers"]
    store_id = data["store_id"]

    res = client.get(f"/api/eod/pending-status?store_id={store_id}", headers=headers)
    assert res.status_code == 200
    body = res.json()
    assert "has_pending_eod" in body
    assert "stale_shifts_count" in body
    assert "unclosed_dates" in body
    assert "message" in body


def test_gui_pos_entry_blocked_on_cross_day_shift(session_main_window):
    """Verify MainWindow.switch_to_tab blocks entry into POS if active_shift is cross-day."""
    app = session_main_window
    app.current_user = {"username": "kasir", "role": "Cashier", "permissions": ["pos", "shift", "shift_open", "shift_close"]}
    # Set cross-day shift
    app.active_shift = {
        "id": 10,
        "shift_number": 1,
        "register_no": "REG-01",
        "is_cross_day": True,
        "days_open": 3,
        "start_date": "2026-09-01"
    }

    with patch("desktop.main_window.messagebox.showerror") as mock_err:
        app.switch_to_tab("pos")

        # Verify error dialog presented
        mock_err.assert_called_once()
        assert "Akses POS Dikunci" in mock_err.call_args[0][0]
        # Verify redirected to shift
        assert app.active_view_key == "shift"


def test_gui_pos_view_pre_checkout_blocked_on_cross_day_shift(session_main_window):
    """Verify POSView._do_execute_checkout blocks payment if active_shift is cross-day."""
    import tkinter as tk
    from desktop.views.pos_view import POSView

    app = session_main_window
    top = tk.Toplevel(app)
    top.withdraw()

    mock_app = MagicMock()
    mock_app.active_shift = {
        "id": 20,
        "shift_number": 1,
        "register_no": "REG-02",
        "is_cross_day": True,
        "days_open": 2,
        "start_date": "2026-09-02"
    }

    with patch("desktop.views.pos_view.api_client.get_promotions", return_value=[]), \
         patch("desktop.views.pos_view.api_client.get_customers", return_value=[]), \
         patch("desktop.views.pos_view.api_client.get_products", return_value=[]), \
         patch("desktop.views.pos_view.messagebox.showerror") as mock_err:

        pos = POSView(top, mock_app)
        pos.cart = [{
            "product_id": 1,
            "name": "Barang Test",
            "sell_price": 10000.0,
            "qty": 1,
            "available_stock": 10.0,
            "discount_amount": 0.0
        }]

        with patch.object(pos, "_process_checkout") as mock_proc:
            pos._do_execute_checkout()

            # Verify payment was blocked and redirected to shift
            mock_err.assert_called_once()
            assert "Akses POS Dikunci" in mock_err.call_args[0][0]
            mock_proc.assert_not_called()
            mock_app.switch_to_tab.assert_called_with("shift")

    top.destroy()
