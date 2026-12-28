import tkinter as tk
from tkinter import ttk, messagebox
import customtkinter as ctk
import uuid

from desktop.styles import (
    safe_after,
    BG_ERROR,
    BG_INPUT_FIELD,
    BG_INPUT_MUTED,
    BG_MAIN,
    BG_SURFACE_CARD,
    BORDER_CONTROL,
    BORDER_DEFAULT,
    BORDER_FOCUS,
    COLOR_BLUE,
    COLOR_PRIMARY,
    COLOR_RED,
    TEXT_ERROR,
    TEXT_MUTED,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
    attach_focus_lifecycle,
    format_rupiah,
    get_zebra_tag,
    scale_dpi,
    setup_treeview_zebra_striping,
)
from desktop.design_system import (
    FONT_BODY,
    FONT_EMPHASIS,
    FONT_LABEL,
    FONT_MICRO,
    FONT_SECTION,
    FONT_SUB_SECTION,
    bind_readonly_combobox,
    ds_search_entry,
)
from desktop.spacing import SP_0, SP_8, SP_12, SP_16, SP_4
from desktop.api_client import api_client, non_blocking_busy, run_in_background
from desktop.config import client_config
from desktop.locale_id import is_decimal_unit
from desktop.views.button_helper import (
    create_btn_danger,
    create_btn_outline,
    create_btn_primary,
    create_btn_secondary,
)
import logging
from desktop.views.table_helper import sync_tree_empty_state
logger = logging.getLogger(__name__)


class _ReturnStateDict(dict):
    """Dictionary pendukung keying unik per baris struk sekaligus kompatibel pencarian product_id."""
    def __getitem__(self, key):
        if super().__contains__(key):
            return super().__getitem__(key)
        str_key = str(key)
        if super().__contains__(str_key):
            return super().__getitem__(str_key)
        for v in self.values():
            if v.get("product_id") == key or str(v.get("product_id")) == str_key:
                return v
        raise KeyError(key)

    def __contains__(self, key):
        if super().__contains__(key):
            return True
        str_key = str(key)
        if super().__contains__(str_key):
            return True
        for v in self.values():
            if v.get("product_id") == key or str(v.get("product_id")) == str_key:
                return True
        return False


class POSSalesReturnView(tk.Frame):
    """
    Halaman Terbuka (Embedded View): Retur Penjualan Konsumen (Sales Return).
    Bekerja persis seperti halaman Master Data & Pengadaan, tetap terbuka di dalam MainWindow:
    1. Pencarian nota struk transaksi asal (No. Nota / Barcode).
    2. Menampilkan informasi transaksi asal (Waktu, Kasir, Pelanggan, Total).
    3. Memilih barang yang dikembalikan dengan kuantitas aman & batas pembelian asli.
    4. Memilih alasan retur dan metode pengembalian uang (Refund Method).
    5. Menghitung otomatis total dana pengembalian.
    6. Memproses retur ke backend /api/pos/return.
    """
    def __init__(self, parent, main_app):
        super().__init__(parent, bg=BG_MAIN)
        self.main_app = main_app
        self.current_trx = None
        self.return_items_state = _ReturnStateDict()

        self._build_ui()

    def _build_ui(self):
        container = tk.Frame(self, bg=BG_MAIN, padx=SP_16, pady=SP_12)
        container.pack(fill="both", expand=True)

        # 1. Main Content Card
        main_card = ctk.CTkFrame(container, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        main_card.pack(fill="both", expand=True)

        card = main_card

        # Row 1: Judul Modul & Tombol Reset
        tb_r1 = tk.Frame(card, bg=BG_SURFACE_CARD, padx=SP_12, pady=SP_8)
        tb_r1.pack(fill="x", pady=(SP_8, SP_4))

        tk.Label(
            tb_r1,
            text="Retur Penjualan Konsumen",
            font=FONT_SUB_SECTION,
            fg=TEXT_PRIMARY,
            bg=BG_SURFACE_CARD
        ).pack(side="left")

        btn_new_search = create_btn_secondary(
            tb_r1, text="Nota Baru / Reset", command=self._reset_form, size="sm"
        )
        btn_new_search.pack(side="right")

        # Validasi Shift Kasir Warning Box
        self.warn_shift_box = tk.Frame(card, bg=BG_ERROR, padx=SP_12, pady=SP_8, relief="flat", bd=0, highlightthickness=1, highlightbackground=COLOR_RED)
        self.lbl_warn_shift = tk.Label(
            self.warn_shift_box,
            text="Peringatan: Sesi shift kasir belum dibuka. Retur penjualan hanya dapat diproses saat ada shift kasir aktif.",
            font=FONT_LABEL, fg=TEXT_ERROR, bg=BG_ERROR
        )
        self.lbl_warn_shift.pack(anchor="w")

        # --- 1. SECTION PENCARIAN NOTA STRUK ---
        search_card = tk.Frame(card, bg=BG_SURFACE_CARD, padx=SP_12, pady=SP_4, relief="flat", bd=0)
        search_card.pack(fill="x", padx=SP_12, pady=(SP_4, SP_4))

        tk.Label(
            search_card, text="No. Struk / Nota Transaksi Asal *",
            font=FONT_EMPHASIS, fg=TEXT_PRIMARY, bg=BG_SURFACE_CARD
        ).pack(side="left", padx=(SP_4, SP_8))

        self.ent_trx_no = ds_search_entry(
            search_card, placeholder_text="Ketik / Scan No. Struk (Contoh: TRX-20260827-0001)...",
            font=FONT_BODY, width=420
        )
        self.ent_trx_no.pack(side="left", fill="x", expand=True, padx=(SP_0, SP_8))
        self.ent_trx_no.bind("<Return>", lambda e: self._do_search_transaction())

        self.btn_search = create_btn_primary(search_card, text="Cari Nota", command=self._do_search_transaction)
        self.btn_search.pack(side="left")

        # --- 2. META INFO TRANSAKSI ASAL ---
        self.info_frame = tk.Frame(card, bg=BG_SURFACE_CARD, padx=SP_12, pady=SP_4)
        self.info_frame.pack(fill="x", padx=SP_12, pady=(SP_0, SP_4))

        self.lbl_trx_meta = tk.Label(
            self.info_frame, text="Silakan masukkan nomor nota transaksi asal untuk memuat daftar belanjaan.",
            font=FONT_MICRO, fg=TEXT_MUTED, bg=BG_SURFACE_CARD, anchor="w"
        )
        self.lbl_trx_meta.pack(fill="x")

        # --- 5. BOTTOM ACTION TOOLBAR (Dipack paling dasar agar selalu terlihat) ---
        bottom_bar = tk.Frame(card, bg=BG_SURFACE_CARD, padx=SP_12, pady=SP_4)
        bottom_bar.pack(side="bottom", fill="x", pady=(SP_0, SP_4))

        self.btn_submit_return = create_btn_danger(
            bottom_bar, text="Proses Retur & Pengembalian Dana",
            command=self._submit_return, size="md"
        )
        self.btn_submit_return.pack(side="right", padx=(SP_4, SP_0))

        btn_cancel = create_btn_secondary(
            bottom_bar, text="Reset Form", command=self._reset_form, size="md"
        )
        btn_cancel.pack(side="right")

        # --- 4. FORM ALASAN, REFUND, & TOTAL REFUND CARD ---
        settle_box = tk.Frame(card, bg=BG_INPUT_MUTED, padx=SP_12, pady=SP_8, relief="flat", bd=0, highlightthickness=1, highlightbackground=BORDER_DEFAULT)
        settle_box.pack(side="bottom", fill="x", padx=SP_12, pady=(SP_4, SP_4))

        settle_box.columnconfigure(1, weight=1)
        settle_box.columnconfigure(3, weight=1)

        # Row 0: Alasan Retur & Metode Refund
        tk.Label(settle_box, text="Alasan Retur *", font=FONT_LABEL, fg=TEXT_PRIMARY, bg=BG_INPUT_MUTED).grid(row=0, column=0, sticky="w", pady=SP_4)
        self.cb_reason = ttk.Combobox(
            settle_box, state="readonly", width=22, font=FONT_BODY,
            values=["Barang Rusak / Cacat", "Kemasan Bocor / Pecah", "Kadaluarsa (Expired)", "Salah Varian / Ukuran", "Konsumen Batal Beli", "Lainnya"]
        )
        self.cb_reason.set("Barang Rusak / Cacat")
        self.cb_reason.grid(row=0, column=1, sticky="w", padx=SP_4, pady=SP_4)
        bind_readonly_combobox(self.cb_reason)

        tk.Label(settle_box, text="Cara Pengembalian Dana *", font=FONT_LABEL, fg=TEXT_PRIMARY, bg=BG_INPUT_MUTED).grid(row=0, column=2, sticky="w", padx=(SP_12, SP_0), pady=SP_4)
        self.cb_refund_method = ttk.Combobox(
            settle_box, state="readonly", width=14, font=FONT_BODY,
            values=["CASH", "QRIS", "DEBIT", "CREDIT", "POINT"]
        )
        self.cb_refund_method.set("CASH")
        self.cb_refund_method.grid(row=0, column=3, sticky="w", padx=SP_4, pady=SP_4)
        bind_readonly_combobox(self.cb_refund_method)

        # Row 1: Catatan Tambahan & Grand Total Refund Display
        tk.Label(settle_box, text="Catatan / Memo", font=FONT_LABEL, fg=TEXT_PRIMARY, bg=BG_INPUT_MUTED).grid(row=1, column=0, sticky="w", pady=SP_4)
        self.ent_notes = tk.Entry(
            settle_box, font=FONT_BODY, bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY,
            relief="flat", bd=0, highlightthickness=1,
            highlightbackground=BORDER_CONTROL, highlightcolor=BORDER_FOCUS
        )
        self.ent_notes.grid(row=1, column=1, sticky="ew", padx=SP_4, pady=SP_4, ipady=scale_dpi(6))
        attach_focus_lifecycle(self.ent_notes)

        total_badge = tk.Frame(settle_box, bg=BG_SURFACE_CARD, padx=SP_12, pady=SP_4, relief="flat", bd=0, highlightthickness=1, highlightbackground=BORDER_DEFAULT)
        total_badge.grid(row=1, column=2, columnspan=2, sticky="ew", padx=SP_4, pady=SP_4)

        tk.Label(total_badge, text="Total Refund:", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left")
        self.lbl_total_refund = tk.Label(total_badge, text="Rp 0", font=FONT_SECTION, fg=TEXT_PRIMARY, bg=BG_SURFACE_CARD)
        self.lbl_total_refund.pack(side="right")

        # Qty Adjust Toolbar (Dipack di atas settle_box)
        adjust_bar = tk.Frame(card, bg=BG_SURFACE_CARD, padx=SP_12, pady=SP_4)
        adjust_bar.pack(side="bottom", fill="x", padx=SP_12, pady=(SP_4, SP_4))

        btn_toggle = create_btn_outline(adjust_bar, text="Centang / Batal Item [Spasi]", command=self._toggle_selected_item, size="sm")
        btn_toggle.pack(side="left", padx=(SP_0, SP_4))

        btn_plus = create_btn_outline(adjust_bar, text="Tambah Qty (+)", command=lambda: self._adjust_selected_qty(1), size="sm")
        btn_plus.pack(side="left", padx=SP_4)

        btn_minus = create_btn_outline(adjust_bar, text="Kurang Qty (-)", command=lambda: self._adjust_selected_qty(-1), size="sm")
        btn_minus.pack(side="left", padx=SP_4)

        tk.Label(
            adjust_bar, text="* Klik ganda atau [Spasi] untuk centang item",
            font=FONT_MICRO, fg=TEXT_MUTED, bg=BG_SURFACE_CARD
        ).pack(side="right")

        # --- 3. TABEL DAFTAR BARANG NOTA ASAL (Mengisi sisa ruang) ---
        table_box = tk.Frame(card, bg=BG_SURFACE_CARD)
        table_box.pack(side="top", fill="both", expand=True, padx=SP_12, pady=SP_4)

        cols = ("no", "check", "barcode", "name", "qty_orig", "qty_ret", "price", "subtotal")
        self.tree = ttk.Treeview(table_box, columns=cols, show="headings", selectmode="browse", height=9)
        self.tree.heading("no", text="#")
        self.tree.heading("check", text="Pilih")
        self.tree.heading("barcode", text="Barcode / PLU")
        self.tree.heading("name", text="Deskripsi Barang")
        self.tree.heading("qty_orig", text="Beli Asal")
        self.tree.heading("qty_ret", text="Qty Retur")
        self.tree.heading("price", text="Harga Satuan")
        self.tree.heading("subtotal", text="Total Refund")

        self.tree.column("no", width=36, anchor="center")
        self.tree.column("check", width=55, anchor="center")
        self.tree.column("barcode", width=130, anchor="w")
        self.tree.column("name", width=280, anchor="w")
        self.tree.column("qty_orig", width=80, anchor="e")
        self.tree.column("qty_ret", width=80, anchor="e")
        self.tree.column("price", width=120, anchor="e")
        self.tree.column("subtotal", width=130, anchor="e")

        scroll_y = ttk.Scrollbar(table_box, orient="vertical", command=self.tree.yview)
        scroll_x = ttk.Scrollbar(table_box, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=scroll_y.set, xscrollcommand=scroll_x.set)
        setup_treeview_zebra_striping(self.tree)

        scroll_x.pack(side="bottom", fill="x")
        self.tree.pack(side="left", fill="both", expand=True)
        scroll_y.pack(side="right", fill="y")

        self.tree.bind("<Double-1>", lambda e: self._toggle_selected_item())
        self.tree.bind("<space>", lambda e: self._toggle_selected_item())

    def load_data(self):
        """Dipanggil saat tab diaktifkan untuk refresh status shift kasir & fokus."""
        active_shift = getattr(self.main_app, "active_shift", None) if self.main_app else None
        if not active_shift:
            self.warn_shift_box.pack(fill="x", padx=SP_12, pady=(SP_8, SP_0), before=self.info_frame)
        else:
            self.warn_shift_box.pack_forget()

        safe_after(self, 60, lambda: self.ent_trx_no.focus_set())

    def _reset_form(self):
        self.current_trx = None
        self.return_items_state.clear()
        self.ent_trx_no.delete(0, "end")
        self.ent_notes.delete(0, "end")
        self.cb_reason.set("Barang Rusak / Cacat")
        self.cb_refund_method.set("CASH")
        self.lbl_trx_meta.configure(
            text="Silakan masukkan nomor nota transaksi asal untuk memuat daftar belanjaan.",
            font=FONT_MICRO, fg=TEXT_MUTED
        )
        self.lbl_total_refund.configure(text="Rp 0")
        for r in self.tree.get_children():
            self.tree.delete(r)
        self.btn_submit_return.configure(state="normal", text="Proses Retur & Pengembalian Dana")
        self.ent_trx_no.focus_set()

    def _do_search_transaction(self):
        trx_no = self.ent_trx_no.get().strip()
        if not trx_no:
            messagebox.showinfo("Cari Nota", "Ketikkan nomor nota transaksi terlebih dahulu!", parent=self)
            return

        self._search_seq = getattr(self, "_search_seq", 0) + 1
        req_seq = self._search_seq
        self.btn_search.configure(state="disabled", text="Mencari...")
        self.lbl_trx_meta.configure(text=f"Sedang mencari data nota #{trx_no} dari server...", fg=COLOR_BLUE)

        def _task():
            return api_client.get_pos_transaction(trx_no)

        def _on_done(res):
            if not self.winfo_exists() or getattr(self, "_search_seq", 0) != req_seq:
                return
            self.btn_search.configure(state="normal", text="Cari Nota")
            if not res or not res.get("transaction_no"):
                self.lbl_trx_meta.configure(text=f"Transaksi #{trx_no} tidak ditemukan!", fg=COLOR_RED)
                messagebox.showerror("Tidak Ditemukan", f"Transaksi dengan nomor '{trx_no}' tidak ditemukan!", parent=self)
                return

            self.current_trx = res
            self._render_transaction_details(res)

        def _on_err(err):
            if not self.winfo_exists() or getattr(self, "_search_seq", 0) != req_seq:
                return
            self.btn_search.configure(state="normal", text="Cari Nota")
            self.lbl_trx_meta.configure(text=f"Gagal memuat transaksi: {err}", fg=COLOR_RED)
            messagebox.showerror("Gagal", str(err), parent=self)

        with non_blocking_busy():
            run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)

    def _render_transaction_details(self, trx):
        pt_red_orig = int(trx.get("points_redeemed") or 0)
        pt_info_txt = f" | Bayar Poin: {pt_red_orig:,} pt" if pt_red_orig > 0 else ""
        meta_text = (
            f"Nota: {trx.get('transaction_no')} | Waktu: {trx.get('created_at')} |"
            f"Kasir: {trx.get('cashier_name', '-')} | Pelanggan: {trx.get('customer_name', 'Umum')} | "
            f"Metode: {trx.get('payment_method')}{pt_info_txt} | Total Belanja Asli: {format_rupiah(trx.get('grand_total', 0))}"
        )
        self.lbl_trx_meta.configure(text=meta_text, fg=COLOR_PRIMARY, font=FONT_LABEL)

        # Pre-select metode refund sesuai metode pembayaran transaksi asal
        orig_pm = str(trx.get("payment_method") or "CASH").upper()
        if orig_pm in ["CASH", "QRIS", "DEBIT", "CREDIT", "POINT"]:
            self.cb_refund_method.set(orig_pm)
        else:
            self.cb_refund_method.set("CASH")

        for r in self.tree.get_children():
            self.tree.delete(r)

        self.return_items_state.clear()
        raw_items = trx.get("items", [])

        for idx, item in enumerate(raw_items, start=1):
            p_id = item.get("product_id") or idx
            item_key = str(p_id) if str(p_id) not in self.return_items_state else f"{p_id}_{idx}"
            rem_qty = item.get("remaining_qty")
            if rem_qty is not None:
                q_orig = round(float(rem_qty), 3)
            else:
                q_orig = round(float(item.get("qty", 0)), 3)

            u_price = (
                item.get("refundable_unit_price") if item.get("refundable_unit_price") is not None else (
                    item.get("net_unit_price") if item.get("net_unit_price") is not None else (
                        item.get("price") if item.get("price") is not None else item.get("sell_price", 0.0)
                    )
                )
            )
            p_name = item.get("product_name") or item.get("name") or "-" 
            bcode = item.get("barcode", "-")
            unit_name = item.get("unit", "PCS")
            is_exhausted = (q_orig <= 0)

            self.return_items_state[item_key] = {
                "item_key": item_key,
                "product_id": p_id,
                "barcode": bcode,
                "name": f"[SUDAH DIRETUR] {p_name}" if is_exhausted else p_name,
                "unit": unit_name,
                "qty_orig": q_orig,
                "qty_ret": 0.0 if is_exhausted else q_orig,
                "unit_price": u_price,
                "selected": False,
                "is_exhausted": is_exhausted,
                "rack_shelf_id": item.get("rack_shelf_id")
            }

        self._refresh_tree_rows()

    def _refresh_tree_rows(self):
        for r in self.tree.get_children():
            self.tree.delete(r)

        total_refund = 0.0
        for idx, (item_key, state) in enumerate(self.return_items_state.items(), start=1):
            if state.get("is_exhausted"):
                chk_icon = "[-]"
                q_orig_str = f"0 {state['unit']} (Habis)"
                q_ret_str = "-"
                sub_str = "-"
            else:
                chk_icon = "[x]" if state["selected"] else "[ ]"
                q_orig_str = f"{state['qty_orig']:g} {state['unit']}".replace(".", ",")
                q_ret_str = f"{state['qty_ret']:g} {state['unit']}".replace(".", ",") if state["selected"] else "-"
                subtotal = (state["qty_ret"] * state["unit_price"]) if state["selected"] else 0.0
                if state["selected"]:
                    total_refund += subtotal
                sub_str = format_rupiah(subtotal) if state["selected"] else "-"

            self.tree.insert("", "end", iid=item_key, values=(
                idx,
                chk_icon,
                state["barcode"],
                state["name"],
                q_orig_str,
                q_ret_str,
                format_rupiah(state["unit_price"]),
                sub_str
            ), tags=(get_zebra_tag(idx - 1),))

        self.lbl_total_refund.configure(text=format_rupiah(total_refund))
        sync_tree_empty_state(self.tree, title='Belum ada data retur', subtitle='Cari nomor struk atau muat ulang daftar retur penjualan.', action_text='Muat Ulang', on_action=self.load_data)

    def _toggle_selected_item(self):
        sel = self.tree.selection()
        if not sel:
            return
        item_key = str(sel[0])
        if item_key in self.return_items_state:
            state = self.return_items_state[item_key]
            if state.get("is_exhausted"):
                messagebox.showinfo("Sudah Diretur", "Barang ini sudah diretur seluruhnya pada transaksi sebelumnya.", parent=self)
                return
            state["selected"] = not state["selected"]
            self._refresh_tree_rows()
            self.tree.selection_set(item_key)

    def _adjust_selected_qty(self, delta: int):
        sel = self.tree.selection()
        if not sel:
            return
        item_key = str(sel[0])
        if item_key in self.return_items_state:
            state = self.return_items_state[item_key]
            if state.get("is_exhausted"):
                return
            unit_str = state.get("unit", "PCS")
            is_dec = is_decimal_unit(unit_str)
            step = 0.5 if is_dec else 1.0
            delta_val = delta * step
            min_q = 0.001 if is_dec else 1.0
            new_qty = round(state["qty_ret"] + delta_val, 3)
            if new_qty < min_q:
                new_qty = min_q
            elif new_qty > state["qty_orig"]:
                new_qty = state["qty_orig"]
                max_str = f"{state['qty_orig']:g}".replace(".", ",")
                messagebox.showwarning(
                    "Batas Maksimum Retur",
                    f"Kuantitas retur tidak boleh melebihi sisa pembelian asli ({max_str} {state['unit']})!",
                    parent=self
                )
            state["qty_ret"] = new_qty
            state["selected"] = True
            self._refresh_tree_rows()
            self.tree.selection_set(item_key)

    def _submit_return(self):
        if not self.current_trx:
            messagebox.showinfo("Pilih Nota", "Cari dan pilih nota transaksi asal terlebih dahulu!", parent=self)
            return

        active_shift = getattr(self.main_app, "active_shift", None) if self.main_app else None
        if not active_shift:
            messagebox.showerror("Shift Kasir Tutup", "Tidak ada shift kasir yang aktif! Harap buka shift kasir terlebih dahulu.", parent=self)
            return

        selected_items = [s for s in self.return_items_state.values() if s["selected"]]
        if not selected_items:
            messagebox.showwarning("Pilih Barang", "Pilih minimal satu barang yang akan diretur (centang pada tabel)!", parent=self)
            return

        total_refund = sum(s["qty_ret"] * s["unit_price"] for s in selected_items)
        reason_val = self.cb_reason.get()
        refund_method_val = self.cb_refund_method.get()
        notes_val = self.ent_notes.get().strip()

        confirm_msg = (
            f"Konfirmasi Retur Penjualan:\n\n"
            f"• No. Nota Asal: {self.current_trx['transaction_no']}\n"
            f"• Jumlah Item: {len(selected_items)} jenis barang\n"
            f"• Total Pengembalian Dana: {format_rupiah(total_refund)}\n"
            f"• Metode Refund: {refund_method_val}\n"
            f"• Alasan: {reason_val}\n\n"
            f"Apakah Anda yakin ingin memproses retur ini?\n"
            f"Stok fisik barang akan otomatis bertambah kembali ke sistem."
        )

        if not messagebox.askyesno("Konfirmasi Retur", confirm_msg, parent=self):
            return

        payload_items = [{
            "product_id": s["product_id"],
            "qty": s["qty_ret"],
            "rack_shelf_id": s.get("rack_shelf_id"),
            "reason": reason_val
        } for s in selected_items]

        shift_id = active_shift["id"]
        store_id = active_shift.get("store_id") or client_config.get("store_id", 1)
        idempotency_key = str(uuid.uuid4())

        self.btn_submit_return.configure(state="disabled", text="Memproses Retur...")

        def _task():
            return api_client.pos_sales_return(
                shift_id=shift_id,
                store_id=store_id,
                transaction_no=self.current_trx["transaction_no"],
                items=payload_items,
                refund_method=refund_method_val,
                notes=notes_val or reason_val,
                idempotency_key=idempotency_key
            )

        def _on_done(res):
            if not self.winfo_exists():
                return

            ret_label = res.get("return_no") if isinstance(res, dict) else None
            ret_no_txt = f" ({ret_label})" if ret_label else ""
            ret_sum = (res.get("return_summary") or {}) if isinstance(res, dict) else {}
            pts_restored = int(ret_sum.get("points_restored") or 0)
            cash_ret = float(ret_sum.get("cash_refund_amount") if ret_sum.get("cash_refund_amount") is not None else total_refund)
            pt_msg = f"\nPoin Dikembalikan ke Member: +{pts_restored:,} Poin." if pts_restored > 0 else ""

            messagebox.showinfo(
                "Retur Sukses",
                f"Retur penjualan berhasil diproses{ret_no_txt}!\n\n"
                f"Dana sebesar {format_rupiah(cash_ret)} telah dikeluarkan ({ret_sum.get('refund_method', refund_method_val)}).{pt_msg}\n"
                f"Stok barang telah berhasil dikembalikan ke toko.",
                parent=self
            )

            # Kirim Notifikasi Telegram Retur Penjualan (Kasir Refund)
            try:
                from desktop.telegram_notifier import send_sales_return_notification
                store_name = client_config.get("store_name", "TOKOKU POS")
                proc_by = "-"
                cu = getattr(self.main_app, "current_user", None) if self.main_app else None
                if isinstance(cu, dict):
                    proc_by = cu.get("full_name") or cu.get("username") or "-"
                send_sales_return_notification(
                    store_name=store_name,
                    return_no=str(ret_label or "SRET-Baru"),
                    trx_ref=str(self.current_trx.get("transaction_no", "-")),
                    customer_name=str(self.current_trx.get("customer_name", "Umum")),
                    cashier_name=proc_by,
                    reason=str(reason_val),
                    items_summary=[{
                        "name": s.get("name") or s.get("product_name") or f"Produk #{s['product_id']}",
                        "qty": s.get("qty_ret", 0),
                        "unit": s.get("unit", "PCS"),
                        "subtotal": float(s.get("qty_ret", 0)) * float(s.get("unit_price", 0)),
                    } for s in selected_items],
                    total_refund=float(ret_sum.get("total_refund_amount") if ret_sum.get("total_refund_amount") is not None else (cash_ret + pts_restored))
                )
            except Exception as tg_err:
                logger.warning(f"[Telegram Sales Return Error]: {tg_err}")

            if self.main_app and hasattr(self.main_app, "refresh_active_shift"):
                self.main_app.refresh_active_shift()

            self._reset_form()

        def _on_err(err):
            if not self.winfo_exists():
                return
            self.btn_submit_return.configure(state="normal", text="Proses Retur & Pengembalian Dana")
            messagebox.showerror("Gagal Memproses Retur", str(err), parent=self)

        run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)
