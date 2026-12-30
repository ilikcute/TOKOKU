import tkinter as tk
from tkinter import ttk, messagebox
import customtkinter as ctk

from desktop.styles import (
    BG_INPUT_FIELD,
    BG_INPUT_MUTED,
    BG_MAIN,
    BG_SURFACE_CARD,
    BORDER_DEFAULT,
    COLOR_CYAN,
    COLOR_PRIMARY,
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
    SP_8,
    SP_12,
    SP_16,
    SP_4,
)
from desktop.api_client import api_client, run_in_background
from desktop.config import client_config
from desktop.logger import get_logger
from desktop.views.receipt_dialog import ReceiptDialog, format_eom_report_text
from desktop.views.button_helper import (
    create_btn_danger,
    create_btn_primary,
    create_btn_secondary,
)
from desktop.views.pagination_helper import TablePaginator
from desktop.views.table_helper import sync_tree_empty_state
from desktop.design_system import auto_wrap_label, create_text_input, ds_search_entry
from desktop.views.modal_helper import StandardModal
from desktop.locale_id import get_today_wib
from desktop.styles import FONT_LABEL, FONT_MICRO, FONT_SMALL, FONT_SIZE_BODY, font_px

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

        # 1. Form Eksekusi Tutup Bulan (EOM) - Unified Single Card
        exec_card = ctk.CTkFrame(container, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        exec_card.pack(fill="x", pady=(SP_0, SP_8))

        exec_inner = tk.Frame(exec_card, bg=BG_SURFACE_CARD, padx=SP_16, pady=SP_12)
        exec_inner.pack(fill="x")

        tk.Label(
            exec_inner, text="Penutupan Buku Bulanan (Month End / EOM)",
            font=FONT_LABEL, fg=TEXT_PRIMARY, bg=BG_SURFACE_CARD
        ).pack(anchor="w", pady=(SP_0, SP_4))

        input_row = tk.Frame(exec_inner, bg=BG_SURFACE_CARD)
        input_row.pack(fill="x", pady=(SP_0, SP_8))

        tk.Label(input_row, text="Tahun *:", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left")
        today = get_today_wib()
        self.ent_eom_year = ds_search_entry(
            input_row, placeholder="", width=9, font=FONT_LABEL
        )
        self.ent_eom_year.insert(0, str(today.year))
        self.ent_eom_year.pack(side="left", padx=(SP_4, SP_16))

        tk.Label(input_row, text="Bulan (1-12) *:", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left")
        self.ent_eom_month = ds_search_entry(
            input_row, placeholder="", width=7, font=FONT_LABEL
        )
        self.ent_eom_month.insert(0, str(today.month))
        self.ent_eom_month.pack(side="left", padx=(SP_4, SP_16))

        tk.Label(input_row, text="Catatan Tutup Bulan:", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left")
        self.ent_eom_notes = ds_search_entry(
            input_row, placeholder="", width=26, font=FONT_SMALL
        )
        self.ent_eom_notes.insert(0, "Tutup buku bulanan toko")
        self.ent_eom_notes.pack(side="left", padx=(SP_4, SP_16))

        self.btn_eom_exec = create_btn_danger(
            input_row, text="Eksekusi Tutup Bulan (EOM)", command=self._do_close_the_month
        )
        self.btn_eom_exec.pack(side="right")

        self.btn_eom_preview = create_btn_secondary(
            input_row, text="Pratinjau Status Bulan", command=self._do_preview_month
        )
        self.btn_eom_preview.pack(side="right", padx=(SP_0, SP_8))

        self.lbl_eom_info = tk.Label(exec_inner, text="", font=FONT_LABEL, fg=COLOR_YELLOW, bg=BG_SURFACE_CARD)
        self.progress_eom = ttk.Progressbar(exec_inner, mode="indeterminate")

        # Petunjuk Singkat EOM
        eom_guide = tk.Frame(
            exec_inner, bg=BG_INPUT_MUTED, relief="flat", bd=0,
            highlightthickness=1, highlightbackground=BORDER_DEFAULT, padx=SP_12, pady=SP_8
        )
        eom_guide.pack(fill="x", pady=(SP_4, SP_0))
        txt = (
            "Ketentuan Tutup Buku Bulanan (EOM):\n"
            "• Pastikan seluruh tanggal aktif dalam bulan tersebut telah diselesaikan proses TUTUP HARI (EOD / Z-Report).\n"
            "• Sistem mengunci saldo persediaan bulanan untuk kebutuhan audit akuntansi & pajak, serta menerbitkan Laporan Resmi EOM."
        )
        lbl_eom_guide = tk.Label(eom_guide, text=txt, font=FONT_MICRO, fg=TEXT_MUTED, bg=BG_INPUT_MUTED, justify="left")
        lbl_eom_guide.pack(anchor="w")
        auto_wrap_label(lbl_eom_guide)

        # 3. Riwayat Penutupan Bulan (EOM History)
        hist_card = ctk.CTkFrame(container, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        hist_card.pack(fill="both", expand=True)

        hist_head = tk.Frame(hist_card, bg=BG_SURFACE_CARD, padx=SP_16, pady=SP_8)
        hist_head.pack(fill="x")

        tk.Label(
            hist_head, text="Riwayat Penutupan Bulan (EOM)",
            font=FONT_LABEL, fg=TEXT_PRIMARY, bg=BG_SURFACE_CARD
        ).pack(side="left")

        self.btn_reopen_eom = create_btn_danger(
            hist_head, text="Buka Tutup Bulan (Reopen)", command=self._reopen_selected_eom
        )
        self.btn_reopen_eom.pack(side="right", padx=(SP_4, SP_0))

        self.btn_reprint_eom = create_btn_primary(
            hist_head, text="Cetak Ulang Laporan EOM", command=self._view_selected_eom_report
        )
        self.btn_reprint_eom.pack(side="right")

        self.paginator = TablePaginator(hist_card, self._render_history, page_size=25, bg=BG_SURFACE_CARD, fg=TEXT_PRIMARY)
        self.paginator.pack(fill="x", side="bottom", padx=SP_16, pady=(SP_0, SP_4))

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

        self.tree.bind(
            "<Double-1>",
            lambda e: self._view_selected_eom_report() if self.tree.identify_region(e.x, e.y) == "cell" and self.tree.selection() else None,
        )

    def load_data(self):
        """Memuat riwayat EOM bulanan dari API"""
        self._load_seq = getattr(self, "_load_seq", 0) + 1
        req_seq = self._load_seq
        store_id = client_config.get("store_id") or 1

        def _task():
            return api_client.get_monthly_closings(store_id=store_id, limit=60)

        def _on_done(res):
            if not self.winfo_exists() or getattr(self, "_load_seq", 0) != req_seq:
                return
            self.monthly_history = res or []
            self._render_history()

        def _on_err(err):
            if not self.winfo_exists() or getattr(self, "_load_seq", 0) != req_seq:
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
        sync_tree_empty_state(
            self.tree,
            title="Belum ada riwayat tutup bulan",
            subtitle="Jalankan Tutup Bulan setelah seluruh Z-Report harian selesai.",
            action_text="Segarkan",
            on_action=self.load_data,
        )

    def _do_preview_month(self):
        try:
            yr = int(self.ent_eom_year.get().strip())
            mo = int(self.ent_eom_month.get().strip())
        except ValueError:
            messagebox.showerror("Input Tidak Valid", "Tahun dan bulan harus berupa angka valid!", parent=self)
            return

        if not (1 <= mo <= 12):
            messagebox.showerror("Bulan Tidak Valid", "Bulan harus berada di antara 1 dan 12!", parent=self)
            return
        if yr < 2000 or yr > 2100:
            messagebox.showerror("Tahun Tidak Valid", "Tahun harus berupa 4 digit yang valid (contoh: 2026)!", parent=self)
            return

        store_id = client_config.get("store_id") or 1
        self.btn_eom_preview.configure(state="disabled")
        self.lbl_eom_info.configure(text=f"Memeriksa status operasional periode {yr}-{mo:02d}...")
        self.lbl_eom_info.pack(fill="x", pady=(SP_4, SP_4))

        def _task():
            return api_client.preview_monthly_closing(store_id=store_id, year=yr, month=mo)

        def _on_done(res):
            if not self.winfo_exists():
                return
            self.btn_eom_preview.configure(state="normal")
            self.lbl_eom_info.pack_forget()
            if not res:
                messagebox.showinfo("Pratinjau EOM", "Tidak ada data untuk periode ini.", parent=self)
                return

            period_str = res.get("period", f"{yr}-{mo:02d}")
            is_closed = res.get("is_already_closed", False)
            can_close = res.get("can_close_month", False)
            unclosed_dates = res.get("unclosed_active_dates", [])
            prov = res.get("provisional_summary", {})

            lines = [f"PRATINJAU STATUS BULAN {period_str}"]
            lines.append("=" * 38)
            if is_closed:
                lines.append(f"Status: SUDAH PERNAH DITUTUP (No: {res.get('existing_closing_no')})")
            else:
                lines.append(f"Status: BELUM DITUTUP ({'SIAP TUTUP BUKU' if can_close else 'BELUM BISA TUTUP'})")

            lines.append(f"Hari Kalender   : {res.get('calendar_days', 0)} Hari")
            lines.append(f"Hari Operasional: {res.get('total_days_operated', 0)} Hari")
            lines.append(f"Total Shift     : {prov.get('total_shifts', 0)} Shift")
            lines.append(f"Total Transaksi : {prov.get('total_transactions', 0)} Trx")
            lines.append(f"Estimasi Omset  : {format_rupiah(prov.get('grand_total_sales', 0))}")
            if prov.get("total_tax", 0) > 0:
                lines.append(f"Estimasi PPN    : {format_rupiah(prov.get('total_tax', 0))}")

            if unclosed_dates:
                lines.append("\nPERHATIAN:")
                lines.append(f"Ditemukan {len(unclosed_dates)} tanggal dengan shift/transaksi aktif yang BELUM di-EOD:")
                for d_str in unclosed_dates[:5]:
                    lines.append(f"• {d_str}")
                if len(unclosed_dates) > 5:
                    lines.append(f"• ... dan {len(unclosed_dates)-5} hari lainnya")
                lines.append("Selesaikan Tutup Hari (EOD) pada tanggal tersebut terlebih dahulu.")
            elif res.get("warning"):
                lines.append(f"\nCatatan: {res.get('warning')}")

            if unclosed_dates or not can_close and not is_closed:
                messagebox.showwarning("Pratinjau EOM", "\n".join(lines), parent=self)
            else:
                messagebox.showinfo("Pratinjau EOM", "\n".join(lines), parent=self)

        def _on_err(err):
            if not self.winfo_exists():
                return
            self.btn_eom_preview.configure(state="normal")
            self.lbl_eom_info.pack_forget()
            messagebox.showerror("Error Pratinjau", str(err), parent=self)

        run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)

    def _confirm_eom_period_typed(self, period_target: str) -> bool:
        """Dialog konfirmasi ketik nama periode (YYYY-MM) sebelum mengunci buku bulanan permanen."""
        result = {"confirmed": False}
        dlg = StandardModal(
            self,
            title="Konfirmasi Tutup Buku Bulanan (EOM)",
            width=480,
            height=290,
            resizable=False,
            scrollable=False,
        )
        body = tk.Frame(dlg.card_container, bg=BG_SURFACE_CARD)
        body.pack(fill="both", expand=True)

        msg = (
            f"Seluruh transaksi harian dan saldo persediaan periode {period_target} "
            f"akan DIKUNCI PERMANEN dan tidak dapat diubah kembali.\n\n"
            f"Ketik {period_target} untuk mengonfirmasi:"
        )
        lbl_msg = tk.Label(
            body, text=msg, font=font_px(FONT_SIZE_BODY),
            fg=TEXT_PRIMARY, bg=BG_SURFACE_CARD, justify="left", anchor="w",
        )
        lbl_msg.pack(fill="x", pady=(SP_0, SP_12))
        auto_wrap_label(lbl_msg)

        wrap_ent, ent_confirm = create_text_input(body, font=font_px(FONT_SIZE_BODY, "bold"))
        wrap_ent.pack(fill="x", pady=(SP_0, SP_8))

        def _do_confirm():
            if ent_confirm.get().strip() != period_target:
                return
            result["confirmed"] = True
            dlg.close_modal()

        btn_exec = create_btn_danger(
            dlg.bottom_bar, text="Kunci Periode Permanen", size="md", command=_do_confirm
        )
        btn_exec.configure(state="disabled")
        btn_exec.pack(side="right", padx=(SP_8, SP_0))
        dlg.btn_cancel.configure(text="Batal [Esc]")
        dlg._sync_footer_order()

        def _on_key(_e=None):
            matched = ent_confirm.get().strip() == period_target
            btn_exec.configure(state="normal" if matched else "disabled")

        ent_confirm.bind("<KeyRelease>", _on_key)
        # Enter tidak boleh langsung mengeksekusi aksi penguncian permanen
        dlg.bind("<Return>", lambda _e: "break")
        ent_confirm.bind("<Return>", lambda _e: "break")
        dlg.after_idle(lambda: dlg.btn_cancel.focus_set() if dlg.winfo_exists() else None)
        self.wait_window(dlg)
        return result["confirmed"]

    def _do_close_the_month(self):
        try:
            yr = int(self.ent_eom_year.get().strip())
            mo = int(self.ent_eom_month.get().strip())
        except ValueError:
            messagebox.showerror("Input Tidak Valid", "Tahun dan bulan harus berupa angka valid!", parent=self)
            return

        if not (1 <= mo <= 12):
            messagebox.showerror("Bulan Tidak Valid", "Bulan harus berada di antara 1 dan 12!", parent=self)
            return
        if yr < 2000 or yr > 2100:
            messagebox.showerror("Tahun Tidak Valid", "Tahun harus berupa 4 digit yang valid (contoh: 2026)!", parent=self)
            return

        notes = self.ent_eom_notes.get().strip()
        store_id = client_config.get("store_id") or 1
        period_target = f"{yr}-{mo:02d}"

        if not self._confirm_eom_period_typed(period_target):
            return

        self.btn_eom_exec.configure(state="disabled", text="Memproses Tutup Bulan...")
        self.btn_eom_preview.configure(state="disabled")
        self.lbl_eom_info.configure(text="Sedang mengkonsolidasi seluruh Z-Report harian dan mengunci snapshot persediaan bulanan...")
        self.lbl_eom_info.pack(fill="x", pady=(SP_4, SP_4))
        self.progress_eom.pack(fill="x", pady=(SP_0, SP_4))
        self.progress_eom.start(10)

        def _task():
            try:
                return api_client.close_month(store_id=store_id, year=yr, month=mo, notes=notes)
            except Exception as initial_err:
                status_code = getattr(initial_err, "status_code", None)
                if status_code in (400, 401, 403, 404, 409, 422):
                    raise initial_err

                err_str = str(initial_err).lower()
                is_client_error = any(kw in err_str for kw in ("400", "401", "403", "404", "409", "422", "ditolak", "tidak ditemukan", "sudah pernah", "sudah ditutup"))
                if is_client_error:
                    raise initial_err

                logger.warning(
                    f"[EOM] close_month network/timeout error ({type(initial_err).__name__}: {initial_err}). "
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
            self.btn_eom_exec.configure(state="normal", text="Eksekusi Tutup Bulan (EOM)")
            self.btn_eom_preview.configure(state="normal")

            messagebox.showinfo("Tutup Bulan Selesai", res.get("message", "Tutup buku bulanan berhasil diselesaikan!"), parent=self)
            self.load_data()

            eom_data = res.get("eom_report", {})
            eom_txt = format_eom_report_text(eom_data)

            # Kirim Notifikasi Telegram Tutup Buku Bulanan (EOM)
            try:
                from desktop.telegram_notifier import send_eom_notification
                store_name = client_config.get("store_name", "TOKOKU POS")
                proc_by = "-"
                user_obj = getattr(self.main_app, "current_user", None) or getattr(self.main_app, "active_user", None)
                if user_obj:
                    proc_by = user_obj.get("full_name") or user_obj.get("username", "Admin / Petugas")
                
                send_eom_notification(
                    store_name=store_name,
                    closing_no=str(eom_data.get("closing_no", "-")),
                    period=f"{yr}-{mo:02d}",
                    processed_by=proc_by,
                    grand_total_sales=float(eom_data.get("grand_total_sales") or 0.0),
                    total_transactions=int(eom_data.get("total_transactions") or 0),
                    total_inventory_cost=float(eom_data.get("total_inventory_cost_value") or 0.0),
                    total_days=int(eom_data.get("total_days_operated") or 0),
                    total_shifts=int(eom_data.get("total_shifts_processed") or eom_data.get("total_shifts") or 0)
                )
            except Exception as tg_err:
                logger.warning(f"[Telegram EOM Error]: {tg_err}")

            ReceiptDialog(self, f"Laporan Resmi EOM ({yr}-{mo:02d})", eom_txt, open_drawer=False)

        def _on_err(err):
            if not self.winfo_exists():
                return
            self.progress_eom.stop()
            self.progress_eom.pack_forget()
            self.lbl_eom_info.pack_forget()
            self.btn_eom_exec.configure(state="normal", text="Eksekusi Tutup Bulan (EOM)")
            self.btn_eom_preview.configure(state="normal")
            self.load_data()
            messagebox.showerror("Gagal Tutup Bulan", str(err), parent=self)

        run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)

    def _view_selected_eom_report(self):
        selected = self.tree.selection()
        if not selected:
            messagebox.showinfo("Pilih Data", "Pilih salah satu baris EOM Report dari tabel riwayat!", parent=self)
            return

        closing_no = str(selected[0])
        if hasattr(self, "btn_reprint_eom"):
            self.btn_reprint_eom.configure(state="disabled")

        def _task():
            return api_client.get_monthly_report(closing_no)

        def _on_done(res):
            if not self.winfo_exists():
                return
            if hasattr(self, "btn_reprint_eom"):
                self.btn_reprint_eom.configure(state="normal")
            txt = format_eom_report_text(res)
            ReceiptDialog(self, f"EOM Report #{closing_no}", txt, open_drawer=False)

        def _on_err(err):
            if not self.winfo_exists():
                return
            if hasattr(self, "btn_reprint_eom"):
                self.btn_reprint_eom.configure(state="normal")
            messagebox.showerror("Error EOM Report", str(err), parent=self)

        run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)

    def _reopen_selected_eom(self):
        selected = self.tree.selection()
        if not selected:
            messagebox.showinfo("Pilih Data", "Pilih salah satu baris EOM Report yang ingin dibuka kembali!", parent=self)
            return

        closing_no = str(selected[0])
        item_vals = self.tree.item(closing_no, "values")
        period_str = str(item_vals[2]).strip() if len(item_vals) > 2 else ""

        try:
            parts = period_str.split("-")
            year = int(parts[0])
            month = int(parts[1])
        except Exception:
            messagebox.showerror("Error", f"Format periode '{period_str}' tidak valid untuk pembatalan!", parent=self)
            return

        if not messagebox.askyesno(
            "Konfirmasi Buka Tutup Bulan (Reopen EOM)",
            f"Apakah Anda yakin ingin MEMBATALKAN / MEMBUKA KEMBALI Tutup Bulan (EOM {period_str})?\n\n"
            f"Perhatian:\n"
            f"• Rekap bulanan dan jurnal penutupan EOM akan dibatalkan/dihapus.\n"
            f"• Snapshot saldo stok bulanan periode ini akan dibersihkan.\n"
            f"• Seluruh Tutup Hari (EOD) pada bulan tersebut akan di-unlock (status kembali terbuka).\n"
            f"• Anda kemudian dapat membuka Tutup Hari (EOD) tertentu jika ada transaksi yang perlu diperbaiki.\n\n"
            f"Lanjutkan pembatalan Tutup Bulan ({period_str})?",
            parent=self
        ):
            return

        store_id = client_config.get("store_id") or 1
        if hasattr(self, "btn_reopen_eom"):
            self.btn_reopen_eom.configure(state="disabled")

        def _task():
            return api_client.reopen_month(
                store_id=store_id,
                year=year,
                month=month,
                reason="Buka Tutup Bulan dari Desktop UI"
            )

        def _on_done(res):
            if not self.winfo_exists():
                return
            if hasattr(self, "btn_reopen_eom"):
                self.btn_reopen_eom.configure(state="normal")
            messagebox.showinfo(
                "Berhasil",
                f"Tutup Bulan (EOM {period_str}) berhasil dibuka kembali!\n"
                f"Status: {res.get('message', 'Sukses')}",
                parent=self
            )
            self.load_data()

        def _on_err(err):
            if not self.winfo_exists():
                return
            if hasattr(self, "btn_reopen_eom"):
                self.btn_reopen_eom.configure(state="normal")
            messagebox.showerror("Gagal Buka Tutup Bulan", str(err), parent=self)

        run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)
