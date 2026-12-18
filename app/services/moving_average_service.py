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
from typing import Dict, Iterable, Optional, Tuple

from sqlalchemy.orm import Session
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError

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
    except IntegrityError:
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


def prefetch_avg_costs(
    db: Session,
    store_id: int,
    product_ids: Iterable[int],
    for_update: bool = True,
    products_map: Optional[Dict[int, Product]] = None,
    stock_totals: Optional[Dict[int, Decimal]] = None,
) -> Dict[int, ProductAvgCost]:
    """Batch-load & lock ProductAvgCost in canonical product_id ASC order; bootstrap missing rows in bulk."""
    sorted_pids = sorted({int(pid) for pid in product_ids if pid is not None})
    if not sorted_pids:
        return {}

    pac_map: Dict[int, ProductAvgCost] = {}
    for i in range(0, len(sorted_pids), 500):
        chunk = sorted_pids[i:i + 500]
        q = db.query(ProductAvgCost).filter(
            ProductAvgCost.store_id == store_id,
            ProductAvgCost.product_id.in_(chunk),
        ).order_by(ProductAvgCost.product_id.asc())
        if for_update:
            q = q.with_for_update()
        for pac in q.all():
            pac_map[pac.product_id] = pac

    missing = [pid for pid in sorted_pids if pid not in pac_map]
    if not missing:
        return pac_map

    buy_prices: Dict[int, Decimal] = {}
    if products_map is not None:
        for pid in missing:
            p = products_map.get(pid)
            buy_prices[pid] = to_decimal(p.buy_price if p and p.buy_price is not None else 0.0)
    else:
        for i in range(0, len(missing), 500):
            for pid, bp in db.query(Product.id, Product.buy_price).filter(Product.id.in_(missing[i:i + 500])).all():
                buy_prices[pid] = to_decimal(bp if bp is not None else 0.0)

    qty_by_pid: Dict[int, Decimal] = {}
    if stock_totals is not None:
        for pid in missing:
            qty_by_pid[pid] = to_decimal(stock_totals.get(pid, Decimal("0")))
    else:
        for i in range(0, len(missing), 500):
            rows = (
                db.query(ProductStock.product_id, func.coalesce(func.sum(ProductStock.stock_qty), 0))
                .filter(
                    ProductStock.warehouse_store_id == store_id,
                    ProductStock.product_id.in_(missing[i:i + 500]),
                )
                .group_by(ProductStock.product_id)
                .all()
            )
            for pid, qty_sum in rows:
                qty_by_pid[pid] = to_decimal(qty_sum or 0)

    now_ts = get_now_wib_naive()
    new_pacs = []
    for pid in missing:
        bp = buy_prices.get(pid, Decimal("0"))
        qty_val = qty_by_pid.get(pid, Decimal("0"))
        new_pacs.append(ProductAvgCost(
            store_id=store_id,
            product_id=pid,
            qty_on_hand=qty_val,
            avg_cost=quantize_cost(bp),
            total_value=quantize_money(max(Decimal("0"), qty_val) * bp),
            updated_at=now_ts,
        ))
    try:
        with db.begin_nested():
            db.add_all(new_pacs)
            db.flush()
        for pac in new_pacs:
            pac_map[pac.product_id] = pac
    except IntegrityError:
        # Concurrent insert raced on at least one SKU: fall back to per-SKU safe loader in canonical order
        for pid in missing:
            pac_map[pid] = get_or_create_avg_cost(db, store_id, pid, for_update=for_update)
    return pac_map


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
    unit_price: float,
    pac_cache: Optional[Dict[int, ProductAvgCost]] = None,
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
    if in_price < Decimal("0"):
        raise ValueError("Harga satuan masuk (unit_price) tidak boleh negatif!")

    pac = pac_cache.get(product_id) if pac_cache is not None else None
    if in_qty <= Decimal("0"):
        if pac is None:
            pac = get_or_create_avg_cost(db, store_id, product_id, for_update=False)
            if pac_cache is not None:
                pac_cache[product_id] = pac
        return (pac.avg_cost, pac.total_value)

    if pac is None:
        pac = get_or_create_avg_cost(db, store_id, product_id, for_update=True)
        if pac_cache is not None:
            pac_cache[product_id] = pac

    raw_curr_qty = to_decimal(pac.qty_on_hand)
    curr_value = to_decimal(pac.total_value)
    actual_new_qty = raw_curr_qty + in_qty

    # Bila stok awal <= 0 (mis. oversell offline), HPP baru mengikuti harga masuk;
    # namun untuk barang bonus (harga 0), pertahankan avg_cost historis bila sudah > 0.
    if raw_curr_qty <= Decimal("0") or curr_value < Decimal("0"):
        prev_avg = to_decimal(pac.avg_cost)
        new_avg = prev_avg if (in_price == Decimal("0") and prev_avg > Decimal("0")) else in_price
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
    qty: float,
    pac_cache: Optional[Dict[int, ProductAvgCost]] = None,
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
    if out_qty < Decimal("0"):
        raise ValueError("Kuantitas keluar (qty) tidak boleh negatif!")
    pac = pac_cache.get(product_id) if pac_cache is not None else None
    if out_qty == Decimal("0"):
        if pac is not None:
            return quantize_cost(pac.avg_cost)
        return get_avg_cost(db, store_id, product_id)
    if pac is None:
        pac = get_or_create_avg_cost(db, store_id, product_id, for_update=True)
        if pac_cache is not None:
            pac_cache[product_id] = pac

    applied_cost = to_decimal(pac.avg_cost)
    if applied_cost <= Decimal("0"):
        # Fallback ke master product bila avg_cost masih 0
        prod = db.query(Product).filter(Product.id == product_id).first()
        if prod and prod.buy_price is not None and prod.buy_price > 0:
            applied_cost = to_decimal(prod.buy_price)
            pac.avg_cost = quantize_cost(applied_cost)

    curr_qty = to_decimal(pac.qty_on_hand)
    curr_total = to_decimal(pac.total_value)
    new_qty = curr_qty - out_qty
    new_qty_clamped = max(Decimal("0"), new_qty)

    pac.qty_on_hand = new_qty
    if new_qty <= Decimal("0"):
        pac.total_value = Decimal("0.00")
    elif curr_qty > Decimal("0") and curr_total > Decimal("0"):
        pac.total_value = max(Decimal("0.00"), quantize_money(curr_total - quantize_money(out_qty * applied_cost)))
    else:
        pac.total_value = quantize_money(new_qty_clamped * applied_cost)
    pac.updated_at = get_now_wib_naive()

    logger.debug(
        f"relieve_cost: Store {store_id}, Prod {product_id} -{out_qty} "
        f"@ {applied_cost:,.4f} -> Qty sisa: {pac.qty_on_hand}, Total Val: {pac.total_value:,.2f}"
    )
    return quantize_cost(applied_cost)


def bootstrap_all_costs(
    db: Session,
    store_id: Optional[int] = None,
    commit: bool = True,
    batch_size: int = 1000,
) -> int:
    """
    Mengisi data awal tabel `product_avg_costs` secara chunked & race-safe
    (INSERT IGNORE / OR IGNORE) dari seluruh kombinasi store dan produk aktif.
    """
    stores_q = db.query(WarehouseStore.id)
    if store_id:
        stores_q = stores_q.filter(WarehouseStore.id == store_id)
    store_ids = [s[0] for s in stores_q.all()]
    if not store_ids:
        return 0

    bind_engine = db.get_bind()
    is_mysql = (bind_engine.dialect.name == "mysql") if bind_engine else False
    ignore_kw = "IGNORE" if is_mysql else "OR IGNORE"

    now = get_now_wib_naive()
    count = 0
    last_pid = 0
    eff_batch = max(1, int(batch_size or 1000))

    while True:
        prod_chunk = (
            db.query(Product.id, Product.buy_price)
            .filter(Product.is_active == True, Product.id > last_pid)
            .order_by(Product.id.asc())
            .limit(eff_batch)
            .all()
        )
        if not prod_chunk:
            break

        last_pid = prod_chunk[-1][0]
        chunk_pids = [p[0] for p in prod_chunk]

        stock_rows = (
            db.query(
                ProductStock.warehouse_store_id,
                ProductStock.product_id,
                func.coalesce(func.sum(ProductStock.stock_qty), 0),
            )
            .filter(
                ProductStock.warehouse_store_id.in_(store_ids),
                ProductStock.product_id.in_(chunk_pids),
            )
            .group_by(ProductStock.warehouse_store_id, ProductStock.product_id)
            .all()
        )
        stock_map = {(r[0], r[1]): max(Decimal("0.000"), to_decimal(r[2] or 0)) for r in stock_rows}

        rows_payload = []
        for s_id in store_ids:
            for p_id, b_price in prod_chunk:
                qty_val = stock_map.get((s_id, p_id), Decimal("0.000"))
                bp = to_decimal(b_price or 0.0)
                rows_payload.append({
                    "store_id": s_id,
                    "product_id": p_id,
                    "qty_on_hand": qty_val,
                    "avg_cost": quantize_cost(bp),
                    "total_value": quantize_money(to_decimal(qty_val) * bp),
                    "updated_at": now,
                })

        if rows_payload:
            stmt = ProductAvgCost.__table__.insert().prefix_with(ignore_kw)
            res = db.execute(stmt, rows_payload)
            count += int(getattr(res, "rowcount", 0) or 0)

    if count > 0 or commit:
        if commit:
            db.commit()
        else:
            db.flush()
    if count > 0:
        logger.info(f"Bootstrap moving average costing selesai: {count} baris product_avg_costs dibuat secara batch.")
    return count
