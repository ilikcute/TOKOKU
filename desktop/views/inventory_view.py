import tkinter as tk
from tkinter import ttk, messagebox
import customtkinter as ctk
from desktop.styles import (
    BG_MAIN, BG_SURFACE, BG_CARD, BG_INPUT, BG_SURFACE_CARD, BG_INPUT_FIELD, BG_INPUT_MUTED,
    TEXT_PRIMARY, TEXT_SECONDARY, TEXT_MUTED, TEXT_PLACEHOLDER, TEXT_ON_DARK,
    BORDER_DEFAULT, BORDER_FOCUS,
    COLOR_BLUE, COLOR_BLUE_HOVER, COLOR_CYAN, COLOR_GREEN, COLOR_GREEN_HOVER,
    COLOR_YELLOW, COLOR_YELLOW_HOVER, COLOR_RED,
    FONT_NAME, FONT_TITLE, FONT_SUBTITLE, FONT_BOLD, FONT_REGULAR, FONT_SMALL,
    format_rupiah, center_window, attach_focus_lifecycle, set_entry_state
)
from desktop.api_client import api_client, run_in_background
from desktop.config import client_config
from desktop.views.button_helper import (
    UIButton, create_btn_primary, create_btn_success, create_btn_danger,
    create_btn_secondary, create_btn_warning, create_btn_outline
)

class InventoryView(tk.Frame):
    def __init__(self, parent, main_app):
        super().__init__(parent, bg=BG_MAIN)
        self.main_app = main_app
        self.products = []
        self.racks = []

        self._build_ui()

    def _build_ui(self):
        container = tk.Frame(self, bg=BG_MAIN, padx=18, pady=15)
        container.pack(fill="both", expand=True)

        # Low stock banner
        self.banner_frame = ctk.CTkFrame(container, fg_color="#78350f", corner_radius=8, border_width=1, border_color="#b45309")
        self.lbl_banner = tk.Label(self.banner_frame, text="", font=(FONT_NAME, 10, "bold"), fg="#fef08a", bg="#78350f")
        self.lbl_banner.pack(side="left", padx=15, pady=8)

        # Header Bar Card
        header = ctk.CTkFrame(container, fg_color=BG_SURFACE_CARD, corner_radius=10, border_width=1, border_color=BORDER_DEFAULT)
        header.pack(fill="x", pady=(0, 12))

        tk.Label(header, text="📦 MANAJEMEN INVENTORI & STOK OPNAME", font=(FONT_NAME, 12, "bold"), fg=COLOR_CYAN, bg=BG_SURFACE_CARD).pack(side="left", padx=15, pady=12)

        # Actions on right
        act_frame = ctk.CTkFrame(header, fg_color="transparent")
        act_frame.pack(side="right", padx=15, pady=8)

        tk.Label(act_frame, text="Cari:", font=(FONT_NAME, 10, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left")
        self.ent_search = ctk.CTkEntry(
            act_frame, placeholder_text="Filter nama/barcode...", font=(FONT_NAME, 10),
            fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, placeholder_text_color=TEXT_PLACEHOLDER,
            border_color=BORDER_DEFAULT, corner_radius=6, height=30, width=180
        )
        self.ent_search.pack(side="left", padx=(4, 10))
        self.ent_search.bind("<KeyRelease>", lambda e: self._render_table())
        attach_focus_lifecycle(self.ent_search)

        btn_so = create_btn_warning(
            act_frame, text="🔍 Stock Opname Fisik", command=self.open_stock_opname_dialog
        )
        btn_so.pack(side="left", padx=4)

        btn_ref = create_btn_secondary(
            act_frame, text="🔄", command=self.load_data
        )
        btn_ref.pack(side="left", padx=2)

        # Inventory Table
        table_card = ctk.CTkFrame(container, fg_color=BG_SURFACE_CARD, corner_radius=10, border_width=1, border_color=BORDER_DEFAULT)
        table_card.pack(fill="both", expand=True)

        table_box = tk.Frame(table_card, bg=BG_SURFACE_CARD)
        table_box.pack(fill="both", expand=True, padx=15, pady=(15, 4))

        cols = ("no", "barcode", "name", "category", "sell_price", "total_stock", "min_stock", "status")
        self.tree = ttk.Treeview(table_box, columns=cols, show="headings", selectmode="browse", height=13)
        self.tree.heading("no", text="No.")
        self.tree.heading("barcode", text="Barcode / SKU")
        self.tree.heading("name", text="Nama Produk")
        self.tree.heading("category", text="Kategori")
        self.tree.heading("sell_price", text="Harga Jual")
        self.tree.heading("total_stock", text="Total Stok Fisik")
        self.tree.heading("min_stock", text="Batas Min. Stok")
        self.tree.heading("status", text="Status")

        self.tree.column("no", width=38, anchor="center")
        self.tree.column("barcode", width=120, anchor="w")
        self.tree.column("name", width=250, anchor="w")
        self.tree.column("category", width=140, anchor="w")
        self.tree.column("sell_price", width=110, anchor="e")
        self.tree.column("total_stock", width=120, anchor="center")
        self.tree.column("min_stock", width=120, anchor="center")
        self.tree.column("status", width=130, anchor="center")

        scroll_y = ttk.Scrollbar(table_box, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll_y.set)

        self.tree.pack(side="left", fill="both", expand=True)
        scroll_y.pack(side="right", fill="y")

        from desktop.views.pagination_helper import TablePaginator
        self.paginator = TablePaginator(table_card, self._render_table, page_size=15, bg=BG_SURFACE_CARD, fg=TEXT_PRIMARY)
        self.paginator.pack(fill="x", side="bottom", padx=15, pady=(0, 8))

    def load_data(self):
        store_id = client_config.get("store_id", 1)

        def _fetch():
            prods = api_client.get_products(store_id=store_id)
            alerts = api_client.get_low_stock_alerts(store_id=store_id)
            return {"products": prods, "alerts": alerts}

        def _update_ui(data):
            if not data or not self.winfo_exists():
                return
            self.products = data.get("products", [])
            self._render_table()

            alerts = data.get("alerts", [])
            if alerts:
                self.lbl_banner.configure(text=f"⚠️ Peringatan: Terdapat {len(alerts)} produk dengan stok toko di bawah batas minimum!")
                self.banner_frame.pack(fill="x", pady=(0, 10), before=self.tree.master.master)
            else:
                self.banner_frame.pack_forget()

        run_in_background(_fetch, on_done=_update_ui, root=self)

    def _render_table(self):
        q = self.ent_search.get().strip().lower()
        for row in self.tree.get_children():
            self.tree.delete(row)

        filtered = []
        for p in self.products:
            if q and q not in p["name"].lower() and q not in p["barcode"] and q not in p.get("sku", "").lower():
                continue
            filtered.append(p)

        page_items, start_idx = self.paginator.get_slice(filtered)

        for idx, p in enumerate(page_items):
            tot_stock = int(p.get("total_stock", 0))
            min_stk = int(p.get("min_warehouse_stock", p.get("min_stock", 5)))

            if tot_stock <= 0:
                status_str = "⛔ Habis (0)"
            elif tot_stock <= min_stk:
                status_str = "⚠️ Stok Menipis"
            else:
                status_str = "✅ Stok Aman"

            self.tree.insert("", "end", iid=str(p["id"]), values=(
                start_idx + idx + 1,
                p["barcode"],
                p["name"],
                p["category_name"],
                format_rupiah(p["sell_price"]),
                f"{tot_stock} {p['unit']}",
                f"{min_stk} {p['unit']}",
                status_str
            ))

    # --- STOCK OPNAME DIALOG ---
    def open_stock_opname_dialog(self):
        selected = self.tree.selection()
        if not selected:
            messagebox.showinfo("Pilih Produk", "Pilih produk dari tabel yang ingin disesuaikan fisik stoknya!", parent=self)
            return

        prod_id = int(selected[0])
        prod = next((p for p in self.products if p["id"] == prod_id), None)
        if not prod:
            return

        dlg = tk.Toplevel(self)
        dlg.title("Stock Opname (Penyesuaian Fisik)")
        dlg.geometry("560x440")
        dlg.resizable(False, False)
        dlg.configure(bg="#009688")
        dlg.transient(self)
        dlg.grab_set()

        # 1. HEADER (DEEP TEAL WITH BADGE)
        header = tk.Frame(dlg, bg="#004d40", height=65, padx=20, pady=10)
        header.pack(fill="x", side="top")

        lbl_badge = tk.Label(
            header, text="🔍", font=(FONT_NAME, 18),
            bg="#00b4d8", fg="#004d40", width=2, height=1, relief="solid", bd=1
        )
        lbl_badge.pack(side="left", padx=(0, 14))

        title_box = tk.Frame(header, bg="#004d40")
        title_box.pack(side="left", fill="y")

        tk.Label(
            title_box, text="Stock Opname (Penyesuaian Fisik)",
            font=(FONT_NAME, 15, "bold"), fg="#38bdf8", bg="#004d40"
        ).pack(anchor="w")

        tk.Label(
            title_box, text="Audit & Sesuaikan Saldo Stok Sistem dengan Jumlah Fisik Nyata",
            font=(FONT_NAME, 9), fg="#94a3b8", bg="#004d40"
        ).pack(anchor="w")

        # 2. MAIN CARD CONTAINER (WHITE CARD ON TEAL BACKGROUND)
        card = tk.Frame(dlg, bg="#ffffff", padx=22, pady=18, relief="solid", bd=1)
        card.pack(fill="both", expand=True, padx=16, pady=(12, 10))

        # Product Info Sub-card
        info_box = tk.Frame(card, bg="#f1f5f9", padx=12, pady=8, relief="solid", bd=1)
        info_box.pack(fill="x", pady=(0, 10))
        tk.Label(info_box, text=prod["name"], font=(FONT_NAME, 10, "bold"), fg="#0f172a", bg="#f1f5f9").pack(anchor="w")
        tk.Label(info_box, text=f"Total Stok Sistem: {prod['total_stock']} {prod['unit']}", font=(FONT_NAME, 9), fg="#0f766e", bg="#f1f5f9").pack(anchor="w", pady=(2, 0))

        tk.Label(card, text=f"Jumlah Fisik Sebenarnya ({prod['unit']}) *", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#ffffff").pack(anchor="w", pady=(0, 4))
        ent_act = tk.Entry(card, font=(FONT_NAME, 12, "bold"), bg="#f8fafc", fg="#0f172a", relief="solid", bd=1, highlightthickness=1, highlightcolor="#0284c7")
        ent_act.insert(0, str(prod["total_stock"]))
        ent_act.pack(fill="x", pady=(0, 10), ipady=4)

        tk.Label(card, text="Catatan / Alasan Audit Opname", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#ffffff").pack(anchor="w", pady=(0, 4))
        ent_notes = tk.Entry(card, font=(FONT_NAME, 10), bg="#f8fafc", fg="#0f172a", relief="solid", bd=1, highlightthickness=1, highlightcolor="#0284c7")
        ent_notes.insert(0, "Stock Opname Fisik")
        ent_notes.pack(fill="x", pady=(0, 8), ipady=4)

        lbl_loading = tk.Label(card, text="", font=(FONT_NAME, 9, "bold"), fg=COLOR_YELLOW, bg="#ffffff")
        lbl_loading.pack(anchor="w", pady=(0, 2))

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
            bottom_bar, text="Simpan Hasil Opname", font=(FONT_NAME, 10, "bold"),
            bg="#059669", fg="#ffffff", activebackground="#047857", activeforeground="#ffffff",
            relief="flat", cursor="hand2", padx=16, pady=5
        )
        btn_save.pack(side="right", padx=(0, 8))

        def _submit_opname():
            try:
                act_val = int(ent_act.get().strip())
                notes = ent_notes.get().strip()
            except Exception as e:
                messagebox.showerror("Gagal", "Jumlah fisik harus berupa angka bulat!", parent=dlg)
                return

            btn_save.configure(state="disabled", text="Memproses...")
            ent_act.configure(state="disabled")
            ent_notes.configure(state="disabled")
            lbl_loading.configure(text="Sedang menyesuaikan saldo stok fisik...")

            def _task():
                return api_client.stock_opname(prod["id"], client_config.get("store_id", 1), act_val, notes)

            def _on_done(res):
                if not dlg.winfo_exists():
                    return
                messagebox.showinfo("Sukses", f"Stock opname berhasil disimpan! Selisih: {res['difference']} {prod['unit']}", parent=dlg)
                dlg.destroy()
                self.load_data()

            def _on_err(err):
                if not dlg.winfo_exists():
                    return
                lbl_loading.configure(text="")
                btn_save.configure(state="normal", text="Simpan Hasil Opname")
                ent_act.configure(state="normal")
                ent_notes.configure(state="normal")
                messagebox.showerror("Gagal", str(err), parent=dlg)

            run_in_background(_task, on_done=_on_done, on_error=_on_err, root=dlg)

        btn_save.configure(command=_submit_opname)
        center_window(dlg, 560, 440, self.winfo_toplevel())

FONT_NAME = "Segoe UI"
