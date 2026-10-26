"""
⚡ PPN-002 & PPN-003: PENGUJIAN REKAPITULASI PPN & e-FAKTUR DJP.

Yang diuji:
  1. Endpoint GET /api/accounting/tax-details:
     - Mengembalikan summary lengkap terekonsiliasi.
     - Menyediakan rincian faktur pajak keluaran (penjualan kasir) dengan detail item BKP.
     - Menyediakan rincian faktur pajak masukan (penerimaan BPB).
     - Menyediakan rincian nota retur penjualan & retur pembelian pembalik PPN.
  2. Endpoint GET /api/accounting/efaktur/export-csv:
     - Format JSON & plain CSV text e-Faktur DJP.
     - Struktur baris FK (Faktur Keluaran) & OF (Objek Faktur) sesuai spesifikasi DJP.
     - Struktur baris FM (Faktur Masukan) dengan status IS_CREDITABLE.
  3. desktop.api_client methods:
     - api_client.get_tax_details()
     - api_client.export_efaktur_csv()
  4. desktop.views.report_tax_recap_view:
     - Inisialisasi antarmuka ReportTaxRecapView dan kalkulasi KPI SPT Masa.
     - Pratinjau Dokumen Faktur Pajak Standar (TaxInvoiceStandardModal).
"""
import os
import sys
import time
from datetime import date, datetime, timedelta
from unittest.mock import patch, MagicMock

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from main import app
from app.database import get_db
from app.models import (
    WarehouseStore, User, Supplier, Category, Product,
    Transaction, TransactionDetail, GoodsReceipt, GoodsReceiptDetail,
    SalesReturn, PurchaseReturn, PaymentMethodEnum, ShiftLog, ShiftStatusEnum
)

client = TestClient(app)
RUN_TAG = f"{os.getpid() % 1000}-{int(time.time()) % 1000000}"
TGL_UJI = date.today() - timedelta(days=600 + (int(time.time()) % 50))


@pytest.fixture(scope="module")
def setup_tax_data():
    db = next(get_db())
    store = db.query(WarehouseStore).first()
    admin = db.query(User).filter(User.username == "admin").first()
    assert store and admin, "Harus ada store dan admin di database"

    # 1. Supplier PKP
    supplier = db.query(Supplier).filter(Supplier.code == f"SUP-TAX-{RUN_TAG}").first()
    if not supplier:
        supplier = Supplier(
            code=f"SUP-TAX-{RUN_TAG}",
            name=f"PT Sumber Pajak {RUN_TAG}",
            npwp="012345678901000",
            address="Kawasan Industri Pulogadung No. 12",
            payment_terms_days=30,
            is_pkp=True
        )
        db.add(supplier)
        db.commit()
        db.refresh(supplier)

    # 2. Category & Product Kena Pajak
    cat = db.query(Category).filter(Category.name == f"KAT-TAX-{RUN_TAG}").first()
    if not cat:
        cat = Category(name=f"KAT-TAX-{RUN_TAG}", default_is_taxable=True)
        db.add(cat)
        db.commit()
        db.refresh(cat)

    prod = db.query(Product).filter(Product.barcode == f"TAX-BC-{RUN_TAG}").first()
    if not prod:
        prod = Product(
            category_id=cat.id,
            code=f"TAX-PRD-{RUN_TAG}",
            sku=f"TAX-SKU-{RUN_TAG}",
            barcode=f"TAX-BC-{RUN_TAG}",
            name=f"Barang Kena Pajak {RUN_TAG}",
            buy_price=50000.0,
            sell_price=75000.0,
            unit="PCS",
            is_taxable=True,
            is_active=True,
        )
        db.add(prod)
        db.commit()
        db.refresh(prod)

    # 3. Sesi Shift Kasir Aktif
    shift = ShiftLog(
        user_id=admin.id,
        store_id=store.id,
        register_no=f"REG-TAX-{RUN_TAG}"[:20],
        shift_number=1,
        initial_cash_float=100000.0,
        start_time=datetime.combine(TGL_UJI, datetime.min.time()),
        end_time=datetime.combine(TGL_UJI, datetime.max.time()),
        status=ShiftStatusEnum.CLOSED,
        total_cash_sales=166500.0,
    )
    db.add(shift)
    db.commit()
    db.refresh(shift)

    # 4. Transaksi Penjualan Ber-PPN (Pajak Keluaran)
    trx_dt = datetime.combine(TGL_UJI, datetime.min.time()) + timedelta(hours=10)
    trx = Transaction(
        transaction_no=f"TRX-TAX-{RUN_TAG}",
        shift_id=shift.id,
        store_id=store.id,
        user_id=admin.id,
        customer_name="Budi Wajib Pajak",
        subtotal=150000.0,
        discount_promo=0.0,
        dpp=150000.0,
        tax=16500.0, # 11% PPN
        grand_total=166500.0,
        payment_method=PaymentMethodEnum.CASH,
        pay_amount=170000.0,
        change_amount=3500.0,
        created_at=trx_dt,
    )
    db.add(trx)
    db.commit()
    db.refresh(trx)

    trx_det = TransactionDetail(
        transaction_id=trx.id,
        product_id=prod.id,
        qty=2.0,
        sell_price=75000.0,
        discount_amount=0.0,
        subtotal=150000.0,
        is_taxable=True,
        tax_rate=11.0,
        tax_base=150000.0,
        tax_amount=16500.0,
    )
    db.add(trx_det)
    db.commit()

    # 4. Penerimaan Barang Supplier Ber-PPN (Pajak Masukan)
    gr = GoodsReceipt(
        receipt_no=f"BPB-TAX-{RUN_TAG}",
        store_id=store.id,
        supplier_id=supplier.id,
        user_id=admin.id,
        delivery_note_no=f"SJ-TAX-SUP-{RUN_TAG}",
        receipt_date=TGL_UJI,
        total_amount=100000.0, # DPP
        tax_percent=11.0,
        tax_amount=11000.0,    # PPN Masukan
        notes="BPB Uji PPN",
    )
    db.add(gr)
    db.commit()
    db.refresh(gr)

    # 5. Login Token
    login = client.post("/api/auth/login", json={"username": "admin", "password": "admin123"})
    assert login.status_code == 200, login.text
    token = login.json()["access_token"]

    yield {
        "store_id": int(store.id),
        "supplier_id": int(supplier.id),
        "product_id": int(prod.id),
        "trx_id": int(trx.id),
        "gr_id": int(gr.id),
        "tgl_str": TGL_UJI.strftime("%Y-%m-%d"),
        "headers": {"Authorization": f"Bearer {token}"},
    }


def test_api_tax_details(setup_tax_data):
    """Menguji endpoint GET /api/accounting/tax-details."""
    data = setup_tax_data
    params = {
        "store_id": data["store_id"],
        "start_date": data["tgl_str"],
        "end_date": data["tgl_str"],
    }
    res = client.get("/api/accounting/tax-details", params=params, headers=data["headers"])
    assert res.status_code == 200, res.text
    body = res.json()

    # Validasi struktur respons utama
    assert "summary" in body
    assert "output_tax_invoices" in body
    assert "input_tax_invoices" in body
    assert "sales_returns" in body
    assert "purchase_returns" in body

    # Summary
    summary = body["summary"]
    assert summary["ppn_keluaran_bruto"] >= 16500.0
    assert summary["ppn_masukan_bruto"] >= 11000.0

    # Pajak Keluaran
    keluaran_list = body["output_tax_invoices"]
    target_trx = next((x for x in keluaran_list if x["id"] == data["trx_id"]), None)
    assert target_trx is not None, "Transaksi uji harus ada di daftar faktur keluaran"
    assert target_trx["tax_amount"] == 16500.0
    assert target_trx["dpp"] == 150000.0
    assert target_trx["customer_name"] == "Budi Wajib Pajak"
    assert len(target_trx["items"]) >= 1

    # Pajak Masukan
    masukan_list = body["input_tax_invoices"]
    target_gr = next((x for x in masukan_list if x["id"] == data["gr_id"]), None)
    assert target_gr is not None, "BPB uji harus ada di daftar faktur masukan"
    assert target_gr["tax_amount"] == 11000.0
    assert target_gr["dpp"] == 100000.0
    assert target_gr["is_pkp"] is True
    assert target_gr["supplier_npwp"] == "012345678901000"


def test_api_efaktur_export_csv_and_json(setup_tax_data):
    """Menguji endpoint GET /api/accounting/efaktur/export-csv."""
    data = setup_tax_data
    params = {
        "store_id": data["store_id"],
        "start_date": data["tgl_str"],
        "end_date": data["tgl_str"],
        "doc_type": "keluaran",
        "format": "json",
    }
    # 1. Test format JSON
    res_json = client.get("/api/accounting/efaktur/export-csv", params=params, headers=data["headers"])
    assert res_json.status_code == 200, res_json.text
    ret_json = res_json.json()
    assert ret_json["doc_type"] == "keluaran"
    assert ret_json["total_records"] >= 1
    assert "csv_content" in ret_json

    csv_text = ret_json["csv_content"]
    assert "FK,KD_JENIS_TRANSAKSI,FG_PENGGANTI,NOMOR_FAKTUR" in csv_text
    assert "OF,KODE_OBJEK,NAMA,HARGA_SATUAN" in csv_text
    assert "Budi Wajib Pajak" in csv_text
    assert "150000" in csv_text
    assert "16500" in csv_text

    # 2. Test format CSV stream/download
    params["format"] = "csv"
    res_csv = client.get("/api/accounting/efaktur/export-csv", params=params, headers=data["headers"])
    assert res_csv.status_code == 200
    assert "text/csv" in res_csv.headers.get("content-type", "")
    assert "attachment;" in res_csv.headers.get("content-disposition", "")
    assert res_csv.text.startswith("FK,")

    # 3. Test Faktur Masukan (FM)
    params["doc_type"] = "masukan"
    params["format"] = "json"
    res_masukan = client.get("/api/accounting/efaktur/export-csv", params=params, headers=data["headers"])
    assert res_masukan.status_code == 200
    ret_masukan = res_masukan.json()
    assert "FM,KD_JENIS_TRANSAKSI,FG_PENGGANTI,NOMOR_FAKTUR" in ret_masukan["csv_content"]
    assert "PT Sumber Pajak" in ret_masukan["csv_content"]
    assert "100000" in ret_masukan["csv_content"]
    assert "11000" in ret_masukan["csv_content"]


def test_desktop_api_client_tax_methods():
    """Menguji pemanggilan metode di desktop.api_client."""
    from desktop.api_client import api_client

    with patch.object(api_client, "request") as mock_req:
        mock_req.return_value = {"status": "ok"}

        # 1. get_tax_details
        api_client.get_tax_details(store_id=1, start_date="2026-10-01", end_date="2026-10-31")
        mock_req.assert_called_with(
            "GET", "/api/accounting/tax-details",
            params={"store_id": 1, "start_date": "2026-10-01", "end_date": "2026-10-31"}
        )

        # 2. export_efaktur_csv
        api_client.export_efaktur_csv(store_id=1, start_date="2026-10-01", end_date="2026-10-31", doc_type="keluaran")
        mock_req.assert_called_with(
            "GET", "/api/accounting/efaktur/export-csv",
            params={"store_id": 1, "start_date": "2026-10-01", "end_date": "2026-10-31", "doc_type": "keluaran", "format": "json"}
        )


def test_report_tax_recap_view_ui():
    """Menguji inisialisasi ReportTaxRecapView dan TaxInvoiceStandardModal tanpa memblok GUI."""
    import tkinter as tk
    from desktop.views.report_tax_recap_view import ReportTaxRecapView, TaxInvoiceStandardModal

    root = tk.Tk()
    root.withdraw()

    view = ReportTaxRecapView(root, current_user={"role": "Admin", "username": "admin"})
    assert hasattr(view, "notebook")
    assert hasattr(view, "tree_spt")
    assert hasattr(view, "tree_keluaran")
    assert hasattr(view, "tree_masukan")
    assert hasattr(view, "tree_retur")

    # Set mock summary data
    view.tax_summary = {
        "dpp_keluaran": 1000000.0,
        "ppn_keluaran_bruto": 110000.0,
        "ppn_keluaran_dikembalikan_retur": 10000.0,
        "ppn_keluaran": 100000.0,
        "dpp_masukan": 500000.0,
        "ppn_masukan_bruto": 55000.0,
        "ppn_masukan_dikembalikan_retur": 5000.0,
        "ppn_masukan": 50000.0,
        "kurang_bayar": 50000.0,
        "lebih_bayar": 0.0,
        "jumlah_transaksi": 10,
        "jumlah_penerimaan_barang": 5,
        "jumlah_retur_pembelian": 1,
    }
    view._render_kpis()
    assert "110.000" in view.lbl_kpi_keluaran_bruto.cget("text")
    assert "50.000" in view.lbl_kpi_status_nominal.cget("text")

    # Render SPT Table
    view._render_tab_spt()
    children = view.tree_spt.get_children()
    assert len(children) >= 6

    # Test TaxInvoiceStandardModal document text generator
    dummy_inv = {
        "transaction_no": "TRX-2026-0001",
        "date": "2026-10-12 10:00:00",
        "customer_name": "PT Mitra Konsumen",
        "customer_nik_npwp": "019998887776000",
        "customer_address": "Jl. Bisnis No. 8",
        "dpp": 200000.0,
        "tax_amount": 22000.0,
        "grand_total": 222000.0,
        "items": [
            {"product_name": "Barang A", "qty": 2, "sell_price": 100000, "subtotal": 200000, "is_taxable": True},
            {"product_name": "Beras Non-BKP", "qty": 1, "sell_price": 50000, "subtotal": 50000, "is_taxable": False}
        ]
    }
    modal = TaxInvoiceStandardModal(root, dummy_inv, store_profile={"name": "Toko Sentral", "npwp": "098765432100000", "address": "Jl. Utama 1"})
    doc_text = modal._generate_invoice_document_text()
    assert "FAKTUR PAJAK STANDAR" in doc_text
    assert "TRX-2026-0001" in doc_text
    assert "PT Mitra Konsumen" in doc_text
    assert "Barang A" in doc_text
    assert "Beras Non-BKP *" in doc_text
    assert "Toko Sentral" in doc_text
    assert "098765432100000" in doc_text

    modal.destroy()
    view.destroy()
    root.destroy()


def test_api_efaktur_export_semua_contains_both_fk_and_fm(setup_tax_data):
    """Memastikan doc_type=semua mengekspor kedua jenis faktur (FK dan FM) tanpa ada yang hilang."""
    data = setup_tax_data
    params = {
        "store_id": data["store_id"],
        "start_date": data["tgl_str"],
        "end_date": data["tgl_str"],
        "doc_type": "semua",
        "format": "json",
    }
    res = client.get("/api/accounting/efaktur/export-csv", params=params, headers=data["headers"])
    assert res.status_code == 200
    ret = res.json()
    csv_text = ret["csv_content"]
    assert "FK,KD_JENIS_TRANSAKSI" in csv_text
    assert "FM,KD_JENIS_TRANSAKSI" in csv_text
    assert ret["total_records"] >= 2

