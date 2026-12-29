from pydantic import BaseModel, Field, field_validator, ConfigDict
from typing import List, Optional, Any, Dict, Union
from datetime import datetime, date
from decimal import Decimal
import re
from app.models import PaymentMethodEnum, CashMovementEnum, StoreTypeEnum

# -----------------------------------------------------------------------------
# AUTH & USER SCHEMAS
# -----------------------------------------------------------------------------
class Token(BaseModel):
    access_token: str
    token_type: str
    user: dict

class TokenData(BaseModel):
    username: Optional[str] = None
    role: Optional[str] = None

class LoginSchema(BaseModel):
    username: str
    password: str

class VerifyAdminSchema(BaseModel):
    password: str

class VerifySupervisorSchema(BaseModel):
    username: str
    password: str
    required_permission: Optional[str] = None

class VerifySelfSchema(BaseModel):
    password: str

def _assert_password_complexity(v: str, label: str = "Kata sandi") -> str:
    if not v or len(v.strip()) < 8:
        raise ValueError(f"{label} minimal harus 8 karakter!")
    if not (any(c.isalpha() for c in v) and any(c.isdigit() for c in v)):
        raise ValueError(f"{label} harus mengandung kombinasi huruf dan angka!")
    return v


class ChangePasswordSchema(BaseModel):
    current_password: str
    new_password: str

    @field_validator("new_password")
    @classmethod
    def validate_new_password(cls, v: str) -> str:
        return _assert_password_complexity(v, "Kata sandi baru")


class UserCreateSchema(BaseModel):
    username: str
    nik: Optional[Union[int, str]] = None
    password: str
    full_name: str
    email: Optional[str] = None
    role_id: int
    warehouse_store_id: Optional[int] = None
    photo: Optional[str] = None
    hourly_cost_rate: Optional[float] = Field(None, ge=0)

    @field_validator("password")
    @classmethod
    def validate_password_strength(cls, v: str) -> str:
        return _assert_password_complexity(v, "Kata sandi")

class UserUpdateSchema(BaseModel):
    nik: Optional[Union[int, str]] = None
    full_name: Optional[str] = None
    email: Optional[str] = None
    role_id: Optional[int] = None
    warehouse_store_id: Optional[int] = None
    password: Optional[str] = None
    is_active: Optional[bool] = None
    photo: Optional[str] = None
    hourly_cost_rate: Optional[float] = Field(None, ge=0)

    @field_validator("password")
    @classmethod
    def validate_password_strength(cls, v: Optional[str]) -> Optional[str]:
        if v is not None and v.strip():
            return _assert_password_complexity(v, "Kata sandi baru")
        return v


class UserPhotoUpdateSchema(BaseModel):
    photo: Optional[str] = None

class RoleCreateSchema(BaseModel):
    name: str
    description: Optional[str] = None
    is_manager: Optional[bool] = False
    hourly_cost_rate: Optional[float] = Field(None, ge=0)
    permissions: Optional[List[str]] = None

class RoleUpdateSchema(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    is_manager: Optional[bool] = None
    hourly_cost_rate: Optional[float] = Field(None, ge=0)
    permissions: Optional[List[str]] = None

class RoleOut(BaseModel):
    id: int
    name: str
    description: Optional[str] = None
    hourly_cost_rate: Optional[float] = 0.0
    permissions: Optional[List[str]] = None

    class Config:
        from_attributes = True

class SalesTargetUpsertSchema(BaseModel):
    store_id: Optional[int] = None
    period_year: int = Field(..., ge=2020, le=2100)
    period_month: int = Field(..., ge=1, le=12)
    target_revenue: float = Field(..., ge=0)
    target_gross_margin_pct: float = Field(20.0, ge=0, le=100)
    max_opex_ratio_pct: float = Field(15.0, ge=0, le=100)
    notes: Optional[str] = Field(None, max_length=255)

class UserOut(BaseModel):
    id: int
    username: str
    nik: Optional[int] = None
    display_nik: Optional[str] = None
    full_name: str
    email: Optional[str] = None
    role_name: Optional[str] = None
    store_name: Optional[str] = None
    is_active: bool
    failed_login_attempts: Optional[int] = 0
    locked_until: Optional[datetime] = None
    photo: Optional[str] = None
    is_locked: Optional[bool] = False

    class Config:
        from_attributes = True

# -----------------------------------------------------------------------------
# MASTER STORE & RACK SCHEMAS
# -----------------------------------------------------------------------------
class StoreCreate(BaseModel):
    code: str = Field(..., min_length=2, max_length=50)
    name: str = Field(..., min_length=2, max_length=150)
    type: StoreTypeEnum = StoreTypeEnum.STORE
    address: Optional[str] = Field(None, max_length=500)
    phone: Optional[str] = Field(None, max_length=50)
    logo: Optional[str] = Field(None, description="Base64 Data URI string logo toko")
    qris_static_payload: Optional[str] = Field(None, max_length=2000, description="Payload EMVCo QRIS statis resmi toko")
    auto_draft_po_on_eod: bool = False
    rop_window_days: int = Field(30, description="Jendela moving average ROP dalam hari (14 atau 30)")
    is_active: Optional[bool] = True

class StoreUpdate(BaseModel):
    code: Optional[str] = Field(None, min_length=2, max_length=50)
    name: Optional[str] = Field(None, min_length=2, max_length=150)
    type: Optional[StoreTypeEnum] = None
    address: Optional[str] = Field(None, max_length=500)
    phone: Optional[str] = Field(None, max_length=50)
    logo: Optional[str] = Field(None, description="Base64 Data URI string logo toko")
    qris_static_payload: Optional[str] = Field(None, max_length=2000, description="Payload EMVCo QRIS statis resmi toko")
    auto_draft_po_on_eod: Optional[bool] = None
    rop_window_days: Optional[int] = None
    is_active: Optional[bool] = None

class StoreOut(BaseModel):
    id: int
    code: str
    name: str
    type: str
    address: Optional[str] = None
    phone: Optional[str] = None
    logo: Optional[str] = None
    qris_static_payload: Optional[str] = None
    auto_draft_po_on_eod: bool = False
    rop_window_days: int = 30
    is_active: bool

    class Config:
        from_attributes = True

class RackCreate(BaseModel):
    warehouse_store_id: int
    code: str = Field(..., min_length=1, max_length=30)
    name: str = Field(..., min_length=1, max_length=100)
    is_display_rack: bool = True
    description: Optional[str] = Field(None, max_length=255)

class RackUpdate(BaseModel):
    code: Optional[str] = Field(None, min_length=1, max_length=30)
    name: Optional[str] = Field(None, min_length=1, max_length=100)
    is_display_rack: Optional[bool] = None
    description: Optional[str] = Field(None, max_length=255)

class RackOut(BaseModel):
    id: int
    warehouse_store_id: int
    code: str
    name: str
    is_display_rack: bool
    description: Optional[str] = None
    product_count: Optional[int] = 0

    class Config:
        from_attributes = True

class RackPlanogramItem(BaseModel):
    id: int
    code: Optional[str] = None
    sku: str
    barcode: str
    name: str
    category_name: Optional[str] = None
    unit: str
    buy_price: float = 0.0
    sell_price: float = 0.0
    min_display_stock: int = 5
    max_display_stock: int = 50
    display_stock_qty: float = 0.0
    warehouse_stock_qty: float = 0.0

class RackPlanogramOut(BaseModel):
    rack_id: int
    rack_code: str
    rack_name: str
    is_display_rack: bool
    description: Optional[str] = None
    store_id: int
    store_name: str
    total_products: int = 0
    products: List[RackPlanogramItem] = []

# -----------------------------------------------------------------------------
# CATEGORY & PRODUCT SCHEMAS
# -----------------------------------------------------------------------------
class CategoryCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    description: Optional[str] = Field(None, max_length=255)
    # ⚡ PPN-001: default status kena PPN untuk produk baru pada kategori ini.
    default_is_taxable: Optional[bool] = True

    @field_validator("name")
    @classmethod
    def clean_name(cls, v: str) -> str:
        s = v.strip() if v else ""
        if not s:
            raise ValueError("Nama kategori wajib diisi dan tidak boleh hanya spasi!")
        return s

class CategoryUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=100)
    description: Optional[str] = Field(None, max_length=255)
    is_active: Optional[bool] = None
    default_is_taxable: Optional[bool] = None
    apply_to_products: Optional[bool] = None

    @field_validator("name")
    @classmethod
    def clean_name(cls, v: Optional[str]) -> Optional[str]:
        if v is not None:
            s = v.strip()
            if not s:
                raise ValueError("Nama kategori tidak boleh kosong atau hanya spasi!")
            return s
        return v

class CategoryOut(BaseModel):
    id: int
    name: str
    description: Optional[str] = None
    is_active: bool
    default_is_taxable: bool = True

    class Config:
        from_attributes = True

class CategoryPaginationOut(BaseModel):
    total_count: int
    page: int
    limit: int
    total_pages: int
    items: List[CategoryOut]

# -----------------------------------------------------------------------------
# UNIT SCHEMAS
# -----------------------------------------------------------------------------
class UnitCreate(BaseModel):
    code: str = Field(..., min_length=1, max_length=20, description="Kode unik satuan (max 20 karakter)")
    name: str = Field(..., min_length=1, max_length=100, description="Nama lengkap satuan")
    symbol: Optional[str] = Field(None, max_length=20, description="Simbol satuan")
    description: Optional[str] = Field(None, max_length=255, description="Keterangan satuan")
    is_active: bool = True

    @field_validator("code", "name")
    @classmethod
    def validate_not_blank(cls, v: str) -> str:
        s = v.strip()
        if not s:
            raise ValueError("Field tidak boleh kosong atau hanya berisi spasi")
        return s

class UnitUpdate(BaseModel):
    code: Optional[str] = Field(None, min_length=1, max_length=20)
    name: Optional[str] = Field(None, min_length=1, max_length=100)
    symbol: Optional[str] = Field(None, max_length=20)
    description: Optional[str] = Field(None, max_length=255)
    is_active: Optional[bool] = None

    @field_validator("code", "name")
    @classmethod
    def validate_not_blank_if_present(cls, v: Optional[str]) -> Optional[str]:
        if v is not None:
            s = v.strip()
            if not s:
                raise ValueError("Field tidak boleh kosong atau hanya berisi spasi")
            return s
        return v

class UnitOut(BaseModel):
    id: int
    code: str
    name: str
    symbol: Optional[str] = None
    description: Optional[str] = None
    is_active: bool
    created_at: Optional[datetime] = None

    class Config:
        from_attributes = True

class ProductCreate(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)
    category_id: Optional[int] = None
    unit_id: Optional[int] = None
    rack_id: Optional[int] = None
    supplier_id: Optional[int] = None
    code: Optional[str] = None # Kode Produk 8 Digit Unik (00000001 - 99999999)
    sku: Optional[str] = None  # SKU / Alias
    barcode: str
    name: str
    description: Optional[str] = None
    buy_price: float = Field(0.0, ge=0)
    sell_price: float = Field(0.0, ge=0)
    # ⚡ PPN-001: harga jual EKSKLUSIF PPN. Produk dengan is_taxable=False tidak
    # dikenakan PPN sama sekali (mis. barang yang dikecualikan).
    # None = "belum ditentukan" -> server mewarisi default_is_taxable dari kategori
    # produk (bila ada), atau True bila produk tidak punya kategori.
    is_taxable: Optional[bool] = Field(None, description="Status kena PPN produk (harga jual eksklusif PPN)")
    # ⚡ GROSIR-001: Harga Grosir Bertingkat Khusus Member Tier
    tier_silver_min_qty: int = Field(0, ge=0, description="Minimal kuantiti grosir tier Silver")
    tier_silver_price: float = Field(0.0, ge=0, description="Harga jual grosir tier Silver")
    tier_gold_min_qty: int = Field(0, ge=0, description="Minimal kuantiti grosir tier Gold")
    tier_gold_price: float = Field(0.0, ge=0, description="Harga jual grosir tier Gold")
    tier_platinum_min_qty: int = Field(0, ge=0, description="Minimal kuantiti grosir tier Platinum")
    tier_platinum_price: float = Field(0.0, ge=0, description="Harga jual grosir tier Platinum")
    unit: str = "PCS"
    min_warehouse_stock: int = Field(10, ge=0)
    min_display_stock: int = Field(5, ge=0)
    max_warehouse_stock: int = Field(100, ge=0)
    max_display_stock: int = Field(50, ge=0)
    order_fraction: int = Field(1, gt=0)
    min_order_qty: int = Field(1, gt=0)
    lead_time_days: Optional[int] = Field(None, ge=1)
    safety_stock_days: int = Field(3, ge=1)
    target_coverage_days: int = Field(14, ge=1)
    initial_warehouse_stock: float = Field(0.0, ge=0)
    initial_display_rack_id: Optional[int] = None
    initial_display_stock: float = Field(0.0, ge=0)
    store_id: Optional[int] = None
    allow_negative_margin: bool = Field(False, description="Izinkan harga jual di bawah harga beli/HPP")
    negative_margin_reason: Optional[str] = Field(None, description="Alasan margin minus")

class ProductUpdate(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)
    category_id: Optional[int] = None
    unit_id: Optional[int] = None
    rack_id: Optional[int] = None
    supplier_id: Optional[int] = None
    code: Optional[str] = None
    sku: Optional[str] = None
    barcode: Optional[str] = None
    name: Optional[str] = None
    description: Optional[str] = None
    buy_price: Optional[float] = Field(None, ge=0)
    sell_price: Optional[float] = Field(None, ge=0)
    is_taxable: Optional[bool] = Field(None, description="Status kena PPN produk")
    # ⚡ GROSIR-001: Update Harga Grosir Bertingkat Khusus Member Tier
    tier_silver_min_qty: Optional[int] = Field(None, ge=0)
    tier_silver_price: Optional[float] = Field(None, ge=0)
    tier_gold_min_qty: Optional[int] = Field(None, ge=0)
    tier_gold_price: Optional[float] = Field(None, ge=0)
    tier_platinum_min_qty: Optional[int] = Field(None, ge=0)
    tier_platinum_price: Optional[float] = Field(None, ge=0)
    unit: Optional[str] = None
    min_warehouse_stock: Optional[int] = Field(None, ge=0)
    min_display_stock: Optional[int] = Field(None, ge=0)
    max_warehouse_stock: Optional[int] = Field(None, ge=0)
    max_display_stock: Optional[int] = Field(None, ge=0)
    order_fraction: Optional[int] = Field(None, gt=0)
    min_order_qty: Optional[int] = Field(None, gt=0)
    lead_time_days: Optional[int] = Field(None, ge=1)
    safety_stock_days: Optional[int] = Field(None, ge=1)
    target_coverage_days: Optional[int] = Field(None, ge=1)
    is_active: Optional[bool] = None
    allow_negative_margin: bool = Field(False, description="Izinkan harga jual di bawah harga beli/HPP")
    negative_margin_reason: Optional[str] = Field(None, description="Alasan margin minus")

class ProductTaxableBulkUpdate(BaseModel):
    """⚡ PPN-001 (FASE 1): Penandaan massal status kena PPN.

    Alat pendukung alur "default kena PPN, rapikan menyusul": tandai per kategori
    (mis. seluruh Sembako) alih-alih mencetang ribuan produk satu per satu.
    """
    is_taxable: bool = Field(..., description="Status kena PPN yang akan diterapkan")
    category_id: Optional[int] = Field(None, description="Target seluruh produk pada kategori ini")
    product_ids: Optional[List[int]] = Field(None, description="Target daftar produk spesifik")
    apply_to_category_default: Optional[bool] = Field(
        False, description="Jika True, default_is_taxable kategori ikut disetel (produk baru mewarisi)"
    )

class BulkImportProductItem(BaseModel):
    """Skema data untuk satu baris item produk pada bulk import Excel/CSV.
    
    Menggunakan extra="allow" agar fleksibel terhadap kolom tambahan non-standar
    dari file spreadsheet pengguna tanpa menyebabkan penolakan 422.
    """
    model_config = ConfigDict(extra="allow")

    barcode: Optional[Union[str, int]] = Field(None, description="Barcode produk")
    sku: Optional[Union[str, int]] = Field(None, description="SKU produk")
    name: Optional[str] = Field(None, description="Nama produk")
    code: Optional[str] = Field(None, description="Kode produk internal (opsional)")
    category_name: Optional[str] = Field(None, description="Nama kategori produk")
    unit: Optional[str] = Field("PCS", description="Nama/kode satuan produk")
    rack_code: Optional[str] = Field(None, description="Kode rak display")
    rack_name: Optional[str] = Field(None, description="Nama rak display")
    rack: Optional[str] = Field(None, description="Kode/nama rak alternatif")
    supplier_name: Optional[str] = Field(None, description="Nama supplier")
    supplier: Optional[str] = Field(None, description="Nama supplier alternatif")
    buy_price: Optional[Union[float, int, str]] = Field(None, description="Harga beli modal HPP")
    sell_price: Optional[Union[float, int, str]] = Field(None, description="Harga jual")
    min_stock: Optional[Union[int, str]] = Field(None, description="Stok minimum")
    max_stock: Optional[Union[int, str]] = Field(None, description="Stok maksimum")
    min_display_stock: Optional[Union[int, str]] = Field(None, description="Stok minimum display")
    max_display_stock: Optional[Union[int, str]] = Field(None, description="Stok maksimum display")
    min_warehouse_stock: Optional[Union[int, str]] = Field(None, description="Stok minimum gudang")
    max_warehouse_stock: Optional[Union[int, str]] = Field(None, description="Stok maksimum gudang")
    initial_stock: Optional[Union[int, str]] = Field(None, description="Stok awal")
    total_stock: Optional[Union[int, str]] = Field(None, description="Total stok alternatif")
    order_fraction: Optional[Union[int, str]] = Field(None, description="Kelipatan order")
    min_order_qty: Optional[Union[int, str]] = Field(None, description="Minimal order PO")
    lead_time_days: Optional[Union[int, str]] = Field(None, description="Lead time pemesanan (hari)")
    safety_stock_days: Optional[Union[int, str]] = Field(None, description="Safety stock (hari)")
    target_coverage_days: Optional[Union[int, str]] = Field(None, description="Target coverage (hari)")
    description: Optional[str] = Field(None, description="Deskripsi/keterangan produk")
    is_active: Optional[Union[bool, str, int]] = Field(None, description="Status keaktifan produk")
    is_taxable: Optional[Union[bool, str, int]] = Field(None, description="Status kena PPN")

class BulkImportProductsRequest(BaseModel):
    """Payload pembungkus untuk bulk import produk."""
    items: List[BulkImportProductItem] = Field(default_factory=list, description="Daftar produk yang akan diimport")
    store_id: Optional[int] = Field(1, description="ID store/warehouse tujuan penempatan rak & stok")
    allow_negative_margin: bool = Field(False, description="Izinkan harga jual di bawah harga beli/HPP secara massal")

class ProductStockDetail(BaseModel):
    rack_id: Optional[int] = None
    rack_name: Optional[str] = None
    is_display: bool = False
    stock_qty: int

class ProductOut(BaseModel):
    id: int
    category_id: Optional[int] = None
    category_name: Optional[str] = None
    unit_id: Optional[int] = None
    unit_name: Optional[str] = None
    rack_id: Optional[int] = None
    rack_code: Optional[str] = None
    rack_name: Optional[str] = None
    supplier_id: Optional[int] = None
    supplier_name: Optional[str] = None
    code: Optional[str] = None
    sku: str
    barcode: str
    name: str
    description: Optional[str] = None
    buy_price: float = 0.0
    sell_price: float = 0.0
    is_taxable: bool = True
    tier_silver_min_qty: Optional[int] = 0
    tier_silver_price: Optional[float] = 0.0
    tier_gold_min_qty: Optional[int] = 0
    tier_gold_price: Optional[float] = 0.0
    tier_platinum_min_qty: Optional[int] = 0
    tier_platinum_price: Optional[float] = 0.0
    margin_amount: Optional[float] = 0.0
    margin_percentage: Optional[float] = 0.0
    unit: Optional[str] = "PCS"
    min_warehouse_stock: Optional[int] = 10
    min_display_stock: Optional[int] = 5
    max_warehouse_stock: Optional[int] = 100
    max_display_stock: Optional[int] = 50
    order_fraction: Optional[int] = 1
    min_order_qty: Optional[int] = 1
    lead_time_days: Optional[int] = 3
    safety_stock_days: Optional[int] = 3
    target_coverage_days: Optional[int] = 14
    avg_daily_sales: Optional[float] = 0.0
    dynamic_min_stock: Optional[int] = 10
    dynamic_max_stock: Optional[int] = 100
    suggested_order_qty: Optional[int] = 0
    max_stock: Optional[int] = 150
    total_warehouse_stock: Optional[float] = 0.0
    total_display_stock: Optional[float] = 0.0
    total_stock: Optional[float] = 0.0
    display_rack_id: Optional[int] = None
    is_active: bool = True

    class Config:
        from_attributes = True


# -----------------------------------------------------------------------------
# INVENTORY & REPLENISHMENT SCHEMAS
# -----------------------------------------------------------------------------
class ReplenishmentRequest(BaseModel):
    product_id: int
    store_id: int
    target_rack_id: int
    qty: int = Field(..., gt=0)
    notes: Optional[str] = "Replenishment dari Gudang ke Rak Display Toko"

class PurchaseReceiptItem(BaseModel):
    product_id: int
    qty: int = Field(..., gt=0)
    buy_price: Optional[float] = Field(None, ge=0)

class PurchaseReceiptRequest(BaseModel):
    store_id: int
    supplier_name: str
    reference_no: str
    items: List[PurchaseReceiptItem]
    target_rack_id: Optional[int] = None # None = Masuk Gudang Umum
    notes: Optional[str] = None

class StockOpnameRequest(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)
    product_id: int
    store_id: int
    rack_id: Optional[int] = None
    actual_qty: float = Field(..., ge=0)
    notes: str

class StockOpnameStartRequest(BaseModel):
    store_id: int
    opname_type: str = "FULL_STORE" # FULL_STORE / BY_RACK / BY_CATEGORY
    target_rack_id: Optional[int] = None
    target_category_id: Optional[int] = None
    notes: Optional[str] = None

class StockOpnameCountItemInput(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)
    product_id: int
    physical_qty_display: Optional[float] = Field(None, ge=0)
    physical_qty_warehouse: Optional[float] = Field(None, ge=0)
    notes: Optional[str] = None

class StockOpnameCountBatchRequest(BaseModel):
    items: List[StockOpnameCountItemInput]
    counted_by: Optional[str] = None
    counted_device: Optional[str] = None

class StockOpnamePhaseCompleteRequest(BaseModel):
    uncounted_mode: str = "reject"  # "reject" | "zero" | "leave_uncounted"
    counted_by: Optional[str] = None
    counted_device: Optional[str] = None

class StockOpnameFinalizeRequest(BaseModel):
    notes: Optional[str] = None
    force_finalize_high_variance: bool = False
    partial_counted_only: bool = False
    supervisor_username: Optional[str] = None
    supervisor_password: Optional[str] = None

class StockOpnameItemOut(BaseModel):
    id: int
    session_id: int
    product_id: int
    product_name: Optional[str] = None
    product_sku: Optional[str] = None
    product_barcode: Optional[str] = None
    category_name: Optional[str] = None
    unit: Optional[str] = "PCS"
    captured_system_stock: float
    initial_physical_qty_display: float = 0.0
    initial_physical_qty_warehouse: float = 0.0
    initial_total_physical_qty: float = 0.0
    physical_qty_display: float
    physical_qty_warehouse: float
    total_physical_qty: float
    sales_out_qty: float = 0.0
    received_in_qty: float = 0.0
    adjusted_system_stock: float = 0.0
    difference_qty: float = 0.0
    buy_price: float = 0.0
    difference_amount: float = 0.0
    is_counted: bool = False
    is_warehouse_counted: bool = False
    is_display_counted: bool = False
    is_revised: bool = False
    counted_at: Optional[datetime] = None
    counted_device: Optional[str] = None
    counted_by: Optional[str] = None
    wh_counted_device: Optional[str] = None
    wh_counted_by: Optional[str] = None
    disp_counted_device: Optional[str] = None
    disp_counted_by: Optional[str] = None
    notes: Optional[str] = None

    class Config:
        from_attributes = True

class StockOpnameRevisionCreate(BaseModel):
    item_id: int
    revised_display_qty: float
    revised_warehouse_qty: float
    revision_reason: str

class StockOpnameRevisionOut(BaseModel):
    id: int
    session_id: int
    item_id: int
    product_id: int
    product_name: Optional[str] = None
    product_barcode: Optional[str] = None
    initial_display_qty: float
    initial_warehouse_qty: float
    initial_total_qty: float
    initial_variance_qty: float
    initial_variance_amount: float
    revised_display_qty: float
    revised_warehouse_qty: float
    revised_total_qty: float
    revised_variance_qty: float
    revised_variance_amount: float
    revision_reason: str
    revised_by_name: Optional[str] = None
    created_at: datetime

    class Config:
        from_attributes = True

class StockOpnameSessionOut(BaseModel):
    id: int
    opname_no: str
    store_id: int
    store_name: Optional[str] = None
    opname_type: str
    target_rack_id: Optional[int] = None
    target_rack_name: Optional[str] = None
    target_category_id: Optional[int] = None
    target_category_name: Optional[str] = None
    status: str
    warehouse_count_status: str = "IN_PROGRESS"
    display_count_status: str = "NOT_STARTED"
    active_phase: str = "WAREHOUSE"
    warehouse_completed_at: Optional[datetime] = None
    display_completed_at: Optional[datetime] = None
    start_time: datetime
    end_time: Optional[datetime] = None
    notes: Optional[str] = None
    created_by_name: Optional[str] = None
    finalized_by_name: Optional[str] = None
    counting_devices: Optional[str] = None
    counting_operators: Optional[str] = None
    total_items: int = 0
    counted_items: int = 0
    total_diff_qty: float = 0.0
    total_diff_amount: float = 0.0
    session_token: Optional[str] = None
    created_at: Optional[datetime] = None

    class Config:
        from_attributes = True

class StockOpnameReconciliationOut(BaseModel):
    session: StockOpnameSessionOut
    items: List[StockOpnameItemOut]
    summary: dict
    revisions: List[StockOpnameRevisionOut] = []
    accuracy_analysis: dict = {}

class PriceTagQueueCreate(BaseModel):
    product_id: int = Field(..., gt=0, description="ID produk yang akan dicetak labelnya")
    new_price: Optional[float] = Field(None, ge=0, description="Harga jual baru")
    old_price: Optional[float] = Field(None, ge=0, description="Harga jual lama")
    store_id: Optional[int] = Field(None, description="ID cabang toko target antrean label")

class PriceTagQueueBatchCreate(BaseModel):
    store_id: Optional[int] = Field(None, description="ID cabang toko target antrean label")
    product_ids: Optional[List[int]] = Field(default_factory=list, description="Daftar ID produk yang akan dimasukkan ke antrean")
    items: Optional[List[Dict[str, Any]]] = Field(default_factory=list, description="Daftar item custom beserta harga opsional")

class PriceTagMarkPrintedRequest(BaseModel):
    ids: List[int] = Field(default_factory=list, description="Daftar ID antrean price tag yang sudah dicetak")

class PriceTagQueueOut(BaseModel):
    id: int
    store_id: Optional[int] = None
    product_id: int
    product_name: str
    barcode: str
    code: Optional[str] = None
    sku: Optional[str] = None
    unit: Optional[str] = "PCS"
    is_taxable: Optional[bool] = False
    rack_name: Optional[str] = None
    old_price: float
    new_price: float
    sell_price: Optional[float] = None
    status: str
    created_at: datetime

    class Config:
        from_attributes = True

class CustomerTierSummaryOut(BaseModel):
    has_active_members: bool = False
    tiers: dict[str, float] = {}

# -----------------------------------------------------------------------------
# SHIFT SCHEMAS
# -----------------------------------------------------------------------------
class OpenShiftSchema(BaseModel):
    store_id: int
    shift_number: str
    register_no: str = "POS-01"
    initial_cash_float: float = Field(..., ge=0, description="Modal kas awal kasir (wajib >= 0)")

class CloseShiftSchema(BaseModel):
    shift_id: int
    actual_cash_counted: float = Field(..., ge=0, description="Hitungan fisik kas akhir (wajib >= 0)")
    discrepancy_note: Optional[str] = None
    closing_date: Optional[str] = Field(None, description="Tanggal/waktu tutup shift (format: YYYY-MM-DD atau YYYY-MM-DD HH:MM:SS)")
    supervisor_username: Optional[str] = Field(None, description="Username Supervisor/Admin untuk otorisasi penutupan shift")
    supervisor_password: Optional[str] = Field(None, description="Password Supervisor/Admin untuk otorisasi penutupan shift")

class ReconcileShiftSchema(BaseModel):
    actual_cash_counted: float = Field(..., ge=0, description="Hitungan fisik kas akhir yang diverifikasi Supervisor (wajib >= 0)")
    notes: Optional[str] = Field(None, max_length=500, description="Catatan rekonsiliasi kas / alasan selisih")
    supervisor_username: Optional[str] = Field(None, description="Username Supervisor/Admin untuk otorisasi rekonsiliasi kas")
    supervisor_password: Optional[str] = Field(None, description="Password otorisasi Supervisor jika diperlukan")

class ReopenShiftSchema(BaseModel):
    reason: Optional[str] = Field(None, max_length=500, description="Alasan pembukaan kembali sesi shift kasir")

class AdjustShiftCashCountSchema(BaseModel):
    actual_cash_counted: float = Field(..., ge=0, description="Nominal fisik kas laci yang telah dihitung ulang (wajib >= 0)")
    reason: Optional[str] = Field(None, max_length=500, description="Alasan koreksi fisik kas laci")

class CashMovementSchema(BaseModel):
    shift_id: int
    movement_type: CashMovementEnum
    amount: float = Field(..., gt=0, description="Nominal pergerakan kas (wajib > 0)")
    category: Optional[str] = Field(None, description="Kategori kas (misal: Listrik, Internet, ATK, Sewa Teras, Jual Kardus)")
    person_in_charge: Optional[str] = Field(None, description="Nama penerima / pembayar uang kas")
    notes: Optional[str] = None

class CashMovementOut(BaseModel):
    id: int
    shift_id: int
    movement_type: str
    amount: float
    category: Optional[str] = None
    voucher_no: Optional[str] = None
    person_in_charge: Optional[str] = None
    notes: Optional[str] = None
    created_at: datetime
    created_by: int
    user_name: Optional[str] = None

    class Config:
        from_attributes = True

# -----------------------------------------------------------------------------
# POS CHECKOUT SCHEMAS
# -----------------------------------------------------------------------------
POS_QTY_BARCODE_MIN_DIGITS = 8
POS_QTY_HARD_MAX = 9_999_999
POS_QTY_CONFIRM_THRESHOLD = 100


def is_barcode_like_qty(raw: Any) -> bool:
    """Tolak kuantitas >= 8 digit (menyerupai barcode yang terscan di kolom qty)."""
    if raw is None or isinstance(raw, bool):
        return False
    if isinstance(raw, str):
        text = raw.strip().replace(" ", "").replace("_", "")
        if text[:1] in ("+", "-"):
            text = text[1:]
        if not text:
            return False
        if text.isdigit():
            return len(text) >= POS_QTY_BARCODE_MIN_DIGITS
        if "." in text and "," in text:
            dec_sep = "," if text.rfind(",") > text.rfind(".") else "."
            thou_sep = "." if dec_sep == "," else ","
            head, _, tail = text.rpartition(dec_sep)
            norm = head.replace(thou_sep, "") + "." + tail
        elif "." in text or "," in text:
            sep = "." if "." in text else ","
            norm = text.replace(sep, "") if text.count(sep) > 1 else text.replace(sep, ".")
        else:
            return False
        try:
            num = float(norm)
        except ValueError:
            return False
        return abs(num) > POS_QTY_HARD_MAX
    try:
        num = float(raw)
    except (TypeError, ValueError):
        return False
    return abs(num) > POS_QTY_HARD_MAX


class CartItemSchema(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)
    product_id: int
    rack_shelf_id: Optional[int] = None
    qty: float = Field(..., gt=0, description="Kuantitas produk yang dibeli (wajib > 0, mendukung desimal misal 1.5 KG)")
    sell_price: float = Field(..., ge=0, description="Harga jual satuan (wajib >= 0)")
    discount_amount: float = Field(0.0, ge=0, description="Potongan diskon per baris (wajib >= 0)")
    is_reward: Optional[bool] = Field(False, description="Penanda barang hadiah/bonus promosi (100% gratis)")
    reward_promo_id: Optional[int] = Field(None, description="ID promo yang memberikan hadiah ini")

    @field_validator("qty", mode="before")
    @classmethod
    def _reject_barcode_like_qty(cls, v):
        if is_barcode_like_qty(v):
            raise ValueError(
                "Kuantitas tidak valid (8 digit atau lebih, menyerupai nomor barcode). Periksa kembali jumlah barang."
            )
        return v

class POSCartPreviewSchema(BaseModel):
    store_id: int
    customer_id: Optional[int] = None
    customer_name: Optional[str] = "Umum"
    items: List[CartItemSchema] = Field(..., min_length=1, description="Daftar item belanja untuk kalkulasi preview")

class SplitPaymentItemSchema(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)
    payment_method: PaymentMethodEnum
    amount: float = Field(..., gt=0, description="Nominal pembayaran untuk metode ini (wajib > 0)")
    reference_no: Optional[str] = Field(None, description="Nomor referensi RRN QRIS / Approval EDC untuk metode ini")

class POSCheckoutSchema(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)
    idempotency_key: Optional[str] = None
    shift_id: int
    store_id: int
    customer_id: Optional[int] = None
    customer_name: Optional[str] = "Umum"
    payment_method: PaymentMethodEnum
    pay_amount: float = Field(..., ge=0, description="Nominal uang yang dibayarkan (wajib >= 0)")
    reference_no: Optional[str] = Field(None, description="Nomor referensi pembayaran / RRN QRIS / EDC")
    split_payments: Optional[List[SplitPaymentItemSchema]] = Field(None, description="Rincian pembayaran Split Bill (multi-metode)")
    confirm_high_qty: bool = Field(False, description="Konfirmasi eksplisit bila ada item melebihi batas qty wajar (> 100)")
    items: List[CartItemSchema] = Field(..., min_length=1, description="Daftar item belanja (wajib minimal 1 item)")


class POSQRISGenerateSchema(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)
    amount: float = Field(..., gt=0, description="Nominal pembayaran (wajib > 0)")
    order_id: Optional[str] = Field(None, description="Nomor transaksi / order reference")
    store_id: Optional[int] = Field(None, description="ID toko/cabang untuk mengambil QRIS statis toko")
    customer_name: Optional[str] = Field("", description="Nama pelanggan")
    description: Optional[str] = Field("", description="Keterangan transaksi")


class POSReturnItemSchema(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)
    product_id: int
    qty: float = Field(..., gt=0, description="Kuantitas barang yang diretur (wajib > 0)")
    rack_shelf_id: Optional[int] = None
    reason: Optional[str] = "Retur Pembeli"

class POSReturnSchema(BaseModel):
    idempotency_key: Optional[str] = None
    transaction_no: str
    shift_id: int
    store_id: int
    items: List[POSReturnItemSchema] = Field(..., min_length=1, description="Daftar item retur (wajib minimal 1 item)")
    refund_method: Optional[PaymentMethodEnum] = PaymentMethodEnum.CASH
    notes: Optional[str] = None

class SalesReturnOutSchema(BaseModel):
    # Baris flat per item retur (SSOT: tabel sales_returns + sales_return_details).
    # Kompatibel dengan kontrak laporan desktop (ReportSalesReturnView).
    id: int
    return_no: str = "-"
    movement_no: str = "-"
    status: str = "COMPLETED"
    transaction_no: str = "-"
    created_at: str = "-"
    return_date: str = "-"
    store_id: Optional[int] = None
    product_id: int = 0
    product_name: str = "-"
    barcode: str = "-"
    unit: str = "PCS"
    return_qty: int = 0
    unit_price: float = 0.0
    refund_subtotal: float = 0.0
    customer_id: Optional[int] = None
    customer_name: str = "Umum"
    cashier_name: str = "-"
    payment_method: str = "CASH"
    reason: str = "-"
    notes: str = "-"

# -----------------------------------------------------------------------------
# EOD / CLOSE THE DAY SCHEMAS
# -----------------------------------------------------------------------------
class CloseTheDaySchema(BaseModel):
    store_id: int
    closing_date: str  # Format YYYY-MM-DD
    notes: Optional[str] = None

class CloseTheMonthSchema(BaseModel):
    store_id: int
    period_year: int
    period_month: int
    notes: Optional[str] = None
    force_unclosed_days: Optional[bool] = False

class ReopenTheDaySchema(BaseModel):
    store_id: int
    closing_date: str  # Format YYYY-MM-DD
    reason: Optional[str] = None

class ReopenTheMonthSchema(BaseModel):
    store_id: int
    period_year: int
    period_month: int
    reason: Optional[str] = None

# -----------------------------------------------------------------------------
# POS TERMINAL / STATION SCHEMAS
# -----------------------------------------------------------------------------
class TerminalCreateSchema(BaseModel):
    code: str
    name: str
    store_id: int
    type: Optional[str] = "KASIR_STANDALONE"
    hostname: Optional[str] = None
    mac_address: Optional[str] = None
    ip_address: Optional[str] = None
    os_info: Optional[str] = None
    printer_name: Optional[str] = None
    scanner_port: Optional[str] = None
    is_active: Optional[bool] = True
    notes: Optional[str] = None

class TerminalUpdateSchema(BaseModel):
    code: Optional[str] = None
    name: Optional[str] = None
    store_id: Optional[int] = None
    type: Optional[str] = None
    hostname: Optional[str] = None
    mac_address: Optional[str] = None
    ip_address: Optional[str] = None
    os_info: Optional[str] = None
    printer_name: Optional[str] = None
    scanner_port: Optional[str] = None
    is_active: Optional[bool] = None
    notes: Optional[str] = None

class TerminalOut(BaseModel):
    id: int
    code: str
    name: str
    store_id: int
    store_name: Optional[str] = None
    type: Optional[str] = "KASIR_STANDALONE"
    hostname: Optional[str] = None
    mac_address: Optional[str] = None
    ip_address: Optional[str] = None
    os_info: Optional[str] = None
    printer_name: Optional[str] = None
    scanner_port: Optional[str] = None
    is_active: bool = True
    notes: Optional[str] = None
    created_at: Optional[datetime] = None

    class Config:
        from_attributes = True

# -----------------------------------------------------------------------------
# PROCUREMENT & SUPPLY CHAIN SCHEMAS
# -----------------------------------------------------------------------------
class SupplierCreate(BaseModel):
    code: str = Field(..., min_length=2, max_length=30)
    name: str = Field(..., min_length=2, max_length=150)
    contact_person: Optional[str] = Field(None, max_length=100)
    phone: Optional[str] = Field(None, max_length=30)
    email: Optional[str] = Field(None, max_length=100)
    address: Optional[str] = None
    city: Optional[str] = Field(None, max_length=100)
    npwp: Optional[str] = None
    is_pkp: bool = False
    payment_terms_days: Optional[int] = Field(0, ge=0, le=365)
    lead_time_days: Optional[int] = Field(3, ge=1, le=180)
    bank_name: Optional[str] = Field(None, max_length=50)
    bank_account_no: Optional[str] = None
    bank_account_name: Optional[str] = Field(None, max_length=100)
    bank_account: Optional[str] = None
    notes: Optional[str] = None

    @field_validator("npwp", mode="before")
    def validate_npwp(cls, v):
        if not v:
            return None
        v_str = str(v).strip()
        if not v_str:
            return None
        clean = re.sub(r"[^0-9]", "", v_str)
        if clean and len(clean) not in (15, 16):
            raise ValueError("Nomor NPWP harus berisi 15 atau 16 digit angka.")
        return v_str

    @field_validator("bank_account_no", mode="before")
    def validate_bank_account_no(cls, v):
        if not v:
            return None
        v_str = str(v).strip()
        if not v_str:
            return None
        clean = re.sub(r"[\s\-]", "", v_str)
        if not clean.isalnum() or len(clean) < 4 or len(clean) > 30:
            raise ValueError("Nomor rekening harus terdiri dari 4-30 karakter alfanumerik.")
        return v_str

class SupplierUpdate(BaseModel):
    code: Optional[str] = Field(None, min_length=2, max_length=30)
    name: Optional[str] = Field(None, min_length=2, max_length=150)
    contact_person: Optional[str] = Field(None, max_length=100)
    phone: Optional[str] = Field(None, max_length=30)
    email: Optional[str] = Field(None, max_length=100)
    address: Optional[str] = None
    city: Optional[str] = Field(None, max_length=100)
    npwp: Optional[str] = None
    is_pkp: Optional[bool] = None
    payment_terms_days: Optional[int] = Field(None, ge=0, le=365)
    lead_time_days: Optional[int] = Field(None, ge=1, le=180)
    bank_name: Optional[str] = Field(None, max_length=50)
    bank_account_no: Optional[str] = None
    bank_account_name: Optional[str] = Field(None, max_length=100)
    bank_account: Optional[str] = None
    notes: Optional[str] = None
    is_active: Optional[bool] = None

    @field_validator("npwp", mode="before")
    def validate_npwp(cls, v):
        if not v:
            return None
        v_str = str(v).strip()
        if not v_str:
            return None
        clean = re.sub(r"[^0-9]", "", v_str)
        if clean and len(clean) not in (15, 16):
            raise ValueError("Nomor NPWP harus berisi 15 atau 16 digit angka.")
        return v_str

    @field_validator("bank_account_no", mode="before")
    def validate_bank_account_no(cls, v):
        if not v:
            return None
        v_str = str(v).strip()
        if not v_str:
            return None
        clean = re.sub(r"[\s\-]", "", v_str)
        if not clean.isalnum() or len(clean) < 4 or len(clean) > 30:
            raise ValueError("Nomor rekening harus terdiri dari 4-30 karakter alfanumerik.")
        return v_str

class SupplierOut(BaseModel):
    id: int
    code: str
    name: str
    contact_person: Optional[str] = None
    phone: Optional[str] = None
    email: Optional[str] = None
    address: Optional[str] = None
    city: Optional[str] = None
    npwp: Optional[str] = None
    is_pkp: bool = False
    payment_terms_days: int = 0
    lead_time_days: int = 3
    bank_name: Optional[str] = None
    bank_account_no: Optional[str] = None
    bank_account_name: Optional[str] = None
    bank_account: Optional[str] = None
    notes: Optional[str] = None
    product_count: int = 0
    active_po_count: int = 0
    is_active: bool = True
    created_at: Optional[datetime] = None

    class Config:
        from_attributes = True

class SupplierAuditLogOut(BaseModel):
    id: int
    supplier_id: int
    action: str
    field_name: Optional[str] = None
    old_value: Optional[str] = None
    new_value: Optional[str] = None
    user_id: Optional[int] = None
    username: Optional[str] = None
    created_at: Optional[datetime] = None

    class Config:
        from_attributes = True

# =============================================================================
# 11. CUSTOMER & LOYALTY MEMBER SCHEMAS
# =============================================================================
class CustomerCreate(BaseModel):
    code: Optional[str] = None
    name: str
    phone: str
    email: Optional[str] = None
    id_card_number: Optional[str] = None
    gender: Optional[str] = "L"
    birth_date: Optional[date] = None
    address: Optional[str] = None
    city: Optional[str] = None
    tier: Optional[str] = "REGULAR"
    discount_percent: Optional[float] = Field(0.0, ge=0.0, le=20.0)
    spend_per_point: Optional[float] = Field(None, ge=100.0, description="Nominal kelipatan belanja per 1 poin loyalty")
    payment_terms_days: Optional[int] = 14
    points_balance: Optional[int] = 0
    notes: Optional[str] = None

    @field_validator("id_card_number")
    @classmethod
    def validate_nik(cls, v):
        if not v or not v.strip():
            return None
        v_clean = v.strip()
        if not re.match(r"^\d{16}$", v_clean):
            raise ValueError("Nomor KTP/NIK harus terdiri dari 16 digit angka!")
        return v_clean

    @field_validator("birth_date", mode="before")
    @classmethod
    def parse_birth_date(cls, v):
        if not v or (isinstance(v, str) and not v.strip()):
            return None
        if isinstance(v, (datetime, date)):
            return v if isinstance(v, date) else v.date()
        if isinstance(v, str):
            v_clean = v.strip()
            for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%Y/%m/%d"):
                try:
                    return datetime.strptime(v_clean, fmt).date()
                except ValueError:
                    continue
        return v

class CustomerUpdate(BaseModel):
    code: Optional[str] = None
    name: Optional[str] = None
    phone: Optional[str] = None
    email: Optional[str] = None
    id_card_number: Optional[str] = None
    gender: Optional[str] = None
    birth_date: Optional[date] = None
    address: Optional[str] = None
    city: Optional[str] = None
    tier: Optional[str] = None
    discount_percent: Optional[float] = Field(None, ge=0.0, le=20.0)
    spend_per_point: Optional[float] = Field(None, ge=100.0, description="Nominal kelipatan belanja per 1 poin loyalty")
    payment_terms_days: Optional[int] = None
    points_balance: Optional[int] = None
    notes: Optional[str] = None
    is_active: Optional[bool] = None

    @field_validator("id_card_number")
    @classmethod
    def validate_nik_update(cls, v):
        if not v or not v.strip():
            return None
        v_clean = v.strip()
        if "*" in v_clean:
            return v_clean
        if not re.match(r"^\d{16}$", v_clean):
            raise ValueError("Nomor KTP/NIK harus terdiri dari 16 digit angka!")
        return v_clean

    @field_validator("birth_date", mode="before")
    @classmethod
    def parse_birth_date_update(cls, v):
        if not v or (isinstance(v, str) and not v.strip()):
            return None
        if isinstance(v, (datetime, date)):
            return v if isinstance(v, date) else v.date()
        if isinstance(v, str):
            v_clean = v.strip()
            for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%Y/%m/%d"):
                try:
                    return datetime.strptime(v_clean, fmt).date()
                except ValueError:
                    continue
        return v

class CustomerAdjustPoints(BaseModel):
    points_delta: int
    reason: str

class CustomerOut(BaseModel):
    id: int
    code: str
    name: str
    phone: Optional[str] = None
    email: Optional[str] = None
    id_card_number: Optional[str] = None
    gender: Optional[str] = "L"
    birth_date: Optional[date] = None
    address: Optional[str] = None
    city: Optional[str] = None
    tier: Optional[str] = "REGULAR"
    discount_percent: float = 0.0
    spend_per_point: float = 1000.0
    payment_terms_days: int = 14
    points_balance: int = 0
    lifetime_points: int = 0
    total_spent: float = 0.0
    total_transactions: int = 0
    last_transaction_date: Optional[datetime] = None
    join_date: Optional[date] = None
    notes: Optional[str] = None
    is_active: bool = True
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None

    @field_validator("discount_percent", "total_spent", mode="before")
    @classmethod
    def _coerce_float(cls, v):
        return 0.0 if v is None else float(v)

    @field_validator("spend_per_point", mode="before")
    @classmethod
    def _coerce_spend_ratio(cls, v):
        return 1000.0 if (v is None or float(v) <= 0) else float(v)

    @field_validator("points_balance", "lifetime_points", "total_transactions", mode="before")
    @classmethod
    def _coerce_int(cls, v):
        return 0 if v is None else int(v)

    @field_validator("payment_terms_days", mode="before")
    @classmethod
    def _coerce_terms(cls, v):
        return 14 if v is None else int(v)

    @field_validator("tier", mode="before")
    @classmethod
    def _coerce_tier(cls, v):
        if not v:
            return "REGULAR"
        if hasattr(v, "value"):
            return str(v.value)
        s = str(v)
        if "." in s:
            s = s.split(".")[-1]
        return s

    @field_validator("is_active", mode="before")
    @classmethod
    def _coerce_active(cls, v):
        return True if v is None else bool(v)

    class Config:
        from_attributes = True


# 1. Purchase Request (PR)
class PRItemSchema(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)
    product_id: int
    requested_qty: float = Field(..., gt=0, description="Kuantitas permintaan barang (wajib > 0)")
    buy_price: Optional[float] = Field(None, ge=0, description="Estimasi harga beli satuan")
    notes: Optional[str] = None

class PRCreateSchema(BaseModel):
    idempotency_key: Optional[str] = None
    store_id: int
    supplier_id: Optional[int] = None
    required_date: Optional[str] = None # YYYY-MM-DD
    tax_percent: Optional[float] = Field(None, ge=0)
    notes: Optional[str] = None
    items: List[PRItemSchema] = Field(..., min_length=1, description="Daftar item PR (wajib minimal 1 item)")

class PRApprovedItemSchema(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)
    product_id: int
    approved_qty: float = Field(..., ge=0)

class PRApprovalSchema(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)
    status: str # APPROVED, REJECTED
    approved_items: Optional[List[PRApprovedItemSchema]] = None
    notes: Optional[str] = None

# 2. Purchase Order (PO)
class POItemSchema(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)
    product_id: int
    ordered_qty: float = Field(..., gt=0, description="Kuantitas pemesanan (wajib > 0)")
    buy_price: float = Field(..., ge=0, description="Harga beli satuan (wajib >= 0)")

class POCreateSchema(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)
    idempotency_key: Optional[str] = None
    request_id: Optional[int] = None
    store_id: int
    supplier_id: int
    expected_delivery_date: Optional[str] = None
    payment_term: Optional[str] = "CASH" # CASH, TEMPO
    payment_due_date: Optional[str] = None
    tax_percent: Optional[float] = Field(None, ge=0)
    notes: Optional[str] = None
    items: List[POItemSchema] = Field(..., min_length=1, description="Daftar item PO (wajib minimal 1 item)")


class AutoDraftPORequest(BaseModel):
    store_id: Optional[int] = None
    window_days: Optional[int] = None
    export_xlsx: bool = True

# 3. Goods Receipt / BPB
class ReceiptItemSchema(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)
    product_id: int
    rack_shelf_id: Optional[int] = None
    received_qty: float = Field(..., gt=0, description="Kuantitas barang diterima (wajib > 0)")
    buy_price: Optional[float] = Field(None, ge=0, description="Harga beli per unit (wajib >= 0)")
    batch_no: Optional[str] = Field(None, description="Nomor Batch/Lot produksi (opsional)")
    expiry_date: Optional[str] = Field(None, description="Tanggal kedaluwarsa YYYY-MM-DD (opsional)")
    notes: Optional[str] = None

class GoodsReceiptCreateSchema(BaseModel):
    idempotency_key: Optional[str] = None
    po_id: Optional[int] = None
    store_id: int
    supplier_id: int
    delivery_note_no: Optional[str] = None
    receipt_date: Optional[str] = None
    # ⚡ PPN-001 (FASE 5): tarif PPN MASUKAN dari faktur pajak supplier.
    # 0.0 = tidak ada faktur pajak / supplier non-PKP → AP tidak berubah.
    tax_percent: Optional[float] = Field(None, ge=0, description="Tarif PPN masukan (%) dari faktur pajak supplier")
    payment_term: Optional[str] = Field("TEMPO", description="Termin pembayaran: TEMPO atau CASH")
    payment_due_date: Optional[str] = Field(None, description="Jatuh tempo pembayaran jika TEMPO (YYYY-MM-DD)")
    notes: Optional[str] = None
    items: List[ReceiptItemSchema] = Field(..., min_length=1, description="Daftar item BPB (wajib minimal 1 item)")

# 4. Purchase Return
class ReturnItemSchema(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)
    product_id: int
    rack_shelf_id: Optional[int] = None
    return_qty: float = Field(..., gt=0, description="Kuantitas retur pembelian (wajib > 0)")
    buy_price: float = Field(..., ge=0, description="Harga beli unit (wajib >= 0)")
    reason: Optional[str] = None

class PurchaseReturnCreateSchema(BaseModel):
    idempotency_key: Optional[str] = None
    receipt_id: Optional[int] = None
    po_id: Optional[int] = None
    store_id: int
    supplier_id: int
    return_date: Optional[str] = Field(None, description="Tanggal retur pembelian (YYYY-MM-DD, default hari ini)")
    reason: Optional[str] = None
    notes: Optional[str] = None
    tax_percent: Optional[float] = Field(None, ge=0.0, le=100.0, description="Tarif PPN masukan retur (jika None, otomatis mewarisi dari BPB)")
    items: List[ReturnItemSchema] = Field(..., min_length=1, description="Daftar item retur pembelian (wajib minimal 1 item)")

# -----------------------------------------------------------------------------
# 5. PROMOTIONS & SIMULATION SCHEMAS
# -----------------------------------------------------------------------------
class PromotionCreate(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)
    code: Optional[str] = None
    name: str
    promo_type: str = "DIRECT_DISCOUNT" # DIRECT_DISCOUNT, BUY_X_GET_Y, MIN_PURCHASE
    product_id: Optional[int] = None
    category_id: Optional[int] = None
    reward_product_id: Optional[int] = None
    reward_qty: Optional[float] = Field(1.0, gt=0)
    discount_percent: Optional[float] = Field(0.0, ge=0, le=100.0)
    discount_amount: Optional[float] = Field(0.0, ge=0)
    min_purchase_qty: Optional[float] = Field(1.0, gt=0)
    min_purchase_amount: Optional[float] = Field(0.0, ge=0)
    is_stackable: Optional[bool] = False
    floor_price_protection: Optional[bool] = True
    target_tier: Optional[str] = "ALL"
    auto_price_tag: Optional[bool] = True
    start_date: Optional[date] = None
    end_date: Optional[date] = None
    is_active: Optional[bool] = True

    @field_validator("start_date", "end_date", mode="before")
    @classmethod
    def parse_promo_dates(cls, v):
        if not v or (isinstance(v, str) and not v.strip()):
            return None
        if isinstance(v, (datetime, date)):
            return v if isinstance(v, date) else v.date()
        if isinstance(v, str):
            v_clean = v.strip()
            for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%Y/%m/%d"):
                try:
                    return datetime.strptime(v_clean, fmt).date()
                except ValueError:
                    continue
        return v

class PromotionUpdate(BaseModel):
    name: Optional[str] = None
    promo_type: Optional[str] = None
    product_id: Optional[int] = None
    category_id: Optional[int] = None
    reward_product_id: Optional[int] = None
    reward_qty: Optional[float] = Field(None, gt=0)
    discount_percent: Optional[float] = Field(None, ge=0, le=100.0)
    discount_amount: Optional[float] = Field(None, ge=0)
    min_purchase_qty: Optional[float] = Field(None, gt=0)
    min_purchase_amount: Optional[float] = Field(None, ge=0)
    is_stackable: Optional[bool] = None
    floor_price_protection: Optional[bool] = None
    target_tier: Optional[str] = None
    auto_price_tag: Optional[bool] = None
    start_date: Optional[date] = None
    end_date: Optional[date] = None
    is_active: Optional[bool] = None

    @field_validator("start_date", "end_date", mode="before")
    @classmethod
    def parse_promo_update_dates(cls, v):
        if not v or (isinstance(v, str) and not v.strip()):
            return None
        if isinstance(v, (datetime, date)):
            return v if isinstance(v, date) else v.date()
        if isinstance(v, str):
            v_clean = v.strip()
            for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%Y/%m/%d"):
                try:
                    return datetime.strptime(v_clean, fmt).date()
                except ValueError:
                    continue
        return v

class PromotionOut(BaseModel):
    id: int
    code: str
    name: str
    promo_type: str
    product_id: Optional[int] = None
    product_name: Optional[str] = None
    product_sku: Optional[str] = None
    product_barcode: Optional[str] = None
    category_id: Optional[int] = None
    category_name: Optional[str] = None
    reward_product_id: Optional[int] = None
    reward_product_name: Optional[str] = None
    reward_qty: float = 1.0
    discount_percent: float = 0.0
    discount_amount: float = 0.0
    min_purchase_qty: float = 1.0
    min_purchase_amount: float = 0.0
    is_stackable: bool = False
    floor_price_protection: bool = True
    target_tier: str = "ALL"
    auto_price_tag: bool = True
    start_date: Optional[date] = None
    end_date: Optional[date] = None
    is_active: bool = True
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None

    class Config:
        from_attributes = True

class PromoSimulationRequest(BaseModel):
    product_id: Optional[int] = None
    category_id: Optional[int] = None
    promo_type: str = "DIRECT_DISCOUNT"
    discount_percent: Optional[float] = Field(0.0, ge=0, le=100.0)
    discount_amount: Optional[float] = Field(0.0, ge=0)
    min_purchase_qty: Optional[float] = Field(1.0, gt=0)
    reward_product_id: Optional[int] = None
    reward_qty: Optional[float] = Field(1.0, gt=0)
    is_stackable: Optional[bool] = False
    customer_tier: Optional[str] = "REGULAR" # REGULAR, SILVER, GOLD, PLATINUM

# Alias untuk standardisasi penamaan schema
PromotionSimulateRequest = PromoSimulationRequest

class PromoSimulationItemResult(BaseModel):
    product_id: int
    product_code: str
    product_name: str
    buy_price: float # HPP Modal
    normal_sell_price: float
    normal_margin_rp: float
    normal_margin_pct: float
    discount_promo_rp: float
    discount_member_rp: float
    total_discount_rp: float
    final_sell_price: float
    new_margin_rp: float
    new_margin_pct: float
    margin_status: str # SAFE (>= 5%), LOW_MARGIN (0% - 5%), LOSS (< 0%)
    margin_status_label: str
    warning_message: Optional[str] = None
    reward_info: Optional[str] = None

class PromoSimulationResult(BaseModel):
    success: bool
    summary: str
    items: List[PromoSimulationItemResult]


# =============================================================================
# ACCOUNTS PAYABLE & ACCOUNTS RECEIVABLE SCHEMAS
# =============================================================================
class PayableInstallmentCreate(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)
    amount: float = Field(..., gt=0, description="Nominal pembayaran cicilan hutang (wajib > 0)")
    discount_amount: Optional[float] = Field(0.0, ge=0)
    penalty_amount: Optional[float] = Field(0.0, ge=0)
    payment_method: Optional[str] = "CASH"
    bank_name: Optional[str] = None
    reference_no: Optional[str] = None
    notes: Optional[str] = None

class PayableInstallmentOut(BaseModel):
    id: int
    installment_no: str
    payable_id: int
    payment_date: datetime
    amount: float
    discount_amount: float = 0.0
    penalty_amount: float = 0.0
    payment_method: str = "CASH"
    bank_name: Optional[str] = None
    reference_no: Optional[str] = None
    notes: Optional[str] = None
    created_by: int
    shift_id: Optional[int] = None
    created_at: Optional[datetime] = None

    class Config:
        from_attributes = True

class AccountsPayableOut(BaseModel):
    id: int
    payable_no: str
    store_id: int
    supplier_id: int
    supplier_name: Optional[str] = None
    purchase_order_id: Optional[int] = None
    goods_receipt_id: Optional[int] = None
    invoice_date: date
    due_date: date
    days_until_due: Optional[int] = None
    total_amount: float
    paid_amount: float
    discount_amount: float
    return_deduction_amount: float = 0.0
    remaining_amount: float
    status: str
    notes: Optional[str] = None
    created_by: Optional[int] = None
    created_by_name: Optional[str] = "Admin"
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None
    installments: List[PayableInstallmentOut] = []

    class Config:
        from_attributes = True

class ReceivableInstallmentCreate(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)
    amount: float = Field(..., gt=0, description="Nominal penerimaan cicilan piutang (wajib > 0)")
    discount_amount: Optional[float] = Field(0.0, ge=0)
    penalty_amount: Optional[float] = Field(0.0, ge=0)
    payment_method: Optional[str] = "CASH"
    bank_name: Optional[str] = None
    reference_no: Optional[str] = None
    notes: Optional[str] = None

class ReceivableInstallmentOut(BaseModel):
    id: int
    installment_no: str
    receivable_id: int
    payment_date: datetime
    amount: float
    discount_amount: float = 0.0
    penalty_amount: float = 0.0
    payment_method: str = "CASH"
    bank_name: Optional[str] = None
    reference_no: Optional[str] = None
    notes: Optional[str] = None
    created_by: int
    shift_id: Optional[int] = None
    created_at: Optional[datetime] = None

    class Config:
        from_attributes = True

class AccountsReceivableOut(BaseModel):
    id: int
    receivable_no: str
    store_id: int
    customer_id: Optional[int] = None
    customer_name: str
    transaction_id: Optional[int] = None
    transaction_date: date
    due_date: date
    days_until_due: Optional[int] = None
    total_amount: float
    paid_amount: float
    discount_amount: float
    penalty_amount: float
    return_deduction_amount: float = 0.0
    remaining_amount: float
    status: str
    notes: Optional[str] = None
    created_by: Optional[int] = None
    created_by_name: Optional[str] = "Admin"
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None
    installments: List[ReceivableInstallmentOut] = []

    class Config:
        from_attributes = True


class PaginatedAccountsPayableOut(BaseModel):
    total_count: int
    page: int
    limit: int
    total_pages: int
    items: List[AccountsPayableOut]

    class Config:
        from_attributes = True


class PaginatedAccountsReceivableOut(BaseModel):
    total_count: int
    page: int
    limit: int
    total_pages: int
    items: List[AccountsReceivableOut]

    class Config:
        from_attributes = True


# =============================================================================
# GENERAL LEDGER & DOUBLE-ENTRY SCHEMAS (CoA & JURNAL UMUM)
# =============================================================================
class AccountCreate(BaseModel):
    code: str
    name: str
    account_type: str
    normal_balance: str
    report_group: str
    is_cash: bool = False
    is_active: bool = True
    parent_code: Optional[str] = None


class AccountUpdate(BaseModel):
    name: Optional[str] = None
    report_group: Optional[str] = None
    is_cash: Optional[bool] = None
    is_active: Optional[bool] = None


class AccountOut(BaseModel):
    id: int
    code: str
    name: str
    account_type: str
    normal_balance: str
    report_group: str
    is_cash: bool
    is_active: bool
    is_system: bool
    parent_code: Optional[str] = None
    created_at: Optional[datetime] = None

    class Config:
        from_attributes = True


class JournalLineCreate(BaseModel):
    account_code: str
    debit: Decimal = Field(Decimal("0.00"), ge=Decimal("0.00"))
    credit: Decimal = Field(Decimal("0.00"), ge=Decimal("0.00"))
    description: Optional[str] = None


class JournalLineOut(BaseModel):
    id: int
    account_id: int
    account_code: str
    account_name: str
    debit: Decimal
    credit: Decimal
    description: Optional[str] = None

    class Config:
        from_attributes = True


class JournalEntryManualCreate(BaseModel):
    store_id: int
    entry_date: date
    description: str
    source_ref: Optional[str] = None
    lines: List[JournalLineCreate]


class OpeningBalanceCreate(BaseModel):
    store_id: int
    year: int
    lines: List[JournalLineCreate]


class JournalEntryOut(BaseModel):
    id: int
    entry_no: str
    store_id: int
    entry_date: date
    period_year: int
    period_month: int
    source_type: str
    source_ref: str
    daily_closing_id: Optional[int] = None
    description: str
    total_debit: Decimal
    total_credit: Decimal
    status: str
    is_adjustment: bool
    created_by: int
    created_at: Optional[datetime] = None
    lines: List[JournalLineOut] = []

    class Config:
        from_attributes = True


class PaginatedJournalEntriesOut(BaseModel):
    total_count: int
    page: int
    limit: int
    total_pages: int
    items: List[JournalEntryOut]

    class Config:
        from_attributes = True


# =============================================================================
# FINANCIAL REPORTING SCHEMAS (LAPORAN KEUANGAN BACKOFFICE)
# =============================================================================
class TrialBalanceRowOut(BaseModel):
    code: str
    name: str
    account_type: str
    report_group: str
    debit_mutation: Decimal
    credit_mutation: Decimal
    normal_balance: str
    ending_balance: Decimal
    ending_debit: Decimal
    ending_credit: Decimal

    class Config:
        from_attributes = True


class TrialBalanceOut(BaseModel):
    as_of_date: date
    store_id: Optional[int] = None
    total_debit_mutation: Decimal
    total_credit_mutation: Decimal
    total_ending_debit: Decimal
    total_ending_credit: Decimal
    is_balanced: bool
    rows: List[TrialBalanceRowOut]


class ReportItemOut(BaseModel):
    code: str
    name: str
    amount: Decimal


class IncomeStatementOut(BaseModel):
    start_date: date
    end_date: date
    store_id: Optional[int] = None
    consolidated: bool = False
    gross_sales: Decimal
    sales_deductions: Dict[str, Any]
    net_sales: Decimal
    cogs: Decimal
    gross_profit: Decimal
    operating_expenses: Dict[str, Any]
    operating_income: Decimal
    other_income: Dict[str, Any]
    other_expenses: Dict[str, Any]
    net_income: Decimal
    is_costing_estimated: bool = False
    costing_cutover_date: Optional[date] = None
    costing_disclaimer: Optional[str] = None
    pending_eod_count: int = 0
    pending_eod_sales: Decimal = Decimal("0.00")


class BalanceSheetOut(BaseModel):
    as_of_date: date
    store_id: Optional[int] = None
    consolidated: bool = False
    assets: Dict[str, Any]
    liabilities: Dict[str, Any]
    equity: Dict[str, Any]
    total_liabilities_and_equity: Decimal
    discrepancy: Decimal
    is_balanced: bool


class EquityStatementOut(BaseModel):
    year: int
    store_id: Optional[int] = None
    consolidated: bool = False
    beginning_equity: Decimal
    additional_capital: Decimal
    net_income: Decimal
    closed_eom_earnings: Optional[Decimal] = None
    unclosed_earnings: Optional[Decimal] = None
    withdrawals: Decimal
    ending_equity: Decimal


class CashFlowStatementOut(BaseModel):
    start_date: date
    end_date: date
    store_id: Optional[int] = None
    consolidated: bool = False
    beginning_cash: Decimal
    operating_activities: Dict[str, Any]
    investing_activities: Dict[str, Any]
    financing_activities: Dict[str, Any]
    net_change_in_cash: Decimal
    ending_cash: Decimal


class NotesToFinancialStatementsOut(BaseModel):
    year: int
    as_of_date: date
    store_id: Optional[int] = None
    consolidated: bool = False
    policies: Dict[str, Any]
    cash_and_equivalents: Dict[str, Any]
    accounts_payable: Dict[str, Any]
    accounts_receivable: Dict[str, Any]
    inventory_valuation: Dict[str, Any]
    adjustments_and_corrections: List[Dict[str, Any]]
    integrity_checks: Dict[str, Any]
    costing_cutover_date: Optional[date] = None
    costing_bootstrap_note: Optional[str] = None


# =============================================================================
# FIXED ASSETS (AKTIVA TETAP) SCHEMAS
# =============================================================================
class FixedAssetCreate(BaseModel):
    store_id: Optional[int] = None
    asset_code: Optional[str] = None
    name: str
    brand: Optional[str] = None
    model_type: Optional[str] = None
    serial_no: Optional[str] = None
    location: Optional[str] = None
    category: str = "Peralatan"
    acquisition_date: date
    acquisition_cost: Decimal
    acquisition_source: str = "SALDO_AWAL"
    supplier_id: Optional[int] = None
    due_date: Optional[date] = None
    purchase_ref: Optional[str] = None
    useful_life_months: int = 48
    salvage_value: Decimal = Decimal("0.00")
    notes: Optional[str] = None


class FixedAssetUpdate(BaseModel):
    name: Optional[str] = None
    brand: Optional[str] = None
    model_type: Optional[str] = None
    serial_no: Optional[str] = None
    location: Optional[str] = None
    purchase_ref: Optional[str] = None
    category: Optional[str] = None
    useful_life_months: Optional[int] = None
    salvage_value: Optional[Decimal] = None
    status: Optional[str] = None
    notes: Optional[str] = None


class FixedAssetDisposeRequest(BaseModel):
    disposal_type: str  # DAMAGED, LOST, WRITTEN_OFF, SOLD
    disposal_date: Optional[date] = None
    proceeds_amount: Decimal = Decimal("0.00")
    proceeds_account_code: str = "1101"
    reason: Optional[str] = None


class FixedAssetOut(BaseModel):
    id: int
    store_id: int
    asset_code: str
    name: str
    brand: Optional[str] = None
    model_type: Optional[str] = None
    serial_no: Optional[str] = None
    location: Optional[str] = None
    category: str
    acquisition_date: date
    acquisition_cost: Decimal
    acquisition_source: str = "SALDO_AWAL"
    supplier_id: Optional[int] = None
    purchase_ref: Optional[str] = None
    useful_life_months: int
    salvage_value: Decimal
    depreciation_method: str
    accumulated_depreciation: Decimal
    book_value: Decimal
    status: str
    last_depreciation_date: Optional[date] = None
    disposal_type: Optional[str] = None
    disposal_date: Optional[date] = None
    disposal_proceeds: Optional[Decimal] = None
    disposal_reason: Optional[str] = None
    notes: Optional[str] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None

    class Config:
        from_attributes = True


class FixedAssetSummaryOut(BaseModel):
    total_assets: int
    active_assets: int
    fully_depreciated_assets: int
    disposed_assets: int = 0
    total_acquisition_cost: Decimal
    total_accumulated_depreciation: Decimal
    total_book_value: Decimal


class PaginatedFixedAssetsOut(BaseModel):
    total_count: int
    page: int
    limit: int
    total_pages: int
    summary: FixedAssetSummaryOut
    items: List[FixedAssetOut]

    class Config:
        from_attributes = True


class FixedAssetDepreciationRequest(BaseModel):
    store_id: Optional[int] = None
    year: int
    month: int
    create_journal: bool = True


class FixedAssetDepreciationResult(BaseModel):
    year: int
    month: int
    store_id: int
    total_assets_processed: int
    total_depreciation_amount: Decimal
    journal_entry_no: Optional[str] = None
    details: List[Dict[str, Any]]


# -----------------------------------------------------------------------------
# ATTENDANCE & STAFF ID CARD SCAN SCHEMAS
# -----------------------------------------------------------------------------
class AttendanceScanRequest(BaseModel):
    qr_code_or_id: str
    store_id: Optional[int] = None
    notes: Optional[str] = None


class FixedAssetOpnameStartRequest(BaseModel):
    store_id: Optional[int] = None
    location_filter: Optional[str] = None
    category_filter: Optional[str] = None
    notes: Optional[str] = None


class FixedAssetOpnameScanRequest(BaseModel):
    item_id: Optional[int] = None
    asset_id: Optional[int] = None
    asset_code: Optional[str] = None
    physical_status: Optional[str] = None  # FOUND_GOOD, FOUND_DAMAGED, MISSING
    condition: Optional[str] = None        # Alias for physical_status
    actual_location: Optional[str] = None
    notes: Optional[str] = None
    checked_by: Optional[str] = None


class FixedAssetOpnameFinalizeRequest(BaseModel):
    mark_unchecked_as_missing: bool = False
    auto_dispose_damaged_lost: bool = True
    auto_dispose_missing_damaged: Optional[bool] = None
    disposal_date: Optional[date] = None
    notes: Optional[str] = None


class AttendanceOut(BaseModel):
    id: int
    store_id: int
    store_name: Optional[str] = None
    user_id: int
    user_name: str
    username: str
    nik: Optional[int] = None
    display_nik: Optional[str] = None
    user_role: Optional[str] = None
    attendance_date: date
    check_in_time: Optional[datetime] = None
    check_out_time: Optional[datetime] = None
    work_duration_minutes: int = 0
    work_duration_display: Optional[str] = None
    status: str
    late_minutes: int = 0
    shift_name: Optional[str] = None
    notes: Optional[str] = None
    created_at: Optional[datetime] = None

    class Config:
        from_attributes = True


class AttendanceScanResponse(BaseModel):
    action: str  # CHECK_IN, CHECK_OUT, ALREADY_COMPLETED
    message: str
    attendance: AttendanceOut


class AttendanceSummaryOut(BaseModel):
    attendance_date: date
    total_staff: int
    total_present: int
    total_checked_out: int
    total_late: int
    total_absent: int
    total_on_leave: int = 0


class PaginatedAttendanceOut(BaseModel):
    total_count: int
    page: int
    limit: int
    total_pages: int
    items: List[AttendanceOut]
    summary: Optional[Dict[str, Any]] = None


class ManualAttendanceSchema(BaseModel):
    user_id: int
    store_id: Optional[int] = None
    attendance_date: date
    status: str = "PRESENT"
    check_in_time: Optional[str] = None
    check_out_time: Optional[str] = None
    shift_name: Optional[str] = None
    late_minutes: int = 0
    notes: Optional[str] = None


def _normalize_hhmmss(v: Optional[str]) -> Optional[str]:
    if v is None:
        return None
    s = v.strip()
    if len(s) == 5:
        s = f"{s}:00"
    try:
        datetime.strptime(s, "%H:%M:%S")
    except ValueError as exc:
        raise ValueError("Format jam harus HH:MM atau HH:MM:SS yang valid (00:00:00 - 23:59:59).") from exc
    return s


# =============================================================================
# EMPLOYEE WORK SCHEDULE & SHIFT ROSTER SCHEMAS
# =============================================================================
class ScheduleCreateSchema(BaseModel):
    store_id: int
    user_ids: List[int]
    start_date: date
    end_date: date
    shift_name: str = "Shift 1 (Pagi)"
    start_time: str = "07:00:00"
    end_time: str = "15:00:00"
    grace_period_minutes: int = 5
    days_of_week: Optional[List[int]] = None  # [0, 1, 2, 3, 4, 5, 6] (0 = Senin, 6 = Minggu)
    notes: Optional[str] = None

    @field_validator("start_time", "end_time")
    @classmethod
    def validate_times(cls, v: str) -> str:
        return _normalize_hhmmss(v) or "07:00:00"

    @field_validator("grace_period_minutes")
    @classmethod
    def validate_grace(cls, v: int) -> int:
        if v < 0 or v > 240:
            raise ValueError("Toleransi keterlambatan harus antara 0 sampai 240 menit.")
        return v

    @field_validator("days_of_week")
    @classmethod
    def validate_days_of_week(cls, v: Optional[List[int]]) -> Optional[List[int]]:
        if v is not None and any(d < 0 or d > 6 for d in v):
            raise ValueError("days_of_week hanya menerima nilai 0 (Senin) sampai 6 (Minggu).")
        return v


class ScheduleUpdateSchema(BaseModel):
    store_id: Optional[int] = None
    shift_name: Optional[str] = None
    start_time: Optional[str] = None
    end_time: Optional[str] = None
    grace_period_minutes: Optional[int] = None
    notes: Optional[str] = None

    @field_validator("start_time", "end_time")
    @classmethod
    def validate_opt_times(cls, v: Optional[str]) -> Optional[str]:
        return _normalize_hhmmss(v)

    @field_validator("grace_period_minutes")
    @classmethod
    def validate_opt_grace(cls, v: Optional[int]) -> Optional[int]:
        if v is not None and (v < 0 or v > 240):
            raise ValueError("Toleransi keterlambatan harus antara 0 sampai 240 menit.")
        return v


class ScheduleOut(BaseModel):
    id: int
    store_id: int
    store_name: Optional[str] = None
    user_id: int
    nik: Optional[int] = None
    display_nik: Optional[str] = None
    user_name: str
    username: str
    user_role: Optional[str] = None
    schedule_date: date
    schedule_date_display: Optional[str] = None
    shift_name: str
    start_time: str
    end_time: str
    grace_period_minutes: int = 5
    notes: Optional[str] = None
    leave_id: Optional[int] = None
    created_at: Optional[datetime] = None

    class Config:
        from_attributes = True


class PaginatedScheduleOut(BaseModel):
    total_count: int
    page: int
    limit: int
    total_pages: int
    items: List[ScheduleOut]


class ScheduleCopyWeekSchema(BaseModel):
    store_id: Optional[int] = None
    source_start_date: date
    target_start_date: date


# =============================================================================
# EMPLOYEE LEAVE, PERMIT, SICK & OVERTIME SCHEMAS
# =============================================================================
class LeaveCreateSchema(BaseModel):
    user_id: Optional[int] = None
    store_id: Optional[int] = None
    leave_type: str
    start_date: date
    end_date: date
    reason: str
    attachment: Optional[str] = None


class LeaveRejectSchema(BaseModel):
    rejection_reason: Optional[str] = None


class LeaveQuotaUpdateSchema(BaseModel):
    annual_leave_quota: int

    @field_validator("annual_leave_quota")
    @classmethod
    def validate_quota(cls, v: int) -> int:
        if v < 0 or v > 60:
            raise ValueError("Kuota cuti tahunan harus antara 0 sampai 60 hari.")
        return v


class LeaveOut(BaseModel):
    id: int
    store_id: int
    store_name: Optional[str] = None
    user_id: int
    nik: Optional[int] = None
    display_nik: Optional[str] = None
    user_name: str
    user_role: Optional[str] = None
    leave_type: str
    leave_type_label: str
    start_date: date
    end_date: date
    total_days: int
    reason: str
    has_attachment: bool = False
    attachment: Optional[str] = None
    status: str
    approved_by: Optional[int] = None
    approved_by_name: Optional[str] = None
    approved_at: Optional[datetime] = None
    rejection_reason: Optional[str] = None
    created_at: Optional[datetime] = None

    class Config:
        from_attributes = True


class PaginatedLeaveOut(BaseModel):
    total_count: int
    page: int
    limit: int
    total_pages: int
    items: List[LeaveOut]


class OvertimeCreateSchema(BaseModel):
    user_id: Optional[int] = None
    store_id: Optional[int] = None
    overtime_date: date
    start_time: str
    end_time: str
    reason: str

    @field_validator("start_time", "end_time")
    @classmethod
    def validate_ot_times(cls, v: str) -> str:
        return _normalize_hhmmss(v) or "17:00:00"


class OvertimeOut(BaseModel):
    id: int
    store_id: int
    store_name: Optional[str] = None
    user_id: int
    nik: Optional[int] = None
    display_nik: Optional[str] = None
    user_name: str
    user_role: Optional[str] = None
    overtime_date: date
    start_time: str
    end_time: str
    planned_minutes: int
    planned_duration_display: str
    reason: str
    status: str
    approved_by: Optional[int] = None
    approved_by_name: Optional[str] = None
    approved_at: Optional[datetime] = None
    rejection_reason: Optional[str] = None
    created_at: Optional[datetime] = None

    class Config:
        from_attributes = True


class PaginatedOvertimeOut(BaseModel):
    total_count: int
    page: int
    limit: int
    total_pages: int
    items: List[OvertimeOut]



