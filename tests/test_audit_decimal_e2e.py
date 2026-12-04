import pytest
import uuid
from datetime import datetime, timedelta
from decimal import Decimal
from fastapi.testclient import TestClient
from sqlalchemy import func
from sqlalchemy.orm import sessionmaker

from main import app
from app.database import engine, get_db
from app.models import (
    Product, ProductStock, WarehouseStore, User, Role, ShiftLog, ShiftStatusEnum,
    Promotion, PromotionTypeEnum, PaymentMethodEnum, StockOpnameSession, StockOpnameItem,
    OpnameTypeEnum, OpnameStatusEnum, StockMovement, MovementTypeEnum
)
from app.auth import get_password_hash
from app.routers.pos_router import invalidate_promo_cache
from app.utils.money import to_decimal

TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
client = TestClient(app)
RUN_TAG = f"DEC_{int(datetime.now().timestamp())}"


@pytest.fixture(scope="module")
def decimal_env():
    db = next(get_db())

    # 1. Store
    store = db.query(WarehouseStore).first()
    if not store:
        store = WarehouseStore(code=f"STR-{RUN_TAG}", name="Store Test Decimal", type="STORE", address="-", phone="-")
        db.add(store)
        db.commit()
        db.refresh(store)

    # 2. Roles & Users
    role_admin = db.query(Role).filter(Role.name == "Admin").first()
    if not role_admin:
        role_admin = Role(name="Admin", description="Administrator")
        db.add(role_admin)
        db.commit()
        db.refresh(role_admin)

    user = db.query(User).filter(User.username == f"admin_{RUN_TAG}").first()
    if not user:
        user = User(
            username=f"admin_{RUN_TAG}",
            password_hash=get_password_hash("password123"),
            full_name="Admin Decimal Test",
            role_id=role_admin.id,
            is_active=True
        )
        db.add(user)
        db.commit()
        db.refresh(user)

    # 3. Bulk Loose Products (KG)
    prod_bulk = Product(
        code=f"BULK-{RUN_TAG}",
        sku=f"SKU-BULK-{RUN_TAG}",
        barcode=f"BC-BULK-{RUN_TAG}",
        name="Beras Rojolele Curah",
        buy_price=12000.0,
        sell_price=15000.0,
        unit="KG",
        is_active=True
    )
    prod_reward = Product(
        code=f"REWARD-{RUN_TAG}",
        sku=f"SKU-RWD-{RUN_TAG}",
        barcode=f"BC-RWD-{RUN_TAG}",
        name="Piring Bonus Cantik",
        buy_price=2000.0,
        sell_price=3000.0,
        unit="PCS",
        is_active=True
    )
    db.add_all([prod_bulk, prod_reward])
    db.commit()
    db.refresh(prod_bulk)
    db.refresh(prod_reward)

    # 4. Stock: Initial 10.000 KG
    stock_bulk = ProductStock(product_id=prod_bulk.id, warehouse_store_id=store.id, stock_qty=Decimal("10.000"))
    stock_rwd = ProductStock(product_id=prod_reward.id, warehouse_store_id=store.id, stock_qty=Decimal("50.000"))
    mov_bulk = StockMovement(
        movement_no=f"INIT-{RUN_TAG}-1",
        product_id=prod_bulk.id,
        to_store_id=store.id,
        qty=Decimal("10.000"),
        unit_cost=12000.0,
        movement_type=MovementTypeEnum.PURCHASE_RECEIPT,
        reference_no="INIT-PO",
        notes="Saldo Awal Uji Desimal",
        created_by=user.id,
        created_at=datetime.now() - timedelta(minutes=5)
    )
    db.add_all([stock_bulk, stock_rwd, mov_bulk])
    db.commit()

    # 5. Active Cashier Shift
    shift = ShiftLog(
        user_id=user.id,
        store_id=store.id,
        register_no=f"R-{RUN_TAG[-8:]}",
        shift_number=1,
        initial_cash_float=100000.0,
        start_time=datetime.now(),
        status=ShiftStatusEnum.OPEN
    )
    db.add(shift)
    db.commit()
    db.refresh(shift)

    # 6. Auth Token
    res_login = client.post("/api/auth/login", json={"username": user.username, "password": "password123"})
    token = res_login.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    yield {
        "db": db,
        "store": store,
        "shift": shift,
        "prod_bulk": prod_bulk,
        "prod_reward": prod_reward,
        "user": user,
        "headers": headers
    }

    shift.status = ShiftStatusEnum.CLOSED
    db.commit()


def test_pos_checkout_1_5_kg_e2e(decimal_env):
    """
    Test Ujung-ke-Ujung: Penjualan produk curah 1.5 KG.
    Memverifikasi:
    1. Checkout sukses memproses kuantitas float 1.5.
    2. Stok fisik di database berkurang tepat 1.500 (dari 10.000 menjadi 8.500).
    3. Endpoint transaksi dan laporan tidak memotong kuantitas menjadi 1.
    """
    headers = decimal_env["headers"]
    store = decimal_env["store"]
    shift = decimal_env["shift"]
    prod_bulk = decimal_env["prod_bulk"]
    db = decimal_env["db"]

    # 1. Preview Checkout 1.5 KG
    preview_res = client.post(
        "/api/pos/checkout/preview",
        headers=headers,
        json={
            "store_id": store.id,
            "items": [{"product_id": prod_bulk.id, "qty": 1.5, "sell_price": 15000.0}]
        }
    )
    assert preview_res.status_code == 200, preview_res.text
    preview_data = preview_res.json()
    assert preview_data["subtotal"] == 22500.0  # 1.5 * 15000.0
    assert preview_data["stock_warnings"] == []

    # 2. Eksekusi Checkout 1.5 KG
    checkout_res = client.post(
        "/api/pos/checkout",
        headers=headers,
        json={
            "idempotency_key": str(uuid.uuid4()),
            "shift_id": shift.id,
            "store_id": store.id,
            "payment_method": "CASH",
            "pay_amount": 30000.0,
            "items": [{"product_id": prod_bulk.id, "qty": 1.5, "sell_price": 15000.0}]
        }
    )
    assert checkout_res.status_code == 200, checkout_res.text
    trx = checkout_res.json()["receipt"]
    assert trx["grand_total"] == 22500.0
    trx_no = trx["transaction_no"]

    # 3. Verifikasi Database: Stok fisik berkurang tepat 1.500 (10.000 -> 8.500)
    with TestingSessionLocal() as db_check:
        stock_rec = db_check.query(ProductStock).filter(
            ProductStock.product_id == prod_bulk.id,
            ProductStock.warehouse_store_id == store.id
        ).first()
        assert stock_rec.stock_qty == Decimal("8.500")

    # 4. Verifikasi Riwayat Transaksi POS: total_qty dan baris item qty bernilai 1.5
    trx_res = client.get(f"/api/pos/transactions?store_id={store.id}&search={trx_no}", headers=headers)
    assert trx_res.status_code == 200, trx_res.text
    trx_raw = trx_res.json()
    trx_list = trx_raw if isinstance(trx_raw, list) else trx_raw.get("items", [])
    assert len(trx_list) >= 1
    target_trx = next(t for t in trx_list if t["transaction_no"] == trx_no)
    assert target_trx["total_qty"] == 1.5
    assert target_trx["items"][0]["qty"] == 1.5

    # 5. Verifikasi Laporan Rincian Penjualan (/api/pos/transactions/details)
    sales_rep_res = client.get(f"/api/pos/transactions/details?store_id={store.id}", headers=headers)
    assert sales_rep_res.status_code == 200, sales_rep_res.text
    sales_raw = sales_rep_res.json()
    sales_details = sales_raw if isinstance(sales_raw, list) else sales_raw.get("items", [])
    target_detail = next(d for d in sales_details if d.get("product_id") == prod_bulk.id)
    assert target_detail["qty"] == 1.5

    # 6. Verifikasi Kartu Stok Persediaan (/api/inventory/stock-card)
    sc_res = client.get(f"/api/inventory/stock-card?store_id={store.id}&product_id={prod_bulk.id}", headers=headers)
    assert sc_res.status_code == 200, sc_res.text
    sc_data = sc_res.json()
    assert sc_data["total_out"] == 1.5
    assert sc_data["closing_balance"] == 8.5


def test_pos_promo_trigger_with_decimal_qty(decimal_env):
    """
    Test Promo BUY_X_GET_Y dengan syarat kuantitas desimal (misal beli min 1.5 KG dapat hadiah).
    Memverifikasi:
    1. Pembelian 1.5 KG memicu promo secara akurat tanpa terpotong int().
    2. Keranjang memvalidasi dan membebaskan harga barang hadiah 100%.
    """
    headers = decimal_env["headers"]
    store = decimal_env["store"]
    shift = decimal_env["shift"]
    prod_bulk = decimal_env["prod_bulk"]
    prod_reward = decimal_env["prod_reward"]
    db = decimal_env["db"]

    # Buat Promo BUY_X_GET_Y: Beli 1.5 KG Beras dapat 1 Piring
    promo = Promotion(
        code=f"PRM-{RUN_TAG[-12:]}",
        name=f"Promo Beras 1.5 KG Gratis Piring {RUN_TAG}",
        promo_type=PromotionTypeEnum.BUY_X_GET_Y,
        product_id=prod_bulk.id,
        reward_product_id=prod_reward.id,
        min_purchase_qty=1.5,
        reward_qty=1,
        discount_amount=0.0,
        discount_percent=0.0,
        is_active=True,
        start_date=datetime.now() - timedelta(days=1),
        end_date=datetime.now() + timedelta(days=10)
    )
    db.add(promo)
    db.commit()
    db.refresh(promo)
    invalidate_promo_cache()

    # Checkout dengan barang utama 1.5 KG dan hadiah yang diklaim
    checkout_res = client.post(
        "/api/pos/checkout",
        headers=headers,
        json={
            "idempotency_key": str(uuid.uuid4()),
            "shift_id": shift.id,
            "store_id": store.id,
            "payment_method": "CASH",
            "pay_amount": 50000.0,
            "items": [
                {"product_id": prod_bulk.id, "qty": 1.5, "sell_price": 15000.0},
                {"product_id": prod_reward.id, "qty": 1.0, "sell_price": 3000.0, "is_reward": True, "reward_promo_id": promo.id}
            ]
        }
    )
    assert checkout_res.status_code == 200, checkout_res.text
    res_data = checkout_res.json()["receipt"]
    # Hadiah piring (Rp 3.000) terdiskon 100%, total hanya harga beras Rp 22.500
    assert res_data["grand_total"] == 22500.0


def test_stock_opname_finalization_with_decimal_remainder(decimal_env):
    """
    Test Finalisasi Stock Opname pada produk desimal (misal 8.5 KG).
    Memverifikasi tidak ada fatal TypeError (float object cannot be interpreted as integer)
    pada distribusi proporsional saldo akhir.
    """
    headers = decimal_env["headers"]
    store = decimal_env["store"]

    # Buat produk khusus opname dengan stok awal 10.000 KG agar tidak terpengaruh riwayat penjualan sesi lain
    so_tag = uuid.uuid4().hex[:8]
    prod_so = Product(
        code=f"SO-{so_tag}",
        sku=f"SKU-SO-{so_tag}",
        barcode=f"BC-SO-{so_tag}",
        name=f"Tepung Curah {so_tag}",
        buy_price=10000.0,
        sell_price=12000.0,
        unit="KG",
        is_active=True
    )
    with TestingSessionLocal() as db_init:
        db_init.add(prod_so)
        db_init.flush()
        stk = ProductStock(product_id=prod_so.id, warehouse_store_id=store.id, stock_qty=Decimal("10.000"))
        db_init.add(stk)
        db_init.commit()
        prod_so_id = prod_so.id

    # Buat sesi Stock Opname
    start_res = client.post(
        "/api/inventory/opname/start",
        headers=headers,
        json={
            "store_id": store.id,
            "opname_type": "FULL_STORE",
            "notes": "Uji Opname Desimal 1.5 KG"
        }
    )
    assert start_res.status_code == 200, start_res.text
    session_id = start_res.json()["id"]

    # Input hitungan fisik bertahap: Tahap 1 Gudang -> Selesai Gudang -> Tahap 2 Display -> Selesai Display
    with TestingSessionLocal() as db_check:
        items_in_session = db_check.query(StockOpnameItem).filter(StockOpnameItem.session_id == session_id).all()
        wh_items = [
            {"product_id": it.product_id, "physical_qty_warehouse": 5.0 if it.product_id == prod_so_id else 0.0}
            for it in items_in_session
        ]
        disp_items = [
            {
                "product_id": it.product_id,
                "physical_qty_display": 3.5 if it.product_id == prod_so_id else float(it.captured_system_stock),
            }
            for it in items_in_session
        ]

    assert client.post(f"/api/inventory/opname/{session_id}/count", headers=headers, json={"items": wh_items}).status_code == 200
    assert client.post(f"/api/inventory/opname/{session_id}/complete-warehouse", headers=headers, json={"uncounted_mode": "reject"}).status_code == 200
    count_res = client.post(f"/api/inventory/opname/{session_id}/count", headers=headers, json={"items": disp_items})
    assert count_res.status_code == 200, count_res.text
    assert client.post(f"/api/inventory/opname/{session_id}/complete-display", headers=headers, json={"uncounted_mode": "reject"}).status_code == 200

    # Finalisasi Stock Opname: harus sukses tanpa TypeError pada range(remainder)
    finalize_res = client.post(
        f"/api/inventory/opname/{session_id}/finalize",
        headers=headers,
        json={"notes": "Finalisasi Desimal OK"}
    )
    assert finalize_res.status_code == 200, finalize_res.text
    fin_data = finalize_res.json()
    assert fin_data["adjusted_items_count"] >= 1

    # Verifikasi total stok produk di database tepat 8.500
    with TestingSessionLocal() as db_check:
        total_db_stock = db_check.query(func.coalesce(func.sum(ProductStock.stock_qty), 0)).filter(
            ProductStock.product_id == prod_so_id,
            ProductStock.warehouse_store_id == store.id
        ).scalar()
        assert total_db_stock == Decimal("8.500")
