from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.orm import Session
from typing import List

import json
from app.database import get_db
from app.models import User, Role, WarehouseStore
from app.schemas import Token, LoginSchema, UserCreateSchema, UserUpdateSchema, RoleCreateSchema, RoleUpdateSchema, RoleOut, UserOut
from app.auth import verify_password, get_password_hash, create_access_token, get_current_user, require_role

router = APIRouter(prefix="/api/auth", tags=["Authentication & Users"])

# -----------------------------------------------------------------------------
# AUTHENTICATION ENDPOINTS
# -----------------------------------------------------------------------------
@router.post("/login", response_model=Token)
def login(payload: LoginSchema, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.username == payload.username.strip()).first()
    if not user or not verify_password(payload.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Username atau password salah!"
        )
    if not user.is_active:
        raise HTTPException(status_code=400, detail="Akun pengguna ini nonaktif!")

    token_data = {
        "sub": user.username,
        "id": user.id,
        "role": user.role.name if user.role else "Cashier",
        "store_id": user.warehouse_store_id
    }
    token = create_access_token(token_data)

    return {
        "access_token": token,
        "token_type": "bearer",
        "user": {
            "id": user.id,
            "username": user.username,
            "full_name": user.full_name,
            "role": user.role.name if user.role else "Cashier",
            "store_id": user.warehouse_store_id,
            "store_name": user.store.name if user.store else "Semua Cabang"
        }
    }

@router.post("/token", response_model=Token)
def login_form(form_data: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)):
    return login(LoginSchema(username=form_data.username, password=form_data.password), db)

@router.get("/me")
def get_me(current_user: User = Depends(get_current_user)):
    return {
        "id": current_user.id,
        "username": current_user.username,
        "full_name": current_user.full_name,
        "email": current_user.email,
        "role": current_user.role.name if current_user.role else "Cashier",
        "store_id": current_user.warehouse_store_id,
        "store_name": current_user.store.name if current_user.store else "Semua Cabang"
    }

# -----------------------------------------------------------------------------
# PERMISSIONS & RBAC ROLES ENDPOINTS
# -----------------------------------------------------------------------------
ALL_PERMISSIONS = [
    {"key": "pos_access", "label": "Layar Kasir Penjualan POS [F1]", "group": "Penjualan (POS)"},
    {"key": "pos_return", "label": "Retur Penjualan Kasir", "group": "Penjualan (POS)"},
    {"key": "pos_history", "label": "Riwayat Penjualan & Cetak Ulang Struk", "group": "Penjualan (POS)"},
    
    {"key": "shift_open", "label": "Buka Sesi Shift Kasir (Open Shift)", "group": "Sesi Shift Kasir"},
    {"key": "shift_cash_move", "label": "Arus Kas Kasir (Cash Drop / Paid Out)", "group": "Sesi Shift Kasir"},
    {"key": "shift_close", "label": "Tutup Sesi Shift & X-Report", "group": "Sesi Shift Kasir"},
    
    {"key": "master_products", "label": "Master Data Produk & Satuan", "group": "Master Data"},
    {"key": "master_categories", "label": "Master Data Kategori", "group": "Master Data"},
    {"key": "master_racks", "label": "Master Data Rak Display & Gudang", "group": "Master Data"},
    {"key": "master_promos", "label": "Master Promosi & Diskon", "group": "Master Data"},
    
    {"key": "purchase_receipt", "label": "Penerimaan Barang Supplier (Purchase)", "group": "Pembelian"},
    {"key": "purchase_return", "label": "Retur Pembelian ke Supplier", "group": "Pembelian"},
    
    {"key": "inventory_opname", "label": "Koreksi Stok (Stock Opname Fisik)", "group": "Inventori & Stok"},
    {"key": "inventory_replenish", "label": "Replenishment Stok (Gudang -> Display)", "group": "Inventori & Stok"},
    {"key": "pricetag_manage", "label": "Antrean Cetak Label Harga (Price Tag)", "group": "Inventori & Stok"},
    
    {"key": "report_sales", "label": "Laporan Omset & Penjualan", "group": "Laporan & EOD"},
    {"key": "report_inventory", "label": "Laporan Saldo & Mutasi Stok Barang", "group": "Laporan & EOD"},
    {"key": "eod_z_report", "label": "Tutup Hari / End of Day (Z-Report)", "group": "Laporan & EOD"},
    
    {"key": "settings_db", "label": "Pengaturan Koneksi Database MySQL", "group": "Pengaturan Sistem"},
    {"key": "settings_rbac", "label": "Manajemen Pengguna & Hak Akses (RBAC)", "group": "Pengaturan Sistem"},
    {"key": "settings_profile", "label": "Pengaturan Profil Toko & Station POS", "group": "Pengaturan Sistem"},
]

DEFAULT_ROLE_PERMS = {
    "Admin": [p["key"] for p in ALL_PERMISSIONS],
    "Supervisor": [
        "pos_access", "pos_return", "pos_history", "shift_open", "shift_cash_move", "shift_close",
        "master_products", "master_categories", "master_racks", "master_promos",
        "purchase_receipt", "purchase_return", "inventory_opname", "inventory_replenish", "pricetag_manage",
        "report_sales", "report_inventory", "eod_z_report"
    ],
    "Cashier": [
        "pos_access", "pos_return", "pos_history", "shift_open", "shift_cash_move", "shift_close"
    ],
    "Warehouse": [
        "purchase_receipt", "purchase_return", "inventory_opname", "inventory_replenish", "pricetag_manage", "report_inventory"
    ]
}

@router.get("/permissions/list")
@router.get("/permissions/list")
def list_available_permissions(current_user: User = Depends(get_current_user)):
    return ALL_PERMISSIONS

@router.get("/roles")
def list_roles(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    roles = db.query(Role).all()
    if not roles:
        # Auto seed standard roles with dynamic permissions
        std_roles = [
            ("Admin", "Super Admin dengan hak akses penuh ke seluruh modul sistem"),
            ("Supervisor", "Supervisor Toko dengan akses Master Data, Stok, Koreksi, dan Laporan"),
            ("Cashier", "Kasir POS dengan hak akses Transaksi Kasir, Buka/Tutup Shift, dan Cetak Struk"),
            ("Warehouse", "Staf Gudang dengan hak akses Penerimaan Barang dan Replenishment Rak")
        ]
        for r_name, r_desc in std_roles:
            perms_json = json.dumps(DEFAULT_ROLE_PERMS.get(r_name, []))
            db.add(Role(name=r_name, description=r_desc, permissions=perms_json))
        db.commit()
        roles = db.query(Role).all()

    result = []
    for r in roles:
        perms_list = []
        if r.permissions:
            try:
                perms_list = json.loads(r.permissions)
            except Exception:
                perms_list = DEFAULT_ROLE_PERMS.get(r.name, [])
        else:
            perms_list = DEFAULT_ROLE_PERMS.get(r.name, [])

        result.append({
            "id": r.id,
            "name": r.name,
            "description": r.description or "",
            "permissions": perms_list
        })
    return result

@router.post("/roles")
def create_role(
    payload: RoleCreateSchema,
    current_user: User = Depends(require_role(["Admin"])),
    db: Session = Depends(get_db)
):
    existing = db.query(Role).filter(Role.name == payload.name.strip()).first()
    if existing:
        raise HTTPException(status_code=400, detail=f"Role '{payload.name}' sudah ada!")

    perms_json = json.dumps(payload.permissions or [])
    new_role = Role(
        name=payload.name.strip(),
        description=payload.description.strip() if payload.description else "",
        permissions=perms_json
    )
    db.add(new_role)
    db.commit()
    db.refresh(new_role)
    return {"message": "Role berhasil ditambahkan", "role_id": new_role.id}

@router.put("/roles/{role_id}")
def update_role(
    role_id: int,
    payload: RoleUpdateSchema,
    current_user: User = Depends(require_role(["Admin"])),
    db: Session = Depends(get_db)
):
    role = db.query(Role).filter(Role.id == role_id).first()
    if not role:
        raise HTTPException(status_code=404, detail="Role tidak ditemukan!")

    if payload.name:
        role.name = payload.name.strip()
    if payload.description is not None:
        role.description = payload.description.strip()
    if payload.permissions is not None:
        role.permissions = json.dumps(payload.permissions)

    db.commit()
    return {"message": "Hak akses role berhasil disimpan", "role_id": role.id}

@router.delete("/roles/{role_id}")
def delete_role(
    role_id: int,
    current_user: User = Depends(require_role(["Admin"])),
    db: Session = Depends(get_db)
):
    role = db.query(Role).filter(Role.id == role_id).first()
    if not role:
        raise HTTPException(status_code=404, detail="Role tidak ditemukan!")

    if role.name.lower() == "admin":
        raise HTTPException(status_code=400, detail="Role Super Admin utama tidak dapat dihapus!")

    # Check if any user uses this role
    users_with_role = db.query(User).filter(User.role_id == role_id).count()
    if users_with_role > 0:
        raise HTTPException(status_code=400, detail=f"Tidak dapat menghapus role ini karena masih digunakan oleh {users_with_role} pengguna!")

    db.delete(role)
    db.commit()
    return {"message": "Role berhasil dihapus"}

@router.get("/users")
def list_users(
    current_user: User = Depends(require_role(["Admin", "Supervisor"])),
    db: Session = Depends(get_db)
):
    users = db.query(User).all()
    result = []
    for u in users:
        result.append({
            "id": u.id,
            "username": u.username,
            "full_name": u.full_name,
            "email": u.email,
            "role_id": u.role_id,
            "role_name": u.role.name if u.role else "-",
            "store_id": u.warehouse_store_id,
            "store_name": u.store.name if u.store else "Semua Cabang",
            "is_active": u.is_active
        })
    return result

@router.post("/users")
def create_user(
    payload: UserCreateSchema,
    current_user: User = Depends(require_role(["Admin"])),
    db: Session = Depends(get_db)
):
    existing = db.query(User).filter(User.username == payload.username).first()
    if existing:
        raise HTTPException(status_code=400, detail=f"Username '{payload.username}' sudah digunakan!")

    new_user = User(
        username=payload.username.strip(),
        password_hash=get_password_hash(payload.password),
        full_name=payload.full_name.strip(),
        email=payload.email,
        role_id=payload.role_id,
        warehouse_store_id=payload.warehouse_store_id,
        is_active=True
    )
    db.add(new_user)
    db.commit()
    db.refresh(new_user)

    return {"message": "User berhasil didaftarkan", "user_id": new_user.id}

@router.put("/users/{user_id}")
def update_user(
    user_id: int,
    payload: UserUpdateSchema,
    current_user: User = Depends(require_role(["Admin"])),
    db: Session = Depends(get_db)
):
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User tidak ditemukan!")

    if payload.full_name is not None:
        user.full_name = payload.full_name.strip()
    if payload.email is not None:
        user.email = payload.email
    if payload.role_id is not None:
        user.role_id = payload.role_id
    if payload.warehouse_store_id is not None:
        user.warehouse_store_id = payload.warehouse_store_id
    if payload.is_active is not None:
        user.is_active = payload.is_active
    if payload.password and payload.password.strip():
        user.password_hash = get_password_hash(payload.password.strip())

    db.commit()
    return {"message": "Data pengguna berhasil diperbarui", "user_id": user.id}

@router.delete("/users/{user_id}")
def delete_user(
    user_id: int,
    current_user: User = Depends(require_role(["Admin"])),
    db: Session = Depends(get_db)
):
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User tidak ditemukan!")

    if user.username.lower() == "admin":
        raise HTTPException(status_code=400, detail="Akun Super Admin utama tidak dapat dihapus!")

    db.delete(user)
    db.commit()
    return {"message": "User berhasil dihapus"}
