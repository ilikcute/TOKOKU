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
from desktop.views.datepicker_modal import DatePickerModal
from desktop.views.pagination_helper import TablePaginator
from desktop.views.button_helper import (
    create_btn_primary, create_btn_success, create_btn_danger,
    create_btn_secondary, create_btn_outline
)


class ProcurementPRView(tk.Frame):
    """
    Halaman Terpisah: Pengajuan Permintaan Pembelian (Purchase Request / PR)
    Fitur:
    - Filter Status & Supplier
    - Pencarian Cepat
    - Buat PR Baru
    - Approval / Reject PR oleh Supervisor/Manager
    - Detail PR & Cetak Lembar PR
    - Tabel Interaktif dengan Pagination
    """
    def __init__(self, parent, main_app):
        super().__init__(parent, bg=BG_MAIN)
        self.main_app = main_app

        self.suppliers = []
        self.products = []
        self.pr_list = []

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
            text="📋 PENGAJUAN PERMINTAAN PEMBELIAN (PURCHASE REQUEST / PR)",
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
        self.cb_pr_filter = ttk.Combobox(tb, values=["ALL", "PENDING", "APPROVED", "REJECTED", "CONVERTED_TO_PO"], state="readonly", width=14)
        self.cb_pr_filter.current(0)
        self.cb_pr_filter.pack(side="left", padx=(0, 8), ipady=2)
        self.cb_pr_filter.bind("<<ComboboxSelected>>", lambda e: self._render_pr())

        tk.Label(tb, text="🏢 Supplier:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left", padx=(0, 4))
        self.cb_pr_supp_filter = ttk.Combobox(tb, values=["Semua Supplier"], state="readonly", width=18)
        self.cb_pr_supp_filter.current(0)
        self.cb_pr_supp_filter.pack(side="left", padx=(0, 8), ipady=2)
        self.cb_pr_supp_filter.bind("<<ComboboxSelected>>", lambda e: self._render_pr())

        tk.Label(tb, text="Cari:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left", padx=(0, 4))
        self.ent_search_pr = ctk.CTkEntry(
            tb, placeholder_text="No. PR / Pemohon / Catatan...", font=(FONT_NAME, 9),
            fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, placeholder_text_color=TEXT_PLACEHOLDER,
            border_color=BORDER_DEFAULT, corner_radius=6, height=28, width=160
        )
        self.ent_search_pr.pack(side="left", padx=(0, 8))
        self.ent_search_pr.bind("<KeyRelease>", lambda e: self._render_pr())
        attach_focus_lifecycle(self.ent_search_pr)

        btn_reset_pr = create_btn_outline(tb, text="↺ Reset", command=self._reset_pr_filters)
        btn_reset_pr.pack(side="left", padx=(0, 10))

        btn_add = create_btn_success(
            tb, text="+ Buat Pengajuan (PR)", command=self.open_add_pr_dialog
        )
        btn_add.pack(side="left", padx=3)

        self.btn_appr = create_btn_primary(
            tb, text="✅ Setujui (Approve)", command=self.approve_selected_pr
        )
        self.btn_appr.pack(side="left", padx=3)

        self.btn_rej = create_btn_danger(
            tb, text="❌ Tolak PR", command=self.reject_selected_pr
        )
        self.btn_rej.pack(side="left", padx=3)

        btn_view = create_btn_secondary(
            tb, text="🔍 Detail PR", command=self.view_selected_pr_details
        )
        btn_view.pack(side="left", padx=3)

        # Table
        tbl_box = tk.Frame(f, bg=BG_SURFACE_CARD)
        tbl_box.pack(fill="both", expand=True, padx=12, pady=4)

        cols = ("no", "req_no", "supplier", "req_date", "req_due", "requester", "items_count", "approver", "status", "notes")
        self.tree_pr = ttk.Treeview(tbl_box, columns=cols, show="headings", height=12)
        self.tree_pr.heading("no", text="No.")
        self.tree_pr.heading("req_no", text="Nomor PR")
        self.tree_pr.heading("supplier", text="Target Supplier")
        self.tree_pr.heading("req_date", text="Tgl Pengajuan")
        self.tree_pr.heading("req_due", text="Tgl Dibutuhkan")
        self.tree_pr.heading("requester", text="Pemohon (Staff)")
        self.tree_pr.heading("items_count", text="Jml Item")
        self.tree_pr.heading("approver", text="Disetujui Oleh")
        self.tree_pr.heading("status", text="Status")
        self.tree_pr.heading("notes", text="Catatan Kebutuhan")

        self.tree_pr.column("no", width=35, anchor="center")
        self.tree_pr.column("req_no", width=130, anchor="center")
        self.tree_pr.column("supplier", width=180, anchor="w")
        self.tree_pr.column("req_date", width=95, anchor="center")
        self.tree_pr.column("req_due", width=95, anchor="center")
        self.tree_pr.column("requester", width=120, anchor="w")
        self.tree_pr.column("items_count", width=70, anchor="center")
        self.tree_pr.column("approver", width=115, anchor="w")
        self.tree_pr.column("status", width=110, anchor="center")
        self.tree_pr.column("notes", width=180, anchor="w")

        sb = ttk.Scrollbar(tbl_box, orient="vertical", command=self.tree_pr.yview)
        self.tree_pr.configure(yscrollcommand=sb.set)
        self.tree_pr.pack(fill="both", expand=True, side="left")
        sb.pack(fill="y", side="right")

        self.tree_pr.bind("<Double-1>", lambda e: self.view_selected_pr_details())
        self.tree_pr.bind("<<TreeviewSelect>>", lambda e: self._update_pr_action_buttons())

        # Pagination
        self.paginator_pr = TablePaginator(f, self._render_pr, page_size=15, bg=BG_SURFACE_CARD, fg=TEXT_PRIMARY)
        self.paginator_pr.pack(fill="x", side="bottom", padx=12, pady=(0, 8))

    def _reset_pr_filters(self):
        self.cb_pr_filter.set("ALL")
        self.cb_pr_supp_filter.set("Semua Supplier")
        self.ent_search_pr.delete(0, "end")
        self._render_pr()

    def _render_pr(self):
        for row in self.tree_pr.get_children():
            self.tree_pr.delete(row)

        flt = self.cb_pr_filter.get()
        supp_flt = self.cb_pr_supp_filter.get()
        q = self.ent_search_pr.get().strip().lower()

        filtered = []
        for r in self.pr_list:
            if flt and flt != "ALL" and r.get("status") != flt:
                continue
            if supp_flt and supp_flt != "Semua Supplier" and r.get("supplier_name") != supp_flt:
                continue
            if q:
                req_no = str(r.get("request_no", "")).lower()
                req_usr = str(r.get("requester_name", "")).lower()
                req_supp = str(r.get("supplier_name", "")).lower()
                req_notes = str(r.get("notes", "")).lower()
                if q not in req_no and q not in req_usr and q not in req_supp and q not in req_notes:
                    continue
            filtered.append(r)

        page_items, start_idx = self.paginator_pr.get_slice(filtered)
        for idx, r in enumerate(page_items):
            self.tree_pr.insert("", "end", iid=str(r["id"]), values=(
                start_idx + idx + 1,
                r["request_no"],
                r.get("supplier_name", "-"),
                r["request_date"],
                r["required_date"],
                r["requester_name"],
                f"{r['items_count']} Item",
                r["approver_name"],
                r["status"],
                r["notes"]
            ))
        self._update_pr_action_buttons()

    def _update_pr_action_buttons(self):
        if not hasattr(self, "btn_appr") or not hasattr(self, "btn_rej"):
            return
        sel = self.tree_pr.selection()
        if not sel:
            self.btn_appr.configure(state="normal")
            self.btn_rej.configure(state="normal")
            return
        try:
            req_id = int(sel[0])
            req = next((r for r in self.pr_list if r["id"] == req_id), None)
        except Exception:
            req = None

        if not req:
            self.btn_appr.configure(state="normal")
            self.btn_rej.configure(state="normal")
            return

        st = req.get("status", "")
        if st == "PENDING":
            self.btn_appr.configure(state="normal")
            self.btn_rej.configure(state="normal")
        elif st in ("APPROVED", "REJECTED", "CONVERTED_TO_PO"):
            # Jika sudah Approve tidak bisa di-Reject, jika sudah Reject tidak bisa di-Approve
            self.btn_appr.configure(state="disabled")
            self.btn_rej.configure(state="disabled")
        else:
            self.btn_appr.configure(state="normal")
            self.btn_rej.configure(state="normal")

    def load_data(self):
        """Memuat data PR, Supplier, dan Produk dari backend API"""
        def _task():
            store_id = client_config.get("store_id", 1)
            pr_data = api_client.get_purchase_requests(store_id=store_id) or []
            supp_data = api_client.get_suppliers() or []
            prod_data = api_client.get_products() or []
            return pr_data, supp_data, prod_data

        def _on_done(result):
            if not self.winfo_exists():
                return
            pr_data, supp_data, prod_data = result
            self.pr_list = pr_data
            self.suppliers = supp_data
            self.products = prod_data

            supp_names = ["Semua Supplier"] + [s["name"] for s in supp_data if s.get("name")]
            self.cb_pr_supp_filter.configure(values=supp_names)
            if self.cb_pr_supp_filter.get() not in supp_names:
                self.cb_pr_supp_filter.set("Semua Supplier")

            self._render_pr()

        def _on_err(err):
            if self.winfo_exists():
                messagebox.showerror("Error", f"Gagal memuat data pengajuan pembelian: {err}", parent=self)

        run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)

    def open_add_pr_dialog(self):
        import math
        dlg = tk.Toplevel(self)
        dlg.title("Buat Pengajuan Permintaan Pembelian (PR)")
        dlg.geometry("1020x720")
        dlg.minsize(920, 620)
        dlg.resizable(True, True)
        dlg.configure(bg="#004d40")
        try:
            dlg.grab_set()
        except Exception:
            pass
        center_window(dlg, 1020, 720, getattr(self, "main_app", None) or self.winfo_toplevel())

        # 1. HEADER (DEEP TEAL WITH BADGE)
        header = tk.Frame(dlg, bg="#004d40", height=60, padx=20, pady=10)
        header.pack(fill="x", side="top")

        lbl_badge = tk.Label(
            header, text="📝", font=(FONT_NAME, 18),
            bg="#00b4d8", fg="#004d40", width=2, height=1, relief="solid", bd=1
        )
        lbl_badge.pack(side="left", padx=(0, 14))

        title_box = tk.Frame(header, bg="#004d40")
        title_box.pack(side="left", fill="y")

        tk.Label(
            title_box, text="Pengajuan Permintaan Pembelian (PR)",
            font=(FONT_NAME, 15, "bold"), fg="#38bdf8", bg="#004d40"
        ).pack(anchor="w")

        tk.Label(
            title_box, text="Buat Formulir Permintaan Pengadaan Barang Retail ke Purchasing",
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

        # 2. BOTTOM ACTION BUTTONS (PACK FIRST TO PREVENT CLIPPING)
        bottom_bar = tk.Frame(dlg, bg="#004d40", padx=16, pady=10)
        bottom_bar.pack(fill="x", side="bottom")

        btn_cancel = tk.Button(
            bottom_bar, text="Batal", font=(FONT_NAME, 10, "bold"),
            bg="#64748b", fg="#ffffff", activebackground="#475569", activeforeground="#ffffff",
            relief="flat", cursor="hand2", padx=16, pady=6, command=dlg.destroy
        )
        btn_cancel.pack(side="right")

        btn_submit = tk.Button(
            bottom_bar, text="Kirim Pengajuan (PR)", font=(FONT_NAME, 10, "bold"),
            bg="#059669", fg="#ffffff", activebackground="#047857", activeforeground="#ffffff",
            relief="flat", cursor="hand2", padx=18, pady=6
        )
        btn_submit.pack(side="right", padx=(0, 10))

        # 3. MAIN CARD CONTAINER
        card = tk.Frame(dlg, bg="#ffffff", padx=16, pady=12, relief="solid", bd=1)
        card.pack(fill="both", expand=True, padx=14, pady=(8, 8))

        # Header fields
        top_row = tk.Frame(card, bg="#ffffff")
        top_row.pack(fill="x", pady=(0, 6))

        tk.Label(top_row, text="Target Supplier *:", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#ffffff").pack(side="left")
        supp_choices = ["(Pilih Supplier / Bebas)"] + [f"{s['id']} - {s['name']}" for s in self.suppliers]
        cb_pr_supp = ttk.Combobox(top_row, values=supp_choices, state="readonly", width=32)
        cb_pr_supp.current(0)
        cb_pr_supp.pack(side="left", padx=(6, 16), ipady=2)

        tk.Label(top_row, text="Tgl Dibutuhkan *:", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#ffffff").pack(side="left")
        ent_due = tk.Entry(top_row, font=(FONT_NAME, 10), bg="#f8fafc", fg="#0f172a", relief="solid", bd=1, highlightthickness=1, highlightcolor="#0284c7", width=11, justify="center")
        ent_due.insert(0, date.today().strftime("%Y-%m-%d"))
        ent_due.pack(side="left", padx=(6, 2), ipady=3)

        btn_due_cal = tk.Button(
            top_row, text="📅", font=(FONT_NAME, 9),
            bg="#f1f5f9", fg="#0f172a", activebackground="#e2e8f0",
            relief="solid", bd=1, cursor="hand2", padx=6, pady=2,
            command=lambda: DatePickerModal(dlg, ent_due, ent_due.get(), title="Pilih Tanggal Dibutuhkan")
        )
        btn_due_cal.pack(side="left", padx=(0, 10))

        notes_row = tk.Frame(card, bg="#ffffff")
        notes_row.pack(fill="x", pady=(0, 8))

        tk.Label(notes_row, text="Catatan Keperluan:", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#ffffff").pack(side="left")
        ent_notes = tk.Entry(notes_row, font=(FONT_NAME, 10), bg="#f8fafc", fg="#0f172a", relief="solid", bd=1, highlightthickness=1, highlightcolor="#0284c7")
        ent_notes.insert(0, "Pengisian stok reguler toko")
        ent_notes.pack(side="left", fill="x", expand=True, padx=(6, 0), ipady=3)

        # ---------------------------------------------------------------------
        # Item Selector Box (Structured Responsive Layout)
        # ---------------------------------------------------------------------
        sel_box = tk.Frame(card, bg="#f8fafc", padx=12, pady=8, relief="solid", bd=1)
        sel_box.pack(fill="x", pady=(0, 6))

        # Baris A: Dropdown Produk & Pemasok & Lead Time
        sel_r1 = tk.Frame(sel_box, bg="#f8fafc")
        sel_r1.pack(fill="x", pady=(0, 4))

        tk.Label(sel_r1, text="Pilih Produk *:", font=(FONT_NAME, 9, "bold"), fg="#1e293b", bg="#f8fafc").pack(side="left", padx=(0, 6))
        cb_prod = ttk.Combobox(sel_r1, values=[], state="readonly", width=36)
        cb_prod.pack(side="left", padx=(0, 10), ipady=2)

        lbl_prod_supp = tk.Label(sel_r1, text="🏢 Pemasok: -", font=(FONT_NAME, 9, "bold"), fg="#0284c7", bg="#f8fafc")
        lbl_prod_supp.pack(side="left", padx=(0, 12))

        lbl_lead_time = tk.Label(sel_r1, text="🚚 Lead Time: 3 Hari", font=(FONT_NAME, 8, "bold"), fg="#475569", bg="#f8fafc")
        lbl_lead_time.pack(side="left")

        # Baris B: Acuan Stok On Hand (SOH), Laju Sales (ADS), Buffer ROP Dinamis, & Kelipatan (2-Row Metrics for Crisp Legibility)
        sel_r2 = tk.Frame(sel_box, bg="#e2e8f0", padx=8, pady=4)
        sel_r2.pack(fill="x", pady=(0, 6))

        sel_r2_line1 = tk.Frame(sel_r2, bg="#e2e8f0")
        sel_r2_line1.pack(fill="x", pady=(1, 2))

        lbl_soh = tk.Label(
            sel_r2_line1, text="📦 SOH: 0 PCS",
            font=(FONT_NAME, 9, "bold"), fg="#0f172a", bg="#e2e8f0"
        )
        lbl_soh.pack(side="left", padx=(0, 16))

        lbl_ads = tk.Label(
            sel_r2_line1, text="🚀 Sales (ADS): 0.0/hr",
            font=(FONT_NAME, 8, "bold"), fg="#0369a1", bg="#e2e8f0"
        )
        lbl_ads.pack(side="left")

        sel_r2_line2 = tk.Frame(sel_r2, bg="#e2e8f0")
        sel_r2_line2.pack(fill="x", pady=(1, 1))

        lbl_buffer = tk.Label(
            sel_r2_line2, text="⚖️ Min (ROP): 0 | Max: 0",
            font=(FONT_NAME, 8, "bold"), fg="#475569", bg="#e2e8f0"
        )
        lbl_buffer.pack(side="left", padx=(0, 16))

        lbl_fraction = tk.Label(
            sel_r2_line2, text="📐 Kelipatan: 1 PCS | MOQ: 1 PCS",
            font=(FONT_NAME, 8, "bold"), fg="#b45309", bg="#e2e8f0"
        )
        lbl_fraction.pack(side="left")

        # Baris C: Input Qty Diminta, Saran Order Cerdas, dan Tombol Tambah
        sel_r3 = tk.Frame(sel_box, bg="#f8fafc")
        sel_r3.pack(fill="x")

        tk.Label(sel_r3, text="Qty Diminta *:", font=(FONT_NAME, 9, "bold"), fg="#1e293b", bg="#f8fafc").pack(side="left", padx=(0, 4))
        ent_qty = tk.Entry(sel_r3, font=(FONT_NAME, 10, "bold"), bg="#ffffff", fg="#0f172a", relief="solid", bd=1, highlightthickness=1, highlightcolor="#0284c7", width=8)
        ent_qty.insert(0, "10")
        ent_qty.pack(side="left", padx=(0, 4), ipady=3)

        lbl_unit_badge = tk.Label(sel_r3, text="PCS", font=(FONT_NAME, 9, "bold"), fg="#475569", bg="#f8fafc")
        lbl_unit_badge.pack(side="left", padx=(0, 10))

        lbl_suggested = tk.Label(sel_r3, text="💡 Saran Kebutuhan: -", font=(FONT_NAME, 8, "bold"), fg="#059669", bg="#f8fafc")
        lbl_suggested.pack(side="left")

        items_table_data = []

        def _on_prod_select(e=None):
            if cb_prod.get() and not cb_prod.get().startswith("("):
                p_id = int(cb_prod.get().split()[0])
                prod = next((p for p in self.products if p["id"] == p_id), None)
                if prod:
                    s_name = prod.get("supplier_name", "-")
                    lbl_prod_supp.configure(text=f"🏢 Pemasok: {s_name}")

                    unit = prod.get("unit", "PCS")
                    lbl_unit_badge.configure(text=unit)

                    soh = int(prod.get("total_stock", 0))
                    wh_stk = int(prod.get("total_warehouse_stock", 0))
                    disp_stk = int(prod.get("total_display_stock", 0))

                    ads = float(prod.get("avg_daily_sales", 0.0) or 0.0)
                    lead_days = int(prod.get("lead_time_days", 3) or 3)
                    lbl_lead_time.configure(text=f"🚚 Lead Time: {lead_days} Hari Kirim")

                    # Sales movement velocity category
                    if ads >= 5.0:
                        speed_str = "Fast Moving 🔥"
                        ads_fg = "#dc2626"
                    elif ads >= 1.0:
                        speed_str = "Moderate ⚡"
                        ads_fg = "#0284c7"
                    elif ads > 0.0:
                        speed_str = "Slow Moving 🐢"
                        ads_fg = "#64748b"
                    else:
                        speed_str = "No Sales / Baru 📦"
                        ads_fg = "#64748b"

                    lbl_ads.configure(text=f"🚀 Sales: {ads:.1f} {unit}/hr ({speed_str})", fg=ads_fg)

                    dyn_min = int(prod.get("dynamic_min_stock", prod.get("min_warehouse_stock", 10)))
                    dyn_max = int(prod.get("dynamic_max_stock", prod.get("max_stock", 150)))

                    frac = int(prod.get("order_fraction", 1) or 1)
                    moq = int(prod.get("min_order_qty", 1) or 1)

                    # Update SOH label with color status
                    soh_color = "#059669" if soh > dyn_min else ("#d97706" if soh == dyn_min else "#dc2626")
                    lbl_soh.configure(
                        text=f"📦 SOH: {soh} {unit} (Gudang: {wh_stk}, Display: {disp_stk})",
                        fg=soh_color
                    )
                    lbl_buffer.configure(text=f"⚖️ Min (ROP): {dyn_min} | Max: {dyn_max}")
                    lbl_fraction.configure(text=f"📐 Kelipatan: {frac} {unit} | MOQ: {moq} {unit}")

                    # Calculate / get suggested order qty
                    suggested = int(prod.get("suggested_order_qty", 0))
                    if suggested <= 0:
                        deficit = max(0, dyn_max - soh)
                        if soh <= dyn_min:
                            suggested = max(int(math.ceil(deficit / frac) * frac), moq)
                        elif deficit > 0:
                            suggested = int(math.ceil(deficit / frac) * frac)
                        else:
                            suggested = 0

                    if frac > 1 and suggested > 0:
                        koli_cnt = suggested // frac
                        koli_str = f" (~{koli_cnt} Dus/Karton)"
                    else:
                        koli_str = ""

                    if suggested > 0:
                        lbl_suggested.configure(
                            text=f"💡 Saran Order: {suggested} {unit}{koli_str}",
                            fg="#059669"
                        )
                        ent_qty.delete(0, "end")
                        ent_qty.insert(0, str(suggested))
                    else:
                        lbl_suggested.configure(
                            text="💡 Stok Aman (Belum Butuh Order)",
                            fg="#475569"
                        )
                        ent_qty.delete(0, "end")
                        ent_qty.insert(0, str(moq))
            else:
                lbl_prod_supp.configure(text="🏢 Pemasok: -")
                lbl_lead_time.configure(text="🚚 Lead Time: -")
                lbl_soh.configure(text="📦 SOH: -", fg="#0f172a")
                lbl_ads.configure(text="🚀 Sales: -", fg="#0369a1")
                lbl_buffer.configure(text="⚖️ Min (ROP): - | Max: -")
                lbl_fraction.configure(text="📐 Kelipatan: - | MOQ: -")
                lbl_suggested.configure(text="💡 Saran Kebutuhan: -")

        cb_prod.bind("<<ComboboxSelected>>", _on_prod_select)

        def _refresh_product_list():
            selected_supp_id = None
            if cb_pr_supp.current() > 0:
                selected_supp_id = int(cb_pr_supp.get().split()[0])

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
                lbl_prod_supp.configure(text="🏢 Pemasok: Tidak ditemukan")
                lbl_lead_time.configure(text="🚚 Lead Time: -")
                lbl_soh.configure(text="📦 SOH: -", fg="#0f172a")
                lbl_ads.configure(text="🚀 Sales: -", fg="#0369a1")
                lbl_buffer.configure(text="⚖️ Min (ROP): - | Max: -")
                lbl_fraction.configure(text="📐 Kelipatan: - | MOQ: -")
                lbl_suggested.configure(text="💡 Saran Kebutuhan: -")
                btn_add_itm.configure(state="disabled")

        def _on_target_supplier_change(e=None):
            if items_table_data and cb_pr_supp.current() > 0:
                new_s_id = int(cb_pr_supp.get().split()[0])
                has_mismatch = any(it.get("supplier_id") and it.get("supplier_id") != new_s_id for it in items_table_data)
                if has_mismatch:
                    if messagebox.askyesno("Ganti Supplier", "Daftar item sebelumnya dari supplier berbeda akan dihapus. Lanjutkan?", parent=dlg):
                        items_table_data.clear()
                        _refresh_table()
            _refresh_product_list()

        cb_pr_supp.bind("<<ComboboxSelected>>", _on_target_supplier_change)

        def _add_item():
            if not cb_prod.get() or cb_prod.get().startswith("("):
                messagebox.showwarning("Peringatan", "Pilih produk yang valid terlebih dahulu!", parent=dlg)
                return
            p_id = int(cb_prod.get().split()[0])
            prod = next((p for p in self.products if p["id"] == p_id), None)
            if not prod: return
            try:
                q = int(ent_qty.get().strip())
                if q <= 0: raise Exception()
            except Exception:
                messagebox.showerror("Error", "Qty permintaan harus bilangan bulat > 0!", parent=dlg)
                return

            frac = int(prod.get("order_fraction", 1) or 1)
            moq = int(prod.get("min_order_qty", 1) or 1)
            unit = prod.get("unit", "PCS")

            # 1. Validasi Batas Minimal (MOQ)
            if q < moq:
                messagebox.showwarning(
                    "Batas Minimum Order (MOQ)",
                    f"Jumlah permintaan ({q} {unit}) kurang dari batas minimal pemesanan supplier ({moq} {unit})!",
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

            soh = int(prod.get("total_stock", 0))
            ads = float(prod.get("avg_daily_sales", 0.0) or 0.0)
            dyn_min = int(prod.get("dynamic_min_stock", prod.get("min_warehouse_stock", 10)))
            dyn_max = int(prod.get("dynamic_max_stock", prod.get("max_stock", 150)))

            existing = next((it for it in items_table_data if it["product_id"] == p_id), None)
            if existing:
                existing["qty"] += q
            else:
                items_table_data.append({
                    "product_id": p_id,
                    "name": prod["name"],
                    "supplier_id": prod.get("supplier_id"),
                    "supplier_name": prod.get("supplier_name", "-"),
                    "unit": unit,
                    "ads": ads,
                    "soh": soh,
                    "dyn_min": dyn_min,
                    "dyn_max": dyn_max,
                    "fraction": frac,
                    "moq": moq,
                    "qty": q
                })

            _refresh_table()

        btn_add_itm = tk.Button(
            sel_r3, text="+ Tambahkan ke Daftar PR", font=(FONT_NAME, 9, "bold"),
            bg="#0284c7", fg="#ffffff", activebackground="#0369a1", activeforeground="#ffffff",
            relief="flat", cursor="hand2", padx=12, pady=4, command=_add_item
        )
        btn_add_itm.pack(side="right")

        # Initial populate
        _refresh_product_list()

        # Table of items to request with vertical and horizontal scrollbars
        tbl_frame = tk.Frame(card, bg="#ffffff")
        tbl_frame.pack(fill="both", expand=True, pady=(2, 4))

        cols = ("no", "name", "supplier", "ads", "soh", "buffer", "fraction", "qty")
        tree_items = ttk.Treeview(tbl_frame, columns=cols, show="headings", height=5)
        tree_items.heading("no", text="No.")
        tree_items.heading("name", text="Nama Produk")
        tree_items.heading("supplier", text="Pemasok Asal")
        tree_items.heading("ads", text="Laju Sales (ADS)")
        tree_items.heading("soh", text="Stok SOH")
        tree_items.heading("buffer", text="Min(ROP) - Max")
        tree_items.heading("fraction", text="Kelipatan / MOQ")
        tree_items.heading("qty", text="Qty Diminta")

        tree_items.column("no", width=35, minwidth=35, anchor="center")
        tree_items.column("name", width=220, minwidth=150, anchor="w")
        tree_items.column("supplier", width=140, minwidth=110, anchor="w")
        tree_items.column("ads", width=115, minwidth=95, anchor="center")
        tree_items.column("soh", width=95, minwidth=80, anchor="center")
        tree_items.column("buffer", width=120, minwidth=100, anchor="center")
        tree_items.column("fraction", width=120, minwidth=100, anchor="center")
        tree_items.column("qty", width=95, minwidth=80, anchor="center")

        sb_y = ttk.Scrollbar(tbl_frame, orient="vertical", command=tree_items.yview)
        tree_items.configure(yscrollcommand=sb_y.set)
        tree_items.pack(side="left", fill="both", expand=True)
        sb_y.pack(side="right", fill="y")

        def _remove_selected_item():
            sel = tree_items.selection()
            if sel:
                idx = int(sel[0])
                if 0 <= idx < len(items_table_data):
                    del items_table_data[idx]
                    _refresh_table()

        tbl_ctrl = tk.Frame(card, bg="#ffffff")
        tbl_ctrl.pack(fill="x", pady=(2, 2))

        btn_del_item = tk.Button(
            tbl_ctrl, text="🗑️ Hapus Baris Terpilih", font=(FONT_NAME, 8),
            bg="#f1f5f9", fg="#dc2626", relief="flat", cursor="hand2",
            command=_remove_selected_item
        )
        btn_del_item.pack(side="left")

        lbl_loading = tk.Label(tbl_ctrl, text="", font=(FONT_NAME, 9, "bold"), fg=COLOR_YELLOW, bg="#ffffff")
        lbl_loading.pack(side="left", padx=10)

        def _refresh_table():
            for r in tree_items.get_children():
                tree_items.delete(r)
            for idx, it in enumerate(items_table_data):
                tree_items.insert("", "end", iid=str(idx), values=(
                    idx + 1,
                    it["name"],
                    it.get("supplier_name", "-"),
                    f"{it.get('ads', 0.0):.1f} {it['unit']}/hr",
                    f"{it.get('soh', 0)} {it['unit']}",
                    f"Min {it.get('dyn_min', 10)} | Max {it.get('dyn_max', 100)}",
                    f"Klp {it.get('fraction', 1)} | Min {it.get('moq', 1)}",
                    f"{it['qty']} {it['unit']}"
                ))

        def _submit():
            if not items_table_data:
                messagebox.showwarning("Peringatan", "Daftar item pengajuan masih kosong!", parent=dlg)
                return

            supp_id = None
            if cb_pr_supp.current() > 0:
                supp_id = int(cb_pr_supp.get().split()[0])

            due_d = ent_due.get().strip()
            notes = ent_notes.get().strip()

            payload = {
                "store_id": client_config.get("store_id", 1),
                "supplier_id": supp_id,
                "required_date": due_d,
                "notes": notes,
                "items": [
                    {
                        "product_id": it["product_id"],
                        "requested_qty": it["qty"],
                        "notes": f"SOH: {it.get('soh', 0)} {it.get('unit','PCS')}"
                    }
                    for it in items_table_data
                ]
            }

            lbl_loading.configure(text="Mengirim PR...")
            btn_submit.configure(state="disabled", text="Memproses...")

            def _task():
                return api_client.create_purchase_request(payload)

            def _on_done(res):
                if not dlg.winfo_exists():
                    return
                messagebox.showinfo("Sukses", res["message"], parent=dlg)
                dlg.destroy()
                self.load_data()

            def _on_err(err):
                if not dlg.winfo_exists():
                    return
                lbl_loading.configure(text="")
                btn_submit.configure(state="normal", text="Kirim Pengajuan (PR)")
                messagebox.showerror("Gagal", str(err), parent=dlg)

            run_in_background(_task, on_done=_on_done, on_error=_on_err, root=dlg)

        btn_submit.configure(command=_submit)
        center_window(dlg, 1020, 720, getattr(self, "main_app", None) or self.winfo_toplevel())

    def approve_selected_pr(self):
        sel = self.tree_pr.selection()
        if not sel:
            messagebox.showinfo("Pilih PR", "Pilih baris Pengajuan (PR) yang ingin disetujui!", parent=self)
            return
        req_id = int(sel[0])
        req = next((r for r in self.pr_list if r["id"] == req_id), None)
        if not req: return

        st = req.get("status", "")
        if st == "APPROVED":
            messagebox.showwarning("Perhatian", f"Pengajuan '{req['request_no']}' sudah berstatus APPROVED (Disetujui)!", parent=self)
            return
        if st == "REJECTED":
            messagebox.showwarning("Perhatian", f"Pengajuan '{req['request_no']}' sudah berstatus REJECTED (Ditolak), sehingga tidak dapat disetujui!", parent=self)
            return
        if st == "CONVERTED_TO_PO":
            messagebox.showwarning("Perhatian", f"Pengajuan '{req['request_no']}' sudah diterbitkan menjadi PO resmi, status tidak dapat diubah!", parent=self)
            return
        if st != "PENDING":
            messagebox.showwarning("Perhatian", f"Pengajuan '{req['request_no']}' berstatus '{st}' dan tidak dapat diproses!", parent=self)
            return

        if messagebox.askyesno("Konfirmasi Approval", f"Setujui Pengajuan Permintaan Pembelian '{req['request_no']}'?\nSetelah disetujui, PR ini siap diterbitkan menjadi PO Supplier.", parent=self):
            try:
                res = api_client.approve_purchase_request(req_id, status="APPROVED")
                messagebox.showinfo("Sukses", res["message"], parent=self)
                self.load_data()
            except Exception as e:
                messagebox.showerror("Gagal", str(e), parent=self)

    def reject_selected_pr(self):
        sel = self.tree_pr.selection()
        if not sel:
            messagebox.showinfo("Pilih PR", "Pilih baris Pengajuan (PR) yang ingin ditolak!", parent=self)
            return
        req_id = int(sel[0])
        req = next((r for r in self.pr_list if r["id"] == req_id), None)
        if not req: return

        st = req.get("status", "")
        if st == "APPROVED":
            messagebox.showwarning("Perhatian", f"Pengajuan '{req['request_no']}' sudah berstatus APPROVED (Disetujui), sehingga tidak dapat ditolak!", parent=self)
            return
        if st == "REJECTED":
            messagebox.showwarning("Perhatian", f"Pengajuan '{req['request_no']}' sudah berstatus REJECTED (Ditolak)!", parent=self)
            return
        if st == "CONVERTED_TO_PO":
            messagebox.showwarning("Perhatian", f"Pengajuan '{req['request_no']}' sudah diterbitkan menjadi PO resmi, tidak dapat ditolak!", parent=self)
            return
        if st != "PENDING":
            messagebox.showwarning("Perhatian", f"Pengajuan '{req['request_no']}' berstatus '{st}' dan tidak dapat diproses!", parent=self)
            return

        if messagebox.askyesno("Konfirmasi Tolak PR", f"Yakin ingin menolak Pengajuan '{req['request_no']}'?\nPengajuan yang ditolak tidak dapat disetujui kembali.", parent=self):
            try:
                res = api_client.approve_purchase_request(req_id, status="REJECTED")
                messagebox.showinfo("Sukses", res["message"], parent=self)
                self.load_data()
            except Exception as e:
                messagebox.showerror("Gagal", str(e), parent=self)

    def view_selected_pr_details(self):
        sel = self.tree_pr.selection()
        if not sel:
            messagebox.showinfo("Pilih PR", "Pilih baris Pengajuan (PR) yang ingin dilihat detailnya!", parent=self)
            return
        req = next((r for r in self.pr_list if r["id"] == int(sel[0])), None)
        if not req: return

        items = req.get("items", [])
        total_items_count = len(items)
        total_qty = 0
        total_amount = 0.0

        processed_items = []
        for it in items:
            p_id = it.get("product_id")
            p_name = it.get("product_name", "-")
            bcode = it.get("barcode", "-")
            q = int(it.get("requested_qty", 0) or 0)
            unit = it.get("unit", "PCS")

            # Lookup buy_price
            buy_price = float(it.get("buy_price", 0.0) or 0.0)
            if buy_price <= 0 and hasattr(self, "products"):
                prod_obj = next((p for p in self.products if p.get("id") == p_id), None)
                if prod_obj:
                    buy_price = float(prod_obj.get("buy_price", 0.0) or 0.0)

            subtotal = q * buy_price
            total_qty += q
            total_amount += subtotal

            processed_items.append({
                "name": p_name,
                "barcode": bcode,
                "qty": q,
                "unit": unit,
                "buy_price": buy_price,
                "subtotal": subtotal
            })

        # Breakdown summary per satuan
        unit_counts = {}
        for it in processed_items:
            u = it["unit"]
            unit_counts[u] = unit_counts.get(u, 0) + it["qty"]
        unit_summary_str = ", ".join([f"{qty} {u}" for u, qty in unit_counts.items()]) if unit_counts else f"{total_qty} Unit"

        # Width calculation for columns
        line_w = 94
        sep_double = "=" * line_w
        sep_single = "-" * line_w

        txt = sep_double + "\n"
        txt += "RINCIAN FORMULIR PENGAJUAN PEMBELIAN (PURCHASE REQUEST)".center(line_w) + "\n"
        txt += sep_double + "\n"
        txt += f"Nomor Dokumen PR : {req['request_no']}\n"
        txt += f"Target Supplier  : {req.get('supplier_name', '-')}\n"
        txt += f"Tgl Pengajuan    : {req['request_date']}\n"
        txt += f"Tgl Dibutuhkan   : {req['required_date']}\n"
        txt += f"Pemohon (Staff)  : {req['requester_name']}\n"
        txt += f"Disetujui Oleh   : {req['approver_name'] or '-'}\n"
        txt += f"Status Dokumen   : {req['status']}\n"
        txt += f"Catatan Keperluan: {req['notes'] or '-'}\n"
        txt += sep_single + "\n"

        # REKAPAN ATAS SESUAI PERMINTAAN USER:
        txt += ">>> REKAPAN ESTIMASI PENGADAAN (TOTAL ITEM, QTY & NILAI RUPIAH):\n"
        txt += f"  • Total Macam Item : {total_items_count} Produk\n"
        txt += f"  • Total Kuantitas  : {total_qty} ({unit_summary_str})\n"
        txt += f"  • Total Nilai Beli : {format_rupiah(total_amount)}\n"
        txt += sep_single + "\n"

        # TABEL ITEM DENGAN HARGA BELI DAN TOTAL NILAI RUPIAH
        txt += f"{'NO.':<4} {'PRODUK / ITEM':<28} {'BARCODE':<15} {'QTY':<12} {'HARGA BELI':>14} {'TOTAL NILAI (RP)':>16}\n"
        txt += sep_single + "\n"

        for idx, it in enumerate(processed_items):
            p_name_trunc = it["name"][:27]
            qty_str = f"{it['qty']} {it['unit']}"
            price_str = format_rupiah(it["buy_price"])
            subtotal_str = format_rupiah(it["subtotal"])
            txt += f"{idx + 1:<4} {p_name_trunc:<28} {it['barcode']:<15} {qty_str:<12} {price_str:>14} {subtotal_str:>16}\n"

        txt += sep_single + "\n"
        txt += f"{'TOTAL ESTIMASI NILAI PENGADAAN (PR)':<61} {format_rupiah(total_amount):>32}\n"
        txt += sep_double + "\n"
        txt += f"Estimasi nilai dihitung dari acuan Harga Beli master item pada sistem.\n"

        ReceiptDialog(self, f"Detail PR {req['request_no']}", txt, width=820, height=720)


# Aliases
PurchaseRequestView = ProcurementPRView
