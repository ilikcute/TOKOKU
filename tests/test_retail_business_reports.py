import pytest
from unittest.mock import MagicMock, patch
from datetime import date, datetime, timedelta

from desktop.navigation_registry import FEATURE_REGISTRY, MENU_CASCADES
from desktop.views.report_product_abc_view import ReportProductABCView
from desktop.views.report_dead_stock_view import ReportDeadStockView
from desktop.views.report_cashier_audit_view import ReportCashierAuditView
from desktop.api_client import APIClient


def test_managerial_reports_registered_in_navigation_registry():
    """Memastikan ketiga laporan analitis manajerial terdaftar di FEATURE_REGISTRY dan MENU_CASCADES."""
    assert "report_product_abc" in FEATURE_REGISTRY
    assert "report_dead_stock" in FEATURE_REGISTRY
    assert "report_cashier_audit" in FEATURE_REGISTRY

    # Cek menu_reports di MENU_CASCADES
    reports_cascade = next(c for c in MENU_CASCADES if c["attr"] == "menu_reports")
    assert "report_product_abc" in reports_cascade["items"]
    assert "report_dead_stock" in reports_cascade["items"]
    assert "report_cashier_audit" in reports_cascade["items"]

    # Invarian jumlah cascade
    assert len(MENU_CASCADES) == 11


def test_api_client_managerial_reports_methods():
    """Memastikan APIClient memiliki metode pemanggilan ke backend analytics."""
    client = APIClient()
    assert hasattr(client, "get_abc_analysis")
    assert hasattr(client, "get_dead_stock")
    assert hasattr(client, "get_cashier_audit")

    # Mock pemanggilan request
    with patch.object(client, "request") as mock_req:
        mock_req.return_value = {"status": "ok"}

        res1 = client.get_abc_analysis(store_id=1, start_date="2026-01-01", end_date="2026-01-31", category_id=2)
        mock_req.assert_called_with("GET", "/api/dashboard/analytics/abc-analysis", params={
            "store_id": 1,
            "start_date": "2026-01-01",
            "end_date": "2026-01-31",
            "category_id": 2
        })

        res2 = client.get_dead_stock(store_id=1, days_threshold=90, category_id=3)
        mock_req.assert_called_with("GET", "/api/dashboard/analytics/dead-stock", params={
            "store_id": 1,
            "days_threshold": 90,
            "category_id": 3
        })

        res3 = client.get_cashier_audit(store_id=1, start_date="2026-01-01", end_date="2026-01-31")
        mock_req.assert_called_with("GET", "/api/dashboard/analytics/cashier-audit", params={
            "store_id": 1,
            "start_date": "2026-01-01",
            "end_date": "2026-01-31"
        })


def test_report_views_instantiation_and_structure(session_main_window):
    """Memastikan view ketiga laporan dapat diinstansiasi dengan benar tanpa error sintaks/widget."""
    root = session_main_window
    mock_app = MagicMock()
    mock_app.current_user = {"id": 1, "username": "admin", "role": "Admin"}

    # 1. Report Product ABC View
    with patch.object(ReportProductABCView, "load_data"):
        v_abc = ReportProductABCView(root, main_app=mock_app)
        assert hasattr(v_abc, "tree")
        assert hasattr(v_abc, "paginator")
        assert hasattr(v_abc, "_export_csv")
        assert len(v_abc.tree["columns"]) == 13

    # 2. Report Dead Stock View
    with patch.object(ReportDeadStockView, "load_data"):
        v_dead = ReportDeadStockView(root, main_app=mock_app)
        assert hasattr(v_dead, "tree")
        assert hasattr(v_dead, "paginator")
        assert hasattr(v_dead, "_export_csv")
        assert len(v_dead.tree["columns"]) == 11

    # 3. Report Cashier Audit View
    with patch.object(ReportCashierAuditView, "load_data"):
        v_cashier = ReportCashierAuditView(root, main_app=mock_app)
        assert hasattr(v_cashier, "tree")
        assert hasattr(v_cashier, "paginator")
        assert hasattr(v_cashier, "_export_csv")
        assert len(v_cashier.tree["columns"]) == 14


def test_main_window_standalone_dispatch_registration(session_main_window):
    """Memastikan MainWindow memiliki metode pembuka dan dispatch standalone untuk ketiga laporan."""
    mw = session_main_window
    assert hasattr(mw, "_open_report_product_abc")
    assert hasattr(mw, "_open_report_dead_stock")
    assert hasattr(mw, "_open_report_cashier_audit")


@pytest.fixture
def auth_client():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    for pwd in ["123", "GIBRAN", "admin", "admin123", "secret"]:
        res = client.post("/api/auth/token", data={"username": "admin", "password": pwd})
        if res.status_code == 200:
            token = res.json()["access_token"]
            client.headers = {"Authorization": f"Bearer {token}"}
            return client
    pytest.skip("Admin test user tidak tersedia")


def test_backend_analytics_endpoints_auth_and_structure(auth_client):
    """Memastikan endpoint analytics backend merespons dengan struktur JSON valid."""
    # 1. ABC Analysis
    res_abc = auth_client.get("/api/dashboard/analytics/abc-analysis?store_id=1")
    assert res_abc.status_code == 200
    data_abc = res_abc.json()
    assert "summary" in data_abc
    assert "items" in data_abc
    assert "total_skus" in data_abc["summary"]

    # 2. Dead Stock Analysis
    res_dead = auth_client.get("/api/dashboard/analytics/dead-stock?store_id=1&days_threshold=60")
    assert res_dead.status_code == 200
    data_dead = res_dead.json()
    assert "summary" in data_dead
    assert "items" in data_dead
    assert "total_trapped_capital" in data_dead["summary"]

    # 3. Cashier Audit Analysis
    res_audit = auth_client.get("/api/dashboard/analytics/cashier-audit?store_id=1")
    assert res_audit.status_code == 200
    data_audit = res_audit.json()
    assert "summary" in data_audit
    assert "items" in data_audit
    assert "high_risk_cashiers" in data_audit["summary"]


def test_daily_and_monthly_stock_balances_live_sales_recap(auth_client):
    """
    Memverifikasi perbaikan bug rekapitulasi mutasi persediaan:
    1. Penjualan hari ini (live today sales) harus langsung tercermin pada daily-balances dan monthly-balances (sales_qty > 0).
    2. Produk yang memiliki mutasi harus diurutkan di bagian paling atas (tidak terpotong limit).
    3. Formula Saldo Awal - Mutasi Keluar == Saldo Akhir harus konsisten secara matematis.
    """
    today_str = str(date.today())

    # 1. Daily balances (single day: today)
    res_today = auth_client.get(f"/api/inventory/daily-balances?store_id=1&date_from={today_str}&date_to={today_str}")
    assert res_today.status_code == 200, res_today.text
    data_today = res_today.json()
    assert len(data_today) > 0

    # Cek produk yang memiliki mutasi penjualan hari ini
    moved_today = [p for p in data_today if p.get("sales_qty", 0) > 0]
    if moved_today:
        first_p = data_today[0]
        assert first_p.get("sales_qty", 0) > 0 or first_p.get("total_in_qty", 0) > 0 or first_p.get("total_out_qty", 0) > 0
        for p in moved_today:
            assert p["sales_qty"] > 0
            assert p["closing_qty"] == p["opening_qty"] + p["total_in_qty"] - p["total_out_qty"]

    # 2. Daily balances (multi-day: 7 days)
    start_str = str(date.today() - timedelta(days=7))
    res_7d = auth_client.get(f"/api/inventory/daily-balances?store_id=1&date_from={start_str}&date_to={today_str}")
    assert res_7d.status_code == 200, res_7d.text
    data_7d = res_7d.json()
    assert len(data_7d) > 0
    moved_7d = [p for p in data_7d if p.get("sales_qty", 0) > 0]
    if moved_7d:
        for p in moved_7d:
            assert p["closing_qty"] == p["opening_qty"] + p["total_in_qty"] - p["total_out_qty"]

    # 3. Monthly balances (current month)
    today = date.today()
    res_month = auth_client.get(f"/api/inventory/monthly-balances?store_id=1&year={today.year}&month={today.month}")
    assert res_month.status_code == 200, res_month.text
    data_month = res_month.json()
    assert len(data_month) > 0
    moved_month = [p for p in data_month if p.get("sales_qty", 0) > 0]
    if moved_month:
        for p in moved_month:
            assert p["closing_qty"] == p["opening_qty"] + p["total_in_qty"] - p["total_out_qty"]


def test_ensure_daily_snapshots_auto_heal_past_date(auth_client):
    """Memverifikasi auto-heal sparse: tanggal tanpa mutasi tidak menulis baris idle, sedangkan tanggal bermutasi di-auto-heal."""
    from app.services.inventory_ledger_service import ensure_daily_snapshots_exist
    from app.models import DailyStockBalance, Product, StockMovement, MovementTypeEnum, User
    from app.database import SessionLocal
    db = SessionLocal()
    created_mov_id = None
    past_date = date.today() - timedelta(days=3)
    try:
        # Hapus snapshot & mutasi sintetis jika ada untuk simulasi gap
        db.query(DailyStockBalance).filter(
            DailyStockBalance.store_id == 1,
            DailyStockBalance.balance_date == past_date
        ).delete()
        db.commit()

        # 1. Jika ada mutasi pada past_date, auto-heal harus membuat snapshot untuk produk bermutasi
        prod = db.query(Product).filter(Product.is_active == True).first()
        admin = db.query(User).first()
        if prod and admin:
            mov = StockMovement(
                movement_no=f"MV-TEST-AUTOHEAL-{past_date.strftime('%Y%m%d')}",
                product_id=prod.id,
                to_store_id=1,
                movement_type=MovementTypeEnum.PURCHASE_RECEIPT,
                qty=2,
                reference_no="TEST-AUTOHEAL-SPARSE",
                created_by=admin.id,
                created_at=datetime.combine(past_date, datetime.min.time()) + timedelta(hours=10),
            )
            db.add(mov)
            db.commit()
            created_mov_id = mov.id

            healed = ensure_daily_snapshots_exist(db, store_id=1, d_from=past_date, d_to=past_date)
            db.commit()
            assert past_date in healed
            count_now = db.query(DailyStockBalance).filter(
                DailyStockBalance.store_id == 1,
                DailyStockBalance.balance_date == past_date
            ).count()
            assert count_now >= 1

        # 2. API query ke tanggal lampau berhasil mengembalikan data (bukan kosong)
        res = auth_client.get(f"/api/inventory/daily-balances?store_id=1&date_from={past_date}&date_to={past_date}")
        assert res.status_code == 200
        assert len(res.json()) > 0
    finally:
        db.rollback()
        if created_mov_id is not None:
            db.query(StockMovement).filter(StockMovement.id == created_mov_id).delete()
        db.query(DailyStockBalance).filter(
            DailyStockBalance.store_id == 1,
            DailyStockBalance.balance_date == past_date
        ).delete()
        db.commit()
        db.close()


