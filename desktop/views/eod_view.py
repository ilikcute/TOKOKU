import tkinter as tk
from tkinter import ttk, messagebox
import customtkinter as ctk

from desktop.styles import (
    BG_INPUT_FIELD,
    BG_INPUT_MUTED,
    BG_MAIN,
    BG_STATUS_BAR,
    BG_SURFACE_CARD,
    BORDER_DEFAULT,
    COLOR_DANGER,
    COLOR_GREEN,
    COLOR_PRIMARY,
    COLOR_RED,
    COLOR_YELLOW,
    FONT_NAME,
    TEXT_MUTED,
    TEXT_ON_DARK,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
    format_rupiah,
    get_zebra_tag,
    setup_treeview_zebra_striping,
)
from desktop.spacing import (
    SP_0,
    SP_10,
    SP_12,
    SP_16,
    SP_2,
    SP_4,
    SP_6,
    SP_8,
)
from desktop.api_client import api_client, run_in_background
from desktop.config import client_config
from desktop.logger import get_logger
from desktop.views.receipt_dialog import ReceiptDialog, format_z_report_text
from desktop.views.button_helper import (
    create_btn_danger,
    create_btn_datepicker,
    create_btn_primary,
    create_btn_secondary,
    create_tab_button,
    sanitize_emoji,
    set_tab_button_state,
)
from desktop.views.pagination_helper import TablePaginator
from desktop.views.table_helper import sync_tree_empty_state
from desktop.design_system import auto_wrap_label, ds_search_entry
from desktop.locale_id import get_today_wib, parse_date_input
from desktop.views.datepicker_modal import DatePickerModal
from desktop.styles import FONT_LABEL, FONT_MICRO, FONT_SMALL

logger = get_logger("tokoku.eod")



class EODView(tk.Frame):
    """
    Halaman Khusus Penutupan Hari Toko (End of Day / EOD / Z-Report)
    Fokus pada konsolidasi seluruh shift kasir dalam 1 hari operasional,
    penguncian transaksi permanen, pembuatan snapshot saldo persediaan harian,
    serta penerbitan dan cetak ulang Laporan Resmi Z-Report.
    """
    def __init__(self, parent, main_app):
        super().__init__(parent, bg=BG_MAIN)
        self.main_app = main_app
        self.daily_history = []
        self.pending_dates = []

        self._build_ui()

    def _build_ui(self):
        container = tk.Frame(self, bg=BG_MAIN, padx=SP_16, pady=SP_10)
        container.pack(fill="both", expand=True)

        # 1. Tab Switcher Bar & Title (Single Compact Header)
        nav_tab_bar = tk.Frame(container, bg=BG_MAIN)
        nav_tab_bar.pack(fill="x", pady=(SP_0, SP_8))

        tk.Label(
            nav_tab_bar, text="Penutupan Hari (End of Day / Z-Report)",
            font=FONT_LABEL, fg=TEXT_PRIMARY, bg=BG_MAIN
        ).pack(side="left", padx=(SP_2, SP_12))

        self.btn_tab_exec = create_tab_button(
            nav_tab_bar,
            text="Eksekusi Tutup Hari (EOD)",
            command=lambda: self._switch_tab("exec"),
            is_active=True
        )
        self.btn_tab_exec.pack(side="left", padx=(SP_0, SP_6))

        self.btn_tab_hist = create_tab_button(
            nav_tab_bar,
            text="Riwayat Z-Report Toko",
            command=lambda: self._switch_tab("hist"),
            is_active=False
        )
        self.btn_tab_hist.pack(side="left")

        # 3. Tab Content Container
        self.tab_content = tk.Frame(container, bg=BG_MAIN)
        self.tab_content.pack(fill="both", expand=True)

        self.tab_frame_exec = tk.Frame(self.tab_content, bg=BG_MAIN)
        self.tab_frame_hist = tk.Frame(self.tab_content, bg=BG_MAIN)

        # =====================================================================
        # TAB 1: EKSEKUSI TUTUP HARI & PEMERIKSAAN PENDING EOD
        # =====================================================================

        # Card 1: Daftar Hari Belum Tutup Harian (Pending EOD)
        pending_card = ctk.CTkFrame(self.tab_frame_exec, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        pending_card.pack(fill="both", expand=True, pady=(SP_0, SP_8))

        pending_inner = tk.Frame(pending_card, bg=BG_SURFACE_CARD, padx=SP_16, pady=SP_10)
        pending_inner.pack(fill="both", expand=True)

        p_head_row = tk.Frame(pending_inner, bg=BG_SURFACE_CARD)
        p_head_row.pack(fill="x", pady=(SP_0, SP_6))

        tk.Label(
            p_head_row, text="Daftar Hari Operasional Belum Tutup Hari",
            font=FONT_LABEL, fg=TEXT_PRIMARY, bg=BG_SURFACE_CARD
        ).pack(side="left")

        self.lbl_pending_badge = tk.Label(
            p_head_row, text="Memeriksa...", font=FONT_LABEL,
            fg=TEXT_MUTED, bg=BG_SURFACE_CARD
        )
        self.lbl_pending_badge.pack(side="left", padx=(SP_8, SP_0))

        btn_refresh_pending = create_btn_secondary(
            p_head_row, text="Segarkan", command=self.load_data
        )
        btn_refresh_pending.pack(side="right")

        btn_select_pending = create_btn_primary(
            p_head_row, text="Gunakan Tanggal Terpilih", command=self._on_select_pending_button
        )
        btn_select_pending.pack(side="right", padx=(SP_0, SP_6))

        lbl_p_tip = tk.Label(
            pending_inner,
            text="Daftar di bawah menampilkan seluruh tanggal di mana shift kasir pernah dibuka (ShiftLog) tetapi belum ditutup harian. "
                 "Klik / dobel-klik salah satu baris tanggal untuk mengisi form Tutup Hari di bawah secara otomatis.",
            font=FONT_MICRO, fg=TEXT_MUTED, bg=BG_SURFACE_CARD, justify="left"
        )
        lbl_p_tip.pack(anchor="w", pady=(SP_0, SP_6))
        auto_wrap_label(lbl_p_tip)

        p_table_box = tk.Frame(pending_inner, bg=BG_SURFACE_CARD)
        p_table_box.pack(fill="both", expand=True, pady=(SP_0, SP_4))

        p_cols = ("no", "date", "time_tag", "shifts", "closed_shifts", "open_shifts", "trxs", "sales", "status")
        self.tree_pending = ttk.Treeview(p_table_box, columns=p_cols, show="headings", selectmode="browse", height=5)

        self.tree_pending.heading("no", text="No.")
        self.tree_pending.heading("date", text="Tanggal Operasional")
        self.tree_pending.heading("time_tag", text="Keterangan")
        self.tree_pending.heading("shifts", text="Total Shift")
        self.tree_pending.heading("closed_shifts", text="Shift Selesai")
        self.tree_pending.heading("open_shifts", text="Shift Terbuka")
        self.tree_pending.heading("trxs", text="Total Trx")
        self.tree_pending.heading("sales", text="Estimasi Omset")
        self.tree_pending.heading("status", text="Status Tutup Hari")

        self.tree_pending.column("no", width=35, anchor="center")
        self.tree_pending.column("date", width=120, anchor="center")
        self.tree_pending.column("time_tag", width=110, anchor="center")
        self.tree_pending.column("shifts", width=80, anchor="center")
        self.tree_pending.column("closed_shifts", width=95, anchor="center")
        self.tree_pending.column("open_shifts", width=95, anchor="center")
        self.tree_pending.column("trxs", width=80, anchor="center")
        self.tree_pending.column("sales", width=125, anchor="e")
        self.tree_pending.column("status", width=150, anchor="center")

        p_scroll_y = ttk.Scrollbar(p_table_box, orient="vertical", command=self.tree_pending.yview)
        p_scroll_x = ttk.Scrollbar(p_table_box, orient="horizontal", command=self.tree_pending.xview)
        self.tree_pending.configure(yscrollcommand=p_scroll_y.set, xscrollcommand=p_scroll_x.set)
        setup_treeview_zebra_striping(self.tree_pending)

        p_scroll_x.pack(side="bottom", fill="x")
        self.tree_pending.pack(side="left", fill="both", expand=True)
        p_scroll_y.pack(side="right", fill="y")

        self.tree_pending.bind("<ButtonRelease-1>", self._on_pending_date_selected)
        self.tree_pending.bind(
            "<Double-1>",
            lambda e: self._on_pending_date_selected(e) if self.tree_pending.identify_region(e.x, e.y) == "cell" else None,
        )

        # Card 2: Form Eksekusi Tutup Hari
        exec_card = ctk.CTkFrame(self.tab_frame_exec, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        exec_card.pack(fill="x", pady=(SP_0, SP_4))

        exec_inner = tk.Frame(exec_card, bg=BG_SURFACE_CARD, padx=SP_16, pady=SP_10)
        exec_inner.pack(fill="x")

        tk.Label(
            exec_inner, text="Form Eksekusi Penutupan Hari",
            font=FONT_LABEL, fg=TEXT_PRIMARY, bg=BG_SURFACE_CARD
        ).pack(anchor="w", pady=(SP_0, SP_4))

        info_row = tk.Frame(exec_inner, bg=BG_SURFACE_CARD)
        info_row.pack(fill="x", pady=(SP_0, SP_6))

        self.lbl_selected_eod_info = tk.Label(
            info_row, text="", font=FONT_LABEL, fg=TEXT_MUTED, bg=BG_SURFACE_CARD
        )
        self.lbl_selected_eod_info.pack(side="left", anchor="w")

        self.btn_direct_close_shift = create_btn_secondary(
            info_row, text="Tutup Shift Tanggal Ini", size="sm",
            command=self._on_click_direct_close_shift
        )

        input_row = tk.Frame(exec_inner, bg=BG_SURFACE_CARD)
        input_row.pack(fill="x", pady=(SP_0, SP_6))

        tk.Label(input_row, text="Tanggal Tutup Hari *:", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left")
        self.ent_eod_date = ds_search_entry(
            input_row, placeholder="", width=14, font=FONT_LABEL
        )
        self.ent_eod_date.insert(0, get_today_wib().strftime("%Y-%m-%d"))
        self.ent_eod_date.pack(side="left", padx=(SP_6, SP_4))

        self.btn_eod_cal = create_btn_datepicker(
            input_row, size="sm",
            command=lambda: DatePickerModal(
                self, target_entry=self.ent_eod_date, title="Pilih Tanggal Tutup Hari",
                on_select=self._on_datepicker_selected
            )
        )
        self.btn_eod_cal.pack(side="left", padx=(SP_0, SP_16))

        tk.Label(input_row, text="Catatan Supervisor:", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left")
        self.ent_eod_notes = ds_search_entry(
            input_row, placeholder="", width=30, font=FONT_SMALL
        )
        self.ent_eod_notes.insert(0, "Tutup buku kasir harian")
        self.ent_eod_notes.pack(side="left", padx=(SP_6, SP_16))

        self.btn_eod_exec = create_btn_danger(
            input_row, text="Eksekusi Tutup Hari & Cetak Z-Report", command=self._do_close_the_day
        )
        self.btn_eod_exec.pack(side="right")

        self.lbl_eod_info = tk.Label(exec_inner, text="", font=FONT_LABEL, fg=COLOR_YELLOW, bg=BG_SURFACE_CARD)
        self.progress_eod = ttk.Progressbar(exec_inner, mode="indeterminate")

        # Petunjuk Singkat
        guide_box = tk.Frame(
            exec_inner, bg=BG_INPUT_MUTED, relief="flat", bd=0,
            highlightthickness=1, highlightbackground=BORDER_DEFAULT, padx=SP_12, pady=SP_6
        )
        guide_box.pack(fill="x", pady=(SP_4, SP_0))
        lbl_eod_guide = tk.Label(
            guide_box,
            text="Petunjuk Operasional: Seluruh sesi shift kasir pada hari terkait WAJIB ditutup terlebih dahulu (X-Report) "
                 "beserta penghitungan fisik uang laci kasir. Sistem akan MENOLAK Tutup Hari jika masih ada shift berstatus OPEN "
                 "demi mencegah celah kecurangan. Setelah Tutup Hari berhasil, seluruh transaksi dikunci permanen dan Laporan Resmi Z-Report diterbitkan.",
            font=FONT_MICRO, fg=TEXT_MUTED, bg=BG_INPUT_MUTED, justify="left"
        )
        lbl_eod_guide.pack(anchor="w")
        auto_wrap_label(lbl_eod_guide)

        # =====================================================================
        # TAB 2: RIWAYAT Z-REPORT TOKO (FULL SCREEN TABLE VIEW)
        # =====================================================================
        hist_card = ctk.CTkFrame(self.tab_frame_hist, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        hist_card.pack(fill="both", expand=True)

        hist_head = tk.Frame(hist_card, bg=BG_SURFACE_CARD, padx=SP_16, pady=SP_10)
        hist_head.pack(fill="x")

        tk.Label(
            hist_head, text="Riwayat Penutupan Hari (Z-Report)",
            font=FONT_LABEL, fg=TEXT_PRIMARY, bg=BG_SURFACE_CARD
        ).pack(side="left")

        self.btn_reopen_z = create_btn_danger(
            hist_head, text="Buka Tutup Hari (Reopen)", command=self._reopen_selected_z_report
        )
        self.btn_reopen_z.pack(side="right", padx=(SP_4, SP_0))

        self.btn_reprint_z = create_btn_primary(
            hist_head, text="Cetak Ulang Z-Report Terpilih", command=self._view_selected_z_report
        )
        self.btn_reprint_z.pack(side="right", padx=(SP_4, SP_0))

        btn_refresh_hist = create_btn_secondary(
            hist_head, text="Segarkan Riwayat", command=self.load_data
        )
        btn_refresh_hist.pack(side="right")

        # Paginator dipasang di bawah card
        self.paginator = TablePaginator(hist_card, self._render_history, page_size=25, bg=BG_SURFACE_CARD, fg=TEXT_PRIMARY)
        self.paginator.pack(fill="x", side="bottom", padx=SP_16, pady=(SP_4, SP_6))

        # Wadah tabel berekspansi penuh 100% sisa ruang vertikal
        table_box = tk.Frame(hist_card, bg=BG_SURFACE_CARD)
        table_box.pack(fill="both", expand=True, padx=SP_16, pady=(SP_0, SP_4))

        cols = ("no", "closing_no", "date", "shifts", "trxs", "grand_total", "other_income", "expenses", "discrepancy", "closed_by", "status")
        self.tree = ttk.Treeview(table_box, columns=cols, show="headings", selectmode="browse")

        self.tree.heading("no", text="No.")
        self.tree.heading("closing_no", text="No. Closing Z-Report")
        self.tree.heading("date", text="Tanggal Closing")
        self.tree.heading("shifts", text="Shift")
        self.tree.heading("trxs", text="Total Transaksi")
        self.tree.heading("grand_total", text="Grand Total Omset")
        self.tree.heading("other_income", text="Penerimaan Lain (+)")
        self.tree.heading("expenses", text="Beban Operasional (-)")
        self.tree.heading("discrepancy", text="Selisih Kas Fisik")
        self.tree.heading("closed_by", text="Diproses Oleh")
        self.tree.heading("status", text="Status")

        self.tree.column("no", width=40, anchor="center")
        self.tree.column("closing_no", width=155, anchor="w")
        self.tree.column("date", width=100, anchor="center")
        self.tree.column("shifts", width=70, anchor="center")
        self.tree.column("trxs", width=90, anchor="center")
        self.tree.column("grand_total", width=135, anchor="e")
        self.tree.column("other_income", width=125, anchor="e")
        self.tree.column("expenses", width=125, anchor="e")
        self.tree.column("discrepancy", width=115, anchor="e")
        self.tree.column("closed_by", width=130, anchor="w")
        self.tree.column("status", width=85, anchor="center")

        scroll_y = ttk.Scrollbar(table_box, orient="vertical", command=self.tree.yview)
        scroll_x = ttk.Scrollbar(table_box, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=scroll_y.set, xscrollcommand=scroll_x.set)
        setup_treeview_zebra_striping(self.tree)

        scroll_x.pack(side="bottom", fill="x")
        self.tree.pack(side="left", fill="both", expand=True)
        scroll_y.pack(side="right", fill="y")

        self.tree.bind(
            "<Double-1>",
            lambda e: self._view_selected_z_report() if self.tree.identify_region(e.x, e.y) == "cell" and self.tree.selection() else None,
        )

        # Inisialisasi awal pada Tab Eksekusi
        self._switch_tab("exec")

    def _switch_tab(self, tab_name: str):
        """Beralih tampilan antara Tab Eksekusi EOD dan Tab Riwayat Z-Report."""
        self._active_tab = tab_name
        set_tab_button_state(self.btn_tab_exec, is_active=(tab_name == "exec"))
        set_tab_button_state(self.btn_tab_hist, is_active=(tab_name == "hist"))
        if tab_name == "exec":
            self.tab_frame_hist.pack_forget()
            self.tab_frame_exec.pack(fill="both", expand=True)
        else:
            self.tab_frame_exec.pack_forget()
            self.tab_frame_hist.pack(fill="both", expand=True)


    def load_data(self):
        """Memuat riwayat Z-Report harian dan daftar hari operasional belum tutup hari dari API"""
        self._load_seq = getattr(self, "_load_seq", 0) + 1
        req_seq = self._load_seq
        store_id = client_config.get("store_id") or 1

        def _task():
            hist = api_client.get_eod_history(store_id=store_id, limit=365)
            pending = api_client.get_pending_eod_status(store_id=store_id)
            return {"history": hist, "pending": pending}

        def _on_done(res):
            if not self.winfo_exists() or getattr(self, "_load_seq", 0) != req_seq:
                return
            self.daily_history = res.get("history") or []
            pending_res = res.get("pending") or {}
            self.pending_dates = pending_res.get("pending_dates") or []
            self._render_history()
            self._render_pending_dates()

            p_count = len(self.pending_dates)
            h_count = len(self.daily_history)
            p_suffix = f" ({p_count})" if p_count > 0 else ""
            self.btn_tab_exec.configure(text=f"Eksekusi Tutup Hari (EOD){p_suffix}")
            self.btn_tab_hist.configure(text=f"Riwayat Z-Report Toko ({h_count})")

        def _on_err(err):
            if not self.winfo_exists() or getattr(self, "_load_seq", 0) != req_seq:
                return
            messagebox.showerror("Error Data EOD", str(err), parent=self)

        run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)

    def _render_pending_dates(self):
        for row in self.tree_pending.get_children():
            self.tree_pending.delete(row)

        if not self.pending_dates:
            self.lbl_pending_badge.configure(text="0 Hari (Semua Selesai)", fg=COLOR_GREEN)
            self.tree_pending.insert("", "end", iid="_empty", values=(
                "-", "-", "Semua Selesai", "-", "-", "-", "-", "-", "Tidak Ada Pending"
            ))
            return

        count = len(self.pending_dates)
        has_past = any(p.get("is_past") for p in self.pending_dates)
        badge_color = COLOR_RED if has_past else COLOR_YELLOW
        self.lbl_pending_badge.configure(text=f"{count} Hari Belum Tutup", fg=badge_color)

        for idx, p in enumerate(self.pending_dates):
            p_date = p.get("date", "-")
            time_tag = "Terlewat" if p.get("is_past") else ("Hari Ini" if p.get("is_today") else "-")
            total_s = f"{p.get('total_shifts', 0)} Shift"
            closed_s = f"{p.get('closed_shifts', 0)} Selesai"
            open_s = f"{p.get('open_shifts', 0)} Buka" if p.get("open_shifts", 0) > 0 else "0 Terbuka"
            trxs = f"{p.get('total_transactions', 0)} Trx"
            sales = format_rupiah(p.get("total_sales", 0))
            status_label = sanitize_emoji(p.get("status_label", "Siap Tutup Hari"))

            self.tree_pending.insert("", "end", iid=p_date, values=(
                idx + 1,
                p_date,
                time_tag,
                total_s,
                closed_s,
                open_s,
                trxs,
                sales,
                status_label
            ), tags=(get_zebra_tag(idx),))

    def _update_selected_date_banner(self, date_str: str):
        if not date_str:
            self.lbl_selected_eod_info.configure(text="")
            self.btn_direct_close_shift.pack_forget()
            return
        item = next((p for p in self.pending_dates if p.get("date") == date_str), None)
        if item:
            open_cnt = item.get("open_shifts", 0)
            if open_cnt > 0:
                self.lbl_selected_eod_info.configure(
                    text=f"Tanggal {date_str} dipilih: terdapat {open_cnt} shift masih terbuka (OPEN)!\n"
                         "Tutup Hari DITOLAK sampai seluruh shift ditutup manual melalui menu Tutup Shift.",
                    fg=COLOR_RED
                )
                self.btn_direct_close_shift.pack(side="right", padx=(SP_8, 0))
            else:
                self.lbl_selected_eod_info.configure(
                    text=f"Tanggal {date_str} dipilih: seluruh shift kasir telah selesai. Siap dieksekusi.",
                    fg=COLOR_GREEN
                )
                self.btn_direct_close_shift.pack_forget()
        else:
            self.lbl_selected_eod_info.configure(text="", fg=TEXT_MUTED)
            self.btn_direct_close_shift.pack_forget()

    def _on_datepicker_selected(self, val):
        date_str = val.strftime("%Y-%m-%d") if hasattr(val, "strftime") else str(val).strip()
        self._update_selected_date_banner(date_str)

    def _on_pending_date_selected(self, event=None):
        selected = self.tree_pending.selection()
        if not selected:
            return
        selected_iid = str(selected[0])
        if selected_iid.startswith("_"):
            return

        self.ent_eod_date.delete(0, tk.END)
        self.ent_eod_date.insert(0, selected_iid)
        self._update_selected_date_banner(selected_iid)

    def _on_select_pending_button(self):
        selected = self.tree_pending.selection()
        if not selected or str(selected[0]).startswith("_"):
            messagebox.showinfo("Pilih Tanggal", "Pilih salah satu baris tanggal dari tabel Hari Belum Tutup Hari!", parent=self)
            return
        self._on_pending_date_selected()

    def _on_click_direct_close_shift(self):
        target_date = self.ent_eod_date.get().strip()
        self._redirect_to_close_shift(target_date)

    def _redirect_to_close_shift(self, target_date: str):
        if hasattr(self, "main_app") and hasattr(self.main_app, "switch_to_tab"):
            def _apply_filter(shift_view=None):
                view = shift_view or getattr(self.main_app, "views", {}).get("shift")
                if view and hasattr(view, "filter_open_shifts_by_date"):
                    view.filter_open_shifts_by_date(target_date)

            try:
                self.main_app.switch_to_tab("shift", on_ready=_apply_filter)
            except TypeError:
                self.main_app.switch_to_tab("shift")
                _apply_filter()

    def _render_history(self):
        for row in self.tree.get_children():
            self.tree.delete(row)

        page_items, start_idx = self.paginator.get_slice(self.daily_history)

        for idx, c in enumerate(page_items):
            c_no = str(c.get("closing_no", c.get("id")))
            self.tree.insert("", "end", iid=c_no, values=(
                start_idx + idx + 1,
                c.get("closing_no", "-"),
                c.get("closing_date", "-"),
                f"{c.get('total_shifts', 0)} Shift",
                f"{c.get('total_transactions', 0)} Trx",
                format_rupiah(c.get("grand_total_sales", 0)),
                format_rupiah(c.get("total_other_income", 0)),
                format_rupiah(c.get("total_expenses", 0)),
                format_rupiah(c.get("total_discrepancy", 0)),
                c.get("closed_by", "-"),
                c.get("status", "CLOSED")
            ), tags=(get_zebra_tag(idx),))
        sync_tree_empty_state(
            self.tree,
            title="Belum ada riwayat Z-Report",
            subtitle="Tutup hari operasional untuk menerbitkan Z-Report resmi.",
            action_text="Segarkan",
            on_action=self.load_data,
        )

    def _do_close_the_day(self):
        try:
            parsed_dt = parse_date_input(self.ent_eod_date.get().strip())
        except ValueError as exc:
            messagebox.showerror("Format Tanggal", str(exc), parent=self)
            return
        if not parsed_dt:
            messagebox.showerror("Validasi", "Tanggal Tutup Hari wajib diisi!", parent=self)
            return
        target_date = parsed_dt.strftime("%Y-%m-%d")
        notes = self.ent_eod_notes.get().strip()

        # 1. Validasi proaktif: Cek apakah pada tanggal target terdapat shift yang masih berstatus OPEN
        pending_item = next((p for p in self.pending_dates if p.get("date") == target_date), None)
        if pending_item and pending_item.get("open_shifts", 0) > 0:
            open_cnt = pending_item.get("open_shifts", 0)
            ask = messagebox.askyesno(
                "Tutup Hari Ditolak - Shift Belum Ditutup",
                f"Tutup Hari (EOD) untuk tanggal {target_date} DITOLAK!\n\n"
                f"Masih terdapat {open_cnt} sesi shift kasir yang berstatus TERBUKA (OPEN) pada tanggal tersebut.\n\n"
                f"Demi mencegah kecurangan dan memastikan kebenaran fisik uang kas di laci kasir, "
                f"seluruh shift harus ditutup secara manual melalui menu Tutup Shift (X-Report) "
                f"dengan menghitung fisik uang kas di laci kasir terlebih dahulu.\n\n"
                f"Apakah Anda ingin membuka menu Shift Kasir sekarang untuk menutup shift pada tanggal {target_date}?",
                parent=self
            )
            if ask:
                self._redirect_to_close_shift(target_date)
            return

        # 2. Konfirmasi eksekusi Tutup Hari
        if not messagebox.askyesno(
            "Konfirmasi Tutup Hari (Z-Report)",
            f"Anda yakin akan melakukan TUTUP HARI (Close The Day) untuk tanggal {target_date}?\n\n"
            "PERINGATAN: Seluruh shift kasir pada tanggal ini harus sudah berstatus TUTUP (CLOSED). "
            "Setelah Tutup Hari dijalankan, seluruh transaksi akan DIKUNCI PERMANEN dan Laporan Resmi Z-Report diterbitkan.",
            parent=self
        ):
            return

        store_id = client_config.get("store_id") or 1
        self.btn_eod_exec.configure(state="disabled", text="Memproses Tutup Hari...")
        self.lbl_eod_info.configure(text="Sedang merekonsiliasi seluruh shift, mengunci transaksi, dan menyusun snapshot stok...")
        self.lbl_eod_info.pack(fill="x", pady=(SP_4, SP_2))
        self.progress_eod.pack(fill="x", pady=(SP_0, SP_6))
        self.progress_eod.start(10)

        def _task():
            try:
                return api_client.close_the_day(store_id=store_id, closing_date=target_date, notes=notes)
            except Exception as initial_err:
                # Deterministic client errors (400, 401, 403, 404, 409, 422) must fail immediately!
                # Do NOT poll fallback on validation errors (e.g. shift open, duplicate closing).
                status_code = getattr(initial_err, "status_code", None)
                if status_code in (400, 401, 403, 404, 409, 422):
                    raise initial_err

                err_str = str(initial_err).lower()
                deterministic_kws = ("shift", "open", "terbuka", "ditolak", "format", "tidak valid", "sudah pernah", "tidak ditemukan")
                if any(kw in err_str for kw in deterministic_kws):
                    raise initial_err

                logger.warning(
                    f"[EOD] close_the_day network error ({type(initial_err).__name__}: {initial_err}). "
                    f"Memulai verifikasi status closing di backend untuk tanggal {target_date}..."
                )
                import time
                # Fallback verification: Polling ke server hanya jika terjadi gangguan koneksi/timeout
                sleep_schedule = [2.0, 3.0, 3.0, 5.0, 5.0, 5.0, 5.0, 5.0]
                for attempt in range(len(sleep_schedule)):
                    try:
                        time.sleep(sleep_schedule[attempt])
                        hist = api_client.get_eod_history(store_id=store_id, limit=10)
                        matched = next((h for h in (hist or []) if str(h.get("closing_date")) == str(target_date)), None)
                        if matched:
                            closing_no = matched.get("closing_no")
                            logger.info(f"[EOD] Verifikasi fallback BERHASIL (attempt #{attempt+1}): closing {closing_no} ditemukan di server!")
                            z_rep = None
                            try:
                                z_rep = api_client.get_z_report(closing_no)
                            except Exception as z_err:
                                logger.warning(f"[EOD] Gagal mengambil detail z_report untuk {closing_no}: {z_err}")
                            if not z_rep:
                                z_rep = {
                                    "closing_no": closing_no,
                                    "closing_date": matched.get("closing_date") or target_date,
                                    "store_name": matched.get("store_name", "-"),
                                    "closed_by": matched.get("closed_by", "-"),
                                    "total_shifts_processed": matched.get("total_shifts", 1),
                                    "total_transactions": matched.get("total_transactions", 0),
                                    "grand_total_sales": matched.get("grand_total_sales", 0.0),
                                    "total_cash": matched.get("total_cash", 0.0),
                                    "total_qris": matched.get("total_qris", 0.0),
                                    "total_debit": matched.get("total_debit", 0.0),
                                    "total_credit": matched.get("total_credit", 0.0),
                                    "total_point": matched.get("total_point", 0.0),
                                    "total_cash_float": matched.get("total_cash_float", 0.0),
                                    "total_other_income": matched.get("total_other_income", 0.0),
                                    "total_expenses": matched.get("total_expenses", 0.0),
                                    "total_cash_drops": matched.get("total_cash_drops", 0.0),
                                    "total_float_adds": matched.get("total_float_adds", 0.0),
                                    "total_discrepancy": matched.get("total_discrepancy", 0.0),
                                    "status": matched.get("status", "LOCKED")
                                }
                            return {
                                "message": f"Tutup Hari untuk tanggal {target_date} telah BERHASIL diselesaikan dan dikunci di server!\n\n(No. Closing: {closing_no})",
                                "z_report": z_rep,
                                "verified_via_fallback": True
                            }
                    except Exception as probe_err:
                        logger.debug(f"[EOD Fallback Probe #{attempt+1} Failed]: {probe_err}")

                # Jika setelah diverifikasi (8 attempt, ~33 detik) closing memang tidak ditemukan di server, teruskan error aslinya
                raise initial_err

        def _on_done(res):
            if not self.winfo_exists():
                return
            self.progress_eod.stop()
            self.progress_eod.pack_forget()
            self.lbl_eod_info.pack_forget()
            self.btn_eod_exec.configure(state="normal", text="Eksekusi Tutup Hari & Cetak Z-Report")

            # F4-GUI: Ekstrak z_report dari respons API (perbaikan NameError z_data/z_txt)
            res_dict = res if isinstance(res, dict) else {}
            z_report = res_dict.get("z_report") or {}
            z_txt = format_z_report_text(z_report) if z_report else "-"

            info_msg = res_dict.get("message", "Tutup hari berhasil diproses!")
            auto_po_info = z_report.get("auto_draft_po") or {}
            if auto_po_info.get("enabled"):
                po_cnt = int(auto_po_info.get("created_count") or 0)
                if po_cnt > 0:
                    po_nos = ", ".join(auto_po_info.get("po_numbers") or [])
                    info_msg += f"\n\nAuto Draft PO ROP ({auto_po_info.get('window_days', 30)}h): {po_cnt} draf PO dibuat ({po_nos})."
                if auto_po_info.get("filename"):
                    info_msg += f"\nArsip Excel: {auto_po_info['filename']}"

            messagebox.showinfo("Tutup Hari Selesai", info_msg, parent=self)
            self.main_app.refresh_active_shift()
            self.load_data()

            # Kirim Notifikasi Telegram Tutup Hari (EOD Z-Report)
            try:
                from desktop.telegram_notifier import send_eod_notification
                store_name = client_config.get("store_name", "TOKOKU POS")
                proc_by = "-"
                user_obj = getattr(self.main_app, "current_user", None) or getattr(self.main_app, "active_user", None)
                if user_obj:
                    proc_by = user_obj.get("full_name") or user_obj.get("username", "Admin / Petugas")

                send_eod_notification(
                    store_name=store_name,
                    closing_no=str(z_report.get("closing_no", "-")),
                    closing_date=str(z_report.get("closing_date") or target_date),
                    processed_by=proc_by,
                    total_sales=float(z_report.get("grand_total_sales") or 0.0),
                    total_trx=int(z_report.get("total_transactions", 0)),
                    total_shifts=int(z_report.get("total_shifts_processed") or z_report.get("total_shifts") or 1),
                    cash_sales=float(z_report.get("total_cash", 0.0)),
                    non_cash_sales=float(z_report.get("total_qris", 0.0)) + float(z_report.get("total_debit", 0.0)) + float(z_report.get("total_credit", 0.0)) + float(z_report.get("total_point", 0.0))
                )
            except Exception as tg_err:
                logger.warning(f"[Telegram EOD Error]: {tg_err}")

            ReceiptDialog(self, "Laporan Resmi Z-Report (Tutup Hari)", z_txt, open_drawer=False)
            self._switch_tab("hist")

        def _on_err(err):
            if not self.winfo_exists():
                return
            self.progress_eod.stop()
            self.progress_eod.pack_forget()
            self.lbl_eod_info.pack_forget()
            self.btn_eod_exec.configure(state="normal", text="Eksekusi Tutup Hari & Cetak Z-Report")

            self.load_data()

            err_str = str(err)
            if "shift" in err_str.lower() and ("open" in err_str.lower() or "terbuka" in err_str.lower() or "ditolak" in err_str.lower()):
                ask = messagebox.askyesno(
                    "Tutup Hari Ditolak - Shift Belum Ditutup",
                    f"{err_str}\n\n"
                    f"Apakah Anda ingin membuka menu Shift Kasir sekarang untuk menutup shift pada tanggal {target_date}?",
                    parent=self
                )
                if ask:
                    self._redirect_to_close_shift(target_date)
                return

            # Jika error timeout/koneksi, tambahkan saran cek riwayat karena closing mungkin sudah berhasil
            if any(kw in err_str.lower() for kw in ("timeout", "koneksi", "connection", "503", "504")):
                err_str += (
                    "\n\n---\n"
                    "CATATAN: Tutup hari mungkin sudah berhasil diproses di server.\n"
                    "Silakan periksa Tab 'RIWAYAT Z-REPORT TOKO'. Jika closing untuk tanggal "
                    f"{target_date} sudah muncul, tidak perlu mengulangi proses ini."
                )
            messagebox.showerror("Gagal Tutup Hari", err_str, parent=self)

        run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)

    def _view_selected_z_report(self):
        selected = self.tree.selection()
        if not selected:
            messagebox.showinfo("Pilih Data", "Pilih salah satu baris Z-Report dari tabel riwayat!", parent=self)
            return

        closing_no = str(selected[0])
        if hasattr(self, "btn_reprint_z"):
            self.btn_reprint_z.configure(state="disabled")

        def _task():
            return api_client.get_z_report(closing_no)

        def _on_done(res):
            if not self.winfo_exists():
                return
            if hasattr(self, "btn_reprint_z"):
                self.btn_reprint_z.configure(state="normal")
            txt = format_z_report_text(res)
            ReceiptDialog(self, f"Z-Report #{closing_no}", txt, open_drawer=False)

        def _on_err(err):
            if not self.winfo_exists():
                return
            if hasattr(self, "btn_reprint_z"):
                self.btn_reprint_z.configure(state="normal")
            messagebox.showerror("Error Z-Report", str(err), parent=self)

        run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)

    def _reopen_selected_z_report(self):
        selected = self.tree.selection()
        if not selected:
            messagebox.showinfo("Pilih Data", "Pilih salah satu baris Z-Report yang ingin dibuka kembali!", parent=self)
            return

        closing_no = str(selected[0])
        item_vals = self.tree.item(closing_no, "values")
        closing_date = item_vals[2] if len(item_vals) > 2 else ""

        if not closing_date:
            messagebox.showerror("Error", "Tanggal closing tidak valid pada baris yang dipilih!", parent=self)
            return

        if not messagebox.askyesno(
            "Konfirmasi Buka Tutup Hari",
            f"Apakah Anda yakin ingin MEMBATALKAN / MEMBUKA KEMBALI Tutup Hari ({closing_no}) tanggal {closing_date}?\n\n"
            f"Perhatian:\n"
            f"• Seluruh transaksi pada tanggal tersebut akan di-unlock (status kembali terbuka).\n"
            f"• Batch jurnal penjualan EOD pada buku besar akan dihapus/dibatalkan.\n"
            f"• Anda dapat mengoreksi transaksi/shift lalu melakukan Tutup Hari (EOD) ulang.\n\n"
            f"Lanjutkan pembatalan Tutup Hari?",
            parent=self
        ):
            return

        store_id = client_config.get("store_id") or 1
        if hasattr(self, "btn_reopen_z"):
            self.btn_reopen_z.configure(state="disabled")

        def _task():
            return api_client.reopen_day(store_id=store_id, closing_date=closing_date, reason="Buka Tutup Hari dari Desktop UI")

        def _on_done(res):
            if not self.winfo_exists():
                return
            if hasattr(self, "btn_reopen_z"):
                self.btn_reopen_z.configure(state="normal")
            msg = res.get("message", "Tutup Hari berhasil dibuka kembali!")
            messagebox.showinfo("Sukses Buka Tutup Hari", msg, parent=self)
            self.load_data()

        def _on_err(err):
            if not self.winfo_exists():
                return
            if hasattr(self, "btn_reopen_z"):
                self.btn_reopen_z.configure(state="normal")
            messagebox.showerror("Gagal Buka Tutup Hari", str(err), parent=self)

        run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)
