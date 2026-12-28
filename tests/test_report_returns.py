import pytest
import tkinter as tk
from unittest.mock import MagicMock, patch
from datetime import date, timedelta
from decimal import Decimal
from fastapi.testclient import TestClient

from main import app
from desktop.views.report_sales_return_view import ReportSalesReturnView, SalesReturnDetailModal
from desktop.views.report_purchase_return_view import ReportPurchaseReturnView, PurchaseReturnDetailModal
from app.database import SessionLocal
from app.models import (
    WarehouseStore, User, Product, StockMovement, MovementTypeEnum,
    PurchaseReturn, PurchaseReturnDetail, Supplier, GoodsReceipt,
    SalesReturn, SalesReturnDetail
)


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
    raise RuntimeError("Failed to obtain admin auth token in test_report_returns fixture")


def test_api_sales_returns_endpoint(client_with_token):
    """Test endpoint GET /api/pos/returns."""
    client, headers = client_with_token

    # 1. Pastikan minimal ada 1 dokumen retur penjualan
    with SessionLocal() as db:
        store = db.query(WarehouseStore).first()
        user = db.query(User).filter(User.username == "admin").first()
        prod = db.query(Product).first()

        ret = db.query(SalesReturn).first()
        if not ret:
            ret = SalesReturn(
                return_no="SRET-20260831-0001",
                store_id=store.id,
                user_id=user.id,
                return_date=date.today(),
                total_amount=30000.0,
                reason="Barang Cacat Fisik",
                notes="Retur Penjualan Nota #TRX-TEST-001. Alasan: Barang Cacat Fisik",
                status="COMPLETED"
            )
            db.add(ret)
            db.commit()
            db.refresh(ret)

            det = SalesReturnDetail(
                return_id=ret.id,
                product_id=prod.id,
                return_qty=2,
                sell_price=15000.0,
                subtotal=30000.0,
                reason="Barang Cacat Fisik"
            )
            db.add(det)
            db.commit()

        store_id = store.id

    # 2. Panggil GET /api/pos/returns
    res = client.get(f"/api/pos/returns?store_id={store_id}", headers=headers)
    assert res.status_code == 200, res.text
    data = res.json()
    assert isinstance(data, list)
    assert len(data) >= 1
    sample = data[0]
    assert "movement_no" in sample
    assert "transaction_no" in sample
    assert "product_name" in sample
    assert "return_qty" in sample
    assert "refund_subtotal" in sample
    assert "reason" in sample


def test_api_purchase_returns_endpoint_with_filters(client_with_token):
    """Test endpoint GET /api/procurement/returns dengan filter tanggal dan pencarian."""
    client, headers = client_with_token

    with SessionLocal() as db:
        store = db.query(WarehouseStore).first()
        user = db.query(User).filter(User.username == "admin").first()
        supp = db.query(Supplier).first()
        prod = db.query(Product).first()

        ret = db.query(PurchaseReturn).filter(PurchaseReturn.return_no == "RET-TEST-FILTER-001").first()
        if not ret:
            ret = PurchaseReturn(
                return_no="RET-TEST-FILTER-001",
                store_id=store.id,
                supplier_id=supp.id,
                return_date=date.today(),
                total_amount=100000.0,
                reason="Kemasan Rusak",
                notes="Retur langsung ke supplier",
                user_id=user.id
            )
            db.add(ret)
            db.commit()
            db.refresh(ret)

            det = PurchaseReturnDetail(
                return_id=ret.id,
                product_id=prod.id,
                return_qty=2,
                buy_price=50000.0,
                subtotal=100000.0,
                reason="Kemasan Rusak"
            )
            db.add(det)
            db.commit()

        store_id = store.id

    # Panggil GET /api/procurement/returns dengan start_date & q
    today_str = date.today().strftime("%Y-%m-%d")
    res = client.get(f"/api/procurement/returns?store_id={store_id}&start_date={today_str}&q=RET-TEST-FILTER", headers=headers)
    assert res.status_code == 200, res.text
    data = res.json()
    assert isinstance(data, list)
    assert len(data) >= 1
    sample = data[0]
    assert "return_no" in sample
    assert "supplier_name" in sample
    assert "items" in sample


def test_report_sales_return_gui_instantiation_and_filtering(root):
    """Test inisialisasi GUI ReportSalesReturnView dan penghitungan KPI (server-side pagination)."""
    mock_app = MagicMock()
    mock_app.current_user = {"id": 1, "username": "admin", "role": "Admin"}

    def _run_now(task_fn, on_done=None, on_error=None, root=None, on_complete=None, **_kwargs):
        try:
            res = task_fn()
            if on_done:
                on_done(res)
        except Exception as e:
            if on_error:
                on_error(e)

    sample_returns = [
        {
            "id": 1,
            "movement_no": "RET-001",
            "transaction_no": "TRX-001",
            "created_at": "2026-08-31 10:00:00",
            "product_name": "Beras Ramos 5Kg",
            "barcode": "8997012300050",
            "return_qty": 2,
            "unit": "SAK",
            "unit_price": 76000.0,
            "refund_subtotal": 152000.0,
            "payment_method": "CASH",
            "cashier_name": "Admin Toko",
            "reason": "Kemasan Sobek"
        },
        {
            "id": 2,
            "movement_no": "RET-002",
            "transaction_no": "TRX-002",
            "created_at": "2026-08-31 11:00:00",
            "product_name": "Minyak Goreng 2L",
            "barcode": "8991234567890",
            "return_qty": 1,
            "unit": "POUCH",
            "unit_price": 35000.0,
            "refund_subtotal": 35000.0,
            "payment_method": "QRIS",
            "cashier_name": "Admin Toko",
            "reason": "Salah Varian"
        }
    ]

    def _returns_side_effect(**kwargs):
        is_minyak = bool(kwargs.get("q")) and "minyak" in (kwargs.get("q") or "").lower()
        if kwargs.get("summary"):
            if is_minyak:
                return {"total_count": 1, "total_qty": 1, "total_amount": 35000.0}
            return {"total_count": 2, "total_qty": 3, "total_amount": 187000.0}
        if is_minyak:
            return {"total_count": 1, "items": [sample_returns[1]]}
        return {"total_count": 2, "items": sample_returns}

    with patch("desktop.views.report_sales_return_view.api_client.get_sales_returns", side_effect=_returns_side_effect), \
         patch("desktop.views.report_sales_return_view.run_in_background", side_effect=_run_now):
        view = ReportSalesReturnView(root, mock_app)
        view.apply_filter()

        # Verifikasi KPI dihitung dengan tepat
        assert view.kpi_cards["total_count"].cget("text") == "2 Transaksi"
        assert view.kpi_cards["total_qty"].cget("text") == "3 Unit / PCS"
        assert "187.000" in view.kpi_cards["total_refund"].cget("text")

        # Verifikasi isi Treeview
        children = view.tree.get_children()
        assert len(children) == 2

        # Verifikasi Detail Modal dapat diinstansiasi
        modal = SalesReturnDetailModal(view, sample_returns[0])
        assert modal.winfo_exists()
        modal.destroy()

        # Pencarian (diffilter server-side, simulasi lewat respons)
        view.ent_search.delete(0, "end")
        view.ent_search.insert(0, "Minyak")
        view.apply_filter()
        assert len(view.tree.get_children()) == 1
        assert view.kpi_cards["total_count"].cget("text") == "1 Transaksi"


def test_report_purchase_return_gui_instantiation_and_filtering(root):
    """Test inisialisasi GUI ReportPurchaseReturnView dan penghitungan KPI (server-side pagination)."""
    mock_app = MagicMock()
    mock_app.current_user = {"id": 1, "username": "admin", "role": "Admin"}

    def _run_now(task_fn, on_done=None, on_error=None, root=None, on_complete=None, **_kwargs):
        try:
            res = task_fn()
            if on_done:
                on_done(res)
        except Exception as e:
            if on_error:
                on_error(e)

    sample_suppliers = [{"id": 1, "name": "PT Indofood", "code": "IND"}]
    sample_returns = [
        {
            "id": 1,
            "return_no": "RET-20260831-0001",
            "return_date": "2026-08-31",
            "receipt_no": "BPB-001",
            "supplier_id": 1,
            "supplier_name": "PT Indofood",
            "total_amount": 250000.0,
            "reason": "Expired Terlalu Dekat",
            "processed_by": "Admin Toko",
            "items": [
                {
                    "product_id": 10,
                    "product_name": "Indomie Goreng 85g",
                    "barcode": "8999999001",
                    "return_qty": 50,
                    "unit": "BKS",
                    "buy_price": 5000.0,
                    "subtotal": 250000.0,
                    "reason": "Expired Terlalu Dekat"
                }
            ]
        }
    ]

    def _returns_side_effect(**kwargs):
        if kwargs.get("summary"):
            return {"total_count": 1, "total_qty": 50, "total_amount": 250000.0}
        return {"total_count": 1, "items": sample_returns}

    with patch("desktop.views.report_purchase_return_view.api_client.get_purchase_returns", side_effect=_returns_side_effect), \
         patch("desktop.views.report_purchase_return_view.api_client.get_suppliers", return_value=sample_suppliers), \
         patch("desktop.views.report_purchase_return_view.run_in_background", side_effect=_run_now):
        view = ReportPurchaseReturnView(root, mock_app)
        view.apply_filter()

        # Verifikasi KPI
        assert view.kpi_cards["total_count"].cget("text") == "1 Dokumen"
        assert view.kpi_cards["total_qty"].cget("text") == "50 Unit / PCS"
        assert "250.000" in view.kpi_cards["total_amount"].cget("text")

        # Verifikasi Treeview
        assert len(view.tree.get_children()) == 1

        # Verifikasi Detail Modal
        modal = PurchaseReturnDetailModal(view, sample_returns[0])
        assert modal.winfo_exists()
        modal.destroy()


def test_report_stock_card_gui_instantiation(root):
    """Test inisialisasi GUI ReportStockCardView sebagai tab laporan utama."""
    from desktop.views.report_stock_card_view import ReportStockCardView

    mock_app = MagicMock()
    mock_app.current_user = {"id": 1, "username": "admin", "role": "Admin"}

    sample_prods = [{"id": 1, "barcode": "8991001", "name": "Beras Ramos 5kg", "unit": "SAK"}]
    sample_card = {
        "product": {"id": 1, "barcode": "8991001", "name": "Beras Ramos 5kg", "unit": "SAK", "category_name": "Sembako", "buy_price": 60000, "sell_price": 75000},
        "opening_balance": 10,
        "total_in": 5,
        "total_out": 2,
        "closing_balance": 13,
        "total_cost_value": 780000.0,
        "movements": [
            {
                "created_at": "2026-08-31 09:00:00",
                "reference_no": "GR-001",
                "movement_type_display": "Penerimaan Barang (BPB)",
                "qty_in": 5,
                "qty_out": 0,
                "running_balance": 15,
                "processed_by": "Admin Toko",
                "notes": "Penerimaan BPB #GR-001"
            }
        ]
    }

    with patch("desktop.views.report_stock_card_view.api_client.get_products", return_value=sample_prods), \
         patch("desktop.views.report_stock_card_view.api_client.get_stock_card", return_value=sample_card):
        view = ReportStockCardView(root, mock_app)
        view.products = sample_prods
        view.card_data = sample_card
        view._render_card()

        assert "10 SAK" in view.kpi_opening.cget("text")
        assert "+5 SAK" in view.kpi_in.cget("text")
        assert "-2 SAK" in view.kpi_out.cget("text")
        assert "13 SAK" in view.kpi_closing.cget("text")
        assert len(view.tree.get_children()) == 1


def test_report_movement_summary_gui_instantiation(root):
    """Test inisialisasi GUI ReportMovementSummaryView sebagai tab laporan utama."""
    from desktop.views.report_movement_summary_view import ReportMovementSummaryView

    mock_app = MagicMock()
    mock_app.current_user = {"id": 1, "username": "admin", "role": "Admin"}

    sample_summary = [
        {
            "product_id": 1,
            "product_barcode": "8991001",
            "product_name": "Beras Ramos 5kg",
            "opening_qty": 10,
            "purchase_qty": 5,
            "sales_return_qty": 0,
            "opname_surplus_qty": 0,
            "total_in_qty": 5,
            "sales_qty": 2,
            "purchase_return_qty": 0,
            "damage_loss_qty": 0,
            "opname_deficit_qty": 0,
            "total_out_qty": 2,
            "closing_qty": 13,
            "unit": "SAK",
            "total_cost_value": 780000.0
        }
    ]

    with patch("desktop.views.report_movement_summary_view.api_client.get_monthly_stock_balances", return_value=sample_summary):
        view = ReportMovementSummaryView(root, mock_app)
        view.raw_data = sample_summary
        view._filter_table()

        assert view.kpi_opening.cget("text") == "10"
        assert view.kpi_in.cget("text") == "+5"
        assert view.kpi_out.cget("text") == "-2"
        assert view.kpi_closing.cget("text") == "13"
        assert len(view.tree.get_children()) == 1

        # Test toggle show_rp_var: Nilai (Rp) / LPPTK
        view.show_rp_var.set(True)
        view._on_toggle_rp_display()
        assert "Rp" in view.tree.heading("opening", "text")
        assert "Rp" in view.tree.heading("p_qty", "text")
        item_vals = view.tree.item(view.tree.get_children()[0], "values")
        assert "Rp" in str(item_vals[3])

        # Toggle back to Qty
        view.show_rp_var.set(False)
        view._on_toggle_rp_display()
        assert view.tree.heading("opening", "text") == "Awal"
        assert view.kpi_opening.cget("text") == "10"


def test_report_kkso_gui_instantiation(root):
    """Test inisialisasi GUI ReportKKSOView sebagai tab laporan utama."""
    from desktop.views.report_kkso_view import ReportKKSOView

    mock_app = MagicMock()
    mock_app.current_user = {"id": 1, "username": "admin", "role": "Admin"}

    sample_sessions = [
        {
            "id": 1,
            "opname_no": "KKSO-20260831-001",
            "store_name": "Toko Utama",
            "opname_type": "FULL_STORE",
            "total_items": 100,
            "counted_items": 100,
            "total_diff_qty": -2,
            "total_diff_amount": -50000.0,
            "status": "FINALIZED",
            "start_time": "2026-08-31T08:00:00Z",
            "end_time": "2026-08-31T09:00:00Z",
            "created_by_name": "Admin Toko",
            "finalized_by_name": "Supervisor Toko"
        }
    ]

    with patch("desktop.views.report_kkso_view.api_client.get_stock_opname_sessions", return_value=sample_sessions):
        view = ReportKKSOView(root, mock_app)
        view.sessions = sample_sessions
        view._render_table()

        assert view.kpi_total_sessions.cget("text") == "1 Sesi"
        assert view.kpi_finalized_sessions.cget("text") == "1 Sesi"
        assert view.kpi_total_items.cget("text") == "100 Item"
        assert len(view.tree.get_children()) == 1


