"""
Modul Pembelian & Pengadaan (Procurement / Supply Chain) TOKOKU POS.
Menyediakan halaman-halaman terpisah untuk setiap tahapan pengadaan:
1. ProcurementPRView / PurchaseRequestView (Pengajuan Permintaan Pembelian)
2. ProcurementPOView / PurchaseOrderView (Purchase Order Supplier Resmi)
3. ProcurementGRView / GoodsReceiptView (Penerimaan Barang Supplier BPB / LPB)
4. ProcurementReturnView / PurchaseReturnView (Retur Pembelian ke Supplier)
"""

import tkinter as tk
from desktop.views.procurement_pr_view import ProcurementPRView, PurchaseRequestView
from desktop.views.procurement_po_view import ProcurementPOView, PurchaseOrderView
from desktop.views.procurement_gr_view import ProcurementGRView, GoodsReceiptView
from desktop.views.procurement_return_view import ProcurementReturnView, PurchaseReturnView


class ProcurementView(tk.Frame):
    """
    Kelas kompatibilitas agregator pengadaan yang menghubungkan keempat sub-view pengadaan.
    """
    def __init__(self, parent, main_app):
        super().__init__(parent)
        self.main_app = main_app

        self.tab_pr = ProcurementPRView(self, main_app)
        self.tab_po = ProcurementPOView(self, main_app)
        self.tab_gr = ProcurementGRView(self, main_app)
        self.tab_ret = ProcurementReturnView(self, main_app)

        # Expose sub-view widgets for compatibility
        self.cb_pr_supp_filter = self.tab_pr.cb_pr_supp_filter
        self.cb_po_supp_filter = self.tab_po.cb_po_supp_filter
        self.cb_gr_supp_filter = self.tab_gr.cb_gr_supp_filter
        self.cb_ret_supp_filter = self.tab_ret.cb_ret_supp_filter

        self.ent_search_pr = self.tab_pr.ent_search_pr
        self.ent_search_po = self.tab_po.ent_search_po
        self.ent_search_gr = self.tab_gr.ent_search_gr
        self.ent_search_ret = self.tab_ret.ent_search_ret

        self.tree_pr = self.tab_pr.tree_pr
        self.tree_po = self.tab_po.tree_po
        self.tree_gr = self.tab_gr.tree_gr
        self.tree_ret = self.tab_ret.tree_ret

    @property
    def suppliers(self):
        return self.tab_pr.suppliers

    @suppliers.setter
    def suppliers(self, val):
        self.tab_pr.suppliers = val
        self.tab_po.suppliers = val
        self.tab_gr.suppliers = val
        self.tab_ret.suppliers = val

    @property
    def pr_list(self):
        return self.tab_pr.pr_list

    @pr_list.setter
    def pr_list(self, val):
        self.tab_pr.pr_list = val

    @property
    def po_list(self):
        return self.tab_po.po_list

    @po_list.setter
    def po_list(self, val):
        self.tab_po.po_list = val

    @property
    def gr_list(self):
        return self.tab_gr.gr_list

    @gr_list.setter
    def gr_list(self, val):
        self.tab_gr.gr_list = val

    @property
    def ret_list(self):
        return self.tab_ret.ret_list

    @ret_list.setter
    def ret_list(self, val):
        self.tab_ret.ret_list = val

    def _render_pr(self):
        self.tab_pr._render_pr()

    def _render_po(self):
        self.tab_po._render_po()

    def _render_gr(self):
        self.tab_gr._render_gr()

    def _render_ret(self):
        self.tab_ret._render_ret()

    def load_all_data(self):
        self.tab_pr.load_data()
        self.tab_po.load_data()
        self.tab_gr.load_data()
        self.tab_ret.load_data()


__all__ = [
    "ProcurementPRView", "PurchaseRequestView",
    "ProcurementPOView", "PurchaseOrderView",
    "ProcurementGRView", "GoodsReceiptView",
    "ProcurementReturnView", "PurchaseReturnView",
    "ProcurementView"
]
