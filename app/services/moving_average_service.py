"""
=============================================================================
⚡ MOVING AVERAGE COSTING SERVICE (HPP & VALUASI PERSEDIAAN HISTORIS)
=============================================================================
Modul ini mengimplementasikan metode akuntansi persediaan Rata-Rata Bergerak
(Moving Average / Weighted Average Perpetual) per toko x produk:
1. Barang Masuk (Pembelian BPB, Retur Jual, Surplus Opname, Stok Awal):
   - new_qty = current_qty + in_qty
   - new_value = current_value + (in_qty * in_unit_price)
   - avg_cost = new_value / new_qty
2. Barang Keluar (Penjualan Kasir, Retur Beli, Defisit Opname):
   - unit_cost = avg_cost (disnapshot ke transaksi/mutasi)
   - new_qty = current_qty - out_qty
   - total_value = new_qty * avg_cost (avg_cost tetap)
=============================================================================
"""

import logging
from app.utils.timezone import get_now_wib_naive
from decimal import Decimal, ROUND_HALF_UP
from typing import Optional, Tuple

from sqlalchemy.orm import Session
from sqlalchemy import func

from app.models import ProductAvgCost, Product, ProductStock, WarehouseStore
from app.utils.money import to_decimal, quantize_money

logger = logging.getLogger("tokoku.moving_average")

FOUR_DECIMALS = Decimal("0.0001")
TWO_DECIMALS = Decimal("0.01")


def quantize_cost(val) -> Decimal:
    """Membulatkan nilai unit cost ke 4 desimal akuntansi."""
    d = to_decimal(val)
    return d.quantize(FOUR_DECIMALS, rounding=ROUND_HALF_UP)


def get_or_create_avg_cost(db: Session, store_id: int, product_id: int, for_update: bool = True) -> ProductAvgCost:
    """
    Mengambil atau menginisialisasi record rata-rata bergerak (ProductAvgCost)
    untuk toko dan produk tertentu. Jika belum ada, otomatis di-bootstrap dari
    stok fisik saat ini dan buy_price master produk.

    ⚡ CONC-003: Menggunakan Pessimistic Row Lock (.with_for_update()) secara default
    untuk mencegah race condition dan lost update saat banyak kasir / transaksi
    menjual atau menerima produk yang sama secara bersamaan.
    """
    query = db.query(ProductAvgCost).filter(
        ProductAvgCost.store_id == store_id,
        ProductAvgCost.product_id == product_id
    )
    if for_update:
        query = query.with_for_update()
    pac = query.first()

    if pac:
        return pac

    # Inisialisasi awal (Bootstrap)
    prod = db.query(Product).filter(Product.id == product_id).first()
    buy_price = to_decimal(prod.buy_price if prod and prod.buy_price is not None else 0.0)

    # Ambil total stok di toko ini
    stock_sum = db.query(func.coalesce(func.sum(ProductStock.stock_qty), 0)).filter(
        ProductStock.warehouse_store_id == store_id,
        ProductStock.product_id == product_id
    ).scalar()
    qty_val = to_decimal(stock_sum or 0)
    qty_val_clamped = max(Decimal("0"), qty_val)

    tot_val = quantize_money(qty_val_clamped * buy_price)
    pac = ProductAvgCost(
        store_id=store_id,
        product_id=product_id,
        qty_on_hand=qty_val,
        avg_cost=quantize_cost(buy_price),
        total_value=tot_val,
        updated_at=get_now_wib_naive()
    )
    try:
        with db.begin_nested():
            db.add(pac)
            db.flush()
    except Exception:
        # Jika baris sudah dibuat oleh transaksi konkuren lain, ambil baris tersebut dengan row lock
        query = db.query(ProductAvgCost).filter(
            ProductAvgCost.store_id == store_id,
            ProductAvgCost.product_id == product_id
        )
        if for_update:
            query = query.with_for_update()
        pac = query.first()
        if pac:
            return pac
        raise
    return pac


def get_avg_cost(db: Session, store_id: int, product_id: int) -> Decimal:
    """
    Mengambil harga pokok rata-rata bergerak (avg_cost) terkini untuk produk di toko.
    Jika avg_cost masih 0, fallback ke Product.buy_price.
    """
    pac = db.query(ProductAvgCost).filter(
        ProductAvgCost.store_id == store_id,
        ProductAvgCost.product_id == product_id
    ).first()

    if pac and pac.avg_cost and pac.avg_cost > Decimal("0"):
        return quantize_cost(pac.avg_cost)

    prod = db.query(Product).filter(Product.id == product_id).first()
    if prod and prod.buy_price is not None and prod.buy_price > 0:
        return quantize_cost(prod.buy_price)

    return Decimal("0.0000")


def receive_cost(
    db: Session,
    store_id: int,
    product_id: int,
    qty: float,
    unit_price: float
) -> Tuple[Decimal, Decimal]:
    """
    Memperbarui rata-rata bergerak saat ada barang MASUK:
    - Penerimaan Barang Supplier (Goods Receipt / BPB)
    - Retur Penjualan Konsumen (masuk kembali @avg_cost)
    - Surplus Stock Opname Fisik
    - Bootstrap / Stok Awal

    Return: (avg_cost_baru, total_value_baru)
    """
    in_qty = to_decimal(qty)
    in_price = to_decimal(unit_price)

    if in_qty <= Decimal("0"):
        pac = get_or_create_avg_cost(db, store_id, product_id)
        return (pac.avg_cost, pac.total_value)

    pac = get_or_create_avg_cost(db, store_id, product_id, for_update=True)

    raw_curr_qty = to_decimal(pac.qty_on_hand)
    curr_value = to_decimal(pac.total_value)
    actual_new_qty = raw_curr_qty + in_qty

    # Bila stok awal <= 0 (mis. oversell offline), HPP baru mengikuti harga masuk tanpa menggembungkan qty_on_hand
    if raw_curr_qty <= Decimal("0") or curr_value < Decimal("0"):
        new_avg = in_price
        new_value = max(Decimal("0"), actual_new_qty) * new_avg
    else:
        inbound_value = in_qty * in_price
        new_value = curr_value + inbound_value
        new_avg = (new_value / actual_new_qty) if actual_new_qty > Decimal("0") else in_price

    pac.qty_on_hand = actual_new_qty
    pac.avg_cost = quantize_cost(new_avg)
    pac.total_value = quantize_money(new_value)
    pac.updated_at = get_now_wib_naive()

    logger.debug(
        f"receive_cost: Store {store_id}, Prod {product_id} +{in_qty} @ {in_price:,.2f} "
        f"-> New Avg: {pac.avg_cost:,.4f}, Total Value: {pac.total_value:,.2f}"
    )
    return (pac.avg_cost, pac.total_value)


def relieve_cost(
    db: Session,
    store_id: int,
    product_id: int,
    qty: float
) -> Decimal:
    """
    Mencatat konsumsi stok saat barang KELUAR:
    - Penjualan Kasir (POS Checkout)
    - Retur Pembelian ke Supplier (Purchase Return)
    - Defisit Stock Opname Fisik

    Menghitung dan mengembalikan `unit_cost` saat kejadian (untuk disnapshot
    ke TransactionDetail / StockMovement), lalu mengurangi kuantitas stok tanpa
    mengubah nilai `avg_cost`.

    Return: unit_cost yang disnapshot
    """
    out_qty = to_decimal(qty)
    pac = get_or_create_avg_cost(db, store_id, product_id, for_update=True)

    applied_cost = to_decimal(pac.avg_cost)
    if applied_cost <= Decimal("0"):
        # Fallback ke master product bila avg_cost masih 0
        prod = db.query(Product).filter(Product.id == product_id).first()
        if prod and prod.buy_price is not None and prod.buy_price > 0:
            applied_cost = to_decimal(prod.buy_price)
            pac.avg_cost = quantize_cost(applied_cost)

    curr_qty = to_decimal(pac.qty_on_hand)
    new_qty = curr_qty - out_qty
    new_qty_clamped = max(Decimal("0"), new_qty)

    pac.qty_on_hand = new_qty
    pac.total_value = quantize_money(new_qty_clamped * applied_cost)
    pac.updated_at = get_now_wib_naive()

    logger.debug(
        f"relieve_cost: Store {store_id}, Prod {product_id} -{out_qty} "
        f"@ {applied_cost:,.4f} -> Qty sisa: {pac.qty_on_hand}, Total Val: {pac.total_value:,.2f}"
    )
    return quantize_cost(applied_cost)


def bootstrap_all_costs(db: Session, store_id: Optional[int] = None) -> int:
    """
    Mengisi data awal tabel `product_avg_costs` dari seluruh kombinasi
    store dan produk yang ada di sistem jika belum terdaftar secara batch.
    """
    stores_q = db.query(WarehouseStore.id)
    if store_id:
        stores_q = stores_q.filter(WarehouseStore.id == store_id)
    store_ids = [s[0] for s in stores_q.all()]
    if not store_ids:
        return 0

    products = db.query(Product.id, Product.buy_price).filter(Product.is_active == True).all()
    if not products:
        return 0

    # 1. Ambil seluruh pasangan (store_id, product_id) yang sudah ada dalam 1 query batch
    existing_pairs = set(
        db.query(ProductAvgCost.store_id, ProductAvgCost.product_id)
        .filter(ProductAvgCost.store_id.in_(store_ids))
        .all()
    )

    # 2. Ambil seluruh total stok per (store_id, product_id) dalam 1 query teragregasi
    stock_rows = (
        db.query(
            ProductStock.warehouse_store_id,
            ProductStock.product_id,
            func.coalesce(func.sum(ProductStock.stock_qty), 0)
        )
        .filter(ProductStock.warehouse_store_id.in_(store_ids))
        .group_by(ProductStock.warehouse_store_id, ProductStock.product_id)
        .all()
    )
    stock_map = {(r[0], r[1]): max(Decimal("0.000"), to_decimal(r[2] or 0)) for r in stock_rows}

    # 3. Rakit record baru di memori
    now = get_now_wib_naive()
    new_records = []
    for s_id in store_ids:
        for p_id, b_price in products:
            if (s_id, p_id) in existing_pairs:
                continue
            qty_val = stock_map.get((s_id, p_id), Decimal("0.000"))
            bp = to_decimal(b_price or 0.0)
            tot_val = quantize_money(to_decimal(qty_val) * bp)
            pac = ProductAvgCost(
                store_id=s_id,
                product_id=p_id,
                qty_on_hand=qty_val,
                avg_cost=quantize_cost(bp),
                total_value=tot_val,
                updated_at=now
            )
            new_records.append(pac)

    count = len(new_records)
    if count > 0:
        db.add_all(new_records)
        db.commit()
        logger.info(f"Bootstrap moving average costing selesai: {count} baris product_avg_costs dibuat secara batch.")
    return count
