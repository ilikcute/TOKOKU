"""
Integration tests for Pusat Keputusan Owner (Owner Decision Insights):
- SalesTarget upsert & target-planner (run-rate, gap, calendar pattern, member RFM)
- FIFO expiring batches allocation (#5) & promo-advisor (overstock, high-margin, bundling, promo ROI via promotion_id)
- Dead-stock SQL trapped_capital ordering before limit (#6)
- Staffing heatmap (weekday x hour vs attendance/schedule/overtime + hourly_cost_rate)
- Cost efficiency (GL opex MoM alert, shrinkage, shortage, void, RBAC guard)
"""

import uuid
from datetime import date, datetime, timedelta
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from main import app
from app.auth import create_access_token, get_password_hash
from app.database import SessionLocal
from app.models import (
    Account,
    Category,
    Customer,
    CustomerTierEnum,
    EmployeeAttendance,
    EmployeeOvertime,
    GoodsReceipt,
    GoodsReceiptDetail,
    JournalEntry,
    JournalEntryStatusEnum,
    JournalLine,
    JournalSourceTypeEnum,
    MovementTypeEnum,
    PaymentMethodEnum,
    Product,
    ProductStock,
    Promotion,
    PromotionTypeEnum,
    RequestStatusEnum,
    Role,
    ShiftLog,
    ShiftStatusEnum,
    StockMovement,
    Supplier,
    Transaction,
    TransactionDetail,
    User,
    WarehouseStore,
)
from app.utils.timezone import get_now_wib_naive, get_today_wib


def _auth_header(user: User) -> dict:
    tok = create_access_token({"sub": user.username, "role": user.role.name, "v": user.token_version or 1})
    return {"Authorization": f"Bearer {tok}"}


def _ensure_store_and_admin(db):
    store = db.query(WarehouseStore).order_by(WarehouseStore.id.asc()).first()
    admin = db.query(User).filter(User.username == "admin").first()
    assert store and admin
    return store, admin


def test_sales_target_upsert_and_target_planner():
    client = TestClient(app)
    today = get_today_wib()
    tag = uuid.uuid4().hex[:6].upper()

    with SessionLocal() as db:
        store, admin = _ensure_store_and_admin(db)
        headers = _auth_header(admin)
        store_id = store.id

        # Buat 1 member aktif & 1 member dormant (>60 hari)
        c_act = Customer(
            code=f"CUST-A-{tag}",
            name=f"Member Aktif {tag}",
            phone=f"0811{uuid.uuid4().int % 10**8:08d}",
            tier=CustomerTierEnum.GOLD,
            total_spent=Decimal("2500000.00"),
            total_transactions=12,
            last_transaction_date=get_now_wib_naive() - timedelta(days=5),
            is_active=True,
        )
        c_dorm = Customer(
            code=f"CUST-D-{tag}",
            name=f"Member Dormant {tag}",
            phone=f"0812{uuid.uuid4().int % 10**8:08d}",
            tier=CustomerTierEnum.PLATINUM,
            total_spent=Decimal("9000000.00"),
            total_transactions=30,
            last_transaction_date=get_now_wib_naive() - timedelta(days=75),
            is_active=True,
        )
        db.add_all([c_act, c_dorm])
        db.commit()

    # 1. Upsert target bulanan
    r_put = client.put(
        "/api/dashboard/analytics/sales-targets",
        headers=headers,
        json={
            "store_id": store_id,
            "period_year": today.year,
            "period_month": today.month,
            "target_revenue": 120_000_000,
            "target_gross_margin_pct": 22.5,
            "max_opex_ratio_pct": 14.0,
            "notes": "Target uji Q4",
        },
    )
    assert r_put.status_code == 200, r_put.text
    assert r_put.json()["target_revenue"] == 120_000_000.0

    # 2. Target Planner membaca target + menghitung gap + segmentasi member
    r_plan = client.get(
        f"/api/dashboard/analytics/target-planner?store_id={store_id}&year={today.year}&month={today.month}",
        headers=headers,
    )
    assert r_plan.status_code == 200, r_plan.text
    body = r_plan.json()
    assert body["target"]["target_revenue"] == 120_000_000.0
    assert body["target"]["max_opex_ratio_pct"] == 14.0
    assert body["member_segments"]["DORMANT"] >= 1
    assert body["member_segments"]["ACTIVE"] >= 1
    assert any(m["code"] == f"CUST-D-{tag}" and m["segment"] == "DORMANT" for m in body["target_members"])
    assert len(body["recommendations"]) >= 1


def test_fifo_expiring_batches_and_promo_advisor_bundling_and_roi():
    client = TestClient(app)
    today = get_today_wib()
    now = get_now_wib_naive()
    tag = uuid.uuid4().hex[:6].upper()

    with SessionLocal() as db:
        store, admin = _ensure_store_and_admin(db)
        headers = _auth_header(admin)
        store_id = store.id
        cat = db.query(Category).first()
        supp = db.query(Supplier).first()
        if not supp:
            supp = Supplier(code=f"SUP-{tag}", name=f"Supplier {tag}", is_active=True)
            db.add(supp)
            db.flush()

        # Produk uji FIFO expiring + overstock + high-margin
        p_fifo = Product(
            code=f"99{uuid.uuid4().int % 10**6:06d}",
            sku=f"SKU-FIFO-{tag}",
            barcode=f"BC-FIFO-{tag}",
            name=f"Susu FIFO {tag}",
            category_id=cat.id if cat else None,
            buy_price=Decimal("10000.00"),
            sell_price=Decimal("15000.00"),
            max_display_stock=5,
            max_warehouse_stock=5,
            is_active=True,
        )
        p_b1 = Product(
            code=f"98{uuid.uuid4().int % 10**6:06d}",
            sku=f"SKU-B1-{tag}",
            barcode=f"BC-B1-{tag}",
            name=f"Kopi Bundling A {tag}",
            category_id=cat.id if cat else None,
            buy_price=Decimal("5000.00"),
            sell_price=Decimal("12000.00"),
            is_active=True,
        )
        p_b2 = Product(
            code=f"97{uuid.uuid4().int % 10**6:06d}",
            sku=f"SKU-B2-{tag}",
            barcode=f"BC-B2-{tag}",
            name=f"Gula Bundling B {tag}",
            category_id=cat.id if cat else None,
            buy_price=Decimal("6000.00"),
            sell_price=Decimal("12000.00"),
            is_active=True,
        )
        db.add_all([p_fifo, p_b1, p_b2])
        db.flush()

        # Stok FIFO = 14 (Batch baru 10 exp 300hr, Batch lama 10 exp 5hr -> sisa risiko FIFO HARUS 4, bukan 14!)
        db.add(ProductStock(warehouse_store_id=store_id, product_id=p_fifo.id, rack_shelf_id=None, stock_qty=Decimal("14.000")))
        db.add(ProductStock(warehouse_store_id=store_id, product_id=p_b1.id, rack_shelf_id=None, stock_qty=Decimal("50.000")))
        db.add(ProductStock(warehouse_store_id=store_id, product_id=p_b2.id, rack_shelf_id=None, stock_qty=Decimal("50.000")))

        gr_old = GoodsReceipt(
            receipt_no=f"BPB-OLD-{tag}", store_id=store_id, supplier_id=supp.id, user_id=admin.id,
            receipt_date=today - timedelta(days=20), total_amount=Decimal("100000.00"),
        )
        gr_new = GoodsReceipt(
            receipt_no=f"BPB-NEW-{tag}", store_id=store_id, supplier_id=supp.id, user_id=admin.id,
            receipt_date=today - timedelta(days=2), total_amount=Decimal("100000.00"),
        )
        db.add_all([gr_old, gr_new])
        db.flush()
        db.add(GoodsReceiptDetail(
            receipt_id=gr_old.id, product_id=p_fifo.id, received_qty=Decimal("10.000"),
            buy_price=Decimal("10000.00"), subtotal=Decimal("100000.00"),
            batch_no=f"BATCH-OLD-{tag}", expiry_date=today + timedelta(days=5),
        ))
        db.add(GoodsReceiptDetail(
            receipt_id=gr_new.id, product_id=p_fifo.id, received_qty=Decimal("10.000"),
            buy_price=Decimal("10000.00"), subtotal=Decimal("100000.00"),
            batch_no=f"BATCH-NEW-{tag}", expiry_date=today + timedelta(days=300),
        ))

        # Promo aktif untuk p_b1
        promo = Promotion(
            code=f"PRM-{tag}",
            name=f"Diskon Kopi {tag}",
            promo_type=PromotionTypeEnum.DIRECT_DISCOUNT,
            product_id=p_b1.id,
            discount_percent=Decimal("10.00"),
            min_purchase_qty=Decimal("1.000"),
            start_date=today - timedelta(days=1),
            end_date=today + timedelta(days=10),
            is_active=True,
        )
        db.add(promo)
        db.flush()

        shift = ShiftLog(
            shift_number=f"SHF-OWN-{tag}", register_no="POS-01", store_id=store_id,
            user_id=admin.id, start_time=now - timedelta(hours=1), initial_cash_float=Decimal("100000.00"),
            status=ShiftStatusEnum.OPEN,
        )
        db.add(shift)
        db.commit()
        p_fifo_id, p_b1_id, p_b2_id, promo_id, shift_id = p_fifo.id, p_b1.id, p_b2.id, promo.id, shift.id

    # Lakukan 2 checkout POS yang membeli p_b1 + p_b2 bersama agar tercatat promotion_id + pasangan bundling
    for _ in range(2):
        r_co = client.post(
            "/api/pos/checkout",
            headers=headers,
            json={
                "store_id": store_id,
                "shift_id": shift_id,
                "payment_method": "CASH",
                "pay_amount": 50000,
                "items": [
                    {"product_id": p_b1_id, "qty": 1, "sell_price": 12000, "discount_amount": 0, "subtotal": 12000},
                    {"product_id": p_b2_id, "qty": 1, "sell_price": 12000, "discount_amount": 0, "subtotal": 12000},
                ],
            },
        )
        assert r_co.status_code == 200, r_co.text

    # Verifikasi FIFO expiring-batches: alokasi harus 4 unit (14 - 10 batch baru), bukan 14!
    r_exp = client.get(f"/api/dashboard/analytics/expiring-batches?store_id={store_id}&days_threshold=30", headers=headers)
    assert r_exp.status_code == 200, r_exp.text
    fifo_hit = next((it for it in r_exp.json()["items"] if it["product_id"] == p_fifo_id), None)
    assert fifo_hit is not None
    assert fifo_hit["stock_qty"] == 4.0
    assert fifo_hit["at_risk_value"] == 40000.0

    # Verifikasi promo-advisor: near_expiry + overstock + bundling_pairs + promo_roi
    r_adv = client.get(f"/api/dashboard/analytics/promo-advisor?store_id={store_id}", headers=headers)
    assert r_adv.status_code == 200, r_adv.text
    adv = r_adv.json()
    assert any(it["product_id"] == p_fifo_id and it["stock_qty"] == 4.0 for it in adv["near_expiry"])
    assert any(it["product_id"] == p_fifo_id for it in adv["overstock"])
    assert any(
        {p["product_a_id"], p["product_b_id"]} == {p_b1_id, p_b2_id} and p["pair_count"] >= 2
        for p in adv["bundling_pairs"]
    )
    roi_hit = next((r for r in adv["promo_roi"] if r["promo_id"] == promo_id), None)
    assert roi_hit is not None
    assert roi_hit["trx_count"] == 2
    assert roi_hit["total_discount"] > 0


def test_dead_stock_orders_by_trapped_capital_before_limit():
    client = TestClient(app)
    old_dt = get_now_wib_naive() - timedelta(days=120)
    tag = uuid.uuid4().hex[:6].upper()

    with SessionLocal() as db:
        store, admin = _ensure_store_and_admin(db)
        headers = _auth_header(admin)
        store_id = store.id

        p_cheap_bulk = Product(
            code=f"96{uuid.uuid4().int % 10**6:06d}",
            sku=f"SKU-CHP-{tag}", barcode=f"BC-CHP-{tag}", name=f"Sachet Murah {tag}",
            buy_price=Decimal("100.00"), sell_price=Decimal("200.00"),
            is_active=True, created_at=old_dt,
        )
        p_expensive_few = Product(
            code=f"95{uuid.uuid4().int % 10**6:06d}",
            sku=f"SKU-EXP-{tag}", barcode=f"BC-EXP-{tag}", name=f"Elektronik Mahal {tag}",
            buy_price=Decimal("5000000.00"), sell_price=Decimal("6000000.00"),
            is_active=True, created_at=old_dt,
        )
        db.add_all([p_cheap_bulk, p_expensive_few])
        db.flush()
        db.add(ProductStock(warehouse_store_id=store_id, product_id=p_cheap_bulk.id, rack_shelf_id=None, stock_qty=Decimal("500.000")))
        db.add(ProductStock(warehouse_store_id=store_id, product_id=p_expensive_few.id, rack_shelf_id=None, stock_qty=Decimal("3.000")))
        db.commit()
        exp_id = p_expensive_few.id

    r = client.get(f"/api/dashboard/analytics/dead-stock?store_id={store_id}&days_threshold=60&limit=1", headers=headers)
    assert r.status_code == 200, r.text
    items = r.json()["items"]
    assert len(items) == 1
    assert items[0]["product_id"] == exp_id
    assert items[0]["trapped_capital"] == 15_000_000.0


def test_staffing_heatmap_and_cost_efficiency_and_rbac():
    client = TestClient(app)
    today = get_today_wib()
    tag = uuid.uuid4().hex[:6].upper()

    with SessionLocal() as db:
        store, admin = _ensure_store_and_admin(db)
        headers = _auth_header(admin)
        store_id = store.id

        # Buat role kasir tanpa report_financial & pasang hourly_cost_rate
        cashier_role = db.query(Role).filter(Role.name == "Cashier").first()
        cashier_role.hourly_cost_rate = Decimal("25000.00")
        u_kasir = User(
            username=f"ksr_own_{tag.lower()}",
            password_hash=get_password_hash("KasirTest123"),
            full_name=f"Kasir Uji {tag}",
            role_id=cashier_role.id,
            warehouse_store_id=store_id,
            is_active=True,
            hourly_cost_rate=Decimal("30000.00"),
        )
        db.add(u_kasir)
        db.flush()
        kasir_headers = _auth_header(u_kasir)

        # Kehadiran & lembur hari ini (09:00 - 17:00) + lembur 2 jam
        db.add(EmployeeAttendance(
            store_id=store_id, user_id=u_kasir.id, attendance_date=today,
            check_in_time=datetime.combine(today, datetime.min.time()) + timedelta(hours=9),
            check_out_time=datetime.combine(today, datetime.min.time()) + timedelta(hours=17),
            work_duration_minutes=480,
        ))
        db.add(EmployeeOvertime(
            store_id=store_id, user_id=u_kasir.id, overtime_date=today,
            start_time="17:00:00", end_time="19:00:00", planned_minutes=120,
            reason="Shift puncak akhir pekan", status=RequestStatusEnum.APPROVED,
            approved_by=admin.id,
        ))

        # Shift dengan shortage Rp 75.000 + GL beban gaji 6101 naik >15% dibanding bulan lalu
        sh = ShiftLog(
            shift_number=f"SHF-CST-{tag}", register_no="POS-02", store_id=store_id,
            user_id=u_kasir.id, start_time=datetime.combine(today, datetime.min.time()) + timedelta(hours=10),
            discrepancy_amount=Decimal("-75000.00"), status=ShiftStatusEnum.CLOSED,
        )
        db.add(sh)
        db.flush()

        # 5 transaksi di jam 14:00
        for idx in range(5):
            db.add(Transaction(
                transaction_no=f"TRX-HM-{tag}-{idx}",
                shift_id=sh.id, store_id=store_id, user_id=u_kasir.id,
                subtotal=Decimal("50000.00"), grand_total=Decimal("50000.00"),
                payment_method=PaymentMethodEnum.CASH, pay_amount=Decimal("50000.00"),
                status="COMPLETED",
                created_at=datetime.combine(today, datetime.min.time()) + timedelta(hours=14, minutes=idx),
            ))

        from app.services.account_seed import seed_default_chart_of_accounts
        seed_default_chart_of_accounts(db)
        db.flush()
        acc_gaji = db.query(Account).filter(Account.code == "6101").first()
        acc_kas = db.query(Account).filter(Account.code == "1101").first()
        assert acc_gaji and acc_kas
        prev_date = today - timedelta(days=35)
        je_prev = JournalEntry(
            entry_no=f"JE-PRV-{tag}", store_id=store_id, entry_date=prev_date,
            period_year=prev_date.year, period_month=prev_date.month,
            source_type=JournalSourceTypeEnum.MANUAL_ADJUSTMENT, source_ref=f"MAN-PRV-{tag}",
            description="Gaji periode lalu", total_debit=Decimal("1000000.00"),
            total_credit=Decimal("1000000.00"), status=JournalEntryStatusEnum.POSTED,
            created_by=admin.id,
        )
        je_cur = JournalEntry(
            entry_no=f"JE-CUR-{tag}", store_id=store_id, entry_date=today,
            period_year=today.year, period_month=today.month,
            source_type=JournalSourceTypeEnum.MANUAL_ADJUSTMENT, source_ref=f"MAN-CUR-{tag}",
            description="Gaji periode ini", total_debit=Decimal("1500000.00"),
            total_credit=Decimal("1500000.00"), status=JournalEntryStatusEnum.POSTED,
            created_by=admin.id,
        )
        db.add_all([je_prev, je_cur])
        db.flush()
        db.add_all([
            JournalLine(journal_entry_id=je_prev.id, account_id=acc_gaji.id, store_id=store_id, debit=Decimal("1000000.00"), credit=Decimal("0.00")),
            JournalLine(journal_entry_id=je_prev.id, account_id=acc_kas.id, store_id=store_id, debit=Decimal("0.00"), credit=Decimal("1000000.00")),
            JournalLine(journal_entry_id=je_cur.id, account_id=acc_gaji.id, store_id=store_id, debit=Decimal("1500000.00"), credit=Decimal("0.00")),
            JournalLine(journal_entry_id=je_cur.id, account_id=acc_kas.id, store_id=store_id, debit=Decimal("0.00"), credit=Decimal("1500000.00")),
        ])

        prod = db.query(Product).first()
        if prod:
            db.add(StockMovement(
                movement_no=f"DMG-{tag}", product_id=prod.id, from_store_id=store_id,
                qty=Decimal("2.000"), unit_cost=Decimal("20000.00"),
                movement_type=MovementTypeEnum.DAMAGE_WRITE_OFF, reference_no=f"REF-DMG-{tag}",
                created_by=admin.id, created_at=datetime.combine(today, datetime.min.time()) + timedelta(hours=11),
            ))
        db.commit()

    # 1. Staffing Heatmap
    r_hm = client.get(f"/api/dashboard/analytics/staffing-heatmap?store_id={store_id}", headers=headers)
    assert r_hm.status_code == 200, r_hm.text
    hm = r_hm.json()
    assert hm["summary"]["total_overtime_hours"] >= 2.0
    assert hm["summary"]["estimated_overtime_cost"] >= 60000.0
    slot_14 = next((s for s in hm["slots"] if s["weekday"] == today.weekday() and s["hour"] == 14), None)
    assert slot_14 is not None
    assert slot_14["total_trx"] >= 5
    assert slot_14["est_labor_cost_hour"] >= 0

    # 2. Cost Efficiency
    r_ce = client.get(f"/api/dashboard/analytics/cost-efficiency?store_id={store_id}", headers=headers)
    assert r_ce.status_code == 200, r_ce.text
    ce = r_ce.json()
    assert ce["summary"]["cash_shortage"] >= 75000.0
    assert ce["summary"]["shrinkage_value"] >= 40000.0
    assert ce["summary"]["overtime_hours"] >= 2.0
    gaji_row = next((g for g in ce["gl_expenses"] if g["code"] == "6101"), None)
    assert gaji_row is not None and gaji_row["alert"] is True
    assert len(ce["savings_tips"]) >= 2

    # 3. RBAC: Kasir tanpa report_financial WAJIB ditolak 403 di cost-efficiency & upsert sales-targets
    assert client.get(f"/api/dashboard/analytics/cost-efficiency?store_id={store_id}", headers=kasir_headers).status_code == 403
    assert client.put(
        "/api/dashboard/analytics/sales-targets",
        headers=kasir_headers,
        json={"store_id": store_id, "period_year": today.year, "period_month": today.month, "target_revenue": 1000},
    ).status_code == 403
