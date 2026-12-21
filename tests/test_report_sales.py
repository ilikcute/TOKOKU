import pytest
import os
import time
import tempfile
import tkinter as tk
from datetime import date, datetime
from fastapi.testclient import TestClient
from unittest.mock import patch, MagicMock

from main import app
from desktop.views.report_sales_view import ReportSalesView, SalesDetailModal

@pytest.fixture(scope="module")
def root(session_main_window):
    yield session_main_window


@pytest.fixture(scope="module")
def client_with_token():
    client = TestClient(app)
    for pwd in ["123", "GIBRAN", "admin", "admin123", "secret"]:
        login_res = client.post("/api/auth/token", data={"username": "admin", "password": pwd})
        if login_res.status_code == 200:
            token = login_res.json()["access_token"]
            return client, {"Authorization": f"Bearer {token}"}
    raise RuntimeError("Failed to obtain admin auth token in test_report_sales fixture")


def test_api_transactions_default_and_filters(client_with_token):
    client, headers = client_with_token

    # 1. Default request without date parameters -> must obey default limit=30 safeguard
    res = client.get("/api/pos/transactions?store_id=173", headers=headers)
    assert res.status_code == 200
    data = res.json()
    assert len(data) <= 30
    if data:
        first = data[0]
        assert "transaction_no" in first
        assert "cashier_name" in first
        assert "shift_number" in first
        assert "customer_name" in first
        assert "item_count" in first
        assert "total_qty" in first
        assert "grand_total" in first
        assert "payment_method" in first
        assert "items" in first
        assert isinstance(first["items"], list)

    # 2. Filter by date range (e.g. Month of August 2026)
    res_date = client.get("/api/pos/transactions?store_id=173&start_date=2026-08-01&end_date=2026-08-31", headers=headers)
    assert res_date.status_code == 200
    data_date = res_date.json()
    assert isinstance(data_date, list)

    # 3. Filter with search keyword
    if data:
        sample_no = data[0]["transaction_no"]
        res_search = client.get(f"/api/pos/transactions?store_id=173&q={sample_no}", headers=headers)
        assert res_search.status_code == 200
        data_search = res_search.json()
        assert len(data_search) >= 1
        assert any(t["transaction_no"] == sample_no for t in data_search)


def test_api_transactions_summary_and_pagination(client_with_token):
    client, headers = client_with_token

    # Test summary endpoint
    res_summary = client.get("/api/pos/transactions/summary?store_id=1", headers=headers)
    assert res_summary.status_code == 200
    summary = res_summary.json()
    assert "total_sales" in summary
    assert "total_trxs" in summary
    assert "total_qty" in summary
    assert "unique_customers" in summary
    assert isinstance(summary["total_sales"], (int, float))
    assert isinstance(summary["total_trxs"], int)
    assert isinstance(summary["total_qty"], int)
    assert isinstance(summary["unique_customers"], int)

    # Test paginated transactions
    res_paged = client.get("/api/pos/transactions?store_id=1&page=1&limit=10", headers=headers)
    assert res_paged.status_code == 200
    paged = res_paged.json()
    assert "total_count" in paged
    assert "page" in paged
    assert paged["page"] == 1
    assert "limit" in paged
    assert paged["limit"] == 10
    assert "items" in paged
    assert len(paged["items"]) <= 10


def test_report_sales_gui_instantiation_and_filtering(root):
    # Test ReportSalesView initialization
    view = ReportSalesView(root)
    assert view.ent_start_date.get() == str(date.today())
    assert view.ent_end_date.get() == str(date.today())
    assert view.paginator.current_page_size_str == "25"

    # Mock sample transactions data
    mock_trxs = [
        {
            "id": 1,
            "transaction_no": "TRX-001",
            "created_at": "2026-08-31 10:00:00",
            "cashier_name": "KASIR 1",
            "shift_number": "SHIFT-1",
            "customer_name": "Budi",
            "item_count": 2,
            "total_qty": 4,
            "grand_total": 50000.0,
            "payment_method": "CASH",
            "status": "COMPLETED",
            "items": [
                {"name": "SABUN", "barcode": "111", "unit": "PCS", "qty": 2, "sell_price": 15000.0, "discount": 0.0, "subtotal": 30000.0},
                {"name": "SHAMPO", "barcode": "222", "unit": "PCS", "qty": 2, "sell_price": 10000.0, "discount": 0.0, "subtotal": 20000.0}
            ]
        },
        {
            "id": 2,
            "transaction_no": "TRX-002",
            "created_at": "2026-08-31 11:30:00",
            "cashier_name": "KASIR 2",
            "shift_number": "SHIFT-2",
            "customer_name": "Siti",
            "item_count": 1,
            "total_qty": 1,
            "grand_total": 75000.0,
            "payment_method": "QRIS",
            "status": "COMPLETED",
            "items": [
                {"name": "MINYAK GORENG", "barcode": "333", "unit": "BTL", "qty": 1, "sell_price": 75000.0, "discount": 0.0, "subtotal": 75000.0}
            ]
        }
    ]

    view.transactions_data = mock_trxs
    view.apply_filters()

    assert len(view.filtered_data) == 2
    assert view.kpi_total_sales.cget("text") == "Rp 125.000"
    assert view.kpi_total_trxs.cget("text") == "2 Transaksi"
    assert view.kpi_total_qty.cget("text") == "5 Pcs"

    # Test Search filter
    view.ent_search.insert(0, "TRX-001")
    view.apply_filters()
    assert len(view.filtered_data) == 1
    assert view.filtered_data[0]["transaction_no"] == "TRX-001"

    # Reset search
    view.ent_search.delete(0, "end")
    view.apply_filters()
    assert len(view.filtered_data) == 2

    # Test switching report modes (Summary, Details, Items) without unknown option "-placeholder_text"
    view.set_report_mode("items")
    assert view.report_mode == "items"
    assert view.ent_search.cget("placeholder") == "Cari nama barang / barcode / kategori..."

    view.set_report_mode("details")
    assert view.report_mode == "details"
    assert view.ent_search.cget("placeholder") == "Cari nama barang / barcode / struk..."

    view.set_report_mode("summary")
    assert view.report_mode == "summary"
    assert view.ent_search.cget("placeholder") == "Cari No. Struk / Kasir / Pelanggan..."

def test_sales_detail_modal(root):
    mock_trx = {
        "id": 1,
        "transaction_no": "TRX-TEST-001",
        "created_at": "2026-08-31 10:00:00",
        "cashier_name": "KASIR 1",
        "shift_number": "SHIFT-1",
        "customer_name": "Budi Santoso",
        "item_count": 1,
        "total_qty": 2,
        "grand_total": 30000.0,
        "payment_method": "CASH",
        "pay_amount": 50000.0,
        "change_amount": 20000.0,
        "status": "COMPLETED",
        "items": [
            {"name": "SABUN MANDI", "barcode": "89999", "unit": "PCS", "qty": 2, "sell_price": 15000.0, "discount": 0.0, "subtotal": 30000.0}
        ]
    }

    modal = SalesDetailModal(root, mock_trx)
    assert modal.title() == "Rincian Struk Transaksi: TRX-TEST-001"
    children = modal.tree.get_children()
    assert len(children) == 1
    assert modal.btn_reprint.cget("text") in ("Cetak Ulang Struk", "🖨️ Cetak Ulang Struk")

    # Test trigger reprint
    with patch("desktop.thermal_printer.print_receipt_silent") as mock_print, \
         patch("tkinter.messagebox.showinfo") as mock_info:
        modal._do_reprint_receipt()
        # Allow thread to execute
        import time
        time.sleep(0.3)
        modal.update()
        mock_print.assert_called_once()
        assert "*** SALINAN / CETAK ULANG ***" in mock_print.call_args[0][0]

    modal.destroy()


def test_export_excel_sales_report(root):
    view = ReportSalesView(root)
    view.filtered_data = [
        {
            "id": 1,
            "transaction_no": "TRX-EXCEL-001",
            "created_at": "2026-08-31 10:00:00",
            "cashier_name": "KASIR EXCEL",
            "shift_number": "SHIFT-1",
            "customer_name": "Umum",
            "item_count": 1,
            "total_qty": 3,
            "grand_total": 45000.0,
            "payment_method": "CASH",
            "status": "COMPLETED"
        }
    ]

    with tempfile.TemporaryDirectory() as tmpdir:
        test_file = os.path.join(tmpdir, "test_sales_export.xlsx")
        with patch("tkinter.filedialog.asksaveasfilename", return_value=test_file), \
             patch("tkinter.messagebox.showinfo"):
            view.export_excel()
            for _ in range(30):
                if os.path.exists(test_file) and os.path.getsize(test_file) > 1000:
                    break
                time.sleep(0.1)
                try:
                    root.update()
                except Exception:
                    pass
            assert os.path.exists(test_file)
            assert os.path.getsize(test_file) > 1000


def test_report_sales_more_than_25_records_pagination(root):
    view = ReportSalesView(root)

    # Generate 65 mock transactions
    mock_65 = []
    for i in range(1, 66):
        mock_65.append({
            "id": i,
            "transaction_no": f"TRX-MOCK-{i:03d}",
            "created_at": "2026-08-31 10:00:00",
            "cashier_name": f"KASIR {(i % 3) + 1}",
            "shift_number": f"SHIFT-{(i % 2) + 1}",
            "customer_name": f"Pelanggan {(i % 5) + 1}",
            "item_count": 2,
            "total_qty": 3,
            "grand_total": 10000.0 * i,
            "payment_method": "CASH" if i % 2 == 0 else "QRIS",
            "status": "COMPLETED",
            "items": []
        })

    view.transactions_data = mock_65
    view.apply_filters()

    # Total items must be 65, NOT 25!
    assert len(view.filtered_data) == 65
    assert view.paginator.total_items == 65
    # For page_size = 25, 65 items should span across 3 pages
    assert view.paginator.total_pages == 3
    assert view.paginator.current_page == 1

    # Check page 1 renders 25 rows
    page1_rows = view.tree.get_children()
    assert len(page1_rows) == 25

    # Check KPI reflects all 65 transactions
    assert "65 Transaksi" in view.kpi_total_trxs.cget("text")

    # Navigate to page 2 -> should render next 25 rows
    view.paginator.go_next()
    assert view.paginator.current_page == 2
    page2_rows = view.tree.get_children()
    assert len(page2_rows) == 25

    # Navigate to page 3 -> should render remaining 15 rows
    view.paginator.go_next()
    assert view.paginator.current_page == 3
    page3_rows = view.tree.get_children()
    assert len(page3_rows) == 15

    # Switch page size to 'Semua' -> should render all 65 rows
    view.paginator.cb_page_size.set("Semua")
    view.paginator._on_page_size_changed()
    assert len(view.tree.get_children()) == 65


def test_report_sales_server_pagination_flow(root):
    mock_summary = {
        "total_sales": 15000000.0,
        "total_trxs": 120,
        "total_qty": 350,
        "unique_customers": 45
    }
    mock_items_page1 = [
        {
            "id": i,
            "transaction_no": f"TRX-SRV-{i:03d}",
            "created_at": "2026-08-31 10:00:00",
            "cashier_name": "KASIR 1",
            "shift_number": "SHIFT-1",
            "customer_name": "Budi",
            "item_count": 2,
            "total_qty": 3,
            "grand_total": 50000.0,
            "payment_method": "CASH",
            "status": "COMPLETED",
            "items": []
        }
        for i in range(1, 26)
    ]
    mock_trxs_res = {
        "total_count": 120,
        "page": 1,
        "limit": 25,
        "total_pages": 5,
        "items": mock_items_page1
    }

    with patch("desktop.views.report_sales_view.api_client.get_pos_transactions_summary", return_value=mock_summary), \
         patch("desktop.views.report_sales_view.api_client.get_pos_transactions", return_value=mock_trxs_res), \
         patch("desktop.views.report_sales_view.api_client.get_customers", return_value=[]), \
         patch("desktop.views.report_sales_view.api_client.get_categories", return_value=[]), \
         patch("desktop.views.report_sales_view.api_client.get_shift_history", return_value=[]):
        view = ReportSalesView(root)
        import time
        time.sleep(0.5)
        root.update()

        assert view.paginator.total_items == 120
        assert view.paginator.total_pages == 5
        assert view.paginator.current_page == 1
        assert len(view.tree.get_children()) == 25
        assert "120 Transaksi" in view.kpi_total_trxs.cget("text")
        assert "Rp 15.000.000" in view.kpi_total_sales.cget("text")
        assert "350 Pcs" in view.kpi_total_qty.cget("text")
        assert "45 Pelanggan" in view.kpi_total_cust.cget("text")


def test_api_transactions_details_endpoint(client_with_token):
    client, headers = client_with_token
    # Test unpaginated list
    res_raw = client.get("/api/pos/transactions/details?store_id=1&limit=10", headers=headers)
    assert res_raw.status_code == 200
    data_raw = res_raw.json()
    assert isinstance(data_raw, list)

    # Test server-side pagination
    res = client.get("/api/pos/transactions/details?store_id=1&page=1&limit=10", headers=headers)
    assert res.status_code == 200
    data = res.json()
    assert "total_count" in data
    assert "items" in data
    assert "page" in data
    assert isinstance(data["items"], list)
    if data["items"]:
        first = data["items"][0]
        assert "transaction_no" in first
        assert "product_name" in first
        assert "qty" in first
        assert "subtotal" in first


def test_api_transactions_items_summary_endpoint(client_with_token):
    client, headers = client_with_token
    # Test unpaginated list
    res_raw = client.get("/api/pos/transactions/items-summary?store_id=1&limit=10", headers=headers)
    assert res_raw.status_code == 200
    data_raw = res_raw.json()
    assert isinstance(data_raw, list)

    # Test server-side pagination
    res = client.get("/api/pos/transactions/items-summary?store_id=1&page=1&limit=10", headers=headers)
    assert res.status_code == 200
    data = res.json()
    assert "total_count" in data
    assert "items" in data
    assert isinstance(data["items"], list)
    if data["items"]:
        first = data["items"][0]
        assert "product_name" in first
        assert "total_qty" in first
        assert "total_revenue" in first


def test_api_items_summary_totals_are_global_across_pages(client_with_token):
    """
    Menjamin total pada respons bersifat GLOBAL (seluruh hasil terfilter), bukan
    hanya total baris di halaman aktif. Ini kontrak inti paginasi server-side:
    KPI header harus tetap sama saat user berpindah halaman, dan penjumlahan
    seluruh halaman harus sama dengan total yang ditampilkan.
    """
    from app.database import SessionLocal
    from app.models import (
        Product,
        ShiftLog,
        ShiftStatusEnum,
        Transaction,
        TransactionDetail,
        PaymentMethodEnum,
        User,
    )

    client, headers = client_with_token
    base = "/api/pos/transactions/items-summary"
    params = "store_id=1&start_date=2026-08-01&end_date=2026-08-31&limit=5"

    seeded_trx_id = None
    seeded_shift_id = None
    seeded_product_ids = []
    with SessionLocal() as db:
        admin = db.query(User).filter(User.username == "admin").first()
        prods = db.query(Product).filter(Product.is_active == True).order_by(Product.id.asc()).limit(6).all()
        while len(prods) < 6:
            idx = len(prods) + 1
            p = Product(
                sku=f"TMP-RPT-{idx}",
                barcode=f"89998887770{idx}",
                name=f"Produk Uji Laporan {idx}",
                buy_price=5000,
                sell_price=10000,
                is_active=True,
            )
            db.add(p)
            db.flush()
            seeded_product_ids.append(p.id)
            prods.append(p)

        shift = ShiftLog(
            shift_number="SH-RPT-AUG-01",
            register_no="POS-RPT",
            store_id=1,
            user_id=admin.id,
            initial_cash_float=100000,
            status=ShiftStatusEnum.CLOSED,
            start_time=datetime(2026, 8, 15, 8, 0, 0),
            end_time=datetime(2026, 8, 15, 16, 0, 0),
        )
        db.add(shift)
        db.flush()
        seeded_shift_id = shift.id

        total_sub = sum(float(p.sell_price or 10000) for p in prods)
        trx = Transaction(
            transaction_no="TRX-RPT-AUG-001",
            shift_id=shift.id,
            store_id=1,
            user_id=admin.id,
            subtotal=total_sub,
            discount_promo=0,
            tax=0,
            grand_total=total_sub,
            payment_method=PaymentMethodEnum.CASH,
            pay_amount=total_sub,
            change_amount=0,
            status="COMPLETED",
            created_at=datetime(2026, 8, 15, 10, 0, 0),
        )
        db.add(trx)
        db.flush()
        seeded_trx_id = trx.id

        for p in prods:
            sp = float(p.sell_price or 10000)
            bp = float(p.buy_price or 5000)
            db.add(TransactionDetail(
                transaction_id=trx.id,
                product_id=p.id,
                qty=1,
                sell_price=sp,
                subtotal=sp,
                line_cost=bp,
            ))
        db.commit()

    try:
        first = client.get(f"{base}?{params}&page=1", headers=headers)
        assert first.status_code == 200
        d1 = first.json()
        assert d1.get("items"), "Data transaksi uji periode 2026-08 wajib tersedia"

        total_keys = [
            "total_count", "total_pages", "gross_sales", "total_discount",
            "total_sales", "total_cogs", "total_margin", "total_qty",
        ]
        baseline = {k: d1[k] for k in total_keys}

        # Total harus identik pada halaman berikutnya (scope global, bukan per halaman)
        d2 = client.get(f"{base}?{params}&page=2", headers=headers).json()
        for k in total_keys:
            if k in ("total_pages",):
                continue
            assert d2[k] == baseline[k], f"total {k} berubah antar halaman: {baseline[k]} -> {d2[k]}"

        # Kumpulkan seluruh halaman: tidak boleh ada product_id duplikat antar halaman
        seen = {}
        pages = min(d1["total_pages"], 12)
        for pg in range(1, pages + 1):
            data = client.get(f"{base}?{params}&page={pg}", headers=headers).json()
            assert len(data["items"]) <= 5, "server tidak membatasi baris per halaman"
            for it in data["items"]:
                assert it["product_id"] not in seen, (
                    f"product_id {it['product_id']} muncul di halaman {pg} dan "
                    f"{seen.get(it['product_id'])} -> paginasi tidak deterministik"
                )
                seen[it["product_id"]] = pg

        # Jumlah seluruh baris harus <= total_count dan tidak melebihi kapasitas
        assert 0 < len(seen) <= d1["total_count"]

        # Penjumlahan manual seluruh halaman harus cocok dengan total SQL (window fn)
        if len(seen) == d1["total_count"]:
            sum_qty = sum(v for v in (
                client.get(f"{base}?{params}&page={pg}", headers=headers).json()["items"]
                for pg in range(1, pages + 1)
            ) for v in [sum(i["total_qty"] for i in v)])
            assert abs(sum_qty - d1["total_qty"]) <= 0.01, (
                f"sum total_qty seluruh halaman {sum_qty} != total_qty {d1['total_qty']}"
            )
    finally:
        with SessionLocal() as db:
            if seeded_trx_id is not None:
                db.query(TransactionDetail).filter(TransactionDetail.transaction_id == seeded_trx_id).delete()
                db.query(Transaction).filter(Transaction.id == seeded_trx_id).delete()
            if seeded_shift_id is not None:
                db.query(ShiftLog).filter(ShiftLog.id == seeded_shift_id).delete()
            if seeded_product_ids:
                db.query(Product).filter(Product.id.in_(seeded_product_ids)).delete()
            db.commit()


def test_api_items_summary_sort_applied_in_sql(client_with_token):
    """ORDER BY harus dieksekusi database, bukan pengurutan Python post-query."""
    client, headers = client_with_token
    base = "/api/pos/transactions/items-summary?store_id=1&start_date=2026-08-01&end_date=2026-08-31&limit=20"

    for sort_by, key, desc in [
        ("qty", "total_qty", True),
        ("sales", "total_sales", True),
        ("trxs", "total_trxs", True),
        ("margin", "margin_amount", True),
    ]:
        data = client.get(f"{base}&page=1&sort_by={sort_by}&sort_dir=desc", headers=headers).json()
        vals = [i[key] for i in data["items"]]
        if len(vals) < 2:
            continue
        if desc:
            assert vals == sorted(vals, reverse=True), f"sort_by={sort_by} tidak menurun: {vals}"
        else:
            assert vals == sorted(vals), f"sort_by={sort_by} tidak menaik: {vals}"

    # arah asc harus benar-benar dibalik
    asc = client.get(f"{base}&page=1&sort_by=qty&sort_dir=asc", headers=headers).json()
    vals = [i["total_qty"] for i in asc["items"]]
    if len(vals) >= 2:
        assert vals == sorted(vals), f"sort_dir=asc tidak menaik: {vals}"


def test_report_sales_gui_modes_switching(root):
    # Mock view instantiation inside patch to avoid unauthenticated network calls
    with patch("desktop.views.report_sales_view.api_client.get_pos_transactions_summary", return_value={}), \
         patch("desktop.views.report_sales_view.api_client.get_pos_transactions", return_value={"total_count": 0, "items": []}), \
         patch("desktop.views.report_sales_view.api_client.get_customers", return_value=[]), \
         patch("desktop.views.report_sales_view.api_client.get_categories", return_value=[]), \
         patch("desktop.views.report_sales_view.api_client.get_shift_history", return_value=[]):
        view = ReportSalesView(root, initial_mode="summary")
        assert view.report_mode == "summary"
        assert "no" in view.tree["columns"]
        assert "transaction_no" in view.tree["columns"]

        # Switch to details mode
        view.set_report_mode("details")
        assert view.report_mode == "details"
        assert "name" in view.tree["columns"]
        assert "barcode" in view.tree["columns"]
        assert "subtotal" in view.tree["columns"]

        # Switch to items mode
        view.set_report_mode("items")
        assert view.report_mode == "items"
        assert "name" in view.tree["columns"]
        assert "total_qty" in view.tree["columns"]
        assert "gross_sales" in view.tree["columns"]
        assert "net_sales" in view.tree["columns"]
        assert "contribution_pct" in view.tree["columns"]

        # Switch back to summary mode
        view.set_report_mode("summary")
        assert view.report_mode == "summary"


def test_export_excel_details_and_items_modes(root):
    # Test details mode export
    view = ReportSalesView(root, initial_mode="details")
    view._is_server_paginated = False
    view.filtered_data = [
        {
            "id": 1,
            "created_at": "2026-08-31 10:00:00",
            "transaction_no": "TRX-EXCEL-DET",
            "cashier_name": "KASIR 1",
            "customer_name": "Umum",
            "shift_number": "1",
            "barcode": "899123",
            "product_name": "KOPI SUSU",
            "category_name": "MINUMAN",
            "unit": "CUP",
            "sell_price": 18000.0,
            "qty": 2,
            "discount": 0.0,
            "subtotal": 36000.0
        }
    ]

    with tempfile.TemporaryDirectory() as tmpdir:
        test_file_det = os.path.join(tmpdir, "test_sales_details_export.xlsx")
        with patch("tkinter.filedialog.asksaveasfilename", return_value=test_file_det), \
             patch("tkinter.messagebox.showinfo"):
            view.export_excel()
            for _ in range(30):
                if os.path.exists(test_file_det) and os.path.getsize(test_file_det) > 1000:
                    break
                time.sleep(0.1)
                try:
                    root.update()
                except Exception:
                    pass
            assert os.path.exists(test_file_det)
            assert os.path.getsize(test_file_det) > 1000

        # Test items mode export
        view.set_report_mode("items")
        view._is_server_paginated = False
        view.filtered_data = [
            {
                "product_id": 10,
                "barcode": "899123",
                "product_name": "ROKOK SURYA 16",
                "category_name": "ROKOK",
                "unit": "BKS",
                "total_trxs": 15,
                "total_qty": 30,
                "total_sales": 900000.0,
                "total_revenue": 900000.0,
                "total_cogs": 750000.0,
                "margin_amount": 150000.0,
                "margin_percent": 16.67,
                "std": 0.48,
                "spd": 29032.26,
                "contribution_pct": 100.0
            }
        ]
        test_file_items = os.path.join(tmpdir, "test_sales_items_export.xlsx")
        with patch("tkinter.filedialog.asksaveasfilename", return_value=test_file_items), \
             patch("tkinter.messagebox.showinfo"):
            view.export_excel()
            for _ in range(30):
                if os.path.exists(test_file_items) and os.path.getsize(test_file_items) > 1000:
                    break
                time.sleep(0.1)
                try:
                    root.update()
                except Exception:
                    pass
            assert os.path.exists(test_file_items)
            assert os.path.getsize(test_file_items) > 1000


def test_api_fast_moving_items_and_margin_analysis(client_with_token):
    client, headers = client_with_token

    # 1. Test query with period 2026-08-01 to 2026-08-31 (31 days)
    res = client.get(
        "/api/pos/transactions/items-summary?store_id=1&start_date=2026-08-01&end_date=2026-08-31&page=1&limit=20&sort_by=qty",
        headers=headers
    )
    assert res.status_code == 200
    data = res.json()
    assert "period_days" in data
    assert data["period_days"] == 31
    assert "grand_total_sales" in data
    assert "grand_total_cogs" in data
    assert "grand_total_margin" in data
    assert "avg_margin_pct" in data
    assert "period_spd" in data
    assert "period_std" in data
    assert "items" in data
    assert isinstance(data["items"], list)

    if data["items"]:
        first = data["items"][0]
        # Check all requested retail metrics
        assert "total_trxs" in first
        assert "total_qty" in first
        assert "total_sales" in first
        assert "total_cogs" in first
        assert "margin_amount" in first
        assert "margin_percent" in first
        assert "std" in first
        assert "spd" in first
        assert "category_name" in first

    # 2. Test filter by category name and search
    res_cat = client.get(
        "/api/pos/transactions/items-summary?store_id=1&start_date=2026-08-01&end_date=2026-08-31&category_name=Rokok&q=rokok",
        headers=headers
    )
    assert res_cat.status_code == 200

    # 3. Test various sorting options (margin, sales, trxs, std, spd)
    for sort_option in ["sales", "margin", "margin_pct", "trxs", "std", "spd"]:
        res_sort = client.get(
            f"/api/pos/transactions/items-summary?store_id=1&page=1&limit=5&sort_by={sort_option}&sort_dir=desc",
            headers=headers
        )
        assert res_sort.status_code == 200


def test_report_sales_gui_fast_moving_mode_and_category_filter(root):
    with patch("desktop.views.report_sales_view.api_client.get_pos_transactions_summary", return_value={}), \
         patch("desktop.views.report_sales_view.api_client.get_pos_sales_by_items", return_value={
             "total_count": 1,
             "period_days": 31,
             "grand_total_sales": 600000.0,
             "grand_total_cogs": 500000.0,
             "grand_total_margin": 100000.0,
             "avg_margin_pct": 16.67,
             "total_qty": 20,
             "total_trxs": 10,
             "period_spd": 19354.84,
             "period_std": 0.32,
             "items": [
                 {
                     "product_id": 99,
                     "barcode": "8999901",
                     "product_name": "SAMPOERNA MILD 16",
                     "category_name": "Rokok",
                     "unit": "BKS",
                     "total_trxs": 10,
                     "total_qty": 20,
                     "total_sales": 600000.0,
                     "total_cogs": 500000.0,
                     "margin_amount": 100000.0,
                     "margin_percent": 16.67,
                     "std": 0.32,
                     "spd": 19354.84,
                     "contribution_pct": 100.0
                 }
             ]
         }), \
         patch("desktop.views.report_sales_view.api_client.get_categories", return_value=[{"id": 1, "name": "Rokok"}, {"id": 2, "name": "Minuman"}]), \
         patch("desktop.views.report_sales_view.api_client.get_customers", return_value=[]), \
         patch("desktop.views.report_sales_view.api_client.get_shift_history", return_value=[]):

        view = ReportSalesView(root, initial_mode="items")
        assert view.report_mode == "items"
        assert hasattr(view, "cb_category")
        assert "total_trxs" in view.tree["columns"]
        assert "total_cogs" in view.tree["columns"]
        assert "margin_amount" in view.tree["columns"]
        assert "margin_percent" in view.tree["columns"]
        assert "std" in view.tree["columns"]
        assert "spd" in view.tree["columns"]

        # Check KPI summary update for standardized 7 cards
        view._update_kpi_cards_from_summary({
            "grand_total_gross_sales": 650000.0,
            "grand_total_sales": 600000.0,
            "grand_total_discount": 50000.0,
            "grand_total_cogs": 500000.0,
            "grand_total_margin": 100000.0,
            "avg_margin_pct": 16.67,
            "total_qty": 20,
            "total_trxs": 10,
            "unique_customers": 8,
            "period_spd": 19354.84,
            "period_std": 0.32
        })
        assert "650.000" in view.kpi_gross_sales.cget("text")
        assert "600.000" in view.kpi_total_sales.cget("text")
        assert "100.000" in view.kpi_total_margin.cget("text")
        assert "10 Transaksi" in view.kpi_total_trxs.cget("text")
        assert "20 Pcs" in view.kpi_total_qty.cget("text")
        assert "8 Pelanggan" in view.kpi_total_cust.cget("text")
        assert "SPD" in view.kpi_speed.cget("text")


def test_api_and_gui_kpi_identical_across_modes(client_with_token, root):
    client, headers = client_with_token

    # 1. Pastikan kedua endpoint API (/transactions/summary dan /transactions/items-summary)
    # menghasilkan angka agregat ringkasan yang sama pada periode yang sama
    res_summary = client.get(
        "/api/pos/transactions/summary?store_id=1&start_date=2026-08-01&end_date=2026-08-31",
        headers=headers
    )
    assert res_summary.status_code == 200
    sum_data = res_summary.json()

    res_items = client.get(
        "/api/pos/transactions/items-summary?store_id=1&start_date=2026-08-01&end_date=2026-08-31&page=1&limit=50",
        headers=headers
    )
    assert res_items.status_code == 200
    items_data = res_items.json()

    # Periksa kesamaan nilai antar kedua endpoint termasuk gross sales
    assert sum_data["gross_sales"] == items_data["gross_sales"]
    assert sum_data["total_sales"] == items_data["total_sales"]
    assert sum_data["total_cogs"] == items_data["total_cogs"]
    assert sum_data["total_margin"] == items_data["total_margin"]
    assert sum_data["total_qty"] == items_data["total_qty"]
    assert sum_data["total_trxs"] == items_data["total_trxs"]
    assert sum_data["period_days"] == items_data["period_days"]
    assert sum_data["period_spd"] == items_data["period_spd"]
    assert sum_data["period_std"] == items_data["period_std"]

    # 2. Pastikan GUI ReportSalesView merender 7 kartu KPI dengan teks yang sama persis
    # di ketiga mode: summary, details, dan items
    mock_common_summary = sum_data
    with patch("desktop.views.report_sales_view.api_client.get_pos_transactions_summary", return_value=mock_common_summary), \
         patch("desktop.views.report_sales_view.api_client.get_pos_transactions", return_value={"total_count": 0, "items": []}), \
         patch("desktop.views.report_sales_view.api_client.get_pos_transactions_details", return_value={"total_count": 0, "items": []}), \
         patch("desktop.views.report_sales_view.api_client.get_pos_sales_by_items", return_value={"total_count": 0, "items": [], **mock_common_summary}), \
         patch("desktop.views.report_sales_view.api_client.get_categories", return_value=[]), \
         patch("desktop.views.report_sales_view.api_client.get_customers", return_value=[]), \
         patch("desktop.views.report_sales_view.api_client.get_shift_history", return_value=[]):

        view = ReportSalesView(root, initial_mode="summary")
        view._update_kpi_cards_from_summary(mock_common_summary)

        # Simpan nilai KPI mode 1 (summary)
        kpi1_gross = view.kpi_gross_sales.cget("text")
        kpi1_sales = view.kpi_total_sales.cget("text")
        kpi1_margin = view.kpi_total_margin.cget("text")
        kpi1_trxs = view.kpi_total_trxs.cget("text")
        kpi1_qty = view.kpi_total_qty.cget("text")
        kpi1_cust = view.kpi_total_cust.cget("text")
        kpi1_speed = view.kpi_speed.cget("text")

        # Beralih ke mode 2 (details)
        view.set_report_mode("details")
        view._update_kpi_cards_from_summary(mock_common_summary)
        assert view.kpi_gross_sales.cget("text") == kpi1_gross
        assert view.kpi_total_sales.cget("text") == kpi1_sales
        assert view.kpi_total_margin.cget("text") == kpi1_margin
        assert view.kpi_total_trxs.cget("text") == kpi1_trxs
        assert view.kpi_total_qty.cget("text") == kpi1_qty
        assert view.kpi_total_cust.cget("text") == kpi1_cust
        assert view.kpi_speed.cget("text") == kpi1_speed

        # Beralih ke mode 3 (items)
        view.set_report_mode("items")
        view._update_kpi_cards_from_summary(mock_common_summary)
        assert view.kpi_gross_sales.cget("text") == kpi1_gross
        assert view.kpi_total_sales.cget("text") == kpi1_sales
        assert view.kpi_total_margin.cget("text") == kpi1_margin
        assert view.kpi_total_trxs.cget("text") == kpi1_trxs
        assert view.kpi_total_qty.cget("text") == kpi1_qty
        assert view.kpi_total_cust.cget("text") == kpi1_cust
        assert view.kpi_speed.cget("text") == kpi1_speed


def test_api_client_get_pos_transactions_details_accepts_category():
    """Memastikan get_pos_transactions_details & get_all_pos_transactions_details menerima category_name dan category_id tanpa TypeError."""
    from desktop.api_client import api_client

    with patch.object(api_client, "request", return_value={"total_count": 0, "items": []}) as mock_req:
        res = api_client.get_pos_transactions_details(
            store_id=1, start_date="2026-08-01", end_date="2026-08-31",
            customer_name="Umum", shift_number="260801U00101",
            category_name="Makanan", category_id=5,
            q="snack", page=1, limit=50
        )
        assert res == {"total_count": 0, "items": []}
        mock_req.assert_called_once()
        call_args = mock_req.call_args
        assert call_args[0][0] == "GET"
        assert call_args[0][1] == "/api/pos/transactions/details"
        params = call_args[1]["params"]
        assert params["category_name"] == "Makanan"
        assert params["category_id"] == 5
        assert params["store_id"] == 1
        assert params["q"] == "snack"





