"""
DIALOG VIEWER LOG AKTIVITAS & TROUBLESHOOTING TOKOKU POS
Menampilkan isi file log sistem (tokoku.log dan error.log) secara realtime
dengan syntax highlighting untuk ERROR, WARNING, dan INFO, serta tombol
cepat untuk membuka folder log atau membuka file log di aplikasi default OS.
"""

import sys
import os
import subprocess
import tkinter as tk
from tkinter import ttk, messagebox

from desktop.styles import (
    BG_INPUT_MUTED,
    BG_MODAL_CANVAS,
    BG_MODAL_CARD,
    BG_STATUS_BAR,
    BG_SURFACE_CARD,
    BORDER_DEFAULT,
    BORDER_ERROR_LIGHT,
    COLOR_AMBER_LIGHT,
    COLOR_BLUE,
    COLOR_DANGER,
    COLOR_GREEN,
    COLOR_PRIMARY,
    COLOR_RED,
    COLOR_RED_HOVER,
    COLOR_ROSE,
    FONT_BOLD,
    FONT_NAME,
    FONT_REGULAR,
    FONT_SMALL,
    TEXT_AMBER_LIGHT,
    TEXT_MUTED,
    TEXT_ON_DARK,
    TEXT_PLACEHOLDER,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
    TEXT_SKY_ACCENT,
)
from desktop.design_system import FONT_CAPTION, FONT_LABEL, FONT_MICRO
from desktop.spacing import SP_0, SP_10, SP_12, SP_16, SP_2, SP_4, SP_6, SP_8
from desktop.views.modal_helper import StandardModal
from desktop.logger import (
    get_logger,
    get_log_dir,
    get_main_log_file,
    get_error_log_file,
    open_log_folder,
    read_recent_logs
)

logger = get_logger("tokoku.gui.log_viewer")


class LogViewerDialog(StandardModal):
    """
    Jendela modal pemeriksa log sistem TOKOKU POS.
    Memungkinkan user dan tim teknis melacak error, timeout, dan alur kerja sistem.
    """
    def __init__(self, parent):
        super().__init__(
            parent,
            title="Log Aktivitas & Riwayat Error Sistem",
            subtitle="Pemeriksaan rekaman operasional, komunikasi API, proses background, dan stack trace error.",
            width=880,
            height=620,
            icon_symbol="📋",
            resizable=True
        )
        self.log_mode = tk.StringVar(value="main")  # 'main' atau 'error'
        self._build_ui()
        self._load_log_content()

    def _build_ui(self):
        container = tk.Frame(self.card_container, bg=BG_MODAL_CARD, padx=SP_16, pady=SP_12)
        container.pack(fill="both", expand=True)

        # 1. TOOLBAR ATAS: Switch Mode, Filter, & Action Buttons
        toolbar = tk.Frame(container, bg=BG_MODAL_CARD)
        toolbar.pack(fill="x", pady=(SP_0, SP_10))

        # Mode Selection (Radio buttons styled cleanly)
        mode_frame = tk.Frame(toolbar, bg=BG_MODAL_CANVAS, padx=SP_6, pady=SP_4, highlightbackground=BORDER_DEFAULT, highlightthickness=1)
        mode_frame.pack(side="left")

        rb_main = tk.Radiobutton(
            mode_frame, text="📄 Semua Aktivitas (tokoku.log)", variable=self.log_mode,
            value="main", command=self._load_log_content, bg=BG_MODAL_CANVAS, activebackground=BG_MODAL_CANVAS,
            font=FONT_LABEL, fg=TEXT_PRIMARY, selectcolor=BG_SURFACE_CARD
        )
        rb_main.pack(side="left", padx=(SP_0, SP_8))

        rb_error = tk.Radiobutton(
            mode_frame, text="⚠️ Khusus Error & Trouble (error.log)", variable=self.log_mode,
            value="error", command=self._load_log_content, bg=BG_MODAL_CANVAS, activebackground=BG_MODAL_CANVAS,
            font=FONT_LABEL, fg=COLOR_RED_HOVER, selectcolor=BG_SURFACE_CARD
        )
        rb_error.pack(side="left")

        # Action Buttons on Right
        btn_box = tk.Frame(toolbar, bg=BG_MODAL_CARD)
        btn_box.pack(side="right")

        btn_refresh = tk.Button(
            btn_box, text="🔄 Segarkan", font=(FONT_NAME, 8, "bold"),
            bg=BG_STATUS_BAR, fg=TEXT_SECONDARY, relief="flat", padx=SP_10, pady=SP_4,
            cursor="hand2", command=self._load_log_content
        )
        btn_refresh.pack(side="left", padx=SP_4)

        btn_open_folder = tk.Button(
            btn_box, text="📂 Buka Folder Log", font=(FONT_NAME, 8, "bold"),
            bg=COLOR_BLUE, fg=TEXT_ON_DARK, relief="flat", padx=SP_10, pady=SP_4,
            cursor="hand2", command=self._on_open_folder_clicked
        )
        btn_open_folder.pack(side="left", padx=SP_4)

        btn_open_editor = tk.Button(
            btn_box, text="📝 Buka di Notepad", font=(FONT_NAME, 8, "bold"),
            bg=TEXT_MUTED, fg=TEXT_ON_DARK, relief="flat", padx=SP_10, pady=SP_4,
            cursor="hand2", command=self._on_open_in_notepad
        )
        btn_open_editor.pack(side="left", padx=SP_4)

        # 2. STATUS & PATH INFO BANNER
        self.lbl_path_info = tk.Label(
            container, text="", font=FONT_MICRO,
            fg=TEXT_PLACEHOLDER, bg=BG_MODAL_CARD, anchor="w"
        )
        self.lbl_path_info.pack(fill="x", pady=(SP_0, SP_6))

        # 3. CONSOLE VIEWER DENGAN MONOSPACE & SCROLLBAR
        text_frame = tk.Frame(container, bg=TEXT_PRIMARY, highlightbackground=TEXT_MUTED, highlightthickness=1)
        text_frame.pack(fill="both", expand=True)

        scrollbar_y = ttk.Scrollbar(text_frame, orient="vertical")
        scrollbar_y.pack(side="right", fill="y")

        scrollbar_x = ttk.Scrollbar(text_frame, orient="horizontal")
        scrollbar_x.pack(side="bottom", fill="x")

        self.txt_log = tk.Text(
            text_frame,
            wrap="none",
            bg=TEXT_PRIMARY,
            fg=BG_INPUT_MUTED,
            insertbackground=BG_SURFACE_CARD,
            font=("Consolas", 9),
            padx=SP_10,
            pady=SP_8,
            xscrollcommand=scrollbar_x.set,
            yscrollcommand=scrollbar_y.set,
            state="disabled",
            relief="flat"
        )
        self.txt_log.pack(fill="both", expand=True)

        scrollbar_y.config(command=self.txt_log.yview)
        scrollbar_x.config(command=self.txt_log.xview)

        # Konfigurasi Pewarnaan Syntax Log
        self.txt_log.tag_config("ERROR", foreground=BORDER_ERROR_LIGHT, font=("Consolas", 9, "bold"))
        self.txt_log.tag_config("CRITICAL", foreground=COLOR_DANGER, font=("Consolas", 9, "bold"))
        self.txt_log.tag_config("WARNING", foreground=COLOR_AMBER_LIGHT, font=("Consolas", 9, "bold"))
        self.txt_log.tag_config("INFO", foreground=TEXT_SKY_ACCENT)
        self.txt_log.tag_config("DEBUG", foreground=TEXT_PLACEHOLDER)
        self.txt_log.tag_config("TRACEBACK", foreground=COLOR_ROSE)
        self.txt_log.tag_config("TIMESTAMP", foreground=TEXT_PLACEHOLDER)

        # 4. FOOTER DENGAN PENCARIAN TEKS CEPAT
        footer = tk.Frame(container, bg=BG_MODAL_CARD)
        footer.pack(fill="x", pady=(SP_8, SP_0))

        tk.Label(
            footer, text="🔍 Cari Kata Kunci:", font=(FONT_NAME, 8, "bold"),
            fg=TEXT_MUTED, bg=BG_MODAL_CARD
        ).pack(side="left", padx=(SP_0, SP_4))

        self.ent_search = ttk.Entry(footer, width=28, font=FONT_CAPTION)
        self.ent_search.pack(side="left", padx=(SP_0, SP_6))
        self.ent_search.bind("<Return>", lambda e: self._search_text())

        btn_find = tk.Button(
            footer, text="Cari", font=FONT_MICRO,
            bg=BG_STATUS_BAR, fg=TEXT_SECONDARY, relief="flat", padx=SP_8, pady=SP_2,
            cursor="hand2", command=self._search_text
        )
        btn_find.pack(side="left")

        self.lbl_search_result = tk.Label(
            footer, text="", font=FONT_MICRO,
            fg=COLOR_PRIMARY, bg=BG_MODAL_CARD
        )
        self.lbl_search_result.pack(side="left", padx=SP_8)

        btn_close = tk.Button(
            footer, text="Tutup Dialog", font=(FONT_NAME, 8, "bold"),
            bg=BORDER_DEFAULT, fg=TEXT_SECONDARY, relief="flat", padx=SP_16, pady=SP_4,
            cursor="hand2", command=self.destroy
        )
        btn_close.pack(side="right")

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
            text=f"Lokasi File: {target_file.resolve()}  •  Ukuran: {file_size_kb:.1f} KB (Menampilkan 300 baris terakhir)"
        )

        content = read_recent_logs(mode, max_lines=300)

        self.txt_log.config(state="normal")
        self.txt_log.delete("1.0", "end")

        for line in content.splitlines(keepends=True):
            line_start_idx = self.txt_log.index("end-1c")
            self.txt_log.insert("end", line)
            line_end_idx = self.txt_log.index("end-1c")

            # Syntax Highlighting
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

        # Auto scroll ke bawah (kejadian terbaru)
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
                parent=self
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
