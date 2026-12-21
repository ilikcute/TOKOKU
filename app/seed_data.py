import os
import logging
from sqlalchemy.orm import Session

from app.models import (
    Role,
    User,
    WarehouseStore,
    RackShelf,
    Category,
    Unit,
    Product,
    ProductStock,
    StoreTypeEnum,
    POSTerminal,
    Supplier,
)
from app.auth import get_password_hash

logger = logging.getLogger(__name__)

def seed_initial_data(db: Session, include_sample_products: bool = False, admin_password: str | None = None):
    logger.info("Memulai pengecekan & seeding data awal ritel...")

    # 1. ROLES (Master data yang selalu dibutuhkan sistem)
    roles_data = [
        {"name": "Admin", "description": "Administrator Sistem & Pemilik Toko", "is_manager": True},
        {"name": "Supervisor", "description": "Supervisor Toko & Otorisasi Transaksi/EOD", "is_manager": True},
        {"name": "Cashier", "description": "Kasir Station POS", "is_manager": False},
        {"name": "Warehouse", "description": "Staff Gudang & Logistik", "is_manager": False}
    ]
    for r in roles_data:
        if not db.query(Role).filter(Role.name == r["name"]).first():
            db.add(Role(name=r["name"], description=r["description"], is_manager=r["is_manager"]))
    db.commit()

    # 2. STORES & WAREHOUSES (Hanya diisi jika belum ada toko terdaftar)
    has_stores = db.query(WarehouseStore).first() is not None
    if not has_stores:
        stores_data = [
            {
                "code": "TKO-01",
                "name": "EMS SOFT",
                "type": StoreTypeEnum.STORE,
                "address": "GRIYA BERINGIN ASRI BLOCK E, NO 29 RT 02 RW 13 SEMARANG",
                "phone": "Telp. 082243311441"
            },
            {
                "code": "TKO-02",
                "name": "EMS SOFT - Cabang 2",
                "type": StoreTypeEnum.STORE,
                "address": "Jl. Jendral Sudirman Kav. 20, Semarang",
                "phone": "Telp. 024-5558899"
            },
            {
                "code": "GDG-01",
                "name": "Gudang Distribusi Pusat (DC)",
                "type": StoreTypeEnum.WAREHOUSE,
                "address": "Kawasan Industri Pulo Gadung Blok B-12",
                "phone": "021-4601122"
            }
        ]
        for s in stores_data:
            existing_store = db.query(WarehouseStore).filter(WarehouseStore.code == s["code"]).first()
            if not existing_store:
                db.add(WarehouseStore(
                    code=s["code"],
                    name=s["name"],
                    type=s["type"],
                    address=s["address"],
                    phone=s["phone"]
                ))
        db.commit()

    main_store = db.query(WarehouseStore).filter(WarehouseStore.type == StoreTypeEnum.STORE).first()
    if not main_store:
        main_store = db.query(WarehouseStore).first()

    # 3. RACKS & SHELVES (Hanya jika belum ada rak di database)
    has_racks = db.query(RackShelf).first() is not None
    if main_store and not has_racks:
        racks_data = [
            {"code": "RAK-SNACK-01", "name": "Rak Display A1 - Makanan & Snack", "is_display": True, "desc": "Lorong 1 Sisi Kiri"},
            {"code": "RAK-DRINK-01", "name": "Rak Display B1 - Minuman & Cooler", "is_display": True, "desc": "Chiller & Rak Minuman"},
            {"code": "RAK-GROCERY-01", "name": "Rak Display C1 - Sembako & Dapur", "is_display": True, "desc": "Lorong 2 Sisi Kanan"},
            {"code": "RAK-CARE-01", "name": "Rak Display D1 - Sabun & Perawatan", "is_display": True, "desc": "Lorong 3"},
            {"code": "RAK-GDG-BACK", "name": "Rak Gudang Belakang Toko", "is_display": False, "desc": "Stok Cadangan Belakang Kasir"}
        ]
        for r in racks_data:
            if not db.query(RackShelf).filter(RackShelf.warehouse_store_id == main_store.id, RackShelf.code == r["code"]).first():
                db.add(RackShelf(
                    warehouse_store_id=main_store.id,
                    code=r["code"],
                    name=r["name"],
                    is_display_rack=r["is_display"],
                    description=r["desc"]
                ))
        db.commit()

    # 4. DEFAULT USERS (Hanya jika belum ada user di database sama sekali)
    has_users = db.query(User).first() is not None
    if not has_users and main_store:
        admin_role = db.query(Role).filter(Role.name == "Admin").first()
        spv_role = db.query(Role).filter(Role.name == "Supervisor").first()
        cashier_role = db.query(Role).filter(Role.name == "Cashier").first()
        wh_role = db.query(Role).filter(Role.name == "Warehouse").first()

        import secrets as _secrets
        from app.config import settings as _settings

        is_pytest = bool(os.getenv("PYTEST_CURRENT_TEST") or os.getenv("TOKOKU_TESTING"))
        is_dev_or_test = bool(
            _settings.DEBUG
            or is_pytest
            or os.getenv("TOKOKU_SEED_DEMO_USERS", "").lower() in ("true", "1", "yes")
        )
        seed_admin_pw = os.getenv("TOKOKU_SEED_ADMIN_PASSWORD", "").strip()
        passed_admin_pw = (admin_password or "").strip()
        if len(seed_admin_pw) >= 8:
            admin_pw = seed_admin_pw
            admin_must_change = False
        elif len(passed_admin_pw) >= 8:
            admin_pw = passed_admin_pw
            admin_must_change = False
        elif is_dev_or_test:
            admin_pw = "admin123"
            admin_must_change = not is_pytest
        else:
            admin_pw = _secrets.token_urlsafe(12)
            admin_must_change = True
            logger.warning("[SECURITY] Password awal admin acak dibuat otomatis (wajib diganti saat login pertama / atur via TOKOKU_SEED_ADMIN_PASSWORD).")

        role_label_map = {
            (admin_role.id if admin_role else 1): "Admin",
            (cashier_role.id if cashier_role else 1): "Cashier",
            (spv_role.id if spv_role else 1): "Supervisor",
            (wh_role.id if wh_role else 1): "Warehouse",
        }
        users_data = [
            {"username": "admin", "password": admin_pw, "name": "Super Administrator", "role_id": admin_role.id if admin_role else 1, "store_id": main_store.id, "email": "admin@tokoku.local", "must_change": admin_must_change},
        ]
        if is_dev_or_test:
            users_data.extend([
                {"username": "kasir1", "password": "kasir123", "name": "Siti Nurhaliza (Kasir 1)", "role_id": cashier_role.id if cashier_role else 1, "store_id": main_store.id, "email": "kasir1@tokoku.local", "must_change": not is_pytest},
                {"username": "spv1", "password": "spv12345", "name": "Budi Santoso (Supervisor)", "role_id": spv_role.id if spv_role else 1, "store_id": main_store.id, "email": "spv1@tokoku.local", "must_change": not is_pytest},
                {"username": "gudang1", "password": "gudang123", "name": "Joko Widodo (Staff Gudang)", "role_id": wh_role.id if wh_role else 1, "store_id": main_store.id, "email": "gudang@tokoku.local", "must_change": not is_pytest},
            ])
        seeded_accounts = []
        for u in users_data:
            if not db.query(User).filter(User.username == u["username"]).first():
                db.add(User(
                    username=u["username"],
                    password_hash=get_password_hash(u["password"]),
                    full_name=u["name"],
                    role_id=u["role_id"],
                    warehouse_store_id=u["store_id"],
                    email=u["email"],
                    is_active=True,
                    must_change_password=u["must_change"]
                ))
                seeded_accounts.append({"username": u["username"], "role": role_label_map.get(u["role_id"], "Staff")})
        db.info["_seeded_accounts"] = seeded_accounts
        db.commit()

    # 4.5. UNITS (SATUAN PRODUK STANDAR RETAIL - Reference Data)
    units_data = [
        {"code": "PCS", "name": "Pieces (Buah/Satuan)", "symbol": "pcs", "description": "Satuan eceran per buah / piece"},
        {"code": "BKS", "name": "Bungkus", "symbol": "bks", "description": "Satuan bungkus / sachet"},
        {"code": "BTL", "name": "Botol", "symbol": "btl", "description": "Satuan kemasan botol"},
        {"code": "KOTAK", "name": "Kotak / Box", "symbol": "ktk", "description": "Satuan kemasan kotak kecil/sedang"},
        {"code": "SAK", "name": "Sak / Karung", "symbol": "sak", "description": "Satuan sak atau karung beras/tepung"},
        {"code": "POUCH", "name": "Kantong / Pouch", "symbol": "pch", "description": "Satuan kemasan pouch isi ulang"},
        {"code": "KG", "name": "Kilogram", "symbol": "kg", "description": "Satuan berat standar (1000 gram)"},
        {"code": "GRAM", "name": "Gram", "symbol": "gr", "description": "Satuan berat gram eceran"},
        {"code": "LTR", "name": "Liter", "symbol": "ltr", "description": "Satuan volume cairan"},
        {"code": "PACK", "name": "Paket / Pack", "symbol": "pck", "description": "Satuan pak isi beberapa pcs"},
        {"code": "DUS", "name": "Kardus / Karton", "symbol": "dus", "description": "Satuan karton / dus besar"},
        {"code": "RENCENG", "name": "Renceng", "symbol": "rcg", "description": "Satuan rentengan sachet"},
        {"code": "CUP", "name": "Cup / Gelas", "symbol": "cup", "description": "Satuan kemasan cup gelas"},
        {"code": "ROLL", "name": "Roll / Gulung", "symbol": "roll", "description": "Satuan gulungan tisu / lakban"},
        {"code": "CAN", "name": "Kaleng", "symbol": "can", "description": "Satuan kemasan kaleng"},
        {"code": "SET", "name": "Set / Pasang", "symbol": "set", "description": "Satuan satu set / perangkat lengkap"}
    ]
    for un in units_data:
        existing_unit = db.query(Unit).filter(Unit.code == un["code"]).first()
        if not existing_unit:
            db.add(Unit(
                code=un["code"],
                name=un["name"],
                symbol=un["symbol"],
                description=un["description"],
                is_active=True
            ))
    db.commit()

    # 5. CATEGORIES
    cat_snack = db.query(Category).filter(Category.name == "Makanan & Snack").first()
    if not cat_snack:
        cat_snack = Category(name="Makanan & Snack", description="Aneka biskuit, keripik, mie instan")
        db.add(cat_snack)

    cat_drink = db.query(Category).filter(Category.name == "Minuman & Juice").first()
    if not cat_drink:
        cat_drink = Category(name="Minuman & Juice", description="Air mineral, teh kemasan, kopi botol")
        db.add(cat_drink)

    cat_grocery = db.query(Category).filter(Category.name == "Sembako & Dapur").first()
    if not cat_grocery:
        cat_grocery = Category(name="Sembako & Dapur", description="Minyak, beras, gula, bumbu masak")
        db.add(cat_grocery)

    cat_care = db.query(Category).filter(Category.name == "Perawatan & Rumah Tangga").first()
    if not cat_care:
        cat_care = Category(name="Perawatan & Rumah Tangga", description="Sabun, shampoo, deterjen")
        db.add(cat_care)
    db.commit()

    # 6. PRODUCTS & INITIAL STOCKS (Hanya jika secara eksplisit diminta via env atau parameter)
    force_sample = os.getenv("SEED_SAMPLE_PRODUCTS", "0").lower() in ("1", "true", "yes")
    if not (include_sample_products or force_sample) or db.query(Product).first():
        logger.info("Pilihan Seeding: Sample dummy products dilewati (produksi aman, katalog terlindungi).")
        return


    rack_snack = db.query(RackShelf).filter(RackShelf.code == "RAK-SNACK-01").first()
    rack_drink = db.query(RackShelf).filter(RackShelf.code == "RAK-DRINK-01").first()
    rack_grocery = db.query(RackShelf).filter(RackShelf.code == "RAK-GROCERY-01").first()
    rack_care = db.query(RackShelf).filter(RackShelf.code == "RAK-CARE-01").first()

    sample_products = [
        {
            "category_id": cat_snack.id,
            "sku": "SKU-IDM-01",
            "barcode": "8998866200213",
            "name": "Indomie Goreng Spesial 85g",
            "buy_price": 2800,
            "sell_price": 3500,
            "unit": "BKS",
            "min_wh": 50,
            "min_disp": 20,
            "wh_stock": 200,
            "disp_rack": rack_snack.id if rack_snack else None,
            "disp_stock": 45
        },
        {
            "category_id": cat_snack.id,
            "sku": "SKU-CHT-01",
            "barcode": "8992745100010",
            "name": "Chitato Sapi Panggang 68g",
            "buy_price": 9200,
            "sell_price": 11500,
            "unit": "BKS",
            "min_wh": 30,
            "min_disp": 10,
            "wh_stock": 60,
            "disp_rack": rack_snack.id if rack_snack else None,
            "disp_stock": 18
        },
        {
            "category_id": cat_drink.id,
            "sku": "SKU-LMN-01",
            "barcode": "8996001600269",
            "name": "Le Minerale 600ml",
            "buy_price": 2700,
            "sell_price": 3500,
            "unit": "BTL",
            "min_wh": 100,
            "min_disp": 24,
            "wh_stock": 150,
            "disp_rack": rack_drink.id if rack_drink else None,
            "disp_stock": 30
        },
        {
            "category_id": cat_drink.id,
            "sku": "SKU-ULT-01",
            "barcode": "8998009010214",
            "name": "Ultra Milk Cokelat 250ml",
            "buy_price": 5500,
            "sell_price": 6800,
            "unit": "KOTAK",
            "min_wh": 40,
            "min_disp": 15,
            "wh_stock": 80,
            "disp_rack": rack_drink.id if rack_drink else None,
            "disp_stock": 22
        },
        {
            "category_id": cat_drink.id,
            "sku": "SKU-THB-01",
            "barcode": "8992388110013",
            "name": "Teh Botol Sosro 350ml",
            "buy_price": 3800,
            "sell_price": 5000,
            "unit": "BTL",
            "min_wh": 50,
            "min_disp": 20,
            "wh_stock": 90,
            "disp_rack": rack_drink.id if rack_drink else None,
            "disp_stock": 25
        },
        {
            "category_id": cat_grocery.id,
            "sku": "SKU-BML-02",
            "barcode": "8992741910015",
            "name": "Minyak Goreng Bimoli 2L Pouch",
            "buy_price": 32000,
            "sell_price": 37500,
            "unit": "POUCH",
            "min_wh": 30,
            "min_disp": 10,
            "wh_stock": 50,
            "disp_rack": rack_grocery.id if rack_grocery else None,
            "disp_stock": 14
        },
        {
            "category_id": cat_grocery.id,
            "sku": "SKU-GLK-01",
            "barcode": "8993175100012",
            "name": "Gula Pasir Gulaku Tebu 1Kg",
            "buy_price": 14500,
            "sell_price": 17500,
            "unit": "BKS",
            "min_wh": 40,
            "min_disp": 15,
            "wh_stock": 70,
            "disp_rack": rack_grocery.id if rack_grocery else None,
            "disp_stock": 20
        },
        {
            "category_id": cat_grocery.id,
            "sku": "SKU-BRS-05",
            "barcode": "8997012300050",
            "name": "Beras Ramos Super Premium 5Kg",
            "buy_price": 68000,
            "sell_price": 76000,
            "unit": "SAK",
            "min_wh": 20,
            "min_disp": 8,
            "wh_stock": 40,
            "disp_rack": rack_grocery.id if rack_grocery else None,
            "disp_stock": 10
        },
        {
            "category_id": cat_care.id,
            "sku": "SKU-LBF-01",
            "barcode": "8999999052028",
            "name": "Sabun Mandi Lifebuoy Total 10 85g",
            "buy_price": 3500,
            "sell_price": 4500,
            "unit": "PCS",
            "min_wh": 40,
            "min_disp": 15,
            "wh_stock": 100,
            "disp_rack": rack_care.id if rack_care else None,
            "disp_stock": 28
        }
    ]

    for idx, p_data in enumerate(sample_products):
        prod = db.query(Product).filter(Product.barcode == p_data["barcode"]).first()
        if not prod:
            prod_code = p_data.get("code") or f"{idx+1:08d}"
            prod = Product(
                category_id=p_data["category_id"],
                code=prod_code,
                sku=p_data.get("sku") or prod_code,
                barcode=p_data["barcode"],
                name=p_data["name"],
                buy_price=p_data["buy_price"],
                sell_price=p_data["sell_price"],
                unit=p_data["unit"],
                min_warehouse_stock=p_data["min_wh"],
                min_display_stock=p_data["min_disp"],
                is_active=True
            )
            db.add(prod)
            db.flush()

            # Stok Gudang (Umum)
            if p_data["wh_stock"] > 0:
                wh_stock = ProductStock(
                    product_id=prod.id,
                    warehouse_store_id=main_store.id,
                    rack_shelf_id=None,
                    stock_qty=p_data["wh_stock"]
                )
                db.add(wh_stock)

            # Stok Display Rak
            if p_data["disp_stock"] > 0 and p_data["disp_rack"]:
                disp_stock = ProductStock(
                    product_id=prod.id,
                    warehouse_store_id=main_store.id,
                    rack_shelf_id=p_data["disp_rack"],
                    stock_qty=p_data["disp_stock"]
                )
                db.add(disp_stock)

    # 6. Sample Promotions
    from app.models import Promotion, PromotionTypeEnum
    if not db.query(Promotion).first():
        idm = db.query(Product).filter(Product.sku == "SKU-IDM-01").first()
        db.add(Promotion(
            code="PROMO-IDM-HEMAT",
            name="Promo Beli Indomie Diskon Rp 500",
            promo_type=PromotionTypeEnum.DIRECT_DISCOUNT,
            product_id=idm.id if idm else None,
            discount_amount=500,
            discount_percent=0,
            min_purchase_qty=5,
            min_purchase_amount=0,
            is_active=True
        ))
        db.add(Promotion(
            code="PROMO-BELANJA-50K",
            name="Diskon Belanja Min 50 Ribu Potongan 5%",
            promo_type=PromotionTypeEnum.MIN_PURCHASE,
            product_id=None,
            discount_amount=0,
            discount_percent=5.0,
            min_purchase_qty=1,
            min_purchase_amount=50000,
            is_active=True
        ))

    # 7. Sample Suppliers
    from app.models import Supplier
    suppliers_data = [
        {
            "code": "SUP-INDF",
            "name": "PT Indofood CBP Sukses Makmur Tbk",
            "contact_person": "Hendra Kurniawan",
            "phone": "021-57958822",
            "email": "sales@indofood.co.id",
            "address": "Sudirman Plaza, Indofood Tower Lt. 23, Jakarta",
            "payment_terms_days": 14,
            "bank_account": "BCA 001-987654321 a/n PT Indofood CBP"
        },
        {
            "code": "SUP-UNVR",
            "name": "PT Unilever Indonesia Tbk",
            "contact_person": "Rina Marlina",
            "phone": "021-80827000",
            "email": "order@unilever.co.id",
            "address": "BSD Green Office Park Kav. 3, Tangerang",
            "payment_terms_days": 30,
            "bank_account": "Mandiri 123-00998877 a/n PT Unilever Indonesia"
        },
        {
            "code": "SUP-MYOR",
            "name": "PT Mayora Indah Tbk",
            "contact_person": "Agus Salim",
            "phone": "021-80657000",
            "email": "distribution@mayora.co.id",
            "address": "Jl. Tomang Raya 21-23, Jakarta Barat",
            "payment_terms_days": 0,
            "bank_account": "BCA 221-55443322 a/n PT Mayora Indah"
        },
        {
            "code": "SUP-WNGS",
            "name": "PT Wings Surya",
            "contact_person": "Denny Setiawan",
            "phone": "031-5312345",
            "email": "cs@wingscorp.com",
            "address": "Jl. Kalisosok Kidul No. 2, Surabaya",
            "payment_terms_days": 14,
            "bank_account": "BCA 018-88776655 a/n Wings Surya"
        }
    ]
    for sp in suppliers_data:
        if not db.query(Supplier).filter(Supplier.code == sp["code"]).first():
            db.add(Supplier(
                code=sp["code"],
                name=sp["name"],
                contact_person=sp["contact_person"],
                phone=sp["phone"],
                email=sp["email"],
                address=sp["address"],
                payment_terms_days=sp["payment_terms_days"],
                bank_account=sp["bank_account"],
                is_active=True
            ))

    # 7. POS TERMINALS
    terminals_data = [
        {
            "code": "POS-01",
            "name": "Kasir Station 1",
            "store_id": main_store.id if main_store else 1,
            "type": "KASIR_STANDALONE",
            "printer_name": "POS-58/80 Thermal USB",
            "scanner_port": "USB HID (Keyboard Wedge - Plug & Play Automatis)",
            "is_active": True,
            "notes": "Station Kasir Utama"
        },
        {
            "code": "POS-02",
            "name": "Kasir Station 2",
            "store_id": main_store.id if main_store else 1,
            "type": "KASIR_CLIENT_LAN",
            "printer_name": "POS-58/80 Thermal USB",
            "scanner_port": "USB HID (Keyboard Wedge - Plug & Play Automatis)",
            "is_active": True,
            "notes": "Station Kasir Tambahan"
        }
    ]
    for t in terminals_data:
        if not db.query(POSTerminal).filter(POSTerminal.code == t["code"]).first():
            db.add(POSTerminal(
                code=t["code"],
                name=t["name"],
                store_id=t["store_id"],
                type=t["type"],
                printer_name=t["printer_name"],
                scanner_port=t["scanner_port"],
                is_active=t["is_active"],
                notes=t["notes"]
            ))

    db.commit()
    logger.info("Seeding data awal berhasil diselesaikan!")
