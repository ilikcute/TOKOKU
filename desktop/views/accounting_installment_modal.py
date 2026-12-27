import tkinter as tk
from tkinter import ttk, messagebox
import customtkinter as ctk

from desktop.styles import (
    BG_INPUT_FIELD,
    BG_MAIN,
    BG_MODAL_CANVAS,
    BG_SIDEBAR_HOVER,
    BG_SURFACE_CARD,
    BG_ERROR,
    BORDER_DEFAULT,
    COLOR_CYAN,
    COLOR_GREEN,
    COLOR_PRIMARY,
    COLOR_RED,
    COLOR_YELLOW,
    FONT_SIZE_BODY,
    INPUT_HEIGHT_MD,
    TEXT_ON_DARK,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
    center_window,
    font_px,
    format_rupiah,
    parse_rupiah_input,
    scale_dpi,
    TEXT_ERROR,
)
from desktop.design_system import (
    FONT_BODY, FONT_CAPTION, FONT_EMPHASIS, FONT_LABEL, FONT_SECTION, FONT_SUB_SECTION,
    create_combobox_input, create_text_input, fit_modal_height,
)
from desktop.spacing import SP_0, SP_2, SP_4, SP_6, SP_8, SP_10, SP_12, SP_16
from desktop.views.button_helper import create_btn_outline, create_btn_save, create_btn_cancel
from desktop.views.modal_helper import StandardModal
from desktop.api_client import api_client, run_in_background


class InstallmentPaymentModal(StandardModal):
    """
    Modal Dialog Transaksi Pembayaran Cicilan Utang (AP) atau Penerimaan Setoran Piutang (AR).
    Menyediakan validasi batas sisa tagihan, metode bayar kasir, potongan/diskon, dan mutasi kas.
    """
    def __init__(self, parent, target_data: dict, mode: str = "AP", on_success_callback=None):
        self.target_data = target_data
        self.mode = mode.upper()  # "AP" atau "AR"
        self.on_success_callback = on_success_callback

        is_ap = (self.mode == "AP")
        title_prefix = "Pembayaran Utang Supplier" if is_ap else "Penerimaan Cicilan Piutang"
        code_no = target_data.get("payable_no" if is_ap else "receivable_no", "-")
        super().__init__(
            parent,
            title=f"{title_prefix} - {code_no}",
            subtitle="Validasi sisa tagihan, metode bayar, potongan/diskon, dan jurnal mutasi kas otomatis.",
            width=620,
            height=560,
            resizable=False,
            scrollable=True,
        )
        self._build_ui()

    def _build_ui(self):
        is_ap = (self.mode == "AP")
        ref_no = self.target_data.get("payable_no" if is_ap else "receivable_no", "-")
        input_font = font_px(FONT_SIZE_BODY)
        self.option_add("*TCombobox*Listbox.font", input_font)

        btn_action_text = "Simpan Pembayaran Utang" if is_ap else "Simpan Setoran Piutang"
        self.btn_submit = create_btn_save(self.bottom_bar, text=btn_action_text, command=self._submit_installment, size="md")
        self.btn_submit.pack(side="right", padx=(SP_0, SP_0))
        self._sync_footer_order()

        main_frame = tk.Frame(self.card_container, bg=BG_MAIN, padx=scale_dpi(SP_8), pady=scale_dpi(SP_8))
        main_frame.pack(fill="both", expand=True)

        summary_card = tk.Frame(main_frame, bg=BG_SURFACE_CARD, relief="flat", bd=0, highlightthickness=1, highlightbackground=BORDER_DEFAULT)
        summary_card.pack(fill="x", pady=(SP_0, scale_dpi(SP_12)))

        sm_grid = tk.Frame(summary_card, bg=BG_SURFACE_CARD, padx=SP_16, pady=SP_10)
        sm_grid.pack(fill="x")
        sm_grid.columnconfigure(1, weight=1)
        sm_grid.columnconfigure(3, weight=1)

        tot_val = float(self.target_data.get("total_amount") or 0)
        paid_val = float(self.target_data.get("paid_amount") or 0)
        ret_val = float(self.target_data.get("return_deduction_amount") or 0)
        rem_val = float(self.target_data.get("remaining_amount") or 0)

        # Info Ringkas
        tk.Label(sm_grid, text="Supplier:" if is_ap else "Pelanggan:", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).grid(row=0, column=0, sticky="w", pady=SP_2)
        tk.Label(sm_grid, text=self.target_data.get("supplier_name" if is_ap else "customer_name", "-"), font=FONT_LABEL, fg=COLOR_PRIMARY, bg=BG_SURFACE_CARD).grid(row=0, column=1, sticky="w", padx=(SP_6, SP_12), pady=SP_2)
        tk.Label(sm_grid, text="Jatuh Tempo:", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).grid(row=0, column=2, sticky="w", pady=SP_2)
        tk.Label(sm_grid, text=str(self.target_data.get("due_date", "-")), font=FONT_LABEL, fg=COLOR_YELLOW, bg=BG_SURFACE_CARD).grid(row=0, column=3, sticky="w", padx=(SP_6, SP_0), pady=SP_2)

        tk.Label(sm_grid, text="Total Tagihan:", font=FONT_CAPTION, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).grid(row=1, column=0, sticky="w", pady=SP_2)
        tk.Label(sm_grid, text=format_rupiah(tot_val), font=FONT_CAPTION, fg=TEXT_PRIMARY, bg=BG_SURFACE_CARD).grid(row=1, column=1, sticky="w", padx=(SP_6, SP_12), pady=SP_2)
        tk.Label(sm_grid, text="Sudah Dibayar:", font=FONT_CAPTION, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).grid(row=1, column=2, sticky="w", pady=SP_2)
        tk.Label(sm_grid, text=format_rupiah(paid_val), font=FONT_CAPTION, fg=COLOR_GREEN, bg=BG_SURFACE_CARD).grid(row=1, column=3, sticky="w", padx=(SP_6, SP_0), pady=SP_2)

        if ret_val > 0:
            tk.Label(sm_grid, text="Potongan Retur:", font=FONT_CAPTION, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).grid(row=2, column=0, sticky="w", pady=SP_2)
            tk.Label(sm_grid, text=format_rupiah(ret_val), font=FONT_CAPTION, fg=COLOR_YELLOW, bg=BG_SURFACE_CARD).grid(row=2, column=1, sticky="w", padx=(SP_6, SP_12), pady=SP_2)

        rem_frame = tk.Frame(summary_card, bg=BG_ERROR, padx=SP_12, pady=SP_6, relief="flat", bd=0, highlightthickness=1, highlightbackground=BORDER_DEFAULT)
        rem_frame.pack(fill="x", padx=SP_16, pady=(SP_0, SP_10))
        tk.Label(rem_frame, text=f"SISA TAGIHAN SAAT INI: {format_rupiah(rem_val)}", font=FONT_SUB_SECTION, fg=TEXT_ERROR, bg=BG_ERROR).pack(anchor="center")

        # Form Inputs (label di atas tiap field)
        form_box = tk.Frame(main_frame, bg=BG_MAIN)
        form_box.pack(fill="x")

        # Nominal Bayar + Tombol Bayar Lunas Penuh
        tk.Label(form_box, text="Nominal Bayar (Rp) *", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_MAIN, anchor="w").pack(
            fill="x", pady=(0, scale_dpi(SP_4))
        )
        r1 = tk.Frame(form_box, bg=BG_MAIN)
        r1.pack(fill="x", pady=(0, scale_dpi(SP_12)))
        amt_wrap, self.ent_amount = create_text_input(r1, font=input_font, justify="right", bg=BG_INPUT_FIELD)
        amt_str = f"{rem_val:.2f}".rstrip("0").rstrip(".") if rem_val % 1 else str(int(rem_val))
        self.ent_amount.insert(0, amt_str)
        amt_wrap.pack(side="left", fill="x", expand=True, padx=(0, scale_dpi(SP_8)))
        btn_full_holder = tk.Frame(r1, height=scale_dpi(INPUT_HEIGHT_MD), bg=BG_MAIN)
        btn_full = create_btn_outline(btn_full_holder, text="Bayar Lunas Penuh", size="md", command=lambda: self._set_full_amount(rem_val))
        btn_full_holder.configure(width=btn_full.winfo_reqwidth() + 2, height=scale_dpi(INPUT_HEIGHT_MD))
        btn_full_holder.pack_propagate(False)
        target_full = btn_full._geom_target() if hasattr(btn_full, "_geom_target") else btn_full
        target_full.pack(fill="both", expand=True)
        btn_full_holder.pack(side="left")

        # 2 kolom: Potongan/Diskon & Denda
        g_pair1 = tk.Frame(form_box, bg=BG_MAIN)
        g_pair1.pack(fill="x", pady=(0, scale_dpi(SP_12)))
        g_pair1.columnconfigure(0, weight=1, uniform="col")
        g_pair1.columnconfigure(1, weight=1, uniform="col")

        c_disc = tk.Frame(g_pair1, bg=BG_MAIN)
        c_disc.grid(row=0, column=0, sticky="ew", padx=(0, scale_dpi(SP_8)))
        tk.Label(c_disc, text="Potongan / Diskon (Rp)", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_MAIN, anchor="w").pack(
            fill="x", pady=(0, scale_dpi(SP_4))
        )
        disc_wrap, self.ent_discount = create_text_input(c_disc, font=input_font, justify="right", bg=BG_INPUT_FIELD)
        self.ent_discount.insert(0, "0")
        disc_wrap.pack(fill="x")

        c_pen = tk.Frame(g_pair1, bg=BG_MAIN)
        c_pen.grid(row=0, column=1, sticky="ew", padx=(scale_dpi(SP_8), 0))
        tk.Label(c_pen, text="Denda (Rp)", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_MAIN, anchor="w").pack(
            fill="x", pady=(0, scale_dpi(SP_4))
        )
        pen_wrap, self.ent_penalty = create_text_input(c_pen, font=input_font, justify="right", bg=BG_INPUT_FIELD)
        self.ent_penalty.insert(0, "0")
        pen_wrap.pack(fill="x")

        # 2 kolom: Metode Pembayaran & Bank / E-Wallet
        g_pair2 = tk.Frame(form_box, bg=BG_MAIN)
        g_pair2.pack(fill="x", pady=(0, scale_dpi(SP_12)))
        g_pair2.columnconfigure(0, weight=1, uniform="col")
        g_pair2.columnconfigure(1, weight=1, uniform="col")

        c_meth = tk.Frame(g_pair2, bg=BG_MAIN)
        c_meth.grid(row=0, column=0, sticky="ew", padx=(0, scale_dpi(SP_8)))
        tk.Label(c_meth, text="Metode Pembayaran *", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_MAIN, anchor="w").pack(
            fill="x", pady=(0, scale_dpi(SP_4))
        )
        meth_wrap, self.cb_method = create_combobox_input(
            c_meth, values=["CASH", "TRANSFER", "DEBIT", "QRIS"], state="readonly", font=input_font, bg=BG_MAIN
        )
        self.cb_method.current(0)
        meth_wrap.pack(fill="x")

        c_bank = tk.Frame(g_pair2, bg=BG_MAIN)
        c_bank.grid(row=0, column=1, sticky="ew", padx=(scale_dpi(SP_8), 0))
        tk.Label(c_bank, text="Bank / E-Wallet", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_MAIN, anchor="w").pack(
            fill="x", pady=(0, scale_dpi(SP_4))
        )
        bank_wrap, self.ent_bank = create_text_input(c_bank, font=input_font, bg=BG_INPUT_FIELD)
        bank_wrap.pack(fill="x")

        # No. Referensi (full width)
        tk.Label(form_box, text="No. Ref / Bukti Transfer", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_MAIN, anchor="w").pack(
            fill="x", pady=(0, scale_dpi(SP_4))
        )
        ref_wrap, self.ent_ref = create_text_input(form_box, font=input_font, bg=BG_INPUT_FIELD)
        ref_wrap.pack(fill="x", pady=(0, scale_dpi(SP_12)))

        # Catatan Pembayaran (full width)
        tk.Label(form_box, text="Catatan Pembayaran", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_MAIN, anchor="w").pack(
            fill="x", pady=(0, scale_dpi(SP_4))
        )
        notes_wrap, self.ent_notes = create_text_input(form_box, font=input_font, bg=BG_INPUT_FIELD)
        self.ent_notes.insert(0, f"Pembayaran tagihan {ref_no}" if is_ap else f"Setoran cicilan piutang {ref_no}")
        notes_wrap.pack(fill="x")

        self.lbl_status = tk.Label(form_box, text="", font=FONT_LABEL, fg=COLOR_PRIMARY, bg=BG_MAIN, anchor="w")
        fit_modal_height(self, main_frame, self.parent)
        self.after_idle(lambda: fit_modal_height(self, main_frame, self.parent))

    def _set_full_amount(self, rem_val: float):
        self.ent_amount.delete(0, "end")
        amt_str = f"{rem_val:.2f}".rstrip("0").rstrip(".") if rem_val % 1 else str(int(rem_val))
        self.ent_amount.insert(0, amt_str)
        self.ent_discount.delete(0, "end")
        self.ent_discount.insert(0, "0")
        self.ent_penalty.delete(0, "end")
        self.ent_penalty.insert(0, "0")

    def _submit_installment(self):
        try:
            amt = parse_rupiah_input(self.ent_amount.get())
        except ValueError as e:
            messagebox.showerror("Validasi", f"Nominal pembayaran tidak valid!\n\n{e}", parent=self)
            self.ent_amount.focus_set()
            return

        if amt <= 0:
            messagebox.showerror("Validasi", "Nominal pembayaran harus lebih besar dari Rp 0!", parent=self)
            return

        raw_disc = self.ent_discount.get().strip()
        try:
            disc = parse_rupiah_input(raw_disc or "0")
        except ValueError as e:
            messagebox.showerror("Validasi", f"Nominal potongan / diskon tidak valid!\n\n{e}", parent=self)
            self.ent_discount.focus_set()
            return

        if disc < 0:
            messagebox.showerror("Validasi", "Potongan / diskon tidak boleh bernilai negatif!", parent=self)
            self.ent_discount.focus_set()
            return

        raw_penalty = self.ent_penalty.get().strip()
        try:
            penalty = parse_rupiah_input(raw_penalty or "0")
        except ValueError as e:
            messagebox.showerror("Validasi", f"Nominal denda tidak valid!\n\n{e}", parent=self)
            self.ent_penalty.focus_set()
            return

        if penalty < 0:
            messagebox.showerror("Validasi", "Nominal denda tidak boleh bernilai negatif!", parent=self)
            self.ent_penalty.focus_set()
            return

        rem_val = float(self.target_data.get("remaining_amount") or 0)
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
            "penalty_amount": penalty,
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
            return api_client.pay_accounts_receivable_installment(target_id, payload)

        def _on_done(res):
            if not self.winfo_exists():
                return
            inst_no = res.get("installment_no", "-")
            messagebox.showinfo("Sukses", f"Pembayaran berhasil dicatat dengan No. Bukti: {inst_no}", parent=self)
            cb = self.on_success_callback
            self.close_modal()
            if cb:
                try:
                    cb(res)
                except Exception:
                    pass

        def _on_err(err):
            if not self.winfo_exists():
                return
            self.btn_submit.configure(state="normal")
            self.lbl_status.configure(text="")
            messagebox.showerror("Gagal", f"Gagal memproses pembayaran: {err}", parent=self)

        run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)
