import pytest
from datetime import date
from pydantic import ValidationError
from fastapi.testclient import TestClient

from main import app
from app.database import get_db
from app.models import (
    WarehouseStore, Supplier, User, PurchaseOrder, GoodsReceipt,
    POStatusEnum
)
from app.schemas import PromotionCreate, PromotionUpdate, PromoSimulationRequest

client = TestClient(app)


@pytest.fixture
def procurement_scope():
    """Seed supplier + PO + BPB khusus Fase 3 (terisolasi, dibersihkan usai test)."""
    db = next(get_db())
    store = WarehouseStore(code="TST-F3-STORE", name="Toko Test Fase 3")
    db.add(store)
    db.flush()
    supplier = Supplier(code="TST-F3-SUP", name="Supplier Test Fase 3")
    db.add(supplier)
    db.flush()
    admin = db.query(User).filter(User.username == "admin").first()
    assert admin is not None

    po = PurchaseOrder(
        po_no="PO-F3-00001",
        store_id=store.id,
        supplier_id=supplier.id,
        user_id=admin.id,
        order_date=date(2026, 9, 2),
        status=POStatusEnum.ORDERED,
        notes="kata-kunci-unik-fase3",
        grand_total=100000,
    )
    db.add(po)
    db.flush()

    gr = GoodsReceipt(
        receipt_no="BPB-F3-00001",
        po_id=po.id,
        store_id=store.id,
        supplier_id=supplier.id,
        user_id=admin.id,
        delivery_note_no="SJ-F3-0001",
        receipt_date=date(2026, 9, 3),
        total_amount=100000,
        notes="kata-kunci-unik-notes-fase3",
    )
    db.add(gr)
    db.commit()
    for obj in (store, supplier, po, gr):
        db.refresh(obj)

    yield {"store": store, "supplier": supplier, "po": po, "gr": gr}

    db.delete(gr)
    db.delete(po)
    db.delete(supplier)
    db.delete(store)
    db.commit()
    db.close()


def _admin_headers():
    login = client.post("/api/auth/login", json={"username": "admin", "password": "admin123"})
    assert login.status_code == 200, login.text
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


# =============================================================
# 3.1 — Schema promo menolak nilai negatif / di luar rentang
# =============================================================
def test_promo_create_rejects_negative_and_out_of_range():
    with pytest.raises(ValidationError):
        PromotionCreate(name="Promo A", reward_qty=0)
    with pytest.raises(ValidationError):
        PromotionCreate(name="Promo A", min_purchase_qty=0)
    with pytest.raises(ValidationError):
        PromotionCreate(name="Promo A", discount_percent=-1)
    with pytest.raises(ValidationError):
        PromotionCreate(name="Promo A", discount_percent=101)
    with pytest.raises(ValidationError):
        PromotionCreate(name="Promo A", discount_amount=-0.01)
    with pytest.raises(ValidationError):
        PromotionCreate(name="Promo A", min_purchase_amount=-5)

    ok = PromotionCreate(name="Promo A", discount_percent=10.0, discount_amount=0.0)
    assert ok.min_purchase_qty == 1


def test_promo_update_and_simulation_reject_negative():
    with pytest.raises(ValidationError):
        PromotionUpdate(reward_qty=0)
    with pytest.raises(ValidationError):
        PromotionUpdate(discount_percent=-1)
    with pytest.raises(ValidationError):
        PromotionUpdate(min_purchase_amount=-1)

    assert PromotionUpdate().model_dump().get("discount_percent") is None

    with pytest.raises(ValidationError):
        PromoSimulationRequest(discount_percent=120)
    with pytest.raises(ValidationError):
        PromoSimulationRequest(reward_qty=0)


# =============================================================
# 3.2 — Backend /orders: q + pagination bounded
# =============================================================
def test_purchase_orders_q_and_pagination(procurement_scope):
    store = procurement_scope["store"]
    po = procurement_scope["po"]
    headers = _admin_headers()

    by_q = client.get("/api/procurement/orders", headers=headers, params={
        "store_id": store.id, "q": "PO-F3-00001"
    })
    assert by_q.status_code == 200
    assert any(i["id"] == po.id for i in by_q.json())

    by_status = client.get("/api/procurement/orders", headers=headers, params={
        "store_id": store.id, "status_filter": "ORDERED"
    })
    assert by_status.status_code == 200
    assert any(i["id"] == po.id for i in by_status.json())

    no_match = client.get("/api/procurement/orders", headers=headers, params={
        "store_id": store.id, "q": "TIDAK-ADA-SAMASEKALI"
    })
    assert no_match.status_code == 200
    assert no_match.json() == []

    paged = client.get("/api/procurement/orders", headers=headers, params={
        "store_id": store.id, "page": 1, "limit": 2
    })
    assert paged.status_code == 200
    body = paged.json()
    assert isinstance(body, dict)
    assert "total_count" in body and "items" in body
    assert len(body["items"]) <= 2

    over = client.get("/api/procurement/orders", headers=headers, params={
        "store_id": store.id, "limit": 501
    })
    assert over.status_code == 422


# =============================================================
# 3.3 — Backend /receipts: q (termasuk notes) + pagination bounded
# =============================================================
def test_goods_receipts_q_includes_notes_and_pagination(procurement_scope):
    store = procurement_scope["store"]
    gr = procurement_scope["gr"]
    headers = _admin_headers()

    by_no = client.get("/api/procurement/receipts", headers=headers, params={
        "store_id": store.id, "q": "BPB-F3-00001"
    })
    assert by_no.status_code == 200
    assert any(i["id"] == gr.id for i in by_no.json())

    by_notes = client.get("/api/procurement/receipts", headers=headers, params={
        "store_id": store.id, "q": "kata-kunci-unik-notes"
    })
    assert by_notes.status_code == 200
    assert any(i["id"] == gr.id for i in by_notes.json())

    paged = client.get("/api/procurement/receipts", headers=headers, params={
        "store_id": store.id, "page": 1, "limit": 2
    })
    assert paged.status_code == 200
    body = paged.json()
    assert isinstance(body, dict)
    assert "total_count" in body and "items" in body

    over = client.get("/api/procurement/receipts", headers=headers, params={
        "store_id": store.id, "limit": 501
    })
    assert over.status_code == 422