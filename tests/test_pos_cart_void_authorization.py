"""Unit tests for POS cart void anti-fraud authorization, audit logs, offline sync, and read-only report."""

import json
import sqlite3
import tempfile
import tkinter as tk
from datetime import datetime
from pathlib import Path
from unittest.mock import MagicMock, patch

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.auth import get_current_user
from app.database import Base, get_db
from app.models import AuditLog, Role, User, WarehouseStore
from app.routers import dashboard_router, pos_router


def _build_test_client():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine, autocommit=False, autoflush=False)
    db = SessionLocal()

    store = WarehouseStore(id=1, code="ST01", name="Toko Utama", is_active=True)
    role_admin = Role(id=1, name="Admin", permissions=json.dumps(["*"]), is_manager=True)
    role_cashier = Role(id=2, name="Cashier", permissions=json.dumps(["pos"]), is_manager=False)
    admin = User(id=1, username="admin1", full_name="Admin Toko", password_hash="x", role_id=1, warehouse_store_id=1, is_active=True)
    kasir1 = User(id=2, username="kasir1", full_name="Kasir Satu", password_hash="x", role_id=2, warehouse_store_id=1, is_active=True)
    kasir2 = User(id=3, username="kasir2", full_name="Kasir Dua", password_hash="x", role_id=2, warehouse_store_id=1, is_active=True)
    db.add_all([store, role_admin, role_cashier, admin, kasir1, kasir2])
    db.commit()
    db.refresh(admin)
    db.refresh(kasir1)
    db.refresh(kasir2)

    state = {"user": kasir1}

    app = FastAPI()
    app.include_router(pos_router.router)
    app.include_router(dashboard_router.router)

    def _override_db():
        s = SessionLocal()
        try:
            yield s
        finally:
            s.close()

    def _override_user():
        return state["user"]

    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[get_current_user] = _override_user
    client = TestClient(app)
    return client, SessionLocal, state, {"admin": admin, "kasir1": kasir1, "kasir2": kasir2}


def test_cart_void_log_idempotency_and_report_filters():
    client, SessionLocal, state, users = _build_test_client()

    # Invalid action rejected
    bad = client.post("/api/pos/cart-void-log", json={"action": "INVALID_ACTION", "reason": "Salah scan"})
    assert bad.status_code == 400

    # Cashier 1 removes 2 pcs (Rp 20.000) with idempotency key
    p1 = {
        "action": "POS_ITEM_REMOVE",
        "store_id": 1,
        "shift_id": 10,
        "register_no": "POS-01",
        "reason": "Salah scan",
        "supervisor_id": 1,
        "supervisor_username": "admin1",
        "supervisor_name": "Admin Toko",
        "client_event_id": "cv:evt-001",
        "items": [
            {"product_id": 5, "barcode": "899001", "name": "Teh Kotak", "unit": "PCS", "old_qty": 2, "new_qty": 0, "unit_price": 10000, "void_amount": 20000}
        ],
    }
    r1 = client.post("/api/pos/cart-void-log", json=p1)
    assert r1.status_code == 200
    assert r1.json()["ok"] is True
    r1_dup = client.post("/api/pos/cart-void-log", json=p1)
    assert r1_dup.status_code == 200
    assert r1_dup.json().get("duplicate") is True

    # Cashier 2 reduces qty 5 -> 2 (lost 3 pcs = Rp 300.000) with custom reason
    state["user"] = users["kasir2"]
    r2 = client.post("/api/pos/cart-void-log", json={
        "action": "POS_QTY_REDUCE",
        "store_id": 1,
        "shift_id": 11,
        "register_no": "POS-02",
        "reason": "Lainnya: Kemasan penyok",
        "supervisor_id": 1,
        "supervisor_username": "admin1",
        "supervisor_name": "Admin Toko",
        "client_event_id": "cv:evt-002",
        "items": [
            {"product_id": 6, "barcode": "899002", "name": "Susu Kaleng", "unit": "PCS", "old_qty": 5, "new_qty": 2, "unit_price": 100000, "void_amount": 300000}
        ],
    })
    assert r2.status_code == 200

    # Report requires elevated permission (Admin)
    state["user"] = users["admin"]
    today_s = datetime.now().strftime("%Y-%m-%d")
    rep_all = client.get("/api/pos/reports/cart-voids", params={"store_id": 1, "start_date": "2020-01-01", "end_date": "2030-12-31"})
    assert rep_all.status_code == 200
    data_all = rep_all.json()
    assert data_all["total"] == 2
    assert data_all["summary"]["total_void_qty"] == 5.0
    assert data_all["summary"]["total_void_amount"] == 320000.0
    assert data_all["summary"]["unique_cashiers"] == 2
    assert len(data_all["filter_options"]["cashiers"]) == 2

    # Filter by reason
    rep_reason = client.get("/api/pos/reports/cart-voids", params={"store_id": 1, "reason": "Salah scan"})
    assert rep_reason.json()["total"] == 1
    assert rep_reason.json()["items"][0]["cashier_username"] == "kasir1"

    rep_other = client.get("/api/pos/reports/cart-voids", params={"store_id": 1, "reason": "Lainnya"})
    assert rep_other.json()["total"] == 1
    assert rep_other.json()["items"][0]["cashier_username"] == "kasir2"

    # Filter by cashier
    rep_k2 = client.get("/api/pos/reports/cart-voids", params={"store_id": 1, "cashier_username": "kasir2"})
    assert rep_k2.json()["total"] == 1
    assert rep_k2.json()["items"][0]["void_qty"] == 3.0

    # Filter by search query
    rep_q = client.get("/api/pos/reports/cart-voids", params={"store_id": 1, "q": "Teh Kotak"})
    assert rep_q.json()["total"] == 1

    # Cashier Audit integrates cart_void_count & cart_void_amount and escalates risk
    audit_res = client.get("/api/dashboard/analytics/cashier-audit", params={"store_id": 1, "start_date": "2020-01-01", "end_date": "2030-12-31"})
    assert audit_res.status_code == 200
    audit_data = audit_res.json()
    assert audit_data["summary"]["total_cart_void_count"] == 2
    assert audit_data["summary"]["total_cart_void_amount"] == 320000.0
    by_u = {i["username"]: i for i in audit_data["items"]}
    assert by_u["kasir1"]["cart_void_count"] == 1
    assert by_u["kasir1"]["cart_void_amount"] == 20000.0
    assert by_u["kasir2"]["cart_void_count"] == 1
    assert by_u["kasir2"]["cart_void_amount"] == 300000.0
    assert by_u["kasir2"]["risk_level"] == "SEDANG"


def test_offline_sync_collects_and_marks_cart_void_audit_logs():
    from desktop import sync_worker

    with tempfile.TemporaryDirectory() as td:
        db_path = Path(td) / "tokoku.db"
        conn = sqlite3.connect(db_path)
        conn.execute("CREATE TABLE transactions (id INTEGER PRIMARY KEY, transaction_no TEXT, is_synced INTEGER DEFAULT 0);")
        conn.execute("""
            CREATE TABLE audit_logs (
                id INTEGER PRIMARY KEY, user_id INTEGER, username TEXT, store_id INTEGER,
                action TEXT, entity_type TEXT, entity_id TEXT, detail TEXT, created_at TEXT
            );
        """)
        conn.execute(
            "INSERT INTO audit_logs (id, user_id, username, store_id, action, entity_type, entity_id, detail, created_at) "
            "VALUES (77, 2, 'kasir1', 1, 'POS_ITEM_REMOVE', 'POS_CART', 'cv:off-1', '{\"reason\":\"Salah scan\"}', '2026-12-28 10:00:00');"
        )
        conn.execute(
            "INSERT INTO audit_logs (id, user_id, username, store_id, action, entity_type, entity_id, detail, created_at) "
            "VALUES (78, 2, 'kasir1', 1, 'OTHER', 'PRODUCT', 'p:1', '{}', '2026-12-28 10:00:00');"
        )
        conn.commit()
        conn.close()

        with patch.object(sync_worker, "SQLITE_DB_PATH", str(db_path)):
            batch = sync_worker.collect_unsynced_offline_data()
            assert batch is not None
            assert len(batch["audit_logs"]) == 1
            assert batch["audit_logs"][0]["entity_id"] == "cv:off-1"

            sync_worker.mark_offline_data_as_synced({"synced_audit_log_ids": [77]})
            batch2 = sync_worker.collect_unsynced_offline_data()
            assert batch2 is None


def test_pos_cashier_requires_supervisor_override_and_logs_audit():
    from desktop.views.pos_view import POSView
    from desktop.views.supervisor_override_dialog import SupervisorOverrideDialog

    root = tk.Tk()
    root.withdraw()
    captured_overrides = []
    audit_calls = []

    def _fake_override(parent, action_name="", required_permission="pos_void", on_authorized=None, include_credentials=False, require_reason=False, on_cancel=None):
        captured_overrides.append({
            "action_name": action_name,
            "required_permission": required_permission,
            "require_reason": require_reason,
            "on_authorized": on_authorized,
            "on_cancel": on_cancel,
        })
        return MagicMock()

    mock_app = MagicMock()
    mock_app.active_shift = {"id": 9, "status": "OPEN", "register_no": "POS-01", "shift_number": "Shift 1"}
    mock_app.current_user = {"id": 2, "username": "kasir1", "full_name": "Kasir Satu", "role": "Cashier"}
    mock_app.has_permission = lambda perm: False  # Regular cashier without pos_void

    with patch("desktop.views.pos_view.api_client.get_promotions", return_value=[]), \
         patch("desktop.views.pos_view.api_client.get_customers", return_value=[]), \
         patch("desktop.views.pos_view.api_client.get_products", return_value=[]), \
         patch("desktop.views.pos_view.api_client.get_ppn_config", return_value={"ppn_rate": 0.11, "price_includes_tax": False}), \
         patch("desktop.views.pos_view.api_client.log_pos_cart_void", side_effect=lambda p: audit_calls.append(p)), \
         patch("desktop.views.pos_view.run_in_background", side_effect=lambda fn, **kw: fn()), \
         patch("desktop.views.pos_view.SupervisorOverrideDialog", side_effect=_fake_override):

        pos = POSView(root, mock_app)
        pos.pack(fill="both", expand=True)
        pos.cart = [{
            "product_id": 11, "barcode": "899111222", "name": "Kertas HVS F4",
            "unit": "BOX", "sell_price": 50000.0, "base_price": 50000.0,
            "qty": 5.0, "available_stock": 20.0, "discount_amount": 0.0,
        }]
        pos.render_cart()
        root.update_idletasks()

        # 1. Increasing Qty (5 -> 8) MUST succeed without override
        assert pos._set_cart_qty(0, "8") is True
        assert pos.cart[0]["qty"] == 8.0
        assert len(captured_overrides) == 0

        # 2. Reducing Qty (8 -> 3) MUST open SupervisorOverrideDialog & keep qty=8 until approved
        assert pos._set_cart_qty(0, "3") is False
        assert pos.cart[0]["qty"] == 8.0
        assert len(captured_overrides) == 1
        assert captured_overrides[-1]["require_reason"] is True
        assert captured_overrides[-1]["required_permission"] == "pos_void"

        # Cancel keeps qty unchanged & calls on_cancel (focus scanner)
        captured_overrides[-1]["on_cancel"]()
        assert pos.cart[0]["qty"] == 8.0

        # Approve reduces qty and writes audit log
        captured_overrides[-1]["on_authorized"]({"user_id": 1, "username": "spv1", "full_name": "SPV Satu", "reason": "Salah scan"})
        assert pos.cart[0]["qty"] == 3.0
        assert len(audit_calls) == 1
        assert audit_calls[-1]["action"] == "POS_QTY_REDUCE"
        assert audit_calls[-1]["reason"] == "Salah scan"

        # 3. Setting Qty to 0 MUST require override
        assert pos._set_cart_qty(0, "0") is False
        assert len(pos.cart) == 1
        assert len(captured_overrides) == 2

        # 4. Removing selected item via _remove_selected_cart MUST require override
        iid = pos.cart_tree.get_children()[0]
        pos.cart_tree.selection_set(iid)
        pos._remove_selected_cart()
        assert len(pos.cart) == 1
        assert len(captured_overrides) == 3
        captured_overrides[-1]["on_authorized"]({"user_id": 1, "username": "spv1", "full_name": "SPV Satu", "reason": "Konsumen batal beli"})
        assert len(pos.cart) == 0
        assert audit_calls[-1]["action"] == "POS_ITEM_REMOVE"
        assert audit_calls[-1]["reason"] == "Konsumen batal beli"

        # 5. Clear cart MUST require override & log POS_CART_CLEAR
        pos.cart = [{
            "product_id": 12, "barcode": "899111223", "name": "Pulpen",
            "unit": "PCS", "sell_price": 5000.0, "base_price": 5000.0,
            "qty": 2.0, "available_stock": 50.0, "discount_amount": 0.0,
        }]
        with patch("desktop.views.pos_view.messagebox.showinfo"):
            pos._clear_cart()
            assert len(pos.cart) == 1
            assert len(captured_overrides) == 4
            captured_overrides[-1]["on_authorized"]({"user_id": 1, "username": "spv1", "full_name": "SPV Satu", "reason": "Uang tidak cukup"})
            assert len(pos.cart) == 0
            assert audit_calls[-1]["action"] == "POS_CART_CLEAR"
            assert audit_calls[-1]["total_void_amount"] == 10000.0

        # 6. Dialog with require_reason=True renders cleanly on 1366x768
        dlg = SupervisorOverrideDialog(root, action_name="Hapus Item: Test", require_reason=True)
        root.update_idletasks()
        assert dlg.cb_reason is not None
        assert dlg.winfo_height() <= int(768 * 0.9)
        dlg.close_modal()
        pos.destroy()
    root.destroy()


def test_close_shift_blocked_when_pending_sales_exist():
    from desktop.main_window import MainWindow

    fake_win = MagicMock(spec=MainWindow)
    fake_win._guard = lambda **kw: True
    fake_win.active_shift = {"id": 1, "shift_number": "Shift 1"}
    fake_pos = MagicMock()
    fake_pos.cart = []
    fake_pos.pending_sales = [{"id": "p1", "cart": [{"name": "A", "qty": 1}]}]
    fake_win.views = {"pos": fake_pos}
    fake_win.switch_to_tab = MagicMock()

    with patch("desktop.main_window.messagebox.showwarning") as mock_warn:
        MainWindow._open_close_shift_modal(fake_win)
        mock_warn.assert_called_once()
        fake_win.switch_to_tab.assert_not_called()


def test_report_cart_void_view_renders_and_filters():
    from desktop.views.report_cart_void_view import ReportCartVoidView

    root = tk.Tk()
    root.geometry("1366x768+0+0")
    root.withdraw()
    sample = {
        "items": [
            {
                "id": 1,
                "created_at": "2026-12-28 10:15:00",
                "action": "POS_ITEM_REMOVE",
                "action_label": "Hapus Item",
                "cashier_username": "kasir1",
                "cashier_name": "Kasir Satu",
                "supervisor_name": "Admin Toko",
                "register_no": "POS-01",
                "reason": "Salah scan",
                "items_summary": "Teh Kotak (2→0)",
                "void_qty": 2.0,
                "void_amount": 20000.0,
            }
        ],
        "total": 1,
        "total_count": 1,
        "summary": {
            "total_events": 1,
            "total_void_qty": 2.0,
            "total_void_amount": 20000.0,
            "unique_cashiers": 1,
        },
        "filter_options": {
            "cashiers": [{"id": 2, "username": "kasir1", "full_name": "Kasir Satu"}],
            "reasons": ["Salah scan", "Konsumen batal beli", "Uang tidak cukup", "Barang rusak / harga tidak cocok", "Lainnya"],
        },
    }
    with patch("desktop.views.report_cart_void_view.api_client.get_cart_void_report", return_value=sample), \
         patch("desktop.views.report_cart_void_view.run_in_background", side_effect=lambda fn, on_done=None, **kw: on_done(fn()) if on_done else None):
        view = ReportCartVoidView(root)
        view.pack(fill="both", expand=True)
        view.load_data()
        root.update_idletasks()
        assert len(view.tree.get_children()) == 1
        assert "20.000" in view.kpi_cards["total_void_amount"].cget("text")
        assert view.cb_reason is not None
        assert view.cb_cashier is not None
        assert view.ent_start_date is not None
        view.destroy()
    root.destroy()
