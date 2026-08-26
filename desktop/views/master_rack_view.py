import tkinter as tk
from tkinter import ttk, messagebox, filedialog
from datetime import datetime
import customtkinter as ctk
from desktop.styles import (
    BG_MAIN, BG_SURFACE, BG_CARD, BG_INPUT, BG_SURFACE_CARD, BG_INPUT_FIELD, BG_INPUT_MUTED,
    TEXT_PRIMARY, TEXT_SECONDARY, TEXT_MUTED, TEXT_PLACEHOLDER, TEXT_ON_DARK,
    BORDER_DEFAULT, BORDER_FOCUS,
    COLOR_BLUE, COLOR_BLUE_HOVER, COLOR_CYAN, COLOR_GREEN, COLOR_GREEN_HOVER,
    COLOR_YELLOW, COLOR_YELLOW_HOVER, COLOR_RED, COLOR_RED_HOVER,
    FONT_NAME, FONT_TITLE, FONT_SUBTITLE, FONT_BOLD, FONT_REGULAR, FONT_SMALL,
    format_rupiah, center_window, attach_focus_lifecycle, set_entry_state
)
from desktop.api_client import api_client, run_in_background
from desktop.config import client_config
from desktop.views.button_helper import (
    UIButton, create_btn_primary, create_btn_success, create_btn_danger,
    create_btn_secondary, create_btn_warning, create_btn_outline
)
from desktop.views.pagination_helper import TablePaginator

class MasterRackView(tk.Frame):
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

        u_inner = tk.Frame(unified_card, bg=BG_SURFACE_CARD, padx=12, pady=7)
        u_inner.pack(fill="x")

        # Row 1: Title & Action CRUD Buttons
        r1 = tk.Frame(u_inner, bg=BG_SURFACE_CARD)
        r1.pack(fill="x", pady=(0, 6))

        tk.Label(
            r1, text="🏬 MASTER DATA RAK DISPLAY & GUDANG",
            font=(FONT_NAME, 11, "bold"), fg=COLOR_CYAN, bg=BG_SURFACE_CARD
        ).pack(side="left", padx=(2, 10))

        btn_refresh = create_btn_secondary(r1, text="🔄 Segarkan", command=self.load_data)
        btn_refresh.pack(side="right", padx=(2, 0))

        btn_del = create_btn_danger(r1, text="🗑️ Hapus Rak", command=self._delete_selected_rack)
        btn_del.pack(side="right", padx=2)

        btn_print_plano = create_btn_warning(r1, text="🖨️ Cetak Planogram", command=self.open_print_planogram_dialog)
        btn_print_plano.pack(side="right", padx=2)

        btn_view_prod = create_btn_primary(r1, text="📦 Lihat Produk", command=self.open_view_products_dialog)
        btn_view_prod.pack(side="right", padx=2)

        btn_add = create_btn_success(r1, text="+ Tambah Rak", command=self.open_add_rack_dialog)
        btn_add.pack(side="right", padx=2)

        # Row 2: Search, Type Filter, Reset, and Live Count Info
        r2 = tk.Frame(u_inner, bg=BG_SURFACE_CARD)
        r2.pack(fill="x")

        tk.Label(r2, text="Cari:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left", padx=(2, 4))
        self.ent_search = ctk.CTkEntry(
            r2, placeholder_text="Filter kode / nama / lorong...", font=(FONT_NAME, 9),
            fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, placeholder_text_color=TEXT_PLACEHOLDER,
            border_color=BORDER_DEFAULT, corner_radius=6, height=28, width=220
        )
        self.ent_search.pack(side="left", padx=(0, 10))
        self.ent_search.bind("<KeyRelease>", lambda e: self._render_table())
        attach_focus_lifecycle(self.ent_search)

        tk.Label(r2, text="Tipe Rak:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left", padx=(0, 4))
        self.cb_filter_type = ttk.Combobox(r2, state="readonly", width=16, values=["Semua Tipe", "Rak Display Toko", "Rak Gudang Cadangan"])
        self.cb_filter_type.pack(side="left", padx=(0, 10))
        self.cb_filter_type.set("Semua Tipe")
        self.cb_filter_type.bind("<<ComboboxSelected>>", lambda e: self._render_table())

        btn_reset_filter = create_btn_outline(r2, text="↺ Reset", command=self._reset_filters)
        btn_reset_filter.pack(side="left", padx=(0, 10))

        self.lbl_count_info = tk.Label(
            r2, text="Total: 0 rak", font=(FONT_NAME, 9, "bold"),
            fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD
        )
        self.lbl_count_info.pack(side="right", padx=(0, 4))

        # Treeview Card
        tree_card = ctk.CTkFrame(container, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        tree_card.pack(fill="both", expand=True)

        tree_box = tk.Frame(tree_card, bg=BG_SURFACE_CARD)
        tree_box.pack(fill="both", expand=True, padx=12, pady=(12, 4))

        cols = ("no", "code", "name", "type", "prod_count", "desc")
        self.tree = ttk.Treeview(tree_box, columns=cols, show="headings", selectmode="browse", height=13)
        self.tree.heading("no", text="No.")
        self.tree.heading("code", text="Kode Rak")
        self.tree.heading("name", text="Nama Rak")
        self.tree.heading("type", text="Tipe Rak")
        self.tree.heading("prod_count", text="Total Produk")
        self.tree.heading("desc", text="Keterangan / Lokasi Lorong")

        self.tree.column("no", width=40, anchor="center")
        self.tree.column("code", width=110, anchor="w")
        self.tree.column("name", width=200, anchor="w")
        self.tree.column("type", width=150, anchor="center")
        self.tree.column("prod_count", width=100, anchor="center")
        self.tree.column("desc", width=280, anchor="w")

        # Double click row to view products
        self.tree.bind("<Double-1>", lambda e: self.open_view_products_dialog())

        scroll_y = ttk.Scrollbar(tree_box, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll_y.set)

        self.tree.pack(side="left", fill="both", expand=True)
        scroll_y.pack(side="right", fill="y")

        self.paginator = TablePaginator(tree_card, self._render_table, page_size=15, bg=BG_SURFACE_CARD, fg=TEXT_PRIMARY)
        self.paginator.pack(fill="x", side="bottom", padx=12, pady=(0, 6))

    def _reset_filters(self):
        self.ent_search.delete(0, "end")
        self.cb_filter_type.set("Semua Tipe")
        self._render_table()

    def load_data(self):
        store_id = client_config.get("store_id", 1)

        def _fetch():
            return api_client.get_racks(store_id=store_id)

        def _update_ui(racks):
            if not racks and racks != []:
                return
            if not self.winfo_exists():
                return
            self.racks = racks
            self._render_table()

        run_in_background(_fetch, on_done=_update_ui, root=self)

    def _render_table(self):
        q = self.ent_search.get().strip().lower()
        st = self.cb_filter_type.get() if hasattr(self, "cb_filter_type") else "Semua Tipe"
        for row in self.tree.get_children():
            self.tree.delete(row)

        filtered = []
        for r in self.racks:
            if q and q not in r.get("name", "").lower() and q not in r.get("code", "").lower() and q not in (r.get("description") or "").lower():
                continue
            is_disp = r.get("is_display_rack", True)
            if st == "Rak Display Toko" and not is_disp:
                continue
            if st == "Rak Gudang Cadangan" and is_disp:
                continue
            filtered.append(r)

        if hasattr(self, "lbl_count_info"):
            self.lbl_count_info.configure(text=f"Total: {len(filtered)} rak")

        page_items, start_idx = self.paginator.get_slice(filtered)

        for idx, r in enumerate(page_items):
            type_str = "🛒 Rak Display Toko" if r.get("is_display_rack") else "🏢 Rak Gudang Cadangan"
            p_count = r.get("product_count", 0) or 0
            p_count_str = f"{p_count} Item" if p_count > 0 else "0 Item"
            self.tree.insert("", "end", iid=str(r["id"]), values=(
                start_idx + idx + 1,
                r.get("code", "-"),
                r.get("name", "-"),
                type_str,
                p_count_str,
                r.get("description", "-") or "-"
            ))

    def _get_selected_rack(self):
        selected = self.tree.selection()
        if not selected:
            messagebox.showinfo("Pilih Rak", "Pilih salah satu baris rak dari tabel terlebih dahulu!", parent=self)
            return None
        rack_id = int(selected[0])
        return next((r for r in self.racks if r["id"] == rack_id), None)

    # =========================================================================
    # DIALOG: LIHAT PRODUK DI RAK INI (POPUP PREVIEW)
    # =========================================================================
    def open_view_products_dialog(self):
        rack = self._get_selected_rack()
        if not rack:
            return

        dlg = tk.Toplevel(self)
        dlg.title(f"Daftar Produk di Rak: {rack['code']} - {rack['name']}")
        dlg.geometry("820x560")
        dlg.minsize(740, 480)
        dlg.configure(bg="#009688")
        dlg.transient(self)
        dlg.grab_set()

        # Header
        header = tk.Frame(dlg, bg="#004d40", height=65, padx=20, pady=10)
        header.pack(fill="x", side="top")

        lbl_badge = tk.Label(
            header, text="📦", font=(FONT_NAME, 18),
            bg="#00b4d8", fg="#004d40", width=2, height=1, relief="solid", bd=1
        )
        lbl_badge.pack(side="left", padx=(0, 14))

        title_box = tk.Frame(header, bg="#004d40")
        title_box.pack(side="left", fill="y")

        tk.Label(
            title_box, text=f"Daftar Produk di Rak: {rack['code']} ({rack['name']})",
            font=(FONT_NAME, 14, "bold"), fg="#38bdf8", bg="#004d40"
        ).pack(anchor="w")

        tk.Label(
            title_box, text=f"Lokasi: {rack.get('description') or '-'} | Tipe: {'Rak Display Toko' if rack.get('is_display_rack') else 'Rak Gudang'}",
            font=(FONT_NAME, 9), fg="#94a3b8", bg="#004d40"
        ).pack(anchor="w")

        # Main Card
        card = tk.Frame(dlg, bg="#ffffff", padx=16, pady=12, relief="solid", bd=1)
        card.pack(fill="both", expand=True, padx=16, pady=10)

        # Toolbar inside dialog
        top_bar = tk.Frame(card, bg="#ffffff")
        top_bar.pack(fill="x", pady=(0, 8))

        tk.Label(top_bar, text="Filter Produk:", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#ffffff").pack(side="left", padx=(0, 6))
        ent_filter = tk.Entry(top_bar, font=(FONT_NAME, 9), width=24, bg="#f8fafc", relief="solid", bd=1)
        ent_filter.pack(side="left")

        lbl_count = tk.Label(top_bar, text="Memuat data...", font=(FONT_NAME, 9, "bold"), fg=COLOR_CYAN, bg="#ffffff")
        lbl_count.pack(side="right")

        # Treeview for products in this rack
        tree_box = tk.Frame(card, bg="#ffffff")
        tree_box.pack(fill="both", expand=True)

        cols = ("no", "code", "barcode", "name", "unit", "sell_price", "min_disp", "stock_disp", "stock_wh")
        p_tree = ttk.Treeview(tree_box, columns=cols, show="headings", selectmode="browse", height=11)
        p_tree.heading("no", text="No.")
        p_tree.heading("code", text="Kode (8 Digit)")
        p_tree.heading("barcode", text="Barcode")
        p_tree.heading("name", text="Nama Produk")
        p_tree.heading("unit", text="Satuan")
        p_tree.heading("sell_price", text="Harga Jual")
        p_tree.heading("min_disp", text="Min Display")
        p_tree.heading("stock_disp", text="Stok Display")
        p_tree.heading("stock_wh", text="Stok Gudang")

        p_tree.column("no", width=35, anchor="center")
        p_tree.column("code", width=85, anchor="w")
        p_tree.column("barcode", width=105, anchor="w")
        p_tree.column("name", width=190, anchor="w")
        p_tree.column("unit", width=50, anchor="center")
        p_tree.column("sell_price", width=85, anchor="e")
        p_tree.column("min_disp", width=75, anchor="center")
        p_tree.column("stock_disp", width=80, anchor="center")
        p_tree.column("stock_wh", width=80, anchor="center")

        p_scroll = ttk.Scrollbar(tree_box, orient="vertical", command=p_tree.yview)
        p_tree.configure(yscrollcommand=p_scroll.set)
        p_tree.pack(side="left", fill="both", expand=True)
        p_scroll.pack(side="right", fill="y")

        all_items = []

        def _render_prod_list():
            q_p = ent_filter.get().strip().lower()
            for r_item in p_tree.get_children():
                p_tree.delete(r_item)

            matched = []
            for item in all_items:
                if q_p and q_p not in item.get("name", "").lower() and q_p not in item.get("barcode", "").lower() and q_p not in str(item.get("code", "")).lower():
                    continue
                matched.append(item)

            lbl_count.configure(text=f"Total: {len(matched)} Produk")
            for idx, item in enumerate(matched, 1):
                p_tree.insert("", "end", values=(
                    idx,
                    item.get("code", "-"),
                    item.get("barcode", "-"),
                    item.get("name", "-"),
                    item.get("unit", "PCS"),
                    format_rupiah(item.get("sell_price", 0)),
                    f"{item.get('min_display_stock', 5)} {item.get('unit', '')}",
                    f"{item.get('display_stock_qty', 0)} {item.get('unit', '')}",
                    f"{item.get('warehouse_stock_qty', 0)} {item.get('unit', '')}"
                ))

        ent_filter.bind("<KeyRelease>", lambda e: _render_prod_list())

        def _fetch_plano():
            return api_client.get_rack_planogram(rack["id"])

        def _on_plano_loaded(res):
            nonlocal all_items
            if not dlg.winfo_exists():
                return
            all_items = res.get("products", []) if isinstance(res, dict) else []
            _render_prod_list()

        def _on_plano_err(err):
            if not dlg.winfo_exists():
                return
            lbl_count.configure(text="Gagal memuat daftar produk")
            messagebox.showerror("Gagal", str(err), parent=dlg)

        run_in_background(_fetch_plano, on_done=_on_plano_loaded, on_error=_on_plano_err, root=dlg)

        # Bottom Bar
        bottom_bar = tk.Frame(dlg, bg="#009688", padx=16, pady=10)
        bottom_bar.pack(fill="x", side="bottom")

        btn_close = tk.Button(
            bottom_bar, text="Tutup", font=(FONT_NAME, 10, "bold"),
            bg="#64748b", fg="#ffffff", activebackground="#475569", relief="flat",
            cursor="hand2", padx=16, pady=5, command=dlg.destroy
        )
        btn_close.pack(side="right")

        btn_print = tk.Button(
            bottom_bar, text="🖨️ Cetak Lembar Acuan Rak Ini", font=(FONT_NAME, 10, "bold"),
            bg="#0284c7", fg="#ffffff", activebackground="#0369a1", relief="flat",
            cursor="hand2", padx=14, pady=5, command=lambda: [dlg.destroy(), self.open_print_planogram_dialog(rack)]
        )
        btn_print.pack(side="right", padx=(0, 8))

        center_window(dlg, 820, 560, self.winfo_toplevel())

    # =========================================================================
    # DIALOG & CETAK LEMBAR ACUAN PENATAAN RAK (PLANOGRAM & SOP KEBERSIHAN)
    # =========================================================================
    def open_print_planogram_dialog(self, target_rack=None):
        rack = target_rack or self._get_selected_rack()
        if not rack:
            return

        dlg = tk.Toplevel(self)
        dlg.title(f"Pratinjau Lembar Acuan Penataan Rak: {rack['code']}")
        dlg.geometry("740x620")
        dlg.minsize(680, 520)
        dlg.configure(bg="#009688")
        dlg.transient(self)
        dlg.grab_set()

        # Header
        header = tk.Frame(dlg, bg="#004d40", height=65, padx=20, pady=10)
        header.pack(fill="x", side="top")

        lbl_badge = tk.Label(
            header, text="🖨️", font=(FONT_NAME, 18),
            bg="#00b4d8", fg="#004d40", width=2, height=1, relief="solid", bd=1
        )
        lbl_badge.pack(side="left", padx=(0, 14))

        title_box = tk.Frame(header, bg="#004d40")
        title_box.pack(side="left", fill="y")

        tk.Label(
            title_box, text=f"Lembar Acuan Penataan Rak (Planogram)",
            font=(FONT_NAME, 14, "bold"), fg="#38bdf8", bg="#004d40"
        ).pack(anchor="w")

        tk.Label(
            title_box, text=f"SOP Kebersihan & Penataan Display: Rak {rack['code']} - {rack['name']}",
            font=(FONT_NAME, 9), fg="#94a3b8", bg="#004d40"
        ).pack(anchor="w")

        # Main Card with Monospace Text Preview
        card = tk.Frame(dlg, bg="#ffffff", padx=16, pady=12, relief="solid", bd=1)
        card.pack(fill="both", expand=True, padx=16, pady=10)

        txt_preview = tk.Text(
            card, font=("Courier New", 9), bg="#f8fafc", fg="#0f172a",
            wrap="none", relief="solid", bd=1, padx=10, pady=10
        )
        scroll_y = ttk.Scrollbar(card, orient="vertical", command=txt_preview.yview)
        scroll_x = ttk.Scrollbar(card, orient="horizontal", command=txt_preview.xview)
        txt_preview.configure(yscrollcommand=scroll_y.set, xscrollcommand=scroll_x.set)

        scroll_y.pack(side="right", fill="y")
        scroll_x.pack(side="bottom", fill="x")
        txt_preview.pack(fill="both", expand=True)

        txt_preview.insert("1.0", "Sedang menyiapkan dokumen acuan penataan rak...")
        txt_preview.configure(state="disabled")

        def _generate_document_text(plano_data):
            store_title = plano_data.get("store_name", "TOKOKU POS STORE").upper()
            rack_code = plano_data.get("rack_code", "-")
            rack_name = plano_data.get("rack_name", "-")
            rack_desc = plano_data.get("description") or "-"
            rack_type = "Rak Display Toko" if plano_data.get("is_display_rack") else "Rak Gudang"
            products = plano_data.get("products", [])
            now_str = datetime.now().strftime("%d/%m/%Y %H:%M:%S")

            lines = []
            lines.append("=" * 68)
            lines.append(f"{store_title:^68}")
            lines.append(f"{'LEMBAR ACUAN PENATAAN RAK (PLANOGRAM)':^68}")
            lines.append(f"{'SOP KEBERSIHAN & PENATAAN DISPLAY BARANG':^68}")
            lines.append("=" * 68)
            lines.append(f" Kode Rak     : {rack_code}")
            lines.append(f" Nama Rak     : {rack_name}")
            lines.append(f" Tipe / Lokasi: {rack_type} / {rack_desc}")
            lines.append(f" Waktu Cetak  : {now_str}")
            lines.append("-" * 68)
            lines.append(" PETUNJUK OPERASIONAL KASIR / PRAMUNIAGA (KEBERSIHAN RAK):")
            lines.append(" 1. Turunkan seluruh barang pada rak ini ke dalam keranjang susun.")
            lines.append(" 2. Bersihkan debu, ambalan, dan body rak sampai bersih dan kering.")
            lines.append(" 3. Tata kembali produk ke rak sesuai urutan daftar planogram di bawah.")
            lines.append(" 4. Pastikan label harga (price tag) terpasang rapi di bibir rak.")
            lines.append("-" * 68)
            lines.append(f" {'NO':<3} {'BARCODE':<14} {'NAMA PRODUK':<26} {'SATUAN':<7} {'MIN FACING':<10}")
            lines.append("-" * 68)

            if not products:
                lines.append(f" {'(Belum ada produk yang direlasikan ke rak ini)':^66}")
            else:
                for idx, p in enumerate(products, 1):
                    p_bc = str(p.get("barcode", "-"))[:13]
                    p_name = str(p.get("name", "-"))[:25]
                    p_unit = str(p.get("unit", "PCS"))[:6]
                    p_min = f"{p.get('min_display_stock', 5)} {p_unit}"[:9]
                    lines.append(f" {idx:<3} {p_bc:<14} {p_name:<26} {p_unit:<7} {p_min:<10}")

            lines.append("-" * 68)
            lines.append(f" Total Produk Terdaftar : {len(products)} Item")
            lines.append("")
            lines.append(" Kasir / Pelaksana Kebersihan:       Supervisor / Penanggung Jawab:")
            lines.append("")
            lines.append("")
            lines.append(" (___________________________)       (___________________________)")
            lines.append("=" * 68)

            return "\n".join(lines)

        def _fetch_data():
            return api_client.get_rack_planogram(rack["id"])

        def _on_done(res):
            if not dlg.winfo_exists():
                return
            doc_text = _generate_document_text(res)
            txt_preview.configure(state="normal")
            txt_preview.delete("1.0", "end")
            txt_preview.insert("1.0", doc_text)
            txt_preview.configure(state="disabled")

        def _on_err(err):
            if not dlg.winfo_exists():
                return
            txt_preview.configure(state="normal")
            txt_preview.delete("1.0", "end")
            txt_preview.insert("1.0", f"Gagal memuat data planogram: {err}")
            txt_preview.configure(state="disabled")

        run_in_background(_fetch_data, on_done=_on_done, on_error=_on_err, root=dlg)

        # Bottom Bar Action Buttons
        bottom_bar = tk.Frame(dlg, bg="#009688", padx=16, pady=10)
        bottom_bar.pack(fill="x", side="bottom")

        btn_cancel = tk.Button(
            bottom_bar, text="Tutup", font=(FONT_NAME, 10, "bold"),
            bg="#64748b", fg="#ffffff", activebackground="#475569", relief="flat",
            cursor="hand2", padx=16, pady=5, command=dlg.destroy
        )
        btn_cancel.pack(side="right")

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

        btn_save_file = tk.Button(
            bottom_bar, text="💾 Simpan ke File (.txt)", font=(FONT_NAME, 10, "bold"),
            bg="#0284c7", fg="#ffffff", activebackground="#0369a1", relief="flat",
            cursor="hand2", padx=14, pady=5, command=_save_to_file
        )
        btn_save_file.pack(side="right", padx=(0, 8))

        def _print_to_printer():
            txt_preview.configure(state="normal")
            content = txt_preview.get("1.0", "end-1c")
            txt_preview.configure(state="disabled")

            try:
                # Try printing via standard printing / spooler if available
                import tempfile
                import os
                temp_file = os.path.join(tempfile.gettempdir(), f"plano_{rack['code']}.txt")
                with open(temp_file, "w", encoding="utf-8") as tf:
                    tf.write(content)

                try:
                    # Windows print command
                    os.startfile(temp_file, "print")
                    messagebox.showinfo("Cetak", f"Dokumen telah dikirim ke antrean cetak printer default.", parent=dlg)
                except Exception:
                    # Fallback to saving or opening
                    os.startfile(temp_file)
                    messagebox.showinfo("Cetak", f"Dokumen dibuka di teks editor untuk dicetak.", parent=dlg)
            except Exception as ex:
                messagebox.showerror("Gagal Mencetak", str(ex), parent=dlg)

        btn_print = tk.Button(
            bottom_bar, text="🖨️ Kirim ke Printer", font=(FONT_NAME, 10, "bold"),
            bg="#059669", fg="#ffffff", activebackground="#047857", relief="flat",
            cursor="hand2", padx=16, pady=5, command=_print_to_printer
        )
        btn_print.pack(side="right", padx=(0, 8))

        center_window(dlg, 740, 620, self.winfo_toplevel())

    # =========================================================================
    # DIALOG: TAMBAH RAK BARU
    # =========================================================================
    def open_add_rack_dialog(self):
        dlg = tk.Toplevel(self)
        dlg.title("Tambah Rak Display / Gudang")
        dlg.geometry("560x440")
        dlg.resizable(False, False)
        dlg.configure(bg="#009688")
        dlg.transient(self)
        dlg.grab_set()

        # 1. HEADER (DEEP TEAL WITH BADGE)
        header = tk.Frame(dlg, bg="#004d40", height=65, padx=20, pady=10)
        header.pack(fill="x", side="top")

        lbl_badge = tk.Label(
            header, text="🏬", font=(FONT_NAME, 18),
            bg="#00b4d8", fg="#004d40", width=2, height=1, relief="solid", bd=1
        )
        lbl_badge.pack(side="left", padx=(0, 14))

        title_box = tk.Frame(header, bg="#004d40")
        title_box.pack(side="left", fill="y")

        tk.Label(
            title_box, text="Tambah Rak Display / Gudang Baru",
            font=(FONT_NAME, 15, "bold"), fg="#38bdf8", bg="#004d40"
        ).pack(anchor="w")

        tk.Label(
            title_box, text="Daftarkan Kode, Lokasi, dan Tipe Rak Penyimpanan Barang",
            font=(FONT_NAME, 9), fg="#94a3b8", bg="#004d40"
        ).pack(anchor="w")

        # 2. MAIN CARD CONTAINER (WHITE CARD ON TEAL BACKGROUND)
        card = tk.Frame(dlg, bg="#ffffff", padx=22, pady=18, relief="solid", bd=1)
        card.pack(fill="both", expand=True, padx=16, pady=(12, 10))

        card.columnconfigure(0, weight=0, minsize=140)
        card.columnconfigure(1, weight=1)

        # Row 0: Kode Rak
        tk.Label(card, text="Kode Rak *", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#ffffff", anchor="w").grid(row=0, column=0, sticky="w", pady=6)
        ent_code = tk.Entry(card, font=(FONT_NAME, 10), bg="#f8fafc", fg="#0f172a", relief="solid", bd=1, highlightthickness=1, highlightcolor="#0284c7")
        ent_code.grid(row=0, column=1, sticky="ew", pady=6, ipady=4)

        # Row 1: Nama Rak
        tk.Label(card, text="Nama Rak *", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#ffffff", anchor="w").grid(row=1, column=0, sticky="w", pady=6)
        ent_name = tk.Entry(card, font=(FONT_NAME, 10), bg="#f8fafc", fg="#0f172a", relief="solid", bd=1, highlightthickness=1, highlightcolor="#0284c7")
        ent_name.grid(row=1, column=1, sticky="ew", pady=6, ipady=4)

        # Row 2: Tipe Rak
        tk.Label(card, text="Tipe Rak *", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#ffffff", anchor="w").grid(row=2, column=0, sticky="w", pady=6)
        cb_type = ttk.Combobox(card, values=["Rak Display Toko", "Rak Gudang Cadangan"], state="readonly")
        cb_type.current(0)
        cb_type.grid(row=2, column=1, sticky="ew", pady=6, ipady=3)

        # Row 3: Keterangan
        tk.Label(card, text="Lokasi / Lorong", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#ffffff", anchor="w").grid(row=3, column=0, sticky="w", pady=6)
        ent_desc = tk.Entry(card, font=(FONT_NAME, 10), bg="#f8fafc", fg="#0f172a", relief="solid", bd=1, highlightthickness=1, highlightcolor="#0284c7")
        ent_desc.grid(row=3, column=1, sticky="ew", pady=6, ipady=4)

        lbl_loading = tk.Label(card, text="", font=(FONT_NAME, 9, "bold"), fg=COLOR_YELLOW, bg="#ffffff")
        lbl_loading.grid(row=4, column=0, columnspan=2, sticky="ew", pady=(4, 0))

        # 3. BOTTOM ACTION BUTTONS
        bottom_bar = tk.Frame(dlg, bg="#009688", padx=16, pady=10)
        bottom_bar.pack(fill="x", side="bottom")

        btn_cancel = tk.Button(
            bottom_bar, text="Batal", font=(FONT_NAME, 10, "bold"),
            bg="#64748b", fg="#ffffff", activebackground="#475569", activeforeground="#ffffff",
            relief="flat", cursor="hand2", padx=16, pady=5, command=dlg.destroy
        )
        btn_cancel.pack(side="right")

        btn_save = tk.Button(
            bottom_bar, text="Simpan Rak", font=(FONT_NAME, 10, "bold"),
            bg="#059669", fg="#ffffff", activebackground="#047857", activeforeground="#ffffff",
            relief="flat", cursor="hand2", padx=16, pady=5
        )
        btn_save.pack(side="right", padx=(0, 8))

        def _submit_rack():
            try:
                code = ent_code.get().strip()
                name = ent_name.get().strip()
                desc = ent_desc.get().strip()
                if not code or not name:
                    raise Exception("Kode dan Nama Rak wajib diisi!")
                is_disp = (cb_type.get() == "Rak Display Toko")
            except Exception as e:
                messagebox.showerror("Gagal", str(e), parent=dlg)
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
                dlg.destroy()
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
        center_window(dlg, 560, 440, self.winfo_toplevel())

    def _delete_selected_rack(self):
        rack = self._get_selected_rack()
        if not rack:
            return

        rack_id = rack["id"]
        rack_name = rack["name"]

        if messagebox.askyesno("Konfirmasi Hapus", f"Anda yakin ingin menghapus rak '{rack_name}'?", parent=self):
            try:
                api_client.delete_rack(rack_id)
                messagebox.showinfo("Sukses", f"Rak '{rack_name}' berhasil dihapus.", parent=self)
                self.load_data()
            except Exception as e:
                messagebox.showerror("Gagal", str(e), parent=self)
