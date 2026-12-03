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
