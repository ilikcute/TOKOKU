import os
import sys
import time
from datetime import date
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from main import app
from app.database import get_db
from app.models import (
    Category, ClosingStatusEnum, GoodsReceipt, MonthlyClosing,
    Product, ProductStock, Supplier, User, WarehouseStore,
)

client = TestClient(app)
RUN_TAG = f"{os.getpid() % 1000}-{int(time.time()) % 1000000}"
TODAY = date.today()


@pytest.fixture(scope="module")
def eom_guard_data():
    db = next(get_db())
    try:
        admin = db.query(User).filter(User.username == "admin").first()
        assert admin is not None

        store = WarehouseStore(
            code=f"STR-EOMG-{RUN_TAG}",
            name=f"Store EOM Guard {RUN_TAG}",
            type="STORE",
            address="Jl. EOM Guard",
            phone="0812345678",
        )
        db.add(store)
        db.commit()
        db.refresh(store)

        supp = Supplier(
            code=f"SUP-EOMG-{RUN_TAG}",
            name=f"Supplier EOM Guard {RUN_TAG}",
            payment_terms_days=30,
            is_pkp=False,
            is_active=True,
        )
        db.add(supp)
        db.commit()
        db.refresh(supp)

        cat = Category(name=f"KAT-EOMG-{RUN_TAG}", default_is_taxable=False)
        db.add(cat)
        db.commit()
        db.refresh(cat)

        prod = Product(
            code=f"EOMG-PRD-{RUN_TAG}",
            sku=f"EOMG-SKU-{RUN_TAG}",
            barcode=f"EOMG-BC-{RUN_TAG}",
            name=f"Produk EOM Guard {RUN_TAG}",
            category_id=cat.id,
            supplier_id=supp.id,
            buy_price=10000.0,
            sell_price=15000.0,
            unit="PCS",
            is_taxable=False,
            is_active=True,
        )
        db.add(prod)
        db.commit()
        db.refresh(prod)

        db.add(ProductStock(
            product_id=prod.id,
            warehouse_store_id=store.id,
            rack_shelf_id=None,
            stock_qty=Decimal("0.000"),
        ))
        db.commit()

        ids = {
            "store_id": int(store.id),
            "supplier_id": int(supp.id),
            "product_id": int(prod.id),
            "user_id": int(admin.id),
        }
    finally:
        db.close()

    login = client.post("/api/auth/login", json={"username": "admin", "password": "admin123"})
    assert login.status_code == 200, login.text
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    yield {**ids, "headers": headers}


def _receipt_payload(data, qty):
    return {
        "po_id": None,
        "store_id": data["store_id"],
        "supplier_id": data["supplier_id"],
        "delivery_note_no": f"SJ-EOMG-{RUN_TAG}",
        "receipt_date": TODAY.strftime("%Y-%m-%d"),
        "payment_term": "TEMPO",
        "notes": "Uji penerimaan pada periode terkunci",
        "items": [{
            "product_id": data["product_id"],
            "received_qty": qty,
            "buy_price": 10000.0,
        }],
    }


def test_locked_period_journal_hook_returns_400(eom_guard_data):
    """BPB dan retur pembelian di periode EOM LOCKED harus 400, bukan 500 unhandled."""
    data = eom_guard_data

    # 1. BPB pertama dibuat saat periode masih terbuka.
    first = client.post("/api/procurement/receipts", json=_receipt_payload(data, 10), headers=data["headers"])
    assert first.status_code == 200, first.text
    receipt_id = first.json()["id"]

    # 2. Kunci periode berjalan untuk toko uji ini saja.
    db = next(get_db())
    try:
        db.add(MonthlyClosing(
            closing_no=f"EOMG-{RUN_TAG}",
            store_id=data["store_id"],
            period_year=TODAY.year,
            period_month=TODAY.month,
            total_days_operated=1,
            total_shifts=1,
            total_transactions=1,
            grand_total_sales=0.0,
            total_cash=0.0,
            total_qris=0.0,
            total_debit=0.0,
            total_credit=0.0,
            total_discrepancy=0.0,
            total_inventory_items=0,
            total_inventory_cost_value=0.0,
            total_dpp=0.0,
            total_tax=0.0,
            closed_by=data["user_id"],
            status=ClosingStatusEnum.LOCKED,
            notes="Locked untuk uji regresi guard jurnal",
        ))
        db.commit()
    finally:
        db.close()

    # 3. BPB baru di periode terkunci -> 400 dengan pesan bisnis yang jelas.
    blocked_gr = client.post("/api/procurement/receipts", json=_receipt_payload(data, 2), headers=data["headers"])
    assert blocked_gr.status_code == 400, blocked_gr.text
    assert "EOM LOCKED" in blocked_gr.json()["error"]["message"]

    # 4. Retur pembelian di periode terkunci -> 400 juga.
    blocked_ret = client.post("/api/procurement/returns", json={
        "store_id": data["store_id"],
        "supplier_id": data["supplier_id"],
        "receipt_id": receipt_id,
        "reason": "Uji periode terkunci",
        "items": [{
            "product_id": data["product_id"],
            "return_qty": 1,
            "buy_price": 10000.0,
            "reason": "Uji",
        }],
    }, headers=data["headers"])
    assert blocked_ret.status_code == 400, blocked_ret.text
    assert "EOM LOCKED" in blocked_ret.json()["error"]["message"]

    # 5. Transaksi yang ditolak tidak boleh meninggalkan dokumen setengah jadi.
    db = next(get_db())
    try:
        assert db.query(GoodsReceipt).filter(GoodsReceipt.store_id == data["store_id"]).count() == 1
    finally:
        db.close()


def test_unclosed_month_not_locked_by_orphan_eom_journal_or_recalc(eom_guard_data):
    """
    Memastikan bulan yang belum pernah di-EOM oleh pengguna (tidak ada record MonthlyClosing):
    1. is_period_locked mengembalikan False meskipun ada record JournalEntry EOM_CLOSING orphan.
    2. post_eom_closing(lock_store=False) menolak membuat jurnal EOM jika belum ada MonthlyClosing.
    3. recalculate_and_heal_financial_journals tidak membuat jurnal EOM untuk bulan yang belum di-EOM.
    """
    from app.services.journal_service import (
        is_period_locked, post_eom_closing, recalculate_and_heal_financial_journals, post_entry
    )
    from app.models import JournalEntry, JournalSourceTypeEnum, JournalEntryStatusEnum

    data = eom_guard_data
    store_id = data["store_id"]
    unclosed_year = TODAY.year
    # Pilih bulan yang pasti belum di-EOM pada toko uji coba ini (misal bulan ini)
    unclosed_month = TODAY.month

    db = next(get_db())
    try:
        # Pastikan tidak ada MonthlyClosing untuk periode ini
        db.query(MonthlyClosing).filter(
            MonthlyClosing.store_id == store_id,
            MonthlyClosing.period_year == unclosed_year,
            MonthlyClosing.period_month == unclosed_month
        ).delete()
        db.commit()

        # 1. Cek is_period_locked awal -> harus False
        assert is_period_locked(db, store_id, unclosed_year, unclosed_month) is False

        # 2. post_eom_closing dengan lock_store=False (recalc) harus menolak dan return None
        result = post_eom_closing(db, store_id, unclosed_year, unclosed_month, user_id=data["user_id"], lock_store=False)
        assert result is None

        # 3. Buat orphan JournalEntry EOM_CLOSING buatan
        orphan_je = post_entry(
            db=db,
            store_id=store_id,
            entry_date=date(unclosed_year, unclosed_month, 1),
            source_type=JournalSourceTypeEnum.EOM_CLOSING,
            source_ref=f"EOM-TEST-ORPHAN-{store_id}-{unclosed_year}{unclosed_month:02d}",
            description="Test Orphan EOM",
            lines=[
                {"account_code": "1101", "debit": Decimal("1000.00"), "credit": Decimal("0.00")},
                {"account_code": "4101", "debit": Decimal("0.00"), "credit": Decimal("1000.00")},
            ],
            created_by=data["user_id"]
        )
        assert orphan_je is not None

        # 4. is_period_locked HARUS tetap False karena tidak ada MonthlyClosing yang sah
        assert is_period_locked(db, store_id, unclosed_year, unclosed_month) is False

        # 5. Jalankan recalculate_and_heal_financial_journals -> orphan harus di-reverse dan tidak di-repost
        recalc_res = recalculate_and_heal_financial_journals(db, store_id=store_id, user_id=data["user_id"])
        assert recalc_res["status"] == "success"

        # Verifikasi bahwa tidak ada jurnal EOM aktif (POSTED) untuk bulan ini
        active_eoms = db.query(JournalEntry).filter(
            JournalEntry.store_id == store_id,
            JournalEntry.period_year == unclosed_year,
            JournalEntry.period_month == unclosed_month,
            JournalEntry.source_type == JournalSourceTypeEnum.EOM_CLOSING,
            JournalEntry.status == JournalEntryStatusEnum.POSTED
        ).count()
        assert active_eoms == 0
    finally:
        db.close()
