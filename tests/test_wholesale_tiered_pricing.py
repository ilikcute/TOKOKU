import pytest
import uuid
from datetime import datetime, timedelta
from fastapi.testclient import TestClient

from main import app
from app.database import get_db
from app.models import (
    Product, Category, Customer, ShiftLog, ShiftStatusEnum,
    User, Role, ProductStock, WarehouseStore, Transaction, TransactionDetail,
    Promotion, PromotionTypeEnum
)
from app.auth import get_password_hash

client = TestClient(app)


@pytest.fixture(scope="module")
def setup_wholesale_test_data():
    db = next(get_db())

    # 1. Store
    store = db.query(WarehouseStore).first()
    if not store:
        store = WarehouseStore(code="TKO-WS-TEST", name="Toko Grosir Test", type="STORE", address="-", phone="-")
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

    user = db.query(User).filter(User.username == "admin_ws_test").first()
    if not user:
        user = User(
            username="admin_ws_test",
            password_hash=get_password_hash("password123"),
            full_name="Admin Wholesale Test",
            role_id=role.id,
            is_active=True
        )
        db.add(user)
        db.commit()
        db.refresh(user)

    # 3. Category
    cat = db.query(Category).filter(Category.name == "Kategori Grosir Test").first()
    if not cat:
        cat = Category(name="Kategori Grosir Test", description="Untuk pengujian harga grosir")
        db.add(cat)
        db.commit()
        db.refresh(cat)

    # 4. Customers with different tiers
    cust_gold = db.query(Customer).filter(Customer.code == "CUST-WS-GOLD").first()
    if not cust_gold:
        cust_gold = Customer(
            code="CUST-WS-GOLD",
            name="Member Gold Grosir",
            phone="081299990001",
            tier="GOLD",
            discount_percent=5.0,
            is_active=True
        )
        db.add(cust_gold)

    cust_silver = db.query(Customer).filter(Customer.code == "CUST-WS-SILVER").first()
    if not cust_silver:
        cust_silver = Customer(
            code="CUST-WS-SILVER",
            name="Member Silver Grosir",
            phone="081299990002",
            tier="SILVER",
            discount_percent=2.0,
            is_active=True
        )
        db.add(cust_silver)

    cust_plat = db.query(Customer).filter(Customer.code == "CUST-WS-PLAT").first()
    if not cust_plat:
        cust_plat = Customer(
            code="CUST-WS-PLAT",
            name="Member Plat Grosir",
            phone="081299990003",
            tier="PLATINUM",
            discount_percent=10.0,
            is_active=True
        )
        db.add(cust_plat)

    db.commit()
    db.refresh(cust_gold)
    db.refresh(cust_silver)
    db.refresh(cust_plat)

    # 5. Shift
    shift = ShiftLog(
        user_id=user.id,
        store_id=store.id,
        register_no=f"REG-WS-{int(datetime.now().timestamp())}",
        shift_number=1,
        initial_cash_float=100000.0,
        start_time=datetime.now(),
        status=ShiftStatusEnum.OPEN
    )
    db.add(shift)
    db.commit()
    db.refresh(shift)

    # 6. Global retail promo (5% min 50k)
    prm = db.query(Promotion).filter(Promotion.name == "Promo Umum 5 Persen").first()
    if not prm:
        prm = Promotion(
            code="PRM-UMUM-5",
            name="Promo Umum 5 Persen",
            promo_type=PromotionTypeEnum.MIN_PURCHASE,
            discount_percent=5.0,
            min_purchase_amount=50000.0,
            start_date=datetime.now() - timedelta(days=1),
            end_date=datetime.now() + timedelta(days=30),
            is_active=True
        )
        db.add(prm)
    else:
        prm.is_active = True
        prm.discount_percent = 5.0
        prm.min_purchase_amount = 50000.0
    db.commit()

    # Auth Token
    token_res = client.post("/api/auth/login", json={"username": "admin_ws_test", "password": "password123"})
    assert token_res.status_code == 200
    token = token_res.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    yield {
        "store_id": int(store.id),
        "user_id": int(user.id),
        "shift_id": int(shift.id),
        "cat_id": int(cat.id),
        "cust_gold_id": int(cust_gold.id),
        "cust_gold_name": cust_gold.name,
        "cust_silver_id": int(cust_silver.id),
        "cust_silver_name": cust_silver.name,
        "cust_plat_id": int(cust_plat.id),
        "cust_plat_name": cust_plat.name,
        "headers": headers
    }

    # Teardown shift
    shift.status = ShiftStatusEnum.CLOSED
    shift.end_time = datetime.now()
    db.commit()


def test_product_crud_wholesale_tiers(setup_wholesale_test_data):
    """Test creating and updating product with 3-tier wholesale pricing via API."""
    data = setup_wholesale_test_data
    headers = data["headers"]
    cat_id = data["cat_id"]

    # 1. Create product with wholesale tier fields
    ts = int(datetime.now().timestamp())
    barcode = f"89999{ts % 1000000:06d}"
    create_payload = {
        "barcode": barcode,
        "name": f"Kopi Grosir Test {ts}",
        "category_id": cat_id,
        "unit": "PCS",
        "buy_price": 7000.0,
        "sell_price": 10000.0,
        "is_taxable": True,
        "tier_silver_min_qty": 30,
        "tier_silver_price": 9000.0,
        "tier_gold_min_qty": 10,
        "tier_gold_price": 8500.0,
        "tier_platinum_min_qty": 5,
        "tier_platinum_price": 8000.0,
        "min_warehouse_stock": 5,
        "max_warehouse_stock": 100
    }

    res = client.post("/api/products", json=create_payload, headers=headers)
    assert res.status_code == 200, res.text
    prod_data = res.json()
    prod_id = prod_data["id"]

    assert prod_data["tier_silver_min_qty"] == 30
    assert prod_data["tier_silver_price"] == 9000.0
    assert prod_data["tier_gold_min_qty"] == 10
    assert prod_data["tier_gold_price"] == 8500.0
    assert prod_data["tier_platinum_min_qty"] == 5
    assert prod_data["tier_platinum_price"] == 8000.0

    # 2. Update wholesale tier fields
    update_payload = {
        "tier_gold_min_qty": 12,
        "tier_gold_price": 8400.0
    }
    update_res = client.put(f"/api/products/{prod_id}", json=update_payload, headers=headers)
    assert update_res.status_code == 200
    updated_data = update_res.json()
    assert updated_data["tier_gold_min_qty"] == 12
    assert updated_data["tier_gold_price"] == 8400.0
    # Keep others intact
    assert updated_data["tier_silver_min_qty"] == 30
    assert updated_data["tier_silver_price"] == 9000.0

    # Restore gold tier for subsequent checkout tests
    client.put(f"/api/products/{prod_id}", json={"tier_gold_min_qty": 10, "tier_gold_price": 8500.0}, headers=headers)

    # 2b. Test GET /api/products (catalog list endpoint) returns tier info
    list_res = client.get(f"/api/products?q={barcode}", headers=headers)
    assert list_res.status_code == 200
    list_items = list_res.json()
    matched_item = next((p for p in list_items if p["id"] == prod_id), None)
    assert matched_item is not None
    assert matched_item["tier_silver_min_qty"] == 30
    assert matched_item["tier_silver_price"] == 9000.0
    assert matched_item["tier_gold_min_qty"] == 10
    assert matched_item["tier_gold_price"] == 8500.0
    assert matched_item["tier_platinum_min_qty"] == 5
    assert matched_item["tier_platinum_price"] == 8000.0

    # 3. Test POS Scan returns tier info
    store_id = data["store_id"]
    scan_res = client.get(f"/api/pos/scan?code={barcode}&store_id={store_id}", headers=headers)
    assert scan_res.status_code == 200
    scan_data = scan_res.json()
    assert scan_data["tier_gold_min_qty"] == 10
    assert scan_data["tier_gold_price"] == 8500.0


def test_pos_pricing_resolution_wholesale_vs_regular(setup_wholesale_test_data):
    """Test POS checkout preview calculation across member tiers and non-members."""
    data = setup_wholesale_test_data
    headers = data["headers"]
    cat_id = data["cat_id"]
    store_id = data["store_id"]

    # Create a test product with stocks
    ts = int(datetime.now().timestamp()) + 1
    barcode = f"89998{ts % 1000000:06d}"
    create_payload = {
        "barcode": barcode,
        "name": f"Biskuit Grosir Test {ts}",
        "category_id": cat_id,
        "unit": "PCS",
        "buy_price": 5000.0,
        "sell_price": 10000.0,
        "is_taxable": True,
        "tier_silver_min_qty": 30,
        "tier_silver_price": 9000.0,
        "tier_gold_min_qty": 10,
        "tier_gold_price": 8500.0,
        "tier_platinum_min_qty": 5,
        "tier_platinum_price": 8000.0,
        "min_warehouse_stock": 5,
        "max_warehouse_stock": 500
    }
    res = client.post("/api/products", json=create_payload, headers=headers)
    prod_id = res.json()["id"]

    # Inject stock for checkout
    db = next(get_db())
    stk = ProductStock(
        product_id=prod_id,
        warehouse_store_id=store_id,
        stock_qty=200.0
    )
    db.add(stk)
    db.commit()

    # Case A: Non-member (Umum) buying 30 pcs
    # Even though qty >= 30, non-member does not qualify for wholesale tier
    res_umum = client.post("/api/pos/checkout/preview", json={
        "store_id": store_id,
        "customer_name": "Umum",
        "items": [{"product_id": prod_id, "qty": 30, "sell_price": 10000.0, "discount_amount": 0.0}]
    }, headers=headers)
    assert res_umum.status_code == 200
    p_umum = res_umum.json()
    assert p_umum["items"][0]["sell_price"] == 10000.0
    assert p_umum["items"][0]["promo_tag"] == ""
    assert p_umum["subtotal"] == 300000.0
    assert p_umum["total_discount"] == 15000.0  # 5% general retail promo min 50k
    assert p_umum["grand_total"] == 285000.0

    # Case B: Member Gold buying 5 pcs (< min 10)
    # Does NOT reach min 10 -> gets regular price 10,000 with 5% Gold member discount
    res_gold_below = client.post("/api/pos/checkout/preview", json={
        "store_id": store_id,
        "customer_id": data["cust_gold_id"],
        "customer_name": data["cust_gold_name"],
        "items": [{"product_id": prod_id, "qty": 5, "sell_price": 10000.0, "discount_amount": 0.0}]
    }, headers=headers)
    assert res_gold_below.status_code == 200
    p_gold_below = res_gold_below.json()
    assert p_gold_below["items"][0]["sell_price"] == 10000.0
    assert p_gold_below["subtotal"] == 50000.0
    assert p_gold_below["total_discount"] == 2500.0  # 5% of 50,000
    assert p_gold_below["grand_total"] == 47500.0

    # Case C: Member Gold buying 10 pcs (>= min 10)
    # Reaches min 10 -> gets net wholesale price 8,500 without double member discount
    res_gold_qual = client.post("/api/pos/checkout/preview", json={
        "store_id": store_id,
        "customer_id": data["cust_gold_id"],
        "customer_name": data["cust_gold_name"],
        "items": [{"product_id": prod_id, "qty": 10, "sell_price": 10000.0, "discount_amount": 0.0}]
    }, headers=headers)
    assert res_gold_qual.status_code == 200
    p_gold_qual = res_gold_qual.json()
    assert p_gold_qual["items"][0]["sell_price"] == 8500.0
    assert p_gold_qual["items"][0]["promo_tag"] == "🏷️ Grosir (Gold)"
    assert p_gold_qual["subtotal"] == 85000.0
    assert p_gold_qual["total_discount"] == 0.0
    assert p_gold_qual["grand_total"] == 85000.0

    # Case D: Member Silver buying 30 pcs (>= min 30)
    # Gets wholesale Silver 9,000
    res_silv_qual = client.post("/api/pos/checkout/preview", json={
        "store_id": store_id,
        "customer_id": data["cust_silver_id"],
        "customer_name": data["cust_silver_name"],
        "items": [{"product_id": prod_id, "qty": 30, "sell_price": 10000.0, "discount_amount": 0.0}]
    }, headers=headers)
    assert res_silv_qual.status_code == 200
    p_silv_qual = res_silv_qual.json()
    assert p_silv_qual["items"][0]["sell_price"] == 9000.0
    assert p_silv_qual["items"][0]["promo_tag"] == "🏷️ Grosir (Silver)"
    assert p_silv_qual["subtotal"] == 270000.0
    assert p_silv_qual["total_discount"] == 0.0
    assert p_silv_qual["grand_total"] == 270000.0

    # Case E: Real Checkout for Member Gold 10 pcs
    checkout_payload = {
        "store_id": store_id,
        "shift_id": data["shift_id"],
        "customer_id": data["cust_gold_id"],
        "customer_name": data["cust_gold_name"],
        "payment_method": "CASH",
        "pay_amount": 100000.0,
        "idempotency_key": str(uuid.uuid4()),
        "items": [{"product_id": prod_id, "qty": 10, "sell_price": 10000.0, "discount_amount": 0.0}]
    }
    checkout_res = client.post("/api/pos/checkout", json=checkout_payload, headers=headers)
    assert checkout_res.status_code == 200, checkout_res.text
    resp = checkout_res.json()
    trx = resp["receipt"]
    assert trx["subtotal"] == 85000.0
    assert trx["grand_total"] == 85000.0
    assert trx["change_amount"] == 15000.0

    # Verify detail in database
    db.expire_all()
    trx_obj = db.query(Transaction).filter(Transaction.transaction_no == trx["transaction_no"]).first()
    assert trx_obj is not None
    detail = db.query(TransactionDetail).filter(TransactionDetail.transaction_id == trx_obj.id).first()
    assert detail is not None
    assert float(detail.sell_price) == 8500.0
    assert float(detail.discount_amount) == 0.0
    assert float(detail.subtotal) == 85000.0


def test_best_value_wholesale_vs_promo(setup_wholesale_test_data):
    """Memverifikasi bahwa sistem otomatis memilih diskon promo jika promo lebih menguntungkan daripada harga grosir (Best Value)."""
    data = setup_wholesale_test_data
    db = next(get_db())
    headers = data["headers"]
    store_id = data["store_id"]

    # 1. Buat produk dengan harga jual 10.000, buy_price 6.000, tier Gold min 5 @ 9.000 (hemat 1.000/pcs)
    ts = int(datetime.now().timestamp()) + 99
    barcode = f"89999{ts % 1000000:06d}"
    create_payload = {
        "barcode": barcode,
        "name": f"Produk Best Value Test {ts}",
        "category_id": data["cat_id"],
        "unit": "PCS",
        "buy_price": 6000.0,
        "sell_price": 10000.0,
        "is_taxable": True,
        "tier_gold_min_qty": 5,
        "tier_gold_price": 9000.0,
        "min_warehouse_stock": 5,
        "max_warehouse_stock": 500
    }
    res_p = client.post("/api/products", json=create_payload, headers=headers)
    assert res_p.status_code == 200, res_p.text
    prod_id = res_p.json()["id"]

    # Tambahkan stok
    stk = ProductStock(
        warehouse_store_id=store_id,
        product_id=prod_id,
        stock_qty=100
    )
    db.add(stk)

    # 2. Buat Promo Cuci Gudang diskon Rp 3.000/pcs (Hemat Rp 3.000/pcs > Grosir Rp 1.000/pcs)
    promo = Promotion(
        code=f"PRM-BV-{uuid.uuid4().hex[:6]}",
        name="Promo Super Hemat",
        promo_type=PromotionTypeEnum.DIRECT_DISCOUNT,
        product_id=prod_id,
        discount_amount=3000.0,
        min_purchase_qty=1,
        target_tier="ALL",
        start_date=datetime.now().date() - timedelta(days=1),
        end_date=datetime.now().date() + timedelta(days=2),
        is_active=True
    )
    db.add(promo)
    db.commit()

    from app.routers.pos_router import invalidate_promo_cache
    invalidate_promo_cache()

    # 3. Preview untuk Member Gold beli 5 pcs
    payload = {
        "store_id": store_id,
        "customer_id": data["cust_gold_id"],
        "customer_name": data["cust_gold_name"],
        "items": [{"product_id": prod_id, "qty": 5, "sell_price": 10000.0, "discount_amount": 0.0}]
    }
    res = client.post("/api/pos/checkout/preview", json=payload, headers=headers)
    assert res.status_code == 200, res.text
    r_item = res.json()["items"][0]

    # Karena diskon promo (5 x 3.000 = 15.000) > hemat grosir (5 x 1.000 = 5.000),
    # sistem wajib memilih diskon promo (Best Value)!
    assert r_item["is_wholesale"] is False
    assert r_item["discount_amount"] == 15000.0
    assert r_item["sell_price"] == 10000.0
    assert r_item["subtotal"] == 35000.0

