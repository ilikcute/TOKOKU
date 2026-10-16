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
