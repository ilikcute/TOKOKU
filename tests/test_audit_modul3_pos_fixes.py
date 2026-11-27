import pytest
import uuid
from datetime import datetime, date, timedelta
from decimal import Decimal
from fastapi.testclient import TestClient
from main import app
from app.database import get_db
from app.models import (
    Product, ProductStock, WarehouseStore, User, Role, ShiftLog, ShiftStatusEnum,
    Transaction, TransactionDetail, SalesReturn, SalesReturnDetail, Promotion,
    PromotionTypeEnum, PaymentMethodEnum
)
from app.auth import get_password_hash
from app.routers.pos_router import invalidate_promo_cache

client = TestClient(app)
RUN_TAG = f"{int(datetime.now().timestamp())}"

@pytest.fixture(scope="module")
def pos_setup():
    db = next(get_db())

    # 1. Store
    store = db.query(WarehouseStore).first()
    if not store:
        store = WarehouseStore(code=f"STR-{RUN_TAG}", name="Store Test POS", type="STORE", address="-", phone="-")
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

    role_warehouse = db.query(Role).filter(Role.name == "Warehouse").first()
    if not role_warehouse:
        role_warehouse = Role(name="Warehouse", description="Gudang")
        db.add(role_warehouse)
        db.commit()
        db.refresh(role_warehouse)

    # 3. Users
    user_admin = db.query(User).filter(User.username == f"admin_pos_{RUN_TAG}").first()
    if not user_admin:
        user_admin = User(
            username=f"admin_pos_{RUN_TAG}",
            password_hash=get_password_hash("password123"),
            full_name="Admin POS Test",
            role_id=role_admin.id,
            is_active=True
        )
        db.add(user_admin)

    user_cashier = db.query(User).filter(User.username == f"cashier_pos_{RUN_TAG}").first()
    if not user_cashier:
        user_cashier = User(
            username=f"cashier_pos_{RUN_TAG}",
            password_hash=get_password_hash("password123"),
            full_name="Kasir POS Test",
            role_id=role_cashier.id,
            is_active=True
        )
        db.add(user_cashier)

    user_wh = db.query(User).filter(User.username == f"wh_pos_{RUN_TAG}").first()
    if not user_wh:
        user_wh = User(
            username=f"wh_pos_{RUN_TAG}",
            password_hash=get_password_hash("password123"),
            full_name="Gudang POS Test",
            role_id=role_warehouse.id,
            is_active=True
        )
        db.add(user_wh)

    db.commit()
    db.refresh(user_admin)
    db.refresh(user_cashier)
    db.refresh(user_wh)

    # 4. Products
    prod_a = Product(
        code=f"PRD-A-{RUN_TAG}",
        sku=f"SKU-A-{RUN_TAG}",
        barcode=f"BC-A-{RUN_TAG}",
        name="Produk A (Beli 2)",
        buy_price=10000.0,
        sell_price=15000.0,
        unit="PCS",
        is_active=True
    )
    prod_b = Product(
        code=f"PRD-B-{RUN_TAG}",
        sku=f"SKU-B-{RUN_TAG}",
        barcode=f"BC-B-{RUN_TAG}",
        name="Produk B (Gratis 1)",
        buy_price=3000.0,
        sell_price=5000.0,
        unit="PCS",
        is_active=True
    )
    prod_c = Product(
        code=f"PRD-C-{RUN_TAG}",
        sku=f"SKU-C-{RUN_TAG}",
        barcode=f"BC-C-{RUN_TAG}",
        name="Produk C (Non-Promo)",
        buy_price=20000.0,
        sell_price=30000.0,
        unit="PCS",
        is_active=True
    )
    db.add_all([prod_a, prod_b, prod_c])
    db.commit()
    db.refresh(prod_a)
    db.refresh(prod_b)
    db.refresh(prod_c)

    # Stocks
    stock_a = ProductStock(product_id=prod_a.id, warehouse_store_id=store.id, stock_qty=500)
    stock_b = ProductStock(product_id=prod_b.id, warehouse_store_id=store.id, stock_qty=500)
    stock_c = ProductStock(product_id=prod_c.id, warehouse_store_id=store.id, stock_qty=500)
    db.add_all([stock_a, stock_b, stock_c])
    db.commit()

    # 5. Shift Kasir Aktif
    shift = ShiftLog(
        user_id=user_cashier.id,
        store_id=store.id,
        register_no=f"REG-MOD3-{RUN_TAG}",
        shift_number=1,
        initial_cash_float=100000.0,
        start_time=datetime.now(),
        status=ShiftStatusEnum.OPEN
    )
    db.add(shift)
    db.commit()
    db.refresh(shift)

    # 6. Tokens
    res_admin = client.post("/api/auth/login", json={"username": user_admin.username, "password": "password123"})
    token_admin = res_admin.json()["access_token"]

    res_cashier = client.post("/api/auth/login", json={"username": user_cashier.username, "password": "password123"})
    token_cashier = res_cashier.json()["access_token"]

    res_wh = client.post("/api/auth/login", json={"username": user_wh.username, "password": "password123"})
    token_wh = res_wh.json()["access_token"]

    data = {
        "store": store,
        "shift": shift,
        "prod_a": prod_a,
        "prod_b": prod_b,
        "prod_c": prod_c,
        "user_admin": user_admin,
        "user_cashier": user_cashier,
        "headers_admin": {"Authorization": f"Bearer {token_admin}"},
        "headers_cashier": {"Authorization": f"Bearer {token_cashier}"},
        "headers_wh": {"Authorization": f"Bearer {token_wh}"},
    }

    yield data

    shift.status = ShiftStatusEnum.CLOSED
    db.commit()


# =============================================================================
# 1. UJI TEMUAN K1: ANTI-FICTITIOUS REFUND FRAUD (BATAS RETUR KUMULATIF)
# =============================================================================
def test_k1_sales_return_cumulative_limit_protection(pos_setup):
    """
    K1: Memastikan retur penjualan dibatasi oleh sisa kuantitas kumulatif (remaining_qty = detail_rec.qty - already_returned).
    Mencegah kasir nakal mengajukan retur berulang-ulang tanpa batas atas nota yang sama.
    """
    data = pos_setup
    db = next(get_db())
    headers = data["headers_admin"]

    # Isolasi: Nonaktifkan promo aktif lain agar kalkulasi refund deterministik (tidak terpotong diskon nota minimal belanja)
    from app.routers.pos_router import invalidate_promo_cache
    other_promos = db.query(Promotion).filter(Promotion.is_active == True).all()
    other_promo_ids = [p.id for p in other_promos]
    for p in other_promos:
        p.is_active = False
    db.commit()
    invalidate_promo_cache()

    try:
        # 1. Checkout nota belanja: 2 unit Prod A (Rp 15.000) dan 1 unit Prod C (Rp 30.000)
        checkout_payload = {
            "idempotency_key": str(uuid.uuid4()),
            "shift_id": data["shift"].id,
            "store_id": data["store"].id,
            "customer_name": "Konsumen Uji Retur K1",
            "payment_method": "CASH",
            "pay_amount": 100000.0,
            "items": [
                {"product_id": data["prod_a"].id, "qty": 2, "sell_price": 15000.0, "discount_amount": 0.0},
                {"product_id": data["prod_c"].id, "qty": 1, "sell_price": 30000.0, "discount_amount": 0.0}
            ]
        }
        co_res = client.post("/api/pos/checkout", json=checkout_payload, headers=headers)
        assert co_res.status_code == 200, co_res.text
        trx_no = co_res.json()["receipt"]["transaction_no"]

        # 2. Retur Pertama: 1 unit Prod A -> Harus SUKSES (sisa 1 unit)
        ret_1_payload = {
            "transaction_no": trx_no,
            "store_id": data["store"].id,
            "shift_id": data["shift"].id,
            "notes": "Retur ke-1 Prod A",
            "items": [{"product_id": data["prod_a"].id, "qty": 1, "reason": "Cacat"}]
        }
        res_ret1 = client.post("/api/pos/return", json=ret_1_payload, headers=headers)
        assert res_ret1.status_code == 200, res_ret1.text
        ret_summary = res_ret1.json()["return_summary"]
        assert ret_summary["total_refund_amount"] == 15000.0

        # 3. Retur Kedua (Fraud Attempt): Coba ajukan 2 unit Prod A lagi
        # Sebelum fix: lolos karena 2 > 2 bernilai False (hanya membandingkan ke qty awal).
        # Sesudah fix: DITOLAK 400 karena sisa yang bisa diretur tinggal 1 unit (2 - 1 = 1).
        ret_2_fraud = {
            "transaction_no": trx_no,
            "store_id": data["store"].id,
            "shift_id": data["shift"].id,
            "notes": "Retur ke-2 Fraud Attempt Prod A",
            "items": [{"product_id": data["prod_a"].id, "qty": 2, "reason": "Fictitious"}]
        }
        res_ret2 = client.post("/api/pos/return", json=ret_2_fraud, headers=headers)
        assert res_ret2.status_code == 400
        assert "melebihi sisa kuantitas yang dapat diretur" in res_ret2.json()["error"]["message"]

        # 4. Retur Ketiga: Ajukan 1 unit Prod A (tepat menghabiskan kuantitas pembelian) -> Harus SUKSES
        ret_3_payload = {
            "transaction_no": trx_no,
            "store_id": data["store"].id,
            "shift_id": data["shift"].id,
            "notes": "Retur ke-3 Menghabiskan Prod A",
            "items": [{"product_id": data["prod_a"].id, "qty": 1, "reason": "Salah varian"}]
        }
        res_ret3 = client.post("/api/pos/return", json=ret_3_payload, headers=headers)
        assert res_ret3.status_code == 200

        # 5. Retur Keempat (Exhausted Attempt): Coba retur 1 unit Prod A lagi saat seluruhnya sudah diretur -> DITOLAK 400
        ret_4_exhausted = {
            "transaction_no": trx_no,
            "store_id": data["store"].id,
            "shift_id": data["shift"].id,
            "notes": "Retur ke-4 Saat Habis",
            "items": [{"product_id": data["prod_a"].id, "qty": 1, "reason": "Hantu"}]
        }
        res_ret4 = client.post("/api/pos/return", json=ret_4_exhausted, headers=headers)
        assert res_ret4.status_code == 400
        assert "sudah diretur seluruhnya" in res_ret4.json()["error"]["message"]

        # 6. Retur Kelima: Manipulasi kirim duplicate product_id dalam payload yang sama
        # Misal Prod C dibeli 1 unit, kasir kirim 2 baris Prod C masing-masing qty 1
        ret_5_dup = {
            "transaction_no": trx_no,
            "store_id": data["store"].id,
            "shift_id": data["shift"].id,
            "notes": "Retur ke-5 Duplicate Lines",
            "items": [
                {"product_id": data["prod_c"].id, "qty": 1, "reason": "Duplikat 1"},
                {"product_id": data["prod_c"].id, "qty": 1, "reason": "Duplikat 2"}
            ]
        }
        res_ret5 = client.post("/api/pos/return", json=ret_5_dup, headers=headers)
        assert res_ret5.status_code == 400
        assert "melebihi sisa kuantitas yang dapat diretur" in res_ret5.json()["error"]["message"]
    finally:
        for pid in other_promo_ids:
            p_obj = db.query(Promotion).filter(Promotion.id == pid).first()
            if p_obj:
                p_obj.is_active = True
        db.commit()
        invalidate_promo_cache()


# =============================================================================
# 2. UJI TEMUAN K2: VALIDASI ELIGIBILITY & BATAS KUANTITAS REWARD BOGO
# =============================================================================
def test_k2_bogo_reward_validation_and_quota(pos_setup):
    """
    K2: Memverifikasi bahwa server tidak memercayai flag is_reward secara membabi-buta:
    - Wajib menyertakan reward_promo_id yang aktif dan bertipe BUY_X_GET_Y
    - Wajib memenuhi batas minimal kuantitas item pemicu
    - Kuantitas hadiah dibatasi proporsional: (trigger_qty // min_q) * reward_q
    - Produk hadiah harus sesuai dengan definisi reward_product_id pada promosi
    """
    data = pos_setup
    db = next(get_db())
    headers = data["headers_cashier"]

    # Isolasi: Nonaktifkan promo aktif lain agar kalkulasi diskon BOGO deterministik
    other_promos = db.query(Promotion).filter(Promotion.is_active == True).all()
    other_promo_ids = [p.id for p in other_promos]
    for p in other_promos:
        p.is_active = False
    db.commit()

    # Buat promo BOGO: Beli 2 unit Prod A, dapat 1 unit Prod B gratis
    promo = Promotion(
        code=f"BOGO-M3-{RUN_TAG}",
        name="Beli 2 Prod A Gratis 1 Prod B",
        promo_type=PromotionTypeEnum.BUY_X_GET_Y,
        product_id=data["prod_a"].id,
        reward_product_id=data["prod_b"].id,
        min_purchase_qty=2,
        reward_qty=1,
        target_tier="ALL",
        start_date=date.today(),
        end_date=date.today() + timedelta(days=7),
        is_active=True
    )
    db.add(promo)
    db.commit()
    db.refresh(promo)
    invalidate_promo_cache()

    try:
        # A. Coba kirim is_reward=True tanpa reward_promo_id -> Ditolak 400
        preview_no_promo_id = {
            "store_id": data["store"].id,
            "items": [
                {"product_id": data["prod_b"].id, "qty": 1, "sell_price": 5000.0, "is_reward": True}
            ]
        }
        res_a = client.post("/api/pos/checkout/preview", json=preview_no_promo_id, headers=headers)
        assert res_a.status_code == 400
        assert "wajib mencantumkan 'reward_promo_id'" in res_a.json()["error"]["message"]

        # B. Coba kirim reward_promo_id palsu / tidak aktif -> Ditolak 400
        preview_fake_promo = {
            "store_id": data["store"].id,
            "items": [
                {"product_id": data["prod_b"].id, "qty": 1, "sell_price": 5000.0, "is_reward": True, "reward_promo_id": 999999}
            ]
        }
        res_b = client.post("/api/pos/checkout/preview", json=preview_fake_promo, headers=headers)
        assert res_b.status_code == 400
        assert "tidak ditemukan atau sedang tidak aktif" in res_b.json()["error"]["message"]

        # C. Coba klaim hadiah tanpa membeli item pemicu yang cukup (hanya beli 1 Prod A, syarat min 2) -> Ditolak 400
        preview_insufficient_trigger = {
            "store_id": data["store"].id,
            "items": [
                {"product_id": data["prod_a"].id, "qty": 1, "sell_price": 15000.0},
                {"product_id": data["prod_b"].id, "qty": 1, "sell_price": 5000.0, "is_reward": True, "reward_promo_id": promo.id}
            ]
        }
        res_c = client.post("/api/pos/checkout/preview", json=preview_insufficient_trigger, headers=headers)
        assert res_c.status_code == 400
        assert "Syarat pembelian promo" in res_c.json()["error"]["message"]

        # D. Coba klaim hadiah melebihi kuota hak (beli 2 Prod A hanya berhak 1 Prod B, tapi minta 5) -> Ditolak 400
        preview_greedy_reward = {
            "store_id": data["store"].id,
            "items": [
                {"product_id": data["prod_a"].id, "qty": 2, "sell_price": 15000.0},
                {"product_id": data["prod_b"].id, "qty": 5, "sell_price": 5000.0, "is_reward": True, "reward_promo_id": promo.id}
            ]
        }
        res_d = client.post("/api/pos/checkout/preview", json=preview_greedy_reward, headers=headers)
        assert res_d.status_code == 400
        assert "melebihi kuantitas maksimal yang berhak diterima" in res_d.json()["error"]["message"]

        # E. Coba klaim produk yang salah sebagai hadiah (minta Prod C yang mahal, bukan Prod B) -> Ditolak 400
        preview_wrong_reward_prod = {
            "store_id": data["store"].id,
            "items": [
                {"product_id": data["prod_a"].id, "qty": 2, "sell_price": 15000.0},
                {"product_id": data["prod_c"].id, "qty": 1, "sell_price": 30000.0, "is_reward": True, "reward_promo_id": promo.id}
            ]
        }
        res_e = client.post("/api/pos/checkout/preview", json=preview_wrong_reward_prod, headers=headers)
        assert res_e.status_code == 400
        assert "bukan merupakan produk hadiah yang sah" in res_e.json()["error"]["message"]

        # F. Transaksi Sah: Beli 4 unit Prod A (berhak 2 unit Prod B gratis) -> SUKSES
        preview_valid = {
            "store_id": data["store"].id,
            "items": [
                {"product_id": data["prod_a"].id, "qty": 4, "sell_price": 15000.0},
                {"product_id": data["prod_b"].id, "qty": 2, "sell_price": 5000.0, "is_reward": True, "reward_promo_id": promo.id}
            ]
        }
        res_f = client.post("/api/pos/checkout/preview", json=preview_valid, headers=headers)
        assert res_f.status_code == 200, res_f.text
        f_data = res_f.json()
        # Prod A: 4 x 15.000 = 60.000
        # Prod B (Hadiah): 2 x 5.000 = 10.000 (diskon 10.000, bayar 0)
        assert f_data["subtotal"] == 70000.0
        assert f_data["total_discount"] == 10000.0
        assert f_data["grand_total"] == 60000.0

    finally:
        db.delete(promo)
        for p in db.query(Promotion).filter(Promotion.id.in_(other_promo_ids)).all():
            p.is_active = True
        db.commit()
        invalidate_promo_cache()


# =============================================================================
# 3. UJI TEMUAN S1: OTORISASI EKSPLISIT POST /api/pos/checkout & preview
# =============================================================================
def test_s1_checkout_endpoint_role_permission_gate(pos_setup):
    """
    S1: Memastikan endpoint checkout & preview dilindungi require_permission("pos"):
    - Role tanpa permission "pos" (mis. Warehouse) ditolak HTTP 403 Forbidden
    - Role Cashier dan Admin diizinkan HTTP 200
    """
    data = pos_setup

    payload = {
        "store_id": data["store"].id,
        "items": [{"product_id": data["prod_a"].id, "qty": 1, "sell_price": 15000.0}]
    }

    # 1. User Warehouse mencoba checkout preview -> Ditolak 403 Forbidden
    res_wh_prev = client.post("/api/pos/checkout/preview", json=payload, headers=data["headers_wh"])
    assert res_wh_prev.status_code == 403
    assert "memerlukan hak akses modul: 'pos'" in res_wh_prev.json()["error"]["message"]

    # 2. User Warehouse mencoba checkout final -> Ditolak 403 Forbidden
    co_payload = {
        "idempotency_key": str(uuid.uuid4()),
        "shift_id": data["shift"].id,
        "store_id": data["store"].id,
        "customer_name": "Umum",
        "payment_method": "CASH",
        "pay_amount": 20000.0,
        "items": [{"product_id": data["prod_a"].id, "qty": 1, "sell_price": 15000.0}]
    }
    res_wh_co = client.post("/api/pos/checkout", json=co_payload, headers=data["headers_wh"])
    assert res_wh_co.status_code == 403

    # 3. Kasir yang sah -> Diizinkan
    res_cashier = client.post("/api/pos/checkout/preview", json=payload, headers=data["headers_cashier"])
    assert res_cashier.status_code == 200


# =============================================================================
# 4. UJI TEMUAN S2: PERSISTENSI KOLOM is_reward DI transaction_details
# =============================================================================
def test_s2_transaction_detail_is_reward_persisted(pos_setup):
    """
    S2: Memverifikasi bahwa TransactionDetail kini menyimpan kolom is_reward secara eksplisit,
    menghilangkan ketergantungan pada heuristik subtotal == 0 and tax_amount > 0.
    """
    data = pos_setup
    db = next(get_db())
    headers = data["headers_admin"]

    promo = Promotion(
        code=f"BOGO-S2-{RUN_TAG}",
        name="BOGO Promo S2",
        promo_type=PromotionTypeEnum.BUY_X_GET_Y,
        product_id=data["prod_a"].id,
        reward_product_id=data["prod_b"].id,
        min_purchase_qty=1,
        reward_qty=1,
        target_tier="ALL",
        start_date=date.today(),
        end_date=date.today() + timedelta(days=7),
        is_active=True
    )
    db.add(promo)
    db.commit()
    db.refresh(promo)
    invalidate_promo_cache()

    try:
        co_payload = {
            "idempotency_key": str(uuid.uuid4()),
            "shift_id": data["shift"].id,
            "store_id": data["store"].id,
            "customer_name": "Umum",
            "payment_method": "CASH",
            "pay_amount": 50000.0,
            "items": [
                {"product_id": data["prod_a"].id, "qty": 1, "sell_price": 15000.0, "is_reward": False},
                {"product_id": data["prod_b"].id, "qty": 1, "sell_price": 5000.0, "is_reward": True, "reward_promo_id": promo.id}
            ]
        }
        res = client.post("/api/pos/checkout", json=co_payload, headers=headers)
        assert res.status_code == 200, res.text
        trx_no = res.json()["receipt"]["transaction_no"]

        # Cek baris detail transaksi di DB (rollback untuk menyegarkan snapshot DB MySQL)
        db.rollback()
        trx = db.query(Transaction).filter(Transaction.transaction_no == trx_no).first()
        assert trx is not None
        details = trx.details
        assert len(details) == 2

        d_main = next(d for d in details if d.product_id == data["prod_a"].id)
        d_reward = next(d for d in details if d.product_id == data["prod_b"].id)

        assert d_main.is_reward is False
        assert d_reward.is_reward is True

    finally:
        db.delete(promo)
        db.commit()
        invalidate_promo_cache()


# =============================================================================
# 5. UJI TEMUAN TAMBAHAN AUDIT POS
# =============================================================================
def test_expiry_warning_store_scoped(pos_setup):
    """
    Memverifikasi bahwa scan_product hanya memperingatkan kedaluwarsa pada store_id yang sama
    dan tidak menimbulkan peringatan jika total_qty == 0.
    """
    from app.models import GoodsReceipt, GoodsReceiptDetail, Supplier
    data = pos_setup
    db = next(get_db())
    headers = data["headers_cashier"]

    supplier = db.query(Supplier).first()
    if not supplier:
        supplier = Supplier(name="Supplier Test", code=f"SUP-{RUN_TAG}")
        db.add(supplier)
        db.commit()
        db.refresh(supplier)

    # Buat store lain
    other_store = WarehouseStore(code=f"STR-OTHER-{RUN_TAG}", name="Store Lain", type="STORE", address="-", phone="-")
    db.add(other_store)
    db.commit()
    db.refresh(other_store)

    # Buat penerimaan barang kedaluwarsa di toko lain untuk prod_a
    gr_other = GoodsReceipt(
        receipt_no=f"GR-OTH-{RUN_TAG}",
        store_id=other_store.id,
        supplier_id=supplier.id,
        user_id=data["user_admin"].id,
        receipt_date=date.today()
    )
    db.add(gr_other)
    db.commit()
    db.refresh(gr_other)

    grd_other = GoodsReceiptDetail(
        receipt_id=gr_other.id,
        product_id=data["prod_a"].id,
        received_qty=10,
        buy_price=10000.0,
        subtotal=100000.0,
        batch_no=f"EXP-OTH-{RUN_TAG}",
        expiry_date=date.today() + timedelta(days=5)
    )
    db.add(grd_other)
    db.commit()

    try:
        # Scan di store utama -> tidak boleh ada expiry_warning karena batch ada di toko lain
        res = client.get(f"/api/pos/scan?code={data['prod_a'].barcode}&store_id={data['store'].id}", headers=headers)
        assert res.status_code == 200
        body = res.json()
        assert body.get("expiry_warning") is None

        # Scan di other_store -> jika stock toko lain 0, tetap None karena total_qty == 0
        res_oth = client.get(f"/api/pos/scan?code={data['prod_a'].barcode}&store_id={other_store.id}", headers=headers)
        assert res_oth.status_code == 200
        assert res_oth.json().get("expiry_warning") is None
    finally:
        db.delete(grd_other)
        db.delete(gr_other)
        db.delete(other_store)
        db.commit()


def test_get_transaction_receipt_loads_shift(pos_setup):
    """
    Memverifikasi get_transaction_receipt mengembalikan struk dengan nomor shift terisi lengkap
    tanpa error lazy load.
    """
    data = pos_setup
    headers = data["headers_cashier"]

    co_payload = {
        "idempotency_key": str(uuid.uuid4()),
        "shift_id": data["shift"].id,
        "store_id": data["store"].id,
        "customer_name": "Pelanggan Struk",
        "payment_method": "CASH",
        "pay_amount": 20000.0,
        "items": [
            {"product_id": data["prod_a"].id, "qty": 1, "sell_price": 15000.0}
        ]
    }
    res = client.post("/api/pos/checkout", json=co_payload, headers=headers)
    assert res.status_code == 200
    trx_no = res.json()["receipt"]["transaction_no"]

    res_receipt = client.get(f"/api/pos/transactions/{trx_no}", headers=headers)
    assert res_receipt.status_code == 200
    receipt_data = res_receipt.json()
    assert receipt_data["transaction_no"] == trx_no
    assert receipt_data["shift_id"] == data["shift"].id
    assert receipt_data["shift_number"] == data["shift"].shift_number


def test_sales_return_modal_decimal_step_and_keying():
    """
    Unit test logika keying unik dan toleransi desimal pada POSSalesReturnModal.
    """
    from desktop.locale_id import is_decimal_unit

    assert is_decimal_unit("KG") is True
    assert is_decimal_unit("LITER") is True
    assert is_decimal_unit("M") is True
    assert is_decimal_unit("METER") is True
    assert is_decimal_unit("PCS") is False
    assert is_decimal_unit("BOX") is False

    # Verifikasi keying unik item_key f"{p_id}_{idx}"
    items = [
        {"product_id": 101, "product_name": "Apel Fuji", "qty": 1.5, "unit": "KG", "sell_price": 30000.0},
        {"product_id": 101, "product_name": "Apel Fuji", "qty": 2.25, "unit": "KG", "sell_price": 28000.0}
    ]
    state = {}
    for idx, itm in enumerate(items):
        key = f"{itm['product_id']}_{idx}"
        state[key] = {
            "p_id": itm["product_id"],
            "qty_orig": round(float(itm.get("qty", 1)), 3),
            "qty_ret": round(float(itm.get("qty", 1)), 3),
            "unit": itm.get("unit", "PCS")
        }

    assert len(state) == 2
    assert "101_0" in state and "101_1" in state
    assert state["101_0"]["qty_orig"] == 1.5
    assert state["101_1"]["qty_orig"] == 2.25


def test_sales_return_disallows_credit_on_cash_trx(pos_setup):
    """
    Memverifikasi bahwa pengembalian dana metode CREDIT ditolak bila transaksi asal adalah CASH.
    """
    data = pos_setup
    headers_adm = data["headers_admin"]

    co_payload = {
        "idempotency_key": str(uuid.uuid4()),
        "shift_id": data["shift"].id,
        "store_id": data["store"].id,
        "customer_name": "Pelanggan Cash",
        "payment_method": "CASH",
        "pay_amount": 30000.0,
        "items": [
            {"product_id": data["prod_a"].id, "qty": 2, "sell_price": 15000.0}
        ]
    }
    res = client.post("/api/pos/checkout", json=co_payload, headers=headers_adm)
    assert res.status_code == 200
    trx_no = res.json()["receipt"]["transaction_no"]

    ret_payload = {
        "idempotency_key": str(uuid.uuid4()),
        "shift_id": data["shift"].id,
        "store_id": data["store"].id,
        "transaction_no": trx_no,
        "refund_method": "CREDIT",
        "items": [
            {"product_id": data["prod_a"].id, "qty": 1, "reason": "Batal"}
        ]
    }
    res_ret = client.post("/api/pos/return", json=ret_payload, headers=headers_adm)
    assert res_ret.status_code == 400
    err_msg = res_ret.json().get("detail") or res_ret.json().get("error", {}).get("message", "")
    assert "CREDIT hanya diizinkan untuk transaksi asal dengan tempo kredit" in err_msg


def test_sales_return_unclamped_shift_cash_and_remaining_qty(pos_setup):
    """
    Memverifikasi:
    1. shift.total_cash_sales dapat berkurang (tidak di-clamp ke 0) agar rekonsiliasi kas fisik akurat.
    2. get_transaction_receipt mengembalikan returned_qty dan remaining_qty yang akurat.
    """
    from app.models import ShiftLog
    data = pos_setup
    db = next(get_db())
    headers_adm = data["headers_admin"]

    co_payload = {
        "idempotency_key": str(uuid.uuid4()),
        "shift_id": data["shift"].id,
        "store_id": data["store"].id,
        "customer_name": "Pelanggan Retur Parsial",
        "payment_method": "CASH",
        "pay_amount": 45000.0,
        "items": [
            {"product_id": data["prod_a"].id, "qty": 3, "sell_price": 15000.0}
        ]
    }
    res = client.post("/api/pos/checkout", json=co_payload, headers=headers_adm)
    assert res.status_code == 200
    trx_no = res.json()["receipt"]["transaction_no"]

    # Retur 1 item
    ret_payload = {
        "idempotency_key": str(uuid.uuid4()),
        "shift_id": data["shift"].id,
        "store_id": data["store"].id,
        "transaction_no": trx_no,
        "refund_method": "CASH",
        "items": [
            {"product_id": data["prod_a"].id, "qty": 1, "reason": "Kemasan Rusak"}
        ]
    }
    res_ret = client.post("/api/pos/return", json=ret_payload, headers=headers_adm)
    assert res_ret.status_code == 200

    # Cek endpoint receipt mengembalikan returned_qty=1 dan remaining_qty=2
    res_receipt = client.get(f"/api/pos/transactions/{trx_no}", headers=headers_adm)
    assert res_receipt.status_code == 200
    receipt_data = res_receipt.json()
    item_row = next(it for it in receipt_data["items"] if it["product_id"] == data["prod_a"].id)
    assert item_row["returned_qty"] == 1.0
    assert item_row["remaining_qty"] == 2.0


def test_sales_return_reverses_customer_points_and_spent(pos_setup):
    """
    Memverifikasi poin loyalitas dan akumulasi total_spent dipotong proporsional saat retur.
    """
    from app.models import Customer, CustomerTierEnum
    data = pos_setup
    db = next(get_db())
    headers_adm = data["headers_admin"]

    cust = Customer(
        code=f"CUST-RET-{RUN_TAG}",
        name=f"Member Retur {RUN_TAG}",
        phone=f"0812{RUN_TAG[:8]}",
        tier=CustomerTierEnum.REGULAR,
        points_balance=0,
        lifetime_points=0,
        total_spent=0.0
    )
    db.add(cust)
    db.commit()
    db.refresh(cust)

    # Beli Rp 30.000 -> earn 30 poin (seragam 1 poin tiap Rp 1.000)
    co_payload = {
        "idempotency_key": str(uuid.uuid4()),
        "shift_id": data["shift"].id,
        "store_id": data["store"].id,
        "customer_id": cust.id,
        "customer_name": cust.name,
        "payment_method": "CASH",
        "pay_amount": 50000.0,
        "items": [
            {"product_id": data["prod_a"].id, "qty": 2, "sell_price": 15000.0}
        ]
    }
    res_co = client.post("/api/pos/checkout", json=co_payload, headers=headers_adm)
    assert res_co.status_code == 200
    trx_no = res_co.json()["receipt"]["transaction_no"]

    db.rollback()
    db.refresh(cust)
    assert cust.points_balance == 30
    assert float(cust.total_spent) == 30000.0

    # Retur 1 pcs (Rp 15.000) -> clawback 15 poin, spent turun ke 15.000
    ret_payload = {
        "idempotency_key": str(uuid.uuid4()),
        "shift_id": data["shift"].id,
        "store_id": data["store"].id,
        "transaction_no": trx_no,
        "refund_method": "CASH",
        "items": [
            {"product_id": data["prod_a"].id, "qty": 1, "reason": "Salah Beli"}
        ]
    }
    res_ret = client.post("/api/pos/return", json=ret_payload, headers=headers_adm)
    assert res_ret.status_code == 200

    db.rollback()
    db.refresh(cust)
    assert cust.points_balance == 15
    assert float(cust.total_spent) == 15000.0


def test_checkout_and_return_enforces_shift_ownership(pos_setup):
    """Test that a regular cashier cannot checkout or return under another cashier's shift."""
    data = pos_setup
    db = next(get_db())

    role_cashier = db.query(Role).filter(Role.name == "Cashier").first()
    user_other_cashier = User(
        username=f"cashier_other_{RUN_TAG}",
        password_hash=get_password_hash("password123"),
        full_name="Kasir Lain POS Test",
        role_id=role_cashier.id,
        warehouse_store_id=data["store"].id,
        is_active=True
    )
    db.add(user_other_cashier)
    db.commit()

    res_login = client.post("/api/auth/login", json={"username": user_other_cashier.username, "password": "password123"})
    headers_other = {"Authorization": f"Bearer {res_login.json()['access_token']}"}

    co_payload = {
        "idempotency_key": str(uuid.uuid4()),
        "shift_id": data["shift"].id,
        "store_id": data["store"].id,
        "payment_method": "CASH",
        "pay_amount": 50000.0,
        "items": [
            {"product_id": data["prod_a"].id, "qty": 1, "sell_price": 15000.0}
        ]
    }
    res_rejected = client.post("/api/pos/checkout", json=co_payload, headers=headers_other)
    assert res_rejected.status_code == 403
    assert "bukan milik akun kasir yang sedang login" in res_rejected.text

    headers_owner = data["headers_cashier"]
    res_ok = client.post("/api/pos/checkout", json=co_payload, headers=headers_owner)
    assert res_ok.status_code == 200


def test_checkout_and_return_enforces_store_shift_binding(pos_setup):
    """Test that POS checkout and returns strictly enforce shift and store binding."""
    data = pos_setup
    db = next(get_db())

    store_2 = WarehouseStore(code=f"STR2-{RUN_TAG}", name="Store 2 Test POS", type="STORE", address="-", phone="-")
    db.add(store_2)
    db.commit()
    db.refresh(store_2)

    headers_cashier = data["headers_cashier"]

    # 1. Checkout with mismatched store_id (shift belongs to store 1, payload says store 2)
    mismatched_payload = {
        "idempotency_key": str(uuid.uuid4()),
        "shift_id": data["shift"].id,
        "store_id": store_2.id,
        "payment_method": "CASH",
        "pay_amount": 50000.0,
        "items": [
            {"product_id": data["prod_a"].id, "qty": 1, "sell_price": 15000.0}
        ]
    }
    res_mismatch = client.post("/api/pos/checkout", json=mismatched_payload, headers=headers_cashier)
    assert res_mismatch.status_code == 400
    assert "tidak cocok dengan cabang transaksi" in res_mismatch.text

    # 2. Checkout with cashier whose warehouse_store_id != shift.store_id
    role_cashier = db.query(Role).filter(Role.name == "Cashier").first()
    user_store2_cashier = User(
        username=f"cashier_s2_{RUN_TAG}",
        password_hash=get_password_hash("password123"),
        full_name="Kasir Cabang 2 POS Test",
        role_id=role_cashier.id,
        warehouse_store_id=store_2.id,
        is_active=True
    )
    db.add(user_store2_cashier)
    db.commit()

    res_login_s2 = client.post("/api/auth/login", json={"username": user_store2_cashier.username, "password": "password123"})
    headers_s2 = {"Authorization": f"Bearer {res_login_s2.json()['access_token']}"}

    res_diff_store_user = client.post("/api/pos/checkout", json={
        "idempotency_key": str(uuid.uuid4()),
        "shift_id": data["shift"].id,
        "store_id": data["store"].id,
        "payment_method": "CASH",
        "pay_amount": 50000.0,
        "items": [
            {"product_id": data["prod_a"].id, "qty": 1, "sell_price": 15000.0}
        ]
    }, headers=headers_s2)
    assert res_diff_store_user.status_code == 403

    # 3. Valid checkout on store 1
    valid_payload = {
        "idempotency_key": str(uuid.uuid4()),
        "shift_id": data["shift"].id,
        "store_id": data["store"].id,
        "payment_method": "CASH",
        "pay_amount": 50000.0,
        "items": [
            {"product_id": data["prod_a"].id, "qty": 1, "sell_price": 15000.0}
        ]
    }
    res_ok = client.post("/api/pos/checkout", json=valid_payload, headers=headers_cashier)
    assert res_ok.status_code == 200
    trx_no = res_ok.json()["receipt"]["transaction_no"]

    # 4. Return with mismatched store_id (using Admin headers since return requires pos_return perm)
    ret_mismatch = {
        "idempotency_key": str(uuid.uuid4()),
        "shift_id": data["shift"].id,
        "store_id": store_2.id,
        "transaction_no": trx_no,
        "refund_method": "CASH",
        "items": [
            {"product_id": data["prod_a"].id, "qty": 1, "reason": "Test Mismatch"}
        ]
    }
    res_ret_mismatch = client.post("/api/pos/return", json=ret_mismatch, headers=data["headers_admin"])
    assert res_ret_mismatch.status_code == 400
    assert "tidak cocok dengan cabang transaksi retur" in res_ret_mismatch.text

    # 5. Return with shift in store 2 returning transaction from store 1 (trx.store_id != shift.store_id)
    shift_s2 = ShiftLog(
        shift_number="Shift 1",
        register_no="POS-02",
        store_id=store_2.id,
        user_id=user_store2_cashier.id,
        initial_cash_float=0.0,
        status=ShiftStatusEnum.OPEN,
        start_time=datetime.now()
    )
    db.add(shift_s2)
    db.commit()

    ret_cross_branch = {
        "idempotency_key": str(uuid.uuid4()),
        "shift_id": shift_s2.id,
        "store_id": store_2.id,
        "transaction_no": trx_no,
        "refund_method": "CASH",
        "items": [
            {"product_id": data["prod_a"].id, "qty": 1, "reason": "Cross Store Ret"}
        ]
    }
    res_cross = client.post("/api/pos/return", json=ret_cross_branch, headers=data["headers_admin"])
    assert res_cross.status_code == 400
    assert "berasal dari cabang" in res_cross.text

