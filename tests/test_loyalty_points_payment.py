import os
import sys
import time
import uuid
from datetime import datetime
from decimal import Decimal
import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from main import app
from app.database import get_db
from app.models import (
    Account, WarehouseStore, User, Role, Product, Category, ProductStock,
    Customer, CustomerTierEnum, CustomerPointMutation, ShiftLog, ShiftStatusEnum,
    Transaction, JournalEntry, JournalSourceTypeEnum, Promotion, DailyClosing,
    PaymentMethodEnum, DEFAULT_TIER_SPEND_PER_POINT
)
from app.auth import get_password_hash, create_access_token
from app.routers.pos_router import invalidate_promo_cache
from app.routers.customer_router import sync_single_customer_stats
from app.services.financial_report_service import get_income_statement
from desktop.receipt_formatter import ReceiptFormatter

client = TestClient(app)
RUN_TAG = f"{os.getpid() % 1000}_{int(time.time()) % 100000}"


def _extract_err(res):
    body = res.json()
    if isinstance(body, dict):
        if "error" in body and isinstance(body["error"], dict):
            return str(body["error"].get("message", ""))
        return str(body.get("detail", ""))
    return str(body)


@pytest.fixture(scope="module")
def loyalty_test_env():
    db = next(get_db())

    # Pastikan tidak ada promo umum mengganggu hitungan angka bersih
    db.query(Promotion).update({"is_active": False})
    db.commit()
    invalidate_promo_cache()

    store = db.query(WarehouseStore).filter(WarehouseStore.code == f"LP-STR-{RUN_TAG}").first()
    if not store:
        store = WarehouseStore(
            code=f"LP-STR-{RUN_TAG}",
            name=f"Toko Poin {RUN_TAG}",
            type="STORE",
            address="Jl. Poin Loyalty No. 1",
            phone="0811112223"
        )
        db.add(store)
        db.commit()
        db.refresh(store)

    role_admin = db.query(Role).filter(Role.name == "Admin").first()
    if not role_admin:
        role_admin = Role(name="Admin", description="Administrator")
        db.add(role_admin)
        db.commit()
        db.refresh(role_admin)

    user = db.query(User).filter(User.username == f"lp_admin_{RUN_TAG}").first()
    if not user:
        user = User(
            username=f"lp_admin_{RUN_TAG}",
            password_hash=get_password_hash("password123"),
            full_name="Kasir Poin Loyalty",
            role_id=role_admin.id,
            warehouse_store_id=store.id,
            is_active=True,
        )
        db.add(user)
        db.commit()
        db.refresh(user)

    cat = db.query(Category).filter(Category.name == f"Kategori Poin {RUN_TAG}").first()
    if not cat:
        cat = Category(name=f"Kategori Poin {RUN_TAG}", description="Uji Poin Loyalty")
        db.add(cat)
        db.commit()
        db.refresh(cat)

    # Produk harga tepat Rp 25.000 (bebas pajak agar angka deterministik)
    prod = db.query(Product).filter(Product.barcode == f"LP-PROD-{RUN_TAG}").first()
    if not prod:
        prod = Product(
            barcode=f"LP-PROD-{RUN_TAG}",
            sku=f"LP-SKU-{RUN_TAG}",
            name="Produk Loyalty Test 25K",
            category_id=cat.id,
            buy_price=Decimal("15000.00"),
            sell_price=Decimal("25000.00"),
            unit="PCS",
            min_warehouse_stock=1,
            min_display_stock=1,
            is_taxable=False,
            is_active=True,
        )
        db.add(prod)
        db.commit()
        db.refresh(prod)

    stock = db.query(ProductStock).filter(
        ProductStock.product_id == prod.id,
        ProductStock.warehouse_store_id == store.id
    ).first()
    if not stock:
        stock = ProductStock(
            product_id=prod.id,
            warehouse_store_id=store.id,
            stock_qty=Decimal("500.000"),
        )
        db.add(stock)
        db.commit()

    shift = ShiftLog(
        shift_number=f"Shift-LP-{RUN_TAG}",
        register_no="POS-LP",
        store_id=store.id,
        user_id=user.id,
        start_time=datetime.now(),
        initial_cash_float=Decimal("100000.00"),
        status=ShiftStatusEnum.OPEN,
    )
    db.add(shift)
    db.commit()
    db.refresh(shift)

    token = create_access_token(data={"sub": user.username, "role": role_admin.name})
    headers = {"Authorization": f"Bearer {token}"}

    return {
        "store_id": store.id,
        "user_id": user.id,
        "product_id": prod.id,
        "shift_id": shift.id,
        "headers": headers,
        "shift": shift,
    }


def _cleanup_open_shift_if_needed(shift_id: int):
    try:
        db = next(get_db())
        sh = db.query(ShiftLog).filter(ShiftLog.id == shift_id, ShiftLog.status == ShiftStatusEnum.OPEN).first()
        if sh:
            sh.status = ShiftStatusEnum.CLOSED
            db.commit()
    except Exception:
        pass


def _create_member_with_points(db, name: str, tier: CustomerTierEnum, initial_points: int = 0) -> Customer:
    suffix = uuid.uuid4().hex[:6].upper()
    cust = Customer(
        code=f"CUST-LP-{suffix}",
        name=name,
        phone=f"0899{int(uuid.uuid4().int) % 100000000:08d}",
        tier=tier,
        discount_percent=Decimal("0.00"),
        spend_per_point=Decimal("1000.00"),
        points_balance=initial_points,
        lifetime_points=initial_points,
        is_active=True,
    )
    db.add(cust)
    db.commit()
    db.refresh(cust)
    return cust


def test_uniform_point_rate_all_tiers(loyalty_test_env):
    """Seluruh tier member memakai tarif seragam 1 poin per Rp 1.000 tanpa pengali tier diferensial."""
    for tier in (
        CustomerTierEnum.REGULAR,
        CustomerTierEnum.SILVER,
        CustomerTierEnum.GOLD,
        CustomerTierEnum.PLATINUM,
    ):
        assert DEFAULT_TIER_SPEND_PER_POINT[tier] == 1000.0

    env = loyalty_test_env
    headers = env["headers"]
    db = next(get_db())

    # Uji melalui API create customer untuk memastikan default spend_per_point = 1000.0 di semua tier
    for idx, t_name in enumerate(("REGULAR", "SILVER", "GOLD", "PLATINUM"), start=1):
        res_c = client.post(
            "/api/customers",
            json={
                "name": f"Member Seragam {t_name} {RUN_TAG}",
                "phone": f"0877{RUN_TAG[-4:]}{idx:04d}",
                "tier": t_name,
            },
            headers=headers,
        )
        assert res_c.status_code == 200, res_c.text
        c_data = res_c.json()
        assert c_data["spend_per_point"] == 1000.0

        # Belanja 2 pcs @ Rp 25.000 = Rp 50.000 tunai -> semua tier dapat tepat int(grand_total // 1000)
        res_pos = client.post(
            "/api/pos/checkout",
            json={
                "shift_id": env["shift_id"],
                "store_id": env["store_id"],
                "customer_id": c_data["id"],
                "customer_name": c_data["name"],
                "payment_method": "CASH",
                "pay_amount": 50000.0,
                "items": [{"product_id": env["product_id"], "qty": 2, "sell_price": 25000.0}],
            },
            headers=headers,
        )
        assert res_pos.status_code == 200, res_pos.text
        rcpt = res_pos.json()["receipt"]
        expected_pts = int(rcpt["grand_total"] // 1000)
        assert rcpt["points_earned"] == expected_pts


def test_point_payment_validation_guards(loyalty_test_env):
    """Menolak pembayaran poin tanpa member, saldo kurang, pecahan, atau kelebihan di Split Bill."""
    env = loyalty_test_env
    headers = env["headers"]
    db = next(get_db())

    low_cust = _create_member_with_points(db, f"Saldo Kurang {RUN_TAG}", CustomerTierEnum.REGULAR, initial_points=10000)

    # 1. Non-member / Umum ditolak (standalone POINT & SPLIT POINT)
    res_walkin = client.post(
        "/api/pos/checkout",
        json={
            "shift_id": env["shift_id"],
            "store_id": env["store_id"],
            "customer_name": "Umum",
            "payment_method": "POINT",
            "pay_amount": 25000.0,
            "items": [{"product_id": env["product_id"], "qty": 1, "sell_price": 25000.0}],
        },
        headers=headers,
    )
    assert res_walkin.status_code == 400
    assert "member" in _extract_err(res_walkin).lower()

    # 2. Saldo poin kurang ditolak
    res_short = client.post(
        "/api/pos/checkout",
        json={
            "shift_id": env["shift_id"],
            "store_id": env["store_id"],
            "customer_id": low_cust.id,
            "customer_name": low_cust.name,
            "payment_method": "POINT",
            "pay_amount": 25000.0,
            "items": [{"product_id": env["product_id"], "qty": 1, "sell_price": 25000.0}],
        },
        headers=headers,
    )
    assert res_short.status_code == 400
    assert "tidak mencukupi" in _extract_err(res_short).lower()

    # 3. Pecahan poin ditolak pada Split Bill
    res_frac = client.post(
        "/api/pos/checkout",
        json={
            "shift_id": env["shift_id"],
            "store_id": env["store_id"],
            "customer_id": low_cust.id,
            "customer_name": low_cust.name,
            "payment_method": "SPLIT",
            "pay_amount": 25000.0,
            "items": [{"product_id": env["product_id"], "qty": 1, "sell_price": 25000.0}],
            "split_payments": [
                {"payment_method": "POINT", "amount": 5000.50},
                {"payment_method": "CASH", "amount": 19999.50},
            ],
        },
        headers=headers,
    )
    assert res_frac.status_code == 400

    # 4. Porsi poin melebihi tagihan pada Split Bill ditolak (tidak ada kembalian tunai dari poin)
    rich_cust = _create_member_with_points(db, f"Saldo Cukup Guard {RUN_TAG}", CustomerTierEnum.REGULAR, initial_points=100000)
    res_over = client.post(
        "/api/pos/checkout",
        json={
            "shift_id": env["shift_id"],
            "store_id": env["store_id"],
            "customer_id": rich_cust.id,
            "customer_name": rich_cust.name,
            "payment_method": "SPLIT",
            "pay_amount": 30000.0,
            "items": [{"product_id": env["product_id"], "qty": 1, "sell_price": 25000.0}],
            "split_payments": [
                {"payment_method": "POINT", "amount": 30000.0},
            ],
        },
        headers=headers,
    )
    assert res_over.status_code == 400
    db.refresh(low_cust)
    assert low_cust.points_balance == 10000


def test_point_standalone_checkout_mutation_and_idempotency(loyalty_test_env):
    """Pembayaran penuh memakai Poin: potong saldo, tidak menambah kas laci, 0 poin baru, idempoten."""
    env = loyalty_test_env
    headers = env["headers"]
    db = next(get_db())

    cust = _create_member_with_points(db, f"Full Poin Member {RUN_TAG}", CustomerTierEnum.REGULAR, initial_points=80000)
    shift_before = db.query(ShiftLog).filter(ShiftLog.id == env["shift_id"]).first()
    db.refresh(shift_before)
    cash_before = float(shift_before.total_cash_sales or 0)
    pt_sales_before = float(shift_before.total_point_sales or 0)

    idem_key = str(uuid.uuid4())
    payload = {
        "shift_id": env["shift_id"],
        "store_id": env["store_id"],
        "customer_id": cust.id,
        "customer_name": cust.name,
        "payment_method": "POINT",
        "pay_amount": 50000.0,
        "idempotency_key": idem_key,
        "items": [{"product_id": env["product_id"], "qty": 2, "sell_price": 25000.0}],
    }

    res1 = client.post("/api/pos/checkout", json=payload, headers=headers)
    assert res1.status_code == 200, res1.text
    rcpt1 = res1.json()["receipt"]
    trx_no = rcpt1["transaction_no"]
    assert rcpt1["payment_method"] == "POINT"
    assert rcpt1["points_redeemed"] == 50000
    assert rcpt1["points_earned"] == 0
    assert rcpt1["points_balance"] == 30000
    assert rcpt1["change_amount"] == 0.0

    # Idempotent replay tidak memotong poin 2x
    res2 = client.post("/api/pos/checkout", json=payload, headers=headers)
    assert res2.status_code == 200, res2.text
    rcpt2 = res2.json()["receipt"]
    assert rcpt2["transaction_no"] == trx_no
    assert rcpt2["points_redeemed"] == 50000
    assert rcpt2["points_earned"] == 0
    assert rcpt2["points_balance"] == 30000

    # Shift kas tunai tidak berubah; total_point_sales bertambah Rp 50.000
    db.rollback()
    shift_after = db.query(ShiftLog).filter(ShiftLog.id == env["shift_id"]).first()
    assert float(shift_after.total_cash_sales or 0) == cash_before
    assert float(shift_after.total_point_sales or 0) == pt_sales_before + 50000.0

    # Cek reprint & riwayat mutasi poin
    res_rep = client.get(f"/api/pos/transactions/{trx_no}", headers=headers)
    assert res_rep.status_code == 200
    assert res_rep.json()["points_redeemed"] == 50000
    assert res_rep.json()["points_earned"] == 0

    res_mut = client.get(f"/api/customers/{cust.id}/point-mutations", headers=headers)
    assert res_mut.status_code == 200
    mut_items = res_mut.json()["items"]
    assert len(mut_items) == 1
    assert mut_items[0]["mutation_type"] == "REDEEM"
    assert mut_items[0]["points_delta"] == -50000
    assert mut_items[0]["balance_after"] == 30000
    assert mut_items[0]["transaction_no"] == trx_no


def test_split_bill_point_cash_qris_return_and_eod_gl(loyalty_test_env):
    """Split Bill Poin+Tunai+QRIS, no double-dipping, sync stats, retur pulihkan poin + jurnal 6106 EOD & Return."""
    env = loyalty_test_env
    headers = env["headers"]
    db = next(get_db())

    cust = _create_member_with_points(db, f"Split Return Member {RUN_TAG}", CustomerTierEnum.REGULAR, initial_points=60000)

    # Beli 2 pcs (Rp 50.000): bayar Poin 20.000 + Tunai 25.000 (kembalian tunai 5.000 -> net Tunai 20.000) + QRIS 10.000
    res_co = client.post(
        "/api/pos/checkout",
        json={
            "shift_id": env["shift_id"],
            "store_id": env["store_id"],
            "customer_id": cust.id,
            "customer_name": cust.name,
            "payment_method": "SPLIT",
            "pay_amount": 55000.0,
            "items": [{"product_id": env["product_id"], "qty": 2, "sell_price": 25000.0}],
            "split_payments": [
                {"payment_method": "POINT", "amount": 20000.0},
                {"payment_method": "CASH", "amount": 25000.0},
                {"payment_method": "QRIS", "amount": 10000.0, "reference_no": "QRIS-SPLIT-LP"},
            ],
        },
        headers=headers,
    )
    assert res_co.status_code == 200, res_co.text
    rcpt = res_co.json()["receipt"]
    trx_no = rcpt["transaction_no"]
    assert rcpt["change_amount"] == 5000.0
    assert rcpt["points_redeemed"] == 20000
    # Hanya porsi non-poin (Rp 30.000) yang menghasilkan poin: 30 poin!
    assert rcpt["points_earned"] == 30
    assert rcpt["points_balance"] == 40030

    # Mutasi poin: EARN (+30 -> 40030) dan REDEEM (-20000 -> 40000)
    res_mut = client.get(f"/api/customers/{cust.id}/point-mutations", headers=headers)
    assert res_mut.status_code == 200
    m_types = {m["mutation_type"]: m["points_delta"] for m in res_mut.json()["items"]}
    assert m_types["REDEEM"] == -20000
    assert m_types["EARN"] == 30

    # Sync / recalculate customer stats TIDAK boleh mengembalikan 20.000 poin yg sudah dipakai
    db.rollback()
    cust_locked = db.query(Customer).filter(Customer.id == cust.id).first()
    sync_single_customer_stats(db, cust_locked)
    db.commit()
    db.refresh(cust_locked)
    assert cust_locked.points_balance == 40030
    assert cust_locked.lifetime_points == 60030

    # Retur 1 pcs (Rp 25.000 dari nota Rp 50.000 yang 40% poin):
    # -> Poin dipulihkan 10.000, Dana Cash keluar Rp 15.000, Clawback reward Rp 15.000 // 1000 = 15 poin
    res_ret = client.post(
        "/api/pos/return",
        json={
            "shift_id": env["shift_id"],
            "store_id": env["store_id"],
            "transaction_no": trx_no,
            "refund_method": "CASH",
            "notes": "Uji retur sebagian split poin",
            "items": [{"product_id": env["product_id"], "qty": 1, "reason": "Batal"}],
        },
        headers=headers,
    )
    assert res_ret.status_code == 200, res_ret.text
    r_sum = res_ret.json()["return_summary"]
    assert r_sum["total_refund_amount"] == 25000.0
    assert r_sum["point_refund_amount"] == 10000.0
    assert r_sum["points_restored"] == 10000
    assert r_sum["cash_refund_amount"] == 15000.0

    # Cek saldo akhir member = 40030 + 10000 - 15 = 50015
    db.rollback()
    cust_locked = db.query(Customer).filter(Customer.id == cust.id).first()
    assert cust_locked.points_balance == 50015

    # Cek jurnal retur membalik beban 6106 di sisi Kredit sebesar 10.000 dan seimbang
    sr_no = res_ret.json()["return_no"]
    sr_je = db.query(JournalEntry).filter(
        JournalEntry.source_type == JournalSourceTypeEnum.SALES_RETURN,
        JournalEntry.source_ref == sr_no
    ).first()
    assert sr_je is not None
    assert sr_je.total_debit == sr_je.total_credit
    ret_6106 = [ln for ln in sr_je.lines if ln.account and ln.account.code == "6106"]
    assert len(ret_6106) == 1
    assert Decimal(str(ret_6106[0].credit)) == Decimal("10000.00")

    # Tutup Shift & EOD Close-The-Day -> Pastikan EOD Jurnal mendebit 6106 Beban Penukaran Poin Member
    shift_obj = db.query(ShiftLog).filter(ShiftLog.id == env["shift_id"]).first()
    exp_cash = float(shift_obj.initial_cash_float or 0) + float(shift_obj.total_cash_sales or 0)
    res_close_shift = client.post(
        "/api/shifts/close",
        json={
            "shift_id": env["shift_id"],
            "actual_cash_counted": exp_cash,
            "discrepancy_note": "Pas fisik",
        },
        headers=headers,
    )
    assert res_close_shift.status_code == 200, res_close_shift.text
    x_rep = res_close_shift.json()["x_report"]
    # Net point sales di shift = 50.000 (full poin) + 20.000 (split) - 10.000 (retur poin) = 60.000
    assert x_rep["total_point_sales"] == 60000.0
    assert "Poin Member" in ReceiptFormatter.format_x_report(x_rep)

    today_str = datetime.now().strftime("%Y-%m-%d")
    res_eod = client.post(
        "/api/eod/close-day",
        json={"store_id": env["store_id"], "closing_date": today_str, "notes": "EOD Loyalty Test"},
        headers=headers,
    )
    assert res_eod.status_code == 200, res_eod.text
    z_rep = res_eod.json()["z_report"]
    assert z_rep["total_point"] == 60000.0
    assert "Poin Member" in ReceiptFormatter.format_z_report(z_rep)

    db.rollback()
    eod_je = db.query(JournalEntry).filter(
        JournalEntry.store_id == env["store_id"],
        JournalEntry.source_type == JournalSourceTypeEnum.EOD_SALES,
        JournalEntry.entry_date == datetime.now().date(),
    ).first()
    assert eod_je is not None
    assert eod_je.total_debit == eod_je.total_credit
    eod_6106 = [ln for ln in eod_je.lines if ln.account and ln.account.code == "6106"]
    assert len(eod_6106) == 1
    assert Decimal(str(eod_6106[0].debit)) == Decimal("70000.00")

    # Cek Laporan Laba Rugi memuat akun 6106 di Beban Usaha Operasional dengan saldo neto 60.000
    inc_stmt = get_income_statement(
        db=db,
        start_date=datetime.now().date(),
        end_date=datetime.now().date(),
        store_id=env["store_id"],
    )
    opex_map = {row["code"]: row for row in inc_stmt["operating_expenses"]["items"]}
    assert "6106" in opex_map
    assert Decimal(str(opex_map["6106"]["amount"])) == Decimal("60000.00")


def test_point_payment_blocked_in_offline_sqlite(loyalty_test_env, monkeypatch):
    """Mode offline SQLite harus menolak checkout pembayaran Poin Member."""
    from fastapi import HTTPException
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from app.database import Base
    from app.routers.pos_router import pos_checkout
    from app.schemas import POSCheckoutSchema, CartItemSchema

    sqlite_engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(bind=sqlite_engine)
    SessionSQLite = sessionmaker(bind=sqlite_engine)
    s_db = SessionSQLite()

    env = loyalty_test_env

    class MockUser:
        id = env["user_id"]
        username = "lp_admin"
        full_name = "Kasir Poin"
        warehouse_store_id = env["store_id"]
        class role:
            name = "Admin"

    payload = POSCheckoutSchema(
        shift_id=1,
        store_id=env["store_id"],
        customer_id=1,
        customer_name="Member Offline",
        payment_method=PaymentMethodEnum.POINT,
        pay_amount=25000.0,
        items=[CartItemSchema(product_id=env["product_id"], qty=1, sell_price=25000.0)],
    )
    with pytest.raises(HTTPException) as exc:
        pos_checkout(payload=payload, current_user=MockUser(), db=s_db)
    assert exc.value.status_code == 400
    assert "offline" in exc.value.detail.lower() or "online" in exc.value.detail.lower()
    s_db.close()
    _cleanup_open_shift_if_needed(env["shift_id"])


def test_receipt_formatter_renders_redeemed_points():
    """Struk 58mm & 80mm menampilkan Poin Digunakan, - POINT, dan Sisa Saldo Poin."""
    sample_split = {
        "store_name": "TOKOKU RETAIL",
        "transaction_no": "TRX-PT-001",
        "created_at": "2026-11-27 14:00:00",
        "cashier_name": "Kasir Uji",
        "customer_name": "Member Setia",
        "items": [{"product_name": "Kopi Susu", "qty": 1, "sell_price": 50000.0, "subtotal": 50000.0}],
        "subtotal": 50000.0,
        "discount_promo": 0.0,
        "grand_total": 50000.0,
        "payment_method": "SPLIT",
        "pay_amount": 50000.0,
        "change_amount": 0.0,
        "split_payments": [
            {"payment_method": "POINT", "amount": 20000.0, "pay_amount": 20000.0},
            {"payment_method": "QRIS", "amount": 30000.0, "pay_amount": 30000.0},
        ],
        "points_redeemed": 20000,
        "points_earned": 30,
        "points_balance": 10030,
    }
    txt = ReceiptFormatter.format_sale_receipt(sample_split, width=48)
    assert "- POINT" in txt
    assert "Poin Digunakan" in txt
    assert "-20000 Poin" in txt
    assert "+30 Poin" in txt
    assert "10030 Poin" in txt
