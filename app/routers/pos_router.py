from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy.orm import Session, joinedload, selectinload
from sqlalchemy import or_, func, desc, case, and_
from sqlalchemy.exc import IntegrityError, OperationalError
from typing import List, Optional, Any, Dict
from datetime import datetime, timedelta
import json
import logging
import threading
import time
import uuid

from app.database import get_db
from app.models import (
    Product, ProductStock, ShiftLog, Transaction, TransactionDetail, TransactionPayment,
    StockMovement, MovementTypeEnum, PaymentMethodEnum, ShiftStatusEnum, User,
    Customer, AccountsReceivable, DebtStatusEnum, SalesReturn, SalesReturnDetail,
    Category, DailyStockBalance, WarehouseStore, AuditLog
)

from app.schemas import (
    POSCheckoutSchema, POSCartPreviewSchema, POSReturnSchema, POSQRISGenerateSchema,
    POS_QTY_CONFIRM_THRESHOLD,
)
from app.auth import get_current_user, require_permission, enforce_store_access, resolve_scoped_store_id, has_permission
from app.services.journal_service import ex_tax_line_revenue_expr
from decimal import Decimal, ROUND_DOWN
from app.config import settings, CUSTOMER_TIER_DISCOUNTS
from app.utils.money import (
    to_decimal, quantize_money, ZERO_MONEY, format_qty,
    calculate_loyalty_points, extract_transaction_point_paid
)
from app.services.moving_average_service import relieve_cost, receive_cost, get_avg_cost, prefetch_avg_costs
from app.services.journal_service import post_from_sales_return, inclusive_aware_line_gross_expr
from app.utils.timezone import today_wib, now_wib, get_now_wib_naive

router = APIRouter(prefix="/api/pos", tags=["POS Checkout & Transactions"])
logger = logging.getLogger("tokoku.pos")


# In-memory thread-safe cache for active promotions snapshot (POS-004)
_ACTIVE_PROMO_CACHE = {"data": None, "index": None, "timestamp": 0.0}
_ACTIVE_PROMO_LOCK = threading.Lock()
_ACTIVE_PROMO_TTL = 30.0  # seconds

# Harga grosir bertingkat: field lama bernama tier_*_ tetapi kini berlaku untuk semua konsumen.
_WHOLESALE_TIERS = (
    ("Silver", "tier_silver_min_qty", "tier_silver_price"),
    ("Gold", "tier_gold_min_qty", "tier_gold_price"),
    ("Platinum", "tier_platinum_min_qty", "tier_platinum_price"),
)


def resolve_wholesale_tier_price(prod, qty_dec: Decimal):
    """Ambil harga tier termurah yang min_qty-nya sudah terpenuhi oleh qty (bukan berdasarkan tier pelanggan)."""
    candidates = []
    for label, min_attr, price_attr in _WHOLESALE_TIERS:
        min_q = int(getattr(prod, min_attr, 0) or 0)
        price = to_decimal(getattr(prod, price_attr, 0) or 0)
        if min_q > 0 and price > ZERO_MONEY and qty_dec >= Decimal(min_q):
            candidates.append((price, label))
    if not candidates:
        return ZERO_MONEY, ""
    return min(candidates, key=lambda c: c[0])


def invalidate_promo_cache():
    with _ACTIVE_PROMO_LOCK:
        _ACTIVE_PROMO_CACHE["data"] = None
        _ACTIVE_PROMO_CACHE["index"] = None
        _ACTIVE_PROMO_CACHE["timestamp"] = 0.0


def _build_promo_index(snapshot: List[dict]):
    by_id: Dict[int, dict] = {}
    by_product: Dict[int, List[dict]] = {}
    cart_promos: List[dict] = []
    for p in snapshot:
        by_id[p["id"]] = p
        pid = p["product_id"]
        if pid is not None:
            by_product.setdefault(pid, []).append(p)
        elif p["category_id"] is None:
            cart_promos.append(p)
    return by_id, by_product, cart_promos


def _get_active_promotions_index(db: Session):
    now_ts = time.time()
    with _ACTIVE_PROMO_LOCK:
        idx = _ACTIVE_PROMO_CACHE["index"]
        if idx is not None and (now_ts - _ACTIVE_PROMO_CACHE["timestamp"]) < _ACTIVE_PROMO_TTL:
            return idx
    snapshot = _get_active_promotions_snapshot(db)
    idx = _build_promo_index(snapshot)
    with _ACTIVE_PROMO_LOCK:
        if _ACTIVE_PROMO_CACHE["data"] is snapshot:
            _ACTIVE_PROMO_CACHE["index"] = idx
    return idx

def _get_active_promotions_snapshot(db: Session) -> List[dict]:
    now_ts = time.time()
    with _ACTIVE_PROMO_LOCK:
        cached = _ACTIVE_PROMO_CACHE["data"]
        if cached is not None and (now_ts - _ACTIVE_PROMO_CACHE["timestamp"]) < _ACTIVE_PROMO_TTL:
            return cached

    from app.models import Promotion
    today_dt = today_wib()
    promos = db.query(Promotion).options(joinedload(Promotion.reward_product)).filter(
        Promotion.is_active == True,
        or_(Promotion.start_date.is_(None), Promotion.start_date <= today_dt),
        or_(Promotion.end_date.is_(None), Promotion.end_date >= today_dt)
    ).all()

    snapshot = []
    for p in promos:
        reward_price = to_decimal(p.reward_product.sell_price) if p.reward_product else None
        p_type_val = p.promo_type.value if hasattr(p.promo_type, "value") else str(p.promo_type)
        snapshot.append({
            "id": p.id,
            "name": p.name,
            "target_tier": p.target_tier,
            "product_id": p.product_id,
            "category_id": p.category_id,
            "min_purchase_qty": to_decimal(p.min_purchase_qty or 1.0),
            "discount_amount": to_decimal(p.discount_amount or 0.0),
            "discount_percent": to_decimal(p.discount_percent or 0.0),
            "promo_type": p_type_val,
            "reward_product_id": p.reward_product_id,
            "reward_qty": to_decimal(p.reward_qty or 1.0),
            "reward_product_sell_price": reward_price,
            "is_stackable": bool(p.is_stackable),
            "floor_price_protection": bool(p.floor_price_protection),
            "min_purchase_amount": to_decimal(p.min_purchase_amount or 0.0)
        })

    with _ACTIVE_PROMO_LOCK:
        _ACTIVE_PROMO_CACHE["data"] = snapshot
        _ACTIVE_PROMO_CACHE["index"] = _build_promo_index(snapshot)
        _ACTIVE_PROMO_CACHE["timestamp"] = now_ts
    return snapshot

# --- 1. SCAN BARCODE / SKU UNTUK POS ---
@router.get("/scan")
def scan_product(
    code: str,
    store_id: int,
    current_user: User = Depends(require_permission("pos")),
    db: Session = Depends(get_db)
):
    store_id = resolve_scoped_store_id(
        current_user,
        store_id,
        "Akses ditolak: Anda hanya dapat memindai stok cabang Anda sendiri.",
    ) or store_id
    code_str = code.strip()
    # SQL-001 & POS-003: Fast direct point lookup on unique B-Tree indexes with eager loaded category.
    # ⚡ PERF-007: Gabungkan pencarian barcode/code/sku menjadi SATU query OR
    # (semuanya point-lookup pada index unik) sehingga hanya 1 round-trip ke
    # database alih-alih 3 query berantai saat produk tidak ketemu di kolom pertama.
    prod = db.query(Product).options(joinedload(Product.category)).filter(
        Product.is_active == True,
        or_(Product.barcode == code_str, Product.code == code_str, Product.sku == code_str)
    ).first()

    scale_info = None
    if not prod and len(code_str) == 13 and code_str.isdigit() and code_str[:2] in ("20", "21", "22", "23", "24", "25", "26", "27", "28", "29"):
        # ⚡ SCALE-001: Auto-resolusi Barcode Timbangan Digital In-Store (GS1 Variable Measure)
        plu_cand = [code_str[2:7], code_str[2:7].lstrip("0")]
        if plu_cand[1]:
            plu_cand.append(str(int(code_str[2:7])))
        prod = db.query(Product).options(joinedload(Product.category)).filter(
            Product.is_active == True,
            or_(
                Product.barcode.in_(plu_cand),
                Product.code.in_(plu_cand),
                Product.sku.in_(plu_cand),
                Product.id == (int(code_str[2:7]) if code_str[2:7].isdigit() else -1)
            )
        ).first()
        if prod:
            prefix = code_str[:2]
            if prefix in ("20", "28"):
                weight_g = int(code_str[7:12])
                scale_info = {"type": "weight", "qty": round(weight_g / 1000.0, 3), "raw_barcode": code_str}
            elif prefix in ("21", "29"):
                scale_info = {"type": "price", "total_price": float(code_str[7:12]), "raw_barcode": code_str}

    if not prod:
        raise HTTPException(status_code=404, detail=f"Produk dengan Kode/Barcode '{code}' tidak ditemukan!")

    # Ambil total stok toko ini
    store_stocks = db.query(ProductStock).filter(
        ProductStock.product_id == prod.id,
        ProductStock.warehouse_store_id == store_id
    ).all()

    total_qty = sum(s.stock_qty for s in store_stocks)
    active_disp_stock = next((s for s in store_stocks if s.rack_shelf_id is not None and s.stock_qty > 0), None)
    active_wh_stock = next((s for s in store_stocks if s.stock_qty > 0), None)
    best_stock_rec = active_disp_stock or active_wh_stock or (store_stocks[0] if store_stocks else None)
    preferred_rack_id = best_stock_rec.rack_shelf_id if best_stock_rec else None

    p_code = prod.code or prod.sku or f"{prod.id:08d}"

    # ⚡ Peringatan Dini Produk Mendekati Tanggal Kedaluwarsa di Kasir (Expiry Warning)
    from app.models import GoodsReceipt, GoodsReceiptDetail
    from app.utils.timezone import get_today_wib
    today_wib = get_today_wib()

    near_batch = None
    if total_qty > 0:
        near_batch = db.query(GoodsReceiptDetail.expiry_date, GoodsReceiptDetail.batch_no)\
            .join(GoodsReceipt, GoodsReceipt.id == GoodsReceiptDetail.receipt_id)\
            .filter(
                GoodsReceipt.store_id == store_id,
                GoodsReceiptDetail.product_id == prod.id,
                GoodsReceiptDetail.expiry_date.isnot(None),
                GoodsReceiptDetail.expiry_date >= today_wib - timedelta(days=30),
                GoodsReceiptDetail.expiry_date <= today_wib + timedelta(days=30)
            )\
            .order_by(GoodsReceiptDetail.expiry_date.asc())\
            .first()

    expiry_warning = None
    if near_batch and near_batch.expiry_date:
        exp_d = near_batch.expiry_date
        days_left = (exp_d - today_wib).days
        is_expired = days_left < 0
        is_near_expiry = days_left <= 7
        expiry_warning = {
            "expiry_date": exp_d.strftime("%Y-%m-%d"),
            "batch_no": near_batch.batch_no or "-",
            "days_left": days_left,
            "is_expired": is_expired,
            "is_near_expiry": is_near_expiry,
            "message": (
                f"Batch '{near_batch.batch_no or '-'}' LEWAT KEDALUWARSA ({exp_d.strftime('%d/%m/%Y')}, lewat {abs(days_left)} hari)!"
                if is_expired else
                f"Batch '{near_batch.batch_no or '-'}' mendekati kedaluwarsa ({exp_d.strftime('%d/%m/%Y')}, sisa {days_left} hari)!"
            )
        }

    return {
        "id": prod.id,
        "code": p_code,
        "sku": prod.sku or p_code,
        "barcode": prod.barcode,
        "name": prod.name,
        "category_name": prod.category.name if prod.category else "-",
        "sell_price": float(prod.sell_price),
        # ⚡ PPN-001 (FASE 3): kasir membutuhkan penanda kena PPN untuk menghitung
        # total tagihan sebelum preview server tiba.
        "is_taxable": bool(prod.is_taxable),
        # ⚡ GROSIR-001: Ambang batas harga grosir bertingkat member
        "tier_silver_min_qty": getattr(prod, "tier_silver_min_qty", 0) or 0,
        "tier_silver_price": float(getattr(prod, "tier_silver_price", 0.0) or 0.0),
        "tier_gold_min_qty": getattr(prod, "tier_gold_min_qty", 0) or 0,
        "tier_gold_price": float(getattr(prod, "tier_gold_price", 0.0) or 0.0),
        "tier_platinum_min_qty": getattr(prod, "tier_platinum_min_qty", 0) or 0,
        "tier_platinum_price": float(getattr(prod, "tier_platinum_price", 0.0) or 0.0),
        "unit": prod.unit,
        "rack_shelf_id": preferred_rack_id,
        "total_stock_qty": total_qty,
        "display_stock_qty": total_qty,
        "warehouse_stock_qty": total_qty,
        "is_out_of_display_stock": total_qty <= 0,
        "is_out_of_stock": total_qty <= 0,
        "expiry_warning": expiry_warning,
        "scale_info": scale_info
    }

# --- 2. POS PREVIEW & CHECKOUT TRANSAKSI ---
def _allocate_proportional(total: Decimal, weights: List[Decimal]) -> List[Decimal]:
    """
    ⚡ PPN-001: Bagi `total` ke beberapa baris secara proporsional terhadap `weights`
    memakai metode sisa terbesar, sehingga JUMLAH seluruh alokasi tepat sama dengan
    `total` (tidak ada rupiah yang hilang atau berlebih karena pembulatan).

    Dipakai untuk mengalokasikan diskon tingkat nota (mis. promo minimal belanja)
    ke setiap baris, karena basis pajak (DPP) harus mencerminkan harga yang
    benar-benar dibayar per baris.
    """
    total = quantize_money(total)
    weight_sum = sum((to_decimal(w) for w in weights), ZERO_MONEY)
    if total <= ZERO_MONEY or weight_sum <= ZERO_MONEY:
        return [ZERO_MONEY for _ in weights]

    total = min(total, weight_sum)
    raw = [(total * to_decimal(w) / weight_sum) for w in weights]
    allocated = [quantize_money(r, rounding=ROUND_DOWN) for r in raw]
    remainder = quantize_money(total - sum(allocated, ZERO_MONEY))

    # Bagikan sisa pembulatan (satuan sen) ke baris dengan pecahan terbesar
    order = sorted(range(len(raw)), key=lambda i: (raw[i] - allocated[i]), reverse=True)
    cents = int((remainder / Decimal("0.01")).to_integral_value())
    for i in order[: max(0, cents)]:
        allocated[i] = quantize_money(allocated[i] + Decimal("0.01"))
    return allocated


def _tax_on_rewards_from_details(details) -> Decimal:
    """
    ⚡ PPN-001 (FASE 3) & AUDIT-M3 (S2): Porsi PPN yang berasal dari baris barang hadiah
    pada transaksi yang sudah tersimpan (dipakai jalur replay idempoten & cetak ulang).

    Memprioritaskan kolom eksplisit `is_reward` (S2) dengan fallback heuristik
    (subtotal == 0 and tax_amount > 0) untuk transaksi legacy sebelum migrasi MIG-145.
    """
    total = ZERO_MONEY
    for d in details or []:
        is_rew = bool(getattr(d, "is_reward", False))
        is_legacy = (
            to_decimal(getattr(d, "subtotal", 0)) == ZERO_MONEY
            and to_decimal(getattr(d, "tax_amount", 0)) > ZERO_MONEY
        )
        if is_rew or is_legacy:
            total += to_decimal(getattr(d, "tax_amount", 0))
    return quantize_money(total)


def _reconcile_line_tax(items: List[dict], header_tax: Decimal) -> Decimal:
    """
    ⚡ PPN-001: Samakan jumlah pajak per baris dengan pajak tingkat nota.

    Pajak header dihitung dari total DPP (agar cocok dengan faktur pajak), tetapi
    pembulatan per baris bisa berbeda beberapa sen. Selisihnya ditempelkan pada
    baris dengan basis pajak terbesar supaya Σ tax_amount baris == tax header dan
    nota tetap konsisten saat diaudit. Mengembalikan nilai pajak header final.
    """
    def _line_sum() -> Decimal:
        return sum((to_decimal(it.get("tax_amount", 0)) for it in items), ZERO_MONEY)

    diff = quantize_money(to_decimal(header_tax) - _line_sum())
    if diff == ZERO_MONEY:
        return quantize_money(header_tax)

    candidates = [it for it in items if to_decimal(it.get("tax_base", 0)) > ZERO_MONEY]
    if not candidates:
        # Tidak ada baris kena pajak -> seluruh pajak baris dinolkan
        for it in items:
            it["tax_amount"] = ZERO_MONEY
        return ZERO_MONEY

    target = max(candidates, key=lambda it: to_decimal(it.get("tax_base", 0)))
    adjusted = quantize_money(to_decimal(target.get("tax_amount", 0)) + diff)
    target["tax_amount"] = adjusted if adjusted > ZERO_MONEY else ZERO_MONEY
    return quantize_money(_line_sum())


def calculate_cart_pricing_and_stock(
    db: Session,
    items: List[Any],
    store_id: int,
    customer_name: Optional[str] = "Umum",
    customer_id: Optional[int] = None
) -> dict:
    """
    Kalkulasi kanonis server-side untuk harga barang, diskon tier pelanggan, aturan promosi
    (stacking, floor price, BUY_X_GET_Y, diskon nota), serta inspeksi stok real-time (read-only snapshot).
    Digunakan bersama oleh endpoint dry-run preview (/checkout/preview) dan checkout final (/checkout).
    """
    if not items:
        raise HTTPException(status_code=400, detail="Keranjang belanja kosong!")

    promos_by_id, promos_by_product, cart_promos = _get_active_promotions_index(db)

    # Evaluasi Customer & Tier Member Discount
    customer_rec = None
    if customer_id:
        customer_rec = db.query(Customer).filter(Customer.id == customer_id, Customer.is_active == True).first()

    if not customer_rec:
        cust_name_query = (customer_name or "").strip()
        if cust_name_query and cust_name_query.lower() not in ("umum", "-", ""):
            customer_rec = db.query(Customer).filter(
                or_(
                    Customer.name == cust_name_query,
                    Customer.phone == cust_name_query,
                    Customer.code == cust_name_query
                ),
                Customer.is_active == True
            ).first()

    customer_tier = (customer_rec.tier.upper() if customer_rec and customer_rec.tier else "REGULAR")
    # ⚡ Member mendapat potongan harga; harga grosir bertingkat kini berlaku untuk semua konsumen.
    raw_member_disc = to_decimal(getattr(customer_rec, "discount_percent", 0) or 0) if customer_rec else ZERO_MONEY
    if raw_member_disc <= ZERO_MONEY:
        raw_member_disc = to_decimal(CUSTOMER_TIER_DISCOUNTS.get(customer_tier, 0.0))
    # 🛡️ Batasi diskon member maksimum 20% agar tidak menjadi celah kerugian.
    member_disc_pct = min(raw_member_disc, Decimal("20.0"))

    # POS-002: Batch fetch all cart items in a single query (Eliminate N+1 queries)
    prod_ids = list({item.product_id for item in items})
    products_list = db.query(Product).filter(Product.id.in_(prod_ids), Product.is_active == True).all()
    prod_map = {p.id: p for p in products_list}

    # Batch fetch stocks for all items in store_id (read-only snapshot)
    stock_records = db.query(ProductStock).filter(
        ProductStock.product_id.in_(prod_ids),
        ProductStock.warehouse_store_id == store_id
    ).all()
    rack_stock_map = {}
    store_total_stock_map = {}
    for s in stock_records:
        key = (s.product_id, s.rack_shelf_id)
        rack_stock_map[key] = s.stock_qty
        store_total_stock_map[s.product_id] = store_total_stock_map.get(s.product_id, 0) + s.stock_qty

    validated_items = []
    canonical_subtotal = ZERO_MONEY
    total_line_discounts = ZERO_MONEY
    stock_warnings = []

    # ⚡ AUDIT-M3 / K2: Validasi Ketat Keabsahan (Eligibility) Barang Hadiah (is_reward=True)
    # Server TIDAK BOLEH memercayai flag boolean dari klien tanpa verifikasi syarat promo BUY_X_GET_Y.
    reward_items = [it for it in items if getattr(it, "is_reward", False)]
    claimed_reward_promo_ids = set()
    if reward_items:
        # 1. Kumpulkan kuantitas item pemicu non-reward per produk dan per kategori
        trigger_qty_by_prod: Dict[int, Decimal] = {}
        trigger_qty_by_cat: Dict[int, Decimal] = {}
        for it in items:
            if not getattr(it, "is_reward", False):
                p_obj = prod_map.get(it.product_id)
                if p_obj and it.qty > 0:
                    trigger_qty_by_prod[it.product_id] = trigger_qty_by_prod.get(it.product_id, Decimal("0.000")) + to_decimal(it.qty)
                    if p_obj.category_id:
                        trigger_qty_by_cat[p_obj.category_id] = trigger_qty_by_cat.get(p_obj.category_id, Decimal("0.000")) + to_decimal(it.qty)

        # 2. Kelompokkan kuantitas & baris hadiah yang diklaim per promo_id
        claimed_reward_qty_by_promo: Dict[int, Decimal] = {}
        reward_items_by_promo: Dict[int, List[Any]] = {}
        for r_item in reward_items:
            prm_id = getattr(r_item, "reward_promo_id", None)
            if not prm_id:
                raise HTTPException(
                    status_code=400,
                    detail=f"Baris hadiah untuk produk ID #{r_item.product_id} wajib mencantumkan 'reward_promo_id' yang valid!"
                )
            claimed_reward_qty_by_promo[prm_id] = claimed_reward_qty_by_promo.get(prm_id, Decimal("0.000")) + to_decimal(r_item.qty)
            reward_items_by_promo.setdefault(prm_id, []).append(r_item)
        claimed_reward_promo_ids = set(claimed_reward_qty_by_promo.keys())

        # 3. Validasi setiap promo hadiah yang diklaim
        for prm_id, claimed_qty in claimed_reward_qty_by_promo.items():
            matching_prm = promos_by_id.get(prm_id)
            if not matching_prm:
                raise HTTPException(
                    status_code=400,
                    detail=f"Promo hadiah ID #{prm_id} tidak ditemukan atau sedang tidak aktif!"
                )
            if matching_prm.get("promo_type") != "BUY_X_GET_Y":
                raise HTTPException(
                    status_code=400,
                    detail=f"Promo '{matching_prm.get('name')}' (ID #{prm_id}) bukan bertipe BUY_X_GET_Y!"
                )

            # Validasi Target Tier Customer
            prm_tier = matching_prm.get("target_tier")
            if prm_tier and prm_tier != "ALL" and prm_tier.upper() != customer_tier:
                raise HTTPException(
                    status_code=400,
                    detail=f"Promo hadiah '{matching_prm.get('name')}' hanya berlaku untuk member tier {prm_tier} (Tier pelanggan saat ini: {customer_tier})!"
                )

            # Validasi kecocokan produk hadiah
            expected_reward_pid = matching_prm.get("reward_product_id") or matching_prm.get("product_id")
            for r_item in reward_items_by_promo[prm_id]:
                if r_item.product_id != expected_reward_pid:
                    raise HTTPException(
                        status_code=400,
                        detail=f"Produk ID #{r_item.product_id} bukan merupakan produk hadiah yang sah untuk promo '{matching_prm.get('name')}' (Produk hadiah seharusnya ID #{expected_reward_pid})!"
                    )

            # Hitung total kuantitas produk pemicu yang dibeli pada keranjang
            trigger_pid = matching_prm.get("product_id")
            trigger_cid = matching_prm.get("category_id")
            total_trigger_qty = Decimal("0.000")
            if trigger_pid:
                total_trigger_qty = trigger_qty_by_prod.get(trigger_pid, Decimal("0.000"))
            elif trigger_cid:
                total_trigger_qty = trigger_qty_by_cat.get(trigger_cid, Decimal("0.000"))

            min_q = to_decimal(matching_prm.get("min_purchase_qty", 1) or 1)
            reward_q = to_decimal(matching_prm.get("reward_qty", 1) or 1)

            if total_trigger_qty < min_q:
                raise HTTPException(
                    status_code=400,
                    detail=f"Syarat pembelian promo '{matching_prm.get('name')}' tidak terpenuhi (Minimal beli: {min_q}, saat ini di keranjang: {total_trigger_qty})!"
                )

            multiplier = int(total_trigger_qty // min_q)
            max_reward_qty = to_decimal(multiplier) * reward_q

            if claimed_qty > max_reward_qty:
                raise HTTPException(
                    status_code=400,
                    detail=f"Jumlah barang hadiah yang diklaim ({claimed_qty}) melebihi kuantitas maksimal yang berhak diterima ({max_reward_qty}) untuk promo '{matching_prm.get('name')}'!"
                )

    for item in items:
        prod = prod_map.get(item.product_id)
        if not prod:
            raise HTTPException(status_code=400, detail=f"Produk ID {item.product_id} tidak valid atau nonaktif!")

        qty_dec = to_decimal(item.qty).quantize(Decimal("0.001"))
        if qty_dec <= Decimal("0.000"):
            raise HTTPException(status_code=400, detail=f"Jumlah beli untuk '{prod.name}' harus lebih dari 0!")
        buy_price = to_decimal(prod.buy_price or 0.0)

        is_reward_item = bool(getattr(item, "is_reward", False))
        reward_prm_id = getattr(item, "reward_promo_id", None)

        # ⚡ GROSIR-001: Harga grosir bertingkat berlaku untuk SEMUA konsumen berdasarkan qty.
        sell_price = to_decimal(prod.sell_price)
        wholesale_tier_price, wholesale_tier_label = resolve_wholesale_tier_price(prod, qty_dec)
        # Harga tier yang tidak lebih murah dari harga normal diabaikan (salah konfigurasi Master Produk).
        if wholesale_tier_price >= sell_price:
            wholesale_tier_price, wholesale_tier_label = ZERO_MONEY, ""

        # 🛡️ Harga tier tidak boleh lebih rendah dari modal HPP.
        if wholesale_tier_price > ZERO_MONEY and buy_price > ZERO_MONEY:
            wholesale_tier_price = max(wholesale_tier_price, buy_price)
        if wholesale_tier_price >= sell_price:
            wholesale_tier_price, wholesale_tier_label = ZERO_MONEY, ""

        is_wholesale_item = wholesale_tier_price > ZERO_MONEY
        canonical_price = wholesale_tier_price if is_wholesale_item else sell_price
        line_gross = quantize_money(qty_dec * canonical_price)
        tier_savings = quantize_money(qty_dec * (sell_price - canonical_price)) if is_wholesale_item else ZERO_MONEY

        applied_promo_id = None
        if is_reward_item:
            # 🎁 Item Hadiah Promosi (BUY_X_GET_Y): 100% Gratis
            line_discount = line_gross
            matching_prm = promos_by_id.get(reward_prm_id)
            prm_title = matching_prm.get("name") if matching_prm else "Hadiah Promo"
            promo_tag = f"Gratis ({prm_title})"
            applied_promo_id = reward_prm_id
            is_wholesale_item = False
        else:
            # Evaluasi Diskon Promosi per Produk via index O(1) (urutan snapshot tetap terjaga)
            applicable_promos = []

            for prm in promos_by_product.get(prod.id, ()):
                # Cek kecocokan target tier (ALL atau sama dengan tier customer)
                if prm["target_tier"] and prm["target_tier"] != "ALL" and prm["target_tier"].upper() != customer_tier:
                    continue

                min_qty = prm["min_purchase_qty"]
                if qty_dec >= min_qty:
                    p_disc = ZERO_MONEY
                    p_disc_amount = prm["discount_amount"]
                    p_disc_pct = prm["discount_percent"]

                    if prm["promo_type"] == "BUY_X_GET_Y":
                        # BOGO memberikan hadiah barang gratis (100% discount pada baris hadiah is_reward=True),
                        # BUKAN diskon tunai pada barang utama. Jika belum/tidak diklaim, harga produk pemicu tetap normal.
                        p_disc = ZERO_MONEY
                    elif p_disc_amount > ZERO_MONEY:
                        p_disc = quantize_money(p_disc_amount * qty_dec)
                    elif p_disc_pct > ZERO_MONEY:
                        p_disc = quantize_money((p_disc_pct / Decimal("100.0")) * line_gross)

                    applicable_promos.append((prm, p_disc))

            # Evaluasi Stacking Policy & Diskon Member Tier
            member_discount = quantize_money((member_disc_pct / Decimal("100.0")) * line_gross) if member_disc_pct > ZERO_MONEY else ZERO_MONEY
            promo_line_disc = ZERO_MONEY
            promo_tag = ""

            if applicable_promos:
                top_prm, top_p_disc = max(applicable_promos, key=lambda x: x[1])
                prm_name = top_prm.get("name") or "Promo"
                has_bogo_reward = top_prm["id"] in claimed_reward_promo_ids
                if top_prm["is_stackable"]:
                    promo_line_disc = quantize_money(top_p_disc + member_discount)
                    promo_tag = f"{prm_name} + Member" if member_discount > ZERO_MONEY else f"{prm_name}"
                    if top_p_disc > ZERO_MONEY or has_bogo_reward:
                        applied_promo_id = top_prm["id"]
                else:
                    if top_p_disc >= member_discount and top_p_disc > ZERO_MONEY:
                        promo_line_disc = top_p_disc
                        promo_tag = f"{prm_name}"
                        applied_promo_id = top_prm["id"]
                    elif has_bogo_reward:
                        promo_line_disc = member_discount
                        promo_tag = f"{prm_name} + Member ({customer_tier})" if member_discount > ZERO_MONEY else f"{prm_name}"
                        applied_promo_id = top_prm["id"]
                    elif member_discount > ZERO_MONEY:
                        promo_line_disc = member_discount
                        promo_tag = f"Member ({customer_tier})"
                    else:
                        promo_line_disc = ZERO_MONEY
                        promo_tag = f"{prm_name}"

                if top_prm["floor_price_protection"] and promo_line_disc > ZERO_MONEY:
                    min_floor_total = quantize_money(qty_dec * buy_price)
                    max_allowable_discount = max(ZERO_MONEY, line_gross - min_floor_total)
                    promo_line_disc = min(promo_line_disc, max_allowable_discount)
            elif member_discount > ZERO_MONEY:
                promo_line_disc = member_discount
                promo_tag = f"Member ({customer_tier})"

            promo_line_disc = min(promo_line_disc, line_gross)

            line_discount = promo_line_disc
            if is_wholesale_item:
                # Harga grosir sudah menjadi harga dasar; diskon promo/member tetap dihitung di atasnya.
                suffix = promo_tag.strip()
                promo_tag = f"Grosir ({wholesale_tier_label})" + (f" + {suffix}" if suffix else "")

        # 🛡️ Global Floor Price Guard: Total diskon item tidak boleh membuat harga jual di bawah modal HPP (kecuali hadiah promo)
        if buy_price > ZERO_MONEY and not is_reward_item:
            max_line_disc = max(ZERO_MONEY, line_gross - quantize_money(qty_dec * buy_price))
            line_discount = min(line_discount, max_line_disc)

        line_discount = min(line_discount, line_gross)
        canonical_subtotal += line_gross
        total_line_discounts += line_discount

        shelf_id = getattr(item, "rack_shelf_id", None)
        # ⚡ RACK-001: Ketersediaan stok POS berbasis total stok cabang toko (store-level aggregate)
        current_avail = store_total_stock_map.get(prod.id, 0)

        avail_flt = float(current_avail)
        req_flt = float(item.qty)
        is_sufficient = (avail_flt >= req_flt)
        if not is_sufficient:
            stock_warnings.append({
                "product_id": prod.id,
                "product_name": prod.name,
                "barcode": prod.barcode,
                "unit": prod.unit,
                "requested_qty": req_flt,
                "available_stock": avail_flt,
                "deficit": max(0.0, req_flt - avail_flt)
            })

        validated_items.append({
            "product": prod,
            "product_id": prod.id,
            "rack_shelf_id": shelf_id,
            "has_explicit_rack": "rack_shelf_id" in getattr(item, "model_fields_set", getattr(item, "__fields_set__", set())),
            "qty": item.qty,
            "sell_price": canonical_price,
            "discount_amount": line_discount,
            "subtotal": line_gross - line_discount,
            "promo_tag": promo_tag,
            "available_stock": current_avail,
            "is_stock_sufficient": is_sufficient,
            "is_reward": is_reward_item,
            "reward_promo_id": reward_prm_id,
            "promotion_id": applied_promo_id,
            "is_wholesale": bool(is_wholesale_item),
            "tier_savings": float(tier_savings) if is_wholesale_item else 0.0,
            "normal_price": float(prod.sell_price),
            # ⚡ PPN-001 (FASE 2): data dasar untuk perhitungan pajak tahap kedua
            "is_taxable": bool(getattr(prod, "is_taxable", True)),
            "line_gross": line_gross,
            "line_discount": line_discount,
            "cart_discount_allocated": ZERO_MONEY
        })

    # Evaluasi Diskon Minimal Belanja Nota Keseluruhan (Hanya berlaku untuk item ritel non-grosir & non-hadiah)
    retail_canonical_subtotal = sum(
        (to_decimal(it["subtotal"]) for it in validated_items if not it.get("is_wholesale") and not it.get("is_reward")),
        ZERO_MONEY
    )
    cart_discount = ZERO_MONEY
    best_cart_promo_id = None
    if retail_canonical_subtotal > ZERO_MONEY and cart_promos:
        # 🛡️ Floor Price Guard untuk diskon nota: hitung total modal sekali di luar loop promo nota
        retail_total_cost = sum(
            (quantize_money(to_decimal(it["qty"]) * to_decimal(it["product"].buy_price or 0.0))
             for it in validated_items if not it.get("is_wholesale") and not it.get("is_reward")),
            ZERO_MONEY
        )
        max_cart_allowable = max(ZERO_MONEY, retail_canonical_subtotal - retail_total_cost)
        for prm in cart_promos:
            min_purch_amt = prm["min_purchase_amount"]
            if retail_canonical_subtotal >= min_purch_amt:
                if prm["target_tier"] and prm["target_tier"] != "ALL" and prm["target_tier"].upper() != customer_tier:
                    continue
                p_disc_pct = prm["discount_percent"]
                p_disc_amt = prm["discount_amount"]
                curr_disc = ZERO_MONEY
                if p_disc_pct > ZERO_MONEY:
                    curr_disc = quantize_money((p_disc_pct / Decimal("100.0")) * retail_canonical_subtotal)
                elif p_disc_amt > ZERO_MONEY:
                    curr_disc = p_disc_amt

                curr_disc = min(curr_disc, max_cart_allowable)

                if curr_disc > cart_discount:
                    cart_discount = curr_disc
                    best_cart_promo_id = prm["id"]
    if cart_discount > ZERO_MONEY and best_cart_promo_id is not None:
        for it in validated_items:
            if not it.get("is_wholesale") and not it.get("is_reward") and not it.get("promotion_id"):
                it["promotion_id"] = best_cart_promo_id

    total_discount = min(total_line_discounts + cart_discount, canonical_subtotal)

    # ⚡ PPN-001 (FASE 2): Perhitungan pajak TAHAP KEDUA.
    #
    # Basis pajak wajib dihitung setelah SELURUH diskon diketahui, termasuk
    # diskon tingkat nota, karena DPP adalah harga yang benar-benar dibayar.
    # Saat PPN_RATE = 0 (default), blok di bawah tidak mengubah satu angka pun —
    # seluruh perilaku sebelum Fase 2 dipertahankan persis.
    ppn_rate = to_decimal(getattr(settings, "PPN_RATE", 0.0) or 0.0)
    ppn_active = ppn_rate > ZERO_MONEY

    if cart_discount > ZERO_MONEY:
        # Diskon nota dialokasikan pro-rata ke baris ritel yang memenuhi syarat (berlaku baik PPN aktif maupun 0%)
        eligible_items = [it for it in validated_items if not it.get("is_wholesale") and not it.get("is_reward")]
        if eligible_items:
            allocations = _allocate_proportional(
                cart_discount, [to_decimal(it["subtotal"]) for it in eligible_items]
            )
            for it, alloc in zip(eligible_items, allocations):
                it["cart_discount_allocated"] = alloc
                it["discount_amount"] = quantize_money(to_decimal(it["discount_amount"]) + alloc)
                it["subtotal"] = quantize_money(to_decimal(it["subtotal"]) - alloc)

    dpp_total = ZERO_MONEY
    tax_on_rewards = ZERO_MONEY
    price_includes_tax = bool(getattr(settings, "PRICE_INCLUDES_TAX", False))

    for it in validated_items:
        if not ppn_active:
            # PPN nonaktif => tidak ada satu pun angka pajak yang dicatat,
            # sehingga database tetap bersih (tax_base/tax_amount = 0).
            it["tax_rate"] = ZERO_MONEY
            it["tax_base"] = ZERO_MONEY
            it["tax_amount"] = ZERO_MONEY
            continue

        it["tax_rate"] = ppn_rate
        if not it["is_taxable"]:
            base = ZERO_MONEY
            tax_amt = ZERO_MONEY
        elif it.get("is_reward"):
            # Barang hadiah = pemberian cuma-cuma: PPN terutang atas NILAI PASAR
            # barang (bruto baris), bukan atas nilai setelah diskon 100%.
            gross_val = to_decimal(it["line_gross"])
            if price_includes_tax:
                divisor = Decimal("1.0") + ppn_rate / Decimal("100.0")
                base = quantize_money(gross_val / divisor)
                tax_amt = quantize_money(gross_val - base)
            else:
                base = gross_val
                tax_amt = quantize_money(base * ppn_rate / Decimal("100.0"))
            tax_on_rewards += tax_amt
        else:
            gross_val = to_decimal(it["subtotal"])
            if price_includes_tax:
                # Mode Ritel Modern (Harga Inklusif PPN):
                # Harga katalog/rak sudah mencakup PPN. Basis pengenaan pajak (DPP)
                # dan PPN diekstrak langsung: DPP = Harga / (1 + PPN_RATE/100).
                divisor = Decimal("1.0") + ppn_rate / Decimal("100.0")
                base = quantize_money(gross_val / divisor)
                tax_amt = quantize_money(gross_val - base)
            else:
                base = to_decimal(it["subtotal"])
                tax_amt = quantize_money(base * ppn_rate / Decimal("100.0"))

        it["tax_base"] = quantize_money(base)
        it["tax_amount"] = quantize_money(tax_amt)
        dpp_total += to_decimal(it["tax_base"])

    dpp_total = quantize_money(dpp_total)
    gross_dpp_total = ZERO_MONEY
    if ppn_active:
        for it in validated_items:
            if not it["is_taxable"]:
                continue
            g_val = to_decimal(it["line_gross"])
            if price_includes_tax:
                divisor = Decimal("1.0") + ppn_rate / Decimal("100.0")
                g_base = quantize_money(g_val / divisor)
            else:
                g_base = g_val
            gross_dpp_total += g_base

        if price_includes_tax:
            tax_total = quantize_money(sum(to_decimal(it["tax_amount"]) for it in validated_items))
        else:
            tax_total = _reconcile_line_tax(
                validated_items, quantize_money(dpp_total * ppn_rate / Decimal("100.0"))
            )
    else:
        tax_total = ZERO_MONEY

    gross_dpp_total = quantize_money(gross_dpp_total)

    if price_includes_tax:
        grand_total = max(ZERO_MONEY, canonical_subtotal - total_discount + tax_on_rewards)
    else:
        grand_total = max(ZERO_MONEY, canonical_subtotal - total_discount + tax_total)

    return {
        "canonical_subtotal": canonical_subtotal,
        "total_discount": total_discount,
        "cart_discount": cart_discount,
        "dpp": dpp_total,
        "gross_dpp": gross_dpp_total,
        "tax": tax_total,
        "tax_on_rewards": quantize_money(tax_on_rewards),
        "tax_rate": ppn_rate,
        "price_includes_tax": price_includes_tax,
        "grand_total": grand_total,
        "validated_items": validated_items,
        "stock_warnings": stock_warnings,
        "customer": {
            "id": customer_rec.id if customer_rec else None,
            "name": customer_rec.name if customer_rec else (customer_name or "Umum"),
            "tier": customer_tier,
            "discount_percent": member_disc_pct
        }
    }


@router.post("/checkout/preview")
def pos_checkout_preview(
    payload: POSCartPreviewSchema,
    current_user: User = Depends(require_permission("pos")),
    db: Session = Depends(get_db)
):
    """
    Dry-run preview kalkulasi total tagihan, diskon promosi kanonis, dan status stok real-time
    tanpa melakukan lock database atau commit transaksi.
    """
    if not payload.items:
        raise HTTPException(status_code=400, detail="Keranjang belanja kosong!")

    scoped_store_id = resolve_scoped_store_id(
        current_user,
        payload.store_id,
        "Akses ditolak: Anda hanya dapat melihat pratinjau stok cabang Anda sendiri.",
    ) or payload.store_id

    result = calculate_cart_pricing_and_stock(
        db=db,
        items=payload.items,
        store_id=scoped_store_id,
        customer_name=payload.customer_name,
        customer_id=payload.customer_id
    )

    items_output = []
    for item in result["validated_items"]:
        prod = item["product"]
        items_output.append({
            "product_id": item["product_id"],
            "name": prod.name,
            "barcode": prod.barcode,
            "unit": prod.unit,
            "rack_shelf_id": item["rack_shelf_id"],
            "qty": item["qty"],
            "sell_price": float(item["sell_price"]),
            "discount_amount": float(item["discount_amount"]),
            "subtotal": float(item["subtotal"]),
            "promo_tag": item.get("promo_tag", ""),
            "available_stock": item.get("available_stock", 0),
            "is_stock_sufficient": item.get("is_stock_sufficient", True),
            "is_reward": bool(item.get("is_reward", False)),
            "reward_promo_id": item.get("reward_promo_id"),
            "is_wholesale": bool(item.get("is_wholesale", False)),
            "normal_price": float(prod.sell_price) if prod and prod.sell_price else float(item["sell_price"]),
            "is_taxable": bool(item.get("is_taxable", False)),
            "tax_rate": float(item.get("tax_rate", 0) or 0),
            "tax_base": float(item.get("tax_base", 0) or 0),
            "tax_amount": float(item.get("tax_amount", 0) or 0)
        })

    return {
        "subtotal": result["canonical_subtotal"],
        "total_discount": result["total_discount"],
        "cart_discount": result["cart_discount"],
        "dpp": result["dpp"],
        "tax": result["tax"],
        "tax_on_rewards": result["tax_on_rewards"],
        "tax_rate": result["tax_rate"],
        "grand_total": result["grand_total"],
        "items": items_output,
        "stock_warnings": result["stock_warnings"],
        "customer": result["customer"]
    }


@router.post("/qris/generate")
def generate_pos_qris(
    payload: POSQRISGenerateSchema,
    current_user: User = Depends(require_permission("pos")),
    db: Session = Depends(get_db)
):
    """Menghasilkan string QRIS dinamis untuk pembayaran digital POS kasir."""
    from app.services.payment_gateway_adapter import get_payment_gateway_adapter
    adapter = get_payment_gateway_adapter()
    order_id = payload.order_id or f"TRX-{uuid.uuid4().hex[:10].upper()}"
    target_store_id = resolve_scoped_store_id(
        current_user,
        payload.store_id,
        "Akses ditolak: Anda tidak berhak membuat QRIS menggunakan profil cabang lain.",
    )
    store_rec = None
    if target_store_id:
        store_rec = db.query(WarehouseStore).filter(WarehouseStore.id == target_store_id).first()
    elif getattr(current_user, "store", None):
        store_rec = current_user.store

    store_name = (store_rec.name if store_rec and store_rec.name else "TOKOKU")
    static_qris = getattr(store_rec, "qris_static_payload", None) if store_rec else None
    return adapter.generate_qris(
        order_id=order_id,
        amount=to_decimal(payload.amount),
        customer_name=payload.customer_name or "",
        store_name=store_name,
        static_qris=static_qris,
    )


@router.get("/qris/status/{order_id}")
def check_pos_qris_status(
    order_id: str,
    current_user: User = Depends(require_permission("pos"))
):
    """Mengecek status pembayaran QRIS transaksi (PENDING, PAID, EXPIRED)."""
    from app.services.payment_gateway_adapter import get_payment_gateway_adapter
    adapter = get_payment_gateway_adapter()
    return adapter.check_status(order_id)


@router.post("/qris/simulate/{order_id}")
def simulate_pos_qris_pay(
    order_id: str,
    current_user: User = Depends(require_permission("pos"))
):
    """Simulasi pembayaran QRIS sukses (khusus mode development/testing DEBUG=True)."""
    if not getattr(settings, "DEBUG", False):
        raise HTTPException(
            status_code=403,
            detail="Simulasi pembayaran QRIS dinonaktifkan di mode produksi."
        )
    from app.services.payment_gateway_adapter import get_payment_gateway_adapter
    adapter = get_payment_gateway_adapter()
    success = adapter.simulate_payment(order_id)
    if not success:
        raise HTTPException(status_code=404, detail="Order ID QRIS tidak ditemukan.")
    return {"order_id": order_id, "status": "PAID", "message": "Simulasi pembayaran QRIS berhasil."}


@router.post("/checkout")
def pos_checkout(
    payload: POSCheckoutSchema,
    current_user: User = Depends(require_permission("pos")),
    db: Session = Depends(get_db)
):
    import uuid
    import time
    from sqlalchemy.exc import OperationalError, IntegrityError

    # 1. Validasi Format Idempotency Key (UUID v4) jika disediakan
    if payload.idempotency_key:
        try:
            uuid.UUID(str(payload.idempotency_key))
        except (ValueError, AttributeError):
            raise HTTPException(
                status_code=400,
                detail="Format Idempotency-Key tidak valid. Harus berupa format UUID (misal: '123e4567-e89b-12d3-a456-426614174000')."
            )

        # Pre-check existing idempotency di database
        existing_trx = db.query(Transaction).filter(Transaction.idempotency_key == payload.idempotency_key).first()
        if existing_trx:
            enforce_store_access(current_user, existing_trx.store_id)
            expected_cust = (payload.customer_name or "").strip() or "Umum"
            actual_cust = (existing_trx.customer_name or "").strip() or "Umum"

            # ⚡ CONC-004: Bandingkan signature isi keranjang belanja [(product_id, qty), ...]
            existing_items_canonical = sorted(
                [(d.product_id, round(float(d.qty), 3)) for d in existing_trx.details],
                key=lambda x: (x[0], x[1])
            )
            payload_items_canonical = sorted(
                [(it.product_id, round(float(it.qty), 3)) for it in (payload.items or [])],
                key=lambda x: (x[0], x[1])
            )

            p_method_existing = existing_trx.payment_method.value if hasattr(existing_trx.payment_method, "value") else str(existing_trx.payment_method)
            p_method_payload = payload.payment_method.value if hasattr(payload.payment_method, "value") else str(payload.payment_method)

            if (
                existing_trx.store_id != payload.store_id
                or actual_cust.lower() != expected_cust.lower()
                or p_method_existing != p_method_payload
                or existing_items_canonical != payload_items_canonical
            ):
                raise HTTPException(
                    status_code=409,
                    detail=(
                        "Idempotency key telah digunakan pada transaksi lain dengan parameter, "
                        "metode pembayaran, atau isi keranjang belanja yang berbeda! "
                        "Harap gunakan Idempotency-Key baru untuk transaksi yang berbeda."
                    )
                )

            # Return receipt transaksi pemenang eksisting
            detail_records = []
            for d in existing_trx.details:
                detail_records.append({
                    "name": d.product.name if d.product else "-",
                    "barcode": d.product.barcode if (d.product and d.product.barcode) else "-",
                    "unit": d.product.unit if (d.product and d.product.unit) else "PCS",
                    "qty": d.qty,
                    "sell_price": float(d.sell_price),
                    "discount": float(d.discount_amount),
                    "discount_amount": float(d.discount_amount),
                    "tax_amount": float(d.tax_amount or 0.0),
                    "tax_base": float(d.tax_base or 0.0),
                    "tax_rate": float(d.tax_rate or 0.0),
                    "is_taxable": bool(d.is_taxable),
                    "subtotal": float(d.subtotal)
                })

            existing_splits = [
                {
                    "payment_method": sp.payment_method.value if hasattr(sp.payment_method, "value") else str(sp.payment_method),
                    "amount": float(sp.amount or 0.0),
                    "pay_amount": float(sp.pay_amount or 0.0),
                    "reference_no": sp.reference_no
                }
                for sp in getattr(existing_trx, "payments", []) or []
            ]
            existing_cust = existing_trx.customer
            existing_pts_bal = int(existing_cust.points_balance or 0) if existing_cust else 0
            existing_pts_redeemed = int(getattr(existing_trx, "points_redeemed", 0) or 0)
            if getattr(existing_trx, "points_earned", None) is not None and (int(existing_trx.points_earned or 0) > 0 or existing_pts_redeemed > 0 or existing_trx.payment_method == PaymentMethodEnum.POINT):
                existing_pts_earned = int(existing_trx.points_earned or 0)
            elif existing_cust:
                pt_paid = extract_transaction_point_paid(existing_trx)
                eligible_amt = max(ZERO_MONEY, to_decimal(existing_trx.grand_total or 0) - pt_paid)
                existing_ratio = max(100.0, float(getattr(existing_cust, "spend_per_point", 1000.0) or 1000.0))
                existing_pts_earned = calculate_loyalty_points(eligible_amt, existing_ratio)
            else:
                existing_pts_earned = 0

            return {
                "message": "Transaksi sebelumnya telah berhasil diselesaikan (Idempotent response)",
                "receipt": {
                    "transaction_no": existing_trx.transaction_no,
                    "created_at": existing_trx.created_at.strftime("%Y-%m-%d %H:%M:%S"),
                    "cashier_name": existing_trx.user.full_name if existing_trx.user else "-",
                    "register_no": existing_trx.shift.register_no if existing_trx.shift else "-",
                    "store_name": existing_trx.store.name if existing_trx.store else "TOKOKU Store",
                    "store_address": existing_trx.store.address if existing_trx.store else None,
                    "store_phone": existing_trx.store.phone if existing_trx.store else None,
                    "customer_name": existing_trx.customer_name,
                    "customer_id": existing_trx.customer_id,
                    "points_earned": existing_pts_earned,
                    "points_redeemed": existing_pts_redeemed,
                    "points_balance": existing_pts_bal,
                    "items": detail_records,
                    "subtotal": float(existing_trx.subtotal),
                    "discount_promo": float(existing_trx.discount_promo),
                    "dpp": float(existing_trx.dpp or 0.0),
                    "tax": float(existing_trx.tax or 0.0),
                    "tax_on_rewards": float(_tax_on_rewards_from_details(existing_trx.details)),
                    "grand_total": float(existing_trx.grand_total),
                    "price_includes_tax": bool(getattr(settings, "PRICE_INCLUDES_TAX", False)),
                    "payment_method": existing_trx.payment_method.value,
                    "pay_amount": float(existing_trx.pay_amount),
                    "change_amount": float(existing_trx.change_amount),
                    "reference_no": existing_trx.reference_no,
                    "split_payments": existing_splits,
                    "is_idempotent_replay": True
                }
            }

    if not payload.items:
        raise HTTPException(status_code=400, detail="Keranjang belanja kosong!")

    early_has_point = (payload.payment_method == PaymentMethodEnum.POINT) or any(
        sp.payment_method == PaymentMethodEnum.POINT and float(sp.amount or 0) > 0
        for sp in (payload.split_payments or [])
    )
    if early_has_point:
        if (db.bind.dialect.name == "sqlite") if db.bind else False:
            raise HTTPException(
                status_code=400,
                detail="Pembayaran menggunakan Poin Member hanya dapat dilakukan saat mode ONLINE (terhubung ke server pusat) untuk mencegah selisih saldo poin!"
            )
        cust_name_pre = (payload.customer_name or "").strip().lower()
        if not getattr(payload, "customer_id", None) and cust_name_pre in ("", "umum", "-"):
            raise HTTPException(
                status_code=400,
                detail="Pembayaran menggunakan Poin Member wajib memilih pelanggan / member terdaftar terlebih dahulu!"
            )

    enforce_store_access(
        current_user,
        payload.store_id,
        detail=f"Transaksi ditolak: Akun Anda ditugaskan di cabang #{current_user.warehouse_store_id}, bukan cabang #{payload.store_id}!",
    )
    # ⚡ SERVER-SIDE CANONICAL PRICING & PROMOTION CALCULATION (PRICE SECURITY & STACKING POLICY)
    pricing_result = calculate_cart_pricing_and_stock(
        db=db,
        items=payload.items,
        store_id=payload.store_id,
        customer_name=payload.customer_name,
        customer_id=payload.customer_id
    )
    validated_items = pricing_result["validated_items"]
    if not getattr(payload, "confirm_high_qty", False):
        qty_by_pid: Dict[int, Decimal] = {}
        name_by_pid: Dict[int, str] = {}
        for it in validated_items:
            if it.get("is_reward"):
                continue
            pid = it["product_id"]
            qty_by_pid[pid] = qty_by_pid.get(pid, Decimal("0.000")) + to_decimal(it["qty"])
            if pid not in name_by_pid:
                prod_obj = it.get("product")
                name_by_pid[pid] = prod_obj.name if prod_obj else f"Produk #{pid}"
        limit_dec = Decimal(POS_QTY_CONFIRM_THRESHOLD)
        for pid, total_qty in qty_by_pid.items():
            if total_qty > limit_dec:
                qty_disp = format_qty(total_qty)
                raise HTTPException(
                    status_code=400,
                    detail=(
                        f"Kuantitas '{name_by_pid[pid]}' ({qty_disp}) melebihi batas wajar "
                        f"({POS_QTY_CONFIRM_THRESHOLD}). Mohon konfirmasi ulang sebelum melanjutkan pembayaran."
                    ),
                )
    canonical_subtotal = pricing_result["canonical_subtotal"]
    total_discount = pricing_result["total_discount"]
    grand_total = pricing_result["grand_total"]
    tax_total = pricing_result["tax"]
    dpp_total = pricing_result["dpp"]
    gross_dpp_total = pricing_result.get("gross_dpp", ZERO_MONEY)
    tax_on_rewards_total = pricing_result.get("tax_on_rewards", ZERO_MONEY)

    pay_amount_dec = to_decimal(payload.pay_amount)
    normalized_split_legs = []
    point_paid_dec = ZERO_MONEY

    if payload.payment_method == PaymentMethodEnum.TRANSFER:
        raise HTTPException(
            status_code=400,
            detail="Metode TRANSFER hanya digunakan untuk pelunasan AP/AR; gunakan CASH, QRIS, DEBIT, CREDIT, POINT, atau SPLIT di kasir POS."
        )

    # ⚡ GEMINI.md Bab 5.3: Transaksi kredit (tempo) atau Split Bill dengan porsi kredit WAJIB memilih pelanggan terdaftar
    has_credit_component = (payload.payment_method == PaymentMethodEnum.CREDIT) or any(
        sp.payment_method == PaymentMethodEnum.CREDIT for sp in (payload.split_payments or [])
    )
    if has_credit_component and not getattr(payload, "customer_id", None):
        raise HTTPException(
            status_code=400,
            detail="Transaksi kredit (tempo) atau Split Bill dengan komponen piutang WAJIB memilih pelanggan terdaftar!"
        )

    if payload.payment_method == PaymentMethodEnum.SPLIT or (payload.split_payments and len(payload.split_payments) > 0):
        raw_splits = payload.split_payments or []
        if not raw_splits:
            raise HTTPException(
                status_code=400,
                detail="Pembayaran SPLIT BILL wajib menyertakan rincian split_payments minimal 1 metode pembayaran!"
            )

        total_split_tendered = ZERO_MONEY
        cash_tendered = ZERO_MONEY
        noncash_tendered = ZERO_MONEY

        for sp in raw_splits:
            sp_meth = sp.payment_method
            if sp_meth == PaymentMethodEnum.SPLIT:
                raise HTTPException(status_code=400, detail="Item di dalam split_payments tidak boleh bertipe SPLIT!")
            if sp_meth == PaymentMethodEnum.TRANSFER:
                raise HTTPException(
                    status_code=400,
                    detail="Metode TRANSFER tidak diizinkan pada Split Bill kasir POS; gunakan CASH, QRIS, DEBIT, CREDIT, atau POINT."
                )
            sp_amt = quantize_money(to_decimal(sp.amount))
            if sp_amt <= ZERO_MONEY:
                continue
            if sp_meth == PaymentMethodEnum.POINT:
                if sp_amt != sp_amt.to_integral_value():
                    raise HTTPException(
                        status_code=400,
                        detail="Pembayaran menggunakan Poin Member pada Split Bill harus kelipatan Rp 1 bulat (1 poin = Rp 1)!"
                    )
                point_paid_dec += sp_amt
            total_split_tendered += sp_amt
            if sp_meth == PaymentMethodEnum.CASH:
                cash_tendered += sp_amt
            else:
                noncash_tendered += sp_amt
            normalized_split_legs.append({
                "payment_method": sp_meth,
                "pay_amount": sp_amt,
                "amount": sp_amt,
                "reference_no": (sp.reference_no or "").strip() or None
            })

        if not normalized_split_legs:
            raise HTTPException(status_code=400, detail="Nominal rincian Split Bill tidak valid!")

        if noncash_tendered > grand_total:
            raise HTTPException(
                status_code=400,
                detail=f"Porsi non-tunai/kredit/poin pada Split Bill (Rp {noncash_tendered:,.0f}) tidak boleh melebihi total tagihan (Rp {grand_total:,.0f})!"
            )

        needed_cash = max(ZERO_MONEY, grand_total - noncash_tendered)
        if cash_tendered < needed_cash:
            raise HTTPException(
                status_code=400,
                detail=f"Porsi tunai pada Split Bill kurang! Dibutuhkan: Rp {needed_cash:,.0f}, Diberikan: Rp {cash_tendered:,.0f}"
            )

        if total_split_tendered < grand_total:
            raise HTTPException(
                status_code=400,
                detail=f"Total pembayaran Split Bill kurang! Tagihan: Rp {grand_total:,.0f}, Total Split: Rp {total_split_tendered:,.0f}"
            )

        change_amount = quantize_money(total_split_tendered - grand_total)
        pay_amount_dec = total_split_tendered

        # Kurangi change_amount dari porsi CASH agar total net amount == grand_total
        rem_change = change_amount
        for leg in normalized_split_legs:
            if leg["payment_method"] == PaymentMethodEnum.CASH and rem_change > ZERO_MONEY:
                deduct = min(leg["amount"], rem_change)
                leg["amount"] = quantize_money(leg["amount"] - deduct)
                rem_change = quantize_money(rem_change - deduct)

    elif payload.payment_method == PaymentMethodEnum.CASH:
        if pay_amount_dec < grand_total:
            raise HTTPException(
                status_code=400,
                detail=f"Nominal pembayaran kurang! Total: Rp {grand_total:,.0f}, Dibayar: Rp {pay_amount_dec:,.0f}"
            )
        change_amount = quantize_money(pay_amount_dec - grand_total)
    elif payload.payment_method == PaymentMethodEnum.POINT:
        point_paid_dec = quantize_money(grand_total)
        if point_paid_dec != point_paid_dec.to_integral_value():
            raise HTTPException(
                status_code=400,
                detail="Pembayaran penuh dengan Poin Member membutuhkan total tagihan bulat (1 poin = Rp 1). Gunakan Split Bill untuk selisih pecahan!"
            )
        pay_amount_dec = point_paid_dec
        change_amount = ZERO_MONEY
    else:
        pay_amount_dec = grand_total
        change_amount = ZERO_MONEY

    has_point_component = (payload.payment_method == PaymentMethodEnum.POINT) or (point_paid_dec > ZERO_MONEY)

    # ⚡ UNIT-OF-WORK WITH BOUNDED RETRY FOR TRANSIENT DEADLOCK (1213) & LOCK TIMEOUT (1205)
    max_retries = 3
    for attempt in range(max_retries):
        try:
            # Validasi & Lock Shift Aktif (eager load store to eliminate post-commit reload query)
            shift = db.query(ShiftLog).options(joinedload(ShiftLog.store)).filter(
                ShiftLog.id == payload.shift_id,
                ShiftLog.status == ShiftStatusEnum.OPEN
            ).with_for_update().first()

            if not shift:
                db.rollback()
                raise HTTPException(status_code=400, detail="Transaksi ditolak: Sesi shift kasir ini tidak aktif atau sudah ditutup!")

            # 🛡️ Validasi Keterikatan Shift & Toko (SSOT: ShiftLog)
            if shift.store_id != payload.store_id:
                db.rollback()
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Transaksi ditolak: Cabang toko pada sesi shift kasir (Store #{shift.store_id}) tidak cocok dengan cabang transaksi (Store #{payload.store_id})!"
                )

            # Shift ownership & penugasan cabang kasir: kasir reguler hanya boleh bertransaksi di sesi shift miliknya dan cabang penugasannya
            user_role = (current_user.role.name if current_user.role else "Cashier").lower()
            if user_role != "admin" and not has_permission(current_user, "*"):
                try:
                    enforce_store_access(
                        current_user,
                        shift.store_id,
                        detail=f"Transaksi ditolak: Akun Anda ditugaskan di cabang #{current_user.warehouse_store_id}, bukan cabang shift #{shift.store_id}!"
                    )
                except HTTPException:
                    db.rollback()
                    raise
            if user_role not in ("admin", "supervisor"):
                if shift.user_id != current_user.id:
                    db.rollback()
                    raise HTTPException(
                        status_code=status.HTTP_403_FORBIDDEN,
                        detail="Transaksi ditolak: Sesi shift kasir ini bukan milik akun kasir yang sedang login!"
                    )

            canonical_store_id = shift.store_id

            # 🛡️ Temuan Kritis 2: Tolak checkout jika cabang toko nonaktif
            if shift.store and not shift.store.is_active:
                db.rollback()
                raise HTTPException(
                    status_code=400,
                    detail=f"Transaksi ditolak: Cabang '{shift.store.name}' sedang nonaktif (tutup)!"
                )

            today_dt = today_wib()
            if shift.start_time and shift.start_time.date() != today_dt:
                db.rollback()
                raise HTTPException(
                    status_code=400,
                    detail=(
                        f"Transaksi ditolak: Sesi shift ini dibuka pada {shift.start_time.date()}, "
                        f"bukan hari ini ({today_dt}). Untuk menjaga akurasi laporan kas, rekonsiliasi kas laci, "
                        f"dan Tutup Hari (EOD), shift lintas tanggal tidak dapat digunakan lagi. "
                        f"Silakan tutup shift ini terlebih dahulu [F7], lalu buka shift baru."
                    )
                )

            # Generate Nomor Transaksi Unik dengan random salt anti-kolisi
            trx_no = f"TRX-{now_wib().strftime('%Y%m%d%H%M%S')}-{canonical_store_id}-{current_user.id}-{int(time.time()*1000)%1000:03d}-{uuid.uuid4().hex[:4].upper()}"

            # Resolusi data Member / Customer terdaftar
            cust_id = getattr(payload, "customer_id", None)
            cust_obj = None
            canonical_customer_name = (payload.customer_name or "").strip() or "Umum"

            if cust_id:
                cust_obj = db.query(Customer).filter(Customer.id == cust_id).with_for_update().first()
                if cust_obj:
                    canonical_customer_name = cust_obj.name
            elif canonical_customer_name and canonical_customer_name.lower() not in ("umum", "-", ""):
                cust_lookup = db.query(Customer).filter(
                    or_(
                        Customer.name == canonical_customer_name,
                        Customer.phone == canonical_customer_name,
                        Customer.code == canonical_customer_name
                    ),
                    Customer.is_active == True
                ).with_for_update().first()
                if cust_lookup:
                    cust_obj = cust_lookup
                    cust_id = cust_lookup.id
                    canonical_customer_name = cust_lookup.name

            if has_credit_component and not cust_obj:
                db.rollback()
                raise HTTPException(
                    status_code=400,
                    detail="Pelanggan terdaftar untuk transaksi kredit (tempo) tidak ditemukan atau tidak aktif!"
                )

            is_sqlite = (db.bind.dialect.name == "sqlite") if db.bind else False
            if has_point_component:
                if is_sqlite:
                    db.rollback()
                    raise HTTPException(
                        status_code=400,
                        detail="Pembayaran menggunakan Poin Member ditolak pada mode offline!"
                    )
                if not cust_obj or not cust_obj.is_active:
                    db.rollback()
                    raise HTTPException(
                        status_code=400,
                        detail="Pelanggan / member terdaftar untuk penukaran Poin tidak ditemukan atau tidak aktif!"
                    )
                points_to_redeem = int(point_paid_dec)
                curr_pts_bal = int(cust_obj.points_balance or 0)
                if points_to_redeem > curr_pts_bal:
                    db.rollback()
                    raise HTTPException(
                        status_code=400,
                        detail=f"Saldo poin member tidak mencukupi! Tersedia: {curr_pts_bal:,} poin, Dibutuhkan: {points_to_redeem:,} poin."
                    )
            else:
                points_to_redeem = 0

            # Cegah transaksi POS masuk ke bulan yang sudah ditutup buku (EOM LOCKED)
            from app.services.journal_service import is_period_locked
            _trx_today = today_wib()
            if is_period_locked(db, canonical_store_id, _trx_today.year, _trx_today.month):
                db.rollback()
                raise HTTPException(
                    status_code=400,
                    detail=f"Periode {_trx_today.year}-{_trx_today.month:02d} sudah ditutup buku (EOM LOCKED). Tidak dapat memproses checkout POS."
                )

            transaction = Transaction(
                transaction_no=trx_no,
                idempotency_key=payload.idempotency_key,
                shift_id=payload.shift_id,
                store_id=canonical_store_id,
                user_id=current_user.id,
                customer_id=cust_id,
                customer_name=canonical_customer_name,
                subtotal=canonical_subtotal,
                discount_promo=total_discount,
                tax=tax_total,
                dpp=dpp_total,
                grand_total=grand_total,
                payment_method=PaymentMethodEnum.SPLIT if normalized_split_legs else payload.payment_method,
                pay_amount=pay_amount_dec,
                change_amount=change_amount,
                points_redeemed=points_to_redeem,
                status="COMPLETED",
                reference_no=payload.reference_no,
                is_synced=not is_sqlite
            )

            db.add(transaction)
            db.flush()

            # ⚡ DETERMINISTIC MULTI-RESOURCE LOCK ORDERING
            # Sort items canonically by (store_id, product_id, is_reward)
            sorted_items = sorted(
                validated_items,
                key=lambda x: (canonical_store_id, x["product_id"], bool(x.get("is_reward", False)))
            )

            # ⚡ CONC-LOCK-ORDER + RACK-001: Batch-lock ProductStock SEBELUM ProductAvgCost
            # dalam urutan kanonik product_id ASC agar identik di POS, BPB, dan Retur (anti AB-BA deadlock).
            sorted_pids = sorted({it["product_id"] for it in sorted_items})
            stocks_by_pid: Dict[int, List[ProductStock]] = {}
            for i in range(0, len(sorted_pids), 500):
                for s in db.query(ProductStock).filter(
                    ProductStock.warehouse_store_id == canonical_store_id,
                    ProductStock.product_id.in_(sorted_pids[i:i + 500]),
                ).order_by(ProductStock.product_id.asc(), ProductStock.id.asc()).with_for_update().all():
                    stocks_by_pid.setdefault(s.product_id, []).append(s)

            pac_cache = prefetch_avg_costs(
                db=db,
                store_id=canonical_store_id,
                product_ids=sorted_pids,
                for_update=True,
                products_map={it["product_id"]: it["product"] for it in sorted_items},
                stock_totals={
                    pid: sum((to_decimal(s.stock_qty) for s in rows), Decimal("0.000"))
                    for pid, rows in stocks_by_pid.items()
                },
            )

            detail_records = []
            for item_idx, item in enumerate(sorted_items, 1):
                prod = item["product"]
                store_stocks = stocks_by_pid.get(item["product_id"], [])

                total_store_avail = sum(s.stock_qty for s in store_stocks) if store_stocks else Decimal("0.000")
                item_qty_dec = to_decimal(item["qty"])
                if total_store_avail < item_qty_dec:
                    db.rollback()
                    raise HTTPException(
                        status_code=400,
                        detail=f"Stok tidak mencukupi untuk '{prod.name}' ({prod.barcode})! "
                               f"Tersedia di toko: {total_store_avail} {prod.unit}, diminta: {item['qty']} {prod.unit}."
                    )

                # ⚡ HPP-001: Ambil snapshot biaya pokok rata-rata bergerak (Moving Average)
                item_unit_cost = relieve_cost(
                    db=db,
                    store_id=canonical_store_id,
                    product_id=item["product_id"],
                    qty=item["qty"],
                    pac_cache=pac_cache,
                )
                item_line_cost = quantize_money(to_decimal(item["qty"]) * item_unit_cost)

                # Prioritaskan alokasi stok:
                # 1. Rak yang diminta secara eksplisit (jika ada dan memiliki stok)
                # 2. Rak Display toko yang memiliki stok > 0 (tempat barang dipajang di toko fisik)
                # 3. Gudang toko yang memiliki stok > 0 (buffer stock di gudang belakang)
                # 4. Sisa baris lainnya
                req_rack = item.get("rack_shelf_id")
                has_explicit_rack = bool(item.get("has_explicit_rack"))

                def _stock_priority_key(s):
                    matches_req = 1 if (has_explicit_rack and s.rack_shelf_id == req_rack) else 0
                    has_full = 1 if s.stock_qty >= item_qty_dec else 0
                    has_some = 1 if s.stock_qty > Decimal("0.000") else 0
                    is_disp = 1 if s.rack_shelf_id is not None else 0

                    if matches_req and has_full:
                        tier = 5
                    elif matches_req and has_some:
                        tier = 4
                    elif is_disp and has_full:
                        tier = 3
                    elif is_disp and has_some:
                        tier = 2
                    elif has_some:
                        tier = 1
                    else:
                        tier = 0
                    return (-tier, -s.stock_qty, s.rack_shelf_id or 0, s.id)

                prioritized_stocks = sorted(store_stocks, key=_stock_priority_key)

                # Jika baris prioritas pertama memiliki stok cukup untuk memenuhi seluruh item qty:
                if prioritized_stocks[0].stock_qty >= item_qty_dec:
                    target_stock = prioritized_stocks[0]
                    target_stock.stock_qty -= item_qty_dec
                    allocated_rack_id = target_stock.rack_shelf_id

                    db.add(StockMovement(
                        movement_no=f"SALE-{get_now_wib_naive().strftime('%Y%m%d%H%M%S%f')[:17]}-{prod.id}-{transaction.id}-{item_idx}",
                        product_id=prod.id,
                        from_store_id=canonical_store_id,
                        from_rack_id=allocated_rack_id,
                        qty=-item_qty_dec,
                        unit_cost=item_unit_cost,
                        movement_type=MovementTypeEnum.CASHIER_SALE,
                        reference_no=trx_no,
                        notes=f"Penjualan Kasir No. {trx_no}",
                        created_by=current_user.id
                    ))
                else:
                    # Cascading allocation across rows (stok terpecah di beberapa rak)
                    remaining_qty = item_qty_dec
                    allocated_rack_id = None
                    max_deducted = Decimal("-1")
                    mov_idx = 0

                    for st in prioritized_stocks:
                        if remaining_qty <= Decimal("0.000"):
                            break
                        avail_in_row = max(Decimal("0.000"), st.stock_qty)
                        deduct_qty = min(remaining_qty, avail_in_row)
                        if deduct_qty <= Decimal("0.000"):
                            continue
                        st.stock_qty -= deduct_qty
                        remaining_qty -= deduct_qty

                        if deduct_qty > max_deducted:
                            max_deducted = deduct_qty
                            allocated_rack_id = st.rack_shelf_id

                        mov_idx += 1
                        db.add(StockMovement(
                            movement_no=f"SALE-{get_now_wib_naive().strftime('%Y%m%d%H%M%S%f')[:17]}-{prod.id}-{transaction.id}-{item_idx}-{mov_idx}",
                            product_id=prod.id,
                            from_store_id=canonical_store_id,
                            from_rack_id=st.rack_shelf_id,
                            qty=-deduct_qty,
                            unit_cost=item_unit_cost,
                            movement_type=MovementTypeEnum.CASHIER_SALE,
                            reference_no=trx_no,
                            notes=f"Penjualan Kasir No. {trx_no}",
                            created_by=current_user.id
                        ))

                    if remaining_qty > Decimal("0.000") and prioritized_stocks:
                        fallback_st = prioritized_stocks[0]
                        fallback_st.stock_qty -= remaining_qty
                        if allocated_rack_id is None:
                            allocated_rack_id = fallback_st.rack_shelf_id
                        db.add(StockMovement(
                            movement_no=f"SALE-{get_now_wib_naive().strftime('%Y%m%d%H%M%S%f')[:17]}-{prod.id}-{transaction.id}-{item_idx}-rem",
                            product_id=prod.id,
                            from_store_id=canonical_store_id,
                            from_rack_id=fallback_st.rack_shelf_id,
                            qty=-remaining_qty,
                            unit_cost=item_unit_cost,
                            movement_type=MovementTypeEnum.CASHIER_SALE,
                            reference_no=trx_no,
                            notes=f"Penjualan Kasir No. {trx_no}",
                            created_by=current_user.id
                        ))

                # Catat TransactionDetail dengan rack_shelf_id yang benar-benar dialokasikan
                detail = TransactionDetail(
                    transaction_id=transaction.id,
                    product_id=item["product_id"],
                    rack_shelf_id=allocated_rack_id,
                    qty=item_qty_dec,
                    sell_price=item["sell_price"],
                    discount_amount=item["discount_amount"],
                    subtotal=item["subtotal"],
                    unit_cost=item_unit_cost,
                    line_cost=item_line_cost,
                    is_reward=bool(item.get("is_reward", False)),
                    promotion_id=item.get("promotion_id"),
                    is_taxable=bool(item.get("is_taxable", False)),
                    tax_rate=to_decimal(item.get("tax_rate", 0)),
                    tax_base=to_decimal(item.get("tax_base", 0)),
                    tax_amount=to_decimal(item.get("tax_amount", 0))
                )
                db.add(detail)

                item_name = f"🎁 [HADIAH] {prod.name}" if item.get("is_reward") else prod.name
                detail_records.append({
                    "name": item_name,
                    "barcode": prod.barcode,
                    "unit": prod.unit if (prod and prod.unit) else "PCS",
                    "qty": item["qty"],
                    "sell_price": float(item["sell_price"]),
                    "discount": float(item["discount_amount"]),
                    "discount_amount": float(item["discount_amount"]),
                    "tax_amount": float(item.get("tax_amount", 0.0) or 0.0),
                    "tax_base": float(item.get("tax_base", 0.0) or 0.0),
                    "tax_rate": float(item.get("tax_rate", 0.0) or 0.0),
                    "is_taxable": bool(item.get("is_taxable", False)),
                    "subtotal": float(item["subtotal"]),
                    "promo_tag": item.get("promo_tag", ""),
                    "is_wholesale": bool(item.get("is_wholesale", False)),
                    "normal_price": float(prod.sell_price) if prod and prod.sell_price else float(item["sell_price"])
                })

            # ⚡ Real-time sinkronisasi snapshot DailyStockBalance hari berjalan (batched 1 query per transaksi)
            try:
                qty_by_prod = {}
                for _it in sorted_items:
                    pid = _it["product_id"]
                    qty_by_prod[pid] = qty_by_prod.get(pid, Decimal("0.000")) + to_decimal(_it["qty"])
                if qty_by_prod:
                    now_snapshot = get_now_wib_naive()
                    with db.begin_nested():
                        dsb_rows = db.query(DailyStockBalance).filter(
                            DailyStockBalance.store_id == canonical_store_id,
                            DailyStockBalance.product_id.in_(list(qty_by_prod.keys())),
                            DailyStockBalance.balance_date == today_wib()
                        ).order_by(DailyStockBalance.product_id.asc()).with_for_update().all()
                        for dsb_row in dsb_rows:
                            sold_dec = qty_by_prod.get(dsb_row.product_id, Decimal("0.000"))
                            dsb_row.sales_qty = to_decimal(dsb_row.sales_qty or 0) + sold_dec
                            dsb_row.total_out_qty = to_decimal(dsb_row.total_out_qty or 0) + sold_dec
                            dsb_row.closing_qty = to_decimal(dsb_row.closing_qty or 0) - sold_dec
                            dsb_row.total_cost_value = dsb_row.closing_qty * to_decimal(dsb_row.buy_price or 0)
                            dsb_row.updated_at = now_snapshot
            except OperationalError:
                raise
            except Exception as sync_err:
                logger.exception(f"[POS SYNC] Incremental snapshot error: {sync_err}")

            # Akumulasi omset di Shift Log, Rincian Split Bill & Hook Piutang
            pay_method_str = getattr(payload.payment_method, "value", str(payload.payment_method)).upper()
            split_records_out = []
            credit_ar_amount = ZERO_MONEY

            if normalized_split_legs:
                for leg in normalized_split_legs:
                    l_meth = leg["payment_method"]
                    l_amt = leg["amount"]
                    l_pay = leg["pay_amount"]
                    l_ref = leg["reference_no"]

                    db.add(TransactionPayment(
                        transaction_id=transaction.id,
                        payment_method=l_meth,
                        amount=l_amt,
                        pay_amount=l_pay,
                        reference_no=l_ref
                    ))
                    split_records_out.append({
                        "payment_method": l_meth.value if hasattr(l_meth, "value") else str(l_meth),
                        "amount": float(l_amt),
                        "pay_amount": float(l_pay),
                        "reference_no": l_ref
                    })

                    if l_meth == PaymentMethodEnum.CASH:
                        shift.total_cash_sales = to_decimal(shift.total_cash_sales) + l_amt
                    elif l_meth == PaymentMethodEnum.QRIS:
                        shift.total_qris_sales = to_decimal(shift.total_qris_sales) + l_amt
                    elif l_meth == PaymentMethodEnum.DEBIT:
                        shift.total_debit_sales = to_decimal(shift.total_debit_sales) + l_amt
                    elif l_meth == PaymentMethodEnum.CREDIT:
                        shift.total_credit_sales = to_decimal(shift.total_credit_sales) + l_amt
                        credit_ar_amount += l_amt
                    elif l_meth == PaymentMethodEnum.POINT:
                        shift.total_point_sales = to_decimal(getattr(shift, "total_point_sales", 0)) + l_amt

                if not transaction.reference_no:
                    refs = [f"{r['payment_method']}:{r['reference_no']}" for r in split_records_out if r.get("reference_no")]
                    if refs:
                        transaction.reference_no = ", ".join(refs)[:100]
            else:
                if pay_method_str == PaymentMethodEnum.CASH:
                    shift.total_cash_sales = to_decimal(shift.total_cash_sales) + grand_total
                elif pay_method_str == PaymentMethodEnum.QRIS:
                    shift.total_qris_sales = to_decimal(shift.total_qris_sales) + grand_total
                elif pay_method_str == PaymentMethodEnum.DEBIT:
                    shift.total_debit_sales = to_decimal(shift.total_debit_sales) + grand_total
                elif pay_method_str == PaymentMethodEnum.CREDIT:
                    shift.total_credit_sales = to_decimal(shift.total_credit_sales) + grand_total
                    credit_ar_amount = grand_total
                elif pay_method_str == PaymentMethodEnum.POINT:
                    shift.total_point_sales = to_decimal(getattr(shift, "total_point_sales", 0)) + grand_total

            if credit_ar_amount > ZERO_MONEY:
                # Hook Atomik: Catat Piutang Pelanggan (Accounts Receivable) sebesar porsi CREDIT
                cust_terms = 14
                if cust_obj and cust_obj.payment_terms_days:
                    cust_terms = cust_obj.payment_terms_days

                curr_date = today_wib()
                due_dt = curr_date + timedelta(days=cust_terms)

                ar_record = AccountsReceivable(
                    receivable_no=f"AR-{trx_no}",
                    store_id=canonical_store_id,
                    customer_id=cust_id,
                    customer_name=canonical_customer_name,
                    transaction_id=transaction.id,
                    transaction_date=curr_date,
                    due_date=due_dt,
                    total_amount=credit_ar_amount,
                    paid_amount=0.00,
                    discount_amount=0.00,
                    penalty_amount=0.00,
                    remaining_amount=credit_ar_amount,
                    status=DebtStatusEnum.UNPAID,
                    notes=(
                        f"Piutang Split Bill dari transaksi kasir No. {trx_no}"
                        if normalized_split_legs
                        else f"Piutang otomatis dari transaksi kasir kredit No. {trx_no}"
                    ),
                    created_by=current_user.id
                )
                db.add(ar_record)

            # Hook Atomik: Pengurangan Poin Terpakai & Akumulasi Belanja + Saldo Poin Loyalty Member
            from app.models import CustomerPointMutation
            points_earned = 0
            if cust_obj:
                if points_to_redeem > 0:
                    cust_obj.points_balance = int(cust_obj.points_balance or 0) - points_to_redeem
                    db.add(CustomerPointMutation(
                        customer_id=cust_obj.id,
                        mutation_type="REDEEM",
                        transaction_id=transaction.id,
                        points_delta=-points_to_redeem,
                        balance_after=cust_obj.points_balance,
                        reason=f"Pembayaran Transaksi POS #{trx_no} ({points_to_redeem:,} poin = Rp {points_to_redeem:,})",
                        user_id=current_user.id,
                        created_at=now_wib().replace(tzinfo=None),
                    ))

                # ⚡ POIN-001: 1 poin tiap kelipatan spend_per_point (default Rp 1.000) seragam untuk semua tier;
                # porsi pembayaran poin TIDAK menghasilkan poin baru (mencegah double-dipping).
                non_point_paid = max(ZERO_MONEY, grand_total - point_paid_dec)
                spend_ratio = max(100.0, float(getattr(cust_obj, "spend_per_point", 1000.0) or 1000.0))
                points_earned = calculate_loyalty_points(non_point_paid, spend_ratio)

                if points_earned > 0:
                    cust_obj.points_balance = (cust_obj.points_balance or 0) + points_earned
                    cust_obj.lifetime_points = (cust_obj.lifetime_points or 0) + points_earned
                    db.add(CustomerPointMutation(
                        customer_id=cust_obj.id,
                        mutation_type="EARN",
                        transaction_id=transaction.id,
                        points_delta=points_earned,
                        balance_after=cust_obj.points_balance,
                        reason=f"Reward belanja POS #{trx_no}",
                        user_id=current_user.id,
                        created_at=now_wib().replace(tzinfo=None),
                    ))

                curr_spent = to_decimal(cust_obj.total_spent) if cust_obj.total_spent is not None else ZERO_MONEY
                cust_obj.total_spent = curr_spent + grand_total
                cust_obj.total_transactions = (cust_obj.total_transactions or 0) + 1
                now_cust = get_now_wib_naive()
                cust_obj.last_transaction_date = now_cust
                cust_obj.updated_at = now_cust

            transaction.points_redeemed = points_to_redeem
            transaction.points_earned = points_earned

            # POS-001: Pre-cache receipt fields to prevent post-commit lazy query reloads

            resp_created_at = get_now_wib_naive().strftime("%Y-%m-%d %H:%M:%S")
            resp_cashier_name = current_user.full_name or "-"
            resp_register_no = shift.register_no or "-"
            resp_store_name = shift.store.name if shift.store else "TOKOKU Store"
            resp_customer_name = canonical_customer_name
            resp_points_earned = points_earned
            resp_points_redeemed = points_to_redeem
            resp_points_balance = cust_obj.points_balance if cust_obj else 0
            resp_total_tier_savings = float(sum(
                max(ZERO_MONEY, (to_decimal(it["product"].sell_price) - to_decimal(it["sell_price"])) * to_decimal(it["qty"]))
                for it in validated_items
                if it.get("is_wholesale")
            ))

            db.commit()

            return {
                "message": "Transaksi berhasil diselesaikan",
                "receipt": {
                    "transaction_no": trx_no,
                    "created_at": resp_created_at,
                    "cashier_name": resp_cashier_name,
                    "register_no": resp_register_no,
                    "store_name": resp_store_name,
                    "store_address": shift.store.address if shift.store else None,
                    "store_phone": shift.store.phone if shift.store else None,
                    "customer_name": resp_customer_name,
                    "customer_id": cust_id,
                    "points_earned": resp_points_earned,
                    "points_redeemed": resp_points_redeemed,
                    "points_balance": resp_points_balance,
                    "total_tier_savings": resp_total_tier_savings,
                    "items": detail_records,
                    "subtotal": float(canonical_subtotal),
                    "discount_promo": float(total_discount),
                    "dpp": float(dpp_total),
                    "gross_dpp": float(gross_dpp_total),
                    "tax": float(tax_total),
                    "tax_on_rewards": float(tax_on_rewards_total),
                    "grand_total": float(grand_total),
                    "price_includes_tax": bool(getattr(settings, "PRICE_INCLUDES_TAX", False)),
                    "payment_method": payload.payment_method.value,
                    "pay_amount": float(pay_amount_dec),
                    "change_amount": float(change_amount),
                    "reference_no": transaction.reference_no,
                    "split_payments": split_records_out
                }
            }

        except IntegrityError as ie:
            db.rollback()
            # Race condition on idempotency key: retrieve winning transaction
            if payload.idempotency_key and "idempotency_key" in str(ie).lower():
                winning_trx = db.query(Transaction).filter(Transaction.idempotency_key == payload.idempotency_key).first()
                if winning_trx:
                    expected_cust = (payload.customer_name or "").strip() or "Umum"
                    actual_cust = (winning_trx.customer_name or "").strip() or "Umum"
                    winning_items_canonical = sorted(
                        [(d.product_id, round(float(d.qty), 3)) for d in winning_trx.details],
                        key=lambda x: (x[0], x[1])
                    )
                    payload_items_canonical = sorted(
                        [(it.product_id, round(float(it.qty), 3)) for it in (payload.items or [])],
                        key=lambda x: (x[0], x[1])
                    )
                    p_method_winning = winning_trx.payment_method.value if hasattr(winning_trx.payment_method, "value") else str(winning_trx.payment_method)
                    p_method_payload = payload.payment_method.value if hasattr(payload.payment_method, "value") else str(payload.payment_method)

                    if (
                        winning_trx.store_id != payload.store_id
                        or actual_cust.lower() != expected_cust.lower()
                        or p_method_winning != p_method_payload
                        or winning_items_canonical != payload_items_canonical
                    ):
                        raise HTTPException(
                            status_code=409,
                            detail="Idempotency key telah digunakan pada transaksi lain dengan parameter atau isi keranjang yang berbeda!"
                        )

                    detail_records = [{
                        "name": d.product.name if d.product else "-",
                        "barcode": d.product.barcode if (d.product and d.product.barcode) else "-",
                        "unit": d.product.unit if (d.product and d.product.unit) else "PCS",
                        "qty": d.qty,
                        "sell_price": float(d.sell_price),
                        "discount": float(d.discount_amount),
                        "discount_amount": float(d.discount_amount),
                        "tax_amount": float(d.tax_amount or 0.0),
                        "tax_base": float(d.tax_base or 0.0),
                        "tax_rate": float(d.tax_rate or 0.0),
                        "is_taxable": bool(d.is_taxable),
                        "subtotal": float(d.subtotal),
                        "promo_tag": "",
                        "is_wholesale": bool(d.product and d.sell_price and float(d.sell_price) < float(d.product.sell_price)),
                        "normal_price": float(d.product.sell_price) if d.product and d.product.sell_price else float(d.sell_price)
                    } for d in winning_trx.details]

                    w_cust = winning_trx.customer
                    w_pts_bal = int(w_cust.points_balance or 0) if w_cust else 0
                    w_pts_red = int(getattr(winning_trx, "points_redeemed", 0) or 0)
                    w_pts_earn = int(getattr(winning_trx, "points_earned", 0) or 0)
                    w_splits = [
                        {
                            "payment_method": sp.payment_method.value if hasattr(sp.payment_method, "value") else str(sp.payment_method),
                            "amount": float(sp.amount or 0.0),
                            "pay_amount": float(sp.pay_amount or 0.0),
                            "reference_no": sp.reference_no
                        }
                        for sp in getattr(winning_trx, "payments", []) or []
                    ]
                    return {
                        "message": "Transaksi berhasil diproses oleh request simultan (Concurrent Idempotency Resolution)",
                        "receipt": {
                            "transaction_no": winning_trx.transaction_no,
                            "created_at": winning_trx.created_at.strftime("%Y-%m-%d %H:%M:%S"),
                            "cashier_name": winning_trx.user.full_name if winning_trx.user else "-",
                            "register_no": winning_trx.shift.register_no if winning_trx.shift else "-",
                            "store_name": winning_trx.store.name if winning_trx.store else "TOKOKU Store",
                            "customer_name": winning_trx.customer_name,
                            "customer_id": winning_trx.customer_id,
                            "points_earned": w_pts_earn,
                            "points_redeemed": w_pts_red,
                            "points_balance": w_pts_bal,
                            "items": detail_records,
                            "subtotal": float(winning_trx.subtotal),
                            "discount_promo": float(winning_trx.discount_promo),
                            "dpp": float(winning_trx.dpp or 0.0),
                            "tax": float(winning_trx.tax or 0.0),
                            "tax_on_rewards": float(_tax_on_rewards_from_details(winning_trx.details)),
                            "grand_total": float(winning_trx.grand_total),
                            "price_includes_tax": bool(getattr(settings, "PRICE_INCLUDES_TAX", False)),
                            "payment_method": winning_trx.payment_method.value,
                            "pay_amount": float(winning_trx.pay_amount),
                            "change_amount": float(winning_trx.change_amount),
                            "reference_no": winning_trx.reference_no,
                            "split_payments": w_splits
                        }
                    }
            logger.exception(f"IntegrityError saat checkout POS: {ie}")
            raise HTTPException(status_code=400, detail="Terjadi benturan data transaksi di database. Silakan coba lagi.")

        except OperationalError as oe:
            db.rollback()
            err_code = oe.orig.args[0] if (hasattr(oe, 'orig') and hasattr(oe.orig, 'args')) else None
            # MySQL 1213: Deadlock found, 1205: Lock wait timeout exceeded
            if err_code in (1213, 1205) and attempt < max_retries - 1:
                backoff_delay = 0.05 * (2 ** attempt) + (int(time.time()*1000) % 20) / 1000.0
                time.sleep(backoff_delay)
                continue
            logger.exception(f"OperationalError saat checkout POS: {oe}")
            raise HTTPException(status_code=500, detail="Transaksi sedang padat (lock contention). Silakan coba sesaat lagi.")

        except HTTPException:
            db.rollback()
            raise

        except Exception as ex:
            db.rollback()
            logger.exception(f"Unhandled error saat checkout POS: {ex}")
            raise HTTPException(status_code=500, detail="Gagal memproses checkout karena kesalahan server.")

# --- 3. LIHAT DAFTAR TRANSAKSI & LAPORAN PENJUALAN ---
@router.get("/transactions")
def list_transactions(
    store_id: Optional[int] = None,
    shift_id: Optional[int] = None,
    shift_number: Optional[str] = None,
    customer_id: Optional[int] = None,
    customer_name: Optional[str] = None,
    category_id: Optional[int] = None,
    category_name: Optional[str] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    payment_method: Optional[str] = None,
    status: Optional[str] = None,
    q: Optional[str] = None,
    page: Optional[int] = Query(None, ge=1, description="Nomor halaman (1-based)"),
    limit: Optional[int] = Query(None, ge=1, le=500, description="Jumlah data per halaman (maksimal 500)"),
    current_user: User = Depends(require_permission(["pos_history", "report_sales", "pos"])),
    db: Session = Depends(get_db)
):
    store_id = resolve_scoped_store_id(current_user, store_id)
    query = db.query(Transaction).outerjoin(Transaction.user).outerjoin(Transaction.customer).outerjoin(Transaction.shift)

    if store_id:
        query = query.filter(Transaction.store_id == store_id)
    if shift_id:
        query = query.filter(Transaction.shift_id == shift_id)
    elif shift_number and shift_number != "Semua Shift":
        query = query.filter(ShiftLog.shift_number == shift_number)
    if customer_id:
        query = query.filter(Transaction.customer_id == customer_id)
    elif customer_name and customer_name != "Semua Pelanggan":
        query = query.filter(or_(Customer.name == customer_name, Transaction.customer_name == customer_name))
    if payment_method and payment_method != "ALL":
        query = query.filter(Transaction.payment_method == payment_method)

    if status and status.upper() != "ALL":
        query = query.filter(Transaction.status == status.upper())
    elif not status:
        query = query.filter(Transaction.status != "VOID")

    if category_id:
        query = query.join(Transaction.details).join(TransactionDetail.product).filter(Product.category_id == category_id).distinct()
    elif category_name and category_name != "Semua Kategori":
        query = query.join(Transaction.details).join(TransactionDetail.product).join(Product.category).filter(Category.name == category_name).distinct()

    if not shift_id:
        if start_date:
            try:
                sd = datetime.strptime(start_date.strip(), "%Y-%m-%d")
                query = query.filter(Transaction.created_at >= datetime.combine(sd.date(), datetime.min.time()))
            except ValueError:
                raise HTTPException(status_code=400, detail="Format start_date harus YYYY-MM-DD")

        if end_date:
            try:
                ed = datetime.strptime(end_date.strip(), "%Y-%m-%d")
                query = query.filter(Transaction.created_at <= datetime.combine(ed.date(), datetime.max.time()))
            except ValueError:
                raise HTTPException(status_code=400, detail="Format end_date harus YYYY-MM-DD")

    if q and q.strip():
        search_kw = f"%{q.strip()}%"
        query = query.filter(
            or_(
                Transaction.transaction_no.ilike(search_kw),
                Transaction.customer_name.ilike(search_kw),
                User.full_name.ilike(search_kw),
                ShiftLog.shift_number.ilike(search_kw)
            )
        )

    query = query.options(
        joinedload(Transaction.user),
        joinedload(Transaction.shift),
        joinedload(Transaction.customer),
        selectinload(Transaction.details).joinedload(TransactionDetail.product)
    ).order_by(Transaction.created_at.desc(), Transaction.id.desc())

    total_count = None
    if page is not None:
        total_count = query.count()
        eff_limit = limit or 50
        query = query.offset((page - 1) * eff_limit).limit(eff_limit)
    elif limit is not None and limit > 0:
        query = query.limit(limit)
    else:
        query = query.limit(500)

    trxs = query.all()
    results = []
    for t in trxs:
        items = []
        tot_qty = 0
        calc_item_tax = 0.0
        calc_item_dpp = 0.0
        for d in t.details:
            d_u = d.product.unit if d.product else "PCS"
            q_val = format_qty(d.qty or 0, d_u)
            tot_qty = format_qty(to_decimal(tot_qty) + to_decimal(d.qty or 0))
            d_tax = float(getattr(d, "tax_amount", 0.0) or 0.0)
            d_base = float(getattr(d, "tax_base", 0.0) or 0.0)
            d_rate = float(getattr(d, "tax_rate", 0.0) or 0.0)
            d_taxable = bool(getattr(d, "is_taxable", False))
            calc_item_tax += d_tax
            calc_item_dpp += d_base
            items.append({
                "product_id": d.product_id,
                "name": d.product.name if d.product else "Produk",
                "product_name": d.product.name if d.product else "Produk",
                "barcode": d.product.barcode if (d.product and d.product.barcode) else "-",
                "unit": d.product.unit if (d.product and d.product.unit) else "PCS",
                "qty": q_val,
                "sell_price": float(d.sell_price or 0.0),
                "discount": float(d.discount_amount or 0.0),
                "discount_amount": float(d.discount_amount or 0.0),
                "tax_amount": d_tax,
                "tax_base": d_base,
                "tax_rate": d_rate,
                "is_taxable": d_taxable,
                "subtotal": float(d.subtotal or 0.0)
            })

        t_tax_val = float(t.tax or 0.0)
        final_tax = t_tax_val if t_tax_val > 0 else round(calc_item_tax, 2)
        t_dpp_val = float(t.dpp or 0.0)
        final_dpp = t_dpp_val if t_dpp_val > 0 else round(calc_item_dpp, 2)

        results.append({
            "id": t.id,
            "transaction_no": t.transaction_no,
            "created_at": t.created_at.strftime("%Y-%m-%d %H:%M:%S") if t.created_at else "-",
            "cashier_name": t.user.full_name if t.user else "-",
            "shift_id": t.shift_id,
            "shift_number": t.shift.shift_number if t.shift else "-",
            "customer_id": t.customer_id,
            "customer_name": t.customer.name if t.customer else (t.customer_name or "Umum"),
            "item_count": len(items),
            "total_qty": tot_qty,
            "subtotal": float(t.subtotal or 0.0),
            "discount_promo": float(t.discount_promo or 0.0),
            "tax": final_tax,
            "tax_amount": final_tax,
            "dpp": final_dpp,
            "grand_total": float(t.grand_total or 0.0),
            "payment_method": t.payment_method.value if hasattr(t.payment_method, "value") else str(t.payment_method),
            "pay_amount": float(t.pay_amount or 0.0),
            "change_amount": float(t.change_amount or 0.0),
            "points_earned": int(getattr(t, "points_earned", 0) or 0),
            "points_redeemed": int(getattr(t, "points_redeemed", 0) or 0),
            "status": t.status or "COMPLETED",
            "reference_no": t.reference_no,
            "items": items
        })
    if page is not None:
        eff_limit = limit or 50
        total_pages = max(1, (total_count + eff_limit - 1) // eff_limit)
        return {
            "total_count": total_count,
            "page": page,
            "limit": eff_limit,
            "total_pages": total_pages,
            "items": results
        }
    return results


# --- 3B. SUMMARY AGREGASI TRANSAKSI PENJUALAN ---
@router.get("/transactions/summary")
def get_transactions_summary(
    store_id: Optional[int] = None,
    shift_id: Optional[int] = None,
    shift_number: Optional[str] = None,
    customer_id: Optional[int] = None,
    customer_name: Optional[str] = None,
    category_id: Optional[int] = None,
    category_name: Optional[str] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    payment_method: Optional[str] = None,
    status: Optional[str] = None,
    q: Optional[str] = None,
    current_user: User = Depends(require_permission(["report_sales", "pos_history"])),
    db: Session = Depends(get_db)
):
    """Server-Side SQL Aggregation Summary untuk Laporan Penjualan (Standardized across all modes)"""
    store_id = resolve_scoped_store_id(current_user, store_id)
    query = db.query(TransactionDetail).join(
        Transaction, TransactionDetail.transaction_id == Transaction.id
    ).outerjoin(
        User, Transaction.user_id == User.id
    ).outerjoin(
        Customer, Transaction.customer_id == Customer.id
    ).outerjoin(
        ShiftLog, Transaction.shift_id == ShiftLog.id
    ).outerjoin(
        Product, TransactionDetail.product_id == Product.id
    ).outerjoin(
        Category, Product.category_id == Category.id
    )

    if store_id:
        query = query.filter(Transaction.store_id == store_id)
    if shift_id:
        query = query.filter(Transaction.shift_id == shift_id)
    elif shift_number and shift_number != "Semua Shift":
        query = query.filter(ShiftLog.shift_number == shift_number)
    if customer_id:
        query = query.filter(Transaction.customer_id == customer_id)
    elif customer_name and customer_name != "Semua Pelanggan":
        query = query.filter(or_(Customer.name == customer_name, Transaction.customer_name == customer_name))
    if payment_method and payment_method != "ALL":
        query = query.filter(Transaction.payment_method == payment_method)

    if category_id:
        query = query.filter(Product.category_id == category_id)
    elif category_name and category_name != "Semua Kategori":
        query = query.filter(Category.name == category_name)

    if status and status.upper() != "ALL":
        query = query.filter(Transaction.status == status.upper())
    else:
        query = query.filter(Transaction.status != "VOID")

    period_days = 1
    if not shift_id:
        if start_date:
            try:
                sd = datetime.strptime(start_date.strip(), "%Y-%m-%d")
            except ValueError:
                raise HTTPException(status_code=400, detail="Format start_date harus YYYY-MM-DD")
            query = query.filter(Transaction.created_at >= datetime.combine(sd.date(), datetime.min.time()))
            if end_date:
                try:
                    ed = datetime.strptime(end_date.strip(), "%Y-%m-%d")
                except ValueError:
                    raise HTTPException(status_code=400, detail="Format end_date harus YYYY-MM-DD")
                query = query.filter(Transaction.created_at <= datetime.combine(ed.date(), datetime.max.time()))
                period_days = max(1, (ed.date() - sd.date()).days + 1)
            else:
                period_days = max(1, (today_wib() - sd.date()).days + 1)
        elif end_date:
            try:
                ed = datetime.strptime(end_date.strip(), "%Y-%m-%d")
            except ValueError:
                raise HTTPException(status_code=400, detail="Format end_date harus YYYY-MM-DD")
            query = query.filter(Transaction.created_at <= datetime.combine(ed.date(), datetime.max.time()))

    if q and q.strip():
        search_kw = f"%{q.strip()}%"
        query = query.filter(
            or_(
                Transaction.transaction_no.ilike(search_kw),
                Transaction.customer_name.ilike(search_kw),
                User.full_name.ilike(search_kw),
                ShiftLog.shift_number.ilike(search_kw),
                Product.barcode.ilike(search_kw),
                Product.name.ilike(search_kw),
                Category.name.ilike(search_kw)
            )
        )

    agg = query.with_entities(
        func.coalesce(func.sum(TransactionDetail.subtotal), 0).label("tot_sales"),
        func.coalesce(func.sum(ex_tax_line_revenue_expr(TransactionDetail)), 0).label("tot_net_ex_tax"),
        func.coalesce(func.sum(TransactionDetail.discount_amount), 0).label("tot_discount"),
        func.coalesce(func.sum(case(
            (and_(TransactionDetail.line_cost.isnot(None), TransactionDetail.line_cost > 0), TransactionDetail.line_cost),
            else_=(TransactionDetail.qty * func.coalesce(Product.buy_price, 0.0)),
        )), 0).label("tot_cogs"),
        func.coalesce(func.sum(TransactionDetail.qty), 0).label("tot_qty"),
        func.count(func.distinct(Transaction.id)).label("tot_trxs"),
        func.count(func.distinct(func.coalesce(Customer.name, Transaction.customer_name, "Umum"))).label("unique_cust"),
        # ⚡ PPN-001 (FASE 4): pemisahan pajak pada laporan penjualan.
        # Basis detail (subtotal baris) = NETO, sedangkan Z-Report memakai
        # grand_total = BRUTO. Keduanya kini disajikan berdampingan agar rekonsiliasi.
        func.coalesce(func.sum(case(
            (TransactionDetail.is_taxable == True,  # noqa: E712
             TransactionDetail.qty * TransactionDetail.sell_price - TransactionDetail.discount_amount),
            else_=0
        )), 0).label("tot_net_taxable"),
        func.coalesce(func.sum(case(
            (TransactionDetail.is_taxable == False,  # noqa: E712
             TransactionDetail.qty * TransactionDetail.sell_price - TransactionDetail.discount_amount),
            else_=0
        )), 0).label("tot_net_non_taxable"),
        func.coalesce(func.sum(TransactionDetail.tax_amount), 0).label("tot_tax"),
        func.coalesce(func.sum(TransactionDetail.tax_base), 0).label("tot_dpp"),
        func.coalesce(func.sum(inclusive_aware_line_gross_expr(TransactionDetail)), 0).label("tot_with_tax"),
    ).first()

    tot_sales = round(float(agg.tot_sales or 0.0), 2)
    tot_net_ex_tax = round(float(agg.tot_net_ex_tax or 0.0), 2)
    tot_discount = round(float(agg.tot_discount or 0.0), 2)
    tot_gross_sales = round(tot_sales + tot_discount, 2)
    can_view_cost = any(
        has_permission(current_user, k)
        for k in ("report_sales", "report_financial", "master_products_price")
    )
    tot_cogs = round(float(agg.tot_cogs or 0.0), 2) if can_view_cost else 0.0
    tot_margin = round(tot_net_ex_tax - tot_cogs, 2) if can_view_cost else 0.0
    margin_pct = round((tot_margin / tot_net_ex_tax * 100.0), 2) if (can_view_cost and tot_net_ex_tax > 0) else 0.0
    tot_count = int(agg.tot_trxs or 0)
    tot_qty = format_qty(agg.tot_qty or 0)
    unique_cust = int(agg.unique_cust or 0)
    period_spd = round(tot_sales / period_days, 2)
    period_std = round(tot_count / period_days, 2)

    # ⚡ PPN-001 (FASE 4): pemisahan pajak pada laporan penjualan.
    tot_tax = round(float(agg.tot_tax or 0.0), 2)
    tot_dpp = round(float(agg.tot_dpp or 0.0), 2)
    tot_with_tax = round(float(agg.tot_with_tax or 0.0), 2)
    tot_net_taxable = round(float(agg.tot_net_taxable or 0.0), 2)
    tot_net_non_taxable = round(float(agg.tot_net_non_taxable or 0.0), 2)

    return {
        "gross_sales": tot_gross_sales,
        "grand_total_gross_sales": tot_gross_sales,
        "total_discount": tot_discount,
        "grand_total_discount": tot_discount,
        "total_sales": tot_sales,
        "grand_total_sales": tot_sales,
        "total_revenue": tot_sales,
        "grand_total_revenue": tot_sales,
        "total_cogs": tot_cogs,
        "grand_total_cogs": tot_cogs,
        "total_margin": tot_margin,
        "grand_total_margin": tot_margin,
        "margin_percent": margin_pct,
        "avg_margin_pct": margin_pct,
        "total_trxs": tot_count,
        "total_qty": tot_qty,
        "unique_customers": unique_cust,
        "period_days": period_days,
        "period_spd": period_spd,
        "period_std": period_std,
        # ⚡ PPN-001 (FASE 4): angka pajak & nilai bruto termasuk PPN.
        # total_sales di atas adalah NETO (Σ subtotal baris). Nilai di bawah
        # menyajikan sisi pajaknya dan nilai bruto agar rekonsiliasi dengan
        # Z-Report (yang memakai grand_total) bisa dilakukan.
        "total_tax": tot_tax,
        "grand_total_tax": tot_tax,
        "total_dpp": tot_dpp,
        "total_net_taxable": tot_net_taxable,
        "total_net_non_taxable": tot_net_non_taxable,
        "total_with_tax": tot_with_tax,
        "grand_total_with_tax": tot_with_tax
    }


# --- 3C. LAPORAN PENJUALAN DETAIL PER NOTA (RINCIAN BARANG) ---
@router.get("/transactions/details")
def list_transaction_details(
    store_id: Optional[int] = None,
    shift_id: Optional[int] = None,
    shift_number: Optional[str] = None,
    customer_id: Optional[int] = None,
    customer_name: Optional[str] = None,
    category_id: Optional[int] = None,
    category_name: Optional[str] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    payment_method: Optional[str] = None,
    q: Optional[str] = None,
    page: Optional[int] = Query(None, ge=1, description="Nomor halaman (1-based)"),
    limit: Optional[int] = Query(None, ge=1, le=500, description="Jumlah data per halaman (maksimal 500)"),
    current_user: User = Depends(require_permission(["report_sales", "pos_history"])),
    db: Session = Depends(get_db)
):
    """
    Mengambil data rincian penjualan detail per nota (item-level transaction details).
    Menjabarkan transaksi menjadi baris-baris produk yang terjual untuk audit terperinci.
    """
    store_id = resolve_scoped_store_id(current_user, store_id)
    query = db.query(TransactionDetail).options(
        joinedload(TransactionDetail.transaction).joinedload(Transaction.user),
        joinedload(TransactionDetail.transaction).joinedload(Transaction.shift),
        joinedload(TransactionDetail.transaction).joinedload(Transaction.customer),
        joinedload(TransactionDetail.product).joinedload(Product.category),
    ).join(
        Transaction, TransactionDetail.transaction_id == Transaction.id
    ).outerjoin(
        User, Transaction.user_id == User.id
    ).outerjoin(
        Customer, Transaction.customer_id == Customer.id
    ).outerjoin(
        ShiftLog, Transaction.shift_id == ShiftLog.id
    ).outerjoin(
        Product, TransactionDetail.product_id == Product.id
    ).outerjoin(
        Category, Product.category_id == Category.id
    )

    if store_id:
        query = query.filter(Transaction.store_id == store_id)
    if shift_id:
        query = query.filter(Transaction.shift_id == shift_id)
    elif shift_number and shift_number != "Semua Shift":
        query = query.filter(ShiftLog.shift_number == shift_number)
    if customer_id:
        query = query.filter(Transaction.customer_id == customer_id)
    elif customer_name and customer_name != "Semua Pelanggan":
        query = query.filter(or_(Customer.name == customer_name, Transaction.customer_name == customer_name))
    if payment_method and payment_method != "ALL":
        query = query.filter(Transaction.payment_method == payment_method)

    if category_id:
        query = query.filter(Product.category_id == category_id)
    elif category_name and category_name != "Semua Kategori":
        query = query.filter(Category.name == category_name)

    query = query.filter(Transaction.status != "VOID")

    if not shift_id:
        if start_date:
            try:
                sd = datetime.strptime(start_date.strip(), "%Y-%m-%d")
                query = query.filter(Transaction.created_at >= datetime.combine(sd.date(), datetime.min.time()))
            except ValueError:
                raise HTTPException(status_code=400, detail="Format start_date harus YYYY-MM-DD")

        if end_date:
            try:
                ed = datetime.strptime(end_date.strip(), "%Y-%m-%d")
                query = query.filter(Transaction.created_at <= datetime.combine(ed.date(), datetime.max.time()))
            except ValueError:
                raise HTTPException(status_code=400, detail="Format end_date harus YYYY-MM-DD")

    if q and q.strip():
        search_kw = f"%{q.strip()}%"
        query = query.filter(
            or_(
                Transaction.transaction_no.ilike(search_kw),
                Transaction.customer_name.ilike(search_kw),
                User.full_name.ilike(search_kw),
                ShiftLog.shift_number.ilike(search_kw),
                Product.barcode.ilike(search_kw),
                Product.name.ilike(search_kw),
                Category.name.ilike(search_kw)
            )
        )

    query = query.order_by(Transaction.created_at.desc(), Transaction.id.desc(), TransactionDetail.id.asc())

    total_count = None
    if page is not None:
        total_count = query.count()
        eff_limit = limit or 50
        query = query.offset((page - 1) * eff_limit).limit(eff_limit)
    elif limit is not None and limit > 0:
        query = query.limit(limit)
    else:
        query = query.limit(500)

    details = query.all()
    results = []
    for d in details:
        t = d.transaction
        p = d.product
        results.append({
            "id": d.id,
            "transaction_id": t.id if t else None,
            "transaction_no": t.transaction_no if t else "-",
            "created_at": t.created_at.strftime("%Y-%m-%d %H:%M:%S") if (t and t.created_at) else "-",
            "cashier_name": t.user.full_name if (t and t.user) else "-",
            "shift_number": t.shift.shift_number if (t and t.shift) else "-",
            "customer_name": t.customer.name if (t and t.customer) else (t.customer_name if t else "Umum"),
            "payment_method": t.payment_method.value if (t and hasattr(t.payment_method, "value")) else (str(t.payment_method) if t else "CASH"),
            "status": t.status if t else "COMPLETED",
            "product_id": d.product_id,
            "barcode": p.barcode if (p and p.barcode) else "-",
            "product_name": p.name if p else "Produk",
            "category_name": p.category.name if (p and p.category and p.category.name) else "-",
            "unit": p.unit if (p and p.unit) else "PCS",
            "qty": format_qty(d.qty or 0, p.unit if p else "PCS"),
            "sell_price": float(d.sell_price or 0.0),
            "discount": float(d.discount_amount or 0.0),
            "is_taxable": bool(d.is_taxable),
            "tax_rate": float(d.tax_rate or 0.0),
            "tax_base": float(d.tax_base or 0.0),
            "tax_amount": float(d.tax_amount or 0.0),
            "subtotal": float(d.subtotal or 0.0)
        })

    if page is not None:
        eff_limit = limit or 50
        total_pages = max(1, (total_count + eff_limit - 1) // eff_limit)
        return {
            "total_count": total_count,
            "page": page,
            "limit": eff_limit,
            "total_pages": total_pages,
            "items": results
        }
    return results


# --- 3C-2. LAPORAN PENGGUNAAN PROMOSI (PENJUALAN PROMOSI) READ-ONLY ---
@router.get("/reports/promo-usage")
def get_promo_usage_report(
    store_id: Optional[int] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    promo_type: Optional[str] = None,
    q: Optional[str] = None,
    page: Optional[int] = Query(None, ge=1, description="Nomor halaman (1-based)"),
    limit: Optional[int] = Query(None, ge=1, le=500, description="Jumlah data per halaman (maksimal 500)"),
    current_user: User = Depends(require_permission(["report_sales"])),
    db: Session = Depends(get_db),
):
    """Laporan read-only penggunaan promosi (baris penjualan berpromo, non-VOID) dengan ringkasan atas seluruh filter."""
    from app.models import Promotion, PromotionTypeEnum

    store_id = resolve_scoped_store_id(current_user, store_id)
    base_query = (
        db.query(TransactionDetail)
        .join(Transaction, TransactionDetail.transaction_id == Transaction.id)
        .join(Promotion, TransactionDetail.promotion_id == Promotion.id)
        .outerjoin(Product, TransactionDetail.product_id == Product.id)
        .outerjoin(User, Transaction.user_id == User.id)
        .outerjoin(Customer, Transaction.customer_id == Customer.id)
        .filter(Transaction.status != "VOID")
    )

    if store_id:
        base_query = base_query.filter(Transaction.store_id == store_id)

    if promo_type and promo_type.strip().upper() not in ("ALL", "SEMUA", "SEMUA JENIS"):
        try:
            pt_enum = PromotionTypeEnum(promo_type.strip().upper())
        except ValueError:
            raise HTTPException(
                status_code=400,
                detail=f"Jenis promosi '{promo_type}' tidak valid! Pilihan resmi: {[e.value for e in PromotionTypeEnum]}",
            )
        base_query = base_query.filter(Promotion.promo_type == pt_enum)

    if start_date:
        try:
            sd = datetime.strptime(start_date.strip(), "%Y-%m-%d")
            base_query = base_query.filter(Transaction.created_at >= datetime.combine(sd.date(), datetime.min.time()))
        except ValueError:
            raise HTTPException(status_code=400, detail="Format start_date harus YYYY-MM-DD")

    if end_date:
        try:
            ed = datetime.strptime(end_date.strip(), "%Y-%m-%d")
            base_query = base_query.filter(Transaction.created_at <= datetime.combine(ed.date(), datetime.max.time()))
        except ValueError:
            raise HTTPException(status_code=400, detail="Format end_date harus YYYY-MM-DD")

    if q and q.strip():
        search_kw = f"%{q.strip()}%"
        base_query = base_query.filter(
            or_(
                Transaction.transaction_no.ilike(search_kw),
                Promotion.code.ilike(search_kw),
                Promotion.name.ilike(search_kw),
                Product.barcode.ilike(search_kw),
                Product.name.ilike(search_kw),
                Transaction.customer_name.ilike(search_kw),
                Customer.name.ilike(search_kw),
                User.full_name.ilike(search_kw),
            )
        )

    agg = base_query.with_entities(
        func.count(TransactionDetail.id),
        func.count(func.distinct(Transaction.id)),
        func.coalesce(func.sum(TransactionDetail.qty), 0),
        func.coalesce(func.sum(TransactionDetail.discount_amount), 0),
        func.coalesce(func.sum(TransactionDetail.subtotal), 0),
    ).one()
    total_rows = int(agg[0] or 0)
    summary = {
        "total_rows": total_rows,
        "total_transactions": int(agg[1] or 0),
        "total_qty": float(agg[2] or 0.0),
        "total_discount": float(agg[3] or 0.0),
        "total_net_sales": float(agg[4] or 0.0),
    }

    rows_query = (
        base_query.with_entities(
            TransactionDetail,
            Transaction,
            Promotion,
            Product,
            User,
            Customer,
        )
        .order_by(Transaction.created_at.desc(), Transaction.id.desc(), TransactionDetail.id.asc())
    )
    if page is not None:
        eff_limit = limit or 25
        rows_query = rows_query.offset((page - 1) * eff_limit).limit(eff_limit)
    elif limit is not None and limit > 0:
        rows_query = rows_query.limit(limit)
    else:
        rows_query = rows_query.limit(500)

    items = []
    for d, t, pr, p, u, c in rows_query.all():
        pt_val = pr.promo_type.value if hasattr(pr.promo_type, "value") else str(pr.promo_type)
        items.append({
            "id": d.id,
            "transaction_no": t.transaction_no if t else "-",
            "created_at": t.created_at.strftime("%Y-%m-%d %H:%M:%S") if (t and t.created_at) else "-",
            "promo_code": pr.code if pr else "-",
            "promo_name": pr.name if pr else "-",
            "promo_type": pt_val,
            "barcode": p.barcode if (p and p.barcode) else "-",
            "product_name": p.name if p else "Produk",
            "unit": p.unit if (p and p.unit) else "PCS",
            "qty": format_qty(d.qty or 0, p.unit if p else "PCS"),
            "sell_price": float(d.sell_price or 0.0),
            "discount_amount": float(d.discount_amount or 0.0),
            "subtotal": float(d.subtotal or 0.0),
            "is_reward": bool(getattr(d, "is_reward", False)),
            "customer_name": c.name if (c and c.name) else (t.customer_name if t else "Umum"),
            "cashier_name": u.full_name if (u and u.full_name) else "-",
        })

    return {
        "total_count": total_rows,
        "summary": summary,
        "items": items,
    }


# --- 3C-BIS. AUDIT LOG & LAPORAN PEMBATALAN ITEM / KERANJANG POS (ANTI-FRAUD) ---
POS_CART_VOID_ACTIONS = (
    "POS_ITEM_REMOVE",
    "POS_QTY_REDUCE",
    "POS_CART_CLEAR",
    "POS_PENDING_DISCARD",
)
POS_CART_VOID_ACTION_LABELS = {
    "POS_ITEM_REMOVE": "Hapus Item",
    "POS_QTY_REDUCE": "Kurangi Qty",
    "POS_CART_CLEAR": "Batal Keranjang",
    "POS_PENDING_DISCARD": "Hapus Pending",
}
POS_CART_VOID_REASON_PRESETS = (
    "Salah scan",
    "Konsumen batal beli",
    "Uang tidak cukup",
    "Barang rusak / harga tidak cocok",
    "Lainnya",
)


class CartVoidItemSchema(BaseModel):
    product_id: Optional[int] = None
    barcode: Optional[str] = None
    name: str = "Barang"
    unit: str = "PCS"
    old_qty: float = 0.0
    new_qty: float = 0.0
    unit_price: float = 0.0
    void_amount: float = 0.0


class CartVoidLogCreateSchema(BaseModel):
    action: str
    store_id: Optional[int] = None
    shift_id: Optional[int] = None
    register_no: Optional[str] = None
    reason: str = "Otorisasi Supervisor"
    supervisor_id: Optional[int] = None
    supervisor_username: Optional[str] = None
    supervisor_name: Optional[str] = None
    client_event_id: Optional[str] = None
    total_void_amount: float = 0.0
    items: List[CartVoidItemSchema] = []


def parse_cart_void_audit_row(row: AuditLog) -> dict:
    """Parser tunggal baris AuditLog POS_CART untuk laporan & dashboard audit kasir."""
    raw = {}
    if row.detail:
        try:
            parsed = json.loads(row.detail)
            if isinstance(parsed, dict):
                raw = parsed
        except Exception:
            raw = {"reason": str(row.detail)[:200]}

    items = raw.get("items") if isinstance(raw.get("items"), list) else []
    void_qty = sum(max(0.0, float(it.get("old_qty") or 0.0) - float(it.get("new_qty") or 0.0)) for it in items if isinstance(it, dict))
    if void_qty <= 0 and raw.get("void_qty"):
        void_qty = float(raw.get("void_qty") or 0.0)
    void_amount = float(raw.get("total_void_amount") or 0.0)
    if void_amount <= 0 and items:
        void_amount = sum(float(it.get("void_amount") or 0.0) for it in items if isinstance(it, dict))

    summary_parts = []
    for it in items[:4]:
        if not isinstance(it, dict):
            continue
        nm = str(it.get("name") or "Barang")
        oq = float(it.get("old_qty") or 0.0)
        nq = float(it.get("new_qty") or 0.0)
        oq_s = f"{oq:g}".replace(".", ",")
        nq_s = f"{nq:g}".replace(".", ",")
        summary_parts.append(f"{nm} ({oq_s}→{nq_s})")
    if len(items) > 4:
        summary_parts.append(f"+{len(items) - 4} item lainnya")

    act = str(row.action or "")
    return {
        "id": row.id,
        "event_id": row.entity_id or "",
        "created_at": row.created_at.strftime("%Y-%m-%d %H:%M:%S") if row.created_at else "-",
        "action": act,
        "action_label": POS_CART_VOID_ACTION_LABELS.get(act, act),
        "cashier_id": row.user_id,
        "cashier_username": row.username or "-",
        "cashier_name": str(raw.get("cashier_name") or row.username or "-"),
        "supervisor_id": raw.get("supervisor_id"),
        "supervisor_username": str(raw.get("supervisor_username") or "-"),
        "supervisor_name": str(raw.get("supervisor_name") or raw.get("supervisor_username") or "-"),
        "register_no": str(raw.get("register_no") or "-"),
        "shift_id": raw.get("shift_id"),
        "reason": str(raw.get("reason") or "-").strip() or "-",
        "items": items,
        "items_summary": "; ".join(summary_parts) if summary_parts else "-",
        "void_qty": round(void_qty, 3),
        "void_amount": round(void_amount, 2),
    }


@router.post("/cart-void-log")
def create_pos_cart_void_log(
    payload: CartVoidLogCreateSchema,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Mencatat kejadian hapus item, pengurangan Qty, batal keranjang, atau hapus pending ke AuditLog."""
    action = (payload.action or "").strip().upper()
    if action not in POS_CART_VOID_ACTIONS:
        raise HTTPException(status_code=400, detail=f"Jenis aksi cancel tidak valid: '{action}'.")

    store_id = resolve_scoped_store_id(current_user, payload.store_id)
    reason = (payload.reason or "").strip()[:255] or "Otorisasi Supervisor"
    event_id = (payload.client_event_id or f"cv:{uuid.uuid4().hex[:24]}").strip()[:64]

    existing = (
        db.query(AuditLog)
        .filter(AuditLog.entity_type == "POS_CART", AuditLog.entity_id == event_id)
        .first()
    )
    if existing:
        return {"ok": True, "id": existing.id, "event_id": event_id, "duplicate": True}

    item_dicts = [it.model_dump() for it in (payload.items or [])]
    computed_total = round(sum(float(it.get("void_amount") or 0.0) for it in item_dicts), 2)
    if computed_total <= 0 and payload.total_void_amount:
        computed_total = round(max(0.0, float(payload.total_void_amount)), 2)
    computed_qty = round(
        sum(max(0.0, float(it.get("old_qty") or 0.0) - float(it.get("new_qty") or 0.0)) for it in item_dicts),
        3,
    )

    detail_obj = {
        "cashier_name": getattr(current_user, "full_name", None) or current_user.username,
        "supervisor_id": payload.supervisor_id,
        "supervisor_username": (payload.supervisor_username or "").strip() or None,
        "supervisor_name": (payload.supervisor_name or "").strip() or None,
        "shift_id": payload.shift_id,
        "register_no": (payload.register_no or "").strip() or None,
        "reason": reason,
        "void_qty": computed_qty,
        "total_void_amount": computed_total,
        "items": item_dicts,
    }
    log_row = AuditLog(
        user_id=current_user.id,
        username=current_user.username,
        store_id=store_id,
        action=action,
        entity_type="POS_CART",
        entity_id=event_id,
        detail=json.dumps(detail_obj, ensure_ascii=False),
        created_at=get_now_wib_naive(),
    )
    db.add(log_row)
    db.commit()
    db.refresh(log_row)
    return {"ok": True, "id": log_row.id, "event_id": event_id}


@router.get("/reports/cart-voids")
def get_pos_cart_void_report(
    store_id: Optional[int] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    reason: Optional[str] = None,
    cashier_id: Optional[int] = None,
    cashier_username: Optional[str] = None,
    action: Optional[str] = None,
    q: Optional[str] = None,
    page: int = Query(1, ge=1),
    limit: Optional[int] = Query(25, ge=1, le=5000),
    current_user: User = Depends(require_permission(["eod_z_report", "report_sales", "report_financial", "settings_rbac"])),
    db: Session = Depends(get_db),
):
    """Laporan read-only transaksi cancel/hapus item & keranjang POS (filter tanggal, alasan, kasir)."""
    store_id = resolve_scoped_store_id(current_user, store_id)
    query = db.query(AuditLog).filter(
        AuditLog.entity_type == "POS_CART",
        AuditLog.action.in_(POS_CART_VOID_ACTIONS),
    )
    if store_id is not None:
        query = query.filter(AuditLog.store_id == store_id)
    if start_date:
        try:
            s_dt = datetime.strptime(start_date.strip(), "%Y-%m-%d")
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="Format start_date harus YYYY-MM-DD.") from exc
        query = query.filter(AuditLog.created_at >= s_dt)
    if end_date:
        try:
            e_dt = datetime.strptime(end_date.strip(), "%Y-%m-%d") + timedelta(days=1)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="Format end_date harus YYYY-MM-DD.") from exc
        query = query.filter(AuditLog.created_at < e_dt)

    rows = query.order_by(AuditLog.created_at.desc(), AuditLog.id.desc()).all()
    parsed_all = [parse_cart_void_audit_row(r) for r in rows]

    # Perkaya nama lengkap kasir dari tabel users jika ada
    uids = {p["cashier_id"] for p in parsed_all if p.get("cashier_id") is not None}
    user_map = {}
    if uids:
        for u in db.query(User).filter(User.id.in_(uids)).all():
            user_map[u.id] = u
    cashiers_seen = {}
    reasons_seen = set(POS_CART_VOID_REASON_PRESETS)
    for p in parsed_all:
        u = user_map.get(p.get("cashier_id"))
        if u and (not p["cashier_name"] or p["cashier_name"] == p["cashier_username"]):
            p["cashier_name"] = u.full_name or u.username
        ckey = p.get("cashier_username") or ""
        if ckey and ckey != "-":
            cashiers_seen[ckey] = {
                "id": p.get("cashier_id"),
                "username": ckey,
                "full_name": p.get("cashier_name") or ckey,
            }
        if p.get("reason") and p["reason"] != "-":
            reasons_seen.add(p["reason"])

    filtered = parsed_all
    if action and action.strip():
        act_u = action.strip().upper()
        filtered = [p for p in filtered if p["action"] == act_u]
    if cashier_id is not None:
        filtered = [p for p in filtered if p.get("cashier_id") == cashier_id]
    if cashier_username and cashier_username.strip():
        cu_l = cashier_username.strip().lower()
        filtered = [p for p in filtered if (p.get("cashier_username") or "").lower() == cu_l]
    if reason and reason.strip():
        r_clean = reason.strip().lower()
        std_presets = {x.lower() for x in POS_CART_VOID_REASON_PRESETS[:-1]}
        if r_clean == "lainnya":
            filtered = [
                p for p in filtered
                if (p.get("reason") or "").strip().lower() not in std_presets
                or "lainnya" in (p.get("reason") or "").lower()
            ]
        else:
            filtered = [p for p in filtered if r_clean in (p.get("reason") or "").lower()]
    if q and q.strip():
        ql = q.strip().lower()
        filtered = [
            p for p in filtered
            if ql in (p.get("items_summary") or "").lower()
            or ql in (p.get("reason") or "").lower()
            or ql in (p.get("supervisor_name") or "").lower()
            or ql in (p.get("supervisor_username") or "").lower()
            or ql in (p.get("cashier_name") or "").lower()
            or ql in (p.get("cashier_username") or "").lower()
            or ql in (p.get("register_no") or "").lower()
            or any(ql in str(it.get("barcode") or "").lower() or ql in str(it.get("name") or "").lower() for it in p.get("items") or [])
        ]

    total_count = len(filtered)
    summary = {
        "total_events": total_count,
        "total_void_qty": round(sum(float(p.get("void_qty") or 0.0) for p in filtered), 3),
        "total_void_amount": round(sum(float(p.get("void_amount") or 0.0) for p in filtered), 2),
        "unique_cashiers": len({p.get("cashier_username") for p in filtered if p.get("cashier_username") and p["cashier_username"] != "-"}),
    }

    eff_limit = int(limit or 25)
    offset = (int(page) - 1) * eff_limit
    page_items = filtered[offset:offset + eff_limit]

    # Urutkan opsi alasan: 5 preset dulu lalu alasan kustom lain
    custom_reasons = sorted(r for r in reasons_seen if r not in POS_CART_VOID_REASON_PRESETS)
    ordered_reasons = list(POS_CART_VOID_REASON_PRESETS) + custom_reasons

    return {
        "items": page_items,
        "total": total_count,
        "total_count": total_count,
        "page": int(page),
        "limit": eff_limit,
        "summary": summary,
        "filter_options": {
            "cashiers": sorted(cashiers_seen.values(), key=lambda x: x["full_name"].lower()),
            "reasons": ordered_reasons,
        },
    }


# --- 3D. LAPORAN PENJUALAN PER ITEM / PRODUK (FAST MOVING & ANALISIS MARGIN) ---
@router.get("/transactions/items-summary")
def get_sales_by_items_summary(
    store_id: Optional[int] = None,
    shift_id: Optional[int] = None,
    shift_number: Optional[str] = None,
    customer_id: Optional[int] = None,
    customer_name: Optional[str] = None,
    category_id: Optional[int] = None,
    category_name: Optional[str] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    payment_method: Optional[str] = None,
    sort_by: Optional[str] = "qty",
    sort_dir: Optional[str] = "desc",
    q: Optional[str] = None,
    page: Optional[int] = Query(None, ge=1, description="Nomor halaman (1-based)"),
    limit: Optional[int] = Query(None, ge=1, le=500, description="Jumlah data per halaman (maksimal 500)"),
    current_user: User = Depends(require_permission(["report_sales", "pos_history"])),
    db: Session = Depends(get_db)
):
    """
    Mengambil data agregasi penjualan per barang (Fast Moving & Margin Analysis).
    Menghitung Jumlah Struk, Total Qty, Net Sales, HPP Modal, Margin Sales (Rp), Margin (%),
    serta metrik ritel harian: STD (Sales Transaction per Day) dan SPD (Sales per Day).
    """
    store_id = resolve_scoped_store_id(current_user, store_id)
    can_view_cost = any(
        has_permission(current_user, k)
        for k in ("report_sales", "report_financial", "master_products_price")
    )
    # TAHAP 1: Subquery agregasi transaksi per product_id (GROUP BY hanya pada kolom integer product_id)
    sub_query = db.query(
        TransactionDetail.product_id.label("product_id"),
        func.sum(TransactionDetail.qty).label("total_qty"),
        func.count(func.distinct(Transaction.id)).label("total_trxs"),
        func.coalesce(func.sum(TransactionDetail.discount_amount), 0.0).label("total_discount"),
        func.coalesce(func.sum(TransactionDetail.subtotal), 0.0).label("total_sales"),
        func.coalesce(func.sum(ex_tax_line_revenue_expr(TransactionDetail)), 0.0).label("total_net_ex_tax"),
        func.coalesce(func.sum(TransactionDetail.tax_amount), 0.0).label("total_tax"),
        func.coalesce(func.sum(TransactionDetail.tax_base), 0.0).label("total_dpp"),
        func.coalesce(func.sum(inclusive_aware_line_gross_expr(TransactionDetail)), 0.0).label("total_with_tax"),
        func.coalesce(func.sum(TransactionDetail.line_cost), 0.0).label("raw_line_cost")
    ).join(
        Transaction, TransactionDetail.transaction_id == Transaction.id
    ).outerjoin(
        User, Transaction.user_id == User.id
    ).outerjoin(
        Customer, Transaction.customer_id == Customer.id
    ).outerjoin(
        ShiftLog, Transaction.shift_id == ShiftLog.id
    ).filter(
        TransactionDetail.product_id.isnot(None)
    )

    if store_id:
        sub_query = sub_query.filter(Transaction.store_id == store_id)
    if shift_id:
        sub_query = sub_query.filter(Transaction.shift_id == shift_id)
    elif shift_number and shift_number != "Semua Shift":
        sub_query = sub_query.filter(ShiftLog.shift_number == shift_number)
    if customer_id:
        sub_query = sub_query.filter(Transaction.customer_id == customer_id)
    elif customer_name and customer_name != "Semua Pelanggan":
        sub_query = sub_query.filter(or_(Customer.name == customer_name, Transaction.customer_name == customer_name))
    if payment_method and payment_method != "ALL":
        sub_query = sub_query.filter(Transaction.payment_method == payment_method)

    sub_query = sub_query.filter(Transaction.status != "VOID")

    # Hitung jumlah hari periode (period_days) untuk metrik ritel harian STD dan SPD
    period_days = 1
    if not shift_id:
        if start_date:
            try:
                sd = datetime.strptime(start_date.strip(), "%Y-%m-%d")
            except ValueError:
                raise HTTPException(status_code=400, detail="Format start_date harus YYYY-MM-DD")
            sub_query = sub_query.filter(Transaction.created_at >= datetime.combine(sd.date(), datetime.min.time()))
            if end_date:
                try:
                    ed = datetime.strptime(end_date.strip(), "%Y-%m-%d")
                except ValueError:
                    raise HTTPException(status_code=400, detail="Format end_date harus YYYY-MM-DD")
                sub_query = sub_query.filter(Transaction.created_at <= datetime.combine(ed.date(), datetime.max.time()))
                period_days = max(1, (ed.date() - sd.date()).days + 1)
            else:
                period_days = max(1, (today_wib() - sd.date()).days + 1)
        elif end_date:
            try:
                ed = datetime.strptime(end_date.strip(), "%Y-%m-%d")
            except ValueError:
                raise HTTPException(status_code=400, detail="Format end_date harus YYYY-MM-DD")
            sub_query = sub_query.filter(Transaction.created_at <= datetime.combine(ed.date(), datetime.max.time()))

    # Buat subquery agregasi (CTE style)
    item_sales = sub_query.group_by(TransactionDetail.product_id).subquery("item_sales")

    c_cogs = case(
        (item_sales.c.raw_line_cost > 0, item_sales.c.raw_line_cost),
        else_=item_sales.c.total_qty * func.coalesce(Product.buy_price, 0.0)
    )

    # TAHAP 2: Join hasil agregasi ringan dengan master Product & Category
    query = db.query(
        item_sales.c.product_id,
        func.coalesce(Product.barcode, "-").label("barcode"),
        func.coalesce(Product.name, "Produk").label("product_name"),
        func.coalesce(Category.name, "-").label("category_name"),
        func.coalesce(Product.unit, "PCS").label("unit"),
        func.coalesce(Product.buy_price, 0.0).label("buy_price"),
        item_sales.c.total_qty,
        item_sales.c.total_trxs,
        item_sales.c.total_discount,
        item_sales.c.total_sales,
        item_sales.c.total_net_ex_tax,
        item_sales.c.total_tax,
        item_sales.c.total_dpp,
        item_sales.c.total_with_tax,
        c_cogs.label("total_cogs")
    ).join(
        Product, item_sales.c.product_id == Product.id
    ).outerjoin(
        Category, Product.category_id == Category.id
    )

    # Filter Kategori (ID atau Nama)
    if category_id:
        query = query.filter(Product.category_id == category_id)
    elif category_name and category_name != "Semua Kategori":
        query = query.filter(Category.name == category_name)

    if q and q.strip():
        search_kw = f"%{q.strip()}%"
        query = query.filter(
            or_(
                Product.barcode.ilike(search_kw),
                Product.name.ilike(search_kw),
                Category.name.ilike(search_kw)
            )
        )

    # TAHAP 3: Pengurutan & paginasi dipindahkan ke SQL. Kolom total memakai window
    # function MySQL 8 (SUM() OVER ()) sehingga total & baris halaman aktif diperoleh
    # dari SATU kali agregasi - tidak perlu `query.all()` menarik seluruh grup item ke
    # RAM Python, dan tidak perlu query kedua hanya untuk menjumlahkan total.
    is_desc = (sort_dir.lower() != "asc") if sort_dir else True
    s_col = (sort_by or "qty").lower()
    c_qty = func.coalesce(item_sales.c.total_qty, 0)
    c_sales = func.coalesce(item_sales.c.total_sales, 0.0)
    c_net_ex_tax = func.coalesce(item_sales.c.total_net_ex_tax, 0.0)
    c_margin = c_net_ex_tax - c_cogs
    c_margin_pct = case((c_net_ex_tax > 0, (c_margin / c_net_ex_tax) * 100.0), else_=0.0)

    def _dir(expr):
        return desc(expr) if is_desc else expr.asc()

    if s_col in ("sales", "omset", "revenue", "gross_sales", "total_sales"):
        order_exprs = [_dir(c_sales), _dir(c_qty)]
    elif s_col in ("net_sales", "dpp", "total_dpp"):
        c_dpp = func.coalesce(item_sales.c.total_dpp, 0.0)
        order_exprs = [_dir(c_dpp), _dir(c_qty)]
    elif s_col in ("tax", "ppn", "total_tax"):
        c_tax = func.coalesce(item_sales.c.total_tax, 0.0)
        order_exprs = [_dir(c_tax), _dir(c_qty)]
    elif s_col in ("cogs", "total_cogs", "hpp") and can_view_cost:
        order_exprs = [_dir(c_cogs), _dir(c_qty)]
    elif s_col in ("margin", "margin_sales", "margin_amount") and can_view_cost:
        order_exprs = [_dir(c_margin), _dir(c_sales)]
    elif s_col in ("margin_pct", "margin_percent") and can_view_cost:
        order_exprs = [_dir(c_margin_pct), _dir(c_margin)]
    elif s_col in ("trxs", "struk"):
        order_exprs = [_dir(item_sales.c.total_trxs), _dir(c_qty)]
    elif s_col == "std":
        # std = total_trxs / period_days; period_days konstan positif sehingga
        # urutan identik dengan total_trxs (menghindari pembagian di SQL).
        order_exprs = [_dir(item_sales.c.total_trxs), _dir(item_sales.c.total_trxs)]
    elif s_col == "spd":
        # spd = total_sales / period_days -> urutan identik dengan total_sales
        order_exprs = [_dir(c_sales), _dir(c_sales)]
    else:  # Default "qty"
        order_exprs = [_dir(c_qty), _dir(c_sales)]

    # product_id sebagai penentu urutan terakhir agar hasil paginasi deterministik
    order_exprs.append(item_sales.c.product_id.asc())

    if page is not None:
        eff_limit = limit or 50
        page_offset = (page - 1) * eff_limit
    elif limit is not None and limit > 0:
        eff_limit = limit
        page_offset = 0
    else:
        eff_limit = None
        page_offset = 0

    page_query = query.add_columns(
        func.count(item_sales.c.product_id).over().label("w_rows"),
        func.sum(item_sales.c.total_sales).over().label("w_sales"),
        func.sum(item_sales.c.total_net_ex_tax).over().label("w_net_ex_tax"),
        func.sum(item_sales.c.total_tax).over().label("w_tax"),
        func.sum(item_sales.c.total_dpp).over().label("w_dpp"),
        func.sum(item_sales.c.total_with_tax).over().label("w_with_tax"),
        func.sum(item_sales.c.total_discount).over().label("w_discount"),
        func.sum(item_sales.c.total_qty).over().label("w_qty"),
        func.sum(c_cogs).over().label("w_cogs"),
    ).order_by(*order_exprs)

    if eff_limit is not None:
        page_query = page_query.offset(page_offset).limit(eff_limit)
    page_rows = page_query.all()

    # Total diambil dari kolom window pada baris pertama (nilai window identik untuk
    # semua baris, jadi cukup dibaca satu kali). Halaman yang kosong karena OFFSET
    # melewati data terakhir tidak punya baris untuk dibaca, sehingga total diambil
    # dari satu query aggregate terpisah pada kasus langka itu saja.
    if page_rows:
        _w = page_rows[0]
        total_count = int(_w.w_rows or 0)
        grand_sales_float = float(_w.w_sales or 0.0)
        grand_net_ex_tax_float = float(_w.w_net_ex_tax or 0.0)
        grand_tax_float = float(_w.w_tax or 0.0)
        grand_dpp_float = float(_w.w_dpp or 0.0)
        grand_with_tax_float = float(_w.w_with_tax or 0.0)
        grand_discount_float = float(_w.w_discount or 0.0)
        grand_cogs_float = float(_w.w_cogs or 0.0)
        grand_qty_int = format_qty(_w.w_qty or 0)
    else:
        totals_row = query.with_entities(
            func.count(item_sales.c.product_id).label("t_rows"),
            func.coalesce(func.sum(item_sales.c.total_sales), 0.0).label("t_sales"),
            func.coalesce(func.sum(item_sales.c.total_net_ex_tax), 0.0).label("t_net_ex_tax"),
            func.coalesce(func.sum(item_sales.c.total_tax), 0.0).label("t_tax"),
            func.coalesce(func.sum(item_sales.c.total_dpp), 0.0).label("t_dpp"),
            func.coalesce(func.sum(item_sales.c.total_with_tax), 0.0).label("t_with_tax"),
            func.coalesce(func.sum(item_sales.c.total_discount), 0.0).label("t_discount"),
            func.coalesce(func.sum(item_sales.c.total_qty), 0).label("t_qty"),
            func.coalesce(
                func.sum(c_cogs), 0.0
            ).label("t_cogs"),
        ).one()
        total_count = int(totals_row.t_rows or 0)
        grand_sales_float = float(totals_row.t_sales or 0.0)
        grand_net_ex_tax_float = float(totals_row.t_net_ex_tax or 0.0)
        grand_tax_float = float(totals_row.t_tax or 0.0)
        grand_dpp_float = float(totals_row.t_dpp or 0.0)
        grand_with_tax_float = float(totals_row.t_with_tax or 0.0)
        grand_discount_float = float(totals_row.t_discount or 0.0)
        grand_cogs_float = float(totals_row.t_cogs or 0.0)
        grand_qty_int = format_qty(totals_row.t_qty or 0)
    grand_gross_sales_float = round(grand_sales_float + grand_discount_float, 2)


    results_all = []
    for r in page_rows:
        t_qty = format_qty(r.total_qty or 0, getattr(r, 'unit', None))
        t_sales = float(r.total_sales or 0.0)
        t_disc = float(r.total_discount or 0.0)
        t_gross = round(t_sales + t_disc, 2)
        t_trxs = int(r.total_trxs or 0)
        t_cogs = float(r.total_cogs or 0.0) if can_view_cost else 0.0
        buy_p = float(r.buy_price or 0.0) if can_view_cost else 0.0
        t_tax = float(r.total_tax or 0.0)
        t_dpp = float(r.total_dpp or 0.0)
        net_sales = float(r.total_net_ex_tax or 0.0)
        margin_amt = round(net_sales - t_cogs, 2) if can_view_cost else 0.0
        margin_pct = round((margin_amt / net_sales * 100.0), 2) if (can_view_cost and net_sales > 0) else 0.0
        avg_price = round(t_sales / t_qty, 2) if t_qty > 0 else 0.0
        std_val = round(t_trxs / period_days, 2)
        spd_val = round(t_sales / period_days, 2)
        contrib_pct = round((t_sales / grand_sales_float * 100.0), 2) if grand_sales_float > 0 else 0.0

        results_all.append({
            "product_id": r.product_id,
            "barcode": r.barcode,
            "product_name": r.product_name,
            "category_name": r.category_name,
            "unit": r.unit,
            "buy_price": buy_p,
            "total_qty": t_qty,
            "total_trxs": t_trxs,
            "avg_price": avg_price,
            "total_discount": t_disc,
            "gross_sales": t_gross,
            "total_sales": t_sales,
            "total_revenue": t_sales,
            "total_tax": t_tax,
            "total_dpp": t_dpp,
            "net_sales": net_sales,
            "total_cogs": t_cogs,
            "margin_amount": margin_amt,
            "margin_percent": margin_pct,
            "std": std_val,
            "spd": spd_val,
            "contribution_pct": contrib_pct
        })

    if not can_view_cost:
        grand_cogs_float = 0.0
    grand_margin_float = round(grand_net_ex_tax_float - grand_cogs_float, 2) if can_view_cost else 0.0

    # Hitung total struk & pelanggan unik yang relevan dengan filter (kecualikan nota VOID)
    tx_base = db.query(Transaction).outerjoin(
        Customer, Transaction.customer_id == Customer.id
    ).outerjoin(
        ShiftLog, Transaction.shift_id == ShiftLog.id
    ).filter(
        or_(Transaction.status.is_(None), Transaction.status != "VOID")
    )
    if store_id:
        tx_base = tx_base.filter(Transaction.store_id == store_id)
    if shift_id:
        tx_base = tx_base.filter(Transaction.shift_id == shift_id)
    elif shift_number and shift_number != "Semua Shift":
        tx_base = tx_base.filter(ShiftLog.shift_number == shift_number)
    if customer_id:
        tx_base = tx_base.filter(Transaction.customer_id == customer_id)
    elif customer_name and customer_name != "Semua Pelanggan":
        tx_base = tx_base.filter(or_(Customer.name == customer_name, Transaction.customer_name == customer_name))
    if payment_method and payment_method != "ALL":
        tx_base = tx_base.filter(Transaction.payment_method == payment_method)
    if not shift_id:
        if start_date:
            try:
                sd = datetime.strptime(start_date.strip(), "%Y-%m-%d")
            except ValueError:
                raise HTTPException(status_code=400, detail="Format start_date harus YYYY-MM-DD")
            tx_base = tx_base.filter(Transaction.created_at >= datetime.combine(sd.date(), datetime.min.time()))
            if end_date:
                try:
                    ed = datetime.strptime(end_date.strip(), "%Y-%m-%d")
                except ValueError:
                    raise HTTPException(status_code=400, detail="Format end_date harus YYYY-MM-DD")
                tx_base = tx_base.filter(Transaction.created_at <= datetime.combine(ed.date(), datetime.max.time()))
        elif end_date:
            try:
                ed = datetime.strptime(end_date.strip(), "%Y-%m-%d")
            except ValueError:
                raise HTTPException(status_code=400, detail="Format end_date harus YYYY-MM-DD")
            tx_base = tx_base.filter(Transaction.created_at <= datetime.combine(ed.date(), datetime.max.time()))

    if category_id or (category_name and category_name != "Semua Kategori") or (q and q.strip()):
        tx_base = tx_base.join(
            TransactionDetail, TransactionDetail.transaction_id == Transaction.id
        ).outerjoin(
            Product, TransactionDetail.product_id == Product.id
        ).outerjoin(
            Category, Product.category_id == Category.id
        )
        if category_id:
            tx_base = tx_base.filter(Product.category_id == category_id)
        elif category_name and category_name != "Semua Kategori":
            tx_base = tx_base.filter(Category.name == category_name)
        if q and q.strip():
            search_kw = f"%{q.strip()}%"
            tx_base = tx_base.filter(
                or_(
                    Product.barcode.ilike(search_kw),
                    Product.name.ilike(search_kw),
                    Category.name.ilike(search_kw)
                )
            )

    tx_agg = tx_base.with_entities(
        func.count(func.distinct(Transaction.id)).label("tot_trxs"),
        func.count(func.distinct(func.coalesce(Customer.name, Transaction.customer_name, "Umum"))).label("unique_cust")
    ).first()

    distinct_trxs_int = int(tx_agg.tot_trxs or 0) if tx_agg else 0
    unique_cust_int = int(tx_agg.unique_cust or 0) if tx_agg else 0
    avg_margin_pct = round((grand_margin_float / grand_net_ex_tax_float * 100.0), 2) if (can_view_cost and grand_net_ex_tax_float > 0) else 0.0
    period_spd = round(grand_sales_float / period_days, 2)
    period_std = round(distinct_trxs_int / period_days, 2)

    if page is not None:
        total_pages = max(1, (total_count + eff_limit - 1) // eff_limit)
        return {
            "total_count": total_count,
            "page": page,
            "limit": eff_limit,
            "total_pages": total_pages,
            "gross_sales": grand_gross_sales_float,
            "grand_total_gross_sales": grand_gross_sales_float,
            "total_discount": grand_discount_float,
            "grand_total_discount": grand_discount_float,
            "total_sales": grand_sales_float,
            "grand_total_sales": grand_sales_float,
            "total_revenue": grand_sales_float,
            "grand_total_revenue": grand_sales_float,
            "total_cogs": grand_cogs_float,
            "grand_total_cogs": grand_cogs_float,
            "total_margin": grand_margin_float,
            "grand_total_margin": grand_margin_float,
            "margin_percent": avg_margin_pct,
            "avg_margin_pct": avg_margin_pct,
            "total_qty": grand_qty_int,
            "total_trxs": distinct_trxs_int,
            "unique_customers": unique_cust_int,
            "period_days": period_days,
            "period_spd": period_spd,
            "period_std": period_std,
            "total_tax": grand_tax_float,
            "grand_total_tax": grand_tax_float,
            "total_dpp": grand_dpp_float,
            "grand_total_dpp": grand_dpp_float,
            "net_sales": round(grand_net_ex_tax_float, 2),
            "grand_total_net_sales": round(grand_net_ex_tax_float, 2),
            "total_with_tax": round(grand_with_tax_float, 2),
            "grand_total_with_tax": round(grand_with_tax_float, 2),
            "items": results_all
        }
    return results_all


# --- 4. STRUK TRANSAKSI SPESIFIK ---
@router.get("/transactions/{transaction_no}")
def get_transaction_receipt(
    transaction_no: str,
    current_user: User = Depends(require_permission(["pos", "pos_history", "report_sales"])),
    db: Session = Depends(get_db)
):
    t = db.query(Transaction).options(
        selectinload(Transaction.details).joinedload(TransactionDetail.product),
        selectinload(Transaction.payments),
        joinedload(Transaction.customer),
        joinedload(Transaction.user),
        joinedload(Transaction.store),
        joinedload(Transaction.shift)
    ).filter(Transaction.transaction_no == transaction_no).first()
    if not t:
        raise HTTPException(status_code=404, detail="Transaksi tidak ditemukan")

    enforce_store_access(current_user, t.store_id, "Akses ditolak: Anda tidak memiliki izin mengakses data transaksi cabang lain!")

    # Hitung akumulasi retur yang sudah pernah diselesaikan untuk transaksi ini
    ret_rows = (
        db.query(
            SalesReturnDetail.product_id,
            func.coalesce(func.sum(SalesReturnDetail.return_qty), 0).label("returned_qty")
        )
        .join(SalesReturn, SalesReturn.id == SalesReturnDetail.return_id)
        .filter(
            SalesReturn.transaction_id == t.id,
            SalesReturn.status != "CANCELLED"
        )
        .group_by(SalesReturnDetail.product_id)
        .all()
    )
    ret_map = {r.product_id: to_decimal(r.returned_qty) for r in ret_rows}

    sum_line_disc = sum(to_decimal(getattr(d, "discount_amount", 0.0) or 0.0) for d in t.details)
    header_disc = to_decimal(getattr(t, "discount_promo", 0.0) or 0.0)
    unallocated_cart_disc = max(ZERO_MONEY, header_disc - sum_line_disc)
    sum_line_after_item_disc = sum(
        max(ZERO_MONEY, (to_decimal(d.qty) * to_decimal(d.sell_price or 0.0)) - to_decimal(getattr(d, "discount_amount", 0.0) or 0.0))
        for d in t.details
    )
    trx_net_items = max(ZERO_MONEY, to_decimal(t.subtotal or 0.0) - header_disc)
    reward_tax_sum = sum(
        (to_decimal(getattr(d, "tax_amount", 0.0) or 0.0) for d in t.details if getattr(d, "is_reward", False)),
        ZERO_MONEY
    )
    is_exclusive_tax_trx = (
        to_decimal(t.tax or 0.0) > ZERO_MONEY
        and to_decimal(t.grand_total or 0.0) > (trx_net_items + reward_tax_sum + Decimal("1.00"))
    )

    items = []
    for d in t.details:
        d_qty = to_decimal(d.qty) if (d.qty and d.qty > 0) else Decimal("1.000")
        d_sell = to_decimal(d.sell_price or 0.0)
        d_disc = to_decimal(d.discount_amount or 0.0)
        d_net_sub = max(ZERO_MONEY, (d_qty * d_sell) - d_disc)
        d_net_unit = quantize_money(d_net_sub / d_qty)
        alloc_cart_disc = (
            quantize_money(unallocated_cart_disc * (d_net_sub / sum_line_after_item_disc))
            if (unallocated_cart_disc > ZERO_MONEY and sum_line_after_item_disc > ZERO_MONEY)
            else ZERO_MONEY
        )
        d_ref_sub = max(ZERO_MONEY, d_net_sub - alloc_cart_disc)
        d_tax_amt = to_decimal(getattr(d, "tax_amount", 0.0) or 0.0)
        if is_exclusive_tax_trx and not getattr(d, "is_reward", False) and d_tax_amt > ZERO_MONEY:
            d_ref_sub = quantize_money(d_ref_sub + d_tax_amt)
        d_ref_unit = quantize_money(d_ref_sub / d_qty)
        p_name = d.product.name if d.product else "Produk"
        item_ret = ret_map.get(d.product_id, Decimal("0.000"))
        d_orig_qty = to_decimal(d.qty) if (d.qty and d.qty > 0) else Decimal("0.000")
        item_rem = max(Decimal("0.000"), d_orig_qty - item_ret)

        items.append({
            "product_id": d.product_id,
            "name": p_name,
            "product_name": p_name,
            "barcode": d.product.barcode if (d.product and d.product.barcode) else "-",
            "unit": d.product.unit if (d.product and d.product.unit) else "PCS",
            "rack_shelf_id": d.rack_shelf_id,
            "qty": d.qty,
            "returned_qty": float(item_ret),
            "remaining_qty": float(item_rem),
            "sell_price": float(d.sell_price),
            "price": float(d_net_unit),
            "net_unit_price": float(d_net_unit),
            "refundable_unit_price": float(d_ref_unit),
            "discount": float(d.discount_amount or 0.0),
            "subtotal": float(d.subtotal),
            "tax_rate": float(getattr(d, "tax_rate", 0.0) or 0.0),
            "tax_base": float(getattr(d, "tax_base", 0.0) or 0.0),
            "tax_amount": float(getattr(d, "tax_amount", 0.0) or 0.0),
            "promo_tag": f"Grosir ({getattr(getattr(t, 'customer', None), 'tier', None).value if getattr(getattr(t, 'customer', None), 'tier', None) else 'Member'})" if (d.product and d.sell_price and float(d.sell_price) < float(d.product.sell_price)) else "",
            "is_wholesale": bool(d.product and d.sell_price and float(d.sell_price) < float(d.product.sell_price)),
            "normal_price": float(d.product.sell_price) if d.product and d.product.sell_price else float(d.sell_price),
        })

    split_payments_out = [
        {
            "payment_method": sp.payment_method.value if hasattr(sp.payment_method, "value") else str(sp.payment_method),
            "amount": float(sp.amount or 0.0),
            "pay_amount": float(sp.pay_amount or 0.0),
            "reference_no": sp.reference_no
        }
        for sp in getattr(t, "payments", []) or []
    ]
    cust_obj = getattr(t, "customer", None)
    pts_balance = int(cust_obj.points_balance or 0) if cust_obj else 0
    pts_redeemed = int(getattr(t, "points_redeemed", 0) or 0)
    if pts_redeemed <= 0:
        pts_redeemed = int(extract_transaction_point_paid(t))
    if getattr(t, "points_earned", None) is not None and (int(t.points_earned or 0) > 0 or pts_redeemed > 0 or t.payment_method == PaymentMethodEnum.POINT):
        pts_earned = int(t.points_earned or 0)
    elif cust_obj:
        eligible_amt = max(ZERO_MONEY, to_decimal(t.grand_total or 0) - extract_transaction_point_paid(t))
        spend_ratio = max(100.0, float(getattr(cust_obj, "spend_per_point", 1000.0) or 1000.0))
        pts_earned = calculate_loyalty_points(eligible_amt, spend_ratio)
    else:
        pts_earned = 0

    calc_item_tax = round(sum(float(it.get("tax_amount", 0.0) or 0.0) for it in items), 2)
    calc_item_dpp = round(sum(float(it.get("tax_base", 0.0) or 0.0) for it in items), 2)
    final_tax = float(t.tax or 0.0) if float(t.tax or 0.0) > 0 else calc_item_tax
    final_dpp = float(t.dpp or 0.0) if float(t.dpp or 0.0) > 0 else calc_item_dpp

    return {
        "id": t.id,
        "transaction_no": t.transaction_no,
        "created_at": t.created_at.strftime("%Y-%m-%d %H:%M:%S"),
        "cashier_name": t.user.full_name if t.user else "-",
        "shift_id": t.shift_id,
        "shift_number": t.shift.shift_number if t.shift else "-",
        "store_name": t.store.name if t.store else "TOKOKU",
        "customer_name": t.customer_name,
        "customer_id": t.customer_id,
        "points_earned": pts_earned,
        "points_redeemed": pts_redeemed,
        "points_balance": pts_balance,
        "items": items,
        "subtotal": float(t.subtotal),
        "discount_promo": float(t.discount_promo),
        "dpp": final_dpp,
        "tax": final_tax,
        "tax_amount": final_tax,
        "tax_on_rewards": float(_tax_on_rewards_from_details(t.details)),
        "grand_total": float(t.grand_total),
        "price_includes_tax": bool(getattr(settings, "PRICE_INCLUDES_TAX", False)),
        "payment_method": t.payment_method.value,
        "pay_amount": float(t.pay_amount),
        "change_amount": float(t.change_amount),
        "reference_no": t.reference_no,
        "split_payments": split_payments_out,
        "status": t.status,
        "total_tier_savings": round(sum(((float(it.get("normal_price", 0)) - float(it.get("sell_price", 0))) * float(it.get("qty", 1))) for it in items if it.get("is_wholesale")), 2)
    }

# --- 5. RETUR PENJUALAN KONSUMEN (SALES RETURN) ---
@router.post("/return")
def pos_sales_return(
    payload: POSReturnSchema,
    current_user: User = Depends(require_permission("pos_return")),
    db: Session = Depends(get_db)
):
    """
    ⚡ INV-006 / RET-002: Endpoint resmi retur penjualan konsumen POS dengan SSOT
    dokumen `sales_returns` + `sales_return_details` (pola sama dengan purchase_returns):
    - Validasi nota transaksi asal & batas kuantitas pembelian asli
    - Persistensi dokumen SalesReturn (return_no SRET-YYYYMMDD-XXXX) + detail per item
    - Pessimistic Row-level lock ProductStock (with_for_update)
    - Penambahan kembali stok fisik toko
    - Pencatatan StockMovement resmi (SALES_RETURN, reference_no = return_no)
    - Penyesuaian akumulasi omset Shift kasir secara atomik
    - Proteksi Idempotency (single-writer koncurrent)
    """
    # RET-002: Idempotency Protection (evaluasi awal sebelum validasi state)
    if payload.idempotency_key:
        existing_sr = db.query(SalesReturn).filter(
            SalesReturn.idempotency_key == payload.idempotency_key
        ).first()
        if existing_sr:
            enforce_store_access(current_user, existing_sr.store_id)
            if payload.store_id and existing_sr.store_id != payload.store_id:
                raise HTTPException(
                    status_code=409,
                    detail="Idempotency key sudah digunakan oleh dokumen retur pada cabang lain!"
                )
            return {
                "message": f"Retur Penjualan '{existing_sr.return_no}' telah diproses sebelumnya (Idempotent Resolution).",
                "id": existing_sr.id,
                "return_no": existing_sr.return_no
            }

    if not payload.items:
        raise HTTPException(status_code=400, detail="Daftar item retur tidak boleh kosong!")

    # 1. Validasi transaksi asal
    trx = db.query(Transaction).options(
        joinedload(Transaction.details),
        selectinload(Transaction.payments),
    ).filter(
        Transaction.transaction_no == payload.transaction_no
    ).first()
    if not trx:
        raise HTTPException(status_code=404, detail=f"Transaksi '{payload.transaction_no}' tidak ditemukan!")
    enforce_store_access(current_user, trx.store_id, "Akses ditolak: Transaksi asal berasal dari cabang toko lain!")
    if (trx.status or "").upper() == "VOID":
        raise HTTPException(
            status_code=400,
            detail=f"Transaksi '{payload.transaction_no}' sudah dibatalkan (VOID) dan tidak dapat diretur!"
        )

    # Pemetaan daftar baris detail per product_id (mendukung BOGO & multi-rak untuk produk yang sama)
    details_by_prod: Dict[int, List[TransactionDetail]] = {}
    for d in trx.details:
        details_by_prod.setdefault(d.product_id, []).append(d)
    for plist in details_by_prod.values():
        plist.sort(key=lambda d: (1 if getattr(d, "is_reward", False) else 0, getattr(d, "id", 0) or 0))
    purchased_qty_by_prod: Dict[int, Decimal] = {
        pid: sum((to_decimal(d.qty or 0) for d in plist), Decimal("0.000"))
        for pid, plist in details_by_prod.items()
    }

    # Akumulasi kuantitas retur yang diminta per product_id untuk mencegah manipulasi multi-item duplikat
    requested_qty_by_prod: Dict[int, Decimal] = {}
    for itm in payload.items:
        if itm.qty <= 0:
            raise HTTPException(status_code=400, detail="Jumlah retur harus lebih dari 0!")
        requested_qty_by_prod[itm.product_id] = requested_qty_by_prod.get(itm.product_id, Decimal("0.000")) + to_decimal(itm.qty)

    # ⚡ AUDIT-M3 / K1: Hitung riwayat retur kumulatif yang sudah pernah diproses untuk transaksi ini
    already_returned_rows = (
        db.query(
            SalesReturnDetail.product_id,
            func.coalesce(func.sum(SalesReturnDetail.return_qty), 0).label("returned_qty")
        )
        .join(SalesReturn, SalesReturn.id == SalesReturnDetail.return_id)
        .filter(
            SalesReturn.transaction_id == trx.id,
            SalesReturn.status != "CANCELLED"
        )
        .group_by(SalesReturnDetail.product_id)
        .all()
    )
    already_returned_map = {r.product_id: to_decimal(r.returned_qty) for r in already_returned_rows}

    for prod_id, req_qty in requested_qty_by_prod.items():
        if prod_id not in details_by_prod:
            raise HTTPException(
                status_code=400,
                detail=f"Produk ID #{prod_id} tidak terdapat pada transaksi '{payload.transaction_no}'!"
            )
        total_purchased = purchased_qty_by_prod[prod_id]
        already_ret = already_returned_map.get(prod_id, Decimal("0.000"))
        remaining = total_purchased - already_ret
        if remaining <= Decimal("0.000"):
            raise HTTPException(
                status_code=400,
                detail=f"Produk ID #{prod_id} pada transaksi '{payload.transaction_no}' sudah diretur seluruhnya ({already_ret}/{total_purchased})!"
            )
        if req_qty > remaining:
            raise HTTPException(
                status_code=400,
                detail=(
                    f"Jumlah retur ({req_qty}) melebihi sisa kuantitas yang dapat diretur ({remaining}) "
                    f"untuk produk ID #{prod_id} (Pembelian: {total_purchased}, Sudah diretur: {already_ret})!"
                )
            )

    # Urutkan item untuk deterministic locking
    sorted_items = sorted(payload.items, key=lambda x: (payload.store_id, x.product_id, x.rack_shelf_id or 0))
    main_reason = "; ".join(sorted({itm.reason for itm in payload.items if itm and itm.reason})) or payload.notes or None

    # ⚡ CONC-005: UNIT-OF-WORK WITH BOUNDED RETRY UNTUK ELIMINASI RACE CONDITION RETURN_NO
    max_retries = 3
    for attempt in range(max_retries):
        try:
            # 2. Validasi & Lock shift kasir aktif
            shift = db.query(ShiftLog).options(joinedload(ShiftLog.store)).filter(
                ShiftLog.id == payload.shift_id,
                ShiftLog.status == ShiftStatusEnum.OPEN
            ).with_for_update().first()
            if not shift:
                db.rollback()
                raise HTTPException(status_code=400, detail="Sesi shift kasir tidak aktif atau sudah ditutup!")

            # 🛡️ Validasi Keterikatan Shift & Toko (SSOT: ShiftLog)
            if shift.store_id != payload.store_id:
                db.rollback()
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Retur ditolak: Cabang toko pada sesi shift kasir (Store #{shift.store_id}) tidak cocok dengan cabang transaksi retur (Store #{payload.store_id})!"
                )

            # Validasi transaksi asal harus berasal dari cabang toko yang sama dengan shift
            if trx.store_id != shift.store_id:
                db.rollback()
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Retur ditolak: Transaksi asal '{trx.transaction_no}' berasal dari cabang #{trx.store_id}, bukan cabang shift #{shift.store_id}!"
                )

            # Shift ownership & penugasan cabang kasir: kasir reguler hanya boleh memproses retur di sesi shift miliknya dan cabang penugasannya
            user_role = (current_user.role.name if current_user.role else "Cashier").lower()
            if user_role not in ("admin", "supervisor"):
                if shift.user_id != current_user.id:
                    db.rollback()
                    raise HTTPException(
                        status_code=status.HTTP_403_FORBIDDEN,
                        detail="Retur ditolak: Sesi shift kasir ini bukan milik akun kasir yang sedang login!"
                    )
                if current_user.warehouse_store_id and current_user.warehouse_store_id != shift.store_id:
                    db.rollback()
                    raise HTTPException(
                        status_code=status.HTTP_403_FORBIDDEN,
                        detail=f"Retur ditolak: Akun kasir ditugaskan di cabang #{current_user.warehouse_store_id}, bukan cabang shift #{shift.store_id}!"
                    )
            enforce_store_access(current_user, shift.store_id, "Retur ditolak: Anda hanya dapat memproses retur di cabang toko Anda sendiri!")

            canonical_store_id = shift.store_id

            # 🛡️ Guard shift lintas hari (stale shift): cegah retur memotong kas shift kemarin sementara GL tercatat hari ini
            if shift.start_time and shift.start_time.date() < today_wib():
                db.rollback()
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=(
                        f"Retur ditolak: Sesi Shift #{shift.shift_number} ({shift.register_no}) dibuka pada tanggal "
                        f"{shift.start_time.strftime('%Y-%m-%d')} (hari sebelumnya). Tutup shift lama dan buka shift hari ini terlebih dahulu!"
                    ),
                )

            # 🛡️ Temuan Kritis 2: Tolak retur jika cabang toko nonaktif
            if shift.store and not shift.store.is_active:
                db.rollback()
                raise HTTPException(
                    status_code=400,
                    detail=f"Transaksi ditolak: Cabang '{shift.store.name}' sedang nonaktif (tutup)!"
                )

            # ⚡ CONC / K1: Kunci baris transaksi asal agar retur konkuren tidak bisa balapan (race condition)
            locked_trx = db.query(Transaction).filter(Transaction.id == trx.id).with_for_update().first()

            # Verifikasi ulang kumulatif di dalam pessimistic lock
            curr_returned_rows = (
                db.query(
                    SalesReturnDetail.product_id,
                    func.coalesce(func.sum(SalesReturnDetail.return_qty), 0).label("returned_qty")
                )
                .join(SalesReturn, SalesReturn.id == SalesReturnDetail.return_id)
                .filter(
                    SalesReturn.transaction_id == trx.id,
                    SalesReturn.status != "CANCELLED"
                )
                .group_by(SalesReturnDetail.product_id)
                .all()
            )
            curr_returned_map = {r.product_id: to_decimal(r.returned_qty) for r in curr_returned_rows}
            for prod_id, req_qty in requested_qty_by_prod.items():
                total_purchased = purchased_qty_by_prod[prod_id]
                curr_ret = curr_returned_map.get(prod_id, Decimal("0.000"))
                curr_remaining = total_purchased - curr_ret
                if req_qty > curr_remaining:
                    db.rollback()
                    raise HTTPException(
                        status_code=400,
                        detail=(
                            f"Jumlah retur ({req_qty}) melebihi sisa kuantitas yang dapat diretur ({curr_remaining}) "
                            f"untuk produk ID #{prod_id}!"
                        )
                    )

            # ⚡ CONC-005: Nomor Dokumen Retur Unik Bebas Benturan (Collision-Free)
            # Timestamp presisi milidetik + store_id + user_id + salt (sama dengan arsitektur trx_no)
            time_ms = int(time.time() * 1000) % 1000
            salt = uuid.uuid4().hex[:4].upper()
            return_no = f"SRET-{now_wib().strftime('%Y%m%d%H%M%S')}-{canonical_store_id}-{current_user.id}-{time_ms:03d}-{salt}"

            new_sr = SalesReturn(
                return_no=return_no,
                idempotency_key=payload.idempotency_key,
                transaction_id=trx.id,
                shift_id=shift.id,
                store_id=canonical_store_id,
                customer_id=trx.customer_id,
                user_id=current_user.id,
                return_date=today_wib(),
                total_amount=0.00,
                reason=main_reason,
                notes=payload.notes or None,
                status="COMPLETED"
            )
            db.add(new_sr)
            db.flush()

            total_refund_amount = ZERO_MONEY
            total_return_tax_amount = ZERO_MONEY
            returned_records = []

            # Hitung proporsi diskon tingkat nota (cart discount) jika belum teralokasi ke baris
            sum_line_disc = sum(to_decimal(getattr(d, "discount_amount", 0.0) or 0.0) for d in trx.details)
            header_disc = to_decimal(getattr(trx, "discount_promo", 0.0) or 0.0)
            unallocated_cart_disc = max(ZERO_MONEY, header_disc - sum_line_disc)
            sum_line_after_item_disc = sum(
                max(ZERO_MONEY, (to_decimal(d.qty) * to_decimal(d.sell_price)) - to_decimal(getattr(d, "discount_amount", 0.0) or 0.0))
                for d in trx.details
            )
            trx_net_items = max(ZERO_MONEY, to_decimal(trx.subtotal or 0.0) - header_disc)
            reward_tax_sum = sum(
                (to_decimal(getattr(d, "tax_amount", 0.0) or 0.0) for d in trx.details if getattr(d, "is_reward", False)),
                ZERO_MONEY
            )
            # Exclusive tax ONLY when grand_total exceeds net items + reward tax (BOGO under inclusive tax adds reward tax to grand_total)
            is_exclusive_tax_trx = (to_decimal(trx.grand_total or 0.0) - trx_net_items - reward_tax_sum) > Decimal("0.05")

            remaining_by_detail = {}
            for prod_id, plist in details_by_prod.items():
                skip_qty = curr_returned_map.get(prod_id, Decimal("0.000"))
                for d in plist:
                    d_qty = to_decimal(d.qty or 0)
                    take_skip = min(d_qty, skip_qty)
                    remaining_by_detail[id(d)] = d_qty - take_skip
                    skip_qty -= take_skip

            # Kunci Customer lebih dulu sebelum ProductStock agar selaras dengan urutan lock pos_checkout (cegah AB-BA deadlock)
            locked_cust = None
            if trx.customer_id:
                locked_cust = db.query(Customer).filter(Customer.id == trx.customer_id).with_for_update().first()

            # Batch-lock ProductStock -> ProductAvgCost dalam urutan kanonik product_id ASC (INV-004)
            ret_pids = sorted({itm.product_id for itm in sorted_items})
            ret_stocks_by_key: Dict[tuple, ProductStock] = {}
            ret_stock_totals: Dict[int, Decimal] = {}
            for i in range(0, len(ret_pids), 500):
                for s in db.query(ProductStock).filter(
                    ProductStock.warehouse_store_id == canonical_store_id,
                    ProductStock.product_id.in_(ret_pids[i:i + 500]),
                ).order_by(ProductStock.product_id.asc(), ProductStock.id.asc()).with_for_update().all():
                    ret_stocks_by_key.setdefault((s.product_id, s.rack_shelf_id), s)
                    ret_stock_totals[s.product_id] = ret_stock_totals.get(s.product_id, Decimal("0.000")) + to_decimal(s.stock_qty)

            pac_cache = prefetch_avg_costs(
                db=db,
                store_id=canonical_store_id,
                product_ids=ret_pids,
                for_update=True,
                stock_totals=ret_stock_totals,
            )
            now_ret = get_now_wib_naive()
            ret_dsb_qty_by_pid: Dict[int, Decimal] = {}

            for ret_idx, itm in enumerate(sorted_items, 1):
                stock_key = (itm.product_id, itm.rack_shelf_id)
                stock_rec = ret_stocks_by_key.get(stock_key)
                itm_qty_dec = to_decimal(itm.qty)
                if stock_rec:
                    stock_rec.stock_qty += itm_qty_dec
                    stock_rec.updated_at = now_ret
                else:
                    stock_rec = ProductStock(
                        product_id=itm.product_id,
                        warehouse_store_id=canonical_store_id,
                        rack_shelf_id=itm.rack_shelf_id,
                        stock_qty=itm_qty_dec
                    )
                    db.add(stock_rec)
                    ret_stocks_by_key[stock_key] = stock_rec

                # Alokasi proporsional lintas baris detail untuk SKU yg sama (baris berbayar dulu, lalu reward/hadiah)
                cand_rows = list(details_by_prod[itm.product_id])
                if itm.rack_shelf_id is not None:
                    cand_rows.sort(key=lambda d: (
                        0 if getattr(d, "rack_shelf_id", None) == itm.rack_shelf_id else 1,
                        1 if getattr(d, "is_reward", False) else 0,
                        getattr(d, "id", 0) or 0,
                    ))

                need_qty = itm_qty_dec
                line_net_subtotal = ZERO_MONEY
                line_tax_base = ZERO_MONEY
                line_tax_amt = ZERO_MONEY
                ret_line_cost = ZERO_MONEY
                orig_tax_rate = ZERO_MONEY

                for detail_rec in cand_rows:
                    if need_qty <= Decimal("0.000"):
                        break
                    avail_det = remaining_by_detail.get(id(detail_rec), Decimal("0.000"))
                    if avail_det <= Decimal("0.000"):
                        continue
                    take_qty = min(need_qty, avail_det)
                    remaining_by_detail[id(detail_rec)] = avail_det - take_qty
                    need_qty -= take_qty

                    orig_qty_dec = to_decimal(detail_rec.qty) if (detail_rec.qty and detail_rec.qty > 0) else Decimal("1.000")
                    gross_unit_price = to_decimal(detail_rec.sell_price)
                    line_after_item_disc = max(
                        ZERO_MONEY,
                        (orig_qty_dec * gross_unit_price) - to_decimal(getattr(detail_rec, "discount_amount", 0.0) or 0.0)
                    )
                    alloc_cart_disc = (
                        quantize_money(unallocated_cart_disc * (line_after_item_disc / sum_line_after_item_disc))
                        if (unallocated_cart_disc > ZERO_MONEY and sum_line_after_item_disc > ZERO_MONEY)
                        else ZERO_MONEY
                    )
                    net_line_total = max(ZERO_MONEY, line_after_item_disc - alloc_cart_disc)
                    line_net_subtotal += quantize_money(net_line_total * take_qty / orig_qty_dec)

                    d_tax_rate = to_decimal(getattr(detail_rec, "tax_rate", 0.0) or 0.0)
                    if d_tax_rate > orig_tax_rate:
                        orig_tax_rate = d_tax_rate
                    if not getattr(detail_rec, "is_reward", False):
                        orig_tax_base = to_decimal(getattr(detail_rec, "tax_base", 0.0) or 0.0)
                        orig_tax_amt = to_decimal(getattr(detail_rec, "tax_amount", 0.0) or 0.0)
                        line_tax_base += quantize_money(orig_tax_base * take_qty / orig_qty_dec)
                        line_tax_amt += quantize_money(orig_tax_amt * take_qty / orig_qty_dec)

                    if detail_rec.unit_cost is not None and detail_rec.unit_cost > Decimal("0"):
                        d_ucost = detail_rec.unit_cost
                    else:
                        pac_fb = pac_cache.get(itm.product_id)
                        d_ucost = (
                            pac_fb.avg_cost
                            if (pac_fb and pac_fb.avg_cost and pac_fb.avg_cost > Decimal("0"))
                            else get_avg_cost(db, canonical_store_id, itm.product_id)
                        )
                    ret_line_cost += quantize_money(take_qty * to_decimal(d_ucost))

                unit_price = quantize_money(line_net_subtotal / itm_qty_dec) if itm_qty_dec > Decimal("0") else ZERO_MONEY
                ret_unit_cost = (ret_line_cost / itm_qty_dec).quantize(Decimal("0.0001")) if itm_qty_dec > Decimal("0") else ZERO_MONEY

                if is_exclusive_tax_trx and line_tax_amt > ZERO_MONEY:
                    line_refund = quantize_money(line_net_subtotal + line_tax_amt)
                else:
                    line_refund = line_net_subtotal

                total_refund_amount += line_refund
                total_return_tax_amount += line_tax_amt

                # Catat StockMovement (SALES_RETURN) - Kuantitas positif karena barang masuk kembali ke toko
                # Detail dokumen SalesReturn (SSOT retur penjualan)
                db.add(SalesReturnDetail(
                    return_id=new_sr.id,
                    product_id=itm.product_id,
                    rack_shelf_id=itm.rack_shelf_id,
                    return_qty=itm_qty_dec,
                    sell_price=unit_price,
                    subtotal=line_net_subtotal,
                    unit_cost=ret_unit_cost,
                    line_cost=ret_line_cost,
                    tax_rate=orig_tax_rate,
                    tax_base=line_tax_base,
                    tax_amount=line_tax_amt,
                    reason=itm.reason or main_reason
                ))

                receive_cost(
                    db=db,
                    store_id=canonical_store_id,
                    product_id=itm.product_id,
                    qty=itm_qty_dec,
                    unit_price=ret_unit_cost,
                    pac_cache=pac_cache,
                )

                mov_no = f"RET-POS-{now_wib().strftime('%Y%m%d%H%M%S%f')[:17]}-{itm.product_id}-{new_sr.id}-{ret_idx}"
                movement = StockMovement(
                    movement_no=mov_no,
                    product_id=itm.product_id,
                    to_store_id=canonical_store_id,
                    to_rack_id=itm.rack_shelf_id,
                    qty=itm_qty_dec,
                    unit_cost=ret_unit_cost,
                    movement_type=MovementTypeEnum.SALES_RETURN,
                    reference_no=return_no,
                    notes=f"Retur Penjualan #{return_no} (Nota #{payload.transaction_no}). Alasan: {itm.reason or payload.notes or '-'}",
                    created_by=current_user.id
                )
                db.add(movement)
                ret_dsb_qty_by_pid[itm.product_id] = ret_dsb_qty_by_pid.get(itm.product_id, Decimal("0.000")) + itm_qty_dec

                returned_records.append({
                    "product_id": itm.product_id,
                    "product_name": detail_rec.product.name if detail_rec.product else f"Produk #{itm.product_id}",
                    "returned_qty": itm.qty,
                    "unit_price": unit_price,
                    "tax_amount": line_tax_amt,
                    "refund_subtotal": line_refund
                })

            # ⚡ Real-time sinkronisasi snapshot DailyStockBalance hari berjalan untuk retur jual (+) (batched)
            if ret_dsb_qty_by_pid:
                try:
                    dsb_pids = sorted(ret_dsb_qty_by_pid.keys())
                    ret_today = today_wib()
                    with db.begin_nested():
                        for i in range(0, len(dsb_pids), 500):
                            for dsb_row in db.query(DailyStockBalance).filter(
                                DailyStockBalance.store_id == canonical_store_id,
                                DailyStockBalance.product_id.in_(dsb_pids[i:i + 500]),
                                DailyStockBalance.balance_date == ret_today,
                            ).order_by(DailyStockBalance.product_id.asc()).with_for_update().all():
                                add_q = ret_dsb_qty_by_pid[dsb_row.product_id]
                                dsb_row.sales_return_qty = to_decimal(dsb_row.sales_return_qty or 0) + add_q
                                dsb_row.total_in_qty = to_decimal(dsb_row.total_in_qty or 0) + add_q
                                dsb_row.closing_qty = to_decimal(dsb_row.closing_qty or 0) + add_q
                                dsb_row.total_cost_value = dsb_row.closing_qty * to_decimal(dsb_row.buy_price or 0)
                                dsb_row.updated_at = now_ret
                except OperationalError:
                    raise
                except Exception as sync_err:
                    logger.exception(f"[POS SYNC] Incremental return snapshot error: {sync_err}")

            new_sr.total_amount = total_refund_amount
            new_sr.tax_amount = total_return_tax_amount

            # Hitung proporsi pengembalian Poin vs Dana Non-Poin (capping anti point-cashout)
            orig_grand_dec = to_decimal(trx.grand_total or 0)
            orig_point_paid = extract_transaction_point_paid(trx, getattr(trx, "payments", None))
            orig_non_point_paid = max(ZERO_MONEY, orig_grand_dec - orig_point_paid)

            prev_ret_stats = db.query(
                func.coalesce(func.sum(SalesReturn.total_amount), 0),
                func.coalesce(func.sum(func.coalesce(SalesReturn.point_refund_amount, 0)), 0),
            ).filter(
                SalesReturn.transaction_id == trx.id,
                SalesReturn.id != new_sr.id,
                SalesReturn.status != "CANCELLED",
            ).first()
            prev_ret_total = to_decimal(prev_ret_stats[0] if prev_ret_stats else 0)
            prev_pt_ret = to_decimal(prev_ret_stats[1] if prev_ret_stats else 0)
            prev_non_pt_ret = max(ZERO_MONEY, prev_ret_total - prev_pt_ret)

            rem_pt_to_restore = max(ZERO_MONEY, orig_point_paid - prev_pt_ret)
            rem_non_pt_refundable = max(ZERO_MONEY, orig_non_point_paid - prev_non_pt_ret)

            point_refund_dec = ZERO_MONEY
            point_refund_pts = 0
            if rem_pt_to_restore > ZERO_MONEY and total_refund_amount > ZERO_MONEY:
                min_pt_needed = max(ZERO_MONEY, total_refund_amount - rem_non_pt_refundable)
                if orig_grand_dec > ZERO_MONEY:
                    raw_pt = quantize_money(total_refund_amount * (orig_point_paid / orig_grand_dec))
                else:
                    raw_pt = rem_pt_to_restore
                clamped_pt = min(rem_pt_to_restore, min(total_refund_amount, max(min_pt_needed, raw_pt)))
                point_refund_pts = int(round(float(clamped_pt)))
                # Pastikan tidak kurang dari min_pt_needed bila ada sisa pecahan
                while Decimal(point_refund_pts) < min_pt_needed and Decimal(point_refund_pts + 1) <= min(rem_pt_to_restore, total_refund_amount):
                    point_refund_pts += 1
                point_refund_dec = quantize_money(Decimal(point_refund_pts))

            cash_refund_dec = max(ZERO_MONEY, quantize_money(total_refund_amount - point_refund_dec))
            new_sr.point_refund_amount = point_refund_dec

            is_sqlite_ret = (db.bind.dialect.name == "sqlite") if db.bind else False
            if is_sqlite_ret and point_refund_dec > ZERO_MONEY:
                db.rollback()
                raise HTTPException(
                    status_code=400,
                    detail="Retur transaksi yang melibatkan Poin Member hanya dapat diproses pada mode ONLINE!"
                )

            # Tentukan metode pengembalian dana / koreksi piutang untuk porsi non-poin
            if cash_refund_dec <= ZERO_MONEY and point_refund_dec > ZERO_MONEY:
                refund_method = PaymentMethodEnum.POINT
            else:
                refund_method = payload.refund_method or (
                    PaymentMethodEnum.CASH if trx.payment_method in (PaymentMethodEnum.POINT, PaymentMethodEnum.SPLIT) else trx.payment_method
                ) or PaymentMethodEnum.CASH
                if refund_method == PaymentMethodEnum.TRANSFER:
                    db.rollback()
                    raise HTTPException(
                        status_code=400,
                        detail="Metode TRANSFER tidak didukung untuk retur kasir POS; pilih CASH, QRIS, DEBIT, atau CREDIT."
                    )
                if refund_method == PaymentMethodEnum.POINT and orig_point_paid <= ZERO_MONEY:
                    db.rollback()
                    raise HTTPException(
                        status_code=400,
                        detail="Pengembalian metode POINT hanya valid untuk transaksi yang dibayar menggunakan Poin Member!"
                    )

            new_sr.refund_method = getattr(refund_method, "value", str(refund_method)).upper()

            # Validasi metode CREDIT untuk transaksi kredit langsung atau Split Bill ber-komponen kredit/piutang
            has_credit_orig = (trx.payment_method == PaymentMethodEnum.CREDIT) or any(
                p.payment_method == PaymentMethodEnum.CREDIT for p in (getattr(trx, "payments", None) or [])
            )
            if payload.refund_method == PaymentMethodEnum.CREDIT and not has_credit_orig:
                db.rollback()
                raise HTTPException(
                    status_code=400,
                    detail="Pengembalian dana metode CREDIT hanya diizinkan untuk transaksi asal dengan tempo kredit (piutang)!"
                )

            # Jika transaksi asal memiliki porsi tempo (CREDIT atau SPLIT+CREDIT) dan masih ada saldo Piutang Usaha (AR) terbuka,
            # potong saldo AccountsReceivable terlebih dahulu agar tidak terjadi pengembalian ganda (hapus AR + kurangi kas).
            ar_deduct = ZERO_MONEY
            if (has_credit_orig or refund_method == PaymentMethodEnum.CREDIT) and cash_refund_dec > ZERO_MONEY:
                ar_rec = db.query(AccountsReceivable).filter(
                    AccountsReceivable.transaction_id == trx.id,
                    AccountsReceivable.status.in_([DebtStatusEnum.UNPAID, DebtStatusEnum.PARTIAL])
                ).with_for_update().first()
                if ar_rec and to_decimal(ar_rec.remaining_amount or 0.0) > ZERO_MONEY:
                    ar_rem = to_decimal(ar_rec.remaining_amount or 0.0)
                    ar_deduct = min(ar_rem, cash_refund_dec)
                    curr_ret = to_decimal(getattr(ar_rec, "return_deduction_amount", 0.0) or 0.0)
                    ar_rec.return_deduction_amount = curr_ret + ar_deduct
                    ar_rec.notes = (ar_rec.notes or "") + f" | Retur #{return_no} potong Rp {ar_deduct:,.2f}"
                    ar_rec.recalculate_status()
                    if ar_deduct >= cash_refund_dec:
                        refund_method = PaymentMethodEnum.CREDIT
                        new_sr.refund_method = "CREDIT"
            new_sr.ar_refund_amount = ar_deduct

            # Jika piutang asal sudah dicicil sebagian sehingga sisa AR < nominal retur dan refund_method masih CREDIT,
            # alihkan kelebihan di atas sisa AR ke CASH agar saldo GL 1201 Piutang & ShiftLog tidak menjadi negatif.
            excess_refund_dec = max(ZERO_MONEY, cash_refund_dec - ar_deduct)
            if excess_refund_dec > ZERO_MONEY and refund_method == PaymentMethodEnum.CREDIT:
                refund_method = PaymentMethodEnum.CASH
                new_sr.refund_method = "CASH"

            # Sesuaikan akumulasi omset di Shift Log (pisahkan porsi poin, potongan piutang AR, & sisa refund tunai/non-tunai)
            if point_refund_dec > ZERO_MONEY:
                shift.total_point_sales = to_decimal(getattr(shift, "total_point_sales", 0)) - point_refund_dec
            if ar_deduct > ZERO_MONEY:
                shift.total_credit_sales = to_decimal(shift.total_credit_sales) - ar_deduct
            if excess_refund_dec > ZERO_MONEY:
                if refund_method == PaymentMethodEnum.CASH:
                    shift.total_cash_sales = to_decimal(shift.total_cash_sales) - excess_refund_dec
                elif refund_method == PaymentMethodEnum.QRIS:
                    shift.total_qris_sales = to_decimal(shift.total_qris_sales) - excess_refund_dec
                elif refund_method == PaymentMethodEnum.DEBIT:
                    shift.total_debit_sales = to_decimal(shift.total_debit_sales) - excess_refund_dec
                elif refund_method == PaymentMethodEnum.CREDIT:
                    shift.total_credit_sales = to_decimal(shift.total_credit_sales) - excess_refund_dec

            # Penyesuaian poin loyalitas: pulihkan poin terpakai + clawback poin reward porsi tunai/non-poin
            if trx.customer_id:
                from app.models import CustomerPointMutation
                cust = locked_cust or db.query(Customer).filter(Customer.id == trx.customer_id).with_for_update().first()
                if cust:
                    if point_refund_pts > 0:
                        cust.points_balance = int(cust.points_balance or 0) + point_refund_pts
                        db.add(CustomerPointMutation(
                            customer_id=cust.id,
                            mutation_type="RETURN",
                            transaction_id=trx.id,
                            points_delta=point_refund_pts,
                            balance_after=cust.points_balance,
                            reason=f"Pengembalian Poin Retur #{return_no} (Nota #{trx.transaction_no})",
                            user_id=current_user.id,
                            created_at=now_wib().replace(tzinfo=None),
                        ))

                    spend_ratio = max(100.0, float(getattr(cust, "spend_per_point", 1000.0) or 1000.0))
                    pts_to_deduct = calculate_loyalty_points(cash_refund_dec, spend_ratio)
                    if pts_to_deduct > 0:
                        actual_clawback = min(int(cust.points_balance or 0), pts_to_deduct)
                        cust.points_balance = max(0, (cust.points_balance or 0) - pts_to_deduct)
                        cust.lifetime_points = max(0, (cust.lifetime_points or 0) - pts_to_deduct)
                        if actual_clawback > 0:
                            db.add(CustomerPointMutation(
                                customer_id=cust.id,
                                mutation_type="EARN_CLAWBACK",
                                transaction_id=trx.id,
                                points_delta=-actual_clawback,
                                balance_after=cust.points_balance,
                                reason=f"Koreksi poin reward Retur #{return_no} (Nota #{trx.transaction_no})",
                                user_id=current_user.id,
                                created_at=now_wib().replace(tzinfo=None),
                            ))
                    curr_spent = to_decimal(cust.total_spent) if cust.total_spent is not None else ZERO_MONEY
                    cust.total_spent = max(ZERO_MONEY, curr_spent - total_refund_amount)
                    cust.updated_at = get_now_wib_naive()

            new_sr.refund_method = getattr(refund_method, "value", str(refund_method)).upper()
            db.flush()

            # Auto-Journaling GL Hook (Double-Entry Engine: Retur Penjualan D, PPN Keluaran D, Beban Poin K / Piutang K / Kas K, Persediaan D, HPP K)
            post_from_sales_return(
                db=db,
                sr=new_sr,
                user_id=current_user.id,
                point_refund_amount=point_refund_dec,
                ar_refund_amount=ar_deduct,
            )

            db.commit()

            return {
                "message": f"Retur penjualan ({len(returned_records)} items) berhasil diproses.",
                "id": new_sr.id,
                "return_no": return_no,
                "return_summary": {
                    "original_transaction_no": payload.transaction_no,
                    "returned_items": returned_records,
                    "total_refund_amount": float(total_refund_amount),
                    "cash_refund_amount": float(cash_refund_dec),
                    "point_refund_amount": float(point_refund_dec),
                    "points_restored": point_refund_pts,
                    "refund_method": new_sr.refund_method,
                    "processed_by": current_user.full_name,
                    "timestamp": get_now_wib_naive().strftime("%Y-%m-%d %H:%M:%S")
                }
            }

        except IntegrityError as ie:
            db.rollback()
            # 1. Resolusi Idempotency Race Condition
            if payload.idempotency_key and "idempotency_key" in str(ie).lower():
                winning_sr = db.query(SalesReturn).filter(SalesReturn.idempotency_key == payload.idempotency_key).first()
                if winning_sr:
                    return {
                        "message": f"Retur Penjualan '{winning_sr.return_no}' telah diproses oleh request simultan (Concurrent Idempotency Resolution).",
                        "id": winning_sr.id,
                        "return_no": winning_sr.return_no
                    }

            # 2. Bounded Retry jika terjadi benturan pada return_no atau entry_no dokumen
            if ("return_no" in str(ie).lower() or "entry_no" in str(ie).lower() or "journal_entries" in str(ie).lower()) and attempt < max_retries - 1:
                time.sleep(0.05 * (attempt + 1))
                continue

            logger.exception(f"IntegrityError saat retur penjualan POS: {ie}")
            raise HTTPException(status_code=400, detail="Terjadi benturan data retur penjualan. Silakan coba lagi.")
        except OperationalError as oe:
            db.rollback()
            err_msg = str(oe).lower()
            if ("1213" in err_msg or "deadlock" in err_msg or "1205" in err_msg or "lock wait timeout" in err_msg) and attempt < max_retries - 1:
                time.sleep(0.08 * (attempt + 1))
                continue
            raise
        except ValueError as ve:
            db.rollback()
            raise HTTPException(status_code=400, detail=str(ve))
        except Exception:
            db.rollback()
            raise


@router.get("/returns")
def list_sales_returns(
    store_id: Optional[int] = None,
    shift_id: Optional[int] = None,       # kompatibilitas (filter berbasis shift tidak relevan untuk SSOT retur)
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    refund_method: Optional[str] = None,  # kompatibilitas (metode bayar diambil dari transaksi asal)
    q: Optional[str] = None,
    page: Optional[int] = Query(None, ge=1, description="Nomor halaman (1-based)"),
    limit: Optional[int] = Query(None, ge=1, le=500, description="Jumlah data per halaman"),
    summary: bool = False,
    current_user: User = Depends(require_permission(["pos_return", "report_sales_return"])),
    db: Session = Depends(get_db)
):
    """
    ⚡ Endpoint Laporan Retur Penjualan Konsumen (SSOT: tabel sales_returns)
    Membaca dokumen retur dari sales_returns/sales_return_details (pola sama dengan
    laporan retur pembelian), dilengkapi relasi produk, kasir, dan transaksi penjualan asal.
    Respons flat per item agar tetap kompatibel dengan laporan desktop.
    """
    store_id = resolve_scoped_store_id(current_user, store_id)
    query = db.query(SalesReturn).options(
        selectinload(SalesReturn.details).selectinload(SalesReturnDetail.product),
        joinedload(SalesReturn.transaction),
        joinedload(SalesReturn.customer),
        joinedload(SalesReturn.user)
    )

    if store_id:
        query = query.filter(SalesReturn.store_id == store_id)

    if start_date:
        try:
            sd = datetime.strptime(start_date.strip(), "%Y-%m-%d")
            query = query.filter(SalesReturn.return_date >= sd.date())
        except ValueError:
            raise HTTPException(status_code=400, detail="Format start_date harus YYYY-MM-DD")

    if end_date:
        try:
            ed = datetime.strptime(end_date.strip(), "%Y-%m-%d")
            query = query.filter(SalesReturn.return_date <= ed.date())
        except ValueError:
            raise HTTPException(status_code=400, detail="Format end_date harus YYYY-MM-DD")

    if q and q.strip():
        search_kw = f"%{q.strip()}%"
        matched_detail_returns = db.query(SalesReturnDetail.return_id).join(
            SalesReturnDetail.product
        ).filter(
            or_(
                Product.name.ilike(search_kw),
                Product.barcode.ilike(search_kw),
                Product.code.ilike(search_kw)
            )
        )
        matched_trx_returns = db.query(Transaction.id).filter(
            Transaction.transaction_no.ilike(search_kw)
        )
        query = query.filter(
            or_(
                SalesReturn.return_no.ilike(search_kw),
                SalesReturn.reason.ilike(search_kw),
                SalesReturn.notes.ilike(search_kw),
                SalesReturn.user.has(User.full_name.ilike(search_kw)),
                SalesReturn.id.in_(matched_detail_returns),
                SalesReturn.transaction_id.in_(matched_trx_returns)
            )
        )

    if summary:
        ret_subq = query.with_entities(SalesReturn.id.label("rid")).subquery()
        total_cnt = db.query(func.count()).select_from(ret_subq).scalar() or 0
        agg_row = db.query(
            func.coalesce(func.sum(SalesReturnDetail.return_qty), 0),
            func.coalesce(func.sum(SalesReturnDetail.subtotal), 0),
        ).join(ret_subq, SalesReturnDetail.return_id == ret_subq.c.rid).first()
        tot_qty = agg_row[0] if agg_row else 0
        tot_amt = agg_row[1] if agg_row else 0
        return {
            "total_count": int(total_cnt),
            "total_qty": float(tot_qty or 0),
            "total_amount": float(tot_amt or 0)
        }

    if page is not None:
        total_count = query.count()
        eff_limit = limit or 50
        page_ids = [
            r_id for (r_id,) in query.with_entities(SalesReturn.id)
            .order_by(SalesReturn.created_at.desc(), SalesReturn.id.desc())
            .offset((page - 1) * eff_limit).limit(eff_limit).all()
        ]
        query = query.filter(SalesReturn.id.in_(page_ids))
        query = query.order_by(SalesReturn.created_at.desc(), SalesReturn.id.desc())
    else:
        if limit is not None and limit > 0:
            query = query.limit(limit)
        elif not start_date and not end_date:
            query = query.limit(100)

    returns = query.all()

    def _fmt_dt(dt_val):
        return dt_val.strftime("%Y-%m-%d %H:%M:%S") if dt_val else "-"

    results = []
    for sr in returns:
        trx_ref = sr.transaction
        payment_method = trx_ref.payment_method.value if (trx_ref and hasattr(trx_ref.payment_method, "value")) else "CASH"
        for d in sr.details or []:
            prod = d.product
            customer_name = "-"
            if sr.customer:
                customer_name = sr.customer.name
            elif trx_ref and trx_ref.customer_name:
                customer_name = trx_ref.customer_name
            cashier_name = sr.user.full_name if sr.user else (trx_ref.user.full_name if (trx_ref and trx_ref.user) else "-")

            results.append({
                "id": d.id,
                "return_no": sr.return_no,
                "movement_no": sr.return_no,
                "status": sr.status or "COMPLETED",
                "transaction_no": trx_ref.transaction_no if trx_ref else "-",
                "created_at": _fmt_dt(sr.created_at),
                "return_date": _fmt_dt(sr.return_date) if sr.return_date else "-",
                "store_id": sr.store_id,
                "product_id": d.product_id,
                "product_name": prod.name if prod else f"Produk #{d.product_id}",
                "barcode": prod.barcode if prod and prod.barcode else (prod.code if prod else "-"),
                "unit": prod.unit if prod and prod.unit else "PCS",
                "return_qty": d.return_qty,
                "unit_price": float(d.sell_price or 0.0),
                "refund_subtotal": float(d.subtotal or 0.0),
                "customer_id": sr.customer_id,
                "customer_name": customer_name,
                "cashier_name": cashier_name,
                "payment_method": payment_method,
                "reason": d.reason or sr.reason or "-",
                "notes": sr.notes or "-"
            })

    if page is not None:
        eff_limit = limit or 50
        total_pages = max(1, (total_count + eff_limit - 1) // eff_limit)
        return {
            "total_count": total_count,
            "page": page,
            "limit": eff_limit,
            "total_pages": total_pages,
            "items": results
        }

    return results

