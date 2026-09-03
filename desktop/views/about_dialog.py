import tkinter as tk
from tkinter import ttk

from desktop.styles import (
    BG_MODAL_CARD, FONT_NAME, FONT_TITLE, FONT_SUBTITLE, FONT_BOLD, FONT_REGULAR, FONT_SMALL,
    COLOR_PRIMARY, COLOR_BLUE, COLOR_GREEN
)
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
            width=620,
            height=580,
            icon_symbol="ℹ️",
            resizable=True
        )
        self._build_ui()

    def _build_ui(self):
        container = tk.Frame(self.card_container, bg=BG_MODAL_CARD, padx=20, pady=16)
        container.pack(fill="both", expand=True)

        # 1. HERO BRAND BANNER
        hero = tk.Frame(container, bg="#f0fdfa", padx=16, pady=12, highlightbackground="#99f6e4", highlightthickness=1)
        hero.pack(fill="x", pady=(0, 12))

        lbl_app = tk.Label(
            hero, text="🏪 TOKOKU POS & RETAIL SYSTEM", font=(FONT_NAME, 14, "bold"),
            fg="#0f766e", bg="#f0fdfa"
        )
        lbl_app.pack(anchor="w")

        lbl_ver = tk.Label(
            hero, text="Enterprise Edition • Versi 2.1.0 (Build 2026.09-LTS)", font=(FONT_NAME, 9, "bold"),
            fg="#0d9488", bg="#f0fdfa"
        )
        lbl_ver.pack(anchor="w", pady=(2, 0))

        # 2. STATUS LISENSI & STATION AKTIF
        lic = check_license_status()
        station_id = client_config.get("station_id", "POS-01")
        store_name = client_config.get("store_name", "EMS SOFT")

        info_box = tk.Frame(container, bg="#ffffff", padx=12, pady=10, highlightbackground="#e2e8f0", highlightthickness=1)
        info_box.pack(fill="x", pady=(0, 12))
        info_box.columnconfigure(0, weight=0, minsize=140)
        info_box.columnconfigure(1, weight=1)

        rows = [
            ("Station Kasir", f"🖥️ {station_id} (Terminal Aktif)"),
            ("Cabang / Toko", f"🏢 {store_name}"),
            ("Status Lisensi", f"🔐 {lic.get('status', 'AKTIF')} ({lic.get('licensed_to', 'Retail Store')})"),
            ("Basis Data (Database)", "💾 MySQL Server Enterprise + SQLite Local Mirror (Offline Sync)"),
            ("Arsitektur Backend", "⚡ FastAPI Asynchronous Microservice Engine"),
            ("Log Sistem & Trouble", "📝 logs/tokoku.log & logs/error.log (Rotasi Otomatis)"),
        ]

        for i, (k, v) in enumerate(rows):
            tk.Label(
                info_box, text=k, font=(FONT_NAME, 8, "bold"),
                fg="#64748b", bg="#ffffff", anchor="w"
            ).grid(row=i, column=0, sticky="w", pady=2)

            tk.Label(
                info_box, text=v, font=(FONT_NAME, 8, "bold" if "Lisensi" in k else "normal"),
                fg="#0f766e" if "Lisensi" in k else "#1e293b", bg="#ffffff", anchor="w"
            ).grid(row=i, column=1, sticky="w", pady=2, padx=(8, 0))

        # 3. FITUR UTAMA SISTEM
        fitur_box = tk.Frame(container, bg="#f8fafc", padx=12, pady=10, highlightbackground="#e2e8f0", highlightthickness=1)
        fitur_box.pack(fill="x", pady=(0, 12))

        tk.Label(
            fitur_box, text="✨ MODUL TERINTEGRASI APLIKASI:", font=(FONT_NAME, 9, "bold"),
            fg="#0f766e", bg="#f8fafc"
        ).pack(anchor="w", pady=(0, 4))

        moduls = [
            "• Terminal Kasir POS Multi-Metode Bayar (Tunai, Debit EDC, QRIS, Transfer, Tempo/AR)",
            "• Manajemen Stok Realtime, Price Tag Otomatis, & Stock Opname Fisik (KKSO)",
            "• Siklus Pengadaan Terpadu: Permintaan (PR), Pesanan (PO), Penerimaan (BPB), Retur Supplier",
            "• Pembukuan Keuangan: Buku Utang Usaha (AP), Piutang Dagang (AR), & Arus Kas Laci",
            "• Audit Periode: Tutup Shift (X-Report), Tutup Hari (Z-Report), & Tutup Bulan (EOM)",
            "• Notifikasi Realtime Bot Telegram & Auto-Sync Offline-First Resilience",
        ]
        for m in moduls:
            tk.Label(
                fitur_box, text=m, font=(FONT_NAME, 8),
                fg="#334155", bg="#f8fafc", anchor="w"
            ).pack(anchor="w", pady=1)

        # 4. DEVELOPER, SUPPORT & LOG SHORTCUTS
        foot = tk.Frame(container, bg=BG_MODAL_CARD)
        foot.pack(fill="x", pady=(4, 0))

        foot_left = tk.Frame(foot, bg=BG_MODAL_CARD)
        foot_left.pack(side="left", fill="y")

        tk.Label(
            foot_left, text="Dikembangkan oleh: EMS SOFT (Semarang - Indonesia)",
            font=(FONT_NAME, 8, "bold"), fg="#64748b", bg=BG_MODAL_CARD
        ).pack(anchor="w")

        tk.Label(
            foot_left, text=f"Layanan Bantuan & Dukungan Teknis: 📞 {DEVELOPER_PHONE}",
            font=(FONT_NAME, 8), fg="#94a3b8", bg=BG_MODAL_CARD
        ).pack(anchor="w")

        foot_right = tk.Frame(foot, bg=BG_MODAL_CARD)
        foot_right.pack(side="right", fill="y")

        btn_view_logs = tk.Button(
            foot_right, text="📋 Lihat Log", font=(FONT_NAME, 8, "bold"),
            bg="#e2e8f0", fg="#1e293b", relief="flat", padx=8, pady=3,
            cursor="hand2", command=self._open_log_viewer
        )
        btn_view_logs.pack(side="left", padx=2)

        btn_folder_logs = tk.Button(
            foot_right, text="📂 Folder Log", font=(FONT_NAME, 8, "bold"),
            bg="#0284c7", fg="#ffffff", relief="flat", padx=8, pady=3,
            cursor="hand2", command=self._open_log_folder
        )
        btn_folder_logs.pack(side="left", padx=2)

    def _open_log_viewer(self):
        from desktop.views.log_viewer_dialog import LogViewerDialog
        LogViewerDialog(self)

    def _open_log_folder(self):
        from desktop.logger import open_log_folder
        open_log_folder()

