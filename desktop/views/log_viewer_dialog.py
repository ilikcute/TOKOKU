"""
Dialog viewer log aktivitas & troubleshooting TOKOKU POS.
Tanpa pita header, tanpa subjudul, tanpa bingkai berlapis, satu tombol primary.
"""

import os
import subprocess
import sys
import tkinter as tk
from tkinter import messagebox, ttk

from desktop.design_system import auto_wrap_label, create_text_input
from desktop.logger import (
    get_error_log_file,
    get_log_dir,
    get_logger,
    get_main_log_file,
    open_log_folder,
    read_recent_logs,
)
from desktop.spacing import SP_0, SP_4, SP_8, SP_12
from desktop.styles import (
    BG_INPUT_MUTED,
    BG_MODAL_CANVAS,
    BG_SURFACE_CARD,
    BORDER_DEFAULT,
    BORDER_ERROR_LIGHT,
    COLOR_AMBER_LIGHT,
    COLOR_DANGER,
    COLOR_PRIMARY,
    COLOR_ROSE,
    FONT_MONO_NAME,
    FONT_SIZE_BODY,
    FONT_SIZE_CAPTION,
    MODAL_MAX_HEIGHT_RATIO,
    TEXT_AMBER_LIGHT,
    TEXT_MUTED,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
    TEXT_SKY_ACCENT,
    _get_monitor_for_window,
    center_window,
    font_px,
    scale_dpi,
)
from desktop.views.button_helper import create_bordered_button, create_btn_primary
from desktop.views.modal_helper import StandardModal

logger = get_logger("tokoku.gui.log_viewer")


class LogViewerDialog(StandardModal):
    """Jendela modal pemeriksa log sistem TOKOKU POS."""

    def __init__(self, parent):
        try:
            _mx, _my, _sw, sh = _get_monitor_for_window(parent)
            tk_sh = int(parent.winfo_screenheight())
            if tk_sh > 0:
                sh = min(sh, tk_sh)
            max_h = max(440, min(640, int(sh * MODAL_MAX_HEIGHT_RATIO)))
        except Exception:
            max_h = 620

        super().__init__(
            parent,
            title="Log Aktivitas & Riwayat Error Sistem",
            width=900,
            height=max_h,
            resizable=True,
            scrollable=False,
        )
        self.log_mode = tk.StringVar(value="main")
        self._build_ui()
        self._load_log_content()
        self.after_idle(self._fit_height)

    def _fit_height(self):
        try:
            if not self.winfo_exists():
                return
            self.update_idletasks()
            _mx, _my, _sw, sh = _get_monitor_for_window(self)
            tk_sh = int(self.winfo_screenheight())
            if tk_sh > 0:
                sh = min(sh, tk_sh)
            max_h = max(scale_dpi(380), int(sh * MODAL_MAX_HEIGHT_RATIO))
            if self.winfo_height() > max_h:
                self.modal_height = max_h
                self.geometry(f"{self.modal_width}x{max_h}")
                center_window(self, self.modal_width, max_h, self.parent)
        except Exception:
            pass

    def _build_ui(self):
        body_font = font_px(FONT_SIZE_BODY)
        caption_font = font_px(FONT_SIZE_CAPTION)
        mono_font = font_px(FONT_SIZE_CAPTION, family=FONT_MONO_NAME)
        mono_bold_font = font_px(FONT_SIZE_CAPTION, "bold", family=FONT_MONO_NAME)

        st = ttk.Style(self)
        st.configure(
            "LogViewer.TRadiobutton",
            background=BG_MODAL_CANVAS,
            foreground=TEXT_PRIMARY,
            font=body_font,
        )
        st.map(
            "LogViewer.TRadiobutton",
            background=[("active", BG_MODAL_CANVAS)],
        )

        self.btn_cancel.configure(text="Tutup [Esc]")

        container = tk.Frame(self.card_container, bg=BG_MODAL_CANVAS)
        container.pack(fill="both", expand=True)

        # 1. Toolbar atas
        toolbar = tk.Frame(container, bg=BG_MODAL_CANVAS)
        toolbar.pack(fill="x", pady=(SP_0, SP_8))

        rb_main = ttk.Radiobutton(
            toolbar,
            text="Semua Aktivitas (tokoku.log)",
            variable=self.log_mode,
            value="main",
            style="LogViewer.TRadiobutton",
            command=self._load_log_content,
        )
        rb_main.pack(side="left", padx=(SP_0, SP_12))

        rb_error = ttk.Radiobutton(
            toolbar,
            text="Khusus Error (error.log)",
            variable=self.log_mode,
            value="error",
            style="LogViewer.TRadiobutton",
            command=self._load_log_content,
        )
        rb_error.pack(side="left")

        btn_open_folder = create_btn_primary(
            toolbar, text="Buka Folder Log", size="sm", command=self._on_open_folder_clicked
        )
        btn_open_folder.pack(side="right", padx=(SP_8, SP_0))

        editor_wrap, _btn_open_editor = create_bordered_button(
            toolbar, text="Buka di Notepad", variant="secondary", size="sm", command=self._on_open_in_notepad
        )
        editor_wrap.pack(side="right", padx=(SP_8, SP_0))

        refresh_wrap, _btn_refresh = create_bordered_button(
            toolbar, text="Segarkan", variant="secondary", size="sm", command=self._load_log_content
        )
        refresh_wrap.pack(side="right")

        # 2. Info lokasi file
        self.lbl_path_info = tk.Label(
            container, text="", font=caption_font, fg=TEXT_MUTED,
            bg=BG_MODAL_CANVAS, anchor="w", justify="left"
        )
        self.lbl_path_info.pack(fill="x", pady=(SP_0, SP_8))
        auto_wrap_label(self.lbl_path_info, margin=SP_4, min_width=200)

        # 3. Console viewer dengan scrollbar auto-hide
        text_frame = tk.Frame(
            container,
            bg=TEXT_PRIMARY,
            relief="flat",
            bd=0,
            highlightthickness=1,
            highlightbackground=BORDER_DEFAULT,
        )
        text_frame.pack(fill="both", expand=True)
        text_frame.rowconfigure(0, weight=1)
        text_frame.columnconfigure(0, weight=1)

        self.txt_log = tk.Text(
            text_frame,
            wrap="none",
            bg=TEXT_PRIMARY,
            fg=BG_INPUT_MUTED,
            insertbackground=BG_SURFACE_CARD,
            font=mono_font,
            padx=SP_12,
            pady=SP_8,
            state="disabled",
            relief="flat",
            bd=0,
        )
        scroll_y = ttk.Scrollbar(text_frame, orient="vertical", command=self.txt_log.yview)
        scroll_x = ttk.Scrollbar(text_frame, orient="horizontal", command=self.txt_log.xview)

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

        self.txt_log.configure(yscrollcommand=_sync_y, xscrollcommand=_sync_x)
        self.txt_log.grid(row=0, column=0, sticky="nsew")
        scroll_y.grid(row=0, column=1, sticky="ns")
        scroll_x.grid(row=1, column=0, sticky="ew")
        scroll_y.grid_remove()
        scroll_x.grid_remove()

        self.txt_log.tag_config("ERROR", foreground=BORDER_ERROR_LIGHT, font=mono_bold_font)
        self.txt_log.tag_config("CRITICAL", foreground=COLOR_DANGER, font=mono_bold_font)
        self.txt_log.tag_config("WARNING", foreground=COLOR_AMBER_LIGHT, font=mono_bold_font)
        self.txt_log.tag_config("INFO", foreground=TEXT_SKY_ACCENT)
        self.txt_log.tag_config("DEBUG", foreground=TEXT_MUTED)
        self.txt_log.tag_config("TRACEBACK", foreground=COLOR_ROSE)
        self.txt_log.tag_config("TIMESTAMP", foreground=TEXT_MUTED)

        # 4. Baris pencarian cepat di bawah
        footer = tk.Frame(container, bg=BG_MODAL_CANVAS)
        footer.pack(fill="x", pady=(SP_8, SP_0))

        tk.Label(
            footer, text="Cari Kata Kunci:", font=body_font,
            fg=TEXT_SECONDARY, bg=BG_MODAL_CANVAS
        ).pack(side="left", padx=(SP_0, SP_8))

        search_wrap, self.ent_search = create_text_input(
            footer, font=body_font, height=32, pad_x=SP_8
        )
        search_wrap.configure(width=scale_dpi(220))
        search_wrap.pack(side="left", padx=(SP_0, SP_8))
        self.ent_search.bind("<Return>", lambda _e: self._search_text())

        find_wrap, _btn_find = create_bordered_button(
            footer, text="Cari", variant="secondary", size="sm", command=self._search_text
        )
        find_wrap.pack(side="left")

        self.lbl_search_result = tk.Label(
            footer, text="", font=caption_font, fg=COLOR_PRIMARY, bg=BG_MODAL_CANVAS
        )
        self.lbl_search_result.pack(side="left", padx=SP_8)

    def _load_log_content(self):
        mode = self.log_mode.get()
        target_file = get_error_log_file() if mode == "error" else get_main_log_file()

        file_size_kb = 0
        if target_file.exists():
            try:
                file_size_kb = target_file.stat().st_size / 1024
            except Exception:
                pass

        self.lbl_path_info.config(
            text=f"Lokasi: {target_file.resolve()} | Ukuran: {file_size_kb:.1f} KB (300 baris terakhir)"
        )

        content = read_recent_logs(mode, max_lines=300)

        self.txt_log.config(state="normal")
        self.txt_log.delete("1.0", "end")

        for line in content.splitlines(keepends=True):
            line_start_idx = self.txt_log.index("end-1c")
            self.txt_log.insert("end", line)
            line_end_idx = self.txt_log.index("end-1c")

            if "[ERROR" in line:
                self.txt_log.tag_add("ERROR", line_start_idx, line_end_idx)
            elif "[CRITICAL" in line:
                self.txt_log.tag_add("CRITICAL", line_start_idx, line_end_idx)
            elif "[WARNING" in line:
                self.txt_log.tag_add("WARNING", line_start_idx, line_end_idx)
            elif "[INFO" in line:
                self.txt_log.tag_add("INFO", line_start_idx, line_end_idx)
            elif "[DEBUG" in line:
                self.txt_log.tag_add("DEBUG", line_start_idx, line_end_idx)
            elif line.strip().startswith("File ") or "Traceback" in line:
                self.txt_log.tag_add("TRACEBACK", line_start_idx, line_end_idx)

        self.txt_log.see("end")
        self.txt_log.config(state="disabled")

    def _search_text(self):
        query = self.ent_search.get().strip()
        if not query:
            self.lbl_search_result.config(text="")
            return

        self.txt_log.tag_remove("SEARCH_MATCH", "1.0", "end")
        self.txt_log.tag_config("SEARCH_MATCH", background=TEXT_AMBER_LIGHT, foreground=TEXT_PRIMARY)

        start_pos = "1.0"
        match_count = 0
        first_match = None

        while True:
            start_pos = self.txt_log.search(query, start_pos, stopindex="end", nocase=True)
            if not start_pos:
                break
            end_pos = f"{start_pos}+{len(query)}c"
            self.txt_log.tag_add("SEARCH_MATCH", start_pos, end_pos)
            if first_match is None:
                first_match = start_pos
            match_count += 1
            start_pos = end_pos

        if match_count > 0:
            self.lbl_search_result.config(text=f"Ditemukan {match_count} kemunculan.")
            if first_match:
                self.txt_log.see(first_match)
        else:
            self.lbl_search_result.config(text="Tidak ditemukan.")

    def _on_open_folder_clicked(self):
        success = open_log_folder()
        if not success:
            messagebox.showwarning(
                "Peringatan",
                f"Tidak dapat membuka file explorer. Anda dapat membuka folder secara manual di:\n{get_log_dir().resolve()}",
                parent=self,
            )

    def _on_open_in_notepad(self):
        mode = self.log_mode.get()
        target_file = get_error_log_file() if mode == "error" else get_main_log_file()
        if not target_file.exists():
            messagebox.showinfo("Informasi", f"File {target_file.name} belum terbentuk.", parent=self)
            return

        try:
            if sys.platform == "win32":
                os.startfile(str(target_file.resolve()))
            elif sys.platform == "darwin":
                subprocess.Popen(["open", str(target_file.resolve())])
            else:
                subprocess.Popen(["xdg-open", str(target_file.resolve())])
        except Exception as e:
            messagebox.showerror("Gagal Membuka File", f"Gagal membuka file di editor eksternal:\n{e}", parent=self)
