import tkinter as tk
from tkinter import ttk, messagebox
import customtkinter as ctk
from desktop.styles import (
    BG_MAIN, BG_SURFACE, BG_CARD, BG_INPUT, BG_SURFACE_CARD, BG_INPUT_FIELD, BG_INPUT_MUTED,
    TEXT_PRIMARY, TEXT_SECONDARY, TEXT_MUTED, TEXT_PLACEHOLDER, TEXT_ON_DARK,
    BORDER_DEFAULT, BORDER_FOCUS,
    COLOR_BLUE, COLOR_BLUE_HOVER, COLOR_CYAN, COLOR_GREEN, COLOR_GREEN_HOVER,
    COLOR_YELLOW, COLOR_YELLOW_HOVER, COLOR_RED, COLOR_RED_HOVER, COLOR_PURPLE,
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

class MasterPromoView(tk.Frame):
    def __init__(self, parent, main_app):
        super().__init__(parent, bg=BG_MAIN)
        self.main_app = main_app
        self.promotions = []
        self.products = []

        self._build_ui()

    def _build_ui(self):
        container = tk.Frame(self, bg=BG_MAIN, padx=16, pady=12)
        container.pack(fill="both", expand=True)

        # Header Title Card
        header = ctk.CTkFrame(container, fg_color=BG_SURFACE_CARD, corner_radius=10, border_width=1, border_color=BORDER_DEFAULT)
        header.pack(fill="x", pady=(0, 12))

        tk.Label(header, text="🎁 MASTER DATA PROMOSI & DISKON", font=(FONT_NAME, 12, "bold"), fg=COLOR_CYAN, bg=BG_SURFACE_CARD).pack(side="left", padx=15, pady=12)
        
        btn_refresh = create_btn_secondary(
            header, text="🔄 Segarkan Data", command=self.load_data
        )
        btn_refresh.pack(side="right", padx=15, pady=8)

        # Action Toolbar Card
        bar = ctk.CTkFrame(container, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        bar.pack(fill="x", pady=(0, 10))

        tk.Label(bar, text="Cari Promosi:", font=(FONT_NAME, 10, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left", padx=(12, 4), pady=8)
        self.ent_search = ctk.CTkEntry(
            bar, placeholder_text="Filter kode/nama promo...", font=(FONT_NAME, 10),
            fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, placeholder_text_color=TEXT_PLACEHOLDER,
            border_color=BORDER_DEFAULT, corner_radius=6, height=30, width=200
        )
        self.ent_search.pack(side="left", padx=(0, 15))
        self.ent_search.bind("<KeyRelease>", lambda e: self._render_table())
        attach_focus_lifecycle(self.ent_search)

        btn_add = create_btn_success(
            bar, text="+ Tambah Promosi Baru", command=self.open_add_promo_dialog
        )
        btn_add.pack(side="left", padx=4)

        btn_del = create_btn_danger(
            bar, text="🗑️ Hapus Promosi", command=self._delete_selected_promo
        )
        btn_del.pack(side="left", padx=4)

        # Treeview Card
        tree_card = ctk.CTkFrame(container, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        tree_card.pack(fill="both", expand=True)

        tree_box = tk.Frame(tree_card, bg=BG_SURFACE_CARD)
        tree_box.pack(fill="both", expand=True, padx=12, pady=(12, 4))

        cols = ("no", "code", "name", "target", "type", "discount", "min_qty", "min_amount", "status")
        self.tree = ttk.Treeview(tree_box, columns=cols, show="headings", selectmode="browse", height=13)
        self.tree.heading("no", text="No.")
        self.tree.heading("code", text="Kode Promo")
        self.tree.heading("name", text="Nama Promosi")
        self.tree.heading("target", text="Target Produk")
        self.tree.heading("type", text="Tipe Promo")
        self.tree.heading("discount", text="Nilai Diskon")
        self.tree.heading("min_qty", text="Min Qty")
        self.tree.heading("min_amount", text="Min Belanja")
        self.tree.heading("status", text="Status")

        self.tree.column("no", width=38, anchor="center")
        self.tree.column("code", width=110, anchor="w")
        self.tree.column("name", width=190, anchor="w")
        self.tree.column("target", width=170, anchor="w")
        self.tree.column("type", width=130, anchor="center")
        self.tree.column("discount", width=110, anchor="e")
        self.tree.column("min_qty", width=70, anchor="center")
        self.tree.column("min_amount", width=105, anchor="e")
        self.tree.column("status", width=80, anchor="center")

        scroll_y = ttk.Scrollbar(tree_box, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll_y.set)

        self.tree.pack(side="left", fill="both", expand=True)
        scroll_y.pack(side="right", fill="y")

        self.paginator = TablePaginator(tree_card, self._render_table, page_size=15, bg=BG_SURFACE_CARD, fg=TEXT_PRIMARY)
        self.paginator.pack(fill="x", side="bottom", padx=12, pady=(0, 6))

    def load_data(self):
        def _fetch():
            return api_client.get_promotions()

        def _update_ui(promos):
            if not promos and promos != []:
                return
            if not self.winfo_exists():
                return
            self.promotions = promos
            self._render_table()

        run_in_background(_fetch, on_done=_update_ui, root=self)

    def _render_table(self):
        q = self.ent_search.get().strip().lower()
        for row in self.tree.get_children():
            self.tree.delete(row)

        filtered = []
        for pr in self.promotions:
            if q and q not in pr.get("name", "").lower() and q not in pr.get("code", "").lower():
                continue
            filtered.append(pr)

        page_items, start_idx = self.paginator.get_slice(filtered)

        for idx, pr in enumerate(page_items):
            disc_str = f"{pr['discount_percent']}%" if pr.get("discount_percent") else format_rupiah(pr.get("discount_amount", 0))
            self.tree.insert("", "end", iid=str(pr["id"]), values=(
                start_idx + idx + 1,
                pr.get("code", "-"),
                pr.get("name", "-"),
                pr.get("product_name", "Seluruh Produk"),
                pr.get("promo_type", "DIRECT_DISCOUNT"),
                disc_str,
                pr.get("min_purchase_qty", 1),
                format_rupiah(pr.get("min_purchase_amount", 0)),
                "Aktif" if pr.get("is_active", True) else "Nonaktif"
            ))

    def open_add_promo_dialog(self):
        if not self.products:
            try:
                self.products = api_client.get_products(store_id=client_config.get("store_id", 1)) or []
            except Exception:
                self.products = []

        dlg = ctk.CTkToplevel(self)
        dlg.title("Tambah Master Promosi / Diskon")
        dlg.configure(fg_color=BG_MAIN)
        dlg.transient(self)
        dlg.grab_set()

        header_box = ctk.CTkFrame(dlg, fg_color=BG_SURFACE_CARD, corner_radius=0)
        header_box.pack(fill="x")
        tk.Label(header_box, text="TAMBAH PROMOSI & DISKON BARU", font=(FONT_NAME, 13, "bold"), fg=COLOR_PURPLE, bg=BG_SURFACE_CARD).pack(pady=12)

        form = ctk.CTkFrame(dlg, fg_color=BG_SURFACE_CARD, corner_radius=10, border_width=1, border_color=BORDER_DEFAULT)
        form.pack(fill="both", expand=True, padx=20, pady=15)

        # Kode & Nama Promo
        r1 = ctk.CTkFrame(form, fg_color="transparent")
        r1.pack(fill="x", padx=15, pady=(15, 6))
        tk.Label(r1, text="Kode Promo *:", font=(FONT_NAME, 10, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, width=12, anchor="w").pack(side="left")
        ent_code = ctk.CTkEntry(r1, font=(FONT_NAME, 11), fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, border_color=BORDER_DEFAULT, corner_radius=6, height=32)
        ent_code.pack(side="left", fill="x", expand=True, padx=(0, 10))
        attach_focus_lifecycle(ent_code)

        tk.Label(r1, text="Nama Promo *:", font=(FONT_NAME, 10, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, width=12, anchor="w").pack(side="left")
        ent_name = ctk.CTkEntry(r1, font=(FONT_NAME, 11), fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, border_color=BORDER_DEFAULT, corner_radius=6, height=32)
        ent_name.pack(side="left", fill="x", expand=True)
        attach_focus_lifecycle(ent_name)

        # Target Produk & Tipe
        r2 = ctk.CTkFrame(form, fg_color="transparent")
        r2.pack(fill="x", padx=15, pady=6)
        tk.Label(r2, text="Target Produk:", font=(FONT_NAME, 10, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, width=12, anchor="w").pack(side="left")
        prod_vals = ["(Semua Produk / Transaksi)"] + [f"{p['id']} - {p['name']}" for p in self.products]
        cb_prod = ttk.Combobox(r2, values=prod_vals, state="readonly")
        cb_prod.current(0)
        cb_prod.pack(side="left", fill="x", expand=True, padx=(0, 10), ipady=2)

        tk.Label(r2, text="Tipe Promo *:", font=(FONT_NAME, 10, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, width=12, anchor="w").pack(side="left")
        cb_type = ttk.Combobox(r2, values=["DIRECT_DISCOUNT", "BUY_X_GET_Y", "MIN_PURCHASE"], state="readonly")
        cb_type.current(0)
        cb_type.pack(side="left", fill="x", expand=True, ipady=2)

        # Nilai Diskon
        r3 = ctk.CTkFrame(form, fg_color="transparent")
        r3.pack(fill="x", padx=15, pady=6)
        tk.Label(r3, text="Diskon Persen (%):", font=(FONT_NAME, 10, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, width=14, anchor="w").pack(side="left")
        ent_pct = ctk.CTkEntry(r3, font=(FONT_NAME, 11), fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, border_color=BORDER_DEFAULT, corner_radius=6, height=32)
        ent_pct.insert(0, "0")
        ent_pct.pack(side="left", fill="x", expand=True, padx=(0, 10))
        attach_focus_lifecycle(ent_pct)

        tk.Label(r3, text="Diskon Rupiah:", font=(FONT_NAME, 10, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, width=12, anchor="w").pack(side="left")
        ent_amt = ctk.CTkEntry(r3, font=(FONT_NAME, 11), fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, border_color=BORDER_DEFAULT, corner_radius=6, height=32)
        ent_amt.insert(0, "0")
        ent_amt.pack(side="left", fill="x", expand=True)
        attach_focus_lifecycle(ent_amt)

        # Min Qty & Min Belanja
        r4 = ctk.CTkFrame(form, fg_color="transparent")
        r4.pack(fill="x", padx=15, pady=6)
        tk.Label(r4, text="Min Qty (Pcs):", font=(FONT_NAME, 10, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, width=14, anchor="w").pack(side="left")
        ent_qty = ctk.CTkEntry(r4, font=(FONT_NAME, 11), fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, border_color=BORDER_DEFAULT, corner_radius=6, height=32)
        ent_qty.insert(0, "1")
        ent_qty.pack(side="left", fill="x", expand=True, padx=(0, 10))
        attach_focus_lifecycle(ent_qty)

        tk.Label(r4, text="Min Belanja (Rp):", font=(FONT_NAME, 10, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, width=12, anchor="w").pack(side="left")
        ent_min_spend = ctk.CTkEntry(r4, font=(FONT_NAME, 11), fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, border_color=BORDER_DEFAULT, corner_radius=6, height=32)
        ent_min_spend.insert(0, "0")
        ent_min_spend.pack(side="left", fill="x", expand=True)
        attach_focus_lifecycle(ent_min_spend)

        # Legend
        tk.Label(form, text="* Wajib diisi saat menyimpan promosi", font=(FONT_NAME, 9), fg=TEXT_MUTED, bg=BG_SURFACE_CARD).pack(anchor="w", padx=15, pady=(4, 0))

        lbl_loading = tk.Label(form, text="", font=(FONT_NAME, 9, "bold"), fg=COLOR_YELLOW, bg=BG_SURFACE_CARD)
        progress = ttk.Progressbar(form, mode="indeterminate")

        btn_save = create_btn_success(
            form, text="SIMPAN PROMOSI BARU ➔", size="lg"
        )
        btn_save.pack(fill="x", padx=15, pady=(10, 15))

        def _submit_promo():
            try:
                code = ent_code.get().strip()
                name = ent_name.get().strip()
                if not code or not name:
                    raise Exception("Kode dan Nama Promo wajib diisi!")

                prod_id = None
                if cb_prod.current() > 0:
                    prod_id = int(cb_prod.get().split()[0])

                payload = {
                    "code": code,
                    "name": name,
                    "product_id": prod_id,
                    "promo_type": cb_type.get(),
                    "discount_percent": float(ent_pct.get().strip() or "0"),
                    "discount_amount": float(ent_amt.get().strip() or "0"),
                    "min_purchase_qty": int(ent_qty.get().strip() or "1"),
                    "min_purchase_amount": float(ent_min_spend.get().strip() or "0"),
                    "is_active": True
                }
            except Exception as e:
                messagebox.showerror("Gagal", str(e), parent=dlg)
                return

            btn_save.configure(state="disabled", text="⏳ Menyimpan Promosi...")
            ent_code.configure(state="disabled")
            ent_name.configure(state="disabled")
            ent_pct.configure(state="disabled")
            ent_amt.configure(state="disabled")
            ent_qty.configure(state="disabled")
            ent_min_spend.configure(state="disabled")
            lbl_loading.configure(text="Sedang mendaftarkan skema promosi...")
            lbl_loading.pack(fill="x", padx=15, pady=(0, 4), before=btn_save)
            progress.pack(fill="x", padx=15, pady=(0, 10), before=btn_save)
            progress.start(10)

            def _task():
                return api_client.create_promotion(payload)

            def _on_done(res):
                if not dlg.winfo_exists():
                    return
                progress.stop()
                messagebox.showinfo("Sukses", f"Promosi '{name}' berhasil didaftarkan!", parent=dlg)
                dlg.destroy()
                self.load_data()

            def _on_err(err):
                if not dlg.winfo_exists():
                    return
                progress.stop()
                progress.pack_forget()
                lbl_loading.pack_forget()
                btn_save.configure(state="normal", text="SIMPAN PROMOSI BARU ->")
                ent_code.configure(state="normal")
                ent_name.configure(state="normal")
                ent_pct.configure(state="normal")
                ent_amt.configure(state="normal")
                ent_qty.configure(state="normal")
                ent_min_spend.configure(state="normal")
                messagebox.showerror("Gagal", str(err), parent=dlg)

            run_in_background(_task, on_done=_on_done, on_error=_on_err, root=dlg)

        btn_save.configure(command=_submit_promo)
        center_window(dlg, 560, 460, self.winfo_toplevel())

    def _delete_selected_promo(self):
        selected = self.tree.selection()
        if not selected:
            messagebox.showinfo("Pilih Promo", "Pilih promosi yang ingin dihapus!", parent=self)
            return

        promo_id = int(selected[0])
        promo = next((pr for pr in self.promotions if pr["id"] == promo_id), None)
        promo_name = promo["name"] if promo else f"ID {promo_id}"

        if messagebox.askyesno("Konfirmasi Hapus", f"Anda yakin ingin menghapus promosi '{promo_name}'?", parent=self):
            try:
                api_client.delete_promotion(promo_id)
                messagebox.showinfo("Sukses", f"Promosi '{promo_name}' berhasil dihapus.", parent=self)
                self.load_data()
            except Exception as e:
                messagebox.showerror("Gagal", str(e), parent=self)
