"""
Tests for General Ledger & Double-Entry Accounting Engine (Milestone 2)
========================================================================
Memvalidasi:
1. Integritas Seed Chart of Accounts (CoA) 31 akun & akun kontra.
2. Invarian Keseimbangan Jurnal: Total Debit == Total Kredit.
3. Proteksi Idempotensi (store_id, source_type, source_ref).
4. Auto-Journaling Real-Time: BPB (PPN Masukan), Retur Beli, Pelunasan AP/AR, Retur Jual, Opname.
5. Batch EOD Penjualan & HPP.
6. Penutupan Buku EOM & Penguncian Periode.
"""

import pytest
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base
from app.models import (
    Account, AccountTypeEnum, NormalBalanceEnum,
    JournalEntry, JournalLine, JournalSourceTypeEnum, JournalEntryStatusEnum,
    WarehouseStore, StoreTypeEnum, Supplier, Product, ProductStock,
    Transaction, TransactionDetail, DailyClosing, ShiftLog, PaymentMethodEnum,
    GoodsReceipt, GoodsReceiptDetail, PurchaseReturn, PurchaseReturnDetail,
    AccountsPayable, PayableInstallment, AccountsReceivable, ReceivableInstallment,
    SalesReturn, SalesReturnDetail, StockOpnameSession, StockOpnameItem,
    User
)
from app.services.account_seed import seed_default_accounts
from app.services.journal_service import (
    post_entry, post_eod_batch, post_from_goods_receipt, post_from_purchase_return,
    post_from_ap_payment, post_from_ar_payment, post_from_sales_return,
    post_from_stock_opname, post_opening_balance, post_eom_closing,
    is_period_locked
)
from app.utils.money import quantize_money


@pytest.fixture
def gl_db():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine)
    session = Session()

    # Seed CoA
    seed_default_accounts(session)

    # Buat Toko Uji
    store = WarehouseStore(
        name="Toko Ritel Uji GL",
        code="TK-GL01",
        type=StoreTypeEnum.STORE,
        is_active=True
    )
    session.add(store)

    # Buat Role & User Admin
    from app.models import Role
    admin_role = Role(name="Admin", description="Administrator")
    session.add(admin_role)
    session.flush()

    user = User(
        username="admin_gl",
        password_hash="test_hash",
        role_id=admin_role.id,
        full_name="Admin Akuntansi"
    )
    session.add(user)

    # Buat Supplier Uji (id=1)
    supplier = Supplier(
        name="Supplier Uji GL",
        code="SUPP-GL01"
    )
    session.add(supplier)

    # Buat Product Uji (id=1)
    product = Product(
        name="Produk Uji GL",
        sku="PRD-GL01",
        barcode="8991234567890",
        buy_price=Decimal("70000.00"),
        sell_price=Decimal("110000.00")
    )
    session.add(product)
    session.commit()

    yield session

    session.close()


def test_coa_seed_integrity(gl_db):
    """Memverifikasi bahwa CoA standar telah disemai dengan benar beserta akun-akun kontra."""
    accounts = gl_db.query(Account).all()
    assert len(accounts) >= 31

    # Cek akun kontra dan saldo normal sesuai ISTILAHAKUNTANSI.md
    acc_map = {a.code: a for a in accounts}

    # 1202: Aset Kontra (Kredit)
    assert acc_map["1202"].account_type == AccountTypeEnum.ASET
    assert acc_map["1202"].normal_balance == NormalBalanceEnum.KREDIT
    assert acc_map["1202"].report_group == "Aset Kontra"

    # 1401: Aset Lancar (Debit) - PPN Masukan
    assert acc_map["1401"].account_type == AccountTypeEnum.ASET
    assert acc_map["1401"].normal_balance == NormalBalanceEnum.DEBIT
    assert acc_map["1401"].report_group == "Aset Lancar"

    # 1502: Aset Kontra (Kredit)
    assert acc_map["1502"].account_type == AccountTypeEnum.ASET
    assert acc_map["1502"].normal_balance == NormalBalanceEnum.KREDIT

    # 3401: Ekuitas Kontra (Debit)
    assert acc_map["3401"].account_type == AccountTypeEnum.EKUITAS
    assert acc_map["3401"].normal_balance == NormalBalanceEnum.DEBIT

    # 4102: Pendapatan Kontra (Debit)
    assert acc_map["4102"].account_type == AccountTypeEnum.PENDAPATAN
    assert acc_map["4102"].normal_balance == NormalBalanceEnum.DEBIT

    # 4103: Pendapatan Kontra (Debit)
    assert acc_map["4103"].account_type == AccountTypeEnum.PENDAPATAN
    assert acc_map["4103"].normal_balance == NormalBalanceEnum.DEBIT

    # Cek kas & setara kas
    assert acc_map["1101"].is_cash is True
    assert acc_map["1102"].is_cash is True
    assert acc_map["1103"].is_cash is True
    assert acc_map["1201"].is_cash is False


def test_journal_balance_invariant(gl_db):
    """Engine harus menolak jurnal yang total Debit != total Kredit."""
    # 1. Jurnal tidak seimbang -> Error
    unbalanced_lines = [
        {"account_code": "1101", "debit": Decimal("100000.00"), "credit": Decimal("0.00")},
        {"account_code": "4101", "debit": Decimal("0.00"), "credit": Decimal("90000.00")},
    ]
    with pytest.raises(ValueError, match="Keseimbangan Jurnal Gagal"):
        post_entry(
            db=gl_db,
            store_id=1,
            entry_date=date(2026, 10, 1),
            source_type=JournalSourceTypeEnum.MANUAL_ADJUSTMENT,
            source_ref="UNBALANCED-01",
            description="Uji Jurnal Tidak Seimbang",
            lines=unbalanced_lines,
            created_by=1
        )

    # 1b. Selisih 1 sen / Rp 0.01 pun harus ditolak (mutlak seimbang)
    diff_one_cent = [
        {"account_code": "1101", "debit": Decimal("100.00"), "credit": Decimal("0.00")},
        {"account_code": "4101", "debit": Decimal("0.00"), "credit": Decimal("100.01")},
    ]
    with pytest.raises(ValueError, match="Keseimbangan Jurnal Gagal"):
        post_entry(
            db=gl_db,
            store_id=1,
            entry_date=date(2026, 10, 1),
            source_type=JournalSourceTypeEnum.MANUAL_ADJUSTMENT,
            source_ref="UNBALANCED-CENT",
            description="Uji Jurnal Selisih 0.01",
            lines=diff_one_cent,
            created_by=1
        )

    # 2. Kurang dari 2 baris -> Error
    single_line = [
        {"account_code": "1101", "debit": Decimal("100000.00"), "credit": Decimal("0.00")},
    ]
    with pytest.raises(ValueError, match="minimal 2 baris"):
        post_entry(
            db=gl_db,
            store_id=1,
            entry_date=date(2026, 10, 1),
            source_type=JournalSourceTypeEnum.MANUAL_ADJUSTMENT,
            source_ref="SINGLE-01",
            description="Uji Jurnal 1 Baris",
            lines=single_line,
            created_by=1
        )

    # 3. Baris memiliki debit dan kredit sekaligus -> Error
    both_line = [
        {"account_code": "1101", "debit": Decimal("50000.00"), "credit": Decimal("50000.00")},
        {"account_code": "4101", "debit": Decimal("0.00"), "credit": Decimal("50000.00")},
    ]
    with pytest.raises(ValueError, match="tidak boleh memiliki debit dan kredit sekaligus"):
        post_entry(
            db=gl_db,
            store_id=1,
            entry_date=date(2026, 10, 1),
            source_type=JournalSourceTypeEnum.MANUAL_ADJUSTMENT,
            source_ref="BOTH-01",
            description="Uji Baris Ganda D/K",
            lines=both_line,
            created_by=1
        )


def test_journal_idempotency(gl_db):
    """Memposting ulang dengan store_id, source_type, source_ref yang sama harus idempoten."""
    lines = [
        {"account_code": "1101", "debit": Decimal("500000.00"), "credit": Decimal("0.00")},
        {"account_code": "3101", "debit": Decimal("0.00"), "credit": Decimal("500000.00")},
    ]
    entry1 = post_entry(
        db=gl_db,
        store_id=1,
        entry_date=date(2026, 10, 1),
        source_type=JournalSourceTypeEnum.OPENING_BALANCE,
        source_ref="INIT-TEST-01",
        description="Modal Awal",
        lines=lines,
        created_by=1
    )
    gl_db.commit()

    # Posting kedua dengan ref sama
    entry2 = post_entry(
        db=gl_db,
        store_id=1,
        entry_date=date(2026, 10, 1),
        source_type=JournalSourceTypeEnum.OPENING_BALANCE,
        source_ref="INIT-TEST-01",
        description="Modal Awal Retry",
        lines=lines,
        created_by=1
    )

    assert entry1.id == entry2.id
    assert entry1.entry_no == entry2.entry_no

    # Baris tidak menduplikasi
    count_lines = gl_db.query(JournalLine).filter(JournalLine.journal_entry_id == entry1.id).count()
    assert count_lines == 2


def test_journal_concurrent_race_idempotency(gl_db):
    """
    ⚡ CONC-005: Simulasi race condition saat dua request serentak memposting jurnal dengan source_ref sama.
    Jika request kedua mengalami IntegrityError pada flush(), sistem harus menangkapnya
    dan mengembalikan entry pertama secara mulus tanpa melempar HTTP 500 / exception mentah.
    """
    from unittest.mock import patch

    lines = [
        {"account_code": "1101", "debit": Decimal("300000.00"), "credit": Decimal("0.00")},
        {"account_code": "3101", "debit": Decimal("0.00"), "credit": Decimal("300000.00")},
    ]

    # Entry pertama berhasil diposting
    entry1 = post_entry(
        db=gl_db,
        store_id=1,
        entry_date=date(2026, 10, 1),
        source_type=JournalSourceTypeEnum.OPENING_BALANCE,
        source_ref="CONC-RACE-001",
        description="Modal Awal Pemenang",
        lines=lines,
        created_by=1
    )
    gl_db.commit()

    # Simulasi request kedua di mana pre-check (step 1) melewatkan existing (SELECT awal mengembalikan None)
    # Ini memaksa post_entry masuk ke blok `except IntegrityError:`
    orig_query = gl_db.query
    check_done = [False]

    def mock_query(*entities, **kwargs):
        q = orig_query(*entities, **kwargs)
        if entities and entities[0] is JournalEntry and not check_done[0]:
            def fake_first():
                check_done[0] = True
                return None
            q.first = fake_first
        return q

    gl_db.query = mock_query
    try:
        entry2 = post_entry(
            db=gl_db,
            store_id=1,
            entry_date=date(2026, 10, 1),
            source_type=JournalSourceTypeEnum.OPENING_BALANCE,
            source_ref="CONC-RACE-001",
            description="Modal Awal Runner-Up",
            lines=lines,
            created_by=1
        )
    finally:
        gl_db.query = orig_query

    # Verifikasi bahwa step 1 pre-check dipalsukan mengembalikan None dan recovery mengembalikan entry1
    assert check_done[0] is True
    # Keduanya harus mengembalikan entry yang sama
    assert entry1.id == entry2.id
    assert entry1.entry_no == entry2.entry_no


def test_post_from_goods_receipt_with_vat(gl_db):
    """Penerimaan BPB dengan PPN Masukan: D 1301 (DPP), D 1401 (PPN Masukan), K 2101 (Grand Total)."""
    gr = GoodsReceipt(
        receipt_no="BPB-20261012-0001",
        store_id=1,
        supplier_id=1,
        user_id=1,
        receipt_date=date(2026, 10, 12),
        total_amount=Decimal("1000000.00"),  # DPP
        tax_percent=11.0,
        tax_amount=Decimal("110000.00"),    # PPN 11%
        notes="Uji BPB PPN"
    )
    gl_db.add(gr)
    gl_db.commit()

    entry = post_from_goods_receipt(db=gl_db, receipt=gr, user_id=1)
    gl_db.commit()

    assert entry is not None
    assert entry.total_debit == Decimal("1110000.00")
    assert entry.total_credit == Decimal("1110000.00")

    lines = {l.account.code: l for l in entry.lines}
    assert lines["1301"].debit == Decimal("1000000.00")
    assert lines["1401"].debit == Decimal("110000.00")
    assert lines["2101"].credit == Decimal("1110000.00")


def test_post_from_purchase_return_with_vat(gl_db):
    """Retur Pembelian dengan Pembalikan PPN: D 2101 (Grand Total), K 1301 (DPP), K 1401 (Pembalikan PPN Masukan)."""
    ret = PurchaseReturn(
        return_no="RET-20261012-0001",
        store_id=1,
        supplier_id=1,
        user_id=1,
        return_date=date(2026, 10, 12),
        total_amount=Decimal("200000.00"),
        tax_percent=11.0,
        tax_amount=Decimal("22000.00"),
        reason="Barang Rusak",
        status="COMPLETED"
    )
    gl_db.add(ret)
    gl_db.commit()

    entry = post_from_purchase_return(db=gl_db, ret=ret, user_id=1)
    gl_db.commit()

    assert entry is not None
    assert entry.total_debit == Decimal("222000.00")
    assert entry.total_credit == Decimal("222000.00")

    lines = {l.account.code: l for l in entry.lines}
    assert lines["2101"].debit == Decimal("222000.00")
    assert lines["1301"].credit == Decimal("200000.00")
    assert lines["1401"].credit == Decimal("22000.00")


def test_post_from_ap_and_ar_payments(gl_db):
    """Pembayaran AP dan pelunasan AR harus memotong saldo akun kewajiban/piutang secara seimbang."""
    from app.models import Supplier, Customer
    supp = Supplier(name="Supplier Test GL", code="SUP-GL01")
    gl_db.add(supp)
    cust = Customer(name="Pelanggan Test GL", code="CUST-GL01", phone="08123456789")
    gl_db.add(cust)
    gl_db.flush()

    # 1. AP Payment via Kas (1101)
    ap = AccountsPayable(
        payable_no="AP-001",
        store_id=1,
        supplier_id=supp.id,
        invoice_date=date(2026, 10, 1),
        due_date=date(2026, 11, 1),
        total_amount=Decimal("500000.00"),
        remaining_amount=Decimal("500000.00"),
        created_by=1
    )
    gl_db.add(ap)
    gl_db.flush()

    inst_ap = PayableInstallment(
        installment_no="PAY-AP-001",
        payable_id=ap.id,
        amount=Decimal("300000.00"),
        payment_method=PaymentMethodEnum.CASH,
        payment_date=datetime.now(),
        created_by=1
    )
    gl_db.add(inst_ap)
    gl_db.flush()

    je_ap = post_from_ap_payment(db=gl_db, installment=inst_ap, user_id=1)
    assert je_ap is not None
    assert je_ap.total_debit == Decimal("300000.00")
    assert je_ap.total_credit == Decimal("300000.00")
    lines_ap = {l.account.code: l for l in je_ap.lines}
    assert lines_ap["2101"].debit == Decimal("300000.00")
    assert lines_ap["1101"].credit == Decimal("300000.00")

    # 2. AR Payment via Bank (1102)
    ar = AccountsReceivable(
        receivable_no="AR-001",
        store_id=1,
        customer_id=cust.id,
        transaction_date=date(2026, 10, 1),
        due_date=date(2026, 11, 1),
        total_amount=Decimal("400000.00"),
        remaining_amount=Decimal("400000.00"),
        created_by=1
    )
    gl_db.add(ar)
    gl_db.flush()

    inst_ar = ReceivableInstallment(
        installment_no="PAY-AR-001",
        receivable_id=ar.id,
        amount=Decimal("400000.00"),
        payment_method=PaymentMethodEnum.DEBIT,  # Bank
        payment_date=datetime.now(),
        created_by=1
    )
    gl_db.add(inst_ar)
    gl_db.flush()

    je_ar = post_from_ar_payment(db=gl_db, installment=inst_ar, user_id=1)
    assert je_ar is not None
    assert je_ar.total_debit == Decimal("400000.00")
    assert je_ar.total_credit == Decimal("400000.00")
    lines_ar = {l.account.code: l for l in je_ar.lines}
    assert lines_ar["1102"].debit == Decimal("400000.00")
    assert lines_ar["1201"].credit == Decimal("400000.00")


def test_post_from_sales_return(gl_db):
    """Retur Penjualan Kasir: D 4102 (Retur Jual), K 1101 (Kas), D 1301 (Persediaan), K 5101 (HPP)."""
    shift = ShiftLog(
        shift_number="SHIFT-SRET-01",
        user_id=1,
        store_id=1,
        start_time=datetime.now(),
        status="OPEN"
    )
    gl_db.add(shift)
    gl_db.flush()

    prod = Product(
        name="Produk Uji Retur",
        sku="SKU-RET-001",
        barcode="RET-TEST-001",
        buy_price=Decimal("10000.00"),
        sell_price=Decimal("15000.00")
    )
    gl_db.add(prod)
    gl_db.flush()

    trx = Transaction(
        transaction_no="TRX-RET-001",
        shift_id=shift.id,
        store_id=1,
        user_id=1,
        subtotal=Decimal("30000.00"),
        discount_promo=Decimal("0.00"),
        grand_total=Decimal("30000.00"),
        pay_amount=Decimal("30000.00"),
        payment_method=PaymentMethodEnum.CASH
    )
    gl_db.add(trx)
    gl_db.flush()

    td = TransactionDetail(
        transaction_id=trx.id,
        product_id=prod.id,
        qty=2,
        sell_price=Decimal("15000.00"),
        unit_cost=Decimal("10000.00"),
        line_cost=Decimal("20000.00"),
        subtotal=Decimal("30000.00")
    )
    gl_db.add(td)
    gl_db.flush()

    sr = SalesReturn(
        return_no="SRET-20261012-0001",
        transaction_id=trx.id,
        store_id=1,
        user_id=1,
        return_date=date(2026, 10, 12),
        total_amount=Decimal("15000.00"),
        status="COMPLETED"
    )
    gl_db.add(sr)
    gl_db.flush()

    srd = SalesReturnDetail(
        return_id=sr.id,
        product_id=prod.id,
        return_qty=1,
        sell_price=Decimal("15000.00"),
        subtotal=Decimal("15000.00")
    )
    gl_db.add(srd)
    gl_db.flush()

    je = post_from_sales_return(db=gl_db, sr=sr, user_id=1)
    assert je is not None
    assert je.total_debit == Decimal("25000.00")  # Rp 15.000 (retur jual) + Rp 10.000 (persediaan masuk)
    assert je.total_credit == Decimal("25000.00")  # Rp 15.000 (kas keluar) + Rp 10.000 (HPP berkurang)

    lines = {l.account.code: l for l in je.lines}
    assert lines["4102"].debit == Decimal("15000.00")
    assert lines["1101"].credit == Decimal("15000.00")
    assert lines["1301"].debit == Decimal("10000.00")
    assert lines["5101"].credit == Decimal("10000.00")


def test_post_from_stock_opname(gl_db):
    """Opname Defisit & Surplus harus dicatat ke akun selisih persediaan yang seimbang."""
    session_so = StockOpnameSession(
        opname_no="KKSO-20261012-0001",
        store_id=1,
        created_by=1,
        end_time=datetime(2026, 10, 12, 17, 0, 0)
    )
    gl_db.add(session_so)
    gl_db.flush()

    # 1. Defisit: diff_amount = -50000 (D 6201, K 1301)
    je_deficit = post_from_stock_opname(
        db=gl_db,
        session_opname=session_so,
        diff_amount=Decimal("-50000.00"),
        user_id=1
    )
    assert je_deficit is not None
    assert je_deficit.total_debit == Decimal("50000.00")
    assert je_deficit.total_credit == Decimal("50000.00")
    lines_def = {l.account.code: l for l in je_deficit.lines}
    assert lines_def["6201"].debit == Decimal("50000.00")
    assert lines_def["1301"].credit == Decimal("50000.00")

    # 2. Surplus: diff_amount = +30000 (D 1301, K 4202)
    session_so2 = StockOpnameSession(
        opname_no="KKSO-20261012-0002",
        store_id=1,
        created_by=1,
        end_time=datetime(2026, 10, 12, 18, 0, 0)
    )
    gl_db.add(session_so2)
    gl_db.flush()

    je_surplus = post_from_stock_opname(
        db=gl_db,
        session_opname=session_so2,
        diff_amount=Decimal("30000.00"),
        user_id=1
    )
    assert je_surplus is not None
    assert je_surplus.total_debit == Decimal("30000.00")
    assert je_surplus.total_credit == Decimal("30000.00")
    lines_sur = {l.account.code: l for l in je_surplus.lines}
    assert lines_sur["1301"].debit == Decimal("30000.00")
    assert lines_sur["4202"].credit == Decimal("30000.00")


def test_batch_eod_posting(gl_db):
    """
    Uji Batch EOD Sales:
    Penjualan tunai, QRIS, diskon, HPP, beban kasir dan selisih kas fisik.
    Memverifikasi identitas keseimbangan Debit == Kredit.
    """
    target_dt = date(2026, 10, 12)
    now_dt = datetime.combine(target_dt, datetime.min.time())

    shift = ShiftLog(
        shift_number="SHIFT-EOD-01",
        user_id=1,
        store_id=1,
        start_time=now_dt,
        status="CLOSED"
    )
    gl_db.add(shift)
    gl_db.flush()

    # Transaksi 1: Tunai Rp 100.000 (Subtotal 110.000, Diskon 10.000, HPP 70.000)
    t1 = Transaction(
        transaction_no="TRX-EOD-01",
        shift_id=shift.id,
        store_id=1,
        user_id=1,
        subtotal=Decimal("110000.00"),
        discount_promo=Decimal("10000.00"),
        grand_total=Decimal("100000.00"),
        pay_amount=Decimal("100000.00"),
        tax=Decimal("0.00"),
        payment_method=PaymentMethodEnum.CASH,
        created_at=now_dt
    )
    gl_db.add(t1)
    gl_db.flush()

    td1 = TransactionDetail(
        transaction_id=t1.id,
        product_id=1,
        qty=1,
        sell_price=Decimal("110000.00"),
        unit_cost=Decimal("70000.00"),
        line_cost=Decimal("70000.00"),
        subtotal=Decimal("110000.00")
    )
    gl_db.add(td1)

    # Transaksi 2: QRIS Rp 50.000 (Subtotal 50.000, Diskon 0, HPP 35.000)
    t2 = Transaction(
        transaction_no="TRX-EOD-02",
        shift_id=shift.id,
        store_id=1,
        user_id=1,
        subtotal=Decimal("50000.00"),
        discount_promo=Decimal("0.00"),
        grand_total=Decimal("50000.00"),
        pay_amount=Decimal("50000.00"),
        tax=Decimal("0.00"),
        payment_method=PaymentMethodEnum.QRIS,
        created_at=now_dt
    )
    gl_db.add(t2)
    gl_db.flush()

    td2 = TransactionDetail(
        transaction_id=t2.id,
        product_id=1,
        qty=1,
        sell_price=Decimal("50000.00"),
        unit_cost=Decimal("35000.00"),
        line_cost=Decimal("35000.00"),
        subtotal=Decimal("50000.00")
    )
    gl_db.add(td2)

    # DailyClosing dengan beban kasir Rp 5.000 & selisih kas fisik kurang Rp 2.000
    dc = DailyClosing(
        closing_no="DC-20261012-001",
        store_id=1,
        closing_date=target_dt,
        total_expenses=Decimal("5000.00"),
        total_other_income=Decimal("0.00"),
        total_discrepancy=Decimal("-2000.00"),
        closed_by=1
    )
    gl_db.add(dc)
    gl_db.flush()

    je_eod = post_eod_batch(
        db=gl_db,
        store_id=1,
        closing_date=target_dt,
        daily_closing_id=dc.id,
        user_id=1
    )
    gl_db.commit()

    assert je_eod is not None
    # Verifikasi Invarian Mutlak Debit == Kredit
    assert je_eod.total_debit == je_eod.total_credit

    # Agregasi debit & kredit per kode akun
    debit_by_code = {}
    credit_by_code = {}
    for l in je_eod.lines:
        code = l.account.code
        debit_by_code[code] = debit_by_code.get(code, Decimal("0.00")) + l.debit
        credit_by_code[code] = credit_by_code.get(code, Decimal("0.00")) + l.credit

    # Kas Tunai Masuk: Rp 100.000
    assert debit_by_code["1101"] == Decimal("100000.00")
    # Kas Keluar (Beban 5.000 + Selisih Kurang 2.000): Rp 7.000
    assert credit_by_code["1101"] == Decimal("7000.00")

    # Settlement QRIS: Rp 50.000
    assert debit_by_code["1103"] == Decimal("50000.00")
    # Diskon Penjualan (Kontra): Rp 10.000
    assert debit_by_code["4103"] == Decimal("10000.00")
    # Penjualan Bruto: Rp 160.000 (110k + 50k)
    assert credit_by_code["4101"] == Decimal("160000.00")
    # HPP: Rp 105.000 (70k + 35k)
    assert debit_by_code["5101"] == Decimal("105000.00")
    assert credit_by_code["1301"] == Decimal("105000.00")
    # Beban shift: Rp 5.000
    assert debit_by_code["6104"] == Decimal("5000.00")
    # Beban selisih kas: Rp 2.000
    assert debit_by_code["6201"] == Decimal("2000.00")


def test_locked_period_enforcement(gl_db):
    """Setelah periode ditutup (EOM_CLOSING), posting ke periode tersebut harus diblokir."""
    # 1. Buat jurnal pendapatan nominal di bulan September 2026 agar ada akun yang ditutup
    post_entry(
        db=gl_db,
        store_id=1,
        entry_date=date(2026, 9, 20),
        source_type=JournalSourceTypeEnum.MANUAL_ADJUSTMENT,
        source_ref="PRE-EOM-01",
        description="Penjualan September untuk Ditutup",
        lines=[
            {"account_code": "1101", "debit": Decimal("500000.00"), "credit": Decimal("0.00")},
            {"account_code": "4101", "debit": Decimal("0.00"), "credit": Decimal("500000.00")},
        ],
        created_by=1
    )
    gl_db.commit()

    # 2. Posting jurnal EOM Closing bulan September 2026
    je_eom = post_eom_closing(
        db=gl_db,
        store_id=1,
        year=2026,
        month=9,
        user_id=1
    )
    gl_db.commit()

    assert je_eom is not None
    assert is_period_locked(gl_db, 1, 2026, 9) is True

    # 3. Coba posting jurnal baru ke bulan September yang sudah terkunci -> Harap gagal
    unlocked_attempt = [
        {"account_code": "1101", "debit": Decimal("10000.00"), "credit": Decimal("0.00")},
        {"account_code": "4101", "debit": Decimal("0.00"), "credit": Decimal("10000.00")},
    ]
    with pytest.raises(ValueError, match="telah ditutup buku"):
        post_entry(
            db=gl_db,
            store_id=1,
            entry_date=date(2026, 9, 15),
            source_type=JournalSourceTypeEnum.MANUAL_ADJUSTMENT,
            source_ref="ATTEMPT-LOCKED-01",
            description="Uji Posting di Periode Terkunci",
            lines=unlocked_attempt,
            created_by=1
        )


def test_batch_eod_posting_with_vat_inclusive(gl_db):
    """
    ⚡ GL-VAT-001: Verifikasi bahwa saat harga inklusif PPN (PRICE_INCLUDES_TAX=True),
    jurnal batch EOD membagi penerimaan kotor menjadi:
    - Kredit Akun 4101 (Penjualan Bruto/DPP)
    - Kredit Akun 2103 (Utang PPN Keluaran)
    sehingga Total Debit (Kas) == Total Kredit (Penjualan + PPN) tanpa selisih senilai PPN!
    """
    target_dt = date(2026, 10, 14)
    now_dt = datetime.combine(target_dt, datetime.min.time().replace(hour=14, minute=30))

    shift = ShiftLog(
        shift_number="SHIFT-EOD-02",
        user_id=1,
        store_id=1,
        start_time=now_dt,
        status="CLOSED"
    )
    gl_db.add(shift)
    gl_db.flush()

    # Transaksi kasir dengan harga inklusif PPN:
    # Kas Diterima (grand_total) = 991,000.00
    # Pajak PPN (tax) = 51,212.52
    # Subtotal kotor = 991,000.00
    # Diskon = 0.00
    trx = Transaction(
        transaction_no="TRX-VAT-INCL-01",
        shift_id=shift.id,
        store_id=1,
        user_id=1,
        subtotal=Decimal("991000.00"),
        discount_promo=Decimal("0.00"),
        grand_total=Decimal("991000.00"),
        pay_amount=Decimal("991000.00"),
        tax=Decimal("51212.52"),
        payment_method=PaymentMethodEnum.CASH,
        created_at=now_dt
    )
    gl_db.add(trx)
    gl_db.flush()

    td = TransactionDetail(
        transaction_id=trx.id,
        product_id=1,
        qty=10,
        sell_price=Decimal("99100.00"),
        unit_cost=Decimal("70000.00"),
        line_cost=Decimal("700000.00"),
        subtotal=Decimal("991000.00")
    )
    gl_db.add(td)

    dc = DailyClosing(
        closing_no="DC-20261014-001",
        store_id=1,
        closing_date=target_dt,
        total_expenses=Decimal("0.00"),
        total_other_income=Decimal("0.00"),
        total_discrepancy=Decimal("0.00"),
        closed_by=1
    )
    gl_db.add(dc)
    gl_db.flush()

    trx.daily_closing_id = dc.id
    gl_db.flush()

    je_eod = post_eod_batch(
        db=gl_db,
        store_id=1,
        closing_date=target_dt,
        daily_closing_id=dc.id,
        user_id=1
    )
    gl_db.commit()

    assert je_eod is not None
    # Pastikan Invarian Mutlak: Total Debit == Total Kredit
    assert je_eod.total_debit == je_eod.total_credit
    assert je_eod.total_debit == Decimal("1691000.00")  # Kas 991k + HPP 700k

    credit_by_code = {l.account.code: l.credit for l in je_eod.lines if l.credit > Decimal("0")}
    debit_by_code = {l.account.code: l.debit for l in je_eod.lines if l.debit > Decimal("0")}

    # Kas Tunai Masuk
    assert debit_by_code["1101"] == Decimal("991000.00")
    # PPN Terutang (Akun 2103)
    assert credit_by_code["2103"] == Decimal("51212.52")
    # Penjualan Bersih Toko (Akun 4101 = 991,000.00 - 51,212.52 = 939,787.48)
    assert credit_by_code["4101"] == Decimal("939787.48")
    # HPP & Persediaan
    assert debit_by_code["5101"] == Decimal("700000.00")
    assert credit_by_code["1301"] == Decimal("700000.00")


def test_batch_eod_posting_with_vat_and_discounts(gl_db):
    """
    ⚡ GL-VAT-002: Verifikasi bahwa saat ada diskon promosi dan multi-pembayaran (Kas + QRIS)
    pada transaksi PPN, jurnal EOD tetap 100% seimbang:
    Debit Kas + Debit QRIS + Debit Diskon == Kredit Penjualan + Kredit Utang PPN.
    """
    target_dt = date(2026, 10, 15)
    now_dt = datetime.combine(target_dt, datetime.min.time().replace(hour=10, minute=0))

    shift = ShiftLog(
        shift_number="SHIFT-EOD-03",
        user_id=1,
        store_id=1,
        start_time=now_dt,
        status="CLOSED"
    )
    gl_db.add(shift)
    gl_db.flush()

    # Transaksi 1: Kas Rp 450.000 (Subtotal 500k, Diskon 50k, PPN 48k)
    t1 = Transaction(
        transaction_no="TRX-VAT-DISC-01",
        shift_id=shift.id,
        store_id=1,
        user_id=1,
        subtotal=Decimal("500000.00"),
        discount_promo=Decimal("50000.00"),
        grand_total=Decimal("450000.00"),
        pay_amount=Decimal("450000.00"),
        tax=Decimal("48214.28"),
        payment_method=PaymentMethodEnum.CASH,
        created_at=now_dt
    )
    gl_db.add(t1)

    # Transaksi 2: QRIS Rp 540.000 (Subtotal 600k, Diskon 60k, PPN 57k)
    t2 = Transaction(
        transaction_no="TRX-VAT-DISC-02",
        shift_id=shift.id,
        store_id=1,
        user_id=1,
        subtotal=Decimal("600000.00"),
        discount_promo=Decimal("60000.00"),
        grand_total=Decimal("540000.00"),
        pay_amount=Decimal("540000.00"),
        tax=Decimal("57857.14"),
        payment_method=PaymentMethodEnum.QRIS,
        created_at=now_dt
    )
    gl_db.add(t2)
    gl_db.flush()

    dc = DailyClosing(
        closing_no="DC-20261015-001",
        store_id=1,
        closing_date=target_dt,
        total_expenses=Decimal("0.00"),
        total_other_income=Decimal("0.00"),
        total_discrepancy=Decimal("0.00"),
        closed_by=1
    )
    gl_db.add(dc)
    gl_db.flush()

    t1.daily_closing_id = dc.id
    t2.daily_closing_id = dc.id
    gl_db.flush()

    je_eod = post_eod_batch(
        db=gl_db,
        store_id=1,
        closing_date=target_dt,
        daily_closing_id=dc.id,
        user_id=1
    )
    gl_db.commit()

    assert je_eod is not None
    assert je_eod.total_debit == je_eod.total_credit

    credit_by_code = {l.account.code: l.credit for l in je_eod.lines if l.credit > Decimal("0")}
    debit_by_code = {l.account.code: l.debit for l in je_eod.lines if l.debit > Decimal("0")}

    # Debit Kas & QRIS
    assert debit_by_code["1101"] == Decimal("450000.00")
    assert debit_by_code["1103"] == Decimal("540000.00")
    # Debit Diskon (50k + 60k = 110k)
    assert debit_by_code["4103"] == Decimal("110000.00")

    # Kredit Utang PPN
    tot_tax_exp = Decimal("48214.28") + Decimal("57857.14")  # 106,071.42
    assert credit_by_code["2103"] == tot_tax_exp

    # Kredit Penjualan Bruto (DPP): (450k + 540k + 110k) - 106,071.42 = 1,100,000.00 - 106,071.42 = 993,928.58
    assert credit_by_code["4101"] == Decimal("1100000.00") - tot_tax_exp


def test_bpb_vat_does_not_corrupt_fixed_assets_in_balance_sheet(gl_db):
    """
    Verifikasi bahwa PPN Masukan dari BPB dicatat di 1401 (Aset Lancar),
    sehingga TIDAK merusak akun kontra 1502 (Akumulasi Penyusutan) dan
    nilai Aset Tetap Bersih (Net Fixed Assets) di Neraca tidak membengkak secara salah.
    """
    from app.services.financial_report_service import get_balance_sheet

    # 1. Saldo Awal: Kas 10jt, Peralatan 20jt, Akum. Penyusutan 2jt (Kredit), Modal 28jt
    post_opening_balance(
        db=gl_db,
        store_id=1,
        year=2026,
        lines=[
            {"account_code": "1101", "debit": Decimal("10000000.00"), "credit": Decimal("0.00")},
            {"account_code": "1501", "debit": Decimal("20000000.00"), "credit": Decimal("0.00")},
            {"account_code": "1502", "debit": Decimal("0.00"), "credit": Decimal("2000000.00")},
            {"account_code": "3101", "debit": Decimal("0.00"), "credit": Decimal("28000000.00")},
        ],
        user_id=1
    )
    gl_db.commit()

    # Sebelum BPB: Aset Tetap Bersih = 20.000.000 - 2.000.000 = 18.000.000
    bs_before = get_balance_sheet(gl_db, as_of_date=date(2026, 1, 1), store_id=1)
    assert bs_before["assets"]["total_fixed_assets"] == Decimal("18000000.00")
    assert bs_before["is_balanced"] is True

    # 2. Penerimaan BPB dengan PPN Masukan: DPP 1.000.000, PPN 110.000, Utang 1.110.000
    gr = GoodsReceipt(
        receipt_no="BPB-NERACA-VAT-01",
        store_id=1,
        supplier_id=1,
        user_id=1,
        receipt_date=date(2026, 1, 15),
        total_amount=Decimal("1000000.00"),
        tax_percent=11.0,
        tax_amount=Decimal("110000.00"),
        notes="Uji BPB PPN Neraca"
    )
    gl_db.add(gr)
    gl_db.commit()

    entry = post_from_goods_receipt(db=gl_db, receipt=gr, user_id=1)
    gl_db.commit()

    assert entry is not None
    lines_by_code = {l.account.code: l for l in entry.lines}
    assert "1401" in lines_by_code
    assert "1502" not in lines_by_code
    assert lines_by_code["1401"].debit == Decimal("110000.00")

    # 3. Neraca Setelah BPB
    bs_after = get_balance_sheet(gl_db, as_of_date=date(2026, 1, 31), store_id=1)

    # Aset Tetap Bersih HARUS TETAP 18.000.000 (tidak boleh membengkak jadi 18.110.000!)
    assert bs_after["assets"]["total_fixed_assets"] == Decimal("18000000.00")

    # PPN Masukan 1401 berada di Aset Lancar
    current_asset_codes = {item["code"]: item["amount"] for item in bs_after["assets"]["current_assets"]}
    assert "1401" in current_asset_codes
    assert current_asset_codes["1401"] == Decimal("110000.00")

    # Persediaan 1301 bertambah 1.000.000
    assert current_asset_codes["1301"] == Decimal("1000000.00")

    # Utang Usaha 2101 bertambah 1.110.000
    current_liab_codes = {item["code"]: item["amount"] for item in bs_after["liabilities"]["current_liabilities"]}
    assert current_liab_codes["2101"] == Decimal("1110000.00")

    # Neraca harus seimbang (Total Aset == Total Liabilitas + Total Ekuitas)
    assert bs_after["is_balanced"] is True
    assert bs_after["discrepancy"] == Decimal("0.00")



