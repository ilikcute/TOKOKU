import math
import tkinter as tk
from tkinter import messagebox
try:
    import qrcode
except ImportError:
    qrcode = None
from PIL import Image, ImageTk
from app.services.payment_gateway_adapter import build_qris_payload
from desktop.config import client_config
from desktop.styles import (
    BG_INPUT_MUTED,
    BG_MODAL_CANVAS,
    BG_MODAL_CARD,
    BG_STATUS_BAR,
    BG_SURFACE_CARD,
    BORDER_FOCUS,
    COLOR_AMBER,
    COLOR_BLUE,
    COLOR_RED,
    COLOR_SUCCESS,
    FONT_NAME,
    POSNET_GREEN,
    POSNET_GREEN_HOVER,
    POSNET_NAVY,
    POSNET_NAVY_HOVER,
    POSNET_YELLOW,
    TEXT_MUTED,
    TEXT_ON_DARK,
    TEXT_PLACEHOLDER,
    TEXT_PRIMARY,
    TEXT_SLATE_200,
    format_rupiah,
    parse_rupiah_input,
    scale_dpi,
)
from desktop.design_system import FONT_CAPTION, FONT_EMPHASIS, FONT_LABEL, FONT_PAGE_TITLE, FONT_SECTION, auto_wrap_label
from desktop.spacing import SP_0, SP_2, SP_4, SP_6, SP_8, SP_10, SP_16, SP_20
from desktop.views.modal_helper import StandardModal
from desktop.views.button_helper import create_btn_success, UIButton
import logging
logger = logging.getLogger(__name__)


def make_qris_qr_image(amount: float, ref_code: str = "POS-QRIS", size: int = 150, static_qris: str = None):
    """
    Menghasilkan objek ImageTk.PhotoImage QRIS berstandar EMVCo dengan CRC-16 valid
    (konversi QRIS statis toko jika tersedia, atau fallback simulasi valid).
    """
    try:
        clean_ref = "".join(c for c in (ref_code or "POS-01") if c.isalnum())[:16] or "POSQRIS"
        qris_payload = build_qris_payload(
            amount=amount,
            static_qris=static_qris if static_qris is not None else client_config.get("qris_static_payload"),
            merchant_name=client_config.get("store_name") or "TOKOKU RETAIL",
            city="SEMARANG",
            order_id=clean_ref,
        )
        if qrcode is None:
            return None
        qr = qrcode.QRCode(
            version=1,
            error_correction=qrcode.constants.ERROR_CORRECT_M,
            box_size=4,
            border=2
        )
        qr.add_data(qris_payload)
        qr.make(fit=True)
        img = qr.make_image(fill_color="black", back_color="white").convert("RGB")
        img = img.resize((size, size), Image.Resampling.LANCZOS)
        return ImageTk.PhotoImage(img)
    except Exception as e:
        logger.warning(f"[PaymentDialog] Error generating QRIS image: {e}")
        return None


class PaymentDialog(StandardModal):
    def __init__(self, parent, grand_total, on_checkout_callback):
        self.grand_total = grand_total
        self.on_checkout = on_checkout_callback
        self.payment_method = "CASH"

        super().__init__(
            parent,
            title="Pembayaran Kasir POS",
            subtitle="Pilih metode pembayaran (Tunai [F4], Debit [F7], QRIS [F8]) dan konfirmasi pelunasan.",
            width=620,
            height=640,
            icon_symbol="",
            resizable=False
        )

        self._build_ui()
        self._bind_keys()

    def _bind_keys(self):
        self.bind("<F4>", lambda e: (self._select_method("CASH"), "break"))
        self.bind("<F7>", lambda e: (self._select_method("DEBIT"), "break"))
        self.bind("<F8>", lambda e: (self._select_method("QRIS"), "break"))
        self.bind("<Alt-k>", lambda e: (self._select_method("CREDIT"), "break"))
        self.bind("<Alt-K>", lambda e: (self._select_method("CREDIT"), "break"))
        self.bind("<F12>", lambda e: (self._do_submit(), "break"))
        self.bind("<Return>", lambda e: (self._do_submit(), "break"))
        self.bind("<Escape>", lambda e: (self.destroy(), "break"))

    def _build_ui(self):
        # Grand Total Badge on modal header (POS.NET Navy + Yellow)
        tot_badge = tk.Frame(self.header_frame, bg=POSNET_NAVY, padx=SP_16, pady=SP_6, relief="solid", bd=1)
        tot_badge.pack(side="right", padx=(SP_10, SP_0))
        tk.Label(tot_badge, text="TOTAL TAGIHAN", font=(FONT_NAME, 9, "bold"), fg=TEXT_SLATE_200, bg=POSNET_NAVY).pack(anchor="e")
        tk.Label(tot_badge, text=format_rupiah(self.grand_total), font=(FONT_NAME, 14, "bold"), fg=POSNET_YELLOW, bg=POSNET_NAVY).pack(anchor="e")

        # 1. ACTION BUTTON IN BOTTOM BAR
        btn_submit = create_btn_success(
            self.bottom_bar, text="Selesaikan Pembayaran [F12 / Enter]", size="md",
            command=self._do_submit
        )
        btn_submit._normal_bg = POSNET_GREEN
        btn_submit._hover_bg = POSNET_GREEN_HOVER
        btn_submit.configure(bg=POSNET_GREEN, activebackground=POSNET_GREEN_HOVER)
        btn_submit.pack(side="right", padx=(SP_0, SP_8), ipady=scale_dpi(6))

        # 2. MAIN CARD CONTAINER (WHITE CARD ON CANVAS)
        card = tk.Frame(self.card_container, bg=BG_MODAL_CARD, padx=SP_20, pady=SP_16, relief="solid", bd=1)
        card.pack(fill="both", expand=True)

        # Payment Method Tabs
        tk.Label(card, text="PILIH METODE PEMBAYARAN:", font=FONT_LABEL, fg=TEXT_MUTED, bg=BG_SURFACE_CARD).pack(anchor="w", pady=(SP_0, SP_6))

        method_frame = tk.Frame(card, bg=BG_MODAL_CANVAS, padx=SP_6, pady=SP_6, relief="solid", bd=1)
        method_frame.pack(fill="x", pady=(SP_0, SP_10))

        self.method_buttons = {}
        methods = [("Tunai [F4]", "CASH"), ("QRIS [F8]", "QRIS"), ("Debit [F7]", "DEBIT"), ("Kredit [Alt+K]", "CREDIT")]

        for text, key in methods:
            btn = UIButton(
                method_frame, text=text, font=(FONT_NAME, 11, "bold"),
                variant="outline",
                bg=POSNET_NAVY if key == "CASH" else BG_SURFACE_CARD,
                fg=TEXT_ON_DARK if key == "CASH" else TEXT_PRIMARY,
                hover_bg=POSNET_NAVY_HOVER if key == "CASH" else BG_MODAL_CANVAS,
                activebackground=POSNET_NAVY_HOVER, activeforeground=TEXT_ON_DARK,
                relief="flat" if key == "CASH" else "solid", bd=1,
                cursor="hand2", padx=scale_dpi(12), pady=scale_dpi(12),
                command=lambda m=key: self._select_method(m)
            )
            btn.pack(side="left", fill="x", expand=True, padx=SP_4)
            self.method_buttons[key] = btn

        # Container for Dynamic Panels
        self.container_panel = tk.Frame(card, bg=BG_SURFACE_CARD)
        self.container_panel.pack(fill="both", expand=True, pady=(SP_0, SP_6))

        # --- CASH PANEL ---
        self.cash_panel = tk.Frame(self.container_panel, bg=BG_SURFACE_CARD)
        
        tk.Label(self.cash_panel, text="Jumlah Uang Diterima dari Pelanggan (Rp) *:", font=FONT_LABEL, fg=TEXT_MUTED, bg=BG_SURFACE_CARD).pack(anchor="w", pady=(SP_4, SP_4))

        self.ent_pay_amount = tk.Entry(
            self.cash_panel, font=FONT_PAGE_TITLE, bg=BG_INPUT_MUTED, fg=TEXT_PRIMARY,
            relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS
        )
        self.ent_pay_amount.pack(fill="x", pady=(SP_0, SP_8), ipady=6)
        self.ent_pay_amount.insert(0, str(int(self.grand_total)))
        self.ent_pay_amount.bind("<KeyRelease>", lambda e: self._calc_change())

        # Quick Cash Presets
        presets_frame = tk.Frame(self.cash_panel, bg=BG_SURFACE_CARD)
        presets_frame.pack(fill="x", pady=(SP_0, SP_10))

        cash_presets = [("Uang Pas", self.grand_total), ("10.000", 10000), ("20.000", 20000), ("50.000", 50000), ("100.000", 100000), ("200.000", 200000)]
        for i, (label, val) in enumerate(cash_presets):
            btn = UIButton(
                presets_frame, text=label, font=(FONT_NAME, 11, "bold"),
                variant="outline",
                bg=BG_MODAL_CANVAS, fg=TEXT_PRIMARY, hover_bg=BG_STATUS_BAR,
                activebackground=BG_STATUS_BAR, activeforeground=TEXT_PRIMARY,
                relief="solid", bd=1, cursor="hand2", pady=scale_dpi(10),
                command=lambda v=val: self._set_quick_cash(v)
            )
            row, col = divmod(i, 3)
            btn.grid(row=row, column=col, sticky="ew", padx=SP_4, pady=SP_4)
        presets_frame.columnconfigure(0, weight=1)
        presets_frame.columnconfigure(1, weight=1)
        presets_frame.columnconfigure(2, weight=1)

        # Change Display Box
        change_card = tk.Frame(self.cash_panel, bg=BG_MODAL_CANVAS, padx=SP_16, pady=SP_10, relief="solid", bd=1)
        change_card.pack(fill="x", pady=(SP_0, SP_8))

        tk.Label(change_card, text="KEMBALIAN KASIR:", font=FONT_EMPHASIS, fg=TEXT_PLACEHOLDER, bg=BG_MODAL_CANVAS).pack(side="left")
        self.lbl_change = tk.Label(change_card, text="Rp 0", font=(FONT_NAME, 14, "bold"), fg=COLOR_SUCCESS, bg=BG_MODAL_CANVAS)
        self.lbl_change.pack(side="right")

        # --- QRIS PANEL ---
        self.qris_panel = tk.Frame(self.container_panel, bg=BG_INPUT_MUTED, padx=SP_20, pady=SP_16, relief="solid", bd=1)
        tk.Label(self.qris_panel, text="QRIS STANDAR PEMBAYARAN NASIONAL", font=FONT_SECTION, fg=COLOR_BLUE, bg=BG_INPUT_MUTED).pack(pady=(SP_4, SP_4))
        self.lbl_qris_image = tk.Label(self.qris_panel, bg=BG_SURFACE_CARD, relief="solid", bd=1, padx=6, pady=6)
        self.lbl_qris_image.pack(pady=(SP_4, SP_6))
        self._render_qris_barcode(self.grand_total)
        tk.Label(self.qris_panel, text=f"Total Scan QRIS: {format_rupiah(self.grand_total)}", font=FONT_SECTION, fg=TEXT_PRIMARY, bg=BG_INPUT_MUTED).pack()
        lbl_qris_hint = tk.Label(self.qris_panel, text="Pindai menggunakan GoPay, OVO, Dana, ShopeePay, BCA, Livin, dll.", font=FONT_CAPTION, fg=TEXT_PLACEHOLDER, bg=BG_INPUT_MUTED)
        lbl_qris_hint.pack(pady=(SP_4, SP_6))
        auto_wrap_label(lbl_qris_hint)

        tk.Label(self.qris_panel, text="No. Referensi / RRN QRIS (Opsional):", font=FONT_LABEL, fg=TEXT_MUTED, bg=BG_INPUT_MUTED).pack(anchor="w", pady=(SP_6, SP_2))
        self.ent_qris_rrn = tk.Entry(
            self.qris_panel, font=FONT_LABEL, bg=BG_SURFACE_CARD, fg=TEXT_PRIMARY,
            relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS
        )
        self.ent_qris_rrn.pack(fill="x", pady=(SP_0, SP_4), ipady=4)

        # --- EDC PANEL ---
        self.edc_panel = tk.Frame(self.container_panel, bg=BG_INPUT_MUTED, padx=SP_20, pady=SP_20, relief="solid", bd=1)
        self.lbl_edc_title = tk.Label(self.edc_panel, text="PEMBAYARAN KARTU EDC", font=FONT_SECTION, fg=COLOR_BLUE, bg=BG_INPUT_MUTED)
        self.lbl_edc_title.pack(pady=(SP_6, SP_4))
        tk.Label(self.edc_panel, text=f"Nominal Gesek: {format_rupiah(self.grand_total)}", font=(FONT_NAME, 14, "bold"), fg=COLOR_SUCCESS, bg=BG_INPUT_MUTED).pack()
        lbl_edc_hint = tk.Label(self.edc_panel, text="Silakan gesek / tap kartu debit/kredit pelanggan pada mesin EDC kasir.", font=FONT_CAPTION, fg=TEXT_PLACEHOLDER, bg=BG_INPUT_MUTED)
        lbl_edc_hint.pack(pady=(SP_4, SP_6))
        auto_wrap_label(lbl_edc_hint)

        tk.Label(self.edc_panel, text="Kode Approval / No. Referensi EDC (Opsional):", font=FONT_LABEL, fg=TEXT_MUTED, bg=BG_INPUT_MUTED).pack(anchor="w", pady=(SP_6, SP_2))
        self.ent_edc_rrn = tk.Entry(
            self.edc_panel, font=FONT_LABEL, bg=BG_SURFACE_CARD, fg=TEXT_PRIMARY,
            relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS
        )
        self.ent_edc_rrn.pack(fill="x", pady=(SP_0, SP_4), ipady=4)

        # Initial display
        self._select_method("CASH")

        self.ent_pay_amount.focus_set()

    def _select_method(self, method):
        self.payment_method = method
        for key, btn in self.method_buttons.items():
            is_active = (key == method)
            if is_active:
                btn._hover_bg = POSNET_NAVY_HOVER
                btn.configure(
                    bg=POSNET_NAVY, fg=TEXT_ON_DARK, activebackground=POSNET_NAVY_HOVER,
                    activeforeground=TEXT_ON_DARK, relief="flat"
                )
            else:
                btn._hover_bg = BG_MODAL_CANVAS
                btn.configure(
                    bg=BG_SURFACE_CARD, fg=TEXT_PRIMARY, activebackground=BG_MODAL_CANVAS,
                    activeforeground=TEXT_PRIMARY, relief="solid"
                )

        self.cash_panel.pack_forget()
        self.qris_panel.pack_forget()
        self.edc_panel.pack_forget()

        if method == "CASH":
            self.cash_panel.pack(fill="both", expand=True)
            self._calc_change()
            try:
                if self.winfo_exists():
                    self.ent_pay_amount.focus_set()
            except Exception:
                pass
        elif method == "QRIS":
            self.qris_panel.pack(fill="both", expand=True)
        else:
            self.lbl_edc_title.configure(text=f"PEMBAYARAN {method} CARD")
            self.edc_panel.pack(fill="both", expand=True)

    def _render_qris_barcode(self, amount_val: float):
        """Menghasilkan gambar QR Code QRIS Dinamis sesuai nominal tagihan untuk dipindai konsumen."""
        try:
            self._qris_photo = make_qris_qr_image(amount_val, size=165)
            if self._qris_photo:
                self.lbl_qris_image.configure(image=self._qris_photo, text="")
            else:
                self.lbl_qris_image.configure(text="[ QR CODE QRIS SIAP PINDAI ]", font=(FONT_NAME, 11, "bold"), fg=COLOR_AMBER, bg=BG_INPUT_MUTED)
        except Exception:
            self.lbl_qris_image.configure(text="[ QR CODE QRIS SIAP PINDAI ]", font=(FONT_NAME, 11, "bold"), fg=COLOR_AMBER, bg=BG_INPUT_MUTED)

    def _set_quick_cash(self, amount):
        self.ent_pay_amount.delete(0, "end")
        self.ent_pay_amount.insert(0, str(int(amount)))
        self._calc_change()

    def _calc_change(self):
        try:
            raw = self.ent_pay_amount.get().strip()
            pay = parse_rupiah_input(raw) if raw else 0.0
            if not math.isfinite(pay):
                raise ValueError("Nominal tidak valid")
            change = pay - self.grand_total
            if change < 0:
                self.lbl_change.configure(text=f"Kurang: -{format_rupiah(abs(change))}", fg=COLOR_RED)
            else:
                self.lbl_change.configure(text=format_rupiah(change), fg=COLOR_SUCCESS)
        except (ValueError, AttributeError):
            self.lbl_change.configure(text="Rp 0", fg=COLOR_SUCCESS)

    def _do_submit(self):
        pay_amount = self.grand_total
        if self.payment_method == "CASH":
            try:
                raw = self.ent_pay_amount.get().strip()
                pay_amount = parse_rupiah_input(raw) if raw else 0.0
                if not math.isfinite(pay_amount):
                    raise ValueError("Nominal tidak valid")
                if pay_amount < self.grand_total:
                    messagebox.showwarning("Uang Kurang", "Nominal pembayaran yang dimasukkan masih kurang dari total tagihan!", parent=self)
                    return
            except ValueError:
                messagebox.showerror("Error", "Nominal uang tidak valid!", parent=self)
                return

        ref_no = None
        if self.payment_method == "QRIS" and hasattr(self, "ent_qris_rrn"):
            ref_no = self.ent_qris_rrn.get().strip() or None
        elif self.payment_method in ("DEBIT", "CREDIT") and hasattr(self, "ent_edc_rrn"):
            ref_no = self.ent_edc_rrn.get().strip() or None

        cb = self.on_checkout
        method = self.payment_method
        self.close_modal()
        try:
            import inspect
            sig = inspect.signature(cb)
            if "reference_no" in sig.parameters or len(sig.parameters) >= 3:
                cb(method, pay_amount, ref_no)
            else:
                cb(method, pay_amount)
        except Exception:
            cb(method, pay_amount)
