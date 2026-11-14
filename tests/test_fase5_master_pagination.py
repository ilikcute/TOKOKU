import pytest
from datetime import date
from fastapi.testclient import TestClient

from main import app
from app.database import get_db
from app.models import (
    WarehouseStore, Supplier, User, Product,
    Customer, CustomerTierEnum,
    Category, Unit, RackShelf,
    Promotion, PromotionTypeEnum,
)

client = TestClient(app)


@pytest.fixture
def fase5_scope():
    """Seed master data khusus Batch C (customers/suppliers/promos/categories/units/racks)."""
    db = next(get_db())
    store = WarehouseStore(code="TST-F5-STORE", name="Toko Test Fase 5")
    db.add(store)
    db.flush()
    supplier = Supplier(
        code="TST-F5-SUP", name="Supplier Master Fase 5",
        payment_terms_days=30, is_pkp=True,
    )
    db.add(supplier)
    db.flush()
    admin = db.query(User).filter(User.username == "admin").first()
    assert admin is not None

    cat = Category(name="Kategori Fase 5 Unik", description="kata-kunci-unik-kategori")
    db.add(cat)
    db.flush()
    unit = Unit(code="F5-PCS", name="Pieces Fase 5", symbol="fspc", description="kata-kunci-unik-satuan")
    db.add(unit)
    db.flush()

    prod = Product(
        sku="TSTF500001", code="TSTF500001", barcode="899F50000001",
        name="Barang Unik Fase 5 A", unit="F5-PCS", buy_price=10000, sell_price=15000,
        supplier_id=supplier.id, category_id=cat.id,
    )
    db.add(prod)
    db.flush()

    cust_active = Customer(
        code="CUST-F5-0001", name="Pelanggan Unik Fase 5 Aktif",
        phone="081100000001", tier=CustomerTierEnum.GOLD, city="Bandung",
        points_balance=120, total_spent=250000, total_transactions=7,
        is_active=True,
    )
    cust_inactive = Customer(
        code="CUST-F5-0002", name="Pelanggan Unik Fase 5 Nonaktif",
        phone="081100000002", tier=CustomerTierEnum.REGULAR, city="Sukabumi",
        is_active=False,
    )
    db.add_all([cust_active, cust_inactive])
    db.flush()

    rack_disp = RackShelf(
        code="RAK-F5-01", name="Rak Display Fase 5",
        warehouse_store_id=store.id, is_display_rack=True,
        description="kata-kunci-unik-rak",
    )
    rack_wh = RackShelf(
        code="RAK-F5-02", name="Rak Gudang Fase 5",
        warehouse_store_id=store.id, is_display_rack=False,
    )
    db.add_all([rack_disp, rack_wh])
    db.flush()

    promo_active = Promotion(
        code="P-F5-0001", name="Promo Unik Fase 5 Aktif",
        promo_type=PromotionTypeEnum.BUY_X_GET_Y,
        product_id=prod.id, reward_product_id=prod.id, reward_qty=1,
        discount_percent=0.0, min_purchase_qty=2, is_active=True,
    )
    promo_inactive = Promotion(
        code="P-F5-0002", name="Promo Unik Fase 5 Nonaktif",
        promo_type=PromotionTypeEnum.MIN_PURCHASE,
        discount_percent=10.0, min_purchase_amount=50000, is_active=False,
    )
    db.add_all([promo_active, promo_inactive])
    db.commit()

    yield {
        "store": store, "supplier": supplier, "admin": admin, "prod": prod,
        "cat": cat, "unit": unit,
        "cust_active": cust_active, "cust_inactive": cust_inactive,
        "rack_disp": rack_disp, "rack_wh": rack_wh,
        "promo_active": promo_active, "promo_inactive": promo_inactive,
    }

    for m in (promo_active, promo_inactive):
        db.delete(m)
    for m in (rack_disp, rack_wh):
        db.delete(m)
    for m in (cust_active, cust_inactive):
        db.delete(m)
    db.delete(prod)
    db.delete(unit)
    db.delete(cat)
    db.delete(supplier)
    db.delete(store)
    db.commit()
    db.close()


def _admin_headers():
    login = client.post("/api/auth/login", json={"username": "admin", "password": "admin123"})
    assert login.status_code == 200, login.text
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


# =============================================================
# 5.1 — /api/customers: q + tier + is_active (None = both) + sort + pagination
# =============================================================
def test_customers_q_tier_active_sort_pagination(fase5_scope):
    c_a = fase5_scope["cust_active"]
    c_i = fase5_scope["cust_inactive"]
    headers = _admin_headers()

    both = client.get("/api/customers", headers=headers)
    assert both.status_code == 200
    ids = [i["id"] for i in both.json()]
    assert c_a.id in ids and c_i.id in ids

    active_only = client.get("/api/customers", headers=headers, params={"is_active": "true"})
    assert active_only.status_code == 200
    assert c_a.id in [i["id"] for i in active_only.json()]
    assert c_i.id not in [i["id"] for i in active_only.json()]

    inactive_only = client.get("/api/customers", headers=headers, params={"is_active": "false"})
    assert inactive_only.status_code == 200
    assert c_i.id in [i["id"] for i in inactive_only.json()]
    assert c_a.id not in [i["id"] for i in inactive_only.json()]

    by_q = client.get("/api/customers", headers=headers, params={"q": "Pelanggan Unik Fase 5"})
    assert by_q.status_code == 200
    assert any(i["id"] == c_a.id for i in by_q.json())

    by_tier = client.get("/api/customers", headers=headers, params={"tier": "GOLD"})
    assert by_tier.status_code == 200
    assert any(i["id"] == c_a.id for i in by_tier.json())

    by_sort = client.get("/api/customers", headers=headers, params={"sort_by": "points", "sort_dir": "desc"})
    assert by_sort.status_code == 200
    assert by_sort.json()[0]["points_balance"] >= 120

    paged = client.get("/api/customers", headers=headers, params={"page": 1, "limit": 2})
    assert paged.status_code == 200
    body = paged.json()
    assert isinstance(body, dict)
    assert "total_count" in body and "items" in body

    over = client.get("/api/customers", headers=headers, params={"limit": 501})
    assert over.status_code == 422


# =============================================================
# 5.2 — /api/procurement/suppliers: q + is_pkp + terms_mode + pagination
# =============================================================
def test_suppliers_q_pkp_terms_pagination(fase5_scope):
    supplier = fase5_scope["supplier"]
    headers = _admin_headers()

    by_q = client.get("/api/procurement/suppliers", headers=headers, params={"q": "Master Fase 5"})
    assert by_q.status_code == 200
    items = by_q.json() if isinstance(by_q.json(), list) else by_q.json().get("items", [])
    assert any(i["id"] == supplier.id for i in items)
    assert all("product_count" in i and "active_po_count" in i for i in items)

    by_pkp = client.get("/api/procurement/suppliers", headers=headers, params={"is_pkp": "true"})
    assert by_pkp.status_code == 200
    assert any(i["id"] == supplier.id for i in by_pkp.json())

    by_terms = client.get("/api/procurement/suppliers", headers=headers, params={"terms_mode": "TEMPO"})
    assert by_terms.status_code == 200
    assert any(i["id"] == supplier.id for i in by_terms.json())

    no_terms = client.get("/api/procurement/suppliers", headers=headers, params={"terms_mode": "CASH"})
    assert no_terms.status_code == 200
    assert all(i["payment_terms_days"] == 0 for i in no_terms.json())

    paged = client.get("/api/procurement/suppliers", headers=headers, params={"page": 1, "limit": 2})
    assert paged.status_code == 200
    body = paged.json()
    assert isinstance(body, dict)
    assert "total_count" in body and "items" in body
    assert all("product_count" in i for i in body["items"])

    over = client.get("/api/procurement/suppliers", headers=headers, params={"limit": 501})
    assert over.status_code == 422


# =============================================================
# 5.3 — /api/products/promotions/list: q + promo_type + is_active + pagination
# =============================================================
def test_promotions_q_type_active_pagination(fase5_scope):
    promo_a = fase5_scope["promo_active"]
    promo_i = fase5_scope["promo_inactive"]
    headers = _admin_headers()

    by_q = client.get("/api/products/promotions/list", headers=headers, params={"q": "Barang Unik Fase 5"})
    assert by_q.status_code == 200
    assert any(i["id"] == promo_a.id for i in by_q.json())

    by_type = client.get("/api/products/promotions/list", headers=headers, params={"promo_type": "BUY_X_GET_Y"})
    assert by_type.status_code == 200
    assert any(i["id"] == promo_a.id for i in by_type.json())

    active = client.get("/api/products/promotions/list", headers=headers, params={"is_active": "true"})
    assert active.status_code == 200
    assert any(i["id"] == promo_a.id for i in active.json())
    assert all(i["id"] != promo_i.id for i in active.json())

    # Default tanpa is_active = semua status (dipakai filter "Semua Status" di UI master)
    all_status = client.get("/api/products/promotions/list", headers=headers)
    assert any(i["id"] == promo_i.id for i in all_status.json())

    inactive = client.get("/api/products/promotions/list", headers=headers, params={"is_active": "false"})
    assert inactive.status_code == 200
    assert any(i["id"] == promo_i.id for i in inactive.json())

    paged = client.get("/api/products/promotions/list", headers=headers, params={"page": 1, "limit": 2})
    assert paged.status_code == 200
    body = paged.json()
    assert isinstance(body, dict)
    assert "total_count" in body and "items" in body

    over = client.get("/api/products/promotions/list", headers=headers, params={"limit": 501})
    assert over.status_code == 422


# =============================================================
# 5.4 — /api/products/categories: q + is_active + pagination
# =============================================================
def test_categories_q_active_pagination(fase5_scope):
    cat = fase5_scope["cat"]
    headers = _admin_headers()

    by_q = client.get("/api/products/categories", headers=headers, params={"q": "kata-kunci-unik-kategori"})
    assert by_q.status_code == 200
    assert any(i["id"] == cat.id for i in by_q.json())

    active = client.get("/api/products/categories", headers=headers)
    assert active.status_code == 200
    assert any(i["id"] == cat.id for i in active.json())

    paged = client.get("/api/products/categories", headers=headers, params={"page": 1, "limit": 2})
    assert paged.status_code == 200
    body = paged.json()
    assert isinstance(body, dict)
    assert "total_count" in body and "items" in body

    over = client.get("/api/products/categories", headers=headers, params={"limit": 501})
    assert over.status_code == 422


# =============================================================
# 5.5 — /api/products/units: q + is_active + pagination
# =============================================================
def test_units_q_active_pagination(fase5_scope):
    unit = fase5_scope["unit"]
    headers = _admin_headers()

    by_q = client.get("/api/products/units", headers=headers, params={"q": "kata-kunci-unik-satuan"})
    assert by_q.status_code == 200
    assert any(i["id"] == unit.id for i in by_q.json())

    active = client.get("/api/products/units", headers=headers)
    assert active.status_code == 200
    assert any(i["id"] == unit.id for i in active.json())

    paged = client.get("/api/products/units", headers=headers, params={"page": 1, "limit": 2})
    assert paged.status_code == 200
    body = paged.json()
    assert isinstance(body, dict)
    assert "total_count" in body and "items" in body

    over = client.get("/api/products/units", headers=headers, params={"limit": 501})
    assert over.status_code == 422


# =============================================================
# 5.6 — /api/stores/racks: q + is_display_rack + pagination
# =============================================================
def test_racks_q_type_pagination(fase5_scope):
    store = fase5_scope["store"]
    rack_d = fase5_scope["rack_disp"]
    rack_w = fase5_scope["rack_wh"]
    headers = _admin_headers()

    by_q = client.get("/api/stores/racks", headers=headers, params={"q": "kata-kunci-unik-rak"})
    assert by_q.status_code == 200
    assert any(i["id"] == rack_d.id for i in by_q.json())

    display = client.get("/api/stores/racks", headers=headers, params={"store_id": store.id, "is_display_rack": "true"})
    assert display.status_code == 200
    assert any(i["id"] == rack_d.id for i in display.json())
    assert all(i["is_display_rack"] for i in display.json())

    warehouse = client.get("/api/stores/racks", headers=headers, params={"store_id": store.id, "is_display_rack": "false"})
    assert warehouse.status_code == 200
    assert any(i["id"] == rack_w.id for i in warehouse.json())

    paged = client.get("/api/stores/racks", headers=headers, params={"store_id": store.id, "page": 1, "limit": 2})
    assert paged.status_code == 200
    body = paged.json()
    assert isinstance(body, dict)
    assert "total_count" in body and "items" in body
    assert all("product_count" in i for i in body["items"])

    over = client.get("/api/stores/racks", headers=headers, params={"limit": 501})
    assert over.status_code == 422