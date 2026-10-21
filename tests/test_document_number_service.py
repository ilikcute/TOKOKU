"""
Unit Tests for Document Number Generator Service (app/services/document_number_service.py)
Memverifikasi:
1. Penomoran KKSO (KKSO-YYYYMMDD-XXX) berurutan & aman dari celah penghapusan data.
2. Penomoran Voucher Kas (KK/KM/CD/FA-YYYYMMDD-STORE-XXXX-MS-SALT) dengan salt unik.
3. Penomoran Pengadaan / Procurement (PR, PO, BPB, RET-YYYYMMDD-XXXX).
4. Penomoran Angsuran AP/AR.
5. Ketahanan terhadap race condition / benturan nomor eksis.
"""

import pytest
from datetime import date, datetime
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from app.database import Base
from app.utils.timezone import get_today_wib
from app.models import (
    StockOpnameSession, WarehouseStore, User, OpnameTypeEnum, OpnameStatusEnum,
    CashMovement, CashMovementEnum, ShiftLog, ShiftStatusEnum,
    PurchaseRequest, PurchaseOrder, GoodsReceipt, PurchaseReturn,
    PayableInstallment, ReceivableInstallment, Customer
)
from app.services.document_number_service import (
    generate_kkso_number,
    generate_voucher_number,
    generate_procurement_number,
    generate_installment_number,
    generate_customer_code,
    parse_max_sequence,
    generate_document_number
)

# SQLite memory database for isolated testing
TEST_DB_URL = "sqlite:///:memory:"
test_engine = create_engine(TEST_DB_URL, connect_args={"check_same_thread": False})
TestSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=test_engine)


@pytest.fixture(scope="module")
def setup_db():
    Base.metadata.create_all(bind=test_engine)
    with TestSessionLocal() as db:
        user = User(
            username="admin_seq_test",
            password_hash="hash",
            full_name="Admin Seq Test",
            is_active=True
        )
        db.add(user)
        store = WarehouseStore(name="Toko Pusat Seq", code="STORE-01", is_active=True)
        db.add(store)
        db.commit()
    yield
    Base.metadata.drop_all(bind=test_engine)


def test_parse_max_sequence_helper():
    """Memverifikasi parser sequence regex bekerja tepat mengekstrak nomor tertinggi."""
    prefix = "KKSO-20261013-"
    data = [
        "KKSO-20261013-001",
        "KKSO-20261013-002",
        "KKSO-20261013-005",
        "KKSO-20261013-003",
        "OTHER-PREFIX-001",
        None
    ]
    max_val = parse_max_sequence(data, prefix)
    assert max_val == 5

    # Jika list kosong
    assert parse_max_sequence([], prefix) == 0


def test_generate_kkso_number_sequential_and_gap_handling(setup_db):
    """
    Memverifikasi KKSO increment berurutan dan tidak bentrok jika ada record yang terhapus / batal.
    """
    today_str = get_today_wib().strftime("%Y%m%d")

    with TestSessionLocal() as db:
        user = db.query(User).first()
        store = db.query(WarehouseStore).first()

        # 1. Nomor pertama hari ini harus 001
        no1 = generate_kkso_number(db, store_id=store.id)
        assert no1 == f"KKSO-{today_str}-001"

        sess1 = StockOpnameSession(
            opname_no=no1,
            store_id=store.id,
            opname_type=OpnameTypeEnum.FULL_STORE,
            status=OpnameStatusEnum.FINALIZED,
            created_by=user.id
        )
        db.add(sess1)
        db.commit()

        # 2. Nomor kedua harus 002
        no2 = generate_kkso_number(db, store_id=store.id)
        assert no2 == f"KKSO-{today_str}-002"

        sess2 = StockOpnameSession(
            opname_no=no2,
            store_id=store.id,
            opname_type=OpnameTypeEnum.FULL_STORE,
            status=OpnameStatusEnum.FINALIZED,
            created_by=user.id
        )
        db.add(sess2)
        db.commit()

        # 3. Simulasi jika record sess1 dihapus / dibatalkan:
        # Jika memakai COUNT() lama (count = 1), akan menghasilkan '002' lagi (BENTROK).
        # Dengan MAX sequence service, nomor berikutnya tetap '003'!
        db.delete(sess1)
        db.commit()

        no3 = generate_kkso_number(db, store_id=store.id)
        assert no3 == f"KKSO-{today_str}-003"


def test_generate_voucher_number(setup_db):
    """Memverifikasi penomoran voucher kas kasir memiliki prefix sesuai tipe dan salt unik."""
    today_str = get_today_wib().strftime("%Y%m%d")

    with TestSessionLocal() as db:
        # Kas Keluar (EXPENSE) -> prefix KK
        kk_no = generate_voucher_number(db, CashMovementEnum.EXPENSE, store_id=1)
        assert kk_no.startswith(f"KK-{today_str}-1-0001-")

        # Kas Masuk (OTHER_INCOME) -> prefix KM
        km_no = generate_voucher_number(db, CashMovementEnum.OTHER_INCOME, store_id=1)
        assert km_no.startswith(f"KM-{today_str}-1-0001-")

        # Setoran Brankas (CASH_DROP) -> prefix CD
        cd_no = generate_voucher_number(db, CashMovementEnum.CASH_DROP, store_id=1)
        assert cd_no.startswith(f"CD-{today_str}-1-0001-")

        # Tambah Modal Kasir (FLOAT_ADD) -> prefix FA
        fa_no = generate_voucher_number(db, CashMovementEnum.FLOAT_ADD, store_id=1)
        assert fa_no.startswith(f"FA-{today_str}-1-0001-")


def test_generate_procurement_number(setup_db):
    """Memverifikasi penomoran modul procurement: PR, PO, BPB, RET."""
    today_str = get_today_wib().strftime("%Y%m%d")

    with TestSessionLocal() as db:
        pr_no = generate_procurement_number(db, "PR")
        assert pr_no == f"PR-{today_str}-0001"

        po_no = generate_procurement_number(db, "PO")
        assert po_no == f"PO-{today_str}-0001"

        bpb_no = generate_procurement_number(db, "BPB")
        assert bpb_no == f"BPB-{today_str}-0001"

        ret_no = generate_procurement_number(db, "RET")
        assert ret_no == f"RET-{today_str}-0001"

        # Tes ketahanan salt saat retry benturan
        bpb_salt = generate_procurement_number(db, "BPB", store_id=1, with_salt=True)
        assert bpb_salt.startswith(f"BPB-{today_str}-1-0001-")

        ret_salt = generate_procurement_number(db, "RET", store_id=1, with_salt=True)
        assert ret_salt.startswith(f"RET-{today_str}-1-0001-")

        with pytest.raises(ValueError):
            generate_procurement_number(db, "UNKNOWN_DOC")


def test_generate_installment_number(setup_db):
    """Memverifikasi penomoran angsuran utang/piutang."""
    today_str = get_today_wib().strftime("%Y%m%d")

    with TestSessionLocal() as db:
        ap_no = generate_installment_number(db, PayableInstallment, "AP-PAY")
        assert ap_no == f"AP-PAY-{today_str}-0001"

        ar_no = generate_installment_number(db, ReceivableInstallment, "AR-PAY")
        assert ar_no == f"AR-PAY-{today_str}-0001"


def test_generate_customer_code_sequential_and_gap_handling(setup_db):
    """Memverifikasi penomoran kode pelanggan berurutan (CUST-XXXX) & menangani celah MAX sequence."""
    with TestSessionLocal() as db:
        # 1. Saat belum ada pelanggan terdaftar
        c1 = generate_customer_code(db)
        assert c1 == "CUST-0001"

        # Simpan pelanggan dengan kode CUST-0005 (mensimulasikan lompatan sequence/gap)
        cust = Customer(
            code="CUST-0005",
            name="Pelanggan Gap",
            phone="081299990001",
            is_active=True
        )
        db.add(cust)
        db.commit()

        # 2. Kode berikutnya harus CUST-0006 (MAX sequence + 1), bukan CUST-0002 (COUNT + 1)
        c2 = generate_customer_code(db)
        assert c2 == "CUST-0006"

