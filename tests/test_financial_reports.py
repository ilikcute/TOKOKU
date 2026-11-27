"""
Tests for Financial Reporting Engine (Milestone 3)
===================================================
Memvalidasi 5 Laporan Keuangan Pokok & Catatan Berbasis GL:
1. Neraca Saldo (Trial Balance): Total Debit == Total Kredit.
2. Laba Rugi (Income Statement): Penjualan Netto, HPP, Laba Kotor, Laba Bersih.
3. Neraca (Balance Sheet): Persamaan Akuntansi Aset == Kewajiban + Ekuitas.
4. Perubahan Ekuitas: Modal Awal + Tambahan + Laba - Prive == Modal Akhir.
5. Arus Kas (Metode Langsung): Kenaikan Bersih Kas == Saldo Akhir - Saldo Awal.
6. Catatan Atas Laporan Keuangan (CALK) & API Router Endpoints.
"""

import pytest
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool
from sqlalchemy.orm import sessionmaker
from fastapi.testclient import TestClient

from app.database import Base, get_db
from app.models import (
    Account, Role, User, WarehouseStore, StoreTypeEnum,
    JournalEntry, JournalLine, JournalSourceTypeEnum, JournalEntryStatusEnum
)
from app.services.account_seed import seed_default_accounts
from app.services.journal_service import post_entry, post_opening_balance
from app.services.financial_report_service import (
    get_trial_balance, get_balance_sheet, get_income_statement,
    get_equity_statement, get_cash_flow_statement, get_notes_to_financial_statements
)
from main import app


@pytest.fixture
def rep_db():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool
    )
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine)
    session = Session()

    # Seed CoA
    seed_default_accounts(session)

    # Buat Toko
    store = WarehouseStore(
        name="Toko Ritel Uji Laporan",
        code="TK-REP01",
        type=StoreTypeEnum.STORE,
        is_active=True
    )
    session.add(store)

    # Buat Role & User
    admin_role = Role(name="Admin", description="Administrator")
    session.add(admin_role)
    session.flush()

    user = User(
        username="admin_rep",
        password_hash="test_hash",
        role_id=admin_role.id,
        full_name="Admin Laporan Keuangan"
    )
    session.add(user)
    session.commit()

    # Inisialisasi Saldo Awal Tahun 2026:
    # Kas: 50.000.000, Bank: 100.000.000, Persediaan: 80.000.000, Peralatan: 20.000.000
    # Utang Usaha: 30.000.000, Modal Pemilik: 220.000.000
    # Total D = 250.000.000, Total K = 250.000.000
    post_opening_balance(
        db=session,
        store_id=1,
        year=2026,
        lines=[
            {"account_code": "1101", "debit": Decimal("50000000.00"), "credit": Decimal("0.00")},
            {"account_code": "1102", "debit": Decimal("100000000.00"), "credit": Decimal("0.00")},
            {"account_code": "1301", "debit": Decimal("80000000.00"), "credit": Decimal("0.00")},
            {"account_code": "1501", "debit": Decimal("20000000.00"), "credit": Decimal("0.00")},
            {"account_code": "2101", "debit": Decimal("0.00"), "credit": Decimal("30000000.00")},
            {"account_code": "3101", "debit": Decimal("0.00"), "credit": Decimal("220000000.00")},
        ],
        user_id=1
    )
    session.commit()

    # Transaksi Operasional Januari 2026:
    # 1. Penjualan Tunai: Bruto 15.000.000, Diskon 500.000, HPP 10.000.000
    # D: Kas 14.500.000, D: Diskon 500.000 | K: Penjualan 15.000.000
    # D: HPP 10.000.000 | K: Persediaan 10.000.000
    post_entry(
        db=session,
        store_id=1,
        entry_date=date(2026, 1, 15),
        source_type=JournalSourceTypeEnum.EOD_SALES,
        source_ref="EOD-TEST-01",
        description="Penjualan Harian 15 Jan",
        lines=[
            {"account_code": "1101", "debit": Decimal("14500000.00"), "credit": Decimal("0.00")},
            {"account_code": "4103", "debit": Decimal("500000.00"), "credit": Decimal("0.00")},
            {"account_code": "4101", "debit": Decimal("0.00"), "credit": Decimal("15000000.00")},
            {"account_code": "5101", "debit": Decimal("10000000.00"), "credit": Decimal("0.00")},
            {"account_code": "1301", "debit": Decimal("0.00"), "credit": Decimal("10000000.00")},
        ],
        created_by=1
    )

    # 2. Beban Operasional Kasir (Gaji & Listrik) via Bank: Rp 3.000.000
    # D: Beban Gaji 2.000.000, D: Listrik 1.000.000 | K: Bank 3.000.000
    post_entry(
        db=session,
        store_id=1,
        entry_date=date(2026, 1, 20),
        source_type=JournalSourceTypeEnum.MANUAL_ADJUSTMENT,
        source_ref="EXP-JAN-01",
        description="Biaya Gaji dan Listrik",
        lines=[
            {"account_code": "6101", "debit": Decimal("2000000.00"), "credit": Decimal("0.00")},
            {"account_code": "6103", "debit": Decimal("1000000.00"), "credit": Decimal("0.00")},
            {"account_code": "1102", "debit": Decimal("0.00"), "credit": Decimal("3000000.00")},
        ],
        created_by=1
    )

    # 3. Prive Pemilik (Pengambilan Kas Pribadi): Rp 1.000.000
    # D: Prive 3401 | K: Kas 1101
    post_entry(
        db=session,
        store_id=1,
        entry_date=date(2026, 1, 25),
        source_type=JournalSourceTypeEnum.MANUAL_ADJUSTMENT,
        source_ref="PRIVE-JAN-01",
        description="Prive Pemilik Januari",
        lines=[
            {"account_code": "3401", "debit": Decimal("1000000.00"), "credit": Decimal("0.00")},
            {"account_code": "1101", "debit": Decimal("0.00"), "credit": Decimal("1000000.00")},
        ],
        created_by=1
    )

    # 4. Penyusutan Peralatan Januari: Rp 200.000
    # D: Beban Penyusutan 6105 | K: Akumulasi Penyusutan 1502 (Kontra)
    post_entry(
        db=session,
        store_id=1,
        entry_date=date(2026, 1, 31),
        source_type=JournalSourceTypeEnum.MANUAL_ADJUSTMENT,
        source_ref="DEPR-JAN-01",
        description="Penyusutan Peralatan Jan 2026",
        lines=[
            {"account_code": "6105", "debit": Decimal("200000.00"), "credit": Decimal("0.00")},
            {"account_code": "1502", "debit": Decimal("0.00"), "credit": Decimal("200000.00")},
        ],
        created_by=1,
        is_adjustment=True
    )
    session.commit()

    yield session

    session.close()


def test_trial_balance_balanced(rep_db):
    """Neraca Saldo harus seimbang (Total Mutasi Debit == Total Mutasi Kredit)."""
    tb = get_trial_balance(rep_db, as_of_date=date(2026, 1, 31), store_id=1)

    assert tb["is_balanced"] is True
    assert tb["total_debit_mutation"] == tb["total_credit_mutation"]
    assert tb["total_ending_debit"] == tb["total_ending_credit"]
    assert len(tb["rows"]) >= 10


def test_income_statement_calculation(rep_db):
    """
    Uji Laba Rugi:
    - Penjualan Bruto = 15.000.000
    - Diskon Penjualan (Kontra) = 500.000
    - Penjualan Netto = 14.500.000
    - HPP = 10.000.000
    - Laba Kotor = 4.500.000
    - Beban Usaha = Gaji 2.000.000 + Listrik 1.000.000 + Penyusutan 200.000 = 3.200.000
    - Laba Bersih = 4.500.000 - 3.200.000 = 1.300.000
    """
    pnl = get_income_statement(
        db=rep_db,
        start_date=date(2026, 1, 1),
        end_date=date(2026, 1, 31),
        store_id=1
    )

    assert pnl["gross_sales"] == Decimal("15000000.00")
    assert pnl["sales_deductions"]["sales_discounts"] == Decimal("500000.00")
    assert pnl["net_sales"] == Decimal("14500000.00")
    assert pnl["cogs"] == Decimal("10000000.00")
    assert pnl["gross_profit"] == Decimal("4500000.00")
    assert pnl["operating_expenses"]["total"] == Decimal("3200000.00")
    assert pnl["net_income"] == Decimal("1300000.00")


def test_balance_sheet_equation_holds(rep_db):
    """
    Uji Neraca:
    Persamaan Dasar: Total Aset == Total Kewajiban + Total Ekuitas (Selisih == 0).
    Aset Tetap disajikan Neto: Peralatan 20.000.000 - Akumulasi Penyusutan 200.000 = 19.800.000.
    """
    bs = get_balance_sheet(rep_db, as_of_date=date(2026, 1, 31), store_id=1)

    assert bs["is_balanced"] is True
    assert bs["discrepancy"] == Decimal("0.00")

    # Aset Tetap Neto
    assert bs["assets"]["total_fixed_assets"] == Decimal("19800000.00")

    # Total Aset == Total Liabilitas + Total Ekuitas
    assert bs["assets"]["total_assets"] == bs["total_liabilities_and_equity"]

    # Ekuitas mencakup Modal Awal (220.000.000), Prive (-1.000.000), dan Laba Berjalan (1.300.000)
    # Total Ekuitas = 220.000.000 - 1.000.000 + 1.300.000 = 220.300.000
    assert bs["equity"]["total_equity"] == Decimal("220300000.00")
    assert bs["liabilities"]["total_liabilities"] == Decimal("30000000.00")
    assert bs["assets"]["total_assets"] == Decimal("250300000.00")


def test_equity_statement_rollforward(rep_db):
    """
    Uji Perubahan Ekuitas:
    Modal Awal (220.000.000) + Laba Bersih (1.300.000) - Prive (1.000.000) = Modal Akhir (220.300.000).
    Modal Akhir WAJIB sama persis dengan Total Ekuitas pada Neraca!
    """
    eq = get_equity_statement(rep_db, year=2026, store_id=1)
    bs = get_balance_sheet(rep_db, as_of_date=date(2026, 12, 31), store_id=1)

    assert eq["beginning_equity"] == Decimal("220000000.00")
    assert eq["net_income"] == Decimal("1300000.00")
    assert eq["withdrawals"] == Decimal("1000000.00")
    assert eq["ending_equity"] == Decimal("220300000.00")

    # Invarian kesetaraan ekuitas terhadap neraca
    assert eq["ending_equity"] == bs["equity"]["total_equity"]


def test_equity_statement_with_monthly_eom_closing(rep_db):
    """
    ⚡ AUDIT-M5 (T1 Regresi): Uji Laporan Perubahan Ekuitas ketika tutup buku bulanan (EOM) dilakukan:
    1. Periode Januari ditutup dengan post_eom_closing -> laba Januari (Rp 1.300.000) ditutup ke 3301.
    2. Tambah transaksi di Februari 2026:
       - Penjualan Kasir: Rp 5.000.000 (HPP Rp 3.000.000) -> Laba Februari Rp 2.000.000 (belum ditutup).
    3. Laporan Perubahan Ekuitas untuk tahun 2026 harus melaporkan:
       - net_income = Rp 1.300.000 (EOM ditutup) + Rp 2.000.000 (berjalan) = Rp 3.300.000 (BUKAN Rp 2jt saja!).
       - ending_equity = 220jt + 3.3jt - 1jt (prive) = Rp 222.300.000.
       - ending_equity WAJIB sama persis dengan Total Ekuitas pada Neraca (bs["equity"]["total_equity"]).
       - Catatan Atas Laporan Keuangan (CALK) integrity check "equity_reconciled" bernilai True!
    """
    from app.services.journal_service import post_eom_closing

    # 1. Eksekusi EOM Closing untuk Januari 2026
    je_eom = post_eom_closing(
        db=rep_db,
        store_id=1,
        year=2026,
        month=1,
        user_id=1
    )
    rep_db.commit()
    assert je_eom is not None

    # 2. Posting transaksi Februari 2026 (belum ditutup)
    post_entry(
        db=rep_db,
        store_id=1,
        entry_date=date(2026, 2, 10),
        source_type=JournalSourceTypeEnum.EOD_SALES,
        source_ref="EOD-TEST-FEB-01",
        description="Penjualan Harian 10 Feb",
        lines=[
            {"account_code": "1101", "debit": Decimal("5000000.00"), "credit": Decimal("0.00")},
            {"account_code": "4101", "debit": Decimal("0.00"), "credit": Decimal("5000000.00")},
            {"account_code": "5101", "debit": Decimal("3000000.00"), "credit": Decimal("0.00")},
            {"account_code": "1301", "debit": Decimal("0.00"), "credit": Decimal("3000000.00")},
        ],
        created_by=1
    )
    rep_db.commit()

    # 3. Tarik Laporan Perubahan Ekuitas
    eq = get_equity_statement(rep_db, year=2026, store_id=1)
    bs = get_balance_sheet(rep_db, as_of_date=date(2026, 12, 31), store_id=1)
    notes = get_notes_to_financial_statements(rep_db, year=2026, store_id=1)

    # Verifikasi laba tahun berjalan tidak hilang
    assert eq["closed_eom_earnings"] == Decimal("1300000.00")
    assert eq["unclosed_earnings"] == Decimal("2000000.00")
    assert eq["net_income"] == Decimal("3300000.00")

    # ⚡ REGRESI BULAN TERLEWAT / SUDAH DITUTUP EOM:
    # Pastikan Laporan Laba Rugi (get_income_statement) untuk bulan Januari 2026 yang SUDAH ditutup EOM
    # tetap menampilkan nilai penjualan, HPP, beban, dan laba bersih Januari (BUKAN Rp 0)!
    pnl_jan = get_income_statement(rep_db, start_date=date(2026, 1, 1), end_date=date(2026, 1, 31), store_id=1)
    assert pnl_jan["gross_sales"] == Decimal("15000000.00")
    assert pnl_jan["net_sales"] == Decimal("14500000.00")
    assert pnl_jan["cogs"] == Decimal("10000000.00")
    assert pnl_jan["net_income"] == Decimal("1300000.00")

    # Dan Laba Rugi kumulatif Jan-Feb 2026 menampilkan total Jan + Feb (1.3jt + 2jt = 3.3jt)
    pnl_ytd = get_income_statement(rep_db, start_date=date(2026, 1, 1), end_date=date(2026, 2, 28), store_id=1)
    assert pnl_ytd["net_income"] == Decimal("3300000.00")

    assert eq["beginning_equity"] == Decimal("220000000.00")
    assert eq["withdrawals"] == Decimal("1000000.00")
    assert eq["ending_equity"] == Decimal("222300000.00")

    # Invarian kesetaraan ekuitas terhadap neraca dan rekonsiliasi CALK
    assert eq["ending_equity"] == bs["equity"]["total_equity"]
    assert notes["integrity_checks"]["equity_reconciled"] is True
    assert notes["integrity_checks"]["balance_sheet_balanced"] is True


def test_cash_flow_statement_direct_method(rep_db):
    """
    Uji Arus Kas Metode Langsung:
    Kas & Setara Kas Awal = 150.000.000 (Kas 50jt + Bank 100jt)
    Aktivitas Operasi:
    - Penerimaan Penjualan = 14.500.000
    - Beban Operasional = 3.000.000
    - Arus Kas Operasi = 11.500.000
    Aktivitas Pendanaan:
    - Prive Pemilik = -1.000.000
    Kenaikan Bersih Kas = 11.500.000 - 1.000.000 = 10.500.000
    Saldo Kas Akhir = 150.000.000 + 10.500.000 = 160.500.000
    """
    cf = get_cash_flow_statement(
        db=rep_db,
        start_date=date(2026, 1, 1),
        end_date=date(2026, 1, 31),
        store_id=1
    )

    assert cf["beginning_cash"] == Decimal("150000000.00")
    assert cf["operating_activities"]["net_cash"] == Decimal("11500000.00")
    assert cf["net_change_in_cash"] == Decimal("10500000.00")
    assert cf["ending_cash"] == Decimal("160500000.00")


def test_notes_to_financial_statements(rep_db):
    """Catatan Atas Laporan Keuangan (CALK) harus memuat rincian dan hasil uji integritas."""
    from unittest.mock import patch
    import app.services.financial_report_service as frs

    with patch.object(frs, "get_income_statement", wraps=frs.get_income_statement) as spy_income:
        notes = get_notes_to_financial_statements(rep_db, year=2026, store_id=1)
        # Memastikan get_income_statement hanya dieksekusi 1 kali (bukan ganda/berulang)
        assert spy_income.call_count == 1

    assert "policies" in notes
    assert "Moving Average" in notes["policies"]["costing_method"]

    assert notes["cash_and_equivalents"]["total"] == Decimal("160500000.00")
    assert notes["integrity_checks"]["balance_sheet_balanced"] is True
    assert notes["integrity_checks"]["balance_sheet_discrepancy"] == Decimal("0.00")
    assert len(notes["adjustments_and_corrections"]) >= 1


def test_financial_api_endpoints(rep_db):
    """Menguji seluruh endpoint router /api/financial via TestClient."""
    from app.auth import get_current_user
    from fastapi import Depends
    from sqlalchemy.orm import Session

    admin_user_id = rep_db.query(User.id).filter(User.username == "admin_rep").scalar()

    def override_get_current_user(db: Session = Depends(get_db)):
        return db.query(User).filter(User.id == admin_user_id).first()

    app.dependency_overrides[get_db] = lambda: rep_db
    app.dependency_overrides[get_current_user] = override_get_current_user

    client = TestClient(app)

    # 1. GET /api/financial/coa
    r_coa = client.get("/api/financial/coa")
    assert r_coa.status_code == 200
    assert len(r_coa.json()) >= 31

    # 1.a. POST /api/financial/coa (Tambah Akun Kustom & Validasi)
    r_new = client.post("/api/financial/coa", json={
        "code": "6199",
        "name": "Beban Operasional Khusus",
        "account_type": "BEBAN",
        "normal_balance": "DEBIT",
        "report_group": "Beban Operasional",
        "is_cash": False,
        "parent_code": "6101"
    })
    assert r_new.status_code == 200
    new_acc_id = r_new.json()["id"]
    assert r_new.json()["code"] == "6199"
    assert r_new.json()["is_system"] is False

    # 1.b. Validasi duplikat kode (400)
    r_dup = client.post("/api/financial/coa", json={
        "code": "6199",
        "name": "Duplikat",
        "account_type": "BEBAN",
        "normal_balance": "DEBIT",
        "report_group": "Beban Operasional"
    })
    assert r_dup.status_code == 400
    assert "sudah ada" in r_dup.json()["error"]["message"]

    # 1.c. Validasi string kosong / blank (400)
    r_blank = client.post("/api/financial/coa", json={
        "code": "   ",
        "name": "   ",
        "account_type": "BEBAN",
        "normal_balance": "DEBIT",
        "report_group": "   "
    })
    assert r_blank.status_code == 400

    # 1.d. Validasi parent_code tidak ditemukan (400)
    r_inv_parent = client.post("/api/financial/coa", json={
        "code": "6198",
        "name": "Anak Tanpa Induk",
        "account_type": "BEBAN",
        "normal_balance": "DEBIT",
        "report_group": "Beban Operasional",
        "parent_code": "9999"
    })
    assert r_inv_parent.status_code == 400

    # 1.e. PUT /api/financial/coa/{id} (Update Akun Kustom)
    r_upd = client.put(f"/api/financial/coa/{new_acc_id}", json={
        "name": "Beban Operasional Khusus Update",
        "report_group": "Beban Lain-lain"
    })
    assert r_upd.status_code == 200
    assert r_upd.json()["name"] == "Beban Operasional Khusus Update"
    assert r_upd.json()["report_group"] == "Beban Lain-lain"

    # 1.f. Proteksi akun sistem: tidak boleh ubah is_cash & is_active (400)
    acc_1101 = next(a for a in r_coa.json() if a["code"] == "1101")
    r_prot_cash = client.put(f"/api/financial/coa/{acc_1101['id']}", json={"is_cash": False})
    assert r_prot_cash.status_code == 400
    assert "tidak boleh diubah" in r_prot_cash.json()["error"]["message"]

    r_prot_active = client.put(f"/api/financial/coa/{acc_1101['id']}", json={"is_active": False})
    assert r_prot_active.status_code == 400
    assert "tidak boleh dinonaktifkan" in r_prot_active.json()["error"]["message"]

    # 1.g. Proteksi hapus akun sistem (400)
    r_del_sys = client.delete(f"/api/financial/coa/{acc_1101['id']}")
    assert r_del_sys.status_code == 400

    # 1.h. Sukses hapus akun kustom tanpa transaksi (200)
    r_del = client.delete(f"/api/financial/coa/{new_acc_id}")
    assert r_del.status_code == 200

    # 2. GET /api/financial/trial-balance
    r_tb = client.get("/api/financial/trial-balance?store_id=1&as_of=2026-01-31")
    assert r_tb.status_code == 200
    data_tb = r_tb.json()
    assert data_tb["is_balanced"] is True

    # 3. GET /api/financial/reports/balance-sheet
    r_bs = client.get("/api/financial/reports/balance-sheet?store_id=1&as_of=2026-01-31")
    assert r_bs.status_code == 200
    data_bs = r_bs.json()
    assert data_bs["is_balanced"] is True
    assert float(data_bs["discrepancy"]) == 0.0

    # 4. GET /api/financial/reports/income-statement
    r_is = client.get("/api/financial/reports/income-statement?store_id=1&start_date=2026-01-01&end_date=2026-01-31")
    assert r_is.status_code == 200
    data_is = r_is.json()
    assert float(data_is["net_income"]) == 1300000.0
    # Periode Januari 2026 adalah sebelum tanggal aktivasi migrasi (Oktober 2026), maka estimasi aktif:
    assert data_is["is_costing_estimated"] is True
    assert data_is["costing_disclaimer"] is not None
    assert "Moving Average Costing" in data_is["costing_disclaimer"]

    # 5. GET /api/financial/reports/equity
    r_eq = client.get("/api/financial/reports/equity?store_id=1&year=2026")
    assert r_eq.status_code == 200
    data_eq = r_eq.json()
    assert float(data_eq["ending_equity"]) == 220300000.0

    # 6. GET /api/financial/reports/cash-flow
    r_cf = client.get("/api/financial/reports/cash-flow?store_id=1&start_date=2026-01-01&end_date=2026-01-31")
    assert r_cf.status_code == 200
    data_cf = r_cf.json()
    assert float(data_cf["ending_cash"]) == 160500000.0

    # 7. GET /api/financial/reports/notes
    r_nt = client.get("/api/financial/reports/notes?store_id=1&year=2026")
    assert r_nt.status_code == 200
    data_nt = r_nt.json()
    assert data_nt["integrity_checks"]["balance_sheet_balanced"] is True
    assert data_nt["costing_bootstrap_note"] is not None
    assert "MIG-127" in data_nt["costing_bootstrap_note"]

    # 8. POST /api/accounting/journals/manual (Delegasi konsisten ke financial_router)
    r_acct_manual = client.post(
        "/api/accounting/journals/manual",
        json={
            "store_id": 1,
            "entry_date": "2026-01-20",
            "description": "Uji Konsistensi Delegasi Manual Jurnal",
            "lines": [
                {"account_code": "1101", "debit": 50000.0, "credit": 0.0},
                {"account_code": "4101", "debit": 0.0, "credit": 50000.0}
            ]
        }
    )
    assert r_acct_manual.status_code == 200
    assert r_acct_manual.json()["entry_no"].startswith("JE-1-")

    # 9. POST /api/financial/journal (Manual Journal dengan source_ref & line description)
    r_fin_manual = client.post(
        "/api/financial/journal",
        json={
            "store_id": 1,
            "entry_date": "2026-01-21",
            "source_ref": "REF-CUSTOM-12345",
            "description": "Koreksi Pembukuan Penyesuaian",
            "lines": [
                {"account_code": "1101", "debit": 250000.0, "credit": 0.0, "description": "Baris Debit Kas"},
                {"account_code": "4101", "debit": 0.0, "credit": 250000.0, "description": "Baris Kredit Penjualan"}
            ]
        }
    )
    assert r_fin_manual.status_code == 200
    res_entry = r_fin_manual.json()
    assert res_entry["source_ref"] == "REF-CUSTOM-12345"
    assert res_entry["lines"][0]["description"] == "Baris Debit Kas"
    assert res_entry["lines"][1]["description"] == "Baris Kredit Penjualan"

    # 10. Validasi Store ID invalid -> 400
    r_bad_store = client.post(
        "/api/financial/journal",
        json={
            "store_id": 99999,
            "entry_date": "2026-01-21",
            "description": "Store Invalid",
            "lines": [
                {"account_code": "1101", "debit": 10000.0, "credit": 0.0},
                {"account_code": "4101", "debit": 0.0, "credit": 10000.0}
            ]
        }
    )
    assert r_bad_store.status_code == 400
    assert "tidak ditemukan" in r_bad_store.json()["error"]["message"]

    # 11. Validasi Jurnal Tidak Seimbang (D != K) -> 400
    r_unbal = client.post(
        "/api/financial/journal",
        json={
            "store_id": 1,
            "entry_date": "2026-01-21",
            "description": "Tidak Seimbang",
            "lines": [
                {"account_code": "1101", "debit": 10000.0, "credit": 0.0},
                {"account_code": "4101", "debit": 0.0, "credit": 5000.0}
            ]
        }
    )
    assert r_unbal.status_code == 400

    # Bersihkan dependency overrides
    app.dependency_overrides.clear()


def test_costing_estimation_disclaimer_and_cutover(rep_db):
    """
    ⚡ Uji Temuan #2: Transparansi Estimasi HPP Transaksi Historis.
    Memverifikasi:
    1. Jika start_date < cutover_date: is_costing_estimated = True, disclaimer disertakan.
    2. Jika start_date >= cutover_date: is_costing_estimated = False, disclaimer None.
    3. Membaca applied_at dari schema_migrations secara dinamis.
    """
    from sqlalchemy import text
    from app.services.financial_report_service import get_costing_cutover_date

    # 1. Pastikan tabel schema_migrations mencatat tanggal cutover spesifik
    rep_db.execute(text("""
        CREATE TABLE IF NOT EXISTS schema_migrations (
            version VARCHAR(50) PRIMARY KEY,
            description VARCHAR(255) NULL,
            applied_at DATETIME DEFAULT CURRENT_TIMESTAMP
        );
    """))
    rep_db.execute(text("""
        INSERT OR REPLACE INTO schema_migrations (version, description, applied_at)
        VALUES ('MIG-127', 'Bootstrap Moving Average Costs', '2026-06-15 10:00:00');
    """))
    rep_db.commit()

    cutover = get_costing_cutover_date(rep_db)
    assert cutover == date(2026, 6, 15)

    # 2. Kasus A: Periode sebelum cutover (Januari 2026) -> Estimasi HPP aktif
    pnl_old = get_income_statement(
        db=rep_db,
        start_date=date(2026, 1, 1),
        end_date=date(2026, 1, 31),
        store_id=1
    )
    assert pnl_old["is_costing_estimated"] is True
    assert pnl_old["costing_cutover_date"] == date(2026, 6, 15)
    assert pnl_old["costing_disclaimer"] is not None
    assert "15/06/2026" in pnl_old["costing_disclaimer"]

    # 3. Kasus B: Periode setelah cutover (Juli 2026) -> Estimasi HPP nonaktif (angka riil moving average)
    pnl_new = get_income_statement(
        db=rep_db,
        start_date=date(2026, 7, 1),
        end_date=date(2026, 7, 31),
        store_id=1
    )
    assert pnl_new["is_costing_estimated"] is False
    assert pnl_new["costing_cutover_date"] == date(2026, 6, 15)
    assert pnl_new["costing_disclaimer"] is None

    # 4. Kasus C: Catatan Atas Laporan Keuangan (CALK) memuat tanggal cutover & catatan bootstrap
    notes = get_notes_to_financial_statements(db=rep_db, year=2026, store_id=1)
    assert notes["costing_cutover_date"] == date(2026, 6, 15)
    assert "15/06/2026" in notes["costing_bootstrap_note"]
    assert "MIG-127" in notes["policies"]["costing_bootstrap_note"]


def test_cash_flow_statement_eager_loading_no_n_plus_one(rep_db):
    """Memastikan JournalEntry.lines dan JournalLine.account di-eager-load tanpa N+1 query."""
    from sqlalchemy import event
    queries = []

    def before_cursor_execute(conn, cursor, statement, parameters, context, executemany):
        queries.append(statement)

    event.listen(rep_db.bind, "before_cursor_execute", before_cursor_execute)
    try:
        cf = get_cash_flow_statement(
            db=rep_db,
            start_date=date(2026, 1, 1),
            end_date=date(2026, 1, 31),
            store_id=1
        )
        assert cf["ending_cash"] == Decimal("160500000.00")
        # Tanpa eager loading, setiap journal entry dan setiap barisnya akan memicu lazy query terpisah.
        # Dengan selectinload + joinedload, jumlah query tetap konstan (<= 6 query).
        assert len(queries) <= 6, f"Terjadi {len(queries)} query, kemungkinan N+1 belum teratasi!"
    finally:
        event.remove(rep_db.bind, "before_cursor_execute", before_cursor_execute)


def test_cash_flow_purchase_return_cash_inflow_reconciles_balance_sheet(rep_db):
    """DB-15: Retur pembelian tunai (D Kas 1101, K Persediaan 1301) harus menambah kas bersih di Arus Kas."""
    post_entry(
        db=rep_db,
        store_id=1,
        entry_date=date(2026, 1, 28),
        source_type=JournalSourceTypeEnum.PURCHASE_RETURN,
        source_ref="RET-CASH-TEST-01",
        description="Retur pembelian tunai dari supplier",
        lines=[
            {"account_code": "1101", "debit": Decimal("500000.00"), "credit": Decimal("0.00")},
            {"account_code": "1301", "debit": Decimal("0.00"), "credit": Decimal("500000.00")},
        ],
        created_by=1
    )
    rep_db.commit()

    cf = get_cash_flow_statement(rep_db, start_date=date(2026, 1, 1), end_date=date(2026, 1, 31), store_id=1)
    bs = get_balance_sheet(rep_db, as_of_date=date(2026, 1, 31), store_id=1)
    cash_bs = sum(
        (item["amount"] for item in bs["assets"]["current_assets"] if item["code"] in ("1101", "1102", "1103")),
        Decimal("0.00")
    )
    assert cf["ending_cash"] == Decimal("161000000.00")
    assert cf["ending_cash"] == cash_bs


