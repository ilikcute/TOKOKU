import tkinter as tk
from tkinter import ttk, messagebox
import customtkinter as ctk
from datetime import date, datetime, timedelta
from desktop.styles import (
    BG_MAIN, BG_SURFACE, BG_CARD, BG_INPUT, BG_SURFACE_CARD, BG_INPUT_FIELD, BG_INPUT_MUTED,
    TEXT_PRIMARY, TEXT_SECONDARY, TEXT_MUTED, TEXT_PLACEHOLDER, TEXT_ON_DARK,
    BORDER_DEFAULT, BORDER_FOCUS,
    COLOR_BLUE, COLOR_CYAN, COLOR_GREEN, COLOR_YELLOW, COLOR_RED, COLOR_RED_HOVER,
    FONT_NAME, FONT_TITLE, FONT_SUBTITLE, FONT_BOLD, FONT_REGULAR, FONT_SMALL,
    format_rupiah, attach_focus_lifecycle, set_entry_state, center_window
)
from desktop.api_client import api_client, run_in_background
from desktop.config import client_config
from desktop.views.receipt_dialog import (
    ReceiptDialog, format_x_report_text, format_z_report_text, format_eom_report_text
)
from desktop.views.button_helper import (
    UIButton, create_btn_primary, create_btn_success, create_btn_danger,
    create_btn_secondary, create_btn_warning, create_btn_outline
)
from desktop.views.pagination_helper import TablePaginator


class PeriodClosingView(tk.Frame):
    """
    Pusat Penutupan Periode & Tutup Buku Terpadu (Unified Period Closing Center):
    1. Tutup Shift Kasir (X-Report)
    2. Tutup Hari (End of Day / EOD / Z-Report)
    3. Tutup Bulan (End of Month / EOM Report)
    4. Arsip Riwayat & Cetak Ulang Laporan Tutup Periode
    """
    def __init__(self, parent, main_app):
        super().__init__(parent, bg=BG_MAIN)
        self.main_app = main_app
        self.current_tab = "eod"  # "shift", "eod", "eom", "archive"

        self.shift_data = None
        self.daily_history = []
        self.monthly_history = []
        self.archive_submode = "DAILY"  # "DAILY", "MONTHLY", "SHIFT"

        self._build_ui()

    def _build_ui(self):
        container = tk.Frame(self, bg=BG_MAIN, padx=18, pady=12)
        container.pack(fill="both", expand=True)

        # 1. Header Banner
        header_card = ctk.CTkFrame(container, fg_color=BG_SURFACE_CARD, corner_radius=10, border_width=1, border_color=BORDER_DEFAULT)
        header_card.pack(fill="x", pady=(0, 10))

        head_inner = tk.Frame(header_card, bg=BG_SURFACE_CARD, padx=16, pady=10)
        head_inner.pack(fill="x")

        lbl_badge = tk.Label(
            head_inner, text="📅", font=(FONT_NAME, 16),
            bg="#0284c7", fg="#ffffff", width=2, height=1, relief="solid", bd=1
        )
        lbl_badge.pack(side="left", padx=(0, 12))

        t_box = tk.Frame(head_inner, bg=BG_SURFACE_CARD)
        t_box.pack(side="left", fill="y")

        tk.Label(
            t_box, text="Pusat Penutupan Periode & Tutup Buku (Period Closing Center)",
            font=(FONT_NAME, 13, "bold"), fg=COLOR_CYAN, bg=BG_SURFACE_CARD
        ).pack(anchor="w")

        tk.Label(
            t_box, text="Alur Operasional Terpadu: Tutup Shift Kasir (X-Report) ➔ Tutup Hari (EOD / Z-Report) ➔ Tutup Bulan (EOM Report)",
            font=(FONT_NAME, 9), fg=TEXT_MUTED, bg=BG_SURFACE_CARD
        ).pack(anchor="w")

        # 2. Segmented Navigation Tabs
        nav_card = ctk.CTkFrame(container, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        nav_card.pack(fill="x", pady=(0, 10))

        nav_inner = tk.Frame(nav_card, bg=BG_SURFACE_CARD, padx=8, pady=6)
        nav_inner.pack(fill="x")

        self.btn_tab_shift = tk.Button(
            nav_inner, text="⏱️ 1. Tutup Shift Kasir", font=(FONT_NAME, 9, "bold"),
            bg="#334155", fg="#ffffff", relief="flat", cursor="hand2", padx=14, pady=5,
            command=lambda: self.switch_closing_tab("shift")
        )
        self.btn_tab_shift.pack(side="left", padx=3)

        self.btn_tab_eod = tk.Button(
            nav_inner, text="📊 2. Tutup Hari (EOD / Z-Report)", font=(FONT_NAME, 9, "bold"),
            bg="#0284c7", fg="#ffffff", relief="flat", cursor="hand2", padx=14, pady=5,
            command=lambda: self.switch_closing_tab("eod")
        )
        self.btn_tab_eod.pack(side="left", padx=3)

        self.btn_tab_eom = tk.Button(
            nav_inner, text="🗓️ 3. Tutup Bulan (Month End / EOM)", font=(FONT_NAME, 9, "bold"),
            bg="#334155", fg="#ffffff", relief="flat", cursor="hand2", padx=14, pady=5,
            command=lambda: self.switch_closing_tab("eom")
        )
        self.btn_tab_eom.pack(side="left", padx=3)

        self.btn_tab_arch = tk.Button(
            nav_inner, text="📑 4. Arsip Laporan & Riwayat", font=(FONT_NAME, 9, "bold"),
            bg="#334155", fg="#ffffff", relief="flat", cursor="hand2", padx=14, pady=5,
            command=lambda: self.switch_closing_tab("archive")
        )
        self.btn_tab_arch.pack(side="left", padx=3)

        # 3. Content Body Frame
        self.body_frame = tk.Frame(container, bg=BG_MAIN)
        self.body_frame.pack(fill="both", expand=True)

        # Initialize sub-views
        self._build_tab_shift()
        self._build_tab_eod()
        self._build_tab_eom()
        self._build_tab_archive()

        self.switch_closing_tab("eod")

    def switch_closing_tab(self, tab_key):
        self.current_tab = tab_key
        # Update tab button styles
        for key, btn in [("shift", self.btn_tab_shift), ("eod", self.btn_tab_eod), ("eom", self.btn_tab_eom), ("archive", self.btn_tab_arch)]:
            if key == tab_key:
                btn.configure(bg="#0284c7", fg="#ffffff")
            else:
                btn.configure(bg="#334155", fg="#94a3b8")

        # Hide all tab frames
        self.frame_shift.pack_forget()
        self.frame_eod.pack_forget()
        self.frame_eom.pack_forget()
        self.frame_archive.pack_forget()

        # Show target frame
        if tab_key == "shift":
            self.frame_shift.pack(fill="both", expand=True)
            self._load_shift_data()
        elif tab_key == "eod":
            self.frame_eod.pack(fill="both", expand=True)
            self._load_eod_data()
        elif tab_key == "eom":
            self.frame_eom.pack(fill="both", expand=True)
            self._load_eom_data()
        elif tab_key == "archive":
            self.frame_archive.pack(fill="both", expand=True)
            self._load_archive_data()

    # =========================================================================
    # TAB 1: TUTUP SHIFT KASIR
    # =========================================================================
    def _build_tab_shift(self):
        self.frame_shift = tk.Frame(self.body_frame, bg=BG_MAIN)

        card = ctk.CTkFrame(self.frame_shift, fg_color=BG_SURFACE_CARD, corner_radius=10, border_width=1, border_color=BORDER_DEFAULT)
        card.pack(fill="both", expand=True)

        tk.Label(card, text="PENGESAHAN & PENUTUPAN SESI SHIFT KASIR (X-REPORT)", font=(FONT_NAME, 12, "bold"), fg="#f59e0b", bg=BG_SURFACE_CARD).pack(anchor="w", padx=18, pady=(14, 4))
        tk.Label(card, text="Hitung uang kas fisik aktual di laci register untuk mencocokkan dengan sistem sebelum serah terima kasir:", font=FONT_REGULAR, fg=TEXT_MUTED, bg=BG_SURFACE_CARD).pack(anchor="w", padx=18, pady=(0, 12))

        # Shift Status Banner
        self.shift_info_box = tk.Frame(card, bg="#f8fafc", relief="solid", bd=1, padx=16, pady=12)
        self.shift_info_box.pack(fill="x", padx=18, pady=(0, 15))

        self.lbl_shift_status_txt = tk.Label(
            self.shift_info_box, text="Memeriksa status shift kasir...",
            font=(FONT_NAME, 10), fg="#0f172a", bg="#f8fafc", justify="left"
        )
        self.lbl_shift_status_txt.pack(anchor="w")

        # Input Actual Cash
        f_inp = tk.Frame(card, bg=BG_SURFACE_CARD)
        f_inp.pack(fill="x", padx=18, pady=(0, 15))

        tk.Label(f_inp, text="Uang Fisik Kasir (Rp) *:", font=(FONT_NAME, 10, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left")
        self.ent_shift_cash = ctk.CTkEntry(
            f_inp, font=(FONT_NAME, 12, "bold"), fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY,
            border_color=BORDER_DEFAULT, corner_radius=6, height=34, width=180
        )
        self.ent_shift_cash.pack(side="left", padx=(8, 20))

        tk.Label(f_inp, text="Catatan Shift:", font=(FONT_NAME, 10, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left")
        self.ent_shift_notes = ctk.CTkEntry(
            f_inp, font=(FONT_NAME, 11), fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY,
            border_color=BORDER_DEFAULT, corner_radius=6, height=34, width=280
        )
        self.ent_shift_notes.insert(0, "Tutup shift kasir reguler")
        self.ent_shift_notes.pack(side="left", padx=(8, 20))

        self.btn_close_shift = create_btn_warning(
            f_inp, text="🔒 Tutup Shift & Cetak X-Report", command=self._do_close_shift
        )
        self.btn_close_shift.pack(side="right")

    def _load_shift_data(self):
        station_id = client_config.get("station_id", "POS-01")

        def _task():
            return api_client.get_active_shift(register_no=station_id)

        def _on_done(res):
            if not self.winfo_exists():
                return
            shift = res.get("shift") if res and isinstance(res, dict) and res.get("has_active_shift") else None
            self.shift_data = shift
            if shift and shift.get("id"):
                txt = (
                    f"🟢 SESI SHIFT AKTIF: {shift.get('shift_number')} ({shift.get('register_no')})\n"
                    f"• Kasir Bertugas : {shift.get('user_name', shift.get('cashier_name', '-'))}\n"
                    f"• Waktu Buka     : {str(shift.get('start_time', '-'))[:19]}\n"
                    f"• Modal Awal Kas : {format_rupiah(shift.get('initial_cash_float', 0))}\n"
                    f"• Penjualan Cash : {format_rupiah(shift.get('total_cash_sales', 0))} | Non-Cash: {format_rupiah(shift.get('total_non_cash_sales', 0))}"
                )
                self.lbl_shift_status_txt.configure(text=txt, fg="#15803d")
                self.btn_close_shift.configure(state="normal")
            else:
                self.lbl_shift_status_txt.configure(
                    text="🟠 Tidak ada sesi shift kasir yang sedang aktif di terminal ini.\nBuka shift baru di menu Penjualan / Shift View.",
                    fg="#b45309"
                )
                self.btn_close_shift.configure(state="disabled")

        def _on_err(err):
            if not self.winfo_exists():
                return
            self.lbl_shift_status_txt.configure(text=f"Error memuat status shift: {err}", fg="#dc2626")

        run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)

    def _do_close_shift(self):
        if not self.shift_data or not self.shift_data.get("id"):
            messagebox.showwarning("Shift", "Tidak ada sesi shift aktif untuk ditutup.", parent=self)
            return

        cash_str = self.ent_shift_cash.get().strip().replace(".", "").replace(",", "")
        if not cash_str:
            messagebox.showwarning("Input Kas", "Harap masukkan total uang kas fisik aktual di laci register!", parent=self)
            return
        try:
            actual_cash = float(cash_str)
        except ValueError:
            messagebox.showerror("Error", "Nilai uang kas fisik tidak valid!", parent=self)
            return

        notes = self.ent_shift_notes.get().strip()
        shift_id = self.shift_data["id"]

        if not messagebox.askyesno(
            "Konfirmasi Tutup Shift",
            f"Yakin ingin menutup sesi shift #{self.shift_data.get('shift_number')}?\n\n"
            f"Kas Fisik Aktual: {format_rupiah(actual_cash)}\n\nSistem akan mencetak X-Report.",
            parent=self
        ):
            return

        def _task():
            return api_client.close_shift(shift_id=shift_id, actual_cash=actual_cash, discrepancy_note=notes)

        def _on_done(res):
            if not self.winfo_exists():
                return
            messagebox.showinfo("Shift Ditutup", res.get("message", "Shift kasir berhasil ditutup!"), parent=self)
            self._load_shift_data()
            self.main_app.refresh_active_shift()

            x_data = res.get("x_report", {})
            x_txt = format_x_report_text(x_data)
            ReceiptDialog(self, "Laporan Resmi X-Report (Tutup Shift)", x_txt)

        def _on_err(err):
            if not self.winfo_exists():
                return
            messagebox.showerror("Gagal Tutup Shift", str(err), parent=self)

        run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)

    # =========================================================================
    # TAB 2: TUTUP HARI (EOD / Z-REPORT)
    # =========================================================================
    def _build_tab_eod(self):
        self.frame_eod = tk.Frame(self.body_frame, bg=BG_MAIN)

        card = ctk.CTkFrame(self.frame_eod, fg_color=BG_SURFACE_CARD, corner_radius=10, border_width=1, border_color=BORDER_DEFAULT)
        card.pack(fill="both", expand=True)

        tk.Label(card, text="EKSEKUSI TUTUP HARI / CLOSE THE DAY (Z-REPORT)", font=(FONT_NAME, 12, "bold"), fg=COLOR_RED, bg=BG_SURFACE_CARD).pack(anchor="w", padx=18, pady=(14, 4))
        tk.Label(card, text="Konsolidasi harian seluruh shift kasir dan penguncian permanen transaksi hari ini (Data Locking):", font=FONT_REGULAR, fg=TEXT_MUTED, bg=BG_SURFACE_CARD).pack(anchor="w", padx=18, pady=(0, 12))

        input_row = tk.Frame(card, bg=BG_SURFACE_CARD)
        input_row.pack(fill="x", padx=18, pady=(0, 15))

        tk.Label(input_row, text="Tanggal Tutup Hari *:", font=(FONT_NAME, 10, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left")
        self.ent_eod_date = ctk.CTkEntry(
            input_row, font=(FONT_NAME, 11, "bold"), fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY,
            border_color=BORDER_DEFAULT, corner_radius=6, height=32, width=120
        )
        self.ent_eod_date.insert(0, date.today().strftime("%Y-%m-%d"))
        self.ent_eod_date.pack(side="left", padx=(8, 20))

        tk.Label(input_row, text="Catatan Supervisor:", font=(FONT_NAME, 10, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left")
        self.ent_eod_notes = ctk.CTkEntry(
            input_row, font=(FONT_NAME, 11), fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY,
            border_color=BORDER_DEFAULT, corner_radius=6, height=32, width=240
        )
        self.ent_eod_notes.insert(0, "Tutup buku kasir harian")
        self.ent_eod_notes.pack(side="left", padx=(8, 20))

        self.btn_eod_exec = create_btn_danger(
            input_row, text="🔒 Eksekusi Tutup Hari", command=self._do_close_the_day
        )
        self.btn_eod_exec.pack(side="right")

        self.lbl_eod_info = tk.Label(card, text="", font=(FONT_NAME, 9, "bold"), fg=COLOR_YELLOW, bg=BG_SURFACE_CARD)
        self.progress_eod = ttk.Progressbar(card, mode="indeterminate")

        # Quick Preview of Today's Summary
        self.eod_summary_box = tk.Frame(card, bg="#f8fafc", relief="solid", bd=1, padx=16, pady=12)
        self.eod_summary_box.pack(fill="x", padx=18, pady=(0, 10))
        self.lbl_eod_summary_txt = tk.Label(
            self.eod_summary_box, text="Pastikan seluruh shift kasir pada hari yang akan ditutup telah berstatus CLOSED.",
            font=(FONT_NAME, 9), fg="#334155", bg="#f8fafc", justify="left"
        )
        self.lbl_eod_summary_txt.pack(anchor="w")

    def _load_eod_data(self):
        today_str = date.today().strftime("%Y-%m-%d")
        self.lbl_eod_summary_txt.configure(
            text=f"Siap memproses Tutup Hari untuk tanggal: {self.ent_eod_date.get()}.\n"
                 f"Sistem akan mengompilasi snapshot stok harian (DailyStockBalance) dan menerbitkan Z-Report."
        )

    def _do_close_the_day(self):
        target_date = self.ent_eod_date.get().strip()
        notes = self.ent_eod_notes.get().strip()

        if not messagebox.askyesno(
            "Konfirmasi Tutup Hari",
            f"Anda yakin akan melakukan TUTUP HARI (Close The Day) untuk tanggal {target_date}?\n\n"
            "PERINGATAN: Seluruh shift kasir aktif pada tanggal ini akan ditutup otomatis dan transaksi akan DIKUNCI PERMANEN!",
            parent=self
        ):
            return

        store_id = client_config.get("store_id", 1)
        self.btn_eod_exec.configure(state="disabled", text="⏳ Memproses Tutup Hari...")
        self.lbl_eod_info.configure(text="Sedang merekonsiliasi seluruh shift, mengunci transaksi, dan menyusun snapshot stok...")
        self.lbl_eod_info.pack(fill="x", padx=18, pady=(4, 2))
        self.progress_eod.pack(fill="x", padx=18, pady=(0, 6))
        self.progress_eod.start(10)

        def _task():
            return api_client.close_the_day(store_id=store_id, closing_date=target_date, notes=notes)

        def _on_done(res):
            if not self.winfo_exists():
                return
            self.progress_eod.stop()
            self.progress_eod.pack_forget()
            self.lbl_eod_info.pack_forget()
            self.btn_eod_exec.configure(state="normal", text="🔒 Eksekusi Tutup Hari")

            messagebox.showinfo("Tutup Hari Selesai", res["message"], parent=self)
            self.main_app.refresh_active_shift()

            z_data = res.get("z_report", {})
            z_txt = format_z_report_text(z_data)
            ReceiptDialog(self, "Laporan Resmi Z-Report (Tutup Hari)", z_txt)

        def _on_err(err):
            if not self.winfo_exists():
                return
            self.progress_eod.stop()
            self.progress_eod.pack_forget()
            self.lbl_eod_info.pack_forget()
            self.btn_eod_exec.configure(state="normal", text="🔒 Eksekusi Tutup Hari")
            messagebox.showerror("Gagal Tutup Hari", str(err), parent=self)

        run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)

    # =========================================================================
    # TAB 3: TUTUP BULAN (MONTH END / EOM)
    # =========================================================================
    def _build_tab_eom(self):
        self.frame_eom = tk.Frame(self.body_frame, bg=BG_MAIN)

        card = ctk.CTkFrame(self.frame_eom, fg_color=BG_SURFACE_CARD, corner_radius=10, border_width=1, border_color=BORDER_DEFAULT)
        card.pack(fill="both", expand=True)

        tk.Label(card, text="EKSEKUSI TUTUP BUKU BULANAN / MONTH END (EOM REPORT)", font=(FONT_NAME, 12, "bold"), fg="#8b5cf6", bg=BG_SURFACE_CARD).pack(anchor="w", padx=18, pady=(14, 4))
        tk.Label(card, text="Konsolidasi seluruh laporan harian (Z-Report) dalam bulan berjalan, penguncian saldo persediaan bulanan, dan penerbitan Laporan EOM:", font=FONT_REGULAR, fg=TEXT_MUTED, bg=BG_SURFACE_CARD).pack(anchor="w", padx=18, pady=(0, 12))

        input_row = tk.Frame(card, bg=BG_SURFACE_CARD)
        input_row.pack(fill="x", padx=18, pady=(0, 15))

        tk.Label(input_row, text="Tahun *:", font=(FONT_NAME, 10, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left")
        self.ent_eom_year = ctk.CTkEntry(
            input_row, font=(FONT_NAME, 11, "bold"), fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY,
            border_color=BORDER_DEFAULT, corner_radius=6, height=32, width=80
        )
        self.ent_eom_year.insert(0, str(date.today().year))
        self.ent_eom_year.pack(side="left", padx=(8, 15))

        tk.Label(input_row, text="Bulan (1-12) *:", font=(FONT_NAME, 10, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left")
        self.ent_eom_month = ctk.CTkEntry(
            input_row, font=(FONT_NAME, 11, "bold"), fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY,
            border_color=BORDER_DEFAULT, corner_radius=6, height=32, width=60
        )
        self.ent_eom_month.insert(0, str(date.today().month))
        self.ent_eom_month.pack(side="left", padx=(8, 20))

        tk.Label(input_row, text="Catatan Tutup Bulan:", font=(FONT_NAME, 10, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left")
        self.ent_eom_notes = ctk.CTkEntry(
            input_row, font=(FONT_NAME, 11), fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY,
            border_color=BORDER_DEFAULT, corner_radius=6, height=32, width=220
        )
        self.ent_eom_notes.insert(0, "Tutup buku bulanan toko")
        self.ent_eom_notes.pack(side="left", padx=(8, 20))

        self.btn_eom_exec = create_btn_danger(
            input_row, text="🔒 Eksekusi Tutup Bulan (EOM)", command=self._do_close_the_month
        )
        self.btn_eom_exec.pack(side="right")

        self.lbl_eom_info = tk.Label(card, text="", font=(FONT_NAME, 9, "bold"), fg=COLOR_YELLOW, bg=BG_SURFACE_CARD)
        self.progress_eom = ttk.Progressbar(card, mode="indeterminate")

        # EOM Explanation Box
        self.eom_box = tk.Frame(card, bg="#f5f3ff", relief="solid", bd=1, padx=16, pady=12)
        self.eom_box.pack(fill="x", padx=18, pady=(0, 10))

        txt = (
            "📌 KETENTUAN TUTUP BUKU BULANAN (MONTH END / EOM):\n"
            "1. Pastikan seluruh hari aktif dalam bulan tersebut telah diselesaikan proses TUTUP HARI (EOD / Z-Report).\n"
            "2. Sistem akan mengunci saldo awal & akhir persediaan bulanan (MonthlyStockBalance) untuk audit akuntansi & pajak.\n"
            "3. Laporan Resmi EOM (End of Month Report) akan diterbitkan dan seluruh arsip harian di bulan tersebut dikunci permanen."
        )
        tk.Label(self.eom_box, text=txt, font=(FONT_NAME, 9), fg="#5b21b6", bg="#f5f3ff", justify="left").pack(anchor="w")

    def _load_eom_data(self):
        pass

    def _do_close_the_month(self):
        try:
            yr = int(self.ent_eom_year.get().strip())
            mo = int(self.ent_eom_month.get().strip())
        except ValueError:
            messagebox.showerror("Input Tidak Valid", "Tahun dan bulan harus berupa angka valid!", parent=self)
            return

        notes = self.ent_eom_notes.get().strip()
        store_id = client_config.get("store_id", 1)

        if not messagebox.askyesno(
            "Konfirmasi Tutup Buku Bulanan (EOM)",
            f"Anda yakin akan melakukan TUTUP BUKU BULANAN (Month End) untuk periode {yr}-{mo:02d}?\n\n"
            "Data transaksi harian dan saldo persediaan bulan tersebut akan DIKUNCI PERMANEN!",
            parent=self
        ):
            return

        self.btn_eom_exec.configure(state="disabled", text="⏳ Memproses Tutup Bulan...")
        self.lbl_eom_info.configure(text="Sedang mengkonsolidasi seluruh Z-Report harian dan mengunci snapshot persediaan bulanan...")
        self.lbl_eom_info.pack(fill="x", padx=18, pady=(4, 2))
        self.progress_eom.pack(fill="x", padx=18, pady=(0, 6))
        self.progress_eom.start(10)

        def _task():
            return api_client.close_month(store_id=store_id, year=yr, month=mo, notes=notes)

        def _on_done(res):
            if not self.winfo_exists():
                return
            self.progress_eom.stop()
            self.progress_eom.pack_forget()
            self.lbl_eom_info.pack_forget()
            self.btn_eom_exec.configure(state="normal", text="🔒 Eksekusi Tutup Bulan (EOM)")

            messagebox.showinfo("Tutup Bulan Selesai", res.get("message", "Tutup buku bulanan berhasil diselesaikan!"), parent=self)

            eom_data = res.get("eom_report", {})
            eom_txt = format_eom_report_text(eom_data)
            ReceiptDialog(self, f"Laporan Resmi EOM ({yr}-{mo:02d})", eom_txt)

        def _on_err(err):
            if not self.winfo_exists():
                return
            self.progress_eom.stop()
            self.progress_eom.pack_forget()
            self.lbl_eom_info.pack_forget()
            self.btn_eom_exec.configure(state="normal", text="🔒 Eksekusi Tutup Bulan (EOM)")
            messagebox.showerror("Gagal Tutup Bulan", str(err), parent=self)

        run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)

    # =========================================================================
    # TAB 4: ARSIP LAPORAN & RIWAYAT TUTUP PERIODE
    # =========================================================================
    def _build_tab_archive(self):
        self.frame_archive = tk.Frame(self.body_frame, bg=BG_MAIN)

        card = ctk.CTkFrame(self.frame_archive, fg_color=BG_SURFACE_CARD, corner_radius=10, border_width=1, border_color=BORDER_DEFAULT)
        card.pack(fill="both", expand=True)

        hist_head = ctk.CTkFrame(card, fg_color="transparent")
        hist_head.pack(fill="x", padx=18, pady=(12, 6))

        tk.Label(hist_head, text="PILIH KATEGORI ARSIP LAPORAN:", font=(FONT_NAME, 10, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left", padx=(0, 10))

        self.arch_mode_var = tk.StringVar(value="DAILY")
        tk.Radiobutton(
            hist_head, text="📊 Z-Report Harian", variable=self.arch_mode_var, value="DAILY",
            font=(FONT_NAME, 9, "bold"), bg=BG_SURFACE_CARD, fg="#0284c7", command=self._load_archive_data
        ).pack(side="left", padx=4)

        tk.Radiobutton(
            hist_head, text="⏱️ X-Report Shift", variable=self.arch_mode_var, value="SHIFT",
            font=(FONT_NAME, 9, "bold"), bg=BG_SURFACE_CARD, fg="#f59e0b", command=self._load_archive_data
        ).pack(side="left", padx=4)

        tk.Radiobutton(
            hist_head, text="🗓️ EOM Report Bulanan", variable=self.arch_mode_var, value="MONTHLY",
            font=(FONT_NAME, 9, "bold"), bg=BG_SURFACE_CARD, fg="#8b5cf6", command=self._load_archive_data
        ).pack(side="left", padx=4)

        btn_view_report = create_btn_primary(
            hist_head, text="🖨️ Cetak Ulang Laporan Resmi", command=self._view_selected_archive_report
        )
        btn_view_report.pack(side="right")

        table_box = tk.Frame(card, bg=BG_SURFACE_CARD)
        table_box.pack(fill="both", expand=True, padx=18, pady=(4, 4))

        self.cols_daily = ("no", "closing_no", "date", "shifts", "trxs", "grand_total", "discrepancy", "closed_by", "status")
        self.tree = ttk.Treeview(table_box, columns=self.cols_daily, show="headings", selectmode="browse", height=13)

        self._configure_tree_headings_daily()

        scroll_y = ttk.Scrollbar(table_box, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll_y.set)

        self.tree.pack(side="left", fill="both", expand=True)
        scroll_y.pack(side="right", fill="y")

        self.paginator = TablePaginator(card, self._render_archive, page_size=15, bg=BG_SURFACE_CARD, fg=TEXT_PRIMARY)
        self.paginator.pack(fill="x", side="bottom", padx=18, pady=(0, 8))

    def _configure_tree_headings_daily(self):
        cols = ("no", "closing_no", "date", "shifts", "trxs", "grand_total", "discrepancy", "closed_by", "status")
        self.tree.configure(columns=cols)
        self.tree.heading("no", text="No.")
        self.tree.heading("closing_no", text="No. Closing")
        self.tree.heading("date", text="Tanggal")
        self.tree.heading("shifts", text="Shift")
        self.tree.heading("trxs", text="Total Trx")
        self.tree.heading("grand_total", text="Grand Total Omset")
        self.tree.heading("discrepancy", text="Selisih Kas")
        self.tree.heading("closed_by", text="Diproses Oleh")
        self.tree.heading("status", text="Status")

        self.tree.column("no", width=38, anchor="center")
        self.tree.column("closing_no", width=160, anchor="w")
        self.tree.column("date", width=100, anchor="center")
        self.tree.column("shifts", width=70, anchor="center")
        self.tree.column("trxs", width=80, anchor="center")
        self.tree.column("grand_total", width=140, anchor="e")
        self.tree.column("discrepancy", width=110, anchor="e")
        self.tree.column("closed_by", width=130, anchor="w")
        self.tree.column("status", width=90, anchor="center")

    def _configure_tree_headings_shift(self):
        cols = ("no", "shift_no", "register", "cashier", "start_time", "end_time", "grand_total", "discrepancy", "status")
        self.tree.configure(columns=cols)
        self.tree.heading("no", text="No.")
        self.tree.heading("shift_no", text="No. Sesi Shift")
        self.tree.heading("register", text="Register POS")
        self.tree.heading("cashier", text="Kasir")
        self.tree.heading("start_time", text="Waktu Buka")
        self.tree.heading("end_time", text="Waktu Tutup")
        self.tree.heading("grand_total", text="Grand Total Omset")
        self.tree.heading("discrepancy", text="Selisih Kas")
        self.tree.heading("status", text="Status")

        self.tree.column("no", width=38, anchor="center")
        self.tree.column("shift_no", width=160, anchor="w")
        self.tree.column("register", width=100, anchor="center")
        self.tree.column("cashier", width=120, anchor="w")
        self.tree.column("start_time", width=140, anchor="center")
        self.tree.column("end_time", width=140, anchor="center")
        self.tree.column("grand_total", width=140, anchor="e")
        self.tree.column("discrepancy", width=110, anchor="e")
        self.tree.column("status", width=90, anchor="center")

    def _configure_tree_headings_monthly(self):
        cols = ("no", "closing_no", "period", "days", "shifts", "trxs", "grand_total", "inv_val", "closed_by", "status")
        self.tree.configure(columns=cols)
        self.tree.heading("no", text="No.")
        self.tree.heading("closing_no", text="No. Closing EOM")
        self.tree.heading("period", text="Periode")
        self.tree.heading("days", text="Hari Aktif")
        self.tree.heading("shifts", text="Total Shift")
        self.tree.heading("trxs", text="Total Trx")
        self.tree.heading("grand_total", text="Grand Omset Bulanan")
        self.tree.heading("inv_val", text="Nilai Persediaan")
        self.tree.heading("closed_by", text="Diproses Oleh")
        self.tree.heading("status", text="Status")

        self.tree.column("no", width=38, anchor="center")
        self.tree.column("closing_no", width=160, anchor="w")
        self.tree.column("period", width=90, anchor="center")
        self.tree.column("days", width=75, anchor="center")
        self.tree.column("shifts", width=75, anchor="center")
        self.tree.column("trxs", width=80, anchor="center")
        self.tree.column("grand_total", width=140, anchor="e")
        self.tree.column("inv_val", width=140, anchor="e")
        self.tree.column("closed_by", width=120, anchor="w")
        self.tree.column("status", width=90, anchor="center")

    def _load_archive_data(self):
        store_id = client_config.get("store_id", 1)
        mode = self.arch_mode_var.get()

        def _task():
            if mode == "DAILY":
                return api_client.get_eod_history(store_id=store_id)
            elif mode == "SHIFT":
                return api_client.get_shift_history(store_id=store_id)
            else:
                return api_client.get_monthly_closings(store_id=store_id)

        def _on_done(res):
            if not self.winfo_exists():
                return
            if mode == "DAILY":
                self._configure_tree_headings_daily()
                self.daily_history = res or []
            elif mode == "SHIFT":
                self._configure_tree_headings_shift()
                self.shift_history = res or []
            else:
                self._configure_tree_headings_monthly()
                self.monthly_history = res or []
            self._render_archive()

        def _on_err(err):
            if not self.winfo_exists():
                return
            messagebox.showerror("Error Arsip", str(err), parent=self)

        run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)

    def _render_archive(self):
        for row in self.tree.get_children():
            self.tree.delete(row)

        mode = self.arch_mode_var.get()
        if mode == "DAILY":
            data_list = self.daily_history
        elif mode == "SHIFT":
            data_list = getattr(self, "shift_history", [])
        else:
            data_list = self.monthly_history

        page_items, start_idx = self.paginator.get_slice(data_list)

        for idx, c in enumerate(page_items):
            c_no = str(c.get("closing_no", c.get("id")))
            if mode == "DAILY":
                self.tree.insert("", "end", iid=c_no, values=(
                    start_idx + idx + 1,
                    c["closing_no"],
                    c["closing_date"],
                    f"{c['total_shifts']} Shift",
                    f"{c['total_transactions']} Trx",
                    format_rupiah(c["grand_total_sales"]),
                    format_rupiah(c["total_discrepancy"]),
                    c["closed_by"],
                    c["status"]
                ))
            elif mode == "SHIFT":
                self.tree.insert("", "end", iid=str(c.get("id")), values=(
                    start_idx + idx + 1,
                    c.get("shift_number", "-"),
                    c.get("register_no", "-"),
                    c.get("cashier_name", "-"),
                    c.get("start_time", "-"),
                    c.get("end_time", "-"),
                    format_rupiah(c.get("grand_total_sales", 0)),
                    format_rupiah(c.get("discrepancy", 0)),
                    c.get("status", "-")
                ))
            else:
                self.tree.insert("", "end", iid=c_no, values=(
                    start_idx + idx + 1,
                    c["closing_no"],
                    c.get("period", "-"),
                    f"{c.get('total_days_operated', 0)} Hari",
                    f"{c.get('total_shifts', 0)} Shift",
                    f"{c.get('total_transactions', 0)} Trx",
                    format_rupiah(c.get("grand_total_sales", 0)),
                    format_rupiah(c.get("total_inventory_cost_value", 0)),
                    c.get("closed_by", "-"),
                    c.get("status", "-")
                ))

    def _view_selected_archive_report(self):
        selected = self.tree.selection()
        if not selected:
            messagebox.showinfo("Pilih Data", "Pilih baris laporan yang ingin dicetak ulang!", parent=self)
            return

        selected_id = str(selected[0])
        mode = self.arch_mode_var.get()

        def _task():
            if mode == "DAILY":
                return api_client.get_z_report(selected_id)
            elif mode == "SHIFT":
                return api_client.get_x_report(int(selected_id))
            else:
                return api_client.get_monthly_report(selected_id)

        def _on_done(res):
            if not self.winfo_exists():
                return
            if mode == "DAILY":
                txt = format_z_report_text(res)
                ReceiptDialog(self, f"Z-Report #{selected_id}", txt)
            elif mode == "SHIFT":
                txt = format_x_report_text(res)
                ReceiptDialog(self, f"X-Report #{res.get('shift_number', selected_id)}", txt)
            else:
                txt = format_eom_report_text(res)
                ReceiptDialog(self, f"EOM Report #{selected_id}", txt)

        def _on_err(err):
            if not self.winfo_exists():
                return
            messagebox.showerror("Error", str(err), parent=self)

        run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)

    # Legacy Compatibility Methods
    def load_data(self):
        if self.current_tab == "shift":
            self._load_shift_data()
        elif self.current_tab == "eod":
            self._load_eod_data()
        elif self.current_tab == "eom":
            self._load_eom_data()
        elif self.current_tab == "archive":
            self._load_archive_data()


# 100% Backwards Compatibility Alias
EODView = PeriodClosingView
