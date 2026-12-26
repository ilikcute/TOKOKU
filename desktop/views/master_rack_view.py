import tkinter as tk
from tkinter import ttk, messagebox, filedialog
from datetime import datetime
import customtkinter as ctk

from desktop.styles import (
    BG_INPUT_FIELD,
    BG_INPUT_MUTED,
    BG_MAIN,
    BG_MODAL_CANVAS,
    BG_SURFACE_CARD,
    BORDER_CONTROL,
    BORDER_DEFAULT,
    BORDER_FOCUS,
    COLOR_BLUE,
    COLOR_CYAN,
    COLOR_YELLOW,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
    attach_focus_lifecycle,
    format_rupiah,
    get_zebra_tag,
    scale_dpi,
    setup_treeview_zebra_striping,
)
from desktop.locale_id import format_qty_display
from desktop.spacing import SP_8, SP_16
from desktop.design_system import (
    FONT_BODY,
    FONT_EMPHASIS,
    FONT_LABEL,
    FONT_MONO,
    FONT_SUB_SECTION,
    bind_readonly_combobox,
    ds_search_entry,
    ds_filter_label,
    ds_filter_combobox,
    ds_filter_button,
)
from desktop.api_client import api_client, run_in_background
from desktop.config import client_config
from desktop.views.button_helper import (
    create_btn_primary,
    create_btn_danger,
    create_btn_secondary,
    create_btn_save,
    create_btn_add,
)
from desktop.views.pagination_helper import TablePaginator
from desktop.views.modal_helper import StandardModal
from desktop.views.view_mixins import SearchDebounceMixin

class MasterRackView(SearchDebounceMixin, tk.Frame):
    """
    Modul Master Data Rak & Planogram Toko/Gudang:
    - StandardModal untuk dialog Lihat Produk di Rak, Cetak Planogram, dan Tambah Rak
    - Zebra Striping pada tabel data rak
    - Non-blocking I/O via run_in_background
    """
    def __init__(self, parent, main_app):
        super().__init__(parent, bg=BG_MAIN)
        self.main_app = main_app
        self.racks = []

        self._build_ui()

    def _build_ui(self):
        container = tk.Frame(self, bg=BG_MAIN, padx=16, pady=12)
        container.pack(fill="both", expand=True)

        # Single Unified Control Toolbar Card
        unified_card = ctk.CTkFrame(container, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        unified_card.pack(fill="x", pady=(0, 8))

        u_inner = tk.Frame(unified_card, bg=BG_SURFACE_CARD, padx=12, pady=SP_8)
        u_inner.pack(fill="x")

        # Row 1: Title & Action CRUD Buttons (PACK BUTTONS FIRST on right to prevent clipping on 1366x768)
        r1 = tk.Frame(u_inner, bg=BG_SURFACE_CARD)
        r1.pack(fill="x", pady=(0, 4))

        act_box = tk.Frame(r1, bg=BG_SURFACE_CARD)
        act_box.pack(side="right")

        btn_refresh = create_btn_secondary(act_box, text="Segarkan", size="sm", command=self.load_data)
        btn_refresh.pack(side="right", padx=(0, 0))

        self.btn_del = create_btn_danger(act_box, text="Hapus Rak", size="sm", command=self._delete_selected_rack)
        self.btn_del.pack(side="right", padx=0)
        self.btn_del.configure(state="disabled")

        self.btn_print = create_btn_secondary(act_box, text="Cetak Planogram", size="sm", command=self.open_print_planogram_dialog)
        self.btn_print.pack(side="right", padx=0)
        self.btn_print.configure(state="disabled")

        self.btn_view_prods = create_btn_secondary(act_box, text="Lihat Produk", size="sm", command=self.open_view_products_dialog)
        self.btn_view_prods.pack(side="right", padx=0)
        self.btn_view_prods.configure(state="disabled")

        self.btn_edit = create_btn_secondary(act_box, text="Edit Rak", size="sm", command=self.open_edit_rack_dialog)
        self.btn_edit.pack(side="right", padx=0)
        self.btn_edit.configure(state="disabled")

        self.btn_add = create_btn_add(act_box, text="Tambah Rak", size="sm", command=self.open_add_rack_dialog)
        self.btn_add.pack(side="right", padx=0)
        if not self._can_manage_racks():
            self.btn_add.configure(state="disabled")

        tk.Label(
            r1, text="Master Rak & Planogram",
            font=FONT_SUB_SECTION, fg=TEXT_PRIMARY, bg=BG_SURFACE_CARD
        ).pack(side="left", padx=(0, 8))

        # Row 2: Search, Filter, Reset, and Live Count Info
        r2 = tk.Frame(u_inner, bg=BG_SURFACE_CARD)
        r2.pack(fill="x")

        ds_filter_label(r2, text="Cari:").pack(side="left", padx=(0, 4))
        self.ent_search = ds_search_entry(
            r2, placeholder="Filter kode / nama rak / lorong...", width=220,
            on_change=self._on_search_key
        )
        self.ent_search.pack(side="left", padx=(0, 8))

        ds_filter_label(r2, text="Tipe:").pack(side="left", padx=(0, 4))
        self.cb_filter_type = ds_filter_combobox(
            r2, width=18,
            values=["Semua Tipe", "Rak Display Toko", "Rak Gudang Cadangan"],
            on_select=lambda: self.load_data(reset_page=True)
        )
        self.cb_filter_type.pack(side="left", padx=(0, 8))
        self.cb_filter_type.set("Semua Tipe")

        btn_reset_filter = ds_filter_button(r2, text="↺ Reset", command=self._reset_filters)
        btn_reset_filter.pack(side="left", padx=(0, 8))

        self.lbl_count_info = tk.Label(
            r2, text="Total: 0 rak", font=FONT_LABEL,
            fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD
        )
        self.lbl_count_info.pack(side="right", padx=(0, 4))

        # Treeview Card
        tree_card = ctk.CTkFrame(container, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        tree_card.pack(fill="both", expand=True)

        self.paginator = TablePaginator(tree_card, lambda: self.load_data(reset_page=False), page_size=25, bg=BG_SURFACE_CARD, fg=TEXT_PRIMARY)
        self.paginator.pack(fill="x", side="bottom", padx=12, pady=(0, 4))

        tree_box = tk.Frame(tree_card, bg=BG_SURFACE_CARD)
        tree_box.pack(fill="both", expand=True, padx=12, pady=(8, 4))

        cols = ("no", "code", "name", "type", "product_count", "desc")
        self.tree = ttk.Treeview(tree_box, columns=cols, show="headings", selectmode="browse", height=10)
        self.tree.heading("no", text="No.")
        self.tree.heading("code", text="Kode Rak")
        self.tree.heading("name", text="Nama Rak")
        self.tree.heading("type", text="Tipe Rak")
        self.tree.heading("product_count", text="Jumlah Produk")
        self.tree.heading("desc", text="Lokasi / Lorong / Keterangan")

        self.tree.column("no", width=40, anchor="center")
        self.tree.column("code", width=120, anchor="w")
        self.tree.column("name", width=220, anchor="w")
        self.tree.column("type", width=160, anchor="center")
        self.tree.column("product_count", width=110, anchor="center")
        self.tree.column("desc", width=300, anchor="w")

        scroll_y = ttk.Scrollbar(tree_box, orient="vertical", command=self.tree.yview)
        scroll_x = ttk.Scrollbar(tree_box, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=scroll_y.set, xscrollcommand=scroll_x.set)
        setup_treeview_zebra_striping(self.tree)

        scroll_x.pack(side="bottom", fill="x")
        self.tree.pack(side="left", fill="both", expand=True)
        scroll_y.pack(side="right", fill="y")

        self.tree.bind("<Double-1>", lambda e: (
            self.open_view_products_dialog()
            if self.tree.identify_region(e.x, e.y) in ("cell", "tree")
            else None
        ))
        self.tree.bind("<<TreeviewSelect>>", self._on_tree_selection_changed)

    def _can_manage_racks(self):
        return not hasattr(self.main_app, "has_permission") or bool(self.main_app.has_permission(["master_racks"]))

    def _on_tree_selection_changed(self, event=None):
        has_sel = bool(self.tree.selection())
        st_all = "normal" if has_sel else "disabled"
        st_crud = "normal" if (has_sel and self._can_manage_racks()) else "disabled"
        if hasattr(self, "btn_del"):
            self.btn_del.configure(state=st_crud)
        if hasattr(self, "btn_edit"):
            self.btn_edit.configure(state=st_crud)
        if hasattr(self, "btn_print"):
            self.btn_print.configure(state=st_all)
        if hasattr(self, "btn_view_prods"):
            self.btn_view_prods.configure(state=st_all)

    def _reset_filters(self):
        self.ent_search.delete(0, "end")
        self.cb_filter_type.set("Semua Tipe")
        self.load_data(reset_page=True)

    def _on_search_key(self, event=None):
        if getattr(event, "keysym", "") in ("Return", "Up", "Down"):
            return
        self._debounce_search(lambda: self.load_data(reset_page=True), delay_ms=320, job_attr="_rack_search_job")

    def load_data(self, reset_page=True):
        store_id = client_config.get("store_id", 1)
        if getattr(self, "_rack_loading", False):
            self._needs_reload = True
            return
        self._rack_loading = True
        self._needs_reload = False
        self.paginator.set_loading(True)
        if reset_page:
            self.paginator.current_page = 1

        q = self.ent_search.get().strip() or None
        st = self.cb_filter_type.get() if hasattr(self, "cb_filter_type") else "Semua Tipe"
        if st == "Rak Display Toko":
            is_display_rack = True
        elif st == "Rak Gudang Cadangan":
            is_display_rack = False
        else:
            is_display_rack = None
        page = self.paginator.current_page
        eff_limit = None if self.paginator.current_page_size_str == "Semua" else self.paginator.page_size

        def _fetch():
            return api_client.get_racks(store_id=store_id, is_display_rack=is_display_rack, q=q, page=page, limit=eff_limit) or {}

        def _update_ui(res):
            self._rack_loading = False
            if not self.winfo_exists():
                return
            if isinstance(res, dict):
                self.racks = res.get("items") or []
                self.total_count = res.get("total_count") or len(self.racks)
            elif isinstance(res, list):
                self.racks = res
                self.total_count = len(res)
            else:
                self.racks = []
                self.total_count = 0
            self.paginator.set_loading(False)
            self._render_table()
            if getattr(self, "_needs_reload", False):
                self._needs_reload = False
                self.after(50, lambda: self.load_data(reset_page=True))

        def _on_err(err):
            self._rack_loading = False
            if not self.winfo_exists():
                return
            try:
                self.paginator.set_loading(False)
            except Exception:
                pass
            messagebox.showerror("Error", f"Gagal memuat data rak: {err}", parent=self)
            if getattr(self, "_needs_reload", False):
                self._needs_reload = False
                self.after(50, lambda: self.load_data(reset_page=True))

        run_in_background(_fetch, on_done=_update_ui, on_error=_on_err, root=self)

    def _render_table(self):
        for row in self.tree.get_children():
            self.tree.delete(row)

        if self.paginator.current_page_size_str == "Semua":
            base_num = 0
        else:
            base_num = (self.paginator.current_page - 1) * self.paginator.page_size

        for idx, r in enumerate(self.racks):
            type_str = "Rak Display Toko" if r.get("is_display_rack") else "Rak Gudang Cadangan"
            p_count = r.get("product_count", 0) or 0
            p_count_str = f"{p_count} Item" if p_count > 0 else "0 Item"
            self.tree.insert("", "end", iid=str(r["id"]), values=(
                base_num + idx + 1,
                r.get("code", "-"),
                r.get("name", "-"),
                type_str,
                p_count_str,
                r.get("description", "-") or "-"
            ), tags=(get_zebra_tag(idx),))

        total = getattr(self, "total_count", len(self.racks))
        if hasattr(self, "lbl_count_info"):
            self.lbl_count_info.configure(text=f"Total: {total} rak")
        self.paginator.update_pagination(total)
        self._on_tree_selection_changed()

    def _get_selected_rack(self):
        selected = self.tree.selection()
        if not selected:
            messagebox.showinfo("Pilih Rak", "Pilih salah satu baris rak dari tabel terlebih dahulu!", parent=self)
            return None
        rack_id = int(selected[0])
        return next((r for r in self.racks if r["id"] == rack_id), None)

    def open_view_products_dialog(self):
        """Modern StandardModal: Dialog Daftar Produk di Rak Tertentu."""
        rack = self._get_selected_rack()
        if not rack:
            return

        dlg = StandardModal(
            self,
            title=f"Daftar Produk di Rak: {rack['code']} ({rack['name']})",
            width=840,
            height=580,
            icon_symbol="",
            resizable=True
        )

        card = dlg.card_container
        inner = tk.Frame(card, bg=BG_MODAL_CANVAS, padx=SP_16, pady=8)
        inner.pack(fill="both", expand=True)

        top_bar = tk.Frame(inner, bg=BG_MODAL_CANVAS)
        top_bar.pack(fill="x", pady=(0, 8))

        tk.Label(top_bar, text="Filter Produk:", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_MODAL_CANVAS).pack(side="left", padx=(0, 4))
        ent_filter_prod = ds_search_entry(
            top_bar, placeholder_text="Filter barcode / nama produk...", width=240
        )
        ent_filter_prod.pack(side="left", padx=(0, 8))

        lbl_count = tk.Label(top_bar, text="Memuat produk...", font=FONT_LABEL, fg=COLOR_CYAN, bg=BG_MODAL_CANVAS)
        lbl_count.pack(side="right")

        table_box = tk.Frame(inner, bg=BG_MODAL_CANVAS)
        table_box.pack(fill="both", expand=True)

        cols = ("no", "barcode", "name", "category", "unit", "price", "stock")
        prod_tree = ttk.Treeview(table_box, columns=cols, show="headings", selectmode="browse", height=12)
        prod_tree.heading("no", text="No.")
        prod_tree.heading("barcode", text="Barcode")
        prod_tree.heading("name", text="Nama Produk")
        prod_tree.heading("category", text="Kategori")
        prod_tree.heading("unit", text="Satuan")
        prod_tree.heading("price", text="Harga Jual")
        prod_tree.heading("stock", text="Stok Fisik")

        prod_tree.column("no", width=35, anchor="center")
        prod_tree.column("barcode", width=120, anchor="w")
        prod_tree.column("name", width=220, anchor="w")
        prod_tree.column("category", width=110, anchor="w")
        prod_tree.column("unit", width=60, anchor="center")
        prod_tree.column("price", width=95, anchor="e")
        prod_tree.column("stock", width=75, anchor="e")

        prod_scroll = ttk.Scrollbar(table_box, orient="vertical", command=prod_tree.yview)
        prod_scroll_x = ttk.Scrollbar(table_box, orient="horizontal", command=prod_tree.xview)
        prod_tree.configure(yscrollcommand=prod_scroll.set, xscrollcommand=prod_scroll_x.set)
        setup_treeview_zebra_striping(prod_tree)

        prod_scroll_x.pack(side="bottom", fill="x")
        prod_tree.pack(side="left", fill="both", expand=True)
        prod_scroll.pack(side="right", fill="y")

        all_products = []

        def _render_prod_list():
            q = ent_filter_prod.get().strip().lower()
            for r in prod_tree.get_children():
                prod_tree.delete(r)

            filtered = [
                p for p in all_products
                if not q or q in p.get("name", "").lower() or q in (p.get("barcode") or "").lower()
            ]

            lbl_count.configure(text=f"Total: {len(filtered)} Produk")

            for idx, p in enumerate(filtered):
                qty_val = p.get("display_stock_qty") if rack.get("is_display_rack", True) else p.get("warehouse_stock_qty")
                if qty_val is None:
                    qty_val = p.get("stock_quantity", 0)
                prod_tree.insert("", "end", values=(
                    idx + 1,
                    p.get("barcode") or "-",
                    p.get("name", "-"),
                    p.get("category_name") or "-",
                    p.get("unit") or "PCS",
                    format_rupiah(p.get("sell_price", 0)),
                    format_qty_display(qty_val)
                ), tags=(get_zebra_tag(idx),))

        ent_filter_prod.bind("<KeyRelease>", lambda e: _render_prod_list())

        def _fetch_plano():
            return api_client.get_rack_planogram(rack["id"])

        def _on_plano_loaded(data):
            if not dlg.winfo_exists():
                return
            nonlocal all_products
            all_products = data.get("products", [])
            _render_prod_list()

        def _on_plano_err(err):
            if not dlg.winfo_exists():
                return
            lbl_count.configure(text="Gagal memuat daftar produk")
            messagebox.showerror("Gagal", str(err), parent=dlg)

        run_in_background(_fetch_plano, on_done=_on_plano_loaded, on_error=_on_plano_err, root=dlg)

        btn_print = create_btn_primary(dlg.bottom_bar, text="Cetak Lembar Acuan Rak Ini", size="sm", command=lambda: [dlg.close_modal(), self.open_print_planogram_dialog(rack)])
        btn_print.pack(side="right", padx=(0, 8))

    def open_print_planogram_dialog(self, target_rack=None):
        """Modern StandardModal: Dialog Pratinjau & Cetak Lembar Planogram."""
        rack = target_rack or self._get_selected_rack()
        if not rack:
            return

        dlg = StandardModal(
            self,
            title=f"Pratinjau Lembar Acuan Penataan Rak: {rack['code']}",
            width=780,
            height=640,
            icon_symbol="",
            resizable=True
        )

        card = dlg.card_container
        inner = tk.Frame(card, bg=BG_MODAL_CANVAS, padx=SP_16, pady=8)
        inner.pack(fill="both", expand=True)

        txt_frame = tk.Frame(inner, bg=BG_MODAL_CANVAS)
        txt_frame.pack(fill="both", expand=True)

        txt_preview = tk.Text(
            txt_frame, font=FONT_MONO, bg=BG_INPUT_MUTED, fg=TEXT_PRIMARY,
            wrap="none", padx=8, pady=8, relief="flat", bd=0,
            highlightthickness=1, highlightbackground=BORDER_DEFAULT
        )
        scroll_txt_y = ttk.Scrollbar(txt_frame, orient="vertical", command=txt_preview.yview)
        scroll_txt_x = ttk.Scrollbar(txt_frame, orient="horizontal", command=txt_preview.xview)
        txt_preview.configure(yscrollcommand=scroll_txt_y.set, xscrollcommand=scroll_txt_x.set)

        txt_preview.grid(row=0, column=0, sticky="nsew")
        scroll_txt_y.grid(row=0, column=1, sticky="ns")
        scroll_txt_x.grid(row=1, column=0, sticky="ew")
        txt_frame.rowconfigure(0, weight=1)
        txt_frame.columnconfigure(0, weight=1)

        txt_preview.insert("1.0", "Sedang menyusun lembar kerja acuan penataan rak...")
        txt_preview.configure(state="disabled")

        def _fetch_data():
            store_id = client_config.get("store_id", 1)
            plano = api_client.get_rack_planogram(rack["id"])
            profile = api_client.get_store_profile(store_id)
            return plano, profile

        def _on_done(result):
            if not dlg.winfo_exists():
                return
            plano, profile = result
            s_name = profile.get("name", "TOKOKU MINIMARKET")
            s_addr = profile.get("address", "")
            s_phone = profile.get("phone", "")

            w = 72
            sep_double = "=" * w
            sep_single = "-" * w

            lines = [
                sep_double,
                f"{s_name.upper():^{w}}",
                f"{s_addr:^{w}}",
                f"Telp: {s_phone:^{w}}",
                sep_double,
                f"{'LEMBAR ACUAN PENATAAN RAK & SOP DISPLAY (PLANOGRAM)':^{w}}",
                sep_single,
                f"KODE RAK   : {rack['code']:<20} TANGGAL CETAK: {datetime.now().strftime('%d/%m/%Y %H:%M')}",
                f"NAMA RAK   : {rack['name']:<20} OPERATOR     : {(self.main_app.current_user.get('full_name') or self.main_app.current_user.get('username') or 'Admin') if isinstance(getattr(self.main_app, 'current_user', None), dict) else 'Admin'}",
                f"LOKASI/LORONG: {rack.get('description') or '-':<18} TIPE RAK     : {'Display Toko' if rack.get('is_display_rack') else 'Gudang Cadangan'}",
                sep_single,
                f"{'NO':<4} {'BARCODE':<14} {'NAMA PRODUK':<26} {'SAT':<5} {'HARGA':<10} {'STOK':<7}",
                sep_single
            ]

            prods = plano.get("products", [])
            if not prods:
                lines.append(f"{'*** BELUM ADA PRODUK YANG DITEMPATKAN PADA RAK INI ***':^{w}}")
            else:
                is_disp_rack = bool(plano.get("is_display_rack", rack.get("is_display_rack", True)))
                for i, p in enumerate(prods, 1):
                    p_name = p.get("name", "")[:25]
                    b_code = (p.get("barcode") or "-")[:13]
                    unit = (p.get("unit") or "PCS")[:4]
                    price_str = f"{p.get('sell_price', 0):,.0f}".replace(",", ".")
                    qty_val = p.get("display_stock_qty") if is_disp_rack else p.get("warehouse_stock_qty")
                    if qty_val is None:
                        qty_val = p.get("stock_quantity", 0)
                    stock_str = format_qty_display(qty_val)
                    lines.append(f"{i:<4} {b_code:<14} {p_name:<26} {unit:<5} {price_str:<10} {stock_str:<7}")

            lines.extend([
                sep_single,
                f"TOTAL ITEM PRODUK : {len(prods)} SKU",
                sep_double,
                "PETUNJUK STANDAR OPERASIONAL PROSEDUR (SOP) DISPLAY & KEBERSIHAN:",
                "1. FEFO/FIFO      : Pastikan barang dengan masa kadaluarsa terdekat diletakkan di depan.",
                "2. FACING & LABELLING: Label harga (price tag) harus sesuai tepat di bawah produk.",
                "3. KEBERSIHAN     : Bersihkan debu ambalan rak sebelum menata ulang produk.",
                "4. FULL DISPLAY   : Tarik barang ke depan (pull-front) agar rak terlihat rapi & penuh.",
                sep_double,
                f"{'PARAF PENANGGUNG JAWAB RAK':<35}{'PARAF SUPERVISOR / KEPALA TOKO':>35}",
                "\n\n",
                f"{'( ........................... )':<35}{'( ........................... )':>35}",
                sep_double
            ])

            content = "\n".join(lines)
            txt_preview.configure(state="normal")
            txt_preview.delete("1.0", "end")
            txt_preview.insert("1.0", content)
            txt_preview.configure(state="disabled")

        def _on_err(err):
            if not dlg.winfo_exists():
                return
            txt_preview.configure(state="normal")
            txt_preview.delete("1.0", "end")
            txt_preview.insert("1.0", f"Gagal memuat data planogram: {err}")
            txt_preview.configure(state="disabled")

        run_in_background(_fetch_data, on_done=_on_done, on_error=_on_err, root=dlg)

        def _save_to_file():
            txt_preview.configure(state="normal")
            content = txt_preview.get("1.0", "end-1c")
            txt_preview.configure(state="disabled")

            fpath = filedialog.asksaveasfilename(
                parent=dlg,
                title="Simpan Lembar Planogram",
                defaultextension=".txt",
                initialfile=f"Planogram_{rack['code']}_{datetime.now().strftime('%Y%m%d')}.txt",
                filetypes=[("Text File (*.txt)", "*.txt")]
            )
            if fpath:
                try:
                    with open(fpath, "w", encoding="utf-8") as f:
                        f.write(content)
                    messagebox.showinfo("Sukses", f"Lembar Planogram berhasil disimpan ke:\n{fpath}", parent=dlg)
                except Exception as ex:
                    messagebox.showerror("Gagal Menyimpan", str(ex), parent=dlg)

        def _print_to_printer():
            txt_preview.configure(state="normal")
            content = txt_preview.get("1.0", "end-1c")
            txt_preview.configure(state="disabled")
            rack_code_val = rack.get("code") or "RAK"

            def _bg_print():
                import os
                import re
                import time
                import tempfile
                safe_code = re.sub(r"[^A-Za-z0-9_-]", "_", str(rack_code_val))[:32]
                base_dir = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
                priv_tmp = os.path.join(base_dir, ".tokoku", "tmp")
                try:
                    os.makedirs(priv_tmp, exist_ok=True, **({} if os.name == "nt" else {"mode": 0o700}))
                except Exception:
                    priv_tmp = tempfile.mkdtemp(prefix="tokoku_plano_")

                # Bersihkan file temp planogram lama (>1 jam)
                try:
                    cutoff = time.time() - 3600
                    for fn in os.listdir(priv_tmp):
                        if fn.startswith("plano_") and fn.endswith(".txt"):
                            fp = os.path.join(priv_tmp, fn)
                            if os.path.isfile(fp) and os.path.getmtime(fp) < cutoff:
                                os.remove(fp)
                except Exception:
                    pass

                with tempfile.NamedTemporaryFile(
                    mode="w",
                    prefix=f"plano_{safe_code}_",
                    suffix=".txt",
                    dir=priv_tmp,
                    delete=False,
                    encoding="utf-8",
                ) as tf:
                    tf.write(content)
                    temp_file = tf.name

                try:
                    os.startfile(temp_file, "print")
                    return "sent"
                except Exception:
                    os.startfile(temp_file)
                    return "opened"

            def _on_print_done(mode):
                if not dlg.winfo_exists():
                    return
                if mode == "sent":
                    messagebox.showinfo("Cetak", "Dokumen telah dikirim ke antrean cetak printer default.", parent=dlg)
                else:
                    messagebox.showinfo("Cetak", "Dokumen dibuka di teks editor untuk dicetak.", parent=dlg)

            def _on_print_err(ex):
                if dlg.winfo_exists():
                    messagebox.showerror("Gagal Mencetak", str(ex), parent=dlg)

            run_in_background(_bg_print, on_done=_on_print_done, on_error=_on_print_err, root=dlg)

        btn_print = create_btn_primary(dlg.bottom_bar, text="Kirim ke Printer", size="md", command=_print_to_printer)
        btn_print.pack(side="right", padx=(0, 8))

        btn_save_file = create_btn_secondary(dlg.bottom_bar, text="Simpan ke File (.txt)", size="md", command=_save_to_file)
        btn_save_file.pack(side="right", padx=(0, 8))

    def open_add_rack_dialog(self):
        """Modern StandardModal: Dialog Tambah Rak Display / Gudang Baru."""
        dlg = StandardModal(
            self,
            title="Tambah Rak Display / Gudang Baru",
            width=580,
            height=450,
            icon_symbol=""
        )

        card = dlg.card_container
        inner = tk.Frame(card, bg=BG_MODAL_CANVAS, padx=SP_16, pady=SP_16)
        inner.pack(fill="both", expand=True)

        inner.columnconfigure(0, weight=0, minsize=140)
        inner.columnconfigure(1, weight=1)

        # Row 0: Kode Rak
        tk.Label(inner, text="Kode Rak *", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_MODAL_CANVAS, anchor="w").grid(row=0, column=0, sticky="w", pady=8)
        ent_code = tk.Entry(inner, font=FONT_EMPHASIS, bg=BG_INPUT_FIELD, fg=COLOR_BLUE, relief="flat", bd=0, highlightthickness=1, highlightbackground=BORDER_CONTROL, highlightcolor=BORDER_FOCUS)
        suggest_code = f"RAK-{(getattr(self, 'total_count', len(self.racks)) + 1):02d}"
        ent_code.insert(0, suggest_code)
        ent_code.grid(row=0, column=1, sticky="ew", pady=8, ipady=scale_dpi(6))
        attach_focus_lifecycle(ent_code)

        # Row 1: Nama Rak
        tk.Label(inner, text="Nama Rak *", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_MODAL_CANVAS, anchor="w").grid(row=1, column=0, sticky="w", pady=8)
        ent_name = tk.Entry(inner, font=FONT_BODY, bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="flat", bd=0, highlightthickness=1, highlightbackground=BORDER_CONTROL, highlightcolor=BORDER_FOCUS)
        ent_name.grid(row=1, column=1, sticky="ew", pady=8, ipady=scale_dpi(6))
        attach_focus_lifecycle(ent_name)

        # Row 2: Tipe Rak
        tk.Label(inner, text="Tipe Rak *", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_MODAL_CANVAS, anchor="w").grid(row=2, column=0, sticky="w", pady=8)
        cb_type = ttk.Combobox(inner, values=["Rak Display Toko", "Rak Gudang Cadangan"], state="readonly", font=FONT_BODY)
        cb_type.current(0)
        cb_type.grid(row=2, column=1, sticky="ew", pady=8, ipady=3)
        bind_readonly_combobox(cb_type)

        # Row 3: Keterangan
        tk.Label(inner, text="Lokasi / Lorong", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_MODAL_CANVAS, anchor="w").grid(row=3, column=0, sticky="w", pady=8)
        ent_desc = tk.Entry(inner, font=FONT_BODY, bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="flat", bd=0, highlightthickness=1, highlightbackground=BORDER_CONTROL, highlightcolor=BORDER_FOCUS)
        ent_desc.grid(row=3, column=1, sticky="ew", pady=8, ipady=scale_dpi(6))
        attach_focus_lifecycle(ent_desc)

        lbl_loading = tk.Label(inner, text="", font=FONT_LABEL, fg=COLOR_YELLOW, bg=BG_MODAL_CANVAS)
        lbl_loading.grid(row=4, column=0, columnspan=2, sticky="ew", pady=(8, 0))

        btn_save = create_btn_save(dlg.bottom_bar, text="Simpan Rak", size="md")
        btn_save.pack(side="right", padx=(0, 8))

        def _submit_rack():
            code = ent_code.get().strip().upper()
            name = ent_name.get().strip()
            desc = ent_desc.get().strip()
            is_disp = (cb_type.get() == "Rak Display Toko")

            if not code or not name:
                messagebox.showerror("Validasi Gagal", "Kode Rak dan Nama Rak wajib diisi!", parent=dlg)
                ent_code.focus_set()
                return

            btn_save.configure(state="disabled", text="Menyimpan...")
            ent_code.configure(state="disabled")
            ent_name.configure(state="disabled")
            ent_desc.configure(state="disabled")
            cb_type.configure(state="disabled")
            lbl_loading.configure(text="Sedang mendaftarkan rak ke database...")

            def _task():
                return api_client.create_rack(client_config.get("store_id", 1), code, name, is_disp, desc)

            def _on_done(res):
                if not dlg.winfo_exists():
                    return
                messagebox.showinfo("Sukses", f"Rak '{name}' berhasil didaftarkan!", parent=dlg)
                dlg.close_modal()
                self.load_data()

            def _on_err(err):
                if not dlg.winfo_exists():
                    return
                lbl_loading.configure(text="")
                btn_save.configure(state="normal", text="Simpan Rak")
                ent_code.configure(state="normal")
                ent_name.configure(state="normal")
                ent_desc.configure(state="normal")
                cb_type.configure(state="readonly")
                messagebox.showerror("Gagal", str(err), parent=dlg)

            run_in_background(_task, on_done=_on_done, on_error=_on_err, root=dlg)

        btn_save.configure(command=_submit_rack)
        dlg.after(50, lambda: ent_name.focus_set())

    def open_edit_rack_dialog(self):
        """Modern StandardModal: Dialog Edit Data Rak."""
        rack = self._get_selected_rack()
        if not rack:
            return

        dlg = StandardModal(
            self,
            title=f"Edit Rak: {rack.get('code', '')}",
            width=580,
            height=450,
            icon_symbol=""
        )

        card = dlg.card_container
        inner = tk.Frame(card, bg=BG_MODAL_CANVAS, padx=SP_16, pady=SP_16)
        inner.pack(fill="both", expand=True)

        inner.columnconfigure(0, weight=0, minsize=140)
        inner.columnconfigure(1, weight=1)

        # Row 0: Kode Rak
        tk.Label(inner, text="Kode Rak *", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_MODAL_CANVAS, anchor="w").grid(row=0, column=0, sticky="w", pady=8)
        ent_code = tk.Entry(inner, font=FONT_EMPHASIS, bg=BG_INPUT_FIELD, fg=COLOR_BLUE, relief="flat", bd=0, highlightthickness=1, highlightbackground=BORDER_CONTROL, highlightcolor=BORDER_FOCUS)
        ent_code.insert(0, rack.get("code", ""))
        ent_code.grid(row=0, column=1, sticky="ew", pady=8, ipady=scale_dpi(6))
        attach_focus_lifecycle(ent_code)

        # Row 1: Nama Rak
        tk.Label(inner, text="Nama Rak *", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_MODAL_CANVAS, anchor="w").grid(row=1, column=0, sticky="w", pady=8)
        ent_name = tk.Entry(inner, font=FONT_BODY, bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="flat", bd=0, highlightthickness=1, highlightbackground=BORDER_CONTROL, highlightcolor=BORDER_FOCUS)
        ent_name.insert(0, rack.get("name", ""))
        ent_name.grid(row=1, column=1, sticky="ew", pady=8, ipady=scale_dpi(6))
        attach_focus_lifecycle(ent_name)

        # Row 2: Tipe Rak
        tk.Label(inner, text="Tipe Rak *", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_MODAL_CANVAS, anchor="w").grid(row=2, column=0, sticky="w", pady=8)
        cb_type = ttk.Combobox(inner, values=["Rak Display Toko", "Rak Gudang Cadangan"], state="readonly", font=FONT_BODY)
        cb_type.set("Rak Display Toko" if rack.get("is_display_rack") else "Rak Gudang Cadangan")
        cb_type.grid(row=2, column=1, sticky="ew", pady=8, ipady=3)
        bind_readonly_combobox(cb_type)

        # Row 3: Keterangan
        tk.Label(inner, text="Lokasi / Lorong", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_MODAL_CANVAS, anchor="w").grid(row=3, column=0, sticky="w", pady=8)
        ent_desc = tk.Entry(inner, font=FONT_BODY, bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="flat", bd=0, highlightthickness=1, highlightbackground=BORDER_CONTROL, highlightcolor=BORDER_FOCUS)
        ent_desc.insert(0, rack.get("description", "") or "")
        ent_desc.grid(row=3, column=1, sticky="ew", pady=8, ipady=scale_dpi(6))
        attach_focus_lifecycle(ent_desc)

        lbl_loading = tk.Label(inner, text="", font=FONT_LABEL, fg=COLOR_YELLOW, bg=BG_MODAL_CANVAS)
        lbl_loading.grid(row=4, column=0, columnspan=2, sticky="ew", pady=(8, 0))

        btn_save = create_btn_save(dlg.bottom_bar, text="Perbarui Rak", size="md")
        btn_save.pack(side="right", padx=(0, 8))

        def _submit_update():
            code = ent_code.get().strip().upper()
            name = ent_name.get().strip()
            desc = ent_desc.get().strip()
            is_disp = (cb_type.get() == "Rak Display Toko")

            if not code or not name:
                messagebox.showerror("Validasi Gagal", "Kode Rak dan Nama Rak wajib diisi!", parent=dlg)
                ent_code.focus_set()
                return

            btn_save.configure(state="disabled", text="Memperbarui...")
            ent_code.configure(state="disabled")
            ent_name.configure(state="disabled")
            ent_desc.configure(state="disabled")
            cb_type.configure(state="disabled")
            lbl_loading.configure(text="Sedang memperbarui rak di database...")

            payload = {
                "code": code,
                "name": name,
                "is_display_rack": is_disp,
                "description": desc or None
            }

            def _task():
                return api_client.update_rack(rack["id"], payload)

            def _on_done(res):
                if not dlg.winfo_exists():
                    return
                messagebox.showinfo("Sukses", f"Rak '{name}' berhasil diperbarui!", parent=dlg)
                dlg.close_modal()
                self.load_data(reset_page=False)

            def _on_err(err):
                if not dlg.winfo_exists():
                    return
                lbl_loading.configure(text="")
                btn_save.configure(state="normal", text="Perbarui Rak")
                ent_code.configure(state="normal")
                ent_name.configure(state="normal")
                ent_desc.configure(state="normal")
                cb_type.configure(state="readonly")
                messagebox.showerror("Gagal", str(err), parent=dlg)

            run_in_background(_task, on_done=_on_done, on_error=_on_err, root=dlg)

        btn_save.configure(command=_submit_update)
        dlg.after(50, lambda: ent_name.focus_set())

    def _delete_selected_rack(self):
        rack = self._get_selected_rack()
        if not rack:
            return

        rack_id = rack["id"]
        rack_name = rack["name"]
        rack_code = rack.get("code", "")
        p_count = rack.get("product_count", 0) or 0

        warn_extra = f"\n\nPerhatian: Rak ini mencatat {p_count} item produk terkait." if p_count > 0 else ""
        if messagebox.askyesno(
            "Konfirmasi Hapus",
            f"Anda yakin ingin menghapus rak '{rack_name}' ({rack_code})?{warn_extra}\nPastikan tidak ada stok fisik atau riwayat pergerakan pada rak ini.",
            parent=self
        ):
            def _task():
                return api_client.delete_rack(rack_id)

            def _on_done(res):
                if not self.winfo_exists():
                    return
                messagebox.showinfo("Sukses", f"Rak '{rack_name}' berhasil dihapus.", parent=self)
                self.load_data(reset_page=False)

            def _on_err(err):
                if not self.winfo_exists():
                    return
                messagebox.showerror("Gagal Menghapus", str(err), parent=self)

            run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)
