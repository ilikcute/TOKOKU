import pytest
from datetime import date, datetime, timedelta
from decimal import Decimal
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, Session
from sqlalchemy.pool import StaticPool

from main import app
from app.database import Base, get_db, ensure_schema_migrations
from app.models import (
    Customer, Supplier, WarehouseStore, User, Product, ProductStock, ShiftLog,
    Transaction, PurchaseOrder, GoodsReceipt,
    AccountsPayable, PayableInstallment,
    AccountsReceivable, ReceivableInstallment,
    DebtStatusEnum, PaymentMethodEnum, PaymentTermEnum, ShiftStatusEnum
)
from app.auth import get_password_hash
from app.seed_data import seed_initial_data

test_engine = create_engine(
    "sqlite:///:memory:",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=test_engine)

def override_get_db():
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()

@pytest.fixture(scope="module")
def client_and_token():
    app.dependency_overrides[get_db] = override_get_db
    Base.metadata.create_all(bind=test_engine)
    with TestingSessionLocal() as db:
        seed_initial_data(db, include_sample_products=True)
        admin_user = db.query(User).filter(User.username == "admin").first()
        if admin_user:
            admin_user.password_hash = get_password_hash("admin123")
            db.commit()

    client = TestClient(app)
    login_res = client.post("/api/auth/token", data={"username": "admin", "password": "admin123"})
    if login_res.status_code == 200:
        token = login_res.json()["access_token"]
        yield client, {"Authorization": f"Bearer {token}"}
    else:
        raise RuntimeError(f"Failed to obtain admin auth token in test fixture: {login_res.text}")

    Base.metadata.drop_all(bind=test_engine)
    app.dependency_overrides.pop(get_db, None)



def test_pos_checkout_credit_creates_accounts_receivable_atomically(client_and_token):
    client, headers = client_and_token

    # 1. Setup Active Shift, Store, Product with Stock, and Customer
    with TestingSessionLocal() as db:
        store = db.query(WarehouseStore).first()
        user = db.query(User).filter(User.username == "admin").first()
        cust = db.query(Customer).first()
        prod = db.query(Product).first()

        assert store is not None
        assert user is not None
        assert prod is not None

        if cust:
            cust.payment_terms_days = 21
            db.commit()

        stock = db.query(ProductStock).filter(
            ProductStock.product_id == prod.id,
            ProductStock.warehouse_store_id == store.id
        ).first()
        if not stock:
            stock = ProductStock(warehouse_store_id=store.id, product_id=prod.id, stock_qty=100)
            db.add(stock)
            db.commit()
        elif stock.stock_qty < 10:
            stock.stock_qty = 100
            db.commit()

        shift = db.query(ShiftLog).filter(
            ShiftLog.user_id == user.id,
            ShiftLog.status == ShiftStatusEnum.OPEN
        ).first()
        if not shift:
            shift = ShiftLog(
                shift_number="Shift 1",
                user_id=user.id,
                store_id=store.id,
                initial_cash_float=100000.0,
                status=ShiftStatusEnum.OPEN
            )
            db.add(shift)
            db.commit()
            db.refresh(shift)


        store_id = store.id
        shift_id = shift.id
        cust_id = cust.id if cust else None
        cust_name = cust.name if cust else "Budi Kredit"
        prod_id = prod.id
        sell_price = float(prod.sell_price)

    # 2. Lakukan Checkout Kasir dengan Metode Bayar CREDIT
    checkout_payload = {
        "store_id": store_id,
        "shift_id": shift_id,
        "customer_id": cust_id,
        "customer_name": cust_name,
        "payment_method": "CREDIT",
        "pay_amount": 0.0,
        "items": [
            {
                "product_id": prod_id,
                "qty": 2,
                "sell_price": sell_price,
                "discount_amount": 0.0,
                "subtotal": sell_price * 2
            }
        ]
    }

    res = client.post("/api/pos/checkout", json=checkout_payload, headers=headers)
    assert res.status_code == 200, res.text
    data = res.json()
    trx_no = data["receipt"]["transaction_no"]

    # 3. Verifikasi AccountsReceivable dibuat otomatis secara atomik
    with TestingSessionLocal() as db:
        ar = db.query(AccountsReceivable).filter(AccountsReceivable.receivable_no == f"AR-{trx_no}").first()
        assert ar is not None
        assert ar.total_amount == Decimal(str(data["receipt"]["grand_total"]))
        assert ar.remaining_amount == Decimal(str(data["receipt"]["grand_total"]))
        assert ar.status == DebtStatusEnum.UNPAID
        if cust_id:
            assert ar.customer_id == cust_id
            assert ar.due_date == date.today() + timedelta(days=21)
        ar_id = ar.id

    # 4. Uji Pembayaran Cicilan Piutang via Endpoint Accounting
    pay_res = client.post(
        f"/api/accounting/receivables/{ar_id}/installments",
        json={
            "amount": float(data["receipt"]["grand_total"]) / 2,
            "discount_amount": 0.0,
            "payment_method": "CASH",
            "notes": "Cicilan 1 dari 2"
        },
        headers=headers
    )
    assert pay_res.status_code == 200, pay_res.text

    with TestingSessionLocal() as db:
        ar = db.query(AccountsReceivable).filter(AccountsReceivable.id == ar_id).first()
        assert ar.status == DebtStatusEnum.PARTIAL
        assert ar.paid_amount == Decimal(str(float(data["receipt"]["grand_total"]) / 2))

    # Pelunasan sisa cicilan
    pay_res2 = client.post(
        f"/api/accounting/receivables/{ar_id}/installments",
        json={
            "amount": float(data["receipt"]["grand_total"]) / 2,
            "payment_method": "QRIS",
            "notes": "Pelunasan penuh"
        },
        headers=headers
    )
    assert pay_res2.status_code == 200, pay_res2.text

    with TestingSessionLocal() as db:
        ar = db.query(AccountsReceivable).filter(AccountsReceivable.id == ar_id).first()
        assert ar.status == DebtStatusEnum.PAID
        assert ar.remaining_amount == Decimal("0.00")


def test_procurement_tempo_bpb_creates_accounts_payable_atomically(client_and_token):
    client, headers = client_and_token

    with TestingSessionLocal() as db:
        store = db.query(WarehouseStore).first()
        supp = db.query(Supplier).first()
        user = db.query(User).filter(User.username == "admin").first()
        prod = db.query(Product).first()

        assert store is not None
        assert supp is not None
        assert user is not None
        assert prod is not None

        supp.payment_terms_days = 30
        db.commit()

        store_id = store.id
        supp_id = supp.id
        prod_id = prod.id

    # 1. Buat PO dengan payment_term = TEMPO
    po_payload = {
        "store_id": store_id,
        "supplier_id": supp_id,
        "expected_delivery_date": str(date.today() + timedelta(days=3)),
        "payment_term": "TEMPO",
        "tax_percent": 0.0,
        "notes": "PO Tempo Test AP",
        "items": [
            {"product_id": prod_id, "ordered_qty": 10, "buy_price": 50000.0}
        ]
    }
    po_res = client.post("/api/procurement/orders", json=po_payload, headers=headers)
    assert po_res.status_code == 200, po_res.text
    po_id = po_res.json()["id"]

    # 2. Buat Penerimaan Barang (BPB) Parsial (5 unit dari 10 unit)
    bpb_payload = {
        "po_id": po_id,
        "store_id": store_id,
        "supplier_id": supp_id,
        "receipt_date": str(date.today()),
        "delivery_note_no": "SJ-TEST-001",
        "notes": "BPB Pengiriman Pertama",
        "items": [
            {"product_id": prod_id, "received_qty": 5, "buy_price": 50000.0}
        ]
    }

    gr_res = client.post("/api/procurement/receipts", json=bpb_payload, headers=headers)
    assert gr_res.status_code == 200, gr_res.text
    receipt_no = gr_res.json()["receipt_no"]

    # 3. Verifikasi AccountsPayable tercipta tepat senilai barang yang diterima (5 x 50.000 = 250.000)
    with TestingSessionLocal() as db:
        ap = db.query(AccountsPayable).filter(AccountsPayable.payable_no == f"AP-{receipt_no}").first()
        assert ap is not None
        assert ap.total_amount == Decimal("250000.00")
        assert ap.remaining_amount == Decimal("250000.00")
        assert ap.status == DebtStatusEnum.UNPAID
        assert ap.due_date == date.today() + timedelta(days=30)
        ap_id = ap.id

    # 4. Uji Pembayaran Cicilan Utang Supplier via Endpoint Accounting
    ap_pay_res = client.post(
        f"/api/accounting/payables/{ap_id}/installments",
        json={
            "amount": 250000.0,
            "discount_amount": 0.0,
            "payment_method": "DEBIT",
            "bank_name": "BCA",
            "notes": "Pelunasan BPB pertama"
        },
        headers=headers
    )
    assert ap_pay_res.status_code == 200, ap_pay_res.text

    with TestingSessionLocal() as db:
        ap = db.query(AccountsPayable).filter(AccountsPayable.id == ap_id).first()
        assert ap.status == DebtStatusEnum.PAID
        assert ap.remaining_amount == Decimal("0.00")


def test_accounting_summary_endpoint(client_and_token):
    client, headers = client_and_token
    res = client.get("/api/accounting/summary", headers=headers)
    assert res.status_code == 200
    data = res.json()
    assert "accounts_payable" in data
    assert "accounts_receivable" in data
    assert "total_remaining" in data["accounts_payable"]
    assert "total_remaining" in data["accounts_receivable"]


def test_pos_checkout_cash_and_non_credit_does_not_create_accounts_receivable(client_and_token):
    """Negative test: Pastikan transaksi CASH, QRIS, DEBIT TIDAK memicu pembuatan AccountsReceivable."""
    client, headers = client_and_token

    with TestingSessionLocal() as db:
        store = db.query(WarehouseStore).first()
        user = db.query(User).filter(User.username == "admin").first()
        prod = db.query(Product).filter(Product.is_active == True).first()
        
        shift = db.query(ShiftLog).filter(
            ShiftLog.user_id == user.id,
            ShiftLog.status == ShiftStatusEnum.OPEN
        ).first()
        if not shift:
            shift = ShiftLog(
                shift_number="Shift 1",
                user_id=user.id,
                store_id=store.id,
                initial_cash_float=100000.0,
                status=ShiftStatusEnum.OPEN
            )
            db.add(shift)
            db.commit()
            db.refresh(shift)

        store_id = store.id
        shift_id = shift.id
        prod_id = prod.id
        sell_price = float(prod.sell_price)

        # Hitung jumlah AR sebelum transaksi
        ar_count_before = db.query(AccountsReceivable).count()

    for method in ["CASH", "QRIS", "DEBIT"]:
        checkout_payload = {
            "store_id": store_id,
            "shift_id": shift_id,
            "payment_method": method,
            "pay_amount": sell_price,
            "items": [
                {
                    "product_id": prod_id,
                    "qty": 1,
                    "sell_price": sell_price,
                    "discount_amount": 0.0,
                    "subtotal": sell_price
                }
            ]
        }
        res = client.post("/api/pos/checkout", json=checkout_payload, headers=headers)
        assert res.status_code == 200, res.text
        trx_no = res.json()["receipt"]["transaction_no"]

        with TestingSessionLocal() as db:
            # Pastikan tidak ada AR dengan nomor transaksi ini
            ar = db.query(AccountsReceivable).filter(AccountsReceivable.receivable_no == f"AR-{trx_no}").first()
            assert ar is None, f"FATAL: Transaksi {method} seharusnya TIDAK membuat baris AccountsReceivable!"

    with TestingSessionLocal() as db:
        ar_count_after = db.query(AccountsReceivable).count()
        # Jumlah baris AR harus PERSIS sama (nol pertambahan)
        assert ar_count_after == ar_count_before, f"Jumlah AR bertambah dari {ar_count_before} menjadi {ar_count_after}!"

