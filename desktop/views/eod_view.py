import tkinter as tk
from tkinter import ttk, messagebox
import customtkinter as ctk
from datetime import date
from desktop.styles import (
    BG_MAIN, BG_SURFACE, BG_CARD, BG_INPUT, BG_SURFACE_CARD, BG_INPUT_FIELD, BG_INPUT_MUTED,
    TEXT_PRIMARY, TEXT_SECONDARY, TEXT_MUTED, TEXT_PLACEHOLDER, TEXT_ON_DARK,
    BORDER_DEFAULT, BORDER_FOCUS,
    COLOR_BLUE, COLOR_CYAN, COLOR_GREEN, COLOR_YELLOW, COLOR_RED, COLOR_RED_HOVER,
    FONT_NAME, FONT_TITLE, FONT_SUBTITLE, FONT_BOLD, FONT_REGULAR, FONT_SMALL,
    format_rupiah, attach_focus_lifecycle, set_entry_state
)
from desktop.api_client import api_client, run_in_background
from desktop.config import client_config
from desktop.views.receipt_dialog import ReceiptDialog, format_z_report_text

class EODView(tk.Frame):
    def __init__(self, parent, main_app):
        super().__init__(parent, bg=BG_MAIN)
        self.main_app = main_app
        self._build_ui()

    def _build_ui(self):
        container = tk.Frame(self, bg=BG_MAIN, padx=18, pady=15)
        container.pack(fill="both", expand=True)

        # Form Close The Day Card
        form_card = ctk.CTkFrame(container, fg_color=BG_SURFACE_CARD, corner_radius=10, border_width=1, border_color=BORDER_DEFAULT)
        form_card.pack(fill="x", pady=(0, 15))

        tk.Label(form_card, text="EKSEKUSI TUTUP HARI / CLOSE THE DAY (Z-REPORT)", font=(FONT_NAME, 12, "bold"), fg=COLOR_RED, bg=BG_SURFACE_CARD).pack(anchor="w", padx=18, pady=(12, 4))
        tk.Label(form_card, text="Konsolidasi harian seluruh shift kasir dan penguncian permanen data transaksi hari ini (Data Locking):", font=FONT_REGULAR, fg=TEXT_MUTED, bg=BG_SURFACE_CARD).pack(anchor="w", padx=18, pady=(0, 12))

        input_row = ctk.CTkFrame(form_card, fg_color="transparent")
        input_row.pack(fill="x", padx=18, pady=(0, 15))

        tk.Label(input_row, text="Tanggal Tutup Hari *:", font=(FONT_NAME, 10, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left")
        self.ent_date = ctk.CTkEntry(
            input_row, font=(FONT_NAME, 11, "bold"), fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY,
            border_color=BORDER_DEFAULT, corner_radius=6, height=32, width=120
        )
        self.ent_date.insert(0, date.today().strftime("%Y-%m-%d"))
        self.ent_date.pack(side="left", padx=(8, 20))
        attach_focus_lifecycle(self.ent_date)

        tk.Label(input_row, text="Catatan Supervisor:", font=(FONT_NAME, 10, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left")
        self.ent_notes = ctk.CTkEntry(
            input_row, font=(FONT_NAME, 11), fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY,
            border_color=BORDER_DEFAULT, corner_radius=6, height=32, width=240
        )
        self.ent_notes.insert(0, "Tutup buku kasir harian")
        self.ent_notes.pack(side="left", padx=(8, 20))
        attach_focus_lifecycle(self.ent_notes)

        self.btn_exec = ctk.CTkButton(
            input_row, text="🔒 Eksekusi Tutup Hari", font=(FONT_NAME, 10, "bold"),
            fg_color=COLOR_RED, hover_color=COLOR_RED_HOVER, text_color=TEXT_ON_DARK,
            corner_radius=6, height=32, cursor="hand2", command=self._do_close_the_day
        )
        self.btn_exec.pack(side="right")

        self.lbl_eod_loading = tk.Label(form_card, text="", font=(FONT_NAME, 9, "bold"), fg=COLOR_YELLOW, bg=BG_SURFACE_CARD)
        self.progress_eod = ttk.Progressbar(form_card, mode="indeterminate")

        # History Table Card
        history_card = ctk.CTkFrame(container, fg_color=BG_SURFACE_CARD, corner_radius=10, border_width=1, border_color=BORDER_DEFAULT)
        history_card.pack(fill="both", expand=True)

        hist_head = ctk.CTkFrame(history_card, fg_color="transparent")
        hist_head.pack(fill="x", padx=18, pady=(12, 6))

        tk.Label(hist_head, text="ARSIP LAPORAN Z-REPORT (EOD HISTORICAL ARCHIVE)", font=(FONT_NAME, 11, "bold"), fg=COLOR_CYAN, bg=BG_SURFACE_CARD).pack(side="left")

        btn_view_z = ctk.CTkButton(
            hist_head, text="📊 Lihat & Cetak Z-Report Resmi", font=(FONT_NAME, 10, "bold"),
            fg_color=BG_INPUT_MUTED, hover_color="#cbd5e1", text_color=TEXT_PRIMARY,
            border_width=1, border_color=BORDER_DEFAULT,
            corner_radius=6, height=28, cursor="hand2", command=self._view_selected_z_report
        )
        btn_view_z.pack(side="right")

        table_box = tk.Frame(history_card, bg=BG_SURFACE_CARD)
        table_box.pack(fill="both", expand=True, padx=18, pady=(0, 4))

        cols = ("no", "closing_no", "date", "shifts", "trxs", "grand_total", "discrepancy", "closed_by", "status")
        self.tree = ttk.Treeview(table_box, columns=cols, show="headings", selectmode="browse", height=13)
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

        scroll_y = ttk.Scrollbar(table_box, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll_y.set)

        self.tree.pack(side="left", fill="both", expand=True)
        scroll_y.pack(side="right", fill="y")

        from desktop.views.pagination_helper import TablePaginator
        self.paginator = TablePaginator(history_card, self._render_history, page_size=15, bg=BG_SURFACE_CARD, fg=TEXT_PRIMARY)
        self.paginator.pack(fill="x", side="bottom", padx=18, pady=(0, 8))

        self.closings_list = []

    def load_data(self):
        store_id = client_config.get("store_id", 1)

        def _fetch():
            return api_client.get_eod_history(store_id=store_id)

        def _update_ui(closings):
            if not self.winfo_exists():
                return
            self.closings_list = closings or []
            self._render_history()

        run_in_background(_fetch, on_done=_update_ui, root=self)

    def _render_history(self):
        for row in self.tree.get_children():
            self.tree.delete(row)

        page_items, start_idx = self.paginator.get_slice(self.closings_list)

        for idx, c in enumerate(page_items):
            self.tree.insert("", "end", iid=str(c.get("closing_no", c.get("id"))), values=(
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

    def _do_close_the_day(self):
        target_date = self.ent_date.get().strip()
        notes = self.ent_notes.get().strip()

        if not messagebox.askyesno(
            "Konfirmasi Tutup Hari",
            f"Anda yakin akan melakukan TUTUP HARI (Close The Day) untuk tanggal {target_date}?\n\n"
            "PERINGATAN: Seluruh shift kasir aktif pada tanggal ini akan ditutup otomatis dan transaksi akan DIKUNCI PERMANEN!",
            parent=self
        ):
            return

        store_id = client_config.get("store_id", 1)
        self.btn_exec.configure(state="disabled", text="⏳ Memproses Tutup Hari...")
        self.ent_date.configure(state="disabled")
        self.ent_notes.configure(state="disabled")
        self.lbl_eod_loading.configure(text="Sedang merekonsiliasi seluruh shift, transaksi, dan mencetak Z-Report...")
        self.lbl_eod_loading.pack(fill="x", padx=18, pady=(4, 2))
        self.progress_eod.pack(fill="x", padx=18, pady=(0, 6))
        self.progress_eod.start(10)

        def _task():
            return api_client.close_the_day(store_id=store_id, closing_date=target_date, notes=notes)

        def _on_done(res):
            if not self.winfo_exists():
                return
            self.progress_eod.stop()
            self.progress_eod.pack_forget()
            self.lbl_eod_loading.pack_forget()
            self.btn_exec.configure(state="normal", text="🔒 Eksekusi Tutup Hari")
            self.ent_date.configure(state="normal")
            self.ent_notes.configure(state="normal")

            messagebox.showinfo("Tutup Hari Selesai", res["message"], parent=self)
            self.load_data()
            self.main_app.refresh_active_shift()

            z_data = res.get("z_report", {})
            z_txt = format_z_report_text(z_data)
            ReceiptDialog(self, "Laporan Resmi Z-Report (Tutup Hari)", z_txt)

        def _on_err(err):
            if not self.winfo_exists():
                return
            self.progress_eod.stop()
            self.progress_eod.pack_forget()
            self.lbl_eod_loading.pack_forget()
            self.btn_exec.configure(state="normal", text="🔒 Eksekusi Tutup Hari")
            self.ent_date.configure(state="normal")
            self.ent_notes.configure(state="normal")
            messagebox.showerror("Gagal Tutup Hari", str(err), parent=self)

        run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)

    def _view_selected_z_report(self):
        selected = self.tree.selection()
        if not selected:
            messagebox.showinfo("Pilih Data", "Pilih baris riwayat Z-Report yang ingin dicetak / dilihat!", parent=self)
            return

        closing_no = str(selected[0])
        try:
            z_data = api_client.get_z_report(closing_no)
            z_txt = format_z_report_text(z_data)
            ReceiptDialog(self, f"Z-Report #{closing_no}", z_txt)
        except Exception as e:
            messagebox.showerror("Error", str(e), parent=self)

FONT_NAME = "Segoe UI"
