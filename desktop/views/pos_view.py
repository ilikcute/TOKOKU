import tkinter as tk
from tkinter import ttk, messagebox
import customtkinter as ctk
from datetime import datetime
import uuid
import threading
import json
import os
from pathlib import Path

from desktop.styles import (
    BG_MAIN, BG_SURFACE, BG_CARD, BG_INPUT, BG_SURFACE_CARD, BG_INPUT_FIELD, BG_INPUT_MUTED,
    TEXT_PRIMARY, TEXT_SECONDARY, TEXT_MUTED, TEXT_PLACEHOLDER, TEXT_ON_DARK,
    BORDER_DEFAULT, BORDER_FOCUS,
    COLOR_BLUE, COLOR_BLUE_HOVER, COLOR_CYAN, COLOR_GREEN, COLOR_GREEN_HOVER, COLOR_YELLOW, COLOR_RED, COLOR_RED_HOVER,
    BG_STATUS_BAR, COLOR_YELLOW_HOVER, COLOR_DANGER,
    BG_ERROR, BG_SUCCESS, BG_WARNING, TEXT_SKY_ACCENT, BORDER_WARNING_LIGHT,
    TEXT_SUCCESS, TEXT_ERROR,
    PRINT_INK_BLACK,
    COLOR_PRIMARY, COLOR_SUCCESS,
    FONT_NAME, FONT_TITLE, FONT_SUBTITLE, FONT_LARGE_TOTAL, FONT_BOLD, FONT_REGULAR, FONT_SMALL, FONT_MONO,
    format_rupiah, attach_focus_lifecycle, set_entry_state, center_window,
    setup_treeview_zebra_striping, get_zebra_tag,
    get_now_wib, get_today_wib, format_date_id,
    scale_dpi, is_widget_alive
)
from desktop.design_system import (
    FONT_PAGE_TITLE, FONT_SECTION, FONT_SUB_SECTION, FONT_EMPHASIS, FONT_BODY, FONT_LABEL, FONT_CAPTION
)
from desktop.spacing import SP_2, SP_4, SP_16
from desktop.api_client import api_client, run_in_background
from desktop.config import client_config
from desktop.views.payment_dialog import PaymentDialog
from desktop.views.receipt_dialog import ReceiptDialog, format_receipt_text
from desktop.views.button_helper import (
    UIButton, create_btn_primary, create_btn_success, create_btn_danger,
    create_btn_secondary, create_btn_warning, create_btn_outline
)

# --- M4: Persist pending sales ke disk ---
_PENDING_FILE = Path(os.getenv("APPDATA", Path.home() / "AppData" / "Roaming")) / "TOKOKU" / "pending_sales.json"

class ProductSearchModal(tk.Toplevel):
    """
    Modal Dialog Pencarian Produk & Katalog Luas & Lebar (Tombol Cepat [F1]).
    Membuka jendela Toplevel terpisah berukuran 980x620 pixel agar kasir leluasa
    mencari ribuan produk berdasarkan nama, barcode, atau kategori.
    """
    def __init__(self, parent_pos, initial_query=""):
        super().__init__(parent_pos)
        self.parent_pos = parent_pos
        self.title("🔍 Pencarian Produk & Katalog Barang - TOKOKU POS [F1]")
        modal_w = scale_dpi(980)
        modal_h = scale_dpi(620)
        self.geometry(f"{modal_w}x{modal_h}")
        self.minsize(min(modal_w, scale_dpi(700)), min(modal_h, scale_dpi(480)))
        self.configure(bg=BG_MAIN)
        self.transient(parent_pos)
        self.grab_set()

        center_window(self, modal_w, modal_h, parent=parent_pos)

        self._search_timer = None
        self.products_data = []

        self._build_ui(initial_query)
        self._load_products(initial_query)

        self.bind("<Escape>", lambda e: self.destroy())

    def _build_ui(self, initial_query):
        # 1. Header Card
        header = ctk.CTkFrame(self, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        header.pack(fill="x", padx=SP_16, pady=(12, 8))

        top_info = tk.Frame(header, bg=BG_SURFACE_CARD)
        top_info.pack(fill="x", padx=12, pady=(10, 4))
        tk.Label(
            top_info, text="🔍 PENCARIAN PRODUK / KATALOG BARANG [F1]",
            font=FONT_SECTION, fg=COLOR_CYAN, bg=BG_SURFACE_CARD
        ).pack(side="left")
        tk.Label(
            top_info, text="Ketik kata kunci lalu tekan [ENTER] atau klik ganda produk untuk memasukkan ke keranjang",
            font=FONT_SMALL, fg=TEXT_MUTED, bg=BG_SURFACE_CARD
        ).pack(side="right")

        search_row = tk.Frame(header, bg=BG_SURFACE_CARD)
        search_row.pack(fill="x", padx=12, pady=(4, 10))

        tk.Label(search_row, text="Cari Produk:", font=FONT_EMPHASIS, fg=TEXT_PRIMARY, bg=BG_SURFACE_CARD).pack(side="left")
        self.ent_search = ctk.CTkEntry(
            search_row, placeholder_text="Ketik nama barang, kode barcode, atau kategori...",
            font=FONT_SECTION, fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY,
            placeholder_text_color=TEXT_PLACEHOLDER, border_color=BORDER_DEFAULT, corner_radius=6, height=38
        )
        self.ent_search.pack(side="left", fill="x", expand=True, padx=(8, 10))
        if initial_query:
            self.ent_search.insert(0, initial_query)
        self.ent_search.bind("<KeyRelease>", self._on_search_keyrelease)
        self.ent_search.bind("<Return>", lambda e: self._on_enter_pressed())
        self.ent_search.bind("<Down>", lambda e: self._focus_table())
        attach_focus_lifecycle(self.ent_search)

        tk.Label(search_row, text="Qty:", font=FONT_EMPHASIS, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left")

        init_qty = "1"
        if hasattr(self.parent_pos, "ent_qty"):
            init_qty = self.parent_pos.ent_qty.get().strip() or "1"

        self.ent_qty = ctk.CTkEntry(
            search_row, font=FONT_SECTION, width=55, height=38,
            fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, border_color=BORDER_DEFAULT, corner_radius=6
        )
        self.ent_qty.pack(side="left", padx=(4, 10))
        self.ent_qty.insert(0, init_qty)

        btn_reset = create_btn_secondary(search_row, text="🔄 Reset", command=self._reset_search, size="sm")
        btn_reset.pack(side="left", padx=(0, 6))

        # 2. Main Table Card
        table_frame = ctk.CTkFrame(self, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        table_frame.pack(fill="both", expand=True, padx=SP_16, pady=(0, 8))

        cols = ("barcode", "name", "category", "price", "stock", "unit")
        self.tree = ttk.Treeview(table_frame, columns=cols, show="headings", selectmode="browse")
        self.tree.heading("barcode", text="PLU / Barcode")
        self.tree.heading("name", text="Deskripsi Nama Produk")
        self.tree.heading("category", text="Kategori")
        self.tree.heading("price", text="Harga Jual (Rp)")
        self.tree.heading("stock", text="Stok Toko")
        self.tree.heading("unit", text="Satuan")

        self.tree.column("barcode", width=scale_dpi(140), anchor="center")
        self.tree.column("name", width=scale_dpi(340), anchor="w")
        self.tree.column("category", width=scale_dpi(140), anchor="w")
        self.tree.column("price", width=scale_dpi(120), anchor="e")
        self.tree.column("stock", width=scale_dpi(90), anchor="center")
        self.tree.column("unit", width=scale_dpi(70), anchor="center")

        scr_y = ttk.Scrollbar(table_frame, orient="vertical", command=self.tree.yview)
        scr_x = ttk.Scrollbar(table_frame, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=scr_y.set, xscrollcommand=scr_x.set)
        setup_treeview_zebra_striping(self.tree)

        self.tree.pack(side="left", fill="both", expand=True, padx=(8, 0), pady=8)
        scr_y.pack(side="right", fill="y", pady=8, padx=(0, 8))

        self.tree.bind("<Double-1>", lambda e: self._choose_selected())
        self.tree.bind("<Return>", lambda e: self._choose_selected())

        # 3. Bottom Action Bar
        bottom_bar = tk.Frame(self, bg=BG_MAIN)
        bottom_bar.pack(fill="x", padx=SP_16, pady=(0, 12))

        self.lbl_status = tk.Label(bottom_bar, text="Memuat produk...", font=FONT_SMALL, fg=TEXT_MUTED, bg=BG_MAIN)
        self.lbl_status.pack(side="left")

        btn_cancel = create_btn_secondary(bottom_bar, text="[ESC] Tutup / Batal", command=self.destroy, size="sm")
        btn_cancel.pack(side="right", padx=(6, 0))

        btn_select = create_btn_primary(bottom_bar, text="[ENTER] Masukkan ke Keranjang", command=self._choose_selected, size="sm")
        btn_select.pack(side="right")

        self.after(50, lambda: self.ent_search.focus_set())

    def _focus_table(self):
        children = self.tree.get_children()
        if children:
            self.tree.focus(children[0])
            self.tree.selection_set(children[0])
            self.tree.focus_set()

    def _reset_search(self):
        self.ent_search.delete(0, "end")
        self._load_products("")
        self.ent_search.focus_set()

    def _on_search_keyrelease(self, event=None):
        if event and event.keysym in ("Return", "Up", "Down", "Left", "Right", "Escape", "Tab"):
            return
        if self._search_timer:
            try:
                self.after_cancel(self._search_timer)
            except Exception:
                pass
            self._search_timer = None

        q = self.ent_search.get().strip()
        self._search_timer = self.after(250, lambda: self._load_products(q))

    def _on_enter_pressed(self):
        children = self.tree.get_children()
        if not children:
            q = self.ent_search.get().strip()
            self._load_products(q)
            return
        selected = self.tree.selection()
        if not selected:
            self.tree.selection_set(children[0])
            self.tree.focus(children[0])
        self._choose_selected()

    def _load_products(self, query=""):
        store_id = client_config.get("store_id", 1)
        q = query.strip()
        limit = 50 if q else 35

        def _fetch():
            return api_client.get_products(store_id=store_id, query=q if q else None, limit=limit, include_forecasting=False)

        def _on_done(products):
            if not is_widget_alive(self):
                return
            self.products_data = products or []
            for r in self.tree.get_children():
                self.tree.delete(r)

            for idx, p in enumerate(self.products_data):
                p_code = p.get("barcode") or p.get("sku") or p.get("code") or f"{p['id']:08d}"
                cat_name = p.get("category_name") or (p.get("category", {}).get("name") if isinstance(p.get("category"), dict) else "-")
                self.tree.insert("", "end", iid=str(p["id"]), values=(
                    p_code,
                    p.get("name", "-"),
                    cat_name,
                    f"{p.get('sell_price', 0):,.0f}".replace(",", "."),
                    f"{p.get('total_stock', 0)}",
                    p.get("unit", "PCS")
                ), tags=(get_zebra_tag(idx),))

            total_found = len(self.products_data)
            if not q:
                self.lbl_status.configure(text=f"Menampilkan {total_found} produk teratas. Ketik nama untuk mencari.")
            else:
                self.lbl_status.configure(text=f"Ditemukan {total_found} produk untuk '{q}'.")

            children = self.tree.get_children()
            if children:
                self.tree.selection_set(children[0])
                self.tree.focus(children[0])

        run_in_background(_fetch, on_done=_on_done, root=self)

    def _choose_selected(self):
        selected = self.tree.selection()
        if not selected:
            children = self.tree.get_children()
            if children:
                selected = [children[0]]
            else:
                messagebox.showinfo("Pilih Produk", "Pilih salah satu produk dalam tabel terlebih dahulu.", parent=self)
                return

        prod_id = int(selected[0])
        prod = next((p for p in self.products_data if p["id"] == prod_id), None)
        if not prod:
            return

        qty_val = 1
        try:
            raw_q = self.ent_qty.get().strip()
            qty_val = int(raw_q) if int(raw_q) > 0 else 1
        except Exception:
            qty_val = 1

        added = self.parent_pos.add_to_cart(prod, qty=qty_val)
        if added is False:
            messagebox.showwarning(
                "Stok Tidak Mencukupi",
                f"Stok untuk '{prod.get('name', 'Produk')}' KOSONG atau tidak mencukupi di toko ini!\nBarang tidak dapat dimasukkan ke keranjang belanja.",
                parent=self
            )
            return

        if hasattr(self.parent_pos, "lbl_catalog_status"):
            self.parent_pos.lbl_catalog_status.configure(
                text=f"✓ Masuk keranjang ({qty_val}x): {prod.get('name', '')[:25]}"
            )

        self.destroy()
        self.parent_pos.focus_scanner()


class ChangeReturnModal(tk.Toplevel):
    """
    Modal Khusus Uang Kembalian Kasir (Font Besar & Tebal Hitam).
    Mempermudah kasir dalam mengambil uang di laci kasir agar perhitungan
    tidak terjadi selisih dan transaksi selesai dengan cepat.
    """
    def __init__(self, parent, change_amount, grand_total=0.0, cash_paid=0.0, on_close=None):
        super().__init__(parent)
        self.parent = parent
        self.change_amount = float(change_amount)
        self.grand_total = float(grand_total)
        self.cash_paid = float(cash_paid)
        self.on_close = on_close

        self.title("💵 UANG KEMBALIAN KASIR - TOKOKU POS")
        modal_w = scale_dpi(700)
        modal_h = scale_dpi(520)
        self.geometry(f"{modal_w}x{modal_h}")
        self.minsize(modal_w, modal_h)
        self.configure(bg=BG_SURFACE_CARD)
        self.transient(parent)
        try:
            self.grab_set()
        except Exception:
            pass
        self.resizable(False, False)

        center_window(self, modal_w, modal_h, parent=parent)

        self._build_ui()
        self._bind_keys()

    def _build_ui(self):
        # 1. Header Bar (Deep Slate)
        header = tk.Frame(self, bg=TEXT_PRIMARY, height=50)
        header.pack(fill="x", side="top")
        tk.Label(
            header, text="💵 INFORMASI UANG KEMBALIAN PELANGGAN",
            font=FONT_SECTION, fg=TEXT_SKY_ACCENT, bg=TEXT_PRIMARY
        ).pack(side="left", padx=16, pady=12)

        # 2. Ringkasan Finansial Transaksi
        info_frame = tk.Frame(self, bg=BG_SURFACE_CARD, padx=24, pady=10)
        info_frame.pack(fill="x")

        r1 = tk.Frame(info_frame, bg=BG_SURFACE_CARD)
        r1.pack(fill="x", pady=2)
        tk.Label(r1, text="Total Tagihan Belanja:", font=(FONT_NAME, 12), fg=TEXT_MUTED, bg=BG_SURFACE_CARD).pack(side="left")
        tk.Label(r1, text=format_rupiah(self.grand_total), font=FONT_SECTION, fg=TEXT_PRIMARY, bg=BG_SURFACE_CARD).pack(side="right")

        r2 = tk.Frame(info_frame, bg=BG_SURFACE_CARD)
        r2.pack(fill="x", pady=2)
        tk.Label(r2, text="Uang Tunai Diterima:", font=(FONT_NAME, 12), fg=TEXT_MUTED, bg=BG_SURFACE_CARD).pack(side="left")
        tk.Label(r2, text=format_rupiah(self.cash_paid), font=FONT_SECTION, fg=TEXT_PRIMARY, bg=BG_SURFACE_CARD).pack(side="right")

        sep = tk.Frame(self, height=2, bg=BORDER_DEFAULT)
        sep.pack(fill="x", padx=24, pady=6)

        # 3. KOTAK KEMBALIAN UTAMA (FONT BESAR & TEBAL HITAM)
        box_center = tk.Frame(self, bg=BG_INPUT_MUTED, bd=2, relief="solid", highlightbackground=TEXT_PRIMARY)
        box_center.pack(fill="both", expand=True, padx=24, pady=(6, 10))

        tk.Label(
            box_center, text="UANG KEMBALIAN YANG HARUS DIAMBIL DARI LACI:",
            font=FONT_SUB_SECTION, fg=TEXT_MUTED, bg=BG_INPUT_MUTED
        ).pack(pady=(16, 4))

        # Angka Kembalian Besar & Tebal Hitam (PRINT_INK_BLACK / TEXT_PRIMARY)
        # ⚡ Ukuran font adaptif agar tidak terpotong pada angka panjang ataupun "Rp 0 (UANG PAS)"
        change_str = format_rupiah(self.change_amount) if self.change_amount > 0 else "Rp 0 (UANG PAS)"
        if len(change_str) > 16:
            font_size = 28
        elif len(change_str) >= 13:  # e.g. "Rp 0 (UANG PAS)"
            font_size = 32
        elif len(change_str) >= 10:
            font_size = 36
        else:
            font_size = 46

        self.lbl_big_change = tk.Label(
            box_center, text=change_str,
            font=(FONT_NAME, font_size, "bold"), fg=TEXT_PRIMARY, bg=BG_INPUT_MUTED
        )
        self.lbl_big_change.pack(pady=(6, 8), fill="x", padx=12)

        # Saran Pecahan Uang di Laci
        breakdown_text = self._get_cash_breakdown(int(self.change_amount))
        if breakdown_text:
            saran_box = tk.Frame(box_center, bg=BG_STATUS_BAR, padx=12, pady=6, relief="flat")
            saran_box.pack(fill="x", padx=16, pady=(0, 12))
            tk.Label(
                saran_box, text=f"💡 Saran Lembar di Laci: {breakdown_text}",
                font=FONT_EMPHASIS, fg=TEXT_PRIMARY, bg=BG_STATUS_BAR
            ).pack()

        # 4. Tombol Aksi Bawah
        bottom_bar = tk.Frame(self, bg=BG_SURFACE_CARD, padx=24, pady=12)
        bottom_bar.pack(fill="x", side="bottom")

        btn_finish = create_btn_success(
            bottom_bar, text="[ENTER / SPASI] SELESAI & LANJUT TRANSAKSI BERIKUTNYA [ESC]",
            command=self._close_modal
        )
        btn_finish.pack(fill="x", ipady=8)

    def _get_cash_breakdown(self, amount: int) -> str:
        if amount <= 0:
            return "Uang pas, tidak ada kembalian."
        denominations = [
            (100000, "100rb"), (50000, "50rb"), (20000, "20rb"),
            (10000, "10rb"), (5000, "5rb"), (2000, "2rb"),
            (1000, "1rb"), (500, "500"), (200, "200"), (100, "100")
        ]
        parts = []
        rem = amount
        for d_val, d_name in denominations:
            if rem >= d_val:
                cnt = rem // d_val
                rem = rem % d_val
                parts.append(f"{cnt}x {d_name}")
            if len(parts) >= 4:
                break
        return " • ".join(parts) if parts else ""

    def _bind_keys(self):
        self.bind("<Return>", lambda e: self._close_modal())
        self.bind("<KP_Enter>", lambda e: self._close_modal())
        self.bind("<space>", lambda e: self._close_modal())
        self.bind("<Escape>", lambda e: self._close_modal())
        self.focus_set()

    def _close_modal(self):
        self.destroy()
        if self.on_close:
            try:
                self.on_close()
            except Exception:
                pass


class POSView(tk.Frame):
    """
    Tampilan Layar POS Utama Terpadu (Inspirasi Standar Ritel Nasional / Indomaret):
    - Layar Utama (Kiri/Tengah): Daftar Transaksi Keranjang Belanjaan (Hero) + Mekanisme Promo Aktif
    - Layar Bawah: Transaksi Penjualan (Input Barcode [F2] & Qty + Shortcut Aksi)
    - Tombol Cepat [F1]: Membuka Modal Pencarian Produk Luas & Lebar (ProductSearchModal)
    - Layar Kanan: Identitas Transaksi (Pelanggan/Member [F9]) + Modal/Jenis Alat Bayar (Tunai [F4], QRIS [F8], Kartu [F7])
                   dengan Rincian Finansial, Uang Diterima, Kembalian, dan Tombol Eksekusi Bayar [F12 / ENTER]
    """
    def __init__(self, parent, main_app):
        super().__init__(parent, bg=BG_MAIN)
        self.main_app = main_app
        self.cart = []
        self.products = []
        self.categories = []
        self.active_promotions = []
        self.customers = []
        self.selected_customer = None
        self.selected_payment_method = "CASH"
        self.pending_sales = []  # akan di-load dari disk di _load_pending()
        self._search_timer = None
        self._preview_sync_timer = None
        self.stock_warnings = []
        self.is_checking_out = False

        self._build_ui()
        is_unauth_main = getattr(main_app, "__class__", None).__name__ == "MainWindow" and getattr(main_app, "current_user", None) is None
        if not is_unauth_main:
            self.load_catalog()
            self.load_active_promotions()
            self._load_pending()
        self._bind_pos_shortcuts()
        self._update_clock()

    # --- M4: Disk Persistence Helpers ---

    def _load_pending(self):
        """Load pending sales dari disk. Filter per shift_id aktif; buang entri shift lama."""
        try:
            if not _PENDING_FILE.exists():
                return
            data = json.loads(_PENDING_FILE.read_text(encoding="utf-8"))
            if not isinstance(data, list):
                return
            current_shift_id = None
            if hasattr(self.main_app, "active_shift") and self.main_app.active_shift:
                current_shift_id = self.main_app.active_shift.get("id")
            if current_shift_id is not None:
                data = [p for p in data if p.get("shift_id") == current_shift_id]
            else:
                # Shift belum buka — simpan semua, biarkan kasir recall setelah buka shift
                pass
            self.pending_sales = data
            count = len(self.pending_sales)
            if count and hasattr(self, "btn_pending"):
                self.btn_pending.configure(text=f"\U0001f4e6 Recall Pending ({count})")
        except Exception:
            self.pending_sales = []

    def _persist_pending(self):
        """Tulis self.pending_sales ke disk JSON secara aman (atomic-ish write)."""
        try:
            _PENDING_FILE.parent.mkdir(parents=True, exist_ok=True)
            tmp = _PENDING_FILE.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.pending_sales, ensure_ascii=False, indent=2), encoding="utf-8")
            tmp.replace(_PENDING_FILE)
        except Exception:
            pass  # Kegagalan write tidak boleh crash aplikasi POS

    def _update_clock(self):
        if not is_widget_alive(self):
            return
        now_wib = get_now_wib()
        now_str = f"{format_date_id(now_wib)}   {now_wib.strftime('%H:%M:%S')} WIB"
        if hasattr(self, "lbl_clock"):
            self.lbl_clock.configure(text=now_str)
        self.after(1000, self._update_clock)

    def load_active_promotions(self):
        def _fetch():
            promos = api_client.get_promotions() or []
            custs = api_client.get_customers(is_active=True) if hasattr(api_client, "get_customers") else []
            return promos, custs

        def _done(res):
            if not is_widget_alive(self):
                return
            self.active_promotions, self.customers = res
            self._populate_promo_panel()
            self._recalculate_promos()
            self.render_cart()

        run_in_background(_fetch, on_done=_done, root=self)

    def _populate_promo_panel(self):
        if not hasattr(self, "promo_listbox"):
            return
        self.promo_listbox.delete(0, "end")
        if not self.active_promotions:
            self.promo_listbox.insert("end", " • Tidak ada promo aktif")
            self.promo_listbox.insert("end", " • Diskon Member tetap berlaku")
            return

        for p in self.active_promotions:
            if not p.get("is_active", True):
                continue
            name = p.get("name", "Promo")
            ptype = p.get("promo_type", "DIRECT_DISCOUNT")
            disc_p = p.get("discount_percent")
            disc_a = p.get("discount_amount")

            if ptype == "BUY_X_GET_Y":
                self.promo_listbox.insert("end", f"🎁 {name}")
                self.promo_listbox.insert("end", f"   Beli {p.get('min_purchase_qty', 1)} Gratis {p.get('reward_qty', 1)}")
            elif disc_p and float(disc_p) > 0:
                self.promo_listbox.insert("end", f"🏷️ {name} (-{disc_p:.0f}%)")
            elif disc_a and float(disc_a) > 0:
                self.promo_listbox.insert("end", f"🏷️ {name} (-{format_rupiah(disc_a)})")
            else:
                self.promo_listbox.insert("end", f"⭐ {name}")
        self.promo_listbox.insert("end", "━━━━━━━━━━━━━━━━━━━━━━")
        self.promo_listbox.insert("end", "⭐ Silver -2% | Gold -3.5%")
        self.promo_listbox.insert("end", "⭐ Platinum -5.0%")

    def _build_ui(self):
        # 1. TOP HEADER BANNER: INFORMASI KASIR & DIGITAL CLOCK (SLIM)
        header_frame = ctk.CTkFrame(self, fg_color=BG_SURFACE_CARD, corner_radius=6, border_width=1, border_color=BORDER_DEFAULT)
        header_frame.pack(fill="x", padx=10, pady=(4, 4))

        h_left = tk.Frame(header_frame, bg=BG_SURFACE_CARD)
        h_left.pack(side="left", padx=10, pady=3)
        tk.Label(h_left, text="🏪 INFORMASI KASIR - TOKOKU POS.NET", font=FONT_LABEL, fg=COLOR_CYAN, bg=BG_SURFACE_CARD).pack(anchor="w")

        reg_info = "Terminal Kasir 01"
        info_color = TEXT_SECONDARY
        if hasattr(self.main_app, "active_shift") and self.main_app.active_shift:
            sh = self.main_app.active_shift
            cashier_name = self.main_app.current_user.get("full_name", "Kasir") if self.main_app.current_user else "Kasir"
            reg_info = f"Kasir: {cashier_name} | Shift: #{sh.get('shift_number', 1)} | Reg: {sh.get('register_no', 'REG-01')}"
            if sh.get("is_cross_day"):
                reg_info += f" | ⚠️ SHIFT LINTAS HARI ({sh.get('start_date', '')}) - SEGERA TUTUP!"
                info_color = COLOR_DANGER

        self.lbl_shift_info = tk.Label(h_left, text=reg_info, font=(FONT_NAME, 8), fg=info_color, bg=BG_SURFACE_CARD)
        self.lbl_shift_info.pack(anchor="w")

        h_right = tk.Frame(header_frame, bg=BG_SURFACE_CARD)
        h_right.pack(side="right", padx=10, pady=3)
        self.lbl_clock = tk.Label(h_right, text="--:--:--", font=FONT_EMPHASIS, fg=COLOR_YELLOW, bg=BG_SURFACE_CARD)
        self.lbl_clock.pack(anchor="e")
        tk.Label(h_right, text="Pastikan nominal bayar dan barang belanjaan sesuai", font=(FONT_NAME, 8), fg=TEXT_MUTED, bg=BG_SURFACE_CARD).pack(anchor="e")

        # 2. MAIN 2-COLUMN PANED: LEFT (CART + PROMO + INPUT) vs RIGHT (IDENTITY + SETTLEMENT)
        paned = tk.PanedWindow(self, orient="horizontal", bg=BG_MAIN, bd=0, sashwidth=6)
        paned.pack(fill="both", expand=True, padx=10, pady=(0, 6))

        # =========================================================================
        # --- LEFT PANEL: HERO KERANJANG BELANJA, PROMOSI, & TRANSAKSI PENJUALAN ---
        # =========================================================================
        left_frame = ctk.CTkFrame(paned, fg_color=BG_SURFACE_CARD, corner_radius=10, border_width=1, border_color=BORDER_DEFAULT)
        paned.add(left_frame, minsize=scale_dpi(580), stretch="always")

        # C. PANEL BAWAH: TRANSAKSI PENJUALAN (BARANG, QTY, & SHORTCUT) - DIPACK DULU DI DASAR AGAR TIDAK TERPOTONG
        scan_box = ctk.CTkFrame(left_frame, fg_color=BG_INPUT_MUTED, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        scan_box.pack(side="bottom", fill="x", padx=8, pady=(2, 6))

        # TOP SUB-SPLIT: PROMOSI (Kiri) & DAFTAR TRANSAKSI (Tengah/Kanan) - MENGISI SISA RUANG ATAS
        cart_promo_paned = tk.PanedWindow(left_frame, orient="horizontal", bg=BG_SURFACE_CARD, bd=0, sashwidth=4)
        cart_promo_paned.pack(side="top", fill="both", expand=True, padx=8, pady=(6, 2))

        # A. PANEL PROMOSI (Kompak agar hemat ruang horizontal)
        self.frame_promo = tk.Frame(cart_promo_paned, bg=BG_INPUT_FIELD, bd=1, relief="solid")
        cart_promo_paned.add(self.frame_promo, minsize=scale_dpi(160), width=scale_dpi(175), stretch="never")

        p_header = tk.Frame(self.frame_promo, bg=BG_SURFACE)
        p_header.pack(fill="x")
        tk.Label(p_header, text="🎁 MEKANISME PROMO", font=FONT_LABEL, fg=COLOR_CYAN, bg=BG_SURFACE).pack(side="left", padx=8, pady=4)

        self.promo_listbox = tk.Listbox(
            self.frame_promo, bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY,
            font=FONT_CAPTION, bd=0, highlightthickness=0, selectbackground=BG_SURFACE
        )
        promo_scroll = ttk.Scrollbar(self.frame_promo, orient="vertical", command=self.promo_listbox.yview)
        self.promo_listbox.configure(yscrollcommand=promo_scroll.set)
        self.promo_listbox.pack(side="left", fill="both", expand=True, padx=(4, 0), pady=4)
        promo_scroll.pack(side="right", fill="y", pady=4)

        # B. PANEL DAFTAR TRANSAKSI (HERO KERANJANG BELANJAAN)
        frame_cart_main = tk.Frame(cart_promo_paned, bg=BG_SURFACE_CARD)
        cart_promo_paned.add(frame_cart_main, minsize=scale_dpi(380), stretch="always")

        cart_title_bar = tk.Frame(frame_cart_main, bg=BG_SURFACE_CARD)
        cart_title_bar.pack(fill="x", pady=(0, 4))
        tk.Label(cart_title_bar, text="🛒 DAFTAR TRANSAKSI (KERANJANG BELANJA)", font=FONT_SUB_SECTION, fg=TEXT_PRIMARY, bg=BG_SURFACE_CARD).pack(side="left")

        cart_box = tk.Frame(frame_cart_main, bg=BG_SURFACE_CARD)
        cart_box.pack(fill="both", expand=True)

        cart_cols = ("no", "barcode", "name", "qty", "unit", "price", "discount", "subtotal")
        self.cart_tree = ttk.Treeview(cart_box, columns=cart_cols, show="headings", selectmode="browse")
        self.cart_tree.heading("no", text="#")
        self.cart_tree.heading("barcode", text="PLU / Barcode")
        self.cart_tree.heading("name", text="Deskripsi Barang")
        self.cart_tree.heading("qty", text="Qty")
        self.cart_tree.heading("unit", text="Satuan")
        self.cart_tree.heading("price", text="Harga Satuan")
        self.cart_tree.heading("discount", text="Diskon")
        self.cart_tree.heading("subtotal", text="Total Nilai")

        # Lebar Kolom Dioptimasi secara DPI agar muat nyaman di resolusi laptop/desktop tanpa memotong Total Nilai
        self.cart_tree.column("no", width=scale_dpi(28), anchor="center")
        self.cart_tree.column("barcode", width=scale_dpi(95), anchor="center")
        self.cart_tree.column("name", width=scale_dpi(180), anchor="w")
        self.cart_tree.column("qty", width=scale_dpi(40), anchor="center")
        self.cart_tree.column("unit", width=scale_dpi(42), anchor="center")
        self.cart_tree.column("price", width=scale_dpi(75), anchor="e")
        self.cart_tree.column("discount", width=scale_dpi(65), anchor="e")
        self.cart_tree.column("subtotal", width=scale_dpi(85), anchor="e")

        scroll_cart = ttk.Scrollbar(cart_box, orient="vertical", command=self.cart_tree.yview)
        scroll_cart_x = ttk.Scrollbar(cart_box, orient="horizontal", command=self.cart_tree.xview)
        self.cart_tree.configure(yscrollcommand=scroll_cart.set, xscrollcommand=scroll_cart_x.set)
        setup_treeview_zebra_striping(self.cart_tree)
        scroll_cart_x.pack(side="bottom", fill="x")
        self.cart_tree.pack(side="left", fill="both", expand=True)
        scroll_cart.pack(side="right", fill="y")

        # Pintasan langsung saat fokus pada tabel keranjang belanja
        self.cart_tree.bind("<plus>", lambda e: self._change_cart_qty(1))
        self.cart_tree.bind("<KP_Add>", lambda e: self._change_cart_qty(1))
        self.cart_tree.bind("<minus>", lambda e: self._change_cart_qty(-1))
        self.cart_tree.bind("<KP_Subtract>", lambda e: self._change_cart_qty(-1))
        self.cart_tree.bind("<Delete>", lambda e: self._remove_selected_cart())

        # ⚡ UI-003: Inline Non-blocking Scan Alert Banner (Merah Halus + Auto Hide)
        self.scan_alert_banner = tk.Frame(scan_box, bg=BG_ERROR, padx=8, pady=4, relief="solid", bd=1, highlightbackground=COLOR_RED)
        self.lbl_scan_alert = tk.Label(self.scan_alert_banner, text="", font=FONT_LABEL, fg=COLOR_RED, bg=BG_ERROR)
        self.lbl_scan_alert.pack(side="left", fill="x", expand=True)
        self.btn_close_alert = tk.Button(self.scan_alert_banner, text="✕", font=(FONT_NAME, 8, "bold"), bg=BG_ERROR, fg=COLOR_RED, relief="flat", bd=0, cursor="hand2", command=self._hide_scan_alert)
        self.btn_close_alert.pack(side="right")

        # ⚡ UI-003: Inline Undo Removal Banner (Kuning Amber + Tombol Batalkan)
        self.undo_banner = tk.Frame(scan_box, bg=BG_WARNING, padx=8, pady=4, relief="solid", bd=1, highlightbackground=COLOR_YELLOW_HOVER)
        self.lbl_undo_text = tk.Label(self.undo_banner, text="", font=FONT_LABEL, fg=COLOR_YELLOW_HOVER, bg=BG_WARNING)
        self.lbl_undo_text.pack(side="left")
        self.btn_undo_action = tk.Button(
            self.undo_banner, text="↩️ Batalkan [Ctrl+Z]", font=FONT_LABEL,
            bg=BG_WARNING, fg=COLOR_YELLOW_HOVER, activebackground=BORDER_WARNING_LIGHT, relief="flat", bd=0, cursor="hand2",
            command=self._undo_remove_cart
        )
        self.btn_undo_action.pack(side="left", padx=8)
        self.btn_close_undo = tk.Button(self.undo_banner, text="✕", font=(FONT_NAME, 8, "bold"), bg=BG_WARNING, fg=COLOR_YELLOW_HOVER, relief="flat", bd=0, cursor="hand2", command=self._hide_undo_banner)
        self.btn_close_undo.pack(side="right")

        self.last_removed_cart_item = None
        self._alert_timer = None
        self._undo_timer = None

        self.row_input = tk.Frame(scan_box, bg=BG_INPUT_MUTED)
        self.row_input.pack(fill="x", padx=8, pady=(8, 4))
        row_input = self.row_input

        tk.Label(row_input, text="Barang [F2]:", font=FONT_EMPHASIS, fg=COLOR_CYAN, bg=BG_INPUT_MUTED).pack(side="left")
        self.ent_scan = ctk.CTkEntry(
            row_input, placeholder_text="Scan barcode di sini atau ketik nama/PLU barang lalu tekan ENTER...",
            font=FONT_SECTION, fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY,
            placeholder_text_color=TEXT_PLACEHOLDER, border_color=BORDER_DEFAULT, corner_radius=6, height=scale_dpi(40)
        )
        self.ent_scan.pack(side="left", fill="x", expand=True, padx=(6, 8))
        self.ent_scan.bind("<Return>", lambda e: self._on_enter_pressed())
        self.ent_scan.bind("<KeyRelease>", self._on_scan_keyrelease)
        attach_focus_lifecycle(self.ent_scan)

        # Alias for backward compatibility
        self.ent_search = self.ent_scan

        tk.Label(row_input, text="Qty:", font=FONT_EMPHASIS, fg=TEXT_SECONDARY, bg=BG_INPUT_MUTED).pack(side="left")
        self.ent_qty = ctk.CTkEntry(
            row_input, font=FONT_SECTION, width=55, height=scale_dpi(40),
            fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, border_color=BORDER_DEFAULT, corner_radius=6
        )
        self.ent_qty.pack(side="left", padx=(4, 8))
        self.ent_qty.insert(0, "1")
        attach_focus_lifecycle(self.ent_qty)

        btn_add = create_btn_primary(row_input, text="➕ Tambah", command=self._on_enter_pressed, size="md")
        btn_add.pack(side="left")

        # Row 2: Action Buttons (F1 Cari Produk Luas [Modal], F3 Pending, Del Hapus, +, -)
        row_actions = tk.Frame(scan_box, bg=BG_INPUT_MUTED)
        row_actions.pack(fill="x", padx=8, pady=(0, 6))

        # Tombol F1 kini membuka Modal Dialog Baru yang Luas & Lebar (Sesuai Permintaan Pengguna)
        btn_f1 = create_btn_primary(row_actions, text="🔍 [F1] Cari Produk", size="sm", command=self.open_product_search_modal)
        btn_f1.pack(side="left", padx=2, ipady=scale_dpi(2))

        # ⚡ UI-001: Tombol Akses Retur Penjualan Konsumen [F6]
        btn_retur = create_btn_warning(row_actions, text="↩️ [F6] Retur", size="sm", command=self.open_sales_return_modal)
        btn_retur.pack(side="left", padx=2, ipady=scale_dpi(2))

        btn_plus = create_btn_outline(row_actions, text="➕ Qty (+)", size="sm", command=lambda: self._change_cart_qty(1))
        btn_plus.pack(side="left", padx=2, ipady=scale_dpi(2))

        btn_minus = create_btn_outline(row_actions, text="➖ Qty (-)", size="sm", command=lambda: self._change_cart_qty(-1))
        btn_minus.pack(side="left", padx=2, ipady=scale_dpi(2))

        btn_del = create_btn_danger(row_actions, text="🗑️ Hapus [Del]", size="sm", command=self._remove_selected_cart)
        btn_del.pack(side="left", padx=2, ipady=scale_dpi(2))

        self.btn_pending = create_btn_outline(row_actions, text="📦 [F3] Pending", size="sm", command=self._toggle_pending_sales)
        self.btn_pending.pack(side="left", padx=2, ipady=scale_dpi(2))

        btn_clr = create_btn_outline(row_actions, text="[F5] Kosongkan", size="sm", command=self._clear_cart)
        btn_clr.pack(side="left", padx=2, ipady=scale_dpi(2))

        self.lbl_catalog_status = tk.Label(row_actions, text="Siap scan barcode...", font=FONT_SMALL, fg=TEXT_MUTED, bg=BG_INPUT_MUTED)
        self.lbl_catalog_status.pack(side="right", padx=6)

        # Background Treeview Widget untuk kompatibilitas unit test dan caching background
        self._hidden_container = tk.Frame(self)
        cat_cols = ("barcode", "name", "price", "stock")
        self.catalog_tree = ttk.Treeview(self._hidden_container, columns=cat_cols, show="headings", selectmode="browse")

        # =========================================================================
        # --- RIGHT PANEL: IDENTITAS TRANSAKSI & MODAL ALAT PEMBAYARAN ---
        # =========================================================================
        right_frame = ctk.CTkFrame(paned, fg_color=BG_SURFACE_CARD, corner_radius=10, border_width=1, border_color=BORDER_DEFAULT)
        paned.add(right_frame, minsize=scale_dpi(380), width=scale_dpi(430), stretch="never")

        # 5. TOMBOL EKSEKUSI BAYAR & BATAL - DIPACK PERTAMA DI DASAR PANEL KANAN AGAR SELALU TERLIHAT
        pay_action_box = tk.Frame(right_frame, bg=BG_SURFACE_CARD)
        pay_action_box.pack(side="bottom", fill="x", padx=10, pady=(4, 6))

        self.btn_execute_pay = create_btn_success(
            pay_action_box, text="[F12 / ENTER] PROSES BAYAR & CETAK STRUK",
            command=self._do_execute_checkout, size="lg"
        )
        self.btn_execute_pay.pack(fill="x", pady=(0, 4), ipady=scale_dpi(6))

        btn_cancel_trx = create_btn_outline(
            pay_action_box, text="[ESC] BATAL / RESET", command=self._clear_cart, size="md"
        )
        btn_cancel_trx.pack(fill="x", ipady=scale_dpi(3))

        # KONTEN DETAIL FINANSIAL & SETTLEMENT DI ATAS TOMBOL BAYAR
        right_scroll_container = tk.Frame(right_frame, bg=BG_SURFACE_CARD)
        right_scroll_container.pack(side="top", fill="both", expand=True, padx=10, pady=(4, 2))

        # 1. IDENTITAS PELANGGAN [F9]
        card_cust = ctk.CTkFrame(right_scroll_container, fg_color=BG_INPUT_MUTED, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        card_cust.pack(fill="x", pady=(0, 4))

        c_head = tk.Frame(card_cust, bg=BG_INPUT_MUTED)
        c_head.pack(fill="x", padx=8, pady=(4, 1))
        tk.Label(c_head, text="👤 IDENTITAS PELANGGAN [F9]", font=FONT_EMPHASIS, fg=COLOR_CYAN, bg=BG_INPUT_MUTED).pack(side="left")
        self.lbl_cust_badge = tk.Label(c_head, text="Pelanggan Umum", font=(FONT_NAME, 9), fg=TEXT_MUTED, bg=BG_INPUT_MUTED)
        self.lbl_cust_badge.pack(side="right")

        c_input_row = tk.Frame(card_cust, bg=BG_INPUT_MUTED)
        c_input_row.pack(fill="x", padx=8, pady=(1, 4))
        self.ent_customer = ctk.CTkEntry(
            c_input_row, placeholder_text="No. HP / Kode Member / Umum...", font=(FONT_NAME, 10),
            fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, placeholder_text_color=TEXT_PLACEHOLDER,
            border_color=BORDER_DEFAULT, corner_radius=6, height=scale_dpi(36)
        )
        self.ent_customer.pack(side="left", fill="x", expand=True, padx=(0, 6))
        self.ent_customer.insert(0, "Umum")
        self.ent_customer.bind("<KeyRelease>", lambda e: self._on_customer_change())
        attach_focus_lifecycle(self.ent_customer)

        btn_pick_cust = create_btn_secondary(c_input_row, text="🔍 Pilih", command=self._show_customer_picker, size="md")
        btn_pick_cust.pack(side="right")

        # 2. PILIH ALAT BAYAR (TUNAI, QRIS, DEBIT, TRANSFER)
        card_method = ctk.CTkFrame(right_scroll_container, fg_color=BG_INPUT_MUTED, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        card_method.pack(fill="x", pady=(0, 4))

        m_head = tk.Frame(card_method, bg=BG_INPUT_MUTED)
        m_head.pack(fill="x", padx=8, pady=(4, 2))
        tk.Label(m_head, text="💳 PILIH JENIS ALAT BAYAR", font=FONT_EMPHASIS, fg=COLOR_CYAN, bg=BG_INPUT_MUTED).pack(side="left")

        btn_grid = tk.Frame(card_method, bg=BG_INPUT_MUTED)
        btn_grid.pack(fill="x", padx=6, pady=(0, 6))

        self.btn_pay_methods = {}
        methods = [
            ("CASH", "💵 TUNAI [F4]"),
            ("QRIS", "📱 QRIS [F8]"),
            ("DEBIT", "💳 KARTU [F7]"),
            ("CREDIT", "🤝 KREDIT [Alt+K]")
        ]
        for idx, (m_code, m_lbl) in enumerate(methods):
            col = idx % 2
            rw = idx // 2
            b = ctk.CTkButton(
                btn_grid, text=m_lbl, font=(FONT_NAME, 11, "bold"), height=scale_dpi(44),
                fg_color=BG_SURFACE if m_code == "CASH" else BG_INPUT_FIELD,
                text_color=TEXT_PRIMARY, border_color=COLOR_CYAN if m_code == "CASH" else BORDER_DEFAULT,
                border_width=2 if m_code == "CASH" else 1, corner_radius=6,
                command=lambda m=m_code: self.set_payment_method(m)
            )
            b.grid(row=rw, column=col, sticky="ew", padx=3, pady=3)
            btn_grid.columnconfigure(col, weight=1)
            self.btn_pay_methods[m_code] = b

        # 3. RINCIAN FINANSIAL & TOTAL TAGIHAN
        card_totals = ctk.CTkFrame(right_scroll_container, fg_color=BG_INPUT_FIELD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        card_totals.pack(fill="x", pady=(0, 4))

        t_head = tk.Frame(card_totals, bg=BG_INPUT_FIELD)
        t_head.pack(fill="x", padx=10, pady=(4, 1))
        tk.Label(t_head, text="\U0001f4ca RINCIAN TAGIHAN", font=(FONT_NAME, 9, "bold"), fg=TEXT_MUTED, bg=BG_INPUT_FIELD).pack(side="left")

        r_sub = tk.Frame(card_totals, bg=BG_INPUT_FIELD)
        r_sub.pack(fill="x", padx=10, pady=1)
        tk.Label(r_sub, text="Subtotal Belanja:", font=(FONT_NAME, 10), fg=TEXT_SECONDARY, bg=BG_INPUT_FIELD).pack(side="left")
        self.lbl_subtotal = tk.Label(r_sub, text="Rp 0", font=FONT_LABEL, fg=TEXT_PRIMARY, bg=BG_INPUT_FIELD)
        self.lbl_subtotal.pack(side="right")

        r_disc = tk.Frame(card_totals, bg=BG_INPUT_FIELD)
        r_disc.pack(fill="x", padx=10, pady=1)
        tk.Label(r_disc, text="Potongan Diskon:", font=(FONT_NAME, 10), fg=TEXT_SECONDARY, bg=BG_INPUT_FIELD).pack(side="left")
        self.lbl_discount = tk.Label(r_disc, text="-Rp 0", font=FONT_LABEL, fg=COLOR_RED, bg=BG_INPUT_FIELD)
        self.lbl_discount.pack(side="right")

        sep = tk.Frame(card_totals, height=1, bg=BORDER_DEFAULT)
        sep.pack(fill="x", padx=10, pady=2)

        # Banner TOTAL TAGIHAN: teal bg + Consolas 22pt bold — kontras 6.5:1 di atas #0f766e
        banner_total = tk.Frame(card_totals, bg=COLOR_PRIMARY)
        banner_total.pack(fill="x", padx=0, pady=(2, 0))
        tk.Label(banner_total, text="TOTAL TAGIHAN", font=(FONT_NAME, 9, "bold"), fg="#ccfbf1", bg=COLOR_PRIMARY).pack(side="left", padx=10, pady=(4, 2))
        self.lbl_grand_total = tk.Label(banner_total, text="Rp 0", font=FONT_LARGE_TOTAL, fg="#ffffff", bg=COLOR_PRIMARY)
        self.lbl_grand_total.pack(side="right", padx=10, pady=4)

        # 4. FORM PEMBAYARAN TERPADU (IN-PLACE SETTLEMENT)
        card_settle = ctk.CTkFrame(right_scroll_container, fg_color=BG_INPUT_MUTED, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        card_settle.pack(fill="x", pady=(0, 4))

        s_head = tk.Frame(card_settle, bg=BG_INPUT_MUTED)
        s_head.pack(fill="x", padx=8, pady=(4, 2))
        self.lbl_settle_title = tk.Label(s_head, text="💵 PEMBAYARAN TUNAI", font=(FONT_NAME, 11, "bold"), fg=COLOR_CYAN, bg=BG_INPUT_MUTED)
        self.lbl_settle_title.pack(side="left")

        # A. INPUT TUNAI
        self.frame_cash_input = tk.Frame(card_settle, bg=BG_INPUT_MUTED)
        self.frame_cash_input.pack(fill="x", padx=8, pady=(0, 4))

        tk.Label(self.frame_cash_input, text="Uang Diterima (Rp):", font=(FONT_NAME, 10, "bold"), fg=TEXT_SECONDARY, bg=BG_INPUT_MUTED).pack(anchor="w")
        self.ent_cash_paid = ctk.CTkEntry(
            self.frame_cash_input, placeholder_text="0", font=(FONT_NAME, 15, "bold"),
            fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, border_color=BORDER_DEFAULT, corner_radius=6, height=scale_dpi(40)
        )
        self.ent_cash_paid.pack(fill="x", pady=(1, 5))
        self.ent_cash_paid.bind("<KeyRelease>", lambda e: self._on_cash_paid_change())
        self.ent_cash_paid.bind("<Return>", lambda e: self._do_execute_checkout())
        attach_focus_lifecycle(self.ent_cash_paid)

        quick_row = tk.Frame(self.frame_cash_input, bg=BG_INPUT_MUTED)
        quick_row.pack(fill="x", pady=(0, 5))
        for text_lbl, val_type in [("Uang PAS", "EXACT"), ("50rb", 50000), ("100rb", 100000), ("200rb", 200000)]:
            btn_q = ctk.CTkButton(
                quick_row, text=text_lbl, font=(FONT_NAME, 11, "bold"), height=scale_dpi(42),
                fg_color=BG_SURFACE, text_color=TEXT_PRIMARY, border_color=BORDER_DEFAULT, border_width=1, corner_radius=6,
                command=lambda v=val_type: self._apply_quick_cash(v)
            )
            btn_q.pack(side="left", expand=True, fill="x", padx=2)

        # B. INPUT NON-TUNAI
        self.frame_noncash_input = tk.Frame(card_settle, bg=BG_INPUT_MUTED)

        self.lbl_noncash_info = tk.Label(self.frame_noncash_input, text="Tagihan pas lunas", font=FONT_SMALL, fg=COLOR_CYAN, bg=BG_INPUT_MUTED)
        self.lbl_noncash_info.pack(anchor="w", pady=(0, 2))

        tk.Label(self.frame_noncash_input, text="Mesin EDC / Bank / Ref:", font=FONT_SMALL, fg=TEXT_SECONDARY, bg=BG_INPUT_MUTED).pack(anchor="w")
        self.ent_ref_code = ctk.CTkEntry(
            self.frame_noncash_input, placeholder_text="Kode Approval / Ref / No. Kartu...", font=(FONT_NAME, 10),
            fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, border_color=BORDER_DEFAULT, corner_radius=6, height=30
        )
        self.ent_ref_code.pack(fill="x", pady=(1, 4))
        attach_focus_lifecycle(self.ent_ref_code)

        # C. KEMBALIAN — banner hijau BG_SUCCESS, font Consolas 22pt, teks #166534
        #    Dibedakan secara visual dari banner TOTAL TAGIHAN (teal) agar kasir tidak salah baca
        self._box_change_bg = BG_SUCCESS  # disimpan agar bisa di-reset ke merah saat kurang
        box_change = tk.Frame(card_settle, bg=BG_SUCCESS, bd=1, relief="solid", cursor="hand2")
        box_change.pack(fill="x", padx=8, pady=(0, 5))
        self._box_change = box_change

        r_chg = tk.Frame(box_change, bg=BG_SUCCESS)
        r_chg.pack(fill="x", padx=8, pady=6)
        self._lbl_kemb_title = tk.Label(
            r_chg, text="KEMBALIAN", font=(FONT_NAME, 9, "bold"),
            fg=TEXT_SUCCESS, bg=BG_SUCCESS, cursor="hand2"
        )
        self._lbl_kemb_title.pack(side="left")
        self.lbl_change = tk.Label(
            r_chg, text="Rp 0", font=FONT_LARGE_TOTAL,
            fg=TEXT_SUCCESS, bg=BG_SUCCESS, cursor="hand2"
        )
        self.lbl_change.pack(side="right")

        box_change.bind("<Button-1>", lambda e: self.show_change_modal())
        r_chg.bind("<Button-1>", lambda e: self.show_change_modal())
        self._lbl_kemb_title.bind("<Button-1>", lambda e: self.show_change_modal())
        self.lbl_change.bind("<Button-1>", lambda e: self.show_change_modal())

    def _apply_pos_bindtag(self, widget=None):
        """Menyisipkan tag bindframe lokal POS ke seluruh child widget agar event keyboard lokal tertangkap."""
        if widget is None:
            widget = self
        pos_tag = str(self)
        try:
            current_tags = list(widget.bindtags())
            if pos_tag not in current_tags:
                current_tags.insert(1, pos_tag)
                widget.bindtags(tuple(current_tags))
        except Exception:
            pass
        for child in widget.winfo_children():
            self._apply_pos_bindtag(child)

    def _bind_pos_shortcuts(self):
        """Keyboard bindings lokal berlingkup POS view (pengikatan lokal, bukan global)."""
        self._apply_pos_bindtag(self)

        def _wrap(handler):
            def _fn(e):
                try:
                    handler(e) if callable(handler) else handler()
                except Exception:
                    pass
                return "break"
            return _fn

        self.bind("<F1>", _wrap(lambda e: self.open_product_search_modal()))
        self.bind("<F2>", _wrap(lambda e: self.focus_scanner()))
        self.bind("<F3>", _wrap(lambda e: self._toggle_pending_sales()))
        self.bind("<F4>", _wrap(lambda e: self.set_payment_method("CASH")))
        self.bind("<F5>", _wrap(lambda e: self._clear_cart()))
        self.bind("<F6>", _wrap(lambda e: self.open_sales_return_modal()))
        self.bind("<F7>", _wrap(lambda e: self.set_payment_method("DEBIT")))
        self.bind("<F8>", _wrap(lambda e: self.set_payment_method("QRIS")))
        self.bind("<F9>", _wrap(lambda e: self.ent_customer.focus_set()))
        self.bind("<F10>", _wrap(lambda e: self.reprint_last_receipt()))
        self.bind("<F12>", _wrap(lambda e: self._do_execute_checkout()))
        self.bind("<Delete>", _wrap(lambda e: self._remove_selected_cart()))
        self.bind("<Control-plus>", _wrap(lambda e: self._change_cart_qty(1)))
        self.bind("<Control-equal>", _wrap(lambda e: self._change_cart_qty(1)))
        self.bind("<Control-KP_Add>", _wrap(lambda e: self._change_cart_qty(1)))
        self.bind("<Control-minus>", _wrap(lambda e: self._change_cart_qty(-1)))
        self.bind("<Control-KP_Subtract>", _wrap(lambda e: self._change_cart_qty(-1)))
        self.bind("<Alt-t>", _wrap(lambda e: self.set_payment_method("TRANSFER")))
        self.bind("<Alt-T>", _wrap(lambda e: self.set_payment_method("TRANSFER")))
        self.bind("<Alt-k>", _wrap(lambda e: self.set_payment_method("CREDIT")))
        self.bind("<Alt-K>", _wrap(lambda e: self.set_payment_method("CREDIT")))
        self.bind("<Control-z>", _wrap(lambda e: self._undo_remove_cart()))
        self.bind("<Control-Z>", _wrap(lambda e: self._undo_remove_cart()))
        self.bind("<Escape>", _wrap(lambda e: self._clear_cart()))

    def show_scan_alert(self, message, is_error=True):
        """⚡ UI-003: Menampilkan banner notifikasi pemindaian barcode non-intrusif."""
        bg_col = BG_ERROR if is_error else BG_SUCCESS
        fg_col = COLOR_RED if is_error else COLOR_GREEN
        self.scan_alert_banner.configure(bg=bg_col, highlightbackground=fg_col)
        self.lbl_scan_alert.configure(text=message, bg=bg_col, fg=fg_col)
        self.btn_close_alert.configure(bg=bg_col, fg=fg_col)
        self.scan_alert_banner.pack(fill="x", padx=8, pady=(4, 0), before=self.row_input)
        if is_error:
            self.bell()
        if hasattr(self, "_alert_timer") and self._alert_timer:
            try:
                self.after_cancel(self._alert_timer)
            except Exception:
                pass
        self._alert_timer = self.after(3500, self._hide_scan_alert)

    def _hide_scan_alert(self):
        if hasattr(self, "scan_alert_banner") and self.scan_alert_banner.winfo_ismapped():
            self.scan_alert_banner.pack_forget()

    def show_undo_cart_banner(self, item_name):
        """⚡ UI-003: Menampilkan banner pemulihan item yang baru dihapus dari keranjang."""
        self.undo_banner.configure(bg=BG_WARNING, highlightbackground=COLOR_YELLOW_HOVER)
        self.lbl_undo_text.configure(text=f"🗑️ '{item_name}' dihapus dari keranjang.", bg=BG_WARNING, fg=COLOR_YELLOW_HOVER)
        self.btn_undo_action.configure(bg=BG_WARNING, fg=COLOR_YELLOW_HOVER, activebackground=BORDER_WARNING_LIGHT)
        self.undo_banner.pack(fill="x", padx=8, pady=(4, 0), before=self.row_input)
        if hasattr(self, "_undo_timer") and self._undo_timer:
            try:
                self.after_cancel(self._undo_timer)
            except Exception:
                pass
        self._undo_timer = self.after(5000, self._hide_undo_banner)

    def _undo_remove_cart(self):
        """⚡ UI-003: Membatalkan penghapusan item keranjang belanja."""
        if hasattr(self, "last_removed_cart_item") and self.last_removed_cart_item:
            idx, item = self.last_removed_cart_item
            insert_pos = min(idx, len(self.cart))
            self.cart.insert(insert_pos, item)
            self.last_removed_cart_item = None
            self._hide_undo_banner()
            self._recalculate_promos()
            self.render_cart()
            self.lbl_catalog_status.configure(text=f"✓ Dibatalkan: '{item.get('name', '')}' dipulihkan ke keranjang.")
            self.focus_scanner()

    def _hide_undo_banner(self):
        if hasattr(self, "undo_banner") and self.undo_banner.winfo_ismapped():
            self.undo_banner.pack_forget()

    def open_sales_return_modal(self):
        """⚡ UI-001: Membuka dialog modal resmi Retur Penjualan Kasir."""
        from desktop.views.pos_sales_return_modal import POSSalesReturnModal
        dlg = POSSalesReturnModal(self.winfo_toplevel(), main_app=self.main_app, on_completed=self.focus_scanner)

    def reprint_last_receipt(self):
        """Mencetak ulang struk transaksi terakhir secara langsung ke printer thermal."""
        if not getattr(self, "last_receipt_text", None):
            messagebox.showinfo("Cetak Ulang", "Belum ada transaksi terakhir untuk dicetak ulang.", parent=self)
            return
        try:
            from desktop.thermal_printer import print_receipt_silent
            print_receipt_silent(
                self.last_receipt_text,
                printer_name=client_config.get("printer_name"),
                transaction_no=getattr(self, "last_transaction_no", None)
            )
            if hasattr(self, "lbl_catalog_status"):
                self.lbl_catalog_status.configure(text="✓ Struk terakhir berhasil dicetak ulang ke printer.")
        except Exception as e:
            messagebox.showerror("Gagal Cetak", str(e), parent=self)

    def show_change_modal(self):
        """Membuka Modal Baru Kembalian (Font Besar dan Tebal Hitam)."""
        val_str = self.ent_cash_paid.get().strip().replace(".", "").replace(",", "")
        try:
            paid = float(val_str) if val_str else 0.0
        except ValueError:
            paid = 0.0

        grand_total = self._get_grand_total()
        change = max(0.0, paid - grand_total)
        ChangeReturnModal(
            self,
            change_amount=change,
            grand_total=grand_total,
            cash_paid=paid,
            on_close=self.focus_scanner
        )

    def open_product_search_modal(self, initial_query=""):
        """Membuka Modal Dialog Baru yang Luas & Lebar untuk Pencarian Produk [F1]."""
        ProductSearchModal(self, initial_query=initial_query)

    def _toggle_catalog_drawer(self):
        """Routing pemanggilan pencarian katalog ke modal dialog baru."""
        self.open_product_search_modal()

    # --- UNIFIED SCANNER & SEARCH LOGIC ---
    def focus_scanner(self):
        try:
            if is_widget_alive(self) and hasattr(self, "ent_scan"):
                self._apply_pos_bindtag(self)
                self.ent_scan.focus_set()
                self.ent_scan.select_range(0, "end")
        except Exception:
            pass

    def _reset_search(self):
        self.ent_scan.delete(0, "end")
        self.load_catalog(query="")
        self.focus_scanner()

    def _on_scan_keyrelease(self, event=None):
        if event and event.keysym in ("Return", "Up", "Down", "Left", "Right", "Escape", "Tab", "Shift_L", "Shift_R", "Control_L", "Control_R"):
            return

        if getattr(self, "_search_timer", None):
            try:
                self.after_cancel(self._search_timer)
            except Exception:
                pass
            self._search_timer = None

        q = self.ent_scan.get().strip()
        if not q:
            self._search_timer = self.after(250, lambda: self.load_catalog(query=""))
        elif len(q) >= 2:
            self._search_timer = self.after(300, lambda: self.load_catalog(query=q))

    def _on_enter_pressed(self, event=None):
        val = self.ent_scan.get().strip()
        if not val:
            # Jika scan kosong dan ada keranjang, fokus ke pembayaran
            if self.cart:
                if self.selected_payment_method == "CASH":
                    self.ent_cash_paid.focus_set()
                    self.ent_cash_paid.select_range(0, "end")
                else:
                    self._do_execute_checkout()
            return

        store_id = client_config.get("store_id", 1)
        qty_val = 1
        try:
            raw_q = self.ent_qty.get().strip()
            qty_val = int(raw_q) if int(raw_q) > 0 else 1
        except Exception:
            qty_val = 1

        # 1. Coba scan barcode / SKU / kode produk eksak di background thread
        self.lbl_catalog_status.configure(text=f"Memindai barcode '{val}'...")

        def _task():
            return api_client.scan_product(val, store_id)

        def _on_done(item):
            if not is_widget_alive(self):
                return
            if item and item.get("id"):
                added = self.add_to_cart(item, qty=qty_val)
                self.ent_scan.delete(0, "end")
                self.ent_qty.delete(0, "end")
                self.ent_qty.insert(0, "1")
                if added is not False:
                    self._hide_scan_alert()
                    self.lbl_catalog_status.configure(text=f"✓ Ditambahkan ({qty_val}x): {item.get('name', '')[:25]}")
                self.focus_scanner()
            else:
                self._handle_scan_not_found(val)

        def _on_err(err):
            if not is_widget_alive(self):
                return
            status_code = getattr(err, "status_code", None)
            err_text = str(err).lower()
            is_conn_error = (
                status_code in (502, 503, 504)
                or "timeout" in err_text
                or "koneksi" in err_text
                or "tidak dapat terhubung" in err_text
                or "connection refused" in err_text
                or "connectionerror" in err_text
                or "nameresolutionerror" in err_text
                or "getaddrinfo" in err_text
            )

            if is_conn_error:
                # Error Jaringan / Server: JANGAN hapus input, beri tahu kasir bahwa server tidak terjangkau
                self.show_scan_alert(
                    f"⚠️ Server tidak terjangkau (koneksi terputus/timeout). Barcode '{val}' belum dapat diproses!",
                    is_error=True
                )
                self.lbl_catalog_status.configure(text=f"⚠️ Server tidak terjangkau saat scan '{val}'")
                self.focus_scanner()
                return

            is_not_found = (
                status_code == 404
                or "not found" in err_text
                or "tidak ditemukan" in err_text
                or "tidak terdaftar" in err_text
            )
            if is_not_found:
                # Produk memang tidak ditemukan di database toko
                self._handle_scan_not_found(val)
            else:
                # Error server lainnya
                self.show_scan_alert(f"⚠️ Gagal memproses barcode '{val}': {err}", is_error=True)
                self.lbl_catalog_status.configure(text=f"⚠️ Error scan: {err}")
                self.focus_scanner()

        run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)

    def _handle_scan_not_found(self, val):
        clean_num = val.replace(" ", "").replace("-", "")
        if clean_num.isdigit() and len(clean_num) >= 5:
            # Barcode fisik tidak ditemukan: Jangan hapus input, biarkan kasir melihat nomor barcode yang di-scan
            self.show_scan_alert(f"⚠️ Barcode '{val}' TIDAK DITEMUKAN dalam katalog barang toko!", is_error=True)
            self.lbl_catalog_status.configure(text=f"❌ Barcode '{val}' tidak terdaftar")
            self.focus_scanner()
            return

        # Jika bukan barcode fisik angka (misal nama produk 'indomie' / 'aqua'), buka Modal Pencarian Luas [F1]
        self.open_product_search_modal(initial_query=val)

    def _do_scan(self):
        """Routing legacy scanner ke handler terpadu."""
        self._on_enter_pressed()

    def add_to_cart(self, product, qty=1):
        if not self.main_app.active_shift:
            messagebox.showwarning(
                "Shift Belum Dibuka",
                "Kasir harus MEMBUKA SHIFT terlebih dahulu sebelum melakukan transaksi penjualan!",
                parent=self
            )
            self.main_app.switch_to_tab("shift")
            return False

        add_q = int(qty) if int(qty) > 0 else 1
        unit_str = product.get("unit") or "PCS"
        prod_name = product.get("name", "Barang")

        # Evaluasi batas stok barang di toko
        available_stock = None
        for k in ("total_stock_qty", "total_stock", "stock_qty", "display_stock_qty"):
            if k in product and product[k] is not None:
                try:
                    available_stock = float(product[k])
                    break
                except (ValueError, TypeError):
                    pass

        existing = next((i for i in self.cart if i["product_id"] == product["id"]), None)

        if available_stock is not None:
            if available_stock <= 0:
                self.show_scan_alert(
                    f"⚠️ Stok '{prod_name}' HABIS (0 {unit_str})! Tidak dapat dimasukkan ke keranjang.",
                    is_error=True
                )
                if hasattr(self, "lbl_catalog_status"):
                    self.lbl_catalog_status.configure(text=f"❌ Stok '{prod_name[:20]}' HABIS (0 {unit_str})")
                return False

            current_qty = existing["qty"] if existing else 0
            if (current_qty + add_q) > available_stock:
                if current_qty >= available_stock:
                    self.show_scan_alert(
                        f"⚠️ Stok '{prod_name}' tidak cukup! Maksimal tersedia: {int(available_stock)} {unit_str}, di keranjang sudah: {current_qty} {unit_str}.",
                        is_error=True
                    )
                else:
                    self.show_scan_alert(
                        f"⚠️ Stok '{prod_name}' tidak mencukupi! Tersedia: {int(available_stock)} {unit_str}, diminta total: {current_qty + add_q} {unit_str}.",
                        is_error=True
                    )
                if hasattr(self, "lbl_catalog_status"):
                    self.lbl_catalog_status.configure(text=f"⚠️ Stok terbatas: {int(available_stock)} {unit_str}")
                return False

        if existing:
            existing["qty"] += add_q
            if available_stock is not None:
                existing["available_stock"] = available_stock
        else:
            self.cart.append({
                "product_id": product["id"],
                "barcode": product.get("barcode") or product.get("code") or "-",
                "name": prod_name,
                "unit": unit_str,
                "sell_price": float(product["sell_price"]),
                "rack_shelf_id": product.get("rack_shelf_id"),
                "qty": add_q,
                "available_stock": available_stock,
                "discount_amount": 0.0
            })

        self._recalculate_promos()
        self.render_cart()
        return True

    def _change_cart_qty(self, delta):
        selected = self.cart_tree.selection()
        if not selected:
            return
        idx = int(self.cart_tree.item(selected[0])["values"][0]) - 1
        if 0 <= idx < len(self.cart):
            current_item = self.cart[idx]
            if delta > 0:
                avail = current_item.get("available_stock")
                if avail is not None and (current_item["qty"] + delta) > avail:
                    self.show_scan_alert(
                        f"⚠️ Stok tidak mencukupi untuk '{current_item['name']}'! Maksimal tersedia: {int(avail)} {current_item.get('unit', 'PCS')}.",
                        is_error=True
                    )
                    return
            current_item["qty"] += delta
            if current_item["qty"] <= 0:
                self.cart.pop(idx)
            self._recalculate_promos()
            self.render_cart()

    def _remove_selected_cart(self):
        selected = self.cart_tree.selection()
        if not selected:
            return
        idx = int(self.cart_tree.item(selected[0])["values"][0]) - 1
        if 0 <= idx < len(self.cart):
            # ⚡ UI-003: Proteksi & Fitur Undo Penghapusan Keranjang
            removed_item = self.cart.pop(idx)
            self.last_removed_cart_item = (idx, removed_item)
            self._recalculate_promos()
            self.render_cart()
            item_name = removed_item.get("name", "Barang")
            self.show_undo_cart_banner(item_name)

    def _clear_cart(self):
        if self.cart:
            if messagebox.askyesno("Kosongkan Keranjang", "Hapus seluruh barang dari keranjang belanja?", parent=self):
                self.cart.clear()
                self._recalculate_promos()
                self.render_cart()
                self.ent_cash_paid.delete(0, "end")
                self.lbl_change.configure(text="Rp 0", fg=COLOR_GREEN)
                self.focus_scanner()
        else:
            self.ent_cash_paid.delete(0, "end")
            self.lbl_change.configure(text="Rp 0", fg=COLOR_GREEN)
            self.ent_customer.delete(0, "end")
            self.ent_customer.insert(0, "Umum")
            self._on_customer_change()
            self.focus_scanner()

    def _toggle_pending_sales(self):
        """M4: Push cart ke pending (jika ada isi), atau recall pending via dialog pilih."""
        if self.cart:
            self._push_pending()
        elif self.pending_sales:
            if len(self.pending_sales) == 1:
                self._recall_pending(0)
            else:
                self._show_pending_dialog()
        else:
            messagebox.showinfo("Pending Sales", "Keranjang kosong dan tidak ada transaksi antrean pending.", parent=self)

    def _push_pending(self):
        """M4: Simpan cart saat ini ke antrean pending dan tulis ke disk."""
        cust = self.ent_customer.get().strip() or "Umum"
        shift_id = None
        if hasattr(self.main_app, "active_shift") and self.main_app.active_shift:
            shift_id = self.main_app.active_shift.get("id")
        entry = {
            "id": str(uuid.uuid4()),
            "shift_id": shift_id,
            "customer": cust,
            "cart": list(self.cart),
            "saved_at": datetime.now().isoformat()
        }
        self.pending_sales.append(entry)
        self._persist_pending()
        self.cart.clear()
        self.ent_customer.delete(0, "end")
        self.ent_customer.insert(0, "Umum")
        self._recalculate_promos()
        self.render_cart()
        count = len(self.pending_sales)
        self.btn_pending.configure(text=f"📦 Recall Pending ({count})")
        self.lbl_catalog_status.configure(text=f"Transaksi dipending. Antrean tersimpan: {count}")
        self.focus_scanner()

    def _recall_pending(self, idx):
        """M4: Pulihkan pending[idx] ke cart aktif dan hapus dari antrean."""
        if not (0 <= idx < len(self.pending_sales)):
            return
        stashed = self.pending_sales.pop(idx)
        self._persist_pending()
        self.cart = stashed["cart"]
        self.ent_customer.delete(0, "end")
        self.ent_customer.insert(0, stashed.get("customer", "Umum"))
        self._recalculate_promos()
        self.render_cart()
        count = len(self.pending_sales)
        self.btn_pending.configure(text=f"📦 Recall ({count})" if count else "📦 [F3] Pending")
        self.lbl_catalog_status.configure(text="Transaksi dipulihkan dari antrean pending.")
        self.focus_scanner()

    def _show_pending_dialog(self):
        """M4: Dialog pilih salah satu transaksi pending jika ada lebih dari 1."""
        dlg = tk.Toplevel(self)
        dlg.title("Pilih Transaksi Pending")
        modal_w = scale_dpi(460)
        modal_h = scale_dpi(340)
        dlg.geometry(f"{modal_w}x{modal_h}")
        dlg.minsize(modal_w, modal_h)
        dlg.configure(bg=BG_MAIN)
        dlg.transient(self)
        dlg.grab_set()
        center_window(dlg, modal_w, modal_h, parent=self)

        tk.Label(dlg, text="Pilih transaksi pending yang ingin di-recall:",
                 font=FONT_EMPHASIS, fg=TEXT_PRIMARY, bg=BG_MAIN).pack(padx=12, pady=8, anchor="w")

        tree_f = tk.Frame(dlg, bg=BG_MAIN)
        tree_f.pack(fill="both", expand=True, padx=12, pady=4)

        cols = ("no", "pelanggan", "item", "waktu")
        tree = ttk.Treeview(tree_f, columns=cols, show="headings", selectmode="browse")
        tree.heading("no", text="#")
        tree.heading("pelanggan", text="Pelanggan")
        tree.heading("item", text="Item")
        tree.heading("waktu", text="Disimpan")
        tree.column("no", width=scale_dpi(30), anchor="center")
        tree.column("pelanggan", width=scale_dpi(160))
        tree.column("item", width=scale_dpi(60), anchor="center")
        tree.column("waktu", width=scale_dpi(140))

        scr = ttk.Scrollbar(tree_f, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=scr.set)
        tree.pack(side="left", fill="both", expand=True)
        scr.pack(side="right", fill="y")

        for i, p in enumerate(self.pending_sales):
            n_items = sum(it.get("qty", 1) for it in p.get("cart", []))
            saved = p.get("saved_at", "-")
            if saved != "-":
                try:
                    saved = datetime.fromisoformat(saved).strftime("%H:%M:%S")
                except Exception:
                    pass
            tree.insert("", "end", iid=str(i),
                        values=(i + 1, p.get("customer", "Umum"), f"{n_items} item", saved))

        btn_bar = tk.Frame(dlg, bg=BG_MAIN)
        btn_bar.pack(fill="x", padx=12, pady=8)

        def _do_recall():
            sel = tree.selection()
            if not sel:
                messagebox.showwarning("Pilih Transaksi", "Silakan pilih transaksi pending dari daftar.", parent=dlg)
                return
            dlg.destroy()
            self._recall_pending(int(sel[0]))

        create_btn_primary(btn_bar, text="Recall Transaksi Terpilih", command=_do_recall).pack(side="left", padx=4)
        create_btn_secondary(btn_bar, text="Batal", command=dlg.destroy).pack(side="left", padx=4)

        tree.bind("<Double-1>", lambda e: _do_recall())

    # --- CUSTOMER LOOKUP & MEMBERSHIP ---
    def _on_customer_change(self):
        cust_query = self.ent_customer.get().strip()
        self._lookup_customer(cust_query)

    def _lookup_customer(self, query):
        if not query or query.lower() in ("umum", "-", ""):
            self.selected_customer = None
            self.lbl_cust_badge.configure(text="Pelanggan Umum", fg=TEXT_MUTED)
            self._recalculate_promos()
            self.render_cart()
            return

        found = None
        for c in self.customers:
            if query.lower() in c.get("name", "").lower() or query == c.get("phone") or query == c.get("code"):
                found = c
                break

        if found:
            self.selected_customer = found
            tier = found.get("tier", "REGULAR") or "REGULAR"
            disc = float(found.get("discount_percent") or 0.0)
            self.lbl_cust_badge.configure(
                text=f"⭐ {found['name']} ({tier} -{disc:.1f}%)",
                fg=COLOR_CYAN
            )
        else:
            self.selected_customer = None
            self.lbl_cust_badge.configure(text=f"Pelanggan: {query}", fg=TEXT_SECONDARY)

        self._recalculate_promos()
        self.render_cart()

    def _show_customer_picker(self):
        if not self.customers:
            messagebox.showinfo("Member", "Tidak ada data member tersimpan.", parent=self)
            return

        dlg = tk.Toplevel(self)
        dlg.title("Pilih Pelanggan / Member")
        modal_w = scale_dpi(450)
        modal_h = scale_dpi(380)
        dlg.geometry(f"{modal_w}x{modal_h}")
        dlg.minsize(modal_w, modal_h)
        dlg.configure(bg=BG_MAIN)
        dlg.transient(self)
        dlg.grab_set()
        center_window(dlg, modal_w, modal_h, parent=self)

        tk.Label(dlg, text="Daftar Pelanggan / Member Terdaftar:", font=FONT_EMPHASIS, fg=TEXT_PRIMARY, bg=BG_MAIN).pack(padx=12, pady=8, anchor="w")

        tree_f = tk.Frame(dlg, bg=BG_MAIN)
        tree_f.pack(fill="both", expand=True, padx=12, pady=4)

        tree = ttk.Treeview(tree_f, columns=("name", "phone", "tier"), show="headings", selectmode="browse")
        tree.heading("name", text="Nama")
        tree.heading("phone", text="No. HP")
        tree.heading("tier", text="Tier")
        tree.column("name", width=scale_dpi(180))
        tree.column("phone", width=scale_dpi(130))
        tree.column("tier", width=scale_dpi(90), anchor="center")

        scr = ttk.Scrollbar(tree_f, orient="vertical", command=tree.yview)
        scr_x = ttk.Scrollbar(tree_f, orient="horizontal", command=tree.xview)
        tree.configure(yscrollcommand=scr.set, xscrollcommand=scr_x.set)
        scr_x.pack(side="bottom", fill="x")
        tree.pack(side="left", fill="both", expand=True)
        scr.pack(side="right", fill="y")

        for c in self.customers:
            tree.insert("", "end", iid=str(c.get("id")), values=(c.get("name"), c.get("phone", "-"), c.get("tier", "REGULAR")))

        def _select():
            sel = tree.selection()
            if sel:
                cid = int(sel[0])
                c = next((x for x in self.customers if x.get("id") == cid), None)
                if c:
                    self.ent_customer.delete(0, "end")
                    self.ent_customer.insert(0, c.get("phone") or c.get("name"))
                    self._lookup_customer(c.get("phone") or c.get("name"))
            dlg.destroy()

        tree.bind("<Double-1>", lambda e: _select())
        tree.bind("<Return>", lambda e: _select())

        btn_box = tk.Frame(dlg, bg=BG_MAIN)
        btn_box.pack(fill="x", padx=12, pady=10)
        create_btn_primary(btn_box, text="Pilih Member", command=_select).pack(side="left", padx=4)
        create_btn_secondary(btn_box, text="Tutup", command=dlg.destroy).pack(side="right", padx=4)

    # --- PAYMENT METHOD & SETTLEMENT LOGIC ---
    def set_payment_method(self, method):
        self.selected_payment_method = method
        for m, btn in self.btn_pay_methods.items():
            if m == method:
                btn.configure(border_color=COLOR_CYAN, border_width=2, fg_color=BG_SURFACE)
            else:
                btn.configure(border_color=BORDER_DEFAULT, border_width=1, fg_color=BG_INPUT_FIELD)

        if method == "CASH":
            self.lbl_settle_title.configure(text="💵 PEMBAYARAN TUNAI")
            self.frame_cash_input.pack(fill="x", padx=10, pady=(0, 6))
            self.frame_noncash_input.pack_forget()
            self.ent_cash_paid.focus_set()
            self._on_cash_paid_change()
        else:
            self.frame_cash_input.pack_forget()
            self.frame_noncash_input.pack(fill="x", padx=10, pady=(0, 6))
            lbl_titles = {
                "QRIS": "📱 PEMBAYARAN QRIS",
                "DEBIT": "💳 PEMBAYARAN KARTU DEBIT (EDC)",
                "CREDIT": "🤝 PEMBAYARAN KREDIT / PIUTANG KONSUMEN",
                "TRANSFER": "🏦 TRANSFER BANK"
            }
            self.lbl_settle_title.configure(text=lbl_titles.get(method, "💳 PEMBAYARAN NON-TUNAI"))
            grand_total = self._get_grand_total()
            if method == "CREDIT":
                cust_name = self.selected_customer.get("name") if self.selected_customer else (self.ent_customer.get().strip() or "Umum")
                terms_d = self.selected_customer.get("payment_terms_days", 14) if self.selected_customer else 14
                self.lbl_noncash_info.configure(text=f"Piutang Member ({cust_name}) - Tagihan: {format_rupiah(grand_total)} (Tempo: {terms_d} Hari)")
                self.lbl_change.configure(text="Rp 0 (TEMPO)", fg=COLOR_CYAN)
            else:
                self.lbl_noncash_info.configure(text=f"Metode: {method} - Tagihan Pas: {format_rupiah(grand_total)}")
                self.lbl_change.configure(text="Rp 0 (LUNAS)", fg=COLOR_GREEN)

    @staticmethod
    def _format_cash_input(raw: str) -> str:
        """
        Mengubah string angka mentah menjadi format ribuan dengan titik sebagai pemisah:
        '500000' -> '500.000'  |  '1000000' -> '1.000.000'
        Karakter non-digit dibuang; string kosong dikembalikan apa adanya.
        """
        digits = "".join(c for c in raw if c.isdigit())
        if not digits:
            return ""
        return f"{int(digits):,}".replace(",", ".")

    def _apply_quick_cash(self, val):
        grand_total = self._get_grand_total()
        if val == "EXACT":
            cash_val = int(grand_total)
        else:
            cash_val = int(val)

        formatted = self._format_cash_input(str(cash_val))
        self.ent_cash_paid.delete(0, "end")
        self.ent_cash_paid.insert(0, formatted)
        self._on_cash_paid_change()

    def _on_cash_paid_change(self):
        if self.selected_payment_method != "CASH":
            return

        # — Auto-format ribuan: strip, format, re-insert tanpa menggerakkan kursor jauh —
        try:
            raw = self.ent_cash_paid.get()
            formatted = self._format_cash_input(raw)
            if formatted != raw:
                try:
                    cursor_pos = self.ent_cash_paid.index("insert")
                except Exception:
                    cursor_pos = len(formatted)
                self.ent_cash_paid.delete(0, "end")
                self.ent_cash_paid.insert(0, formatted)
                # Sesuaikan posisi kursor: pertahankan offset dari kanan
                old_len = len(raw)
                new_len = len(formatted)
                new_pos = max(0, cursor_pos + (new_len - old_len))
                try:
                    self.ent_cash_paid.icursor(new_pos)
                except Exception:
                    pass
        except Exception:
            pass

        val_str = self.ent_cash_paid.get().strip().replace(".", "").replace(",", "")
        try:
            paid = float(val_str) if val_str else 0.0
        except ValueError:
            paid = 0.0

        grand_total = self._get_grand_total()
        change = paid - grand_total
        # Warna & background box kembalian berubah secara semantik:
        # Hijau (BG_SUCCESS / TEXT_SUCCESS) saat cukup, merah (BG_ERROR / TEXT_ERROR) saat kurang
        if paid >= grand_total:
            change_text = format_rupiah(change)
            change_fg = TEXT_SUCCESS
            box_bg = BG_SUCCESS
        else:
            kurang = grand_total - paid
            change_text = f"-{format_rupiah(kurang)} (Kurang)"
            change_fg = TEXT_ERROR
            box_bg = BG_ERROR
        self.lbl_change.configure(text=change_text, fg=change_fg, bg=box_bg)
        if hasattr(self, "_lbl_kemb_title"):
            self._lbl_kemb_title.configure(fg=change_fg, bg=box_bg)
        if hasattr(self, "_box_change"):
            try:
                self._box_change["bg"] = box_bg
                for child in self._box_change.winfo_children():
                    try:
                        child["bg"] = box_bg
                    except Exception:
                        pass
            except Exception:
                pass


    def _get_grand_total(self):
        return sum((i["qty"] * i["sell_price"]) - i["discount_amount"] for i in self.cart)

    def _recalculate_promos(self):
        cust_query = self.ent_customer.get().strip() if hasattr(self, "ent_customer") else "Umum"
        cust_rec = self.selected_customer

        tier_map = {"REGULAR": 0.0, "SILVER": 2.0, "GOLD": 3.5, "PLATINUM": 5.0}
        cust_tier = (cust_rec.get("tier", "REGULAR").upper()) if cust_rec else "REGULAR"
        member_disc_pct = float(cust_rec.get("discount_percent", 0)) if (cust_rec and cust_rec.get("discount_percent")) else tier_map.get(cust_tier, 0.0)

        for item in self.cart:
            pid = item["product_id"]
            qty = item["qty"]
            price = item["sell_price"]
            gross = qty * price

            applicable_promos = []
            for prm in self.active_promotions:
                if not prm.get("is_active", True):
                    continue
                target_t = prm.get("target_tier", "ALL")
                if target_t and target_t != "ALL" and target_t.upper() != cust_tier:
                    continue

                is_prod_match = (prm.get("product_id") == pid)
                is_cat_match = (prm.get("category_id") is not None and prm.get("category_id") == item.get("category_id"))
                min_q = prm.get("min_purchase_qty", 1) or 1

                if (is_prod_match or is_cat_match) and qty >= min_q:
                    p_disc = 0.0
                    ptype = prm.get("promo_type", "DIRECT_DISCOUNT")
                    if prm.get("discount_amount") and float(prm["discount_amount"]) > 0:
                        p_disc = float(prm["discount_amount"]) * qty
                    elif prm.get("discount_percent") and float(prm["discount_percent"]) > 0:
                        p_disc = (float(prm["discount_percent"]) / 100.0) * gross
                    elif ptype == "BUY_X_GET_Y":
                        rew_q = prm.get("reward_qty", 1) or 1
                        mult = qty // min_q
                        p_disc = mult * (rew_q * price)

                    applicable_promos.append((prm, p_disc))

            member_disc = (member_disc_pct / 100.0) * gross if member_disc_pct > 0 else 0.0
            line_disc = 0.0
            promo_tag = ""

            if applicable_promos:
                top_prm, top_disc = max(applicable_promos, key=lambda x: x[1])
                if top_prm.get("is_stackable"):
                    line_disc = top_disc + member_disc
                    promo_tag = f"🏷️ {top_prm.get('name', 'Promo')} + Member"
                else:
                    if top_disc >= member_disc:
                        line_disc = top_disc
                        promo_tag = f"🏷️ {top_prm.get('name', 'Promo')}"
                    else:
                        line_disc = member_disc
                        promo_tag = f"⭐ Member ({cust_tier})"
            elif member_disc > 0:
                line_disc = member_disc
                promo_tag = f"⭐ Member ({cust_tier})"

            item["discount_amount"] = min(line_disc, gross)
            item["promo_tag"] = promo_tag

        # ⚡ Background Server Preview Sync (Canonical pricing parity & live stock check)
        self._schedule_server_preview_sync()

    def _schedule_server_preview_sync(self):
        if getattr(self, "_preview_sync_timer", None):
            try:
                self.after_cancel(self._preview_sync_timer)
            except Exception:
                pass
            self._preview_sync_timer = None

        if self.cart:
            self._preview_sync_timer = self.after(250, self._do_server_preview_sync)

    def _do_server_preview_sync(self):
        self._preview_sync_timer = None
        if not is_widget_alive(self) or not self.cart:
            return

        store_id = client_config.get("store_id", 1)
        cust_name = self.ent_customer.get().strip() if hasattr(self, "ent_customer") else "Umum"
        cust_id = self.selected_customer.get("id") if self.selected_customer else None

        items_payload = [{
            "product_id": i["product_id"],
            "rack_shelf_id": i.get("rack_shelf_id"),
            "qty": i["qty"],
            "sell_price": i["sell_price"],
            "discount_amount": i.get("discount_amount", 0.0)
        } for i in self.cart]

        cart_sig = [(i["product_id"], i["qty"]) for i in self.cart]

        def _fetch():
            return api_client.preview_checkout(
                store_id=store_id,
                items=items_payload,
                customer_name=cust_name,
                customer_id=cust_id
            )

        def _on_done(res):
            if not is_widget_alive(self) or not res:
                return

            current_sig = [(i["product_id"], i["qty"]) for i in self.cart]
            if current_sig != cart_sig:
                return

            server_items = res.get("items", [])
            server_item_map = {it["product_id"]: it for it in server_items}

            has_change = False
            for item in self.cart:
                s_item = server_item_map.get(item["product_id"])
                if s_item:
                    if "available_stock" in s_item:
                        item["available_stock"] = s_item["available_stock"]

                    s_disc = float(s_item.get("discount_amount", 0.0))
                    s_tag = s_item.get("promo_tag", "")
                    if abs(item.get("discount_amount", 0.0) - s_disc) > 0.01 or item.get("promo_tag") != s_tag:
                        item["discount_amount"] = s_disc
                        item["promo_tag"] = s_tag
                        has_change = True

            warnings = res.get("stock_warnings", [])
            self.stock_warnings = warnings
            if warnings and hasattr(self, "lbl_catalog_status"):
                w = warnings[0]
                self.lbl_catalog_status.configure(
                    text=f"⚠️ Stok kurang: {w['product_name'][:20]} tersisa {w['available_stock']} (diminta: {w['requested_qty']})"
                )

            if has_change:
                self.render_cart()

        run_in_background(_fetch, on_done=_on_done, root=self)

    def render_cart(self):
        for row in self.cart_tree.get_children():
            self.cart_tree.delete(row)

        subtotal = 0.0
        total_discount = 0.0

        for i, item in enumerate(self.cart, start=1):
            item_subtotal = (item["qty"] * item["sell_price"]) - item["discount_amount"]
            subtotal += (item["qty"] * item["sell_price"])
            total_discount += item["discount_amount"]

            display_name = item["name"]
            if item.get("promo_tag"):
                display_name = f"{item['name']}  [{item['promo_tag']}]"
            if item.get("available_stock") is not None and item["qty"] > item["available_stock"]:
                display_name = f"⚠️ {display_name} (Stok: {int(item['available_stock'])})"

            self.cart_tree.insert("", "end", values=(
                i,
                item.get("barcode") or item.get("code") or "-",
                display_name,
                item["qty"],
                item.get("unit", "PCS"),
                f"{item['sell_price']:,.0f}".replace(",", "."),
                f"{item['discount_amount']:,.0f}".replace(",", "."),
                f"{item_subtotal:,.0f}".replace(",", ".")
            ), tags=(get_zebra_tag(i - 1),))

        grand_total = max(0.0, subtotal - total_discount)
        self.lbl_subtotal.configure(text=format_rupiah(subtotal))
        self.lbl_discount.configure(text=f"-{format_rupiah(total_discount)}")
        self.lbl_grand_total.configure(text=format_rupiah(grand_total))
        self._on_cash_paid_change()

    def load_catalog(self, query=None, limit=None, update_status=True):
        """Memuat katalog produk secara terbatas (lazy-loading) untuk performa instan."""
        store_id = client_config.get("store_id", 1)
        q = query if query is not None else self.ent_scan.get().strip()
        effective_limit = limit if limit is not None else (50 if q else 25)

        def _fetch():
            return api_client.get_products(store_id=store_id, query=q if q else None, limit=effective_limit, include_forecasting=False)

        def _update_ui(products):
            if not is_widget_alive(self):
                return
            products = products or []
            self.products = products
            self._populate_catalog_tree(products)
            if update_status and hasattr(self, "lbl_catalog_status"):
                if not q:
                    self.lbl_catalog_status.configure(
                        text=f"Siap scan barcode (Katalog: {len(products)} item terindeks)."
                    )
                else:
                    self.lbl_catalog_status.configure(
                        text=f"Ditemukan {len(products)} produk untuk '{q}'"
                    )

        run_in_background(_fetch, on_done=_update_ui, root=self)

    def _populate_catalog_tree(self, products):
        for row in self.catalog_tree.get_children():
            self.catalog_tree.delete(row)

        for p in products:
            p_code = p.get("barcode") or p.get("sku") or p.get("code") or f"{p['id']:08d}"
            self.catalog_tree.insert("", "end", iid=str(p["id"]), values=(
                p_code,
                p["name"],
                f"{p['sell_price']:,.0f}".replace(",", "."),
                f"{p.get('total_stock', 0)} {p.get('unit', 'PCS')}"
            ))

    # --- CHECKOUT FLOW ---
    def open_checkout(self):
        """Metode kompatibilitas lama yang mengarahkan kasir langsung ke panel pembayaran."""
        if not self.cart:
            messagebox.showinfo("Keranjang Kosong", "Masukkan barang ke keranjang belanja terlebih dahulu!", parent=self)
            self.focus_scanner()
            return

        if self.selected_payment_method == "CASH":
            self.ent_cash_paid.focus_set()
            self.ent_cash_paid.select_range(0, "end")
        else:
            self._do_execute_checkout()

    def _do_execute_checkout(self):
        if getattr(self, "is_checking_out", False):
            return

        if not self.cart:
            messagebox.showinfo("Keranjang Kosong", "Masukkan barang ke keranjang belanja terlebih dahulu!", parent=self)
            self.focus_scanner()
            return

        if not self.main_app.active_shift:
            messagebox.showwarning("Shift Tidak Aktif", "Buka sesi shift kasir terlebih dahulu sebelum transaksi!", parent=self)
            self.main_app.switch_to_tab("shift")
            return

        # Pre-checkout cross-day shift guard
        if hasattr(self.main_app, "active_shift") and self.main_app.active_shift:
            if self.main_app.active_shift.get("is_cross_day"):
                start_d = self.main_app.active_shift.get("start_date") or "hari sebelumnya"
                days = self.main_app.active_shift.get("days_open", 1)
                messagebox.showerror(
                    "Akses POS Dikunci (Shift Lintas Hari)",
                    f"⛔ PEMBAYARAN DITOLAK!\n\n"
                    f"Sesi shift kasir ini dibuka pada tanggal {start_d} ({days} hari yang lalu) dan telah melewati pergantian hari operasional.\n\n"
                    f"Shift lintas tanggal tidak dapat digunakan untuk transaksi baru demi menjaga akurasi rekonsiliasi kas laci dan Tutup Hari (EOD).\n\n"
                    f"Silakan tutup shift ini terlebih dahulu [F7], lalu buka shift baru hari ini.",
                    parent=self
                )
                self.main_app.switch_to_tab("shift")
                return

        # Pre-checkout live stock validation guard (revalidated against server preview)
        insufficient_items = [
            i for i in self.cart
            if i.get("available_stock") is not None and i["qty"] > i["available_stock"]
        ]
        if insufficient_items:
            first_bad = insufficient_items[0]
            avail_q = int(first_bad.get("available_stock", 0))
            req_q = first_bad["qty"]
            unit_q = first_bad.get("unit", "PCS")
            messagebox.showerror(
                "Stok Toko Tidak Cukup",
                f"Stok produk '{first_bad['name']}' tidak mencukupi untuk melanjutkan pembayaran!\n\n"
                f"• Tersedia di toko: {avail_q} {unit_q}\n"
                f"• Diminta di keranjang: {req_q} {unit_q}\n\n"
                f"Silakan sesuaikan kuantitas barang terlebih dahulu.",
                parent=self
            )
            return

        grand_total = self._get_grand_total()
        method = self.selected_payment_method

        if method == "CASH":
            val_str = self.ent_cash_paid.get().strip().replace(".", "").replace(",", "")
            try:
                pay_amount = float(val_str) if val_str else 0.0
            except ValueError:
                pay_amount = 0.0

            if pay_amount < grand_total:
                messagebox.showwarning(
                    "Pembayaran Kurang",
                    f"Uang yang diterima ({format_rupiah(pay_amount)}) kurang dari total tagihan ({format_rupiah(grand_total)})!",
                    parent=self
                )
                self.ent_cash_paid.focus_set()
                return
        else:
            pay_amount = grand_total

        self._process_checkout(method, pay_amount)

    def _reset_checkout_lock(self):
        self.is_checking_out = False
        if hasattr(self, "btn_execute_pay") and is_widget_alive(self.btn_execute_pay):
            self.btn_execute_pay.configure(state="normal")

    def _process_checkout(self, payment_method, pay_amount):
        # APP-005: Debounce in-flight checkout requests to prevent double-charging
        if getattr(self, "is_checking_out", False):
            return
        self.is_checking_out = True

        if hasattr(self, "btn_execute_pay") and is_widget_alive(self.btn_execute_pay):
            self.btn_execute_pay.configure(state="disabled")
        if hasattr(self, "lbl_catalog_status") and is_widget_alive(self.lbl_catalog_status):
            self.lbl_catalog_status.configure(text="⏳ Sedang memproses transaksi pembayaran...")
        try:
            self.update_idletasks()
        except Exception:
            pass

        cust_name = self.ent_customer.get().strip() or "Umum"
        cust_id = self.selected_customer.get("id") if self.selected_customer else None

        # Guard: Transaksi Kredit / Piutang wajib memilih member terdaftar (bukan pelanggan 'Umum')
        if payment_method == "CREDIT" and (not cust_id and cust_name.lower() in ("umum", "")):
            messagebox.showwarning(
                "Pilih Member / Pelanggan",
                "Transaksi KREDIT / PIUTANG wajib dikaitkan dengan Member / Pelanggan terdaftar.\nSilakan cari atau pilih member terlebih dahulu [F9]!",
                parent=self
            )
            self.ent_customer.focus_set()
            self._reset_checkout_lock()
            return

        shift_id = self.main_app.active_shift["id"]
        store_id = client_config.get("store_id", 1)

        items_payload = [{
            "product_id": i["product_id"],
            "rack_shelf_id": i.get("rack_shelf_id"),
            "qty": i["qty"],
            "sell_price": i["sell_price"],
            "discount_amount": i["discount_amount"]
        } for i in self.cart]

        # APP-005: Client-side UUID Idempotency Key
        idempotency_key = str(uuid.uuid4())

        def _fetch():
            return api_client.checkout(
                shift_id=shift_id,
                store_id=store_id,
                customer_id=cust_id,
                customer_name=cust_name,
                payment_method=payment_method,
                pay_amount=pay_amount,
                items=items_payload,
                idempotency_key=idempotency_key
            )

        def _on_done(res):
            if not is_widget_alive(self):
                return
            try:
                # Transaksi Berhasil
                if getattr(self, "_preview_sync_timer", None):
                    try:
                        self.after_cancel(self._preview_sync_timer)
                    except Exception:
                        pass
                    self._preview_sync_timer = None
                self.stock_warnings.clear()
                self.cart.clear()
                self.render_cart()
                self.ent_cash_paid.delete(0, "end")
                self.lbl_change.configure(text="Rp 0", fg=COLOR_GREEN)
                self.load_catalog(update_status=False)
                self.main_app.refresh_active_shift()

                receipt_data = res.get("receipt", {})
                receipt_txt = format_receipt_text(receipt_data)
                self.last_receipt_text = receipt_txt
                trx_no = receipt_data.get("sale_number") or receipt_data.get("transaction_no") or res.get("transaction_no") or "-"
                self.last_transaction_no = trx_no if trx_no != "-" else None

                # ⚡ IO-001: Langsung cetak ke Printer Thermal di background thread non-blocking
                def _async_print():
                    try:
                        from desktop.thermal_printer import print_receipt_silent
                        print_receipt_silent(
                            receipt_txt,
                            printer_name=client_config.get("printer_name"),
                            open_drawer=(payment_method == "CASH"),
                            auto_cut=True,
                            transaction_no=self.last_transaction_no
                        )
                    except Exception as print_err:
                        print(f"[POSView Direct Print Error]: {print_err}")

                threading.Thread(target=_async_print, daemon=True).start()

                self.lbl_catalog_status.configure(
                    text=f"✓ Transaksi {trx_no} SELESAI • Struk telah dikirim ke Printer Thermal"
                )

                # Kirim Notifikasi Telegram Otomatis ke Owner / Kasir
                try:
                    from desktop.telegram_notifier import send_sale_notification
                    send_sale_notification(
                        store_name=receipt_data.get("store_name", "TOKOKU"),
                        trx_no=receipt_data.get("transaction_no") or receipt_data.get("sale_number", "-"),
                        cashier_name=receipt_data.get("cashier_name", "Kasir"),
                        total_amount=float(receipt_data.get("grand_total") or receipt_data.get("final_amount", 0)),
                        payment_method=payment_method
                    )
                except Exception as tg_err:
                    print(f"Telegram sale notify error: {tg_err}")

                # Khusus Transaksi Tunai: Buka Modal Kembalian Font Besar & Tebal Hitam
                change_amt = float(receipt_data.get("change_amount", 0.0))
                grand_total = float(receipt_data.get("grand_total") or receipt_data.get("final_amount", 0.0))
                paid_val = float(receipt_data.get("pay_amount", pay_amount))

                if payment_method == "CASH":
                    ChangeReturnModal(
                        self,
                        change_amount=change_amt,
                        grand_total=grand_total,
                        cash_paid=paid_val,
                        on_close=self.focus_scanner
                    )
                else:
                    self.focus_scanner()
            finally:
                self._reset_checkout_lock()

        def _on_error(err):
            if not is_widget_alive(self):
                return
            messagebox.showerror("Transaksi Gagal", str(err), parent=self)
            self._reset_checkout_lock()
            self._schedule_server_preview_sync()

        run_in_background(_fetch, on_done=_on_done, on_error=_on_error, root=self)
