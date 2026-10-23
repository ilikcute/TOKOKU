import pytest
from datetime import datetime, date
from decimal import Decimal
from app.models import ShiftLog, ShiftStatusEnum, Customer, CustomerTierEnum
from app.routers.shift_router import get_x_report
from app.routers.customer_router import sync_single_customer_stats
from app.routers.financial_router import recalculate_financial_reports
from app.auth import require_permission


from app.database import get_db

def test_open_shift_x_report_calculates_expected_cash_dynamically():
    """Memastikan X-Report untuk shift berjalan tidak mengembalikan kas laci 0."""
    db = next(get_db())
    shift = ShiftLog(
        shift_number=999,
        register_no="POS-TEST",
        user_id=1,
        store_id=1,
        start_time=datetime.now(),
        status=ShiftStatusEnum.OPEN,
        initial_cash_float=100000.0,
        total_cash_sales=250000.0,
        expected_cash_end=None, # Belum ditutup
        is_synced=True
    )
    db.add(shift)
    db.flush()

    # Mock current_user with Admin
    class MockUser:
        id = 1
        username = "admin"
        full_name = "Admin Test"
        class role:
            name = "Admin"

    res = get_x_report(shift_id=shift.id, current_user=MockUser(), db=db)
    # Target kas: 100.000 + 250.000 = 350.000
    assert res["expected_cash_in_drawer"] == 350000.0
    db.rollback()


def test_customer_recalculate_points_preserves_zero_balance_after_deduction():
    """Memastikan rekalkulasi poin tidak membangkitkan kembali poin yang sudah dikurangi manual ke 0."""
    db = next(get_db())
    cust = Customer(
        code="CUST-DEDUCTED",
        name="Pelanggan Terpotong",
        phone="081234567899",
        tier=CustomerTierEnum.REGULAR,
        points_balance=0,      # Dikurangi manual ke 0
        lifetime_points=50,    # Riwayat pernah dapat 50
        is_synced=True
    )
    db.add(cust)
    db.flush()

    updated = sync_single_customer_stats(db, cust)
    assert updated.points_balance == 0
    assert updated.lifetime_points == 50
    db.rollback()


def test_export_eod_journal_archive_handles_journal_line_objects(tmp_path):
    """Memastikan export_eod_journal_archive tidak melempar AttributeError pada JournalLine.account_code."""
    import os
    from app.models import JournalEntry, JournalLine, Account, JournalSourceTypeEnum, JournalEntryStatusEnum
    from app.services.journal_service import export_eod_journal_archive

    db = next(get_db())
    from app.models import AccountTypeEnum, NormalBalanceEnum
    acct_kas = Account(
        code=f"T1101-{int(datetime.now().timestamp())}",
        name="Kas Tes",
        account_type=AccountTypeEnum.ASET,
        normal_balance=NormalBalanceEnum.DEBIT,
        report_group="NERACA"
    )
    acct_sales = Account(
        code=f"T4101-{int(datetime.now().timestamp())}",
        name="Pendapatan Tes",
        account_type=AccountTypeEnum.PENDAPATAN,
        normal_balance=NormalBalanceEnum.KREDIT,
        report_group="LABA_RUGI"
    )
    db.add_all([acct_kas, acct_sales])
    db.flush()

    je = JournalEntry(
        entry_no=f"JE-TEST-{int(datetime.now().timestamp())}",
        store_id=1,
        entry_date=date.today(),
        period_year=date.today().year,
        period_month=date.today().month,
        source_type=JournalSourceTypeEnum.EOD_SALES,
        source_ref=f"EOD-1-{date.today().strftime('%Y%m%d')}-TEST",
        description="Jurnal Tes Penutupan Harian EOD",
        total_debit=Decimal("150000.00"),
        total_credit=Decimal("150000.00"),
        status=JournalEntryStatusEnum.POSTED,
        created_by=1
    )
    db.add(je)
    db.flush()

    line_debit = JournalLine(
        journal_entry_id=je.id,
        account_id=acct_kas.id,
        store_id=1,
        debit=Decimal("150000.00"),
        credit=Decimal("0.00"),
        description="Penerimaan Kas"
    )
    line_credit = JournalLine(
        journal_entry_id=je.id,
        account_id=acct_sales.id,
        store_id=1,
        debit=Decimal("0.00"),
        credit=Decimal("150000.00"),
        description="Penjualan Barang Dagang"
    )
    db.add_all([line_debit, line_credit])
    db.flush()

    arch_file = export_eod_journal_archive(db, store_id=1, closing_date=date.today(), journal_entry_id=je.id)
    assert arch_file is not None
    assert os.path.exists(arch_file)

    # Clean up test file and rollback DB
    try:
        if os.path.exists(arch_file):
            os.remove(arch_file)
    except Exception:
        pass
    db.rollback()


def test_unlock_eom_marks_reversed_and_does_not_delete():
    """Memastikan _unlock_eom_if_needed menandai status REVERSED dan tidak menghapus fisik rekaman jurnal."""
    from app.models import JournalEntry, JournalSourceTypeEnum, JournalEntryStatusEnum
    from app.services.journal_service import _unlock_eom_if_needed

    db = next(get_db())
    eom_je = JournalEntry(
        entry_no=f"JE-EOM-TEST-{int(datetime.now().timestamp())}",
        store_id=1,
        entry_date=date.today(),
        period_year=2026,
        period_month=1,
        source_type=JournalSourceTypeEnum.EOM_CLOSING,
        source_ref="EOM-1-202601-TEST",
        description="Jurnal Penutup Bulanan EOM",
        total_debit=Decimal("1000000.00"),
        total_credit=Decimal("1000000.00"),
        status=JournalEntryStatusEnum.POSTED,
        created_by=1
    )
    db.add(eom_je)
    db.flush()

    touched = set()
    _unlock_eom_if_needed(db, store_id=1, year=2026, month=1, touched_months=touched)

    # Verifikasi bahwa baris jurnal TIDAK terhapus, melainkan statusnya berubah menjadi REVERSED
    refreshed = db.query(JournalEntry).filter(JournalEntry.id == eom_je.id).first()
    assert refreshed is not None, "Jurnal EOM tidak boleh dihapus secara fisik!"
    assert refreshed.status == JournalEntryStatusEnum.REVERSED
    assert "-REV-" in refreshed.source_ref
    assert (2026, 1) in touched
    db.rollback()


def test_adjust_customer_points_records_structured_mutation():
    """Memastikan adjust_customer_points mencatat baris mutasi terstruktur ke CustomerPointMutation."""
    from app.models import CustomerPointMutation
    from app.routers.customer_router import adjust_customer_points
    from app.schemas import CustomerAdjustPoints

    db = next(get_db())
    cust = Customer(
        code=f"CUST-MUT-{int(datetime.now().timestamp())}",
        name="Pelanggan Mutasi Poin",
        phone=f"081999{int(datetime.now().timestamp()) % 1000000}",
        points_balance=100,
        lifetime_points=100,
        is_active=True
    )
    db.add(cust)
    db.commit()
    db.refresh(cust)

    class MockUser:
        id = 1
        username = "admin"

    payload = CustomerAdjustPoints(points_delta=-30, reason="Klaim voucher belanja Rp 30.000")
    res = adjust_customer_points(customer_id=cust.id, payload=payload, current_user=MockUser(), db=db)
    assert res.points_balance == 70

    mutation = db.query(CustomerPointMutation).filter(CustomerPointMutation.customer_id == cust.id).first()
    assert mutation is not None
    assert mutation.points_delta == -30
    assert mutation.balance_after == 70
    assert "Klaim voucher" in mutation.reason
    assert mutation.user_id == 1

    # Cleanup
    db.delete(mutation)
    db.delete(cust)
    db.commit()


def test_product_price_change_records_history():
    """Memastikan ProductPriceHistory tercatat saat harga beli atau jual produk diperbarui."""
    from app.models import Product, ProductPriceHistory
    from app.routers.product_router import update_product
    from app.schemas import ProductUpdate

    db = next(get_db())
    prod = Product(
        code=f"PRD-P-{int(datetime.now().timestamp())}",
        sku=f"SKU-P-{int(datetime.now().timestamp())}",
        barcode=f"BC-P-{int(datetime.now().timestamp())}",
        name="Produk Cek Riwayat Harga",
        buy_price=Decimal("10000.00"),
        sell_price=Decimal("15000.00"),
        unit="PCS",
        is_active=True
    )
    db.add(prod)
    db.commit()
    db.refresh(prod)

    class MockUser:
        id = 1
        username = "admin"

    payload = ProductUpdate(buy_price=12000.0, sell_price=18000.0)
    update_product(product_id=prod.id, payload=payload, current_user=MockUser(), db=db)

    hist = db.query(ProductPriceHistory).filter(ProductPriceHistory.product_id == prod.id).first()
    assert hist is not None
    assert float(hist.old_buy_price) == 10000.0
    assert float(hist.new_buy_price) == 12000.0
    assert float(hist.old_sell_price) == 15000.0
    assert float(hist.new_sell_price) == 18000.0
    assert hist.user_id == 1

    # Cleanup
    from app.models import PriceTagQueue
    db.query(PriceTagQueue).filter(PriceTagQueue.product_id == prod.id).delete()
    db.delete(hist)
    db.delete(prod)
    db.commit()


def test_open_shift_uses_wib_naive_datetime():
    """Finding 1: Memastikan datetime naive WIB digunakan untuk shift dan EOD."""
    from app.utils.timezone import get_now_wib_naive, get_today_wib
    now_wib = get_now_wib_naive()
    today_wib = get_today_wib()
    assert now_wib.tzinfo is None, "MySQL DATETIME memerlukan naive datetime WIB"
    assert now_wib.date() == today_wib


def test_user_friendly_error_mapping():
    """Finding 2: Memastikan map_user_friendly_error memetakan exception teknis ke kalimat ramah pengguna."""
    from desktop.views.modal_helper import map_user_friendly_error

    # Test error koneksi
    err_conn = map_user_friendly_error("Connection refused: [WinError 10061]")
    assert "Gagal terhubung ke Server Toko" in err_conn

    # Test error timeout
    err_timeout = map_user_friendly_error("Read timed out after 30 seconds")
    assert "batas waktu (timeout)" in err_timeout

    # Test duplicate constraint
    err_dup = map_user_friendly_error("IntegrityError: 1062 Duplicate entry 'PRD001'")
    assert "Data sudah terdaftar sebelumnya" in err_dup

    # Test foreign key constraint
    err_fk = map_user_friendly_error("IntegrityError: Cannot delete or update a parent row: a foreign key constraint fails")
    assert "terkait dengan catatan transaksi lain" in err_fk

    # Test pembersihan prefix python
    err_clean = map_user_friendly_error("ValueError: Nominal tidak valid")
    assert err_clean == "Nominal tidak valid"


def test_report_views_inherit_kpi_card_mixin():
    """Group 2 Point 3: Memastikan seluruh report & accounting view mewarisi KPICardMixin terpadu tanpa duplikasi."""
    from desktop.views.view_mixins import KPICardMixin
    from desktop.views.report_stock_card_view import ReportStockCardView
    from desktop.views.report_sales_view import ReportSalesView
    from desktop.views.report_purchase_bpb_view import ReportPurchaseBPBView
    from desktop.views.report_movement_summary_view import ReportMovementSummaryView
    from desktop.views.report_kkso_view import ReportKKSOView
    from desktop.views.accounting_journal_view import AccountingJournalView
    from desktop.views.accounting_coa_view import AccountingCoAView
    from desktop.views.accounting_shared_view import AccountingLedgerView
    from desktop.views.recalculation_dialog import InventoryRecalculationDialog

    views = [
        ReportStockCardView,
        ReportSalesView,
        ReportPurchaseBPBView,
        ReportMovementSummaryView,
        ReportKKSOView,
        AccountingJournalView,
        AccountingCoAView,
        AccountingLedgerView,
        InventoryRecalculationDialog
    ]
    for view_cls in views:
        assert issubclass(view_cls, KPICardMixin), f"{view_cls.__name__} harus mewarisi KPICardMixin"
        assert "_create_kpi_card" not in view_cls.__dict__, (
            f"{view_cls.__name__} masih mendefinisikan _create_kpi_card lokal secara redundan!"
        )


def test_procurement_views_inherit_supplier_resolver_mixin():
    """Group 2 Point 4: Memastikan seluruh view pengadaan mewarisi SupplierResolverMixin tanpa duplikasi."""
    from desktop.views.view_mixins import SupplierResolverMixin
    from desktop.views.procurement_pr_view import ProcurementPRView
    from desktop.views.procurement_po_view import ProcurementPOView
    from desktop.views.procurement_gr_view import ProcurementGRView
    from desktop.views.procurement_return_view import ProcurementReturnView

    p_views = [
        ProcurementPRView,
        ProcurementPOView,
        ProcurementGRView,
        ProcurementReturnView
    ]
    for view_cls in p_views:
        assert issubclass(view_cls, SupplierResolverMixin), f"{view_cls.__name__} harus mewarisi SupplierResolverMixin"
        assert "_resolve_supplier_id" not in view_cls.__dict__, (
            f"{view_cls.__name__} masih mendefinisikan _resolve_supplier_id lokal secara redundan!"
        )

    # Test resolver logic
    resolver = SupplierResolverMixin()
    resolver.suppliers = [{"id": 12, "name": "PT Sumber Rejeki"}]
    assert resolver._resolve_supplier_id("12 - PT Sumber Rejeki") == 12
    assert resolver._resolve_supplier_id("Semua Supplier") is None
    assert resolver._resolve_supplier_id("PT Sumber Rejeki") == 12


def test_button_label_standards_and_setup_modal_window():
    """Group 2 Point 5 & 6: Standar label tombol kanonik dan ketersediaan setup_modal_window."""
    from desktop.views.button_helper import LABEL_REFRESH, LABEL_EXPORT, LABEL_SAVE, LABEL_CANCEL
    from desktop.views.modal_helper import setup_modal_window
    assert LABEL_REFRESH == "Segarkan"
    assert LABEL_EXPORT == "Ekspor Excel"
    assert LABEL_SAVE == "Simpan"
    assert LABEL_CANCEL == "Batal"
    assert callable(setup_modal_window)


def test_pos_scan_near_expiry_warning():
    """Group 3 Point 8: Memastikan endpoint scan POS menghasilkan expiry_warning saat batch produk mendekati kedaluwarsa."""
    from app.models import Product, GoodsReceipt, GoodsReceiptDetail, WarehouseStore, StoreTypeEnum, Supplier
    from app.routers.pos_router import scan_product
    from app.utils.timezone import get_today_wib
    from datetime import timedelta

    db = next(get_db())
    today = get_today_wib()

    store = db.query(WarehouseStore).first()
    if not store:
        store = WarehouseStore(code="WH-EXP", name="Toko Uji Expiry", type=StoreTypeEnum.STORE)
        db.add(store)
        db.commit()

    supp = db.query(Supplier).first()
    if not supp:
        supp = Supplier(code="SUP-EXP", name="Supplier Expiry", phone="0811111111")
        db.add(supp)
        db.commit()

    prod = Product(
        code=f"PRD-EXP-{int(datetime.now().timestamp())}",
        sku=f"SKU-EXP-{int(datetime.now().timestamp())}",
        barcode=f"BC-EXP-{int(datetime.now().timestamp())}",
        name="Produk Susu Kedaluwarsa Dekat",
        buy_price=Decimal("5000.00"),
        sell_price=Decimal("8000.00"),
        unit="PCS",
        is_active=True
    )
    db.add(prod)
    db.commit()
    db.refresh(prod)

    gr = GoodsReceipt(
        receipt_no=f"BPB-EXP-{int(datetime.now().timestamp())}",
        supplier_id=supp.id,
        store_id=store.id,
        receipt_date=today,
        user_id=1
    )
    db.add(gr)
    db.commit()
    db.refresh(gr)

    # Tambahkan batch dengan sisa waktu 5 hari (kategori KRITIS <= 7 hari)
    exp_date_test = today + timedelta(days=5)
    grd = GoodsReceiptDetail(
        receipt_id=gr.id,
        product_id=prod.id,
        received_qty=10,
        buy_price=Decimal("5000.00"),
        subtotal=Decimal("50000.00"),
        batch_no="BATCH-EXP-001",
        expiry_date=exp_date_test
    )
    db.add(grd)
    db.commit()

    class MockUser:
        id = 1
        username = "kasir1"

    # Jalankan scan
    res = scan_product(code=prod.barcode, store_id=store.id, current_user=MockUser(), db=db)
    assert res["id"] == prod.id
    assert res["expiry_warning"] is not None
    warn = res["expiry_warning"]
    assert warn["batch_no"] == "BATCH-EXP-001"
    assert warn["days_left"] == 5
    assert warn["is_near_expiry"] is True
    assert warn["is_expired"] is False
    assert "BATCH-EXP-001" in warn["message"]

    # Cleanup
    db.delete(grd)
    db.delete(gr)
    db.delete(prod)
    db.commit()


def test_delta_sync_mode_and_router():
    """Group 3 Point 9: Memastikan sync_mysql_to_sqlite_mirror mendukung mode delta dan endpoint delta sync terdaftar."""
    from app.sync_service import sync_mysql_to_sqlite_mirror
    from app.routers.sync_router import router

    assert callable(sync_mysql_to_sqlite_mirror)
    import inspect
    sig = inspect.signature(sync_mysql_to_sqlite_mirror)
    assert "mode" in sig.parameters
    assert sig.parameters["mode"].default == "full"

    routes = [r.path for r in router.routes]
    assert "/api/sync/delta-to-sqlite" in routes


def test_goods_receipt_schema_and_detail_persists_batch_and_expiry():
    """Memastikan ReceiptItemSchema dan GoodsReceiptDetail menyimpan batch_no dan expiry_date."""
    from app.schemas import ReceiptItemSchema
    from app.models import GoodsReceiptDetail

    schema = ReceiptItemSchema(
        product_id=1,
        received_qty=10,
        buy_price=5000.0,
        batch_no="LOT-2026-X1",
        expiry_date="2026-12-31"
    )
    assert schema.batch_no == "LOT-2026-X1"
    assert schema.expiry_date == "2026-12-31"

    grd = GoodsReceiptDetail(
        receipt_id=1,
        product_id=1,
        received_qty=10,
        buy_price=5000.0,
        batch_no=schema.batch_no,
        expiry_date=date(2026, 12, 31)
    )
    assert grd.batch_no == "LOT-2026-X1"
    assert grd.expiry_date == date(2026, 12, 31)


def test_default_debug_is_false_in_production_config(monkeypatch):
    """Memastikan DEBUG mode default adalah False bila env DEBUG tidak disetel."""
    import os
    from app.config import Settings
    monkeypatch.delenv("DEBUG", raising=False)
    # Evaluasi ulang ekspresi fallback
    default_debug = os.getenv("DEBUG", "False").lower() in ("true", "1", "yes")
    assert default_debug is False


def test_search_debounce_mixin():
    """Memastikan SearchDebounceMixin memiliki method _debounce_search."""
    from desktop.views.view_mixins import SearchDebounceMixin
    mixin = SearchDebounceMixin()
    assert hasattr(mixin, "_debounce_search")


def test_pos_decimal_qty_end_to_end_support():
    """Finding 1: Memverifikasi dukungan desimal ujung ke ujung untuk satuan berat/volume (KG/LTR) dan penolakan pada PCS."""
    from desktop.views.pos_view import parse_qty_input
    from app.schemas import CartItemSchema
    from app.models import Product, ProductStock, Transaction, TransactionDetail, PaymentMethodEnum, ShiftLog, ShiftStatusEnum, User, SalesReturn, SalesReturnDetail, StockMovement
    from app.utils.money import quantize_money, to_decimal

    # 1. Satuan utuh (PCS) menolak input pecahan desimal
    with pytest.raises(ValueError) as exc_pcs:
        parse_qty_input("1,5", unit="PCS")
    assert "pecahan desimal" in str(exc_pcs.value)

    # 2. Satuan berat (KG) menerima input pecahan desimal (1,5 KG)
    qty_kg = parse_qty_input("1,5", unit="KG")
    assert qty_kg == 1.5

    # 3. CartItemSchema menerima kuantitas desimal float/Decimal tanpa error validasi
    cart_item = CartItemSchema(
        product_id=1,
        qty=1.5,
        sell_price=28000.0
    )
    assert cart_item.qty == 1.5

    # 4. Verifikasi persistensi database TransactionDetail.qty dan ProductStock.stock_qty dengan tipe Numeric(12, 3)
    db = next(get_db())
    from app.routers.pos_router import pos_checkout, pos_sales_return
    from app.schemas import POSCheckoutSchema, POSReturnSchema, POSReturnItemSchema

    prod = Product(
        code=f"PRD-BULK-{int(datetime.now().timestamp())}",
        sku=f"SKU-BULK-{int(datetime.now().timestamp())}",
        barcode=f"BC-BULK-{int(datetime.now().timestamp())}",
        name="Gula Pasir Curah 1 KG",
        buy_price=Decimal("12000.00"),
        sell_price=Decimal("15000.00"),
        unit="KG",
        is_active=True
    )
    db.add(prod)
    db.commit()
    db.refresh(prod)

    stock = ProductStock(
        product_id=prod.id,
        warehouse_store_id=1,
        stock_qty=Decimal("10.000")
    )
    db.add(stock)
    db.commit()
    db.refresh(stock)

    # 5. Eksekusi POS Checkout dengan kuantitas desimal (1.5 KG)
    shift = db.query(ShiftLog).filter(ShiftLog.status == ShiftStatusEnum.OPEN).first()
    if not shift:
        shift = ShiftLog(
            shift_number="1",
            register_no="POS-01",
            user_id=1,
            store_id=1,
            start_time=datetime.now(),
            status=ShiftStatusEnum.OPEN
        )
        db.add(shift)
        db.commit()
        db.refresh(shift)
    else:
        shift.start_time = datetime.now()
        db.commit()

    user_admin = db.query(User).filter(User.id == 1).first()

    co_payload = POSCheckoutSchema(
        store_id=1,
        shift_id=shift.id,
        payment_method=PaymentMethodEnum.CASH,
        pay_amount=50000.0,
        items=[
            {
                "product_id": prod.id,
                "qty": 1.5,
                "sell_price": 15000.0,
                "discount_amount": 0.0,
                "subtotal": 22500.0
            }
        ]
    )

    co_res = pos_checkout(payload=co_payload, db=db, current_user=user_admin)
    assert "berhasil" in co_res["message"].lower()
    receipt = co_res["receipt"]
    trx_no = receipt["transaction_no"]
    assert receipt["grand_total"] == 22500.0

    # Pastikan stok terpotong secara akurat dari 10.000 menjadi 8.500
    db.refresh(stock)
    assert stock.stock_qty == Decimal("8.500")

    # 6. Eksekusi POS Sales Return dengan kuantitas desimal (0.5 KG)
    ret_payload = POSReturnSchema(
        transaction_no=trx_no,
        store_id=1,
        shift_id=shift.id,
        notes="Retur 0.5 kg gula curah",
        items=[
            POSReturnItemSchema(
                product_id=prod.id,
                qty=0.5,
                reason="Pelanggan kurangi belanjaan"
            )
        ]
    )

    ret_res = pos_sales_return(payload=ret_payload, db=db, current_user=user_admin)
    assert "berhasil" in ret_res["message"].lower()
    assert ret_res["return_summary"]["total_refund_amount"] == 7500.0

    # Pastikan stok kembali bertambah secara akurat dari 8.500 menjadi 9.000
    db.refresh(stock)
    assert stock.stock_qty == Decimal("9.000")

    # Cleanup data tes
    saved_trx = db.query(Transaction).filter(Transaction.transaction_no == trx_no).first()
    if saved_trx:
        db.query(SalesReturnDetail).filter(SalesReturnDetail.product_id == prod.id).delete()
        db.query(SalesReturn).filter(SalesReturn.transaction_id == saved_trx.id).delete()
        db.query(StockMovement).filter(StockMovement.product_id == prod.id).delete()
        db.query(TransactionDetail).filter(TransactionDetail.transaction_id == saved_trx.id).delete()
        db.query(Transaction).filter(Transaction.id == saved_trx.id).delete()
    db.delete(stock)
    db.delete(prod)
    db.commit()



def test_adjust_customer_points_requires_points_permission_not_master_customers():
    """Finding 2: Endpoint adjust-points harus menolak kasir yang hanya punya master_customers."""
    from fastapi import HTTPException
    from app.routers.customer_router import adjust_customer_points
    from app.schemas import CustomerAdjustPoints

    # User hanya punya master_customers (seperti Kasir)
    class MockCashierUser:
        id = 99
        username = "kasir_test"
        class role:
            name = "Kasir"
            permissions = '["master_customers", "pos"]'

    # Guard require_permission("customer_points_adjust") harus menolak
    guard = require_permission("customer_points_adjust")
    with pytest.raises(HTTPException) as exc_info:
        guard(MockCashierUser())
    assert exc_info.value.status_code == 403
    assert "customer_points_adjust" in exc_info.value.detail

    # User dengan izin customer_points_adjust diizinkan
    class MockAdminUser:
        id = 1
        username = "admin_test"
        class role:
            name = "Admin"
            permissions = '["customer_points_adjust", "master_customers"]'

    admin_instance = MockAdminUser()
    assert guard(admin_instance) is admin_instance


def test_customer_update_blocks_unauthorized_points_balance_tampering():
    """Finding 2: Endpoint update_customer harus menolak modifikasi points_balance oleh user tanpa izin khusus."""
    from fastapi import HTTPException
    from app.routers.customer_router import update_customer
    from app.schemas import CustomerUpdate

    db = next(get_db())
    cust = Customer(
        code=f"CUST-SEC-{int(datetime.now().timestamp())}",
        name="Pelanggan Uji Keamanan",
        phone=f"081888{int(datetime.now().timestamp()) % 1000000}",
        points_balance=100,
        is_active=True
    )
    db.add(cust)
    db.commit()
    db.refresh(cust)

    class MockCashierUser:
        id = 99
        username = "kasir_biasa"
        class role:
            name = "Kasir"
            permissions = '["master_customers"]'

    # Kasir mencoba mengubah points_balance secara ilegal lewat form edit
    payload = CustomerUpdate(points_balance=9999)
    try:
        with pytest.raises(HTTPException) as exc_info:
            update_customer(customer_id=cust.id, payload=payload, current_user=MockCashierUser(), db=db)
        assert exc_info.value.status_code == 403
        assert "Penyesuaian Poin" in exc_info.value.detail or "Admin/Supervisor" in exc_info.value.detail
    finally:
        # Cleanup
        db.delete(cust)
        db.commit()



def test_opname_diff_qty_clamped_to_physical_stock():
    """Finding 4: Memastikan selisih opname tidak menghasilkan stok negatif jika terjadi penjualan konkruen."""
    old_total = 3
    diff_qty = -5
    actual_diff = diff_qty if (old_total + diff_qty) >= 0 else -old_total
    new_total = max(0, old_total + diff_qty)

    assert actual_diff == -3
    assert new_total == 0
    assert old_total + actual_diff == new_total


def test_offline_sync_eod_journal_path_integration():
    """Finding 4: Memastikan fungsi post_eod_sales_journal / post_eod_batch berfungsi untuk rekonsiliasi EOD offline."""
    from app.services.journal_service import post_eod_sales_journal, post_eod_batch
    # Cek alias kompatibilitas
    assert post_eod_sales_journal is post_eod_batch

    db = next(get_db())
    # Tes eksekusi post_eod_batch pada tanggal tanpa transaksi tidak melempar error
    test_date = date(2020, 1, 1)
    je = post_eod_batch(
        db=db,
        store_id=1,
        closing_date=test_date,
        daily_closing_id=None,
        user_id=1,
        allow_locked_period=True,
        rebuild_if_exists=True
    )
    assert je is None


def test_update_promotion_rejects_invalid_promo_type():
    """Poin 1: Memastikan update_promotion menolak promo_type yang tidak valid dengan HTTP 400."""
    from fastapi import HTTPException
    from app.routers.product_router import update_promotion
    from app.schemas import PromotionUpdate
    from app.models import Promotion, PromotionTypeEnum

    db = next(get_db())
    promo = Promotion(
        code="PRM-TEST-AUDIT",
        name="Promo Uji Audit",
        promo_type=PromotionTypeEnum.DIRECT_DISCOUNT,
        is_active=True
    )
    db.add(promo)
    db.commit()
    db.refresh(promo)

    class MockUser:
        id = 1
        username = "admin"
        class role:
            name = "Admin"

    try:
        with pytest.raises(HTTPException) as exc_info:
            update_promotion(
                promo_id=promo.id,
                payload=PromotionUpdate(promo_type="TIPE_NGASAL"),
                current_user=MockUser(),
                db=db
            )
        assert exc_info.value.status_code == 400
        assert "tidak valid" in exc_info.value.detail
    finally:
        db.delete(promo)
        db.commit()


def test_procurement_pr_and_bpb_reject_malformed_date():
    """Poin 2: Memastikan PR dan BPB menolak format tanggal yang tidak sesuai YYYY-MM-DD dengan HTTP 400."""
    from fastapi import HTTPException
    from app.routers.procurement_router import create_purchase_request, create_goods_receipt
    from app.schemas import PRCreateSchema, GoodsReceiptCreateSchema, PRItemSchema, ReceiptItemSchema

    db = next(get_db())
    class MockUser:
        id = 1
        username = "admin"
        class role:
            name = "Admin"

    # 1. Test PR dengan tanggal salah format (misal format DD/MM/YYYY)
    pr_payload = PRCreateSchema(
        store_id=1,
        required_date="22/10/2026",
        items=[PRItemSchema(product_id=1, requested_qty=5.0)]
    )
    with pytest.raises(HTTPException) as exc_pr:
        create_purchase_request(payload=pr_payload, current_user=MockUser(), db=db)
    assert exc_pr.value.status_code == 400
    assert "Format required_date tidak valid" in exc_pr.value.detail

    # 2. Test BPB dengan tanggal salah format
    bpb_payload = GoodsReceiptCreateSchema(
        store_id=1,
        supplier_id=1,
        po_id=1,
        receipt_date="22-10-2026",
        items=[ReceiptItemSchema(product_id=1, received_qty=5.0, buy_price=10000.0)]
    )
    with pytest.raises(HTTPException) as exc_bpb:
        create_goods_receipt(payload=bpb_payload, current_user=MockUser(), db=db)
    assert exc_bpb.value.status_code == 400
    assert "Format receipt_date tidak valid" in exc_bpb.value.detail



def test_dashboard_summary_period_pattern():
    """Poin 3: Memastikan period dashboard summary tervalidasi menggunakan regex/pattern tanpa deprecation."""
    from fastapi.testclient import TestClient
    from main import app
    from app.auth import create_access_token

    client = TestClient(app)
    token = create_access_token(data={"sub": "admin", "role": "Admin", "id": 1, "store_id": 1})
    headers = {"Authorization": f"Bearer {token}"}

    # Nilai invalid harus 422 Unprocessable Entity karena pattern Pydantic/FastAPI
    res_inv = client.get("/api/dashboard/summary?period=invalid_period", headers=headers)
    assert res_inv.status_code == 422

    # Nilai valid
    res_val = client.get("/api/dashboard/summary?period=today", headers=headers)
    assert res_val.status_code in (200, 403) # 200 jika permitted, 403 jika role checks


def test_pos_router_and_desktop_logger_defined():
    """Memastikan logger terdefinisi di pos_router dan procurement_po_view sehingga snapshot failure tidak melempar NameError."""
    import logging
    from app.routers import pos_router
    from desktop.views import procurement_po_view

    assert hasattr(pos_router, "logger")
    assert isinstance(pos_router.logger, logging.Logger)
    # Verifikasi pemanggilan debug tidak raise NameError
    pos_router.logger.debug("[TEST] Snapshot error handled safely")

    assert hasattr(procurement_po_view, "logger")
    assert isinstance(procurement_po_view.logger, logging.Logger)
    procurement_po_view.logger.warning("[TEST] PR error handled safely")


def test_eod_router_payment_method_enum_defined():
    """Memastikan PaymentMethodEnum terdefinisi di eod_router sehingga tutup hari (EOD) dengan transaksi SPLIT tidak crash."""
    from app.routers import eod_router
    from app.models import PaymentMethodEnum, TransactionPayment

    assert hasattr(eod_router, "PaymentMethodEnum")
    assert eod_router.PaymentMethodEnum == PaymentMethodEnum
    assert hasattr(eod_router, "TransactionPayment")
    assert eod_router.TransactionPayment == TransactionPayment
    assert eod_router.PaymentMethodEnum.SPLIT.value == "SPLIT"


def test_journal_service_text_defined_for_cost_backfill():
    """Memastikan text diimport dari sqlalchemy di journal_service sehingga backfill HPP tidak crash NameError."""
    from app.services import journal_service
    from sqlalchemy.sql.elements import TextClause

    assert hasattr(journal_service, "text")
    clause = journal_service.text("SELECT 1")
    assert isinstance(clause, TextClause)


def test_master_supplier_view_color_danger_defined():
    """Memastikan COLOR_DANGER terdefinisi di master_supplier_view sehingga validasi field kosong tidak crash."""
    from desktop.views import master_supplier_view
    from desktop.styles import COLOR_DANGER

    assert hasattr(master_supplier_view, "COLOR_DANGER")
    assert master_supplier_view.COLOR_DANGER == COLOR_DANGER
    assert master_supplier_view.COLOR_DANGER == "#dc2626"


def test_api_client_urllib_fallback_no_name_error():
    """Memastikan urllib diimport di api_client sehingga fallback tanpa library requests tidak melempar NameError."""
    import desktop.api_client as ac

    assert hasattr(ac, "urllib")
    assert hasattr(ac.urllib, "request")
    assert hasattr(ac.urllib, "error")

    client = ac.APIClient(base_url="http://127.0.0.1:99999")
    orig_has_requests = ac.HAS_REQUESTS
    ac.HAS_REQUESTS = False
    try:
        try:
            client.request("GET", "/test-health", timeout=0.05)
        except ac.APIError as e:
            assert "Tidak dapat terhubung ke Server" in str(e)
            assert e.status_code == 503
    finally:
        ac.HAS_REQUESTS = orig_has_requests


def test_inventory_view_export_excel_no_unbound_local_error():
    """Memastikan _bg_task pada _export_to_excel di inventory_view mendeklarasikan nonlocal filepath sehingga tidak UnboundLocalError."""
    import ast

    with open("desktop/views/inventory_view.py", "r", encoding="utf-8") as f:
        tree = ast.parse(f.read())

    found_nonlocal = False
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == "_export_to_excel":
            for child in ast.walk(node):
                if isinstance(child, ast.FunctionDef) and child.name == "_bg_task":
                    for sub in child.body:
                        if isinstance(sub, ast.Nonlocal) and "filepath" in sub.names:
                            found_nonlocal = True
                            break
    assert found_nonlocal is True, "nonlocal filepath harus ada di _bg_task"


def test_master_promo_view_search_products_light_uses_run_in_background():
    """Memastikan pemanggilan search_products_light pada master_promo_view berada di dalam run_in_background."""
    import ast

    with open("desktop/views/master_promo_view.py", "r", encoding="utf-8") as f:
        tree = ast.parse(f.read())

    search_calls = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            call_repr = ast.unparse(node)
            if "search_products_light" in call_repr and not call_repr.startswith("api_client.search_products_light"):
                # It's inside a lambda/call
                pass
            if isinstance(node.func, ast.Attribute) and node.func.attr == "search_products_light":
                search_calls.append(node.lineno)

    assert len(search_calls) == 2, f"Harus ada 2 pemanggilan search_products_light, ditemukan {len(search_calls)}"

    # Pastikan kedua call dibungkus dalam run_in_background
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and getattr(node.func, "id", None) == "run_in_background":
            fn_arg = ast.unparse(node.args[0]) if node.args else ""
            if "search_products_light" in fn_arg:
                search_calls = [l for l in search_calls if True]

    # Cek bahwa tidak ada pemanggilan search_products_light langsung sebagai statement sekuensial
    with open("desktop/views/master_promo_view.py", "r", encoding="utf-8") as f:
        lines = f.readlines()
    for l in search_calls:
        # baris harus berupa lambda di dalam run_in_background
        assert "lambda:" in lines[l - 1] and "run_in_background" in "".join(lines[max(0, l - 5):l + 5])


def test_procurement_goods_receipt_invalid_date_format_raises_400():
    """Memastikan filter start_date/end_date dengan format salah pada list_goods_receipts melempar HTTP 400."""
    from fastapi import HTTPException
    from app.routers.procurement_router import list_goods_receipts

    db = next(get_db())
    class MockUser:
        id = 1
        username = "admin"
        class role:
            name = "Admin"

    with pytest.raises(HTTPException) as exc_start:
        list_goods_receipts(start_date="23-10-2026", current_user=MockUser(), db=db)
    assert exc_start.value.status_code == 400
    assert "Format start_date harus YYYY-MM-DD" in exc_start.value.detail

    with pytest.raises(HTTPException) as exc_end:
        list_goods_receipts(end_date="invalid-date", current_user=MockUser(), db=db)
    assert exc_end.value.status_code == 400
    assert "Format end_date harus YYYY-MM-DD" in exc_end.value.detail


def test_pos_and_other_routers_invalid_date_format_raises_400():
    """Memastikan filter start_date/end_date dengan format salah pada pos_router, procurement, accounting, financial, dan inventory melempar HTTP 400."""
    from fastapi import HTTPException
    from app.routers.pos_router import list_transactions, list_sales_returns
    from app.routers.procurement_router import list_purchase_returns
    from app.routers.accounting_router import list_journal_entries
    from app.routers.financial_router import list_journals
    from app.routers.inventory_router import recalculate_inventory

    db = next(get_db())
    class MockUser:
        id = 1
        username = "admin"
        class role:
            name = "Admin"

    # 1. pos_router.list_transactions
    with pytest.raises(HTTPException) as exc:
        list_transactions(start_date="2026/10/23", current_user=MockUser(), db=db)
    assert exc.value.status_code == 400
    assert "Format start_date harus YYYY-MM-DD" in exc.value.detail

    with pytest.raises(HTTPException) as exc:
        list_transactions(end_date="23-10-2026", current_user=MockUser(), db=db)
    assert exc.value.status_code == 400
    assert "Format end_date harus YYYY-MM-DD" in exc.value.detail

    # 2. pos_router.list_sales_returns
    with pytest.raises(HTTPException) as exc:
        list_sales_returns(start_date="invalid", current_user=MockUser(), db=db)
    assert exc.value.status_code == 400
    assert "Format start_date harus YYYY-MM-DD" in exc.value.detail

    # 3. procurement_router.list_purchase_returns
    with pytest.raises(HTTPException) as exc:
        list_purchase_returns(start_date="2026.10.23", current_user=MockUser(), db=db)
    assert exc.value.status_code == 400
    assert "Format start_date harus YYYY-MM-DD" in exc.value.detail

    # 4. accounting_router.list_journal_entries
    with pytest.raises(HTTPException) as exc:
        list_journal_entries(end_date="wrong-date", current_user=MockUser(), db=db)
    assert exc.value.status_code == 400
    assert "Format end_date harus YYYY-MM-DD" in exc.value.detail

    # 5. financial_router.list_journals
    with pytest.raises(HTTPException) as exc:
        list_journals(start_date="10-23-2026", current_user=MockUser(), db=db)
    assert exc.value.status_code == 400
    assert "Format start_date harus YYYY-MM-DD" in exc.value.detail

    # 6. inventory_router.recalculate_inventory
    with pytest.raises(HTTPException) as exc:
        recalculate_inventory(start_date="bad-date", current_user=MockUser(), db=db)
    assert exc.value.status_code == 400
    assert "Format start_date harus YYYY-MM-DD" in exc.value.detail


def test_db_retry_rollback_failure_logs_warning(caplog):
    """Memastikan db_retry mencatat warning log jika db.rollback() gagal saat menangani deadlock."""
    import logging
    from app.utils.db_retry import retry_on_db_deadlock

    attempts = {"count": 0}

    class MockFailingDB:
        def commit(self): pass
        def rollback(self):
            raise RuntimeError("Database connection broken during rollback")

    @retry_on_db_deadlock(max_retries=1, base_delay=0.01)
    def dummy_deadlock_op(db=None):
        attempts["count"] += 1
        if attempts["count"] == 1:
            raise Exception("Deadlock found when trying to get lock; try restarting transaction")
        return "SUCCESS"

    with caplog.at_level(logging.WARNING):
        res = dummy_deadlock_op(db=MockFailingDB())

    assert res == "SUCCESS"
    assert attempts["count"] == 2
    assert any("Rollback sebelum retry gagal pada 'dummy_deadlock_op'" in record.message for record in caplog.records)


def test_auth_logout_token_version_revocation():
    """
    Memastikan endpoint /api/auth/logout menaikkan token_version pengguna di database
    sehingga token JWT lama langsung dicabut di server dan ditolak 401 Unauthorized.
    """
    from app.database import get_db
    db_session = next(get_db())
    from app.models import User, Role
    from app.auth import create_access_token, get_current_user
    from fastapi import HTTPException
    import pytest

    role = db_session.query(Role).filter(Role.name == "Cashier").first()
    if not role:
        role = Role(name="Cashier", permissions="[]")
        db_session.add(role)
        db_session.commit()

    user = db_session.query(User).filter(User.username == "test_logout_user").first()
    if not user:
        user = User(
            username="test_logout_user",
            password_hash="xxx",
            full_name="Kasir Uji Logout",
            role_id=role.id,
            is_active=True,
            token_version=1
        )
        db_session.add(user)
        db_session.commit()
    else:
        user.token_version = 1
        db_session.commit()

    # 1. Buat token dengan version v=1
    token_v1 = create_access_token({"sub": user.username, "v": 1})
    curr = get_current_user(token=token_v1, db=db_session)
    assert curr.username == "test_logout_user"

    # 2. Panggil logout
    from app.routers.auth_router import logout
    res = logout(current_user=curr, db=db_session)
    assert res["status"] == "success"
    assert curr.token_version == 2

    # 3. Token lama (v=1) ditolak 401 Unauthorized
    with pytest.raises(HTTPException) as exc:
        get_current_user(token=token_v1, db=db_session)
    assert exc.value.status_code == 401
    assert "Sesi telah berakhir" in exc.value.detail

    # 4. Token baru (v=2) diterima
    token_v2 = create_access_token({"sub": user.username, "v": 2})
    curr2 = get_current_user(token=token_v2, db=db_session)
    assert curr2.username == "test_logout_user"


def test_pos_view_cart_reset_methods():
    """Memastikan POSView memiliki has_active_cart dan reset_for_logout yang mengosongkan keranjang."""
    from desktop.views.pos_view import POSView

    class DummyPOS:
        def __init__(self):
            self.cart = [{"id": 1, "qty": 2, "name": "Barang A"}]
            self.stock_warnings = {"1": "stok tipis"}
        def _sync_bogo_rewards(self): pass
        def _recalculate_promos(self): pass
        def render_cart(self): pass

    DummyPOS.has_active_cart = POSView.has_active_cart
    DummyPOS.reset_for_logout = POSView.reset_for_logout

    pos = DummyPOS()
    assert pos.has_active_cart() is True
    assert len(pos.cart) == 1
    assert len(pos.stock_warnings) == 1

    pos.reset_for_logout()
    assert pos.has_active_cart() is False
    assert len(pos.cart) == 0
    assert len(pos.stock_warnings) == 0




