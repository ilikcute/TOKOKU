from unittest.mock import MagicMock, patch
import pytest
import tkinter as tk

from desktop.views.report_stock_overview_view import ReportStockOverviewView, ReportStockPositionTab
from desktop.views.report_stock_card_view import ReportStockCardView
from desktop.views.report_movement_summary_view import ReportMovementSummaryView


@pytest.fixture
def root_tk():
    try:
        r = tk.Tk()
        r.withdraw()
        yield r
        try:
            r.destroy()
        except Exception:
            pass
    except Exception:
        yield None


def test_report_stock_overview_instantiation(root_tk):
    """Memastikan ReportStockOverviewView berhasil diinstansiasi dengan 3 sub-tab terpadu."""
    if not root_tk:
        pytest.skip("No graphical display available")

    mock_app = MagicMock()
    with patch.object(ReportStockPositionTab, "load_data"), \
         patch.object(ReportMovementSummaryView, "load_summary_data"):
        overview = ReportStockOverviewView(root_tk, mock_app)

        # Verifikasi tab notebook
        assert hasattr(overview, "notebook")
        assert overview.notebook.index("end") == 3

        # Verifikasi sub-views
        assert isinstance(overview.tab_position, ReportStockPositionTab)
        assert isinstance(overview.tab_card, ReportStockCardView)
        assert isinstance(overview.tab_movement, ReportMovementSummaryView)

        # Verifikasi referensi overview pada sub-tabs
        assert overview.tab_position.overview == overview
        assert overview.tab_card.overview == overview
        assert overview.tab_movement.overview == overview

        # Verifikasi perpindahan tab helper
        overview.switch_to_stock_card(product_id=123)
        assert overview.notebook.index(overview.notebook.select()) == 1

        overview.switch_to_movement_summary()
        assert overview.notebook.index(overview.notebook.select()) == 2

        overview.switch_to_position()
        assert overview.notebook.index(overview.notebook.select()) == 0

        overview.destroy()


def test_report_stock_position_tab_filtering_and_pagination(root_tk):
    """Memastikan ReportStockPositionTab melakukan pemfilteran dan paginasi dengan benar."""
    if not root_tk:
        pytest.skip("No graphical display available")

    mock_app = MagicMock()
    tab = ReportStockPositionTab(root_tk, mock_app)
    assert hasattr(tab, "paginator")

    # Mock 35 produk
    mock_products = [
        {
            "id": i,
            "barcode": f"899000{i:03d}",
            "name": f"Produk Uji {i}",
            "category_name": "Makanan" if i % 2 == 0 else "Minuman",
            "unit": "PCS",
            "stock_warehouse": 10,
            "stock_display": 5,
            "total_stock": 15 if i > 5 else (0 if i == 1 else 2),
            "min_stock": 5,
            "buy_price": 5000,
            "sell_price": 7000
        }
        for i in range(1, 36)
    ]
    tab.raw_products = mock_products
    tab._filter_products()

    # Total 35 produk, per halaman 25
    assert len(tab.filtered_products) == 35
    assert tab.paginator.total_items == 35
    assert tab.paginator.total_pages == 2
    assert len(tab.tree.get_children()) == 25

    # Filter pencarian
    tab.ent_search.delete(0, "end")
    tab.ent_search.insert(0, "Uji 10")
    tab._filter_products()
    assert len(tab.filtered_products) == 1
    assert len(tab.tree.get_children()) == 1

    # Reset filter
    tab._reset_filters()
    assert len(tab.filtered_products) == 35

    tab.destroy()
