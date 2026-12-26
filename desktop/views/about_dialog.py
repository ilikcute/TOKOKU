import tkinter as tk

from desktop.config import client_config
from desktop.design_system import auto_wrap_label
from desktop.spacing import SP_0, SP_2, SP_4, SP_8, SP_12, SP_16
from desktop.styles import (
    BG_MODAL_CANVAS,
    BORDER_DEFAULT,
    COLOR_PRIMARY,
    FONT_SIZE_BODY,
    FONT_SIZE_CAPTION,
    FONT_SIZE_H3,
    MODAL_MAX_HEIGHT_RATIO,
    TEXT_MUTED,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
    _get_monitor_for_window,
    center_window,
    font_px,
    scale_dpi,
)
from desktop.views.activation_dialog import DEVELOPER_PHONE, check_license_status
from desktop.views.button_helper import create_bordered_button
from desktop.views.modal_helper import StandardModal


class AboutDialog(StandardModal):
    """
    Dialog Informasi Aplikasi TOKOKU POS & Retail Enterprise System.
    Tanpa pita header, tanpa subjudul, tanpa bingkai berlapis, satu area scroll auto-hide.
    """

    def __init__(self, parent):
        try:
            _mx, _my, sw, sh = _get_monitor_for_window(parent)
            tk_sh = int(parent.winfo_screenheight())
            if tk_sh > 0:
                sh = min(sh, tk_sh)
            max_h = max(440, min(620, int(sh * MODAL_MAX_HEIGHT_RATIO)))
        except Exception:
            max_h = 600

        super().__init__(
            parent,
            title="Tentang TOKOKU POS & Retail Enterprise",
            width=640,
            height=max_h,
            scrollable=True,
            resizable=True,
        )
        self._build_ui()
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
            target_h = min(self.modal_height, max_h)
            if self.winfo_height() > max_h:
                self.modal_height = target_h
                self.geometry(f"{self.modal_width}x{target_h}")
                center_window(self, self.modal_width, target_h, self.parent)
            self.card_container._sync_scroll()
        except Exception:
            pass

    def _build_ui(self):
        body_font = font_px(FONT_SIZE_BODY)
        bold_font = font_px(FONT_SIZE_BODY, "bold")
        caption_font = font_px(FONT_SIZE_CAPTION)
        h3_font = font_px(FONT_SIZE_H3, "bold")

        self.btn_cancel.configure(text="Tutup [Esc]")

        for txt, cmd in (
            ("Tombol Pintas", self._open_shortcuts_dialog),
            ("Lihat Log", self._open_log_viewer),
            ("Folder Log", self._open_log_folder),
        ):
            wrap, _btn = create_bordered_button(
                self.bottom_bar, text=txt, variant="secondary", size="sm", command=cmd
            )
            wrap.pack(side="left", padx=(SP_0, SP_8))

        body = tk.Frame(self.card_container, bg=BG_MODAL_CANVAS, padx=SP_4, pady=SP_0)
        body.pack(fill="both", expand=True)

        # 1. Identitas Aplikasi
        tk.Label(
            body, text="TOKOKU POS & Retail System", font=h3_font,
            fg=COLOR_PRIMARY, bg=BG_MODAL_CANVAS, anchor="w"
        ).pack(fill="x", pady=(SP_0, SP_2))
        tk.Label(
            body, text="Enterprise Edition - Versi 2.1.0 (Build 2026.09-LTS)",
            font=caption_font, fg=TEXT_MUTED, bg=BG_MODAL_CANVAS, anchor="w"
        ).pack(fill="x", pady=(SP_0, SP_12))

        tk.Frame(body, bg=BORDER_DEFAULT, height=1).pack(fill="x", pady=(SP_0, SP_12))

        # 2. Status Lisensi & Station Aktif
        tk.Label(
            body, text="Informasi Station & Lisensi", font=h3_font,
            fg=TEXT_PRIMARY, bg=BG_MODAL_CANVAS, anchor="w"
        ).pack(fill="x", pady=(SP_0, SP_8))

        lic = check_license_status()
        info_grid = tk.Frame(body, bg=BG_MODAL_CANVAS)
        info_grid.pack(fill="x", pady=(SP_0, SP_12))
        info_grid.columnconfigure(0, weight=0, minsize=scale_dpi(160))
        info_grid.columnconfigure(1, weight=1)

        rows = [
            ("Station Kasir", f"{client_config.get('station_id') or client_config.get('register_no') or 'POS-01'} (Terminal Kasir Aktif)"),
            ("Cabang / Toko", f"{client_config.get('store_name', 'ES SOFT')} (ID Toko: {client_config.get('store_id', 1)})"),
            ("Server Backend API", client_config.get("server_url", "http://localhost:8000")),
            ("Printer Struk Kasir", client_config.get("printer_name", "Default Windows Printer")),
            ("Status Lisensi", f"{lic.get('status', 'AKTIF')} ({lic.get('licensed_to', 'Retail Store')})"),
            ("Basis Data", "MySQL Server Enterprise + SQLite Mirror (Offline-First)"),
            ("Arsitektur Engine", "Python 3.13 + FastAPI Asynchronous Engine"),
            ("Log Sistem", "logs/tokoku.log & logs/error.log (Rotasi Otomatis)"),
        ]

        for i, (k, v) in enumerate(rows):
            is_lic = "Lisensi" in k
            tk.Label(
                info_grid, text=k, font=caption_font, fg=TEXT_MUTED,
                bg=BG_MODAL_CANVAS, anchor="w"
            ).grid(row=i, column=0, sticky="nw", pady=SP_2)
            lbl_val = tk.Label(
                info_grid, text=v, font=bold_font if is_lic else body_font,
                fg=COLOR_PRIMARY if is_lic else TEXT_SECONDARY,
                bg=BG_MODAL_CANVAS, anchor="w", justify="left"
            )
            lbl_val.grid(row=i, column=1, sticky="ew", pady=SP_2, padx=(SP_8, SP_0))
            auto_wrap_label(lbl_val, margin=SP_8, min_width=180)

        tk.Frame(body, bg=BORDER_DEFAULT, height=1).pack(fill="x", pady=(SP_0, SP_12))

        # 3. Modul Terintegrasi
        tk.Label(
            body, text="Modul Terintegrasi Aplikasi", font=h3_font,
            fg=TEXT_PRIMARY, bg=BG_MODAL_CANVAS, anchor="w"
        ).pack(fill="x", pady=(SP_0, SP_8))

        for m in (
            "- Terminal Kasir POS: Multi-Metode Bayar (Tunai, Debit EDC, QRIS, Transfer, Tempo/AR) & Retur Konsumen",
            "- Cetak Label Rak Price Tag: Thermal Roll 58/80 mm, TSPL Barcode Label, & Lembaran Stiker A4",
            "- Manajemen Stok & Inventori: Stok Realtime, Price Tag Otomatis, & Stock Opname Fisik (KKSO)",
            "- Siklus Pengadaan Terpadu: Permintaan (PR), Pesanan (PO), Penerimaan (BPB), Retur Supplier",
            "- Pembukuan & Arus Kas: Buku Utang Usaha (AP), Piutang Dagang (AR), & Kas Masuk/Keluar Laci",
            "- Audit Periode & Penutupan: Tutup Shift (X-Report), Tutup Hari (Z-Report), & Tutup Bulan (EOM)",
            "- Notifikasi & Ketahanan: Realtime Bot Telegram & Auto-Sync Offline-First",
        ):
            lbl = tk.Label(
                body, text=m, font=body_font, fg=TEXT_SECONDARY,
                bg=BG_MODAL_CANVAS, anchor="w", justify="left"
            )
            lbl.pack(fill="x", pady=SP_2)
            auto_wrap_label(lbl, margin=SP_8, min_width=200)

        tk.Frame(body, bg=BORDER_DEFAULT, height=1).pack(fill="x", pady=(SP_12, SP_12))

        # 4. Pengembang & Dukungan
        tk.Label(
            body, text="Dikembangkan oleh EMS SOFT (Semarang - Indonesia)",
            font=bold_font, fg=TEXT_SECONDARY, bg=BG_MODAL_CANVAS, anchor="w"
        ).pack(fill="x")
        tk.Label(
            body, text=f"Layanan Bantuan & Dukungan Teknis: {DEVELOPER_PHONE}",
            font=caption_font, fg=TEXT_MUTED, bg=BG_MODAL_CANVAS, anchor="w"
        ).pack(fill="x", pady=(SP_2, SP_0))

    def _open_shortcuts_dialog(self):
        from desktop.views.shortcuts_dialog import ShortcutsDialog
        ShortcutsDialog(self)

    def _open_log_viewer(self):
        from desktop.views.log_viewer_dialog import LogViewerDialog
        LogViewerDialog(self)

    def _open_log_folder(self):
        from desktop.logger import open_log_folder
        open_log_folder()
