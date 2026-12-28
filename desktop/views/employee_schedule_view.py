"""
⚡ VIEW JADWAL KERJA KARYAWAN & SHIFT ROSTER (DESKTOP GUI)
=============================================================================
Menyediakan antarmuka manajemen jadwal kerja dan shift retail:
1. Kalender & Daftar Roster Kerja per Tanggal & Shift
2. Pembuatan Jadwal Batch (Multi-staf, Multi-hari, Template Shift)
3. Sinkronisasi & Salin Jadwal Antar-Minggu (Copy Week Roster)
4. Filter Toko, Tanggal, Shift, & Pencarian Karyawan
5. Ekspor Jadwal ke Excel (.xlsx) & CSV
=============================================================================
"""

import calendar
import tkinter as tk
from tkinter import ttk, messagebox, filedialog
import customtkinter as ctk
import datetime
from typing import List, Dict, Any, Optional

from desktop.export_helper import export_records_to_csv, sanitize_excel_row

from desktop.styles import (
    safe_after,
    BG_MAIN, BG_SURFACE_CARD, BG_INPUT_FIELD, BORDER_DEFAULT,
    TEXT_PRIMARY, TEXT_SECONDARY, TEXT_MUTED,
    COLOR_CYAN, COLOR_GREEN, COLOR_PRIMARY, COLOR_RED, COLOR_YELLOW, COLOR_BLUE,
    COLOR_WARNING, FONT_NAME, scale_dpi,
)
from desktop.spacing import (
    SP_4,
    SP_8,
    SP_12,
    SP_16,
)
from desktop.locale_id import (
    today_wib, now_wib, get_today_wib, parse_date_input
)
from desktop.api_client import api_client, non_blocking_busy, run_in_background, ForbiddenError
from desktop.logger import get_logger
from desktop.views.button_helper import (
    create_btn_primary, create_btn_secondary, create_btn_success,
    create_btn_danger, create_btn_delete_outline, create_btn_outline, create_btn_edit, create_btn_datepicker
)
from desktop.views.modal_helper import StandardModal
from desktop.views.pagination_helper import TablePaginator
from desktop.views.table_helper import setup_data_table
from desktop.design_system import (
    build_list_header, make_toolbar_button, pack_filter_control, set_list_count_text,
    create_combobox_input, create_text_input, fit_modal_height,
    ds_filter_button, ds_filter_combobox, ds_filter_label, ds_search_entry
)

logger = get_logger("tokoku.gui.employee_schedule")

from desktop.export_helper import has_openpyxl, load_openpyxl
from desktop.styles import FONT_LABEL, FONT_MICRO, FONT_SECTION, FONT_SMALL
from desktop.styles import FONT_ITALIC
HAS_OPENPYXL = has_openpyxl()

INDONESIAN_DAY_NAMES = [
    "Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu", "Minggu"
]

SHIFT_PRESETS = [
    ("Shift 1 (Pagi) [07:00 - 15:00]", "07:00:00", "15:00:00", "5"),
    ("Shift 2 (Siang) [14:00 - 22:00]", "14:00:00", "22:00:00", "5"),
    ("Shift 3 (Malam) [22:00 - 06:00]", "22:00:00", "06:00:00", "5"),
    ("General / Office [08:00 - 17:00]", "08:00:00", "17:00:00", "10"),
    ("Libur (OFF) [00:00 - 00:00]", "00:00:00", "00:00:00", "0"),
]
SHIFT_OPTIONS = [p[0] for p in SHIFT_PRESETS] + ["Kustom..."]


def _apply_shift_preset(sel: str, ent_start_time, ent_end_time, ent_grace):
    for label, t_in, t_out, grace in SHIFT_PRESETS:
        prefix = label.split("[")[0].strip()
        if sel == label or prefix in sel:
            ent_start_time.delete(0, tk.END); ent_start_time.insert(0, t_in)
            ent_end_time.delete(0, tk.END); ent_end_time.insert(0, t_out)
            ent_grace.delete(0, tk.END); ent_grace.insert(0, grace)
            return


def _extract_list(res: Any) -> List[Dict[str, Any]]:
    if isinstance(res, dict):
        items = res.get("items", [])
        return items if isinstance(items, list) else []
    return res if isinstance(res, list) else []


def _end_of_next_month(d: datetime.date) -> datetime.date:
    year = d.year + (1 if d.month == 12 else 0)
    month = 1 if d.month == 12 else d.month + 1
    return datetime.date(year, month, calendar.monthrange(year, month)[1])


def _notify_schedule_saved(callback, start_date: datetime.date, end_date: datetime.date):
    if not callback:
        return
    try:
        callback(start_date, end_date)
    except TypeError:
        callback()


def _parse_date_input(raw: str) -> datetime.date:
    """Menerima format tanggal dari DatePickerModal (YYYY-MM-DD) maupun ketikan DD/MM/YYYY."""
    parsed = parse_date_input(raw)
    if parsed is None:
        raise ValueError("Tanggal tidak boleh kosong.")
    return parsed


def _create_entry(parent, value: str = "", placeholder_text: str = "", width: Optional[int] = None, height: int = 28):
    """Factory entry standar agar kotak input seragam di seluruh dialog jadwal."""
    ent = ds_search_entry(
        parent, placeholder_text=placeholder_text or "", width=width or 20, font=FONT_SMALL
    )
    if value:
        ent.insert(0, value)
    return ent


def _fetch_schedule_masters(need_stores: bool = True, need_users: bool = True):
    """Mengambil master toko & karyawan secara terpisah agar kegagalan salah satunya tidak menghapus yang lain."""
    stores: List[Dict[str, Any]] = []
    users: List[Dict[str, Any]] = []
    errors: List[str] = []

    if need_stores:
        try:
            stores = _extract_list(api_client.get_stores())
        except Exception as e:
            logger.warning(f"Gagal memuat daftar toko jadwal shift: {e}")
            errors.append(f"Toko gagal dimuat ({e})")

    if need_users:
        try:
            users = _extract_list(api_client.get_users())
        except ForbiddenError:
            try:
                opts = api_client.get_attendance_staff_options() or {}
                users = opts.get("users", []) if isinstance(opts, dict) else []
                if need_stores and not stores and isinstance(opts, dict):
                    stores = opts.get("stores", []) or stores
            except Exception as e2:
                logger.warning(f"Gagal memuat lookup staf HRIS: {e2}")
                errors.append(f"Daftar karyawan gagal dimuat ({e2})")
        except Exception as e:
            logger.warning(f"Gagal memuat daftar karyawan jadwal shift: {e}")
            errors.append(f"Daftar karyawan gagal dimuat ({e})")

    return stores, users, errors


class BatchScheduleModal(StandardModal):
    """Dialog Modal untuk Pembuatan Jadwal Kerja Shift secara Massal."""
    def __init__(self, parent, stores: List[Dict[str, Any]], users: List[Dict[str, Any]], on_success_callback=None):
        self.stores = list(stores or [])
        self.users = list(users or [])
        self.on_success_callback = on_success_callback
        self.user_check_vars: Dict[int, tk.BooleanVar] = {}
        self._user_checkbuttons: Dict[int, tk.Checkbutton] = {}
        self._user_base_labels: Dict[int, str] = {}
        self._conflicting_uids: set = set()
        self._conflict_after_id = None
        self.day_check_vars: List[tk.BooleanVar] = []
        self.shift_presets = []
        self._load_error: Optional[str] = None
        super().__init__(
            parent,
            title="Buat Jadwal Kerja Shift Karyawan (Batch)",
            subtitle="Tetapkan jadwal shift massal untuk beberapa karyawan dan rentang tanggal sekaligus.",
            width=720,
            height=640,
        )
        self._build_body()
        self._build_footer()
        if not self.stores or not self.users:
            self._load_missing_masters()

    def _build_body(self):
        container = self.card_container

        # Scrollable form container
        scroll_canvas = tk.Canvas(container, bg=BG_SURFACE_CARD, highlightthickness=0)
        v_scroll = ttk.Scrollbar(container, orient="vertical", command=scroll_canvas.yview)
        scroll_frame = tk.Frame(scroll_canvas, bg=BG_SURFACE_CARD, padx=SP_16, pady=SP_12)

        scroll_frame.bind(
            "<Configure>",
            lambda e: scroll_canvas.configure(scrollregion=scroll_canvas.bbox("all"))
        )
        canvas_win = scroll_canvas.create_window((0, 0), window=scroll_frame, anchor="nw")
        scroll_canvas.bind(
            "<Configure>",
            lambda e: scroll_canvas.itemconfig(canvas_win, width=e.width)
        )
        scroll_canvas.configure(yscrollcommand=v_scroll.set)

        scroll_canvas.pack(side="left", fill="both", expand=True)
        v_scroll.pack(side="right", fill="y")

        # 1. Toko & Periode Tanggal
        sec1 = ctk.CTkFrame(scroll_frame, fg_color=BG_MAIN, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        sec1.pack(fill="x", pady=(0, SP_8), padx=SP_4)
        sec1_in = tk.Frame(sec1, bg=BG_MAIN, padx=SP_12, pady=SP_8)
        sec1_in.pack(fill="x")

        tk.Label(sec1_in, text="1. TOKO / CABANG & PERIODE KERJA", font=FONT_LABEL, fg=COLOR_CYAN, bg=BG_MAIN).pack(anchor="w", pady=(0, scale_dpi(SP_8)))

        tk.Label(sec1_in, text="Toko / Cabang", font=FONT_LABEL, fg=TEXT_PRIMARY, bg=BG_MAIN, anchor="w").pack(fill="x", pady=(0, scale_dpi(SP_4)))
        bs_wrap, self.cb_store = create_combobox_input(sec1_in, values=[], state="readonly", bg=BG_MAIN)
        bs_wrap.pack(fill="x", pady=(0, scale_dpi(SP_8)))
        self._populate_stores()

        grid_dates = tk.Frame(sec1_in, bg=BG_MAIN)
        grid_dates.pack(fill="x")
        grid_dates.columnconfigure(0, weight=1, uniform="col")
        grid_dates.columnconfigure(1, weight=1, uniform="col")

        today = get_today_wib()
        c_ds = tk.Frame(grid_dates, bg=BG_MAIN)
        c_ds.grid(row=0, column=0, sticky="ew", padx=(0, scale_dpi(SP_8)))
        tk.Label(c_ds, text="Tanggal Mulai", font=FONT_LABEL, fg=TEXT_PRIMARY, bg=BG_MAIN, anchor="w").pack(fill="x", pady=(0, scale_dpi(SP_4)))
        ds_row = tk.Frame(c_ds, bg=BG_MAIN)
        ds_row.pack(fill="x")
        es_wrap, self.ent_start = create_text_input(ds_row)
        self.ent_start.insert(0, today.strftime("%Y-%m-%d"))
        es_wrap.pack(side="left", fill="x", expand=True, padx=(0, scale_dpi(SP_4)))
        self.ent_start.bind("<KeyRelease>", lambda e: self._schedule_conflict_refresh(), add="+")
        self.ent_start.bind("<FocusOut>", lambda e: self._schedule_conflict_refresh(50), add="+")
        create_btn_datepicker(ds_row, target_entry=self.ent_start, size="md", parent_modal=self).pack(side="left")

        c_de = tk.Frame(grid_dates, bg=BG_MAIN)
        c_de.grid(row=0, column=1, sticky="ew", padx=(scale_dpi(SP_8), 0))
        tk.Label(c_de, text="Tanggal Selesai", font=FONT_LABEL, fg=TEXT_PRIMARY, bg=BG_MAIN, anchor="w").pack(fill="x", pady=(0, scale_dpi(SP_4)))
        de_row = tk.Frame(c_de, bg=BG_MAIN)
        de_row.pack(fill="x")
        next_week = today + datetime.timedelta(days=6)
        ee_wrap, self.ent_end = create_text_input(de_row)
        self.ent_end.insert(0, next_week.strftime("%Y-%m-%d"))
        ee_wrap.pack(side="left", fill="x", expand=True, padx=(0, scale_dpi(SP_4)))
        self.ent_end.bind("<KeyRelease>", lambda e: self._schedule_conflict_refresh(), add="+")
        self.ent_end.bind("<FocusOut>", lambda e: self._schedule_conflict_refresh(50), add="+")
        create_btn_datepicker(de_row, target_entry=self.ent_end, size="md", parent_modal=self).pack(side="left")

        # 2. Template Shift & Jam Kerja
        sec2 = ctk.CTkFrame(scroll_frame, fg_color=BG_MAIN, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        sec2.pack(fill="x", pady=(0, SP_8), padx=SP_4)
        sec2_in = tk.Frame(sec2, bg=BG_MAIN, padx=SP_12, pady=SP_8)
        sec2_in.pack(fill="x")

        tk.Label(sec2_in, text="2. PILIHAN SHIFT & TOLERANSI KETERLAMBATAN", font=FONT_LABEL, fg=COLOR_CYAN, bg=BG_MAIN).pack(anchor="w", pady=(0, scale_dpi(SP_8)))

        tk.Label(sec2_in, text="Preset Shift", font=FONT_LABEL, fg=TEXT_PRIMARY, bg=BG_MAIN, anchor="w").pack(fill="x", pady=(0, scale_dpi(SP_4)))
        self.shift_options = list(SHIFT_OPTIONS)
        sh_wrap, self.cb_shift = create_combobox_input(sec2_in, values=self.shift_options, state="readonly", bg=BG_MAIN)
        self.cb_shift.current(0)
        sh_wrap.pack(fill="x", pady=(0, scale_dpi(SP_8)))
        self.cb_shift.bind("<<ComboboxSelected>>", self._on_preset_selected, add="+")

        grid_tm = tk.Frame(sec2_in, bg=BG_MAIN)
        grid_tm.pack(fill="x", pady=(0, scale_dpi(SP_8)))
        for idx_c in range(3):
            grid_tm.columnconfigure(idx_c, weight=1, uniform="tcol")

        c_tin = tk.Frame(grid_tm, bg=BG_MAIN)
        c_tin.grid(row=0, column=0, sticky="ew", padx=(0, scale_dpi(SP_4)))
        tk.Label(c_tin, text="Jam Masuk", font=FONT_LABEL, fg=TEXT_PRIMARY, bg=BG_MAIN, anchor="w").pack(fill="x", pady=(0, scale_dpi(SP_4)))
        tin_wrap, self.ent_start_time = create_text_input(c_tin)
        self.ent_start_time.insert(0, "07:00:00")
        tin_wrap.pack(fill="x")

        c_tout = tk.Frame(grid_tm, bg=BG_MAIN)
        c_tout.grid(row=0, column=1, sticky="ew", padx=(scale_dpi(SP_4), scale_dpi(SP_4)))
        tk.Label(c_tout, text="Jam Pulang", font=FONT_LABEL, fg=TEXT_PRIMARY, bg=BG_MAIN, anchor="w").pack(fill="x", pady=(0, scale_dpi(SP_4)))
        tout_wrap, self.ent_end_time = create_text_input(c_tout)
        self.ent_end_time.insert(0, "15:00:00")
        tout_wrap.pack(fill="x")

        c_tgr = tk.Frame(grid_tm, bg=BG_MAIN)
        c_tgr.grid(row=0, column=2, sticky="ew", padx=(scale_dpi(SP_4), 0))
        tk.Label(c_tgr, text="Toleransi (Mnt)", font=FONT_LABEL, fg=TEXT_PRIMARY, bg=BG_MAIN, anchor="w").pack(fill="x", pady=(0, scale_dpi(SP_4)))
        tgr_wrap, self.ent_grace = create_text_input(c_tgr)
        self.ent_grace.insert(0, "5")
        tgr_wrap.pack(fill="x")

        # Pilihan Hari Kerja (Senin s.d Minggu)
        tk.Label(sec2_in, text="Hari Berlaku", font=FONT_LABEL, fg=TEXT_PRIMARY, bg=BG_MAIN, anchor="w").pack(fill="x", pady=(0, scale_dpi(SP_4)))
        row_days = tk.Frame(sec2_in, bg=BG_MAIN)
        row_days.pack(fill="x")
        day_labels = ["Sen", "Sel", "Rab", "Kam", "Jum", "Sab", "Min"]
        for idx, d_lbl in enumerate(day_labels):
            v = tk.BooleanVar(value=True if idx < 6 else False)  # Default: Senin s/d Sabtu
            self.day_check_vars.append(v)
            cb = tk.Checkbutton(
                row_days, text=d_lbl, variable=v, command=self._refresh_user_conflicts,
                bg=BG_MAIN, fg=TEXT_PRIMARY, selectcolor=BG_SURFACE_CARD, activebackground=BG_MAIN,
                font=FONT_LABEL
            )
            cb.pack(side="left", padx=(0, SP_4))

        # 3. Pilihan Karyawan
        sec3 = ctk.CTkFrame(scroll_frame, fg_color=BG_MAIN, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        sec3.pack(fill="x", pady=(0, SP_8), padx=SP_4)
        sec3_in = tk.Frame(sec3, bg=BG_MAIN, padx=SP_12, pady=SP_8)
        sec3_in.pack(fill="x")

        r3_header = tk.Frame(sec3_in, bg=BG_MAIN)
        r3_header.pack(fill="x", pady=(0, SP_4))

        tk.Label(r3_header, text="3. PILIH KARYAWAN YANG DITUGASKAN", font=FONT_LABEL, fg=COLOR_CYAN, bg=BG_MAIN).pack(side="left")

        btn_all = create_btn_outline(r3_header, text="Pilih Semua", size="filter", command=self._select_all_users)
        btn_all.pack(side="right")
        btn_none = create_btn_outline(r3_header, text="Batal Semua", size="filter", command=self._unselect_all_users)
        btn_none.pack(side="right", padx=(0, SP_8))

        # List frame user with scroll
        user_list_frame = tk.Frame(sec3_in, bg=BG_SURFACE_CARD, bd=1, relief="flat", highlightthickness=1, highlightbackground=BORDER_DEFAULT)
        user_list_frame.pack(fill="x", pady=(0, SP_4))

        self.user_canvas = tk.Canvas(user_list_frame, bg=BG_SURFACE_CARD, height=140, highlightthickness=0)
        u_scroll = ttk.Scrollbar(user_list_frame, orient="vertical", command=self.user_canvas.yview)
        self.user_inner = tk.Frame(self.user_canvas, bg=BG_SURFACE_CARD, padx=SP_8, pady=SP_4)

        self.user_inner.bind("<Configure>", lambda e: self.user_canvas.configure(scrollregion=self.user_canvas.bbox("all")))
        u_win = self.user_canvas.create_window((0, 0), window=self.user_inner, anchor="nw")
        self.user_canvas.bind("<Configure>", lambda e: self.user_canvas.itemconfig(u_win, width=e.width))
        self.user_canvas.configure(yscrollcommand=u_scroll.set)

        self.user_canvas.pack(side="left", fill="both", expand=True)
        u_scroll.pack(side="right", fill="y")

        self._populate_users("Memuat daftar karyawan..." if not self.users else None)

        # 4. Catatan Opsional
        row_notes = tk.Frame(scroll_frame, bg=BG_SURFACE_CARD)
        row_notes.pack(fill="x", pady=(0, SP_4), padx=SP_4)
        tk.Label(row_notes, text="Catatan Khusus (opsional)", font=FONT_LABEL, fg=TEXT_PRIMARY, bg=BG_SURFACE_CARD, anchor="w").pack(fill="x", pady=(0, scale_dpi(SP_4)))
        bn_wrap, self.ent_notes = create_text_input(row_notes)
        bn_wrap.pack(fill="x")

    def _populate_stores(self):
        store_names = [s.get("name", f"Store #{s.get('id')}") for s in self.stores] or ["Default Store"]
        self.cb_store.configure(values=store_names)
        if store_names:
            self.cb_store.current(0)

    def _populate_users(self, empty_msg: Optional[str] = None):
        for w in self.user_inner.winfo_children():
            w.destroy()
        self.user_check_vars.clear()
        self._user_checkbuttons.clear()
        self._user_base_labels.clear()
        self._conflicting_uids = set()

        active_users = [u for u in self.users if u.get("is_active", True) and u.get("id") is not None]
        if not active_users:
            msg = empty_msg or self._load_error or "Belum ada data karyawan aktif yang ditemukan."
            tk.Label(
                self.user_inner, text=msg, font=FONT_ITALIC,
                fg=TEXT_MUTED, bg=BG_SURFACE_CARD, anchor="w", justify="left", wraplength=540
            ).pack(fill="x", pady=SP_8)
        else:
            for u in active_users:
                u_id = u.get("id")
                u_name = u.get("full_name") or u.get("username", "-")
                role_obj = u.get("role")
                u_role = u.get("role_name") or (role_obj.get("name") if isinstance(role_obj, dict) else role_obj) or "-"
                u_nik = u.get("nik") or u.get("display_nik") or "-"

                var = tk.BooleanVar(value=True)
                self.user_check_vars[u_id] = var

                line_text = f"[{u_nik}] {u_name}  ({u_role})"
                self._user_base_labels[u_id] = line_text
                cb = tk.Checkbutton(
                    self.user_inner, text=line_text, variable=var, bg=BG_SURFACE_CARD,
                    fg=TEXT_PRIMARY, disabledforeground=TEXT_MUTED,
                    selectcolor=BG_MAIN, activebackground=BG_SURFACE_CARD,
                    anchor="w", font=FONT_MICRO
                )
                cb.pack(fill="x", pady=0)
                self._user_checkbuttons[u_id] = cb

            self._refresh_user_conflicts()

        def _sync_user_scroll():
            try:
                if self.user_canvas.winfo_exists():
                    self.user_canvas.configure(scrollregion=self.user_canvas.bbox("all"))
            except Exception:
                pass

        self.after_idle(_sync_user_scroll)

    def _schedule_conflict_refresh(self, delay_ms: int = 200):
        if self._conflict_after_id is not None:
            try:
                self.after_cancel(self._conflict_after_id)
            except Exception:
                pass
        try:
            self._conflict_after_id = safe_after(self, delay_ms, self._refresh_user_conflicts)
        except Exception:
            self._conflict_after_id = None

    def _refresh_user_conflicts(self):
        self._conflict_after_id = None
        if not self.winfo_exists() or not self._user_checkbuttons:
            return
        try:
            start_date = _parse_date_input(self.ent_start.get())
            end_date = _parse_date_input(self.ent_end.get())
            if end_date < start_date:
                self._apply_user_conflicts(set())
                return
        except Exception:
            self._apply_user_conflicts(set())
            return

        active_days = {idx for idx, v in enumerate(self.day_check_vars) if v.get()}
        if not active_days:
            self._apply_user_conflicts(set())
            return

        s_str = start_date.strftime("%Y-%m-%d")
        e_str = end_date.strftime("%Y-%m-%d")

        def run_check():
            res = api_client.get_schedules(start_date=s_str, end_date=e_str, page=1, limit=5000)
            return _extract_list(res)

        def on_done(items, err):
            if not self.winfo_exists() or err or not isinstance(items, list):
                return
            conflicts = set()
            leave_uids = set()
            for item in items:
                uid = item.get("user_id")
                raw_dt = item.get("schedule_date")
                if uid is None or not raw_dt:
                    continue
                try:
                    dt_obj = _parse_date_input(str(raw_dt)[:10])
                    if start_date <= dt_obj <= end_date and dt_obj.weekday() in active_days:
                        conflicts.add(uid)
                        if item.get("leave_id") is not None:
                            leave_uids.add(uid)
                except Exception:
                    continue
            self._leave_conflict_uids = leave_uids
            self._apply_user_conflicts(conflicts)

        with non_blocking_busy():
            run_in_background(
                run_check,
                on_done=lambda res: on_done(res, None),
                on_error=lambda err: on_done(None, err),
                root=self,
            )

    def _apply_user_conflicts(self, conflicts: set):
        prev_conflicts = self._conflicting_uids
        self._conflicting_uids = set(conflicts)
        leave_uids = getattr(self, "_leave_conflict_uids", set())
        for uid, cb in self._user_checkbuttons.items():
            if not cb.winfo_exists():
                continue
            base_lbl = self._user_base_labels.get(uid, "")
            var = self.user_check_vars.get(uid)
            if uid in self._conflicting_uids:
                if var is not None:
                    var.set(False)
                tag = "[Cuti/Izin Disetujui]" if uid in leave_uids else "[Sudah Tersetting - Gunakan Edit]"
                cb.configure(state="disabled", text=f"{base_lbl}  {tag}")
            else:
                cb.configure(state="normal", text=base_lbl)
                if uid in prev_conflicts and var is not None:
                    var.set(True)

    def apply_masters(self, stores: List[Dict[str, Any]], users: List[Dict[str, Any]], error_msg: Optional[str] = None):
        """Memperbarui dropdown toko dan daftar karyawan saat data master selesai dimuat."""
        if not self.winfo_exists():
            return
        if stores:
            self.stores = list(stores)
            self._populate_stores()
        if users:
            self.users = list(users)
        if error_msg:
            self._load_error = error_msg
        self._populate_users()

    def _load_missing_masters(self):
        need_stores = not self.stores
        need_users = not self.users

        def fetch_missing():
            return _fetch_schedule_masters(need_stores=need_stores, need_users=need_users)

        def on_done(res, err):
            if not self.winfo_exists():
                return
            if err:
                self._load_error = f"Gagal memuat data: {err}"
                self._populate_users()
                return
            stores, users, errors = res
            err_msg = "; ".join(errors) if errors else None
            self.apply_masters(stores, users, error_msg=err_msg)
            # Sinkronkan kembali ke parent EmployeeScheduleView agar pembukaan berikutnya langsung tersedia
            if stores and hasattr(self.master, "stores_data") and not self.master.stores_data:
                self.master.stores_data = list(stores)
                if hasattr(self.master, "cb_filter_store"):
                    self.master.cb_filter_store.configure(
                        values=["Semua Toko"] + [s.get("name", f"Store #{s.get('id')}") for s in self.master.stores_data]
                    )
            if users and hasattr(self.master, "users_data") and not self.master.users_data:
                self.master.users_data = list(users)

        run_in_background(
            fetch_missing,
            on_done=lambda res: on_done(res, None),
            on_error=lambda err: on_done(None, err),
            root=self,
        )

    def _on_preset_selected(self, event=None):
        _apply_shift_preset(self.cb_shift.get(), self.ent_start_time, self.ent_end_time, self.ent_grace)

    def _select_all_users(self):
        for uid, v in self.user_check_vars.items():
            if uid not in self._conflicting_uids:
                v.set(True)

    def _unselect_all_users(self):
        for v in self.user_check_vars.values():
            v.set(False)

    def _build_footer(self):
        btn_save = create_btn_primary(self.bottom_bar, text="Simpan Jadwal Shift", command=self._do_save, size="sm")
        btn_save.pack(side="right")

    def _do_save(self):
        # 1. Parse toko
        st_idx = self.cb_store.current()
        store_id = self.stores[st_idx].get("id", 1) if (self.stores and 0 <= st_idx < len(self.stores)) else 1

        # 2. Parse dates (mendukung YYYY-MM-DD maupun DD/MM/YYYY)
        try:
            start_date = _parse_date_input(self.ent_start.get())
            end_date = _parse_date_input(self.ent_end.get())
            if end_date < start_date:
                raise ValueError("Tanggal selesai mendahului tanggal mulai.")
        except Exception as e:
            messagebox.showerror("Format Tanggal Salah", f"Pastikan format YYYY-MM-DD atau DD/MM/YYYY benar: {e}", parent=self)
            return

        # 3. Selected users (karyawan yang tanggalnya sudah tersetting tidak boleh dipilih ulang)
        selected_uids = [uid for uid, v in self.user_check_vars.items() if v.get() and uid not in self._conflicting_uids]
        if not selected_uids:
            if self._conflicting_uids and len(self._conflicting_uids) >= len(self.user_check_vars):
                messagebox.showwarning(
                    "Jadwal Sudah Tersetting",
                    "Semua karyawan sudah memiliki jadwal pada rentang tanggal tersebut dan tidak dapat disetting ulang. Gunakan tombol Edit pada tabel untuk mengubah.",
                    parent=self,
                )
            else:
                messagebox.showwarning("Pilih Karyawan", "Silakan pilih minimal 1 karyawan.", parent=self)
            return

        # 4. Selected days
        active_days = [idx for idx, v in enumerate(self.day_check_vars) if v.get()]
        if not active_days:
            messagebox.showwarning("Pilih Hari", "Pilih minimal 1 hari kerja aktif.", parent=self)
            return

        # 5. Shift details
        sel_preset = self.cb_shift.get()
        shift_name = sel_preset.split("[")[0].strip() if "[" in sel_preset else sel_preset.strip()
        start_time = self.ent_start_time.get().strip()
        end_time = self.ent_end_time.get().strip()
        try:
            grace = int(self.ent_grace.get().strip() or "5")
        except ValueError:
            grace = 5

        payload = {
            "store_id": store_id,
            "user_ids": selected_uids,
            "start_date": start_date.strftime("%Y-%m-%d"),
            "end_date": end_date.strftime("%Y-%m-%d"),
            "shift_name": shift_name,
            "start_time": start_time,
            "end_time": end_time,
            "grace_period_minutes": grace,
            "days_of_week": active_days,
            "notes": self.ent_notes.get().strip() or None
        }

        # Kirim ke backend
        def run_api():
            return api_client.create_batch_schedules(payload)

        def on_done(res, err):
            if not self.winfo_exists():
                return
            if err:
                err_txt = str(err)
                if "sudah tersetting" in err_txt.lower() or "409" in err_txt:
                    messagebox.showwarning("Jadwal Sudah Tersetting", err_txt, parent=self)
                else:
                    messagebox.showerror("Gagal Simpan Jadwal", f"Terjadi kesalahan: {err}", parent=self)
                return
            msg = res.get("message", "Jadwal berhasil disimpan.")
            messagebox.showinfo("Jadwal Berhasil Dibuat", msg, parent=self)
            self.close_modal()
            _notify_schedule_saved(self.on_success_callback, start_date, end_date)

        run_in_background(
            run_api,
            on_done=lambda res: on_done(res, None),
            on_error=lambda err: on_done(None, err),
            root=self,
        )


class CopyWeekModal(StandardModal):
    """Dialog Modal untuk Menyalin Jadwal Roster 1 Minggu Penuh."""
    def __init__(self, parent, stores: List[Dict[str, Any]], on_success_callback=None):
        self.stores = stores
        self.on_success_callback = on_success_callback
        super().__init__(
            parent,
            title="Salin Jadwal Roster Mingguan (Copy Week)",
            subtitle="Duplikasi pola jadwal kerja 7 hari dari minggu sumber ke minggu tujuan.",
            width=540,
            height=360,
            scrollable=False,
        )
        self._build_body()
        self._build_footer()
        fit_modal_height(self, self._body_frame, parent)

    def _build_body(self):
        inner = tk.Frame(self.card_container, bg=BG_SURFACE_CARD, padx=scale_dpi(SP_16), pady=scale_dpi(SP_16))
        inner.pack(fill="both", expand=True)
        self._body_frame = inner

        tk.Label(inner, text="Fitur ini akan menyalin seluruh jadwal 7 hari dari minggu sumber ke minggu tujuan secara otomatis.", font=FONT_MICRO, fg=TEXT_MUTED, bg=BG_SURFACE_CARD, wraplength=scale_dpi(480), justify="left").pack(anchor="w", pady=(0, scale_dpi(SP_12)))

        # Toko
        tk.Label(inner, text="Toko / Cabang", font=FONT_LABEL, fg=TEXT_PRIMARY, bg=BG_SURFACE_CARD, anchor="w").pack(fill="x", pady=(0, scale_dpi(SP_4)))
        store_names = ["Semua Toko"] + [s.get("name", f"Store #{s.get('id')}") for s in self.stores]
        st_wrap, self.cb_store = create_combobox_input(inner, values=store_names, state="readonly", bg=BG_SURFACE_CARD)
        self.cb_store.current(0)
        st_wrap.pack(fill="x", pady=(0, scale_dpi(SP_12)))

        # Tanggal Mulai Sumber & Tujuan (2 kolom)
        today = get_today_wib()
        source_monday = today - datetime.timedelta(days=today.weekday())
        target_monday = source_monday + datetime.timedelta(days=7)

        grid_cw = tk.Frame(inner, bg=BG_SURFACE_CARD)
        grid_cw.pack(fill="x")
        grid_cw.columnconfigure(0, weight=1, uniform="col")
        grid_cw.columnconfigure(1, weight=1, uniform="col")

        c_src = tk.Frame(grid_cw, bg=BG_SURFACE_CARD)
        c_src.grid(row=0, column=0, sticky="ew", padx=(0, scale_dpi(SP_8)))
        tk.Label(c_src, text="Senin Sumber", font=FONT_LABEL, fg=TEXT_PRIMARY, bg=BG_SURFACE_CARD, anchor="w").pack(fill="x", pady=(0, scale_dpi(SP_4)))
        src_row = tk.Frame(c_src, bg=BG_SURFACE_CARD)
        src_row.pack(fill="x")
        src_wrap, self.ent_src = create_text_input(src_row)
        self.ent_src.insert(0, source_monday.strftime("%Y-%m-%d"))
        src_wrap.pack(side="left", fill="x", expand=True, padx=(0, scale_dpi(SP_4)))
        create_btn_datepicker(src_row, target_entry=self.ent_src, size="md", parent_modal=self).pack(side="left")

        c_tgt = tk.Frame(grid_cw, bg=BG_SURFACE_CARD)
        c_tgt.grid(row=0, column=1, sticky="ew", padx=(scale_dpi(SP_8), 0))
        tk.Label(c_tgt, text="Senin Tujuan (Target)", font=FONT_LABEL, fg=TEXT_PRIMARY, bg=BG_SURFACE_CARD, anchor="w").pack(fill="x", pady=(0, scale_dpi(SP_4)))
        tgt_row = tk.Frame(c_tgt, bg=BG_SURFACE_CARD)
        tgt_row.pack(fill="x")
        tgt_wrap, self.ent_tgt = create_text_input(tgt_row)
        self.ent_tgt.insert(0, target_monday.strftime("%Y-%m-%d"))
        tgt_wrap.pack(side="left", fill="x", expand=True, padx=(0, scale_dpi(SP_4)))
        create_btn_datepicker(tgt_row, target_entry=self.ent_tgt, size="md", parent_modal=self).pack(side="left")

    def _build_footer(self):
        btn_copy = create_btn_primary(self.bottom_bar, text="Salin Roster 7 Hari", command=self._do_copy, size="sm")
        btn_copy.pack(side="right", padx=(SP_8, 0))

    def _do_copy(self):
        try:
            src_date = _parse_date_input(self.ent_src.get())
            tgt_date = _parse_date_input(self.ent_tgt.get())
        except Exception as e:
            messagebox.showerror("Format Tanggal Salah", f"Pastikan format YYYY-MM-DD atau DD/MM/YYYY benar: {e}", parent=self)
            return

        store_id = None
        st_idx = self.cb_store.current()
        if st_idx > 0 and self.stores:
            store_id = self.stores[st_idx - 1].get("id")

        def run_api():
            return api_client.copy_schedules_week(
                source_start_date=src_date.strftime("%Y-%m-%d"),
                target_start_date=tgt_date.strftime("%Y-%m-%d"),
                store_id=store_id
            )

        def on_done(res, err):
            if not self.winfo_exists():
                return
            if err:
                err_txt = str(err)
                if "sudah tersetting" in err_txt.lower() or "409" in err_txt:
                    messagebox.showwarning("Jadwal Sudah Tersetting", err_txt, parent=self)
                else:
                    messagebox.showerror("Gagal Menyalin Roster", f"Terjadi kesalahan: {err}", parent=self)
                return
            msg = res.get("message", "Jadwal berhasil disalin.")
            messagebox.showinfo("Roster Berhasil Disalin", msg, parent=self)
            self.close_modal()
            _notify_schedule_saved(self.on_success_callback, tgt_date, tgt_date + datetime.timedelta(days=6))

        run_in_background(
            run_api,
            on_done=lambda res: on_done(res, None),
            on_error=lambda err: on_done(None, err),
            root=self,
        )


class EditScheduleModal(StandardModal):
    """Dialog Modal untuk Mengedit 1 Jadwal Shift yang Sudah Tersetting (Karyawan & Tanggal Tetap)."""
    def __init__(self, parent, schedule: Dict[str, Any], stores: List[Dict[str, Any]], on_success_callback=None):
        self.schedule = dict(schedule or {})
        self.stores = list(stores or [])
        self.on_success_callback = on_success_callback
        super().__init__(
            parent,
            title="Edit Jadwal Shift Karyawan",
            subtitle="Perbarui toko, jam shift, atau status libur untuk jadwal yang dipilih.",
            width=560,
            height=460,
            scrollable=False,
        )
        self._build_body()
        self._build_footer()
        fit_modal_height(self, self._body_frame, parent)

    def _build_body(self):
        inner = tk.Frame(self.card_container, bg=BG_SURFACE_CARD, padx=scale_dpi(SP_16), pady=scale_dpi(SP_16))
        inner.pack(fill="both", expand=True)
        self._body_frame = inner

        # Info tetap (Karyawan & Tanggal tidak bisa diubah agar tidak menimpa jadwal lain)
        from desktop.locale_id import mask_nik_display
        can_view_nik = bool(
            hasattr(self, "main_app")
            and hasattr(self.main_app, "has_permission")
            and self.main_app.has_permission(["settings_rbac", "attendance_manage"])
        )
        nik = mask_nik_display(self.schedule.get("display_nik") or self.schedule.get("nik"), can_view_full=can_view_nik)
        emp_name = self.schedule.get("user_name") or "-"
        raw_date = str(self.schedule.get("schedule_date") or "-")[:10]
        try:
            dt_obj = _parse_date_input(raw_date)
            date_lbl = f"{dt_obj.strftime('%d/%m/%Y')} ({INDONESIAN_DAY_NAMES[dt_obj.weekday()]})"
        except Exception:
            date_lbl = raw_date

        info_box = tk.Frame(inner, bg=BG_MAIN, padx=SP_8, pady=SP_8, relief="flat", bd=0, highlightthickness=1, highlightbackground=BORDER_DEFAULT)
        info_box.pack(fill="x", pady=(0, scale_dpi(SP_12)))
        tk.Label(info_box, text=f"Karyawan : [{nik}] {emp_name}", font=FONT_LABEL, fg=TEXT_PRIMARY, bg=BG_MAIN, anchor="w").pack(fill="x")
        tk.Label(info_box, text=f"Tanggal  : {date_lbl}", font=FONT_LABEL, fg=COLOR_CYAN, bg=BG_MAIN, anchor="w").pack(fill="x", pady=(SP_4, 0))

        # Toko / Cabang
        tk.Label(inner, text="Toko / Cabang", font=FONT_LABEL, fg=TEXT_PRIMARY, bg=BG_SURFACE_CARD, anchor="w").pack(fill="x", pady=(0, scale_dpi(SP_4)))
        store_names = [s.get("name", f"Store #{s.get('id')}") for s in self.stores] or [self.schedule.get("store_name") or "Default Store"]
        es_wrap, self.cb_store = create_combobox_input(inner, values=store_names, state="readonly", bg=BG_SURFACE_CARD)
        sel_store_idx = next(
            (i for i, s in enumerate(self.stores) if s.get("id") == self.schedule.get("store_id")),
            0,
        )
        self.cb_store.current(sel_store_idx if store_names else 0)
        es_wrap.pack(fill="x", pady=(0, scale_dpi(SP_12)))

        # Preset Shift
        tk.Label(inner, text="Preset Shift", font=FONT_LABEL, fg=TEXT_PRIMARY, bg=BG_SURFACE_CARD, anchor="w").pack(fill="x", pady=(0, scale_dpi(SP_4)))
        ep_wrap, self.cb_shift = create_combobox_input(inner, values=SHIFT_OPTIONS, state="readonly", bg=BG_SURFACE_CARD)
        cur_shift = str(self.schedule.get("shift_name") or "")
        preset_idx = next((i for i, opt in enumerate(SHIFT_OPTIONS[:-1]) if opt.split("[")[0].strip() == cur_shift), len(SHIFT_OPTIONS) - 1)
        self.cb_shift.current(preset_idx)
        ep_wrap.pack(fill="x", pady=(0, scale_dpi(SP_12)))
        self.cb_shift.bind("<<ComboboxSelected>>", lambda e: _apply_shift_preset(self.cb_shift.get(), self.ent_start_time, self.ent_end_time, self.ent_grace), add="+")

        # Jam Masuk / Pulang / Toleransi (3 kolom)
        grid_tm = tk.Frame(inner, bg=BG_SURFACE_CARD)
        grid_tm.pack(fill="x", pady=(0, scale_dpi(SP_12)))
        for idx_c in range(3):
            grid_tm.columnconfigure(idx_c, weight=1, uniform="ecol")

        c_tin = tk.Frame(grid_tm, bg=BG_SURFACE_CARD)
        c_tin.grid(row=0, column=0, sticky="ew", padx=(0, scale_dpi(SP_4)))
        tk.Label(c_tin, text="Jam Masuk", font=FONT_LABEL, fg=TEXT_PRIMARY, bg=BG_SURFACE_CARD, anchor="w").pack(fill="x", pady=(0, scale_dpi(SP_4)))
        tin_wrap, self.ent_start_time = create_text_input(c_tin)
        self.ent_start_time.insert(0, str(self.schedule.get("start_time") or "07:00:00"))
        tin_wrap.pack(fill="x")

        c_tout = tk.Frame(grid_tm, bg=BG_SURFACE_CARD)
        c_tout.grid(row=0, column=1, sticky="ew", padx=(scale_dpi(SP_4), scale_dpi(SP_4)))
        tk.Label(c_tout, text="Jam Pulang", font=FONT_LABEL, fg=TEXT_PRIMARY, bg=BG_SURFACE_CARD, anchor="w").pack(fill="x", pady=(0, scale_dpi(SP_4)))
        tout_wrap, self.ent_end_time = create_text_input(c_tout)
        self.ent_end_time.insert(0, str(self.schedule.get("end_time") or "15:00:00"))
        tout_wrap.pack(fill="x")

        c_tgr = tk.Frame(grid_tm, bg=BG_SURFACE_CARD)
        c_tgr.grid(row=0, column=2, sticky="ew", padx=(scale_dpi(SP_4), 0))
        tk.Label(c_tgr, text="Toleransi (Mnt)", font=FONT_LABEL, fg=TEXT_PRIMARY, bg=BG_SURFACE_CARD, anchor="w").pack(fill="x", pady=(0, scale_dpi(SP_4)))
        tgr_wrap, self.ent_grace = create_text_input(c_tgr)
        self.ent_grace.insert(0, str(self.schedule.get("grace_period_minutes", 5)))
        tgr_wrap.pack(fill="x")

        # Catatan
        tk.Label(inner, text="Catatan (opsional)", font=FONT_LABEL, fg=TEXT_PRIMARY, bg=BG_SURFACE_CARD, anchor="w").pack(fill="x", pady=(0, scale_dpi(SP_4)))
        n_wrap, self.ent_notes = create_text_input(inner)
        if self.schedule.get("notes"):
            self.ent_notes.insert(0, str(self.schedule.get("notes")))
        n_wrap.pack(fill="x")

    def _build_footer(self):
        create_btn_primary(self.bottom_bar, text="Simpan Perubahan", command=self._do_save, size="sm").pack(side="right", padx=(SP_8, 0))

    def _do_save(self):
        sch_id = self.schedule.get("id")
        if not sch_id:
            return
        st_idx = self.cb_store.current()
        store_id = self.stores[st_idx].get("id", self.schedule.get("store_id", 1)) if (self.stores and 0 <= st_idx < len(self.stores)) else self.schedule.get("store_id", 1)

        sel_preset = self.cb_shift.get()
        if sel_preset == "Kustom...":
            shift_name = self.schedule.get("shift_name") or "Kustom"
        else:
            shift_name = sel_preset.split("[")[0].strip() if "[" in sel_preset else sel_preset.strip()

        start_time = self.ent_start_time.get().strip()
        end_time = self.ent_end_time.get().strip()
        if not start_time or not end_time:
            messagebox.showwarning("Jam Kerja Kosong", "Jam masuk dan jam pulang harus diisi.", parent=self)
            return
        try:
            grace = int(self.ent_grace.get().strip() or "0")
        except ValueError:
            grace = 5

        payload = {
            "store_id": store_id,
            "shift_name": shift_name,
            "start_time": start_time,
            "end_time": end_time,
            "grace_period_minutes": grace,
            "notes": self.ent_notes.get().strip() or None,
        }

        def run_api():
            return api_client.update_schedule(int(sch_id), payload)

        def on_done(res, err):
            if not self.winfo_exists():
                return
            if err:
                messagebox.showerror("Gagal Edit Jadwal", f"Terjadi kesalahan: {err}", parent=self)
                return
            msg = res.get("message", "Jadwal kerja berhasil diperbarui.")
            messagebox.showinfo("Jadwal Diperbarui", msg, parent=self)
            self.close_modal()
            if self.on_success_callback:
                self.on_success_callback()

        run_in_background(
            run_api,
            on_done=lambda res: on_done(res, None),
            on_error=lambda err: on_done(None, err),
            root=self,
        )


class EmployeeScheduleView(tk.Frame):
    """
    Halaman Utama Pengelolaan Jadwal Kerja & Shift Roster Karyawan.
    """

    def __init__(self, parent, main_app=None):
        super().__init__(parent, bg=BG_MAIN)
        self.main_app = main_app

        self.current_page = 1
        self.page_size = 100
        self.total_records = 0
        self.all_records_cache: List[Dict[str, Any]] = []

        self.stores_data: List[Dict[str, Any]] = []
        self.users_data: List[Dict[str, Any]] = []

        self._build_ui()
        self._init_data()

    def _build_ui(self):
        container = tk.Frame(self, bg=BG_MAIN, padx=SP_16, pady=SP_12)
        container.pack(fill="both", expand=True)

        # 1. KPI Cards (Ringkasan Roster)
        kpi_frame = tk.Frame(container, bg=BG_MAIN)
        kpi_frame.pack(fill="x", pady=(0, SP_8))
        for col in range(4):
            kpi_frame.columnconfigure(col, weight=1)

        self.kpi_labels = {}
        kpi_defs = [
            ("total_schedules", "TOTAL JADWAL ROSTER", "0 Shift", COLOR_CYAN),
            ("unique_emps", "KARYAWAN TERJADWAL", "0 Orang", COLOR_GREEN),
            ("dominant_shift", "SHIFT TERBANYAK", "-", COLOR_YELLOW),
            ("off_days", "HARI LIBUR (OFF)", "0 Hari", COLOR_BLUE)
        ]

        for col_idx, (key, title, def_val, text_color) in enumerate(kpi_defs):
            c = ctk.CTkFrame(kpi_frame, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
            c.grid(row=0, column=col_idx, sticky="ew", padx=(SP_4 if col_idx > 0 else 0, SP_4 if col_idx < 3 else 0))

            inner = tk.Frame(c, bg=BG_SURFACE_CARD, padx=SP_12, pady=SP_8)
            inner.pack(fill="both", expand=True)

            tk.Label(inner, text=title, font=FONT_LABEL, fg=TEXT_MUTED, bg=BG_SURFACE_CARD).pack(anchor="w")
            lbl_v = tk.Label(inner, text=def_val, font=FONT_SECTION, fg=text_color, bg=BG_SURFACE_CARD)
            lbl_v.pack(anchor="w", pady=(SP_4, 0))
            self.kpi_labels[key] = lbl_v

        # 2. Header daftar 2 baris (tanpa judul di atas toolbar, tanpa Segarkan; padding 16px, tinggi kontrol 40px)
        (
            _hdr_card,
            self._action_bar,
            grp_primary,
            grp_selection,
            grp_data,
            r2,
            self.lbl_count,
        ) = build_list_header(container, noun="jadwal")
        self._toolbar_groups = self._action_bar._toolbar_groups

        # Row 1: Tombol Aksi
        make_toolbar_button(
            grp_primary, create_btn_primary, text="Tambah Jadwal Shift", command=self._open_batch_modal
        )
        self.btn_edit = make_toolbar_button(
            grp_selection, create_btn_secondary, text="Edit", command=self._open_edit_modal, gap=SP_8
        )
        self.btn_edit.configure(state="disabled")
        self.btn_delete_sel = make_toolbar_button(
            grp_selection, create_btn_delete_outline, text="Hapus", command=self._delete_selected
        )
        self.btn_delete_sel.configure(state="disabled")

        make_toolbar_button(
            grp_data, create_btn_secondary, text="Salin Minggu Lalu", command=self._open_copy_week_modal, gap=SP_8
        )
        make_toolbar_button(
            grp_data, create_btn_outline, text="Excel", command=self._export_excel, gap=SP_8
        )
        make_toolbar_button(
            grp_data, create_btn_outline, text="CSV", command=self._export_csv
        )

        # Row 2: Filter Controls (tinggi seragam 40px)
        today = get_today_wib()
        start_def = today.strftime("%Y-%m-%d")
        end_def = _end_of_next_month(today).strftime("%Y-%m-%d")

        ds_filter_label(r2, text="Periode:").pack(side="left", padx=(0, SP_4))
        date_range = tk.Frame(r2, bg=BG_SURFACE_CARD)
        self.ent_start_date = pack_filter_control(
            date_range, ds_search_entry, placeholder="", font=FONT_SMALL, width=105, gap=SP_4, width_px=112
        )
        self.ent_start_date.insert(0, start_def)
        pack_filter_control(
            date_range, create_btn_datepicker, target_entry=self.ent_start_date, size="filter", gap=SP_4
        )
        tk.Label(date_range, text="s.d", font=FONT_MICRO, fg=TEXT_MUTED, bg=BG_SURFACE_CARD).pack(side="left", padx=(0, SP_4))
        self.ent_end_date = pack_filter_control(
            date_range, ds_search_entry, placeholder="", font=FONT_SMALL, width=105, gap=SP_4, width_px=112
        )
        self.ent_end_date.insert(0, end_def)
        pack_filter_control(
            date_range, create_btn_datepicker, target_entry=self.ent_end_date, size="filter", gap=0
        )
        date_range.pack(side="left", padx=(0, SP_8))

        ds_filter_label(r2, text="Toko:").pack(side="left", padx=(0, SP_4))
        self.cb_filter_store = pack_filter_control(
            r2, ds_filter_combobox, values=["Semua Toko"], width=16, width_px=165
        )
        self.cb_filter_store.current(0)

        ds_filter_label(r2, text="Shift:").pack(side="left", padx=(0, SP_4))
        self.cb_filter_shift = pack_filter_control(
            r2,
            ds_filter_combobox,
            values=["Semua Shift", "Shift 1 (Pagi)", "Shift 2 (Siang)", "Shift 3 (Malam)", "General / Office", "Libur (OFF)"],
            width=18,
            width_px=175,
        )
        self.cb_filter_shift.current(0)

        ds_filter_label(r2, text="Cari:").pack(side="left", padx=(0, SP_4))
        self.ent_search = pack_filter_control(
            r2, ds_search_entry, placeholder_text="Nama / NIK...", font=FONT_SMALL, width=140, width_px=175
        )
        self.ent_search.bind("<Return>", lambda e: self.load_data())

        pack_filter_control(r2, ds_filter_button, text="Tampilkan", style="secondary", command=self.load_data, gap=0)

        # 3. Main Card Container (Tabel & Paginator)
        main_card = ctk.CTkFrame(container, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        main_card.pack(fill="both", expand=True)

        # 4. Table Treeview Container
        table_frame = tk.Frame(main_card, bg=BG_SURFACE_CARD, padx=SP_16)
        table_frame.pack(fill="both", expand=True, pady=(SP_8, SP_4))

        columns = (
            "id", "no", "schedule_date", "day_name", "nik", "user_name",
            "user_role", "store_name", "shift_name", "work_hours", "grace_period", "notes"
        )
        self.tree = ttk.Treeview(table_frame, columns=columns, show="headings", selectmode="extended")

        col_defs = [
            ("id", "ID", 0, "center"),
            ("no", "No", 45, "center"),
            ("schedule_date", "Tanggal", 95, "center"),
            ("day_name", "Hari", 75, "center"),
            ("nik", "NIK Karyawan", 110, "center"),
            ("user_name", "Nama Karyawan", 180, "w"),
            ("user_role", "Bagian / Jabatan", 120, "w"),
            ("store_name", "Toko / Cabang", 120, "w"),
            ("shift_name", "Nama Shift", 130, "w"),
            ("work_hours", "Jam Rencana", 110, "center"),
            ("grace_period", "Toleransi", 75, "center"),
            ("notes", "Catatan", 180, "w"),
        ]

        for col_id, heading, width, align in col_defs:
            self.tree.heading(col_id, text=heading, anchor=align)
            self.tree.column(col_id, width=width, minwidth=width, anchor=align)

        # Sembunyikan kolom ID
        self.tree.column("id", width=0, stretch=False)

        setup_data_table(self.tree, flex_cols=("user_name", "notes"))

        v_scroll = ttk.Scrollbar(table_frame, orient="vertical", command=self.tree.yview)
        h_scroll = ttk.Scrollbar(table_frame, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=v_scroll.set, xscrollcommand=h_scroll.set)

        self.tree.grid(row=0, column=0, sticky="nsew")
        v_scroll.grid(row=0, column=1, sticky="ns")
        h_scroll.grid(row=1, column=0, sticky="ew")

        table_frame.rowconfigure(0, weight=1)
        table_frame.columnconfigure(0, weight=1)

        # Tags warna status
        self.tree.tag_configure("shift_pagi", foreground=COLOR_BLUE)
        self.tree.tag_configure("shift_siang", foreground=COLOR_WARNING)
        self.tree.tag_configure("shift_malam", foreground=COLOR_PRIMARY)
        self.tree.tag_configure("shift_office", foreground=COLOR_GREEN)
        self.tree.tag_configure("shift_off", foreground=COLOR_RED)
        self.tree.bind(
            "<Double-1>",
            lambda e: self._open_edit_modal() if self.tree.identify_region(e.x, e.y) == "cell" else None,
        )
        self.tree.bind("<<TreeviewSelect>>", lambda _e: self._sync_selection_buttons())

        # 5. Paginator Footer
        self.paginator = TablePaginator(main_card, page_size=self.page_size, on_page_changed_callback=self._on_page_changed)
        self.paginator.pack(fill="x", padx=SP_16, pady=(0, SP_8))

    def _sync_selection_buttons(self):
        sel_len = len(self.tree.selection())
        if hasattr(self, "btn_edit") and self.btn_edit.winfo_exists():
            self.btn_edit.configure(state="normal" if sel_len == 1 else "disabled")
        if hasattr(self, "btn_delete_sel") and self.btn_delete_sel.winfo_exists():
            self.btn_delete_sel.configure(state="normal" if sel_len >= 1 else "disabled")

    def _init_data(self):
        def fetch_masters():
            return _fetch_schedule_masters()

        def on_done(res, err):
            if not self.winfo_exists():
                return
            if err:
                logger.error(f"Gagal inisialisasi master jadwal karyawan: {err}")
            elif res:
                stores, users, errors = res
                self.stores_data = stores
                self.users_data = users

                # Update combobox toko
                st_names = ["Semua Toko"] + [s.get("name", f"Store #{s.get('id')}") for s in self.stores_data]
                self.cb_filter_store.configure(values=st_names)

                modal = getattr(self, "_active_batch_modal", None)
                if modal and modal.winfo_exists():
                    err_msg = "; ".join(errors) if errors else None
                    modal.apply_masters(self.stores_data, self.users_data, error_msg=err_msg)

            self.load_data()

        run_in_background(
            fetch_masters,
            on_done=lambda res: on_done(res, None),
            on_error=lambda err: on_done(None, err),
            root=self,
        )

    def load_data(self):
        """Memuat daftar jadwal kerja karyawan dari server dengan filter aktif."""
        self.current_page = 1
        self.paginator.current_page = 1
        self._fetch_records()

    def _on_page_changed(self):
        self.current_page = self.paginator.current_page
        self.page_size = self.paginator.page_size
        self._fetch_records()

    def _fetch_records(self):
        # Parse filter tanggal (mendukung YYYY-MM-DD maupun DD/MM/YYYY)
        start_date_str = None
        end_date_str = None
        try:
            start_date_str = _parse_date_input(self.ent_start_date.get()).strftime("%Y-%m-%d")
        except Exception:
            pass

        try:
            end_date_str = _parse_date_input(self.ent_end_date.get()).strftime("%Y-%m-%d")
        except Exception:
            pass

        # Filter toko
        store_id = None
        st_idx = self.cb_filter_store.current()
        if st_idx > 0 and self.stores_data:
            store_id = self.stores_data[st_idx - 1].get("id")

        # Filter shift
        shift_name = None
        sh_val = self.cb_filter_shift.get()
        if sh_val != "Semua Shift":
            shift_name = sh_val

        # Search
        search = self.ent_search.get().strip() or None

        def run_api():
            return api_client.get_schedules(
                store_id=store_id,
                start_date=start_date_str,
                end_date=end_date_str,
                shift_name=shift_name,
                search=search,
                page=self.current_page,
                limit=self.page_size
            )

        def on_done(res, err):
            if not self.winfo_exists():
                return
            if err:
                logger.error(f"Gagal memuat daftar jadwal karyawan: {err}")
                return

            if isinstance(res, dict):
                items = res.get("items", [])
                total = res.get("total_count", len(items))
            else:
                items = res if isinstance(res, list) else []
                total = len(items)

            self.all_records_cache = items
            self.total_records = total
            self._render_table(items)
            self._update_kpi(items)
            self.paginator.update_pagination(total)

        run_in_background(
            run_api,
            on_done=lambda res: on_done(res, None),
            on_error=lambda err: on_done(None, err),
            root=self,
        )

    def _render_table(self, records: List[Dict[str, Any]]):
        for item in self.tree.get_children():
            self.tree.delete(item)

        start_no = (self.current_page - 1) * self.page_size + 1

        for idx, r in enumerate(records):
            s_date_str = r.get("schedule_date") or "-"
            # Cari nama hari
            day_name = "-"
            try:
                dt_obj = datetime.datetime.strptime(str(s_date_str)[:10], "%Y-%m-%d").date()
                day_name = INDONESIAN_DAY_NAMES[dt_obj.weekday()]
                date_formatted = dt_obj.strftime("%d/%m/%Y")
            except Exception:
                date_formatted = s_date_str

            s_name = r.get("shift_name", "-")
            start_t = str(r.get("start_time", ""))[:5]
            end_t = str(r.get("end_time", ""))[:5]
            work_hours = f"{start_t} - {end_t}" if start_t and end_t else "-"
            grace = f"{r.get('grace_period_minutes', 5)} mnt"

            # Tentukan tag style
            tag = ""
            if "Pagi" in s_name or "1" in s_name:
                tag = "shift_pagi"
            elif "Siang" in s_name or "2" in s_name:
                tag = "shift_siang"
            elif "Malam" in s_name or "3" in s_name:
                tag = "shift_malam"
            elif "Libur" in s_name or "OFF" in s_name.upper():
                tag = "shift_off"
            elif "Office" in s_name or "General" in s_name:
                tag = "shift_office"

            tags = (tag,) if tag else ()

            values = (
                r.get("id"),
                start_no + idx,
                date_formatted,
                day_name,
                r.get("display_nik") or r.get("nik") or "-",
                r.get("user_name", "-"),
                r.get("user_role", "-"),
                r.get("store_name", "-"),
                s_name,
                work_hours,
                grace,
                r.get("notes") or "-"
            )
            self.tree.insert("", "end", values=values, tags=tags)
        set_list_count_text(self.lbl_count, len(records), self.total_records, "jadwal")
        self._sync_selection_buttons()

    def _update_kpi(self, records: List[Dict[str, Any]]):
        total = self.total_records
        self.kpi_labels["total_schedules"].config(text=f"{total} Shift")

        unique_emps = set(r.get("user_id") for r in records if r.get("user_id"))
        self.kpi_labels["unique_emps"].config(text=f"{len(unique_emps)} Orang")

        # Cari shift paling sering
        shift_counts = {}
        off_count = 0
        for r in records:
            s = r.get("shift_name", "-")
            shift_counts[s] = shift_counts.get(s, 0) + 1
            if "Libur" in s or "OFF" in s.upper():
                off_count += 1

        top_shift = max(shift_counts.items(), key=lambda x: x[1])[0] if shift_counts else "-"
        self.kpi_labels["dominant_shift"].config(text=str(top_shift)[:20])
        self.kpi_labels["off_days"].config(text=f"{off_count} Hari")

    def _expand_filter_and_reload(self, start_date: Optional[datetime.date] = None, end_date: Optional[datetime.date] = None):
        """Perluas rentang filter agar seluruh jadwal yang baru disimpan/disalin langsung tampil."""
        if start_date is not None:
            try:
                curr_s = _parse_date_input(self.ent_start_date.get())
            except Exception:
                curr_s = None
            if curr_s is None or start_date < curr_s:
                self.ent_start_date.delete(0, "end")
                self.ent_start_date.insert(0, start_date.strftime("%Y-%m-%d"))
        if end_date is not None:
            try:
                curr_e = _parse_date_input(self.ent_end_date.get())
            except Exception:
                curr_e = None
            if curr_e is None or end_date > curr_e:
                self.ent_end_date.delete(0, "end")
                self.ent_end_date.insert(0, end_date.strftime("%Y-%m-%d"))
        self.load_data()

    def _open_batch_modal(self):
        """Membuka dialog pembuatan jadwal massal."""
        self._active_batch_modal = BatchScheduleModal(
            self,
            stores=self.stores_data,
            users=self.users_data,
            on_success_callback=self._expand_filter_and_reload
        )

    def _open_copy_week_modal(self):
        """Membuka dialog salin jadwal mingguan."""
        CopyWeekModal(
            self,
            stores=self.stores_data,
            on_success_callback=self._expand_filter_and_reload
        )

    def _open_edit_modal(self):
        """Membuka dialog edit untuk 1 jadwal kerja terpilih."""
        selected_items = self.tree.selection()
        if len(selected_items) != 1:
            messagebox.showwarning("Pilih 1 Jadwal", "Pilih tepat 1 baris jadwal yang ingin diedit.", parent=self)
            return

        vals = self.tree.item(selected_items[0], "values")
        if not vals or not str(vals[0]).isdigit():
            return
        sch_id = int(vals[0])
        rec = next((r for r in self.all_records_cache if r.get("id") == sch_id), None)
        if not rec:
            messagebox.showwarning("Data Tidak Ditemukan", "Detail jadwal tidak ditemukan. Silakan Segarkan data.", parent=self)
            return

        EditScheduleModal(
            self,
            schedule=rec,
            stores=self.stores_data,
            on_success_callback=self.load_data
        )

    def _delete_selected(self):
        """Menghapus jadwal kerja yang dipilih."""
        selected_items = self.tree.selection()
        if not selected_items:
            messagebox.showwarning("Pilih Data", "Pilih minimal 1 baris jadwal yang ingin dihapus.", parent=self)
            return

        ids_to_delete = []
        for item in selected_items:
            vals = self.tree.item(item, "values")
            if vals and len(vals) > 0 and str(vals[0]).isdigit():
                ids_to_delete.append(int(vals[0]))

        if not ids_to_delete:
            return

        confirm = messagebox.askyesno(
            "Konfirmasi Hapus",
            f"Apakah Anda yakin ingin menghapus {len(ids_to_delete)} jadwal kerja terpilih?",
            parent=self
        )
        if not confirm:
            return

        def run_api():
            return api_client.batch_delete_schedules(ids_to_delete)

        def on_done(res, err):
            if not self.winfo_exists():
                return
            if err:
                messagebox.showerror("Gagal Hapus", f"Terjadi kesalahan saat menghapus: {err}", parent=self)
                return
            messagebox.showinfo("Sukses", res.get("message", "Jadwal berhasil dihapus."), parent=self)
            self.load_data()

        run_in_background(
            run_api,
            on_done=lambda res: on_done(res, None),
            on_error=lambda err: on_done(None, err),
            root=self,
        )

    def _export_csv(self):
        """Ekspor data tabel jadwal saat ini ke file CSV."""
        if not self.all_records_cache:
            messagebox.showwarning("Data Kosong", "Tidak ada data jadwal untuk diekspor.", parent=self)
            return

        file_path = filedialog.asksaveasfilename(
            defaultextension=".csv",
            filetypes=[("CSV UTF-8", "*.csv")],
            initialfile=f"jadwal_kerja_karyawan_{today_wib().strftime('%Y%m%d')}.csv"
        )
        if not file_path:
            return

        try:
            headers = [
                "No", "Tanggal", "Hari", "NIK", "Nama Karyawan",
                "Jabatan", "Toko", "Shift", "Jam Rencana", "Toleransi (Mnt)", "Catatan"
            ]
            rows = []
            for idx, r in enumerate(self.all_records_cache, start=1):
                s_date_str = r.get("schedule_date") or "-"
                day_name = "-"
                try:
                    dt_obj = datetime.datetime.strptime(str(s_date_str)[:10], "%Y-%m-%d").date()
                    day_name = INDONESIAN_DAY_NAMES[dt_obj.weekday()]
                    date_formatted = dt_obj.strftime("%d/%m/%Y")
                except Exception:
                    date_formatted = s_date_str

                start_t = str(r.get("start_time", ""))[:5]
                end_t = str(r.get("end_time", ""))[:5]
                work_hours = f"{start_t} - {end_t}" if start_t and end_t else "-"

                rows.append([
                    idx,
                    date_formatted,
                    day_name,
                    r.get("display_nik") or r.get("nik") or "-",
                    r.get("user_name", "-"),
                    r.get("user_role", "-"),
                    r.get("store_name", "-"),
                    r.get("shift_name", "-"),
                    work_hours,
                    r.get("grace_period_minutes", 5),
                    r.get("notes") or "-"
                ])
            export_records_to_csv(file_path, headers, rows)

            messagebox.showinfo("Ekspor Berhasil", f"File CSV berhasil disimpan ke:\n{file_path}", parent=self)
        except Exception as e:
            messagebox.showerror("Ekspor Gagal", f"Terjadi kesalahan saat menulis CSV: {e}", parent=self)

    def _export_excel(self):
        """Ekspor data tabel jadwal saat ini ke file Excel (.xlsx)."""
        if not HAS_OPENPYXL:
            messagebox.showwarning("OpenPyXL Tidak Ditemukan", "Modul openpyxl diperlukan untuk export Excel. Gunakan CSV.", parent=self)
            return

        if not self.all_records_cache:
            messagebox.showwarning("Data Kosong", "Tidak ada data jadwal untuk diekspor.", parent=self)
            return

        file_path = filedialog.asksaveasfilename(
            defaultextension=".xlsx",
            filetypes=[("Excel Spreadsheet", "*.xlsx")],
            initialfile=f"jadwal_kerja_karyawan_{today_wib().strftime('%Y%m%d')}.xlsx"
        )
        if not file_path:
            return

        try:
            openpyxl, Font, PatternFill, Alignment, Border, Side, get_column_letter = load_openpyxl()
            wb = openpyxl.Workbook()
            ws = wb.active
            ws.title = "Jadwal Shift Karyawan"

            # Title Header
            ws.merge_cells("A1:K1")
            ws["A1"] = "JADWAL KERJA & SHIFT ROSTER KARYAWAN TOKOKU"
            ws["A1"].font = Font(name="Segoe UI", size=14, bold=True, color="0F766E")
            ws["A1"].alignment = Alignment(horizontal="center", vertical="center")

            ws.merge_cells("A2:K2")
            ws["A2"] = f"Dicetak pada: {now_wib().strftime('%d/%m/%Y %H:%M:%S')} WIB"
            ws["A2"].font = Font(name="Segoe UI", size=9, italic=True, color="64748B")
            ws["A2"].alignment = Alignment(horizontal="center", vertical="center")

            # Column Headers
            headers = [
                "No", "Tanggal", "Hari", "NIK", "Nama Karyawan",
                "Bagian / Jabatan", "Toko / Cabang", "Nama Shift", "Jam Kerja Rencana", "Toleransi", "Catatan"
            ]
            ws.append([])  # Baris 3 kosong

            header_row = 4
            for col_idx, h_text in enumerate(headers, start=1):
                cell = ws.cell(row=header_row, column=col_idx, value=h_text)
                cell.font = Font(name="Segoe UI", size=10, bold=True, color="FFFFFF")
                cell.fill = PatternFill(start_color="0F766E", end_color="0F766E", fill_type="solid")
                cell.alignment = Alignment(horizontal="center", vertical="center")

            thin_border = Border(
                left=Side(style="thin", color="CBD5E1"),
                right=Side(style="thin", color="CBD5E1"),
                top=Side(style="thin", color="CBD5E1"),
                bottom=Side(style="thin", color="CBD5E1")
            )

            # Rows
            for idx, r in enumerate(self.all_records_cache, start=1):
                s_date_str = r.get("schedule_date") or "-"
                day_name = "-"
                try:
                    dt_obj = datetime.datetime.strptime(str(s_date_str)[:10], "%Y-%m-%d").date()
                    day_name = INDONESIAN_DAY_NAMES[dt_obj.weekday()]
                    date_formatted = dt_obj.strftime("%d/%m/%Y")
                except Exception:
                    date_formatted = s_date_str

                start_t = str(r.get("start_time", ""))[:5]
                end_t = str(r.get("end_time", ""))[:5]
                work_hours = f"{start_t} - {end_t}" if start_t and end_t else "-"

                row_vals = [
                    idx,
                    date_formatted,
                    day_name,
                    r.get("display_nik") or r.get("nik") or "-",
                    r.get("user_name", "-"),
                    r.get("user_role", "-"),
                    r.get("store_name", "-"),
                    r.get("shift_name", "-"),
                    work_hours,
                    f"{r.get('grace_period_minutes', 5)} mnt",
                    r.get("notes") or "-"
                ]

                r_idx = header_row + idx
                for c_idx, val in enumerate(sanitize_excel_row(row_vals), start=1):
                    cell = ws.cell(row=r_idx, column=c_idx, value=val)
                    cell.font = Font(name="Segoe UI", size=9)
                    cell.border = thin_border
                    if c_idx in [1, 2, 3, 4, 9, 10]:
                        cell.alignment = Alignment(horizontal="center", vertical="center")
                    else:
                        cell.alignment = Alignment(horizontal="left", vertical="center")

                    # Zebra
                    if idx % 2 == 0:
                        cell.fill = PatternFill(start_color="F8FAFC", end_color="F8FAFC", fill_type="solid")

            # Auto-fit column widths
            for col in ws.columns:
                max_len = max(len(str(cell.value or "")) for cell in col)
                col_letter = get_column_letter(col[0].column)
                ws.column_dimensions[col_letter].width = max(max_len + 4, 12)

            wb.save(file_path)
            messagebox.showinfo("Ekspor Berhasil", f"File Excel berhasil disimpan ke:\n{file_path}", parent=self)
        except Exception as e:
            messagebox.showerror("Ekspor Gagal", f"Terjadi kesalahan saat menulis Excel: {e}", parent=self)
