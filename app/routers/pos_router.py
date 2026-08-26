from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.orm import Session
from sqlalchemy import or_, func
from typing import List, Optional
from datetime import datetime, date

from app.database import get_db
from app.models import (
    Product, ProductStock, RackShelf, ShiftLog, Transaction, TransactionDetail,
    StockMovement, MovementTypeEnum, PaymentMethodEnum, ShiftStatusEnum, User
)
from app.schemas import POSCheckoutSchema
from app.auth import get_current_user, require_role

router = APIRouter(prefix="/api/pos", tags=["POS Checkout & Transactions"])

# --- 1. SCAN BARCODE / SKU UNTUK POS ---
@router.get("/scan")
def scan_product(
    code: str,
    store_id: int,
    db: Session = Depends(get_db)
):
    prod = db.query(Product).filter(
        or_(Product.code == code, Product.barcode == code, Product.sku == code),
        Product.is_active == True
    ).first()

    if not prod:
        raise HTTPException(status_code=404, detail=f"Produk dengan Kode/Barcode '{code}' tidak ditemukan!")

    # Ambil total stok toko ini
    store_stocks = db.query(ProductStock).filter(
        ProductStock.product_id == prod.id,
        ProductStock.warehouse_store_id == store_id
    ).all()

    total_qty = sum(s.stock_qty for s in store_stocks)
    preferred_rack_id = store_stocks[0].rack_shelf_id if store_stocks else None

    p_code = prod.code or prod.sku or f"{prod.id:08d}"

    return {
        "id": prod.id,
        "code": p_code,
        "sku": prod.sku or p_code,
        "barcode": prod.barcode,
        "name": prod.name,
        "category_name": prod.category.name if prod.category else "-",
        "sell_price": float(prod.sell_price),
        "unit": prod.unit,
        "rack_shelf_id": preferred_rack_id,
        "total_stock_qty": total_qty,
        "display_stock_qty": total_qty,
        "warehouse_stock_qty": total_qty,
        "is_out_of_display_stock": total_qty <= 0,
        "is_out_of_stock": total_qty <= 0
    }

# --- 2. POS CHECKOUT TRANSAKSI ---
@router.post("/checkout")
def pos_checkout(
    payload: POSCheckoutSchema,
    current_user: User = Depends(get_current_user),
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
            if existing_trx.store_id != payload.store_id or existing_trx.customer_name != (payload.customer_name or "Umum"):
                raise HTTPException(
                    status_code=409,
                    detail="Idempotency key telah digunakan pada transaksi dengan parameter atau cabang toko yang berbeda!"
                )

            # Return receipt transaksi pemenang eksisting
            detail_records = []
            for d in existing_trx.details:
                detail_records.append({
                    "name": d.product.name if d.product else "-",
                    "qty": d.qty,
                    "sell_price": float(d.sell_price),
                    "discount": float(d.discount_amount),
                    "subtotal": float(d.subtotal)
                })

            return {
                "message": "Transaksi sebelumnya telah berhasil diselesaikan (Idempotent response)",
                "receipt": {
                    "transaction_no": existing_trx.transaction_no,
                    "created_at": existing_trx.created_at.strftime("%Y-%m-%d %H:%M:%S"),
                    "cashier_name": existing_trx.user.full_name if existing_trx.user else "-",
                    "register_no": existing_trx.shift.register_no if existing_trx.shift else "-",
                    "store_name": existing_trx.store.name if existing_trx.store else "TOKOKU Store",
                    "customer_name": existing_trx.customer_name,
                    "items": detail_records,
                    "subtotal": float(existing_trx.subtotal),
                    "discount_promo": float(existing_trx.discount_promo),
                    "grand_total": float(existing_trx.grand_total),
                    "payment_method": existing_trx.payment_method.value,
                    "pay_amount": float(existing_trx.pay_amount),
                    "change_amount": float(existing_trx.change_amount),
                    "is_idempotent_replay": True
                }
            }

    if not payload.items:
        raise HTTPException(status_code=400, detail="Keranjang belanja kosong!")

    # ⚡ SERVER-SIDE CANONICAL PRICING & PROMOTION CALCULATION (PRICE SECURITY & STACKING POLICY)
    from app.models import Promotion, Customer
    today_dt = date.today()
    active_promos = db.query(Promotion).filter(
        Promotion.is_active == True,
        or_(Promotion.start_date.is_(None), Promotion.start_date <= today_dt),
        or_(Promotion.end_date.is_(None), Promotion.end_date >= today_dt)
    ).all()

    # Evaluasi Customer & Tier Member Discount
    customer_rec = None
    cust_name_query = (payload.customer_name or "").strip()
    if cust_name_query and cust_name_query.lower() not in ("umum", "-", ""):
        customer_rec = db.query(Customer).filter(
            or_(
                Customer.name == cust_name_query,
                Customer.phone == cust_name_query,
                Customer.code == cust_name_query
            ),
            Customer.is_active == True
        ).first()

    tier_discount_map = {
        "REGULAR": 0.0,
        "SILVER": 2.0,
        "GOLD": 3.5,
        "PLATINUM": 5.0
    }
    customer_tier = (customer_rec.tier.upper() if customer_rec and customer_rec.tier else "REGULAR")
    member_disc_pct = float(customer_rec.discount_percent) if (customer_rec and customer_rec.discount_percent and customer_rec.discount_percent > 0) else tier_discount_map.get(customer_tier, 0.0)

    validated_items = []
    canonical_subtotal = 0.0
    total_line_discounts = 0.0

    for item in payload.items:
        prod = db.query(Product).filter(Product.id == item.product_id, Product.is_active == True).first()
        if not prod:
            raise HTTPException(status_code=400, detail=f"Produk ID {item.product_id} tidak valid atau nonaktif!")

        if item.qty <= 0:
            raise HTTPException(status_code=400, detail=f"Jumlah beli untuk '{prod.name}' harus lebih dari 0!")

        canonical_price = float(prod.sell_price)
        buy_price = float(prod.buy_price or 0.0)
        line_gross = item.qty * canonical_price

        # Evaluasi Diskon Promosi per Produk (Direct SKU Promo atau Category Promo)
        applicable_promos = []

        for prm in active_promos:
            # Cek kecocokan target tier (ALL atau sama dengan tier customer)
            if prm.target_tier and prm.target_tier != "ALL" and prm.target_tier.upper() != customer_tier:
                continue

            matches_product = (prm.product_id == prod.id)
            matches_category = (prm.category_id is not None and prm.category_id == prod.category_id)

            if (matches_product or matches_category) and item.qty >= (prm.min_purchase_qty or 1):
                p_disc = 0.0
                if prm.discount_amount and float(prm.discount_amount) > 0:
                    p_disc = float(prm.discount_amount) * item.qty
                elif prm.discount_percent and float(prm.discount_percent) > 0:
                    p_disc = (float(prm.discount_percent) / 100.0) * line_gross
                elif prm.promo_type == "BUY_X_GET_Y":
                    reward_qty = prm.reward_qty or 1
                    min_qty = prm.min_purchase_qty or 1
                    multiplier = item.qty // min_qty
                    reward_p = float(prm.reward_product.sell_price) if prm.reward_product else canonical_price
                    p_disc = multiplier * (reward_qty * reward_p)

                applicable_promos.append((prm, p_disc))

        # Evaluasi Stacking Policy & Diskon Member Tier
        member_discount = (member_disc_pct / 100.0) * line_gross if member_disc_pct > 0 else 0.0
        line_discount = 0.0

        if applicable_promos:
            top_prm, top_p_disc = max(applicable_promos, key=lambda x: x[1])
            if top_prm.is_stackable:
                line_discount = top_p_disc + member_discount
            else:
                line_discount = max(top_p_disc, member_discount)

            if top_prm.floor_price_protection:
                min_floor_total = item.qty * buy_price
                max_allowable_discount = max(0.0, line_gross - min_floor_total)
                line_discount = min(line_discount, max_allowable_discount)
        else:
            line_discount = member_discount

        line_discount = min(line_discount, line_gross)
        canonical_subtotal += line_gross
        total_line_discounts += line_discount

        validated_items.append({
            "product": prod,
            "product_id": prod.id,
            "rack_shelf_id": item.rack_shelf_id,
            "qty": item.qty,
            "sell_price": canonical_price,
            "discount_amount": line_discount,
            "subtotal": line_gross - line_discount
        })

    # Evaluasi Diskon Minimal Belanja Nota Keseluruhan
    cart_discount = 0.0
    for prm in active_promos:
        if prm.product_id is None and prm.category_id is None and canonical_subtotal >= float(prm.min_purchase_amount or 0):
            if prm.target_tier and prm.target_tier != "ALL" and prm.target_tier.upper() != customer_tier:
                continue
            if prm.discount_percent and float(prm.discount_percent) > 0:
                cart_discount = max(cart_discount, (float(prm.discount_percent) / 100.0) * canonical_subtotal)
            elif prm.discount_amount and float(prm.discount_amount) > 0:
                cart_discount = max(cart_discount, float(prm.discount_amount))

    total_discount = min(total_line_discounts + cart_discount, canonical_subtotal)
    grand_total = max(0.0, canonical_subtotal - total_discount)

    if payload.payment_method == PaymentMethodEnum.CASH:
        if payload.pay_amount < grand_total:
            raise HTTPException(
                status_code=400,
                detail=f"Nominal pembayaran kurang! Total: Rp {grand_total:,.0f}, Dibayar: Rp {payload.pay_amount:,.0f}"
            )
        change_amount = payload.pay_amount - grand_total
    else:
        payload.pay_amount = grand_total
        change_amount = 0.0

    # ⚡ UNIT-OF-WORK WITH BOUNDED RETRY FOR TRANSIENT DEADLOCK (1213) & LOCK TIMEOUT (1205)
    max_retries = 3
    for attempt in range(max_retries):
        try:
            # Validasi & Lock Shift Aktif
            shift = db.query(ShiftLog).filter(
                ShiftLog.id == payload.shift_id,
                ShiftLog.status == ShiftStatusEnum.OPEN
            ).with_for_update().first()

            if not shift:
                db.rollback()
                raise HTTPException(status_code=400, detail="Transaksi ditolak: Sesi shift kasir ini tidak aktif atau sudah ditutup!")

            # Generate Nomor Transaksi Unik
            trx_no = f"TRX-{datetime.now().strftime('%Y%m%d%H%M%S')}-{payload.store_id}-{current_user.id}-{int(time.time()*1000)%1000:03d}"

            transaction = Transaction(
                transaction_no=trx_no,
                idempotency_key=payload.idempotency_key,
                shift_id=payload.shift_id,
                store_id=payload.store_id,
                user_id=current_user.id,
                customer_name=payload.customer_name or "Umum",
                subtotal=canonical_subtotal,
                discount_promo=total_discount,
                tax=0.00,
                grand_total=grand_total,
                payment_method=payload.payment_method,
                pay_amount=payload.pay_amount,
                change_amount=change_amount,
                status="COMPLETED"
            )
            db.add(transaction)
            db.flush()

            # ⚡ DETERMINISTIC MULTI-RESOURCE LOCK ORDERING
            # Sort items canonically by (store_id, product_id, rack_shelf_id or 0)
            sorted_items = sorted(
                validated_items,
                key=lambda x: (payload.store_id, x["product_id"], x["rack_shelf_id"] or 0)
            )

            detail_records = []
            for item in sorted_items:
                prod = item["product"]

                detail = TransactionDetail(
                    transaction_id=transaction.id,
                    product_id=item["product_id"],
                    rack_shelf_id=item["rack_shelf_id"],
                    qty=item["qty"],
                    sell_price=item["sell_price"],
                    discount_amount=item["discount_amount"],
                    subtotal=item["subtotal"]
                )
                db.add(detail)

                # Cari dan KUNCI baris stok menggunakan Pessimistic Row Lock (SELECT ... FOR UPDATE)
                stock_query = db.query(ProductStock).filter(
                    ProductStock.product_id == item["product_id"],
                    ProductStock.warehouse_store_id == payload.store_id
                )
                if item.get("rack_shelf_id"):
                    stock_record = stock_query.filter(ProductStock.rack_shelf_id == item["rack_shelf_id"]).with_for_update().first()
                else:
                    stock_record = None

                if not stock_record:
                    stock_record = stock_query.with_for_update().first()

                current_avail = stock_record.stock_qty if stock_record else 0

                # Strict validation: Tidak boleh overselling
                if current_avail < item["qty"]:
                    db.rollback()
                    raise HTTPException(
                        status_code=400,
                        detail=f"Stok tidak mencukupi untuk '{prod.name}' ({prod.barcode})! "
                               f"Tersedia di toko: {current_avail} {prod.unit}, diminta: {item['qty']} {prod.unit}."
                    )

                # Mutasi stok
                stock_record.stock_qty -= item["qty"]

                # Log Movement CASHIER_SALE (Audit Ledger Invariant)
                db.add(StockMovement(
                    movement_no=f"SALE-{datetime.now().strftime('%Y%m%d%H%M%S%f')[:17]}-{prod.id}-{transaction.id}",
                    product_id=prod.id,
                    from_store_id=payload.store_id,
                    from_rack_id=item["rack_shelf_id"] or (stock_record.rack_shelf_id if stock_record else None),
                    qty=-item["qty"],
                    movement_type=MovementTypeEnum.CASHIER_SALE,
                    reference_no=trx_no,
                    notes=f"Penjualan Kasir No. {trx_no}",
                    created_by=current_user.id
                ))

                detail_records.append({
                    "name": prod.name,
                    "qty": item["qty"],
                    "sell_price": float(item["sell_price"]),
                    "discount": float(item["discount_amount"]),
                    "subtotal": float(item["subtotal"])
                })

            # Akumulasi omset di Shift Log
            if payload.payment_method == PaymentMethodEnum.CASH:
                shift.total_cash_sales = float(shift.total_cash_sales) + grand_total
            elif payload.payment_method == PaymentMethodEnum.QRIS:
                shift.total_qris_sales = float(shift.total_qris_sales) + grand_total
            elif payload.payment_method == PaymentMethodEnum.DEBIT:
                shift.total_debit_sales = float(shift.total_debit_sales) + grand_total
            elif payload.payment_method == PaymentMethodEnum.CREDIT:
                shift.total_credit_sales = float(shift.total_credit_sales) + grand_total

            db.commit()

            return {
                "message": "Transaksi berhasil diselesaikan",
                "receipt": {
                    "transaction_no": trx_no,
                    "created_at": transaction.created_at.strftime("%Y-%m-%d %H:%M:%S"),
                    "cashier_name": current_user.full_name,
                    "register_no": shift.register_no,
                    "store_name": shift.store.name if shift.store else "TOKOKU Store",
                    "customer_name": transaction.customer_name,
                    "items": detail_records,
                    "subtotal": float(canonical_subtotal),
                    "discount_promo": float(total_discount),
                    "grand_total": float(grand_total),
                    "payment_method": payload.payment_method.value,
                    "pay_amount": float(payload.pay_amount),
                    "change_amount": float(change_amount)
                }
            }

        except IntegrityError as ie:
            db.rollback()
            # Race condition on idempotency key: retrieve winning transaction
            if payload.idempotency_key and "idempotency_key" in str(ie).lower():
                winning_trx = db.query(Transaction).filter(Transaction.idempotency_key == payload.idempotency_key).first()
                if winning_trx:
                    detail_records = [{
                        "name": d.product.name if d.product else "-",
                        "qty": d.qty,
                        "sell_price": float(d.sell_price),
                        "discount": float(d.discount_amount),
                        "subtotal": float(d.subtotal)
                    } for d in winning_trx.details]

                    return {
                        "message": "Transaksi berhasil diproses oleh request simultan (Concurrent Idempotency Resolution)",
                        "receipt": {
                            "transaction_no": winning_trx.transaction_no,
                            "created_at": winning_trx.created_at.strftime("%Y-%m-%d %H:%M:%S"),
                            "cashier_name": winning_trx.user.full_name if winning_trx.user else "-",
                            "register_no": winning_trx.shift.register_no if winning_trx.shift else "-",
                            "store_name": winning_trx.store.name if winning_trx.store else "TOKOKU Store",
                            "customer_name": winning_trx.customer_name,
                            "items": detail_records,
                            "subtotal": float(winning_trx.subtotal),
                            "discount_promo": float(winning_trx.discount_promo),
                            "grand_total": float(winning_trx.grand_total),
                            "payment_method": winning_trx.payment_method.value,
                            "pay_amount": float(winning_trx.pay_amount),
                            "change_amount": float(winning_trx.change_amount)
                        }
                    }
            raise HTTPException(status_code=400, detail=f"Database integrity error: {str(ie)}")

        except OperationalError as oe:
            db.rollback()
            err_code = oe.orig.args[0] if (hasattr(oe, 'orig') and hasattr(oe.orig, 'args')) else None
            # MySQL 1213: Deadlock found, 1205: Lock wait timeout exceeded
            if err_code in (1213, 1205) and attempt < max_retries - 1:
                backoff_delay = 0.05 * (2 ** attempt) + (int(time.time()*1000) % 20) / 1000.0
                time.sleep(backoff_delay)
                continue
            raise HTTPException(status_code=500, detail=f"Transaksi terganggu karena lock contention: {str(oe)}")

        except HTTPException:
            db.rollback()
            raise

        except Exception as ex:
            db.rollback()
            raise HTTPException(status_code=500, detail=f"Gagal memproses checkout: {str(ex)}")

# --- 3. LIHAT DAFTAR TRANSAKSI ---
@router.get("/transactions")
def list_transactions(
    store_id: Optional[int] = None,
    shift_id: Optional[int] = None,
    limit: int = 30,
    db: Session = Depends(get_db)
):
    query = db.query(Transaction)
    if store_id:
        query = query.filter(Transaction.store_id == store_id)
    if shift_id:
        query = query.filter(Transaction.shift_id == shift_id)

    trxs = query.order_by(Transaction.id.desc()).limit(limit).all()
    results = []
    for t in trxs:
        results.append({
            "id": t.id,
            "transaction_no": t.transaction_no,
            "created_at": t.created_at.strftime("%Y-%m-%d %H:%M:%S"),
            "cashier_name": t.user.full_name if t.user else "-",
            "customer_name": t.customer_name,
            "payment_method": t.payment_method.value,
            "grand_total": float(t.grand_total),
            "status": t.status
        })
    return results

# --- 4. STRUK TRANSAKSI SPESIFIK ---
@router.get("/transactions/{transaction_no}")
def get_transaction_receipt(transaction_no: str, db: Session = Depends(get_db)):
    t = db.query(Transaction).filter(Transaction.transaction_no == transaction_no).first()
    if not t:
        raise HTTPException(status_code=404, detail="Transaksi tidak ditemukan")

    items = []
    for d in t.details:
        items.append({
            "name": d.product.name if d.product else "Produk",
            "qty": d.qty,
            "sell_price": float(d.sell_price),
            "discount": float(d.discount_amount),
            "subtotal": float(d.subtotal)
        })

    return {
        "transaction_no": t.transaction_no,
        "created_at": t.created_at.strftime("%Y-%m-%d %H:%M:%S"),
        "cashier_name": t.user.full_name if t.user else "-",
        "store_name": t.store.name if t.store else "TOKOKU",
        "customer_name": t.customer_name,
        "items": items,
        "subtotal": float(t.subtotal),
        "discount_promo": float(t.discount_promo),
        "grand_total": float(t.grand_total),
        "payment_method": t.payment_method.value,
        "pay_amount": float(t.pay_amount),
        "change_amount": float(t.change_amount),
        "status": t.status
    }
