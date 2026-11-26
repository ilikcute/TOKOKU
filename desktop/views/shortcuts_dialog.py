import tkinter as tk
from tkinter import ttk

from desktop.styles import (
    BG_INPUT_MUTED,
    BG_MODAL_CARD,
    BG_MODAL_HEADER,
    BG_STATUS_BAR,
    BG_SURFACE_CARD,
    BG_TEAL_TINT,
    BORDER_TEAL_ACCENT,
    COLOR_PRIMARY,
    TEXT_ON_DARK,
    TEXT_PLACEHOLDER,
    TEXT_PRIMARY,
)
from desktop.design_system import FONT_EMPHASIS, FONT_LABEL, FONT_MICRO, auto_wrap_label
from desktop.spacing import SP_0, SP_10, SP_12, SP_16, SP_2, SP_4, SP_6, SP_8
from desktop.views.modal_helper import StandardModal


class ShortcutsDialog(StandardModal):
    """
    Dialog Panduan Lengkap Tombol Pintas Keyboard (Keyboard Shortcuts)
    yang 100% akurat dan selaras dengan fungsi riil di Terminal POS dan Sistem TOKOKU.
    """
    def __init__(self, parent):
        super().__init__(
            parent,
            title="Daftar Tombol Pintas Keyboard Kasir",
            subtitle="Panduan tombol cepat untuk mempercepat transaksi di layar kasir POS & navigasi sistem",
            width=680,
            height=620,
            icon_symbol="",
            resizable=True
        )
        self._build_ui()

    def _build_ui(self):
        # Outer Scrollable / Frame Container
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

        # Mouse wheel support (Scoping lokal dengan proteksi lifecycle widget)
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

        # 1. SECTION: FUNGSI UTAMA KASIR POS (F1 - F12)
        self._create_section_header(scroll_frame, "1. TOMBOL FUNGSI KASIR PENJUALAN (POS)")

        pos_shortcuts = [
            ("[ F1 ]", "Cari Produk / Buka Layar Kasir", "Di Layar POS: Buka dialog pencarian & lookup katalog produk\nDi Layar Lain: Pintasan cepat membuka layar kasir POS"),
            ("[ F2 ]", "Fokus Scanner Barcode", "Arahkan kursor langsung ke kolom input scan barcode kasir"),
            ("[ F3 ]", "Pending / Hold Transaksi", "Simpan keranjang saat ini atau buka kembali antrean transaksi yang tertunda"),
            ("[ F4 ]", "Bayar Tunai (CASH)", "Pilih metode pembayaran tunai dan langsung arahkan kursor ke input nominal bayar"),
            ("[ F5 ]", "Bersihkan Keranjang / Segarkan Data", "Di Layar POS: Reset semua item belanjaan yang sedang diinput\nDi Layar Lain: Segarkan data halaman atau laporan aktif"),
            ("[ F6 ]", "Retur Penjualan Konsumen", "Buka layar transaksi retur barang belanjaan konsumen [Sales Return]"),
            ("[ F7 ]", "Bayar Kartu Debit / EDC", "Pilih metode pembayaran non-tunai melalui mesin EDC Bank"),
            ("[ F8 ]", "Bayar QRIS", "Pilih metode pembayaran QRIS (GoPay, OVO, ShopeePay, BCA QR, Dana)"),
            ("[ F9 ]", "Pilih Pelanggan / Member", "Arahkan kursor ke kolom input identitas pelanggan/nomor member toko"),
            ("[ F10 ]", "Cetak Ulang Struk Terakhir", "Cetak kembali struk nota dari nomor transaksi kasir terakhir"),
            ("[ F11 ]", "Customer Display / Layar Penuh", "Di Layar POS: Tampilkan Customer Display ke layar kedua\nDi Layar Lain: Beralih mode Fullscreen Kiosk tanpa taskbar"),
            ("[ F12 ]", "Selesaikan Pembayaran (Checkout)", "Eksekusi checkout transaksi keranjang dan proses cetak nota struk"),
        ]

        self._render_shortcut_grid(scroll_frame, pos_shortcuts)

        # 2. SECTION: OPERASIONAL KERANJANG & PINTASAN CEPAT
        self._create_section_header(scroll_frame, "2. OPERASIONAL KERANJANG & NAVIGASI SISTEM")

        cart_shortcuts = [
            ("[ Delete / Del ]", "Hapus Item Terpilih", "Hapus baris item produk yang sedang disorot di tabel keranjang belanja"),
            ("[ + / Numpad + ]", "Tambah Qty Item (+1)", "Tambahkan jumlah kuantitas barang terpilih di keranjang belanja (Ctrl + / + di tabel)"),
            ("[ - / Numpad - ]", "Kurangi Qty Item (-1)", "Kurangi jumlah kuantitas barang terpilih di keranjang belanja (Ctrl - / - di tabel)"),
            ("[ Ctrl + Z ]", "Undo Hapus Item", "Batalkan penghapusan dan kembalikan produk yang baru saja terhapus"),
            ("[ Ctrl + B ]", "Buka Halaman Dashboard", "Berpindah cepat ke Dashboard utama (jika memiliki hak akses analisis)"),
            ("[ Alt + T ]", "Bayar Transfer Bank", "Set metode pembayaran via Transfer Rekening Toko"),
            ("[ Alt + K ]", "Bayar Kredit (Piutang AR)", "Set metode pembayaran tempo / utang langganan terdaftar"),
            ("[ Escape / Esc ]", "Batal / Reset Transaksi Kasir", "Di Layar POS: Kosongkan keranjang belanja / reset kasir.\nDi Modal/Dialog: Tutup jendela pop-up yang aktif."),
        ]

        self._render_shortcut_grid(scroll_frame, cart_shortcuts)

    def _on_destroy_cleanup(self, event=None):
        if event is None or event.widget == self:
            try:
                self.unbind_all("<MouseWheel>")
            except Exception:
                pass

    def destroy(self):
        self._on_destroy_cleanup()
        super().destroy()

    def _create_section_header(self, parent, title):
        header_frame = tk.Frame(parent, bg=BG_TEAL_TINT, padx=SP_10, pady=SP_6, highlightbackground=BORDER_TEAL_ACCENT, highlightthickness=1)
        header_frame.pack(fill="x", pady=(SP_10, SP_6))
        tk.Label(
            header_frame, text=title, font=FONT_EMPHASIS,
            fg=COLOR_PRIMARY, bg=BG_TEAL_TINT
        ).pack(anchor="w")

    def _render_shortcut_grid(self, parent, items):
        table_frame = tk.Frame(parent, bg=BG_MODAL_CARD)
        table_frame.pack(fill="x", padx=SP_4, pady=(SP_0, SP_6))
        table_frame.columnconfigure(0, weight=0, minsize=140)
        table_frame.columnconfigure(1, weight=1)

        for i, (badge_text, name_text, desc_text) in enumerate(items):
            row_bg=BG_INPUT_MUTED if i % 2 == 0 else BG_SURFACE_CARD
            row_frame = tk.Frame(table_frame, bg=row_bg, padx=SP_8, pady=SP_4, highlightbackground=BG_STATUS_BAR, highlightthickness=1)
            row_frame.pack(fill="x", pady=SP_2)

            # Key Badge
            lbl_key = tk.Label(
                row_frame, text=badge_text, font=FONT_LABEL,
                fg=TEXT_ON_DARK, bg=BG_MODAL_HEADER, padx=SP_8, pady=SP_2, relief="flat"
            )
            lbl_key.pack(side="left", padx=(SP_0, SP_10))

            # Texts Box
            text_box = tk.Frame(row_frame, bg=row_bg)
            text_box.pack(side="left", fill="x", expand=True)

            tk.Label(
                text_box, text=name_text, font=FONT_LABEL,
                fg=TEXT_PRIMARY, bg=row_bg, anchor="w"
            ).pack(anchor="w")

            lbl_desc = tk.Label(
                text_box, text=desc_text, font=FONT_MICRO,
                fg=TEXT_PLACEHOLDER, bg=row_bg, anchor="w"
            )
            lbl_desc.pack(anchor="w")
            auto_wrap_label(lbl_desc)
