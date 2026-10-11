"""
⚡ PPN-001 FASE 1 — Uji penanda kena PPN pada master data (produk & kategori).

Fase 1 hanya mengubah DATA MASTER. Uji terakhir pada berkas ini secara eksplisit
menjaga agar perhitungan transaksi (preview checkout) TIDAK berubah — PPN baru
aktif pada Fase 2 lewat settings.PPN_RATE.
"""
import os
import time

import pytest
import tkinter as tk
from fastapi.testclient import TestClient
from unittest.mock import MagicMock, patch

from main import app
from app.database import get_db
from app.models import Category, Product, WarehouseStore

client = TestClient(app)

RUN_TAG = f"{os.getpid()}-{int(time.time()) % 1000000}"


@pytest.fixture(scope="module")
def admin_headers():
    res = client.post("/api/auth/login", json={"username": "admin", "password": "admin123"})
    assert res.status_code == 200, f"Login admin gagal: {res.text}"
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


@pytest.fixture(scope="module")
def store_id():
    db = next(get_db())
    store = db.query(WarehouseStore).first()
    assert store is not None, "Butuh minimal satu store dari seed data"
    return int(store.id)


def _make_category(headers, name_suffix, default_is_taxable):
    payload = {
        "name": f"KAT-PPN-{name_suffix}-{RUN_TAG}",
        "description": "Kategori uji PPN Fase 1",
        "default_is_taxable": default_is_taxable,
    }
    res = client.post("/api/products/categories", json=payload, headers=headers)
    assert res.status_code in (200, 201), res.text
    return res.json()


def _make_product(headers, store_id, cat_id, suffix, is_taxable=None, sell_price=10000.0):
    payload = {
        "barcode": f"PPN1-{suffix}-{RUN_TAG}",
        "name": f"Produk Uji PPN {suffix} {RUN_TAG}",
        "buy_price": 8000.0,
        "sell_price": sell_price,
        "unit": "PCS",
        "category_id": cat_id,
        "store_id": store_id,
        "initial_warehouse_stock": 50,
    }
    if is_taxable is not None:
        payload["is_taxable"] = is_taxable
    res = client.post("/api/products", json=payload, headers=headers)
    assert res.status_code in (200, 201), res.text
    return res.json()


# ---------------------------------------------------------------------------
# KATEGORI
# ---------------------------------------------------------------------------
def test_kategori_default_ppn_tersimpan_dan_terbaca(admin_headers):
    """Kategori baru menyimpan default_is_taxable dan mengembalikannya di daftar."""
    created = _make_category(admin_headers, "NONTAX", default_is_taxable=False)
    assert created["default_is_taxable"] is False

    res = client.get("/api/products/categories", params={"limit": 500}, headers=admin_headers)
    assert res.status_code == 200
    body = res.json()
    items = body["items"] if isinstance(body, dict) else body
    found = next((c for c in items if c["id"] == created["id"]), None)
    assert found is not None, "Kategori baru tidak muncul di daftar"
    assert found["default_is_taxable"] is False


def test_kategori_default_ppn_dapat_diubah(admin_headers):
    created = _make_category(admin_headers, "EDIT", default_is_taxable=False)

    res = client.put(
        f"/api/products/categories/{created['id']}",
        json={"default_is_taxable": True},
        headers=admin_headers,
    )
    assert res.status_code == 200, res.text
    assert res.json()["default_is_taxable"] is True


def test_kategori_tanpa_default_ppn_dianggap_kena_ppn(admin_headers):
    """Kompatibilitas mundur: payload lama tanpa default_is_taxable -> default True."""
    res = client.post(
        "/api/products/categories",
        json={"name": f"KAT-PPN-LEGACY-{RUN_TAG}", "description": "payload lama"},
        headers=admin_headers,
    )
    assert res.status_code in (200, 201), res.text
    assert res.json()["default_is_taxable"] is True


# ---------------------------------------------------------------------------
# PRODUK
# ---------------------------------------------------------------------------
def test_produk_mewarisi_default_kategori(admin_headers, store_id):
    """Produk baru tanpa is_taxable eksplisit mewarisi default kategorinya (False)."""
    cat = _make_category(admin_headers, "INHERIT", default_is_taxable=False)
    prod = _make_product(admin_headers, store_id, cat["id"], "INHERIT")
    assert prod["is_taxable"] is False, "Produk seharusnya mewarisi default kategori (tidak kena PPN)"


def test_produk_is_taxable_eksplisit_menimpa_default_kategori(admin_headers, store_id):
    """Nilai eksplisit dari form menang atas default kategori."""
    cat = _make_category(admin_headers, "OVERRIDE", default_is_taxable=False)
    prod = _make_product(admin_headers, store_id, cat["id"], "OVERRIDE", is_taxable=True)
    assert prod["is_taxable"] is True


def test_produk_di_kategori_kena_ppn_default_kena_ppn(admin_headers, store_id):
    cat = _make_category(admin_headers, "TAXABLE", default_is_taxable=True)
    prod = _make_product(admin_headers, store_id, cat["id"], "TAXABLE")
    assert prod["is_taxable"] is True


def test_produk_is_taxable_dapat_diubah_dan_terbaca_kembali(admin_headers, store_id):
    cat = _make_category(admin_headers, "UPD", default_is_taxable=True)
    prod = _make_product(admin_headers, store_id, cat["id"], "UPD")

    res = client.put(f"/api/products/{prod['id']}", json={"is_taxable": False}, headers=admin_headers)
    assert res.status_code == 200, res.text

    detail = client.get(f"/api/products/{prod['id']}", headers=admin_headers)
    assert detail.status_code == 200
    assert detail.json()["is_taxable"] is False

    # Perubahan status PPN tidak boleh mengubah harga jual / HPP
    assert float(detail.json()["sell_price"]) == 10000.0


def test_daftar_produk_mengembalikan_is_taxable(admin_headers, store_id):
    cat = _make_category(admin_headers, "LIST", default_is_taxable=False)
    prod = _make_product(admin_headers, store_id, cat["id"], "LIST")

    res = client.get("/api/products", params={"limit": 500}, headers=admin_headers)
    assert res.status_code == 200
    body = res.json()
    items = body["items"] if isinstance(body, dict) else body
    found = next((p for p in items if p["id"] == prod["id"]), None)
    assert found is not None, "Produk baru tidak muncul pada daftar produk"
    assert found["is_taxable"] is False


# ---------------------------------------------------------------------------
# PENANDAAN MASSAL PER KATEGORI
# ---------------------------------------------------------------------------
def test_penandaan_massal_per_kategori(admin_headers, store_id):
    cat = _make_category(admin_headers, "BULK", default_is_taxable=True)
    prods = [_make_product(admin_headers, store_id, cat["id"], f"BULK{i}") for i in range(3)]
    assert all(p["is_taxable"] is True for p in prods)

    res = client.post(
        "/api/products/bulk-set-taxable",
        json={
            "is_taxable": False,
            "category_id": cat["id"],
            "apply_to_category_default": True,
        },
        headers=admin_headers,
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["updated_count"] == 3
    assert body["category_default_updated"] is True

    for p in prods:
        detail = client.get(f"/api/products/{p['id']}", headers=admin_headers)
        assert detail.json()["is_taxable"] is False

    # Default kategori ikut berubah
    cres = client.get("/api/products/categories", params={"limit": 500}, headers=admin_headers)
    items = cres.json()["items"] if isinstance(cres.json(), dict) else cres.json()
    cat_now = next(c for c in items if c["id"] == cat["id"])
    assert cat_now["default_is_taxable"] is False


def test_penandaan_massal_per_daftar_produk(admin_headers, store_id):
    cat = _make_category(admin_headers, "BYIDS", default_is_taxable=False)
    prods = [_make_product(admin_headers, store_id, cat["id"], f"IDS{i}") for i in range(2)]

    res = client.post(
        "/api/products/bulk-set-taxable",
        json={"is_taxable": True, "product_ids": [p["id"] for p in prods]},
        headers=admin_headers,
    )
    assert res.status_code == 200, res.text
    assert res.json()["updated_count"] == 2
    assert res.json()["category_default_updated"] is False

    for p in prods:
        detail = client.get(f"/api/products/{p['id']}", headers=admin_headers)
        assert detail.json()["is_taxable"] is True


def test_penandaan_massal_tanpa_target_ditolak(admin_headers):
    res = client.post(
        "/api/products/bulk-set-taxable",
        json={"is_taxable": False},
        headers=admin_headers,
    )
    assert res.status_code == 400
    assert "category_id atau product_ids" in res.json()["error"]["message"]


def test_penandaan_massal_kategori_tidak_ditemukan(admin_headers):
    res = client.post(
        "/api/products/bulk-set-taxable",
        json={"is_taxable": False, "category_id": 99999999},
        headers=admin_headers,
    )
    assert res.status_code == 404


# ---------------------------------------------------------------------------
# PENJAGA FASE 0 + 1: perilaku transaksi TIDAK boleh berubah
# ---------------------------------------------------------------------------
def test_fase1_tidak_mengubah_perhitungan_checkout(admin_headers, store_id):
    """
    Meskipun produk sudah bertanda kena PPN, total checkout HARUS tetap
    grand_total = subtotal - diskon (tanpa pajak) selama Fase 2 belum aktif.
    """
    cat = _make_category(admin_headers, "NEUTRAL", default_is_taxable=True)
    prod = _make_product(
        admin_headers, store_id, cat["id"], "NEUTRAL", is_taxable=True, sell_price=25000.0
    )
    assert prod["is_taxable"] is True

    payload = {
        "store_id": store_id,
        "customer_name": "Umum",
        "items": [
            {
                "product_id": prod["id"],
                "qty": 2,
                "sell_price": 25000.0,
                "discount_amount": 0.0,
            }
        ],
    }
    res = client.post("/api/pos/checkout/preview", json=payload, headers=admin_headers)
    assert res.status_code == 200, res.text
    preview = res.json()

    assert preview["subtotal"] == 50000.0
    # Diskon bisa berasal dari promo global yang ikut ter-seed di database uji,
    # jadi yang dijaga di sini adalah IDENTITAS totalnya: selama Fase 2 belum
    # aktif, grand_total harus persis subtotal - diskon TANPA suku pajak apa pun.
    assert preview["grand_total"] == preview["subtotal"] - preview["total_discount"]
    assert float(preview.get("tax") or 0.0) == 0.0
    assert float(preview.get("dpp") or 0.0) == 0.0


def test_fase1_migrasi_kolom_ppn_tersedia():
    """Kolom Fase 0 harus benar-benar ada di database setelah migrasi."""
    from sqlalchemy import inspect
    from app.database import engine

    insp = inspect(engine)
    expected = [
        ("products", "is_taxable"),
        ("categories", "default_is_taxable"),
        ("transactions", "dpp"),
        ("transactions", "tax"),
        ("transaction_details", "is_taxable"),
        ("transaction_details", "tax_rate"),
        ("transaction_details", "tax_base"),
        ("transaction_details", "tax_amount"),
        ("daily_closings", "total_dpp"),
        ("daily_closings", "total_tax"),
        ("daily_closings", "total_taxable_net_sales"),
        ("daily_closings", "total_non_taxable_sales"),
        ("monthly_closings", "total_dpp"),
        ("monthly_closings", "total_tax"),
        ("sales_returns", "tax_amount"),
        ("sales_return_details", "tax_base"),
        ("sales_return_details", "tax_amount"),
    ]
    for table, column in expected:
        cols = {c["name"] for c in insp.get_columns(table)}
        assert column in cols, f"Kolom {table}.{column} tidak ditemukan setelah migrasi"


# ---------------------------------------------------------------------------
# UI (FASE 1): kontrol PPN tersedia di layar master produk & kategori
# ---------------------------------------------------------------------------
def _walk_checkbutton_texts(widget, out=None):
    """Kumpulkan teks seluruh Checkbutton pada pohon widget (termasuk dialog modal)."""
    if out is None:
        out = []
    try:
        if widget.winfo_class() == "Checkbutton":
            try:
                out.append(str(widget.cget("text")))
            except Exception:
                pass
    except Exception:
        return out
    for child in widget.winfo_children():
        _walk_checkbutton_texts(child, out)
    return out


@pytest.fixture(scope="module")
def root_tk():
    try:
        r = tk.Tk()
        r.withdraw()
        yield r
        r.destroy()
    except Exception:
        yield None


def test_ui_master_produk_punya_kolom_ppn_dan_checkbox(root_tk):
    if not root_tk:
        pytest.skip("No graphical display available")

    from desktop.views.master_product_view import MasterProductView

    app_mock = MagicMock()
    with patch("desktop.views.master_product_view.api_client") as mock_api:
        mock_api.token = "test-token"
        mock_api.get_units.return_value = [{"id": 1, "code": "PCS", "name": "Pieces"}]
        mock_api.get_suppliers.return_value = [{"id": 1, "name": "Supplier Utama"}]

        view = MasterProductView(root_tk, app_mock)

        # Kolom PPN tersedia di tabel & judul kolom
        assert "ppn" in view.cols_title, "MasterProductView harus punya kolom judul 'ppn'"
        assert "ppn" in view.tree["columns"], "Treeview produk harus punya kolom 'ppn'"

        # Pewarisan default dari kategori terpilih
        view.categories = [{"id": 5, "name": "Sembako", "default_is_taxable": False}]

        class _FakeCombo:
            def get(self):
                return "5 - Sembako"

        assert view._default_taxable_for_category(_FakeCombo()) is False, (
            "Form produk harus mewarisi default_is_taxable = False dari kategori Sembako"
        )

        # Checkbox tersedia di dialog tambah produk
        view.racks = [{"id": 1, "code": "R-01", "name": "Rak Depan"}]
        view.units = [{"id": 1, "code": "PCS", "name": "Pieces"}]
        view._open_add_product_dialog_ui()
        root_tk.update_idletasks()

        texts = _walk_checkbutton_texts(root_tk)
        assert any("Kena PPN" in t for t in texts), (
            f"Checkbox 'Kena PPN' tidak ditemukan di dialog tambah produk. Ditemukan: {texts}"
        )

        view.destroy()


def test_ui_master_kategori_punya_default_ppn_dan_aksi_massal(root_tk):
    if not root_tk:
        pytest.skip("No graphical display available")

    from desktop.views.master_category_view import MasterCategoryView

    app_mock = MagicMock()
    with patch("desktop.views.master_category_view.api_client") as mock_api:
        mock_api.token = "test-token"

        view = MasterCategoryView(root_tk, app_mock)
        assert "ppn" in view.tree["columns"], "Treeview kategori harus punya kolom 'ppn'"

        view.categories = [{
            "id": 9, "name": "Sembako", "description": "-",
            "is_active": True, "default_is_taxable": False,
        }]
        view._render_table()
        vals = view.tree.item("9", "values")
        assert vals[3] == "— Tidak", f"Kolom Default PPN tidak menampilkan status non-PPN: {vals}"

        view.tree.selection_set("9")
        view.open_edit_category_dialog()
        root_tk.update_idletasks()

        texts = _walk_checkbutton_texts(root_tk)
        assert any("Produk baru di kategori ini kena PPN" in t for t in texts), (
            f"Checkbox default PPN kategori tidak ditemukan. Ditemukan: {texts}"
        )
        assert any("Terapkan sekarang ke SEMUA produk" in t for t in texts), (
            f"Checkbox aksi massal PPN tidak ditemukan. Ditemukan: {texts}"
        )

        view.destroy()


def test_api_client_meneruskan_default_ppn_kategori():
    """api_client harus mengirimkan default_is_taxable saat membuat/mengubah kategori."""
    from desktop import api_client as api_module

    client = api_module.APIClient()
    sent = {}

    def _fake_request(method, path, params=None, data=None, **kwargs):
        sent["method"] = method
        sent["path"] = path
        sent["data"] = data
        return {"ok": True}

    with patch.object(client, "request", side_effect=_fake_request):
        client.create_category("Sembako", "bahan pokok", default_is_taxable=False)
        assert sent["data"]["default_is_taxable"] is False

        client.update_category(9, name="Sembako", default_is_taxable=True)
        assert sent["data"]["default_is_taxable"] is True

        client.bulk_set_product_taxable(False, category_id=9, apply_to_category_default=True)
        assert sent["path"] == "/api/products/bulk-set-taxable"
        assert sent["data"] == {
            "is_taxable": False,
            "apply_to_category_default": True,
            "category_id": 9,
        }
