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
    format_rupiah, center_window, attach_focus_lifecycle, set_entry_state
)
from desktop.api_client import api_client, run_in_background
from desktop.config import client_config
from desktop.views.receipt_dialog import ReceiptDialog, format_x_report_text

class ShiftView(tk.Frame):
    def __init__(self, parent, main_app):
        super().__init__(parent, bg=BG_MAIN)
        self.main_app = main_app
        self._build_ui()

    def _build_ui(self):
        container = tk.Frame(self, bg=BG_MAIN, padx=18, pady=15)
        container.pack(fill="both", expand=True)

        # --- TOP SECTION: ACTIVE SHIFT CARD ---
        self.active_frame = ctk.CTkFrame(container, fg_color=BG_SURFACE, corner_radius=10, border_width=1, border_color="#334155")
        self.active_frame.pack(fill="x", pady=(0, 15))

        top_bar = ctk.CTkFrame(self.active_frame, fg_color="transparent")
        top_bar.pack(fill="x", padx=18, pady=(12, 6))

        tk.Label(top_bar, text="STATUS SESI SHIFT KASIR AKTIF (X-REPORT LIVE)", font=(FONT_NAME, 11, "bold"), fg=COLOR_CYAN, bg=BG_SURFACE).pack(anchor="w")

        self.lbl_shift_status = tk.Label(top_bar, text="Memeriksa status shift...", font=(FONT_NAME, 14, "bold"), fg=COLOR_YELLOW, bg=BG_SURFACE)
        self.lbl_shift_status.pack(anchor="w", pady=(4, 0))

        # Metrics Grid
        self.metrics_frame = tk.Frame(self.active_frame, bg=BG_SURFACE)
        self.metrics_frame.pack(fill="x", padx=18, pady=(4, 12))

        self.cards = {}
        metric_configs = [
            ("No. Shift & Station", "lbl_no", "#38bdf8"),
            ("Modal Awal (Float)", "lbl_float", "#ffffff"),
            ("Total Omset Shift", "lbl_sales", COLOR_GREEN),
            ("Ekspektasi Uang di Laci", "lbl_drawer", COLOR_YELLOW),
            ("Penerimaan Tunai", "lbl_cash", "#ffffff"),
            ("Penerimaan QRIS", "lbl_qris", "#38bdf8"),
            ("Penerimaan EDC", "lbl_edc", "#ffffff"),
            ("Cash Drop / Paid Out", "lbl_drops", COLOR_RED),
        ]

        for i, (title, key, color) in enumerate(metric_configs):
            box = ctk.CTkFrame(self.metrics_frame, fg_color=BG_INPUT, corner_radius=6, border_width=1, border_color="#334155")
            row, col = divmod(i, 4)
            box.grid(row=row, column=col, padx=3, pady=3, sticky="nsew")

            tk.Label(box, text=title, font=FONT_SMALL, fg=TEXT_MUTED, bg=BG_INPUT).pack(anchor="w", padx=8, pady=(6, 0))
            lbl_val = tk.Label(box, text="-", font=(FONT_NAME, 11, "bold"), fg=color, bg=BG_INPUT)
            lbl_val.pack(anchor="w", padx=8, pady=(2, 6))
            self.cards[key] = lbl_val

        for c in range(4):
            self.metrics_frame.columnconfigure(c, weight=1)

        # Action Buttons Row
        self.action_btn_frame = ctk.CTkFrame(self.active_frame, fg_color="transparent")
        self.action_btn_frame.pack(fill="x", padx=18, pady=(0, 15))

        self.btn_open_shift = ctk.CTkButton(
            self.action_btn_frame, text="➕ BUKA SHIFT KASIR BARU", font=(FONT_NAME, 11, "bold"),
            fg_color=COLOR_GREEN, hover_color=COLOR_GREEN_HOVER, text_color="white",
            corner_radius=8, height=38, cursor="hand2", command=self.open_shift_dialog
        )

        self.btn_cash_mov = ctk.CTkButton(
            self.action_btn_frame, text="💸 CATAT CASH DROP / PAID OUT", font=(FONT_NAME, 11, "bold"),
            fg_color=COLOR_YELLOW, hover_color=COLOR_YELLOW_HOVER, text_color=BG_MAIN,
            corner_radius=8, height=38, cursor="hand2", command=self.open_cash_movement_dialog
        )

        self.btn_close_shift = ctk.CTkButton(
            self.action_btn_frame, text="🔒 TUTUP SHIFT (X-REPORT)", font=(FONT_NAME, 11, "bold"),
            fg_color=COLOR_RED, hover_color=COLOR_RED_HOVER, text_color="white",
            corner_radius=8, height=38, cursor="hand2", command=self.open_close_shift_dialog
        )

        # --- BOTTOM SECTION: SHIFT HISTORY ---
        history_card = ctk.CTkFrame(container, fg_color=BG_SURFACE, corner_radius=10, border_width=1, border_color="#334155")
        history_card.pack(fill="both", expand=True)

        hist_head = ctk.CTkFrame(history_card, fg_color="transparent")
        hist_head.pack(fill="x", padx=18, pady=(12, 6))

        tk.Label(hist_head, text="RIWAYAT SHIFT KASIR TOKO", font=(FONT_NAME, 11, "bold"), fg=COLOR_CYAN, bg=BG_SURFACE_CARD).pack(side="left")

        btn_view_x = ctk.CTkButton(
            hist_head, text="📑 Cetak X-Report Shift", font=(FONT_NAME, 10, "bold"),
            fg_color=BG_INPUT_MUTED, hover_color="#cbd5e1", text_color=TEXT_PRIMARY,
            border_width=1, border_color=BORDER_DEFAULT,
            corner_radius=6, height=28, cursor="hand2", command=self._view_selected_x_report
        )
        btn_view_x.pack(side="right")

        table_box = tk.Frame(history_card, bg=BG_SURFACE_CARD)
        table_box.pack(fill="both", expand=True, padx=18, pady=(0, 4))

        cols = ("no", "shift_num", "station", "cashier", "start", "end", "total_sales", "status")
        self.tree_history = ttk.Treeview(table_box, columns=cols, show="headings", selectmode="browse", height=10)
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

        from desktop.views.pagination_helper import TablePaginator
        self.paginator = TablePaginator(history_card, self._render_history, page_size=15, bg=BG_SURFACE_CARD, fg=TEXT_PRIMARY)
        self.paginator.pack(fill="x", side="bottom", padx=18, pady=(0, 8))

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

            self.btn_cash_mov.pack(side="left", padx=(0, 10))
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
            ))

    # --- DIALOGS ---
    def open_shift_dialog(self):
        dlg = ctk.CTkToplevel(self)
        dlg.title("Buka Shift Kasir Baru")
        dlg.configure(fg_color=BG_MAIN)
        dlg.transient(self)
        dlg.grab_set()

        header_box = ctk.CTkFrame(dlg, fg_color=BG_SURFACE_CARD, corner_radius=0)
        header_box.pack(fill="x")
        tk.Label(header_box, text="BUKA SESI SHIFT KASIR", font=(FONT_NAME, 13, "bold"), fg=COLOR_PRIMARY, bg=BG_SURFACE_CARD).pack(pady=12)

        frame = ctk.CTkFrame(dlg, fg_color=BG_SURFACE_CARD, corner_radius=10, border_width=1, border_color=BORDER_DEFAULT)
        frame.pack(fill="both", expand=True, padx=20, pady=15)

        tk.Label(frame, text="Nama / Nomor Shift *:", font=(FONT_NAME, 10, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(anchor="w", padx=15, pady=(15, 4))
        cb_shift = ttk.Combobox(frame, values=["Shift 1 (Pagi)", "Shift 2 (Siang-Malam)", "Shift 3 (Malam)"], state="readonly")
        cb_shift.current(0)
        cb_shift.pack(fill="x", padx=15, pady=(0, 10), ipady=3)

        tk.Label(frame, text="Station Register *:", font=(FONT_NAME, 10, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(anchor="w", padx=15, pady=(0, 4))
        ent_reg = ctk.CTkEntry(frame, font=(FONT_NAME, 11), fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, border_color=BORDER_DEFAULT, corner_radius=6, height=34)
        ent_reg.insert(0, client_config.get("station_id", "POS-01"))
        ent_reg.pack(fill="x", padx=15, pady=(0, 10))
        attach_focus_lifecycle(ent_reg)

        tk.Label(frame, text="Modal Awal / Float Kasir (Rp) *:", font=(FONT_NAME, 10, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(anchor="w", padx=15, pady=(0, 4))
        ent_float = ctk.CTkEntry(frame, font=(FONT_NAME, 14, "bold"), fg_color=BG_INPUT_FIELD, text_color=COLOR_GREEN, border_color=BORDER_DEFAULT, corner_radius=6, height=38)
        ent_float.insert(0, "200000")
        ent_float.pack(fill="x", padx=15, pady=(0, 10))
        attach_focus_lifecycle(ent_float)

        tk.Label(frame, text="* Wajib diisi saat membuka shift kasir", font=(FONT_NAME, 9), fg=TEXT_MUTED, bg=BG_SURFACE_CARD).pack(anchor="w", padx=15, pady=(0, 8))

        lbl_loading = tk.Label(frame, text="", font=(FONT_NAME, 9, "bold"), fg=COLOR_YELLOW, bg=BG_SURFACE_CARD)
        progress = ttk.Progressbar(frame, mode="indeterminate")

        btn_start = ctk.CTkButton(
            frame, text="MULAI BUKA SHIFT ->", font=(FONT_NAME, 11, "bold"),
            fg_color=COLOR_GREEN, hover_color=COLOR_GREEN_HOVER, text_color=TEXT_ON_DARK,
            corner_radius=8, height=40, cursor="hand2"
        )
        btn_start.pack(fill="x", padx=15, pady=(0, 15))

        def _submit():
            try:
                val_float = float(ent_float.get().strip())
                sh_num = cb_shift.get()
                reg_no = ent_reg.get().strip()
            except Exception as e:
                messagebox.showerror("Gagal", "Nominal modal awal harus berupa angka!", parent=dlg)
                return

            btn_start.configure(state="disabled", text="⏳ Membuka Shift Kasir...")
            cb_shift.configure(state="disabled")
            ent_reg.configure(state="disabled")
            ent_float.configure(state="disabled")
            lbl_loading.configure(text="Sedang mendaftarkan sesi shift kasir baru...")
            lbl_loading.pack(fill="x", padx=15, pady=(0, 4), before=btn_start)
            progress.pack(fill="x", padx=15, pady=(0, 10), before=btn_start)
            progress.start(10)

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
                progress.stop()
                messagebox.showinfo("Sukses", "Shift kasir berhasil dibuka!", parent=dlg)
                dlg.destroy()
                self.main_app.refresh_active_shift()
                self.main_app.switch_to_tab("pos")

            def _on_err(err):
                if not dlg.winfo_exists():
                    return
                progress.stop()
                progress.pack_forget()
                lbl_loading.pack_forget()
                btn_start.configure(state="normal", text="MULAI BUKA SHIFT ->")
                cb_shift.configure(state="readonly")
                ent_reg.configure(state="normal")
                ent_float.configure(state="normal")
                messagebox.showerror("Gagal", str(err), parent=dlg)

            run_in_background(_task, on_done=_on_done, on_error=_on_err, root=dlg)

        btn_start.configure(command=_submit)
        center_window(dlg, 440, 440, self.winfo_toplevel())

    def open_cash_movement_dialog(self):
        shift = self.main_app.active_shift
        if not shift:
            return

        dlg = ctk.CTkToplevel(self)
        dlg.title("Catat Arus Kas Kasir")
        dlg.configure(fg_color=BG_MAIN)
        dlg.transient(self)
        dlg.grab_set()

        header_box = ctk.CTkFrame(dlg, fg_color=BG_SURFACE_CARD, corner_radius=0)
        header_box.pack(fill="x")
        tk.Label(header_box, text="PENCATATAN ARUS KAS KASIR", font=(FONT_NAME, 13, "bold"), fg=COLOR_YELLOW, bg=BG_SURFACE_CARD).pack(pady=12)

        frame = ctk.CTkFrame(dlg, fg_color=BG_SURFACE_CARD, corner_radius=10, border_width=1, border_color=BORDER_DEFAULT)
        frame.pack(fill="both", expand=True, padx=20, pady=15)

        tk.Label(frame, text="Jenis Mutasi Kas *:", font=(FONT_NAME, 10, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(anchor="w", padx=15, pady=(15, 4))
        cb_type = ttk.Combobox(frame, values=[
            "CASH_DROP (Setoran ke brankas)",
            "PAID_OUT (Pengeluaran kas kecil / operasional)",
            "FLOAT_ADD (Tambah modal kasir)"
        ], state="readonly")
        cb_type.current(0)
        cb_type.pack(fill="x", padx=15, pady=(0, 10), ipady=3)

        tk.Label(frame, text="Nominal Uang (Rp) *:", font=(FONT_NAME, 10, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(anchor="w", padx=15, pady=(0, 4))
        ent_amt = ctk.CTkEntry(frame, font=(FONT_NAME, 14, "bold"), fg_color=BG_INPUT_FIELD, text_color=COLOR_YELLOW, border_color=BORDER_DEFAULT, corner_radius=6, height=38)
        ent_amt.pack(fill="x", padx=15, pady=(0, 10))
        attach_focus_lifecycle(ent_amt)

        tk.Label(frame, text="Catatan / Keperluan:", font=(FONT_NAME, 10, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(anchor="w", padx=15, pady=(0, 4))
        ent_notes = ctk.CTkEntry(frame, font=(FONT_NAME, 11), fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, border_color=BORDER_DEFAULT, corner_radius=6, height=34)
        ent_notes.pack(fill="x", padx=15, pady=(0, 15))
        attach_focus_lifecycle(ent_notes)

        lbl_loading = tk.Label(frame, text="", font=(FONT_NAME, 9, "bold"), fg=COLOR_YELLOW, bg=BG_SURFACE_CARD)
        progress = ttk.Progressbar(frame, mode="indeterminate")

        btn_save = ctk.CTkButton(
            frame, text="SIMPAN MUTASI KAS ->", font=(FONT_NAME, 11, "bold"),
            fg_color=COLOR_YELLOW, hover_color=COLOR_YELLOW_HOVER, text_color=TEXT_ON_DARK,
            corner_radius=8, height=40, cursor="hand2"
        )
        btn_save.pack(fill="x", padx=15, pady=(0, 15))

        def _submit_cash_move():
            try:
                amt = float(ent_amt.get().strip())
                mov_type = cb_type.get().split()[0]
                notes = ent_notes.get().strip()
            except Exception as e:
                messagebox.showerror("Gagal", "Nominal mutasi harus berupa angka!", parent=dlg)
                return

            btn_save.configure(state="disabled", text="⏳ Mencatat Mutasi...")
            cb_type.configure(state="disabled")
            ent_amt.configure(state="disabled")
            ent_notes.configure(state="disabled")
            lbl_loading.configure(text="Sedang mencatat arus kas ke database...")
            lbl_loading.pack(fill="x", padx=15, pady=(0, 4), before=btn_save)
            progress.pack(fill="x", padx=15, pady=(0, 10), before=btn_save)
            progress.start(10)

            def _task():
                return api_client.record_cash_movement(shift["id"], mov_type, amt, notes)

            def _on_done(res):
                if not dlg.winfo_exists():
                    return
                progress.stop()
                messagebox.showinfo("Sukses", f"Mutasi kas {mov_type} sebesar {format_rupiah(amt)} berhasil dicatat!", parent=dlg)
                dlg.destroy()
                self.main_app.refresh_active_shift()

            def _on_err(err):
                if not dlg.winfo_exists():
                    return
                progress.stop()
                progress.pack_forget()
                lbl_loading.pack_forget()
                btn_save.configure(state="normal", text="SIMPAN MUTASI KAS ->")
                cb_type.configure(state="readonly")
                ent_amt.configure(state="normal")
                ent_notes.configure(state="normal")
                messagebox.showerror("Gagal", str(err), parent=dlg)

            run_in_background(_task, on_done=_on_done, on_error=_on_err, root=dlg)

        btn_save.configure(command=_submit_cash_move)
        center_window(dlg, 440, 430, self.winfo_toplevel())

    def open_close_shift_dialog(self):
        shift = self.main_app.active_shift
        if not shift:
            return

        dlg = ctk.CTkToplevel(self)
        dlg.title("Tutup Shift Kasir (X-Report)")
        dlg.configure(fg_color=BG_MAIN)
        dlg.transient(self)
        dlg.grab_set()

        header_box = ctk.CTkFrame(dlg, fg_color=BG_SURFACE_CARD, corner_radius=0)
        header_box.pack(fill="x")
        tk.Label(header_box, text="TUTUP SHIFT & REKONSILIASI X-REPORT", font=(FONT_NAME, 13, "bold"), fg=COLOR_RED, bg=BG_SURFACE_CARD).pack(pady=12)

        frame = ctk.CTkFrame(dlg, fg_color=BG_SURFACE_CARD, corner_radius=10, border_width=1, border_color=BORDER_DEFAULT)
        frame.pack(fill="both", expand=True, padx=20, pady=15)

        exp_box = ctk.CTkFrame(frame, fg_color=BG_INPUT_MUTED, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        exp_box.pack(fill="x", padx=15, pady=(15, 10))
        tk.Label(exp_box, text="Ekspektasi Uang di Laci Kasir:", font=FONT_SMALL, fg=TEXT_MUTED, bg=BG_INPUT_MUTED).pack(anchor="w", padx=12, pady=(8, 2))
        tk.Label(exp_box, text=format_rupiah(shift["expected_cash_drawer"]), font=(FONT_NAME, 14, "bold"), fg=COLOR_PRIMARY, bg=BG_INPUT_MUTED).pack(anchor="w", padx=12, pady=(0, 8))

        tk.Label(frame, text="Jumlah Fisik Uang Dihitung (Rp) *:", font=(FONT_NAME, 10, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(anchor="w", padx=15, pady=(0, 4))
        ent_actual = ctk.CTkEntry(frame, font=(FONT_NAME, 15, "bold"), fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, border_color=BORDER_DEFAULT, corner_radius=6, height=38)
        ent_actual.insert(0, str(int(shift["expected_cash_drawer"])))
        ent_actual.pack(fill="x", padx=15, pady=(0, 6))
        attach_focus_lifecycle(ent_actual)

        lbl_diff = tk.Label(frame, text="Selisih: Rp 0", font=(FONT_NAME, 10, "bold"), fg=COLOR_GREEN, bg=BG_SURFACE_CARD)
        lbl_diff.pack(anchor="w", padx=15, pady=(0, 8))

        def _calc_diff(e=None):
            try:
                act = float(ent_actual.get().strip() or "0")
                diff = act - shift["expected_cash_drawer"]
                if diff < 0:
                    lbl_diff.configure(text=f"Selisih Kurang: -{format_rupiah(abs(diff))}", fg=COLOR_RED)
                elif diff > 0:
                    lbl_diff.configure(text=f"Selisih Lebih: +{format_rupiah(diff)}", fg=COLOR_YELLOW)
                else:
                    lbl_diff.configure(text="Sesuai (Rp 0)", fg=COLOR_GREEN)
            except ValueError:
                pass

        ent_actual.bind("<KeyRelease>", _calc_diff)

        tk.Label(frame, text="Catatan Selisih (Opsional):", font=(FONT_NAME, 10, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(anchor="w", padx=15, pady=(0, 4))
        ent_note = ctk.CTkEntry(frame, font=(FONT_NAME, 11), fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, border_color=BORDER_DEFAULT, corner_radius=6, height=34)
        ent_note.pack(fill="x", padx=15, pady=(0, 15))
        attach_focus_lifecycle(ent_note)

        lbl_loading = tk.Label(frame, text="", font=(FONT_NAME, 9, "bold"), fg=COLOR_YELLOW, bg=BG_SURFACE_CARD)
        progress = ttk.Progressbar(frame, mode="indeterminate")

        btn_close = ctk.CTkButton(
            frame, text="TUTUP SHIFT & CETAK X-REPORT ->", font=(FONT_NAME, 11, "bold"),
            fg_color=COLOR_RED, hover_color=COLOR_RED_HOVER, text_color=TEXT_ON_DARK,
            corner_radius=8, height=40, cursor="hand2"
        )
        btn_close.pack(fill="x", padx=15, pady=(0, 15))

        def _submit_close():
            try:
                act = float(ent_actual.get().strip())
                notes = ent_note.get().strip()
            except Exception as e:
                messagebox.showerror("Gagal", "Nominal fisik uang harus berupa angka!", parent=dlg)
                return

            btn_close.configure(state="disabled", text="⏳ Menutup Shift Kasir...")
            ent_actual.configure(state="disabled")
            ent_note.configure(state="disabled")
            lbl_loading.configure(text="Sedang menutup sesi shift dan merekap X-Report...")
            lbl_loading.pack(fill="x", padx=15, pady=(0, 4), before=btn_close)
            progress.pack(fill="x", padx=15, pady=(0, 10), before=btn_close)
            progress.start(10)

            def _task():
                return api_client.close_shift(shift["id"], act, notes)

            def _on_done(res):
                if not dlg.winfo_exists():
                    return
                progress.stop()
                dlg.destroy()
                self.main_app.refresh_active_shift()

                x_data = res.get("x_report", {})
                x_txt = format_x_report_text(x_data)
                ReceiptDialog(self, f"X-Report Shift #{shift['shift_number']}", x_txt)

            def _on_err(err):
                if not dlg.winfo_exists():
                    return
                progress.stop()
                progress.pack_forget()
                lbl_loading.pack_forget()
                btn_close.configure(state="normal", text="TUTUP SHIFT & CETAK X-REPORT ->")
                ent_actual.configure(state="normal")
                ent_note.configure(state="normal")
                messagebox.showerror("Gagal", str(err), parent=dlg)

            run_in_background(_task, on_done=_on_done, on_error=_on_err, root=dlg)

        btn_close.configure(command=_submit_close)
        center_window(dlg, 460, 480, self.winfo_toplevel())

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
