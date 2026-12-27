import tkinter as tk
from tkinter import ttk, messagebox
import customtkinter as ctk
from datetime import datetime

from desktop.styles import (
    BG_MAIN,
    BG_SURFACE_CARD,
    BORDER_DEFAULT,
    COLOR_CYAN,
    COLOR_GREEN,
    COLOR_PRIMARY,
    COLOR_YELLOW,
    FONT_NAME,
    TEXT_PRIMARY,
    center_window,
    format_rupiah,
    get_zebra_tag,
    setup_treeview_zebra_striping,
)
from desktop.spacing import (
    SP_0,
    SP_10,
    SP_12,
    SP_16,
    SP_4,
    SP_8,
)
from desktop.api_client import api_client, run_in_background
from desktop.config import client_config
from desktop.locale_id import format_qty_display
from desktop.views.button_helper import (
    create_btn_primary,
    create_btn_secondary,
    create_btn_success,
    create_btn_outline,
    create_btn_refresh,
)
from desktop.views.pagination_helper import TablePaginator
from desktop.design_system import ds_filter_combobox, ds_filter_label, ds_search_entry
from desktop.views.view_mixins import KPICardMixin
from desktop.styles import FONT_LABEL
from desktop.styles import FONT_ITALIC
from desktop.views.table_helper import sync_tree_empty_state
from desktop.views.inventory_view import (
    generate_berita_acara_text, KKSODocumentPreviewDialog,
    KKSOReconciliationDialog, KKSORevisionHistoryDialog
)


class ReportKKSOView(KPICardMixin, tk.Frame):
    """
    📑 View Laporan Hasil Stock Opname (KKSO)
    Halaman Tab Utama untuk Arsip & Riwayat Seluruh Sesi Audit Fisik Toko, Penyesuaian Saldo,
    Analisis Akurasi, dan Cetak Berita Acara KKSO.
    """
    def __init__(self, parent, main_app):
        super().__init__(parent, bg=BG_MAIN)
        self.main_app = main_app

        self.sessions = []
        self.is_loading = False

        self._build_ui()
        is_unauth_main = getattr(main_app, "__class__", None).__name__ == "MainWindow" and getattr(main_app, "current_user", None) is None
        if not is_unauth_main:
            self.load_sessions()

    def _build_ui(self):
        container = tk.Frame(self, bg=BG_MAIN, padx=SP_16, pady=SP_12)
        container.pack(fill="both", expand=True)

        # 1. Main Content Card
        main_card = ctk.CTkFrame(container, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        main_card.pack(fill="both", expand=True)

        # 2. KPI Summary Row (4 Cards)
        kpi_row = tk.Frame(main_card, bg=BG_SURFACE_CARD, padx=SP_16, pady=SP_10)
        kpi_row.pack(fill="x")
        for i in range(4):
            kpi_row.columnconfigure(i, weight=1)

        self.kpi_total_sessions = self._create_kpi_card(kpi_row, 0, "Total Sesi KKSO", "0 Sesi", COLOR_PRIMARY)
        self.kpi_finalized_sessions = self._create_kpi_card(kpi_row, 1, "Sesi Selesai (Adjusted)", "0 Sesi", COLOR_GREEN)
        self.kpi_total_items = self._create_kpi_card(kpi_row, 2, "Total Item Diaudit", "0 Item", COLOR_CYAN)
        self.kpi_net_variance = self._create_kpi_card(kpi_row, 3, "Total Nilai Varian", "Rp 0", COLOR_YELLOW)

        # 3. Filter Toolbar & Action Buttons (Unified Single Card)
        tb = tk.Frame(main_card, bg=BG_SURFACE_CARD, padx=SP_16)
        tb.pack(fill="x", pady=(SP_0, SP_10))

        # Row 1: Judul Modul & Tombol Aksi
        tb_r1 = tk.Frame(tb, bg=BG_SURFACE_CARD)
        tb_r1.pack(fill="x", pady=(0, 4))

        tk.Label(
            tb_r1,
            text="LAPORAN HASIL STOCK OPNAME (KKSO)",
            font=FONT_LABEL,
            fg=COLOR_CYAN,
            bg=BG_SURFACE_CARD
        ).pack(side="left")

        btn_refresh = create_btn_refresh(
            tb_r1, command=self.load_sessions, size="sm"
        )
        btn_refresh.pack(side="right")

        btn_print_ba = create_btn_secondary(
            tb_r1, text="Cetak Berita Acara KKSO", size="sm", command=self._print_selected_session
        )
        btn_print_ba.pack(side="right", padx=(0, SP_4))

        btn_open_recon = create_btn_primary(
            tb_r1, text="Buka Detail / Rekonsiliasi", size="sm", command=self._open_selected_recon
        )
        btn_open_recon.pack(side="right", padx=(0, SP_4))

        btn_history = create_btn_outline(
            tb_r1, text="Riwayat Log Revisi", size="sm", command=self._open_selected_revisions
        )
        btn_history.pack(side="right", padx=(0, SP_4))

        # Row 2: Filter Controls
        tb_r2 = tk.Frame(tb, bg=BG_SURFACE_CARD)
        tb_r2.pack(fill="x")

        ds_filter_label(tb_r2, text="Filter Status:").pack(side="left", padx=(SP_0, SP_4))
        self.cb_status = ds_filter_combobox(
            tb_r2,
            values=["Semua Status", "FINALIZED (Selesai/Adjusted)", "DRAFT_RECONCILED (Draft Rekonsiliasi)", "IN_PROGRESS (Sedang Dihitung)"],
            width=28,
            command=lambda e: self._on_filter_changed()
        )
        self.cb_status.set("Semua Status")
        self.cb_status.pack(side="left", padx=(SP_0, SP_12))

        ds_filter_label(tb_r2, text="Cari:").pack(side="left", padx=(SP_4, SP_4))
        self.ent_search = ds_search_entry(
            tb_r2, placeholder_text="No. KKSO / Petugas...", width=180,
            command=self._on_filter_changed
        )
        self.ent_search.pack(side="left", padx=(SP_0, SP_12))

        # 5. Treeview Table
        table_frame = tk.Frame(main_card, bg=BG_SURFACE_CARD, padx=SP_16)
        table_frame.pack(fill="both", expand=True, pady=(SP_0, SP_10))

        cols = ("no", "opname_no", "store", "type", "items", "diff_qty", "diff_amount", "status", "start_time", "end_time", "creator", "devices", "counters", "finalizer")
        self.tree = ttk.Treeview(table_frame, columns=cols, show="headings", selectmode="browse")

        self.tree.heading("no", text="No.")
        self.tree.heading("opname_no", text="No. KKSO")
        self.tree.heading("store", text="Toko / Cabang")
        self.tree.heading("type", text="Cakupan")
        self.tree.heading("items", text="Item (Dihitung)")
        self.tree.heading("diff_qty", text="Selisih Unit")
        self.tree.heading("diff_amount", text="Nilai Varian")
        self.tree.heading("status", text="Status")
        self.tree.heading("start_time", text="Waktu Mulai")
        self.tree.heading("end_time", text="Waktu Selesai")
        self.tree.heading("creator", text="Pembuat Sesi")
        self.tree.heading("devices", text="Perangkat")
        self.tree.heading("counters", text="Dihitung Oleh")
        self.tree.heading("finalizer", text="Finalisator")

        self.tree.column("no", width=35, anchor="center")
        self.tree.column("opname_no", width=140, anchor="w")
        self.tree.column("store", width=110, anchor="w")
        self.tree.column("type", width=120, anchor="w")
        self.tree.column("items", width=105, anchor="center")
        self.tree.column("diff_qty", width=95, anchor="e")
        self.tree.column("diff_amount", width=120, anchor="e")
        self.tree.column("status", width=140, anchor="center")
        self.tree.column("start_time", width=125, anchor="center")
        self.tree.column("end_time", width=125, anchor="center")
        self.tree.column("creator", width=110, anchor="w")
        self.tree.column("devices", width=105, anchor="center")
        self.tree.column("counters", width=160, anchor="w")
        self.tree.column("finalizer", width=110, anchor="w")

        setup_treeview_zebra_striping(self.tree)

        scroll_y = ttk.Scrollbar(table_frame, orient="vertical", command=self.tree.yview)
        scroll_x = ttk.Scrollbar(table_frame, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=scroll_y.set, xscrollcommand=scroll_x.set)

        scroll_y.pack(side="right", fill="y")
        scroll_x.pack(side="bottom", fill="x")
        self.tree.pack(side="left", fill="both", expand=True)

        # Indikator Potongan Limit
        self.lbl_cutoff_notice = tk.Label(
            main_card, text="", font=FONT_ITALIC,
            fg=COLOR_YELLOW, bg=BG_SURFACE_CARD
        )
        self.lbl_cutoff_notice.pack(fill="x", padx=SP_16, pady=(0, 0))

        # Paginasi Terpusat
        self.paginator = TablePaginator(
            main_card,
            on_page_changed_callback=self._render_table,
            page_size=25,
            bg=BG_SURFACE_CARD,
            fg=TEXT_PRIMARY,
            compact=False
        )
        self.paginator.pack(fill="x", padx=SP_16, pady=(0, SP_8))

        self.tree.bind("<Double-1>", lambda e: self._open_selected_recon())



    def load_data(self):
        """Standardized lifecycle contract (gemini.md Bab 7.1)."""
        self.load_sessions()

    def load_sessions(self):
        if self.is_loading:
            return
        self.is_loading = True

        store_id = client_config.get("store_id", 1)

        def _task():
            return api_client.get_stock_opname_sessions(store_id=store_id, limit=200)

        def _on_done(res):
            if not self.winfo_exists():
                return
            self.is_loading = False
            self.sessions = res or []
            if hasattr(self, "lbl_cutoff_notice"):
                if len(self.sessions) >= 200:
                    self.lbl_cutoff_notice.configure(
                        text="Menampilkan 200 sesi KKSO terbaru — gunakan filter status atau pencarian untuk melihat sesi lainnya."
                    )
                else:
                    self.lbl_cutoff_notice.configure(text="")
            if hasattr(self, "paginator"):
                self.paginator.current_page = 1
            self._render_table()

        def _on_err(err):
            if not self.winfo_exists():
                return
            self.is_loading = False
            messagebox.showerror("Gagal Memuat Laporan KKSO", str(err), parent=self)

        run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)

    def _on_filter_changed(self):
        if hasattr(self, "paginator"):
            self.paginator.current_page = 1
        self._render_table()

    def _render_table(self):
        for row in self.tree.get_children():
            self.tree.delete(row)

        q = self.ent_search.get().strip().lower()
        st_filter = self.cb_status.get()

        filtered_sessions = []

        for s in self.sessions:
            st = s.get("status", "")

            # Filtering
            if "FINALIZED" in st_filter and st != "FINALIZED":
                continue
            if "DRAFT_RECONCILED" in st_filter and st != "DRAFT_RECONCILED":
                continue
            if "IN_PROGRESS" in st_filter and st != "IN_PROGRESS":
                continue

            op_no = s.get("opname_no", "-")
            creator = s.get("created_by_name", "-")
            devices = s.get("counting_devices", "-") or "-"
            counters = s.get("counting_operators", "-") or "-"
            finalizer = s.get("finalized_by_name", "-") or "-"

            if (
                q
                and q not in op_no.lower()
                and q not in creator.lower()
                and q not in devices.lower()
                and q not in counters.lower()
                and q not in finalizer.lower()
            ):
                continue

            filtered_sessions.append(s)

        active_kpi_sessions = [s for s in filtered_sessions if s.get("status") != "CANCELLED"]
        total_sessions = len(active_kpi_sessions)
        finalized_cnt = sum(1 for s in active_kpi_sessions if s.get("status") == "FINALIZED")
        total_items_audited = sum(s.get("total_items", 0) for s in active_kpi_sessions)
        total_net_var = sum(s.get("total_diff_amount", 0.0) for s in active_kpi_sessions)

        if hasattr(self, "paginator"):
            sliced_sessions, start_idx = self.paginator.get_slice(filtered_sessions)
        else:
            sliced_sessions, start_idx = filtered_sessions, 0

        for offset, s in enumerate(sliced_sessions, 1):
            idx = start_idx + offset
            st = s.get("status", "")
            op_no = s.get("opname_no", "-")
            creator = s.get("created_by_name", "-")
            devices = s.get("counting_devices", "-") or "-"
            counters = s.get("counting_operators", "-") or "-"
            finalizer = s.get("finalized_by_name", "-") or "-"

            tot_it = s.get("total_items", 0)
            cnt_it = s.get("counted_items", 0)
            items_str = f"{cnt_it} / {tot_it}"

            diff_q = s.get("total_diff_qty") or 0
            diff_q_str = f"{format_qty_display(diff_q, signed=True)} Unit"
            diff_amt = float(s.get("total_diff_amount") or 0.0)

            if s.get("opname_type") == "BY_RACK":
                cakupan_str = f"Rak {s.get('target_rack_name')}"
            elif s.get("opname_type") == "BY_CATEGORY":
                cakupan_str = f"Kategori {s.get('target_category_name')}"
            else:
                cakupan_str = "Full Store"

            st_time = s.get("start_time", "-")
            if st_time and "T" in str(st_time):
                try:
                    dt = datetime.fromisoformat(str(st_time).replace("Z", ""))
                    st_time = dt.strftime("%d-%m-%Y %H:%M")
                except Exception:
                    st_time = str(st_time)[:16]

            end_time = s.get("end_time", "-")
            if end_time and "T" in str(end_time):
                try:
                    dt = datetime.fromisoformat(str(end_time).replace("Z", ""))
                    end_time = dt.strftime("%d-%m-%Y %H:%M")
                except Exception:
                    end_time = str(end_time)[:16]
            else:
                end_time = "-"

            if st == "FINALIZED":
                stat_badge = "Selesai (Adjusted)"
            elif st == "DRAFT_RECONCILED":
                stat_badge = "Draft Rekonsiliasi"
            elif st == "IN_PROGRESS":
                if s.get("warehouse_count_status") != "COMPLETED":
                    stat_badge = "Proses (Gudang)"
                elif s.get("display_count_status") != "COMPLETED":
                    stat_badge = "Proses (Display)"
                else:
                    stat_badge = "Siap Rekonsiliasi"
            else:
                stat_badge = st

            self.tree.insert("", "end", iid=str(s["id"]), values=(
                idx,
                op_no,
                s.get("store_name", "-"),
                cakupan_str,
                items_str,
                diff_q_str,
                format_rupiah(diff_amt),
                stat_badge,
                st_time,
                end_time,
                creator,
                devices,
                counters,
                finalizer
            ), tags=(get_zebra_tag(idx - 1),))

        self.kpi_total_sessions.configure(text=f"{total_sessions} Sesi")
        self.kpi_finalized_sessions.configure(text=f"{finalized_cnt} Sesi")
        self.kpi_total_items.configure(text=f"{total_items_audited} Item")
        self.kpi_net_variance.configure(text=format_rupiah(total_net_var))
        sync_tree_empty_state(self.tree, title='Belum ada data KKSO', subtitle='Pilih sesi stok opname atau muat ulang data KKSO.', action_text='Muat Ulang', on_action=self.load_data)

    def _get_selected_session(self):
        sel = self.tree.selection()
        if not sel:
            messagebox.showwarning("Pilih Sesi", "Silakan pilih salah satu sesi Stock Opname pada tabel terlebih dahulu.", parent=self)
            return None
        s_id = int(sel[0])
        return next((s for s in self.sessions if s["id"] == s_id), None)

    def _print_selected_session(self):
        session = self._get_selected_session()
        if not session:
            return

        def _task():
            return api_client.get_stock_opname_reconciliation(session["id"])

        def _on_done(res):
            if not self.winfo_exists():
                return
            is_final = (session.get("status") == "FINALIZED")
            doc_text = generate_berita_acara_text(res, is_final=is_final)
            dlg = KKSODocumentPreviewDialog(self, doc_text=doc_text, opname_no=session.get("opname_no", "KKSO"))
            center_window(dlg, 1080, 740, self.winfo_toplevel())

        def _on_err(err):
            if not self.winfo_exists():
                return
            messagebox.showerror("Gagal Memuat Detail", str(err), parent=self)

        run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)

    def _open_selected_recon(self):
        session = self._get_selected_session()
        if not session:
            return
        dlg = KKSOReconciliationDialog(self, session_data=session, on_finalized=self.load_sessions)
        center_window(dlg, 1180, 750, self.winfo_toplevel())

    def _open_selected_revisions(self):
        session = self._get_selected_session()
        if not session:
            return
        dlg = KKSORevisionHistoryDialog(self, session_id=session["id"], opname_no=session.get("opname_no", "KKSO"))
        center_window(dlg, 880, 580, self.winfo_toplevel())
