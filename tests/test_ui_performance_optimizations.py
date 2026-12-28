"""Regresi & verifikasi logika optimasi performa navigasi UI desktop."""

import pathlib
import time
import tkinter as tk
from unittest.mock import MagicMock, patch

import pytest

from desktop.api_client import _ACTIVE_PUMP_ROOTS, _UI_QUEUE, APIClient, start_ui_pump
from desktop.navigation_registry import LazyViewRegistry, TAB_DEFINITIONS
from desktop.views.table_helper import create_scrolled_treeview


class _FakeResp:
    ok = True
    status_code = 200
    content = b'{"ok": true}'

    def __init__(self, payload=None):
        self._payload = payload if payload is not None else []

    def json(self):
        return self._payload


class _FakeSession:
    def __init__(self):
        self.calls = 0

    def get(self, url, params=None, timeout=None):
        self.calls += 1
        return _FakeResp([])

    def post(self, url, json=None, params=None, timeout=None):
        self.calls += 1
        return _FakeResp({"id": 1})


@pytest.fixture(scope="module")
def root_tk(session_main_window):
    yield session_main_window


def test_table_helper_skips_repeat_autofit_and_bulk_delete_retags(root_tk):
    win = tk.Toplevel(root_tk)
    win.withdraw()
    win.geometry("900x300")
    frame = tk.Frame(win)
    frame.pack(fill="both", expand=True)
    try:
        cols = (
            ("no", "No.", 35, "center"),
            ("name", "Nama Produk", 140, "w"),
            ("qty", "Qty", 50, "center"),
        )
        tree = create_scrolled_treeview(frame, cols)
        tree.insert("", "end", values=(1, "Produk Awal Panjang Sekali", 5))
        win.update_idletasks()
        assert getattr(tree, "_tokoku_fitted_with_rows", False) is True

        with patch("desktop.views.table_helper.autofit_treeview_columns") as mock_fit:
            tree.delete(*tree.get_children())
            for i in range(10):
                tree.insert("", "end", values=(i + 1, f"Item {i}", i))
            win.update_idletasks()
            assert mock_fit.call_count == 0

        children = tree.get_children()
        assert len(children) == 10
        assert "oddrow" in tree.item(children[0], "tags")
        assert "evenrow" in tree.item(children[1], "tags")

        # Partial delete di tengah tetap me-retag baris sisa via after_idle
        tree.delete(children[0])
        win.update_idletasks()
        rem = tree.get_children()
        assert len(rem) == 9
        assert "oddrow" in tree.item(rem[0], "tags")
    finally:
        win.destroy()


def test_lazy_registry_grid_remove_background_warmup(root_tk):
    stack = tk.Frame(root_tk)
    stack.pack(fill="both", expand=True)
    stack.grid_rowconfigure(0, weight=1)
    stack.grid_columnconfigure(0, weight=1)
    stack.grid_propagate(False)
    try:
        assert int(stack.tk.call("grid", "propagate", stack._w)) == 0

        class _DummyA(tk.Frame):
            def __init__(self, parent, main_win):
                super().__init__(parent)

        class _DummyB(tk.Frame):
            def __init__(self, parent, main_win):
                super().__init__(parent)

        fake_app = MagicMock()
        fake_app.active_view_key = "_dummy_a"

        reg = LazyViewRegistry(stack, fake_app)
        with patch.dict(
            TAB_DEFINITIONS,
            {
                "_dummy_a": {"module": "x", "class_name": "_DummyA", "aliases": []},
                "_dummy_b": {"module": "x", "class_name": "_DummyB", "aliases": []},
            },
        ):
            with patch.object(reg, "get_view_class", side_effect=lambda k: _DummyA if k == "_dummy_a" else _DummyB):
                view_a = reg["_dummy_a"]
                assert view_a.winfo_manager() == "grid"

                # Instansiasi background (_warmup) saat _dummy_a aktif harus langsung di-grid_remove
                view_b = reg["_dummy_b"]
                assert view_b.winfo_manager() == ""
    finally:
        stack.destroy()


def test_main_window_switch_to_tab_hides_previous_view(root_tk):
    from desktop.main_window import MainWindow

    stack = tk.Frame(root_tk)
    stack.pack(fill="both", expand=True)
    stack.grid_rowconfigure(0, weight=1)
    stack.grid_columnconfigure(0, weight=1)
    stack.grid_propagate(False)
    try:
        v_a = tk.Frame(stack)
        v_a.grid(row=0, column=0, sticky="nsew")
        v_b = tk.Frame(stack)
        home = tk.Frame(stack)
        home.grid(row=0, column=0, sticky="nsew")

        reg = {"dashboard": v_a, "master_products": v_b}
        fake_win = MagicMock(spec=MainWindow)
        fake_win.current_user = {"id": 1, "role": "Admin", "permissions": ["*"]}
        fake_win.active_shift = None
        fake_win.active_view_key = "dashboard"
        fake_win.views = reg
        fake_win.home_canvas = home
        fake_win.content_topbar = MagicMock(winfo_exists=lambda: True, winfo_ismapped=lambda: True)
        fake_win.view_stack = stack
        fake_win.lbl_current_view_title = MagicMock()
        fake_win.btn_back_home = MagicMock(winfo_ismapped=lambda: False)
        fake_win._guard = MagicMock(return_value=True)
        fake_win.set_topbar_sync_time = MagicMock()

        MainWindow.switch_to_tab(fake_win, "master_products")
        assert fake_win.active_view_key == "master_products"
        assert v_a.winfo_manager() == ""
        assert home.winfo_manager() == ""
        assert v_b.winfo_manager() == "grid"
    finally:
        stack.destroy()


def test_api_client_ttl_cache_units_suppliers_coa_ppn():
    client = APIClient(base_url="http://localhost:9999")
    fake = _FakeSession()
    client.session = fake

    client.get_units(is_active=True)
    client.get_units(is_active=True)
    assert fake.calls == 1
    client.create_unit("PCS", "Pieces")
    client.get_units(is_active=True)
    assert fake.calls == 3

    fake.calls = 0
    client.get_suppliers(is_active=True)
    client.get_suppliers(is_active=True)
    assert fake.calls == 1
    client.create_supplier({"name": "PT Test"})
    client.get_suppliers(is_active=True)
    assert fake.calls == 3

    fake.calls = 0
    client.get_coa(is_active=True)
    client.get_coa(is_active=True)
    assert fake.calls == 1
    client.create_account({"code": "1199", "name": "Kas Uji"})
    client.get_coa(is_active=True)
    assert fake.calls == 3

    # conftest mem-patch get_ppn_config secara autouse; verifikasi di file sumber bahwa cache aktif
    src = (pathlib.Path(__file__).resolve().parents[1] / "desktop" / "api_client.py").read_text(encoding="utf-8")
    assert 'self.request("GET", "/api/settings/ppn", use_cache=True, cache_key="settings:ppn")' in src


def test_ui_pump_frame_budget_and_arity_fallback(root_tk):
    pump_win = tk.Toplevel(root_tk)
    pump_win.withdraw()
    while not _UI_QUEUE.empty():
        try:
            _UI_QUEUE.get_nowait()
        except Exception:
            break

    seen = []

    def _one_arg_cb(val):
        seen.append(val)

    for i in range(12):
        # Kirim 2 args untuk 1-arg callback guna menguji fallback TypeError tanpa inspect.signature
        _UI_QUEUE.put((_one_arg_cb, (i, None)))

    try:
        start_ui_pump(pump_win, interval_ms=5)
        deadline = time.time() + 2.0
        while time.time() < deadline and len(seen) < 12:
            time.sleep(0.01)
            pump_win.update()

        assert seen == list(range(12))
    finally:
        _ACTIVE_PUMP_ROOTS.discard(id(pump_win))
        pump_win.destroy()


def test_report_financial_view_renders_active_tab_lazily(root_tk):
    from desktop.views.report_financial_view import ReportFinancialView

    def _run_now(fn, on_done=None, on_error=None, root=None):
        res = fn()
        if on_done:
            on_done(res)

    mock_win = MagicMock()
    with (
        patch("desktop.views.report_financial_view.api_client") as mock_api,
        patch("desktop.views.report_financial_view.run_in_background", side_effect=_run_now),
    ):
        mock_api.get_stores.return_value = [{"id": 1, "name": "Toko Pusat"}]
        mock_api.get_balance_sheet.return_value = {"assets": {}, "liabilities": {}, "equity": {}, "is_balanced": True}
        mock_api.get_income_statement.return_value = {
            "gross_sales": 0.0, "sales_deductions": {}, "net_sales": 0.0,
            "cogs": 0.0, "gross_profit": 0.0, "operating_expenses": {}, "operating_income": 0.0,
            "other_income": {}, "other_expenses": {}, "net_income": 0.0,
        }
        mock_api.get_equity_statement.return_value = {"year": 2026}
        mock_api.get_cash_flow_statement.return_value = {"operating_activities": {}, "investing_activities": {}, "financing_activities": {}}
        mock_api.get_trial_balance.return_value = {"rows": [], "is_balanced": True}
        mock_api.get_financial_notes.return_value = {"policies": {}, "cash_and_equivalents": {}, "accounts_payable": {}, "accounts_receivable": {}, "inventory_valuation": {}, "adjustments_and_corrections": [], "integrity_checks": {}}

        view = ReportFinancialView(root_tk, mock_win)
        try:
            assert view._rendered_tabs == {0}

            view.notebook.select(1)
            view._render_active_tab()
            assert 1 in view._rendered_tabs
        finally:
            view.destroy()


def test_report_stock_overview_defers_movement_tab_load(root_tk):
    from desktop.views.report_movement_summary_view import ReportMovementSummaryView

    with patch.object(ReportMovementSummaryView, "load_summary_data") as mock_load:
        view = ReportMovementSummaryView(root_tk, MagicMock(), defer_load=True)
        try:
            assert mock_load.call_count == 0
        finally:
            view.destroy()


def test_run_in_background_channel_drops_stale_and_separates_maint_pool(root_tk):
    import threading
    from desktop import api_client as api_mod

    pump_win = tk.Toplevel(root_tk)
    pump_win.withdraw()
    gate = threading.Event()
    delivered = []
    busy_states = []

    def _slow_old():
        gate.wait(timeout=2.0)
        return "old"

    def _fast_new():
        return "new"

    api_mod.set_ui_busy_handler(lambda b: busy_states.append(b))
    baseline_busy = api_mod.get_active_ui_task_count()
    try:
        api_mod.start_ui_pump(pump_win, interval_ms=5)
        api_mod.run_in_background(_slow_old, on_done=lambda r: delivered.append(r), root=pump_win, channel="test:ch1")
        api_mod.run_in_background(_fast_new, on_done=lambda r: delivered.append(r), root=pump_win, channel="test:ch1")
        gate.set()

        deadline = time.time() + 2.5
        while time.time() < deadline and (not delivered or api_mod.get_active_ui_task_count() > baseline_busy):
            time.sleep(0.01)
            pump_win.update()

        assert delivered == ["new"], f"Response usang seharusnya dibuang, didapat: {delivered}"
        assert api_mod.get_active_ui_task_count() == baseline_busy

        # Verifikasi pool maintenance tidak menyentuh _BG_EXECUTOR dan tidak memicu UI busy
        maint_used = []
        with patch.object(api_mod._MAINT_EXECUTOR, "submit", side_effect=lambda fn: maint_used.append(True)):
            api_mod.run_in_background(lambda: "sync", pool="maintenance", channel="test:maint")
        assert maint_used == [True]
        assert api_mod.get_active_ui_task_count() == baseline_busy
    finally:
        api_mod.set_ui_busy_handler(None)
        _ACTIVE_PUMP_ROOTS.discard(id(pump_win))
        pump_win.destroy()


def test_singleton_modal_guard_prevents_double_open(root_tk):
    from desktop.main_window import MainWindow

    created = []
    fake_win = MagicMock(spec=MainWindow)
    fake_win._open_modals = {}
    fake_win._opening_modals = set()
    fake_win._set_busy_cursor = MagicMock()
    fake_win.winfo_exists = lambda: True

    def _make_modal():
        m = tk.Toplevel(root_tk)
        m.withdraw()
        created.append(m)
        return m

    try:
        m1 = MainWindow._open_singleton_modal(fake_win, "test_cfg", _make_modal)
        m2 = MainWindow._open_singleton_modal(fake_win, "test_cfg", _make_modal)
        assert m1 is m2
        assert len(created) == 1

        # Re-entrancy guard saat modal sedang dalam proses inisialisasi
        fake_win._opening_modals.add("test_reentrant")
        assert MainWindow._open_singleton_modal(fake_win, "test_reentrant", _make_modal) is None
        fake_win._opening_modals.discard("test_reentrant")

        # Setelah modal ditutup, klik ulang dapat membuat instance baru
        m1.destroy()
        root_tk.update()
        m3 = MainWindow._open_singleton_modal(fake_win, "test_cfg", _make_modal)
        assert m3 is not m1
        assert len(created) == 2
        m3.destroy()
    finally:
        for m in created:
            try:
                if m.winfo_exists():
                    m.destroy()
            except Exception:
                pass


def test_loading_overlay_instant_show_hide(root_tk):
    from desktop.widgets.loading_overlay import LoadingOverlay

    host = tk.Frame(root_tk)
    host.pack(fill="both", expand=True)
    try:
        t0 = time.perf_counter()
        ov = LoadingOverlay(host)
        ov.show("Membuka Laporan")
        root_tk.update_idletasks()
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        assert ov._visible is True
        assert elapsed_ms < 250.0
        ov.hide()
        assert ov._visible is False
        ov.destroy()
    finally:
        host.destroy()


def test_ensure_local_online_server_spawns_isolated_subprocess(monkeypatch):
    from desktop import local_server

    spawned_cmds = []

    class _FakeProc:
        def __init__(self):
            self.terminated = False
            self._handle = 0

        def poll(self):
            return None if not self.terminated else 0

        def terminate(self):
            self.terminated = True

        def wait(self, timeout=None):
            return 0

    fake_proc = _FakeProc()
    checks = {"n": 0}

    def _fake_online(url):
        checks["n"] += 1
        return checks["n"] >= 2

    def _fake_popen(cmd, **kw):
        spawned_cmds.append(cmd)
        return fake_proc

    orig_proc = local_server._ONLINE_PROC
    orig_att = local_server._BG_SERVER_ATTEMPTED
    monkeypatch.setattr(local_server, "_ONLINE_PROC", None)
    monkeypatch.setattr(local_server, "is_server_online", _fake_online)
    monkeypatch.setattr(local_server, "is_port_in_use", lambda port: False)
    monkeypatch.setattr(local_server, "_attach_to_kill_on_close_job", lambda p: None)
    monkeypatch.setattr(local_server.subprocess, "Popen", _fake_popen)
    try:
        ok = local_server.ensure_local_online_server("http://127.0.0.1:8000", wait_seconds=1.0)
        assert ok is True
        assert len(spawned_cmds) == 1
        assert "--server-only" in spawned_cmds[0]
        assert local_server.has_background_server_attempted() is True

        local_server.stop_background_server()
        assert fake_proc.terminated is True
    finally:
        local_server._ONLINE_PROC = orig_proc
        local_server._BG_SERVER_ATTEMPTED = orig_att


def test_fase2_views_do_not_eager_import_heavy_libraries():
    """Memastikan cold-import view berat tidak lagi menarik openpyxl/qrcode/pymysql/barcode_generator di top-level."""
    import subprocess
    import sys

    code = (
        "import sys; "
        "import desktop.export_helper; "
        "import desktop.views.employee_schedule_view; "
        "import desktop.views.report_financial_view; "
        "import desktop.views.master_product_view; "
        "import desktop.views.database_config_dialog; "
        "import desktop.views.barcode_print_view; "
        "import desktop.views.inventory_view; "
        "leaked = [m for m in ('openpyxl', 'qrcode', 'pymysql', 'desktop.utils.barcode_generator') if m in sys.modules]; "
        "assert not leaked, f'Eager imports leaked: {leaked}'; "
        "assert desktop.export_helper.has_openpyxl() in (True, False)"
    )
    res = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=30)
    assert res.returncode == 0, f"Lazy import check failed:\n{res.stderr}\n{res.stdout}"


def test_fase2_standalone_report_skips_double_fetch_when_init_already_fetches(root_tk):
    """Jika __init__ report sudah memicu run_in_background, open_standalone_report tidak boleh menjadwalkan load_data ganda."""
    from desktop.main_window import MainWindow
    from desktop import api_client as api_mod

    app = root_tk
    load_calls = []

    class _InitFetchingReport(tk.Frame):
        def __init__(self, parent, main_app=None):
            super().__init__(parent)
            # Simulasi __init__ yang sudah memicu fetch UI
            with api_mod._BUSY_LOCK:
                api_mod._BG_SUBMIT_SEQ += 1

        def load_data(self):
            load_calls.append(1)

    win = app.open_standalone_report("test_no_double_fetch", "TEST NO DOUBLE", _InitFetchingReport)
    try:
        assert win is not None
        deadline = time.time() + 0.15
        while time.time() < deadline:
            app.update()
            time.sleep(0.01)
        assert load_calls == [], f"Seharusnya tidak memanggil load_data kedua kali, didapat: {load_calls}"
    finally:
        app._open_report_windows.pop("test_no_double_fetch", None)
        if win and win.winfo_exists():
            win.destroy()


def test_fase2_report_stock_position_uses_server_side_pagination_and_sql_summary(root_tk):
    """ReportStockPositionTab.load_data() harus memanggil get_products paginated (bukan get_all_products 37x)."""
    from desktop.views.report_stock_overview_view import ReportStockPositionTab

    def _run_now(fn, on_done=None, on_error=None, root=None):
        res = fn()
        if on_done:
            on_done(res)

    tab = ReportStockPositionTab(root_tk, MagicMock())
    try:
        with (
            patch("desktop.views.report_stock_overview_view.api_client") as mock_api,
            patch("desktop.views.report_stock_overview_view.run_in_background", side_effect=_run_now),
        ):
            mock_api.get_categories.return_value = [{"id": 1, "name": "Minuman"}]
            mock_api.get_products.return_value = {
                "total_count": 18138,
                "page": 1,
                "limit": 25,
                "total_pages": 726,
                "summary": {
                    "total_sku": 18138,
                    "total_qty": 95000,
                    "total_asset": 250000000.0,
                    "low_stock_count": 120,
                },
                "items": [
                    {
                        "id": 101,
                        "barcode": "8990001",
                        "name": "Air Mineral",
                        "category_name": "Minuman",
                        "unit": "BTL",
                        "total_warehouse_stock": 20,
                        "total_display_stock": 10,
                        "total_stock": 30,
                        "min_warehouse_stock": 5,
                        "buy_price": 2500.0,
                    }
                ],
            }
            tab.load_data()
            mock_api.get_all_products.assert_not_called()
            mock_api.get_products.assert_called_once()
            _, kw = mock_api.get_products.call_args
            assert kw["page"] == 1
            assert kw["limit"] == 25
            assert kw["include_forecasting"] is False
            assert kw["include_stock_summary"] is True
            assert tab.paginator.total_items == 18138
            assert "18.138" in tab.kpi_sku.cget("text")
            assert len(tab.tree.get_children()) == 1
    finally:
        tab.destroy()


def test_fase2_list_products_stock_status_and_sql_summary():
    """Verifikasi SQL filter stock_status (empty/low/safe) & agregat KPI summary di GET /api/products."""
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from app.database import Base
    from app.models import WarehouseStore, Product, ProductStock, User, Role
    from app.routers.product_router import list_products

    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(bind=engine)
    SessionLocal = sessionmaker(bind=engine)
    db = SessionLocal()
    try:
        store = WarehouseStore(code="ST01", name="Toko Utama", is_active=True)
        role_admin = Role(name="Admin", permissions='["*"]')
        role_cashier = Role(name="Kasir", permissions='["pos"]')
        db.add_all([store, role_admin, role_cashier])
        db.flush()

        admin_user = User(username="adm_t", full_name="Admin", password_hash="x", role_id=role_admin.id, is_active=True)
        cashier_user = User(username="ksr_t", full_name="Kasir", password_hash="x", role_id=role_cashier.id, is_active=True)
        p_empty = Product(code="P001", sku="P001", barcode="111", name="Item Habis", buy_price=500, sell_price=1000, min_warehouse_stock=5, is_active=True)
        p_low = Product(code="P002", sku="P002", barcode="222", name="Item Menipis", buy_price=1000, sell_price=2000, min_warehouse_stock=5, is_active=True)
        p_safe = Product(code="P003", sku="P003", barcode="333", name="Item Aman", buy_price=2000, sell_price=3500, min_warehouse_stock=5, is_active=True)
        db.add_all([admin_user, cashier_user, p_empty, p_low, p_safe])
        db.flush()

        db.add_all([
            ProductStock(product_id=p_low.id, warehouse_store_id=store.id, stock_qty=3),
            ProductStock(product_id=p_safe.id, warehouse_store_id=store.id, stock_qty=20),
        ])
        db.commit()

        # 1. All + SQL summary (Admin)
        res_all = list_products(
            store_id=store.id, page=1, limit=25,
            include_forecasting=False, include_stock_summary=True,
            current_user=admin_user, db=db,
        )
        assert res_all["total_count"] == 3
        assert res_all["summary"] == {
            "total_sku": 3,
            "total_qty": 23.0,
            "total_asset": 43000.0,
            "low_stock_count": 2,
        }

        # 2. Filter stock_status: empty / low / safe
        res_empty = list_products(
            store_id=store.id, page=1, limit=25, stock_status="empty",
            include_forecasting=False, include_stock_summary=True,
            current_user=admin_user, db=db,
        )
        assert [it.code for it in res_empty["items"]] == ["P001"]
        assert res_empty["summary"]["total_sku"] == 1

        res_low = list_products(
            store_id=store.id, page=1, limit=25, stock_status="low",
            include_forecasting=False, include_stock_summary=True,
            current_user=admin_user, db=db,
        )
        assert [it.code for it in res_low["items"]] == ["P002"]

        res_safe = list_products(
            store_id=store.id, page=1, limit=25, stock_status="safe",
            include_forecasting=False, include_stock_summary=True,
            current_user=admin_user, db=db,
        )
        assert [it.code for it in res_safe["items"]] == ["P003"]

        # 3. Non-cost user tidak melihat nilai aset (HPP tersamar 0.0)
        res_kasir = list_products(
            store_id=store.id, page=1, limit=25,
            include_forecasting=False, include_stock_summary=True,
            current_user=cashier_user, db=db,
        )
        assert res_kasir["summary"]["total_asset"] == 0.0
    finally:
        db.close()
        engine.dispose()


def test_fase3_no_global_mousewheel_bind_all_in_desktop_views(root_tk):
    """Memastikan tidak ada bind_all/unbind_all('<MouseWheel>') global di desktop/views & bind_local_mousewheel aman."""
    import pathlib
    import re
    from tkinter import ttk
    from desktop.views.modal_helper import bind_local_mousewheel

    views_dir = pathlib.Path(__file__).resolve().parent.parent / "desktop" / "views"
    offenders = []
    for py_file in sorted(views_dir.glob("*.py")):
        src = py_file.read_text(encoding="utf-8", errors="ignore")
        if re.search(r"(?:bind_all|unbind_all)\([^\n]*MouseWheel", src):
            offenders.append(py_file.name)
    assert offenders == [], f"Masih ada bind_all/unbind_all('<MouseWheel>') global: {offenders}"

    # Uji fungsional: binding lokal tidak menyentuh Treeview dan aman setelah destroy
    holder = tk.Frame(root_tk)
    canvas = tk.Canvas(holder)
    inner = tk.Frame(canvas)
    lbl = tk.Label(inner, text="Item")
    lbl.pack()
    tree = ttk.Treeview(inner)
    tree.pack()
    canvas.create_window((0, 0), window=inner, anchor="nw")
    canvas.pack()
    holder.pack()

    bind_local_mousewheel(inner, canvas)
    assert str(lbl) in canvas._local_wheel_ids
    assert str(tree) not in canvas._local_wheel_ids

    holder.destroy()
    root_tk.update_idletasks()
    # Event MouseWheel pada root pasca destroy tidak boleh melempar TclError
    root_tk.event_generate("<MouseWheel>", delta=120)
    root_tk.update_idletasks()


def test_fase3_barcode_print_view_defers_live_mockup_on_load_data(root_tk):
    """BarcodePrintView.load_data() harus menunda _render_live_mockup ke after_idle agar buka tab instan."""
    from desktop.views.barcode_print_view import BarcodePrintView

    view = BarcodePrintView(root_tk, MagicMock())
    rendered = []
    try:
        with patch.object(view, "_render_live_mockup", side_effect=lambda: rendered.append(1)):
            view.load_data()
            # Belum tereksekusi secara sinkron saat load_data() baru kembali
            assert rendered == []
            assert view._mockup_job is not None
            root_tk.update()
            assert rendered == [1]
    finally:
        view.destroy()


def test_fase3_rapid_switch_to_tab_navigation_seq_cancels_stale(root_tk, monkeypatch):
    """Simulasi 5 klik cepat beruntun: _nav_seq membatalkan transisi lama sehingga hanya tab terakhir yang dibangun."""
    import os
    from desktop.main_window import MainWindow
    from desktop.navigation_registry import LazyViewRegistry
    from desktop.widgets.loading_overlay import LoadingOverlay

    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)

    host = tk.Frame(root_tk)
    host.pack(fill="both", expand=True)
    topbar = tk.Frame(root_tk)
    lbl_title = tk.Label(topbar, text="")
    lbl_title.pack(side="left")
    btn_back = tk.Button(topbar, text="Back")
    overlay = LoadingOverlay(host)

    built_tabs = []
    loaded_tabs = []

    def _make_cls(key):
        class _DummyTab(tk.Frame):
            def __init__(self, parent, main_win):
                super().__init__(parent)
                built_tabs.append(key)

            def load_data(self):
                loaded_tabs.append(key)

        return _DummyTab

    fake_win = MagicMock(spec=MainWindow)
    reg = LazyViewRegistry(host, fake_win)
    fake_win.winfo_exists = host.winfo_exists
    fake_win.after = root_tk.after
    fake_win._guard = MagicMock(return_value=True)
    fake_win.current_user = {"role": "Admin"}
    fake_win.active_shift = None
    fake_win.active_view_key = None
    fake_win.views = reg
    fake_win.home_canvas = None
    fake_win.content_topbar = topbar
    fake_win.view_stack = host
    fake_win.lbl_current_view_title = lbl_title
    fake_win.btn_back_home = btn_back
    fake_win._loading_overlay = overlay
    fake_win._set_busy_cursor = MagicMock()
    fake_win._nav_seq = 0
    fake_win.exit_kiosk_mode = MagicMock()

    try:
        with patch.object(reg, "get_view_class", side_effect=_make_cls):
            for tab in ("master_products", "shift", "eod", "eom", "dashboard"):
                MainWindow.switch_to_tab(fake_win, tab)

            deadline = time.time() + 0.5
            while time.time() < deadline and not built_tabs:
                root_tk.update()
                time.sleep(0.01)
            root_tk.update()

        assert built_tabs == ["dashboard"], f"Tab stale ikut terbangun: {built_tabs}"
        assert loaded_tabs == ["dashboard"], f"Loader stale ikut terpanggil: {loaded_tabs}"
        assert fake_win.active_view_key == "dashboard"
        assert overlay._visible is False
    finally:
        overlay.destroy()
        topbar.destroy()
        host.destroy()


def test_fase3_flat_card_frame_compat_and_build_card(root_tk):
    """FlatCardFrame & build_card harus berbasis tk.Frame murni dan mendukung API fg_color/border_color."""
    from desktop.design_system import FlatCardFrame, build_card
    from desktop.styles import BG_SURFACE_CARD, BG_WARNING, BORDER_DEFAULT, COLOR_WARNING

    host = tk.Frame(root_tk)
    try:
        card = build_card(host, fg_color=BG_SURFACE_CARD, border_width=1, border_color=BORDER_DEFAULT)
        assert isinstance(card, FlatCardFrame)
        assert isinstance(card, tk.Frame)
        assert card.cget("fg_color") == BG_SURFACE_CARD
        assert card.cget("border_color") == BORDER_DEFAULT
        assert int(card.cget("border_width")) == 1

        card.configure(fg_color=BG_WARNING, border_color=COLOR_WARNING, border_width=2, corner_radius=6)
        assert card.cget("fg_color") == BG_WARNING
        assert card.cget("border_color") == COLOR_WARNING
        assert int(card.cget("border_width")) == 2
    finally:
        host.destroy()


def test_loading_overlay_floats_centered_without_blanking_screen(root_tk):
    """LoadingOverlay harus mengambang terpusat (~360px) di atas tampilan asli, bukan tirai penuh blank."""
    from desktop.styles import scale_dpi
    from desktop.widgets.loading_overlay import LoadingOverlay, PageStateOverlay

    win = tk.Toplevel(root_tk)
    win.geometry("900x600")
    ent = tk.Entry(win)
    ent.pack()
    ov = LoadingOverlay(win)
    page_ov = PageStateOverlay(win)
    try:
        win.update_idletasks()
        ent.focus_force()
        ov.show("Memuat laporan")
        info = ov.place_info()
        assert str(info.get("relx")) == "0.5"
        assert str(info.get("rely")) == "0.5"
        assert info.get("anchor") == "center"
        assert info.get("relwidth", "") == ""
        assert info.get("relheight", "") == ""
        assert int(info.get("width")) == scale_dpi(360) + 6
        assert ov._visible is True
        assert ov._applied_wait_cursor is True
        assert win.cget("cursor") == "watch"
        # Fokus keyboard tidak berpindah ke overlay
        assert win.focus_get() is not ov and win.focus_get() is not ov.card

        ov.hide()
        assert ov.winfo_manager() == ""
        assert ov._visible is False
        assert ov._applied_wait_cursor is False
        assert win.cget("cursor") == ""
        # Pastikan PageStateOverlay.destroy()/hide() tidak mengakses _applied_wait_cursor
        page_ov.show_empty()
        page_ov.destroy()
    finally:
        if page_ov.winfo_exists():
            page_ov.destroy()
        ov.destroy()
        win.destroy()
