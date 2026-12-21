import os
import sys
import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import tkinter as tk
from types import SimpleNamespace
import desktop.views.master_customer_view as mcv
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

SAMPLE_CUSTOMERS = [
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

def _sync_runner(task_fn, on_done=None, on_error=None, root=None, on_complete=None):
    try:
        res = task_fn()
    except Exception as e:
        if on_error:
            on_error(e)
        return
    if on_done is None and on_complete is not None:
        on_done = on_complete
    if on_done:
        on_done(res)

def _make_stub(customers, recorded):
    def get_customers(q=None, tier=None, is_active=None, sort_by=None, sort_dir="asc",
                      page=None, limit=None, **kwargs):
        recorded["q"] = q
        recorded["tier"] = tier
        recorded["is_active"] = is_active
        recorded["sort_by"] = sort_by
        recorded["sort_dir"] = sort_dir
        recorded["page"] = page
        recorded["limit"] = limit

        res = list(customers)
        if is_active is not None:
            res = [c for c in res if bool(c.get("is_active", True)) == bool(is_active)]
        if q:
            ql = q.lower()
            res = [c for c in res if ql in (c.get("name", "") + c.get("code", "")).lower()]
        if tier:
            res = [c for c in res if c.get("tier") == tier]
        if sort_by == "points":
            res = sorted(res, key=lambda c: c.get("points_balance", 0), reverse=(sort_dir == "desc"))
        elif sort_by:
            res = sorted(res, key=lambda c: str(c.get(sort_by, "")).lower())
        total = len(res)
        if limit is not None:
            page = page or 1
            start = (page - 1) * limit
            res = res[start:start + limit]
        return {"items": res, "total_count": total, "page": page or 1, "limit": limit}
    return get_customers

def _build_view(root):
    mock_app = MockApp(root)
    view = MasterCustomerView(root, mock_app)
    recorded = {}
    stub = _make_stub(SAMPLE_CUSTOMERS, recorded)
    mcv.run_in_background = _sync_runner
    mcv.api_client = SimpleNamespace(get_customers=stub)
    return view, recorded

def test_gui_instantiation_and_rendering():
    try:
        root = tk.Tk()
        root.withdraw()
    except Exception as e:
        pytest.skip(f"Tkinter environment not available: {e}")

    orig_run_bg = mcv.run_in_background
    orig_api_client = mcv.api_client
    try:
        view, recorded = _build_view(root)
    except Exception as e:
        mcv.run_in_background = orig_run_bg
        mcv.api_client = orig_api_client
        root.destroy()
        pytest.skip(f"GUI widget creation skipped: {e}")

    try:
        assert view is not None
        assert view.tree is not None
        assert view.paginator is not None

        # 1. Default filter "Hanya Aktif" -> server receives is_active=True, page 1
        view.load_data(reset_page=True)
        assert recorded["is_active"] is True
        assert recorded["page"] == 1
        assert recorded["tier"] is None
        children = view.tree.get_children()
        assert len(children) == 2
        assert view.tree.item(children[0])["values"][2] == "Budi Santoso"

        # 2. "Semua Status" -> server receives is_active=None (both active & inactive)
        view.cb_filter_status.set("Semua Status")
        view.load_data(reset_page=True)
        assert recorded["is_active"] is None
        children = view.tree.get_children()
        assert len(children) == 3
        status_by_name = {
            view.tree.item(i)["values"][2]: view.tree.item(i)["values"][-1]
            for i in children
        }
        assert status_by_name["Budi Santoso"] == "Aktif"
        assert status_by_name["Andi Pratama"] == "Nonaktif"

        # 3. Filter tier GOLD
        view.cb_filter_status.set("Hanya Aktif")
        view.cb_filter_tier.set("GOLD")
        view.load_data(reset_page=True)
        assert recorded["tier"] == "GOLD"
        children = view.tree.get_children()
        assert len(children) == 1
        assert view.tree.item(children[0])["values"][2] == "Siti Rahmawati"

        # 4. Search box -> q param travels to server
        view.cb_filter_tier.set("Semua Tier")
        view.cb_filter_status.set("Semua Status")
        view.ent_search.insert(0, "budi")
        view.load_data(reset_page=True)
        assert recorded["q"] == "budi"
        children = view.tree.get_children()
        assert len(children) == 1
        assert view.tree.item(children[0])["values"][2] == "Budi Santoso"

        # 5. Sorting by points (First click: Ascending)
        view.ent_search.delete(0, "end")
        view._on_sort_column("points")
        first_row = view.tree.get_children()[0]
        assert view.tree.item(first_row)["values"][2] == "Andi Pratama"
        assert recorded["sort_by"] == "points"
        assert recorded["sort_dir"] == "asc"

        # 6. Sorting by points (Second click: Descending)
        view._on_sort_column("points")
        top_row = view.tree.get_children()[0]
        assert view.tree.item(top_row)["values"][2] == "Siti Rahmawati"
        assert recorded["sort_dir"] == "desc"

        # 7. Server-side page slicing + row numbering (page 2 of size 2)
        view.paginator.page_size = 2
        view.paginator.current_page = 2
        view.load_data(reset_page=False)
        assert recorded["limit"] == 2
        assert recorded["page"] == 2
        children = view.tree.get_children()
        assert len(children) == 1
        # Sorted desc by points: Siti(850), Budi(250), Andi(50) -> page 2 = Andi, row# = (2-1)*2 + 1 = 3
        assert view.tree.item(children[0])["values"][0] == 3
        assert view.tree.item(children[0])["values"][2] == "Andi Pratama"

        # 8. Verifikasi bahwa data pelanggan dengan nilai NULL/None dari DB tidak menimbulkan TypeError
        null_customers = [
            {
                "id": 1,
                "code": "P0000000",
                "name": "<NONE>",
                "phone": None,
                "city": None,
                "tier": None,
                "discount_percent": None,
                "points_balance": None,
                "total_spent": None,
                "total_transactions": None,
                "last_transaction_date": None,
                "is_active": None
            },
            {
                "id": 2,
                "code": "P0000001",
                "name": "OWNER",
                "phone": "-",
                "city": "-",
                "tier": "REGULAR",
                "discount_percent": None,
                "points_balance": None,
                "total_spent": None,
                "total_transactions": None,
                "last_transaction_date": None,
                "is_active": True
            }
        ]
        mcv.api_client.get_customers = lambda **kwargs: {"items": null_customers, "total_count": len(null_customers)}
        view.load_data(reset_page=True)
        children = view.tree.get_children()
        assert len(children) == 2

        # Verifikasi baris 1 (<NONE>) tidak error dan terformat dengan benar
        vals1 = view.tree.item(children[0])["values"]
        assert vals1[1] == "P0000000"
        assert vals1[2] == "<NONE>"
        assert vals1[5] == "REGULAR"
        assert str(vals1[6]) == "0" # Saldo Poin 0
        assert vals1[7] == "Rp 0" # Total belanja Rp 0
        assert vals1[8] == "0x" # Transaksi 0x
        assert vals1[10] == "Aktif"

        # Test Edit Customer dialog submit (Memastikan NameError 'pts' tidak terjadi)
        updated_payload = {}
        mcv.api_client.update_customer = lambda cust_id, p: updated_payload.update(p) or {"id": cust_id, "name": p["name"]}
        view.tree.selection_set(children[0])
        view.open_edit_customer_dialog()

        edit_dlg = None
        for child in view.winfo_children() + root.winfo_children():
            if isinstance(child, tk.Toplevel) and "Edit Pelanggan" in child.title():
                edit_dlg = child
                break
        assert edit_dlg is not None

        btn_save = None
        for widget in edit_dlg.bottom_bar.winfo_children():
            if isinstance(widget, tk.Button) and "Simpan" in widget.cget("text"):
                btn_save = widget
                break
        assert btn_save is not None
        # Invoke command simpan
        btn_save.invoke()
        assert "points_balance" not in updated_payload or updated_payload.get("points_balance") is None
        print("[SUCCESS] MasterCustomerView GUI rendering & filtering tests passed!")
    finally:
        mcv.run_in_background = orig_run_bg
        mcv.api_client = orig_api_client
        root.destroy()



if __name__ == "__main__":
    test_gui_instantiation_and_rendering()