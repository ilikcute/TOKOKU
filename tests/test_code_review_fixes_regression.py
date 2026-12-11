"""Regression tests covering code review & audit fixes across backend and desktop."""

import html
import json
import uuid
from datetime import date, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import openpyxl
import pytest
from fastapi.testclient import TestClient

from app.auth import create_access_token, get_password_hash
from app.config import settings
from app.database import get_db
from app.models import (
    Account,
    AccountTypeEnum,
    CashMovement,
    CashMovementEnum,
    Category,
    DailyClosing,
    ClosingStatusEnum,
    EmployeeLeave,
    EmployeeSchedule,
    GoodsReceipt,
    GoodsReceiptDetail,
    JournalEntry,
    JournalSourceTypeEnum,
    LeaveTypeEnum,
    NormalBalanceEnum,
    PaymentMethodEnum,
    Product,
    ProductStock,
    PurchaseReturn,
    RackShelf,
    RequestStatusEnum,
    Role,
    SalesReturn,
    ShiftLog,
    ShiftStatusEnum,
    Supplier,
    Transaction,
    TransactionDetail,
    User,
    WarehouseStore,
)
from main import app


@pytest.fixture
def db_session():
    db = next(get_db())
    try:
        yield db
    finally:
        db.close()


def _make_auth_header(user: User) -> dict:
    tok = create_access_token({"sub": user.username, "role": user.role.name if user.role else "Cashier"})
    return {"Authorization": f"Bearer {tok}"}


def test_sync_offline_customers_query_is_defined(tmp_path):
    """#1 Offline customer query in sync_offline_trxs_to_mysql must run without NameError."""
    from app import sync_service

    sqlite_file = tmp_path / "offline.db"
    sqlite_file.write_bytes(b"")
    mock_mysql = MagicMock()
    mock_sqlite = MagicMock()
    mock_sqlite.query.return_value.filter.return_value.all.return_value = []

    fake_mysql_engine = MagicMock()
    with patch.object(sync_service, "get_mysql_engine", return_value=fake_mysql_engine), \
         patch.object(sync_service, "get_sqlite_engine", return_value=MagicMock()), \
         patch.object(sync_service, "SQLITE_DB_PATH", str(sqlite_file)), \
         patch.object(sync_service, "sessionmaker", side_effect=[lambda: mock_mysql, lambda: mock_sqlite]):
        res = sync_service.sync_offline_trxs_to_mysql()

    assert res["success"] is True
    assert any(c.args[0].__name__ == "Customer" for c in mock_sqlite.query.call_args_list)


def test_eod_batch_excludes_ap_ar_drawer_cash_movements(db_session):
    """#2 EOD journal must exclude AP/AR drawer payments from 6104/4201 even when DailyClosing exists."""
    from app.services.journal_service import post_eod_batch

    store = db_session.query(WarehouseStore).first()
    admin = db_session.query(User).filter(User.username == "admin").first()
    tag = uuid.uuid4().hex[:6]
    test_day = date(2029, 5, 14)

    shift = ShiftLog(
        shift_number=f"SH-APAR-{tag}",
        register_no="POS-T1",
        store_id=store.id,
        user_id=admin.id,
        start_time=datetime(2029, 5, 14, 8, 0),
        end_time=datetime(2029, 5, 14, 17, 0),
        initial_cash_float=Decimal("100000.00"),
        total_cash_sales=Decimal("0.00"),
        status=ShiftStatusEnum.CLOSED,
    )
    db_session.add(shift)
    db_session.flush()

    db_session.add_all([
        CashMovement(
            shift_id=shift.id, movement_type=CashMovementEnum.PAID_OUT,
            amount=Decimal("200000.00"), category="Pembayaran Utang Supplier",
            voucher_no=f"AP-{tag}", created_by=admin.id, created_at=datetime(2029, 5, 14, 10, 0),
        ),
        CashMovement(
            shift_id=shift.id, movement_type=CashMovementEnum.EXPENSE,
            amount=Decimal("25000.00"), category="Operasional",
            voucher_no=f"OP-{tag}", created_by=admin.id, created_at=datetime(2029, 5, 14, 11, 0),
        ),
        CashMovement(
            shift_id=shift.id, movement_type=CashMovementEnum.OTHER_INCOME,
            amount=Decimal("150000.00"), category="Penerimaan Piutang Pelanggan",
            voucher_no=f"AR-{tag}", created_by=admin.id, created_at=datetime(2029, 5, 14, 12, 0),
        ),
    ])
    dc = DailyClosing(
        closing_no=f"Z-EOD-TEST-{tag}",
        store_id=store.id,
        closing_date=test_day,
        closed_by=admin.id,
        total_shifts=1,
        total_transactions=0,
        grand_total_sales=Decimal("0.00"),
        total_cash=Decimal("0.00"),
        total_qris=Decimal("0.00"),
        total_debit=Decimal("0.00"),
        total_credit=Decimal("0.00"),
        total_expenses=Decimal("225000.00"),
        total_other_income=Decimal("150000.00"),
        status=ClosingStatusEnum.LOCKED,
    )
    db_session.add(dc)
    db_session.commit()

    try:
        entry = post_eod_batch(
            db=db_session,
            store_id=store.id,
            closing_date=test_day,
            user_id=admin.id,
            daily_closing_id=dc.id,
        )
        assert entry is not None
        by_code = {ln.account.code: (ln.debit, ln.credit) for ln in entry.lines}
        assert by_code.get("6104") == (Decimal("25000.00"), Decimal("0.00"))
        assert "4201" not in by_code
        assert by_code.get("1101") == (Decimal("0.00"), Decimal("25000.00"))
    finally:
        db_session.query(JournalEntry).filter(
            JournalEntry.source_type == JournalSourceTypeEnum.EOD_SALES,
            JournalEntry.source_ref == f"EOD-{store.id}-20290514",
        ).delete()
        db_session.query(DailyClosing).filter(DailyClosing.id == dc.id).delete()
        db_session.query(CashMovement).filter(CashMovement.shift_id == shift.id).delete()
        db_session.query(ShiftLog).filter(ShiftLog.id == shift.id).delete()
        db_session.commit()


def test_shift_history_date_filter_and_substring_role_guards(db_session):
    """#3, #4, #16: Cash movement date parsing, exact role check, and read-only GET /api/shifts."""
    from app.routers.shift_router import _is_admin_or_supervisor

    store = db_session.query(WarehouseStore).first()
    tag = uuid.uuid4().hex[:6]
    fake_admin = Role(name=f"Kasir Admin {tag}", permissions='["shift_open", "shift_cash_move"]', is_manager=False)
    fake_sup = Role(name=f"Non-Supervisor {tag}", permissions='["pos"]', is_manager=False)
    real_sup = Role(name="Supervisor", permissions='["pos", "shift_close"]', is_manager=True)
    db_session.add_all([fake_admin, fake_sup])
    db_session.flush()

    u_fake = User(username=f"fake_{tag}", password_hash=get_password_hash("pw1234"), full_name="Fake", role_id=fake_admin.id, warehouse_store_id=store.id)
    db_session.add(u_fake)
    db_session.commit()

    assert _is_admin_or_supervisor(SimpleNamespace(role=fake_admin)) is False
    assert _is_admin_or_supervisor(SimpleNamespace(role=fake_sup)) is False
    assert _is_admin_or_supervisor(SimpleNamespace(role=real_sup)) is True

    client = TestClient(app)
    hdr_fake = _make_auth_header(u_fake)
    try:
        res_ok = client.get("/api/shifts/cash-movements/history?start_date=2026-01-01&end_date=2026-12-31", headers=hdr_fake)
        assert res_ok.status_code == 200, res_ok.text
        res_bad = client.get("/api/shifts/cash-movements/history?start_date=not-a-date", headers=hdr_fake)
        assert res_bad.status_code == 400

        with patch.object(db_session.__class__, "commit", wraps=db_session.__class__.commit) as spy_commit:
            res_shifts = client.get("/api/shifts?limit=10", headers=hdr_fake)
            assert res_shifts.status_code == 200
            assert spy_commit.call_count == 0
    finally:
        db_session.query(User).filter(User.id == u_fake.id).delete()
        db_session.query(Role).filter(Role.id.in_([fake_admin.id, fake_sup.id])).delete()
        db_session.commit()


def test_pos_return_void_multirow_bogo_and_inclusive_tax(db_session):
    """#5 POS return rejects VOID, aggregates duplicate SKU rows, and keeps inclusive PPN accurate with BOGO."""
    store = db_session.query(WarehouseStore).first()
    admin = db_session.query(User).filter(User.username == "admin").first()
    cat = db_session.query(Category).first()
    tag = uuid.uuid4().hex[:6]

    prod = Product(code=f"PR-{tag}", sku=f"SKU-PR-{tag}", barcode=f"BC-{tag}", name=f"BOGO Item {tag}", category_id=cat.id, unit="PCS", buy_price=Decimal("7000.00"), sell_price=Decimal("10000.00"), is_taxable=True, is_active=True)
    db_session.add(prod)
    db_session.flush()
    stock = ProductStock(product_id=prod.id, warehouse_store_id=store.id, rack_shelf_id=None, stock_qty=Decimal("10.000"))
    db_session.add(stock)

    shift = ShiftLog(shift_number=f"SH-RET-{tag}", register_no="POS-R1", store_id=store.id, user_id=admin.id, start_time=datetime.now(), initial_cash_float=Decimal("50000.00"), status=ShiftStatusEnum.OPEN)
    db_session.add(shift)
    db_session.flush()

    trx_void = Transaction(transaction_no=f"TRX-VOID-{tag}", shift_id=shift.id, store_id=store.id, user_id=admin.id, subtotal=Decimal("10000.00"), grand_total=Decimal("10000.00"), payment_method=PaymentMethodEnum.CASH, pay_amount=Decimal("10000.00"), status="VOID")
    trx_bogo = Transaction(
        transaction_no=f"TRX-BOGO-{tag}", shift_id=shift.id, store_id=store.id, user_id=admin.id,
        subtotal=Decimal("20000.00"), discount_promo=Decimal("10000.00"),
        tax=Decimal("2142.86"), dpp=Decimal("17857.14"),
        grand_total=Decimal("11071.43"), payment_method=PaymentMethodEnum.CASH,
        pay_amount=Decimal("11071.43"), status="COMPLETED",
    )
    db_session.add_all([trx_void, trx_bogo])
    db_session.flush()
    # Paid row (1 pc @ 10.000 inclusive PPN 12% = 1071.43 tax) + Reward row (1 pc same product, tax_on_reward 1071.43)
    db_session.add_all([
        TransactionDetail(transaction_id=trx_bogo.id, product_id=prod.id, qty=Decimal("1.000"), sell_price=Decimal("10000.00"), unit_cost=Decimal("7000.00"), discount_amount=Decimal("0.00"), subtotal=Decimal("10000.00"), tax_rate=Decimal("12.00"), tax_base=Decimal("8928.57"), tax_amount=Decimal("1071.43"), is_reward=False),
        TransactionDetail(transaction_id=trx_bogo.id, product_id=prod.id, qty=Decimal("1.000"), sell_price=Decimal("10000.00"), unit_cost=Decimal("7000.00"), discount_amount=Decimal("10000.00"), subtotal=Decimal("0.00"), tax_rate=Decimal("12.00"), tax_base=Decimal("8928.57"), tax_amount=Decimal("1071.43"), is_reward=True),
    ])
    db_session.commit()

    client = TestClient(app)
    hdr = _make_auth_header(admin)
    orig_inc = settings.PRICE_INCLUDES_TAX
    settings.PRICE_INCLUDES_TAX = True
    try:
        res_void = client.post("/api/pos/return", json={
            "transaction_no": trx_void.transaction_no, "shift_id": shift.id, "store_id": store.id,
            "items": [{"product_id": prod.id, "qty": 1}],
        }, headers=hdr)
        assert res_void.status_code == 400

        # Return both paid + reward units across 2 rows of same product_id; refund MUST be 10000 (not double PPN)
        res_ret = client.post("/api/pos/return", json={
            "transaction_no": trx_bogo.transaction_no, "shift_id": shift.id, "store_id": store.id,
            "refund_method": "CASH",
            "items": [{"product_id": prod.id, "qty": 2}],
        }, headers=hdr)
        assert res_ret.status_code == 200, res_ret.text
        assert float(res_ret.json()["return_summary"]["total_refund_amount"]) == pytest.approx(10000.0, abs=0.05)
    finally:
        from app.models import SalesReturnDetail, StockMovement
        settings.PRICE_INCLUDES_TAX = orig_inc
        db_session.rollback()
        db_session.query(JournalEntry).filter(JournalEntry.source_type == JournalSourceTypeEnum.SALES_RETURN).delete()
        sr_ids = [r[0] for r in db_session.query(SalesReturn.id).filter(SalesReturn.transaction_id == trx_bogo.id).all()]
        if sr_ids:
            db_session.query(SalesReturnDetail).filter(SalesReturnDetail.return_id.in_(sr_ids)).delete(synchronize_session=False)
            db_session.query(SalesReturn).filter(SalesReturn.id.in_(sr_ids)).delete(synchronize_session=False)
        db_session.query(StockMovement).filter(StockMovement.product_id == prod.id).delete()
        db_session.query(TransactionDetail).filter(TransactionDetail.transaction_id.in_([trx_void.id, trx_bogo.id])).delete(synchronize_session=False)
        db_session.query(Transaction).filter(Transaction.id.in_([trx_void.id, trx_bogo.id])).delete(synchronize_session=False)
        db_session.query(ShiftLog).filter(ShiftLog.id == shift.id).delete()
        db_session.query(ProductStock).filter(ProductStock.product_id == prod.id).delete()
        db_session.query(Product).filter(Product.id == prod.id).delete()
        db_session.commit()


def test_custom_coa_in_income_statement_and_balanced_sheet(db_session):
    """#6 Custom PENDAPATAN/BEBAN accounts must appear in P&L and keep Balance Sheet balanced."""
    from app.services.journal_service import post_entry
    from app.services.financial_report_service import get_income_statement, get_balance_sheet

    store = db_session.query(WarehouseStore).first()
    admin = db_session.query(User).filter(User.username == "admin").first()
    tag = uuid.uuid4().hex[:4]
    acc_rev = Account(code="4299", name=f"Komisi Custom {tag}", account_type=AccountTypeEnum.PENDAPATAN, normal_balance=NormalBalanceEnum.KREDIT, report_group="Pendapatan Lain")
    acc_exp = Account(code="6199", name=f"Beban Admin Custom {tag}", account_type=AccountTypeEnum.BEBAN, normal_balance=NormalBalanceEnum.DEBIT, report_group="Beban Usaha")
    db_session.add_all([acc_rev, acc_exp])
    db_session.commit()

    ref = f"CUST-COA-{tag}"
    try:
        post_entry(
            db=db_session, store_id=store.id, entry_date=date(2030, 1, 15),
            source_type=JournalSourceTypeEnum.MANUAL_ADJUSTMENT, source_ref=ref,
            description="Custom CoA test", created_by=admin.id,
            lines=[
                {"account_code": "1101", "debit": Decimal("500000.00"), "credit": Decimal("0.00")},
                {"account_code": "6199", "debit": Decimal("100000.00"), "credit": Decimal("0.00")},
                {"account_code": "4299", "debit": Decimal("0.00"), "credit": Decimal("600000.00")},
            ],
        )
        pl = get_income_statement(db_session, date(2030, 1, 1), date(2030, 1, 31), store_id=store.id)
        bs = get_balance_sheet(db_session, date(2030, 1, 31), store_id=store.id)
        assert any(i["code"] == "4299" for i in pl["other_income"]["items"])
        assert any(i["code"] == "6199" for i in pl["operating_expenses"]["items"])
        assert bs["is_balanced"] is True
    finally:
        db_session.query(JournalEntry).filter(JournalEntry.source_ref == ref).delete()
        db_session.query(Account).filter(Account.code.in_(["4299", "6199"])).delete(synchronize_session=False)
        db_session.commit()


def test_tax_recap_excludes_void_and_cancelled_documents(db_session):
    """#12 Tax summary, tax details, and e-Faktur export must skip VOID and CANCELLED docs."""
    store = db_session.query(WarehouseStore).first()
    admin = db_session.query(User).filter(User.username == "admin").first()
    tag = uuid.uuid4().hex[:6]
    d_day = date(2031, 3, 10)
    shift = ShiftLog(shift_number=f"SH-TX-{tag}", register_no="POS-TX", store_id=store.id, user_id=admin.id, start_time=datetime(2031, 3, 10, 8, 0), status=ShiftStatusEnum.OPEN)
    db_session.add(shift)
    db_session.flush()

    t_void = Transaction(transaction_no=f"VOID-{tag}", shift_id=shift.id, store_id=store.id, user_id=admin.id, subtotal=Decimal("100000.00"), dpp=Decimal("100000.00"), tax=Decimal("12000.00"), grand_total=Decimal("112000.00"), payment_method=PaymentMethodEnum.CASH, pay_amount=Decimal("112000.00"), status="VOID", created_at=datetime(2031, 3, 10, 10, 0))
    t_ok = Transaction(transaction_no=f"OK-{tag}", shift_id=shift.id, store_id=store.id, user_id=admin.id, subtotal=Decimal("10000.00"), dpp=Decimal("10000.00"), tax=Decimal("1200.00"), grand_total=Decimal("11200.00"), payment_method=PaymentMethodEnum.CASH, pay_amount=Decimal("11200.00"), status="COMPLETED", created_at=datetime(2031, 3, 10, 11, 0))
    db_session.add_all([t_void, t_ok])
    db_session.flush()

    sr_cancel = SalesReturn(return_no=f"SRC-{tag}", transaction_id=t_ok.id, store_id=store.id, user_id=admin.id, return_date=d_day, total_amount=Decimal("11200.00"), tax_amount=Decimal("1200.00"), status="CANCELLED")
    db_session.add(sr_cancel)
    db_session.commit()

    client = TestClient(app)
    hdr = _make_auth_header(admin)
    try:
        res_sum = client.get("/api/accounting/tax-summary?start_date=2031-03-10&end_date=2031-03-10", headers=hdr)
        assert res_sum.status_code == 200
        assert float(res_sum.json()["ppn_keluaran_bruto"]) == pytest.approx(1200.0, abs=0.01)
        assert float(res_sum.json()["ppn_keluaran_dikembalikan_retur"]) == pytest.approx(0.0, abs=0.01)

        res_det = client.get("/api/accounting/tax-details?start_date=2031-03-10&end_date=2031-03-10", headers=hdr)
        nos = [x["transaction_no"] for x in res_det.json()["output_tax_invoices"]]
        assert t_ok.transaction_no in nos and t_void.transaction_no not in nos
        assert res_det.json()["sales_returns"] == []
    finally:
        db_session.rollback()
        db_session.query(SalesReturn).filter(SalesReturn.id == sr_cancel.id).delete()
        db_session.query(Transaction).filter(Transaction.id.in_([t_void.id, t_ok.id])).delete(synchronize_session=False)
        db_session.query(ShiftLog).filter(ShiftLog.id == shift.id).delete()
        db_session.commit()


def test_bulk_import_negative_and_rbac_cost_and_procurement_gr_return(db_session):
    """#10, #11, #13: Negative import validation, valid cost permission keys, duplicate SKU in GR, non-taxable PurchaseReturn."""
    store = db_session.query(WarehouseStore).first()
    cat = db_session.query(Category).first()
    admin = db_session.query(User).filter(User.username == "admin").first()
    tag = uuid.uuid4().hex[:6]

    role_gr = Role(name=f"RecRole_{tag}", permissions='["purchase_receipt", "master_racks"]', is_manager=False)
    role_cs = Role(name=f"CashRole_{tag}", permissions='["pos"]', is_manager=False)
    supp = Supplier(code=f"SUP-{tag}", name=f"PT PKP {tag}", is_pkp=True)
    db_session.add_all([role_gr, role_cs, supp])
    db_session.flush()

    u_gr = User(username=f"u_gr_{tag}", password_hash=get_password_hash("pw1234"), full_name="GR", role_id=role_gr.id, warehouse_store_id=store.id)
    u_cs = User(username=f"u_cs_{tag}", password_hash=get_password_hash("pw1234"), full_name="CS", role_id=role_cs.id, warehouse_store_id=store.id)
    r1 = RackShelf(warehouse_store_id=store.id, code=f"RK1-{tag}", name=f"Rak 1 {tag}")
    r2 = RackShelf(warehouse_store_id=store.id, code=f"RK2-{tag}", name=f"Rak 2 {tag}")
    p_tax = Product(code=f"PTX-{tag}", sku=f"SKU-PTX-{tag}", barcode=f"BCTX-{tag}", name=f"Kena PPN {tag}", category_id=cat.id, unit="PCS", buy_price=Decimal("10000.00"), sell_price=Decimal("15000.00"), is_taxable=True, rack_id=None, is_active=True)
    p_free = Product(code=f"PFR-{tag}", sku=f"SKU-PFR-{tag}", barcode=f"BCFR-{tag}", name=f"Bebas PPN {tag}", category_id=cat.id, unit="PCS", buy_price=Decimal("10000.00"), sell_price=Decimal("15000.00"), is_taxable=False, is_active=True)
    db_session.add_all([u_gr, u_cs, r1, r2, p_tax, p_free])
    db_session.flush()
    p_tax.rack_id = r1.id
    db_session.add(ProductStock(product_id=p_tax.id, warehouse_store_id=store.id, rack_shelf_id=r1.id, stock_qty=Decimal("10.000")))
    db_session.commit()

    client = TestClient(app)
    hdr_admin = _make_auth_header(admin)
    hdr_gr = _make_auth_header(u_gr)
    hdr_cs = _make_auth_header(u_cs)

    try:
        # #13 Reject negative values cleanly
        res_neg = client.post("/api/products/bulk-import", json={
            "store_id": store.id,
            "items": [{"name": "Bad", "buy_price": -100, "sell_price": 1000}],
        }, headers=hdr_admin)
        assert res_neg.status_code == 200
        assert res_neg.json()["created_count"] == 0 and len(res_neg.json()["errors"]) == 1

        # #10 Valid canonical permission grants buy_price in planogram & product detail; Cashier gets 0
        assert float(client.get(f"/api/products/{p_tax.id}", headers=hdr_gr).json()["buy_price"]) == 10000.0
        assert float(client.get(f"/api/products/{p_tax.id}", headers=hdr_cs).json()["buy_price"]) == 0.0
        plano_gr = client.get(f"/api/stores/racks/{r1.id}/planogram", headers=hdr_gr).json()["products"]
        assert float(plano_gr[0]["buy_price"]) == 10000.0

        # #11 Duplicate product_id across racks in GR keeps per-line buy_price + PurchaseReturn respects is_taxable=False
        res_gr = client.post("/api/procurement/receipts", json={
            "store_id": store.id,
            "supplier_id": supp.id,
            "delivery_note_no": f"SJ-{tag}",
            "tax_percent": 12.0,
            "items": [
                {"product_id": p_tax.id, "rack_shelf_id": r2.id, "received_qty": 2, "buy_price": 11000.0},
                {"product_id": p_tax.id, "rack_shelf_id": r1.id, "received_qty": 3, "buy_price": 9000.0},
                {"product_id": p_free.id, "rack_shelf_id": r1.id, "received_qty": 2, "buy_price": 10000.0},
            ],
        }, headers=hdr_admin)
        assert res_gr.status_code == 200, res_gr.text
        gr_id = res_gr.json()["id"]
        db_session.commit()  # close InnoDB REPEATABLE READ snapshot before reading API-committed rows
        dets = db_session.query(GoodsReceiptDetail).filter(GoodsReceiptDetail.receipt_id == gr_id).all()
        by_rack = {d.rack_shelf_id: float(d.buy_price) for d in dets if d.product_id == p_tax.id}
        assert by_rack[r2.id] == 11000.0 and by_rack[r1.id] == 9000.0

        res_pr = client.post("/api/procurement/returns", json={
            "receipt_id": gr_id,
            "store_id": store.id,
            "supplier_id": supp.id,
            "reason": "Rusak",
            "items": [
                {"product_id": p_tax.id, "rack_shelf_id": r1.id, "return_qty": 1, "buy_price": 10000.0},
                {"product_id": p_free.id, "rack_shelf_id": r1.id, "return_qty": 1, "buy_price": 10000.0},
            ],
        }, headers=hdr_admin)
        assert res_pr.status_code == 200, res_pr.text
        db_session.commit()
        pr_row = db_session.query(PurchaseReturn).filter(PurchaseReturn.id == res_pr.json()["id"]).first()
        # Only p_tax is taxable: 12% * 10000 = 1200 (not 2400)
        assert float(pr_row.tax_amount) == pytest.approx(1200.0, abs=0.01)
    finally:
        from app.models import PurchaseReturnDetail, StockMovement, AccountsPayable, DailyStockBalance, ProductAvgCost
        db_session.rollback()
        db_session.query(JournalEntry).filter(JournalEntry.source_type.in_([JournalSourceTypeEnum.PURCHASE_RECEIPT, JournalSourceTypeEnum.PURCHASE_RETURN])).delete(synchronize_session=False)
        pr_ids = [r[0] for r in db_session.query(PurchaseReturn.id).filter(PurchaseReturn.supplier_id == supp.id).all()]
        if pr_ids:
            db_session.query(PurchaseReturnDetail).filter(PurchaseReturnDetail.return_id.in_(pr_ids)).delete(synchronize_session=False)
            db_session.query(PurchaseReturn).filter(PurchaseReturn.id.in_(pr_ids)).delete(synchronize_session=False)
        db_session.query(AccountsPayable).filter(AccountsPayable.supplier_id == supp.id).delete()
        db_session.query(DailyStockBalance).filter(DailyStockBalance.product_id.in_([p_tax.id, p_free.id])).delete(synchronize_session=False)
        db_session.query(ProductAvgCost).filter(ProductAvgCost.product_id.in_([p_tax.id, p_free.id])).delete(synchronize_session=False)
        db_session.query(StockMovement).filter(StockMovement.product_id.in_([p_tax.id, p_free.id])).delete(synchronize_session=False)
        db_session.query(GoodsReceiptDetail).filter(GoodsReceiptDetail.product_id.in_([p_tax.id, p_free.id])).delete(synchronize_session=False)
        db_session.query(GoodsReceipt).filter(GoodsReceipt.supplier_id == supp.id).delete()
        db_session.query(ProductStock).filter(ProductStock.product_id.in_([p_tax.id, p_free.id])).delete(synchronize_session=False)
        db_session.query(Product).filter(Product.id.in_([p_tax.id, p_free.id])).delete(synchronize_session=False)
        db_session.query(RackShelf).filter(RackShelf.id.in_([r1.id, r2.id])).delete(synchronize_session=False)
        db_session.query(Supplier).filter(Supplier.id == supp.id).delete()
        db_session.query(User).filter(User.id.in_([u_gr.id, u_cs.id])).delete(synchronize_session=False)
        db_session.query(Role).filter(Role.id.in_([role_gr.id, role_cs.id])).delete(synchronize_session=False)
        db_session.commit()


def test_leave_cancel_preserves_existing_schedule_and_expiring_batches_no_cartesian(db_session):
    """#14 & #15: Cancelling leave preserves manual shift roster; expiring batches avoid Cartesian & int truncation."""
    from app.routers.attendance_router import _sync_approved_leave, _revert_approved_leave_sync

    store = db_session.query(WarehouseStore).first()
    admin = db_session.query(User).filter(User.username == "admin").first()
    cat = db_session.query(Category).first()
    tag = uuid.uuid4().hex[:6]

    role_s = Role(name=f"Emp_{tag}", permissions='["hr_leave_request"]', is_manager=False)
    supp = Supplier(code=f"SUP-E-{tag}", name=f"Supp {tag}")
    db_session.add_all([role_s, supp])
    db_session.flush()
    u = User(username=f"emp_{tag}", password_hash="x", full_name="E", role_id=role_s.id, warehouse_store_id=store.id)
    r1 = RackShelf(warehouse_store_id=store.id, code=f"ER1-{tag}", name="ER1")
    r2 = RackShelf(warehouse_store_id=store.id, code=f"ER2-{tag}", name="ER2")
    prod = Product(code=f"EXP-{tag}", sku=f"SKU-EXP-{tag}", barcode=f"BCE-{tag}", name=f"Perishable {tag}", category_id=cat.id, unit="KG", buy_price=Decimal("2000.00"), sell_price=Decimal("4000.00"), is_active=True)
    db_session.add_all([u, r1, r2, prod])
    db_session.flush()

    sch_day = date(2028, 9, 5)
    orig_sch = EmployeeSchedule(store_id=store.id, user_id=u.id, schedule_date=sch_day, shift_name="Shift 1 Pagi", start_time="06:00:00", end_time="14:00:00", grace_period_minutes=5, notes="Roster Tetap")
    lv = EmployeeLeave(store_id=store.id, user_id=u.id, leave_type=LeaveTypeEnum.ANNUAL_LEAVE, start_date=sch_day, end_date=sch_day, total_days=1, reason="Libur", status=RequestStatusEnum.APPROVED)
    db_session.add_all([orig_sch, lv])
    db_session.flush()

    _sync_approved_leave(db_session, lv)
    db_session.flush()
    assert orig_sch.leave_id == lv.id and orig_sch.shift_name == "Shift 1 Pagi"
    _revert_approved_leave_sync(db_session, lv)
    db_session.commit()
    db_session.expire_all()
    restored = db_session.query(EmployeeSchedule).filter(EmployeeSchedule.id == orig_sch.id).first()
    assert restored is not None and restored.leave_id is None and restored.shift_name == "Shift 1 Pagi"

    gr = GoodsReceipt(receipt_no=f"GR-E-{tag}", store_id=store.id, supplier_id=supp.id, user_id=admin.id, receipt_date=date.today(), total_amount=Decimal("2000.00"))
    db_session.add(gr)
    db_session.flush()
    grd = GoodsReceiptDetail(receipt_id=gr.id, product_id=prod.id, received_qty=Decimal("1.500"), buy_price=Decimal("2000.00"), subtotal=Decimal("3000.00"), batch_no=f"B-{tag}", expiry_date=date.today() + timedelta(days=5))
    db_session.add_all([
        grd,
        ProductStock(product_id=prod.id, warehouse_store_id=store.id, rack_shelf_id=r1.id, stock_qty=Decimal("1.000")),
        ProductStock(product_id=prod.id, warehouse_store_id=store.id, rack_shelf_id=r2.id, stock_qty=Decimal("0.500")),
    ])
    db_session.commit()

    client = TestClient(app)
    hdr = _make_auth_header(admin)
    try:
        res = client.get(f"/api/dashboard/analytics/expiring-batches?store_id={store.id}&days_threshold=30", headers=hdr)
        assert res.status_code == 200, res.text
        matches = [it for it in res.json()["items"] if it["product_id"] == prod.id]
        assert len(matches) == 1
        assert matches[0]["stock_qty"] == pytest.approx(1.5, abs=0.001)
    finally:
        db_session.rollback()
        db_session.query(EmployeeSchedule).filter(EmployeeSchedule.user_id == u.id).delete()
        db_session.query(EmployeeLeave).filter(EmployeeLeave.id == lv.id).delete()
        db_session.query(GoodsReceiptDetail).filter(GoodsReceiptDetail.id == grd.id).delete()
        db_session.query(GoodsReceipt).filter(GoodsReceipt.id == gr.id).delete()
        db_session.query(ProductStock).filter(ProductStock.product_id == prod.id).delete()
        db_session.query(Product).filter(Product.id == prod.id).delete()
        db_session.query(RackShelf).filter(RackShelf.id.in_([r1.id, r2.id])).delete(synchronize_session=False)
        db_session.query(Supplier).filter(Supplier.id == supp.id).delete()
        db_session.query(User).filter(User.id == u.id).delete()
        db_session.query(Role).filter(Role.id == role_s.id).delete()
        db_session.commit()


def test_desktop_security_export_telegram_xss_member_and_landing(tmp_path):
    """#4 desktop, #8, #9, #17, #18, #20: Desktop fixes verification."""
    from desktop import config as d_cfg, export_helper, telegram_notifier, thermal_printer
    from desktop.receipt_formatter import generate_receipt_string
    from desktop.views.pos_view import POSView
    from desktop.main_window import MainWindow

    # #17 Excel formula injection sanitization
    xl = tmp_path / "safe.xlsx"
    export_helper.export_treeview_to_excel(
        filepath=str(xl), headers=["Nama", "Qty"], rows=[["=CMD|' /C calc'!A0", 5]], title="Test"
    )
    wb = openpyxl.load_workbook(xl)
    assert wb.active.cell(row=4, column=1).value.startswith("'=")

    # #17 HTML title XSS escaping
    with patch.object(thermal_printer, "get_receipts_dir", return_value=str(tmp_path)), \
         patch.object(thermal_printer, "get_installed_windows_printers", return_value=[]), \
         patch.object(thermal_printer, "get_default_windows_printer", return_value=None), \
         patch.object(thermal_printer, "client_config", {"store_name": "</title><script>alert(1)</script>"}), \
         patch("webbrowser.open"):
        ok, msg = thermal_printer.print_barcode_labels_to_printer([{"name": "Item", "barcode": "123", "sell_price": 1000}], mode="A4 Sheet")
    assert ok is True, msg
    html_files = list(tmp_path.glob("barcodes_a4_*.html"))
    assert html_files, f"Expected HTML in tmp_path, got msg={msg}"
    html_text = html_files[0].read_text(encoding="utf-8")
    assert "</title><script>" not in html_text.lower()
    assert html.escape("</title><script>alert(1)</script>".upper()) in html_text

    # #17 Telegram category opt-out respected even if is_developer=True + uses active token
    with patch.object(telegram_notifier, "get_active_bot_token", return_value="TOK-ACT"), \
         patch.object(telegram_notifier, "get_telegram_recipients", return_value=[{"chat_id": "123456", "is_active": True, "notify_sales": False, "is_developer": True}]), \
         patch.object(telegram_notifier, "send_telegram_msg") as mock_send, \
         patch("threading.Thread", side_effect=lambda target, daemon=True: SimpleNamespace(start=target)):
        telegram_notifier.send_telegram_broadcast("msg", filter_category="notify_sales")
        assert mock_send.call_count == 0

    # #8 POS _push_pending resets selected_customer & badge
    lbl = MagicMock()
    lbl.winfo_exists.return_value = True
    fake_pos = SimpleNamespace(
        selected_customer={"id": 9, "name": "Budi", "tier": "GOLD"},
        ent_customer=MagicMock(),
        lbl_cust_badge=lbl,
        cart=[{"product_id": 1, "qty": 1, "sell_price": 1000}],
        pending_sales=[],
        main_app=SimpleNamespace(active_shift={"id": 1}),
        btn_pending=MagicMock(),
        lbl_catalog_status=MagicMock(),
        _persist_pending=lambda: None,
        _recalculate_promos=lambda: None,
        render_cart=lambda: None,
        _refresh_point_payment_ui=lambda: None,
        focus_scanner=lambda: None,
    )
    POSView._push_pending(fake_pos)
    assert fake_pos.selected_customer is None
    assert lbl.configure.called

    # #9 desktop/config.py fallback discounts & #20 receipt wrapper without Jinja
    assert d_cfg.CUSTOMER_TIER_DISCOUNTS["GOLD"] == 5.0
    txt = generate_receipt_string({"store_name": "TOKO", "transaction_no": "T-1", "items": [{"name": "A", "qty": 1, "sell_price": 1000, "subtotal": 1000}], "subtotal": 1000, "grand_total": 1000}, paper_size="58mm", max_width=32)
    assert "T-1" in txt

    # #4 & #18 MainWindow: FakeAdmin denied, _open_default_home_view picks first allowed tab
    fake_mw = SimpleNamespace(
        current_user={"username": "u", "role": "Kasir Admin", "permissions": ["master_products"]},
        active_view_key=None,
        home_canvas=MagicMock(winfo_exists=lambda: True),
        content_topbar=MagicMock(winfo_exists=lambda: True),
        has_permission=lambda keys: MainWindow.has_permission(fake_mw, keys),
        switch_to_tab=MagicMock(),
    )
    assert fake_mw.has_permission("dashboard_analytics") is False
    MainWindow._open_default_home_view(fake_mw)
    fake_mw.switch_to_tab.assert_called_once_with("master_products")

    # #18 _warmup_priority_views checks get_tab_permissions(key), not raw tab key
    seen_warmup = []
    warm_mw = SimpleNamespace(
        current_user={"username": "u", "role": "Warehouse", "permissions": ["inventory_opname"]},
        winfo_exists=lambda: True,
        views=MagicMock(is_instantiated=lambda k: False, __getitem__=lambda _, k: seen_warmup.append(k)),
        has_permission=lambda keys: MainWindow.has_permission(warm_mw, keys),
        after=lambda _ms, fn: fn(),
        after_idle=lambda fn: fn(),
    )
    MainWindow._warmup_priority_views(warm_mw)
    assert seen_warmup == ["inventory"]
