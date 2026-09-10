import pytest
from datetime import date
from fastapi.testclient import TestClient

from main import app
from app.database import get_db
from app.models import (
    WarehouseStore, Supplier, User, Product,
    PurchaseRequest, PurchaseRequestDetail, PRStatusEnum,
    PurchaseReturn, PurchaseReturnDetail,
    SalesReturn, SalesReturnDetail,
    PriceTagQueue, PriceTagStatusEnum,
)

client = TestClient(app)


@pytest.fixture
def fase4_scope():
    """Seed PR + retur pembelian + retur penjualan + antrean price tag khusus Fase 4."""
    db = next(get_db())
    store = WarehouseStore(code="TST-F4-STORE", name="Toko Test Fase 4")
    db.add(store)
    db.flush()
    supplier = Supplier(code="TST-F4-SUP", name="Supplier Test Fase 4")
    db.add(supplier)
    db.flush()
    admin = db.query(User).filter(User.username == "admin").first()
    assert admin is not None

    prod_a = Product(
        sku="TSTF400001", code="TSTF400001", barcode="899F40000001",
        name="Barang Unik Fase 4 A", unit="PCS", buy_price=10000, sell_price=15000,
        supplier_id=supplier.id,
    )
    prod_b = Product(
        sku="TSTF400002", code="TSTF400002", barcode="899F40000002",
        name="Barang Unik Fase 4 B", unit="PCS", buy_price=5000, sell_price=8000,
        supplier_id=supplier.id,
    )
    db.add_all([prod_a, prod_b])
    db.flush()

    pr = PurchaseRequest(
        request_no="PR-F4-TEST-00001",
        store_id=store.id,
        supplier_id=supplier.id,
        requester_id=admin.id,
        request_date=date(2026, 9, 4),
        notes="kata-kunci-unik-pr",
        status=PRStatusEnum.PENDING,
    )
    db.add(pr)
    db.flush()
    pr_detail = PurchaseRequestDetail(
        request_id=pr.id, product_id=prod_a.id,
        requested_qty=10, approved_qty=0, notes="detail-pr-unik",
    )
    db.add(pr_detail)
    db.flush()

    pret = PurchaseReturn(
        return_no="RET-F4-00001",
        store_id=store.id,
        supplier_id=supplier.id,
        user_id=admin.id,
        return_date=date(2026, 9, 5),
        total_amount=50000,
        reason="Rusak Fase 4",
        notes="kata-kunci-unik-retur-beli",
    )
    db.add(pret)
    db.flush()
    db.add(PurchaseReturnDetail(
        return_id=pret.id, product_id=prod_a.id,
        return_qty=5, buy_price=10000, subtotal=50000, reason="Rusak Fase 4",
    ))
    db.flush()

    sret = SalesReturn(
        return_no="SRET-F4-00001",
        store_id=store.id,
        user_id=admin.id,
        return_date=date(2026, 9, 5),
        total_amount=20000,
        reason="Salah Kirim Fase 4",
        notes="kata-kunci-unik-retur-jual",
    )
    db.add(sret)
    db.flush()
    db.add(SalesReturnDetail(
        return_id=sret.id, product_id=prod_b.id,
        return_qty=2, sell_price=10000, subtotal=20000, reason="Salah Kirim Fase 4",
    ))
    db.flush()

    queue = PriceTagQueue(
        product_id=prod_a.id, old_price=15000, new_price=11000,
        status=PriceTagStatusEnum.PENDING,
    )
    db.add(queue)
    db.commit()

    yield {
        "store": store, "supplier": supplier, "admin": admin,
        "prod_a": prod_a, "prod_b": prod_b,
        "pr": pr, "pret": pret, "sret": sret, "queue": queue,
    }

    db.delete(queue)
    db.delete(sret)
    db.delete(pret)
    db.delete(pr)
    db.delete(prod_a)
    db.delete(prod_b)
    db.delete(supplier)
    db.delete(store)
    db.commit()
    db.close()


def _admin_headers():
    login = client.post("/api/auth/login", json={"username": "admin", "password": "admin123"})
    assert login.status_code == 200, login.text
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


# =============================================================
# 4.1 — /api/products: cap limit ≤ 500 + respons dict saat page
# =============================================================
def test_products_limit_cap_and_page_dict(fase4_scope):
    headers = _admin_headers()
    over = client.get("/api/products", headers=headers, params={"limit": 501})
    assert over.status_code == 422

    paged = client.get("/api/products", headers=headers, params={"page": 1, "limit": 2})
    assert paged.status_code == 200
    body = paged.json()
    assert isinstance(body, dict)
    assert "total_count" in body and "items" in body
    assert len(body["items"]) <= 2


# =============================================================
# 4.2 — /api/procurement/requests: q + pagination bounded
# =============================================================
def test_purchase_requests_q_and_pagination(fase4_scope):
    store = fase4_scope["store"]
    pr = fase4_scope["pr"]
    supplier = fase4_scope["supplier"]
    headers = _admin_headers()

    by_no = client.get("/api/procurement/requests", headers=headers, params={
        "store_id": store.id, "q": "PR-F4-TEST"
    })
    assert by_no.status_code == 200
    assert any(i["id"] == pr.id for i in by_no.json())

    by_notes = client.get("/api/procurement/requests", headers=headers, params={
        "store_id": store.id, "q": "kata-kunci-unik-pr"
    })
    assert by_notes.status_code == 200
    assert any(i["id"] == pr.id for i in by_notes.json())

    by_supplier_name = client.get("/api/procurement/requests", headers=headers, params={
        "store_id": store.id, "q": supplier.name
    })
    assert by_supplier_name.status_code == 200
    assert any(i["id"] == pr.id for i in by_supplier_name.json())

    no_match = client.get("/api/procurement/requests", headers=headers, params={
        "store_id": store.id, "q": "TIDAK-ADA-RIWAYAT-F4"
    })
    assert no_match.status_code == 200
    assert no_match.json() == []

    paged = client.get("/api/procurement/requests", headers=headers, params={
        "store_id": store.id, "page": 1, "limit": 2
    })
    assert paged.status_code == 200
    body = paged.json()
    assert isinstance(body, dict)
    assert "total_count" in body and "items" in body

    over = client.get("/api/procurement/requests", headers=headers, params={
        "store_id": store.id, "limit": 501
    })
    assert over.status_code == 422


# =============================================================
# 4.3 — /api/procurement/returns: q + summary + pagination
# =============================================================
def test_purchase_returns_q_summary_pagination(fase4_scope):
    store = fase4_scope["store"]
    pret = fase4_scope["pret"]
    headers = _admin_headers()

    by_no = client.get("/api/procurement/returns", headers=headers, params={
        "store_id": store.id, "q": "RET-F4-00001"
    })
    assert by_no.status_code == 200
    assert any(i["id"] == pret.id for i in by_no.json())

    summary = client.get("/api/procurement/returns", headers=headers, params={
        "store_id": store.id, "q": "RET-F4-00001", "summary": "true"
    })
    assert summary.status_code == 200
    body = summary.json()
    assert body["total_count"] == 1
    assert float(body["total_qty"]) == 5
    assert float(body["total_amount"]) == 50000

    paged = client.get("/api/procurement/returns", headers=headers, params={
        "store_id": store.id, "page": 1, "limit": 2
    })
    assert paged.status_code == 200
    page_body = paged.json()
    assert isinstance(page_body, dict)
    assert "total_count" in page_body and "items" in page_body

    over = client.get("/api/procurement/returns", headers=headers, params={
        "store_id": store.id, "limit": 501
    })
    assert over.status_code == 422


# =============================================================
# 4.4 — /api/pos/returns: q + summary + pagination (detail rows)
# =============================================================
def test_sales_returns_q_summary_pagination(fase4_scope):
    store = fase4_scope["store"]
    sret = fase4_scope["sret"]
    admin = fase4_scope["admin"]
    headers = _admin_headers()

    by_no = client.get("/api/pos/returns", headers=headers, params={
        "store_id": store.id, "q": "SRET-F4-00001"
    })
    assert by_no.status_code == 200
    assert any(i["return_no"] == sret.return_no for i in by_no.json())

    by_cashier = client.get("/api/pos/returns", headers=headers, params={
        "store_id": store.id, "q": admin.full_name
    })
    assert by_cashier.status_code == 200
    assert any(i["return_no"] == sret.return_no for i in by_cashier.json())

    summary = client.get("/api/pos/returns", headers=headers, params={
        "store_id": store.id, "q": "SRET-F4-00001", "summary": "true"
    })
    assert summary.status_code == 200
    body = summary.json()
    assert body["total_count"] == 1
    assert float(body["total_qty"]) == 2
    assert float(body["total_amount"]) == 20000

    paged = client.get("/api/pos/returns", headers=headers, params={
        "store_id": store.id, "page": 1, "limit": 2
    })
    assert paged.status_code == 200
    page_body = paged.json()
    assert isinstance(page_body, dict)
    assert "total_count" in page_body and "items" in page_body

    over = client.get("/api/pos/returns", headers=headers, params={
        "store_id": store.id, "limit": 501
    })
    assert over.status_code == 422


# =============================================================
# 4.5 — /api/products/price-tags/queue: q + status + pagination
# =============================================================
def test_price_tag_queue_q_status_pagination(fase4_scope):
    store = fase4_scope["store"]
    queue = fase4_scope["queue"]
    headers = _admin_headers()

    by_product = client.get("/api/products/price-tags/queue", headers=headers, params={
        "q": "Barang Unik Fase 4 A"
    })
    assert by_product.status_code == 200
    assert any(i["id"] == queue.id for i in by_product.json())

    by_status = client.get("/api/products/price-tags/queue", headers=headers, params={
        "status": "PENDING"
    })
    assert by_status.status_code == 200
    assert any(i["id"] == queue.id for i in by_status.json())

    no_match = client.get("/api/products/price-tags/queue", headers=headers, params={
        "q": "BUKAN-PRODUK-APAPUN"
    })
    assert no_match.status_code == 200
    assert no_match.json() == []

    paged = client.get("/api/products/price-tags/queue", headers=headers, params={
        "page": 1, "limit": 2
    })
    assert paged.status_code == 200
    body = paged.json()
    assert isinstance(body, dict)
    assert "total_count" in body and "items" in body

    over = client.get("/api/products/price-tags/queue", headers=headers, params={
        "limit": 501
    })
    assert over.status_code == 422