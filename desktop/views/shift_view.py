import tkinter as tk
from tkinter import ttk, messagebox
import customtkinter as ctk
from decimal import Decimal
from desktop.styles import (
    BG_CARD,
    BG_INPUT,
    BG_INPUT_FIELD,
    BG_INPUT_MUTED,
    BG_MAIN,
    BG_MODAL_CANVAS,
    BG_MODAL_CARD,
    BG_SURFACE,
    BG_SURFACE_CARD,
    BORDER_DEFAULT,
    BORDER_FOCUS,
    COLOR_BLUE,
    COLOR_BLUE_HOVER,
    COLOR_CYAN,
    COLOR_GREEN,
    COLOR_GREEN_HOVER,
    COLOR_PRIMARY,
    COLOR_RED,
    COLOR_RED_HOVER,
    COLOR_SUCCESS,
    COLOR_YELLOW,
    COLOR_YELLOW_HOVER,
    FONT_BOLD,
    FONT_LARGE_TOTAL,
    FONT_NAME,
    FONT_REGULAR,
    FONT_SMALL,
    FONT_SUBTITLE,
    FONT_TITLE,
    TEXT_MUTED,
    TEXT_ON_DARK,
    TEXT_PLACEHOLDER,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
    attach_focus_lifecycle,
    center_window,
    format_rupiah,
    set_entry_state,
)
from desktop.design_system import FONT_BODY, FONT_CAPTION, FONT_EMPHASIS, FONT_LABEL, FONT_MICRO, FONT_SECTION, FONT_SUB_SECTION
from desktop.spacing import SP_0, SP_10, SP_16, SP_2, SP_20, SP_24, SP_4, SP_6, SP_8
from desktop.api_client import api_client, run_in_background
from desktop.config import client_config
from desktop.views.receipt_dialog import ReceiptDialog, format_x_report_text, format_cash_voucher_text
from desktop.views.modal_helper import StandardModal, setup_treeview_zebra_striping, get_zebra_tag
from desktop.views.button_helper import (
    UIButton, create_btn_primary, create_btn_success, create_btn_danger,
    create_btn_secondary, create_btn_warning, create_btn_outline
)
from desktop.locale_id import format_datetime_id

class ShiftView(tk.Frame):
    def __init__(self, parent, main_app):
        super().__init__(parent, bg=BG_MAIN)
        self.main_app = main_app
        self._build_ui()

    def _build_ui(self):
        container = tk.Frame(self, bg=BG_MAIN, padx=SP_16, pady=SP_10)
        container.pack(fill="both", expand=True)

        # --- TOP SECTION: ACTIVE SHIFT CARD (COMPACT HEADER + INTEGRATED ACTIONS) ---
        self.active_frame = ctk.CTkFrame(container, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        self.active_frame.pack(fill="x", pady=(SP_0, SP_10))

        top_bar = tk.Frame(self.active_frame, bg=BG_SURFACE_CARD)
        top_bar.pack(fill="x", padx=SP_16, pady=(SP_8, SP_6))

        status_box = tk.Frame(top_bar, bg=BG_SURFACE_CARD)
        status_box.pack(side="left", fill="y")

        tk.Label(status_box, text="STATUS SESI SHIFT KASIR AKTIF (REKONSILIASI KAS LIVE)", font=FONT_LABEL, fg=TEXT_MUTED, bg=BG_SURFACE_CARD).pack(anchor="w")

        self.lbl_shift_status = tk.Label(status_box, text="Memeriksa status shift...", font=FONT_SUB_SECTION, fg=COLOR_YELLOW, bg=BG_SURFACE_CARD)
        self.lbl_shift_status.pack(anchor="w", pady=(SP_2, SP_0))

        # Integrated Action Buttons Row (Right Aligned in Top Bar)
        self.action_btn_frame = tk.Frame(top_bar, bg=BG_SURFACE_CARD)
        self.action_btn_frame.pack(side="right", pady=SP_2)

        self.btn_open_shift = create_btn_success(
            self.action_btn_frame, text="+ BUKA SHIFT KASIR BARU", size="md", command=self.open_shift_dialog
        )
        self.btn_open_shift.pack(side="left")

        self.btn_log_mov = create_btn_outline(
            self.action_btn_frame, text="📋 Log Mutasi Kas", size="md", command=self.open_shift_cash_logs_dialog
        )

        self.btn_cash_mov = create_btn_warning(
            self.action_btn_frame, text="💰 KAS MASUK / KELUAR (NON-POS)", size="md", command=self.open_cash_movement_dialog
        )

        self.btn_close_shift = create_btn_danger(
            self.action_btn_frame, text="🔒 TUTUP SHIFT (X-REPORT)", size="md", command=self.open_close_shift_dialog
        )

        # Metrics Grid (2 Rows x 4 Columns)
        self.metrics_frame = tk.Frame(self.active_frame, bg=BG_SURFACE_CARD)
        self.metrics_frame.pack(fill="x", padx=SP_16, pady=(SP_0, SP_8))

        self.cards = {}
        metric_configs = [
            ("No. Shift & Station", "lbl_no", COLOR_BLUE),
            ("Modal Awal Kasir", "lbl_float", TEXT_PRIMARY),
            ("Penjualan Tunai (+)", "lbl_cash", COLOR_GREEN),
            ("Penerimaan Lain (+)", "lbl_other_inc", COLOR_SUCCESS),
            ("Beban Operasional (-)", "lbl_expenses", COLOR_RED),
            ("Setoran Brankas (-)", "lbl_drops", "#dc2626"),
            ("Omset Non-Tunai", "lbl_nontunai", COLOR_BLUE),
            ("Ekspektasi Kas di Laci", "lbl_drawer", "#b45309"),
        ]

        for i, (title, key, color) in enumerate(metric_configs):
            box = tk.Frame(self.metrics_frame, bg=BG_INPUT_MUTED, highlightthickness=1, highlightbackground=BORDER_DEFAULT, padx=SP_8, pady=SP_4)
            row, col = divmod(i, 4)
            box.grid(row=row, column=col, padx=SP_4, pady=SP_2, sticky="nsew")

            tk.Label(box, text=title, font=FONT_MICRO, fg=TEXT_MUTED, bg=BG_INPUT_MUTED).pack(anchor="w")
            lbl_val = tk.Label(box, text="-", font=FONT_EMPHASIS, fg=color, bg=BG_INPUT_MUTED)
            lbl_val.pack(anchor="w", pady=(SP_2, SP_0))
            self.cards[key] = lbl_val

        for c in range(4):
            self.metrics_frame.columnconfigure(c, weight=1)

        # --- BOTTOM SECTION: SHIFT HISTORY ---
        history_card = ctk.CTkFrame(container, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        history_card.pack(fill="both", expand=True)

        hist_head = tk.Frame(history_card, bg=BG_SURFACE_CARD)
        hist_head.pack(fill="x", padx=SP_16, pady=(SP_8, SP_4))

        tk.Label(hist_head, text="RIWAYAT SHIFT KASIR TOKO", font=FONT_EMPHASIS, fg=TEXT_PRIMARY, bg=BG_SURFACE_CARD).pack(side="left")

        btn_view_x = create_btn_secondary(
            hist_head, text="📑 Cetak X-Report Shift", size="sm", command=self._view_selected_x_report
        )
        btn_view_x.pack(side="right")

        table_box = tk.Frame(history_card, bg=BG_SURFACE_CARD)
        table_box.pack(fill="both", expand=True, padx=SP_16, pady=(SP_0, SP_2))

        cols = ("no", "shift_num", "station", "cashier", "start", "end", "total_sales", "status")
        self.tree_history = ttk.Treeview(table_box, columns=cols, show="headings", selectmode="browse")
        self.tree_history.heading("no", text="No.")
        self.tree_history.heading("shift_num", text="Shift")
        self.tree_history.heading("station", text="Station")
        self.tree_history.heading("cashier", text="Kasir")
        self.tree_history.heading("start", text="Waktu Buka")
        self.tree_history.heading("end", text="Waktu Tutup")
        self.tree_history.heading("total_sales", text="Grand Total Sales")
        self.tree_history.heading("status", text="Status")

        self.tree_history.column("no", width=38, anchor="center")
        self.tree_history.column("shift_num", width=120, anchor="w")
        self.tree_history.column("station", width=80, anchor="center")
        self.tree_history.column("cashier", width=140, anchor="w")
        self.tree_history.column("start", width=130, anchor="center")
        self.tree_history.column("end", width=130, anchor="center")
        self.tree_history.column("total_sales", width=120, anchor="e")
        self.tree_history.column("status", width=90, anchor="center")

        scroll_h = ttk.Scrollbar(table_box, orient="vertical", command=self.tree_history.yview)
        self.tree_history.configure(yscrollcommand=scroll_h.set)

        self.tree_history.pack(side="left", fill="both", expand=True)
        scroll_h.pack(side="right", fill="y")
        setup_treeview_zebra_striping(self.tree_history)

        from desktop.views.pagination_helper import TablePaginator
        self.paginator = TablePaginator(history_card, self._render_history, page_size=25, bg=BG_SURFACE_CARD, fg=TEXT_PRIMARY)
        self.paginator.pack(fill="x", side="bottom", padx=SP_16, pady=(SP_2, SP_6))

        self.shift_history = []

    def refresh_shift_ui(self):
        shift = self.main_app.active_shift

        # Clear active action buttons
        for btn in (self.btn_open_shift, self.btn_log_mov, self.btn_cash_mov, self.btn_close_shift):
            btn.pack_forget()

        if shift:
            if shift.get("is_cross_day"):
                days = shift.get("days_open", 1)
                start_d = shift.get("start_date") or ""
                self.lbl_shift_status.configure(
                    text=f"⚠️ SHIFT KEDALUWARSA / LINTAS HARI ({start_d}, +{days}h): #{shift['shift_number']} ({shift['register_no']}) - HARAP TUTUP SEGERA!",
                    fg="#ef4444"
                )
            else:
                self.lbl_shift_status.configure(
                    text=f"🟢 SHIFT AKTIF: {shift['shift_number']} ({shift['register_no']}) - Kasir: {shift['user_name']}",
                    fg=COLOR_GREEN
                )
            self.cards["lbl_no"].configure(text=f"{shift['shift_number']} - {shift['register_no']}")
            self.cards["lbl_float"].configure(text=format_rupiah(shift.get('initial_cash_float', 0)))
            self.cards["lbl_cash"].configure(text=format_rupiah(shift.get('total_cash_sales', 0)))
            self.cards["lbl_other_inc"].configure(text=f"+{format_rupiah(shift.get('other_incomes', 0))}")
            self.cards["lbl_expenses"].configure(text=f"-{format_rupiah(shift.get('expenses', shift.get('paid_outs', 0)))}")
            self.cards["lbl_drops"].configure(text=f"-{format_rupiah(shift.get('cash_drops', 0))}")
            
            nontunai = (
                float(shift.get('total_qris_sales', 0))
                + float(shift.get('total_debit_sales', 0))
                + float(shift.get('total_credit_sales', 0))
            )
            self.cards["lbl_nontunai"].configure(text=format_rupiah(nontunai))
            self.cards["lbl_drawer"].configure(text=format_rupiah(shift.get('expected_cash_drawer', 0)))

            self.btn_log_mov.pack(side="left", padx=(SP_0, SP_6))
            self.btn_cash_mov.pack(side="left", padx=(SP_0, SP_6))
            self.btn_close_shift.pack(side="left")
        else:
            self.lbl_shift_status.configure(text="🟠 SHIFT KASIR SEDANG DITUTUP", fg=COLOR_YELLOW)
            for lbl in self.cards.values():
                lbl.configure(text="-")

            self.btn_open_shift.pack(side="left")

        self.load_history()

    def load_history(self):
        store_id = client_config.get("store_id", 1)

        def _fetch():
            return api_client.get_shift_history(store_id=store_id)

        def _update_ui(shifts):
            if not self.winfo_exists():
                return
            self.shift_history = shifts or []
            self._render_history()

        run_in_background(_fetch, on_done=_update_ui, root=self)

    def _render_history(self):
        for row in self.tree_history.get_children():
            self.tree_history.delete(row)

        page_items, start_idx = self.paginator.get_slice(self.shift_history)

        for idx, s in enumerate(page_items):
            self.tree_history.insert("", "end", iid=str(s["id"]), values=(
                start_idx + idx + 1,
                s["shift_number"],
                s["register_no"],
                s["cashier_name"],
                s["start_time"],
                s["end_time"],
                format_rupiah(s["grand_total_sales"]),
                s["status"]
            ), tags=(get_zebra_tag(idx),))

    def open_shift_dialog(self):
        dlg = StandardModal(
            self,
            title="Buka Sesi Shift Kasir Baru",
            width=520,
            height=430,
            icon_symbol="⏰",
            resizable=False
        )

        btn_start = create_btn_success(
            dlg.bottom_bar, text="Mulai Buka Shift", size="sm"
        )
        btn_start.pack(side="right", padx=(SP_0, SP_8))

        card = tk.Frame(dlg.card_container, bg=BG_MODAL_CARD, padx=SP_24, pady=SP_16, relief="solid", bd=1)
        card.pack(fill="both", expand=True)

        card.columnconfigure(0, weight=0, minsize=140)
        card.columnconfigure(1, weight=1)

        # Row 0: No. Shift
        tk.Label(card, text="Pilihan Shift *", font=FONT_LABEL, fg=TEXT_MUTED, bg=BG_MODAL_CARD, anchor="w").grid(row=0, column=0, sticky="w", pady=SP_8)
        cb_shift = ttk.Combobox(card, values=["Shift 1 (Pagi)", "Shift 2 (Siang/Sore)", "Shift 3 (Malam)"], state="readonly")
        cb_shift.current(0)
        cb_shift.grid(row=0, column=1, sticky="ew", pady=SP_8, ipady=3)

        # Row 1: Station / Register No
        tk.Label(card, text="Station Register *", font=FONT_LABEL, fg=TEXT_MUTED, bg=BG_MODAL_CARD, anchor="w").grid(row=1, column=0, sticky="w", pady=SP_8)
        reg_val = client_config.get("register_no", "POS-01")
        ent_reg = tk.Entry(card, font=FONT_BODY, bg=BG_INPUT_MUTED, fg=TEXT_PRIMARY, relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS)
        ent_reg.insert(0, reg_val)
        ent_reg.grid(row=1, column=1, sticky="ew", pady=SP_8, ipady=4)

        # Row 2: Modal Awal
        tk.Label(card, text="Modal Awal Kas (Float) *", font=FONT_LABEL, fg=TEXT_MUTED, bg=BG_MODAL_CARD, anchor="w").grid(row=2, column=0, sticky="w", pady=SP_8)
        ent_float = tk.Entry(card, font=FONT_SUB_SECTION, bg=BG_INPUT_MUTED, fg=COLOR_BLUE, relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS)
        ent_float.insert(0, "100000")
        ent_float.grid(row=2, column=1, sticky="ew", pady=SP_8, ipady=4)

        lbl_loading = tk.Label(card, text="", font=FONT_LABEL, fg=COLOR_YELLOW, bg=BG_MODAL_CARD)
        lbl_loading.grid(row=3, column=0, columnspan=2, sticky="ew", pady=(SP_10, SP_0))

        def _submit():
            try:
                val_float = float(ent_float.get().strip() or "0")
                if val_float < 0:
                    messagebox.showerror("Gagal", "Modal awal tidak boleh bernilai minus!", parent=dlg)
                    return
            except ValueError:
                messagebox.showerror("Gagal", "Modal awal harus berupa angka!", parent=dlg)
                return

            shift_num = cb_shift.get().split()[0] + " " + cb_shift.get().split()[1]
            reg_no = ent_reg.get().strip() or "POS-01"
            store_id = client_config.get("store_id", 1)

            btn_start.configure(state="disabled", text="Membuka Shift...")
            cb_shift.configure(state="disabled")
            ent_reg.configure(state="disabled")
            ent_float.configure(state="disabled")
            lbl_loading.configure(text="Sedang mendaftarkan sesi shift ke database...")

            def _task():
                return api_client.open_shift(store_id, shift_num, reg_no, val_float)

            def _on_done(res):
                if not dlg.winfo_exists():
                    return
                # Kirim Notifikasi Telegram
                try:
                    from desktop.telegram_notifier import send_shift_open_notification
                    store_name = client_config.get("store_name", "TOKOKU POS")
                    cashier_name = "-"
                    if hasattr(self, "main_app") and getattr(self.main_app, "active_user", None):
                        cashier_name = self.main_app.active_user.get("full_name") or self.main_app.active_user.get("username", "Kasir")

                    send_shift_open_notification(
                        store_name=store_name,
                        shift_number=shift_num,
                        register_no=reg_no,
                        cashier_name=cashier_name,
                        initial_float=val_float
                    )
                except Exception as tg_err:
                    print(f"[Telegram Shift Open Error]: {tg_err}")

                messagebox.showinfo("Sukses", "Shift kasir berhasil dibuka!", parent=dlg)
                dlg.close_modal()
                self.main_app.refresh_active_shift()
                self.main_app.switch_to_tab("pos")

            def _on_err(err):
                if not dlg.winfo_exists():
                    return
                lbl_loading.configure(text="")
                btn_start.configure(state="normal", text="Mulai Buka Shift")
                cb_shift.configure(state="readonly")
                ent_reg.configure(state="normal")
                ent_float.configure(state="normal")
                messagebox.showerror("Gagal", str(err), parent=dlg)

            run_in_background(_task, on_done=_on_done, on_error=_on_err, root=dlg)

        btn_start.configure(command=_submit)

    _open_start_shift_dialog = open_shift_dialog

    def open_cash_movement_dialog(self):
        """Dialog Terpadu Pencatatan Kas Masuk & Kas Keluar Non-POS (Beban Operasional & Pendapatan Lain-lain)."""
        shift = self.main_app.active_shift
        if not shift:
            messagebox.showwarning("Perhatian", "Tidak ada sesi shift kasir yang aktif!", parent=self)
            return

        dlg = StandardModal(
            self,
            title="Pencatatan Arus Kas Kasir (Non-POS)",
            width=720,
            height=580,
            icon_symbol="💰",
            resizable=False
        )

        btn_save = create_btn_success(
            dlg.bottom_bar, text="💾 Simpan Mutasi Kas", size="sm"
        )
        btn_save.pack(side="right", padx=(SP_0, SP_8))

        card = tk.Frame(dlg.card_container, bg=BG_MODAL_CARD, padx=SP_20, pady=SP_16, relief="solid", bd=1)
        card.pack(fill="both", expand=True)

        card.columnconfigure(0, weight=0, minsize=160)
        card.columnconfigure(1, weight=1)

        # Section 1: Mode Transaksi (Radio Segments)
        tk.Label(card, text="Tipe Arus Kas *", font=FONT_LABEL, fg=TEXT_MUTED, bg=BG_MODAL_CARD, anchor="w").grid(row=0, column=0, sticky="w", pady=(SP_4, SP_6))

        mode_var = tk.StringVar(value="EXPENSE")

        mode_frame = tk.Frame(card, bg=BG_MODAL_CARD)
        mode_frame.grid(row=0, column=1, sticky="ew", pady=(SP_4, SP_6))
        mode_frame.columnconfigure(0, weight=1)
        mode_frame.columnconfigure(1, weight=1)

        rb_expense = tk.Radiobutton(
            mode_frame, text="🔴 Kas Keluar (Beban)", variable=mode_var, value="EXPENSE",
            font=FONT_LABEL, fg=COLOR_RED, bg=BG_MODAL_CARD, activebackground=BG_MODAL_CARD
        )
        rb_expense.grid(row=0, column=0, sticky="w", padx=(SP_0, SP_10))

        rb_income = tk.Radiobutton(
            mode_frame, text="🟢 Kas Masuk (Penerimaan)", variable=mode_var, value="OTHER_INCOME",
            font=FONT_LABEL, fg=COLOR_GREEN, bg=BG_MODAL_CARD, activebackground=BG_MODAL_CARD
        )
        rb_income.grid(row=0, column=1, sticky="w")

        rb_internal = tk.Radiobutton(
            mode_frame, text="🔵 Internal Kasir (Brankas / Modal)", variable=mode_var, value="INTERNAL",
            font=FONT_LABEL, fg=COLOR_BLUE, bg=BG_MODAL_CARD, activebackground=BG_MODAL_CARD
        )
        rb_internal.grid(row=1, column=0, columnspan=2, sticky="w", pady=(SP_2, SP_0))

        # Preset Category Lists
        expense_presets = [
            "💡 Pembayaran Listrik PLN / Token Listrik",
            "🌐 Pembayaran Internet & WiFi Toko",
            "💧 Pembayaran Air PDAM",
            "🧹 Iuran Kebersihan, Keamanan & Sampah",
            "🛍️ Pembelian Plastik Kresek, Lakban & Kertas Thermal",
            "📦 Perlengkapan & ATK Toko",
            "☕ Konsumsi Lembur & Operasional Kasir",
            "🔧 Perbaikan / Pemeliharaan Sarana Toko",
            "📌 Biaya Operasional Kasir Lain-lain"
        ]

        income_presets = [
            "🏪 Pemasukan Sewa Teras / Lapak Depan Toko",
            "📦 Pemasukan Penjualan Kardus, Jerigen & Botol Bekas",
            "🛵 Pendapatan Parkir Toko / Jasa Titip",
            "🎁 Komisi / Fee Jasa Ekspedisi / PPOB",
            "📌 Pemasukan Kas Lain-lain"
        ]

        internal_presets = [
            "CASH_DROP (Setoran uang ke brankas)",
            "FLOAT_ADD (Tambah modal uang kasir)"
        ]

        # Row 1: Kategori Mutasi
        lbl_cat = tk.Label(card, text="Kategori Pengeluaran *", font=FONT_LABEL, fg=TEXT_MUTED, bg=BG_MODAL_CARD, anchor="w")
        lbl_cat.grid(row=1, column=0, sticky="w", pady=SP_6)

        cb_cat = ttk.Combobox(card, values=expense_presets, state="normal")
        cb_cat.current(0)
        cb_cat.grid(row=1, column=1, sticky="ew", pady=SP_6, ipady=3)

        # Row 2: Nominal Uang
        tk.Label(card, text="Nominal Uang (Rp) *", font=FONT_LABEL, fg=TEXT_MUTED, bg=BG_MODAL_CARD, anchor="w").grid(row=2, column=0, sticky="w", pady=SP_6)
        
        amt_box = tk.Frame(card, bg=BG_MODAL_CARD)
        amt_box.grid(row=2, column=1, sticky="ew", pady=SP_6)
        
        ent_amt = tk.Entry(amt_box, font=FONT_SUB_SECTION, bg=BG_INPUT_MUTED, fg="#d97706", relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS)
        ent_amt.pack(side="left", fill="x", expand=True, ipady=4)
        
        lbl_preview_amt = tk.Label(amt_box, text="Rp 0", font=FONT_LABEL, fg=COLOR_SUCCESS, bg=BG_MODAL_CARD, padx=SP_8)
        lbl_preview_amt.pack(side="right")

        def _on_amt_change(e=None):
            try:
                v = float(ent_amt.get().strip() or "0")
                lbl_preview_amt.configure(text=format_rupiah(v))
            except Exception:
                lbl_preview_amt.configure(text="Format angka tidak valid")

        ent_amt.bind("<KeyRelease>", _on_amt_change)

        # Row 3: Nama Pihak (Penerima / Pembayar)
        lbl_person = tk.Label(card, text="Dibayarkan Kepada", font=FONT_LABEL, fg=TEXT_MUTED, bg=BG_MODAL_CARD, anchor="w")
        lbl_person.grid(row=3, column=0, sticky="w", pady=SP_6)

        ent_person = tk.Entry(card, font=FONT_BODY, bg=BG_INPUT_MUTED, fg=TEXT_PRIMARY, relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS)
        ent_person.grid(row=3, column=1, sticky="ew", pady=SP_6, ipady=4)

        # Row 4: Catatan / Keterangan
        tk.Label(card, text="Catatan / Keperluan", font=FONT_LABEL, fg=TEXT_MUTED, bg=BG_MODAL_CARD, anchor="w").grid(row=4, column=0, sticky="w", pady=SP_6)
        ent_notes = tk.Entry(card, font=FONT_BODY, bg=BG_INPUT_MUTED, fg=TEXT_PRIMARY, relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS)
        ent_notes.grid(row=4, column=1, sticky="ew", pady=SP_6, ipady=4)

        # Update Form Mode dynamic switch
        def _update_mode():
            m = mode_var.get()
            if m == "EXPENSE":
                lbl_cat.configure(text="Kategori Pengeluaran *")
                cb_cat.configure(values=expense_presets)
                cb_cat.set(expense_presets[0])
                lbl_person.configure(text="Dibayarkan Kepada")
                btn_save.configure(text="💾 Simpan Kas Keluar (BKK)")
            elif m == "OTHER_INCOME":
                lbl_cat.configure(text="Kategori Pemasukan *")
                cb_cat.configure(values=income_presets)
                cb_cat.set(income_presets[0])
                lbl_person.configure(text="Diterima Dari")
                btn_save.configure(text="💾 Simpan Kas Masuk (BKM)")
            else:
                lbl_cat.configure(text="Jenis Mutasi Internal *")
                cb_cat.configure(values=internal_presets)
                cb_cat.set(internal_presets[0])
                lbl_person.configure(text="Petugas Penyerah/Penerima")
                btn_save.configure(text="💾 Simpan Mutasi Internal")

        rb_expense.configure(command=_update_mode)
        rb_income.configure(command=_update_mode)
        rb_internal.configure(command=_update_mode)

        lbl_loading = tk.Label(card, text="", font=FONT_LABEL, fg=COLOR_YELLOW, bg=BG_MODAL_CARD)
        lbl_loading.grid(row=5, column=0, columnspan=2, sticky="ew", pady=(SP_10, SP_0))

        def _submit_cash_move():
            try:
                amt = float(ent_amt.get().strip())
                if amt <= 0:
                    messagebox.showerror("Gagal", "Nominal mutasi harus lebih besar dari Rp 0!", parent=dlg)
                    return
            except Exception:
                messagebox.showerror("Gagal", "Nominal mutasi harus berupa angka yang valid!", parent=dlg)
                return

            m = mode_var.get()
            cat_val = cb_cat.get().strip()
            person_val = ent_person.get().strip()
            notes_val = ent_notes.get().strip()

            if m == "EXPENSE":
                mov_type = "EXPENSE"
            elif m == "OTHER_INCOME":
                mov_type = "OTHER_INCOME"
            else:
                mov_type = cat_val.split()[0] # CASH_DROP or FLOAT_ADD

            btn_save.configure(state="disabled", text="Menyimpan...")
            ent_amt.configure(state="disabled")
            cb_cat.configure(state="disabled")
            ent_person.configure(state="disabled")
            ent_notes.configure(state="disabled")
            lbl_loading.configure(text="Sedang mencatat arus kas ke database...")

            def _task():
                return api_client.record_cash_movement(
                    shift_id=shift["id"],
                    movement_type=mov_type,
                    amount=amt,
                    category=cat_val,
                    person_in_charge=person_val,
                    notes=notes_val
                )

            def _on_done(res):
                if not dlg.winfo_exists():
                    return
                
                voucher_no = res.get("voucher_no", "-")
                created_at = res.get("created_at", format_datetime_id())

                # Kirim Notifikasi Telegram Real-time
                try:
                    from desktop.telegram_notifier import send_cash_movement_notification
                    store_name = client_config.get("store_name", "TOKOKU POS")
                    cashier_name = shift.get("user_name") or "-"
                    if cashier_name == "-" and hasattr(self, "main_app") and getattr(self.main_app, "active_user", None):
                        cashier_name = self.main_app.active_user.get("full_name") or self.main_app.active_user.get("username", "Kasir")

                    send_cash_movement_notification(
                        store_name=store_name,
                        shift_number=str(shift.get("shift_number", "1")),
                        register_no=str(shift.get("register_no", "POS-01")),
                        cashier_name=cashier_name,
                        movement_type=mov_type,
                        amount=amt,
                        category=cat_val,
                        person_in_charge=person_val,
                        voucher_no=voucher_no,
                        notes=notes_val
                    )
                except Exception as tg_err:
                    print(f"[Telegram Cash Move Error]: {tg_err}")

                dlg.close_modal()
                self.main_app.refresh_active_shift()

                # Tanyakan apakah ingin mencetak voucher thermal
                voucher_data = {
                    "store_name": client_config.get("store_name", "TOKOKU RETAIL"),
                    "voucher_no": voucher_no,
                    "created_at": created_at,
                    "shift_number": shift.get("shift_number", "-"),
                    "register_no": shift.get("register_no", "-"),
                    "cashier_name": shift.get("user_name", "-"),
                    "movement_type": mov_type,
                    "category": cat_val,
                    "person_in_charge": person_val,
                    "amount": amt,
                    "notes": notes_val
                }

                ask_print = messagebox.askyesno(
                    "Pencatatan Berhasil",
                    f"Mutasi kas berhasil disimpan dengan No. Bukti: {voucher_no}\n\n"
                    f"• Kategori: {cat_val}\n"
                    f"• Nominal : {format_rupiah(amt)}\n\n"
                    f"Apakah Anda ingin mencetak slip bukti kas (Thermal Voucher)?",
                    parent=self
                )
                if ask_print:
                    v_txt = format_cash_voucher_text(voucher_data)
                    ReceiptDialog(self, f"Bukti Kas: {voucher_no}", v_txt)

            def _on_err(err):
                if not dlg.winfo_exists():
                    return
                lbl_loading.configure(text="")
                btn_save.configure(state="normal", text="Simpan Mutasi Kas")
                ent_amt.configure(state="normal")
                cb_cat.configure(state="normal")
                ent_person.configure(state="normal")
                ent_notes.configure(state="normal")
                messagebox.showerror("Gagal", str(err), parent=dlg)

            run_in_background(_task, on_done=_on_done, on_error=_on_err, root=dlg)

        btn_save.configure(command=_submit_cash_move)

    _open_cash_movement_dialog = open_cash_movement_dialog

    def open_shift_cash_logs_dialog(self):
        """Membuka popup log rincian mutasi kas (Masuk/Keluar) pada shift yang sedang berjalan."""
        shift = self.main_app.active_shift
        if not shift:
            messagebox.showwarning("Perhatian", "Tidak ada sesi shift kasir yang aktif!", parent=self)
            return

        dlg = StandardModal(
            self,
            title=f"Log Mutasi Kas: Shift #{shift['shift_number']} ({shift['register_no']})",
            width=780,
            height=540,
            icon_symbol="📋",
            resizable=True
        )

        btn_close = create_btn_secondary(
            dlg.bottom_bar, text="Tutup", size="sm", command=dlg.close_modal
        )
        btn_close.pack(side="right", padx=(SP_0, SP_8))

        card = tk.Frame(dlg.card_container, bg=BG_MODAL_CARD, padx=SP_16, pady=SP_10, relief="solid", bd=1)
        card.pack(fill="both", expand=True)

        cols = ("no", "voucher", "time", "type", "category", "person", "amount", "notes")
        tree = ttk.Treeview(card, columns=cols, show="headings", selectmode="browse")
        tree.heading("no", text="No.")
        tree.heading("voucher", text="No. Bukti")
        tree.heading("time", text="Waktu")
        tree.heading("type", text="Jenis")
        tree.heading("category", text="Kategori")
        tree.heading("person", text="Pihak Terkait")
        tree.heading("amount", text="Nominal (Rp)")
        tree.heading("notes", text="Catatan")

        tree.column("no", width=35, anchor="center")
        tree.column("voucher", width=120, anchor="center")
        tree.column("time", width=110, anchor="center")
        tree.column("type", width=90, anchor="center")
        tree.column("category", width=160, anchor="w")
        tree.column("person", width=110, anchor="w")
        tree.column("amount", width=110, anchor="e")
        tree.column("notes", width=140, anchor="w")

        scroll_y = ttk.Scrollbar(card, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=scroll_y.set)

        tree.pack(side="left", fill="both", expand=True)
        scroll_y.pack(side="right", fill="y")
        setup_treeview_zebra_striping(tree)

        lbl_status = tk.Label(dlg.card_container, text="Memuat riwayat mutasi...", font=FONT_CAPTION, fg=TEXT_MUTED, bg=BG_MODAL_CARD)
        lbl_status.pack(pady=SP_4)

        def _fetch():
            return api_client.get_shift_cash_movements(shift["id"])

        def _on_done(items):
            if not dlg.winfo_exists():
                return
            lbl_status.pack_forget()
            for r in tree.get_children():
                tree.delete(r)
            if not items:
                lbl_status.configure(text="Belum ada mutasi kas non-POS pada sesi shift ini.")
                lbl_status.pack(pady=SP_6)
                return

            for idx, it in enumerate(items):
                tree.insert("", "end", iid=str(it.get("id")), values=(
                    idx + 1,
                    it.get("voucher_no", "-"),
                    str(it.get("created_at", "-"))[11:19],
                    it.get("movement_type", "-"),
                    it.get("category", "-"),
                    it.get("person_in_charge", "-"),
                    format_rupiah(it.get("amount", 0)),
                    it.get("notes", "-")
                ), tags=(get_zebra_tag(idx),))

        def _on_err(err):
            if not dlg.winfo_exists():
                return
            lbl_status.configure(text=f"Gagal memuat: {err}", fg=COLOR_RED)

        run_in_background(_fetch, on_done=_on_done, on_error=_on_err, root=dlg)

    def open_close_shift_dialog(self):
        shift = self.main_app.active_shift
        if not shift:
            return

        dlg = StandardModal(
            self,
            title="Tutup Shift & Rekonsiliasi Kas (X-Report)",
            width=640,
            height=600,
            icon_symbol="🔒",
            resizable=False
        )

        btn_close = create_btn_danger(
            dlg.bottom_bar, text="Tutup Shift & Cetak X-Report", size="sm"
        )
        btn_close.pack(side="right", padx=(SP_0, SP_8))

        card = tk.Frame(dlg.card_container, bg=BG_MODAL_CARD, padx=SP_20, pady=SP_16, relief="solid", bd=1)
        card.pack(fill="both", expand=True)

        # Expected Drawer Card Breakdown Table
        exp_box = tk.Frame(card, bg=BG_MAIN, padx=SP_16, pady=SP_10, relief="solid", bd=1)
        exp_box.pack(fill="x", pady=(SP_0, SP_10))

        tk.Label(exp_box, text="RINCIAN REKONSILIASI KAS LACI KASIR:", font=FONT_LABEL, fg=TEXT_MUTED, bg=BG_MAIN).pack(anchor="w")

        f_init = float(shift.get("initial_cash_float", 0))
        f_sales = float(shift.get("total_cash_sales", 0))
        f_other = float(shift.get("other_incomes", 0))
        f_exp = float(shift.get("expenses", shift.get("paid_outs", 0)))
        f_drop = float(shift.get("cash_drops", 0))
        exp_drawer = float(shift.get("expected_cash_drawer", 0))

        breakdown_lines = [
            (f"• Modal Awal (Float) : {format_rupiah(f_init)}", COLOR_BLUE),
            (f"• Penjualan Tunai (+) : {format_rupiah(f_sales)}", COLOR_GREEN),
            (f"• Penerimaan Lain (+) : {format_rupiah(f_other)}", COLOR_SUCCESS),
            (f"• Beban Operasional (-): {format_rupiah(f_exp)}", COLOR_RED),
            (f"• Setoran Brankas (-): {format_rupiah(f_drop)}", "#dc2626"),
        ]

        b_grid = tk.Frame(exp_box, bg=BG_MAIN)
        b_grid.pack(fill="x", pady=SP_4)
        for i, (txt, clr) in enumerate(breakdown_lines):
            tk.Label(b_grid, text=txt, font=(FONT_NAME, 8, "bold"), fg=clr, bg=BG_MAIN).grid(row=i // 2, column=i % 2, sticky="w", padx=SP_4, pady=SP_2)

        tk.Label(exp_box, text=f"Target Kas di Laci: {format_rupiah(exp_drawer)}", font=FONT_SECTION, fg=COLOR_PRIMARY, bg=BG_MAIN).pack(anchor="w", pady=(SP_4, SP_0))

        # Actual Physical Cash
        tk.Label(card, text="Jumlah Fisik Uang Dihitung di Laci (Rp) *", font=FONT_LABEL, fg=TEXT_MUTED, bg=BG_SURFACE_CARD).pack(anchor="w", pady=(SP_0, SP_4))
        ent_actual = tk.Entry(card, font=FONT_SECTION, bg=BG_INPUT_MUTED, fg=TEXT_PRIMARY, relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS)
        ent_actual.insert(0, str(int(exp_drawer)))
        ent_actual.pack(fill="x", pady=(SP_0, SP_6), ipady=5)

        lbl_diff = tk.Label(card, text="Selisih: Sesuai (Rp 0)", font=FONT_LABEL, fg=COLOR_GREEN, bg=BG_SURFACE_CARD)
        lbl_diff.pack(anchor="w", pady=(SP_0, SP_8))

        def _calc_diff(e=None):
            try:
                act = float(ent_actual.get().strip() or "0")
                diff = act - exp_drawer
                if diff < 0:
                    lbl_diff.configure(text=f"Selisih Kurang: -{format_rupiah(abs(diff))}", fg=COLOR_RED)
                elif diff > 0:
                    lbl_diff.configure(text=f"Selisih Lebih: +{format_rupiah(diff)}", fg=COLOR_YELLOW)
                else:
                    lbl_diff.configure(text="Selisih: Sesuai (Rp 0)", fg=COLOR_GREEN)
            except ValueError:
                pass

        ent_actual.bind("<KeyRelease>", _calc_diff)

        tk.Label(card, text="Catatan Selisih / Serah Terima (Opsional)", font=FONT_LABEL, fg=TEXT_MUTED, bg=BG_SURFACE_CARD).pack(anchor="w", pady=(SP_0, SP_4))
        ent_note = tk.Entry(card, font=FONT_BODY, bg=BG_INPUT_MUTED, fg=TEXT_PRIMARY, relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS)
        ent_note.pack(fill="x", pady=(SP_0, SP_6), ipady=4)

        lbl_loading = tk.Label(card, text="", font=FONT_LABEL, fg=COLOR_YELLOW, bg=BG_SURFACE_CARD)
        lbl_loading.pack(anchor="w", pady=(SP_2, SP_0))

        def _submit_close():
            try:
                act = float(ent_actual.get().strip())
                notes = ent_note.get().strip()
            except Exception:
                messagebox.showerror("Gagal", "Nominal fisik uang harus berupa angka!", parent=dlg)
                return

            btn_close.configure(state="disabled", text="Menutup Shift...")
            ent_actual.configure(state="disabled")
            ent_note.configure(state="disabled")
            lbl_loading.configure(text="Sedang menutup sesi shift dan merekap X-Report...")

            def _task():
                return api_client.close_shift(shift["id"], act, notes)

            def _on_done(res):
                if not dlg.winfo_exists():
                    return
                dlg.close_modal()
                self.main_app.refresh_active_shift()

                x_data = res.get("x_report", {})
                x_txt = format_x_report_text(x_data)

                # Kirim Notifikasi Telegram Tutup Shift (X-Report)
                try:
                    from desktop.telegram_notifier import send_shift_close_notification
                    store_name = client_config.get("store_name", "TOKOKU POS")
                    cashier_name = shift.get("user_name") or "-"
                    if cashier_name == "-" and hasattr(self, "main_app") and getattr(self.main_app, "active_user", None):
                        cashier_name = self.main_app.active_user.get("full_name") or self.main_app.active_user.get("username", "Kasir")
                    
                    send_shift_close_notification(
                        store_name=store_name,
                        shift_number=str(shift.get("shift_number", "1")),
                        register_no=str(shift.get("register_no", "POS-01")),
                        cashier_name=cashier_name,
                        start_time=str(shift.get("start_time", "-")),
                        end_time=x_data.get("end_time") or format_datetime_id(),
                        total_trx=x_data.get("total_transactions", 0),
                        total_sales=float(x_data.get("grand_total_sales") or shift.get("total_sales", 0.0)),
                        actual_cash=act,
                        expected_cash=float(shift.get("expected_cash_drawer", 0.0)),
                        cash_difference=act - float(shift.get("expected_cash_drawer", 0.0)),
                        cash_sales=float(x_data.get("total_cash_sales") or shift.get("total_cash_sales", 0.0)),
                        qris_sales=float(x_data.get("total_qris_sales") or shift.get("total_qris_sales", 0.0)),
                        edc_sales=float(x_data.get("total_debit_sales", 0.0)) + float(x_data.get("total_credit_sales", 0.0))
                    )
                except Exception as tg_err:
                    print(f"[Telegram Shift Close Error]: {tg_err}")

                ReceiptDialog(self, f"X-Report Shift #{shift['shift_number']}", x_txt)

            def _on_err(err):
                if not dlg.winfo_exists():
                    return
                lbl_loading.configure(text="")
                btn_close.configure(state="normal", text="Tutup Shift & Cetak X-Report")
                ent_actual.configure(state="normal")
                ent_note.configure(state="normal")
                messagebox.showerror("Gagal", str(err), parent=dlg)

            run_in_background(_task, on_done=_on_done, on_error=_on_err, root=dlg)

        btn_close.configure(command=_submit_close)

    _open_close_shift_dialog = open_close_shift_dialog

    def _view_selected_x_report(self):
        selected = self.tree_history.selection()
        if not selected:
            messagebox.showinfo("Pilih Data", "Pilih baris riwayat shift yang ingin dilihat X-Report nya!", parent=self)
            return

        shift_id = int(selected[0])
        try:
            x_data = api_client.get_x_report(shift_id)
            x_txt = format_x_report_text(x_data)
            ReceiptDialog(self, f"X-Report Shift #{shift_id}", x_txt)
        except Exception as e:
            messagebox.showerror("Error", str(e), parent=self)
