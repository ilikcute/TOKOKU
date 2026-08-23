import tkinter as tk
from tkinter import messagebox
import customtkinter as ctk
from desktop.styles import (
    BG_MAIN, BG_SURFACE, BG_CARD, BG_INPUT, BG_SURFACE_CARD, BG_INPUT_FIELD, BG_INPUT_MUTED,
    TEXT_PRIMARY, TEXT_SECONDARY, TEXT_MUTED, TEXT_PLACEHOLDER, TEXT_ON_DARK,
    BORDER_DEFAULT, BORDER_FOCUS,
    COLOR_BLUE, COLOR_BLUE_HOVER, COLOR_CYAN, COLOR_GREEN, COLOR_GREEN_HOVER, COLOR_YELLOW, COLOR_RED,
    FONT_NAME, FONT_TITLE, FONT_SUBTITLE, FONT_LARGE_TOTAL, FONT_BOLD, FONT_REGULAR, FONT_SMALL, format_rupiah,
    center_window, attach_focus_lifecycle, set_entry_state
)

from desktop.views.button_helper import (
    UIButton, create_btn_primary, create_btn_success, create_btn_danger,
    create_btn_secondary, create_btn_warning, create_btn_outline
)

class PaymentDialog(ctk.CTkToplevel):
    def __init__(self, parent, grand_total, on_checkout_callback):
        super().__init__(parent)
        self.title("Pembayaran Kasir - TOKOKU POS")
        self.resizable(False, False)
        self.configure(fg_color=BG_MAIN)
        self.transient(parent)
        self.grab_set()

        self.grand_total = grand_total
        self.on_checkout = on_checkout_callback
        self.payment_method = "CASH"

        self._build_ui()
        center_window(self, 560, 650, parent)

    def _build_ui(self):
        # Header Total Tagihan Card
        header = ctk.CTkFrame(self, fg_color=BG_SURFACE_CARD, corner_radius=0)
        header.pack(fill="x")

        head_inner = tk.Frame(header, bg=BG_SURFACE_CARD, padx=20, pady=12)
        head_inner.pack(fill="x")

        tk.Label(head_inner, text="TOTAL PEMBAYARAN KASIR", font=(FONT_NAME, 10, "bold"), fg=TEXT_MUTED, bg=BG_SURFACE_CARD).pack(anchor="w")
        self.lbl_grand_total = tk.Label(
            head_inner, text=format_rupiah(self.grand_total),
            font=FONT_LARGE_TOTAL, fg=COLOR_GREEN, bg=BG_SURFACE_CARD
        )
        self.lbl_grand_total.pack(anchor="w", pady=(2, 0))

        content = tk.Frame(self, bg=BG_MAIN, padx=20, pady=15)
        content.pack(fill="both", expand=True)

        # Payment Method Tabs (Segmented Buttons)
        lbl_m = ctk.CTkLabel(content, text="PILIH METODE PEMBAYARAN:", font=(FONT_NAME, 11, "bold"), text_color=TEXT_PRIMARY)
        lbl_m.pack(anchor="w", pady=(0, 6))

        method_frame = tk.Frame(content, bg=BG_SURFACE_CARD, padx=6, pady=6)
        method_frame.pack(fill="x", pady=(0, 15))

        self.method_buttons = {}
        methods = [("💵 Tunai [F4]", "CASH"), ("📱 QRIS [F8]", "QRIS"), ("💳 Debit [F9]", "DEBIT"), ("💳 Kredit", "CREDIT")]

        for text, key in methods:
            btn = UIButton(
                method_frame, text=text, variant="primary" if key == "CASH" else "outline",
                size="md", command=lambda m=key: self._select_method(m)
            )
            btn.pack(side="left", fill="x", expand=True, padx=3, pady=2)
            self.method_buttons[key] = btn

        # Container for Dynamic Panels
        self.container_panel = ctk.CTkFrame(content, fg_color=BG_SURFACE_CARD, corner_radius=12, border_width=1, border_color=BORDER_DEFAULT)
        self.container_panel.pack(fill="both", expand=True, pady=(0, 15))

        # --- CASH PANEL ---
        self.cash_panel = ctk.CTkFrame(self.container_panel, fg_color="transparent")
        
        lbl_cash = ctk.CTkLabel(self.cash_panel, text="Jumlah Uang Diterima dari Pelanggan (Rp) *:", font=(FONT_NAME, 11, "bold"), text_color=TEXT_PRIMARY)
        lbl_cash.pack(anchor="w", padx=15, pady=(15, 6))

        self.ent_pay_amount = ctk.CTkEntry(
            self.cash_panel, font=(FONT_NAME, 18, "bold"), fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY,
            border_color=BORDER_DEFAULT, corner_radius=8, height=44
        )
        self.ent_pay_amount.pack(fill="x", padx=15, pady=(0, 10))
        self.ent_pay_amount.insert(0, str(int(self.grand_total)))
        self.ent_pay_amount.bind("<KeyRelease>", lambda e: self._calc_change())
        attach_focus_lifecycle(self.ent_pay_amount)

        # Quick Cash Presets
        presets_frame = tk.Frame(self.cash_panel, bg=BG_SURFACE_CARD)
        presets_frame.pack(fill="x", padx=15, pady=(0, 12))

        cash_presets = [("Uang Pas", self.grand_total), ("10.000", 10000), ("20.000", 20000), ("50.000", 50000), ("100.000", 100000), ("200.000", 200000)]
        for i, (label, val) in enumerate(cash_presets):
            btn = create_btn_outline(
                presets_frame, text=label, size="sm", command=lambda v=val: self._set_quick_cash(v)
            )
            row, col = divmod(i, 3)
            btn.grid(row=row, column=col, sticky="ew", padx=3, pady=3)
        presets_frame.columnconfigure(0, weight=1)
        presets_frame.columnconfigure(1, weight=1)
        presets_frame.columnconfigure(2, weight=1)

        # Change Display Box
        change_card = ctk.CTkFrame(self.cash_panel, fg_color=BG_INPUT_MUTED, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        change_card.pack(fill="x", padx=15, pady=(0, 15))

        tk.Label(change_card, text="KEMBALIAN:", font=(FONT_NAME, 11, "bold"), fg=TEXT_MUTED, bg=BG_INPUT_MUTED).pack(side="left", padx=15, pady=12)
        self.lbl_change = tk.Label(change_card, text="Rp 0", font=(FONT_NAME, 16, "bold"), fg=COLOR_GREEN, bg=BG_INPUT_MUTED)
        self.lbl_change.pack(side="right", padx=15, pady=12)

        # --- QRIS PANEL ---
        self.qris_panel = ctk.CTkFrame(self.container_panel, fg_color="transparent")
        tk.Label(self.qris_panel, text="📱 QRIS STANDAR PEMBAYARAN NASIONAL", font=(FONT_NAME, 12, "bold"), fg="#3b82f6", bg=BG_SURFACE_CARD).pack(pady=(20, 5))
        tk.Label(self.qris_panel, text="[ SIMULASI QR CODE AKTIF ]", font=(FONT_NAME, 16, "bold"), fg=COLOR_YELLOW, bg=BG_SURFACE_CARD, pady=25).pack()
        tk.Label(self.qris_panel, text=f"Total: {format_rupiah(self.grand_total)}", font=(FONT_NAME, 14, "bold"), fg=TEXT_PRIMARY, bg=BG_SURFACE_CARD).pack()
        tk.Label(self.qris_panel, text="Pindai menggunakan GoPay, OVO, Dana, ShopeePay, BCA, Livin, dll.", font=FONT_SMALL, fg=TEXT_MUTED, bg=BG_SURFACE_CARD).pack(pady=(6, 20))

        # --- EDC PANEL ---
        self.edc_panel = ctk.CTkFrame(self.container_panel, fg_color="transparent")
        self.lbl_edc_title = tk.Label(self.edc_panel, text="💳 PEMBAYARAN KARTU EDC", font=(FONT_NAME, 14, "bold"), fg="#3b82f6", bg=BG_SURFACE_CARD)
        self.lbl_edc_title.pack(pady=(20, 10))
        tk.Label(self.edc_panel, text=f"Nominal Gesek: {format_rupiah(self.grand_total)}", font=(FONT_NAME, 14, "bold"), fg=COLOR_GREEN, bg=BG_SURFACE_CARD).pack()
        tk.Label(self.edc_panel, text="Silakan gesek / tap kartu debit/kredit pelanggan pada mesin EDC kasir.", font=FONT_REGULAR, fg=TEXT_MUTED, bg=BG_SURFACE_CARD).pack(pady=(8, 20))

        # Initial display
        self._select_method("CASH")

        # Footer Actions
        footer = tk.Frame(self, bg=BG_SURFACE_CARD, padx=20, pady=12)
        footer.pack(fill="x", side="bottom")

        btn_cancel = create_btn_secondary(
            footer, text="Batal [Esc]", size="lg", command=self.destroy
        )
        btn_cancel.pack(side="left", padx=(0, 10))

        btn_submit = create_btn_success(
            footer, text="SELESAIKAN PEMBAYARAN [F12 / Enter] ➔", size="lg",
            command=self._do_submit
        )
        btn_submit.pack(side="right", fill="x", expand=True)

        # Hotkeys
        self.bind("<F4>", lambda e: self._select_method("CASH"))
        self.bind("<F8>", lambda e: self._select_method("QRIS"))
        self.bind("<F9>", lambda e: self._select_method("DEBIT"))
        self.bind("<F12>", lambda e: self._do_submit())
        self.bind("<Return>", lambda e: self._do_submit())
        self.bind("<Escape>", lambda e: self.destroy())

        self.ent_pay_amount.focus_set()

    def _select_method(self, method):
        self.payment_method = method
        for key, btn in self.method_buttons.items():
            is_active = (key == method)
            if is_active:
                btn.configure(
                    bg=COLOR_BLUE, fg="#ffffff", activebackground=COLOR_BLUE_HOVER,
                    activeforeground="#ffffff", relief="flat"
                )
                btn._default_bg = COLOR_BLUE
                btn._hover_bg = COLOR_BLUE_HOVER
            else:
                btn.configure(
                    bg="#ffffff", fg=TEXT_PRIMARY, activebackground="#f1f5f9",
                    activeforeground=TEXT_PRIMARY, relief="solid"
                )
                btn._default_bg = "#ffffff"
                btn._hover_bg = "#f1f5f9"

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
            self.lbl_edc_title.configure(text=f"💳 PEMBAYARAN {method} CARD")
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
                self.lbl_change.configure(text=format_rupiah(change), fg=COLOR_GREEN)
        except (ValueError, AttributeError):
            self.lbl_change.configure(text="Rp 0", fg=COLOR_GREEN)

    def _do_submit(self):
        pay_amount = self.grand_total
        if self.payment_method == "CASH":
            try:
                pay_amount = float(self.ent_pay_amount.get().strip() or "0")
                if pay_amount < self.grand_total:
                    messagebox.showwarning("Uang Kurang", "Nominal pembayaran yang dimasukkan masih kurang dari total tagihan!", parent=self)
                    return
            except ValueError:
                messagebox.showerror("Error", "Nominal uang tidak valid!", parent=self)
                return

        cb = self.on_checkout
        method = self.payment_method
        self.destroy()
        cb(method, pay_amount)

FONT_NAME = "Segoe UI"
