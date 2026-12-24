import logging
import uuid
from datetime import datetime, date, timedelta
from decimal import Decimal
from typing import Optional, Dict, Any, List
from sqlalchemy.orm import Session, joinedload
from sqlalchemy import func, and_, or_, case, text
from sqlalchemy.exc import IntegrityError

from app.models import (
    Product,
    ProductStock,
    StockMovement,
    MovementTypeEnum,
    DailyStockBalance,
    MonthlyStockBalance,
    WarehouseStore,
    ProductAvgCost,
    StockOpnameSession,
    OpnameStatusEnum,
)
from app.utils.money import to_decimal, format_qty, quantize_money
from app.utils.timezone import get_now_wib_naive, get_today_wib

logger = logging.getLogger(__name__)

# =============================================================================
# 1. CORE MOVEMENT RECORDING (ATOMIC TRANSACTION HELPER)
# =============================================================================
def record_stock_movement(
    db: Session,
    product_id: int,
    movement_type: MovementTypeEnum,
    qty: int,
    created_by: int,
    reference_no: Optional[str] = None,
    from_store_id: Optional[int] = None,
    to_store_id: Optional[int] = None,
    from_rack_id: Optional[int] = None,
    to_rack_id: Optional[int] = None,
    notes: Optional[str] = None,
    created_at: Optional[datetime] = None,
    unit_cost: Optional[Any] = None
) -> StockMovement:
    """
    Mencatat pergerakan stok ke tabel `stock_movements` (Single Source of Truth)
    dan memperbarui saldo real-time pada tabel `product_stocks` secara atomik.
    """
    # ⚡ O1: Defense-in-depth quantity validation
    qty_dec = Decimal(str(qty))
    if qty_dec == Decimal("0.000"):
        raise ValueError("Kuantitas pergerakan stok tidak boleh 0 (nol).")
    if qty_dec < Decimal("0.000") and movement_type != MovementTypeEnum.STOCK_OPNAME:
        raise ValueError(f"Kuantitas pergerakan stok untuk tipe '{movement_type.value}' harus bernilai positif (> 0).")

    if movement_type == MovementTypeEnum.DISPLAY_LOAD:
        target_store_id = from_store_id or to_store_id
        if target_store_id:
            active_kkso = db.query(StockOpnameSession.opname_no).filter(
                StockOpnameSession.store_id == target_store_id,
                StockOpnameSession.status.in_([OpnameStatusEnum.IN_PROGRESS, OpnameStatusEnum.DRAFT_RECONCILED]),
            ).first()
            if active_kkso:
                raise ValueError(
                    f"Pemindahan stok Gudang ke Display (DISPLAY_LOAD) diblokir sementara selama sesi KKSO '{active_kkso.opname_no}' masih aktif untuk mencegah hitung ganda."
                )

    now = created_at or get_now_wib_naive()
    mov_no = f"MV-{now.strftime('%Y%m%d%H%M%S%f')[:17]}-{product_id}-{uuid.uuid4().hex[:6].upper()}"

    if unit_cost is None:
        try:
            from app.services.moving_average_service import get_avg_cost
            target_s = from_store_id or to_store_id
            if target_s:
                unit_cost = get_avg_cost(db, target_s, product_id)
        except Exception as e:
            logger.exception(f"[STOCK MOVEMENT] Gagal resolusi avg_cost untuk produk #{product_id}: {e}")
            unit_cost = None

    movement = StockMovement(
        movement_no=mov_no,
        product_id=product_id,
        from_store_id=from_store_id,
        from_rack_id=from_rack_id,
        to_store_id=to_store_id,
        to_rack_id=to_rack_id,
        qty=qty_dec,
        unit_cost=unit_cost,
        movement_type=movement_type,
        reference_no=reference_no,
        notes=notes,
        created_by=created_by,
        created_at=now
    )
    db.add(movement)

    # ⚡ INV-004: Canonical deterministic lock ordering (store_id, rack_id) to prevent AB-BA deadlocks
    # on both inter-store and intra-store (display <-> warehouse rack) transfers.
    def _fetch_stock_locked(store_id_val, rack_id_val):
        q = db.query(ProductStock).filter(
            ProductStock.product_id == product_id,
            ProductStock.warehouse_store_id == store_id_val
        )
        # ⚡ INV-003: Proper rack filtering (avoid True == 1 bug)
        if rack_id_val is not None:
            q = q.filter(ProductStock.rack_shelf_id == rack_id_val)
        else:
            q = q.filter(ProductStock.rack_shelf_id.is_(None))
        return q.with_for_update().first()

    lock_targets = []
    if from_store_id is not None:
        lock_targets.append((int(from_store_id), int(from_rack_id or 0), "from", from_store_id, from_rack_id))
    if to_store_id is not None:
        lock_targets.append((int(to_store_id), int(to_rack_id or 0), "to", to_store_id, to_rack_id))
    lock_targets.sort(key=lambda t: (t[0], t[1], t[2]))

    stocks_locked = {}
    locked_by_key = {}
    for _, _, role_tag, s_id, r_id in lock_targets:
        lock_key = (s_id, r_id)
        if lock_key not in locked_by_key:
            locked_by_key[lock_key] = _fetch_stock_locked(s_id, r_id)
        stocks_locked[(role_tag, s_id)] = locked_by_key[lock_key]

    # 1. Update stok toko keluar (dari toko asal)
    if from_store_id and qty_dec > Decimal("0.000") and movement_type != MovementTypeEnum.STOCK_OPNAME:
        stock_from = stocks_locked.get(("from", from_store_id))
        # ⚡ INV-002: Strict inventory validation (No silent clipping / phantom inventory)
        if not stock_from or stock_from.stock_qty < qty_dec:
            avail = stock_from.stock_qty if stock_from else Decimal("0.000")
            raise ValueError(f"Stok tidak mencukupi di toko asal #{from_store_id} untuk produk #{product_id}! Tersedia: {avail}, Diminta: {qty}")
        stock_from.stock_qty -= qty_dec
        stock_from.updated_at = now

    # 2. Update stok toko masuk (ke toko tujuan)
    if to_store_id and qty_dec > Decimal("0.000") and movement_type != MovementTypeEnum.STOCK_OPNAME:
        stock_to = stocks_locked.get(("to", to_store_id))
        if stock_to:
            stock_to.stock_qty = stock_to.stock_qty + qty_dec
            stock_to.updated_at = now
        else:
            new_stock = ProductStock(
                product_id=product_id,
                warehouse_store_id=to_store_id,
                rack_shelf_id=to_rack_id,
                stock_qty=qty_dec,
                updated_at=now
            )
            db.add(new_stock)

    # 3. Penyesuaian Stock Opname (bisa bernilai + atau -) dengan menjaga filter rak
    if movement_type == MovementTypeEnum.STOCK_OPNAME:
        target_store_id = to_store_id or from_store_id
        if target_store_id:
            target_rack_id = to_rack_id if to_store_id else from_rack_id
            stock_rec = stocks_locked.get(("to" if to_store_id else "from", target_store_id))
            if stock_rec:
                prev_qty = to_decimal(stock_rec.stock_qty)
                new_qty = max(Decimal("0.000"), prev_qty + qty_dec)
                applied_delta = new_qty - prev_qty
                stock_rec.stock_qty = new_qty
                stock_rec.updated_at = now
            else:
                new_qty = max(Decimal("0.000"), qty_dec)
                applied_delta = new_qty
                new_stock = ProductStock(
                    product_id=product_id,
                    warehouse_store_id=target_store_id,
                    rack_shelf_id=target_rack_id,
                    stock_qty=new_qty,
                    updated_at=now
                )
                db.add(new_stock)
            if applied_delta != qty_dec:
                logger.warning(
                    f"[STOCK OPNAME] Delta dipotong dari {qty_dec} menjadi {applied_delta} "
                    f"(produk #{product_id}, toko #{target_store_id}) agar saldo tidak negatif dan ledger tetap sinkron."
                )
                movement.qty = applied_delta
                if applied_delta == Decimal("0.000"):
                    db.expunge(movement)

    return movement


# =============================================================================
# 2. DAILY STOCK BALANCE SNAPSHOT GENERATION (END OF DAY HELPER)
# =============================================================================
def _get_latest_daily_closing_map(
    db: Session,
    store_id: int,
    before_date: date,
    product_ids: Optional[List[int]] = None,
) -> Dict[int, Any]:
    """Ambil closing_qty terakhir sebelum `before_date` per product_id (aman untuk snapshot sparse)."""
    result: Dict[int, Any] = {}
    if product_ids is not None:
        if not product_ids:
            return result
        chunks = [product_ids[i:i + 5000] for i in range(0, len(product_ids), 5000)]
    else:
        chunks = [None]

    for chunk in chunks:
        sq = db.query(
            DailyStockBalance.product_id.label("pid"),
            func.max(DailyStockBalance.balance_date).label("max_dt"),
        ).filter(
            DailyStockBalance.store_id == store_id,
            DailyStockBalance.balance_date < before_date,
        )
        if chunk is not None:
            sq = sq.filter(DailyStockBalance.product_id.in_(chunk))
        sq = sq.group_by(DailyStockBalance.product_id).subquery()

        rows = db.query(
            DailyStockBalance.product_id,
            DailyStockBalance.closing_qty,
        ).join(
            sq,
            and_(
                DailyStockBalance.product_id == sq.c.pid,
                DailyStockBalance.balance_date == sq.c.max_dt,
            ),
        ).filter(DailyStockBalance.store_id == store_id).all()
        for pid, qty in rows:
            result[pid] = qty
    return result


def _calc_opening_from_movements(
    db: Session,
    store_id: int,
    start_dt: datetime,
    product_ids: List[int],
) -> Dict[int, Decimal]:
    """Hitung saldo awal sebelum `start_dt` dari StockMovement untuk produk yang belum punya snapshot."""
    opening_calc_map: Dict[int, Decimal] = {}
    if not product_ids:
        return opening_calc_map

    in_before_map: Dict[int, Any] = {}
    out_before_map: Dict[int, Any] = {}
    adj_before_map: Dict[int, Any] = {}
    for i in range(0, len(product_ids), 5000):
        id_chunk = product_ids[i:i + 5000]
        in_before_rows = db.query(
            StockMovement.product_id,
            func.coalesce(func.sum(StockMovement.qty), 0)
        ).filter(
            StockMovement.product_id.in_(id_chunk),
            StockMovement.to_store_id == store_id,
            StockMovement.movement_type != MovementTypeEnum.STOCK_OPNAME,
            StockMovement.created_at < start_dt
        ).group_by(StockMovement.product_id).all()
        in_before_map.update(dict(in_before_rows))

        # INV-001: Use func.abs(StockMovement.qty) so outbound quantity is positive
        out_before_rows = db.query(
            StockMovement.product_id,
            func.coalesce(func.sum(func.abs(StockMovement.qty)), 0)
        ).filter(
            StockMovement.product_id.in_(id_chunk),
            StockMovement.from_store_id == store_id,
            StockMovement.movement_type != MovementTypeEnum.STOCK_OPNAME,
            StockMovement.created_at < start_dt
        ).group_by(StockMovement.product_id).all()
        out_before_map.update(dict(out_before_rows))

        adj_before_rows = db.query(
            StockMovement.product_id,
            func.coalesce(func.sum(StockMovement.qty), 0)
        ).filter(
            StockMovement.product_id.in_(id_chunk),
            StockMovement.movement_type == MovementTypeEnum.STOCK_OPNAME,
            or_(StockMovement.to_store_id == store_id, StockMovement.from_store_id == store_id),
            StockMovement.created_at < start_dt
        ).group_by(StockMovement.product_id).all()
        adj_before_map.update(dict(adj_before_rows))

    for mid in product_ids:
        in_b = to_decimal(in_before_map.get(mid, 0))
        out_b = to_decimal(out_before_map.get(mid, 0))
        adj_b = to_decimal(adj_before_map.get(mid, 0))
        opening_calc_map[mid] = in_b - out_b + adj_b
    return opening_calc_map


def generate_daily_stock_snapshot(
    db: Session,
    store_id: int,
    closing_date: date,
    _preloaded_products: Optional[List[Any]] = None,
    _preloaded_avg_cost_map: Optional[Dict[int, float]] = None,
    _preloaded_prev_map: Optional[Dict[int, int]] = None,
    sparse: bool = True,
) -> Dict[str, Any]:
    """
    Mengkompilasi dan menyimpan snapshot saldo harian ke tabel `daily_stock_balances`
    pada tanggal `closing_date` dengan breakdown transaksi terperinci.
    Mode default `sparse=True` hanya menulis baris untuk produk yang bermutasi (atau sudah ada),
    mencegah penumpukan jutaan baris idle nol-mutasi.
    Formula: Saldo Akhir = Saldo Awal + Total Masuk - Total Keluar
    """
    start_dt = datetime.combine(closing_date, datetime.min.time())
    end_dt = datetime.combine(closing_date, datetime.max.time())

    # Ambil seluruh mutasi stok pada tanggal closing_date lebih dulu agar hari sepi selesai O(1)
    movements = db.query(StockMovement).filter(
        or_(StockMovement.to_store_id == store_id, StockMovement.from_store_id == store_id),
        StockMovement.created_at >= start_dt,
        StockMovement.created_at <= end_dt
    ).all()

    existing_records = db.query(DailyStockBalance).filter(
        DailyStockBalance.store_id == store_id,
        DailyStockBalance.balance_date == closing_date
    ).all()
    existing_rec_map = {r.product_id: r for r in existing_records}

    if sparse and not movements and not existing_rec_map:
        return {
            "store_id": store_id,
            "balance_date": str(closing_date),
            "products_processed": 0,
            "_closing_map": dict(_preloaded_prev_map) if _preloaded_prev_map is not None else {},
        }

    # Agregasi pergerakan terperinci per produk
    purchase_map: Dict[int, Any] = {}
    sales_ret_map: Dict[int, Any] = {}
    op_surplus_map: Dict[int, Any] = {}
    tf_in_map: Dict[int, Any] = {}
    other_in_map: Dict[int, Any] = {}

    sales_map: Dict[int, Any] = {}
    pur_ret_map: Dict[int, Any] = {}
    damage_map: Dict[int, Any] = {}
    op_deficit_map: Dict[int, Any] = {}
    tf_out_map: Dict[int, Any] = {}
    other_out_map: Dict[int, Any] = {}

    for m in movements:
        p_id = m.product_id
        qty_val = m.qty

        # Kelompok Masuk (+)
        if m.movement_type == MovementTypeEnum.PURCHASE_RECEIPT and m.to_store_id == store_id:
            purchase_map[p_id] = purchase_map.get(p_id, 0) + qty_val
        elif m.movement_type == MovementTypeEnum.SALES_RETURN and m.to_store_id == store_id:
            sales_ret_map[p_id] = sales_ret_map.get(p_id, 0) + qty_val
        elif m.movement_type == MovementTypeEnum.STOCK_OPNAME and qty_val > 0:
            op_surplus_map[p_id] = op_surplus_map.get(p_id, 0) + qty_val
        elif m.movement_type == MovementTypeEnum.INTER_STORE_TRANSFER and m.to_store_id == store_id:
            tf_in_map[p_id] = tf_in_map.get(p_id, 0) + qty_val
        elif m.movement_type == MovementTypeEnum.DISPLAY_LOAD and m.to_store_id == store_id and m.from_store_id != store_id:
            tf_in_map[p_id] = tf_in_map.get(p_id, 0) + qty_val
        elif m.to_store_id == store_id and m.movement_type not in (MovementTypeEnum.STOCK_OPNAME, MovementTypeEnum.DISPLAY_LOAD) and qty_val > 0:
            other_in_map[p_id] = other_in_map.get(p_id, 0) + qty_val

        # Kelompok Keluar (-)
        # INV-001: Use abs(qty_val) for all outbound movements to prevent negative sign inversion bug
        if m.movement_type == MovementTypeEnum.CASHIER_SALE and m.from_store_id == store_id:
            sales_map[p_id] = sales_map.get(p_id, 0) + abs(qty_val)
        elif m.movement_type == MovementTypeEnum.SUPPLIER_RETURN and m.from_store_id == store_id:
            pur_ret_map[p_id] = pur_ret_map.get(p_id, 0) + abs(qty_val)
        elif m.movement_type == MovementTypeEnum.DAMAGE_WRITE_OFF and m.from_store_id == store_id:
            damage_map[p_id] = damage_map.get(p_id, 0) + abs(qty_val)
        elif m.movement_type == MovementTypeEnum.STOCK_OPNAME and qty_val < 0:
            op_deficit_map[p_id] = op_deficit_map.get(p_id, 0) + abs(qty_val)
        elif m.movement_type == MovementTypeEnum.INTER_STORE_TRANSFER and m.from_store_id == store_id:
            tf_out_map[p_id] = tf_out_map.get(p_id, 0) + abs(qty_val)
        elif m.movement_type == MovementTypeEnum.DISPLAY_LOAD and m.from_store_id == store_id and m.to_store_id != store_id:
            tf_out_map[p_id] = tf_out_map.get(p_id, 0) + abs(qty_val)
        elif m.from_store_id == store_id and m.movement_type not in (MovementTypeEnum.STOCK_OPNAME, MovementTypeEnum.DISPLAY_LOAD) and qty_val != 0:
            other_out_map[p_id] = other_out_map.get(p_id, 0) + abs(qty_val)

    moved_pids = (
        set(purchase_map) | set(sales_ret_map) | set(op_surplus_map) | set(tf_in_map) | set(other_in_map)
        | set(sales_map) | set(pur_ret_map) | set(damage_map) | set(op_deficit_map) | set(tf_out_map) | set(other_out_map)
    )
    target_pid_set = moved_pids | set(existing_rec_map.keys())

    # OPTIMASI 100K+ SKU: Di mode sparse, hanya proses produk yang bermutasi / sudah punya baris hari ini
    if sparse:
        if _preloaded_products is not None:
            products = [p for p in _preloaded_products if p.id in target_pid_set]
        else:
            products = db.query(Product.id, Product.buy_price).filter(
                Product.id.in_(list(target_pid_set))
            ).all() if target_pid_set else []
    else:
        if _preloaded_products is not None:
            products = _preloaded_products
        else:
            products = db.query(Product.id, Product.buy_price).filter(Product.is_active == True).all()

    target_ids = [p.id for p in products]

    # Ambil saldo akhir terakhir sebelum closing_date sebagai baseline saldo awal
    if _preloaded_prev_map is not None:
        prev_map = _preloaded_prev_map
    else:
        prev_map = _get_latest_daily_closing_map(db, store_id, closing_date, product_ids=target_ids)

    missing_prev_ids = [pid for pid in target_ids if pid not in prev_map]
    opening_calc_map = _calc_opening_from_movements(db, store_id, start_dt, missing_prev_ids)

    processed_count = 0
    now = get_now_wib_naive()
    new_daily_records = []

    # HPP Moving Average: Pre-fetch cost map untuk efisiensi O(1) & valuasi akuntansi
    if _preloaded_avg_cost_map is not None:
        avg_cost_map = _preloaded_avg_cost_map
    elif target_ids:
        avg_costs = db.query(ProductAvgCost.product_id, ProductAvgCost.avg_cost).filter(
            ProductAvgCost.store_id == store_id,
            ProductAvgCost.product_id.in_(target_ids),
        ).all()
        avg_cost_map = {pac.product_id: float(pac.avg_cost) for pac in avg_costs if pac.avg_cost and pac.avg_cost > 0}
    else:
        avg_cost_map = {}

    next_prev_map: Dict[int, Any] = dict(_preloaded_prev_map) if _preloaded_prev_map is not None else {}

    for p in products:
        p_id = p.id
        avg_c = avg_cost_map.get(p_id)
        buy_p = avg_c if avg_c is not None else float(p.buy_price or 0.0)

        # Saldo awal (O(1) memory lookup)
        if p_id in prev_map:
            opening_qty = prev_map[p_id]
        else:
            opening_qty = opening_calc_map.get(p_id, 0)

        # Mutasi Masuk
        p_qty = purchase_map.get(p_id, 0)
        s_ret_qty = sales_ret_map.get(p_id, 0)
        op_surplus = op_surplus_map.get(p_id, 0)
        tf_in = tf_in_map.get(p_id, 0)
        oth_in = other_in_map.get(p_id, 0)
        tot_in = p_qty + s_ret_qty + op_surplus + tf_in + oth_in

        # Mutasi Keluar
        s_qty = sales_map.get(p_id, 0)
        p_ret_qty = pur_ret_map.get(p_id, 0)
        dmg_qty = damage_map.get(p_id, 0)
        op_deficit = op_deficit_map.get(p_id, 0)
        tf_out = tf_out_map.get(p_id, 0)
        oth_out = other_out_map.get(p_id, 0)
        tot_out = s_qty + p_ret_qty + dmg_qty + op_deficit + tf_out + oth_out

        closing_qty = opening_qty + tot_in - tot_out
        next_prev_map[p_id] = closing_qty
        cost_val = float(quantize_money(to_decimal(max(0, closing_qty)) * to_decimal(buy_p)))

        # Upsert record daily balance (O(1) memory lookup)
        rec = existing_rec_map.get(p_id)

        if rec:
            has_changed = (
                rec.opening_qty != opening_qty or
                rec.purchase_qty != p_qty or
                rec.sales_return_qty != s_ret_qty or
                rec.opname_surplus_qty != op_surplus or
                rec.transfer_in_qty != tf_in or
                rec.other_in_qty != oth_in or
                rec.total_in_qty != tot_in or
                rec.sales_qty != s_qty or
                rec.purchase_return_qty != p_ret_qty or
                rec.damage_loss_qty != dmg_qty or
                rec.opname_deficit_qty != op_deficit or
                rec.transfer_out_qty != tf_out or
                rec.other_out_qty != oth_out or
                rec.total_out_qty != tot_out or
                rec.closing_qty != closing_qty or
                rec.buy_price != buy_p or
                rec.total_cost_value != cost_val
            )
            if has_changed:
                rec.opening_qty = opening_qty
                rec.purchase_qty = p_qty
                rec.sales_return_qty = s_ret_qty
                rec.opname_surplus_qty = op_surplus
                rec.transfer_in_qty = tf_in
                rec.other_in_qty = oth_in
                rec.total_in_qty = tot_in
                rec.sales_qty = s_qty
                rec.purchase_return_qty = p_ret_qty
                rec.damage_loss_qty = dmg_qty
                rec.opname_deficit_qty = op_deficit
                rec.transfer_out_qty = tf_out
                rec.other_out_qty = oth_out
                rec.total_out_qty = tot_out
                rec.closing_qty = closing_qty
                rec.buy_price = buy_p
                rec.total_cost_value = cost_val
                rec.updated_at = now
        elif not sparse or tot_in != 0 or tot_out != 0:
            new_daily_records.append({
                "store_id": store_id,
                "product_id": p_id,
                "balance_date": closing_date,
                "opening_qty": opening_qty,
                "purchase_qty": p_qty,
                "sales_return_qty": s_ret_qty,
                "opname_surplus_qty": op_surplus,
                "transfer_in_qty": tf_in,
                "other_in_qty": oth_in,
                "total_in_qty": tot_in,
                "sales_qty": s_qty,
                "purchase_return_qty": p_ret_qty,
                "damage_loss_qty": dmg_qty,
                "opname_deficit_qty": op_deficit,
                "transfer_out_qty": tf_out,
                "other_out_qty": oth_out,
                "total_out_qty": tot_out,
                "closing_qty": closing_qty,
                "buy_price": buy_p,
                "total_cost_value": cost_val,
                "created_at": now,
                "updated_at": now
            })
        else:
            continue
        processed_count += 1

    if new_daily_records:
        BULK_CHUNK = 2000
        for i in range(0, len(new_daily_records), BULK_CHUNK):
            db.bulk_insert_mappings(DailyStockBalance, new_daily_records[i:i + BULK_CHUNK])
    db.flush()
    logger.info(f"[EOD LEDGER] Snapshot harian toko #{store_id} tgl {closing_date} berhasil diproses ({processed_count} produk).")

    return {
        "store_id": store_id,
        "balance_date": str(closing_date),
        "products_processed": processed_count,
        "_closing_map": next_prev_map
    }


def sync_today_daily_stock_balances(db: Session, store_id: int = 1) -> int:
    """
    Menyelaraskan snapshot saldo harian (DailyStockBalance) untuk hari berjalan (today)
    KHUSUS bagi produk yang memiliki mutasi (StockMovement) hari ini (sparse).
    Mengembalikan jumlah produk yang dimutasi/diperbarui.
    """
    today = get_today_wib()
    start_dt = datetime.combine(today, datetime.min.time())
    end_dt = datetime.combine(today, datetime.max.time())

    # Ambil seluruh mutasi yang terjadi hari ini lebih dulu; jika kosong tidak perlu menulis baris idle
    today_movs = db.query(StockMovement).filter(
        or_(StockMovement.to_store_id == store_id, StockMovement.from_store_id == store_id),
        StockMovement.created_at >= start_dt,
        StockMovement.created_at <= end_dt
    ).all()

    if not today_movs:
        return 0

    # Agregasi mutasi hari ini per produk
    p_moves: Dict[int, Dict[str, Any]] = {}
    for m in today_movs:
        pid = m.product_id
        if pid not in p_moves:
            p_moves[pid] = {
                "p_qty": 0, "s_ret": 0, "op_surp": 0, "tf_in": 0, "oth_in": 0,
                "s_qty": 0, "p_ret": 0, "dmg": 0, "op_def": 0, "tf_out": 0, "oth_out": 0
            }
        d = p_moves[pid]
        qty_val = m.qty

        # Kelompok Masuk (+)
        if m.movement_type == MovementTypeEnum.PURCHASE_RECEIPT and m.to_store_id == store_id:
            d["p_qty"] += qty_val
        elif m.movement_type == MovementTypeEnum.SALES_RETURN and m.to_store_id == store_id:
            d["s_ret"] += qty_val
        elif m.movement_type == MovementTypeEnum.STOCK_OPNAME and qty_val > 0:
            d["op_surp"] += qty_val
        elif m.movement_type == MovementTypeEnum.INTER_STORE_TRANSFER and m.to_store_id == store_id:
            d["tf_in"] += qty_val
        elif m.movement_type == MovementTypeEnum.DISPLAY_LOAD and m.to_store_id == store_id and m.from_store_id != store_id:
            d["tf_in"] += qty_val
        elif m.to_store_id == store_id and m.movement_type not in (MovementTypeEnum.STOCK_OPNAME, MovementTypeEnum.DISPLAY_LOAD) and qty_val > 0:
            d["oth_in"] += qty_val

        # Kelompok Keluar (-)
        if m.movement_type == MovementTypeEnum.CASHIER_SALE and m.from_store_id == store_id:
            d["s_qty"] += abs(qty_val)
        elif m.movement_type == MovementTypeEnum.SUPPLIER_RETURN and m.from_store_id == store_id:
            d["p_ret"] += abs(qty_val)
        elif m.movement_type == MovementTypeEnum.DAMAGE_WRITE_OFF and m.from_store_id == store_id:
            d["dmg"] += abs(qty_val)
        elif m.movement_type == MovementTypeEnum.STOCK_OPNAME and qty_val < 0:
            d["op_def"] += abs(qty_val)
        elif m.movement_type == MovementTypeEnum.INTER_STORE_TRANSFER and m.from_store_id == store_id:
            d["tf_out"] += abs(qty_val)
        elif m.movement_type == MovementTypeEnum.DISPLAY_LOAD and m.from_store_id == store_id and m.to_store_id != store_id:
            d["tf_out"] += abs(qty_val)
        elif m.from_store_id == store_id and m.movement_type not in (MovementTypeEnum.STOCK_OPNAME, MovementTypeEnum.DISPLAY_LOAD) and qty_val != 0:
            d["oth_out"] += abs(qty_val)

    # Ambil record DailyStockBalance hari ini untuk produk yang bergerak
    existing_recs = db.query(DailyStockBalance).filter(
        DailyStockBalance.store_id == store_id,
        DailyStockBalance.balance_date == today,
        DailyStockBalance.product_id.in_(list(p_moves.keys()))
    ).all()
    rec_map = {r.product_id: r for r in existing_recs}

    # Pre-fetch master buy_price, avg_cost, dan closing_qty terakhir sebelum hari ini
    missing_pids = [pid for pid in p_moves if pid not in rec_map]
    missing_prod_map: Dict[int, float] = {}
    prev_balance_map: Dict[int, Any] = {}
    if missing_pids:
        missing_prods = db.query(Product.id, Product.buy_price).filter(Product.id.in_(missing_pids)).all()
        missing_prod_map = {p.id: float(p.buy_price or 0.0) for p in missing_prods}
        avg_rows = db.query(ProductAvgCost.product_id, ProductAvgCost.avg_cost).filter(
            ProductAvgCost.store_id == store_id,
            ProductAvgCost.product_id.in_(missing_pids),
        ).all()
        for pid_a, avg_c in avg_rows:
            if avg_c and avg_c > 0:
                missing_prod_map[pid_a] = float(avg_c)
        prev_balance_map = _get_latest_daily_closing_map(db, store_id, today, product_ids=missing_pids)
        still_missing = [pid for pid in missing_pids if pid not in prev_balance_map]
        if still_missing:
            prev_balance_map.update(_calc_opening_from_movements(db, store_id, start_dt, still_missing))

    updated_count = 0
    now = get_now_wib_naive()
    for pid, d in p_moves.items():
        rec = rec_map.get(pid)
        tot_in = d["p_qty"] + d["s_ret"] + d["op_surp"] + d["tf_in"] + d["oth_in"]
        tot_out = d["s_qty"] + d["p_ret"] + d["dmg"] + d["op_def"] + d["tf_out"] + d["oth_out"]
        if rec:
            rec.purchase_qty = d["p_qty"]
            rec.sales_return_qty = d["s_ret"]
            rec.opname_surplus_qty = d["op_surp"]
            rec.transfer_in_qty = d["tf_in"]
            rec.other_in_qty = d["oth_in"]
            rec.total_in_qty = tot_in

            rec.sales_qty = d["s_qty"]
            rec.purchase_return_qty = d["p_ret"]
            rec.damage_loss_qty = d["dmg"]
            rec.opname_deficit_qty = d["op_def"]
            rec.transfer_out_qty = d["tf_out"]
            rec.other_out_qty = d["oth_out"]
            rec.total_out_qty = tot_out

            rec.closing_qty = rec.opening_qty + tot_in - tot_out
            rec.total_cost_value = float(quantize_money(to_decimal(max(0, rec.closing_qty)) * to_decimal(rec.buy_price or 0.0)))
            rec.updated_at = now
            updated_count += 1
        else:
            buy_p = missing_prod_map.get(pid, 0.0)
            op_qty = prev_balance_map.get(pid, 0)
            cl_qty = op_qty + tot_in - tot_out
            db.add(DailyStockBalance(
                store_id=store_id,
                product_id=pid,
                balance_date=today,
                opening_qty=op_qty,
                purchase_qty=d["p_qty"],
                sales_return_qty=d["s_ret"],
                opname_surplus_qty=d["op_surp"],
                transfer_in_qty=d["tf_in"],
                other_in_qty=d["oth_in"],
                total_in_qty=tot_in,
                sales_qty=d["s_qty"],
                purchase_return_qty=d["p_ret"],
                damage_loss_qty=d["dmg"],
                opname_deficit_qty=d["op_def"],
                transfer_out_qty=d["tf_out"],
                other_out_qty=d["oth_out"],
                total_out_qty=tot_out,
                closing_qty=cl_qty,
                buy_price=buy_p,
                total_cost_value=float(quantize_money(to_decimal(max(0, cl_qty)) * to_decimal(buy_p))),
                created_at=now,
                updated_at=now
            ))
            updated_count += 1

    db.flush()
    return updated_count


# =============================================================================
# 3. MONTHLY STOCK BALANCE SNAPSHOT (TUTUP BUKU BULANAN / MAJOR CHECKPOINT)
# =============================================================================
def _get_store_inventory_products(db: Session, store_id: int):
    """Ambil produk aktif ditambah produk non-aktif yang masih memiliki stok/saldo/mutasi di cabang."""
    rel_ids = set()
    for q in (
        db.query(ProductStock.product_id).filter(ProductStock.warehouse_store_id == store_id, ProductStock.stock_qty != 0),
        db.query(DailyStockBalance.product_id).filter(DailyStockBalance.store_id == store_id).distinct(),
        db.query(MonthlyStockBalance.product_id).filter(MonthlyStockBalance.store_id == store_id).distinct(),
        db.query(StockMovement.product_id).filter(or_(StockMovement.to_store_id == store_id, StockMovement.from_store_id == store_id)).distinct(),
    ):
        for (pid,) in q.all():
            if pid is not None:
                rel_ids.add(pid)
    if rel_ids:
        return db.query(Product.id, Product.buy_price).filter(
            or_(Product.is_active == True, Product.id.in_(list(rel_ids)))
        ).all()
    return db.query(Product.id, Product.buy_price).filter(Product.is_active == True).all()


def generate_monthly_stock_snapshot(
    db: Session, store_id: int, year: int, month: int, user_id: Optional[int] = None
) -> Dict[str, Any]:
    """
    Mengunci dan merekam snapshot bulanan (Major Checkpoint) untuk periode `(year, month)` dengan rincian breakdown lengkap.
    """
    import calendar
    _, last_day = calendar.monthrange(year, month)
    first_date = date(year, month, 1)
    last_date = date(year, month, last_day)

    # ⚡ OPTIMASI 100K+ SKU: Query tuple ringan (id, buy_price) — termasuk SKU non-aktif yang punya stok/mutasi di toko
    products = _get_store_inventory_products(db, store_id)
    processed_count = 0
    now = get_now_wib_naive()

    # APP-001 + HISTORICAL MONTH OPTIMIZATION (SQL-only MIN/MAX date join agar tidak memuat jutaan ORM row ke RAM)
    bounds_subq = db.query(
        DailyStockBalance.product_id.label("product_id"),
        func.min(DailyStockBalance.balance_date).label("min_dt"),
        func.max(DailyStockBalance.balance_date).label("max_dt"),
    ).filter(
        DailyStockBalance.store_id == store_id,
        DailyStockBalance.balance_date >= first_date,
        DailyStockBalance.balance_date <= last_date,
    ).group_by(DailyStockBalance.product_id).subquery()

    first_day_opening_map = {
        pid: qty for pid, qty in db.query(
            DailyStockBalance.product_id, DailyStockBalance.opening_qty
        ).join(
            bounds_subq,
            and_(
                DailyStockBalance.product_id == bounds_subq.c.product_id,
                DailyStockBalance.balance_date == bounds_subq.c.min_dt,
            ),
        ).filter(DailyStockBalance.store_id == store_id).all()
    }
    last_day_closing_map = {
        pid: qty for pid, qty in db.query(
            DailyStockBalance.product_id, DailyStockBalance.closing_qty
        ).join(
            bounds_subq,
            and_(
                DailyStockBalance.product_id == bounds_subq.c.product_id,
                DailyStockBalance.balance_date == bounds_subq.c.max_dt,
            ),
        ).filter(DailyStockBalance.store_id == store_id).all()
    }

    # Fallback ke penutupan bulan sebelumnya (MonthlyStockBalance) lalu snapshot harian terakhir < first_date
    prev_year, prev_month = (year - 1, 12) if month == 1 else (year, month - 1)
    prev_closing_map: Dict[int, Any] = {
        pid: qty for pid, qty in db.query(
            MonthlyStockBalance.product_id, MonthlyStockBalance.closing_qty
        ).filter(
            MonthlyStockBalance.store_id == store_id,
            MonthlyStockBalance.period_year == prev_year,
            MonthlyStockBalance.period_month == prev_month,
        ).all()
    }
    daily_prev_map = _get_latest_daily_closing_map(db, store_id, first_date)
    for pid, qty in daily_prev_map.items():
        prev_closing_map.setdefault(pid, qty)

    daily_stats_records = db.query(
        DailyStockBalance.product_id,
        func.coalesce(func.sum(DailyStockBalance.purchase_qty), 0).label("tot_purchase"),
        func.coalesce(func.sum(DailyStockBalance.sales_return_qty), 0).label("tot_sales_return"),
        func.coalesce(func.sum(DailyStockBalance.opname_surplus_qty), 0).label("tot_opname_surplus"),
        func.coalesce(func.sum(DailyStockBalance.transfer_in_qty), 0).label("tot_transfer_in"),
        func.coalesce(func.sum(DailyStockBalance.other_in_qty), 0).label("tot_other_in"),
        func.coalesce(func.sum(DailyStockBalance.total_in_qty), 0).label("tot_in"),
        func.coalesce(func.sum(DailyStockBalance.sales_qty), 0).label("tot_sales"),
        func.coalesce(func.sum(DailyStockBalance.purchase_return_qty), 0).label("tot_purchase_return"),
        func.coalesce(func.sum(DailyStockBalance.damage_loss_qty), 0).label("tot_damage_loss"),
        func.coalesce(func.sum(DailyStockBalance.opname_deficit_qty), 0).label("tot_opname_deficit"),
        func.coalesce(func.sum(DailyStockBalance.transfer_out_qty), 0).label("tot_transfer_out"),
        func.coalesce(func.sum(DailyStockBalance.other_out_qty), 0).label("tot_other_out"),
        func.coalesce(func.sum(DailyStockBalance.total_out_qty), 0).label("tot_out")
    ).filter(
        DailyStockBalance.store_id == store_id,
        DailyStockBalance.balance_date >= first_date,
        DailyStockBalance.balance_date <= last_date
    ).group_by(DailyStockBalance.product_id).all()
    daily_stats_map = {r.product_id: r for r in daily_stats_records}

    existing_monthly_records = db.query(MonthlyStockBalance).filter(
        MonthlyStockBalance.store_id == store_id,
        MonthlyStockBalance.period_year == year,
        MonthlyStockBalance.period_month == month
    ).all()
    existing_monthly_map = {r.product_id: r for r in existing_monthly_records}
    new_monthly_records = []

    # ⚡ HPP Moving Average: Pre-fetch cost map untuk efisiensi O(1) & valuasi akuntansi bulanan
    avg_costs = db.query(ProductAvgCost).filter(ProductAvgCost.store_id == store_id).all()
    avg_cost_map = {pac.product_id: float(pac.avg_cost) for pac in avg_costs if pac.avg_cost and pac.avg_cost > 0}

    for p in products:
        p_id = p.id
        avg_c = avg_cost_map.get(p_id)
        buy_p = avg_c if avg_c is not None else float(p.buy_price or 0.0)

        # O(1) memory lookups
        first_open_val = first_day_opening_map.get(p_id)
        last_close_val = last_day_closing_map.get(p_id)
        daily_stats = daily_stats_map.get(p_id)

        opening_qty = to_decimal(first_open_val if first_open_val is not None else prev_closing_map.get(p_id, Decimal("0.000")))
        p_qty = to_decimal(daily_stats.tot_purchase) if daily_stats else Decimal("0.000")
        s_ret_qty = to_decimal(daily_stats.tot_sales_return) if daily_stats else Decimal("0.000")
        op_surplus = to_decimal(daily_stats.tot_opname_surplus) if daily_stats else Decimal("0.000")
        tf_in = to_decimal(daily_stats.tot_transfer_in) if daily_stats else Decimal("0.000")
        oth_in = to_decimal(daily_stats.tot_other_in) if daily_stats else Decimal("0.000")
        tot_in = to_decimal(daily_stats.tot_in) if daily_stats else Decimal("0.000")

        s_qty = to_decimal(daily_stats.tot_sales) if daily_stats else Decimal("0.000")
        p_ret_qty = to_decimal(daily_stats.tot_purchase_return) if daily_stats else Decimal("0.000")
        dmg_qty = to_decimal(daily_stats.tot_damage_loss) if daily_stats else Decimal("0.000")
        op_deficit = to_decimal(daily_stats.tot_opname_deficit) if daily_stats else Decimal("0.000")
        tf_out = to_decimal(daily_stats.tot_transfer_out) if daily_stats else Decimal("0.000")
        oth_out = to_decimal(daily_stats.tot_other_out) if daily_stats else Decimal("0.000")
        tot_out = to_decimal(daily_stats.tot_out) if daily_stats else Decimal("0.000")

        closing_qty = to_decimal(last_close_val if last_close_val is not None else max(Decimal("0.000"), opening_qty + tot_in - tot_out))
        cost_val = float(quantize_money(to_decimal(max(Decimal("0.000"), closing_qty)) * to_decimal(buy_p)))

        # Upsert monthly balance (O(1) memory lookup)
        m_rec = existing_monthly_map.get(p_id)

        if m_rec:
            has_changed = (
                m_rec.opening_qty != opening_qty or
                m_rec.purchase_qty != p_qty or
                m_rec.sales_return_qty != s_ret_qty or
                m_rec.opname_surplus_qty != op_surplus or
                m_rec.transfer_in_qty != tf_in or
                m_rec.other_in_qty != oth_in or
                m_rec.total_in_qty != tot_in or
                m_rec.sales_qty != s_qty or
                m_rec.purchase_return_qty != p_ret_qty or
                m_rec.damage_loss_qty != dmg_qty or
                m_rec.opname_deficit_qty != op_deficit or
                m_rec.transfer_out_qty != tf_out or
                m_rec.other_out_qty != oth_out or
                m_rec.total_out_qty != tot_out or
                m_rec.closing_qty != closing_qty or
                m_rec.buy_price != buy_p or
                m_rec.total_cost_value != cost_val
            )
            if has_changed:
                m_rec.opening_qty = opening_qty
                m_rec.purchase_qty = p_qty
                m_rec.sales_return_qty = s_ret_qty
                m_rec.opname_surplus_qty = op_surplus
                m_rec.transfer_in_qty = tf_in
                m_rec.other_in_qty = oth_in
                m_rec.total_in_qty = tot_in
                m_rec.sales_qty = s_qty
                m_rec.purchase_return_qty = p_ret_qty
                m_rec.damage_loss_qty = dmg_qty
                m_rec.opname_deficit_qty = op_deficit
                m_rec.transfer_out_qty = tf_out
                m_rec.other_out_qty = oth_out
                m_rec.total_out_qty = tot_out
                m_rec.closing_qty = closing_qty
                m_rec.buy_price = buy_p
                m_rec.total_cost_value = cost_val
            if user_id is not None and not m_rec.is_locked:
                m_rec.is_locked = True
                m_rec.closed_at = now
                m_rec.closed_by = user_id
        else:
            new_monthly_records.append({
                "store_id": store_id,
                "product_id": p_id,
                "period_year": year,
                "period_month": month,
                "opening_qty": opening_qty,
                "purchase_qty": p_qty,
                "sales_return_qty": s_ret_qty,
                "opname_surplus_qty": op_surplus,
                "transfer_in_qty": tf_in,
                "other_in_qty": oth_in,
                "total_in_qty": tot_in,
                "sales_qty": s_qty,
                "purchase_return_qty": p_ret_qty,
                "damage_loss_qty": dmg_qty,
                "opname_deficit_qty": op_deficit,
                "transfer_out_qty": tf_out,
                "other_out_qty": oth_out,
                "total_out_qty": tot_out,
                "closing_qty": closing_qty,
                "buy_price": buy_p,
                "total_cost_value": cost_val,
                "is_locked": bool(user_id is not None),
                "closed_at": now if user_id is not None else None,
                "closed_by": user_id
            })
        processed_count += 1

    if new_monthly_records:
        for i in range(0, len(new_monthly_records), 1000):
            db.bulk_insert_mappings(MonthlyStockBalance, new_monthly_records[i:i + 1000])
    db.flush()
    logger.info(f"[MONTHLY CLOSING] Snapshot bulanan toko #{store_id} {year}-{month:02d} terkunci ({processed_count} produk).")

    return {
        "store_id": store_id,
        "period": f"{year}-{month:02d}",
        "products_processed": processed_count
    }


# =============================================================================
# 4. DISASTER RECOVERY & RECALCULATION ENGINE (SELF-HEALING)
# =============================================================================
def recalculate_and_heal_inventory_ledger(
    db: Session, store_id: int, start_from_date: Optional[date] = None
) -> Dict[str, Any]:
    """
    ENGINE REKALKULASI & PEMULIHAN SALDO INVENTORI:
    Merekonstruksi seluruh snapshot harian/bulanan dari tabel `stock_movements` (SSOT),
    dan mensinkronkan kembali saldo real-time `ProductStock.stock_qty`.
    """
    now = get_now_wib_naive()
    today = get_today_wib()

    # ⚡ S3: Cegah race condition terhadap penjualan yang sedang berjalan (cek shift aktif)
    from app.models import ShiftLog, ShiftStatusEnum
    open_shifts = db.query(ShiftLog).filter(
        ShiftLog.store_id == store_id,
        ShiftLog.status == ShiftStatusEnum.OPEN
    ).all()
    if open_shifts:
        shift_details = ", ".join([f"Shift #{s.shift_number} (POS: {s.register_no or 'POS'})" for s in open_shifts])
        raise ValueError(
            f"Rekalkulasi inventori ditolak: ditemukan {len(open_shifts)} sesi shift kasir aktif ({shift_details}). "
            f"Seluruh shift kasir wajib ditutup terlebih dahulu sebelum rekalkulasi saldo persediaan dijalankan."
        )

    # 1. Tentukan tanggal mulai rekalkulasi snapshot stok dari mutasi stok paling awal
    if not start_from_date:
        earliest_mov = db.query(func.min(StockMovement.created_at)).filter(
            or_(StockMovement.to_store_id == store_id, StockMovement.from_store_id == store_id)
        ).scalar()
        if earliest_mov:
            d_val = earliest_mov.date() if isinstance(earliest_mov, datetime) else earliest_mov
            start_from_date = date(d_val.year, d_val.month, 1)
        else:
            start_from_date = date(today.year, today.month, 1)

    # Pre-fetch master produk (aktif + non-aktif yang masih punya riwayat/stok cabang) & HPP Moving Average 1x
    preloaded_products = _get_store_inventory_products(db, store_id)
    avg_costs_rows = db.query(ProductAvgCost.product_id, ProductAvgCost.avg_cost).filter(
        ProductAvgCost.store_id == store_id
    ).all()
    preloaded_avg_map = {
        pac.product_id: float(pac.avg_cost)
        for pac in avg_costs_rows
        if pac.avg_cost and pac.avg_cost > 0
    }

    # 2. Loop dari start_from_date sampai hari ini dengan in-memory prev_map chaining
    import calendar
    all_active_ids = [p.id for p in preloaded_products]
    running_prev_map = _get_latest_daily_closing_map(db, store_id, start_from_date, product_ids=all_active_ids)
    missing_init_ids = [pid for pid in all_active_ids if pid not in running_prev_map]
    if missing_init_ids:
        running_prev_map.update(
            _calc_opening_from_movements(
                db, store_id, datetime.combine(start_from_date, datetime.min.time()), missing_init_ids
            )
        )

    curr_date = start_from_date
    days_count = 0
    while curr_date <= today:
        snap_res = generate_daily_stock_snapshot(
            db,
            store_id,
            curr_date,
            _preloaded_products=preloaded_products,
            _preloaded_avg_cost_map=preloaded_avg_map,
            _preloaded_prev_map=running_prev_map,
            sparse=True,
        )
        running_prev_map = snap_res.get("_closing_map") or running_prev_map
        # Jika akhir bulan, update snapshot bulanan
        _, last_d = calendar.monthrange(curr_date.year, curr_date.month)
        if curr_date.day == last_d or curr_date == today:
            generate_monthly_stock_snapshot(db, store_id, curr_date.year, curr_date.month)
        curr_date += timedelta(days=1)
        days_count += 1

    # 3. Sinkronkan saldo live `product_stocks` dari running_prev_map (aman untuk snapshot harian sparse)
    # CONC-002: Canonical deterministic lock ordering (product_id ASC) & with_for_update()
    latest_items = sorted(running_prev_map.items(), key=lambda kv: kv[0])

    # Pre-fetch and lock ProductStock (semua rak + gudang) and ProductAvgCost in chunked batches
    b_pids = [pid for pid, _ in latest_items]
    wh_stocks_map = {}
    disp_stocks_map = {}
    pac_map = {}
    CHUNK_SIZE = 1000
    for i in range(0, len(b_pids), CHUNK_SIZE):
        chunk = b_pids[i:i + CHUNK_SIZE]
        p_stocks = db.query(ProductStock).filter(
            ProductStock.warehouse_store_id == store_id,
            ProductStock.product_id.in_(chunk)
        ).order_by(ProductStock.product_id.asc(), ProductStock.id.asc()).with_for_update().all()
        for ps in p_stocks:
            if ps.rack_shelf_id is None:
                wh_stocks_map.setdefault(ps.product_id, []).append(ps)
            else:
                disp_stocks_map.setdefault(ps.product_id, []).append(ps)

        pacs = db.query(ProductAvgCost).filter(
            ProductAvgCost.store_id == store_id,
            ProductAvgCost.product_id.in_(chunk)
        ).order_by(ProductAvgCost.product_id.asc()).with_for_update().all()
        for pac in pacs:
            pac_map[pac.product_id] = pac

    discrepancies_fixed = 0
    for pid, closing_val in latest_items:
        target_total = to_decimal(closing_val or 0)
        wh_rows = wh_stocks_map.get(pid, [])
        disp_rows = disp_stocks_map.get(pid, [])
        disp_sum = sum((to_decimal(r.stock_qty or 0) for r in disp_rows), Decimal("0.000"))

        if disp_sum > Decimal("0.000") and target_total < disp_sum:
            # Pangkas stok display jika total toko sah lebih kecil daripada saldo display agar tidak overstate
            rem_cap = max(Decimal("0.000"), target_total)
            for dr in disp_rows:
                take = min(max(Decimal("0.000"), to_decimal(dr.stock_qty or 0)), rem_cap)
                if to_decimal(dr.stock_qty or 0) != take:
                    dr.stock_qty = take
                    dr.updated_at = now
                    discrepancies_fixed += 1
                rem_cap -= take
            wh_target = target_total - max(Decimal("0.000"), target_total)
        else:
            wh_target = target_total - disp_sum

        if wh_rows:
            p_stock = wh_rows[0]
            if to_decimal(p_stock.stock_qty or 0) != wh_target:
                discrepancies_fixed += 1
                p_stock.stock_qty = wh_target
                p_stock.updated_at = now
            for extra_wh in wh_rows[1:]:
                if to_decimal(extra_wh.stock_qty or 0) != Decimal("0.000"):
                    extra_wh.stock_qty = Decimal("0.000")
                    extra_wh.updated_at = now
                    discrepancies_fixed += 1
        else:
            new_stk = ProductStock(
                product_id=pid,
                warehouse_store_id=store_id,
                rack_shelf_id=None,
                stock_qty=wh_target,
                updated_at=now
            )
            db.add(new_stk)
            discrepancies_fixed += 1

        # Sinkronkan saldo akun Moving Average (ProductAvgCost) agar total stok toko 100% klop
        pac = pac_map.get(pid)
        if pac:
            if pac.qty_on_hand != target_total:
                pac.qty_on_hand = target_total
                pac.total_value = quantize_money(max(Decimal("0.00"), target_total) * to_decimal(pac.avg_cost or 0))
                pac.updated_at = now

    # Commit penyembuhan stok/snapshot lebih dahulu karena helper GL melakukan commit internal per tahap
    db.commit()

    # 4. Rekalkulasi & Backfill Jurnal Buku Besar (GL) untuk seluruh bulan yang terlewat (inception)
    gl_recalc_stats = {}
    gl_error_msg = None
    try:
        from app.services.journal_service import recalculate_and_heal_financial_journals
        gl_recalc_stats = recalculate_and_heal_financial_journals(
            db=db,
            store_id=store_id,
            start_from_date=None
        )
    except Exception as gl_err:
        db.rollback()
        gl_error_msg = str(gl_err)
        logger.exception(f"[RECALC GL] Error saat sinkronisasi jurnal keuangan: {gl_err}")

    db.commit()

    return {
        "status": "warning" if gl_error_msg else "success",
        "store_id": store_id,
        "start_date": str(start_from_date),
        "days_rebuilt": days_count,
        "discrepancies_healed": discrepancies_fixed,
        "total_products": len(latest_items),
        "journals_healed": gl_recalc_stats.get("total_journals_healed", 0),
        "healed_eod_journals": gl_recalc_stats.get("healed_eod_journals", 0),
        "healed_document_journals": gl_recalc_stats.get("healed_document_journals", 0),
        "gl_sync_status": "warning" if gl_error_msg else "ok",
        "gl_error": gl_error_msg,
        "timestamp": now.strftime("%d-%m-%Y %H:%M:%S")
    }


# =============================================================================
# 5. KARTU STOK (STOCK CARD REPORT GENERATOR)
# =============================================================================
def get_stock_card_report(
    db: Session, store_id: int, product_id: int, start_date: date, end_date: date
) -> Dict[str, Any]:
    """
    Menghasilkan data Kartu Stok komprehensif untuk suatu produk pada rentang tanggal tertentu.
    Struktur: Saldo Awal -> Pergerakan Kronologis (Tanggal, Jam, No. Dokumen, Tipe, Masuk, Keluar, Saldo Berjalan, Ket) -> Saldo Akhir.
    """
    product = db.query(Product).filter(Product.id == product_id).first()
    if not product:
        raise ValueError(f"Produk #{product_id} tidak ditemukan.")

    store = db.query(WarehouseStore).filter(WarehouseStore.id == store_id).first()
    store_name = store.name if store else f"Toko #{store_id}"

    start_dt = datetime.combine(start_date, datetime.min.time())
    end_dt = datetime.combine(end_date, datetime.max.time())

    # 1. Hitung Saldo Awal sebelum start_date
    prev_date = start_date - timedelta(days=1)
    prev_snap = db.query(DailyStockBalance).filter(
        DailyStockBalance.store_id == store_id,
        DailyStockBalance.product_id == product_id,
        DailyStockBalance.balance_date == prev_date
    ).first()

    if prev_snap:
        opening_balance = prev_snap.closing_qty
    else:
        # ⚡ INV-005: Optimize with nearest historical anchor snapshot to avoid multi-year full table scan
        anchor_snap = db.query(DailyStockBalance).filter(
            DailyStockBalance.store_id == store_id,
            DailyStockBalance.product_id == product_id,
            DailyStockBalance.balance_date < start_date
        ).order_by(DailyStockBalance.balance_date.desc()).first()

        filter_conds = [StockMovement.product_id == product_id, StockMovement.created_at < start_dt]
        if anchor_snap:
            base_qty = anchor_snap.closing_qty
            anchor_start_dt = datetime.combine(anchor_snap.balance_date + timedelta(days=1), datetime.min.time())
            filter_conds.append(StockMovement.created_at >= anchor_start_dt)
        else:
            base_qty = 0

        # SQL-002 & INV-001: Single SQL conditional aggregation query with abs() for outbound movements
        agg_before = db.query(
            func.coalesce(func.sum(case((and_(StockMovement.to_store_id == store_id, StockMovement.movement_type != MovementTypeEnum.STOCK_OPNAME), StockMovement.qty), else_=0)), 0).label("in_qty"),
            func.coalesce(func.sum(case((and_(StockMovement.from_store_id == store_id, StockMovement.movement_type != MovementTypeEnum.STOCK_OPNAME), func.abs(StockMovement.qty)), else_=0)), 0).label("out_qty"),
            func.coalesce(func.sum(case((and_(StockMovement.movement_type == MovementTypeEnum.STOCK_OPNAME, or_(StockMovement.to_store_id == store_id, StockMovement.from_store_id == store_id)), StockMovement.qty), else_=0)), 0).label("adj_qty")
        ).filter(*filter_conds).first()

        in_b = agg_before.in_qty if agg_before else 0
        out_b = agg_before.out_qty if agg_before else 0
        adj_b = agg_before.adj_qty if agg_before else 0
        opening_balance = to_decimal(base_qty) + to_decimal(in_b) - to_decimal(out_b) + to_decimal(adj_b)

    # 2. Ambil mutasi dalam rentang tanggal
    # SQL-003: Eager load user to eliminate N+1 lazy loading queries in chronological loop
    movements = db.query(StockMovement).options(
        joinedload(StockMovement.user)
    ).filter(
        StockMovement.product_id == product_id,
        or_(StockMovement.to_store_id == store_id, StockMovement.from_store_id == store_id),
        StockMovement.created_at >= start_dt,
        StockMovement.created_at <= end_dt
    ).order_by(StockMovement.created_at.asc()).all()

    running_qty = to_decimal(opening_balance)
    total_in = Decimal("0.000")
    total_out = Decimal("0.000")
    entries = []

    type_label_map = {
        MovementTypeEnum.PURCHASE_RECEIPT: "Penerimaan Supplier (BPB)",
        MovementTypeEnum.SUPPLIER_RETURN: "Retur ke Supplier",
        MovementTypeEnum.CASHIER_SALE: "Penjualan Kasir POS",
        MovementTypeEnum.SALES_RETURN: "Retur Penjualan",
        MovementTypeEnum.STOCK_OPNAME: "Koreksi Stock Opname (KKSO)",
        MovementTypeEnum.DAMAGE_WRITE_OFF: "Pemusnahan Rusak/Expired",
        MovementTypeEnum.INTER_STORE_TRANSFER: "Transfer Antar Cabang/Rak",
        MovementTypeEnum.DISPLAY_LOAD: "Pindah Gudang -> Display",
        MovementTypeEnum.INITIAL_BALANCE: "Saldo Awal Sistem"
    }

    p_unit = product.unit or "PCS"
    for m in movements:
        qty_in = Decimal("0.000")
        qty_out = Decimal("0.000")

        m_qty_dec = to_decimal(m.qty)
        if m.movement_type == MovementTypeEnum.STOCK_OPNAME:
            if m_qty_dec >= 0:
                qty_in = m_qty_dec
                running_qty += qty_in
                total_in += qty_in
            else:
                qty_out = abs(m_qty_dec)
                running_qty -= qty_out
                total_out += qty_out
        else:
            # Perpindahan rak internal (mis. DISPLAY_LOAD di cabang sama) tidak menambah total_in/total_out cabang
            if m.from_store_id == store_id and m.to_store_id == store_id:
                pass
            else:
                if m.to_store_id == store_id:
                    qty_in = abs(m_qty_dec)
                    running_qty += qty_in
                    total_in += qty_in
                if m.from_store_id == store_id:
                    qty_out = abs(m_qty_dec)
                    running_qty -= qty_out
                    total_out += qty_out

        user_name = m.user.full_name if m.user else "Sistem"
        t_label = type_label_map.get(m.movement_type, m.movement_type.value)

        entries.append({
            "movement_no": m.movement_no,
            "datetime": m.created_at.strftime("%d-%m-%Y %H:%M"),
            "reference_no": m.reference_no or "-",
            "movement_type": m.movement_type.value,
            "type_label": t_label,
            "qty_in": format_qty(qty_in, p_unit),
            "qty_out": format_qty(qty_out, p_unit),
            "running_balance": format_qty(running_qty, p_unit),
            "notes": m.notes or "-",
            "user_name": user_name
        })

    return {
        "store": {"id": store_id, "name": store_name},
        "product": {
            "id": product.id,
            "barcode": product.barcode,
            "name": product.name,
            "unit": p_unit,
            "buy_price": float(product.buy_price or 0.0),
            "sell_price": float(product.sell_price or 0.0),
            "category_name": product.category.name if product.category else "-"
        },
        "period": {"start_date": str(start_date), "end_date": str(end_date)},
        "opening_balance": format_qty(opening_balance, p_unit),
        "total_in": format_qty(total_in, p_unit),
        "total_out": format_qty(total_out, p_unit),
        "closing_balance": format_qty(running_qty, p_unit),
        "total_cost_value": float(max(0, running_qty)) * float(
            (db.query(ProductAvgCost.avg_cost).filter(
                ProductAvgCost.store_id == store_id,
                ProductAvgCost.product_id == product.id
            ).scalar() or 0.0) or (product.buy_price or 0.0)
        ),
        "movements": entries
    }


def ensure_daily_snapshots_exist(db: Session, store_id: int, d_from: date, d_to: date) -> List[date]:
    """
    Memastikan snapshot saldo harian (DailyStockBalance) tersedia untuk rentang tanggal yang diminta.
    Secara otomatis melakukan auto-heal / backfill jika terdapat tanggal lampau yang belum memiliki snapshot
    (terutama jika terdapat mutasi stok pada tanggal tersebut atau pada tanggal penutupan d_to).
    Mengembalikan daftar tanggal yang berhasil di-generate.
    """
    today = get_today_wib()
    if d_from > d_to:
        d_from, d_to = d_to, d_from

    eff_to = min(d_to, today)
    eff_from = min(d_from, today)
    if eff_from > eff_to:
        return []

    # 1. Cari tanggal yang memiliki mutasi stok dalam rentang
    start_dt = datetime.combine(eff_from, datetime.min.time())
    end_dt = datetime.combine(eff_to, datetime.max.time())
    mov_dates_query = db.query(func.date(StockMovement.created_at)).filter(
        or_(StockMovement.to_store_id == store_id, StockMovement.from_store_id == store_id),
        StockMovement.created_at >= start_dt,
        StockMovement.created_at <= end_dt
    ).distinct().all()

    dates_to_check = set()
    for r in mov_dates_query:
        raw_d = r[0]
        if not raw_d:
            continue
        if isinstance(raw_d, str):
            try:
                dates_to_check.add(date.fromisoformat(raw_d[:10]))
            except ValueError:
                continue
        elif isinstance(raw_d, datetime):
            dates_to_check.add(raw_d.date())
        else:
            dates_to_check.add(raw_d)

    if not dates_to_check:
        return []

    # 2. Filter tanggal yang belum memiliki record di DailyStockBalance (1 query IN)
    existing_dates = set(r[0] for r in db.query(DailyStockBalance.balance_date).filter(
        DailyStockBalance.store_id == store_id,
        DailyStockBalance.balance_date.in_(list(dates_to_check))
    ).distinct().all())
    missing_dates = [dt for dt in sorted(dates_to_check) if dt not in existing_dates]

    if not missing_dates:
        return []

    # 3. Preload products & avg cost map 1x untuk efisiensi
    preloaded_products = db.query(Product.id, Product.buy_price).filter(Product.is_active == True).all()
    avg_costs_rows = db.query(ProductAvgCost.product_id, ProductAvgCost.avg_cost).filter(
        ProductAvgCost.store_id == store_id
    ).all()
    preloaded_avg_map = {
        pac.product_id: float(pac.avg_cost)
        for pac in avg_costs_rows
        if pac.avg_cost and pac.avg_cost > 0
    }

    generated = []
    for dt in missing_dates:
        try:
            with db.begin_nested():
                generate_daily_stock_snapshot(
                    db,
                    store_id,
                    dt,
                    _preloaded_products=preloaded_products,
                    _preloaded_avg_cost_map=preloaded_avg_map
                )
                db.flush()
            generated.append(dt)
            logger.info(f"[LEDGER AUTO-HEAL] Berhasil backfill snapshot harian store #{store_id} tgl {dt}")
        except IntegrityError:
            pass
        except Exception as e:
            logger.warning(f"[LEDGER AUTO-HEAL] Gagal generate snapshot tgl {dt}: {e}")

    return generated


def compact_idle_daily_stock_balances(
    db: Session,
    keep_days: int = 30,
    batch_size: int = 25000,
    max_batches: Optional[int] = None,
) -> Dict[str, Any]:
    """
    Memangkas baris historis idle (total_in_qty = 0 AND total_out_qty = 0) pada `daily_stock_balances`
    yang lebih tua dari `keep_days` secara bertahap (chunked) agar tidak mengunci tabel atau membengkakkan undo log.
    Semua baris bermutasi (total_in_qty != 0 atau total_out_qty != 0) dan `keep_days` terakhir tetap dipertahankan.
    """
    cutoff = get_today_wib() - timedelta(days=max(1, int(keep_days)))
    lim = max(100, int(batch_size))
    dialect = (db.bind.dialect.name if db.bind is not None else "").lower()

    if dialect == "sqlite":
        del_sql = text(
            "DELETE FROM daily_stock_balances WHERE id IN ("
            "  SELECT id FROM daily_stock_balances "
            "  WHERE total_in_qty = 0 AND total_out_qty = 0 AND balance_date < :cutoff "
            "  LIMIT :lim"
            ")"
        )
    else:
        del_sql = text(
            "DELETE FROM daily_stock_balances "
            "WHERE total_in_qty = 0 AND total_out_qty = 0 AND balance_date < :cutoff "
            "LIMIT :lim"
        )

    total_deleted = 0
    batches = 0
    while True:
        if max_batches is not None and batches >= max_batches:
            break
        res = db.execute(del_sql, {"cutoff": cutoff, "lim": lim})
        db.commit()
        deleted = int(res.rowcount or 0)
        total_deleted += deleted
        batches += 1
        if deleted < lim:
            break

    return {
        "cutoff_date": str(cutoff),
        "deleted_rows": total_deleted,
        "batches": batches,
    }

