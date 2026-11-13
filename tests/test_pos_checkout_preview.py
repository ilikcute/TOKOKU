import pytest
from datetime import datetime, date, timedelta
from unittest.mock import patch, MagicMock
from fastapi.testclient import TestClient

from main import app
from app.database import get_db
from app.models import (
    Product, Category, Customer, Promotion, PromotionTypeEnum,
    ShiftLog, ShiftStatusEnum, User, Role, ProductStock, WarehouseStore,
    Transaction
)
from app.auth import get_password_hash

client = TestClient(app)


@pytest.fixture(scope="module")
def setup_preview_test_data():
    db = next(get_db())

    # 1. Store
    store = db.query(WarehouseStore).first()
    if not store:
        store = WarehouseStore(code="TKO-PREV", name="Toko Preview Test", type="STORE", address="-", phone="-")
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

    user = db.query(User).filter(User.username == "admin_preview_test").first()
    if not user:
        user = User(
            username="admin_preview_test",
            password_hash=get_password_hash("password123"),
            full_name="Admin Preview Test",
            role_id=role.id,
            is_active=True
        )
        db.add(user)
        db.commit()
        db.refresh(user)

    # 3. Category
    cat = db.query(Category).filter(Category.name == "Kategori Preview Test").first()
    if not cat:
        cat = Category(name="Kategori Preview Test", description="Untuk pengujian preview")
        db.add(cat)
        db.commit()
        db.refresh(cat)

    # 4. Products
    # Prod 1: Stock = 15, Buy = 10000, Sell = 20000
    prod_1 = db.query(Product).filter(Product.barcode == "PREV-PROD-001").first()
    if not prod_1:
        prod_1 = Product(
            code="PRD-PREV-001",
            sku="SKU-PREV-001",
            barcode="PREV-PROD-001",
            name="Sabun Cuci Piring Preview 500ml",
            buy_price=10000.0,
            sell_price=20000.0,
            category_id=cat.id,
            unit="BOTOL",
            is_active=True
        )
        db.add(prod_1)
        db.commit()
        db.refresh(prod_1)

    # Prod 2: Stock = 5, Buy = 5000, Sell = 10000
    prod_2 = db.query(Product).filter(Product.barcode == "PREV-PROD-002").first()
    if not prod_2:
        prod_2 = Product(
            code="PRD-PREV-002",
            sku="SKU-PREV-002",
            barcode="PREV-PROD-002",
            name="Biskuit Cokelat Preview 100g",
            buy_price=5000.0,
            sell_price=10000.0,
            category_id=cat.id,
            unit="BKS",
            is_active=True
        )
        db.add(prod_2)
        db.commit()
        db.refresh(prod_2)

    # 5. Stocks
    stock_1 = db.query(ProductStock).filter(
        ProductStock.product_id == prod_1.id,
        ProductStock.warehouse_store_id == store.id
    ).first()
    if not stock_1:
        stock_1 = ProductStock(product_id=prod_1.id, warehouse_store_id=store.id, stock_qty=15.0)
        db.add(stock_1)
    else:
        stock_1.stock_qty = 15.0

    stock_2 = db.query(ProductStock).filter(
        ProductStock.product_id == prod_2.id,
        ProductStock.warehouse_store_id == store.id
    ).first()
    if not stock_2:
        stock_2 = ProductStock(product_id=prod_2.id, warehouse_store_id=store.id, stock_qty=5.0)
        db.add(stock_2)
    else:
        stock_2.stock_qty = 5.0
    db.commit()

    # 6. Customer Platinum (5% discount)
    cust_plat = db.query(Customer).filter(Customer.phone == "0899999901").first()
    if not cust_plat:
        cust_plat = Customer(
            code="CUST-PLAT-PREV",
            name="Pelanggan Sultan Platinum",
            phone="0899999901",
            tier="PLATINUM",
            discount_percent=5.0,
            is_active=True
        )
        db.add(cust_plat)
        db.commit()
        db.refresh(cust_plat)

    # 7. Dedicated Shift - unik per run (bukan `.first()` dari DB bersama),
    #    agar tidak terganggu/pun ditutup oleh modul test lain saat full suite.
    shift = ShiftLog(
        user_id=user.id,
        store_id=store.id,
        register_no=f"REG-PREV-{int(datetime.now().timestamp())}",
        shift_number=1,
        initial_cash_float=50000.0,
        start_time=datetime.now(),
        status=ShiftStatusEnum.OPEN
    )
    db.add(shift)
    db.commit()
    db.refresh(shift)

    # Auth Token
    token_res = client.post("/api/auth/login", json={"username": "admin_preview_test", "password": "password123"})
    assert token_res.status_code == 200
    token = token_res.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    yield {
        "store_id": int(store.id),
        "user_id": int(user.id),
        "shift_id": int(shift.id),
        "prod_1_id": int(prod_1.id),
        "prod_1_price": float(prod_1.sell_price),
        "prod_2_id": int(prod_2.id),
        "prod_2_price": float(prod_2.sell_price),
        "cust_plat_id": int(cust_plat.id),
        "cust_plat_name": str(cust_plat.name),
        "headers": headers
    }

    # Teardown: tutup shift dedicated agar tidak mengotori modul test lain
    shift.status = ShiftStatusEnum.CLOSED
    shift.end_time = datetime.now()
    db.commit()


def test_checkout_preview_regular_items(setup_preview_test_data):
    """Test standard cart preview calculation without discounts or promotions."""
    data = setup_preview_test_data
    headers = data["headers"]
    store_id = data["store_id"]
    prod_1_id = data["prod_1_id"]
    prod_1_price = data["prod_1_price"]

    # 2 * 20,000 = 40,000 (below any global min_purchase promo threshold)
    payload = {
        "store_id": store_id,
        "customer_name": "Umum",
        "items": [
            {
                "product_id": prod_1_id,
                "qty": 2,
                "sell_price": prod_1_price,
                "discount_amount": 0.0
            }
        ]
    }

    db = next(get_db())
    tx_count_before = db.query(Transaction).count()

    res = client.post("/api/pos/checkout/preview", json=payload, headers=headers)
    assert res.status_code == 200
    preview = res.json()

    # Subtotal = 2 * 20,000 = 40,000
    assert preview["subtotal"] == 40000.0
    assert preview["total_discount"] == 0.0
    assert preview["grand_total"] == 40000.0
    assert len(preview["items"]) == 1
    assert preview["items"][0]["available_stock"] == 15.0
    assert preview["stock_warnings"] == []

    # Verify preview is strictly read-only: No transaction inserted, stock unchanged
    tx_count_after = db.query(Transaction).count()
    assert tx_count_before == tx_count_after

    stock_val = db.query(ProductStock.stock_qty).filter(
        ProductStock.product_id == prod_1_id,
        ProductStock.warehouse_store_id == store_id
    ).scalar()
    assert stock_val == 15.0


def test_checkout_preview_member_discount_and_promotions(setup_preview_test_data):
    """Test preview calculation with member tier discount and promotion stacking/best-value."""
    data = setup_preview_test_data
    headers = data["headers"]
    store_id = data["store_id"]
    prod_1_id = data["prod_1_id"]
    prod_1_price = data["prod_1_price"]
    cust_plat_id = data["cust_plat_id"]
    cust_plat_name = data["cust_plat_name"]

    db = next(get_db())

    # Invalidate cached promotions so new ones take effect
    from app.routers.pos_router import invalidate_promo_cache
    invalidate_promo_cache()

    # 1. Test Platinum Tier on retail purchase (Member retail discount is 0.0; tier benefits require wholesale min_qty)
    payload_member = {
        "store_id": store_id,
        "customer_name": cust_plat_name,
        "customer_id": cust_plat_id,
        "items": [
            {
                "product_id": prod_1_id,
                "qty": 2,
                "sell_price": prod_1_price,
                "discount_amount": 0.0
            }
        ]
    }

    res_member = client.post("/api/pos/checkout/preview", json=payload_member, headers=headers)
    assert res_member.status_code == 200
    p_mem = res_member.json()
    # 2 * 20,000 = 40,000 subtotal. Retail purchase -> no member discount. Grand total = 40,000
    assert p_mem["subtotal"] == 40000.0
    assert p_mem["total_discount"] == 0.0
    assert p_mem["grand_total"] == 40000.0

    # 2. Add an active Direct Discount Promotion (10% on prod_1)
    promo = Promotion(
        code=f"PRM-PREV-{int(datetime.now().timestamp())}",
        name="Diskon Sabun Preview 10%",
        promo_type=PromotionTypeEnum.DIRECT_DISCOUNT,
        product_id=prod_1_id,
        discount_percent=10.0,
        discount_amount=0.0,
        min_purchase_qty=1,
        min_purchase_amount=0.0,
        is_stackable=False,
        floor_price_protection=True,
        target_tier="ALL",
        start_date=date.today(),
        end_date=date.today() + timedelta(days=3),
        is_active=True
    )
    db.add(promo)
    db.commit()
    invalidate_promo_cache()

    # With 10% promo (2,000/unit) vs 5% member (1,000/unit), non-stackable takes 10% promo (Best Value = 4,000 discount)
    res_promo = client.post("/api/pos/checkout/preview", json=payload_member, headers=headers)
    assert res_promo.status_code == 200
    p_promo = res_promo.json()
    assert p_promo["subtotal"] == 40000.0
    assert p_promo["total_discount"] == 4000.0
    assert p_promo["grand_total"] == 36000.0
    assert "Diskon Sabun Preview" in p_promo["items"][0]["promo_tag"]


def test_checkout_preview_stock_warnings(setup_preview_test_data):
    """Test that requesting more than available stock yields stock warnings and available_stock."""
    data = setup_preview_test_data
    headers = data["headers"]
    store_id = data["store_id"]
    prod_2_id = data["prod_2_id"]
    prod_2_price = data["prod_2_price"]

    payload = {
        "store_id": store_id,
        "customer_name": "Umum",
        "items": [
            {
                "product_id": prod_2_id,
                "qty": 20,  # Requested 20, but only 5 in stock!
                "sell_price": prod_2_price,
                "discount_amount": 0.0
            }
        ]
    }

    res = client.post("/api/pos/checkout/preview", json=payload, headers=headers)
    assert res.status_code == 200
    preview = res.json()

    assert len(preview["stock_warnings"]) == 1
    warn = preview["stock_warnings"][0]
    assert warn["product_id"] == prod_2_id
    assert warn["requested_qty"] == 20
    assert warn["available_stock"] == 5.0
    assert warn["deficit"] == 15.0
    assert preview["items"][0]["available_stock"] == 5.0


def test_checkout_preview_parity_with_real_checkout(setup_preview_test_data):
    """Verify that calculations between /preview and /checkout match 100% identically."""
    data = setup_preview_test_data
    headers = data["headers"]
    store_id = data["store_id"]
    shift_id = data["shift_id"]
    prod_1_id = data["prod_1_id"]
    prod_1_price = data["prod_1_price"]
    cust_plat_id = data["cust_plat_id"]
    cust_plat_name = data["cust_plat_name"]

    items_payload = [
        {
            "product_id": prod_1_id,
            "rack_shelf_id": None,
            "qty": 2,
            "sell_price": prod_1_price,
            "discount_amount": 0.0
        }
    ]

    # 1. Fetch Preview
    preview_res = client.post("/api/pos/checkout/preview", json={
        "store_id": store_id,
        "customer_name": cust_plat_name,
        "customer_id": cust_plat_id,
        "items": items_payload
    }, headers=headers)
    assert preview_res.status_code == 200
    preview = preview_res.json()

    # 2. Execute Real Checkout with same items & customer
    checkout_payload = {
        "shift_id": shift_id,
        "store_id": store_id,
        "customer_id": cust_plat_id,
        "customer_name": cust_plat_name,
        "payment_method": "CASH",
        "pay_amount": 50000.0,
        "items": items_payload
    }

    checkout_res = client.post("/api/pos/checkout", json=checkout_payload, headers=headers)
    assert checkout_res.status_code == 200
    receipt = checkout_res.json()["receipt"]

    # 3. Assert Exact Parity
    assert preview["subtotal"] == receipt["subtotal"]
    assert preview["total_discount"] == receipt["discount_promo"]
    assert preview["grand_total"] == receipt["grand_total"]


def test_pos_view_pre_checkout_stock_validation():
    """Verify POSView GUI pre-checkout validation halts execution when stock is insufficient."""
    try:
        import tkinter as tk
        root = tk.Tk()
        root.withdraw()
    except Exception:
        pytest.skip("Tkinter display not available")

    from desktop.views.pos_view import POSView

    mock_app = MagicMock()
    mock_app.active_shift = {"id": 1, "status": "OPEN", "register_no": "REG-01", "shift_number": 1}
    mock_app.current_user = {"full_name": "Kasir Test", "role": "Cashier"}

    with patch("desktop.views.pos_view.api_client.get_promotions", return_value=[]), \
         patch("desktop.views.pos_view.api_client.get_customers", return_value=[]), \
         patch("desktop.views.pos_view.api_client.get_products", return_value=[]):

        pos = POSView(root, mock_app)

        # Populate cart with an item where qty (10) > available_stock (3)
        pos.cart = [
            {
                "product_id": 999,
                "barcode": "TEST-LACK-STOCK",
                "name": "Barang Stok Habis",
                "sell_price": 10000.0,
                "qty": 10,
                "available_stock": 3.0,
                "discount_amount": 0.0,
                "promo_tag": ""
            }
        ]

        with patch("desktop.views.pos_view.messagebox.showerror") as mock_err, \
             patch.object(pos, "_process_checkout") as mock_proc:

            pos._do_execute_checkout()

            # Verify that checkout was blocked and an error alert was presented
            mock_err.assert_called_once()
            assert "Stok Toko Tidak Cukup" in mock_err.call_args[0][0]
            mock_proc.assert_not_called()

        root.destroy()


def test_pos_checkout_with_reference_no_and_reprint(setup_preview_test_data):
    """Memverifikasi penyimpanan dan pembacaan kembali reference_no (RRN QRIS / EDC) saat checkout dan reprint."""
    data = setup_preview_test_data
    headers = data["headers"]

    payload = {
        "shift_id": data["shift_id"],
        "store_id": data["store_id"],
        "customer_name": "Pelanggan QRIS Test",
        "payment_method": "QRIS",
        "pay_amount": data["prod_1_price"],
        "reference_no": "RRN-ASPI-9876543210",
        "items": [
            {
                "product_id": data["prod_1_id"],
                "qty": 1,
                "sell_price": data["prod_1_price"],
                "discount_amount": 0.0
            }
        ]
    }

    # 1. Checkout via API
    res = client.post("/api/pos/checkout", json=payload, headers=headers)
    assert res.status_code == 200, res.text
    body = res.json()
    receipt = body["receipt"]
    trx_no = receipt["transaction_no"]
    assert receipt["reference_no"] == "RRN-ASPI-9876543210"
    assert receipt["payment_method"] == "QRIS"

    # 2. Ambil kembali struk via endpoint reprint / detail
    reprint_res = client.get(f"/api/pos/transactions/{trx_no}", headers=headers)
    assert reprint_res.status_code == 200, reprint_res.text
    reprint_body = reprint_res.json()
    assert reprint_body["reference_no"] == "RRN-ASPI-9876543210"

    # 3. Ambil via list transaksi
    list_res = client.get(f"/api/pos/transactions?q={trx_no}", headers=headers)
    assert list_res.status_code == 200, list_res.text
    items = list_res.json() if isinstance(list_res.json(), list) else list_res.json().get("items", [])
    matching = [it for it in items if it["transaction_no"] == trx_no]
    assert len(matching) == 1
    assert matching[0]["reference_no"] == "RRN-ASPI-9876543210"


def test_pos_checkout_dynamic_spend_per_point(setup_preview_test_data):
    """Memverifikasi bahwa rasio belanja per poin dinamis (spend_per_point) diterapkan akurat pada checkout POS."""
    data = setup_preview_test_data
    headers = data["headers"]
    db = next(get_db())

    # 1. Buat customer Gold dengan rasio belanja Rp 2.000 = 1 poin
    ts = int(datetime.now().timestamp())
    cust_gold = Customer(
        code=f"CUST-SP-{ts % 100000}",
        name=f"Member Gold Rasio 2000 {ts}",
        phone=f"0819{ts % 10000000:08d}",
        tier="GOLD",
        spend_per_point=2000.0,
        points_balance=0,
        is_active=True
    )
    db.add(cust_gold)
    db.commit()
    db.refresh(cust_gold)

    # 2. Belanja 2 pcs produk 2 @ Rp 10.000 (total Rp 20.000, tanpa promo)
    # Rasio Rp 2.000 = 10 poin dasar. Multiplier Gold 1.5x -> int(10 * 1.5) = 15 poin
    payload = {
        "shift_id": data["shift_id"],
        "store_id": data["store_id"],
        "customer_id": cust_gold.id,
        "customer_name": cust_gold.name,
        "payment_method": "CASH",
        "pay_amount": 50000.0,
        "items": [
            {
                "product_id": data["prod_2_id"],
                "qty": 2,
                "sell_price": data["prod_2_price"],
                "discount_amount": 0.0
            }
        ]
    }

    res = client.post("/api/pos/checkout", json=payload, headers=headers)
    assert res.status_code == 200, res.text
    body = res.json()
    receipt = body["receipt"]

    assert receipt["points_earned"] == 15
    assert receipt["points_balance"] == 15

