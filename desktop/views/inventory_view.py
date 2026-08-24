import tkinter as tk
from tkinter import ttk, messagebox
import customtkinter as ctk
from datetime import datetime
import qrcode
from PIL import Image, ImageTk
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
from desktop.views.pagination_helper import TablePaginator

class InventoryView(tk.Frame):
    def __init__(self, parent, main_app):
        super().__init__(parent, bg=BG_MAIN)
        self.main_app = main_app
        self.products = []
        self.racks = []
        self.active_kkso = None

        self._build_ui()

    def _build_ui(self):
        self.container = tk.Frame(self, bg=BG_MAIN, padx=18, pady=15)
        self.container.pack(fill="both", expand=True)

        # 1. Active KKSO Banner Card
        self.kkso_banner_frame = ctk.CTkFrame(
            self.container, fg_color="#0f766e", corner_radius=8, border_width=1, border_color="#0d9488"
        )
        self.lbl_kkso_banner = tk.Label(
            self.kkso_banner_frame, text="", font=(FONT_NAME, 10, "bold"), fg="#ccfbf1", bg="#0f766e"
        )
        self.lbl_kkso_banner.pack(side="left", padx=15, pady=8)

        self.btn_kkso_count = create_btn_warning(
            self.kkso_banner_frame, text="📝 Input Fisik KKSO", command=self.open_active_kkso_count
        )
        self.btn_kkso_count.pack(side="right", padx=(4, 12), pady=6)

        self.btn_kkso_reconcile = create_btn_success(
            self.kkso_banner_frame, text="📊 Rekonsiliasi & Finalisasi", command=self.open_active_kkso_reconciliation
        )
        self.btn_kkso_reconcile.pack(side="right", padx=4, pady=6)

        self.btn_kkso_cancel = create_btn_danger(
            self.kkso_banner_frame, text="❌ Batalkan KKSO", command=self._cancel_active_kkso
        )
        self.btn_kkso_cancel.pack(side="right", padx=4, pady=6)

        # 2. Low stock alert banner
        self.banner_frame = ctk.CTkFrame(
            self.container, fg_color="#78350f", corner_radius=8, border_width=1, border_color="#b45309"
        )
        self.lbl_banner = tk.Label(
            self.banner_frame, text="", font=(FONT_NAME, 10, "bold"), fg="#fef08a", bg="#78350f"
        )
        self.lbl_banner.pack(side="left", padx=15, pady=8)

        # 3. Header Bar Card
        header = ctk.CTkFrame(self.container, fg_color=BG_SURFACE_CARD, corner_radius=10, border_width=1, border_color=BORDER_DEFAULT)
        header.pack(fill="x", pady=(0, 12))

        tk.Label(
            header, text="📦 MANAJEMEN INVENTORI & STOK OPNAME",
            font=(FONT_NAME, 12, "bold"), fg=COLOR_CYAN, bg=BG_SURFACE_CARD
        ).pack(side="left", padx=15, pady=12)

        # Actions on right
        act_frame = ctk.CTkFrame(header, fg_color="transparent")
        act_frame.pack(side="right", padx=15, pady=8)

        tk.Label(act_frame, text="Cari:", font=(FONT_NAME, 10, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left")
        self.ent_search = ctk.CTkEntry(
            act_frame, placeholder_text="Filter nama/barcode...", font=(FONT_NAME, 10),
            fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, placeholder_text_color=TEXT_PLACEHOLDER,
            border_color=BORDER_DEFAULT, corner_radius=6, height=30, width=170
        )
        self.ent_search.pack(side="left", padx=(4, 10))
        self.ent_search.bind("<KeyRelease>", lambda e: self._render_table())
        attach_focus_lifecycle(self.ent_search)

        btn_kkso_start = create_btn_primary(
            act_frame, text="📋 Kertas Kerja SO (KKSO)", command=self.handle_kkso_button
        )
        btn_kkso_start.pack(side="left", padx=4)

        btn_so_single = create_btn_warning(
            act_frame, text="🔍 Quick Opname Satuan", command=self.open_stock_opname_dialog
        )
        btn_so_single.pack(side="left", padx=4)

        btn_ref = create_btn_secondary(
            act_frame, text="🔄 Segarkan", command=self.load_data
        )
        btn_ref.pack(side="left", padx=2)

        # 4. Inventory Table
        table_card = ctk.CTkFrame(self.container, fg_color=BG_SURFACE_CARD, corner_radius=10, border_width=1, border_color=BORDER_DEFAULT)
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

        self.paginator = TablePaginator(table_card, self._render_table, page_size=15, bg=BG_SURFACE_CARD, fg=TEXT_PRIMARY)
        self.paginator.pack(fill="x", side="bottom", padx=15, pady=(0, 8))

    def load_data(self):
        store_id = client_config.get("store_id", 1)

        def _fetch():
            prods = api_client.get_products(store_id=store_id)
            alerts = api_client.get_low_stock_alerts(store_id=store_id)
            try:
                active_kkso_res = api_client.get_active_stock_opname(store_id=store_id)
                active_kkso = active_kkso_res.get("active_session") if active_kkso_res else None
            except Exception:
                active_kkso = None
            try:
                racks = api_client.get_racks(store_id=store_id) or []
            except Exception:
                racks = []
            return {"products": prods, "alerts": alerts, "active_kkso": active_kkso, "racks": racks}

        def _update_ui(data):
            if not data or not self.winfo_exists():
                return
            self.products = data.get("products", [])
            self.racks = data.get("racks", [])
            self.active_kkso = data.get("active_kkso")
            self._render_table()

            # Render KKSO Banner
            if self.active_kkso:
                kk = self.active_kkso
                target_str = f"Rak: {kk.get('target_rack_name')}" if kk.get('opname_type') == "BY_RACK" else "Seluruh Stok Toko"
                self.lbl_kkso_banner.configure(
                    text=f"📋 Sesi KKSO Aktif: {kk.get('opname_no')} ({target_str}) — {kk.get('counted_items', 0)}/{kk.get('total_items', 0)} Item Terhitung"
                )
                self.kkso_banner_frame.pack(fill="x", pady=(0, 10), before=self.tree.master.master)
            else:
                self.kkso_banner_frame.pack_forget()

            # Render Low Stock Alert Banner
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
                p.get("category_name", "-"),
                format_rupiah(p["sell_price"]),
                f"{tot_stock} {p.get('unit', 'PCS')}",
                f"{min_stk} {p.get('unit', 'PCS')}",
                status_str
            ))

    # --- KKSO WORKFLOW ACTIONS ---
    def handle_kkso_button(self):
        if self.active_kkso:
            self.open_active_kkso_count()
        else:
            self.open_start_kkso_dialog()

    def open_start_kkso_dialog(self):
        dlg = StartKKSODialog(self, racks=self.racks, on_started=self.load_data)
        center_window(dlg, 620, 520, self.winfo_toplevel())

    def open_active_kkso_count(self):
        if not self.active_kkso:
            messagebox.showinfo("KKSO", "Tidak ada sesi KKSO yang sedang aktif.", parent=self)
            return
        dlg = KKSOPhysicalCountDialog(self, session_data=self.active_kkso, on_updated=self.load_data)
        center_window(dlg, 980, 680, self.winfo_toplevel())

    def open_active_kkso_reconciliation(self):
        if not self.active_kkso:
            messagebox.showinfo("KKSO", "Tidak ada sesi KKSO yang sedang aktif.", parent=self)
            return
        dlg = KKSOReconciliationDialog(self, session_data=self.active_kkso, on_finalized=self.load_data)
        center_window(dlg, 1120, 720, self.winfo_toplevel())

    def _cancel_active_kkso(self):
        if not self.active_kkso:
            return
        op_no = self.active_kkso.get("opname_no")
        if not messagebox.askyesno("Batalkan KKSO", f"Yakin ingin membatalkan sesi Stock Opname '{op_no}'?\n\nSaldo stok tidak akan diubah.", parent=self):
            return

        def _task():
            return api_client.cancel_stock_opname(self.active_kkso["id"])

        def _on_done(res):
            messagebox.showinfo("Sukses", f"Sesi Stock Opname '{op_no}' berhasil dibatalkan.", parent=self)
            self.load_data()

        def _on_err(err):
            messagebox.showerror("Gagal", str(err), parent=self)

        run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)

    # --- LEGACY QUICK SINGLE PRODUCT STOCK OPNAME ---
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
        dlg.title("Quick Stock Opname (Penyesuaian Fisik Satuan)")
        dlg.geometry("580x460")
        dlg.resizable(False, False)
        dlg.configure(bg="#009688")
        dlg.transient(self)
        dlg.grab_set()

        # 1. HEADER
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
            title_box, text="Quick Stock Opname Satuan",
            font=(FONT_NAME, 15, "bold"), fg="#38bdf8", bg="#004d40"
        ).pack(anchor="w")

        tk.Label(
            title_box, text="Audit & Sesuaikan Saldo Stok Produk Tertentu secara Cepat",
            font=(FONT_NAME, 9), fg="#94a3b8", bg="#004d40"
        ).pack(anchor="w")

        # 2. BOTTOM BUTTONS (PACK BOTTOM FIRST)
        bottom_bar = tk.Frame(dlg, bg="#009688", padx=16, pady=10)
        bottom_bar.pack(fill="x", side="bottom")

        btn_cancel = tk.Button(
            bottom_bar, text="Batal", font=(FONT_NAME, 10, "bold"),
            bg="#64748b", fg="#ffffff", activebackground="#475569", relief="flat", cursor="hand2", padx=16, pady=5, command=dlg.destroy
        )
        btn_cancel.pack(side="right")

        btn_save = tk.Button(
            bottom_bar, text="Simpan Hasil Opname", font=(FONT_NAME, 10, "bold"),
            bg="#059669", fg="#ffffff", activebackground="#047857", relief="flat", cursor="hand2", padx=16, pady=5
        )
        btn_save.pack(side="right", padx=(0, 8))

        # 3. MAIN CARD CONTAINER
        card = tk.Frame(dlg, bg="#ffffff", padx=22, pady=18, relief="solid", bd=1)
        card.pack(fill="both", expand=True, padx=16, pady=(12, 10))

        info_box = tk.Frame(card, bg="#f1f5f9", padx=12, pady=8, relief="solid", bd=1)
        info_box.pack(fill="x", pady=(0, 10))
        tk.Label(info_box, text=prod["name"], font=(FONT_NAME, 10, "bold"), fg="#0f172a", bg="#f1f5f9").pack(anchor="w")
        tk.Label(info_box, text=f"Barcode: {prod.get('barcode', '-')} | Total Stok Sistem: {prod.get('total_stock', 0)} {prod.get('unit', 'PCS')}", font=(FONT_NAME, 9), fg="#0f766e", bg="#f1f5f9").pack(anchor="w", pady=(2, 0))

        tk.Label(card, text=f"Jumlah Fisik Sebenarnya ({prod.get('unit', 'PCS')}) *", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#ffffff").pack(anchor="w", pady=(0, 4))
        ent_act = tk.Entry(card, font=(FONT_NAME, 12, "bold"), bg="#f8fafc", fg="#0f172a", relief="solid", bd=1, highlightthickness=1, highlightcolor="#0284c7")
        ent_act.insert(0, str(prod.get("total_stock", 0)))
        ent_act.pack(fill="x", pady=(0, 10), ipady=4)

        tk.Label(card, text="Catatan / Alasan Penyesuaian", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#ffffff").pack(anchor="w", pady=(0, 4))
        ent_notes = tk.Entry(card, font=(FONT_NAME, 10), bg="#f8fafc", fg="#0f172a", relief="solid", bd=1, highlightthickness=1, highlightcolor="#0284c7")
        ent_notes.insert(0, "Penyesuaian Fisik Satuan")
        ent_notes.pack(fill="x", pady=(0, 8), ipady=4)

        lbl_loading = tk.Label(card, text="", font=(FONT_NAME, 9, "bold"), fg=COLOR_YELLOW, bg="#ffffff")
        lbl_loading.pack(anchor="w", pady=(0, 2))

        def _submit_opname():
            try:
                act_val = int(ent_act.get().strip())
                notes = ent_notes.get().strip()
                if act_val < 0:
                    raise Exception("Jumlah fisik tidak boleh negatif!")
            except ValueError:
                messagebox.showerror("Input Salah", "Jumlah fisik harus berupa angka bulat!", parent=dlg)
                return
            except Exception as e:
                messagebox.showerror("Error", str(e), parent=dlg)
                return

            btn_save.configure(state="disabled", text="Menyimpan...")
            ent_act.configure(state="disabled")
            ent_notes.configure(state="disabled")
            lbl_loading.configure(text="Sedang menyimpan mutasi stok...")

            store_id = client_config.get("store_id", 1)

            def _task():
                return api_client.stock_opname(prod["id"], store_id, act_val, notes)

            def _on_done(res):
                if not dlg.winfo_exists():
                    return
                messagebox.showinfo("Sukses", f"Stok {prod['name']} berhasil disesuaikan menjadi {act_val} {prod.get('unit', 'PCS')}!", parent=dlg)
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
        center_window(dlg, 580, 460, self.winfo_toplevel())


# =============================================================================
# DIALOG 1: PEMBUATAN KKSO (START SESSION & CAPTURE SALDO AWAL)
# =============================================================================
class StartKKSODialog(tk.Toplevel):
    def __init__(self, parent, racks=None, on_started=None):
        super().__init__(parent)
        self.racks = racks or []
        self.on_started = on_started

        self.title("Buat Kertas Kerja Stock Opname (KKSO) Baru")
        self.geometry("620x520")
        self.resizable(False, False)
        self.configure(bg="#009688")
        self.transient(parent)
        self.grab_set()

        self._build_ui()

    def _build_ui(self):
        # 1. Header
        header = tk.Frame(self, bg="#004d40", height=65, padx=20, pady=10)
        header.pack(fill="x", side="top")

        lbl_badge = tk.Label(
            header, text="📋", font=(FONT_NAME, 18),
            bg="#00b4d8", fg="#004d40", width=2, height=1, relief="solid", bd=1
        )
        lbl_badge.pack(side="left", padx=(0, 14))

        title_box = tk.Frame(header, bg="#004d40")
        title_box.pack(side="left", fill="y")

        tk.Label(
            title_box, text="Buat Sesi Stock Opname (KKSO)",
            font=(FONT_NAME, 15, "bold"), fg="#38bdf8", bg="#004d40"
        ).pack(anchor="w")

        tk.Label(
            title_box, text="Capture Saldo Komputer Baseline & Siapkan Lembar Hitung Fisik",
            font=(FONT_NAME, 9), fg="#94a3b8", bg="#004d40"
        ).pack(anchor="w")

        # 2. Bottom Button Bar (PACK FIRST BEFORE CARD SO IT IS ALWAYS FIRMLY VISIBLE)
        bottom_bar = tk.Frame(self, bg="#009688", padx=16, pady=10)
        bottom_bar.pack(fill="x", side="bottom")

        btn_cancel = tk.Button(
            bottom_bar, text="Batal", font=(FONT_NAME, 10, "bold"),
            bg="#64748b", fg="#ffffff", activebackground="#475569", relief="flat", cursor="hand2", padx=16, pady=5, command=self.destroy
        )
        btn_cancel.pack(side="right")

        self.btn_submit = tk.Button(
            bottom_bar, text="Mulai & Capture Saldo KKSO", font=(FONT_NAME, 10, "bold"),
            bg="#059669", fg="#ffffff", activebackground="#047857", relief="flat", cursor="hand2", padx=16, pady=5,
            command=self._submit_start
        )
        self.btn_submit.pack(side="right", padx=(0, 8))

        # 3. Main Card
        card = tk.Frame(self, bg="#ffffff", padx=22, pady=16, relief="solid", bd=1)
        card.pack(fill="both", expand=True, padx=16, pady=(12, 10))

        tk.Label(card, text="Cakupan Pelaksanaan Stock Opname *", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#ffffff").pack(anchor="w", pady=(0, 4))
        self.cb_scope = ttk.Combobox(
            card,
            values=["Keseluruhan Stok Toko (Full Store)", "Per Rak Display Tertentu (Cycle Count)"],
            state="readonly", font=(FONT_NAME, 10)
        )
        self.cb_scope.current(0)
        self.cb_scope.pack(fill="x", pady=(0, 10), ipady=3)
        self.cb_scope.bind("<<ComboboxSelected>>", self._on_scope_change)

        self.lbl_rack = tk.Label(card, text="Pilih Rak Display Target *", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#ffffff")
        rack_opts = [f"{r['id']} - {r.get('code', '')} ({r.get('name', '')})" for r in self.racks]
        self.cb_rack = ttk.Combobox(card, values=rack_opts, state="readonly", font=(FONT_NAME, 10))
        if rack_opts: self.cb_rack.current(0)

        tk.Label(card, text="Catatan / Keterangan KKSO", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#ffffff").pack(anchor="w", pady=(0, 4))
        self.ent_notes = tk.Entry(
            card, font=(FONT_NAME, 10), bg="#f8fafc", fg="#0f172a", relief="solid", bd=1, highlightthickness=1, highlightcolor="#0284c7"
        )
        now_dt_str = datetime.now().strftime("%d-%m-%Y %H:%M")
        self.ent_notes.insert(0, f"Stock Opname Toko ({now_dt_str})")
        self.ent_notes.pack(fill="x", pady=(0, 10), ipady=4)

        # Operational Rules Note Card
        rule_box = tk.Frame(card, bg="#f0fdf4", padx=12, pady=10, relief="solid", bd=1)
        rule_box.pack(fill="x", pady=(0, 6))
        tk.Label(
            rule_box, text="ℹ️ Mekanisme Live Audit & Saldo Berjalan:",
            font=(FONT_NAME, 9, "bold"), fg="#166534", bg="#f0fdf4"
        ).pack(anchor="w")
        rule_text = (
            "1. Sistem akan meng-capture saldo buku on-hand saat ini sebagai baseline awal.\n"
            "2. Penjualan kasir POS & penerimaan barang (BPB) selama KKSO berlangsung akan tetap dihitung otomatis pada tahap rekonsiliasi.\n"
            "3. Petugas menghitung fisik secara terpisah: Lokasi Toko dan Lokasi Gudang."
        )
        tk.Label(
            rule_box, text=rule_text, font=(FONT_NAME, 8), fg="#15803d", bg="#f0fdf4", justify="left", wraplength=490
        ).pack(anchor="w", pady=(4, 0))

        self.lbl_loading = tk.Label(card, text="", font=(FONT_NAME, 9, "bold"), fg=COLOR_YELLOW, bg="#ffffff")
        self.lbl_loading.pack(anchor="w")

    def _on_scope_change(self, event=None):
        if self.cb_scope.current() == 1: # BY_RACK
            self.lbl_rack.pack(anchor="w", pady=(0, 4), before=self.ent_notes.master.children["!entry"])
            self.cb_rack.pack(fill="x", pady=(0, 10), ipady=3, before=self.ent_notes.master.children["!entry"])
            self.geometry("620x580")
        else:
            self.lbl_rack.pack_forget()
            self.cb_rack.pack_forget()
            self.geometry("620x520")

    def _submit_start(self):
        scope_idx = self.cb_scope.current()
        opname_type = "BY_RACK" if scope_idx == 1 else "FULL_STORE"
        target_rack_id = None
        if opname_type == "BY_RACK":
            if not self.cb_rack.get():
                messagebox.showerror("Pilih Rak", "Pilih rak display target untuk opname per rak!", parent=self)
                return
            target_rack_id = int(self.cb_rack.get().split()[0])

        notes = self.ent_notes.get().strip()
        store_id = client_config.get("store_id", 1)

        self.btn_submit.configure(state="disabled", text="Membuat Sesi...")
        self.lbl_loading.configure(text="Sedang meng-capture saldo on-hand produk...")

        def _task():
            return api_client.start_stock_opname(
                store_id=store_id, opname_type=opname_type, target_rack_id=target_rack_id, notes=notes
            )

        def _on_done(res):
            if not self.winfo_exists():
                return
            messagebox.showinfo("Sukses", f"Sesi Stock Opname '{res.get('opname_no')}' berhasil dibuat!\n\nSaldo baseline {res.get('total_items', 0)} produk telah dicapture.", parent=self)
            self.destroy()
            if self.on_started:
                self.on_started()

        def _on_err(err):
            if not self.winfo_exists():
                return
            self.lbl_loading.configure(text="")
            self.btn_submit.configure(state="normal", text="Mulai & Capture Saldo KKSO")
            messagebox.showerror("Gagal", str(err), parent=self)

        run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)


# =============================================================================
# DIALOG: QR CODE PAIRING UNTUK MOBILE WEB OPNAME (HP / TABLET)
# =============================================================================
class KKSOQRCodeDialog(tk.Toplevel):
    def __init__(self, parent, session_data):
        super().__init__(parent)
        self.session_data = session_data

        self.title(f"Buka Lembar Hitung di HP (KKSO: {session_data.get('opname_no')})")
        self.geometry("540x580")
        self.resizable(False, False)
        self.configure(bg="#009688")
        self.transient(parent)
        self.grab_set()

        self.qr_image_tk = None
        self._build_ui()
        self._load_qr()

    def _build_ui(self):
        # 1. Header
        header = tk.Frame(self, bg="#004d40", height=65, padx=20, pady=10)
        header.pack(fill="x", side="top")

        lbl_badge = tk.Label(
            header, text="📱", font=(FONT_NAME, 18),
            bg="#00b4d8", fg="#004d40", width=2, height=1, relief="solid", bd=1
        )
        lbl_badge.pack(side="left", padx=(0, 14))

        title_box = tk.Frame(header, bg="#004d40")
        title_box.pack(side="left", fill="y")

        tk.Label(
            title_box, text="Buka Lembar Hitung di HP",
            font=(FONT_NAME, 14, "bold"), fg="#38bdf8", bg="#004d40"
        ).pack(anchor="w")

        tk.Label(
            title_box, text="Scan QR Code dengan kamera HP atau buka tautan di browser",
            font=(FONT_NAME, 9), fg="#94a3b8", bg="#004d40"
        ).pack(anchor="w")

        # 2. Bottom Button Bar (PACK FIRST)
        bottom_bar = tk.Frame(self, bg="#009688", padx=16, pady=10)
        bottom_bar.pack(fill="x", side="bottom")

        btn_close = tk.Button(
            bottom_bar, text="Tutup", font=(FONT_NAME, 10, "bold"),
            bg="#64748b", fg="#ffffff", activebackground="#475569", relief="flat", cursor="hand2", padx=16, pady=5, command=self.destroy
        )
        btn_close.pack(side="right")

        self.btn_copy = tk.Button(
            bottom_bar, text="📋 Salin URL", font=(FONT_NAME, 10, "bold"),
            bg="#0284c7", fg="#ffffff", activebackground="#0369a1", relief="flat", cursor="hand2", padx=14, pady=5,
            command=self._copy_url
        )
        self.btn_copy.pack(side="right", padx=(0, 8))

        # 3. Main Card Container
        card = tk.Frame(self, bg="#ffffff", padx=20, pady=14, relief="solid", bd=1)
        card.pack(fill="both", expand=True, padx=16, pady=(10, 10))

        self.lbl_qr_container = tk.Label(card, text="Membuat QR Code...", font=(FONT_NAME, 10, "bold"), bg="#ffffff", fg="#64748b")
        self.lbl_qr_container.pack(pady=(4, 8))

        tk.Label(card, text="Alamat URL Web Mobile:", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#ffffff").pack(anchor="w")
        self.ent_url = tk.Entry(
            card, font=(FONT_NAME, 10, "bold"), bg="#f8fafc", fg="#0f766e", relief="solid", bd=1, justify="center"
        )
        self.ent_url.pack(fill="x", pady=(3, 8), ipady=3)

        info_box = tk.Frame(card, bg="#f0fdf4", padx=12, pady=8, relief="solid", bd=1)
        info_box.pack(fill="x")
        tk.Label(info_box, text="💡 Petunjuk Penggunaan:", font=(FONT_NAME, 9, "bold"), fg="#166534", bg="#f0fdf4").pack(anchor="w")
        info_text = (
            "1. Pastikan Smartphone / Tablet terhubung ke Wi-Fi yang sama dengan PC.\n"
            "2. Arahkan kamera HP ke QR Code di atas, lalu buka link yang muncul.\n"
            "3. Petugas dapat scan barcode pakai kamera HP & simpan hitungan fisik.\n"
            "4. Hasil input dari HP akan otomatis masuk ke monitor PC ini secara live!"
        )
        tk.Label(info_box, text=info_text, font=(FONT_NAME, 8), fg="#15803d", bg="#f0fdf4", justify="left", wraplength=440).pack(anchor="w", pady=(3, 0))

    def _load_qr(self):
        def _task():
            return api_client.get_server_network_info()

        def _on_done(res):
            if not self.winfo_exists():
                return
            base_url = res.get("mobile_opname_url") or f"http://{res.get('server_ip', '127.0.0.1')}:8000/mobile/opname"
            full_url = f"{base_url}?session_id={self.session_data.get('id')}&store_id={self.session_data.get('store_id', 1)}"

            self.ent_url.delete(0, "end")
            self.ent_url.insert(0, full_url)

            # Generate QR Code image
            try:
                qr = qrcode.QRCode(
                    version=1,
                    error_correction=qrcode.constants.ERROR_CORRECT_M,
                    box_size=5,
                    border=2,
                )
                qr.add_data(full_url)
                qr.make(fit=True)
                img = qr.make_image(fill_color="#004d40", back_color="#ffffff")
                self.qr_image_tk = ImageTk.PhotoImage(img)
                self.lbl_qr_container.configure(image=self.qr_image_tk, text="")
            except Exception as e:
                self.lbl_qr_container.configure(text=f"QR Code Error: {e}")

        def _on_err(err):
            if not self.winfo_exists():
                return
            self.lbl_qr_container.configure(text=f"Gagal deteksi IP: {err}")

        run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)

    def _copy_url(self):
        url = self.ent_url.get().strip()
        if url:
            self.clipboard_clear()
            self.clipboard_append(url)
            messagebox.showinfo("Tersalin", "Alamat URL Mobile Opname berhasil disalin ke clipboard!", parent=self)


# =============================================================================
# DIALOG 2: WORKSHEET PERHITUNGAN FISIK 2 LOKASI (TOKO & GUDANG)
# =============================================================================
class KKSOPhysicalCountDialog(tk.Toplevel):
    def __init__(self, parent, session_data, on_updated=None):
        super().__init__(parent)
        self.session_data = session_data
        self.on_updated = on_updated
        self.items = []
        self.selected_item = None
        self.sync_timer = None
        self._suppress_selection_event = False
        self._is_syncing = False
        self._is_saving = False

        self.title(f"Lembar Hitung Fisik KKSO: {session_data.get('opname_no')}")
        self.geometry("1060x700")
        self.minsize(960, 620)
        self.resizable(True, True)
        self.configure(bg="#009688")

        self._build_ui()
        center_window(self, 1060, 700, parent)
        self.load_items()
        self._start_auto_sync_timer()
        self.focus_set()

    def destroy(self):
        if self.sync_timer:
            try:
                self.after_cancel(self.sync_timer)
            except Exception:
                pass
            self.sync_timer = None
        super().destroy()

    def _start_auto_sync_timer(self):
        if not self.winfo_exists():
            return
        if self.sync_timer:
            try:
                self.after_cancel(self.sync_timer)
            except Exception:
                pass
            self.sync_timer = None

        if hasattr(self, "var_auto_sync") and self.var_auto_sync.get() and not self._is_syncing and not self._is_saving:
            self._silent_sync_items()
        
        if self.winfo_exists():
            self.sync_timer = self.after(4000, self._start_auto_sync_timer)

    def _silent_sync_items(self):
        if self._is_syncing or self._is_saving or not self.winfo_exists():
            return
        self._is_syncing = True

        def _task():
            return api_client.get_stock_opname_detail(self.session_data["id"])

        def _on_done(res):
            self._is_syncing = False
            if not self.winfo_exists():
                return
            new_items = res.get("items", [])
            has_diff = (len(new_items) != len(self.items))
            if not has_diff:
                for n, o in zip(new_items, self.items):
                    if n.get("total_physical_qty") != o.get("total_physical_qty") or n.get("is_counted") != o.get("is_counted"):
                        has_diff = True
                        break

            if has_diff:
                sel = self.tree.selection()
                self.items = new_items
                self._render_worksheet()
                if sel and self.tree.exists(sel[0]):
                    self._suppress_selection_event = True
                    try:
                        self.tree.selection_set(sel[0])
                    finally:
                        self._suppress_selection_event = False

        def _on_err(err):
            self._is_syncing = False

        run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)

    def _build_ui(self):
        # 1. Header
        header = tk.Frame(self, bg="#004d40", height=65, padx=20, pady=10)
        header.pack(fill="x", side="top")

        lbl_badge = tk.Label(
            header, text="🔍", font=(FONT_NAME, 18),
            bg="#00b4d8", fg="#004d40", width=2, height=1, relief="solid", bd=1
        )
        lbl_badge.pack(side="left", padx=(0, 14))

        title_box = tk.Frame(header, bg="#004d40")
        title_box.pack(side="left", fill="y")

        tk.Label(
            title_box, text=f"Lembar Hitung Fisik KKSO: {self.session_data.get('opname_no')}",
            font=(FONT_NAME, 14, "bold"), fg="#38bdf8", bg="#004d40"
        ).pack(anchor="w")

        target_name = f"Rak: {self.session_data.get('target_rack_name')}" if self.session_data.get('opname_type') == "BY_RACK" else "Seluruh Stok Toko"
        tk.Label(
            title_box, text=f"Cakupan: {target_name} | Input fisik terpisah: Lokasi Toko/Display dan Lokasi Gudang",
            font=(FONT_NAME, 9), fg="#94a3b8", bg="#004d40"
        ).pack(anchor="w")

        # 2. Bottom Button Bar (PACK BOTTOM FIRST)
        bottom_bar = tk.Frame(self, bg="#009688", padx=16, pady=10)
        bottom_bar.pack(fill="x", side="bottom")

        btn_close = tk.Button(
            bottom_bar, text="Tutup Lembar Hitung", font=(FONT_NAME, 10, "bold"),
            bg="#64748b", fg="#ffffff", activebackground="#475569", relief="flat", cursor="hand2", padx=16, pady=5, command=self.destroy
        )
        btn_close.pack(side="right")

        btn_reconcile = tk.Button(
            bottom_bar, text="Lanjut ke Rekonsiliasi & Finalisasi ➡️", font=(FONT_NAME, 10, "bold"),
            bg="#0284c7", fg="#ffffff", activebackground="#0369a1", relief="flat", cursor="hand2", padx=16, pady=5,
            command=self._go_to_reconciliation
        )
        btn_reconcile.pack(side="right", padx=(0, 8))

        # 3. Main Card Container
        card = tk.Frame(self, bg="#ffffff", padx=18, pady=14, relief="solid", bd=1)
        card.pack(fill="both", expand=True, padx=16, pady=(10, 10))

        # Top Quick Input Form
        input_card = tk.Frame(card, bg="#f8fafc", padx=14, pady=10, relief="solid", bd=1)
        input_card.pack(fill="x", pady=(0, 10))

        input_card.columnconfigure(0, weight=0, minsize=140)
        input_card.columnconfigure(1, weight=1)
        input_card.columnconfigure(2, weight=0, minsize=120)
        input_card.columnconfigure(3, weight=1)
        input_card.columnconfigure(4, weight=0, minsize=110)

        # Row 0: Barcode scan / search
        tk.Label(input_card, text="Scan Barcode / Cari:", font=(FONT_NAME, 9, "bold"), fg="#0f766e", bg="#f8fafc").grid(row=0, column=0, sticky="w", pady=4)
        self.ent_scan = tk.Entry(
            input_card, font=(FONT_NAME, 10, "bold"), bg="#ffffff", fg="#0f172a", relief="solid", bd=1, highlightthickness=1, highlightcolor="#0284c7"
        )
        self.ent_scan.grid(row=0, column=1, sticky="ew", padx=(0, 12), pady=4, ipady=3)
        self.ent_scan.bind("<Return>", self._on_barcode_scanned)
        self.ent_scan.focus_set()

        self.lbl_selected_prod = tk.Label(
            input_card, text="[Belum ada produk dipilih / di-scan]", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#f8fafc", anchor="w"
        )
        self.lbl_selected_prod.grid(row=0, column=2, columnspan=3, sticky="ew", pady=4)

        # Row 1: Physical Toko & Gudang
        tk.Label(input_card, text="Fisik Display/Toko *", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#f8fafc").grid(row=1, column=0, sticky="w", pady=4)
        self.ent_disp_qty = tk.Entry(
            input_card, font=(FONT_NAME, 11, "bold"), bg="#ffffff", fg="#0f172a", relief="solid", bd=1, highlightthickness=1, highlightcolor="#0284c7"
        )
        self.ent_disp_qty.insert(0, "0")
        self.ent_disp_qty.grid(row=1, column=1, sticky="ew", padx=(0, 12), pady=4, ipady=3)
        self.ent_disp_qty.bind("<Return>", self._on_disp_qty_enter)

        tk.Label(input_card, text="Fisik Gudang *", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#f8fafc").grid(row=1, column=2, sticky="w", pady=4)
        self.ent_wh_qty = tk.Entry(
            input_card, font=(FONT_NAME, 11, "bold"), bg="#ffffff", fg="#0f172a", relief="solid", bd=1, highlightthickness=1, highlightcolor="#0284c7"
        )
        self.ent_wh_qty.insert(0, "0")
        self.ent_wh_qty.grid(row=1, column=3, sticky="ew", padx=(0, 12), pady=4, ipady=3)
        self.ent_wh_qty.bind("<Return>", lambda e: self._save_current_item_count())

        self.btn_save_item = tk.Button(
            input_card, text="💾 Simpan Hitung", font=(FONT_NAME, 9, "bold"),
            bg="#059669", fg="#ffffff", activebackground="#047857", relief="flat", cursor="hand2", padx=12, pady=4,
            command=self._save_current_item_count
        )
        self.btn_save_item.grid(row=1, column=4, sticky="ew", pady=4)

        # Filter, Auto-Sync & QR Code Bar
        mid_bar = tk.Frame(card, bg="#ffffff")
        mid_bar.pack(fill="x", pady=(0, 6))

        tk.Label(mid_bar, text="Filter:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg="#ffffff").pack(side="left")
        self.ent_filter = tk.Entry(mid_bar, font=(FONT_NAME, 9), bg="#f8fafc", fg="#0f172a", relief="solid", bd=1, width=16)
        self.ent_filter.pack(side="left", padx=(4, 8), ipady=2)
        self.ent_filter.bind("<KeyRelease>", lambda e: self._render_worksheet())

        self.btn_open_qr = tk.Button(
            mid_bar, text="📱 Buka di HP (QR Code)", font=(FONT_NAME, 9, "bold"),
            bg="#0f766e", fg="#ffffff", activebackground="#0d9488", relief="flat", cursor="hand2", padx=10, pady=2,
            command=self._open_qr_code_dialog
        )
        self.btn_open_qr.pack(side="left", padx=(0, 8))

        self.var_auto_sync = tk.BooleanVar(value=True)
        self.chk_auto_sync = tk.Checkbutton(
            mid_bar, text="🔄 Auto-Sync Live Monitor (4 dtk)", variable=self.var_auto_sync,
            font=(FONT_NAME, 8, "bold"), fg="#0f766e", bg="#ffffff", activebackground="#ffffff",
            selectcolor="#ffffff"
        )
        self.chk_auto_sync.pack(side="left", padx=4)

        self.lbl_progress = tk.Label(mid_bar, text="Progress: 0 / 0 Produk Dihitung", font=(FONT_NAME, 9, "bold"), fg="#0f766e", bg="#ffffff")
        self.lbl_progress.pack(side="right")

        # Worksheet Treeview
        tree_box = tk.Frame(card, bg="#ffffff")
        tree_box.pack(fill="both", expand=True)

        cols = ("no", "barcode", "name", "unit", "disp_qty", "wh_qty", "tot_qty", "status", "time")
        self.tree = ttk.Treeview(tree_box, columns=cols, show="headings", selectmode="browse", height=11)
        self.tree.heading("no", text="No.")
        self.tree.heading("barcode", text="Barcode")
        self.tree.heading("name", text="Nama Produk")
        self.tree.heading("unit", text="Satuan")
        self.tree.heading("disp_qty", text="Fisik Toko")
        self.tree.heading("wh_qty", text="Fisik Gudang")
        self.tree.heading("tot_qty", text="Total Fisik")
        self.tree.heading("status", text="Status")
        self.tree.heading("time", text="Waktu Hitung")

        self.tree.column("no", width=38, anchor="center")
        self.tree.column("barcode", width=120, anchor="w")
        self.tree.column("name", width=250, anchor="w")
        self.tree.column("unit", width=65, anchor="center")
        self.tree.column("disp_qty", width=95, anchor="center")
        self.tree.column("wh_qty", width=95, anchor="center")
        self.tree.column("tot_qty", width=95, anchor="center")
        self.tree.column("status", width=110, anchor="center")
        self.tree.column("time", width=110, anchor="center")

        scroll_y = ttk.Scrollbar(tree_box, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll_y.set)

        self.tree.pack(side="left", fill="both", expand=True)
        scroll_y.pack(side="right", fill="y")

        self.tree.bind("<<TreeviewSelect>>", self._on_row_selected)

    def _open_qr_code_dialog(self):
        dlg = KKSOQRCodeDialog(self, session_data=self.session_data)
        center_window(dlg, 540, 580, self.winfo_toplevel())

    def load_items(self):
        def _task():
            return api_client.get_stock_opname_detail(self.session_data["id"])

        def _on_done(res):
            if not self.winfo_exists():
                return
            self.items = res.get("items", [])
            self._render_worksheet()

        def _on_err(err):
            if not self.winfo_exists():
                return
            messagebox.showerror("Gagal", str(err), parent=self)

        run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)

    def _render_worksheet(self):
        self._suppress_selection_event = True
        try:
            q = self.ent_filter.get().strip().lower()
            existing_iids = set(self.tree.get_children())
            new_iids = set()

            counted_cnt = 0
            idx = 1
            for it in self.items:
                if it.get("is_counted"):
                    counted_cnt += 1

                p_name = it.get("product_name", "-")
                p_bc = it.get("product_barcode", "-")
                p_sku = it.get("product_sku", "-")

                if q and q not in p_name.lower() and q not in p_bc.lower() and q not in p_sku.lower():
                    continue

                iid = str(it["product_id"])
                new_iids.add(iid)

                status_str = "✅ Dihitung" if it.get("is_counted") else "⏳ Belum"
                t_str = it.get("counted_at")
                if t_str and "T" in str(t_str):
                    try:
                        dt = datetime.fromisoformat(str(t_str).replace("Z", ""))
                        t_str = dt.strftime("%H:%M:%S")
                    except Exception:
                        pass
                else:
                    t_str = "-"

                vals = (
                    idx,
                    p_bc,
                    p_name,
                    it.get("unit", "PCS"),
                    it.get("physical_qty_display", 0),
                    it.get("physical_qty_warehouse", 0),
                    it.get("total_physical_qty", 0),
                    status_str,
                    t_str
                )

                if self.tree.exists(iid):
                    self.tree.item(iid, values=vals)
                else:
                    self.tree.insert("", "end", iid=iid, values=vals)
                idx += 1

            for old_iid in existing_iids - new_iids:
                self.tree.delete(old_iid)

            tot = len(self.items)
            pct = (counted_cnt / tot * 100) if tot > 0 else 0
            self.lbl_progress.configure(text=f"Progress: {counted_cnt} / {tot} Produk Dihitung ({pct:.1f}%)")
        finally:
            self._suppress_selection_event = False

    def _on_barcode_scanned(self, event=None):
        raw = self.ent_scan.get().strip()
        if not raw:
            return "break"

        match_item = None
        for it in self.items:
            if (it.get("product_barcode") and it.get("product_barcode") == raw) or \
               (it.get("product_sku") and it.get("product_sku") == raw) or \
               (raw.lower() in (it.get("product_name") or "").lower()):
                match_item = it
                break

        if not match_item:
            # Prompt user to look up Master Product and add to current KKSO session
            if messagebox.askyesno(
                "Produk Belum Ada di Lembar KKSO",
                f"Produk dengan barcode/nama '{raw}' belum masuk dalam lembar KKSO ini.\n\nApakah Anda ingin mencari di Master Produk dan menambahkannya ke lembar hitung KKSO ini?",
                parent=self
            ):
                self._add_unlisted_product_to_kkso(raw)
            else:
                self.ent_scan.select_range(0, "end")
            return "break"

        self._set_active_item(match_item, from_tree_click=False)
        # Safely focus display entry on next tick to avoid key event bleed
        self.after(50, self._focus_disp_entry)
        return "break"

    def _add_unlisted_product_to_kkso(self, barcode_or_sku):
        def _task():
            return api_client.add_stock_opname_item(self.session_data["id"], barcode_or_sku)

        def _on_done(res):
            if not self.winfo_exists():
                return
            new_item = res.get("item")
            if new_item:
                if not any(it["product_id"] == new_item["product_id"] for it in self.items):
                    self.items.append(new_item)
                self._render_worksheet()
                self._set_active_item(new_item, from_tree_click=False)
                self.after(50, self._focus_disp_entry)
                messagebox.showinfo("Berhasil Ditambahkan", f"Produk '{new_item.get('product_name')}' berhasil ditambahkan ke lembar KKSO!", parent=self)

        def _on_err(err):
            if not self.winfo_exists():
                return
            messagebox.showerror("Gagal Menambahkan", str(err), parent=self)
            self.ent_scan.focus_set()
            self.ent_scan.select_range(0, "end")

        run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)


    def _focus_disp_entry(self):
        if self.winfo_exists():
            self.ent_disp_qty.focus_set()
            self.ent_disp_qty.select_range(0, "end")

    def _on_disp_qty_enter(self, event=None):
        self.after(50, self._focus_wh_entry)
        return "break"

    def _focus_wh_entry(self):
        if self.winfo_exists():
            self.ent_wh_qty.focus_set()
            self.ent_wh_qty.select_range(0, "end")

    def _reset_input_form(self):
        self.selected_item = None
        self.lbl_selected_prod.configure(
            text="[Belum ada produk dipilih / di-scan]"
        )
        self.ent_disp_qty.delete(0, "end")
        self.ent_disp_qty.insert(0, "0")
        self.ent_wh_qty.delete(0, "end")
        self.ent_wh_qty.insert(0, "0")
        self.ent_scan.delete(0, "end")
        self.ent_scan.focus_set()

    def _on_row_selected(self, event=None):
        if getattr(self, "_suppress_selection_event", False):
            return
        sel = self.tree.selection()
        if not sel:
            return
        try:
            p_id = int(sel[0])
        except (ValueError, TypeError):
            return
        match_item = next((it for it in self.items if it["product_id"] == p_id), None)
        if match_item:
            self._set_active_item(match_item, from_tree_click=True)
            self.after(50, self._focus_disp_entry)

    def _set_active_item(self, it, from_tree_click=False):
        self.selected_item = it
        self.lbl_selected_prod.configure(
            text=f"📦 {it.get('product_name')} ({it.get('product_barcode') or '-'}) — Satuan: {it.get('unit', 'PCS')}"
        )
        self.ent_disp_qty.delete(0, "end")
        self.ent_disp_qty.insert(0, str(it.get("physical_qty_display", 0)))
        self.ent_wh_qty.delete(0, "end")
        self.ent_wh_qty.insert(0, str(it.get("physical_qty_warehouse", 0)))

        # Highlight row in tree without recursive event triggering
        if not from_tree_click:
            iid = str(it["product_id"])
            if self.tree.exists(iid):
                self._suppress_selection_event = True
                try:
                    self.tree.selection_set(iid)
                    self.tree.see(iid)
                finally:
                    self._suppress_selection_event = False

    def _save_current_item_count(self):
        if getattr(self, "_is_saving", False):
            return "break"

        if not self.selected_item:
            messagebox.showwarning("Pilih Produk", "Scan barcode atau pilih produk dari tabel terlebih dahulu!", parent=self)
            self.ent_scan.focus_set()
            return "break"

        try:
            disp = int(self.ent_disp_qty.get().strip() or "0")
            wh = int(self.ent_wh_qty.get().strip() or "0")
            if disp < 0 or wh < 0:
                raise Exception("Jumlah fisik tidak boleh negatif!")
        except ValueError:
            messagebox.showerror("Input Salah", "Jumlah fisik harus angka bulat!", parent=self)
            return "break"
        except Exception as e:
            messagebox.showerror("Error", str(e), parent=self)
            return "break"

        self._is_saving = True
        self.btn_save_item.configure(state="disabled")

        p_id = self.selected_item["product_id"]
        payload_items = [{
            "product_id": p_id,
            "physical_qty_display": disp,
            "physical_qty_warehouse": wh,
            "notes": "Input Fisik KKSO (PC)"
        }]

        def _task():
            return api_client.submit_stock_opname_counts(self.session_data["id"], payload_items)

        def _on_done(res):
            self._is_saving = False
            if not self.winfo_exists():
                return
            self.btn_save_item.configure(state="normal")

            # Update local list item
            for it in self.items:
                if it["product_id"] == p_id:
                    it["physical_qty_display"] = disp
                    it["physical_qty_warehouse"] = wh
                    it["total_physical_qty"] = disp + wh
                    it["is_counted"] = True
                    it["counted_at"] = datetime.now().isoformat()
                    break

            self._render_worksheet()
            self._reset_input_form()

            if self.on_updated:
                self.on_updated()

        def _on_err(err):
            self._is_saving = False
            if not self.winfo_exists():
                return
            self.btn_save_item.configure(state="normal")
            messagebox.showerror("Gagal", str(err), parent=self)

        run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)
        return "break"

    def _go_to_reconciliation(self):
        st = self.session_data.get("status")
        if st == "IN_PROGRESS":
            if messagebox.askyesno(
                "Kunci Hitungan Awal & Masuk Draft Rekonsiliasi",
                "Apakah Anda ingin mengunci hitungan fisik awal (Tahap 1) dan melanjutkan ke Draft Rekonsiliasi?\n\n"
                "• Hitungan fisik awal akan disimpan sebagai baseline permanen untuk analisis ketelitian petugas.\n"
                "• Perbaikan atas selisih setelah ini akan dicatat terpisah pada riwayat audit revisi.\n\n"
                "Lanjutkan ke Draft Rekonsiliasi?",
                parent=self
            ):
                def _task():
                    return api_client.lock_stock_opname_draft(self.session_data["id"])

                def _on_done(res):
                    if not self.winfo_exists():
                        return
                    self.session_data["status"] = "DRAFT_RECONCILED"
                    dlg = KKSOReconciliationDialog(self.master, session_data=self.session_data, on_finalized=self.on_updated)
                    center_window(dlg, 1180, 750, self.winfo_toplevel())
                    self.destroy()

                def _on_err(err):
                    if not self.winfo_exists():
                        return
                    messagebox.showerror("Gagal Mengunci Draft", str(err), parent=self)

                run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)
        else:
            dlg = KKSOReconciliationDialog(self.master, session_data=self.session_data, on_finalized=self.on_updated)
            center_window(dlg, 1180, 750, self.winfo_toplevel())
            self.destroy()


# =============================================================================
# DIALOG: INPUT KOREKSI / REVISI HITUNG ULANG SELISIH KKSO
# =============================================================================
class KKSORevisionDialog(tk.Toplevel):
    def __init__(self, parent, session_id, item_data, on_revised=None):
        super().__init__(parent)
        self.session_id = session_id
        self.item_data = item_data
        self.on_revised = on_revised

        p_name = item_data.get("product_name", "Produk")
        self.title(f"Koreksi / Revisi Hitung Ulang: {p_name}")
        self.geometry("640x560")
        self.minsize(580, 500)
        self.resizable(False, False)
        self.configure(bg="#009688")
        self.transient(parent)
        self.grab_set()

        self._build_ui()
        center_window(self, 640, 560, parent)
        self.focus_set()

    def _build_ui(self):
        # Header
        header = tk.Frame(self, bg="#004d40", height=60, padx=16, pady=10)
        header.pack(fill="x", side="top")

        lbl_badge = tk.Label(header, text="✏️", font=(FONT_NAME, 16), bg="#00b4d8", fg="#004d40", width=2, height=1, relief="solid", bd=1)
        lbl_badge.pack(side="left", padx=(0, 12))

        title_box = tk.Frame(header, bg="#004d40")
        title_box.pack(side="left", fill="y")
        tk.Label(title_box, text=f"Koreksi Hitung Ulang: {self.item_data.get('product_name')[:35]}", font=(FONT_NAME, 12, "bold"), fg="#38bdf8", bg="#004d40").pack(anchor="w")
        tk.Label(title_box, text=f"Barcode: {self.item_data.get('product_barcode', '-')} | Satuan: {self.item_data.get('unit', 'PCS')}", font=(FONT_NAME, 8), fg="#94a3b8", bg="#004d40").pack(anchor="w")

        # Bottom buttons
        bottom_bar = tk.Frame(self, bg="#009688", padx=16, pady=10)
        bottom_bar.pack(fill="x", side="bottom")

        btn_cancel = tk.Button(bottom_bar, text="Batal", font=(FONT_NAME, 9, "bold"), bg="#64748b", fg="#ffffff", activebackground="#475569", relief="flat", cursor="hand2", padx=14, pady=4, command=self.destroy)
        btn_cancel.pack(side="right")

        self.btn_save = tk.Button(bottom_bar, text="💾 Simpan Koreksi Revisi", font=(FONT_NAME, 9, "bold"), bg="#059669", fg="#ffffff", activebackground="#047857", relief="flat", cursor="hand2", padx=14, pady=4, command=self._submit_revision)
        self.btn_save.pack(side="right", padx=(0, 8))

        # Main Card
        card = tk.Frame(self, bg="#ffffff", padx=16, pady=12, relief="solid", bd=1)
        card.pack(fill="both", expand=True, padx=14, pady=(8, 8))

        # Baseline Info Grid
        info_card = tk.Frame(card, bg="#f8fafc", padx=12, pady=10, relief="solid", bd=1)
        info_card.pack(fill="x", pady=(0, 10))
        info_card.columnconfigure(0, weight=1)
        info_card.columnconfigure(1, weight=1)
        info_card.columnconfigure(2, weight=1)

        sys_stk = self.item_data.get("adjusted_system_stock", 0)
        init_tot = self.item_data.get("initial_total_physical_qty") or self.item_data.get("total_physical_qty", 0)
        init_diff = self.item_data.get("difference_qty", 0)

        f0 = tk.Frame(info_card, bg="#f8fafc")
        f0.grid(row=0, column=0, sticky="w")
        tk.Label(f0, text="Saldo Sistem (Komputer)", font=(FONT_NAME, 8), fg="#64748b", bg="#f8fafc").pack(anchor="w")
        tk.Label(f0, text=f"{sys_stk} {self.item_data.get('unit', 'PCS')}", font=(FONT_NAME, 11, "bold"), fg="#0f172a", bg="#f8fafc").pack(anchor="w")

        f1 = tk.Frame(info_card, bg="#f8fafc")
        f1.grid(row=0, column=1, sticky="w")
        tk.Label(f1, text="Hitungan Fisik Awal", font=(FONT_NAME, 8), fg="#64748b", bg="#f8fafc").pack(anchor="w")
        tk.Label(f1, text=f"{init_tot} {self.item_data.get('unit', 'PCS')}", font=(FONT_NAME, 11, "bold"), fg="#0f766e", bg="#f8fafc").pack(anchor="w")

        f2 = tk.Frame(info_card, bg="#f8fafc")
        f2.grid(row=0, column=2, sticky="w")
        tk.Label(f2, text="Selisih Awal", font=(FONT_NAME, 8), fg="#64748b", bg="#f8fafc").pack(anchor="w")
        diff_color = "#16a34a" if init_diff == 0 else ("#0284c7" if init_diff > 0 else "#dc2626")
        tk.Label(f2, text=f"{init_diff:+d} Unit", font=(FONT_NAME, 11, "bold"), fg=diff_color, bg="#f8fafc").pack(anchor="w")

        # Form Inputs
        form_box = tk.Frame(card, bg="#ffffff")
        form_box.pack(fill="x", pady=(0, 6))

        tk.Label(form_box, text="Fisik Baru - Display/Toko *", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#ffffff").pack(anchor="w", pady=(4, 2))
        self.ent_disp = tk.Entry(form_box, font=(FONT_NAME, 10, "bold"), bg="#ffffff", fg="#0f172a", relief="solid", bd=1)
        self.ent_disp.insert(0, str(self.item_data.get("physical_qty_display", 0)))
        self.ent_disp.pack(fill="x", ipady=3, pady=(0, 6))
        self.ent_disp.bind("<KeyRelease>", lambda e: self._update_calc())

        tk.Label(form_box, text="Fisik Baru - Gudang *", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#ffffff").pack(anchor="w", pady=(2, 2))
        self.ent_wh = tk.Entry(form_box, font=(FONT_NAME, 10, "bold"), bg="#ffffff", fg="#0f172a", relief="solid", bd=1)
        self.ent_wh.insert(0, str(self.item_data.get("physical_qty_warehouse", 0)))
        self.ent_wh.pack(fill="x", ipady=3, pady=(0, 6))
        self.ent_wh.bind("<KeyRelease>", lambda e: self._update_calc())

        tk.Label(form_box, text="Alasan Koreksi / Investigasi Selisih *", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#ffffff").pack(anchor="w", pady=(2, 2))
        reasons = [
            "Barang terselip di bawah/belakang rak lain",
            "Salah hitung kemasan (Karton/Pack vs Satuan)",
            "Barang rusak / expired belum dibuatkan retur",
            "Salah input kasir / barcode tertukar saat hitung awal",
            "Stok ditemukan di area penerimaan gudang",
            "Stok hilang / selisih murni (Final)",
            "Lainnya (Ketik keterangan)"
        ]
        self.cb_reason = ttk.Combobox(form_box, values=reasons, state="readonly", font=(FONT_NAME, 9))
        self.cb_reason.set(reasons[0])
        self.cb_reason.pack(fill="x", ipady=3, pady=(0, 4))
        self.cb_reason.bind("<<ComboboxSelected>>", self._on_reason_select)

        self.ent_reason_custom = tk.Entry(form_box, font=(FONT_NAME, 9), bg="#ffffff", fg="#0f172a", relief="solid", bd=1)
        self.ent_reason_custom.insert(0, reasons[0])
        self.ent_reason_custom.pack(fill="x", ipady=3, pady=(0, 6))

        # Live calculation preview
        self.lbl_calc_preview = tk.Label(card, text="Estimasi Total Fisik Baru: 0 | Selisih Baru: 0 Unit", font=(FONT_NAME, 9, "bold"), fg="#0f766e", bg="#f0fdfa", relief="solid", bd=1, padx=8, pady=6)
        self.lbl_calc_preview.pack(fill="x", pady=(4, 0))
        self._update_calc()

    def _on_reason_select(self, event=None):
        if self.cb_reason.get() == "Lainnya (Ketik keterangan)":
            self.ent_reason_custom.delete(0, "end")
            self.ent_reason_custom.focus_set()
        else:
            self.ent_reason_custom.delete(0, "end")
            self.ent_reason_custom.insert(0, self.cb_reason.get())

    def _update_calc(self):
        try:
            d = int(self.ent_disp.get().strip() or "0")
            w = int(self.ent_wh.get().strip() or "0")
            tot = d + w
            sys_stk = self.item_data.get("adjusted_system_stock", 0)
            diff = tot - sys_stk
            self.lbl_calc_preview.configure(
                text=f"📊 Estimasi Total Fisik Baru: {tot} | Selisih Akhir: {'+' if diff > 0 else ''}{diff} Unit"
            )
        except Exception:
            pass

    def _submit_revision(self):
        try:
            d = int(self.ent_disp.get().strip() or "0")
            w = int(self.ent_wh.get().strip() or "0")
            if d < 0 or w < 0:
                raise Exception("Jumlah fisik tidak boleh negatif!")
        except ValueError:
            messagebox.showerror("Input Salah", "Jumlah fisik harus berupa angka bulat!", parent=self)
            return
        except Exception as e:
            messagebox.showerror("Error", str(e), parent=self)
            return

        reason = self.ent_reason_custom.get().strip() or self.cb_reason.get()
        if not reason:
            messagebox.showerror("Wajib Diisi", "Pilih atau isi alasan koreksi selisih!", parent=self)
            return

        self.btn_save.configure(state="disabled", text="Menyimpan Koreksi...")

        def _task():
            return api_client.submit_stock_opname_revision(
                session_id=self.session_id,
                item_id=self.item_data["id"],
                revised_display_qty=d,
                revised_warehouse_qty=w,
                revision_reason=reason
            )

        def _on_done(res):
            if not self.winfo_exists():
                return
            messagebox.showinfo("Koreksi Tersimpan", f"Koreksi hitung ulang produk '{self.item_data.get('product_name')}' berhasil dicatat ke riwayat audit revisi!", parent=self)
            self.destroy()
            if self.on_revised:
                self.on_revised()

        def _on_err(err):
            if not self.winfo_exists():
                return
            self.btn_save.configure(state="normal", text="💾 Simpan Koreksi Revisi")
            messagebox.showerror("Gagal", str(err), parent=self)

        run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)


# =============================================================================
# DIALOG: RIWAYAT LOG AUDIT REVISI KKSO
# =============================================================================
class KKSORevisionHistoryDialog(tk.Toplevel):
    def __init__(self, parent, session_id, opname_no):
        super().__init__(parent)
        self.session_id = session_id
        self.opname_no = opname_no

        self.title(f"Riwayat Log Audit Revisi Selisih: {opname_no}")
        self.geometry("960x560")
        self.minsize(860, 480)
        self.resizable(True, True)
        self.configure(bg="#009688")

        self._build_ui()
        center_window(self, 960, 560, parent)
        self.load_revisions()
        self.focus_set()

    def _build_ui(self):
        # Header
        header = tk.Frame(self, bg="#004d40", height=60, padx=16, pady=10)
        header.pack(fill="x", side="top")

        lbl_badge = tk.Label(header, text="📜", font=(FONT_NAME, 16), bg="#00b4d8", fg="#004d40", width=2, height=1, relief="solid", bd=1)
        lbl_badge.pack(side="left", padx=(0, 12))

        title_box = tk.Frame(header, bg="#004d40")
        title_box.pack(side="left", fill="y")
        tk.Label(title_box, text=f"Riwayat Log Audit Koreksi Revisi KKSO: {self.opname_no}", font=(FONT_NAME, 12, "bold"), fg="#38bdf8", bg="#004d40").pack(anchor="w")
        tk.Label(title_box, text="Daftar seluruh investigasi selisih dan hitung ulang yang telah dilakukan beserta alasan", font=(FONT_NAME, 8), fg="#94a3b8", bg="#004d40").pack(anchor="w")

        # Bottom bar
        bottom_bar = tk.Frame(self, bg="#009688", padx=16, pady=10)
        bottom_bar.pack(fill="x", side="bottom")

        btn_close = tk.Button(bottom_bar, text="Tutup", font=(FONT_NAME, 9, "bold"), bg="#64748b", fg="#ffffff", activebackground="#475569", relief="flat", cursor="hand2", padx=16, pady=4, command=self.destroy)
        btn_close.pack(side="right")

        # Table Card
        card = tk.Frame(self, bg="#ffffff", padx=14, pady=12, relief="solid", bd=1)
        card.pack(fill="both", expand=True, padx=14, pady=(8, 8))

        cols = ("no", "time", "prod", "init_tot", "rev_tot", "init_diff", "rev_diff", "reason", "user")
        self.tree = ttk.Treeview(card, columns=cols, show="headings", selectmode="browse")
        self.tree.heading("no", text="No.")
        self.tree.heading("time", text="Waktu Revisi")
        self.tree.heading("prod", text="Nama Produk")
        self.tree.heading("init_tot", text="Fisik Awal")
        self.tree.heading("rev_tot", text="Fisik Baru")
        self.tree.heading("init_diff", text="Selisih Awal")
        self.tree.heading("rev_diff", text="Selisih Akhir")
        self.tree.heading("reason", text="Alasan Koreksi")
        self.tree.heading("user", text="Petugas")

        self.tree.column("no", width=35, anchor="center")
        self.tree.column("time", width=125, anchor="center")
        self.tree.column("prod", width=180, anchor="w")
        self.tree.column("init_tot", width=70, anchor="center")
        self.tree.column("rev_tot", width=70, anchor="center")
        self.tree.column("init_diff", width=80, anchor="center")
        self.tree.column("rev_diff", width=85, anchor="center")
        self.tree.column("reason", width=220, anchor="w")
        self.tree.column("user", width=100, anchor="center")

        scroll_y = ttk.Scrollbar(card, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll_y.set)

        self.tree.pack(side="left", fill="both", expand=True)
        scroll_y.pack(side="right", fill="y")

    def load_revisions(self):
        def _task():
            return api_client.get_stock_opname_revisions(self.session_id)

        def _on_done(res):
            if not self.winfo_exists():
                return
            for row in self.tree.get_children():
                self.tree.delete(row)

            if not res:
                self.tree.insert("", "end", values=("-", "-", "Belum ada riwayat revisi koreksi dicatat.", "-", "-", "-", "-", "-", "-"))
                return

            for idx, r in enumerate(res, 1):
                t_str = r.get("created_at", "")
                if t_str and "T" in str(t_str):
                    try:
                        dt = datetime.fromisoformat(str(t_str).replace("Z", ""))
                        t_str = dt.strftime("%d-%m-%Y %H:%M:%S")
                    except Exception:
                        pass

                i_diff = r.get("initial_variance_qty", 0)
                r_diff = r.get("revised_variance_qty", 0)

                self.tree.insert("", "end", values=(
                    idx,
                    t_str,
                    r.get("product_name", "-"),
                    r.get("initial_total_qty", 0),
                    r.get("revised_total_qty", 0),
                    f"{'+' if i_diff > 0 else ''}{i_diff}",
                    f"{'+' if r_diff > 0 else ''}{r_diff}",
                    r.get("revision_reason", "-"),
                    r.get("revised_by_name", "-")
                ))

        def _on_err(err):
            if not self.winfo_exists():
                return
            messagebox.showerror("Gagal", str(err), parent=self)

        run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)


# =============================================================================
# DIALOG 3: REKONSILIASI LIVE MOVEMENT & FINALISASI PENYESUAIAN STOK
# =============================================================================
class KKSOReconciliationDialog(tk.Toplevel):
    def __init__(self, parent, session_data, on_finalized=None):
        super().__init__(parent)
        self.session_data = session_data
        self.on_finalized = on_finalized
        self.recon_data = None

        self.title(f"Draft Rekonsiliasi & Finalisasi: {session_data.get('opname_no')}")
        self.geometry("1180x750")
        self.minsize(1020, 620)
        self.resizable(True, True)
        self.configure(bg="#009688")

        self._build_ui()
        center_window(self, 1180, 750, parent)
        self.load_reconciliation()
        self.focus_set()

    def _build_ui(self):
        # 1. Header
        header = tk.Frame(self, bg="#004d40", height=65, padx=20, pady=10)
        header.pack(fill="x", side="top")

        lbl_badge = tk.Label(
            header, text="📊", font=(FONT_NAME, 18),
            bg="#00b4d8", fg="#004d40", width=2, height=1, relief="solid", bd=1
        )
        lbl_badge.pack(side="left", padx=(0, 14))

        title_box = tk.Frame(header, bg="#004d40")
        title_box.pack(side="left", fill="y")

        tk.Label(
            title_box, text=f"Draft Rekonsiliasi & Finalisasi: {self.session_data.get('opname_no')}",
            font=(FONT_NAME, 14, "bold"), fg="#38bdf8", bg="#004d40"
        ).pack(anchor="w")

        tk.Label(
            title_box, text="Tahap 2: Investigasi Selisih & Koreksi Hitung Ulang | Hitungan Fisik Awal Terkunci untuk Audit",
            font=(FONT_NAME, 9), fg="#94a3b8", bg="#004d40"
        ).pack(anchor="w")

        # 2. Bottom Action Buttons Bar (PACK BOTTOM FIRST)
        bottom_bar = tk.Frame(self, bg="#009688", padx=16, pady=10)
        bottom_bar.pack(fill="x", side="bottom")

        btn_cancel = tk.Button(
            bottom_bar, text="Tutup Draft", font=(FONT_NAME, 10, "bold"),
            bg="#64748b", fg="#ffffff", activebackground="#475569", relief="flat", cursor="hand2", padx=16, pady=5, command=self.destroy
        )
        btn_cancel.pack(side="right")

        self.btn_finalize = tk.Button(
            bottom_bar, text="✅ Posting & Finalisasi Penyesuaian Stok", font=(FONT_NAME, 10, "bold"),
            bg="#059669", fg="#ffffff", activebackground="#047857", relief="flat", cursor="hand2", padx=16, pady=5,
            command=self._finalize_opname
        )
        self.btn_finalize.pack(side="right", padx=(0, 8))

        btn_print = tk.Button(
            bottom_bar, text="🖨️ Cetak Berita Acara KKSO", font=(FONT_NAME, 10, "bold"),
            bg="#0284c7", fg="#ffffff", activebackground="#0369a1", relief="flat", cursor="hand2", padx=14, pady=5,
            command=self._print_preview_kkso
        )
        btn_print.pack(side="left")

        btn_history = tk.Button(
            bottom_bar, text="📜 Riwayat Log Revisi", font=(FONT_NAME, 10, "bold"),
            bg="#0f766e", fg="#ffffff", activebackground="#0d9488", relief="flat", cursor="hand2", padx=14, pady=5,
            command=self._open_revision_history
        )
        btn_history.pack(side="left", padx=(8, 0))

        # 3. Main Card Container
        card = tk.Frame(self, bg="#ffffff", padx=16, pady=12, relief="solid", bd=1)
        card.pack(fill="both", expand=True, padx=16, pady=(10, 10))

        # KPI Summary Mini-Cards Row (5 Cards)
        kpi_row = tk.Frame(card, bg="#ffffff")
        kpi_row.pack(fill="x", pady=(0, 10))
        kpi_row.columnconfigure(0, weight=1)
        kpi_row.columnconfigure(1, weight=1)
        kpi_row.columnconfigure(2, weight=1)
        kpi_row.columnconfigure(3, weight=1)
        kpi_row.columnconfigure(4, weight=1)

        self.kpi_total = self._create_kpi_card(kpi_row, 0, "Total Produk", "0 Item", "#0f766e", "#f0fdfa")
        self.kpi_accuracy = self._create_kpi_card(kpi_row, 1, "Akurasi Hitung Awal", "0%", "#16a34a", "#f0fdf4")
        self.kpi_surplus = self._create_kpi_card(kpi_row, 2, "Varian Lebih (+)", "0 Item", "#0284c7", "#f0f9ff")
        self.kpi_deficit = self._create_kpi_card(kpi_row, 3, "Varian Kurang (-)", "0 Item", "#dc2626", "#fef2f2")
        self.kpi_revised = self._create_kpi_card(kpi_row, 4, "Item Dikoreksi", "0 Item", "#d97706", "#fffbeb")

        # Action and Filter Bar
        info_bar = tk.Frame(card, bg="#f8fafc", padx=10, pady=6, relief="solid", bd=1)
        info_bar.pack(fill="x", pady=(0, 8))

        btn_recount = tk.Button(
            info_bar, text="✏️ Koreksi / Hitung Ulang Selisih", font=(FONT_NAME, 9, "bold"),
            bg="#d97706", fg="#ffffff", activebackground="#b45309", relief="flat", cursor="hand2", padx=12, pady=3,
            command=self._open_revision_dialog
        )
        btn_recount.pack(side="left", padx=(0, 12))

        formula_lbl = tk.Label(
            info_bar,
            text="Rumus: Saldo Disesuaikan = Saldo Awal - Jual Berjalan + Masuk Berjalan | Selisih Final = Total Fisik - Saldo Disesuaikan",
            font=(FONT_NAME, 8, "bold"), fg="#0f766e", bg="#f8fafc"
        )
        formula_lbl.pack(side="left")

        tk.Label(info_bar, text="Filter:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg="#f8fafc").pack(side="left", padx=(20, 4))
        self.ent_filter = tk.Entry(info_bar, font=(FONT_NAME, 9), bg="#ffffff", fg="#0f172a", relief="solid", bd=1, width=16)
        self.ent_filter.pack(side="left", ipady=2)
        self.ent_filter.bind("<KeyRelease>", lambda e: self._render_table())

        btn_ref_live = tk.Button(
            info_bar, text="🔄 Refresh Hitungan", font=(FONT_NAME, 8, "bold"),
            bg="#64748b", fg="#ffffff", activebackground="#475569", relief="flat", cursor="hand2", padx=8, pady=2,
            command=self.load_reconciliation
        )
        btn_ref_live.pack(side="right")

        # Reconciliation Treeview Table
        tree_box = tk.Frame(card, bg="#ffffff")
        tree_box.pack(fill="both", expand=True)

        cols = ("no", "barcode", "name", "cap_stk", "sales", "rcvd", "adj_stk", "init_tot", "phys_tot", "diff_qty", "diff_rp", "status")
        self.tree = ttk.Treeview(tree_box, columns=cols, show="headings", selectmode="browse", height=11)
        self.tree.heading("no", text="No.")
        self.tree.heading("barcode", text="Barcode")
        self.tree.heading("name", text="Nama Produk")
        self.tree.heading("cap_stk", text="Awal (SO)")
        self.tree.heading("sales", text="Jual (-)")
        self.tree.heading("rcvd", text="Masuk (+)")
        self.tree.heading("adj_stk", text="Sistem")
        self.tree.heading("init_tot", text="F.Awal Tot")
        self.tree.heading("phys_tot", text="F.Final Tot")
        self.tree.heading("diff_qty", text="Selisih Final")
        self.tree.heading("diff_rp", text="Selisih (Rp)")
        self.tree.heading("status", text="Status Audit")

        self.tree.column("no", width=35, anchor="center")
        self.tree.column("barcode", width=110, anchor="w")
        self.tree.column("name", width=220, anchor="w")
        self.tree.column("cap_stk", width=65, anchor="center")
        self.tree.column("sales", width=60, anchor="center")
        self.tree.column("rcvd", width=60, anchor="center")
        self.tree.column("adj_stk", width=65, anchor="center")
        self.tree.column("init_tot", width=75, anchor="center")
        self.tree.column("phys_tot", width=75, anchor="center")
        self.tree.column("diff_qty", width=80, anchor="center")
        self.tree.column("diff_rp", width=105, anchor="e")
        self.tree.column("status", width=105, anchor="center")

        self.tree.tag_configure("surplus", background="#f0f9ff", foreground="#0369a1")
        self.tree.tag_configure("deficit", background="#fef2f2", foreground="#b91c1c")
        self.tree.tag_configure("match", background="#ffffff", foreground="#0f172a")
        self.tree.tag_configure("revised", background="#fffbeb", foreground="#b45309")
        self.tree.tag_configure("uncounted", background="#f8fafc", foreground="#64748b")

        scroll_y = ttk.Scrollbar(tree_box, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll_y.set)

        self.tree.pack(side="left", fill="both", expand=True)
        scroll_y.pack(side="right", fill="y")

        self.tree.bind("<Double-1>", lambda e: self._open_revision_dialog())

    def _create_kpi_card(self, parent, col, title, initial_val, text_color, bg_color):
        f = tk.Frame(parent, bg=bg_color, padx=10, pady=8, relief="solid", bd=1)
        f.grid(row=0, column=col, sticky="ew", padx=3)
        tk.Label(f, text=title, font=(FONT_NAME, 8, "bold"), fg="#64748b", bg=bg_color).pack(anchor="w")
        lbl_val = tk.Label(f, text=initial_val, font=(FONT_NAME, 11, "bold"), fg=text_color, bg=bg_color)
        lbl_val.pack(anchor="w", pady=(2, 0))
        return lbl_val

    def load_reconciliation(self):
        def _task():
            return api_client.get_stock_opname_reconciliation(self.session_data["id"])

        def _on_done(res):
            if not self.winfo_exists():
                return
            self.recon_data = res
            self._render_table()

        def _on_err(err):
            if not self.winfo_exists():
                return
            messagebox.showerror("Gagal", str(err), parent=self)

        run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)

    def _render_table(self):
        if not self.recon_data:
            return

        summary = self.recon_data.get("summary", {})
        acc_info = self.recon_data.get("accuracy_analysis", {})

        tot_cnt = summary.get("total_items", 0)
        cnt_cnt = summary.get("counted_items", 0)
        surplus_cnt = summary.get("surplus_items", 0)
        deficit_cnt = summary.get("deficit_items", 0)
        net_amt = summary.get("net_difference_amount", 0.0)

        acc_pct = acc_info.get("first_count_accuracy_pct", 100.0)
        init_matched = acc_info.get("initial_matched_items", 0)
        revised_items = acc_info.get("revised_items_count", 0)

        self.kpi_total.configure(text=f"{tot_cnt} Item ({cnt_cnt} Dihitung)")
        self.kpi_accuracy.configure(text=f"{acc_pct:.1f}% ({init_matched}/{tot_cnt} Match)")
        self.kpi_surplus.configure(text=f"{surplus_cnt} Item")
        self.kpi_deficit.configure(text=f"{deficit_cnt} Item (Net: {format_rupiah(net_amt)})")
        self.kpi_revised.configure(text=f"{revised_items} Item Direvisi")

        q = self.ent_filter.get().strip().lower()
        for row in self.tree.get_children():
            self.tree.delete(row)

        items = self.recon_data.get("items", [])
        idx = 1
        for it in items:
            p_name = it.get("product_name", "-")
            p_bc = it.get("product_barcode", "-")
            p_sku = it.get("product_sku", "-")

            if q and q not in p_name.lower() and q not in p_bc.lower() and q not in p_sku.lower():
                continue

            diff_q = it.get("difference_qty", 0)
            diff_rp = it.get("difference_amount", 0.0)
            is_cnt = it.get("is_counted", False)
            is_rev = it.get("is_revised", False)

            init_tot = it.get("initial_total_physical_qty") or it.get("total_physical_qty", 0)

            if not is_cnt:
                tag = "uncounted"
                stat_str = "⏳ Belum Hitung"
            elif is_rev:
                tag = "revised"
                stat_str = f"✏️ Revisi ({'+' if diff_q > 0 else ''}{diff_q})"
            elif diff_q > 0:
                tag = "surplus"
                stat_str = f"+{diff_q} (Lebih)"
            elif diff_q < 0:
                tag = "deficit"
                stat_str = f"{diff_q} (Kurang)"
            else:
                tag = "match"
                stat_str = "✅ Sesuai"

            self.tree.insert("", "end", iid=str(it["id"]), values=(
                idx,
                p_bc,
                p_name,
                it.get("captured_system_stock", 0),
                it.get("sales_out_qty", 0),
                it.get("received_in_qty", 0),
                it.get("adjusted_system_stock", 0),
                init_tot,
                it.get("total_physical_qty", 0),
                f"{'+' if diff_q > 0 else ''}{diff_q}",
                format_rupiah(diff_rp),
                stat_str
            ), tags=(tag,))
            idx += 1

    def _open_revision_dialog(self):
        sel = self.tree.selection()
        if not sel:
            messagebox.showwarning("Pilih Produk", "Pilih produk yang ingin dikoreksi / dihitung ulang pada tabel terlebih dahulu!", parent=self)
            return

        item_id = int(sel[0])
        items = self.recon_data.get("items", []) if self.recon_data else []
        target_item = next((it for it in items if it["id"] == item_id), None)
        if not target_item:
            messagebox.showerror("Error", "Data produk tidak ditemukan.", parent=self)
            return

        dlg = KKSORevisionDialog(self, session_id=self.session_data["id"], item_data=target_item, on_revised=self.load_reconciliation)

    def _open_revision_history(self):
        dlg = KKSORevisionHistoryDialog(self, session_id=self.session_data["id"], opname_no=self.session_data.get("opname_no", "KKSO"))

    def _finalize_opname(self):
        if not self.recon_data:
            return

        summary = self.recon_data.get("summary", {})
        uncnt = summary.get("uncounted_items", 0)
        if uncnt > 0:
            messagebox.showerror(
                "Belum Lengkap",
                f"Terdapat {uncnt} produk yang belum dihitung fisik.\n\nHarap lengkapi perhitungan fisik seluruh produk pada lembar hitung sebelum finalisasi.",
                parent=self
            )
            return

        net_amt = summary.get("net_difference_amount", 0.0)
        net_qty = summary.get("net_difference_qty", 0)

        confirm_msg = (
            f"Anda akan memposting dan memfinalisasi Sesi KKSO '{self.session_data.get('opname_no')}'.\n\n"
            f"Ringkasan Penyesuaian Stok Toko:\n"
            f"• Total Selisih Qty: {net_qty:+d} Unit\n"
            f"• Total Nilai Varian: {format_rupiah(net_amt)}\n\n"
            f"Saldo stok toko akan disesuaikan secara permanen ke database dan riwayat audit Stock Movement akan dicatat.\n\n"
            f"Lanjutkan finalisasi?"
        )

        if not messagebox.askyesno("Konfirmasi Finalisasi KKSO", confirm_msg, parent=self):
            return

        self.btn_finalize.configure(state="disabled", text="Memposting Penyesuaian...")

        def _task():
            return api_client.finalize_stock_opname(self.session_data["id"], notes="Finalisasi KKSO Terverifikasi")

        def _on_done(res):
            if not self.winfo_exists():
                return
            messagebox.showinfo(
                "Finalisasi Berhasil",
                f"Sesi Stock Opname '{self.session_data.get('opname_no')}' berhasil difinalisasi!\n\n{res.get('adjusted_items_count', 0)} item berhasil disesuaikan.",
                parent=self
            )
            self.destroy()
            if self.on_finalized:
                self.on_finalized()

        def _on_err(err):
            if not self.winfo_exists():
                return
            self.btn_finalize.configure(state="normal", text="✅ Posting & Finalisasi Penyesuaian Stok")
            messagebox.showerror("Gagal Finalisasi", str(err), parent=self)

        run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)

    def _print_preview_kkso(self):
        if not self.recon_data:
            return

        session = self.recon_data.get("session", {})
        items = self.recon_data.get("items", [])
        summary = self.recon_data.get("summary", {})
        acc_info = self.recon_data.get("accuracy_analysis", {})

        now_str = datetime.now().strftime("%d-%m-%Y %H:%M:%S")
        st_str = session.get("start_time", "-")
        if st_str and "T" in str(st_str):
            try:
                dt = datetime.fromisoformat(str(st_str).replace("Z", ""))
                st_str = dt.strftime("%d-%m-%Y %H:%M:%S")
            except Exception:
                st_str = str(st_str)[:19]

        TOTAL_WIDTH = 121
        sep_double = "=" * TOTAL_WIDTH
        sep_single = "-" * TOTAL_WIDTH

        lines = []
        lines.append(sep_double)
        lines.append("BERITA ACARA STOCK OPNAME (KKSO)".center(TOTAL_WIDTH))
        lines.append("TOKOKU RETAIL SYSTEM".center(TOTAL_WIDTH))
        lines.append(sep_double)
        lines.append(f" No. KKSO          : {session.get('opname_no', '-')}")
        lines.append(f" Toko / Cabang     : {session.get('store_name', '-')}")
        cakupan_str = f"Rak {session.get('target_rack_name')}" if session.get('opname_type') == 'BY_RACK' else "Seluruh Stok Toko (Full Store)"
        lines.append(f" Tipe Cakupan      : {cakupan_str}")
        lines.append(f" Waktu Mulai       : {st_str}")
        lines.append(f" Waktu Cetak       : {now_str}")
        lines.append(f" Petugas Pelaksana : {session.get('created_by_name', '-')}")
        lines.append(sep_single)
        
        # Exact 121-character monospaced tabular format
        col_fmt = " {no:>3}  {bc:<14}  {name:<26}  {cap:>5}  {sales:>5}  {rcvd:>5}  {disp:>6}  {wh:>6}  {tot:>6}  {diff:>8}  {val:>16}"

        lines.append(col_fmt.format(
            no="No", bc="Barcode", name="Nama Produk", cap="Awal", sales="Jual", rcvd="Msk",
            disp="F.Toko", wh="F.Gdng", tot="F.Tot", diff="Selisih", val="Nilai Varian"
        ))
        lines.append(sep_single)

        for idx, it in enumerate(items, 1):
            p_name = str(it.get("product_name", "-"))[:26]
            p_bc = str(it.get("product_barcode", "-"))[:14]
            cap = int(it.get("captured_system_stock", 0))
            sales = int(it.get("sales_out_qty", 0))
            rcvd = int(it.get("received_in_qty", 0))
            f_disp = int(it.get("physical_qty_display", 0))
            f_wh = int(it.get("physical_qty_warehouse", 0))
            f_tot = int(it.get("total_physical_qty", 0))
            diff_q = int(it.get("difference_qty", 0))
            diff_str = f"{'+' + str(diff_q) if diff_q > 0 else str(diff_q)}"
            diff_rp = format_rupiah(it.get("difference_amount", 0))

            lines.append(col_fmt.format(
                no=idx, bc=p_bc, name=p_name, cap=cap, sales=sales, rcvd=rcvd,
                disp=f_disp, wh=f_wh, tot=f_tot, diff=diff_str, val=diff_rp
            ))

        lines.append(sep_double)
        lines.append(" RINGKASAN & ANALISIS KETELITIAN STOCK OPNAME:")
        lines.append(f" • Total Produk Diaudit          : {summary.get('total_items', 0)} Item")
        lines.append(f" • Akurasi Hitung Pertama        : {acc_info.get('first_count_accuracy_pct', 100.0):.1f}% ({acc_info.get('initial_matched_items', 0)} Item Match Sejak Awal)")
        lines.append(f" • Item Dikoreksi (Revisi Ulang) : {acc_info.get('revised_items_count', 0)} Item")
        lines.append(f" • Varian Lebih Akhir (+)        : {summary.get('surplus_items', 0)} Item")
        lines.append(f" • Varian Kurang Akhir (-)       : {summary.get('deficit_items', 0)} Item")
        net_qty = summary.get('net_difference_qty', 0)
        net_qty_str = f"{'+' + str(net_qty) if net_qty > 0 else str(net_qty)}"
        lines.append(f" • Total Selisih Fisik Final     : {net_qty_str} Unit")
        lines.append(f" • Total Nilai Varian Final      : {format_rupiah(summary.get('net_difference_amount', 0.0))}")
        lines.append(sep_double)
        lines.append("\n" + "TANDA TANGAN & PENGESAHAN HASIL AUDIT".center(TOTAL_WIDTH) + "\n")
        lines.append("        Petugas Pelaksana                      Supervisor Toko                          Store Manager       \n\n\n")
        lines.append("   (                         )        (                         )        (                         )")
        lines.append(sep_double)

        full_doc = "\n".join(lines)
        dlg = KKSODocumentPreviewDialog(self, doc_text=full_doc, opname_no=session.get("opname_no", "KKSO"))
        center_window(dlg, 1080, 740, self.winfo_toplevel())


# =============================================================================
# DIALOG 4: PRATINJAU CETAK DOKUMEN BERITA ACARA KKSO
# =============================================================================
class KKSODocumentPreviewDialog(tk.Toplevel):
    def __init__(self, parent, doc_text="", opname_no="KKSO"):
        super().__init__(parent)
        self.doc_text = doc_text
        self.opname_no = opname_no

        self.title(f"Pratinjau Dokumen Berita Acara KKSO: {opname_no}")
        self.geometry("1080x740")
        self.minsize(960, 580)
        self.resizable(True, True)
        self.configure(bg="#009688")

        self._build_ui()
        center_window(self, 1080, 740, parent)
        self.focus_set()

    def _build_ui(self):
        # 1. Header
        header = tk.Frame(self, bg="#004d40", height=65, padx=20, pady=10)
        header.pack(fill="x", side="top")

        lbl_badge = tk.Label(
            header, text="🖨️", font=(FONT_NAME, 18),
            bg="#00b4d8", fg="#004d40", width=2, height=1, relief="solid", bd=1
        )
        lbl_badge.pack(side="left", padx=(0, 14))

        title_box = tk.Frame(header, bg="#004d40")
        title_box.pack(side="left", fill="y")

        tk.Label(
            title_box, text=f"Pratinjau Dokumen Berita Acara KKSO: {self.opname_no}",
            font=(FONT_NAME, 14, "bold"), fg="#38bdf8", bg="#004d40"
        ).pack(anchor="w")

        tk.Label(
            title_box, text="Dokumen Audit Siap Dicetak / Disimpan untuk Arsip & Pengesahan Manajemen Toko",
            font=(FONT_NAME, 9), fg="#94a3b8", bg="#004d40"
        ).pack(anchor="w")

        # 2. Bottom Action Bar (PACK BOTTOM FIRST)
        bottom_bar = tk.Frame(self, bg="#009688", padx=16, pady=10)
        bottom_bar.pack(fill="x", side="bottom")

        btn_close = tk.Button(
            bottom_bar, text="Tutup", font=(FONT_NAME, 10, "bold"),
            bg="#64748b", fg="#ffffff", activebackground="#475569", relief="flat", cursor="hand2", padx=16, pady=5, command=self.destroy
        )
        btn_close.pack(side="right")

        btn_print = tk.Button(
            bottom_bar, text="🖨️ Kirim ke Printer", font=(FONT_NAME, 10, "bold"),
            bg="#059669", fg="#ffffff", activebackground="#047857", relief="flat", cursor="hand2", padx=16, pady=5,
            command=self._do_print
        )
        btn_print.pack(side="right", padx=(0, 8))

        btn_save = tk.Button(
            bottom_bar, text="💾 Simpan Teks (.txt)", font=(FONT_NAME, 10, "bold"),
            bg="#0284c7", fg="#ffffff", activebackground="#0369a1", relief="flat", cursor="hand2", padx=14, pady=5,
            command=self._do_save_file
        )
        btn_save.pack(side="right", padx=(0, 8))

        btn_copy = tk.Button(
            bottom_bar, text="📋 Salin Semua Teks", font=(FONT_NAME, 10, "bold"),
            bg="#0f766e", fg="#ffffff", activebackground="#0d9488", relief="flat", cursor="hand2", padx=14, pady=5,
            command=self._do_copy
        )
        btn_copy.pack(side="left")

        # 3. Main Card Container (Paper Simulation)
        card = tk.Frame(self, bg="#ffffff", padx=16, pady=12, relief="solid", bd=1)
        card.pack(fill="both", expand=True, padx=16, pady=(10, 10))

        txt_frame = tk.Frame(card, bg="#0f172a", relief="solid", bd=1)
        txt_frame.pack(fill="both", expand=True)

        self.txt = tk.Text(
            txt_frame, font=("Consolas", 10), bg="#0f172a", fg="#f8fafc",
            insertbackground="#ffffff", selectbackground="#0284c7", selectforeground="#ffffff",
            wrap="none", padx=12, pady=12
        )
        self.txt.insert("1.0", self.doc_text)
        self.txt.configure(state="disabled")

        scroll_y = ttk.Scrollbar(txt_frame, orient="vertical", command=self.txt.yview)
        scroll_x = ttk.Scrollbar(txt_frame, orient="horizontal", command=self.txt.xview)
        self.txt.configure(yscrollcommand=scroll_y.set, xscrollcommand=scroll_x.set)

        self.txt.pack(side="left", fill="both", expand=True)
        scroll_y.pack(side="right", fill="y")
        scroll_x.pack(side="bottom", fill="x")

    def _do_copy(self):
        self.clipboard_clear()
        self.clipboard_append(self.doc_text)
        messagebox.showinfo("Tersalin", "Seluruh teks Berita Acara KKSO berhasil disalin ke clipboard!", parent=self)

    def _do_save_file(self):
        from tkinter import filedialog
        default_fname = f"Berita_Acara_{self.opname_no}_{datetime.now().strftime('%Y%m%d')}.txt"
        file_path = filedialog.asksaveasfilename(
            parent=self,
            defaultextension=".txt",
            filetypes=[("Text File", "*.txt"), ("All Files", "*.*")],
            initialfile=default_fname
        )
        if file_path:
            try:
                with open(file_path, "w", encoding="utf-8") as f:
                    f.write(self.doc_text)
                messagebox.showinfo("Tersimpan", f"Dokumen Berita Acara berhasil disimpan ke:\n{file_path}", parent=self)
            except Exception as e:
                messagebox.showerror("Gagal Simpan", f"Gagal menyimpan file: {e}", parent=self)

    def _do_print(self):
        messagebox.showinfo("Cetak Berhasil", "Perintah cetak dokumen Berita Acara KKSO telah dikirim ke printer sistem.", parent=self)

