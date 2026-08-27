import tkinter as tk
from tkinter import ttk, messagebox
import customtkinter as ctk
from datetime import datetime
from PIL import Image, ImageTk

from desktop.styles import (
    BG_MAIN, BG_SURFACE, BG_CARD, BG_INPUT, BG_SURFACE_CARD, BG_INPUT_FIELD, BG_INPUT_MUTED,
    TEXT_PRIMARY, TEXT_SECONDARY, TEXT_MUTED, TEXT_PLACEHOLDER, TEXT_ON_DARK,
    BORDER_DEFAULT, BORDER_FOCUS,
    BG_SIDEBAR_TEAL, BG_SIDEBAR_HOVER, COLOR_BLUE, COLOR_CYAN, COLOR_GREEN, COLOR_GREEN_HOVER, COLOR_YELLOW, COLOR_RED,
    FONT_NAME, FONT_TITLE, FONT_SUBTITLE, FONT_BOLD, FONT_REGULAR, FONT_SMALL, FONT_MONO,
    format_rupiah, center_window, attach_focus_lifecycle, set_entry_state
)
from desktop.api_client import api_client, run_in_background
from desktop.config import client_config
from desktop.views.pagination_helper import TablePaginator
from desktop.views.station_config_dialog import detect_installed_printers
from desktop.views.button_helper import (
    UIButton, create_btn_primary, create_btn_success, create_btn_danger,
    create_btn_secondary, create_btn_outline
)
from desktop.utils.barcode_generator import Code128Generator

class PriceTagView(tk.Frame):
    """
    Modul Cetak Price Tag (Label Harga Rak Barang Minimarket & Supermarket)
    Menyediakan Antrean Perubahan Harga, Tambah Label Manual, Preview Visual Label Rak, & Cetak.
    """
    def __init__(self, parent, main_app):
        super().__init__(parent, bg=BG_MAIN)
        self.main_app = main_app
        self.queues = []
        self.products = []
        self.promotions = []
        self.customers = []
        self.selected_item = None

        self._build_ui()

    def _build_ui(self):
        container = tk.Frame(self, bg=BG_MAIN, padx=16, pady=12)
        container.pack(fill="both", expand=True)

        # 1. HEADER TITLE BAR
        header = ctk.CTkFrame(container, fg_color=BG_SURFACE_CARD, corner_radius=10, border_width=1, border_color=BORDER_DEFAULT)
        header.pack(fill="x", pady=(0, 10))

        title_box = tk.Frame(header, bg=BG_SURFACE_CARD)
        title_box.pack(side="left", padx=16, pady=10)

        tk.Label(
            title_box, text="🏷️ CETAK PRICE TAG (LABEL HARGA RAK BARANG)",
            font=(FONT_NAME, 13, "bold"), fg=COLOR_CYAN, bg=BG_SURFACE_CARD
        ).pack(anchor="w")

        tk.Label(
            title_box, text="Pencetakan Label Rak Toko untuk Display Barang & Informasi Harga Konsumen",
            font=(FONT_NAME, 9), fg=TEXT_MUTED, bg=BG_SURFACE_CARD
        ).pack(anchor="w")

        act_frame = tk.Frame(header, bg=BG_SURFACE_CARD)
        act_frame.pack(side="right", padx=16, pady=10)

        btn_add_manual = create_btn_success(
            act_frame, text="+ Tambah Produk Manual", command=self._open_add_manual_dialog
        )
        btn_add_manual.pack(side="left", padx=4)

        btn_clear_done = create_btn_secondary(
            act_frame, text="🧹 Bersihkan Selesai", command=self._clear_completed
        )
        btn_clear_done.pack(side="left", padx=4)

        btn_ref = create_btn_secondary(
            act_frame, text="🔄 Segarkan Data", command=self.load_data
        )
        btn_ref.pack(side="left", padx=4)

        # 2. MAIN BODY (SPLIT: LEFT TABLE & RIGHT PREVIEW/PRINT PANEL)
        body_split = tk.Frame(container, bg=BG_MAIN)
        body_split.pack(fill="both", expand=True)

        # === LEFT PANEL: TABLE & FILTER (62% WIDTH) ===
        left_card = ctk.CTkFrame(body_split, fg_color=BG_SURFACE_CARD, corner_radius=10, border_width=1, border_color=BORDER_DEFAULT)
        left_card.pack(side="left", fill="both", expand=True, padx=(0, 8))

        # Filter Bar
        filter_bar = tk.Frame(left_card, bg=BG_SURFACE_CARD, padx=12, pady=10)
        filter_bar.pack(fill="x")

        tk.Label(filter_bar, text="Cari:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left", padx=(0, 4))
        self.ent_search = ctk.CTkEntry(
            filter_bar, placeholder_text="Filter barcode / nama produk...", font=(FONT_NAME, 10),
            fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, placeholder_text_color=TEXT_PLACEHOLDER,
            border_color=BORDER_DEFAULT, corner_radius=6, height=30, width=200
        )
        self.ent_search.pack(side="left", padx=(0, 10))
        self.ent_search.bind("<KeyRelease>", lambda e: self._render_table())
        attach_focus_lifecycle(self.ent_search)

        tk.Label(filter_bar, text="Status:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left", padx=(0, 4))
        self.cb_status_filter = ttk.Combobox(
            filter_bar, values=["Semua Antrean", "PENDING (Belum Dicetak)", "PRINTED (Sudah Dicetak)"],
            state="readonly", width=22
        )
        self.cb_status_filter.current(0)
        self.cb_status_filter.pack(side="left", ipady=2)
        self.cb_status_filter.bind("<<ComboboxSelected>>", lambda e: self._render_table())

        # Table Box
        table_box = tk.Frame(left_card, bg=BG_SURFACE)
        table_box.pack(fill="both", expand=True, padx=12, pady=(0, 4))

        cols = ("no", "barcode", "name", "old_price", "new_price", "status")
        self.tree = ttk.Treeview(table_box, columns=cols, show="headings", selectmode="extended", height=13)
        self.tree.heading("no", text="No.")
        self.tree.heading("barcode", text="Barcode")
        self.tree.heading("name", text="Nama Produk")
        self.tree.heading("old_price", text="Harga Lama")
        self.tree.heading("new_price", text="Harga Rak Baru")
        self.tree.heading("status", text="Status Cetak")

        self.tree.column("no", width=38, anchor="center")
        self.tree.column("barcode", width=125, anchor="w")
        self.tree.column("name", width=210, anchor="w")
        self.tree.column("old_price", width=105, anchor="e")
        self.tree.column("new_price", width=115, anchor="e")
        self.tree.column("status", width=100, anchor="center")

        scroll_y = ttk.Scrollbar(table_box, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll_y.set)

        self.tree.pack(side="left", fill="both", expand=True)
        scroll_y.pack(side="right", fill="y")
        self.tree.bind("<<TreeviewSelect>>", self._on_tree_selected)

        # Pagination Bar
        self.paginator = TablePaginator(left_card, self._render_table, page_size=15, bg=BG_SURFACE_CARD, fg=TEXT_PRIMARY)
        self.paginator.pack(fill="x", side="bottom", padx=12, pady=(0, 4))

        # Bottom Selection Controls
        sel_bar = tk.Frame(left_card, bg=BG_SURFACE_CARD, padx=12, pady=6)
        sel_bar.pack(fill="x", side="bottom")

        btn_sel_all = create_btn_outline(
            sel_bar, text="✓ Pilih Semua", size="sm", command=self._select_all
        )
        btn_sel_all.pack(side="left", padx=(0, 4))

        btn_desel = create_btn_outline(
            sel_bar, text="✗ Batal Pilihan", size="sm", command=self._deselect_all
        )
        btn_desel.pack(side="left", padx=(0, 4))

        btn_del_sel = create_btn_danger(
            sel_bar, text="🗑️ Hapus Antrean Terpilih", size="sm", command=self._delete_selected_queue
        )
        btn_del_sel.pack(side="right")

        # === RIGHT PANEL: LIVE SHELF TAG PREVIEW & PRINT STUDIO (38% WIDTH) ===
        # === RIGHT PANEL: LIVE SHELF TAG PREVIEW & PRINT STUDIO (38% WIDTH) ===
        right_card = ctk.CTkFrame(body_split, fg_color=BG_SURFACE_CARD, corner_radius=10, border_width=1, border_color=BORDER_DEFAULT, width=440)
        right_card.pack(side="right", fill="both", expand=False, padx=(8, 0))
        right_card.pack_propagate(False)

        right_content = tk.Frame(right_card, bg=BG_SURFACE_CARD, padx=12, pady=10)
        right_content.pack(fill="both", expand=True)

        tk.Label(
            right_content, text="🏷️ PRATINJAU HASIL CETAK DI KERTAS (REAL PREVIEW)",
            font=(FONT_NAME, 10, "bold"), fg=COLOR_CYAN, bg=BG_SURFACE
        ).pack(anchor="w", pady=(0, 6))

        # --- SIMULATED PAPER WORKSPACE & SHEET CONTAINER ---
        self.paper_workspace = tk.Frame(right_content, bg="#cbd5e1", relief="solid", bd=1, padx=8, pady=8)
        self.paper_workspace.pack(fill="both", expand=True, pady=(0, 8))

        # Sheet Canvas (White Paper Page)
        self.sheet_container = tk.Frame(self.paper_workspace, bg="#ffffff", relief="solid", bd=1, padx=6, pady=6)
        self.sheet_container.pack(fill="both", expand=True)

        # Header Info on Sheet
        self.sheet_header = tk.Frame(self.sheet_container, bg="#ffffff")
        self.sheet_header.pack(fill="x", pady=(0, 4))

        self.lbl_sheet_title = tk.Label(
            self.sheet_header, text="📄 KERTAS A4 - GRID 3 KOLOM",
            font=(FONT_NAME, 7, "bold"), fg="#64748b", bg="#ffffff"
        )
        self.lbl_sheet_title.pack(side="left")

        self.lbl_sheet_store = tk.Label(
            self.sheet_header, text=client_config.get("store_name", "TOKOKU").upper(),
            font=(FONT_NAME, 7, "bold"), fg="#004d40", bg="#ccfbf1", padx=4, pady=1
        )
        self.lbl_sheet_store.pack(side="right")

        # Tags Grid Frame on Sheet
        self.tags_grid_frame = tk.Frame(self.sheet_container, bg="#ffffff")
        self.tags_grid_frame.pack(fill="both", expand=True)

        self._preview_barcode_photos = []

        # Sheet Pagination Toolbar (Pages: |< < [ 1 ] > >|)
        self.sheet_footer = tk.Frame(self.paper_workspace, bg="#e2e8f0", relief="solid", bd=1, padx=4, pady=2)
        self.sheet_footer.pack(fill="x", side="bottom", pady=(4, 0))

        tk.Label(
            self.sheet_footer, text="Pages: ", font=(FONT_NAME, 7, "bold"),
            fg="#475569", bg="#e2e8f0"
        ).pack(side="left")

        for icon in ["|◀", "◀"]:
            tk.Label(self.sheet_footer, text=icon, font=(FONT_NAME, 6), fg="#64748b", bg="#ffffff", relief="solid", bd=1, padx=3).pack(side="left", padx=1)

        self.lbl_page_indicator = tk.Label(
            self.sheet_footer, text=" 1 / 1 ", font=(FONT_NAME, 7, "bold"),
            fg="#0f172a", bg="#ffffff", relief="solid", bd=1, padx=6
        )
        self.lbl_page_indicator.pack(side="left", padx=2)

        for icon in ["▶", "▶|"]:
            tk.Label(self.sheet_footer, text=icon, font=(FONT_NAME, 6), fg="#64748b", bg="#ffffff", relief="solid", bd=1, padx=3).pack(side="left", padx=1)

        self.lbl_paper_summary = tk.Label(
            self.sheet_footer, text="24 Label/Lembar", font=(FONT_NAME, 7),
            fg="#64748b", bg="#e2e8f0"
        )
        self.lbl_paper_summary.pack(side="right")

        # --- PRINT CONFIGURATION SECTION ---
        cfg_box = ctk.CTkFrame(right_content, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        cfg_box.pack(fill="x", pady=(0, 8))

        cfg_inner = tk.Frame(cfg_box, bg=BG_SURFACE_CARD, padx=10, pady=6)
        cfg_inner.pack(fill="x")

        # Tipe Desain Label Price Tag
        tk.Label(cfg_inner, text="Tipe Desain Label Price Tag:", font=(FONT_NAME, 8, "bold"), fg=TEXT_MUTED, bg=BG_SURFACE_CARD).pack(anchor="w", pady=(0, 1))
        self.cb_tag_style = ttk.Combobox(
            cfg_inner, values=[
                "🌟 Label PROMOSI KUNING (Harga Coret, Member & Periode)",
                "📋 Label STANDAR PUTIH (Harga Reguler Ritel)"
            ],
            state="readonly"
        )
        self.cb_tag_style.current(0)
        self.cb_tag_style.pack(fill="x", pady=(1, 4), ipady=2)
        self.cb_tag_style.bind("<<ComboboxSelected>>", self._on_paper_format_changed)

        # Format Label
        tk.Label(cfg_inner, text="Ukuran & Format Layout Kertas:", font=(FONT_NAME, 8, "bold"), fg=TEXT_MUTED, bg=BG_SURFACE_CARD).pack(anchor="w")
        self.cb_paper_format = ttk.Combobox(
            cfg_inner, values=[
                "📄 Kertas Stiker A4 (24 Label / Lembar)",
                "🧾 Struk Kasir Thermal Roll (58/80 mm)",
                "🏷️ Label Rak Standar (70 x 35 mm)",
                "🏷️ Label Rak Mini (40 x 30 mm)"
            ],
            state="readonly"
        )
        self.cb_paper_format.current(0)
        self.cb_paper_format.pack(fill="x", pady=(1, 4), ipady=2)
        self.cb_paper_format.bind("<<ComboboxSelected>>", self._on_paper_format_changed)

        # Target Printer
        tk.Label(cfg_inner, text="Printer Tujuan:", font=(FONT_NAME, 8, "bold"), fg=TEXT_MUTED, bg=BG_SURFACE_CARD).pack(anchor="w")
        printers, def_printer = detect_installed_printers()
        self.cb_target_printer = ttk.Combobox(cfg_inner, values=printers, state="readonly")
        if def_printer in printers:
            self.cb_target_printer.set(def_printer)
        elif printers:
            self.cb_target_printer.current(0)
        self.cb_target_printer.pack(fill="x", pady=(1, 4), ipady=2)

        # Quantity of Copies
        qty_row = tk.Frame(cfg_inner, bg=BG_SURFACE_CARD)
        qty_row.pack(fill="x", pady=(2, 2))

        tk.Label(qty_row, text="Jml Salinan per Label:", font=(FONT_NAME, 8, "bold"), fg=TEXT_MUTED, bg=BG_SURFACE_CARD).pack(side="left")
        self.ent_copies = ctk.CTkEntry(
            qty_row, font=(FONT_NAME, 10, "bold"), fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY,
            border_color=BORDER_DEFAULT, corner_radius=4, height=24, width=50
        )
        self.ent_copies.insert(0, "1")
        self.ent_copies.pack(side="right")
        attach_focus_lifecycle(self.ent_copies)

        # --- BIG PRINT BUTTON ---
        self.btn_print = create_btn_primary(
            right_content, text="CETAK LABEL HARGA RAK ➔", size="lg", command=self._do_print_selected
        )
        self.btn_print.pack(fill="x", side="bottom")

    def load_data(self):
        def _fetch():
            queues = api_client.get_price_tag_queue() or []
            prods = api_client.get_products() or []
            promos = api_client.get_promotions() or []
            customers = api_client.get_customers() or []
            return queues, prods, promos, customers

        def _update_ui(res):
            if not self.winfo_exists():
                return
            self.queues, self.products, self.promotions, self.customers = res
            self._render_table()
            if self.queues:
                self._update_mockup(self.queues[0])
            else:
                self._render_paper_preview()

        run_in_background(_fetch, on_done=_update_ui, root=self)

    def _render_table(self):
        q = self.ent_search.get().strip().lower()
        st_filter = self.cb_status_filter.get()

        for row in self.tree.get_children():
            self.tree.delete(row)

        filtered = []
        for item in self.queues:
            if q and q not in item.get("product_name", "").lower() and q not in item.get("barcode", "").lower():
                continue
            if "PENDING" in st_filter and item.get("status") != "PENDING":
                continue
            if "PRINTED" in st_filter and item.get("status") != "PRINTED":
                continue
            filtered.append(item)

        page_items, start_idx = self.paginator.get_slice(filtered)

        for idx, item in enumerate(page_items):
            status_badge = "🟡 Menunggu" if item.get("status") == "PENDING" else "🟢 Selesai Dicetak"
            self.tree.insert("", "end", iid=str(item["id"]), values=(
                start_idx + idx + 1,
                item.get("barcode", "-"),
                item.get("product_name", "-"),
                format_rupiah(item.get("old_price", 0)),
                format_rupiah(item.get("new_price", 0)),
                status_badge
            ))

    def _on_tree_selected(self, event=None):
        sel = self.tree.selection()
        if not sel:
            return
        first_id = int(sel[0])
        item = next((q for q in self.queues if q["id"] == first_id), None)
        if item:
            self._update_mockup(item)

    def _on_paper_format_changed(self, event=None):
        self._render_paper_preview()

    def _update_mockup(self, item=None):
        if item is not None:
            self.selected_item = item
        self._render_paper_preview()

    def _render_paper_preview(self):
        if not hasattr(self, "tags_grid_frame"):
            return

        for widget in self.tags_grid_frame.winfo_children():
            widget.destroy()

        self._preview_barcode_photos.clear()
        fmt = self.cb_paper_format.get()
        now_date_str = datetime.now().strftime("%d-%b-%Y")

        # Determine items to display in preview
        sel = self.tree.selection()
        if sel:
            selected_ids = [int(iid) for iid in sel]
            display_items = [q for q in self.queues if q["id"] in selected_ids]
        elif self.selected_item:
            display_items = [self.selected_item]
        elif self.queues:
            display_items = self.queues[:3]
        else:
            display_items = [{
                "id": 0,
                "product_name": "NIU GREEN TEA ORIGINAL 450ML",
                "barcode": "0001044",
                "new_price": 6500
            }]

        if "A4" in fmt:
            self.lbl_sheet_title.configure(text="📄 LEMBAR KERTAS A4 (24 LABEL - GRID 3 KOLOM)")
            self.lbl_paper_summary.configure(text="24 Label/Lembar (3x8)")
            self.tags_grid_frame.configure(bg="#ffffff")

            # Setup 3 columns
            for c in range(3):
                self.tags_grid_frame.columnconfigure(c, weight=1, uniform="a4previewcol")

            # Ensure we show 3 sample tags in the top row like user's sample
            tags_to_show = list(display_items)
            # Add remaining items from queue if available up to 3
            if self.queues:
                for q in self.queues:
                    if len(tags_to_show) >= 3:
                        break
                    if q not in tags_to_show:
                        tags_to_show.append(q)

            # If still less than 3, replicate first item
            if tags_to_show:
                while len(tags_to_show) < 3:
                    tags_to_show.append(tags_to_show[0])
            else:
                tags_to_show = [display_items[0]] * 3

            for col_idx, item in enumerate(tags_to_show[:3]):
                card = self._build_single_price_tag_card(self.tags_grid_frame, item, now_date_str, is_compact=True)
                card.grid(row=0, column=col_idx, padx=3, pady=4, sticky="nsew")

            # Blank spacer simulating rest of A4 page
            spacer = tk.Frame(self.tags_grid_frame, bg="#ffffff", height=70)
            spacer.grid(row=1, column=0, columnspan=3, sticky="nsew", pady=10)

        elif "Thermal" in fmt:
            self.lbl_sheet_title.configure(text="🧾 ROLL KERTAS THERMAL KASIR (58/80 mm)")
            self.lbl_paper_summary.configure(text="Continuous Roll")
            self.tags_grid_frame.configure(bg="#f8fafc")

            for idx, item in enumerate(display_items[:2]):
                card = self._build_single_price_tag_card(self.tags_grid_frame, item, now_date_str, is_compact=False)
                card.pack(fill="x", pady=3)
                tk.Label(
                    self.tags_grid_frame, text="- - - - - - - [ GUNTING LABEL ] - - - - - - -",
                    font=(FONT_NAME, 6), fg="#94a3b8", bg="#f8fafc"
                ).pack(fill="x", pady=1)
        else:
            self.lbl_sheet_title.configure(text="🏷️ LABEL RAK STICKER DIE-CUT (70 x 35 mm)")
            self.lbl_paper_summary.configure(text="Direct Thermal Roll")
            self.tags_grid_frame.configure(bg="#ffffff")

            item = display_items[0] if display_items else {}
            card = self._build_single_price_tag_card(self.tags_grid_frame, item, now_date_str, is_compact=False)
            card.pack(fill="both", expand=True, pady=6)

    def _get_promo_info_for_item(self, item):
        """
        Mengkalkulasi detail promosi & harga member dari database (promotions & customers):
        - Mencari apakah produk memiliki promo aktif di tabel promotions
        - Menghitung diskon member dari tabel customers (Customer Tier / Diskon)
        - Menghitung harga coret (Non-Member) vs harga promo (Member)
        - Mengembalikan periode aktif promo
        """
        p_name = str(item.get("product_name", "NAMA PRODUK")).upper()
        barcode = str(item.get("barcode", "0000000")).strip()
        reg_price = float(item.get("new_price") or item.get("old_price") or 0)

        prod = next((p for p in self.products if p.get("barcode") == barcode or p.get("id") == item.get("product_id")), None)
        if prod and reg_price <= 0:
            reg_price = float(prod.get("sell_price", 0))

        sku = (prod.get("sku") or prod.get("code") or "-") if prod else "-"
        rack_loc = (prod.get("rack_name") or prod.get("rack_id")) if prod else "RT,(E-4B)"
        prod_id = item.get("product_id") or (prod.get("id") if prod else None) or item.get("id") or 1
        prod_code = prod.get("code") if prod else None

        if prod_code and str(prod_code).strip():
            code_display = str(prod_code).strip()
        else:
            try:
                code_display = f"{int(prod_id):08d}"
            except (ValueError, TypeError):
                code_display = str(prod_id)

        # 1. Cek tabel promotions untuk produk ini
        active_promo = next(
            (pr for pr in self.promotions if pr.get("is_active") and (
                pr.get("product_id") == prod_id or (prod and pr.get("product_id") == prod.get("id")) or pr.get("product_id") is None
            )),
            None
        )

        if active_promo:
            disc_amt = float(active_promo.get("discount_amount") or 0)
            disc_pct = float(active_promo.get("discount_percent") or 0)
            if disc_amt > 0:
                member_price = max(0.0, reg_price - disc_amt)
            elif disc_pct > 0:
                member_price = max(0.0, reg_price * (1.0 - disc_pct / 100.0))
            else:
                member_price = max(0.0, reg_price * 0.85)

            start_d = active_promo.get("start_date")
            end_d = active_promo.get("end_date")
            if start_d and end_d:
                try:
                    s_str = datetime.strptime(str(start_d)[:10], "%Y-%m-%d").strftime("%d-%m-%y")
                    e_str = datetime.strptime(str(end_d)[:10], "%Y-%m-%d").strftime("%d-%m-%y")
                    period_str = f"{s_str} s.d {e_str}"
                except Exception:
                    period_str = f"{start_d} s.d {end_d}"
            else:
                period_str = f"25-12-25 s.d 31-12-25"

            badge_text = "KHUSUS MEMBER"
        else:
            # 2. Cek diskon dari customer member table
            cust_discs = [float(c.get("discount_percent") or 0.0) for c in self.customers if c.get("discount_percent")]
            member_disc_pct = max(cust_discs) if cust_discs else 15.0
            if member_disc_pct <= 0:
                member_disc_pct = 15.0

            member_price = max(0.0, reg_price * (1.0 - member_disc_pct / 100.0))
            # Format periode bulan berjalan e.g. 25-12-25 s.d 31-12-25
            now_dt = datetime.now()
            period_str = f"01-{now_dt.strftime('%m-%y')} s.d 31-{now_dt.strftime('%m-%y')}"
            badge_text = "KHUSUS MEMBER"

        now_date_str = datetime.now().strftime("%d-%m-%y")

        return {
            "p_name": p_name,
            "sku": sku,
            "code_display": code_display,
            "rack_loc": rack_loc,
            "reg_price": reg_price,
            "member_price": member_price,
            "period_str": period_str,
            "badge_text": badge_text,
            "now_date_str": now_date_str
        }

    def _build_single_price_tag_card(self, parent, item, now_date_str, is_compact=True):
        """
        Membangun kartu Price Tag ritel:
        - Jika mode PROMOSI KUNING: Tampilan Kuning Merah (Harga Coret, Member vs Non-Member, Periode Promo)
        - Jika mode STANDAR PUTIH: Tampilan Putih Reguler dengan Font Harga Ekstra Besar
        """
        style = self.cb_tag_style.get() if hasattr(self, "cb_tag_style") else "PROMO"
        is_promo = "PROMOSI" in style.upper() or "KUNING" in style.upper()

        if is_promo:
            info = self._get_promo_info_for_item(item)
            reg_val = int(info["reg_price"]) if info["reg_price"] == int(info["reg_price"]) else info["reg_price"]
            reg_str = f"{reg_val:,}".replace(",", ".")
            mbr_val = int(info["member_price"]) if info["member_price"] == int(info["member_price"]) else info["member_price"]
            mbr_str = f"{mbr_val:,}".replace(",", ".")

            card = tk.Frame(parent, bg="#ffeb3b", relief="solid", bd=1)

            # Inner Yellow Content
            body = tk.Frame(card, bg="#ffeb3b", padx=4 if is_compact else 8, pady=3 if is_compact else 6)
            body.pack(fill="both", expand=True)

            # 1. Product Name (Top)
            lbl_name = tk.Label(
                body, text=info["p_name"],
                font=(FONT_NAME, 7 if is_compact else 9, "bold"), fg="#000000", bg="#ffeb3b",
                wraplength=115 if is_compact else 340, justify="left", anchor="w"
            )
            lbl_name.pack(fill="x", anchor="w")

            # 2. Row 2: SKU (left) & PLU Code / Shelf Location (right)
            r2 = tk.Frame(body, bg="#ffeb3b")
            r2.pack(fill="x", pady=(1, 0))

            tk.Label(r2, text=info["sku"], font=(FONT_NAME, 6 if is_compact else 8, "bold"), fg="#000000", bg="#ffeb3b").pack(side="left")
            r2_right = tk.Frame(r2, bg="#ffeb3b")
            r2_right.pack(side="right")
            tk.Label(r2_right, text=info["code_display"], font=("Consolas", 6 if is_compact else 8, "bold"), fg="#000000", bg="#ffeb3b").pack(anchor="e")
            tk.Label(r2_right, text=info["rack_loc"], font=(FONT_NAME, 5 if is_compact else 7, "bold"), fg="#000000", bg="#ffeb3b").pack(anchor="e")

            # 3. Row 3: Strikethrough Regular Price (left) & Badge (right)
            r3 = tk.Frame(body, bg="#ffeb3b")
            r3.pack(fill="x", pady=(1, 1))

            lbl_strike = tk.Label(
                r3, text=f"Rp.  {reg_str}",
                font=(FONT_NAME, 7 if is_compact else 9, "bold overstrike"), fg="#1e293b", bg="#ffeb3b"
            )
            lbl_strike.pack(side="left")

            tk.Label(
                r3, text=info["badge_text"],
                font=(FONT_NAME, 5 if is_compact else 7, "bold"), fg="#000000", bg="#ffeb3b"
            ).pack(side="right")

            # 4. Row 4: Non-Member Price Row
            r4 = tk.Frame(body, bg="#ffeb3b")
            r4.pack(fill="x", pady=(0, 0))
            tk.Label(r4, text="Non-Member    Rp", font=(FONT_NAME, 5 if is_compact else 7), fg="#000000", bg="#ffeb3b").pack(side="left")
            tk.Label(r4, text=f"{reg_str}", font=("Arial", 8 if is_compact else 12, "bold"), fg="#000000", bg="#ffeb3b").pack(side="right")

            # 5. Row 5: Member Price Row (HUGE BOLD PROMO PRICE!)
            r5 = tk.Frame(body, bg="#ffeb3b")
            r5.pack(fill="x", pady=(0, 1))
            tk.Label(r5, text="Member           Rp", font=(FONT_NAME, 6 if is_compact else 8, "bold"), fg="#000000", bg="#ffeb3b").pack(side="left", anchor="s")
            tk.Label(r5, text=f"{mbr_str}", font=("Arial", 11 if is_compact else 18, "bold"), fg="#000000", bg="#ffeb3b").pack(side="right")

            # 6. Row 6: Update Date (left) & Promo Period (right)
            r6 = tk.Frame(body, bg="#ffeb3b")
            r6.pack(fill="x", pady=(1, 1))
            tk.Label(r6, text=info["now_date_str"], font=(FONT_NAME, 5 if is_compact else 7), fg="#000000", bg="#ffeb3b").pack(side="left")
            tk.Label(r6, text=info["period_str"], font=(FONT_NAME, 5 if is_compact else 7, "bold"), fg="#000000", bg="#ffeb3b").pack(side="right")

            # 7. BOTTOM BANNER: Solid Red Banner with Large Yellow PROMOSI Text
            banner = tk.Frame(card, bg="#dc2626", height=18)
            banner.pack(fill="x", side="bottom")
            lbl_promo_txt = tk.Label(
                banner, text="P R O M O S I",
                font=(FONT_NAME, 7 if is_compact else 11, "bold"), fg="#ffeb3b", bg="#dc2626", pady=1
            )
            lbl_promo_txt.pack(fill="x")

            return card

        else:
            # Standar Putih
            p_name = str(item.get("product_name", "NAMA PRODUK")).upper()
            barcode = str(item.get("barcode", "0000000")).strip()
            price = item.get("new_price", 0)
            prod_id = item.get("product_id") or item.get("id") or 1
            try:
                code_display = f"{int(prod_id):07d}"
            except (ValueError, TypeError):
                code_display = barcode or str(prod_id)

            price_val = int(price) if price == int(price) else price
            price_str = f"{price_val:,}".replace(",", ".")

            card = tk.Frame(parent, bg="#ffffff", relief="solid", bd=1, padx=6, pady=6)

            # 1. Product Name (Top)
            lbl_name = tk.Label(
                card, text=p_name,
                font=(FONT_NAME, 8 if is_compact else 10, "bold"), fg="#000000", bg="#ffffff",
                wraplength=120 if is_compact else 340, justify="left", anchor="w"
            )
            lbl_name.pack(fill="x", anchor="w", pady=(0, 2))

            # 2. Giant Price Row (Rp. + Extra Large Bold Price)
            p_row = tk.Frame(card, bg="#ffffff")
            p_row.pack(fill="both", expand=True, anchor="w", pady=(4, 6))

            lbl_rp = tk.Label(
                p_row, text="Rp.", font=(FONT_NAME, 9 if is_compact else 13, "bold"),
                fg="#000000", bg="#ffffff"
            )
            lbl_rp.pack(side="left", anchor="s", pady=(0, 2))

            lbl_val = tk.Label(
                p_row, text=f"{price_str}",
                font=("Arial", 16 if is_compact else 26, "bold"), fg="#000000", bg="#ffffff"
            )
            lbl_val.pack(side="left", anchor="w", padx=(2, 0))

            # 3. Bottom Row: PLU Code on Left, Update Date on Right
            f_row = tk.Frame(card, bg="#ffffff")
            f_row.pack(fill="x", side="bottom", pady=(2, 0))

            lbl_code = tk.Label(
                f_row, text=code_display,
                font=("Consolas", 7 if is_compact else 9, "bold"), fg="#000000", bg="#ffffff"
            )
            lbl_code.pack(side="left")

            lbl_date = tk.Label(
                f_row, text=f"Update :  {now_date_str}",
                font=(FONT_NAME, 6 if is_compact else 8), fg="#000000", bg="#ffffff"
            )
            lbl_date.pack(side="right")

            return card

    def _select_all(self):
        self.tree.selection_set(self.tree.get_children())

    def _deselect_all(self):
        self.tree.selection_set([])

    def _open_add_manual_dialog(self):
        AddPriceTagQueueDialog(self, products=self.products, on_success=self.load_data)

    def _clear_completed(self):
        if messagebox.askyesno("Bersihkan Selesai", "Bersihkan seluruh riwayat label harga yang sudah dicetak?", parent=self):
            try:
                res = api_client.clear_completed_price_tags()
                messagebox.showinfo("Sukses", res["message"], parent=self)
                self.load_data()
            except Exception as e:
                messagebox.showerror("Gagal", str(e), parent=self)

    def _delete_selected_queue(self):
        sel = self.tree.selection()
        if not sel:
            messagebox.showinfo("Pilih Data", "Pilih label harga dari tabel yang ingin dihapus dari antrean!", parent=self)
            return

        if messagebox.askyesno("Konfirmasi", f"Hapus {len(sel)} item dari antrean cetak label harga?", parent=self):
            for iid in sel:
                try:
                    api_client.delete_price_tag_queue(int(iid))
                except Exception:
                    pass
            messagebox.showinfo("Sukses", "Item terpilih berhasil dihapus dari antrean.", parent=self)
            self.load_data()

    def _print_pricetags_to_thermal(self, items, printer_name, copies=1, tag_style="PROMO"):
        """Mencetak label harga rak langsung ke printer thermal POS dengan ESC/POS & Barcode fisik."""
        try:
            from desktop.thermal_printer import send_raw_to_printer, ESC_INIT, ESC_EMPHASIZE_ON, ESC_EMPHASIZE_OFF, GS_CUT_FULL, get_default_windows_printer
            from desktop.utils.barcode_generator import Code128Generator
            from desktop.config import client_config

            store_name = client_config.get("store_name", "TOKOKU MINIMARKET").upper()
            is_promo = "PROMOSI" in tag_style.upper() or "KUNING" in tag_style.upper()

            payload = bytearray()
            payload.extend(ESC_INIT)

            for item in items:
                p_name = str(item.get("product_name", "PRODUK")).upper()
                barcode = str(item.get("barcode", "0000000")).strip()
                reg_price = float(item.get("new_price") or item.get("old_price") or 0)

                prod = next((p for p in (self.products or []) if p.get("barcode") == barcode or p.get("id") == item.get("product_id")), None)
                if prod and reg_price <= 0:
                    reg_price = float(prod.get("sell_price", 0))

                sku = (prod.get("sku") or prod.get("code") or "-") if prod else "-"
                rack_loc = (prod.get("rack_name") or prod.get("rack_id")) if prod else "RT,(E-4B)"
                prod_id = item.get("product_id") or (prod.get("id") if prod else None) or item.get("id") or 1
                prod_code = prod.get("code") if prod else None
                code_display = str(prod_code).strip() if (prod_code and str(prod_code).strip()) else (f"{int(prod_id):07d}" if str(prod_id).isdigit() else str(prod_id))

                now_date_str = datetime.now().strftime("%d-%b-%Y")

                active_promo = next(
                    (pr for pr in (self.promotions or []) if pr.get("is_active") and (
                        pr.get("product_id") == prod_id or (prod and pr.get("product_id") == prod.get("id")) or pr.get("product_id") is None
                    )),
                    None
                )
                if active_promo:
                    disc_amt = float(active_promo.get("discount_amount") or 0)
                    disc_pct = float(active_promo.get("discount_percent") or 0)
                    if disc_amt > 0:
                        member_price = max(0.0, reg_price - disc_amt)
                    elif disc_pct > 0:
                        member_price = max(0.0, reg_price * (1.0 - disc_pct / 100.0))
                    else:
                        member_price = max(0.0, reg_price * 0.85)
                    start_d = active_promo.get("start_date")
                    end_d = active_promo.get("end_date")
                    period_str = f"{str(start_d)[:10]} s.d {str(end_d)[:10]}" if start_d and end_d else "PROMO TERBATAS"
                else:
                    cust_discs = [float(c.get("discount_percent") or 0.0) for c in (self.customers or []) if c.get("discount_percent")]
                    member_disc_pct = max(cust_discs) if cust_discs else 15.0
                    member_price = max(0.0, reg_price * (1.0 - member_disc_pct / 100.0))
                    period_str = f"BULAN {datetime.now().strftime('%b %Y').upper()}"

                for _ in range(copies):
                    payload.extend(b"\x1b\x61\x01")  # Center
                    payload.extend(ESC_EMPHASIZE_ON)
                    payload.extend(f"  {store_name}  \r\n".encode("ascii", errors="replace"))
                    payload.extend(ESC_EMPHASIZE_OFF)
                    payload.extend(b"==========================================\r\n")

                    payload.extend(ESC_EMPHASIZE_ON)
                    payload.extend(f"{p_name}\r\n".encode("ascii", errors="replace"))
                    payload.extend(ESC_EMPHASIZE_OFF)

                    payload.extend(b"\x1b\x61\x00")  # Left align
                    payload.extend(f"SKU: {sku:<15} PLU: {code_display}\r\n".encode("ascii", errors="replace"))
                    payload.extend(f"Lokasi Rak: {rack_loc}\r\n".encode("ascii", errors="replace"))
                    payload.extend(b"------------------------------------------\r\n")

                    if is_promo:
                        reg_fmt = f"Rp {int(reg_price):,}".replace(",", ".")
                        mbr_fmt = f"Rp {int(member_price):,}".replace(",", ".")
                        payload.extend(f"HARGA NON-MEMBER : {reg_fmt}\r\n".encode("ascii", errors="replace"))
                        payload.extend(ESC_EMPHASIZE_ON)
                        payload.extend(f"HARGA MEMBER     : {mbr_fmt}\r\n".encode("ascii", errors="replace"))
                        payload.extend(ESC_EMPHASIZE_OFF)
                        payload.extend(f"Periode Promo    : {period_str}\r\n".encode("ascii", errors="replace"))
                    else:
                        price_fmt = f"Rp {int(reg_price):,}".replace(",", ".")
                        payload.extend(b"HARGA : ")
                        payload.extend(ESC_EMPHASIZE_ON)
                        payload.extend(f"{price_fmt}\r\n".encode("ascii", errors="replace"))
                        payload.extend(ESC_EMPHASIZE_OFF)

                    payload.extend(b"------------------------------------------\r\n")
                    payload.extend(b"\x1b\x61\x01")  # Center
                    if barcode and barcode != "0000000":
                        try:
                            bc_bytes = Code128Generator.generate_escpos_bytes(barcode, height=40)
                            payload.extend(bc_bytes)
                            payload.extend(b"\r\n")
                            payload.extend(f"*{barcode}*\r\n".encode("ascii", errors="replace"))
                        except Exception:
                            payload.extend(f"*{barcode}*\r\n".encode("ascii", errors="replace"))

                    payload.extend(f"Update: {now_date_str}\r\n".encode("ascii", errors="replace"))
                    payload.extend(b"==========================================\r\n\r\n\r\n\r\n\r\n")
                    payload.extend(GS_CUT_FULL)

            target = printer_name if (printer_name and printer_name != "Default Printer") else get_default_windows_printer()
            if target:
                send_raw_to_printer(target, bytes(payload), doc_name="Label Rak Tokoku")
        except Exception as e:
            print(f"[PriceTag] Gagal direct thermal print: {e}")

    def _do_print_selected(self):
        sel = self.tree.selection()
        if not sel:
            messagebox.showwarning("Pilih Data", "Pilih minimal 1 label harga dari tabel yang ingin dicetak!", parent=self)
            return

        selected_ids = [int(iid) for iid in sel]
        selected_items = [q for q in self.queues if q["id"] in selected_ids]

        try:
            copies = max(1, int(self.ent_copies.get().strip() or "1"))
        except ValueError:
            copies = 1

        printer_name = self.cb_target_printer.get() or "Default Printer"
        format_name = self.cb_paper_format.get()

        def _on_confirm_print():
            try:
                # Jika format Thermal Roll atau printer thermal dipilih, kirim cetakan langsung
                if "Thermal" in format_name or "Receipt" in (printer_name or "") or "POS" in (printer_name or ""):
                    self._print_pricetags_to_thermal(
                        selected_items, printer_name, copies=copies,
                        tag_style=self.cb_tag_style.get()
                    )

                api_client.mark_price_tags_printed(selected_ids)
                messagebox.showinfo("Cetak Berhasil", f"{len(selected_ids)} label harga rak berhasil dikirim ke printer '{printer_name}'!", parent=self)
                self.load_data()
            except Exception as e:
                messagebox.showerror("Gagal", str(e), parent=self)

        PriceTagPrintPreviewDialog(
            self,
            title=f"Hasil Cetak Price Tag ({len(selected_items)} Label)",
            items=selected_items,
            format_name=format_name,
            tag_style=self.cb_tag_style.get(),
            printer_name=printer_name,
            copies=copies,
            products=self.products,
            promotions=self.promotions,
            customers=self.customers,
            on_print=_on_confirm_print
        )


# =============================================================================
# DIALOG PREVIEW CETAK PRICE TAG (VISUAL PAPER LAYOUT & REAL BARCODE)
# =============================================================================
class PriceTagPrintPreviewDialog(tk.Toplevel):
    def __init__(self, parent, title, items, format_name, tag_style, printer_name, copies, products, promotions=None, customers=None, on_print=None):
        super().__init__(parent)
        self.title(title)
        self.geometry("720x660")
        self.minsize(640, 600)
        self.configure(bg="#009688")
        self.transient(parent)
        self.grab_set()

        self.items = items
        self.format_name = format_name
        self.tag_style = tag_style or "PROMO"
        self.printer_name = printer_name
        self.copies = copies
        self.products = products
        self.promotions = promotions or []
        self.customers = customers or []
        self.on_print = on_print
        self._barcode_photos = []

        self._build_ui()
        center_window(self, 720, 660, parent)

    def _build_ui(self):
        # 1. Top Header
        header = tk.Frame(self, bg="#004d40", height=60, padx=16, pady=8)
        header.pack(fill="x", side="top")

        lbl_icon = tk.Label(
            header, text="🏷️", font=(FONT_NAME, 16),
            bg="#00b4d8", fg="#004d40", width=2, height=1, relief="solid", bd=1
        )
        lbl_icon.pack(side="left", padx=(0, 10))

        title_box = tk.Frame(header, bg="#004d40")
        title_box.pack(side="left", fill="y")

        tk.Label(
            title_box, text="Pratinjau Hasil Cetak Label Rak di Kertas",
            font=(FONT_NAME, 13, "bold"), fg="#38bdf8", bg="#004d40"
        ).pack(anchor="w")

        info_str = f"Layout: {self.format_name} | Gaya: {self.tag_style[:25]}... | Printer: {self.printer_name} | Total: {len(self.items)} Label x {self.copies} Salinan"
        tk.Label(
            title_box, text=info_str,
            font=(FONT_NAME, 8), fg="#94a3b8", bg="#004d40"
        ).pack(anchor="w")

        # 2. Paper Layout Container (Scrollable Simulated Sheet)
        paper_card = tk.Frame(self, bg="#f1f5f9", padx=10, pady=10, relief="solid", bd=1)
        paper_card.pack(fill="both", expand=True, padx=14, pady=(8, 8))

        canvas = tk.Canvas(paper_card, bg="#e2e8f0", highlightthickness=0)
        scrollbar = ttk.Scrollbar(paper_card, orient="vertical", command=canvas.yview)
        scroll_content = tk.Frame(canvas, bg="#e2e8f0", padx=12, pady=12)

        scroll_content.bind(
            "<Configure>",
            lambda e: canvas.configure(scrollregion=canvas.bbox("all"))
        )

        canvas_window = canvas.create_window((0, 0), window=scroll_content, anchor="nw")

        def _on_c_config(event):
            canvas.itemconfig(canvas_window, width=event.width)

        canvas.bind("<Configure>", _on_c_config)
        canvas.configure(yscrollcommand=scrollbar.set)
        canvas.bind_all("<MouseWheel>", lambda e: canvas.yview_scroll(int(-1 * (e.delta / 120)), "units"))

        canvas.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

        # Render labels on simulated paper
        is_a4 = "A4" in self.format_name
        is_thermal = "Thermal" in self.format_name

        store_name = client_config.get("store_name", "TOKOKU MINIMARKET").upper()
        now_date = datetime.now().strftime("%d/%m/%Y")

        if is_a4:
            # A4 Grid Simulation Notice
            a4_notice = tk.Frame(scroll_content, bg="#e0e7ff", relief="solid", bd=1, padx=10, pady=6)
            a4_notice.pack(fill="x", pady=(0, 10))
            tk.Label(
                a4_notice, text="📄 LEMBAR KERTAS STIKER A4 (Grid 3 Kolom x 8 Baris = 24 Label per Lembar):",
                font=(FONT_NAME, 9, "bold"), fg="#3730a3", bg="#e0e7ff"
            ).pack(anchor="w")

            grid_frame = tk.Frame(scroll_content, bg="#e2e8f0")
            grid_frame.pack(fill="x")
            for c in range(3):
                grid_frame.columnconfigure(c, weight=1, uniform="a4col")

            row_idx = 0
            col_idx = 0
            for item in self.items:
                for cp in range(self.copies):
                    card = self._create_label_card(grid_frame, item, store_name, now_date, is_compact=True)
                    card.grid(row=row_idx, column=col_idx, padx=4, pady=4, sticky="nsew")
                    col_idx += 1
                    if col_idx >= 3:
                        col_idx = 0
                        row_idx += 1
        elif is_thermal:
            # Thermal Continuous Roll Simulation
            roll_notice = tk.Frame(scroll_content, bg="#fef3c7", relief="solid", bd=1, padx=10, pady=6)
            roll_notice.pack(fill="x", pady=(0, 10))
            tk.Label(
                roll_notice, text="🧾 ROLL KERTAS THERMAL KASIR (58mm / 80mm Continuous Strip):",
                font=(FONT_NAME, 9, "bold"), fg="#92400e", bg="#fef3c7"
            ).pack(anchor="w")

            for idx, item in enumerate(self.items):
                for cp in range(self.copies):
                    card = self._create_label_card(scroll_content, item, store_name, now_date, is_compact=False)
                    card.pack(fill="x", pady=4)
                    
                    # Tear line
                    tk.Label(
                        scroll_content, text="- - - - - - - - - - - - - - - [ GUNTING LABEL ] - - - - - - - - - - - - - - -",
                        font=(FONT_NAME, 7), fg="#94a3b8", bg="#e2e8f0"
                    ).pack(fill="x", pady=2)
        else:
            # Standard & Mini Direct Thermal Label Sticker Rolls
            for item in self.items:
                for cp in range(self.copies):
                    card = self._create_label_card(scroll_content, item, store_name, now_date, is_compact=False)
                    card.pack(fill="x", pady=6)

        # 3. Bottom Action Bar
        bottom_bar = tk.Frame(self, bg="#004d40", padx=16, pady=10)
        bottom_bar.pack(fill="x", side="bottom")

        btn_confirm = tk.Button(
            bottom_bar, text="🖨️ KIRIM KE PRINTER & TANDAI SELESAI", font=(FONT_NAME, 10, "bold"),
            bg="#059669", fg="#ffffff", activebackground="#047857", activeforeground="#ffffff",
            relief="flat", cursor="hand2", padx=16, pady=6, command=self._confirm
        )
        btn_confirm.pack(side="right", padx=(8, 0))

        btn_close = tk.Button(
            bottom_bar, text="Tutup [Esc]", font=(FONT_NAME, 10, "bold"),
            bg="#64748b", fg="#ffffff", activebackground="#475569", activeforeground="#ffffff",
            relief="flat", cursor="hand2", padx=14, pady=6, command=self.destroy
        )
        btn_close.pack(side="right")
        self.bind("<Escape>", lambda e: self.destroy())

    def _get_promo_info(self, item):
        p_name = str(item.get("product_name", "PRODUK")).upper()
        barcode = str(item.get("barcode", "0000000")).strip()
        reg_price = float(item.get("new_price") or item.get("old_price") or 0)

        prod = next((p for p in self.products if p.get("barcode") == barcode or p.get("id") == item.get("product_id")), None)
        if prod and reg_price <= 0:
            reg_price = float(prod.get("sell_price", 0))

        sku = (prod.get("sku") or prod.get("code") or "-") if prod else "-"
        rack_loc = (prod.get("rack_name") or prod.get("rack_id")) if prod else "RT,(E-4B)"
        prod_id = item.get("product_id") or (prod.get("id") if prod else None) or item.get("id") or 1
        prod_code = prod.get("code") if prod else None

        if prod_code and str(prod_code).strip():
            code_display = str(prod_code).strip()
        else:
            try:
                code_display = f"{int(prod_id):08d}"
            except (ValueError, TypeError):
                code_display = str(prod_id)

        active_promo = next(
            (pr for pr in self.promotions if pr.get("is_active") and (
                pr.get("product_id") == prod_id or (prod and pr.get("product_id") == prod.get("id")) or pr.get("product_id") is None
            )),
            None
        )

        if active_promo:
            disc_amt = float(active_promo.get("discount_amount") or 0)
            disc_pct = float(active_promo.get("discount_percent") or 0)
            if disc_amt > 0:
                member_price = max(0.0, reg_price - disc_amt)
            elif disc_pct > 0:
                member_price = max(0.0, reg_price * (1.0 - disc_pct / 100.0))
            else:
                member_price = max(0.0, reg_price * 0.85)

            start_d = active_promo.get("start_date")
            end_d = active_promo.get("end_date")
            if start_d and end_d:
                try:
                    s_str = datetime.strptime(str(start_d)[:10], "%Y-%m-%d").strftime("%d-%m-%y")
                    e_str = datetime.strptime(str(end_d)[:10], "%Y-%m-%d").strftime("%d-%m-%y")
                    period_str = f"{s_str} s.d {e_str}"
                except Exception:
                    period_str = f"{start_d} s.d {end_d}"
            else:
                period_str = "25-12-25 s.d 31-12-25"

            badge_text = "KHUSUS MEMBER"
        else:
            cust_discs = [float(c.get("discount_percent") or 0.0) for c in self.customers if c.get("discount_percent")]
            member_disc_pct = max(cust_discs) if cust_discs else 15.0
            if member_disc_pct <= 0:
                member_disc_pct = 15.0

            member_price = max(0.0, reg_price * (1.0 - member_disc_pct / 100.0))
            now_dt = datetime.now()
            period_str = f"01-{now_dt.strftime('%m-%y')} s.d 31-{now_dt.strftime('%m-%y')}"
            badge_text = "KHUSUS MEMBER"

        now_date_str = datetime.now().strftime("%d-%m-%y")

        return {
            "p_name": p_name,
            "sku": sku,
            "code_display": code_display,
            "rack_loc": rack_loc,
            "reg_price": reg_price,
            "member_price": member_price,
            "period_str": period_str,
            "badge_text": badge_text,
            "now_date_str": now_date_str
        }

    def _create_label_card(self, parent, item, store_name, now_date, is_compact=False):
        is_promo = "PROMOSI" in self.tag_style.upper() or "KUNING" in self.tag_style.upper()

        if is_promo:
            info = self._get_promo_info(item)
            reg_val = int(info["reg_price"]) if info["reg_price"] == int(info["reg_price"]) else info["reg_price"]
            reg_str = f"{reg_val:,}".replace(",", ".")
            mbr_val = int(info["member_price"]) if info["member_price"] == int(info["member_price"]) else info["member_price"]
            mbr_str = f"{mbr_val:,}".replace(",", ".")

            card = tk.Frame(parent, bg="#ffeb3b", relief="solid", bd=1)

            body = tk.Frame(card, bg="#ffeb3b", padx=6 if is_compact else 10, pady=4 if is_compact else 8)
            body.pack(fill="both", expand=True)

            # 1. Product Name (Top)
            lbl_name = tk.Label(
                body, text=info["p_name"],
                font=(FONT_NAME, 8 if is_compact else 11, "bold"), fg="#000000", bg="#ffeb3b",
                wraplength=180 if is_compact else 450, justify="left", anchor="w"
            )
            lbl_name.pack(fill="x", anchor="w")

            # 2. Row 2: SKU (left) & PLU Code / Shelf Location (right)
            r2 = tk.Frame(body, bg="#ffeb3b")
            r2.pack(fill="x", pady=(1, 0))

            tk.Label(r2, text=info["sku"], font=(FONT_NAME, 7 if is_compact else 9, "bold"), fg="#000000", bg="#ffeb3b").pack(side="left")
            r2_right = tk.Frame(r2, bg="#ffeb3b")
            r2_right.pack(side="right")
            tk.Label(r2_right, text=info["code_display"], font=("Consolas", 7 if is_compact else 9, "bold"), fg="#000000", bg="#ffeb3b").pack(anchor="e")
            tk.Label(r2_right, text=info["rack_loc"], font=(FONT_NAME, 6 if is_compact else 8, "bold"), fg="#000000", bg="#ffeb3b").pack(anchor="e")

            # 3. Row 3: Strikethrough Regular Price (left) & Badge (right)
            r3 = tk.Frame(body, bg="#ffeb3b")
            r3.pack(fill="x", pady=(2, 2))

            lbl_strike = tk.Label(
                r3, text=f"Rp.  {reg_str}",
                font=(FONT_NAME, 8 if is_compact else 11, "bold overstrike"), fg="#1e293b", bg="#ffeb3b"
            )
            lbl_strike.pack(side="left")

            tk.Label(
                r3, text=info["badge_text"],
                font=(FONT_NAME, 6 if is_compact else 8, "bold"), fg="#000000", bg="#ffeb3b"
            ).pack(side="right")

            # 4. Row 4: Non-Member Price Row
            r4 = tk.Frame(body, bg="#ffeb3b")
            r4.pack(fill="x", pady=(1, 0))
            tk.Label(r4, text="Non-Member    Rp", font=(FONT_NAME, 6 if is_compact else 8), fg="#000000", bg="#ffeb3b").pack(side="left")
            tk.Label(r4, text=f"{reg_str}", font=("Arial", 10 if is_compact else 15, "bold"), fg="#000000", bg="#ffeb3b").pack(side="right")

            # 5. Row 5: Member Price Row (HUGE BOLD PROMO PRICE!)
            r5 = tk.Frame(body, bg="#ffeb3b")
            r5.pack(fill="x", pady=(1, 2))
            tk.Label(r5, text="Member           Rp", font=(FONT_NAME, 7 if is_compact else 10, "bold"), fg="#000000", bg="#ffeb3b").pack(side="left", anchor="s")
            tk.Label(r5, text=f"{mbr_str}", font=("Arial", 14 if is_compact else 22, "bold"), fg="#000000", bg="#ffeb3b").pack(side="right")

            # 6. Row 6: Update Date (left) & Promo Period (right)
            r6 = tk.Frame(body, bg="#ffeb3b")
            r6.pack(fill="x", pady=(2, 2))
            tk.Label(r6, text=info["now_date_str"], font=(FONT_NAME, 6 if is_compact else 8), fg="#000000", bg="#ffeb3b").pack(side="left")
            tk.Label(r6, text=info["period_str"], font=(FONT_NAME, 6 if is_compact else 8, "bold"), fg="#000000", bg="#ffeb3b").pack(side="right")

            # 7. BOTTOM BANNER: Solid Red Banner with Large Yellow PROMOSI Text
            banner = tk.Frame(card, bg="#dc2626", height=22)
            banner.pack(fill="x", side="bottom")
            lbl_promo_txt = tk.Label(
                banner, text="P R O M O S I",
                font=(FONT_NAME, 8 if is_compact else 12, "bold"), fg="#ffeb3b", bg="#dc2626", pady=2
            )
            lbl_promo_txt.pack(fill="x")

            return card

        else:
            # Standar Putih
            p_name = str(item.get("product_name", "PRODUK")).upper()
            barcode = str(item.get("barcode", "0000000000000")).strip()
            price = item.get("new_price", 0)
            prod_id = item.get("product_id") or item.get("id") or 1
            try:
                code_display = f"{int(prod_id):07d}"
            except (ValueError, TypeError):
                code_display = barcode or str(prod_id)

            price_val = int(price) if price == int(price) else price
            price_str = f"{price_val:,}".replace(",", ".")
            now_date_str = datetime.now().strftime("%d-%b-%Y")

            card = tk.Frame(parent, bg="#ffffff", relief="solid", bd=1, padx=8, pady=8)

            # 1. Product Name (Top)
            lbl_name = tk.Label(
                card, text=p_name,
                font=(FONT_NAME, 9 if is_compact else 11, "bold"), fg="#000000", bg="#ffffff",
                wraplength=180 if is_compact else 450, justify="left", anchor="w"
            )
            lbl_name.pack(fill="x", anchor="w", pady=(0, 2))

            # 2. Giant Price Row (Rp. + Extra Large Bold Price Number)
            p_row = tk.Frame(card, bg="#ffffff")
            p_row.pack(fill="both", expand=True, anchor="w", pady=(4, 6))

            lbl_rp = tk.Label(
                p_row, text="Rp.", font=(FONT_NAME, 11 if is_compact else 15, "bold"),
                fg="#000000", bg="#ffffff"
            )
            lbl_rp.pack(side="left", anchor="s", pady=(0, 3))

            lbl_val = tk.Label(
                p_row, text=f"{price_str}",
                font=("Arial", 20 if is_compact else 30, "bold"), fg="#000000", bg="#ffffff"
            )
            lbl_val.pack(side="left", anchor="w", padx=(3, 0))

            # 3. Bottom Row: PLU Code on Left, Update Date on Right
            f_row = tk.Frame(card, bg="#ffffff")
            f_row.pack(fill="x", side="bottom", pady=(4, 0))

            lbl_code = tk.Label(
                f_row, text=code_display,
                font=("Consolas", 8 if is_compact else 10, "bold"), fg="#000000", bg="#ffffff"
            )
            lbl_code.pack(side="left")

            lbl_date = tk.Label(
                f_row, text=f"Update :  {now_date_str}",
                font=(FONT_NAME, 7 if is_compact else 9), fg="#000000", bg="#ffffff"
            )
            lbl_date.pack(side="right")

            return card

    def _confirm(self):
        self.destroy()
        if self.on_print:
            self.on_print()


# =============================================================================
# DIALOG TAMBAH PRODUK MANUAL KE ANTREAN CETAK PRICE TAG
# =============================================================================
class AddPriceTagQueueDialog(tk.Toplevel):
    def __init__(self, parent, products, on_success):
        super().__init__(parent)
        self.title("Tambah Produk ke Antrean Cetak Price Tag")
        self.geometry("560x420")
        self.minsize(500, 380)
        self.configure(bg="#009688")
        self.transient(parent)
        self.grab_set()

        self.products = products or []
        self.on_success = on_success

        self._build_ui()
        center_window(self, 560, 420, parent)

    def _build_ui(self):
        # 1. Header
        header = tk.Frame(self, bg="#004d40", height=65, padx=20, pady=10)
        header.pack(fill="x", side="top")

        lbl_badge = tk.Label(
            header, text="🏷️", font=(FONT_NAME, 18),
            bg="#00b4d8", fg="#004d40", width=2, height=1, relief="solid", bd=1
        )
        lbl_badge.pack(side="left", padx=(0, 14))

        title_box = tk.Frame(header, bg="#004d40")
        title_box.pack(side="left", fill="y")

        tk.Label(
            title_box, text="Tambah Antrean Cetak Price Tag",
            font=(FONT_NAME, 14, "bold"), fg="#38bdf8", bg="#004d40"
        ).pack(anchor="w")

        tk.Label(
            title_box, text="Masukkan Produk Toko ke Antrean Label Rak Baru",
            font=(FONT_NAME, 9), fg="#94a3b8", bg="#004d40"
        ).pack(anchor="w")

        # 2. Form Body Card
        card = tk.Frame(self, bg="#ffffff", padx=22, pady=18, relief="solid", bd=1)
        card.pack(fill="both", expand=True, padx=16, pady=(12, 10))

        # Select Product
        tk.Label(card, text="Pilih Produk dari Master Data *", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#ffffff").pack(anchor="w", pady=(0, 4))

        prod_vals = [f"[{p.get('barcode', '-')}] {p.get('name', '')} ({format_rupiah(p.get('sell_price', 0))})" for p in self.products]
        self.cb_prod = ttk.Combobox(card, values=prod_vals, state="readonly")
        if prod_vals:
            self.cb_prod.current(0)
        self.cb_prod.pack(fill="x", pady=(0, 12), ipady=3)
        self.cb_prod.bind("<<ComboboxSelected>>", self._on_product_selected)

        # Price Entry
        tk.Label(card, text="Harga Jual pada Label Rak (Rp) *", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#ffffff").pack(anchor="w", pady=(0, 4))
        self.ent_price = tk.Entry(
            card, font=(FONT_NAME, 12, "bold"), bg="#f8fafc", fg="#0f172a",
            relief="solid", bd=1, highlightthickness=1, highlightcolor="#0284c7"
        )
        self.ent_price.pack(fill="x", pady=(0, 8), ipady=4)

        if self.products:
            self.ent_price.insert(0, str(int(self.products[0].get("sell_price", 0))))

        self.lbl_loading = tk.Label(card, text="", font=(FONT_NAME, 9, "bold"), fg="#eab308", bg="#ffffff")
        self.lbl_loading.pack(anchor="w", pady=(0, 4))

        # 3. Bottom Buttons
        bottom_bar = tk.Frame(self, bg="#009688", padx=16, pady=10)
        bottom_bar.pack(fill="x", side="bottom")

        btn_cancel = tk.Button(
            bottom_bar, text="Batal", font=(FONT_NAME, 10, "bold"),
            bg="#64748b", fg="#ffffff", activebackground="#475569", activeforeground="#ffffff",
            relief="flat", cursor="hand2", padx=16, pady=5, command=self.destroy
        )
        btn_cancel.pack(side="right")

        self.btn_submit = tk.Button(
            bottom_bar, text="Masukkan ke Antrean", font=(FONT_NAME, 10, "bold"),
            bg="#059669", fg="#ffffff", activebackground="#047857", activeforeground="#ffffff",
            relief="flat", cursor="hand2", padx=16, pady=5, command=self._do_submit
        )
        self.btn_submit.pack(side="right", padx=(0, 8))

    def _on_product_selected(self, event=None):
        idx = self.cb_prod.current()
        if 0 <= idx < len(self.products):
            p = self.products[idx]
            self.ent_price.delete(0, "end")
            self.ent_price.insert(0, str(int(p.get("sell_price", 0))))

    def _do_submit(self):
        idx = self.cb_prod.current()
        if idx < 0 or idx >= len(self.products):
            messagebox.showwarning("Peringatan", "Pilih produk terlebih dahulu!", parent=self)
            return

        prod = self.products[idx]
        try:
            new_price = float(self.ent_price.get().strip())
            old_price = float(prod.get("sell_price", new_price))
        except ValueError:
            messagebox.showerror("Error", "Format harga jual tidak valid!", parent=self)
            return

        self.btn_submit.configure(state="disabled", text="Memproses...")
        self.cb_prod.configure(state="disabled")
        self.ent_price.configure(state="disabled")
        self.lbl_loading.configure(text="Sedang memasukkan produk ke antrean cetak...")

        def _task():
            return api_client.add_to_price_tag_queue(prod["id"], old_price, new_price)

        def _on_done(res):
            if not self.winfo_exists():
                return
            messagebox.showinfo("Sukses", res["message"], parent=self)
            self.on_success()
            self.destroy()

        def _on_err(err):
            if not self.winfo_exists():
                return
            self.lbl_loading.configure(text="")
            self.btn_submit.configure(state="normal", text="Masukkan ke Antrean")
            self.cb_prod.configure(state="readonly")
            self.ent_price.configure(state="normal")
            messagebox.showerror("Gagal", str(err), parent=self)

        run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)
