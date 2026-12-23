"""
⚡ PPN-001 FASE 3 — Uji sisi klien: tarif dari server, total kasir, dan struk.

Yang diuji:
  • Endpoint GET /api/settings/ppn sebagai sumber tunggal tarif bagi klien
  • Penanda is_taxable ikut terkirim di jalur scan & pencarian kasir
  • Total tagihan di layar kasir: memakai angka OTORITATIF server bila tersedia,
    dan perkiraan lokal yang tidak pernah lebih rendah bila belum tersedia
  • Baris DPP / PPN / NPWP / rincian PPN hadiah pada struk
  • Porsi PPN barang hadiah tetap terbaca saat cetak ulang (jalur tersimpan)
"""
import os
import time
import uuid

import pytest
import tkinter as tk
from fastapi.testclient import TestClient
from unittest.mock import MagicMock, patch

from main import app
from app.database import get_db
from app.config import settings
from app.models import (
    Category, Product, ProductStock, ShiftLog, ShiftStatusEnum, User,
    WarehouseStore, Transaction, TransactionDetail,
)

client = TestClient(app)

# Tag unik per proses. Dijaga RINGKAS (maks 10 karakter) karena
# ShiftLog.register_no bertipe String(20) dan dipakai sebagai "REG-PPN3-<tag>".
RUN_TAG = f"{os.getpid() % 1000}-{int(time.time()) % 1000000}"
PPN_11 = 11.0


@pytest.fixture(scope="module")
def admin_headers():
    res = client.post("/api/auth/login", json={"username": "admin", "password": "admin123"})
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


# ---------------------------------------------------------------------------
# 1. Endpoint konfigurasi PPN (sumber tunggal tarif bagi klien)
# ---------------------------------------------------------------------------
def test_endpoint_ppn_nonaktif_saat_tarif_nol(admin_headers):
    res = client.get("/api/settings/ppn", headers=admin_headers)
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["ppn_rate"] == 0.0
    assert body["ppn_active"] is False
    assert body["price_includes_tax"] is False


def test_endpoint_ppn_aktif_mengikuti_tarif_server(admin_headers, monkeypatch):
    monkeypatch.setattr(settings, "PPN_RATE", PPN_11)
    body = client.get("/api/settings/ppn", headers=admin_headers).json()
    assert body["ppn_rate"] == PPN_11
    assert body["ppn_active"] is True


def test_endpoint_ppn_butuh_autentikasi():
    res = client.get("/api/settings/ppn")
    assert res.status_code in (401, 403)


# ---------------------------------------------------------------------------
# 2. Penanda is_taxable di jalur kasir
# ---------------------------------------------------------------------------
@pytest.fixture(scope="module")
def produk_scan():
    db = next(get_db())
    store = db.query(WarehouseStore).first()
    cat = db.query(Category).filter(Category.name == f"KAT-PPN3-{RUN_TAG}").first()
    if not cat:
        cat = Category(name=f"KAT-PPN3-{RUN_TAG}", default_is_taxable=True)
        db.add(cat)
        db.commit()
        db.refresh(cat)

    def _mk(suffix, is_taxable):
        p = db.query(Product).filter(Product.barcode == f"PPN3-BC-{suffix}-{RUN_TAG}").first()
        if p:
            return p
        p = Product(
            code=f"PPN3-{suffix}-{RUN_TAG}", sku=f"PPN3-SKU-{suffix}-{RUN_TAG}",
            barcode=f"PPN3-BC-{suffix}-{RUN_TAG}", name=f"Produk Fase3 {suffix}",
            category_id=cat.id, buy_price=5000.0, sell_price=10000.0, unit="PCS",
            is_taxable=is_taxable, is_active=True,
        )
        db.add(p)
        db.commit()
        db.refresh(p)
        db.add(ProductStock(product_id=p.id, warehouse_store_id=store.id,
                            rack_shelf_id=None, stock_qty=100))
        db.commit()
        return p

    yield {"store_id": int(store.id), "taxable": _mk("TAX", True), "non_taxable": _mk("NON", False)}


def test_scan_produk_mengirim_penanda_ppn(produk_scan, admin_headers):
    taxable = produk_scan["taxable"]
    non_taxable = produk_scan["non_taxable"]

    res = client.get("/api/pos/scan", params={"code": taxable.barcode, "store_id": produk_scan["store_id"]},
                     headers=admin_headers)
    assert res.status_code == 200, res.text
    assert res.json()["is_taxable"] is True

    res2 = client.get("/api/pos/scan", params={"code": non_taxable.barcode, "store_id": produk_scan["store_id"]},
                      headers=admin_headers)
    assert res2.status_code == 200, res2.text
    assert res2.json()["is_taxable"] is False


def test_pencarian_ringan_produk_mengirim_penanda_ppn(produk_scan, admin_headers):
    res = client.get("/api/products/search", params={"q": f"PPN3-SKU-TAX-{RUN_TAG}"}, headers=admin_headers)
    assert res.status_code == 200, res.text
    rows = res.json()
    assert rows, "Produk uji tidak ditemukan lewat pencarian ringan"
    assert rows[0]["is_taxable"] is True


# ---------------------------------------------------------------------------
# 3. Total tagihan di layar kasir
# ---------------------------------------------------------------------------
@pytest.fixture
def pos_view():
    root = None
    try:
        root = tk.Tk()
        root.withdraw()
    except Exception:
        pytest.skip("Tkinter display not available")

    from desktop.views.pos_view import POSView

    mock_app = MagicMock()
    mock_app.active_shift = {"id": 1, "status": "OPEN", "register_no": "REG-01", "shift_number": 1}
    mock_app.current_user = {"full_name": "Kasir Uji", "role": "Cashier"}

    with patch("desktop.views.pos_view.api_client.get_products", return_value=[]), \
         patch("desktop.views.pos_view.api_client.get_promotions", return_value=[]), \
         patch("desktop.views.pos_view.api_client.get_customers", return_value=[]):
        view = POSView(root, mock_app)

    yield view

    try:
        view.destroy()
    except Exception:
        pass
    try:
        root.destroy()
    except Exception:
        pass


def _cart_item(is_taxable, qty=2, price=10000.0, is_reward=False, discount=0.0):
    return {
        "product_id": 1, "barcode": "X", "name": "Uji", "unit": "PCS",
        "sell_price": price, "rack_shelf_id": None, "qty": qty,
        "discount_amount": discount, "is_reward": is_reward, "is_taxable": is_taxable,
    }


def test_total_kasir_tanpa_ppn_sama_seperti_sebelumnya(pos_view):
    pos_view.ppn_rate = 0.0
    pos_view.cart = [_cart_item(is_taxable=True)]
    assert pos_view._get_grand_total() == 20000.0


def test_total_kasir_menambahkan_ppn_untuk_produk_kena_ppn(pos_view):
    pos_view.ppn_rate = PPN_11
    pos_view.cart = [_cart_item(is_taxable=True)]
    # 2 x 10.000 = 20.000 + PPN 11% = 22.200
    assert pos_view._get_grand_total() == 22200.0
    dpp, tax = pos_view._estimate_tax_local()
    assert dpp == 20000.0
    assert tax == 2200.0


def test_total_kasir_tidak_menambah_ppn_untuk_produk_bebas_pajak(pos_view):
    pos_view.ppn_rate = PPN_11
    pos_view.cart = [_cart_item(is_taxable=False)]
    assert pos_view._get_grand_total() == 20000.0
    assert pos_view._estimate_tax_local() == (0.0, 0.0)


def test_barang_hadiah_memakai_nilai_pasar_untuk_ppn(pos_view):
    pos_view.ppn_rate = PPN_11
    pos_view.cart = [_cart_item(is_taxable=True, qty=1, price=25000.0, is_reward=True, discount=25000.0)]
    dpp, tax = pos_view._estimate_tax_local()
    assert dpp == 25000.0, "Dasar pajak barang hadiah = nilai pasar (bruto)"
    assert tax == 2750.0
    assert pos_view._get_grand_total() == 2750.0


def test_perkiraan_lokal_inklusif_menyertakan_ppn_hadiah_sama_dengan_server(pos_view):
    """Harga inklusif + hadiah BOGO: estimasi lokal = angka server (38.696,43), bukan 38.000."""
    pos_view.ppn_rate = 12.0
    pos_view.price_includes_tax = True
    pos_view.server_pricing_valid = False
    pos_view.cart = [
        _cart_item(is_taxable=True, qty=3, price=10000.0),
        _cart_item(is_taxable=True, qty=1, price=8000.0),
        _cart_item(is_taxable=True, qty=1, price=6500.0, is_reward=True, discount=6500.0),
    ]
    assert pos_view._estimate_tax_on_rewards_local() == 696.43
    assert pos_view._get_grand_total() == pytest.approx(38696.43, abs=0.01)


def test_angka_server_menang_atas_perkiraan_lokal(pos_view):
    pos_view.ppn_rate = PPN_11
    pos_view.cart = [_cart_item(is_taxable=True)]
    # Perkiraan lokal = 22.200; angka server berbeda (mis. karena alokasi diskon nota)
    pos_view.server_pricing = {
        "subtotal": 20000.0, "total_discount": 5000.0,
        "dpp": 15000.0, "tax": 1650.0, "grand_total": 16650.0,
    }
    pos_view.server_pricing_valid = True
    assert pos_view._get_grand_total() == 16650.0

    # Begitu keranjang berubah, total server tidak lagi dianggap segar
    pos_view._schedule_server_preview_sync()
    assert pos_view.server_pricing_valid is False
    assert pos_view._get_grand_total() == 22200.0


def test_perkiraan_lokal_tidak_pernah_lebih_rendah_dari_sebelumnya(pos_view):
    """Tanpa tarif yang diketahui, total tidak boleh berubah dari perilaku lama."""
    pos_view.ppn_rate = 0.0
    pos_view.server_pricing = None
    pos_view.server_pricing_valid = False
    pos_view.cart = [
        _cart_item(is_taxable=True, qty=3, price=5000.0),
        _cart_item(is_taxable=False, qty=1, price=7000.0, discount=1000.0),
    ]
    # 15.000 + 7.000 - 1.000 = 21.000 (persis rumus lama)
    assert pos_view._get_grand_total() == 21000.0


# ---------------------------------------------------------------------------
# 4. Struk: NPWP, DPP, PPN, dan rincian PPN hadiah
# ---------------------------------------------------------------------------
from desktop.receipt_formatter import ReceiptFormatter  # noqa: E402


def _struk(**overrides):
    data = {
        "store_name": "TOKO UJI",
        "transaction_no": "TRX-UJI-1",
        "created_at": "2026-10-11 10:00:00",
        "cashier_name": "Kasir",
        "customer_name": "Umum",
        "items": [{"name": "Barang", "qty": 1, "sell_price": 100000, "discount_amount": 0, "subtotal": 100000}],
        "subtotal": 100000.0,
        "discount_promo": 0.0,
        "grand_total": 100000.0,
        "payment_method": "CASH",
        "pay_amount": 100000.0,
        "change_amount": 0.0,
    }
    data.update(overrides)
    return data


def test_struk_tanpa_ppn_tidak_berubah():
    text = ReceiptFormatter.format_sale_receipt(_struk(), width=38, template={"col_width": 38, "store_name": "TOKO UJI"})
    assert "PPN" not in text
    assert "DPP" not in text


def test_struk_menampilkan_dpp_dan_ppn():
    data = _struk(dpp=100000.0, tax=11000.0, grand_total=111000.0, pay_amount=111000.0)
    text = ReceiptFormatter.format_sale_receipt(data, width=38, template={"col_width": 38, "store_name": "TOKO UJI"})
    assert "DPP" in text
    assert "PPN" in text
    assert "111.000" in text


def test_struk_menampilkan_npwp_toko():
    tmpl = {"col_width": 38, "store_name": "TOKO UJI", "header_npwp": "01.234.567.8-091.000"}
    text = ReceiptFormatter.format_sale_receipt(_struk(), width=38, template=tmpl)
    assert "NPWP" in text
    assert "01.234.567.8-091.000" in text


def test_struk_menampilkan_rincian_ppn_barang_hadiah():
    data = _struk(subtotal=25000.0, discount_promo=25000.0, dpp=25000.0, tax=2750.0,
                  tax_on_rewards=2750.0, grand_total=2750.0, pay_amount=2750.0)
    text = ReceiptFormatter.format_sale_receipt(data, width=38, template={"col_width": 38, "store_name": "TOKO UJI"})
    assert "PPN" in text
    assert "hadiah" in text


# ---------------------------------------------------------------------------
# 5. Porsi PPN barang hadiah pada transaksi tersimpan (cetak ulang)
# ---------------------------------------------------------------------------
def test_ppn_barang_hadiah_terbaca_saat_cetak_ulang(produk_scan, admin_headers, monkeypatch):
    """Jalur tersimpan tidak menyimpan penanda hadiah, jadi polanya harus dikenali."""
    from app.config import settings as _settings
    monkeypatch.setattr(_settings, "PPN_RATE", PPN_11)

    db = next(get_db())
    store = db.query(WarehouseStore).first()
    admin = db.query(User).filter(User.username == "admin").first()
    shift = ShiftLog(
        user_id=admin.id, store_id=store.id, register_no=f"REG-PPN3-{RUN_TAG}",
        shift_number=1, initial_cash_float=100000.0,
        start_time=__import__("datetime").datetime.now(), status=ShiftStatusEnum.OPEN,
    )
    db.add(shift)
    db.commit()
    db.refresh(shift)

    try:
        prod = produk_scan["taxable"]
        from app.models import Promotion, PromotionTypeEnum
        from app.routers.pos_router import invalidate_promo_cache
        promo = Promotion(
            code=f"BOGO-TAX3-{RUN_TAG}",
            name="BOGO Hadiah Taxable Test Fase 3",
            promo_type=PromotionTypeEnum.BUY_X_GET_Y,
            product_id=int(prod.id),
            reward_product_id=int(prod.id),
            min_purchase_qty=1,
            reward_qty=1,
            target_tier="ALL",
            start_date=__import__("datetime").date.today(),
            end_date=__import__("datetime").date.today() + __import__("datetime").timedelta(days=7),
            is_active=True
        )
        db.add(promo)
        db.commit()
        db.refresh(promo)
        invalidate_promo_cache()

        payload = {
            "idempotency_key": str(uuid.uuid4()),
            "shift_id": int(shift.id),
            "store_id": int(store.id),
            "customer_name": "Umum",
            "payment_method": "CASH",
            "pay_amount": 10_000_000.0,
            "items": [
                {
                    "product_id": int(prod.id), "qty": 1, "sell_price": float(prod.sell_price),
                    "discount_amount": 0.0, "is_reward": False,
                },
                {
                    "product_id": int(prod.id), "qty": 1, "sell_price": float(prod.sell_price),
                    "discount_amount": float(prod.sell_price), "is_reward": True, "reward_promo_id": promo.id,
                }
            ],
        }
        res = client.post("/api/pos/checkout", json=payload, headers=admin_headers)
        assert res.status_code == 200, res.text
        receipt = res.json()["receipt"]

        expected_reward_tax = round(float(prod.sell_price) * 0.11, 2)
        assert receipt["tax_on_rewards"] == expected_reward_tax
        assert receipt["grand_total"] == float(prod.sell_price) + round(float(prod.sell_price) * 2 * 0.11, 2)

        reprint = client.get(f"/api/pos/transactions/{receipt['transaction_no']}", headers=admin_headers)
        assert reprint.status_code == 200, reprint.text
        assert reprint.json()["tax_on_rewards"] == expected_reward_tax
    finally:
        try:
            if "promo" in locals() and promo:
                db.delete(promo)
                db.commit()
                invalidate_promo_cache()
        except Exception:
            pass
        shift.status = ShiftStatusEnum.CLOSED
        db.commit()
        monkeypatch.setattr(_settings, "PPN_RATE", 0.0)
