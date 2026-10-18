import os
import sys
import json
import sqlite3
import subprocess
import tkinter as tk
from tkinter import ttk, messagebox, filedialog
import customtkinter as ctk
from datetime import datetime

from desktop.styles import (
    BG_CARD,
    BG_INPUT_FIELD,
    BG_INPUT_MUTED,
    BG_MAIN,
    BG_MODAL_CANVAS,
    BG_MODAL_CARD,
    BG_MODAL_HEADER,
    BG_SURFACE,
    BG_SURFACE_CARD,
    BG_SIDEBAR_HOVER,
    TEXT_ON_DARK,
    TEXT_TEAL_LIGHT,
    BG_WARNING,
    TEXT_WARNING,
    BG_DARK_AMBER,
    COLOR_AMBER,
    BORDER_DEFAULT,
    BORDER_FOCUS,
    COLOR_BLUE,
    COLOR_GREEN,
    COLOR_PRIMARY,
    COLOR_RED,
    COLOR_RED_HOVER,
    COLOR_YELLOW,
    FONT_BOLD,
    FONT_MONO,
    FONT_NAME,
    FONT_REGULAR,
    FONT_SMALL,
    FONT_SUBTITLE,
    FONT_TITLE,
    TEXT_MUTED,
    TEXT_PLACEHOLDER,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
    attach_focus_lifecycle,
    center_window,
    scale_dpi,
    set_window_icon,
    get_zebra_tag,
    setup_treeview_zebra_striping,
)
from desktop.design_system import FONT_BODY, FONT_CAPTION, FONT_LABEL, FONT_MICRO, FONT_SUB_SECTION, auto_wrap_label
from desktop.spacing import SP_0, SP_10, SP_12, SP_16, SP_2, SP_20, SP_32, SP_4, SP_6, SP_8
from desktop.api_client import api_client, run_in_background, ForbiddenError
from desktop.views.modal_helper import StandardModal
from desktop.views.button_helper import (
    create_btn_primary, create_btn_success, create_btn_danger,
    create_btn_secondary, create_btn_warning, create_btn_outline, create_btn_cancel
)

from tools.backup_db import (
    PROJECT_ROOT,
    run_full_backup,
    run_database_restore,
    list_backup_files,
    verify_backup_checksum,
    compute_sha256
)
from tools.windows_task_scheduler import (
    TASK_NAME,
    get_scheduler_status,
    register_scheduled_task,
    delete_scheduled_task,
    run_scheduled_task_now,
    build_schtasks_command
)
from tools.scheduled_backup_runner import (
    load_schedule_config,
    save_schedule_config
)


class OperationLoadingModal(tk.Toplevel):
    """
    Modal Dialog Animasi & Proteksi Multi-Klik:
    Mencegah window freeze / Not Responding di Windows selama operasi I/O database berat.
    - Mengunci interaksi mouse dan keyboard secara modal (grab_set)
    - Animasi smooth progressbar indeterminate
    - Dynamic text dots & ticker waktu elapsed berjalan
    - Blokir penutupan paksa via 'X' atau shortcut Esc saat proses berlangsung
    """
    def __init__(
        self,
        parent,
        title="Sedang Memproses Database...",
        header_title="PROSES DATABASE SEDANG BERJALAN",
        header_subtitle="Sistem sedang memproses data secara aman. Mohon tunggu...",
        default_headline="Sedang Memulihkan Database...",
        steps=None,
        warn_text=None,
        width=520,
        height=310
    ):
        super().__init__(parent)
        self._parent = parent
        self._steps = steps or [
            "Langkah 1/3: Menyiapkan backup pengaman (Safety Net)...",
            "Langkah 2/3: Menyiapkan struktur & menyinkronkan data...",
            "Langkah 3/3: Memvalidasi integritas relasi tabel...",
        ]
        self._default_headline = default_headline
        self._start_time = datetime.now()
        self._frame_idx = 0
        self._anim_timer = None
        self._is_closed = False

        scaled_w = scale_dpi(width)
        scaled_h = scale_dpi(height)

        self.title(title)
        self.geometry(f"{scaled_w}x{scaled_h}")
        self.resizable(False, False)
        self.configure(bg=BG_MODAL_CARD)

        self.transient(parent)

        # Pusatkan tepat di atas modal parent
        try:
            center_window(self, scaled_w, scaled_h, parent)
        except Exception:
            pass

        # Proteksi Interaksi: Cegah penutupan via tombol 'X' dan kunci grab modal
        self.protocol("WM_DELETE_WINDOW", lambda: None)
        self.bind("<Escape>", lambda e: "break")

        try:
            self.grab_set()
        except Exception:
            pass

        # 1. Header Frame
        header = tk.Frame(self, bg=BG_MODAL_HEADER, padx=scale_dpi(16), pady=scale_dpi(10))
        header.pack(fill="x", side="top")

        lbl_badge = tk.Label(
            header, text="", font=("Segoe UI Emoji", 14),
            bg=BG_SIDEBAR_HOVER, fg=TEXT_ON_DARK, padx=scale_dpi(8), pady=scale_dpi(4), relief="flat"
        )
        lbl_badge.pack(side="left", padx=(0, scale_dpi(12)))

        header_box = tk.Frame(header, bg=BG_MODAL_HEADER)
        header_box.pack(side="left", fill="both", expand=True)

        tk.Label(
            header_box, text=header_title, font=(FONT_NAME, 11, "bold"),
            fg=TEXT_ON_DARK, bg=BG_MODAL_HEADER, anchor="w"
        ).pack(anchor="w")

        tk.Label(
            header_box, text=header_subtitle, font=(FONT_NAME, 8),
            fg=TEXT_TEAL_LIGHT, bg=BG_MODAL_HEADER, anchor="w"
        ).pack(anchor="w", pady=(1, 0))

        # 2. Main Body Container
        body = tk.Frame(self, bg=BG_MODAL_CARD, padx=scale_dpi(20), pady=scale_dpi(14))
        body.pack(fill="both", expand=True)

        # Status & Animation Row
        status_box = tk.Frame(body, bg=BG_MODAL_CARD)
        status_box.pack(fill="x", pady=(scale_dpi(2), scale_dpi(6)))

        self.lbl_anim_icon = tk.Label(
            status_box, text="Segarkan", font=("Segoe UI Emoji", 18),
            fg=COLOR_BLUE, bg=BG_MODAL_CARD
        )
        self.lbl_anim_icon.pack(side="left", padx=(0, scale_dpi(10)))

        text_sub_box = tk.Frame(status_box, bg=BG_MODAL_CARD)
        text_sub_box.pack(side="left", fill="both", expand=True)

        self.lbl_headline = tk.Label(
            text_sub_box, text=default_headline, font=(FONT_NAME, 11, "bold"),
            fg=TEXT_PRIMARY, bg=BG_MODAL_CARD, anchor="w"
        )
        self.lbl_headline.pack(anchor="w")

        self.lbl_step_detail = tk.Label(
            text_sub_box, text=self._steps[0], font=(FONT_NAME, 9),
            fg=COLOR_BLUE, bg=BG_MODAL_CARD, anchor="w"
        )
        self.lbl_step_detail.pack(anchor="w", pady=(2, 0))

        # 3. Indeterminate Animated Progress Bar
        self.prog_bar = ttk.Progressbar(body, mode="indeterminate", length=scale_dpi(450))
        self.prog_bar.pack(fill="x", pady=(scale_dpi(8), scale_dpi(6)))
        try:
            self.prog_bar.start(10)
        except Exception:
            pass

        # Timer & Status Counter
        self.lbl_timer = tk.Label(
            body, text="Waktu berjalan: 00:00 detik (sedang bekerja...)",
            font=(FONT_NAME, 8, "italic"), fg=TEXT_MUTED, bg=BG_MODAL_CARD, anchor="w"
        )
        self.lbl_timer.pack(fill="x", pady=(0, scale_dpi(8)))

        # 4. Multi-Click Protection Warning Box
        warn_box = tk.Frame(
            body, bg=BG_WARNING, padx=scale_dpi(12), pady=scale_dpi(8),
            relief="solid", bd=1, highlightbackground=COLOR_YELLOW
        )
        warn_box.pack(fill="x", pady=(scale_dpi(2), 0))

        warning_message = warn_text or (
            "PROTEKSI SISTEM AKTIF:\n"
            "Semua klik dikunci sementara untuk mencegah Not Responding.\n"
            "Mohon tunggu dan JANGAN menutup aplikasi sampai proses selesai!"
        )
        tk.Label(
            warn_box, text=warning_message, font=FONT_MICRO,
            fg=TEXT_WARNING, bg=BG_WARNING, justify="left"
        ).pack(anchor="w")

        # Mulai siklus timer animasi
        self._tick_animation()

    def _tick_animation(self):
        if self._is_closed or not self.winfo_exists():
            return

        elapsed_sec = int((datetime.now() - self._start_time).total_seconds())
        mins = elapsed_sec // 60
        secs = elapsed_sec % 60
        time_str = f"{mins:02d}:{secs:02d}"

        icons = ["Segarkan", "", "", "", "Barang", "Simpan"]
        try:
            self.lbl_anim_icon.configure(text=icons[self._frame_idx % len(icons)])
        except Exception:
            pass

        dots = "." * ((self._frame_idx % 4) + 1)
        try:
            self.lbl_timer.configure(text=f"Waktu berjalan: {time_str} detik (sedang bekerja{dots})")
        except Exception:
            pass

        # Update step detail dynamically based on time
        if len(self._steps) >= 3:
            if elapsed_sec < 4:
                step_txt = self._steps[0]
            elif elapsed_sec < 10:
                step_txt = self._steps[1]
            else:
                step_txt = self._steps[2]
            try:
                self.lbl_step_detail.configure(text=f"{step_txt}")
            except Exception:
                pass

        self._frame_idx += 1
        try:
            self._anim_timer = self.after(250, self._tick_animation)
        except Exception:
            pass

    def stop_and_close(self):
        """Hentikan animasi dan tutup modal dengan pelepasan grab yang aman."""
        self._is_closed = True
        if self._anim_timer:
            try:
                self.after_cancel(self._anim_timer)
            except Exception:
                pass
            self._anim_timer = None

        try:
            self.prog_bar.stop()
        except Exception:
            pass

        try:
            self.grab_release()
        except Exception:
            pass

        try:
            self.destroy()
        except Exception:
            pass

        # Pulihkan fokus dan grab ke dialog induk
        if self._parent and self._parent.winfo_exists():
            try:
                self._parent.grab_set()
                self._parent.focus_set()
            except Exception:
                pass


class BackupRestoreDialog(StandardModal):
    """
    ⚡ MODAL TERPADU TOKOKU:
    Manajemen Backup Manual, Restore Aman (Safety Net + RBAC), dan Penjadwalan Otomatis OS.
    """
    def __init__(self, parent, main_app=None):
        self.main_app = main_app
        self.is_processing = False

        super().__init__(
            parent,
            title="Manajemen Backup & Restore Database",
            width=860,
            height=600,
            icon_symbol="",
            subtitle="Pencadangan, Pemulihan Aman Bergaransi, & Penjadwalan Otomatis Windows",
            resizable=True
        )

        # Proteksi penutupan dialog saat proses restore/backup sedang berlangsung
        self.protocol("WM_DELETE_WINDOW", self.close_modal)

        self._build_tabs()
        # Non-blocking deferred loading: dialog langsung terbuka instan tanpa jeda rendering
        self.after(30, self._load_initial_data)

    def _load_initial_data(self):
        """Memuat daftar riwayat backup dan status Task Scheduler secara aman tanpa menghambat pembukaan dialog."""
        if not self.winfo_exists():
            return
        self._load_history_list()
        self._load_scheduler_ui_status()

    def close_modal(self):
        """Mencegah penutupan modal saat proses backup/restore sedang berlangsung."""
        if getattr(self, "is_processing", False):
            messagebox.showwarning(
                "Proses Sedang Berjalan",
                "Operasi database (backup/restore) sedang berlangsung.\n"
                "Harap tunggu hingga proses selesai demi keamanan integritas data!",
                parent=self
            )
            return "break"
        super().close_modal()

    def _build_tabs(self):
        card = self.card_container

        # Notebook Container
        self.notebook = ttk.Notebook(card)
        self.notebook.pack(fill="both", expand=True, padx=SP_8, pady=SP_8)

        # Tab 1: Backup Manual
        self.tab_backup = tk.Frame(self.notebook, bg=BG_MODAL_CARD)
        self.notebook.add(self.tab_backup, text="Backup Database")

        # Tab 2: Restore Database (RBAC Protected)
        self.tab_restore = tk.Frame(self.notebook, bg=BG_MODAL_CARD)
        self.notebook.add(self.tab_restore, text="Restore Database (Dilindungi)")

        # Tab 3: Penjadwalan Otomatis OS
        self.tab_schedule = tk.Frame(self.notebook, bg=BG_MODAL_CARD)
        self.notebook.add(self.tab_schedule, text="Jadwal Otomatis (Task Scheduler)")

        self._build_backup_tab()
        self._build_restore_tab()
        self._build_schedule_tab()

    # =========================================================================
    # TAB 1: BACKUP DATABASE
    # =========================================================================
    def _build_backup_tab(self):
        tab = self.tab_backup

        # Form Controls Frame
        form_frame = tk.Frame(tab, bg=BG_MODAL_CARD, padx=SP_12, pady=SP_10)
        form_frame.pack(fill="x")

        # Row 1: Folder Tujuan
        tk.Label(
            form_frame, text="Folder Tujuan Backup:",
            font=FONT_LABEL, fg=TEXT_PRIMARY, bg=BG_MODAL_CARD
        ).grid(row=0, column=0, sticky="w", pady=(SP_0, SP_4))

        dest_box = tk.Frame(form_frame, bg=BG_MODAL_CARD)
        dest_box.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(SP_0, SP_10))

        default_dest = os.path.join(PROJECT_ROOT, "backups")
        self.ent_backup_dest = ctk.CTkEntry(
            dest_box,
            font=FONT_BODY,
            fg_color=BG_INPUT_FIELD,
            text_color=TEXT_PRIMARY,
            border_color=BORDER_DEFAULT,
            height=32
        )
        self.ent_backup_dest.pack(side="left", fill="x", expand=True, padx=(SP_0, SP_8))
        self.ent_backup_dest.insert(0, default_dest)
        attach_focus_lifecycle(self.ent_backup_dest)

        btn_browse = create_btn_secondary(
            dest_box, text="Browse...",
            command=self._browse_backup_dest, size="sm"
        )
        btn_browse.pack(side="left")

        # Row 2: Database Options
        opt_box = tk.Frame(form_frame, bg=BG_MODAL_CARD)
        opt_box.grid(row=2, column=0, columnspan=2, sticky="w", pady=(SP_0, SP_12))

        self.var_bk_mysql = tk.BooleanVar(value=True)
        self.var_bk_sqlite = tk.BooleanVar(value=True)
        self.var_bk_verify = tk.BooleanVar(value=True)

        cb_my = ttk.Checkbutton(opt_box, text="MySQL Server (pos_inventory_db)", variable=self.var_bk_mysql)
        cb_my.pack(side="left", padx=(SP_0, SP_16))

        cb_sq = ttk.Checkbutton(opt_box, text="SQLite Lokal Mirror (tokoku.db)", variable=self.var_bk_sqlite)
        cb_sq.pack(side="left", padx=(SP_0, SP_16))

        cb_vf = ttk.Checkbutton(opt_box, text="Uji Validasi Restore Terisolasi", variable=self.var_bk_verify)
        cb_vf.pack(side="left")

        # Row 3: Action Trigger & Progress
        act_box = tk.Frame(form_frame, bg=BG_MODAL_CARD)
        act_box.grid(row=3, column=0, columnspan=2, sticky="ew", pady=(SP_0, SP_8))

        self.btn_run_backup = create_btn_success(
            act_box, text="Jalankan Backup Sekarang",
            command=self._do_run_backup_manual, size="md"
        )
        self.btn_run_backup.pack(side="left")

        self.lbl_backup_status = tk.Label(
            act_box, text="Siap menjalankan pencadangan.",
            font=(FONT_NAME, 9, "italic"), fg=TEXT_MUTED, bg=BG_MODAL_CARD
        )
        self.lbl_backup_status.pack(side="left", padx=(SP_16, SP_0))

        # Divider
        ttk.Separator(tab, orient="horizontal").pack(fill="x", padx=SP_12, pady=SP_4)

        # History Header & Action Buttons
        hist_header = tk.Frame(tab, bg=BG_MODAL_CARD, padx=SP_12, pady=SP_6)
        hist_header.pack(fill="x")

        tk.Label(
            hist_header, text="Riwayat File Backup Terkini:",
            font=FONT_LABEL, fg=TEXT_PRIMARY, bg=BG_MODAL_CARD
        ).pack(side="left")

        btn_open_folder = create_btn_outline(
            hist_header, text="Buka Folder",
            command=self._open_backup_folder, size="sm"
        )
        btn_open_folder.pack(side="right", padx=(SP_6, SP_0))

        btn_refresh_hist = create_btn_secondary(
            hist_header, text="Refresh",
            command=self._load_history_list, size="sm"
        )
        btn_refresh_hist.pack(side="right")

        # Treeview History
        tree_frame = tk.Frame(tab, bg=BG_MODAL_CARD, padx=SP_12, pady=SP_4)
        tree_frame.pack(fill="both", expand=True)

        cols = ("filename", "db_type", "size", "created_at", "checksum")
        self.tree_history = ttk.Treeview(tree_frame, columns=cols, show="headings", height=8)
        self.tree_history.heading("filename", text="Nama File Backup")
        self.tree_history.heading("db_type", text="Tipe Database")
        self.tree_history.heading("size", text="Ukuran")
        self.tree_history.heading("created_at", text="Tanggal Dibuat")
        self.tree_history.heading("checksum", text="Status Checksum SHA-256")

        self.tree_history.column("filename", width=250, anchor="w")
        self.tree_history.column("db_type", width=90, anchor="center")
        self.tree_history.column("size", width=80, anchor="e")
        self.tree_history.column("created_at", width=140, anchor="center")
        self.tree_history.column("checksum", width=140, anchor="center")

        scroll_y = ttk.Scrollbar(tree_frame, orient="vertical", command=self.tree_history.yview)
        scroll_x = ttk.Scrollbar(tree_frame, orient="horizontal", command=self.tree_history.xview)
        self.tree_history.configure(yscrollcommand=scroll_y.set, xscrollcommand=scroll_x.set)

        scroll_x.pack(side="bottom", fill="x")
        self.tree_history.pack(side="left", fill="both", expand=True)
        scroll_y.pack(side="right", fill="y")
        setup_treeview_zebra_striping(self.tree_history)

    def _browse_backup_dest(self):
        d = filedialog.askdirectory(initialdir=self.ent_backup_dest.get(), parent=self)
        if d:
            self.ent_backup_dest.delete(0, "end")
            self.ent_backup_dest.insert(0, os.path.abspath(d))

    def _open_backup_folder(self):
        dest = self.ent_backup_dest.get()
        if os.path.exists(dest):
            os.startfile(dest)
        else:
            messagebox.showwarning("Folder Tidak Ada", f"Folder `{dest}` belum dibuat.", parent=self)

    def _load_history_list(self):
        dest = self.ent_backup_dest.get()
        for item in self.tree_history.get_children():
            self.tree_history.delete(item)

        files = list_backup_files(dest)
        for i, f in enumerate(files):
            tag = get_zebra_tag(i)
            chk_status = "VALID" if f["checksum_valid"] else ("TIDAK ADA" if not f["has_checksum"] else "KORUP")
            sz_str = f"{f['file_size_kb']:.1f} KB" if f['file_size_kb'] < 1024 else f"{(f['file_size_kb']/1024):.2f} MB"
            date_str = f.get("created_at") or f.get("created_at_str", "-")
            self.tree_history.insert(
                "", "end",
                values=(f["filename"], f["db_type"], sz_str, date_str, chk_status),
                tags=(tag,)
            )

    def _do_run_backup_manual(self):
        if self.is_processing:
            return

        dest = self.ent_backup_dest.get().strip()
        bk_my = self.var_bk_mysql.get()
        bk_sq = self.var_bk_sqlite.get()
        vf_my = self.var_bk_verify.get()

        if not bk_my and not bk_sq:
            messagebox.showwarning("Pilih Database", "Pilih minimal satu tipe database untuk di-backup!", parent=self)
            return

        self.is_processing = True
        self.btn_run_backup.configure(state="disabled", text="Sedang Mem-backup...")
        if hasattr(self, "btn_cancel") and self.btn_cancel.winfo_exists():
            try:
                self.btn_cancel.configure(state="disabled")
            except Exception:
                pass
        self.lbl_backup_status.config(text="Menjalankan eksekusi backup dan menghitung SHA-256...", fg=COLOR_BLUE)

        loading_modal = OperationLoadingModal(
            self,
            title="Memproses Backup Database...",
            header_title="PROSES BACKUP DATABASE SEDANG BERJALAN",
            header_subtitle="Sistem sedang mencadangkan database dan menghitung checksum SHA-256",
            default_headline="Sedang Mencadangkan Database...",
            steps=[
                "Langkah 1/3: Mengekstrak data & skema database...",
                "Langkah 2/3: Menghitung checksum SHA-256 & verifikasi...",
                "Langkah 3/3: Menerapkan kebijakan retensi backup...",
            ],
            warn_text=(
                "PROTEKSI SISTEM AKTIF:\n"
                "Semua klik dikunci sementara untuk mencegah Not Responding.\n"
                "Mohon tunggu dan JANGAN menutup aplikasi sampai proses backup selesai!"
            )
        )

        def _task():
            return run_full_backup(
                output_dir=dest,
                backup_mysql=bk_my,
                backup_sqlite=bk_sq,
                verify_mysql=vf_my
            )

        def _on_done(res):
            loading_modal.stop_and_close()
            self.is_processing = False
            self.btn_run_backup.configure(state="normal", text="Jalankan Backup Sekarang")
            if hasattr(self, "btn_cancel") and self.btn_cancel.winfo_exists():
                try:
                    self.btn_cancel.configure(state="normal")
                except Exception:
                    pass

            st = res.get("status") if isinstance(res, dict) else None
            if st == "SUCCESS":
                self.lbl_backup_status.config(text="Backup berhasil diselesaikan 100%!", fg=COLOR_GREEN)
                try:
                    from desktop.telegram_notifier import send_backup_notification
                    send_backup_notification(res)
                except Exception as ex:
                    print(f"[Telegram Notice] Gagal mengirim notifikasi backup manual: {ex}")
                messagebox.showinfo("Backup Sukses", "Pencadangan database berhasil diselesaikan secara utuh!", parent=self)
            else:
                self.lbl_backup_status.config(text=f"Status Backup: {st}", fg=COLOR_YELLOW)
                messagebox.showwarning("Status Backup", f"Hasil Backup: {st}\nDetail: {res}", parent=self)

            self._load_history_list()

        def _on_error(err):
            api_client.is_maintenance_busy = False
            loading_modal.stop_and_close()
            self.is_processing = False
            self.btn_run_backup.configure(state="normal", text="Jalankan Backup Sekarang")
            if hasattr(self, "btn_cancel") and self.btn_cancel.winfo_exists():
                try:
                    self.btn_cancel.configure(state="normal")
                except Exception:
                    pass
            self.lbl_backup_status.config(text=f"Gagal: {err}", fg=COLOR_RED)
            messagebox.showerror("Backup Gagal", f"Terjadi kesalahan saat mem-backup:\n{err}", parent=self)

        run_in_background(_task, on_done=_on_done, on_error=_on_error, root=self)

    # =========================================================================
    # TAB 2: RESTORE DATABASE (RBAC PROTECTED)
    # =========================================================================
    def _build_restore_tab(self):
        tab = self.tab_restore

        # Warning / Safety Card
        warn_card = tk.Frame(tab, bg=BG_WARNING, padx=SP_16, pady=SP_10, relief="solid", bd=1, highlightbackground=COLOR_YELLOW)
        warn_card.pack(fill="x", padx=SP_12, pady=(SP_10, SP_8))

        lbl_safety = tk.Label(
            warn_card, text="PERLINDUNGAN BERLAPIS & SAFETY NET RESTORE:",
            font=FONT_LABEL, fg=TEXT_WARNING, bg=BG_WARNING
        )
        lbl_safety.pack(anchor="w")
        auto_wrap_label(lbl_safety)

        lbl_restore = tk.Label(
            warn_card,
            text="• Operasi Restore menimpa database aktif dengan kondisi dari file backup yang dipilih.\n"
                 "• Zero-Data-Loss: Sistem secara otomatis membuat Safety Net Backup kondisi database saat ini sebelum menimpa data.\n"
                 "• Verifikasi Checksum SHA-256 wajib lolos untuk mencegah restore file yang rusak/korup.\n"
                 "• Operasi ini dilindungi hak akses khusus Administrator.",
            font=FONT_MICRO, fg=BG_DARK_AMBER, bg=BG_WARNING, justify="left"
        )
        lbl_restore.pack(anchor="w", pady=(SP_4, SP_0))
        auto_wrap_label(lbl_restore)

        # Form File Picker
        form_frame = tk.Frame(tab, bg=BG_MODAL_CARD, padx=SP_12, pady=SP_8)
        form_frame.pack(fill="x")

        tk.Label(
            form_frame, text="Pilih File Backup yang Ingin Direstore (.sql atau .db):",
            font=FONT_LABEL, fg=TEXT_PRIMARY, bg=BG_MODAL_CARD
        ).grid(row=0, column=0, sticky="w", pady=(SP_0, SP_4))

        picker_box = tk.Frame(form_frame, bg=BG_MODAL_CARD)
        picker_box.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(SP_0, SP_8))

        self.ent_restore_file = ctk.CTkEntry(
            picker_box,
            placeholder_text="Klik 'Pilih File Backup...' untuk memilih file .sql atau .db",
            font=FONT_BODY,
            fg_color=BG_INPUT_FIELD,
            text_color=TEXT_PRIMARY,
            border_color=BORDER_DEFAULT,
            height=32
        )
        self.ent_restore_file.pack(side="left", fill="x", expand=True, padx=(SP_0, SP_8))
        attach_focus_lifecycle(self.ent_restore_file)

        btn_browse_file = create_btn_primary(
            picker_box, text="Pilih File Backup...",
            command=self._browse_restore_file, size="sm"
        )
        btn_browse_file.pack(side="left")

        # Checkbox Clean Recreate (Zero Residual Tables)
        self.var_clean_restore = tk.BooleanVar(value=True)
        cb_clean = ttk.Checkbutton(
            form_frame,
            text="Pembersihan Total Residu (Clean Recreate DB target setelah Safety Net selesai)",
            variable=self.var_clean_restore
        )
        cb_clean.grid(row=2, column=0, columnspan=2, sticky="w", pady=(SP_0, SP_4))

        # Metadata Preview Box
        self.meta_card = tk.Frame(tab, bg=BG_INPUT_MUTED, padx=SP_16, pady=SP_10, relief="solid", bd=1, highlightbackground=BORDER_DEFAULT)
        self.meta_card.pack(fill="x", padx=SP_12, pady=(SP_0, SP_12))

        self.lbl_meta_type = tk.Label(self.meta_card, text="Tipe Database : -", font=FONT_CAPTION, fg=TEXT_PRIMARY, bg=BG_INPUT_MUTED)
        self.lbl_meta_type.pack(anchor="w")

        self.lbl_meta_size = tk.Label(self.meta_card, text="Ukuran File   : -", font=FONT_CAPTION, fg=TEXT_PRIMARY, bg=BG_INPUT_MUTED)
        self.lbl_meta_size.pack(anchor="w")

        self.lbl_meta_checksum = tk.Label(self.meta_card, text="Status SHA-256: -", font=FONT_LABEL, fg=TEXT_PRIMARY, bg=BG_INPUT_MUTED)
        self.lbl_meta_checksum.pack(anchor="w")

        self.lbl_meta_warning = tk.Label(
            self.meta_card, text="", font=(FONT_NAME, 8, "bold"),
            fg=COLOR_AMBER, bg=BG_INPUT_MUTED, wraplength=480, justify="left"
        )

        # Restore Action Bar
        act_frame = tk.Frame(tab, bg=BG_MODAL_CARD, padx=SP_12, pady=SP_4)
        act_frame.pack(fill="x")

        self.btn_run_restore = create_btn_danger(
            act_frame, text="Mulai Restore Database...",
            command=self._do_restore_with_rbac, size="md"
        )
        self.btn_run_restore.pack(side="left")

        self.lbl_restore_status = tk.Label(
            act_frame, text="Pilih file backup untuk memulai.",
            font=(FONT_NAME, 9, "italic"), fg=TEXT_MUTED, bg=BG_MODAL_CARD
        )
        self.lbl_restore_status.pack(side="left", padx=(SP_16, SP_0))

    def _browse_restore_file(self):
        if self.is_processing:
            return
        f = filedialog.askopenfilename(
            title="Pilih File Backup Database",
            filetypes=[("Database Backup", "*.sql;*.db"), ("MySQL Dump", "*.sql"), ("SQLite Database", "*.db"), ("Semua File", "*.*")],
            parent=self
        )
        if f:
            self.ent_restore_file.delete(0, "end")
            self.ent_restore_file.insert(0, os.path.abspath(f))
            self._inspect_restore_file(os.path.abspath(f))

    def _inspect_restore_file(self, fpath):
        if not os.path.exists(fpath):
            return

        is_sql = fpath.lower().endswith(".sql")
        is_db = fpath.lower().endswith(".db")
        db_type_str = "MySQL Server (.sql)" if is_sql else ("SQLite Lokal (.db)" if is_db else "Format Tidak Dikenal")

        sz = os.path.getsize(fpath) / 1024.0
        sz_str = f"{sz:.1f} KB" if sz < 1024 else f"{(sz/1024):.2f} MB"

        sha_path = fpath + ".sha256"
        if os.path.exists(sha_path):
            is_valid = verify_backup_checksum(fpath, sha_path)
            chk_str = "VALID & COCOK" if is_valid else "KORUP / CHECKSUM TIDAK COCOK"
            chk_color = COLOR_GREEN if is_valid else COLOR_RED
        else:
            chk_str = "Tidak Ada File .sha256 Sidecar (Harap Berhati-hati)"
            chk_color = COLOR_YELLOW

        self.lbl_meta_type.config(text=f"Tipe Database : {db_type_str}")
        self.lbl_meta_size.config(text=f"Ukuran File   : {sz_str}")
        self.lbl_meta_checksum.config(text=f"Status SHA-256: {chk_str}", fg=chk_color)

        # Size Disparity Guard: Deteksi file dump kecil yang berpotensi menimpa DB produksi
        if is_sql and sz < 2048:
            self.lbl_meta_warning.config(
                text="PERINGATAN UKURAN: File backup ini berukuran kecil (< 2 MB / Data Minimal/Seed).\n"
                     "Pastikan Anda tidak sedang menimpa data transaksi operasional produksi aktif secara tidak sengaja!"
            )
            self.lbl_meta_warning.pack(anchor="w", pady=(SP_6, SP_0))
        else:
            self.lbl_meta_warning.pack_forget()

    # =========================================================================
    # FASE E: RBAC SECURITY GATE FOR RESTORE
    # =========================================================================
    def _do_restore_with_rbac(self):
        if self.is_processing:
            return
        fpath = self.ent_restore_file.get().strip()
        if not fpath or not os.path.exists(fpath):
            messagebox.showerror("File Belum Dipilih", "Pilih file backup .sql atau .db yang valid terlebih dahulu!", parent=self)
            return

        # 1. Check User Role Permission (exact match, bukan substring)
        cur_user = getattr(self.main_app, "current_user", None) or {}
        role_name = (cur_user.get("role") or cur_user.get("role_name") or "").upper()

        if role_name != "ADMIN":
            messagebox.showerror(
                "Akses Ditolak",
                "Operasi Restore hanya dapat dilakukan oleh akun dengan hak akses Administrator!",
                parent=self
            )
            return

        # 2. Show Admin Password Re-Authentication Prompt
        self._prompt_admin_password_modal(fpath)

    def _prompt_admin_password_modal(self, fpath):
        if self.is_processing:
            return
        pwd_win = tk.Toplevel(self)
        pwd_win.title("Konfirmasi Otorisasi Admin")
        pwd_win.geometry("500x260")
        pwd_win.resizable(False, False)
        pwd_win.configure(bg=BG_MODAL_CARD)
        pwd_win.transient(self)
        pwd_win.grab_set()

        try:
            center_window(pwd_win, 500, 260)
        except Exception:
            pass

        tk.Label(
            pwd_win, text="OTORISASI OPERASI RESTORE",
            font=FONT_SUB_SECTION, fg=COLOR_RED, bg=BG_MODAL_CARD
        ).pack(pady=(SP_16, SP_4))

        tk.Label(
            pwd_win,
            text="Untuk mencegah kesalahan tidak disengaja, masukkan password akun Administrator Anda untuk melanjutkan proses restore:",
            font=FONT_CAPTION, fg=TEXT_PRIMARY, bg=BG_MODAL_CARD,
            justify="center", wraplength=460, padx=16
        ).pack(pady=(SP_0, SP_12))

        ent_pwd = ctk.CTkEntry(
            pwd_win, placeholder_text="Masukkan password Admin...",
            font=FONT_BODY, show="•",
            fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY,
            border_color=BORDER_DEFAULT, width=320, height=34
        )
        ent_pwd.pack(pady=(SP_0, SP_16))
        attach_focus_lifecycle(ent_pwd)

        btn_box = tk.Frame(pwd_win, bg=BG_MODAL_CARD)
        btn_box.pack(fill="x", padx=SP_32)

        def _do_verify():
            pwd = ent_pwd.get().strip()
            if not pwd:
                messagebox.showerror("Password Kosong", "Masukkan password Admin!", parent=pwd_win)
                return

            # Verifikasi re-autentikasi Admin melalui endpoint backend khusus
            # `POST /api/auth/verify-admin` (role guard Admin + cek bcrypt password).
            # Jangan pernah memperbolehkan fallback password hardcode / login ulang
            # username aktif karena itu memungkinkan akun non-Admin (mis. kasir)
            # mengotorisasi restore database produksi.
            try:
                auth_res = api_client.verify_admin(pwd)
            except ForbiddenError as e:
                messagebox.showerror(
                    "Akses Ditolak",
                    str(e) or "Operasi Restore hanya dapat dilakukan oleh akun Administrator!",
                    parent=pwd_win
                )
                return
            except Exception as e:
                messagebox.showerror("Verifikasi Gagal", f"Autentikasi gagal: {e}", parent=pwd_win)
                return

            if not auth_res or not auth_res.get("ok"):
                messagebox.showerror("Password Salah", "Password Administrator tidak cocok!", parent=pwd_win)
                return

            pwd_win.destroy()
            self._execute_restore_confirmed(fpath)

        btn_confirm = create_btn_danger(btn_box, text="Otorisasi & Restore", command=_do_verify, size="md")
        btn_confirm.pack(side="right", padx=(SP_8, SP_0))

        btn_cancel = create_btn_cancel(btn_box, text="Batal", command=pwd_win.destroy, size="md", variant="outline")
        btn_cancel.pack(side="right")

        ent_pwd.bind("<Return>", lambda e: _do_verify())
        pwd_win.after(80, lambda: ent_pwd.focus_set())

    def _execute_restore_confirmed(self, fpath):
        if self.is_processing:
            return

        fname = os.path.basename(fpath)
        sz = os.path.getsize(fpath) / 1024.0
        sz_str = f"{sz:.1f} KB" if sz < 1024 else f"{(sz/1024):.2f} MB"
        is_sql = fpath.lower().endswith(".sql")

        # Size Disparity Guard: Konfirmasi ekstra jika file backup kecil (< 2 MB)
        if is_sql and sz < 2048:
            disparity_warn = (
                f"PERINGATAN DISPARITAS UKURAN BACKUP \n\n"
                f"File Target: {fname}\n"
                f"Ukuran file tergolong sangat kecil: {sz_str} (< 2 MB).\n\n"
                f"File ini kemungkinan besar berisi data seed / minimal / pengujian.\n"
                f"Menimpa database aktif dengan file ini akan MENGGANTIKAN seluruh transaksi operasional yang ada saat ini.\n\n"
                f"Apakah Anda benar-benar yakin ingin melanjutkan?"
            )
            if not messagebox.askyesno("Peringatan Risiko Tinggi", disparity_warn, parent=self, icon="warning"):
                return

        confirm_msg = (
            f"KONFIRMASI FINAL RESTORE DATABASE \n\n"
            f"File Target: {fname}\n"
            f"Sistem akan membuat Safety Net otomatis, lalu menimpa database dengan file ini.\n\n"
            f"Apakah Anda benar-benar yakin ingin melanjutkan?"
        )
        if not messagebox.askyesno("Konfirmasi Mutlak", confirm_msg, parent=self, icon="warning"):
            return

        self.is_processing = True
        self.btn_run_restore.configure(state="disabled", text="Sedang Merestore...")
        if hasattr(self, "btn_cancel") and self.btn_cancel.winfo_exists():
            try:
                self.btn_cancel.configure(state="disabled")
            except Exception:
                pass
        self.lbl_restore_status.config(text="Menjalankan safety net & restore database...", fg=COLOR_BLUE)

        # Tampilkan Modal Loading & Proteksi Multi-Klik
        loading_modal = OperationLoadingModal(
            self,
            title="Memproses Restore Database...",
            header_title="RESTORE DATABASE SEDANG BERJALAN",
            header_subtitle="Sistem sedang mengamankan & memulihkan database secara menyeluruh",
            default_headline="Sedang Memulihkan Database...",
            steps=[
                "Langkah 1/3: Membuat Safety Net Backup otomatis...",
                "Langkah 2/3: Menyiapkan skema & menyinkronkan data...",
                "Langkah 3/3: Memulihkan tabel & memvalidasi integritas relasi...",
            ],
            warn_text=(
                "PROTEKSI SISTEM AKTIF:\n"
                "Semua klik dikunci sementara untuk mencegah Not Responding.\n"
                "Mohon tunggu dan JANGAN menutup aplikasi sampai proses pemulihan selesai!"
            )
        )

        clean_target = self.var_clean_restore.get() if hasattr(self, "var_clean_restore") else True

        api_client.is_maintenance_busy = True

        def _task():
            try:
                return run_database_restore(fpath, clean_target_db=clean_target)
            finally:
                api_client.is_maintenance_busy = False

        def _on_done(res):
            api_client.is_maintenance_busy = False
            loading_modal.stop_and_close()
            self.is_processing = False
            self.btn_run_restore.configure(state="normal", text="Mulai Restore Database...")
            if hasattr(self, "btn_cancel") and self.btn_cancel.winfo_exists():
                try:
                    self.btn_cancel.configure(state="normal")
                except Exception:
                    pass

            st = res.get("status") if isinstance(res, dict) else None
            tbl_cnt = res.get("restored_tables_count", "-") if isinstance(res, dict) else "-"
            prod_cnt = res.get("products_count", "-") if isinstance(res, dict) else "-"
            user_cnt = res.get("users_count", "-") if isinstance(res, dict) else "-"
            safety_f = res.get("safety_backup_file", "-") if isinstance(res, dict) else "-"
            db_type = res.get("db_type", "mysql") if isinstance(res, dict) else "mysql"

            cur_user = getattr(self.main_app, "current_user", None) or {}
            admin_name = cur_user.get("username") or cur_user.get("name") or "Administrator"

            # Kirim notifikasi Telegram hasil restore database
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
                    error_message=None if st == "SUCCESS" else str(res)
                )
            except Exception as ex:
                print(f"[Telegram Notice] Gagal mengirim notifikasi restore: {ex}")

            if st == "SUCCESS":
                self.lbl_restore_status.config(text="Restore database berhasil 100%!", fg=COLOR_GREEN)

                msg = (
                    "RESTORE DATABASE BERHASIL LENGKAP!\n\n"
                    f"• Tipe Database : {str(db_type).upper()}\n"
                    f"• Tabel Terbentuk: {tbl_cnt} tabel\n"
                    f"• Total Produk  : {prod_cnt} SKU\n"
                    f"• Total User    : {user_cnt} akun\n"
                    f"• Safety Net    : {safety_f}\n\n"
                    "Data operasional telah diperbarui sesuai file backup.\n"
                    "Notifikasi hasil restore telah dikirim ke Telegram penerima yang berhak.\n\n"
                    "REKOMENDASI KONSISTENSI:\n"
                    "Sistem perlu menyinkronkan database lokal (SQLite tokoku.db) dan memuat ulang sesi aplikasi agar data di layar dan sesi 100% konsisten.\n\n"
                    "Apakah Anda ingin menyinkronkan data lokal dan logout sekarang agar sesi langsung diperbarui?"
                )
                do_sync_and_logout = messagebox.askyesno("Restore Sukses - Sinkronisasi & Refresh", msg, parent=self)
                if do_sync_and_logout:
                    try:
                        api_client.trigger_offline_mirror()
                    except Exception as sync_ex:
                        print(f"[Sync Notice] Trigger offline mirror: {sync_ex}")
                    try:
                        self.destroy()
                    except Exception:
                        pass
                    if self.main_app and hasattr(self.main_app, "_do_logout"):
                        self.main_app._do_logout()
            else:
                self.lbl_restore_status.config(text=f"Status Restore: {st}", fg=COLOR_YELLOW)
                messagebox.showwarning("Status Restore", f"Hasil: {st}\nDetail: {res}", parent=self)

        def _on_error(err):
            loading_modal.stop_and_close()
            self.is_processing = False
            self.btn_run_restore.configure(state="normal", text="Mulai Restore Database...")
            if hasattr(self, "btn_cancel") and self.btn_cancel.winfo_exists():
                try:
                    self.btn_cancel.configure(state="normal")
                except Exception:
                    pass
            self.lbl_restore_status.config(text=f"Gagal: {err}", fg=COLOR_RED)

            # Kirim notifikasi Telegram kegagalan restore
            try:
                from desktop.telegram_notifier import send_restore_notification
                cur_user = getattr(self.main_app, "current_user", None) or {}
                admin_name = cur_user.get("username") or cur_user.get("name") or "Administrator"
                send_restore_notification(
                    status="FAILED",
                    target_file=fpath,
                    restored_by=admin_name,
                    error_message=str(err)
                )
            except Exception as ex:
                print(f"[Telegram Notice] Gagal mengirim notifikasi restore gagal: {ex}")

            messagebox.showerror("Restore Gagal", f"Terjadi kesalahan saat restore:\n{err}", parent=self)

        run_in_background(_task, on_done=_on_done, on_error=_on_error, root=self)

    # =========================================================================
    # TAB 3: PENJADWALAN OTOMATIS (TASK SCHEDULER)
    # =========================================================================
    def _build_schedule_tab(self):
        tab = self.tab_schedule
        cfg = load_schedule_config()

        form_frame = tk.Frame(tab, bg=BG_MODAL_CARD, padx=SP_12, pady=SP_10)
        form_frame.pack(fill="x")

        # Row 1: Enable Toggle
        self.var_sch_enabled = tk.BooleanVar(value=cfg.get("enabled", True))
        cb_en = ttk.Checkbutton(
            form_frame, text="Aktifkan Backup Otomatis Terjadwal (Windows Task Scheduler)",
            variable=self.var_sch_enabled, command=self._toggle_sch_controls
        )
        cb_en.grid(row=0, column=0, columnspan=2, sticky="w", pady=(SP_0, SP_8))

        # Row 2: Frequency & Time
        time_box = tk.Frame(form_frame, bg=BG_MODAL_CARD)
        time_box.grid(row=1, column=0, columnspan=2, sticky="w", pady=(SP_0, SP_8))

        tk.Label(time_box, text="Frekuensi:", font=FONT_CAPTION, fg=TEXT_PRIMARY, bg=BG_MODAL_CARD).pack(side="left", padx=(SP_0, SP_6))
        self.cb_frequency = ttk.Combobox(time_box, values=["DAILY", "WEEKLY"], width=10, state="readonly")
        self.cb_frequency.set(cfg.get("frequency", "DAILY"))
        self.cb_frequency.pack(side="left", padx=(SP_0, SP_16))

        tk.Label(time_box, text="Jam Eksekusi (24 Jam):", font=FONT_CAPTION, fg=TEXT_PRIMARY, bg=BG_MODAL_CARD).pack(side="left", padx=(SP_0, SP_6))
        time_values = [f"{h:02d}:00" for h in range(24)] + ["23:00", "23:30", "00:00", "01:00", "02:00", "03:00"]
        self.cb_time = ttk.Combobox(time_box, values=sorted(list(set(time_values))), width=8)
        self.cb_time.set(cfg.get("time", "23:00"))
        self.cb_time.pack(side="left")

        # Row 3: Target Directory
        tk.Label(form_frame, text="Folder Tujuan Otomatis:", font=FONT_CAPTION, fg=TEXT_PRIMARY, bg=BG_MODAL_CARD).grid(row=2, column=0, sticky="w", pady=(SP_4, SP_2))
        sch_dest_box = tk.Frame(form_frame, bg=BG_MODAL_CARD)
        sch_dest_box.grid(row=3, column=0, columnspan=2, sticky="ew", pady=(SP_0, SP_8))

        self.ent_sch_dest = ctk.CTkEntry(
            sch_dest_box, font=FONT_BODY,
            fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY,
            border_color=BORDER_DEFAULT, height=32
        )
        self.ent_sch_dest.pack(side="left", fill="x", expand=True, padx=(SP_0, SP_8))
        self.ent_sch_dest.insert(0, cfg.get("destination_dir", "backups"))
        attach_focus_lifecycle(self.ent_sch_dest)

        btn_browse_sch = create_btn_secondary(sch_dest_box, text="Browse...", command=self._browse_sch_dest, size="sm")
        btn_browse_sch.pack(side="left")

        # Row 4: Retention Options
        ret_box = tk.Frame(form_frame, bg=BG_MODAL_CARD)
        ret_box.grid(row=4, column=0, columnspan=2, sticky="w", pady=(SP_0, SP_8))

        self.var_sch_ret_enabled = tk.BooleanVar(value=cfg.get("retention_enabled", True))
        cb_ret = ttk.Checkbutton(ret_box, text="Pembersihan Otomatis File Lama (Retensi):", variable=self.var_sch_ret_enabled)
        cb_ret.pack(side="left", padx=(SP_0, SP_8))

        tk.Label(ret_box, text="Maksimal", font=FONT_CAPTION, fg=TEXT_PRIMARY, bg=BG_MODAL_CARD).pack(side="left", padx=(SP_0, SP_4))
        self.sp_max_files = ttk.Spinbox(ret_box, from_=1, to=100, width=5)
        self.sp_max_files.set(cfg.get("retention_max_files", 14))
        self.sp_max_files.pack(side="left", padx=(SP_0, SP_4))
        tk.Label(ret_box, text="File / DB, atau Usia Maks", font=FONT_CAPTION, fg=TEXT_PRIMARY, bg=BG_MODAL_CARD).pack(side="left", padx=(SP_0, SP_4))

        self.sp_max_days = ttk.Spinbox(ret_box, from_=1, to=365, width=5)
        self.sp_max_days.set(cfg.get("retention_days", 30))
        self.sp_max_days.pack(side="left", padx=(SP_0, SP_4))
        tk.Label(ret_box, text="Hari", font=FONT_CAPTION, fg=TEXT_PRIMARY, bg=BG_MODAL_CARD).pack(side="left")

        # Row 5: Telegram Notification
        self.var_sch_tg = tk.BooleanVar(value=cfg.get("telegram_notification", True))
        cb_tg = ttk.Checkbutton(form_frame, text="Kirim Notifikasi Laporan Hasil & Peringatan ke Telegram", variable=self.var_sch_tg)
        cb_tg.grid(row=5, column=0, columnspan=2, sticky="w", pady=(SP_0, SP_10))

        # Divider
        ttk.Separator(tab, orient="horizontal").pack(fill="x", padx=SP_12, pady=SP_4)

        # OS Task Scheduler Status Card
        os_card = tk.Frame(tab, bg=BG_INPUT_MUTED, padx=SP_16, pady=SP_10, relief="solid", bd=1, highlightbackground=BORDER_DEFAULT)
        os_card.pack(fill="x", padx=SP_12, pady=SP_6)

        tk.Label(os_card, text="Status Windows Task Scheduler:", font=FONT_LABEL, fg=TEXT_PRIMARY, bg=BG_INPUT_MUTED).pack(anchor="w")

        info_grid = tk.Frame(os_card, bg=BG_INPUT_MUTED)
        info_grid.pack(fill="x", pady=(SP_4, SP_0))

        self.lbl_sch_os_status = tk.Label(info_grid, text="Status Task   : Memeriksa...", font=FONT_CAPTION, fg=TEXT_PRIMARY, bg=BG_INPUT_MUTED)
        self.lbl_sch_os_status.grid(row=0, column=0, sticky="w", padx=(SP_0, SP_20))

        self.lbl_sch_os_user = tk.Label(info_grid, text="Run As User   : -", font=FONT_CAPTION, fg=TEXT_PRIMARY, bg=BG_INPUT_MUTED)
        self.lbl_sch_os_user.grid(row=0, column=1, sticky="w")

        self.lbl_sch_os_next = tk.Label(info_grid, text="Jadwal Berikut: -", font=FONT_CAPTION, fg=TEXT_PRIMARY, bg=BG_INPUT_MUTED)
        self.lbl_sch_os_next.grid(row=1, column=0, sticky="w", padx=(SP_0, SP_20), pady=(SP_2, SP_0))

        self.lbl_sch_os_last = tk.Label(info_grid, text="Hasil Terakhir: -", font=FONT_CAPTION, fg=TEXT_PRIMARY, bg=BG_INPUT_MUTED)
        self.lbl_sch_os_last.grid(row=1, column=1, sticky="w", pady=(SP_2, SP_0))

        # Action Buttons
        sch_act = tk.Frame(tab, bg=BG_MODAL_CARD, padx=SP_12, pady=SP_8)
        sch_act.pack(fill="x")

        btn_save_sch = create_btn_primary(
            sch_act, text="Simpan & Perbarui Jadwal OS",
            command=self._save_schedule_and_register_os, size="md"
        )
        btn_save_sch.pack(side="left")

        btn_trigger_now = create_btn_secondary(
            sch_act, text="Uji Trigger Sekarang",
            command=self._do_trigger_sch_now, size="md"
        )
        btn_trigger_now.pack(side="left", padx=(SP_8, SP_0))

        btn_refresh_sch = create_btn_outline(
            sch_act, text="Refresh Status OS",
            command=self._load_scheduler_ui_status, size="md"
        )
        btn_refresh_sch.pack(side="left", padx=(SP_8, SP_0))

    def _browse_sch_dest(self):
        d = filedialog.askdirectory(initialdir=self.ent_sch_dest.get(), parent=self)
        if d:
            self.ent_sch_dest.delete(0, "end")
            self.ent_sch_dest.insert(0, os.path.abspath(d))

    def _toggle_sch_controls(self):
        pass

    def _load_scheduler_ui_status(self):
        def _bg_worker():
            try:
                st = get_scheduler_status()
            except Exception as e:
                st = {"exists": False, "status": "ERROR", "message": str(e)}

            def _update():
                if not self.winfo_exists():
                    return
                if st.get("exists"):
                    status_txt = f"{st.get('status', 'Ready')}"
                    self.lbl_sch_os_status.config(text=f"Status Task   : {status_txt}", fg=COLOR_GREEN)
                    self.lbl_sch_os_user.config(text=f"Run As User   : {st.get('run_as_user', '-')} ({st.get('logon_mode', '-')})")
                    self.lbl_sch_os_next.config(text=f"Jadwal Berikut: {st.get('next_run_time', '-')}")
                    res_code = st.get('last_result', '-')
                    res_txt = f"{res_code} (Berhasil )" if str(res_code) == "0" else str(res_code)
                    self.lbl_sch_os_last.config(text=f"Hasil Terakhir: {res_txt}")
                else:
                    self.lbl_sch_os_status.config(text="Status Task : Belum Terdaftar", fg=COLOR_YELLOW)
                    self.lbl_sch_os_user.config(text="Run As User   : -")
                    self.lbl_sch_os_next.config(text="Jadwal Berikut: -")
                    self.lbl_sch_os_last.config(text="Hasil Terakhir: -")

            try:
                if self.winfo_exists():
                    self.after(0, _update)
            except Exception:
                pass

        import threading
        threading.Thread(target=_bg_worker, daemon=True).start()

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

        save_schedule_config(cfg)

        if cfg["enabled"]:
            import importlib
            import tools.windows_task_scheduler as wts
            importlib.reload(wts)
            res = wts.register_scheduled_task(
                frequency=cfg["frequency"],
                time_str=cfg["time"]
            )
            if res.get("status") == "SUCCESS":
                messagebox.showinfo("Jadwal Disimpan", "Konfigurasi jadwal berhasil disimpan dan didaftarkan ke Windows Task Scheduler!", parent=self)
            else:
                messagebox.showwarning("Peringatan Jadwal", f"Konfigurasi JSON tersimpan, namun registrasi OS:\n{res.get('error')}", parent=self)
        else:
            import importlib
            import tools.windows_task_scheduler as wts
            importlib.reload(wts)
            wts.delete_scheduled_task()
            messagebox.showinfo("Jadwal Dinonaktifkan", "Penjadwalan backup otomatis berhasil dinonaktifkan di Windows Task Scheduler.", parent=self)

        self._load_scheduler_ui_status()

    def _do_trigger_sch_now(self):
        res = run_scheduled_task_now()
        if res.get("status") == "SUCCESS":
            messagebox.showinfo("Task Dipicu", "Perintah eksekusi telah dikirim ke Windows Task Scheduler. Periksa log atau riwayat setelah beberapa detik.", parent=self)
        else:
            messagebox.showerror("Gagal Memicu", f"Gagal memicu task di Task Scheduler:\n{res.get('error')}", parent=self)
        self.after(3000, self._load_scheduler_ui_status)
