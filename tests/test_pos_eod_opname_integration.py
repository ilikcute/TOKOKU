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

    # 2. Hitung seluruh item: yang lain dicocokkan dengan saldo sistem, target produk = 8 (selisih -2)
    with TestingSessionLocal() as db:
        prods = db.query(Product).filter(Product.is_active == True).all()
        item_counts = []
        for p in prods:
            sys_stock = db.query(func.coalesce(func.sum(ProductStock.stock_qty), 0)).filter(
                ProductStock.product_id == p.id,
                ProductStock.warehouse_store_id == store_id
            ).scalar() or 0
            physical = 8 if p.id == prod_id else int(sys_stock)
            item_counts.append({
                "product_id": p.id,
                "physical_qty_display": physical,
                "physical_qty_warehouse": 0
            })

    count_res = client.post(
        f"/api/inventory/opname/{session_id}/count",
        json={"items": item_counts},
        headers=headers
    )
    assert count_res.status_code == 200, count_res.text
    assert count_res.json()["updated_items"] == len(item_counts)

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

    # 3. Hitung fisik: di toko fisik tersisa 9 pcs (10 awal - 1 terjual; 3 void tidak pernah keluar)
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
                "physical_qty_warehouse": 0
            })

    count_res = client.post(
        f"/api/inventory/opname/{session_id}/count",
        json={"items": item_counts},
        headers=headers
    )
    assert count_res.status_code == 200, count_res.text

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

    # Tanpa input hitungan → harus ditolak
    fin = client.post(f"/api/inventory/opname/{session_id}/finalize",
                      json={}, headers=headers)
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
        f"/api/inventory/opname/{session_id}/count?token=invalid_token_12345",
        json={"items": [{"product_id": prod_id, "physical_qty_display": 10, "physical_qty_warehouse": 0}]}
    )
    assert wrong_count.status_code == 403, wrong_count.text

    # 4. HP Petugas yang men-scan QR Code sah (membawa token sesi) BERHASIL (HTTP 200)
    # A. Detail KKSO via query param ?token=...
    valid_detail = client.get(f"/api/inventory/opname/{session_id}?token={session_token}")
    assert valid_detail.status_code == 200, valid_detail.text
    assert valid_detail.json()["session"]["id"] == session_id

    # B. Input hitungan fisik via token & catat nama operator
    valid_count = client.post(
        f"/api/inventory/opname/{session_id}/count?token={session_token}",
        json={
            "counted_by": "Budi Handphone",
            "items": [{
                "product_id": prod_id,
                "physical_qty_display": 12,
                "physical_qty_warehouse": 3,
                "notes": "Input Fisik Rak A"
            }]
        }
    )
    assert valid_count.status_code == 200, valid_count.text
    assert valid_count.json()["updated_items"] == 1
    assert "Budi Handphone" in valid_count.json()["counted_by"]

    # Verifikasi database terupdate dan mencatat operator
    with TestingSessionLocal() as db:
        op_item = db.query(StockOpnameItem).filter(
            StockOpnameItem.session_id == session_id,
            StockOpnameItem.product_id == prod_id
        ).first()
        assert op_item is not None
        assert op_item.is_counted is True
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

    # Kirim 2 update untuk produk yang sama dalam 1 batch
    batch_items = [
        {"product_id": prod_id, "physical_qty_display": 5, "physical_qty_warehouse": 0, "notes": "Count 1"},
        {"product_id": prod_id, "physical_qty_display": 5, "physical_qty_warehouse": 7, "notes": "Count 2"}
    ]
    count_res = client.post(
        f"/api/inventory/opname/{session_id}/count",
        json={"items": batch_items},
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
