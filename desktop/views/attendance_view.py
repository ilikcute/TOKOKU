"""
⚡ TAMPILAN LAYAR UTAMA ABSENSI KARYAWAN & SCAN ID CARD QR CODE
=============================================================================
Menyediakan fitur absensi ritel terintegrasi:
- Area Scan Cepat ID Card QR Code Karyawan (Auto Clock-In & Clock-Out)
- Real-time Visual Status Feedback Card (Hijau: Masuk, Biru: Pulang, Kuning: Lengkap)
- Pintasan langsung ke modul Cetak ID Card ISO/KTP & Foto 6x8 (employee_id_card)
- Input / Koreksi Absensi Manual oleh Supervisor & Admin
- Monitoring & Riwayat Kehadiran Karyawan Toko dengan Treeview Zebra Striping
=============================================================================
"""

import tkinter as tk
from tkinter import ttk, messagebox
from typing import List, Optional, Dict, Any
import customtkinter as ctk

from desktop.styles import (
    BG_MAIN,
    BG_SURFACE_CARD,
    BG_INPUT_FIELD,
    BG_INPUT_MUTED,
    BG_SUCCESS,
    BG_INFO,
    BG_WARNING_LIGHT,
    BG_ERROR,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
    TEXT_MUTED,
    BORDER_DEFAULT,
    COLOR_BLUE,
    COLOR_PRIMARY,
    COLOR_CYAN,
    COLOR_SUCCESS,
    COLOR_DANGER,
    COLOR_WARNING,
    FONT_NAME,
    FONT_SUB_SECTION,
    scale_dpi,
    setup_treeview_zebra_striping,
    get_zebra_tag,
    attach_focus_lifecycle,
)
from desktop.spacing import SP_4, SP_8, SP_12, SP_16
from desktop.design_system import (
    build_action_toolbar, build_page_container, build_toolbar, build_tree_card,
    create_combobox_input, create_text_input, fit_modal_height,
    ds_filter_label, ds_filter_combobox, ds_search_entry, ds_filter_button,
    make_toolbar_button, pack_filter_control,
)
from desktop.api_client import api_client, non_blocking_busy, run_in_background, ForbiddenError
from desktop.config import client_config
from desktop.locale_id import today_wib
from desktop.logger import get_logger
from desktop.views.button_helper import (
    create_btn_secondary, create_btn_primary, create_btn_edit, create_btn_datepicker
)
from desktop.views.pagination_helper import TablePaginator
from desktop.views.modal_helper import StandardModal
from desktop.styles import FONT_LABEL, FONT_MICRO, FONT_SMALL
from desktop.views.table_helper import sync_tree_empty_state, show_tree_loading

logger = get_logger("tokoku.gui.attendance")

ATTENDANCE_STATUS_META = {
    "PRESENT": ("Tepat Waktu", "status_present"),
    "LATE": ("Terlambat", "status_late"),
    "HALF_DAY": ("Setengah Hari", "status_late"),
    "OVERTIME": ("Lembur", "status_overtime"),
    "LEAVE": ("Cuti Resmi", "status_leave"),
    "PERMIT": ("Izin Resmi", "status_leave"),
    "SICK": ("Sakit Resmi", "status_leave"),
    "ABSENT": ("Alfa / Mangkir", "status_absent"),
}

MANUAL_STATUS_OPTIONS = [
    ("PRESENT", "PRESENT (Hadir Tepat Waktu)"),
    ("LATE", "LATE (Terlambat)"),
    ("HALF_DAY", "HALF_DAY (Setengah Hari)"),
    ("OVERTIME", "OVERTIME (Lembur)"),
    ("LEAVE", "LEAVE (Cuti Resmi)"),
    ("PERMIT", "PERMIT (Izin Resmi)"),
    ("SICK", "SICK (Sakit)"),
    ("ABSENT", "ABSENT (Alfa / Mangkir)"),
]


class ManualAttendanceModal(StandardModal):
    """Modal Input / Koreksi Absensi Manual oleh Supervisor & Admin."""

    def __init__(self, parent, stores: List[Dict[str, Any]], users: List[Dict[str, Any]], prefill: Optional[Dict[str, Any]] = None, on_success=None):
        self.stores = list(stores or [])
        self.users = [u for u in (users or []) if u.get("is_active", True)]
        self.prefill = dict(prefill or {})
        self.on_success = on_success
        super().__init__(
            parent,
            title="Input / Koreksi Absensi Manual",
            subtitle="Catat kehadiran atau perbaiki jam masuk/pulang staf yang lupa scan ID Card.",
            icon_symbol="",
            width=580,
            height=470,
            resizable=False,
            scrollable=False,
        )
        self._build_body()
        self._build_footer()
        fit_modal_height(self, self._body_frame, parent)

    def _build_body(self):
        in_f = tk.Frame(self.card_container, bg=BG_SURFACE_CARD, padx=scale_dpi(SP_16), pady=scale_dpi(SP_16))
        in_f.pack(fill="both", expand=True)
        self._body_frame = in_f

        # 1. Karyawan
        tk.Label(in_f, text="Karyawan", font=FONT_LABEL, fg=TEXT_PRIMARY, bg=BG_SURFACE_CARD, anchor="w").pack(fill="x", pady=(0, scale_dpi(SP_4)))
        user_vals = [f"{u.get('id')} - {u.get('full_name')} ({u.get('display_nik') or u.get('nik') or '-'})" for u in self.users]
        u_wrap, self.cb_user = create_combobox_input(in_f, values=user_vals, state="readonly", bg=BG_SURFACE_CARD)
        if user_vals:
            pref_uid = self.prefill.get("user_id")
            idx = next((i for i, u in enumerate(self.users) if u.get("id") == pref_uid), 0)
            self.cb_user.current(idx)
        u_wrap.pack(fill="x", pady=(0, scale_dpi(SP_12)))

        # 2. Toko
        tk.Label(in_f, text="Toko / Cabang", font=FONT_LABEL, fg=TEXT_PRIMARY, bg=BG_SURFACE_CARD, anchor="w").pack(fill="x", pady=(0, scale_dpi(SP_4)))
        store_vals = [f"{s.get('id')} - {s.get('name')}" for s in self.stores] or ["1 - Default Store"]
        s_wrap, self.cb_store = create_combobox_input(in_f, values=store_vals, state="readonly", bg=BG_SURFACE_CARD)
        pref_sid = self.prefill.get("store_id") or client_config.get("store_id", 1)
        s_idx = next((i for i, s in enumerate(self.stores) if s.get("id") == pref_sid), 0)
        self.cb_store.current(s_idx if self.stores else 0)
        s_wrap.pack(fill="x", pady=(0, scale_dpi(SP_12)))

        # 3. Tanggal & Status (2 kolom)
        grid_ds = tk.Frame(in_f, bg=BG_SURFACE_CARD)
        grid_ds.pack(fill="x", pady=(0, scale_dpi(SP_12)))
        grid_ds.columnconfigure(0, weight=1, uniform="col")
        grid_ds.columnconfigure(1, weight=1, uniform="col")

        c_date = tk.Frame(grid_ds, bg=BG_SURFACE_CARD)
        c_date.grid(row=0, column=0, sticky="ew", padx=(0, scale_dpi(SP_8)))
        tk.Label(c_date, text="Tanggal", font=FONT_LABEL, fg=TEXT_PRIMARY, bg=BG_SURFACE_CARD, anchor="w").pack(fill="x", pady=(0, scale_dpi(SP_4)))
        d_row = tk.Frame(c_date, bg=BG_SURFACE_CARD)
        d_row.pack(fill="x")
        d_wrap, self.ent_date = create_text_input(d_row)
        self.ent_date.insert(0, str(self.prefill.get("attendance_date") or today_wib()))
        d_wrap.pack(side="left", fill="x", expand=True, padx=(0, scale_dpi(SP_4)))
        create_btn_datepicker(d_row, target_entry=self.ent_date, size="md", parent_modal=self).pack(side="left")

        c_st = tk.Frame(grid_ds, bg=BG_SURFACE_CARD)
        c_st.grid(row=0, column=1, sticky="ew", padx=(scale_dpi(SP_8), 0))
        tk.Label(c_st, text="Status", font=FONT_LABEL, fg=TEXT_PRIMARY, bg=BG_SURFACE_CARD, anchor="w").pack(fill="x", pady=(0, scale_dpi(SP_4)))
        st_labels = [lbl for _, lbl in MANUAL_STATUS_OPTIONS]
        st_wrap, self.cb_status = create_combobox_input(c_st, values=st_labels, state="readonly", bg=BG_SURFACE_CARD)
        pref_st = str(self.prefill.get("status") or "PRESENT").upper()
        st_idx = next((i for i, (code, _) in enumerate(MANUAL_STATUS_OPTIONS) if code == pref_st), 0)
        self.cb_status.current(st_idx)
        st_wrap.pack(fill="x")

        # 4. Jam Masuk & Pulang (2 kolom)
        grid_tm = tk.Frame(in_f, bg=BG_SURFACE_CARD)
        grid_tm.pack(fill="x", pady=(0, scale_dpi(SP_12)))
        grid_tm.columnconfigure(0, weight=1, uniform="col")
        grid_tm.columnconfigure(1, weight=1, uniform="col")

        c_in = tk.Frame(grid_tm, bg=BG_SURFACE_CARD)
        c_in.grid(row=0, column=0, sticky="ew", padx=(0, scale_dpi(SP_8)))
        tk.Label(c_in, text="Jam Masuk (HH:MM:SS)", font=FONT_LABEL, fg=TEXT_PRIMARY, bg=BG_SURFACE_CARD, anchor="w").pack(fill="x", pady=(0, scale_dpi(SP_4)))
        in_wrap, self.ent_in = create_text_input(c_in)
        pref_in = str(self.prefill.get("check_in_time") or "")
        if "T" in pref_in:
            self.ent_in.insert(0, pref_in.split("T")[1][:8])
        elif len(pref_in) >= 19:
            self.ent_in.insert(0, pref_in[11:19])
        in_wrap.pack(fill="x")

        c_out = tk.Frame(grid_tm, bg=BG_SURFACE_CARD)
        c_out.grid(row=0, column=1, sticky="ew", padx=(scale_dpi(SP_8), 0))
        tk.Label(c_out, text="Jam Pulang (HH:MM:SS)", font=FONT_LABEL, fg=TEXT_PRIMARY, bg=BG_SURFACE_CARD, anchor="w").pack(fill="x", pady=(0, scale_dpi(SP_4)))
        out_wrap, self.ent_out = create_text_input(c_out)
        pref_out = str(self.prefill.get("check_out_time") or "")
        if "T" in pref_out:
            self.ent_out.insert(0, pref_out.split("T")[1][:8])
        elif len(pref_out) >= 19:
            self.ent_out.insert(0, pref_out[11:19])
        out_wrap.pack(fill="x")

        # 5. Catatan / Alasan Koreksi
        tk.Label(in_f, text="Alasan / Catatan", font=FONT_LABEL, fg=TEXT_PRIMARY, bg=BG_SURFACE_CARD, anchor="w").pack(fill="x", pady=(0, scale_dpi(SP_4)))
        n_wrap, self.ent_notes = create_text_input(in_f)
        if self.prefill.get("notes"):
            self.ent_notes.insert(0, str(self.prefill["notes"]))
        n_wrap.pack(fill="x")

    def _build_footer(self):
        create_btn_primary(self.bottom_bar, text="Simpan Absensi", command=self._save, size="sm").pack(side="right")

    def _save(self):
        u_val = self.cb_user.get()
        if not u_val or " - " not in u_val:
            messagebox.showwarning("Validasi", "Pilih karyawan terlebih dahulu.", parent=self)
            return
        user_id = int(u_val.split(" - ")[0])
        s_val = self.cb_store.get()
        store_id = int(s_val.split(" - ")[0]) if (" - " in s_val and s_val.split(" - ")[0].isdigit()) else 1

        st_idx = self.cb_status.current()
        status_code = MANUAL_STATUS_OPTIONS[st_idx][0] if 0 <= st_idx < len(MANUAL_STATUS_OPTIONS) else "PRESENT"

        payload = {
            "user_id": user_id,
            "store_id": store_id,
            "attendance_date": self.ent_date.get().strip(),
            "status": status_code,
            "check_in_time": self.ent_in.get().strip() or None,
            "check_out_time": self.ent_out.get().strip() or None,
            "notes": self.ent_notes.get().strip() or None,
        }

        def _work():
            return api_client.record_manual_attendance(payload)

        def _done(res):
            if not self.winfo_exists():
                return
            messagebox.showinfo("Berhasil", "Data absensi manual berhasil disimpan.", parent=self)
            self.close_modal()
            if self.on_success:
                self.on_success()

        run_in_background(
            _work,
            on_done=_done,
            on_error=lambda e: messagebox.showerror("Gagal", str(e), parent=self) if self.winfo_exists() else None,
            root=self,
        )


class AttendanceView(tk.Frame):
    """
    Tampilan Layar Utama Absensi Karyawan & Scan ID Card QR Code.
    Terbuka langsung di dalam Kanvas Utama MainWindow.
    """

    def __init__(self, parent, main_window):
        super().__init__(parent, bg=BG_MAIN)
        self.main_window = main_window

        self.stores_data = []
        self.users_data = []
        self.raw_attendances = []

        self._build_ui()
        self._load_metadata()

    def focus_scanner(self):
        """Memfokuskan kursor langsung ke kotak input scanner QR Code (Shortcut F2)."""
        if hasattr(self, "ent_scan") and self.ent_scan.winfo_exists():
            self.ent_scan.focus_set()
            self.ent_scan.select_range(0, 'end')

    def load_data(self):
        """Loader standar yang dipanggil otomatis saat tab aktif."""
        show_tree_loading(self.tree)
        self._fetch_summary()
        self._fetch_history()

    def _build_ui(self):
        container = build_page_container(self)

        # 1. Unified Control Toolbar Card
        unified_card, u_inner = build_toolbar(container)

        # Row 1: Judul Modul
        r1 = tk.Frame(u_inner, bg=BG_SURFACE_CARD)
        r1.pack(fill="x", pady=(0, scale_dpi(SP_8)))

        tk.Label(
            r1, text="Absensi Karyawan & Scan ID Card QR Code",
            font=FONT_SUB_SECTION, fg=TEXT_PRIMARY, bg=BG_SURFACE_CARD
        ).pack(side="left")

        action_bar, grp_primary, _grp_sel, grp_data = build_action_toolbar(u_inner)

        make_toolbar_button(
            grp_primary, create_btn_primary, text="Cetak ID Card QR", command=self._open_id_card_dialog, size="md"
        )
        make_toolbar_button(
            grp_data, create_btn_secondary, text="Input / Koreksi Manual", command=self._open_manual_dialog, size="md", gap=0
        )
        self._action_bar = action_bar
        self._toolbar_groups = (grp_primary, _grp_sel, grp_data)

        # Row 2: Kontrol Filter Toko, Tanggal, Pencarian, & Ringkasan Hari Ini
        r2 = tk.Frame(u_inner, bg=BG_SURFACE_CARD)
        r2.pack(fill="x")

        ds_filter_label(r2, text="Toko / Cabang:").pack(side="left", padx=(2, SP_4))
        self.cb_store = pack_filter_control(
            r2, ds_filter_combobox, width=22,
            command=lambda _: self.load_data(),
            width_px=210,
        )

        ds_filter_label(r2, text="Tanggal:").pack(side="left", padx=(0, SP_4))
        self.ent_date = pack_filter_control(
            r2, ds_search_entry, width=12, font=FONT_SMALL, placeholder_text="YYYY-MM-DD",
            width_px=115,
        )
        self.ent_date.insert(0, str(today_wib()))

        ds_filter_label(r2, text="Cari Staf:").pack(side="left", padx=(0, SP_4))
        self.ent_search = pack_filter_control(
            r2, ds_search_entry, placeholder_text="Nama / NIK / ID...", width=160,
            command=lambda: self._fetch_history(),
            width_px=175,
        )

        pack_filter_control(r2, ds_filter_button, text="Tampilkan", style="secondary", command=self.load_data, gap=SP_8)
        pack_filter_control(r2, ds_filter_button, text="Hari Ini", style="secondary", command=self._reset_to_today, gap=0)

        self.lbl_kpi_summary = tk.Label(
            r2, text="Hadir: 0 | Pulang: 0 | Terlambat: 0 | Cuti/Izin: 0 | Belum: 0",
            font=FONT_LABEL, fg=COLOR_PRIMARY, bg=BG_SURFACE_CARD
        )
        self.lbl_kpi_summary.pack(side="right", padx=0)

        # 2. PROMINENT SCANNER KIOSK CARD
        kiosk_card = ctk.CTkFrame(container, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        kiosk_card.pack(fill="x", pady=(0, SP_4))

        kiosk_inner = tk.Frame(kiosk_card, bg=BG_SURFACE_CARD, padx=SP_12, pady=SP_8)
        kiosk_inner.pack(fill="x")

        scan_left = tk.Frame(kiosk_inner, bg=BG_SURFACE_CARD)
        scan_left.pack(side="left", fill="both", expand=True, padx=(0, SP_12))

        tk.Label(
            scan_left, text="Scan ID Card Karyawan (Auto Clock-In / Clock-Out) [F2]",
            font=FONT_LABEL, fg=COLOR_PRIMARY, bg=BG_SURFACE_CARD, anchor="w"
        ).pack(fill="x", pady=(0, 4))

        scan_box_row = tk.Frame(scan_left, bg=BG_SURFACE_CARD)
        scan_box_row.pack(fill="x")

        self.scan_var = tk.StringVar()
        self.ent_scan = ctk.CTkEntry(
            scan_box_row,
            textvariable=self.scan_var,
            font=ctk.CTkFont(family=FONT_NAME, size=13, weight="bold"),
            placeholder_text="Arahkan scanner ke QR Code ID Card di sini lalu tekan Enter...",
            height=36,
            corner_radius=4,
            border_width=2,
            border_color=COLOR_PRIMARY,
            fg_color=BG_INPUT_FIELD,
            text_color=TEXT_PRIMARY
        )
        self.ent_scan.pack(side="left", fill="x", expand=True, padx=(0, SP_8))
        self.ent_scan.bind("<Return>", self._on_scan_return)
        attach_focus_lifecycle(self.ent_scan)

        create_btn_primary(scan_box_row, text="Catat Absen", command=self._on_scan_return, size="sm").pack(side="right")

        self.feedback_frame = tk.Frame(
            kiosk_inner, bg=BG_INPUT_MUTED, padx=SP_12, pady=SP_4,
            relief="flat", bd=0, highlightthickness=1, highlightbackground=BORDER_DEFAULT
        )
        self.feedback_frame.pack(side="right", fill="y")

        self.lbl_feedback_title = tk.Label(
            self.feedback_frame, text="SIAP MEMINDAI KARTU",
            font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_INPUT_MUTED, anchor="w"
        )
        self.lbl_feedback_title.pack(fill="x")

        self.lbl_feedback_msg = tk.Label(
            self.feedback_frame, text="Arahkan ID Card Karyawan ke scanner untuk mencatat absensi masuk atau pulang.",
            font=FONT_MICRO, fg=TEXT_MUTED, bg=BG_INPUT_MUTED, anchor="w", justify="left",
            wraplength=scale_dpi(340)
        )
        self.lbl_feedback_msg.pack(fill="x", pady=(0, 0))

        # 3. Main Table Card & Treeview
        table_card, tree_box = build_tree_card(container, expand=True, pady=(0, SP_8))

        self.paginator = TablePaginator(
            table_card,
            on_page_changed_callback=lambda: self._fetch_history(reset_page=False),
            page_size=25,
            bg=BG_SURFACE_CARD,
            fg=TEXT_PRIMARY,
            compact=False
        )
        self.paginator.pack(fill="x", side="bottom", padx=SP_8, pady=(0, SP_4), before=tree_box)

        columns_spec = (
            ("no", "No.", 45, "center"),
            ("date", "Tanggal", 95, "center"),
            ("nik", "NIK / ID", 90, "center"),
            ("name", "Nama Karyawan", 220, "w"),
            ("role", "Jabatan / Role", 120, "center"),
            ("in_time", "Jam Masuk", 95, "center"),
            ("out_time", "Jam Pulang", 95, "center"),
            ("duration", "Durasi Kerja", 120, "center"),
            ("status", "Status", 110, "center"),
            ("store", "Toko / Cabang", 140, "w"),
            ("notes", "Keterangan", 160, "w"),
        )
        cols = tuple(c[0] for c in columns_spec)
        self.tree = ttk.Treeview(tree_box, columns=cols, show="headings", selectmode="browse", height=12)

        for key, text, width, anchor in columns_spec:
            self.tree.heading(key, text=text)
            self.tree.column(key, width=scale_dpi(width), anchor=anchor)

        setup_treeview_zebra_striping(self.tree)

        self.tree.tag_configure("status_present", foreground=COLOR_SUCCESS)
        self.tree.tag_configure("status_late", foreground=COLOR_WARNING)
        self.tree.tag_configure("status_overtime", foreground=COLOR_BLUE)
        self.tree.tag_configure("status_leave", foreground=COLOR_CYAN)
        self.tree.tag_configure("status_absent", foreground=COLOR_DANGER)

        scroll_y = ttk.Scrollbar(tree_box, orient="vertical", command=self.tree.yview)
        scroll_x = ttk.Scrollbar(tree_box, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=scroll_y.set, xscrollcommand=scroll_x.set)

        scroll_y.pack(side="right", fill="y")
        scroll_x.pack(side="bottom", fill="x")
        self.tree.pack(side="left", fill="both", expand=True)
        self.tree.bind(
            "<Double-1>",
            lambda e: self._open_manual_dialog(prefill_selected=True) if self.tree.identify_region(e.x, e.y) == "cell" else None,
        )

    def _load_metadata(self):
        def _fetch():
            stores = api_client.get_stores() or []
            try:
                users = api_client.get_users() or []
            except ForbiddenError:
                opts = api_client.get_attendance_staff_options() or {}
                users = opts.get("users", []) if isinstance(opts, dict) else []
                if not stores and isinstance(opts, dict):
                    stores = opts.get("stores", []) or []
            return stores, users

        def _on_done(res):
            if not self.winfo_exists():
                return
            stores, users = res
            self.stores_data = stores
            self.users_data = users

            store_vals = ["Semua Toko"] + [f"{s.get('id')} - {s.get('name')}" for s in stores]
            self.cb_store.configure(values=store_vals)

            cur_store_id = client_config.get("store_id", 1)
            def_idx = next((i for i, s in enumerate(stores) if s.get("id") == cur_store_id), -1)
            self.cb_store.set(store_vals[def_idx + 1] if def_idx >= 0 else store_vals[0])

            self.load_data()
            self.focus_scanner()

        run_in_background(_fetch, on_done=_on_done, on_error=lambda e: None, root=self)

    def _get_selected_store_id(self) -> Optional[int]:
        val = self.cb_store.get()
        if not val or val == "Semua Toko" or " - " not in val:
            return None
        return int(val.split(" - ")[0])

    def _reset_to_today(self):
        self.ent_date.delete(0, 'end')
        self.ent_date.insert(0, str(today_wib()))
        self.ent_search.delete(0, 'end')
        self.load_data()

    def _fetch_summary(self):
        store_id = self._get_selected_store_id()

        def _fetch():
            return api_client.get_attendance_today_summary(store_id=store_id)

        def _on_done(summary):
            if not self.winfo_exists() or not summary:
                return
            tot = summary.get("total_staff", 0)
            pres = summary.get("total_present", 0)
            cout = summary.get("total_checked_out", 0)
            late = summary.get("total_late", 0)
            on_leave = summary.get("total_on_leave", 0)
            absent = summary.get("total_absent", 0)

            self.lbl_kpi_summary.configure(
                text=f"Total: {tot} | Hadir: {pres} | Pulang: {cout} | Terlambat: {late} | Cuti/Izin: {on_leave} | Belum: {absent}"
            )

        run_in_background(_fetch, on_done=_on_done, on_error=lambda e: None, root=self)

    def _fetch_history(self, reset_page=True):
        store_id = self._get_selected_store_id()
        date_str = self.ent_date.get().strip() or None
        search_kw = self.ent_search.get().strip() or None

        if reset_page and hasattr(self, "paginator"):
            self.paginator.current_page = 1

        page = getattr(self.paginator, "current_page", 1) if hasattr(self, "paginator") else 1
        limit = getattr(self.paginator, "page_size", 25) if hasattr(self, "paginator") else 25

        def _fetch():
            return api_client.get_attendance_history(
                store_id=store_id,
                start_date=date_str,
                end_date=date_str,
                search=search_kw,
                page=page,
                limit=limit
            )

        def _on_done(res):
            if not self.winfo_exists():
                return
            items = res.get("items", []) if isinstance(res, dict) else (res or [])
            total_count = res.get("total_count", len(items)) if isinstance(res, dict) else len(items)
            self.raw_attendances = items

            if hasattr(self, "paginator"):
                self.paginator.update_pagination(total_count)

            self._render_tree(items, (page - 1) * limit)

        run_in_background(_fetch, on_done=_on_done, on_error=lambda e: None, root=self)

    def _render_tree(self, records: List[Dict[str, Any]], start_idx: int):
        for item in self.tree.get_children():
            self.tree.delete(item)

        for i, r in enumerate(records):
            idx = start_idx + i + 1
            att_date = r.get("attendance_date") or "-"
            from desktop.locale_id import mask_nik_display
            can_view_nik = bool(
                hasattr(self.main_app, "has_permission")
                and self.main_app.has_permission(["settings_rbac", "attendance_manage"])
            )
            nik = mask_nik_display(str(r.get("nik")) if r.get("nik") else r.get("display_nik"), can_view_full=can_view_nik)
            name = r.get("user_name") or "-"
            role = r.get("user_role") or "-"

            in_raw = r.get("check_in_time")
            in_str = in_raw.split("T")[1][:8] if in_raw and "T" in in_raw else (in_raw[11:19] if in_raw and len(in_raw) >= 19 else "-")

            out_raw = r.get("check_out_time")
            out_str = out_raw.split("T")[1][:8] if out_raw and "T" in out_raw else (out_raw[11:19] if out_raw and len(out_raw) >= 19 else "-")

            duration = r.get("work_duration_display") or "-"
            status_val = str(r.get("status", "PRESENT")).upper()
            status_text, status_tag = ATTENDANCE_STATUS_META.get(status_val, (status_val, "status_present"))

            store = r.get("store_name") or "-"
            notes = r.get("notes") or "-"
            zebra_tag = get_zebra_tag(i)

            self.tree.insert(
                "", "end", iid=str(r.get("id") or f"row_{i}"),
                values=(idx, att_date, nik, name, role, in_str, out_str, duration, status_text, store, notes),
                tags=(zebra_tag, status_tag)
            )
        sync_tree_empty_state(self.tree, title='Belum ada data absensi', subtitle='Belum ada catatan kehadiran pada tanggal yang dipilih.', action_text='Muat Ulang', on_action=self.load_data)

    def _on_scan_return(self, event=None):
        raw_val = self.scan_var.get().strip()
        if not raw_val:
            return

        self.scan_var.set("")
        store_id = self._get_selected_store_id() or client_config.get("store_id", 1)

        def _do_scan():
            return api_client.scan_attendance(qr_code_or_id=raw_val, store_id=store_id)

        def _on_done(res):
            if not self.winfo_exists():
                return
            action = res.get("action", "")
            msg = res.get("message", "Absensi tercatat.")
            att = res.get("attendance", {})
            user_name = att.get("user_name", "Karyawan")

            if action == "CHECK_IN":
                bg_col, fg_col = BG_SUCCESS, COLOR_SUCCESS
                title = f"Absen Masuk (Clock-In) Berhasil: {user_name.upper()}"
            elif action == "CHECK_OUT":
                bg_col, fg_col = BG_INFO, COLOR_BLUE
                title = f"Absen Pulang (Clock-Out) Berhasil: {user_name.upper()}"
            else:
                bg_col, fg_col = BG_WARNING_LIGHT, COLOR_WARNING
                title = f"Sudah Lengkap: {user_name.upper()}"

            self.feedback_frame.configure(bg=bg_col)
            self.lbl_feedback_title.configure(text=title, fg=fg_col, bg=bg_col)
            self.lbl_feedback_msg.configure(text=msg, fg=TEXT_PRIMARY, bg=bg_col)

            self.load_data()
            self.focus_scanner()

        def _on_error(err):
            if not self.winfo_exists():
                return
            bg_col, fg_col = BG_ERROR, COLOR_DANGER
            self.feedback_frame.configure(bg=bg_col)
            self.lbl_feedback_title.configure(text="Gagal Memproses Scan ID Card", fg=fg_col, bg=bg_col)
            self.lbl_feedback_msg.configure(text=str(err), fg=COLOR_DANGER, bg=bg_col)
            self.focus_scanner()

        with non_blocking_busy():
            run_in_background(_do_scan, on_done=_on_done, on_error=_on_error, root=self)

    def _open_id_card_dialog(self):
        if self.main_window and hasattr(self.main_window, "switch_to_tab"):
            self.main_window.switch_to_tab("employee_id_card")
        else:
            messagebox.showinfo("Info", "Buka menu Operasional -> Cetak ID Card Karyawan.", parent=self)

    def _open_manual_dialog(self, prefill_selected: bool = False):
        prefill = None
        if prefill_selected:
            sel = self.tree.selection()
            if sel and str(sel[0]).isdigit():
                att_id = int(sel[0])
                prefill = next((r for r in self.raw_attendances if r.get("id") == att_id), None)
        ManualAttendanceModal(
            self.winfo_toplevel(),
            stores=self.stores_data,
            users=self.users_data,
            prefill=prefill,
            on_success=self.load_data,
        )
