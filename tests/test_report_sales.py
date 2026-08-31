import pytest
import os
import tempfile
import tkinter as tk
from datetime import date, datetime
from fastapi.testclient import TestClient
from unittest.mock import patch, MagicMock

from main import app
from desktop.views.report_sales_view import ReportSalesView, SalesDetailModal

@pytest.fixture(scope="module")
def root():
    r = tk.Tk()
    r.withdraw()
    yield r
    try:
        r.destroy()
    except Exception:
        pass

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
    assert modal.btn_reprint.cget("text") == "🖨️ Cetak Ulang Struk"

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
            assert os.path.exists(test_file)
            assert os.path.getsize(test_file) > 1000
