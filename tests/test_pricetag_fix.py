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
