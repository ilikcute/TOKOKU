"""
Uji konkurensi & integritas transaksi nyata di database MySQL uji (pos_inventory_test).
Sesuai skill retail-db-performance (integritas.md):
1. Dua checkout barang sama secara bersamaan (skenario stok cukup & stok kurang).
2. Satu idempotency_key dikirim dua kali secara bersamaan.
3. Dua PR dan dua PO dibuat secara bersamaan.
"""

from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
import threading
import uuid

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import func

from app.auth import create_access_token
from app.database import Base, SessionLocal, engine
from app.models import (
    PaymentMethodEnum,
    Product,
    ProductStock,
    PurchaseOrder,
    PurchaseRequest,
    RackShelf,
    Role,
    ShiftLog,
    ShiftStatusEnum,
    StockMovement,
    Supplier,
    Transaction,
    User,
    WarehouseStore,
)
from main import app


def _assert_test_mysql():
    assert engine.dialect.name == "mysql", f"Harus MySQL uji, bukan {engine.dialect.name}"
    db_name = (engine.url.database or "").lower()
    assert "test" in db_name, f"Refusing to run concurrency test on non-test DB: {db_name!r}"


@pytest.fixture
def mysql_conc_env():
    _assert_test_mysql()
    Base.metadata.create_all(bind=engine)
    tag = uuid.uuid4().hex[:8].upper()
    db = SessionLocal()
    try:
        role = db.query(Role).filter(Role.name == "Admin").first()
        if not role:
            role = Role(name="Admin", description="Admin Concurrency Test", permissions=["*"])
            db.add(role)
            db.flush()
        user = User(
            username=f"conc_{tag.lower()}",
            full_name=f"Kasir Uji {tag}",
            role_id=role.id,
            password_hash="not-used-jwt-direct",
            is_active=True,
            must_change_password=False,
        )
        store = WarehouseStore(code=f"ST{tag[:6]}", name=f"Toko Uji {tag}", is_active=True)
        supp = Supplier(code=f"SP{tag[:6]}", name=f"Supplier Uji {tag}", phone="0812000000", is_active=True)
        db.add_all([user, store, supp])
        db.flush()

        rack = RackShelf(
            warehouse_store_id=store.id,
            code=f"RK{tag[:6]}",
            name="Rak Display Uji",
            is_display_rack=True,
        )
        prod = Product(
            code=f"PR{tag[:6]}",
            sku=f"SKU-{tag}",
            barcode=f"899{tag[:8]}",
            name=f"Barang Uji Konkurensi {tag}",
            buy_price=Decimal("5000.00"),
            sell_price=Decimal("10000.00"),
            supplier_id=supp.id,
            is_active=True,
        )
        shift = ShiftLog(
            shift_number=f"SH-{tag}",
            register_no="POS-TEST",
            store_id=store.id,
            user_id=user.id,
            initial_cash_float=Decimal("100000.00"),
            status=ShiftStatusEnum.OPEN,
        )
        db.add_all([rack, prod, shift])
        db.flush()

        stock = ProductStock(
            product_id=prod.id,
            warehouse_store_id=store.id,
            rack_shelf_id=rack.id,
            stock_qty=Decimal("10"),
        )
        db.add(stock)
        db.commit()

        tv = int(getattr(user, "token_version", 1) or 1)
        token = create_access_token({"sub": user.username, "user_id": user.id, "v": tv})
        yield {
            "tag": tag,
            "user_id": user.id,
            "store_id": store.id,
            "rack_id": rack.id,
            "supplier_id": supp.id,
            "product_id": prod.id,
            "shift_id": shift.id,
            "headers": {"Authorization": f"Bearer {token}"},
        }
    finally:
        db.close()


def _set_stock(env, qty: int):
    db = SessionLocal()
    try:
        ps = (
            db.query(ProductStock)
            .filter(
                ProductStock.product_id == env["product_id"],
                ProductStock.warehouse_store_id == env["store_id"],
                ProductStock.rack_shelf_id == env["rack_id"],
            )
            .one()
        )
        ps.stock_qty = Decimal(str(qty))
        db.commit()
    finally:
        db.close()


def _get_stock_qty(env) -> Decimal:
    db = SessionLocal()
    try:
        ps = (
            db.query(ProductStock)
            .filter(
                ProductStock.product_id == env["product_id"],
                ProductStock.warehouse_store_id == env["store_id"],
                ProductStock.rack_shelf_id == env["rack_id"],
            )
            .one()
        )
        return Decimal(str(ps.stock_qty))
    finally:
        db.close()


def _checkout_payload(env, qty: int, idem_key: str):
    return {
        "idempotency_key": idem_key,
        "shift_id": env["shift_id"],
        "store_id": env["store_id"],
        "customer_name": "Umum",
        "payment_method": PaymentMethodEnum.CASH.value,
        "pay_amount": float(qty * 10000),
        "items": [
            {
                "product_id": env["product_id"],
                "rack_shelf_id": env["rack_id"],
                "qty": float(qty),
                "sell_price": 10000.0,
                "discount_amount": 0.0,
            }
        ],
    }


def _run_concurrent_posts(url: str, payloads: list[dict], headers: dict):
    barrier = threading.Barrier(len(payloads))

    def _worker(body):
        with TestClient(app) as client:
            barrier.wait(timeout=10)
            resp = client.post(url, json=body, headers=headers)
            try:
                data = resp.json()
            except Exception:
                data = resp.text
            return resp.status_code, data

    with ThreadPoolExecutor(max_workers=len(payloads)) as pool:
        futs = [pool.submit(_worker, p) for p in payloads]
        return [f.result() for f in futs]


def test_concurrent_checkout_same_product_mysql(mysql_conc_env):
    env = mysql_conc_env

    # 1a. Stok awal 10, dua kasir checkout masing-masing qty 3 bersamaan -> stok akhir 4, 2 trx
    _set_stock(env, 10)
    res_1a = _run_concurrent_posts(
        "/api/pos/checkout",
        [
            _checkout_payload(env, 3, str(uuid.uuid4())),
            _checkout_payload(env, 3, str(uuid.uuid4())),
        ],
        env["headers"],
    )
    statuses_1a = sorted(r[0] for r in res_1a)
    stock_1a = _get_stock_qty(env)
    db = SessionLocal()
    try:
        trx_cnt_1a = db.query(func.count(Transaction.id)).filter(Transaction.shift_id == env["shift_id"]).scalar()
        mov_out_1a = (
            db.query(func.coalesce(func.sum(StockMovement.qty), 0))
            .filter(
                StockMovement.product_id == env["product_id"],
                StockMovement.from_store_id == env["store_id"],
            )
            .scalar()
        )
    finally:
        db.close()
    print(f"\n[Skenario 1a - Stok Cukup] statuses={statuses_1a} stok_akhir={stock_1a} jml_trx={trx_cnt_1a} total_qty_keluar={mov_out_1a}")
    for i, (st, body) in enumerate(res_1a, 1):
        if st != 200:
            print(f"  thread {i} err ({st}): {body}")
    assert statuses_1a == [200, 200], f"Expected both 200, got {res_1a}"
    assert stock_1a == Decimal("4")
    assert trx_cnt_1a == 2
    assert Decimal(str(mov_out_1a)) == Decimal("-6")

    # 1b. Stok awal 5, dua kasir checkout masing-masing qty 4 bersamaan -> 1 sukses, 1 ditolak, stok akhir 1
    _set_stock(env, 5)
    res_1b = _run_concurrent_posts(
        "/api/pos/checkout",
        [
            _checkout_payload(env, 4, str(uuid.uuid4())),
            _checkout_payload(env, 4, str(uuid.uuid4())),
        ],
        env["headers"],
    )
    statuses_1b = sorted(r[0] for r in res_1b)
    stock_1b = _get_stock_qty(env)
    db = SessionLocal()
    try:
        trx_cnt_1b = db.query(func.count(Transaction.id)).filter(Transaction.shift_id == env["shift_id"]).scalar()
    finally:
        db.close()
    print(f"[Skenario 1b - Stok Kurang] statuses={statuses_1b} stok_akhir={stock_1b} jml_trx_kumulatif={trx_cnt_1b} (delta={trx_cnt_1b - trx_cnt_1a})")
    for i, (st, body) in enumerate(res_1b, 1):
        if st != 200:
            print(f"  thread {i} rejected ({st}): {body}")
    assert statuses_1b == [200, 400], f"Expected [200, 400], got {res_1b}"
    assert stock_1b == Decimal("1")
    assert trx_cnt_1b - trx_cnt_1a == 1


def test_concurrent_checkout_same_idempotency_key_mysql(mysql_conc_env):
    env = mysql_conc_env
    _set_stock(env, 10)
    shared_key = str(uuid.uuid4())
    payload = _checkout_payload(env, 2, shared_key)
    res = _run_concurrent_posts("/api/pos/checkout", [payload, payload], env["headers"])
    statuses = sorted(r[0] for r in res)
    stock_after = _get_stock_qty(env)
    db = SessionLocal()
    try:
        trx_rows = db.query(Transaction).filter(Transaction.idempotency_key == shared_key).all()
    finally:
        db.close()
    print(
        f"\n[Skenario 2 - Idempotency Key Sama] statuses={statuses} stok_akhir={stock_after} jml_trx_key={len(trx_rows)}"
    )
    for i, (st, body) in enumerate(res, 1):
        msg = body.get("message") if isinstance(body, dict) else body
        trx_no = body.get("transaction_no") if isinstance(body, dict) else None
        print(f"  thread {i}: status={st} trx_no={trx_no} msg={msg}")
    assert len(trx_rows) == 1, f"Duplikasi transaksi terjadi! count={len(trx_rows)}"
    assert stock_after == Decimal("8"), f"Stok terpotong ganda! stok_akhir={stock_after}"
    assert statuses == [200, 200], f"Expected [200, 200], got {res}"


def test_concurrent_pr_and_po_creation_mysql(mysql_conc_env):
    env = mysql_conc_env

    # 3a. Dua PR dibuat bersamaan (idempotency_key berbeda)
    pr_payloads = [
        {
            "idempotency_key": str(uuid.uuid4()),
            "store_id": env["store_id"],
            "supplier_id": env["supplier_id"],
            "notes": f"PR Conc {env['tag']} #{i}",
            "items": [{"product_id": env["product_id"], "requested_qty": 5, "buy_price": 5000.0}],
        }
        for i in (1, 2)
    ]
    pr_res = _run_concurrent_posts("/api/procurement/requests", pr_payloads, env["headers"])
    pr_statuses = sorted(r[0] for r in pr_res)
    pr_keys = [p["idempotency_key"] for p in pr_payloads]
    db = SessionLocal()
    try:
        pr_rows = db.query(PurchaseRequest).filter(PurchaseRequest.idempotency_key.in_(pr_keys)).all()
    finally:
        db.close()
    print(
        f"\n[Skenario 3a - 2 PR Bersamaan] statuses={pr_statuses} jml_pr={len(pr_rows)} "
        f"numbers={[r.request_no for r in pr_rows]}"
    )
    for i, (st, body) in enumerate(pr_res, 1):
        if st != 200:
            print(f"  PR thread {i} err ({st}): {body}")

    # 3b. Dua PO dibuat bersamaan (idempotency_key berbeda)
    po_payloads = [
        {
            "idempotency_key": str(uuid.uuid4()),
            "store_id": env["store_id"],
            "supplier_id": env["supplier_id"],
            "payment_term": "CASH",
            "notes": f"PO Conc {env['tag']} #{i}",
            "items": [{"product_id": env["product_id"], "ordered_qty": 5, "buy_price": 5000.0}],
        }
        for i in (1, 2)
    ]
    po_res = _run_concurrent_posts("/api/procurement/orders", po_payloads, env["headers"])
    po_statuses = sorted(r[0] for r in po_res)
    po_keys = [p["idempotency_key"] for p in po_payloads]
    db = SessionLocal()
    try:
        po_rows = db.query(PurchaseOrder).filter(PurchaseOrder.idempotency_key.in_(po_keys)).all()
    finally:
        db.close()
    print(
        f"[Skenario 3b - 2 PO Bersamaan] statuses={po_statuses} jml_po={len(po_rows)} "
        f"numbers={[r.po_no for r in po_rows]}"
    )
    for i, (st, body) in enumerate(po_res, 1):
        if st != 200:
            print(f"  PO thread {i} err ({st}): {body}")

    # Verifikasi kedua request sukses, unik, dan tetap berformat rapi tanpa salt
    import re
    assert pr_statuses == [200, 200], f"PR statuses unexpected: {pr_res}"
    assert po_statuses == [200, 200], f"PO statuses unexpected: {po_res}"
    assert len(pr_rows) == 2 and len({r.request_no for r in pr_rows}) == 2
    assert len(po_rows) == 2 and len({r.po_no for r in po_rows}) == 2
    for r in pr_rows:
        assert re.match(r"^PR-\d{8}-\d{4}$", r.request_no), f"PR number unexpectedly salted: {r.request_no}"
    for r in po_rows:
        assert re.match(r"^PO-\d{8}-\d{4}$", r.po_no), f"PO number unexpectedly salted: {r.po_no}"
