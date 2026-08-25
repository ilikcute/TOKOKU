import tkinter as tk
from tkinter import ttk, messagebox, filedialog
import customtkinter as ctk
import csv
from datetime import datetime, date

try:
    import openpyxl
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
    HAS_OPENPYXL = True
except ImportError:
    openpyxl = None
    HAS_OPENPYXL = False

from desktop.styles import (
    BG_MAIN, BG_SURFACE, BG_CARD, BG_INPUT, BG_SURFACE_CARD, BG_INPUT_FIELD, BG_INPUT_MUTED,
    TEXT_PRIMARY, TEXT_SECONDARY, TEXT_MUTED, TEXT_PLACEHOLDER, TEXT_ON_DARK,
    BORDER_DEFAULT, BORDER_FOCUS,
    COLOR_BLUE, COLOR_BLUE_HOVER, COLOR_CYAN, COLOR_GREEN, COLOR_GREEN_HOVER,
    COLOR_YELLOW, COLOR_YELLOW_HOVER, COLOR_RED, COLOR_RED_HOVER,
    FONT_NAME, FONT_TITLE, FONT_SUBTITLE, FONT_BOLD, FONT_REGULAR, FONT_SMALL,
    format_rupiah, center_window, attach_focus_lifecycle, set_entry_state
)
from desktop.api_client import api_client, run_in_background
from desktop.views.button_helper import (
    create_btn_primary, create_btn_success, create_btn_danger,
    create_btn_secondary, create_btn_warning, create_btn_outline
)
from desktop.views.pagination_helper import TablePaginator

class MasterCustomerView(tk.Frame):
    def __init__(self, parent, main_app):
        super().__init__(parent, bg=BG_MAIN)
        self.main_app = main_app
        self.customers = []

        # Sorting state
        self.sort_col = "name"
        self.sort_reverse = False
        self.cols_title = {
            "no": "No.",
            "code": "Kode Member",
            "name": "Nama Pelanggan",
            "phone": "No. Telp / WA",
            "city": "Kota",
            "tier": "Tier Member",
            "discount": "Diskon (%)",
            "points": "Saldo Poin",
            "spent": "Total Belanja (Rp)",
            "transactions": "Jml Belanja",
            "last_trx": "Terakhir Belanja",
            "status": "Status"
        }

        self._build_ui()

    def _build_ui(self):
        container = tk.Frame(self, bg=BG_MAIN, padx=16, pady=12)
        container.pack(fill="both", expand=True)

        # Single Unified Control Toolbar Card
        unified_card = ctk.CTkFrame(container, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        unified_card.pack(fill="x", pady=(0, 8))

        u_inner = tk.Frame(unified_card, bg=BG_SURFACE_CARD, padx=12, pady=7)
        u_inner.pack(fill="x")

        # Row 1: Title & Action CRUD Buttons
        r1 = tk.Frame(u_inner, bg=BG_SURFACE_CARD)
        r1.pack(fill="x", pady=(0, 6))

        tk.Label(
            r1, text="👥 MASTER DATA PELANGGAN & LOYALTY MEMBER",
            font=(FONT_NAME, 11, "bold"), fg=COLOR_CYAN, bg=BG_SURFACE_CARD
        ).pack(side="left", padx=(2, 10))

        btn_refresh = create_btn_secondary(r1, text="🔄 Segarkan", command=self.load_data)
        btn_refresh.pack(side="right", padx=(2, 0))

        btn_export = create_btn_outline(r1, text="📥 Export", command=self.export_customers)
        btn_export.pack(side="right", padx=2)

        btn_points = create_btn_warning(r1, text="⭐ Sesuaikan Poin", command=self.open_adjust_points_dialog)
        btn_points.pack(side="right", padx=2)

        btn_del = create_btn_danger(r1, text="🗑️ Hapus", command=self._delete_selected_customer)
        btn_del.pack(side="right", padx=2)

        btn_edit = create_btn_primary(r1, text="✏️ Edit", command=self.open_edit_customer_dialog)
        btn_edit.pack(side="right", padx=2)

        btn_add = create_btn_success(r1, text="+ Tambah Pelanggan", command=self.open_add_customer_dialog)
        btn_add.pack(side="right", padx=2)

        # Row 2: Search, Tier Filter, Status Filter, Reset, and Live Count
        r2 = tk.Frame(u_inner, bg=BG_SURFACE_CARD)
        r2.pack(fill="x")

        tk.Label(r2, text="Cari:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left", padx=(2, 4))
        self.ent_search = ctk.CTkEntry(
            r2, placeholder_text="Nama / No. HP / Kode / NIK / Kota...", font=(FONT_NAME, 9),
            fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, placeholder_text_color=TEXT_PLACEHOLDER,
            border_color=BORDER_DEFAULT, corner_radius=6, height=28, width=220
        )
        self.ent_search.pack(side="left", padx=(0, 10))
        self.ent_search.bind("<KeyRelease>", lambda e: self._render_table())
        attach_focus_lifecycle(self.ent_search)

        tk.Label(r2, text="Tier Member:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left", padx=(0, 4))
        self.cb_filter_tier = ttk.Combobox(r2, state="readonly", width=14, values=["Semua Tier", "REGULAR", "SILVER", "GOLD", "PLATINUM"])
        self.cb_filter_tier.pack(side="left", padx=(0, 10))
        self.cb_filter_tier.set("Semua Tier")
        self.cb_filter_tier.bind("<<ComboboxSelected>>", lambda e: self._render_table())

        tk.Label(r2, text="Status:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left", padx=(0, 4))
        self.cb_filter_status = ttk.Combobox(r2, state="readonly", width=13, values=["Semua Status", "Hanya Aktif", "Nonaktif"])
        self.cb_filter_status.pack(side="left", padx=(0, 10))
        self.cb_filter_status.set("Hanya Aktif")
        self.cb_filter_status.bind("<<ComboboxSelected>>", lambda e: self._render_table())

        btn_reset_filter = create_btn_outline(r2, text="↺ Reset", command=self._reset_filters)
        btn_reset_filter.pack(side="left", padx=(0, 10))

        self.lbl_sort_indicator = tk.Label(
            r2, text="Urutan: Nama Pelanggan (A-Z)", font=(FONT_NAME, 8, "italic"),
            fg=TEXT_MUTED, bg=BG_SURFACE_CARD
        )
        self.lbl_sort_indicator.pack(side="left", padx=(4, 8))

        self.lbl_count = tk.Label(
            r2, text="Total: 0 Pelanggan", font=(FONT_NAME, 9, "bold"),
            fg=COLOR_GREEN, bg=BG_SURFACE_CARD
        )
        self.lbl_count.pack(side="right", padx=(0, 2))

        # Main Table Card
        tree_card = ctk.CTkFrame(container, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        tree_card.pack(fill="both", expand=True)

        tree_box = tk.Frame(tree_card, bg=BG_SURFACE_CARD)
        tree_box.pack(fill="both", expand=True, padx=10, pady=(10, 4))

        cols = ("no", "code", "name", "phone", "city", "tier", "discount", "points", "spent", "transactions", "last_trx", "status")
        self.tree = ttk.Treeview(tree_box, columns=cols, show="headings", selectmode="browse", height=13)

        for col in cols:
            self.tree.heading(col, text=self.cols_title[col], command=lambda c=col: self._on_sort_column(c))

        self.tree.column("no", width=35, anchor="center")
        self.tree.column("code", width=105, anchor="w")
        self.tree.column("name", width=190, anchor="w")
        self.tree.column("phone", width=115, anchor="w")
        self.tree.column("city", width=95, anchor="w")
        self.tree.column("tier", width=85, anchor="center")
        self.tree.column("discount", width=75, anchor="center")
        self.tree.column("points", width=85, anchor="e")
        self.tree.column("spent", width=115, anchor="e")
        self.tree.column("transactions", width=75, anchor="center")
        self.tree.column("last_trx", width=115, anchor="center")
        self.tree.column("status", width=65, anchor="center")

        # Row tag styles for membership tier & status
        self.tree.tag_configure("tier_regular", foreground="#475569")
        self.tree.tag_configure("tier_silver", foreground="#0284c7")
        self.tree.tag_configure("tier_gold", foreground="#d97706")
        self.tree.tag_configure("tier_platinum", foreground="#7c3aed")
        self.tree.tag_configure("status_inactive", foreground="#dc2626")

        scroll_y = ttk.Scrollbar(tree_box, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll_y.set)

        self.tree.pack(side="left", fill="both", expand=True)
        scroll_y.pack(side="right", fill="y")

        self.tree.bind("<Double-1>", lambda e: self.open_edit_customer_dialog())

        self.paginator = TablePaginator(tree_card, self._render_table, page_size=15, bg=BG_SURFACE_CARD, fg=TEXT_PRIMARY)
        self.paginator.pack(fill="x", side="bottom", padx=10, pady=(0, 6))

    def _reset_filters(self):
        self.ent_search.delete(0, "end")
        self.cb_filter_tier.set("Semua Tier")
        self.cb_filter_status.set("Hanya Aktif")
        self.sort_col = "name"
        self.sort_reverse = False
        self._render_table()

    def _on_sort_column(self, col):
        if col == "no":
            return
        if self.sort_col == col:
            self.sort_reverse = not self.sort_reverse
        else:
            self.sort_col = col
            self.sort_reverse = False
        self._render_table()

    def load_data(self):
        def _fetch():
            return api_client.get_customers(is_active=None)

        def _on_done(data):
            if not self.winfo_exists():
                return
            self.customers = data or []
            self._render_table()

        def _on_err(err):
            if not self.winfo_exists():
                return
            messagebox.showerror("Error", f"Gagal memuat data pelanggan: {err}", parent=self)

        run_in_background(_fetch, on_done=_on_done, on_error=_on_err, root=self)

    def _render_table(self):
        for item in self.tree.get_children():
            self.tree.delete(item)

        q = self.ent_search.get().strip().lower()
        tier_filter = self.cb_filter_tier.get()
        status_filter = self.cb_filter_status.get()

        filtered = []
        for c in self.customers:
            # 1. Search Query Filter
            if q:
                c_code = str(c.get("code", "")).lower()
                c_name = str(c.get("name", "")).lower()
                c_phone = str(c.get("phone", "")).lower()
                c_nik = str(c.get("id_card_number", "")).lower()
                c_city = str(c.get("city", "")).lower()
                c_email = str(c.get("email", "")).lower()
                if q not in c_code and q not in c_name and q not in c_phone and q not in c_nik and q not in c_city and q not in c_email:
                    continue

            # 2. Tier Filter
            if tier_filter and tier_filter != "Semua Tier":
                if c.get("tier") != tier_filter:
                    continue

            # 3. Status Filter
            if status_filter == "Hanya Aktif" and not c.get("is_active", True):
                continue
            elif status_filter == "Nonaktif" and c.get("is_active", True):
                continue

            filtered.append(c)

        # 4. Sorting
        def _sort_key(item):
            if self.sort_col in ("points", "lifetime_points", "total_transactions"):
                field_key = "points_balance" if self.sort_col == "points" else self.sort_col
                return int(item.get(field_key, 0) or 0)
            elif self.sort_col in ("spent", "total_spent", "discount", "discount_percent"):
                field_key = "total_spent" if self.sort_col == "spent" else ("discount_percent" if self.sort_col == "discount" else self.sort_col)
                return float(item.get(field_key, 0) or 0)
            elif self.sort_col == "last_trx":
                return str(item.get("last_transaction_date") or "")
            return str(item.get(self.sort_col, "")).lower()

        filtered.sort(key=_sort_key, reverse=self.sort_reverse)

        # Update sort and count indicators
        sort_dir = "Z-A (Menurun)" if self.sort_reverse else "A-Z (Menaik)"
        col_title = self.cols_title.get(self.sort_col, self.sort_col)
        self.lbl_sort_indicator.configure(text=f"Urutan: {col_title} ({sort_dir})")
        self.lbl_count.configure(text=f"Menampilkan {len(filtered)} dari {len(self.customers)} Pelanggan")

        page_items, start_idx = self.paginator.get_slice(filtered)

        for idx, c in enumerate(page_items):
            tier_str = c.get("tier", "REGULAR")
            tag_name = f"tier_{tier_str.lower()}"
            if not c.get("is_active", True):
                tag_name = "status_inactive"

            status_str = "Aktif" if c.get("is_active", True) else "Nonaktif"
            spent_str = format_rupiah(c.get("total_spent", 0))
            disc_str = f"{c.get('discount_percent', 0):.1f}%" if c.get("discount_percent", 0) > 0 else "-"
            points_str = f"{c.get('points_balance', 0):,}"
            trx_str = f"{c.get('total_transactions', 0)}x"
            
            last_trx = c.get("last_transaction_date")
            last_trx_str = str(last_trx)[:10] if last_trx else "-"

            self.tree.insert("", "end", iid=str(c["id"]), values=(
                start_idx + idx + 1,
                c.get("code", "-"),
                c.get("name", "-"),
                c.get("phone", "-"),
                c.get("city", "-") or "-",
                tier_str,
                disc_str,
                points_str,
                spent_str,
                trx_str,
                last_trx_str,
                status_str
            ), tags=(tag_name,))

    def _get_selected_customer(self):
        sel = self.tree.selection()
        if not sel:
            messagebox.showinfo("Pilih Pelanggan", "Silakan pilih salah satu data pelanggan dari tabel terlebih dahulu!", parent=self)
            return None
        cust_id = int(sel[0])
        return next((c for c in self.customers if c["id"] == cust_id), None)

    # =========================================================================
    # DIALOGS & ACTIONS
    # =========================================================================

    def open_add_customer_dialog(self):
        dlg = tk.Toplevel(self)
        dlg.title("Tambah Pelanggan / Member Baru")
        dlg.geometry("740x590")
        dlg.resizable(False, False)
        dlg.configure(bg="#009688")
        dlg.transient(self)
        dlg.grab_set()

        # 1. HEADER (DEEP TEAL WITH BADGE)
        header = tk.Frame(dlg, bg="#004d40", height=65, padx=20, pady=10)
        header.pack(fill="x", side="top")

        lbl_badge = tk.Label(
            header, text="👥", font=(FONT_NAME, 18),
            bg="#00b4d8", fg="#004d40", width=2, height=1, relief="solid", bd=1
        )
        lbl_badge.pack(side="left", padx=(0, 14))

        title_box = tk.Frame(header, bg="#004d40")
        title_box.pack(side="left", fill="y")

        tk.Label(
            title_box, text="Pendaftaran Pelanggan & Member Baru",
            font=(FONT_NAME, 15, "bold"), fg="#38bdf8", bg="#004d40"
        ).pack(anchor="w")

        tk.Label(
            title_box, text="Daftarkan Identitas Pelanggan, Nomor HP/WA Unik, Tier Loyalty & Hak Diskon",
            font=(FONT_NAME, 9), fg="#94a3b8", bg="#004d40"
        ).pack(anchor="w")

        # 2. MAIN CARD CONTAINER
        card = tk.Frame(dlg, bg="#ffffff", padx=20, pady=15, relief="solid", bd=1)
        card.pack(fill="both", expand=True, padx=16, pady=(12, 10))

        # Row 1: Kode Member & Tgl Pendaftaran
        r1 = tk.Frame(card, bg="#ffffff")
        r1.pack(fill="x", pady=(0, 7))

        tk.Label(r1, text="Kode / No Member", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#ffffff").pack(side="left")
        ent_code = tk.Entry(r1, font=(FONT_NAME, 10, "bold"), bg="#f8fafc", fg="#0284c7", relief="solid", bd=1, highlightthickness=1, highlightcolor="#0284c7", width=18)
        ent_code.pack(side="left", padx=(6, 20), ipady=3)
        ent_code.insert(0, f"CUST-{datetime.now().strftime('%Y%m')}-{(len(self.customers)+1):04d}")

        tk.Label(r1, text="Tgl Pendaftaran", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#ffffff").pack(side="left")
        ent_join = tk.Entry(r1, font=(FONT_NAME, 10), bg="#f8fafc", fg="#0f172a", relief="solid", bd=1, highlightthickness=1, highlightcolor="#0284c7", width=12)
        ent_join.pack(side="left", padx=(6, 0), ipady=3)
        ent_join.insert(0, date.today().strftime("%Y-%m-%d"))

        # Row 2: Nama Lengkap & Gender
        r2 = tk.Frame(card, bg="#ffffff")
        r2.pack(fill="x", pady=(0, 7))

        tk.Label(r2, text="Nama Lengkap *", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#ffffff").pack(side="left")
        ent_name = tk.Entry(r2, font=(FONT_NAME, 10), bg="#ffffff", fg="#0f172a", relief="solid", bd=1, highlightthickness=1, highlightcolor="#0284c7", width=30)
        ent_name.pack(side="left", padx=(6, 20), ipady=3)

        tk.Label(r2, text="Jenis Kelamin", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#ffffff").pack(side="left")
        cb_gender = ttk.Combobox(r2, values=["L - Laki-laki", "P - Perempuan"], state="readonly", width=16)
        cb_gender.current(0)
        cb_gender.pack(side="left", padx=(6, 0), ipady=2)

        # Row 3: No HP / WA (Unik) & Email
        r3 = tk.Frame(card, bg="#ffffff")
        r3.pack(fill="x", pady=(0, 7))

        tk.Label(r3, text="No. HP / WhatsApp *", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#ffffff").pack(side="left")
        ent_phone = tk.Entry(r3, font=(FONT_NAME, 10, "bold"), bg="#ffffff", fg="#0f172a", relief="solid", bd=1, highlightthickness=1, highlightcolor="#0284c7", width=20)
        ent_phone.pack(side="left", padx=(6, 20), ipady=3)

        tk.Label(r3, text="Email", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#ffffff").pack(side="left")
        ent_email = tk.Entry(r3, font=(FONT_NAME, 10), bg="#ffffff", fg="#0f172a", relief="solid", bd=1, highlightthickness=1, highlightcolor="#0284c7", width=22)
        ent_email.pack(side="left", padx=(6, 0), ipady=3)

        # Row 4: NIK KTP & Tgl Lahir
        r4 = tk.Frame(card, bg="#ffffff")
        r4.pack(fill="x", pady=(0, 7))

        tk.Label(r4, text="No. KTP / NIK", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#ffffff").pack(side="left")
        ent_nik = tk.Entry(r4, font=(FONT_NAME, 10), bg="#ffffff", fg="#0f172a", relief="solid", bd=1, highlightthickness=1, highlightcolor="#0284c7", width=22)
        ent_nik.pack(side="left", padx=(6, 20), ipady=3)

        tk.Label(r4, text="Tanggal Lahir", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#ffffff").pack(side="left")
        ent_birth = tk.Entry(r4, font=(FONT_NAME, 10), bg="#ffffff", fg="#0f172a", relief="solid", bd=1, highlightthickness=1, highlightcolor="#0284c7", width=14)
        ent_birth.pack(side="left", padx=(6, 0), ipady=3)

        # Row 5: Alamat & Kota
        r5 = tk.Frame(card, bg="#ffffff")
        r5.pack(fill="x", pady=(0, 7))

        tk.Label(r5, text="Alamat Domisili", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#ffffff").pack(side="left")
        ent_addr = tk.Entry(r5, font=(FONT_NAME, 10), bg="#ffffff", fg="#0f172a", relief="solid", bd=1, highlightthickness=1, highlightcolor="#0284c7", width=32)
        ent_addr.pack(side="left", padx=(6, 16), ipady=3)

        tk.Label(r5, text="Kota", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#ffffff").pack(side="left")
        ent_city = tk.Entry(r5, font=(FONT_NAME, 10), bg="#ffffff", fg="#0f172a", relief="solid", bd=1, highlightthickness=1, highlightcolor="#0284c7", width=14)
        ent_city.pack(side="left", padx=(6, 0), ipady=3)

        # Row 6: Tier, Diskon Member, Saldo Poin Awal
        r6 = tk.Frame(card, bg="#f8fafc", padx=10, pady=8, relief="solid", bd=1)
        r6.pack(fill="x", pady=(0, 7))

        tk.Label(r6, text="Tier Member *", font=(FONT_NAME, 9, "bold"), fg="#0369a1", bg="#f8fafc").pack(side="left")
        cb_tier = ttk.Combobox(r6, values=["REGULAR", "SILVER", "GOLD", "PLATINUM"], state="readonly", width=12)
        cb_tier.current(0)
        cb_tier.pack(side="left", padx=(6, 14), ipady=2)

        tk.Label(r6, text="Diskon Member (%)", font=(FONT_NAME, 9, "bold"), fg="#0369a1", bg="#f8fafc").pack(side="left")
        ent_disc = tk.Entry(r6, font=(FONT_NAME, 10, "bold"), bg="#ffffff", fg="#0f172a", relief="solid", bd=1, highlightthickness=1, highlightcolor="#0284c7", width=6)
        ent_disc.insert(0, "0.0")
        ent_disc.pack(side="left", padx=(6, 14), ipady=3)

        tk.Label(r6, text="Poin Awal", font=(FONT_NAME, 9, "bold"), fg="#0369a1", bg="#f8fafc").pack(side="left")
        ent_points = tk.Entry(r6, font=(FONT_NAME, 10, "bold"), bg="#ffffff", fg="#0f172a", relief="solid", bd=1, highlightthickness=1, highlightcolor="#0284c7", width=8)
        ent_points.insert(0, "0")
        ent_points.pack(side="left", padx=(6, 0), ipady=3)

        def _on_tier_change(e=None):
            t = cb_tier.get()
            ent_disc.delete(0, "end")
            if t == "SILVER":
                ent_disc.insert(0, "2.0")
            elif t == "GOLD":
                ent_disc.insert(0, "5.0")
            elif t == "PLATINUM":
                ent_disc.insert(0, "10.0")
            else:
                ent_disc.insert(0, "0.0")
        cb_tier.bind("<<ComboboxSelected>>", _on_tier_change)

        # Row 7: Catatan
        r7 = tk.Frame(card, bg="#ffffff")
        r7.pack(fill="x", pady=(0, 4))

        tk.Label(r7, text="Catatan Khusus", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#ffffff").pack(side="left")
        ent_notes = tk.Entry(r7, font=(FONT_NAME, 10), bg="#ffffff", fg="#0f172a", relief="solid", bd=1, highlightthickness=1, highlightcolor="#0284c7")
        ent_notes.pack(side="left", fill="x", expand=True, padx=(6, 0), ipady=3)

        lbl_loading = tk.Label(card, text="", font=(FONT_NAME, 9, "bold"), fg=COLOR_YELLOW, bg="#ffffff")
        lbl_loading.pack(anchor="w", pady=(2, 0))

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
            bottom_bar, text="💾 Simpan Pelanggan", font=(FONT_NAME, 10, "bold"),
            bg="#059669", fg="#ffffff", activebackground="#047857", activeforeground="#ffffff",
            relief="flat", cursor="hand2", padx=16, pady=5
        )
        btn_save.pack(side="right", padx=(0, 8))

        def _submit():
            name = ent_name.get().strip()
            phone = ent_phone.get().strip()

            if not name:
                messagebox.showerror("Validasi", "Nama pelanggan wajib diisi!", parent=dlg)
                ent_name.focus_set()
                return
            if not phone:
                messagebox.showerror("Validasi", "Nomor HP/WhatsApp pelanggan wajib diisi!", parent=dlg)
                ent_phone.focus_set()
                return

            try:
                disc_pct = float(ent_disc.get().strip())
                if disc_pct < 0 or disc_pct > 100: raise Exception()
            except Exception:
                messagebox.showerror("Validasi", "Diskon member harus berupa angka 0 - 100%!", parent=dlg)
                return

            try:
                pts = int(ent_points.get().strip())
                if pts < 0: raise Exception()
            except Exception:
                messagebox.showerror("Validasi", "Saldo poin awal harus bilangan bulat >= 0!", parent=dlg)
                return

            b_date = ent_birth.get().strip() if ent_birth.get().strip() else None
            gender_val = "L" if "L" in cb_gender.get() else "P"

            payload = {
                "code": ent_code.get().strip(),
                "name": name,
                "phone": phone,
                "email": ent_email.get().strip() or None,
                "id_card_number": ent_nik.get().strip() or None,
                "gender": gender_val,
                "birth_date": b_date,
                "address": ent_addr.get().strip() or None,
                "city": ent_city.get().strip() or None,
                "tier": cb_tier.get(),
                "discount_percent": disc_pct,
                "points_balance": pts,
                "notes": ent_notes.get().strip() or None
            }

            btn_save.configure(state="disabled", text="Menyimpan...")
            lbl_loading.configure(text="Sedang mendaftarkan data pelanggan...")

            def _task():
                return api_client.create_customer(payload)

            def _on_done(res):
                if not dlg.winfo_exists(): return
                messagebox.showinfo("Sukses", f"Pelanggan '{res['name']}' ({res['code']}) berhasil didaftarkan!", parent=dlg)
                dlg.destroy()
                self.load_data()

            def _on_err(err):
                if not dlg.winfo_exists(): return
                lbl_loading.configure(text="")
                btn_save.configure(state="normal", text="💾 Simpan Pelanggan")
                messagebox.showerror("Gagal", str(err), parent=dlg)

            run_in_background(_task, on_done=_on_done, on_error=_on_err, root=dlg)

        btn_save.configure(command=_submit)
        center_window(dlg, 740, 590, self.winfo_toplevel())

    def open_edit_customer_dialog(self):
        cust = self._get_selected_customer()
        if not cust: return

        dlg = tk.Toplevel(self)
        dlg.title(f"Edit Data Pelanggan - {cust['name']} ({cust['code']})")
        dlg.geometry("740x610")
        dlg.resizable(False, False)
        dlg.configure(bg="#009688")
        dlg.transient(self)
        dlg.grab_set()

        # 1. HEADER
        header = tk.Frame(dlg, bg="#004d40", height=65, padx=20, pady=10)
        header.pack(fill="x", side="top")

        lbl_badge = tk.Label(
            header, text="✏️", font=(FONT_NAME, 18),
            bg="#00b4d8", fg="#004d40", width=2, height=1, relief="solid", bd=1
        )
        lbl_badge.pack(side="left", padx=(0, 14))

        title_box = tk.Frame(header, bg="#004d40")
        title_box.pack(side="left", fill="y")

        tk.Label(
            title_box, text=f"Edit Pelanggan: {cust['name']}",
            font=(FONT_NAME, 15, "bold"), fg="#38bdf8", bg="#004d40"
        ).pack(anchor="w")

        tk.Label(
            title_box, text=f"Kode: {cust['code']} | Total Belanja: {format_rupiah(cust.get('total_spent',0))} ({cust.get('total_transactions',0)}x)",
            font=(FONT_NAME, 9), fg="#94a3b8", bg="#004d40"
        ).pack(anchor="w")

        # 2. MAIN CARD
        card = tk.Frame(dlg, bg="#ffffff", padx=20, pady=15, relief="solid", bd=1)
        card.pack(fill="both", expand=True, padx=16, pady=(12, 10))

        # Row 1: Kode & Status
        r1 = tk.Frame(card, bg="#ffffff")
        r1.pack(fill="x", pady=(0, 7))

        tk.Label(r1, text="Kode / No Member", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#ffffff").pack(side="left")
        ent_code = tk.Entry(r1, font=(FONT_NAME, 10, "bold"), bg="#f8fafc", fg="#0284c7", relief="solid", bd=1, highlightthickness=1, highlightcolor="#0284c7", width=18)
        ent_code.pack(side="left", padx=(6, 20), ipady=3)
        ent_code.insert(0, cust.get("code", ""))

        tk.Label(r1, text="Status Pelanggan", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#ffffff").pack(side="left")
        cb_status = ttk.Combobox(r1, values=["Aktif", "Nonaktif"], state="readonly", width=12)
        cb_status.set("Aktif" if cust.get("is_active", True) else "Nonaktif")
        cb_status.pack(side="left", padx=(6, 0), ipady=2)

        # Row 2: Nama & Gender
        r2 = tk.Frame(card, bg="#ffffff")
        r2.pack(fill="x", pady=(0, 7))

        tk.Label(r2, text="Nama Lengkap *", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#ffffff").pack(side="left")
        ent_name = tk.Entry(r2, font=(FONT_NAME, 10), bg="#ffffff", fg="#0f172a", relief="solid", bd=1, highlightthickness=1, highlightcolor="#0284c7", width=30)
        ent_name.pack(side="left", padx=(6, 20), ipady=3)
        ent_name.insert(0, cust.get("name", ""))

        tk.Label(r2, text="Jenis Kelamin", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#ffffff").pack(side="left")
        cb_gender = ttk.Combobox(r2, values=["L - Laki-laki", "P - Perempuan"], state="readonly", width=16)
        cb_gender.set("L - Laki-laki" if cust.get("gender") == "L" else "P - Perempuan")
        cb_gender.pack(side="left", padx=(6, 0), ipady=2)

        # Row 3: Phone & Email
        r3 = tk.Frame(card, bg="#ffffff")
        r3.pack(fill="x", pady=(0, 7))

        tk.Label(r3, text="No. HP / WhatsApp *", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#ffffff").pack(side="left")
        ent_phone = tk.Entry(r3, font=(FONT_NAME, 10, "bold"), bg="#ffffff", fg="#0f172a", relief="solid", bd=1, highlightthickness=1, highlightcolor="#0284c7", width=20)
        ent_phone.pack(side="left", padx=(6, 20), ipady=3)
        ent_phone.insert(0, cust.get("phone", ""))

        tk.Label(r3, text="Email", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#ffffff").pack(side="left")
        ent_email = tk.Entry(r3, font=(FONT_NAME, 10), bg="#ffffff", fg="#0f172a", relief="solid", bd=1, highlightthickness=1, highlightcolor="#0284c7", width=22)
        ent_email.pack(side="left", padx=(6, 0), ipady=3)
        ent_email.insert(0, cust.get("email") or "")

        # Row 4: NIK & Tgl Lahir
        r4 = tk.Frame(card, bg="#ffffff")
        r4.pack(fill="x", pady=(0, 7))

        tk.Label(r4, text="No. KTP / NIK", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#ffffff").pack(side="left")
        ent_nik = tk.Entry(r4, font=(FONT_NAME, 10), bg="#ffffff", fg="#0f172a", relief="solid", bd=1, highlightthickness=1, highlightcolor="#0284c7", width=22)
        ent_nik.pack(side="left", padx=(6, 20), ipady=3)
        ent_nik.insert(0, cust.get("id_card_number") or "")

        tk.Label(r4, text="Tanggal Lahir", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#ffffff").pack(side="left")
        ent_birth = tk.Entry(r4, font=(FONT_NAME, 10), bg="#ffffff", fg="#0f172a", relief="solid", bd=1, highlightthickness=1, highlightcolor="#0284c7", width=14)
        ent_birth.pack(side="left", padx=(6, 0), ipady=3)
        ent_birth.insert(0, str(cust.get("birth_date") or ""))

        # Row 5: Alamat & Kota
        r5 = tk.Frame(card, bg="#ffffff")
        r5.pack(fill="x", pady=(0, 7))

        tk.Label(r5, text="Alamat Domisili", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#ffffff").pack(side="left")
        ent_addr = tk.Entry(r5, font=(FONT_NAME, 10), bg="#ffffff", fg="#0f172a", relief="solid", bd=1, highlightthickness=1, highlightcolor="#0284c7", width=32)
        ent_addr.pack(side="left", padx=(6, 16), ipady=3)
        ent_addr.insert(0, cust.get("address") or "")

        tk.Label(r5, text="Kota", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#ffffff").pack(side="left")
        ent_city = tk.Entry(r5, font=(FONT_NAME, 10), bg="#ffffff", fg="#0f172a", relief="solid", bd=1, highlightthickness=1, highlightcolor="#0284c7", width=14)
        ent_city.pack(side="left", padx=(6, 0), ipady=3)
        ent_city.insert(0, cust.get("city") or "")

        # Row 6: Tier, Diskon Member, Saldo Poin
        r6 = tk.Frame(card, bg="#f8fafc", padx=10, pady=8, relief="solid", bd=1)
        r6.pack(fill="x", pady=(0, 7))

        tk.Label(r6, text="Tier Member *", font=(FONT_NAME, 9, "bold"), fg="#0369a1", bg="#f8fafc").pack(side="left")
        cb_tier = ttk.Combobox(r6, values=["REGULAR", "SILVER", "GOLD", "PLATINUM"], state="readonly", width=12)
        cb_tier.set(cust.get("tier", "REGULAR"))
        cb_tier.pack(side="left", padx=(6, 14), ipady=2)

        tk.Label(r6, text="Diskon Member (%)", font=(FONT_NAME, 9, "bold"), fg="#0369a1", bg="#f8fafc").pack(side="left")
        ent_disc = tk.Entry(r6, font=(FONT_NAME, 10, "bold"), bg="#ffffff", fg="#0f172a", relief="solid", bd=1, highlightthickness=1, highlightcolor="#0284c7", width=6)
        ent_disc.insert(0, str(cust.get("discount_percent", 0.0)))
        ent_disc.pack(side="left", padx=(6, 14), ipady=3)

        tk.Label(r6, text="Saldo Poin", font=(FONT_NAME, 9, "bold"), fg="#0369a1", bg="#f8fafc").pack(side="left")
        ent_points = tk.Entry(r6, font=(FONT_NAME, 10, "bold"), bg="#ffffff", fg="#0f172a", relief="solid", bd=1, highlightthickness=1, highlightcolor="#0284c7", width=8)
        ent_points.insert(0, str(cust.get("points_balance", 0)))
        ent_points.pack(side="left", padx=(6, 0), ipady=3)

        # Row 7: Catatan
        r7 = tk.Frame(card, bg="#ffffff")
        r7.pack(fill="x", pady=(0, 4))

        tk.Label(r7, text="Catatan Khusus", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#ffffff").pack(side="left")
        ent_notes = tk.Entry(r7, font=(FONT_NAME, 10), bg="#ffffff", fg="#0f172a", relief="solid", bd=1, highlightthickness=1, highlightcolor="#0284c7")
        ent_notes.pack(side="left", fill="x", expand=True, padx=(6, 0), ipady=3)
        ent_notes.insert(0, cust.get("notes") or "")

        lbl_loading = tk.Label(card, text="", font=(FONT_NAME, 9, "bold"), fg=COLOR_YELLOW, bg="#ffffff")
        lbl_loading.pack(anchor="w", pady=(2, 0))

        # 3. BOTTOM BUTTONS
        bottom_bar = tk.Frame(dlg, bg="#009688", padx=16, pady=10)
        bottom_bar.pack(fill="x", side="bottom")

        btn_cancel = tk.Button(
            bottom_bar, text="Batal", font=(FONT_NAME, 10, "bold"),
            bg="#64748b", fg="#ffffff", activebackground="#475569", activeforeground="#ffffff",
            relief="flat", cursor="hand2", padx=16, pady=5, command=dlg.destroy
        )
        btn_cancel.pack(side="right")

        btn_save = tk.Button(
            bottom_bar, text="💾 Simpan Perubahan", font=(FONT_NAME, 10, "bold"),
            bg="#059669", fg="#ffffff", activebackground="#047857", activeforeground="#ffffff",
            relief="flat", cursor="hand2", padx=16, pady=5
        )
        btn_save.pack(side="right", padx=(0, 8))

        def _submit():
            name = ent_name.get().strip()
            phone = ent_phone.get().strip()

            if not name:
                messagebox.showerror("Validasi", "Nama pelanggan wajib diisi!", parent=dlg)
                return
            if not phone:
                messagebox.showerror("Validasi", "Nomor HP/WhatsApp pelanggan wajib diisi!", parent=dlg)
                return

            try:
                disc_pct = float(ent_disc.get().strip())
                if disc_pct < 0 or disc_pct > 100: raise Exception()
            except Exception:
                messagebox.showerror("Validasi", "Diskon member harus berupa angka 0 - 100%!", parent=dlg)
                return

            try:
                pts = int(ent_points.get().strip())
                if pts < 0: raise Exception()
            except Exception:
                messagebox.showerror("Validasi", "Saldo poin harus bilangan bulat >= 0!", parent=dlg)
                return

            b_date = ent_birth.get().strip() if ent_birth.get().strip() else None
            gender_val = "L" if "L" in cb_gender.get() else "P"
            is_active_val = (cb_status.get() == "Aktif")

            payload = {
                "code": ent_code.get().strip(),
                "name": name,
                "phone": phone,
                "email": ent_email.get().strip() or None,
                "id_card_number": ent_nik.get().strip() or None,
                "gender": gender_val,
                "birth_date": b_date,
                "address": ent_addr.get().strip() or None,
                "city": ent_city.get().strip() or None,
                "tier": cb_tier.get(),
                "discount_percent": disc_pct,
                "points_balance": pts,
                "notes": ent_notes.get().strip() or None,
                "is_active": is_active_val
            }

            btn_save.configure(state="disabled", text="Menyimpan...")
            lbl_loading.configure(text="Sedang memperbarui data pelanggan...")

            def _task():
                return api_client.update_customer(cust["id"], payload)

            def _on_done(res):
                if not dlg.winfo_exists(): return
                messagebox.showinfo("Sukses", f"Data pelanggan '{res['name']}' berhasil diperbarui!", parent=dlg)
                dlg.destroy()
                self.load_data()

            def _on_err(err):
                if not dlg.winfo_exists(): return
                lbl_loading.configure(text="")
                btn_save.configure(state="normal", text="💾 Simpan Perubahan")
                messagebox.showerror("Gagal", str(err), parent=dlg)

            run_in_background(_task, on_done=_on_done, on_error=_on_err, root=dlg)

        btn_save.configure(command=_submit)
        center_window(dlg, 740, 610, self.winfo_toplevel())

    def open_adjust_points_dialog(self):
        cust = self._get_selected_customer()
        if not cust: return

        dlg = tk.Toplevel(self)
        dlg.title(f"Penyesuaian Poin Loyalty - {cust['name']}")
        dlg.geometry("520x360")
        dlg.resizable(False, False)
        dlg.configure(bg="#009688")
        dlg.transient(self)
        dlg.grab_set()

        # Header
        header = tk.Frame(dlg, bg="#004d40", height=60, padx=16, pady=10)
        header.pack(fill="x", side="top")

        lbl_badge = tk.Label(header, text="⭐", font=(FONT_NAME, 16), bg="#f59e0b", fg="#004d40", width=2, relief="solid", bd=1)
        lbl_badge.pack(side="left", padx=(0, 12))

        title_box = tk.Frame(header, bg="#004d40")
        title_box.pack(side="left", fill="y")
        tk.Label(title_box, text=f"Penyesuaian Poin: {cust['name']}", font=(FONT_NAME, 13, "bold"), fg="#38bdf8", bg="#004d40").pack(anchor="w")
        tk.Label(title_box, text=f"Saldo Poin Saat Ini: {cust.get('points_balance', 0):,} Poin", font=(FONT_NAME, 9, "bold"), fg="#fde047", bg="#004d40").pack(anchor="w")

        # Card
        card = tk.Frame(dlg, bg="#ffffff", padx=16, pady=14, relief="solid", bd=1)
        card.pack(fill="both", expand=True, padx=16, pady=(12, 10))

        r1 = tk.Frame(card, bg="#ffffff")
        r1.pack(fill="x", pady=(0, 8))
        tk.Label(r1, text="Jenis Penyesuaian:", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#ffffff").pack(side="left")
        cb_type = ttk.Combobox(r1, values=["(+) Tambah Poin Reward / Bonus", "(-) Kurangi / Tukar Poin Diskon"], state="readonly", width=30)
        cb_type.current(0)
        cb_type.pack(side="left", padx=(8, 0), ipady=2)

        r2 = tk.Frame(card, bg="#ffffff")
        r2.pack(fill="x", pady=(0, 8))
        tk.Label(r2, text="Jumlah Poin *:", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#ffffff").pack(side="left")
        ent_qty = tk.Entry(r2, font=(FONT_NAME, 11, "bold"), bg="#ffffff", fg="#0f172a", relief="solid", bd=1, highlightthickness=1, highlightcolor="#0284c7", width=12)
        ent_qty.insert(0, "100")
        ent_qty.pack(side="left", padx=(8, 0), ipady=3)

        r3 = tk.Frame(card, bg="#ffffff")
        r3.pack(fill="x", pady=(0, 8))
        tk.Label(r3, text="Alasan Penyesuaian *:", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#ffffff").pack(side="left")
        ent_reason = tk.Entry(r3, font=(FONT_NAME, 10), bg="#ffffff", fg="#0f172a", relief="solid", bd=1, highlightthickness=1, highlightcolor="#0284c7")
        ent_reason.insert(0, "Reward Program Promosi Toko")
        ent_reason.pack(side="left", fill="x", expand=True, padx=(8, 0), ipady=3)

        lbl_loading = tk.Label(card, text="", font=(FONT_NAME, 9, "bold"), fg=COLOR_YELLOW, bg="#ffffff")
        lbl_loading.pack(anchor="w")

        # Bottom Bar
        bottom_bar = tk.Frame(dlg, bg="#009688", padx=16, pady=10)
        bottom_bar.pack(fill="x", side="bottom")

        btn_cancel = tk.Button(bottom_bar, text="Batal", font=(FONT_NAME, 10, "bold"), bg="#64748b", fg="#ffffff", relief="flat", cursor="hand2", padx=14, pady=4, command=dlg.destroy)
        btn_cancel.pack(side="right")

        btn_save = tk.Button(bottom_bar, text="⭐ Proses Poin", font=(FONT_NAME, 10, "bold"), bg="#059669", fg="#ffffff", relief="flat", cursor="hand2", padx=14, pady=4)
        btn_save.pack(side="right", padx=(0, 8))

        def _submit():
            try:
                pts = int(ent_qty.get().strip())
                if pts <= 0: raise Exception()
            except Exception:
                messagebox.showerror("Error", "Jumlah poin harus berupa bilangan bulat positif!", parent=dlg)
                return

            reason = ent_reason.get().strip()
            if not reason:
                messagebox.showerror("Error", "Alasan penyesuaian poin wajib diisi!", parent=dlg)
                return

            delta = pts if "Tambah" in cb_type.get() else -pts

            btn_save.configure(state="disabled", text="Memproses...")
            lbl_loading.configure(text="Sedang menyesuaikan saldo poin loyalty...")

            def _task():
                return api_client.adjust_customer_points(cust["id"], delta, reason)

            def _on_done(res):
                if not dlg.winfo_exists(): return
                messagebox.showinfo("Sukses", f"Saldo poin pelanggan '{res['name']}' berhasil diperbarui menjadi {res['points_balance']:,} poin!", parent=dlg)
                dlg.destroy()
                self.load_data()

            def _on_err(err):
                if not dlg.winfo_exists(): return
                lbl_loading.configure(text="")
                btn_save.configure(state="normal", text="⭐ Proses Poin")
                messagebox.showerror("Gagal", str(err), parent=dlg)

            run_in_background(_task, on_done=_on_done, on_error=_on_err, root=dlg)

        btn_save.configure(command=_submit)
        center_window(dlg, 520, 360, self.winfo_toplevel())

    def _delete_selected_customer(self):
        cust = self._get_selected_customer()
        if not cust: return

        if messagebox.askyesno(
            "Konfirmasi Hapus",
            f"Yakin ingin menonaktifkan data pelanggan '{cust['name']}' ({cust['code']})?\nData riwayat transaksi sebelumnya akan tetap tersimpan.",
            parent=self
        ):
            def _task():
                return api_client.delete_customer(cust["id"])

            def _on_done(res):
                messagebox.showinfo("Sukses", res["message"], parent=self)
                self.load_data()

            def _on_err(err):
                messagebox.showerror("Gagal", str(err), parent=self)

            run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)

    def export_customers(self):
        if not self.customers:
            messagebox.showinfo("Export", "Tidak ada data pelanggan untuk diekspor!", parent=self)
            return

        file_types = [("Excel Workbook (*.xlsx)", "*.xlsx"), ("CSV File (*.csv)", "*.csv")] if HAS_OPENPYXL else [("CSV File (*.csv)", "*.csv")]
        default_ext = ".xlsx" if HAS_OPENPYXL else ".csv"
        
        file_path = filedialog.asksaveasfilename(
            title="Simpan Data Pelanggan & Loyalty",
            defaultextension=default_ext,
            filetypes=file_types,
            initialfile=f"Master_Pelanggan_TOKOKU_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
        )
        if not file_path:
            return

        try:
            if file_path.endswith(".xlsx") and HAS_OPENPYXL:
                wb = openpyxl.Workbook()
                ws = wb.active
                ws.title = "Master Pelanggan"

                # Header Style
                header_font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
                header_fill = PatternFill(start_color="004D40", end_color="004D40", fill_type="solid")
                border = Border(
                    left=Side(style='thin', color='CBD5E1'),
                    right=Side(style='thin', color='CBD5E1'),
                    top=Side(style='thin', color='CBD5E1'),
                    bottom=Side(style='thin', color='CBD5E1')
                )

                headers = [
                    "No.", "Kode Member", "Nama Lengkap", "No. HP / WA", "Email", "No. KTP / NIK",
                    "Gender", "Tgl Lahir", "Kota", "Alamat", "Tier Member", "Diskon Member (%)",
                    "Saldo Poin", "Total Akumulasi Poin", "Total Belanja (Rp)", "Jml Transaksi",
                    "Terakhir Belanja", "Tgl Pendaftaran", "Status", "Catatan"
                ]
                ws.append(headers)

                for cell in ws[1]:
                    cell.font = header_font
                    cell.fill = header_fill
                    cell.alignment = Alignment(horizontal="center", vertical="center")

                for idx, c in enumerate(self.customers):
                    row_data = [
                        idx + 1,
                        c.get("code", ""),
                        c.get("name", ""),
                        c.get("phone", ""),
                        c.get("email", "") or "",
                        c.get("id_card_number", "") or "",
                        c.get("gender", "L"),
                        str(c.get("birth_date") or ""),
                        c.get("city", "") or "",
                        c.get("address", "") or "",
                        c.get("tier", "REGULAR"),
                        float(c.get("discount_percent", 0.0)),
                        int(c.get("points_balance", 0)),
                        int(c.get("lifetime_points", 0)),
                        float(c.get("total_spent", 0.0)),
                        int(c.get("total_transactions", 0)),
                        str(c.get("last_transaction_date") or "")[:19],
                        str(c.get("join_date") or ""),
                        "Aktif" if c.get("is_active", True) else "Nonaktif",
                        c.get("notes", "") or ""
                    ]
                    ws.append(row_data)

                # Adjust column widths
                for col in ws.columns:
                    max_len = max(len(str(cell.value or '')) for cell in col)
                    col_letter = openpyxl.utils.get_column_letter(col[0].column)
                    ws.column_dimensions[col_letter].width = max(max_len + 3, 12)

                wb.save(file_path)
            else:
                with open(file_path, "w", newline="", encoding="utf-8") as f:
                    writer = csv.writer(f)
                    writer.writerow([
                        "No", "Kode Member", "Nama Lengkap", "No HP/WA", "Email", "NIK",
                        "Gender", "Tgl Lahir", "Kota", "Alamat", "Tier", "Diskon %",
                        "Saldo Poin", "Total Poin", "Total Belanja", "Jml Transaksi",
                        "Terakhir Belanja", "Tgl Daftar", "Status", "Catatan"
                    ])
                    for idx, c in enumerate(self.customers):
                        writer.writerow([
                            idx + 1,
                            c.get("code", ""),
                            c.get("name", ""),
                            c.get("phone", ""),
                            c.get("email", "") or "",
                            c.get("id_card_number", "") or "",
                            c.get("gender", "L"),
                            str(c.get("birth_date") or ""),
                            c.get("city", "") or "",
                            c.get("address", "") or "",
                            c.get("tier", "REGULAR"),
                            c.get("discount_percent", 0.0),
                            c.get("points_balance", 0),
                            c.get("lifetime_points", 0),
                            c.get("total_spent", 0.0),
                            c.get("total_transactions", 0),
                            str(c.get("last_transaction_date") or ""),
                            str(c.get("join_date") or ""),
                            "Aktif" if c.get("is_active", True) else "Nonaktif",
                            c.get("notes", "") or ""
                        ])

            messagebox.showinfo("Export Berhasil", f"Data pelanggan berhasil diekspor ke file:\n{file_path}", parent=self)
        except Exception as e:
            messagebox.showerror("Export Gagal", f"Gagal mengekspor data: {e}", parent=self)
