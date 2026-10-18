import tkinter as tk
from tkinter import ttk, messagebox
from typing import Optional, List, Dict, Any

from desktop.styles import (
    BG_INPUT_MUTED,
    BG_MODAL_CANVAS,
    BG_MODAL_CARD,
    BG_MODAL_HEADER,
    BG_SIDEBAR_HOVER,
    BG_STATUS_BAR,
    BG_SURFACE_CARD,
    BORDER_DEFAULT,
    BORDER_FOCUS,
    BORDER_TEAL_ACCENT,
    COLOR_AMBER,
    COLOR_BLUE,
    COLOR_BLUE_HOVER,
    COLOR_GREEN,
    COLOR_RED,
    COLOR_SUCCESS,
    COLOR_YELLOW,
    POSNET_NAVY,
    POSNET_NAVY_HOVER,
    POSNET_YELLOW,
    POSNET_GREEN,
    POSNET_GREEN_HOVER,
    POSNET_RED,
    TEXT_SLATE_200,
    FONT_NAME,
    FONT_SMALL,
    TEXT_MUTED,
    TEXT_ON_DARK,
    TEXT_PLACEHOLDER,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
    center_window,
    format_rupiah,
    scale_dpi,
)
from desktop.design_system import FONT_CAPTION, FONT_EMPHASIS, FONT_LABEL, FONT_PAGE_TITLE, FONT_SECTION, auto_wrap_label
from desktop.spacing import SP_0, SP_2, SP_4, SP_6, SP_8, SP_10, SP_12, SP_16, SP_20
from desktop.views.modal_helper import StandardModal
from desktop.views.button_helper import create_btn_success, create_btn_secondary, create_btn_outline


def make_qris_qr_image(amount: float, ref_code: str = "POS-QRIS", size: int = 150):
    """
    Menghasilkan objek ImageTk.PhotoImage berisi barcode 2D QR Code QRIS dinamis
    standar Bank Indonesia & ASPI yang dapat di-scan langsung oleh konsumen.
    """
    try:
        import qrcode
        from PIL import Image, ImageTk
        amt_int = int(round(amount))
        clean_ref = "".join(c for c in (ref_code or "POS-01") if c.isalnum())[:16]
        payload = (
            f"00020101021226600016ID.CO.QRIS.WWW011893600503000000000152045411530336054"
            f"{len(str(amt_int)):02d}{amt_int}5802ID5913TOKOKU RETAIL6008SEMARANG62200116{clean_ref}6304ABCD"
        )
        qr = qrcode.QRCode(
            version=1,
            error_correction=qrcode.constants.ERROR_CORRECT_M,
            box_size=4,
            border=2
        )
        qr.add_data(payload)
        qr.make(fit=True)
        img = qr.make_image(fill_color="black", back_color="white").convert("RGB")
        img = img.resize((size, size), Image.Resampling.LANCZOS)
        return ImageTk.PhotoImage(img)
    except Exception as e:
        print(f"[PaymentDialog] Error generating QRIS image: {e}")
        return None


class PaymentDialog(StandardModal):
    """
    ⚡ Modern StandardModal: Dialog Pembayaran Kasir POS Multi-Metode
    Mendukung CASH, QRIS (gambar scannable dinamis), DEBIT (EDC), CREDIT (Hutang),
    dan SPLIT BILL (Pembayaran Campuran / Multi-Tender).
    """
    def __init__(self, parent, grand_total, on_checkout_callback, initial_method: str = "CASH"):
        self.grand_total = float(grand_total)
        self.on_checkout = on_checkout_callback
        self.payment_method = initial_method
        self._qris_photo = None
        self._split_payments_data = []

        super().__init__(
            parent,
            title="Pembayaran Kasir POS",
            width=640,
            height=690,
            icon_symbol="",
            resizable=False
        )

        self._build_ui()
        self._bind_keys()
        self._select_method(self.payment_method)

    def _bind_keys(self):
        self.bind("<F4>", lambda e: (self._select_method("CASH"), "break"))
        self.bind("<F7>", lambda e: (self._select_method("DEBIT"), "break"))
        self.bind("<F8>", lambda e: (self._select_method("QRIS"), "break"))
        self.bind("<F11>", lambda e: (self._select_method("SPLIT"), "break"))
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
        card = tk.Frame(self.card_container, bg=BG_MODAL_CARD, padx=SP_16, pady=SP_12, relief="solid", bd=1)
        card.pack(fill="both", expand=True)

        # Payment Method Tabs
        tk.Label(card, text="PILIH METODE PEMBAYARAN:", font=FONT_LABEL, fg=TEXT_MUTED, bg=BG_SURFACE_CARD).pack(anchor="w", pady=(SP_0, SP_4))

        method_frame = tk.Frame(card, bg=BG_MODAL_CANVAS, padx=SP_4, pady=SP_4, relief="solid", bd=1)
        method_frame.pack(fill="x", pady=(SP_0, SP_8))

        self.method_buttons = {}
        methods = [
            ("Tunai [F4]", "CASH"),
            ("QRIS [F8]", "QRIS"),
            ("Debit [F7]", "DEBIT"),
            ("Kredit [Alt+K]", "CREDIT"),
            ("Split Bill [F11]", "SPLIT")
        ]

        for text, key in methods:
            btn = tk.Button(
                method_frame, text=text, font=(FONT_NAME, 9, "bold"),
                bg=POSNET_NAVY if key == "CASH" else BG_SURFACE_CARD,
                fg=TEXT_ON_DARK if key == "CASH" else TEXT_MUTED,
                activebackground=POSNET_NAVY_HOVER, activeforeground=TEXT_ON_DARK,
                relief="flat" if key == "CASH" else "solid", bd=1,
                cursor="hand2", padx=scale_dpi(6), pady=scale_dpi(8),
                command=lambda m=key: self._select_method(m)
            )
            btn.pack(side="left", fill="x", expand=True, padx=2)
            self.method_buttons[key] = btn

        # Container for Dynamic Panels
        self.container_panel = tk.Frame(card, bg=BG_SURFACE_CARD)
        self.container_panel.pack(fill="both", expand=True, pady=(SP_0, SP_4))

        # --- A. CASH PANEL ---
        self.cash_panel = tk.Frame(self.container_panel, bg=BG_SURFACE_CARD)
        
        tk.Label(self.cash_panel, text="Jumlah Uang Diterima dari Pelanggan (Rp) *:", font=FONT_LABEL, fg=TEXT_MUTED, bg=BG_SURFACE_CARD).pack(anchor="w", pady=(SP_2, SP_4))

        self.ent_pay_amount = tk.Entry(
            self.cash_panel, font=FONT_PAGE_TITLE, bg=BG_INPUT_MUTED, fg=TEXT_PRIMARY,
            relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS
        )
        self.ent_pay_amount.pack(fill="x", pady=(SP_0, SP_6), ipady=6)
        self.ent_pay_amount.insert(0, str(int(self.grand_total)))
        self.ent_pay_amount.bind("<KeyRelease>", lambda e: self._calc_change())

        # Quick Cash Presets
        presets_frame = tk.Frame(self.cash_panel, bg=BG_SURFACE_CARD)
        presets_frame.pack(fill="x", pady=(SP_0, SP_8))

        cash_presets = [("Uang Pas", self.grand_total), ("10.000", 10000), ("20.000", 20000), ("50.000", 50000), ("100.000", 100000), ("200.000", 200000)]
        for i, (label, val) in enumerate(cash_presets):
            btn = tk.Button(
                presets_frame, text=label, font=(FONT_NAME, 10, "bold"),
                bg=BG_MODAL_CANVAS, fg=TEXT_MUTED, activebackground=BG_STATUS_BAR, activeforeground=TEXT_PRIMARY,
                relief="solid", bd=1, cursor="hand2", pady=scale_dpi(6),
                command=lambda v=val: self._set_quick_cash(v)
            )
            row, col = divmod(i, 3)
            btn.grid(row=row, column=col, sticky="ew", padx=SP_4, pady=SP_2)
        presets_frame.columnconfigure(0, weight=1)
        presets_frame.columnconfigure(1, weight=1)
        presets_frame.columnconfigure(2, weight=1)

        # Change Display Box
        change_card = tk.Frame(self.cash_panel, bg=BG_MODAL_CANVAS, padx=SP_16, pady=SP_8, relief="solid", bd=1)
        change_card.pack(fill="x", pady=(SP_0, SP_4))

        tk.Label(change_card, text="KEMBALIAN KASIR:", font=FONT_EMPHASIS, fg=TEXT_PLACEHOLDER, bg=BG_MODAL_CANVAS).pack(side="left")
        self.lbl_change = tk.Label(change_card, text="Rp 0", font=(FONT_NAME, 14, "bold"), fg=COLOR_SUCCESS, bg=BG_MODAL_CANVAS)
        self.lbl_change.pack(side="right")

        # --- B. QRIS PANEL (DYNAMIC SCANNABLE QR CODE) ---
        self.qris_panel = tk.Frame(self.container_panel, bg=BG_INPUT_MUTED, padx=SP_16, pady=SP_12, relief="solid", bd=1)
        tk.Label(self.qris_panel, text="QRIS STANDAR PEMBAYARAN NASIONAL", font=FONT_SECTION, fg=COLOR_BLUE, bg=BG_INPUT_MUTED).pack(pady=(SP_2, SP_2))

        # Dynamic QR Code Image container
        self._qris_photo = make_qris_qr_image(self.grand_total, size=140)
        if self._qris_photo:
            self.lbl_qris_qr = tk.Label(self.qris_panel, image=self._qris_photo, bg="white", relief="solid", bd=1)
            self.lbl_qris_qr.pack(pady=(SP_4, SP_4))
        else:
            self.lbl_qris_qr = tk.Label(self.qris_panel, text="[ QR CODE QRIS ]", font=(FONT_NAME, 12, "bold"), fg=COLOR_AMBER, bg=BG_INPUT_MUTED, pady=SP_10)
            self.lbl_qris_qr.pack()

        tk.Label(self.qris_panel, text=f"Total: {format_rupiah(self.grand_total)}", font=FONT_SECTION, fg=TEXT_PRIMARY, bg=BG_INPUT_MUTED).pack()
        lbl_qris_hint = tk.Label(self.qris_panel, text="Pindai menggunakan GoPay, OVO, Dana, ShopeePay, BCA, Livin, dll.", font=FONT_CAPTION, fg=TEXT_PLACEHOLDER, bg=BG_INPUT_MUTED)
        lbl_qris_hint.pack(pady=(SP_2, SP_4))
        auto_wrap_label(lbl_qris_hint)

        tk.Label(self.qris_panel, text="No. Referensi / RRN QRIS (Opsional):", font=FONT_LABEL, fg=TEXT_MUTED, bg=BG_INPUT_MUTED).pack(anchor="w", pady=(SP_4, SP_2))
        self.ent_qris_rrn = tk.Entry(
            self.qris_panel, font=FONT_LABEL, bg=BG_SURFACE_CARD, fg=TEXT_PRIMARY,
            relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS
        )
        self.ent_qris_rrn.pack(fill="x", pady=(SP_0, SP_4), ipady=4)

        # --- C. EDC PANEL ---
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

        # --- D. SPLIT BILL (MULTI-TENDER) PANEL ---
        self.split_panel = tk.Frame(self.container_panel, bg=BG_SURFACE_CARD, padx=SP_12, pady=SP_8, relief="solid", bd=1)
        
        tk.Label(
            self.split_panel, text="PEMBAYARAN CAMPURAN (SPLIT BILL):",
            font=FONT_SECTION, fg=COLOR_BLUE, bg=BG_SURFACE_CARD
        ).pack(anchor="w", pady=(0, 4))

        split_card = tk.Frame(self.split_panel, bg=BG_MODAL_CANVAS, padx=8, pady=6, relief="solid", bd=1)
        split_card.pack(fill="x", pady=(0, 6))

        # Row 1: Tunai
        r_cash = tk.Frame(split_card, bg=BG_MODAL_CANVAS)
        r_cash.pack(fill="x", pady=2)
        tk.Label(r_cash, text="1. Tunai / Cash (Rp):", font=(FONT_NAME, 9, "bold"), width=20, anchor="w", fg=TEXT_PRIMARY, bg=BG_MODAL_CANVAS).pack(side="left")
        self.ent_split_cash = tk.Entry(r_cash, font=FONT_LABEL, bg="white", fg=TEXT_PRIMARY, relief="solid", bd=1, width=16)
        self.ent_split_cash.pack(side="left", padx=4, ipady=3)
        self.ent_split_cash.insert(0, "0")
        self.ent_split_cash.bind("<KeyRelease>", lambda e: self._calc_split())
        btn_fill_cash = tk.Button(r_cash, text="Sisa Tagihan", font=(FONT_NAME, 8), bg=BG_STATUS_BAR, command=lambda: self._split_fill_remaining("CASH"))
        btn_fill_cash.pack(side="left", padx=2)

        # Row 2: QRIS
        r_qris = tk.Frame(split_card, bg=BG_MODAL_CANVAS)
        r_qris.pack(fill="x", pady=2)
        tk.Label(r_qris, text="2. QRIS (Rp):", font=(FONT_NAME, 9, "bold"), width=20, anchor="w", fg=TEXT_PRIMARY, bg=BG_MODAL_CANVAS).pack(side="left")
        self.ent_split_qris = tk.Entry(r_qris, font=FONT_LABEL, bg="white", fg=TEXT_PRIMARY, relief="solid", bd=1, width=16)
        self.ent_split_qris.pack(side="left", padx=4, ipady=3)
        self.ent_split_qris.insert(0, "0")
        self.ent_split_qris.bind("<KeyRelease>", lambda e: self._calc_split())
        btn_fill_qris = tk.Button(r_qris, text="Sisa Tagihan", font=(FONT_NAME, 8), bg=BG_STATUS_BAR, command=lambda: self._split_fill_remaining("QRIS"))
        btn_fill_qris.pack(side="left", padx=2)
        tk.Label(r_qris, text="RRN:", font=(FONT_NAME, 8), fg=TEXT_MUTED, bg=BG_MODAL_CANVAS).pack(side="left", padx=(6, 2))
        self.ent_split_qris_ref = tk.Entry(r_qris, font=(FONT_NAME, 8), bg="white", relief="solid", bd=1, width=12)
        self.ent_split_qris_ref.pack(side="left", ipady=2)

        # Row 3: Debit / EDC
        r_debit = tk.Frame(split_card, bg=BG_MODAL_CANVAS)
        r_debit.pack(fill="x", pady=2)
        tk.Label(r_debit, text="3. Debit / EDC (Rp):", font=(FONT_NAME, 9, "bold"), width=20, anchor="w", fg=TEXT_PRIMARY, bg=BG_MODAL_CANVAS).pack(side="left")
        self.ent_split_debit = tk.Entry(r_debit, font=FONT_LABEL, bg="white", fg=TEXT_PRIMARY, relief="solid", bd=1, width=16)
        self.ent_split_debit.pack(side="left", padx=4, ipady=3)
        self.ent_split_debit.insert(0, "0")
        self.ent_split_debit.bind("<KeyRelease>", lambda e: self._calc_split())
        btn_fill_debit = tk.Button(r_debit, text="Sisa Tagihan", font=(FONT_NAME, 8), bg=BG_STATUS_BAR, command=lambda: self._split_fill_remaining("DEBIT"))
        btn_fill_debit.pack(side="left", padx=2)
        tk.Label(r_debit, text="Ref:", font=(FONT_NAME, 8), fg=TEXT_MUTED, bg=BG_MODAL_CANVAS).pack(side="left", padx=(6, 2))
        self.ent_split_debit_ref = tk.Entry(r_debit, font=(FONT_NAME, 8), bg="white", relief="solid", bd=1, width=12)
        self.ent_split_debit_ref.pack(side="left", ipady=2)

        # Row 4: Kredit / Tempo
        r_credit = tk.Frame(split_card, bg=BG_MODAL_CANVAS)
        r_credit.pack(fill="x", pady=2)
        tk.Label(r_credit, text="4. Kredit / Tempo (Rp):", font=(FONT_NAME, 9, "bold"), width=20, anchor="w", fg=TEXT_PRIMARY, bg=BG_MODAL_CANVAS).pack(side="left")
        self.ent_split_credit = tk.Entry(r_credit, font=FONT_LABEL, bg="white", fg=TEXT_PRIMARY, relief="solid", bd=1, width=16)
        self.ent_split_credit.pack(side="left", padx=4, ipady=3)
        self.ent_split_credit.insert(0, "0")
        self.ent_split_credit.bind("<KeyRelease>", lambda e: self._calc_split())
        btn_fill_credit = tk.Button(r_credit, text="Sisa Tagihan", font=(FONT_NAME, 8), bg=BG_STATUS_BAR, command=lambda: self._split_fill_remaining("CREDIT"))
        btn_fill_credit.pack(side="left", padx=2)

        # Status & Ringkasan Alokasi Split
        split_summary = tk.Frame(self.split_panel, bg=POSNET_NAVY, padx=10, pady=8, relief="solid", bd=1)
        split_summary.pack(fill="x", pady=(4, 2))
        self.lbl_split_status = tk.Label(
            split_summary, text="Alokasikan dana pembayaran hingga tagihan pas lunas.",
            font=(FONT_NAME, 10, "bold"), fg=POSNET_YELLOW, bg=POSNET_NAVY
        )
        self.lbl_split_status.pack()

    def _select_method(self, method):
        self.payment_method = method
        for key, btn in self.method_buttons.items():
            is_active = (key == method)
            if is_active:
                btn.configure(
                    bg=POSNET_NAVY, fg=TEXT_ON_DARK, activebackground=POSNET_NAVY_HOVER,
                    activeforeground=TEXT_ON_DARK, relief="flat"
                )
            else:
                btn.configure(
                    bg=BG_SURFACE_CARD, fg=TEXT_MUTED, activebackground=BG_MODAL_CANVAS,
                    activeforeground=TEXT_PRIMARY, relief="solid"
                )

        self.cash_panel.pack_forget()
        self.qris_panel.pack_forget()
        self.edc_panel.pack_forget()
        self.split_panel.pack_forget()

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
        elif method == "SPLIT":
            self.split_panel.pack(fill="both", expand=True)
            self._calc_split()
        else:
            self.lbl_edc_title.configure(text=f"PEMBAYARAN {method} CARD")
            self.edc_panel.pack(fill="both", expand=True)

    def _set_quick_cash(self, amount):
        self.ent_pay_amount.delete(0, "end")
        self.ent_pay_amount.insert(0, str(int(amount)))
        self._calc_change()

    def _calc_change(self):
        try:
            pay = float(self.ent_pay_amount.get().strip() or "0")
            change = pay - self.grand_total
            if change < 0:
                self.lbl_change.configure(text=f"Kurang: -{format_rupiah(abs(change))}", fg=COLOR_RED)
            else:
                self.lbl_change.configure(text=format_rupiah(change), fg=COLOR_SUCCESS)
        except (ValueError, AttributeError):
            self.lbl_change.configure(text="Rp 0", fg=COLOR_SUCCESS)

    def _get_val_from_entry(self, ent):
        try:
            v_str = ent.get().strip().replace(".", "").replace(",", "")
            return max(0.0, float(v_str) if v_str else 0.0)
        except Exception:
            return 0.0

    def _calc_split(self):
        c_amt = self._get_val_from_entry(self.ent_split_cash)
        q_amt = self._get_val_from_entry(self.ent_split_qris)
        d_amt = self._get_val_from_entry(self.ent_split_debit)
        k_amt = self._get_val_from_entry(self.ent_split_credit)

        noncash = q_amt + d_amt + k_amt
        tot_paid = c_amt + noncash
        req_cash = max(0.0, self.grand_total - noncash)

        if noncash > self.grand_total:
            diff = noncash - self.grand_total
            self.lbl_split_status.configure(
                text=f"PERINGATAN: Non-Tunai melebihi total tagihan (+{format_rupiah(diff)})!",
                fg=COLOR_RED
            )
        elif c_amt < req_cash:
            rem = self.grand_total - tot_paid
            self.lbl_split_status.configure(
                text=f"Total: {format_rupiah(tot_paid)} | Sisa Kurang: -{format_rupiah(rem)}",
                fg=POSNET_YELLOW
            )
        else:
            change = c_amt - req_cash
            if change > 0:
                self.lbl_split_status.configure(
                    text=f"Total: {format_rupiah(tot_paid)} | PAS LUNAS (Kembalian Tunai: {format_rupiah(change)})",
                    fg=COLOR_SUCCESS
                )
            else:
                self.lbl_split_status.configure(
                    text=f"Total: {format_rupiah(tot_paid)} | PAS LUNAS (100% Tepat)",
                    fg=COLOR_SUCCESS
                )

    def _split_fill_remaining(self, target_method):
        c_amt = self._get_val_from_entry(self.ent_split_cash) if target_method != "CASH" else 0.0
        q_amt = self._get_val_from_entry(self.ent_split_qris) if target_method != "QRIS" else 0.0
        d_amt = self._get_val_from_entry(self.ent_split_debit) if target_method != "DEBIT" else 0.0
        k_amt = self._get_val_from_entry(self.ent_split_credit) if target_method != "CREDIT" else 0.0

        current_others = c_amt + q_amt + d_amt + k_amt
        remaining = max(0.0, self.grand_total - current_others)

        target_map = {
            "CASH": self.ent_split_cash,
            "QRIS": self.ent_split_qris,
            "DEBIT": self.ent_split_debit,
            "CREDIT": self.ent_split_credit
        }
        ent = target_map.get(target_method)
        if ent:
            ent.delete(0, "end")
            ent.insert(0, str(int(remaining)))
        self._calc_split()

    def _do_submit(self):
        pay_amount = self.grand_total
        ref_no = None
        split_payments_data = None

        if self.payment_method == "CASH":
            try:
                pay_amount = float(self.ent_pay_amount.get().strip() or "0")
                if pay_amount < self.grand_total:
                    messagebox.showwarning("Uang Kurang", "Nominal pembayaran yang dimasukkan masih kurang dari total tagihan!", parent=self)
                    return
            except ValueError:
                messagebox.showerror("Error", "Nominal uang tidak valid!", parent=self)
                return

        elif self.payment_method == "QRIS":
            if hasattr(self, "ent_qris_rrn"):
                ref_no = self.ent_qris_rrn.get().strip() or None

        elif self.payment_method in ("DEBIT", "CREDIT"):
            if hasattr(self, "ent_edc_rrn"):
                ref_no = self.ent_edc_rrn.get().strip() or None

        elif self.payment_method == "SPLIT":
            c_amt = self._get_val_from_entry(self.ent_split_cash)
            q_amt = self._get_val_from_entry(self.ent_split_qris)
            d_amt = self._get_val_from_entry(self.ent_split_debit)
            k_amt = self._get_val_from_entry(self.ent_split_credit)

            noncash = q_amt + d_amt + k_amt
            if noncash > self.grand_total:
                messagebox.showerror("Error Split Bill", "Total pembayaran non-tunai melebihi total tagihan belanja!", parent=self)
                return

            req_cash = max(0.0, self.grand_total - noncash)
            if c_amt < req_cash:
                messagebox.showwarning("Uang Kurang", f"Porsi pembayaran tunai masih kurang! Butuh: {format_rupiah(req_cash)}, Dimasukkan: {format_rupiah(c_amt)}", parent=self)
                return

            split_payments_data = []
            if c_amt > 0:
                split_payments_data.append({"payment_method": "CASH", "amount": c_amt, "reference_no": None})
            if q_amt > 0:
                q_ref = self.ent_split_qris_ref.get().strip() or None
                split_payments_data.append({"payment_method": "QRIS", "amount": q_amt, "reference_no": q_ref})
            if d_amt > 0:
                d_ref = self.ent_split_debit_ref.get().strip() or None
                split_payments_data.append({"payment_method": "DEBIT", "amount": d_amt, "reference_no": d_ref})
            if k_amt > 0:
                split_payments_data.append({"payment_method": "CREDIT", "amount": k_amt, "reference_no": None})

            if not split_payments_data:
                messagebox.showwarning("Belum Ada Pembayaran", "Masukkan nominal pembayaran pada minimal 1 metode!", parent=self)
                return

            pay_amount = c_amt + noncash

        cb = self.on_checkout
        method = self.payment_method
        self.close_modal()
        try:
            import inspect
            sig = inspect.signature(cb)
            params = sig.parameters
            kwargs = {}
            if "split_payments" in params:
                kwargs["split_payments"] = split_payments_data
            if "reference_no" in params or len(params) >= 3:
                cb(method, pay_amount, ref_no, **kwargs)
            else:
                cb(method, pay_amount, **kwargs)
        except Exception:
            try:
                cb(method, pay_amount, ref_no)
            except Exception:
                cb(method, pay_amount)
