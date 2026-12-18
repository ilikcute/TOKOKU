import pytest
from fastapi.testclient import TestClient
from datetime import datetime, date, timedelta
from main import app
from app.database import get_db, Base, engine
from app.models import (
    Product, Category, Customer, Promotion, PromotionTypeEnum, PriceTagQueue,
    PriceTagStatusEnum, ShiftLog, ShiftStatusEnum, User, Role, ProductStock, WarehouseStore
)
from app.auth import get_password_hash
from app.routers.pos_router import invalidate_promo_cache

client = TestClient(app)

@pytest.fixture(scope="module")
def setup_promo_data():
    db = next(get_db())

    # 0. Store
    store = db.query(WarehouseStore).first()
    if not store:
        store = WarehouseStore(code="TKO-01", name="EMS SOFT", type="STORE", address="-", phone="-")
        db.add(store)
        db.commit()
        db.refresh(store)
    store_id = store.id
    
    # 1. Admin Role & User
    role = db.query(Role).filter(Role.name == "Admin").first()
    if not role:
        role = Role(name="Admin", description="Administrator")
        db.add(role)
        db.commit()
        db.refresh(role)

    user = db.query(User).filter(User.username == "admin_promo_test").first()
    if not user:
        user = User(
            username="admin_promo_test",
            password_hash=get_password_hash("password123"),
            full_name="Admin Promo Test",
            role_id=role.id,
            is_active=True
        )
        db.add(user)
        db.commit()
        db.refresh(user)

    # 2. Test Category
    cat = db.query(Category).filter(Category.name == "Kategori Promo Test").first()
    if not cat:
        cat = Category(name="Kategori Promo Test", description="Untuk pengujian promo")
        db.add(cat)
        db.commit()
        db.refresh(cat)

    # 3. Test Products
    # Product A: Normal margin (HPP 10.000, Jual 15.000)
    prod_a = db.query(Product).filter(Product.barcode == "PROMO-TEST-001").first()
    if not prod_a:
        prod_a = Product(
            code="PRD-PRM-001",
            sku="SKU-PRM-001",
            barcode="PROMO-TEST-001",
            name="Minyak Goreng Promo Test 1L",
            buy_price=10000.0,
            sell_price=15000.0,
            category_id=cat.id,
            unit="POUCH",
            is_active=True
        )
        db.add(prod_a)
        db.commit()
        db.refresh(prod_a)

    # Product B: Reward product (HPP 2.000, Jual 3.000)
    prod_b = db.query(Product).filter(Product.barcode == "PROMO-TEST-002").first()
    if not prod_b:
        prod_b = Product(
            code="PRD-PRM-002",
            sku="SKU-PRM-002",
            barcode="PROMO-TEST-002",
            name="Wafer Hadiah Promo Test",
            buy_price=2000.0,
            sell_price=3000.0,
            category_id=cat.id,
            unit="BKS",
            is_active=True
        )
        db.add(prod_b)
        db.commit()
        db.refresh(prod_b)

    # ProductStock for Store
    stock_a = db.query(ProductStock).filter(ProductStock.product_id == prod_a.id, ProductStock.warehouse_store_id == store_id).first()
    if not stock_a:
        stock_a = ProductStock(
            product_id=prod_a.id,
            warehouse_store_id=store_id,
            stock_qty=100
        )
        db.add(stock_a)
        db.commit()
    else:
        stock_a.stock_qty = 100
        db.commit()

    # 4. Test Customer (Platinum Member - 5%)
    cust_plat = db.query(Customer).filter(Customer.phone == "08999999999").first()
    if not cust_plat:
        cust_plat = Customer(
            code="MBR-PLAT-001",
            name="Budi Platinum",
            phone="08999999999",
            tier="PLATINUM",
            discount_percent=5.0,
            is_active=True
        )
        db.add(cust_plat)
        db.commit()
        db.refresh(cust_plat)

    # 5. Dedicated Shift - unik per run (bukan `.first()` dari DB bersama),
    #    agar tidak terganggu/pun ditutup oleh modul test lain saat full suite.
    shift = ShiftLog(
        user_id=user.id,
        store_id=store.id,
        register_no=f"REG-PRM-{int(datetime.now().timestamp())}",
        shift_number=1,
        initial_cash_float=100000.0,
        start_time=datetime.now(),
        status=ShiftStatusEnum.OPEN
    )
    db.add(shift)
    db.commit()
    db.refresh(shift)

    yield {
        "store": store,
        "user": user,
        "category": cat,
        "prod_a": prod_a,
        "prod_b": prod_b,
        "cust_plat": cust_plat,
        "shift": shift
    }

    if shift:
        shift.status = ShiftStatusEnum.CLOSED
        shift.end_time = datetime.now()
        db.commit()


def get_auth_headers(client):
    for pwd in ["password123", "123", "GIBRAN", "admin", "admin123", "secret"]:
        res = client.post("/api/auth/token", data={"username": "admin_promo_test", "password": pwd})
        if res.status_code == 200:
            return {"Authorization": f"Bearer {res.json()['access_token']}"}
        res2 = client.post("/api/auth/token", data={"username": "admin", "password": pwd})
        if res2.status_code == 200:
            return {"Authorization": f"Bearer {res2.json()['access_token']}"}
    return {}

def test_promo_simulation_safe_margin(setup_promo_data):
    """Test simulasi diskon dengan margin aman (≥ 5%)"""
    headers = get_auth_headers(client)
    data = setup_promo_data
    prod_a = data["prod_a"]

    # Diskon 10% dari 15.000 = 1.500 -> Harga Akhir 13.500 -> Margin = 3.500 (25.9%)
    payload = {
        "product_id": prod_a.id,
        "promo_type": "DIRECT_DISCOUNT",
        "discount_percent": 10.0,
        "discount_amount": 0.0,
        "min_purchase_qty": 1,
        "is_stackable": False,
        "customer_tier": "REGULAR"
    }

    res = client.post("/api/products/promotions/simulate", json=payload, headers=headers)
    assert res.status_code == 200
    res_data = res.json()
    assert res_data["success"] is True
    assert len(res_data["items"]) == 1

    item = res_data["items"][0]
    assert item["buy_price"] == 10000.0
    assert item["normal_sell_price"] == 15000.0
    assert item["discount_promo_rp"] == 1500.0
    assert item["final_sell_price"] == 13500.0
    assert item["new_margin_rp"] == 3500.0
    assert item["margin_status"] == "SAFE"


def test_promo_simulation_loss_warning(setup_promo_data):
    """Test simulasi diskon berlebih yang menyebabkan harga jual di bawah HPP modal (LOSS)"""
    headers = get_auth_headers(client)
    data = setup_promo_data
    prod_a = data["prod_a"]

    # Diskon Rp 6.000 dari 15.000 -> Harga Akhir 9.000 -> Di bawah HPP (10.000) -> Margin = -1.000
    payload = {
        "product_id": prod_a.id,
        "promo_type": "DIRECT_DISCOUNT",
        "discount_percent": 0.0,
        "discount_amount": 6000.0,
        "min_purchase_qty": 1,
        "is_stackable": False,
        "customer_tier": "REGULAR"
    }

    res = client.post("/api/products/promotions/simulate", json=payload, headers=headers)
    assert res.status_code == 200
    res_data = res.json()
    assert res_data["success"] is True
    item = res_data["items"][0]
    assert item["final_sell_price"] == 9000.0
    assert item["new_margin_rp"] == -1000.0
    assert item["margin_status"] == "LOSS"
    assert "di bawah modal HPP" in item["warning_message"]


def test_promo_simulation_bogo_reward_package(setup_promo_data):
    """Simulasi BOGO harus konsisten: normal - diskon hadiah = harga akhir, margin paket benar, tanpa 500."""
    headers = get_auth_headers(client)
    data = setup_promo_data
    prod_a = data["prod_a"]  # HPP 10.000, Jual 15.000
    prod_b = data["prod_b"]  # HPP 2.000, Jual 3.000

    payload = {
        "product_id": prod_a.id,
        "promo_type": "BUY_X_GET_Y",
        "reward_product_id": prod_b.id,
        "min_purchase_qty": 1,
        "reward_qty": 1,
        "customer_tier": "REGULAR"
    }

    res = client.post("/api/products/promotions/simulate", json=payload, headers=headers)
    assert res.status_code == 200
    item = res.json()["items"][0]

    # 1 pemicu (15.000) + 1 hadiah gratis (3.000) -> nilai hadiah 3.000/unit, harga akhir efektif 12.000
    assert item["discount_promo_rp"] == 3000.0
    assert item["final_sell_price"] == 12000.0
    assert item["normal_sell_price"] - item["total_discount_rp"] == item["final_sell_price"]
    # Margin paket: 15.000 - (10.000 + 2.000) = 3.000 (20%)
    assert item["new_margin_rp"] == 3000.0
    assert item["new_margin_pct"] == 20.0
    assert item["margin_status"] == "SAFE"
    assert "gratis 1 unit" in item["reward_info"]


def test_promo_simulation_incomplete_inputs_do_not_fabricate_loss(setup_promo_data):
    """Simulasi tanpa product_id atau BOGO tanpa reward_product_id tidak boleh mengembalikan item/loss palsu."""
    headers = get_auth_headers(client)
    prod_a = setup_promo_data["prod_a"]

    res_no_prod = client.post("/api/products/promotions/simulate", json={
        "promo_type": "DIRECT_DISCOUNT",
        "discount_percent": 10.0,
    }, headers=headers)
    assert res_no_prod.status_code == 200
    d1 = res_no_prod.json()
    assert d1["success"] is False
    assert d1["items"] == []

    res_bogo_no_reward = client.post("/api/products/promotions/simulate", json={
        "product_id": prod_a.id,
        "promo_type": "BUY_X_GET_Y",
        "min_purchase_qty": 1,
        "reward_qty": 1,
    }, headers=headers)
    assert res_bogo_no_reward.status_code == 200
    d2 = res_bogo_no_reward.json()
    assert d2["success"] is False
    assert d2["items"] == []


def test_create_promo_and_auto_price_tag(setup_promo_data):
    """Test pembuatan promo dan verifikasi otomatis masuk ke Antrean Cetak Price Tag"""
    data = setup_promo_data
    prod_a = data["prod_a"]

    token_res = client.post("/api/auth/login", json={"username": "admin_promo_test", "password": "password123"})
    assert token_res.status_code == 200
    token = token_res.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    promo_code = f"TEST-PRM-{int(datetime.now().timestamp())}"
    promo_payload = {
        "code": promo_code,
        "name": "Promo Minyak Goreng Murah",
        "promo_type": "DIRECT_DISCOUNT",
        "product_id": prod_a.id,
        "discount_percent": 10.0,
        "discount_amount": 0.0,
        "min_purchase_qty": 1,
        "min_purchase_amount": 0.0,
        "is_stackable": False,
        "floor_price_protection": True,
        "target_tier": "ALL",
        "auto_price_tag": True,
        "start_date": str(date.today()),
        "end_date": str(date.today() + timedelta(days=7))
    }

    create_res = client.post("/api/products/promotions", json=promo_payload, headers=headers)
    assert create_res.status_code == 200
    p_data = create_res.json()
    promo_id = p_data["id"]

    # Verifikasi promo muncul di list
    list_res = client.get("/api/products/promotions/list", headers=headers)
    assert list_res.status_code == 200
    all_promos = list_res.json()
    found = next((p for p in all_promos if p["id"] == promo_id), None)
    assert found is not None
    assert found["name"] == "Promo Minyak Goreng Murah"
    assert found["is_stackable"] is False
    assert found["floor_price_protection"] is True

    # Verifikasi ada entri di PriceTagQueue untuk prod_a
    db = next(get_db())
    pt = db.query(PriceTagQueue).filter(PriceTagQueue.product_id == prod_a.id).order_by(PriceTagQueue.id.desc()).first()
    assert pt is not None
    assert pt.old_price == 15000.0
    assert pt.new_price == 13500.0 # 15.000 - 10%


def test_pos_checkout_with_promo_and_stacking_policy(setup_promo_data):
    """Test kalkulasi POS transaksi kasir dengan promo aktif & kebijakan Best Value vs Stacking"""
    data = setup_promo_data
    prod_a = data["prod_a"]
    cust_plat = data["cust_plat"]

    store_id = data["store"].id
    shift = data["shift"]

    db = next(get_db())

    # Self-contained: seed promo toko 10% untuk test ini.
    # Jangan bergantung pada keberadaan promo dari test lain (hidden inter-test dependency).
    promo = db.query(Promotion).filter(Promotion.code == "STACK-10-PCT").first()
    if promo:
        promo.start_date = date.today()
        promo.end_date = date.today() + timedelta(days=7)
        promo.is_active = True
    else:
        promo = Promotion(
            code="STACK-10-PCT",
            name="Promo Toko 10% (Stacking Test)",
            promo_type=PromotionTypeEnum.DIRECT_DISCOUNT,
            product_id=prod_a.id,
            discount_percent=10.0,
            discount_amount=0.0,
            min_purchase_qty=1,
            min_purchase_amount=0.0,
            is_stackable=False,
            floor_price_protection=True,
            target_tier="ALL",
            start_date=date.today(),
            end_date=date.today() + timedelta(days=7)
        )
        db.add(promo)
    db.commit()
    invalidate_promo_cache()

    # Login Kasir / Admin
    token_res = client.post("/api/auth/login", json={"username": "admin_promo_test", "password": "password123"})
    assert token_res.status_code == 200
    token = token_res.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    # Transaksi 2 item Prod A (Harga normal 2 x 15.000 = 30.000)
    # Promo Toko 10% = 3.000 (Best Value vs Member 5% = 1.500)
    # Konsumen Budi Platinum -> Diskon promo 10% (3.000) diterapkan, Total Tagihan = 27.000
    trx_payload = {
        "shift_id": shift.id,
        "store_id": store_id,
        "customer_name": "Budi Platinum",
        "payment_method": "CASH",
        "pay_amount": 30000.0,
        "items": [{
            "product_id": prod_a.id,
            "rack_shelf_id": None,
            "qty": 2,
            "sell_price": 15000.0,
            "discount_amount": 3000.0
        }]
    }

    checkout_res = client.post("/api/pos/checkout", json=trx_payload, headers=headers)
    assert checkout_res.status_code == 200
    c_data = checkout_res.json()
    assert c_data["receipt"]["discount_promo"] == 3000.0 # 10% promo toko
    assert c_data["receipt"]["grand_total"] == 27000.0
    assert c_data["receipt"]["change_amount"] == 3000.0


def test_create_promo_validation_errors(setup_promo_data):
    """Test validasi tanggal terbalik dan larangan pengisian diskon persen + nominal sekaligus."""
    data = setup_promo_data
    token_res = client.post("/api/auth/login", json={"username": "admin_promo_test", "password": "password123"})
    headers = {"Authorization": f"Bearer {token_res.json()['access_token']}"}

    # 1. Inverted dates (end_date < start_date)
    res_inv = client.post("/api/products/promotions", json={
        "name": "Promo Tanggal Terbalik",
        "promo_type": "DIRECT_DISCOUNT",
        "product_id": data["prod_a"].id,
        "discount_percent": 10.0,
        "start_date": "2026-12-31",
        "end_date": "2026-12-01"
    }, headers=headers)
    assert res_inv.status_code == 400
    assert "tidak boleh lebih awal" in res_inv.text

    # 2. Both discount_percent and discount_amount filled
    res_dual = client.post("/api/products/promotions", json={
        "name": "Promo Diskon Ganda",
        "promo_type": "DIRECT_DISCOUNT",
        "product_id": data["prod_a"].id,
        "discount_percent": 10.0,
        "discount_amount": 5000.0
    }, headers=headers)
    assert res_dual.status_code == 400
    assert "Pilih salah satu tipe diskon" in res_dual.text

    # 3. Invalid promo_type (rejection instead of silent fallback to DIRECT_DISCOUNT)
    res_invalid_type = client.post("/api/products/promotions", json={
        "name": "Promo Tipe Invalid",
        "promo_type": "BOGO_INVALID",
        "product_id": data["prod_a"].id,
        "discount_percent": 10.0
    }, headers=headers)
    assert res_invalid_type.status_code == 400
    assert "tidak valid" in res_invalid_type.text


def test_create_promo_and_price_tag_queue_atomic_transaction(setup_promo_data):
    """
    Memverifikasi bahwa pembuatan promosi dan antrean price tag dieksekusi secara atomik.
    Jika auto_price_tag=True, entri Promotion dan PriceTagQueue tercipta bersamaan dalam satu transaksi.
    """
    data = setup_promo_data
    prod_a = data["prod_a"]
    token_res = client.post("/api/auth/login", json={"username": "admin_promo_test", "password": "password123"})
    headers = {"Authorization": f"Bearer {token_res.json()['access_token']}"}

    promo_payload = {
        "name": "Promo Atomik Price Tag Test",
        "promo_type": "DIRECT_DISCOUNT",
        "product_id": prod_a.id,
        "discount_percent": 15.0,
        "auto_price_tag": True,
        "start_date": str(date.today()),
        "end_date": str(date.today() + timedelta(days=3))
    }

    res = client.post("/api/products/promotions", json=promo_payload, headers=headers)
    assert res.status_code == 200, res.text
    promo_id = res.json()["id"]

    db = next(get_db())
    try:
        promo = db.query(Promotion).filter(Promotion.id == promo_id).first()
        assert promo is not None
        pt = db.query(PriceTagQueue).filter(PriceTagQueue.product_id == prod_a.id).order_by(PriceTagQueue.id.desc()).first()
        assert pt is not None
        assert pt.old_price == float(prod_a.sell_price)
        expected_new_p = float(prod_a.sell_price) * 0.85
        assert abs(float(pt.new_price) - expected_new_p) < 0.01
    finally:
        db.close()


def test_create_promo_strict_sku_and_bogo_rules(setup_promo_data):
    """Memverifikasi pengetatan scope: wajib SKU spesifik, BOGO wajib ada item hadiah, tolak MIN_PURCHASE."""
    data = setup_promo_data
    token_res = client.post("/api/auth/login", json={"username": "admin_promo_test", "password": "password123"})
    headers = {"Authorization": f"Bearer {token_res.json()['access_token']}"}

    # 1. Tolak pembuatan promo tanpa product_id (tidak boleh promo kategori / seluruh toko)
    res_no_prod = client.post("/api/products/promotions", json={
        "name": "Promo Tanpa Produk",
        "promo_type": "DIRECT_DISCOUNT",
        "product_id": None,
        "discount_percent": 10.0
    }, headers=headers)
    assert res_no_prod.status_code == 400
    assert "product_id wajib diisi" in res_no_prod.text

    # 2. Tolak pembuatan promo BUY_X_GET_Y tanpa reward_product_id
    res_no_reward = client.post("/api/products/promotions", json={
        "name": "Promo BOGO Tanpa Hadiah",
        "promo_type": "BUY_X_GET_Y",
        "product_id": data["prod_a"].id,
        "reward_product_id": None,
        "min_purchase_qty": 1,
        "reward_qty": 1
    }, headers=headers)
    assert res_no_reward.status_code == 400
    assert "reward_product_id wajib diisi" in res_no_reward.text

    # 3. Tolak pembuatan promo MIN_PURCHASE
    res_min_purch = client.post("/api/products/promotions", json={
        "name": "Promo Belanja Minimal 100rb",
        "promo_type": "MIN_PURCHASE",
        "product_id": data["prod_a"].id,
        "discount_percent": 5.0,
        "min_purchase_amount": 100000.0
    }, headers=headers)
    assert res_min_purch.status_code == 400
    assert "tidak lagi didukung" in res_min_purch.text


def test_create_promo_floor_price_negative_margin_guard(setup_promo_data):
    """Memverifikasi proteksi margin minus saat pembuatan promo."""
    data = setup_promo_data
    prod_a = data["prod_a"] # HPP: 10.000, Jual: 15.000
    prod_b = data["prod_b"] # HPP: 2.000, Jual: 3.000

    token_res = client.post("/api/auth/login", json={"username": "admin_promo_test", "password": "password123"})
    headers = {"Authorization": f"Bearer {token_res.json()['access_token']}"}

    # 1. DIRECT_DISCOUNT: Diskon Rp 6.000 -> Harga jual Rp 9.000 < HPP Rp 10.000 -> Tolak jika floor_price_protection=True
    res_neg_margin = client.post("/api/products/promotions", json={
        "name": "Promo Rugi Minyak",
        "promo_type": "DIRECT_DISCOUNT",
        "product_id": prod_a.id,
        "discount_amount": 6000.0,
        "floor_price_protection": True
    }, headers=headers)
    assert res_neg_margin.status_code == 400
    assert "Margin tidak boleh minus" in res_neg_margin.text

    # 2. BUY_X_GET_Y: Beli 1 A (Jual 15rb, HPP 10rb) Gratis 4 B (HPP 4 x 2rb = 8rb).
    # Total modal = 10rb + 8rb = 18rb > Pendapatan 15rb -> Tolak jika floor_price_protection=True
    res_neg_bogo = client.post("/api/products/promotions", json={
        "name": "Promo BOGO Rugi",
        "promo_type": "BUY_X_GET_Y",
        "product_id": prod_a.id,
        "reward_product_id": prod_b.id,
        "min_purchase_qty": 1,
        "reward_qty": 4,
        "floor_price_protection": True
    }, headers=headers)
    assert res_neg_bogo.status_code == 400
    assert "margin minus" in res_neg_bogo.text


def test_bogo_no_phantom_cash_discount_and_free_reward(setup_promo_data):
    """
    Memverifikasi perbaikan bug phantom cash discount:
    - Jika hadiah belum di-scan di keranjang: barang pemicu TIDAK mendapat potongan tunai (harga tetap normal).
    - Jika hadiah di-scan: hadiah mendapatkan diskon 100% (gratis).
    """
    data = setup_promo_data
    prod_a = data["prod_a"] # 15.000
    prod_b = data["prod_b"] # 3.000
    store_id = data["store"].id
    shift = data["shift"]

    db = next(get_db())
    # Nonaktifkan promo lain pada prod_a agar pengujian BOGO murni dan terisolasi
    db.query(Promotion).filter(Promotion.product_id == prod_a.id).update({"is_active": False})
    db.query(Promotion).filter(Promotion.code == "BOGO-CLEAN-TEST").delete()
    db.commit()
    promo = Promotion(
        code="BOGO-CLEAN-TEST",
        name="Beli 1 Minyak Gratis 1 Wafer",
        promo_type=PromotionTypeEnum.BUY_X_GET_Y,
        product_id=prod_a.id,
        reward_product_id=prod_b.id,
        min_purchase_qty=1,
        reward_qty=1,
        discount_percent=0.0,
        discount_amount=0.0,
        is_active=True,
        start_date=date.today(),
        end_date=date.today() + timedelta(days=7)
    )
    db.add(promo)
    db.commit()
    invalidate_promo_cache()

    token_res = client.post("/api/auth/login", json={"username": "admin_promo_test", "password": "password123"})
    headers = {"Authorization": f"Bearer {token_res.json()['access_token']}"}

    # Skenario 1: Kasir memindai 1 Produk A, hadiah B BELUM di-scan
    # Produk A harus tetap bayar normal Rp 15.000 (TIDAK ADA potongan tunai siluman)
    preview_res1 = client.post("/api/pos/checkout/preview", json={
        "store_id": store_id,
        "items": [{
            "product_id": prod_a.id,
            "qty": 1,
            "sell_price": 15000.0
        }]
    }, headers=headers)
    assert preview_res1.status_code == 200
    p1 = preview_res1.json()
    assert p1["total_discount"] == 0.0, "Tidak boleh ada potongan uang tunai jika hadiah belum di-scan"
    assert p1["grand_total"] == 15000.0

    # Skenario 2: Kasir memindai 1 Produk A DAN 1 Produk B sebagai hadiah (is_reward=True)
    # Total tagihan tetap Rp 15.000, Produk B diskon 100% (Rp 3.000)
    preview_res2 = client.post("/api/pos/checkout/preview", json={
        "store_id": store_id,
        "items": [
            {
                "product_id": prod_a.id,
                "qty": 1,
                "sell_price": 15000.0
            },
            {
                "product_id": prod_b.id,
                "qty": 1,
                "sell_price": 3000.0,
                "is_reward": True,
                "reward_promo_id": promo.id
            }
        ]
    }, headers=headers)
    assert preview_res2.status_code == 200
    p2 = preview_res2.json()
    assert p2["total_discount"] == 3000.0, "Diskon 100% hanya pada barang hadiah"
    assert p2["grand_total"] == 15000.0


def test_build_promo_index_preserves_order_and_splits_cart_promos():
    """Index promo harus menjaga urutan snapshot (tie-break konsisten) dan memisahkan promo nota."""
    from app.routers.pos_router import _build_promo_index

    snap = [
        {"id": 10, "product_id": 5, "category_id": None, "name": "First"},
        {"id": 11, "product_id": 5, "category_id": None, "name": "Second"},
        {"id": 12, "product_id": None, "category_id": 3, "name": "CatOnly"},
        {"id": 13, "product_id": None, "category_id": None, "name": "CartPromo"},
    ]
    by_id, by_product, cart_promos = _build_promo_index(snap)
    assert set(by_id.keys()) == {10, 11, 12, 13}
    assert [p["id"] for p in by_product[5]] == [10, 11]
    assert [p["id"] for p in cart_promos] == [13]


