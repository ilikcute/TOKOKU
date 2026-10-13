import tkinter as tk
from tkinter import ttk, messagebox
import customtkinter as ctk
from datetime import date, datetime, timedelta

from desktop.styles import (
    BG_MAIN, BG_SURFACE, BG_CARD, BG_INPUT, BG_SURFACE_CARD, BG_INPUT_FIELD, BG_INPUT_MUTED,
    TEXT_PRIMARY, TEXT_SECONDARY, TEXT_MUTED, TEXT_PLACEHOLDER, TEXT_ON_DARK,
    BORDER_DEFAULT, BORDER_FOCUS,
    COLOR_BLUE, COLOR_CYAN, COLOR_GREEN, COLOR_YELLOW, COLOR_RED, COLOR_RED_HOVER,
    COLOR_PURPLE, BG_PURPLE_TINT, TEXT_PURPLE_DARK,
    FONT_NAME, FONT_TITLE, FONT_SUBTITLE, FONT_BOLD, FONT_REGULAR, FONT_SMALL,
    format_rupiah, attach_focus_lifecycle, set_entry_state, center_window,
    setup_treeview_zebra_striping, get_zebra_tag
)
from desktop.spacing import (
    SP_0, SP_2, SP_4, SP_6, SP_8, SP_10, SP_12, SP_16, SP_20, SP_24, SP_32
)
from desktop.api_client import api_client, run_in_background
from desktop.config import client_config
from desktop.logger import get_logger
from desktop.views.receipt_dialog import ReceiptDialog, format_eom_report_text
from desktop.views.button_helper import (
    UIButton, create_btn_primary, create_btn_success, create_btn_danger,
    create_btn_secondary, create_btn_warning, create_btn_outline
)
from desktop.views.pagination_helper import TablePaginator
from desktop.design_system import auto_wrap_label
from desktop.locale_id import get_today_wib

logger = get_logger("tokoku.eom")



class EOMView(tk.Frame):
    """
    Halaman Khusus Penutupan Bulan Toko (Month End / EOM / Tutup Buku Bulanan)
    Fokus pada konsolidasi seluruh Z-Report harian dalam bulan kalender,
    penguncian saldo persediaan bulanan (MonthlyStockBalance), kalkulasi laba kotor & HPP,
    serta penerbitan dan cetak ulang Laporan Resmi EOM.
    """
    def __init__(self, parent, main_app):
        super().__init__(parent, bg=BG_MAIN)
        self.main_app = main_app
        self.monthly_history = []

        self._build_ui()

    def _build_ui(self):
        container = tk.Frame(self, bg=BG_MAIN, padx=SP_16, pady=SP_12)
        container.pack(fill="both", expand=True)

        # 1. Header Banner
        header_card = ctk.CTkFrame(container, fg_color=BG_SURFACE_CARD, corner_radius=10, border_width=1, border_color=BORDER_DEFAULT)
        header_card.pack(fill="x", pady=(SP_0, SP_10))

        head_inner = tk.Frame(header_card, bg=BG_SURFACE_CARD, padx=SP_16, pady=SP_10)
        head_inner.pack(fill="x")

        lbl_badge = tk.Label(
            head_inner, text="📅", font=(FONT_NAME, 16),
            bg=COLOR_PURPLE, fg=TEXT_ON_DARK, width=2, height=1, relief="solid", bd=1
        )
        lbl_badge.pack(side="left", padx=(SP_0, SP_12))

        t_box = tk.Frame(head_inner, bg=BG_SURFACE_CARD)
        t_box.pack(side="left", fill="y")

        tk.Label(
            t_box, text="PENUTUPAN BUKU BULANAN TOKO (MONTH END / EOM REPORT)",
            font=(FONT_NAME, 12, "bold"), fg=COLOR_CYAN, bg=BG_SURFACE_CARD
        ).pack(anchor="w")

        lbl_eom_subtitle = tk.Label(
            t_box, text="Konsolidasi omset bulanan dari seluruh Z-Report harian, penguncian saldo persediaan bulanan, dan penerbitan Laporan EOM",
            font=(FONT_NAME, 9), fg=TEXT_MUTED, bg=BG_SURFACE_CARD
        )
        lbl_eom_subtitle.pack(anchor="w")
        auto_wrap_label(lbl_eom_subtitle)

        # 2. Form Eksekusi Tutup Bulan (EOM)
        exec_card = ctk.CTkFrame(container, fg_color=BG_SURFACE_CARD, corner_radius=10, border_width=1, border_color=BORDER_DEFAULT)
        exec_card.pack(fill="x", pady=(SP_0, SP_10))

        exec_inner = tk.Frame(exec_card, bg=BG_SURFACE_CARD, padx=SP_16, pady=SP_12)
        exec_inner.pack(fill="x")

        tk.Label(
            exec_inner, text="EKSEKUSI PENUTUPAN BUKU BULANAN (MONTH END CLOSING):",
            font=(FONT_NAME, 10, "bold"), fg=COLOR_PURPLE, bg=BG_SURFACE_CARD
        ).pack(anchor="w", pady=(SP_0, SP_6))

        input_row = tk.Frame(exec_inner, bg=BG_SURFACE_CARD)
        input_row.pack(fill="x", pady=(SP_0, SP_8))

        tk.Label(input_row, text="Tahun *:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left")
        today = get_today_wib()
        self.ent_eom_year = ctk.CTkEntry(
            input_row, font=(FONT_NAME, 10, "bold"), fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY,
            border_color=BORDER_DEFAULT, corner_radius=6, height=30, width=75
        )
        self.ent_eom_year.insert(0, str(today.year))
        self.ent_eom_year.pack(side="left", padx=(SP_6, SP_16))

        tk.Label(input_row, text="Bulan (1-12) *:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left")
        self.ent_eom_month = ctk.CTkEntry(
            input_row, font=(FONT_NAME, 10, "bold"), fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY,
            border_color=BORDER_DEFAULT, corner_radius=6, height=30, width=60
        )
        self.ent_eom_month.insert(0, str(today.month))
        self.ent_eom_month.pack(side="left", padx=(SP_6, SP_16))

        tk.Label(input_row, text="Catatan Tutup Bulan:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left")
        self.ent_eom_notes = ctk.CTkEntry(
            input_row, font=(FONT_NAME, 10), fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY,
            border_color=BORDER_DEFAULT, corner_radius=6, height=30, width=220
        )
        self.ent_eom_notes.insert(0, "Tutup buku bulanan toko")
        self.ent_eom_notes.pack(side="left", padx=(SP_6, SP_16))

        self.btn_eom_exec = create_btn_danger(
            input_row, text="🔒 Eksekusi Tutup Bulan (EOM)", command=self._do_close_the_month
        )
        self.btn_eom_exec.pack(side="right")

        self.lbl_eom_info = tk.Label(exec_inner, text="", font=(FONT_NAME, 8, "bold"), fg=COLOR_YELLOW, bg=BG_SURFACE_CARD)
        self.progress_eom = ttk.Progressbar(exec_inner, mode="indeterminate")

        # Petunjuk Singkat EOM
        eom_guide = tk.Frame(exec_inner, bg=BG_PURPLE_TINT, relief="solid", bd=1, padx=SP_12, pady=SP_8)
        eom_guide.pack(fill="x", pady=(SP_4, SP_0))
        txt = (
            "📌 Ketentuan Tutup Buku Bulanan (EOM):\n"
            "• Pastikan seluruh tanggal aktif dalam bulan tersebut telah diselesaikan proses TUTUP HARI (EOD / Z-Report).\n"
            "• Sistem mengunci saldo persediaan bulanan untuk kebutuhan audit akuntansi & pajak, serta menerbitkan Laporan Resmi EOM."
        )
        lbl_eom_guide = tk.Label(eom_guide, text=txt, font=(FONT_NAME, 8), fg=TEXT_PURPLE_DARK, bg=BG_PURPLE_TINT, justify="left")
        lbl_eom_guide.pack(anchor="w")
        auto_wrap_label(lbl_eom_guide)

        # 3. Riwayat Penutupan Bulan (EOM History)
        hist_card = ctk.CTkFrame(container, fg_color=BG_SURFACE_CARD, corner_radius=10, border_width=1, border_color=BORDER_DEFAULT)
        hist_card.pack(fill="both", expand=True)

        hist_head = tk.Frame(hist_card, bg=BG_SURFACE_CARD, padx=SP_16, pady=SP_10)
        hist_head.pack(fill="x")

        tk.Label(
            hist_head, text="📜 RIWAYAT PENUTUPAN BULAN (EOM REPORTS):",
            font=(FONT_NAME, 10, "bold"), fg=TEXT_PRIMARY, bg=BG_SURFACE_CARD
        ).pack(side="left")

        btn_reprint_eom = create_btn_primary(
            hist_head, text="🖨️ Cetak Ulang Laporan EOM", command=self._view_selected_eom_report
        )
        btn_reprint_eom.pack(side="right", padx=(SP_4, SP_0))

        btn_refresh_hist = create_btn_secondary(
            hist_head, text="🔄 Segarkan Riwayat", command=self.load_data
        )
        btn_refresh_hist.pack(side="right")

        self.paginator = TablePaginator(hist_card, self._render_history, page_size=25, bg=BG_SURFACE_CARD, fg=TEXT_PRIMARY)
        self.paginator.pack(fill="x", side="bottom", padx=SP_16, pady=(SP_0, SP_6))

        table_box = tk.Frame(hist_card, bg=BG_SURFACE_CARD)
        table_box.pack(fill="both", expand=True, padx=SP_16, pady=(SP_0, SP_4))

        cols = ("no", "closing_no", "period", "days", "shifts", "trxs", "grand_total", "inv_val", "closed_by", "status")
        self.tree = ttk.Treeview(table_box, columns=cols, show="headings", selectmode="browse", height=12)

        self.tree.heading("no", text="No.")
        self.tree.heading("closing_no", text="No. Closing EOM")
        self.tree.heading("period", text="Periode Bulan")
        self.tree.heading("days", text="Hari Aktif")
        self.tree.heading("shifts", text="Total Shift")
        self.tree.heading("trxs", text="Total Trx")
        self.tree.heading("grand_total", text="Grand Omset Bulanan")
        self.tree.heading("inv_val", text="Nilai Persediaan")
        self.tree.heading("closed_by", text="Diproses Oleh")
        self.tree.heading("status", text="Status")

        self.tree.column("no", width=38, anchor="center")
        self.tree.column("closing_no", width=170, anchor="w")
        self.tree.column("period", width=100, anchor="center")
        self.tree.column("days", width=75, anchor="center")
        self.tree.column("shifts", width=75, anchor="center")
        self.tree.column("trxs", width=85, anchor="center")
        self.tree.column("grand_total", width=140, anchor="e")
        self.tree.column("inv_val", width=140, anchor="e")
        self.tree.column("closed_by", width=120, anchor="w")
        self.tree.column("status", width=90, anchor="center")

        scroll_y = ttk.Scrollbar(table_box, orient="vertical", command=self.tree.yview)
        scroll_x = ttk.Scrollbar(table_box, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=scroll_y.set, xscrollcommand=scroll_x.set)
        setup_treeview_zebra_striping(self.tree)

        scroll_x.pack(side="bottom", fill="x")
        self.tree.pack(side="left", fill="both", expand=True)
        scroll_y.pack(side="right", fill="y")

        self.tree.bind("<Double-1>", lambda e: self._view_selected_eom_report())

    def load_data(self):
        """Memuat riwayat EOM bulanan dari API"""
        store_id = client_config.get("store_id", 1)

        def _task():
            return api_client.get_monthly_closings(store_id=store_id)

        def _on_done(res):
            if not self.winfo_exists():
                return
            self.monthly_history = res or []
            self._render_history()

        def _on_err(err):
            if not self.winfo_exists():
                return
            messagebox.showerror("Error Riwayat EOM", str(err), parent=self)

        run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)

    def _render_history(self):
        for row in self.tree.get_children():
            self.tree.delete(row)

        page_items, start_idx = self.paginator.get_slice(self.monthly_history)

        for idx, c in enumerate(page_items):
            c_no = str(c.get("closing_no", c.get("id")))
            self.tree.insert("", "end", iid=c_no, values=(
                start_idx + idx + 1,
                c.get("closing_no", "-"),
                c.get("period", "-"),
                f"{c.get('total_days_operated', 0)} Hari",
                f"{c.get('total_shifts', 0)} Shift",
                f"{c.get('total_transactions', 0)} Trx",
                format_rupiah(c.get("grand_total_sales", 0)),
                format_rupiah(c.get("total_inventory_cost_value", 0)),
                c.get("closed_by", "-"),
                c.get("status", "CLOSED")
            ), tags=(get_zebra_tag(idx),))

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
        self.lbl_eom_info.pack(fill="x", pady=(SP_4, SP_2))
        self.progress_eom.pack(fill="x", pady=(SP_0, SP_6))
        self.progress_eom.start(10)

        def _task():
            try:
                return api_client.close_month(store_id=store_id, year=yr, month=mo, notes=notes)
            except Exception as initial_err:
                logger.warning(
                    f"[EOM] close_month error ({type(initial_err).__name__}: {initial_err}). "
                    f"Memulai verifikasi status closing di backend untuk {yr}-{mo:02d}..."
                )
                import time
                period_str = f"{yr}-{mo:02d}"
                for attempt in range(4):
                    try:
                        time.sleep(1.0 if attempt > 0 else 0.5)
                        closings = api_client.get_monthly_closings(store_id=store_id, limit=12)
                        matched = next((c for c in (closings or []) if (
                            str(c.get("period_year")) == str(yr) and str(c.get("period_month")) == str(mo)
                        ) or c.get("period") == period_str), None)
                        if matched:
                            closing_no = matched.get("closing_no")
                            logger.info(f"[EOM] Verifikasi fallback BERHASIL: monthly closing {closing_no} ditemukan di server!")
                            eom_rep = None
                            try:
                                eom_rep = api_client.get_monthly_report(closing_no)
                            except Exception:
                                pass
                            if not eom_rep:
                                eom_rep = matched
                            return {
                                "message": f"Tutup Buku Bulanan (EOM) periode {period_str} telah BERHASIL diverifikasi di server!\n\n(No: {closing_no})",
                                "eom_report": eom_rep,
                                "verified_via_fallback": True
                            }
                    except Exception as probe_err:
                        logger.debug(f"[EOM Fallback Probe #{attempt+1} Failed]: {probe_err}")

                raise initial_err

        def _on_done(res):
            if not self.winfo_exists():
                return
            self.progress_eom.stop()
            self.progress_eom.pack_forget()
            self.lbl_eom_info.pack_forget()
            self.btn_eom_exec.configure(state="normal", text="🔒 Eksekusi Tutup Bulan (EOM)")

            messagebox.showinfo("Tutup Bulan Selesai", res.get("message", "Tutup buku bulanan berhasil diselesaikan!"), parent=self)
            self.load_data()

            eom_data = res.get("eom_report", {})
            eom_txt = format_eom_report_text(eom_data)

            # Kirim Notifikasi Telegram Tutup Buku Bulanan (EOM)
            try:
                from desktop.telegram_notifier import send_eom_notification
                store_name = client_config.get("store_name", "TOKOKU POS")
                proc_by = "-"
                if hasattr(self, "main_app") and getattr(self.main_app, "active_user", None):
                    proc_by = self.main_app.active_user.get("full_name") or self.main_app.active_user.get("username", "Admin / Petugas")
                
                send_eom_notification(
                    store_name=store_name,
                    closing_no=str(eom_data.get("closing_no", "-")),
                    period=f"{yr}-{mo:02d}",
                    processed_by=proc_by,
                    grand_total_sales=float(eom_data.get("grand_total_sales", 0.0)),
                    total_transactions=int(eom_data.get("total_transactions", 0)),
                    total_inventory_cost=float(eom_data.get("total_inventory_cost_value", 0.0)),
                    total_days=int(eom_data.get("total_days_operated", 0)),
                    total_shifts=int(eom_data.get("total_shifts", 0))
                )
            except Exception as tg_err:
                print(f"[Telegram EOM Error]: {tg_err}")

            ReceiptDialog(self, f"Laporan Resmi EOM ({yr}-{mo:02d})", eom_txt)

        def _on_err(err):
            if not self.winfo_exists():
                return
            self.progress_eom.stop()
            self.progress_eom.pack_forget()
            self.lbl_eom_info.pack_forget()
            self.btn_eom_exec.configure(state="normal", text="🔒 Eksekusi Tutup Bulan (EOM)")
            self.load_data()
            messagebox.showerror("Gagal Tutup Bulan", str(err), parent=self)

        run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)

    def _view_selected_eom_report(self):
        selected = self.tree.selection()
        if not selected:
            messagebox.showinfo("Pilih Data", "Pilih salah satu baris EOM Report dari tabel riwayat!", parent=self)
            return

        closing_no = str(selected[0])

        def _task():
            return api_client.get_monthly_report(closing_no)

        def _on_done(res):
            if not self.winfo_exists():
                return
            txt = format_eom_report_text(res)
            ReceiptDialog(self, f"EOM Report #{closing_no}", txt)

        def _on_err(err):
            if not self.winfo_exists():
                return
            messagebox.showerror("Error EOM Report", str(err), parent=self)

        run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)
