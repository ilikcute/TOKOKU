import os
import sys

# Add project root to sys.path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import tkinter as tk
from app.database import SessionLocal, ensure_schema_migrations
from app.models import Supplier, Product, Category, Unit, WarehouseStore, PurchaseOrder, POStatusEnum
from app.schemas import SupplierCreate, SupplierUpdate, ProductCreate, ProductUpdate
from desktop.views.master_supplier_view import MasterSupplierView
from desktop.views.master_product_view import MasterProductView
from desktop.main_window import MainWindow

def run_tests():
    print("=== 1. Testing Database & Model Migrations ===")
    ensure_schema_migrations()
    db = SessionLocal()
    try:
        # Check supplier columns
        sample_code = f"SUPP_TEST_{int(os.getpid())}"
        supp = db.query(Supplier).filter(Supplier.code == sample_code).first()
        if not supp:
            supp = Supplier(
                code=sample_code,
                name="PT Distributor Makmur Abadi",
                contact_person="Bpk. Hendra Kurniawan",
                phone="081234567890",
                email="hendra@makmurabadi.co.id",
                address="Jl. Industri Raya No. 88",
                city="Surabaya",
                npwp="01.234.567.8-091.000",
                is_pkp=True,
                payment_terms_days=30,
                bank_name="BCA",
                bank_account_no="1234567890",
                bank_account_name="PT DISTRIBUTOR MAKMUR ABADI",
                notes="Supplier utama produk sembako dan minuman",
                is_active=True
            )
            db.add(supp)
            db.commit()
            db.refresh(supp)
        print(f"✅ Supplier created/found: ID={supp.id}, Name={supp.name}, PKP={supp.is_pkp}, City={supp.city}")

        # Check Product supplier_id link
        store = db.query(WarehouseStore).first()
        if not store:
            store = WarehouseStore(code="TK-01", name="Toko Pusat", address="Pusat", is_active=True)
            db.add(store)
            db.commit()
            db.refresh(store)

        prod_barcode = f"BAR_SUPP_TEST_{int(os.getpid())}"
        prod = db.query(Product).filter(Product.barcode == prod_barcode).first()
        if not prod:
            prod = Product(
                sku=f"SKU_SUPP_{int(os.getpid())}",
                barcode=prod_barcode,
                name="Teh Botol Sosro 450ml Karton",
                unit="KARTON",
                buy_price=45000,
                sell_price=55000,
                min_warehouse_stock=5,
                max_warehouse_stock=50,
                supplier_id=supp.id,
                is_active=True
            )
            db.add(prod)
            db.commit()
            db.refresh(prod)
        print(f"✅ Product created/found with supplier link: SKU={prod.sku}, Supplier ID={prod.supplier_id}, Supplier Name={prod.supplier.name if prod.supplier else None}")
        assert prod.supplier_id == supp.id, "Product supplier_id mismatch!"
        assert prod.supplier.name == "PT Distributor Makmur Abadi", "Product supplier relation mismatch!"

        print("=== 2. Testing Supplier CRUD & Protection ===")
        # Test update
        supp.notes = "Supplier updated test notes"
        db.commit()
        db.refresh(supp)
        assert supp.notes == "Supplier updated test notes"
        print("✅ Supplier update successful")

        # Test router endpoints directly
        from app.routers.procurement_router import get_supplier, update_supplier, create_supplier
        from app.models import User
        admin_user = db.query(User).first() or User(id=1, username="admin")

        # 2.a Test get_supplier
        fetched = get_supplier(supp.id, db=db)
        assert fetched.id == supp.id
        print("✅ get_supplier endpoint returned valid response")

        # 2.b Test update_supplier
        update_payload = SupplierUpdate(notes="Updated via endpoint")
        updated_supp = update_supplier(supplier_id=supp.id, payload=update_payload, current_user=admin_user, db=db)
        assert updated_supp.notes == "Updated via endpoint"
        print("✅ update_supplier endpoint returned valid response")

        # 2.c Test list_suppliers search by supplier code
        from app.routers.procurement_router import list_suppliers
        res_code = list_suppliers(q=sample_code, current_user=admin_user, db=db)
        items_found = res_code.get("items") if isinstance(res_code, dict) else res_code
        assert any(s.code == sample_code for s in items_found), f"Supplier {sample_code} must be found via list_suppliers(q=code)"
        print("✅ list_suppliers search by supplier code successful")
    finally:
        db.close()

    print("\n=== 3. Testing Desktop UI Views Instantiation ===")
    try:
        root = tk.Tk()
        root.withdraw()

        # Test MasterSupplierView
        class DummyMainApp:
            def __init__(self):
                self.current_user = {"id": 1, "username": "admin", "role": "admin"}
            def switch_to_tab(self, tab): pass
            def _open_procurement_tab(self, idx): pass

        dummy_app = DummyMainApp()
        supp_view = MasterSupplierView(root, dummy_app)
        print("✅ MasterSupplierView instantiated successfully!")
        assert hasattr(supp_view, "tree"), "MasterSupplierView should have tree attribute"
        assert hasattr(supp_view, "cb_filter_pkp"), "MasterSupplierView should have cb_filter_pkp"
        assert hasattr(supp_view, "open_add_supplier_dialog"), "MasterSupplierView should have open_add_supplier_dialog"

        # Test MasterProductView
        prod_view = MasterProductView(root, dummy_app)
        print("✅ MasterProductView instantiated successfully!")
        assert hasattr(prod_view, "cb_filter_supplier"), "MasterProductView should have cb_filter_supplier"
        assert "supplier" in prod_view.cols_title, "MasterProductView should have 'supplier' column title"

        root.destroy()

        print("\n=== 4. Testing MainWindow Instantiation with All Subviews ===")
        main_win = MainWindow()
        main_win.withdraw()
        assert "master_suppliers" in main_win.views, "master_suppliers view must be in main_window.views!"
        print(f"✅ MainWindow initialized with {len(main_win.views)} subviews, including 'master_suppliers'!")
        main_win.destroy()
    except tk.TclError:
        print("⚠️ Skipped UI instantiation tests due to headless/Tcl environment")

    print("\n🎉 ALL TESTS PASSED SUCCESSFULLY!")

def test_master_supplier_crud():
    run_tests()

if __name__ == "__main__":
    run_tests()
