import pytest
from datetime import datetime
from fastapi.testclient import TestClient

from main import app
from app.database import get_db
from app.models import (
    Transaction, ShiftLog, WarehouseStore, User, PaymentMethodEnum
)

client = TestClient(app)


@pytest.fixture
def seeded_transactions():
    """Seed 5 transaksi + 1 shift untuk uji bounded query & kontrak paginasi ekspor."""
    db = next(get_db())
    store = WarehouseStore(code="TST-EXP", name="Toko Test Export")
    db.add(store)
    db.flush()
    admin = db.query(User).filter(User.username == "admin").first()
    assert admin is not None

    shift = ShiftLog(shift_number="Shift Ekspor", store_id=store.id, user_id=admin.id)
    db.add(shift)
    db.flush()

    created = []
    for i in range(1, 6):
        trx = Transaction(
            transaction_no=f"TST-EXP-{i:04d}",
            shift_id=shift.id,
            store_id=store.id,
            user_id=admin.id,
            customer_name=f"Umum",
            subtotal=1000 * i,
            grand_total=1000 * i,
            payment_method=PaymentMethodEnum.CASH,
            pay_amount=1000 * i,
            change_amount=0,
            status="COMPLETED",
            created_at=datetime(2026, 9, 1, 8 + i, 0, 0),
        )
        db.add(trx)
        created.append(trx)
    db.commit()
    for t in created:
        db.refresh(t)

    yield store, created

    for t in created:
        db.delete(t)
    db.delete(shift)
    db.delete(store)
    db.commit()
    db.close()


def _admin_headers():
    login = client.post("/api/auth/login", json={"username": "admin", "password": "admin123"})
    assert login.status_code == 200, login.text
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


def test_transactions_list_bounded_without_page(seeded_transactions):
    """Tanpa `page`, endpoint tetap bounded (max 500) meski filter rentang tanggal luas."""
    store, _ = seeded_transactions
    headers = _admin_headers()

    res = client.get("/api/pos/transactions", headers=headers, params={
        "store_id": store.id,
        "start_date": "2020-01-01",
        "end_date": "2030-12-31",
    })
    assert res.status_code == 200
    data = res.json()
    assert isinstance(data, list)
    assert len(data) == 5
    assert len(data) <= 500


def test_transactions_limit_capped_at_500(seeded_transactions):
    """Request `limit` di atas 500 wajib 422 (invalid) — tidak ada payload raksasa."""
    headers = _admin_headers()
    ok = client.get("/api/pos/transactions", headers=headers, params={"limit": 500})
    assert ok.status_code == 200
    assert len(ok.json()) <= 500

    bad = client.get("/api/pos/transactions", headers=headers, params={"limit": 501})
    assert bad.status_code == 422


def test_transactions_pagination_contract_used_by_chunked_export(seeded_transactions):
    """Kontrak paginasi (total_count + items) yang dipakai `get_all_pos_transactions`
    harus konsisten: akumulasi seluruh halaman == total_count."""
    store, _ = seeded_transactions
    headers = _admin_headers()

    page1 = client.get("/api/pos/transactions", headers=headers, params={
        "store_id": store.id,
        "page": 1,
        "limit": 2,
    })
    assert page1.status_code == 200
    j1 = page1.json()
    assert j1["total_count"] == 5
    assert j1["total_pages"] == 3
    assert len(j1["items"]) == 2

    page3 = client.get("/api/pos/transactions", headers=headers, params={
        "store_id": store.id,
        "page": 3,
        "limit": 2,
    })
    assert page3.status_code == 200
    j3 = page3.json()
    assert len(j3["items"]) == 1

    accumulated = len(j1["items"]) + len(
        client.get("/api/pos/transactions", headers=headers, params={
            "store_id": store.id, "page": 2, "limit": 2,
        }).json()["items"]
    ) + len(j3["items"])
    assert accumulated == j1["total_count"] == 5


def test_transactions_filtered_unbounded_no_longer_all(seeded_transactions):
    """Setelah remediasi, page=1..N tidak pernah mereturn seluruh tabel dalam satu respons."""
    store, _ = seeded_transactions
    headers = _admin_headers()
    res = client.get("/api/pos/transactions", headers=headers, params={
        "store_id": store.id,
        "limit": 3,
    })
    assert res.status_code == 200
    data = res.json()
    assert isinstance(data, list)
    assert len(data) == 3