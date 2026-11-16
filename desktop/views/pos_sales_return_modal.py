"""
POS Sales Return Modal
Menampilkan form Retur Penjualan Kasir (POSSalesReturnView) di dalam dialog pop-up standar.
"""
import tkinter as tk
from desktop.views.modal_helper import StandardModal
from desktop.views.pos_sales_return_view import POSSalesReturnView, _ReturnStateDict


class POSSalesReturnModal(StandardModal):
    """
    Antarmuka dialog pop-up Retur Penjualan Kasir (Sales Return Modal).
    Membungkus POSSalesReturnView ke dalam StandardModal agar 100% DRY dan konsisten.
    """
    def __init__(self, parent, main_app=None, on_completed=None):
        self.main_app = main_app
        screen_w = parent.winfo_screenwidth() if hasattr(parent, "winfo_screenwidth") else 1024
        screen_h = parent.winfo_screenheight() if hasattr(parent, "winfo_screenheight") else 768

        width = min(1000, max(780, screen_w - 60))
        height = min(680, max(500, screen_h - 100))

        super().__init__(
            parent,
            title="Retur Penjualan Konsumen (Sales Return)",
            width=width,
            height=height,
            icon_symbol="",
            subtitle="Pencarian Nota Struk Asal, Pemilihan Item, & Pengembalian Dana Kasir",
            resizable=True,
            on_close=on_completed
        )

        app_ref = main_app if main_app else getattr(parent, "main_app", parent)
        self.view = POSSalesReturnView(self.card_container, main_app=app_ref)
        self.view.pack(fill="both", expand=True)

    @property
    def current_trx(self):
        return getattr(self.view, "current_trx", None)

    @property
    def return_items_state(self):
        return getattr(self.view, "return_items_state", None)


__all__ = ["POSSalesReturnModal", "POSSalesReturnView", "_ReturnStateDict"]
