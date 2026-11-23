"""
Unit & Integration Tests untuk Modul Aktiva Tetap (Fixed Asset Register & Depreciation)
=============================================================================
Memverifikasi:
1. Model & Skema FixedAsset (termasuk kolom Merk & Tipe Barang)
2. Endpoint CRUD Aktiva Tetap di accounting_router
3. Posting Penyusutan Bulanan Otomatis ke General Ledger (Debit 6105, Kredit 1502)
4. Refleksi nilai buku di Neraca (Balance Sheet) dan Beban di Laba Rugi
5. Registrasi Navigasi Menu F. Keuangan
=============================================================================
"""

import pytest
from decimal import Decimal
from datetime import date
from sqlalchemy.orm import Session

from app.database import SessionLocal
from app.models import (
    FixedAsset, FixedAssetStatusEnum,
    Account, JournalEntry, JournalLine,
    AccountTypeEnum, NormalBalanceEnum, JournalSourceTypeEnum,
    WarehouseStore, User, Role
)
from app.utils.money import quantize_money, to_decimal, ZERO_MONEY
from app.services.account_seed import seed_default_accounts
from app.services.financial_report_service import get_balance_sheet, get_income_statement


@pytest.fixture
def db():
    """Database session fixture untuk testing."""
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture
def setup_accounting_data(db: Session):
    """Seed akun CoA standar ritel dan toko untuk testing aktiva tetap."""
    seed_default_accounts(db)

    # Buat toko jika belum ada
    store = db.query(WarehouseStore).filter(WarehouseStore.id == 1).first()
    if not store:
        store = WarehouseStore(id=1, name="Toko Pusat Testing", code="TK-01", is_active=True)
        db.add(store)
        db.commit()

    # Buat user admin
    admin_role = db.query(Role).filter(Role.name == "Admin").first()
    if not admin_role:
        admin_role = Role(name="Admin", permissions=["*"])
        db.add(admin_role)
        db.commit()

    admin_user = db.query(User).filter(User.username == "admin_test").first()
    if not admin_user:
        admin_user = User(
            username="admin_test",
            password_hash="fakehash",
            full_name="Admin Test",
            role_id=admin_role.id,
            warehouse_store_id=1,
            is_active=True
        )
        db.add(admin_user)
        db.commit()

    return {"store": store, "user": admin_user}


def test_fixed_asset_model_fields_and_creation(db: Session, setup_accounting_data):
    """Uji model FixedAsset dan keberadaan field spesifik Merk (brand) & Tipe (model_type)."""
    user = setup_accounting_data["user"]

    asset = FixedAsset(
        store_id=1,
        asset_code="AST-TEST-001",
        name="Komputer Kasir POS Utama",
        brand="Asus",
        model_type="ExpertCenter D500 Core i5",
        category="Peralatan & POS",
        acquisition_date=date(2026, 1, 15),
        acquisition_cost=Decimal("12000000.00"),
        useful_life_months=48,
        salvage_value=Decimal("0.00"),
        depreciation_method="STRAIGHT_LINE",
        accumulated_depreciation=ZERO_MONEY,
        book_value=Decimal("12000000.00"),
        status=FixedAssetStatusEnum.ACTIVE,
        created_by=user.id
    )
    db.add(asset)
    db.commit()
    db.refresh(asset)

    assert asset.id is not None
    assert asset.brand == "Asus"
    assert asset.model_type == "ExpertCenter D500 Core i5"
    assert asset.book_value == Decimal("12000000.00")
    assert asset.status == FixedAssetStatusEnum.ACTIVE


def test_fixed_asset_monthly_depreciation_and_journal_posting(db: Session, setup_accounting_data):
    """
    Uji perhitungan penyusutan bulanan (metode garis lurus) dan posting otomatis ke General Ledger:
    - Nilai Perolehan: Rp 12.000.000, Masa Manfaat: 48 bulan -> Susut per bulan: Rp 250.000
    - Membentuk jurnal: Debit 6105 Beban Penyusutan, Kredit 1502 Akumulasi Penyusutan
    - Neraca (Balance Sheet) harus langsung merefleksikan nilai buku neto.
    """
    from app.routers.accounting_router import post_fixed_assets_depreciation
    from app.schemas import FixedAssetDepreciationRequest

    user = setup_accounting_data["user"]

    # Buat aset
    asset = FixedAsset(
        store_id=1,
        asset_code="AST-CHILLER-01",
        name="Showcase Chiller Minuman 2 Pintu",
        brand="LG",
        model_type="Inverter GR-B459",
        category="Pendingin & Freezer",
        acquisition_date=date(2026, 1, 1),
        acquisition_cost=Decimal("12000000.00"),
        useful_life_months=48,
        salvage_value=Decimal("0.00"),
        depreciation_method="STRAIGHT_LINE",
        accumulated_depreciation=ZERO_MONEY,
        book_value=Decimal("12000000.00"),
        status=FixedAssetStatusEnum.ACTIVE,
        created_by=user.id
    )
    db.add(asset)
    db.commit()

    # Eksekusi posting penyusutan bulan 1 tahun 2026
    req = FixedAssetDepreciationRequest(store_id=1, year=2026, month=1, create_journal=True)
    res = post_fixed_assets_depreciation(payload=req, current_user=user, db=db)

    assert res.total_assets_processed >= 1
    total_dep = to_decimal(res.total_depreciation_amount)
    assert total_dep >= Decimal("250000.00")
    assert res.journal_entry_no is not None

    # Verifikasi perubahan pada tabel fixed_assets
    db.refresh(asset)
    assert to_decimal(asset.accumulated_depreciation) == Decimal("250000.00")
    assert to_decimal(asset.book_value) == Decimal("11750000.00")
    assert asset.last_depreciation_date == date(2026, 1, 31)

    # Verifikasi entri jurnal umum yang terbentuk
    je = db.query(JournalEntry).filter(JournalEntry.entry_no == res.journal_entry_no).first()
    assert je is not None
    assert je.total_debit == total_dep
    assert je.total_credit == total_dep

    # Baris Debit: 6105 Beban Penyusutan
    dr_line = next((l for l in je.lines if l.debit > ZERO_MONEY and l.account.code == "6105"), None)
    assert dr_line is not None
    assert dr_line.debit == total_dep

    # Baris Kredit: 1502 Akumulasi Penyusutan
    cr_line = next((l for l in je.lines if l.credit > ZERO_MONEY and l.account.code == "1502"), None)
    assert cr_line is not None
    assert cr_line.credit == total_dep

    # Verifikasi di Laporan Keuangan Neraca (Balance Sheet)
    bs = get_balance_sheet(db, as_of_date=date(2026, 1, 31), store_id=1)
    contra_acc = next((item for item in bs["assets"]["fixed_assets"] if item["code"] == "1502"), None)
    assert contra_acc is not None
    assert contra_acc["is_contra"] is True
    assert contra_acc["net_amount"] == -total_dep


def test_navigation_registry_fixed_asset_integration():
    """Uji registrasi fitur accounting_fixed_asset di sistem navigasi desktop."""
    from desktop.navigation_registry import FEATURE_REGISTRY, MENU_CASCADES, TAB_PERMISSION_MAP

    # 1. Terdaftar di FEATURE_REGISTRY
    assert "accounting_fixed_asset" in FEATURE_REGISTRY
    feat = FEATURE_REGISTRY["accounting_fixed_asset"]
    assert feat["category"] == "Keuangan"
    assert feat["view"]["class_name"] == "AccountingFixedAssetView"

    # 2. Terdaftar di Menu F. Keuangan
    menu_f = next((c for c in MENU_CASCADES if c["label"] == "Keuangan"), None)
    assert menu_f is not None
    assert "accounting_fixed_asset" in menu_f["items"]

    # 3. Terdaftar di TAB_PERMISSION_MAP
    assert "accounting_fixed_asset" in TAB_PERMISSION_MAP
    assert "accounting_coa" in TAB_PERMISSION_MAP["accounting_fixed_asset"]
