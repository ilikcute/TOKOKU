"""Regression tests for security, DB index, and desktop UX audit fixes."""

import json
import uuid
import tkinter as tk
from datetime import datetime
from decimal import Decimal
from unittest.mock import patch

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import inspect as sa_inspect

from main import app
from app.auth import create_access_token, get_password_hash
from app.database import SessionLocal, engine
from app.models import (
    Customer,
    PaymentMethodEnum,
    Product,
    Promotion,
    Role,
    ShiftLog,
    ShiftStatusEnum,
    Transaction,
    User,
    WarehouseStore,
)
from app.sync_service import process_incoming_client_sync
from app.utils.money import extract_transaction_point_paid
from app.utils.timezone import get_now_wib_naive


client = TestClient(app)


def _hdr(user: User) -> dict:
    tok = create_access_token({"sub": user.username, "id": user.id, "v": user.token_version or 1})
    return {"Authorization": f"Bearer {tok}"}


def test_extract_transaction_point_paid_ignores_cash_points_redeemed():
    class FakeTrx:
        payment_method = PaymentMethodEnum.CASH
        points_redeemed = 500000
        grand_total = Decimal("500000.00")
        payments = []

    assert extract_transaction_point_paid(FakeTrx()) == Decimal("0.00")

    FakeTrx.payment_method = PaymentMethodEnum.POINT
    assert extract_transaction_point_paid(FakeTrx()) == Decimal("500000.00")


def test_offline_sync_rejects_points_redeemed_transfer_anonymous_credit_and_foreign_shift():
    tag = uuid.uuid4().hex[:6]
    with SessionLocal() as db:
        store = db.query(WarehouseStore).order_by(WarehouseStore.id.asc()).first()
        r_cash = Role(name=f"CashSync-{tag}", permissions=json.dumps(["pos"]), is_manager=False)
        db.add(r_cash)
        db.flush()
        u_a = User(
            username=f"c_a_{tag}", password_hash=get_password_hash("Pass1234!"),
            full_name="Cashier A", role_id=r_cash.id, warehouse_store_id=store.id, is_active=True,
        )
        u_b = User(
            username=f"c_b_{tag}", password_hash=get_password_hash("Pass1234!"),
            full_name="Cashier B", role_id=r_cash.id, warehouse_store_id=store.id, is_active=True,
        )
        prod = Product(
            sku=f"SY-{tag}", barcode=f"899SY{tag}", name=f"Sync Item {tag}",
            buy_price=Decimal("5000.00"), sell_price=Decimal("10000.00"), is_active=True,
        )
        db.add_all([u_a, u_b, prod])
        db.flush()
        sh_b = ShiftLog(
            shift_number=f"SH-B-{tag}", register_no="POS-B", store_id=store.id, user_id=u_b.id,
            initial_cash_float=Decimal("100000.00"), status=ShiftStatusEnum.OPEN,
            start_time=get_now_wib_naive(),
        )
        db.add(sh_b)
        db.commit()
        db.refresh(u_a)
        _ = u_a.role
        sid, pid, sh_b_id = store.id, prod.id, sh_b.id
        u_a_id, u_b_id, role_id = u_a.id, u_b.id, r_cash.id
        user_a_obj = u_a

    now_iso = get_now_wib_naive().isoformat()

    def _base_trx(pm="CASH", pts=0, cust_id=None, shift_id=sh_b_id, pay_amt=10000):
        return {
            "transaction_no": f"TRX-SY-{uuid.uuid4().hex[:8]}",
            "shift_id": shift_id,
            "store_id": sid,
            "customer_id": cust_id,
            "payment_method": pm,
            "points_redeemed": pts,
            "subtotal": 10000,
            "discount_promo": 0,
            "tax": 0,
            "dpp": 10000,
            "grand_total": 10000,
            "pay_amount": pay_amt,
            "change_amount": 0,
            "created_at": now_iso,
            "details": [{"product_id": pid, "qty": 1, "sell_price": 10000, "discount_amount": 0, "subtotal": 10000}],
        }

    try:
        # 1. points_redeemed != 0 rejected
        r1 = process_incoming_client_sync({"transactions": [_base_trx(pts=50000)]}, current_user=user_a_obj)
        assert not r1.get("success") and "poin" in r1.get("message", "").lower()

        # 2. TRANSFER rejected
        r2 = process_incoming_client_sync({"transactions": [_base_trx(pm="TRANSFER")]}, current_user=user_a_obj)
        assert not r2.get("success") and "TRANSFER" in r2.get("message", "")

        # 3. Anonymous CREDIT rejected
        r3 = process_incoming_client_sync({"transactions": [_base_trx(pm="CREDIT", cust_id=None, pay_amt=0)]}, current_user=user_a_obj)
        assert not r3.get("success") and "kredit" in r3.get("message", "").lower()

        # 4. Cash movement without shift_cash_move rejected
        r4 = process_incoming_client_sync(
            {"cash_movements": [{"shift_id": sh_b_id, "voucher_no": f"V-{tag}", "movement_type": "PAID_OUT", "amount": 5000}]},
            current_user=user_a_obj,
        )
        assert not r4.get("success") and "mutasi kas" in r4.get("message", "").lower()
    finally:
        with SessionLocal() as db:
            db.query(ShiftLog).filter(ShiftLog.id == sh_b_id).delete()
            db.query(Product).filter(Product.id == pid).delete()
            db.query(User).filter(User.id.in_([u_a_id, u_b_id])).delete()
            db.query(Role).filter(Role.id == role_id).delete()
            db.commit()


def test_authenticate_supervisor_requires_manager_and_permission():
    from app.routers.auth_router import authenticate_supervisor_user

    tag = uuid.uuid4().hex[:6]
    with SessionLocal() as db:
        store = db.query(WarehouseStore).order_by(WarehouseStore.id.asc()).first()
        r_wh = Role(name=f"WhFin-{tag}", permissions=json.dumps(["inventory_opname_finalize"]), is_manager=False)
        r_spv = Role(name=f"SpvNoFin-{tag}", permissions=json.dumps(["pos_void"]), is_manager=True)
        db.add_all([r_wh, r_spv])
        db.flush()
        u_wh = User(
            username=f"wh_{tag}", password_hash=get_password_hash("Pass1234!"),
            full_name="WH", role_id=r_wh.id, warehouse_store_id=store.id, is_active=True,
        )
        u_spv = User(
            username=f"spv_{tag}", password_hash=get_password_hash("Pass1234!"),
            full_name="SPV", role_id=r_spv.id, warehouse_store_id=store.id, is_active=True,
        )
        db.add_all([u_wh, u_spv])
        db.commit()

        try:
            # Non-manager with permission must be rejected when require_manager=True
            with pytest.raises(HTTPException) as exc1:
                authenticate_supervisor_user(
                    db, u_wh.username, "Pass1234!",
                    required_permission="inventory_opname_finalize",
                    target_store_id=store.id, allow_manager_role=True, require_manager=True,
                )
            assert exc1.value.status_code == 403

            # Manager without revoked permission must also be rejected
            with pytest.raises(HTTPException) as exc2:
                authenticate_supervisor_user(
                    db, u_spv.username, "Pass1234!",
                    required_permission="inventory_opname_finalize",
                    target_store_id=store.id, allow_manager_role=True, require_manager=True,
                )
            assert exc2.value.status_code == 403
        finally:
            db.query(User).filter(User.id.in_([u_wh.id, u_spv.id])).delete()
            db.query(Role).filter(Role.id.in_([r_wh.id, r_spv.id])).delete()
            db.commit()


def test_create_store_forbidden_for_non_admin_with_settings_profile():
    tag = uuid.uuid4().hex[:6]
    with SessionLocal() as db:
        store = db.query(WarehouseStore).order_by(WarehouseStore.id.asc()).first()
        r = Role(name=f"ProfOnly-{tag}", permissions=json.dumps(["settings_profile"]), is_manager=False)
        db.add(r)
        db.flush()
        u = User(
            username=f"prof_{tag}", password_hash=get_password_hash("Pass1234!"),
            full_name="Profile User", role_id=r.id, warehouse_store_id=store.id, is_active=True,
        )
        db.add(u)
        db.commit()
        headers = _hdr(u)
        uid, rid = u.id, r.id

    try:
        res = client.post("/api/stores", json={"code": f"NEW-{tag}", "name": "Rogue Branch", "type": "STORE"}, headers=headers)
        assert res.status_code == 403
    finally:
        with SessionLocal() as db:
            db.query(User).filter(User.id == uid).delete()
            db.query(Role).filter(Role.id == rid).delete()
            db.commit()


def test_master_promos_hides_hpp_and_blocks_floor_price_disable():
    tag = uuid.uuid4().hex[:6]
    with SessionLocal() as db:
        store = db.query(WarehouseStore).order_by(WarehouseStore.id.asc()).first()
        r = Role(name=f"PromoOnly-{tag}", permissions=json.dumps(["master_promos"]), is_manager=False)
        db.add(r)
        db.flush()
        u = User(
            username=f"promo_{tag}", password_hash=get_password_hash("Pass1234!"),
            full_name="Promo Staff", role_id=r.id, warehouse_store_id=store.id, is_active=True,
        )
        prod = Product(
            sku=f"PM-{tag}", barcode=f"899PM{tag}", name=f"Promo Prod {tag}",
            buy_price=Decimal("8000.00"), sell_price=Decimal("10000.00"), is_active=True,
        )
        db.add_all([u, prod])
        db.commit()
        headers = _hdr(u)
        uid, rid, pid = u.id, r.id, prod.id

    try:
        sim = client.post(
            "/api/products/promotions/simulate",
            json={"product_id": pid, "promo_type": "DIRECT_DISCOUNT", "discount_percent": 50},
            headers=headers,
        )
        assert sim.status_code == 200
        item = sim.json()["items"][0]
        assert item["buy_price"] == 0.0
        assert item["normal_margin_rp"] == 0.0
        assert "8,000" not in (item["warning_message"] or "")

        cr = client.post(
            "/api/products/promotions",
            json={
                "code": f"PR-{tag}", "name": "Loss Promo", "promo_type": "DIRECT_DISCOUNT",
                "product_id": pid, "discount_percent": 90, "floor_price_protection": False,
            },
            headers=headers,
        )
        assert cr.status_code == 403
    finally:
        with SessionLocal() as db:
            db.query(Promotion).filter(Promotion.product_id == pid).delete()
            db.query(Product).filter(Product.id == pid).delete()
            db.query(User).filter(User.id == uid).delete()
            db.query(Role).filter(Role.id == rid).delete()
            db.commit()


def test_pos_return_blocks_cross_branch_transaction_before_item_validation():
    tag = uuid.uuid4().hex[:6]
    with SessionLocal() as db:
        s1 = db.query(WarehouseStore).order_by(WarehouseStore.id.asc()).first()
        s2 = WarehouseStore(code=f"CB-{tag}", name=f"Cabang {tag}", is_active=True)
        r = Role(name=f"RetS1-{tag}", permissions=json.dumps(["pos_return"]), is_manager=False)
        db.add_all([s2, r])
        db.flush()
        u1 = User(
            username=f"rs1_{tag}", password_hash=get_password_hash("Pass1234!"),
            full_name="Ret S1", role_id=r.id, warehouse_store_id=s1.id, is_active=True,
        )
        db.add(u1)
        db.flush()
        sh2 = ShiftLog(
            shift_number=f"SH2-{tag}", register_no="POS-2", store_id=s2.id, user_id=u1.id,
            initial_cash_float=Decimal("0.00"), status=ShiftStatusEnum.OPEN, start_time=get_now_wib_naive(),
        )
        db.add(sh2)
        db.flush()
        trx2 = Transaction(
            transaction_no=f"TRX-CB-{tag}", shift_id=sh2.id, store_id=s2.id, user_id=u1.id,
            subtotal=Decimal("10000.00"), grand_total=Decimal("10000.00"),
            payment_method=PaymentMethodEnum.CASH, pay_amount=Decimal("10000.00"),
            status="COMPLETED", created_at=get_now_wib_naive(),
        )
        db.add(trx2)
        db.commit()
        headers = _hdr(u1)
        trx2_no, trx2_id, sh2_id, s2_id, uid, rid = trx2.transaction_no, trx2.id, sh2.id, s2.id, u1.id, r.id

    try:
        res = client.post(
            "/api/pos/return",
            json={"transaction_no": trx2_no, "shift_id": sh2_id, "store_id": s2_id, "refund_method": "CASH",
                  "items": [{"product_id": 999999, "qty": 1, "reason": "Probe"}]},
            headers=headers,
        )
        assert res.status_code == 403
    finally:
        with SessionLocal() as db:
            db.query(Transaction).filter(Transaction.id == trx2_id).delete()
            db.query(ShiftLog).filter(ShiftLog.id == sh2_id).delete()
            db.query(User).filter(User.id == uid).delete()
            db.query(Role).filter(Role.id == rid).delete()
            db.query(WarehouseStore).filter(WarehouseStore.id == s2_id).delete()
            db.commit()


def test_login_ip_fails_prunes_stale_keys():
    import time
    from app.routers import auth_router

    with auth_router._LOGIN_IP_LOCK:
        auth_router._LOGIN_IP_FAILS.clear()
        old = time.monotonic() - (auth_router._LOGIN_IP_WINDOW_SEC + 10)
        for i in range(1005):
            auth_router._LOGIN_IP_FAILS[f"10.0.0.{i}"] = [old]
        auth_router._prune_ip_fails("127.0.0.1", time.monotonic())
        remaining = len(auth_router._LOGIN_IP_FAILS)
        auth_router._LOGIN_IP_FAILS.clear()
    assert remaining == 0


def test_report_composite_indexes_exist():
    insp = sa_inspect(engine)
    gr_idx = {ix["name"] for ix in insp.get_indexes("goods_receipts")}
    pret_idx = {ix["name"] for ix in insp.get_indexes("purchase_returns")}
    sret_idx = {ix["name"] for ix in insp.get_indexes("sales_returns")}
    assert "idx_gr_store_date" in gr_idx
    assert "idx_pret_store_date" in pret_idx
    assert "idx_sret_store_date" in sret_idx


def test_searchable_select_destroy_and_pos_customer_debounce(session_main_window):
    from desktop.views.searchable_select import SearchableSelect
    from desktop.views.pos_view import POSView
    from desktop.views.modal_helper import ScrollableCardFrame

    root = session_main_window
    ss = SearchableSelect(root, items=["Satu", "Dua"])
    ss.pack()
    ss._show_popup()
    assert ss._popup_frame is not None
    ss._debounce_job = ss.after(5000, ss._do_filter)
    ss.destroy()
    assert ss._popup_frame is None
    assert ss._debounce_job is None

    with patch("desktop.views.pos_view.api_client.get_promotions", return_value=[]), \
         patch("desktop.views.pos_view.api_client.get_customers", return_value=[]), \
         patch("desktop.views.pos_view.api_client.get_products", return_value=[]):
        pos = POSView(root, root)
        try:
            ancestors = []
            w = pos.ent_customer
            while w is not None and w is not pos:
                ancestors.append(w)
                w = getattr(w, "master", None)
            assert any(isinstance(a, ScrollableCardFrame) for a in ancestors)
            with patch.object(pos, "_lookup_customer") as mock_lookup:
                class Ev:
                    keysym = "5"
                pos._on_customer_change(Ev())
                assert not mock_lookup.called
                assert getattr(pos, "_cust_lookup_timer", None) is not None
                pos._on_customer_change(None)
                assert mock_lookup.called
        finally:
            pos.destroy()
