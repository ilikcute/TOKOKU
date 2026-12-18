import pytest
from fastapi.testclient import TestClient
from datetime import datetime

from main import app
from app.models import Product, Promotion, PriceTagQueue, PriceTagStatusEnum
from app.database import get_db, SessionLocal


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture
def auth_headers(client):
    res = client.post("/api/auth/login", json={"username": "admin", "password": "admin123"})
    assert res.status_code == 200, res.text
    token = res.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def sample_product():
    db = SessionLocal()
    ts = int(datetime.now().timestamp() * 1000)
    prod = Product(
        name=f"Produk Test Skema {ts}",
        barcode=f"BAR-SCH-{ts}",
        sku=f"SKU-SCH-{ts}",
        buy_price=5000.0,
        sell_price=8000.0,
        is_active=True
    )
    db.add(prod)
    db.commit()
    db.refresh(prod)
    prod_id = prod.id
    db.close()
    return prod_id


def test_add_to_price_tag_queue_pydantic_validation(client, auth_headers, sample_product):
    """
    Memverifikasi bahwa POST /price-tags/queue memvalidasi payload dengan Pydantic:
    - Input salah tipe (product_id non-positif / missing) menghasilkan HTTP 422 (bukan 500).
    - Input valid menghasilkan HTTP 200 dan masuk antrean.
    """
    # 1. Missing product_id -> 422 Unprocessable Entity
    res_missing = client.post("/api/products/price-tags/queue", json={}, headers=auth_headers)
    assert res_missing.status_code == 422
    res_json = res_missing.json()
    assert "product_id" in str(res_json)

    # 2. product_id <= 0 -> 422 Unprocessable Entity
    res_invalid_id = client.post("/api/products/price-tags/queue", json={"product_id": -5}, headers=auth_headers)
    assert res_invalid_id.status_code == 422

    # 3. Valid input -> 200 OK
    res_valid = client.post("/api/products/price-tags/queue", json={
        "product_id": sample_product,
        "old_price": 8000.0,
        "new_price": 9500.0
    }, headers=auth_headers)
    assert res_valid.status_code == 200
    assert "berhasil ditambahkan ke antrean" in res_valid.json()["message"]


def test_create_and_update_promotion_pydantic_validation(client, auth_headers, sample_product):
    """
    Memverifikasi validasi Pydantic untuk pembuatan dan pembaruan promosi:
    - Missing required name -> 422.
    - Discount percent di luar batas (> 100) -> 422.
    - Payload valid -> 200 dan dapat diupdate parsial tanpa error runtime.
    """
    # 1. Missing name -> 422
    res_no_name = client.post("/api/products/promotions", json={
        "promo_type": "DIRECT_DISCOUNT"
    }, headers=auth_headers)
    assert res_no_name.status_code == 422

    # 2. Invalid discount_percent (> 100) -> 422
    res_invalid_disc = client.post("/api/products/promotions", json={
        "name": "Diskon Gila 150%",
        "discount_percent": 150.0
    }, headers=auth_headers)
    assert res_invalid_disc.status_code == 422

    # 3. Valid promo create -> 200
    ts = int(datetime.now().timestamp() * 1000)
    res_create = client.post("/api/products/promotions", json={
        "code": f"PRM-VAL-{ts}",
        "name": f"Promo Pydantic {ts}",
        "promo_type": "DIRECT_DISCOUNT",
        "product_id": sample_product,
        "discount_percent": 15.0,
        "start_date": "2026-10-01",
        "end_date": "2026-10-31"
    }, headers=auth_headers)
    assert res_create.status_code == 200
    promo_id = res_create.json()["id"]

    # 4. Valid partial update -> 200
    res_update = client.put(f"/api/products/promotions/{promo_id}", json={
        "name": f"Promo Pydantic {ts} (Updated)",
        "discount_percent": 20.0
    }, headers=auth_headers)
    assert res_update.status_code == 200
    assert "berhasil diperbarui" in res_update.json()["message"]


def test_bulk_import_products_pydantic_validation(client, auth_headers):
    """
    Memverifikasi skema Pydantic pada bulk import produk:
    - Payload bukan dict berstruktur request -> 422.
    - Items kosong -> 400 (penanganan pesan bisnis yang ramah pengguna).
    - Kolom ekstra (extra='allow') diterima tanpa 422.
    """
    # 1. Items bukan list -> 422
    res_not_list = client.post("/api/products/bulk-import", json={
        "items": "bukan_list_produk"
    }, headers=auth_headers)
    assert res_not_list.status_code == 422

    # 2. Items kosong -> 400 ramah pengguna
    res_empty = client.post("/api/products/bulk-import", json={
        "items": []
    }, headers=auth_headers)
    assert res_empty.status_code == 400

    # 3. Spreadsheet dengan kolom ekstra diabaikan / diizinkan secara aman (extra='allow')
    ts = int(datetime.now().timestamp() * 1000)
    res_extra = client.post("/api/products/bulk-import", json={
        "items": [
            {
                "barcode": f"BAR-EXTRA-{ts}",
                "sku": f"SKU-EXTRA-{ts}",
                "name": f"Produk Kolom Ekstra {ts}",
                "buy_price": 3000,
                "sell_price": 5000,
                "kolom_excel_tambahan": "Catatan supplier tidak terduga",
                "nomor_rak_gudang_lama": 99
            }
        ]
    }, headers=auth_headers)
    assert res_extra.status_code == 200
    assert res_extra.json()["created_count"] == 1


def test_auto_generate_promo_code_concurrency(client, auth_headers, sample_product):
    """
    Menguji bahwa pembuatan promo secara bersamaan dengan auto-generated code
    (tanpa menentukan code manual) aman dari benturan race condition:
    - Ketiga permintaan concurrent berhasil (200 OK).
    - Menghasilkan kode PRM-XXXX yang berbeda dan berurutan.
    - Tidak ada yang gagal dengan pesan error duplicate code.
    """
    import concurrent.futures

    ts = int(datetime.now().timestamp() * 1000)

    def create_promo(idx):
        payload = {
            "name": f"Promo Konkuren Auto {ts} #{idx}",
            "promo_type": "DIRECT_DISCOUNT",
            "product_id": sample_product,
            "discount_percent": 5.0 + idx,
            "is_active": False
        }
        return client.post("/api/products/promotions", json=payload, headers=auth_headers)

    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as executor:
        futures = [executor.submit(create_promo, i) for i in range(1, 4)]
        responses = [f.result() for f in futures]

    for res in responses:
        assert res.status_code == 200, res.text

    codes = [r.json()["code"] for r in responses]
    assert len(set(codes)) == len(codes)
    for c in codes:
        assert c.startswith("PRM-")


def test_create_product_skips_sales_history_and_matches_get_product(client, auth_headers):
    """POST /api/products tidak boleh meng-query histori penjualan/retur dan outputnya harus identik dengan GET."""
    import uuid
    from sqlalchemy import event
    from app.database import engine

    tag = uuid.uuid4().hex[:8].upper()
    seen_tables = []

    def _spy(conn, cursor, stmt, params, ctx, execmany):
        low = stmt.lower()
        for tbl in ("transaction_details", "sales_return_details", "product_stocks"):
            if tbl in low:
                seen_tables.append(tbl)

    event.listen(engine, "before_cursor_execute", _spy)
    try:
        res_create = client.post(
            "/api/products",
            json={
                "code": f"P{tag}",
                "sku": f"S{tag}",
                "barcode": f"899{tag}",
                "name": f"Produk Fast Create {tag}",
                "buy_price": 7500.0,
                "sell_price": 12000.0,
            },
            headers=auth_headers,
        )
    finally:
        event.remove(engine, "before_cursor_execute", _spy)

    assert res_create.status_code == 200, res_create.text
    assert seen_tables == [], f"Query tak perlu saat create_product: {seen_tables}"

    created = res_create.json()
    res_get = client.get(f"/api/products/{created['id']}", headers=auth_headers)
    assert res_get.status_code == 200, res_get.text
    assert created == res_get.json()


