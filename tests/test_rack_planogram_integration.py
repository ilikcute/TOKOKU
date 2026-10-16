import pytest
import os
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base, get_db
from app.models import WarehouseStore, RackShelf, Category, Unit, Product, ProductStock, User, Role
from app.auth import get_current_user, require_role
from main import app

TEST_DB_PATH = "test_rack_planogram_temp.db"
TEST_DATABASE_URL = f"sqlite:///{TEST_DB_PATH}"

engine = create_engine(TEST_DATABASE_URL, connect_args={"check_same_thread": False})
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

def override_get_db():
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()

fake_admin_role = Role(id=1, name="Admin")
fake_admin = User(id=1, username="admin", full_name="Admin Test", is_active=True, role=fake_admin_role)

def override_require_admin():
    return fake_admin

client = TestClient(app)

@pytest.fixture(scope="module", autouse=True)
def setup_database():
    Base.metadata.create_all(bind=engine)
    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_current_user] = override_require_admin
    app.dependency_overrides[require_role(["Admin", "Supervisor", "Warehouse"])] = override_require_admin
    app.dependency_overrides[require_role(["Admin", "Supervisor"])] = override_require_admin
    app.dependency_overrides[require_role(["Admin"])] = override_require_admin

    # Setup initial role, user, store, category, and unit
    db = TestingSessionLocal()
    role = Role(id=1, name="Admin")
    admin = User(id=1, username="admin", password_hash="dummy", full_name="Admin Test", is_active=True, role_id=1)
    store = WarehouseStore(id=1, code="TKO-01", name="Toko Utama Test", is_active=True)
    cat = Category(id=1, name="Snack & Makanan Ringan", is_active=True)
    unit = Unit(id=1, code="PCS", name="Pieces", symbol="pcs", is_active=True)
    db.add_all([role, admin, store, cat, unit])
    db.commit()
    db.close()

    yield

    app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=engine)
    engine.dispose()
    if os.path.exists(TEST_DB_PATH):
        try:
            os.remove(TEST_DB_PATH)
        except Exception:
            pass

def test_rack_creation_and_planogram_flow():
    # 1. Create Racks
    res_rack1 = client.post("/api/stores/racks", json={
        "warehouse_store_id": 1,
        "code": "RAK-SNK-01",
        "name": "Rak Snack Display Depan",
        "is_display_rack": True,
        "description": "Lorong 1 Ambalan 1-4"
    })
    assert res_rack1.status_code == 200, res_rack1.text
    rack1_id = res_rack1.json()["id"]

    res_rack2 = client.post("/api/stores/racks", json={
        "warehouse_store_id": 1,
        "code": "RAK-DRK-01",
        "name": "Rak Minuman Dingin",
        "is_display_rack": True,
        "description": "Chiller 1"
    })
    assert res_rack2.status_code == 200, res_rack2.text
    rack2_id = res_rack2.json()["id"]

    # 2. Create Product with rack_id
    prod1_payload = {
        "barcode": "899123456701",
        "name": "Chiki Balls Keju 55g",
        "category_id": 1,
        "unit_id": 1,
        "unit": "PCS",
        "rack_id": rack1_id,
        "buy_price": 5000.0,
        "sell_price": 6500.0,
        "min_display_stock": 10,
        "min_warehouse_stock": 10,
        "max_display_stock": 30,
        "max_warehouse_stock": 100,
        "initial_warehouse_stock": 40,
        "initial_display_stock": 10,
        "initial_display_rack_id": rack1_id,
        "store_id": 1
    }
    res_prod1 = client.post("/api/products", json=prod1_payload)
    assert res_prod1.status_code == 200, res_prod1.text
    p1 = res_prod1.json()
    assert p1["rack_id"] == rack1_id
    assert p1["rack_code"] == "RAK-SNK-01"
    assert p1["rack_name"] == "Rak Snack Display Depan"

    # Create Product 2 in rack1
    prod2_payload = {
        "barcode": "899123456702",
        "name": "Taro Net Seaweed 65g",
        "category_id": 1,
        "unit_id": 1,
        "unit": "PCS",
        "rack_id": rack1_id,
        "buy_price": 4500.0,
        "sell_price": 6000.0,
        "min_display_stock": 8,
        "min_warehouse_stock": 10,
        "store_id": 1
    }
    res_prod2 = client.post("/api/products", json=prod2_payload)
    assert res_prod2.status_code == 200, res_prod2.text

    # Create Product 3 in rack2
    prod3_payload = {
        "barcode": "899123456703",
        "name": "Teh Kotak Melati 300ml",
        "category_id": 1,
        "unit_id": 1,
        "unit": "PCS",
        "rack_id": rack2_id,
        "buy_price": 3000.0,
        "sell_price": 4500.0,
        "min_display_stock": 12,
        "store_id": 1
    }
    res_prod3 = client.post("/api/products", json=prod3_payload)
    assert res_prod3.status_code == 200, res_prod3.text
    p3_id = res_prod3.json()["id"]

    # 3. Test list products with rack filter
    res_filter_rack1 = client.get(f"/api/products?rack_id={rack1_id}")
    assert res_filter_rack1.status_code == 200
    items_r1 = res_filter_rack1.json()
    assert len(items_r1) == 2
    assert all(it["rack_id"] == rack1_id for it in items_r1)

    res_filter_rack2 = client.get(f"/api/products?rack_id={rack2_id}")
    assert res_filter_rack2.status_code == 200
    items_r2 = res_filter_rack2.json()
    assert len(items_r2) == 1
    assert items_r2[0]["barcode"] == "899123456703"

    # 4. Test Rack List with product_count
    res_racks = client.get("/api/stores/racks")
    assert res_racks.status_code == 200
    rack_list = res_racks.json()
    r1_meta = next(r for r in rack_list if r["id"] == rack1_id)
    r2_meta = next(r for r in rack_list if r["id"] == rack2_id)
    assert r1_meta["product_count"] == 2
    assert r2_meta["product_count"] == 1

    # 5. Test Rack Planogram Endpoint
    res_plano1 = client.get(f"/api/stores/racks/{rack1_id}/planogram")
    assert res_plano1.status_code == 200
    plano1 = res_plano1.json()
    assert plano1["rack_id"] == rack1_id
    assert plano1["rack_code"] == "RAK-SNK-01"
    assert plano1["total_products"] == 2
    assert len(plano1["products"]) == 2
    assert plano1["products"][0]["min_display_stock"] >= 5

    # 6. Test Update Product rack_id (move Product 3 to Rack 1)
    res_update = client.put(f"/api/products/{p3_id}", json={
        "rack_id": rack1_id
    })
    assert res_update.status_code == 200
    assert res_update.json()["rack_id"] == rack1_id

    # Verify updated planogram
    res_plano1_updated = client.get(f"/api/stores/racks/{rack1_id}/planogram")
    assert res_plano1_updated.json()["total_products"] == 3


def test_api_client_store_profile_methods():
    from desktop.api_client import APIClient
    from unittest.mock import patch

    c = APIClient("http://testserver")
    with patch.object(c, "request") as mock_req:
        mock_req.return_value = {"id": 1, "name": "Toko Utama Test", "address": "Jl. Merdeka 1", "phone": "08123456"}
        
        # Test get_store
        res_store = c.get_store(1)
        mock_req.assert_called_with("GET", "/api/stores/1")
        assert res_store["name"] == "Toko Utama Test"

        # Test get_store_profile
        res_profile = c.get_store_profile(1)
        mock_req.assert_called_with("GET", "/api/stores/1")
        assert res_profile["address"] == "Jl. Merdeka 1"
