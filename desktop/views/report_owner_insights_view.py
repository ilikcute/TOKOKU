"""
Pusat Keputusan Owner — 4 Tab Analitik Strategis dalam Satu Layar:
1. Target & Event (Target Omset/Margin, Proyeksi Run-Rate, Pola Kalender, Member Pasif/VIP)
2. Rekomendasi Promo & Bundling (Near-Expiry FIFO, Overstock, Margin Tinggi, Bundling, ROI Promo)
3. Jam Sibuk & Jadwal Staf (Matriks Hari x Jam vs Kehadiran & Lembur Staf)
4. Efisiensi Biaya & Kebocoran (Beban GL MoM, Shrinkage, Shortage/Void, Dead Stock, Lembur)
"""

from datetime import timedelta
import tkinter as tk
from tkinter import ttk, messagebox, filedialog

from desktop.api_client import api_client, run_in_background
from desktop.config import client_config
from desktop.design_system import FlatCardFrame, ds_filter_combobox, ds_filter_label, ds_search_entry
from desktop.export_helper import export_records_to_csv
from desktop.locale_id import get_today_wib, parse_date_input, parse_rupiah_input
from desktop.spacing import SP_0, SP_2, SP_4, SP_6, SP_8, SP_10, SP_12, SP_16
from desktop.styles import (
    BG_INPUT_MUTED,
    BG_MAIN,
    BG_SURFACE_CARD,
    BORDER_DEFAULT,
    COLOR_BLUE,
    COLOR_DANGER,
    COLOR_PRIMARY,
    COLOR_SUCCESS,
    COLOR_WARNING,
    FONT_NAME,
    TEXT_MUTED,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
    format_rupiah,
    get_zebra_tag,
    setup_treeview_zebra_striping,
)
from desktop.views.button_helper import (
    create_btn_datepicker,
    create_btn_outline,
    create_btn_primary,
    create_btn_secondary,
    create_btn_success,
)
from desktop.views.datepicker_modal import DatePickerModal
from desktop.views.pagination_helper import TablePaginator


class ReportOwnerInsightsView(tk.Frame):
    """Pusat Keputusan Owner: Target & Event, Promo & Bundling, Jam Sibuk Staf, dan Efisiensi Biaya."""

    _MONTH_NAMES = [
        "01 - Januari", "02 - Februari", "03 - Maret", "04 - April",
        "05 - Mei", "06 - Juni", "07 - Juli", "08 - Agustus",
        "09 - September", "10 - Oktober", "11 - November", "12 - Desember",
    ]
    _PROMO_MODES = [
        "Near-Expiry (FIFO)",
        "Overstock / Slow-Moving",
        "Margin Tinggi - Lambat",
        "Pasangan Bundling",
        "ROI Promo Aktif",
    ]

    def __init__(self, parent, main_app):
        super().__init__(parent, bg=BG_MAIN)
        self.main_app = main_app
        self._data_cache = {}
        self._loaded_tabs = set()
        self._stores_data = []
        self._stores_ready = False
        self._promo_rows = []
        self._member_rows = []
        self._staff_rows = []
        self._cost_rows = []
        self._build_ui()
        self._load_stores_and_init()

    def _has_perm(self, perm_keys) -> bool:
        app = getattr(self, "main_app", None)
        if app and hasattr(app, "has_permission"):
            return bool(app.has_permission(perm_keys))
        return True

    def _is_admin_or_all_stores(self) -> bool:
        app = getattr(self, "main_app", None)
        user = (getattr(app, "current_user", None) or getattr(app, "active_user", None)) if app else None
        if not user or not isinstance(user, dict):
            return True
        role_str = str(user.get("role") or user.get("role_name") or "").strip().lower()
        perms = user.get("permissions") or []
        if role_str == "admin" or (isinstance(perms, list) and "*" in perms):
            return True
        return user.get("warehouse_store_id") is None

    def _load_stores_and_init(self):
        def _fetch():
            return api_client.get_stores() or []

        def _done(stores):
            if not self.winfo_exists():
                return
            self._stores_data = stores if isinstance(stores, list) else []
            allow_all = self._is_admin_or_all_stores()
            cur_id = client_config.get("store_id")
            if allow_all:
                opts = ["Semua Cabang (Konsolidasi)"] + [f"{s.get('id')} - {s.get('name')}" for s in self._stores_data if s.get("id")]
            else:
                app = getattr(self, "main_app", None)
                user = (getattr(app, "current_user", None) or getattr(app, "active_user", None)) if app else {}
                scoped_id = (user.get("warehouse_store_id") if isinstance(user, dict) else None) or cur_id or 1
                matched = [f"{s.get('id')} - {s.get('name')}" for s in self._stores_data if s.get("id") == scoped_id]
                opts = matched or [f"{scoped_id} - Cabang #{scoped_id}"]
                cur_id = scoped_id

            self.cb_store.configure(values=opts)
            selected = opts[0]
            if cur_id:
                for opt in opts:
                    if opt.startswith(f"{cur_id} -"):
                        selected = opt
                        break
            self.cb_store.set(selected)
            self._stores_ready = True
            self.load_active_tab(force=True)

        def _err(_err):
            if not self.winfo_exists():
                return
            if not self._is_admin_or_all_stores():
                sid = client_config.get("store_id") or 1
                opts = [f"{sid} - Cabang #{sid}"]
                self.cb_store.configure(values=opts)
                self.cb_store.set(opts[0])
            self._stores_ready = True
            self.load_active_tab(force=True)

        run_in_background(_fetch, on_done=_done, on_error=_err, root=self)

    def _store_id(self):
        if hasattr(self, "cb_store"):
            val = (self.cb_store.get() or "").strip()
            if val and "Semua Cabang" not in val and " - " in val:
                head = val.split(" - ", 1)[0].strip()
                if head.isdigit():
                    return int(head)
            if "Semua Cabang" in val and self._is_admin_or_all_stores():
                return None
        return client_config.get("store_id") or None

    def _on_filter_changed(self):
        self._loaded_tabs.clear()
        self._data_cache.clear()
        self.load_active_tab(force=True)

    def _build_kpi_row(self, parent, defs):
        card = FlatCardFrame(parent, fg_color=BG_SURFACE_CARD, corner_radius=10, border_width=1, border_color=BORDER_DEFAULT)
        card.pack(fill="x", pady=(SP_0, SP_8))
        grid = tk.Frame(card, bg=BG_SURFACE_CARD, padx=SP_10, pady=SP_8)
        grid.pack(fill="x")
        for i in range(len(defs)):
            grid.columnconfigure(i, weight=1)
        labels = {}
        for col, (title, key, default_val, color) in enumerate(defs):
            box = tk.Frame(grid, bg=BG_INPUT_MUTED, highlightbackground=BORDER_DEFAULT, highlightthickness=1, padx=SP_10, pady=SP_6)
            box.grid(row=0, column=col, padx=SP_4, sticky="nsew")
            tk.Label(box, text=title, font=(FONT_NAME, 9, "bold"), fg=TEXT_MUTED, bg=BG_INPUT_MUTED).pack(anchor="w")
            val_lbl = tk.Label(box, text=default_val, font=(FONT_NAME, 12, "bold"), fg=color, bg=BG_INPUT_MUTED)
            val_lbl.pack(anchor="w", pady=(SP_2, SP_0))
            sub_lbl = tk.Label(box, text="-", font=(FONT_NAME, 9), fg=TEXT_SECONDARY, bg=BG_INPUT_MUTED)
            sub_lbl.pack(anchor="w")
            labels[key] = (val_lbl, sub_lbl)
        return labels

    def _build_tree(self, parent, cols, height=11):
        wrap = tk.Frame(parent, bg=BG_SURFACE_CARD)
        wrap.pack(fill="both", expand=True)
        vsb = ttk.Scrollbar(wrap, orient="vertical")
        hsb = ttk.Scrollbar(wrap, orient="horizontal")
        tree = ttk.Treeview(wrap, columns=[c[0] for c in cols], show="headings", height=height, yscrollcommand=vsb.set, xscrollcommand=hsb.set)
        vsb.configure(command=tree.yview)
        hsb.configure(command=tree.xview)
        for cid, heading, width, anchor in cols:
            tree.heading(cid, text=heading)
            tree.column(cid, width=width, anchor=anchor)
        vsb.pack(side="right", fill="y")
        hsb.pack(side="bottom", fill="x")
        tree.pack(side="left", fill="both", expand=True)
        setup_treeview_zebra_striping(tree)
        return tree

    def _build_ui(self):
        today = get_today_wib()
        container = tk.Frame(self, bg=BG_MAIN, padx=SP_16, pady=SP_12)
        container.pack(fill="both", expand=True)

        # Header + Filter Global
        top_card = FlatCardFrame(container, fg_color=BG_SURFACE_CARD, corner_radius=10, border_width=1, border_color=BORDER_DEFAULT)
        top_card.pack(fill="x", pady=(SP_0, SP_10))
        top_inner = tk.Frame(top_card, bg=BG_SURFACE_CARD, padx=SP_16, pady=SP_10)
        top_inner.pack(fill="x")

        r1 = tk.Frame(top_inner, bg=BG_SURFACE_CARD)
        r1.pack(fill="x", pady=(SP_0, SP_6))
        tk.Label(
            r1,
            text="PUSAT KEPUTUSAN OWNER — TARGET, PROMO, JADWAL STAF & EFISIENSI BIAYA",
            font=(FONT_NAME, 11, "bold"),
            fg=COLOR_PRIMARY,
            bg=BG_SURFACE_CARD,
        ).pack(side="left")

        create_btn_secondary(r1, text="Segarkan", size="sm", command=self._on_filter_changed).pack(side="right")
        create_btn_outline(r1, text="Ekspor CSV Tab Ini", size="sm", command=self._export_active_tab_csv).pack(side="right", padx=(SP_0, SP_4))
        create_btn_outline(r1, text="Kelola Promo", size="sm", command=self._open_promo_module).pack(side="right", padx=(SP_0, SP_4))

        r2 = tk.Frame(top_inner, bg=BG_SURFACE_CARD)
        r2.pack(fill="x")

        ds_filter_label(r2, text="Cabang:").pack(side="left", padx=(SP_0, SP_4))
        self.cb_store = ds_filter_combobox(
            r2, values=["Semua Cabang (Konsolidasi)"], width=22,
            command=lambda _e: self._stores_ready and self._on_filter_changed(),
        )
        self.cb_store.current(0)
        self.cb_store.pack(side="left", padx=(SP_0, SP_8))

        ds_filter_label(r2, text="Bulan Target:").pack(side="left", padx=(SP_0, SP_4))
        self.cb_month = ds_filter_combobox(
            r2, values=self._MONTH_NAMES, width=15,
            command=lambda _e: self._stores_ready and self._on_filter_changed(),
        )
        self.cb_month.current(today.month - 1)
        self.cb_month.pack(side="left", padx=(SP_0, SP_4))

        years = [str(y) for y in range(today.year - 2, today.year + 2)]
        self.cb_year = ds_filter_combobox(
            r2, values=years, width=7,
            command=lambda _e: self._stores_ready and self._on_filter_changed(),
        )
        self.cb_year.set(str(today.year))
        self.cb_year.pack(side="left", padx=(SP_0, SP_12))

        ds_filter_label(r2, text="Rentang Analisis (maks 90 hr):").pack(side="left", padx=(SP_0, SP_4))
        self.ent_start = ds_search_entry(r2, placeholder="", width=11, font=(FONT_NAME, 9))
        self.ent_start.insert(0, (today - timedelta(days=29)).strftime("%Y-%m-%d"))
        self.ent_start.pack(side="left", padx=(SP_0, SP_2))
        create_btn_datepicker(r2, size="filter", command=lambda: DatePickerModal(self.winfo_toplevel(), target_entry=self.ent_start, companion_entry=self.ent_end, max_range_days=90)).pack(side="left", padx=(SP_0, SP_4))

        tk.Label(r2, text="s/d", font=(FONT_NAME, 9), fg=TEXT_MUTED, bg=BG_SURFACE_CARD).pack(side="left", padx=SP_2)
        self.ent_end = ds_search_entry(r2, placeholder="", width=11, font=(FONT_NAME, 9))
        self.ent_end.insert(0, today.strftime("%Y-%m-%d"))
        self.ent_end.pack(side="left", padx=(SP_0, SP_2))
        create_btn_datepicker(r2, size="filter", command=lambda: DatePickerModal(self.winfo_toplevel(), target_entry=self.ent_end, companion_entry=self.ent_start, max_range_days=90)).pack(side="left", padx=(SP_0, SP_8))

        create_btn_primary(r2, text="Terapkan", size="filter", command=self._on_filter_changed).pack(side="left")

        self.lbl_status = tk.Label(r2, text="", font=(FONT_NAME, 9), fg=TEXT_MUTED, bg=BG_SURFACE_CARD)
        self.lbl_status.pack(side="right")

        # Notebook 4 Tab
        self.notebook = ttk.Notebook(container)
        self.notebook.pack(fill="both", expand=True)
        self.notebook.bind("<<NotebookTabChanged>>", lambda e: self._stores_ready and self.load_active_tab(force=False))

        self.tab_target = tk.Frame(self.notebook, bg=BG_MAIN, padx=SP_4, pady=SP_8)
        self.tab_promo = tk.Frame(self.notebook, bg=BG_MAIN, padx=SP_4, pady=SP_8)
        self.tab_staff = tk.Frame(self.notebook, bg=BG_MAIN, padx=SP_4, pady=SP_8)
        self.tab_cost = tk.Frame(self.notebook, bg=BG_MAIN, padx=SP_4, pady=SP_8)

        self.notebook.add(self.tab_target, text="  1. Target & Event  ")
        self.notebook.add(self.tab_promo, text="  2. Rekomendasi Promo & Bundling  ")
        self.notebook.add(self.tab_staff, text="  3. Jam Sibuk & Jadwal Staf  ")
        self.notebook.add(self.tab_cost, text="  4. Efisiensi Biaya & Kebocoran  ")

        self._build_tab_target()
        self._build_tab_promo()
        self._build_tab_staff()
        self._build_tab_cost()
        if not self._has_perm("report_financial"):
            self.notebook.hide(self.tab_cost)

    # -------------------------------------------------------------------------
    # TAB 1: TARGET & EVENT + SEGMENTASI MEMBER
    # -------------------------------------------------------------------------
    def _build_tab_target(self):
        # Bar input Target Bulanan
        bar = FlatCardFrame(self.tab_target, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        bar.pack(fill="x", pady=(SP_0, SP_8))
        bi = tk.Frame(bar, bg=BG_SURFACE_CARD, padx=SP_12, pady=SP_8)
        bi.pack(fill="x")

        ds_filter_label(bi, text="Target Omset (Rp):").pack(side="left", padx=(SP_0, SP_4))
        self.ent_target_rev = ds_search_entry(bi, placeholder="cth: 150000000", width=16, font=(FONT_NAME, 9))
        self.ent_target_rev.pack(side="left", padx=(SP_0, SP_10))

        ds_filter_label(bi, text="Target Margin (%):").pack(side="left", padx=(SP_0, SP_4))
        self.ent_target_margin = ds_search_entry(bi, placeholder="20", width=6, font=(FONT_NAME, 9))
        self.ent_target_margin.insert(0, "20")
        self.ent_target_margin.pack(side="left", padx=(SP_0, SP_10))

        ds_filter_label(bi, text="Batas OPEX (%):").pack(side="left", padx=(SP_0, SP_4))
        self.ent_max_opex = ds_search_entry(bi, placeholder="15", width=6, font=(FONT_NAME, 9))
        self.ent_max_opex.insert(0, "15")
        self.ent_max_opex.pack(side="left", padx=(SP_0, SP_10))

        self.btn_save_target = create_btn_success(bi, text="Simpan Target", size="filter", command=self._save_target)
        self.btn_save_target.pack(side="left")
        if not self._has_perm(["report_financial", "settings_profile"]):
            self.btn_save_target.configure(state="disabled")

        self.kpi_target = self._build_kpi_row(self.tab_target, [
            ("REALISASI BULAN INI", "mtd", "Rp 0", COLOR_PRIMARY),
            ("PROYEKSI AKHIR BULAN", "proj", "Rp 0", COLOR_BLUE),
            ("GAP & TARGET HARIAN", "gap", "Rp 0", COLOR_WARNING),
            ("POLA & RATA2 KERANJANG", "pat", "Rp 0", COLOR_SUCCESS),
        ])

        # Rekomendasi Event
        rec_card = FlatCardFrame(self.tab_target, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        rec_card.pack(fill="x", pady=(SP_0, SP_8))
        rec_in = tk.Frame(rec_card, bg=BG_SURFACE_CARD, padx=SP_10, pady=SP_6)
        rec_in.pack(fill="x")
        tk.Label(rec_in, text="REKOMENDASI EVENT & KEGIATAN PENUTUP TARGET", font=(FONT_NAME, 9, "bold"), fg=COLOR_PRIMARY, bg=BG_SURFACE_CARD).pack(anchor="w", pady=(SP_0, SP_4))
        self.tree_events = self._build_tree(rec_in, [
            ("priority", "Prioritas", 80, "center"),
            ("event_type", "Jenis Kegiatan", 160, "w"),
            ("title", "Saran Event", 240, "w"),
            ("reason", "Dasar Data Aktual", 320, "w"),
            ("action", "Langkah Eksekusi", 320, "w"),
        ], height=4)

        # Daftar Member Pasif / VIP Target Broadcast WA
        mem_card = FlatCardFrame(self.tab_target, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        mem_card.pack(fill="both", expand=True)
        mem_in = tk.Frame(mem_card, bg=BG_SURFACE_CARD, padx=SP_10, pady=SP_6)
        mem_in.pack(fill="both", expand=True)
        self.lbl_mem_hdr = tk.Label(mem_in, text="SEGMENTASI MEMBER TARGET PROMO / WA BROADCAST", font=(FONT_NAME, 9, "bold"), fg=TEXT_PRIMARY, bg=BG_SURFACE_CARD)
        self.lbl_mem_hdr.pack(anchor="w", pady=(SP_0, SP_4))
        self.tree_members = self._build_tree(mem_in, [
            ("segment", "Segmen", 90, "center"),
            ("code", "Kode", 95, "w"),
            ("name", "Nama Member", 180, "w"),
            ("phone", "No. WA / HP", 120, "w"),
            ("tier", "Tier", 85, "center"),
            ("total_spent", "Total Belanja", 125, "e"),
            ("last_trx", "Terakhir Belanja", 110, "center"),
            ("action", "Saran Kampanye", 260, "w"),
        ], height=7)
        self.pag_members = TablePaginator(mem_in, self._render_members_page, page_size=15, compact=True)
        self.pag_members.frame.pack(fill="x")

    # -------------------------------------------------------------------------
    # TAB 2: REKOMENDASI PROMO & BUNDLING
    # -------------------------------------------------------------------------
    def _build_tab_promo(self):
        self.kpi_promo = self._build_kpi_row(self.tab_promo, [
            ("NEAR-EXPIRY (FIFO)", "exp", "0 Batch", COLOR_DANGER),
            ("OVERSTOCK / SLOW-MOVING", "ovr", "0 SKU", COLOR_WARNING),
            ("MARGIN TINGGI & BUNDLING", "hmb", "0 SKU", COLOR_SUCCESS),
            ("TOTAL DISKON / ROI PROMO", "roi", "Rp 0", COLOR_BLUE),
        ])

        bar = tk.Frame(self.tab_promo, bg=BG_MAIN)
        bar.pack(fill="x", pady=(SP_0, SP_6))
        ds_filter_label(bar, text="Tampilkan Rekomendasi:").pack(side="left", padx=(SP_0, SP_6))
        self.cb_promo_mode = ds_filter_combobox(bar, values=self._PROMO_MODES, width=26, command=lambda e: self._switch_promo_table())
        self.cb_promo_mode.current(0)
        self.cb_promo_mode.pack(side="left")

        tbl_card = FlatCardFrame(self.tab_promo, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        tbl_card.pack(fill="both", expand=True)
        tbl_in = tk.Frame(tbl_card, bg=BG_SURFACE_CARD, padx=SP_10, pady=SP_8)
        tbl_in.pack(fill="both", expand=True)

        self.tree_promo = self._build_tree(tbl_in, [
            ("c1", "Kode / Item", 130, "w"),
            ("c2", "Nama Produk / Paket", 240, "w"),
            ("c3", "Kategori / Info", 140, "w"),
            ("c4", "Stok / Qty", 95, "e"),
            ("c5", "Metrik Utama", 130, "e"),
            ("c6", "Nilai / Margin", 130, "e"),
            ("c7", "Rekomendasi Promosi", 280, "w"),
        ], height=14)
        self.pag_promo = TablePaginator(tbl_in, self._render_promo_page, page_size=25, compact=True)
        self.pag_promo.frame.pack(fill="x")

    # -------------------------------------------------------------------------
    # TAB 3: JAM SIBUK & JADWAL STAF
    # -------------------------------------------------------------------------
    def _build_tab_staff(self):
        self.kpi_staff = self._build_kpi_row(self.tab_staff, [
            ("SLOT TERSIBUK", "busy", "-", COLOR_DANGER),
            ("SLOT SEPI BERSTAF", "quiet", "-", COLOR_BLUE),
            ("TAMBAH vs KURANGI STAF", "delta", "0 / 0", COLOR_WARNING),
            ("LEMBUR DISETUJUI", "ot", "0 Jam", COLOR_PRIMARY),
        ])

        tbl_card = FlatCardFrame(self.tab_staff, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        tbl_card.pack(fill="both", expand=True)
        tbl_in = tk.Frame(tbl_card, bg=BG_SURFACE_CARD, padx=SP_10, pady=SP_8)
        tbl_in.pack(fill="both", expand=True)
        self.lbl_staff_src = tk.Label(tbl_in, text="MATRIKS BEBAN TRANSAKSI (HARI x JAM) VS JUMLAH STAF HADIR", font=(FONT_NAME, 9, "bold"), fg=TEXT_PRIMARY, bg=BG_SURFACE_CARD)
        self.lbl_staff_src.pack(anchor="w", pady=(SP_0, SP_4))

        self.tree_staff = self._build_tree(tbl_in, [
            ("day", "Hari", 85, "w"),
            ("hour", "Jam", 95, "center"),
            ("avg_trx", "Rata2 Trx", 85, "e"),
            ("avg_sales", "Rata2 Omset", 125, "e"),
            ("avg_staff", "Rata2 Staf", 85, "e"),
            ("load", "Trx/Staf/Jam", 95, "e"),
            ("cost", "Est. Biaya/Jam", 115, "e"),
            ("status", "Status", 110, "center"),
            ("rec", "Rekomendasi Jadwal", 290, "w"),
        ], height=14)
        self.pag_staff = TablePaginator(tbl_in, self._render_staff_page, page_size=25, compact=True)
        self.pag_staff.frame.pack(fill="x")

    # -------------------------------------------------------------------------
    # TAB 4: EFISIENSI BIAYA & KEBOCORAN
    # -------------------------------------------------------------------------
    def _build_tab_cost(self):
        self.kpi_cost = self._build_kpi_row(self.tab_cost, [
            ("BEBAN OPERASIONAL & RASIO", "opex", "Rp 0", COLOR_DANGER),
            ("ESTIMASI LABA BERSIH", "net", "Rp 0", COLOR_SUCCESS),
            ("SHRINKAGE & SHORTAGE", "leak", "Rp 0", COLOR_WARNING),
            ("DEAD STOCK & LEMBUR", "cap", "Rp 0", COLOR_BLUE),
        ])

        top_card = FlatCardFrame(self.tab_cost, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        top_card.pack(fill="both", expand=True, pady=(SP_0, SP_8))
        top_in = tk.Frame(top_card, bg=BG_SURFACE_CARD, padx=SP_10, pady=SP_6)
        top_in.pack(fill="both", expand=True)
        tk.Label(top_in, text="RINCIAN BEBAN OPERASIONAL (GL & KAS LACI) — PERBANDINGAN PERIODE SEBELUMNYA", font=(FONT_NAME, 9, "bold"), fg=TEXT_PRIMARY, bg=BG_SURFACE_CARD).pack(anchor="w", pady=(SP_0, SP_4))
        self.tree_cost = self._build_tree(top_in, [
            ("src", "Sumber", 80, "center"),
            ("code", "Kode / Kategori", 130, "w"),
            ("name", "Pos Biaya", 240, "w"),
            ("amt", "Periode Ini", 130, "e"),
            ("prev", "Periode Lalu", 130, "e"),
            ("ratio", "% Omset", 85, "e"),
            ("mom", "Perubahan", 95, "e"),
            ("alert", "Status", 120, "center"),
        ], height=8)

        tip_card = FlatCardFrame(self.tab_cost, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        tip_card.pack(fill="x")
        tip_in = tk.Frame(tip_card, bg=BG_SURFACE_CARD, padx=SP_10, pady=SP_6)
        tip_in.pack(fill="x")
        tk.Label(tip_in, text="PRIORITAS PENGHEMATAN & PENUTUPAN KEBOCORAN LABA", font=(FONT_NAME, 9, "bold"), fg=COLOR_DANGER, bg=BG_SURFACE_CARD).pack(anchor="w", pady=(SP_0, SP_4))
        self.tree_tips = self._build_tree(tip_in, [
            ("area", "Area Kebocoran", 200, "w"),
            ("impact", "Dampak Rupiah", 130, "e"),
            ("finding", "Temuan Data", 340, "w"),
            ("action", "Langkah Efisiensi", 340, "w"),
        ], height=5)

    # -------------------------------------------------------------------------
    # DATA LOADING & ACTIONS
    # -------------------------------------------------------------------------
    def _selected_period(self):
        m_idx = max(0, self.cb_month.current()) + 1
        try:
            y_val = int(self.cb_year.get().strip())
        except ValueError:
            y_val = get_today_wib().year
        return y_val, m_idx

    def _selected_dates(self):
        d1 = parse_date_input(self.ent_start.get().strip())
        d2 = parse_date_input(self.ent_end.get().strip())
        today = get_today_wib()
        s_str = (d1 or (today - timedelta(days=29))).strftime("%Y-%m-%d")
        e_str = (d2 or today).strftime("%Y-%m-%d")
        return s_str, e_str

    def load_data(self):
        self.load_active_tab(force=True)

    def load_active_tab(self, force=False):
        tab_idx = self.notebook.index(self.notebook.select())
        if tab_idx == 3 and not self._has_perm("report_financial"):
            self.lbl_status.configure(text="Akses Tab 4 terbatas")
            return
        if not force and tab_idx in self._loaded_tabs:
            return
        if tab_idx in (1, 2, 3):
            try:
                d1, d2 = self._selected_dates()
            except ValueError as exc:
                messagebox.showwarning("Format Tanggal", str(exc), parent=self)
                return
        self.lbl_status.configure(text="Memuat data...")
        sid = self._store_id()

        if tab_idx == 0:
            year, month = self._selected_period()
            run_in_background(
                lambda: api_client.get_owner_target_planner(store_id=sid, year=year, month=month),
                on_done=lambda res: self._on_loaded(0, res),
                on_error=self._on_err,
                root=self,
                channel="owner_insights:tab0",
            )
        elif tab_idx == 1:
            run_in_background(
                lambda: api_client.get_owner_promo_advisor(store_id=sid, start_date=d1, end_date=d2),
                on_done=lambda res: self._on_loaded(1, res),
                on_error=self._on_err,
                root=self,
                channel="owner_insights:tab1",
            )
        elif tab_idx == 2:
            run_in_background(
                lambda: api_client.get_owner_staffing_heatmap(store_id=sid, start_date=d1, end_date=d2),
                on_done=lambda res: self._on_loaded(2, res),
                on_error=self._on_err,
                root=self,
                channel="owner_insights:tab2",
            )
        else:
            run_in_background(
                lambda: api_client.get_owner_cost_efficiency(store_id=sid, start_date=d1, end_date=d2),
                on_done=lambda res: self._on_loaded(3, res),
                on_error=self._on_err,
                root=self,
                channel="owner_insights:tab3",
            )

    def _on_err(self, err):
        if not self.winfo_exists():
            return
        self.lbl_status.configure(text="")
        messagebox.showerror("Gagal Memuat Analitik Owner", str(err), parent=self)

    def _on_loaded(self, tab_idx, res):
        if not self.winfo_exists():
            return
        self.lbl_status.configure(text="Data termuat")
        self._data_cache[tab_idx] = res or {}
        self._loaded_tabs.add(tab_idx)
        if tab_idx == 0:
            self._render_target_tab(res or {})
        elif tab_idx == 1:
            self._render_promo_tab(res or {})
        elif tab_idx == 2:
            self._render_staff_tab(res or {})
        else:
            self._render_cost_tab(res or {})

    def _save_target(self):
        if not self._has_perm(["report_financial", "settings_profile"]):
            messagebox.showwarning("Akses Ditolak", "Akun Anda tidak memiliki izin menyimpan target omset.", parent=self)
            return
        year, month = self._selected_period()
        try:
            rev = float(parse_rupiah_input(self.ent_target_rev.get().strip()))
            mgn = float(self.ent_target_margin.get().strip().replace(",", ".") or 20)
            opx = float(self.ent_max_opex.get().strip().replace(",", ".") or 15)
        except ValueError:
            messagebox.showwarning("Input Tidak Valid", "Masukkan angka valid untuk target omset, margin, dan batas OPEX.", parent=self)
            return

        payload = {
            "store_id": self._store_id(),
            "period_year": year,
            "period_month": month,
            "target_revenue": max(0.0, rev),
            "target_gross_margin_pct": max(0.0, min(100.0, mgn)),
            "max_opex_ratio_pct": max(0.0, min(100.0, opx)),
        }
        self.btn_save_target.configure(state="disabled")

        def _done(_res):
            if not self.winfo_exists():
                return
            self.btn_save_target.configure(state="normal")
            self._loaded_tabs.discard(0)
            self._loaded_tabs.discard(3)
            self.load_active_tab(force=True)
            messagebox.showinfo("Target Tersimpan", f"Target periode {month:02d}/{year} berhasil disimpan.", parent=self)

        def _err(e):
            if not self.winfo_exists():
                return
            self.btn_save_target.configure(state="normal")
            messagebox.showerror("Gagal Simpan Target", str(e), parent=self)

        run_in_background(lambda: api_client.save_sales_target(payload), on_done=_done, on_error=_err, root=self)

    def _open_promo_module(self):
        if self.main_app and hasattr(self.main_app, "switch_to_tab"):
            self.main_app.switch_to_tab("master_promos")
            try:
                self.main_app.deiconify()
                self.main_app.lift()
            except Exception:
                pass

    # -------------------------------------------------------------------------
    # RENDERERS
    # -------------------------------------------------------------------------
    def _render_target_tab(self, data):
        tgt = data.get("target") or {}
        s = data.get("summary") or {}
        pat = data.get("calendar_pattern") or {}
        segs = data.get("member_segments") or {}

        self.ent_target_rev.delete(0, tk.END)
        self.ent_target_rev.insert(0, str(int(tgt.get("target_revenue") or 0)))
        self.ent_target_margin.delete(0, tk.END)
        self.ent_target_margin.insert(0, str(tgt.get("target_gross_margin_pct", 20)))
        self.ent_max_opex.delete(0, tk.END)
        self.ent_max_opex.insert(0, str(tgt.get("max_opex_ratio_pct", 15)))

        self.kpi_target["mtd"][0].configure(text=format_rupiah(s.get("mtd_sales", 0)))
        self.kpi_target["mtd"][1].configure(text=f"Capaian: {s.get('achievement_pct', 0)}% ({s.get('mtd_transactions', 0)} trx)")

        self.kpi_target["proj"][0].configure(text=format_rupiah(s.get("projected_sales", 0)))
        self.kpi_target["proj"][1].configure(text=f"Status: {s.get('pace_status', '-')} | Rata2 {format_rupiah(s.get('daily_avg_sales', 0))}/hr")

        self.kpi_target["gap"][0].configure(text=format_rupiah(s.get("gap_to_target", 0)))
        self.kpi_target["gap"][1].configure(text=f"Butuh {format_rupiah(s.get('required_daily_sales', 0))}/hr ({s.get('days_remaining', 0)} hr sisa)")

        self.kpi_target["pat"][0].configure(text=format_rupiah(s.get("avg_basket_size", 0)))
        self.kpi_target["pat"][1].configure(text=f"Sepi: {pat.get('weakest_day', '-')} | Ramai: {pat.get('strongest_day', '-')}")

        self.tree_events.delete(*self.tree_events.get_children())
        for idx, rec in enumerate(data.get("recommendations") or []):
            self.tree_events.insert("", tk.END, values=(
                rec.get("priority", "-"),
                rec.get("event_type", "-"),
                rec.get("title", "-"),
                rec.get("reason", "-"),
                rec.get("action", "-"),
            ), tags=(get_zebra_tag(idx),))

        self.lbl_mem_hdr.configure(
            text=f"SEGMENTASI MEMBER — Aktif: {segs.get('ACTIVE', 0)} | Mulai Pasif (31-60hr): {segs.get('COOLING', 0)} | Dormant (>60hr): {segs.get('DORMANT', 0)}"
        )
        self._member_rows = data.get("target_members") or []
        self._render_members_page()

    def _render_members_page(self):
        self.tree_members.delete(*self.tree_members.get_children())
        page_rows, _ = self.pag_members.get_slice(self._member_rows)
        for idx, m in enumerate(page_rows):
            self.tree_members.insert("", tk.END, values=(
                m.get("segment", "-"),
                m.get("code", "-"),
                m.get("name", "-"),
                m.get("phone", "-"),
                m.get("tier", "-"),
                format_rupiah(m.get("total_spent", 0)),
                m.get("last_transaction_date", "-"),
                m.get("suggested_action", "-"),
            ), tags=(get_zebra_tag(idx),))

    def _render_promo_tab(self, data):
        s = data.get("summary") or {}
        self.kpi_promo["exp"][0].configure(text=f"{s.get('near_expiry_count', 0)} Batch")
        self.kpi_promo["exp"][1].configure(text=f"Nilai risiko: {format_rupiah(s.get('near_expiry_value', 0))}")

        self.kpi_promo["ovr"][0].configure(text=f"{s.get('overstock_count', 0)} SKU")
        self.kpi_promo["ovr"][1].configure(text=f"Modal tertahan: {format_rupiah(s.get('overstock_capital', 0))}")

        self.kpi_promo["hmb"][0].configure(text=f"{s.get('high_margin_count', 0)} SKU / {s.get('bundling_pairs_count', 0)} Paket")
        self.kpi_promo["hmb"][1].configure(text="Aman didiskon / cocok dibundling")

        self.kpi_promo["roi"][0].configure(text=format_rupiah(s.get("total_discount_given", 0)))
        self.kpi_promo["roi"][1].configure(text=f"{s.get('tracked_promos_count', 0)} promo terlacak ({s.get('total_discounted_trxs', 0)} trx)")

        self._switch_promo_table()

    def _switch_promo_table(self):
        data = self._data_cache.get(1) or {}
        mode = self.cb_promo_mode.get()
        rows = []
        if mode == self._PROMO_MODES[0]:
            for it in data.get("near_expiry") or []:
                rows.append((it["barcode"], it["name"], f"Batch {it['batch_no']} ({it['expiry_date']})", f"{it['stock_qty']:g} {it['unit']}", f"Sisa {it['days_left']} hr ({it['status']})", format_rupiah(it["at_risk_value"]), it["recommendation"]))
        elif mode == self._PROMO_MODES[1]:
            for it in data.get("overstock") or []:
                dos = f"{it['days_of_supply']} hr" if it.get("days_of_supply") is not None else ">999 hr"
                rows.append((it["barcode"], it["name"], it["category"], f"{it['stock_qty']:g} {it['unit']}", f"Laku {it['sold_qty']:g} | DOS {dos}", format_rupiah(it["trapped_capital"]), it["recommendation"]))
        elif mode == self._PROMO_MODES[2]:
            for it in data.get("high_margin_low_vel") or []:
                rows.append((it["barcode"], it["name"], it["category"], f"{it['stock_qty']:g} {it['unit']}", f"Margin {it['margin_pct']}% | Laku {it['sold_qty']:g}", format_rupiah(it["sell_price"]), it["recommendation"]))
        elif mode == self._PROMO_MODES[3]:
            for it in data.get("bundling_pairs") or []:
                rows.append((f"{it['product_a_barcode']} + {it['product_b_barcode']}", f"{it['product_a_name']} + {it['product_b_name']}", "Pasangan Struk", f"{it['pair_count']} trx", f"Avg Struk {format_rupiah(it['avg_basket_value'])}", format_rupiah(it["combined_price"]), it["recommendation"]))
        else:
            for it in data.get("promo_roi") or []:
                m_str = f"Margin {it['post_promo_margin_pct']}%" if it.get("post_promo_margin_pct") is not None else "-"
                rows.append((it["promo_code"], it["promo_name"], it["promo_type"], f"{it['trx_count']} trx", f"Diskon {format_rupiah(it['total_discount'])}", f"{format_rupiah(it['net_revenue'])} ({m_str})", f"Status: {it['verdict']}"))
        self._promo_rows = rows
        self._render_promo_page()

    def _render_promo_page(self):
        self.tree_promo.delete(*self.tree_promo.get_children())
        page_rows, _ = self.pag_promo.get_slice(self._promo_rows)
        for idx, vals in enumerate(page_rows):
            self.tree_promo.insert("", tk.END, values=vals, tags=(get_zebra_tag(idx),))

    def _render_staff_tab(self, data):
        s = data.get("summary") or {}
        self.kpi_staff["busy"][0].configure(text=s.get("busiest_slot", "-"))
        self.kpi_staff["busy"][1].configure(text=f"Baseline beban: {s.get('baseline_trx_per_staff_hour', 0)} trx/staf/jam")

        self.kpi_staff["quiet"][0].configure(text=s.get("quietest_staffed_slot", "-"))
        self.kpi_staff["quiet"][1].configure(text=f"Sumber staf: {data.get('coverage_source', '-')}")

        self.kpi_staff["delta"][0].configure(text=f"{s.get('understaffed_slots', 0)} Tambah / {s.get('overstaffed_slots', 0)} Kurangi")
        self.kpi_staff["delta"][1].configure(text="Slot jam perlu penyesuaian jadwal")

        ot_cost = s.get("estimated_overtime_cost")
        self.kpi_staff["ot"][0].configure(text=f"{s.get('total_overtime_hours', 0)} Jam")
        self.kpi_staff["ot"][1].configure(text=f"Est. biaya: {format_rupiah(ot_cost)}" if ot_cost is not None else "Tarif/jam belum diisi")

        self._staff_rows = data.get("slots") or []
        self._render_staff_page()

    def _render_staff_page(self):
        self.tree_staff.delete(*self.tree_staff.get_children())
        page_rows, _ = self.pag_staff.get_slice(self._staff_rows)
        for idx, r in enumerate(page_rows):
            c_val = format_rupiah(r["est_labor_cost_hour"]) if r.get("est_labor_cost_hour") is not None else "-"
            self.tree_staff.insert("", tk.END, values=(
                r.get("day_name", "-"),
                r.get("hour_label", "-"),
                r.get("avg_trx", 0),
                format_rupiah(r.get("avg_sales", 0)),
                r.get("avg_staff", 0),
                r.get("trx_per_staff_hour", 0),
                c_val,
                r.get("status", "-"),
                r.get("recommendation", "-"),
            ), tags=(get_zebra_tag(idx),))

    def _render_cost_tab(self, data):
        s = data.get("summary") or {}
        self.kpi_cost["opex"][0].configure(text=f"{format_rupiah(s.get('effective_opex', 0))} ({s.get('opex_ratio_pct', 0)}%)")
        self.kpi_cost["opex"][1].configure(text=f"Sumber: {data.get('opex_source', '-')} | Batas: {s.get('max_opex_budget_pct', 15)}%")

        net_p = s.get("net_profit_est")
        net_m = s.get("net_margin_pct")
        gross_m = s.get("gross_margin_pct")
        nm_str = f"{net_m}%" if net_m is not None else "-"
        gm_str = f"{gross_m}%" if gross_m is not None else "-"
        self.kpi_cost["net"][0].configure(text=format_rupiah(net_p) if net_p is not None else "-")
        self.kpi_cost["net"][1].configure(text=f"Net Margin: {nm_str} | Gross: {gm_str}")

        shk = s.get("shrinkage_value") or 0
        shrt = s.get("cash_shortage") or 0
        self.kpi_cost["leak"][0].configure(text=format_rupiah(shk + shrt))
        self.kpi_cost["leak"][1].configure(text=f"Rusak/KKSO: {format_rupiah(shk)} | Kas Kurang: {format_rupiah(shrt)}")

        dc = s.get("dead_stock_capital") or 0
        self.kpi_cost["cap"][0].configure(text=format_rupiah(dc))
        self.kpi_cost["cap"][1].configure(text=f"Lembur: {s.get('overtime_hours', 0)} jam | Void: {s.get('void_count', 0)} trx")

        self.tree_cost.delete(*self.tree_cost.get_children())
        cost_rows = []
        for g in data.get("gl_expenses") or []:
            cost_rows.append(("GL", g["code"], g["name"], format_rupiah(g["amount"]), format_rupiah(g["prev_amount"]), f"{g['ratio_to_sales_pct']}%", f"{g['mom_change_pct']:+}%", "NAIK >15%" if g.get("alert") else "NORMAL"))
        for d in data.get("drawer_expenses") or []:
            cost_rows.append(("KAS LACI", "-", d["category"], format_rupiah(d["amount"]), "-", f"{d['ratio_to_sales_pct']}%", "-", "INFO"))
        self._cost_rows = cost_rows
        for idx, vals in enumerate(cost_rows):
            self.tree_cost.insert("", tk.END, values=vals, tags=(get_zebra_tag(idx),))

        self.tree_tips.delete(*self.tree_tips.get_children())
        for idx, t in enumerate(data.get("savings_tips") or []):
            self.tree_tips.insert("", tk.END, values=(
                t.get("area", "-"),
                format_rupiah(t.get("impact_amount", 0)),
                t.get("finding", "-"),
                t.get("action", "-"),
            ), tags=(get_zebra_tag(idx),))

    def _export_active_tab_csv(self):
        tab_idx = self.notebook.index(self.notebook.select())
        if tab_idx == 0:
            cols = ["Segmen", "Kode", "Nama", "No_WA", "Tier", "Total_Belanja", "Terakhir_Belanja", "Saran"]
            recs = [[m["segment"], m["code"], m["name"], m["phone"], m["tier"], m["total_spent"], m["last_transaction_date"], m["suggested_action"]] for m in self._member_rows]
            default_name = "owner_target_member_event.csv"
        elif tab_idx == 1:
            cols = ["Kode", "Nama", "Info", "Qty", "Metrik", "Nilai", "Rekomendasi"]
            recs = [list(r) for r in self._promo_rows]
            default_name = "owner_rekomendasi_promo.csv"
        elif tab_idx == 2:
            cols = ["Hari", "Jam", "Rata2_Trx", "Rata2_Omset", "Rata2_Staf", "Trx_Per_Staf_Jam", "Est_Biaya_Jam", "Status", "Rekomendasi"]
            recs = [[r["day_name"], r["hour_label"], r["avg_trx"], r["avg_sales"], r["avg_staff"], r["trx_per_staff_hour"], r.get("est_labor_cost_hour") or 0, r["status"], r["recommendation"]] for r in self._staff_rows]
            default_name = "owner_jadwal_jam_sibuk.csv"
        else:
            cols = ["Sumber", "Kode", "Pos_Biaya", "Periode_Ini", "Periode_Lalu", "Persen_Omset", "Perubahan", "Status"]
            recs = [list(r) for r in self._cost_rows]
            default_name = "owner_efisiensi_biaya.csv"

        if not recs:
            messagebox.showinfo("Data Kosong", "Belum ada baris data pada tab aktif untuk diekspor.", parent=self)
            return
        path = filedialog.asksaveasfilename(defaultextension=".csv", initialfile=default_name, filetypes=[("CSV Files", "*.csv")], parent=self)
        if not path:
            return
        cols_snap = list(cols)
        recs_snap = [list(r) for r in recs]

        def _bg_csv():
            export_records_to_csv(path, cols_snap, recs_snap)
            return path

        run_in_background(
            _bg_csv,
            on_done=lambda p: self.winfo_exists() and messagebox.showinfo("Ekspor Berhasil", f"Laporan berhasil disimpan ke:\n{p}", parent=self),
            on_error=lambda exc: self.winfo_exists() and messagebox.showerror("Gagal Ekspor CSV", str(exc), parent=self),
            root=self,
        )
