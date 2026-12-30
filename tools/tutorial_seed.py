"""
Seeder database SQLite terisolasi khusus perekaman Video Tutorial TOKOKU.
Tidak pernah menyentuh database produksi pos_inventory_db.
"""

import base64
import io
import json
import os
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Optional

from PIL import Image, ImageDraw, ImageFont

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


def make_avatar_data_uri(initials: str, shirt_rgb: tuple[int, int, int], bg_rgb: tuple[int, int, int]) -> str:
    """Buat avatar karyawan bersih rasio 6:8 berbentuk PNG Data URI."""
    from desktop.views.employee_id_card_view import _prepare_photo_6x8_data_uri

    w, h = 240, 320
    img = Image.new("RGB", (w, h), bg_rgb)
    draw = ImageDraw.Draw(img)

    # Bahu / seragam karyawan
    draw.ellipse([40, 210, 200, 380], fill=shirt_rgb)
    # Leher & wajah sederhana bersih
    skin = (242, 205, 178)
    draw.rectangle([104, 165, 136, 222], fill=skin)
    draw.ellipse([72, 68, 168, 176], fill=skin)
    # Rambut atas
    draw.chord([68, 54, 172, 132], start=180, end=360, fill=(38, 42, 52))
    # Badge inisial di sudut kanan bawah seragam
    draw.rounded_rectangle([146, 250, 222, 294], radius=8, fill=(255, 255, 255))
    try:
        font = ImageFont.truetype(r"C:\Windows\Fonts\segoeuib.ttf", 22)
    except Exception:
        font = ImageFont.load_default()
    draw.text((160, 258), initials[:3].upper(), fill=(15, 118, 110), font=font)

    tmp_buf = io.BytesIO()
    img.save(tmp_buf, format="PNG")
    tmp_buf.seek(0)
    return _prepare_photo_6x8_data_uri(Image.open(tmp_buf))


def make_store_logo_data_uri() -> str:
    """Buat logo toko kotak PNG Data URI untuk header & kartu ID."""
    img = Image.new("RGBA", (128, 128), (15, 118, 110, 255))
    draw = ImageDraw.Draw(img)
    draw.rounded_rectangle([6, 6, 122, 122], radius=22, outline=(255, 255, 255, 220), width=4)
    try:
        font = ImageFont.truetype(r"C:\Windows\Fonts\segoeuib.ttf", 44)
    except Exception:
        font = ImageFont.load_default()
    draw.text((28, 36), "TK", fill=(255, 255, 255, 255), font=font)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")


def make_dummy_static_qris(merchant_name: str = "TOKOKU NUSANTARA", city: str = "SEMARANG") -> str:
    """Bangun string QRIS Merchant Statis (Tag 01=11, MCC 5411) valid CRC-16 khusus video tutorial."""
    from app.services.payment_gateway_adapter import _generate_crc16_ccitt, validate_emvco_qris_payload

    sub26 = "0014ID.CO.QRIS.WWW01189360091430001234560215ID10200001234560303UMI"
    sub51 = "0014ID.CO.QRIS.WWW0215ID10200001234560303UMI"
    m_name = (merchant_name or "TOKOKU NUSANTARA")[:25].strip().upper()
    m_city = (city or "SEMARANG")[:15].strip().upper()
    tags = [
        ("00", "01"),
        ("01", "11"),
        ("26", sub26),
        ("51", sub51),
        ("52", "5411"),
        ("53", "360"),
        ("58", "ID"),
        ("59", m_name),
        ("60", m_city),
        ("61", "50123"),
    ]
    no_crc = "".join(f"{t}{len(v):02d}{v}" for t, v in tags) + "6304"
    payload = f"{no_crc}{_generate_crc16_ccitt(no_crc)}"
    validate_emvco_qris_payload(payload, require_static_merchant=True)
    return payload


def _clone_existing_data(source_db_url: str, target_engine) -> Optional[int]:
    """
    Salin subset data eksisting (MySQL) ke SQLite tutorial. Sumber dibuka READ ONLY
    (hanya SELECT). Mengembalikan store_id hasil salinan, atau None bila sumber tidak siap.
    """
    from sqlalchemy import JSON, create_engine, inspect, text
    from app.database import Base

    src = create_engine(source_db_url, pool_pre_ping=True)
    tables = Base.metadata.tables
    try:
        with src.connect() as s:
            s.execute(text("SET SESSION TRANSACTION READ ONLY"))
            src_cols = {}

            def cols_of(name):
                if name not in src_cols:
                    src_cols[name] = {c["name"] for c in inspect(src).get_columns(name)}
                return [c for c in tables[name].columns.keys() if c in src_cols[name]]

            def fetch(name, where="1=1", params=None, tail=""):
                cols = cols_of(name)
                sql = f"SELECT {', '.join(f'`{c}`' for c in cols)} FROM `{name}` WHERE {where} {tail}"
                return [dict(r._mapping) for r in s.execute(text(sql), params or {})]

            store = fetch("warehouses_stores", "is_active = 1", tail="ORDER BY id LIMIT 1")
            if not store:
                return None
            sid = store[0]["id"]
            prod_ids = [r[0] for r in s.execute(text("""
                SELECT p.id FROM products p
                JOIN product_stocks ps ON ps.product_id = p.id AND ps.warehouse_store_id = :sid
                WHERE p.is_active = 1 AND p.barcode <> '' AND p.sell_price BETWEEN 2000 AND 50000
                GROUP BY p.id, p.sell_price HAVING SUM(ps.stock_qty) >= 10
                ORDER BY (p.sell_price > 15000), p.id LIMIT 120
            """), {"sid": sid})]
            if not prod_ids:
                return None
            pid_sql = ",".join(str(int(i)) for i in prod_ids)
            products = fetch("products", f"id IN ({pid_sql})")
            sup_ids = {p["supplier_id"] for p in products if p.get("supplier_id")}
            sup_sql = ",".join(str(int(i)) for i in sup_ids) or "0"

            data = {
                "roles": fetch("roles"),
                "warehouses_stores": store,
                "pos_terminals": fetch("pos_terminals", "store_id = :sid", {"sid": sid}),
                "racks_shelves": fetch("racks_shelves", "warehouse_store_id = :sid", {"sid": sid}),
                "units": fetch("units"),
                "categories": fetch("categories"),
                "accounts": fetch("accounts"),
                "users": fetch("users", "is_active = 1", tail="ORDER BY id LIMIT 10"),
                "suppliers": fetch("suppliers", f"id IN ({sup_sql}) OR id IN (SELECT id FROM (SELECT id FROM suppliers WHERE is_active = 1 ORDER BY id LIMIT 30) t)"),
                "customers": fetch("customers"),
                "products": products,
                "product_stocks": fetch("product_stocks", f"warehouse_store_id = :sid AND product_id IN ({pid_sql})", {"sid": sid}),
                "product_avg_costs": fetch("product_avg_costs", f"store_id = :sid AND product_id IN ({pid_sql})", {"sid": sid}),
                "daily_closings": fetch("daily_closings", "store_id = :sid", {"sid": sid}, "ORDER BY closing_date DESC LIMIT 15"),
                "monthly_closings": fetch("monthly_closings", "store_id = :sid", {"sid": sid}, "ORDER BY id DESC LIMIT 6"),
            }
    except Exception as exc:
        print(f"[Tutorial Seed] Sumber data eksisting tidak bisa dibaca, pakai dummy: {exc}")
        return None
    finally:
        src.dispose()

    # Kredensial produksi tidak ikut tersalin: semua akun demo memakai sandi admin123
    from app.auth import get_password_hash
    demo_hash = get_password_hash("admin123")
    for u in data["users"]:
        u.update(password_hash=demo_hash, failed_login_attempts=0, locked_until=None, must_change_password=False)

    with target_engine.begin() as t:
        t.exec_driver_sql("PRAGMA foreign_keys=OFF")
        for name, rows in data.items():
            if not rows:
                continue
            json_cols = [c.name for c in tables[name].columns if isinstance(c.type, JSON)]
            for r in rows:
                for c in json_cols:
                    if isinstance(r.get(c), str):
                        r[c] = json.loads(r[c])
            t.execute(tables[name].delete())
            t.execute(tables[name].insert(), rows)
        t.exec_driver_sql("PRAGMA foreign_keys=ON")
    return sid


def seed_tutorial_database(db_path: str, source_db_url: Optional[str] = None) -> str:
    """
    Bangun ulang SQLite DB terisolasi untuk perekaman tutorial.
    source_db_url (MySQL) -> salinan read-only data eksisting + dummy untuk modul kosong.
    """
    db_file = Path(db_path).resolve()
    db_file.parent.mkdir(parents=True, exist_ok=True)
    for ext in ("", "-wal", "-shm"):
        p = Path(str(db_file) + ext)
        if p.exists():
            p.unlink()

    os.environ["DATABASE_URL"] = f"sqlite:///{db_file.as_posix()}"
    os.environ["ALLOW_SQLITE_FALLBACK"] = "true"

    from app.database import Base, SessionLocal, engine
    from app.migrations import ensure_orm_columns_exist, run_all_migrations
    from app.models import (
        AccountsReceivable,
        DailyClosing,
        POSTerminal,
        Product,
        ProductStock,
        RackShelf,
        Role,
        Supplier,
        User,
        WarehouseStore,
    )
    from app.seed_data import seed_initial_data
    from app.services.account_seed import seed_default_chart_of_accounts

    Base.metadata.create_all(bind=engine)
    run_all_migrations(engine)
    ensure_orm_columns_exist(engine)

    cloned_sid = _clone_existing_data(source_db_url, engine) if (source_db_url or "").startswith("mysql") else None

    db = SessionLocal()
    db.expire_on_commit = False  # prods/admin_user dipakai setelah sesi ditutup
    try:
        if cloned_sid is None:
            os.environ["TOKOKU_SEED_ADMIN_PASSWORD"] = "admin123"
            seed_initial_data(db, include_sample_products=True)
            for demo_u in db.query(User).all():
                demo_u.must_change_password = False
        seed_default_chart_of_accounts(db)

        if cloned_sid is None:
            store = db.query(WarehouseStore).order_by(WarehouseStore.id.asc()).first()
        else:
            store = db.get(WarehouseStore, cloned_sid)
        if store and cloned_sid is None:
            store.name = "TOKOKU NUSANTARA"
            store.address = "Jl. Pemuda No. 88 Semarang Tengah"
            store.phone = "Telp. 024-3551234"
        if store and (cloned_sid is None or not store.logo):
            store.logo = make_store_logo_data_uri()
        if store:
            from app.services.payment_gateway_adapter import validate_emvco_qris_payload
            cur_qris = (getattr(store, "qris_static_payload", None) or "").strip()
            qris_ok = False
            if cur_qris:
                try:
                    validate_emvco_qris_payload(cur_qris, require_static_merchant=True)
                    qris_ok = True
                except ValueError:
                    qris_ok = False
            if cloned_sid is None or not qris_ok:
                store.qris_static_payload = make_dummy_static_qris(store.name or "TOKOKU NUSANTARA", "SEMARANG")

        # Lengkapi foto profil & NIK karyawan untuk ID Card & RBAC
        avatar_specs = {
            "admin": ("ADM", (15, 118, 110), (226, 232, 240), "202401001"),
            "kasir1": ("KSR", (2, 132, 199), (241, 245, 249), "202401002"),
            "spv1": ("SPV", (180, 83, 9), (248, 250, 252), "202401003"),
            "gudang1": ("GDG", (71, 85, 105), (241, 245, 249), "202401004"),
        }
        for uname, (ini, shirt, bg, nik) in avatar_specs.items():
            u = db.query(User).filter(User.username == uname).first()
            if u:
                if cloned_sid is None or not u.photo:
                    u.photo = make_avatar_data_uri(ini, shirt, bg)
                if not u.nik:
                    u.nik = nik
        db.commit()

        store_id = store.id if store else 1
        admin_user = db.query(User).filter(User.username == "admin").first()
        kasir_user = (
            db.query(User).filter(User.username == "kasir1").first()
            or db.query(User).join(Role).filter(Role.name == "Cashier", User.is_active == True).order_by(User.id).first()
        )
        # Produk murah dulu agar demo promo & uang cepat POS rapi (didefinisikan sebelum sup1)
        prods = sorted(
            db.query(Product).filter(Product.is_active == True).all(),
            key=lambda p: (not (2000 <= float(p.sell_price or 0) <= 12000), p.id),
        )
        sup1 = (
            db.get(Supplier, prods[0].supplier_id) if (prods and getattr(prods[0], "supplier_id", None)) else None
        ) or db.query(Supplier).order_by(Supplier.id.asc()).first()
        rack_disp = db.query(RackShelf).filter(RackShelf.warehouse_store_id == store_id, RackShelf.is_display_rack == True).first()
        if rack_disp is None and cloned_sid is not None:
            rack_disp = RackShelf(warehouse_store_id=store_id, code="R-DSP", name="RAK DISPLAY DEMO", is_display_rack=True)
            db.add(rack_disp)
            db.flush()
        if cloned_sid is not None and not db.query(POSTerminal).filter(POSTerminal.store_id == store_id).first():
            db.add(POSTerminal(code="POS-01", name="Kasir Station 1", store_id=store_id))
        if cloned_sid is not None and rack_disp is not None:
            # Stok rak display hanya di salinan SQLite: 10 produk teratas siap di-scan POS
            for p in prods[:10]:
                ps = db.query(ProductStock).filter_by(warehouse_store_id=store_id, product_id=p.id, rack_shelf_id=rack_disp.id).first()
                if ps is None:
                    db.add(ProductStock(warehouse_store_id=store_id, product_id=p.id, rack_shelf_id=rack_disp.id, stock_qty=60))
                elif ps.stock_qty < 30:
                    ps.stock_qty = 60
        db.commit()
        term = db.query(POSTerminal).filter(POSTerminal.store_id == store_id).order_by(POSTerminal.id).first()
        terminal_code = term.code if term else "POS-01"
        store_name = store.name if store else "TOKOKU"
        store_qris_static = (getattr(store, "qris_static_payload", None) or "") if store else ""
    finally:
        db.close()

    # Seed alur transaksi realistis melalui FastAPI TestClient agar akuntansi, stok & ledger 100% sinkron
    from fastapi.testclient import TestClient
    from main import app

    client = TestClient(app)
    tok = client.post("/api/auth/login", json={"username": "admin", "password": "admin123"})
    assert tok.status_code == 200, f"Login demo gagal: {tok.text}"
    hdr = {"Authorization": f"Bearer {tok.json()['access_token']}"}

    # 1. Pelanggan Member (Platinum / Gold / Silver)
    customers = []
    for c_payload in [
        {"code": "MBR-001", "name": "Budi Santoso", "phone": "08123456001", "city": "Semarang", "tier": "PLATINUM", "points_balance": 245},
        {"code": "MBR-002", "name": "Siti Aminah", "phone": "08123456002", "city": "Semarang", "tier": "GOLD", "points_balance": 120},
        {"code": "MBR-003", "name": "Toko Berkah Jaya", "phone": "08123456003", "city": "Kendal", "tier": "SILVER", "points_balance": 65},
    ]:
        r = client.post("/api/customers", json=c_payload, headers=hdr)
        if r.status_code in (200, 201):
            customers.append(r.json())

    # 2. Promosi BOGO & Antrean Price Tag
    if len(prods) >= 5:
        p_teh = prods[4]
        p_mie = prods[0]
        def _lbl(name, limit=22):
            name = " ".join(name.split()).title()
            return name if len(name) <= limit else name[:limit].rsplit(" ", 1)[0]

        teh_lbl, mie_lbl = _lbl(p_teh.name), _lbl(p_mie.name)
        client.post("/api/products/promotions", json={
            "code": "PRM-BOGO-TEH",
            "name": f"Beli 3 {teh_lbl} Gratis 1 {mie_lbl}",
            "promo_type": "BUY_X_GET_Y",
            "product_id": p_teh.id,
            "reward_product_id": p_mie.id,
            "min_purchase_qty": 3,
            "reward_qty": 1,
            "floor_price_protection": True,
            "target_tier": "ALL",
            "auto_price_tag": True,
            "start_date": str(date.today()),
            "end_date": str(date.today() + timedelta(days=14)),
            "is_active": True,
        }, headers=hdr)
        client.post("/api/products/price-tags/queue-batch", json={
            "product_ids": [p.id for p in prods[:4]]
        }, headers=hdr)

    # 3. Buka Shift POS-01 + Mutasi Kas + Transaksi POS + Retur Jual
    sh_res = client.post("/api/shifts/open", json={
        "store_id": store_id,
        "shift_number": "SHIFT-001",
        "register_no": terminal_code,
        "initial_cash_float": 500000.0,
    }, headers=hdr)
    shift_id = sh_res.json().get("id") or sh_res.json().get("shift", {}).get("id") if sh_res.status_code in (200, 201) else 1

    client.post("/api/shifts/cash-movement", json={
        "shift_id": shift_id, "movement_type": "IN", "amount": 200000.0,
        "category": "Tambah Modal Laci", "person_in_charge": "Budi SPV", "notes": "Uang kembalian pecahan kecil",
    }, headers=hdr)
    client.post("/api/shifts/cash-movement", json={
        "shift_id": shift_id, "movement_type": "OUT", "amount": 45000.0,
        "category": "ATK & Kebersihan", "person_in_charge": "Siti Kasir", "notes": "Pembelian tisu & pulpen kasir",
    }, headers=hdr)

    rack_id = rack_disp.id if rack_disp else None
    cust_id = customers[0]["id"] if customers else None
    trx1_no = None
    if len(prods) >= 6:
        ck1 = client.post("/api/pos/checkout", json={
            "shift_id": shift_id, "store_id": store_id,
            "customer_id": cust_id, "customer_name": "Budi Santoso",
            "payment_method": "CASH", "pay_amount": 100000.0,
            "items": [
                {"product_id": prods[0].id, "rack_shelf_id": rack_id, "qty": 4, "sell_price": float(prods[0].sell_price)},
                {"product_id": prods[5].id, "rack_shelf_id": rack_id, "qty": 2, "sell_price": float(prods[5].sell_price)},
            ],
        }, headers=hdr)
        if ck1.status_code == 200:
            trx1_no = ck1.json().get("receipt", {}).get("transaction_no")

        client.post("/api/pos/checkout", json={
            "shift_id": shift_id, "store_id": store_id, "customer_name": "Pelanggan Umum",
            "payment_method": "QRIS", "pay_amount": float(prods[2].sell_price) * 3 + float(prods[6].sell_price),
            "reference_no": "QRIS-DEMO-8812",
            "items": [
                {"product_id": prods[2].id, "rack_shelf_id": rack_id, "qty": 3, "sell_price": float(prods[2].sell_price)},
                {"product_id": prods[6].id, "rack_shelf_id": rack_id, "qty": 1, "sell_price": float(prods[6].sell_price)},
            ],
        }, headers=hdr)

    if trx1_no and len(prods) >= 1:
        client.post("/api/pos/return", json={
            "transaction_no": trx1_no, "shift_id": shift_id, "store_id": store_id,
            "items": [{"product_id": prods[0].id, "rack_shelf_id": rack_id, "qty": 1, "reason": "Kemasan penyok"}],
            "refund_method": "CASH", "notes": "Retur contoh tutorial kasir",
        }, headers=hdr)

    # 4. Pengadaan PR -> PO -> BPB (Utang AP) -> Retur Beli
    if sup1 and len(prods) >= 3:
        pr_res = client.post("/api/procurement/requests", json={
            "store_id": store_id, "supplier_id": sup1.id,
            "required_date": str(date.today() + timedelta(days=3)),
            "notes": "Restok mingguan makanan & minuman",
            "items": [{"product_id": prods[0].id, "requested_qty": 40, "buy_price": float(prods[0].buy_price)}],
        }, headers=hdr)
        pr_id = pr_res.json().get("id") if pr_res.status_code in (200, 201) else None
        if pr_id:
            client.put(f"/api/procurement/requests/{pr_id}/approve", json={"status": "APPROVED"}, headers=hdr)

        po_res = client.post("/api/procurement/orders", json={
            "request_id": pr_id, "store_id": store_id, "supplier_id": sup1.id,
            "expected_delivery_date": str(date.today() + timedelta(days=2)),
            "payment_term": "TEMPO",
            "payment_due_date": str(date.today() + timedelta(days=14)),
            "notes": "PO resmi supplier Indofood",
            "items": [{"product_id": prods[0].id, "ordered_qty": 40, "buy_price": float(prods[0].buy_price)}],
        }, headers=hdr)
        po_id = po_res.json().get("id") if po_res.status_code in (200, 201) else None

        gr_res = client.post("/api/procurement/receipts", json={
            "po_id": po_id, "store_id": store_id, "supplier_id": sup1.id,
            "delivery_note_no": "SJ-INDF-2026-001", "payment_term": "TEMPO",
            "payment_due_date": str(date.today() + timedelta(days=14)),
            "notes": "Penerimaan barang tahap 1 lengkap",
            "items": [{"product_id": prods[0].id, "rack_shelf_id": None, "received_qty": 40, "buy_price": float(prods[0].buy_price)}],
        }, headers=hdr)
        gr_id = gr_res.json().get("id") if gr_res.status_code in (200, 201) else None

        if gr_id:
            client.post("/api/procurement/returns", json={
                "receipt_id": gr_id, "store_id": store_id, "supplier_id": sup1.id,
                "reason": "Kardus basah", "notes": "Retur 2 bks ke supplier",
                "items": [{"product_id": prods[0].id, "return_qty": 2, "buy_price": float(prods[0].buy_price)}],
            }, headers=hdr)

    # 5. Stock Opname (KKSO)
    op_res = client.post("/api/inventory/opname/start", json={
        "store_id": store_id, "opname_type": "FULL_STORE", "notes": "Audit stok bulanan demo tutorial"
    }, headers=hdr)
    if op_res.status_code in (200, 201) and len(prods) >= 2:
        op_id = op_res.json()["id"]
        client.post(f"/api/inventory/opname/{op_id}/count", json={
            "items": [{"product_id": prods[0].id, "physical_qty_display": 45, "physical_qty_warehouse": 238, "notes": "Terhitung fisik"}],
            "counted_by": "Super Administrator"
        }, headers=hdr)

    # 6. Aktiva Tetap & Saldo Piutang Demo
    client.post("/api/accounting/fixed-assets", json={
        "store_id": store_id, "asset_code": "AST-001", "name": "Rak Gondola Display Besi A1",
        "brand": "Krisbow", "location": "Area Display Depan", "category": "Peralatan Toko",
        "acquisition_date": str(date.today()),
        "acquisition_cost": 4500000, "acquisition_source": "SALDO_AWAL", "useful_life_months": 48,
    }, headers=hdr)
    client.post("/api/accounting/fixed-assets", json={
        "store_id": store_id, "asset_code": "AST-002", "name": "PC Kasir & Scanner Barcode POS-01",
        "brand": "Epson / Honeywell", "location": "Meja Kasir 1", "category": "Elektronik POS",
        "acquisition_date": str(date.today()),
        "acquisition_cost": 7200000, "acquisition_source": "SALDO_AWAL", "useful_life_months": 36,
    }, headers=hdr)

    # Tambah contoh Piutang Dagang (AR) & 1 DailyClosing kemarin agar EOD tidak memicu popup lampau
    db2 = SessionLocal()
    try:
        if not db2.query(AccountsReceivable).first() and cust_id:
            db2.add(AccountsReceivable(
                receivable_no="AR-DEMO-001", store_id=store_id, customer_id=cust_id,
                customer_name="Budi Santoso", due_date=date.today() + timedelta(days=14),
                total_amount=450000, paid_amount=150000, remaining_amount=300000,
                status="PARTIAL", notes="Piutang penjualan kredit member",
                created_by=admin_user.id if admin_user else 1,
            ))
        if not db2.query(DailyClosing).first():
            db2.add(DailyClosing(
                closing_no="EOD-DEMO-YEST", store_id=store_id,
                closing_date=date.today() - timedelta(days=1),
                total_shifts=1, total_transactions=12, grand_total_sales=1850000,
                total_cash=1250000, total_qris=600000, total_debit=0, total_credit=0,
                total_cash_float=500000, closed_by=admin_user.id if admin_user else 1,
                status="CLOSED", notes="Tutup harian kemarin",
            ))
        db2.commit()
    finally:
        db2.close()

    # 7. HRIS: Jadwal Roster, Cuti/Izin, Lembur, Absensi Hari Ini
    uid_list = [u.id for u in (admin_user, kasir_user) if u]
    if uid_list:
        client.post("/api/attendance/schedules", json={
            "store_id": store_id, "user_ids": uid_list,
            "start_date": str(date.today()), "end_date": str(date.today() + timedelta(days=6)),
            "shift_name": "Shift 1 (Pagi)", "start_time": "07:00:00", "end_time": "15:00:00",
            "grace_period_minutes": 10, "notes": "Roster operasional minggu berjalan",
        }, headers=hdr)
    if kasir_user:
        lv1 = client.post("/api/attendance/leaves", json={
            "user_id": kasir_user.id, "store_id": store_id, "leave_type": "ANNUAL_LEAVE",
            "start_date": str(date.today() + timedelta(days=5)),
            "end_date": str(date.today() + timedelta(days=6)),
            "reason": "Acara keluarga luar kota",
        }, headers=hdr)
        if lv1.status_code == 201:
            client.post(f"/api/attendance/leaves/{lv1.json()['id']}/approve", headers=hdr)

        client.post("/api/attendance/leaves", json={
            "user_id": kasir_user.id, "store_id": store_id, "leave_type": "PERMIT",
            "start_date": str(date.today() + timedelta(days=9)),
            "end_date": str(date.today() + timedelta(days=9)),
            "reason": "Izin perpanjangan SIM",
        }, headers=hdr)
        client.post("/api/attendance/overtimes", json={
            "user_id": kasir_user.id, "store_id": store_id,
            "overtime_date": str(date.today()), "start_time": "15:30:00", "end_time": "18:00:00",
            "reason": "Bantu persiapan display promo akhir bulan",
        }, headers=hdr)
        client.post("/api/attendance/manual", json={
            "user_id": kasir_user.id, "store_id": store_id,
            "attendance_date": str(date.today()), "check_in_time": "06:58:00",
            "status": "PRESENT", "shift_name": "Shift 1 (Pagi)", "notes": "Hadir tepat waktu",
        }, headers=hdr)

    ctx = {"store_id": store_id, "store_name": store_name, "terminal_code": terminal_code,
           "qris_static_payload": store_qris_static,
           "data_source": "existing_clone" if cloned_sid is not None else "dummy"}
    for key, idx in (("promo_buy", 4), ("promo_reward", 0), ("second", 5)):
        if len(prods) > idx:
            ctx[f"{key}_barcode"], ctx[f"{key}_name"] = prods[idx].barcode, prods[idx].name
    (db_file.parent / "tutorial_context.json").write_text(json.dumps(ctx, ensure_ascii=False, indent=2), encoding="utf-8")
    return str(db_file)


if __name__ == "__main__":
    out_db = sys.argv[1] if len(sys.argv) > 1 else str(PROJECT_ROOT / "demo-out" / "_work" / "tutorial.db")
    created = seed_tutorial_database(out_db)
    print("Tutorial DB seeded at:", created)
