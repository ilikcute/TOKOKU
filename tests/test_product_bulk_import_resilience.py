"""
Unit & Integration Tests for Bulk Import Products Resilience (Savepoint & Partial Recovery)
Memverifikasi:
1. Bulk import berhasil mengimpor seluruh produk valid.
2. Ketika ada satu atau lebih baris yang memicu IntegrityError (misal benturan barcode duplikat),
   baris valid lainnya TETAP tersimpan di database (tidak rollback total/all-or-nothing).
3. Pesan kesalahan per baris tertangkap dalam list 'errors'.
"""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from main import app
from app.database import Base, get_db
from app.models import User, Role, WarehouseStore, Product, ProductStock, Category, Unit, Supplier, RackShelf

TEST_DB_URL = "sqlite:///:memory:"
engine = create_engine(
    TEST_DB_URL,
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


@pytest.fixture(scope="module")
def setup_env():
    Base.metadata.create_all(bind=engine)
    db = TestingSessionLocal()

    role = Role(name="Admin", description="Admin Role")
    db.add(role)
    db.commit()

    user = User(
        username="admin_import",
        full_name="Admin Import",
        role_id=role.id,
        password_hash="hash",
        is_active=True
    )
    db.add(user)

    store = WarehouseStore(code="TK-IMP", name="Toko Import Test", is_active=True)
    db.add(store)

    cat = Category(name="Minuman", description="Kategori Minuman")
    db.add(cat)

    unit = Unit(code="BTL", name="Botol", symbol="btl")
    db.add(unit)

    # Tambahkan produk eksisting untuk menguji benturan barcode di database
    existing = Product(
        code="PRD-EXISTING",
        sku="SKU-EXISTING-001",
        barcode="BARCODE-EXISTING-001",
        name="Produk Sudah Ada",
        category_id=cat.id,
        unit_id=unit.id,
        unit="BTL",
        buy_price=5000.0,
        sell_price=7000.0,
        is_active=True
    )
    db.add(existing)
    db.commit()

    yield {
        "user_id": user.id,
        "store_id": store.id
    }

    db.close()
    Base.metadata.drop_all(bind=engine)


@pytest.fixture
def client(setup_env):
    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    from app.auth import get_current_user, require_role
    db = TestingSessionLocal()
    user = db.query(User).filter(User.id == setup_env["user_id"]).first()

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_current_user] = lambda: user
    app.dependency_overrides[require_role(["Admin", "Supervisor"])] = lambda: user

    with TestClient(app) as c:
        yield c

    app.dependency_overrides.clear()
    db.close()


def test_bulk_import_partial_recovery_on_integrity_error(client, setup_env):
    """
    Test skenario kritis:
    Kirim 4 baris produk:
    - Baris 1: Valid (Produk Baru A) -> Harus SUKSES
    - Baris 2: Crash (Mencoba insert produk baru dengan barcode eksisting yang bentrok) -> Harus GAGAL terisolasi
    - Baris 3: Valid (Produk Baru B) -> Harus SUKSES
    - Baris 4: Valid (Format harga salah) -> Harus GAGAL terisolasi

    Hasil yang diharapkan:
    - Status code 200 (bukan HTTP 500 generik).
    - Produk A dan Produk B tersimpan di DB.
    - Errors list memuat rincian kesalahan Baris 2 dan Baris 4.
    """
    payload = {
        "store_id": setup_env["store_id"],
        "items": [
            {
                "barcode": "BARCODE-VALID-A",
                "sku": "SKU-VALID-A",
                "name": "Kopi Susu Gula Aren",
                "category_name": "Minuman",
                "unit": "BTL",
                "buy_price": 10000,
                "sell_price": 15000,
                "initial_stock": 10
            },
            {
                # Sengaja menabrak kode produk eksisting unik (code="PRD-EXISTING"),
                # namun dengan barcode dan SKU baru sehingga masuk ke path insert baru.
                # Ini akan memicu DB IntegrityError (UNIQUE constraint failed: products.code).
                "code": "PRD-EXISTING",
                "barcode": "BARCODE-BENTROK-CODE",
                "sku": "SKU-BENTROK-NEW",
                "name": "Produk Sengaja Bentrok Code",
                "category_name": "Minuman",
                "unit": "BTL",
                "buy_price": 8000,
                "sell_price": 12000
            },
            {
                "barcode": "BARCODE-VALID-B",
                "sku": "SKU-VALID-B",
                "name": "Teh Tarik Madu",
                "category_name": "Minuman",
                "unit": "BTL",
                "buy_price": 8000,
                "sell_price": 12000,
                "initial_stock": 5
            },
            {
                "barcode": "BARCODE-INVALID-PRICE",
                "sku": "SKU-INVALID-PRICE",
                "name": "Jus Alpukat Rusak Format",
                "category_name": "Minuman",
                "unit": "BTL",
                "buy_price": "bukan_angka"
            }
        ]
    }

    res = client.post("/api/products/bulk-import", json=payload)
    assert res.status_code == 200, res.text
    data = res.json()

    assert data["created_count"] == 2
    assert len(data["errors"]) >= 2

    # Verifikasi produk valid benar-benar tersimpan di database
    db = TestingSessionLocal()
    prod_a = db.query(Product).filter(Product.barcode == "BARCODE-VALID-A").first()
    prod_b = db.query(Product).filter(Product.barcode == "BARCODE-VALID-B").first()
    assert prod_a is not None
    assert prod_a.name == "Kopi Susu Gula Aren"
    assert prod_b is not None
    assert prod_b.name == "Teh Tarik Madu"

    # Verifikasi stok awal produk valid tersimpan
    stock_a = db.query(ProductStock).filter(ProductStock.product_id == prod_a.id).first()
    assert stock_a is not None
    assert stock_a.stock_qty == 10

    # Verifikasi produk yang bentrok TIDAK tersimpan
    prod_crash = db.query(Product).filter(Product.sku == "SKU-BENTROK-NEW").first()
    assert prod_crash is None

    db.close()


def test_bulk_import_rejected_rows_do_not_create_orphan_master_records(client, setup_env):
    """
    P1 FIX VERIFICATION:
    Memverifikasi bahwa baris yang ditolak (karena format angka tidak valid, margin negatif,
    atau benturan constraint) TIDAK meninggalkan residu master pendukung (Category, Unit,
    Rack, Supplier) yatim di database.
    """
    payload = {
        "store_id": setup_env["store_id"],
        "items": [
            # 1. Baris Valid -> Kategori & Satuan baru harus terbuat
            {
                "barcode": "BARCODE-ORPHAN-TEST-VALID",
                "sku": "SKU-ORPHAN-TEST-VALID",
                "name": "Produk Valid Baru",
                "category_name": "Kategori Legitimate",
                "unit": "UNIT_LEGIT",
                "rack_code": "RAK_LEGIT",
                "supplier_name": "Supplier Legit PT",
                "buy_price": 10000,
                "sell_price": 15000,
                "initial_stock": 2
            },
            # 2. Baris Gagal Format Numerik -> Kategori & Satuan phantom TIDAK boleh tersimpan
            {
                "barcode": "BARCODE-ORPHAN-NUM-FAIL",
                "sku": "SKU-ORPHAN-NUM-FAIL",
                "name": "Produk Rusak Angka",
                "category_name": "Kategori Rusak Angka",
                "unit": "UNIT_RUSAK_ANGKA",
                "buy_price": "bukan_angka",
                "sell_price": 15000
            },
            # 3. Baris Gagal Margin Negatif -> Kategori & Satuan phantom TIDAK boleh tersimpan
            {
                "barcode": "BARCODE-ORPHAN-MARGIN-FAIL",
                "sku": "SKU-ORPHAN-MARGIN-FAIL",
                "name": "Produk Rugi Margin",
                "category_name": "Kategori Margin Negatif",
                "unit": "UNIT_MARGIN_MINUS",
                "supplier_name": "Supplier Margin Minus",
                "buy_price": 50000,
                "sell_price": 20000,
                "allow_negative_margin": False
            },
            # 4. Baris Gagal Benturan Constraint di Savepoint -> Kategori phantom TIDAK boleh tersimpan
            {
                "code": "PRD-EXISTING",  # Sengaja bentrok unik code
                "barcode": "BARCODE-ORPHAN-CRASH",
                "sku": "SKU-ORPHAN-CRASH",
                "name": "Produk Bentrok Code",
                "category_name": "Kategori Crash Savepoint",
                "unit": "BTL",
                "buy_price": 10000,
                "sell_price": 15000
            }
        ]
    }

    res = client.post("/api/products/bulk-import", json=payload)
    assert res.status_code == 200, res.text
    data = res.json()

    assert data["created_count"] == 1
    assert len(data["errors"]) >= 3

    db = TestingSessionLocal()
    try:
        # Kategori & Satuan baris valid harus ADA
        assert db.query(Category).filter(Category.name == "Kategori Legitimate").first() is not None
        assert db.query(Unit).filter(Unit.code == "UNIT_LEGIT").first() is not None
        assert db.query(RackShelf).filter(RackShelf.code == "RAK_LEGIT").first() is not None
        assert db.query(Supplier).filter(Supplier.name == "Supplier Legit PT").first() is not None

        # Kategori, Satuan, Supplier dari baris yang DITOLAK TIDAK BOLEH ADA di database
        assert db.query(Category).filter(Category.name == "Kategori Rusak Angka").first() is None
        assert db.query(Unit).filter(Unit.code == "UNIT_RUSAK_ANGKA").first() is None

        assert db.query(Category).filter(Category.name == "Kategori Margin Negatif").first() is None
        assert db.query(Unit).filter(Unit.code == "UNIT_MARGIN_MINUS").first() is None
        assert db.query(Supplier).filter(Supplier.name == "Supplier Margin Minus").first() is None

        assert db.query(Category).filter(Category.name == "Kategori Crash Savepoint").first() is None
    finally:
        db.close()


def test_bulk_import_empty_sku_falls_back_to_barcode_and_matches_db(client, setup_env):
    """
    Memverifikasi bahwa baris import tanpa field 'sku' otomatis fallback menggunakan 'barcode'
    dan berhasil di-resolve oleh pre-fetch O(1) tanpa memicu unhandled collision.
    """
    db = TestingSessionLocal()
    try:
        # Tambahkan produk dengan sku spesifik
        p = Product(
            code="PRD-FALLBACK-TEST",
            sku="BARCODE-FALLBACK-001",
            barcode="BARCODE-FALLBACK-001",
            name="Produk Fallback SKU",
            unit="BTL",
            buy_price=3000.0,
            sell_price=4500.0,
            is_active=True
        )
        db.add(p)
        db.commit()
    finally:
        db.close()

    payload = {
        "store_id": setup_env["store_id"],
        "items": [
            {
                "barcode": "BARCODE-FALLBACK-001",
                # 'sku' sengaja dikosongkan agar memicu fallback sku = barcode
                "name": "Produk Fallback SKU (Updated)",
                "sell_price": 5000.0
            }
        ]
    }

    res = client.post("/api/products/bulk-import", json=payload)
    assert res.status_code == 200, res.text
    data = res.json()
    assert data["created_count"] == 0
    assert data["updated_count"] == 1
    assert len(data["errors"]) == 0

