import time
import pytest
from fastapi.testclient import TestClient
from main import app
from app.database import get_db, SessionLocal
from app.models import Product, PriceTagQueue, PriceTagStatusEnum
from desktop.api_client import APIClient

client = TestClient(app)

def get_auth_headers(client):
    for pwd in ["123", "GIBRAN", "admin", "admin123", "secret"]:
        res = client.post("/api/auth/token", data={"username": "admin", "password": pwd})
        if res.status_code == 200:
            return {"Authorization": f"Bearer {res.json()['access_token']}"}
    return {}

def test_search_products_light_matches_sku_code_and_barcode():
    headers = get_auth_headers(client)
    db = SessionLocal()
    suffix = str(int(time.time() * 1000))[-8:]
    sku = f"SK-{suffix}"
    code = f"0000{suffix}"
    barcode = f"899{suffix}"
    row = None
    try:
        row = Product(
            name=f"Produk Cari {suffix}", barcode=barcode,
            code=code, sku=sku, sell_price=15000, buy_price=12000, unit="PCS"
        )
        db.add(row)
        db.commit()
        db.refresh(row)

        for q in (sku, code, barcode):
            res = client.get("/api/products/search", params={"q": q, "limit": 5}, headers=headers)
            assert res.status_code == 200, res.text
            items = res.json()
            assert any(p["id"] == row.id for p in items), f"q={q} tidak menemukan produk"

        fields = res.json()[0]
        for key in ("id", "name", "barcode", "code", "sku", "unit", "sell_price"):
            assert key in fields, f"field {key} tidak ada dalam respons"
    finally:
        if row is not None:
            db.query(Product).filter(Product.id == row.id).delete()
            db.commit()
        db.close()

def test_mark_price_tags_printed_accepts_both_dict_and_list():
    headers = get_auth_headers(client)
    db = SessionLocal()
    try:
        # Create a test product if none
        prod = db.query(Product).first()
        if not prod:
            prod = Product(name="Test Product Tag", barcode="8991234567890", sell_price=10000, buy_price=8000)
            db.add(prod)
            db.commit()
            db.refresh(prod)

        q1 = PriceTagQueue(product_id=prod.id, old_price=9000, new_price=10000, status=PriceTagStatusEnum.PENDING)
        q2 = PriceTagQueue(product_id=prod.id, old_price=10000, new_price=11000, status=PriceTagStatusEnum.PENDING)
        db.add_all([q1, q2])
        db.commit()
        db.refresh(q1)
        db.refresh(q2)

        # Test with dict payload
        res1 = client.post("/api/products/price-tags/mark-printed", json={"ids": [q1.id]}, headers=headers)
        print("res1 status:", res1.status_code, res1.json())
        assert res1.status_code == 200
        
        db.rollback()
        updated_q1 = db.query(PriceTagQueue).filter(PriceTagQueue.id == q1.id).first()
        print("updated_q1 status:", updated_q1.status)
        assert updated_q1.status == PriceTagStatusEnum.PRINTED

        # Test with list payload (which previously caused 422 validation error)
        res2 = client.post("/api/products/price-tags/mark-printed", json=[q2.id], headers=headers)
        print("res2 status:", res2.status_code, res2.json())
        assert res2.status_code == 200
        
        db.rollback()
        updated_q2 = db.query(PriceTagQueue).filter(PriceTagQueue.id == q2.id).first()
        print("updated_q2 status:", updated_q2.status)
        assert updated_q2.status == PriceTagStatusEnum.PRINTED

        # Clean up
        db.delete(updated_q1)
        db.delete(updated_q2)
        db.commit()
    finally:
        db.close()


def test_price_tags_queue_batch_api_and_dialog_modes():
    headers = get_auth_headers(client)
    db = SessionLocal()
    created_prods = []
    created_queues = []
    suffix = str(int(time.time() * 1000))[-8:]
    try:
        p1 = Product(name=f"Batch Tag 1 {suffix}", barcode=f"8991{suffix}", code=f"BT1-{suffix}", sku=f"SK-BT1-{suffix}", sell_price=12000, buy_price=10000, unit="PCS")
        p2 = Product(name=f"Batch Tag 2 {suffix}", barcode=f"8992{suffix}", code=f"BT2-{suffix}", sku=f"SK-BT2-{suffix}", sell_price=25000, buy_price=20000, unit="PCS")
        db.add_all([p1, p2])
        db.commit()
        db.refresh(p1)
        db.refresh(p2)
        created_prods.extend([p1, p2])

        # 1. Test POST /api/products/price-tags/queue-batch with product_ids
        res = client.post(
            "/api/products/price-tags/queue-batch",
            json={"product_ids": [p1.id, p2.id]},
            headers=headers
        )
        assert res.status_code == 200, res.text
        data = res.json()
        assert data.get("count") == 2

        # Verify items in database (rollback test session to view newly committed rows from client request)
        db.rollback()
        q_items = db.query(PriceTagQueue).filter(PriceTagQueue.product_id.in_([p1.id, p2.id])).all()
        assert len(q_items) == 2
        for q in q_items:
            assert q.status == PriceTagStatusEnum.PENDING
            created_queues.append(q)

        # 2. Test duplicate prevention (attempt re-adding when still PENDING)
        res_dup = client.post(
            "/api/products/price-tags/queue-batch",
            json={"product_ids": [p1.id, p2.id]},
            headers=headers
        )
        assert res_dup.status_code == 200
        assert res_dup.json().get("count") == 0

        # 3. Test AddPriceTagQueueDialog structure (4 tabs: Scan Satuan, Kategori, Rak, Promo)
        import tkinter as tk
        try:
            root = tk.Tk()
            root.withdraw()
            from desktop.views.pricetag_view import AddPriceTagQueueDialog
            dlg = AddPriceTagQueueDialog(root, products=[], on_success=lambda: None)
            assert hasattr(dlg, "notebook")
            assert hasattr(dlg, "tab_single")
            assert hasattr(dlg, "tab_cat")
            assert hasattr(dlg, "tab_rack")
            assert hasattr(dlg, "tab_promo")
            assert len(dlg.notebook.tabs()) == 4
            dlg.destroy()
            root.destroy()
        except tk.TclError:
            pass  # Headless display environment
    finally:
        try:
            db.rollback()
            if created_prods:
                prod_ids = [p.id for p in created_prods]
                db.query(PriceTagQueue).filter(PriceTagQueue.product_id.in_(prod_ids)).delete(synchronize_session=False)
                db.commit()
            for p in created_prods:
                db.delete(p)
            db.commit()
        except Exception:
            db.rollback()
        finally:
            db.close()
