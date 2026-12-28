"""
⚡ MODUL PENGAJUAN CUTI, IZIN, SAKIT & LEMBUR KARYAWAN (HRIS)
=============================================================================
Antarmuka terpadu dalam Kanvas Utama MainWindow untuk:
1. Pengajuan Cuti Tahunan, Izin Pribadi, Sakit (lampiran surat dokter), & Cuti Khusus
2. Pengajuan Lembur Terencana (Surat Perintah Kerja Lembur / SPKL)
3. Persetujuan (Approve / Reject / Cancel) oleh Supervisor / Admin
4. Monitoring & Pengaturan Kuota Cuti Tahunan karyawan
=============================================================================
"""

import io
import base64
import datetime
import tkinter as tk
from tkinter import ttk, messagebox, filedialog, simpledialog
from typing import Any, Dict, List, Optional
import customtkinter as ctk
from PIL import Image, ImageOps

from desktop.styles import (
    BG_MAIN, BG_SURFACE_CARD, BG_INPUT_FIELD, BORDER_DEFAULT,
    TEXT_PRIMARY, TEXT_SECONDARY, TEXT_MUTED,
    COLOR_BLUE, COLOR_CYAN, COLOR_GREEN, COLOR_RED, COLOR_WARNING, COLOR_YELLOW,
    FONT_NAME, FONT_SUB_SECTION,
    setup_treeview_zebra_striping, get_zebra_tag, attach_focus_lifecycle, scale_dpi
)
from desktop.spacing import SP_4, SP_8, SP_12, SP_16
from desktop.design_system import (
    build_page_container, build_list_header, make_toolbar_button,
    pack_filter_control, set_list_count_text, build_tree_card,
    create_combobox_input, create_text_input, fit_modal_height,
    ds_filter_label, ds_filter_combobox, ds_search_entry, ds_filter_button
)
from desktop.api_client import api_client, non_blocking_busy, run_in_background, ForbiddenError
from desktop.locale_id import today_wib, get_today_wib
from desktop.logger import get_logger
from desktop.views.button_helper import (
    create_btn_primary, create_btn_secondary, create_btn_success,
    create_btn_danger, create_btn_delete_outline, create_btn_edit,
    create_btn_datepicker, create_tab_button, set_tab_button_state
)
from desktop.views.modal_helper import StandardModal
from desktop.views.pagination_helper import TablePaginator
from desktop.styles import FONT_LABEL, FONT_MICRO, FONT_SECTION, FONT_SMALL

logger = get_logger("tokoku.gui.employee_leave")

LEAVE_OPTIONS = [
    ("ANNUAL_LEAVE", "Cuti Tahunan (ANNUAL_LEAVE)"),
    ("PERMIT", "Izin Pribadi (PERMIT)"),
    ("SICK", "Sakit / Surat Dokter (SICK)"),
    ("SPECIAL_LEAVE", "Cuti Khusus (SPECIAL_LEAVE)"),
]

STATUS_LABELS = {
    "PENDING": ("Menunggu", "st_pending"),
    "APPROVED": ("Disetujui", "st_approved"),
    "REJECTED": ("Ditolak", "st_rejected"),
    "CANCELLED": ("Dibatalkan", "st_rejected"),
}


def _fetch_hr_masters():
    stores = api_client.get_stores() or []
    try:
        users = api_client.get_users() or []
    except ForbiddenError:
        opts = api_client.get_attendance_staff_options() or {}
        users = opts.get("users", []) if isinstance(opts, dict) else []
        if not stores and isinstance(opts, dict):
            stores = opts.get("stores", []) or []
    return stores, users


def _encode_attachment_uri(file_path: str) -> str:
    img = Image.open(file_path)
    img = ImageOps.exif_transpose(img)
    if img.mode in ("RGBA", "LA", "P"):
        rgba = img.convert("RGBA")
        bg = Image.new("RGB", rgba.size, (255, 255, 255))
        bg.paste(rgba, mask=rgba.split()[3])
        rgb = bg
    else:
        rgb = img.convert("RGB")
    rgb.thumbnail((960, 960), Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    rgb.save(buf, format="JPEG", quality=82, optimize=True)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode("ascii")


def _mk_entry(parent, value: str = "", placeholder: str = "", width: Optional[int] = None):
    ent = ds_search_entry(parent, placeholder_text=placeholder or "", width=width or 20, font=FONT_SMALL)
    if value:
        ent.insert(0, value)
    return ent


class LeaveRequestModal(StandardModal):
    """Modal Pengajuan Cuti, Izin, & Sakit Karyawan."""

    def __init__(self, parent, stores: List[Dict[str, Any]], users: List[Dict[str, Any]], current_user: Optional[Dict[str, Any]], is_manager: bool, on_success=None):
        self.stores = list(stores or [])
        self.active_users = [u for u in (users or []) if u.get("is_active", True)]
        self.current_user = current_user or {}
        self.is_manager = is_manager
        self.on_success = on_success
        self.attachment_uri: Optional[str] = None
        super().__init__(
            parent,
            title="Ajukan Cuti / Izin / Sakit Karyawan",
            subtitle="Pengajuan yang disetujui otomatis menyinkronkan Jadwal Shift dan Absensi.",
            icon_symbol="",
            width=600,
            height=520,
            resizable=False,
            scrollable=False,
        )
        self._build_body()
        self._build_footer()
        fit_modal_height(self, self._body_frame, parent)
        self._refresh_quota_badge()

    def _build_body(self):
        in_f = tk.Frame(self.card_container, bg=BG_SURFACE_CARD, padx=scale_dpi(SP_16), pady=scale_dpi(SP_16))
        in_f.pack(fill="both", expand=True)
        self._body_frame = in_f

        # 1. Karyawan
        tk.Label(in_f, text="Karyawan", font=FONT_LABEL, fg=TEXT_PRIMARY, bg=BG_SURFACE_CARD, anchor="w").pack(fill="x", pady=(0, scale_dpi(SP_4)))

        if not self.is_manager and self.current_user.get("id"):
            cur_id = self.current_user["id"]
            self.active_users = [u for u in self.active_users if u.get("id") == cur_id] or [{
                "id": cur_id,
                "full_name": self.current_user.get("full_name", self.current_user.get("username", "Saya")),
                "nik": self.current_user.get("nik") or "-",
                "store_id": self.current_user.get("store_id") or 1,
            }]
        user_vals = [f"{u.get('id')} - {u.get('full_name')} ({u.get('display_nik') or u.get('nik') or '-'})" for u in self.active_users]
        u_wrap, self.cb_user = create_combobox_input(in_f, values=user_vals, state="readonly", bg=BG_SURFACE_CARD)
        if user_vals:
            cur_uid = self.current_user.get("id")
            idx = next((i for i, u in enumerate(self.active_users) if u.get("id") == cur_uid), 0)
            self.cb_user.current(idx)
        u_wrap.pack(fill="x", pady=(0, scale_dpi(SP_4)))
        self.cb_user.bind("<<ComboboxSelected>>", lambda e: self._refresh_quota_badge(), add="+")

        # Badge Saldo Kuota
        self.lbl_quota = tk.Label(
            in_f, text="Memuat saldo kuota cuti tahunan...",
            font=FONT_LABEL, fg=COLOR_CYAN, bg=BG_SURFACE_CARD, anchor="w"
        )
        self.lbl_quota.pack(fill="x", pady=(0, scale_dpi(SP_12)))

        # 2. Jenis & Toko (2 kolom)
        grid_ts = tk.Frame(in_f, bg=BG_SURFACE_CARD)
        grid_ts.pack(fill="x", pady=(0, scale_dpi(SP_12)))
        grid_ts.columnconfigure(0, weight=1, uniform="col")
        grid_ts.columnconfigure(1, weight=1, uniform="col")

        c_type = tk.Frame(grid_ts, bg=BG_SURFACE_CARD)
        c_type.grid(row=0, column=0, sticky="ew", padx=(0, scale_dpi(SP_8)))
        tk.Label(c_type, text="Jenis Pengajuan", font=FONT_LABEL, fg=TEXT_PRIMARY, bg=BG_SURFACE_CARD, anchor="w").pack(fill="x", pady=(0, scale_dpi(SP_4)))
        t_wrap, self.cb_type = create_combobox_input(c_type, values=[lbl for _, lbl in LEAVE_OPTIONS], state="readonly", bg=BG_SURFACE_CARD)
        self.cb_type.current(0)
        t_wrap.pack(fill="x")

        c_store = tk.Frame(grid_ts, bg=BG_SURFACE_CARD)
        c_store.grid(row=0, column=1, sticky="ew", padx=(scale_dpi(SP_8), 0))
        tk.Label(c_store, text="Toko / Cabang", font=FONT_LABEL, fg=TEXT_PRIMARY, bg=BG_SURFACE_CARD, anchor="w").pack(fill="x", pady=(0, scale_dpi(SP_4)))
        store_vals = [f"{s.get('id')} - {s.get('name')}" for s in self.stores] or ["1 - Default Store"]
        s_wrap, self.cb_store = create_combobox_input(c_store, values=store_vals, state="readonly", bg=BG_SURFACE_CARD)
        self.cb_store.current(0)
        s_wrap.pack(fill="x")

        # 3. Rentang Tanggal (2 kolom)
        grid_dt = tk.Frame(in_f, bg=BG_SURFACE_CARD)
        grid_dt.pack(fill="x", pady=(0, scale_dpi(SP_12)))
        grid_dt.columnconfigure(0, weight=1, uniform="col")
        grid_dt.columnconfigure(1, weight=1, uniform="col")

        t_def = str(get_today_wib())
        c_sdate = tk.Frame(grid_dt, bg=BG_SURFACE_CARD)
        c_sdate.grid(row=0, column=0, sticky="ew", padx=(0, scale_dpi(SP_8)))
        tk.Label(c_sdate, text="Tanggal Mulai", font=FONT_LABEL, fg=TEXT_PRIMARY, bg=BG_SURFACE_CARD, anchor="w").pack(fill="x", pady=(0, scale_dpi(SP_4)))
        sd_row = tk.Frame(c_sdate, bg=BG_SURFACE_CARD)
        sd_row.pack(fill="x")
        sd_wrap, self.ent_start = create_text_input(sd_row)
        self.ent_start.insert(0, t_def)
        sd_wrap.pack(side="left", fill="x", expand=True, padx=(0, scale_dpi(SP_4)))
        create_btn_datepicker(sd_row, target_entry=self.ent_start, size="md", parent_modal=self).pack(side="left")

        c_edate = tk.Frame(grid_dt, bg=BG_SURFACE_CARD)
        c_edate.grid(row=0, column=1, sticky="ew", padx=(scale_dpi(SP_8), 0))
        tk.Label(c_edate, text="Tanggal Selesai", font=FONT_LABEL, fg=TEXT_PRIMARY, bg=BG_SURFACE_CARD, anchor="w").pack(fill="x", pady=(0, scale_dpi(SP_4)))
        ed_row = tk.Frame(c_edate, bg=BG_SURFACE_CARD)
        ed_row.pack(fill="x")
        ed_wrap, self.ent_end = create_text_input(ed_row)
        self.ent_end.insert(0, t_def)
        ed_wrap.pack(side="left", fill="x", expand=True, padx=(0, scale_dpi(SP_4)))
        create_btn_datepicker(ed_row, target_entry=self.ent_end, size="md", parent_modal=self).pack(side="left")

        # 4. Alasan
        tk.Label(in_f, text="Alasan / Keperluan", font=FONT_LABEL, fg=TEXT_PRIMARY, bg=BG_SURFACE_CARD, anchor="w").pack(fill="x", pady=(0, scale_dpi(SP_4)))
        rs_wrap, self.ent_reason = create_text_input(in_f)
        rs_wrap.pack(fill="x", pady=(0, scale_dpi(SP_12)))

        # 5. Lampiran Opsional
        tk.Label(in_f, text="Lampiran (Opsional)", font=FONT_LABEL, fg=TEXT_PRIMARY, bg=BG_SURFACE_CARD, anchor="w").pack(fill="x", pady=(0, scale_dpi(SP_4)))
        r6 = tk.Frame(in_f, bg=BG_SURFACE_CARD)
        r6.pack(fill="x")
        create_btn_secondary(r6, text="Pilih Foto Surat Dokter/Bukti", command=self._pick_attachment, size="sm").pack(side="left", padx=(0, scale_dpi(SP_8)))
        self.lbl_att = tk.Label(r6, text="Belum ada file", font=FONT_MICRO, fg=TEXT_MUTED, bg=BG_SURFACE_CARD)
        self.lbl_att.pack(side="left")

    def _selected_user_id(self) -> Optional[int]:
        val = self.cb_user.get()
        if val and " - " in val and val.split(" - ")[0].isdigit():
            return int(val.split(" - ")[0])
        return None

    def _refresh_quota_badge(self):
        uid = self._selected_user_id()
        if not uid:
            self.lbl_quota.configure(text="")
            return

        def _work():
            return api_client.get_leave_quota(uid)

        def _done(q):
            if not self.winfo_exists() or not isinstance(q, dict):
                return
            self.lbl_quota.configure(
                text=f"Saldo Cuti Tahunan {q.get('year')}: Sisa {q.get('remaining_days', 0)} / {q.get('annual_quota', 12)} hari (Terpakai: {q.get('used_days', 0)}, Pending: {q.get('pending_days', 0)})"
            )

        with non_blocking_busy():
            run_in_background(_work, on_done=_done, on_error=lambda e: None, root=self)

    def _pick_attachment(self):
        path = filedialog.askopenfilename(
            parent=self,
            title="Pilih Lampiran Surat Dokter / Bukti",
            filetypes=[("Gambar", "*.png *.jpg *.jpeg *.webp *.bmp"), ("Semua File", "*.*")],
        )
        if not path:
            return
        try:
            self.attachment_uri = _encode_attachment_uri(path)
            self.lbl_att.configure(text=path.rsplit("/", 1)[-1].rsplit("\\", 1)[-1][:28], fg=COLOR_GREEN)
        except Exception as exc:
            messagebox.showerror("Lampiran Gagal", f"Tidak dapat memproses gambar:\n{exc}", parent=self)

    def _build_footer(self):
        create_btn_primary(self.bottom_bar, text="Kirim Pengajuan", command=self._save, size="sm").pack(side="right")

    def _save(self):
        uid = self._selected_user_id()
        if not uid:
            messagebox.showwarning("Validasi", "Pilih karyawan terlebih dahulu.", parent=self)
            return
        reason = self.ent_reason.get().strip()
        if not reason:
            messagebox.showwarning("Validasi", "Alasan pengajuan wajib diisi.", parent=self)
            return
        s_val = self.cb_store.get()
        store_id = int(s_val.split(" - ")[0]) if (" - " in s_val and s_val.split(" - ")[0].isdigit()) else 1
        lt_code = LEAVE_OPTIONS[self.cb_type.current()][0] if 0 <= self.cb_type.current() < len(LEAVE_OPTIONS) else "ANNUAL_LEAVE"

        payload = {
            "user_id": uid,
            "store_id": store_id,
            "leave_type": lt_code,
            "start_date": self.ent_start.get().strip(),
            "end_date": self.ent_end.get().strip(),
            "reason": reason,
            "attachment": self.attachment_uri,
        }

        def _work():
            return api_client.create_leave(payload)

        def _done(res):
            if not self.winfo_exists():
                return
            messagebox.showinfo("Berhasil", "Pengajuan cuti/izin berhasil dikirim dan menunggu persetujuan.", parent=self)
            self.close_modal()
            if self.on_success:
                self.on_success()

        run_in_background(
            _work,
            on_done=_done,
            on_error=lambda e: messagebox.showerror("Gagal Mengajukan", str(e), parent=self) if self.winfo_exists() else None,
            root=self,
        )


class OvertimeRequestModal(StandardModal):
    """Modal Pengajuan Lembur Terencana (SPKL)."""

    def __init__(self, parent, stores: List[Dict[str, Any]], users: List[Dict[str, Any]], current_user: Optional[Dict[str, Any]], is_manager: bool, on_success=None):
        self.stores = list(stores or [])
        self.active_users = [u for u in (users or []) if u.get("is_active", True)]
        self.current_user = current_user or {}
        self.is_manager = is_manager
        self.on_success = on_success
        super().__init__(
            parent,
            title="Ajukan Surat Perintah Lembur (SPKL)",
            subtitle="Catat rencana jam lembur karyawan untuk disetujui Supervisor.",
            icon_symbol="",
            width=560,
            height=430,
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

        if not self.is_manager and self.current_user.get("id"):
            cur_id = self.current_user["id"]
            self.active_users = [u for u in self.active_users if u.get("id") == cur_id] or [{
                "id": cur_id,
                "full_name": self.current_user.get("full_name", "Saya"),
                "nik": self.current_user.get("nik") or "-",
            }]

        tk.Label(in_f, text="Karyawan", font=FONT_LABEL, fg=TEXT_PRIMARY, bg=BG_SURFACE_CARD, anchor="w").pack(fill="x", pady=(0, scale_dpi(SP_4)))
        user_vals = [f"{u.get('id')} - {u.get('full_name')} ({u.get('display_nik') or u.get('nik') or '-'})" for u in self.active_users]
        u_wrap, self.cb_user = create_combobox_input(in_f, values=user_vals, state="readonly", bg=BG_SURFACE_CARD)
        if user_vals:
            self.cb_user.current(0)
        u_wrap.pack(fill="x", pady=(0, scale_dpi(SP_12)))

        tk.Label(in_f, text="Toko / Cabang", font=FONT_LABEL, fg=TEXT_PRIMARY, bg=BG_SURFACE_CARD, anchor="w").pack(fill="x", pady=(0, scale_dpi(SP_4)))
        store_vals = [f"{s.get('id')} - {s.get('name')}" for s in self.stores] or ["1 - Default Store"]
        s_wrap, self.cb_store = create_combobox_input(in_f, values=store_vals, state="readonly", bg=BG_SURFACE_CARD)
        self.cb_store.current(0)
        s_wrap.pack(fill="x", pady=(0, scale_dpi(SP_12)))

        tk.Label(in_f, text="Tanggal Lembur", font=FONT_LABEL, fg=TEXT_PRIMARY, bg=BG_SURFACE_CARD, anchor="w").pack(fill="x", pady=(0, scale_dpi(SP_4)))
        d_row = tk.Frame(in_f, bg=BG_SURFACE_CARD)
        d_row.pack(fill="x", pady=(0, scale_dpi(SP_12)))
        d_wrap, self.ent_date = create_text_input(d_row)
        self.ent_date.insert(0, str(get_today_wib()))
        d_wrap.pack(side="left", fill="x", expand=True, padx=(0, scale_dpi(SP_4)))
        create_btn_datepicker(d_row, target_entry=self.ent_date, size="md", parent_modal=self).pack(side="left")

        grid_tm = tk.Frame(in_f, bg=BG_SURFACE_CARD)
        grid_tm.pack(fill="x", pady=(0, scale_dpi(SP_12)))
        grid_tm.columnconfigure(0, weight=1, uniform="col")
        grid_tm.columnconfigure(1, weight=1, uniform="col")

        c_in = tk.Frame(grid_tm, bg=BG_SURFACE_CARD)
        c_in.grid(row=0, column=0, sticky="ew", padx=(0, scale_dpi(SP_8)))
        tk.Label(c_in, text="Jam Mulai", font=FONT_LABEL, fg=TEXT_PRIMARY, bg=BG_SURFACE_CARD, anchor="w").pack(fill="x", pady=(0, scale_dpi(SP_4)))
        in_wrap, self.ent_in = create_text_input(c_in)
        self.ent_in.insert(0, "17:00:00")
        in_wrap.pack(fill="x")

        c_out = tk.Frame(grid_tm, bg=BG_SURFACE_CARD)
        c_out.grid(row=0, column=1, sticky="ew", padx=(scale_dpi(SP_8), 0))
        tk.Label(c_out, text="Jam Selesai", font=FONT_LABEL, fg=TEXT_PRIMARY, bg=BG_SURFACE_CARD, anchor="w").pack(fill="x", pady=(0, scale_dpi(SP_4)))
        out_wrap, self.ent_out = create_text_input(c_out)
        self.ent_out.insert(0, "20:00:00")
        out_wrap.pack(fill="x")

        tk.Label(in_f, text="Uraian Tugas", font=FONT_LABEL, fg=TEXT_PRIMARY, bg=BG_SURFACE_CARD, anchor="w").pack(fill="x", pady=(0, scale_dpi(SP_4)))
        rs_wrap, self.ent_reason = create_text_input(in_f)
        rs_wrap.pack(fill="x")

    def _build_footer(self):
        create_btn_primary(self.bottom_bar, text="Kirim Pengajuan Lembur", command=self._save, size="sm").pack(side="right", padx=(SP_8, 0))

    def _save(self):
        u_val = self.cb_user.get()
        if not u_val or " - " not in u_val:
            return
        reason = self.ent_reason.get().strip()
        if not reason:
            messagebox.showwarning("Validasi", "Uraian tugas lembur wajib diisi.", parent=self)
            return
        s_val = self.cb_store.get()
        payload = {
            "user_id": int(u_val.split(" - ")[0]),
            "store_id": int(s_val.split(" - ")[0]) if (" - " in s_val and s_val.split(" - ")[0].isdigit()) else 1,
            "overtime_date": self.ent_date.get().strip(),
            "start_time": self.ent_in.get().strip(),
            "end_time": self.ent_out.get().strip(),
            "reason": reason,
        }

        def _work():
            return api_client.create_overtime(payload)

        def _done(res):
            if not self.winfo_exists():
                return
            messagebox.showinfo("Berhasil", "Pengajuan lembur (SPKL) berhasil dikirim.", parent=self)
            self.close_modal()
            if self.on_success:
                self.on_success()

        run_in_background(
            _work,
            on_done=_done,
            on_error=lambda e: messagebox.showerror("Gagal Mengajukan", str(e), parent=self) if self.winfo_exists() else None,
            root=self,
        )


class EmployeeLeaveView(tk.Frame):
    """Halaman Terpadu Manajemen Cuti, Izin, Sakit & Lembur Karyawan (Menu C Operasional)."""

    def __init__(self, parent, main_app=None):
        super().__init__(parent, bg=BG_MAIN)
        self.main_app = main_app
        self.mode = "leave"  # "leave" | "overtime"
        self.stores_data: List[Dict[str, Any]] = []
        self.users_data: List[Dict[str, Any]] = []
        self.records_cache: List[Dict[str, Any]] = []
        self.current_page = 1
        self.page_size = 50
        self.total_records = 0

        self._build_ui()
        self._init_data()

    def _is_approver(self) -> bool:
        user = getattr(self.main_app, "current_user", None) if self.main_app else None
        if not user:
            return False
        role = str(user.get("role") or user.get("role_name") or "").lower()
        if role == "admin":
            return True
        perms = set(user.get("permissions") or [])
        return bool({"*", "hr_leave_approve", "settings_rbac"}.intersection(perms))

    def _can_manage_others(self) -> bool:
        user = getattr(self.main_app, "current_user", None) if self.main_app else None
        if not user:
            return False
        role = str(user.get("role") or user.get("role_name") or "").lower()
        if role == "admin":
            return True
        perms = set(user.get("permissions") or [])
        return bool({"*", "hr_leave_approve", "attendance_manage", "settings_rbac"}.intersection(perms))

    def _sync_action_permissions(self):
        state = "normal" if self._is_approver() else "disabled"
        if hasattr(self, "btn_approve"):
            self.btn_approve.configure(state=state)
        if hasattr(self, "btn_reject"):
            self.btn_reject.configure(state=state)

    def _build_ui(self):
        container = build_page_container(self)

        # 1. KPI Summary Strip
        kpi_strip = tk.Frame(container, bg=BG_MAIN)
        kpi_strip.pack(fill="x", pady=(0, SP_8))
        for col in range(4):
            kpi_strip.columnconfigure(col, weight=1)

        self.kpi_vals = {}
        kpi_defs = [
            ("total", "TOTAL PENGAJUAN", "0", COLOR_CYAN),
            ("pending", "MENUNGGU APPROVAL", "0", COLOR_YELLOW),
            ("approved", "DISETUJUI", "0", COLOR_GREEN),
            ("rejected", "DITOLAK / BATAL", "0", COLOR_RED),
        ]
        for idx, (k, lbl, init_v, fg_c) in enumerate(kpi_defs):
            c = ctk.CTkFrame(kpi_strip, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
            c.grid(row=0, column=idx, sticky="ew", padx=(SP_4 if idx > 0 else 0, SP_4 if idx < 3 else 0))
            in_c = tk.Frame(c, bg=BG_SURFACE_CARD, padx=SP_12, pady=SP_8)
            in_c.pack(fill="both", expand=True)
            tk.Label(in_c, text=lbl, font=FONT_LABEL, fg=TEXT_MUTED, bg=BG_SURFACE_CARD).pack(anchor="w")
            v = tk.Label(in_c, text=init_v, font=FONT_SECTION, fg=fg_c, bg=BG_SURFACE_CARD)
            v.pack(anchor="w", pady=(SP_4, 0))
            self.kpi_vals[k] = v

        # 2. Tab Bar (di luar header daftar, memakai create_tab_button standar)
        tab_bar = tk.Frame(container, bg=BG_MAIN)
        tab_bar.pack(fill="x", pady=(0, SP_8))

        self.btn_tab_leave = create_tab_button(
            tab_bar, text="Cuti, Izin & Sakit", command=lambda: self._switch_mode("leave"), is_active=True
        )
        self.btn_tab_leave.pack(side="left", padx=(0, SP_4))

        self.btn_tab_ot = create_tab_button(
            tab_bar, text="Lembur (SPKL)", command=lambda: self._switch_mode("overtime"), is_active=False
        )
        self.btn_tab_ot.pack(side="left")

        # 3. Header daftar 2 baris (tanpa judul di atas toolbar, tanpa Segarkan; padding 16px, tinggi kontrol 40px)
        (
            _hdr_card,
            self._action_bar,
            grp_primary,
            grp_selection,
            grp_data,
            r2,
            self.lbl_count,
        ) = build_list_header(container, noun="pengajuan")
        self._toolbar_groups = self._action_bar._toolbar_groups

        # Row 1: Tombol Aksi
        self.btn_add = make_toolbar_button(
            grp_primary, create_btn_primary, text="Ajukan Baru", command=self._open_create_modal
        )
        self.btn_approve = make_toolbar_button(
            grp_selection, create_btn_secondary, text="Setujui", command=self._approve_selected, gap=SP_8
        )
        self.btn_cancel = make_toolbar_button(
            grp_selection, create_btn_secondary, text="Batalkan", command=self._cancel_selected, gap=SP_8
        )
        self.btn_reject = make_toolbar_button(
            grp_selection, create_btn_delete_outline, text="Tolak", command=self._reject_selected
        )
        self.btn_quota = make_toolbar_button(
            grp_data, create_btn_secondary, text="Kuota Cuti", command=self._open_quota_dialog
        )

        # Row 2: Filter Toko, Status, Pencarian & Filter (tinggi seragam 40px)
        ds_filter_label(r2, text="Toko:").pack(side="left", padx=(0, SP_4))
        self.cb_store = pack_filter_control(
            r2,
            ds_filter_combobox,
            values=["Semua Toko"],
            width=18,
            command=lambda _: self.load_data(),
            width_px=180,
        )
        self.cb_store.set("Semua Toko")

        ds_filter_label(r2, text="Status:").pack(side="left", padx=(0, SP_4))
        self.cb_status = pack_filter_control(
            r2,
            ds_filter_combobox,
            values=["Semua", "PENDING", "APPROVED", "REJECTED", "CANCELLED"],
            width=14,
            command=lambda _: self.load_data(),
            width_px=150,
        )
        self.cb_status.set("Semua")

        ds_filter_label(r2, text="Cari:").pack(side="left", padx=(0, SP_4))
        self.ent_search = pack_filter_control(
            r2,
            ds_search_entry,
            placeholder_text="Nama / NIK / Alasan...",
            width=180,
            command=self.load_data,
            width_px=210,
        )

        pack_filter_control(r2, ds_filter_button, text="Tampilkan", command=self.load_data, gap=0)

        # 3. Tabel Utama & Paginasi
        table_card, tree_box = build_tree_card(container, expand=True, pady=(0, SP_8))

        self.paginator = TablePaginator(
            table_card, on_page_changed_callback=self._on_page_changed,
            page_size=self.page_size, bg=BG_SURFACE_CARD, fg=TEXT_PRIMARY,
        )
        self.paginator.pack(fill="x", side="bottom", padx=SP_8, pady=(0, SP_4), before=tree_box)

        self.tree = ttk.Treeview(tree_box, show="headings", selectmode="browse", height=13)
        setup_treeview_zebra_striping(self.tree)
        self.tree.tag_configure("st_pending", foreground=COLOR_WARNING)
        self.tree.tag_configure("st_approved", foreground=COLOR_GREEN)
        self.tree.tag_configure("st_rejected", foreground=COLOR_RED)

        sb_y = ttk.Scrollbar(tree_box, orient="vertical", command=self.tree.yview)
        sb_x = ttk.Scrollbar(tree_box, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=sb_y.set, xscrollcommand=sb_x.set)
        sb_y.pack(side="right", fill="y")
        sb_x.pack(side="bottom", fill="x")
        self.tree.pack(side="left", fill="both", expand=True)

        self._configure_columns()
        self._sync_action_permissions()

    def _configure_columns(self):
        if self.mode == "leave":
            spec = [
                ("id", "ID", 0, "center"),
                ("no", "No", 40, "center"),
                ("status", "Status", 95, "center"),
                ("start_date", "Tgl Mulai", 95, "center"),
                ("end_date", "Tgl Selesai", 95, "center"),
                ("days", "Hari", 50, "center"),
                ("nik", "NIK", 95, "center"),
                ("name", "Nama Karyawan", 160, "w"),
                ("role", "Bagian", 95, "center"),
                ("store", "Toko", 120, "w"),
                ("type", "Jenis", 115, "center"),
                ("reason", "Alasan / Keterangan", 190, "w"),
                ("approver", "Approver", 120, "w"),
            ]
        else:
            spec = [
                ("id", "ID", 0, "center"),
                ("no", "No", 40, "center"),
                ("status", "Status", 95, "center"),
                ("date", "Tanggal", 95, "center"),
                ("start_time", "Jam Mulai", 80, "center"),
                ("end_time", "Jam Selesai", 80, "center"),
                ("duration", "Durasi", 110, "center"),
                ("nik", "NIK", 95, "center"),
                ("name", "Nama Karyawan", 160, "w"),
                ("role", "Bagian", 95, "center"),
                ("store", "Toko", 120, "w"),
                ("reason", "Uraian Tugas Lembur", 200, "w"),
                ("approver", "Approver", 120, "w"),
            ]
        cols = [c[0] for c in spec]
        self.tree.configure(columns=cols)
        for cid, txt, w, anchor in spec:
            self.tree.heading(cid, text=txt, anchor=anchor)
            self.tree.column(cid, width=scale_dpi(w), minwidth=0 if w == 0 else scale_dpi(40), anchor=anchor, stretch=(cid == "reason"))
        self.tree.column("id", width=0, stretch=False)

    def _switch_mode(self, new_mode: str):
        if self.mode == new_mode:
            return
        self.mode = new_mode
        set_tab_button_state(self.btn_tab_leave, is_active=(new_mode == "leave"))
        set_tab_button_state(self.btn_tab_ot, is_active=(new_mode == "overtime"))
        self.btn_cancel.configure(state="normal" if new_mode == "leave" else "disabled")
        self._configure_columns()
        self.load_data()

    def _init_data(self):
        def _done(res):
            if not self.winfo_exists() or not res:
                return
            self.stores_data, self.users_data = res
            store_vals = ["Semua Toko"] + [f"{s.get('id')} - {s.get('name')}" for s in self.stores_data]
            self.cb_store.configure(values=store_vals)
            self.load_data()

        run_in_background(_fetch_hr_masters, on_done=_done, on_error=lambda e: self.load_data(), root=self)

    def load_data(self):
        self._sync_action_permissions()
        self.current_page = 1
        self.paginator.current_page = 1
        self._fetch_records()

    def _on_page_changed(self):
        self.current_page = self.paginator.current_page
        self.page_size = self.paginator.page_size
        self._fetch_records()

    def _fetch_records(self):
        st_val = self.cb_store.get()
        store_id = int(st_val.split(" - ")[0]) if (" - " in st_val and st_val.split(" - ")[0].isdigit()) else None
        status_val = self.cb_status.get()
        search_val = self.ent_search.get().strip() or None
        mode = self.mode

        def _work():
            if mode == "leave":
                return api_client.get_leaves(store_id=store_id, status=status_val, search=search_val, page=self.current_page, limit=self.page_size)
            return api_client.get_overtimes(store_id=store_id, status=status_val, search=search_val, page=self.current_page, limit=self.page_size)

        def _done(res):
            if not self.winfo_exists() or not isinstance(res, dict):
                return
            items = res.get("items", [])
            self.records_cache = items
            self.total_records = res.get("total_count", len(items))
            self.paginator.update_pagination(self.total_records)
            self._render_rows(items)
            self._update_kpis(items, self.total_records)

        run_in_background(
            _work,
            on_done=_done,
            on_error=lambda e: messagebox.showerror("Error", str(e), parent=self) if self.winfo_exists() else None,
            root=self,
        )

    def _render_rows(self, items: List[Dict[str, Any]]):
        for item in self.tree.get_children():
            self.tree.delete(item)
        start_no = (self.current_page - 1) * self.page_size + 1

        for idx, r in enumerate(items):
            st_raw = str(r.get("status") or "PENDING").upper()
            st_lbl, st_tag = STATUS_LABELS.get(st_raw, (st_raw, "st_pending"))
            zebra = get_zebra_tag(idx)
            from desktop.locale_id import mask_nik_display
            can_view_nik = bool(
                hasattr(self.main_app, "has_permission")
                and self.main_app.has_permission(["settings_rbac", "attendance_manage"])
            )
            nik = mask_nik_display(r.get("display_nik") or r.get("nik"), can_view_full=can_view_nik)
            approver = r.get("approved_by_name") or "-"

            if self.mode == "leave":
                vals = (
                    r.get("id"), start_no + idx, st_lbl,
                    r.get("start_date", "-"), r.get("end_date", "-"), r.get("total_days", 1),
                    nik, r.get("user_name", "-"), r.get("user_role", "-"),
                    r.get("store_name", "-"), r.get("leave_type_label", "-"),
                    r.get("reason", "-"), approver,
                )
            else:
                vals = (
                    r.get("id"), start_no + idx, st_lbl,
                    r.get("overtime_date", "-"),
                    str(r.get("start_time", ""))[:5], str(r.get("end_time", ""))[:5],
                    r.get("planned_duration_display", "-"),
                    nik, r.get("user_name", "-"), r.get("user_role", "-"),
                    r.get("store_name", "-"), r.get("reason", "-"), approver,
                )
            self.tree.insert("", "end", iid=str(r.get("id")), values=vals, tags=(zebra, st_tag))
        set_list_count_text(self.lbl_count, len(items), self.total_records, "pengajuan")

    def _update_kpis(self, items: List[Dict[str, Any]], total: int):
        self.kpi_vals["total"].configure(text=str(total))
        self.kpi_vals["pending"].configure(text=str(sum(1 for x in items if x.get("status") == "PENDING")))
        self.kpi_vals["approved"].configure(text=str(sum(1 for x in items if x.get("status") == "APPROVED")))
        self.kpi_vals["rejected"].configure(text=str(sum(1 for x in items if x.get("status") in ("REJECTED", "CANCELLED"))))

    def _selected_record(self) -> Optional[Dict[str, Any]]:
        sel = self.tree.selection()
        if not sel:
            messagebox.showwarning("Pilih Baris", "Pilih salah satu pengajuan dari tabel terlebih dahulu.", parent=self)
            return None
        rid = int(sel[0])
        return next((r for r in self.records_cache if r.get("id") == rid), None)

    def _open_create_modal(self):
        cur_user = getattr(self.main_app, "current_user", None) if self.main_app else None
        is_mgr = self._can_manage_others()
        if self.mode == "leave":
            LeaveRequestModal(self.winfo_toplevel(), self.stores_data, self.users_data, cur_user, is_mgr, on_success=self.load_data)
        else:
            OvertimeRequestModal(self.winfo_toplevel(), self.stores_data, self.users_data, cur_user, is_mgr, on_success=self.load_data)

    def _approve_selected(self):
        if not self._is_approver():
            messagebox.showwarning("Akses Ditolak", "Hanya Supervisor/Admin (izin hr_leave_approve) yang dapat menyetujui pengajuan.", parent=self)
            return
        rec = self._selected_record()
        if not rec:
            return
        rid = rec["id"]
        if not messagebox.askyesno("Konfirmasi Approval", f"Setujui pengajuan atas nama {rec.get('user_name')}?", parent=self):
            return

        def _work():
            return api_client.approve_leave(rid) if self.mode == "leave" else api_client.approve_overtime(rid)

        run_in_background(
            _work,
            on_done=lambda res: self.load_data() if self.winfo_exists() else None,
            on_error=lambda e: messagebox.showerror("Gagal Approval", str(e), parent=self) if self.winfo_exists() else None,
            root=self,
        )

    def _reject_selected(self):
        if not self._is_approver():
            messagebox.showwarning("Akses Ditolak", "Hanya Supervisor/Admin (izin hr_leave_approve) yang dapat menolak pengajuan.", parent=self)
            return
        rec = self._selected_record()
        if not rec:
            return
        reason = simpledialog.askstring("Alasan Penolakan", f"Alasan menolak pengajuan {rec.get('user_name')}:", parent=self)
        if reason is None:
            return
        rid = rec["id"]

        def _work():
            return api_client.reject_leave(rid, reason) if self.mode == "leave" else api_client.reject_overtime(rid, reason)

        run_in_background(
            _work,
            on_done=lambda res: self.load_data() if self.winfo_exists() else None,
            on_error=lambda e: messagebox.showerror("Gagal Penolakan", str(e), parent=self) if self.winfo_exists() else None,
            root=self,
        )

    def _cancel_selected(self):
        if self.mode != "leave":
            return
        rec = self._selected_record()
        if not rec:
            return
        if not messagebox.askyesno("Konfirmasi Pembatalan", f"Batalkan pengajuan cuti/izin {rec.get('user_name')}?", parent=self):
            return
        rid = rec["id"]
        run_in_background(
            lambda: api_client.cancel_leave(rid),
            on_done=lambda res: self.load_data() if self.winfo_exists() else None,
            on_error=lambda e: messagebox.showerror("Gagal Membatalkan", str(e), parent=self) if self.winfo_exists() else None,
            root=self,
        )

    def _open_quota_dialog(self):
        rec = None
        sel = self.tree.selection()
        if sel:
            rid = int(sel[0])
            rec = next((r for r in self.records_cache if r.get("id") == rid), None)
        uid = rec.get("user_id") if rec else (getattr(self.main_app, "current_user", {}) or {}).get("id")
        if not uid and self.users_data:
            uid = self.users_data[0].get("id")
        if not uid:
            messagebox.showinfo("Info", "Data karyawan belum dimuat.", parent=self)
            return

        if getattr(self, "btn_quota", None):
            self.btn_quota.configure(state="disabled")

        def _restore_btn():
            if self.winfo_exists() and getattr(self, "btn_quota", None):
                self.btn_quota.configure(state="normal")

        def _on_quota_err(exc):
            _restore_btn()
            if self.winfo_exists():
                messagebox.showerror("Error", str(exc), parent=self)

        def _on_quota_loaded(q):
            _restore_btn()
            if not self.winfo_exists() or not isinstance(q, dict):
                return
            info = (
                f"Karyawan: {q.get('full_name')}\n"
                f"Tahun: {q.get('year')}\n"
                f"Kuota Tahunan: {q.get('annual_quota')} hari\n"
                f"Terpakai (Disetujui): {q.get('used_days')} hari\n"
                f"Pending: {q.get('pending_days')} hari\n"
                f"Sisa Hak Cuti: {q.get('remaining_days')} hari"
            )
            if self._is_approver():
                new_q = simpledialog.askinteger(
                    "Kuota Cuti Tahunan",
                    info + "\n\nMasukkan kuota baru (hari) jika ingin mengubah:",
                    initialvalue=int(q.get("annual_quota", 12)),
                    minvalue=0,
                    maxvalue=60,
                    parent=self,
                )
                if new_q is not None:
                    if getattr(self, "btn_quota", None):
                        self.btn_quota.configure(state="disabled")
                    run_in_background(
                        lambda: api_client.update_leave_quota(uid, new_q),
                        on_done=lambda res: (
                            _restore_btn(),
                            self.winfo_exists() and messagebox.showinfo("Berhasil", (res or {}).get("message", "Kuota diperbarui."), parent=self),
                        ),
                        on_error=lambda exc: (
                            _restore_btn(),
                            self.winfo_exists() and messagebox.showerror("Gagal", str(exc), parent=self),
                        ),
                        root=self,
                    )
            else:
                messagebox.showinfo("Info Saldo Kuota Cuti", info, parent=self)

        run_in_background(
            lambda: api_client.get_leave_quota(uid),
            on_done=_on_quota_loaded,
            on_error=_on_quota_err,
            root=self,
        )
