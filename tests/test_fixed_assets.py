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


def test_opening_balance_only_allowed_once(db: Session, setup_accounting_data):
    """
    Uji aturan bisnis Saldo Awal & Modal Usaha:
    - Penetapan saldo awal hanya diizinkan SATU KALI saat pembukaan toko.
    - Percobaan kedua kalinya harus ditolak (400) demi menjaga integritas pembukuan.
    - Endpoint get_opening_balance mengembalikan is_locked: True setelah diposting.
    """
    from fastapi.testclient import TestClient
    from main import app
    from app.schemas import OpeningBalanceCreate

    client = TestClient(app)
    user = setup_accounting_data["user"]

    # Login untuk mendapatkan token
    login_res = client.post("/api/auth/login", json={"username": "admin_test", "password": "fakehash"})
    # Atau buat token langsung via auth helper jika fakehash
    from app.auth import create_access_token
    token = create_access_token(data={"sub": user.username, "user_id": user.id, "role": "Admin", "permissions": ["*"]})
    headers = {"Authorization": f"Bearer {token}"}

    # Hapus existing opening balance toko 1 jika ada
    db.query(JournalEntry).filter(
        JournalEntry.store_id == 1,
        JournalEntry.source_type == JournalSourceTypeEnum.OPENING_BALANCE
    ).delete()
    db.commit()

    # 1. Cek sebelum posting: exists = False, is_locked = False
    get_res = client.get("/api/financial/opening-balance?store_id=1&year=2026", headers=headers)
    assert get_res.status_code == 200
    assert get_res.json()["exists"] is False
    assert get_res.json()["is_locked"] is False

    # 2. Posting pertama kali: Sukses 200
    payload = {
        "store_id": 1,
        "year": 2026,
        "lines": [
            {"account_code": "1101", "debit": 5000000.0, "credit": 0.0, "description": "Kas Kasir"},
            {"account_code": "3101", "debit": 0.0, "credit": 5000000.0, "description": "Modal Disetor Pemilik"},
        ]
    }
    post_res = client.post("/api/financial/opening-balance", json=payload, headers=headers)
    assert post_res.status_code == 200
    data = post_res.json()
    assert data["source_type"] == "OPENING_BALANCE"
    assert float(data["total_debit"]) == 5000000.0

    # 3. Cek kembali: exists = True, is_locked = True
    get_res2 = client.get("/api/financial/opening-balance?store_id=1&year=2026", headers=headers)
    assert get_res2.status_code == 200
    assert get_res2.json()["exists"] is True
    assert get_res2.json()["is_locked"] is True
    assert len(get_res2.json()["entry"]["lines"]) == 2

    # 4. Percobaan posting KEDUA KALI: WAJIB DITOLAK (400)
    post_res2 = client.post("/api/financial/opening-balance", json=payload, headers=headers)
    assert post_res2.status_code == 400
    err_msg = post_res2.json()["error"]["message"] if "error" in post_res2.json() else post_res2.json()["detail"]
    assert "sudah pernah ditetapkan" in err_msg or "hanya dapat dijalankan sekali" in err_msg


def test_fixed_asset_depreciation_revert(db: Session, setup_accounting_data):
    """Uji fungsi revert_fixed_assets_depreciation mengembalikan nilai buku saat reopen EOM."""
    from app.routers.accounting_router import execute_fixed_assets_depreciation, revert_fixed_assets_depreciation

    user = setup_accounting_data["user"]

    # Buat aset untuk pengujian revert
    asset = FixedAsset(
        store_id=1,
        asset_code="AST-REV-001",
        name="Etalase Toko Revert Test",
        brand="Custom",
        model_type="Aluminium Kaca 2m",
        category="Rak & Display",
        acquisition_date=date(2026, 2, 1),
        acquisition_cost=Decimal("4800000.00"),
        useful_life_months=48,
        salvage_value=Decimal("0.00"),
        depreciation_method="STRAIGHT_LINE",
        accumulated_depreciation=ZERO_MONEY,
        book_value=Decimal("4800000.00"),
        status=FixedAssetStatusEnum.ACTIVE,
        created_by=user.id
    )
    db.add(asset)
    db.commit()

    # Susutkan bulan 2 tahun 2026 (Rp 100.000)
    res = execute_fixed_assets_depreciation(db=db, store_id=1, year=2026, month=2, user_id=user.id, create_journal=True)
    db.commit()
    db.refresh(asset)
    assert to_decimal(asset.accumulated_depreciation) == Decimal("100000.00")
    assert to_decimal(asset.book_value) == Decimal("4700000.00")

    # Revert penyusutan bulan 2 tahun 2026
    reverted = revert_fixed_assets_depreciation(db=db, store_id=1, year=2026, month=2)
    db.commit()
    db.refresh(asset)
    assert reverted >= 1
    assert to_decimal(asset.accumulated_depreciation) == Decimal("0.00")
    assert to_decimal(asset.book_value) == Decimal("4800000.00")
    assert asset.last_depreciation_date is None


def test_fixed_asset_credit_ap_and_damaged_sold_disposal_lifecycle(db: Session, setup_accounting_data):
    """Uji siklus lengkap aktiva: Beli Kredit (AP + Jurnal 1501/2101), Beli Tunai, Rusak Total, Dijual Laba, & Summary SQL."""
    from fastapi.testclient import TestClient
    from main import app
    from app.auth import create_access_token
    from app.models import AccountsPayable, Supplier, DebtStatusEnum
    from app.routers.accounting_router import execute_fixed_assets_depreciation, _calc_fixed_asset_summary

    user = setup_accounting_data["user"]
    token = create_access_token(data={"sub": user.username, "user_id": user.id, "role": "Admin", "permissions": ["*"]})
    headers = {"Authorization": f"Bearer {token}"}
    client = TestClient(app)

    supp = db.query(Supplier).filter(Supplier.code == "SUP-AST-01").first()
    if not supp:
        supp = Supplier(code="SUP-AST-01", name="PT Vendor Aktiva Test", is_active=True)
        db.add(supp)
        db.commit()
        db.refresh(supp)

    # 1. Tambah Aset via Kredit Supplier (CREDIT_AP) -> harus bikin Jurnal 1501/2101 + Utang AP
    r_ap = client.post(
        "/api/accounting/fixed-assets",
        json={
            "store_id": 1,
            "name": "Printer Label Barcode TSPL",
            "brand": "Xprinter",
            "model_type": "XP-420B",
            "serial_no": "SN-XP-9988",
            "location": "Meja Gudang 1",
            "category": "Peralatan & POS",
            "acquisition_date": "2026-04-01",
            "acquisition_cost": 1200000.0,
            "acquisition_source": "CREDIT_AP",
            "supplier_id": supp.id,
            "due_date": "2026-05-01",
            "purchase_ref": "INV-XP-001",
            "useful_life_months": 12,
            "salvage_value": 0.0,
        },
        headers=headers,
    )
    assert r_ap.status_code == 200, r_ap.text
    asset_ap = r_ap.json()
    assert asset_ap["acquisition_source"] == "CREDIT_AP"
    assert asset_ap["serial_no"] == "SN-XP-9988"

    db.commit()
    db.expire_all()
    ap_rec = db.query(AccountsPayable).filter(AccountsPayable.payable_no == f"AP-{asset_ap['asset_code']}").first()
    assert ap_rec is not None
    assert to_decimal(ap_rec.total_amount) == Decimal("1200000.00")
    assert ap_rec.status == DebtStatusEnum.UNPAID

    je_acq = db.query(JournalEntry).filter(
        JournalEntry.store_id == 1,
        JournalEntry.source_ref == f"FA-ACQ-{asset_ap['id']}"
    ).first()
    assert je_acq is not None
    assert to_decimal(je_acq.total_debit) == Decimal("1200000.00")

    # 2. Aset terjurnal dilarang dihapus fisik
    r_del = client.delete(f"/api/accounting/fixed-assets/{asset_ap['id']}", headers=headers)
    assert r_del.status_code == 400

    # 3. Susutkan 1 bulan (Rp 100.000) -> lalu lepaskan sebagai RUSAK TOTAL (DAMAGED)
    execute_fixed_assets_depreciation(db=db, store_id=1, year=2026, month=4, user_id=user.id, create_journal=True)
    db.commit()
    sum_before = _calc_fixed_asset_summary(db, store_id=1)

    r_dmg = client.post(
        f"/api/accounting/fixed-assets/{asset_ap['id']}/dispose",
        json={"disposal_type": "DAMAGED", "disposal_date": "2026-05-10", "reason": "Konslet listrik"},
        headers=headers,
    )
    assert r_dmg.status_code == 200, r_dmg.text
    dmg_json = r_dmg.json()
    assert dmg_json["asset"]["status"] == "DAMAGED"
    assert Decimal(str(dmg_json["asset"]["book_value"])) == Decimal("0.00")
    assert Decimal(str(dmg_json["loss_or_gain"])) == Decimal("-1100000.00")

    db.commit()
    db.expire_all()
    je_disp = db.query(JournalEntry).filter(JournalEntry.entry_no == dmg_json["journal_entry_no"]).first()
    assert je_disp is not None
    assert to_decimal(je_disp.total_debit) == Decimal("1200000.00")
    loss_line = next((l for l in je_disp.lines if l.account.code == "6104" and l.debit > ZERO_MONEY), None)
    assert loss_line is not None and loss_line.debit == Decimal("1100000.00")

    # 4. Summary aktif tidak boleh memasukkan aset DAMAGED ke nilai buku aktif
    sum_after = _calc_fixed_asset_summary(db, store_id=1)
    assert sum_after.disposed_assets == sum_before.disposed_assets + 1
    assert sum_after.total_book_value == sum_before.total_book_value - Decimal("1100000.00")

    # 5. Beli Tunai (CASH) lalu DIJUAL untung via Bank (1102 -> Laba 4201)
    r_cash = client.post(
        "/api/accounting/fixed-assets",
        json={
            "store_id": 1,
            "name": "Showcase Freezer Dijual",
            "category": "Pendingin & Freezer",
            "acquisition_date": "2026-06-01",
            "acquisition_cost": 5000000.0,
            "acquisition_source": "CASH",
            "useful_life_months": 60,
            "salvage_value": 0.0,
        },
        headers=headers,
    )
    assert r_cash.status_code == 200
    asset_cash_id = r_cash.json()["id"]

    r_sold = client.post(
        f"/api/accounting/fixed-assets/{asset_cash_id}/dispose",
        json={
            "disposal_type": "SOLD",
            "disposal_date": "2026-06-20",
            "proceeds_amount": 5500000.0,
            "proceeds_account_code": "1102",
            "reason": "Upgrade unit kapasitas besar",
        },
        headers=headers,
    )
    assert r_sold.status_code == 200, r_sold.text
    assert r_sold.json()["asset"]["status"] == "SOLD"
    assert Decimal(str(r_sold.json()["loss_or_gain"])) == Decimal("500000.00")
    db.commit()
    db.expire_all()
    je_sold = db.query(JournalEntry).filter(JournalEntry.entry_no == r_sold.json()["journal_entry_no"]).first()
    gain_line = next((l for l in je_sold.lines if l.account.code == "4201" and l.credit > ZERO_MONEY), None)
    bank_line = next((l for l in je_sold.lines if l.account.code == "1102" and l.debit > ZERO_MONEY), None)
    assert gain_line is not None and gain_line.credit == Decimal("500000.00")
    assert bank_line is not None and bank_line.debit == Decimal("5500000.00")


def test_fixed_asset_label_printing_and_gui_lifecycle():
    """Uji cetak label QR (A4 HTML + TSPL) dan render UI lengkap toolbar & semua modal aktiva tetap."""
    import os
    import tkinter as tk
    from unittest.mock import MagicMock, patch
    from desktop.thermal_printer import generate_tspl_asset_label, print_fixed_asset_labels
    from desktop.views.accounting_fixed_asset_view import (
        AccountingFixedAssetView, FixedAssetFormModal, AssetDisposalModal, AssetLabelPrintModal
    )

    sample_asset = {
        "id": 99,
        "asset_code": "AST-1-2026-0099",
        "name": "Komputer Kasir Utama <Test>",
        "brand": "Asus",
        "model_type": "D500",
        "serial_no": "SN-9901",
        "location": "Meja Kasir 1",
        "category": "Peralatan & POS",
        "acquisition_date": "2026-05-01",
        "acquisition_cost": 8000000.0,
        "accumulated_depreciation": 500000.0,
        "book_value": 7500000.0,
        "useful_life_months": 48,
        "salvage_value": 0.0,
        "status": "ACTIVE",
        "acquisition_source": "CASH",
    }

    tspl = generate_tspl_asset_label(sample_asset, store_name="TOKOKU TEST").decode("ascii")
    assert "QRCODE" in tspl and "AST-1-2026-0099" in tspl and "Meja Kasir 1" in tspl

    ok, msg = print_fixed_asset_labels([sample_asset], mode="A4_HTML", store_name="TOKOKU TEST", open_browser=False)
    assert ok is True
    out_path = msg.split(": ", 1)[1].strip()
    assert os.path.exists(out_path)
    with open(out_path, encoding="utf-8") as f:
        html_doc = f.read()
    assert "AST-1-2026-0099" in html_doc and "&lt;Test&gt;" in html_doc
    os.remove(out_path)

    root = tk.Tk()
    root.geometry("1200x800+-30000+-30000")
    try:
        with patch("desktop.views.accounting_fixed_asset_view.api_client.get_fixed_assets", return_value={"items": [sample_asset], "total_count": 1, "summary": {"active_assets": 1, "fully_depreciated_assets": 0, "disposed_assets": 0, "total_book_value": 7500000.0}}), \
             patch("desktop.views.accounting_fixed_asset_view.api_client.get_suppliers", return_value=[]):
            view = AccountingFixedAssetView(root, main_window=MagicMock())
            view.pack(fill="both", expand=True)
            root.update()
            view._render_table([sample_asset], 1)

            def _all_texts(w):
                out = []
                if hasattr(w, "cget"):
                    try:
                        out.append(str(w.cget("text")))
                    except Exception:
                        pass
                for ch in w.winfo_children():
                    out.extend(_all_texts(ch))
                return out

            texts = " | ".join(_all_texts(view))
            assert "Penyusutan" in texts and "Cetak Label" in texts and "Rusak / Lepas" in texts

            m_add = FixedAssetFormModal(root)
            m_disp = AssetDisposalModal(root, sample_asset)
            m_lbl = AssetLabelPrintModal(root, [sample_asset])
            root.update()
            assert m_add.winfo_exists() and m_disp.winfo_exists() and m_lbl.winfo_exists()
            m_lbl.destroy()
            m_disp.destroy()
            m_add.destroy()
    finally:
        root.destroy()


def test_depreciation_appears_in_income_statement_and_reopen_cleans_up(db: Session, setup_accounting_data):
    """DB-02: Penyusutan harus muncul di Laba Rugi (6105) dan ikut terhapus saat reopen_the_month."""
    from app.routers.accounting_router import execute_fixed_assets_depreciation
    from app.routers.eod_router import reopen_the_month
    from app.schemas import ReopenTheMonthSchema
    from app.models import MonthlyClosing, ClosingStatusEnum

    user = setup_accounting_data["user"]
    # Pastikan bulan 1 punya pendapatan/penyusutan -> Laba Rugi memuat beban penyusutan (6105)
    asset = FixedAsset(
        store_id=1, asset_code="AST-PNL-007", name="Rak Besi Gudang PnL Test",
        category="Rak", acquisition_date=date(2026, 7, 1),
        acquisition_cost=Decimal("4800000.00"), useful_life_months=48,
        salvage_value=Decimal("0.00"), accumulated_depreciation=ZERO_MONEY,
        book_value=Decimal("4800000.00"), status=FixedAssetStatusEnum.ACTIVE, created_by=user.id
    )
    db.add(asset)
    db.commit()

    res = execute_fixed_assets_depreciation(db=db, store_id=1, year=2026, month=7, user_id=user.id, create_journal=True)
    db.commit()
    assert res.journal_entry_no is not None

    pnl = get_income_statement(db, start_date=date(2026, 7, 1), end_date=date(2026, 7, 31), store_id=1)
    op_exp_codes = {r["code"]: r["amount"] for r in pnl["operating_expenses"]["items"]}
    assert "6105" in op_exp_codes and op_exp_codes["6105"] >= Decimal("100000.00")

    # Simulasikan reopen bulan 7 -> jurnal EOM-DEP-1-202607 harus terhapus juga
    mc = db.query(MonthlyClosing).filter_by(store_id=1, period_year=2026, period_month=7).first()
    if not mc:
        mc = MonthlyClosing(
            closing_no="EOM-1-202607", store_id=1, period_year=2026, period_month=7,
            closed_by=user.id, status=ClosingStatusEnum.LOCKED
        )
        db.add(mc)
        db.commit()

    reopen_the_month(ReopenTheMonthSchema(store_id=1, period_year=2026, period_month=7, reason="Test DB-02"), current_user=user, db=db)
    rem_je = db.query(JournalEntry).filter_by(store_id=1, source_ref="EOM-DEP-1-202607").first()
    assert rem_je is None


def test_fixed_asset_put_blocks_disposal_and_reactivation_and_enforces_store_isolation(db: Session, setup_accounting_data):
    """PUT /fixed-assets/{id} wajib menolak status rusak/hilang/lepas langsung, tolak re-aktivasi, & isolasi cabang."""
    import json
    import uuid
    from fastapi.testclient import TestClient
    from main import app
    from app.auth import create_access_token

    user = setup_accounting_data["user"]
    admin_token = create_access_token(data={"sub": user.username, "user_id": user.id, "role": "Admin", "permissions": ["*"]})
    admin_hdr = {"Authorization": f"Bearer {admin_token}"}
    client = TestClient(app)

    store2 = WarehouseStore(code=f"TK-FA2-{uuid.uuid4().hex[:4]}", name="Cabang FA 2", is_active=True)
    db.add(store2)
    db.flush()
    fa_perms = ["accounting_coa", "accounting_journal"]
    fa_role = Role(name=f"FA-Staf-{uuid.uuid4().hex[:4]}", permissions=json.dumps(fa_perms))
    db.add(fa_role)
    db.flush()
    mgr_s2 = User(
        username=f"fa_mgr_{uuid.uuid4().hex[:4]}", password_hash="x",
        full_name="Mgr Cabang 2", role_id=fa_role.id, warehouse_store_id=store2.id, is_active=True
    )
    db.add(mgr_s2)
    db.commit()
    s2_token = create_access_token(data={"sub": mgr_s2.username, "user_id": mgr_s2.id, "role": fa_role.name, "permissions": fa_perms})
    s2_hdr = {"Authorization": f"Bearer {s2_token}"}

    r_create = client.post(
        "/api/accounting/fixed-assets",
        json={
            "store_id": 1, "name": "Scanner Kasir Uji Kunci", "category": "Peralatan & POS",
            "acquisition_date": "2026-07-01", "acquisition_cost": 1500000.0,
            "acquisition_source": "SALDO_AWAL", "useful_life_months": 36, "salvage_value": 0.0,
        },
        headers=admin_hdr,
    )
    assert r_create.status_code == 200, r_create.text
    asset_id = r_create.json()["id"]

    # 1. PUT dengan status DAMAGED/LOST/DISPOSED/SOLD wajib ditolak 400
    for forbidden_status in ("DAMAGED", "LOST", "DISPOSED", "SOLD"):
        r_bad = client.put(f"/api/accounting/fixed-assets/{asset_id}", json={"status": forbidden_status}, headers=admin_hdr)
        assert r_bad.status_code == 400, f"Status {forbidden_status} seharusnya diblokir: {r_bad.text}"

    # 2. User cabang 2 tidak boleh mengubah/melepas/menghapus aset cabang 1
    assert client.put(f"/api/accounting/fixed-assets/{asset_id}", json={"name": "Bypass"}, headers=s2_hdr).status_code == 403
    assert client.post(
        f"/api/accounting/fixed-assets/{asset_id}/dispose",
        json={"disposal_type": "LOST", "reason": "Bypass"}, headers=s2_hdr,
    ).status_code == 403
    assert client.delete(f"/api/accounting/fixed-assets/{asset_id}", headers=s2_hdr).status_code == 403

    # 3. Lepas resmi -> lalu percobaan PUT kembali ke ACTIVE wajib ditolak 400
    r_disp = client.post(
        f"/api/accounting/fixed-assets/{asset_id}/dispose",
        json={"disposal_type": "DAMAGED", "disposal_date": "2026-07-10", "reason": "Jatuh rusak"},
        headers=admin_hdr,
    )
    assert r_disp.status_code == 200
    r_reactivate = client.put(f"/api/accounting/fixed-assets/{asset_id}", json={"status": "ACTIVE"}, headers=admin_hdr)
    assert r_reactivate.status_code == 400


def test_fixed_asset_opname_full_workflow_disposal_and_gl_impact(db: Session, setup_accounting_data):
    """Uji alur Opname Aktiva Tetap (Desktop & Mobile QR Token), decode QR, delta poll, & hapus buku batch ke GL + P&L."""
    import io
    import base64
    import uuid
    import qrcode
    from fastapi.testclient import TestClient
    from main import app
    from app.auth import create_access_token
    from app.models import FixedAssetOpnameSession, AssetConditionEnum

    user = setup_accounting_data["user"]
    token = create_access_token(data={"sub": user.username, "user_id": user.id, "role": "Admin", "permissions": ["*"]})
    headers = {"Authorization": f"Bearer {token}"}
    client = TestClient(app)

    # Buat 3 aset aktif khusus pengujian opname (1 baik pindah lokasi, 1 rusak berakumulasi, 1 hilang)
    a_good = FixedAsset(
        store_id=1, asset_code=f"FA-OPG-{uuid.uuid4().hex[:5].upper()}",
        name="Komputer Opname Baik", category="Peralatan & POS", location="Meja Kasir 1",
        acquisition_date=date(2026, 1, 1), acquisition_cost=Decimal("5000000.00"),
        useful_life_months=60, salvage_value=ZERO_MONEY,
        accumulated_depreciation=Decimal("500000.00"), book_value=Decimal("4500000.00"),
        status=FixedAssetStatusEnum.ACTIVE, created_by=user.id,
    )
    a_dmg = FixedAsset(
        store_id=1, asset_code=f"FA-OPD-{uuid.uuid4().hex[:5].upper()}",
        name="Printer Struk Opname Rusak", category="Peralatan & POS", location="Meja Kasir 1",
        acquisition_date=date(2026, 1, 1), acquisition_cost=Decimal("2400000.00"),
        useful_life_months=24, salvage_value=ZERO_MONEY,
        accumulated_depreciation=Decimal("400000.00"), book_value=Decimal("2000000.00"),
        status=FixedAssetStatusEnum.ACTIVE, created_by=user.id,
    )
    a_miss = FixedAsset(
        store_id=1, asset_code=f"FA-OPM-{uuid.uuid4().hex[:5].upper()}",
        name="Scanner Handheld Opname Hilang", category="Peralatan & POS", location="Meja Kasir 1",
        acquisition_date=date(2026, 2, 1), acquisition_cost=Decimal("1000000.00"),
        useful_life_months=24, salvage_value=ZERO_MONEY,
        accumulated_depreciation=ZERO_MONEY, book_value=Decimal("1000000.00"),
        status=FixedAssetStatusEnum.ACTIVE, created_by=user.id,
    )
    db.add_all([a_good, a_dmg, a_miss])
    db.commit()

    # Pastikan tidak ada sesi aktif sisa
    prev = client.get("/api/accounting/fixed-assets/opname/active?store_id=1", headers=headers).json().get("active_session")
    if prev:
        client.post(f"/api/accounting/fixed-assets/opname/{prev['id']}/cancel", headers=headers)

    # 1. Start Opname Aset dengan filter lokasi
    r_start = client.post(
        "/api/accounting/fixed-assets/opname/start",
        json={"store_id": 1, "location_filter": "Meja Kasir 1", "notes": "Audit Aset Juli"},
        headers=headers,
    )
    assert r_start.status_code == 200, r_start.text
    sess = r_start.json()["session"]
    sid = sess["id"]
    op_tok = sess["session_token"]
    assert sess["opname_no"].startswith("AOP-")
    assert op_tok

    # 2. Mobile HTML page & Token-only guard (tanpa JWT)
    assert client.get("/api/accounting/fixed-assets/opname/mobile").status_code == 200
    assert client.get(f"/api/accounting/fixed-assets/opname/active?session_id={sid}").status_code == 401
    assert client.get(f"/api/accounting/fixed-assets/opname/active?session_id={sid}", headers={"X-Opname-Token": "SALAH"}).status_code == 403

    mob_hdr = {"X-Opname-Token": op_tok, "X-Opname-Operator": "Auditor HP"}
    r_mob_act = client.get(f"/api/accounting/fixed-assets/opname/active?session_id={sid}", headers=mob_hdr)
    assert r_mob_act.status_code == 200
    assert "session_token" not in r_mob_act.json()["active_session"]

    # 3. Decode QR label aset via OpenCV offline endpoint
    buf = io.BytesIO()
    qrcode.make(a_good.asset_code).save(buf, format="PNG")
    b64_qr = "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")
    r_dec = client.post(f"/api/accounting/fixed-assets/opname/{sid}/decode-image", json={"image_base64": b64_qr}, headers=mob_hdr)
    assert r_dec.status_code == 200
    assert r_dec.json()["code"] == a_good.asset_code

    # 4. Scan kondisi via mobile token (pindah lokasi, rusak, hilang)
    assert client.post(
        f"/api/accounting/fixed-assets/opname/{sid}/scan",
        json={"asset_code": a_good.asset_code, "condition": "FOUND_GOOD", "actual_location": "Meja Kasir Baru"},
        headers=mob_hdr,
    ).status_code == 200
    assert client.post(
        f"/api/accounting/fixed-assets/opname/{sid}/scan",
        json={"asset_code": a_dmg.asset_code, "condition": "FOUND_DAMAGED", "notes": "Head printer mati"},
        headers=mob_hdr,
    ).status_code == 200
    assert client.post(
        f"/api/accounting/fixed-assets/opname/{sid}/scan",
        json={"asset_code": a_miss.asset_code, "condition": "MISSING", "notes": "Tidak ditemukan di rak"},
        headers=mob_hdr,
    ).status_code == 200

    # 5. Finalisasi dengan hapus buku otomatis ke GL per tanggal 2026-07-20
    r_fin = client.post(
        f"/api/accounting/fixed-assets/opname/{sid}/finalize",
        json={"auto_dispose_missing_damaged": True, "disposal_date": "2026-07-20"},
        headers=headers,
    )
    assert r_fin.status_code == 200, r_fin.text
    fin = r_fin.json()
    assert fin["relocated_count"] == 1
    assert fin["disposed_count"] == 2
    assert len(fin["journal_entry_nos"]) == 2

    db.commit()
    db.expire_all()
    db.refresh(a_good)
    db.refresh(a_dmg)
    db.refresh(a_miss)
    assert a_good.status == FixedAssetStatusEnum.ACTIVE
    assert a_good.location == "Meja Kasir Baru"
    assert a_dmg.status == FixedAssetStatusEnum.DAMAGED and to_decimal(a_dmg.book_value) == ZERO_MONEY
    assert a_miss.status == FixedAssetStatusEnum.LOST and to_decimal(a_miss.book_value) == ZERO_MONEY

    # Verifikasi jurnal penghapusan aset rusak (D: 1502=400rb, D: 6104=2jt, K: 1501=2.4jt)
    je_dmg = db.query(JournalEntry).filter_by(store_id=1, source_ref=f"FA-DISP-{a_dmg.id}").first()
    assert je_dmg is not None and to_decimal(je_dmg.total_debit) == Decimal("2400000.00")
    dmg_6104 = sum((l.debit for l in je_dmg.lines if l.account.code == "6104"), ZERO_MONEY)
    dmg_1502 = sum((l.debit for l in je_dmg.lines if l.account.code == "1502"), ZERO_MONEY)
    assert dmg_6104 == Decimal("2000000.00") and dmg_1502 == Decimal("400000.00")

    # Dampak Laba Rugi bulan Juli memuat rugi penghapusan aset 6104 di Beban Lain-lain (other_expenses) minimal 3.000.000 (2jt + 1jt)
    pnl_jul = get_income_statement(db, start_date=date(2026, 7, 1), end_date=date(2026, 7, 31), store_id=1)
    exp_map = {r["code"]: r["amount"] for r in pnl_jul["other_expenses"]["items"]}
    assert exp_map.get("6104", ZERO_MONEY) >= Decimal("3000000.00")



