import pytest
from fastapi.testclient import TestClient
from datetime import datetime

from main import app
from app.database import get_db, SessionLocal
from app.models import Category, User, WarehouseStore, ShiftLog, ShiftStatusEnum, Product, ProductStock, Transaction, TransactionDetail, PaymentMethodEnum
from app.auth import get_password_hash, create_access_token

client = TestClient(app)

@pytest.fixture
def db_session():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

def get_auth_token(db):
    user = db.query(User).filter(User.is_active == True).first()
    assert user is not None, "No active user found in DB"
    return create_access_token(data={"sub": user.username})

def test_category_crud_including_update(db_session):
    """
    ⚡ Verifikasi UI-002: Endpoint PUT /api/products/categories/{cat_id}
    berhasil memperbarui nama, deskripsi, dan status kategori.
    """
    token = get_auth_token(db_session)
    headers = {"Authorization": f"Bearer {token}"}

    cat_name = f"CatTest_{datetime.now().strftime('%H%M%S%f')}"
    # 1. Create Category
    res_create = client.post("/api/products/categories", json={"name": cat_name, "description": "Draf Awal"}, headers=headers)
    assert res_create.status_code == 200
    cat_id = res_create.json()["id"]

    # 2. Update Category (PUT)
    updated_name = f"{cat_name}_Updated"
    res_update = client.put(f"/api/products/categories/{cat_id}", json={
        "name": updated_name,
        "description": "Deskripsi Baru Terverifikasi",
        "is_active": True
    }, headers=headers)
    assert res_update.status_code == 200
    data = res_update.json()
    assert data["name"] == updated_name
    assert data["description"] == "Deskripsi Baru Terverifikasi"

    # 3. Clean up / Delete
    res_del = client.delete(f"/api/products/categories/{cat_id}", headers=headers)
    assert res_del.status_code == 200

def test_pos_transaction_detail_and_sales_return_flow(db_session):
    """
    ⚡ Verifikasi UI-001: Alur lengkap Retur Penjualan Kasir:
    1. Checkout POS normal
    2. Lookup transaksi asal via GET /api/pos/transactions/{trx_no}
    3. Eksekusi retur via POST /api/pos/return
    4. Verifikasi stok bertambah kembali dan omset kasir terpotong secara benar
    """
    token = get_auth_token(db_session)
    headers = {"Authorization": f"Bearer {token}"}

    # Ambil kasir & store
    user = db_session.query(User).filter(User.username == "admin").first()
    store = db_session.query(WarehouseStore).first()
    assert store is not None

    # Buat shift kasir aktif
    shift = ShiftLog(
        user_id=user.id,
        store_id=store.id,
        register_no="REG-RETUR-01",
        shift_number="SHIFT-RET-01",
        initial_cash_float=200000.0,
        total_cash_sales=0.0,
        total_qris_sales=0.0,
        total_debit_sales=0.0,
        status=ShiftStatusEnum.OPEN
    )
    db_session.add(shift)
    db_session.commit()
    db_session.refresh(shift)

    # Ambil produk dengan stok
    stock_rec = db_session.query(ProductStock).filter(
        ProductStock.warehouse_store_id == store.id,
        ProductStock.stock_qty >= 5
    ).first()
    assert stock_rec is not None
    product = db_session.query(Product).filter(Product.id == stock_rec.product_id).first()
    initial_stock = stock_rec.stock_qty
    stock_id = stock_rec.id
    shelf_id = stock_rec.rack_shelf_id

    # 1. Checkout 2 unit
    checkout_payload = {
        "shift_id": shift.id,
        "store_id": store.id,
        "customer_name": "Konsumen Retur Test",
        "payment_method": "CASH",
        "pay_amount": float(product.sell_price * 2),
        "items": [{
            "product_id": product.id,
            "rack_shelf_id": shelf_id,
            "qty": 2,
            "sell_price": float(product.sell_price),
            "discount_amount": 0.0
        }]
    }
    res_co = client.post("/api/pos/checkout", json=checkout_payload, headers=headers)
    assert res_co.status_code == 200
    co_data = res_co.json()
    trx_no = co_data.get("receipt", {}).get("transaction_no") or co_data.get("transaction_no")
    assert trx_no is not None

    # Stok berkurang 2
    db_session.rollback()
    stock_after_co = db_session.query(ProductStock).filter(ProductStock.id == stock_id).first()
    assert stock_after_co.stock_qty == initial_stock - 2

    # 2. Lookup transaksi asal
    res_lookup = client.get(f"/api/pos/transactions/{trx_no}", headers=headers)
    assert res_lookup.status_code == 200
    trx_data = res_lookup.json()
    assert trx_data["transaction_no"] == trx_no
    assert len(trx_data["items"]) >= 1
    item_meta = trx_data["items"][0]
    assert item_meta["product_id"] == product.id
    assert item_meta["qty"] == 2

    # 3. Proses Retur 1 unit barang
    return_payload = {
        "transaction_no": trx_no,
        "shift_id": shift.id,
        "store_id": store.id,
        "refund_method": "CASH",
        "notes": "Kemasan rusak saat dibuka di rumah",
        "items": [{
            "product_id": product.id,
            "rack_shelf_id": shelf_id,
            "qty": 1,
            "reason": "Barang Cacat"
        }]
    }
    res_ret = client.post("/api/pos/return", json=return_payload, headers=headers)
    assert res_ret.status_code == 200
    ret_summary = res_ret.json()["return_summary"]
    assert ret_summary["original_transaction_no"] == trx_no
    assert ret_summary["total_refund_amount"] == float(product.sell_price)

    # 4. Verifikasi stok bertambah kembali 1
    db_session.rollback()
    stock_after_ret = db_session.query(ProductStock).filter(ProductStock.id == stock_id).first()
    assert stock_after_ret.stock_qty == initial_stock - 1

    # Verifikasi omset shift terpotong
    db_session.refresh(shift)
    expected_sales = float(product.sell_price * 2) - float(product.sell_price)
    assert abs(float(shift.total_cash_sales) - expected_sales) < 0.01

    # Cleanup shift
    shift.status = ShiftStatusEnum.CLOSED
    db_session.commit()


def test_pos_sales_return_view_gui():
    """
    ⚡ Verifikasi UI POSSalesReturnView:
    Pastikan view terinstansiasi, komponen pencarian, tabel barang,
    dan form settlement terkonfigurasi dengan benar tanpa error.
    """
    import tkinter as tk
    from unittest.mock import MagicMock
    from desktop.views.pos_sales_return_view import POSSalesReturnView

    try:
        root = tk.Tk()
        root.withdraw()
    except tk.TclError as e:
        pytest.skip(f"Tkinter environment not available: {e}")
    try:
        mock_app = MagicMock()
        mock_app.active_shift = {"id": 1, "status": "OPEN"}
        mock_app.current_user = {"id": 1, "username": "admin", "full_name": "Administrator"}

        view = POSSalesReturnView(root, main_app=mock_app)
        assert view is not None
        assert view.ent_trx_no is not None
        assert view.tree is not None
        assert view.cb_reason.get() == "Barang Rusak / Cacat"
        assert view.cb_refund_method.get() == "CASH"

        # Mock render transaction
        fake_trx = {
            "transaction_no": "TRX-TEST-001",
            "created_at": "2026-08-28 10:00:00",
            "cashier_name": "Kasir 1",
            "customer_name": "Budi",
            "payment_method": "CASH",
            "grand_total": 50000.0,
            "items": [{
                "product_id": 101,
                "product_name": "Indomie Goreng",
                "barcode": "8999901",
                "unit": "PCS",
                "qty": 3,
                "price": 3500.0,
                "rack_shelf_id": 1
            }]
        }
        view._render_transaction_details(fake_trx)
        assert len(view.return_items_state) == 1
        assert 101 in view.return_items_state
        assert view.return_items_state[101]["qty_orig"] == 3

        # Test toggle item
        view.tree.selection_set("101")
        view._toggle_selected_item()
        assert view.return_items_state[101]["selected"] is True
        assert view.lbl_total_refund.cget("text") != "Rp 0"

        # Test adjust qty
        view._adjust_selected_qty(-1)
        assert view.return_items_state[101]["qty_ret"] == 2

        # Test reset form
        view._reset_form()
        assert len(view.return_items_state) == 0
        assert view.lbl_total_refund.cget("text") == "Rp 0"
    finally:
        root.destroy()


def test_concurrent_sales_returns_generate_unique_return_no(db_session):
    """
    ⚡ CONC-005: Memverifikasi bahwa dua kasir yang memproses retur penjualan secara bersamaan
    tidak mengalami race-condition Duplicate entry pada return_no dan kedua nomor retur unik.
    """
    import concurrent.futures
    import time
    token = get_auth_token(db_session)
    headers = {"Authorization": f"Bearer {token}"}

    user = db_session.query(User).filter(User.username == "admin").first()
    store = db_session.query(WarehouseStore).first()
    shift = ShiftLog(
        user_id=user.id,
        store_id=store.id,
        register_no="REG-RETUR-CONC",
        shift_number=f"SHIFT-CONC-{int(time.time()*1000)%100000}",
        initial_cash_float=200000.0,
        total_cash_sales=0.0,
        total_qris_sales=0.0,
        total_debit_sales=0.0,
        status=ShiftStatusEnum.OPEN
    )
    db_session.add(shift)
    db_session.commit()
    db_session.refresh(shift)

    # Siapkan produk aktif untuk 2 retur
    stock_rec = db_session.query(ProductStock).join(
        Product, Product.id == ProductStock.product_id
    ).filter(
        ProductStock.warehouse_store_id == store.id,
        ProductStock.stock_qty >= 10,
        Product.is_active == True,
    ).first()
    product = db_session.query(Product).filter(Product.id == stock_rec.product_id).first()

    # Checkout 4 unit
    checkout_payload = {
        "shift_id": shift.id,
        "store_id": store.id,
        "customer_name": "Pembeli Bersamaan",
        "payment_method": "CASH",
        "pay_amount": float(product.sell_price * 4),
        "items": [{
            "product_id": product.id,
            "rack_shelf_id": stock_rec.rack_shelf_id,
            "qty": 4,
            "sell_price": float(product.sell_price),
            "discount_amount": 0.0
        }]
    }
    res_co = client.post("/api/pos/checkout", json=checkout_payload, headers=headers)
    assert res_co.status_code == 200, res_co.text
    trx_no = res_co.json().get("receipt", {}).get("transaction_no") or res_co.json().get("transaction_no")

    # Jalankan 2 request retur konkuren (masing-masing 1 unit)
    ret_payload_1 = {
        "transaction_no": trx_no,
        "shift_id": shift.id,
        "store_id": store.id,
        "refund_method": "CASH",
        "notes": "Retur kasir 1",
        "items": [{"product_id": product.id, "rack_shelf_id": stock_rec.rack_shelf_id, "qty": 1, "reason": "Cacat 1"}]
    }
    ret_payload_2 = {
        "transaction_no": trx_no,
        "shift_id": shift.id,
        "store_id": store.id,
        "refund_method": "CASH",
        "notes": "Retur kasir 2",
        "items": [{"product_id": product.id, "rack_shelf_id": stock_rec.rack_shelf_id, "qty": 1, "reason": "Cacat 2"}]
    }

    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as executor:
        f1 = executor.submit(client.post, "/api/pos/return", json=ret_payload_1, headers=headers)
        f2 = executor.submit(client.post, "/api/pos/return", json=ret_payload_2, headers=headers)
        res1 = f1.result()
        res2 = f2.result()

    assert res1.status_code == 200, f"Retur 1 gagal: {res1.text}"
    assert res2.status_code == 200, f"Retur 2 gagal: {res2.text}"

    data1 = res1.json()
    data2 = res2.json()

    assert data1["return_no"] != data2["return_no"], f"Nomor retur bertabrakan! {data1['return_no']} == {data2['return_no']}"
    assert data1["return_no"].startswith("SRET-")
    assert data2["return_no"].startswith("SRET-")


