"""
Customer-Facing Display (CFD) / Layar Pelanggan Dual-Monitor TOKOKU.
Menampilkan ringkasan transaksi belanja, rincian produk, total bayar,
QRIS dinamis, dan uang kembalian secara real-time kepada pelanggan.
"""

import logging
import tkinter as tk
from tkinter import ttk
from typing import Callable, Optional
from PIL import ImageTk

from desktop.config import client_config
from desktop.styles import FONT_BOLD, FONT_REGULAR, FONT_SECTION, FONT_SMALL, FONT_SUBTITLE, FONT_TITLE
from desktop.styles import FONT_H1
from desktop.styles import (
    safe_after,
    BG_MAIN,
    BG_SURFACE_CARD,
    BORDER_DEFAULT,
    COLOR_SUCCESS,
    COLOR_CYAN,
    COLOR_YELLOW_HOVER,
    POSNET_NAVY,
    POSNET_NAVY_DARK,
    POSNET_GREEN,
    POSNET_YELLOW,
    TEXT_EMERALD_LIGHT,
    TEXT_ON_DARK,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
    TEXT_SLATE_200,
    font_px,
    format_rupiah,
    is_widget_alive,
    render_qr_pil_image,
    scale_dpi,
    setup_treeview_zebra_striping,
    get_zebra_tag,
)

logger = logging.getLogger("desktop.customer_display")


class CustomerDisplayWindow(tk.Toplevel):
    """
    Jendela Layar Kedua Pelanggan (CFD).
    Dapat diposisikan di monitor kedua (extended desktop) atau jendela preview.
    Mendukung 4 tampilan status: WELCOME, CART, QRIS, SUCCESS.
    """

    STATE_WELCOME = "WELCOME"
    STATE_CART = "CART"
    STATE_QRIS = "QRIS"
    STATE_SUCCESS = "SUCCESS"

    def __init__(self, parent, on_close: Optional[Callable] = None, store_name: str = "TOKOKU"):
        super().__init__(parent)
        self.parent = parent
        self.on_close_callback = on_close
        self.store_name = store_name
        self.current_state = self.STATE_WELCOME
        self._qr_image_ref = None  # Mencegah garbage collection gambar Tkinter
        self._auto_welcome_timer = None
        self._info_timer = None
        self._info_index = 0

        self.title(f"Layar Pelanggan - {self.store_name}")
        self.configure(bg=BG_MAIN)

        self._setup_window_position()
        self._build_ui()
        self.show_welcome(self.store_name)

        self.protocol("WM_DELETE_WINDOW", self._handle_close)
        self.bind("<F11>", lambda e: self._toggle_fullscreen())
        self.bind("<Escape>", lambda e: self._exit_fullscreen())

    def _setup_window_position(self):
        """Posisikan jendela di monitor sekunder jika terdeteksi, atau kanan atas."""
        try:
            screen_w = self.winfo_screenwidth()
            screen_h = self.winfo_screenheight()
            win_w = scale_dpi(880)
            win_h = scale_dpi(600)

            # Cek jika layar kasir sudah menempati layar primer, coba taruh di monitor kedua (x >= screen_w)
            # Jika hanya 1 monitor, buat jendela floating di kanan
            vroot_w = self.winfo_vrootwidth()
            x_pos = screen_w if vroot_w > screen_w + 100 else max(0, screen_w - win_w - 30)
            y_pos = 50
            self.geometry(f"{win_w}x{win_h}+{x_pos}+{y_pos}")
            self.minsize(scale_dpi(640), scale_dpi(480))
        except Exception:
            self.geometry("880x600+100+100")

    def _toggle_fullscreen(self):
        is_fs = self.attributes("-fullscreen")
        self.attributes("-fullscreen", not is_fs)

    def _exit_fullscreen(self):
        if self.attributes("-fullscreen"):
            self.attributes("-fullscreen", False)

    def _build_ui(self):
        # 1. Header Banner Toko
        self.header_frame = tk.Frame(self, bg=POSNET_NAVY, padx=16, pady=12)
        self.header_frame.pack(fill="x", side="top")

        self.lbl_store_title = tk.Label(
            self.header_frame,
            text=self.store_name.upper(),
            font=FONT_TITLE,
            fg=TEXT_ON_DARK,
            bg=POSNET_NAVY,
        )
        self.lbl_store_title.pack(side="left")

        self.lbl_status_subtitle = tk.Label(
            self.header_frame,
            text="Selamat Datang",
            font=FONT_BOLD,
            fg=POSNET_YELLOW,
            bg=POSNET_NAVY,
        )
        self.lbl_status_subtitle.pack(side="right")

        # 2. Container Konten Utama (Dinavigasi berdasarkan State)
        self.content_container = tk.Frame(self, bg=BG_MAIN)
        self.content_container.pack(fill="both", expand=True, padx=12, pady=8)
        self._last_qris_payload = ""
        self._last_qris_target_px = 0
        self.content_container.bind("<Configure>", self._on_content_configure, add="+")

        # 2A. View: WELCOME IDLE
        self.view_welcome = tk.Frame(self.content_container, bg=BG_MAIN)
        lbl_welcome_hero = tk.Label(
            self.view_welcome,
            text=f"Selamat Datang di {self.store_name}",
            font=FONT_H1,
            fg=COLOR_CYAN,
            bg=BG_MAIN,
        )
        lbl_welcome_hero.pack(pady=(64, 16))

        lbl_welcome_desc = tk.Label(
            self.view_welcome,
            text="Silakan serahkan barang belanjaan Anda kepada kasir kami.\nStruk resmi akan dicetak setelah pembayaran selesai.",
            font=font_px(16),
            fg=TEXT_SECONDARY,
            bg=BG_MAIN,
            justify="center",
        )
        lbl_welcome_desc.pack(pady=8)

        # 2B. View: CART (Daftar Belanja Berjalan)
        self.view_cart = tk.Frame(self.content_container, bg=BG_MAIN)

        table_frame = tk.Frame(
            self.view_cart, bg=BG_SURFACE_CARD, bd=0, relief="flat",
            highlightthickness=1, highlightbackground=BORDER_DEFAULT
        )
        table_frame.pack(fill="both", expand=True, side="top", pady=(0, 8))

        cols = ("no", "name", "qty", "price", "discount", "subtotal")
        self.tree_cart = ttk.Treeview(table_frame, columns=cols, show="headings", selectmode="none")
        self.tree_cart.heading("no", text="No")
        self.tree_cart.heading("name", text="Deskripsi Produk")
        self.tree_cart.heading("qty", text="Qty")
        self.tree_cart.heading("price", text="Harga Satuan")
        self.tree_cart.heading("discount", text="Diskon")
        self.tree_cart.heading("subtotal", text="Subtotal")

        self.tree_cart.column("no", width=scale_dpi(36), anchor="center")
        self.tree_cart.column("name", width=scale_dpi(280), anchor="w")
        self.tree_cart.column("qty", width=scale_dpi(60), anchor="center")
        self.tree_cart.column("price", width=scale_dpi(95), anchor="e")
        self.tree_cart.column("discount", width=scale_dpi(80), anchor="e")
        self.tree_cart.column("subtotal", width=scale_dpi(110), anchor="e")

        scroll_y = ttk.Scrollbar(table_frame, orient="vertical", command=self.tree_cart.yview)
        self.tree_cart.configure(yscrollcommand=scroll_y.set)
        setup_treeview_zebra_striping(self.tree_cart)

        self.tree_cart.pack(side="left", fill="both", expand=True)
        scroll_y.pack(side="right", fill="y")

        # Rincian Finansial Bawah di View Cart
        summary_bar = tk.Frame(self.view_cart, bg=POSNET_NAVY_DARK, padx=16, pady=8)
        summary_bar.pack(fill="x", side="bottom")

        # Kiri: Subtotal, Diskon, PPN
        left_summary = tk.Frame(summary_bar, bg=POSNET_NAVY_DARK)
        left_summary.pack(side="left")

        self.lbl_subtotal_info = tk.Label(
            left_summary, text="Subtotal: Rp 0", font=FONT_SMALL, fg=TEXT_SLATE_200, bg=POSNET_NAVY_DARK
        )
        self.lbl_subtotal_info.pack(anchor="w")

        self.lbl_discount_info = tk.Label(
            left_summary, text="Diskon/Hemat: Rp 0", font=FONT_SMALL, fg=TEXT_EMERALD_LIGHT, bg=POSNET_NAVY_DARK
        )
        self.lbl_discount_info.pack(anchor="w")

        self.lbl_tax_info = tk.Label(
            left_summary, text="PPN (12% Inklusif): Rp 0", font=FONT_SMALL, fg=TEXT_SLATE_200, bg=POSNET_NAVY_DARK
        )
        self.lbl_tax_info.pack(anchor="w")

        # Kanan: TOTAL BELANJA BESAR
        right_summary = tk.Frame(summary_bar, bg=POSNET_NAVY_DARK)
        right_summary.pack(side="right")

        tk.Label(
            right_summary, text="Total Belanja:", font=FONT_BOLD, fg=TEXT_ON_DARK, bg=POSNET_NAVY_DARK
        ).pack(anchor="e")

        self.lbl_grand_total = tk.Label(
            right_summary,
            text="Rp 0",
            font=font_px(32, "bold"),
            fg=POSNET_YELLOW,
            bg=POSNET_NAVY_DARK,
        )
        self.lbl_grand_total.pack(anchor="e")

        # 2C. View: QRIS
        self.view_qris = tk.Frame(self.content_container, bg=BG_MAIN)
        self.lbl_qris_title = tk.Label(
            self.view_qris,
            text="Pembayaran QRIS Dinamis",
            font=FONT_TITLE,
            fg=COLOR_CYAN,
            bg=BG_MAIN,
        )
        self.lbl_qris_title.pack(pady=(8, 2))

        self.lbl_qris_amount = tk.Label(
            self.view_qris,
            text="Total Bayar: Rp 0",
            font=font_px(24, "bold"),
            fg=COLOR_YELLOW_HOVER,
            bg=BG_MAIN,
        )
        self.lbl_qris_amount.pack(pady=(0, 6))

        self.lbl_qris_image = tk.Label(
            self.view_qris,
            bg="#FFFFFF",
            padx=12,
            pady=12,
            relief="flat",
            bd=0,
            highlightthickness=1,
            highlightbackground=BORDER_DEFAULT,
        )
        self.lbl_qris_image.pack(pady=4)

        self.lbl_qris_hint = tk.Label(
            self.view_qris,
            text="Buka aplikasi Mobile Banking / E-Wallet Anda (BCA, Mandiri, BRI, GoPay, OVO, ShopeePay, Dana)\ndan scan kode QR di atas.",
            font=FONT_REGULAR,
            fg=TEXT_SECONDARY,
            bg=BG_MAIN,
            justify="center",
        )
        self.lbl_qris_hint.pack(pady=(6, 8))

        # 2D. View: SUCCESS (Kembalian & Ucapan Terima Kasih)
        self.view_success = tk.Frame(self.content_container, bg=BG_MAIN)
        lbl_succ_title = tk.Label(
            self.view_success,
            text="Transaksi Berhasil",
            font=font_px(24, "bold"),
            fg=COLOR_SUCCESS,
            bg=BG_MAIN,
        )
        lbl_succ_title.pack(pady=(40, 8))

        self.lbl_succ_grand_total = tk.Label(
            self.view_success,
            text="Total Belanja: Rp 0",
            font=FONT_SECTION,
            fg=TEXT_PRIMARY,
            bg=BG_MAIN,
        )
        self.lbl_succ_grand_total.pack(pady=4)

        self.lbl_succ_paid = tk.Label(
            self.view_success,
            text="Uang Diterima: Rp 0",
            font=FONT_SECTION,
            fg=TEXT_SECONDARY,
            bg=BG_MAIN,
        )
        self.lbl_succ_paid.pack(pady=4)

        # Kotak Kembalian Besar
        self.frame_change_box = tk.Frame(self.view_success, bg=POSNET_GREEN, padx=16, pady=12, relief="flat", bd=0)
        self.frame_change_box.pack(pady=16, fill="x", padx=64)

        tk.Label(
            self.frame_change_box,
            text="Uang Kembalian:",
            font=FONT_SUBTITLE,
            fg=TEXT_ON_DARK,
            bg=POSNET_GREEN,
        ).pack()

        self.lbl_succ_change = tk.Label(
            self.frame_change_box,
            text="Rp 0",
            font=font_px(32, "bold"),
            fg=TEXT_ON_DARK,
            bg=POSNET_GREEN,
        )
        self.lbl_succ_change.pack(pady=4)

        tk.Label(
            self.view_success,
            text="Terima kasih atas kunjungan Anda!\nSilakan periksa kembali barang belanjaan dan struk Anda.",
            font=font_px(14, "italic"),
            fg=COLOR_CYAN,
            bg=BG_MAIN,
            justify="center",
        ).pack(pady=16)

        # 3. Footer info toko (running text, dipindah dari footer layar kasir)
        info_bar = tk.Frame(self, bg=POSNET_NAVY_DARK)
        info_bar.pack(side="bottom", fill="x")

        self.lbl_info_text = tk.Label(
            info_bar,
            text="",
            font=FONT_SMALL,
            fg=TEXT_SLATE_200,
            bg=POSNET_NAVY_DARK,
            anchor="center",
            padx=8,
            pady=4,
        )
        self.lbl_info_text.pack(fill="x")

        self._cfd_info_messages = [
            "Terima kasih telah berbelanja di {store}.",
            "Promo dan diskon member tersedia — silakan tanyakan ke kasir.",
            "Struk belanja Anda merupakan bukti pembayaran yang sah.",
            "Silakan periksa kembali barang belanjaan dan uang kembalian Anda.",
            "Kasir kami siap melayani Anda dengan ramah dan teliti.",
        ]
        self._update_info_text()

    def _update_info_text(self):
        """Putar informasi toko / pengumuman di footer Layar Pelanggan."""
        if not is_widget_alive(self) or not hasattr(self, "lbl_info_text"):
            return
        memo = client_config.get("store_memo")
        if memo:
            text = f"INFO TOKO: {memo}"
        else:
            text = self._cfd_info_messages[self._info_index % len(self._cfd_info_messages)].format(
                store=self.store_name
            )
            self._info_index += 1
        self.lbl_info_text.configure(text=text)
        self._info_timer = safe_after(self, 8000, self._update_info_text)

    def _switch_view(self, target_frame):
        """Sembunyikan semua sub-view dan tampilkan target_frame."""
        for frame in (self.view_welcome, self.view_cart, self.view_qris, self.view_success):
            frame.pack_forget()
        target_frame.pack(fill="both", expand=True)

    def show_welcome(self, store_name: Optional[str] = None):
        """Menampilkan layar sambutan standby."""
        if not is_widget_alive(self):
            return
        if store_name:
            self.store_name = store_name
            self.lbl_store_title.configure(text=store_name.upper())
        self.lbl_status_subtitle.configure(text="Selamat Datang", fg=POSNET_YELLOW)
        self.current_state = self.STATE_WELCOME
        self._switch_view(self.view_welcome)

    def update_cart(
        self,
        items: list,
        subtotal: float,
        total_discount: float,
        tax_amount: float,
        grand_total: float,
        cashier_name: str = "",
    ):
        """Update tampilan keranjang belanja secara real-time."""
        if not is_widget_alive(self):
            return
        if self._auto_welcome_timer:
            try:
                self.after_cancel(self._auto_welcome_timer)
            except Exception:
                pass
            self._auto_welcome_timer = None

        if not items:
            self.show_welcome()
            return

        self.current_state = self.STATE_CART
        subtitle = f"Kasir: {cashier_name}" if cashier_name else "Daftar Belanja"
        self.lbl_status_subtitle.configure(text=subtitle, fg=COLOR_CYAN)

        for row in self.tree_cart.get_children():
            self.tree_cart.delete(row)

        for i, item in enumerate(items, start=1):
            name = item.get("name", "-")
            if item.get("promo_tag"):
                name = f"{name} [{item['promo_tag']}]"
            qty = item.get("qty", 1)
            qty_str = f"{qty:g}".replace(".", ",")
            price = item.get("sell_price", 0)
            disc = item.get("discount_amount", 0)
            item_sub = round((qty * price) - disc)

            self.tree_cart.insert(
                "",
                "end",
                values=(
                    i,
                    name,
                    qty_str,
                    f"{price:,.0f}".replace(",", "."),
                    f"{disc:,.0f}".replace(",", "."),
                    f"{item_sub:,.0f}".replace(",", "."),
                ),
                tags=(get_zebra_tag(i - 1),),
            )

        # Update Baris Ringkasan
        self.lbl_subtotal_info.configure(text=f"Subtotal: {format_rupiah(subtotal)}")
        self.lbl_discount_info.configure(text=f"Diskon/Hemat: -{format_rupiah(total_discount)}")
        if float(tax_amount or 0) > 0:
            self.lbl_tax_info.configure(text=f"PPN: {format_rupiah(tax_amount)}")
        else:
            self.lbl_tax_info.configure(text="")
        self.lbl_grand_total.configure(text=format_rupiah(grand_total))

        self._switch_view(self.view_cart)

        # Auto-scroll ke item terbaru di bawah
        children = self.tree_cart.get_children()
        if children:
            self.tree_cart.see(children[-1])

    def _compute_qris_target_px(self) -> int:
        ch = self.content_container.winfo_height()
        cw = self.content_container.winfo_width()
        if ch > 200 and cw > 200:
            return max(360, min(560, ch - 130, cw - 80))
        return 400

    def _on_content_configure(self, _event=None):
        if self.current_state != self.STATE_QRIS or not self._last_qris_payload:
            return
        target_px = self._compute_qris_target_px()
        if abs(target_px - self._last_qris_target_px) >= 40:
            self._render_qris_image()

    def _render_qris_image(self):
        target_px = self._compute_qris_target_px()
        self._last_qris_target_px = target_px
        try:
            img = render_qr_pil_image(self._last_qris_payload, target_px=target_px, border=4, min_box_size=5)
            self._qr_image_ref = ImageTk.PhotoImage(img, master=self)
            self.lbl_qris_image.configure(image=self._qr_image_ref, text="", bg="#FFFFFF")
        except Exception as err:
            logger.error(f"Gagal generate QR image: {err}")
            self.lbl_qris_image.configure(image="", text="[KODE QR TIDAK DAPAT DITAMPILKAN]")

    def show_qris(self, qr_string: str, amount: float, order_id: str = ""):
        """Menampilkan QR Code dinamis berukuran besar untuk scan pembayaran e-wallet / banking."""
        if not is_widget_alive(self):
            return
        self.current_state = self.STATE_QRIS
        self.lbl_status_subtitle.configure(text="Scan QRIS untuk Bayar", fg=POSNET_YELLOW)
        self.lbl_qris_amount.configure(text=f"Total Bayar: {format_rupiah(amount)}")
        self._last_qris_payload = qr_string
        self._render_qris_image()
        self._switch_view(self.view_qris)

    def show_success(
        self,
        grand_total: float,
        cash_paid: float,
        change_amount: float,
        payment_method: str = "CASH",
    ):
        """Menampilkan ucapan terima kasih dan nominal kembalian."""
        if not is_widget_alive(self):
            return
        self.current_state = self.STATE_SUCCESS
        self.lbl_status_subtitle.configure(text="Lunas - Terima Kasih", fg=COLOR_SUCCESS)

        self.lbl_succ_grand_total.configure(text=f"Total Belanja: {format_rupiah(grand_total)}")
        self.lbl_succ_paid.configure(
            text=f"Metode: {payment_method} | Uang Diterima: {format_rupiah(cash_paid)}"
        )
        self.lbl_succ_change.configure(text=format_rupiah(max(0.0, change_amount)))

        # Sembunyikan kotak kembalian jika pembayaran non-tunai atau pas
        if payment_method != "CASH" and change_amount <= 0:
            self.frame_change_box.pack_forget()
        else:
            self.frame_change_box.pack(pady=16, fill="x", padx=64, after=self.lbl_succ_paid)

        self._switch_view(self.view_success)

        # Auto-reset kembali ke layar sambutan setelah 8 detik
        if self._auto_welcome_timer:
            try:
                self.after_cancel(self._auto_welcome_timer)
            except Exception:
                pass
        self._auto_welcome_timer = safe_after(self, 8000, self.show_welcome)

    def _handle_close(self):
        """Handler saat jendela ditutup oleh kasir atau sistem."""
        if self._auto_welcome_timer:
            try:
                self.after_cancel(self._auto_welcome_timer)
            except Exception:
                pass
            self._auto_welcome_timer = None
        if self._info_timer:
            try:
                self.after_cancel(self._info_timer)
            except Exception:
                pass
            self._info_timer = None
        if callable(self.on_close_callback):
            try:
                self.on_close_callback()
            except Exception:
                pass
        self.destroy()

    def close(self):
        """Tutup jendela programmatically."""
        if is_widget_alive(self):
            self._handle_close()
