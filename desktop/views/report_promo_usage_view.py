"""
Laporan Penggunaan Promosi (Penjualan Promosi) — Read-Only.
Memakai build_report_scaffold, TablePaginator, PageStateOverlay,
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

PROMO_USAGE_TYPE_LABELS = {
    "DIRECT_DISCOUNT": "Potongan Langsung",
    "BUY_X_GET_Y": "Beli X Gratis Y",
    "MIN_PURCHASE": "Minimal Belanja",
}
PROMO_USAGE_LABEL_TO_TYPE = {label: code for code, label in PROMO_USAGE_TYPE_LABELS.items()}


def _format_qty_text(val) -> str:
    q = float(val or 0.0)
    if q.is_integer():
        return f"{int(q):,}".replace(",", ".")
    return f"{q:g}".replace(".", ",")


def _format_trx_datetime(val: str) -> str:
    if not val or val == "-":
        return "-"
    try:
        dt = datetime.strptime(str(val).strip(), "%Y-%m-%d %H:%M:%S")
        return format_datetime_id(dt)
    except Exception:
        return str(val)


class ReportPromoUsageView(tk.Frame):
    """Laporan Read-Only Penggunaan Promosi berdasarkan Jenis Promosi & Rentang Tanggal."""

    def __init__(self, parent, main_app=None):
        super().__init__(parent, bg=BG_MAIN)
        self.main_app = main_app
        self.rows_data = []
        self.summary_data = {}
        self.total_count = 0
        self.is_loading = False
        self._exporting = False

        self._build_ui()

    def _build_ui(self):
        self._scaffold = build_report_scaffold(
            self,
            kpi_specs=[
                ("total_transactions", "Transaksi Promo", "0 Struk"),
                ("total_qty", "Total Qty Promo", "0 Unit"),
                ("total_discount", "Total Diskon / Hadiah", "Rp 0"),
                ("total_net_sales", "Total Penjualan Promo", "Rp 0"),
            ],
            export_actions=[("Ekspor Excel", self._export_excel)],
        )
        self.kpi_cards = self._scaffold.kpi_labels
        self.btn_export_excel = self._scaffold.export_buttons["Ekspor Excel"]
        self._scaffold.set_exports_enabled(False)

        today = get_today_wib()
        first_day = today.replace(day=1)

        # Baris 1 kiri: Periode + Preset (Hari Ini, Bulan Ini, Bulan Lalu)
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
            start_value=first_day.strftime("%Y-%m-%d"),
            end_value=today.strftime("%Y-%m-%d"),
            presets=[
                ("Hari Ini", self._set_today),
                ("Bulan Ini", self._set_this_month),
                ("Bulan Lalu", self._set_last_month),
            ],
            bg=BG_SURFACE_CARD,
        )
        self.date_range_bar.pack(side="left")

        # Baris 2: Jenis Promosi, Cari, Tampilkan (primary), Reset
        r2 = self._scaffold.filter_row2
        tk.Label(
            r2,
            text="Jenis Promosi:",
            font=font_px(FONT_SIZE_BODY, "bold"),
            fg=TEXT_SECONDARY,
            bg=BG_SURFACE_CARD,
        ).pack(side="left", padx=(SP_0, scale_dpi(SP_8)))

        type_wrap, self.cb_promo_type = create_combobox_input(
            r2,
            values=["Semua Jenis", *PROMO_USAGE_TYPE_LABELS.values()],
            height=INPUT_HEIGHT_MD,
            bg=BG_SURFACE_CARD,
        )
        self.cb_promo_type.current(0)
        self.cb_promo_type.bind("<<ComboboxSelected>>", lambda _e: self.load_data(reset_page=True))
        type_wrap.configure(width=scale_dpi(180))
        type_wrap.pack(side="left", padx=(SP_0, scale_dpi(SP_12)))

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
            placeholder_text="No. Struk / Kode / Nama Promo / Produk...",
            width_px=240,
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

        # Pagination dipasang side="bottom" sebelum Treeview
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
            ("created_at", "Tanggal", 135, "center"),
            ("transaction_no", "No. Struk", 145, "w"),
            ("promo_code", "Kode Promo", 115, "w"),
            ("promo_name", "Nama Promosi", 180, "w"),
            ("promo_type", "Jenis Promosi", 135, "w"),
            ("barcode", "Barcode / SKU", 125, "w"),
            ("product_name", "Nama Produk", 200, "w"),
            ("qty", "Qty", 70, "e"),
            ("sell_price", "Harga Normal", 115, "e"),
            ("discount_amount", "Nilai Promo", 115, "e"),
            ("subtotal", "Subtotal", 115, "e"),
            ("kind", "Keterangan", 90, "center"),
            ("customer_name", "Pelanggan", 120, "w"),
            ("cashier_name", "Kasir", 105, "w"),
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
        self.cb_promo_type.current(0)
        self.ent_search.delete(0, "end")
        self.load_data(reset_page=True)

    def _get_filter_params(self) -> dict:
        sel_label = self.cb_promo_type.get().strip()
        promo_type = PROMO_USAGE_LABEL_TO_TYPE.get(sel_label)
        return {
            "store_id": client_config.get("store_id") or 1,
            "start_date": self.ent_start_date.get().strip() or None,
            "end_date": self.ent_end_date.get().strip() or None,
            "promo_type": promo_type,
            "q": self.ent_search.get().strip() or None,
        }

    def load_data(self, reset_page: bool = True, force: bool = False):
        if reset_page:
            self.paginator.current_page = 1

        self.is_loading = True
        self._scaffold.set_exports_enabled(False)
        self.paginator.set_loading(True)

        params = self._get_filter_params()
        page = self.paginator.current_page
        eff_limit = None if self.paginator.current_page_size_str == "Semua" else self.paginator.page_size

        def _task():
            return api_client.get_promo_usage_report(**params, page=page, limit=eff_limit) or {}

        def _on_done(res):
            if not self.winfo_exists():
                return
            self.is_loading = False
            self.paginator.set_loading(False)
            if isinstance(res, dict):
                self.rows_data = res.get("items") or []
                self.summary_data = res.get("summary") or {}
                self.total_count = int(res.get("total_count") or len(self.rows_data))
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
            messagebox.showerror("Error", f"Gagal memuat laporan penggunaan promosi:\n{err}", parent=self)

        run_in_background(
            _task,
            on_done=_on_done,
            on_error=_on_err,
            root=self,
            channel="report_promo_usage:load",
        )

    def _update_kpi(self, summary: dict):
        tot_trx = int(summary.get("total_transactions") or 0)
        tot_qty = float(summary.get("total_qty") or 0.0)
        tot_disc = float(summary.get("total_discount") or 0.0)
        tot_sales = float(summary.get("total_net_sales") or 0.0)

        self.kpi_cards["total_transactions"].configure(text=f"{tot_trx:,} Struk".replace(",", "."))
        self.kpi_cards["total_qty"].configure(text=f"{_format_qty_text(tot_qty)} Unit")
        self.kpi_cards["total_discount"].configure(text=format_rupiah(tot_disc))
        self.kpi_cards["total_net_sales"].configure(text=format_rupiah(tot_sales))

    def _render_table(self):
        self.tree.delete(*self.tree.get_children())
        base_num = 0 if self.paginator.current_page_size_str == "Semua" else (self.paginator.current_page - 1) * self.paginator.page_size

        for idx, row in enumerate(self.rows_data):
            pt_code = str(row.get("promo_type") or "")
            pt_label = PROMO_USAGE_TYPE_LABELS.get(pt_code, pt_code or "-")
            is_reward = bool(row.get("is_reward"))
            self.tree.insert(
                "",
                "end",
                iid=str(row.get("id") or f"row_{base_num + idx}"),
                values=(
                    base_num + idx + 1,
                    _format_trx_datetime(row.get("created_at", "-")),
                    row.get("transaction_no") or "-",
                    row.get("promo_code") or "-",
                    row.get("promo_name") or "-",
                    pt_label,
                    row.get("barcode") or "-",
                    row.get("product_name") or "-",
                    _format_qty_text(row.get("qty")),
                    format_rupiah(float(row.get("sell_price") or 0.0)),
                    format_rupiah(float(row.get("discount_amount") or 0.0)),
                    format_rupiah(float(row.get("subtotal") or 0.0)),
                    "Hadiah" if is_reward else "Diskon",
                    row.get("customer_name") or "Umum",
                    row.get("cashier_name") or "-",
                ),
                tags=(get_zebra_tag(idx),),
            )

        self.paginator.update_pagination(self.total_count)
        self._scaffold.set_exports_enabled(bool(self.rows_data) and not self._exporting)
        sync_tree_empty_state(
            self.tree,
            title="Belum ada penggunaan promosi",
            subtitle="Ubah periode, jenis promosi, atau kata kunci lalu klik Tampilkan.",
        )

    def _export_excel(self):
        if self._exporting or not self.rows_data:
            if not self.rows_data:
                messagebox.showinfo("Ekspor Excel", "Tidak ada data penggunaan promosi untuk diekspor.", parent=self)
            return
        if not HAS_OPENPYXL:
            messagebox.showwarning("Info", "Library openpyxl belum terpasang.", parent=self)
            return

        stamp = get_now_wib().strftime("%Y%m%d_%H%M%S")
        filepath = filedialog.asksaveasfilename(
            parent=self,
            title="Simpan Laporan Penggunaan Promosi",
            defaultextension=".xlsx",
            filetypes=[("Excel Workbook", "*.xlsx")],
            initialfile=f"Laporan_Penggunaan_Promosi_{stamp}.xlsx",
        )
        if not filepath:
            return

        params = self._get_filter_params()
        promo_label = self.cb_promo_type.get().strip() or "Semua Jenis"
        period_label = f"{params['start_date'] or '-'} s/d {params['end_date'] or '-'}"
        q_label = params["q"] or "-"
        self._exporting = True
        self._scaffold.set_exports_enabled(False)

        def _bg_task():
            full = api_client.get_all_promo_usage_report(**params)
            items = full.get("items") or []
            if not items:
                return {"empty": True}
            summary = full.get("summary") or {}

            openpyxl, Font, PatternFill, Alignment, Border, Side, get_column_letter = load_openpyxl()
            wb = openpyxl.Workbook()
            ws = wb.active
            ws.title = "Penggunaan Promosi"

            ws.append([sanitize_csv_cell("Laporan Penggunaan Promosi (Penjualan Promosi)")])
            ws.cell(row=1, column=1).font = Font(name="Segoe UI", size=13, bold=True, color="0F766E")
            filter_info = f"Periode: {period_label} | Jenis Promosi: {promo_label} | Pencarian: {q_label} | Dicetak: {get_now_wib().strftime('%d/%m/%Y %H:%M')} WIB"
            ws.append([sanitize_csv_cell(filter_info)])
            ws.append([])

            headers = [
                "No", "Tanggal", "No. Struk", "Kode Promo", "Nama Promosi", "Jenis Promosi",
                "Barcode / SKU", "Nama Produk", "Qty", "Harga Normal (Rp)", "Nilai Promo (Rp)",
                "Subtotal (Rp)", "Keterangan", "Pelanggan", "Kasir",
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
                pt_code = str(row.get("promo_type") or "")
                vals = [
                    idx,
                    _format_trx_datetime(row.get("created_at", "-")),
                    row.get("transaction_no") or "-",
                    row.get("promo_code") or "-",
                    row.get("promo_name") or "-",
                    PROMO_USAGE_TYPE_LABELS.get(pt_code, pt_code or "-"),
                    row.get("barcode") or "-",
                    row.get("product_name") or "-",
                    float(row.get("qty") or 0.0),
                    float(row.get("sell_price") or 0.0),
                    float(row.get("discount_amount") or 0.0),
                    float(row.get("subtotal") or 0.0),
                    "Hadiah" if row.get("is_reward") else "Diskon",
                    row.get("customer_name") or "Umum",
                    row.get("cashier_name") or "-",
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
                "", "TOTAL", f"{int(summary.get('total_transactions') or 0)} Struk",
                "", "", "", "", "",
                float(summary.get("total_qty") or sum(float(r.get("qty") or 0.0) for r in items)),
                "",
                float(summary.get("total_discount") or sum(float(r.get("discount_amount") or 0.0) for r in items)),
                float(summary.get("total_net_sales") or sum(float(r.get("subtotal") or 0.0) for r in items)),
                "", "", "",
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
                ws.column_dimensions[col_letter].width = min(45, max(10, max_len + 3))

            safe_save_workbook(wb, filepath)
            return {"filepath": filepath, "count": len(items)}

        def _on_done(res):
            if not self.winfo_exists():
                return
            self._exporting = False
            self._scaffold.set_exports_enabled(bool(self.rows_data))
            if not res or res.get("empty"):
                messagebox.showinfo("Ekspor Excel", "Tidak ada data penggunaan promosi pada filter aktif.", parent=self)
                return
            messagebox.showinfo(
                "Ekspor Berhasil",
                f"Laporan Penggunaan Promosi ({res['count']} baris) berhasil disimpan ke:\n{res['filepath']}",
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
            channel="report_promo_usage:export",
        )
