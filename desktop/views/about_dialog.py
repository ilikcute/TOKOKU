import tkinter as tk
from tkinter import ttk

from desktop.styles import (
    BG_INPUT_MUTED,
    BG_MODAL_CARD,
    BG_STATUS_BAR,
    BG_SURFACE_CARD,
    BG_TEAL_TINT,
    BORDER_TEAL_ACCENT,
    COLOR_PRIMARY,
    COLOR_TEAL,
    FONT_NAME,
    TEXT_MUTED,
    TEXT_PLACEHOLDER,
    TEXT_SECONDARY,
)
from desktop.design_system import FONT_LABEL, FONT_MICRO, FONT_SECTION, auto_wrap_label
from desktop.spacing import SP_0, SP_2, SP_4, SP_6, SP_8, SP_10, SP_12, SP_16
from desktop.views.modal_helper import StandardModal
from desktop.views.button_helper import create_btn_dark, create_btn_secondary, create_btn_primary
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
            icon_symbol="",
            resizable=True
        )
        self._build_ui()

    def _build_ui(self):
        self.btn_cancel.configure(text="Tutup [Esc]")

        # Tombol aksi cepat di bilah bawah
        for btn_cls, txt, cmd in (
            (create_btn_dark, "Tombol Pintas", self._open_shortcuts_dialog),
            (create_btn_secondary, "Lihat Log", self._open_log_viewer),
            (create_btn_primary, "Folder Log", self._open_log_folder),
        ):
            btn_cls(self.bottom_bar, text=txt, size="sm", command=cmd).pack(side="left", padx=(SP_0, SP_6))

        # Kontainer Scrollable
        container = tk.Frame(self.card_container, bg=BG_MODAL_CARD, padx=SP_16, pady=SP_12)
        container.pack(fill="both", expand=True)

        canvas = tk.Canvas(container, bg=BG_MODAL_CARD, highlightthickness=0)
        scrollbar = ttk.Scrollbar(container, orient="vertical", command=canvas.yview)
        scroll_frame = tk.Frame(canvas, bg=BG_MODAL_CARD)

        scroll_frame.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas_window = canvas.create_window((0, 0), window=scroll_frame, anchor="nw")
        canvas.bind("<Configure>", lambda e: canvas.itemconfig(canvas_window, width=e.width))
        canvas.configure(yscrollcommand=scrollbar.set)
        canvas.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

        # Mousewheel scroll support
        def _on_wheel(e):
            if canvas.winfo_exists():
                try:
                    canvas.yview_scroll(int(-1 * (e.delta / 120)), "units")
                except Exception:
                    pass

        for w in (canvas, scroll_frame):
            w.bind("<Enter>", lambda e: canvas.bind_all("<MouseWheel>", _on_wheel))
            w.bind("<Leave>", lambda e: canvas.unbind_all("<MouseWheel>"))
        self.bind("<Destroy>", self._on_destroy_cleanup)

        # 1. HERO BRAND BANNER
        hero = tk.Frame(scroll_frame, bg=BG_TEAL_TINT, padx=SP_16, pady=SP_12, highlightbackground=BORDER_TEAL_ACCENT, highlightthickness=1)
        hero.pack(fill="x", pady=(SP_0, SP_10))
        tk.Label(hero, text="TOKOKU POS & RETAIL SYSTEM", font=FONT_SECTION, fg=COLOR_PRIMARY, bg=BG_TEAL_TINT).pack(anchor="w")
        tk.Label(hero, text="Enterprise Edition • Versi 2.1.0 (Build 2026.09-LTS)", font=FONT_LABEL, fg=COLOR_TEAL, bg=BG_TEAL_TINT).pack(anchor="w", pady=(SP_2, SP_0))

        # 2. STATUS LISENSI & STATION AKTIF
        lic = check_license_status()
        info_box = tk.Frame(scroll_frame, bg=BG_SURFACE_CARD, padx=SP_12, pady=SP_10, highlightbackground=BG_STATUS_BAR, highlightthickness=1)
        info_box.pack(fill="x", pady=(SP_0, SP_10))
        info_box.columnconfigure(0, weight=0, minsize=140)
        info_box.columnconfigure(1, weight=1)

        rows = [
            ("Station Kasir", f"{client_config.get('station_id') or client_config.get('register_no') or 'POS-01'} (Terminal Kasir Aktif)"),
            ("Cabang / Toko", f"{client_config.get('store_name', 'ES SOFT')} (ID Toko: {client_config.get('store_id', 1)})"),
            ("Server Backend API", client_config.get("server_url", "http://localhost:8000")),
            ("Printer Struk Kasir", client_config.get("printer_name", "Default Windows Printer")),
            ("Status Lisensi", f"{lic.get('status', 'AKTIF')} ({lic.get('licensed_to', 'Retail Store')})"),
            ("Basis Data (Database)", "MySQL Server Enterprise + SQLite Mirror (Offline-First)"),
            ("Arsitektur Engine", "Python 3.13 + FastAPI Asynchronous Engine"),
            ("Log Sistem & Trouble", "logs/tokoku.log & logs/error.log (Rotasi Otomatis)"),
        ]

        for i, (k, v) in enumerate(rows):
            is_lic = "Lisensi" in k
            tk.Label(info_box, text=k, font=(FONT_NAME, 8, "bold"), fg=TEXT_PLACEHOLDER, bg=BG_SURFACE_CARD, anchor="w").grid(row=i, column=0, sticky="w", pady=SP_2)
            tk.Label(info_box, text=v, font=(FONT_NAME, 8, "bold" if is_lic else "normal"), fg=COLOR_PRIMARY if is_lic else TEXT_SECONDARY, bg=BG_SURFACE_CARD, anchor="w").grid(row=i, column=1, sticky="w", pady=SP_2, padx=(SP_8, SP_0))

        # 3. FITUR UTAMA SISTEM
        fitur_box = tk.Frame(scroll_frame, bg=BG_INPUT_MUTED, padx=SP_12, pady=SP_10, highlightbackground=BG_STATUS_BAR, highlightthickness=1)
        fitur_box.pack(fill="x", pady=(SP_0, SP_10))
        tk.Label(fitur_box, text="MODUL TERINTEGRASI APLIKASI:", font=FONT_LABEL, fg=COLOR_PRIMARY, bg=BG_INPUT_MUTED).pack(anchor="w", pady=(SP_0, SP_4))

        for m in (
            "• Terminal Kasir POS: Multi-Metode Bayar (Tunai, Debit EDC, QRIS, Transfer, Tempo/AR) & Retur Konsumen",
            "• Cetak Label Rak Price Tag: Thermal Roll 58/80 mm, TSPL Barcode Label, & Lembaran Stiker A4",
            "• Manajemen Stok & Inventori: Stok Realtime, Price Tag Otomatis, & Stock Opname Fisik (KKSO)",
            "• Siklus Pengadaan Terpadu: Permintaan (PR), Pesanan (PO), Penerimaan (BPB), Retur Supplier",
            "• Pembukuan & Arus Kas: Buku Utang Usaha (AP), Piutang Dagang (AR), & Kas Masuk/Keluar Laci (Non-POS)",
            "• Audit Periode & Penutupan: Tutup Shift (X-Report), Tutup Hari (Z-Report), & Tutup Bulan (EOM)",
            "• Notifikasi & Ketahanan: Realtime Bot Telegram & Auto-Sync Offline-First Resilience",
        ):
            lbl = tk.Label(fitur_box, text=m, font=FONT_MICRO, fg=TEXT_MUTED, bg=BG_INPUT_MUTED, anchor="w")
            lbl.pack(anchor="w", pady=SP_2)
            auto_wrap_label(lbl)

        # 4. DEVELOPER & SUPPORT INFO
        dev_box = tk.Frame(scroll_frame, bg=BG_SURFACE_CARD, padx=SP_12, pady=SP_8, highlightbackground=BG_STATUS_BAR, highlightthickness=1)
        dev_box.pack(fill="x", pady=(SP_0, SP_4))
        tk.Label(dev_box, text="Dikembangkan oleh: EMS SOFT (Semarang - Indonesia)", font=(FONT_NAME, 8, "bold"), fg=TEXT_MUTED, bg=BG_SURFACE_CARD).pack(anchor="w")
        tk.Label(dev_box, text=f"Layanan Bantuan & Dukungan Teknis: {DEVELOPER_PHONE}", font=FONT_MICRO, fg=TEXT_PLACEHOLDER, bg=BG_SURFACE_CARD).pack(anchor="w", pady=(SP_2, SP_0))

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
