"""
Unit tests untuk alur PPN Pengadaan Barang (PR -> PO -> BPB -> AP)
Menguji:
1. Supplier PKP + Item Kena PPN -> Ada DPP dan PPN.
2. Supplier PKP + Item Bebas PPN (is_taxable=False) -> PPN tetap 0.00 sesuai aturan pemerintah.
3. Supplier PKP + Item Campuran (Kena PPN & Tidak Kena PPN) -> DPP & PPN hanya dari item kena pajak.
4. Supplier Non-PKP -> PPN tetap 0.00 meskipun produknya bertanda kena PPN.
5. Alur BPB Tempo -> AP mencatat nilai termasuk PPN masukan dengan akurat.
"""
import pytest
from datetime import date, timedelta
from fastapi.testclient import TestClient
from main import app
from app.database import get_db
from app.models import (
    Supplier, Product, WarehouseStore, User, Category,
    PurchaseRequest, PurchaseOrder, GoodsReceipt, AccountsPayable,
    PaymentTermEnum, POStatusEnum
)

client = TestClient(app)

@pytest.fixture(scope="module")
def setup_procurement_ppn():
    db = next(get_db())
    store = db.query(WarehouseStore).first()
    admin = db.query(User).filter(User.username == "admin").first()
    assert store and admin

    # Supplier PKP
    supp_pkp = db.query(Supplier).filter(Supplier.code == "SUP-TEST-PKP").first()
    if not supp_pkp:
        supp_pkp = Supplier(
            code="SUP-TEST-PKP",
            name="PT Supplier PKP Indonesia",
            is_pkp=True,
            payment_terms_days=30
        )
        db.add(supp_pkp)
        db.commit()
        db.refresh(supp_pkp)

    # Supplier Non-PKP
    supp_non_pkp = db.query(Supplier).filter(Supplier.code == "SUP-TEST-NONPKP").first()
    if not supp_non_pkp:
        supp_non_pkp = Supplier(
            code="SUP-TEST-NONPKP",
            name="UD Toko Makmur Non PKP",
            is_pkp=False,
            payment_terms_days=14
        )
        db.add(supp_non_pkp)
        db.commit()
        db.refresh(supp_non_pkp)

    cat = db.query(Category).first()
    if not cat:
        cat = Category(name="Kategori Test PPN", default_is_taxable=True)
        db.add(cat)
        db.commit()
        db.refresh(cat)

    # Produk Kena Pajak (BKP)
    prod_taxable = db.query(Product).filter(Product.barcode == "PROD-TAXABLE-01").first()
    if not prod_taxable:
        prod_taxable = Product(
            code="PTAX0001",
            sku="SKU-TAXABLE-01",
            barcode="PROD-TAXABLE-01",
            name="Barang Kena Pajak 01",
            category_id=cat.id,
            supplier_id=supp_pkp.id,
            buy_price=100000.0,
            sell_price=120000.0,
            is_taxable=True,
            is_active=True
        )
        db.add(prod_taxable)
        db.commit()
        db.refresh(prod_taxable)

    # Produk Tidak Kena Pajak (Non-BKP / Bebas PPN misal beras, bahan pokok)
    prod_non_taxable = db.query(Product).filter(Product.barcode == "PROD-NONTAX-01").first()
    if not prod_non_taxable:
        prod_non_taxable = Product(
            code="PNOTAX01",
            sku="SKU-NONTAX-01",
            barcode="PROD-NONTAX-01",
            name="Bahan Pokok Bebas Pajak 01",
            category_id=cat.id,
            supplier_id=supp_pkp.id,
            buy_price=50000.0,
            sell_price=60000.0,
            is_taxable=False,
            is_active=True
        )
        db.add(prod_non_taxable)
        db.commit()
        db.refresh(prod_non_taxable)

    login = client.post("/api/auth/login", json={"username": "admin", "password": "admin123"})
    assert login.status_code == 200, login.text
    token = login.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    yield {
        "store": store,
        "admin": admin,
        "supp_pkp": supp_pkp,
        "supp_non_pkp": supp_non_pkp,
        "prod_taxable": prod_taxable,
        "prod_non_taxable": prod_non_taxable,
        "headers": headers
    }


def test_pr_supplier_pkp_taxable_and_non_taxable(setup_procurement_ppn):
    """Menguji kalkulasi PR dengan campuran barang kena PPN dan bebas PPN dari supplier PKP"""
    data = setup_procurement_ppn
    headers = data["headers"]

    payload = {
        "store_id": data["store"].id,
        "supplier_id": data["supp_pkp"].id,
        "tax_percent": 12.0,
        "items": [
            {
                "product_id": data["prod_taxable"].id,
                "requested_qty": 2, # 2 x 100.000 = 200.000 (BKP, PPN 12% = 24.000)
                "buy_price": 100000.0
            },
            {
                "product_id": data["prod_non_taxable"].id,
                "requested_qty": 3, # 3 x 50.000 = 150.000 (Non-BKP, PPN 0)
                "buy_price": 50000.0
            }
        ]
    }
    res = client.post("/api/procurement/requests", json=payload, headers=headers)
    assert res.status_code == 200, res.text
    body = res.json()

    # Subtotal = 200.000 + 150.000 = 350.000
    assert body["subtotal"] == 350000.0
    # DPP hanya dari barang kena pajak = 200.000
    assert body["dpp"] == 200000.0
    # PPN 12% dari 200.000 = 24.000
    assert body["tax_amount"] == 24000.0
    # Grand total = 350.000 + 24.000 = 374.000
    assert body["grand_total"] == 374000.0


def test_pr_supplier_non_pkp_always_zero_tax(setup_procurement_ppn):
    """Menguji bahwa Supplier Non-PKP tidak memungut PPN (PPN selalu 0)"""
    data = setup_procurement_ppn
    headers = data["headers"]

    payload = {
        "store_id": data["store"].id,
        "supplier_id": data["supp_non_pkp"].id,
        "tax_percent": 12.0, # Mencoba kirim tarif 12%
        "items": [
            {
                "product_id": data["prod_taxable"].id,
                "requested_qty": 2,
                "buy_price": 100000.0
            }
        ]
    }
    res = client.post("/api/procurement/requests", json=payload, headers=headers)
    assert res.status_code == 200, res.text
    body = res.json()

    assert body["subtotal"] == 200000.0
    # Karena supplier non-PKP, DPP kena pajak = 0 dan PPN = 0
    assert body["dpp"] == 0.0
    assert body["tax_amount"] == 0.0
    assert body["grand_total"] == 200000.0


def test_po_and_bpb_procurement_flow_with_ppn(setup_procurement_ppn):
    """Menguji alur terbit PO -> terima BPB -> Utang AP tercatat dengan nilai PPN benar"""
    data = setup_procurement_ppn
    headers = data["headers"]
    db = next(get_db())

    # 1. Buat PO dari Supplier PKP dengan termin TEMPO
    po_payload = {
        "store_id": data["store"].id,
        "supplier_id": data["supp_pkp"].id,
        "payment_term": "TEMPO",
        "tax_percent": 12.0,
        "items": [
            {
                "product_id": data["prod_taxable"].id,
                "ordered_qty": 5, # 5 x 100.000 = 500.000 (BKP, PPN 12% = 60.000)
                "buy_price": 100000.0
            },
            {
                "product_id": data["prod_non_taxable"].id,
                "ordered_qty": 4, # 4 x 50.000 = 200.000 (Non-BKP, PPN = 0)
                "buy_price": 50000.0
            }
        ]
    }
    res_po = client.post("/api/procurement/orders", json=po_payload, headers=headers)
    assert res_po.status_code == 200, res_po.text
    po_data = res_po.json()

    assert po_data["subtotal"] == 700000.0
    assert po_data["dpp"] == 500000.0
    assert po_data["tax_percent"] == 12.0
    assert po_data["tax_amount"] == 60000.0
    assert po_data["grand_total"] == 760000.0

    # 2. Proses Penerimaan Barang (BPB) merujuk ke PO di atas
    bpb_payload = {
        "po_id": po_data["id"],
        "store_id": data["store"].id,
        "supplier_id": data["supp_pkp"].id,
        "delivery_note_no": "SJ-TEST-PPN-001",
        "receipt_date": str(date.today()),
        "tax_percent": 12.0,
        "items": [
            {
                "product_id": data["prod_taxable"].id,
                "received_qty": 5,
                "buy_price": 100000.0
            },
            {
                "product_id": data["prod_non_taxable"].id,
                "received_qty": 4,
                "buy_price": 50000.0
            }
        ]
    }
    res_bpb = client.post("/api/procurement/receipts", json=bpb_payload, headers=headers)
    assert res_bpb.status_code == 200, res_bpb.text
    bpb_data = res_bpb.json()

    assert bpb_data["subtotal"] == 700000.0
    assert bpb_data["dpp"] == 500000.0
    assert bpb_data["tax_percent"] == 12.0
    assert bpb_data["tax_amount"] == 60000.0
    assert bpb_data["grand_total"] == 760000.0

    # 3. Verifikasi Utang Usaha (Accounts Payable)
    ap = db.query(AccountsPayable).filter(AccountsPayable.goods_receipt_id == bpb_data["id"]).first()
    assert ap is not None
    assert float(ap.total_amount) == 760000.0, "AP harus mencatat nilai total pembelian termasuk PPN Masukan"
    assert float(ap.remaining_amount) == 760000.0
    assert "PPN masukan" in (ap.notes or "")
