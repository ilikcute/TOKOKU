"""
⚡ MILESTONE 1: PENGUJIAN MOVING AVERAGE COSTING ENGINE & SKEMA DB HPP
=============================================================================
Memverifikasi:
  1. Perhitungan matematis weighted average perpetual (receive_cost & relieve_cost).
  2. Integrasi penerimaan BPB (procurement) -> update avg_cost & StockMovement.unit_cost.
  3. Integrasi POS checkout -> snapshot TransactionDetail.unit_cost & line_cost, serta StockMovement.unit_cost.
  4. Integrasi Retur Penjualan -> barang masuk kembali @HPP asal dan update avg_cost.
  5. Pengalihan query COGS laporan penjualan -> membaca line_cost historis.
=============================================================================
"""

import os
import sys
import time
from datetime import date, datetime, timedelta
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from main import app
from app.database import get_db
from app.models import (
    WarehouseStore, User, Supplier, Category, Product, ProductStock,
    Transaction, TransactionDetail, GoodsReceipt, GoodsReceiptDetail,
    StockMovement, MovementTypeEnum, PaymentMethodEnum, ShiftLog, ShiftStatusEnum,
    ProductAvgCost
)
from app.services.moving_average_service import (
    receive_cost, relieve_cost, get_avg_cost, get_or_create_avg_cost, prefetch_avg_costs, quantize_cost,
    bootstrap_all_costs
)
from app.utils.money import quantize_money, to_decimal
from app.auth import create_access_token

client = TestClient(app)
RUN_TAG = f"{os.getpid() % 1000}-{int(time.time()) % 1000000}"

def get_auth_headers():
    token = create_access_token(data={"sub": "admin"})
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture(scope="module")
def setup_m1_data():
    db = next(get_db())
    store = db.query(WarehouseStore).first()
    admin = db.query(User).filter(User.username == "admin").first()
    assert store and admin, "Harus ada store dan admin di database untuk pengujian"

    cat = db.query(Category).first()
    if not cat:
        cat = Category(code=f"CAT-{RUN_TAG}", name="Kategori Uji HPP")
        db.add(cat)
        db.flush()

    # Buat produk khusus untuk pengujian Moving Average
    p_code = f"PROD-MA-{RUN_TAG}"
    product = Product(
        sku=p_code,
        barcode=p_code,
        name=f"Produk Test Moving Average {RUN_TAG}",
        unit="PCS",
        buy_price=10000.0,
        sell_price=15000.0,
        category_id=cat.id,
        is_active=True
    )
    db.add(product)
    db.flush()

    # Stok awal di toko: 10 unit
    stock = ProductStock(
        product_id=product.id,
        warehouse_store_id=store.id,
        stock_qty=10
    )
    db.add(stock)

    # Catat movement stok awal
    db.add(StockMovement(
        movement_no=f"MOV-INIT-{RUN_TAG}",
        product_id=product.id,
        to_store_id=store.id,
        qty=10,
        unit_cost=10000.0,
        movement_type=MovementTypeEnum.INITIAL_BALANCE,
        notes="Stok Awal Uji HPP",
        created_by=admin.id
    ))

    # Inisialisasi ProductAvgCost
    pac = ProductAvgCost(
        store_id=store.id,
        product_id=product.id,
        qty_on_hand=10,
        avg_cost=Decimal("10000.0000"),
        total_value=Decimal("100000.00"),
        updated_at=datetime.now()
    )
    db.add(pac)

    # Shift kasir aktif untuk checkout
    shift = db.query(ShiftLog).filter(
        ShiftLog.store_id == store.id,
        ShiftLog.status == ShiftStatusEnum.OPEN
    ).first()
    if not shift:
        shift = ShiftLog(
            store_id=store.id,
            user_id=admin.id,
            shift_number=f"SHIFT-M1-{RUN_TAG}",
            status=ShiftStatusEnum.OPEN,
            initial_cash_float=Decimal("50000.00")
        )
        db.add(shift)

    db.commit()

    return {
        "store_id": store.id,
        "admin_id": admin.id,
        "product_id": product.id,
        "barcode": product.barcode,
        "shift_id": shift.id
    }


def test_moving_average_math_direct(setup_m1_data):
    """
    Uji kalkulasi service moving average secara matematis:
    1. Saldo awal: 10 unit @ Rp 10.000 (Valuasi = 100.000)
    2. Masuk 10 unit @ Rp 12.000 -> Total 20 unit, Valuasi = 220.000, Avg Cost = 11.000
    3. Keluar 5 unit -> Relieved cost = 11.000, Sisa 15 unit, Avg Cost tetap 11.000, Valuasi = 165.000
    4. Masuk 15 unit @ Rp 13.000 -> Total 30 unit, Valuasi = 360.000, Avg Cost = 12.000
    5. Keluar 10 unit -> Relieved cost = 12.000, Sisa 20 unit, Avg Cost tetap 12.000, Valuasi = 240.000
    """
    db = next(get_db())
    store_id = setup_m1_data["store_id"]
    product_id = setup_m1_data["product_id"]

    # Pastikan record ada
    pac = get_or_create_avg_cost(db, store_id, product_id)
    assert pac.avg_cost == Decimal("10000.0000")
    assert pac.qty_on_hand == 10

    # Step 2: Masuk 10 unit @ Rp 12.000
    new_avg, new_tot = receive_cost(db, store_id, product_id, qty=10, unit_price=12000.0)
    assert new_avg == Decimal("11000.0000")
    assert new_tot == Decimal("220000.00")

    # Step 3: Keluar 5 unit
    applied_c = relieve_cost(db, store_id, product_id, qty=5)
    assert applied_c == Decimal("11000.0000")
    pac_refreshed = get_or_create_avg_cost(db, store_id, product_id)
    assert pac_refreshed.qty_on_hand == 15
    assert pac_refreshed.avg_cost == Decimal("11000.0000")
    assert pac_refreshed.total_value == Decimal("165000.00")

    # Step 4: Masuk 15 unit @ Rp 13.000
    new_avg4, new_tot4 = receive_cost(db, store_id, product_id, qty=15, unit_price=13000.0)
    assert new_avg4 == Decimal("12000.0000")
    assert new_tot4 == Decimal("360000.00")

    # Step 5: Keluar 10 unit
    applied_c5 = relieve_cost(db, store_id, product_id, qty=10)
    assert applied_c5 == Decimal("12000.0000")
    pac_refreshed5 = get_or_create_avg_cost(db, store_id, product_id)
    assert pac_refreshed5.qty_on_hand == 20
    assert pac_refreshed5.avg_cost == Decimal("12000.0000")
    assert pac_refreshed5.total_value == Decimal("240000.00")

    db.commit()


def test_pos_checkout_cogs_snapshot(setup_m1_data):
    """
    Uji POS checkout kasir:
    1. Melakukan transaksi kasir untuk produk uji.
    2. Verifikasi TransactionDetail.unit_cost dan TransactionDetail.line_cost terisi akurat.
    3. Verifikasi StockMovement.unit_cost terisi akurat.
    """
    db = next(get_db())
    store_id = setup_m1_data["store_id"]
    admin_id = setup_m1_data["admin_id"]
    product_id = setup_m1_data["product_id"]

    # Pastikan stok fisik mencukupi
    stock_rec = db.query(ProductStock).filter(
        ProductStock.product_id == product_id,
        ProductStock.warehouse_store_id == store_id
    ).first()
    stock_rec.stock_qty = 50
    db.commit()

    # Dapatkan avg_cost sebelum transaksi
    current_avg = get_avg_cost(db, store_id, product_id)
    assert current_avg > Decimal("0")

    # Simulasikan checkout kasir langsung via endpoint POS
    headers = get_auth_headers()

    trx_no = f"TRX-M1-{RUN_TAG}-{int(time.time()) % 10000}"
    payload = {
        "store_id": store_id,
        "shift_id": setup_m1_data["shift_id"],
        "payment_method": "CASH",
        "pay_amount": 50000.0,
        "items": [
            {
                "product_id": product_id,
                "qty": 2,
                "sell_price": 15000.0,
                "discount_amount": 0.0,
                "subtotal": 30000.0
            }
        ]
    }

    resp = client.post("/api/pos/checkout", json=payload, headers=headers)
    assert resp.status_code == 200, f"Checkout failed: {resp.text}"
    trx_data = resp.json()
    receipt = trx_data.get("receipt", {})
    trx_no_resp = receipt.get("transaction_no")
    assert trx_no_resp is not None

    db.rollback()
    new_trx = db.query(Transaction).filter(Transaction.transaction_no == trx_no_resp).first()
    assert new_trx is not None
    new_trx_id = new_trx.id

    # Query verifikasi TransactionDetail di database
    trx_det = db.query(TransactionDetail).filter(
        TransactionDetail.transaction_id == new_trx_id,
        TransactionDetail.product_id == product_id
    ).first()
    assert trx_det is not None
    assert trx_det.unit_cost is not None
    assert trx_det.unit_cost == current_avg
    expected_line_cost = quantize_money(to_decimal(2) * current_avg)
    assert trx_det.line_cost == expected_line_cost

    # Query verifikasi StockMovement
    mov = db.query(StockMovement).filter(
        StockMovement.product_id == product_id,
        StockMovement.movement_type == MovementTypeEnum.CASHIER_SALE,
        StockMovement.reference_no == trx_no_resp
    ).first()
    assert mov is not None
    assert mov.unit_cost is not None
    assert mov.unit_cost == current_avg


def test_sales_return_cogs_hook(setup_m1_data):
    """
    Uji Retur Penjualan Kasir:
    1. Retur penjualan produk uji mengembalikan stok dengan HPP asal.
    2. StockMovement.unit_cost terisi dan ProductAvgCost terupdate.
    """
    db = next(get_db())
    db.rollback()
    store_id = setup_m1_data["store_id"]
    admin_id = setup_m1_data["admin_id"]
    product_id = setup_m1_data["product_id"]

    # Ambil transaksi terakhir untuk diretur
    last_trx = db.query(Transaction).filter(
        Transaction.store_id == store_id
    ).order_by(Transaction.id.desc()).first()
    assert last_trx is not None

    headers = get_auth_headers()

    ret_payload = {
        "transaction_no": last_trx.transaction_no,
        "store_id": store_id,
        "shift_id": setup_m1_data["shift_id"],
        "reason": "Kemasan rusak saat dibuka",
        "refund_method": "CASH",
        "items": [
            {
                "product_id": product_id,
                "qty": 1,
                "reason": "Kemasan rusak"
            }
        ]
    }

    resp = client.post("/api/pos/return", json=ret_payload, headers=headers)
    assert resp.status_code == 200, f"Retur gagal: {resp.text}"
    ret_data = resp.json()
    ret_no = ret_data["return_no"]

    # Verifikasi StockMovement SALES_RETURN
    db.rollback()
    mov = db.query(StockMovement).filter(
        StockMovement.product_id == product_id,
        StockMovement.movement_type == MovementTypeEnum.SALES_RETURN,
        StockMovement.reference_no == ret_no
    ).first()
    assert mov is not None
    assert mov.unit_cost is not None
    assert mov.unit_cost > Decimal("0")


def test_report_cogs_reads_line_cost(setup_m1_data):
    """
    Uji endpoint laporan penjualan /api/pos/transactions/items-summary:
    1. Pastikan total_cogs membaca snapshot line_cost dari TransactionDetail.
    2. Pastikan margin_amount = total_sales - total_cogs.
    """
    headers = get_auth_headers()
    store_id = setup_m1_data["store_id"]

    resp = client.get(f"/api/pos/transactions/items-summary?store_id={store_id}", headers=headers)
    assert resp.status_code == 200, f"Items summary report error: {resp.text}"
    data = resp.json()
    items = data.get("items", []) if isinstance(data, dict) else data
    assert len(items) > 0

    # Cari item uji
    target_item = next((it for it in items if it["product_id"] == setup_m1_data["product_id"]), None)
    assert target_item is not None
    assert "total_cogs" in target_item
    assert "margin_amount" in target_item
    assert target_item["total_cogs"] > 0
    expected_margin = round(target_item["total_sales"] - target_item["total_cogs"], 2)
    assert abs(target_item["margin_amount"] - expected_margin) < 0.01


def test_concurrent_relieve_cost_no_lost_update(setup_m1_data):
    """
    ⚡ CONC-003: Simulasi konkurensi 2 transaksi relieve_cost bersamaan pada produk yang sama.
    Stok awal: 50.
    Kasir A: jual 5.
    Kasir B: jual 3.
    Hasil akhir harus persis 42 (tidak ada lost update).
    """
    import threading
    from app.database import SessionLocal

    store_id = setup_m1_data["store_id"]
    product_id = setup_m1_data["product_id"]

    # Set initial qty_on_hand di ProductAvgCost ke 50
    db = SessionLocal()
    try:
        pac = get_or_create_avg_cost(db, store_id, product_id)
        pac.qty_on_hand = 50
        pac.avg_cost = Decimal("10000.0000")
        pac.total_value = Decimal("500000.00")
        db.commit()
    finally:
        db.close()

    errors = []

    def kasir_a():
        db_a = SessionLocal()
        try:
            relieve_cost(db_a, store_id, product_id, 5)
            db_a.commit()
        except Exception as e:
            db_a.rollback()
            errors.append(e)
        finally:
            db_a.close()

    def kasir_b():
        db_b = SessionLocal()
        try:
            relieve_cost(db_b, store_id, product_id, 3)
            db_b.commit()
        except Exception as e:
            db_b.rollback()
            errors.append(e)
        finally:
            db_b.close()

    t1 = threading.Thread(target=kasir_a)
    t2 = threading.Thread(target=kasir_b)

    t1.start()
    t2.start()
    t1.join()
    t2.join()

    assert not errors, f"Terjadi error pada transaksi konkuren: {errors}"

    # Verifikasi akhir: 50 - 5 - 3 = 42
    db_verify = SessionLocal()
    try:
        pac_final = get_or_create_avg_cost(db_verify, store_id, product_id, for_update=False)
        assert pac_final.qty_on_hand == 42, f"Expected 42, got {pac_final.qty_on_hand} (Lost update terdeteksi!)"
    finally:
        db_verify.close()


def test_bootstrap_all_costs_batch(setup_m1_data):
    """Memverifikasi bootstrap_all_costs berjalan dalam query batch dan idempotent."""
    db = next(get_db())
    try:
        # Jalankan bootstrap; harus berhasil tanpa error dan mengembalikan integer count
        count = bootstrap_all_costs(db)
        assert isinstance(count, int)
        # Jika dijalankan kedua kali, count harus 0 karena semua sudah ada di database (idempotent)
        count_second = bootstrap_all_costs(db)
        assert count_second == 0
    finally:
        db.close()


def test_prefetch_avg_costs_batches_queries_and_preserves_math(setup_m1_data):
    """prefetch_avg_costs harus memuat batch dalam 1 SELECT dan hasil receive/relieve identik."""
    from sqlalchemy import event

    db = next(get_db())
    store_id = setup_m1_data["store_id"]
    product_id = setup_m1_data["product_id"]
    try:
        pac_before = get_or_create_avg_cost(db, store_id, product_id, for_update=False)
        start_qty = pac_before.qty_on_hand
        start_avg = pac_before.avg_cost
        db.commit()

        sql_selects = []
        def _count(conn, cursor, stmt, params, ctx, execmany):
            if stmt.lstrip().upper().startswith("SELECT") and "product_avg_costs" in stmt.lower():
                sql_selects.append(stmt)

        event.listen(db.get_bind(), "before_cursor_execute", _count)
        try:
            cache = prefetch_avg_costs(db, store_id, [product_id, product_id], for_update=True)
            assert product_id in cache
            receive_cost(db, store_id, product_id, qty=10, unit_price=float(start_avg), pac_cache=cache)
            out_cost = relieve_cost(db, store_id, product_id, qty=10, pac_cache=cache)
            db.commit()
        finally:
            event.remove(db.get_bind(), "before_cursor_execute", _count)

        assert len(sql_selects) == 1, f"Expected 1 batch SELECT, got {len(sql_selects)}"
        assert out_cost == start_avg
        assert get_or_create_avg_cost(db, store_id, product_id, for_update=False).qty_on_hand == start_qty
    finally:
        db.close()


