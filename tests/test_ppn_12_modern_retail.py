"""
Uji komprehensif implementasi PPN 12% dan format struk Ritel Modern (Indomaret/Alfamart Style).
Memastikan:
  1. Perhitungan Tax-Inclusive: Konsumen membayar bulat sesuai harga rak (tidak ada penambahan PPN di kasir).
  2. Ekstraksi fiskal DPP & PPN: DPP = Net / 1.12, PPN = Net - DPP.
  3. Format cetakan struk thermal modern:
     - TOTAL AKHIR
     - NON TUNAI / TUNAI
     - ANDA HEMAT (bila ada voucher/diskon)
     - PPN : DPP= ... PPN= ...
     - HARGA JUAL : ... (DPP kotor sebelum voucher)
"""
import uuid
import pytest
from decimal import Decimal
from fastapi.testclient import TestClient

from main import app
from app.config import settings
from app.routers.pos_router import calculate_cart_pricing_and_stock
from app.database import get_db
from app.models import Product, WarehouseStore
from app.schemas import CartItemSchema
from desktop.receipt_formatter import ReceiptFormatter

client = TestClient(app)


@pytest.fixture(scope="module")
def admin_headers():
    res = client.post("/api/auth/login", json={"username": "admin", "password": "admin123"})
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def test_endpoint_settings_ppn_12_dan_tax_inclusive(admin_headers, monkeypatch):
    monkeypatch.setattr(settings, "PPN_RATE", 12.0)
    monkeypatch.setattr(settings, "PRICE_INCLUDES_TAX", True)

    res = client.get("/api/settings/ppn", headers=admin_headers)
    assert res.status_code == 200
    data = res.json()
    assert data["ppn_rate"] == 12.0
    assert data["ppn_active"] is True
    assert data["price_includes_tax"] is True


def test_perhitungan_pricing_tax_inclusive_12_persen(monkeypatch):
    monkeypatch.setattr(settings, "PPN_RATE", 12.0)
    monkeypatch.setattr(settings, "PRICE_INCLUDES_TAX", True)

    db = next(get_db())
    store = db.query(WarehouseStore).first()
    prod = Product(
        name=f"ANTANGIN-{uuid.uuid4().hex[:6]}",
        barcode=f"BAR-{uuid.uuid4().hex[:8]}",
        sku=f"SKU-{uuid.uuid4().hex[:8]}",
        sell_price=23500.0,
        buy_price=15000.0,
        is_taxable=True,
        is_active=True
    )
    db.add(prod)
    db.commit()
    db.refresh(prod)

    from app.models import Promotion, PromotionTypeEnum
    from app.routers.pos_router import invalidate_promo_cache
    promo = Promotion(
        code=f"VOUCHER-{uuid.uuid4().hex[:6]}",
        name="Voucher Hemat",
        promo_type=PromotionTypeEnum.DIRECT_DISCOUNT,
        product_id=prod.id,
        discount_amount=4500.0,
        is_active=True,
        floor_price_protection=False
    )
    db.add(promo)
    db.commit()
    invalidate_promo_cache()

    # Simulasi keranjang: Antangin harga rak 23.500, voucher 4.500
    cart_items = [
        CartItemSchema(
            product_id=prod.id,
            qty=1,
            sell_price=23500.0,
            discount_amount=4500.0,
            is_reward=False
        )
    ]

    # Hitung via fungsi pricing server
    res = calculate_cart_pricing_and_stock(
        db=db,
        items=cart_items,
        store_id=store.id,
        customer_name="Umum"
    )

    # 1. Grand total harus bulat 19.000 (tidak ada tambahan PPN di atas harga rak)
    assert float(res["grand_total"]) == 19000.0

    # 2. DPP murni 12% dari Net setelah diskon = 19.000 / 1.12 = 16.964,29
    assert float(res["dpp"]) == 16964.29
    assert round(float(res["dpp"])) == 16964

    # 3. PPN murni 12% = 19.000 - 16.964,29 = 2.035,71
    assert float(res["tax"]) == 2035.71
    assert round(float(res["tax"])) == 2036

    # 4. Gross DPP = 23.500 / 1.12 = 20.982,14
    assert float(res["gross_dpp"]) == 20982.14
    assert round(float(res["gross_dpp"])) == 20982


def test_format_struk_ritel_modern_sesuai_spesifikasi():
    receipt_data = {
        "store_name": "TOKOKU RETAIL INDO",
        "store_address": "Jl. Merdeka No. 45",
        "transaction_no": "TRX-20261013-001",
        "created_at": "2026-10-13 10:15:00",
        "cashier_name": "Amand",
        "customer_name": "Umum",
        "items": [
            {
                "name": "ANTANGIN JRG 5X15ML",
                "qty": 1,
                "sell_price": 23500,
                "discount_amount": 4500,
                "subtotal": 19000
            }
        ],
        "subtotal": 23500.0,
        "discount_promo": 4500.0,
        "dpp": 19407.0,
        "gross_dpp": 21171.0,
        "tax": 2329.0,
        "grand_total": 19000.0,
        "payment_method": "NON TUNAI",
        "pay_amount": 19000.0,
        "change_amount": 0.0,
        "price_includes_tax": True
    }

    tmpl = {
        "col_width": 38,
        "store_name": "TOKOKU RETAIL INDO",
        "show_item_discount": True
    }

    text = ReceiptFormatter.format_sale_receipt(receipt_data, width=38, template=tmpl)

    # Verifikasi baris kunci sesuai struk ritel modern (angka persis dari lampiran struk user)
    assert "TOTAL AKHIR" in text
    assert "19.000" in text
    assert "NON TUNAI" in text
    assert "ANDA HEMAT" in text
    assert "4.500" in text
    assert "DPP= 19.407" in text
    assert "PPN= 2.329" in text
    assert "HARGA JUAL : 21.171" in text
