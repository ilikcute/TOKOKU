import pytest
import uuid
from datetime import date, datetime, time, timedelta
from decimal import Decimal

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from main import app
from app.database import Base, get_db
from app.models import (
    WarehouseStore, User, Customer, Product, ProductStock, ShiftLog,
    RackShelf, Transaction, TransactionDetail, StockMovement,
    DailyClosing, MonthlyClosing, StockOpnameSession, StockOpnameItem,
    ShiftStatusEnum, ClosingStatusEnum, OpnameStatusEnum, PaymentMethodEnum,
    MovementTypeEnum, JournalEntry, JournalLine
)
from app.auth import get_password_hash
from app.seed_data import seed_initial_data

test_engine = create_engine(
    "sqlite:///:memory:",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=test_engine)


def override_get_db():
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()


@pytest.fixture(scope="module")
def client_and_token():
    app.dependency_overrides[get_db] = override_get_db
    Base.metadata.create_all(bind=test_engine)
    with TestingSessionLocal() as db:
        seed_initial_data(db, include_sample_products=True)
        admin_user = db.query(User).filter(User.username == "admin").first()
        if admin_user:
            admin_user.password_hash = get_password_hash("admin123")
            db.commit()

    client = TestClient(app)
    login_res = client.post("/api/auth/token", data={"username": "admin", "password": "admin123"})
    if login_res.status_code == 200:
        token = login_res.json()["access_token"]
        yield client, {"Authorization": f"Bearer {token}"}
    else:
        raise RuntimeError(f"Failed to obtain admin auth token: {login_res.text}")

    Base.metadata.drop_all(bind=test_engine)
    app.dependency_overrides.pop(get_db, None)


def _ensure_open_shift(db, user_id, store_id):
    shift = db.query(ShiftLog).filter(
        ShiftLog.user_id == user_id,
        ShiftLog.status == ShiftStatusEnum.OPEN
    ).first()
    if not shift:
        shift = ShiftLog(
            shift_number="Shift KSO",
            user_id=user_id,
            store_id=store_id,
            initial_cash_float=100000.0,
            status=ShiftStatusEnum.OPEN
        )
        db.add(shift)
        db.commit()
        db.refresh(shift)
    return shift


def _close_all_open_shifts(db, store_id):
    for s in db.query(ShiftLog).filter(
        ShiftLog.store_id == store_id,
        ShiftLog.status == ShiftStatusEnum.OPEN
    ).all():
        s.status = ShiftStatusEnum.CLOSED
        s.end_time = datetime.now()
    db.commit()


def _cancel_active_opname(db, store_id):
    active = db.query(StockOpnameSession).filter(
        StockOpnameSession.store_id == store_id,
        StockOpnameSession.status == OpnameStatusEnum.IN_PROGRESS
    ).first()
    if active:
        items = db.query(StockOpnameItem).filter(StockOpnameItem.session_id == active.id).all()
        for it in items:
            it.is_counted = True
            it.total_physical_qty = it.captured_system_stock
        active.status = OpnameStatusEnum.FINALIZED
        active.end_time = datetime.now()
        db.commit()


def _run_checkout(client, headers, payload):
    return client.post("/api/pos/checkout", json=payload, headers=headers)


def _err_msg(res):
    """Ekstrak pesan error dari envelope API (detail lama atau error.message baru)."""
    try:
        body = res.json()
    except Exception:
        return ""
    if isinstance(body, dict):
        if "detail" in body:
            return body["detail"]
        if "error" in body and isinstance(body["error"], dict):
            return body["error"].get("message", "")
    return ""


# =============================================================================
# ITEM 21 - POS CHECKOUT: ATOMICITY, IDEMPOTENCY & ROLLBACK
# =============================================================================
def test_pos_checkout_idempotency_key_replay_returns_same_receipt(client_and_token):
    """Memverifikasi idempotency: replay key yang sama TIDAK membuat transaksi ganda."""
    client, headers = client_and_token
    idem_key = str(uuid.uuid4())

    with TestingSessionLocal() as db:
        store = db.query(WarehouseStore).first()
        user = db.query(User).filter(User.username == "admin").first()
        prod = db.query(Product).filter(Product.is_active == True).first()
        shift = _ensure_open_shift(db, user.id, store.id)

        stock = db.query(ProductStock).filter(
            ProductStock.product_id == prod.id,
            ProductStock.warehouse_store_id == store.id
        ).first()
        if not stock:
            stock = ProductStock(warehouse_store_id=store.id, product_id=prod.id, stock_qty=50)
            db.add(stock)
        stock.stock_qty = 50
        db.commit()
        db.refresh(stock)

        store_id, shift_id, prod_id = store.id, shift.id, prod.id
        sell_price = float(prod.sell_price)

    payload = {
        "store_id": store_id,
        "shift_id": shift_id,
        "payment_method": "CASH",
        "pay_amount": sell_price,
        "idempotency_key": idem_key,
        "items": [
            {"product_id": prod_id, "qty": 1, "sell_price": sell_price,
             "discount_amount": 0.0, "subtotal": sell_price}
        ]
    }

    r1 = _run_checkout(client, headers, payload)
    assert r1.status_code == 200, r1.text
    trx_no1 = r1.json()["receipt"]["transaction_no"]

    with TestingSessionLocal() as db:
        count_before = db.query(Transaction).filter(
            Transaction.idempotency_key == idem_key
        ).count()
        assert count_before == 1

    r2 = _run_checkout(client, headers, payload)
    assert r2.status_code == 200, r2.text
    data2 = r2.json()
    assert data2["receipt"].get("is_idempotent_replay") is True
    assert data2["receipt"]["transaction_no"] == trx_no1

    with TestingSessionLocal() as db:
        count_after = db.query(Transaction).filter(
            Transaction.idempotency_key == idem_key
        ).count()
        assert count_after == 1, "Idempotency key replay harusnya tidak menambah transaksi baru!"


def test_pos_checkout_idempotency_key_with_different_cart_returns_409(client_and_token):
    """Memverifikasi bahwa penggunaan ulang idempotency_key dengan isi keranjang berbeda ditolak dengan HTTP 409."""
    client, headers = client_and_token
    idem_key = str(uuid.uuid4())

    with TestingSessionLocal() as db:
        store = db.query(WarehouseStore).first()
        user = db.query(User).filter(User.username == "admin").first()
        prod = db.query(Product).filter(Product.is_active == True).first()
        shift = _ensure_open_shift(db, user.id, store.id)

        stock = db.query(ProductStock).filter(
            ProductStock.product_id == prod.id,
            ProductStock.warehouse_store_id == store.id
        ).first()
        if not stock:
            stock = ProductStock(warehouse_store_id=store.id, product_id=prod.id, stock_qty=50)
            db.add(stock)
        stock.stock_qty = 50
        db.commit()

        store_id, shift_id, prod_id = store.id, shift.id, prod.id
        sell_price = float(prod.sell_price)

    # 1. Checkout pertama dengan 1 item
    payload1 = {
        "store_id": store_id,
        "shift_id": shift_id,
        "payment_method": "CASH",
        "pay_amount": sell_price,
        "idempotency_key": idem_key,
        "items": [
            {"product_id": prod_id, "qty": 1, "sell_price": sell_price,
             "discount_amount": 0.0, "subtotal": sell_price}
        ]
    }
    r1 = _run_checkout(client, headers, payload1)
    assert r1.status_code == 200

    # 2. Checkout kedua memakai idempotency_key yang sama tapi qty berbeda (2 item)
    payload2 = {
        "store_id": store_id,
        "shift_id": shift_id,
        "payment_method": "CASH",
        "pay_amount": sell_price * 2,
        "idempotency_key": idem_key,
        "items": [
            {"product_id": prod_id, "qty": 2, "sell_price": sell_price,
             "discount_amount": 0.0, "subtotal": sell_price * 2}
        ]
    }
    r2 = _run_checkout(client, headers, payload2)
    assert r2.status_code == 409, f"Harusnya ditolak 409 Conflict saat keranjang beda: {r2.text}"
    assert "isi keranjang belanja yang berbeda" in r2.text


def test_pos_checkout_store_aggregate_rack_allocation_and_ledger_sync(client_and_token):
    """
    ⚡ RACK-001: Memverifikasi bahwa penjualan POS kasir dialokasikan secara deterministik
    dari agregat stok toko (prioritas Display Rack berstok -> Gudang), dan nomor rak
    yang disimpan di TransactionDetail serta StockMovement SELALU sinkron 100% dengan
    baris ProductStock fisik yang benar-benar didepresiasi.
    """
    client, headers = client_and_token

    with TestingSessionLocal() as db:
        store = db.query(WarehouseStore).first()
        user = db.query(User).filter(User.username == "admin").first()
        shift = _ensure_open_shift(db, user.id, store.id)

        # Buat display rack khusus untuk pengujian
        rack = db.query(RackShelf).filter(RackShelf.warehouse_store_id == store.id).first()
        if not rack:
            rack = RackShelf(warehouse_store_id=store.id, code="RAK-TEST-01", name="Rak Uji Display", is_display_rack=True)
            db.add(rack)
            db.commit()
            db.refresh(rack)

        # Buat produk khusus uji alokasi rak
        tag = f"{int(datetime.now().timestamp())}"
        prod = Product(
            sku=f"SKU-RACK-{tag}",
            barcode=f"BAR-RACK-{tag}",
            name=f"Produk Uji Alokasi Rak {tag}",
            unit="PCS",
            buy_price=5000.0,
            sell_price=10000.0,
            is_active=True
        )
        db.add(prod)
        db.flush()

        # Alokasikan: Display Rack ada 2 pcs, Gudang (rack_shelf_id=None) ada 10 pcs. Total toko: 12 pcs.
        disp_stock = ProductStock(warehouse_store_id=store.id, product_id=prod.id, rack_shelf_id=rack.id, stock_qty=2)
        wh_stock = ProductStock(warehouse_store_id=store.id, product_id=prod.id, rack_shelf_id=None, stock_qty=10)
        db.add(disp_stock)
        db.add(wh_stock)
        db.commit()

        store_id, shift_id, prod_id, rack_id = store.id, shift.id, prod.id, rack.id

    # Kasir menjual 5 pcs (melebihi display rack 2 pcs, tapi toko punya 12 pcs)
    payload = {
        "store_id": store_id,
        "shift_id": shift_id,
        "payment_method": "CASH",
        "pay_amount": 50000.0,
        "items": [
            {"product_id": prod_id, "qty": 5, "sell_price": 10000.0,
             "discount_amount": 0.0, "subtotal": 50000.0}
        ]
    }
    res = _run_checkout(client, headers, payload)
    assert res.status_code == 200, f"Checkout harusnya berhasil dengan alokasi agregat: {res.text}"

    # Verifikasi database state
    with TestingSessionLocal() as db:
        # 1. Display rack (2 pcs) harus habis menjadi 0
        disp_after = db.query(ProductStock).filter(
            ProductStock.product_id == prod_id,
            ProductStock.warehouse_store_id == store_id,
            ProductStock.rack_shelf_id == rack_id
        ).first()
        assert disp_after.stock_qty == 0, f"Display rack harusnya 0, dapat: {disp_after.stock_qty}"

        # 2. Gudang (10 pcs) harus terpotong 3 menjadi 7
        wh_after = db.query(ProductStock).filter(
            ProductStock.product_id == prod_id,
            ProductStock.warehouse_store_id == store_id,
            ProductStock.rack_shelf_id.is_(None)
        ).first()
        assert wh_after.stock_qty == 7, f"Gudang harusnya tersisa 7, dapat: {wh_after.stock_qty}"

        # 3. StockMovement harus mencatat kedua mutasi secara jujur
        movements = db.query(StockMovement).filter(
            StockMovement.product_id == prod_id,
            StockMovement.from_store_id == store_id
        ).order_by(StockMovement.id.asc()).all()

        assert len(movements) == 2, f"Harusnya ada 2 baris StockMovement, dapat: {len(movements)}"
        # Mutasi 1: -2 dari display rack
        assert movements[0].qty == -2
        assert movements[0].from_rack_id == rack_id
        # Mutasi 2: -3 dari gudang
        assert movements[1].qty == -3
        assert movements[1].from_rack_id is None





def test_pos_checkout_insufficient_stock_rolls_back_atomically(client_and_token):
    """Memverifikasi atomicity: checkout melebihi stok ditolak dan tidak membuat transaksi/mutasi stok."""
    client, headers = client_and_token

    with TestingSessionLocal() as db:
        store = db.query(WarehouseStore).first()
        user = db.query(User).filter(User.username == "admin").first()
        prod = db.query(Product).filter(Product.is_active == True).first()
        shift = _ensure_open_shift(db, user.id, store.id)

        stock = db.query(ProductStock).filter(
            ProductStock.product_id == prod.id,
            ProductStock.warehouse_store_id == store.id
        ).first()
        if not stock:
            stock = ProductStock(warehouse_store_id=store.id, product_id=prod.id, stock_qty=2)
            db.add(stock)
        stock.stock_qty = 2
        db.commit()
        db.refresh(stock)

        store_id, shift_id, prod_id = store.id, shift.id, prod.id
        sell_price = float(prod.sell_price)
        trx_before = db.query(Transaction).count()
        mov_before = db.query(StockMovement).count()

    payload = {
        "store_id": store_id,
        "shift_id": shift_id,
        "payment_method": "CASH",
        "pay_amount": sell_price * 99,
        "items": [
            {"product_id": prod_id, "qty": 99, "sell_price": sell_price,
             "discount_amount": 0.0, "subtotal": sell_price * 99}
        ]
    }
    res = _run_checkout(client, headers, payload)
    assert res.status_code == 400, res.text
    assert "Stok tidak mencukupi" in _err_msg(res)

    with TestingSessionLocal() as db:
        assert db.query(Transaction).count() == trx_before, "Transaksi tidak boleh dibuat saat rollback"
        assert db.query(StockMovement).count() == mov_before, "Mutasi stok tidak boleh dibuat saat rollback"
        stock = db.query(ProductStock).filter(
            ProductStock.product_id == prod_id,
            ProductStock.warehouse_store_id == store_id
        ).first()
        assert int(stock.stock_qty) == 2, "Stok tidak boleh berkurang saat checkout gagal"


def test_pos_checkout_invalid_product_rejected_atomically(client_and_token):
    """Memverifikasi atomicity: produk tidak valid/nonaktif ditolak tanpa efek samping."""
    client, headers = client_and_token

    with TestingSessionLocal() as db:
        store = db.query(WarehouseStore).first()
        user = db.query(User).filter(User.username == "admin").first()
        shift = _ensure_open_shift(db, user.id, store.id)
        db.commit()
        db.refresh(shift)
        store_id, shift_id = store.id, shift.id
        trx_before = db.query(Transaction).count()

    payload = {
        "store_id": store_id,
        "shift_id": shift_id,
        "payment_method": "CASH",
        "pay_amount": 5000,
        "items": [
            {"product_id": 999999, "qty": 1, "sell_price": 5000,
             "discount_amount": 0.0, "subtotal": 5000}
        ]
    }
    res = _run_checkout(client, headers, payload)
    assert res.status_code == 400, res.text

    with TestingSessionLocal() as db:
        assert db.query(Transaction).count() == trx_before


# =============================================================================
# ITEM 22 - END OF DAY (EOD): CLOSE DAY, Z-REPORT, DUPLICATE & MONTHLY
# =============================================================================
def test_eod_close_day_and_z_report_and_duplicate_rejection(client_and_token):
    client, headers = client_and_token
    target_date = date.today() - timedelta(days=3)

    with TestingSessionLocal() as db:
        store = db.query(WarehouseStore).first()
        user = db.query(User).filter(User.username == "admin").first()

        # Tutup semua shift OPEN sisa dari tes POS agar tak ada anomali shift pada tangga lain
        _close_all_open_shifts(db, store.id)

        closed_shift = ShiftLog(
            shift_number="Shift EOD-1",
            user_id=user.id,
            store_id=store.id,
            initial_cash_float=100000.0,
            total_cash_sales=250000.0,
            total_qris_sales=50000.0,
            total_debit_sales=0.0,
            total_credit_sales=0.0,
            discrepancy_amount=0.0,
            status=ShiftStatusEnum.CLOSED,
            start_time=datetime.combine(target_date, datetime.min.time()),
            end_time=datetime.combine(target_date, datetime.min.time())
        )
        db.add(closed_shift)
        db.commit()
        db.refresh(closed_shift)
        store_id = store.id

    closing_date = target_date.strftime("%Y-%m-%d")

    # 1. Close day pertama → sukses
    res = client.post("/api/eod/close-day",
                      json={"store_id": store_id, "closing_date": closing_date},
                      headers=headers)
    assert res.status_code == 200, res.text
    data = res.json()["z_report"]
    assert data["grand_total_sales"] == 300000.0
    assert data["total_cash"] == 250000.0
    assert data["total_qris"] == 50000.0
    assert data["status"] == "LOCKED"

    closing_no = data["closing_no"]

    # 2. Duplicate close → HTTP 400 (idempotent rejection)
    res2 = client.post("/api/eod/close-day",
                       json={"store_id": store_id, "closing_date": closing_date},
                       headers=headers)
    assert res2.status_code == 400, res2.text

    # 3. Z-report bisa diambil
    res3 = client.get(f"/api/eod/{closing_no}", headers=headers)
    assert res3.status_code == 200, res3.text
    assert res3.json()["closing_no"] == closing_no
    assert res3.json()["grand_total_sales"] == 300000.0

    # 4. History memuat closing
    hist = client.get("/api/eod/history", params={"store_id": store_id}, headers=headers)
    assert hist.status_code == 200
    assert any(c["closing_no"] == closing_no for c in hist.json())


def test_eod_close_day_rejects_if_open_shifts_exist(client_and_token):
    """SEC-EOD: close-day MENOLAK Tutup Hari jika masih ada shift OPEN pada tanggal target demi mencegah celah kecurangan."""
    client, headers = client_and_token
    target_date = date.today() - timedelta(days=4)

    with TestingSessionLocal() as db:
        store = db.query(WarehouseStore).first()
        user = db.query(User).filter(User.username == "admin").first()

        # Shift OPEN yang start-nya jatuh pada tanggal target; harus DITOLAK saat EOD
        open_shift = ShiftLog(
            shift_number="Shift-OPEN-FraudGuard",
            user_id=user.id,
            store_id=store.id,
            initial_cash_float=100000.0,
            status=ShiftStatusEnum.OPEN,
            start_time=datetime.combine(target_date, time(10, 0))
        )
        db.add(open_shift)
        db.commit()
        open_shift_id = open_shift.id
        store_id = store.id

    # 1. Jalankan EOD saat shift masih OPEN -> HARUS DITOLAK (HTTP 400)
    res = client.post("/api/eod/close-day",
                      json={"store_id": store_id, "closing_date": target_date.strftime("%Y-%m-%d")},
                      headers=headers)
    assert res.status_code == 400, res.text
    detail_msg = res.json().get("error", {}).get("message") or res.json().get("detail", "")
    assert "DITOLAK" in detail_msg
    assert "TERBUKA (OPEN)" in detail_msg
    assert "Shift-OPEN-FraudGuard" in detail_msg

    # 2. Pastikan shift di DB tetap berstatus OPEN (tidak ditutup diam-diam / uang laci tidak dipalsukan)
    with TestingSessionLocal() as db:
        s = db.query(ShiftLog).filter(ShiftLog.id == open_shift_id).first()
        assert s is not None
        assert s.status == ShiftStatusEnum.OPEN

    # 3. Sekarang tutup shift secara sah via endpoint /api/shifts/close dengan uang fisik dihitung
    close_shift_res = client.post("/api/shifts/close", json={
        "shift_id": open_shift_id,
        "actual_cash_counted": 100000.0,
        "discrepancy_note": "Hitung fisik kasir normal",
        "supervisor_username": "admin",
        "supervisor_password": "admin123"
    }, headers=headers)
    assert close_shift_res.status_code == 200, close_shift_res.text

    # 4. Setelah seluruh shift ditutup manual, eksekusi EOD ulang -> BERHASIL (HTTP 200)
    res_retry = client.post("/api/eod/close-day",
                            json={"store_id": store_id, "closing_date": target_date.strftime("%Y-%m-%d")},
                            headers=headers)
    assert res_retry.status_code == 200, res_retry.text
    z = res_retry.json()["z_report"]
    assert z["total_shifts_processed"] >= 1
    assert z["status"] == "LOCKED"


def test_open_shift_auto_closes_cross_day_stale(client_and_token):
    """F4-OP2: open_shift menutup otomatis shift OPEN lintas hari; shift OPEN hari yang sama tetap ditolak."""
    client, headers = client_and_token

    with TestingSessionLocal() as db:
        store = db.query(WarehouseStore).first()
        user = db.query(User).filter(User.username == "admin").first()
        store_id = store.id
        user_id = user.id
        db.query(ShiftLog).filter(
            ShiftLog.user_id == user_id, ShiftLog.status == ShiftStatusEnum.OPEN
        ).delete()
        db.commit()

        stale = ShiftLog(
            shift_number="UJI-STALE", register_no="POS-01", user_id=user_id, store_id=store_id,
            initial_cash_float=100000.0, total_cash_sales=25000.0,
            status=ShiftStatusEnum.OPEN,
            start_time=datetime.combine(date.today() - timedelta(days=1), time(9, 0))
        )
        db.add(stale)
        db.commit()
        stale_id = stale.id

    res = client.post(
        "/api/shifts/open",
        json={"store_id": store_id, "shift_number": "UJI-NEW", "register_no": "POS-01", "initial_cash_float": 50000.0},
        headers=headers
    )
    assert res.status_code == 200, res.text
    new_id = res.json()["shift_id"]

    with TestingSessionLocal() as db:
        s = db.query(ShiftLog).filter(ShiftLog.id == stale_id).first()
        assert s.status == ShiftStatusEnum.CLOSED
        assert s.end_time == datetime.combine(date.today() - timedelta(days=1), time(23, 59, 59))
        assert float(s.expected_cash_end) == 125000.0
        # ⚡ Verifikasi flag auto-close dan tidak ada asumsi selisih = 0
        assert s.is_auto_closed is True
        assert s.is_reconciled is False
        assert s.actual_cash_counted is None
        assert s.discrepancy_amount is None
        assert "otomatis" in (s.discrepancy_note or "")

    # ⚡ EOD-RECON-GUARD: Tutup Hari (EOD) untuk tanggal kemarin harus DITOLAK karena ada shift auto-closed belum direkonsiliasi
    stale_date_str = (date.today() - timedelta(days=1)).strftime("%Y-%m-%d")
    res_eod_blocked = client.post(
        "/api/eod/close-day",
        json={"store_id": store_id, "closing_date": stale_date_str},
        headers=headers
    )
    assert res_eod_blocked.status_code == 400, res_eod_blocked.text
    eod_err = res_eod_blocked.json().get("error", {}).get("message") or res_eod_blocked.json().get("detail", "")
    assert "DITOLAK" in eod_err
    assert "Auto-Closed" in eod_err or "direkonsiliasi" in eod_err

    # ⚡ SUPERVISOR RECONCILIATION: Supervisor merekonsiliasi fisik kas laci
    res_recon = client.post(
        f"/api/shifts/{stale_id}/reconcile",
        json={
            "actual_cash_counted": 120000.0,
            "notes": "Kas fisik dihitung oleh SPV, selisih kurang Rp 5.000 karena selisih kembalian",
            "supervisor_password": "admin123"
        },
        headers=headers
    )
    assert res_recon.status_code == 200, res_recon.text
    recon_data = res_recon.json()
    assert recon_data["is_auto_closed"] is True
    assert recon_data["is_reconciled"] is True
    assert recon_data["actual_cash_counted"] == 120000.0
    assert recon_data["discrepancy_amount"] == -5000.0

    # Setelah rekonsiliasi selesai, EOD tanggal kemarin dapat diproses dengan benar
    res_eod_ok = client.post(
        "/api/eod/close-day",
        json={"store_id": store_id, "closing_date": stale_date_str},
        headers=headers
    )
    assert res_eod_ok.status_code == 200, res_eod_ok.text
    assert res_eod_ok.json()["z_report"]["total_shifts_processed"] >= 1

    # Shift OPEN pada hari yang sama tetap ditolak (wajib tutup manual / via EOD)
    with TestingSessionLocal() as db:
        s_same = ShiftLog(
            shift_number="UJI-SAME", register_no="POS-01", user_id=user_id, store_id=store_id,
            initial_cash_float=0, status=ShiftStatusEnum.OPEN, start_time=datetime.now()
        )
        db.add(s_same)
        db.commit()
        s_same_id = s_same.id

    res2 = client.post(
        "/api/shifts/open",
        json={"store_id": store_id, "shift_number": "UJI-NEW2", "register_no": "POS-01", "initial_cash_float": 50000.0},
        headers=headers
    )
    assert res2.status_code == 400, res2.text

    # Bersihkan shift & closing uji agar tidak mengganggu test lain
    with TestingSessionLocal() as db:
        db.query(JournalLine).delete()
        db.query(JournalEntry).delete()
        db.query(DailyClosing).filter(
            DailyClosing.store_id == store_id,
            DailyClosing.closing_date == date.today() - timedelta(days=1)
        ).delete()
        db.query(ShiftLog).filter(ShiftLog.id.in_([stale_id, s_same_id, new_id])).delete()
        db.commit()


def test_eod_close_month_consolidates_daily_closings(client_and_token):
    """Memverifikasi End of Month mengkonsolidasi Z-Report harian menjadi EOM Report."""
    client, headers = client_and_token

    # Gunakan bulan 2 bulan ke belakang yang pasti belum pernah ditutup dalam run ini
    # (jenuh dari tanggal EOD lain yang hanya menyentuh beberapa hari terakhir)
    today = date.today()
    two_back_last_day = (today.replace(day=1) - timedelta(days=1)).replace(day=1) - timedelta(days=1)
    period_year, period_month = two_back_last_day.year, two_back_last_day.month
    rep_date = two_back_last_day.replace(day=15)  # tanggal representatif dalam periode tsb

    with TestingSessionLocal() as db:
        store = db.query(WarehouseStore).first()
        user = db.query(User).filter(User.username == "admin").first()
        store_id = store.id

        if db.query(DailyClosing).filter(
            DailyClosing.store_id == store_id,
            DailyClosing.closing_date == rep_date
        ).count() == 0:
            closing = DailyClosing(
                closing_no=f"Z-EOD-{store_id}-{rep_date.strftime('%Y%m%d')}",
                store_id=store_id,
                closing_date=rep_date,
                total_shifts=1,
                total_transactions=5,
                grand_total_sales=100000.0,
                total_cash=100000.0,
                total_qris=0.0,
                total_debit=0.0,
                total_credit=0.0,
                total_cash_float=100000.0,
                total_discrepancy=0.0,
                closed_by=user.id,
                status=ClosingStatusEnum.LOCKED
            )
            db.add(closing)
            db.commit()

    res = client.post("/api/eod/close-month",
                      json={"store_id": store_id, "period_year": period_year, "period_month": period_month},
                      headers=headers)
    if res.status_code == 200:
        data = res.json()["eom_report"]
        assert data["period"] == f"{period_year}-{period_month:02d}"
        assert data["total_transactions"] == 5
        assert data["grand_total_sales"] == 100000.0
    else:
        # Bila EOM sudah ditutup sebelumnya pada periode ini, endpoint menolak idempoten (400)
        assert res.status_code == 400, res.text


def test_close_month_integrity_error_handled_cleanly(client_and_token, monkeypatch):
    """
    ⚡ CONC-EOM: Memverifikasi penanganan IntegrityError pada saat close_the_month
    mengembalikan HTTP 409 dengan pesan ramah dan bukan HTTP 500 mentah.
    """
    from sqlalchemy.exc import IntegrityError
    from sqlalchemy.orm import Session
    client, headers = client_and_token

    with TestingSessionLocal() as db:
        store = db.query(WarehouseStore).first()
        store_id = store.id
        user = db.query(User).filter(User.username == "admin").first()
        # Siapkan daily closing dummy di periode lampau yang tidak memiliki aktivitas transaksi gantung
        test_year, test_month = 2025, 5
        closing = DailyClosing(
            closing_no="Z-EOD-TEST-MAY-01",
            store_id=store_id,
            closing_date=date(test_year, test_month, 1),
            total_shifts=1,
            total_transactions=1,
            grand_total_sales=50000.0,
            total_cash=50000.0,
            closed_by=user.id,
            status=ClosingStatusEnum.LOCKED
        )
        db.add(closing)
        db.commit()

    # Simulasikan IntegrityError saat flush MonthlyClosing (misal benturan constraint uq_monthly_closing_store_period)
    original_flush = Session.flush

    def fake_flush(self, *args, **kwargs):
        for obj in self.new:
            if isinstance(obj, MonthlyClosing):
                raise IntegrityError("INSERT INTO monthly_closings", {}, Exception("Duplicate entry for key 'uq_monthly_closing_store_period'"))
        return original_flush(self, *args, **kwargs)

    monkeypatch.setattr(Session, "flush", fake_flush)

    res = client.post(
        "/api/eod/close-month",
        json={"store_id": store_id, "period_year": test_year, "period_month": test_month},
        headers=headers
    )
    assert res.status_code == 409, res.text
    err_msg = res.json().get("error", {}).get("message") or res.json().get("detail", "")
    assert "Tutup Buku Bulanan" in err_msg
    assert "sudah pernah diproses oleh pengguna lain" in err_msg

    monkeypatch.undo()

    # Bersihkan daily closing uji
    with TestingSessionLocal() as db:
        db.query(DailyClosing).filter(DailyClosing.closing_no == "Z-EOD-TEST-MAY-01").delete()
        db.commit()


# =============================================================================
# ITEM 23 - STOCK OPNAME ENGINE: START → COUNT → FINALIZE
# =============================================================================
def test_opname_start_count_finalize_full_flow(client_and_token):
    client, headers = client_and_token

    with TestingSessionLocal() as db:
        store = db.query(WarehouseStore).first()
        prod = db.query(Product).filter(Product.is_active == True).first()
        rows = db.query(ProductStock).filter(
            ProductStock.product_id == prod.id,
            ProductStock.warehouse_store_id == store.id
        ).all()
        if not rows:
            rows = [ProductStock(warehouse_store_id=store.id, product_id=prod.id, stock_qty=10)]
            db.add(rows[0])
        # Set TOTAL stok toko = 10 (fisik 8 → selisih -2), konversikan seluruh saldo ke baris pertama
        rows[0].stock_qty = 10
        for r in rows[1:]:
            r.stock_qty = 0
        db.commit()
        db.refresh(rows[0])
        store_id = store.id
        prod_id = prod.id

        # Bersihkan sesi opname aktif sisa agar start baru diperbolehkan
        _cancel_active_opname(db, store_id)

    # 1. Start sesi opname FULL_STORE
    res = client.post("/api/inventory/opname/start",
                      json={"store_id": store_id, "opname_type": "FULL_STORE", "notes": "Audit 1"},
                      headers=headers)
    assert res.status_code == 200, res.text
    session = res.json()
    session_id = session["id"]
    assert session["status"] == "IN_PROGRESS"
    assert session["total_items"] >= 1

    # 2. Hitung seluruh item bertahap: Gudang (0) -> Selesai Gudang -> Display (target=8) -> Selesai Display
    with TestingSessionLocal() as db:
        prods = db.query(Product).filter(Product.is_active == True).all()
        wh_counts = []
        disp_counts = []
        for p in prods:
            sys_stock = db.query(func.coalesce(func.sum(ProductStock.stock_qty), 0)).filter(
                ProductStock.product_id == p.id,
                ProductStock.warehouse_store_id == store_id
            ).scalar() or 0
            physical = 8 if p.id == prod_id else int(sys_stock)
            wh_counts.append({"product_id": p.id, "physical_qty_warehouse": 0})
            disp_counts.append({"product_id": p.id, "physical_qty_display": physical})

    assert client.post(f"/api/inventory/opname/{session_id}/count", json={"items": wh_counts}, headers=headers).status_code == 200
    assert client.post(f"/api/inventory/opname/{session_id}/complete-warehouse", json={"uncounted_mode": "reject"}, headers=headers).status_code == 200
    count_res = client.post(
        f"/api/inventory/opname/{session_id}/count",
        json={"items": disp_counts},
        headers=headers
    )
    assert count_res.status_code == 200, count_res.text
    assert count_res.json()["updated_items"] == len(disp_counts)
    assert client.post(f"/api/inventory/opname/{session_id}/complete-display", json={"uncounted_mode": "reject"}, headers=headers).status_code == 200

    # 3. Finalize → seluruh item terhitung, stok produk target disesuaikan 10 → 8
    fin_res = client.post(f"/api/inventory/opname/{session_id}/finalize",
                          json={"notes": "Selisih fisik tercatat"},
                          headers=headers)
    assert fin_res.status_code == 200, fin_res.text
    assert fin_res.json()["adjusted_items_count"] == 1

    with TestingSessionLocal() as db:
        sess = db.query(StockOpnameSession).filter(StockOpnameSession.id == session_id).first()
        assert sess.status == OpnameStatusEnum.FINALIZED

        new_total = db.query(func.coalesce(func.sum(ProductStock.stock_qty), 0)).filter(
            ProductStock.product_id == prod_id,
            ProductStock.warehouse_store_id == store_id
        ).scalar() or 0
        assert int(new_total) == 8, "Total stok toko harus disesuaikan sesuai hasil hitungan fisik"

        mov = db.query(StockMovement).filter(
            StockMovement.movement_type == MovementTypeEnum.STOCK_OPNAME,
            StockMovement.product_id == prod_id
        ).order_by(StockMovement.id.desc()).first()
        assert mov is not None
        assert mov.qty == -2


def test_opname_reconciliation_excludes_void_transactions_and_uses_stock_movements(client_and_token):
    """
    ⚡ OPNAME-SSOT: Memverifikasi rekonsiliasi KKSO menggunakan StockMovement (SSOT)
    dan mengabaikan transaksi berstatus VOID (tidak bocor ke sales_out_qty).
    """
    client, headers = client_and_token

    with TestingSessionLocal() as db:
        store = db.query(WarehouseStore).first()
        prod = db.query(Product).filter(Product.is_active == True).first()
        rows = db.query(ProductStock).filter(
            ProductStock.product_id == prod.id,
            ProductStock.warehouse_store_id == store.id
        ).all()
        if not rows:
            rows = [ProductStock(warehouse_store_id=store.id, product_id=prod.id, stock_qty=10)]
            db.add(rows[0])
        rows[0].stock_qty = 10
        for r in rows[1:]:
            r.stock_qty = 0
        db.commit()
        db.refresh(rows[0])
        store_id = store.id
        prod_id = prod.id

        _cancel_active_opname(db, store_id)

    # 1. Start sesi opname FULL_STORE (baseline stock tercatat = 10)
    res = client.post(
        "/api/inventory/opname/start",
        json={"store_id": store_id, "opname_type": "FULL_STORE", "notes": "Test SSOT Void Exclusion"},
        headers=headers
    )
    assert res.status_code == 200, res.text
    session = res.json()
    session_id = session["id"]
    assert session["status"] == "IN_PROGRESS"

    # 2. Simulasikan kejadian saat sesi opname berjalan:
    # A. Transaksi VOID dengan detail 3 pcs (tidak ada StockMovement karena dibatalkan)
    # B. Transaksi REAL (CASHIER_SALE) 1 pcs dengan StockMovement resmi (stok fisik berkurang 10 -> 9)
    with TestingSessionLocal() as db:
        user = db.query(User).filter(User.username == "admin").first()
        shift = db.query(ShiftLog).filter(ShiftLog.store_id == store_id).first()
        if not shift:
            shift = ShiftLog(
                shift_number="Shift 1",
                register_no="POS-01",
                store_id=store_id,
                user_id=user.id,
                initial_cash_float=100000.0,
                status=ShiftStatusEnum.OPEN
            )
            db.add(shift)
            db.flush()
        shift_id = shift.id

        # A: Transaksi VOID (status="VOID")
        trx_void = Transaction(
            transaction_no=f"TRX-VOID-OPNAME-{datetime.now().strftime('%Y%m%d%H%M%S%f')[:17]}",
            shift_id=shift_id,
            store_id=store_id,
            user_id=user.id,
            subtotal=30000.0,
            grand_total=30000.0,
            payment_method=PaymentMethodEnum.CASH,
            pay_amount=30000.0,
            change_amount=0.0,
            status="VOID",
            created_at=datetime.now()
        )
        db.add(trx_void)
        db.flush()
        db.add(TransactionDetail(
            transaction_id=trx_void.id,
            product_id=prod_id,
            qty=3,
            sell_price=10000.0,
            subtotal=30000.0
        ))

        # B: Mutasi riil penjualan kasir (CASHIER_SALE) 1 unit
        # Mengurangi stok fisik toko dari 10 -> 9
        st = db.query(ProductStock).filter(
            ProductStock.product_id == prod_id,
            ProductStock.warehouse_store_id == store_id
        ).first()
        st.stock_qty = 9

        db.add(StockMovement(
            movement_no=f"SALE-OPNAME-TEST-{datetime.now().strftime('%Y%m%d%H%M%S%f')[:17]}",
            product_id=prod_id,
            from_store_id=store_id,
            qty=-1,
            unit_cost=1000.0,
            movement_type=MovementTypeEnum.CASHIER_SALE,
            reference_no="TRX-SALE-TEST",
            notes="Penjualan Real saat Opname",
            created_by=user.id,
            created_at=datetime.now()
        ))
        db.commit()

    # 3. Tahap Gudang kosong (0) lalu hitung Display: di toko fisik tersisa 9 pcs (10 awal - 1 terjual)
    assert client.post(f"/api/inventory/opname/{session_id}/complete-warehouse", json={"uncounted_mode": "zero"}, headers=headers).status_code == 200
    with TestingSessionLocal() as db:
        prods = db.query(Product).filter(Product.is_active == True).all()
        item_counts = []
        for p in prods:
            sys_stock = db.query(func.coalesce(func.sum(ProductStock.stock_qty), 0)).filter(
                ProductStock.product_id == p.id,
                ProductStock.warehouse_store_id == store_id
            ).scalar() or 0
            physical = 9 if p.id == prod_id else int(sys_stock)
            item_counts.append({
                "product_id": p.id,
                "physical_qty_display": physical,
            })

    count_res = client.post(
        f"/api/inventory/opname/{session_id}/count",
        json={"items": item_counts},
        headers=headers
    )
    assert count_res.status_code == 200, count_res.text
    assert client.post(f"/api/inventory/opname/{session_id}/complete-display", json={"uncounted_mode": "reject"}, headers=headers).status_code == 200

    # 4. Verifikasi rekonsiliasi: sales_out_qty harus 1 (hanya mutasi real), BUKAN 4 (1 + 3 void)
    recon_res = client.get(
        f"/api/inventory/opname/{session_id}/reconciliation",
        headers=headers
    )
    assert recon_res.status_code == 200, recon_res.text
    recon_data = recon_res.json()
    target_item = next(it for it in recon_data["items"] if it["product_id"] == prod_id)

    assert float(target_item["captured_system_stock"]) == 10.0
    assert float(target_item["sales_out_qty"]) == 1.0, f"Expected 1.0 but got {target_item['sales_out_qty']} (VOID transaction leaked!)"
    assert float(target_item["adjusted_system_stock"]) == 9.0
    assert float(target_item["total_physical_qty"]) == 9.0
    assert float(target_item["difference_qty"]) == 0.0, f"Expected diff 0.0 but got {target_item['difference_qty']}"

    # 5. Finalize → tidak boleh ada selisih semu (adjusted_items_count == 0)
    fin_res = client.post(
        f"/api/inventory/opname/{session_id}/finalize",
        json={"notes": "Finalisasi test SSOT"},
        headers=headers
    )
    assert fin_res.status_code == 200, fin_res.text
    assert fin_res.json()["adjusted_items_count"] == 0

    with TestingSessionLocal() as db:
        sess = db.query(StockOpnameSession).filter(StockOpnameSession.id == session_id).first()
        assert sess.status == OpnameStatusEnum.FINALIZED

        final_stock = db.query(func.coalesce(func.sum(ProductStock.stock_qty), 0)).filter(
            ProductStock.product_id == prod_id,
            ProductStock.warehouse_store_id == store_id
        ).scalar() or 0
        assert int(final_stock) == 9


def test_opname_finalize_rejects_uncounted_items(client_and_token):
    """Memverifikasi validasi: finalisasi ditolak bila masih ada item yang belum dihitung."""
    client, headers = client_and_token

    with TestingSessionLocal() as db:
        store = db.query(WarehouseStore).first()
        store_id = store.id
        _cancel_active_opname(db, store_id)

    res = client.post("/api/inventory/opname/start",
                      json={"store_id": store_id, "opname_type": "FULL_STORE"},
                      headers=headers)
    assert res.status_code == 200, res.text
    session_id = res.json()["id"]

    # 1. Tahap belum diselesaikan -> harus ditolak
    fin_phase = client.post(f"/api/inventory/opname/{session_id}/finalize", json={}, headers=headers)
    assert fin_phase.status_code == 400, fin_phase.text
    assert "Gudang dan Display" in _err_msg(fin_phase)

    # 2. Setelah fase ditutup tanpa nol (leave_uncounted), finalisasi penuh atas item belum dihitung tetap ditolak
    assert client.post(f"/api/inventory/opname/{session_id}/complete-warehouse", json={"uncounted_mode": "leave_uncounted"}, headers=headers).status_code == 200
    assert client.post(f"/api/inventory/opname/{session_id}/complete-display", json={"uncounted_mode": "leave_uncounted"}, headers=headers).status_code == 200
    fin = client.post(f"/api/inventory/opname/{session_id}/finalize", json={}, headers=headers)
    assert fin.status_code == 400, fin.text
    assert "belum dihitung" in _err_msg(fin)


def test_mobile_opname_unauthenticated_flow(client_and_token):
    """
    Memverifikasi keamanan alur Mobile Web KKSO lewat HP (LAN / Wi-Fi):
    1. Akses tanpa login & tanpa token sesi KKSO DITOLAK (HTTP 401).
    2. Akses dengan token yang salah DITOLAK (HTTP 403).
    3. Akses dengan token sesi sah (dari QR Code kasir) DIIZINKAN (HTTP 200) dan mencatat nama operator.
    4. Endpoint audit/manajerial (sessions list, revisions, reconciliation, lock-draft, finalize)
       tetap membutuhkan otentikasi login akun (HTTP 401 jika tanpa JWT).
    """
    client, headers = client_and_token

    with TestingSessionLocal() as db:
        store = db.query(WarehouseStore).first()
        store_id = store.id
        prod = db.query(Product).filter(Product.is_active == True).first()
        prod_id = prod.id
        barcode = prod.barcode or prod.sku
        _cancel_active_opname(db, store_id)

    # 1. Desktop Admin memulai sesi KKSO dan mendapatkan session_token
    res = client.post("/api/inventory/opname/start",
                      json={"store_id": store_id, "opname_type": "FULL_STORE"},
                      headers=headers)
    assert res.status_code == 200, res.text
    session_data = res.json()
    session_id = session_data["id"]
    session_token = session_data.get("session_token")
    assert session_token is not None and len(session_token) > 0

    # 2. Tamu asing di Wi-Fi (NO LOGIN & NO TOKEN) DITOLAK (HTTP 401)
    unauth_detail = client.get(f"/api/inventory/opname/{session_id}")
    assert unauth_detail.status_code == 401, unauth_detail.text

    unauth_count = client.post(
        f"/api/inventory/opname/{session_id}/count",
        json={"items": [{"product_id": prod_id, "physical_qty_display": 10, "physical_qty_warehouse": 0}]}
    )
    assert unauth_count.status_code == 401, unauth_count.text

    unauth_add = client.post(f"/api/inventory/opname/{session_id}/add-item?barcode_or_sku={barcode}")
    assert unauth_add.status_code == 401, unauth_add.text

    # 3. Tamu dengan token palsu / tidak valid DITOLAK (HTTP 403)
    wrong_count = client.post(
        f"/api/inventory/opname/{session_id}/count",
        json={"items": [{"product_id": prod_id, "physical_qty_display": 10, "physical_qty_warehouse": 0}]},
        headers={"X-Opname-Token": "invalid_token_12345"},
    )
    assert wrong_count.status_code == 403, wrong_count.text

    # 4. HP Petugas yang men-scan QR Code sah (membawa header X-Opname-Token) BERHASIL (HTTP 200)
    # A. Detail KKSO via header X-Opname-Token
    valid_detail = client.get(
        f"/api/inventory/opname/{session_id}",
        headers={"X-Opname-Token": session_token},
    )
    assert valid_detail.status_code == 200, valid_detail.text
    assert valid_detail.json()["session"]["id"] == session_id

    # B. Di tahap Gudang, input Display wajib DITOLAK (409), lalu input Gudang via token HP BERHASIL
    blocked_disp = client.post(
        f"/api/inventory/opname/{session_id}/count",
        json={"counted_by": "Budi Handphone", "items": [{"product_id": prod_id, "physical_qty_display": 12}]},
        headers={"X-Opname-Token": session_token},
    )
    assert blocked_disp.status_code == 409, blocked_disp.text

    valid_count = client.post(
        f"/api/inventory/opname/{session_id}/count",
        json={
            "counted_by": "Budi Handphone",
            "items": [{
                "product_id": prod_id,
                "physical_qty_warehouse": 3,
                "notes": "Input Fisik Gudang Rak A"
            }]
        },
        headers={"X-Opname-Token": session_token},
    )
    assert valid_count.status_code == 200, valid_count.text
    assert valid_count.json()["updated_items"] == 1
    assert "Budi Handphone" in valid_count.json()["counted_by"]

    # Mode 'zero' menolkan produk yang belum dihitung -> wajib akun login berizin, token HP saja DITOLAK (403)
    assert client.post(
        f"/api/inventory/opname/{session_id}/complete-warehouse",
        json={"uncounted_mode": "zero"},
        headers={"X-Opname-Token": session_token},
    ).status_code == 403

    assert client.post(
        f"/api/inventory/opname/{session_id}/complete-warehouse",
        json={"uncounted_mode": "leave_uncounted"},
        headers={"X-Opname-Token": session_token},
    ).status_code == 200

    valid_disp = client.post(
        f"/api/inventory/opname/{session_id}/count",
        json={
            "counted_by": "Budi Handphone",
            "items": [{
                "product_id": prod_id,
                "physical_qty_display": 12,
                "notes": "Input Fisik Rak A"
            }]
        },
        headers={"X-Opname-Token": session_token},
    )
    assert valid_disp.status_code == 200, valid_disp.text

    # Verifikasi database terupdate dan mencatat operator & status per lokasi
    with TestingSessionLocal() as db:
        op_item = db.query(StockOpnameItem).filter(
            StockOpnameItem.session_id == session_id,
            StockOpnameItem.product_id == prod_id
        ).first()
        assert op_item is not None
        assert op_item.is_warehouse_counted is True
        assert op_item.is_display_counted is True
        assert op_item.is_counted is True
        assert op_item.is_revised is False
        assert op_item.physical_qty_display == 12
        assert op_item.physical_qty_warehouse == 3
        assert op_item.total_physical_qty == 15
        assert "Budi Handphone" in op_item.notes

    # C. Menambahkan produk via header X-Opname-Token & X-Opname-Operator
    valid_add = client.post(
        f"/api/inventory/opname/{session_id}/add-item?barcode_or_sku={barcode}",
        headers={
            "X-Opname-Token": session_token,
            "X-Opname-Operator": "Budi Handphone"
        }
    )
    assert valid_add.status_code == 200, valid_add.text

    # 5. Endpoint backoffice/manajerial DITOLAK jika tanpa login akun (HTTP 401)
    assert client.get("/api/inventory/opname/sessions").status_code == 401
    assert client.get(f"/api/inventory/opname/{session_id}/revisions").status_code == 401
    assert client.get(f"/api/inventory/opname/{session_id}/reconciliation").status_code == 401
    assert client.get("/api/inventory/stock-card?product_id=1").status_code == 401
    assert client.get("/api/inventory/daily-balances").status_code == 401
    assert client.post(f"/api/inventory/opname/{session_id}/lock-draft").status_code == 401
    assert client.post(f"/api/inventory/opname/{session_id}/finalize", json={}).status_code == 401


def test_opname_count_batch_with_duplicate_products_applies_all(client_and_token):
    """
    Memverifikasi bahwa pengiriman hitungan fisik yang memuat product_id yang sama berulang kali
    dalam satu payload batch diproses berurutan tanpa ada item yang hilang/dropped.
    """
    client, headers = client_and_token

    with TestingSessionLocal() as db:
        store = db.query(WarehouseStore).first()
        prod = db.query(Product).filter(Product.is_active == True).first()
        store_id = store.id
        prod_id = prod.id
        _cancel_active_opname(db, store_id)

    # Start session
    res = client.post("/api/inventory/opname/start",
                      json={"store_id": store_id, "opname_type": "FULL_STORE", "notes": "Test Dupl"},
                      headers=headers)
    assert res.status_code == 200, res.text
    session_id = res.json()["id"]

    # Kirim 2 update Gudang berurutan, selesaikan Gudang, lalu kirim 2 update Display berurutan
    wh_batch = [
        {"product_id": prod_id, "physical_qty_warehouse": 3, "notes": "WH 1"},
        {"product_id": prod_id, "physical_qty_warehouse": 7, "notes": "WH 2"}
    ]
    count_wh = client.post(f"/api/inventory/opname/{session_id}/count", json={"items": wh_batch}, headers=headers)
    assert count_wh.status_code == 200, count_wh.text
    assert count_wh.json()["updated_items"] == 2
    assert client.post(f"/api/inventory/opname/{session_id}/complete-warehouse", json={"uncounted_mode": "zero"}, headers=headers).status_code == 200

    disp_batch = [
        {"product_id": prod_id, "physical_qty_display": 2, "notes": "Disp 1"},
        {"product_id": prod_id, "physical_qty_display": 5, "notes": "Disp 2"}
    ]
    count_res = client.post(
        f"/api/inventory/opname/{session_id}/count",
        json={"items": disp_batch},
        headers=headers
    )
    assert count_res.status_code == 200, count_res.text
    # Seluruh 2 pembaruan harus diproses (updated_items == 2)
    assert count_res.json()["updated_items"] == 2

    with TestingSessionLocal() as db:
        op_item = db.query(StockOpnameItem).filter(
            StockOpnameItem.session_id == session_id,
            StockOpnameItem.product_id == prod_id
        ).first()
        assert op_item is not None
        assert op_item.physical_qty_display == 5
        assert op_item.physical_qty_warehouse == 7
        assert op_item.total_physical_qty == 12
        _cancel_active_opname(db, store_id)


def test_single_stock_opname_storewide_when_rack_none(client_and_token):
    """Temuan 1 & 4: Koreksi stok satuan tanpa rack_id harus menjumlahkan seluruh rak toko (bukan membuat baris gudang baru) & update DailyStockBalance."""
    from datetime import date
    from app.models import Category, RackShelf, DailyStockBalance
    import uuid

    client, headers = client_and_token
    with TestingSessionLocal() as db:
        store = db.query(WarehouseStore).first()
        _cancel_active_opname(db, store.id)

        rack = RackShelf(warehouse_store_id=store.id, code=f"RK-{uuid.uuid4().hex[:4]}", name="Rak Display Test")
        db.add(rack)
        db.flush()

        prod = Product(
            code=f"QR-{uuid.uuid4().hex[:6]}",
            sku=f"SKU-QR-{uuid.uuid4().hex[:6]}",
            barcode=f"899{uuid.uuid4().hex[:9]}",
            name="Produk Koreksi Multi Rak",
            buy_price=Decimal("4000.00"),
            sell_price=Decimal("6000.00"),
            unit="PCS",
            is_active=True,
        )
        db.add(prod)
        db.flush()

        # Stok hanya ada di rak display = 30 (tidak ada baris gudang rack_shelf_id=None)
        db.add(ProductStock(product_id=prod.id, warehouse_store_id=store.id, rack_shelf_id=rack.id, stock_qty=Decimal("30.000")))
        db.add(DailyStockBalance(
            store_id=store.id, product_id=prod.id, balance_date=date.today(),
            opening_qty=Decimal("30.000"), closing_qty=Decimal("30.000"),
            buy_price=Decimal("4000.00"), total_cost_value=Decimal("120000.00"),
        ))
        db.commit()
        store_id, prod_id = store.id, prod.id

    res = client.post("/api/inventory/stock-opname", json={
        "product_id": prod_id,
        "store_id": store_id,
        "actual_qty": 25,
        "notes": "Koreksi total toko 30 -> 25",
    }, headers=headers)
    assert res.status_code == 200, res.text
    assert res.json()["difference"] == -5.0

    with TestingSessionLocal() as db:
        tot = db.query(func.coalesce(func.sum(ProductStock.stock_qty), 0)).filter(
            ProductStock.product_id == prod_id, ProductStock.warehouse_store_id == store_id
        ).scalar()
        assert Decimal(str(tot)) == Decimal("25.000")
        dsb = db.query(DailyStockBalance).filter_by(store_id=store_id, product_id=prod_id, balance_date=date.today()).first()
        assert dsb is not None
        assert Decimal(str(dsb.opname_deficit_qty)) == Decimal("5.000")
        assert Decimal(str(dsb.closing_qty)) == Decimal("25.000")


def test_opname_by_category_partial_finalize_and_sessions_token(client_and_token):
    """Temuan 3, 5, & 6: Opname BY_CATEGORY, filter kategori, finalisasi parsial item terhitung, & token di /opname/sessions."""
    from app.models import Category
    import uuid

    client, headers = client_and_token
    with TestingSessionLocal() as db:
        store = db.query(WarehouseStore).first()
        _cancel_active_opname(db, store.id)

        cat_target = Category(name=f"Minuman Uji {uuid.uuid4().hex[:5]}", is_active=True)
        cat_other = Category(name=f"Snack Uji {uuid.uuid4().hex[:5]}", is_active=True)
        db.add_all([cat_target, cat_other])
        db.flush()

        p1 = Product(code=f"CT1-{uuid.uuid4().hex[:5]}", sku=f"SK1-{uuid.uuid4().hex[:5]}", barcode=f"771{uuid.uuid4().hex[:8]}", name="Teh Uji 1", category_id=cat_target.id, buy_price=Decimal("3000.00"), sell_price=Decimal("5000.00"), is_active=True)
        p2 = Product(code=f"CT2-{uuid.uuid4().hex[:5]}", sku=f"SK2-{uuid.uuid4().hex[:5]}", barcode=f"772{uuid.uuid4().hex[:8]}", name="Kopi Uji 2", category_id=cat_target.id, buy_price=Decimal("4000.00"), sell_price=Decimal("7000.00"), is_active=True)
        p3 = Product(code=f"CT3-{uuid.uuid4().hex[:5]}", sku=f"SK3-{uuid.uuid4().hex[:5]}", barcode=f"773{uuid.uuid4().hex[:8]}", name="Keripik Lain", category_id=cat_other.id, buy_price=Decimal("2000.00"), sell_price=Decimal("4000.00"), is_active=True)
        db.add_all([p1, p2, p3])
        db.flush()
        db.add_all([
            ProductStock(product_id=p1.id, warehouse_store_id=store.id, stock_qty=Decimal("10.000")),
            ProductStock(product_id=p2.id, warehouse_store_id=store.id, stock_qty=Decimal("8.000")),
            ProductStock(product_id=p3.id, warehouse_store_id=store.id, stock_qty=Decimal("15.000")),
        ])
        db.commit()
        store_id, cat_id, cat_name = store.id, cat_target.id, cat_target.name
        p1_id, p2_id, p3_id = p1.id, p2.id, p3.id

    start_res = client.post("/api/inventory/opname/start", json={
        "store_id": store_id,
        "opname_type": "BY_CATEGORY",
        "target_category_id": cat_id,
        "notes": "Audit Minuman",
    }, headers=headers)
    assert start_res.status_code == 200, start_res.text
    s_data = start_res.json()
    session_id = s_data["id"]
    assert s_data["opname_type"] == "BY_CATEGORY"
    assert s_data["target_category_id"] == cat_id
    assert s_data["target_category_name"] == cat_name
    assert s_data["total_items"] == 2

    # /opname/sessions mengembalikan session_token aktif & target_category_name
    list_res = client.get(f"/api/inventory/opname/sessions?store_id={store_id}", headers=headers)
    assert list_res.status_code == 200
    found_s = next(s for s in list_res.json() if s["id"] == session_id)
    assert found_s["session_token"]
    assert found_s["target_category_name"] == cat_name

    # Detail query q= mendukung pencarian berdasarkan nama kategori
    det_res = client.get(f"/api/inventory/opname/{session_id}?q={cat_name}", headers=headers)
    assert det_res.status_code == 200
    pids_in_sheet = {it["product_id"] for it in det_res.json()["items"]}
    assert pids_in_sheet == {p1_id, p2_id}
    assert p3_id not in pids_in_sheet

    # Hitung hanya p1 (p2 dibiarkan uncounted), uji finalisasi parsial
    assert client.post(f"/api/inventory/opname/{session_id}/count", json={
        "items": [{"product_id": p1_id, "physical_qty_warehouse": 0}]
    }, headers=headers).status_code == 200
    assert client.post(f"/api/inventory/opname/{session_id}/complete-warehouse", json={"uncounted_mode": "leave_uncounted"}, headers=headers).status_code == 200
    c_res = client.post(f"/api/inventory/opname/{session_id}/count", json={
        "items": [{"product_id": p1_id, "physical_qty_display": 12}]
    }, headers=headers)
    assert c_res.status_code == 200
    assert client.post(f"/api/inventory/opname/{session_id}/complete-display", json={"uncounted_mode": "leave_uncounted"}, headers=headers).status_code == 200

    # Finalize penuh tetap menolak (karena p2 belum dihitung)
    fin_strict = client.post(f"/api/inventory/opname/{session_id}/finalize", json={"partial_counted_only": False}, headers=headers)
    assert fin_strict.status_code == 400

    # Finalize parsial hanya memproses p1 (+2) dan membiarkan p2 tetap 8!
    fin_part = client.post(f"/api/inventory/opname/{session_id}/finalize", json={"partial_counted_only": True}, headers=headers)
    assert fin_part.status_code == 200, fin_part.text
    assert fin_part.json()["adjusted_items_count"] == 1

    with TestingSessionLocal() as db:
        q1 = db.query(func.sum(ProductStock.stock_qty)).filter_by(product_id=p1_id, warehouse_store_id=store_id).scalar()
        q2 = db.query(func.sum(ProductStock.stock_qty)).filter_by(product_id=p2_id, warehouse_store_id=store_id).scalar()
        assert Decimal(str(q1)) == Decimal("12.000")
        assert Decimal(str(q2)) == Decimal("8.000")


def test_opname_by_rack_filters_skus_and_counts_storewide_locations(client_and_token):
    """Mode BY_RACK memfilter SKU rak target namun tetap capture & adjust total stok toko (Display + Gudang)."""
    from app.models import RackShelf, DailyStockBalance, JournalSourceTypeEnum
    from app.utils.timezone import today_wib
    import uuid
    today = today_wib()

    client, headers = client_and_token
    with TestingSessionLocal() as db:
        store = db.query(WarehouseStore).first()
        _cancel_active_opname(db, store.id)

        rack = RackShelf(warehouse_store_id=store.id, code=f"RK-{uuid.uuid4().hex[:4]}", name="Rak Snack Filter")
        db.add(rack)
        db.flush()

        prod = Product(
            code=f"RK-{uuid.uuid4().hex[:6]}", sku=f"SKU-RK-{uuid.uuid4().hex[:6]}",
            barcode=f"778{uuid.uuid4().hex[:8]}", name="Snack Rak Display",
            rack_id=rack.id, buy_price=Decimal("2500.00"), sell_price=Decimal("4000.00"), is_active=True
        )
        prod_other = Product(
            code=f"NRK-{uuid.uuid4().hex[:5]}", sku=f"SKU-NRK-{uuid.uuid4().hex[:5]}",
            barcode=f"779{uuid.uuid4().hex[:8]}", name="Produk Non-Rak",
            rack_id=None, buy_price=Decimal("3000.00"), sell_price=Decimal("5000.00"), is_active=True
        )
        db.add_all([prod, prod_other])
        db.flush()
        # Gudang = 20, Rak target = 10 (Total = 30); Non-rak = 15
        db.add_all([
            ProductStock(product_id=prod.id, warehouse_store_id=store.id, rack_shelf_id=None, stock_qty=Decimal("20.000")),
            ProductStock(product_id=prod.id, warehouse_store_id=store.id, rack_shelf_id=rack.id, stock_qty=Decimal("10.000")),
            ProductStock(product_id=prod_other.id, warehouse_store_id=store.id, rack_shelf_id=None, stock_qty=Decimal("15.000")),
        ])
        db.add(DailyStockBalance(
            store_id=store.id, product_id=prod.id, balance_date=today,
            opening_qty=Decimal("30.000"), closing_qty=Decimal("30.000"),
            buy_price=Decimal("2500.00"), total_cost_value=Decimal("75000.00"),
        ))
        db.commit()
        store_id, rack_id, prod_id, other_id = store.id, rack.id, prod.id, prod_other.id

    s_res = client.post("/api/inventory/opname/start", json={
        "store_id": store_id, "opname_type": "BY_RACK", "target_rack_id": rack_id, "notes": "Audit Per Rak"
    }, headers=headers)
    assert s_res.status_code == 200, s_res.text
    s_data = s_res.json()
    sid = s_data["id"]

    # Hanya SKU rak yang masuk sheet, dengan baseline total toko = 20 + 10 = 30.0
    det = client.get(f"/api/inventory/opname/{sid}", headers=headers).json()
    pids = {it["product_id"] for it in det["items"]}
    assert prod_id in pids
    assert other_id not in pids
    row = next(it for it in det["items"] if it["product_id"] == prod_id)
    assert float(row["captured_system_stock"]) == 30.0

    # Hitung fisik bertahap: Gudang (18) -> Selesai Gudang -> Display (7) -> Selesai Display -> Total 25 (selisih -5)
    assert client.post(f"/api/inventory/opname/{sid}/count", json={
        "items": [{"product_id": prod_id, "physical_qty_warehouse": 18}]
    }, headers=headers).status_code == 200
    assert client.post(f"/api/inventory/opname/{sid}/complete-warehouse", json={"uncounted_mode": "leave_uncounted"}, headers=headers).status_code == 200
    c_res = client.post(f"/api/inventory/opname/{sid}/count", json={
        "items": [{"product_id": prod_id, "physical_qty_display": 7}]
    }, headers=headers)
    assert c_res.status_code == 200, c_res.text
    assert client.post(f"/api/inventory/opname/{sid}/complete-display", json={"uncounted_mode": "leave_uncounted"}, headers=headers).status_code == 200

    f_res = client.post(f"/api/inventory/opname/{sid}/finalize", json={"partial_counted_only": True}, headers=headers)
    assert f_res.status_code == 200, f_res.text
    assert f_res.json()["adjusted_items_count"] == 1

    with TestingSessionLocal() as db:
        tot = db.query(func.coalesce(func.sum(ProductStock.stock_qty), 0)).filter_by(
            product_id=prod_id, warehouse_store_id=store_id
        ).scalar()
        other_tot = db.query(func.coalesce(func.sum(ProductStock.stock_qty), 0)).filter_by(
            product_id=other_id, warehouse_store_id=store_id
        ).scalar()
        assert Decimal(str(tot)) == Decimal("25.000")
        assert Decimal(str(other_tot)) == Decimal("15.000")

        dsb = db.query(DailyStockBalance).filter_by(store_id=store_id, product_id=prod_id, balance_date=today).first()
        assert dsb is not None
        assert Decimal(str(dsb.opname_deficit_qty)) == Decimal("5.000")
        assert Decimal(str(dsb.closing_qty)) == Decimal("25.000")

        je = db.query(JournalEntry).filter_by(
            source_type=JournalSourceTypeEnum.STOCK_OPNAME, source_ref=s_data["opname_no"]
        ).first()
        assert je is not None
        assert Decimal(str(je.total_debit)) == Decimal(str(je.total_credit)) > Decimal("0.00")


# =============================================================================
# VALIDASI QTY POS (TOLAK >= 8 DIGIT BARCODE, KONFIRMASI > 100)
# =============================================================================
def test_is_barcode_like_qty_edge_cases():
    from app.schemas import is_barcode_like_qty

    assert is_barcode_like_qty("8992959508978") is True
    assert is_barcode_like_qty("00123456") is True
    assert is_barcode_like_qty(10_000_000) is True
    assert is_barcode_like_qty("89.929.595") is True
    assert is_barcode_like_qty("10000000.0") is True
    assert is_barcode_like_qty(9_999_999) is False
    assert is_barcode_like_qty("1.5") is False
    assert is_barcode_like_qty("0,750") is False
    assert is_barcode_like_qty("100") is False
    assert is_barcode_like_qty(False) is False
    assert is_barcode_like_qty(None) is False


def test_pos_checkout_and_preview_qty_guards(client_and_token):
    client, headers = client_and_token

    with TestingSessionLocal() as db:
        store = db.query(WarehouseStore).first()
        user = db.query(User).filter(User.username == "admin").first()
        prod = db.query(Product).filter(Product.is_active == True).first()
        shift = _ensure_open_shift(db, user.id, store.id)

        stock = db.query(ProductStock).filter(
            ProductStock.product_id == prod.id,
            ProductStock.warehouse_store_id == store.id
        ).first()
        if not stock:
            stock = ProductStock(warehouse_store_id=store.id, product_id=prod.id, stock_qty=500)
            db.add(stock)
        else:
            stock.stock_qty = 500
        db.commit()

        store_id, shift_id, prod_id = store.id, shift.id, prod.id
        sell_price = float(prod.sell_price)

    # 1. Tolak 8+ digit (termasuk barcode berawalan nol) dengan HTTP 422 meski confirm_high_qty=True
    for bad_qty in (89929595, "8992959508978", "00123456", "00012345", 10_000_000):
        item_payload = {"product_id": prod_id, "qty": bad_qty, "sell_price": sell_price, "discount_amount": 0.0}
        r_prev = client.post(
            "/api/pos/checkout/preview",
            json={"store_id": store_id, "items": [item_payload]},
            headers=headers,
        )
        assert r_prev.status_code == 422, f"preview qty={bad_qty} harus 422: {r_prev.text}"

        r_chk = client.post(
            "/api/pos/checkout",
            json={
                "store_id": store_id,
                "shift_id": shift_id,
                "payment_method": "CASH",
                "pay_amount": sell_price,
                "confirm_high_qty": True,
                "idempotency_key": str(uuid.uuid4()),
                "items": [item_payload],
            },
            headers=headers,
        )
        assert r_chk.status_code == 422, f"checkout qty={bad_qty} harus 422: {r_chk.text}"

    # 2. Batas tepat qty = 100 lolos tanpa confirm_high_qty (200 OK)
    item_100 = {"product_id": prod_id, "qty": 100, "sell_price": sell_price, "discount_amount": 0.0}
    r_100 = client.post(
        "/api/pos/checkout",
        json={
            "store_id": store_id,
            "shift_id": shift_id,
            "payment_method": "CASH",
            "pay_amount": sell_price * 100,
            "idempotency_key": str(uuid.uuid4()),
            "items": [item_100],
        },
        headers=headers,
    )
    assert r_100.status_code == 200, r_100.text

    # 3. Batas qty = 101 ditolak tanpa confirm_high_qty (HTTP 400)
    item_101 = {"product_id": prod_id, "qty": 101, "sell_price": sell_price, "discount_amount": 0.0}
    r_no_confirm = client.post(
        "/api/pos/checkout",
        json={
            "store_id": store_id,
            "shift_id": shift_id,
            "payment_method": "CASH",
            "pay_amount": sell_price * 101,
            "idempotency_key": str(uuid.uuid4()),
            "items": [item_101],
        },
        headers=headers,
    )
    assert r_no_confirm.status_code == 400, r_no_confirm.text
    assert "batas wajar" in _err_msg(r_no_confirm).lower()

    # 4. Batas qty = 101 lolos bila confirm_high_qty=True dan stok mencukupi
    r_confirmed = client.post(
        "/api/pos/checkout",
        json={
            "store_id": store_id,
            "shift_id": shift_id,
            "payment_method": "CASH",
            "pay_amount": sell_price * 101,
            "confirm_high_qty": True,
            "idempotency_key": str(uuid.uuid4()),
            "items": [item_101],
        },
        headers=headers,
    )
    assert r_confirmed.status_code == 200, r_confirmed.text


def test_high_qty_confirm_modal_blocks_enter_and_scanner(session_main_window):
    from desktop.views.pos_view import HighQtyConfirmModal

    def _new_modal():
        m = HighQtyConfirmModal(
            session_main_window,
            prod_name="Produk Uji",
            qty_disp="101",
            unit_str="PCS",
            est_total="Rp 101.000",
        )
        m.update()
        return m

    # 1. Default False & tombol Ya tidak dapat difokus via keyboard
    m = _new_modal()
    assert m.confirmed is False
    assert m.btn_confirm.cget("takefocus") in (0, "0")
    m.close_modal()

    # 2. Return & Escape (event Tk nyata) serta KP_Enter selalu membatalkan (confirmed=False)
    for ev in ("<Return>", "<Escape>"):
        m = _new_modal()
        m.btn_cancel.event_generate(ev)
        m.update()
        assert m.confirmed is False, f"{ev} tidak boleh menyetujui!"
        assert not m.winfo_exists()

    # KP_Enter diuji via _on_key karena event_generate("<KP_Enter>") di Tk Windows mengirim keysym "??"
    m = _new_modal()
    m._on_key(type("E", (), {"keysym": "KP_Enter"})())
    assert m.confirmed is False
    assert not m.winfo_exists()

    # 3. Burst input scanner + tombol y/Y/space tidak menyetujui
    m = _new_modal()
    for ch in "8992959508978yY":
        res = m._on_key(type("E", (), {"keysym": ch})())
        assert res == "break"
        assert m.confirmed is False
    assert m._on_key(type("E", (), {"keysym": "space"})()) == "break"
    assert m.confirmed is False
    # Scanner berakhir Return -> batal & tutup modal
    m._on_key(type("E", (), {"keysym": "Return"})())
    assert m.confirmed is False
    assert not m.winfo_exists()

    # 4. Klik eksplisit tombol Ya menyetujui
    m = _new_modal()
    m.btn_confirm.invoke()
    assert m.confirmed is True
    assert not m.winfo_exists()


def test_pos_view_qty_guard_helper_and_cart_flows():
    from types import SimpleNamespace
    from unittest.mock import patch
    from desktop.views.pos_view import POSView, ProductSearchModal
    import tkinter.messagebox as mb

    alerts = []
    statuses = []
    focus_calls = []
    confirm_calls = []
    confirm_answer = {"value": False}

    def _fake_confirm(prod_name, target_qty, unit_str, unit_price=0.0, parent_widget=None):
        confirm_calls.append((prod_name, target_qty, parent_widget))
        return confirm_answer["value"]

    fake_pos = SimpleNamespace(
        main_app=SimpleNamespace(active_shift={"id": 1}, switch_to_tab=lambda *_: None),
        cart=[],
        active_promotions=[],
        dismissed_reward_promo_ids=set(),
        lbl_catalog_status=SimpleNamespace(configure=lambda **kw: statuses.append(kw.get("text", ""))),
        show_scan_alert=lambda msg, is_error=False, **kw: alerts.append((msg, is_error)),
        focus_scanner=lambda: focus_calls.append("scan"),
        _invalidate_checkout_key=lambda: None,
        _sync_bogo_rewards=lambda: None,
        _recalculate_promos=lambda: None,
        _authorize_cart_void=lambda action_type, action_label, cb: (cb({"is_direct": False}), True)[1],
        _record_cart_void_audit=lambda *a, **kw: None,
        render_cart=lambda: None,
        _confirm_high_qty=_fake_confirm,
    )
    fake_pos._check_qty_guard = POSView._check_qty_guard.__get__(fake_pos, SimpleNamespace)
    fake_pos._set_cart_qty = POSView._set_cart_qty.__get__(fake_pos, SimpleNamespace)
    fake_pos.add_to_cart = POSView.add_to_cart.__get__(fake_pos, SimpleNamespace)
    prod = {"id": 99, "barcode": "8991234567890", "name": "Produk Uji", "unit": "PCS", "sell_price": 1000.0, "total_stock": 500}

    # 1. Jalur tambah item: qty=100 TIDAK minta konfirmasi; +1 -> 101 WAJIB konfirmasi & fokus kembali
    assert fake_pos.add_to_cart(prod, qty=100) is True
    assert confirm_calls == []
    assert fake_pos.cart[0]["qty"] == 100

    confirm_answer["value"] = False
    assert fake_pos.add_to_cart(prod, qty=1) is False
    assert len(confirm_calls) == 1 and confirm_calls[-1][1] == 101
    assert fake_pos.cart[0]["qty"] == 100
    assert focus_calls, "focus_scanner() harus dipanggil setelah dialog ditolak"

    focus_calls.clear()
    confirm_answer["value"] = True
    assert fake_pos.add_to_cart(prod, qty=1) is True
    assert len(confirm_calls) == 2 and confirm_calls[-1][1] == 101
    assert fake_pos.cart[0]["qty"] == 101
    assert focus_calls, "focus_scanner() harus dipanggil setelah dialog disetujui"

    # 2. Barcode berawalan nol ditolak di add_to_cart, _set_cart_qty, pintasan *qty
    assert fake_pos.add_to_cart(prod, qty="00123456") is False
    assert fake_pos.cart[0]["qty"] == 101
    assert fake_pos._set_cart_qty(0, "00123456") is False
    assert fake_pos.cart[0]["qty"] == 101
    assert POSView._apply_last_item_qty_shortcut(fake_pos, "00123456") is False
    assert fake_pos.cart[0]["qty"] == 101

    # 3. Edit qty lagi (101 -> 105 lalu 105 -> 102) WAJIB konfirmasi ulang setiap kali
    confirm_answer["value"] = False
    assert fake_pos._set_cart_qty(0, 105) is False
    assert len(confirm_calls) == 3 and confirm_calls[-1][1] == 105
    assert fake_pos.cart[0]["qty"] == 101

    confirm_answer["value"] = True
    assert fake_pos._set_cart_qty(0, 105) is True
    assert len(confirm_calls) == 4 and confirm_calls[-1][1] == 105
    assert fake_pos.cart[0]["qty"] == 105

    confirm_answer["value"] = False
    assert fake_pos._set_cart_qty(0, 102) is False
    assert len(confirm_calls) == 5 and confirm_calls[-1][1] == 102
    assert fake_pos.cart[0]["qty"] == 105

    # 4. Pintasan *101 memanggil konfirmasi
    confirm_answer["value"] = True
    assert POSView._apply_last_item_qty_shortcut(fake_pos, "101") is True
    assert len(confirm_calls) == 6 and confirm_calls[-1][1] == 101
    assert fake_pos.cart[0]["qty"] == 101

    # 5. Modal F1 (ProductSearchModal._choose_selected): tolak barcode nol, konfirmasi qty 101, tutup & fokus barcode
    fake_pos.cart.clear()
    modal_closed = []
    fake_modal = SimpleNamespace(
        parent_pos=fake_pos,
        products_data=[prod],
        tree=SimpleNamespace(selection=lambda: ["99"], get_children=lambda: ["99"]),
        ent_qty=SimpleNamespace(get=lambda: "00123456", focus=lambda: None),
        close_modal=lambda: (modal_closed.append("closed"), fake_pos.focus_scanner()),
    )
    with patch.object(mb, "showwarning") as m_warn:
        ProductSearchModal._choose_selected(fake_modal)
        assert m_warn.called
    assert not fake_pos.cart

    focus_calls.clear()
    confirm_answer["value"] = False
    fake_modal.ent_qty = SimpleNamespace(get=lambda: "101", focus=lambda: None)
    ProductSearchModal._choose_selected(fake_modal)
    assert len(confirm_calls) == 7 and confirm_calls[-1][1] == 101
    assert modal_closed == ["closed"]
    assert focus_calls
    assert not fake_pos.cart


def test_eod_4101_credit_line_has_no_koreksi_prefix():
    from sqlalchemy import create_engine as _ce
    from sqlalchemy.orm import sessionmaker as _sm
    from app.database import Base as _Base
    from app.models import Role as _Role, WarehouseStore as _WS, Product as _Prod, Transaction as _Trx, TransactionDetail as _TD, JournalLine as _JL, Account as _Acc, JournalSourceTypeEnum as _JST, StoreTypeEnum as _ST
    from app.services.account_seed import seed_default_accounts as _seed
    from app.services.journal_service import post_eod_batch as _post_eod

    eng = _ce("sqlite:///:memory:")
    _Base.metadata.create_all(bind=eng)
    db = _sm(bind=eng)()
    try:
        _seed(db)
        r = _Role(name="Admin", description="Admin")
        s = _WS(name="Toko Label", code="TLBL", type=_ST.STORE, is_active=True)
        db.add_all([r, s])
        db.flush()
        u = User(username="u_lbl", password_hash="x", role_id=r.id, full_name="U")
        p = _Prod(name="Brg", sku="SKU-L", barcode="8990001", buy_price=Decimal("5000.00"), sell_price=Decimal("10000.00"))
        db.add_all([u, p])
        db.flush()
        sh = ShiftLog(shift_number="Shift LBL", user_id=u.id, store_id=s.id, initial_cash_float=0.0, status=ShiftStatusEnum.CLOSED)
        db.add(sh)
        db.flush()
        t = _Trx(transaction_no="TRX-LBL-1", shift_id=sh.id, store_id=s.id, user_id=u.id, subtotal=Decimal("10000.00"), discount_promo=Decimal("0.00"), tax=Decimal("0.00"), dpp=Decimal("10000.00"), grand_total=Decimal("10000.00"), payment_method=PaymentMethodEnum.CASH, pay_amount=Decimal("10000.00"), change_amount=Decimal("0.00"), status="COMPLETED", created_at=datetime(2026, 12, 29, 10, 0, 0))
        db.add(t)
        db.flush()
        db.add(_TD(transaction_id=t.id, product_id=p.id, qty=1, sell_price=Decimal("10000.00"), subtotal=Decimal("10000.00"), unit_cost=Decimal("5000.00"), line_cost=Decimal("5000.00")))
        db.commit()

        je = _post_eod(db, store_id=s.id, closing_date=date(2026, 12, 29), daily_closing_id=None, user_id=u.id)
        assert je is not None and Decimal(str(je.total_debit)) == Decimal(str(je.total_credit))
        acc_4101 = db.query(_Acc).filter_by(code="4101").first()
        ln_4101 = db.query(_JL).filter_by(journal_entry_id=je.id, account_id=acc_4101.id).first()
        assert ln_4101 is not None
        assert Decimal(str(ln_4101.credit)) == Decimal("10000.00")
        assert ln_4101.description.startswith("Pendapatan Penjualan Barang Bruto")
        assert not ln_4101.description.startswith("Koreksi")
    finally:
        db.close()
