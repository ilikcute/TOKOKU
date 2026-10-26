import pytest
import tkinter as tk
from decimal import Decimal
from unittest.mock import MagicMock, patch

from desktop.views.accounting_ap_view import AccountingAPView, APDetailModal
from desktop.views.accounting_ar_view import AccountingARView, ARDetailModal
from desktop.views.accounting_installment_modal import InstallmentPaymentModal


@pytest.fixture(scope="module")
def root_tk(session_main_window):
    yield session_main_window



def test_accounting_ap_view_instantiation(root_tk):
    view = AccountingAPView(root_tk)
    assert view is not None
    assert hasattr(view, "tree")
    assert hasattr(view, "cb_status")
    assert hasattr(view, "cb_supp")
    assert hasattr(view, "load_data")

    # Test dummy data rendering
    sample_ap = [
        {
            "id": 1,
            "payable_no": "AP-TEST-001",
            "invoice_date": "2026-08-31",
            "supplier_id": 1,
            "supplier_name": "PT Sumber Alfaria Tbk",
            "due_date": "2026-09-30",
            "days_until_due": 30,
            "total_amount": 1500000.0,
            "paid_amount": 500000.0,
            "remaining_amount": 1000000.0,
            "status": "PARTIAL",
            "created_by": "Admin",
            "installments": [
                {
                    "installment_no": "CK-AP-20260831-0001",
                    "payment_date": "2026-08-31 10:00:00",
                    "amount": 500000.0,
                    "discount_amount": 0.0,
                    "payment_method": "TRANSFER",
                    "bank_name": "BCA",
                    "reference_no": "TRX-BCA-9988",
                    "notes": "Cicilan 1"
                }
            ]
        }
    ]
    view.payables_list = sample_ap
    view._render_table()
    children = view.tree.get_children()
    assert len(children) == 1
    vals = view.tree.item(children[0], "values")
    assert "AP-TEST-001" in vals[1]
    assert "PT Sumber Alfaria Tbk" in vals[3]


def test_accounting_ar_view_instantiation(root_tk):
    view = AccountingARView(root_tk)
    assert view is not None
    assert hasattr(view, "tree")
    assert hasattr(view, "cb_status")
    assert hasattr(view, "cb_cust")
    assert hasattr(view, "load_data")

    # Test dummy data rendering
    sample_ar = [
        {
            "id": 1,
            "receivable_no": "AR-TRX-20260831-0001",
            "transaction_date": "2026-08-31",
            "customer_id": 1,
            "customer_name": "Bpk. Hendra Kurniawan",
            "due_date": "2026-09-14",
            "days_until_due": 14,
            "total_amount": 750000.0,
            "paid_amount": 250000.0,
            "remaining_amount": 500000.0,
            "status": "PARTIAL",
            "created_by": "Kasir 1",
            "installments": [
                {
                    "installment_no": "CR-AR-20260831-0001",
                    "payment_date": "2026-08-31 11:30:00",
                    "amount": 250000.0,
                    "discount_amount": 0.0,
                    "penalty_amount": 0.0,
                    "payment_method": "CASH",
                    "reference_no": "-",
                    "notes": "Setoran Kasir Pertama"
                }
            ]
        }
    ]
    view.receivables_list = sample_ar
    view._render_table()
    children = view.tree.get_children()
    assert len(children) == 1
    vals = view.tree.item(children[0], "values")
    assert "AR-TRX-20260831-0001" in vals[1]
    assert "Bpk. Hendra Kurniawan" in vals[3]


def test_ap_detail_modal_instantiation(root_tk):
    sample_ap = {
        "id": 1,
        "payable_no": "AP-TEST-001",
        "invoice_date": "2026-08-31",
        "supplier_name": "PT Sumber Alfaria Tbk",
        "due_date": "2026-09-30",
        "total_amount": 1500000.0,
        "paid_amount": 500000.0,
        "remaining_amount": 1000000.0,
        "status": "PARTIAL",
        "notes": "Faktur Tempo 30 Hari",
        "installments": [
            {
                "installment_no": "CK-AP-20260831-0001",
                "payment_date": "2026-08-31 10:00:00",
                "amount": 500000.0,
                "discount_amount": 0.0,
                "payment_method": "TRANSFER",
                "bank_name": "BCA",
                "reference_no": "TRX-BCA-9988",
                "notes": "Cicilan 1"
            }
        ]
    }
    modal = APDetailModal(root_tk, sample_ap)
    assert modal is not None
    assert hasattr(modal, "tree_inst")
    modal.destroy()


def test_ar_detail_modal_instantiation(root_tk):
    sample_ar = {
        "id": 1,
        "receivable_no": "AR-TRX-20260831-0001",
        "transaction_date": "2026-08-31",
        "customer_name": "Bpk. Hendra Kurniawan",
        "due_date": "2026-09-14",
        "total_amount": 750000.0,
        "paid_amount": 250000.0,
        "remaining_amount": 500000.0,
        "status": "PARTIAL",
        "notes": "Kredit Pelanggan Toko",
        "installments": [
            {
                "installment_no": "CR-AR-20260831-0001",
                "payment_date": "2026-08-31 11:30:00",
                "amount": 250000.0,
                "discount_amount": 0.0,
                "penalty_amount": 0.0,
                "payment_method": "CASH",
                "reference_no": "-",
                "notes": "Setoran Kasir Pertama"
            }
        ]
    }
    modal = ARDetailModal(root_tk, sample_ar)
    assert modal is not None
    assert hasattr(modal, "tree_inst")
    modal.destroy()


def test_installment_payment_modal_instantiation_and_validation(root_tk):
    sample_ap = {
        "id": 1,
        "payable_no": "AP-TEST-001",
        "supplier_name": "PT Mitra Logistik",
        "total_amount": 1000000.50,
        "paid_amount": 0.0,
        "return_deduction_amount": 250000.0,
        "remaining_amount": 750000.50,
        "due_date": "2026-09-30"
    }
    modal = InstallmentPaymentModal(root_tk, sample_ap, mode="AP")
    assert modal is not None
    # Cents are preserved (not truncated to 750000)
    assert modal.ent_amount.get() == "750000.5"
    assert modal.cb_method.get() == "CASH"

    # Test full amount shortcut helper preserves cents
    modal._set_full_amount(500000.75)
    assert modal.ent_amount.get() == "500000.75"
    modal.destroy()


def test_accounting_ledger_view_active_filters(root_tk):
    view = AccountingAPView(root_tk)
    view.party_list = [{"id": 42, "name": "PT Pangan Utama"}]

    # Filter status UNPAID
    view.cb_status.set("BELUM LUNAS")
    view.cb_supp.set("PT Pangan Utama")
    filters = view._get_active_filters()

    assert filters["status"] == "UNPAID"
    assert filters["is_overdue"] is None
    assert filters["supplier_id"] == 42

    # Filter JATUH TEMPO
    view.cb_status.set("JATUH TEMPO")
    filters_overdue = view._get_active_filters()
    assert filters_overdue["status"] is None
    assert filters_overdue["is_overdue"] is True

