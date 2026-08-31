import pytest
from datetime import date, datetime, timedelta
from decimal import Decimal
from sqlalchemy.orm import Session

from app.database import SessionLocal, engine
from app.models import (
    Customer, Supplier, WarehouseStore, User,
    AccountsPayable, PayableInstallment,
    AccountsReceivable, ReceivableInstallment,
    DebtStatusEnum, PaymentMethodEnum
)

@pytest.fixture
def db():
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()


def test_customer_payment_terms_field(db: Session):
    # Verify Customer has payment_terms_days with default
    cust = db.query(Customer).first()
    if cust:
        assert hasattr(cust, "payment_terms_days")
        assert cust.payment_terms_days is not None

def test_accounts_payable_lifecycle_and_recalculation(db: Session):
    store = db.query(WarehouseStore).first()
    supplier = db.query(Supplier).first()
    user = db.query(User).first()
    assert store is not None
    assert supplier is not None
    assert user is not None

    due = date.today() + timedelta(days=supplier.payment_terms_days or 30)
    ap = AccountsPayable(
        payable_no="AP-TEST-001",
        store_id=store.id,
        supplier_id=supplier.id,
        invoice_date=date.today(),
        due_date=due,
        total_amount=Decimal("1000000.00"),
        paid_amount=Decimal("0.00"),
        discount_amount=Decimal("0.00"),
        remaining_amount=Decimal("1000000.00"),
        status=DebtStatusEnum.UNPAID,
        created_by=user.id
    )
    db.add(ap)
    db.commit()
    db.refresh(ap)

    assert ap.id is not None
    assert ap.status == DebtStatusEnum.UNPAID
    assert ap.remaining_amount == Decimal("1000000.00")

    # 1. Cicilan Pertama: Bayar 400.000
    inst1 = PayableInstallment(
        installment_no="PAY-AP-TEST-001",
        payable_id=ap.id,
        amount=Decimal("400000.00"),
        discount_amount=Decimal("0.00"),
        payment_method=PaymentMethodEnum.CASH,
        created_by=user.id
    )
    db.add(inst1)
    ap.paid_amount += inst1.amount
    ap.recalculate_status()
    db.commit()
    db.refresh(ap)

    assert ap.paid_amount == Decimal("400000.00")
    assert ap.remaining_amount == Decimal("600000.00")
    assert ap.status == DebtStatusEnum.PARTIAL

    # 2. Cicilan Kedua: Pelunasan 550.000 + Diskon 50.000
    inst2 = PayableInstallment(
        installment_no="PAY-AP-TEST-002",
        payable_id=ap.id,
        amount=Decimal("550000.00"),
        discount_amount=Decimal("50000.00"),
        payment_method=PaymentMethodEnum.CASH,
        created_by=user.id
    )
    db.add(inst2)
    ap.paid_amount += inst2.amount
    ap.discount_amount += inst2.discount_amount
    ap.recalculate_status()
    db.commit()
    db.refresh(ap)

    assert ap.paid_amount == Decimal("950000.00")
    assert ap.discount_amount == Decimal("50000.00")
    assert ap.remaining_amount == Decimal("0.00")
    assert ap.status == DebtStatusEnum.PAID

    # Cleanup test record
    db.delete(ap)
    db.commit()

def test_accounts_receivable_lifecycle_and_recalculation(db: Session):
    store = db.query(WarehouseStore).first()
    user = db.query(User).first()
    cust = db.query(Customer).first()
    assert store is not None
    assert user is not None

    due = date.today() + timedelta(days=cust.payment_terms_days if cust else 14)
    ar = AccountsReceivable(
        receivable_no="AR-TEST-001",
        store_id=store.id,
        customer_id=cust.id if cust else None,
        customer_name=cust.name if cust else "Budi Member",
        transaction_date=date.today(),
        due_date=due,
        total_amount=Decimal("500000.00"),
        paid_amount=Decimal("0.00"),
        discount_amount=Decimal("0.00"),
        penalty_amount=Decimal("0.00"),
        remaining_amount=Decimal("500000.00"),
        status=DebtStatusEnum.UNPAID,
        created_by=user.id
    )
    db.add(ar)
    db.commit()
    db.refresh(ar)

    assert ar.id is not None
    assert ar.status == DebtStatusEnum.UNPAID
    assert ar.remaining_amount == Decimal("500000.00")

    # 1. Cicilan Pertama: Konsumen setor 200.000
    inst1 = ReceivableInstallment(
        installment_no="PAY-AR-TEST-001",
        receivable_id=ar.id,
        amount=Decimal("200000.00"),
        discount_amount=Decimal("0.00"),
        payment_method=PaymentMethodEnum.CASH,
        created_by=user.id
    )
    db.add(inst1)
    ar.paid_amount += inst1.amount
    ar.recalculate_status()
    db.commit()
    db.refresh(ar)

    assert ar.paid_amount == Decimal("200000.00")
    assert ar.remaining_amount == Decimal("300000.00")
    assert ar.status == DebtStatusEnum.PARTIAL

    # 2. Cicilan Kedua: Konsumen lunas 300.000
    inst2 = ReceivableInstallment(
        installment_no="PAY-AR-TEST-002",
        receivable_id=ar.id,
        amount=Decimal("300000.00"),
        discount_amount=Decimal("0.00"),
        payment_method=PaymentMethodEnum.QRIS,
        created_by=user.id
    )
    db.add(inst2)
    ar.paid_amount += inst2.amount
    ar.recalculate_status()
    db.commit()
    db.refresh(ar)

    assert ar.paid_amount == Decimal("500000.00")
    assert ar.remaining_amount == Decimal("0.00")
    assert ar.status == DebtStatusEnum.PAID

    # Cleanup test record
    db.delete(ar)
    db.commit()
