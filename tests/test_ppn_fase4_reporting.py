"""
⚡ PPN-001 FASE 4 — Uji rantai pelaporan pajak: X-Report → Z-Report (tutup hari)
→ EOM (tutup bulan) → laporan penjualan.

Uji ini sengaja TIDAK memakai endpoint checkout, karena checkout hanya menerima
shift bertanggal HARI INI (penjaga shift lintas tanggal). Transaksi uji disisipkan
langsung dengan tanggal di masa lalu sehingga terisolasi dari modul uji lain yang
membuat shift hari ini.
"""
import os
import sys
import time
import uuid
from datetime import date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from main import app  # noqa: E402
from app.database import get_db  # noqa: E402
from app.config import settings  # noqa: E402
from app.models import (  # noqa: E402
    Category, DailyClosing, MonthlyClosing, Product, ProductStock, SalesReturn,
    SalesReturnDetail, ShiftLog, ShiftStatusEnum, Transaction, TransactionDetail,
    User, WarehouseStore,
)
from desktop.receipt_formatter import ReceiptFormatter  # noqa: E402

client = TestClient(app)

RUN_TAG = f"{os.getpid() % 1000}-{int(time.time()) % 1000000}"
PPN_11 = 11.0
# Tanggal jauh di masa lalu agar tidak bertabrakan dengan modul uji lain.
TGL_UJI = date.today() - timedelta(days=400 + (int(time.time()) % 60))


@pytest.fixture(scope="module")
def data_uji():
    db = next(get_db())
    store = db.query(WarehouseStore).first()
    admin = db.query(User).filter(User.username == "admin").first()
    assert store and admin, "Butuh store & admin dari seed data"

    cat = db.query(Category).filter(Category.name == f"KAT-PPN4-{RUN_TAG}").first()
    if not cat:
        cat = Category(name=f"KAT-PPN4-{RUN_TAG}", default_is_taxable=True)
        db.add(cat)
        db.commit()
        db.refresh(cat)

    def _mk(suffix, taxable):
        p = db.query(Product).filter(Product.barcode == f"PPN4-BC-{suffix}-{RUN_TAG}").first()
        if p:
            return p
        p = Product(
            code=f"PPN4-{suffix}-{RUN_TAG}", sku=f"PPN4-SKU-{suffix}-{RUN_TAG}",
            barcode=f"PPN4-BC-{suffix}-{RUN_TAG}", name=f"Produk Fase4 {suffix}",
            category_id=cat.id, buy_price=60000.0, sell_price=100000.0, unit="PCS",
            is_taxable=taxable, is_active=True,
        )
        db.add(p)
        db.commit()
        db.refresh(p)
        db.add(ProductStock(product_id=p.id, warehouse_store_id=store.id,
                            rack_shelf_id=None, stock_qty=100))
        db.commit()
        return p

    kena = _mk("TAX", True)
    bebas = _mk("NON", False)

    # Shift bertanggal masa lalu, sudah CLOSED, dengan akumulasi omset = nilai bruto.
    shift = ShiftLog(
        user_id=admin.id, store_id=store.id,
        register_no=f"R4-{RUN_TAG}"[:20], shift_number=1,
        initial_cash_float=100000.0,
        start_time=datetime.combine(TGL_UJI, datetime.min.time()),
        end_time=datetime.combine(TGL_UJI, datetime.max.time()),
        status=ShiftStatusEnum.CLOSED,
        total_cash_sales=161000.0,   # 111.000 (kena PPN) + 50.000 (bebas)
    )
    db.add(shift)
    db.commit()
    db.refresh(shift)

    # Dua transaksi: satu kena PPN, satu bebas PPN. Disisipkan langsung.
    def _trx(suffix, subtotal, dpp, tax, taxable, detail_net):
        no = f"TRX4-{suffix}-{RUN_TAG}"
        t = Transaction(
            transaction_no=no, shift_id=shift.id, store_id=store.id, user_id=admin.id,
            customer_name="Umum", subtotal=subtotal, discount_promo=0.0,
            tax=tax, dpp=dpp, grand_total=subtotal + tax,
            payment_method="CASH", pay_amount=subtotal + tax, change_amount=0.0,
            status="COMPLETED", created_at=datetime.combine(TGL_UJI, datetime.min.time()) + timedelta(hours=10),
        )
        db.add(t)
        db.commit()
        db.refresh(t)
        db.add(TransactionDetail(
            transaction_id=t.id, product_id=(kena.id if taxable else bebas.id),
            qty=1, sell_price=detail_net, discount_amount=0.0, subtotal=detail_net,
            is_taxable=taxable, tax_rate=(PPN_11 if taxable else 0.0),
            tax_base=dpp, tax_amount=tax,
        ))
        db.commit()
        return t

    trx_kena = _trx("A", 100000.0, 100000.0, 11000.0, True, 100000.0)
    trx_bebas = _trx("B", 50000.0, 0.0, 0.0, False, 50000.0)

    # Retur penjualan pada tanggal itu yang mengembalikan sebagian PPN.
    # WAJIB disertai detail: endpoint /api/pos/returns mengembalikan baris PER
    # DETAIL, sehingga dokumen retur tanpa detail akan tampak sebagai daftar
    # kosong (dan itu juga bentuk data yang benar: refund = neto + porsi PPN).
    ret = SalesReturn(
        return_no=f"SRET4-{RUN_TAG}", store_id=store.id, user_id=admin.id,
        transaction_id=trx_kena.id, return_date=TGL_UJI,
        total_amount=11100.0, tax_amount=1100.0, status="COMPLETED",
        created_at=datetime.combine(TGL_UJI, datetime.min.time()) + timedelta(hours=11),
    )
    db.add(ret)
    db.commit()
    db.refresh(ret)
    db.add(SalesReturnDetail(
        return_id=ret.id, product_id=kena.id, rack_shelf_id=None,
        return_qty=1, sell_price=10000.0, subtotal=10000.0,
        tax_rate=PPN_11, tax_base=10000.0, tax_amount=1100.0,
        reason="Uji PPN Fase 4",
    ))
    db.commit()

    login = client.post("/api/auth/login", json={"username": "admin", "password": "admin123"})
    assert login.status_code == 200, login.text

    yield {
        "store_id": int(store.id),
        "shift_id": int(shift.id),
        "user_id": int(admin.id),
        "kena_id": int(kena.id),
        "bebas_id": int(bebas.id),
        "headers": {"Authorization": f"Bearer {login.json()['access_token']}"},
    }


# ---------------------------------------------------------------------------
# 1. X-Report (per shift)
# ---------------------------------------------------------------------------
def test_x_report_memuat_pajak(data_uji):
    res = client.get(f"/api/shifts/{data_uji['shift_id']}/x-report", headers=data_uji["headers"])
    assert res.status_code == 200, res.text
    body = res.json()

    assert body["total_dpp"] == 100000.0
    # PPN bruto 11.000 dikurangi PPN retur 1.100 = 9.900
    assert body["total_tax"] == 9900.0
    assert body["total_return_tax"] == 1100.0
    assert "total_gross_sales" in body
    assert "total_net_sales" in body
    assert "total_cogs" in body
    assert "gross_margin" in body
    assert "net_margin" in body
    assert "apc" in body


def test_formatter_x_report_menampilkan_pajak():
    data = {
        "store_name": "TOKO UJI", "shift_number": 1, "register_no": "R4",
        "cashier_name": "Kasir", "start_time": "-", "end_time": "-",
        "total_transactions": 2, "initial_float": 100000,
        "total_cash_sales": 161000, "total_qris_sales": 0,
        "total_debit_sales": 0, "total_credit_sales": 0,
        "grand_total_sales": 161000, "expected_cash_in_drawer": 261000,
        "actual_cash_counted": 261000, "discrepancy": 0,
        "total_dpp": 100000, "total_tax": 9900,
    }
    teks = ReceiptFormatter.format_x_report(data, width=38)
    assert "DPP" in teks
    assert "PPN Keluaran" in teks


def test_formatter_x_report_tanpa_ppn_tidak_berubah():
    """PPN nonaktif => X-Report persis seperti sebelumnya."""
    data = {
        "store_name": "TOKO UJI", "shift_number": 1, "register_no": "R4",
        "cashier_name": "Kasir", "start_time": "-", "end_time": "-",
        "total_transactions": 1, "initial_float": 100000,
        "total_cash_sales": 50000, "total_qris_sales": 0, "total_debit_sales": 0,
        "total_credit_sales": 0, "grand_total_sales": 50000,
        "expected_cash_in_drawer": 150000, "actual_cash_counted": 150000, "discrepancy": 0,
    }
    teks = ReceiptFormatter.format_x_report(data, width=38)
    assert "PPN" not in teks
    assert "DPP" not in teks


# ---------------------------------------------------------------------------
# 2. Z-Report / Tutup Hari
# ---------------------------------------------------------------------------
def test_tutup_hari_mengisi_kolom_pajak(data_uji):
    payload = {
        "store_id": data_uji["store_id"],
        "closing_date": TGL_UJI.strftime("%Y-%m-%d"),
        "notes": f"Uji PPN Fase 4 {RUN_TAG}",
    }
    res = client.post("/api/eod/close-day", json=payload, headers=data_uji["headers"])
    assert res.status_code == 200, res.text
    z = res.json()["z_report"]

    assert z["total_dpp"] == 100000.0
    assert z["total_tax"] == 9900.0
    assert z["total_taxable_net_sales"] == 100000.0
    assert z["total_non_taxable_sales"] == 50000.0
    assert "total_gross_sales" in z
    assert "total_net_sales" in z
    assert "total_cogs" in z
    assert "gross_margin" in z
    assert "net_margin" in z
    assert "apc" in z
    assert "station_breakdown" in z
    assert len(z["station_breakdown"]) >= 1

    db = next(get_db())
    row = db.query(DailyClosing).filter(DailyClosing.closing_no == z["closing_no"]).first()
    assert row is not None
    assert float(row.total_dpp) == 100000.0
    assert float(row.total_tax) == 9900.0
    assert float(row.total_taxable_net_sales) == 100000.0
    assert float(row.total_non_taxable_sales) == 50000.0

    # Cetak ulang Z-Report dari arsip juga harus memuat pajak, metrik laba, dan detail station
    ulang = client.get(f"/api/eod/{z['closing_no']}", headers=data_uji["headers"])
    assert ulang.status_code == 200, ulang.text
    ulang_json = ulang.json()
    assert ulang_json["total_tax"] == 9900.0
    assert "total_gross_sales" in ulang_json
    assert "total_cogs" in ulang_json
    assert "apc" in ulang_json
    assert "station_breakdown" in ulang_json
    assert len(ulang_json["station_breakdown"]) >= 1


def test_formatter_z_report_menampilkan_pajak():
    data = {
        "store_name": "TOKO UJI", "closing_no": "Z-1", "closing_date": "2026-01-01",
        "closed_by": "Admin", "status": "LOCKED", "total_shifts_processed": 1,
        "total_transactions": 2, "grand_total_sales": 161000,
        "total_cash": 161000, "total_qris": 0, "total_debit": 0, "total_credit": 0,
        "total_cash_float": 100000, "total_discrepancy": 0,
        "total_dpp": 100000, "total_tax": 9900,
        "total_taxable_net_sales": 100000, "total_non_taxable_sales": 50000,
    }
    teks = ReceiptFormatter.format_z_report(data, width=38)
    assert "Penjualan Kena PPN" in teks
    assert "Penjualan Bebas PPN" in teks
    assert "PPN Keluaran" in teks


# ---------------------------------------------------------------------------
# 3. EOM (tutup buku bulanan)
# ---------------------------------------------------------------------------
def test_tutup_bulan_mengkonsolidasi_pajak(data_uji):
    payload = {
        "store_id": data_uji["store_id"],
        "period_year": TGL_UJI.year,
        "period_month": TGL_UJI.month,
        "notes": f"Uji PPN Fase 4 EOM {RUN_TAG}",
    }
    res = client.post("/api/eod/close-month", json=payload, headers=data_uji["headers"])
    assert res.status_code == 200, res.text
    eom = res.json()["eom_report"]

    assert eom["total_dpp"] >= 100000.0
    assert eom["total_tax"] >= 9900.0

    db = next(get_db())
    row = db.query(MonthlyClosing).filter(MonthlyClosing.closing_no == eom["closing_no"]).first()
    assert row is not None
    assert float(row.total_tax) >= 9900.0


# ---------------------------------------------------------------------------
# 4. Laporan penjualan (API summary)
# ---------------------------------------------------------------------------
def test_summary_penjualan_memisahkan_pajak(data_uji):
    params = {
        "store_id": data_uji["store_id"],
        "start_date": TGL_UJI.strftime("%Y-%m-%d"),
        "end_date": TGL_UJI.strftime("%Y-%m-%d"),
    }
    res = client.get("/api/pos/transactions/summary", params=params, headers=data_uji["headers"])
    assert res.status_code == 200, res.text
    body = res.json()

    assert body["total_tax"] == 11000.0, "PPN dari baris kena pajak"
    assert body["total_dpp"] == 100000.0
    assert body["total_net_taxable"] == 100000.0
    assert body["total_net_non_taxable"] == 50000.0
    # Neto (150.000) + PPN (11.000) = 161.000 = nilai bruto pada Z-Report
    assert body["total_sales"] + body["total_tax"] == 161000.0
    assert body["total_with_tax"] == 161000.0


def test_summary_penjualan_tanpa_ppn_tetap_konsisten(monkeypatch, data_uji):
    """Basis neto tidak berubah oleh PPN; field pajak saja yang nol pada data lama."""
    params = {
        "store_id": data_uji["store_id"],
        "start_date": (TGL_UJI - timedelta(days=5)).strftime("%Y-%m-%d"),
        "end_date": (TGL_UJI - timedelta(days=5)).strftime("%Y-%m-%d"),
    }
    res = client.get("/api/pos/transactions/summary", params=params, headers=data_uji["headers"])
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["total_tax"] == 0.0
    assert body["total_dpp"] == 0.0
    assert body["total_sales"] == 0.0


def test_inclusive_ppn_margin_and_pending_eod_notice(data_uji):
    """Mode inklusif PPN tidak menghitung pajak ke margin penjualan, dan Laba Rugi melaporkan transaksi belum EOD."""
    tgl_incl = TGL_UJI - timedelta(days=20)
    db = next(get_db())
    trx = Transaction(
        transaction_no=f"TRX4-INCL-{RUN_TAG}",
        shift_id=data_uji["shift_id"],
        store_id=data_uji["store_id"],
        user_id=data_uji["user_id"],
        customer_name="Umum",
        subtotal=112000.0,
        discount_promo=0.0,
        tax=12000.0,
        dpp=100000.0,
        grand_total=112000.0,
        payment_method="CASH",
        pay_amount=112000.0,
        change_amount=0.0,
        status="COMPLETED",
        daily_closing_id=None,
        created_at=datetime.combine(tgl_incl, datetime.min.time()) + timedelta(hours=14),
    )
    db.add(trx)
    db.commit()
    db.refresh(trx)
    det = TransactionDetail(
        transaction_id=trx.id,
        product_id=data_uji["kena_id"],
        qty=1,
        sell_price=112000.0,
        discount_amount=0.0,
        subtotal=112000.0,
        is_taxable=True,
        tax_rate=12.0,
        tax_base=100000.0,
        tax_amount=12000.0,
        unit_cost=80000.0,
        line_cost=80000.0,
    )
    db.add(det)
    db.commit()
    try:
        params = {
            "store_id": data_uji["store_id"],
            "start_date": tgl_incl.strftime("%Y-%m-%d"),
            "end_date": tgl_incl.strftime("%Y-%m-%d"),
        }
        r_sum = client.get("/api/pos/transactions/summary", params=params, headers=data_uji["headers"])
        assert r_sum.status_code == 200, r_sum.text
        assert r_sum.json()["total_margin"] == 20000.0

        r_items = client.get("/api/pos/transactions/items-summary", params={**params, "page": 1}, headers=data_uji["headers"])
        assert r_items.status_code == 200, r_items.text
        items_body = r_items.json()
        assert items_body["total_margin"] == 20000.0
        assert items_body["items"][0]["margin_amount"] == 20000.0

        r_is = client.get("/api/financial/reports/income-statement", params=params, headers=data_uji["headers"])
        assert r_is.status_code == 200, r_is.text
        is_body = r_is.json()
        assert is_body["pending_eod_count"] >= 1
        assert float(is_body["pending_eod_sales"]) >= 112000.0
    finally:
        db.delete(det)
        db.delete(trx)
        db.commit()
