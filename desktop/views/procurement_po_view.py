import tkinter as tk
from tkinter import ttk, messagebox
import customtkinter as ctk
from datetime import date, timedelta
import math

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
from desktop.views.datepicker_modal import DatePickerModal
from desktop.views.pagination_helper import TablePaginator
from desktop.views.button_helper import (
    create_btn_primary, create_btn_success, create_btn_danger,
    create_btn_secondary, create_btn_outline
)


class ProcurementPOView(tk.Frame):
    """
    Halaman Terpisah: Purchase Order Supplier Resmi (PO)
    Fitur:
    - Filter Status PO & Filter Supplier
    - Pencarian Cepat (No. PO, Supplier, Pembuat)
    - Terbitkan PO Resmi (Dapat merujuk ke PR yang disetujui atau PO Langsung)
    - Cetak Lembar Surat Pesanan PO
    - Detail Dokumen PO
    - Batalkan PO
    - Tabel Interaktif dengan Pagination
    """
    def __init__(self, parent, main_app):
        super().__init__(parent, bg=BG_MAIN)
        self.main_app = main_app

        self.suppliers = []
        self.products = []
        self.pr_list = []
        self.po_list = []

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
            text="📑 PURCHASE ORDER SUPPLIER RESMI (PO)",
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

        # Toolbar
        tb = tk.Frame(f, bg=BG_SURFACE_CARD, padx=12, pady=10)
        tb.pack(fill="x")

        tk.Label(tb, text="Status:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left", padx=(0, 4))
        self.cb_po_filter = ttk.Combobox(tb, values=["ALL", "ORDERED", "PARTIAL_RECEIVED", "RECEIVED", "CANCELLED"], state="readonly", width=14)
        self.cb_po_filter.current(0)
        self.cb_po_filter.pack(side="left", padx=(0, 8), ipady=2)
        self.cb_po_filter.bind("<<ComboboxSelected>>", lambda e: self._render_po())

        tk.Label(tb, text="🏢 Supplier:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left", padx=(0, 4))
        self.cb_po_supp_filter = ttk.Combobox(tb, values=["Semua Supplier"], state="readonly", width=18)
        self.cb_po_supp_filter.current(0)
        self.cb_po_supp_filter.pack(side="left", padx=(0, 8), ipady=2)
        self.cb_po_supp_filter.bind("<<ComboboxSelected>>", lambda e: self._render_po())

        tk.Label(tb, text="Cari:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left", padx=(0, 4))
        self.ent_search_po = ctk.CTkEntry(
            tb, placeholder_text="No. PO / Supplier / Pembuat...", font=(FONT_NAME, 9),
            fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, placeholder_text_color=TEXT_PLACEHOLDER,
            border_color=BORDER_DEFAULT, corner_radius=6, height=28, width=160
        )
        self.ent_search_po.pack(side="left", padx=(0, 8))
        self.ent_search_po.bind("<KeyRelease>", lambda e: self._render_po())
        attach_focus_lifecycle(self.ent_search_po)

        btn_reset_po = create_btn_outline(tb, text="↺ Reset", command=self._reset_po_filters)
        btn_reset_po.pack(side="left", padx=(0, 10))

        btn_add = create_btn_success(
            tb, text="+ Terbitkan PO Resmi", command=self.open_add_po_dialog
        )
        btn_add.pack(side="left", padx=3)

        btn_view = create_btn_primary(
            tb, text="🔍 Detail PO", command=self.view_selected_po_details
        )
        btn_view.pack(side="left", padx=3)

        btn_print = create_btn_secondary(
            tb, text="🖨️ Cetak PO", command=self.print_selected_po
        )
        btn_print.pack(side="left", padx=3)

        # Table
        tbl_box = tk.Frame(f, bg=BG_SURFACE_CARD)
        tbl_box.pack(fill="both", expand=True, padx=12, pady=4)

        cols = ("no", "po_no", "supplier", "order_date", "exp_date", "term", "due_date", "total", "status", "created_by")
        self.tree_po = ttk.Treeview(tbl_box, columns=cols, show="headings", height=12)
        self.tree_po.heading("no", text="No.")
        self.tree_po.heading("po_no", text="Nomor PO")
        self.tree_po.heading("supplier", text="Supplier")
        self.tree_po.heading("order_date", text="Tgl Order")
        self.tree_po.heading("exp_date", text="Est. Kirim")
        self.tree_po.heading("term", text="Termin")
        self.tree_po.heading("due_date", text="Jatuh Tempo")
        self.tree_po.heading("total", text="Total Nilai PO")
        self.tree_po.heading("status", text="Status")
        self.tree_po.heading("created_by", text="Pembuat PO")

        self.tree_po.column("no", width=35, anchor="center")
        self.tree_po.column("po_no", width=130, anchor="center")
        self.tree_po.column("supplier", width=180, anchor="w")
        self.tree_po.column("order_date", width=95, anchor="center")
        self.tree_po.column("exp_date", width=95, anchor="center")
        self.tree_po.column("term", width=80, anchor="center")
        self.tree_po.column("due_date", width=95, anchor="center")
        self.tree_po.column("total", width=125, anchor="e")
        self.tree_po.column("status", width=110, anchor="center")
        self.tree_po.column("created_by", width=120, anchor="w")

        sb = ttk.Scrollbar(tbl_box, orient="vertical", command=self.tree_po.yview)
        self.tree_po.configure(yscrollcommand=sb.set)
        self.tree_po.pack(fill="both", expand=True, side="left")
        sb.pack(fill="y", side="right")

        self.tree_po.bind("<Double-1>", lambda e: self.view_selected_po_details())

        # Pagination
        self.paginator_po = TablePaginator(f, self._render_po, page_size=15, bg=BG_SURFACE_CARD, fg=TEXT_PRIMARY)
        self.paginator_po.pack(fill="x", side="bottom", padx=12, pady=(0, 8))

    def _reset_po_filters(self):
        self.cb_po_filter.set("ALL")
        self.cb_po_supp_filter.set("Semua Supplier")
        self.ent_search_po.delete(0, "end")
        self._render_po()

    def _render_po(self):
        for row in self.tree_po.get_children():
            self.tree_po.delete(row)

        flt = self.cb_po_filter.get()
        supp_flt = self.cb_po_supp_filter.get()
        q = self.ent_search_po.get().strip().lower()

        filtered = []
        for p in self.po_list:
            if flt and flt != "ALL" and p.get("status") != flt:
                continue
            if supp_flt and supp_flt != "Semua Supplier" and p.get("supplier_name") != supp_flt:
                continue
            if q:
                po_no = str(p.get("po_no", "")).lower()
                supp_name = str(p.get("supplier_name", "")).lower()
                created_by = str(p.get("created_by_name", "")).lower()
                notes = str(p.get("notes", "")).lower()
                if q not in po_no and q not in supp_name and q not in created_by and q not in notes:
                    continue
            filtered.append(p)

        page_items, start_idx = self.paginator_po.get_slice(filtered)
        for idx, p in enumerate(page_items):
            self.tree_po.insert("", "end", iid=str(p["id"]), values=(
                start_idx + idx + 1,
                p["po_no"],
                p.get("supplier_name", "-"),
                p["order_date"],
                p.get("expected_delivery_date", "-"),
                p.get("payment_term", p.get("payment_terms", "TEMPO")),
                p.get("payment_due_date", p.get("due_date", "-")),
                format_rupiah(p["grand_total"]),
                p["status"],
                p.get("created_by_name", p.get("created_by", "Admin"))
            ))

    def load_data(self):
        """Memuat data PO, Supplier, PR, dan Produk dari backend API"""
        def _task():
            store_id = client_config.get("store_id", 1)
            po_data = api_client.get_purchase_orders(store_id=store_id) or []
            supp_data = api_client.get_suppliers() or []
            prod_data = api_client.get_products() or []
            pr_data = api_client.get_purchase_requests(store_id=store_id) or []
            return po_data, supp_data, prod_data, pr_data

        def _on_done(result):
            if not self.winfo_exists():
                return
            po_data, supp_data, prod_data, pr_data = result
            self.po_list = po_data
            self.suppliers = supp_data
            self.products = prod_data
            self.pr_list = pr_data

            supp_names = ["Semua Supplier"] + [s["name"] for s in supp_data if s.get("name")]
            self.cb_po_supp_filter.configure(values=supp_names)
            if self.cb_po_supp_filter.get() not in supp_names:
                self.cb_po_supp_filter.set("Semua Supplier")

            self._render_po()

        def _on_err(err):
            if self.winfo_exists():
                messagebox.showerror("Error", f"Gagal memuat data Purchase Order: {err}", parent=self)

        run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)

    def open_add_po_dialog(self):
        dlg = tk.Toplevel(self)
        dlg.title("Penerbitan Purchase Order (PO Supplier)")
        dlg.geometry("980x680")
        dlg.minsize(920, 600)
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
            header, text="📑", font=(FONT_NAME, 18),
            bg="#00b4d8", fg="#004d40", width=2, height=1, relief="solid", bd=1
        )
        lbl_badge.pack(side="left", padx=(0, 14))

        title_box = tk.Frame(header, bg="#004d40")
        title_box.pack(side="left", fill="y")

        tk.Label(
            title_box, text="Penerbitan Purchase Order (PO)",
            font=(FONT_NAME, 15, "bold"), fg="#38bdf8", bg="#004d40"
        ).pack(anchor="w")

        tk.Label(
            title_box, text="Terbitkan Surat Pesanan Resmi PO ke Supplier Mitra",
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

        # 2. BOTTOM ACTION BUTTONS (PINNED TO BOTTOM)
        bottom_bar = tk.Frame(dlg, bg="#004d40", padx=16, pady=10)
        bottom_bar.pack(fill="x", side="bottom")

        btn_cancel = tk.Button(
            bottom_bar, text="Batal", font=(FONT_NAME, 10, "bold"),
            bg="#64748b", fg="#ffffff", activebackground="#475569", activeforeground="#ffffff",
            relief="flat", cursor="hand2", padx=16, pady=6, command=dlg.destroy
        )
        btn_cancel.pack(side="right")

        btn_save_po = tk.Button(
            bottom_bar, text="Terbitkan Purchase Order (PO)", font=(FONT_NAME, 10, "bold"),
            bg="#059669", fg="#ffffff", activebackground="#047857", activeforeground="#ffffff",
            relief="flat", cursor="hand2", padx=18, pady=6
        )
        btn_save_po.pack(side="right", padx=(0, 10))

        # 3. MAIN CARD CONTAINER
        card = tk.Frame(dlg, bg="#ffffff", padx=18, pady=12, relief="solid", bd=1)
        card.pack(fill="both", expand=True, padx=14, pady=(8, 8))

        # Row 1: Supplier & Termin Bayar
        r1 = tk.Frame(card, bg="#ffffff")
        r1.pack(fill="x", pady=(0, 6))

        tk.Label(r1, text="Pilih Supplier *:", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#ffffff").pack(side="left")
        s_vals = [f"{s['id']} - {s['name']}" for s in self.suppliers]
        cb_supp = ttk.Combobox(r1, values=s_vals, state="readonly", width=28)
        if s_vals: cb_supp.current(0)
        cb_supp.pack(side="left", padx=(6, 12), ipady=2)

        tk.Label(r1, text="Termin Bayar *:", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#ffffff").pack(side="left")
        cb_term = ttk.Combobox(r1, values=["CASH", "TEMPO"], state="readonly", width=9)
        cb_term.current(0)
        cb_term.pack(side="left", padx=(6, 12), ipady=2)

        lbl_supp_info = tk.Label(r1, text="", font=(FONT_NAME, 8, "italic"), fg="#0369a1", bg="#ffffff")
        lbl_supp_info.pack(side="left")

        # Row 2: Referensi PR & Estimasi Tgl Kirim (dengan DatePicker)
        r2 = tk.Frame(card, bg="#ffffff")
        r2.pack(fill="x", pady=(0, 6))

        tk.Label(r2, text="Ref. PR Pengajuan:", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#ffffff").pack(side="left")
        pr_vals = ["(Tanpa PR - PO Langsung)"] + [f"{p['id']} - {p['request_no']} ({p.get('supplier_name','-')})" for p in self.pr_list if p.get("status") == "APPROVED"]
        cb_pr_ref = ttk.Combobox(r2, values=pr_vals, state="readonly", width=34)
        cb_pr_ref.current(0)
        cb_pr_ref.pack(side="left", padx=(6, 16), ipady=2)

        tk.Label(r2, text="Est. Tgl Kirim *:", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#ffffff").pack(side="left")
        ent_exp_date = tk.Entry(r2, font=(FONT_NAME, 10), bg="#f8fafc", fg="#0f172a", relief="solid", bd=1, highlightthickness=1, highlightcolor="#0284c7", width=11, justify="center")
        ent_exp_date.insert(0, (date.today() + timedelta(days=3)).strftime("%Y-%m-%d"))
        ent_exp_date.pack(side="left", padx=(6, 2), ipady=3)

        btn_exp_cal = tk.Button(
            r2, text="📅", font=(FONT_NAME, 9),
            bg="#f1f5f9", fg="#0f172a", activebackground="#e2e8f0",
            relief="solid", bd=1, cursor="hand2", padx=6, pady=2,
            command=lambda: DatePickerModal(dlg, ent_exp_date, ent_exp_date.get(), title="Pilih Tanggal Estimasi Kirim")
        )
        btn_exp_cal.pack(side="left", padx=(0, 10))

        def _refresh_po_product_list():
            selected_supp_id = None
            if cb_supp.get():
                try:
                    selected_supp_id = int(cb_supp.get().split()[0])
                except Exception:
                    pass

            if selected_supp_id:
                filtered_prods = [p for p in self.products if p.get("supplier_id") == selected_supp_id]
            else:
                filtered_prods = self.products

            if filtered_prods:
                p_vals = [f"{p['id']} - {p['name']} ({p.get('unit','PCS')})" for p in filtered_prods]
                cb_prod.configure(values=p_vals, state="readonly")
                cb_prod.current(0)
                btn_add_itm.configure(state="normal")
                _on_prod_select()
            else:
                cb_prod.configure(values=["(Tidak ada produk untuk supplier ini)"], state="disabled")
                cb_prod.set("(Tidak ada produk untuk supplier ini)")
                ent_price.delete(0, "end")
                ent_price.insert(0, "0")
                lbl_unit.configure(text="PCS")
                lbl_lead_note.configure(text="")
                btn_add_itm.configure(state="disabled")

        def _on_supp_change(e=None, from_pr=False):
            if cb_supp.get():
                try:
                    s_id = int(cb_supp.get().split()[0])
                except Exception:
                    s_id = None
                s = next((x for x in self.suppliers if x["id"] == s_id), None) if s_id else None
                if s:
                    lt = s.get("lead_time_days", 3)
                    lbl_supp_info.configure(text=f"🏢 {s.get('contact_person','-')} ({s.get('phone','-')}) | 🚚 Lead Time: {lt} Hari")
                else:
                    lbl_supp_info.configure(text="")

                if not from_pr:
                    # Update daftar pilihan PR yang sesuai dengan supplier terpilih
                    matching_prs = [
                        p for p in self.pr_list
                        if p.get("status") == "APPROVED" and (not s_id or p.get("supplier_id") == s_id or not p.get("supplier_id"))
                    ]
                    new_pr_vals = ["(Tanpa PR - PO Langsung)"] + [
                        f"{p['id']} - {p['request_no']} ({p.get('supplier_name','-')})"
                        for p in matching_prs
                    ]
                    cb_pr_ref.configure(values=new_pr_vals)
                    if cb_pr_ref.get() not in new_pr_vals:
                        cb_pr_ref.current(0)

            _refresh_po_product_list()

        cb_supp.bind("<<ComboboxSelected>>", _on_supp_change)

        def _on_pr_ref_select(e=None):
            val = cb_pr_ref.get().strip()
            if not val or val.startswith("("):
                return
            try:
                pr_id = int(val.split()[0])
            except Exception:
                return

            selected_pr = next((p for p in self.pr_list if p["id"] == pr_id), None)
            if not selected_pr:
                return

            # 1. Otomatis sinkronisasi Supplier jika tertera di PR
            pr_supp_id = selected_pr.get("supplier_id")
            if pr_supp_id:
                for idx, s_opt in enumerate(cb_supp["values"]):
                    if s_opt.startswith(f"{pr_supp_id} - ") or s_opt.startswith(f"{pr_supp_id} "):
                        cb_supp.current(idx)
                        _on_supp_change(from_pr=True)
                        break

            # 2. Otomatis isi tanggal jika ada required_date
            req_due = selected_pr.get("required_date")
            if req_due and req_due != "-" and len(req_due) == 10:
                ent_exp_date.delete(0, "end")
                ent_exp_date.insert(0, req_due)

            # 3. Otomatis muat detail item dan Qty PR ke tabel PO
            pr_items = selected_pr.get("items", [])
            if pr_items:
                po_items_data.clear()
                for it in pr_items:
                    p_id = it["product_id"]
                    prod = next((p for p in self.products if p["id"] == p_id), None)
                    q = int(it.get("approved_qty") or it.get("requested_qty") or 1)
                    prc = float(it.get("buy_price") or (prod.get("buy_price", 0) if prod else 0))
                    p_name = it.get("product_name") or (prod.get("name", "Produk") if prod else "Produk")
                    unit = it.get("unit") or (prod.get("unit", "PCS") if prod else "PCS")
                    moq = int(prod.get("min_order_qty", 1) or 1) if prod else 1
                    frac = int(prod.get("order_fraction", 1) or 1) if prod else 1

                    po_items_data.append({
                        "product_id": p_id,
                        "name": p_name,
                        "unit": unit,
                        "qty": q,
                        "buy_price": prc,
                        "subtotal": q * prc,
                        "min_order_qty": moq,
                        "order_fraction": frac
                    })
                _refresh_po_table()

        cb_pr_ref.bind("<<ComboboxSelected>>", _on_pr_ref_select)

        # Row 3: Product Selector Frame
        prod_box = tk.Frame(card, bg="#f8fafc", padx=12, pady=8, relief="solid", bd=1)
        prod_box.pack(fill="x", pady=(0, 6))

        pr_r1 = tk.Frame(prod_box, bg="#f8fafc")
        pr_r1.pack(fill="x", pady=(0, 4))

        tk.Label(pr_r1, text="Pilih Produk *:", font=(FONT_NAME, 9, "bold"), fg="#1e293b", bg="#f8fafc").pack(side="left")
        cb_prod = ttk.Combobox(pr_r1, values=[], state="readonly", width=32)
        cb_prod.pack(side="left", padx=(6, 12), ipady=2)

        lbl_lead_note = tk.Label(pr_r1, text="", font=(FONT_NAME, 8, "bold"), fg="#0284c7", bg="#f8fafc")
        lbl_lead_note.pack(side="left", fill="x", expand=True)

        pr_r2 = tk.Frame(prod_box, bg="#f8fafc")
        pr_r2.pack(fill="x")

        tk.Label(pr_r2, text="Qty Order *:", font=(FONT_NAME, 9, "bold"), fg="#1e293b", bg="#f8fafc").pack(side="left")
        ent_qty = tk.Entry(pr_r2, font=(FONT_NAME, 10), bg="#ffffff", fg="#0f172a", relief="solid", bd=1, highlightthickness=1, highlightcolor="#0284c7", width=8)
        ent_qty.insert(0, "10")
        ent_qty.pack(side="left", padx=(6, 4), ipady=3)

        lbl_unit = tk.Label(pr_r2, text="PCS", font=(FONT_NAME, 9, "bold"), fg="#475569", bg="#f8fafc")
        lbl_unit.pack(side="left", padx=(0, 12))

        tk.Label(pr_r2, text="Harga Beli Satuan (Rp) *:", font=(FONT_NAME, 9, "bold"), fg="#1e293b", bg="#f8fafc").pack(side="left")
        ent_price = tk.Entry(pr_r2, font=(FONT_NAME, 10), bg="#ffffff", fg="#0f172a", relief="solid", bd=1, highlightthickness=1, highlightcolor="#0284c7", width=14)
        ent_price.insert(0, "0")
        ent_price.pack(side="left", padx=(6, 12), ipady=3)

        def _on_prod_select(e=None):
            if cb_prod.get() and not cb_prod.get().startswith("("):
                try:
                    p_id = int(cb_prod.get().split()[0])
                except Exception:
                    p_id = None
                prod = next((p for p in self.products if p["id"] == p_id), None) if p_id else None
                if prod:
                    ent_price.delete(0, "end")
                    ent_price.insert(0, str(int(prod.get("buy_price", 0))))
                    lbl_unit.configure(text=prod.get("unit", "PCS"))
                    lt = prod.get("lead_time_days", 3)
                    moq = int(prod.get("min_order_qty", 1) or 1)
                    frac = int(prod.get("order_fraction", 1) or 1)
                    unit = prod.get("unit", "PCS")
                    lbl_lead_note.configure(text=f"🚚 Lead Time: {lt} Hari | 📦 Min Order: {moq} {unit} | 🔢 Kelipatan: {frac} {unit}")
                    ent_qty.delete(0, "end")
                    ent_qty.insert(0, str(max(1, moq)))
        cb_prod.bind("<<ComboboxSelected>>", _on_prod_select)

        po_items_data = []

        def _add_po_item():
            if not cb_prod.get() or cb_prod.get().startswith("("): return
            try:
                p_id = int(cb_prod.get().split()[0])
            except Exception:
                return
            prod = next((p for p in self.products if p["id"] == p_id), None)
            if not prod: return
            try:
                q = int(ent_qty.get().strip())
                prc = float(ent_price.get().strip())
                if q <= 0 or prc < 0: raise Exception()
            except Exception:
                messagebox.showerror("Error", "Qty harus > 0 dan Harga Beli valid!", parent=dlg)
                return

            moq = int(prod.get("min_order_qty", 1) or 1)
            frac = int(prod.get("order_fraction", 1) or 1)
            unit = prod.get("unit", "PCS")

            # 1. Validasi Batas Minimal (MOQ)
            if q < moq:
                messagebox.showwarning(
                    "Batas Minimum Order (MOQ)",
                    f"Jumlah order ({q} {unit}) kurang dari batas minimal pemesanan supplier ({moq} {unit})!",
                    parent=dlg
                )
                return

            # 2. Validasi Kelipatan / Fraction
            if frac > 1 and (q % frac != 0):
                rounded_q = math.ceil(q / frac) * frac
                msg = (
                    f"Produk '{prod['name']}' memiliki kelipatan pemesanan/kemasan {frac} {unit}.\n\n"
                    f"Qty yang Anda input ({q} {unit}) bukan kelipatan {frac}.\n"
                    f"Apakah Anda ingin membulatkan Qty ke {rounded_q} {unit}?"
                )
                if messagebox.askyesno("Konfirmasi Kelipatan Order", msg, parent=dlg):
                    q = rounded_q
                    ent_qty.delete(0, "end")
                    ent_qty.insert(0, str(q))
                else:
                    return

            sub = q * prc
            existing = next((it for it in po_items_data if it["product_id"] == p_id), None)
            if existing:
                existing["qty"] += q
                existing["buy_price"] = prc
                existing["subtotal"] = existing["qty"] * prc
            else:
                po_items_data.append({
                    "product_id": p_id,
                    "name": prod["name"],
                    "unit": unit,
                    "qty": q,
                    "buy_price": prc,
                    "subtotal": sub,
                    "min_order_qty": moq,
                    "order_fraction": frac
                })
            _refresh_po_table()

        btn_add_itm = tk.Button(
            pr_r2, text="+ Tambahkan ke PO", font=(FONT_NAME, 9, "bold"),
            bg="#0284c7", fg="#ffffff", activebackground="#0369a1", activeforeground="#ffffff",
            relief="flat", cursor="hand2", padx=12, pady=3, command=_add_po_item
        )
        btn_add_itm.pack(side="right")

        _on_supp_change()

        # Table of PO items with Scrollbar
        tbl_frame = tk.Frame(card, bg="#ffffff")
        tbl_frame.pack(fill="both", expand=True, pady=(2, 4))

        cols = ("no", "name", "qty", "buy_price", "subtotal")
        tree_po_items = ttk.Treeview(tbl_frame, columns=cols, show="headings", height=5)
        tree_po_items.heading("no", text="No.")
        tree_po_items.heading("name", text="Nama Produk")
        tree_po_items.heading("qty", text="Qty Order")
        tree_po_items.heading("buy_price", text="Harga Satuan")
        tree_po_items.heading("subtotal", text="Subtotal Estimasi")

        tree_po_items.column("no", width=35, minwidth=35, anchor="center")
        tree_po_items.column("name", width=250, minwidth=180, anchor="w")
        tree_po_items.column("qty", width=95, minwidth=80, anchor="center")
        tree_po_items.column("buy_price", width=120, minwidth=100, anchor="e")
        tree_po_items.column("subtotal", width=140, minwidth=110, anchor="e")

        sb_po_y = ttk.Scrollbar(tbl_frame, orient="vertical", command=tree_po_items.yview)
        tree_po_items.configure(yscrollcommand=sb_po_y.set)
        tree_po_items.pack(side="left", fill="both", expand=True)
        sb_po_y.pack(side="right", fill="y")

        def _edit_po_item_qty():
            sel = tree_po_items.selection()
            if not sel:
                messagebox.showinfo("Pilih Baris", "Pilih baris produk yang ingin diubah Qty-nya pada tabel!", parent=dlg)
                return
            idx = int(sel[0])
            if not (0 <= idx < len(po_items_data)):
                return
            it = po_items_data[idx]
            p_id = it["product_id"]
            prod = next((p for p in self.products if p["id"] == p_id), None)
            moq = int(it.get("min_order_qty") or (prod.get("min_order_qty", 1) if prod else 1) or 1)
            frac = int(it.get("order_fraction") or (prod.get("order_fraction", 1) if prod else 1) or 1)
            unit = it.get("unit", "PCS")
            cur_qty = it.get("qty", 1)

            edit_dlg = tk.Toplevel(dlg)
            edit_dlg.title(f"Ubah Qty - {it['name']}")
            edit_dlg.geometry("440x260")
            edit_dlg.resizable(False, False)
            edit_dlg.configure(bg="#f8fafc")
            edit_dlg.transient(dlg)
            try:
                edit_dlg.grab_set()
            except Exception:
                pass
            center_window(edit_dlg, 440, 260, dlg)

            # Header
            ed_header = tk.Frame(edit_dlg, bg="#004d40", padx=15, pady=10)
            ed_header.pack(fill="x")
            tk.Label(
                ed_header, text="Ubah Kuantitas (Qty) Pesanan PO",
                font=(FONT_NAME, 11, "bold"), fg="#ffffff", bg="#004d40"
            ).pack(anchor="w")
            tk.Label(
                ed_header, text=f"{it['name']} ({unit})",
                font=(FONT_NAME, 9), fg="#b2dfdb", bg="#004d40"
            ).pack(anchor="w")

            # Body
            ed_body = tk.Frame(edit_dlg, bg="#f8fafc", padx=20, pady=12)
            ed_body.pack(fill="both", expand=True)

            # Info box
            info_box = tk.Frame(ed_body, bg="#e0f2fe", padx=10, pady=6, relief="solid", bd=1)
            info_box.pack(fill="x", pady=(0, 10))
            tk.Label(
                info_box,
                text=f"📦 Batas Min. Order (MOQ): {moq} {unit}    |    🔢 Kelipatan: {frac} {unit}\nHarga Satuan: {format_rupiah(it['buy_price'])}",
                font=(FONT_NAME, 8, "bold"), fg="#0369a1", bg="#e0f2fe", justify="left"
            ).pack(anchor="w")

            # Input field
            ed_row = tk.Frame(ed_body, bg="#f8fafc")
            ed_row.pack(fill="x", pady=5)
            tk.Label(ed_row, text="Qty Order Baru *:", font=(FONT_NAME, 9, "bold"), fg="#1e293b", bg="#f8fafc").pack(side="left")
            ent_edit_qty = tk.Entry(
                ed_row, font=(FONT_NAME, 11, "bold"), bg="#ffffff", fg="#0f172a",
                relief="solid", bd=1, highlightthickness=1, highlightcolor="#0284c7", width=10, justify="center"
            )
            ent_edit_qty.insert(0, str(cur_qty))
            ent_edit_qty.pack(side="left", padx=(8, 4), ipady=3)
            tk.Label(ed_row, text=unit, font=(FONT_NAME, 9, "bold"), fg="#475569", bg="#f8fafc").pack(side="left")
            ent_edit_qty.focus_set()
            ent_edit_qty.selection_range(0, "end")

            def _save_edit():
                try:
                    new_q = int(ent_edit_qty.get().strip())
                    if new_q <= 0: raise Exception()
                except Exception:
                    messagebox.showerror("Error", "Qty order harus bilangan bulat > 0!", parent=edit_dlg)
                    return

                # 1. Validasi Batas Minimal (MOQ)
                if new_q < moq:
                    messagebox.showwarning(
                        "Batas Minimum Order (MOQ)",
                        f"Jumlah order ({new_q} {unit}) kurang dari batas minimal pemesanan supplier ({moq} {unit})!",
                        parent=edit_dlg
                    )
                    return

                # 2. Validasi Kelipatan / Fraction
                if frac > 1 and (new_q % frac != 0):
                    rounded_q = math.ceil(new_q / frac) * frac
                    msg = (
                        f"Produk '{it['name']}' memiliki kelipatan pemesanan/kemasan {frac} {unit}.\n\n"
                        f"Qty yang Anda input ({new_q} {unit}) bukan kelipatan {frac}.\n"
                        f"Apakah Anda ingin membulatkan Qty ke {rounded_q} {unit}?"
                    )
                    if messagebox.askyesno("Konfirmasi Kelipatan Order", msg, parent=edit_dlg):
                        new_q = rounded_q
                    else:
                        return

                it["qty"] = new_q
                it["subtotal"] = new_q * it["buy_price"]
                _refresh_po_table()
                edit_dlg.destroy()

            # Buttons
            ed_btns = tk.Frame(ed_body, bg="#f8fafc")
            ed_btns.pack(fill="x", pady=(12, 0))
            tk.Button(
                ed_btns, text="Simpan Qty", font=(FONT_NAME, 9, "bold"),
                bg="#0284c7", fg="#ffffff", activebackground="#0369a1", activeforeground="#ffffff",
                relief="flat", cursor="hand2", padx=14, pady=4, command=_save_edit
            ).pack(side="right", padx=(6, 0))

            tk.Button(
                ed_btns, text="Batal", font=(FONT_NAME, 9),
                bg="#e2e8f0", fg="#475569", relief="flat", cursor="hand2", padx=10, pady=4,
                command=edit_dlg.destroy
            ).pack(side="right")

            ent_edit_qty.bind("<Return>", lambda e: _save_edit())
            edit_dlg.bind("<Escape>", lambda e: edit_dlg.destroy())

        tree_po_items.bind("<Double-1>", lambda e: _edit_po_item_qty())

        def _remove_po_item():
            sel = tree_po_items.selection()
            if sel:
                idx = int(sel[0])
                if 0 <= idx < len(po_items_data):
                    del po_items_data[idx]
                    _refresh_po_table()

        tbl_ctrl = tk.Frame(card, bg="#ffffff")
        tbl_ctrl.pack(fill="x", pady=(2, 2))

        btn_edit_item = tk.Button(
            tbl_ctrl, text="✏️ Ubah Qty Order", font=(FONT_NAME, 8, "bold"),
            bg="#f0f9ff", fg="#0284c7", relief="solid", bd=1, cursor="hand2", padx=8, pady=2,
            command=_edit_po_item_qty
        )
        btn_edit_item.pack(side="left", padx=(0, 6))

        btn_del_item = tk.Button(
            tbl_ctrl, text="🗑️ Hapus Baris Terpilih", font=(FONT_NAME, 8),
            bg="#fef2f2", fg="#dc2626", relief="solid", bd=1, cursor="hand2", padx=8, pady=2,
            command=_remove_po_item
        )
        btn_del_item.pack(side="left")

        lbl_loading = tk.Label(tbl_ctrl, text="", font=(FONT_NAME, 9, "bold"), fg=COLOR_YELLOW, bg="#ffffff")
        lbl_loading.pack(side="left", padx=10)

        lbl_total = tk.Label(tbl_ctrl, text="Total Estimasi PO: Rp 0", font=(FONT_NAME, 10, "bold"), fg="#0f172a", bg="#ffffff")
        lbl_total.pack(side="right")

        def _refresh_po_table():
            for r in tree_po_items.get_children():
                tree_po_items.delete(r)
            tot = 0.0
            for idx, it in enumerate(po_items_data):
                tot += it["subtotal"]
                tree_po_items.insert("", "end", iid=str(idx), values=(
                    idx + 1, it["name"], f"{it['qty']} {it['unit']}",
                    format_rupiah(it["buy_price"]), format_rupiah(it["subtotal"])
                ))
            lbl_total.configure(text=f"Total Estimasi PO: {format_rupiah(tot)}")

        def _submit_po():
            if not po_items_data:
                messagebox.showwarning("Peringatan", "Daftar barang dalam PO masih kosong!", parent=dlg)
                return
            if not cb_supp.get():
                messagebox.showerror("Error", "Pilih Supplier tujuan!", parent=dlg)
                return

            supp_id = int(cb_supp.get().split()[0])
            pr_id = int(cb_pr_ref.get().split()[0]) if cb_pr_ref.current() > 0 else None

            payload = {
                "store_id": client_config.get("store_id", 1),
                "supplier_id": supp_id,
                "request_id": pr_id,
                "expected_delivery_date": ent_exp_date.get().strip(),
                "payment_term": cb_term.get(),
                "tax_percent": 0.0,
                "notes": f"PO Pengadaan Toko ({cb_term.get()})",
                "items": [{"product_id": it["product_id"], "ordered_qty": it["qty"], "buy_price": it["buy_price"]} for it in po_items_data]
            }

            btn_save_po.configure(state="disabled", text="Menerbitkan PO...")
            lbl_loading.configure(text="Sedang membuat nomor Purchase Order resmi...")

            def _task(): return api_client.create_purchase_order(payload)

            def _on_done(res):
                if not dlg.winfo_exists(): return
                messagebox.showinfo("Sukses", res["message"], parent=dlg)
                dlg.destroy()
                self.load_data()

            def _on_err(err):
                if not dlg.winfo_exists(): return
                lbl_loading.configure(text="")
                btn_save_po.configure(state="normal", text="Terbitkan Purchase Order (PO)")
                messagebox.showerror("Gagal", str(err), parent=dlg)

            run_in_background(_task, on_done=_on_done, on_error=_on_err, root=dlg)

        btn_save_po.configure(command=_submit_po)
        center_window(dlg, 980, 680, getattr(self, "main_app", None) or self.winfo_toplevel())

    def print_selected_po(self, target_po=None):
        if target_po:
            po = target_po
        else:
            sel = self.tree_po.selection()
            if not sel:
                messagebox.showinfo("Pilih PO", "Pilih baris Purchase Order yang ingin dicetak!", parent=self)
                return
            po = next((p for p in self.po_list if p["id"] == int(sel[0])), None)
            if not po: return

        txt = f"==================================================\n"
        txt += f"         SURAT PESANAN / PURCHASE ORDER (PO)     \n"
        txt += f"==================================================\n"
        txt += f"Nomor PO      : {po.get('po_no', '-')}\n"
        txt += f"Tanggal Order : {po.get('order_date', '-')}\n"
        txt += f"Est. Kirim    : {po.get('expected_delivery_date', '-')}\n"
        txt += f"Supplier      : {po.get('supplier_name', '-')}\n"
        txt += f"Termin Bayar  : {po.get('payment_term', 'TEMPO')} (Jatuh Tempo: {po.get('payment_due_date', '-')})\n"
        txt += f"Dibuat Oleh   : {po.get('created_by_name', po.get('created_by', 'Admin'))}\n"
        txt += f"Status        : {po.get('status', '-')}\n"
        txt += "-" * 50 + "\n"
        txt += f"{'PRODUK':<22} {'QTY':>6} {'HARGA':>10} {'SUBTOTAL':>10}\n"
        txt += "-" * 50 + "\n"
        for it in po.get("items", []):
            q_str = f"{it.get('ordered_qty', 0)} {it.get('unit', '')}".strip()
            txt += f"{it.get('product_name', '-')[:20]:<22} {q_str:>6} {it.get('buy_price', 0):>10,.0f} {it.get('subtotal', 0):>10,.0f}\n"
        txt += "-" * 50 + "\n"
        txt += f"GRAND TOTAL   : {format_rupiah(po.get('grand_total', 0))}\n"
        txt += "==================================================\n"
        txt += "Harap kirim barang sesuai spesifikasi di atas.\n"
        ReceiptDialog(self, f"Surat Pesanan PO {po['po_no']}", txt)

    def view_selected_po_details(self):
        sel = self.tree_po.selection()
        if not sel:
            messagebox.showinfo("Pilih PO", "Pilih baris Purchase Order yang ingin dilihat detailnya!", parent=self)
            return
        po = next((p for p in self.po_list if p["id"] == int(sel[0])), None)
        if not po:
            return

        self.open_view_po_detail_dialog(po)

    def open_view_po_detail_dialog(self, po):
        dlg = tk.Toplevel(self)
        dlg.title(f"Detail Purchase Order - {po.get('po_no', '-')}")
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
            header, text="📦", font=(FONT_NAME, 18),
            bg="#00b4d8", fg="#004d40", width=2, height=1, relief="solid", bd=1
        )
        lbl_badge.pack(side="left", padx=(0, 14))

        title_box = tk.Frame(header, bg="#004d40")
        title_box.pack(side="left", fill="y")

        tk.Label(
            title_box, text=f"Detail Purchase Order: {po.get('po_no', '-')}",
            font=(FONT_NAME, 15, "bold"), fg="#38bdf8", bg="#004d40"
        ).pack(anchor="w")

        tk.Label(
            title_box, text="Rincian Dokumen Resmi Surat Pesanan Barang ke Supplier Mitra",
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
            bottom_bar, text="🖨️ Cetak Lembar PO", font=(FONT_NAME, 10, "bold"),
            bg="#0284c7", fg="#ffffff", activebackground="#0369a1", activeforeground="#ffffff",
            relief="flat", cursor="hand2", padx=18, pady=6, command=lambda: self.print_selected_po(po)
        )
        btn_print_inside.pack(side="right", padx=(0, 10))

        # 3. MAIN CARD CONTAINER
        card = tk.Frame(dlg, bg="#ffffff", padx=18, pady=14, relief="solid", bd=1)
        card.pack(fill="both", expand=True, padx=14, pady=(8, 8))

        # Information Section (3 columns grid layout)
        info_frame = tk.Frame(card, bg="#f8fafc", padx=16, pady=12, relief="solid", bd=1)
        info_frame.pack(fill="x", pady=(0, 10))

        info_frame.columnconfigure(0, weight=1)
        info_frame.columnconfigure(1, weight=1)
        info_frame.columnconfigure(2, weight=1)

        # Status badge color mapping
        status_colors = {
            "ORDERED": ("#e0f2fe", "#0369a1"),
            "RECEIVED": ("#dcfce7", "#15803d"),
            "PARTIAL": ("#fef3c7", "#b45309"),
            "CANCELLED": ("#fee2e2", "#b91c1c")
        }
        st_bg, st_fg = status_colors.get(po.get("status"), ("#f1f5f9", "#475569"))

        # Column 1: Dokumen & Tanggal
        col1 = tk.Frame(info_frame, bg="#f8fafc")
        col1.grid(row=0, column=0, sticky="nsew", padx=(0, 14))

        c1_r1 = tk.Frame(col1, bg="#f8fafc")
        c1_r1.pack(fill="x", pady=2)
        tk.Label(c1_r1, text="Nomor PO:", font=(FONT_NAME, 9, "bold"), fg="#475569", bg="#f8fafc", width=11, anchor="w").pack(side="left")
        tk.Label(c1_r1, text=po.get("po_no", "-"), font=(FONT_NAME, 10, "bold"), fg="#0f172a", bg="#f8fafc", anchor="w").pack(side="left")

        c1_r2 = tk.Frame(col1, bg="#f8fafc")
        c1_r2.pack(fill="x", pady=2)
        tk.Label(c1_r2, text="Tgl Order:", font=(FONT_NAME, 9, "bold"), fg="#475569", bg="#f8fafc", width=11, anchor="w").pack(side="left")
        tk.Label(c1_r2, text=po.get("order_date", "-"), font=(FONT_NAME, 9), fg="#1e293b", bg="#f8fafc", anchor="w").pack(side="left")

        c1_r3 = tk.Frame(col1, bg="#f8fafc")
        c1_r3.pack(fill="x", pady=2)
        tk.Label(c1_r3, text="Est. Kirim:", font=(FONT_NAME, 9, "bold"), fg="#475569", bg="#f8fafc", width=11, anchor="w").pack(side="left")
        tk.Label(c1_r3, text=po.get("expected_delivery_date", "-"), font=(FONT_NAME, 9), fg="#1e293b", bg="#f8fafc", anchor="w").pack(side="left")

        # Column 2: Supplier & Termin
        col2 = tk.Frame(info_frame, bg="#f8fafc")
        col2.grid(row=0, column=1, sticky="nsew", padx=(0, 14))

        c2_r1 = tk.Frame(col2, bg="#f8fafc")
        c2_r1.pack(fill="x", pady=2)
        tk.Label(c2_r1, text="Supplier:", font=(FONT_NAME, 9, "bold"), fg="#475569", bg="#f8fafc", width=11, anchor="w").pack(side="left")
        tk.Label(c2_r1, text=po.get("supplier_name", "-"), font=(FONT_NAME, 10, "bold"), fg="#0f172a", bg="#f8fafc", anchor="w").pack(side="left")

        c2_r2 = tk.Frame(col2, bg="#f8fafc")
        c2_r2.pack(fill="x", pady=2)
        tk.Label(c2_r2, text="Termin:", font=(FONT_NAME, 9, "bold"), fg="#475569", bg="#f8fafc", width=11, anchor="w").pack(side="left")
        term_txt = f"{po.get('payment_term', 'CASH')} (Tempo: {po.get('payment_due_date', '-')})"
        tk.Label(c2_r2, text=term_txt, font=(FONT_NAME, 9), fg="#1e293b", bg="#f8fafc", anchor="w").pack(side="left")

        c2_r3 = tk.Frame(col2, bg="#f8fafc")
        c2_r3.pack(fill="x", pady=2)
        tk.Label(c2_r3, text="Catatan:", font=(FONT_NAME, 9, "bold"), fg="#475569", bg="#f8fafc", width=11, anchor="w").pack(side="left")
        tk.Label(c2_r3, text=po.get("notes", "-"), font=(FONT_NAME, 9, "italic"), fg="#64748b", bg="#f8fafc", anchor="w").pack(side="left")

        # Column 3: Status PO & Pembuat PO
        col3 = tk.Frame(info_frame, bg="#f8fafc")
        col3.grid(row=0, column=2, sticky="nsew")

        c3_r1 = tk.Frame(col3, bg="#f8fafc")
        c3_r1.pack(fill="x", pady=2)
        tk.Label(c3_r1, text="Status PO:", font=(FONT_NAME, 9, "bold"), fg="#475569", bg="#f8fafc", width=11, anchor="w").pack(side="left")
        lbl_status = tk.Label(
            c3_r1, text=f"  {po.get('status', '-')}  ",
            font=(FONT_NAME, 9, "bold"), fg=st_fg, bg=st_bg, relief="solid", bd=1, padx=6, pady=2
        )
        lbl_status.pack(side="left")

        c3_r2 = tk.Frame(col3, bg="#f8fafc")
        c3_r2.pack(fill="x", pady=2)
        tk.Label(c3_r2, text="Pembuat PO:", font=(FONT_NAME, 9, "bold"), fg="#475569", bg="#f8fafc", width=11, anchor="w").pack(side="left")
        tk.Label(c3_r2, text=po.get("created_by_name", po.get("created_by", "Admin")), font=(FONT_NAME, 9), fg="#1e293b", bg="#f8fafc", anchor="w").pack(side="left")

        # Rekapan Summary Box
        items = po.get("items", [])
        total_items_count = len(items)
        total_qty = sum(int(it.get("ordered_qty", 0) or 0) for it in items)
        unit_counts = {}
        for it in items:
            u = it.get("unit", "PCS")
            unit_counts[u] = unit_counts.get(u, 0) + int(it.get("ordered_qty", 0) or 0)
        unit_summary_str = ", ".join([f"{qty} {u}" for u, qty in unit_counts.items()]) if unit_counts else f"{total_qty} Unit"

        recap_box = tk.Frame(card, bg="#f0fdf4", padx=14, pady=8, relief="solid", bd=1)
        recap_box.pack(fill="x", pady=(0, 10))

        tk.Label(
            recap_box,
            text=f"📊 REKAPAN ORDER:  {total_items_count} Macam Produk   |   Total Qty: {unit_summary_str}",
            font=(FONT_NAME, 9, "bold"), fg="#166534", bg="#f0fdf4"
        ).pack(side="left")

        tk.Label(
            recap_box,
            text=f"Total Nilai PO: {format_rupiah(po.get('grand_total', 0))}",
            font=(FONT_NAME, 11, "bold"), fg="#15803d", bg="#f0fdf4"
        ).pack(side="right")

        # Table of Items
        tbl_frame = tk.Frame(card, bg="#ffffff")
        tbl_frame.pack(fill="both", expand=True)

        cols = ("no", "barcode", "name", "qty", "price", "subtotal")
        tree_dtl = ttk.Treeview(tbl_frame, columns=cols, show="headings", height=8)
        tree_dtl.heading("no", text="No.")
        tree_dtl.heading("barcode", text="Barcode")
        tree_dtl.heading("name", text="Nama Produk")
        tree_dtl.heading("qty", text="Qty Order")
        tree_dtl.heading("price", text="Harga Satuan")
        tree_dtl.heading("subtotal", text="Subtotal Estimasi")

        tree_dtl.column("no", width=40, minwidth=40, anchor="center")
        tree_dtl.column("barcode", width=130, minwidth=110, anchor="center")
        tree_dtl.column("name", width=280, minwidth=200, anchor="w")
        tree_dtl.column("qty", width=110, minwidth=80, anchor="center")
        tree_dtl.column("price", width=130, minwidth=100, anchor="e")
        tree_dtl.column("subtotal", width=150, minwidth=120, anchor="e")

        sb_dtl_y = ttk.Scrollbar(tbl_frame, orient="vertical", command=tree_dtl.yview)
        tree_dtl.configure(yscrollcommand=sb_dtl_y.set)
        tree_dtl.pack(side="left", fill="both", expand=True)
        sb_dtl_y.pack(side="right", fill="y")

        for idx, it in enumerate(items):
            qty_str = f"{it.get('ordered_qty', 0)} {it.get('unit', 'PCS')}"
            tree_dtl.insert("", "end", values=(
                idx + 1,
                it.get("barcode", "-"),
                it.get("product_name", "-"),
                qty_str,
                format_rupiah(it.get("buy_price", 0)),
                format_rupiah(it.get("subtotal", 0))
            ))


# Aliases
PurchaseOrderView = ProcurementPOView
