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
            width=650,
            height=620,
            icon_symbol="ℹ️",
            resizable=True
        )
        self._build_ui()

    def _build_ui(self):
        # Sesuaikan tombol cancel bawaan modal menjadi tombol Tutup
        self.btn_cancel.configure(text="✓ Tutup [Esc]")

        # Tambahkan aksi bantuan cepat di bilah bawah sebelah kiri
        btn_shortcuts = tk.Button(
            self.bottom_bar, text="⌨️ Tombol Pintas", font=(FONT_NAME, 9, "bold"),
            bg="#0f766e", fg="#ffffff", activebackground="#115e59", activeforeground="#ffffff",
            relief="flat", padx=10, pady=4, cursor="hand2", command=self._open_shortcuts_dialog
        )
        btn_shortcuts.pack(side="left", padx=(0, 6))

        btn_view_logs = tk.Button(
            self.bottom_bar, text="📋 Lihat Log", font=(FONT_NAME, 9, "bold"),
            bg="#e2e8f0", fg="#1e293b", activebackground="#cbd5e1", activeforeground="#0f172a",
            relief="flat", padx=10, pady=4, cursor="hand2", command=self._open_log_viewer
        )
        btn_view_logs.pack(side="left", padx=(0, 6))

        btn_folder_logs = tk.Button(
            self.bottom_bar, text="📂 Folder Log", font=(FONT_NAME, 9, "bold"),
            bg="#0284c7", fg="#ffffff", activebackground="#0369a1", activeforeground="#ffffff",
            relief="flat", padx=10, pady=4, cursor="hand2", command=self._open_log_folder
        )
        btn_folder_logs.pack(side="left", padx=(0, 6))

        # Kontainer Scrollable agar seluruh informasi muat dengan sempurna di layar mana pun
        container = tk.Frame(self.card_container, bg=BG_MODAL_CARD, padx=16, pady=12)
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
        hero = tk.Frame(scroll_frame, bg="#f0fdfa", padx=16, pady=12, highlightbackground="#99f6e4", highlightthickness=1)
        hero.pack(fill="x", pady=(0, 10))

        lbl_app = tk.Label(
            hero, text="🏪 TOKOKU POS & RETAIL SYSTEM", font=(FONT_NAME, 13, "bold"),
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
        store_id = client_config.get("store_id", 1)
        store_name = client_config.get("store_name", "ES SOFT")
        server_url = client_config.get("server_url", "http://localhost:8000")
        printer_name = client_config.get("printer_name", "Default Windows Printer")

        info_box = tk.Frame(scroll_frame, bg="#ffffff", padx=12, pady=10, highlightbackground="#e2e8f0", highlightthickness=1)
        info_box.pack(fill="x", pady=(0, 10))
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
                fg="#64748b", bg="#ffffff", anchor="w"
            ).grid(row=i, column=0, sticky="w", pady=2)

            tk.Label(
                info_box, text=v, font=(FONT_NAME, 8, "bold" if "Lisensi" in k else "normal"),
                fg="#0f766e" if "Lisensi" in k else "#1e293b", bg="#ffffff", anchor="w"
            ).grid(row=i, column=1, sticky="w", pady=2, padx=(8, 0))

        # 3. FITUR UTAMA SISTEM
        fitur_box = tk.Frame(scroll_frame, bg="#f8fafc", padx=12, pady=10, highlightbackground="#e2e8f0", highlightthickness=1)
        fitur_box.pack(fill="x", pady=(0, 10))

        tk.Label(
            fitur_box, text="✨ MODUL TERINTEGRASI APLIKASI:", font=(FONT_NAME, 9, "bold"),
            fg="#0f766e", bg="#f8fafc"
        ).pack(anchor="w", pady=(0, 4))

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
            tk.Label(
                fitur_box, text=m, font=(FONT_NAME, 8),
                fg="#334155", bg="#f8fafc", anchor="w"
            ).pack(anchor="w", pady=1)

        # 4. DEVELOPER & SUPPORT INFO
        dev_box = tk.Frame(scroll_frame, bg="#ffffff", padx=12, pady=8, highlightbackground="#e2e8f0", highlightthickness=1)
        dev_box.pack(fill="x", pady=(0, 4))

        tk.Label(
            dev_box, text="Dikembangkan oleh: EMS SOFT (Semarang - Indonesia)",
            font=(FONT_NAME, 8, "bold"), fg="#475569", bg="#ffffff"
        ).pack(anchor="w")

        tk.Label(
            dev_box, text=f"Layanan Bantuan & Dukungan Teknis: 📞 {DEVELOPER_PHONE}",
            font=(FONT_NAME, 8), fg="#64748b", bg="#ffffff"
        ).pack(anchor="w", pady=(1, 0))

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
