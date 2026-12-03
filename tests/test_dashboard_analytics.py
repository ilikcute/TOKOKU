import pytest
import os
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool
from sqlalchemy.orm import sessionmaker
from datetime import datetime, date

from app.database import Base, get_db
from app.models import (
    User, Role, WarehouseStore, StoreTypeEnum, Transaction, TransactionDetail, TransactionPayment,
    Product, Category, PaymentMethodEnum, ShiftLog, ShiftStatusEnum
)
from app.auth import get_current_user
from main import app

TEST_DATABASE_URL = "sqlite:///:memory:"

engine = create_engine(TEST_DATABASE_URL, connect_args={"check_same_thread": False}, poolclass=StaticPool)
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

def override_get_db():
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()

fake_admin_role = Role(id=1, name="Admin", is_manager=True)
fake_admin = User(id=1, username="admin", full_name="Administrator", is_active=True, role=fake_admin_role)

def override_get_current_user():
    return fake_admin

@pytest.fixture(scope="module", autouse=True)
def setup_db():
    Base.metadata.create_all(bind=engine)
    db = TestingSessionLocal()

    # Create Role & User
    role = Role(id=1, name="Admin", description="Admin Role", permissions="ALL", is_manager=True)
    db.add(role)
    db.commit()

    user = User(
        id=1,
        username="admin",
        password_hash="xxx",
        full_name="Administrator",
        role_id=role.id,
        is_active=True
    )
    db.add(user)

    store = WarehouseStore(id=1, code="TK01", name="Toko Utama", address="Jl. Utama", type=StoreTypeEnum.STORE)
    db.add(store)
    db.commit()

    shift = ShiftLog(
        id=1,
        shift_number="SH-001",
        user_id=user.id,
        store_id=store.id,
        register_no="POS-01",
        initial_cash_float=100000,
        status=ShiftStatusEnum.OPEN
    )
    db.add(shift)
    db.commit()

    product = Product(
        id=1,
        sku="PRD-001",
        barcode="8991234567890",
        name="Kopi Susu Espresso",
        category_id=None,
        unit_id=None,
        buy_price=8000,
        sell_price=12000,
        is_active=True
    )
    db.add(product)
    db.commit()

    trx = Transaction(
        id=1,
        transaction_no="TRX-20260825-0001",
        shift_id=shift.id,
        store_id=store.id,
        user_id=user.id,
        subtotal=24000,
        discount_promo=0,
        tax=0,
        grand_total=24000,
        payment_method=PaymentMethodEnum.CASH,
        pay_amount=50000,
        change_amount=26000,
        status="COMPLETED",
        created_at=datetime.now()
    )
    db.add(trx)
    db.commit()

    detail = TransactionDetail(
        transaction_id=trx.id,
        product_id=product.id,
        qty=2,
        sell_price=12000,
        discount_amount=0,
        subtotal=24000
    )
    db.add(detail)
    db.commit()
    db.close()

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_current_user] = override_get_current_user

    yield

    app.dependency_overrides.pop(get_db, None)
    app.dependency_overrides.pop(get_current_user, None)
    Base.metadata.drop_all(bind=engine)
    engine.dispose()

def test_get_dashboard_summary_endpoint():
    client = TestClient(app)
    response = client.get("/api/dashboard/summary?store_id=1")
    assert response.status_code == 200, response.text
    data = response.json()
    assert "today_sales" in data
    assert data["today_sales"] == 24000.0
    assert "today_return_amount" in data
    assert data["today_return_amount"] == 0.0
    assert "today_return_count" in data
    assert data["today_return_count"] == 0
    assert "hourly_sales" in data
    assert len(data["hourly_sales"]) == 24
    assert "top_selling_products" in data
    assert len(data["top_selling_products"]) >= 1
    assert "recent_transactions" in data
    assert len(data["recent_transactions"]) == 1
    assert data["recent_transactions"][0]["transaction_no"] == "TRX-20260825-0001"
    assert data["recent_transactions"][0]["discount"] == 0.0


def test_dashboard_audit_scenario_five_transactions():
    """
    Menguji skenario 5 transaksi audit user:
    1. CASH 100rb (10 pcs)
    2. QRIS 50rb (5 pcs)
    3. CREDIT 30rb (3 pcs)
    4. SPLIT 20rb (2 pcs: CASH 10rb + QRIS 10rb via TransactionPayment)
    5. VOID 200rb (20 pcs)
    Memastikan:
    - today_sales == 200.000 (VOID diabaikan)
    - Kategori distribution == 200.000 (VOID diabaikan)
    - Top selling revenue == 200.000, qty == 20, pct == 100.0% (VOID diabaikan)
    - Rincian metode bayar: CASH 110rb, QRIS 60rb, CREDIT 30rb, total == 200.000 (100%)
    - today_return_count == 0, today_return_amount == 0.0 (VOID tidak dianggap retur)
    - total_cogs menggunakan buy_price fallback saat line_cost == 0 (20 pcs * 8000 = 160.000)
    - gross_profit == 200.000 - 160.000 = 40.000 (margin 20%)
    - server_time ada di response
    """
    db = TestingSessionLocal()
    # Buat kategori
    cat = db.query(Category).filter(Category.name == "Minuman").first()
    if not cat:
        cat = Category(id=1, name="Minuman")
        db.add(cat)
        db.commit()

    prd = db.query(Product).filter(Product.id == 1).first()
    prd.category_id = cat.id
    prd.buy_price = 8000
    prd.sell_price = 10000
    db.commit()

    # Bersihkan transaksi lama
    db.query(TransactionPayment).delete()
    db.query(TransactionDetail).delete()
    db.query(Transaction).delete()
    db.commit()

    now = datetime.now()

    # 1. CASH 100rb
    t1 = Transaction(id=101, transaction_no="TRX-CASH-100K", shift_id=1, store_id=1, user_id=1,
                     subtotal=100000, discount_promo=0, tax=0, grand_total=100000,
                     payment_method=PaymentMethodEnum.CASH, pay_amount=100000, change_amount=0,
                     status="COMPLETED", created_at=now)
    db.add(t1)
    db.add(TransactionDetail(transaction_id=101, product_id=1, qty=10, sell_price=10000, discount_amount=0, subtotal=100000, line_cost=0.0))

    # 2. QRIS 50rb
    t2 = Transaction(id=102, transaction_no="TRX-QRIS-50K", shift_id=1, store_id=1, user_id=1,
                     subtotal=50000, discount_promo=0, tax=0, grand_total=50000,
                     payment_method=PaymentMethodEnum.QRIS, pay_amount=50000, change_amount=0,
                     status="COMPLETED", created_at=now)
    db.add(t2)
    db.add(TransactionDetail(transaction_id=102, product_id=1, qty=5, sell_price=10000, discount_amount=0, subtotal=50000, line_cost=0.0))

    # 3. CREDIT 30rb (Piutang)
    t3 = Transaction(id=103, transaction_no="TRX-CREDIT-30K", shift_id=1, store_id=1, user_id=1,
                     subtotal=30000, discount_promo=0, tax=0, grand_total=30000,
                     payment_method=PaymentMethodEnum.CREDIT, pay_amount=30000, change_amount=0,
                     status="COMPLETED", created_at=now)
    db.add(t3)
    db.add(TransactionDetail(transaction_id=103, product_id=1, qty=3, sell_price=10000, discount_amount=0, subtotal=30000, line_cost=0.0))

    # 4. SPLIT 20rb (CASH 10rb + QRIS 10rb)
    t4 = Transaction(id=104, transaction_no="TRX-SPLIT-20K", shift_id=1, store_id=1, user_id=1,
                     subtotal=20000, discount_promo=0, tax=0, grand_total=20000,
                     payment_method=PaymentMethodEnum.SPLIT, pay_amount=20000, change_amount=0,
                     status="COMPLETED", created_at=now)
    db.add(t4)
    db.add(TransactionDetail(transaction_id=104, product_id=1, qty=2, sell_price=10000, discount_amount=0, subtotal=20000, line_cost=0.0))
    db.add(TransactionPayment(transaction_id=104, payment_method=PaymentMethodEnum.CASH, amount=10000, pay_amount=10000))
    db.add(TransactionPayment(transaction_id=104, payment_method=PaymentMethodEnum.QRIS, amount=10000, pay_amount=10000))

    # 5. VOID 200rb (20 pcs)
    t5 = Transaction(id=105, transaction_no="TRX-VOID-200K", shift_id=1, store_id=1, user_id=1,
                     subtotal=200000, discount_promo=0, tax=0, grand_total=200000,
                     payment_method=PaymentMethodEnum.CASH, pay_amount=200000, change_amount=0,
                     status="VOID", created_at=now)
    db.add(t5)
    db.add(TransactionDetail(transaction_id=105, product_id=1, qty=20, sell_price=10000, discount_amount=0, subtotal=200000, line_cost=0.0))

    db.commit()
    db.close()

    client = TestClient(app)
    res = client.get("/api/dashboard/summary?store_id=1")
    assert res.status_code == 200, res.text
    d = res.json()

    # 1. Omzet
    assert d["today_sales"] == 200000.0
    assert d["today_transactions"] == 4

    # 2. Distribusi Kategori (VOID harus diabaikan, bukan 400.000)
    assert len(d["category_sales"]) == 1
    assert d["category_sales"][0]["category"] == "Minuman"
    assert d["category_sales"][0]["revenue"] == 200000.0

    # 3. Top Produk (VOID harus diabaikan: qty 20, revenue 200.000, pct 100.0%)
    assert len(d["top_selling_products"]) == 1
    top_p = d["top_selling_products"][0]
    assert top_p["total_sold"] == 20
    assert top_p["revenue"] == 200000.0
    assert top_p["pct"] == 100.0

    # 4. Rincian Pembayaran (CASH 110rb, QRIS 60rb, CREDIT 30rb, total 200.000)
    assert d["today_cash"] == 110000.0
    assert d["today_qris"] == 60000.0
    assert d["today_credit"] == 30000.0
    pay_map = {p["code"]: p["total"] for p in d["payment_breakdown"]}
    assert pay_map["CASH"] == 110000.0
    assert pay_map["QRIS"] == 60000.0
    assert pay_map["CREDIT"] == 30000.0
    total_breakdown = sum(p["total"] for p in d["payment_breakdown"])
    assert total_breakdown == 200000.0

    # 5. Retur vs VOID (VOID bukan retur)
    assert d["today_return_count"] == 0
    assert d["today_return_amount"] == 0.0
    assert d["today_void_count"] == 1
    assert d["today_void_amount"] == 200000.0

    # 6. HPP Fallback buy_price saat line_cost == 0 (20 pcs * 8000 = 160.000)
    assert d["total_cogs"] == 160000.0
    assert d["gross_profit"] == 40000.0
    assert d["gross_margin_pct"] == 20.0

    # 7. Metadata
    assert "server_time" in d


def test_dashboard_inclusive_ppn_and_ap_ar_cash_exclusion():
    """Dashboard tidak boleh menghitung PPN sebagai laba maupun pelunasan utang supplier sebagai beban."""
    from app.models import CashMovement, CashMovementEnum
    from app.utils.timezone import get_now_wib_naive

    client = TestClient(app)
    before = client.get("/api/dashboard/summary?store_id=1").json()

    db = TestingSessionLocal()
    now_w = get_now_wib_naive()
    trx = Transaction(
        transaction_no="TRX-INCL-PPN-001",
        shift_id=1,
        store_id=1,
        user_id=1,
        customer_name="Umum",
        subtotal=112000.0,
        discount_promo=0.0,
        tax=12000.0,
        dpp=100000.0,
        grand_total=112000.0,
        payment_method=PaymentMethodEnum.CASH,
        pay_amount=112000.0,
        change_amount=0.0,
        status="COMPLETED",
        created_at=now_w,
    )
    db.add(trx)
    db.flush()
    det = TransactionDetail(
        transaction_id=trx.id,
        product_id=1,
        qty=1,
        sell_price=112000.0,
        discount_amount=0.0,
        subtotal=112000.0,
        is_taxable=True,
        tax_rate=12.0,
        tax_base=100000.0,
        tax_amount=12000.0,
        unit_cost=80000.0,
        line_cost=80000.0,
    )
    cm_ap = CashMovement(
        shift_id=1, movement_type=CashMovementEnum.PAID_OUT,
        amount=500000.0, category="Pembayaran Utang Supplier",
        voucher_no="KK-AP-DASH-1", created_by=1, created_at=now_w,
    )
    cm_exp = CashMovement(
        shift_id=1, movement_type=CashMovementEnum.EXPENSE,
        amount=10000.0, category="Beli Kresek",
        voucher_no="KK-OP-DASH-1", created_by=1, created_at=now_w,
    )
    cm_inc = CashMovement(
        shift_id=1, movement_type=CashMovementEnum.OTHER_INCOME,
        amount=5000.0, category="Komisi",
        voucher_no="KM-INC-DASH-1", created_by=1, created_at=now_w,
    )
    db.add_all([det, cm_ap, cm_exp, cm_inc])
    db.commit()
    try:
        after = client.get("/api/dashboard/summary?store_id=1").json()
        # Omzet ex-PPN naik 100rb & HPP naik 80rb => Laba Kotor naik 20rb (bukan 32rb!)
        assert after["gross_profit"] - before["gross_profit"] == 20000.0
        # Beban operasional hanya naik 10rb (AP 500rb dikecualikan)
        assert after["operating_expenses"] - before["operating_expenses"] == 10000.0
        # Laba Bersih = +20rb - 10rb + 5rb other_income = +15rb
        assert after["net_profit"] - before["net_profit"] == 15000.0
    finally:
        for obj in (det, trx, cm_ap, cm_exp, cm_inc):
            db.delete(obj)
        db.commit()
        db.close()
