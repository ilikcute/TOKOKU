import tkinter as tk
from tkinter import ttk, messagebox, filedialog
import customtkinter as ctk

from desktop.export_helper import has_openpyxl, load_openpyxl
HAS_OPENPYXL = has_openpyxl()
from desktop.locale_id import format_date_id, now_wib, parse_date_input

from desktop.styles import (
    BG_MAIN,
    BG_SIDEBAR_HOVER,
    BG_SURFACE_CARD,
    BORDER_DEFAULT,
    COLOR_CYAN,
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
from desktop.design_system import (
    FONT_CAPTION,
    FONT_EMPHASIS,
    FONT_LABEL,
    FONT_SECTION,
    FONT_SUB_SECTION,
    build_list_header,
    make_toolbar_button,
    pack_filter_control,
    ds_filter_button,
    ds_filter_combobox,
    ds_filter_label,
    ds_search_entry,
)
from desktop.spacing import SP_0, SP_4, SP_8, SP_12, SP_16
from desktop.api_client import api_client, run_in_background
from desktop.config import client_config
from desktop.export_helper import export_records_to_csv, sanitize_excel_row
from desktop.views.datepicker_modal import DatePickerModal
from desktop.views.pagination_helper import TablePaginator
from desktop.views.button_helper import (
    create_btn_primary, create_btn_success, create_btn_secondary, create_btn_outline,
    create_btn_datepicker
)
from desktop.views.view_mixins import SearchDebounceMixin
from desktop.views.modal_helper import StandardModal
from desktop.views.accounting_installment_modal import InstallmentPaymentModal
from desktop.views.table_helper import sync_tree_empty_state
from desktop.styles import FONT_MICRO
from desktop.styles import FONT_ITALIC


def format_ledger_date(val, with_time: bool = False) -> str:
    """Format tanggal tampilan UI ke '24 Des 2026' (plus 'HH.MM' bila with_time)."""
    if not val:
        return "-"
    raw = str(val).strip()
    if not raw or raw == "-":
        return "-"
    date_part = raw[:10]
    try:
        dt = parse_date_input(date_part)
    except ValueError:
        return raw[:16] if with_time else raw
    out = format_date_id(dt) if dt else raw
    if with_time and len(raw) >= 16 and raw[10] in ("T", " "):
        out = f"{out} {raw[11:16].replace(':', '.')}"
    return out


from decimal import Decimal

_LEDGER_STATUS_LABELS = {
    "UNPAID": "Belum Lunas",
    "BELUM_LUNAS": "Belum Lunas",
    "PARTIAL": "Sebagian",
    "SEBAGIAN": "Sebagian",
    "PAID": "Lunas",
    "LUNAS": "Lunas",
    "CANCELLED": "Dibatalkan",
    "DIBATALKAN": "Dibatalkan",
}


def _to_dec(val) -> Decimal:
    try:
        return Decimal(str(0 if val is None or val == "" else val))
    except Exception:
        return Decimal("0")


class AccountingLedgerDetailModal(StandardModal):
    """Base Modal Rincian Utang/Piutang + histori cicilan; teks & kolom dari CONFIG."""
    CONFIG = {}

    def __init__(self, parent, data: dict, on_refresh_callback=None):
        cfg = self.CONFIG
        self.data = data
        self.on_refresh_callback = on_refresh_callback
        doc_no = data.get(cfg["number_key"], "-")
        super().__init__(
            parent,
            title=f"{cfg['modal_title_prefix']} {doc_no}",
            width=980,
            height=620,
            resizable=True,
            scrollable=False,
        )
        self._build_ui()

    def _build_ui(self):
        cfg = self.CONFIG
        self.btn_cancel.configure(text="Tutup Rincian [Esc]")
        if self.data.get("status") != "PAID" and _to_dec(self.data.get("remaining_amount")) > Decimal("0"):
            create_btn_primary(
                self.bottom_bar, text=cfg["pay_btn_text"],
                command=self._open_pay_modal, size="sm"
            ).pack(side="right", padx=(SP_0, SP_8))

        main_frame = tk.Frame(self.card_container, bg=BG_MAIN, padx=SP_12, pady=SP_8)
        main_frame.pack(fill="both", expand=True)

        meta_card = tk.Frame(main_frame, bg=BG_SURFACE_CARD, relief="flat", bd=0, highlightthickness=1, highlightbackground=BORDER_DEFAULT)
        meta_card.pack(fill="x", pady=(SP_0, SP_8))
        grid = tk.Frame(meta_card, bg=BG_SURFACE_CARD, padx=SP_16, pady=SP_12)
        grid.pack(fill="x")
        grid.columnconfigure(1, weight=1)
        grid.columnconfigure(3, weight=1)

        tot_amt = _to_dec(self.data.get("total_amount"))
        paid_amt = _to_dec(self.data.get("paid_amount"))
        rem_amt = _to_dec(self.data.get("remaining_amount"))
        sts_val = self.data.get("status", "-")
        sts_lbl = _LEDGER_STATUS_LABELS.get(sts_val, sts_val)
        sts_color = COLOR_GREEN if sts_val == "PAID" else (COLOR_YELLOW if sts_val == "PARTIAL" else COLOR_RED)

        # Row 0: Party & Status
        tk.Label(grid, text=cfg["party_label"], font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).grid(row=0, column=0, sticky="w", pady=SP_4)
        tk.Label(grid, text=self.data.get(cfg["party_key"], "-"), font=FONT_EMPHASIS, fg=COLOR_PRIMARY, bg=BG_SURFACE_CARD).grid(row=0, column=1, sticky="w", padx=(SP_4, SP_12), pady=SP_4)
        tk.Label(grid, text=cfg["status_label"], font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).grid(row=0, column=2, sticky="w", pady=SP_4)
        tk.Label(grid, text=sts_lbl, font=FONT_EMPHASIS, fg=sts_color, bg=BG_SURFACE_CARD).grid(row=0, column=3, sticky="w", padx=(SP_4, SP_0), pady=SP_4)

        # Row 1: Invoice Date & Due Date
        tk.Label(grid, text=cfg["date_label"], font=FONT_CAPTION, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).grid(row=1, column=0, sticky="w", pady=SP_4)
        tk.Label(grid, text=format_ledger_date(self.data.get(cfg["date_key"])), font=FONT_CAPTION, fg=TEXT_PRIMARY, bg=BG_SURFACE_CARD).grid(row=1, column=1, sticky="w", padx=(SP_4, SP_12), pady=SP_4)
        tk.Label(grid, text="Jatuh Tempo:", font=FONT_CAPTION, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).grid(row=1, column=2, sticky="w", pady=SP_4)
        tk.Label(grid, text=format_ledger_date(self.data.get("due_date")), font=FONT_LABEL, fg=TEXT_PRIMARY, bg=BG_SURFACE_CARD).grid(row=1, column=3, sticky="w", padx=(SP_4, SP_0), pady=SP_4)

        # Row 2: Total & Paid
        tk.Label(grid, text=cfg["total_label"], font=FONT_CAPTION, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).grid(row=2, column=0, sticky="w", pady=SP_4)
        tk.Label(grid, text=format_rupiah(tot_amt), font=FONT_LABEL, fg=TEXT_PRIMARY, bg=BG_SURFACE_CARD).grid(row=2, column=1, sticky="w", padx=(SP_4, SP_12), pady=SP_4)
        tk.Label(grid, text=cfg["paid_label"], font=FONT_CAPTION, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).grid(row=2, column=2, sticky="w", pady=SP_4)
        tk.Label(grid, text=format_rupiah(paid_amt), font=FONT_LABEL, fg=COLOR_GREEN, bg=BG_SURFACE_CARD).grid(row=2, column=3, sticky="w", padx=(SP_4, SP_0), pady=SP_4)

        # Row 3: Retur, Denda, Diskon, & Sisa
        ret_amt = _to_dec(self.data.get("return_deduction_amount"))
        pen_amt = _to_dec(self.data.get("penalty_amount"))
        disc_amt = _to_dec(self.data.get("discount_amount"))
        row_idx = 3
        if ret_amt > 0:
            tk.Label(grid, text="Potongan Retur:", font=FONT_CAPTION, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).grid(row=row_idx, column=0, sticky="w", pady=SP_4)
            tk.Label(grid, text=format_rupiah(ret_amt), font=FONT_LABEL, fg=COLOR_YELLOW, bg=BG_SURFACE_CARD).grid(row=row_idx, column=1, sticky="w", padx=(SP_4, SP_12), pady=SP_4)
            row_idx += 1

        if pen_amt > 0 or disc_amt > 0:
            c_idx = 0
            if pen_amt > 0:
                tk.Label(grid, text="Denda Keterlambatan:", font=FONT_CAPTION, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).grid(row=row_idx, column=c_idx, sticky="w", pady=SP_4)
                tk.Label(grid, text=format_rupiah(pen_amt), font=FONT_LABEL, fg=COLOR_RED, bg=BG_SURFACE_CARD).grid(row=row_idx, column=c_idx + 1, sticky="w", padx=(SP_4, SP_12), pady=SP_4)
                c_idx += 2
            if disc_amt > 0:
                tk.Label(grid, text="Potongan / Diskon:", font=FONT_CAPTION, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).grid(row=row_idx, column=c_idx, sticky="w", pady=SP_4)
                tk.Label(grid, text=format_rupiah(disc_amt), font=FONT_LABEL, fg=COLOR_YELLOW, bg=BG_SURFACE_CARD).grid(row=row_idx, column=c_idx + 1, sticky="w", padx=(SP_4, SP_12), pady=SP_4)
            row_idx += 1

        tk.Label(grid, text="Sisa Tagihan:", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).grid(row=row_idx, column=0, sticky="w", pady=SP_4)
        tk.Label(grid, text=format_rupiah(rem_amt), font=FONT_SUB_SECTION, fg=COLOR_RED if rem_amt > 0 else COLOR_GREEN, bg=BG_SURFACE_CARD).grid(row=row_idx, column=1, sticky="w", padx=(SP_4, SP_12), pady=SP_4)
        tk.Label(grid, text="Catatan:", font=FONT_CAPTION, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).grid(row=row_idx, column=2, sticky="w", pady=SP_4)
        tk.Label(grid, text=self.data.get("notes") or "-", font=FONT_ITALIC, fg=TEXT_MUTED, bg=BG_SURFACE_CARD).grid(row=row_idx, column=3, sticky="w", padx=(SP_4, SP_0), pady=SP_4)

        tk.Label(main_frame, text=cfg["hist_label"], font=FONT_EMPHASIS, fg=TEXT_PRIMARY, bg=BG_MAIN).pack(anchor="w", pady=(SP_4, SP_4))

        tbl_card = tk.Frame(main_frame, bg=BG_SURFACE_CARD, relief="flat", bd=0, highlightthickness=1, highlightbackground=BORDER_DEFAULT)
        tbl_card.pack(fill="both", expand=True)

        tree_box = tk.Frame(tbl_card, bg=BG_SURFACE_CARD)
        tree_box.pack(fill="both", expand=True, padx=SP_8, pady=SP_8)

        cols = tuple(k for k, *_ in cfg["hist_columns"])
        self.tree_inst = ttk.Treeview(tree_box, columns=cols, show="headings", height=8)
        for key, heading, width, anchor in cfg["hist_columns"]:
            self.tree_inst.heading(key, text=heading)
            self.tree_inst.column(key, width=width, anchor=anchor)

        sb = ttk.Scrollbar(tree_box, orient="vertical", command=self.tree_inst.yview)
        sb_x = ttk.Scrollbar(tree_box, orient="horizontal", command=self.tree_inst.xview)
        self.tree_inst.configure(yscrollcommand=sb.set, xscrollcommand=sb_x.set)
        setup_treeview_zebra_striping(self.tree_inst)

        sb_x.pack(fill="x", side="bottom")
        self.tree_inst.pack(fill="both", expand=True, side="left")
        sb.pack(fill="y", side="right")

        self._render_installments()

    def _render_installments(self):
        cfg = self.CONFIG
        for r in self.tree_inst.get_children():
            self.tree_inst.delete(r)

        installments = self.data.get("installments", [])
        for idx, it in enumerate(installments):
            values = tuple(extractor(it, idx) for _, extractor in cfg["hist_fields"])
            self.tree_inst.insert("", "end", values=values, tags=(get_zebra_tag(idx),))
        empty_title = "Belum ada riwayat pembayaran" if cfg.get("mode") == "AP" else "Belum ada riwayat setoran"
        sync_tree_empty_state(self.tree_inst, title=empty_title, subtitle="Transaksi cicilan atau pelunasan akan tampil di sini.")

    def _open_pay_modal(self):
        def _on_success(res):
            self.close_modal()
            if self.on_refresh_callback:
                self.on_refresh_callback()

        InstallmentPaymentModal(self, self.data, mode=self.CONFIG["mode"], on_success_callback=_on_success)


class AccountingLedgerView(tk.Frame, SearchDebounceMixin):
    """Base tampilan Buku Utang/Piutang. Selisih AP-AR ditentukan subclass via CONFIG."""
    CONFIG = {}
    EXPORT_CHUNK_SIZE = 500

    def __init__(self, parent, main_window=None, main_app=None, **kwargs):
        super().__init__(parent, bg=BG_MAIN)
        self.main_window = main_window or main_app
        cfg = self.CONFIG
        setattr(self, cfg["list_attr"], [])
        self.party_list = []
        self.summary_data = {}
        self._load_seq = 0
        self._last_total_count = 0
        self._active_unpaid_count = 0

        self._build_ui()



    def _build_ui(self):
        cfg = self.CONFIG

        container = tk.Frame(self, bg=BG_MAIN, padx=SP_16, pady=SP_12)
        container.pack(fill="both", expand=True)

        # Header daftar 2 baris (tanpa judul di atas toolbar, padding 16px, tinggi kontrol 40px)
        (
            _hdr_card,
            self._action_bar,
            grp_primary,
            grp_selection,
            grp_data,
            tb_r2,
            self.card_count,
        ) = build_list_header(container, noun=cfg["record_label"])
        self._toolbar_groups = self._action_bar._toolbar_groups

        # Row 1: Tombol Aksi Utama
        self.btn_pay = make_toolbar_button(
            grp_primary,
            create_btn_primary,
            text=cfg["btn_pay_text"],
            command=self._open_selected_pay_modal,
        )
        self.btn_detail = make_toolbar_button(
            grp_selection,
            create_btn_secondary,
            text=cfg["btn_detail_text"],
            command=self._view_selected_detail,
        )
        self.btn_detail.configure(state="disabled")
        self.btn_export = make_toolbar_button(
            grp_data,
            create_btn_outline,
            text="Ekspor Excel",
            command=self._export_to_excel,
        )

        # Row 2: Filter Status, Supplier/Customer, Pencarian & Periode (tinggi seragam 40px)
        ds_filter_label(tb_r2, text="Status:").pack(side="left", padx=(SP_0, SP_4))
        self.cb_status = pack_filter_control(
            tb_r2,
            ds_filter_combobox,
            values=["Semua", "Belum Lunas", "Sebagian", "Lunas", "Dibatalkan", "Jatuh Tempo"],
            width=13,
            command=lambda e: self.load_data(),
            width_px=145,
        )
        self.cb_status.current(0)

        ds_filter_label(tb_r2, text=cfg["party_filter_label"]).pack(side="left", padx=(SP_0, SP_4))
        cb_party = pack_filter_control(
            tb_r2,
            ds_filter_combobox,
            values=[cfg["party_all_opt"]],
            width=18,
            command=lambda e: self.load_data(),
            width_px=180,
        )
        cb_party.current(0)
        setattr(self, cfg["cb_party_attr"], cb_party)

        ds_filter_label(tb_r2, text="Cari:").pack(side="left", padx=(SP_0, SP_4))
        self.ent_search = pack_filter_control(
            tb_r2,
            ds_search_entry,
            placeholder_text="No. Bukti / Keterangan...",
            width=160,
            on_change=lambda: self._debounce_search(self.load_data, delay_ms=300),
            width_px=195,
        )

        ds_filter_label(tb_r2, text="Dari:").pack(side="left", padx=(SP_0, SP_4))
        date_range = tk.Frame(tb_r2, bg=BG_SURFACE_CARD)
        self.ent_start_date = pack_filter_control(
            date_range, ds_search_entry, placeholder="", font=FONT_MICRO, width=11, justify="center", gap=SP_4, width_px=108
        )
        pack_filter_control(
            date_range,
            create_btn_datepicker,
            size="filter",
            command=lambda: DatePickerModal(self, self.ent_start_date, self.ent_start_date.get(), title=cfg["date_picker_start"], companion_entry=self.ent_end_date),
            gap=SP_4,
        )
        tk.Label(date_range, text="s/d", font=FONT_CAPTION, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left", padx=(0, SP_4))
        self.ent_end_date = pack_filter_control(
            date_range, ds_search_entry, placeholder="", font=FONT_MICRO, width=11, justify="center", gap=SP_4, width_px=108
        )
        pack_filter_control(
            date_range,
            create_btn_datepicker,
            size="filter",
            command=lambda: DatePickerModal(self, self.ent_end_date, self.ent_end_date.get(), title=cfg["date_picker_end"], companion_entry=self.ent_start_date),
            gap=0,
        )
        date_range.pack(side="left", padx=(0, SP_8))

        pack_filter_control(tb_r2, ds_filter_button, text="Tampilkan", style="secondary", command=self.load_data, gap=SP_8)
        pack_filter_control(tb_r2, ds_filter_button, text="↺ Reset", style="secondary", command=self._reset_filters, gap=0)

        self.card_count.configure(text=f"Menampilkan 0 dari 0 {cfg['record_label']} (0 aktif)")

        # Main Unified Card (Tabel & Paginator)
        main_card = ctk.CTkFrame(container, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        main_card.pack(fill="both", expand=True)

        # Table Card & Paginator (Treeview mengisi penuh area vertikal)
        self.paginator = TablePaginator(main_card, lambda: self.load_data(reset_page=False), page_size=25, bg=BG_SURFACE_CARD, fg=TEXT_PRIMARY)
        self.paginator.pack(fill="x", side="bottom", padx=SP_8, pady=(SP_0, SP_4))

        tree_box = tk.Frame(main_card, bg=BG_SURFACE_CARD)
        tree_box.pack(fill="both", expand=True, padx=SP_8, pady=(SP_4, SP_4))

        cols = tuple(k for k, *_ in cfg["tree_columns"])
        self.tree = ttk.Treeview(tree_box, columns=cols, show="headings", height=12)
        for key, heading, width, anchor in cfg["tree_columns"]:
            self.tree.heading(key, text=heading)
            self.tree.column(key, width=width, anchor=anchor)

        sb = ttk.Scrollbar(tree_box, orient="vertical", command=self.tree.yview)
        sb_x = ttk.Scrollbar(tree_box, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=sb.set, xscrollcommand=sb_x.set)
        setup_treeview_zebra_striping(self.tree)

        sb_x.pack(fill="x", side="bottom")
        self.tree.pack(fill="both", expand=True, side="left")
        sb.pack(fill="y", side="right")
        self.tree.bind(
            "<Double-1>",
            lambda e: self._view_selected_detail() if self.tree.identify_region(e.x, e.y) == "cell" else None,
        )
        self.tree.bind("<<TreeviewSelect>>", lambda _e: self._sync_selection_buttons())

    def _sync_selection_buttons(self):
        if hasattr(self, "btn_detail") and self.btn_detail.winfo_exists():
            self.btn_detail.configure(state="normal" if self.tree.selection() else "disabled")

    def _reset_filters(self):
        cfg = self.CONFIG
        self.cb_status.set("Semua")
        getattr(self, cfg["cb_party_attr"]).set(cfg["party_all_opt"])
        self.ent_search.delete(0, "end")
        self.ent_start_date.delete(0, "end")
        self.ent_end_date.delete(0, "end")
        self.load_data()

    def _get_active_filters(self):
        cfg = self.CONFIG
        store_id = client_config.get("store_id") or 1
        st_parsed = parse_date_input(self.ent_start_date.get().strip())
        end_parsed = parse_date_input(self.ent_end_date.get().strip())
        st_date = st_parsed.strftime("%Y-%m-%d") if st_parsed else None
        end_dt = end_parsed.strftime("%Y-%m-%d") if end_parsed else None
        q = self.ent_search.get().strip() or None

        status_map = {
            "Belum Lunas": ("UNPAID", None),
            "Sebagian": ("PARTIAL", None),
            "Lunas": ("PAID", None),
            "Dibatalkan": ("CANCELLED", None),
            "Jatuh Tempo": (None, True),
            "BELUM LUNAS": ("UNPAID", None),
            "SEBAGIAN": ("PARTIAL", None),
            "LUNAS": ("PAID", None),
            "JATUH TEMPO": (None, True),
        }
        st_val = self.cb_status.get()
        status, is_overdue = status_map.get(st_val, (None, None))

        party_cb = getattr(self, cfg["cb_party_attr"], None)
        party_name = party_cb.get() if party_cb else None
        party_id = None
        if party_name and party_name != cfg["party_all_opt"]:
            party_rec = next((p for p in self.party_list if p.get("name") == party_name), None)
            if party_rec:
                party_id = party_rec.get("id")

        filters = {
            "store_id": store_id,
            "start_date": st_date,
            "end_date": end_dt,
            "q": q,
            "status": status,
            "is_overdue": is_overdue,
        }
        party_id_key = "supplier_id" if cfg["mode"] == "AP" else "customer_id"
        if party_id is not None:
            filters[party_id_key] = party_id
        return filters

    def load_data(self, reset_page=True):
        cfg = self.CONFIG
        try:
            filters = self._get_active_filters()
        except ValueError as exc:
            messagebox.showwarning("Format Tanggal", str(exc), parent=self)
            return

        if reset_page:
            self.paginator.current_page = 1

        self._load_seq += 1
        req_seq = self._load_seq
        self.paginator.set_loading(True)

        page = self.paginator.current_page
        limit = 500 if self.paginator.current_page_size_str == "Semua" else self.paginator.page_size

        def _task():
            data = cfg["fetch_list"](**filters, page=page, limit=limit) or {}
            party_data = self.party_list if self.party_list else (cfg["fetch_party"]() or [])
            summary = api_client.get_accounting_summary(store_id=filters["store_id"]) or {}
            return data, party_data, summary

        def _on_done(result):
            if not self.winfo_exists() or req_seq != self._load_seq:
                return
            data, party_data, summary = result

            if isinstance(data, dict) and "items" in data:
                items = data.get("items", [])
                total_count = data.get("total_count", len(items))
            else:
                items = data if isinstance(data, list) else []
                total_count = len(items)

            setattr(self, cfg["list_attr"], items)
            if not self.party_list and party_data:
                self.party_list = party_data
                names = [cfg["party_all_opt"]] + [p["name"] for p in party_data if p.get("name")]
                getattr(self, cfg["cb_party_attr"]).configure(values=names)

            self.summary_data = summary

            summary_key = summary.get(cfg["summary_key"], {})
            self._last_total_count = total_count
            self._active_unpaid_count = summary_key.get("unpaid_count", 0)

            self.paginator.update_pagination(total_count)
            self._render_table()

        def _on_err(err):
            if not self.winfo_exists() or req_seq != self._load_seq:
                return
            self.paginator.set_loading(False)
            messagebox.showerror("Error", f"{cfg['load_error_msg']}: {err}", parent=self)

        run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self, channel=f"accounting_ledger:{cfg['mode']}:load")

    @staticmethod
    def _tempo_badge(status: str, days_left):
        if status == "PAID":
            return "Lunas"
        if days_left is not None:
            if days_left < 0:
                return f"Terlambat {abs(days_left)} hari"
            if days_left == 0:
                return "Hari Ini Jatuh Tempo"
            return f"{days_left} hari lagi"
        return "-"

    def _render_table(self):
        cfg = self.CONFIG
        for r in self.tree.get_children():
            self.tree.delete(r)

        records = getattr(self, cfg["list_attr"])
        eff_size = self.paginator.page_size if self.paginator.current_page_size_str != "Semua" else len(records)
        start_idx = (self.paginator.current_page - 1) * eff_size if self.paginator.current_page_size_str != "Semua" else 0

        for idx, rec in enumerate(records):
            cur_sts = rec.get("status", "UNPAID")
            tempo_badge = self._tempo_badge(cur_sts, rec.get("days_until_due"))

            self.tree.insert("", "end", iid=str(rec["id"]), values=(
                start_idx + idx + 1,
                rec.get(cfg["number_key"], "-"),
                format_ledger_date(rec.get(cfg["date_key"])),
                rec.get(cfg["party_key"], "-"),
                format_ledger_date(rec.get("due_date")),
                tempo_badge,
                format_rupiah(rec.get("total_amount", 0)),
                format_rupiah(rec.get("paid_amount", 0)),
                format_rupiah(rec.get("remaining_amount", 0)),
                _LEDGER_STATUS_LABELS.get(cur_sts, cur_sts),
                rec.get("created_by_name") or rec.get("created_by") or cfg["created_by_default"]
            ), tags=(get_zebra_tag(idx),))
        has_filter = bool(self.ent_search.get().strip() or self.cb_status.get() not in ("Semua", "SEMUA"))
        self.card_count.configure(
            text=f"Menampilkan {len(records)} dari {getattr(self, '_last_total_count', len(records))} {cfg['record_label']} ({getattr(self, '_active_unpaid_count', 0)} aktif)"
        )
        if hasattr(self.card_count.master, "_reflow_filters"):
            self.card_count.master.after_idle(self.card_count.master._reflow_filters)
        self._sync_selection_buttons()
        sync_tree_empty_state(
            self.tree,
            title="Tidak ada hasil" if has_filter else f"Belum ada data {cfg['record_label']}",
            subtitle="Ubah filter atau kata kunci pencarian." if has_filter else f"Data {cfg['record_label']} akan tampil di sini.",
            action_text="Reset Filter" if has_filter else None,
            on_action=self._reset_filters if has_filter else None,
        )

    def _get_selected(self):
        cfg = self.CONFIG
        sel = self.tree.selection()
        if not sel:
            messagebox.showinfo("Pilih Data", cfg["select_msg"], parent=self)
            return None
        rec_id = int(sel[0])
        return next((a for a in getattr(self, cfg["list_attr"]) if a["id"] == rec_id), None)

    def _view_selected_detail(self):
        rec = self._get_selected()
        if rec:
            self.CONFIG["detail_modal"](self, rec, on_refresh_callback=self.load_data)

    def _open_selected_pay_modal(self):
        cfg = self.CONFIG
        rec = self._get_selected()
        if not rec:
            return

        if rec.get("status") == "PAID" or _to_dec(rec.get("remaining_amount")) <= Decimal("0"):
            messagebox.showinfo("Sudah Lunas", cfg["paid_msg"].format(no=rec.get(cfg["number_key"]), label=cfg["record_label"]), parent=self)
            return

        InstallmentPaymentModal(self, rec, mode=cfg["mode"], on_success_callback=lambda res: self.load_data())

    @staticmethod
    def _fetch_all_for_export(cfg, filters):
        all_records = []
        page = 1
        while True:
            data = cfg["fetch_list"](**filters, page=page, limit=AccountingLedgerView.EXPORT_CHUNK_SIZE)
            if isinstance(data, dict) and "items" in data:
                chunk = data.get("items") or []
                total_count = data.get("total_count") or 0
            else:
                chunk = data if isinstance(data, list) else []
                total_count = len(chunk)

            all_records.extend(chunk)
            if not chunk or len(all_records) >= total_count:
                break
            page += 1
        return all_records

    def _export_to_excel(self):
        cfg = self.CONFIG
        try:
            filters = self._get_active_filters()
        except ValueError as exc:
            messagebox.showwarning("Format Tanggal", str(exc), parent=self)
            return

        file_path = filedialog.asksaveasfilename(
            defaultextension=".xlsx" if HAS_OPENPYXL else ".csv",
            filetypes=[("Excel File", "*.xlsx"), ("CSV File", "*.csv")] if HAS_OPENPYXL else [("CSV File", "*.csv")],
            initialfile=f"{cfg['export_filename']}_{now_wib().strftime('%Y%m%d_%H%M%S')}"
        )
        if not file_path:
            return

        def _task():
            records = self._fetch_all_for_export(cfg, filters)
            if not records:
                return 0

            if file_path.endswith(".xlsx") and HAS_OPENPYXL:
                openpyxl, *_ = load_openpyxl()
                wb = openpyxl.Workbook()
                ws = wb.active
                ws.title = cfg["export_sheet"]
                ws.append(cfg["export_headers"])
                for idx, rec in enumerate(records):
                    ws.append(sanitize_excel_row(cfg["excel_row"](rec, idx)))
                wb.save(file_path)
            else:
                export_records_to_csv(
                    file_path,
                    ["No"] + cfg["export_headers"][1:],
                    [cfg["excel_row"](rec, idx) for idx, rec in enumerate(records)],
                )
            return len(records)

        def _on_done(total_rows):
            if not self.winfo_exists():
                return
            if not total_rows:
                messagebox.showwarning("Peringatan", cfg["export_warn_msg"], parent=self)
                return
            messagebox.showinfo("Sukses", f"Data berhasil diekspor ({total_rows:,} baris) ke:\n{file_path}", parent=self)

        def _on_err(err):
            if self.winfo_exists():
                messagebox.showerror("Error", f"Gagal mengekspor data: {err}", parent=self)

        run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self, channel=f"accounting_ledger:{cfg['mode']}:load")