import tkinter as tk
from tkinter import ttk, messagebox
import customtkinter as ctk
from datetime import datetime, date
from decimal import Decimal

from desktop.styles import (
    BG_MAIN, BG_SURFACE, BG_CARD, BG_INPUT, BG_SURFACE_CARD, BG_INPUT_FIELD, BG_INPUT_MUTED,
    BG_MODAL_HEADER, BG_SIDEBAR_HOVER, BG_SIDEBAR_TEAL,
    TEXT_PRIMARY, TEXT_SECONDARY, TEXT_MUTED, TEXT_PLACEHOLDER, TEXT_ON_DARK,
    BORDER_DEFAULT, BORDER_FOCUS,
    COLOR_BLUE, COLOR_CYAN, COLOR_GREEN, COLOR_YELLOW, COLOR_RED, COLOR_PRIMARY, COLOR_PURPLE,
    FONT_NAME, FONT_TITLE, FONT_SUBTITLE, FONT_BOLD, FONT_REGULAR, FONT_SMALL,
    format_rupiah, center_window
)
from desktop.views.button_helper import (
    create_btn_primary, create_btn_success, create_btn_secondary, create_btn_outline, create_btn_danger
)
from desktop.api_client import api_client, run_in_background
from desktop.thermal_printer import print_receipt_silent


class InstallmentPaymentModal(tk.Toplevel):
    """
    Modal Dialog Transaksi Pembayaran Cicilan Utang (AP) atau Penerimaan Setoran Piutang (AR).
    Menyediakan validasi batas sisa tagihan, metode bayar kasir, potongan/diskon, dan cetak struk kas.
    """
    def __init__(self, parent, target_data: dict, mode: str = "AP", on_success_callback=None):
        super().__init__(parent)
        self.target_data = target_data
        self.mode = mode.upper()  # "AP" (Utang Supplier) atau "AR" (Piutang Pelanggan)
        self.on_success_callback = on_success_callback

        is_ap = (self.mode == "AP")
        title_prefix = "Pembayaran Utang Supplier" if is_ap else "Penerimaan Cicilan Piutang"
        code_no = target_data.get("payable_no" if is_ap else "receivable_no", "-")
        self.title(f"{title_prefix} - {code_no}")
        self.geometry("640x580")
        self.minsize(580, 520)
        self.resizable(False, False)
        self.configure(bg=BG_MAIN)
        self.transient(parent)
        try:
            self.grab_set()
        except Exception:
            pass

        self._build_ui()
        center_window(self, 640, 580, parent)

    def _build_ui(self):
        is_ap = (self.mode == "AP")

        # 1. Header Bar
        header = tk.Frame(self, bg=BG_MODAL_HEADER, padx=18, pady=12)
        header.pack(fill="x", side="top")

        icon_title = "💸 PEMBAYARAN UTANG SUPPLIER" if is_ap else "💵 SETORAN CICILAN PIUTANG"
        tk.Label(
            header, text=icon_title,
            font=(FONT_NAME, 13, "bold"), fg=COLOR_CYAN, bg=BG_MODAL_HEADER
        ).pack(side="left")

        ref_no = self.target_data.get("payable_no" if is_ap else "receivable_no", "-")
        lbl_code = tk.Label(
            header, text=f"No. {ref_no}",
            font=(FONT_NAME, 10, "bold"), fg=TEXT_ON_DARK, bg=BG_SIDEBAR_HOVER,
            padx=10, pady=3, relief="solid", bd=1
        )
        lbl_code.pack(side="right")

        # 2. Bottom Action Bar
        bottom_bar = tk.Frame(self, bg=BG_MAIN, padx=18, pady=12)
        bottom_bar.pack(fill="x", side="bottom")

        self.btn_cancel = create_btn_secondary(
            bottom_bar, text="✕ Batal", command=self.destroy, padx=16, pady=6
        )
        self.btn_cancel.pack(side="right")

        btn_action_text = "💾 Simpan Pembayaran Utang" if is_ap else "💾 Simpan Setoran Piutang"
        self.btn_submit = create_btn_success(
            bottom_bar, text=btn_action_text, command=self._submit_installment, padx=16, pady=6
        )
        self.btn_submit.pack(side="right", padx=(0, 10))

        # 3. Main Form Container
        main_frame = tk.Frame(self, bg=BG_MAIN, padx=18, pady=12)
        main_frame.pack(fill="both", expand=True)

        # Meta Summary Card (Info Tagihan & Sisa)
        summary_card = ctk.CTkFrame(main_frame, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        summary_card.pack(fill="x", pady=(0, 12))

        sm_grid = tk.Frame(summary_card, bg=BG_SURFACE_CARD, padx=14, pady=10)
        sm_grid.pack(fill="x")
        sm_grid.columnconfigure(1, weight=1)
        sm_grid.columnconfigure(3, weight=1)

        entity_lbl = "Supplier:" if is_ap else "Pelanggan:"
        entity_val = self.target_data.get("supplier_name" if is_ap else "customer_name", "-")
        tot_val = float(self.target_data.get("total_amount", 0))
        paid_val = float(self.target_data.get("paid_amount", 0))
        rem_val = float(self.target_data.get("remaining_amount", 0))
        due_val = str(self.target_data.get("due_date", "-"))

        # Row 0
        tk.Label(sm_grid, text=entity_lbl, font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).grid(row=0, column=0, sticky="w", pady=2)
        tk.Label(sm_grid, text=entity_val, font=(FONT_NAME, 9, "bold"), fg=COLOR_PRIMARY, bg=BG_SURFACE_CARD).grid(row=0, column=1, sticky="w", padx=(6, 12), pady=2)

        tk.Label(sm_grid, text="Jatuh Tempo:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).grid(row=0, column=2, sticky="w", pady=2)
        tk.Label(sm_grid, text=due_val, font=(FONT_NAME, 9, "bold"), fg=COLOR_YELLOW, bg=BG_SURFACE_CARD).grid(row=0, column=3, sticky="w", padx=(6, 0), pady=2)

        # Row 1
        tk.Label(sm_grid, text="Total Tagihan:", font=(FONT_NAME, 9), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).grid(row=1, column=0, sticky="w", pady=2)
        tk.Label(sm_grid, text=format_rupiah(tot_val), font=(FONT_NAME, 9), fg=TEXT_PRIMARY, bg=BG_SURFACE_CARD).grid(row=1, column=1, sticky="w", padx=(6, 12), pady=2)

        tk.Label(sm_grid, text="Sudah Dibayar:", font=(FONT_NAME, 9), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).grid(row=1, column=2, sticky="w", pady=2)
        tk.Label(sm_grid, text=format_rupiah(paid_val), font=(FONT_NAME, 9), fg=COLOR_GREEN, bg=BG_SURFACE_CARD).grid(row=1, column=3, sticky="w", padx=(6, 0), pady=2)

        # Sisa Tagihan Box (Highlighted)
        rem_frame = tk.Frame(summary_card, bg="#fef2f2", padx=12, pady=6, relief="solid", bd=1)
        rem_frame.pack(fill="x", padx=14, pady=(0, 10))
        tk.Label(
            rem_frame, text=f"SISA TAGIHAN SAAT INI: {format_rupiah(rem_val)}",
            font=(FONT_NAME, 11, "bold"), fg=COLOR_RED, bg="#fef2f2"
        ).pack(anchor="center")

        # Input Fields Card
        form_card = ctk.CTkFrame(main_frame, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        form_card.pack(fill="both", expand=True)

        form_box = tk.Frame(form_card, bg=BG_SURFACE_CARD, padx=16, pady=12)
        form_box.pack(fill="both", expand=True)

        # Row 1: Nominal Bayar & Tombol Lunaskan Penuh
        r1 = tk.Frame(form_box, bg=BG_SURFACE_CARD)
        r1.pack(fill="x", pady=4)
        tk.Label(r1, text="Nominal Bayar (Rp) *:", font=(FONT_NAME, 9, "bold"), fg=TEXT_PRIMARY, bg=BG_SURFACE_CARD, width=18, anchor="w").pack(side="left")
        self.ent_amount = tk.Entry(r1, font=(FONT_NAME, 11, "bold"), bg=BG_INPUT_FIELD, fg=COLOR_PRIMARY, relief="solid", bd=1, width=16)
        self.ent_amount.insert(0, str(int(rem_val)))
        self.ent_amount.pack(side="left", padx=(0, 8), ipady=3)

        btn_fill_full = create_btn_outline(
            r1, text="⚡ Bayar Lunas Penuh", size="sm",
            command=lambda: self._set_full_amount(rem_val)
        )
        btn_fill_full.pack(side="left")

        # Row 2: Potongan / Diskon Bayar
        r2 = tk.Frame(form_box, bg=BG_SURFACE_CARD)
        r2.pack(fill="x", pady=4)
        tk.Label(r2, text="Potongan / Diskon (Rp):", font=(FONT_NAME, 9), fg=TEXT_PRIMARY, bg=BG_SURFACE_CARD, width=18, anchor="w").pack(side="left")
        self.ent_discount = tk.Entry(r2, font=(FONT_NAME, 10), bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="solid", bd=1, width=16)
        self.ent_discount.insert(0, "0")
        self.ent_discount.pack(side="left", ipady=2)

        # Row 3: Metode Pembayaran & Nama Bank
        r3 = tk.Frame(form_box, bg=BG_SURFACE_CARD)
        r3.pack(fill="x", pady=4)
        tk.Label(r3, text="Metode Pembayaran *:", font=(FONT_NAME, 9, "bold"), fg=TEXT_PRIMARY, bg=BG_SURFACE_CARD, width=18, anchor="w").pack(side="left")
        self.cb_method = ttk.Combobox(r3, values=["CASH", "TRANSFER", "DEBIT", "QRIS"], state="readonly", width=12)
        self.cb_method.current(0)
        self.cb_method.pack(side="left", padx=(0, 10), ipady=2)

        tk.Label(r3, text="Bank / E-Wallet:", font=(FONT_NAME, 9), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left", padx=(0, 4))
        self.ent_bank = tk.Entry(r3, font=(FONT_NAME, 10), bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="solid", bd=1, width=14)
        self.ent_bank.pack(side="left", ipady=2)

        # Row 4: No. Referensi Transaksi
        r4 = tk.Frame(form_box, bg=BG_SURFACE_CARD)
        r4.pack(fill="x", pady=4)
        tk.Label(r4, text="No. Ref / Bukti Transfer:", font=(FONT_NAME, 9), fg=TEXT_PRIMARY, bg=BG_SURFACE_CARD, width=18, anchor="w").pack(side="left")
        self.ent_ref = tk.Entry(r4, font=(FONT_NAME, 10), bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="solid", bd=1, width=28)
        self.ent_ref.pack(side="left", ipady=2)

        # Row 5: Catatan / Keterangan
        r5 = tk.Frame(form_box, bg=BG_SURFACE_CARD)
        r5.pack(fill="x", pady=4)
        tk.Label(r5, text="Catatan Pembayaran:", font=(FONT_NAME, 9), fg=TEXT_PRIMARY, bg=BG_SURFACE_CARD, width=18, anchor="w").pack(side="left")
        self.ent_notes = tk.Entry(r5, font=(FONT_NAME, 10), bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="solid", bd=1, width=36)
        default_note = f"Pembayaran tagihan {ref_no}" if is_ap else f"Setoran cicilan piutang {ref_no}"
        self.ent_notes.insert(0, default_note)
        self.ent_notes.pack(side="left", ipady=2)

        # Status Label / Loading
        self.lbl_status = tk.Label(form_box, text="", font=(FONT_NAME, 9, "bold"), fg=COLOR_PRIMARY, bg=BG_SURFACE_CARD)
        self.lbl_status.pack(anchor="w", pady=(8, 0))

    def _set_full_amount(self, rem_val: float):
        self.ent_amount.delete(0, "end")
        self.ent_amount.insert(0, str(int(rem_val)))
        self.ent_discount.delete(0, "end")
        self.ent_discount.insert(0, "0")

    def _submit_installment(self):
        try:
            amt = float(self.ent_amount.get().strip().replace(",", "").replace(".", ""))
        except ValueError:
            messagebox.showerror("Validasi", "Nominal pembayaran harus berupa angka valid!", parent=self)
            self.ent_amount.focus_set()
            return

        if amt <= 0:
            messagebox.showerror("Validasi", "Nominal pembayaran harus lebih besar dari Rp 0!", parent=self)
            return

        try:
            disc = float(self.ent_discount.get().strip().replace(",", "").replace(".", ""))
        except ValueError:
            disc = 0.0

        rem_val = float(self.target_data.get("remaining_amount", 0))
        if amt + disc > rem_val + 0.01:
            messagebox.showerror(
                "Validasi",
                f"Jumlah bayar + diskon ({format_rupiah(amt + disc)}) melebihi sisa tagihan ({format_rupiah(rem_val)})!",
                parent=self
            )
            return

        payload = {
            "amount": amt,
            "discount_amount": disc,
            "payment_method": self.cb_method.get(),
            "bank_name": self.ent_bank.get().strip() or None,
            "reference_no": self.ent_ref.get().strip() or None,
            "notes": self.ent_notes.get().strip() or None
        }

        target_id = self.target_data["id"]
        is_ap = (self.mode == "AP")

        self.btn_submit.configure(state="disabled")
        self.lbl_status.configure(text="Sedang memproses pembayaran...", fg=COLOR_PRIMARY)

        def _task():
            if is_ap:
                return api_client.pay_accounts_payable_installment(target_id, payload)
            else:
                return api_client.pay_accounts_receivable_installment(target_id, payload)

        def _on_done(res):
            if not self.winfo_exists():
                return
            inst_no = res.get("installment_no", "-")
            msg = f"Pembayaran berhasil dicatat dengan No. Bukti: {inst_no}"
            messagebox.showinfo("Sukses", msg, parent=self)

            if self.on_success_callback:
                try:
                    self.on_success_callback(res)
                except Exception:
                    pass

            self.destroy()

        def _on_err(err):
            if not self.winfo_exists():
                return
            self.btn_submit.configure(state="normal")
            self.lbl_status.configure(text="")
            messagebox.showerror("Gagal", f"Gagal memproses pembayaran: {err}", parent=self)

        run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)
