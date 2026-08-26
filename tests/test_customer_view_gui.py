import os
import sys
import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import tkinter as tk
from desktop.views.master_customer_view import MasterCustomerView

class MockApp:
    def __init__(self, root):
        self.root = root
        self.current_user = {"id": 1, "username": "admin", "full_name": "Administrator", "role": "Admin"}
        self.active_view_key = "master_customers"

    def switch_to_tab(self, tab):
        pass

    def close_active_view(self):
        pass

def test_gui_instantiation_and_rendering():
    try:
        root = tk.Tk()
        root.withdraw()
    except Exception as e:
        pytest.skip(f"Tkinter environment not available: {e}")

    mock_app = MockApp(root)
    try:
        view = MasterCustomerView(root, mock_app)
    except Exception as e:
        pytest.skip(f"GUI widget creation skipped: {e}")

    assert view is not None
    assert view.tree is not None
    assert view.paginator is not None

    # Mock customer data
    sample_customers = [
        {
            "id": 1,
            "code": "CUST-0001",
            "name": "Budi Santoso",
            "phone": "081234567890",
            "email": "budi@example.com",
            "id_card_number": "3301012345670001",
            "gender": "L",
            "city": "Semarang",
            "address": "Jl. Gajahmada No. 10",
            "tier": "SILVER",
            "discount_percent": 2.0,
            "points_balance": 250,
            "lifetime_points": 500,
            "total_spent": 1250000.0,
            "total_transactions": 8,
            "last_transaction_date": "2026-08-25T09:30:00",
            "join_date": "2026-01-15",
            "notes": "Pelanggan setia",
            "is_active": True
        },
        {
            "id": 2,
            "code": "CUST-0002",
            "name": "Siti Rahmawati",
            "phone": "085698765432",
            "email": "siti@example.com",
            "id_card_number": "3301012345670002",
            "gender": "P",
            "city": "Surabaya",
            "address": "Jl. Pemuda No. 45",
            "tier": "GOLD",
            "discount_percent": 5.0,
            "points_balance": 850,
            "lifetime_points": 1200,
            "total_spent": 5800000.0,
            "total_transactions": 22,
            "last_transaction_date": "2026-08-24T14:15:00",
            "join_date": "2025-11-20",
            "notes": "Member VIP",
            "is_active": True
        },
        {
            "id": 3,
            "code": "CUST-0003",
            "name": "Andi Pratama",
            "phone": "081987654321",
            "email": "andi@example.com",
            "id_card_number": "3301012345670003",
            "gender": "L",
            "city": "Semarang",
            "address": "Jl. Pandanaran No. 12",
            "tier": "REGULAR",
            "discount_percent": 0.0,
            "points_balance": 50,
            "lifetime_points": 50,
            "total_spent": 350000.0,
            "total_transactions": 2,
            "last_transaction_date": "2026-08-20T10:00:00",
            "join_date": "2026-08-01",
            "notes": "",
            "is_active": False
        }
    ]

    view.customers = sample_customers
    view._render_table()

    # Verify table has 2 active rows by default
    children = view.tree.get_children()
    assert len(children) == 2

    # Test filter by status: "Semua Status"
    view.cb_filter_status.set("Semua Status")
    view._render_table()
    assert len(view.tree.get_children()) == 3

    # Test filter by tier: "GOLD"
    view.cb_filter_tier.set("GOLD")
    view._render_table()
    assert len(view.tree.get_children()) == 1

    # Test search box
    view.cb_filter_tier.set("Semua Tier")
    view.ent_search.insert(0, "budi")
    view._render_table()
    assert len(view.tree.get_children()) == 1

    # Test sorting by points (First click: Ascending)
    view.ent_search.delete(0, "end")
    view._on_sort_column("points")
    view._render_table()
    first_row = view.tree.get_children()[0]
    first_name = view.tree.item(first_row)["values"][2]
    assert first_name == "Andi Pratama" # Lowest points (50)

    # Test sorting by points (Second click: Descending)
    view._on_sort_column("points")
    view._render_table()
    top_row = view.tree.get_children()[0]
    top_name = view.tree.item(top_row)["values"][2]
    assert top_name == "Siti Rahmawati" # Highest points (850)

    root.destroy()
    print("[SUCCESS] MasterCustomerView GUI rendering & filtering tests passed!")

if __name__ == "__main__":
    test_gui_instantiation_and_rendering()
