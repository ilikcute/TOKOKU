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

        tk.Label(header, text="📦 INVENTORI: GUDANG vs RAK DISPLAY", font=(FONT_NAME, 12, "bold"), fg=COLOR_CYAN, bg=BG_SURFACE_CARD).pack(side="left", padx=15, pady=12)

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

        btn_rep = ctk.CTkButton(
            act_frame, text="📥 Muat ke Rak (Replenish)", font=(FONT_NAME, 10, "bold"),
            fg_color=COLOR_BLUE, hover_color=COLOR_BLUE_HOVER, text_color=TEXT_ON_DARK,
            corner_radius=6, height=30, cursor="hand2", command=self.open_replenish_dialog
        )
        btn_rep.pack(side="left", padx=4)

        btn_so = ctk.CTkButton(
            act_frame, text="🔍 Stock Opname", font=(FONT_NAME, 10, "bold"),
            fg_color=COLOR_YELLOW, hover_color=COLOR_YELLOW_HOVER, text_color=TEXT_ON_DARK,
            corner_radius=6, height=30, cursor="hand2", command=self.open_stock_opname_dialog
        )
        btn_so.pack(side="left", padx=4)

        btn_ref = ctk.CTkButton(
            act_frame, text="🔄", font=(FONT_NAME, 10, "bold"),
            fg_color=BG_INPUT_MUTED, hover_color="#cbd5e1", text_color=TEXT_PRIMARY,
            border_width=1, border_color=BORDER_DEFAULT,
            corner_radius=6, height=30, width=35, cursor="hand2", command=self.load_data
        )
        btn_ref.pack(side="left", padx=2)

        # Inventory Table
        table_card = ctk.CTkFrame(container, fg_color=BG_SURFACE_CARD, corner_radius=10, border_width=1, border_color=BORDER_DEFAULT)
        table_card.pack(fill="both", expand=True)

        table_box = tk.Frame(table_card, bg=BG_SURFACE_CARD)
        table_box.pack(fill="both", expand=True, padx=15, pady=(15, 4))

        cols = ("no", "barcode", "name", "category", "sell_price", "wh_stock", "disp_stock", "total_stock", "status")
        self.tree = ttk.Treeview(table_box, columns=cols, show="headings", selectmode="browse", height=13)
        self.tree.heading("no", text="No.")
        self.tree.heading("barcode", text="Barcode")
        self.tree.heading("name", text="Nama Produk")
        self.tree.heading("category", text="Kategori")
        self.tree.heading("sell_price", text="Harga Jual")
        self.tree.heading("wh_stock", text="Stok Gudang")
        self.tree.heading("disp_stock", text="Stok Rak Display")
        self.tree.heading("total_stock", text="Total Stok")
        self.tree.heading("status", text="Status")

        self.tree.column("no", width=38, anchor="center")
        self.tree.column("barcode", width=120, anchor="w")
        self.tree.column("name", width=220, anchor="w")
        self.tree.column("category", width=130, anchor="w")
        self.tree.column("sell_price", width=100, anchor="e")
        self.tree.column("wh_stock", width=100, anchor="center")
        self.tree.column("disp_stock", width=110, anchor="center")
        self.tree.column("total_stock", width=90, anchor="center")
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
            racks = api_client.get_racks(store_id=store_id, is_display_rack=True)
            alerts = api_client.get_low_stock_alerts(store_id=store_id)
            return {"products": prods, "racks": racks, "alerts": alerts}

        def _update_ui(data):
            if not data or not self.winfo_exists():
                return
            self.products = data.get("products", [])
            self.racks = data.get("racks", [])
            self._render_table()

            alerts = data.get("alerts", [])
            if alerts:
                self.lbl_banner.configure(text=f"⚠️ Peringatan: Terdapat {len(alerts)} produk dengan stok rak display atau gudang di bawah batas minimum!")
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
            is_low_disp = p["total_display_stock"] <= p["min_display_stock"]
            is_low_wh = p["total_warehouse_stock"] <= p["min_warehouse_stock"]

            status_str = "Aman"
            if is_low_disp: status_str = "⚠️ Butuh Replenish"
            elif is_low_wh: status_str = "📦 PO Supplier"

            self.tree.insert("", "end", iid=str(p["id"]), values=(
                start_idx + idx + 1,
                p["barcode"],
                p["name"],
                p["category_name"],
                format_rupiah(p["sell_price"]),
                f"{p['total_warehouse_stock']} {p['unit']} (min {p['min_warehouse_stock']})",
                f"{p['total_display_stock']} {p['unit']} (min {p['min_display_stock']})",
                f"{p['total_stock']} {p['unit']}",
                status_str
            ))

    # --- REPLENISHMENT DIALOG ---
    def open_replenish_dialog(self):
        selected = self.tree.selection()
        if not selected:
            messagebox.showinfo("Pilih Produk", "Pilih produk dari tabel yang ingin dimuat dari gudang ke rak display!", parent=self)
            return

        prod_id = int(selected[0])
        prod = next((p for p in self.products if p["id"] == prod_id), None)
        if not prod:
            return

        dlg = ctk.CTkToplevel(self)
        dlg.title("Replenishment: Muat Stok ke Rak Display")
        dlg.configure(fg_color=BG_MAIN)
        dlg.transient(self)
        dlg.grab_set()

        header_box = ctk.CTkFrame(dlg, fg_color=BG_SURFACE_CARD, corner_radius=0)
        header_box.pack(fill="x")
        tk.Label(header_box, text="MUAT KE RAK DISPLAY TOKO", font=(FONT_NAME, 13, "bold"), fg=COLOR_BLUE, bg=BG_SURFACE_CARD).pack(pady=12)

        frame = ctk.CTkFrame(dlg, fg_color=BG_SURFACE_CARD, corner_radius=10, border_width=1, border_color=BORDER_DEFAULT)
        frame.pack(fill="both", expand=True, padx=20, pady=15)

        info_box = ctk.CTkFrame(frame, fg_color=BG_INPUT_MUTED, corner_radius=6, border_width=1, border_color=BORDER_DEFAULT)
        info_box.pack(fill="x", padx=15, pady=(15, 10))
        tk.Label(info_box, text=prod["name"], font=(FONT_NAME, 11, "bold"), fg=TEXT_PRIMARY, bg=BG_INPUT_MUTED).pack(anchor="w", padx=12, pady=(8, 2))
        tk.Label(info_box, text=f"Tersedia di Gudang: {prod['total_warehouse_stock']} {prod['unit']} | Di Rak: {prod['total_display_stock']} {prod['unit']}", font=FONT_SMALL, fg=COLOR_PRIMARY, bg=BG_INPUT_MUTED).pack(anchor="w", padx=12, pady=(0, 8))

        tk.Label(frame, text="Pilih Rak Display Tujuan *:", font=(FONT_NAME, 10, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(anchor="w", padx=15, pady=(0, 4))
        cb_rack = ttk.Combobox(frame, values=[f"{r['id']} - {r['code']} ({r['name']})" for r in self.racks], state="readonly")
        if self.racks: cb_rack.current(0)
        cb_rack.pack(fill="x", padx=15, pady=(0, 10), ipady=3)

        tk.Label(frame, text=f"Jumlah yang Dimuat ({prod['unit']}) *:", font=(FONT_NAME, 10, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(anchor="w", padx=15, pady=(0, 4))
        ent_qty = ctk.CTkEntry(frame, font=(FONT_NAME, 14, "bold"), fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, border_color=BORDER_DEFAULT, corner_radius=6, height=36)
        suggested_qty = max(1, prod["min_display_stock"] * 2 - prod["total_display_stock"])
        ent_qty.insert(0, str(suggested_qty))
        ent_qty.pack(fill="x", padx=15, pady=(0, 10))
        attach_focus_lifecycle(ent_qty)

        tk.Label(frame, text="* Wajib diisi saat memuat stok ke rak", font=(FONT_NAME, 9), fg=TEXT_MUTED, bg=BG_SURFACE_CARD).pack(anchor="w", padx=15, pady=(0, 8))

        lbl_loading = tk.Label(frame, text="", font=(FONT_NAME, 9, "bold"), fg=COLOR_YELLOW, bg=BG_SURFACE_CARD)
        progress = ttk.Progressbar(frame, mode="indeterminate")

        btn_confirm = ctk.CTkButton(
            frame, text="KONFIRMASI MUAT KE RAK ->", font=(FONT_NAME, 11, "bold"),
            fg_color=COLOR_BLUE, hover_color=COLOR_BLUE_HOVER, text_color=TEXT_ON_DARK,
            corner_radius=8, height=40, cursor="hand2"
        )
        btn_confirm.pack(fill="x", padx=15, pady=(0, 15))

        def _submit():
            try:
                qty_val = int(ent_qty.get().strip())
                if qty_val <= 0:
                    raise Exception("Jumlah harus lebih dari 0!")
                if qty_val > prod["total_warehouse_stock"]:
                    raise Exception(f"Jumlah melebihi stok gudang yang tersedia ({prod['total_warehouse_stock']})!")

                rack_id = int(cb_rack.get().split()[0])
            except Exception as e:
                messagebox.showerror("Gagal", str(e), parent=dlg)
                return

            btn_confirm.configure(state="disabled", text="⏳ Memproses Pemindahan...")
            cb_rack.configure(state="disabled")
            ent_qty.configure(state="disabled")
            lbl_loading.configure(text="Sedang memindahkan stok ke rak display...")
            lbl_loading.pack(fill="x", padx=15, pady=(0, 4), before=btn_confirm)
            progress.pack(fill="x", padx=15, pady=(0, 10), before=btn_confirm)
            progress.start(10)

            def _task():
                return api_client.load_to_display(prod["id"], client_config.get("store_id", 1), rack_id, qty_val)

            def _on_done(res):
                if not dlg.winfo_exists():
                    return
                progress.stop()
                messagebox.showinfo("Sukses", res["message"], parent=dlg)
                dlg.destroy()
                self.load_data()

            def _on_err(err):
                if not dlg.winfo_exists():
                    return
                progress.stop()
                progress.pack_forget()
                lbl_loading.pack_forget()
                btn_confirm.configure(state="normal", text="KONFIRMASI MUAT KE RAK ->")
                cb_rack.configure(state="readonly")
                ent_qty.configure(state="normal")
                messagebox.showerror("Gagal", str(err), parent=dlg)

            run_in_background(_task, on_done=_on_done, on_error=_on_err, root=dlg)

        btn_confirm.configure(command=_submit)
        center_window(dlg, 460, 440, self.winfo_toplevel())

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

        dlg = ctk.CTkToplevel(self)
        dlg.title("Stock Opname (Penyesuaian Fisik)")
        dlg.configure(fg_color=BG_MAIN)
        dlg.transient(self)
        dlg.grab_set()

        header_box = ctk.CTkFrame(dlg, fg_color=BG_SURFACE_CARD, corner_radius=0)
        header_box.pack(fill="x")
        tk.Label(header_box, text="PENYESUAIAN FISIK STOK (OPNAME)", font=(FONT_NAME, 13, "bold"), fg=COLOR_YELLOW, bg=BG_SURFACE_CARD).pack(pady=12)

        frame = ctk.CTkFrame(dlg, fg_color=BG_SURFACE_CARD, corner_radius=10, border_width=1, border_color=BORDER_DEFAULT)
        frame.pack(fill="both", expand=True, padx=20, pady=15)

        info_box = ctk.CTkFrame(frame, fg_color=BG_INPUT_MUTED, corner_radius=6, border_width=1, border_color=BORDER_DEFAULT)
        info_box.pack(fill="x", padx=15, pady=(15, 10))
        tk.Label(info_box, text=prod["name"], font=(FONT_NAME, 11, "bold"), fg=TEXT_PRIMARY, bg=BG_INPUT_MUTED).pack(anchor="w", padx=12, pady=(8, 2))
        tk.Label(info_box, text=f"Total Stok Sistem: {prod['total_stock']} {prod['unit']}", font=FONT_SMALL, fg=COLOR_PRIMARY, bg=BG_INPUT_MUTED).pack(anchor="w", padx=12, pady=(0, 8))

        tk.Label(frame, text="Jumlah Fisik Sebenarnya Dihitung *:", font=(FONT_NAME, 10, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(anchor="w", padx=15, pady=(0, 4))
        ent_act = ctk.CTkEntry(frame, font=(FONT_NAME, 14, "bold"), fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, border_color=BORDER_DEFAULT, corner_radius=6, height=36)
        ent_act.insert(0, str(prod["total_stock"]))
        ent_act.pack(fill="x", padx=15, pady=(0, 10))
        attach_focus_lifecycle(ent_act)

        tk.Label(frame, text="Catatan / Alasan Audit:", font=(FONT_NAME, 10, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(anchor="w", padx=15, pady=(0, 4))
        ent_notes = ctk.CTkEntry(frame, font=(FONT_NAME, 11), fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, border_color=BORDER_DEFAULT, corner_radius=6, height=34)
        ent_notes.insert(0, "Stock Opname Fisik")
        ent_notes.pack(fill="x", padx=15, pady=(0, 10))
        attach_focus_lifecycle(ent_notes)

        tk.Label(frame, text="* Wajib diisi saat menyimpan hasil opname", font=(FONT_NAME, 9), fg=TEXT_MUTED, bg=BG_SURFACE_CARD).pack(anchor="w", padx=15, pady=(0, 8))

        lbl_loading = tk.Label(frame, text="", font=(FONT_NAME, 9, "bold"), fg=COLOR_YELLOW, bg=BG_SURFACE_CARD)
        progress = ttk.Progressbar(frame, mode="indeterminate")

        btn_save = ctk.CTkButton(
            frame, text="SIMPAN HASIL OPNAME ->", font=(FONT_NAME, 11, "bold"),
            fg_color=COLOR_YELLOW, hover_color=COLOR_YELLOW_HOVER, text_color=TEXT_ON_DARK,
            corner_radius=8, height=40, cursor="hand2"
        )
        btn_save.pack(fill="x", padx=15, pady=(0, 15))

        def _submit_opname():
            try:
                act_val = int(ent_act.get().strip())
                notes = ent_notes.get().strip()
            except Exception as e:
                messagebox.showerror("Gagal", "Jumlah fisik harus berupa angka bulat!", parent=dlg)
                return

            btn_save.configure(state="disabled", text="⏳ Memproses Opname...")
            ent_act.configure(state="disabled")
            ent_notes.configure(state="disabled")
            lbl_loading.configure(text="Sedang menyesuaikan saldo stok fisik...")
            lbl_loading.pack(fill="x", padx=15, pady=(0, 4), before=btn_save)
            progress.pack(fill="x", padx=15, pady=(0, 10), before=btn_save)
            progress.start(10)

            def _task():
                return api_client.stock_opname(prod["id"], client_config.get("store_id", 1), act_val, notes)

            def _on_done(res):
                if not dlg.winfo_exists():
                    return
                progress.stop()
                messagebox.showinfo("Sukses", f"Stock opname berhasil disimpan! Selisih: {res['difference']} {prod['unit']}", parent=dlg)
                dlg.destroy()
                self.load_data()

            def _on_err(err):
                if not dlg.winfo_exists():
                    return
                progress.stop()
                progress.pack_forget()
                lbl_loading.pack_forget()
                btn_save.configure(state="normal", text="SIMPAN HASIL OPNAME ->")
                ent_act.configure(state="normal")
                ent_notes.configure(state="normal")
                messagebox.showerror("Gagal", str(err), parent=dlg)

            run_in_background(_task, on_done=_on_done, on_error=_on_err, root=dlg)

        btn_save.configure(command=_submit_opname)
        center_window(dlg, 460, 440, self.winfo_toplevel())

FONT_NAME = "Segoe UI"
