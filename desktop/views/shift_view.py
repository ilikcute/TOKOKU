import datetime
import logging
import time
import tkinter as tk
from tkinter import ttk, messagebox
import customtkinter as ctk
from desktop.locale_id import format_date_id, format_datetime_id, get_today_wib, parse_rupiah_input
from desktop.styles import (
    BG_ERROR,
    BG_INPUT,
    BG_INPUT_FIELD,
    BG_INPUT_MUTED,
    BG_MAIN,
    BG_MODAL_CANVAS,
    BG_MODAL_CARD,
    BG_STATUS_BAR,
    BG_SUCCESS,
    BG_SURFACE_CARD,
    BG_WARNING,
    BG_WARNING_LIGHT,
    BORDER_CONTROL,
    BORDER_DEFAULT,
    BORDER_ERROR,
    BORDER_ERROR_LIGHT,
    BORDER_FOCUS,
    BORDER_SUCCESS_LIGHT,
    BORDER_WARNING_LIGHT,
    COLOR_BLUE,
    COLOR_DANGER,
    COLOR_GREEN,
    COLOR_PRIMARY,
    COLOR_RED,
    COLOR_RED_HOVER,
    COLOR_SUCCESS,
    COLOR_WARNING,
    COLOR_YELLOW,
    COLOR_YELLOW_HOVER,
    FONT_NAME,
    FONT_REGULAR,
    FONT_SIZE_BODY,
    FONT_SMALL,
    FONT_SUBTITLE,
    FONT_TITLE,
    INPUT_HEIGHT_MD,
    TEXT_ERROR,
    TEXT_MUTED,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
    TEXT_SUCCESS,
    TEXT_WARNING,
    _get_monitor_for_window,
    attach_focus_lifecycle,
    center_window,
    font_px,
    format_rupiah,
    scale_dpi,
)
from desktop.design_system import (
    FONT_BODY, FONT_CAPTION, FONT_EMPHASIS, FONT_LABEL, FONT_MICRO, FONT_SECTION, FONT_SUB_SECTION,
    bind_readonly_combobox, create_combobox_input, create_date_range_input, create_text_input,
    fit_modal_height, make_toolbar_button,
)
from desktop.spacing import SP_0, SP_8, SP_12, SP_16, SP_4, SP_24
from desktop.api_client import api_client, run_in_background
from desktop.config import client_config, save_client_config
from desktop.views.receipt_dialog import ReceiptDialog, format_x_report_text, format_cash_voucher_text
from desktop.views.modal_helper import StandardModal, setup_treeview_zebra_striping, get_zebra_tag, show_error
from desktop.views.datepicker_modal import DatePickerModal
from desktop.views.button_helper import (
    UIButton, create_btn_primary, create_btn_danger,
    create_btn_secondary, create_btn_outline, create_btn_save,
    create_btn_datepicker
)
logger = logging.getLogger(__name__)


def _format_id_thousands(raw: str) -> str:
    """Format digit angka ke pemisah ribuan Indonesia ('.') dengan maksimal 2 desimal (',')."""
    cleaned = "".join(ch for ch in str(raw or "") if ch.isdigit() or ch == ",")
    if "," in cleaned:
        int_raw, _, frac_raw = cleaned.partition(",")
        frac_part = frac_raw.replace(",", "")[:2]
        has_comma = True
    else:
        int_raw, frac_part, has_comma = cleaned, "", False
    int_digits = int_raw.lstrip("0") or ("0" if int_raw else "")
    if not int_digits:
        return f"0,{frac_part}" if has_comma else ""
    grouped = f"{int(int_digits):,}".replace(",", ".")
    return f"{grouped},{frac_part}" if has_comma else grouped

class ShiftView(tk.Frame):
    def __init__(self, parent, main_app):
        super().__init__(parent, bg=BG_MAIN)
        self.main_app = main_app
        self._build_ui()

    def _build_ui(self):
        container = tk.Frame(self, bg=BG_MAIN, padx=SP_16, pady=SP_8)
        container.pack(fill="both", expand=True)

        # --- TOP SECTION: ACTIVE SHIFT CARD (COMPACT HEADER + INTEGRATED ACTIONS) ---
        self.active_frame = ctk.CTkFrame(container, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        self.active_frame.pack(fill="x", pady=(SP_0, SP_8))

        top_bar = tk.Frame(self.active_frame, bg=BG_SURFACE_CARD)
        top_bar.pack(fill="x", padx=SP_16, pady=(SP_8, SP_4))

        status_box = tk.Frame(top_bar, bg=BG_SURFACE_CARD)
        status_box.pack(side="left", fill="y")

        tk.Label(status_box, text="Status Sesi Shift Kasir Aktif", font=FONT_LABEL, fg=TEXT_MUTED, bg=BG_SURFACE_CARD).pack(anchor="w")

        self.lbl_shift_status = tk.Label(status_box, text="Memeriksa status shift...", font=FONT_SUB_SECTION, fg=COLOR_YELLOW, bg=BG_SURFACE_CARD)
        self.lbl_shift_status.pack(anchor="w", pady=(SP_4, SP_0))

        # Integrated Action Buttons Row (Right Aligned in Top Bar)
        self.action_btn_frame = tk.Frame(top_bar, bg=BG_SURFACE_CARD)
        self.action_btn_frame.pack(side="right", pady=SP_4)

        self.btn_open_shift = create_btn_primary(
            self.action_btn_frame, text="Buka Shift Kasir Baru", size="md", command=self.open_shift_dialog
        )
        self.btn_open_shift.pack(side="left")

        self.btn_log_mov = create_btn_outline(
            self.action_btn_frame, text="Log Mutasi Kas", size="md", command=self.open_shift_cash_logs_dialog
        )

        self.btn_cash_mov = create_btn_secondary(
            self.action_btn_frame, text="Kas Masuk / Keluar (Non-POS)", size="md", command=self.open_cash_movement_dialog
        )

        self.btn_close_shift = create_btn_danger(
            self.action_btn_frame, text="Tutup Shift (X-Report)", size="md", command=self.open_close_shift_dialog
        )

        # Metrics Grid (2 Rows x 4 Columns)
        self.metrics_frame = tk.Frame(self.active_frame, bg=BG_SURFACE_CARD)
        self.metrics_frame.pack(fill="x", padx=SP_16, pady=(SP_0, SP_8))

        self.cards = {}
        metric_configs = [
            ("No. Shift & Station", "lbl_no", TEXT_PRIMARY),
            ("Modal Awal Kasir", "lbl_float", TEXT_PRIMARY),
            ("Penjualan Tunai (+)", "lbl_cash", TEXT_PRIMARY),
            ("Penerimaan Lain (+)", "lbl_other_inc", TEXT_PRIMARY),
            ("Beban Operasional (-)", "lbl_expenses", TEXT_PRIMARY),
            ("Setoran Brankas (-)", "lbl_drops", TEXT_PRIMARY),
            ("Omset Non-Tunai", "lbl_nontunai", TEXT_PRIMARY),
            ("Ekspektasi Kas di Laci", "lbl_drawer", TEXT_PRIMARY),
        ]

        for i, (title, key, color) in enumerate(metric_configs):
            box = tk.Frame(self.metrics_frame, bg=BG_INPUT_MUTED, highlightthickness=1, highlightbackground=BORDER_DEFAULT, padx=SP_8, pady=SP_4)
            row, col = divmod(i, 4)
            box.grid(row=row, column=col, padx=SP_4, pady=SP_4, sticky="nsew")

            tk.Label(box, text=title, font=FONT_MICRO, fg=TEXT_MUTED, bg=BG_INPUT_MUTED).pack(anchor="w")
            lbl_val = tk.Label(box, text="-", font=FONT_EMPHASIS, fg=color, bg=BG_INPUT_MUTED)
            lbl_val.pack(anchor="w", pady=(SP_4, SP_0))
            self.cards[key] = lbl_val

        for c in range(4):
            self.metrics_frame.columnconfigure(c, weight=1)

        # --- BOTTOM SECTION: SHIFT HISTORY ---
        history_card = ctk.CTkFrame(container, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        history_card.pack(fill="both", expand=True)

        hist_head = tk.Frame(history_card, bg=BG_SURFACE_CARD)
        hist_head.pack(fill="x", padx=SP_16, pady=(SP_8, SP_4))

        tk.Label(hist_head, text="Riwayat Shift Kasir Toko", font=FONT_EMPHASIS, fg=TEXT_PRIMARY, bg=BG_SURFACE_CARD).pack(side="left")

        btn_box = tk.Frame(hist_head, bg=BG_SURFACE_CARD)
        btn_box.pack(side="right")

        self.btn_reopen_shift = create_btn_danger(
            btn_box, text="Buka Tutup Shift", size="sm", command=self._reopen_selected_shift
        )
        self.btn_reopen_shift.pack(side="left", padx=(SP_0, SP_8))

        self.btn_close_selected = create_btn_danger(
            btn_box, text="Tutup Shift Terpilih", size="sm", command=self._close_selected_shift
        )
        self.btn_close_selected.pack(side="left", padx=(SP_0, SP_8))

        self.btn_reconcile_selected = create_btn_secondary(
            btn_box, text="Rekonsiliasi Kas (Supervisor)", size="sm", command=self._reconcile_selected_shift
        )
        self.btn_reconcile_selected.pack(side="left", padx=(SP_0, SP_8))

        btn_view_x = create_btn_secondary(
            btn_box, text="Cetak X-Report Shift", size="sm", command=self._view_selected_x_report
        )
        btn_view_x.pack(side="left")

        # --- Filter Bar: Status, Start Date, End Date ---
        filter_bar = tk.Frame(history_card, bg=BG_SURFACE_CARD)
        filter_bar.pack(fill="x", padx=SP_16, pady=(SP_0, scale_dpi(SP_8)))

        tk.Label(
            filter_bar, text="Status:",
            font=font_px(FONT_SIZE_BODY, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD,
        ).pack(side="left", padx=(SP_0, scale_dpi(SP_8)))
        status_wrap, self.cb_filter_status = create_combobox_input(
            filter_bar,
            values=["Semua Status", "OPEN (Shift Aktif)", "CLOSED (Selesai)"],
            height=INPUT_HEIGHT_MD,
            bg=BG_SURFACE_CARD,
        )
        self.cb_filter_status.current(0)
        status_wrap.configure(width=scale_dpi(180))
        status_wrap.pack(side="left", padx=(SP_0, scale_dpi(SP_16)))
        self._status_filter_wrap = status_wrap

        tk.Label(
            filter_bar, text="Periode:",
            font=font_px(FONT_SIZE_BODY, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD,
        ).pack(side="left", padx=(SP_0, scale_dpi(SP_8)))
        self.date_range_bar, self.ent_filter_start, self.ent_filter_end = create_date_range_input(
            filter_bar,
            bg=BG_SURFACE_CARD,
        )
        self.date_range_bar.pack(side="left")
        self.ent_filter_start.bind("<Double-Button-1>", lambda _e: self.date_range_bar.btn_start.invoke())
        self.ent_filter_end.bind("<Double-Button-1>", lambda _e: self.date_range_bar.btn_end.invoke())

        act_box = tk.Frame(filter_bar, bg=BG_SURFACE_CARD)
        act_box.pack(side="left", padx=(scale_dpi(SP_16), 0))
        self._filter_act_box = act_box
        self._btn_apply_filter = make_toolbar_button(
            act_box, create_btn_secondary, text="Tampilkan", command=self.load_history,
            bg=BG_SURFACE_CARD, height=INPUT_HEIGHT_MD, padx=SP_16, gap=SP_8, size="md",
        )
        self._btn_reset_filter = make_toolbar_button(
            act_box, create_btn_secondary, text="↺ Reset", command=self._reset_history_filter,
            bg=BG_SURFACE_CARD, height=INPUT_HEIGHT_MD, padx=SP_16, gap=0, size="md",
        )

        from desktop.views.pagination_helper import TablePaginator
        self.paginator = TablePaginator(history_card, self._render_history, page_size=25, bg=BG_SURFACE_CARD, fg=TEXT_PRIMARY)
        self.paginator.pack(fill="x", side="bottom", padx=SP_16, pady=(SP_4, SP_4))

        table_box = tk.Frame(history_card, bg=BG_SURFACE_CARD)
        table_box.pack(fill="both", expand=True, padx=SP_16, pady=(SP_0, SP_4))

        cols = ("no", "shift_num", "station", "cashier", "start", "end", "trxs", "total_sales", "status")
        self.tree_history = ttk.Treeview(table_box, columns=cols, show="headings", selectmode="browse")
        self.tree_history.heading("no", text="No.")
        self.tree_history.heading("shift_num", text="Shift")
        self.tree_history.heading("station", text="Station")
        self.tree_history.heading("cashier", text="Kasir")
        self.tree_history.heading("start", text="Waktu Buka")
        self.tree_history.heading("end", text="Waktu Tutup")
        self.tree_history.heading("trxs", text="Jml Trx")
        self.tree_history.heading("total_sales", text="Grand Total Sales")
        self.tree_history.heading("status", text="Status")

        self.tree_history.column("no", width=38, anchor="center")
        self.tree_history.column("shift_num", width=110, anchor="w")
        self.tree_history.column("station", width=75, anchor="center")
        self.tree_history.column("cashier", width=130, anchor="w")
        self.tree_history.column("start", width=125, anchor="center")
        self.tree_history.column("end", width=125, anchor="center")
        self.tree_history.column("trxs", width=70, anchor="center")
        self.tree_history.column("total_sales", width=120, anchor="e")
        self.tree_history.column("status", width=90, anchor="center")

        scroll_h = ttk.Scrollbar(table_box, orient="vertical", command=self.tree_history.yview)
        scroll_h_x = ttk.Scrollbar(table_box, orient="horizontal", command=self.tree_history.xview)
        self.tree_history.configure(yscrollcommand=scroll_h.set, xscrollcommand=scroll_h_x.set)

        scroll_h_x.pack(side="bottom", fill="x")
        self.tree_history.pack(side="left", fill="both", expand=True)
        scroll_h.pack(side="right", fill="y")
        setup_treeview_zebra_striping(self.tree_history)

        self.tree_history.bind("<<TreeviewSelect>>", self._on_history_select)
        self.tree_history.bind("<Double-1>", self._on_history_double_click)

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
                    text=f"SHIFT KEDALUWARSA / LINTAS HARI ({start_d}, +{days}h): #{shift['shift_number']} ({shift['register_no']}) - HARAP TUTUP SEGERA!",
                    fg=COLOR_DANGER
                )
            else:
                self.lbl_shift_status.configure(
                    text=f"SHIFT AKTIF: {shift['shift_number']} ({shift['register_no']}) - Kasir: {shift['user_name']}",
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
                + float(shift.get('total_point_sales', 0))
            )
            self.cards["lbl_nontunai"].configure(text=format_rupiah(nontunai))
            self.cards["lbl_drawer"].configure(text=format_rupiah(shift.get('expected_cash_drawer', 0)))

            self.btn_log_mov.pack(side="left", padx=(SP_0, SP_4))
            self.btn_cash_mov.pack(side="left", padx=(SP_0, SP_4))
            self.btn_close_shift.pack(side="left")
        else:
            self.lbl_shift_status.configure(text="Shift Kasir Sedang Ditutup", fg=COLOR_YELLOW)
            for lbl in self.cards.values():
                lbl.configure(text="-")

            self.btn_open_shift.pack(side="left")

        now_ts = time.monotonic()
        if not self.shift_history or (now_ts - getattr(self, "_last_hist_load_ts", 0.0)) > 15.0:
            self.load_history()

    def load_history(self):
        self._load_seq = getattr(self, "_load_seq", 0) + 1
        req_seq = self._load_seq
        self._last_hist_load_ts = time.monotonic()
        store_id = client_config.get("store_id", 1)

        status_val = None
        if hasattr(self, "cb_filter_status"):
            st_text = self.cb_filter_status.get()
            if "OPEN" in st_text:
                status_val = "OPEN"
            elif "CLOSED" in st_text:
                status_val = "CLOSED"

        start_date = None
        if hasattr(self, "ent_filter_start"):
            s_val = self.ent_filter_start.get().strip()
            if s_val:
                start_date = s_val

        end_date = None
        if hasattr(self, "ent_filter_end"):
            e_val = self.ent_filter_end.get().strip()
            if e_val:
                end_date = e_val

        def _fetch():
            return api_client.get_shift_history(
                store_id=store_id,
                status=status_val,
                start_date=start_date,
                end_date=end_date
            )

        def _update_ui(shifts):
            if not self.winfo_exists() or getattr(self, "_load_seq", 0) != req_seq:
                return
            self.shift_history = shifts or []
            self._render_history()

        def _on_error(err):
            if not self.winfo_exists() or getattr(self, "_load_seq", 0) != req_seq:
                return
            messagebox.showerror("Gagal Memuat Riwayat", f"Gagal memuat riwayat shift kasir:\n{err}", parent=self)

        run_in_background(_fetch, on_done=_update_ui, on_error=_on_error, root=self)

    def _reset_history_filter(self):
        if hasattr(self, "cb_filter_status"):
            self.cb_filter_status.current(0)
        if hasattr(self, "ent_filter_start"):
            self.ent_filter_start.delete(0, "end")
        if hasattr(self, "ent_filter_end"):
            self.ent_filter_end.delete(0, "end")
        self.load_history()

    def _on_history_select(self, event=None):
        selected = self.tree_history.selection()
        if not selected:
            return
        try:
            shift_id = int(selected[0])
            for s in self.shift_history:
                if s.get("id") == shift_id:
                    if s.get("status") == "OPEN":
                        self.btn_close_selected.configure(state="normal")
                    else:
                        self.btn_close_selected.configure(state="disabled")

                    if s.get("is_auto_closed") or s.get("status") == "CLOSED":
                        self.btn_reconcile_selected.configure(state="normal")
                    else:
                        self.btn_reconcile_selected.configure(state="disabled")
                    break
        except Exception:
            pass

    def _on_history_double_click(self, event=None):
        selected = self.tree_history.selection()
        if not selected:
            return
        try:
            shift_id = int(selected[0])
            for s in self.shift_history:
                if s.get("id") == shift_id:
                    if s.get("status") == "OPEN":
                        self._close_selected_shift()
                    else:
                        self._view_selected_x_report()
                    break
        except Exception:
            pass

    def _close_selected_shift(self):
        selected = self.tree_history.selection()
        if not selected:
            messagebox.showinfo("Pilih Data", "Pilih baris shift dengan status OPEN yang ingin ditutup!", parent=self)
            return

        shift_id = int(selected[0])
        target_shift_summary = None
        for s in self.shift_history:
            if s.get("id") == shift_id:
                target_shift_summary = s
                break

        if not target_shift_summary:
            messagebox.showerror("Error", "Data shift terpilih tidak ditemukan!", parent=self)
            return

        if target_shift_summary.get("status") != "OPEN":
            messagebox.showinfo(
                "Informasi",
                f"Shift #{target_shift_summary.get('shift_number')} sudah berstatus CLOSED.\n"
                "Gunakan tombol 'Cetak X-Report' untuk melihat laporan shift tersebut.",
                parent=self
            )
            return

        def _fetch():
            return api_client.get_shift_detail(shift_id)

        def _on_done(detail):
            if not self.winfo_exists():
                return
            self.open_close_shift_dialog(target_shift=detail)

        def _on_err(err):
            if not self.winfo_exists():
                return
            messagebox.showerror("Gagal", f"Tidak dapat mengambil rincian shift #{shift_id}: {err}", parent=self)

        run_in_background(_fetch, on_done=_on_done, on_error=_on_err, root=self)

    def _reopen_selected_shift(self):
        selected = self.tree_history.selection()
        if not selected:
            messagebox.showinfo("Pilih Data", "Pilih baris shift dengan status CLOSED yang ingin dibuka kembali!", parent=self)
            return

        shift_id = int(selected[0])
        target_shift_summary = None
        for s in self.shift_history:
            if s.get("id") == shift_id:
                target_shift_summary = s
                break

        if not target_shift_summary:
            messagebox.showerror("Error", "Data shift terpilih tidak ditemukan!", parent=self)
            return

        if target_shift_summary.get("status") == "OPEN":
            messagebox.showinfo("Informasi", f"Shift #{target_shift_summary.get('shift_number')} sudah dalam status terbuka (OPEN).", parent=self)
            return

        shift_num = target_shift_summary.get("shift_number", shift_id)
        register_no = target_shift_summary.get("register_no", "POS")

        if not messagebox.askyesno(
            "Konfirmasi Buka Kembali Shift",
            f"Apakah Anda yakin ingin MEMBATALKAN PENUTUPAN / MEMBUKA KEMBALI Shift #{shift_num} ({register_no})?\n\n"
            f"Perhatian:\n"
            f"• Status shift akan kembali menjadi TERBUKA (OPEN).\n"
            f"• Seluruh data kasir/transaksi dapat disesuaikan kembali.\n"
            f"• Syarat: Tutup Hari (EOD Z-Report) pada tanggal shift ini belum ditutup (atau sudah di-reopen).\n"
            f"• Register {register_no} tidak boleh sedang ditempati shift aktif lain.\n\n"
            f"Lanjutkan membuka kembali shift #{shift_num}?",
            parent=self
        ):
            return

        def _task():
            return api_client.reopen_shift(shift_id=shift_id, reason="Buka kembali shift dari Desktop UI")

        def _on_done(res):
            if not self.winfo_exists():
                return
            messagebox.showinfo(
                "Berhasil",
                f"Shift #{shift_num} ({register_no}) berhasil dibuka kembali ke status OPEN!\n"
                f"{res.get('message', 'Sukses')}",
                parent=self
            )
            if hasattr(self.main_app, "refresh_active_shift"):
                self.main_app.refresh_active_shift()
            self.load_history()

        def _on_err(err):
            if not self.winfo_exists():
                return
            messagebox.showerror("Gagal Buka Shift", str(err), parent=self)

        run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)

    def _render_history(self):
        self.tree_history.delete(*self.tree_history.get_children())

        page_items, start_idx = self.paginator.get_slice(self.shift_history)

        for idx, s in enumerate(page_items):
            status_display = s["status"]
            if s.get("is_auto_closed"):
                if not s.get("is_reconciled"):
                    status_display = "AUTO (Unreconciled)"
                else:
                    status_display = "CLOSED (Reconciled)"

            from desktop.locale_id import format_timestamp_short_id
            trx_val = int(s.get("total_transactions", 0))
            self.tree_history.insert("", "end", iid=str(s["id"]), values=(
                start_idx + idx + 1,
                s["shift_number"],
                s["register_no"],
                s["cashier_name"],
                format_timestamp_short_id(s.get("start_time")),
                format_timestamp_short_id(s.get("end_time")),
                f"{trx_val:,} Trx".replace(",", "."),
                format_rupiah(s["grand_total_sales"]),
                status_display
            ), tags=(get_zebra_tag(idx),))

        if getattr(self, "_auto_select_open_on_load", False):
            self._auto_select_open_on_load = False
            for s in page_items:
                if s.get("status") == "OPEN":
                    target_id = str(s["id"])
                    if self.tree_history.exists(target_id):
                        self.tree_history.selection_set(target_id)
                        self.tree_history.focus(target_id)
                        self.tree_history.see(target_id)
                        self._on_history_select()
                    break

    def filter_open_shifts_by_date(self, target_date_str: str):
        """Memfilter riwayat shift langsung ke status OPEN dan tanggal tertentu untuk penutupan shift manual."""
        if hasattr(self, "cb_filter_status"):
            self.cb_filter_status.set("OPEN (Shift Aktif)")
        if hasattr(self, "ent_filter_start"):
            self.ent_filter_start.delete(0, "end")
            self.ent_filter_start.insert(0, target_date_str)
        if hasattr(self, "ent_filter_end"):
            self.ent_filter_end.delete(0, "end")
            self.ent_filter_end.insert(0, target_date_str)
        self._auto_select_open_on_load = True
        self.load_history()

    def open_shift_dialog(self):
        # Guard: Jika shift sudah aktif untuk hari ini, tampilkan notifikasi dan batalkan
        current_shift = getattr(self.main_app, "active_shift", None)
        if current_shift and not current_shift.get("is_cross_day"):
            messagebox.showinfo(
                "Shift Kasir Masih Aktif",
                f"Sesi shift kasir saat ini sudah aktif:\n"
                f"• No. Shift: {current_shift.get('shift_number')}\n"
                f"• Register: {current_shift.get('register_no')}\n"
                f"• Kasir: {current_shift.get('user_name', '-')}\n\n"
                f"Anda tidak perlu membuka shift baru. Silakan lanjutkan transaksi di POS [F1], "
                f"atau lakukan Tutup Shift terlebih dahulu jika ingin mengakhiri sesi kasir.",
                parent=self
            )
            return

        if current_shift and current_shift.get("is_cross_day"):
            if not messagebox.askyesno(
                "Konfirmasi Shift Lintas Hari",
                f"Sistem mendeteksi shift sebelumnya ({current_shift.get('shift_number')} - {current_shift.get('register_no')}) belum ditutup dari hari kemarin.\n\n"
                f"Membuka shift baru sekarang akan MENUTUP OTOMATIS shift kemarin berstatus PENDING REKONSILIASI KAS.\n\n"
                f"Apakah Anda yakin ingin melanjutkan membuka shift baru?",
                parent=self,
                icon="warning"
            ):
                return

        dlg = StandardModal(
            self,
            title="Buka Sesi Shift Kasir Baru",
            width=520,
            height=340,
            icon_symbol="",
            resizable=False,
            scrollable=False,
        )

        input_font = font_px(FONT_SIZE_BODY)
        dlg.option_add("*TCombobox*Listbox.font", input_font)

        btn_start = create_btn_primary(
            dlg.bottom_bar, text="Buka Shift", size="md"
        )
        btn_start.pack(side="right", padx=(SP_8, SP_0))
        dlg._sync_footer_order()

        card = tk.Frame(dlg.card_container, bg=BG_MODAL_CANVAS, padx=scale_dpi(SP_8), pady=scale_dpi(SP_8))
        card.pack(fill="x")

        # Field 1: Pilihan Shift
        tk.Label(card, text="Pilihan Shift *", font=FONT_LABEL, fg=TEXT_PRIMARY, bg=BG_MODAL_CANVAS, anchor="w").pack(
            fill="x", pady=(0, scale_dpi(SP_4))
        )
        cb_wrap = tk.Frame(card, height=scale_dpi(INPUT_HEIGHT_MD), bg=BG_MODAL_CANVAS)
        cb_wrap.pack_propagate(False)
        cb_wrap.pack(fill="x", pady=(0, scale_dpi(SP_16)))
        cb_shift = ttk.Combobox(
            cb_wrap,
            values=["Shift 1 (Pagi)", "Shift 2 (Siang/Sore)", "Shift 3 (Malam)"],
            state="readonly",
            font=input_font,
        )
        cb_shift.current(0)
        cb_shift.pack(fill="both", expand=True)
        bind_readonly_combobox(cb_shift)

        # Field 2: Station / Register No (tetap bisa diedit)
        tk.Label(card, text="Station Register *", font=FONT_LABEL, fg=TEXT_PRIMARY, bg=BG_MODAL_CANVAS, anchor="w").pack(
            fill="x", pady=(0, scale_dpi(SP_4))
        )
        reg_val = client_config.get("station_id") or client_config.get("register_no") or "POS-01"
        wrap_reg, ent_reg = create_text_input(card, font=input_font)
        ent_reg.insert(0, reg_val)
        wrap_reg.pack(fill="x", pady=(0, scale_dpi(SP_16)))

        # Field 3: Modal Awal berformat Rp + pemisah ribuan saat diketik
        tk.Label(card, text="Modal Awal Kas (Float) *", font=FONT_LABEL, fg=TEXT_PRIMARY, bg=BG_MODAL_CANVAS, anchor="w").pack(
            fill="x", pady=(0, scale_dpi(SP_4))
        )
        wrap_float = tk.Frame(
            card,
            height=scale_dpi(INPUT_HEIGHT_MD),
            bg=BG_INPUT_FIELD,
            relief="flat",
            bd=0,
            highlightthickness=1,
            highlightbackground=BORDER_CONTROL,
            highlightcolor=BORDER_FOCUS,
        )
        wrap_float.pack_propagate(False)
        wrap_float.pack(fill="x")
        tk.Label(
            wrap_float,
            text="Rp",
            font=font_px(FONT_SIZE_BODY, "bold"),
            fg=TEXT_MUTED,
            bg=BG_INPUT_FIELD,
            padx=scale_dpi(SP_12),
        ).pack(side="left")
        ent_float = tk.Entry(
            wrap_float,
            font=input_font,
            justify="right",
            bg=BG_INPUT_FIELD,
            fg=TEXT_PRIMARY,
            relief="flat",
            bd=0,
            highlightthickness=0,
        )
        ent_float.pack(side="left", fill="both", expand=True, padx=(0, scale_dpi(SP_12)))
        ent_float._border_wrap = wrap_float
        ent_float.insert(0, _format_id_thousands("100000"))

        _nav_keys = frozenset({
            "Left", "Right", "Up", "Down", "Home", "End", "Tab", "Return", "Escape",
            "Shift_L", "Shift_R", "Control_L", "Control_R", "Alt_L", "Alt_R",
        })

        def _format_float_entry(event=None):
            if event is not None and getattr(event, "keysym", "") in _nav_keys:
                return
            cur_text = ent_float.get()
            if not cur_text or any(ch not in "0123456789., " for ch in cur_text):
                return
            cursor_idx = ent_float.index(tk.INSERT)
            sig_right = sum(1 for ch in cur_text[cursor_idx:] if ch.isdigit() or ch == ",")
            formatted = _format_id_thousands(cur_text)
            if formatted != cur_text:
                ent_float.delete(0, "end")
                ent_float.insert(0, formatted)
                new_idx = len(formatted)
                remaining = sig_right
                while new_idx > 0 and remaining > 0:
                    new_idx -= 1
                    if formatted[new_idx].isdigit() or formatted[new_idx] == ",":
                        remaining -= 1
                ent_float.icursor(new_idx)

        ent_float.bind("<KeyRelease>", _format_float_entry)
        ent_float.bind(
            "<FocusIn>",
            lambda _e: wrap_float.configure(
                highlightthickness=2, highlightbackground=BORDER_FOCUS, highlightcolor=BORDER_FOCUS
            ),
            add="+",
        )
        ent_float.bind(
            "<FocusOut>",
            lambda _e: (
                _format_float_entry(),
                wrap_float.configure(
                    highlightthickness=1, highlightbackground=BORDER_CONTROL, highlightcolor=BORDER_FOCUS
                ),
            ),
            add="+",
        )

        # Tidak di-pack saat kosong agar tidak menambah ruang kosong di atas footer
        lbl_loading = tk.Label(card, text="", font=FONT_LABEL, fg=COLOR_YELLOW, bg=BG_MODAL_CANVAS, anchor="w")

        def _fit_height():
            if not dlg.winfo_exists():
                return
            dlg.update_idletasks()
            req_h = card.winfo_reqheight() + dlg.bottom_bar.winfo_reqheight() + scale_dpi(24)
            _mx, _my, _sw, sh = _get_monitor_for_window(dlg)
            try:
                tk_sh = int(dlg.winfo_screenheight())
                eff_sh = min(sh, tk_sh) if tk_sh > 0 else sh
            except Exception:
                eff_sh = sh
            max_h = int(eff_sh * 0.90)
            target_h = min(req_h, max_h)
            dlg.minsize(dlg.modal_width, target_h)
            dlg.modal_height = target_h
            dlg.geometry(f"{dlg.modal_width}x{target_h}")
            center_window(dlg, dlg.modal_width, target_h, self)

        _fit_height()
        dlg.after_idle(_fit_height)

        # Focus & Ergonomics
        ent_float.focus_set()
        ent_float.select_range(0, "end")

        def _submit():
            try:
                raw_float = ent_float.get().strip() or "0"
                val_float = parse_rupiah_input(raw_float)
                if val_float < 0:
                    messagebox.showerror("Gagal", "Modal awal tidak boleh bernilai minus!", parent=dlg)
                    return
            except ValueError:
                messagebox.showerror("Gagal", "Modal awal harus berupa nominal angka valid!", parent=dlg)
                return

            parts = cb_shift.get().strip().split()
            shift_num = f"{parts[0]} {parts[1]}" if len(parts) >= 2 else (cb_shift.get().strip() or "Shift 1")
            reg_no = ent_reg.get().strip() or client_config.get("station_id") or client_config.get("register_no") or "POS-01"
            store_id = client_config.get("store_id", 1)

            # Sinkronkan station_id & register_no lokal dan simpan ke file konfigurasi (gemini.md Bab 5.3)
            client_config["register_no"] = reg_no
            client_config["station_id"] = reg_no
            save_client_config(client_config)

            btn_start.configure(state="disabled", text="Membuka Shift...")
            cb_shift.configure(state="disabled")
            ent_reg.configure(state="disabled")
            ent_float.configure(state="disabled")
            lbl_loading.configure(text="Sedang mendaftarkan sesi shift ke database...")
            if not lbl_loading.winfo_manager():
                lbl_loading.pack(fill="x", pady=(scale_dpi(SP_8), 0))
            _fit_height()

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
                    user = getattr(self.main_app, "current_user", None) or getattr(self.main_app, "active_user", None)
                    if user:
                        cashier_name = user.get("full_name") or user.get("username", "Kasir")

                    send_shift_open_notification(
                        store_name=store_name,
                        shift_number=shift_num,
                        register_no=reg_no,
                        cashier_name=cashier_name,
                        initial_float=val_float
                    )
                except Exception as tg_err:
                    logger.warning(f"[Telegram Shift Open Error]: {tg_err}")

                messagebox.showinfo("Sukses", "Shift kasir berhasil dibuka!", parent=dlg)
                dlg.close_modal()
                if res and isinstance(res, dict):
                    shift_data = res.get("shift", res)
                    if isinstance(shift_data, dict):
                        if "id" not in shift_data:
                            shift_data["id"] = res.get("id") or res.get("shift_id")
                        self.main_app.active_shift = shift_data

                def _after_shift_refresh(_res):
                    if self.main_app.winfo_exists():
                        self.main_app.switch_to_tab("pos")

                self.main_app.refresh_active_shift(on_done_callback=_after_shift_refresh)

            def _on_err(err):
                if not dlg.winfo_exists():
                    return
                lbl_loading.configure(text="")
                if lbl_loading.winfo_manager():
                    lbl_loading.pack_forget()
                _fit_height()
                btn_start.configure(state="normal", text="Buka Shift")
                cb_shift.configure(state="readonly")
                ent_reg.configure(state="normal")
                ent_float.configure(state="normal")
                show_error("Gagal Buka Shift", err, parent=dlg)

            run_in_background(_task, on_done=_on_done, on_error=_on_err, root=dlg)

        btn_start.configure(command=_submit)
        ent_float.bind("<Return>", lambda e: _submit())
        ent_reg.bind("<Return>", lambda e: _submit())
        cb_shift.bind("<Return>", lambda e: _submit())

    def open_cash_movement_dialog(self):
        """Dialog Terpadu Pencatatan Kas Masuk & Kas Keluar Non-POS (Beban Operasional & Pendapatan Lain-lain)."""
        shift = self.main_app.active_shift
        if not shift:
            messagebox.showwarning("Perhatian", "Tidak ada sesi shift kasir yang aktif!", parent=self)
            return

        dlg = StandardModal(
            self,
            title="Pencatatan Arus Kas Kasir (Non-POS)",
            width=560,
            height=480,
            icon_symbol="",
            resizable=False,
            scrollable=False,
        )

        input_font = font_px(FONT_SIZE_BODY)
        dlg.option_add("*TCombobox*Listbox.font", input_font)

        btn_save = create_btn_save(
            dlg.bottom_bar, text="Simpan Mutasi Kas", size="md"
        )
        btn_save.pack(side="right", padx=(SP_8, SP_0))
        dlg._sync_footer_order()

        card = tk.Frame(dlg.card_container, bg=BG_MODAL_CANVAS, padx=scale_dpi(SP_8), pady=scale_dpi(SP_8))
        card.pack(fill="x")

        # Field 1: Mode Transaksi (label di atas)
        tk.Label(card, text="Tipe Arus Kas *", font=FONT_LABEL, fg=TEXT_PRIMARY, bg=BG_MODAL_CANVAS, anchor="w").pack(
            fill="x", pady=(0, scale_dpi(SP_4))
        )

        mode_var = tk.StringVar(value="EXPENSE")

        mode_frame = tk.Frame(card, bg=BG_MODAL_CANVAS)
        mode_frame.pack(fill="x", pady=(0, scale_dpi(SP_16)))
        mode_frame.columnconfigure(0, weight=1)
        mode_frame.columnconfigure(1, weight=1)

        rb_expense = tk.Radiobutton(
            mode_frame, text="Kas Keluar (Beban)", variable=mode_var, value="EXPENSE",
            font=FONT_LABEL, fg=TEXT_PRIMARY, bg=BG_MODAL_CANVAS, activebackground=BG_MODAL_CANVAS, anchor="w"
        )
        rb_expense.grid(row=0, column=0, sticky="w", padx=(SP_0, SP_8))

        rb_income = tk.Radiobutton(
            mode_frame, text="Kas Masuk (Penerimaan)", variable=mode_var, value="OTHER_INCOME",
            font=FONT_LABEL, fg=TEXT_PRIMARY, bg=BG_MODAL_CANVAS, activebackground=BG_MODAL_CANVAS, anchor="w"
        )
        rb_income.grid(row=0, column=1, sticky="w")

        rb_internal = tk.Radiobutton(
            mode_frame, text="Internal Kasir (Brankas / Modal)", variable=mode_var, value="INTERNAL",
            font=FONT_LABEL, fg=TEXT_PRIMARY, bg=BG_MODAL_CANVAS, activebackground=BG_MODAL_CANVAS, anchor="w"
        )
        rb_internal.grid(row=1, column=0, columnspan=2, sticky="w", pady=(scale_dpi(SP_4), SP_0))

        # Preset Category Lists
        expense_presets = [
            "Pembayaran Listrik PLN / Token Listrik",
            "Pembayaran Internet & WiFi Toko",
            "Pembayaran Air PDAM",
            "Iuran Kebersihan, Keamanan & Sampah",
            "Pembelian Plastik Kresek, Lakban & Kertas Thermal",
            "Perlengkapan & ATK Toko",
            "Konsumsi Lembur & Operasional Kasir",
            "Perbaikan / Pemeliharaan Sarana Toko",
            "Biaya Operasional Kasir Lain-lain"
        ]

        income_presets = [
            "Pemasukan Sewa Teras / Lapak Depan Toko",
            "Pemasukan Penjualan Kardus, Jerigen & Botol Bekas",
            "Pendapatan Parkir Toko / Jasa Titip",
            "Komisi / Fee Jasa Ekspedisi / PPOB",
            "Pemasukan Kas Lain-lain"
        ]

        internal_presets = [
            "CASH_DROP (Setoran uang ke brankas)",
            "FLOAT_ADD (Tambah modal uang kasir)"
        ]

        # Field 2: Kategori Mutasi
        lbl_cat = tk.Label(card, text="Kategori Pengeluaran *", font=FONT_LABEL, fg=TEXT_PRIMARY, bg=BG_MODAL_CANVAS, anchor="w")
        lbl_cat.pack(fill="x", pady=(0, scale_dpi(SP_4)))

        cb_cat_wrap, cb_cat = create_combobox_input(card, values=expense_presets, state="normal", font=input_font)
        cb_cat.current(0)
        cb_cat_wrap.pack(fill="x", pady=(0, scale_dpi(SP_16)))

        # Field 3: Nominal Uang (Rp + pemisah ribuan)
        amt_hdr = tk.Frame(card, bg=BG_MODAL_CANVAS)
        amt_hdr.pack(fill="x", pady=(0, scale_dpi(SP_4)))
        tk.Label(amt_hdr, text="Nominal Uang (Rp) *", font=FONT_LABEL, fg=TEXT_PRIMARY, bg=BG_MODAL_CANVAS, anchor="w").pack(side="left")
        lbl_preview_amt = tk.Label(amt_hdr, text="Rp 0", font=FONT_LABEL, fg=COLOR_SUCCESS, bg=BG_MODAL_CANVAS)
        lbl_preview_amt.pack(side="right")

        wrap_amt = tk.Frame(
            card,
            height=scale_dpi(INPUT_HEIGHT_MD),
            bg=BG_INPUT_FIELD,
            relief="flat",
            bd=0,
            highlightthickness=1,
            highlightbackground=BORDER_CONTROL,
            highlightcolor=BORDER_FOCUS,
        )
        wrap_amt.pack_propagate(False)
        wrap_amt.pack(fill="x", pady=(0, scale_dpi(SP_16)))
        tk.Label(
            wrap_amt, text="Rp", font=font_px(FONT_SIZE_BODY, "bold"),
            fg=TEXT_MUTED, bg=BG_INPUT_FIELD, padx=scale_dpi(SP_12)
        ).pack(side="left")
        ent_amt = tk.Entry(
            wrap_amt, font=input_font, justify="right",
            bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="flat", bd=0, highlightthickness=0
        )
        ent_amt.pack(side="left", fill="both", expand=True, padx=(0, scale_dpi(SP_12)))
        ent_amt._border_wrap = wrap_amt

        _nav_keys = frozenset({
            "Left", "Right", "Up", "Down", "Home", "End", "Tab", "Return", "Escape",
            "Shift_L", "Shift_R", "Control_L", "Control_R", "Alt_L", "Alt_R",
        })

        def _on_amt_change(e=None):
            if e is None or getattr(e, "keysym", "") not in _nav_keys:
                cur_text = ent_amt.get()
                if cur_text and all(ch in "0123456789., " for ch in cur_text):
                    cursor_idx = ent_amt.index(tk.INSERT)
                    sig_right = sum(1 for ch in cur_text[cursor_idx:] if ch.isdigit() or ch == ",")
                    formatted = _format_id_thousands(cur_text)
                    if formatted != cur_text:
                        ent_amt.delete(0, "end")
                        ent_amt.insert(0, formatted)
                        new_idx = len(formatted)
                        remaining = sig_right
                        while new_idx > 0 and remaining > 0:
                            new_idx -= 1
                            if formatted[new_idx].isdigit() or formatted[new_idx] == ",":
                                remaining -= 1
                        ent_amt.icursor(new_idx)
            raw = ent_amt.get().strip()
            if not raw:
                lbl_preview_amt.configure(text="Rp 0")
                return
            try:
                v = parse_rupiah_input(raw)
                lbl_preview_amt.configure(text=format_rupiah(v))
            except Exception:
                lbl_preview_amt.configure(text="Format angka tidak valid")

        ent_amt.bind("<KeyRelease>", _on_amt_change)
        ent_amt.bind(
            "<FocusIn>",
            lambda _e: wrap_amt.configure(highlightthickness=2, highlightbackground=BORDER_FOCUS, highlightcolor=BORDER_FOCUS),
            add="+",
        )
        ent_amt.bind(
            "<FocusOut>",
            lambda _e: (
                _on_amt_change(),
                wrap_amt.configure(highlightthickness=1, highlightbackground=BORDER_CONTROL, highlightcolor=BORDER_FOCUS),
            ),
            add="+",
        )

        # Field 4: Nama Pihak (Penerima / Pembayar)
        lbl_person = tk.Label(card, text="Dibayarkan Kepada", font=FONT_LABEL, fg=TEXT_PRIMARY, bg=BG_MODAL_CANVAS, anchor="w")
        lbl_person.pack(fill="x", pady=(0, scale_dpi(SP_4)))

        wrap_person, ent_person = create_text_input(card, font=input_font)
        wrap_person.pack(fill="x", pady=(0, scale_dpi(SP_16)))

        # Field 5: Catatan / Keterangan
        tk.Label(card, text="Catatan / Keperluan", font=FONT_LABEL, fg=TEXT_PRIMARY, bg=BG_MODAL_CANVAS, anchor="w").pack(
            fill="x", pady=(0, scale_dpi(SP_4))
        )
        wrap_notes, ent_notes = create_text_input(card, font=input_font)
        wrap_notes.pack(fill="x")

        # Update Form Mode dynamic switch
        def _update_mode():
            m = mode_var.get()
            if m == "EXPENSE":
                lbl_cat.configure(text="Kategori Pengeluaran *")
                cb_cat.configure(values=expense_presets, state="normal")
                cb_cat.set(expense_presets[0])
                lbl_person.configure(text="Dibayarkan Kepada")
                btn_save.configure(text="Simpan Kas Keluar (BKK)")
            elif m == "OTHER_INCOME":
                lbl_cat.configure(text="Kategori Pemasukan *")
                cb_cat.configure(values=income_presets, state="normal")
                cb_cat.set(income_presets[0])
                lbl_person.configure(text="Diterima Dari")
                btn_save.configure(text="Simpan Kas Masuk (BKM)")
            else:
                lbl_cat.configure(text="Jenis Mutasi Internal *")
                cb_cat.configure(values=internal_presets, state="readonly")
                cb_cat.set(internal_presets[0])
                lbl_person.configure(text="Petugas Penyerah/Penerima")
                btn_save.configure(text="Simpan Mutasi Internal")

        rb_expense.configure(command=_update_mode)
        rb_income.configure(command=_update_mode)
        rb_internal.configure(command=_update_mode)

        lbl_loading = tk.Label(card, text="", font=FONT_LABEL, fg=COLOR_YELLOW, bg=BG_MODAL_CANVAS, anchor="w")

        fit_modal_height(dlg, card, self)
        dlg.after_idle(lambda: fit_modal_height(dlg, card, self))

        def _submit_cash_move():
            raw_amt = ent_amt.get().strip()
            if not raw_amt:
                messagebox.showerror("Gagal", "Nominal mutasi kas wajib diisi!", parent=dlg)
                ent_amt.focus_set()
                return
            try:
                amt = parse_rupiah_input(raw_amt)
                if amt <= 0:
                    messagebox.showerror("Gagal", "Nominal mutasi harus lebih besar dari Rp 0!", parent=dlg)
                    ent_amt.focus_set()
                    return
            except Exception:
                messagebox.showerror("Gagal", f"Nominal mutasi '{raw_amt}' tidak valid! Masukkan angka nominal yang benar.", parent=dlg)
                ent_amt.focus_set()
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
                mov_type = "CASH_DROP" if "CASH_DROP" in cat_val else "FLOAT_ADD"

            btn_save.configure(state="disabled", text="Menyimpan...")
            ent_amt.configure(state="disabled")
            cb_cat.configure(state="disabled")
            ent_person.configure(state="disabled")
            ent_notes.configure(state="disabled")
            lbl_loading.configure(text="Sedang mencatat arus kas ke database...")
            if not lbl_loading.winfo_manager():
                lbl_loading.pack(fill="x", pady=(scale_dpi(SP_8), 0))
            fit_modal_height(dlg, card, self)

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
                    cashier_name = str(shift.get("cashier_name") or shift.get("user_name") or "-")
                    if cashier_name == "-":
                        user = getattr(self.main_app, "current_user", None) or getattr(self.main_app, "active_user", None)
                        if user:
                            cashier_name = user.get("full_name") or user.get("username", "Kasir")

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
                    logger.warning(f"[Telegram Cash Move Error]: {tg_err}")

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
                if lbl_loading.winfo_manager():
                    lbl_loading.pack_forget()
                fit_modal_height(dlg, card, self)
                btn_save.configure(state="normal", text="Simpan Mutasi Kas")
                ent_amt.configure(state="normal")
                cb_cat.configure(state="readonly" if mode_var.get() == "INTERNAL" else "normal")
                ent_person.configure(state="normal")
                ent_notes.configure(state="normal")
                show_error("Gagal Mutasi Kas", err, parent=dlg)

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
            icon_symbol="",
            resizable=True
        )

        btn_close = create_btn_secondary(
            dlg.bottom_bar, text="Tutup", size="md", command=dlg.close_modal
        )
        btn_close.pack(side="right", padx=(SP_0, SP_8))

        card = tk.Frame(dlg.card_container, bg=BG_MODAL_CANVAS, padx=SP_16, pady=SP_8, relief="flat", bd=0)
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
        scroll_x = ttk.Scrollbar(card, orient="horizontal", command=tree.xview)
        tree.configure(yscrollcommand=scroll_y.set, xscrollcommand=scroll_x.set)

        scroll_x.pack(side="bottom", fill="x")
        tree.pack(side="left", fill="both", expand=True)
        scroll_y.pack(side="right", fill="y")
        setup_treeview_zebra_striping(tree)

        lbl_status = tk.Label(dlg.card_container, text="Memuat riwayat mutasi...", font=FONT_CAPTION, fg=TEXT_MUTED, bg=BG_MODAL_CANVAS)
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
                lbl_status.pack(pady=SP_4)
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

    def open_close_shift_dialog(self, target_shift=None):
        if target_shift is None:
            shift = getattr(self.main_app, "active_shift", None)
            if not shift:
                messagebox.showwarning("Perhatian", "Tidak ada sesi shift yang dapat ditutup!", parent=self)
                return

            pos_v = getattr(self.main_app, "views", {}).get("pos")
            if pos_v and getattr(pos_v, "cart", None) and len(pos_v.cart) > 0:
                messagebox.showwarning(
                    "Transaksi Belum Selesai",
                    "Masih ada item transaksi belanjaan di keranjang POS [F1].\n\n"
                    "Selesaikan transaksi (Bayar) atau batalkan dengan otorisasi supervisor sebelum menutup shift kasir!",
                    parent=self
                )
                return
            from desktop.views.pos_view import has_pending_sales_on_disk
            has_pending = bool(pos_v and getattr(pos_v, "pending_sales", None)) or (pos_v is None and has_pending_sales_on_disk())
            if has_pending:
                messagebox.showwarning(
                    "Transaksi Pending Belum Selesai",
                    "Masih ada transaksi menggantung di antrean Pending [F3] POS.\n\n"
                    "Selesaikan (Recall & Bayar) atau hapus dengan otorisasi supervisor sebelum menutup shift kasir!",
                    parent=self
                )
                return

            shift_id = shift.get("id")
            if not shift_id:
                messagebox.showwarning("Perhatian", "Data sesi shift aktif tidak valid!", parent=self)
                return

            def _fetch_fresh():
                return api_client.get_shift_detail(shift_id)

            def _on_done(fresh_detail):
                if not self.winfo_exists():
                    return
                d = fresh_detail if isinstance(fresh_detail, dict) else shift
                if isinstance(fresh_detail, dict) and hasattr(self.main_app, "active_shift") and self.main_app.active_shift:
                    self.main_app.active_shift.update(fresh_detail)
                self.open_close_shift_dialog(target_shift=d)

            def _on_err(_err):
                if self.winfo_exists():
                    self.open_close_shift_dialog(target_shift=shift)

            run_in_background(_fetch_fresh, on_done=_on_done, on_error=_on_err, root=self)
            return

        shift = target_shift
        shift_id = shift["id"]
        shift_num = shift.get("shift_number", "-")
        register_no = shift.get("register_no", "-")
        cashier_name = shift.get("cashier_name") or shift.get("user_name") or "-"
        shift_user_id = shift.get("user_id")

        current_user = getattr(self.main_app, "current_user", None) or getattr(self.main_app, "active_user", None) or getattr(api_client, "user", None) or {}
        current_user_id = current_user.get("id")
        current_role = current_user.get("role") or ""
        if isinstance(current_role, dict):
            current_role = current_role.get("name", "")
        is_admin_or_sup = str(current_role).strip().lower() in (
            "admin", "administrator", "supervisor", "supervisor toko", "superadmin", "owner", "manager"
        )
        is_owner = bool(shift_user_id and current_user_id and shift_user_id == current_user_id)
        is_cross_day = bool(shift.get("is_cross_day", False))
        days_open = shift.get("days_open", 0)

        start_date_str = shift.get("start_date") or ""
        if not start_date_str and shift.get("start_time"):
            start_date_str = str(shift.get("start_time"))[:10]
        today_str = get_today_wib().strftime("%Y-%m-%d")

        def _fmt_iso_date(iso_str: str) -> str:
            try:
                return format_date_id(datetime.date.fromisoformat(str(iso_str)[:10]))
            except Exception:
                return str(iso_str or "-")

        start_date_disp = _fmt_iso_date(start_date_str)
        today_disp = format_date_id(get_today_wib())
        needs_sup_auth = bool(is_cross_day or not is_owner)

        modal_title = f"Tutup Shift #{shift_num} ({register_no})"
        modal_sub = f"Kasir: {cashier_name} | Rekonsiliasi Kas Laci & Cetak X-Report"
        if is_cross_day:
            modal_sub = f"Shift dibuka pada {start_date_disp} (+{days_open} hari lalu). Diperlukan otorisasi Supervisor/Admin."

        modal_h = 790 if needs_sup_auth else 560
        dlg = StandardModal(
            self,
            title=modal_title,
            subtitle=modal_sub,
            width=720,
            height=modal_h,
            icon_symbol="",
            resizable=True,
            scrollable=True
        )

        # ui-ux-rules: sekunder (Batal) di kiri, aksi utama (Primary) di kanan
        btn_close = create_btn_primary(
            dlg.bottom_bar, text="Tutup Shift & Cetak X-Report", size="sm"
        )
        btn_close.pack(side="right", padx=(SP_8, SP_0))
        dlg._sync_footer_order()

        # Main card container
        card = tk.Frame(
            dlg.card_container,
            bg=BG_MODAL_CARD,
            padx=SP_16,
            pady=SP_8
        )
        card.pack(fill="both", expand=True)

        # Banner ringkas jika lintas hari atau milik kasir lain
        if needs_sup_auth:
            if is_cross_day:
                alert_txt = f"SHIFT KEDALUWARSA / LINTAS HARI (+{days_open} HARI) — Konfirmasi tanggal pembukuan & otorisasi supervisor di bawah."
            else:
                alert_txt = f"OTORISASI DIPERLUKAN — Penutupan shift milik kasir '{cashier_name}'."
            alert_frame = tk.Frame(
                card, bg=BG_ERROR, padx=SP_12, pady=SP_8,
                relief="flat", bd=0, highlightthickness=1, highlightbackground=BORDER_ERROR_LIGHT
            )
            alert_frame.pack(fill="x", pady=(SP_0, SP_8))
            tk.Label(
                alert_frame, text="[!]", font=FONT_LABEL,
                fg=TEXT_ERROR, bg=BG_ERROR, anchor="nw"
            ).pack(side="left", anchor="n", padx=(SP_0, SP_8))
            lbl_alert = tk.Label(
                alert_frame, text=alert_txt, font=FONT_LABEL,
                fg=TEXT_ERROR, bg=BG_ERROR, anchor="w", justify="left",
                wraplength=scale_dpi(620)
            )
            lbl_alert.pack(side="left", fill="x", expand=True)
            alert_frame.bind(
                "<Configure>",
                lambda e, lbl=lbl_alert: lbl.configure(wraplength=max(scale_dpi(240), e.width - scale_dpi(56))),
                add="+"
            )

        # Rincian Kas Laci Kasir (2 kolom agar tidak pernah terpotong, warna netral)
        exp_drawer = float(shift.get("expected_cash_drawer", shift.get("expected_cash_in_drawer", 0)))
        exp_box = tk.Frame(
            card, bg=BG_MAIN, padx=SP_12, pady=SP_8,
            relief="flat", bd=0, highlightthickness=1, highlightbackground=BORDER_DEFAULT
        )
        exp_box.pack(fill="x", pady=(SP_0, SP_8))

        head_row = tk.Frame(exp_box, bg=BG_MAIN)
        head_row.pack(fill="x")
        tk.Label(head_row, text="Rincian Kas Laci Kasir", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_MAIN).pack(side="left")
        tk.Label(head_row, text=f"Target Kas di Laci: {format_rupiah(exp_drawer)}", font=FONT_SECTION, fg=COLOR_PRIMARY, bg=BG_MAIN).pack(side="right")

        f_init = float(shift.get("initial_cash_float", shift.get("initial_float", 0)))
        f_sales = float(shift.get("total_cash_sales", 0))
        f_other = float(shift.get("other_incomes", 0))
        f_exp = float(shift.get("expenses", shift.get("paid_outs", 0)))
        f_drop = float(shift.get("cash_drops", 0))

        breakdown_lines = [
            ("Modal Awal (Float)", format_rupiah(f_init)),
            ("Penjualan Tunai (+)", format_rupiah(f_sales)),
            ("Penerimaan Lain (+)", format_rupiah(f_other)),
            ("Beban Operasional (-)", format_rupiah(f_exp)),
            ("Setoran Brankas (-)", format_rupiah(f_drop)),
        ]

        b_grid = tk.Frame(exp_box, bg=BG_MAIN)
        b_grid.pack(fill="x", pady=(SP_4, SP_0))
        b_grid.columnconfigure(0, weight=1, uniform="brk")
        b_grid.columnconfigure(1, weight=1, uniform="brk")
        for i, (label_txt, val_txt) in enumerate(breakdown_lines):
            cell = tk.Frame(b_grid, bg=BG_MAIN)
            cell.grid(row=i // 2, column=i % 2, sticky="ew", padx=(SP_0, SP_12 if i % 2 == 0 else SP_0), pady=SP_4)
            tk.Label(cell, text=label_txt, font=FONT_SMALL, fg=TEXT_SECONDARY, bg=BG_MAIN, anchor="w").pack(side="left")
            tk.Label(cell, text=val_txt, font=FONT_SMALL, fg=TEXT_PRIMARY, bg=BG_MAIN, anchor="e").pack(side="right")

        def _parse_input_amount(val_str: str) -> float:
            try:
                return parse_rupiah_input(val_str)
            except Exception:
                return 0.0

        def _set_inline_error(lbl: tk.Label, msg: str, box=None):
            if msg:
                lbl.configure(text=msg)
                if not lbl.winfo_manager():
                    lbl.pack(fill="x", pady=(SP_4, SP_0))
                if box is not None:
                    box.configure(highlightthickness=2, highlightbackground=BORDER_ERROR, highlightcolor=BORDER_ERROR)
            else:
                lbl.configure(text="")
                if lbl.winfo_manager():
                    lbl.pack_forget()
                if box is not None:
                    box.configure(highlightthickness=1, highlightbackground=BORDER_CONTROL, highlightcolor=BORDER_FOCUS)
            if hasattr(dlg.card_container, "_sync_scroll"):
                dlg.card_container._sync_scroll()

        # 1. Input Hasil Hitung Fisik Uang di Laci (tanpa card bersarang)
        actual_sec = tk.Frame(card, bg=BG_MODAL_CARD)
        actual_sec.pack(fill="x", pady=(SP_0, SP_8))

        tk.Label(
            actual_sec,
            text="Hasil Hitung Fisik Uang di Laci (Wajib) *",
            font=FONT_LABEL,
            fg=TEXT_PRIMARY,
            bg=BG_MODAL_CARD,
            anchor="w"
        ).pack(fill="x", pady=(SP_0, SP_4))

        ent_row = tk.Frame(actual_sec, bg=BG_MODAL_CARD)
        ent_row.pack(fill="x")

        actual_box = tk.Frame(
            ent_row,
            bg=BG_SURFACE_CARD,
            relief="flat",
            bd=0,
            highlightthickness=1,
            highlightbackground=BORDER_CONTROL,
            highlightcolor=BORDER_FOCUS
        )
        actual_box.pack(side="left", fill="x", expand=True)

        tk.Label(
            actual_box,
            text="Rp",
            font=FONT_SUBTITLE,
            fg=TEXT_MUTED,
            bg=BG_SURFACE_CARD,
            padx=SP_12
        ).pack(side="left")

        ent_actual = tk.Entry(
            actual_box,
            font=FONT_SUBTITLE,
            justify="right",
            bg=BG_SURFACE_CARD,
            fg=TEXT_PRIMARY,
            relief="flat",
            bd=0,
            highlightthickness=0
        )
        ent_actual.pack(side="left", fill="x", expand=True, padx=(SP_0, SP_12), ipady=4)

        actual_err_holder = tk.Frame(actual_sec, bg=BG_MODAL_CARD)
        actual_err_holder.pack(fill="x")
        lbl_actual_err = tk.Label(actual_err_holder, text="", font=FONT_CAPTION, fg=TEXT_ERROR, bg=BG_MODAL_CARD, anchor="w", justify="left")

        def _on_actual_focus_in(_e=None):
            # Hapus ring global Entry agar tidak terjadi border ganda di dalam actual_box
            ent_actual.after_idle(lambda: ent_actual.winfo_exists() and ent_actual.configure(highlightthickness=0))
            if not lbl_actual_err.cget("text"):
                actual_box.configure(highlightthickness=2, highlightbackground=BORDER_FOCUS, highlightcolor=BORDER_FOCUS)

        def _on_actual_focus_out(_e=None):
            if not lbl_actual_err.cget("text"):
                actual_box.configure(highlightthickness=1, highlightbackground=BORDER_CONTROL, highlightcolor=BORDER_FOCUS)

        ent_actual.bind("<FocusIn>", _on_actual_focus_in, add="+")
        ent_actual.bind("<FocusOut>", _on_actual_focus_out, add="+")

        def _set_exact_target():
            raw_target = (
                str(int(round(exp_drawer)))
                if abs(exp_drawer - round(exp_drawer)) < 0.005
                else f"{exp_drawer:.2f}".replace(".", ",")
            )
            ent_actual.delete(0, "end")
            ent_actual.insert(0, _format_id_thousands(raw_target))
            _set_inline_error(lbl_actual_err, "", actual_box)
            _calc_diff()
            ent_actual.focus_set()
            ent_actual.icursor("end")

        btn_match_target = create_btn_outline(
            ent_row,
            text="Sama Target",
            size="sm",
            command=_set_exact_target
        )
        btn_match_target.pack(side="left", padx=(SP_8, SP_0))

        # Live Difference Banner
        lbl_diff_box = tk.Frame(
            actual_sec, bg=BG_INPUT_MUTED, relief="flat", bd=0,
            highlightthickness=1, highlightbackground=BORDER_DEFAULT, padx=SP_12, pady=SP_4
        )
        lbl_diff_box.pack(fill="x", pady=(SP_4, SP_0))

        lbl_diff = tk.Label(
            lbl_diff_box,
            text="Masukkan nominal fisik kas di atas untuk menghitung selisih",
            font=FONT_LABEL,
            fg=TEXT_MUTED,
            bg=BG_INPUT_MUTED,
            anchor="w",
            justify="left",
            wraplength=scale_dpi(620)
        )
        lbl_diff.pack(fill="x")
        lbl_diff_box.bind(
            "<Configure>",
            lambda e: lbl_diff.configure(wraplength=max(scale_dpi(240), e.width - scale_dpi(28))),
            add="+"
        )

        # 2. Catatan / Alasan Selisih (Label di atas; wajib saat abs(diff) > 0.01)
        note_sec = tk.Frame(card, bg=BG_MODAL_CARD)
        note_sec.pack(fill="x", pady=(SP_0, SP_8))

        lbl_note = tk.Label(
            note_sec,
            text="Catatan Selisih (Opsional)",
            font=FONT_LABEL,
            fg=TEXT_SECONDARY,
            bg=BG_MODAL_CARD,
            anchor="w"
        )
        lbl_note.pack(fill="x", pady=(SP_0, SP_4))

        ent_note = tk.Entry(
            note_sec,
            font=FONT_REGULAR,
            bg=BG_SURFACE_CARD,
            fg=TEXT_PRIMARY,
            relief="flat",
            bd=0,
            highlightthickness=1,
            highlightbackground=BORDER_CONTROL,
            highlightcolor=BORDER_FOCUS
        )
        ent_note.pack(fill="x", ipady=4)
        lbl_note_err = tk.Label(note_sec, text="", font=FONT_CAPTION, fg=TEXT_ERROR, bg=BG_MODAL_CARD, anchor="w", justify="left")

        def _sync_note_requirement(has_diff: bool):
            if has_diff:
                lbl_note.configure(text="Catatan / Alasan Selisih (Wajib karena ada selisih) *", fg=TEXT_ERROR)
            else:
                lbl_note.configure(text="Catatan Selisih (Opsional)", fg=TEXT_SECONDARY)
                _set_inline_error(lbl_note_err, "", ent_note)

        def _calc_diff(e=None):
            raw = ent_actual.get().strip()
            if not raw:
                lbl_diff_box.configure(bg=BG_INPUT_MUTED, highlightbackground=BORDER_DEFAULT)
                lbl_diff.configure(
                    text="Masukkan nominal fisik kas di atas untuk menghitung selisih",
                    fg=TEXT_MUTED,
                    bg=BG_INPUT_MUTED
                )
                _sync_note_requirement(False)
                return

            try:
                act = _parse_input_amount(raw)
                diff = act - exp_drawer
                if diff < -0.01:
                    lbl_diff_box.configure(bg=BG_ERROR, highlightbackground=BORDER_ERROR_LIGHT)
                    lbl_diff.configure(
                        text=f"SELISIH KURANG: -{format_rupiah(abs(diff))} (Kasir Bertanggung Jawab / Nomplok)",
                        fg=TEXT_ERROR,
                        bg=BG_ERROR
                    )
                    _sync_note_requirement(True)
                elif diff > 0.01:
                    lbl_diff_box.configure(bg=BG_WARNING, highlightbackground=BORDER_WARNING_LIGHT)
                    lbl_diff.configure(
                        text=f"SELISIH LEBIH: +{format_rupiah(diff)} (Kelebihan Uang Kas di Laci)",
                        fg=TEXT_WARNING,
                        bg=BG_WARNING
                    )
                    _sync_note_requirement(True)
                else:
                    lbl_diff_box.configure(bg=BG_SUCCESS, highlightbackground=BORDER_SUCCESS_LIGHT)
                    lbl_diff.configure(
                        text="SELISIH SESUAI: Rp 0 (Hitungan Fisik Pas Sesuai Target Kas)",
                        fg=TEXT_SUCCESS,
                        bg=BG_SUCCESS
                    )
                    _sync_note_requirement(False)
            except Exception:
                pass

        _NAV_KEYS = frozenset({
            "Left", "Right", "Up", "Down", "Home", "End", "Tab", "Return", "Escape",
            "Shift_L", "Shift_R", "Control_L", "Control_R", "Alt_L", "Alt_R"
        })

        def _on_actual_key_release(event):
            if event is not None and getattr(event, "keysym", "") not in _NAV_KEYS:
                cur_text = ent_actual.get()
                cursor_idx = ent_actual.index(tk.INSERT)
                sig_right = sum(1 for ch in cur_text[cursor_idx:] if ch.isdigit() or ch == ",")
                formatted = _format_id_thousands(cur_text)
                if formatted != cur_text:
                    ent_actual.delete(0, "end")
                    ent_actual.insert(0, formatted)
                    new_idx = len(formatted)
                    remaining = sig_right
                    while new_idx > 0 and remaining > 0:
                        new_idx -= 1
                        if formatted[new_idx].isdigit() or formatted[new_idx] == ",":
                            remaining -= 1
                    ent_actual.icursor(new_idx)
                _set_inline_error(lbl_actual_err, "", actual_box)
            _calc_diff()

        ent_actual.bind("<KeyRelease>", _on_actual_key_release)
        ent_note.bind("<KeyRelease>", lambda _e: _set_inline_error(lbl_note_err, "", ent_note) if ent_note.get().strip() else None)

        # 3. Tanggal Penutupan Shift (jika Lintas Hari)
        closing_date_var = tk.StringVar(value="SHIFT_DATE" if is_cross_day else "TODAY")
        if is_cross_day:
            date_sec = tk.Frame(card, bg=BG_MODAL_CARD)
            date_sec.pack(fill="x", pady=(SP_0, SP_8))

            tk.Label(
                date_sec,
                text="Tanggal Pembukuan X-Report",
                font=FONT_LABEL,
                fg=TEXT_PRIMARY,
                bg=BG_MODAL_CARD,
                anchor="w"
            ).pack(fill="x", pady=(SP_0, SP_4))

            date_row = tk.Frame(date_sec, bg=BG_MODAL_CARD)
            date_row.pack(fill="x")

            rb_shift = tk.Radiobutton(
                date_row,
                text=f"Tanggal Asli Shift ({start_date_disp})",
                variable=closing_date_var,
                value="SHIFT_DATE",
                font=FONT_REGULAR,
                fg=TEXT_PRIMARY,
                bg=BG_MODAL_CARD,
                activebackground=BG_MODAL_CARD,
                cursor="hand2"
            )
            rb_shift.pack(side="left", padx=(SP_0, SP_16))

            rb_today = tk.Radiobutton(
                date_row,
                text=f"Hari Ini ({today_disp})",
                variable=closing_date_var,
                value="TODAY",
                font=FONT_REGULAR,
                fg=TEXT_PRIMARY,
                bg=BG_MODAL_CARD,
                activebackground=BG_MODAL_CARD,
                cursor="hand2"
            )
            rb_today.pack(side="left")

        # 4. Otorisasi Supervisor / Administrator (tanpa card bersarang)
        ent_sup_user = None
        ent_sup_pwd = None
        lbl_sup_err = None

        if needs_sup_auth:
            tk.Frame(card, bg=BORDER_DEFAULT, height=1).pack(fill="x", pady=(SP_0, SP_12))
            sup_sec = tk.Frame(card, bg=BG_MODAL_CARD)
            sup_sec.pack(fill="x", pady=(SP_0, SP_4))

            tk.Label(
                sup_sec,
                text="Otorisasi Akun Supervisor / Administrator (Wajib) *",
                font=FONT_LABEL,
                fg=TEXT_ERROR,
                bg=BG_MODAL_CARD,
                anchor="w"
            ).pack(fill="x", pady=(SP_0, SP_4))

            sup_grid = tk.Frame(sup_sec, bg=BG_MODAL_CARD)
            sup_grid.pack(fill="x")
            sup_grid.columnconfigure(0, weight=1, uniform="sup")
            sup_grid.columnconfigure(1, weight=1, uniform="sup")

            tk.Label(sup_grid, text="Username Supervisor / Admin *", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_MODAL_CARD).grid(row=0, column=0, sticky="w", padx=(SP_0, SP_8), pady=(SP_0, SP_4))
            ent_sup_user = tk.Entry(
                sup_grid, font=FONT_REGULAR, bg=BG_SURFACE_CARD, fg=TEXT_PRIMARY,
                relief="flat", bd=0, highlightthickness=1, highlightbackground=BORDER_CONTROL, highlightcolor=BORDER_FOCUS
            )
            ent_sup_user.grid(row=1, column=0, sticky="ew", padx=(SP_0, SP_8), ipady=4)

            # Pre-fill jika user yang sedang login adalah Admin/Supervisor
            if is_admin_or_sup and current_user.get("username"):
                ent_sup_user.insert(0, current_user.get("username"))

            tk.Label(sup_grid, text="Password Akun Supervisor / Admin *", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_MODAL_CARD).grid(row=0, column=1, sticky="w", padx=(SP_8, SP_0), pady=(SP_0, SP_4))
            ent_sup_pwd = tk.Entry(
                sup_grid, font=FONT_REGULAR, show="*", bg=BG_SURFACE_CARD, fg=TEXT_PRIMARY,
                relief="flat", bd=0, highlightthickness=1, highlightbackground=BORDER_CONTROL, highlightcolor=BORDER_FOCUS
            )
            ent_sup_pwd.grid(row=1, column=1, sticky="ew", padx=(SP_8, SP_0), ipady=4)

            lbl_sup_err = tk.Label(sup_sec, text="", font=FONT_CAPTION, fg=TEXT_ERROR, bg=BG_MODAL_CARD, anchor="w", justify="left")
            ent_sup_user.bind("<KeyRelease>", lambda _e: _set_inline_error(lbl_sup_err, "", ent_sup_user) if ent_sup_user.get().strip() else None)
            ent_sup_pwd.bind("<KeyRelease>", lambda _e: _set_inline_error(lbl_sup_err, "", ent_sup_pwd) if ent_sup_pwd.get().strip() else None)

        lbl_loading = tk.Label(card, text="", font=FONT_LABEL, fg=TEXT_WARNING, bg=BG_MODAL_CARD)

        # Otomatis fokus ke input fisik kas
        ent_actual.focus_set()

        def _submit_close():
            raw_act = ent_actual.get().strip()
            notes = ent_note.get().strip()
            _set_inline_error(lbl_actual_err, "", actual_box)
            _set_inline_error(lbl_note_err, "", ent_note)
            if lbl_sup_err is not None:
                _set_inline_error(lbl_sup_err, "")

            # 1. Proteksi jika kolom fisik kosong tapi user mengetik angka di catatan
            if not raw_act:
                candidate = _parse_input_amount(notes)
                if candidate > 0:
                    ask_swap = messagebox.askyesno(
                        "Konfirmasi Nominal Kas",
                        f"Kolom 'Hitung Fisik' masih kosong, namun Anda memasukkan '{notes}' pada kolom Catatan.\n\n"
                        f"Apakah uang fisik yang dihitung di laci sebenarnya adalah {format_rupiah(candidate)}?",
                        parent=dlg
                    )
                    if ask_swap:
                        raw_act = str(candidate)
                        notes = ""
                        ent_actual.delete(0, "end")
                        ent_actual.insert(0, _format_id_thousands(str(int(round(candidate)))))
                        ent_note.delete(0, "end")
                        _calc_diff()
                    else:
                        ent_actual.focus_set()
                        return
                else:
                    _set_inline_error(
                        lbl_actual_err,
                        "Jumlah fisik uang di laci wajib diisi (contoh: 100.000).",
                        actual_box
                    )
                    ent_actual.focus_set()
                    return

            try:
                act = parse_rupiah_input(raw_act)
                if act < 0:
                    _set_inline_error(lbl_actual_err, "Nominal fisik uang tidak boleh bernilai negatif.", actual_box)
                    ent_actual.focus_set()
                    return
            except Exception:
                _set_inline_error(
                    lbl_actual_err,
                    f"Nominal fisik '{raw_act}' tidak valid. Masukkan angka yang benar.",
                    actual_box
                )
                ent_actual.focus_set()
                return

            # 2. Proteksi jika user terlanjur mengisi target di ent_actual tapi mengetik nominal fisik di ent_note
            try:
                note_num = _parse_input_amount(notes)
                if note_num > 0 and note_num != act and act == exp_drawer:
                    ask_note_swap = messagebox.askyesno(
                        "Konfirmasi Nilai Fisik",
                        f"Perhatian:\n"
                        f"• Hitung Fisik terisi: {format_rupiah(act)} (Sama persis dengan target kas)\n"
                        f"• Kolom Catatan terisi nominal: {format_rupiah(note_num)}\n\n"
                        f"Apakah uang fisik yang Anda hitung di laci adalah {format_rupiah(note_num)} "
                        f"(dengan selisih: {format_rupiah(note_num - exp_drawer)})?",
                        parent=dlg
                    )
                    if ask_note_swap:
                        act = note_num
                        notes = f"Fisik kas laci: {format_rupiah(act)}"
            except Exception:
                pass

            diff = act - exp_drawer
            if abs(diff) > 0.01:
                if not notes:
                    _sync_note_requirement(True)
                    _set_inline_error(
                        lbl_note_err,
                        "Alasan selisih wajib diisi karena terdapat selisih kas.",
                        ent_note
                    )
                    ent_note.focus_set()
                    return
                status_str = f"KURANG: -{format_rupiah(abs(diff))}" if diff < 0 else f"LEBIH: +{format_rupiah(diff)}"
                if not messagebox.askyesno(
                    "Konfirmasi Selisih Kas",
                    f"Terdapat SELISIH KAS {status_str} antara fisik uang laci dan target sistem.\n\n"
                    f"• Target Kas Sistem : {format_rupiah(exp_drawer)}\n"
                    f"• Hasil Hitung Fisik : {format_rupiah(act)}\n"
                    f"• Selisih Kas : {status_str}\n\n"
                    f"Catatan: {notes}\n\n"
                    f"Apakah Anda yakin data hitungan fisik sudah benar dan ingin melanjutkan penutupan shift?",
                    parent=dlg,
                    icon="warning"
                ):
                    ent_actual.focus_set()
                    return

            chosen_date = None
            if is_cross_day:
                chosen_date = start_date_str if closing_date_var.get() == "SHIFT_DATE" else today_str

            sup_u = None
            sup_p = None
            if needs_sup_auth:
                sup_u = ent_sup_user.get().strip() if ent_sup_user else ""
                sup_p = ent_sup_pwd.get().strip() if ent_sup_pwd else ""
                if not sup_u:
                    _set_inline_error(lbl_sup_err, "Username Supervisor / Administrator wajib diisi.", ent_sup_user)
                    if ent_sup_user:
                        ent_sup_user.focus_set()
                    return
                if not sup_p:
                    _set_inline_error(lbl_sup_err, "Password Supervisor / Administrator wajib diisi.", ent_sup_pwd)
                    if ent_sup_pwd:
                        ent_sup_pwd.focus_set()
                    return

            btn_close.set_loading(True, "Menutup Shift...")
            ent_actual.configure(state="disabled")
            ent_note.configure(state="disabled")
            if ent_sup_user:
                ent_sup_user.configure(state="disabled")
            if ent_sup_pwd:
                ent_sup_pwd.configure(state="disabled")
            lbl_loading.configure(text="Sedang menutup sesi shift dan merekap X-Report...")
            if not lbl_loading.winfo_manager():
                lbl_loading.pack(anchor="w", pady=(SP_4, SP_0))

            def _task():
                return api_client.close_shift(
                    shift_id=shift["id"],
                    actual_cash=act,
                    discrepancy_note=notes,
                    closing_date=chosen_date,
                    supervisor_username=sup_u,
                    supervisor_password=sup_p
                )

            def _on_done(res):
                if not dlg.winfo_exists():
                    return
                dlg.close_modal()
                self.main_app.refresh_active_shift()
                self.load_history()

                x_data = res.get("x_report", {})
                x_txt = format_x_report_text(x_data)

                # Kirim Notifikasi Telegram Tutup Shift (X-Report)
                try:
                    from desktop.telegram_notifier import send_shift_close_notification
                    store_name = client_config.get("store_name", "TOKOKU POS")
                    c_name = shift.get("cashier_name") or shift.get("user_name") or "-"
                    if c_name == "-":
                        user = getattr(self.main_app, "current_user", None) or getattr(self.main_app, "active_user", None)
                        if user:
                            c_name = user.get("full_name") or user.get("username", "Kasir")
                    
                    send_shift_close_notification(
                        store_name=store_name,
                        shift_number=str(shift.get("shift_number", "1")),
                        register_no=str(shift.get("register_no", "POS-01")),
                        cashier_name=c_name,
                        start_time=str(shift.get("start_time", "-")),
                        end_time=x_data.get("end_time") or format_datetime_id(),
                        total_trx=x_data.get("total_transactions", 0),
                        total_sales=float(x_data.get("grand_total_sales") or shift.get("total_sales", 0.0)),
                        actual_cash=act,
                        expected_cash=float(exp_drawer),
                        cash_difference=act - float(exp_drawer),
                        cash_sales=float(x_data.get("total_cash_sales") or shift.get("total_cash_sales", 0.0)),
                        qris_sales=float(x_data.get("total_qris_sales") or shift.get("total_qris_sales", 0.0)),
                        edc_sales=float(x_data.get("total_debit_sales", 0.0)) + float(x_data.get("total_credit_sales", 0.0))
                    )
                except Exception as tg_err:
                    logger.warning(f"[Telegram Shift Close Error]: {tg_err}")

                shift_lbl = str(shift.get("shift_number") or shift["id"]).strip()
                x_title = f"X-Report {shift_lbl}" if shift_lbl.lower().startswith("shift") else f"X-Report Shift #{shift_lbl}"
                ReceiptDialog(self, x_title, x_txt)

            def _on_err(err):
                if not dlg.winfo_exists():
                    return
                lbl_loading.configure(text="")
                if lbl_loading.winfo_manager():
                    lbl_loading.pack_forget()
                btn_close.set_loading(False)
                ent_actual.configure(state="normal")
                ent_note.configure(state="normal")
                if ent_sup_user:
                    ent_sup_user.configure(state="normal")
                if ent_sup_pwd:
                    ent_sup_pwd.configure(state="normal")
                show_error("Gagal Tutup Shift", err, parent=dlg)

            run_in_background(_task, on_done=_on_done, on_error=_on_err, root=dlg)

        btn_close.configure(command=_submit_close)
        ent_actual.bind("<Return>", lambda e: _submit_close())
        ent_note.bind("<Return>", lambda e: _submit_close())
        if ent_sup_pwd:
            ent_sup_pwd.bind("<Return>", lambda e: _submit_close())
        if ent_sup_user:
            ent_sup_user.bind("<Return>", lambda e: ent_sup_pwd.focus_set() if ent_sup_pwd else _submit_close())

    def _view_selected_x_report(self):
        selected = self.tree_history.selection()
        if not selected:
            messagebox.showinfo("Pilih Data", "Pilih baris riwayat shift yang ingin dilihat X-Report nya!", parent=self)
            return

        shift_id = int(selected[0])

        def _fetch():
            return api_client.get_x_report(shift_id)

        def _on_done(x_data):
            if not self.winfo_exists():
                return
            x_txt = format_x_report_text(x_data)
            ReceiptDialog(self, f"X-Report Shift #{shift_id}", x_txt, open_drawer=False)

        def _on_err(err):
            if not self.winfo_exists():
                return
            show_error("Gagal Memuat X-Report", err, parent=self)

        run_in_background(_fetch, on_done=_on_done, on_error=_on_err, root=self)

    def _reconcile_selected_shift(self):
        selected = self.tree_history.selection()
        if not selected:
            messagebox.showinfo("Pilih Data", "Pilih baris riwayat shift yang ingin direkonsiliasi!", parent=self)
            return

        shift_id = int(selected[0])
        target_shift_summary = None
        for s in self.shift_history:
            if s.get("id") == shift_id:
                target_shift_summary = s
                break

        if not target_shift_summary:
            messagebox.showerror("Error", "Data shift terpilih tidak ditemukan!", parent=self)
            return

        def _fetch():
            return api_client.get_shift_detail(shift_id)

        def _on_done(detail):
            if not self.winfo_exists():
                return
            self.open_reconcile_dialog(target_shift=detail)

        def _on_err(err):
            if not self.winfo_exists():
                return
            messagebox.showerror("Gagal", f"Tidak dapat mengambil rincian shift #{shift_id}: {err}", parent=self)

        run_in_background(_fetch, on_done=_on_done, on_error=_on_err, root=self)

    def open_reconcile_dialog(self, target_shift):
        if not target_shift:
            return

        shift_id = target_shift["id"]
        shift_num = target_shift.get("shift_number", "-")
        register_no = target_shift.get("register_no", "-")
        cashier_name = target_shift.get("cashier_name") or target_shift.get("user_name") or "-"
        expected_cash = float(target_shift.get("expected_cash_end") or target_shift.get("expected_cash_drawer", 0))

        user = getattr(self.main_app, "current_user", None) or getattr(self.main_app, "active_user", None) or {}
        user_role = user.get("role") or ""
        if isinstance(user_role, dict):
            user_role = user_role.get("name", "")
        is_admin_or_sup = str(user_role).strip().lower() in (
            "admin", "administrator", "supervisor", "supervisor toko", "superadmin", "owner", "manager"
        )
        needs_sup_auth = not is_admin_or_sup

        modal_h = 560 if needs_sup_auth else 480
        dlg = StandardModal(
            self,
            title=f"Rekonsiliasi Fisik Kas Shift #{shift_num} ({register_no})",
            width=580,
            height=modal_h,
            icon_symbol="",
            resizable=True
        )

        card = tk.Frame(dlg.card_container, bg=BG_MODAL_CANVAS, padx=SP_16, pady=SP_12, relief="flat", bd=0)
        card.pack(fill="both", expand=True)

        # Ringkasan Kas Sistem
        box_exp = tk.Frame(
            card, bg=BG_INPUT_MUTED, padx=SP_12, pady=SP_8,
            relief="flat", bd=0, highlightthickness=1, highlightbackground=BORDER_DEFAULT
        )
        box_exp.pack(fill="x", pady=(SP_0, SP_12))

        tk.Label(box_exp, text="Ekspektasi Kas Sistem di Laci", font=FONT_MICRO, fg=TEXT_MUTED, bg=BG_INPUT_MUTED).pack(anchor="w")
        tk.Label(box_exp, text=format_rupiah(expected_cash), font=FONT_TITLE, fg=TEXT_PRIMARY, bg=BG_INPUT_MUTED).pack(anchor="w", pady=(SP_4, SP_0))

        # Input Hitungan Fisik Kas
        tk.Label(card, text="Hitungan Fisik Uang Kas Akhir (Rp) *", font=FONT_LABEL, fg=TEXT_PRIMARY, bg=BG_MODAL_CANVAS).pack(anchor="w", pady=(SP_4, SP_4))
        wrap_cash, ent_cash = create_text_input(card, font=FONT_SECTION, justify="right")
        wrap_cash.pack(fill="x", pady=(SP_0, SP_8))
        existing_actual = target_shift.get("actual_cash_counted")
        if existing_actual is not None:
            ent_cash.insert(0, str(int(float(existing_actual))))
        ent_cash.focus()

        # Selisih Indikator
        lbl_diff = tk.Label(card, text="Selisih: Menunggu input fisik...", font=FONT_EMPHASIS, fg=TEXT_MUTED, bg=BG_MODAL_CANVAS)
        lbl_diff.pack(anchor="w", pady=(SP_0, SP_12))

        def _calc_diff(*_):
            raw = ent_cash.get().strip()
            if not raw:
                lbl_diff.configure(text="Selisih: Menunggu input fisik...", fg=TEXT_MUTED)
                return
            try:
                val = parse_rupiah_input(raw)
                diff = val - expected_cash
                if diff > 0:
                    lbl_diff.configure(text=f"LEBIH: +{format_rupiah(diff)} (Uang kas laci berlebih)", fg=COLOR_SUCCESS)
                elif diff < 0:
                    lbl_diff.configure(text=f"KURANG: -{format_rupiah(abs(diff))} (Uang kas laci defisit)", fg=COLOR_DANGER)
                else:
                    lbl_diff.configure(text="COCOK: Rp 0 (Hitungan fisik presisi sesuai sistem)", fg=COLOR_GREEN)
            except ValueError:
                lbl_diff.configure(text="Format nominal tidak valid", fg=COLOR_DANGER)

        ent_cash.bind("<KeyRelease>", _calc_diff)
        _calc_diff()

        # Catatan Rekonsiliasi
        tk.Label(card, text="Catatan Rekonsiliasi Supervisor", font=FONT_LABEL, fg=TEXT_PRIMARY, bg=BG_MODAL_CANVAS).pack(anchor="w", pady=(SP_4, SP_4))
        wrap_notes, ent_notes = create_text_input(card, font=FONT_BODY)
        wrap_notes.pack(fill="x", pady=(SP_0, SP_8))
        if target_shift.get("reconciliation_note"):
            ent_notes.insert(0, target_shift.get("reconciliation_note"))

        # Otorisasi Akun Supervisor jika kasir yang membuka
        ent_sup_user = None
        ent_sup_pwd = None
        if needs_sup_auth:
            tk.Label(
                card, text="Otorisasi Akun Supervisor / Administrator",
                font=FONT_LABEL, fg=TEXT_PRIMARY, bg=BG_MODAL_CANVAS
            ).pack(anchor="w", pady=(SP_8, SP_4))
            sup_card = tk.Frame(card, bg=BG_MODAL_CANVAS, relief="flat", bd=0)
            sup_card.pack(fill="x", pady=(0, SP_8))
            sup_card.columnconfigure(0, weight=1)
            sup_card.columnconfigure(1, weight=1)

            tk.Label(sup_card, text="Username Supervisor *", font=FONT_MICRO, fg=TEXT_MUTED, bg=BG_MODAL_CANVAS).grid(row=0, column=0, sticky="w", padx=(SP_0, SP_4))
            wrap_sup_u, ent_sup_user = create_text_input(sup_card, font=FONT_BODY)
            wrap_sup_u.grid(row=1, column=0, sticky="ew", padx=(SP_0, SP_4), pady=(SP_4, SP_4))

            tk.Label(sup_card, text="Password Supervisor *", font=FONT_MICRO, fg=TEXT_MUTED, bg=BG_MODAL_CANVAS).grid(row=0, column=1, sticky="w", padx=(SP_4, SP_0))
            wrap_sup_p, ent_sup_pwd = create_text_input(sup_card, font=FONT_BODY, show="*")
            wrap_sup_p.grid(row=1, column=1, sticky="ew", padx=(SP_4, SP_0), pady=(SP_4, SP_4))

        lbl_status = tk.Label(card, text="", font=FONT_CAPTION, fg=TEXT_MUTED, bg=BG_MODAL_CANVAS)
        lbl_status.pack(anchor="w", pady=(SP_0, SP_4))

        btn_save = create_btn_save(dlg.bottom_bar, text="Simpan Rekonsiliasi Kas", size="md")
        btn_save.pack(side="right", padx=(SP_0, SP_8))
        btn_cancel = dlg.btn_cancel

        def _do_submit():
            raw_cash = ent_cash.get().strip()
            if not raw_cash:
                messagebox.showwarning("Perhatian", "Nominal fisik uang kas wajib diisi!", parent=dlg)
                ent_cash.focus_set()
                return
            try:
                counted_val = parse_rupiah_input(raw_cash)
                if counted_val < 0:
                    raise ValueError()
            except ValueError:
                messagebox.showwarning("Perhatian", "Nominal fisik uang kas harus berupa angka positif >= 0!", parent=dlg)
                ent_cash.focus_set()
                return

            sup_u = None
            sup_p = None
            if needs_sup_auth:
                sup_u = ent_sup_user.get().strip() if ent_sup_user else ""
                sup_p = ent_sup_pwd.get().strip() if ent_sup_pwd else ""
                if not sup_p:
                    messagebox.showerror("Otorisasi Diperlukan", "Wajib memasukkan password Supervisor / Admin!", parent=dlg)
                    if ent_sup_pwd:
                        ent_sup_pwd.focus_set()
                    return
                if not sup_u:
                    messagebox.showerror("Otorisasi Diperlukan", "Wajib memasukkan username Supervisor / Admin!", parent=dlg)
                    if ent_sup_user:
                        ent_sup_user.focus_set()
                    return

            notes_val = ent_notes.get().strip()

            btn_save.configure(state="disabled", text="Menyimpan...")
            btn_cancel.configure(state="disabled")
            lbl_status.configure(text="Menghubungi server...", fg=COLOR_YELLOW)

            def _task():
                return api_client.reconcile_shift(
                    shift_id=shift_id,
                    actual_cash_counted=counted_val,
                    notes=notes_val,
                    supervisor_username=sup_u,
                    supervisor_password=sup_p
                )

            def _on_success(res):
                if not dlg.winfo_exists():
                    return
                dlg.close_modal()
                messagebox.showinfo(
                    "Sukses",
                    f"Rekonsiliasi shift #{shift_num} berhasil disimpan!\n"
                    f"Ekspektasi: {format_rupiah(res.get('expected_cash_end', 0))}\n"
                    f"Fisik Kas: {format_rupiah(res.get('actual_cash_counted', 0))}\n"
                    f"Selisih Kas: {format_rupiah(res.get('discrepancy_amount', 0))}",
                    parent=self
                )
                self.load_history()

            def _on_failure(err):
                if not dlg.winfo_exists():
                    return
                btn_save.configure(state="normal", text="Simpan Rekonsiliasi Kas")
                btn_cancel.configure(state="normal")
                lbl_status.configure(text=f"Gagal: {err}", fg=COLOR_DANGER)
                show_error("Gagal Rekonsiliasi Kas", err, parent=dlg)

            run_in_background(_task, on_done=_on_success, on_error=_on_failure, root=dlg)

        btn_save.configure(command=_do_submit)
        ent_cash.bind("<Return>", lambda e: _do_submit())
        ent_notes.bind("<Return>", lambda e: _do_submit())
        if ent_sup_pwd:
            ent_sup_pwd.bind("<Return>", lambda e: _do_submit())
        if ent_sup_user:
            ent_sup_user.bind("<Return>", lambda e: ent_sup_pwd.focus_set() if ent_sup_pwd else _do_submit())
