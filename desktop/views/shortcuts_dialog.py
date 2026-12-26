import tkinter as tk

from desktop.design_system import auto_wrap_label
from desktop.spacing import SP_0, SP_2, SP_4, SP_8, SP_12
from desktop.styles import (
    BG_INPUT_MUTED,
    BG_MODAL_CANVAS,
    BORDER_DEFAULT,
    FONT_MONO_NAME,
    FONT_SIZE_BODY,
    FONT_SIZE_CAPTION,
    FONT_SIZE_H3,
    MODAL_MAX_HEIGHT_RATIO,
    TEXT_MUTED,
    TEXT_PRIMARY,
    _get_monitor_for_window,
    center_window,
    font_px,
    scale_dpi,
)
from desktop.views.modal_helper import StandardModal


class ShortcutsDialog(StandardModal):
    """
    Dialog panduan tombol pintas keyboard kasir POS & navigasi sistem.
    Tanpa pita header, tanpa subjudul, tanpa bingkai berlapis, satu area scroll auto-hide.
    """

    def __init__(self, parent):
        try:
            _mx, _my, _sw, sh = _get_monitor_for_window(parent)
            tk_sh = int(parent.winfo_screenheight())
            if tk_sh > 0:
                sh = min(sh, tk_sh)
            max_h = max(440, min(620, int(sh * MODAL_MAX_HEIGHT_RATIO)))
        except Exception:
            max_h = 600

        super().__init__(
            parent,
            title="Daftar Tombol Pintas Keyboard Kasir",
            width=680,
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
            if self.winfo_height() > max_h:
                self.modal_height = max_h
                self.geometry(f"{self.modal_width}x{max_h}")
                center_window(self, self.modal_width, max_h, self.parent)
            self.card_container._sync_scroll()
        except Exception:
            pass

    def _build_ui(self):
        self.btn_cancel.configure(text="Tutup [Esc]")
        body = tk.Frame(self.card_container, bg=BG_MODAL_CANVAS, padx=SP_4, pady=SP_0)
        body.pack(fill="both", expand=True)

        self._create_section_header(body, "Tombol Fungsi Kasir Penjualan (POS)")

        pos_shortcuts = [
            ("[ F1 ]", "Cari Produk / Buka Layar Kasir", "Di Layar POS: Buka dialog pencarian & lookup katalog produk\nDi Layar Lain: Pintasan cepat membuka layar kasir POS"),
            ("[ F2 ]", "Fokus Scanner Barcode", "Arahkan kursor langsung ke kolom input scan barcode kasir"),
            ("[ F3 ]", "Pending / Hold Transaksi", "Simpan keranjang saat ini atau buka kembali antrean transaksi yang tertunda"),
            ("[ F4 ]", "Bayar Tunai (Cash)", "Pilih metode pembayaran tunai dan langsung arahkan kursor ke input nominal bayar"),
            ("[ F5 ]", "Bersihkan Keranjang / Segarkan Data", "Di Layar POS: Reset semua item belanjaan yang sedang diinput\nDi Layar Lain: Segarkan data halaman atau laporan aktif"),
            ("[ F6 ]", "Retur Penjualan Konsumen", "Buka layar transaksi retur barang belanjaan konsumen"),
            ("[ F7 ]", "Bayar Kartu Debit / EDC", "Pilih metode pembayaran non-tunai melalui mesin EDC Bank"),
            ("[ F8 ]", "Bayar QRIS", "Pilih metode pembayaran QRIS (GoPay, OVO, ShopeePay, BCA QR, Dana)"),
            ("[ F9 ]", "Pilih Pelanggan / Member", "Arahkan kursor ke kolom input identitas pelanggan/nomor member toko"),
            ("[ F10 ]", "Cetak Ulang Struk Terakhir", "Cetak kembali struk nota dari nomor transaksi kasir terakhir"),
            ("[ F11 ]", "Customer Display / Layar Penuh", "Di Layar POS: Tampilkan Customer Display ke layar kedua\nDi Layar Lain: Beralih mode Fullscreen Kiosk tanpa taskbar"),
            ("[ F12 ]", "Selesaikan Pembayaran (Checkout)", "Eksekusi checkout transaksi keranjang dan proses cetak nota struk"),
        ]
        self._render_shortcut_grid(body, pos_shortcuts)

        tk.Frame(body, bg=BORDER_DEFAULT, height=1).pack(fill="x", pady=(SP_12, SP_12))
        self._create_section_header(body, "Operasional Keranjang & Navigasi Sistem")

        cart_shortcuts = [
            ("[ Delete / Del ]", "Hapus Item Terpilih", "Hapus baris item produk yang sedang disorot di tabel keranjang belanja"),
            ("[ Klik / Enter Qty ]", "Edit Qty di Keranjang", "Klik sel Qty atau klik ganda baris item, ketik jumlah lalu tekan Enter (isi 0 untuk menghapus)"),
            ("[ *Qty / Qty*Barcode ]", "Ubah & Scan Qty Cepat", "Di kolom scan: ketik *5 + Enter ubah Qty item terakhir jadi 5, atau 5*barcode + Enter langsung masuk 5 pcs"),
            ("[ Ctrl + Z ]", "Undo Hapus Item", "Batalkan penghapusan dan kembalikan produk yang baru saja terhapus"),
            ("[ Ctrl + B ]", "Buka Halaman Dashboard", "Berpindah cepat ke Dashboard utama (jika memiliki hak akses analisis)"),
            ("[ Alt + T ]", "Bayar Transfer Bank", "Set metode pembayaran via Transfer Rekening Toko"),
            ("[ Alt + K ]", "Bayar Kredit (Piutang AR)", "Set metode pembayaran tempo / utang langganan terdaftar"),
            ("[ Escape / Esc ]", "Batal / Reset Transaksi Kasir", "Di Layar POS: Kosongkan keranjang belanja / reset kasir.\nDi Modal/Dialog: Tutup jendela pop-up yang aktif."),
        ]
        self._render_shortcut_grid(body, cart_shortcuts)

    def _create_section_header(self, parent, title):
        tk.Label(
            parent,
            text=title,
            font=font_px(FONT_SIZE_H3, "bold"),
            fg=TEXT_PRIMARY,
            bg=BG_MODAL_CANVAS,
            anchor="w",
        ).pack(fill="x", pady=(SP_0, SP_8))

    def _render_shortcut_grid(self, parent, items):
        bold_font = font_px(FONT_SIZE_BODY, "bold")
        caption_font = font_px(FONT_SIZE_CAPTION)
        mono_badge_font = font_px(FONT_SIZE_CAPTION, "bold", family=FONT_MONO_NAME)

        table_frame = tk.Frame(parent, bg=BG_MODAL_CANVAS)
        table_frame.pack(fill="x")

        for i, (badge_text, name_text, desc_text) in enumerate(items):
            if i > 0:
                tk.Frame(table_frame, bg=BORDER_DEFAULT, height=1).pack(fill="x", pady=SP_4)
            row_frame = tk.Frame(table_frame, bg=BG_MODAL_CANVAS, pady=SP_2)
            row_frame.pack(fill="x")
            row_frame.columnconfigure(0, weight=0, minsize=scale_dpi(165))
            row_frame.columnconfigure(1, weight=1)

            lbl_key = tk.Label(
                row_frame,
                text=badge_text,
                font=mono_badge_font,
                fg=TEXT_PRIMARY,
                bg=BG_INPUT_MUTED,
                padx=SP_8,
                pady=SP_4,
                relief="flat",
                bd=0,
                highlightthickness=1,
                highlightbackground=BORDER_DEFAULT,
            )
            lbl_key.grid(row=0, column=0, sticky="nw", padx=(SP_0, SP_12))

            text_box = tk.Frame(row_frame, bg=BG_MODAL_CANVAS)
            text_box.grid(row=0, column=1, sticky="ew")

            tk.Label(
                text_box, text=name_text, font=bold_font,
                fg=TEXT_PRIMARY, bg=BG_MODAL_CANVAS, anchor="w"
            ).pack(fill="x")

            lbl_desc = tk.Label(
                text_box, text=desc_text, font=caption_font,
                fg=TEXT_MUTED, bg=BG_MODAL_CANVAS, anchor="w", justify="left"
            )
            lbl_desc.pack(fill="x", pady=(SP_2, SP_0))
            auto_wrap_label(lbl_desc, margin=SP_8, min_width=180)
