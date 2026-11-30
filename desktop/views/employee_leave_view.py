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
from desktop.spacing import SP_2, SP_4, SP_6, SP_8, SP_10, SP_12, SP_16
from desktop.design_system import (
    build_page_container, build_toolbar, build_tree_card,
    ds_filter_label, ds_filter_combobox, ds_search_entry, ds_filter_button
)
from desktop.api_client import api_client, run_in_background, ForbiddenError
from desktop.locale_id import today_wib, get_today_wib
from desktop.logger import get_logger
from desktop.views.button_helper import (
    create_btn_primary, create_btn_secondary, create_btn_success,
    create_btn_danger, create_btn_edit, create_btn_datepicker
)
from desktop.views.modal_helper import StandardModal
from desktop.views.pagination_helper import TablePaginator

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
    ent = ds_search_entry(parent, placeholder_text=placeholder or "", width=width or 20, font=(FONT_NAME, 10))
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
            icon_symbol="📝",
            width=580,
            height=500,
            resizable=False,
        )
        self._build_body()
        self._build_footer()
        self._refresh_quota_badge()

    def _build_body(self):
        card = ctk.CTkFrame(self.card_container, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        card.pack(fill="both", expand=True, padx=SP_16, pady=SP_12)
        in_f = tk.Frame(card, bg=BG_SURFACE_CARD, padx=SP_16, pady=SP_12)
        in_f.pack(fill="both", expand=True)

        # 1. Karyawan
        r1 = tk.Frame(in_f, bg=BG_SURFACE_CARD)
        r1.pack(fill="x", pady=(0, SP_6))
        tk.Label(r1, text="Karyawan:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, width=16, anchor="w").pack(side="left")

        if not self.is_manager and self.current_user.get("id"):
            cur_id = self.current_user["id"]
            self.active_users = [u for u in self.active_users if u.get("id") == cur_id] or [{
                "id": cur_id,
                "full_name": self.current_user.get("full_name", self.current_user.get("username", "Saya")),
                "nik": self.current_user.get("nik") or "-",
                "store_id": self.current_user.get("store_id") or 1,
            }]
        user_vals = [f"{u.get('id')} - {u.get('full_name')} ({u.get('display_nik') or u.get('nik') or '-'})" for u in self.active_users]
        self.cb_user = ttk.Combobox(r1, values=user_vals, state="readonly", width=36)
        if user_vals:
            cur_uid = self.current_user.get("id")
            idx = next((i for i, u in enumerate(self.active_users) if u.get("id") == cur_uid), 0)
            self.cb_user.current(idx)
        self.cb_user.pack(side="left", fill="x", expand=True)
        self.cb_user.bind("<<ComboboxSelected>>", lambda e: self._refresh_quota_badge())

        # Badge Saldo Kuota
        self.lbl_quota = tk.Label(
            in_f, text="Memuat saldo kuota cuti tahunan...",
            font=(FONT_NAME, 8, "bold"), fg=COLOR_CYAN, bg=BG_SURFACE_CARD, anchor="w"
        )
        self.lbl_quota.pack(fill="x", pady=(0, SP_8))

        # 2. Jenis & Toko
        r2 = tk.Frame(in_f, bg=BG_SURFACE_CARD)
        r2.pack(fill="x", pady=(0, SP_8))
        tk.Label(r2, text="Jenis Pengajuan:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, width=16, anchor="w").pack(side="left")
        self.cb_type = ttk.Combobox(r2, values=[lbl for _, lbl in LEAVE_OPTIONS], state="readonly", width=36)
        self.cb_type.current(0)
        self.cb_type.pack(side="left", fill="x", expand=True)

        r3 = tk.Frame(in_f, bg=BG_SURFACE_CARD)
        r3.pack(fill="x", pady=(0, SP_8))
        tk.Label(r3, text="Toko / Cabang:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, width=16, anchor="w").pack(side="left")
        store_vals = [f"{s.get('id')} - {s.get('name')}" for s in self.stores] or ["1 - Default Store"]
        self.cb_store = ttk.Combobox(r3, values=store_vals, state="readonly", width=36)
        self.cb_store.current(0)
        self.cb_store.pack(side="left", fill="x", expand=True)

        # 3. Rentang Tanggal
        r4 = tk.Frame(in_f, bg=BG_SURFACE_CARD)
        r4.pack(fill="x", pady=(0, SP_8))
        tk.Label(r4, text="Tanggal Mulai:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, width=16, anchor="w").pack(side="left")
        t_def = str(get_today_wib())
        self.ent_start = _mk_entry(r4, value=t_def, width=105)
        self.ent_start.pack(side="left", padx=(0, SP_4))
        create_btn_datepicker(r4, target_entry=self.ent_start, size="sm", parent_modal=self).pack(side="left", padx=(0, SP_10))

        tk.Label(r4, text="s.d:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left", padx=(0, SP_4))
        self.ent_end = _mk_entry(r4, value=t_def, width=105)
        self.ent_end.pack(side="left", padx=(0, SP_4))
        create_btn_datepicker(r4, target_entry=self.ent_end, size="sm", parent_modal=self).pack(side="left")

        # 4. Alasan
        r5 = tk.Frame(in_f, bg=BG_SURFACE_CARD)
        r5.pack(fill="x", pady=(0, SP_8))
        tk.Label(r5, text="Alasan / Keperluan:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, width=16, anchor="w").pack(side="left")
        self.ent_reason = _mk_entry(r5, placeholder="Jelaskan alasan cuti/izin/sakit...")
        self.ent_reason.pack(side="left", fill="x", expand=True)

        # 5. Lampiran Opsional
        r6 = tk.Frame(in_f, bg=BG_SURFACE_CARD)
        r6.pack(fill="x")
        tk.Label(r6, text="Lampiran (Opsional):", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, width=16, anchor="w").pack(side="left")
        create_btn_secondary(r6, text="📎 Pilih Foto Surat Dokter/Bukti", command=self._pick_attachment, size="sm").pack(side="left", padx=(0, SP_8))
        self.lbl_att = tk.Label(r6, text="Belum ada file", font=(FONT_NAME, 8), fg=TEXT_MUTED, bg=BG_SURFACE_CARD)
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
            self.destroy()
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
            icon_symbol="⏱️",
            width=540,
            height=410,
            resizable=False,
        )
        self._build_body()
        self._build_footer()

    def _build_body(self):
        card = ctk.CTkFrame(self.card_container, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        card.pack(fill="both", expand=True, padx=SP_16, pady=SP_12)
        in_f = tk.Frame(card, bg=BG_SURFACE_CARD, padx=SP_16, pady=SP_12)
        in_f.pack(fill="both", expand=True)

        if not self.is_manager and self.current_user.get("id"):
            cur_id = self.current_user["id"]
            self.active_users = [u for u in self.active_users if u.get("id") == cur_id] or [{
                "id": cur_id,
                "full_name": self.current_user.get("full_name", "Saya"),
                "nik": self.current_user.get("nik") or "-",
            }]

        r1 = tk.Frame(in_f, bg=BG_SURFACE_CARD)
        r1.pack(fill="x", pady=(0, SP_8))
        tk.Label(r1, text="Karyawan:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, width=16, anchor="w").pack(side="left")
        user_vals = [f"{u.get('id')} - {u.get('full_name')} ({u.get('display_nik') or u.get('nik') or '-'})" for u in self.active_users]
        self.cb_user = ttk.Combobox(r1, values=user_vals, state="readonly", width=34)
        if user_vals:
            self.cb_user.current(0)
        self.cb_user.pack(side="left", fill="x", expand=True)

        r2 = tk.Frame(in_f, bg=BG_SURFACE_CARD)
        r2.pack(fill="x", pady=(0, SP_8))
        tk.Label(r2, text="Toko / Cabang:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, width=16, anchor="w").pack(side="left")
        store_vals = [f"{s.get('id')} - {s.get('name')}" for s in self.stores] or ["1 - Default Store"]
        self.cb_store = ttk.Combobox(r2, values=store_vals, state="readonly", width=34)
        self.cb_store.current(0)
        self.cb_store.pack(side="left", fill="x", expand=True)

        r3 = tk.Frame(in_f, bg=BG_SURFACE_CARD)
        r3.pack(fill="x", pady=(0, SP_8))
        tk.Label(r3, text="Tanggal Lembur:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, width=16, anchor="w").pack(side="left")
        self.ent_date = _mk_entry(r3, value=str(get_today_wib()), width=110)
        self.ent_date.pack(side="left", padx=(0, SP_4))
        create_btn_datepicker(r3, target_entry=self.ent_date, size="sm", parent_modal=self).pack(side="left")

        r4 = tk.Frame(in_f, bg=BG_SURFACE_CARD)
        r4.pack(fill="x", pady=(0, SP_8))
        tk.Label(r4, text="Jam Mulai:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, width=16, anchor="w").pack(side="left")
        self.ent_in = _mk_entry(r4, value="17:00:00", width=95)
        self.ent_in.pack(side="left", padx=(0, SP_10))
        tk.Label(r4, text="s.d Selesai:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left", padx=(0, SP_4))
        self.ent_out = _mk_entry(r4, value="20:00:00", width=95)
        self.ent_out.pack(side="left")

        r5 = tk.Frame(in_f, bg=BG_SURFACE_CARD)
        r5.pack(fill="x")
        tk.Label(r5, text="Uraian Tugas:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, width=16, anchor="w").pack(side="left")
        self.ent_reason = _mk_entry(r5, placeholder="Contoh: Stock Opname bulanan / bongkar muat...")
        self.ent_reason.pack(side="left", fill="x", expand=True)

    def _build_footer(self):
        create_btn_primary(self.bottom_bar, text="Kirim Pengajuan Lembur", command=self._save, size="sm").pack(side="right")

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
            self.destroy()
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
            tk.Label(in_c, text=lbl, font=(FONT_NAME, 8, "bold"), fg=TEXT_MUTED, bg=BG_SURFACE_CARD).pack(anchor="w")
            v = tk.Label(in_c, text=init_v, font=(FONT_NAME, 14, "bold"), fg=fg_c, bg=BG_SURFACE_CARD)
            v.pack(anchor="w", pady=(SP_2, 0))
            self.kpi_vals[k] = v

        # 2. Toolbar 2-Baris
        _, u_inner = build_toolbar(container)

        r1 = tk.Frame(u_inner, bg=BG_SURFACE_CARD)
        r1.pack(fill="x", pady=(0, SP_6))

        self.btn_tab_leave = create_btn_primary(r1, text="Cuti, Izin & Sakit", command=lambda: self._switch_mode("leave"), size="sm")
        self.btn_tab_leave.pack(side="left", padx=(0, SP_6))

        self.btn_tab_ot = create_btn_secondary(r1, text="Lembur (SPKL)", command=lambda: self._switch_mode("overtime"), size="sm")
        self.btn_tab_ot.pack(side="left", padx=(0, SP_12))

        create_btn_secondary(r1, text="Segarkan", command=self.load_data, size="sm").pack(side="right")
        self.btn_quota = create_btn_secondary(r1, text="Kuota Cuti", command=self._open_quota_dialog, size="sm")
        self.btn_quota.pack(side="right", padx=(0, SP_4))
        self.btn_cancel = create_btn_secondary(r1, text="Batalkan", command=self._cancel_selected, size="sm")
        self.btn_cancel.pack(side="right", padx=(0, SP_4))
        self.btn_reject = create_btn_danger(r1, text="Tolak", command=self._reject_selected, size="sm")
        self.btn_reject.pack(side="right", padx=(0, SP_4))
        self.btn_approve = create_btn_success(r1, text="Setujui", command=self._approve_selected, size="sm")
        self.btn_approve.pack(side="right", padx=(0, SP_4))
        self.btn_add = create_btn_primary(r1, text="Ajukan Baru", command=self._open_create_modal, size="sm")
        self.btn_add.pack(side="right", padx=(0, SP_6))

        r2 = tk.Frame(u_inner, bg=BG_SURFACE_CARD)
        r2.pack(fill="x")

        ds_filter_label(r2, text="Toko:").pack(side="left", padx=(0, SP_4))
        self.cb_store = ds_filter_combobox(r2, values=["Semua Toko"], width=18, command=lambda _: self.load_data())
        self.cb_store.set("Semua Toko")
        self.cb_store.pack(side="left", padx=(0, SP_8))

        ds_filter_label(r2, text="Status:").pack(side="left", padx=(0, SP_4))
        self.cb_status = ds_filter_combobox(
            r2, values=["Semua", "PENDING", "APPROVED", "REJECTED", "CANCELLED"],
            width=14, command=lambda _: self.load_data()
        )
        self.cb_status.set("Semua")
        self.cb_status.pack(side="left", padx=(0, SP_8))

        ds_filter_label(r2, text="Cari:").pack(side="left", padx=(0, SP_4))
        self.ent_search = ds_search_entry(r2, placeholder_text="Nama / NIK / Alasan...", width=180, command=self.load_data)
        self.ent_search.pack(side="left", padx=(0, SP_8))

        ds_filter_button(r2, text="Filter", command=self.load_data).pack(side="left")

        # 3. Tabel Utama & Paginasi
        table_card, tree_box = build_tree_card(container, expand=True, pady=(0, SP_8))

        self.paginator = TablePaginator(
            table_card, on_page_changed_callback=self._on_page_changed,
            page_size=self.page_size, bg=BG_SURFACE_CARD, fg=TEXT_PRIMARY,
        )
        self.paginator.pack(fill="x", side="bottom", padx=SP_10, pady=(0, SP_6), before=tree_box)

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
        self.btn_tab_leave.set_variant("primary" if new_mode == "leave" else "secondary")
        self.btn_tab_ot.set_variant("primary" if new_mode == "overtime" else "secondary")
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
            nik = r.get("display_nik") or r.get("nik") or "-"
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
