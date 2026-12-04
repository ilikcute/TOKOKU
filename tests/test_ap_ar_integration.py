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
    DebtStatusEnum, PaymentMethodEnum, PaymentTermEnum, ShiftStatusEnum,
    CashMovement, CashMovementEnum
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

        if not cust:
            cust = Customer(
                code="CUST-AR-001",
                name="Budi Kredit",
                phone="081234567890",
                payment_terms_days=21,
                is_active=True
            )
            db.add(cust)
            db.commit()
            db.refresh(cust)
        else:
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


def test_ap_ar_payment_journal_value_error_handling(client_and_token):
    """
    Memastikan ValueError dari hook auto-journaling saat pembayaran AP/AR
    ditangkap dengan baik dan menghasilkan HTTP 400 ramah pengguna (bukan HTTP 500),
    serta rollback database dieksekusi dengan bersih.
    """
    from unittest.mock import patch
    client, headers = client_and_token

    with TestingSessionLocal() as db:
        store = db.query(WarehouseStore).first()
        supplier = db.query(Supplier).first()
        if not supplier:
            supplier = Supplier(code="SUP-TEST-VALERR", name="Supplier Test", phone="0811111111", address="-")
            db.add(supplier)
            db.flush()
        customer = db.query(Customer).first()
        if not customer:
            customer = Customer(code="CUST-TEST-VALERR", name="Customer Test", phone="0822222222", address="-")
            db.add(customer)
            db.flush()
        user = db.query(User).filter(User.username == "admin").first()

        # Siapkan AccountsPayable dummy
        ap = AccountsPayable(
            payable_no=f"AP-VALERR-{datetime.now().strftime('%Y%m%d%H%M%S')}",
            store_id=store.id,
            supplier_id=supplier.id,
            total_amount=Decimal("100000.00"),
            paid_amount=Decimal("0.00"),
            remaining_amount=Decimal("100000.00"),
            discount_amount=Decimal("0.00"),
            due_date=date.today(),
            status=DebtStatusEnum.UNPAID,
            created_by=user.id
        )
        # Siapkan AccountsReceivable dummy
        ar = AccountsReceivable(
            receivable_no=f"AR-VALERR-{datetime.now().strftime('%Y%m%d%H%M%S')}",
            store_id=store.id,
            customer_id=customer.id,
            total_amount=Decimal("100000.00"),
            paid_amount=Decimal("0.00"),
            remaining_amount=Decimal("100000.00"),
            discount_amount=Decimal("0.00"),
            due_date=date.today(),
            status=DebtStatusEnum.UNPAID,
            created_by=user.id
        )
        db.add_all([ap, ar])
        db.commit()
        db.refresh(ap)
        db.refresh(ar)
        ap_id = ap.id
        ar_id = ar.id

    # 1. Uji AP: Hook GL melempar ValueError (misal EOM Locked / CoA Inactive)
    with patch("app.routers.accounting_router.post_from_ap_payment", side_effect=ValueError("Akun CoA Kas Utama sedang non-aktif!")):
        res_ap = client.post(
            f"/api/accounting/payables/{ap_id}/installments",
            json={"amount": 50000.0, "payment_method": "CASH"},
            headers=headers
        )
        assert res_ap.status_code == 400
        data_ap = res_ap.json()
        err_msg_ap = data_ap.get("detail") or data_ap.get("error", {}).get("message", "")
        assert "Akun CoA Kas Utama sedang non-aktif!" in err_msg_ap

    # Pastikan data AP di-rollback dan tidak terpotong
    with TestingSessionLocal() as db:
        ap_check = db.query(AccountsPayable).filter(AccountsPayable.id == ap_id).first()
        assert ap_check.paid_amount == Decimal("0.00")
        assert ap_check.status == DebtStatusEnum.UNPAID

    # 2. Uji AR: Hook GL melempar ValueError
    with patch("app.routers.accounting_router.post_from_ar_payment", side_effect=ValueError("Periode akuntansi telah ditutup buku (EOM LOCKED)!")):
        res_ar = client.post(
            f"/api/accounting/receivables/{ar_id}/installments",
            json={"amount": 50000.0, "payment_method": "CASH"},
            headers=headers
        )
        assert res_ar.status_code == 400
        data_ar = res_ar.json()
        err_msg_ar = data_ar.get("detail") or data_ar.get("error", {}).get("message", "")
        assert "Periode akuntansi telah ditutup buku (EOM LOCKED)!" in err_msg_ar

    # Pastikan data AR di-rollback dan tidak terpotong
    with TestingSessionLocal() as db:
        ar_check = db.query(AccountsReceivable).filter(AccountsReceivable.id == ar_id).first()
        assert ar_check.paid_amount == Decimal("0.00")
        assert ar_check.status == DebtStatusEnum.UNPAID


def test_purchase_return_deducts_ap_return_deduction_amount_cleanly(client_and_token):
    """
    Memverifikasi pemotongan AP via retur pembelian masuk ke field return_deduction_amount
    (bukan discount_amount), dan serializer API menyajikan nilai tersebut secara terpisah.
    """
    client, headers = client_and_token

    with TestingSessionLocal() as db:
        store = db.query(WarehouseStore).first()
        supp = db.query(Supplier).first()
        prod = db.query(Product).first()

        store_id = store.id
        supp_id = supp.id
        prod_id = prod.id

    # 1. PO Tempo
    po_res = client.post("/api/procurement/orders", json={
        "store_id": store_id,
        "supplier_id": supp_id,
        "expected_delivery_date": str(date.today() + timedelta(days=5)),
        "payment_term": "TEMPO",
        "tax_percent": 0.0,
        "items": [{"product_id": prod_id, "ordered_qty": 20, "buy_price": 10000.0}]
    }, headers=headers)
    assert po_res.status_code == 200, po_res.text
    po_id = po_res.json()["id"]

    # 2. BPB Penerimaan 20 unit (Total AP = 200.000)
    gr_res = client.post("/api/procurement/receipts", json={
        "po_id": po_id,
        "store_id": store_id,
        "supplier_id": supp_id,
        "receipt_date": str(date.today()),
        "delivery_note_no": "SJ-RET-AP-01",
        "items": [{"product_id": prod_id, "received_qty": 20, "buy_price": 10000.0}]
    }, headers=headers)
    assert gr_res.status_code == 200, gr_res.text
    gr_id = gr_res.json()["id"]
    receipt_no = gr_res.json()["receipt_no"]

    with TestingSessionLocal() as db:
        ap = db.query(AccountsPayable).filter(AccountsPayable.payable_no == f"AP-{receipt_no}").first()
        assert ap is not None
        assert ap.total_amount == Decimal("200000.00")
        assert ap.return_deduction_amount == Decimal("0.00")
        assert ap.discount_amount == Decimal("0.00")
        assert ap.remaining_amount == Decimal("200000.00")
        ap_id = ap.id

    # 3. Retur 5 unit (Nominal retur = 50.000)
    ret_res = client.post("/api/procurement/returns", json={
        "store_id": store_id,
        "supplier_id": supp_id,
        "receipt_id": gr_id,
        "reason": "Kemasan Rusak",
        "items": [{"product_id": prod_id, "return_qty": 5, "buy_price": 10000.0, "reason": "Rusak"}]
    }, headers=headers)
    assert ret_res.status_code == 200, ret_res.text

    # 4. Verifikasi di DB: return_deduction_amount bertambah, discount_amount tetap 0.00, remaining_amount terpotong 50.000
    with TestingSessionLocal() as db:
        ap_after = db.query(AccountsPayable).filter(AccountsPayable.id == ap_id).first()
        assert ap_after.return_deduction_amount == Decimal("50000.00")
        assert ap_after.discount_amount == Decimal("0.00")
        assert ap_after.remaining_amount == Decimal("150000.00")
        assert ap_after.status == DebtStatusEnum.PARTIAL

    # 5. Verifikasi via API GET /api/accounting/payables
    get_ap_res = client.get(f"/api/accounting/payables/{ap_id}", headers=headers)
    assert get_ap_res.status_code == 200
    ap_data = get_ap_res.json()
    assert ap_data["return_deduction_amount"] == 50000.0
    assert ap_data["discount_amount"] == 0.0
    assert ap_data["remaining_amount"] == 150000.0


def test_ap_installment_concurrency_retry_resilience(client_and_token, monkeypatch):
    """
    ⚡ CONC-AP-001: Memverifikasi mekanisme retry otomatis saat terjadi benturan nomor cicilan
    secara bersamaan (simulasi race condition / collision pada _new_installment_number).
    """
    client, headers = client_and_token
    import app.routers.accounting_router as ar_module

    import uuid
    with TestingSessionLocal() as db:
        store = db.query(WarehouseStore).first()
        supp = db.query(Supplier).first()
        user = db.query(User).first()

        ap = AccountsPayable(
            payable_no=f"AP-TEST-CONC-{uuid.uuid4().hex[:6]}",
            store_id=store.id,
            supplier_id=supp.id,
            due_date=date.today() + timedelta(days=30),
            total_amount=Decimal("100000.00"),
            paid_amount=Decimal("10000.00"),
            remaining_amount=Decimal("90000.00"),
            status=DebtStatusEnum.PARTIAL,
            created_by=user.id
        )
        db.add(ap)
        db.flush()

        existing_inst = PayableInstallment(
            installment_no=f"PAY-AP-EXISTING-{uuid.uuid4().hex[:6]}",
            payable_id=ap.id,
            payment_date=datetime.now(),
            amount=Decimal("10000.00"),
            payment_method=PaymentMethodEnum.CASH,
            created_by=user.id
        )
        db.add(existing_inst)
        db.commit()
        ap_id = ap.id
        colliding_no = existing_inst.installment_no

    real_new_num = ar_module._new_installment_number
    call_count = 0

    def mock_collision_first_try(db, model, prefix, today_str=None, store_id=None, with_salt=False):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            # Panggilan pertama menghasilkan nomor yang sudah eksis di DB untuk memicu collision
            return colliding_no
        return real_new_num(db, model, prefix, today_str=today_str, store_id=store_id, with_salt=with_salt)

    monkeypatch.setattr(ar_module, "_new_installment_number", mock_collision_first_try)

    # Kirim pembayaran cicilan
    res = client.post(f"/api/accounting/payables/{ap_id}/installments", json={
        "amount": 10000.0,
        "payment_method": "CASH",
        "notes": "Test retry concurrency collision"
    }, headers=headers)

    # Harus berhasil 200 OK karena berhasil pulih di attempt ke-2!
    assert res.status_code == 200, res.text
    data = res.json()
    assert data["amount"] == 10000.0
    assert call_count >= 2


def test_ap_cash_payment_creates_cash_movement_when_shift_active(client_and_token):
    import uuid
    client, headers = client_and_token
    with TestingSessionLocal() as db:
        user = db.query(User).filter(User.username == "admin").first()
        store = db.query(WarehouseStore).first()
        supp = db.query(Supplier).first()

        active_shift = db.query(ShiftLog).filter(
            ShiftLog.user_id == user.id,
            ShiftLog.status == ShiftStatusEnum.OPEN
        ).first()
        if not active_shift:
            active_shift = ShiftLog(
                shift_number=f"SH-{uuid.uuid4().hex[:6]}",
                user_id=user.id,
                store_id=store.id,
                register_no="REG-01",
                start_time=datetime.now(),
                initial_cash_float=Decimal("500000.00"),
                status=ShiftStatusEnum.OPEN
            )
            db.add(active_shift)
            db.flush()

        ap = AccountsPayable(
            payable_no=f"AP-CASH-{uuid.uuid4().hex[:6]}",
            store_id=store.id,
            supplier_id=supp.id,
            invoice_date=date.today(),
            due_date=date.today() + timedelta(days=14),
            total_amount=Decimal("200000.00"),
            paid_amount=Decimal("0.00"),
            remaining_amount=Decimal("200000.00"),
            status=DebtStatusEnum.UNPAID,
            created_by=user.id
        )
        db.add(ap)
        db.commit()
        ap_id = ap.id
        shift_id = active_shift.id

    res = client.post(f"/api/accounting/payables/{ap_id}/installments", json={
        "amount": 75000.0,
        "payment_method": "CASH",
        "notes": "Bayar tunai kas laci"
    }, headers=headers)
    assert res.status_code == 200, res.text
    inst_data = res.json()
    inst_no = inst_data["installment_no"]

    with TestingSessionLocal() as db:
        mov = db.query(CashMovement).filter(
            CashMovement.shift_id == shift_id,
            CashMovement.voucher_no == f"KK-{inst_no}"
        ).first()
        assert mov is not None
        assert mov.movement_type == CashMovementEnum.PAID_OUT
        assert float(mov.amount) == 75000.0


def test_ar_cash_payment_creates_other_income_cash_movement_and_preserves_sales(client_and_token):
    import uuid
    client, headers = client_and_token
    with TestingSessionLocal() as db:
        user = db.query(User).filter(User.username == "admin").first()
        store = db.query(WarehouseStore).first()
        cust = Customer(
            code=f"CUST-{uuid.uuid4().hex[:6]}",
            name="Pelanggan AR Test",
            phone="081299988877",
            is_active=True
        )
        db.add(cust)
        db.flush()

        active_shift = db.query(ShiftLog).filter(
            ShiftLog.user_id == user.id,
            ShiftLog.status == ShiftStatusEnum.OPEN
        ).first()
        if not active_shift:
            active_shift = ShiftLog(
                shift_number=f"SH-{uuid.uuid4().hex[:6]}",
                user_id=user.id,
                store_id=store.id,
                register_no="REG-01",
                start_time=datetime.now(),
                initial_cash_float=Decimal("500000.00"),
                total_cash_sales=Decimal("150000.00"),
                status=ShiftStatusEnum.OPEN
            )
            db.add(active_shift)
            db.flush()
        else:
            active_shift.total_cash_sales = Decimal("150000.00")
            db.flush()

        ar = AccountsReceivable(
            receivable_no=f"AR-CASH-{uuid.uuid4().hex[:6]}",
            store_id=store.id,
            customer_id=cust.id,
            customer_name=cust.name,
            transaction_date=date.today(),
            due_date=date.today() + timedelta(days=14),
            total_amount=Decimal("200000.00"),
            paid_amount=Decimal("0.00"),
            penalty_amount=Decimal("0.00"),
            remaining_amount=Decimal("200000.00"),
            status=DebtStatusEnum.UNPAID,
            created_by=user.id
        )
        db.add(ar)
        db.commit()
        ar_id = ar.id
        shift_id = active_shift.id
        cust_code = cust.code
        cust_phone = cust.phone

    # 1. Bayar tunai dengan penalty 5000
    res = client.post(f"/api/accounting/receivables/{ar_id}/installments", json={
        "amount": 50000.0,
        "penalty_amount": 5000.0,
        "payment_method": "CASH",
        "notes": "Bayar tunai di kasir"
    }, headers=headers)
    assert res.status_code == 200, res.text
    inst_data = res.json()
    inst_no = inst_data["installment_no"]

    with TestingSessionLocal() as db:
        # Shift total_cash_sales TIDAK boleh bertambah (tetap 150000.00, bukan 200000.00)
        s = db.query(ShiftLog).filter(ShiftLog.id == shift_id).first()
        assert float(s.total_cash_sales) == 150000.0

        # CashMovement tercatat sebagai OTHER_INCOME sebesar uang setoran pokok (50000), konsisten 1:1 dengan Debit 1101 GL AR,
        # sementara denda keterlambatan (5000) dikapitalisasi ke saldo Piutang (AccountsReceivable).
        mov = db.query(CashMovement).filter(
            CashMovement.shift_id == shift_id,
            CashMovement.voucher_no == f"KM-{inst_no}"
        ).first()
        assert mov is not None
        assert mov.movement_type == CashMovementEnum.OTHER_INCOME
        assert float(mov.amount) == 50000.0
        ar_after = db.query(AccountsReceivable).filter(AccountsReceivable.id == ar_id).first()
        assert float(ar_after.penalty_amount) == 5000.0
        assert float(ar_after.remaining_amount) == 155000.0
        assert mov.category == "Penerimaan Piutang Pelanggan"

    # 2. Bayar transfer dengan bank_name
    res2 = client.post(f"/api/accounting/receivables/{ar_id}/installments", json={
        "amount": 25000.0,
        "payment_method": "TRANSFER",
        "bank_name": "BCA",
        "reference_no": "TRX-BCA-123",
        "notes": "Bayar transfer BCA"
    }, headers=headers)
    assert res2.status_code == 200, res2.text
    inst_data2 = res2.json()
    assert inst_data2["bank_name"] == "BCA"

    # 3. Verifikasi list_accounts_receivable search dengan kode dan no HP pelanggan
    search_code_res = client.get(f"/api/accounting/receivables?q={cust_code}", headers=headers)
    assert search_code_res.status_code == 200
    found_by_code = [item for item in search_code_res.json() if item["id"] == ar_id]
    assert len(found_by_code) == 1

    search_phone_res = client.get(f"/api/accounting/receivables?q={cust_phone}", headers=headers)
    assert search_phone_res.status_code == 200
    found_by_phone = [item for item in search_phone_res.json() if item["id"] == ar_id]
    assert len(found_by_phone) == 1






