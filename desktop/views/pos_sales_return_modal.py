import tkinter as tk
from tkinter import ttk, messagebox
import customtkinter as ctk
import uuid

from desktop.styles import (
    BG_ERROR,
    BG_INPUT_FIELD,
    BG_INPUT_MUTED,
    BG_MODAL_CARD,
    BG_SUCCESS,
    BORDER_DEFAULT,
    COLOR_BLUE,
    COLOR_GREEN,
    COLOR_PRIMARY,
    COLOR_RED,
    FONT_NAME,
    TEXT_MUTED,
    TEXT_PLACEHOLDER,
    TEXT_PRIMARY,
    attach_focus_lifecycle,
    format_rupiah,
    get_zebra_tag,
    setup_treeview_zebra_striping,
)
from desktop.design_system import FONT_BODY, FONT_CAPTION, FONT_EMPHASIS, FONT_LABEL, auto_wrap_label
from desktop.locale_id import is_decimal_unit
from desktop.spacing import SP_0, SP_10, SP_12, SP_16, SP_2, SP_4, SP_6, SP_8
from desktop.api_client import api_client, run_in_background
from desktop.config import client_config
from desktop.views.button_helper import (
    UIButton, create_btn_primary, create_btn_success, create_btn_danger,
    create_btn_secondary, create_btn_warning, create_btn_outline
)
from desktop.views.modal_helper import StandardModal

class POSSalesReturnModal(StandardModal):
    """
    ⚡ PHASE UI-2 (UI-001): Antarmuka Resmi Retur Penjualan Kasir (Sales Return Modal).
    Memungkinkan kasir:
    1. Mencari nota struk transaksi asal berdasarkan nomor transaksi / barcode nota.
    2. Menampilkan informasi transaksi asal (Waktu, Kasir, Pelanggan, Total).
    3. Memilih barang yang dikembalikan dengan batasan kuantitas asli.
    4. Memilih alasan retur dan metode pengembalian uang (Refund Method).
    5. Menghitung otomatis total dana yang harus dikembalikan ke pembeli.
    6. Mengeksekusi retur secara atomik ke backend /api/pos/return.
    """
    def __init__(self, parent, main_app=None, on_completed=None):
        self.main_app = main_app
        self.current_trx = None
        self.return_items_state = {}  # {product_id: {"qty": int, "max": int, "price": float, "name": str, "selected": bool}}

        screen_w = parent.winfo_screenwidth() if hasattr(parent, "winfo_screenwidth") else 1024
        screen_h = parent.winfo_screenheight() if hasattr(parent, "winfo_screenheight") else 768

        width = min(960, max(780, screen_w - 60))
        height = min(620, max(480, screen_h - 130))

        super().__init__(
            parent,
            title="Retur Penjualan Konsumen (Sales Return)",
            width=width,
            height=height,
            icon_symbol="",
            subtitle="Pencarian Nota Struk Asal, Pemilihan Item, & Pengembalian Dana Kasir",
            resizable=True,
            on_close=on_completed
        )

        self._build_content()

    def _build_content(self):
        # SCROLLABLE BODY (konten lebih tinggi dari modal => scroll, tombol tetap terlihat)
        body = self.card_container
        scroll = tk.Canvas(body, bg=BG_MODAL_CARD, highlightthickness=0)
        vbar = ttk.Scrollbar(body, orient="vertical", command=scroll.yview)
        scroll.configure(yscrollcommand=vbar.set)
        vbar.pack(side="right", fill="y")
        scroll.pack(side="left", fill="both", expand=True)

        inner = tk.Frame(scroll, bg=BG_MODAL_CARD)
        inner_id = scroll.create_window((0, 0), window=inner, anchor="nw")

        def _on_inner_cfg(_e=None):
            scroll.configure(scrollregion=scroll.bbox("all"))

        def _on_canvas_cfg(e):
            scroll.itemconfigure(inner_id, width=max(1, e.width))

        def _on_wheel(e):
            try:
                if e.delta:
                    scroll.yview_scroll(int(-1 * (e.delta / 120)), "units")
                else:
                    scroll.yview_scroll(-1 if e.num == 4 else 1, "units")
            except Exception:
                pass

        inner.bind("<Configure>", _on_inner_cfg)
        scroll.bind("<Configure>", _on_canvas_cfg)
        for w in (scroll, inner, self.bottom_bar):
            w.bind("<Enter>", lambda e: scroll.bind_all("<MouseWheel>", _on_wheel))
            w.bind("<Leave>", lambda e: scroll.unbind_all("<MouseWheel>"))
        self.bind("<Destroy>", self._on_destroy_cleanup)

        card = inner

        # Validasi Shift Kasir
        active_shift = getattr(self.main_app, "active_shift", None) if self.main_app else None
        if not active_shift:
            warn_box = tk.Frame(card, bg=BG_ERROR, padx=SP_12, pady=SP_10, relief="solid", bd=1, highlightbackground=COLOR_RED)
            warn_box.pack(fill="x", padx=SP_12, pady=SP_10)
            lbl_warn = tk.Label(
                warn_box,
                text="PERINGATAN: Sesi Shift Kasir belum dibuka! Retur penjualan hanya dapat diproses saat ada Shift Kasir aktif.",
                font=FONT_EMPHASIS, fg=COLOR_RED, bg=BG_ERROR, anchor="w"
            )
            lbl_warn.pack(anchor="w")
            auto_wrap_label(lbl_warn)

        # --- 1. SECTION PENCARIAN NOTA STRUK ---
        search_card = tk.Frame(card, bg=BG_INPUT_MUTED, padx=SP_12, pady=SP_8, relief="solid", bd=1, highlightbackground=BORDER_DEFAULT)
        search_card.pack(fill="x", padx=SP_12, pady=(SP_10, SP_6))

        tk.Label(
            search_card, text="No. Struk / Nota Transaksi Asal *:",
            font=FONT_EMPHASIS, fg=TEXT_PRIMARY, bg=BG_INPUT_MUTED
        ).pack(side="left", padx=(SP_2, SP_8))

        self.ent_trx_no = ctk.CTkEntry(
            search_card, placeholder_text="Ketik / Scan No. Struk (Contoh: TRX-20260827-0001)...",
            font=FONT_BODY, fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY,
            placeholder_text_color=TEXT_PLACEHOLDER, border_color=BORDER_DEFAULT,
            corner_radius=6, height=32, width=380
        )
        self.ent_trx_no.pack(side="left", fill="x", expand=True, padx=(SP_0, SP_8))
        self.ent_trx_no.bind("<Return>", lambda e: self._do_search_transaction())
        attach_focus_lifecycle(self.ent_trx_no)

        self.btn_search = create_btn_primary(search_card, text="Cari Nota", command=self._do_search_transaction, size="sm")
        self.btn_search.pack(side="left")

        # --- 2. META INFO TRANSAKSI ASAL ---
        self.info_frame = tk.Frame(card, bg=BG_MODAL_CARD, padx=SP_12, pady=SP_4)
        self.info_frame.pack(fill="x", padx=SP_12, pady=(SP_0, SP_4))

        self.lbl_trx_meta = tk.Label(
            self.info_frame, text="Silakan masukkan nomor nota transaksi asal untuk memuat daftar belanjaan.",
            font=(FONT_NAME, 9, "italic"), fg=TEXT_MUTED, bg=BG_MODAL_CARD, anchor="w"
        )
        self.lbl_trx_meta.pack(fill="x")

        # --- 3. TABEL DAFTAR BARANG NOTA ASAL ---
        table_box = tk.Frame(card, bg=BG_MODAL_CARD)
        table_box.pack(fill="both", expand=True, padx=SP_12, pady=SP_4)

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
        self.tree.column("barcode", width=125, anchor="w")
        self.tree.column("name", width=260, anchor="w")
        self.tree.column("qty_orig", width=75, anchor="center")
        self.tree.column("qty_ret", width=75, anchor="center")
        self.tree.column("price", width=110, anchor="e")
        self.tree.column("subtotal", width=120, anchor="e")

        scroll_y = ttk.Scrollbar(table_box, orient="vertical", command=self.tree.yview)
        scroll_x = ttk.Scrollbar(table_box, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=scroll_y.set, xscrollcommand=scroll_x.set)
        setup_treeview_zebra_striping(self.tree)

        scroll_x.pack(side="bottom", fill="x")
        self.tree.pack(side="left", fill="both", expand=True)
        scroll_y.pack(side="right", fill="y")

        self.tree.bind("<Double-1>", lambda e: self._toggle_selected_item())
        self.tree.bind("<space>", lambda e: self._toggle_selected_item())

        # Qty Adjust Toolbar
        adjust_bar = tk.Frame(card, bg=BG_MODAL_CARD, padx=SP_12, pady=SP_2)
        adjust_bar.pack(fill="x", padx=SP_12)

        btn_toggle = create_btn_outline(adjust_bar, text="Centang / Batal Item [Spasi]", command=self._toggle_selected_item, size="sm")
        btn_toggle.pack(side="left", padx=(SP_0, SP_6))

        btn_plus = create_btn_outline(adjust_bar, text="Tambah Qty (+)", command=lambda: self._adjust_selected_qty(1), size="sm")
        btn_plus.pack(side="left", padx=SP_2)

        btn_minus = create_btn_outline(adjust_bar, text="Kurang Qty (-)", command=lambda: self._adjust_selected_qty(-1), size="sm")
        btn_minus.pack(side="left", padx=SP_2)

        tk.Label(
            adjust_bar, text="* Klik ganda atau tekan Spasi untuk mencentang",
            font=(FONT_NAME, 8, "italic"), fg=TEXT_MUTED, bg=BG_MODAL_CARD
        ).pack(side="right")

        # --- 4. FORM ALASAN, REFUND, & TOTAL REFUND CARD ---
        settle_box = tk.Frame(card, bg=BG_INPUT_MUTED, padx=SP_16, pady=SP_8, relief="solid", bd=1, highlightbackground=BORDER_DEFAULT)
        settle_box.pack(fill="x", padx=SP_12, pady=(SP_6, SP_8))

        settle_box.columnconfigure(1, weight=1)
        settle_box.columnconfigure(3, weight=1)

        # Row 0: Alasan Retur & Metode Refund
        tk.Label(settle_box, text="Alasan Retur *:", font=FONT_LABEL, fg=TEXT_PRIMARY, bg=BG_INPUT_MUTED).grid(row=0, column=0, sticky="w", pady=SP_4)
        self.cb_reason = ttk.Combobox(
            settle_box, state="readonly", width=26, font=FONT_CAPTION,
            values=["Barang Rusak / Cacat", "Kemasan Bocor / Pecah", "Kadaluarsa (Expired)", "Salah Varian / Ukuran", "Konsumen Batal Beli", "Lainnya"]
        )
        self.cb_reason.set("Barang Rusak / Cacat")
        self.cb_reason.grid(row=0, column=1, sticky="w", padx=SP_6, pady=SP_4)

        tk.Label(settle_box, text="Cara Pengembalian Dana *:", font=FONT_LABEL, fg=TEXT_PRIMARY, bg=BG_INPUT_MUTED).grid(row=0, column=2, sticky="w", padx=(SP_16, SP_0), pady=SP_4)
        self.cb_refund_method = ttk.Combobox(
            settle_box, state="readonly", width=18, font=FONT_CAPTION,
            values=["CASH", "QRIS", "DEBIT", "CREDIT"]
        )
        self.cb_refund_method.set("CASH")
        self.cb_refund_method.grid(row=0, column=3, sticky="w", padx=SP_6, pady=SP_4)

        # Row 1: Catatan Tambahan & Grand Total Refund Display
        tk.Label(settle_box, text="Catatan / Memo:", font=FONT_LABEL, fg=TEXT_PRIMARY, bg=BG_INPUT_MUTED).grid(row=1, column=0, sticky="w", pady=SP_4)
        self.ent_notes = tk.Entry(settle_box, font=FONT_CAPTION, bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="solid", bd=1)
        self.ent_notes.grid(row=1, column=1, sticky="ew", padx=SP_6, pady=SP_4, ipady=3)

        total_badge = tk.Frame(settle_box, bg=BG_SUCCESS, padx=SP_12, pady=SP_4, relief="solid", bd=1, highlightbackground=COLOR_GREEN)
        total_badge.grid(row=1, column=2, columnspan=2, sticky="ew", padx=SP_6, pady=SP_4)

        tk.Label(total_badge, text="TOTAL DANA DIKEMBALIKAN:", font=(FONT_NAME, 8, "bold"), fg=COLOR_GREEN, bg=BG_SUCCESS).pack(anchor="w")
        self.lbl_total_refund = tk.Label(total_badge, text="Rp 0", font=(FONT_NAME, 14, "bold"), fg=COLOR_GREEN, bg=BG_SUCCESS)
        self.lbl_total_refund.pack(anchor="e")

        # --- 5. BOTTOM ACTION BUTTON ---
        self.btn_submit_return = create_btn_danger(
            self.bottom_bar, text="Proses Retur & Pengembalian Dana",
            command=self._submit_return, size="sm"
        )
        self.btn_submit_return.pack(side="right", padx=(SP_0, SP_8))

        self.after(60, lambda: self.ent_trx_no.focus_set())

    def _on_destroy_cleanup(self, event=None):
        if event is None or event.widget == self:
            try:
                self.unbind_all("<MouseWheel>")
            except Exception:
                pass

    def destroy(self):
        self._on_destroy_cleanup()
        super().destroy()

    def _do_search_transaction(self):
        trx_no = self.ent_trx_no.get().strip()
        if not trx_no:
            messagebox.showinfo("Cari Nota", "Ketikkan nomor nota transaksi terlebih dahulu!", parent=self)
            return

        self.btn_search.configure(state="disabled", text="Mencari...")
        self.lbl_trx_meta.configure(text=f"Sedang mencari data nota #{trx_no} dari server...", fg=COLOR_BLUE)

        def _task():
            return api_client.get_pos_transaction(trx_no)

        def _on_done(res):
            if not self.winfo_exists():
                return
            self.btn_search.configure(state="normal", text="Cari Nota")
            if not res or not res.get("transaction_no"):
                self.lbl_trx_meta.configure(text=f"Transaksi #{trx_no} tidak ditemukan!", fg=COLOR_RED)
                messagebox.showerror("Tidak Ditemukan", f"Transaksi dengan nomor '{trx_no}' tidak ditemukan!", parent=self)
                return

            self.current_trx = res
            self._render_transaction_details(res)

        def _on_err(err):
            if not self.winfo_exists():
                return
            self.btn_search.configure(state="normal", text="Cari Nota")
            self.lbl_trx_meta.configure(text=f"Gagal memuat transaksi: {err}", fg=COLOR_RED)
            messagebox.showerror("Gagal", str(err), parent=self)

        run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)

    def _render_transaction_details(self, trx):
        meta_text = (
            f"Nota: {trx.get('transaction_no')} | Waktu: {trx.get('created_at')} |"
            f"Kasir: {trx.get('cashier_name', '-')} | Pelanggan: {trx.get('customer_name', 'Umum')} | "
            f"Metode: {trx.get('payment_method')} | Total Belanja Asli: {format_rupiah(trx.get('grand_total', 0))}"
        )
        self.lbl_trx_meta.configure(text=meta_text, fg=COLOR_PRIMARY, font=FONT_LABEL)

        for r in self.tree.get_children():
            self.tree.delete(r)

        self.return_items_state.clear()
        raw_items = trx.get("items", [])

        for idx, item in enumerate(raw_items, start=1):
            p_id = item.get("product_id") or idx
            item_key = f"{p_id}_{idx}"
            unit_str = item.get("unit") or "PCS"
            qty_orig = round(float(item.get("qty", 1)), 3)
            unit_price = float(
                item.get("net_unit_price") if item.get("net_unit_price") is not None else (
                    item.get("price") if item.get("price") is not None else item.get("sell_price", 0)
                )
            )

            self.return_items_state[item_key] = {
                "key": item_key,
                "product_id": p_id,
                "name": item.get("name", f"Produk #{p_id}"),
                "barcode": item.get("barcode", "-"),
                "unit": unit_str,
                "rack_shelf_id": item.get("rack_shelf_id"),
                "qty_orig": qty_orig,
                "qty_ret": min(1.0 if not is_decimal_unit(unit_str) else 0.5, qty_orig),
                "unit_price": unit_price,
                "selected": False
            }

        self._refresh_tree_rows()

    def _refresh_tree_rows(self):
        for r in self.tree.get_children():
            self.tree.delete(r)

        total_refund = 0.0

        for idx, (item_key, state) in enumerate(self.return_items_state.items(), start=1):
            chk_icon = "Ya" if state["selected"] else "⬜ Tidak"
            subtotal = (state["qty_ret"] * state["unit_price"]) if state["selected"] else 0.0
            if state["selected"]:
                total_refund += subtotal

            qty_orig_str = f"{state['qty_orig']:g}".replace(".", ",")
            qty_ret_str = f"{state['qty_ret']:g}".replace(".", ",")
            self.tree.insert("", "end", iid=item_key, values=(
                idx,
                chk_icon,
                state["barcode"],
                state["name"],
                f"{qty_orig_str} {state['unit']}",
                f"{qty_ret_str} {state['unit']}",
                format_rupiah(state["unit_price"]),
                format_rupiah(subtotal) if state["selected"] else "-"
            ), tags=(get_zebra_tag(idx - 1),))

        self.lbl_total_refund.configure(text=format_rupiah(total_refund))

    def _toggle_selected_item(self):
        sel = self.tree.selection()
        if not sel:
            return
        item_key = str(sel[0])
        if item_key in self.return_items_state:
            self.return_items_state[item_key]["selected"] = not self.return_items_state[item_key]["selected"]
            self._refresh_tree_rows()
            self.tree.selection_set(item_key)

    def _adjust_selected_qty(self, delta):
        sel = self.tree.selection()
        if not sel:
            return
        item_key = str(sel[0])
        if item_key in self.return_items_state:
            state = self.return_items_state[item_key]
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
                    f"Kuantitas retur tidak boleh melebihi jumlah pembelian asli ({max_str} {state['unit']})!",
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
        store_id = client_config.get("store_id", 1)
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
            messagebox.showinfo(
                "Retur Sukses",
                f"Retur penjualan berhasil diproses!\n\n"
                f"Dana sebesar {format_rupiah(total_refund)} telah dikeluarkan ({refund_method_val}).\n"
                f"Stok barang telah berhasil dikembalikan ke toko.",
                parent=self
            )
            if self.main_app and hasattr(self.main_app, "refresh_active_shift"):
                self.main_app.refresh_active_shift()

            self.close_modal()

        def _on_err(err):
            if not self.winfo_exists():
                return
            self.btn_submit_return.configure(state="normal", text="Proses Retur & Pengembalian Dana")
            messagebox.showerror("Gagal Memproses Retur", str(err), parent=self)

        run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)
