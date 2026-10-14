"""
⚡ PPN-001 FASE 2 — Uji mesin perhitungan pajak pada kalkulasi harga POS.

Keputusan pemilik yang diuji di sini:
  • Harga jual produk EKSKLUSIF PPN (sell_price = DPP per unit)
  • Satu tarif global (settings.PPN_RATE), produk hanya ditandai kena/tidak kena
  • Barang hadiah BOGO dikenakan PPN atas NILAI PASAR dan ditagihkan ke pembeli
  • grand_total = subtotal - diskon + tax

Seluruh uji lama ditulis untuk perilaku tanpa pajak, sehingga PPN_RATE dikunci ke
0 di tests/conftest.py. Berkas ini menyalakannya sendiri per uji lewat monkeypatch.
"""
import os
import time
import uuid

import pytest
from fastapi.testclient import TestClient

from main import app
from app.database import get_db
from app.config import settings
from app.models import (
    Category, Product, ProductStock, ShiftLog, ShiftStatusEnum, Transaction,
    TransactionDetail, User, WarehouseStore, Promotion, PromotionTypeEnum,
)

client = TestClient(app)

# Tag unik per proses. Dijaga RINGKAS (maks 10 karakter) karena
# ShiftLog.register_no bertipe String(20) dan dipakai sebagai "REG-PPN2-<tag>".
RUN_TAG = f"{os.getpid() % 1000}-{int(time.time()) % 1000000}"
PPN_11 = 11.0


def _enable_ppn(monkeypatch, rate=PPN_11):
    monkeypatch.setattr(settings, "PPN_RATE", rate)


@pytest.fixture(scope="module")
def ppn_data():
    db = next(get_db())

    store = db.query(WarehouseStore).first()
    assert store is not None, "Butuh minimal satu store dari seed data"

    category = db.query(Category).filter(Category.name == f"KAT-PPN2-{RUN_TAG}").first()
    if not category:
        category = Category(name=f"KAT-PPN2-{RUN_TAG}", description="Uji PPN Fase 2",
                            default_is_taxable=True)
        db.add(category)
        db.commit()
        db.refresh(category)

    def _make_product(suffix, sell_price, is_taxable):
        prod = Product(
            code=f"PPN2-{suffix}-{RUN_TAG}",
            sku=f"PPN2-SKU-{suffix}-{RUN_TAG}",
            barcode=f"PPN2-BC-{suffix}-{RUN_TAG}",
            name=f"Produk PPN2 {suffix}",
            category_id=category.id,
            buy_price=sell_price * 0.7,
            sell_price=sell_price,
            unit="PCS",
            is_taxable=is_taxable,
            is_active=True,
        )
        db.add(prod)
        db.commit()
        db.refresh(prod)
        db.add(ProductStock(product_id=prod.id, warehouse_store_id=store.id,
                            rack_shelf_id=None, stock_qty=500))
        db.commit()
        return prod

    taxable = _make_product("TAX", 25000.0, True)
    non_taxable = _make_product("NONTAX", 18000.0, False)

    # Isolasi: database uji bersama memuat promo global dari seed (diskon nota),
    # yang akan menggeser DPP dan membuat angka uji tidak deterministik.
    # Nonaktifkan sementara seluruh promo yang sudah ada, pulihkan saat teardown.
    promo_asal = db.query(Promotion).filter(Promotion.is_active == True).all()  # noqa: E712
    promo_asal_ids = [p.id for p in promo_asal]
    for p in promo_asal:
        p.is_active = False
    db.commit()
    from app.routers.pos_router import invalidate_promo_cache
    invalidate_promo_cache()

    admin = db.query(User).filter(User.username == "admin").first()
    assert admin is not None, "Akun admin dari seed data tidak ditemukan"

    shift = ShiftLog(
        user_id=admin.id,
        store_id=store.id,
        register_no=f"REG-PPN2-{RUN_TAG}",
        shift_number=1,
        initial_cash_float=100000.0,
        start_time=__import__("datetime").datetime.now(),
        status=ShiftStatusEnum.OPEN,
    )
    db.add(shift)
    db.commit()
    db.refresh(shift)

    login = client.post("/api/auth/login", json={"username": "admin", "password": "admin123"})
    assert login.status_code == 200, login.text
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    data = {
        "store_id": int(store.id),
        "shift_id": int(shift.id),
        "category_id": int(category.id),
        "taxable_id": int(taxable.id),
        "taxable_price": float(taxable.sell_price),
        "non_taxable_id": int(non_taxable.id),
        "non_taxable_price": float(non_taxable.sell_price),
        "headers": headers,
    }

    yield data

    shift.status = ShiftStatusEnum.CLOSED
    db.commit()

    # Pulihkan promo yang dinonaktifkan agar modul uji lain tidak terpengaruh
    for p in db.query(Promotion).filter(Promotion.id.in_(promo_asal_ids)).all():
        p.is_active = True
    db.commit()
    invalidate_promo_cache()


def _preview(data, items, customer_name="Umum"):
    payload = {"store_id": data["store_id"], "customer_name": customer_name, "items": items}
    res = client.post("/api/pos/checkout/preview", json=payload, headers=data["headers"])
    assert res.status_code == 200, res.text
    return res.json()


def _item(product_id, qty, price, **extra):
    payload = {"product_id": product_id, "qty": qty, "sell_price": price, "discount_amount": 0.0}
    payload.update(extra)
    return payload


# ---------------------------------------------------------------------------
# 1. Netralitas saat PPN nonaktif
# ---------------------------------------------------------------------------
def test_ppn_nonaktif_total_tidak_berubah(ppn_data, monkeypatch):
    _enable_ppn(monkeypatch, 0.0)
    preview = _preview(ppn_data, [_item(ppn_data["taxable_id"], 4, ppn_data["taxable_price"])])

    assert preview["subtotal"] == 100000.0
    assert preview["tax"] == 0.0
    assert preview["dpp"] == 0.0
    assert preview["grand_total"] == preview["subtotal"] - preview["total_discount"]
    assert preview["grand_total"] == 100000.0


# ---------------------------------------------------------------------------
# 2. Produk kena PPN, tarif 11%
# ---------------------------------------------------------------------------
def test_ppn_11_produk_kena_ppn(ppn_data, monkeypatch):
    _enable_ppn(monkeypatch)
    preview = _preview(ppn_data, [_item(ppn_data["taxable_id"], 4, ppn_data["taxable_price"])])

    assert preview["subtotal"] == 100000.0
    assert preview["dpp"] == 100000.0
    assert preview["tax"] == 11000.0
    assert preview["grand_total"] == 111000.0
    assert preview["tax_rate"] == PPN_11

    line = preview["items"][0]
    assert line["is_taxable"] is True
    assert line["tax_base"] == 100000.0
    assert line["tax_amount"] == 11000.0


def test_ppn_11_produk_tidak_kena_ppn_bebas_pajak(ppn_data, monkeypatch):
    _enable_ppn(monkeypatch)
    preview = _preview(ppn_data, [_item(ppn_data["non_taxable_id"], 2, ppn_data["non_taxable_price"])])

    assert preview["subtotal"] == 36000.0
    assert preview["dpp"] == 0.0
    assert preview["tax"] == 0.0
    assert preview["grand_total"] == 36000.0
    assert preview["items"][0]["is_taxable"] is False


def test_ppn_11_keranjang_campuran(ppn_data, monkeypatch):
    """Satu nota berisi barang kena PPN dan tidak kena PPN sekaligus."""
    _enable_ppn(monkeypatch)
    preview = _preview(ppn_data, [
        _item(ppn_data["taxable_id"], 4, ppn_data["taxable_price"]),        # 100.000 kena PPN
        _item(ppn_data["non_taxable_id"], 2, ppn_data["non_taxable_price"]),  # 36.000 bebas
    ])

    assert preview["subtotal"] == 136000.0
    assert preview["dpp"] == 100000.0, "DPP hanya boleh dari baris kena PPN"
    assert preview["tax"] == 11000.0, "PPN hanya dihitung dari baris kena PPN"
    assert preview["grand_total"] == 147000.0


# ---------------------------------------------------------------------------
# 3. Pembulatan: Σ pajak baris == pajak header
# ---------------------------------------------------------------------------
def test_pembulatan_jumlah_pajak_baris_sama_dengan_header(ppn_data, monkeypatch):
    """Tiga baris berharga ganjil agar pembulatan per baris berbeda dari header."""
    _enable_ppn(monkeypatch)
    db = next(get_db())
    prods = []
    for i in range(3):
        p = Product(
            code=f"PPN2-ODD{i}-{RUN_TAG}", sku=f"PPN2-ODD-SKU{i}-{RUN_TAG}",
            barcode=f"PPN2-ODD-BC{i}-{RUN_TAG}", name=f"Produk Ganjil {i}",
            category_id=ppn_data["category_id"], buy_price=1000.0,
            sell_price=3333.0 + i, unit="PCS", is_taxable=True, is_active=True,
        )
        db.add(p)
        db.commit()
        db.refresh(p)
        db.add(ProductStock(product_id=p.id, warehouse_store_id=ppn_data["store_id"],
                            rack_shelf_id=None, stock_qty=50))
        db.commit()
        prods.append(p)

    preview = _preview(ppn_data, [_item(p.id, 1, float(p.sell_price)) for p in prods])

    line_tax_sum = round(sum(it["tax_amount"] for it in preview["items"]), 2)
    assert line_tax_sum == preview["tax"], (
        f"Jumlah pajak per baris ({line_tax_sum}) harus sama dengan pajak header ({preview['tax']})"
    )
    assert preview["grand_total"] == round(
        preview["subtotal"] - preview["total_discount"] + preview["tax"], 2
    )


# ---------------------------------------------------------------------------
# 4. Diskon nota mengurangi DPP (alokasi pro-rata)
# ---------------------------------------------------------------------------
def test_diskon_nota_mengurangi_dpp(ppn_data, monkeypatch):
    _enable_ppn(monkeypatch)
    db = next(get_db())
    promo = Promotion(
        code=f"PROMO-PPN2-{RUN_TAG}", name="Diskon Nota Uji PPN",
        promo_type=PromotionTypeEnum.MIN_PURCHASE,
        min_purchase_amount=50000.0, discount_percent=10.0,
        is_active=True, floor_price_protection=False,
    )
    db.add(promo)
    db.commit()

    try:
        from app.routers.pos_router import invalidate_promo_cache
        invalidate_promo_cache()

        preview = _preview(ppn_data, [_item(ppn_data["taxable_id"], 4, ppn_data["taxable_price"])])

        assert preview["cart_discount"] == 10000.0, "Diskon nota 10% dari 100.000"
        assert preview["total_discount"] == 10000.0
        # DPP harus memakai nilai SETELAH diskon nota
        assert preview["dpp"] == 90000.0
        assert preview["tax"] == 9900.0
        assert preview["grand_total"] == 99900.0
        # Alokasi diskon tercermin di baris
        assert preview["items"][0]["discount_amount"] == 10000.0
        assert preview["items"][0]["subtotal"] == 90000.0
    finally:
        db.delete(promo)
        db.commit()
        from app.routers.pos_router import invalidate_promo_cache as _inv
        _inv()


def test_diskon_nota_dialokasikan_ke_baris_kena_dan_tidak_kena(ppn_data, monkeypatch):
    _enable_ppn(monkeypatch)
    db = next(get_db())
    promo = Promotion(
        code=f"PROMO-PPN2-MIX-{RUN_TAG}", name="Diskon Nota Campuran",
        promo_type=PromotionTypeEnum.MIN_PURCHASE,
        min_purchase_amount=50000.0, discount_amount=10000.0,
        is_active=True, floor_price_protection=False,
    )
    db.add(promo)
    db.commit()

    try:
        from app.routers.pos_router import invalidate_promo_cache
        invalidate_promo_cache()

        preview = _preview(ppn_data, [
            _item(ppn_data["taxable_id"], 4, ppn_data["taxable_price"]),          # 100.000
            _item(ppn_data["non_taxable_id"], 2, ppn_data["non_taxable_price"]),  # 36.000
        ])

        assert preview["cart_discount"] == 10000.0
        total_alloc = round(sum(it["discount_amount"] for it in preview["items"]), 2)
        assert total_alloc == 10000.0, "Seluruh diskon nota harus teralokasi ke baris"
        # DPP = 100.000 - bagian diskon untuk baris kena PPN (proporsional)
        expected_taxable_alloc = round(10000.0 * 100000.0 / 136000.0, 2)
        assert preview["dpp"] == round(100000.0 - expected_taxable_alloc, 2)
    finally:
        db.delete(promo)
        db.commit()
        from app.routers.pos_router import invalidate_promo_cache as _inv
        _inv()


# ---------------------------------------------------------------------------
# 5. Barang hadiah BOGO: PPN atas nilai pasar, ditagihkan ke pembeli
# ---------------------------------------------------------------------------
def test_barang_hadiah_kena_ppn_nilai_pasar(ppn_data, monkeypatch):
    _enable_ppn(monkeypatch)
    price = ppn_data["taxable_price"]
    db = next(get_db())
    promo = Promotion(
        code=f"BOGO-TAX-{RUN_TAG}",
        name="BOGO Hadiah Taxable Test",
        promo_type=PromotionTypeEnum.BUY_X_GET_Y,
        product_id=ppn_data["taxable_id"],
        reward_product_id=ppn_data["taxable_id"],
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
    from app.routers.pos_router import invalidate_promo_cache
    invalidate_promo_cache()

    try:
        preview = _preview(ppn_data, [
            _item(ppn_data["taxable_id"], 1, price),
            _item(ppn_data["taxable_id"], 1, price, is_reward=True, reward_promo_id=promo.id),
        ])

        line = preview["items"][1]
        assert line["is_reward"] is True
        assert line["subtotal"] == 0.0, "Barang hadiah gratis: yang dibayar 0"
        assert line["tax_base"] == price, "PPN barang hadiah memakai NILAI PASAR (bruto)"
        assert line["tax_amount"] == round(price * 0.11, 2)

        # 1 item utama (25.000) + 1 item hadiah (25.000)
        assert preview["subtotal"] == price * 2
        assert preview["total_discount"] == price
        # Pajak = Pajak item utama (2.750) + Pajak hadiah (2.750) = 5.500
        assert preview["tax"] == round(price * 2 * 0.11, 2)
        # Pembeli membayar item utama (25.000) + total pajak (5.500)
        assert preview["grand_total"] == price + round(price * 2 * 0.11, 2)
    finally:
        db.delete(promo)
        db.commit()
        invalidate_promo_cache()


def test_barang_hadiah_tidak_kena_ppn_tanpa_pajak(ppn_data, monkeypatch):
    _enable_ppn(monkeypatch)
    price = ppn_data["non_taxable_price"]
    db = next(get_db())
    promo = Promotion(
        code=f"BOGO-NONTAX-{RUN_TAG}",
        name="BOGO Hadiah Non-Taxable Test",
        promo_type=PromotionTypeEnum.BUY_X_GET_Y,
        product_id=ppn_data["non_taxable_id"],
        reward_product_id=ppn_data["non_taxable_id"],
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
    from app.routers.pos_router import invalidate_promo_cache
    invalidate_promo_cache()

    try:
        preview = _preview(ppn_data, [
            _item(ppn_data["non_taxable_id"], 1, price),
            _item(ppn_data["non_taxable_id"], 1, price, is_reward=True, reward_promo_id=promo.id),
        ])
        assert preview["tax"] == 0.0
        assert preview["grand_total"] == price
    finally:
        db.delete(promo)
        db.commit()
        invalidate_promo_cache()


# ---------------------------------------------------------------------------
# 6. Persistensi snapshot & cetak ulang
# ---------------------------------------------------------------------------
def _checkout(data, items, pay_amount=10_000_000.0):
    payload = {
        "idempotency_key": str(uuid.uuid4()),
        "shift_id": data["shift_id"],
        "store_id": data["store_id"],
        "customer_name": "Umum",
        "payment_method": "CASH",
        "pay_amount": pay_amount,
        "items": items,
    }
    res = client.post("/api/pos/checkout", json=payload, headers=data["headers"])
    assert res.status_code == 200, res.text
    return res.json()


def test_checkout_menyimpan_snapshot_pajak_dan_struk_memuatnya(ppn_data, monkeypatch):
    _enable_ppn(monkeypatch)
    receipt = _checkout(ppn_data, [_item(ppn_data["taxable_id"], 4, ppn_data["taxable_price"])])["receipt"]

    assert receipt["subtotal"] == 100000.0
    assert receipt["dpp"] == 100000.0
    assert receipt["tax"] == 11000.0
    assert receipt["grand_total"] == 111000.0

    db = next(get_db())
    trx = db.query(Transaction).filter(Transaction.transaction_no == receipt["transaction_no"]).first()
    assert trx is not None
    assert float(trx.tax) == 11000.0
    assert float(trx.dpp) == 100000.0

    detail = db.query(TransactionDetail).filter(TransactionDetail.transaction_id == trx.id).first()
    assert detail.is_taxable is True
    assert float(detail.tax_rate) == PPN_11
    assert float(detail.tax_base) == 100000.0
    assert float(detail.tax_amount) == 11000.0

    # Cetak ulang struk (endpoint detail transaksi) juga harus memuat pajak
    reprint = client.get(f"/api/pos/transactions/{receipt['transaction_no']}", headers=ppn_data["headers"])
    assert reprint.status_code == 200, reprint.text
    body = reprint.json()
    assert body["tax"] == 11000.0
    assert body["dpp"] == 100000.0
    assert body["grand_total"] == 111000.0


def test_snapshot_tetap_benar_setelah_status_ppn_produk_diubah(ppn_data, monkeypatch):
    """
    Inti snapshot: struk lama & retur harus memakai tarif saat transaksi terjadi,
    bukan status PPN produk hari ini.
    """
    _enable_ppn(monkeypatch)
    receipt = _checkout(ppn_data, [_item(ppn_data["taxable_id"], 2, ppn_data["taxable_price"])])["receipt"]
    trx_no = receipt["transaction_no"]
    tax_sebelum = receipt["tax"]
    assert tax_sebelum == 5500.0

    db = next(get_db())
    prod = db.query(Product).filter(Product.id == ppn_data["taxable_id"]).first()
    prod.is_taxable = False
    db.commit()

    try:
        reprint = client.get(f"/api/pos/transactions/{trx_no}", headers=ppn_data["headers"]).json()
        assert reprint["tax"] == tax_sebelum, "Pajak struk lama tidak boleh berubah"
        assert reprint["grand_total"] == receipt["grand_total"]
    finally:
        prod.is_taxable = True
        db.commit()


def test_pratinjau_dan_checkout_menghasilkan_angka_sama(ppn_data, monkeypatch):
    _enable_ppn(monkeypatch)
    items = [
        _item(ppn_data["taxable_id"], 2, ppn_data["taxable_price"]),
        _item(ppn_data["non_taxable_id"], 1, ppn_data["non_taxable_price"]),
    ]
    preview = _preview(ppn_data, items)
    receipt = _checkout(ppn_data, items)["receipt"]

    assert preview["subtotal"] == receipt["subtotal"]
    assert preview["total_discount"] == receipt["discount_promo"]
    assert preview["dpp"] == receipt["dpp"]
    assert preview["tax"] == receipt["tax"]
    assert preview["grand_total"] == receipt["grand_total"]


def test_checkout_tunai_menolak_bayar_kurang_dari_total_berpajak(ppn_data, monkeypatch):
    """
    Penjaga regresi untuk urutan aktivasi: pembayaran tunai harus memakai total
    SETELAH pajak. Inilah yang akan gagal bila layar kasir belum ikut menghitung pajak.
    """
    _enable_ppn(monkeypatch)
    price = ppn_data["taxable_price"]
    total_tanpa_pajak = 4 * price
    total_berpajak = round(total_tanpa_pajak * 1.11, 2)

    payload = {
        "idempotency_key": str(uuid.uuid4()),
        "shift_id": ppn_data["shift_id"],
        "store_id": ppn_data["store_id"],
        "customer_name": "Umum",
        "payment_method": "CASH",
        "pay_amount": total_tanpa_pajak,
        "items": [_item(ppn_data["taxable_id"], 4, price)],
    }
    res = client.post("/api/pos/checkout", json=payload, headers=ppn_data["headers"])
    assert res.status_code == 400
    assert "kurang" in res.json()["error"]["message"].lower()

    # Dengan nominal setelah pajak, transaksi berhasil
    payload["idempotency_key"] = str(uuid.uuid4())
    payload["pay_amount"] = total_berpajak
    ok = client.post("/api/pos/checkout", json=payload, headers=ppn_data["headers"])
    assert ok.status_code == 200, ok.text
    assert ok.json()["receipt"]["grand_total"] == total_berpajak
