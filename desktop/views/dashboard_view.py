import re
import tkinter as tk
from tkinter import ttk, messagebox
import tkinter.font as tkfont
from datetime import datetime
import time
from desktop.logger import get_logger

logger = get_logger("tokoku.gui.dashboard")

from desktop.styles import (
    BG_CARD_PRIMARY,
    BG_HOVER_CARD,
    BG_HOVER_PRIMARY,
    BG_MAIN,
    BG_MAIN_CANVAS,
    BG_SIDEBAR_ACTIVE,
    BG_SIDEBAR_TEAL,
    BG_SUCCESS,
    BG_SURFACE_CARD,
    BORDER_CARD_PRIMARY,
    BORDER_CONTROL,
    BORDER_DEFAULT,
    CHART_PALETTE,
    COLOR_AMBER,
    COLOR_BLUE,
    COLOR_DANGER,
    COLOR_GREEN_ACCENT,
    COLOR_GREEN_HOVER,
    COLOR_INDIGO_ACCENT,
    COLOR_ORANGE,
    COLOR_PRIMARY,
    COLOR_PURPLE_ACCENT,
    COLOR_RED_DARK,
    COLOR_SKY,
    COLOR_SKY_DARK,
    COLOR_SUCCESS,
    COLOR_WARNING,
    FONT_NAME,
    TEXT_ON_DARK,
    TEXT_PLACEHOLDER,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
    format_rupiah,
    setup_treeview_zebra_striping,
    get_zebra_tag,
)
from desktop.spacing import (
    SP_0,
    SP_10,
    SP_16,
    SP_2,
    SP_20,
    SP_4,
    SP_6,
    SP_8,
)
from desktop.api_client import api_client, run_in_background
from desktop.navigation_registry import get_feature_permissions
from desktop.config import client_config
from desktop.views.button_helper import UIButton
from desktop.views.modal_helper import bind_local_mousewheel
from desktop.views.table_helper import sync_tree_empty_state
from desktop.styles import FONT_BOLD, FONT_LABEL, FONT_MICRO, scale_dpi
from desktop.styles import FONT_ICON_SM, FONT_ITALIC

# ~26.7px pada 96 DPI (rentang 24-32px bold sesuai ui-ux-rules untuk angka KPI utama)
FONT_KPI_VALUE = (FONT_NAME, 20, "bold")


class _DashboardPanelCard(tk.Frame):
    """Kartu panel dashboard flat dengan judul wrap dinamis agar tidak pernah terpotong."""

    def __init__(self, parent, title="", padx=SP_10, pady=SP_8, **kwargs):
        super().__init__(
            parent,
            bg=BG_SURFACE_CARD,
            relief="flat",
            bd=0,
            highlightthickness=1,
            highlightbackground=BORDER_DEFAULT,
            highlightcolor=BORDER_DEFAULT,
            padx=padx,
            pady=pady,
            **kwargs,
        )
        self.lbl_title = tk.Label(
            self,
            text=title,
            font=FONT_LABEL,
            fg=TEXT_PRIMARY,
            bg=BG_SURFACE_CARD,
            anchor="w",
            justify="left",
        )
        self.lbl_title.pack(fill="x", pady=(SP_0, SP_6))
        self.bind(
            "<Configure>",
            lambda e: self.lbl_title.configure(wraplength=max(scale_dpi(120), e.width - scale_dpi(24))),
            add="+",
        )

    def configure(self, cnf=None, **kw):
        if "text" in kw:
            self.lbl_title.configure(text=kw.pop("text"))
        if cnf or kw:
            return super().configure(cnf, **kw)

    config = configure

    def cget(self, key):
        if key == "text":
            return self.lbl_title.cget("text")
        return super().cget(key)


class DashboardView(tk.Frame):
    """
    Halaman Dashboard Utama - Executive Analytics & Live Operational Reporting
    Full reporting cards, compact linear hourly sales trend chart, category distributions,
    dan tabel transaksi terakhir (khusus kasir) strictly per current date.
    """
    def __init__(self, parent, main_app):
        super().__init__(parent, bg=BG_MAIN_CANVAS)
        self.main_app = main_app
        self.cards = {}
        self.hourly_data = []
        self.chart_points = []
        self.current_period = "today"
        self.period_buttons = {}
        self._rendered_is_manager = None

        self._resize_job = None
        self._last_canvas_width = None
        self._scroll_job = None

        self._build_ui()

    def _is_manager(self) -> bool:
        """Level manajerial mengikuti flag is_manager pada tabel roles (dikirim saat login)."""
        if not self.main_app or not getattr(self.main_app, "current_user", None):
            return True
        return bool(self.main_app.current_user.get("is_manager"))

    def _build_ui(self):
        # Outer Scrollable Canvas Container (Debounced & Zero-Freeze Resizing)
        self.canvas_bg = tk.Canvas(self, bg=BG_MAIN_CANVAS, highlightthickness=0)
        self.v_scrollbar = ttk.Scrollbar(self, orient="vertical", command=self.canvas_bg.yview)
        self.scroll_content = tk.Frame(self.canvas_bg, bg=BG_MAIN_CANVAS, padx=SP_16, pady=SP_10)

        self.canvas_win = self.canvas_bg.create_window((0, 0), window=self.scroll_content, anchor="nw")

        self.canvas_bg.bind("<Configure>", self._on_canvas_resize)
        self.scroll_content.bind("<Configure>", self._on_scroll_content_configure)
        self.canvas_bg.configure(yscrollcommand=self.v_scrollbar.set)

        self.canvas_bg.pack(side="left", fill="both", expand=True)
        self.v_scrollbar.pack(side="right", fill="y")

        bind_local_mousewheel(self.scroll_content, self.canvas_bg)

        self._render_dashboard_content()

    def _render_dashboard_content(self):
        for child in self.scroll_content.winfo_children():
            child.destroy()

        self.cards.clear()
        self._rendered_is_manager = self._is_manager()

        # --- 1. QUICK ACTION LAUNCHER CARDS (COMPACT ROW) ---
        self._build_quick_actions(self.scroll_content)

        # --- 2. COMPACT KPI METRICS (ROLE-BASED SEPARATION) ---
        self._build_kpi_metrics(self.scroll_content)

        # --- 3. CHARTS / KEYBOARD SHORTCUT GUIDE ---
        self._build_charts_section(self.scroll_content)

        # --- 4. OPERATIONAL REPORTING TABLES ---
        self._build_reporting_tables(self.scroll_content)
        bind_local_mousewheel(self.scroll_content, self.canvas_bg)

    def _on_canvas_resize(self, event):
        """Sesuaikan lebar kanvas secara instan saat dibuka, dan debounce saat drag resize."""
        if getattr(self, "_last_canvas_width", None) == event.width:
            return
        is_first = getattr(self, "_last_canvas_width", None) is None
        self._last_canvas_width = event.width
        if is_first:
            self._apply_canvas_width(event.width)
            return
        if getattr(self, "_resize_job", None) is not None:
            self.after_cancel(self._resize_job)
        self._resize_job = self.after(25, lambda w=event.width: self._apply_canvas_width(w))

    def _apply_canvas_width(self, w):
        self._resize_job = None
        if self.winfo_exists() and hasattr(self, "canvas_bg") and self.canvas_bg.winfo_exists():
            self.canvas_bg.itemconfig(self.canvas_win, width=w)
            h = max(self.scroll_content.winfo_reqheight(), self.canvas_bg.winfo_height())
            self.canvas_bg.configure(scrollregion=(0, 0, w, h))

    def _on_scroll_content_configure(self, event):
        """Hitung scrollregion berbasis reqheight langsung tanpa query bbox(all) yang berat."""
        if getattr(self, "_scroll_job", None) is not None:
            self.after_cancel(self._scroll_job)

        def _do_update_sr():
            self._scroll_job = None
            if self.winfo_exists() and hasattr(self, "canvas_bg") and self.canvas_bg.winfo_exists():
                w = self.canvas_bg.winfo_width()
                h = max(self.scroll_content.winfo_reqheight(), self.canvas_bg.winfo_height())
                self.canvas_bg.configure(scrollregion=(0, 0, w, h))

        self._scroll_job = self.after_idle(_do_update_sr)

    def destroy(self):
        if getattr(self, "_resize_job", None) is not None:
            try:
                self.after_cancel(self._resize_job)
            except Exception:
                pass
        if getattr(self, "_scroll_job", None) is not None:
            try:
                self.after_cancel(self._scroll_job)
            except Exception:
                pass
        super().destroy()

    @staticmethod
    def _fmt_pct(val: float) -> str:
        return f"{float(val or 0.0):.1f}%".replace(".", ",")

    @staticmethod
    def _fmt_pct_in_text(text: str) -> str:
        return re.sub(r"(\d+)\.(\d+)%", r"\1,\2%", str(text or ""))

    @staticmethod
    def _fmt_time_id(val) -> str:
        s = str(val or "").strip()
        m = re.search(r"(\d{1,2}):(\d{2})", s)
        if m:
            return f"{int(m.group(1)):02d}.{m.group(2)}"
        return s

    def _build_quick_actions(self, parent):
        is_mgr = self._is_manager()
        action_container = tk.Frame(parent, bg=BG_MAIN_CANVAS)
        action_container.pack(fill="x", pady=(SP_0, SP_6))

        title_text = "Pintasan Cepat Manajemen" if is_mgr else "Pintasan Cepat Kasir"
        self.lbl_quick_title = tk.Label(
            action_container, text=title_text,
            font=FONT_LABEL, fg=TEXT_PRIMARY, bg=BG_MAIN_CANVAS
        )
        self.lbl_quick_title.pack(anchor="w", pady=(SP_0, SP_4))

        grid = tk.Frame(action_container, bg=BG_MAIN_CANVAS)
        grid.pack(fill="x")

        # Menu Pintasan - Sumber izin dari FEATURE_REGISTRY + aksi sesuai peran pengguna
        if is_mgr:
            action_specs = [
                ("report_sales", "Laporan Penjualan", "📈", True, None, None),
                ("report_financial", "Laba Rugi & Neraca", "📑", False, None, None),
                ("eod", "Tutup Harian (EOD)", "📊", False, None, None),
                ("inventory", "Stok Opname (KKSO)", "📋", False, ["inventory_opname_start", "inventory_opname"], None),
                ("procurement", "Penerimaan Barang", "📥", False, ["purchase_receipt"],
                 lambda: self.main_app._open_procurement_tab(2) if hasattr(self.main_app, "_open_procurement_tab") else (self.main_app.switch_to_tab("procurement") if hasattr(self.main_app, "switch_to_tab") else None)),
                ("accounting_ap", "Buku Utang (AP)", "💳", False, None, None),
                ("accounting_ar", "Buku Piutang (AR)", "💰", False, None, None),
                ("master_products", "Master Produk", "📦", False, None, None),
            ]
        else:
            action_specs = [
                ("pos", "Kasir Penjualan [F1]", "🛒", True, None, None),
                ("sales_return", "Retur Penjualan [F6]", "🔄", False, None,
                 lambda: self.main_app.open_pos_sales_return() if hasattr(self.main_app, "open_pos_sales_return") else None),
                ("shift", "Buka / Tutup Shift", "⏱️", False, None, None),
                ("cash_movement", "Kas Laci (BKK/BKM)", "💵", False, None,
                 lambda: self.main_app._open_cash_movement_modal() if hasattr(self.main_app, "_open_cash_movement_modal") else None),
                ("master_customers", "Pelanggan / Member [F9]", "👥", False, None, None),
                ("master_products", "Master Produk", "📦", False, None, None),
                ("eod", "Tutup Harian (EOD)", "📊", False, None, None),
                ("procurement", "Pembelian & PO", "📥", False, None,
                 lambda: self.main_app._open_procurement_tab(1) if hasattr(self.main_app, "_open_procurement_tab") else None),
                ("inventory", "Stok Opname (KKSO)", "📋", False, ["inventory_opname_start", "inventory_opname"], None),
                ("master_promos", "Pembuatan Promosi", "🏷️", False, None, None),
            ]

        all_actions = [
            {
                "key": key,
                "title": title,
                "icon": icon,
                "color": TEXT_SECONDARY,
                "bg_card": BG_SURFACE_CARD,
                "border_color": BORDER_CONTROL,
                "is_primary": is_primary,
                "cmd": cmd_override if cmd_override is not None else (lambda k=key: self.main_app.switch_to_tab(k) if hasattr(self.main_app, "switch_to_tab") else None),
                "perm": perm_override if perm_override is not None else get_feature_permissions(key),
            }
            for key, title, icon, is_primary, perm_override, cmd_override in action_specs
        ]

        # Saring aksi yang diizinkan untuk pengguna aktif
        actions = []
        for item in all_actions:
            perm = item.get("perm")
            if perm is None:
                actions.append(item)
            elif hasattr(self.main_app, "has_permission"):
                if self.main_app.has_permission(perm):
                    actions.append(item)
            else:
                actions.append(item)

        actions = actions[:8]
        self._quick_action_cards = []

        cols_count = min(4, max(1, len(actions)))
        for i, item in enumerate(actions):
            r = i // cols_count
            c = i % cols_count
            card = self._create_quick_action_card(grid, item, r, c)
            self._quick_action_cards.append(card)

        for col in range(cols_count):
            grid.columnconfigure(col, weight=1)

    def _create_quick_action_card(self, parent, item, r, c):
        card_bg = BG_SURFACE_CARD
        border_col = BORDER_CONTROL
        cmd = item.get("cmd")

        card = tk.Frame(
            parent, bg=card_bg, cursor="hand2", takefocus=1,
            relief="flat", bd=0,
            highlightbackground=border_col, highlightcolor=COLOR_PRIMARY, highlightthickness=1,
            padx=SP_8, pady=SP_6
        )
        card.grid(row=r, column=c, padx=SP_2, pady=SP_2, sticky="nsew")

        content = tk.Frame(card, bg=card_bg, cursor="hand2")
        content.pack(fill="x", anchor="w")

        icon_lbl = tk.Label(
            content, text=item["icon"], font=FONT_ICON_SM,
            fg=TEXT_SECONDARY, bg=card_bg, cursor="hand2"
        )
        icon_lbl.pack(side="left", padx=(0, SP_4))

        title_lbl = tk.Label(
            content, text=item["title"], font=FONT_LABEL,
            fg=TEXT_PRIMARY, bg=card_bg, anchor="w", cursor="hand2"
        )
        title_lbl.pack(side="left", fill="x", expand=True)

        def _on_enter(e):
            card.configure(bg=BG_HOVER_CARD, highlightbackground=COLOR_PRIMARY)
            content.configure(bg=BG_HOVER_CARD)
            icon_lbl.configure(bg=BG_HOVER_CARD)
            title_lbl.configure(bg=BG_HOVER_CARD)

        def _on_leave(e):
            card.configure(bg=card_bg, highlightbackground=border_col)
            content.configure(bg=card_bg)
            icon_lbl.configure(bg=card_bg)
            title_lbl.configure(bg=card_bg)

        for w in (card, content, icon_lbl, title_lbl):
            w.bind("<Button-1>", lambda e, c=cmd: c() if c else None)
            w.bind("<Enter>", _on_enter)
            w.bind("<Leave>", _on_leave)

        card.bind("<Return>", lambda e, c=cmd: c() if c else None)
        card.bind("<space>", lambda e, c=cmd: c() if c else None)
        card.bind("<FocusIn>", lambda e: (_on_enter(e), card.configure(highlightthickness=2)))
        card.bind("<FocusOut>", lambda e: (_on_leave(e), card.configure(highlightthickness=1)))
        return card

    def _build_kpi_metrics(self, parent):
        kpi_header = tk.Frame(parent, bg=BG_MAIN_CANVAS)
        kpi_header.pack(fill="x", pady=(SP_0, SP_4))

        is_mgr = self._is_manager()
        kpi_title = "Indikator Kinerja Utama — Hari Ini" if is_mgr else "Ringkasan Penjualan & Shift Saya — Hari Ini"
        self.lbl_kpi_title = tk.Label(
            kpi_header, text=kpi_title,
            font=FONT_LABEL, fg=TEXT_PRIMARY, bg=BG_MAIN_CANVAS
        )
        self.lbl_kpi_title.pack(side="left")

        # Period Selector Buttons (Khusus Manager / Supervisor) — tepi #6B7280 via wrapper frame
        self.period_buttons = {}
        self._period_wraps = {}
        if is_mgr:
            controls_frame = tk.Frame(kpi_header, bg=BG_MAIN_CANVAS)
            controls_frame.pack(side="right")
            for p_code, p_label in [("today", "Hari Ini"), ("week", "7 Hari"), ("month", "Bulan Ini")]:
                wrap = tk.Frame(controls_frame, bg=BORDER_CONTROL, padx=1, pady=1)
                wrap.pack(side="left", padx=SP_2)
                btn = UIButton(
                    wrap, text=p_label, variant="outline", size="sm",
                    relief="flat", bd=0, highlightthickness=0,
                    command=lambda p=p_code: self._set_period(p)
                )
                btn.pack()
                self.period_buttons[p_code] = btn
                self._period_wraps[p_code] = wrap
            self._update_period_buttons()

        grid = tk.Frame(parent, bg=BG_MAIN_CANVAS)
        grid.pack(fill="x", pady=(SP_0, SP_6))
        self._main_kpi_cards = []
        self.summary_strip = None

        if is_mgr:
            def _on_click_sales():
                if hasattr(self.main_app, "switch_to_tab") and hasattr(self.main_app, "has_permission") and self.main_app.has_permission("report_sales"):
                    self.main_app.switch_to_tab("report_sales")

            def _on_click_stock():
                if hasattr(self.main_app, "switch_to_tab"):
                    self.main_app.switch_to_tab("inventory")

            def _on_click_cash_drawer():
                if hasattr(self.main_app, "_open_cash_movement_modal") and (
                    not hasattr(self.main_app, "has_permission") or self.main_app.has_permission("shift_cash_move")
                ):
                    self.main_app._open_cash_movement_modal()
                elif hasattr(self.main_app, "switch_to_tab"):
                    self.main_app.switch_to_tab("shift")

            # 4 Kartu Utama: Omset, Transaksi, Stok Kritis, Kas Laci
            c1 = self._create_metric_card(
                grid, "Omset", "today_sales", "Rp 0",
                sub_key="today_sales_sub", sub_default="Rata-rata: Rp 0",
                growth_key="today_sales_growth",
                on_click=_on_click_sales
            )
            c2 = self._create_metric_card(
                grid, "Transaksi", "today_transactions", "0 Trx",
                sub_key="today_transactions_sub", sub_default="Rata-rata: Rp 0",
                on_click=_on_click_sales
            )
            c3 = self._create_metric_card(
                grid, "Stok Kritis", "total_products", "0 Item",
                sub_key="stock_sub", sub_default="Dari 0 produk aktif",
                on_click=_on_click_stock
            )
            c4 = self._create_metric_card(
                grid, "Kas Laci", "cash_in_drawer", "Rp 0",
                sub_key="cash_in_drawer_sub", sub_default="Modal Rp 0 · Masuk Rp 0 · Keluar Rp 0",
                on_click=_on_click_cash_drawer
            )
            for idx, card in enumerate((c1, c2, c3, c4)):
                card.grid(row=0, column=idx, padx=SP_2, pady=SP_2, sticky="nsew")
                grid.columnconfigure(idx, weight=1, uniform="kpi")
                self._main_kpi_cards.append(card)

            # 1 Baris Ringkas: Laba, Retur, Non-Tunai, Tagihan, dan Shift
            def _on_click_profit():
                if hasattr(self.main_app, "switch_to_tab") and hasattr(self.main_app, "has_permission") and self.main_app.has_permission("report_financial"):
                    self.main_app.switch_to_tab("report_financial")

            def _on_click_return():
                if hasattr(self.main_app, "open_pos_sales_return") and hasattr(self.main_app, "has_permission") and self.main_app.has_permission("pos_return"):
                    self.main_app.open_pos_sales_return()

            def _on_click_due_debt():
                if hasattr(self.main_app, "switch_to_tab"):
                    if hasattr(self.main_app, "has_permission") and self.main_app.has_permission("accounting_ap"):
                        self.main_app.switch_to_tab("accounting_ap")
                    elif hasattr(self.main_app, "has_permission") and self.main_app.has_permission("accounting_ar"):
                        self.main_app.switch_to_tab("accounting_ar")

            def _on_click_shift():
                if hasattr(self.main_app, "switch_to_tab") and hasattr(self.main_app, "has_permission") and self.main_app.has_permission(["shift_open", "shift_close"]):
                    self.main_app.switch_to_tab("shift")

            strip_card = tk.Frame(
                parent, bg=BG_SURFACE_CARD, relief="flat", bd=0,
                highlightthickness=1, highlightbackground=BORDER_DEFAULT,
                padx=SP_10, pady=SP_6
            )
            strip_card.pack(fill="x", pady=(SP_0, SP_10))
            self.summary_strip = strip_card

            station_def = client_config.get("station_id", "POS-01")
            strip_specs = [
                ("Laba Bersih", "net_profit", "Rp 0", "net_profit_sub", "Margin 0,0% · HPP Rp 0", _on_click_profit),
                ("Retur", "today_return", "Rp 0", "today_return_sub", "0 kasus · Rasio 0,0%", _on_click_return),
                ("Non-Tunai", "pay_breakdown_title", "Rp 0", "pay_breakdown_sub", "QRIS Rp 0 · EDC Rp 0 · Bon Rp 0", _on_click_sales),
                ("Tagihan & Piutang", "due_alerts_title", "Semua Lancar", "due_alerts_sub", "Tidak ada jatuh tempo", _on_click_due_debt),
                ("Shift Aktif", "active_shifts", "0 Shift", "shift_sub", f"Stasiun {station_def}", _on_click_shift),
            ]
            for col, (lbl, mkey, mdef, skey, sdef, cb) in enumerate(strip_specs):
                cell = tk.Frame(strip_card, bg=BG_SURFACE_CARD, cursor="hand2")
                cell.grid(row=0, column=col, sticky="nsew", padx=(SP_0 if col == 0 else SP_8, SP_8 if col < 4 else SP_0))
                strip_card.columnconfigure(col, weight=1, uniform="strip")
                l_t = tk.Label(cell, text=lbl, font=FONT_MICRO, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, anchor="w")
                l_t.pack(anchor="w")
                l_m = tk.Label(cell, text=mdef, font=FONT_LABEL, fg=TEXT_PRIMARY, bg=BG_SURFACE_CARD, anchor="w")
                l_m.pack(anchor="w")
                l_s = tk.Label(cell, text=sdef, font=FONT_MICRO, fg=TEXT_PLACEHOLDER, bg=BG_SURFACE_CARD, anchor="w", justify="left")
                l_s.pack(fill="x", anchor="w")
                cell.bind("<Configure>", lambda e, w=l_s: w.configure(wraplength=max(scale_dpi(100), e.width - scale_dpi(4))), add="+")
                self.cards[mkey] = l_m
                self.cards[skey] = l_s
                for w in (cell, l_t, l_m, l_s):
                    w.configure(cursor="hand2")
                    w.bind("<Button-1>", lambda e, fn=cb: fn())
        else:
            # Layout 4 Kartu Bersih untuk Kasir (ZERO Laba Bersih / HPP / Margin Sensitif)
            def _on_click_my_sales():
                if hasattr(self.main_app, "switch_to_tab"):
                    self.main_app.switch_to_tab("pos")

            def _on_click_my_shift():
                if hasattr(self.main_app, "switch_to_tab"):
                    self.main_app.switch_to_tab("shift")

            def _on_click_my_return():
                if hasattr(self.main_app, "open_pos_sales_return"):
                    self.main_app.open_pos_sales_return()

            def _on_click_my_cash():
                if hasattr(self.main_app, "_open_cash_movement_modal"):
                    self.main_app._open_cash_movement_modal()
                elif hasattr(self.main_app, "switch_to_tab"):
                    self.main_app.switch_to_tab("shift")

            c1 = self._create_metric_card(
                grid, "Penjualan Saya", "today_sales", "Rp 0",
                sub_key="today_sales_sub", sub_default="0 Trx · Rata-rata Rp 0",
                on_click=_on_click_my_sales
            )
            c2 = self._create_metric_card(
                grid, "Sesi Shift Saya", "cashier_shift_title", "Shift Aktif",
                sub_key="cashier_shift_sub", sub_default="Register: POS-01",
                on_click=_on_click_my_shift
            )
            c3 = self._create_metric_card(
                grid, "Retur Penjualan Saya", "today_return", "Rp 0",
                sub_key="today_return_sub", sub_default="0 kasus retur",
                on_click=_on_click_my_return
            )
            c4 = self._create_metric_card(
                grid, "Penerimaan Kas Laci", "pay_breakdown_title", "Rp 0",
                sub_key="pay_breakdown_sub", sub_default="Non-Tunai: Rp 0",
                on_click=_on_click_my_cash
            )
            for idx, card in enumerate((c1, c2, c3, c4)):
                card.grid(row=0, column=idx, padx=SP_4, pady=SP_2, sticky="nsew")
                grid.columnconfigure(idx, weight=1, uniform="kpi")
                self._main_kpi_cards.append(card)

    def _set_period(self, period):
        if getattr(self, "current_period", "today") == period:
            return
        self.current_period = period
        self._update_period_buttons()
        self.load_data(force=True)

    def _update_period_buttons(self):
        cur = getattr(self, "current_period", "today")
        for p_code, btn in getattr(self, "period_buttons", {}).items():
            is_active = (p_code == cur)
            btn.set_variant("primary" if is_active else "outline")
            wrap = getattr(self, "_period_wraps", {}).get(p_code)
            if wrap is not None and wrap.winfo_exists():
                wrap.configure(bg=COLOR_PRIMARY if is_active else BORDER_CONTROL)

    def _create_metric_card(self, parent, title, main_key, default_val, sub_key=None, sub_default="", growth_key=None, on_click=None):
        card = tk.Frame(
            parent, bg=BG_SURFACE_CARD, relief="flat", bd=0,
            highlightbackground=BORDER_DEFAULT, highlightcolor=BORDER_CONTROL, highlightthickness=1,
            padx=SP_10, pady=SP_8
        )

        lbl_title = tk.Label(
            card, text=title, font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, anchor="w"
        )
        lbl_title.pack(anchor="w")

        lbl_main = tk.Label(
            card, text=default_val, font=FONT_KPI_VALUE, fg=TEXT_PRIMARY, bg=BG_SURFACE_CARD, anchor="w"
        )
        lbl_main.pack(anchor="w", pady=(SP_2, SP_2))
        self.cards[main_key] = lbl_main

        if growth_key:
            lbl_growth = tk.Label(
                card, text="", font=FONT_MICRO, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, anchor="w"
            )
            lbl_growth.pack(anchor="w", pady=(0, SP_2))
            self.cards[growth_key] = lbl_growth

        if sub_key:
            lbl_sub = tk.Label(
                card, text=sub_default, font=FONT_MICRO, fg=TEXT_PLACEHOLDER,
                bg=BG_SURFACE_CARD, anchor="w", justify="left"
            )
            lbl_sub.pack(fill="x", anchor="w")
            card.bind(
                "<Configure>",
                lambda e, lbl=lbl_sub: lbl.configure(wraplength=max(scale_dpi(120), e.width - scale_dpi(22))),
                add="+",
            )
            self.cards[sub_key] = lbl_sub

        if on_click:
            card.configure(takefocus=1, highlightcolor=COLOR_PRIMARY)
            interactive_widgets = [card, lbl_title, lbl_main]
            if sub_key:
                interactive_widgets.append(lbl_sub)
            if growth_key:
                interactive_widgets.append(lbl_growth)

            for w in interactive_widgets:
                w.configure(cursor="hand2")
                w.bind("<Button-1>", lambda e, cb=on_click: cb())
                w.bind("<Enter>", lambda e: card.configure(bg=BG_HOVER_CARD, highlightbackground=BORDER_CONTROL))
                w.bind("<Leave>", lambda e: card.configure(bg=BG_SURFACE_CARD, highlightbackground=BORDER_DEFAULT))

            card.bind("<Return>", lambda e, cb=on_click: cb())
            card.bind("<space>", lambda e, cb=on_click: cb())
            card.bind("<FocusIn>", lambda e: card.configure(bg=BG_HOVER_CARD, highlightbackground=COLOR_PRIMARY, highlightthickness=2))
            card.bind("<FocusOut>", lambda e: card.configure(bg=BG_SURFACE_CARD, highlightbackground=BORDER_DEFAULT, highlightthickness=1))

        return card

    def _build_charts_section(self, parent):
        if not self._is_manager():
            self.chart_canvas = None
            self.category_container = None
            self.lbl_peak_hour = None
            return

        charts_row = tk.Frame(parent, bg=BG_MAIN_CANVAS)
        charts_row.pack(fill="x", pady=(SP_0, SP_10))

        # Manager View: Hourly Sales Trend & Category Contribution Breakdown
        left_box = _DashboardPanelCard(
            charts_row, title="Grafik Tren Penjualan per Jam (Hari Ini)",
            padx=SP_10, pady=SP_8
        )
        left_box.pack(side="left", fill="both", expand=True, padx=(SP_0, SP_4))
        self.chart_box = left_box

        # Header bar for Peak Hour insight (netral tanpa emoji)
        self.lbl_peak_hour = tk.Label(
            left_box, text="", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, anchor="w"
        )
        self.lbl_peak_hour.pack(fill="x", pady=(0, SP_2))

        self.chart_canvas = tk.Canvas(left_box, bg=BG_SURFACE_CARD, height=145, highlightthickness=0)
        self.chart_canvas.pack(fill="both", expand=True)
        self.chart_canvas.bind("<Motion>", self._on_chart_hover)
        self.chart_canvas.bind("<Leave>", self._on_chart_leave)
        self.chart_canvas.bind("<Configure>", self._on_chart_canvas_resize)

        # Right: Category Distribution (lebar 380px + judul wrap dinamis agar tidak terpotong)
        right_box = _DashboardPanelCard(
            charts_row, title="Kontribusi Kategori Terlaris (Hari Ini)",
            padx=SP_10, pady=SP_8, width=scale_dpi(380)
        )
        right_box.pack(side="right", fill="both", padx=(SP_4, SP_0))
        right_box.pack_propagate(False)
        self.category_box = right_box

        self.category_container = tk.Frame(right_box, bg=BG_SURFACE_CARD)
        self.category_container.pack(fill="both", expand=True)

        self.lbl_cat_placeholder = tk.Label(
            self.category_container, text="Memuat data kategori...",
            font=FONT_MICRO, fg=TEXT_PLACEHOLDER, bg=BG_SURFACE_CARD
        )
        self.lbl_cat_placeholder.pack(pady=SP_16)

    def _on_chart_canvas_resize(self, event):
        """Redraw grafik saat kontainer grafik berubah ukuran secara signifikan."""
        if abs(event.width - getattr(self, "_last_rendered_chart_w", 0)) > 15:
            if getattr(self, "hourly_data", None):
                self._draw_hourly_chart(self.hourly_data)

    def _build_reporting_tables(self, parent):
        split_frame = tk.Frame(parent, bg=BG_MAIN_CANVAS)
        split_frame.pack(fill="both", expand=True)

        if self._is_manager():
            # Manager View: Tabel 10 Produk Terlaris Toko (tanpa scrollbar internal — hanya 1 scrollbar halaman)
            self.tree_recent = None
            top_box = _DashboardPanelCard(
                split_frame, title="10 Produk Terlaris",
                padx=SP_10, pady=SP_8
            )
            top_box.pack(side="left", fill="both", expand=True)
            self.table_box = top_box

            tree_holder = tk.Frame(top_box, bg=BG_SURFACE_CARD)
            tree_holder.pack(fill="both", expand=True)

            cols_top = ("no", "barcode", "name", "category", "sold", "revenue", "pct")
            self.tree_top = ttk.Treeview(tree_holder, columns=cols_top, show="headings", selectmode="browse", height=6)
            self.tree_top.heading("no", text="#", anchor="center")
            self.tree_top.heading("barcode", text="Barcode", anchor="w")
            self.tree_top.heading("name", text="Nama Produk", anchor="w")
            self.tree_top.heading("category", text="Kategori", anchor="w")
            self.tree_top.heading("sold", text="Terjual", anchor="e")
            self.tree_top.heading("revenue", text="Total Omset", anchor="e")
            self.tree_top.heading("pct", text="Kontribusi (%)", anchor="e")

            self.tree_top.column("no", width=40, minwidth=36, anchor="center", stretch=False)
            self.tree_top.column("barcode", width=115, minwidth=95, anchor="w", stretch=False)
            self.tree_top.column("name", width=260, minwidth=180, anchor="w", stretch=True)
            self.tree_top.column("category", width=120, minwidth=90, anchor="w", stretch=False)
            self.tree_top.column("sold", width=80, minwidth=65, anchor="e", stretch=False)
            self.tree_top.column("revenue", width=125, minwidth=105, anchor="e", stretch=False)
            self.tree_top.column("pct", width=100, minwidth=85, anchor="e", stretch=False)

            setup_treeview_zebra_striping(self.tree_top)
            self.tree_top.pack(fill="both", expand=True)
        else:
            # Cashier View: Tabel Transaksi Terakhir Kasir (tanpa scrollbar internal — hanya 1 scrollbar halaman)
            self.tree_top = None
            recent_box = _DashboardPanelCard(
                split_frame, title="10 Transaksi Terakhir Saya (Hari Ini)",
                padx=SP_10, pady=SP_8
            )
            recent_box.pack(side="left", fill="both", expand=True)
            self.table_box = recent_box

            tree_holder = tk.Frame(recent_box, bg=BG_SURFACE_CARD)
            tree_holder.pack(fill="both", expand=True)

            cols_rec = ("trx_no", "time", "cashier", "cust", "method", "items", "total")
            self.tree_recent = ttk.Treeview(tree_holder, columns=cols_rec, show="headings", selectmode="browse", height=6)
            self.tree_recent.heading("trx_no", text="No. Struk", anchor="w")
            self.tree_recent.heading("time", text="Waktu", anchor="center")
            self.tree_recent.heading("cashier", text="Kasir", anchor="w")
            self.tree_recent.heading("cust", text="Pelanggan", anchor="w")
            self.tree_recent.heading("method", text="Metode", anchor="center")
            self.tree_recent.heading("items", text="Qty", anchor="e")
            self.tree_recent.heading("total", text="Total Bayar", anchor="e")

            self.tree_recent.column("trx_no", width=140, minwidth=110, anchor="w", stretch=False)
            self.tree_recent.column("time", width=70, minwidth=60, anchor="center", stretch=False)
            self.tree_recent.column("cashier", width=95, minwidth=70, anchor="w", stretch=False)
            self.tree_recent.column("cust", width=180, minwidth=120, anchor="w", stretch=True)
            self.tree_recent.column("method", width=85, minwidth=70, anchor="center", stretch=False)
            self.tree_recent.column("items", width=65, minwidth=50, anchor="e", stretch=False)
            self.tree_recent.column("total", width=115, minwidth=95, anchor="e", stretch=False)

            setup_treeview_zebra_striping(self.tree_recent)
            self.tree_recent.pack(fill="both", expand=True)

    @staticmethod
    def _format_axis_money(val: float) -> str:
        if val >= 1_000_000:
            s = f"{val / 1_000_000:.1f}".rstrip("0").rstrip(".").replace(".", ",")
            return f"Rp {s}jt"
        if val >= 1_000:
            return f"Rp {int(round(val / 1_000))}rb"
        return f"Rp {int(round(val))}"

    def _draw_hourly_chart(self, hourly_data):
        """
        Menggambar Grafik Garis / Linear Area Chart Penjualan per Jam dengan sumbu anti-tumpang-tindih & anti-potong.
        """
        if not getattr(self, "chart_canvas", None) or not self.chart_canvas.winfo_exists():
            return
        self.chart_canvas.delete("all")
        self.hourly_data = hourly_data
        self.chart_points = []

        w = self.chart_canvas.winfo_width()
        h = self.chart_canvas.winfo_height()
        if w < 50 or h < 50:
            parent_w = getattr(self, "_last_canvas_width", None) or (self.canvas_bg.winfo_width() if hasattr(self, "canvas_bg") else 0)
            w = max(540, parent_w - 440) if parent_w > 460 else 540
            h = 145
        self._last_rendered_chart_w = w

        axis_font = tkfont.Font(root=self.chart_canvas, font=FONT_MICRO)
        max_sales = max([float(d.get("sales") or 0.0) for d in hourly_data] + [100000.0])

        y_labels = [self._format_axis_money(max_sales * (1 - i / 2)) for i in range(3)]
        max_y_px = max((axis_font.measure(txt) for txt in y_labels), default=48)

        pad_left = max(64, max_y_px + 12)
        pad_right = 20
        pad_top = 16
        pad_bottom = 26

        chart_w = max(40, w - pad_left - pad_right)
        chart_h = max(40, h - pad_top - pad_bottom)

        # Draw Grid lines (3 horizontal dashed lines)
        for i, val_text in enumerate(y_labels):
            y = pad_top + chart_h * (i / 2)
            self.chart_canvas.create_line(pad_left, y, w - pad_right, y, fill=BG_MAIN_CANVAS, dash=(3, 3))
            self.chart_canvas.create_text(
                pad_left - 8, y, text=val_text, font=FONT_MICRO, fill=TEXT_PLACEHOLDER, anchor="e"
            )

        # Baseline
        self.chart_canvas.create_line(pad_left, pad_top + chart_h, w - pad_right, pad_top + chart_h, fill=BORDER_DEFAULT, width=1)

        n = len(hourly_data)
        if n == 0:
            return

        slot_w = chart_w / max(1, n - 1)
        poly_coords = [pad_left, pad_top + chart_h]
        line_coords = []

        # Anti-tumpang-tindih & anti-potong label sumbu X berbasis lebar piksel aktual
        drawn_x_labels = []  # (index, item_id, right_x)
        x_y = pad_top + chart_h + 12

        for i, item in enumerate(hourly_data):
            sales = float(item.get("sales") or 0.0)
            cx = pad_left + i * slot_w
            cy = pad_top + chart_h - (sales / max_sales * chart_h if max_sales > 0 else 0)

            poly_coords.extend([cx, cy])
            line_coords.extend([cx, cy])
            self.chart_points.append((cx, cy, item))

            raw_lbl = str(item.get("hour") or item.get("date") or "").strip()
            lbl_str = self._fmt_time_id(raw_lbl) if ":" in raw_lbl else raw_lbl
            if not lbl_str:
                continue
            lw = axis_font.measure(lbl_str)
            if i == 0:
                anchor, left_x, right_x = "w", cx, cx + lw
            elif i == n - 1:
                anchor, left_x, right_x = "e", cx - lw, cx
            else:
                anchor, left_x, right_x = "center", cx - lw / 2, cx + lw / 2

            if right_x > w - 4:
                continue
            if i == n - 1 and drawn_x_labels:
                while drawn_x_labels and drawn_x_labels[-1][0] != 0 and left_x < drawn_x_labels[-1][2] + 12:
                    _, prev_tid, _ = drawn_x_labels.pop()
                    self.chart_canvas.delete(prev_tid)
            if not drawn_x_labels or left_x >= drawn_x_labels[-1][2] + 12:
                tid = self.chart_canvas.create_text(
                    cx, x_y, text=lbl_str, font=FONT_MICRO, fill=TEXT_PLACEHOLDER, anchor=anchor
                )
                drawn_x_labels.append((i, tid, right_x))

        # Close polygon under the line for soft green area fill
        poly_coords.extend([pad_left + (n - 1) * slot_w, pad_top + chart_h])
        if len(poly_coords) >= 6:
            self.chart_canvas.create_polygon(poly_coords, fill=BG_SUCCESS, outline="", smooth=True)

        # Smooth Linear Polyline
        if len(line_coords) >= 4:
            self.chart_canvas.create_line(line_coords, fill=COLOR_GREEN_HOVER, width=2, smooth=True, capstyle="round", joinstyle="round")

        # Circular Node Points on each hour
        for cx, cy, item in self.chart_points:
            sales = float(item.get("sales") or 0.0)
            node_fill = COLOR_GREEN_HOVER if sales > 0 else BORDER_DEFAULT
            ix, iy = int(cx), int(cy)
            self.chart_canvas.create_oval(ix - 3, iy - 3, ix + 3, iy + 3, fill=BG_SURFACE_CARD, outline=node_fill, width=2)

    def _on_chart_hover(self, event):
        if not getattr(self, "chart_canvas", None) or not self.chart_canvas.winfo_exists():
            return
        x, y = event.x, event.y
        hovered_item = None
        closest_dist = 25.0
        active_cx, active_cy = 0, 0

        for cx, cy, item in getattr(self, "chart_points", []):
            dist = ((x - cx)**2 + (y - cy)**2)**0.5
            if dist < closest_dist:
                closest_dist = dist
                hovered_item = item
                active_cx, active_cy = int(cx), int(cy)

        self.chart_canvas.delete("tooltip")
        self.chart_canvas.delete("active_node")

        if hovered_item:
            # Highlight Active Node
            self.chart_canvas.create_oval(
                active_cx - 5, active_cy - 5, active_cx + 5, active_cy + 5,
                fill=COLOR_SKY, outline=BG_SIDEBAR_ACTIVE, width=2, tags="active_node"
            )

            sales_txt = format_rupiah(hovered_item.get("sales") or 0)
            count_txt = f"{hovered_item.get('count') or 0} trx"
            raw_time_lbl = str(hovered_item.get("hour") or hovered_item.get("date") or "")
            time_lbl = self._fmt_time_id(raw_time_lbl) if ":" in raw_time_lbl else raw_time_lbl
            prefix = "Jam " if ":" in raw_time_lbl else "Tgl "
            text = f"{prefix}{time_lbl}: {sales_txt} ({count_txt})"
            
            tip_font = tkfont.Font(root=self.chart_canvas, font=FONT_LABEL)
            half_w = max(65, (tip_font.measure(text) // 2) + 12)
            cv_w = max(half_w * 2 + 8, self.chart_canvas.winfo_width())
            box_x = int(min(max(active_cx, half_w + 4), cv_w - half_w - 4))
            box_y = int(max(18, active_cy - 20))

            self.chart_canvas.create_rectangle(
                box_x - half_w, box_y - 12, box_x + half_w, box_y + 12,
                fill=BG_SIDEBAR_ACTIVE, outline=COLOR_SKY, width=1, tags="tooltip"
            )
            self.chart_canvas.create_text(
                box_x, box_y, text=text, font=FONT_LABEL, fill=TEXT_ON_DARK, justify="center", tags="tooltip"
            )

    def _on_chart_leave(self, event):
        if not getattr(self, "chart_canvas", None) or not self.chart_canvas.winfo_exists():
            return
        self.chart_canvas.delete("tooltip")
        self.chart_canvas.delete("active_node")

    def _render_category_breakdown(self, category_sales, today_sales):
        if not getattr(self, "category_container", None) or not self.category_container.winfo_exists():
            return
        for child in self.category_container.winfo_children():
            child.destroy()

        if not category_sales:
            tk.Label(
                self.category_container, text="Belum ada transaksi kategori hari ini.",
                font=FONT_ITALIC, fg=TEXT_PLACEHOLDER, bg=BG_SURFACE_CARD
            ).pack(pady=SP_20)
            return

        total_base = sum(float(item.get("revenue") or 0.0) for item in category_sales)
        today_sales_f = float(today_sales or 0.0)
        if total_base <= 0:
            total_base = today_sales_f if today_sales_f > 0 else 1.0

        cat_colors = CHART_PALETTE

        for i, item in enumerate(category_sales[:4]):
            cat_name = item.get("category", "Umum")
            rev = float(item.get("revenue") or 0.0)
            pct = (rev / total_base * 100) if total_base > 0 else 0.0
            color = cat_colors[i % len(cat_colors)]

            row_frame = tk.Frame(self.category_container, bg=BG_SURFACE_CARD)
            row_frame.pack(fill="x", pady=SP_2)

            top_line = tk.Frame(row_frame, bg=BG_SURFACE_CARD)
            top_line.pack(fill="x")

            tk.Label(
                top_line, text=f"• {cat_name}", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD
            ).pack(side="left")

            tk.Label(
                top_line, text=f"{format_rupiah(rev)} ({self._fmt_pct(pct)})", font=FONT_MICRO, fg=TEXT_PLACEHOLDER, bg=BG_SURFACE_CARD
            ).pack(side="right")

            # Mini Progress bar
            bar_bg = tk.Frame(row_frame, bg=BG_MAIN, height=4)
            bar_bg.pack(fill="x", pady=(SP_2, SP_4))
            bar_fill = tk.Frame(bar_bg, bg=color, height=4)
            bar_fill.place(relx=0, rely=0, relwidth=max(0.02, min(1.0, pct / 100)), relheight=1.0)

    def load_data(self, force=False):
        now = time.time()
        store_id = client_config.get("store_id", 1)
        period = getattr(self, "current_period", "today")
        fetch_key = (store_id, period)
        # TTL Cache 30 Detik hanya berlaku jika store_id & period sama dengan cache terakhir
        if (
            not force
            and getattr(self, "_last_fetch_time", 0)
            and (now - self._last_fetch_time < 30)
            and getattr(self, "_last_fetch_key", None) == fetch_key
        ):
            return

        self._load_seq = getattr(self, "_load_seq", 0) + 1
        req_seq = self._load_seq

        def _fetch():
            return api_client.get_dashboard_summary(store_id=store_id, period=period)

        def _update_ui(data):
            if not data or not self.winfo_exists() or getattr(self, "_load_seq", 0) != req_seq:
                return

            # Cek apakah layout role perlu di-rebuild (misal pergantian user kasir <-> admin)
            curr_mgr = bool(data.get("is_manager", self._is_manager()))
            if curr_mgr != getattr(self, "_rendered_is_manager", None):
                self._rendered_is_manager = curr_mgr
                self._render_dashboard_content()

            # Set cache timestamp & key hanya setelah data berhasil diambil
            self._last_fetch_time = time.time()
            self._last_fetch_key = fetch_key

            now_str = data.get("server_time") or datetime.now().strftime("%H:%M:%S")
            if hasattr(self.main_app, "set_topbar_sync_time"):
                self.main_app.set_topbar_sync_time(f"{self._fmt_time_id(now_str)} WIB")

            period_lbl = str(data.get("period_label") or "Hari Ini").strip()
            if hasattr(self, "lbl_kpi_title"):
                if curr_mgr:
                    self.lbl_kpi_title.configure(text=f"Indikator Kinerja Utama — {period_lbl}")
                else:
                    self.lbl_kpi_title.configure(text="Ringkasan Penjualan & Shift Saya — Hari Ini")

            today_sales = data.get("today_sales", 0.0) or 0.0
            today_trxs = data.get("today_transactions", 0) or 0
            avg_basket = data.get("avg_basket_size", 0.0) or 0.0
            sales_growth = data.get("sales_growth_pct")
            sales_growth_text = data.get("sales_growth_text")

            # 1. Kartu Utama 1: Omset (netral saat normal; semantik merah hanya jika turun)
            if "today_sales" in self.cards:
                self.cards["today_sales"].configure(text=format_rupiah(today_sales), fg=TEXT_PRIMARY)
            if "today_sales_sub" in self.cards:
                self.cards["today_sales_sub"].configure(
                    text=f"Rata-rata: {format_rupiah(avg_basket)}"
                )
            if "today_sales_growth" in self.cards:
                if sales_growth_text:
                    col = COLOR_DANGER if (sales_growth or 0) < 0 else TEXT_SECONDARY
                    self.cards["today_sales_growth"].configure(text=self._fmt_pct_in_text(sales_growth_text), fg=col)
                elif sales_growth is not None:
                    growth_sign = "+" if sales_growth > 0 else ""
                    col = COLOR_DANGER if sales_growth < 0 else TEXT_SECONDARY
                    self.cards["today_sales_growth"].configure(text=f"({growth_sign}{self._fmt_pct(sales_growth)})", fg=col)
                else:
                    self.cards["today_sales_growth"].configure(text="")

            # 2. Kartu Utama 2: Transaksi (Manager) / Shift Saya (Kasir)
            if curr_mgr:
                if "today_transactions" in self.cards:
                    self.cards["today_transactions"].configure(text=f"{today_trxs} Trx", fg=TEXT_PRIMARY)
                if "today_transactions_sub" in self.cards:
                    self.cards["today_transactions_sub"].configure(text=f"Rata-rata: {format_rupiah(avg_basket)}")

                net_profit = data.get("net_profit", 0.0) or 0.0
                net_margin = data.get("net_margin_pct", 0.0) or 0.0
                cogs_val = data.get("total_cogs", 0.0) or 0.0
                if "net_profit" in self.cards:
                    self.cards["net_profit"].configure(
                        text=format_rupiah(net_profit),
                        fg=COLOR_DANGER if net_profit < 0 else TEXT_PRIMARY
                    )
                if "net_profit_sub" in self.cards:
                    self.cards["net_profit_sub"].configure(
                        text=f"Margin {self._fmt_pct(net_margin)} · HPP {format_rupiah(cogs_val)}"
                    )
            else:
                cashier_shift = data.get("cashier_shift")
                if "cashier_shift_title" in self.cards:
                    if cashier_shift:
                        shift_no = cashier_shift.get("shift_number", "SH-01")
                        reg_no = cashier_shift.get("register_no", "POS-01")
                        self.cards["cashier_shift_title"].configure(text=f"{shift_no} ({reg_no})", fg=TEXT_PRIMARY)
                    else:
                        self.cards["cashier_shift_title"].configure(text="Belum Ada Shift", fg=COLOR_WARNING)
                if "cashier_shift_sub" in self.cards:
                    if cashier_shift:
                        modal_val = cashier_shift.get("starting_cash", 0.0)
                        open_time = self._fmt_time_id(cashier_shift.get("opened_at", "-"))
                        self.cards["cashier_shift_sub"].configure(
                            text=f"Modal {format_rupiah(modal_val)} · Buka {open_time}"
                        )
                    else:
                        self.cards["cashier_shift_sub"].configure(text="Buka shift di menu [F2]")

            # 3. Retur Penjualan & Rasio Retur (merah hanya bila ada retur)
            today_return_amt = data.get("today_return_amount", 0.0) or 0.0
            today_return_cnt = data.get("today_return_count", 0) or 0
            ret_ratio = data.get("return_ratio_pct")
            ratio_str = f" · Rasio {self._fmt_pct(ret_ratio)}" if ret_ratio is not None else ""
            if "today_return" in self.cards:
                self.cards["today_return"].configure(
                    text=format_rupiah(today_return_amt),
                    fg=COLOR_DANGER if today_return_cnt > 0 else TEXT_PRIMARY
                )
            if "today_return_sub" in self.cards:
                self.cards["today_return_sub"].configure(
                    text=f"{today_return_cnt} kasus{ratio_str}"
                )

            # 4. Kartu Utama 4: Kas Laci (Manager)
            if curr_mgr and "cash_in_drawer" in self.cards:
                cid = data.get("cash_in_drawer") or {}
                exp_cash = cid.get("expected_cash", 0.0) or 0.0
                init_cash = cid.get("initial_cash", 0.0) or 0.0
                cash_in = cid.get("cash_sales", 0.0) or 0.0
                cash_out = cid.get("cash_out", 0.0) or 0.0
                self.cards["cash_in_drawer"].configure(
                    text=format_rupiah(exp_cash),
                    fg=COLOR_DANGER if exp_cash < 0 else TEXT_PRIMARY
                )
                if "cash_in_drawer_sub" in self.cards:
                    self.cards["cash_in_drawer_sub"].configure(
                        text=f"Modal {format_rupiah(init_cash)} · Masuk {format_rupiah(cash_in)} · Keluar {format_rupiah(cash_out)}"
                    )

            # 5. Baris Ringkas: Non-Tunai (Manager) / Kas Laci (Kasir)
            qris_val = data.get("today_qris", 0) or 0.0
            debit_val = data.get("today_debit", 0) or 0.0
            credit_val = data.get("today_credit", 0) or 0.0
            non_cash_val = qris_val + debit_val + credit_val
            if curr_mgr:
                if "pay_breakdown_title" in self.cards:
                    self.cards["pay_breakdown_title"].configure(text=format_rupiah(non_cash_val), fg=TEXT_PRIMARY)
                if "pay_breakdown_sub" in self.cards:
                    self.cards["pay_breakdown_sub"].configure(
                        text=f"QRIS {format_rupiah(qris_val)} · EDC {format_rupiah(debit_val)} · Bon {format_rupiah(credit_val)}"
                    )
            else:
                cash_val = data.get("today_cash", 0) or 0.0
                if "pay_breakdown_title" in self.cards:
                    self.cards["pay_breakdown_title"].configure(text=format_rupiah(cash_val), fg=TEXT_PRIMARY)
                if "pay_breakdown_sub" in self.cards:
                    self.cards["pay_breakdown_sub"].configure(
                        text=f"Non-Tunai: {format_rupiah(non_cash_val)}"
                    )

            # 6. Kartu Utama 3: Stok Kritis (merah hanya bila low_stock > 0)
            tot_prod = data.get("total_products", 0) or 0
            low_stock = data.get("low_stock_count", 0) or 0
            if "total_products" in self.cards:
                self.cards["total_products"].configure(
                    text=f"{low_stock} Item",
                    fg=COLOR_DANGER if low_stock > 0 else TEXT_PRIMARY
                )
            if "stock_sub" in self.cards:
                tot_prod_str = f"{tot_prod:,}".replace(",", ".")
                exp_soon = data.get("expiring_soon_count") or 0
                exp_str = f" · Exp <30hr: {exp_soon}" if exp_soon > 0 else ""
                self.cards["stock_sub"].configure(text=f"Dari {tot_prod_str} produk aktif{exp_str}")

            # 7. Baris Ringkas: Tagihan & Piutang Jatuh Tempo (merah hanya bila ada tunggakan)
            if curr_mgr and "due_alerts_title" in self.cards:
                da = data.get("due_alerts") or {}
                ap_cnt = da.get("ap_due_count", 0) or 0
                ap_amt = da.get("ap_due_amount", 0.0) or 0.0
                ar_cnt = da.get("ar_due_count", 0) or 0
                ar_amt = da.get("ar_due_amount", 0.0) or 0.0
                tot_due = ap_cnt + ar_cnt
                if tot_due > 0:
                    self.cards["due_alerts_title"].configure(
                        text=f"Hutang: {ap_cnt} | Piutang: {ar_cnt}", fg=COLOR_DANGER
                    )
                    if "due_alerts_sub" in self.cards:
                        self.cards["due_alerts_sub"].configure(
                            text=f"Jatuh tempo {format_rupiah(ap_amt + ar_amt)}"
                        )
                else:
                    self.cards["due_alerts_title"].configure(
                        text="Semua Lancar", fg=TEXT_PRIMARY
                    )
                    if "due_alerts_sub" in self.cards:
                        self.cards["due_alerts_sub"].configure(
                            text="Tidak ada jatuh tempo"
                        )

            # 8. Baris Ringkas: Shift Aktif (merah hanya bila ada void)
            if "active_shifts" in self.cards:
                act_shifts = data.get("active_shifts", 0) or 0
                self.cards["active_shifts"].configure(text=f"{act_shifts} Shift", fg=TEXT_PRIMARY)
            if "shift_sub" in self.cards:
                void_cnt = data.get("today_void_count", 0) or 0
                void_amt = data.get("today_void_amount", 0.0) or 0.0
                if void_cnt > 0:
                    self.cards["shift_sub"].configure(text=f"Void: {void_cnt} Trx ({format_rupiah(void_amt)})", fg=COLOR_DANGER)
                else:
                    station_id = client_config.get("station_id") or client_config.get("register_no") or "POS-01"
                    self.cards["shift_sub"].configure(text=f"Stasiun {station_id}", fg=TEXT_PLACEHOLDER)

            # Jam Sibuk / Puncak Transaksi (Title Case, tanpa emoji, format jam titik)
            curr_period = getattr(self, "current_period", "today")
            if curr_mgr and hasattr(self, "lbl_peak_hour") and self.lbl_peak_hour:
                if curr_period == "today":
                    peak_h = data.get("peak_hour")
                    if peak_h:
                        self.lbl_peak_hour.configure(
                            text=f"Jam Sibuk: {self._fmt_time_id(peak_h.get('hour'))} ({format_rupiah(peak_h.get('sales', 0))}, {peak_h.get('count', 0)} Trx)"
                        )
                    else:
                        self.lbl_peak_hour.configure(text="")
                else:
                    self.lbl_peak_hour.configure(text="")

            # 7. Draw Linear Trend Chart (Title Case)
            if curr_mgr and getattr(self, "chart_canvas", None) is not None:
                if curr_period == "today":
                    trend_list = data.get("hourly_sales", [])
                    box_title = "Grafik Tren Penjualan per Jam (Hari Ini)"
                elif curr_period == "week":
                    trend_list = data.get("daily_trend", [])
                    box_title = "Grafik Tren Penjualan Harian (7 Hari Terakhir)"
                else:
                    trend_list = data.get("daily_trend", [])
                    box_title = "Grafik Tren Penjualan Harian (Bulan Ini)"

                if hasattr(self, "chart_box") and self.chart_box and self.chart_box.winfo_exists():
                    self.chart_box.configure(text=box_title)

                self._draw_hourly_chart(trend_list)

            # 8. Render Category Breakdown (Khusus Manager)
            if curr_mgr and getattr(self, "category_box", None) is not None and self.category_box.winfo_exists():
                self.category_box.configure(text=f"Kontribusi Kategori Terlaris ({period_lbl})")
            if curr_mgr and getattr(self, "category_container", None) is not None:
                cat_list = data.get("category_sales", [])
                self._render_category_breakdown(cat_list, today_sales)

            # 9. Update Top Selling Products Table (tanpa garis samping & tanpa kalimat ganda)
            if curr_mgr and getattr(self, "tree_top", None) is not None:
                self.tree_top.delete(*self.tree_top.get_children())
                top_prods = data.get("top_selling_products", [])
                if not top_prods:
                    self.tree_top.configure(height=6)
                    sync_tree_empty_state(
                        self.tree_top,
                        title="Belum ada penjualan produk pada periode ini.",
                        subtitle="",
                        action_text="Segarkan",
                        on_action=lambda: self.load_data(force=True),
                        bordered=False,
                    )
                else:
                    self.tree_top.configure(height=max(4, min(10, len(top_prods))))
                    for i, p in enumerate(top_prods, start=1):
                        self.tree_top.insert("", "end", tags=(get_zebra_tag(i),), values=(
                            f"#{i}",
                            p.get("barcode", "-"),
                            p.get("name", "-"),
                            p.get("category", "Umum"),
                            f"{p.get('total_sold', 0)} pcs",
                            format_rupiah(p.get("revenue", 0)),
                            self._fmt_pct(p.get("pct", 0.0)),
                        ))
                    sync_tree_empty_state(self.tree_top)

            # 9. Update Recent Transactions Table (Khusus Kasir)
            if getattr(self, "tree_recent", None) is not None:
                self.tree_recent.delete(*self.tree_recent.get_children())
                rec_trxs = data.get("recent_transactions", [])
                if not rec_trxs:
                    self.tree_recent.configure(height=6)
                    sync_tree_empty_state(
                        self.tree_recent,
                        title="Belum ada transaksi pada shift ini.",
                        subtitle="",
                        action_text="Buka Kasir [F1]",
                        on_action=lambda: self.main_app.switch_to_tab("pos") if hasattr(self.main_app, "switch_to_tab") else None,
                        bordered=False,
                    )
                else:
                    self.tree_recent.configure(height=max(4, min(10, len(rec_trxs))))
                    for idx, t in enumerate(rec_trxs):
                        self.tree_recent.insert("", "end", tags=(get_zebra_tag(idx),), values=(
                            t.get("transaction_no", "-"),
                            self._fmt_time_id(t.get("time", "-")),
                            t.get("cashier", "-"),
                            t.get("customer", "Umum"),
                            t.get("method", "CASH"),
                            f"{t.get('items_count', 1)} item",
                            format_rupiah(t.get("grand_total", 0))
                        ))
                    sync_tree_empty_state(self.tree_recent)

        def _on_error(err):
            if not self.winfo_exists() or getattr(self, "_load_seq", 0) != req_seq:
                return
            logger.error(f"[Dashboard] Gagal memuat ringkasan KPI bisnis: {err}")
            messagebox.showerror("Gagal Memuat Dashboard", f"Gagal memuat data ringkasan KPI dashboard:\n{err}", parent=self)

        run_in_background(_fetch, on_done=_update_ui, on_error=_on_error, root=self)
