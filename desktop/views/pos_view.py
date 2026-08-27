import tkinter as tk
from tkinter import ttk, messagebox
import customtkinter as ctk
from desktop.styles import (
    BG_MAIN, BG_SURFACE, BG_CARD, BG_INPUT, BG_SURFACE_CARD, BG_INPUT_FIELD, BG_INPUT_MUTED,
    TEXT_PRIMARY, TEXT_SECONDARY, TEXT_MUTED, TEXT_PLACEHOLDER, TEXT_ON_DARK,
    BORDER_DEFAULT, BORDER_FOCUS,
    COLOR_BLUE, COLOR_BLUE_HOVER, COLOR_CYAN, COLOR_GREEN, COLOR_GREEN_HOVER, COLOR_YELLOW, COLOR_RED, COLOR_RED_HOVER,
    FONT_NAME, FONT_TITLE, FONT_SUBTITLE, FONT_LARGE_TOTAL, FONT_BOLD, FONT_REGULAR, FONT_SMALL, FONT_MONO,
    format_rupiah, attach_focus_lifecycle, set_entry_state
)
from desktop.api_client import api_client, run_in_background
from desktop.config import client_config
from desktop.views.payment_dialog import PaymentDialog
from desktop.views.receipt_dialog import ReceiptDialog, format_receipt_text
from desktop.views.button_helper import (
    UIButton, create_btn_primary, create_btn_success, create_btn_danger,
    create_btn_secondary, create_btn_outline
)

class POSView(tk.Frame):
    def __init__(self, parent, main_app):
        super().__init__(parent, bg=BG_MAIN)
        self.main_app = main_app
        self.cart = []
        self.products = []
        self.categories = []
        self.active_promotions = []
        self.customers = []
        self.selected_customer = None
        self._search_timer = None

        self._build_ui()
        self.load_catalog()
        self.load_active_promotions()

    def load_active_promotions(self):
        def _fetch():
            promos = api_client.get_promotions() or []
            custs = api_client.get_customers() if hasattr(api_client, "get_customers") else []
            return promos, custs

        def _done(res):
            if not self.winfo_exists():
                return
            self.active_promotions, self.customers = res
            self._recalculate_promos()
            self.render_cart()

        run_in_background(_fetch, on_done=_done, root=self)

    def _build_ui(self):
        # 2-Column Split: Left = Scanner & Catalog, Right = Cart & Checkout
        paned = tk.PanedWindow(self, orient="horizontal", bg=BG_MAIN, bd=0, sashwidth=6)
        paned.pack(fill="both", expand=True, padx=12, pady=12)

        # --- LEFT PANEL: SCANNER & CATALOG ---
        left_frame = ctk.CTkFrame(paned, fg_color=BG_SURFACE_CARD, corner_radius=10, border_width=1, border_color=BORDER_DEFAULT)
        paned.add(left_frame, minsize=520, stretch="always")

        # Single Unified Scan / Search Bar Card (Menggabungkan Scanner Barcode & Pencarian Nama Barang)
        scan_frame = ctk.CTkFrame(left_frame, fg_color="transparent")
        scan_frame.pack(fill="x", padx=12, pady=(12, 8))

        top_row = tk.Frame(scan_frame, bg=BG_SURFACE_CARD)
        top_row.pack(fill="x", pady=(0, 4))

        tk.Label(
            top_row, text="🔍 SCAN BARCODE / CARI PRODUK [F2]:",
            font=(FONT_NAME, 10, "bold"), fg=COLOR_CYAN, bg=BG_SURFACE_CARD
        ).pack(side="left")

        self.lbl_catalog_status = tk.Label(
            top_row, text="", font=FONT_SMALL, fg=TEXT_MUTED, bg=BG_SURFACE_CARD
        )
        self.lbl_catalog_status.pack(side="right")

        input_row = tk.Frame(scan_frame, bg=BG_SURFACE_CARD)
        input_row.pack(fill="x")

        self.ent_scan = ctk.CTkEntry(
            input_row, placeholder_text="Scan barcode di sini atau ketik nama produk lalu tekan ENTER...",
            font=(FONT_NAME, 12, "bold"), fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY,
            placeholder_text_color=TEXT_PLACEHOLDER, border_color=BORDER_DEFAULT, corner_radius=6, height=38
        )
        self.ent_scan.pack(side="left", fill="x", expand=True, padx=(0, 6))
        self.ent_scan.bind("<Return>", lambda e: self._on_enter_pressed())
        self.ent_scan.bind("<KeyRelease>", self._on_scan_keyrelease)
        self.ent_scan.bind("<Down>", lambda e: self._focus_catalog_tree())
        attach_focus_lifecycle(self.ent_scan)

        # Legacy alias for backward compatibility
        self.ent_search = self.ent_scan

        self.btn_refresh = create_btn_secondary(
            input_row, text="🔄 Reset", command=self._reset_search
        )
        self.btn_refresh.pack(side="right")

        # Product Table / Catalog
        catalog_box = tk.Frame(left_frame, bg=BG_SURFACE_CARD)
        catalog_box.pack(fill="both", expand=True, padx=12, pady=(0, 6))

        cols = ("barcode", "name", "price", "stock")
        self.catalog_tree = ttk.Treeview(catalog_box, columns=cols, show="headings", selectmode="browse")
        self.catalog_tree.heading("barcode", text="Barcode")
        self.catalog_tree.heading("name", text="Nama Produk")
        self.catalog_tree.heading("price", text="Harga Jual")
        self.catalog_tree.heading("stock", text="Stok Toko")

        self.catalog_tree.column("barcode", width=120, anchor="w")
        self.catalog_tree.column("name", width=220, anchor="w")
        self.catalog_tree.column("price", width=110, anchor="e")
        self.catalog_tree.column("stock", width=100, anchor="center")

        scroll_cat = ttk.Scrollbar(catalog_box, orient="vertical", command=self.catalog_tree.yview)
        self.catalog_tree.configure(yscrollcommand=scroll_cat.set)

        self.catalog_tree.pack(side="left", fill="both", expand=True)
        scroll_cat.pack(side="right", fill="y")

        self.catalog_tree.bind("<Double-1>", lambda e: self._add_selected_from_catalog())
        self.catalog_tree.bind("<Return>", lambda e: self._add_selected_from_catalog())

        tk.Label(left_frame, text="* Klik ganda atau tekan Enter pada produk untuk memasukkan ke keranjang", font=FONT_SMALL, fg=TEXT_MUTED, bg=BG_SURFACE_CARD).pack(anchor="w", padx=12, pady=(0, 10))

        # --- RIGHT PANEL: CART & TOTALS ---
        right_frame = ctk.CTkFrame(paned, fg_color=BG_SURFACE_CARD, corner_radius=10, border_width=1, border_color=BORDER_DEFAULT)
        paned.add(right_frame, minsize=480, stretch="never")

        # Cart Header
        cart_header = ctk.CTkFrame(right_frame, fg_color="transparent")
        cart_header.pack(fill="x", padx=12, pady=(12, 8))
        tk.Label(cart_header, text="🛒 KERANJANG BELANJA", font=(FONT_NAME, 12, "bold"), fg=COLOR_CYAN, bg=BG_SURFACE_CARD).pack(side="left")

        self.ent_customer = ctk.CTkEntry(
            cart_header, placeholder_text="Nama pelanggan...", font=(FONT_NAME, 10),
            fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, placeholder_text_color=TEXT_PLACEHOLDER,
            border_color=BORDER_DEFAULT, corner_radius=6, height=28, width=130
        )
        self.ent_customer.pack(side="right")
        self.ent_customer.insert(0, "Umum")
        self.ent_customer.bind("<KeyRelease>", lambda e: (self._recalculate_promos(), self.render_cart()))
        attach_focus_lifecycle(self.ent_customer)
        tk.Label(cart_header, text="Pelanggan:", font=FONT_SMALL, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="right", padx=(0, 6))

        # Cart Treeview Table
        cart_box = tk.Frame(right_frame, bg=BG_SURFACE_CARD)
        cart_box.pack(fill="both", expand=True, padx=12)

        cart_cols = ("no", "name", "qty", "price", "discount", "subtotal")
        self.cart_tree = ttk.Treeview(cart_box, columns=cart_cols, show="headings", selectmode="browse")
        self.cart_tree.heading("no", text="#")
        self.cart_tree.heading("name", text="Produk")
        self.cart_tree.heading("qty", text="Qty")
        self.cart_tree.heading("price", text="Harga")
        self.cart_tree.heading("discount", text="Diskon")
        self.cart_tree.heading("subtotal", text="Subtotal")

        self.cart_tree.column("no", width=30, anchor="center")
        self.cart_tree.column("name", width=160, anchor="w")
        self.cart_tree.column("qty", width=45, anchor="center")
        self.cart_tree.column("price", width=75, anchor="e")
        self.cart_tree.column("discount", width=60, anchor="e")
        self.cart_tree.column("subtotal", width=90, anchor="e")

        scroll_cart = ttk.Scrollbar(cart_box, orient="vertical", command=self.cart_tree.yview)
        self.cart_tree.configure(yscrollcommand=scroll_cart.set)

        self.cart_tree.pack(side="left", fill="both", expand=True)
        scroll_cart.pack(side="right", fill="y")

        # Cart Quick Actions
        action_row = tk.Frame(right_frame, bg=BG_SURFACE_CARD)
        action_row.pack(fill="x", padx=12, pady=8)

        btn_plus = create_btn_outline(
            action_row, text="➕ Qty (+)", size="sm", command=lambda: self._change_cart_qty(1)
        )
        btn_plus.pack(side="left", padx=2)

        btn_minus = create_btn_outline(
            action_row, text="➖ Qty (-)", size="sm", command=lambda: self._change_cart_qty(-1)
        )
        btn_minus.pack(side="left", padx=2)

        btn_del = create_btn_danger(
            action_row, text="🗑️ Hapus [Del]", size="sm", command=self._remove_selected_cart
        )
        btn_del.pack(side="left", padx=4)

        btn_clr = create_btn_outline(
            action_row, text="Kosongkan", size="sm", command=self._clear_cart
        )
        btn_clr.pack(side="right")

        # Totals Card Panel
        totals_card = ctk.CTkFrame(right_frame, fg_color=BG_INPUT_MUTED, corner_radius=10, border_width=1, border_color=BORDER_DEFAULT)
        totals_card.pack(fill="x", padx=12, pady=(4, 10))

        sub_row = tk.Frame(totals_card, bg=BG_INPUT_MUTED)
        sub_row.pack(fill="x", padx=15, pady=(10, 2))
        tk.Label(sub_row, text="Subtotal Keranjang:", font=(FONT_NAME, 10), fg=TEXT_MUTED, bg=BG_INPUT_MUTED).pack(side="left")
        self.lbl_subtotal = tk.Label(sub_row, text="Rp 0", font=(FONT_NAME, 11, "bold"), fg=TEXT_PRIMARY, bg=BG_INPUT_MUTED)
        self.lbl_subtotal.pack(side="right")

        disc_row = tk.Frame(totals_card, bg=BG_INPUT_MUTED)
        disc_row.pack(fill="x", padx=15, pady=2)
        tk.Label(disc_row, text="Potongan Diskon Promo:", font=(FONT_NAME, 10), fg=TEXT_MUTED, bg=BG_INPUT_MUTED).pack(side="left")
        self.lbl_discount = tk.Label(disc_row, text="-Rp 0", font=(FONT_NAME, 11, "bold"), fg=COLOR_RED, bg=BG_INPUT_MUTED)
        self.lbl_discount.pack(side="right")

        total_row = tk.Frame(totals_card, bg=BG_INPUT_MUTED)
        total_row.pack(fill="x", padx=15, pady=(6, 10))
        tk.Label(total_row, text="TOTAL TAGIHAN:", font=(FONT_NAME, 12, "bold"), fg=TEXT_PRIMARY, bg=BG_INPUT_MUTED).pack(side="left")
        self.lbl_grand_total = tk.Label(total_row, text="Rp 0", font=(FONT_NAME, 20, "bold"), fg=COLOR_GREEN, bg=BG_INPUT_MUTED)
        self.lbl_grand_total.pack(side="right")

        # Checkout Button
        btn_pay = create_btn_success(
            right_frame, text="💰 BAYAR SEKARANG [F4 / F12] ➔", size="xl", command=self.open_checkout
        )
        btn_pay.pack(fill="x", padx=12, pady=(0, 12))

    # --- UNIFIED SCANNER & SEARCH LOGIC ---
    def focus_scanner(self):
        try:
            if self.winfo_exists() and hasattr(self, "ent_scan"):
                self.ent_scan.focus_set()
                self.ent_scan.select_range(0, "end")
        except Exception:
            pass

    def _focus_catalog_tree(self):
        children = self.catalog_tree.get_children()
        if children:
            self.catalog_tree.focus(children[0])
            self.catalog_tree.selection_set(children[0])
            self.catalog_tree.focus_set()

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
            return

        store_id = client_config.get("store_id", 1)

        # 1. Coba scan langsung sebagai barcode / SKU / kode produk eksak
        try:
            item = api_client.scan_product(val, store_id)
            if item and item.get("id"):
                self.add_to_cart(item)
                self.ent_scan.delete(0, "end")
                if hasattr(self, "lbl_catalog_status"):
                    self.lbl_catalog_status.configure(text=f"✓ Masuk keranjang: {item.get('name', '')[:28]}")
                self.focus_scanner()
                return
        except Exception:
            pass

        # 2. Jika bukan barcode eksak, cari ke katalog produk
        self._search_and_handle_results(val)

    def _do_scan(self):
        """Routing legacy scanner ke handler terpadu."""
        self._on_enter_pressed()

    def _search_and_handle_results(self, keyword):
        store_id = client_config.get("store_id", 1)
        if hasattr(self, "lbl_catalog_status"):
            self.lbl_catalog_status.configure(text="🔍 Mencari produk...")

        def _fetch():
            return api_client.get_products(store_id=store_id, query=keyword, limit=50)

        def _on_done(products):
            if not self.winfo_exists():
                return
            products = products or []
            self._populate_catalog_tree(products)

            if len(products) == 1:
                # Tepat 1 produk cocok -> langsung masukkan ke keranjang
                prod = products[0]
                try:
                    p_code = prod.get("barcode") or prod.get("code") or prod.get("sku") or str(prod["id"])
                    item = api_client.scan_product(p_code, store_id)
                    self.add_to_cart(item)
                    self.ent_scan.delete(0, "end")
                    if hasattr(self, "lbl_catalog_status"):
                        self.lbl_catalog_status.configure(text=f"✓ Masuk keranjang: {prod['name'][:28]}")
                    self.focus_scanner()
                    return
                except Exception:
                    pass

            if len(products) > 0:
                if hasattr(self, "lbl_catalog_status"):
                    self.lbl_catalog_status.configure(text=f"Ditemukan {len(products)} produk. Tekan [↓] lalu [Enter] untuk memilih.")
                children = self.catalog_tree.get_children()
                if children:
                    self.catalog_tree.selection_set(children[0])
                    self.catalog_tree.focus(children[0])
            else:
                if hasattr(self, "lbl_catalog_status"):
                    self.lbl_catalog_status.configure(text=f"Produk '{keyword}' tidak ditemukan.")

        run_in_background(_fetch, on_done=_on_done, root=self)

    def _add_selected_from_catalog(self):
        selected = self.catalog_tree.selection()
        if not selected:
            return
        item_vals = self.catalog_tree.item(selected[0])["values"]
        code = str(item_vals[0]) if str(item_vals[0]) != "-" else selected[0]
        store_id = client_config.get("store_id", 1)

        try:
            item = api_client.scan_product(code, store_id)
            self.add_to_cart(item)
            if hasattr(self, "lbl_catalog_status"):
                self.lbl_catalog_status.configure(text=f"✓ Masuk keranjang: {item.get('name', '')[:28]}")
            self.ent_scan.delete(0, "end")
            self.focus_scanner()
        except Exception as e:
            messagebox.showerror("Error", str(e), parent=self)

    def add_to_cart(self, product):
        if not self.main_app.active_shift:
            messagebox.showwarning(
                "Shift Belum Dibuka",
                "Kasir harus MEMBUKA SHIFT terlebih dahulu sebelum melakukan transaksi penjualan!",
                parent=self
            )
            self.main_app.switch_to_tab("shift")
            return

        existing = next((i for i in self.cart if i["product_id"] == product["id"]), None)
        if existing:
            existing["qty"] += 1
        else:
            self.cart.append({
                "product_id": product["id"],
                "barcode": product["barcode"],
                "name": product["name"],
                "sell_price": float(product["sell_price"]),
                "rack_shelf_id": product.get("rack_shelf_id"),
                "qty": 1,
                "discount_amount": 0.0
            })

        self._recalculate_promos()
        self.render_cart()

    def _change_cart_qty(self, delta):
        selected = self.cart_tree.selection()
        if not selected:
            return
        idx = int(self.cart_tree.item(selected[0])["values"][0]) - 1
        if 0 <= idx < len(self.cart):
            self.cart[idx]["qty"] += delta
            if self.cart[idx]["qty"] <= 0:
                self.cart.pop(idx)
            self._recalculate_promos()
            self.render_cart()

    def _remove_selected_cart(self):
        selected = self.cart_tree.selection()
        if not selected:
            return
        idx = int(self.cart_tree.item(selected[0])["values"][0]) - 1
        if 0 <= idx < len(self.cart):
            self.cart.pop(idx)
            self._recalculate_promos()
            self.render_cart()

    def _clear_cart(self):
        if self.cart and messagebox.askyesno("Kosongkan Keranjang", "Hapus seluruh barang dari keranjang belanja?", parent=self):
            self.cart.clear()
            self.render_cart()

    def _recalculate_promos(self):
        # 1. Customer Member Tier Lookup
        cust_query = self.ent_customer.get().strip() if hasattr(self, "ent_customer") else "Umum"
        cust_rec = None
        if cust_query and cust_query.lower() not in ("umum", "-", ""):
            for c in self.customers:
                if c.get("name", "").lower() == cust_query.lower() or c.get("phone") == cust_query or c.get("code") == cust_query:
                    cust_rec = c
                    break

        tier_map = {"REGULAR": 0.0, "SILVER": 2.0, "GOLD": 3.5, "PLATINUM": 5.0}
        cust_tier = (cust_rec.get("tier", "REGULAR").upper()) if cust_rec else "REGULAR"
        member_disc_pct = float(cust_rec.get("discount_percent", 0)) if (cust_rec and cust_rec.get("discount_percent")) else tier_map.get(cust_tier, 0.0)

        # 2. Line Item Promos & Stacking Policy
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

            self.cart_tree.insert("", "end", values=(
                i,
                display_name,
                item["qty"],
                f"{item['sell_price']:,.0f}".replace(",", "."),
                f"{item['discount_amount']:,.0f}".replace(",", "."),
                f"{item_subtotal:,.0f}".replace(",", ".")
            ))

        grand_total = max(0.0, subtotal - total_discount)
        self.lbl_subtotal.configure(text=format_rupiah(subtotal))
        self.lbl_discount.configure(text=f"-{format_rupiah(total_discount)}")
        self.lbl_grand_total.configure(text=format_rupiah(grand_total))

    def load_catalog(self, query=None, limit=None):
        """Memuat katalog produk secara terbatas (lazy-loading) untuk mencegah lag jika ada ribuan item."""
        store_id = client_config.get("store_id", 1)
        q = query if query is not None else self.ent_scan.get().strip()
        effective_limit = limit if limit is not None else (50 if q else 25)

        def _fetch():
            return api_client.get_products(store_id=store_id, query=q if q else None, limit=effective_limit)

        def _update_ui(products):
            if not self.winfo_exists():
                return
            products = products or []
            self._populate_catalog_tree(products)
            if hasattr(self, "lbl_catalog_status"):
                if not q:
                    self.lbl_catalog_status.configure(
                        text=f"Menampilkan {len(products)} produk terkini. Ketik/scan untuk mencari."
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
        if not self.cart:
            messagebox.showinfo("Keranjang Kosong", "Masukkan barang ke keranjang belanja terlebih dahulu!", parent=self)
            self.focus_scanner()
            return

        if not self.main_app.active_shift:
            messagebox.showwarning("Shift Tidak Aktif", "Buka sesi shift terlebih dahulu!", parent=self)
            return

        grand_total = sum((i["qty"] * i["sell_price"]) - i["discount_amount"] for i in self.cart)

        PaymentDialog(self, grand_total, on_checkout_callback=self._process_checkout)

    def _process_checkout(self, payment_method, pay_amount):
        cust_name = self.ent_customer.get().strip() or "Umum"
        shift_id = self.main_app.active_shift["id"]
        store_id = client_config.get("store_id", 1)

        items_payload = [{
            "product_id": i["product_id"],
            "rack_shelf_id": i["rack_shelf_id"],
            "qty": i["qty"],
            "sell_price": i["sell_price"],
            "discount_amount": i["discount_amount"]
        } for i in self.cart]

        try:
            res = api_client.checkout(
                shift_id=shift_id,
                store_id=store_id,
                customer_name=cust_name,
                payment_method=payment_method,
                pay_amount=pay_amount,
                items=items_payload
            )

            # Success
            self.cart.clear()
            self.render_cart()
            self.load_catalog()
            self.main_app.refresh_active_shift()

            receipt_data = res.get("receipt", {})
            receipt_txt = format_receipt_text(receipt_data)
            ReceiptDialog(self, "Struk Transaksi Penjualan", receipt_txt)

            # Kirim Notifikasi Telegram Otomatis ke Owner / Kasir
            try:
                from desktop.telegram_notifier import send_sale_notification
                send_sale_notification(
                    store_name=receipt_data.get("store_name", "TOKOKU"),
                    trx_no=receipt_data.get("sale_number", "-"),
                    cashier_name=receipt_data.get("cashier_name", "Kasir"),
                    total_amount=receipt_data.get("final_amount", 0),
                    payment_method=payment_method
                )
            except Exception as tg_err:
                print(f"Telegram sale notify error: {tg_err}")

            self.focus_scanner()
        except Exception as e:
            messagebox.showerror("Transaksi Gagal", str(e), parent=self)

FONT_NAME = "Segoe UI"
