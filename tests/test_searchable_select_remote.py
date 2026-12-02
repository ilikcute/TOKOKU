import time
import pytest
import tkinter as tk
from desktop.views.searchable_select import SearchableSelect


def test_searchable_select_remote_search_and_auto_select():
    try:
        root = tk.Tk()
        root.withdraw()
    except tk.TclError:
        pytest.skip("Tkinter display environment not available")

    try:
        selected = []
        remote_called_with = []

        def mock_remote_search(q):
            remote_called_with.append(q)
            if "bintik" in q.lower():
                return [
                    {
                        "id": 999,
                        "barcode": "8997308001",
                        "sku": "SKU-7308",
                        "code": "7308",
                        "name": "S KAKI BABY 3S BINTIK LIPET 7308",
                        "unit": "PCS",
                        "buy_price": 12500,
                    }
                ]
            return []

        sel = SearchableSelect(
            root,
            items=[{"id": 1, "barcode": "111", "name": "Item A", "code": "A"}],
            search_keys=["barcode", "name", "sku", "code"],
            remote_search_fn=mock_remote_search,
            on_select=lambda item: selected.append(item),
            allow_empty=False,
            width=30,
        )

        # 1. Ketik query yang tidak ada di lokal (300 limit problem)
        sel.entry.delete(0, "end")
        sel.entry.insert(0, "S KAKI BABY 3S BINTIK LIPET 7308")

        # 2. Filter dijalankan -> memicu fallback remote_search_fn secara async tanpa freeze UI
        sel._show_popup(filter_now=True)
        for _ in range(40):
            root.update()
            if len(remote_called_with) >= 1 and len(sel._filtered_items) == 1:
                break
            time.sleep(0.025)
        assert len(remote_called_with) >= 1
        assert "s kaki baby 3s bintik lipet 7308" in remote_called_with[0]

        # 3. Item remote otomatis masuk dan terfilter
        assert len(sel._filtered_items) == 1
        assert sel._filtered_items[0]["id"] == 999

        # 4. Tekan Return -> single match otomatis di-commit tanpa harus klik mouse
        class FakeEvent:
            keysym = "Return"

        sel._on_key_press(FakeEvent())

        assert len(selected) == 1
        assert selected[0]["id"] == 999
        assert sel.get_selected_value() == 999

    finally:
        root.destroy()

