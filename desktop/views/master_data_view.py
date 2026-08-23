"""
Master Data Views Module
Provides dedicated standalone views for each master entity:
- MasterProductView (Produk)
- MasterUnitView (Satuan)
- MasterCategoryView (Kategori)
- MasterRackView (Rak Display & Gudang)
- MasterPromoView (Promosi & Diskon)
"""

from desktop.views.master_product_view import MasterProductView
from desktop.views.master_unit_view import MasterUnitView
from desktop.views.master_category_view import MasterCategoryView
from desktop.views.master_rack_view import MasterRackView
from desktop.views.master_promo_view import MasterPromoView

# Backwards compatibility alias
MasterDataView = MasterProductView

__all__ = [
    "MasterProductView",
    "MasterUnitView",
    "MasterCategoryView",
    "MasterRackView",
    "MasterPromoView",
    "MasterDataView"
]
