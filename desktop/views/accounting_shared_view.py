import tkinter as tk
from tkinter import ttk, messagebox, filedialog
import customtkinter as ctk
import csv
from datetime import datetime

try:
    import openpyxl
    HAS_OPENPYXL = True
except ImportError:
    openpyxl = None
    HAS_OPENPYXL = False

from desktop.styles import (
    BG_INPUT_FIELD,
    BG_MAIN,
    BG_MODAL_HEADER,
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
    attach_focus_lifecycle,
    center_window,
    format_rupiah,
    get_zebra_tag,
    setup_treeview_zebra_striping,
)
from desktop.design_system import FONT_CAPTION, FONT_EMPHASIS, FONT_LABEL, FONT_SECTION, FONT_SUB_SECTION
from desktop.spacing import SP_0, SP_2, SP_4, SP_6, SP_8, SP_10, SP_12, SP_16
from desktop.api_client import api_client, run_in_background
from desktop.config import client_config
from desktop.views.datepicker_modal import DatePickerModal
from desktop.views.pagination_helper import TablePaginator
from desktop.views.button_helper import (
    create_btn_primary, create_btn_success, create_btn_secondary, create_btn_outline
)
from desktop.views.view_mixins import KPICardMixin
from desktop.views.modal_helper import setup_modal_window
from desktop.views.accounting_installment_modal import InstallmentPaymentModal


class AccountingLedgerDetailModal(tk.Toplevel):
    """Base Modal Rincian Utang/Piutang + histori cicilan; teks & kolom dari CONFIG."""
    CONFIG = {}

    def __init__(self, parent, data: dict, on_refresh_callback=None):
        super().__init__(parent)
        cfg = self.CONFIG
        self.data = data
        self.on_refresh_callback = on_refresh_callback
        setup_modal_window(
            self, parent, width=980, height=620,
            title=f"{cfg['modal_title_prefix']} {data.get(cfg['number_key'], '-')}"
        )

        self._build_ui()

    def _build_ui(self):
        cfg = self.CONFIG

        header = tk.Frame(self, bg=BG_MODAL_HEADER, padx=SP_16, pady=SP_12)
        header.pack(fill="x", side="top")
        tk.Label(header, text=cfg["header_title"], font=FONT_SECTION, fg=COLOR_CYAN, bg=BG_MODAL_HEADER).pack(side="left")
        tk.Label(
            header, text=f"No. {self.data.get(cfg['number_key'], '-')}",
            font=FONT_EMPHASIS, fg=TEXT_ON_DARK, bg=BG_SIDEBAR_HOVER,
            padx=SP_10, pady=SP_4, relief="solid", bd=1
        ).pack(side="right")

        bottom_bar = tk.Frame(self, bg=BG_MAIN, padx=SP_16, pady=SP_12)
        bottom_bar.pack(fill="x", side="bottom")
        create_btn_secondary(bottom_bar, text="Tutup Rincian", command=self.destroy, padx=SP_16, pady=SP_6).pack(side="right")
        if self.data.get("status") != "PAID" and float(self.data.get("remaining_amount") or 0) > 0:
            create_btn_success(
                bottom_bar, text=cfg["pay_btn_text"],
                command=self._open_pay_modal, padx=SP_16, pady=SP_6
            ).pack(side="right", padx=(SP_0, SP_10))

        main_frame = tk.Frame(self, bg=BG_MAIN, padx=SP_16, pady=SP_12)
        main_frame.pack(fill="both", expand=True)

        meta_card = ctk.CTkFrame(main_frame, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        meta_card.pack(fill="x", pady=(SP_0, SP_10))
        grid = tk.Frame(meta_card, bg=BG_SURFACE_CARD, padx=SP_16, pady=SP_12)
        grid.pack(fill="x")
        grid.columnconfigure(1, weight=1)
        grid.columnconfigure(3, weight=1)

        tot_amt = float(self.data.get("total_amount", 0))
        paid_amt = float(self.data.get("paid_amount", 0))
        rem_amt = float(self.data.get("remaining_amount", 0))
        sts_val = self.data.get("status", "-")
        sts_color = COLOR_GREEN if sts_val == "PAID" else (COLOR_YELLOW if sts_val == "PARTIAL" else COLOR_RED)

        # Row 0: Party & Status
        tk.Label(grid, text=cfg["party_label"], font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).grid(row=0, column=0, sticky="w", pady=SP_2)
        tk.Label(grid, text=self.data.get(cfg["party_key"], "-"), font=FONT_EMPHASIS, fg=COLOR_PRIMARY, bg=BG_SURFACE_CARD).grid(row=0, column=1, sticky="w", padx=(SP_6, SP_12), pady=SP_2)
        tk.Label(grid, text=cfg["status_label"], font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).grid(row=0, column=2, sticky="w", pady=SP_2)
        tk.Label(grid, text=sts_val, font=FONT_EMPHASIS, fg=sts_color, bg=BG_SURFACE_CARD).grid(row=0, column=3, sticky="w", padx=(SP_6, SP_0), pady=SP_2)

        # Row 1: Invoice Date & Due Date
        tk.Label(grid, text=cfg["date_label"], font=FONT_CAPTION, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).grid(row=1, column=0, sticky="w", pady=SP_2)
        tk.Label(grid, text=str(self.data.get(cfg["date_key"], "-")), font=FONT_CAPTION, fg=TEXT_PRIMARY, bg=BG_SURFACE_CARD).grid(row=1, column=1, sticky="w", padx=(SP_6, SP_12), pady=SP_2)
        tk.Label(grid, text="Jatuh Tempo:", font=FONT_CAPTION, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).grid(row=1, column=2, sticky="w", pady=SP_2)
        tk.Label(grid, text=str(self.data.get("due_date", "-")), font=FONT_LABEL, fg=TEXT_PRIMARY, bg=BG_SURFACE_CARD).grid(row=1, column=3, sticky="w", padx=(SP_6, SP_0), pady=SP_2)

        # Row 2: Total & Paid
        tk.Label(grid, text=cfg["total_label"], font=FONT_CAPTION, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).grid(row=2, column=0, sticky="w", pady=SP_2)
        tk.Label(grid, text=format_rupiah(tot_amt), font=FONT_LABEL, fg=TEXT_PRIMARY, bg=BG_SURFACE_CARD).grid(row=2, column=1, sticky="w", padx=(SP_6, SP_12), pady=SP_2)
        tk.Label(grid, text=cfg["paid_label"], font=FONT_CAPTION, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).grid(row=2, column=2, sticky="w", pady=SP_2)
        tk.Label(grid, text=format_rupiah(paid_amt), font=FONT_LABEL, fg=COLOR_GREEN, bg=BG_SURFACE_CARD).grid(row=2, column=3, sticky="w", padx=(SP_6, SP_0), pady=SP_2)

        # Row 3: Retur, Denda, Diskon, & Sisa
        ret_amt = float(self.data.get("return_deduction_amount", 0))
        pen_amt = float(self.data.get("penalty_amount", 0))
        disc_amt = float(self.data.get("discount_amount", 0))
        row_idx = 3
        if ret_amt > 0:
            tk.Label(grid, text="Potongan Retur:", font=FONT_CAPTION, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).grid(row=row_idx, column=0, sticky="w", pady=SP_2)
            tk.Label(grid, text=format_rupiah(ret_amt), font=FONT_LABEL, fg=COLOR_YELLOW, bg=BG_SURFACE_CARD).grid(row=row_idx, column=1, sticky="w", padx=(SP_6, SP_12), pady=SP_2)
            row_idx += 1

        if pen_amt > 0 or disc_amt > 0:
            c_idx = 0
            if pen_amt > 0:
                tk.Label(grid, text="Denda Keterlambatan:", font=FONT_CAPTION, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).grid(row=row_idx, column=c_idx, sticky="w", pady=SP_2)
                tk.Label(grid, text=format_rupiah(pen_amt), font=FONT_LABEL, fg=COLOR_RED, bg=BG_SURFACE_CARD).grid(row=row_idx, column=c_idx + 1, sticky="w", padx=(SP_6, SP_12), pady=SP_2)
                c_idx += 2
            if disc_amt > 0:
                tk.Label(grid, text="Potongan / Diskon:", font=FONT_CAPTION, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).grid(row=row_idx, column=c_idx, sticky="w", pady=SP_2)
                tk.Label(grid, text=format_rupiah(disc_amt), font=FONT_LABEL, fg=COLOR_YELLOW, bg=BG_SURFACE_CARD).grid(row=row_idx, column=c_idx + 1, sticky="w", padx=(SP_6, SP_12), pady=SP_2)
            row_idx += 1

        tk.Label(grid, text="Sisa Tagihan:", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).grid(row=row_idx, column=0, sticky="w", pady=SP_2)
        tk.Label(grid, text=format_rupiah(rem_amt), font=FONT_SUB_SECTION, fg=COLOR_RED if rem_amt > 0 else COLOR_GREEN, bg=BG_SURFACE_CARD).grid(row=row_idx, column=1, sticky="w", padx=(SP_6, SP_12), pady=SP_2)
        tk.Label(grid, text="Catatan:", font=FONT_CAPTION, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).grid(row=row_idx, column=2, sticky="w", pady=SP_2)
        tk.Label(grid, text=self.data.get("notes", "-"), font=(FONT_NAME, 9, "italic"), fg=TEXT_MUTED, bg=BG_SURFACE_CARD).grid(row=row_idx, column=3, sticky="w", padx=(SP_6, SP_0), pady=SP_2)

        tk.Label(main_frame, text=cfg["hist_label"], font=FONT_EMPHASIS, fg=TEXT_PRIMARY, bg=BG_MAIN).pack(anchor="w", pady=(SP_4, SP_4))

        tbl_card = ctk.CTkFrame(main_frame, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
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
        if not installments:
            self.tree_inst.insert("", "end", values=cfg["hist_empty_values"])
            return

        for idx, it in enumerate(installments):
            values = tuple(extractor(it, idx) for _, extractor in cfg["hist_fields"])
            self.tree_inst.insert("", "end", values=values, tags=(get_zebra_tag(idx),))

    def _open_pay_modal(self):
        def _on_success(res):
            self.destroy()
            if self.on_refresh_callback:
                self.on_refresh_callback()

        InstallmentPaymentModal(self, self.data, mode=self.CONFIG["mode"], on_success_callback=_on_success)


class AccountingLedgerView(KPICardMixin, tk.Frame):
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

        self._build_ui()



    def _build_ui(self):
        cfg = self.CONFIG

        top_container = tk.Frame(self, bg=BG_MAIN, padx=SP_16, pady=SP_4)
        top_container.pack(fill="x", side="top", pady=(SP_2, SP_2))

        title_box = tk.Frame(top_container, bg=BG_MAIN)
        title_box.pack(side="left", fill="y")
        tk.Label(title_box, text=cfg["title"], font=(FONT_NAME, 12, "bold"), fg=COLOR_PRIMARY, bg=BG_MAIN).pack(anchor="w")
        tk.Label(title_box, text=cfg["subtitle"], font=FONT_CAPTION, fg=TEXT_MUTED, bg=BG_MAIN).pack(anchor="w")

        cards_frame = tk.Frame(top_container, bg=BG_MAIN)
        cards_frame.pack(side="right")
        self.card_overdue = self._create_kpi_card(cards_frame, cfg["kpi_overdue_title"], "Rp 0", COLOR_RED)
        self.card_unpaid = self._create_kpi_card(cards_frame, cfg["kpi_unpaid_title"], "Rp 0", COLOR_YELLOW)
        self.card_count = self._create_kpi_card(cards_frame, cfg["kpi_count_title"], cfg["kpi_count_zero"], COLOR_CYAN)

        flt_card = ctk.CTkFrame(self, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        flt_card.pack(fill="x", padx=SP_16, pady=(SP_0, SP_6))
        flt_bar = tk.Frame(flt_card, bg=BG_SURFACE_CARD, padx=SP_12, pady=SP_6)
        flt_bar.pack(fill="x")

        # Baris 1 Filter: Status, Supplier/Customer, & Cari
        r1 = tk.Frame(flt_bar, bg=BG_SURFACE_CARD)
        r1.pack(fill="x", pady=(0, 4))

        tk.Label(r1, text="Status:", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left")
        self.cb_status = ttk.Combobox(r1, values=["SEMUA", "BELUM LUNAS", "SEBAGIAN", "LUNAS", "JATUH TEMPO"], state="readonly", width=13)
        self.cb_status.current(0)
        self.cb_status.pack(side="left", padx=(SP_4, SP_12), ipady=2)
        self.cb_status.bind("<<ComboboxSelected>>", lambda e: self.load_data())

        tk.Label(r1, text=cfg["party_filter_label"], font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left")
        cb_party = ttk.Combobox(r1, values=[cfg["party_all_opt"]], state="readonly", width=22)
        cb_party.current(0)
        setattr(self, cfg["cb_party_attr"], cb_party)
        cb_party.pack(side="left", padx=(SP_4, SP_12), ipady=2)
        cb_party.bind("<<ComboboxSelected>>", lambda e: self.load_data())

        tk.Label(r1, text="Cari:", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left")
        self.ent_search = ctk.CTkEntry(
            r1, font=(FONT_NAME, 9), fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY,
            placeholder_text="No. Bukti / Keterangan...", placeholder_text_color=TEXT_MUTED,
            border_color=BORDER_DEFAULT, border_width=1, corner_radius=4, height=28, width=180
        )
        self.ent_search.pack(side="left", padx=(SP_4, SP_8))
        self.ent_search.bind("<Return>", lambda e: self.load_data())
        attach_focus_lifecycle(self.ent_search)

        # Baris 2 Filter: Periode Tanggal, Terapkan, & Reset
        r2 = tk.Frame(flt_bar, bg=BG_SURFACE_CARD)
        r2.pack(fill="x")

        tk.Label(r2, text="Dari:", font=FONT_CAPTION, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left")
        self.ent_start_date = ctk.CTkEntry(
            r2, font=(FONT_NAME, 9), fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY,
            border_color=BORDER_DEFAULT, border_width=1, corner_radius=4, height=28, width=95, justify="center"
        )
        self.ent_start_date.pack(side="left", padx=(SP_2, SP_2))
        attach_focus_lifecycle(self.ent_start_date)
        create_btn_outline(r2, text="Pilih Tgl", size="sm", command=lambda: DatePickerModal(self, self.ent_start_date, self.ent_start_date.get(), title=cfg["date_picker_start"], companion_entry=self.ent_end_date)).pack(side="left", padx=(SP_0, SP_6))

        tk.Label(r2, text="s/d:", font=FONT_CAPTION, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left")
        self.ent_end_date = ctk.CTkEntry(
            r2, font=(FONT_NAME, 9), fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY,
            border_color=BORDER_DEFAULT, border_width=1, corner_radius=4, height=28, width=95, justify="center"
        )
        self.ent_end_date.pack(side="left", padx=(SP_2, SP_2))
        attach_focus_lifecycle(self.ent_end_date)
        create_btn_outline(r2, text="Pilih Tgl", size="sm", command=lambda: DatePickerModal(self, self.ent_end_date, self.ent_end_date.get(), title=cfg["date_picker_end"], companion_entry=self.ent_start_date)).pack(side="left", padx=(SP_0, SP_10))

        create_btn_primary(r2, text="Terapkan", size="sm", command=self.load_data).pack(side="left", padx=(SP_0, SP_6))
        create_btn_secondary(r2, text="↺ Reset", size="sm", command=self._reset_filters).pack(side="left")

        # Bottom Action Bar
        bottom_frame = tk.Frame(self, bg=BG_MAIN, padx=SP_16, pady=SP_4)
        bottom_frame.pack(fill="x", side="bottom", pady=(SP_0, SP_6))

        self.btn_pay = create_btn_success(bottom_frame, text=cfg["btn_pay_text"], command=self._open_selected_pay_modal, size="sm")
        self.btn_pay.pack(side="left", padx=(SP_0, SP_8))
        self.btn_detail = create_btn_primary(bottom_frame, text=cfg["btn_detail_text"], command=self._view_selected_detail, size="sm")
        self.btn_detail.pack(side="left", padx=(SP_0, SP_8))
        self.btn_export = create_btn_outline(bottom_frame, text="Export Excel", command=self._export_to_excel, size="sm")
        self.btn_export.pack(side="left")

        # Table Card & Paginator
        tbl_card = ctk.CTkFrame(self, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        tbl_card.pack(fill="both", expand=True, padx=SP_16, pady=(SP_0, SP_4))

        self.paginator = TablePaginator(tbl_card, lambda: self.load_data(reset_page=False), page_size=25, bg=BG_SURFACE_CARD, fg=TEXT_PRIMARY)
        self.paginator.pack(fill="x", side="bottom", padx=SP_10, pady=(SP_0, SP_6))

        tree_box = tk.Frame(tbl_card, bg=BG_SURFACE_CARD)
        tree_box.pack(fill="both", expand=True, padx=SP_10, pady=(SP_8, SP_2))

        cols = tuple(k for k, *_ in cfg["tree_columns"])
        self.tree = ttk.Treeview(tree_box, columns=cols, show="headings", height=10)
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
        self.tree.bind("<Double-1>", lambda e: self._view_selected_detail())

    def _reset_filters(self):
        cfg = self.CONFIG
        self.cb_status.set("SEMUA")
        getattr(self, cfg["cb_party_attr"]).set(cfg["party_all_opt"])
        self.ent_search.delete(0, "end")
        self.ent_start_date.delete(0, "end")
        self.ent_end_date.delete(0, "end")
        self.load_data()

    def _get_active_filters(self):
        cfg = self.CONFIG
        store_id = client_config.get("store_id", 1)
        st_date = self.ent_start_date.get().strip() or None
        end_dt = self.ent_end_date.get().strip() or None
        q = self.ent_search.get().strip() or None

        status_map = {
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
        if reset_page:
            self.paginator.current_page = 1

        self.paginator.set_loading(True)

        filters = self._get_active_filters()
        page = self.paginator.current_page
        limit = None if self.paginator.current_page_size_str == "Semua" else self.paginator.page_size

        def _task():
            data = cfg["fetch_list"](**filters, page=page, limit=limit) or {}
            party_data = self.party_list if self.party_list else (cfg["fetch_party"]() or [])
            summary = api_client.get_accounting_summary(store_id=filters["store_id"]) or {}
            return data, party_data, summary

        def _on_done(result):
            if not self.winfo_exists():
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
            self.card_overdue.configure(text=format_rupiah(summary_key.get("overdue_remaining", 0)))
            self.card_unpaid.configure(text=format_rupiah(summary_key.get("total_remaining", 0)))
            self.card_count.configure(text=cfg["kpi_count_fmt"].format(n=summary_key.get("unpaid_count", 0)))

            self.paginator.update_pagination(total_count)
            self._render_table()

        def _on_err(err):
            if self.winfo_exists():
                self.paginator.set_loading(False)
                messagebox.showerror("Error", f"{cfg['load_error_msg']}: {err}", parent=self)

        run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)

    @staticmethod
    def _tempo_badge(status: str, days_left):
        if status == "PAID":
            return "LUNAS"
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
                str(rec.get(cfg["date_key"], "-")),
                rec.get(cfg["party_key"], "-"),
                str(rec.get("due_date", "-")),
                tempo_badge,
                format_rupiah(rec.get("total_amount", 0)),
                format_rupiah(rec.get("paid_amount", 0)),
                format_rupiah(rec.get("remaining_amount", 0)),
                cur_sts,
                rec.get("created_by_name") or rec.get("created_by") or cfg["created_by_default"]
            ), tags=(get_zebra_tag(idx),))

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

        if rec.get("status") == "PAID" or float(rec.get("remaining_amount") or 0) <= 0:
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

        file_path = filedialog.asksaveasfilename(
            defaultextension=".xlsx" if HAS_OPENPYXL else ".csv",
            filetypes=[("Excel File", "*.xlsx"), ("CSV File", "*.csv")] if HAS_OPENPYXL else [("CSV File", "*.csv")],
            initialfile=f"{cfg['export_filename']}_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
        )
        if not file_path:
            return

        filters = self._get_active_filters()

        def _task():
            records = self._fetch_all_for_export(cfg, filters)
            if not records:
                return 0

            if file_path.endswith(".xlsx") and HAS_OPENPYXL:
                wb = openpyxl.Workbook()
                ws = wb.active
                ws.title = cfg["export_sheet"]
                ws.append(cfg["export_headers"])
                for idx, rec in enumerate(records):
                    ws.append(cfg["excel_row"](rec, idx))
                wb.save(file_path)
            else:
                with open(file_path, "w", newline="", encoding="utf-8") as f:
                    writer = csv.writer(f)
                    writer.writerow(["No"] + cfg["export_headers"][1:])
                    for idx, rec in enumerate(records):
                        writer.writerow(cfg["excel_row"](rec, idx))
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

        run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)