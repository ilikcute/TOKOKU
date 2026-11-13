import pytest
import tkinter as tk
from unittest.mock import patch, MagicMock

from desktop.views.report_stock_card_view import ReportStockCardView


def get_tk_root():
    try:
        root = tk.Tk()
        root.withdraw()
        return root
    except Exception:
        pytest.skip("Tkinter display not available")


def test_report_stock_card_view_mount_and_widgets():
    root = get_tk_root()
    mock_app = MagicMock()
    mock_app.current_user = {"full_name": "Admin Toko", "role": "Admin"}

    root.geometry("1200x700+0+0")
    root.deiconify()
    root.update_idletasks()

    view = ReportStockCardView(root, mock_app)
    view.pack(fill="both", expand=True)
    root.update_idletasks()
    root.update()

    # Container and key elements must be mapped to screen (not empty blank screen)
    assert view.winfo_ismapped() == 1
    assert view.ent_search_prod.winfo_ismapped() == 1
    assert view.ent_start.winfo_ismapped() == 1
    assert view.ent_end.winfo_ismapped() == 1
    assert view.tree.winfo_ismapped() == 1
    assert view.paginator.frame.winfo_ismapped() == 1

    # Clean up
    view.destroy()
    root.destroy()
