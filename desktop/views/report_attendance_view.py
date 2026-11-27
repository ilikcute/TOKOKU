"""
⚡ LAPORAN REKAPITULASI ABSENSI & KEHADIRAN KARYAWAN
=============================================================================
Menyediakan modul laporan audit kehadiran karyawan toko/cabang:
- Filter multi-dimensi: Rentang Tanggal, Toko/Cabang, Bagian/Jabatan, Status, & Pencarian NIK/Nama
- Kartu Metrik KPI Eksekutif: Total Log, Karyawan Masuk, Total Akumulasi Jam Kerja, Rata-rata Durasi
- Tabel data terpaginasi (Treeview zebra striping) dengan NIK numerik resmi
- Ekspor Laporan ke format Excel (.xlsx) & CSV (.csv)
- Cetak Lembar Rekapitulasi Kehadiran A4 Siap Cetak (HTML Print Preview)
=============================================================================
"""

import html as _html
import io
import os
import tempfile
import webbrowser
import datetime
from typing import Dict, Any, List, Optional
import tkinter as tk
from tkinter import ttk, messagebox, filedialog
import customtkinter as ctk

from desktop.styles import (
    BG_MAIN, BG_SURFACE, BG_SURFACE_CARD, BG_MODAL_HEADER, BG_SIDEBAR_HOVER,
    BG_DARK_TEAL, BG_DARK_BLUE, BG_DARK_RED, BG_ROW_ODD, BG_ROW_EVEN,
    TEXT_PRIMARY, TEXT_SECONDARY, TEXT_MUTED, TEXT_ON_DARK,
    BORDER_DEFAULT, BORDER_FOCUS,
    COLOR_BLUE, COLOR_GREEN, COLOR_PRIMARY, COLOR_CYAN, COLOR_SUCCESS, COLOR_DANGER, COLOR_WARNING, COLOR_YELLOW,
    FONT_NAME, FONT_SUB_SECTION, FONT_LABEL, FONT_BODY, FONT_MICRO,
    scale_dpi, setup_treeview_zebra_striping, get_zebra_tag, attach_focus_lifecycle
)
from desktop.spacing import (
    SP_0, SP_2, SP_4, SP_6, SP_8, SP_10, SP_12, SP_16
)
from desktop.design_system import (
    build_page_container, build_toolbar, build_card, build_tree_card,
    ds_filter_label, ds_filter_combobox, ds_search_entry, ds_filter_button
)
from desktop.api_client import api_client, run_in_background, ForbiddenError
from desktop.config import client_config
from desktop.locale_id import get_today_wib, get_now_wib, format_date_id, format_tanggal_pendek, parse_date_input
from desktop.logger import get_logger
from desktop.export_helper import export_records_to_csv, export_treeview_to_excel
from desktop.views.button_helper import (
    create_btn_secondary, create_btn_primary, create_btn_success, create_btn_outline, create_btn_datepicker
)
from desktop.views.pagination_helper import TablePaginator
from desktop.views.datepicker_modal import DatePickerModal
from desktop.views.modal_helper import setup_modal_window, StandardModal

logger = get_logger("tokoku.gui.report_attendance")

try:
    import openpyxl
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
    from openpyxl.utils import get_column_letter
    HAS_OPENPYXL = True
except ImportError:
    openpyxl = None
    HAS_OPENPYXL = False


class AttendanceDetailModal(StandardModal):
    """Dialog Modal Detail Log Absensi Karyawan."""
    def __init__(self, parent, att_data: Dict[str, Any]):
        self.att_data = att_data
        emp_name = att_data.get("user_name", "-")
        super().__init__(parent, title=f"Rincian Kehadiran: {emp_name}", width=560, height=480)

    def _build_body(self):
        container = self.body_frame
        card = ctk.CTkFrame(container, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        card.pack(fill="both", expand=True, padx=SP_16, pady=SP_12)

        grid = tk.Frame(card, bg=BG_SURFACE_CARD, padx=SP_16, pady=SP_16)
        grid.pack(fill="both", expand=True)
        grid.columnconfigure(1, weight=1)

        fields = [
            ("Tanggal Kehadiran", self.att_data.get("attendance_date", "-")),
            ("NIK Karyawan", str(self.att_data.get("nik") or self.att_data.get("display_nik") or "-")),
            ("Nama Lengkap", self.att_data.get("user_name", "-")),
            ("Username Akun", self.att_data.get("username", "-")),
            ("Bagian / Jabatan", self.att_data.get("user_role", "-")),
            ("Toko / Cabang", self.att_data.get("store_name", "-")),
            ("Jam Masuk (Check-In)", self.att_data.get("check_in_time") or "-"),
            ("Jam Pulang (Check-Out)", self.att_data.get("check_out_time") or "-"),
            ("Durasi Kerja", self.att_data.get("work_duration_display", "-")),
            ("Status", self.att_data.get("status", "-")),
            ("Catatan", self.att_data.get("notes") or "-"),
        ]

        for row_idx, (label, val) in enumerate(fields):
            tk.Label(grid, text=f"{label}:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, anchor="w").grid(row=row_idx, column=0, sticky="w", pady=4)
            fg_val = COLOR_CYAN if "NIK" in label or "Durasi" in label else (COLOR_GREEN if "Status" in label else TEXT_PRIMARY)
            tk.Label(grid, text=str(val), font=(FONT_NAME, 9, "bold" if "NIK" in label else "normal"), fg=fg_val, bg=BG_SURFACE_CARD, anchor="w").grid(row=row_idx, column=1, sticky="w", padx=SP_8, pady=4)

    def _build_footer(self):
        btn = create_btn_secondary(self.footer_frame, text="Tutup", command=self.destroy)
        btn.pack(side="right", padx=SP_8)


class ReportAttendanceView(tk.Frame):
    """Halaman Laporan Rekapitulasi Absensi & Kehadiran Karyawan Retail."""

    def __init__(self, parent, main_app=None):
        super().__init__(parent, bg=BG_MAIN)
        self.main_app = main_app

        self.current_page = 1
        self.page_size = 30
        self.total_records = 0
        self.all_records_cache: List[Dict[str, Any]] = []

        self.stores_data: List[Dict[str, Any]] = []
        self.roles_data: List[Dict[str, Any]] = []

        self._build_ui()
        self._init_data()

    def _build_ui(self):
        container = tk.Frame(self, bg=BG_MAIN, padx=SP_16, pady=SP_12)
        container.pack(fill="both", expand=True)

        # 1. KPI Metric Summary Cards
        kpi_frame = tk.Frame(container, bg=BG_MAIN)
        kpi_frame.pack(fill="x", pady=(0, SP_10))
        for col in range(4):
            kpi_frame.columnconfigure(col, weight=1)

        self.kpi_labels = {}
        kpi_defs = [
            ("total_logs", "TOTAL LOG ABSENSI", "0 Catatan", COLOR_CYAN),
            ("unique_emps", "KARYAWAN TERCATAT", "0 Orang", COLOR_GREEN),
            ("total_hours", "TOTAL JAM KERJA", "0 Jam", COLOR_YELLOW),
            ("avg_duration", "RATA-RATA DURASI", "0 Jam/Hari", COLOR_BLUE)
        ]

        for col_idx, (key, title, def_val, text_color) in enumerate(kpi_defs):
            c = ctk.CTkFrame(kpi_frame, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
            c.grid(row=0, column=col_idx, sticky="ew", padx=(SP_4 if col_idx > 0 else 0, SP_4 if col_idx < 3 else 0))

            inner = tk.Frame(c, bg=BG_SURFACE_CARD, padx=SP_12, pady=SP_10)
            inner.pack(fill="both", expand=True)

            tk.Label(inner, text=title, font=(FONT_NAME, 8, "bold"), fg=TEXT_MUTED, bg=BG_SURFACE_CARD).pack(anchor="w")
            lbl_v = tk.Label(inner, text=def_val, font=(FONT_NAME, 14, "bold"), fg=text_color, bg=BG_SURFACE_CARD)
            lbl_v.pack(anchor="w", pady=(SP_2, 0))
            self.kpi_labels[key] = lbl_v

        # 2. Main Card Container
        main_card = ctk.CTkFrame(container, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        main_card.pack(fill="both", expand=True)

        # 3. Toolbar & Filters (2 Baris Rapi)
        tb_box = tk.Frame(main_card, bg=BG_SURFACE_CARD, padx=SP_16, pady=SP_10)
        tb_box.pack(fill="x")

        # Row 1: Judul Halaman & Tombol Aksi Ekspor/Cetak
        r1 = tk.Frame(tb_box, bg=BG_SURFACE_CARD)
        r1.pack(fill="x", pady=(0, SP_8))

        lbl_title = tk.Label(
            r1, text="LAPORAN REKAPITULASI ABSENSI & KEHADIRAN KARYAWAN",
            font=(FONT_NAME, 11, "bold"), fg=COLOR_CYAN, bg=BG_SURFACE_CARD
        )
        lbl_title.pack(side="left")

        btn_refresh = create_btn_secondary(r1, text="Segarkan", command=self.load_data, size="sm")
        btn_refresh.pack(side="right")

        btn_print = create_btn_primary(r1, text="Cetak Rekap A4", command=self._print_html_report, size="sm")
        btn_print.pack(side="right", padx=(0, SP_6))

        btn_excel = create_btn_success(r1, text="Export Excel", command=self._export_excel, size="sm")
        btn_excel.pack(side="right", padx=(0, SP_6))

        btn_csv = create_btn_outline(r1, text="CSV", command=self._export_csv, size="sm")
        btn_csv.pack(side="right", padx=(0, SP_6))

        # Row 2: Filter Controls
        r2 = tk.Frame(tb_box, bg=BG_SURFACE_CARD)
        r2.pack(fill="x")

        # Periode Tanggal
        tk.Label(r2, text="Periode:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left", padx=(0, SP_4))

        today = get_today_wib()
        start_def = (today - datetime.timedelta(days=30)).strftime("%d/%m/%Y")
        end_def = today.strftime("%d/%m/%Y")

        self.ent_start_date = ds_search_entry(r2, placeholder="", width=12, font=(FONT_NAME, 10))
        self.ent_start_date.insert(0, start_def)
        self.ent_start_date.pack(side="left", padx=(0, SP_2))

        btn_cal1 = create_btn_datepicker(r2, target_entry=self.ent_start_date)
        btn_cal1.pack(side="left", padx=(0, SP_6))

        tk.Label(r2, text="s.d", font=(FONT_NAME, 9), fg=TEXT_MUTED, bg=BG_SURFACE_CARD).pack(side="left", padx=(0, SP_6))

        self.ent_end_date = ds_search_entry(r2, placeholder="", width=12, font=(FONT_NAME, 10))
        self.ent_end_date.insert(0, end_def)
        self.ent_end_date.pack(side="left", padx=(0, SP_2))

        btn_cal2 = create_btn_datepicker(r2, target_entry=self.ent_end_date)
        btn_cal2.pack(side="left", padx=(0, SP_12))

        # Filter Toko
        tk.Label(r2, text="Toko:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left", padx=(0, SP_4))
        self.cmb_store = ds_filter_combobox(r2, values=["Semua Toko"], width=15)
        self.cmb_store.set("Semua Toko")
        self.cmb_store.pack(side="left", padx=(0, SP_10))

        # Filter Jabatan/Role
        tk.Label(r2, text="Bagian:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left", padx=(0, SP_4))
        self.cmb_role = ds_filter_combobox(r2, values=["Semua Bagian"], width=15)
        self.cmb_role.set("Semua Bagian")
        self.cmb_role.pack(side="left", padx=(0, SP_10))

        # Filter Status
        tk.Label(r2, text="Status:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left", padx=(0, SP_4))
        self.cmb_status = ds_filter_combobox(
            r2,
            values=[
                "Semua Status",
                "PRESENT (Tepat Waktu)",
                "LATE (Terlambat)",
                "OVERTIME (Lembur)",
                "HALF_DAY (Setengah Hari)",
                "LEAVE (Cuti)",
                "PERMIT (Izin)",
                "SICK (Sakit)",
                "ABSENT (Alfa)",
            ],
            width=19
        )
        self.cmb_status.set("Semua Status")
        self.cmb_status.pack(side="left", padx=(0, SP_10))

        # Search Box
        self.ent_search = ds_search_entry(r2, placeholder_text="Cari Nama / NIK / ID...", width=160, command=self._on_search)
        self.ent_search.pack(side="left", padx=(0, SP_8))

        btn_apply = ds_filter_button(r2, text="Terapkan", command=self._on_search)
        btn_apply.pack(side="left")

        # 4. Data Table (Treeview)
        table_frame = tk.Frame(main_card, bg=BG_SURFACE_CARD, padx=SP_16, pady=SP_4)
        table_frame.pack(fill="both", expand=True)

        columns = (
            ("no", "No", 45, "center"),
            ("date", "Tanggal", 90, "center"),
            ("nik", "NIK Karyawan", 110, "center"),
            ("name", "Nama Karyawan", 190, "w"),
            ("role", "Bagian / Role", 110, "center"),
            ("store", "Toko / Cabang", 120, "w"),
            ("in_time", "Jam Masuk", 85, "center"),
            ("out_time", "Jam Pulang", 85, "center"),
            ("duration", "Durasi Kerja", 115, "center"),
            ("status", "Status", 95, "center"),
            ("notes", "Catatan", 140, "w")
        )

        col_ids = [c[0] for c in columns]
        self.tree = ttk.Treeview(table_frame, columns=col_ids, show="headings", selectmode="browse")

        for col_id, col_text, col_w, col_anchor in columns:
            self.tree.heading(col_id, text=col_text, anchor=col_anchor)
            self.tree.column(col_id, width=scale_dpi(col_w), minwidth=scale_dpi(col_w // 2), anchor=col_anchor)

        sb_y = ttk.Scrollbar(table_frame, orient="vertical", command=self.tree.yview)
        sb_x = ttk.Scrollbar(table_frame, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=sb_y.set, xscrollcommand=sb_x.set)

        self.tree.grid(row=0, column=0, sticky="nsew")
        sb_y.grid(row=0, column=1, sticky="ns")
        sb_x.grid(row=1, column=0, sticky="ew")

        table_frame.columnconfigure(0, weight=1)
        table_frame.rowconfigure(0, weight=1)

        setup_treeview_zebra_striping(self.tree)
        self.tree.tag_configure("tag_in_progress", foreground=COLOR_WARNING)
        self.tree.tag_configure("tag_completed", foreground=COLOR_SUCCESS)

        self.tree.bind("<Double-1>", self._on_row_double_click)

        # 5. Pagination Bar
        self.paginator = TablePaginator(
            main_card, on_page_changed_callback=lambda: self.load_data(reset_page=False),
            page_size=30, bg=BG_SURFACE_CARD, fg=TEXT_PRIMARY
        )
        self.paginator.pack(fill="x", padx=SP_16, pady=SP_8)

    def _init_data(self):
        """Memuat daftar referensi toko dan role di background."""
        def fetch_master():
            stores = []
            roles = []
            try:
                res_s = api_client.get_stores()
                if isinstance(res_s, list):
                    stores = res_s
            except Exception as e:
                logger.warning(f"Gagal memuat daftar toko: {e}")

            try:
                res_r = api_client.get_roles()
                if isinstance(res_r, list):
                    roles = res_r
            except ForbiddenError:
                try:
                    opts = api_client.get_attendance_staff_options() or {}
                    if isinstance(opts, dict):
                        roles = opts.get("roles", []) or []
                        if not stores:
                            stores = opts.get("stores", []) or []
                except Exception as e2:
                    logger.warning(f"Gagal memuat lookup role HRIS: {e2}")
            except Exception as e:
                logger.warning(f"Gagal memuat daftar role: {e}")

            return stores, roles

        def on_master_done(result, exc):
            if not self.winfo_exists():
                return
            if exc:
                logger.error(f"Error memuat master data laporan absensi: {exc}")
                return
            stores, roles = result
            self.stores_data = stores
            self.roles_data = roles

            store_vals = ["Semua Toko"] + [f"{s.get('id')} - {s.get('name')}" for s in stores]
            self.cmb_store.configure(values=store_vals)

            role_vals = ["Semua Bagian"] + [r.get("name") for r in roles if r.get("name")]
            self.cmb_role.configure(values=role_vals)

            self.load_data()

        run_in_background(fetch_master, on_complete=on_master_done, root=self)

    def _parse_date_input(self, val: str) -> Optional[str]:
        try:
            d = parse_date_input(val)
            return d.strftime("%Y-%m-%d") if d else None
        except ValueError:
            return None

    def _get_filter_params(self, for_export: bool = False) -> Dict[str, Any]:
        params = {}
        s_date = self._parse_date_input(self.ent_start_date.get())
        if s_date:
            params["start_date"] = s_date

        e_date = self._parse_date_input(self.ent_end_date.get())
        if e_date:
            params["end_date"] = e_date

        store_val = self.cmb_store.get()
        if store_val and store_val != "Semua Toko":
            try:
                params["store_id"] = int(store_val.split(" - ")[0])
            except ValueError:
                pass

        role_val = self.cmb_role.get()
        if role_val and role_val != "Semua Bagian":
            matched_role = next((r for r in self.roles_data if r.get("name") == role_val), None)
            if matched_role:
                params["role_id"] = matched_role.get("id")

        status_val = self.cmb_status.get()
        if status_val and status_val != "Semua Status":
            params["status"] = status_val

        search_kw = self.ent_search.get().strip()
        if search_kw:
            params["search"] = search_kw

        if for_export:
            params["page"] = 1
            params["limit"] = 5000
        else:
            params["page"] = getattr(self.paginator, "current_page", self.current_page)
            params["limit"] = getattr(self.paginator, "page_size", self.page_size)

        return params

    def _on_search(self):
        self.load_data(reset_page=True)

    def load_data(self, reset_page: bool = True):
        """Memuat data laporan absensi dari backend sesuai filter."""
        if reset_page and hasattr(self, "paginator"):
            self.paginator.current_page = 1
        params = self._get_filter_params(for_export=False)

        def fetch():
            return api_client.get_attendance_history(**params)

        def on_done(result, exc):
            if not self.winfo_exists():
                return
            if exc:
                messagebox.showerror("Error", f"Gagal memuat laporan absensi:\n{exc}", parent=self)
                return

            records = []
            total = 0
            summary = None
            if isinstance(result, dict):
                records = result.get("items", [])
                total = result.get("total_count", 0)
                summary = result.get("summary")
            elif isinstance(result, list):
                records = result
                total = len(records)

            self.total_records = total
            self.all_records_cache = records
            self._render_table(records)
            self._update_kpi(records, total, summary=summary)
            self.paginator.update_pagination(total)

        run_in_background(fetch, on_complete=on_done, root=self)

    def _render_table(self, records: List[Dict[str, Any]]):
        for item in self.tree.get_children():
            self.tree.delete(item)

        page_num = getattr(self.paginator, "current_page", self.current_page)
        p_size = getattr(self.paginator, "page_size", self.page_size)
        start_no = (page_num - 1) * p_size + 1

        for idx, r in enumerate(records):
            no = start_no + idx
            att_date = r.get("attendance_date") or "-"
            nik = str(r.get("nik") or r.get("display_nik") or "-")
            name = r.get("user_name") or "-"
            role = r.get("user_role") or "-"
            store = r.get("store_name") or "-"

            in_raw = r.get("check_in_time") or ""
            in_str = in_raw.split("T")[1][:8] if "T" in in_raw else (in_raw[11:19] if len(in_raw) >= 19 else "-")

            out_raw = r.get("check_out_time") or ""
            out_str = out_raw.split("T")[1][:8] if "T" in out_raw else (out_raw[11:19] if len(out_raw) >= 19 else "-")

            duration = r.get("work_duration_display") or "-"
            status_val = r.get("status") or "-"
            notes = r.get("notes") or "-"

            zebra = get_zebra_tag(idx)
            tag_status = "tag_completed" if out_str != "-" else "tag_in_progress"

            self.tree.insert(
                "", "end", iid=str(r.get("id")),
                values=(no, att_date, nik, name, role, store, in_str, out_str, duration, status_val, notes),
                tags=(zebra, tag_status)
            )

    def _update_kpi(self, records: List[Dict[str, Any]], total: int, summary: Optional[Dict[str, Any]] = None):
        self.kpi_labels["total_logs"].configure(text=f"{total:,} Catatan")

        if isinstance(summary, dict):
            uniq_cnt = int(summary.get("unique_users", 0))
            total_mins = int(summary.get("total_work_minutes", 0))
            avg_m = int(summary.get("avg_work_minutes", 0))
        else:
            uniq_cnt = len({r.get("user_id") for r in records if r.get("user_id")})
            total_mins = sum(r.get("work_duration_minutes", 0) for r in records)
            avg_m = (total_mins // len(records)) if records else 0

        self.kpi_labels["unique_emps"].configure(text=f"{uniq_cnt:,} Orang")
        self.kpi_labels["total_hours"].configure(text=f"{total_mins // 60}j {total_mins % 60}m")
        if total > 0:
            self.kpi_labels["avg_duration"].configure(text=f"{avg_m // 60}j {avg_m % 60}m/Log")
        else:
            self.kpi_labels["avg_duration"].configure(text="0 Jam")

    def _on_row_double_click(self, event=None):
        sel = self.tree.selection()
        if not sel:
            return
        att_id = int(sel[0])
        matched = next((r for r in self.all_records_cache if r.get("id") == att_id), None)
        if matched:
            AttendanceDetailModal(self, matched)

    def _export_excel(self):
        """Mengekspor seluruh data laporan absensi ke format file Excel (.xlsx)."""
        params = self._get_filter_params(for_export=True)

        def fetch():
            return api_client.get_attendance_history(**params)

        def on_done(res, exc):
            if exc:
                messagebox.showerror("Export Gagal", f"Tidak dapat mengambil data untuk ekspor:\n{exc}", parent=self)
                return

            records = res.get("items", []) if isinstance(res, dict) else res
            if not records:
                messagebox.showwarning("Peringatan", "Tidak ada data absensi untuk diekspor pada filter ini.", parent=self)
                return

            now_str = get_now_wib().strftime("%Y%m%d_%H%M%S")
            filepath = filedialog.asksaveasfilename(
                title="Simpan Laporan Absensi Excel",
                defaultextension=".xlsx",
                initialfile=f"Laporan_Absensi_Karyawan_{now_str}.xlsx",
                filetypes=[("Excel Files", "*.xlsx")]
            )
            if not filepath:
                return

            try:
                if HAS_OPENPYXL:
                    wb = openpyxl.Workbook()
                    ws = wb.active
                    ws.title = "Rekap Absensi"

                    # Header Title
                    ws.merge_cells("A1:K1")
                    ws["A1"] = "LAPORAN REKAPITULASI ABSENSI & KEHADIRAN KARYAWAN"
                    ws["A1"].font = Font(name="Calibri", size=14, bold=True, color="004D40")
                    ws["A1"].alignment = Alignment(horizontal="center", vertical="center")

                    ws.merge_cells("A2:K2")
                    ws["A2"] = f"Dicetak pada: {get_now_wib().strftime('%d/%m/%Y %H:%M:%S')} WIB | Periode: {self.ent_start_date.get()} s.d {self.ent_end_date.get()}"
                    ws["A2"].font = Font(name="Calibri", size=10, italic=True)
                    ws["A2"].alignment = Alignment(horizontal="center", vertical="center")

                    headers = ["No", "Tanggal", "NIK Karyawan", "Nama Karyawan", "Bagian / Role", "Toko / Cabang", "Jam Masuk", "Jam Pulang", "Durasi Kerja", "Status", "Catatan"]
                    ws.append([])  # Baris 3 kosong
                    ws.append(headers)  # Baris 4 header

                    fill_header = PatternFill(start_color="004D40", end_color="004D40", fill_type="solid")
                    font_header = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
                    border_thin = Border(
                        left=Side(style='thin', color='CCCCCC'),
                        right=Side(style='thin', color='CCCCCC'),
                        top=Side(style='thin', color='CCCCCC'),
                        bottom=Side(style='thin', color='CCCCCC')
                    )

                    for col_num in range(1, len(headers) + 1):
                        cell = ws.cell(row=4, column=col_num)
                        cell.fill = fill_header
                        cell.font = font_header
                        cell.alignment = Alignment(horizontal="center", vertical="center")

                    for i, r in enumerate(records):
                        in_raw = r.get("check_in_time") or ""
                        in_s = in_raw.split("T")[1][:8] if "T" in in_raw else (in_raw[11:19] if len(in_raw) >= 19 else "-")
                        out_raw = r.get("check_out_time") or ""
                        out_s = out_raw.split("T")[1][:8] if "T" in out_raw else (out_raw[11:19] if len(out_raw) >= 19 else "-")

                        row_data = [
                            i + 1,
                            r.get("attendance_date", "-"),
                            str(r.get("nik") or r.get("display_nik") or "-"),
                            r.get("user_name", "-"),
                            r.get("user_role", "-"),
                            r.get("store_name", "-"),
                            in_s,
                            out_s,
                            r.get("work_duration_display", "-"),
                            r.get("status", "-"),
                            r.get("notes") or "-"
                        ]
                        ws.append(row_data)

                        curr_row = 5 + i
                        for col_num in range(1, len(headers) + 1):
                            c = ws.cell(row=curr_row, column=col_num)
                            c.border = border_thin
                            if col_num in (1, 2, 7, 8, 9, 10):
                                c.alignment = Alignment(horizontal="center", vertical="center")
                            elif col_num == 3:
                                c.alignment = Alignment(horizontal="center", vertical="center")

                    for col in ws.columns:
                        max_len = max(len(str(cell.value or '')) for cell in col)
                        col_letter = get_column_letter(col[0].column)
                        ws.column_dimensions[col_letter].width = max(max_len + 4, 12)

                    wb.save(filepath)
                else:
                    export_treeview_to_excel(self.tree, filepath)

                messagebox.showinfo("Berhasil", f"Data absensi berhasil diekspor ke:\n{filepath}", parent=self)
            except Exception as e:
                messagebox.showerror("Error Ekspor", f"Gagal menyimpan file Excel:\n{e}", parent=self)

        run_in_background(fetch, on_complete=on_done, root=self)

    def _export_csv(self):
        """Mengekspor data laporan absensi ke file CSV."""
        params = self._get_filter_params(for_export=True)

        def fetch():
            return api_client.get_attendance_history(**params)

        def on_done(res, exc):
            if not self.winfo_exists():
                return
            if exc:
                messagebox.showerror("Export Gagal", f"Gagal mengambil data:\n{exc}", parent=self)
                return

            records = res.get("items", []) if isinstance(res, dict) else res
            if not records:
                messagebox.showwarning("Peringatan", "Tidak ada data absensi untuk diekspor.", parent=self)
                return

            now_str = get_now_wib().strftime("%Y%m%d_%H%M%S")
            filepath = filedialog.asksaveasfilename(
                title="Simpan Laporan Absensi CSV",
                defaultextension=".csv",
                initialfile=f"Laporan_Absensi_Karyawan_{now_str}.csv",
                filetypes=[("CSV Files", "*.csv")]
            )
            if not filepath:
                return

            fieldnames = ["No", "Tanggal", "NIK", "Nama_Karyawan", "Bagian", "Toko", "Jam_Masuk", "Jam_Pulang", "Durasi_Kerja", "Status", "Catatan"]
            rows = []
            for i, r in enumerate(records):
                in_raw = r.get("check_in_time") or ""
                in_s = in_raw.split("T")[1][:8] if "T" in in_raw else (in_raw[11:19] if len(in_raw) >= 19 else "-")
                out_raw = r.get("check_out_time") or ""
                out_s = out_raw.split("T")[1][:8] if "T" in out_raw else (out_raw[11:19] if len(out_raw) >= 19 else "-")

                rows.append({
                    "No": i + 1,
                    "Tanggal": r.get("attendance_date", "-"),
                    "NIK": str(r.get("nik") or r.get("display_nik") or "-"),
                    "Nama_Karyawan": r.get("user_name", "-"),
                    "Bagian": r.get("user_role", "-"),
                    "Toko": r.get("store_name", "-"),
                    "Jam_Masuk": in_s,
                    "Jam_Pulang": out_s,
                    "Durasi_Kerja": r.get("work_duration_display", "-"),
                    "Status": r.get("status", "-"),
                    "Catatan": r.get("notes") or "-"
                })

            export_records_to_csv(filepath, fieldnames, rows)
            messagebox.showinfo("Berhasil", f"Data berhasil diekspor ke CSV:\n{filepath}", parent=self)

        run_in_background(fetch, on_complete=on_done, root=self)

    def _print_html_report(self):
        """Membuat pratinjau lembar rekapitulasi kehadiran A4 format cetak HTML."""
        params = self._get_filter_params(for_export=True)

        def fetch():
            return api_client.get_attendance_history(**params)

        def on_done(res, exc):
            if not self.winfo_exists():
                return
            if exc:
                messagebox.showerror("Error", f"Gagal mengambil data untuk cetak:\n{exc}", parent=self)
                return

            records = res.get("items", []) if isinstance(res, dict) else res
            if not records:
                messagebox.showwarning("Peringatan", "Tidak ada data untuk dicetak.", parent=self)
                return

            store_str = _html.escape(str(self.cmb_store.get()))
            role_str = _html.escape(str(self.cmb_role.get()))
            start_str = _html.escape(str(self.ent_start_date.get()))
            end_str = _html.escape(str(self.ent_end_date.get()))
            print_time = get_now_wib().strftime("%d/%m/%Y %H:%M:%S WIB")

            rows_html = ""
            for i, r in enumerate(records):
                in_raw = r.get("check_in_time") or ""
                in_s = in_raw.split("T")[1][:8] if "T" in in_raw else (in_raw[11:19] if len(in_raw) >= 19 else "-")
                out_raw = r.get("check_out_time") or ""
                out_s = out_raw.split("T")[1][:8] if "T" in out_raw else (out_raw[11:19] if len(out_raw) >= 19 else "-")

                rows_html += f"""
                <tr>
                    <td class="center">{i + 1}</td>
                    <td class="center">{_html.escape(str(r.get('attendance_date', '-')))}</td>
                    <td class="center font-bold">{_html.escape(str(r.get('nik') or r.get('display_nik') or '-'))}</td>
                    <td>{_html.escape(str(r.get('user_name', '-')))}</td>
                    <td class="center">{_html.escape(str(r.get('user_role', '-')))}</td>
                    <td>{_html.escape(str(r.get('store_name', '-')))}</td>
                    <td class="center">{_html.escape(in_s)}</td>
                    <td class="center">{_html.escape(out_s)}</td>
                    <td class="center font-bold">{_html.escape(str(r.get('work_duration_display', '-')))}</td>
                    <td class="center">{_html.escape(str(r.get('status', '-')))}</td>
                </tr>
                """

            html_doc = f"""<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8">
<title>Laporan Rekapitulasi Absensi Karyawan - TOKOKU POS</title>
<style>
@page {{ size: A4 landscape; margin: 12mm; }}
body {{ font-family: Arial, Helvetica, sans-serif; font-size: 11px; color: #1e293b; margin: 0; padding: 0; }}
.no-print {{ background: #0f172a; color: white; padding: 10px 16px; display: flex; justify-content: space-between; align-items: center; margin-bottom: 12px; }}
.no-print button {{ background: #0f766e; color: white; border: none; padding: 6px 14px; font-weight: bold; border-radius: 4px; cursor: pointer; }}
.header {{ text-align: center; border-bottom: 2px solid #0f766e; padding-bottom: 8px; margin-bottom: 12px; }}
.header h2 {{ margin: 0; font-size: 16px; color: #0f766e; }}
.header p {{ margin: 3px 0 0 0; font-size: 10px; color: #64748b; }}
.meta-table {{ width: 100%; margin-bottom: 12px; font-size: 11px; }}
.meta-table td {{ padding: 2px 4px; }}
table.data-table {{ width: 100%; border-collapse: collapse; margin-top: 6px; font-size: 10px; }}
table.data-table th, table.data-table td {{ border: 1px solid #cbd5e1; padding: 5px 6px; }}
table.data-table th {{ background: #f1f5f9; color: #0f172a; font-weight: bold; text-align: center; }}
table.data-table tr:nth-child(even) {{ background: #f8fafc; }}
.center {{ text-align: center; }}
.font-bold {{ font-weight: bold; }}
.footer-sign {{ margin-top: 30px; display: flex; justify-content: space-between; page-break-inside: avoid; }}
.sign-box {{ width: 200px; text-align: center; font-size: 11px; }}
.sign-line {{ margin-top: 55px; border-top: 1px solid #334155; font-weight: bold; padding-top: 4px; }}
@media print {{ .no-print {{ display: none; }} }}
</style>
</head>
<body>
<div class="no-print">
    <div><b>TOKOKU POS RETAIL</b> &mdash; Pratinjau Dokumen Rekapitulasi Kehadiran</div>
    <button onclick="window.print()">🖨️ Cetak Dokumen</button>
</div>
<div class="header">
    <h2>LAPORAN REKAPITULASI KEHADIRAN & ABSENSI KARYAWAN</h2>
    <p>Periode: <b>{start_str} s.d {end_str}</b> &bull; Dicetak pada: {print_time}</p>
</div>
<table class="meta-table">
    <tr>
        <td style="width: 15%;"><b>Filter Cabang/Toko:</b></td>
        <td style="width: 35%;">{store_str}</td>
        <td style="width: 15%;"><b>Filter Jabatan:</b></td>
        <td style="width: 35%;">{role_str}</td>
    </tr>
    <tr>
        <td><b>Total Catatan:</b></td>
        <td>{len(records):,} Log Kehadiran</td>
        <td><b>Status Cetak:</b></td>
        <td>Dokumen Sah Sistem POS</td>
    </tr>
</table>
<table class="data-table">
    <thead>
        <tr>
            <th style="width: 30px;">No</th>
            <th style="width: 75px;">Tanggal</th>
            <th style="width: 90px;">NIK</th>
            <th>Nama Karyawan</th>
            <th style="width: 90px;">Bagian</th>
            <th>Toko / Cabang</th>
            <th style="width: 65px;">Masuk</th>
            <th style="width: 65px;">Pulang</th>
            <th style="width: 95px;">Durasi Kerja</th>
            <th style="width: 75px;">Status</th>
        </tr>
    </thead>
    <tbody>
        {rows_html}
    </tbody>
</table>
<div class="footer-sign">
    <div class="sign-box">
        Dibuat Oleh,<br/><br/>
        <div class="sign-line">Staff HRD / Admin</div>
    </div>
    <div class="sign-box">
        Diperiksa Oleh,<br/><br/>
        <div class="sign-line">Supervisor Operasional</div>
    </div>
    <div class="sign-box">
        Disetujui Oleh,<br/><br/>
        <div class="sign-line">Store Manager</div>
    </div>
</div>
</body>
</html>"""

            try:
                with tempfile.NamedTemporaryFile("w", delete=False, suffix=".html", encoding="utf-8") as f:
                    f.write(html_doc)
                    tmp_name = f.name
                webbrowser.open(f"file://{os.path.abspath(tmp_name)}")
            except Exception as e:
                messagebox.showerror("Error", f"Gagal membuka pratinjau cetak:\n{e}", parent=self)

        run_in_background(fetch, on_complete=on_done, root=self)
