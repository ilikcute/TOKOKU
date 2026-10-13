import tkinter as tk
from tkinter import ttk

from desktop.styles import (
    BG_INPUT_MUTED,
    BG_MODAL_CARD,
    BG_MODAL_HEADER,
    BG_SIDEBAR_HOVER,
    BG_STATUS_BAR,
    BG_SURFACE_CARD,
    BORDER_DEFAULT,
    COLOR_BLUE,
    COLOR_BLUE_HOVER,
    COLOR_GREEN,
    COLOR_PRIMARY,
    BG_TEAL_TINT,
    BORDER_TEAL_ACCENT,
    COLOR_TEAL,
    FONT_BOLD,
    FONT_NAME,
    FONT_REGULAR,
    FONT_SMALL,
    FONT_SUBTITLE,
    FONT_TITLE,
    TEXT_MUTED,
    TEXT_ON_DARK,
    TEXT_PLACEHOLDER,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
)
from desktop.design_system import FONT_LABEL, FONT_MICRO, FONT_SECTION, auto_wrap_label
from desktop.spacing import SP_0, SP_10, SP_12, SP_16, SP_2, SP_4, SP_6, SP_8
from desktop.views.modal_helper import StandardModal
from desktop.config import client_config
from desktop.views.activation_dialog import check_license_status, DEVELOPER_PHONE


class AboutDialog(StandardModal):
    """
    Dialog Informasi Resmi Aplikasi TOKOKU POS & Retail Enterprise System.
    Menampilkan versi aplikasi, profil toko aktif, station terminal, status lisensi, dan arsitektur sistem.
    """
    def __init__(self, parent):
        super().__init__(
            parent,
            title="Tentang TOKOKU POS & Retail Enterprise",
            subtitle="Sistem Kasir Ritel Enterprise Multi-Station, Manajemen Inventori & Supply Chain Terpadu",
            width=650,
            height=620,
            icon_symbol="ℹ️",
            resizable=True
        )
        self._build_ui()

    def _build_ui(self):
        # Sesuaikan tombol cancel bawaan modal menjadi tombol Tutup
        self.btn_cancel.configure(text="✕ Tutup [Esc]")

        # Tambahkan aksi bantuan cepat di bilah bawah sebelah kiri
        btn_shortcuts = tk.Button(
            self.bottom_bar, text="⌨️ Tombol Pintas", font=FONT_LABEL,
            bg=BG_MODAL_HEADER, fg=TEXT_ON_DARK, activebackground=BG_SIDEBAR_HOVER, activeforeground=TEXT_ON_DARK,
            relief="flat", padx=SP_10, pady=SP_4, cursor="hand2", command=self._open_shortcuts_dialog
        )
        btn_shortcuts.pack(side="left", padx=(SP_0, SP_6))

        btn_view_logs = tk.Button(
            self.bottom_bar, text="📋 Lihat Log", font=FONT_LABEL,
            bg=BG_STATUS_BAR, fg=TEXT_SECONDARY, activebackground=BORDER_DEFAULT, activeforeground=TEXT_PRIMARY,
            relief="flat", padx=SP_10, pady=SP_4, cursor="hand2", command=self._open_log_viewer
        )
        btn_view_logs.pack(side="left", padx=(SP_0, SP_6))

        btn_folder_logs = tk.Button(
            self.bottom_bar, text="📂 Folder Log", font=FONT_LABEL,
            bg=COLOR_BLUE, fg=TEXT_ON_DARK, activebackground=COLOR_BLUE_HOVER, activeforeground=TEXT_ON_DARK,
            relief="flat", padx=SP_10, pady=SP_4, cursor="hand2", command=self._open_log_folder
        )
        btn_folder_logs.pack(side="left", padx=(SP_0, SP_6))

        # Kontainer Scrollable agar seluruh informasi muat dengan sempurna di layar mana pun
        container = tk.Frame(self.card_container, bg=BG_MODAL_CARD, padx=SP_16, pady=SP_12)
        container.pack(fill="both", expand=True)

        canvas = tk.Canvas(container, bg=BG_MODAL_CARD, highlightthickness=0)
        scrollbar = ttk.Scrollbar(container, orient="vertical", command=canvas.yview)
        scroll_frame = tk.Frame(canvas, bg=BG_MODAL_CARD)

        scroll_frame.bind(
            "<Configure>",
            lambda e: canvas.configure(scrollregion=canvas.bbox("all"))
        )
        canvas_window = canvas.create_window((0, 0), window=scroll_frame, anchor="nw")

        def _on_canvas_configure(event):
            canvas.itemconfig(canvas_window, width=event.width)

        canvas.bind("<Configure>", _on_canvas_configure)
        canvas.configure(yscrollcommand=scrollbar.set)

        canvas.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

        # Mousewheel scroll support
        def _on_mousewheel(event):
            try:
                if canvas.winfo_exists():
                    canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")
            except Exception:
                pass

        canvas.bind("<Enter>", lambda e: canvas.bind_all("<MouseWheel>", _on_mousewheel))
        canvas.bind("<Leave>", lambda e: canvas.unbind_all("<MouseWheel>"))
        scroll_frame.bind("<Enter>", lambda e: canvas.bind_all("<MouseWheel>", _on_mousewheel))
        scroll_frame.bind("<Leave>", lambda e: canvas.unbind_all("<MouseWheel>"))
        self.bind("<Destroy>", self._on_destroy_cleanup)

        # 1. HERO BRAND BANNER
        hero = tk.Frame(scroll_frame, bg=BG_TEAL_TINT, padx=SP_16, pady=SP_12, highlightbackground=BORDER_TEAL_ACCENT, highlightthickness=1)
        hero.pack(fill="x", pady=(SP_0, SP_10))

        lbl_app = tk.Label(
            hero, text="🏪 TOKOKU POS & RETAIL SYSTEM", font=FONT_SECTION,
            fg=COLOR_PRIMARY, bg=BG_TEAL_TINT
        )
        lbl_app.pack(anchor="w")

        lbl_ver = tk.Label(
            hero, text="Enterprise Edition • Versi 2.1.0 (Build 2026.09-LTS)", font=FONT_LABEL,
            fg=COLOR_TEAL, bg=BG_TEAL_TINT
        )
        lbl_ver.pack(anchor="w", pady=(SP_2, SP_0))

        # 2. STATUS LISENSI & STATION AKTIF
        lic = check_license_status()
        station_id = client_config.get("station_id", "POS-01")
        store_id = client_config.get("store_id", 1)
        store_name = client_config.get("store_name", "ES SOFT")
        server_url = client_config.get("server_url", "http://localhost:8000")
        printer_name = client_config.get("printer_name", "Default Windows Printer")

        info_box = tk.Frame(scroll_frame, bg=BG_SURFACE_CARD, padx=SP_12, pady=SP_10, highlightbackground=BG_STATUS_BAR, highlightthickness=1)
        info_box.pack(fill="x", pady=(SP_0, SP_10))
        info_box.columnconfigure(0, weight=0, minsize=140)
        info_box.columnconfigure(1, weight=1)

        rows = [
            ("Station Kasir", f"🖥️ {station_id} (Terminal Kasir Aktif)"),
            ("Cabang / Toko", f"🏢 {store_name} (ID Toko: {store_id})"),
            ("Server Backend API", f"🌐 {server_url}"),
            ("Printer Struk Kasir", f"🖨️ {printer_name}"),
            ("Status Lisensi", f"🔐 {lic.get('status', 'AKTIF')} ({lic.get('licensed_to', 'Retail Store')})"),
            ("Basis Data (Database)", "💾 MySQL Server Enterprise + SQLite Mirror (Offline-First)"),
            ("Arsitektur Engine", "⚡ Python 3.13 + FastAPI Asynchronous Engine"),
            ("Log Sistem & Trouble", "📝 logs/tokoku.log & logs/error.log (Rotasi Otomatis)"),
        ]

        for i, (k, v) in enumerate(rows):
            tk.Label(
                info_box, text=k, font=(FONT_NAME, 8, "bold"),
                fg=TEXT_PLACEHOLDER, bg=BG_SURFACE_CARD, anchor="w"
            ).grid(row=i, column=0, sticky="w", pady=SP_2)

            tk.Label(
                info_box, text=v, font=(FONT_NAME, 8, "bold" if "Lisensi" in k else "normal"),
                fg=COLOR_PRIMARY if "Lisensi" in k else TEXT_SECONDARY, bg=BG_SURFACE_CARD, anchor="w"
            ).grid(row=i, column=1, sticky="w", pady=SP_2, padx=(SP_8, SP_0))

        # 3. FITUR UTAMA SISTEM
        fitur_box = tk.Frame(scroll_frame, bg=BG_INPUT_MUTED, padx=SP_12, pady=SP_10, highlightbackground=BG_STATUS_BAR, highlightthickness=1)
        fitur_box.pack(fill="x", pady=(SP_0, SP_10))

        tk.Label(
            fitur_box, text="✨ MODUL TERINTEGRASI APLIKASI:", font=FONT_LABEL,
            fg=COLOR_PRIMARY, bg=BG_INPUT_MUTED
        ).pack(anchor="w", pady=(SP_0, SP_4))

        moduls = [
            "• Terminal Kasir POS: Multi-Metode Bayar (Tunai, Debit EDC, QRIS, Transfer, Tempo/AR) & Retur Konsumen",
            "• Cetak Label Rak Price Tag: Thermal Roll 58/80 mm, TSPL Barcode Label, & Lembaran Stiker A4",
            "• Manajemen Stok & Inventori: Stok Realtime, Price Tag Otomatis, & Stock Opname Fisik (KKSO)",
            "• Siklus Pengadaan Terpadu: Permintaan (PR), Pesanan (PO), Penerimaan (BPB), Retur Supplier",
            "• Pembukuan & Arus Kas: Buku Utang Usaha (AP), Piutang Dagang (AR), & Kas Masuk/Keluar Laci (Non-POS)",
            "• Audit Periode & Penutupan: Tutup Shift (X-Report), Tutup Hari (Z-Report), & Tutup Bulan (EOM)",
            "• Notifikasi & Ketahanan: Realtime Bot Telegram & Auto-Sync Offline-First Resilience",
        ]
        for m in moduls:
            lbl = tk.Label(
                fitur_box, text=m, font=FONT_MICRO,
                fg=TEXT_MUTED, bg=BG_INPUT_MUTED, anchor="w"
            )
            lbl.pack(anchor="w", pady=SP_2)
            auto_wrap_label(lbl)

        # 4. DEVELOPER & SUPPORT INFO
        dev_box = tk.Frame(scroll_frame, bg=BG_SURFACE_CARD, padx=SP_12, pady=SP_8, highlightbackground=BG_STATUS_BAR, highlightthickness=1)
        dev_box.pack(fill="x", pady=(SP_0, SP_4))

        tk.Label(
            dev_box, text="Dikembangkan oleh: EMS SOFT (Semarang - Indonesia)",
            font=(FONT_NAME, 8, "bold"), fg=TEXT_MUTED, bg=BG_SURFACE_CARD
        ).pack(anchor="w")

        tk.Label(
            dev_box, text=f"Layanan Bantuan & Dukungan Teknis: 📞 {DEVELOPER_PHONE}",
            font=FONT_MICRO, fg=TEXT_PLACEHOLDER, bg=BG_SURFACE_CARD
        ).pack(anchor="w", pady=(SP_2, SP_0))

    def _on_destroy_cleanup(self, event=None):
        if event is None or event.widget == self:
            try:
                self.unbind_all("<MouseWheel>")
            except Exception:
                pass

    def destroy(self):
        self._on_destroy_cleanup()
        super().destroy()

    def _open_shortcuts_dialog(self):
        from desktop.views.shortcuts_dialog import ShortcutsDialog
        ShortcutsDialog(self)

    def _open_log_viewer(self):
        from desktop.views.log_viewer_dialog import LogViewerDialog
        LogViewerDialog(self)

    def _open_log_folder(self):
        from desktop.logger import open_log_folder
        open_log_folder()
