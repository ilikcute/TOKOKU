import tkinter as tk
from tkinter import ttk, messagebox
import customtkinter as ctk
from datetime import date

from desktop.styles import (
    BG_MAIN, BG_SURFACE, BG_CARD, BG_INPUT, BG_SURFACE_CARD, BG_INPUT_FIELD, BG_INPUT_MUTED,
    TEXT_PRIMARY, TEXT_SECONDARY, TEXT_MUTED, TEXT_PLACEHOLDER, TEXT_ON_DARK,
    BORDER_DEFAULT, BORDER_FOCUS,
    COLOR_BLUE, COLOR_CYAN, COLOR_GREEN, COLOR_GREEN_HOVER, COLOR_YELLOW,
    COLOR_RED, COLOR_RED_HOVER, COLOR_PURPLE, COLOR_PURPLE_HOVER,
    FONT_TITLE, FONT_SUBTITLE, FONT_BOLD, FONT_REGULAR, FONT_SMALL,
    FONT_NAME, format_rupiah, center_window, attach_focus_lifecycle
)
from desktop.api_client import api_client, run_in_background
from desktop.config import client_config
from desktop.views.receipt_dialog import ReceiptDialog
from desktop.views.pagination_helper import TablePaginator
from desktop.views.button_helper import (
    create_btn_primary, create_btn_success, create_btn_danger,
    create_btn_secondary, create_btn_outline
)


class ProcurementReturnView(tk.Frame):
    """
    Halaman Terpisah: Retur Pembelian ke Supplier (Purchase Return)
    Fitur:
    - Input & Verifikasi Retur Barang Cacat/Expired (Memotong Saldo Stok Toko)
    - Filter Supplier & Pencarian Cepat
    - Rujukan BPB / Retur Langsung
    - Cetak Nota Retur Pembelian
    - Detail Dokumen Retur
    - Tabel Interaktif dengan Pagination
    """
    def __init__(self, parent, main_app):
        super().__init__(parent, bg=BG_MAIN)
        self.main_app = main_app

        self.suppliers = []
        self.products = []
        self.gr_list = []
        self.ret_list = []

        self._build_ui()

    def _build_ui(self):
        container = tk.Frame(self, bg=BG_MAIN, padx=15, pady=12)
        container.pack(fill="both", expand=True)

        # 1. Header Title Card
        header_card = ctk.CTkFrame(container, fg_color=BG_SURFACE, corner_radius=10, border_width=1, border_color="#334155")
        header_card.pack(fill="x", pady=(0, 10))

        head_row = tk.Frame(header_card, bg=BG_SURFACE, padx=15, pady=10)
        head_row.pack(fill="x")

        tk.Label(
            head_row,
            text="↩️ RETUR PEMBELIAN KE SUPPLIER (PURCHASE RETURN)",
            font=(FONT_NAME, 13, "bold"),
            fg=COLOR_CYAN,
            bg=BG_SURFACE
        ).pack(side="left")

        btn_refresh = create_btn_secondary(
            head_row, text="🔄 Refresh Data", command=self.load_data
        )
        btn_refresh.pack(side="right")

        # 2. Main Content Card
        main_card = ctk.CTkFrame(container, fg_color=BG_SURFACE_CARD, corner_radius=10, border_width=1, border_color=BORDER_DEFAULT)
        main_card.pack(fill="both", expand=True)

        f = main_card

        # Info Box
        info = tk.Frame(f, bg="#7f1d1d", padx=12, pady=6)
        info.pack(fill="x", padx=12, pady=(10, 0))
        tk.Label(
            info,
            text="⚡ Retur Pembelian: Jika ada barang cacat/rusak/expired saat penerimaan, proses retur ini OTOMATIS MENGURANGI STOK & mencatat riwayat retur.",
            font=(FONT_NAME, 9, "bold"),
            fg="#fecaca",
            bg="#7f1d1d"
        ).pack(anchor="w")

        # Toolbar
        tb = tk.Frame(f, bg=BG_SURFACE_CARD, padx=12, pady=10)
        tb.pack(fill="x")

        tk.Label(tb, text="🏢 Supplier:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left", padx=(0, 4))
        self.cb_ret_supp_filter = ttk.Combobox(tb, values=["Semua Supplier"], state="readonly", width=18)
        self.cb_ret_supp_filter.current(0)
        self.cb_ret_supp_filter.pack(side="left", padx=(0, 8), ipady=2)
        self.cb_ret_supp_filter.bind("<<ComboboxSelected>>", lambda e: self._render_ret())

        tk.Label(tb, text="Cari:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left", padx=(0, 4))
        self.ent_search_ret = ctk.CTkEntry(
            tb, placeholder_text="No. Retur / Alasan / Supplier...", font=(FONT_NAME, 9),
            fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, placeholder_text_color=TEXT_PLACEHOLDER,
            border_color=BORDER_DEFAULT, corner_radius=6, height=28, width=170
        )
        self.ent_search_ret.pack(side="left", padx=(0, 8))
        self.ent_search_ret.bind("<KeyRelease>", lambda e: self._render_ret())
        attach_focus_lifecycle(self.ent_search_ret)

        btn_reset_ret = create_btn_outline(tb, text="↺ Reset", command=self._reset_ret_filters)
        btn_reset_ret.pack(side="left", padx=(0, 10))

        btn_add = create_btn_danger(
            tb, text="📤 Proses Retur", command=self.open_add_ret_dialog
        )
        btn_add.pack(side="left", padx=3)

        btn_view = create_btn_primary(
            tb, text="🔍 Detail Retur", command=self.view_selected_ret_details
        )
        btn_view.pack(side="left", padx=3)

        btn_print = create_btn_secondary(
            tb, text="🖨️ Cetak Retur", command=self.print_selected_ret
        )
        btn_print.pack(side="left", padx=3)

        # Table
        tbl_box = tk.Frame(f, bg=BG_SURFACE_CARD)
        tbl_box.pack(fill="both", expand=True, padx=12, pady=4)

        cols = ("no", "return_no", "supplier", "return_date", "total", "reason", "processed_by", "notes")
        self.tree_ret = ttk.Treeview(tbl_box, columns=cols, show="headings", height=12)
        self.tree_ret.heading("no", text="No.")
        self.tree_ret.heading("return_no", text="Nomor Retur")
        self.tree_ret.heading("supplier", text="Supplier")
        self.tree_ret.heading("return_date", text="Tgl Retur")
        self.tree_ret.heading("total", text="Total Nilai Retur")
        self.tree_ret.heading("reason", text="Alasan Retur")
        self.tree_ret.heading("processed_by", text="Petugas Retur")
        self.tree_ret.heading("notes", text="Catatan")

        self.tree_ret.column("no", width=35, anchor="center")
        self.tree_ret.column("return_no", width=130, anchor="center")
        self.tree_ret.column("supplier", width=180, anchor="w")
        self.tree_ret.column("return_date", width=95, anchor="center")
        self.tree_ret.column("total", width=130, anchor="e")
        self.tree_ret.column("reason", width=170, anchor="w")
        self.tree_ret.column("processed_by", width=120, anchor="w")
        self.tree_ret.column("notes", width=180, anchor="w")

        sb = ttk.Scrollbar(tbl_box, orient="vertical", command=self.tree_ret.yview)
        self.tree_ret.configure(yscrollcommand=sb.set)
        self.tree_ret.pack(fill="both", expand=True, side="left")
        sb.pack(fill="y", side="right")

        self.tree_ret.bind("<Double-1>", lambda e: self.view_selected_ret_details())

        # Pagination
        self.paginator_ret = TablePaginator(f, self._render_ret, page_size=15, bg=BG_SURFACE_CARD, fg=TEXT_PRIMARY)
        self.paginator_ret.pack(fill="x", side="bottom", padx=12, pady=(0, 8))

    def _reset_ret_filters(self):
        self.cb_ret_supp_filter.set("Semua Supplier")
        self.ent_search_ret.delete(0, "end")
        self._render_ret()

    def _render_ret(self):
        for row in self.tree_ret.get_children():
            self.tree_ret.delete(row)

        supp_flt = self.cb_ret_supp_filter.get()
        q = self.ent_search_ret.get().strip().lower()

        filtered = []
        for r in self.ret_list:
            if supp_flt and supp_flt != "Semua Supplier" and r.get("supplier_name") != supp_flt:
                continue
            if q:
                ret_no = str(r.get("return_no", "")).lower()
                supp = str(r.get("supplier_name", "")).lower()
                rsn = str(r.get("reason", "")).lower()
                notes = str(r.get("notes", "")).lower()
                if q not in ret_no and q not in supp and q not in rsn and q not in notes:
                    continue
            filtered.append(r)

        page_items, start_idx = self.paginator_ret.get_slice(filtered)
        for idx, r in enumerate(page_items):
            self.tree_ret.insert("", "end", iid=str(r["id"]), values=(
                start_idx + idx + 1,
                r["return_no"],
                r.get("supplier_name", "-"),
                r["return_date"],
                format_rupiah(r["total_amount"]),
                r.get("reason", "-"),
                r.get("processed_by", "-"),
                r.get("notes", "-")
            ))

    def load_data(self):
        """Memuat data Retur, Supplier, Produk, dan BPB dari backend API"""
        def _task():
            store_id = client_config.get("store_id", 1)
            ret_data = api_client.get_purchase_returns(store_id=store_id) or []
            supp_data = api_client.get_suppliers() or []
            prod_data = api_client.get_products() or []
            gr_data = api_client.get_goods_receipts(store_id=store_id) or []
            return ret_data, supp_data, prod_data, gr_data

        def _on_done(result):
            if not self.winfo_exists():
                return
            ret_data, supp_data, prod_data, gr_data = result
            self.ret_list = ret_data
            self.suppliers = supp_data
            self.products = prod_data
            self.gr_list = gr_data

            supp_names = ["Semua Supplier"] + [s["name"] for s in supp_data if s.get("name")]
            self.cb_ret_supp_filter.configure(values=supp_names)
            if self.cb_ret_supp_filter.get() not in supp_names:
                self.cb_ret_supp_filter.set("Semua Supplier")

            self._render_ret()

        def _on_err(err):
            if self.winfo_exists():
                messagebox.showerror("Error", f"Gagal memuat data Retur Pembelian: {err}", parent=self)

        run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)

    def open_add_ret_dialog(self):
        dlg = tk.Toplevel(self)
        dlg.title("Retur Pembelian Barang ke Supplier")
        dlg.geometry("940x670")
        dlg.minsize(860, 560)
        dlg.resizable(True, True)
        dlg.configure(bg="#004d40")
        try:
            dlg.grab_set()
        except Exception:
            pass
        center_window(dlg, 940, 670, getattr(self, "main_app", None) or self.winfo_toplevel())

        # 1. HEADER
        header = tk.Frame(dlg, bg="#004d40", height=65, padx=20, pady=10)
        header.pack(fill="x", side="top")

        lbl_badge = tk.Label(
            header, text="📤", font=(FONT_NAME, 18),
            bg="#00b4d8", fg="#004d40", width=2, height=1, relief="solid", bd=1
        )
        lbl_badge.pack(side="left", padx=(0, 14))

        title_box = tk.Frame(header, bg="#004d40")
        title_box.pack(side="left", fill="y")

        tk.Label(
            title_box, text="Retur Pembelian Barang ke Supplier",
            font=(FONT_NAME, 15, "bold"), fg="#38bdf8", bg="#004d40"
        ).pack(anchor="w")

        tk.Label(
            title_box, text="Pengembalian Barang Rusak/Expired & Pengurangan Stok Gudang",
            font=(FONT_NAME, 9), fg="#94a3b8", bg="#004d40"
        ).pack(anchor="w")

        # 2. MAIN CARD CONTAINER
        card = tk.Frame(dlg, bg="#ffffff", padx=20, pady=15, relief="solid", bd=1)
        card.pack(fill="both", expand=True, padx=16, pady=(12, 10))

        # Row 1: Supplier & Alasan
        r1 = tk.Frame(card, bg="#ffffff")
        r1.pack(fill="x", pady=(0, 6))

        tk.Label(r1, text="Pilih Supplier *", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#ffffff").pack(side="left")
        s_vals = [f"{s['id']} - {s['name']}" for s in self.suppliers]
        cb_supp = ttk.Combobox(r1, values=s_vals, state="readonly", width=28)
        if s_vals: cb_supp.current(0)
        cb_supp.pack(side="left", padx=(6, 15), ipady=2)

        def _refresh_ret_product_list():
            selected_supp_id = None
            if cb_supp.get():
                selected_supp_id = int(cb_supp.get().split()[0])

            if selected_supp_id:
                filtered_prods = [p for p in self.products if p.get("supplier_id") == selected_supp_id]
            else:
                filtered_prods = self.products

            if filtered_prods:
                p_vals = [f"{p['id']} - {p['name']}" for p in filtered_prods]
                cb_prod.configure(values=p_vals, state="readonly")
                cb_prod.current(0)
                btn_add_line.configure(state="normal")
                _on_ret_prod_change()
            else:
                cb_prod.configure(values=["(Tidak ada produk untuk supplier ini)"], state="disabled")
                cb_prod.set("(Tidak ada produk untuk supplier ini)")
                lbl_ret_prod_supp.configure(text="Pemasok: Tidak ditemukan")
                btn_add_line.configure(state="disabled")

        def _on_supp_change(e=None):
            if 'cb_prod' in locals():
                _refresh_ret_product_list()
        cb_supp.bind("<<ComboboxSelected>>", _on_supp_change)

        tk.Label(r1, text="Alasan Retur *", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#ffffff").pack(side="left")
        cb_reason = ttk.Combobox(r1, values=["Barang Rusak / Cacat Pabrik", "Barang Kadaluarsa / Expired", "Barang Tidak Sesuai Pesanan", "Kemasan Bocor / Pecah"], state="readonly", width=25)
        cb_supp.pack(side="left", padx=(6, 0), ipady=2)

        # Row 2: Alasan Retur Umum
        r2 = tk.Frame(card, bg="#ffffff")
        r2.pack(fill="x", pady=(0, 6))

        tk.Label(r2, text="Alasan Utama *:", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#ffffff").pack(side="left")
        reasons = ["Barang Rusak / Cacat Pabrik", "Kemasan Pecah / Bocor", "Mendekati / Lewat Tanggal Kadaluarsa (Expired)", "Barang Tidak Sesuai Pesanan", "Lain-lain"]
        cb_reason = ttk.Combobox(r2, values=reasons, state="readonly", width=38)
        cb_reason.current(0)
        cb_reason.pack(side="left", padx=(6, 0), ipady=2)

        # Row 3: Product Selector Frame
        prod_box = tk.Frame(card, bg="#f8fafc", padx=12, pady=8, relief="solid", bd=1)
        prod_box.pack(fill="x", pady=(0, 6))

        pr_r1 = tk.Frame(prod_box, bg="#f8fafc")
        pr_r1.pack(fill="x", pady=(0, 4))

        tk.Label(pr_r1, text="Pilih Produk *:", font=(FONT_NAME, 9, "bold"), fg="#1e293b", bg="#f8fafc").pack(side="left")
        p_vals = [f"{p['id']} - {p['name']}" for p in self.products]
        cb_prod = ttk.Combobox(pr_r1, values=p_vals, state="readonly", width=36)
        if p_vals: cb_prod.current(0)
        cb_prod.pack(side="left", padx=(6, 10), ipady=2)

        lbl_unit = tk.Label(pr_r1, text="PCS", font=(FONT_NAME, 9, "bold"), fg="#475569", bg="#f8fafc")
        lbl_unit.pack(side="left")

        pr_r2 = tk.Frame(prod_box, bg="#f8fafc")
        pr_r2.pack(fill="x")

        tk.Label(pr_r2, text="Qty Retur *:", font=(FONT_NAME, 9, "bold"), fg="#1e293b", bg="#f8fafc").pack(side="left")
        ent_qty = tk.Entry(pr_r2, font=(FONT_NAME, 10), bg="#ffffff", fg="#0f172a", relief="solid", bd=1, highlightthickness=1, highlightcolor="#0284c7", width=8)
        ent_qty.insert(0, "5")
        ent_qty.pack(side="left", padx=(6, 10), ipady=3)

        tk.Label(pr_r2, text="Harga Beli (Rp) *:", font=(FONT_NAME, 9, "bold"), fg="#1e293b", bg="#f8fafc").pack(side="left")
        ent_price = tk.Entry(pr_r2, font=(FONT_NAME, 10), bg="#ffffff", fg="#0f172a", relief="solid", bd=1, highlightthickness=1, highlightcolor="#0284c7", width=12)
        ent_price.insert(0, "0")
        ent_price.pack(side="left", padx=(6, 10), ipady=3)

        tk.Label(pr_r2, text="Ket. Barang:", font=(FONT_NAME, 9, "bold"), fg="#1e293b", bg="#f8fafc").pack(side="left")
        ent_item_reason = tk.Entry(pr_r2, font=(FONT_NAME, 10), bg="#ffffff", fg="#0f172a", relief="solid", bd=1, highlightthickness=1, highlightcolor="#0284c7", width=18)
        ent_item_reason.insert(0, "Kemasan Rusak")
        ent_item_reason.pack(side="left", padx=(6, 10), ipady=3)

        def _on_prod_select(e=None):
            if cb_prod.get() and not cb_prod.get().startswith("("):
                p_id = int(cb_prod.get().split()[0])
                prod = next((p for p in self.products if p["id"] == p_id), None)
                if prod:
                    ent_price.delete(0, "end")
                    ent_price.insert(0, str(int(prod.get("buy_price", 0))))
                    lbl_unit.configure(text=prod.get("unit", "PCS"))

        cb_prod.bind("<<ComboboxSelected>>", _on_prod_select)
        if p_vals: _on_prod_select()

        ret_items_data = []

        def _on_gr_selected(e=None):
            if cb_gr_ref.current() > 0:
                gr_id = int(cb_gr_ref.get().split()[0])
                gr = next((g for g in self.gr_list if g["id"] == gr_id), None)
                if gr:
                    for idx_s, s in enumerate(self.suppliers):
                        if s["id"] == gr.get("supplier_id"):
                            cb_supp.current(idx_s)
                            break
                    ret_items_data.clear()
                    for it in gr.get("items", []):
                        ret_items_data.append({
                            "product_id": it["product_id"],
                            "name": it["product_name"],
                            "unit": it["unit"],
                            "qty": 1,
                            "buy_price": it["buy_price"],
                            "subtotal": 1 * it["buy_price"],
                            "reason": cb_reason.get()
                        })
                    _refresh_ret_table()

        cb_gr_ref.bind("<<ComboboxSelected>>", _on_gr_selected)

        def _add_ret_item():
            if not cb_prod.get() or cb_prod.get().startswith("("): return
            p_id = int(cb_prod.get().split()[0])
            prod = next((p for p in self.products if p["id"] == p_id), None)
            if not prod: return
            try:
                q = int(ent_qty.get().strip())
                prc = float(ent_price.get().strip())
                if q <= 0 or prc < 0: raise Exception()
            except Exception:
                messagebox.showerror("Error", "Qty harus > 0 dan Harga Beli valid!", parent=dlg)
                return

            sub = q * prc
            reason = ent_item_reason.get().strip() or cb_reason.get()
            existing = next((it for it in ret_items_data if it["product_id"] == p_id), None)
            if existing:
                existing["qty"] += q
                existing["buy_price"] = prc
                existing["subtotal"] = existing["qty"] * prc
                existing["reason"] = reason
            else:
                ret_items_data.append({
                    "product_id": p_id,
                    "name": prod["name"],
                    "unit": prod.get("unit", "PCS"),
                    "qty": q,
                    "buy_price": prc,
                    "subtotal": sub,
                    "reason": reason
                })
            _refresh_ret_table()

        btn_add_itm = tk.Button(
            pr_r2, text="+ Tambahkan ke Retur", font=(FONT_NAME, 9, "bold"),
            bg="#dc2626", fg="#ffffff", activebackground="#b91c1c", activeforeground="#ffffff",
            relief="flat", cursor="hand2", padx=12, pady=3, command=_add_ret_item
        )
        btn_add_itm.pack(side="right")

        # Table of Retur items with Scrollbar
        tbl_frame = tk.Frame(card, bg="#ffffff")
        tbl_frame.pack(fill="both", expand=True, pady=(2, 4))

        cols = ("no", "name", "qty", "buy_price", "subtotal", "reason")
        tree_ret_items = ttk.Treeview(tbl_frame, columns=cols, show="headings", height=5)
        tree_ret_items.heading("no", text="No.")
        tree_ret_items.heading("name", text="Nama Produk")
        tree_ret_items.heading("qty", text="Qty Retur")
        tree_ret_items.heading("buy_price", text="Harga Satuan")
        tree_ret_items.heading("subtotal", text="Total Nilai (Rp)")
        tree_ret_items.heading("reason", text="Alasan / Kerusakan")

        tree_ret_items.column("no", width=35, minwidth=35, anchor="center")
        tree_ret_items.column("name", width=220, minwidth=160, anchor="w")
        tree_ret_items.column("qty", width=90, minwidth=75, anchor="center")
        tree_ret_items.column("buy_price", width=110, minwidth=90, anchor="e")
        tree_ret_items.column("subtotal", width=130, minwidth=100, anchor="e")
        tree_ret_items.column("reason", width=160, minwidth=120, anchor="w")

        sb_ret_y = ttk.Scrollbar(tbl_frame, orient="vertical", command=tree_ret_items.yview)
        tree_ret_items.configure(yscrollcommand=sb_ret_y.set)
        tree_ret_items.pack(side="left", fill="both", expand=True)
        sb_ret_y.pack(side="right", fill="y")

        def _remove_ret_item():
            sel = tree_ret_items.selection()
            if sel:
                idx = int(sel[0])
                if 0 <= idx < len(ret_items_data):
                    del ret_items_data[idx]
                    _refresh_ret_table()

        tbl_ctrl = tk.Frame(card, bg="#ffffff")
        tbl_ctrl.pack(fill="x", pady=(2, 2))

        btn_del_item = tk.Button(
            tbl_ctrl, text="🗑️ Hapus Baris Terpilih", font=(FONT_NAME, 8),
            bg="#f1f5f9", fg="#dc2626", relief="flat", cursor="hand2",
            command=_remove_ret_item
        )
        btn_del_item.pack(side="left")

        lbl_loading = tk.Label(tbl_ctrl, text="", font=(FONT_NAME, 9, "bold"), fg=COLOR_YELLOW, bg="#ffffff")
        lbl_loading.pack(side="left", padx=10)

        lbl_total = tk.Label(tbl_ctrl, text="Total Nilai Retur: Rp 0", font=(FONT_NAME, 10, "bold"), fg="#0f172a", bg="#ffffff")
        lbl_total.pack(side="right")

        def _refresh_ret_table():
            for r in tree_ret_items.get_children():
                tree_ret_items.delete(r)
            tot = 0.0
            for idx, it in enumerate(ret_items_data):
                tot += it["subtotal"]
                tree_ret_items.insert("", "end", iid=str(idx), values=(
                    idx + 1, it["name"], f"{it['qty']} {it['unit']}",
                    format_rupiah(it["buy_price"]), format_rupiah(it["subtotal"]),
                    it["reason"]
                ))
            lbl_total.configure(text=f"Total Nilai Retur: {format_rupiah(tot)}")

        def _submit_ret():
            if not ret_items_data:
                messagebox.showwarning("Peringatan", "Daftar barang yang diretur masih kosong!", parent=dlg)
                return
            if not cb_supp.get():
                messagebox.showerror("Error", "Pilih Supplier!", parent=dlg)
                return

            supp_id = int(cb_supp.get().split()[0])
            gr_id = int(cb_gr_ref.get().split()[0]) if cb_gr_ref.current() > 0 else None

            payload = {
                "store_id": client_config.get("store_id", 1),
                "supplier_id": supp_id,
                "receipt_id": gr_id,
                "reason": cb_reason.get(),
                "notes": f"Retur Pembelian: {cb_reason.get()}",
                "items": [
                    {
                        "product_id": it["product_id"],
                        "return_qty": it["qty"],
                        "buy_price": it["buy_price"],
                        "reason": it["reason"]
                    } for it in ret_items_data
                ]
            }

            btn_save_ret.configure(state="disabled", text="Memproses Retur...")
            lbl_loading.configure(text="Sedang memotong saldo ProductStock & mencatat Retur...")

            def _task(): return api_client.create_purchase_return(payload)

            def _on_done(res):
                if not dlg.winfo_exists(): return
                messagebox.showinfo("Sukses", res["message"], parent=dlg)
                dlg.destroy()
                self.load_data()

            def _on_err(err):
                if not dlg.winfo_exists(): return
                lbl_loading.configure(text="")
                btn_save_ret.configure(state="normal", text="Proses Retur Pembelian")
                messagebox.showerror("Gagal", str(err), parent=dlg)

            run_in_background(_task, on_done=_on_done, on_error=_on_err, root=dlg)

        btn_save_ret.configure(command=_submit_ret)
        center_window(dlg, 940, 670, getattr(self, "main_app", None) or self.winfo_toplevel())

    def print_selected_ret(self, target_ret=None):
        if target_ret:
            ret = target_ret
        else:
            sel = self.tree_ret.selection()
            if not sel:
                messagebox.showinfo("Pilih Retur", "Pilih baris Retur Pembelian yang ingin dicetak!", parent=self)
                return
            ret = next((r for r in self.ret_list if r["id"] == int(sel[0])), None)
            if not ret: return

        txt = f"==================================================\n"
        txt += f"        NOTA RETUR PEMBELIAN KE SUPPLIER          \n"
        txt += f"==================================================\n"
        txt += f"Nomor Retur   : {ret.get('return_no', '-')}\n"
        txt += f"Tanggal Retur : {ret.get('return_date', '-')}\n"
        txt += f"Supplier      : {ret.get('supplier_name', '-')}\n"
        txt += f"Alasan        : {ret.get('reason', '-')}\n"
        txt += f"Petugas       : {ret.get('processed_by', '-')}\n"
        txt += "-" * 50 + "\n"
        txt += f"{'PRODUK':<22} {'QTY':>6} {'HARGA':>10} {'SUBTOTAL':>10}\n"
        txt += "-" * 50 + "\n"
        for it in ret.get("items", []):
            qty_str = f"{it.get('return_qty', 0)} {it.get('unit', '')}".strip()
            txt += f"{it.get('product_name', '-')[:20]:<22} {qty_str:>6} {it.get('buy_price', 0):>10,.0f} {it.get('subtotal', 0):>10,.0f}\n"
        txt += "-" * 50 + "\n"
        txt += f"TOTAL RETUR   : {format_rupiah(ret.get('total_amount', 0))}\n"
        txt += "==================================================\n"
        txt += "Barang telah dipotong dari stok toko.\n"
        ReceiptDialog(self, f"Nota Retur {ret.get('return_no', '-')}", txt)

    def view_selected_ret_details(self):
        sel = self.tree_ret.selection()
        if not sel:
            messagebox.showinfo("Pilih Retur", "Pilih baris Retur Pembelian yang ingin dilihat detailnya!", parent=self)
            return
        ret = next((r for r in self.ret_list if r["id"] == int(sel[0])), None)
        if not ret: return
        self.open_view_ret_detail_dialog(ret)

    def open_view_ret_detail_dialog(self, ret):
        dlg = tk.Toplevel(self)
        dlg.title(f"Detail Retur Pembelian - {ret.get('return_no', '-')}")
        dlg.geometry("980x680")
        dlg.minsize(900, 600)
        dlg.resizable(True, True)
        dlg.configure(bg="#004d40")
        try:
            dlg.grab_set()
        except Exception:
            pass
        center_window(dlg, 980, 680, getattr(self, "main_app", None) or self.winfo_toplevel())

        # 1. HEADER
        header = tk.Frame(dlg, bg="#004d40", height=60, padx=20, pady=10)
        header.pack(fill="x", side="top")

        lbl_badge = tk.Label(
            header, text="↩️", font=(FONT_NAME, 18),
            bg="#00b4d8", fg="#004d40", width=2, height=1, relief="solid", bd=1
        )
        lbl_badge.pack(side="left", padx=(0, 14))

        title_box = tk.Frame(header, bg="#004d40")
        title_box.pack(side="left", fill="y")

        tk.Label(
            title_box, text=f"Detail Retur Pembelian: {ret.get('return_no', '-')}",
            font=(FONT_NAME, 15, "bold"), fg="#38bdf8", bg="#004d40"
        ).pack(anchor="w")

        tk.Label(
            title_box, text="Rincian Dokumen Pengembalian Barang Rusak/Expired ke Supplier Mitra",
            font=(FONT_NAME, 9), fg="#94a3b8", bg="#004d40"
        ).pack(anchor="w")

        def _toggle_maximize():
            try:
                if dlg.state() == "zoomed":
                    dlg.state("normal")
                    btn_max.configure(text="🗖 Maximize")
                else:
                    dlg.state("zoomed")
                    btn_max.configure(text="🗗 Restore")
            except Exception:
                pass

        btn_max = tk.Button(
            header, text="🗖 Maximize", font=(FONT_NAME, 9, "bold"),
            bg="#0f766e", fg="#ffffff", activebackground="#115e59", activeforeground="#ffffff",
            relief="flat", cursor="hand2", padx=10, pady=4, command=_toggle_maximize
        )
        btn_max.pack(side="right", padx=(10, 0))

        def _on_dlg_configure(event=None):
            try:
                if dlg.state() == "zoomed":
                    btn_max.configure(text="🗗 Restore")
                else:
                    btn_max.configure(text="🗖 Maximize")
            except Exception:
                pass
        dlg.bind("<Configure>", _on_dlg_configure)

        # 2. BOTTOM ACTION BUTTONS
        bottom_bar = tk.Frame(dlg, bg="#004d40", padx=16, pady=10)
        bottom_bar.pack(fill="x", side="bottom")

        btn_close = tk.Button(
            bottom_bar, text="Tutup", font=(FONT_NAME, 10, "bold"),
            bg="#64748b", fg="#ffffff", activebackground="#475569", activeforeground="#ffffff",
            relief="flat", cursor="hand2", padx=18, pady=6, command=dlg.destroy
        )
        btn_close.pack(side="right")

        btn_print_inside = tk.Button(
            bottom_bar, text="🖨️ Cetak Nota Retur", font=(FONT_NAME, 10, "bold"),
            bg="#0284c7", fg="#ffffff", activebackground="#0369a1", activeforeground="#ffffff",
            relief="flat", cursor="hand2", padx=18, pady=6, command=lambda: self.print_selected_ret(ret)
        )
        btn_print_inside.pack(side="right", padx=(0, 10))

        # 3. MAIN CARD CONTAINER
        card = tk.Frame(dlg, bg="#ffffff", padx=18, pady=14, relief="solid", bd=1)
        card.pack(fill="both", expand=True, padx=14, pady=(8, 8))

        # Info Frame (3 columns grid)
        info_frame = tk.Frame(card, bg="#f8fafc", padx=16, pady=12, relief="solid", bd=1)
        info_frame.pack(fill="x", pady=(0, 10))

        info_frame.columnconfigure(0, weight=1)
        info_frame.columnconfigure(1, weight=1)
        info_frame.columnconfigure(2, weight=1)

        # Column 1: Nomor Retur, Tgl Retur, Alasan
        col1 = tk.Frame(info_frame, bg="#f8fafc")
        col1.grid(row=0, column=0, sticky="nsew", padx=(0, 14))

        c1_r1 = tk.Frame(col1, bg="#f8fafc")
        c1_r1.pack(fill="x", pady=2)
        tk.Label(c1_r1, text="Nomor Retur:", font=(FONT_NAME, 9, "bold"), fg="#475569", bg="#f8fafc", width=11, anchor="w").pack(side="left")
        tk.Label(c1_r1, text=ret.get("return_no", "-"), font=(FONT_NAME, 10, "bold"), fg="#0f172a", bg="#f8fafc", anchor="w").pack(side="left")

        c1_r2 = tk.Frame(col1, bg="#f8fafc")
        c1_r2.pack(fill="x", pady=2)
        tk.Label(c1_r2, text="Tgl Retur:", font=(FONT_NAME, 9, "bold"), fg="#475569", bg="#f8fafc", width=11, anchor="w").pack(side="left")
        tk.Label(c1_r2, text=ret.get("return_date", "-"), font=(FONT_NAME, 9), fg="#1e293b", bg="#f8fafc", anchor="w").pack(side="left")

        c1_r3 = tk.Frame(col1, bg="#f8fafc")
        c1_r3.pack(fill="x", pady=2)
        tk.Label(c1_r3, text="Alasan:", font=(FONT_NAME, 9, "bold"), fg="#475569", bg="#f8fafc", width=11, anchor="w").pack(side="left")
        tk.Label(c1_r3, text=ret.get("reason", "-"), font=(FONT_NAME, 9), fg="#1e293b", bg="#f8fafc", anchor="w").pack(side="left")

        # Column 2: Supplier, Petugas, Catatan
        col2 = tk.Frame(info_frame, bg="#f8fafc")
        col2.grid(row=0, column=1, sticky="nsew", padx=(0, 14))

        c2_r1 = tk.Frame(col2, bg="#f8fafc")
        c2_r1.pack(fill="x", pady=2)
        tk.Label(c2_r1, text="Supplier:", font=(FONT_NAME, 9, "bold"), fg="#475569", bg="#f8fafc", width=11, anchor="w").pack(side="left")
        tk.Label(c2_r1, text=ret.get("supplier_name", "-"), font=(FONT_NAME, 10, "bold"), fg="#0f172a", bg="#f8fafc", anchor="w").pack(side="left")

        c2_r2 = tk.Frame(col2, bg="#f8fafc")
        c2_r2.pack(fill="x", pady=2)
        tk.Label(c2_r2, text="Petugas:", font=(FONT_NAME, 9, "bold"), fg="#475569", bg="#f8fafc", width=11, anchor="w").pack(side="left")
        tk.Label(c2_r2, text=ret.get("processed_by", "-"), font=(FONT_NAME, 9), fg="#1e293b", bg="#f8fafc", anchor="w").pack(side="left")

        c2_r3 = tk.Frame(col2, bg="#f8fafc")
        c2_r3.pack(fill="x", pady=2)
        tk.Label(c2_r3, text="Catatan:", font=(FONT_NAME, 9, "bold"), fg="#475569", bg="#f8fafc", width=11, anchor="w").pack(side="left")
        tk.Label(c2_r3, text=ret.get("notes", "-"), font=(FONT_NAME, 9, "italic"), fg="#64748b", bg="#f8fafc", anchor="w").pack(side="left")

        # Column 3: Status / Info Badge
        col3 = tk.Frame(info_frame, bg="#f8fafc")
        col3.grid(row=0, column=2, sticky="nsew")

        c3_r1 = tk.Frame(col3, bg="#f8fafc")
        c3_r1.pack(fill="x", pady=2)
        tk.Label(c3_r1, text="Status:", font=(FONT_NAME, 9, "bold"), fg="#475569", bg="#f8fafc", width=11, anchor="w").pack(side="left")
        tk.Label(
            c3_r1, text="  SELESAI (DIPOTONG STOK)  ",
            font=(FONT_NAME, 9, "bold"), fg="#dc2626", bg="#fee2e2", relief="solid", bd=1, padx=6, pady=2
        ).pack(side="left")

        # Rekapan Summary Box
        items = ret.get("items", [])
        total_items_count = len(items)
        total_qty = sum(int(it.get("return_qty", 0) or 0) for it in items)
        unit_counts = {}
        for it in items:
            u = it.get("unit", "PCS")
            unit_counts[u] = unit_counts.get(u, 0) + int(it.get("return_qty", 0) or 0)
        unit_summary_str = ", ".join([f"{qty} {u}" for u, qty in unit_counts.items()]) if unit_counts else f"{total_qty} Unit"

        recap_box = tk.Frame(card, bg="#fef2f2", padx=14, pady=8, relief="solid", bd=1)
        recap_box.pack(fill="x", pady=(0, 10))

        tk.Label(
            recap_box,
            text=f"📊 REKAPAN RETUR:  {total_items_count} Macam Produk   |   Total Diretur: {unit_summary_str}",
            font=(FONT_NAME, 9, "bold"), fg="#991b1b", bg="#fef2f2"
        ).pack(side="left")

        tk.Label(
            recap_box,
            text=f"Total Nilai Retur: {format_rupiah(ret.get('total_amount', 0))}",
            font=(FONT_NAME, 11, "bold"), fg="#dc2626", bg="#fef2f2"
        ).pack(side="right")

        # Table of Items
        tbl_frame = tk.Frame(card, bg="#ffffff")
        tbl_frame.pack(fill="both", expand=True)

        cols = ("no", "barcode", "name", "qty", "price", "subtotal")
        tree_dtl = ttk.Treeview(tbl_frame, columns=cols, show="headings", height=8)
        tree_dtl.heading("no", text="No.")
        tree_dtl.heading("barcode", text="Barcode")
        tree_dtl.heading("name", text="Nama Produk")
        tree_dtl.heading("qty", text="Qty Diretur")
        tree_dtl.heading("price", text="Harga Beli")
        tree_dtl.heading("subtotal", text="Subtotal")

        tree_dtl.column("no", width=40, minwidth=40, anchor="center")
        tree_dtl.column("barcode", width=130, minwidth=110, anchor="center")
        tree_dtl.column("name", width=300, minwidth=200, anchor="w")
        tree_dtl.column("qty", width=110, minwidth=80, anchor="center")
        tree_dtl.column("price", width=130, minwidth=100, anchor="e")
        tree_dtl.column("subtotal", width=150, minwidth=120, anchor="e")

        sb_dtl_y = ttk.Scrollbar(tbl_frame, orient="vertical", command=tree_dtl.yview)
        tree_dtl.configure(yscrollcommand=sb_dtl_y.set)
        tree_dtl.pack(side="left", fill="both", expand=True)
        sb_dtl_y.pack(side="right", fill="y")

        for idx, it in enumerate(items):
            qty_str = f"{it.get('return_qty', 0)} {it.get('unit', 'PCS')}"
            tree_dtl.insert("", "end", values=(
                idx + 1,
                it.get("barcode", "-"),
                it.get("product_name", "-"),
                qty_str,
                format_rupiah(it.get("buy_price", 0)),
                format_rupiah(it.get("subtotal", 0))
            ))


# Aliases
PurchaseReturnView = ProcurementReturnView
