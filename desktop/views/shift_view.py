import tkinter as tk
from tkinter import ttk, messagebox
import customtkinter as ctk
from desktop.styles import (
    BG_MAIN, BG_SURFACE, BG_CARD, BG_INPUT, BG_SURFACE_CARD, BG_INPUT_FIELD, BG_INPUT_MUTED,
    TEXT_PRIMARY, TEXT_SECONDARY, TEXT_MUTED, TEXT_PLACEHOLDER, TEXT_ON_DARK,
    BORDER_DEFAULT, BORDER_FOCUS,
    COLOR_BLUE, COLOR_BLUE_HOVER, COLOR_CYAN, COLOR_GREEN, COLOR_GREEN_HOVER,
    COLOR_YELLOW, COLOR_YELLOW_HOVER, COLOR_RED, COLOR_RED_HOVER,
    FONT_NAME, FONT_TITLE, FONT_SUBTITLE, FONT_BOLD, FONT_REGULAR, FONT_SMALL, FONT_LARGE_TOTAL,
    format_rupiah, center_window, attach_focus_lifecycle, set_entry_state,
    BG_MODAL_CARD, BG_MODAL_CANVAS
)
from desktop.api_client import api_client, run_in_background
from desktop.config import client_config
from desktop.views.receipt_dialog import ReceiptDialog, format_x_report_text
from desktop.views.modal_helper import StandardModal, setup_treeview_zebra_striping, get_zebra_tag
from desktop.views.button_helper import (
    UIButton, create_btn_primary, create_btn_success, create_btn_danger,
    create_btn_secondary, create_btn_warning, create_btn_outline
)

class ShiftView(tk.Frame):
    def __init__(self, parent, main_app):
        super().__init__(parent, bg=BG_MAIN)
        self.main_app = main_app
        self._build_ui()

    def _build_ui(self):
        container = tk.Frame(self, bg=BG_MAIN, padx=16, pady=10)
        container.pack(fill="both", expand=True)

        # --- TOP SECTION: ACTIVE SHIFT CARD (COMPACT HEADER + INTEGRATED ACTIONS) ---
        self.active_frame = ctk.CTkFrame(container, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        self.active_frame.pack(fill="x", pady=(0, 10))

        top_bar = tk.Frame(self.active_frame, bg=BG_SURFACE_CARD)
        top_bar.pack(fill="x", padx=14, pady=(8, 6))

        status_box = tk.Frame(top_bar, bg=BG_SURFACE_CARD)
        status_box.pack(side="left", fill="y")

        tk.Label(status_box, text="STATUS SESI SHIFT KASIR AKTIF (X-REPORT LIVE)", font=(FONT_NAME, 9, "bold"), fg=TEXT_MUTED, bg=BG_SURFACE_CARD).pack(anchor="w")

        self.lbl_shift_status = tk.Label(status_box, text="Memeriksa status shift...", font=(FONT_NAME, 11, "bold"), fg=COLOR_YELLOW, bg=BG_SURFACE_CARD)
        self.lbl_shift_status.pack(anchor="w", pady=(1, 0))

        # Integrated Action Buttons Row (Right Aligned in Top Bar)
        self.action_btn_frame = tk.Frame(top_bar, bg=BG_SURFACE_CARD)
        self.action_btn_frame.pack(side="right", pady=2)

        self.btn_open_shift = create_btn_success(
            self.action_btn_frame, text="+ BUKA SHIFT KASIR BARU", size="md", command=self.open_shift_dialog
        )
        self.btn_open_shift.pack(side="left")

        self.btn_cash_mov = create_btn_warning(
            self.action_btn_frame, text="💸 CATAT CASH DROP / PAID OUT", size="md", command=self.open_cash_movement_dialog
        )

        self.btn_close_shift = create_btn_danger(
            self.action_btn_frame, text="🔒 TUTUP SHIFT (X-REPORT)", size="md", command=self.open_close_shift_dialog
        )

        # Metrics Grid (Compact 2 Rows x 4 Columns)
        self.metrics_frame = tk.Frame(self.active_frame, bg=BG_SURFACE_CARD)
        self.metrics_frame.pack(fill="x", padx=14, pady=(0, 8))

        self.cards = {}
        metric_configs = [
            ("No. Shift & Station", "lbl_no", "#0284c7"),
            ("Modal Awal (Float)", "lbl_float", TEXT_PRIMARY),
            ("Total Omset Shift", "lbl_sales", COLOR_GREEN),
            ("Ekspektasi Uang di Laci", "lbl_drawer", "#b45309"),
            ("Penerimaan Tunai", "lbl_cash", TEXT_PRIMARY),
            ("Penerimaan QRIS", "lbl_qris", "#0284c7"),
            ("Penerimaan EDC", "lbl_edc", TEXT_PRIMARY),
            ("Cash Drop / Paid Out", "lbl_drops", COLOR_RED),
        ]

        for i, (title, key, color) in enumerate(metric_configs):
            box = tk.Frame(self.metrics_frame, bg=BG_INPUT_MUTED, highlightthickness=1, highlightbackground=BORDER_DEFAULT, padx=8, pady=3)
            row, col = divmod(i, 4)
            box.grid(row=row, column=col, padx=3, pady=2, sticky="nsew")

            tk.Label(box, text=title, font=(FONT_NAME, 8), fg=TEXT_MUTED, bg=BG_INPUT_MUTED).pack(anchor="w")
            lbl_val = tk.Label(box, text="-", font=(FONT_NAME, 10, "bold"), fg=color, bg=BG_INPUT_MUTED)
            lbl_val.pack(anchor="w", pady=(1, 0))
            self.cards[key] = lbl_val

        for c in range(4):
            self.metrics_frame.columnconfigure(c, weight=1)

        # --- BOTTOM SECTION: SHIFT HISTORY ---
        history_card = ctk.CTkFrame(container, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        history_card.pack(fill="both", expand=True)

        hist_head = tk.Frame(history_card, bg=BG_SURFACE_CARD)
        hist_head.pack(fill="x", padx=14, pady=(8, 4))

        tk.Label(hist_head, text="RIWAYAT SHIFT KASIR TOKO", font=(FONT_NAME, 10, "bold"), fg=TEXT_PRIMARY, bg=BG_SURFACE_CARD).pack(side="left")

        btn_view_x = create_btn_secondary(
            hist_head, text="📑 Cetak X-Report Shift", size="sm", command=self._view_selected_x_report
        )
        btn_view_x.pack(side="right")

        table_box = tk.Frame(history_card, bg=BG_SURFACE_CARD)
        table_box.pack(fill="both", expand=True, padx=14, pady=(0, 2))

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

        self.paginator.pack(fill="x", side="bottom", padx=14, pady=(2, 6))

        self.shift_history = []

    def refresh_shift_ui(self):
        shift = self.main_app.active_shift

        # Clear active action buttons
        for btn in (self.btn_open_shift, self.btn_cash_mov, self.btn_close_shift):
            btn.pack_forget()

        if shift:
            self.lbl_shift_status.configure(
                text=f"🟢 SHIFT AKTIF: {shift['shift_number']} ({shift['register_no']}) - Kasir: {shift['user_name']}",
                fg=COLOR_GREEN
            )
            self.cards["lbl_no"].configure(text=f"{shift['shift_number']} - {shift['register_no']}")
            self.cards["lbl_float"].configure(text=format_rupiah(shift['initial_cash_float']))
            self.cards["lbl_sales"].configure(text=format_rupiah(shift['total_sales']))
            self.cards["lbl_drawer"].configure(text=format_rupiah(shift['expected_cash_drawer']))
            self.cards["lbl_cash"].configure(text=format_rupiah(shift['total_cash_sales']))
            self.cards["lbl_qris"].configure(text=format_rupiah(shift['total_qris_sales']))
            self.cards["lbl_edc"].configure(text=format_rupiah(shift['total_debit_sales'] + shift['total_credit_sales']))
            self.cards["lbl_drops"].configure(text=f"-{format_rupiah(shift['cash_drops'] + shift['paid_outs'])}")

            self.btn_cash_mov.pack(side="left", padx=(0, 8))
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
                s["end_time"] or "Masih Aktif",
                format_rupiah(s["grand_total_sales"]),
                s["status"]
            ), tags=(get_zebra_tag(idx),))

    def open_shift_dialog(self):
        dlg = StandardModal(
            self,
            title="Buka Sesi Shift Kasir Baru",
            width=580,
            height=480,
            icon_symbol="⏰",
            resizable=False
        )

        # 1. ACTION BUTTON IN BOTTOM BAR
        btn_start = create_btn_success(
            dlg.bottom_bar, text="Mulai Buka Shift", size="sm"
        )
        btn_start.pack(side="right", padx=(0, 8))

        # 2. MAIN CARD CONTAINER
        card = tk.Frame(dlg.card_container, bg=BG_MODAL_CARD, padx=22, pady=18, relief="solid", bd=1)
        card.pack(fill="both", expand=True)

        card.columnconfigure(0, weight=0, minsize=160)
        card.columnconfigure(1, weight=1)

        # Row 0: Nama/Nomor Shift
        tk.Label(card, text="Nomor Shift *", font=(FONT_NAME, 9, "bold"), fg="#334155", bg=BG_MODAL_CARD, anchor="w").grid(row=0, column=0, sticky="w", pady=8)
        cb_shift = ttk.Combobox(card, values=["Shift 1 (Pagi)", "Shift 2 (Siang-Malam)", "Shift 3 (Malam)"], state="readonly")
        cb_shift.current(0)
        cb_shift.grid(row=0, column=1, sticky="ew", pady=8, ipady=3)

        # Row 1: Station Register
        tk.Label(card, text="Station Register *", font=(FONT_NAME, 9, "bold"), fg="#334155", bg=BG_MODAL_CARD, anchor="w").grid(row=1, column=0, sticky="w", pady=8)
        ent_reg = tk.Entry(card, font=(FONT_NAME, 10), bg="#f8fafc", fg="#0f172a", relief="solid", bd=1, highlightthickness=1, highlightcolor="#0284c7")
        ent_reg.insert(0, client_config.get("station_id", "POS-01"))
        ent_reg.grid(row=1, column=1, sticky="ew", pady=8, ipady=4)

        # Row 2: Modal Kas Awal
        tk.Label(card, text="Modal Kas Awal (Rp) *", font=(FONT_NAME, 9, "bold"), fg="#334155", bg=BG_MODAL_CARD, anchor="w").grid(row=2, column=0, sticky="w", pady=8)
        ent_float = tk.Entry(card, font=(FONT_NAME, 11, "bold"), bg="#f8fafc", fg="#059669", relief="solid", bd=1, highlightthickness=1, highlightcolor="#0284c7")
        ent_float.insert(0, "200000")
        ent_float.grid(row=2, column=1, sticky="ew", pady=8, ipady=4)

        lbl_loading = tk.Label(card, text="", font=(FONT_NAME, 9, "bold"), fg=COLOR_YELLOW, bg=BG_MODAL_CARD)
        lbl_loading.grid(row=3, column=0, columnspan=2, sticky="ew", pady=(8, 0))

        def _submit():
            try:
                val_float = float(ent_float.get().strip())
                sh_num = cb_shift.get()
                reg_no = ent_reg.get().strip()
            except Exception as e:
                messagebox.showerror("Gagal", "Nominal modal awal harus berupa angka!", parent=dlg)
                return

            btn_start.configure(state="disabled", text="Membuka Shift...")
            cb_shift.configure(state="disabled")
            ent_reg.configure(state="disabled")
            ent_float.configure(state="disabled")
            lbl_loading.configure(text="Sedang mendaftarkan sesi shift kasir baru...")

            def _task():
                return api_client.open_shift(
                    store_id=client_config.get("store_id", 1),
                    shift_number=sh_num,
                    register_no=reg_no,
                    initial_float=val_float
                )

            def _on_done(res):
                if not dlg.winfo_exists():
                    return
                # Kirim Notifikasi Telegram Buka Shift
                try:
                    from desktop.telegram_notifier import send_shift_open_notification
                    store_name = client_config.get("store_name", "TOKOKU POS")
                    cashier_name = "-"
                    if hasattr(self, "main_app") and getattr(self.main_app, "active_user", None):
                        cashier_name = self.main_app.active_user.get("full_name") or self.main_app.active_user.get("username", "Kasir")
                    send_shift_open_notification(
                        store_name=store_name,
                        shift_number=sh_num,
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
        shift = self.main_app.active_shift
        if not shift:
            return

        dlg = StandardModal(
            self,
            title="Pencatatan Arus Kas Kasir",
            width=580,
            height=480,
            icon_symbol="💸",
            resizable=False
        )

        # 1. ACTION BUTTON IN BOTTOM BAR
        btn_save = create_btn_success(
            dlg.bottom_bar, text="Simpan Mutasi Kas", size="sm"
        )
        btn_save.pack(side="right", padx=(0, 8))

        # 2. MAIN CARD CONTAINER
        card = tk.Frame(dlg.card_container, bg=BG_MODAL_CARD, padx=22, pady=18, relief="solid", bd=1)
        card.pack(fill="both", expand=True)

        card.columnconfigure(0, weight=0, minsize=160)
        card.columnconfigure(1, weight=1)

        # Row 0: Jenis Mutasi Kas
        tk.Label(card, text="Jenis Mutasi Kas *", font=(FONT_NAME, 9, "bold"), fg="#334155", bg=BG_MODAL_CARD, anchor="w").grid(row=0, column=0, sticky="w", pady=8)
        cb_type = ttk.Combobox(card, values=[
            "CASH_DROP (Setoran ke brankas)",
            "PAID_OUT (Pengeluaran kas kecil / operasional)",
            "FLOAT_ADD (Tambah modal kasir)"
        ], state="readonly")
        cb_type.current(0)
        cb_type.grid(row=0, column=1, sticky="ew", pady=8, ipady=3)

        # Row 1: Nominal Uang
        tk.Label(card, text="Nominal Uang (Rp) *", font=(FONT_NAME, 9, "bold"), fg="#334155", bg=BG_MODAL_CARD, anchor="w").grid(row=1, column=0, sticky="w", pady=8)
        ent_amt = tk.Entry(card, font=(FONT_NAME, 11, "bold"), bg="#f8fafc", fg="#d97706", relief="solid", bd=1, highlightthickness=1, highlightcolor="#0284c7")
        ent_amt.grid(row=1, column=1, sticky="ew", pady=8, ipady=4)

        # Row 2: Catatan / Keperluan
        tk.Label(card, text="Catatan / Keperluan", font=(FONT_NAME, 9, "bold"), fg="#334155", bg=BG_MODAL_CARD, anchor="w").grid(row=2, column=0, sticky="w", pady=8)
        ent_notes = tk.Entry(card, font=(FONT_NAME, 10), bg="#f8fafc", fg="#0f172a", relief="solid", bd=1, highlightthickness=1, highlightcolor="#0284c7")
        ent_notes.grid(row=2, column=1, sticky="ew", pady=8, ipady=4)

        lbl_loading = tk.Label(card, text="", font=(FONT_NAME, 9, "bold"), fg=COLOR_YELLOW, bg=BG_MODAL_CARD)
        lbl_loading.grid(row=3, column=0, columnspan=2, sticky="ew", pady=(8, 0))

        def _submit_cash_move():
            try:
                amt = float(ent_amt.get().strip())
                mov_type = cb_type.get().split()[0]
                notes = ent_notes.get().strip()
            except Exception as e:
                messagebox.showerror("Gagal", "Nominal mutasi harus berupa angka!", parent=dlg)
                return

            btn_save.configure(state="disabled", text="Menyimpan...")
            cb_type.configure(state="disabled")
            ent_amt.configure(state="disabled")
            ent_notes.configure(state="disabled")
            lbl_loading.configure(text="Sedang mencatat arus kas ke database...")

            def _task():
                return api_client.record_cash_movement(shift["id"], mov_type, amt, notes)

            def _on_done(res):
                if not dlg.winfo_exists():
                    return
                messagebox.showinfo("Sukses", f"Mutasi kas {mov_type} sebesar {format_rupiah(amt)} berhasil dicatat!", parent=dlg)
                dlg.close_modal()
                self.main_app.refresh_active_shift()

            def _on_err(err):
                if not dlg.winfo_exists():
                    return
                lbl_loading.configure(text="")
                btn_save.configure(state="normal", text="Simpan Mutasi Kas")
                cb_type.configure(state="readonly")
                ent_amt.configure(state="normal")
                ent_notes.configure(state="normal")
                messagebox.showerror("Gagal", str(err), parent=dlg)

            run_in_background(_task, on_done=_on_done, on_error=_on_err, root=dlg)

        btn_save.configure(command=_submit_cash_move)

    _open_cash_movement_dialog = open_cash_movement_dialog

    def open_close_shift_dialog(self):
        shift = self.main_app.active_shift
        if not shift:
            return

        dlg = StandardModal(
            self,
            title="Tutup Shift & Rekonsiliasi Kas",
            width=600,
            height=540,
            icon_symbol="🔒",
            resizable=False
        )

        # 1. ACTION BUTTON IN BOTTOM BAR
        btn_close = create_btn_danger(
            dlg.bottom_bar, text="Tutup Shift & Cetak X-Report", size="sm"
        )
        btn_close.pack(side="right", padx=(0, 8))

        # 2. MAIN CARD CONTAINER
        card = tk.Frame(dlg.card_container, bg=BG_MODAL_CARD, padx=22, pady=16, relief="solid", bd=1)
        card.pack(fill="both", expand=True)

        # Expected Drawer Card
        exp_box = tk.Frame(card, bg="#f1f5f9", padx=14, pady=10, relief="solid", bd=1)
        exp_box.pack(fill="x", pady=(0, 10))
        tk.Label(exp_box, text="Ekspektasi Uang di Laci Kasir:", font=(FONT_NAME, 9), fg=TEXT_MUTED, bg="#f1f5f9").pack(anchor="w")
        tk.Label(exp_box, text=format_rupiah(shift["expected_cash_drawer"]), font=(FONT_NAME, 14, "bold"), fg="#0f766e", bg="#f1f5f9").pack(anchor="w", pady=(3, 0))

        # Actual Physical Cash
        tk.Label(card, text="Jumlah Fisik Uang Dihitung (Rp) *", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#ffffff").pack(anchor="w", pady=(0, 4))
        ent_actual = tk.Entry(card, font=(FONT_NAME, 12, "bold"), bg="#f8fafc", fg="#0f172a", relief="solid", bd=1, highlightthickness=1, highlightcolor="#0284c7")
        exp_drawer = float(shift.get("expected_cash_drawer") or 0.0)
        ent_actual.insert(0, str(int(exp_drawer)))
        ent_actual.pack(fill="x", pady=(0, 6), ipady=5)

        lbl_diff = tk.Label(card, text="Selisih: Rp 0", font=(FONT_NAME, 9, "bold"), fg=COLOR_GREEN, bg="#ffffff")
        lbl_diff.pack(anchor="w", pady=(0, 8))

        def _calc_diff(e=None):
            try:
                act = float(ent_actual.get().strip() or "0")
                diff = act - exp_drawer
                if diff < 0:
                    lbl_diff.configure(text=f"Selisih Kurang: -{format_rupiah(abs(diff))}", fg=COLOR_RED)
                elif diff > 0:
                    lbl_diff.configure(text=f"Selisih Lebih: +{format_rupiah(diff)}", fg=COLOR_YELLOW)
                else:
                    lbl_diff.configure(text="Sesuai (Rp 0)", fg=COLOR_GREEN)
            except ValueError:
                pass

        ent_actual.bind("<KeyRelease>", _calc_diff)

        tk.Label(card, text="Catatan Selisih (Opsional)", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#ffffff").pack(anchor="w", pady=(0, 4))
        ent_note = tk.Entry(card, font=(FONT_NAME, 10), bg="#f8fafc", fg="#0f172a", relief="solid", bd=1, highlightthickness=1, highlightcolor="#0284c7")
        ent_note.pack(fill="x", pady=(0, 6), ipady=4)

        lbl_loading = tk.Label(card, text="", font=(FONT_NAME, 9, "bold"), fg=COLOR_YELLOW, bg="#ffffff")
        lbl_loading.pack(anchor="w", pady=(2, 0))

        def _submit_close():
            try:
                act = float(ent_actual.get().strip())
                notes = ent_note.get().strip()
            except Exception as e:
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
                        end_time=x_data.get("closing_time") or format_datetime_id(),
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

FONT_NAME = "Segoe UI"
