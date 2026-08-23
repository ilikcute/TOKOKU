import tkinter as tk
from tkinter import ttk, messagebox
import customtkinter as ctk
from datetime import datetime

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

        act_frame = ctk.CTkFrame(header, fg_color="transparent")
        act_frame.pack(side="right", padx=16, pady=10)

        btn_add_manual = ctk.CTkButton(
            act_frame, text="➕ Tambah Produk Manual", font=(FONT_NAME, 10, "bold"),
            fg_color=COLOR_GREEN, hover_color=COLOR_GREEN_HOVER, text_color=TEXT_ON_DARK,
            corner_radius=6, height=32, cursor="hand2", command=self._open_add_manual_dialog
        )
        btn_add_manual.pack(side="left", padx=4)

        btn_clear_done = ctk.CTkButton(
            act_frame, text="🧹 Bersihkan Selesai", font=(FONT_NAME, 10, "bold"),
            fg_color=BG_INPUT_MUTED, hover_color="#cbd5e1", text_color=TEXT_PRIMARY,
            border_width=1, border_color=BORDER_DEFAULT,
            corner_radius=6, height=32, cursor="hand2", command=self._clear_completed
        )
        btn_clear_done.pack(side="left", padx=4)

        btn_ref = ctk.CTkButton(
            act_frame, text="🔄 Segarkan", font=(FONT_NAME, 10, "bold"),
            fg_color=BG_INPUT_MUTED, hover_color="#cbd5e1", text_color=TEXT_PRIMARY,
            border_width=1, border_color=BORDER_DEFAULT,
            corner_radius=6, height=32, cursor="hand2", command=self.load_data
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

        btn_sel_all = ctk.CTkButton(
            sel_bar, text="☑️ Pilih Semua", font=(FONT_NAME, 9, "bold"),
            fg_color=BG_INPUT_MUTED, hover_color="#cbd5e1", text_color=TEXT_PRIMARY,
            border_width=1, border_color=BORDER_DEFAULT,
            corner_radius=4, height=26, cursor="hand2", command=self._select_all
        )
        btn_sel_all.pack(side="left", padx=(0, 4))

        btn_desel = ctk.CTkButton(
            sel_bar, text="❌ Batal Pilihan", font=(FONT_NAME, 9, "bold"),
            fg_color=BG_INPUT_MUTED, hover_color="#cbd5e1", text_color=TEXT_PRIMARY,
            border_width=1, border_color=BORDER_DEFAULT,
            corner_radius=4, height=26, cursor="hand2", command=self._deselect_all
        )
        btn_desel.pack(side="left", padx=(0, 4))

        btn_del_sel = ctk.CTkButton(
            sel_bar, text="🗑️ Hapus Antrean Terpilih", font=(FONT_NAME, 9, "bold"),
            fg_color=COLOR_RED, hover_color="#991b1b", text_color=TEXT_ON_DARK,
            corner_radius=4, height=26, cursor="hand2", command=self._delete_selected_queue
        )
        btn_del_sel.pack(side="right")

        # === RIGHT PANEL: LIVE SHELF TAG PREVIEW & PRINT STUDIO (38% WIDTH) ===
        right_card = ctk.CTkFrame(body_split, fg_color=BG_SURFACE_CARD, corner_radius=10, border_width=1, border_color=BORDER_DEFAULT, width=390)
        right_card.pack(side="right", fill="both", expand=False, padx=(8, 0))
        right_card.pack_propagate(False)

        right_content = tk.Frame(right_card, bg=BG_SURFACE_CARD, padx=14, pady=12)
        right_content.pack(fill="both", expand=True)

        tk.Label(
            right_content, text="🏷️ PREVIEW LABEL HARGA RAK (MOCKUP)",
            font=(FONT_NAME, 10, "bold"), fg=COLOR_CYAN, bg=BG_SURFACE
        ).pack(anchor="w", pady=(0, 8))

        # --- SHELF PRICE TAG VISUAL MOCKUP CARD ---
        self.mockup_card = tk.Frame(right_content, bg="#ffffff", relief="solid", bd=2, padx=12, pady=10)
        self.mockup_card.pack(fill="x", pady=(0, 12))

        # Store Header & Date in Mockup
        mock_head = tk.Frame(self.mockup_card, bg="#ffffff")
        mock_head.pack(fill="x")

        store_name_cfg = client_config.get("store_name", "TOKOKU MINIMARKET").upper()
        self.lbl_mock_store = tk.Label(
            mock_head, text=store_name_cfg,
            font=(FONT_NAME, 8, "bold"), fg="#004d40", bg="#ccfbf1", padx=6, pady=2, relief="solid", bd=1
        )
        self.lbl_mock_store.pack(side="left")

        self.lbl_mock_date = tk.Label(
            mock_head, text=datetime.now().strftime("%d/%m/%Y"),
            font=(FONT_NAME, 8), fg="#64748b", bg="#ffffff"
        )
        self.lbl_mock_date.pack(side="right")

        # Product Title in Mockup
        self.lbl_mock_pname = tk.Label(
            self.mockup_card, text="PILIH PRODUK DARI TABEL",
            font=(FONT_NAME, 11, "bold"), fg="#0f172a", bg="#ffffff", wraplength=330, justify="left"
        )
        self.lbl_mock_pname.pack(anchor="w", pady=(8, 2))

        # Barcode & SKU in Mockup
        self.lbl_mock_barcode = tk.Label(
            self.mockup_card, text="|||||||||||||||||||| 0000000000000 | SKU: -",
            font=("Consolas", 9, "bold"), fg="#334155", bg="#ffffff"
        )
        self.lbl_mock_barcode.pack(anchor="w", pady=(0, 6))

        # Price Big Badge in Mockup
        price_box = tk.Frame(self.mockup_card, bg="#f8fafc", relief="solid", bd=1, padx=8, pady=6)
        price_box.pack(fill="x", pady=(0, 6))

        self.lbl_mock_unit = tk.Label(
            price_box, text="HARGA RITEL (PCS):",
            font=(FONT_NAME, 8, "bold"), fg="#64748b", bg="#f8fafc"
        )
        self.lbl_mock_unit.pack(anchor="w")

        self.lbl_mock_price = tk.Label(
            price_box, text="Rp 0,-",
            font=(FONT_NAME, 18, "bold"), fg="#dc2626", bg="#f8fafc"
        )
        self.lbl_mock_price.pack(anchor="w")

        # Shelf Location in Mockup
        self.lbl_mock_loc = tk.Label(
            self.mockup_card, text="📍 Rak Display: [ RAK-A1 ] | Min Display: 5",
            font=(FONT_NAME, 8), fg="#475569", bg="#ffffff"
        )
        self.lbl_mock_loc.pack(anchor="w")

        # --- PRINT CONFIGURATION SECTION ---
        cfg_box = ctk.CTkFrame(right_content, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        cfg_box.pack(fill="x", pady=(0, 12))

        cfg_inner = tk.Frame(cfg_box, bg=BG_SURFACE_CARD, padx=12, pady=10)
        cfg_inner.pack(fill="x")

        tk.Label(cfg_inner, text="KONFIGURASI PENCETAKAN LABEL:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(anchor="w", pady=(0, 6))

        # Format Label
        tk.Label(cfg_inner, text="Ukuran & Format Label:", font=(FONT_NAME, 8, "bold"), fg=TEXT_MUTED, bg=BG_SURFACE_CARD).pack(anchor="w")
        self.cb_paper_format = ttk.Combobox(
            cfg_inner, values=[
                "🏷️ Label Rak Standar (70 x 35 mm)",
                "🏷️ Label Rak Mini (40 x 30 mm)",
                "📄 Kertas Stiker A4 (24 Label / Lembar)",
                "🧾 Struk Kasir Thermal Roll (58/80 mm)"
            ],
            state="readonly"
        )
        self.cb_paper_format.current(0)
        self.cb_paper_format.pack(fill="x", pady=(2, 6), ipady=2)

        # Target Printer
        tk.Label(cfg_inner, text="Printer Tujuan:", font=(FONT_NAME, 8, "bold"), fg=TEXT_MUTED, bg=BG_SURFACE_CARD).pack(anchor="w")
        printers, def_printer = detect_installed_printers()
        self.cb_target_printer = ttk.Combobox(cfg_inner, values=printers, state="readonly")
        if def_printer in printers:
            self.cb_target_printer.set(def_printer)
        elif printers:
            self.cb_target_printer.current(0)
        self.cb_target_printer.pack(fill="x", pady=(2, 6), ipady=2)

        # Quantity of Copies
        qty_row = tk.Frame(cfg_inner, bg=BG_SURFACE_CARD)
        qty_row.pack(fill="x", pady=(2, 4))

        tk.Label(qty_row, text="Jml Salinan per Label:", font=(FONT_NAME, 8, "bold"), fg=TEXT_MUTED, bg=BG_SURFACE_CARD).pack(side="left")
        self.ent_copies = ctk.CTkEntry(
            qty_row, font=(FONT_NAME, 10, "bold"), fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY,
            border_color=BORDER_DEFAULT, corner_radius=4, height=26, width=60
        )
        self.ent_copies.insert(0, "1")
        self.ent_copies.pack(side="right")
        attach_focus_lifecycle(self.ent_copies)

        # --- BIG PRINT BUTTON ---
        self.btn_print = ctk.CTkButton(
            right_content, text="CETAK LABEL HARGA RAK ->", font=(FONT_NAME, 11, "bold"),
            fg_color=COLOR_BLUE, hover_color="#0284c7", text_color=TEXT_ON_DARK,
            corner_radius=8, height=44, cursor="hand2", command=self._do_print_selected
        )
        self.btn_print.pack(fill="x", side="bottom")

    def load_data(self):
        def _fetch():
            queues = api_client.get_price_tag_queue() or []
            prods = api_client.get_products() or []
            return queues, prods

        def _update_ui(res):
            if not self.winfo_exists():
                return
            self.queues, self.products = res
            self._render_table()
            if self.queues:
                self._update_mockup(self.queues[0])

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

    def _update_mockup(self, item):
        self.selected_item = item
        p_name = item.get("product_name", "NAMA PRODUK").upper()
        barcode = item.get("barcode", "0000000000000")
        price = item.get("new_price", 0)

        # Match with master product to get unit & rack details
        prod = next((p for p in self.products if p.get("barcode") == barcode or p.get("id") == item.get("product_id")), None)
        unit = prod.get("unit", "PCS") if prod else "PCS"
        sku = prod.get("sku", "-") if prod else "-"
        min_disp = prod.get("min_display_stock", 5) if prod else 5

        self.lbl_mock_pname.configure(text=p_name)
        self.lbl_mock_barcode.configure(text=f"|||||||||||||||||||| {barcode} | SKU: {sku}")
        self.lbl_mock_unit.configure(text=f"HARGA RITEL ({unit}):")
        self.lbl_mock_price.configure(text=f"{format_rupiah(price)},-")
        self.lbl_mock_loc.configure(text=f"📍 Rak Display: [ RAK-A1 ] | Satuan: {unit} | Min Display: {min_disp}")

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

        printer_name = self.cb_target_printer.get()
        format_name = self.cb_paper_format.get()

        # Build Printable Preview Text
        store_name = client_config.get("store_name", "TOKOKU MINIMARKET").upper()
        now_str = datetime.now().strftime("%d/%m/%Y %H:%M")

        preview_txt = (
            "================================================\n"
            f"          {store_name} - PRICE TAG STUDIO       \n"
            "================================================\n"
            f"Format : {format_name}\n"
            f"Printer: {printer_name}\n"
            f"Waktu  : {now_str}\n"
            f"Jumlah : {len(selected_items)} Label x {copies} Salinan\n"
            "------------------------------------------------\n\n"
        )

        for q in selected_items:
            p_name = q.get("product_name", "PRODUK").upper()
            barcode = q.get("barcode", "-")
            price_str = format_rupiah(q.get("new_price", 0))

            preview_txt += (
                "+----------------------------------------------+\n"
                f"| {store_name:<30} {datetime.now().strftime('%d/%m/%y'):>13} |\n"
                f"| {p_name:<44} |\n"
                f"| Barcode: {barcode:<35} |\n"
                f"| HARGA RITEL: {price_str:>30} |\n"
                "+----------------------------------------------+\n\n"
            )

        def _on_confirm_print():
            try:
                api_client.mark_price_tags_printed(selected_ids)
                messagebox.showinfo("Cetak Berhasil", f"{len(selected_ids)} label harga rak berhasil dikirim ke printer '{printer_name}'!", parent=self)
                self.load_data()
            except Exception as e:
                messagebox.showerror("Gagal", str(e), parent=self)

        PriceTagPrintPreviewDialog(self, title=f"Hasil Cetak Price Tag ({len(selected_items)} Label)", text_content=preview_txt, on_print=_on_confirm_print)


# =============================================================================
# DIALOG TAMBAH PRODUK MANUAL KE ANTREAN CETAK PRICE TAG
# =============================================================================
class AddPriceTagQueueDialog(ctk.CTkToplevel):
    def __init__(self, parent, products, on_success):
        super().__init__(parent)
        self.title("Tambah Produk ke Antrean Cetak Price Tag")
        self.configure(fg_color=BG_MAIN)
        self.resizable(False, False)
        self.transient(parent)
        self.grab_set()

        self.products = products or []
        self.on_success = on_success

        self._build_ui()
        center_window(self, 520, 420, parent)

    def _build_ui(self):
        header = ctk.CTkFrame(self, fg_color=BG_SURFACE_CARD, corner_radius=0)
        header.pack(fill="x")

        tk.Label(
            header, text="➕ TAMBAH LABEL RAK KE ANTREAN CETAK",
            font=(FONT_NAME, 12, "bold"), fg=COLOR_GREEN, bg=BG_SURFACE_CARD
        ).pack(pady=12)

        form = ctk.CTkFrame(self, fg_color=BG_SURFACE_CARD, corner_radius=10, border_width=1, border_color=BORDER_DEFAULT)
        form.pack(fill="both", expand=True, padx=20, pady=15)

        # Select Product
        tk.Label(form, text="Pilih Produk dari Master Data *:", font=(FONT_NAME, 10, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(anchor="w", padx=15, pady=(15, 4))

        prod_vals = [f"{p['id']} - {p['barcode']} - {p['name']} ({format_rupiah(p['sell_price'])})" for p in self.products]
        self.cb_prod = ttk.Combobox(form, values=prod_vals, state="readonly")
        if prod_vals: self.cb_prod.current(0)
        self.cb_prod.pack(fill="x", padx=15, pady=(0, 10), ipady=3)
        self.cb_prod.bind("<<ComboboxSelected>>", self._on_product_selected)

        # Price Entry
        tk.Label(form, text="Harga Jual pada Label Rak (Rp) *:", font=(FONT_NAME, 10, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(anchor="w", padx=15, pady=(0, 4))
        self.ent_price = ctk.CTkEntry(
            form, font=(FONT_NAME, 14, "bold"), fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY,
            border_color=BORDER_DEFAULT, corner_radius=6, height=36
        )
        self.ent_price.pack(fill="x", padx=15, pady=(0, 10))
        attach_focus_lifecycle(self.ent_price)

        if self.products:
            self.ent_price.insert(0, str(int(self.products[0].get("sell_price", 0))))

        # Form Legend
        tk.Label(form, text="* Wajib diisi saat menambahkan label", font=(FONT_NAME, 9), fg=TEXT_MUTED, bg=BG_SURFACE_CARD).pack(anchor="w", padx=15, pady=(0, 4))

        # Progressbar & Loading Status
        self.lbl_loading = tk.Label(form, text="", font=(FONT_NAME, 9, "bold"), fg=COLOR_YELLOW, bg=BG_SURFACE_CARD)
        self.progress = ttk.Progressbar(form, mode="indeterminate")

        # Submit Button
        self.btn_submit = ctk.CTkButton(
            form, text="MASUKKAN KE ANTREAN CETAK ->", font=(FONT_NAME, 11, "bold"),
            fg_color=COLOR_GREEN, hover_color=COLOR_GREEN_HOVER, text_color=TEXT_ON_DARK,
            corner_radius=8, height=40, cursor="hand2", command=self._do_submit
        )
        self.btn_submit.pack(fill="x", padx=15, pady=(0, 15))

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

        # Start loading state & disable inputs to prevent multi-clicks
        self.btn_submit.configure(state="disabled", text="⏳ Memproses Antrean...")
        self.cb_prod.configure(state="disabled")
        self.ent_price.configure(state="disabled")
        self.lbl_loading.configure(text="Sedang memasukkan produk ke antrean cetak...")
        self.lbl_loading.pack(fill="x", padx=15, pady=(0, 4), before=self.btn_submit)
        self.progress.pack(fill="x", padx=15, pady=(0, 10), before=self.btn_submit)
        self.progress.start(10)

        def _task():
            return api_client.add_to_price_tag_queue(prod["id"], old_price, new_price)

        def _on_done(res):
            if not self.winfo_exists():
                return
            self.progress.stop()
            messagebox.showinfo("Sukses", res["message"], parent=self)
            self.on_success()
            self.destroy()

        def _on_err(err):
            if not self.winfo_exists():
                return
            self.progress.stop()
            self.progress.pack_forget()
            self.lbl_loading.pack_forget()
            self.btn_submit.configure(state="normal", text="MASUKKAN KE ANTREAN CETAK ->")
            self.cb_prod.configure(state="readonly")
            self.ent_price.configure(state="normal")
            messagebox.showerror("Gagal", str(err), parent=self)

        run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)


# =============================================================================
# DIALOG PREVIEW CETAK PRICE TAG
# =============================================================================
class PriceTagPrintPreviewDialog(tk.Toplevel):
    def __init__(self, parent, title, text_content, on_print):
        super().__init__(parent)
        self.title(title)
        self.geometry("560x580")
        self.configure(bg="#009688")
        self.transient(parent)
        self.grab_set()

        self.on_print = on_print

        # Header
        header = tk.Frame(self, bg="#004d40", height=50, padx=16, pady=8)
        header.pack(fill="x", side="top")

        tk.Label(
            header, text="🏷️ PRATINJAU CETAK LABEL RAK TOKO",
            font=(FONT_NAME, 12, "bold"), fg="#38bdf8", bg="#004d40"
        ).pack(side="left")

        # Text Card
        card = tk.Frame(self, bg="#ffffff", padx=12, pady=12, relief="solid", bd=1)
        card.pack(fill="both", expand=True, padx=16, pady=12)

        txt = tk.Text(card, font=("Consolas", 10), bg="#f8fafc", fg="#0f172a", relief="solid", bd=1, padx=8, pady=8)
        txt.pack(side="left", fill="both", expand=True)

        sc = tk.Scrollbar(card, orient="vertical", command=txt.yview)
        txt.configure(yscrollcommand=sc.set)
        sc.pack(side="right", fill="y")

        txt.insert("1.0", text_content)
        txt.configure(state="disabled")

        # Action Buttons
        btn_bar = tk.Frame(self, bg="#009688", padx=16, pady=10)
        btn_bar.pack(fill="x", side="bottom")

        btn_confirm = tk.Button(
            btn_bar, text="🖨️ KIRIM KE PRINTER & TANDAI SELESAI", font=(FONT_NAME, 10, "bold"),
            bg="#059669", fg="#ffffff", activebackground="#047857", activeforeground="#ffffff",
            relief="flat", cursor="hand2", padx=16, pady=8, command=self._confirm
        )
        btn_confirm.pack(side="right", padx=(8, 0))

        btn_close = tk.Button(
            btn_bar, text="Tutup", font=(FONT_NAME, 10),
            bg="#64748b", fg="#ffffff", activebackground="#475569", activeforeground="#ffffff",
            relief="flat", cursor="hand2", padx=14, pady=8, command=self.destroy
        )
        btn_close.pack(side="right")

        center_window(self, 560, 580, parent)

    def _confirm(self):
        self.destroy()
        if self.on_print:
            self.on_print()
