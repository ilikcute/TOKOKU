"""
Laporan Pembatalan Item & Keranjang POS (Transaksi Cancel) — Read-Only.
Filter berdasarkan Tanggal, Alasan, dan Kasir + Ekspor Excel.
Memakai build_report_scaffold, TablePaginator, create_scrolled_treeview,
run_in_background dengan channel, dan export_helper.py agar seragam.
"""

from datetime import datetime, timedelta
import tkinter as tk
from tkinter import filedialog, messagebox

from desktop.api_client import api_client, run_in_background
from desktop.config import client_config
from desktop.design_system import (
    build_report_scaffold,
    create_combobox_input,
    create_date_range_input,
    ds_search_entry,
    make_toolbar_button,
    pack_filter_control,
)
from desktop.export_helper import (
    format_export_error,
    has_openpyxl,
    load_openpyxl,
    safe_save_workbook,
    sanitize_csv_cell,
    sanitize_excel_row,
)
from desktop.locale_id import format_datetime_id, get_now_wib, get_today_wib
from desktop.spacing import SP_0, SP_8, SP_12, SP_16
from desktop.styles import (
    BG_MAIN,
    BG_SURFACE_CARD,
    FONT_SIZE_BODY,
    INPUT_HEIGHT_MD,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
    font_px,
    format_rupiah,
    get_zebra_tag,
    scale_dpi,
)
from desktop.views.button_helper import create_btn_primary, create_btn_secondary
from desktop.views.pagination_helper import TablePaginator
from desktop.views.table_helper import create_scrolled_treeview, sync_tree_empty_state

HAS_OPENPYXL = has_openpyxl()

DEFAULT_REASON_OPTIONS = (
    "Salah scan",
    "Konsumen batal beli",
    "Uang tidak cukup",
    "Barang rusak / harga tidak cocok",
    "Lainnya",
)


def _format_qty_text(val) -> str:
    q = float(val or 0.0)
    if q.is_integer():
        return f"{int(q):,}".replace(",", ".")
    return f"{q:g}".replace(".", ",")


def _format_dt_id(val: str) -> str:
    if not val or val == "-":
        return "-"
    try:
        dt = datetime.strptime(str(val).strip(), "%Y-%m-%d %H:%M:%S")
        return format_datetime_id(dt)
    except Exception:
        return str(val)


class ReportCartVoidView(tk.Frame):
    """Laporan Read-Only Pembatalan Item / Pengurangan Qty / Batal Keranjang / Hapus Pending POS."""

    def __init__(
        self,
        parent,
        main_app=None,
        initial_cashier=None,
        initial_start=None,
        initial_end=None,
    ):
        super().__init__(parent, bg=BG_MAIN)
        self.main_app = main_app
        self._initial_cashier = (initial_cashier or "").strip() or None
        self._initial_start = (initial_start or "").strip() or None
        self._initial_end = (initial_end or "").strip() or None

        self.rows_data = []
        self.summary_data = {}
        self.total_count = 0
        self._cashier_map = {}
        self.is_loading = False
        self._exporting = False

        self._build_ui()

    def _build_ui(self):
        self._scaffold = build_report_scaffold(
            self,
            kpi_specs=[
                ("total_events", "Total Kejadian Cancel", "0 Kejadian"),
                ("total_void_qty", "Total Qty Dibatalkan", "0 Unit"),
                ("total_void_amount", "Total Nominal Cancel", "Rp 0"),
                ("unique_cashiers", "Kasir Terlibat", "0 Kasir"),
            ],
            export_actions=[("Ekspor Excel", self._export_excel)],
        )
        self.kpi_cards = self._scaffold.kpi_labels
        self.btn_export_excel = self._scaffold.export_buttons["Ekspor Excel"]
        self._scaffold.set_exports_enabled(False)

        today = get_today_wib()
        start_val = self._initial_start or today.replace(day=1).strftime("%Y-%m-%d")
        end_val = self._initial_end or today.strftime("%Y-%m-%d")

        # Baris 1 kiri: Periode + Preset
        r1_left = self._scaffold.filter_row1_left
        tk.Label(
            r1_left,
            text="Periode:",
            font=font_px(FONT_SIZE_BODY, "bold"),
            fg=TEXT_SECONDARY,
            bg=BG_SURFACE_CARD,
        ).pack(side="left", padx=(SP_0, scale_dpi(SP_8)))

        self.date_range_bar, self.ent_start_date, self.ent_end_date = create_date_range_input(
            r1_left,
            start_value=start_val,
            end_value=end_val,
            presets=[
                ("Hari Ini", self._set_today),
                ("Bulan Ini", self._set_this_month),
                ("Bulan Lalu", self._set_last_month),
            ],
            bg=BG_SURFACE_CARD,
        )
        self.date_range_bar.pack(side="left")

        # Baris 2: Alasan, Kasir, Cari, Tampilkan (primary), Reset
        r2 = self._scaffold.filter_row2
        tk.Label(
            r2,
            text="Alasan:",
            font=font_px(FONT_SIZE_BODY, "bold"),
            fg=TEXT_SECONDARY,
            bg=BG_SURFACE_CARD,
        ).pack(side="left", padx=(SP_0, scale_dpi(SP_8)))

        reason_wrap, self.cb_reason = create_combobox_input(
            r2,
            values=["Semua Alasan", *DEFAULT_REASON_OPTIONS],
            height=INPUT_HEIGHT_MD,
            bg=BG_SURFACE_CARD,
        )
        self.cb_reason.current(0)
        self.cb_reason.bind("<<ComboboxSelected>>", lambda _e: self.load_data(reset_page=True))
        reason_wrap.configure(width=scale_dpi(190))
        reason_wrap.pack(side="left", padx=(SP_0, scale_dpi(SP_12)))

        tk.Label(
            r2,
            text="Kasir:",
            font=font_px(FONT_SIZE_BODY, "bold"),
            fg=TEXT_SECONDARY,
            bg=BG_SURFACE_CARD,
        ).pack(side="left", padx=(SP_0, scale_dpi(SP_8)))

        cashier_vals = ["Semua Kasir"]
        if self._initial_cashier:
            cashier_vals.append(self._initial_cashier)
            self._cashier_map[self._initial_cashier] = self._initial_cashier
        cashier_wrap, self.cb_cashier = create_combobox_input(
            r2,
            values=cashier_vals,
            height=INPUT_HEIGHT_MD,
            bg=BG_SURFACE_CARD,
        )
        self.cb_cashier.current(1 if self._initial_cashier else 0)
        self.cb_cashier.bind("<<ComboboxSelected>>", lambda _e: self.load_data(reset_page=True))
        cashier_wrap.configure(width=scale_dpi(170))
        cashier_wrap.pack(side="left", padx=(SP_0, scale_dpi(SP_12)))

        tk.Label(
            r2,
            text="Cari:",
            font=font_px(FONT_SIZE_BODY, "bold"),
            fg=TEXT_SECONDARY,
            bg=BG_SURFACE_CARD,
        ).pack(side="left", padx=(SP_0, scale_dpi(SP_8)))

        self.ent_search = pack_filter_control(
            r2,
            ds_search_entry,
            placeholder_text="Produk / Barcode / Supervisor / Catatan...",
            width_px=220,
            height=INPUT_HEIGHT_MD,
            gap=SP_16,
            command=lambda: self.load_data(reset_page=True),
        )

        self.btn_show = make_toolbar_button(
            r2,
            create_btn_primary,
            text="Tampilkan",
            command=lambda: self.load_data(reset_page=True),
            bg=BG_SURFACE_CARD,
            height=INPUT_HEIGHT_MD,
            padx=SP_16,
            gap=SP_8,
            size="md",
        )
        self.btn_reset = make_toolbar_button(
            r2,
            create_btn_secondary,
            text="Reset",
            command=self._reset_filters,
            bg=BG_SURFACE_CARD,
            height=INPUT_HEIGHT_MD,
            padx=SP_16,
            gap=0,
            size="md",
        )

        self.paginator = TablePaginator(
            self._scaffold.table_card,
            on_page_changed_callback=lambda: self.load_data(reset_page=False),
            page_size=25,
            bg=BG_SURFACE_CARD,
            fg=TEXT_PRIMARY,
        )
        self._scaffold.mount_paginator(self.paginator)

        columns_spec = (
            ("no", "No", 42, "center"),
            ("created_at", "Waktu", 140, "center"),
            ("action_label", "Jenis Aksi", 120, "center"),
            ("cashier_name", "Kasir", 120, "w"),
            ("supervisor_name", "Supervisor Otorisasi", 140, "w"),
            ("register_no", "Register", 80, "center"),
            ("reason", "Alasan", 170, "w"),
            ("items_summary", "Rincian Barang", 260, "w"),
            ("void_qty", "Qty Batal", 80, "e"),
            ("void_amount", "Nominal Batal", 120, "e"),
        )
        self.tree = create_scrolled_treeview(
            self._scaffold.table_frame,
            columns_spec=columns_spec,
            selectmode="browse",
        )

    def _set_today(self):
        today_s = get_today_wib().strftime("%Y-%m-%d")
        self.ent_start_date.delete(0, "end")
        self.ent_start_date.insert(0, today_s)
        self.ent_end_date.delete(0, "end")
        self.ent_end_date.insert(0, today_s)
        self.load_data(reset_page=True)

    def _set_this_month(self):
        today = get_today_wib()
        self.ent_start_date.delete(0, "end")
        self.ent_start_date.insert(0, today.replace(day=1).strftime("%Y-%m-%d"))
        self.ent_end_date.delete(0, "end")
        self.ent_end_date.insert(0, today.strftime("%Y-%m-%d"))
        self.load_data(reset_page=True)

    def _set_last_month(self):
        today = get_today_wib()
        last_prev = today.replace(day=1) - timedelta(days=1)
        first_prev = last_prev.replace(day=1)
        self.ent_start_date.delete(0, "end")
        self.ent_start_date.insert(0, first_prev.strftime("%Y-%m-%d"))
        self.ent_end_date.delete(0, "end")
        self.ent_end_date.insert(0, last_prev.strftime("%Y-%m-%d"))
        self.load_data(reset_page=True)

    def _reset_filters(self):
        today = get_today_wib()
        self.ent_start_date.delete(0, "end")
        self.ent_start_date.insert(0, today.replace(day=1).strftime("%Y-%m-%d"))
        self.ent_end_date.delete(0, "end")
        self.ent_end_date.insert(0, today.strftime("%Y-%m-%d"))
        self.cb_reason.current(0)
        self.cb_cashier.current(0)
        self._initial_cashier = None
        self.ent_search.delete(0, "end")
        self.load_data(reset_page=True)

    def _get_filter_params(self) -> dict:
        sel_reason = self.cb_reason.get().strip()
        sel_cashier_label = self.cb_cashier.get().strip()
        cashier_username = None
        if sel_cashier_label and sel_cashier_label != "Semua Kasir":
            cashier_username = self._cashier_map.get(sel_cashier_label, sel_cashier_label)
        return {
            "store_id": client_config.get("store_id") or 1,
            "start_date": self.ent_start_date.get().strip() or None,
            "end_date": self.ent_end_date.get().strip() or None,
            "reason": None if sel_reason in ("", "Semua Alasan") else sel_reason,
            "cashier_username": cashier_username,
            "q": self.ent_search.get().strip() or None,
        }

    def _sync_filter_options(self, options: dict):
        if not isinstance(options, dict):
            return
        cur_reason = self.cb_reason.get().strip()
        reasons = options.get("reasons") or list(DEFAULT_REASON_OPTIONS)
        r_vals = ["Semua Alasan", *reasons]
        self.cb_reason.configure(values=r_vals)
        if cur_reason in r_vals:
            self.cb_reason.set(cur_reason)
        else:
            self.cb_reason.current(0)

        cur_cashier_label = self.cb_cashier.get().strip()
        cur_username = self._cashier_map.get(cur_cashier_label, self._initial_cashier)
        new_map = {}
        c_vals = ["Semua Kasir"]
        for c in options.get("cashiers") or []:
            uname = str(c.get("username") or "").strip()
            fname = str(c.get("full_name") or uname).strip()
            if not uname:
                continue
            label = f"{fname} ({uname})" if fname and fname != uname else uname
            c_vals.append(label)
            new_map[label] = uname
        if cur_username and cur_username not in new_map.values():
            c_vals.append(cur_username)
            new_map[cur_username] = cur_username
        self._cashier_map = new_map
        self.cb_cashier.configure(values=c_vals)
        if cur_username:
            match_lbl = next((lbl for lbl, un in new_map.items() if un == cur_username), "Semua Kasir")
            self.cb_cashier.set(match_lbl)
        else:
            self.cb_cashier.current(0)

    def load_data(self, reset_page: bool = True, force: bool = False):
        if reset_page:
            self.paginator.current_page = 1

        self.is_loading = True
        self._scaffold.set_exports_enabled(False)
        self.paginator.set_loading(True)

        params = self._get_filter_params()
        page = self.paginator.current_page
        eff_limit = 5000 if self.paginator.current_page_size_str == "Semua" else self.paginator.page_size

        def _task():
            return api_client.get_cart_void_report(**params, page=page, limit=eff_limit) or {}

        def _on_done(res):
            if not self.winfo_exists():
                return
            self.is_loading = False
            self.paginator.set_loading(False)
            if isinstance(res, dict):
                self.rows_data = res.get("items") or []
                self.summary_data = res.get("summary") or {}
                self.total_count = int(res.get("total_count") or res.get("total") or len(self.rows_data))
                self._sync_filter_options(res.get("filter_options") or {})
            else:
                self.rows_data = []
                self.summary_data = {}
                self.total_count = 0
            self._update_kpi(self.summary_data)
            self._render_table()

        def _on_err(err):
            if not self.winfo_exists():
                return
            self.is_loading = False
            self.paginator.set_loading(False)
            self._scaffold.set_exports_enabled(bool(self.rows_data) and not self._exporting)
            messagebox.showerror("Error", f"Gagal memuat laporan pembatalan item/keranjang:\n{err}", parent=self)

        run_in_background(
            _task,
            on_done=_on_done,
            on_error=_on_err,
            root=self,
            channel="report_cart_void:load",
        )

    def _update_kpi(self, summary: dict):
        tot_ev = int(summary.get("total_events") or 0)
        tot_qty = float(summary.get("total_void_qty") or 0.0)
        tot_amt = float(summary.get("total_void_amount") or 0.0)
        uniq_c = int(summary.get("unique_cashiers") or 0)

        self.kpi_cards["total_events"].configure(text=f"{tot_ev:,} Kejadian".replace(",", "."))
        self.kpi_cards["total_void_qty"].configure(text=f"{_format_qty_text(tot_qty)} Unit")
        self.kpi_cards["total_void_amount"].configure(text=format_rupiah(tot_amt))
        self.kpi_cards["unique_cashiers"].configure(text=f"{uniq_c:,} Kasir".replace(",", "."))

    def _render_table(self):
        self.tree.delete(*self.tree.get_children())
        base_num = 0 if self.paginator.current_page_size_str == "Semua" else (self.paginator.current_page - 1) * self.paginator.page_size

        for idx, row in enumerate(self.rows_data):
            self.tree.insert(
                "",
                "end",
                iid=str(row.get("id") or f"cv_{base_num + idx}"),
                values=(
                    base_num + idx + 1,
                    _format_dt_id(row.get("created_at", "-")),
                    row.get("action_label") or row.get("action") or "-",
                    row.get("cashier_name") or row.get("cashier_username") or "-",
                    row.get("supervisor_name") or row.get("supervisor_username") or "-",
                    row.get("register_no") or "-",
                    row.get("reason") or "-",
                    row.get("items_summary") or "-",
                    _format_qty_text(row.get("void_qty")),
                    format_rupiah(float(row.get("void_amount") or 0.0)),
                ),
                tags=(get_zebra_tag(idx),),
            )

        self.paginator.update_pagination(self.total_count)
        self._scaffold.set_exports_enabled(bool(self.rows_data) and not self._exporting)
        sync_tree_empty_state(
            self.tree,
            title="Belum ada transaksi cancel",
            subtitle="Ubah periode, alasan, kasir, atau kata kunci lalu klik Tampilkan.",
        )

    def _export_excel(self):
        if self._exporting or not self.rows_data:
            if not self.rows_data:
                messagebox.showinfo("Ekspor Excel", "Tidak ada data pembatalan untuk diekspor.", parent=self)
            return
        if not HAS_OPENPYXL:
            messagebox.showwarning("Info", "Library openpyxl belum terpasang.", parent=self)
            return

        stamp = get_now_wib().strftime("%Y%m%d_%H%M%S")
        filepath = filedialog.asksaveasfilename(
            parent=self,
            title="Simpan Laporan Pembatalan Item & Keranjang POS",
            defaultextension=".xlsx",
            filetypes=[("Excel Workbook", "*.xlsx")],
            initialfile=f"Laporan_Cancel_POS_{stamp}.xlsx",
        )
        if not filepath:
            return

        params = self._get_filter_params()
        reason_label = self.cb_reason.get().strip() or "Semua Alasan"
        cashier_label = self.cb_cashier.get().strip() or "Semua Kasir"
        period_label = f"{params['start_date'] or '-'} s/d {params['end_date'] or '-'}"
        self._exporting = True
        self._scaffold.set_exports_enabled(False)

        def _bg_task():
            full = api_client.get_all_cart_void_report(**params)
            items = full.get("items") or []
            if not items:
                return {"empty": True}
            summary = full.get("summary") or {}

            openpyxl, Font, PatternFill, Alignment, Border, Side, get_column_letter = load_openpyxl()
            wb = openpyxl.Workbook()
            ws = wb.active
            ws.title = "Pembatalan POS"

            ws.append([sanitize_csv_cell("Laporan Pembatalan Item & Keranjang POS (Audit Cancel)")])
            ws.cell(row=1, column=1).font = Font(name="Segoe UI", size=13, bold=True, color="0F766E")
            filter_info = f"Periode: {period_label} | Alasan: {reason_label} | Kasir: {cashier_label} | Dicetak: {get_now_wib().strftime('%d/%m/%Y %H:%M')} WIB"
            ws.append([sanitize_csv_cell(filter_info)])
            ws.append([])

            headers = [
                "No", "Waktu", "Jenis Aksi", "Username Kasir", "Nama Kasir",
                "Supervisor Otorisasi", "Register", "Alasan", "Rincian Barang",
                "Qty Batal", "Nominal Batal (Rp)",
            ]
            start_row = 4
            ws.append(sanitize_excel_row(headers))
            header_fill = PatternFill(start_color="0F766E", end_color="0F766E", fill_type="solid")
            header_font = Font(name="Segoe UI", size=10, bold=True, color="FFFFFF")
            thin_border = Border(
                left=Side(style="thin", color="CBD5E1"),
                right=Side(style="thin", color="CBD5E1"),
                top=Side(style="thin", color="CBD5E1"),
                bottom=Side(style="thin", color="CBD5E1"),
            )
            for col_idx in range(1, len(headers) + 1):
                c = ws.cell(row=start_row, column=col_idx)
                c.fill = header_fill
                c.font = header_font
                c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
                c.border = thin_border

            alt_fill = PatternFill(start_color="F8FAFC", end_color="F8FAFC", fill_type="solid")
            regular_font = Font(name="Segoe UI", size=9)
            for idx, row in enumerate(items, start=1):
                vals = [
                    idx,
                    _format_dt_id(row.get("created_at", "-")),
                    row.get("action_label") or row.get("action") or "-",
                    row.get("cashier_username") or "-",
                    row.get("cashier_name") or "-",
                    row.get("supervisor_name") or row.get("supervisor_username") or "-",
                    row.get("register_no") or "-",
                    row.get("reason") or "-",
                    row.get("items_summary") or "-",
                    float(row.get("void_qty") or 0.0),
                    float(row.get("void_amount") or 0.0),
                ]
                ws.append(sanitize_excel_row(vals))
                r_idx = start_row + idx
                for c_idx in range(1, len(headers) + 1):
                    cell = ws.cell(row=r_idx, column=c_idx)
                    cell.font = regular_font
                    cell.border = thin_border
                    if idx % 2 == 0:
                        cell.fill = alt_fill

            total_row = start_row + len(items) + 1
            ws.append(sanitize_excel_row([
                "", "TOTAL", f"{int(summary.get('total_events') or len(items))} Kejadian",
                "", "", "", "", "", "",
                float(summary.get("total_void_qty") or sum(float(r.get("void_qty") or 0.0) for r in items)),
                float(summary.get("total_void_amount") or sum(float(r.get("void_amount") or 0.0) for r in items)),
            ]))
            total_fill = PatternFill(start_color="E0F2FE", end_color="E0F2FE", fill_type="solid")
            total_font = Font(name="Segoe UI", size=10, bold=True, color="0F172A")
            for c_idx in range(1, len(headers) + 1):
                cell = ws.cell(row=total_row, column=c_idx)
                cell.fill = total_fill
                cell.font = total_font
                cell.border = thin_border

            for col in ws.columns:
                col_letter = get_column_letter(col[0].column)
                max_len = max((len(str(c.value or "")) for c in col), default=10)
                ws.column_dimensions[col_letter].width = min(50, max(10, max_len + 3))

            safe_save_workbook(wb, filepath)
            return {"filepath": filepath, "count": len(items)}

        def _on_done(res):
            if not self.winfo_exists():
                return
            self._exporting = False
            self._scaffold.set_exports_enabled(bool(self.rows_data))
            if not res or res.get("empty"):
                messagebox.showinfo("Ekspor Excel", "Tidak ada data pembatalan pada filter aktif.", parent=self)
                return
            messagebox.showinfo(
                "Ekspor Berhasil",
                f"Laporan Pembatalan Item & Keranjang ({res['count']} baris) berhasil disimpan ke:\n{res['filepath']}",
                parent=self,
            )

        def _on_err(err):
            if not self.winfo_exists():
                return
            self._exporting = False
            self._scaffold.set_exports_enabled(bool(self.rows_data))
            messagebox.showerror("Ekspor Gagal", f"Gagal mengekspor Excel:\n{format_export_error(err, filepath)}", parent=self)

        run_in_background(
            _bg_task,
            on_done=_on_done,
            on_error=_on_err,
            root=self,
            channel="report_cart_void:export",
        )
