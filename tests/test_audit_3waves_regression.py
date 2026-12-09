"""
Regression tests untuk perbaikan temuan audit Gelombang 1-3 (#5, #6, #8, #10, #14, #17, A11Y).
"""
import uuid
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from app.database import SessionLocal
from app.models import (
    Account,
    AccountTypeEnum,
    JournalEntry,
    JournalEntryStatusEnum,
    JournalLine,
    JournalSourceTypeEnum,
    NormalBalanceEnum,
    PaymentMethodEnum,
    Product,
    ProductAvgCost,
    ProductStock,
    Role,
    SalesReturn,
    SalesReturnDetail,
    ShiftLog,
    ShiftStatusEnum,
    Transaction,
    TransactionDetail,
    User,
    WarehouseStore,
)
from app.services.account_seed import seed_default_chart_of_accounts
from app.services.financial_report_service import get_balance_sheet, get_equity_statement
from app.services.journal_service import inclusive_aware_line_gross_expr, post_from_sales_return
from app.services.moving_average_service import receive_cost, relieve_cost
from app.utils.timezone import get_now_wib_naive


def _new_store_user_product(db, tag: str, sell_price="10000.00", is_taxable=True):
    store = WarehouseStore(code=f"ST3W-{tag}", name=f"Toko 3W {tag}", is_active=True)
    db.add(store)
    db.flush()

    role = db.query(Role).filter(Role.name == "Admin").first()
    if not role:
        role = Role(name=f"Adm3W_{tag}", permissions='["*"]')
        db.add(role)
        db.flush()

    user = User(
        username=f"u3w_{tag}",
        password_hash="x",
        full_name=f"User 3W {tag}",
        role_id=role.id,
        warehouse_store_id=store.id,
        is_active=True,
        must_change_password=False,
    )
    db.add(user)
    db.flush()

    prod = Product(
        barcode=f"B3W{tag}",
        sku=f"S3W{tag}",
        name=f"Produk 3W {tag}",
        buy_price=Decimal("5000.00"),
        sell_price=Decimal(sell_price),
        is_taxable=is_taxable,
        is_active=True,
    )
    db.add(prod)
    db.flush()
    db.add(ProductStock(product_id=prod.id, warehouse_store_id=store.id, stock_qty=Decimal("50.000")))
    shift = ShiftLog(
        shift_number="1",
        register_no=f"REG3W-{tag}",
        store_id=store.id,
        user_id=user.id,
        start_time=get_now_wib_naive(),
        status=ShiftStatusEnum.CLOSED,
        initial_cash_float=Decimal("100000.00"),
    )
    db.add(shift)
    db.flush()
    return store, user, prod, shift


def test_split_sales_return_journal_uses_persisted_ar_refund_amount():
    """#5: Retur penjualan SPLIT CASH+CREDIT membukukan pengurang piutang (1103) & kas (1101) secara seimbang."""
    db = SessionLocal()
    tag = uuid.uuid4().hex[:6].upper()
    try:
        seed_default_chart_of_accounts(db)
        store, user, prod, shift = _new_store_user_product(db, tag, sell_price="11200.00", is_taxable=False)
        now = get_now_wib_naive()
        trx = Transaction(
            transaction_no=f"TRX-SPL-{tag}",
            store_id=store.id,
            user_id=user.id,
            shift_id=shift.id,
            created_at=now,
            subtotal=Decimal("11200.00"),
            discount_promo=Decimal("0.00"),
            tax=Decimal("0.00"),
            dpp=Decimal("11200.00"),
            grand_total=Decimal("11200.00"),
            payment_method=PaymentMethodEnum.SPLIT,
            pay_amount=Decimal("11200.00"),
            change_amount=Decimal("0.00"),
            status="COMPLETED",
        )
        db.add(trx)
        db.flush()

        sr = SalesReturn(
            return_no=f"RET-SPL-{tag}",
            transaction_id=trx.id,
            store_id=store.id,
            user_id=user.id,
            return_date=now.date(),
            total_amount=Decimal("11200.00"),
            point_refund_amount=Decimal("0.00"),
            ar_refund_amount=Decimal("4200.00"),
            refund_method="CASH",
            status="COMPLETED",
            created_at=now,
        )
        db.add(sr)
        db.flush()
        db.add(SalesReturnDetail(
            return_id=sr.id,
            product_id=prod.id,
            return_qty=1.0,
            sell_price=Decimal("11200.00"),
            unit_cost=Decimal("5000.00"),
            tax_base=Decimal("11200.00"),
            tax_amount=Decimal("0.00"),
            subtotal=Decimal("11200.00"),
        ))
        db.flush()

        je = post_from_sales_return(db=db, sr=sr, user_id=user.id)
        db.flush()

        tot_deb = sum(Decimal(str(l.debit)) for l in je.lines)
        tot_cred = sum(Decimal(str(l.credit)) for l in je.lines)
        assert tot_deb == tot_cred

        credits_by_code = {l.account.code: Decimal(str(l.credit)) for l in je.lines if Decimal(str(l.credit)) > 0}
        assert credits_by_code.get("1201") == Decimal("4200.00")
        assert credits_by_code.get("1101") == Decimal("7000.00")
    finally:
        db.rollback()
        db.close()


def test_discounted_tax_inclusive_return_gl_balances_and_gross_expr_no_double_ppn():
    """#6: Retur barang BKP dengan diskon besar tidak membuat debit < 0 di GL & gross expr tidak menggandakan PPN."""
    db = SessionLocal()
    tag = uuid.uuid4().hex[:6].upper()
    try:
        seed_default_chart_of_accounts(db)
        store, user, prod, shift = _new_store_user_product(db, tag, sell_price="10000.00", is_taxable=True)
        now = get_now_wib_naive()
        trx = Transaction(
            transaction_no=f"TRX-PPN-{tag}",
            store_id=store.id,
            user_id=user.id,
            shift_id=shift.id,
            created_at=now,
            subtotal=Decimal("10000.00"),
            discount_promo=Decimal("5000.00"),
            tax=Decimal("535.71"),
            dpp=Decimal("4464.29"),
            grand_total=Decimal("5000.00"),
            payment_method=PaymentMethodEnum.CASH,
            pay_amount=Decimal("5000.00"),
            change_amount=Decimal("0.00"),
            status="COMPLETED",
        )
        db.add(trx)
        db.flush()

        # Kasus lama: subtotal inklusif = 5000, sementara tax_base + tax_amount = 5000 -> expr harus tetap 5000 (bukan +tax)
        td = TransactionDetail(
            transaction_id=trx.id,
            product_id=prod.id,
            qty=1.0,
            sell_price=Decimal("10000.00"),
            discount_amount=Decimal("5000.00"),
            tax_base=Decimal("4464.29"),
            tax_amount=Decimal("535.71"),
            subtotal=Decimal("5000.00"),
            unit_cost=Decimal("5000.00"),
            is_taxable=True,
        )
        db.add(td)
        db.flush()

        expr_val = db.query(inclusive_aware_line_gross_expr(TransactionDetail)).filter(TransactionDetail.id == td.id).scalar()
        assert Decimal(str(expr_val)).quantize(Decimal("0.01")) == Decimal("5000.00")

        # Retur bernilai refund kecil (Rp 1.000) dengan tax_amount tersimpan besar (Rp 1.071,43): GL tidak boleh negatif/imbalanced
        sr = SalesReturn(
            return_no=f"RET-PPN-{tag}",
            transaction_id=trx.id,
            store_id=store.id,
            user_id=user.id,
            return_date=now.date(),
            total_amount=Decimal("1000.00"),
            point_refund_amount=Decimal("0.00"),
            ar_refund_amount=Decimal("0.00"),
            refund_method="CASH",
            status="COMPLETED",
            created_at=now,
        )
        db.add(sr)
        db.flush()
        db.add(SalesReturnDetail(
            return_id=sr.id,
            product_id=prod.id,
            return_qty=1.0,
            sell_price=Decimal("1000.00"),
            unit_cost=Decimal("5000.00"),
            tax_base=Decimal("892.86"),
            tax_amount=Decimal("1071.43"),
            subtotal=Decimal("1000.00"),
        ))
        db.flush()

        je = post_from_sales_return(db=db, sr=sr, user_id=user.id)
        db.flush()
        tot_deb = sum(Decimal(str(l.debit)) for l in je.lines)
        tot_cred = sum(Decimal(str(l.credit)) for l in je.lines)
        assert tot_deb == tot_cred
        assert all(Decimal(str(l.debit)) >= Decimal("0.00") and Decimal(str(l.credit)) >= Decimal("0.00") for l in je.lines)
    finally:
        db.rollback()
        db.close()


def test_equity_statement_opening_balance_contra_equity_matches_balance_sheet():
    """#8: Saldo awal akun kontra-ekuitas (3401 Prive DEBIT) tidak membalik tanda pada Laporan Perubahan Ekuitas."""
    db = SessionLocal()
    tag = uuid.uuid4().hex[:6].upper()
    try:
        seed_default_chart_of_accounts(db)
        store, user, _, _ = _new_store_user_product(db, tag)

        acc_kas = db.query(Account).filter(Account.code == "1101").first()
        acc_modal = db.query(Account).filter(Account.code == "3101").first()
        acc_prive = db.query(Account).filter(Account.code == "3401").first()
        assert acc_kas is not None and acc_modal is not None and acc_prive is not None

        yr = 2095
        je = JournalEntry(
            entry_no=f"OB-EQ-{tag}",
            store_id=store.id,
            entry_date=date(yr, 1, 1),
            period_year=yr,
            period_month=1,
            source_type=JournalSourceTypeEnum.OPENING_BALANCE,
            source_ref=f"OB-{tag}",
            description="Saldo Awal Modal & Prive",
            total_debit=Decimal("10000000.00"),
            total_credit=Decimal("10000000.00"),
            status=JournalEntryStatusEnum.POSTED,
            created_by=user.id,
        )
        db.add(je)
        db.flush()
        db.add_all([
            JournalLine(journal_entry_id=je.id, store_id=store.id, account_id=acc_kas.id, debit=Decimal("8500000.00"), credit=Decimal("0.00")),
            JournalLine(journal_entry_id=je.id, store_id=store.id, account_id=acc_modal.id, debit=Decimal("0.00"), credit=Decimal("10000000.00")),
            JournalLine(journal_entry_id=je.id, store_id=store.id, account_id=acc_prive.id, debit=Decimal("1500000.00"), credit=Decimal("0.00")),
        ])
        db.flush()

        eq = get_equity_statement(db=db, year=yr, store_id=store.id, consolidated=False, as_of_date=date(yr, 12, 31))
        bs = get_balance_sheet(db=db, as_of_date=date(yr, 12, 31), store_id=store.id, consolidated=False)
        assert eq["beginning_equity"] == Decimal("8500000.00")
        assert eq["withdrawals"] == Decimal("0.00")
        assert eq["ending_equity"] == bs["equity"]["total_equity"] == Decimal("8500000.00")
    finally:
        db.rollback()
        db.close()


def test_moving_average_no_qty_drift_after_negative_stock():
    """#14: receive_cost setelah stok negatif menjaga qty_on_hand persis sama dengan total fisik sesungguhnya."""
    db = SessionLocal()
    tag = uuid.uuid4().hex[:6].upper()
    try:
        store, _, prod, _ = _new_store_user_product(db, tag, sell_price="10000.00")
        pac = ProductAvgCost(
            store_id=store.id,
            product_id=prod.id,
            qty_on_hand=Decimal("0.000"),
            avg_cost=Decimal("5000.0000"),
            total_value=Decimal("0.00"),
            updated_at=get_now_wib_naive(),
        )
        db.add(pac)
        db.flush()

        relieve_cost(db, store.id, prod.id, 3)  # qty_on_hand -> -3
        receive_cost(db, store.id, prod.id, 10, 6000)  # net harus +7, BUKAN +10
        db.flush()

        pac_refreshed = db.query(ProductAvgCost).filter(ProductAvgCost.id == pac.id).first()
        assert Decimal(str(pac_refreshed.qty_on_hand)) == Decimal("7.000")
        assert Decimal(str(pac_refreshed.avg_cost)) == Decimal("6000.0000")
        assert Decimal(str(pac_refreshed.total_value)) == Decimal("42000.00")
    finally:
        db.rollback()
        db.close()


def test_excel_title_sanitization_and_receipt_formatter_null_safety(tmp_path):
    """#10: Nama sheet Excel mensterilkan karakter terlarang & format_x/z_report tahan field None."""
    import openpyxl
    from desktop.export_helper import export_treeview_to_excel
    from desktop.receipt_formatter import ReceiptFormatter

    out_xlsx = tmp_path / "safe_title.xlsx"
    export_treeview_to_excel(
        tree=None,
        filepath=str(out_xlsx),
        title="Laporan / Stok : [Test]*?",
        headers=["Kode", "Nama"],
        rows=[["P01", "Produk A"]],
    )
    wb = openpyxl.load_workbook(out_xlsx)
    assert "/" not in wb.sheetnames[0] and ":" not in wb.sheetnames[0]

    x_txt = ReceiptFormatter.format_x_report({
        "shift_number": "1",
        "register_no": "POS-01",
        "cashier_name": "Kasir",
        "opening_cash": None,
        "total_sales_gross": None,
        "total_cogs": None,
        "gross_margin": None,
        "gross_margin_pct": None,
        "expected_cash_in_drawer": None,
    })
    assert "X-REPORT" in x_txt and "Total HPP Modal" not in x_txt

    z_txt = ReceiptFormatter.format_z_report({
        "closing_no": "EOD-1",
        "total_sales": None,
        "total_cogs": None,
        "net_margin": None,
    })
    assert "Z-REPORT" in z_txt


def test_scan_sql_dump_safety_allows_data_in_insert_literals_and_blocks_ddl(tmp_path):
    """#17: _scan_sql_dump_safety mengizinkan frasa 'Gagal load data' di string INSERT tapi tetap menolak DDL berbahaya."""
    from tools.backup_db import _scan_sql_dump_safety

    safe_dump = tmp_path / "safe_insert.sql"
    safe_dump.write_text(
        "-- MySQL dump\nINSERT INTO audit_logs (msg) VALUES ('Status: Gagal load data barang di kasir');\n",
        encoding="utf-8",
    )
    _scan_sql_dump_safety(str(safe_dump))

    bad_dump = tmp_path / "bad_ddl.sql"
    bad_dump.write_text("-- MySQL dump\nINSERT INTO t VALUES (1);\nLOAD DATA INFILE '/etc/passwd' INTO TABLE users;\n", encoding="utf-8")
    with pytest.raises(ValueError, match="DITOLAK"):
        _scan_sql_dump_safety(str(bad_dump))


def test_accessibility_critical_fixes_in_views_and_templates():
    """A11Y-C1..C6: Tidak ada COLOR_CYAN pada BG_MODAL_HEADER, compact pagination punya simbol, dan mobile opname aksesibel."""
    import tkinter as tk
    from desktop.views.pagination_helper import TablePaginator

    a11y_header_files = [
        "desktop/views/accounting_shared_view.py",
        "desktop/views/inventory_view.py",
        "desktop/views/report_purchase_bpb_view.py",
        "desktop/views/report_purchase_return_view.py",
        "desktop/views/report_sales_return_view.py",
        "desktop/views/report_sales_view.py",
        "desktop/views/report_tax_recap_view.py",
    ]
    for rel in a11y_header_files:
        for idx, line in enumerate(Path(rel).read_text(encoding="utf-8").splitlines(), start=1):
            if "BG_MODAL_HEADER" in line:
                assert "COLOR_CYAN" not in line, f"{rel}:{idx} masih memakai COLOR_CYAN di atas BG_MODAL_HEADER"

    for tpl in ("app/templates/mobile_opname.html", "app/templates/mobile_asset_opname.html"):
        html = Path(tpl).read_text(encoding="utf-8")
        assert 'role="status"' in html and 'aria-live="polite"' in html
        assert "aria-label=" in html
        assert "document.createElement('button')" in html

    try:
        root = tk.Tk()
        root.withdraw()
    except tk.TclError:
        pytest.skip("Display Tk tidak tersedia")
    try:
        pag = TablePaginator(root, lambda _p: None, compact=True)
        assert pag.btn_first.cget("text") == "«"
        assert pag.btn_last.cget("text") == "»"
    finally:
        root.destroy()


def test_sec_h1_h2_efaktur_member_return_and_prod_backup_retention(tmp_path, monkeypatch):
    """SEC-H1/H2, #2 (e-Faktur member return), & #3 (prod verify skip + failed backup retention)."""
    import json
    from fastapi.testclient import TestClient
    from app.auth import create_access_token, get_password_hash
    from app.models import Customer
    from main import app
    from tools import backup_db

    db = SessionLocal()
    tag = uuid.uuid4().hex[:6].upper()
    try:
        store, _, prod, _ = _new_store_user_product(db, tag, sell_price="11200.00", is_taxable=True)
        role_cash = Role(name=f"Cash3W_{tag}", permissions=json.dumps(["pos", "shift_open", "shift_close", "dashboard_analytics"]))
        role_adm = db.query(Role).filter(Role.name == "Admin").first()
        db.add(role_cash)
        db.flush()

        u_must = User(
            username=f"must_{tag}",
            password_hash=get_password_hash("OldPass123!"),
            full_name="Must Change",
            role_id=role_cash.id,
            warehouse_store_id=store.id,
            is_active=True,
            must_change_password=True,
        )
        u_cash = User(
            username=f"cash_{tag}",
            password_hash=get_password_hash("CashPass123!"),
            full_name="Kasir Biasa",
            role_id=role_cash.id,
            warehouse_store_id=store.id,
            is_active=True,
            must_change_password=False,
        )
        u_adm = User(
            username=f"adm_{tag}",
            password_hash=get_password_hash("AdmPass123!"),
            full_name="Admin 3W",
            role_id=role_adm.id,
            warehouse_store_id=None,
            is_active=True,
            must_change_password=False,
        )
        cust = Customer(
            code=f"CUST3W-{tag}",
            name="Member Pajak",
            phone=f"0812{uuid.uuid4().hex[:6]}",
            id_card_number="3201010101900001",
        )
        db.add_all([u_must, u_cash, u_adm, cust])
        db.flush()

        now = get_now_wib_naive()
        shift = ShiftLog(
            shift_number="1",
            register_no=f"POS-{tag}",
            store_id=store.id,
            user_id=u_cash.id,
            start_time=now,
            status=ShiftStatusEnum.OPEN,
            initial_cash_float=Decimal("100000.00"),
        )
        db.add(shift)
        db.flush()

        trx = Transaction(
            transaction_no=f"TRX-EFK-{tag}",
            store_id=store.id,
            user_id=u_cash.id,
            shift_id=shift.id,
            customer_id=cust.id,
            created_at=now,
            subtotal=Decimal("11200.00"),
            discount_promo=Decimal("0.00"),
            tax=Decimal("1200.00"),
            dpp=Decimal("10000.00"),
            grand_total=Decimal("11200.00"),
            payment_method=PaymentMethodEnum.CASH,
            pay_amount=Decimal("11200.00"),
            change_amount=Decimal("0.00"),
            status="COMPLETED",
        )
        db.add(trx)
        db.flush()
        sr = SalesReturn(
            return_no=f"RET-EFK-{tag}",
            transaction_id=trx.id,
            store_id=store.id,
            user_id=u_cash.id,
            customer_id=cust.id,
            return_date=now.date(),
            total_amount=Decimal("11200.00"),
            tax_amount=Decimal("1200.00"),
            refund_method="CASH",
            status="COMPLETED",
            created_at=now,
        )
        db.add(sr)
        db.flush()
        db.add(SalesReturnDetail(
            return_id=sr.id,
            product_id=prod.id,
            return_qty=1.0,
            sell_price=Decimal("11200.00"),
            unit_cost=Decimal("5000.00"),
            tax_base=Decimal("10000.00"),
            tax_amount=Decimal("1200.00"),
            subtotal=Decimal("11200.00"),
        ))
        db.commit()

        client = TestClient(app)
        hdr_must = {"Authorization": f"Bearer {create_access_token({'sub': u_must.username, 'v': 1})}"}
        hdr_cash = {"Authorization": f"Bearer {create_access_token({'sub': u_cash.username, 'v': 1})}"}
        hdr_adm = {"Authorization": f"Bearer {create_access_token({'sub': u_adm.username, 'v': 1})}"}

        # SEC-H1: must_change_password=True diblokir di endpoint bisnis, tapi boleh /me
        assert client.get("/api/products", headers=hdr_must).status_code == 403
        assert client.get("/api/auth/me", headers=hdr_must).status_code == 200

        # SEC-H2: kasir ditolak akses cashier-audit, buy_price disamarkan di pull-delta, total_cogs None di x-report
        assert client.get("/api/dashboard/analytics/cashier-audit", headers=hdr_cash).status_code == 403
        r_delta = client.get("/api/sync/pull-delta", headers=hdr_cash)
        assert r_delta.status_code == 200
        matched_prod = next(p for p in r_delta.json()["delta"]["products"] if p["id"] == prod.id)
        assert float(matched_prod["buy_price"]) == 0.0
        r_x = client.get(f"/api/shifts/{shift.id}/x-report", headers=hdr_cash)
        assert r_x.status_code == 200
        assert r_x.json()["total_cogs"] is None

        # #2: e-Faktur CSV retur dengan retur member kena pajak tidak crash AttributeError('npwp')
        d_str = now.strftime("%Y-%m-%d")
        r_efk = client.get(f"/api/accounting/efaktur/export-csv?doc_type=retur&format=csv&start_date={d_str}&end_date={d_str}&store_id={store.id}", headers=hdr_adm)
        assert r_efk.status_code == 200, r_efk.text
        assert "3201010101900001" in r_efk.text

        # #3: verify_restore_isolated di APP_ENV=production skip tanpa hapus dump, & run_full_backup tak jalankan retensi saat gagal
        monkeypatch.setenv("APP_ENV", "production")
        dump_p = tmp_path / "prod.sql"
        dump_p.write_text("-- MySQL dump\nCREATE TABLE a(id INT);\n", encoding="utf-8")
        ver = backup_db.verify_restore_isolated(str(dump_p), {}, str(tmp_path / "dummy.cnf"))
        assert ver["status"] == "SKIPPED_PRODUCTION"
        assert dump_p.exists()

        retention_calls = []
        monkeypatch.setattr(backup_db, "run_enterprise_backup", lambda **kw: (_ for _ in ()).throw(RuntimeError("mysqldump fail")))
        monkeypatch.setattr(backup_db, "run_sqlite_backup", lambda **kw: (_ for _ in ()).throw(RuntimeError("sqlite fail")))
        monkeypatch.setattr(backup_db, "apply_retention_policy", lambda **kw: retention_calls.append(kw))
        res_fail = backup_db.run_full_backup(
            output_dir=str(tmp_path),
            backup_mysql=True,
            backup_sqlite=True,
            retention_days=7,
            retention_max_files=3,
        )
        assert res_fail["status"] == "FAILED"
        assert retention_calls == []
    finally:
        try:
            db.rollback()
            sh = db.query(ShiftLog).filter(ShiftLog.register_no == f"POS-{tag}").first()
            if sh:
                sh.status = ShiftStatusEnum.CLOSED
                db.commit()
        except Exception:
            pass
        db.close()
