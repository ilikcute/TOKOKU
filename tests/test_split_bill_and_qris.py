import pytest
from datetime import datetime, date
from decimal import Decimal
from fastapi.testclient import TestClient

from main import app
from app.database import get_db
from app.models import (
    Product, Category, Customer, ShiftLog, ShiftStatusEnum, User, Role,
    ProductStock, WarehouseStore, Transaction, TransactionPayment,
    PaymentMethodEnum, AccountsReceivable, DebtStatusEnum, CustomerTierEnum, DailyClosing, Promotion
)
from app.auth import get_password_hash, create_access_token
from app.routers.pos_router import invalidate_promo_cache
from desktop.receipt_formatter import ReceiptFormatter
from desktop.views.payment_dialog import make_qris_qr_image

client = TestClient(app)


@pytest.fixture(scope="module")
def setup_split_test_data():
    db = next(get_db())

    # Deactivate general promos during test to ensure pure member tier & split bill calculation
    db.query(Promotion).update({"is_active": False})
    db.commit()
    invalidate_promo_cache()

    # 1. Store
    store = db.query(WarehouseStore).filter(WarehouseStore.code == "TKO-SPLIT").first()
    if not store:
        store = WarehouseStore(code="TKO-SPLIT", name="Toko Split Test", type="STORE", address="Jl. Uji", phone="081234")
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

    user = db.query(User).filter(User.username == "kasir_split_test").first()
    if not user:
        user = User(
            username="kasir_split_test",
            password_hash=get_password_hash("password123"),
            full_name="Kasir Split Test",
            role_id=role.id,
            is_active=True
        )
        db.add(user)
        db.commit()
        db.refresh(user)

    # 3. Category & Product
    cat = db.query(Category).filter(Category.name == "Kategori Split Test").first()
    if not cat:
        cat = Category(name="Kategori Split Test", description="Testing Split Bill")
        db.add(cat)
        db.commit()
        db.refresh(cat)

    prod = db.query(Product).filter(Product.barcode == "SPLIT-PROD-01").first()
    if not prod:
        prod = Product(
            barcode="SPLIT-PROD-01",
            sku="SKU-SPLIT-01",
            name="Produk Uji Split Bill",
            category_id=cat.id,
            buy_price=Decimal("40000.00"),
            sell_price=Decimal("100000.00"),
            unit="PCS",
            min_warehouse_stock=1,
            min_display_stock=1,
            is_active=True
        )
        db.add(prod)
        db.commit()
        db.refresh(prod)

    # Stock
    stock = db.query(ProductStock).filter(
        ProductStock.product_id == prod.id,
        ProductStock.warehouse_store_id == store.id
    ).first()
    if not stock:
        stock = ProductStock(
            product_id=prod.id,
            warehouse_store_id=store.id,
            stock_qty=100
        )
        db.add(stock)
        db.commit()
    else:
        stock.stock_qty = 100
        db.commit()

    # 4. Registered Customer with Gold Tier and no custom discount override
    cust = db.query(Customer).filter(Customer.code == "CUST-SPLIT-01").first()
    if not cust:
        cust = Customer(
            code="CUST-SPLIT-01",
            name="Budi Member Gold",
            phone="081999888777",
            tier=CustomerTierEnum.GOLD,
            discount_percent=Decimal("0.0"),
            points_balance=350,
            payment_terms_days=14,
            is_active=True
        )
        db.add(cust)
        db.commit()
        db.refresh(cust)
    else:
        cust.tier = CustomerTierEnum.GOLD
        cust.discount_percent = Decimal("0.0")
        db.commit()

    # 5. Open Shift
    shift = db.query(ShiftLog).filter(
        ShiftLog.user_id == user.id,
        ShiftLog.status == ShiftStatusEnum.OPEN
    ).first()
    if not shift:
        shift = ShiftLog(
            shift_number="Shift 1",
            register_no="POS-01",
            user_id=user.id,
            store_id=store.id,
            start_time=datetime.utcnow(),
            initial_cash_float=Decimal("200000.00"),
            status=ShiftStatusEnum.OPEN
        )
        db.add(shift)
        db.commit()
        db.refresh(shift)

    token = create_access_token(data={"sub": user.username, "role": role.name})

    return {
        "store_id": store.id,
        "user_id": user.id,
        "product_id": prod.id,
        "customer_id": cust.id,
        "customer_name": cust.name,
        "shift_id": shift.id,
        "token": token
    }


def test_standardized_member_tier_discounts(setup_split_test_data):
    """MEMBER-001: diskon eceran member (Silver/Gold/Platinum) DITIADAKAN.

    Manfaat tier kini hanya berlaku pada harga grosir bertingkat (qty >= min_qty)
    di Master Produk, bukan pada harga eceran di kasir. Semua tier harus
    menghasilkan diskon eceran Rp 0 agar kasir tidak menjanjikan diskon tak berlaku.
    """
    data = setup_split_test_data
    headers = {"Authorization": f"Bearer {data['token']}"}

    db = next(get_db())
    cust = db.query(Customer).filter(Customer.id == data["customer_id"]).first()
    cust.tier = CustomerTierEnum.GOLD
    cust.discount_percent = Decimal("0.0")
    db.commit()

    payload = {
        "store_id": data["store_id"],
        "customer_id": data["customer_id"],
        "items": [
            {
                "product_id": data["product_id"],
                "qty": 1,
                "sell_price": 100000.0
            }
        ]
    }
    resp = client.post("/api/pos/checkout/preview", json=payload, headers=headers)
    assert resp.status_code == 200, resp.text
    res = resp.json()
    # Gold: tidak ada diskon eceran -> Rp 0 dari 100.000
    assert float(res["total_discount"]) == 0.0
    assert float(res["grand_total"]) == 100000.0

    # Silver maupun Platinum juga tidak memberi diskon eceran
    for tier in (CustomerTierEnum.SILVER, CustomerTierEnum.PLATINUM):
        cust.tier = tier
        db.commit()
        resp_tier = client.post("/api/pos/checkout/preview", json=payload, headers=headers)
        assert resp_tier.status_code == 200, resp_tier.text
        assert float(resp_tier.json()["total_discount"]) == 0.0
        assert float(resp_tier.json()["grand_total"]) == 100000.0

    # Reset back to GOLD for subsequent tests
    cust.tier = CustomerTierEnum.GOLD
    db.commit()


def test_dynamic_qris_qr_image_generation(session_main_window):
    """Pastikan generator barcode QRIS menghasilkan objek foto scannable."""
    img = make_qris_qr_image(amount=95000.0, ref_code="TEST-REF-99", size=140)
    assert img is not None


def test_receipt_formatter_renders_loyalty_points():
    """Pastikan ReceiptFormatter mencetak Poin Diperoleh dan Saldo Poin Pelanggan."""
    receipt_data = {
        "store_name": "TOKOKU MART",
        "store_address": "Semarang",
        "sale_number": "TRX-20261018-0001",
        "date": "2026-10-18 10:00:00",
        "cashier_name": "Kasir Uji",
        "customer_name": "Budi Member Gold",
        "items": [
            {"product_name": "Produk Uji Split Bill", "qty": 1, "sell_price": 100000.0, "subtotal": 100000.0}
        ],
        "subtotal": 100000.0,
        "discount_amount": 5000.0,
        "grand_total": 95000.0,
        "payment_method": "CASH",
        "pay_amount": 100000.0,
        "change_amount": 5000.0,
        "points_earned": 95,
        "points_balance": 445
    }

    # Format text struk (32 col & 48 col)
    txt = ReceiptFormatter.format_sale_receipt(receipt_data, width=48)
    assert "Poin Diperoleh" in txt
    assert "+95 Poin" in txt
    assert "Total Saldo Poin" in txt
    assert "445 Poin" in txt

    # Format HTML struk
    html = ReceiptFormatter.format_sale_receipt_html(receipt_data)
    assert "+95 Poin" in html
    assert "445 Poin" in html
    assert "Budi Member Gold" in html


def test_split_bill_checkout_cash_and_qris(setup_split_test_data):
    """Uji checkout Split Bill: Tunai Rp 45.000 + QRIS Rp 55.000 (Total Rp 100.000).

    MEMBER-001: tanpa diskon eceran member, total tagihan Rp 100.000.
    """
    data = setup_split_test_data
    headers = {"Authorization": f"Bearer {data['token']}"}

    db = next(get_db())
    cust = db.query(Customer).filter(Customer.id == data["customer_id"]).first()
    cust.tier = CustomerTierEnum.GOLD
    cust.discount_percent = Decimal("0.0")
    db.commit()

    payload = {
        "shift_id": data["shift_id"],
        "store_id": data["store_id"],
        "customer_id": data["customer_id"],
        "customer_name": data["customer_name"],
        "payment_method": "SPLIT",
        "pay_amount": 100000.0,
        "items": [
            {
                "product_id": data["product_id"],
                "qty": 1,
                "sell_price": 100000.0,
                "discount_amount": 0.0
            }
        ],
        "split_payments": [
            {"payment_method": "CASH", "amount": 45000.0, "reference_no": None},
            {"payment_method": "QRIS", "amount": 55000.0, "reference_no": "RRN-QRIS-12345"}
        ]
    }

    resp = client.post("/api/pos/checkout", json=payload, headers=headers)
    assert resp.status_code == 200, resp.text
    res = resp.json()
    assert "receipt" in res
    trx_no = res["receipt"]["transaction_no"]

    # Verifikasi baris TransactionPayment di database
    trx = db.query(Transaction).filter(Transaction.transaction_no == trx_no).first()
    assert trx is not None
    assert trx.payment_method == PaymentMethodEnum.SPLIT
    assert len(trx.payments) == 2

    c_pay = next((p for p in trx.payments if p.payment_method == PaymentMethodEnum.CASH), None)
    q_pay = next((p for p in trx.payments if p.payment_method == PaymentMethodEnum.QRIS), None)
    assert c_pay is not None and float(c_pay.amount) == 45000.0
    assert q_pay is not None and float(q_pay.amount) == 55000.0
    assert q_pay.reference_no == "RRN-QRIS-12345"

    # Verifikasi ShiftLog terakumulasi terpisah
    fresh_shift = db.query(ShiftLog).filter(ShiftLog.id == data["shift_id"]).first()
    assert float(fresh_shift.total_cash_sales) >= 45000.0
    assert float(fresh_shift.total_qris_sales) >= 55000.0


def test_split_bill_checkout_with_credit_creates_partial_ar(setup_split_test_data):
    """Uji checkout Split Bill dengan porsi KREDIT (Hutang):
    Tunai Rp 25.000 + Piutang Rp 75.000 -> Otomatis membuat AccountsReceivable sebesar Rp 75.000.

    MEMBER-001: tanpa diskon eceran member, total tagihan Rp 100.000.
    """
    data = setup_split_test_data
    headers = {"Authorization": f"Bearer {data['token']}"}

    db = next(get_db())
    cust = db.query(Customer).filter(Customer.id == data["customer_id"]).first()
    cust.tier = CustomerTierEnum.GOLD
    cust.discount_percent = Decimal("0.0")
    db.commit()

    payload = {
        "shift_id": data["shift_id"],
        "store_id": data["store_id"],
        "customer_id": data["customer_id"],
        "customer_name": data["customer_name"],
        "payment_method": "SPLIT",
        "pay_amount": 100000.0,
        "items": [
            {
                "product_id": data["product_id"],
                "qty": 1,
                "sell_price": 100000.0,
                "discount_amount": 0.0
            }
        ],
        "split_payments": [
            {"payment_method": "CASH", "amount": 25000.0, "reference_no": None},
            {"payment_method": "CREDIT", "amount": 75000.0, "reference_no": "PO-REF-01"}
        ]
    }

    resp = client.post("/api/pos/checkout", json=payload, headers=headers)
    assert resp.status_code == 200, resp.text
    res = resp.json()
    trx_no = res["receipt"]["transaction_no"]

    # Verifikasi AccountsReceivable hanya tercatat sebesar porsi Kredit (Rp 75.000), bukan Rp 95.000
    trx = db.query(Transaction).filter(Transaction.transaction_no == trx_no).first()
    assert trx is not None
    ar = db.query(AccountsReceivable).filter(
        AccountsReceivable.transaction_id == trx.id
    ).first()
    assert ar is not None
    assert float(ar.total_amount) == 75000.0
    assert float(ar.remaining_amount) == 75000.0
    assert ar.status == DebtStatusEnum.UNPAID


def test_split_bill_invalid_noncash_over_total(setup_split_test_data):
    """Porsi non-tunai tidak boleh melebihi total tagihan belanja."""
    data = setup_split_test_data
    headers = {"Authorization": f"Bearer {data['token']}"}

    payload = {
        "shift_id": data["shift_id"],
        "store_id": data["store_id"],
        "customer_id": data["customer_id"],
        "customer_name": data["customer_name"],
        "payment_method": "SPLIT",
        "pay_amount": 150000.0,
        "items": [
            {
                "product_id": data["product_id"],
                "qty": 1,
                "sell_price": 100000.0,
                "discount_amount": 0.0
            }
        ],
        "split_payments": [
            {"payment_method": "QRIS", "amount": 60000.0},
            {"payment_method": "DEBIT", "amount": 50000.0}  # total non-cash 110.000 > 95.000
        ]
    }

    resp = client.post("/api/pos/checkout", json=payload, headers=headers)
    assert resp.status_code == 400
    assert "melebihi total tagihan" in resp.text


def test_split_bill_insufficient_cash(setup_split_test_data):
    """Jika ada sisa tagihan setelah non-tunai, tunai yang dibayar tidak boleh kurang."""
    data = setup_split_test_data
    headers = {"Authorization": f"Bearer {data['token']}"}

    payload = {
        "shift_id": data["shift_id"],
        "store_id": data["store_id"],
        "customer_id": data["customer_id"],
        "customer_name": data["customer_name"],
        "payment_method": "SPLIT",
        "pay_amount": 60000.0,
        "items": [
            {
                "product_id": data["product_id"],
                "qty": 1,
                "sell_price": 100000.0,
                "discount_amount": 0.0
            }
        ],
        "split_payments": [
            {"payment_method": "QRIS", "amount": 50000.0},
            {"payment_method": "CASH", "amount": 10000.0}  # Butuh 45.000 tunai, cuma bayar 10.000
        ]
    }

    resp = client.post("/api/pos/checkout", json=payload, headers=headers)
    assert resp.status_code == 400
    assert "Porsi tunai pada Split Bill kurang" in resp.text


def test_split_bill_eod_journal_batch_balance(setup_split_test_data):
    """Pastikan batch jurnal Tutup Hari (EOD) membagi debit Kas, QRIS, EDC, dan Piutang secara akurat."""
    from app.services.journal_service import post_eod_batch
    db = next(get_db())
    today = date.today()
    dc = db.query(DailyClosing).filter(
        DailyClosing.store_id == setup_split_test_data["store_id"],
        DailyClosing.closing_date == today
    ).first()
    if not dc:
        dc = DailyClosing(
            closing_no="EOD-SPLIT-TEST-01",
            store_id=setup_split_test_data["store_id"],
            closing_date=today,
            closed_by=setup_split_test_data["user_id"],
            # MEMBER-001: 2 transaksi split bill @ Rp 100.000 (tunai 45.000 + 25.000)
            grand_total_sales=Decimal("200000.00"),
            total_cash=Decimal("70000.00")
        )
        db.add(dc)
        db.commit()
        db.refresh(dc)

    je = post_eod_batch(
        db=db,
        store_id=setup_split_test_data["store_id"],
        closing_date=today,
        daily_closing_id=dc.id,
        user_id=setup_split_test_data["user_id"]
    )
    assert je is not None
    assert je.total_debit == je.total_credit


def test_credit_checkout_requires_customer(setup_split_test_data):
    """Pastikan transaksi kasir dengan metode CREDIT atau Split Bill porsi kredit WAJIB menyertakan customer_id terdaftar."""
    import uuid
    headers = {"Authorization": f"Bearer {setup_split_test_data['token']}"}
    payload = {
        "idempotency_key": str(uuid.uuid4()),
        "shift_id": setup_split_test_data["shift_id"],
        "store_id": setup_split_test_data["store_id"],
        "customer_id": None,
        "payment_method": "CREDIT",
        "pay_amount": 95000.0,
        "items": [
            {
                "product_id": setup_split_test_data["product_id"],
                "qty": 1,
                "sell_price": 100000.0,
                "discount_amount": 5000.0
            }
        ]
    }
    resp = client.post("/api/pos/checkout", json=payload, headers=headers)
    assert resp.status_code == 400
    assert "WAJIB memilih pelanggan terdaftar" in resp.text


