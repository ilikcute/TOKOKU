import tkinter as tk
from tkinter import ttk, messagebox
from desktop.styles import (
    TEXT_PRIMARY, TEXT_SECONDARY, TEXT_MUTED,
    COLOR_BLUE, COLOR_BLUE_HOVER, COLOR_GREEN, COLOR_RED, COLOR_YELLOW,
    FONT_NAME, format_rupiah, center_window
)

class PaymentDialog(tk.Toplevel):
    def __init__(self, parent, grand_total, on_checkout_callback):
        super().__init__(parent)
        self.title("Pembayaran Kasir - TOKOKU POS")
        self.geometry("600x640")
        self.resizable(False, False)
        self.configure(bg="#009688")
        self.transient(parent)
        self.grab_set()

        self.grand_total = grand_total
        self.on_checkout = on_checkout_callback
        self.payment_method = "CASH"

        self._build_ui()
        center_window(self, 600, 640, parent)

    def _build_ui(self):
        # 1. HEADER (DEEP TEAL WITH BADGE & GRAND TOTAL)
        header = tk.Frame(self, bg="#004d40", height=70, padx=20, pady=10)
        header.pack(fill="x", side="top")

        lbl_badge = tk.Label(
            header, text="💳", font=(FONT_NAME, 18),
            bg="#00b4d8", fg="#004d40", width=2, height=1, relief="solid", bd=1
        )
        lbl_badge.pack(side="left", padx=(0, 14))

        title_box = tk.Frame(header, bg="#004d40")
        title_box.pack(side="left", fill="y")

        tk.Label(
            title_box, text="Pembayaran Kasir POS",
            font=(FONT_NAME, 15, "bold"), fg="#38bdf8", bg="#004d40"
        ).pack(anchor="w")

        tk.Label(
            title_box, text="Pilih Cara Bayar & Selesaikan Pembayaran Transaksi Pelanggan",
            font=(FONT_NAME, 9), fg="#94a3b8", bg="#004d40"
        ).pack(anchor="w")

        # Grand Total Badge on top-right
        tot_badge = tk.Frame(header, bg="#0f766e", padx=14, pady=6, relief="solid", bd=1)
        tot_badge.pack(side="right", padx=(10, 0))
        tk.Label(tot_badge, text="TOTAL TAGIHAN", font=(FONT_NAME, 8, "bold"), fg="#99f6e4", bg="#0f766e").pack(anchor="e")
        tk.Label(tot_badge, text=format_rupiah(self.grand_total), font=(FONT_NAME, 14, "bold"), fg="#ffffff", bg="#0f766e").pack(anchor="e")

        # 2. MAIN CARD CONTAINER (WHITE CARD ON TEAL BACKGROUND)
        card = tk.Frame(self, bg="#ffffff", padx=20, pady=14, relief="solid", bd=1)
        card.pack(fill="both", expand=True, padx=16, pady=(12, 10))

        # Payment Method Tabs
        tk.Label(card, text="PILIH METODE PEMBAYARAN:", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#ffffff").pack(anchor="w", pady=(0, 6))

        method_frame = tk.Frame(card, bg="#f1f5f9", padx=6, pady=6, relief="solid", bd=1)
        method_frame.pack(fill="x", pady=(0, 10))

        self.method_buttons = {}
        methods = [("💵 Tunai [F4]", "CASH"), ("📱 QRIS [F8]", "QRIS"), ("💳 Debit [F9]", "DEBIT"), ("💳 Kredit", "CREDIT")]

        for text, key in methods:
            btn = tk.Button(
                method_frame, text=text, font=(FONT_NAME, 9, "bold"),
                bg="#0284c7" if key == "CASH" else "#ffffff",
                fg="#ffffff" if key == "CASH" else "#334155",
                activebackground="#0369a1", activeforeground="#ffffff",
                relief="flat" if key == "CASH" else "solid", bd=1,
                cursor="hand2", padx=10, pady=5,
                command=lambda m=key: self._select_method(m)
            )
            btn.pack(side="left", fill="x", expand=True, padx=3)
            self.method_buttons[key] = btn

        # Container for Dynamic Panels
        self.container_panel = tk.Frame(card, bg="#ffffff")
        self.container_panel.pack(fill="both", expand=True, pady=(0, 6))

        # --- CASH PANEL ---
        self.cash_panel = tk.Frame(self.container_panel, bg="#ffffff")
        
        tk.Label(self.cash_panel, text="Jumlah Uang Diterima dari Pelanggan (Rp) *:", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#ffffff").pack(anchor="w", pady=(4, 4))

        self.ent_pay_amount = tk.Entry(
            self.cash_panel, font=(FONT_NAME, 16, "bold"), bg="#f8fafc", fg="#0f172a",
            relief="solid", bd=1, highlightthickness=1, highlightcolor="#0284c7"
        )
        self.ent_pay_amount.pack(fill="x", pady=(0, 8), ipady=6)
        self.ent_pay_amount.insert(0, str(int(self.grand_total)))
        self.ent_pay_amount.bind("<KeyRelease>", lambda e: self._calc_change())

        # Quick Cash Presets
        presets_frame = tk.Frame(self.cash_panel, bg="#ffffff")
        presets_frame.pack(fill="x", pady=(0, 10))

        cash_presets = [("Uang Pas", self.grand_total), ("10.000", 10000), ("20.000", 20000), ("50.000", 50000), ("100.000", 100000), ("200.000", 200000)]
        for i, (label, val) in enumerate(cash_presets):
            btn = tk.Button(
                presets_frame, text=label, font=(FONT_NAME, 9, "bold"),
                bg="#f1f5f9", fg="#334155", activebackground="#e2e8f0", activeforeground="#0f172a",
                relief="solid", bd=1, cursor="hand2", pady=4,
                command=lambda v=val: self._set_quick_cash(v)
            )
            row, col = divmod(i, 3)
            btn.grid(row=row, column=col, sticky="ew", padx=3, pady=3)
        presets_frame.columnconfigure(0, weight=1)
        presets_frame.columnconfigure(1, weight=1)
        presets_frame.columnconfigure(2, weight=1)

        # Change Display Box
        change_card = tk.Frame(self.cash_panel, bg="#f1f5f9", padx=14, pady=10, relief="solid", bd=1)
        change_card.pack(fill="x", pady=(0, 8))

        tk.Label(change_card, text="KEMBALIAN KASIR:", font=(FONT_NAME, 10, "bold"), fg="#64748b", bg="#f1f5f9").pack(side="left")
        self.lbl_change = tk.Label(change_card, text="Rp 0", font=(FONT_NAME, 15, "bold"), fg="#059669", bg="#f1f5f9")
        self.lbl_change.pack(side="right")

        # --- QRIS PANEL ---
        self.qris_panel = tk.Frame(self.container_panel, bg="#f8fafc", padx=20, pady=20, relief="solid", bd=1)
        tk.Label(self.qris_panel, text="📱 QRIS STANDAR PEMBAYARAN NASIONAL", font=(FONT_NAME, 12, "bold"), fg="#0284c7", bg="#f8fafc").pack(pady=(10, 5))
        tk.Label(self.qris_panel, text="[ SIMULASI QR CODE AKTIF ]", font=(FONT_NAME, 15, "bold"), fg="#d97706", bg="#f8fafc", pady=15).pack()
        tk.Label(self.qris_panel, text=f"Total: {format_rupiah(self.grand_total)}", font=(FONT_NAME, 13, "bold"), fg="#0f172a", bg="#f8fafc").pack()
        tk.Label(self.qris_panel, text="Pindai menggunakan GoPay, OVO, Dana, ShopeePay, BCA, Livin, dll.", font=(FONT_NAME, 9), fg="#64748b", bg="#f8fafc").pack(pady=(4, 10))

        # --- EDC PANEL ---
        self.edc_panel = tk.Frame(self.container_panel, bg="#f8fafc", padx=20, pady=20, relief="solid", bd=1)
        self.lbl_edc_title = tk.Label(self.edc_panel, text="💳 PEMBAYARAN KARTU EDC", font=(FONT_NAME, 13, "bold"), fg="#0284c7", bg="#f8fafc")
        self.lbl_edc_title.pack(pady=(10, 8))
        tk.Label(self.edc_panel, text=f"Nominal Gesek: {format_rupiah(self.grand_total)}", font=(FONT_NAME, 14, "bold"), fg="#059669", bg="#f8fafc").pack()
        tk.Label(self.edc_panel, text="Silakan gesek / tap kartu debit/kredit pelanggan pada mesin EDC kasir.", font=(FONT_NAME, 9), fg="#64748b", bg="#f8fafc").pack(pady=(6, 10))

        # Initial display
        self._select_method("CASH")

        # 3. BOTTOM ACTION BUTTONS
        bottom_bar = tk.Frame(self, bg="#009688", padx=16, pady=10)
        bottom_bar.pack(fill="x", side="bottom")

        btn_cancel = tk.Button(
            bottom_bar, text="Batal [Esc]", font=(FONT_NAME, 10, "bold"),
            bg="#64748b", fg="#ffffff", activebackground="#475569", activeforeground="#ffffff",
            relief="flat", cursor="hand2", padx=16, pady=6, command=self.destroy
        )
        btn_cancel.pack(side="left")

        btn_submit = tk.Button(
            bottom_bar, text="Selesaikan Pembayaran [F12 / Enter] ➔", font=(FONT_NAME, 10, "bold"),
            bg="#059669", fg="#ffffff", activebackground="#047857", activeforeground="#ffffff",
            relief="flat", cursor="hand2", padx=18, pady=6,
            command=self._do_submit
        )
        btn_submit.pack(side="right")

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
                    bg="#0284c7", fg="#ffffff", activebackground="#0369a1",
                    activeforeground="#ffffff", relief="flat"
                )
            else:
                btn.configure(
                    bg="#ffffff", fg="#334155", activebackground="#f1f5f9",
                    activeforeground="#0f172a", relief="solid"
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
                self.lbl_change.configure(text=format_rupiah(change), fg="#059669")
        except (ValueError, AttributeError):
            self.lbl_change.configure(text="Rp 0", fg="#059669")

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
