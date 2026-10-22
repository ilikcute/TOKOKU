"""
⚡ PPN-001 FASE 5 — Uji PPN MASUKAN (faktur pajak supplier) & rekapitulasi PPN.

Yang diuji:
  • BPB tanpa faktur pajak (tax_percent = 0) => AP & nilai BPB TIDAK berubah.
  • BPB dengan PPN masukan 11% => tax_amount benar dan AP memakai nilai termasuk PPN.
  • Endpoint rekap PPN: keluaran (netto retur), masukan, dan kurang bayar.
"""
import os
import sys
import time
from datetime import date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from main import app  # noqa: E402
from app.database import get_db  # noqa: E402
from app.models import (  # noqa: E402
    AccountsPayable, Category, GoodsReceipt, PaymentTermEnum, POStatusEnum,
    Product, ProductStock, PurchaseOrder, PurchaseReturn, PurchaseReturnDetail,
    SalesReturn, ShiftLog, ShiftStatusEnum,
    Supplier, Transaction, TransactionDetail, User, WarehouseStore,
)

client = TestClient(app)

RUN_TAG = f"{os.getpid() % 1000}-{int(time.time()) % 1000000}"
TGL_UJI = date.today() - timedelta(days=500 + (int(time.time()) % 50))
PPN_11 = 11.0


@pytest.fixture(scope="module")
def setup_ppn_masukan():
    db = next(get_db())
    store = db.query(WarehouseStore).first()
    admin = db.query(User).filter(User.username == "admin").first()
    assert store and admin

    supplier = db.query(Supplier).filter(Supplier.code == f"SUP-PPN5-{RUN_TAG}").first()
    if not supplier:
        supplier = Supplier(code=f"SUP-PPN5-{RUN_TAG}", name=f"Supplier PPN5 {RUN_TAG}",
                            payment_terms_days=30, is_pkp=True)
        db.add(supplier)
        db.commit()
        db.refresh(supplier)

    cat = db.query(Category).filter(Category.name == f"KAT-PPN5-{RUN_TAG}").first()
    if not cat:
        cat = Category(name=f"KAT-PPN5-{RUN_TAG}", default_is_taxable=True)
        db.add(cat)
        db.commit()
        db.refresh(cat)

    def _produk(suffix):
        p = db.query(Product).filter(Product.barcode == f"PPN5-BC-{suffix}-{RUN_TAG}").first()
        if p:
            return p
        p = Product(code=f"PPN5-{suffix}-{RUN_TAG}", sku=f"PPN5-SKU-{suffix}-{RUN_TAG}",
                    barcode=f"PPN5-BC-{suffix}-{RUN_TAG}", name=f"Produk Fase5 {suffix}",
                    category_id=cat.id, supplier_id=supplier.id,
                    buy_price=50000.0, sell_price=75000.0, unit="PCS",
                    is_taxable=True, is_active=True)
        db.add(p)
        db.commit()
        db.refresh(p)
        db.add(ProductStock(product_id=p.id, warehouse_store_id=store.id,
                            rack_shelf_id=None, stock_qty=10))
        db.commit()
        return p

    def _po(suffix, term):
        po = db.query(PurchaseOrder).filter(PurchaseOrder.po_no == f"PO-PPN5-{suffix}-{RUN_TAG}").first()
        if po:
            return po
        po = PurchaseOrder(
            po_no=f"PO-PPN5-{suffix}-{RUN_TAG}", store_id=store.id,
            supplier_id=supplier.id, user_id=admin.id, order_date=TGL_UJI,
            payment_term=term, status=POStatusEnum.ORDERED,
            subtotal=100000.0, tax_amount=0.0, grand_total=100000.0,
        )
        db.add(po)
        db.commit()
        db.refresh(po)

        prod_a = _produk("A")
        from app.models import PurchaseOrderDetail
        db.add(PurchaseOrderDetail(
            po_id=po.id,
            product_id=prod_a.id,
            ordered_qty=100,
            buy_price=50000.0,
            subtotal=5000000.0
        ))
        db.commit()
        return po

    login = client.post("/api/auth/login", json={"username": "admin", "password": "admin123"})
    assert login.status_code == 200, login.text

    yield {
        "store_id": int(store.id),
        "user_id": int(admin.id),
        "supplier_id": int(supplier.id),
        "produk": _produk("A"),
        "po_tanpa_pajak": _po("NONPAJAK", PaymentTermEnum.TEMPO),
        "po_dengan_pajak": _po("PAJAK", PaymentTermEnum.TEMPO),
        "headers": {"Authorization": f"Bearer {login.json()['access_token']}"},
    }


def _kirim_bpb(data, po, tax_percent, suffix):
    payload = {
        "idempotency_key": None,
        "po_id": int(po.id),
        "store_id": data["store_id"],
        "supplier_id": data["supplier_id"],
        "delivery_note_no": f"SJ-{suffix}-{RUN_TAG}",
        "receipt_date": TGL_UJI.strftime("%Y-%m-%d"),
        "tax_percent": tax_percent,
        "items": [{
            "product_id": int(data["produk"].id),
            "received_qty": 2,
            "buy_price": 50000.0,
        }],
    }
    res = client.post("/api/procurement/receipts", json=payload, headers=data["headers"])
    assert res.status_code == 200, res.text
    return res.json()


# ---------------------------------------------------------------------------
# 1. BPB tanpa faktur pajak -> perilaku lama tidak berubah
# ---------------------------------------------------------------------------
def test_bpb_tanpa_ppn_masukan_tidak_mengubah_ap(setup_ppn_masukan):
    data = setup_ppn_masukan
    body = _kirim_bpb(data, data["po_tanpa_pajak"], 0.0, "NONPAJAK")

    assert body["tax_amount"] == 0.0
    assert body["grand_total"] == 100000.0

    db = next(get_db())
    ap = db.query(AccountsPayable).filter(AccountsPayable.payable_no == f"AP-{body['receipt_no']}").first()
    assert ap is not None, "AP tempo harus terbentuk"
    assert float(ap.total_amount) == 100000.0
    assert float(ap.remaining_amount) == 100000.0


# ---------------------------------------------------------------------------
# 2. BPB dengan PPN masukan 11%
# ---------------------------------------------------------------------------
def test_bpb_dengan_ppn_masukan_masuk_ke_ap(setup_ppn_masukan):
    data = setup_ppn_masukan
    body = _kirim_bpb(data, data["po_dengan_pajak"], PPN_11, "PAJAK")

    assert body["tax_percent"] == PPN_11
    assert body["tax_amount"] == 11000.0        # 11% x 100.000
    assert body["grand_total"] == 111000.0

    db = next(get_db())
    ap = db.query(AccountsPayable).filter(AccountsPayable.payable_no == f"AP-{body['receipt_no']}").first()
    assert ap is not None
    assert float(ap.total_amount) == 111000.0, "Utang ke supplier harus termasuk PPN masukan"
    assert float(ap.remaining_amount) == 111000.0
    assert "PPN masukan" in (ap.notes or "")

    gr = db.query(GoodsReceipt).filter(GoodsReceipt.receipt_no == body["receipt_no"]).first()
    assert float(gr.tax_amount) == 11000.0
    assert float(gr.tax_percent) == PPN_11
    assert float(gr.total_amount) == 100000.0, "nilai barang tetap eksklusif PPN"


# ---------------------------------------------------------------------------
# 3. Rekap PPN
# ---------------------------------------------------------------------------
@pytest.fixture(scope="module")
def data_rekap(setup_ppn_masukan):
    """Tambahkan PPN keluaran + retur penjualan pada periode uji yang sama."""
    data = setup_ppn_masukan
    db = next(get_db())

    kolom = (TGL_UJI.year, TGL_UJI.month)
    shift = db.query(ShiftLog).filter(ShiftLog.register_no == f"R5-{RUN_TAG}"[:20]).first()
    if not shift:
        shift = ShiftLog(
            user_id=data["user_id"], store_id=data["store_id"],
            register_no=f"R5-{RUN_TAG}"[:20], shift_number=1,
            initial_cash_float=0.0,
            start_time=datetime.combine(TGL_UJI, datetime.min.time()),
            end_time=datetime.combine(TGL_UJI, datetime.max.time()),
            status=ShiftStatusEnum.CLOSED,
        )
        db.add(shift)
        db.commit()
        db.refresh(shift)

        trx = Transaction(
            transaction_no=f"TRX5-{RUN_TAG}", shift_id=shift.id, store_id=data["store_id"],
            user_id=data["user_id"], customer_name="Umum",
            subtotal=200000.0, discount_promo=0.0, tax=22000.0, dpp=200000.0,
            grand_total=222000.0, payment_method="CASH",
            pay_amount=222000.0, change_amount=0.0, status="COMPLETED",
            created_at=datetime.combine(TGL_UJI, datetime.min.time()) + timedelta(hours=9),
        )
        db.add(trx)
        db.commit()
        db.refresh(trx)
        db.add(TransactionDetail(
            transaction_id=trx.id, product_id=data["produk"].id, qty=2,
            sell_price=100000.0, discount_amount=0.0, subtotal=200000.0,
            is_taxable=True, tax_rate=PPN_11, tax_base=200000.0, tax_amount=22000.0,
        ))
        # Retur penjualan mengembalikan sebagian PPN keluaran
        db.add(SalesReturn(
            return_no=f"SRET5-{RUN_TAG}", store_id=data["store_id"],
            user_id=data["user_id"], transaction_id=trx.id, return_date=TGL_UJI,
            total_amount=22200.0, tax_amount=2200.0, status="COMPLETED",
            created_at=datetime.combine(TGL_UJI, datetime.min.time()) + timedelta(hours=10),
        ))
        db.commit()

    return {**data, "periode": kolom}


def test_rekap_ppn_menggabungkan_keluaran_dan_masukan(data_rekap):
    params = {
        "store_id": data_rekap["store_id"],
        "start_date": TGL_UJI.strftime("%Y-%m-%d"),
        "end_date": TGL_UJI.strftime("%Y-%m-%d"),
    }
    res = client.get("/api/accounting/tax-summary", params=params, headers=data_rekap["headers"])
    assert res.status_code == 200, res.text
    body = res.json()

    # Keluaran: 22.000 bruto − 2.200 retur = 19.800
    assert body["ppn_keluaran_bruto"] == 22000.0
    assert body["ppn_keluaran_dikembalikan_retur"] == 2200.0
    assert body["ppn_keluaran"] == 19800.0
    assert body["dpp_keluaran"] == 200000.0

    # Masukan hanya dari BPB ber-faktur pajak pada tanggal uji (11.000),
    # sedangkan DPP masukan menjumlahkan SELURUH penerimaan periode itu
    # (BPB tanpa faktur pajak tetap punya nilai barang 100.000).
    assert body["ppn_masukan"] == 11000.0
    assert body["ppn_masukan_bruto"] == 11000.0
    assert body["ppn_masukan_dikembalikan_retur"] == 0.0
    assert body["dpp_masukan"] == 200000.0

    # Kurang bayar = keluaran − masukan
    assert body["kurang_bayar"] == 8800.0
    assert body["lebih_bayar"] == 0.0
    assert body["jumlah_transaksi"] == 1
    # Dua BPB pada tanggal uji: satu tanpa faktur pajak, satu dengan.
    assert body["jumlah_penerimaan_barang"] == 2
    assert "retur pembelian" in body["catatan"].lower()


def test_retur_pembelian_mengurangi_ppn_masukan_dan_memperbaiki_kurang_bayar(data_rekap):
    """
    ⚡ Menutup Celah PPN-001 (Fase 5):
    Saat barang dari BPB berfaktur pajak diretur ke supplier:
    1. PurchaseReturn mencatat tax_percent (11%) & tax_amount (5.500) secara proporsional.
    2. Tax-summary mengurangkan PPN masukan:
       PPN Masukan Netto = 11.000 (bruto) - 5.500 (retur) = 5.500.
    3. Kurang Bayar terhitung akurat: 19.800 - 5.500 = 14.300 (bukan 8.800 semu).
    """
    db = next(get_db())
    gr = db.query(GoodsReceipt).filter(GoodsReceipt.po_id == data_rekap["po_dengan_pajak"].id).first()
    assert gr is not None, "BPB ber-PPN harus ditemukan"

    # Retur 1 pcs (dari 2 pcs yang diterima) @ 50.000
    ret_payload = {
        "idempotency_key": None,
        "receipt_id": gr.id,
        "store_id": data_rekap["store_id"],
        "supplier_id": data_rekap["supplier_id"],
        "return_date": TGL_UJI.strftime("%Y-%m-%d"),
        "reason": "Barang Cacat Produksi",
        "notes": "Nota retur pajak masukan",
        "items": [{
            "product_id": int(data_rekap["produk"].id),
            "return_qty": 1,
            "buy_price": 50000.0,
            "reason": "Cacat",
        }],
    }
    ret_res = client.post("/api/procurement/returns", json=ret_payload, headers=data_rekap["headers"])
    assert ret_res.status_code == 200, ret_res.text
    ret_body = ret_res.json()

    # Verifikasi payload respons retur
    assert ret_body["tax_percent"] == 11.0
    assert ret_body["tax_amount"] == 5500.0     # 11% x 50.000
    assert ret_body["grand_total"] == 55500.0

    # Verifikasi record database
    db_check = next(get_db())
    pret = db_check.query(PurchaseReturn).filter(PurchaseReturn.return_no == ret_body["return_no"]).first()
    assert pret is not None
    assert float(pret.tax_percent) == 11.0
    assert float(pret.tax_amount) == 5500.0
    assert float(pret.total_amount) == 50000.0

    # Verifikasi saldo utang usaha (Accounts Payable) berkurang sebesar nilai barang + PPN retur
    ap_check = db_check.query(AccountsPayable).filter(AccountsPayable.goods_receipt_id == gr.id).first()
    assert ap_check is not None
    assert float(ap_check.remaining_amount) == 55500.0   # 111.000 - 55.500

    # Verifikasi endpoint tax-summary sekarang mengakumulasi retur pembelian sebagai pengurang masukan
    params = {
        "store_id": data_rekap["store_id"],
        "start_date": TGL_UJI.strftime("%Y-%m-%d"),
        "end_date": TGL_UJI.strftime("%Y-%m-%d"),
    }
    res = client.get("/api/accounting/tax-summary", params=params, headers=data_rekap["headers"])
    assert res.status_code == 200, res.text
    body = res.json()

    assert body["ppn_masukan_bruto"] == 11000.0
    assert body["ppn_masukan_dikembalikan_retur"] == 5500.0
    assert body["ppn_masukan"] == 5500.0            # Netto setelah dikurangi retur
    assert body["jumlah_retur_pembelian"] == 1

    # Celah tertutup: kurang bayar tidak lagi tampak lebih kecil dari kewajiban sebenarnya!
    # Keluaran netto (19.800) - Masukan netto (5.500) = Kurang Bayar (14.300)
    assert body["kurang_bayar"] == 14300.0
    assert body["lebih_bayar"] == 0.0
    assert "telah memperhitungkan potongan retur pembelian" in body["catatan"].lower()


def test_rekap_ppn_butuh_autentikasi():
    res = client.get("/api/accounting/tax-summary")
    assert res.status_code in (401, 403)


def test_rekap_ppn_periode_kosong_nol(data_rekap):
    kosong = (TGL_UJI - timedelta(days=30)).strftime("%Y-%m-%d")
    res = client.get(
        "/api/accounting/tax-summary",
        params={"store_id": data_rekap["store_id"], "start_date": kosong, "end_date": kosong},
        headers=data_rekap["headers"],
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["ppn_keluaran"] == 0.0
    assert body["ppn_masukan"] == 0.0
    assert body["kurang_bayar"] == 0.0


# ---------------------------------------------------------------------------
# 4. Strip pajak pada layar Laporan Penjualan
# ---------------------------------------------------------------------------
def test_strip_ppn_muncul_hanya_saat_ada_pajak():
    import tkinter as tk

    try:
        root = tk.Tk()
        root.withdraw()
    except Exception:
        pytest.skip("Tkinter display not available")

    from desktop.views.report_sales_view import ReportSalesView

    view = ReportSalesView(root)

    # 1. Periode tanpa pajak -> strip TIDAK ditampilkan (tampilan lama utuh)
    view._update_kpi_cards_from_summary({"total_sales": 100000.0, "total_tax": 0.0})
    assert view.frame_ppn.winfo_manager() == "", "Strip PPN tidak boleh muncul bila tidak ada pajak"

    # 2. Periode dengan pajak -> strip tampil dan memuat angka pemisahan pajak
    view._update_kpi_cards_from_summary({
        "total_sales": 100000.0, "total_tax": 11000.0, "total_dpp": 100000.0,
        "total_net_taxable": 80000.0, "total_net_non_taxable": 20000.0,
        "total_with_tax": 111000.0,
    })
    assert view.frame_ppn.winfo_manager() == "pack", "Strip PPN harus muncul saat ada pajak"
    teks = view.lbl_ppn_strip.cget("text")
    assert "PPN KELUARAN" in teks.upper()
    assert "BEBAS PPN" in teks.upper()
    assert "111.000" in teks

    view.destroy()
    root.destroy()


def test_list_goods_receipts_memuat_pajak(data_rekap):
    """Memastikan GET /api/procurement/receipts memuat tax_percent, tax_amount, dan grand_total."""
    params = {"store_id": data_rekap["store_id"]}
    res = client.get("/api/procurement/receipts", params=params, headers=data_rekap["headers"])
    assert res.status_code == 200, res.text
    data = res.json()
    items = data.get("items") if isinstance(data, dict) else data
    assert len(items) >= 1
    sample = next((x for x in items if float(x.get("tax_percent", 0.0) or 0.0) > 0), None)
    assert sample is not None, "Harus ada BPB ber-PPN pada hasil endpoint"
    assert sample["tax_percent"] in (11.0, 12.0)
    assert sample["tax_amount"] > 0
    assert sample["grand_total"] == round(sample["total_amount"] + sample["tax_amount"], 2)


def test_api_client_get_tax_summary():
    """Memastikan metode desktop api_client.get_tax_summary memanggil path /api/accounting/tax-summary."""
    from unittest.mock import patch
    from desktop.api_client import api_client

    with patch.object(api_client, "request", return_value={"ppn_masukan_dikembalikan_retur": 5500.0, "kurang_bayar": 14300.0}) as mock_req:
        res = api_client.get_tax_summary(store_id=1, start_date="2026-10-12", end_date="2026-10-12")
        mock_req.assert_called_once_with(
            "GET", "/api/accounting/tax-summary",
            params={"store_id": 1, "start_date": "2026-10-12", "end_date": "2026-10-12"}
        )
        assert res["ppn_masukan_dikembalikan_retur"] == 5500.0
        assert res["kurang_bayar"] == 14300.0
