from datetime import datetime, date
from typing import Optional, Union, List, Dict, Any
from app.utils.timezone import get_now_wib_naive, get_today_wib
from enum import Enum
from sqlalchemy import (
    Column, Integer, BigInteger, String, Numeric, DateTime, Date, 
    Enum as SQLEnum, ForeignKey, Text, Boolean, Index, UniqueConstraint, event, desc
)
from sqlalchemy.dialects.mysql import LONGTEXT
from sqlalchemy.orm import relationship
from app.database import Base

# -----------------------------------------------------------------------------
# ENUMS
# -----------------------------------------------------------------------------
class StoreTypeEnum(str, Enum):
    STORE = "STORE"
    WAREHOUSE = "WAREHOUSE"

class MovementTypeEnum(str, Enum):
    INITIAL_BALANCE = "INITIAL_BALANCE"       # Saldo Awal Sistem / Migrasi
    PURCHASE_RECEIPT = "PURCHASE_RECEIPT"     # Penerimaan barang supplier
    DISPLAY_LOAD = "DISPLAY_LOAD"             # Replenishment Gudang -> Rak Display
    CASHIER_SALE = "CASHIER_SALE"             # Penjualan Kasir
    SALES_RETURN = "SALES_RETURN"             # Retur Konsumen
    SUPPLIER_RETURN = "SUPPLIER_RETURN"       # Retur ke Supplier
    STOCK_OPNAME = "STOCK_OPNAME"             # Penyesuaian Selisih Fisik KKSO
    DAMAGE_WRITE_OFF = "DAMAGE_WRITE_OFF"     # Pemusnahan Barang Rusak / Kadaluarsa
    INTER_STORE_TRANSFER = "TRANSFER"         # Mutasi Antar Cabang / Antar Rak

class PaymentMethodEnum(str, Enum):
    CASH = "CASH"
    QRIS = "QRIS"
    DEBIT = "DEBIT"
    CREDIT = "CREDIT"
    SPLIT = "SPLIT"
    POINT = "POINT"
    TRANSFER = "TRANSFER"

class ShiftStatusEnum(str, Enum):
    OPEN = "OPEN"
    CLOSED = "CLOSED"
    VERIFIED = "VERIFIED"

class CashMovementEnum(str, Enum):
    FLOAT_ADD = "FLOAT_ADD"       # Tambah modal tengah shift
    PAID_OUT = "PAID_OUT"         # Pengeluaran operasional kasir (Beban / Biaya)
    EXPENSE = "EXPENSE"           # Alias eksplisit untuk beban operasional
    OTHER_INCOME = "OTHER_INCOME" # Penerimaan kas non-POS (Sewa teras, jual kardus, dll)
    CASH_DROP = "CASH_DROP"       # Setoran brankas kasir

class ClosingStatusEnum(str, Enum):
    CLOSED = "CLOSED"
    AUDITED = "AUDITED"
    LOCKED = "LOCKED"

class PriceTagStatusEnum(str, Enum):
    PENDING = "PENDING"
    PRINTED = "PRINTED"

class PromotionTypeEnum(str, Enum):
    DIRECT_DISCOUNT = "DIRECT_DISCOUNT"       # Potongan harga langsung (Nominal / Persentase)
    BUY_X_GET_Y = "BUY_X_GET_Y"               # Beli X dapat Y
    MIN_PURCHASE = "MIN_PURCHASE"             # Minimal belanja Rp X diskon Rp Y

class OpnameTypeEnum(str, Enum):
    FULL_STORE = "FULL_STORE"                 # Seluruh item / stok toko
    BY_RACK = "BY_RACK"                       # Per Rak Display tertentu
    BY_CATEGORY = "BY_CATEGORY"               # Per Kategori Produk tertentu

class OpnameStatusEnum(str, Enum):
    IN_PROGRESS = "IN_PROGRESS"               # Sesi KKSO sedang berjalan / input fisik awal
    DRAFT_RECONCILED = "DRAFT_RECONCILED"     # Draft rekonsiliasi dibuat / hitungan awal terkunci (tahap koreksi selisih)
    FINALIZED = "FINALIZED"                   # Selesai & saldo sudah disesuaikan
    CANCELLED = "CANCELLED"                   # Dibatalkan tanpa perubahan saldo

# Alias untuk backwards compatibility
StockOpnameStatusEnum = OpnameStatusEnum
CashMovementTypeEnum = CashMovementEnum

class CustomerTierEnum(str, Enum):
    REGULAR = "REGULAR"       # Member Standar (Poin reguler)
    SILVER = "SILVER"         # Member Silver (Diskon 2% + Poin x1.2)
    GOLD = "GOLD"             # Member Gold (Diskon 5% + Poin x1.5)
    PLATINUM = "PLATINUM"     # Member Platinum (Diskon 10% + Poin x2.0)

from app.config import DEFAULT_TIER_SPEND_PER_POINT as _CFG_TIER_SPEND_PER_POINT

DEFAULT_TIER_SPEND_PER_POINT = {
    tier: _CFG_TIER_SPEND_PER_POINT.get(tier.value, 1000.0)
    for tier in CustomerTierEnum
}

DEFAULT_TIER_SPEND_PER_POINT_MAP = dict(_CFG_TIER_SPEND_PER_POINT)

class DebtStatusEnum(str, Enum):
    UNPAID = "BELUM_LUNAS"    # Belum ada pembayaran sama sekali
    PARTIAL = "SEBAGIAN"      # Sudah dicicil sebagian, masih ada sisa
    PAID = "LUNAS"            # Sudah lunas penuh
    CANCELLED = "DIBATALKAN"  # Dibatalkan / Dihapuskan (Write-off)

class AccountTypeEnum(str, Enum):
    ASET = "ASET"
    KEWAJIBAN = "KEWAJIBAN"
    EKUITAS = "EKUITAS"
    PENDAPATAN = "PENDAPATAN"
    BEBAN = "BEBAN"

class NormalBalanceEnum(str, Enum):
    DEBIT = "DEBIT"
    KREDIT = "KREDIT"

class JournalSourceTypeEnum(str, Enum):
    EOD_SALES = "EOD_SALES"
    PURCHASE_RECEIPT = "PURCHASE_RECEIPT"
    PURCHASE_RETURN = "PURCHASE_RETURN"
    SALES_RETURN = "SALES_RETURN"
    AP_PAYMENT = "AP_PAYMENT"
    AR_PAYMENT = "AR_PAYMENT"
    CASH_MOVEMENT = "CASH_MOVEMENT"
    STOCK_OPNAME = "STOCK_OPNAME"
    OPENING_BALANCE = "OPENING_BALANCE"
    MANUAL_ADJUSTMENT = "MANUAL_ADJUSTMENT"
    EOM_CLOSING = "EOM_CLOSING"

class JournalEntryStatusEnum(str, Enum):
    POSTED = "POSTED"
    REVERSED = "REVERSED"

class FixedAssetStatusEnum(str, Enum):
    ACTIVE = "ACTIVE"
    FULLY_DEPRECIATED = "FULLY_DEPRECIATED"
    DISPOSED = "DISPOSED"
    DAMAGED = "DAMAGED"
    LOST = "LOST"
    SOLD = "SOLD"


class AssetConditionEnum(str, Enum):
    UNCHECKED = "UNCHECKED"
    FOUND_GOOD = "FOUND_GOOD"
    FOUND_DAMAGED = "FOUND_DAMAGED"
    MISSING = "MISSING"


class AssetOpnameStatusEnum(str, Enum):
    IN_PROGRESS = "IN_PROGRESS"
    FINALIZED = "FINALIZED"
    CANCELLED = "CANCELLED"

class AttendanceStatusEnum(str, Enum):
    PRESENT = "PRESENT"       # Hadir / Tepat Waktu
    LATE = "LATE"             # Terlambat
    HALF_DAY = "HALF_DAY"     # Setengah Hari
    OVERTIME = "OVERTIME"     # Lembur
    LEAVE = "LEAVE"           # Cuti Resmi Disetujui
    PERMIT = "PERMIT"         # Izin Resmi Disetujui
    SICK = "SICK"             # Sakit Resmi
    ABSENT = "ABSENT"         # Alfa / Mangkir


class LeaveTypeEnum(str, Enum):
    ANNUAL_LEAVE = "ANNUAL_LEAVE"    # Cuti Tahunan (mengurangi kuota tahunan)
    PERMIT = "PERMIT"                # Izin Pribadi
    SICK = "SICK"                    # Sakit (opsional surat dokter)
    SPECIAL_LEAVE = "SPECIAL_LEAVE"  # Cuti Khusus (tidak mengurangi kuota tahunan)


class RequestStatusEnum(str, Enum):
    PENDING = "PENDING"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    CANCELLED = "CANCELLED"



# -----------------------------------------------------------------------------
# MASTER MODELS
# -----------------------------------------------------------------------------
class Role(Base):
    __tablename__ = "roles"
    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(50), unique=True, nullable=False) # Admin, Supervisor, Cashier, Warehouse
    description = Column(String(255), nullable=True)
    permissions = Column(Text, nullable=True) # JSON list of permission keys
    is_manager = Column(Boolean, default=False, nullable=False) # Level manajerial (akses laba/HPP & laporan eksekutif)
    hourly_cost_rate = Column(Numeric(12, 2), default=0.00, server_default="0.00", nullable=False)

    users = relationship("User", back_populates="role")

class WarehouseStore(Base):
    __tablename__ = "warehouses_stores"
    id = Column(Integer, primary_key=True, index=True)
    code = Column(String(20), unique=True, nullable=False)   # Misal: TKO-01, GDG-PST
    name = Column(String(100), nullable=False)
    type = Column(SQLEnum(StoreTypeEnum), default=StoreTypeEnum.STORE)
    address = Column(Text, nullable=True)
    phone = Column(String(30), nullable=True)
    logo = Column(Text, nullable=True)                       # Base64 string / Data URI logo toko
    qris_static_payload = Column(Text, nullable=True)        # String EMVCo QRIS statis resmi toko untuk konversi dinamis
    auto_draft_po_on_eod = Column(Boolean, default=False, server_default="0", nullable=False)
    rop_window_days = Column(Integer, default=30, server_default="30", nullable=False)
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=get_now_wib_naive)

    users = relationship("User", back_populates="store")
    racks = relationship("RackShelf", back_populates="store")
    stocks = relationship("ProductStock", back_populates="store")
    shifts = relationship("ShiftLog", back_populates="store")
    transactions = relationship("Transaction", back_populates="store")
    daily_closings = relationship("DailyClosing", back_populates="store")
    terminals = relationship("POSTerminal", back_populates="store")

class User(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True, index=True)
    username = Column(String(50), unique=True, nullable=False, index=True)
    nik = Column(BigInteger, unique=True, nullable=True, index=True)
    password_hash = Column(String(255), nullable=False)
    full_name = Column(String(100), nullable=False)
    email = Column(String(100), nullable=True)
    photo = Column(Text().with_variant(LONGTEXT, "mysql"), nullable=True)
    role_id = Column(Integer, ForeignKey("roles.id"), nullable=True)
    warehouse_store_id = Column(Integer, ForeignKey("warehouses_stores.id"), nullable=True)
    is_active = Column(Boolean, default=True)
    annual_leave_quota = Column(Integer, default=12, server_default="12", nullable=False)
    hourly_cost_rate = Column(Numeric(12, 2), default=0.00, server_default="0.00", nullable=False)
    failed_login_attempts = Column(Integer, default=0, nullable=False)
    locked_until = Column(DateTime, nullable=True)
    token_version = Column(Integer, default=1, nullable=False)
    must_change_password = Column(Boolean, default=False, server_default="0", nullable=False)
    created_at = Column(DateTime, default=get_now_wib_naive)

    role = relationship("Role", back_populates="users")
    store = relationship("WarehouseStore", back_populates="users")
    shifts = relationship("ShiftLog", back_populates="user", foreign_keys="[ShiftLog.user_id]")
    transactions = relationship("Transaction", back_populates="user")

    @classmethod
    def generate_next_nik(cls, db_session, join_date: Optional[Union[datetime, date]] = None) -> int:
        """
        Menghasilkan NIK numerik unik berikutnya dengan format YYYYMM + 4 digit urutan:
        Contoh: tahun 2026 bulan 11 urutan 1 -> 2026110001, urutan 2 -> 2026110002.
        Bersifat auto-increment per bulan berjalan.
        """
        from sqlalchemy import func
        from app.utils.timezone import now_wib

        dt = join_date or now_wib()
        prefix_val = int(dt.strftime("%Y%m")) * 10000  # Misal: 2026110000
        min_val = prefix_val + 1                      # 2026110001
        max_val = prefix_val + 9999                   # 2026119999

        current_max = db_session.query(func.max(cls.nik)).filter(
            cls.nik >= min_val,
            cls.nik <= max_val
        ).scalar()

        if current_max and current_max >= min_val:
            return int(current_max) + 1
        return min_val

    @property
    def display_nik(self) -> str:
        """Mengembalikan NIK resmi numerik karyawan (misal 2026110001), tanpa mengambil username."""
        return str(self.nik) if self.nik is not None else "-"

    @property
    def store_id(self) -> Optional[int]:
        """Alias kompatibilitas untuk warehouse_store_id."""
        return self.warehouse_store_id

    @store_id.setter
    def store_id(self, val: Optional[int]) -> None:
        self.warehouse_store_id = val

class RackShelf(Base):
    __tablename__ = "racks_shelves"
    __table_args__ = (
        UniqueConstraint("warehouse_store_id", "code", name="uq_store_rack_code"),
    )
    id = Column(Integer, primary_key=True, index=True)
    warehouse_store_id = Column(Integer, ForeignKey("warehouses_stores.id"), nullable=False)
    code = Column(String(30), nullable=False) # Misal: RAK-A1, RAK-SNACK-01
    name = Column(String(100), nullable=False)
    is_display_rack = Column(Boolean, default=True) # True: Rak Toko (Display), False: Gudang Belakang
    description = Column(String(255), nullable=True)

    store = relationship("WarehouseStore", back_populates="racks")
    stocks = relationship("ProductStock", back_populates="rack")
    products = relationship("Product", back_populates="rack")

class Category(Base):
    __tablename__ = "categories"
    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(100), unique=True, nullable=False)
    description = Column(String(255), nullable=True)
    is_active = Column(Boolean, default=True)
    # ⚡ PPN-001: Default status kena PPN untuk produk baru pada kategori ini.
    # Alat utama penandaan massal: tandai kategori sekali, bukan ribuan produk.
    default_is_taxable = Column(Boolean, default=True, server_default="1", nullable=False)

    products = relationship("Product", back_populates="category")

class CategoryAuditLog(Base):
    __tablename__ = "category_audit_logs"
    id = Column(Integer, primary_key=True, index=True)
    category_id = Column(Integer, ForeignKey("categories.id"), nullable=True, index=True)
    action = Column(String(50), nullable=False)  # CREATE, UPDATE, DEACTIVATE, REACTIVATE, BULK_SET_TAXABLE
    field_name = Column(String(50), nullable=True)  # name, is_active, default_is_taxable
    old_value = Column(String(255), nullable=True)
    new_value = Column(String(255), nullable=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime, default=get_now_wib_naive)

    category = relationship("Category")
    user = relationship("User")

class Unit(Base):
    __tablename__ = "units"
    id = Column(Integer, primary_key=True, index=True)
    code = Column(String(30), unique=True, nullable=False, index=True)  # Kode unik satuan: PCS, BKS, KG, LSN, dll.
    name = Column(String(100), nullable=False)                         # Nama lengkap: Pieces, Bungkus, Kilogram, dll.
    symbol = Column(String(20), nullable=True)                         # Simbol: pcs, bks, kg, dll.
    description = Column(String(255), nullable=True)
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=get_now_wib_naive)

    products = relationship("Product", back_populates="unit_rel")

class Product(Base):
    __tablename__ = "products"
    id = Column(Integer, primary_key=True, index=True)
    category_id = Column(Integer, ForeignKey("categories.id"), nullable=True)
    unit_id = Column(Integer, ForeignKey("units.id"), nullable=True)
    rack_id = Column(Integer, ForeignKey("racks_shelves.id"), nullable=True)
    supplier_id = Column(Integer, ForeignKey("suppliers.id"), nullable=True)
    code = Column(String(50), unique=True, nullable=True, index=True) # Kode Produk 8 Digit Unik (00000001 - 99999999)
    sku = Column(String(50), unique=True, nullable=False, index=True)  # SKU / Alias Kode Produk
    barcode = Column(String(50), unique=True, nullable=False, index=True)
    name = Column(String(150), nullable=False, index=True)
    description = Column(Text, nullable=True)
    buy_price = Column(Numeric(15, 2), default=0.00)  # HPP, EKSKLUSIF PPN masukan
    sell_price = Column(Numeric(15, 2), default=0.00) # Harga jual, EKSKLUSIF PPN keluaran (DPP per unit)
    # ⚡ PPN-001: Penanda kena PPN per produk. Hanya berlaku saat PPN diaktifkan
    # (settings.PPN_RATE > 0). Default True agar migrasi menandai seluruh katalog.
    is_taxable = Column(Boolean, default=True, server_default="1", nullable=False)
    # ⚡ GROSIR-001: Harga Grosir Bertingkat Khusus Member Tier (Silver, Gold, Platinum)
    tier_silver_min_qty = Column(Integer, default=0, server_default="0", nullable=False)
    tier_silver_price = Column(Numeric(15, 2), default=0.00, server_default="0.00", nullable=False)
    tier_gold_min_qty = Column(Integer, default=0, server_default="0", nullable=False)
    tier_gold_price = Column(Numeric(15, 2), default=0.00, server_default="0.00", nullable=False)
    tier_platinum_min_qty = Column(Integer, default=0, server_default="0", nullable=False)
    tier_platinum_price = Column(Numeric(15, 2), default=0.00, server_default="0.00", nullable=False)
    unit = Column(String(20), default="PCS")
    min_warehouse_stock = Column(Integer, default=10)
    min_display_stock = Column(Integer, default=5)
    max_warehouse_stock = Column(Integer, default=100)
    max_display_stock = Column(Integer, default=50)
    order_fraction = Column(Integer, default=1)  # Kelipatan pemesanan / fraction karton/dus dari supplier (misal 1, 10, 24, 40)
    min_order_qty = Column(Integer, default=1)   # Batas minimal order / MOQ (Minimum Order Quantity)
    lead_time_days = Column(Integer, nullable=True, default=None)  # NULL = ikuti Supplier.lead_time_days
    safety_stock_days = Column(Integer, default=3)  # Hari cadangan buffer stok pengaman (Safety Stock)
    target_coverage_days = Column(Integer, default=14)  # Target hari kecukupan stok toko untuk barang ini
    image_url = Column(String(255), nullable=True)
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=get_now_wib_naive)
    updated_at = Column(DateTime, default=get_now_wib_naive, onupdate=get_now_wib_naive)

    @classmethod
    def generate_next_code(cls, db_session) -> str:
        """
        Menghasilkan Kode Produk unik 8 digit berikutnya (00000001 s.d 99999999).
        ⚡ OPTIMASI 100K+ SKU (O(1) Memory): Tidak lagi memuat seluruh `cls.code` (.all())
        ke memori RAM, melainkan hanya memeriksa kandidat kode tertinggi di database.
        """
        from sqlalchemy import func
        max_id = db_session.query(func.max(cls.id)).scalar() or 0
        highest = int(max_id)

        top_codes = (
            db_session.query(cls.code)
            .filter(cls.code.isnot(None), func.length(cls.code) <= 8)
            .order_by(func.length(cls.code).desc(), cls.code.desc())
            .limit(250)
            .all()
        )
        for (c,) in top_codes:
            if c and str(c).strip().isdigit():
                val = int(str(c).strip())
                if val < 90000000 and val > highest:
                    highest = val
        next_val = highest + 1
        candidate = f"{next_val:08d}"
        while db_session.query(cls.id).filter(cls.code == candidate).first():
            next_val += 1
            candidate = f"{next_val:08d}"
        return candidate

    @property
    def max_stock(self) -> int:
        return int((self.max_warehouse_stock or 0) + (self.max_display_stock or 0))

    @property
    def margin_amount(self) -> float:
        return round(float(self.sell_price or 0.0) - float(self.buy_price or 0.0), 2)

    @property
    def margin_percentage(self) -> float:
        buy_p = float(self.buy_price or 0.0)
        if buy_p > 0:
            return round(((float(self.sell_price or 0.0) - buy_p) / buy_p) * 100.0, 2)
        return 0.0

    category = relationship("Category", back_populates="products")
    unit_rel = relationship("Unit", back_populates="products")
    supplier = relationship("Supplier", back_populates="products")
    rack = relationship("RackShelf", back_populates="products")
    stocks = relationship("ProductStock", back_populates="product", cascade="all, delete-orphan")
    price_tags = relationship("PriceTagQueue", back_populates="product")
    transaction_details = relationship("TransactionDetail", back_populates="product")

@event.listens_for(Product, "before_insert")
def _auto_set_product_code(mapper, connection, target):
    if not target.code or not str(target.code).strip():
        target.code = target.sku or (f"{target.id:08d}" if target.id else "00000001")


class ProductPriceHistory(Base):
    __tablename__ = "product_price_histories"
    id = Column(Integer, primary_key=True, index=True)
    product_id = Column(Integer, ForeignKey("products.id"), nullable=False, index=True)
    old_buy_price = Column(Numeric(15, 2), default=0.00)
    new_buy_price = Column(Numeric(15, 2), default=0.00)
    old_sell_price = Column(Numeric(15, 2), default=0.00)
    new_sell_price = Column(Numeric(15, 2), default=0.00)
    reason = Column(String(255), nullable=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime, default=get_now_wib_naive)

    product = relationship("Product")
    user = relationship("User")


class Promotion(Base):
    __tablename__ = "promotions"
    id = Column(Integer, primary_key=True, index=True)
    code = Column(String(50), unique=True, nullable=False, index=True)
    name = Column(String(150), nullable=False)
    promo_type = Column(SQLEnum(PromotionTypeEnum), default=PromotionTypeEnum.DIRECT_DISCOUNT)
    product_id = Column(Integer, ForeignKey("products.id"), nullable=True) # None = Diskon Seluruh Item / Kategori
    category_id = Column(Integer, ForeignKey("categories.id"), nullable=True) # Promo per Kategori
    reward_product_id = Column(Integer, ForeignKey("products.id"), nullable=True) # Hadiah Item Gratis (BUY_X_GET_Y)
    reward_qty = Column(Numeric(12, 3), default=1.000) # Qty Hadiah
    discount_percent = Column(Numeric(5, 2), default=0.00) # misal 10%
    discount_amount = Column(Numeric(15, 2), default=0.00) # misal Rp 2.000
    min_purchase_qty = Column(Numeric(12, 3), default=1.000)
    min_purchase_amount = Column(Numeric(15, 2), default=0.00)
    is_stackable = Column(Boolean, default=False) # True = Bisa digabung diskon member tier, False = Best Value Only
    floor_price_protection = Column(Boolean, default=True) # True = Harga promo tidak boleh di bawah HPP modal
    target_tier = Column(String(30), default="ALL") # Target Member: ALL, REGULAR, SILVER, GOLD, PLATINUM
    auto_price_tag = Column(Boolean, default=True) # Otomatis masukkan ke antrean cetak price tag
    start_date = Column(Date, nullable=True)
    end_date = Column(Date, nullable=True)
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=get_now_wib_naive)
    updated_at = Column(DateTime, default=get_now_wib_naive, onupdate=get_now_wib_naive)

    product = relationship("Product", foreign_keys=[product_id])
    category = relationship("Category", foreign_keys=[category_id])
    reward_product = relationship("Product", foreign_keys=[reward_product_id])

class Customer(Base):
    __tablename__ = "customers"
    id = Column(Integer, primary_key=True, index=True)
    code = Column(String(50), unique=True, nullable=False, index=True) # CUST-0001 / MBR-0001
    name = Column(String(100), nullable=False, index=True)
    phone = Column(String(30), unique=True, nullable=False, index=True) # Unique phone / WhatsApp
    email = Column(String(100), nullable=True)
    id_card_number = Column(String(30), nullable=True, index=True) # NIK / KTP
    gender = Column(String(10), default="L") # L = Laki-laki, P = Perempuan
    birth_date = Column(Date, nullable=True)
    address = Column(Text, nullable=True)
    city = Column(String(50), nullable=True)
    
    tier = Column(SQLEnum(CustomerTierEnum), default=CustomerTierEnum.REGULAR)
    discount_percent = Column(Numeric(5, 2), default=0.00) # Diskon khusus member (misal 2.0%)
    spend_per_point = Column(Numeric(15, 2), default=1000.00) # Nominal kelipatan belanja per 1 poin loyalty
    payment_terms_days = Column(Integer, default=14) # Default termin kredit pelanggan (14 hari)

    
    # Loyalty & Achievements
    points_balance = Column(Integer, default=0) # Saldo poin saat ini
    lifetime_points = Column(Integer, default=0) # Total poin yang pernah didapatkan
    total_spent = Column(Numeric(15, 2), default=0.00) # Total akumulasi nilai belanja
    total_transactions = Column(Integer, default=0) # Total frekuensi transaksi belanja
    last_transaction_date = Column(DateTime, nullable=True) # Tanggal terakhir belanja
    join_date = Column(Date, default=get_today_wib)
    
    notes = Column(Text, nullable=True)
    is_active = Column(Boolean, default=True)
    is_synced = Column(Boolean, default=True, index=True)
    created_at = Column(DateTime, default=get_now_wib_naive)
    updated_at = Column(DateTime, default=get_now_wib_naive, onupdate=get_now_wib_naive)

    transactions = relationship("Transaction", back_populates="customer")


class CustomerPointMutation(Base):
    __tablename__ = "customer_point_mutations"
    id = Column(Integer, primary_key=True, index=True)
    customer_id = Column(Integer, ForeignKey("customers.id"), nullable=False, index=True)
    mutation_type = Column(String(30), default="ADJUST", nullable=False)
    transaction_id = Column(Integer, ForeignKey("transactions.id"), nullable=True, index=True)
    points_delta = Column(Integer, nullable=False)
    balance_after = Column(Integer, nullable=False)
    reason = Column(String(255), nullable=False)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime, default=get_now_wib_naive)

    transaction = relationship("Transaction")

    customer = relationship("Customer")
    user = relationship("User")


class CustomerAuditLog(Base):
    __tablename__ = "customer_audit_logs"
    id = Column(Integer, primary_key=True, index=True)
    customer_id = Column(Integer, ForeignKey("customers.id"), nullable=False, index=True)
    action = Column(String(50), nullable=False) # CREATE, UPDATE_PROFILE, CHANGE_TIER, CHANGE_DISCOUNT, DEACTIVATE
    field_name = Column(String(50), nullable=True) # tier, discount_percent, id_card_number, is_active
    old_value = Column(String(255), nullable=True)
    new_value = Column(String(255), nullable=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime, default=get_now_wib_naive)

    customer = relationship("Customer")
    user = relationship("User")



# -----------------------------------------------------------------------------
# INVENTORY & MOVEMENT MODELS
# -----------------------------------------------------------------------------
class ProductStock(Base):
    __tablename__ = "product_stocks"
    id = Column(Integer, primary_key=True, index=True)
    product_id = Column(Integer, ForeignKey("products.id"), nullable=False, index=True)
    warehouse_store_id = Column(Integer, ForeignKey("warehouses_stores.id"), nullable=False)
    rack_shelf_id = Column(Integer, ForeignKey("racks_shelves.id"), nullable=True, index=True) # None = Stok Umum Gudang
    stock_qty = Column(Numeric(12, 3), default=0.000, nullable=False)
    updated_at = Column(DateTime, default=get_now_wib_naive, onupdate=get_now_wib_naive)

    __table_args__ = (
        UniqueConstraint("warehouse_store_id", "product_id", "rack_shelf_id", name="uq_store_product_rack"),
    )

    product = relationship("Product", back_populates="stocks")
    store = relationship("WarehouseStore", back_populates="stocks")
    rack = relationship("RackShelf", back_populates="stocks")

# -----------------------------------------------------------------------------
# ⚡ HPP-001 (Milestone 1): MOVING AVERAGE COSTING (HPP & VALUASI PERSEDIAAN)
# -----------------------------------------------------------------------------
class ProductAvgCost(Base):
    __tablename__ = "product_avg_costs"

    id = Column(Integer, primary_key=True, index=True)
    store_id = Column(Integer, ForeignKey("warehouses_stores.id", ondelete="CASCADE"), nullable=False)
    product_id = Column(Integer, ForeignKey("products.id", ondelete="CASCADE"), nullable=False, index=True)
    qty_on_hand = Column(Numeric(12, 3), default=0.000, nullable=False)
    avg_cost = Column(Numeric(15, 4), default=0.0000, server_default="0.0000", nullable=False)
    total_value = Column(Numeric(15, 2), default=0.00, server_default="0.00", nullable=False)
    updated_at = Column(DateTime, default=get_now_wib_naive, onupdate=get_now_wib_naive)

    store = relationship("WarehouseStore")
    product = relationship("Product")

    __table_args__ = (
        UniqueConstraint("store_id", "product_id", name="uq_pac_store_product"),
    )

class StockMovement(Base):
    __tablename__ = "stock_movements"
    id = Column(Integer, primary_key=True, index=True)
    movement_no = Column(String(50), unique=True, nullable=False)
    product_id = Column(Integer, ForeignKey("products.id"), nullable=False)
    from_store_id = Column(Integer, ForeignKey("warehouses_stores.id"), nullable=True)
    from_rack_id = Column(Integer, ForeignKey("racks_shelves.id"), nullable=True)
    to_store_id = Column(Integer, ForeignKey("warehouses_stores.id"), nullable=True)
    to_rack_id = Column(Integer, ForeignKey("racks_shelves.id"), nullable=True)
    qty = Column(Numeric(12, 3), nullable=False)
    # ⚡ HPP-001: Biaya per unit mutasi stok untuk audit trail & valuasi historis
    unit_cost = Column(Numeric(15, 4), default=0.0000, server_default="0.0000", nullable=False)
    movement_type = Column(SQLEnum(MovementTypeEnum), nullable=False)
    reference_no = Column(String(100), nullable=True)
    notes = Column(Text, nullable=True)
    created_by = Column(Integer, ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime, default=get_now_wib_naive)

    __table_args__ = (
        Index("idx_mov_prod_created", "product_id", "created_at"),
        Index("idx_mov_from_store_created", "from_store_id", "created_at"),
        Index("idx_mov_to_store_created", "to_store_id", "created_at"),
        Index("idx_mov_ref_type", "reference_no", "movement_type"),
    )

    product = relationship("Product")
    user = relationship("User")

class DailyStockBalance(Base):
    __tablename__ = "daily_stock_balances"
    id = Column(Integer, primary_key=True, index=True)
    store_id = Column(Integer, ForeignKey("warehouses_stores.id"), nullable=False)
    product_id = Column(Integer, ForeignKey("products.id"), nullable=False, index=True)
    balance_date = Column(Date, nullable=False, index=True)
    
    # 1. Saldo Awal
    opening_qty = Column(Numeric(12, 3), default=0.000, nullable=False)

    # 2. Mutasi Masuk (+) Terperinci
    purchase_qty = Column(Numeric(12, 3), default=0.000, nullable=False)        # Penerimaan BPB dari Supplier
    sales_return_qty = Column(Numeric(12, 3), default=0.000, nullable=False)    # Retur Penjualan Konsumen
    opname_surplus_qty = Column(Numeric(12, 3), default=0.000, nullable=False)  # Selisih Lebih Hasil Stock Opname (KKSO)
    transfer_in_qty = Column(Numeric(12, 3), default=0.000, nullable=False)     # Mutasi Masuk Antar Cabang / Rak
    other_in_qty = Column(Numeric(12, 3), default=0.000, nullable=False)        # Mutasi Masuk Lain-lain
    total_in_qty = Column(Numeric(12, 3), default=0.000, nullable=False)        # Total Seluruh Barang Masuk

    # 3. Mutasi Keluar (-) Terperinci
    sales_qty = Column(Numeric(12, 3), default=0.000, nullable=False)           # Penjualan Kasir POS
    purchase_return_qty = Column(Numeric(12, 3), default=0.000, nullable=False) # Retur Pembelian ke Supplier
    damage_loss_qty = Column(Numeric(12, 3), default=0.000, nullable=False)     # Pemusnahan Barang Rusak / Kadaluarsa
    opname_deficit_qty = Column(Numeric(12, 3), default=0.000, nullable=False)  # Selisih Kurang Hasil Stock Opname (KKSO)
    transfer_out_qty = Column(Numeric(12, 3), default=0.000, nullable=False)    # Mutasi Keluar Antar Cabang / Rak
    other_out_qty = Column(Numeric(12, 3), default=0.000, nullable=False)       # Mutasi Keluar Lain-lain
    total_out_qty = Column(Numeric(12, 3), default=0.000, nullable=False)       # Total Seluruh Barang Keluar

    # 4. Saldo Akhir & Valuasi Aset
    closing_qty = Column(Numeric(12, 3), default=0.000, nullable=False)         # Saldo Fisik Akhir (Opening + Total In - Total Out)
    buy_price = Column(Numeric(15, 2), default=0.00, nullable=False)
    total_cost_value = Column(Numeric(15, 2), default=0.00, nullable=False)

    created_at = Column(DateTime, default=get_now_wib_naive)
    updated_at = Column(DateTime, default=get_now_wib_naive, onupdate=get_now_wib_naive)

    __table_args__ = (
        UniqueConstraint("store_id", "product_id", "balance_date", name="uq_store_prod_daily_balance"),
        Index("idx_daily_balance_store_date", "store_id", "balance_date"),
    )

    store = relationship("WarehouseStore")
    product = relationship("Product")

class MonthlyStockBalance(Base):
    __tablename__ = "monthly_stock_balances"
    id = Column(Integer, primary_key=True, index=True)
    store_id = Column(Integer, ForeignKey("warehouses_stores.id"), nullable=False)
    product_id = Column(Integer, ForeignKey("products.id"), nullable=False, index=True)
    period_year = Column(Integer, nullable=False)
    period_month = Column(Integer, nullable=False)

    # 1. Saldo Awal Bulan
    opening_qty = Column(Numeric(12, 3), default=0.000, nullable=False)

    # 2. Akumulasi Mutasi Masuk (+) Terperinci
    purchase_qty = Column(Numeric(12, 3), default=0.000, nullable=False)        # Akumulasi Penerimaan BPB
    sales_return_qty = Column(Numeric(12, 3), default=0.000, nullable=False)    # Akumulasi Retur Penjualan
    opname_surplus_qty = Column(Numeric(12, 3), default=0.000, nullable=False)  # Akumulasi Selisih Lebih Opname
    transfer_in_qty = Column(Numeric(12, 3), default=0.000, nullable=False)     # Akumulasi Mutasi Masuk
    other_in_qty = Column(Numeric(12, 3), default=0.000, nullable=False)        # Akumulasi Masuk Lain-lain
    total_in_qty = Column(Numeric(12, 3), default=0.000, nullable=False)        # Total Barang Masuk Bulanan

    # 3. Akumulasi Mutasi Keluar (-) Terperinci
    sales_qty = Column(Numeric(12, 3), default=0.000, nullable=False)           # Akumulasi Penjualan Kasir POS
    purchase_return_qty = Column(Numeric(12, 3), default=0.000, nullable=False) # Akumulasi Retur Beli ke Supplier
    damage_loss_qty = Column(Numeric(12, 3), default=0.000, nullable=False)     # Akumulasi Barang Rusak / Expired
    opname_deficit_qty = Column(Numeric(12, 3), default=0.000, nullable=False)  # Akumulasi Selisih Kurang Opname
    transfer_out_qty = Column(Numeric(12, 3), default=0.000, nullable=False)    # Akumulasi Mutasi Keluar
    other_out_qty = Column(Numeric(12, 3), default=0.000, nullable=False)       # Akumulasi Keluar Lain-lain
    total_out_qty = Column(Numeric(12, 3), default=0.000, nullable=False)       # Total Barang Keluar Bulanan

    # 4. Saldo Akhir Bulan & Valuasi
    closing_qty = Column(Numeric(12, 3), default=0.000, nullable=False)
    buy_price = Column(Numeric(15, 2), default=0.00, nullable=False)
    total_cost_value = Column(Numeric(15, 2), default=0.00, nullable=False)

    is_locked = Column(Boolean, default=False, nullable=False)
    closed_at = Column(DateTime, default=get_now_wib_naive)
    closed_by = Column(Integer, ForeignKey("users.id"), nullable=True)

    __table_args__ = (
        UniqueConstraint("store_id", "product_id", "period_year", "period_month", name="uq_store_prod_monthly_balance"),
        Index("idx_monthly_balance_store_period", "store_id", "period_year", "period_month"),
    )

    store = relationship("WarehouseStore")
    product = relationship("Product")
    user = relationship("User")

class PriceTagQueue(Base):
    __tablename__ = "price_tag_queues"
    id = Column(Integer, primary_key=True, index=True)
    store_id = Column(Integer, ForeignKey("warehouses_stores.id"), nullable=True, index=True)
    product_id = Column(Integer, ForeignKey("products.id"), nullable=False)
    old_price = Column(Numeric(15, 2), default=0.00)
    new_price = Column(Numeric(15, 2), default=0.00)
    status = Column(SQLEnum(PriceTagStatusEnum), default=PriceTagStatusEnum.PENDING)
    created_at = Column(DateTime, default=get_now_wib_naive)
    printed_at = Column(DateTime, nullable=True)
    created_by = Column(Integer, ForeignKey("users.id"), nullable=True)

    product = relationship("Product", back_populates="price_tags")
    store = relationship("WarehouseStore")

class StockOpnameSession(Base):
    __tablename__ = "stock_opname_sessions"
    id = Column(Integer, primary_key=True, index=True)
    opname_no = Column(String(50), unique=True, nullable=False, index=True)
    store_id = Column(Integer, ForeignKey("warehouses_stores.id"), nullable=False, index=True)
    opname_type = Column(SQLEnum(OpnameTypeEnum), nullable=False, default=OpnameTypeEnum.FULL_STORE)
    target_rack_id = Column(Integer, ForeignKey("racks_shelves.id"), nullable=True, index=True)
    target_category_id = Column(Integer, ForeignKey("categories.id"), nullable=True, index=True)
    status = Column(SQLEnum(OpnameStatusEnum), nullable=False, default=OpnameStatusEnum.IN_PROGRESS, index=True)
    warehouse_count_status = Column(String(20), default="IN_PROGRESS", nullable=False)
    display_count_status = Column(String(20), default="NOT_STARTED", nullable=False)
    warehouse_completed_at = Column(DateTime, nullable=True)
    warehouse_completed_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    display_completed_at = Column(DateTime, nullable=True)
    display_completed_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    start_time = Column(DateTime, default=get_now_wib_naive, nullable=False)
    end_time = Column(DateTime, nullable=True)
    notes = Column(Text, nullable=True)
    created_by = Column(Integer, ForeignKey("users.id"), nullable=False)
    finalized_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    session_token = Column(String(64), nullable=True, index=True)
    created_at = Column(DateTime, default=get_now_wib_naive)
    updated_at = Column(DateTime, default=get_now_wib_naive, onupdate=get_now_wib_naive)

    store = relationship("WarehouseStore")
    rack = relationship("RackShelf")
    category = relationship("Category")
    creator = relationship("User", foreign_keys=[created_by])
    finalizer = relationship("User", foreign_keys=[finalized_by])
    items = relationship("StockOpnameItem", back_populates="session", cascade="all, delete-orphan")
    revisions = relationship("StockOpnameRevision", back_populates="session", cascade="all, delete-orphan")

class StockOpnameItem(Base):
    __tablename__ = "stock_opname_items"
    __table_args__ = (
        UniqueConstraint("session_id", "product_id", name="uq_opname_session_product"),
    )
    id = Column(Integer, primary_key=True, index=True)
    session_id = Column(Integer, ForeignKey("stock_opname_sessions.id"), nullable=False)
    product_id = Column(Integer, ForeignKey("products.id"), nullable=False, index=True)
    captured_system_stock = Column(Numeric(12, 3), default=0.000, nullable=False)
    
    # Hitungan fisik awal (Tahap 1)
    initial_physical_qty_display = Column(Numeric(12, 3), default=0.000, nullable=False)
    initial_physical_qty_warehouse = Column(Numeric(12, 3), default=0.000, nullable=False)
    initial_total_physical_qty = Column(Numeric(12, 3), default=0.000, nullable=False)
    
    # Hitungan fisik aktif / hasil revisi (Tahap 2)
    physical_qty_display = Column(Numeric(12, 3), default=0.000, nullable=False)
    physical_qty_warehouse = Column(Numeric(12, 3), default=0.000, nullable=False)
    total_physical_qty = Column(Numeric(12, 3), default=0.000, nullable=False)
    
    sales_out_qty = Column(Numeric(12, 3), default=0.000, nullable=False)
    received_in_qty = Column(Numeric(12, 3), default=0.000, nullable=False)
    adjusted_system_stock = Column(Numeric(12, 3), default=0.000, nullable=False)
    difference_qty = Column(Numeric(12, 3), default=0.000, nullable=False)
    buy_price = Column(Numeric(15, 2), default=0.00, nullable=False)
    difference_amount = Column(Numeric(15, 2), default=0.00, nullable=False)
    is_counted = Column(Boolean, default=False, nullable=False)
    is_warehouse_counted = Column(Boolean, default=False, nullable=False)
    is_display_counted = Column(Boolean, default=False, nullable=False)
    is_revised = Column(Boolean, default=False, nullable=False)
    counted_at = Column(DateTime, nullable=True)
    counted_device = Column(String(30), nullable=True)
    counted_by = Column(String(100), nullable=True)
    wh_counted_device = Column(String(30), nullable=True)
    wh_counted_by = Column(String(100), nullable=True)
    disp_counted_device = Column(String(30), nullable=True)
    disp_counted_by = Column(String(100), nullable=True)
    notes = Column(String(255), nullable=True)

    session = relationship("StockOpnameSession", back_populates="items")
    product = relationship("Product")
    revisions = relationship("StockOpnameRevision", back_populates="item", cascade="all, delete-orphan")

class StockOpnameRevision(Base):
    __tablename__ = "stock_opname_revisions"
    id = Column(Integer, primary_key=True, index=True)
    session_id = Column(Integer, ForeignKey("stock_opname_sessions.id"), nullable=False, index=True)
    item_id = Column(Integer, ForeignKey("stock_opname_items.id"), nullable=False, index=True)
    product_id = Column(Integer, ForeignKey("products.id"), nullable=False, index=True)
    
    # Baseline hitungan awal sebelum revisi (untuk audit ketelitian user)
    initial_display_qty = Column(Numeric(12, 3), default=0.000, nullable=False)
    initial_warehouse_qty = Column(Numeric(12, 3), default=0.000, nullable=False)
    initial_total_qty = Column(Numeric(12, 3), default=0.000, nullable=False)
    initial_variance_qty = Column(Numeric(12, 3), default=0.000, nullable=False)
    initial_variance_amount = Column(Numeric(15, 2), default=0.00, nullable=False)
    
    # Hasil hitung ulang / koreksi revisi
    revised_display_qty = Column(Numeric(12, 3), default=0.000, nullable=False)
    revised_warehouse_qty = Column(Numeric(12, 3), default=0.000, nullable=False)
    revised_total_qty = Column(Numeric(12, 3), default=0.000, nullable=False)
    revised_variance_qty = Column(Numeric(12, 3), default=0.000, nullable=False)
    revised_variance_amount = Column(Numeric(15, 2), default=0.00, nullable=False)
    
    revision_reason = Column(String(255), nullable=False)
    revised_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime, default=get_now_wib_naive)

    session = relationship("StockOpnameSession", back_populates="revisions")
    item = relationship("StockOpnameItem", back_populates="revisions")
    product = relationship("Product")
    reviser = relationship("User", foreign_keys=[revised_by])

# -----------------------------------------------------------------------------
# SHIFT & CASHIER FINANCIAL MODELS
# -----------------------------------------------------------------------------
class ShiftLog(Base):
    __tablename__ = "shift_logs"
    id = Column(Integer, primary_key=True, index=True)
    shift_number = Column(String(20), nullable=False) # Shift 1, Shift 2, dll
    register_no = Column(String(20), default="POS-01") # Station kasir
    store_id = Column(Integer, ForeignKey("warehouses_stores.id"), nullable=False)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    start_time = Column(DateTime, default=get_now_wib_naive)
    end_time = Column(DateTime, nullable=True)
    initial_cash_float = Column(Numeric(15, 2), default=0.00)
    expected_cash_end = Column(Numeric(15, 2), default=0.00)
    actual_cash_counted = Column(Numeric(15, 2), default=0.00)
    discrepancy_amount = Column(Numeric(15, 2), default=0.00)
    discrepancy_note = Column(Text, nullable=True)
    total_cash_sales = Column(Numeric(15, 2), default=0.00)
    total_qris_sales = Column(Numeric(15, 2), default=0.00)
    total_debit_sales = Column(Numeric(15, 2), default=0.00)
    total_credit_sales = Column(Numeric(15, 2), default=0.00)
    total_point_sales = Column(Numeric(15, 2), default=0.00)
    status = Column(SQLEnum(ShiftStatusEnum), default=ShiftStatusEnum.OPEN)
    is_synced = Column(Boolean, default=True, index=True)
    # ⚡ SHIFT-RECON: Pelacakan shift yang ditutup otomatis oleh sistem lintas hari
    is_auto_closed = Column(Boolean, default=False, server_default="0", nullable=False, index=True)
    is_reconciled = Column(Boolean, default=False, server_default="0", nullable=False, index=True)
    reconciled_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    reconciled_at = Column(DateTime, nullable=True)
    reconciliation_note = Column(Text, nullable=True)

    __table_args__ = (
        Index("idx_shift_user_status", "user_id", "status"),
        Index("idx_shift_store_status_date", "store_id", "status", "start_time"),
        Index("idx_shift_store_start", "store_id", "start_time"),
        Index("idx_shift_auto_closed_reconciled", "is_auto_closed", "is_reconciled"),
    )

    store = relationship("WarehouseStore", back_populates="shifts")
    user = relationship("User", back_populates="shifts", foreign_keys=[user_id])
    reconciler = relationship("User", foreign_keys=[reconciled_by])
    cash_movements = relationship("CashMovement", back_populates="shift")
    transactions = relationship("Transaction", back_populates="shift")

class CashMovement(Base):
    __tablename__ = "cash_movements"
    id = Column(Integer, primary_key=True, index=True)
    shift_id = Column(Integer, ForeignKey("shift_logs.id"), nullable=False)
    movement_type = Column(SQLEnum(CashMovementEnum), nullable=False)
    amount = Column(Numeric(15, 2), nullable=False)
    category = Column(String(100), nullable=True) # Listrik & Air, Internet, ATK, Sewa Teras, Jual Kardus, dll
    voucher_no = Column(String(50), unique=True, nullable=True, index=True) # KK-YYYYMMDD-STORE-XXXX-MS-SALT
    person_in_charge = Column(String(100), nullable=True) # Penerima / Penyetor Uang Kas
    notes = Column(Text, nullable=True)
    is_synced = Column(Boolean, default=True, index=True)
    created_at = Column(DateTime, default=get_now_wib_naive)
    created_by = Column(Integer, ForeignKey("users.id"), nullable=False)

    __table_args__ = (
        Index("idx_cash_mov_shift_id", "shift_id"),
    )

    shift = relationship("ShiftLog", back_populates="cash_movements")
    user = relationship("User")

# -----------------------------------------------------------------------------
# TRANSACTION & CHECKOUT MODELS
# -----------------------------------------------------------------------------
class Transaction(Base):
    __tablename__ = "transactions"
    id = Column(Integer, primary_key=True, index=True)
    transaction_no = Column(String(50), unique=True, nullable=False, index=True)
    idempotency_key = Column(String(36), unique=True, nullable=True, index=True)
    shift_id = Column(Integer, ForeignKey("shift_logs.id"), nullable=False)
    daily_closing_id = Column(Integer, ForeignKey("daily_closings.id"), nullable=True)
    store_id = Column(Integer, ForeignKey("warehouses_stores.id"), nullable=False)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    customer_id = Column(Integer, ForeignKey("customers.id"), nullable=True, index=True)
    customer_name = Column(String(100), default="Umum")

    subtotal = Column(Numeric(15, 2), nullable=False)
    discount_promo = Column(Numeric(15, 2), default=0.00)
    tax = Column(Numeric(15, 2), default=0.00)
    # ⚡ PPN-001: Dasar Pengenaan Pajak tingkat nota. Dengan harga eksklusif:
    # grand_total = subtotal - discount_promo + tax
    dpp = Column(Numeric(15, 2), default=0.00, server_default="0.00", nullable=False)
    grand_total = Column(Numeric(15, 2), nullable=False)
    payment_method = Column(SQLEnum(PaymentMethodEnum), nullable=False)
    pay_amount = Column(Numeric(15, 2), nullable=False)
    change_amount = Column(Numeric(15, 2), default=0.00)
    points_earned = Column(Integer, default=0)
    points_redeemed = Column(Integer, default=0)
    status = Column(String(20), default="COMPLETED") # COMPLETED, REFUNDED, VOID
    reference_no = Column(String(100), nullable=True) # RRN QRIS, EDC Trx ID, No Referensi Bank / VA
    is_synced = Column(Boolean, default=True, index=True)
    created_at = Column(DateTime, default=get_now_wib_naive, index=True)

    shift = relationship("ShiftLog", back_populates="transactions")
    store = relationship("WarehouseStore", back_populates="transactions")
    user = relationship("User", back_populates="transactions")
    customer = relationship("Customer", back_populates="transactions")
    daily_closing = relationship("DailyClosing", back_populates="transactions")
    details = relationship("TransactionDetail", back_populates="transaction", cascade="all, delete-orphan")
    payments = relationship("TransactionPayment", back_populates="transaction", cascade="all, delete-orphan")

    __table_args__ = (
        Index("idx_trx_store_created", "store_id", "created_at"),
        Index("idx_trx_created_id", desc("created_at"), desc("id")),
        Index("idx_trx_store_pay_created", "store_id", "payment_method", "created_at"),
        Index("idx_trx_store_eod_created", "store_id", "daily_closing_id", "created_at"),
        Index("idx_trx_shift_id", "shift_id"),
    )

class TransactionDetail(Base):
    __tablename__ = "transaction_details"
    id = Column(Integer, primary_key=True, index=True)
    transaction_id = Column(Integer, ForeignKey("transactions.id"), nullable=False)
    product_id = Column(Integer, ForeignKey("products.id"), nullable=False)
    rack_shelf_id = Column(Integer, ForeignKey("racks_shelves.id"), nullable=True)
    qty = Column(Numeric(12, 3), nullable=False)
    sell_price = Column(Numeric(15, 2), nullable=False)
    discount_amount = Column(Numeric(15, 2), default=0.00)
    subtotal = Column(Numeric(15, 2), nullable=False)
    # ⚡ PPN-001: Snapshot pajak per baris. WAJIB disimpan (bukan dibaca ulang dari
    # products.is_taxable) agar cetak ulang struk & retur historis tetap benar
    # meskipun status/tarif PPN produk berubah di kemudian hari.
    # Catatan: tax_base TIDAK selalu sama dengan subtotal — untuk baris hadiah
    # (pemberian cuma-cuma) tax_base = nilai pasar bruto sementara subtotal = 0.
    is_taxable = Column(Boolean, default=False, server_default="0", nullable=False)
    tax_rate = Column(Numeric(5, 2), default=0.00, server_default="0.00", nullable=False)
    tax_base = Column(Numeric(15, 2), default=0.00, server_default="0.00", nullable=False)
    tax_amount = Column(Numeric(15, 2), default=0.00, server_default="0.00", nullable=False)
    # ⚡ HPP-001 (Milestone 1): Snapshot harga pokok (Cost of Goods Sold) saat kejadian.
    unit_cost = Column(Numeric(15, 4), default=0.0000, server_default="0.0000", nullable=False)
    line_cost = Column(Numeric(15, 2), default=0.00, server_default="0.00", nullable=False)
    # ⚡ AUDIT-M3 / S2: Penanda eksplisit baris barang hadiah (BOGO)
    is_reward = Column(Boolean, default=False, server_default="0", nullable=False)
    promotion_id = Column(Integer, ForeignKey("promotions.id", ondelete="SET NULL"), nullable=True, index=True)

    transaction = relationship("Transaction", back_populates="details")
    product = relationship("Product", back_populates="transaction_details")
    rack = relationship("RackShelf")

    __table_args__ = (
        Index("idx_td_trx_prod", "transaction_id", "product_id"),
        Index("idx_td_prod_trx", "product_id", "transaction_id"),
    )


class TransactionPayment(Base):
    """
    ⚡ SPLIT-BILL-001: Rincian pembayaran multi-metode (Split Bill) per transaksi POS.
    Mendukung kombinasi Tunai (CASH), QRIS, Kartu EDC (DEBIT), dan Piutang (CREDIT) dalam satu struk.
    """
    __tablename__ = "transaction_payments"
    id = Column(Integer, primary_key=True, index=True)
    transaction_id = Column(Integer, ForeignKey("transactions.id", ondelete="CASCADE"), nullable=False, index=True)
    payment_method = Column(SQLEnum(PaymentMethodEnum), nullable=False)
    amount = Column(Numeric(15, 2), default=0.00, nullable=False)       # Porsi tagihan bersih untuk metode ini
    pay_amount = Column(Numeric(15, 2), default=0.00, nullable=False)   # Nominal uang diterima (khusus CASH bisa > amount)
    reference_no = Column(String(100), nullable=True)                   # RRN QRIS / Kode Approval EDC
    created_at = Column(DateTime, default=get_now_wib_naive)

    transaction = relationship("Transaction", back_populates="payments")

# -----------------------------------------------------------------------------
# CLOSE THE DAY / END OF DAY (Z-REPORT) MODEL
# -----------------------------------------------------------------------------
class DailyClosing(Base):
    __tablename__ = "daily_closings"
    id = Column(Integer, primary_key=True, index=True)
    closing_no = Column(String(50), unique=True, nullable=False, index=True)
    store_id = Column(Integer, ForeignKey("warehouses_stores.id"), nullable=False)
    monthly_closing_id = Column(Integer, ForeignKey("monthly_closings.id"), nullable=True)
    closing_date = Column(Date, nullable=False, index=True)
    total_shifts = Column(Integer, default=0)
    total_transactions = Column(Integer, default=0)
    grand_total_sales = Column(Numeric(15, 2), default=0.00)
    total_cash = Column(Numeric(15, 2), default=0.00)
    total_qris = Column(Numeric(15, 2), default=0.00)
    total_debit = Column(Numeric(15, 2), default=0.00)
    total_credit = Column(Numeric(15, 2), default=0.00)
    total_point = Column(Numeric(15, 2), default=0.00)
    total_cash_float = Column(Numeric(15, 2), default=0.00)
    total_other_income = Column(Numeric(15, 2), default=0.00)
    total_expenses = Column(Numeric(15, 2), default=0.00)
    total_cash_drops = Column(Numeric(15, 2), default=0.00)
    total_float_adds = Column(Numeric(15, 2), default=0.00)
    total_discrepancy = Column(Numeric(15, 2), default=0.00)
    # ⚡ PPN-001: Pemisahan pajak pada Z-Report. total_dpp bisa berbeda dari
    # total_taxable_net_sales bila ada baris hadiah (pemberian cuma-cuma).
    total_dpp = Column(Numeric(15, 2), default=0.00, server_default="0.00", nullable=False)
    total_tax = Column(Numeric(15, 2), default=0.00, server_default="0.00", nullable=False)
    total_taxable_net_sales = Column(Numeric(15, 2), default=0.00, server_default="0.00", nullable=False)
    total_non_taxable_sales = Column(Numeric(15, 2), default=0.00, server_default="0.00", nullable=False)
    closed_by = Column(Integer, ForeignKey("users.id"), nullable=False)
    status = Column(SQLEnum(ClosingStatusEnum), default=ClosingStatusEnum.CLOSED)
    notes = Column(Text, nullable=True)
    is_synced = Column(Boolean, default=True, index=True)
    created_at = Column(DateTime, default=get_now_wib_naive)

    __table_args__ = (
        UniqueConstraint("store_id", "closing_date", name="uq_store_closing_date"),
    )

    store = relationship("WarehouseStore", back_populates="daily_closings")
    user = relationship("User")
    transactions = relationship("Transaction", back_populates="daily_closing")
    monthly_closing = relationship("MonthlyClosing", back_populates="daily_closings")

# -----------------------------------------------------------------------------
# CLOSE THE MONTH / END OF MONTH (EOM REPORT) MODEL
# -----------------------------------------------------------------------------
class MonthlyClosing(Base):
    __tablename__ = "monthly_closings"
    id = Column(Integer, primary_key=True, index=True)
    closing_no = Column(String(50), unique=True, nullable=False, index=True) # Misal: EOM-1-202608
    store_id = Column(Integer, ForeignKey("warehouses_stores.id"), nullable=False)
    period_year = Column(Integer, nullable=False)
    period_month = Column(Integer, nullable=False)
    total_days_operated = Column(Integer, default=0)
    total_shifts = Column(Integer, default=0)
    total_transactions = Column(Integer, default=0)
    grand_total_sales = Column(Numeric(15, 2), default=0.00)
    total_cash = Column(Numeric(15, 2), default=0.00)
    total_qris = Column(Numeric(15, 2), default=0.00)
    total_debit = Column(Numeric(15, 2), default=0.00)
    total_credit = Column(Numeric(15, 2), default=0.00)
    total_point = Column(Numeric(15, 2), default=0.00)
    total_discrepancy = Column(Numeric(15, 2), default=0.00)
    total_inventory_items = Column(Integer, default=0)
    total_inventory_cost_value = Column(Numeric(15, 2), default=0.00)
    # ⚡ PPN-001: Konsolidasi pajak bulanan (tutup buku / EOM).
    total_dpp = Column(Numeric(15, 2), default=0.00, server_default="0.00", nullable=False)
    total_tax = Column(Numeric(15, 2), default=0.00, server_default="0.00", nullable=False)
    total_taxable_net_sales = Column(Numeric(15, 2), default=0.00, server_default="0.00", nullable=False)
    total_non_taxable_sales = Column(Numeric(15, 2), default=0.00, server_default="0.00", nullable=False)
    closed_by = Column(Integer, ForeignKey("users.id"), nullable=False)
    status = Column(SQLEnum(ClosingStatusEnum), default=ClosingStatusEnum.LOCKED)
    notes = Column(Text, nullable=True)
    created_at = Column(DateTime, default=get_now_wib_naive)

    __table_args__ = (
        UniqueConstraint("store_id", "period_year", "period_month", name="uq_store_period_monthly_closing"),
    )

    store = relationship("WarehouseStore")
    user = relationship("User")
    daily_closings = relationship("DailyClosing", back_populates="monthly_closing")

# -----------------------------------------------------------------------------
# POS REGISTER / TERMINAL HARDWARE IDENTIFIER MODEL
# -----------------------------------------------------------------------------
class POSTerminal(Base):
    __tablename__ = "pos_terminals"
    id = Column(Integer, primary_key=True, index=True)
    code = Column(String(50), unique=True, nullable=False, index=True) # Misal: POS-01, POS-02
    name = Column(String(100), nullable=False)                        # Misal: Kasir Utama Lantai 1
    store_id = Column(Integer, ForeignKey("warehouses_stores.id"), nullable=False)
    type = Column(String(50), default="KASIR_STANDALONE")              # KASIR_STANDALONE, KASIR_LAN, SUPERVISOR, BACKOFFICE
    hostname = Column(String(100), nullable=True)                     # Nama Komputer Windows
    mac_address = Column(String(50), nullable=True)                  # Hardware MAC Address
    ip_address = Column(String(50), nullable=True)                   # IP Address Lokal
    os_info = Column(String(100), nullable=True)                     # Windows 11 Pro / OS Version
    printer_name = Column(String(100), nullable=True)                # Printer Thermal Kasir
    scanner_port = Column(String(50), nullable=True)                 # USB HID / COM Port
    is_active = Column(Boolean, default=True)
    notes = Column(Text, nullable=True)
    created_at = Column(DateTime, default=get_now_wib_naive)
    updated_at = Column(DateTime, default=get_now_wib_naive, onupdate=get_now_wib_naive)

    store = relationship("WarehouseStore", back_populates="terminals")

# -----------------------------------------------------------------------------
# PROCUREMENT & SUPPLY CHAIN MODELS (PR -> PO -> BPB -> RETUR PEMBELIAN)
# -----------------------------------------------------------------------------
class PRStatusEnum(str, Enum):
    PENDING = "PENDING"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    CONVERTED_TO_PO = "CONVERTED_TO_PO"

class POStatusEnum(str, Enum):
    DRAFT = "DRAFT"
    ORDERED = "ORDERED"
    PARTIAL_RECEIVED = "PARTIAL_RECEIVED"
    RECEIVED = "RECEIVED"
    CANCELLED = "CANCELLED"

class PaymentTermEnum(str, Enum):
    CASH = "CASH"
    TEMPO = "TEMPO"

class Supplier(Base):
    __tablename__ = "suppliers"
    id = Column(Integer, primary_key=True, index=True)
    code = Column(String(30), unique=True, nullable=False, index=True) # Misal: SUP-001, SUP-INDOFOOD
    name = Column(String(150), nullable=False)
    contact_person = Column(String(100), nullable=True)
    phone = Column(String(30), nullable=True)
    email = Column(String(100), nullable=True)
    address = Column(Text, nullable=True)
    city = Column(String(100), nullable=True)
    npwp = Column(String(50), nullable=True)
    is_pkp = Column(Boolean, default=False)
    payment_terms_days = Column(Integer, default=0) # 0 = Cash/COD, 7, 14, 30, 45, 60 hari
    lead_time_days = Column(Integer, default=3) # Default hari tunggu pengiriman supplier
    bank_name = Column(String(50), nullable=True) # BCA, Mandiri, BRI, dll
    bank_account_no = Column(String(50), nullable=True)
    bank_account_name = Column(String(100), nullable=True)
    bank_account = Column(String(150), nullable=True) # Legacy combined bank string
    notes = Column(Text, nullable=True)
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=get_now_wib_naive)
    updated_at = Column(DateTime, default=get_now_wib_naive, onupdate=get_now_wib_naive)

    products = relationship("Product", back_populates="supplier")
    purchase_requests = relationship("PurchaseRequest", back_populates="supplier")
    purchase_orders = relationship("PurchaseOrder", back_populates="supplier")
    goods_receipts = relationship("GoodsReceipt", back_populates="supplier")
    purchase_returns = relationship("PurchaseReturn", back_populates="supplier")

class SupplierAuditLog(Base):
    __tablename__ = "supplier_audit_logs"
    id = Column(Integer, primary_key=True, index=True)
    supplier_id = Column(Integer, ForeignKey("suppliers.id"), nullable=False, index=True)
    action = Column(String(50), nullable=False) # CREATE, UPDATE, DEACTIVATE
    field_name = Column(String(50), nullable=True) # bank_name, bank_account_no, bank_account_name, npwp, payment_terms_days, is_active
    old_value = Column(String(255), nullable=True)
    new_value = Column(String(255), nullable=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime, default=get_now_wib_naive)

    supplier = relationship("Supplier")
    user = relationship("User")

class PurchaseRequest(Base):
    __tablename__ = "purchase_requests"
    id = Column(Integer, primary_key=True, index=True)
    request_no = Column(String(50), unique=True, nullable=False, index=True) # PR-YYYYMMDD-XXXX
    idempotency_key = Column(String(64), unique=True, nullable=True, index=True)
    store_id = Column(Integer, ForeignKey("warehouses_stores.id"), nullable=False)
    supplier_id = Column(Integer, ForeignKey("suppliers.id"), nullable=True) # Target / Rekomendasi Supplier PR
    requester_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    approver_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    request_date = Column(Date, default=get_today_wib)
    required_date = Column(Date, nullable=True)
    notes = Column(Text, nullable=True)
    subtotal = Column(Numeric(15, 2), default=0.00, server_default="0.00", nullable=False)
    dpp = Column(Numeric(15, 2), default=0.00, server_default="0.00", nullable=False)
    tax_amount = Column(Numeric(15, 2), default=0.00, server_default="0.00", nullable=False)
    grand_total = Column(Numeric(15, 2), default=0.00, server_default="0.00", nullable=False)
    status = Column(SQLEnum(PRStatusEnum), default=PRStatusEnum.PENDING)
    created_at = Column(DateTime, default=get_now_wib_naive)

    store = relationship("WarehouseStore")
    supplier = relationship("Supplier", back_populates="purchase_requests")
    requester = relationship("User", foreign_keys=[requester_id])
    approver = relationship("User", foreign_keys=[approver_id])
    details = relationship("PurchaseRequestDetail", back_populates="request", cascade="all, delete-orphan")
    purchase_order = relationship("PurchaseOrder", back_populates="purchase_request", uselist=False)

class PurchaseRequestDetail(Base):
    __tablename__ = "purchase_request_details"
    id = Column(Integer, primary_key=True, index=True)
    request_id = Column(Integer, ForeignKey("purchase_requests.id"), nullable=False)
    product_id = Column(Integer, ForeignKey("products.id"), nullable=False)
    requested_qty = Column(Numeric(12, 3), nullable=False)
    approved_qty = Column(Numeric(12, 3), default=0.000)
    buy_price = Column(Numeric(15, 2), default=0.00, server_default="0.00", nullable=False)
    subtotal = Column(Numeric(15, 2), default=0.00, server_default="0.00", nullable=False)
    notes = Column(String(255), nullable=True)

    request = relationship("PurchaseRequest", back_populates="details")
    product = relationship("Product")

class PurchaseOrder(Base):
    __tablename__ = "purchase_orders"
    id = Column(Integer, primary_key=True, index=True)
    po_no = Column(String(50), unique=True, nullable=False, index=True) # PO-YYYYMMDD-XXXX
    idempotency_key = Column(String(64), unique=True, nullable=True, index=True)
    request_id = Column(Integer, ForeignKey("purchase_requests.id"), nullable=True)
    pr_no = Column(String(50), nullable=True, index=True) # Nomor Referensi PR
    store_id = Column(Integer, ForeignKey("warehouses_stores.id"), nullable=False)
    supplier_id = Column(Integer, ForeignKey("suppliers.id"), nullable=False)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False) # Pembuat PO
    order_date = Column(Date, default=get_today_wib)
    expected_delivery_date = Column(Date, nullable=True)
    payment_term = Column(SQLEnum(PaymentTermEnum), default=PaymentTermEnum.CASH)
    payment_due_date = Column(Date, nullable=True)
    subtotal = Column(Numeric(15, 2), default=0.00)
    tax_percent = Column(Numeric(5, 2), default=0.00, server_default="0.00", nullable=False)
    dpp = Column(Numeric(15, 2), default=0.00, server_default="0.00", nullable=False)
    tax_amount = Column(Numeric(15, 2), default=0.00)
    grand_total = Column(Numeric(15, 2), default=0.00)
    status = Column(SQLEnum(POStatusEnum), default=POStatusEnum.ORDERED)
    is_auto_generated = Column(Boolean, default=False, server_default="0", nullable=False, index=True)
    notes = Column(Text, nullable=True)
    created_at = Column(DateTime, default=get_now_wib_naive)

    purchase_request = relationship("PurchaseRequest", back_populates="purchase_order")
    store = relationship("WarehouseStore")
    supplier = relationship("Supplier", back_populates="purchase_orders")
    user = relationship("User")
    details = relationship("PurchaseOrderDetail", back_populates="purchase_order", cascade="all, delete-orphan")
    goods_receipts = relationship("GoodsReceipt", back_populates="purchase_order")

class PurchaseOrderDetail(Base):
    __tablename__ = "purchase_order_details"
    id = Column(Integer, primary_key=True, index=True)
    po_id = Column(Integer, ForeignKey("purchase_orders.id"), nullable=False)
    product_id = Column(Integer, ForeignKey("products.id"), nullable=False)
    ordered_qty = Column(Numeric(12, 3), nullable=False)
    received_qty = Column(Numeric(12, 3), default=0.000)
    buy_price = Column(Numeric(15, 2), default=0.00)
    subtotal = Column(Numeric(15, 2), default=0.00)
    tax_amount = Column(Numeric(15, 2), default=0.00, server_default="0.00", nullable=False)

    purchase_order = relationship("PurchaseOrder", back_populates="details")
    product = relationship("Product")

class GoodsReceipt(Base):
    __tablename__ = "goods_receipts"
    __table_args__ = (
        Index("idx_gr_store_date", "store_id", "receipt_date"),
    )
    id = Column(Integer, primary_key=True)
    receipt_no = Column(String(50), unique=True, nullable=False, index=True) # BPB-YYYYMMDD-XXXX
    idempotency_key = Column(String(64), unique=True, nullable=True, index=True)
    po_id = Column(Integer, ForeignKey("purchase_orders.id"), nullable=True)
    po_no = Column(String(50), nullable=True, index=True) # Nomor Referensi PO
    store_id = Column(Integer, ForeignKey("warehouses_stores.id"), nullable=False)
    supplier_id = Column(Integer, ForeignKey("suppliers.id"), nullable=False)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False) # Penerima barang
    delivery_note_no = Column(String(100), nullable=True) # Nomor Surat Jalan Supplier
    receipt_date = Column(Date, default=get_today_wib)
    total_amount = Column(Numeric(15, 2), default=0.00)
    dpp = Column(Numeric(15, 2), default=0.00, server_default="0.00", nullable=False)
    # ⚡ PPN-001 (FASE 5): PPN MASUKAN (input VAT) dari faktur pajak supplier.
    # Default 0.00 sehingga penerimaan tanpa faktur pajak berperilaku persis
    # seperti sebelumnya; nilai ini hanya terisi bila operator memasukkan tarifnya.
    tax_percent = Column(Numeric(5, 2), default=0.00, server_default="0.00", nullable=False)
    tax_amount = Column(Numeric(15, 2), default=0.00, server_default="0.00", nullable=False)
    is_cash_settlement = Column(Boolean, default=False, server_default="0", nullable=False)
    notes = Column(Text, nullable=True)
    created_at = Column(DateTime, default=get_now_wib_naive)

    purchase_order = relationship("PurchaseOrder", back_populates="goods_receipts")
    store = relationship("WarehouseStore")
    supplier = relationship("Supplier", back_populates="goods_receipts")
    user = relationship("User")
    details = relationship("GoodsReceiptDetail", back_populates="receipt", cascade="all, delete-orphan")
    purchase_returns = relationship("PurchaseReturn", back_populates="goods_receipt")

class GoodsReceiptDetail(Base):
    __tablename__ = "goods_receipt_details"
    id = Column(Integer, primary_key=True)
    receipt_id = Column(Integer, ForeignKey("goods_receipts.id"), nullable=False)
    product_id = Column(Integer, ForeignKey("products.id"), nullable=False)
    rack_shelf_id = Column(Integer, ForeignKey("racks_shelves.id"), nullable=True) # Lokasi simpan awal
    received_qty = Column(Numeric(12, 3), nullable=False)
    buy_price = Column(Numeric(15, 2), default=0.00)
    subtotal = Column(Numeric(15, 2), default=0.00)
    tax_amount = Column(Numeric(15, 2), default=0.00, server_default="0.00", nullable=False)
    notes = Column(String(255), nullable=True)
    batch_no = Column(String(50), nullable=True, index=True)
    expiry_date = Column(Date, nullable=True, index=True)

    receipt = relationship("GoodsReceipt", back_populates="details")
    product = relationship("Product")
    rack = relationship("RackShelf")

class PurchaseReturn(Base):
    __tablename__ = "purchase_returns"
    __table_args__ = (
        Index("idx_pret_store_date", "store_id", "return_date"),
    )
    id = Column(Integer, primary_key=True)
    return_no = Column(String(50), unique=True, nullable=False, index=True) # RET-YYYYMMDD-XXXX
    idempotency_key = Column(String(64), unique=True, nullable=True, index=True)
    receipt_id = Column(Integer, ForeignKey("goods_receipts.id"), nullable=True)
    po_id = Column(Integer, ForeignKey("purchase_orders.id"), nullable=True)
    store_id = Column(Integer, ForeignKey("warehouses_stores.id"), nullable=False)
    supplier_id = Column(Integer, ForeignKey("suppliers.id"), nullable=False)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False) # Petugas Retur
    return_date = Column(Date, default=get_today_wib)
    total_amount = Column(Numeric(15, 2), default=0.00)
    # ⚡ PPN-001 (FASE 5): Nilai PPN masukan yang dikurangkan/dibatalkan lewat retur pembelian (Nota Retur Pajak).
    tax_percent = Column(Numeric(5, 2), default=0.00, server_default="0.00", nullable=False)
    tax_amount = Column(Numeric(15, 2), default=0.00, server_default="0.00", nullable=False)
    # Porsi retur yang memotong saldo AP (2101); sisanya dikembalikan tunai/klaim (1101) agar GL tidak negatif saat rekalkulasi.
    ap_deduction_amount = Column(Numeric(15, 2), nullable=True)
    reason = Column(String(255), nullable=True) # Rusak / Expired / Salah Kirim
    notes = Column(Text, nullable=True)
    status = Column(String(30), default="COMPLETED") # COMPLETED, PENDING_SUPPLIER_REPLACEMENT
    created_at = Column(DateTime, default=get_now_wib_naive)

    goods_receipt = relationship("GoodsReceipt", back_populates="purchase_returns")
    purchase_order = relationship("PurchaseOrder")
    store = relationship("WarehouseStore")
    supplier = relationship("Supplier", back_populates="purchase_returns")
    user = relationship("User")
    details = relationship("PurchaseReturnDetail", back_populates="purchase_return", cascade="all, delete-orphan")

class PurchaseReturnDetail(Base):
    __tablename__ = "purchase_return_details"
    id = Column(Integer, primary_key=True, index=True)
    return_id = Column(Integer, ForeignKey("purchase_returns.id"), nullable=False)
    product_id = Column(Integer, ForeignKey("products.id"), nullable=False)
    rack_shelf_id = Column(Integer, ForeignKey("racks_shelves.id"), nullable=True)
    return_qty = Column(Numeric(12, 3), nullable=False)
    buy_price = Column(Numeric(15, 2), default=0.00)
    subtotal = Column(Numeric(15, 2), default=0.00)
    tax_amount = Column(Numeric(15, 2), default=0.00, server_default="0.00", nullable=False)
    reason = Column(String(255), nullable=True)

    purchase_return = relationship("PurchaseReturn", back_populates="details")
    product = relationship("Product")
    rack = relationship("RackShelf")


class SalesReturn(Base):
    __tablename__ = "sales_returns"
    __table_args__ = (
        Index("idx_sret_store_date", "store_id", "return_date", "created_at"),
    )
    id = Column(Integer, primary_key=True)
    return_no = Column(String(50), unique=True, nullable=False, index=True) # SRET-YYYYMMDD-XXXX
    idempotency_key = Column(String(64), unique=True, nullable=True, index=True)
    transaction_id = Column(Integer, ForeignKey("transactions.id"), nullable=True, index=True)
    shift_id = Column(Integer, ForeignKey("shift_logs.id"), nullable=True, index=True)
    store_id = Column(Integer, ForeignKey("warehouses_stores.id"), nullable=False)
    customer_id = Column(Integer, ForeignKey("customers.id"), nullable=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False) # Petugas Retur
    return_date = Column(Date, default=get_today_wib)
    total_amount = Column(Numeric(15, 2), default=0.00)
    # ⚡ PPN-001: Porsi PPN yang dikembalikan (mengurangi PPN keluaran hari itu).
    tax_amount = Column(Numeric(15, 2), default=0.00, server_default="0.00", nullable=False)
    point_refund_amount = Column(Numeric(15, 2), default=0.00, server_default="0.00", nullable=False)
    ar_refund_amount = Column(Numeric(15, 2), default=0.00, server_default="0.00", nullable=False)
    refund_method = Column(String(20), default="CASH", server_default="CASH", nullable=False)
    reason = Column(String(255), nullable=True) # Salah Kirim / Konsumen Batalkan / Rusak
    notes = Column(Text, nullable=True)
    status = Column(String(30), default="COMPLETED")
    created_at = Column(DateTime, default=get_now_wib_naive)

    transaction = relationship("Transaction")
    shift = relationship("ShiftLog")
    store = relationship("WarehouseStore")
    customer = relationship("Customer")
    user = relationship("User")
    details = relationship("SalesReturnDetail", back_populates="sales_return", cascade="all, delete-orphan")

class SalesReturnDetail(Base):
    __tablename__ = "sales_return_details"
    id = Column(Integer, primary_key=True, index=True)
    return_id = Column(Integer, ForeignKey("sales_returns.id"), nullable=False)
    product_id = Column(Integer, ForeignKey("products.id"), nullable=False)
    rack_shelf_id = Column(Integer, ForeignKey("racks_shelves.id"), nullable=True)
    return_qty = Column(Numeric(12, 3), nullable=False)
    sell_price = Column(Numeric(15, 2), default=0.00)
    subtotal = Column(Numeric(15, 2), default=0.00)
    unit_cost = Column(Numeric(15, 4), default=0.0000, server_default="0.0000", nullable=False)
    line_cost = Column(Numeric(15, 2), default=0.00, server_default="0.00", nullable=False)
    # ⚡ PPN-001: Snapshot pajak baris retur, disalin proporsional dari baris
    # transaksi asal (bukan dari status PPN produk saat retur diproses).
    tax_rate = Column(Numeric(5, 2), default=0.00, server_default="0.00", nullable=False)
    tax_base = Column(Numeric(15, 2), default=0.00, server_default="0.00", nullable=False)
    tax_amount = Column(Numeric(15, 2), default=0.00, server_default="0.00", nullable=False)
    reason = Column(String(255), nullable=True)

    sales_return = relationship("SalesReturn", back_populates="details")
    product = relationship("Product")
    rack = relationship("RackShelf")


# -----------------------------------------------------------------------------
# ACCOUNTS PAYABLE & ACCOUNTS RECEIVABLE (HUTANG & PIUTANG USAHA)
# -----------------------------------------------------------------------------
class AccountsPayable(Base):
    __tablename__ = "accounts_payable"
    __table_args__ = (Index("idx_ap_store_status", "store_id", "status"),)
    id = Column(Integer, primary_key=True, index=True)
    payable_no = Column(String(50), unique=True, nullable=False, index=True) # AP-YYYYMMDD-XXXX
    store_id = Column(Integer, ForeignKey("warehouses_stores.id"), nullable=False)
    supplier_id = Column(Integer, ForeignKey("suppliers.id"), nullable=False, index=True)
    purchase_order_id = Column(Integer, ForeignKey("purchase_orders.id"), nullable=True, index=True)
    goods_receipt_id = Column(Integer, ForeignKey("goods_receipts.id"), nullable=True, index=True)
    invoice_date = Column(Date, default=get_today_wib, nullable=False)
    due_date = Column(Date, nullable=False, index=True)
    total_amount = Column(Numeric(15, 2), default=0.00, nullable=False)
    paid_amount = Column(Numeric(15, 2), default=0.00, nullable=False)
    discount_amount = Column(Numeric(15, 2), default=0.00, nullable=False)
    return_deduction_amount = Column(Numeric(15, 2), default=0.00, server_default="0.00", nullable=False)
    remaining_amount = Column(Numeric(15, 2), default=0.00, nullable=False)
    status = Column(SQLEnum(DebtStatusEnum), default=DebtStatusEnum.UNPAID, index=True, nullable=False)
    notes = Column(Text, nullable=True)
    created_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime, default=get_now_wib_naive)
    updated_at = Column(DateTime, default=get_now_wib_naive, onupdate=get_now_wib_naive)

    store = relationship("WarehouseStore")
    supplier = relationship("Supplier")
    purchase_order = relationship("PurchaseOrder")
    goods_receipt = relationship("GoodsReceipt")
    creator = relationship("User", foreign_keys=[created_by])
    installments = relationship("PayableInstallment", back_populates="payable", cascade="all, delete-orphan")

    def recalculate_status(self):
        """Menghitung ulang remaining_amount dan status berdasarkan cicilan, diskon, dan retur"""
        from app.utils.money import to_decimal, quantize_money, ZERO_MONEY
        total = to_decimal(self.total_amount)
        paid = to_decimal(self.paid_amount)
        disc = to_decimal(self.discount_amount)
        ret_deduct = to_decimal(self.return_deduction_amount)
        rem = max(ZERO_MONEY, quantize_money(total - paid - disc - ret_deduct))
        self.remaining_amount = rem
        if rem <= ZERO_MONEY:
            self.status = DebtStatusEnum.PAID
        elif paid > ZERO_MONEY or disc > ZERO_MONEY or ret_deduct > ZERO_MONEY:
            self.status = DebtStatusEnum.PARTIAL
        else:
            self.status = DebtStatusEnum.UNPAID
        return self.status


class PayableInstallment(Base):
    __tablename__ = "payable_installments"
    id = Column(Integer, primary_key=True, index=True)
    installment_no = Column(String(50), unique=True, nullable=False, index=True) # PAY-AP-YYYYMMDD-XXXX
    payable_id = Column(Integer, ForeignKey("accounts_payable.id"), nullable=False, index=True)
    payment_date = Column(DateTime, default=get_now_wib_naive, nullable=False, index=True)
    amount = Column(Numeric(15, 2), default=0.00, nullable=False)
    discount_amount = Column(Numeric(15, 2), default=0.00, nullable=False)
    penalty_amount = Column(Numeric(15, 2), default=0.00, nullable=False)
    payment_method = Column(SQLEnum(PaymentMethodEnum), default=PaymentMethodEnum.CASH, nullable=False)
    bank_name = Column(String(50), nullable=True)
    reference_no = Column(String(100), nullable=True)
    notes = Column(String(255), nullable=True)
    created_by = Column(Integer, ForeignKey("users.id"), nullable=False)
    shift_id = Column(Integer, ForeignKey("shift_logs.id"), nullable=True)
    created_at = Column(DateTime, default=get_now_wib_naive)

    payable = relationship("AccountsPayable", back_populates="installments")
    user = relationship("User", foreign_keys=[created_by])
    shift = relationship("ShiftLog")


class AccountsReceivable(Base):
    __tablename__ = "accounts_receivable"
    __table_args__ = (Index("idx_ar_store_status", "store_id", "status"),)
    id = Column(Integer, primary_key=True, index=True)
    receivable_no = Column(String(50), unique=True, nullable=False, index=True) # AR-YYYYMMDD-XXXX
    store_id = Column(Integer, ForeignKey("warehouses_stores.id"), nullable=False)
    customer_id = Column(Integer, ForeignKey("customers.id"), nullable=True, index=True)
    customer_name = Column(String(100), default="Umum", nullable=False)
    transaction_id = Column(Integer, ForeignKey("transactions.id"), nullable=True, index=True)
    transaction_date = Column(Date, default=get_today_wib, nullable=False)
    due_date = Column(Date, nullable=False, index=True)
    total_amount = Column(Numeric(15, 2), default=0.00, nullable=False)
    paid_amount = Column(Numeric(15, 2), default=0.00, nullable=False)
    discount_amount = Column(Numeric(15, 2), default=0.00, nullable=False)
    penalty_amount = Column(Numeric(15, 2), default=0.00, nullable=False)
    return_deduction_amount = Column(Numeric(15, 2), default=0.00, server_default="0.00", nullable=False)
    remaining_amount = Column(Numeric(15, 2), default=0.00, nullable=False)
    status = Column(SQLEnum(DebtStatusEnum), default=DebtStatusEnum.UNPAID, index=True, nullable=False)
    notes = Column(Text, nullable=True)
    created_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime, default=get_now_wib_naive)
    updated_at = Column(DateTime, default=get_now_wib_naive, onupdate=get_now_wib_naive)

    store = relationship("WarehouseStore")
    customer = relationship("Customer")
    transaction = relationship("Transaction")
    creator = relationship("User", foreign_keys=[created_by])
    installments = relationship("ReceivableInstallment", back_populates="receivable", cascade="all, delete-orphan")

    def recalculate_status(self):
        """Menghitung ulang remaining_amount dan status berdasarkan cicilan, diskon, dan retur"""
        from app.utils.money import to_decimal, quantize_money, ZERO_MONEY
        total = to_decimal(self.total_amount)
        penalty = to_decimal(self.penalty_amount)
        paid = to_decimal(self.paid_amount)
        disc = to_decimal(self.discount_amount)
        ret_deduct = to_decimal(getattr(self, "return_deduction_amount", None))
        rem = max(ZERO_MONEY, quantize_money((total + penalty) - (paid + disc + ret_deduct)))
        self.remaining_amount = rem
        if rem <= ZERO_MONEY:
            self.status = DebtStatusEnum.PAID
        elif paid > ZERO_MONEY or disc > ZERO_MONEY or ret_deduct > ZERO_MONEY:
            self.status = DebtStatusEnum.PARTIAL
        else:
            self.status = DebtStatusEnum.UNPAID
        return self.status


class ReceivableInstallment(Base):
    __tablename__ = "receivable_installments"
    id = Column(Integer, primary_key=True, index=True)
    installment_no = Column(String(50), unique=True, nullable=False, index=True) # PAY-AR-YYYYMMDD-XXXX
    receivable_id = Column(Integer, ForeignKey("accounts_receivable.id"), nullable=False, index=True)
    payment_date = Column(DateTime, default=get_now_wib_naive, nullable=False, index=True)
    amount = Column(Numeric(15, 2), default=0.00, nullable=False)
    discount_amount = Column(Numeric(15, 2), default=0.00, nullable=False)
    penalty_amount = Column(Numeric(15, 2), default=0.00, nullable=False)
    payment_method = Column(SQLEnum(PaymentMethodEnum), default=PaymentMethodEnum.CASH, nullable=False)
    bank_name = Column(String(50), nullable=True)
    reference_no = Column(String(100), nullable=True)
    notes = Column(String(255), nullable=True)
    created_by = Column(Integer, ForeignKey("users.id"), nullable=False)
    shift_id = Column(Integer, ForeignKey("shift_logs.id"), nullable=True)
    created_at = Column(DateTime, default=get_now_wib_naive)

    receivable = relationship("AccountsReceivable", back_populates="installments")
    user = relationship("User", foreign_keys=[created_by])
    shift = relationship("ShiftLog")


# =============================================================================
# GENERAL LEDGER & DOUBLE-ENTRY ACCOUNTING (BUKU BESAR & JURNAL UMUM)
# =============================================================================
class Account(Base):
    __tablename__ = "accounts"
    id = Column(Integer, primary_key=True, index=True)
    code = Column(String(20), unique=True, nullable=False, index=True)
    name = Column(String(120), nullable=False)
    account_type = Column(SQLEnum(AccountTypeEnum), nullable=False)
    normal_balance = Column(SQLEnum(NormalBalanceEnum), nullable=False)
    report_group = Column(String(60), nullable=False)
    is_cash = Column(Boolean, default=False, nullable=False)
    is_active = Column(Boolean, default=True, nullable=False)
    is_system = Column(Boolean, default=True, nullable=False)
    parent_code = Column(String(20), nullable=True)
    created_at = Column(DateTime, default=get_now_wib_naive)

    lines = relationship("JournalLine", back_populates="account")


class JournalEntry(Base):
    __tablename__ = "journal_entries"
    id = Column(Integer, primary_key=True, index=True)
    entry_no = Column(String(50), unique=True, nullable=False, index=True)
    store_id = Column(Integer, ForeignKey("warehouses_stores.id"), nullable=False)
    entry_date = Column(Date, nullable=False, index=True)
    period_year = Column(Integer, nullable=False, index=True)
    period_month = Column(Integer, nullable=False, index=True)
    source_type = Column(SQLEnum(JournalSourceTypeEnum), nullable=False)
    source_ref = Column(String(60), nullable=False)
    daily_closing_id = Column(Integer, ForeignKey("daily_closings.id"), nullable=True)
    description = Column(String(255), nullable=False)
    total_debit = Column(Numeric(15, 2), default=0.00, nullable=False)
    total_credit = Column(Numeric(15, 2), default=0.00, nullable=False)
    status = Column(SQLEnum(JournalEntryStatusEnum), default=JournalEntryStatusEnum.POSTED, nullable=False)
    is_adjustment = Column(Boolean, default=False, nullable=False)
    created_by = Column(Integer, ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime, default=get_now_wib_naive)

    __table_args__ = (
        UniqueConstraint("store_id", "source_type", "source_ref", name="uq_je_store_source"),
        Index("idx_je_period", "store_id", "period_year", "period_month"),
        Index("idx_je_date", "store_id", "entry_date"),
        Index("idx_je_store_status_date", "store_id", "status", "entry_date"),
        Index("idx_je_source_ref", "source_ref"),
    )

    store = relationship("WarehouseStore")
    daily_closing = relationship("DailyClosing")
    creator = relationship("User", foreign_keys=[created_by])
    lines = relationship("JournalLine", back_populates="entry", cascade="all, delete-orphan")


class JournalLine(Base):
    __tablename__ = "journal_lines"
    id = Column(Integer, primary_key=True, index=True)
    journal_entry_id = Column(Integer, ForeignKey("journal_entries.id", ondelete="CASCADE"), nullable=False, index=True)
    account_id = Column(Integer, ForeignKey("accounts.id"), nullable=False)
    store_id = Column(Integer, ForeignKey("warehouses_stores.id"), nullable=False, index=True)
    debit = Column(Numeric(15, 2), default=0.00, nullable=False)
    credit = Column(Numeric(15, 2), default=0.00, nullable=False)
    description = Column(String(255), nullable=True)

    __table_args__ = (
        Index("idx_jl_account", "account_id", "store_id"),
    )

    entry = relationship("JournalEntry", back_populates="lines")
    account = relationship("Account", back_populates="lines")
    store = relationship("WarehouseStore")


class FixedAsset(Base):
    __tablename__ = "fixed_assets"

    id = Column(Integer, primary_key=True, index=True)
    store_id = Column(Integer, ForeignKey("warehouses_stores.id"), nullable=False)
    asset_code = Column(String(32), unique=True, nullable=False, index=True)
    name = Column(String(128), nullable=False, index=True)
    brand = Column(String(64), nullable=True)          # Merk barang (cth: Epson, Samsung, Honda, dsb)
    model_type = Column(String(64), nullable=True)     # Tipe / Model barang (cth: TM-T82, Core i5, dsb)
    serial_no = Column(String(64), nullable=True)      # Nomor seri pabrikan
    location = Column(String(128), nullable=True)      # Lokasi penempatan fisik di toko
    category = Column(String(64), default="Peralatan", nullable=False, index=True)
    acquisition_date = Column(Date, default=get_today_wib, nullable=False, index=True)
    acquisition_cost = Column(Numeric(15, 2), default=0.00, nullable=False)
    acquisition_source = Column(String(32), default="SALDO_AWAL", nullable=False)
    supplier_id = Column(Integer, ForeignKey("suppliers.id"), nullable=True)
    purchase_ref = Column(String(64), nullable=True)
    useful_life_months = Column(Integer, default=48, nullable=False)
    salvage_value = Column(Numeric(15, 2), default=0.00, nullable=False)
    depreciation_method = Column(String(32), default="STRAIGHT_LINE", nullable=False)
    accumulated_depreciation = Column(Numeric(15, 2), default=0.00, nullable=False)
    book_value = Column(Numeric(15, 2), default=0.00, nullable=False)
    status = Column(SQLEnum(FixedAssetStatusEnum), default=FixedAssetStatusEnum.ACTIVE, nullable=False, index=True)
    last_depreciation_date = Column(Date, nullable=True)
    disposal_type = Column(String(32), nullable=True)
    disposal_date = Column(Date, nullable=True)
    disposal_proceeds = Column(Numeric(15, 2), nullable=True)
    disposal_reason = Column(Text, nullable=True)
    notes = Column(Text, nullable=True)
    created_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime, default=get_now_wib_naive)
    updated_at = Column(DateTime, default=get_now_wib_naive, onupdate=get_now_wib_naive)

    __table_args__ = (
        Index("idx_fa_store_status", "store_id", "status"),
        Index("idx_fa_category", "store_id", "category"),
    )

    store = relationship("WarehouseStore")
    creator = relationship("User", foreign_keys=[created_by])


class FixedAssetOpnameSession(Base):
    __tablename__ = "fixed_asset_opname_sessions"

    id = Column(Integer, primary_key=True, index=True)
    opname_no = Column(String(50), unique=True, nullable=False, index=True)
    store_id = Column(Integer, ForeignKey("warehouses_stores.id"), nullable=False, index=True)
    status = Column(SQLEnum(AssetOpnameStatusEnum), default=AssetOpnameStatusEnum.IN_PROGRESS, nullable=False, index=True)
    session_token = Column(String(64), nullable=True, index=True)
    start_time = Column(DateTime, default=get_now_wib_naive, nullable=False)
    end_time = Column(DateTime, nullable=True)
    notes = Column(Text, nullable=True)
    created_by = Column(Integer, ForeignKey("users.id"), nullable=False)
    finalized_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime, default=get_now_wib_naive)

    store = relationship("WarehouseStore")
    creator = relationship("User", foreign_keys=[created_by])
    finalizer = relationship("User", foreign_keys=[finalized_by])
    items = relationship("FixedAssetOpnameItem", back_populates="session", cascade="all, delete-orphan")


class FixedAssetOpnameItem(Base):
    __tablename__ = "fixed_asset_opname_items"

    id = Column(Integer, primary_key=True, index=True)
    session_id = Column(Integer, ForeignKey("fixed_asset_opname_sessions.id", ondelete="CASCADE"), nullable=False, index=True)
    asset_id = Column(Integer, ForeignKey("fixed_assets.id"), nullable=False, index=True)
    expected_status = Column(String(32), default="ACTIVE", nullable=False)
    expected_location = Column(String(128), nullable=True)
    physical_status = Column(SQLEnum(AssetConditionEnum), default=AssetConditionEnum.UNCHECKED, nullable=False)
    actual_location = Column(String(128), nullable=True)
    is_checked = Column(Boolean, default=False, nullable=False, index=True)
    disposal_applied = Column(Boolean, default=False, nullable=False)
    checked_at = Column(DateTime, nullable=True, index=True)
    checked_by_name = Column(String(100), nullable=True)
    notes = Column(String(255), nullable=True)

    __table_args__ = (
        UniqueConstraint("session_id", "asset_id", name="uq_asset_opname_session_asset"),
    )

    session = relationship("FixedAssetOpnameSession", back_populates="items")
    asset = relationship("FixedAsset")


class EmployeeAttendance(Base):
    __tablename__ = "employee_attendances"

    id = Column(Integer, primary_key=True, index=True)
    store_id = Column(Integer, ForeignKey("warehouses_stores.id"), nullable=False)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    attendance_date = Column(Date, default=get_today_wib, nullable=False, index=True)
    check_in_time = Column(DateTime, nullable=True)
    check_out_time = Column(DateTime, nullable=True)
    work_duration_minutes = Column(Integer, default=0, nullable=False)
    status = Column(SQLEnum(AttendanceStatusEnum), default=AttendanceStatusEnum.PRESENT, nullable=False, index=True)
    notes = Column(String(255), nullable=True)
    late_minutes = Column(Integer, default=0, nullable=False)
    shift_name = Column(String(50), nullable=True)
    created_at = Column(DateTime, default=get_now_wib_naive)
    updated_at = Column(DateTime, default=get_now_wib_naive, onupdate=get_now_wib_naive)

    __table_args__ = (
        UniqueConstraint("user_id", "attendance_date", name="uq_user_attendance_date"),
        Index("idx_att_store_date", "store_id", "attendance_date"),
    )

    user = relationship("User")
    store = relationship("WarehouseStore")


class EmployeeLeave(Base):
    """
    Pengajuan Cuti, Izin, & Sakit Karyawan dengan approval Supervisor/Admin
    serta sinkronisasi otomatis ke Jadwal Shift dan Absensi Harian.
    """
    __tablename__ = "employee_leaves"

    id = Column(Integer, primary_key=True, index=True)
    store_id = Column(Integer, ForeignKey("warehouses_stores.id"), nullable=False)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    leave_type = Column(SQLEnum(LeaveTypeEnum), nullable=False, index=True)
    start_date = Column(Date, nullable=False, index=True)
    end_date = Column(Date, nullable=False, index=True)
    total_days = Column(Integer, nullable=False, default=1)
    reason = Column(String(255), nullable=False)
    attachment = Column(Text().with_variant(LONGTEXT, "mysql"), nullable=True)
    status = Column(SQLEnum(RequestStatusEnum), default=RequestStatusEnum.PENDING, nullable=False, index=True)
    approved_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    approved_at = Column(DateTime, nullable=True)
    rejection_reason = Column(String(255), nullable=True)
    created_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime, default=get_now_wib_naive)
    updated_at = Column(DateTime, default=get_now_wib_naive, onupdate=get_now_wib_naive)

    __table_args__ = (
        Index("idx_leave_user_dates", "user_id", "start_date", "end_date"),
        Index("idx_leave_store_status", "store_id", "status"),
    )

    user = relationship("User", foreign_keys=[user_id])
    store = relationship("WarehouseStore")
    approver = relationship("User", foreign_keys=[approved_by])
    creator = relationship("User", foreign_keys=[created_by])


class EmployeeOvertime(Base):
    """
    Pengajuan Surat Perintah Kerja Lembur (SPKL / Overtime Terencana) karyawan.
    """
    __tablename__ = "employee_overtimes"

    id = Column(Integer, primary_key=True, index=True)
    store_id = Column(Integer, ForeignKey("warehouses_stores.id"), nullable=False)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    overtime_date = Column(Date, nullable=False, index=True)
    start_time = Column(String(8), nullable=False)
    end_time = Column(String(8), nullable=False)
    planned_minutes = Column(Integer, nullable=False, default=60)
    reason = Column(String(255), nullable=False)
    status = Column(SQLEnum(RequestStatusEnum), default=RequestStatusEnum.PENDING, nullable=False, index=True)
    approved_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    approved_at = Column(DateTime, nullable=True)
    rejection_reason = Column(String(255), nullable=True)
    created_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime, default=get_now_wib_naive)
    updated_at = Column(DateTime, default=get_now_wib_naive, onupdate=get_now_wib_naive)

    __table_args__ = (
        Index("idx_ot_store_date", "store_id", "overtime_date"),
        Index("idx_ot_user_date", "user_id", "overtime_date"),
    )

    user = relationship("User", foreign_keys=[user_id])
    store = relationship("WarehouseStore")
    approver = relationship("User", foreign_keys=[approved_by])
    creator = relationship("User", foreign_keys=[created_by])


class EmployeeSchedule(Base):
    """
    ⚡ JADWAL KERJA & SHIFT ROSTER KARYAWAN RETAIL
    Menentukan jam rencana kerja karyawan per tanggal dan per shift untuk mendeteksi
    keterlambatan (LATE vs ON_TIME) saat scan absensi.
    """
    __tablename__ = "employee_schedules"

    id = Column(Integer, primary_key=True, index=True)
    store_id = Column(Integer, ForeignKey("warehouses_stores.id"), nullable=False)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    schedule_date = Column(Date, nullable=False, index=True)
    shift_name = Column(String(50), nullable=False, default="Shift 1 (Pagi)")
    start_time = Column(String(8), nullable=False, default="07:00:00")
    end_time = Column(String(8), nullable=False, default="15:00:00")
    grace_period_minutes = Column(Integer, default=5, nullable=False)
    notes = Column(String(255), nullable=True)
    leave_id = Column(Integer, ForeignKey("employee_leaves.id", ondelete="SET NULL"), nullable=True, index=True)
    created_at = Column(DateTime, default=get_now_wib_naive)
    updated_at = Column(DateTime, default=get_now_wib_naive, onupdate=get_now_wib_naive)

    __table_args__ = (
        UniqueConstraint("user_id", "schedule_date", name="uq_user_schedule_date"),
        Index("idx_sch_store_date", "store_id", "schedule_date"),
    )

    user = relationship("User")
    store = relationship("WarehouseStore")
    leave = relationship("EmployeeLeave", foreign_keys=[leave_id])


# -----------------------------------------------------------------------------
# INTERACTIVE TELEGRAM BOT (LONG POLLING, PAIRING OTP, AUDIT LOG)
# -----------------------------------------------------------------------------
class TelegramBotConfig(Base):
    __tablename__ = "telegram_bot_config"

    id = Column(Integer, primary_key=True)
    bot_token_enc = Column(Text, nullable=True)
    is_enabled = Column(Boolean, default=False, server_default="0", nullable=False)
    last_update_id = Column(BigInteger, nullable=True)
    updated_at = Column(DateTime, default=get_now_wib_naive, onupdate=get_now_wib_naive)


class TelegramBinding(Base):
    __tablename__ = "telegram_bindings"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    chat_id = Column(BigInteger, unique=True, nullable=False, index=True)
    username = Column(String(64), nullable=True)
    can_view_hpp = Column(Boolean, default=False, server_default="0", nullable=False)
    is_active = Column(Boolean, default=True, server_default="1", nullable=False)
    created_at = Column(DateTime, default=get_now_wib_naive)
    last_active_at = Column(DateTime, nullable=True)

    user = relationship("User")


class TelegramPairingCode(Base):
    __tablename__ = "telegram_pairing_codes"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    code_hash = Column(String(64), nullable=False, index=True)
    can_view_hpp = Column(Boolean, default=False, server_default="0", nullable=False)
    expires_at = Column(DateTime, nullable=False, index=True)
    used_at = Column(DateTime, nullable=True)
    created_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime, default=get_now_wib_naive)

    user = relationship("User", foreign_keys=[user_id])


class TelegramAuditLog(Base):
    __tablename__ = "telegram_audit_logs"

    id = Column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True, index=True)
    chat_id = Column(BigInteger, nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    command = Column(String(64), nullable=False)
    params = Column(String(255), nullable=True)
    status = Column(String(20), nullable=False)
    duration_ms = Column(Integer, nullable=True)
    created_at = Column(DateTime, default=get_now_wib_naive, index=True)


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id = Column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    username = Column(String(64), nullable=True)
    store_id = Column(Integer, ForeignKey("warehouses_stores.id", ondelete="SET NULL"), nullable=True, index=True)
    action = Column(String(64), nullable=False, index=True)
    entity_type = Column(String(64), nullable=False)
    entity_id = Column(String(64), nullable=True)
    detail = Column(Text, nullable=True)
    created_at = Column(DateTime, default=get_now_wib_naive, index=True)


class SalesTarget(Base):
    __tablename__ = "sales_targets"

    id = Column(Integer, primary_key=True, index=True)
    store_id = Column(Integer, ForeignKey("warehouses_stores.id", ondelete="CASCADE"), nullable=False)
    period_year = Column(Integer, nullable=False)
    period_month = Column(Integer, nullable=False)
    target_revenue = Column(Numeric(15, 2), default=0.00, server_default="0.00", nullable=False)
    target_gross_margin_pct = Column(Numeric(5, 2), default=20.00, server_default="20.00", nullable=False)
    max_opex_ratio_pct = Column(Numeric(5, 2), default=15.00, server_default="15.00", nullable=False)
    notes = Column(String(255), nullable=True)
    updated_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    updated_at = Column(DateTime, default=get_now_wib_naive, onupdate=get_now_wib_naive)

    __table_args__ = (
        UniqueConstraint("store_id", "period_year", "period_month", name="uq_sales_target_store_period"),
    )

    store = relationship("WarehouseStore")
    updater = relationship("User", foreign_keys=[updated_by])





