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

class POSView(tk.Frame):
    def __init__(self, parent, main_app):
        super().__init__(parent, bg=BG_MAIN)
        self.main_app = main_app
        self.cart = []

        self._build_ui()

    def _build_ui(self):
        # 2-Column Split: Left = Scanner & Catalog, Right = Cart & Checkout
        paned = tk.PanedWindow(self, orient="horizontal", bg=BG_MAIN, sashwidth=6)
        paned.pack(fill="both", expand=True, padx=12, pady=12)

        # --- LEFT PANEL: SCANNER & CATALOG ---
        left_frame = ctk.CTkFrame(paned, fg_color=BG_SURFACE_CARD, corner_radius=10, border_width=1, border_color=BORDER_DEFAULT)
        paned.add(left_frame, minsize=420, stretch="always")

        # Scan Bar Card
        scan_box = ctk.CTkFrame(left_frame, fg_color=BG_INPUT_MUTED, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        scan_box.pack(fill="x", padx=12, pady=(12, 10))

        tk.Label(scan_box, text="🔎 SCAN BARCODE [F2]:", font=(FONT_NAME, 10, "bold"), fg=COLOR_CYAN, bg=BG_INPUT_MUTED).pack(side="left", padx=(10, 5), pady=8)
        self.ent_scan = ctk.CTkEntry(
            scan_box, placeholder_text="Arahkan scanner barcode atau ketik...",
            font=(FONT_NAME, 13, "bold"), fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY,
            placeholder_text_color=TEXT_PLACEHOLDER, border_color=BORDER_DEFAULT, corner_radius=6, height=36
        )
        self.ent_scan.pack(side="left", fill="x", expand=True, padx=(5, 10), pady=6)
        self.ent_scan.bind("<Return>", lambda e: self._do_scan())
        attach_focus_lifecycle(self.ent_scan)

        # Category Filter & Search
        filter_frame = ctk.CTkFrame(left_frame, fg_color="transparent")
        filter_frame.pack(fill="x", padx=12, pady=(0, 8))

        tk.Label(filter_frame, text="Cari:", font=(FONT_NAME, 10, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left")
        self.ent_search = ctk.CTkEntry(
            filter_frame, placeholder_text="Ketik nama/barcode...", font=(FONT_NAME, 11),
            fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, placeholder_text_color=TEXT_PLACEHOLDER,
            border_color=BORDER_DEFAULT, corner_radius=6, height=32
        )
        self.ent_search.pack(side="left", fill="x", expand=True, padx=(6, 10))
        self.ent_search.bind("<KeyRelease>", lambda e: self.load_catalog())
        attach_focus_lifecycle(self.ent_search)

        self.btn_refresh = ctk.CTkButton(
            filter_frame, text="🔄 Refresh", font=(FONT_NAME, 10, "bold"),
            fg_color=BG_INPUT_MUTED, hover_color="#cbd5e1", text_color=TEXT_PRIMARY,
            border_width=1, border_color=BORDER_DEFAULT,
            corner_radius=6, height=32, width=80, cursor="hand2", command=self.load_catalog
        )
        self.btn_refresh.pack(side="right")

        # Product Table / Catalog
        catalog_box = tk.Frame(left_frame, bg=BG_SURFACE_CARD)
        catalog_box.pack(fill="both", expand=True, padx=12, pady=(0, 6))

        cols = ("barcode", "name", "price", "stock_disp", "stock_wh")
        self.catalog_tree = ttk.Treeview(catalog_box, columns=cols, show="headings", selectmode="browse")
        self.catalog_tree.heading("barcode", text="Barcode")
        self.catalog_tree.heading("name", text="Nama Produk")
        self.catalog_tree.heading("price", text="Harga Jual")
        self.catalog_tree.heading("stock_disp", text="Rak Display")
        self.catalog_tree.heading("stock_wh", text="Gudang")

        self.catalog_tree.column("barcode", width=120, anchor="w")
        self.catalog_tree.column("name", width=200, anchor="w")
        self.catalog_tree.column("price", width=100, anchor="e")
        self.catalog_tree.column("stock_disp", width=80, anchor="center")
        self.catalog_tree.column("stock_wh", width=80, anchor="center")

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
        action_row = ctk.CTkFrame(right_frame, fg_color="transparent")
        action_row.pack(fill="x", padx=12, pady=8)

        btn_plus = ctk.CTkButton(
            action_row, text="➕ Qty (+)", font=(FONT_NAME, 10, "bold"),
            fg_color=BG_INPUT_MUTED, hover_color="#cbd5e1", text_color=TEXT_PRIMARY,
            border_width=1, border_color=BORDER_DEFAULT,
            corner_radius=6, height=30, width=80, cursor="hand2", command=lambda: self._change_cart_qty(1)
        )
        btn_plus.pack(side="left", padx=2)

        btn_minus = ctk.CTkButton(
            action_row, text="➖ Qty (-)", font=(FONT_NAME, 10, "bold"),
            fg_color=BG_INPUT_MUTED, hover_color="#cbd5e1", text_color=TEXT_PRIMARY,
            border_width=1, border_color=BORDER_DEFAULT,
            corner_radius=6, height=30, width=80, cursor="hand2", command=lambda: self._change_cart_qty(-1)
        )
        btn_minus.pack(side="left", padx=2)

        btn_del = ctk.CTkButton(
            action_row, text="🗑️ Hapus [Del]", font=(FONT_NAME, 10, "bold"),
            fg_color=COLOR_RED, hover_color=COLOR_RED_HOVER, text_color=TEXT_ON_DARK,
            corner_radius=6, height=30, width=105, cursor="hand2", command=self._remove_selected_cart
        )
        btn_del.pack(side="left", padx=4)

        btn_clr = ctk.CTkButton(
            action_row, text="Kosongkan", font=(FONT_NAME, 10),
            fg_color=BG_INPUT_MUTED, hover_color="#cbd5e1", text_color=TEXT_MUTED,
            border_width=1, border_color=BORDER_DEFAULT,
            corner_radius=6, height=30, width=85, cursor="hand2", command=self._clear_cart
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
        btn_pay = ctk.CTkButton(
            right_frame, text="💰 BAYAR SEKARANG [F4 / F12] ➔", font=(FONT_NAME, 13, "bold"),
            fg_color=COLOR_GREEN, hover_color=COLOR_GREEN_HOVER, text_color=TEXT_ON_DARK,
            corner_radius=8, height=48, cursor="hand2", command=self.open_checkout
        )
        btn_pay.pack(fill="x", padx=12, pady=(0, 12))

    # --- SCANNER & CART LOGIC ---
    def focus_scanner(self):
        try:
            if self.winfo_exists() and hasattr(self, "ent_scan"):
                self.ent_scan.focus_set()
        except Exception:
            pass

    def _do_scan(self):
        code = self.ent_scan.get().strip()
        if not code:
            return

        store_id = client_config.get("store_id", 1)
        try:
            item = api_client.scan_product(code, store_id)
            self.add_to_cart(item)
            self.ent_scan.delete(0, "end")
        except Exception as e:
            messagebox.showerror("Produk Tidak Ditemukan", str(e), parent=self)

    def _add_selected_from_catalog(self):
        selected = self.catalog_tree.selection()
        if not selected:
            return
        item_vals = self.catalog_tree.item(selected[0])["values"]
        barcode = str(item_vals[0])
        store_id = client_config.get("store_id", 1)

        try:
            item = api_client.scan_product(barcode, store_id)
            self.add_to_cart(item)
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
        # Auto-apply promo logic
        pass

    def render_cart(self):
        for row in self.cart_tree.get_children():
            self.cart_tree.delete(row)

        subtotal = 0.0
        total_discount = 0.0

        for i, item in enumerate(self.cart, start=1):
            item_subtotal = (item["qty"] * item["sell_price"]) - item["discount_amount"]
            subtotal += (item["qty"] * item["sell_price"])
            total_discount += item["discount_amount"]

            self.cart_tree.insert("", "end", values=(
                i,
                item["name"],
                item["qty"],
                f"{item['sell_price']:,.0f}".replace(",", "."),
                f"{item['discount_amount']:,.0f}".replace(",", "."),
                f"{item_subtotal:,.0f}".replace(",", ".")
            ))

        grand_total = subtotal - total_discount
        self.lbl_subtotal.configure(text=format_rupiah(subtotal))
        self.lbl_discount.configure(text=f"-{format_rupiah(total_discount)}")
        self.lbl_grand_total.configure(text=format_rupiah(grand_total))

    def load_catalog(self):
        store_id = client_config.get("store_id", 1)
        q = self.ent_search.get().strip()

        def _fetch():
            return api_client.get_products(store_id=store_id, query=q)

        def _update_ui(products):
            if not products or not self.winfo_exists():
                return
            for row in self.catalog_tree.get_children():
                self.catalog_tree.delete(row)

            for p in products:
                self.catalog_tree.insert("", "end", values=(
                    p["barcode"],
                    p["name"],
                    f"{p['sell_price']:,.0f}".replace(",", "."),
                    f"{p['total_display_stock']} {p['unit']}",
                    f"{p['total_warehouse_stock']} {p['unit']}"
                ))

        run_in_background(_fetch, on_done=_update_ui, root=self)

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
