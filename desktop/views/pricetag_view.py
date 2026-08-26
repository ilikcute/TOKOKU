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
        right_card = ctk.CTkFrame(body_split, fg_color=BG_SURFACE_CARD, corner_radius=10, border_width=1, border_color=BORDER_DEFAULT, width=400)
        right_card.pack(side="right", fill="both", expand=False, padx=(8, 0))
        right_card.pack_propagate(False)

        right_content = tk.Frame(right_card, bg=BG_SURFACE_CARD, padx=14, pady=12)
        right_content.pack(fill="both", expand=True)

        tk.Label(
            right_content, text="🏷️ PRATINJAU LABEL HARGA & LAYOUT KERTAS",
            font=(FONT_NAME, 10, "bold"), fg=COLOR_CYAN, bg=BG_SURFACE
        ).pack(anchor="w", pady=(0, 8))

        # --- SHELF PRICE TAG VISUAL MOCKUP CARD ---
        self.mockup_card = tk.Frame(right_content, bg="#ffffff", relief="solid", bd=2, padx=12, pady=10)
        self.mockup_card.pack(fill="x", pady=(0, 10))

        # Store Header & Format Badge in Mockup
        mock_head = tk.Frame(self.mockup_card, bg="#ffffff")
        mock_head.pack(fill="x")

        store_name_cfg = client_config.get("store_name", "TOKOKU MINIMARKET").upper()
        self.lbl_mock_store = tk.Label(
            mock_head, text=store_name_cfg,
            font=(FONT_NAME, 8, "bold"), fg="#004d40", bg="#ccfbf1", padx=6, pady=2, relief="solid", bd=1
        )
        self.lbl_mock_store.pack(side="left")

        self.lbl_mock_format_badge = tk.Label(
            mock_head, text="🏷️ 70 x 35 mm",
            font=(FONT_NAME, 7, "bold"), fg="#0369a1", bg="#e0f2fe", padx=6, pady=2, relief="solid", bd=1
        )
        self.lbl_mock_format_badge.pack(side="left", padx=(6, 0))

        self.lbl_mock_date = tk.Label(
            mock_head, text=datetime.now().strftime("%d/%m/%Y"),
            font=(FONT_NAME, 8), fg="#64748b", bg="#ffffff"
        )
        self.lbl_mock_date.pack(side="right")

        # Product Title in Mockup
        self.lbl_mock_pname = tk.Label(
            self.mockup_card, text="PILIH PRODUK DARI TABEL",
            font=(FONT_NAME, 11, "bold"), fg="#0f172a", bg="#ffffff", wraplength=340, justify="left"
        )
        self.lbl_mock_pname.pack(anchor="w", pady=(6, 2))

        # Real Barcode Image & SKU Container
        barcode_frame = tk.Frame(self.mockup_card, bg="#ffffff")
        barcode_frame.pack(fill="x", pady=(2, 4))

        self.mock_barcode_photo = None
        self.lbl_barcode_img = tk.Label(barcode_frame, bg="#ffffff")
        self.lbl_barcode_img.pack(side="left", padx=(0, 8))

        self.lbl_sku_tag = tk.Label(
            barcode_frame, text="SKU: -\nPLU: -",
            font=(FONT_NAME, 8, "bold"), fg="#64748b", bg="#ffffff", justify="left"
        )
        self.lbl_sku_tag.pack(side="left", anchor="center")

        # Price Big Badge in Mockup
        price_box = tk.Frame(self.mockup_card, bg="#f8fafc", relief="solid", bd=1, padx=8, pady=4)
        price_box.pack(fill="x", pady=(2, 4))

        self.lbl_mock_unit = tk.Label(
            price_box, text="HARGA RITEL (PCS):",
            font=(FONT_NAME, 8, "bold"), fg="#64748b", bg="#f8fafc"
        )
        self.lbl_mock_unit.pack(anchor="w")

        self.lbl_mock_price = tk.Label(
            price_box, text="Rp 0,-",
            font=(FONT_NAME, 16, "bold"), fg="#dc2626", bg="#f8fafc"
        )
        self.lbl_mock_price.pack(anchor="w")

        # Shelf Location in Mockup
        self.lbl_mock_loc = tk.Label(
            self.mockup_card, text="📍 Rak Display: [ RAK-A1 ] | Satuan: PCS | Min: 5",
            font=(FONT_NAME, 8), fg="#475569", bg="#ffffff"
        )
        self.lbl_mock_loc.pack(anchor="w")

        # Paper Layout Info Box (Dynamic A4 / Thermal / Label)
        self.lbl_paper_layout_info = tk.Label(
            self.mockup_card, text="🏷️ Format Cetak: Label Sticker Rak Standar (70 x 35 mm)",
            font=(FONT_NAME, 8), fg="#475569", bg="#f1f5f9", padx=6, pady=4, relief="solid", bd=1, justify="left", wraplength=340
        )
        self.lbl_paper_layout_info.pack(fill="x", pady=(6, 0))

        # --- PRINT CONFIGURATION SECTION ---
        cfg_box = ctk.CTkFrame(right_content, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        cfg_box.pack(fill="x", pady=(0, 10))

        cfg_inner = tk.Frame(cfg_box, bg=BG_SURFACE_CARD, padx=12, pady=8)
        cfg_inner.pack(fill="x")

        tk.Label(cfg_inner, text="KONFIGURASI PENCETAKAN LABEL:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(anchor="w", pady=(0, 4))

        # Format Label
        tk.Label(cfg_inner, text="Ukuran & Format Layout Kertas:", font=(FONT_NAME, 8, "bold"), fg=TEXT_MUTED, bg=BG_SURFACE_CARD).pack(anchor="w")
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
        self.cb_paper_format.pack(fill="x", pady=(2, 5), ipady=2)
        self.cb_paper_format.bind("<<ComboboxSelected>>", self._on_paper_format_changed)

        # Target Printer
        tk.Label(cfg_inner, text="Printer Tujuan:", font=(FONT_NAME, 8, "bold"), fg=TEXT_MUTED, bg=BG_SURFACE_CARD).pack(anchor="w")
        printers, def_printer = detect_installed_printers()
        self.cb_target_printer = ttk.Combobox(cfg_inner, values=printers, state="readonly")
        if def_printer in printers:
            self.cb_target_printer.set(def_printer)
        elif printers:
            self.cb_target_printer.current(0)
        self.cb_target_printer.pack(fill="x", pady=(2, 5), ipady=2)

        # Quantity of Copies
        qty_row = tk.Frame(cfg_inner, bg=BG_SURFACE_CARD)
        qty_row.pack(fill="x", pady=(2, 2))

        tk.Label(qty_row, text="Jml Salinan per Label:", font=(FONT_NAME, 8, "bold"), fg=TEXT_MUTED, bg=BG_SURFACE_CARD).pack(side="left")
        self.ent_copies = ctk.CTkEntry(
            qty_row, font=(FONT_NAME, 10, "bold"), fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY,
            border_color=BORDER_DEFAULT, corner_radius=4, height=26, width=60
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

    def _on_paper_format_changed(self, event=None):
        self._refresh_paper_layout_notice()

    def _refresh_paper_layout_notice(self):
        fmt = self.cb_paper_format.get()
        if "A4" in fmt:
            self.lbl_mock_format_badge.configure(text="📄 Stiker A4 (24 Label)", bg="#e0e7ff", fg="#3730a3")
            self.lbl_paper_layout_info.configure(
                text="📄 Layout Kertas A4: 24 Label per Lembar (Grid 3 Kolom x 8 Baris)\nUkuran per label: 70 x 37 mm | Margin: 10 mm (Cocok untuk Printer Laser/Inkjet)",
                bg="#f0f9ff", fg="#0369a1"
            )
        elif "Thermal" in fmt:
            self.lbl_mock_format_badge.configure(text="🧾 Thermal Roll (58/80mm)", bg="#fef3c7", fg="#92400e")
            self.lbl_paper_layout_info.configure(
                text="🧾 Layout Roll Thermal: Cetak Berkelanjutan (Continuous Roll)\nDilengkapi garis pemotong/tear mark otomatis antar label rak",
                bg="#fefce8", fg="#854d0e"
            )
        elif "Mini" in fmt:
            self.lbl_mock_format_badge.configure(text="🏷️ Mini (40 x 30 mm)", bg="#dcfce7", fg="#166534")
            self.lbl_paper_layout_info.configure(
                text="🏷️ Layout Label Mini: Sticker Roll 40 x 30 mm (1 Kolom Direct Thermal)",
                bg="#f0fdf4", fg="#15803d"
            )
        else:
            self.lbl_mock_format_badge.configure(text="🏷️ Standar (70 x 35 mm)", bg="#e0f2fe", fg="#0369a1")
            self.lbl_paper_layout_info.configure(
                text="🏷️ Layout Label Standar: Sticker Roll 70 x 35 mm (Direct Thermal/TT 1 Kolom)",
                bg="#f8fafc", fg="#475569"
            )

    def _update_mockup(self, item=None):
        if item is None:
            item = self.selected_item
        if not item:
            return
        self.selected_item = item

        p_name = item.get("product_name", "NAMA PRODUK").upper()
        barcode = str(item.get("barcode", "0000000000000")).strip()
        price = item.get("new_price", 0)

        # Match with master product to get unit & rack details
        prod = next((p for p in self.products if p.get("barcode") == barcode or p.get("id") == item.get("product_id")), None)
        unit = prod.get("unit", "PCS") if prod else "PCS"
        sku = prod.get("sku", "-") if prod else "-"
        min_disp = prod.get("min_display_stock", 5) if prod else 5
        rack_loc = prod.get("rack_name") or prod.get("rack_id") or "RAK-A1"

        self.lbl_mock_pname.configure(text=p_name)
        self.lbl_sku_tag.configure(text=f"SKU: {sku}\nPLU: {barcode}")
        self.lbl_mock_unit.configure(text=f"HARGA RITEL ({unit}):")
        self.lbl_mock_price.configure(text=f"{format_rupiah(price)},-")
        self.lbl_mock_loc.configure(text=f"📍 Rak Display: [ {rack_loc} ] | Satuan: {unit} | Min: {min_disp}")

        # Render Real Scannable Code 128 Barcode Image
        try:
            barcode_pil = Code128Generator.generate_image(
                barcode, module_width=1, height=28, show_text=False, bg_color="#ffffff", fg_color="#000000"
            )
            self.mock_barcode_photo = ImageTk.PhotoImage(barcode_pil)
            self.lbl_barcode_img.configure(image=self.mock_barcode_photo, text="")
        except Exception:
            self.lbl_barcode_img.configure(image="", text=f"|||| {barcode} ||||")

        self._refresh_paper_layout_notice()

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

        printer_name = self.cb_target_printer.get() or "Default Printer"
        format_name = self.cb_paper_format.get()

        def _on_confirm_print():
            try:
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
            printer_name=printer_name,
            copies=copies,
            products=self.products,
            on_print=_on_confirm_print
        )


# =============================================================================
# DIALOG PREVIEW CETAK PRICE TAG (VISUAL PAPER LAYOUT & REAL BARCODE)
# =============================================================================
class PriceTagPrintPreviewDialog(tk.Toplevel):
    def __init__(self, parent, title, items, format_name, printer_name, copies, products, on_print):
        super().__init__(parent)
        self.title(title)
        self.geometry("680x640")
        self.minsize(620, 580)
        self.configure(bg="#009688")
        self.transient(parent)
        self.grab_set()

        self.items = items
        self.format_name = format_name
        self.printer_name = printer_name
        self.copies = copies
        self.products = products
        self.on_print = on_print
        self._barcode_photos = []

        self._build_ui()
        center_window(self, 680, 640, parent)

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

        info_str = f"Layout: {self.format_name} | Printer: {self.printer_name} | Total: {len(self.items)} Label x {self.copies} Salinan"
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

    def _create_label_card(self, parent, item, store_name, now_date, is_compact=False):
        p_name = item.get("product_name", "PRODUK").upper()
        barcode = str(item.get("barcode", "0000000000000")).strip()
        price = item.get("new_price", 0)

        prod = next((p for p in self.products if p.get("barcode") == barcode or p.get("id") == item.get("product_id")), None)
        unit = prod.get("unit", "PCS") if prod else "PCS"
        sku = prod.get("sku", "-") if prod else "-"
        rack_loc = prod.get("rack_name") or prod.get("rack_id") or "RAK-A1"

        card = tk.Frame(parent, bg="#ffffff", relief="solid", bd=1, padx=8, pady=6)

        # Head
        h_row = tk.Frame(card, bg="#ffffff")
        h_row.pack(fill="x")
        tk.Label(h_row, text=store_name, font=(FONT_NAME, 7, "bold"), fg="#004d40", bg="#ccfbf1", padx=4, pady=1).pack(side="left")
        tk.Label(h_row, text=now_date, font=(FONT_NAME, 7), fg="#64748b", bg="#ffffff").pack(side="right")

        # Product Title
        tk.Label(
            card, text=p_name,
            font=(FONT_NAME, 9 if is_compact else 10, "bold"), fg="#0f172a", bg="#ffffff",
            wraplength=180 if is_compact else 450, justify="left", anchor="w"
        ).pack(fill="x", pady=(3, 1))

        # Real Barcode Image
        b_frame = tk.Frame(card, bg="#ffffff")
        b_frame.pack(fill="x", pady=(1, 3))
        try:
            b_pil = Code128Generator.generate_image(
                barcode, module_width=1, height=22 if is_compact else 26, show_text=False, bg_color="#ffffff", fg_color="#000000"
            )
            photo = ImageTk.PhotoImage(b_pil)
            self._barcode_photos.append(photo)
            lbl_b = tk.Label(b_frame, image=photo, bg="#ffffff")
            lbl_b.pack(side="left")
        except Exception:
            tk.Label(b_frame, text=barcode, font=(FONT_NAME, 7), bg="#ffffff").pack(side="left")

        tk.Label(b_frame, text=f" {barcode}\n SKU:{sku}", font=(FONT_NAME, 6 if is_compact else 7), fg="#475569", bg="#ffffff", justify="left").pack(side="left", padx=4)

        # Price Box
        p_box = tk.Frame(card, bg="#f8fafc", relief="solid", bd=1, padx=6, pady=2)
        p_box.pack(fill="x", pady=(2, 2))
        tk.Label(p_box, text=f"HARGA ({unit}):", font=(FONT_NAME, 6 if is_compact else 7, "bold"), fg="#64748b", bg="#f8fafc").pack(anchor="w")
        tk.Label(p_box, text=f"{format_rupiah(price)},-", font=(FONT_NAME, 12 if is_compact else 15, "bold"), fg="#dc2626", bg="#f8fafc").pack(anchor="w")

        # Rack
        tk.Label(card, text=f"📍 {rack_loc} | Satuan: {unit}", font=(FONT_NAME, 6 if is_compact else 7), fg="#64748b", bg="#ffffff", anchor="w").pack(fill="x")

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
