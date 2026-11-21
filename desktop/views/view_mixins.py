import tkinter as tk
import customtkinter as ctk
from typing import Optional, Union, List, Dict, Any

from desktop.styles import (
    FONT_NAME,
    BG_SURFACE_CARD,
    TEXT_MUTED,
    BORDER_DEFAULT,
    COLOR_PRIMARY
)
from desktop.spacing import SP_0, SP_4, SP_6, SP_8, SP_10, SP_12


class KPICardMixin:
    """
    Mixin komponen terpadu untuk membuat kartu ringkasan metrik (KPI Card)
    pada seluruh halaman laporan dan audit desktop TOKOKU.
    """
    def _create_kpi_card(
        self,
        parent,
        col_idx: Union[int, str] = 0,
        title: str = "",
        default_val: str = "0",
        text_color: str = COLOR_PRIMARY,
        bg_pill: Optional[str] = None,
        border_color: Optional[str] = None,
        *args,
        **kwargs
    ) -> tk.Label:
        # Alternatif signature: (self, parent, title, value, color)
        if isinstance(col_idx, str):
            text_color = default_val if (isinstance(default_val, str) and default_val.startswith("#")) else (bg_pill or COLOR_PRIMARY)
            default_val = title
            title = col_idx
            col_idx = 0

        card = ctk.CTkFrame(
            parent,
            fg_color=BG_SURFACE_CARD,
            corner_radius=8,
            border_width=1,
            border_color=border_color or BORDER_DEFAULT
        )
        use_pack = False
        try:
            if hasattr(parent, "pack_slaves") and parent.pack_slaves():
                use_pack = True
        except Exception:
            pass

        if use_pack:
            card.pack(side="left", fill="both", expand=True, padx=SP_4)
        else:
            card.grid(row=0, column=col_idx, sticky="nsew", padx=SP_4 if col_idx > 0 else (SP_0, SP_4))

        inner = tk.Frame(card, bg=BG_SURFACE_CARD, padx=SP_8, pady=SP_6)
        inner.pack(fill="both", expand=True)

        lbl_title = tk.Label(
            inner,
            text=title,
            font=(FONT_NAME, 8, "bold"),
            fg=TEXT_MUTED,
            bg=BG_SURFACE_CARD
        )
        lbl_title.pack(anchor="w")

        lbl_val = tk.Label(
            inner,
            text=default_val,
            font=(FONT_NAME, 11, "bold"),
            fg=text_color,
            bg=BG_SURFACE_CARD
        )
        lbl_val.pack(anchor="w", pady=(SP_4, SP_0))
        lbl_val.title_label = lbl_title
        return lbl_val


class SupplierResolverMixin:
    """
    Mixin terpadu untuk konversi label combobox supplier menjadi ID numerik
    pada modul-modul pengadaan dan inventori.
    """
    def _resolve_supplier_id(self, supplier_label: Optional[str]) -> Optional[int]:
        """Ubah label combobox supplier menjadi ID numerik (None bila 'Semua Supplier' atau kosong)."""
        if not supplier_label or supplier_label in ("Semua Supplier", "-- Pilih Supplier --", ""):
            return None
        head = str(supplier_label).split("-", 1)[0].strip()
        if head.isdigit():
            return int(head)
        suppliers = getattr(self, "suppliers", []) or []
        for s in suppliers:
            if isinstance(s, dict) and s.get("name") == supplier_label:
                return s.get("id")
        return None


class SearchDebounceMixin:
    """
    Mixin terpadu untuk mendebounce kueri input pencarian teks pada tampilan data master & laporan.
    Mendukung pembatalan otomatis (cancel) timer job saat widget dihancurkan (destroy).
    """
    def _debounce_search(self, callback, delay_ms: int = 300, job_attr: str = "_search_job"):
        self.cancel_debounce(job_attr)
        new_job = self.after(delay_ms, callback)
        setattr(self, job_attr, new_job)

    def cancel_debounce(self, job_attr: str = "_search_job"):
        existing_job = getattr(self, job_attr, None)
        if existing_job:
            try:
                self.after_cancel(existing_job)
            except Exception:
                pass
            setattr(self, job_attr, None)

    def destroy(self):
        self.cancel_debounce()
        try:
            super().destroy()
        except Exception:
            pass

