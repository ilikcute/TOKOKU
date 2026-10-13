import pytest
from datetime import datetime, date
from decimal import Decimal
from sqlalchemy.orm import Session

from app.database import SessionLocal, engine
from app.models import (
    Base, User, Role, WarehouseStore, ShiftLog, CashMovement, Transaction,
    TransactionDetail, Product, DailyClosing, ShiftStatusEnum, CashMovementEnum,
    ClosingStatusEnum
)
from desktop.receipt_formatter import ReceiptFormatter, format_rupiah_decimal

def test_cash_movement_reconciliation_flow():
    db: Session = SessionLocal()
    try:
        # 1. Setup Test Store & User
        store = db.query(WarehouseStore).first()
        if not store:
            store = WarehouseStore(code="T01", name="TOKOKU Test Store", address="Semarang")
            db.add(store)
            db.commit()
            db.refresh(store)

        user = db.query(User).first()
        assert user is not None

        # Auto close any existing open shifts
        db.query(ShiftLog).filter(ShiftLog.user_id == user.id, ShiftLog.status == ShiftStatusEnum.OPEN).update(
            {"status": ShiftStatusEnum.CLOSED, "end_time": datetime.now()}
        )
        db.commit()

        # 2. Open Shift with Float Rp 100.000
        test_shift = ShiftLog(
            shift_number="Shift Test 1",
            register_no="POS-01",
            store_id=store.id,
            user_id=user.id,
            start_time=datetime.now(),
            initial_cash_float=Decimal("100000.00"),
            total_cash_sales=Decimal("250000.00"), # Simulated cash sales
            total_qris_sales=Decimal("50000.00"),
            status=ShiftStatusEnum.OPEN
        )
        db.add(test_shift)
        db.commit()
        db.refresh(test_shift)

        # 3. Add Expense / Kas Keluar: Listrik Rp 25.000 (KK-...)
        exp_mov = CashMovement(
            shift_id=test_shift.id,
            movement_type=CashMovementEnum.EXPENSE,
            amount=Decimal("25000.00"),
            category="💡 Pembayaran Listrik PLN / Token Listrik",
            voucher_no=f"KK-{datetime.now().strftime('%Y%m%d')}-0001",
            person_in_charge="Petugas PLN",
            notes="Token listrik kasir",
            created_by=user.id
        )
        db.add(exp_mov)

        # 4. Add Other Income / Kas Masuk: Sewa Teras Rp 50.000 (KM-...)
        inc_mov = CashMovement(
            shift_id=test_shift.id,
            movement_type=CashMovementEnum.OTHER_INCOME,
            amount=Decimal("50000.00"),
            category="🏪 Pemasukan Sewa Teras / Lapak Depan Toko",
            voucher_no=f"KM-{datetime.now().strftime('%Y%m%d')}-0001",
            person_in_charge="Bpk. Agus (Penyewa Teras)",
            notes="Sewa teras bulan ini",
            created_by=user.id
        )
        db.add(inc_mov)

        # 5. Add Cash Drop: Setor Brankas Rp 100.000 (CD-...)
        drop_mov = CashMovement(
            shift_id=test_shift.id,
            movement_type=CashMovementEnum.CASH_DROP,
            amount=Decimal("100000.00"),
            category="CASH_DROP",
            voucher_no=f"CD-{datetime.now().strftime('%Y%m%d')}-0001",
            person_in_charge="Kasir Utama",
            notes="Setoran brankas tengah shift",
            created_by=user.id
        )
        db.add(drop_mov)
        db.commit()

        # 6. Verify Expected Drawer Cash Formula
        # Float (100.000) + Cash Sales (250.000) + Other Income (50.000) - Expense (25.000) - Cash Drop (100.000) = 275.000
        expected_cash = (
            Decimal(str(test_shift.initial_cash_float))
            + Decimal(str(test_shift.total_cash_sales))
            + Decimal("50000.00") # other_incomes
            - Decimal("25000.00") # expenses
            - Decimal("100000.00") # cash_drops
        )
        assert expected_cash == Decimal("275000.00")

        # 7. Close Shift with Physical Cash Count Rp 275.000 (Balanced / Pas)
        actual_counted = Decimal("275000.00")
        discrepancy = actual_counted - expected_cash
        assert discrepancy == Decimal("0.00")

        test_shift.end_time = datetime.now()
        test_shift.expected_cash_end = float(expected_cash)
        test_shift.actual_cash_counted = float(actual_counted)
        test_shift.discrepancy_amount = float(discrepancy)
        test_shift.status = ShiftStatusEnum.CLOSED
        db.commit()

        # 8. Verify Thermal Voucher Generation
        bkk_txt = ReceiptFormatter.format_cash_voucher({
            "store_name": store.name,
            "voucher_no": exp_mov.voucher_no,
            "created_at": str(exp_mov.created_at),
            "shift_number": test_shift.shift_number,
            "register_no": test_shift.register_no,
            "cashier_name": user.full_name,
            "movement_type": "EXPENSE",
            "category": exp_mov.category,
            "person_in_charge": exp_mov.person_in_charge,
            "amount": float(exp_mov.amount),
            "notes": exp_mov.notes
        })
        assert "BUKTI KAS KELUAR (BKK)" in bkk_txt
        assert "KK-" in bkk_txt
        assert "Rp 25.000" in bkk_txt

        bkm_txt = ReceiptFormatter.format_cash_voucher({
            "store_name": store.name,
            "voucher_no": inc_mov.voucher_no,
            "created_at": str(inc_mov.created_at),
            "shift_number": test_shift.shift_number,
            "register_no": test_shift.register_no,
            "cashier_name": user.full_name,
            "movement_type": "OTHER_INCOME",
            "category": inc_mov.category,
            "person_in_charge": inc_mov.person_in_charge,
            "amount": float(inc_mov.amount),
            "notes": inc_mov.notes
        })
        assert "BUKTI KAS MASUK (BKM)" in bkm_txt
        assert "KM-" in bkm_txt
        assert "Rp 50.000" in bkm_txt

        # 9. Verify X-Report Generation
        x_txt = ReceiptFormatter.format_x_report({
            "store_name": store.name,
            "shift_number": test_shift.shift_number,
            "register_no": test_shift.register_no,
            "cashier_name": user.full_name,
            "start_time": str(test_shift.start_time),
            "end_time": str(test_shift.end_time),
            "total_transactions": 5,
            "initial_float": float(test_shift.initial_cash_float),
            "total_cash_sales": float(test_shift.total_cash_sales),
            "total_qris_sales": float(test_shift.total_qris_sales),
            "total_debit_sales": 0.0,
            "total_credit_sales": 0.0,
            "grand_total_sales": 300000.0,
            "float_adds": 0.0,
            "other_incomes": 50000.0,
            "expenses": 25000.0,
            "cash_drops": 100000.0,
            "expected_cash_in_drawer": 275000.0,
            "actual_cash_counted": 275000.0,
            "discrepancy": 0.0
        })
        assert "LAPORAN TUTUP SHIFT (X-REPORT)" in x_txt
        assert "Penerimaan Lain" in x_txt
        assert "Beban Operasional" in x_txt
        assert "Rp 275.000" in x_txt

        print("\n=== CASH MOVEMENT RECONCILIATION TEST PASSED SUCCESSFULLY ===")

    finally:
        db.close()


def test_concurrent_cash_movements_generate_unique_voucher_no():
    """
    ⚡ CONC-006: Memverifikasi bahwa pencatatan mutasi kas yang terjadi bersamaan
    menghasilkan nomor bukti voucher_no yang unik dan bebas race condition.
    """
    import concurrent.futures
    import time
    from fastapi.testclient import TestClient
    from main import app
    from app.auth import create_access_token

    client = TestClient(app)
    db: Session = SessionLocal()
    try:
        store = db.query(WarehouseStore).first()
        user = db.query(User).filter(User.username == "admin").first()
        token = create_access_token(data={"sub": user.username})
        headers = {"Authorization": f"Bearer {token}"}

        shift = ShiftLog(
            shift_number=f"S-VCH-{int(time.time()*1000)%100000}",
            register_no="POS-CONC",
            store_id=store.id,
            user_id=user.id,
            start_time=datetime.now(),
            initial_cash_float=Decimal("200000.00"),
            total_cash_sales=Decimal("0.00"),
            status=ShiftStatusEnum.OPEN
        )
        db.add(shift)
        db.commit()
        db.refresh(shift)

        payload_1 = {
            "shift_id": shift.id,
            "movement_type": "EXPENSE",
            "amount": 15000.0,
            "category": "Perlengkapan & ATK Toko",
            "person_in_charge": "Kasir 1",
            "notes": "Pembelian lakban coklat"
        }
        payload_2 = {
            "shift_id": shift.id,
            "movement_type": "EXPENSE",
            "amount": 20000.0,
            "category": "Pembelian Plastik Kresek, Lakban & Kertas Thermal",
            "person_in_charge": "Kasir 2",
            "notes": "Pembelian kertas thermal"
        }

        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as executor:
            f1 = executor.submit(client.post, "/api/shifts/cash-movement", json=payload_1, headers=headers)
            f2 = executor.submit(client.post, "/api/shifts/cash-movement", json=payload_2, headers=headers)
            res1 = f1.result()
            res2 = f2.result()

        assert res1.status_code == 200, res1.text
        assert res2.status_code == 200, res2.text

        data1 = res1.json()
        data2 = res2.json()

        v1 = data1["voucher_no"]
        v2 = data2["voucher_no"]

        assert v1 != v2, f"Voucher no bertabrakan! {v1} == {v2}"
        assert v1.startswith("KK-"), f"Voucher 1 harus berawalan KK-: {v1}"
        assert v2.startswith("KK-"), f"Voucher 2 harus berawalan KK-: {v2}"

        # Bersihkan shift uji
        db.query(CashMovement).filter(CashMovement.shift_id == shift.id).delete()
        db.query(ShiftLog).filter(ShiftLog.id == shift.id).delete()
        db.commit()
    finally:
        db.close()


def test_cash_movement_voucher_unique_constraint():
    """
    ⚡ VOUCHER-UNIQUE: Memverifikasi bahwa database menolak insert voucher_no yang duplikat.
    """
    from sqlalchemy.exc import IntegrityError
    import time

    db: Session = SessionLocal()
    try:
        store = db.query(WarehouseStore).first()
        user = db.query(User).filter(User.username == "admin").first()

        shift = ShiftLog(
            shift_number=f"S-UQ-{int(time.time()*1000)%100000}",
            register_no="POS-UQ",
            store_id=store.id,
            user_id=user.id,
            start_time=datetime.now(),
            initial_cash_float=Decimal("100000.00"),
            status=ShiftStatusEnum.OPEN
        )
        db.add(shift)
        db.commit()
        db.refresh(shift)

        dup_voucher_no = f"KK-TEST-DUPLICATE-{int(datetime.now().timestamp()*1000)%100000}"

        m1 = CashMovement(
            shift_id=shift.id,
            movement_type=CashMovementEnum.EXPENSE,
            amount=Decimal("10000.00"),
            category="ATK",
            voucher_no=dup_voucher_no,
            person_in_charge="Kasir A",
            created_by=user.id
        )
        db.add(m1)
        db.commit()

        # Insert record kedua dengan voucher_no yang sama persis
        m2 = CashMovement(
            shift_id=shift.id,
            movement_type=CashMovementEnum.EXPENSE,
            amount=Decimal("20000.00"),
            category="ATK",
            voucher_no=dup_voucher_no,
            person_in_charge="Kasir B",
            created_by=user.id
        )
        db.add(m2)
        with pytest.raises(IntegrityError):
            db.commit()

        db.rollback()

        # Bersihkan
        db.query(CashMovement).filter(CashMovement.shift_id == shift.id).delete()
        db.query(ShiftLog).filter(ShiftLog.id == shift.id).delete()
        db.commit()
    finally:
        db.close()

