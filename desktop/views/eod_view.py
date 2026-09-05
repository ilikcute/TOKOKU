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
    format_rupiah, attach_focus_lifecycle, set_entry_state, center_window,
    setup_treeview_zebra_striping, get_zebra_tag
)
from desktop.spacing import (
    SP_0, SP_2, SP_4, SP_6, SP_8, SP_10, SP_12, SP_16, SP_20, SP_24, SP_32
)
from desktop.api_client import api_client, run_in_background
from desktop.config import client_config
from desktop.views.receipt_dialog import ReceiptDialog, format_z_report_text
from desktop.views.button_helper import (
    UIButton, create_btn_primary, create_btn_success, create_btn_danger,
    create_btn_secondary, create_btn_warning, create_btn_outline
)
from desktop.views.pagination_helper import TablePaginator
from desktop.design_system import auto_wrap_label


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
            head_inner, text="📊", font=(FONT_NAME, 16),
            bg=COLOR_BLUE, fg=TEXT_ON_DARK, width=2, height=1, relief="solid", bd=1
        )
        lbl_badge.pack(side="left", padx=(SP_0, SP_12))

        t_box = tk.Frame(head_inner, bg=BG_SURFACE_CARD)
        t_box.pack(side="left", fill="y")

        tk.Label(
            t_box, text="PENUTUPAN HARI TOKO (END OF DAY / Z-REPORT)",
            font=(FONT_NAME, 12, "bold"), fg=COLOR_CYAN, bg=BG_SURFACE_CARD
        ).pack(anchor="w")

        lbl_eod_subtitle = tk.Label(
            t_box, text="Konsolidasi harian seluruh shift kasir, penguncian transaksi harian permanen, dan rekonsiliasi kas register",
            font=(FONT_NAME, 9), fg=TEXT_MUTED, bg=BG_SURFACE_CARD
        )
        lbl_eod_subtitle.pack(anchor="w")
        auto_wrap_label(lbl_eod_subtitle)

        # 2. Form Eksekusi Tutup Hari
        exec_card = ctk.CTkFrame(container, fg_color=BG_SURFACE_CARD, corner_radius=10, border_width=1, border_color=BORDER_DEFAULT)
        exec_card.pack(fill="x", pady=(SP_0, SP_10))

        exec_inner = tk.Frame(exec_card, bg=BG_SURFACE_CARD, padx=SP_16, pady=SP_12)
        exec_inner.pack(fill="x")

        tk.Label(
            exec_inner, text="EKSEKUSI PENUTUPAN HARI INI (CLOSE THE DAY):",
            font=(FONT_NAME, 10, "bold"), fg="#dc2626", bg=BG_SURFACE_CARD
        ).pack(anchor="w", pady=(SP_0, SP_6))

        input_row = tk.Frame(exec_inner, bg=BG_SURFACE_CARD)
        input_row.pack(fill="x", pady=(SP_0, SP_8))

        tk.Label(input_row, text="Tanggal Tutup Hari *:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left")
        self.ent_eod_date = ctk.CTkEntry(
            input_row, font=(FONT_NAME, 10, "bold"), fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY,
            border_color=BORDER_DEFAULT, corner_radius=6, height=30, width=120
        )
        self.ent_eod_date.insert(0, date.today().strftime("%Y-%m-%d"))
        self.ent_eod_date.pack(side="left", padx=(SP_6, SP_16))

        tk.Label(input_row, text="Catatan Supervisor:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left")
        self.ent_eod_notes = ctk.CTkEntry(
            input_row, font=(FONT_NAME, 10), fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY,
            border_color=BORDER_DEFAULT, corner_radius=6, height=30, width=260
        )
        self.ent_eod_notes.insert(0, "Tutup buku kasir harian")
        self.ent_eod_notes.pack(side="left", padx=(SP_6, SP_16))

        self.btn_eod_exec = create_btn_danger(
            input_row, text="🔒 Eksekusi Tutup Hari & Cetak Z-Report", command=self._do_close_the_day
        )
        self.btn_eod_exec.pack(side="right")

        self.lbl_eod_info = tk.Label(exec_inner, text="", font=(FONT_NAME, 8, "bold"), fg=COLOR_YELLOW, bg=BG_SURFACE_CARD)
        self.progress_eod = ttk.Progressbar(exec_inner, mode="indeterminate")

        # Petunjuk Singkat
        guide_box = tk.Frame(exec_inner, bg=BG_INPUT_MUTED, relief="solid", bd=1, padx=SP_12, pady=SP_8)
        guide_box.pack(fill="x", pady=(SP_4, SP_0))
        lbl_eod_guide = tk.Label(
            guide_box,
            text="💡 Petunjuk: Pastikan seluruh sesi kasir pada hari terkait telah ditutup (X-Report). "
                 "Setelah proses Tutup Hari dijalankan, sistem akan mengunci transaksi hari ini dan mencetak Laporan Resmi Z-Report.",
            font=(FONT_NAME, 8), fg=TEXT_MUTED, bg=BG_INPUT_MUTED, justify="left"
        )
        lbl_eod_guide.pack(anchor="w")
        auto_wrap_label(lbl_eod_guide)

        # 3. Riwayat Penutupan Hari (Z-Report History)
        hist_card = ctk.CTkFrame(container, fg_color=BG_SURFACE_CARD, corner_radius=10, border_width=1, border_color=BORDER_DEFAULT)
        hist_card.pack(fill="both", expand=True)

        hist_head = tk.Frame(hist_card, bg=BG_SURFACE_CARD, padx=SP_16, pady=SP_10)
        hist_head.pack(fill="x")

        tk.Label(
            hist_head, text="📜 RIWAYAT PENUTUPAN HARI (Z-REPORT TOKO):",
            font=(FONT_NAME, 10, "bold"), fg=TEXT_PRIMARY, bg=BG_SURFACE_CARD
        ).pack(side="left")

        btn_reprint_z = create_btn_primary(
            hist_head, text="🖨️ Cetak Ulang Z-Report Terpilih", command=self._view_selected_z_report
        )
        btn_reprint_z.pack(side="right", padx=(SP_4, SP_0))

        btn_refresh_hist = create_btn_secondary(
            hist_head, text="🔄 Segarkan Riwayat", command=self.load_data
        )
        btn_refresh_hist.pack(side="right")

        table_box = tk.Frame(hist_card, bg=BG_SURFACE_CARD)
        table_box.pack(fill="both", expand=True, padx=SP_16, pady=(SP_0, SP_4))

        cols = ("no", "closing_no", "date", "shifts", "trxs", "grand_total", "other_income", "expenses", "discrepancy", "closed_by", "status")
        self.tree = ttk.Treeview(table_box, columns=cols, show="headings", selectmode="browse", height=12)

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

        self.tree.column("no", width=35, anchor="center")
        self.tree.column("closing_no", width=150, anchor="w")
        self.tree.column("date", width=95, anchor="center")
        self.tree.column("shifts", width=65, anchor="center")
        self.tree.column("trxs", width=85, anchor="center")
        self.tree.column("grand_total", width=125, anchor="e")
        self.tree.column("other_income", width=120, anchor="e")
        self.tree.column("expenses", width=120, anchor="e")
        self.tree.column("discrepancy", width=110, anchor="e")
        self.tree.column("closed_by", width=120, anchor="w")
        self.tree.column("status", width=80, anchor="center")

        scroll_y = ttk.Scrollbar(table_box, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll_y.set)
        setup_treeview_zebra_striping(self.tree)

        self.tree.pack(side="left", fill="both", expand=True)
        scroll_y.pack(side="right", fill="y")

        self.tree.bind("<Double-1>", lambda e: self._view_selected_z_report())

        self.paginator = TablePaginator(hist_card, self._render_history, page_size=25, bg=BG_SURFACE_CARD, fg=TEXT_PRIMARY)

        self.paginator.pack(fill="x", side="bottom", padx=SP_16, pady=(SP_0, SP_6))

    def load_data(self):
        """Memuat riwayat Z-Report harian dari API"""
        store_id = client_config.get("store_id", 1)

        def _task():
            return api_client.get_eod_history(store_id=store_id)

        def _on_done(res):
            if not self.winfo_exists():
                return
            self.daily_history = res or []
            self._render_history()

        def _on_err(err):
            if not self.winfo_exists():
                return
            messagebox.showerror("Error Riwayat EOD", str(err), parent=self)

        run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)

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

    def _do_close_the_day(self):
        target_date = self.ent_eod_date.get().strip()
        notes = self.ent_eod_notes.get().strip()

        if not messagebox.askyesno(
            "Konfirmasi Tutup Hari (Z-Report)",
            f"Anda yakin akan melakukan TUTUP HARI (Close The Day) untuk tanggal {target_date}?\n\n"
            "PERINGATAN: Seluruh shift kasir aktif pada tanggal ini akan ditutup otomatis dan transaksi akan DIKUNCI PERMANEN!",
            parent=self
        ):
            return

        store_id = client_config.get("store_id", 1)
        self.btn_eod_exec.configure(state="disabled", text="⏳ Memproses Tutup Hari...")
        self.lbl_eod_info.configure(text="Sedang merekonsiliasi seluruh shift, mengunci transaksi, dan menyusun snapshot stok...")
        self.lbl_eod_info.pack(fill="x", pady=(SP_4, SP_2))
        self.progress_eod.pack(fill="x", pady=(SP_0, SP_6))
        self.progress_eod.start(10)

        def _task():
            return api_client.close_the_day(store_id=store_id, closing_date=target_date, notes=notes)

        def _on_done(res):
            if not self.winfo_exists():
                return
            self.progress_eod.stop()
            self.progress_eod.pack_forget()
            self.lbl_eod_info.pack_forget()
            self.btn_eod_exec.configure(state="normal", text="🔒 Eksekusi Tutup Hari & Cetak Z-Report")

            messagebox.showinfo("Tutup Hari Selesai", res.get("message", "Tutup hari berhasil diproses!"), parent=self)
            self.main_app.refresh_active_shift()
            self.load_data()

            # F4-GUI: Ekstrak z_report dari respons API (perbaikan NameError z_data/z_txt)
            res_dict = res if isinstance(res, dict) else {}
            z_report = res_dict.get("z_report") or {}
            z_txt = format_z_report_text(z_report) if z_report else "-"

            # Kirim Notifikasi Telegram Tutup Hari (EOD Z-Report)
            try:
                from desktop.telegram_notifier import send_eod_notification
                store_name = client_config.get("store_name", "TOKOKU POS")
                proc_by = "-"
                if hasattr(self, "main_app") and getattr(self.main_app, "active_user", None):
                    proc_by = self.main_app.active_user.get("full_name") or self.main_app.active_user.get("username", "Admin / Petugas")

                send_eod_notification(
                    store_name=store_name,
                    closing_no=str(z_report.get("closing_no", "-")),
                    closing_date=str(z_report.get("closing_date") or target_date),
                    processed_by=proc_by,
                    total_sales=float(z_report.get("grand_total_sales") or 0.0),
                    total_trx=int(z_report.get("total_transactions", 0)),
                    total_shifts=int(z_report.get("total_shifts_processed") or z_report.get("total_shifts") or 1),
                    cash_sales=float(z_report.get("total_cash", 0.0)),
                    non_cash_sales=float(z_report.get("total_qris", 0.0)) + float(z_report.get("total_debit", 0.0)) + float(z_report.get("total_credit", 0.0))
                )
            except Exception as tg_err:
                print(f"[Telegram EOD Error]: {tg_err}")

            ReceiptDialog(self, "Laporan Resmi Z-Report (Tutup Hari)", z_txt)

        def _on_err(err):
            if not self.winfo_exists():
                return
            self.progress_eod.stop()
            self.progress_eod.pack_forget()
            self.lbl_eod_info.pack_forget()
            self.btn_eod_exec.configure(state="normal", text="🔒 Eksekusi Tutup Hari & Cetak Z-Report")
            messagebox.showerror("Gagal Tutup Hari", str(err), parent=self)

        run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)

    def _view_selected_z_report(self):
        selected = self.tree.selection()
        if not selected:
            messagebox.showinfo("Pilih Data", "Pilih salah satu baris Z-Report dari tabel riwayat!", parent=self)
            return

        closing_no = str(selected[0])

        def _task():
            return api_client.get_z_report(closing_no)

        def _on_done(res):
            if not self.winfo_exists():
                return
            txt = format_z_report_text(res)
            ReceiptDialog(self, f"Z-Report #{closing_no}", txt)

        def _on_err(err):
            if not self.winfo_exists():
                return
            messagebox.showerror("Error Z-Report", str(err), parent=self)

        run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)
