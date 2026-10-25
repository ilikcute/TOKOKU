"""
Modul Pembelian & Pengadaan (Procurement / Supply Chain) TOKOKU POS.
Menyediakan antarmuka terpadu (Unified Supply Chain Dashboard) dan halaman-halaman
terpisah untuk setiap tahapan siklus pengadaan:
1. ProcurementPRView / PurchaseRequestView (Pengajuan Permintaan Pembelian)
2. ProcurementPOView / PurchaseOrderView (Purchase Order Supplier Resmi)
3. ProcurementGRView / GoodsReceiptView (Penerimaan Barang Supplier BPB / LPB)
4. ProcurementReturnView / PurchaseReturnView (Retur Pembelian ke Supplier)
"""

import tkinter as tk
from tkinter import ttk
import customtkinter as ctk

from desktop.styles import (
    BG_MAIN,
    BG_SURFACE,
    BORDER_DEFAULT,
    COLOR_CYAN,
    FONT_NAME,
    TEXT_SECONDARY,
)
from desktop.spacing import (
    SP_0,
    SP_10,
    SP_12,
    SP_16,
    SP_8,
)
from desktop.views.button_helper import create_btn_secondary

from desktop.views.procurement_pr_view import ProcurementPRView, PurchaseRequestView
from desktop.views.procurement_po_view import ProcurementPOView, PurchaseOrderView
from desktop.views.procurement_gr_view import ProcurementGRView, GoodsReceiptView
from desktop.views.procurement_return_view import ProcurementReturnView, PurchaseReturnView


class ProcurementView(tk.Frame):
    """
    Kelas agregator terpadu Siklus Pengadaan & Pembelian Barang (Supply Chain Management).
    Menghubungkan 4 tahapan operasional pembelian dalam satu antarmuka notebook multi-tab:
    1. Permintaan Pembelian (Purchase Request / PR)
    2. Pesanan Pembelian ke Supplier (Purchase Order / PO)
    3. Bukti Penerimaan Barang Supplier (Goods Receipt / BPB)
    4. Retur Pembelian ke Supplier (Purchase Return)
    """
    def __init__(self, parent, main_app):
        super().__init__(parent, bg=BG_MAIN)
        self.main_app = main_app
        self._active_tab_idx = 0

        self._build_ui()

    def _build_ui(self):
        container = tk.Frame(self, bg=BG_MAIN)
        container.pack(fill="both", expand=True)

        # 1. Header Title & Supply Chain Flow Banner
        header_card = ctk.CTkFrame(
            container,
            fg_color=BG_SURFACE,
            corner_radius=10,
            border_width=1,
            border_color=BORDER_DEFAULT
        )
        header_card.pack(fill="x", padx=SP_16, pady=(SP_12, SP_8))

        head_row = tk.Frame(header_card, bg=BG_SURFACE, padx=SP_16, pady=SP_10)
        head_row.pack(fill="x")

        # Info Box (Kiri)
        title_box = tk.Frame(head_row, bg=BG_SURFACE)
        title_box.pack(side="left", fill="x", expand=True)

        tk.Label(
            title_box,
            text="🚚 SIKLUS PENGADAAN & PEMBELIAN BARANG (SUPPLY CHAIN)",
            font=(FONT_NAME, 12, "bold"),
            fg=COLOR_CYAN,
            bg=BG_SURFACE
        ).pack(anchor="w")

        flow_lbl = tk.Label(
            title_box,
            text="Alur Terpadu: 1. Permintaan (PR) ➔ 2. Pesanan (PO) ➔ 3. Penerimaan (BPB / GR) ➔ 4. Retur Supplier",
            font=(FONT_NAME, 9),
            fg=TEXT_SECONDARY,
            bg=BG_SURFACE
        )
        flow_lbl.pack(anchor="w", pady=(2, 0))

        # Tombol Refresh Semua Data (Kanan)
        btn_refresh = create_btn_secondary(
            head_row,
            text="🔄 Refresh Semua Data",
            command=self.load_all_data,
            size="sm"
        )
        btn_refresh.pack(side="right", padx=(SP_8, SP_0))

        # 2. Main Notebook Container untuk 4 Tahapan
        self.notebook = ttk.Notebook(container)
        self.notebook.pack(fill="both", expand=True, padx=SP_16, pady=(SP_0, SP_12))

        # Instansiasi 4 Sub-Views dengan self.notebook sebagai parent
        self.tab_pr = ProcurementPRView(self.notebook, self.main_app)
        self.tab_po = ProcurementPOView(self.notebook, self.main_app)
        self.tab_gr = ProcurementGRView(self.notebook, self.main_app)
        self.tab_ret = ProcurementReturnView(self.notebook, self.main_app)

        self.notebook.add(self.tab_pr, text="  📋 1. Permintaan Pembelian (PR)  ")
        self.notebook.add(self.tab_po, text="  📑 2. Pesanan Pembelian (PO)  ")
        self.notebook.add(self.tab_gr, text="  🚚 3. Penerimaan Barang (BPB)  ")
        self.notebook.add(self.tab_ret, text="  ↩️ 4. Retur Supplier  ")

        self.notebook.bind("<<NotebookTabChanged>>", self._on_tab_changed)
        self.apply_tab_permissions()

        # Expose sub-view widgets for backward compatibility & tests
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

    def _has_tab_perm(self, tab_idx: int) -> bool:
        """Pengecekan hak akses RBAC untuk masing-masing sub-tab pengadaan."""
        if not self.main_app or not hasattr(self.main_app, "has_permission"):
            return True
        perms = {
            0: ["purchase_request", "purchase_request_approval"],
            1: ["purchase_order"],
            2: ["purchase_receipt", "report_purchase_bpb"],
            3: ["purchase_return", "report_purchase_return"],
        }.get(tab_idx, [])
        return self.main_app.has_permission(perms) if perms else True

    def apply_tab_permissions(self):
        """Menonaktifkan sub-tab yang tidak diizinkan oleh hak akses pengguna saat ini."""
        if not hasattr(self, "notebook") or not self.main_app or not hasattr(self.main_app, "has_permission"):
            return
        tabs = [self.tab_pr, self.tab_po, self.tab_gr, self.tab_ret]
        for idx, tab_widget in enumerate(tabs):
            try:
                if self._has_tab_perm(idx):
                    self.notebook.tab(tab_widget, state="normal")
                else:
                    self.notebook.tab(tab_widget, state="disabled")
            except Exception:
                pass

        # Jika tab aktif saat ini berstatus disabled, alihkan ke tab pertama yang diizinkan
        try:
            current_selected = self.notebook.select()
            if current_selected:
                cur_idx = self.notebook.index(current_selected)
                if not self._has_tab_perm(cur_idx):
                    for idx, tab_widget in enumerate(tabs):
                        if self._has_tab_perm(idx):
                            self.notebook.select(tab_widget)
                            break
        except Exception:
            pass

    def _on_tab_changed(self, event=None):
        """Memuat data tab aktif secara on-demand saat tab berpindah."""
        self.load_active_tab_data(reset_page=False)


    def select_tab(self, tab_identifier):
        """
        Beralih ke tab tertentu berdasarkan index numerik (0..3) atau nama kunci
        ('pr', 'po', 'gr', 'bpb', 'ret', 'return', 'retur').
        """
        tab_map = {
            "pr": 0, "request": 0,
            "po": 1, "order": 1,
            "gr": 2, "bpb": 2, "receipt": 2,
            "ret": 3, "return": 3, "retur": 3
        }
        if isinstance(tab_identifier, str):
            idx = tab_map.get(tab_identifier.lower(), 0)
        else:
            idx = int(tab_identifier)

        if hasattr(self, "notebook") and 0 <= idx < len(self.notebook.tabs()):
            self.apply_tab_permissions()
            if self._has_tab_perm(idx):
                self.notebook.select(idx)

    @property
    def suppliers(self):
        return (
            getattr(self.tab_pr, "suppliers", None)
            or getattr(self.tab_po, "suppliers", None)
            or getattr(self.tab_gr, "suppliers", None)
            or getattr(self.tab_ret, "suppliers", None)
            or []
        )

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

    def load_active_tab_data(self, reset_page=False):
        """Memuat data hanya untuk sub-tab yang sedang aktif dipilih secara on-demand."""
        self.apply_tab_permissions()
        try:
            selected = self.notebook.select()
            if not selected:
                return
            idx = self.notebook.index(selected)
            self._active_tab_idx = idx
            if not self._has_tab_perm(idx):
                return
            tabs = [self.tab_pr, self.tab_po, self.tab_gr, self.tab_ret]
            if 0 <= idx < len(tabs):
                active_tab = tabs[idx]
                if hasattr(active_tab, "load_data") and not getattr(active_tab, "is_loading", False):
                    active_tab.load_data(reset_page=reset_page)
        except Exception:
            pass

    def load_data(self, reset_page=False):
        """Alias kompatibilitas pemanggilan loader standar view: hanya memuat tab aktif."""
        self.load_active_tab_data(reset_page=reset_page)

    def load_all_data(self):
        """Memuat seluruh data tahapan pengadaan yang diizinkan secara asynchronous."""
        self.apply_tab_permissions()
        tabs = [self.tab_pr, self.tab_po, self.tab_gr, self.tab_ret]
        for idx, tab_widget in enumerate(tabs):
            if self._has_tab_perm(idx) and hasattr(tab_widget, "load_data"):
                tab_widget.load_data()


__all__ = [
    "ProcurementPRView", "PurchaseRequestView",
    "ProcurementPOView", "PurchaseOrderView",
    "ProcurementGRView", "GoodsReceiptView",
    "ProcurementReturnView", "PurchaseReturnView",
    "ProcurementView"
]
