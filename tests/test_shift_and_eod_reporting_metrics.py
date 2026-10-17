import pytest
from decimal import Decimal
from desktop.receipt_formatter import ReceiptFormatter

def test_format_x_report_contains_all_requested_metrics():
    x_data = {
        "store_name": "TOKOKU RETAIL",
        "shift_number": 1,
        "register_no": "POS-01",
        "cashier_name": "Kasir Satu",
        "start_time": "2026-10-17 08:00:00",
        "end_time": "2026-10-17 16:00:00",
        "total_transactions": 25,
        "total_gross_sales": 3500000.0,
        "total_discount": 100000.0,
        "total_net_sales": 3400000.0,
        "total_cogs": 2400000.0,
        "gross_margin": 1000000.0,
        "gross_margin_pct": 29.41,
        "net_margin": 950000.0,
        "net_margin_pct": 27.94,
        "total_tax": 340000.0,
        "apc": 136000.0,
        "initial_float": 100000.0,
        "total_cash_sales": 2000000.0,
        "total_qris_sales": 1000000.0,
        "total_debit_sales": 400000.0,
        "total_credit_sales": 0.0,
        "grand_total_sales": 3400000.0,
        "expected_cash_in_drawer": 2050000.0,
        "actual_cash_counted": 2050000.0,
        "discrepancy": 0.0,
        "expenses": 50000.0,
    }

    slip = ReceiptFormatter.format_x_report(x_data, width=38)

    assert "RINGKASAN PENJUALAN & LABA" in slip
    assert "Total Struk" in slip
    assert "25 Struk" in slip
    assert "Penjualan Gross" in slip
    assert "Total Net" in slip
    assert "Penjualan HPP" in slip
    assert "Gross Margin" in slip
    assert "Net Margin" in slip
    assert "PPN Keluaran" in slip
    assert "Sales Rata2 / APC" in slip


def test_format_z_report_contains_all_metrics_and_per_station_detail():
    z_data = {
        "store_name": "TOKOKU RETAIL",
        "closing_no": "Z-EOD-1-20261017",
        "closing_date": "2026-10-17",
        "closed_by": "Supervisor Toko",
        "status": "LOCKED",
        "total_shifts_processed": 3,
        "total_transactions": 50,
        "total_gross_sales": 7500000.0,
        "total_discount": 200000.0,
        "total_net_sales": 7300000.0,
        "total_cogs": 5100000.0,
        "gross_margin": 2200000.0,
        "gross_margin_pct": 30.14,
        "net_margin": 2100000.0,
        "net_margin_pct": 28.77,
        "total_tax": 730000.0,
        "apc": 146000.0,
        "grand_total_sales": 7300000.0,
        "total_cash": 4500000.0,
        "total_qris": 1800000.0,
        "total_debit": 1000000.0,
        "total_credit": 0.0,
        "total_cash_float": 300000.0,
        "total_expenses": 100000.0,
        "total_other_income": 0.0,
        "total_discrepancy": 0.0,
        "station_breakdown": [
            {
                "register_no": "POS-01",
                "total_shifts": 2,
                "total_transactions": 30,
                "total_sales": 4500000.0,
                "total_cogs": 3150000.0,
                "gross_margin": 1350000.0,
                "apc": 150000.0,
            },
            {
                "register_no": "POS-02",
                "total_shifts": 1,
                "total_transactions": 20,
                "total_sales": 2800000.0,
                "total_cogs": 1950000.0,
                "gross_margin": 850000.0,
                "apc": 140000.0,
            }
        ]
    }

    slip = ReceiptFormatter.format_z_report(z_data, width=38)

    assert "RINGKASAN PENJUALAN & LABA" in slip
    assert "Total Struk" in slip
    assert "50 Struk" in slip
    assert "Penjualan Gross" in slip
    assert "Total Net" in slip
    assert "Penjualan HPP" in slip
    assert "Gross Margin" in slip
    assert "Net Margin" in slip
    assert "PPN Keluaran" in slip
    assert "Sales Rata2 / APC" in slip
    assert "DETAIL PER STATION (POS)" in slip
    assert "[POS-01]" in slip
    assert "[POS-02]" in slip
    assert "30 Struk" in slip
    assert "20 Struk" in slip
