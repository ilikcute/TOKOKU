from datetime import datetime
import logging
import os
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import desktop.styles as _styles
from desktop.api_client import ForbiddenError, api_client, non_blocking_busy, post_to_ui, run_in_background
from desktop.design_system import (
    auto_wrap_label,
    bind_readonly_combobox,
    create_combobox_input,
    create_text_input,
)
from desktop.spacing import SP_0, SP_4, SP_8, SP_12, SP_16, SP_24
from desktop.styles import (
    safe_after,
    BG_INPUT_FIELD,
    BG_INPUT_MUTED,
    BG_MODAL_CANVAS,
    BG_SURFACE_CARD,
    BG_WARNING,
    BORDER_CONTROL,
    BORDER_DEFAULT,
    BORDER_FOCUS,
    COLOR_AMBER,
    COLOR_BLUE,
    COLOR_GREEN,
    COLOR_PRIMARY,
    COLOR_PRIMARY_SOFT,
    COLOR_RED,
    COLOR_YELLOW,
    FONT_MONO_NAME,
    FONT_SIZE_BODY,
    FONT_SIZE_CAPTION,
    FONT_SIZE_H3,
    INPUT_HEIGHT_MD,
    MODAL_MAX_HEIGHT_RATIO,
    TEXT_MUTED,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
    TEXT_WARNING,
    _get_monitor_for_window,
    center_window,
    clamp_window_geometry,
    font_px,
    get_zebra_tag,
    scale_dpi,
    setup_treeview_zebra_striping,
)
from desktop.views.button_helper import (
    create_bordered_button,
    create_btn_danger,
    create_btn_primary,
)
from desktop.views.modal_helper import StandardModal
from tools.backup_db import (
    PROJECT_ROOT,
    list_backup_files,
    run_database_restore,
    run_full_backup,
    verify_backup_checksum,
)
from tools.scheduled_backup_runner import (
    load_schedule_config,
    save_schedule_config,
)
from tools.windows_task_scheduler import (
    delete_scheduled_task,
    get_scheduler_status,
    register_scheduled_task,
    run_scheduled_task_now,
)

logger = logging.getLogger(__name__)


def _configure_backup_styles(widget):
    body_font = font_px(FONT_SIZE_BODY)
    bold_font = font_px(FONT_SIZE_BODY, "bold")
    widget.option_add("*TCombobox*Listbox.font", body_font)

    st = ttk.Style(widget)
    st.configure(
        "Backup.TNotebook",
        background=BG_MODAL_CANVAS,
        borderwidth=0,
        tabmargins=[SP_0, SP_0, SP_0, SP_0],
    )
    st.configure(
        "Backup.TNotebook.Tab",
        font=bold_font,
        padding=[scale_dpi(SP_16), scale_dpi(SP_8)],
        background=BG_INPUT_MUTED,
        foreground=TEXT_SECONDARY,
        borderwidth=1,
    )
    st.map(
        "Backup.TNotebook.Tab",
        background=[("selected", BG_MODAL_CANVAS), ("active", COLOR_PRIMARY_SOFT)],
        foreground=[("selected", COLOR_PRIMARY), ("active", COLOR_PRIMARY)],
    )
    st.configure(
        "Backup.TCombobox",
        padding=[scale_dpi(SP_12), scale_dpi(SP_4)],
        font=body_font,
        fieldbackground=BG_INPUT_FIELD,
        background=BG_INPUT_FIELD,
        foreground=TEXT_PRIMARY,
        bordercolor=BORDER_CONTROL,
        lightcolor=BORDER_CONTROL,
        darkcolor=BORDER_CONTROL,
        arrowcolor=TEXT_PRIMARY,
        relief="flat",
        borderwidth=1,
    )
    st.map(
        "Backup.TCombobox",
        bordercolor=[("focus", BORDER_FOCUS), ("active", BORDER_FOCUS)],
        fieldbackground=[("readonly", BG_INPUT_FIELD)],
        selectbackground=[("readonly", BG_INPUT_FIELD)],
        selectforeground=[("readonly", TEXT_PRIMARY)],
    )
    st.configure(
        "Backup.TCheckbutton",
        background=BG_MODAL_CANVAS,
        foreground=TEXT_PRIMARY,
        font=body_font,
    )
    st.map(
        "Backup.TCheckbutton",
        background=[("active", BG_MODAL_CANVAS), ("disabled", BG_MODAL_CANVAS)],
        foreground=[("disabled", TEXT_MUTED)],
    )
    st.configure(
        "Backup.TSpinbox",
        font=body_font,
        fieldbackground=BG_INPUT_FIELD,
        foreground=TEXT_PRIMARY,
        bordercolor=BORDER_CONTROL,
        padding=[scale_dpi(SP_8), scale_dpi(SP_4)],
    )
    st.configure(
        "Backup.Treeview",
        font=body_font,
        rowheight=scale_dpi(32),
        background=BG_SURFACE_CARD,
        fieldbackground=BG_SURFACE_CARD,
        foreground=TEXT_PRIMARY,
        borderwidth=0,
    )
    st.configure(
        "Backup.Treeview.Heading",
        font=bold_font,
        background=BG_INPUT_MUTED,
        foreground=TEXT_PRIMARY,
        relief="flat",
        borderwidth=0,
        padding=[scale_dpi(SP_8), scale_dpi(SP_4)],
    )
    st.map("Backup.Treeview.Heading", background=[("active", COLOR_PRIMARY_SOFT)])


def _attach_auto_scrollbars(container, tree):
    container.rowconfigure(0, weight=1)
    container.columnconfigure(0, weight=1)
    scroll_y = ttk.Scrollbar(container, orient="vertical", command=tree.yview)
    scroll_x = ttk.Scrollbar(container, orient="horizontal", command=tree.xview)

    def _sync_y(first, last):
        scroll_y.set(first, last)
        try:
            scroll_y.grid_remove() if (float(first) <= 0.0 and float(last) >= 1.0) else scroll_y.grid()
        except Exception:
            pass

    def _sync_x(first, last):
        scroll_x.set(first, last)
        try:
            scroll_x.grid_remove() if (float(first) <= 0.0 and float(last) >= 1.0) else scroll_x.grid()
        except Exception:
            pass

    tree.configure(yscrollcommand=_sync_y, xscrollcommand=_sync_x)
    tree.grid(row=0, column=0, sticky="nsew")
    scroll_y.grid(row=0, column=1, sticky="ns")
    scroll_x.grid(row=1, column=0, sticky="ew")
    scroll_y.grid_remove()
    scroll_x.grid_remove()


class OperationLoadingModal(tk.Toplevel):
    """
    Modal Dialog Animasi & Proteksi Multi-Klik selama operasi I/O database berat.
    Tanpa pita header berwarna, tanpa bingkai berlapis.
    """

    def __init__(
        self,
        parent,
        title="Sedang Memproses Database...",
        header_title="Proses Database Sedang Berjalan",
        header_subtitle="Sistem sedang memproses data secara aman. Mohon tunggu...",
        default_headline="Sedang Memulihkan Database...",
        steps=None,
        warn_text=None,
        on_cancel=None,
        width=520,
        height=270,
    ):
        super().__init__(parent)
        self._parent = parent
        self._steps = steps or [
            "Langkah 1/3: Menyiapkan backup pengaman (Safety Net)...",
            "Langkah 2/3: Menyiapkan struktur & menyinkronkan data...",
            "Langkah 3/3: Memvalidasi integritas relasi tabel...",
        ]
        self._default_headline = default_headline
        self._on_cancel = on_cancel
        self._has_real_progress = False
        self._start_time = datetime.now()
        self._frame_idx = 0
        self._anim_timer = None
        self._is_closed = False

        if on_cancel is not None and height == 270:
            height = 315

        sw, sh = scale_dpi(width), scale_dpi(height)
        self.title(title)
        self.geometry(f"{sw}x{sh}")
        self.resizable(False, False)
        self.configure(bg=BG_MODAL_CANVAS)
        self.transient(parent)

        try:
            center_window(self, sw, sh, parent)
        except Exception:
            pass

        self.protocol("WM_DELETE_WINDOW", lambda: None)
        self.bind("<Escape>", lambda e: "break")
        try:
            self.grab_set()
        except Exception:
            pass

        bold_font = font_px(FONT_SIZE_BODY, "bold")
        caption_font = font_px(FONT_SIZE_CAPTION)
        h3_font = font_px(FONT_SIZE_H3, "bold")
        mono_font = font_px(FONT_SIZE_H3, "bold", family=FONT_MONO_NAME)

        body = tk.Frame(self, bg=BG_MODAL_CANVAS, padx=SP_24, pady=SP_16)
        body.pack(fill="both", expand=True)

        tk.Label(
            body, text=header_title, font=h3_font, fg=TEXT_PRIMARY,
            bg=BG_MODAL_CANVAS, anchor="w"
        ).pack(fill="x", pady=(SP_0, SP_4))
        lbl_sub = tk.Label(
            body, text=header_subtitle, font=caption_font, fg=TEXT_MUTED,
            bg=BG_MODAL_CANVAS, anchor="w", justify="left"
        )
        lbl_sub.pack(fill="x", pady=(SP_0, SP_12))
        auto_wrap_label(lbl_sub, margin=SP_8, min_width=200)

        status_box = tk.Frame(body, bg=BG_MODAL_CANVAS)
        status_box.pack(fill="x", pady=(SP_0, SP_8))

        self.lbl_anim_icon = tk.Label(status_box, text="|", width=3, font=mono_font, fg=COLOR_BLUE, bg=BG_MODAL_CANVAS)
        self.lbl_anim_icon.pack(side="left", padx=(SP_0, SP_8))

        text_sub_box = tk.Frame(status_box, bg=BG_MODAL_CANVAS)
        text_sub_box.pack(side="left", fill="both", expand=True)
        self.lbl_headline = tk.Label(text_sub_box, text=default_headline, font=bold_font, fg=TEXT_PRIMARY, bg=BG_MODAL_CANVAS, anchor="w")
        self.lbl_headline.pack(fill="x")
        self.lbl_step_detail = tk.Label(text_sub_box, text=self._steps[0], font=caption_font, fg=COLOR_BLUE, bg=BG_MODAL_CANVAS, anchor="w", justify="left")
        self.lbl_step_detail.pack(fill="x")
        auto_wrap_label(self.lbl_step_detail, margin=SP_8, min_width=180)

        self.prog_bar = ttk.Progressbar(body, mode="indeterminate")
        self.prog_bar.pack(fill="x", pady=(SP_8, SP_4))
        try:
            self.prog_bar.start(10)
        except Exception:
            pass

        self.lbl_timer = tk.Label(
            body, text="Waktu berjalan: 00:00 detik (sedang bekerja...)",
            font=caption_font, fg=TEXT_MUTED, bg=BG_MODAL_CANVAS, anchor="w"
        )
        self.lbl_timer.pack(fill="x", pady=(SP_0, SP_8))

        warn_box = tk.Frame(
            body,
            bg=BG_WARNING,
            padx=SP_12,
            pady=SP_8,
            relief="flat",
            bd=0,
            highlightthickness=1,
            highlightbackground=BORDER_DEFAULT,
        )
        warn_box.pack(fill="x", pady=(SP_4, SP_0))
        warning_msg = warn_text or (
            "Semua klik dikunci sementara untuk mencegah Not Responding.\n"
            "Mohon tunggu dan jangan menutup aplikasi sampai proses selesai."
        )
        lbl_warn = tk.Label(
            warn_box, text=warning_msg, font=caption_font, fg=TEXT_WARNING,
            bg=BG_WARNING, justify="left", anchor="w"
        )
        lbl_warn.pack(fill="x")
        auto_wrap_label(lbl_warn, margin=SP_12, min_width=180)

        self.btn_cancel_op = None
        if self._on_cancel is not None:
            btn_row = tk.Frame(body, bg=BG_MODAL_CANVAS)
            btn_row.pack(fill="x", pady=(SP_12, SP_0))
            cancel_wrap, self.btn_cancel_op = create_bordered_button(
                btn_row, text="Batalkan Proses", variant="secondary", size="sm", command=self._handle_cancel
            )
            cancel_wrap.pack(side="right")

        self._tick_animation()

    def set_progress(self, step_text: str):
        if self._is_closed or not self.winfo_exists():
            return
        self._has_real_progress = True
        try:
            self.lbl_step_detail.configure(text=step_text)
        except Exception:
            pass

    def _handle_cancel(self):
        if self._is_closed or self._on_cancel is None:
            return
        if self.btn_cancel_op is not None:
            try:
                self.btn_cancel_op.configure(state="disabled", text="Membatalkan...")
            except Exception:
                pass
        self.set_progress("Membatalkan proses & membersihkan file sementara...")
        try:
            self._on_cancel()
        except Exception:
            pass

    def _tick_animation(self):
        if self._is_closed or not self.winfo_exists():
            return

        elapsed = int((datetime.now() - self._start_time).total_seconds())
        time_str = f"{elapsed // 60:02d}:{elapsed % 60:02d}"

        icons = ["|", "/", "-", "\\"]
        try:
            self.lbl_anim_icon.configure(text=icons[self._frame_idx % len(icons)])
            dots = "." * ((self._frame_idx % 4) + 1)
            self.lbl_timer.configure(text=f"Waktu berjalan: {time_str} detik (sedang bekerja{dots})")
            if not self._has_real_progress and len(self._steps) >= 3:
                step_txt = self._steps[0] if elapsed < 4 else (self._steps[1] if elapsed < 10 else self._steps[2])
                self.lbl_step_detail.configure(text=step_txt)
        except Exception:
            pass

        self._frame_idx += 1
        try:
            self._anim_timer = safe_after(self, 250, self._tick_animation)
        except Exception:
            pass

    def stop_and_close(self):
        self._is_closed = True
        if self._anim_timer:
            try:
                self.after_cancel(self._anim_timer)
            except Exception:
                pass
            self._anim_timer = None

        for act in (lambda: self.prog_bar.stop(), lambda: self.grab_release(), lambda: self.destroy()):
            try:
                act()
            except Exception:
                pass

        if self._parent and self._parent.winfo_exists():
            try:
                self._parent.grab_set()
                self._parent.focus_set()
            except Exception:
                pass


class BackupRestoreDialog(StandardModal):
    """
    Modal terpadu: Backup Manual, Restore Aman (Safety Net + RBAC), & Jadwal Otomatis OS.
    Tanpa pita header, tanpa subjudul, tanpa bingkai berlapis.
    """

    def __init__(self, parent, main_app=None):
        self.main_app = main_app
        self.is_processing = False

        try:
            _mx, _my, sw, sh = _get_monitor_for_window(parent)
            tk_sw, tk_sh = int(parent.winfo_screenwidth()), int(parent.winfo_screenheight())
            if tk_sw > 0:
                sw = min(sw, tk_sw)
            if tk_sh > 0:
                sh = min(sh, tk_sh)
            dpi = max(1.0, float(_styles.DPI_SCALE))
            dlg_w = min(860, max(780, int((sw - scale_dpi(40)) / dpi)))
            dlg_h = min(600, max(480, int((sh * MODAL_MAX_HEIGHT_RATIO) / dpi)))
        except Exception:
            dlg_w, dlg_h = 880, 600

        super().__init__(
            parent,
            title="Manajemen Backup & Restore Database",
            width=dlg_w,
            height=dlg_h,
            resizable=True,
            scrollable=False,
        )

        self.protocol("WM_DELETE_WINDOW", self.close_modal)
        self._build_tabs()
        self._fit_geometry()
        self.after_idle(self._fit_geometry)
        safe_after(self, 30, self._load_initial_data)

    def _fit_geometry(self):
        try:
            if not self.winfo_exists():
                return
            self.update_idletasks()
            _mx, _my, sw, sh = _get_monitor_for_window(self)
            tk_sw, tk_sh = int(self.winfo_screenwidth()), int(self.winfo_screenheight())
            if tk_sw > 0:
                sw = min(sw, tk_sw)
            if tk_sh > 0:
                sh = min(sh, tk_sh)
            max_w = max(scale_dpi(680), sw - scale_dpi(40))
            max_h = max(scale_dpi(420), int(sh * MODAL_MAX_HEIGHT_RATIO))
            tw = min(self.modal_width, max_w)
            th = min(self.modal_height, max_h)
            self.modal_width, self.modal_height = tw, th
            self.geometry(f"{tw}x{th}")
            center_window(self, tw, th, self.parent)
        except Exception:
            pass

    def _load_initial_data(self):
        if self.winfo_exists():
            self._load_history_list()
            self._load_scheduler_ui_status()

    def close_modal(self):
        if getattr(self, "is_processing", False):
            messagebox.showwarning(
                "Proses Sedang Berjalan",
                "Operasi database (backup/restore) sedang berlangsung.\n"
                "Harap tunggu hingga proses selesai demi keamanan integritas data!",
                parent=self,
            )
            return "break"
        super().close_modal()

    def _set_processing_state(self, is_processing, btn, btn_text, status_lbl, status_text, status_color):
        self.is_processing = is_processing
        btn.configure(state="disabled" if is_processing else "normal", text=btn_text)
        if hasattr(self, "btn_cancel") and self.btn_cancel.winfo_exists():
            try:
                self.btn_cancel.configure(state="disabled" if is_processing else "normal")
            except Exception:
                pass
        status_lbl.config(text=status_text, fg=status_color)

    def _build_tabs(self):
        _configure_backup_styles(self)
        self.btn_cancel.configure(text="Tutup [Esc]")

        self.notebook = ttk.Notebook(self.card_container, style="Backup.TNotebook")
        self.notebook.pack(fill="both", expand=True)

        self.tab_backup = tk.Frame(self.notebook, bg=BG_MODAL_CANVAS, padx=SP_12, pady=SP_12)
        self.tab_restore = tk.Frame(self.notebook, bg=BG_MODAL_CANVAS, padx=SP_12, pady=SP_12)
        self.tab_schedule = tk.Frame(self.notebook, bg=BG_MODAL_CANVAS, padx=SP_12, pady=SP_12)

        self.notebook.add(self.tab_backup, text="Backup Database")
        self.notebook.add(self.tab_restore, text="Restore Database (Dilindungi)")
        self.notebook.add(self.tab_schedule, text="Jadwal Otomatis (Task Scheduler)")

        self._build_backup_tab()
        self._build_restore_tab()
        self._build_schedule_tab()

    # =========================================================================
    # TAB 1: BACKUP DATABASE
    # =========================================================================
    def _build_backup_tab(self):
        body_font = font_px(FONT_SIZE_BODY)
        bold_font = font_px(FONT_SIZE_BODY, "bold")
        caption_font = font_px(FONT_SIZE_CAPTION)
        h3_font = font_px(FONT_SIZE_H3, "bold")
        tab = self.tab_backup

        tk.Label(
            tab, text="Folder Tujuan Backup", font=bold_font,
            fg=TEXT_SECONDARY, bg=BG_MODAL_CANVAS, anchor="w"
        ).pack(fill="x", pady=(SP_0, SP_4))

        dest_box = tk.Frame(tab, bg=BG_MODAL_CANVAS)
        dest_box.pack(fill="x", pady=(SP_0, SP_12))

        default_dest = os.path.join(PROJECT_ROOT, "backups")
        dest_wrap, self.ent_backup_dest = create_text_input(
            dest_box, font=body_font, height=INPUT_HEIGHT_MD, pad_x=SP_12
        )
        dest_wrap.pack(side="left", fill="x", expand=True, padx=(SP_0, SP_8))
        self.ent_backup_dest.insert(0, default_dest)

        browse_wrap, _btn_browse = create_bordered_button(
            dest_box, text="Pilih Folder\u2026", variant="secondary", size="md", command=self._browse_backup_dest
        )
        browse_wrap.configure(width=_btn_browse.winfo_reqwidth() + 2, height=scale_dpi(INPUT_HEIGHT_MD))
        browse_wrap.pack_propagate(False)
        browse_wrap.pack(side="left")

        opt_box = tk.Frame(tab, bg=BG_MODAL_CANVAS)
        opt_box.pack(fill="x", pady=(SP_0, SP_12))

        self.var_bk_mysql = tk.BooleanVar(value=True)
        self.var_bk_sqlite = tk.BooleanVar(value=True)
        self.var_bk_verify = tk.BooleanVar(value=False)

        ttk.Checkbutton(opt_box, text="MySQL Server (pos_inventory_db)", variable=self.var_bk_mysql, style="Backup.TCheckbutton").pack(side="left", padx=(SP_0, SP_16))
        ttk.Checkbutton(opt_box, text="SQLite Lokal Mirror (tokoku.db)", variable=self.var_bk_sqlite, style="Backup.TCheckbutton").pack(side="left", padx=(SP_0, SP_16))
        ttk.Checkbutton(opt_box, text="Uji Restore Penuh (lambat untuk DB besar)", variable=self.var_bk_verify, style="Backup.TCheckbutton").pack(side="left")

        act_box = tk.Frame(tab, bg=BG_MODAL_CANVAS)
        act_box.pack(fill="x", pady=(SP_0, SP_12))

        self.btn_run_backup = create_btn_primary(
            act_box, text="Jalankan Backup Sekarang", command=self._do_run_backup_manual, size="md"
        )
        self.btn_run_backup.pack(side="left")

        self.lbl_backup_status = tk.Label(
            act_box, text="Siap menjalankan pencadangan.",
            font=caption_font, fg=TEXT_MUTED, bg=BG_MODAL_CANVAS, anchor="w"
        )
        self.lbl_backup_status.pack(side="left", fill="x", expand=True, padx=(SP_16, SP_0))
        auto_wrap_label(self.lbl_backup_status, margin=SP_8, min_width=160)

        tk.Frame(tab, bg=BORDER_DEFAULT, height=1).pack(fill="x", pady=(SP_0, SP_12))

        hist_header = tk.Frame(tab, bg=BG_MODAL_CANVAS)
        hist_header.pack(fill="x", pady=(SP_0, SP_8))
        tk.Label(hist_header, text="Riwayat File Backup Terkini", font=h3_font, fg=TEXT_PRIMARY, bg=BG_MODAL_CANVAS).pack(side="left")

        open_wrap, _btn_open = create_bordered_button(
            hist_header, text="Buka Folder", variant="secondary", size="sm", command=self._open_backup_folder
        )
        open_wrap.pack(side="right", padx=(SP_8, SP_0))

        sha_wrap, self.btn_verify_sha = create_bordered_button(
            hist_header, text="Verifikasi SHA-256", variant="secondary", size="sm", command=self._verify_selected_history_checksum
        )
        sha_wrap.pack(side="right", padx=(SP_8, SP_0))

        ref_wrap, _btn_ref = create_bordered_button(
            hist_header, text="Segarkan", variant="secondary", size="sm", command=self._load_history_list
        )
        ref_wrap.pack(side="right")

        tree_frame = tk.Frame(
            tab,
            bg=BG_SURFACE_CARD,
            relief="flat",
            bd=0,
            highlightthickness=1,
            highlightbackground=BORDER_DEFAULT,
        )
        tree_frame.pack(fill="both", expand=True)

        cols_spec = (
            ("filename", "Nama File Backup", 260, "w"),
            ("db_type", "Tipe Database", 100, "center"),
            ("size", "Ukuran", 88, "e"),
            ("created_at", "Tanggal Dibuat", 150, "center"),
            ("checksum", "Status Checksum SHA-256", 150, "center"),
        )
        self.tree_history = ttk.Treeview(
            tree_frame, columns=tuple(c[0] for c in cols_spec), show="headings", style="Backup.Treeview"
        )
        for key, text, width, anchor in cols_spec:
            self.tree_history.heading(key, text=text, anchor=anchor)
            self.tree_history.column(key, width=scale_dpi(width), anchor=anchor)

        setup_treeview_zebra_striping(self.tree_history)
        _attach_auto_scrollbars(tree_frame, self.tree_history)

    def _browse_backup_dest(self):
        d = filedialog.askdirectory(initialdir=self.ent_backup_dest.get(), parent=self)
        if d:
            self.ent_backup_dest.delete(0, "end")
            self.ent_backup_dest.insert(0, os.path.abspath(d))

    def _open_backup_folder(self):
        dest = self.ent_backup_dest.get()
        if os.path.isdir(dest):
            os.startfile(dest)
        else:
            messagebox.showwarning("Folder Tidak Ada", f"Folder '{dest}' belum dibuat.", parent=self)

    def _load_history_list(self):
        dest = self.ent_backup_dest.get()
        for item in self.tree_history.get_children():
            self.tree_history.delete(item)

        self._history_map = {}
        files = list_backup_files(dest, verify_checksum=False)
        for i, f in enumerate(files):
            tag = get_zebra_tag(i)
            if not f["has_checksum"]:
                chk_status = "TIDAK ADA"
            elif f["checksum_valid"] is True:
                chk_status = "VALID"
            elif f["checksum_valid"] is False:
                chk_status = "KORUP"
            else:
                chk_status = "SIAP (.sha256)"
            sz_str = f"{f['file_size_kb']:.1f} KB" if f["file_size_kb"] < 1024 else f"{(f['file_size_kb'] / 1024):.2f} MB"
            date_str = f.get("created_at") or f.get("created_at_str", "-")
            iid = self.tree_history.insert("", "end", values=(f["filename"], f["db_type"], sz_str, date_str, chk_status), tags=(tag,))
            self._history_map[iid] = f

    def _verify_selected_history_checksum(self):
        sel = self.tree_history.selection()
        if not sel:
            messagebox.showinfo("Pilih File", "Pilih satu file backup pada daftar riwayat terlebih dahulu.", parent=self)
            return
        iid = sel[0]
        info = getattr(self, "_history_map", {}).get(iid)
        if not info:
            return
        if not info.get("has_checksum"):
            messagebox.showwarning("Sidecar Tidak Ada", f"File '{info['filename']}' tidak memiliki file .sha256.", parent=self)
            return

        vals = list(self.tree_history.item(iid, "values"))
        if len(vals) >= 5:
            vals[4] = "MEMERIKSA..."
            self.tree_history.item(iid, values=vals)

        fp, sp = info["filepath"], info["sha256_filepath"]

        def _apply_one(ok):
            if not self.winfo_exists() or not self.tree_history.exists(iid):
                return
            v = list(self.tree_history.item(iid, "values"))
            if len(v) >= 5:
                v[4] = "VALID" if ok else "KORUP"
                self.tree_history.item(iid, values=v)

        run_in_background(lambda: verify_backup_checksum(fp, sp), on_done=_apply_one, root=self)

    def _do_run_backup_manual(self):
        if self.is_processing:
            return

        dest = self.ent_backup_dest.get().strip()
        bk_my, bk_sq, vf_my = self.var_bk_mysql.get(), self.var_bk_sqlite.get(), self.var_bk_verify.get()
        if not bk_my and not bk_sq:
            messagebox.showwarning("Pilih Database", "Pilih minimal satu tipe database untuk di-backup!", parent=self)
            return

        self._set_processing_state(True, self.btn_run_backup, "Sedang Mem-backup...", self.lbl_backup_status, "Menjalankan eksekusi backup dan menghitung SHA-256...", COLOR_BLUE)

        cancel_event = threading.Event()
        loading_modal = OperationLoadingModal(
            self,
            title="Memproses Backup Database...",
            header_title="Proses Backup Database Sedang Berjalan",
            header_subtitle="Sistem sedang mencadangkan database dan menghitung checksum SHA-256",
            default_headline="Sedang Mencadangkan Database...",
            steps=["Menyiapkan eksekusi backup database..."],
            warn_text="Semua klik dikunci sementara untuk mencegah Not Responding.\nGunakan tombol 'Batalkan Proses' di bawah jika perlu menghentikan backup.",
            on_cancel=cancel_event.set,
        )

        cfg = load_schedule_config()
        ret_days = cfg.get("retention_days", 30) if cfg.get("retention_enabled", True) else None
        ret_files = cfg.get("retention_max_files", 14) if cfg.get("retention_enabled", True) else None

        def _on_progress(step_msg):
            post_to_ui(loading_modal.set_progress, step_msg)

        def _task():
            return run_full_backup(
                output_dir=dest,
                backup_mysql=bk_my,
                backup_sqlite=bk_sq,
                verify_mysql=vf_my,
                retention_days=ret_days,
                retention_max_files=ret_files,
                on_progress=_on_progress,
                cancel_event=cancel_event,
            )

        def _on_done(res):
            loading_modal.stop_and_close()
            if not self.winfo_exists():
                return
            self._set_processing_state(False, self.btn_run_backup, "Jalankan Backup Sekarang", self.lbl_backup_status, "", COLOR_BLUE)

            st = res.get("status") if isinstance(res, dict) else None
            if st == "SUCCESS":
                ret_info = res.get("retention")
                del_count = ret_info.get("total_deleted", 0) if isinstance(ret_info, dict) else 0
                ret_txt = f" ({del_count} file lama dibersihkan)" if del_count > 0 else ""
                self.lbl_backup_status.config(text=f"Backup berhasil diselesaikan 100%!{ret_txt}", fg=COLOR_GREEN)
                try:
                    from desktop.telegram_notifier import send_backup_notification
                    send_backup_notification(res)
                except Exception as ex:
                    logger.warning(f"[Telegram Notice] Gagal kirim notifikasi backup: {ex}")
                messagebox.showinfo("Backup Sukses", "Pencadangan database berhasil diselesaikan secara utuh!", parent=self)
            elif st == "CANCELLED":
                self.lbl_backup_status.config(text="Backup dibatalkan oleh pengguna.", fg=TEXT_WARNING)
                messagebox.showinfo("Backup Dibatalkan", "Proses pencadangan telah dibatalkan dan file sementara dibersihkan.", parent=self)
            else:
                self.lbl_backup_status.config(text=f"Status Backup: {st}", fg=TEXT_WARNING)
                messagebox.showwarning("Status Backup", f"Hasil Backup: {st}\nDetail: {res}", parent=self)

            self._load_history_list()

        def _on_error(err):
            api_client.is_maintenance_busy = False
            loading_modal.stop_and_close()
            if not self.winfo_exists():
                return
            self._set_processing_state(False, self.btn_run_backup, "Jalankan Backup Sekarang", self.lbl_backup_status, f"Gagal: {err}", COLOR_RED)
            messagebox.showerror("Backup Gagal", f"Terjadi kesalahan saat mem-backup:\n{err}", parent=self)

        run_in_background(_task, on_done=_on_done, on_error=_on_error, root=self, pool="maintenance")

    # =========================================================================
    # TAB 2: RESTORE DATABASE (RBAC PROTECTED)
    # =========================================================================
    def _build_restore_tab(self):
        body_font = font_px(FONT_SIZE_BODY)
        bold_font = font_px(FONT_SIZE_BODY, "bold")
        caption_font = font_px(FONT_SIZE_CAPTION)
        tab = self.tab_restore

        warn_card = tk.Frame(
            tab,
            bg=BG_WARNING,
            padx=SP_12,
            pady=SP_12,
            relief="flat",
            bd=0,
            highlightthickness=1,
            highlightbackground=BORDER_DEFAULT,
        )
        warn_card.pack(fill="x", pady=(SP_0, SP_12))

        tk.Label(
            warn_card, text="Perlindungan Berlapis & Safety Net Restore",
            font=bold_font, fg=TEXT_WARNING, bg=BG_WARNING, anchor="w"
        ).pack(fill="x")

        lbl_restore = tk.Label(
            warn_card,
            text=(
                "- Operasi Restore menimpa database aktif dengan kondisi dari file backup yang dipilih.\n"
                "- Sistem otomatis membuat Safety Net Backup database saat ini sebelum menimpa data.\n"
                "- Verifikasi Checksum SHA-256 wajib lolos untuk mencegah restore file yang rusak.\n"
                "- Operasi ini dilindungi hak akses khusus Administrator."
            ),
            font=caption_font,
            fg=TEXT_WARNING,
            bg=BG_WARNING,
            justify="left",
            anchor="w",
        )
        lbl_restore.pack(fill="x", pady=(SP_4, SP_0))
        auto_wrap_label(lbl_restore, margin=SP_12, min_width=220)

        tk.Label(
            tab, text="Pilih File Backup (.sql atau .db)", font=bold_font,
            fg=TEXT_SECONDARY, bg=BG_MODAL_CANVAS, anchor="w"
        ).pack(fill="x", pady=(SP_0, SP_4))

        picker_box = tk.Frame(tab, bg=BG_MODAL_CANVAS)
        picker_box.pack(fill="x", pady=(SP_0, SP_8))

        rf_wrap, self.ent_restore_file = create_text_input(
            picker_box, font=body_font, height=INPUT_HEIGHT_MD, pad_x=SP_12
        )
        rf_wrap.pack(side="left", fill="x", expand=True, padx=(SP_0, SP_8))

        pick_wrap, _btn_pick = create_bordered_button(
            picker_box, text="Pilih File Backup...", variant="secondary", size="md", command=self._browse_restore_file
        )
        pick_wrap.pack(side="left")

        self.var_clean_restore = tk.BooleanVar(value=True)
        ttk.Checkbutton(
            tab,
            text="Pembersihan Total Residu (Clean Recreate DB target setelah Safety Net selesai)",
            variable=self.var_clean_restore,
            style="Backup.TCheckbutton",
        ).pack(anchor="w", pady=(SP_0, SP_12))

        self.meta_card = tk.Frame(
            tab,
            bg=BG_INPUT_MUTED,
            padx=SP_12,
            pady=SP_12,
            relief="flat",
            bd=0,
            highlightthickness=1,
            highlightbackground=BORDER_DEFAULT,
        )
        self.meta_card.pack(fill="x", pady=(SP_0, SP_12))

        self.lbl_meta_type = tk.Label(self.meta_card, text="Tipe Database : -", font=body_font, fg=TEXT_PRIMARY, bg=BG_INPUT_MUTED, anchor="w")
        self.lbl_meta_type.pack(fill="x")
        self.lbl_meta_size = tk.Label(self.meta_card, text="Ukuran File   : -", font=body_font, fg=TEXT_PRIMARY, bg=BG_INPUT_MUTED, anchor="w")
        self.lbl_meta_size.pack(fill="x")
        self.lbl_meta_checksum = tk.Label(self.meta_card, text="Status SHA-256: -", font=bold_font, fg=TEXT_PRIMARY, bg=BG_INPUT_MUTED, anchor="w")
        self.lbl_meta_checksum.pack(fill="x")

        self.lbl_meta_warning = tk.Label(
            self.meta_card, text="", font=caption_font, fg=COLOR_AMBER,
            bg=BG_INPUT_MUTED, justify="left", anchor="w"
        )
        auto_wrap_label(self.lbl_meta_warning, margin=SP_12, min_width=220)

        act_frame = tk.Frame(tab, bg=BG_MODAL_CANVAS)
        act_frame.pack(fill="x")
        self.btn_run_restore = create_btn_danger(
            act_frame, text="Mulai Restore Database...", command=self._do_restore_with_rbac, size="md"
        )
        self.btn_run_restore.pack(side="left")

        self.lbl_restore_status = tk.Label(
            act_frame, text="Pilih file backup untuk memulai.",
            font=caption_font, fg=TEXT_MUTED, bg=BG_MODAL_CANVAS, anchor="w"
        )
        self.lbl_restore_status.pack(side="left", fill="x", expand=True, padx=(SP_16, SP_0))
        auto_wrap_label(self.lbl_restore_status, margin=SP_8, min_width=160)

    def _browse_restore_file(self):
        if self.is_processing:
            return
        f = filedialog.askopenfilename(
            title="Pilih File Backup Database",
            filetypes=[("Database Backup", "*.sql;*.db"), ("MySQL Dump", "*.sql"), ("SQLite Database", "*.db"), ("Semua File", "*.*")],
            parent=self,
        )
        if f:
            full_p = os.path.abspath(f)
            self.ent_restore_file.delete(0, "end")
            self.ent_restore_file.insert(0, full_p)
            self._inspect_restore_file(full_p)

    def _inspect_restore_file(self, fpath):
        if not os.path.exists(fpath):
            return

        is_sql = fpath.lower().endswith(".sql")
        is_db = fpath.lower().endswith(".db")
        db_type_str = "MySQL Server (.sql)" if is_sql else ("SQLite Lokal (.db)" if is_db else "Format Tidak Dikenal")

        sz = os.path.getsize(fpath) / 1024.0
        sz_str = f"{sz:.1f} KB" if sz < 1024 else f"{(sz / 1024):.2f} MB"

        sha_path = fpath + ".sha256"
        if os.path.exists(sha_path):
            if sz <= 5120:
                is_valid = verify_backup_checksum(fpath, sha_path)
                chk_str = "VALID & COCOK" if is_valid else "KORUP / CHECKSUM TIDAK COCOK"
                chk_color = COLOR_GREEN if is_valid else COLOR_RED
                self.lbl_meta_checksum.config(text=f"Status SHA-256: {chk_str}", fg=chk_color)
            else:
                self.lbl_meta_checksum.config(text="Status SHA-256: Memeriksa integritas file besar...", fg=COLOR_BLUE)
                run_in_background(
                    lambda: verify_backup_checksum(fpath, sha_path),
                    on_done=lambda valid: (
                        self.winfo_exists()
                        and self.ent_restore_file.get().strip() == fpath
                        and self.lbl_meta_checksum.config(
                            text=f"Status SHA-256: {'VALID & COCOK' if valid else 'KORUP / CHECKSUM TIDAK COCOK'}",
                            fg=COLOR_GREEN if valid else COLOR_RED,
                        )
                    ),
                    root=self,
                )
        else:
            self.lbl_meta_checksum.config(text="Status SHA-256: Tidak Ada File .sha256 Sidecar (Harap Berhati-hati)", fg=COLOR_YELLOW)

        self.lbl_meta_type.config(text=f"Tipe Database : {db_type_str}")
        self.lbl_meta_size.config(text=f"Ukuran File   : {sz_str}")

        if is_sql and sz < 2048:
            self.lbl_meta_warning.config(
                text=(
                    "PERINGATAN UKURAN: File backup ini berukuran kecil (< 2 MB / Data Minimal/Seed).\n"
                    "Pastikan Anda tidak sedang menimpa data transaksi operasional produksi aktif secara tidak sengaja!"
                )
            )
            self.lbl_meta_warning.pack(fill="x", pady=(SP_4, SP_0))
        else:
            self.lbl_meta_warning.pack_forget()

    def _do_restore_with_rbac(self):
        if self.is_processing:
            return
        fpath = self.ent_restore_file.get().strip()
        if not fpath or not os.path.exists(fpath):
            messagebox.showerror("File Belum Dipilih", "Pilih file backup .sql atau .db yang valid terlebih dahulu!", parent=self)
            return

        cur_user = getattr(self.main_app, "current_user", None) or {}
        role_name = (cur_user.get("role") or cur_user.get("role_name") or "").strip().upper()
        user_perms = cur_user.get("permissions") if isinstance(cur_user, dict) else None
        if isinstance(user_perms, list):
            has_access = (role_name == "ADMIN") or ("*" in user_perms)
        else:
            has_access = role_name == "ADMIN"
        if not has_access:
            messagebox.showerror("Akses Ditolak", "Operasi Restore hanya dapat dilakukan oleh akun dengan hak akses Administrator!", parent=self)
            return

        self._prompt_admin_password_modal(fpath)

    def _prompt_admin_password_modal(self, fpath):
        if self.is_processing:
            return
        pwd_win = tk.Toplevel(self)
        pwd_win.title("Konfirmasi Otorisasi Admin")
        _pw, _ph = clamp_window_geometry(pwd_win, 460, 240, apply_scale=True)
        pwd_win.geometry(f"{_pw}x{_ph}")
        pwd_win.resizable(False, False)
        pwd_win.configure(bg=BG_MODAL_CANVAS)
        pwd_win.transient(self)
        pwd_win.grab_set()

        try:
            center_window(pwd_win, _pw, _ph, self)
        except Exception:
            pass

        body_font = font_px(FONT_SIZE_BODY)
        caption_font = font_px(FONT_SIZE_CAPTION)
        h3_font = font_px(FONT_SIZE_H3, "bold")

        p_body = tk.Frame(pwd_win, bg=BG_MODAL_CANVAS, padx=SP_24, pady=SP_16)
        p_body.pack(fill="both", expand=True)

        tk.Label(p_body, text="Otorisasi Operasi Restore", font=h3_font, fg=TEXT_PRIMARY, bg=BG_MODAL_CANVAS, anchor="w").pack(fill="x", pady=(SP_0, SP_4))
        lbl_info = tk.Label(
            p_body,
            text="Masukkan password akun Administrator Anda untuk melanjutkan proses restore:",
            font=caption_font, fg=TEXT_SECONDARY, bg=BG_MODAL_CANVAS, justify="left", anchor="w",
        )
        lbl_info.pack(fill="x", pady=(SP_0, SP_12))
        auto_wrap_label(lbl_info, margin=SP_8, min_width=200)

        p_wrap, ent_pwd = create_text_input(p_body, font=body_font, height=INPUT_HEIGHT_MD, pad_x=SP_12)
        ent_pwd.configure(show="*")
        p_wrap.pack(fill="x", pady=(SP_0, SP_16))

        btn_box = tk.Frame(p_body, bg=BG_MODAL_CANVAS)
        btn_box.pack(fill="x", side="bottom")

        btn_verify = create_btn_danger(btn_box, text="Otorisasi & Restore", size="md")

        def _restore_verify_btn():
            if pwd_win.winfo_exists():
                btn_verify.configure(state="normal", text="Otorisasi & Restore")

        def _do_verify():
            pwd = ent_pwd.get().strip()
            if not pwd:
                messagebox.showerror("Password Kosong", "Masukkan password Admin!", parent=pwd_win)
                return

            btn_verify.configure(state="disabled", text="Memverifikasi...")

            def _task():
                return api_client.verify_admin(pwd)

            def _on_done(auth_res):
                if not pwd_win.winfo_exists():
                    return
                if not auth_res or not auth_res.get("ok"):
                    _restore_verify_btn()
                    messagebox.showerror("Password Salah", "Password Administrator tidak cocok!", parent=pwd_win)
                    return
                pwd_win.destroy()
                self._execute_restore_confirmed(fpath)

            def _on_err(err):
                if not pwd_win.winfo_exists():
                    return
                _restore_verify_btn()
                if isinstance(err, ForbiddenError):
                    messagebox.showerror("Akses Ditolak", str(err) or "Operasi Restore hanya dapat dilakukan oleh akun Administrator!", parent=pwd_win)
                else:
                    messagebox.showerror("Verifikasi Gagal", f"Autentikasi gagal: {err}", parent=pwd_win)

            run_in_background(_task, on_done=_on_done, on_error=_on_err, root=pwd_win)

        btn_verify.configure(command=_do_verify)
        btn_verify.pack(side="right", padx=(SP_8, SP_0))
        cancel_wrap, _btn_cancel_pwd = create_bordered_button(
            btn_box, text="Batal [Esc]", variant="secondary", size="md", command=pwd_win.destroy
        )
        cancel_wrap.pack(side="right")
        ent_pwd.bind("<Return>", lambda e: _do_verify())
        pwd_win.bind("<Escape>", lambda _e: pwd_win.destroy())
        pwd_win.after(80, lambda: ent_pwd.focus_set() if pwd_win.winfo_exists() else None)

    def _execute_restore_confirmed(self, fpath):
        if self.is_processing:
            return

        fname = os.path.basename(fpath)
        sz = os.path.getsize(fpath) / 1024.0
        sz_str = f"{sz:.1f} KB" if sz < 1024 else f"{(sz / 1024):.2f} MB"
        is_sql = fpath.lower().endswith(".sql")

        sha_path = fpath + ".sha256"
        if not os.path.exists(sha_path):
            messagebox.showerror(
                "Checksum SHA-256 Wajib Tidak Ditemukan",
                f"RESTORE DITOLAK: File sidecar integritas '{fname}.sha256' tidak ditemukan!\n\n"
                "Untuk mencegah pemulihan dari dump rusak atau termodifikasi, restore dari UI mewajibkan file sidecar .sha256 yang valid.",
                parent=self,
            )
            return

        if hasattr(self, "btn_run_restore"):
            self.btn_run_restore.configure(state="disabled", text="Memeriksa Antrean Offline...")

        def _check_sync():
            return api_client.get_sync_status()

        def _after_sync_check(sync_stat=None, sync_err=None):
            if hasattr(self, "winfo_exists") and not self.winfo_exists():
                return
            if hasattr(self, "btn_run_restore"):
                self.btn_run_restore.configure(state="normal", text="Mulai Restore Database...")
            if sync_err is not None:
                warn_sync_fail = (
                    f"PERINGATAN PEMERIKSAAN SINKRONISASI GAGAL\n\n"
                    f"Sistem tidak dapat memeriksa status transaksi offline lokal ({sync_err}).\n\n"
                    f"Jika terdapat transaksi kasir offline yang belum terunggah, proses restore akan menimpanya secara permanen!\n\n"
                    f"Apakah Anda yakin ingin mengabaikan dan tetap melanjutkan proses restore?"
                )
                if not messagebox.askyesno("Peringatan Status Offline", warn_sync_fail, parent=self, icon="warning"):
                    return
            else:
                pending_trxs = sync_stat.get("pending_offline_trxs", 0) if sync_stat else 0
                if pending_trxs > 0:
                    warn_offline = (
                        f"PERINGATAN TRANSAKSI OFFLINE BELUM TERUNGGAH\n\n"
                        f"Terdapat {pending_trxs} transaksi kasir di database SQLite lokal yang belum diunggah ke server MySQL!\n\n"
                        f"Menjalankan restore sekarang akan menimpa master data dan berisiko menghilangkan data transaksi offline.\n\n"
                        f"Disarankan mengunggah transaksi offline terlebih dahulu di menu Pengaturan Database.\n\n"
                        f"Apakah Anda yakin ingin mengabaikan dan tetap melanjutkan restore?"
                    )
                    if not messagebox.askyesno("Peringatan Antrian Offline", warn_offline, parent=self, icon="warning"):
                        return
            self._continue_restore_confirmed(fpath, fname, sz, sz_str, is_sql)

        run_in_background(
            _check_sync,
            on_done=lambda stat: _after_sync_check(sync_stat=stat),
            on_error=lambda err: _after_sync_check(sync_err=err),
            root=self,
        )

    def _continue_restore_confirmed(self, fpath, fname, sz, sz_str, is_sql):
        if is_sql and sz < 2048:
            disparity_warn = (
                f"PERINGATAN DISPARITAS UKURAN BACKUP\n\n"
                f"File Target: {fname}\n"
                f"Ukuran file tergolong sangat kecil: {sz_str} (< 2 MB).\n\n"
                f"File ini kemungkinan besar berisi data seed / minimal / pengujian.\n"
                f"Menimpa database aktif dengan file ini akan MENGGANTIKAN seluruh transaksi operasional yang ada saat ini.\n\n"
                f"Apakah Anda benar-benar yakin ingin melanjutkan?"
            )
            if not messagebox.askyesno("Peringatan Risiko Tinggi", disparity_warn, parent=self, icon="warning"):
                return

        confirm_msg = (
            f"KONFIRMASI FINAL RESTORE DATABASE\n\n"
            f"File Target: {fname}\n"
            f"Sistem akan membuat Safety Net otomatis, lalu menimpa database dengan file ini.\n\n"
            f"Apakah Anda benar-benar yakin ingin melanjutkan?"
        )
        if not messagebox.askyesno("Konfirmasi Mutlak", confirm_msg, parent=self, icon="warning"):
            return

        self._set_processing_state(True, self.btn_run_restore, "Sedang Merestore...", self.lbl_restore_status, "Menjalankan safety net & restore database...", COLOR_BLUE)

        loading_modal = OperationLoadingModal(
            self,
            title="Memproses Restore Database...",
            header_title="Restore Database Sedang Berjalan",
            header_subtitle="Sistem sedang mengamankan & memulihkan database secara menyeluruh",
            default_headline="Sedang Memulihkan Database...",
            steps=[
                "Langkah 1/3: Membuat Safety Net Backup otomatis...",
                "Langkah 2/3: Menyiapkan skema & menyinkronkan data...",
                "Langkah 3/3: Memulihkan tabel & memvalidasi integritas relasi...",
            ],
            warn_text="Semua klik dikunci sementara untuk mencegah Not Responding.\nMohon tunggu dan jangan menutup aplikasi sampai proses pemulihan selesai.",
        )

        clean_target = self.var_clean_restore.get() if hasattr(self, "var_clean_restore") else True
        api_client.is_maintenance_busy = True

        def _task():
            try:
                return run_database_restore(fpath, verify_checksum=True, clean_target_db=clean_target)
            finally:
                api_client.is_maintenance_busy = False

        def _on_done(res):
            api_client.is_maintenance_busy = False
            loading_modal.stop_and_close()
            if not self.winfo_exists():
                return
            self._set_processing_state(False, self.btn_run_restore, "Mulai Restore Database...", self.lbl_restore_status, "", COLOR_BLUE)

            st = res.get("status") if isinstance(res, dict) else None
            tbl_cnt = res.get("restored_tables_count", "-") if isinstance(res, dict) else "-"
            prod_cnt = res.get("products_count", "-") if isinstance(res, dict) else "-"
            user_cnt = res.get("users_count", "-") if isinstance(res, dict) else "-"
            safety_f = res.get("safety_backup_file", "-") if isinstance(res, dict) else "-"
            db_type = res.get("db_type", "mysql") if isinstance(res, dict) else "mysql"

            cur_user = getattr(self.main_app, "current_user", None) or {}
            admin_name = cur_user.get("username") or cur_user.get("name") or "Administrator"

            try:
                from desktop.telegram_notifier import send_restore_notification
                send_restore_notification(
                    status=st or "UNKNOWN",
                    target_file=fpath,
                    db_type=db_type,
                    restored_by=admin_name,
                    tables_count=tbl_cnt,
                    products_count=prod_cnt,
                    users_count=user_cnt,
                    safety_backup_file=safety_f,
                    error_message=None if st == "SUCCESS" else str(res),
                )
            except Exception as ex:
                logger.warning(f"[Telegram Notice] Gagal kirim notifikasi restore: {ex}")

            if st == "SUCCESS":
                self.lbl_restore_status.config(text="Restore database berhasil 100%!", fg=COLOR_GREEN)
                msg = (
                    "RESTORE DATABASE BERHASIL LENGKAP!\n\n"
                    f"- Tipe Database  : {str(db_type).upper()}\n"
                    f"- Tabel Terbentuk: {tbl_cnt} tabel\n"
                    f"- Total Produk   : {prod_cnt} SKU\n"
                    f"- Total User     : {user_cnt} akun\n"
                    f"- Safety Net     : {safety_f}\n\n"
                    "Data operasional telah diperbarui sesuai file backup.\n"
                    "Notifikasi hasil restore telah dikirim ke Telegram.\n\n"
                    "Silakan logout dan restart aplikasi agar sesi dan koneksi baru aktif sepenuhnya."
                )
                messagebox.showinfo("Restore Sukses", msg, parent=self)
                try:
                    self.close_modal()
                except Exception:
                    pass
                if self.main_app and hasattr(self.main_app, "_do_logout"):
                    self.main_app._do_logout(force=True)
            else:
                self.lbl_restore_status.config(text=f"Status Restore: {st}", fg=TEXT_WARNING)
                messagebox.showwarning("Status Restore", f"Hasil: {st}\nDetail: {res}", parent=self)

        def _on_error(err):
            api_client.is_maintenance_busy = False
            loading_modal.stop_and_close()
            if not self.winfo_exists():
                return
            self._set_processing_state(False, self.btn_run_restore, "Mulai Restore Database...", self.lbl_restore_status, f"Gagal: {err}", COLOR_RED)
            try:
                from desktop.telegram_notifier import send_restore_notification
                cur_user = getattr(self.main_app, "current_user", None) or {}
                admin_name = cur_user.get("username") or cur_user.get("name") or "Administrator"
                send_restore_notification(status="FAILED", target_file=fpath, restored_by=admin_name, error_message=str(err))
            except Exception as ex:
                logger.warning(f"[Telegram Notice] Gagal kirim notifikasi restore gagal: {ex}")

            err_text = str(err)
            messagebox.showerror(
                "Restore Gagal",
                f"Terjadi kesalahan saat restore database:\n\n{err_text}\n\n"
                f"INFORMASI PENYELAMATAN DATA:\n"
                f"Sistem telah membuat cadangan keselamatan (Safety Net) sebelum restore di folder:\n"
                f"backups/pre_restore_safety/\n\n"
                f"Jika database target kosong, Anda dapat memulihkan kembali menggunakan file Safety Net tersebut.",
                parent=self,
            )

        run_in_background(_task, on_done=_on_done, on_error=_on_error, root=self, pool="maintenance")

    # =========================================================================
    # TAB 3: PENJADWALAN OTOMATIS (TASK SCHEDULER)
    # =========================================================================
    def _build_schedule_tab(self):
        body_font = font_px(FONT_SIZE_BODY)
        bold_font = font_px(FONT_SIZE_BODY, "bold")
        caption_font = font_px(FONT_SIZE_CAPTION)
        h3_font = font_px(FONT_SIZE_H3, "bold")
        tab = self.tab_schedule
        cfg = load_schedule_config()

        self.var_sch_enabled = tk.BooleanVar(value=cfg.get("enabled", True))
        ttk.Checkbutton(
            tab,
            text="Aktifkan Backup Otomatis Terjadwal (Windows Task Scheduler)",
            variable=self.var_sch_enabled,
            style="Backup.TCheckbutton",
        ).pack(anchor="w", pady=(SP_0, SP_12))

        time_box = tk.Frame(tab, bg=BG_MODAL_CANVAS)
        time_box.pack(fill="x", pady=(SP_0, SP_12))
        time_box.columnconfigure(0, weight=1, uniform="schcol")
        time_box.columnconfigure(1, weight=1, uniform="schcol")

        c_freq = tk.Frame(time_box, bg=BG_MODAL_CANVAS)
        c_freq.grid(row=0, column=0, sticky="ew", padx=(SP_0, scale_dpi(SP_8)))
        tk.Label(c_freq, text="Frekuensi", font=bold_font, fg=TEXT_SECONDARY, bg=BG_MODAL_CANVAS, anchor="w").pack(fill="x", pady=(SP_0, scale_dpi(SP_4)))
        fq_wrap, self.cb_frequency = create_combobox_input(
            c_freq, values=["DAILY", "WEEKLY"], state="readonly", style="Backup.TCombobox", font=body_font, height=INPUT_HEIGHT_MD, bg=BG_MODAL_CANVAS
        )
        self.cb_frequency.set(cfg.get("frequency", "DAILY"))
        fq_wrap.pack(fill="x")

        c_time = tk.Frame(time_box, bg=BG_MODAL_CANVAS)
        c_time.grid(row=0, column=1, sticky="ew", padx=(scale_dpi(SP_8), SP_0))
        tk.Label(c_time, text="Jam Eksekusi (24 Jam)", font=bold_font, fg=TEXT_SECONDARY, bg=BG_MODAL_CANVAS, anchor="w").pack(fill="x", pady=(SP_0, scale_dpi(SP_4)))
        time_values = sorted(list(set([f"{h:02d}:00" for h in range(24)] + ["23:00", "23:30", "00:00", "01:00", "02:00", "03:00"])))
        tm_wrap, self.cb_time = create_combobox_input(
            c_time, values=time_values, state="readonly", style="Backup.TCombobox", font=body_font, height=INPUT_HEIGHT_MD, bg=BG_MODAL_CANVAS
        )
        self.cb_time.set(cfg.get("time", "23:00"))
        tm_wrap.pack(fill="x")

        tk.Label(
            tab, text="Folder Tujuan Otomatis", font=bold_font,
            fg=TEXT_SECONDARY, bg=BG_MODAL_CANVAS, anchor="w"
        ).pack(fill="x", pady=(SP_0, SP_4))
        sch_dest_box = tk.Frame(tab, bg=BG_MODAL_CANVAS)
        sch_dest_box.pack(fill="x", pady=(SP_0, SP_12))

        sd_wrap, self.ent_sch_dest = create_text_input(
            sch_dest_box, font=body_font, height=INPUT_HEIGHT_MD, pad_x=SP_12
        )
        sd_wrap.pack(side="left", fill="x", expand=True, padx=(SP_0, SP_8))
        self.ent_sch_dest.insert(0, cfg.get("destination_dir", "backups"))

        sd_btn_wrap, _btn_sd = create_bordered_button(
            sch_dest_box, text="Pilih Folder\u2026", variant="secondary", size="md", command=self._browse_sch_dest
        )
        sd_btn_wrap.configure(width=_btn_sd.winfo_reqwidth() + 2, height=scale_dpi(INPUT_HEIGHT_MD))
        sd_btn_wrap.pack_propagate(False)
        sd_btn_wrap.pack(side="left")

        ret_box = tk.Frame(tab, bg=BG_MODAL_CANVAS)
        ret_box.pack(fill="x", pady=(SP_0, SP_8))

        self.var_sch_ret_enabled = tk.BooleanVar(value=cfg.get("retention_enabled", True))
        ttk.Checkbutton(
            ret_box, text="Pembersihan Otomatis File Lama (Retensi):",
            variable=self.var_sch_ret_enabled, style="Backup.TCheckbutton"
        ).pack(side="left", padx=(SP_0, SP_8))

        tk.Label(ret_box, text="Maksimal", font=body_font, fg=TEXT_PRIMARY, bg=BG_MODAL_CANVAS).pack(side="left", padx=(SP_0, SP_4))
        self.sp_max_files = ttk.Spinbox(ret_box, from_=1, to=100, width=5, style="Backup.TSpinbox", font=body_font)
        self.sp_max_files.set(cfg.get("retention_max_files", 14))
        self.sp_max_files.pack(side="left", padx=(SP_0, SP_4))

        tk.Label(ret_box, text="File / DB, atau Usia Maks", font=body_font, fg=TEXT_PRIMARY, bg=BG_MODAL_CANVAS).pack(side="left", padx=(SP_0, SP_4))
        self.sp_max_days = ttk.Spinbox(ret_box, from_=1, to=365, width=5, style="Backup.TSpinbox", font=body_font)
        self.sp_max_days.set(cfg.get("retention_days", 30))
        self.sp_max_days.pack(side="left", padx=(SP_0, SP_4))
        tk.Label(ret_box, text="Hari", font=body_font, fg=TEXT_PRIMARY, bg=BG_MODAL_CANVAS).pack(side="left")

        self.var_sch_tg = tk.BooleanVar(value=cfg.get("telegram_notification", True))
        ttk.Checkbutton(
            tab,
            text="Kirim Notifikasi Laporan Hasil & Peringatan ke Telegram",
            variable=self.var_sch_tg,
            style="Backup.TCheckbutton",
        ).pack(anchor="w", pady=(SP_0, SP_12))

        tk.Frame(tab, bg=BORDER_DEFAULT, height=1).pack(fill="x", pady=(SP_0, SP_12))

        os_card = tk.Frame(
            tab,
            bg=BG_INPUT_MUTED,
            padx=SP_12,
            pady=SP_12,
            relief="flat",
            bd=0,
            highlightthickness=1,
            highlightbackground=BORDER_DEFAULT,
        )
        os_card.pack(fill="x", pady=(SP_0, SP_12))

        tk.Label(os_card, text="Status Windows Task Scheduler", font=h3_font, fg=TEXT_PRIMARY, bg=BG_INPUT_MUTED, anchor="w").pack(fill="x", pady=(SP_0, SP_4))
        info_grid = tk.Frame(os_card, bg=BG_INPUT_MUTED)
        info_grid.pack(fill="x")
        info_grid.columnconfigure(0, weight=1)
        info_grid.columnconfigure(1, weight=1)

        self.lbl_sch_os_status = tk.Label(info_grid, text="Status Task   : Memeriksa...", font=caption_font, fg=TEXT_PRIMARY, bg=BG_INPUT_MUTED, anchor="w")
        self.lbl_sch_os_status.grid(row=0, column=0, sticky="w", padx=(SP_0, SP_16))

        self.lbl_sch_os_user = tk.Label(info_grid, text="Run As User   : -", font=caption_font, fg=TEXT_PRIMARY, bg=BG_INPUT_MUTED, anchor="w")
        self.lbl_sch_os_user.grid(row=0, column=1, sticky="w")

        self.lbl_sch_os_next = tk.Label(info_grid, text="Jadwal Berikut: -", font=caption_font, fg=TEXT_PRIMARY, bg=BG_INPUT_MUTED, anchor="w")
        self.lbl_sch_os_next.grid(row=1, column=0, sticky="w", padx=(SP_0, SP_16), pady=(SP_4, SP_0))

        self.lbl_sch_os_last = tk.Label(info_grid, text="Hasil Terakhir: -", font=caption_font, fg=TEXT_PRIMARY, bg=BG_INPUT_MUTED, anchor="w")
        self.lbl_sch_os_last.grid(row=1, column=1, sticky="w", pady=(SP_4, SP_0))

        sch_act = tk.Frame(tab, bg=BG_MODAL_CANVAS)
        sch_act.pack(fill="x")

        create_btn_primary(
            sch_act, text="Simpan & Perbarui Jadwal OS", command=self._save_schedule_and_register_os, size="md"
        ).pack(side="left")

        trig_wrap, _btn_trig = create_bordered_button(
            sch_act, text="Uji Trigger Sekarang", variant="secondary", size="md", command=self._do_trigger_sch_now
        )
        trig_wrap.pack(side="left", padx=(SP_8, SP_0))

        ref_os_wrap, _btn_ref_os = create_bordered_button(
            sch_act, text="Refresh Status OS", variant="secondary", size="md", command=self._load_scheduler_ui_status
        )
        ref_os_wrap.pack(side="left", padx=(SP_8, SP_0))

    def _browse_sch_dest(self):
        d = filedialog.askdirectory(initialdir=self.ent_sch_dest.get(), parent=self)
        if d:
            self.ent_sch_dest.delete(0, "end")
            self.ent_sch_dest.insert(0, os.path.abspath(d))

    def _load_scheduler_ui_status(self):
        def _bg_worker():
            try:
                return get_scheduler_status()
            except Exception as e:
                return {"exists": False, "status": "ERROR", "message": str(e)}

        def _update(st):
            try:
                if not self.winfo_exists():
                    return
            except Exception:
                return
            if isinstance(st, dict) and st.get("exists"):
                self.lbl_sch_os_status.config(text=f"Status Task   : {st.get('status', 'Ready')}", fg=COLOR_GREEN)
                self.lbl_sch_os_user.config(text=f"Run As User   : {st.get('run_as_user', '-')} ({st.get('logon_mode', '-')})")
                self.lbl_sch_os_next.config(text=f"Jadwal Berikut: {st.get('next_run_time', '-')}")
                res_code = st.get("last_result", "-")
                res_txt = f"{res_code} (Berhasil)" if str(res_code) == "0" else str(res_code)
                self.lbl_sch_os_last.config(text=f"Hasil Terakhir: {res_txt}")
            else:
                self.lbl_sch_os_status.config(text="Status Task   : Belum Terdaftar", fg=COLOR_YELLOW)
                self.lbl_sch_os_user.config(text="Run As User   : -")
                self.lbl_sch_os_next.config(text="Jadwal Berikut: -")
                self.lbl_sch_os_last.config(text="Hasil Terakhir: -")

        with non_blocking_busy():
            run_in_background(_bg_worker, on_done=_update, root=self)

    def _save_schedule_and_register_os(self):
        cfg = load_schedule_config()
        cfg["enabled"] = self.var_sch_enabled.get()
        cfg["frequency"] = self.cb_frequency.get()
        cfg["time"] = self.cb_time.get()
        cfg["destination_dir"] = self.ent_sch_dest.get().strip()
        cfg["retention_enabled"] = self.var_sch_ret_enabled.get()
        try:
            cfg["retention_max_files"] = int(self.sp_max_files.get())
            cfg["retention_days"] = int(self.sp_max_days.get())
        except Exception:
            pass
        cfg["telegram_notification"] = self.var_sch_tg.get()
        if not save_schedule_config(cfg):
            messagebox.showerror(
                "Gagal Menyimpan Jadwal",
                "Tidak dapat menulis file konfigurasi backup_schedule_config.json.\n"
                "Periksa hak akses tulis folder aplikasi (atau jalankan sebagai Administrator).",
                parent=self,
            )
            return

        def _worker():
            if cfg["enabled"]:
                return ("register", register_scheduled_task(frequency=cfg["frequency"], time_str=cfg["time"]))
            return ("delete", delete_scheduled_task())

        def _done(out):
            if not self.winfo_exists():
                return
            action, res = out
            if action == "register":
                if res.get("status") == "SUCCESS":
                    messagebox.showinfo("Jadwal Disimpan", "Konfigurasi jadwal berhasil disimpan dan didaftarkan ke Windows Task Scheduler!", parent=self)
                else:
                    messagebox.showwarning("Peringatan Jadwal", f"Konfigurasi JSON tersimpan, namun registrasi OS:\n{res.get('error')}", parent=self)
            else:
                messagebox.showinfo("Jadwal Dinonaktifkan", "Penjadwalan backup otomatis berhasil dinonaktifkan di Windows Task Scheduler.", parent=self)
            self._load_scheduler_ui_status()

        run_in_background(
            _worker,
            on_done=_done,
            on_error=lambda err: self.winfo_exists() and messagebox.showerror("Jadwal Gagal", f"Gagal mengatur Task Scheduler:\n{err}", parent=self),
            root=self,
        )

    def _do_trigger_sch_now(self):
        def _done(res):
            if not self.winfo_exists():
                return
            if res.get("status") == "SUCCESS":
                messagebox.showinfo("Task Dipicu", "Perintah eksekusi telah dikirim ke Windows Task Scheduler. Periksa log atau riwayat setelah beberapa detik.", parent=self)
            else:
                messagebox.showerror("Gagal Memicu", f"Gagal memicu task di Task Scheduler:\n{res.get('error')}", parent=self)
            safe_after(self, 3000, self._load_scheduler_ui_status)

        run_in_background(
            run_scheduled_task_now,
            on_done=_done,
            on_error=lambda err: self.winfo_exists() and messagebox.showerror("Gagal Memicu", f"Gagal memicu task:\n{err}", parent=self),
            root=self,
        )


__all__ = ["BackupRestoreDialog", "OperationLoadingModal"]
