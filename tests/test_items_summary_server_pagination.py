"""
Paginasi server-side endpoint /api/pos/transactions/items-summary.

Sebelum perbaikan, endpoint menarik SELURUH grup item ke memori Python
(`query.all()`), lalu mengurutkan & memotong halaman di Python. Konsekuensinya
RAM server Python tumbuh proporsional jumlah produk dan paginasi tidak pernah
memurangi beban. Sekarang ORDER BY/OFFSET/LIMIT dijalankan di SQL dan total
agregat diambil lewat window function `SUM() OVER ()` sehingga hanya satu kali
agregasi dan hanya baris satu halaman yang masuk ke Python.

Test ini memakai dataset deterministik agar invariant-nya benar-benar diuji
(bukan dilewati karena data kosong).
"""
import os

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from datetime import datetime

from app.database import Base, get_db
from app.auth import get_current_user
from app.models import (
    User, Role, WarehouseStore, StoreTypeEnum, Transaction, TransactionDetail,
    Product, PaymentMethodEnum, ShiftLog, ShiftStatusEnum,
)
from main import app

TEST_DB_PATH = "test_items_summary_pagination.db"
TEST_DATABASE_URL = f"sqlite:///{TEST_DB_PATH}"

engine = create_engine(TEST_DATABASE_URL, connect_args={"check_same_thread": False})
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

# 12 produk, qty produk ke-i = i, harga jual seragam -> total terverifikasi
N_PRODUCTS = 12
SELL_PRICE = 1000
BUY_PRICE = 500
TX_DATE = datetime(2026, 8, 15, 10, 0)

EXPECTED_TOTAL_COUNT = N_PRODUCTS
EXPECTED_TOTAL_QTY = sum(range(1, N_PRODUCTS + 1))                 # 78
EXPECTED_TOTAL_SALES = EXPECTED_TOTAL_QTY * SELL_PRICE            # 78_000
EXPECTED_TOTAL_COGS = EXPECTED_TOTAL_QTY * BUY_PRICE              # 39_000
EXPECTED_TOTAL_MARGIN = EXPECTED_TOTAL_SALES - EXPECTED_TOTAL_COGS


def override_get_db():
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()


fake_role = Role(id=1, name="Admin")
fake_admin = User(id=1, username="admin", full_name="Administrator", is_active=True, role=fake_role)


def override_get_current_user():
    return fake_admin


@pytest.fixture(scope="module", autouse=True)
def seeded_db():
    if os.path.exists(TEST_DB_PATH):
        try:
            os.remove(TEST_DB_PATH)
        except Exception:
            pass
    Base.metadata.create_all(bind=engine)
    db = TestingSessionLocal()

    db.add(Role(id=1, name="Admin", description="Admin Role", permissions="ALL"))
    # Baris DB dibuat dengan role_id (bukan objek relasi) agar tidak memicu
    # cascade insert Role kedua.
    db.add(User(
        id=1, username="admin", password_hash="xxx", full_name="Administrator",
        role_id=1, is_active=True,
    ))
    store = WarehouseStore(id=1, code="TK01", name="Toko Utama", address="Jl. Utama", type=StoreTypeEnum.STORE)
    db.add(store)
    db.commit()

    shift = ShiftLog(
        id=1, shift_number="SH-001", user_id=1, store_id=store.id,
        register_no="POS-01", initial_cash_float=100000, status=ShiftStatusEnum.OPEN,
    )
    db.add(shift)
    db.commit()

    for i in range(1, N_PRODUCTS + 1):
        db.add(Product(
            id=i, sku=f"PRD-{i:03d}", barcode=f"899000000{i:04d}", name=f"Produk {i:02d}",
            category_id=None, unit_id=None, buy_price=BUY_PRICE, sell_price=SELL_PRICE,
            is_active=True,
        ))
    db.commit()

    for i in range(1, N_PRODUCTS + 1):
        qty = i
        trx = Transaction(
            transaction_no=f"TRX-TEST-{i:03d}", shift_id=shift.id, store_id=store.id,
            user_id=1, subtotal=qty * SELL_PRICE, discount_promo=0, tax=0,
            grand_total=qty * SELL_PRICE, payment_method=PaymentMethodEnum.CASH,
            pay_amount=qty * SELL_PRICE, change_amount=0, status="COMPLETED", created_at=TX_DATE,
        )
        db.add(trx)
        db.commit()
        db.add(TransactionDetail(
            transaction_id=trx.id, product_id=i, qty=qty,
            sell_price=SELL_PRICE, discount_amount=0, subtotal=qty * SELL_PRICE,
        ))
        db.commit()
    db.close()

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_current_user] = override_get_current_user
    yield
    app.dependency_overrides.pop(get_db, None)
    app.dependency_overrides.pop(get_current_user, None)
    Base.metadata.drop_all(bind=engine)
    engine.dispose()
    if os.path.exists(TEST_DB_PATH):
        try:
            os.remove(TEST_DB_PATH)
        except Exception:
            pass


@pytest.fixture(scope="module")
def client():
    return TestClient(app)


BASE = "/api/pos/transactions/items-summary"
QS = "store_id=1&start_date=2026-08-01&end_date=2026-08-31"


def test_totals_are_global_and_exact(client):
    """Total di header adalah total SELURUH hasil terfilter, bukan per halaman."""
    res = client.get(f"{BASE}?{QS}&page=1&limit=5")
    assert res.status_code == 200, res.text
    d = res.json()

    assert d["total_count"] == EXPECTED_TOTAL_COUNT
    assert d["total_qty"] == EXPECTED_TOTAL_QTY
    assert d["total_sales"] == float(EXPECTED_TOTAL_SALES)
    assert d["total_cogs"] == float(EXPECTED_TOTAL_COGS)
    assert d["total_margin"] == float(EXPECTED_TOTAL_MARGIN)
    assert d["total_discount"] == 0.0
    assert d["gross_sales"] == float(EXPECTED_TOTAL_SALES)
    assert d["total_pages"] == 3
    assert d["page"] == 1
    assert d["limit"] == 5


def test_totals_identical_on_every_page(client):
    """Berpindah halaman tidak boleh mengubah satu pun angka total."""
    keys = ["total_count", "total_qty", "total_sales", "total_cogs", "total_margin", "total_discount"]
    ref = client.get(f"{BASE}?{QS}&page=1&limit=5").json()
    for pg in (2, 3):
        d = client.get(f"{BASE}?{QS}&page={pg}&limit=5").json()
        for k in keys:
            assert d[k] == ref[k], f"page {pg}: {k}={d[k]} berbeda dari page 1 {ref[k]}"


def test_pages_partition_all_rows_without_overlap(client):
    """Paginasi harus deterministik: tidak ada baris hilang maupun duplikat."""
    seen = {}
    for pg in (1, 2, 3):
        d = client.get(f"{BASE}?{QS}&page={pg}&limit=5").json()
        assert len(d["items"]) <= 5, "server harus membatasi baris per halaman"
        for it in d["items"]:
            pid = it["product_id"]
            assert pid not in seen, f"product_id {pid} duplikat di halaman {pg} dan {seen.get(pid)}"
            seen[pid] = pg
    assert len(seen) == EXPECTED_TOTAL_COUNT
    assert sorted(seen) == list(range(1, N_PRODUCTS + 1))


def test_sum_of_all_pages_equals_reported_total(client):
    """Penjumlahan manual seluruh halaman harus cocok dengan total dari SQL."""
    total_qty = 0
    total_sales = 0.0
    for pg in (1, 2, 3):
        d = client.get(f"{BASE}?{QS}&page={pg}&limit=5").json()
        total_qty += sum(i["total_qty"] for i in d["items"])
        total_sales += sum(i["total_sales"] for i in d["items"])
    ref = client.get(f"{BASE}?{QS}&page=1&limit=5").json()
    assert total_qty == ref["total_qty"]
    assert abs(total_sales - ref["total_sales"]) < 0.01


def test_per_row_metrics_match_fixture(client):
    """Nilai per baris memakai rumus & pembulatan yang sama seperti sebelumnya."""
    d = client.get(f"{BASE}?{QS}&page=1&limit=100&sort_by=qty&sort_dir=asc").json()
    for it in d["items"]:
        qty = it["product_id"]           # qty produk ke-i = i
        assert it["total_qty"] == qty
        assert it["total_sales"] == qty * SELL_PRICE
        assert it["total_cogs"] == qty * BUY_PRICE
        assert it["margin_amount"] == qty * (SELL_PRICE - BUY_PRICE)
        assert it["margin_percent"] == 50.0
        assert it["avg_price"] == float(SELL_PRICE)
        assert it["total_trxs"] == 1
        assert it["contribution_pct"] == round((qty * SELL_PRICE / EXPECTED_TOTAL_SALES) * 100, 2)


def test_sorting_handled_by_database(client):
    """ORDER BY dieksekusi SQL untuk semua kriteria & kedua arah."""
    cases = [
        ("qty", "total_qty"),
        ("sales", "total_sales"),
        ("trxs", "total_trxs"),
        ("margin", "margin_amount"),
        ("margin_pct", "margin_percent"),
    ]
    for sort_by, key in cases:
        desc = client.get(f"{BASE}?{QS}&page=1&limit=100&sort_by={sort_by}&sort_dir=desc").json()
        vals = [i[key] for i in desc["items"]]
        assert vals == sorted(vals, reverse=True), f"sort_by={sort_by}/desc tidak menurun: {vals}"

        asc = client.get(f"{BASE}?{QS}&page=1&limit=100&sort_by={sort_by}&sort_dir=asc").json()
        avals = [i[key] for i in asc["items"]]
        assert avals == sorted(avals), f"sort_by={sort_by}/asc tidak menaik: {avals}"


def test_last_page_returns_remainder(client):
    d = client.get(f"{BASE}?{QS}&page=3&limit=5").json()
    assert len(d["items"]) == EXPECTED_TOTAL_COUNT - 10
    assert d["total_pages"] == 3


def test_page_beyond_range_is_empty_but_keeps_totals(client):
    d = client.get(f"{BASE}?{QS}&page=99&limit=5").json()
    assert d["items"] == []
    assert d["total_count"] == EXPECTED_TOTAL_COUNT
    assert d["total_sales"] == float(EXPECTED_TOTAL_SALES)


def test_filter_narrows_totals_and_counts(client):
    """Filter narrowed juga harus menjumlahkan total yang benar-benar terfilter."""
    d = client.get(f"{BASE}?store_id=1&start_date=2026-08-01&end_date=2026-08-31&q=Produk%2001&page=1&limit=5").json()
    assert d["total_count"] == 1
    assert d["items"][0]["product_id"] == 1
    assert d["total_sales"] == float(1 * SELL_PRICE)
    assert d["total_qty"] == 1

    empty = client.get(f"{BASE}?store_id=1&start_date=2026-08-01&end_date=2026-08-31&q=TIDAKADA&page=1&limit=5").json()
    assert empty["total_count"] == 0
    assert empty["items"] == []
    assert empty["total_sales"] == 0.0
    assert empty["total_qty"] == 0
    assert empty["total_cogs"] == 0.0


def test_unpaginated_mode_still_returns_list(client):
    """Tanpa `page` endpoint tetap mengembalikan list (kompatibilitas kontrak lama)."""
    res = client.get(f"{BASE}?{QS}&limit=100")
    assert res.status_code == 200, res.text
    data = res.json()
    assert isinstance(data, list)
    assert len(data) == EXPECTED_TOTAL_COUNT
