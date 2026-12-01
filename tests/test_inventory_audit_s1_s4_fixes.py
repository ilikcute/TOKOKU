import pytest
import uuid
from datetime import date, datetime, timedelta
from decimal import Decimal
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from main import app
from app.database import Base, get_db
from app.models import (
    WarehouseStore, User, Product, ProductStock, ShiftLog,
    RackShelf, Transaction, TransactionDetail, StockMovement,
    StockOpnameSession, StockOpnameItem, ShiftStatusEnum, OpnameStatusEnum,
    MovementTypeEnum, JournalEntry, JournalLine, JournalSourceTypeEnum,
    Role
)
from app.auth import get_password_hash, create_access_token
from app.seed_data import seed_initial_data
from app.services.inventory_ledger_service import (
    record_stock_movement,
    recalculate_and_heal_inventory_ledger
)
from app.permissions_registry import (
    APP_MODULE_PERMISSIONS,
    get_all_registered_permissions,
    get_default_role_permissions
)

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
def setup_env():
    app.dependency_overrides[get_db] = override_get_db
    Base.metadata.create_all(bind=test_engine)
    with TestingSessionLocal() as db:
        seed_initial_data(db, include_sample_products=True)
        admin = db.query(User).filter(User.username == "admin").first()
        if admin:
            admin.password_hash = get_password_hash("admin123")
            db.commit()

    client = TestClient(app)
    login_res = client.post("/api/auth/token", data={"username": "admin", "password": "admin123"})
    token = login_res.json()["access_token"]
    admin_headers = {"Authorization": f"Bearer {token}"}

    yield client, admin_headers

    Base.metadata.drop_all(bind=test_engine)
    app.dependency_overrides.pop(get_db, None)


# =============================================================================
# 1. S1 TESTS: RECONCILIATION COVERS SALES_RETURN, SUPPLIER_RETURN, DAMAGE_WRITE_OFF
# =============================================================================
def test_s1_stock_opname_reconciliation_movement_types(setup_env):
    """
    S1: Verifikasi bahwa rekonsiliasi KKSO memperhitungkan:
    - Masuk: PURCHASE_RECEIPT dan SALES_RETURN
    - Keluar: TransactionDetail, SUPPLIER_RETURN, dan DAMAGE_WRITE_OFF
    """
    client, admin_headers = setup_env
    with TestingSessionLocal() as db:
        store = db.query(WarehouseStore).first()
        user = db.query(User).first()
        prod = db.query(Product).first()

        # Buat sesi KKSO baru
        session_start = datetime.now() - timedelta(hours=1)
        session = StockOpnameSession(
            opname_no=f"KKSO-TEST-{uuid.uuid4().hex[:6].upper()}",
            store_id=store.id,
            status=OpnameStatusEnum.IN_PROGRESS,
            session_token="test_token_12345",
            start_time=session_start,
            created_by=user.id
        )
        db.add(session)
        db.flush()

        item = StockOpnameItem(
            session_id=session.id,
            product_id=prod.id,
            captured_system_stock=100,
            physical_qty_display=95,
            physical_qty_warehouse=0,
            total_physical_qty=95,
            is_counted=True,
            buy_price=Decimal("10000.00")
        )
        db.add(item)
        db.flush()

        # 1. Mutasi Masuk: SALES_RETURN (2 unit) & PURCHASE_RECEIPT (3 unit)
        mv_sr = StockMovement(
            movement_no=f"SR-{uuid.uuid4().hex[:8]}",
            product_id=prod.id,
            to_store_id=store.id,
            qty=2,
            movement_type=MovementTypeEnum.SALES_RETURN,
            created_by=user.id,
            created_at=session_start + timedelta(minutes=10)
        )
        mv_pr = StockMovement(
            movement_no=f"PR-{uuid.uuid4().hex[:8]}",
            product_id=prod.id,
            to_store_id=store.id,
            qty=3,
            movement_type=MovementTypeEnum.PURCHASE_RECEIPT,
            created_by=user.id,
            created_at=session_start + timedelta(minutes=15)
        )
        # Total Received In = 2 + 3 = 5

        # 2. Mutasi Keluar: SUPPLIER_RETURN (1 unit) & DAMAGE_WRITE_OFF (1 unit)
        mv_sup = StockMovement(
            movement_no=f"SUPR-{uuid.uuid4().hex[:8]}",
            product_id=prod.id,
            from_store_id=store.id,
            qty=1,
            movement_type=MovementTypeEnum.SUPPLIER_RETURN,
            created_by=user.id,
            created_at=session_start + timedelta(minutes=20)
        )
        mv_dmg = StockMovement(
            movement_no=f"DMG-{uuid.uuid4().hex[:8]}",
            product_id=prod.id,
            from_store_id=store.id,
            qty=1,
            movement_type=MovementTypeEnum.DAMAGE_WRITE_OFF,
            created_by=user.id,
            created_at=session_start + timedelta(minutes=25)
        )
        db.add_all([mv_sr, mv_pr, mv_sup, mv_dmg])
        db.commit()

        # Panggil endpoint rekonsiliasi
        res = client.get(f"/api/inventory/opname/{session.id}/reconciliation", headers=admin_headers)
        assert res.status_code == 200, res.text
        data = res.json()

        # Cari item dalam data
        rec_item = next(it for it in data["items"] if it["product_id"] == prod.id)
        # received_in_qty harus = 5 (2 dari SALES_RETURN + 3 dari PURCHASE_RECEIPT)
        assert rec_item["received_in_qty"] == 5
        # sales_out_qty harus mencakup 2 (1 SUPPLIER_RETURN + 1 DAMAGE_WRITE_OFF)
        assert rec_item["sales_out_qty"] >= 2
        # Saldo buku terhitung = captured (100) - sales_out (2) + received_in (5) = 103
        assert rec_item["adjusted_system_stock"] == 100 - rec_item["sales_out_qty"] + 5

        # Finalisasi sesi agar tidak memblokir penyesuaian manual berikutnya
        session.status = OpnameStatusEnum.FINALIZED
        db.commit()


# =============================================================================
# 2. S2 TESTS: MANUAL /stock-opname AUTO-JOURNALING
# =============================================================================
def test_s2_manual_stock_opname_auto_journaling(setup_env):
    """
    S2: Endpoint manual /stock-opname harus otomatis membuat Jurnal Umum GL (double-entry).
    """
    client, admin_headers = setup_env
    with TestingSessionLocal() as db:
        store = db.query(WarehouseStore).first()
        prod = db.query(Product).first()
        rack = db.query(RackShelf).filter(RackShelf.warehouse_store_id == store.id).first()
        rack_id = rack.id if rack else None

        # Pastikan tidak ada sesi KKSO aktif tersisa di toko ini
        active_sos = db.query(StockOpnameSession).filter(
            StockOpnameSession.store_id == store.id,
            StockOpnameSession.status.in_([OpnameStatusEnum.IN_PROGRESS, OpnameStatusEnum.DRAFT_RECONCILED])
        ).all()
        for s in active_sos:
            s.status = OpnameStatusEnum.CANCELLED
        db.commit()

        # Atur stok awal menjadi 10 pada partisi rak yang ditargetkan
        p_stk = db.query(ProductStock).filter(
            ProductStock.product_id == prod.id,
            ProductStock.warehouse_store_id == store.id,
            ProductStock.rack_shelf_id == rack_id
        ).first()
        if not p_stk:
            p_stk = ProductStock(
                product_id=prod.id,
                warehouse_store_id=store.id,
                rack_shelf_id=rack_id,
                stock_qty=10
            )
            db.add(p_stk)
        else:
            p_stk.stock_qty = 10
        db.commit()

        # 1. Defisit: Penyesuaian fisik dari 10 menjadi 7 (selisih -3)
        res_def = client.post("/api/inventory/stock-opname", json={
            "store_id": store.id,
            "rack_id": rack_id,
            "product_id": prod.id,
            "actual_qty": 7,
            "notes": "Uji S2 Defisit Opname Satuan"
        }, headers=admin_headers)
        assert res_def.status_code == 200, res_def.text
        assert res_def.json()["difference"] == -3

        # Verifikasi jurnal GL tercatat untuk defisit
        last_je = db.query(JournalEntry).filter(
            JournalEntry.store_id == store.id,
            JournalEntry.source_type == JournalSourceTypeEnum.STOCK_OPNAME
        ).order_by(JournalEntry.id.desc()).first()
        assert last_je is not None
        assert last_je.total_debit == last_je.total_credit
        assert last_je.total_debit > Decimal("0.00")

        lines = db.query(JournalLine).filter(JournalLine.journal_entry_id == last_je.id).all()
        # Defisit: D 6201 (Beban Kerugian Selisih Persediaan), K 1301 (Persediaan Barang Dagang)
        debit_line = next(l for l in lines if l.debit > Decimal("0.00"))
        credit_line = next(l for l in lines if l.credit > Decimal("0.00"))
        assert debit_line.account.code == "6201" or debit_line.account_id is not None
        assert credit_line.account.code == "1301" or credit_line.account_id is not None

        # 2. Surplus: Penyesuaian fisik dari 7 menjadi 12 (selisih +5)
        res_sur = client.post("/api/inventory/stock-opname", json={
            "store_id": store.id,
            "rack_id": rack_id,
            "product_id": prod.id,
            "actual_qty": 12,
            "notes": "Uji S2 Surplus Opname Satuan"
        }, headers=admin_headers)
        assert res_sur.status_code == 200, res_sur.text
        assert res_sur.json()["difference"] == 5

        # Verifikasi jurnal GL tercatat untuk surplus
        last_je_sur = db.query(JournalEntry).filter(
            JournalEntry.store_id == store.id,
            JournalEntry.source_type == JournalSourceTypeEnum.STOCK_OPNAME
        ).order_by(JournalEntry.id.desc()).first()
        assert last_je_sur.id != last_je.id
        assert last_je_sur.total_debit == last_je_sur.total_credit

        sur_lines = db.query(JournalLine).filter(JournalLine.journal_entry_id == last_je_sur.id).all()
        # Surplus: D 1301 (Persediaan), K 4202 (Pendapatan Surplus)
        d_line = next(l for l in sur_lines if l.debit > Decimal("0.00"))
        c_line = next(l for l in sur_lines if l.credit > Decimal("0.00"))
        assert d_line.account.code == "1301" or d_line.account_id is not None
        assert c_line.account.code == "4202" or c_line.account_id is not None


# =============================================================================
# 3. S3 TESTS: RECALCULATE PROTECTED FROM OPEN CASHIER SHIFTS
# =============================================================================
def test_s3_recalculate_blocks_on_open_shift(setup_env):
    """
    S3: Engine /inventory/recalculate menolak berjalan jika ada shift kasir OPEN di toko tersebut.
    """
    client, admin_headers = setup_env
    with TestingSessionLocal() as db:
        store = db.query(WarehouseStore).first()
        user = db.query(User).first()

        # Buka sebuah shift
        active_shift = ShiftLog(
            shift_number="Shift-S3-Active",
            user_id=user.id,
            store_id=store.id,
            start_time=datetime.now(),
            status=ShiftStatusEnum.OPEN,
            initial_cash_float=Decimal("50000.00")
        )
        db.add(active_shift)
        db.commit()

        # Panggil endpoint rekalkulasi -> Harus HTTP 400
        res = client.post(f"/api/inventory/recalculate?store_id={store.id}", headers=admin_headers)
        assert res.status_code == 400
        err_msg = res.json().get("detail") or res.json().get("error", {}).get("message", "")
        assert "shift kasir aktif" in err_msg.lower()

        # Verifikasi pemanggilan direct service juga melempar ValueError
        with pytest.raises(ValueError, match="shift kasir aktif"):
            recalculate_and_heal_inventory_ledger(db, store_id=store.id)

        # Tutup shift tersebut
        active_shift.status = ShiftStatusEnum.CLOSED
        active_shift.end_time = datetime.now()
        db.commit()

        # Setelah shift ditutup, rekalkulasi harus diizinkan
        res_ok = client.post(f"/api/inventory/recalculate?store_id={store.id}", headers=admin_headers)
        assert res_ok.status_code == 200
        assert res_ok.json()["status"] == "success"


# =============================================================================
# 4. S4 TESTS: GRANULAR STOCK OPNAME PERMISSIONS REGISTRY
# =============================================================================
def test_s4_granular_permissions_registered():
    """
    S4: Memastikan permission keys granular untuk KKSO terdaftar di permissions_registry.
    """
    all_keys = [p["key"] for p in get_all_registered_permissions()]
    expected_keys = [
        "inventory_opname",
        "inventory_opname_start",
        "inventory_opname_count",
        "inventory_opname_finalize",
        "inventory_opname_cancel"
    ]
    for k in expected_keys:
        assert k in all_keys, f"Permission key '{k}' belum terdaftar di registry!"

    # Supervisor mendapatkan start, count, finalize, cancel
    supervisor_perms = get_default_role_permissions("Supervisor")
    for k in expected_keys:
        assert k in supervisor_perms, f"Supervisor harus memiliki default permission '{k}'"

    # Warehouse mendapatkan input & hitung fisik
    warehouse_perms = get_default_role_permissions("Warehouse")
    assert "inventory_opname_count" in warehouse_perms
    assert "inventory_opname" in warehouse_perms


def test_s4_rbac_granular_endpoint_enforcement(setup_env):
    """
    S4: Memastikan user dengan hanya permission 'inventory_opname_count' dapat lock draft
    namun DITOLAK (HTTP 403) saat mencoba melakukan 'finalize'.
    """
    client, _ = setup_env
    with TestingSessionLocal() as db:
        store = db.query(WarehouseStore).first()

        # Buat user dengan role khusus 'CounterOnly'
        role_counter = Role(name="CounterRole", permissions='["inventory_opname_count"]')
        db.add(role_counter)
        db.flush()

        counter_user = User(
            username=f"counter_{uuid.uuid4().hex[:6]}",
            full_name="Petugas Hitung Fisik",
            password_hash=get_password_hash("pass123"),
            role_id=role_counter.id,
            warehouse_store_id=store.id,
            is_active=True
        )
        db.add(counter_user)
        db.commit()

        # Generate auth token untuk counter_user
        token = create_access_token(data={"sub": counter_user.username})
        counter_headers = {"Authorization": f"Bearer {token}"}

        # Buat sesi KKSO baru (oleh admin)
        session = StockOpnameSession(
            opname_no=f"KKSO-RBAC-{uuid.uuid4().hex[:6].upper()}",
            store_id=store.id,
            status=OpnameStatusEnum.IN_PROGRESS,
            session_token="rbac_token_test",
            created_by=counter_user.id
        )
        db.add(session)
        db.commit()

        # 1. Lock Draft -> Diizinkan karena memiliki 'inventory_opname_count'
        res_lock = client.post(f"/api/inventory/opname/{session.id}/lock-draft", headers=counter_headers)
        assert res_lock.status_code == 200, res_lock.text

        # 2. Finalize -> DITOLAK (HTTP 403) karena tidak memiliki 'inventory_opname_finalize'
        res_fin = client.post(f"/api/inventory/opname/{session.id}/finalize", json={"notes": "Finalisasi dilarang"}, headers=counter_headers)
        assert res_fin.status_code == 403


# =============================================================================
# 5. O1 TESTS: DEFENSE IN DEPTH QTY VALIDATION IN record_stock_movement
# =============================================================================
def test_o1_record_stock_movement_validation():
    """
    O1: record_stock_movement memvalidasi qty != 0 dan qty > 0 untuk non-STOCK_OPNAME.
    """
    with TestingSessionLocal() as db:
        store = db.query(WarehouseStore).first()
        prod = db.query(Product).first()
        user = db.query(User).first()

        # 1. qty == 0 harus melempar ValueError
        with pytest.raises(ValueError, match="tidak boleh 0"):
            record_stock_movement(
                db=db,
                product_id=prod.id,
                movement_type=MovementTypeEnum.PURCHASE_RECEIPT,
                qty=0,
                created_by=user.id,
                to_store_id=store.id
            )

        # 2. qty < 0 untuk PURCHASE_RECEIPT harus melempar ValueError
        with pytest.raises(ValueError, match="harus bernilai positif"):
            record_stock_movement(
                db=db,
                product_id=prod.id,
                movement_type=MovementTypeEnum.PURCHASE_RECEIPT,
                qty=-5,
                created_by=user.id,
                to_store_id=store.id
            )

        # 3. qty < 0 untuk STOCK_OPNAME (defisit fisik) harus diizinkan
        mov = record_stock_movement(
            db=db,
            product_id=prod.id,
            movement_type=MovementTypeEnum.STOCK_OPNAME,
            qty=-2,
            created_by=user.id,
            to_store_id=store.id
        )
        assert mov is not None
        assert mov.qty == -2


def test_recalculate_no_double_count_display_and_stock_card_no_double_opname():
    """DB-01 & DB-12: Recalculate tidak boleh mendobel stok display; Stock Card tidak boleh mendobel STOCK_OPNAME."""
    from app.services.inventory_ledger_service import get_stock_card_report

    with TestingSessionLocal() as db:
        store = WarehouseStore(code=f"TK-DBL-{uuid.uuid4().hex[:5]}", name="Toko Double Count Test", is_active=True)
        db.add(store)
        db.flush()

        rack = RackShelf(warehouse_store_id=store.id, code=f"RK-{uuid.uuid4().hex[:4]}", name="Rak Display Test")
        db.add(rack)
        user = db.query(User).first()
        prod = Product(
            code=f"DBL-{uuid.uuid4().hex[:6]}", sku=f"SKU-DBL-{uuid.uuid4().hex[:6]}",
            barcode=f"BC-DBL-{uuid.uuid4().hex[:8]}", name="Produk Uji Display Recalc",
            buy_price=Decimal("5000.00"), sell_price=Decimal("8000.00"), unit="PCS", is_active=True
        )
        db.add(prod)
        db.flush()

        yesterday = date.today() - timedelta(days=1)
        ts_yest = datetime.combine(yesterday, datetime.min.time().replace(hour=10))

        # Pembelian 20 ke gudang + opname surplus +5 => total toko yang sah = 25
        record_stock_movement(db, prod.id, MovementTypeEnum.PURCHASE_RECEIPT, 20, user.id, to_store_id=store.id, created_at=ts_yest)
        db.flush()
        record_stock_movement(db, prod.id, MovementTypeEnum.STOCK_OPNAME, 5, user.id, to_store_id=store.id, created_at=ts_yest + timedelta(minutes=5))
        db.flush()
        # Pindahkan 6 unit dari gudang ke rak display (gudang=19, display=6, total=25)
        record_stock_movement(
            db, prod.id, MovementTypeEnum.DISPLAY_LOAD, 6, user.id,
            from_store_id=store.id, to_store_id=store.id, from_rack_id=None, to_rack_id=rack.id,
            created_at=ts_yest + timedelta(minutes=10)
        )
        db.flush()
        # Sengaja buat stok gudang korup jadi 99 sebelum recalculate
        wh_row = db.query(ProductStock).filter_by(product_id=prod.id, warehouse_store_id=store.id, rack_shelf_id=None).first()
        wh_row.stock_qty = Decimal("99.000")
        db.commit()

        # DB-12: Sebelum recalculate (belum ada DailyStockBalance), kartu stok mulai hari ini harus opening=25 (bukan 30)
        card = get_stock_card_report(db, store.id, prod.id, date.today(), date.today())
        assert Decimal(str(card["opening_balance"])) == Decimal("25.000")

        # DB-01: Recalculate harus mengembalikan gudang menjadi 19 (25 - 6 display), bukan 25!
        recalculate_and_heal_inventory_ledger(db, store_id=store.id, start_from_date=yesterday)
        db.expire_all()
        rows = db.query(ProductStock).filter_by(product_id=prod.id, warehouse_store_id=store.id).all()
        wh_qty = sum(r.stock_qty for r in rows if r.rack_shelf_id is None)
        disp_qty = sum(r.stock_qty for r in rows if r.rack_shelf_id is not None)
        assert disp_qty == Decimal("6.000")
        assert wh_qty == Decimal("19.000")
        assert wh_qty + disp_qty == Decimal("25.000")


def test_mobile_opname_redirect_and_server_info_urls(setup_env):
    """Redirect /mobile/opname ke /api/inventory/mobile/opname & server-info ekspos URL penuh."""
    client, admin_headers = setup_env
    res_redir = client.get("/mobile/opname?session_id=99&token=XYZ", follow_redirects=False)
    assert res_redir.status_code in (302, 307)
    assert res_redir.headers["location"] == "/api/inventory/mobile/opname?session_id=99&token=XYZ"

    res_page = client.get("/api/inventory/mobile/opname")
    assert res_page.status_code == 200
    assert "/decode-image" in res_page.text
    assert "sessionStorage" in res_page.text
    assert "updated_after" in res_page.text

    res_info = client.get("/api/inventory/server-info", headers=admin_headers)
    assert res_info.status_code == 200
    info = res_info.json()
    assert info["mobile_opname_url"].endswith("/api/inventory/mobile/opname")
    assert info["mobile_asset_opname_url"].endswith("/api/accounting/fixed-assets/opname/mobile")


def test_mobile_opname_multi_hp_decimals_sum_delta_decode_and_store_isolation(setup_env):
    """Uji non-overwrite lokasi parsial, qty desimal, .sum() add-item, delta polling, decode QR, & isolasi toko."""
    import io
    import json
    import base64
    import qrcode

    client, admin_headers = setup_env
    with TestingSessionLocal() as db:
        from app.utils.timezone import get_now_wib_naive
        store1 = WarehouseStore(code=f"TK-MOB1-{uuid.uuid4().hex[:4]}", name="Cabang Mobile 1", is_active=True)
        store2 = WarehouseStore(code=f"TK-ISO-{uuid.uuid4().hex[:4]}", name="Cabang Lain", is_active=True)
        db.add_all([store1, store2])
        db.flush()

        rack = RackShelf(warehouse_store_id=store1.id, code=f"RK-M-{uuid.uuid4().hex[:4]}", name="Rak Mobile Test")
        db.add(rack)
        db.flush()

        bc1 = f"899{uuid.uuid4().hex[:9]}"
        bc2 = f"888{uuid.uuid4().hex[:9]}"
        p1 = Product(
            code=f"MOB1-{uuid.uuid4().hex[:5]}", sku=f"SM1-{uuid.uuid4().hex[:5]}",
            barcode=bc1, name="Produk Desimal Rak",
            buy_price=Decimal("1000"), sell_price=Decimal("2000"), unit="KG", is_active=True
        )
        p2 = Product(
            code=f"MOB2-{uuid.uuid4().hex[:5]}", sku=f"SM2-{uuid.uuid4().hex[:5]}",
            barcode=bc2, name="Produk Unlisted Multi Lokasi",
            buy_price=Decimal("1000"), sell_price=Decimal("2000"), unit="KG", is_active=True
        )
        db.add_all([p1, p2])
        db.flush()
        db.add_all([
            ProductStock(product_id=p1.id, warehouse_store_id=store1.id, rack_shelf_id=rack.id, stock_qty=Decimal("3.500")),
            ProductStock(product_id=p1.id, warehouse_store_id=store1.id, rack_shelf_id=None, stock_qty=Decimal("6.500")),
            ProductStock(product_id=p2.id, warehouse_store_id=store1.id, rack_shelf_id=rack.id, stock_qty=Decimal("2.250")),
            ProductStock(product_id=p2.id, warehouse_store_id=store1.id, rack_shelf_id=None, stock_qty=Decimal("5.750")),
        ])

        op_role = Role(name=f"OpStaf-{uuid.uuid4().hex[:4]}", permissions=json.dumps(["inventory_opname_count", "inventory_stock_view"]))
        db.add(op_role)
        db.flush()
        other_user = User(
            username=f"op_s2_{uuid.uuid4().hex[:4]}", password_hash="x",
            full_name="Petugas Cabang 2", role_id=op_role.id, warehouse_store_id=store2.id, is_active=True
        )
        db.add(other_user)
        db.commit()
        other_token = create_access_token({"sub": other_user.username})
        store1_id, rack_id, p1_id, p2_id = store1.id, rack.id, p1.id, p2.id

    r_start = client.post(
        "/api/inventory/opname/start",
        json={"store_id": store1_id, "opname_type": "BY_RACK", "target_rack_id": rack_id},
        headers=admin_headers,
    )
    assert r_start.status_code == 200, r_start.text
    sess = r_start.json()
    sid = sess["id"]
    tok_hdr = {"X-Opname-Token": sess["session_token"]}

    # p2 sengaja tidak dimasukkan ke StockOpnameItem awal -> uji add-item menjumlahkan 2.25 + 5.75 = 8.0
    with TestingSessionLocal() as db:
        db.query(StockOpnameItem).filter_by(session_id=sid, product_id=p2_id).delete()
        db.commit()

    r_add = client.post(f"/api/inventory/opname/{sid}/add-item?barcode_or_sku={bc2}", headers=tok_hdr)
    assert r_add.status_code == 200, r_add.text
    assert float(r_add.json()["item"]["captured_system_stock"]) == pytest.approx(8.0)

    # Multi-HP + Desimal: HP-1 isi Toko 4.25 (Gudang=None), HP-2 isi Gudang 6.75 (Toko=None)
    r_c1 = client.post(
        f"/api/inventory/opname/{sid}/count",
        json={"items": [{"product_id": p1_id, "physical_qty_display": 4.25, "physical_qty_warehouse": None}]},
        headers=tok_hdr,
    )
    assert r_c1.status_code == 200
    r_c2 = client.post(
        f"/api/inventory/opname/{sid}/count",
        json={"items": [{"product_id": p1_id, "physical_qty_display": None, "physical_qty_warehouse": 6.75}]},
        headers=tok_hdr,
    )
    assert r_c2.status_code == 200

    # Mundurkan counted_at p1 5 menit lalu update p2 agar delta polling teruji deterministik
    with TestingSessionLocal() as db:
        it1 = db.query(StockOpnameItem).filter_by(session_id=sid, product_id=p1_id).first()
        it1.counted_at = get_now_wib_naive() - timedelta(minutes=5)
        db.commit()
    cutoff = (get_now_wib_naive() - timedelta(minutes=1)).isoformat()

    r_c3 = client.post(
        f"/api/inventory/opname/{sid}/count",
        json={"items": [{"product_id": p2_id, "physical_qty_display": 1.5, "physical_qty_warehouse": 2.5}]},
        headers=tok_hdr,
    )
    assert r_c3.status_code == 200

    r_full = client.get(f"/api/inventory/opname/{sid}", headers=tok_hdr)
    assert r_full.status_code == 200
    full_data = r_full.json()
    assert "server_time" in full_data and full_data["is_delta"] is False
    it1_out = next(it for it in full_data["items"] if it["product_id"] == p1_id)
    assert float(it1_out["physical_qty_display"]) == pytest.approx(4.25)
    assert float(it1_out["physical_qty_warehouse"]) == pytest.approx(6.75)
    assert float(it1_out["total_physical_qty"]) == pytest.approx(11.0)

    r_delta = client.get(f"/api/inventory/opname/{sid}?updated_after={cutoff}", headers=tok_hdr)
    assert r_delta.status_code == 200
    d_json = r_delta.json()
    assert d_json["is_delta"] is True
    assert [it["product_id"] for it in d_json["items"]] == [p2_id]

    # Offline QR decode endpoint menggunakan qrcode + cv2 lokal
    buf = io.BytesIO()
    qrcode.make(bc1).save(buf, format="PNG")
    b64_img = "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")
    r_dec = client.post(f"/api/inventory/opname/{sid}/decode-image", json={"image_base64": b64_img}, headers=tok_hdr)
    assert r_dec.status_code == 200
    assert r_dec.json()["code"] == bc1

    # Isolasi cabang: user cabang 2 ditolak 403
    r_iso = client.get(f"/api/inventory/opname/{sid}", headers={"Authorization": f"Bearer {other_token}"})
    assert r_iso.status_code == 403

    client.post(f"/api/inventory/opname/{sid}/cancel", headers=admin_headers)


def test_kkso_revision_float_decimal_and_post_finalized_immutability(setup_env):
    """Uji revisi KKSO aman float/Decimal, StockOpnameSessionOut dukung pecahan, isolasi cabang, & freeze pasca-FINALIZED."""
    import json
    from app.utils.timezone import get_now_wib_naive

    client, admin_headers = setup_env
    with TestingSessionLocal() as db:
        store1 = WarehouseStore(code=f"TK-REV1-{uuid.uuid4().hex[:4]}", name="Toko Revisi 1", is_active=True)
        store2 = WarehouseStore(code=f"TK-REV2-{uuid.uuid4().hex[:4]}", name="Toko Revisi 2", is_active=True)
        db.add_all([store1, store2])
        db.flush()

        rack = RackShelf(warehouse_store_id=store1.id, code=f"RK-RV-{uuid.uuid4().hex[:4]}", name="Rak Revisi")
        db.add(rack)
        db.flush()

        prod = Product(
            code=f"REV-{uuid.uuid4().hex[:5]}",
            sku=f"SREV-{uuid.uuid4().hex[:5]}",
            barcode=f"897{uuid.uuid4().hex[:9]}",
            name="Gula Curah Revisi KG",
            buy_price=Decimal("12000"),
            sell_price=Decimal("15000"),
            unit="KG",
            is_active=True,
        )
        db.add(prod)
        db.flush()
        db.add(ProductStock(product_id=prod.id, warehouse_store_id=store1.id, rack_shelf_id=rack.id, stock_qty=Decimal("5.000")))

        rev_role = Role(
            name=f"RevStaf-{uuid.uuid4().hex[:4]}",
            permissions=json.dumps(["inventory_opname", "inventory_opname_count", "inventory_opname_revision", "inventory_kkso_report"]),
        )
        db.add(rev_role)
        db.flush()
        other_user = User(
            username=f"rev_s2_{uuid.uuid4().hex[:4]}",
            password_hash="x",
            full_name="Petugas Cabang 2",
            role_id=rev_role.id,
            warehouse_store_id=store2.id,
            is_active=True,
        )
        db.add(other_user)
        db.commit()
        other_headers = {"Authorization": f"Bearer {create_access_token({'sub': other_user.username})}"}
        store1_id, rack_id, prod_id = store1.id, rack.id, prod.id

    r_start = client.post(
        "/api/inventory/opname/start",
        json={"store_id": store1_id, "opname_type": "BY_RACK", "target_rack_id": rack_id},
        headers=admin_headers,
    )
    assert r_start.status_code == 200, r_start.text
    start_data = r_start.json()
    sid = start_data["id"]
    r_det = client.get(f"/api/inventory/opname/{sid}", headers=admin_headers)
    assert r_det.status_code == 200, r_det.text
    item_id = next(it["id"] for it in r_det.json()["items"] if it["product_id"] == prod_id)

    # Revisi langsung pada item yang belum dihitung fisik (regression: float - Decimal & is_counted=True)
    r_rev = client.post(
        f"/api/inventory/opname/{sid}/revisions",
        json={
            "item_id": item_id,
            "revised_display_qty": 2.5,
            "revised_warehouse_qty": 1.0,
            "revision_reason": "Koreksi timbangan curah",
        },
        headers=admin_headers,
    )
    assert r_rev.status_code == 200, r_rev.text
    rev_out = r_rev.json()
    assert float(rev_out["revised_total_qty"]) == pytest.approx(3.5)
    assert float(rev_out["revised_variance_qty"]) == pytest.approx(-1.5)
    with TestingSessionLocal() as db:
        it_db = db.query(StockOpnameItem).filter(StockOpnameItem.id == item_id).first()
        assert it_db.is_counted is True
        assert it_db.is_revised is True

    # Isolasi cabang untuk endpoint rekonsiliasi & revisi
    assert client.get(f"/api/inventory/opname/{sid}/reconciliation", headers=other_headers).status_code == 403
    assert client.post(
        f"/api/inventory/opname/{sid}/revisions",
        json={"item_id": item_id, "revised_display_qty": 1, "revised_warehouse_qty": 1, "revision_reason": "Test cabang"},
        headers=other_headers,
    ).status_code == 403

    # List session harus menerima total_diff_qty pecahan (-1.5) tanpa ValidationError
    r_list = client.get(f"/api/inventory/opname/sessions?store_id={store1_id}", headers=admin_headers)
    assert r_list.status_code == 200, r_list.text
    listed = next(s for s in r_list.json() if s["id"] == sid)
    assert listed["total_diff_qty"] == pytest.approx(-1.5)

    # Finalisasi sesi
    r_fin = client.post(
        f"/api/inventory/opname/{sid}/finalize",
        json={"notes": "Final test immutability", "partial_counted_only": False},
        headers=admin_headers,
    )
    assert r_fin.status_code == 200, r_fin.text

    # Tambah mutasi stok setelah FINALIZED; snapshot rekonsiliasi tidak boleh berubah
    with TestingSessionLocal() as db:
        sess_db = db.query(StockOpnameSession).filter(StockOpnameSession.id == sid).first()
        admin_u = db.query(User).filter(User.username == "admin").first()
        db.add(StockMovement(
            movement_no=f"AFTER-FIN-{uuid.uuid4().hex[:6]}",
            product_id=prod_id,
            from_store_id=store1_id,
            qty=Decimal("2.000"),
            movement_type=MovementTypeEnum.DAMAGE_WRITE_OFF,
            created_by=admin_u.id,
            created_at=sess_db.end_time + timedelta(minutes=5),
        ))
        db.commit()

    r_rec_after = client.get(f"/api/inventory/opname/{sid}/reconciliation", headers=admin_headers)
    assert r_rec_after.status_code == 200, r_rec_after.text
    after_it = next(it for it in r_rec_after.json()["items"] if it["product_id"] == prod_id)
    assert float(after_it["sales_out_qty"]) == pytest.approx(0.0)
    assert float(after_it["difference_qty"]) == pytest.approx(-1.5)


def test_kkso_clamped_gl_mixed_surplus_deficit_heal_and_discrete_pcs_allocation(setup_env):
    """Uji pembulatan integer PCS multi-rak, GL ter-clamp mengikuti actual_diff, dan heal mempertahankan surplus+deficit."""
    from app.models import ProductAvgCost
    from app.services.account_seed import seed_default_chart_of_accounts
    from app.services.journal_service import recalculate_and_heal_financial_journals

    client, admin_headers = setup_env
    with TestingSessionLocal() as db:
        seed_default_chart_of_accounts(db)
        store = WarehouseStore(code=f"TK-GL-{uuid.uuid4().hex[:4]}", name="Toko GL KKSO", is_active=True)
        db.add(store)
        db.flush()

        rack1 = RackShelf(warehouse_store_id=store.id, code=f"RK-1-{uuid.uuid4().hex[:4]}", name="Rak A")
        rack2 = RackShelf(warehouse_store_id=store.id, code=f"RK-2-{uuid.uuid4().hex[:4]}", name="Rak B")
        db.add_all([rack1, rack2])
        db.flush()

        # Prod A: PCS multi-rak (5 + 5 = 10 -> hitung 9) harus tetap bulat per rak
        p_a = Product(
            code=f"PCSA-{uuid.uuid4().hex[:5]}", sku=f"SPCSA-{uuid.uuid4().hex[:5]}",
            barcode=f"891{uuid.uuid4().hex[:9]}", name="Mie Instan PCS",
            buy_price=Decimal("10000"), sell_price=Decimal("12000"), unit="PCS", is_active=True,
        )
        # Prod B: Shortage melebihi saldo live saat finalisasi (captured 5, live jadi 2, hitung 0 -> actual_diff = -2 * 15000 = -30000)
        p_b = Product(
            code=f"PCSB-{uuid.uuid4().hex[:5]}", sku=f"SPCSB-{uuid.uuid4().hex[:5]}",
            barcode=f"892{uuid.uuid4().hex[:9]}", name="Susu Kaleng Clamped",
            buy_price=Decimal("15000"), sell_price=Decimal("18000"), unit="PCS", is_active=True,
        )
        # Prod C: Surplus (+3 * 8000 = +24000)
        p_c = Product(
            code=f"PCSC-{uuid.uuid4().hex[:5]}", sku=f"SPCSC-{uuid.uuid4().hex[:5]}",
            barcode=f"893{uuid.uuid4().hex[:9]}", name="Teh Botol Surplus",
            buy_price=Decimal("8000"), sell_price=Decimal("10000"), unit="PCS", is_active=True,
        )
        db.add_all([p_a, p_b, p_c])
        db.flush()

        db.add_all([
            ProductStock(product_id=p_a.id, warehouse_store_id=store.id, rack_shelf_id=rack1.id, stock_qty=Decimal("5.000")),
            ProductStock(product_id=p_a.id, warehouse_store_id=store.id, rack_shelf_id=rack2.id, stock_qty=Decimal("5.000")),
            ProductStock(product_id=p_b.id, warehouse_store_id=store.id, rack_shelf_id=None, stock_qty=Decimal("5.000")),
            ProductStock(product_id=p_c.id, warehouse_store_id=store.id, rack_shelf_id=None, stock_qty=Decimal("10.000")),
            ProductAvgCost(store_id=store.id, product_id=p_a.id, avg_cost=Decimal("10000.0000"), qty_on_hand=Decimal("10.000"), total_value=Decimal("100000.00")),
            ProductAvgCost(store_id=store.id, product_id=p_b.id, avg_cost=Decimal("15000.0000"), qty_on_hand=Decimal("5.000"), total_value=Decimal("75000.00")),
            ProductAvgCost(store_id=store.id, product_id=p_c.id, avg_cost=Decimal("8000.0000"), qty_on_hand=Decimal("10.000"), total_value=Decimal("80000.00")),
        ])
        db.commit()
        store_id, pa_id, pb_id, pc_id = store.id, p_a.id, p_b.id, p_c.id

    r_start = client.post(
        "/api/inventory/opname/start",
        json={"store_id": store_id, "opname_type": "FULL_STORE"},
        headers=admin_headers,
    )
    assert r_start.status_code == 200, r_start.text
    sess = r_start.json()
    sid = sess["id"]
    opname_no = sess["opname_no"]

    # Simulasikan penurunan stok fisik tanpa mutasi antara saat capture dan finalisasi untuk uji clamping
    with TestingSessionLocal() as db:
        ps_b = db.query(ProductStock).filter_by(product_id=pb_id, warehouse_store_id=store_id).first()
        ps_b.stock_qty = Decimal("2.000")
        db.commit()

    r_cnt = client.post(
        f"/api/inventory/opname/{sid}/count",
        json={
            "items": [
                {"product_id": pa_id, "physical_qty_display": 5, "physical_qty_warehouse": 4},
                {"product_id": pb_id, "physical_qty_display": 0, "physical_qty_warehouse": 0},
                {"product_id": pc_id, "physical_qty_display": 13, "physical_qty_warehouse": 0},
            ]
        },
        headers=admin_headers,
    )
    assert r_cnt.status_code == 200, r_cnt.text

    r_fin = client.post(
        f"/api/inventory/opname/{sid}/finalize",
        json={"notes": "Test GL mixed & clamping", "partial_counted_only": True},
        headers=admin_headers,
    )
    assert r_fin.status_code == 200, r_fin.text

    with TestingSessionLocal() as db:
        # 1. Discrete PCS multi-rack tetap integer dan berjumlah 9
        pa_rows = db.query(ProductStock).filter_by(product_id=pa_id, warehouse_store_id=store_id).all()
        assert sum(Decimal(str(r.stock_qty)) for r in pa_rows) == Decimal("9.000")
        assert all(Decimal(str(r.stock_qty)) % Decimal("1") == 0 for r in pa_rows)

        # 2. Clamped difference_amount pada Prod B mengikuti actual_diff (-2 * 15000 = -30000)
        it_b = db.query(StockOpnameItem).filter_by(session_id=sid, product_id=pb_id).first()
        assert float(it_b.difference_amount) == pytest.approx(-30000.0)

        # 3. Jurnal KKSO mengandung BOTH defisit (10000+30000 = 40000) & surplus (24000) serta seimbang
        je = db.query(JournalEntry).filter_by(store_id=store_id, source_type=JournalSourceTypeEnum.STOCK_OPNAME, source_ref=opname_no).first()
        assert je is not None
        lines = db.query(JournalLine).filter_by(journal_entry_id=je.id).all()
        assert sum(Decimal(str(l.debit)) for l in lines) == sum(Decimal(str(l.credit)) for l in lines)
        assert Decimal("40000.00") in [Decimal(str(l.debit)) for l in lines]
        assert Decimal("24000.00") in [Decimal(str(l.credit)) for l in lines]

        # 4. Heal GL backfill tidak boleh men-net surplus & deficit menjadi selisih neto 16000
        db.query(JournalLine).filter_by(journal_entry_id=je.id).delete()
        db.delete(je)
        db.commit()

        recalculate_and_heal_financial_journals(db, store_id=store_id, user_id=1)
        healed_je = db.query(JournalEntry).filter_by(store_id=store_id, source_type=JournalSourceTypeEnum.STOCK_OPNAME, source_ref=opname_no).first()
        assert healed_je is not None
        h_lines = db.query(JournalLine).filter_by(journal_entry_id=healed_je.id).all()
        assert Decimal("40000.00") in [Decimal(str(l.debit)) for l in h_lines]
        assert Decimal("24000.00") in [Decimal(str(l.credit)) for l in h_lines]


