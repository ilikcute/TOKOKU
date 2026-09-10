import pytest
from pydantic import ValidationError
from fastapi.testclient import TestClient

from main import app
from app.schemas import (
    ProductCreate, ProductUpdate,
    StockOpnameRequest, StockOpnameCountBatchRequest, StockOpnameCountItemInput,
    ReplenishmentRequest
)

client = TestClient(app)


# =============================================================================
# REGRESI FAKTA 1.1/1.2: ProductCreate & ProductUpdate menolak nilai negatif
# =============================================================================
def _base_product(**overrides):
    data = {
        "barcode": "9999TEST1",
        "name": "Produk Validasi Negatif",
        "buy_price": 5000.0,
        "sell_price": 6000.0,
        "unit": "PCS",
    }
    data.update(overrides)
    return data


def test_product_create_rejects_negative_values():
    # Harga negatif
    with pytest.raises(ValidationError):
        ProductCreate(**_base_product(buy_price=-1.0))
    with pytest.raises(ValidationError):
        ProductCreate(**_base_product(sell_price=-0.01))

    # Stok min / maks negatif
    with pytest.raises(ValidationError):
        ProductCreate(**_base_product(min_warehouse_stock=-5))
    with pytest.raises(ValidationError):
        ProductCreate(**_base_product(min_display_stock=-2))
    with pytest.raises(ValidationError):
        ProductCreate(**_base_product(max_display_stock=-1))

    # Stok awal negatif
    with pytest.raises(ValidationError):
        ProductCreate(**_base_product(initial_warehouse_stock=-3))
    with pytest.raises(ValidationError):
        ProductCreate(**_base_product(initial_display_stock=-1))

    # Pecahan & minimal order harus > 0
    with pytest.raises(ValidationError):
        ProductCreate(**_base_product(order_fraction=0))
    with pytest.raises(ValidationError):
        ProductCreate(**_base_product(min_order_qty=0))

    # Nol tetap diperbolehkan untuk harga & stok (ge=0), bukan gt
    valid_zero = ProductCreate(**_base_product(buy_price=0.0, sell_price=0.0, min_warehouse_stock=0))
    assert valid_zero.buy_price == 0.0


def test_product_update_rejects_negative_values():
    with pytest.raises(ValidationError):
        ProductUpdate(buy_price=-1.0)
    with pytest.raises(ValidationError):
        ProductUpdate(sell_price=-100)
    with pytest.raises(ValidationError):
        ProductUpdate(min_display_stock=-2)
    with pytest.raises(ValidationError):
        ProductUpdate(order_fraction=0)
    with pytest.raises(ValidationError):
        ProductUpdate(min_order_qty=-1)

    # Kosong / None tetap valid (field opsional)
    empty = ProductUpdate().model_dump()
    assert empty.get("buy_price") is None
    assert empty.get("min_warehouse_stock") is None
    assert ProductUpdate(buy_price=0.0, min_warehouse_stock=0).buy_price == 0.0


def test_product_api_rejects_negative_price_and_stock():
    login = client.post("/api/auth/login", json={"username": "admin", "password": "admin123"})
    assert login.status_code == 200
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    # Create dengan harga jual negatif -> 422 (bukan 200)
    bad = client.post("/api/products", headers=headers, json=_base_product(sell_price=-5000))
    assert bad.status_code == 422

    # Create valid -> 200, ambil id untuk uji Update
    ok = client.post("/api/products", headers=headers, json=_base_product())
    assert ok.status_code == 200
    prod_id = ok.json()["id"]

    # Update negatif -> 422
    upd_bad = client.put(f"/api/products/{prod_id}", headers=headers, json={"min_warehouse_stock": -5})
    assert upd_bad.status_code == 422

    # Update valid -> 200
    upd_ok = client.put(f"/api/products/{prod_id}", headers=headers, json={"min_warehouse_stock": 8})
    assert upd_ok.status_code == 200


# =============================================================================
# REGRESI FAKTA 1.3/1.4: Opname & Replenishment menolak kuantitas negatif
# =============================================================================
def test_stock_opname_and_replenishment_schemas_reject_negative():
    # StockOpnameRequest.actual_qty tidak boleh negatif
    with pytest.raises(ValidationError):
        StockOpnameRequest(product_id=1, store_id=1, actual_qty=-1, notes="negatif")
    # Nol tetap sah (menghitung 0 fisik adalah kondisi valid)
    ok = StockOpnameRequest(product_id=1, store_id=1, actual_qty=0, notes="nol")
    assert ok.actual_qty == 0

    # Input hitung fisik mobile tidak boleh negatif
    with pytest.raises(ValidationError):
        StockOpnameCountBatchRequest(
            items=[StockOpnameCountItemInput(product_id=1, physical_qty_display=-1, physical_qty_warehouse=0)]
        )
    with pytest.raises(ValidationError):
        StockOpnameCountBatchRequest(
            items=[StockOpnameCountItemInput(product_id=1, physical_qty_display=0, physical_qty_warehouse=-2)]
        )

    # ReplenishmentRequest.qty wajib > 0
    with pytest.raises(ValidationError):
        ReplenishmentRequest(product_id=1, store_id=1, target_rack_id=1, qty=0)
    with pytest.raises(ValidationError):
        ReplenishmentRequest(product_id=1, store_id=1, target_rack_id=1, qty=-3)

    # Validasi API: opname satuan dengan actual_qty negatif -> 422
    login = client.post("/api/auth/login", json={"username": "admin", "password": "admin123"})
    assert login.status_code == 200
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    res = client.post(
        "/api/inventory/stock-opname",
        headers=headers,
        json={"product_id": 1, "store_id": 1, "rack_id": None, "actual_qty": -5, "notes": "tes negatif"}
    )
    assert res.status_code == 422