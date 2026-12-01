import pytest
from types import MethodType
from unittest.mock import MagicMock, patch
from app.permissions_registry import (
    DEFAULT_ROLE_PERMISSIONS,
    get_default_role_permissions,
    APP_MODULE_PERMISSIONS
)
from desktop.main_window import MainWindow
from desktop.navigation_registry import LazyViewRegistry


def _make_mock_main_window(**attrs):
    mock_win = MagicMock(spec=MainWindow)
    mock_win._open_default_home_view = MethodType(MainWindow._open_default_home_view, mock_win)
    mock_win.close_pos_view = MethodType(MainWindow.close_pos_view, mock_win)
    for k, v in attrs.items():
        setattr(mock_win, k, v)
    return mock_win


def _all_label_texts(widget):
    """Kumpulkan teks semua Label di bawah widget (untuk memeriksa pintasan yang tampil)."""
    import tkinter as tk

    texts = []
    for child in widget.winfo_children():
        if isinstance(child, tk.Label):
            texts.append(child.cget("text"))
        texts.extend(_all_label_texts(child))
    return texts


def test_cashier_has_dashboard_analytics_default_permission():
    """Memastikan permission 'dashboard_analytics' aktif secara default untuk role Cashier."""
    # 1. Dari APP_MODULE_PERMISSIONS
    dash_perm = next((p for p in APP_MODULE_PERMISSIONS if p["key"] == "dashboard_analytics"), None)
    assert dash_perm is not None
    assert "Cashier" in dash_perm.get("default_roles", [])

    # 2. Dari get_default_role_permissions
    cashier_perms = get_default_role_permissions("Cashier")
    assert "dashboard_analytics" in cashier_perms

    # 3. Dari DEFAULT_ROLE_PERMISSIONS
    assert "dashboard_analytics" in DEFAULT_ROLE_PERMISSIONS["Cashier"]


def test_login_success_defaults_to_dashboard():
    """Memastikan kasir atau user yang login diarahkan ke dashboard sebagai halaman default, bukan POS."""
    mock_win = _make_mock_main_window(views={}, has_permission=lambda keys: True)

    cashier_user = {
        "id": 2,
        "username": "kasir1",
        "role": "Cashier",
        "permissions": ["pos", "dashboard_analytics"]
    }

    MainWindow._on_login_success(mock_win, cashier_user)

    mock_win.switch_to_tab.assert_called_with("dashboard")


def test_refresh_active_shift_does_not_eagerly_instantiate_pos():
    """Memastikan refresh_active_shift tidak memicu LazyViewRegistry menginstansiasi POSView saat login."""
    mock_win = MagicMock(spec=MainWindow)
    mock_registry = MagicMock(spec=LazyViewRegistry)
    mock_registry.is_instantiated.return_value = False
    mock_win.views = mock_registry
    mock_win.winfo_exists.return_value = True
    mock_win.active_view_key = "dashboard"
    mock_win.lbl_shift_badge = MagicMock()
    mock_win._update_statusbar_user = MagicMock()

    # Panggil refresh_active_shift dengan mock run_in_background
    with patch("desktop.main_window.run_in_background") as mock_bg:
        with patch("desktop.main_window.client_config", {"station_id": "POS-01", "store_id": 1}):
            MainWindow.refresh_active_shift(mock_win)
            assert mock_bg.called
            on_done = mock_bg.call_args[1]["on_done"]
            on_done({"has_active_shift": True, "shift": {"shift_number": "SH-01", "register_no": "POS-01"}})

    # Verifikasi bahwa is_instantiated('pos') dicek dan mock_registry['pos'] TIDAK pernah diakses (__getitem__)
    mock_registry.is_instantiated.assert_any_call("pos")
    mock_registry.__getitem__.assert_not_called()


def test_close_active_view_and_pos_route_to_dashboard():
    """Memastikan penutupan view dan layar POS mengarahkan kembali ke dashboard."""
    mock_win = _make_mock_main_window(
        current_user={"id": 2, "role": "Cashier"},
        active_view_key="report_sales",
        has_permission=lambda keys: "dashboard_analytics" in keys or "pos" in keys,
    )

    MainWindow.close_active_view(mock_win)
    mock_win.switch_to_tab.assert_called_with("dashboard")

    mock_win.switch_to_tab.reset_mock()
    mock_win.is_kiosk_mode = False
    MainWindow.close_pos_view(mock_win)
    mock_win.switch_to_tab.assert_called_with("dashboard")


def test_pos_view_promo_polling_only_when_pos_active():
    """Memastikan _start_promo_polling tidak menembak API promosi jika POSView di background."""
    from desktop.views.pos_view import POSView

    pos = POSView.__new__(POSView)
    mock_app = MagicMock()
    mock_app.current_user = {"id": 1, "username": "admin"}
    mock_app.active_view_key = "dashboard"  # Tab aktif adalah dashboard, bukan pos!
    pos.main_app = mock_app
    pos.load_active_promotions = MagicMock()
    pos.after = MagicMock(return_value="timer-123")

    with patch("desktop.views.pos_view.api_client") as mock_api:
        mock_api.token = "valid-token"
        mock_api.is_maintenance_busy = False
        with patch("desktop.views.pos_view.is_widget_alive", return_value=True):
            POSView._start_promo_polling(pos)

    # Verifikasi bahwa load_active_promotions TIDAK dipanggil karena active_view_key != 'pos'
    pos.load_active_promotions.assert_not_called()
    assert pos._promo_poll_timer == "timer-123"


def test_lazy_view_registry_get_does_not_instantiate():
    """Memastikan LazyViewRegistry.get() tidak memicu instansiasi on-demand."""
    from desktop.navigation_registry import LazyViewRegistry
    mock_stack = MagicMock()
    mock_win = MagicMock()
    registry = LazyViewRegistry(mock_stack, mock_win)

    assert registry.is_instantiated("pos") is False
    val = registry.get("pos")
    assert val is None
    assert registry.is_instantiated("pos") is False
    assert "pos" not in registry._instances


def test_dashboard_summary_backend_cashier_redaction():
    """Memastikan backend /api/dashboard/summary menyembunyikan metrik sensitif laba/HPP untuk role Kasir."""
    from app.routers.dashboard_router import get_dashboard_summary
    from app.models import User, Role, ShiftLog, ShiftStatusEnum, Transaction, PaymentMethodEnum
    import app.database as database
    from datetime import datetime

    with database.SessionLocal() as db:
        # Cari atau buat role Cashier
        cashier_role = db.query(Role).filter(Role.name == "Cashier").first()
        if not cashier_role:
            cashier_role = Role(id=999, name="Cashier", description="Kasir Toko")
            db.add(cashier_role)
            db.commit()

        # Buat user kasir test
        cashier_user = db.query(User).filter(User.username == "test_cashier_dash").first()
        if not cashier_user:
            cashier_user = User(
                username="test_cashier_dash",
                password_hash="fake",
                full_name="Kasir Testing",
                role_id=cashier_role.id,
                is_active=True
            )
            db.add(cashier_user)
            db.commit()

        # Buat shift aktif kasir
        active_shift = db.query(ShiftLog).filter(
            ShiftLog.user_id == cashier_user.id,
            ShiftLog.status == ShiftStatusEnum.OPEN
        ).first()
        if not active_shift:
            active_shift = ShiftLog(
                shift_number="SH-KASIR-01",
                user_id=cashier_user.id,
                store_id=1,
                register_no="POS-01",
                initial_cash_float=150000.0,
                status=ShiftStatusEnum.OPEN
            )
            db.add(active_shift)
            db.commit()

        res = get_dashboard_summary(store_id=1, period="today", current_user=cashier_user, db=db)

        # Verifikasi proteksi privasi finansial untuk kasir
        assert res["is_manager"] is False
        assert res["net_profit"] is None
        assert res["total_cogs"] is None
        assert res["gross_profit"] is None
        assert res["gross_margin_pct"] is None
        assert res["operating_expenses"] is None
        assert res["sales_growth_pct"] is None
        assert res["trx_growth_pct"] is None
        assert res["expiring_soon_count"] is None

        # Verifikasi keberadaan info shift kasir aktif
        assert res["cashier_shift"] is not None
        assert res["cashier_shift"]["shift_number"] == active_shift.shift_number
        assert res["cashier_shift"]["starting_cash"] == 150000.0


def test_desktop_dashboard_view_ui_role_adaptation():
    """Memastikan DashboardView di desktop secara dinamis menyesuaikan tampilan antara Admin dan Kasir."""
    from desktop.views.dashboard_view import DashboardView
    import tkinter as tk

    try:
        root = tk.Tk()
        root.withdraw()
    except Exception:
        pytest.skip("Tkinter display tidak tersedia di headless test")

    try:
        # 1. Skenario Kasir
        mock_cashier_app = MagicMock()
        mock_cashier_app.current_user = {
            "id": 2,
            "username": "kasir_siti",
            "role": "Cashier",
            "is_manager": False,
            "permissions": ["pos", "dashboard_analytics", "pos_return", "shift_open", "shift_close", "shift_cash_move"]
        }
        mock_cashier_app.has_permission = lambda perm: perm in mock_cashier_app.current_user["permissions"] or (isinstance(perm, list) and any(p in mock_cashier_app.current_user["permissions"] for p in perm))

        dash_cashier = DashboardView(root, mock_cashier_app)
        assert dash_cashier._is_manager() is False
        assert "today_sales" in dash_cashier.cards
        assert "net_profit" not in dash_cashier.cards
        assert "cashier_shift_title" in dash_cashier.cards
        assert "cashier_shift_sub" in dash_cashier.cards
        assert dash_cashier.chart_canvas is None  # Panel tengah dihilangkan untuk kasir
        assert dash_cashier.category_container is None
        assert dash_cashier.tree_top is None  # Sensitive top product revenue hidden for cashier
        assert dash_cashier.tree_recent is not None
        assert "KASIR PENJUALAN [F1]" in _all_label_texts(dash_cashier.scroll_content)  # Pintasan khusus kasir

        # 2. Skenario Admin / Supervisor
        mock_admin_app = MagicMock()
        mock_admin_app.current_user = {
            "id": 1,
            "username": "admin",
            "role": "Admin",
            "is_manager": True,
            "permissions": ["*"]
        }
        mock_admin_app.has_permission = lambda perm: True

        dash_admin = DashboardView(root, mock_admin_app)
        assert dash_admin._is_manager() is True
        assert "today_sales" in dash_admin.cards
        assert "net_profit" in dash_admin.cards
        assert "net_profit_sub" in dash_admin.cards
        assert dash_admin.tree_top is not None  # Tabel produk terlaris ditampilkan untuk Admin/Supervisor
        assert dash_admin.tree_recent is None  # Tabel transaksi terakhir kasir disembunyikan untuk Admin/Supervisor
        assert "KASIR PENJUALAN [F1]" not in _all_label_texts(dash_admin.scroll_content)  # Tanpa pintasan kasir

        # 3. Skenario role kustom: level manajerial mengikuti flag is_manager dari tabel roles
        mock_custom_app = MagicMock()
        mock_custom_app.current_user = {
            "id": 3,
            "username": "kepala_cabang",
            "role": "Kepala Cabang",
            "is_manager": True,
            "permissions": ["dashboard_analytics"]
        }
        dash_custom = DashboardView(root, mock_custom_app)
        assert dash_custom._is_manager() is True
    finally:
        root.destroy()


