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
    FONT_NAME, format_rupiah, center_window, attach_focus_lifecycle,
    setup_treeview_zebra_striping, get_zebra_tag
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
        setup_treeview_zebra_striping(self.tree_ret)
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
            ), tags=(get_zebra_tag(idx),))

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
        if not self.gr_list:
            messagebox.showwarning(
                "Tidak Ada BPB",
                "Tidak ada data Bukti Penerimaan Barang (BPB) yang tersedia untuk diretur!\n\n"
                "Retur pembelian wajib merujuk ke dokumen BPB resmi dari supplier.\n"
                "Silakan catat penerimaan barang (BPB) terlebih dahulu di menu Penerimaan Barang.",
                parent=self
            )
            return

        dlg = tk.Toplevel(self)
        dlg.title("Retur Pembelian Barang ke Supplier")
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
            title_box, text="Pengembalian Barang Rusak / Expired ke Supplier Berdasarkan Dokumen BPB Resmi",
            font=(FONT_NAME, 9), fg="#94a3b8", bg="#004d40"
        ).pack(anchor="w")

        # 2. BOTTOM ACTION BUTTONS (PINNED TO BOTTOM FIRST)
        bottom_bar = tk.Frame(dlg, bg="#004d40", padx=16, pady=10)
        bottom_bar.pack(fill="x", side="bottom")

        btn_cancel = tk.Button(
            bottom_bar, text="Batal", font=(FONT_NAME, 10, "bold"),
            bg="#64748b", fg="#ffffff", activebackground="#475569", activeforeground="#ffffff",
            relief="flat", cursor="hand2", padx=16, pady=6, command=dlg.destroy
        )
        btn_cancel.pack(side="right")

        btn_save_ret = tk.Button(
            bottom_bar, text="Proses Retur Pembelian", font=(FONT_NAME, 10, "bold"),
            bg="#dc2626", fg="#ffffff", activebackground="#b91c1c", activeforeground="#ffffff",
            relief="flat", cursor="hand2", padx=18, pady=6
        )
        btn_save_ret.pack(side="right", padx=(0, 10))

        # 3. MAIN CARD CONTAINER
        card = tk.Frame(dlg, bg="#ffffff", padx=18, pady=12, relief="solid", bd=1)
        card.pack(fill="both", expand=True, padx=14, pady=(8, 8))

        # Info Frame: Rujukan BPB & Supplier
        info_frame = tk.Frame(card, bg="#f8fafc", padx=14, pady=10, relief="solid", bd=1)
        info_frame.pack(fill="x", pady=(0, 10))

        # Row 1: Rujukan BPB & Supplier (Terkunci)
        r1 = tk.Frame(info_frame, bg="#f8fafc")
        r1.pack(fill="x", pady=(0, 6))

        tk.Label(r1, text="Rujukan BPB *:", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#f8fafc", width=14, anchor="w").pack(side="left")
        gr_vals = [f"{g['id']} - {g['receipt_no']} ({g.get('supplier_name', '-')})" for g in self.gr_list]
        cb_gr_ref = ttk.Combobox(r1, values=gr_vals, state="readonly", width=36)
        cb_gr_ref.current(0)
        cb_gr_ref.pack(side="left", padx=(0, 16), ipady=2)

        tk.Label(r1, text="Supplier (Terkunci):", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#f8fafc", width=16, anchor="w").pack(side="left")
        ent_supp = tk.Entry(r1, font=(FONT_NAME, 10, "bold"), bg="#f1f5f9", fg="#0f172a", relief="solid", bd=1, state="readonly", width=36)
        ent_supp.pack(side="left", ipady=3)

        # Row 2: No Surat Jalan, Tgl BPB, & Alasan Utama Retur
        r2 = tk.Frame(info_frame, bg="#f8fafc")
        r2.pack(fill="x", pady=(0, 2))

        tk.Label(r2, text="No. Surat Jalan:", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#f8fafc", width=14, anchor="w").pack(side="left")
        ent_sj = tk.Entry(r2, font=(FONT_NAME, 9), bg="#f1f5f9", fg="#334155", relief="solid", bd=1, state="readonly", width=18)
        ent_sj.pack(side="left", padx=(0, 16), ipady=3)

        tk.Label(r2, text="Tgl BPB:", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#f8fafc", width=8, anchor="w").pack(side="left")
        ent_gr_date = tk.Entry(r2, font=(FONT_NAME, 9), bg="#f1f5f9", fg="#334155", relief="solid", bd=1, state="readonly", width=12)
        ent_gr_date.pack(side="left", padx=(0, 16), ipady=3)

        tk.Label(r2, text="Alasan Utama Retur *:", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#f8fafc", width=18, anchor="w").pack(side="left")
        reasons = [
            "Barang Rusak / Cacat Pabrik",
            "Kemasan Pecah / Bocor / Rusak",
            "Mendekati / Lewat Kadaluarsa (Expired)",
            "Barang Tidak Sesuai Pesanan",
            "Kelebihan Kirim dari Supplier",
            "Lain-lain"
        ]
        cb_reason = ttk.Combobox(r2, values=reasons, state="readonly", width=30)
        cb_reason.current(0)
        cb_reason.pack(side="left", ipady=2)

        # Notice Card
        notice_box = tk.Frame(card, bg="#fef2f2", padx=12, pady=6, relief="solid", bd=1)
        notice_box.pack(fill="x", pady=(0, 6))

        tk.Label(
            notice_box,
            text="📦 DAFTAR BARANG DARI BPB: Klik ganda baris atau tombol '✏️ Ubah Qty Retur' untuk menyesuaikan barang yang dikembalikan. Hapus baris barang yang TIDAK diretur.",
            font=(FONT_NAME, 9), fg="#991b1b", bg="#fef2f2"
        ).pack(anchor="w")

        # Table of Retur items with Scrollbar
        tbl_frame = tk.Frame(card, bg="#ffffff")
        tbl_frame.pack(fill="both", expand=True, pady=(0, 4))

        cols = ("no", "barcode", "name", "received_qty", "return_qty", "buy_price", "subtotal", "reason")
        tree_ret_items = ttk.Treeview(tbl_frame, columns=cols, show="headings", height=8)
        tree_ret_items.heading("no", text="No.")
        tree_ret_items.heading("barcode", text="Barcode")
        tree_ret_items.heading("name", text="Nama Produk")
        tree_ret_items.heading("received_qty", text="Qty BPB")
        tree_ret_items.heading("return_qty", text="Qty Retur")
        tree_ret_items.heading("buy_price", text="Harga Satuan (Rp)")
        tree_ret_items.heading("subtotal", text="Total Nilai (Rp)")
        tree_ret_items.heading("reason", text="Alasan Item")

        tree_ret_items.column("no", width=35, minwidth=35, anchor="center")
        tree_ret_items.column("barcode", width=120, minwidth=100, anchor="center")
        tree_ret_items.column("name", width=220, minwidth=160, anchor="w")
        tree_ret_items.column("received_qty", width=90, minwidth=75, anchor="center")
        tree_ret_items.column("return_qty", width=95, minwidth=80, anchor="center")
        tree_ret_items.column("buy_price", width=115, minwidth=90, anchor="e")
        tree_ret_items.column("subtotal", width=130, minwidth=100, anchor="e")
        tree_ret_items.column("reason", width=170, minwidth=120, anchor="w")

        sb_ret_y = ttk.Scrollbar(tbl_frame, orient="vertical", command=tree_ret_items.yview)
        tree_ret_items.configure(yscrollcommand=sb_ret_y.set)
        setup_treeview_zebra_striping(tree_ret_items)
        tree_ret_items.pack(side="left", fill="both", expand=True)
        sb_ret_y.pack(side="right", fill="y")

        ret_items_data = []

        def _refresh_ret_table():
            for r in tree_ret_items.get_children():
                tree_ret_items.delete(r)
            tot = 0.0
            for idx, it in enumerate(ret_items_data):
                tot += it["subtotal"]
                rec_str = f"{it['received_qty']} {it['unit']}"
                ret_str = f"{it['return_qty']} {it['unit']}"
                tree_ret_items.insert("", "end", iid=str(idx), values=(
                    idx + 1,
                    it.get("barcode", "-"),
                    it["name"],
                    rec_str,
                    ret_str,
                    format_rupiah(it["buy_price"]),
                    format_rupiah(it["subtotal"]),
                    it["reason"]
                ), tags=(get_zebra_tag(idx),))
            lbl_total.configure(text=f"Total Nilai Retur: {format_rupiah(tot)}")

        def _on_gr_selected(e=None):
            if not cb_gr_ref.get(): return
            gr_id = int(cb_gr_ref.get().split()[0])
            gr = next((g for g in self.gr_list if g["id"] == gr_id), None)
            if not gr: return

            # Lock supplier name
            ent_supp.configure(state="normal")
            ent_supp.delete(0, "end")
            ent_supp.insert(0, gr.get("supplier_name", "-"))
            ent_supp.configure(state="readonly")

            # Update SJ and GR date
            ent_sj.configure(state="normal")
            ent_sj.delete(0, "end")
            ent_sj.insert(0, gr.get("delivery_note_no", "-"))
            ent_sj.configure(state="readonly")

            ent_gr_date.configure(state="normal")
            ent_gr_date.delete(0, "end")
            ent_gr_date.insert(0, gr.get("receipt_date", "-"))
            ent_gr_date.configure(state="readonly")

            # Populate items from selected BPB
            ret_items_data.clear()
            default_reason = cb_reason.get()
            for it in gr.get("items", []):
                recv_q = int(it.get("received_qty", 0) or 0)
                b_price = float(it.get("buy_price", 0.0) or 0.0)
                ret_items_data.append({
                    "product_id": it["product_id"],
                    "barcode": it.get("barcode", "-"),
                    "name": it.get("product_name", "-"),
                    "unit": it.get("unit", "PCS"),
                    "received_qty": recv_q,
                    "return_qty": recv_q,
                    "buy_price": b_price,
                    "subtotal": recv_q * b_price,
                    "reason": default_reason
                })
            _refresh_ret_table()

        cb_gr_ref.bind("<<ComboboxSelected>>", _on_gr_selected)

        # Dialog Ubah Qty & Alasan Retur Item
        def _edit_selected_qty():
            sel = tree_ret_items.selection()
            if not sel:
                messagebox.showinfo("Pilih Item", "Pilih baris produk yang ingin diubah kuantitas atau alasan returnya!", parent=dlg)
                return
            idx = int(sel[0])
            if idx < 0 or idx >= len(ret_items_data):
                return
            it = ret_items_data[idx]

            eq_dlg = tk.Toplevel(dlg)
            eq_dlg.title("Ubah Qty & Alasan Retur")
            eq_dlg.geometry("400x320")
            eq_dlg.resizable(False, False)
            eq_dlg.configure(bg="#ffffff")
            try:
                eq_dlg.grab_set()
            except Exception:
                pass
            center_window(eq_dlg, 400, 320, dlg)

            tk.Label(
                eq_dlg, text="✏️ Ubah Kuantitas & Alasan Retur",
                font=(FONT_NAME, 11, "bold"), fg="#0f172a", bg="#ffffff"
            ).pack(pady=(16, 4))

            tk.Label(
                eq_dlg, text=it['name'],
                font=(FONT_NAME, 10, "bold"), fg="#0284c7", bg="#ffffff", wraplength=360
            ).pack(pady=(0, 10))

            f_inf = tk.Frame(eq_dlg, bg="#f8fafc", padx=12, pady=8, relief="solid", bd=1)
            f_inf.pack(fill="x", padx=20, pady=(0, 12))

            tk.Label(f_inf, text=f"Barcode: {it.get('barcode', '-')}", font=(FONT_NAME, 9), fg="#475569", bg="#f8fafc").pack(anchor="w")
            tk.Label(f_inf, text=f"Qty Diterima di BPB: {it['received_qty']} {it['unit']}", font=(FONT_NAME, 9, "bold"), fg="#166534", bg="#f8fafc").pack(anchor="w")
            tk.Label(f_inf, text=f"Harga Beli Satuan: {format_rupiah(it['buy_price'])}", font=(FONT_NAME, 9), fg="#475569", bg="#f8fafc").pack(anchor="w")

            f_in = tk.Frame(eq_dlg, bg="#ffffff")
            f_in.pack(padx=20, pady=(0, 10), fill="x")

            tk.Label(f_in, text=f"Qty Diretur ({it['unit']}) *:", font=(FONT_NAME, 9, "bold"), fg="#0f172a", bg="#ffffff", width=16, anchor="w").grid(row=0, column=0, pady=4, sticky="w")
            ent_new_q = tk.Entry(f_in, font=(FONT_NAME, 10, "bold"), width=12, relief="solid", bd=1, justify="center")
            ent_new_q.insert(0, str(it['return_qty']))
            ent_new_q.grid(row=0, column=1, pady=4, sticky="w")
            ent_new_q.focus_set()
            ent_new_q.select_range(0, "end")

            tk.Label(f_in, text="Keterangan / Alasan:", font=(FONT_NAME, 9, "bold"), fg="#0f172a", bg="#ffffff", width=16, anchor="w").grid(row=1, column=0, pady=4, sticky="w")
            ent_item_reason = tk.Entry(f_in, font=(FONT_NAME, 9), width=22, relief="solid", bd=1)
            ent_item_reason.insert(0, it.get("reason") or cb_reason.get())
            ent_item_reason.grid(row=1, column=1, pady=4, sticky="w")

            def _save_qty():
                val = ent_new_q.get().strip()
                if not val.isdigit():
                    messagebox.showerror("Error", "Kuantitas retur harus berupa angka bulat positif!", parent=eq_dlg)
                    return
                nq = int(val)
                if nq <= 0:
                    messagebox.showerror("Error", "Kuantitas retur minimal 1!", parent=eq_dlg)
                    return
                if nq > it['received_qty']:
                    messagebox.showerror(
                        "Error",
                        f"Kuantitas retur ({nq} {it['unit']}) tidak boleh melebihi kuantitas yang diterima di BPB ({it['received_qty']} {it['unit']})!",
                        parent=eq_dlg
                    )
                    return

                it['return_qty'] = nq
                it['subtotal'] = nq * it['buy_price']
                it['reason'] = ent_item_reason.get().strip() or cb_reason.get()
                _refresh_ret_table()
                eq_dlg.destroy()

            f_btn = tk.Frame(eq_dlg, bg="#ffffff")
            f_btn.pack(pady=(4, 0))

            tk.Button(
                f_btn, text="Simpan", font=(FONT_NAME, 9, "bold"),
                bg="#0284c7", fg="#ffffff", activebackground="#0369a1", activeforeground="#ffffff",
                relief="flat", cursor="hand2", padx=14, pady=4, command=_save_qty
            ).pack(side="left", padx=4)

            tk.Button(
                f_btn, text="Batal", font=(FONT_NAME, 9),
                bg="#94a3b8", fg="#ffffff", activebackground="#64748b", activeforeground="#ffffff",
                relief="flat", cursor="hand2", padx=14, pady=4, command=eq_dlg.destroy
            ).pack(side="left", padx=4)

            eq_dlg.bind("<Return>", lambda e: _save_qty())
            eq_dlg.bind("<Escape>", lambda e: eq_dlg.destroy())

        tree_ret_items.bind("<Double-1>", lambda e: _edit_selected_qty())

        def _remove_ret_item():
            sel = tree_ret_items.selection()
            if not sel:
                messagebox.showinfo("Pilih Baris", "Pilih baris produk yang TIDAK ingin diretur!", parent=dlg)
                return
            idx = int(sel[0])
            if 0 <= idx < len(ret_items_data):
                item_name = ret_items_data[idx]['name']
                if messagebox.askyesno(
                    "Konfirmasi Hapus",
                    f"Keluarkan '{item_name}' dari daftar retur?\n"
                    "(Barang ini tidak akan diproses retur dan tetap berada di stok toko).",
                    parent=dlg
                ):
                    del ret_items_data[idx]
                    _refresh_ret_table()

        tbl_ctrl = tk.Frame(card, bg="#ffffff")
        tbl_ctrl.pack(fill="x", pady=(2, 2))

        btn_edit_item = tk.Button(
            tbl_ctrl, text="✏️ Ubah Qty Retur", font=(FONT_NAME, 9, "bold"),
            bg="#0284c7", fg="#ffffff", activebackground="#0369a1", activeforeground="#ffffff",
            relief="flat", cursor="hand2", padx=10, pady=4, command=_edit_selected_qty
        )
        btn_edit_item.pack(side="left", padx=(0, 6))

        btn_del_item = tk.Button(
            tbl_ctrl, text="🗑️ Hapus Baris (Tidak Diretur)", font=(FONT_NAME, 9),
            bg="#f1f5f9", fg="#b91c1c", activebackground="#fee2e2", activeforeground="#b91c1c",
            relief="flat", cursor="hand2", padx=10, pady=4, command=_remove_ret_item
        )
        btn_del_item.pack(side="left", padx=(0, 6))

        btn_reset_item = tk.Button(
            tbl_ctrl, text="🔄 Muat Ulang Sesuai BPB", font=(FONT_NAME, 9),
            bg="#f1f5f9", fg="#475569", activebackground="#e2e8f0", activeforeground="#0f172a",
            relief="flat", cursor="hand2", padx=10, pady=4, command=_on_gr_selected
        )
        btn_reset_item.pack(side="left")

        lbl_loading = tk.Label(tbl_ctrl, text="", font=(FONT_NAME, 9, "bold"), fg=COLOR_YELLOW, bg="#ffffff")
        lbl_loading.pack(side="left", padx=10)

        lbl_total = tk.Label(tbl_ctrl, text="Total Nilai Retur: Rp 0", font=(FONT_NAME, 11, "bold"), fg="#b91c1c", bg="#ffffff")
        lbl_total.pack(side="right")

        # Initial loading from first BPB
        _on_gr_selected()

        def _submit_ret():
            if not cb_gr_ref.get():
                messagebox.showerror("Error", "Pilih rujukan dokumen Bukti Penerimaan Barang (BPB)!", parent=dlg)
                return

            gr_id = int(cb_gr_ref.get().split()[0])
            gr = next((g for g in self.gr_list if g["id"] == gr_id), None)
            if not gr:
                messagebox.showerror("Error", "Data BPB tidak ditemukan!", parent=dlg)
                return

            if not ret_items_data:
                messagebox.showwarning("Peringatan", "Daftar barang yang diretur tidak boleh kosong!\nKlik 'Muat Ulang Sesuai BPB' jika daftar kosong.", parent=dlg)
                return

            active_items = [it for it in ret_items_data if it["return_qty"] > 0]
            if not active_items:
                messagebox.showwarning("Peringatan", "Minimal ada 1 barang yang memiliki Kuantitas Diretur > 0!", parent=dlg)
                return

            main_reason = cb_reason.get()
            payload = {
                "store_id": client_config.get("store_id", 1),
                "supplier_id": gr.get("supplier_id"),
                "receipt_id": gr["id"],
                "po_id": gr.get("po_id"),
                "reason": main_reason,
                "notes": f"Retur dari BPB #{gr.get('receipt_no', '-')} ({main_reason})",
                "items": [
                    {
                        "product_id": it["product_id"],
                        "rack_shelf_id": None,  # Stok Umum Gudang
                        "return_qty": it["return_qty"],
                        "buy_price": it["buy_price"],
                        "reason": it.get("reason") or main_reason
                    } for it in active_items
                ]
            }

            btn_save_ret.configure(state="disabled", text="Memproses Retur...")
            lbl_loading.configure(text="Sedang memotong saldo ProductStock & mencatat Retur...")

            def _task(): return api_client.create_purchase_return(payload)

            def _on_done(res):
                if not dlg.winfo_exists(): return

                # Kirim Notifikasi Telegram Retur Pembelian ke Supplier
                try:
                    from desktop.telegram_notifier import send_purchase_return_notification
                    store_name = client_config.get("store_name", "TOKOKU POS")
                    proc_by = "-"
                    if hasattr(self, "main_app") and getattr(self.main_app, "active_user", None):
                        proc_by = self.main_app.active_user.get("full_name") or self.main_app.active_user.get("username", "Staff Gudang / Admin")
                    
                    ret_info = res.get("purchase_return", {}) if isinstance(res, dict) else {}
                    ret_no = ret_info.get("return_no") or res.get("return_no", "RET-Baru")
                    tot_val = sum(float(it.get("return_qty", 0)) * float(it.get("buy_price", 0)) for it in active_items)

                    send_purchase_return_notification(
                        store_name=store_name,
                        return_no=str(ret_no),
                        receipt_ref=str(gr.get("receipt_no", "-")),
                        supplier_name=str(gr.get("supplier_name", "-")),
                        processed_by=proc_by,
                        reason=str(main_reason),
                        items_summary=[{
                            "name": it.get("product_name") or f"Produk #{it['product_id']}",
                            "qty": it.get("return_qty", 0),
                            "unit": it.get("unit", "PCS"),
                            "subtotal": float(it.get("return_qty", 0)) * float(it.get("buy_price", 0))
                        } for it in active_items],
                        total_amount=tot_val
                    )
                except Exception as tg_err:
                    print(f"[Telegram Purchase Return Error]: {tg_err}")

                messagebox.showinfo("Sukses", res.get("message", "Retur pembelian berhasil diproses!"), parent=dlg)
                dlg.destroy()
                self.load_data()

            def _on_err(err):
                if not dlg.winfo_exists(): return
                lbl_loading.configure(text="")
                btn_save_ret.configure(state="normal", text="Proses Retur Pembelian")
                messagebox.showerror("Gagal", str(err), parent=dlg)

            run_in_background(_task, on_done=_on_done, on_error=_on_err, root=dlg)

        btn_save_ret.configure(command=_submit_ret)
        center_window(dlg, 980, 680, getattr(self, "main_app", None) or self.winfo_toplevel())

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
