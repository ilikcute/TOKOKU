import tkinter as tk
from tkinter import ttk, messagebox
import customtkinter as ctk
import uuid
from datetime import datetime

from desktop.styles import (
    BG_CARD,
    BG_INPUT,
    BG_INPUT_FIELD,
    BG_INPUT_MUTED,
    BG_MAIN,
    BG_SURFACE,
    BG_SURFACE_CARD,
    BG_ERROR,
    BG_SUCCESS,
    BORDER_DEFAULT,
    BORDER_FOCUS,
    COLOR_BLUE,
    COLOR_CYAN,
    COLOR_GREEN,
    COLOR_GREEN_HOVER,
    COLOR_PRIMARY,
    COLOR_PURPLE,
    COLOR_PURPLE_HOVER,
    COLOR_RED,
    COLOR_RED_HOVER,
    COLOR_YELLOW,
    FONT_BOLD,
    FONT_NAME,
    FONT_REGULAR,
    FONT_SMALL,
    FONT_SUBTITLE,
    FONT_TITLE,
    TEXT_MUTED,
    TEXT_ON_DARK,
    TEXT_PLACEHOLDER,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
    attach_focus_lifecycle,
    center_window,
    format_rupiah,
    get_zebra_tag,
    setup_treeview_zebra_striping,
)
from desktop.design_system import FONT_BODY, FONT_CAPTION, FONT_EMPHASIS, FONT_LABEL, FONT_SECTION
from desktop.spacing import SP_0, SP_10, SP_12, SP_16, SP_2, SP_4, SP_6, SP_8
from desktop.api_client import api_client, run_in_background
from desktop.config import client_config
from desktop.views.button_helper import (
    UIButton, create_btn_primary, create_btn_success, create_btn_danger,
    create_btn_secondary, create_btn_warning, create_btn_outline
)


class POSSalesReturnView(tk.Frame):
    """
    ⚡ Halaman Terbuka (Embedded View): Retur Penjualan Konsumen (Sales Return).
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
        self.return_items_state = {}  # {product_id: {"qty": int, "max": int, "price": float, "name": str, "selected": bool}}

        self._build_ui()

    def _build_ui(self):
        container = tk.Frame(self, bg=BG_MAIN, padx=SP_16, pady=SP_12)
        container.pack(fill="both", expand=True)

        # 1. Header Title Card
        header_card = ctk.CTkFrame(container, fg_color=BG_SURFACE, corner_radius=10, border_width=1, border_color=TEXT_MUTED)
        header_card.pack(fill="x", pady=(SP_0, SP_10))

        head_row = tk.Frame(header_card, bg=BG_SURFACE, padx=SP_16, pady=SP_10)
        head_row.pack(fill="x")

        tk.Label(
            head_row,
            text="RETUR PENJUALAN KONSUMEN (SALES RETURN)",
            font=FONT_SECTION,
            fg=COLOR_CYAN,
            bg=BG_SURFACE
        ).pack(side="left")

        btn_new_search = create_btn_secondary(
            head_row, text="↺ Nota Baru / Reset", command=self._reset_form
        )
        btn_new_search.pack(side="right")

        # 2. Main Content Card
        main_card = ctk.CTkFrame(container, fg_color=BG_SURFACE_CARD, corner_radius=10, border_width=1, border_color=BORDER_DEFAULT)
        main_card.pack(fill="both", expand=True)

        card = main_card

        # Validasi Shift Kasir Warning Box
        self.warn_shift_box = tk.Frame(card, bg=BG_ERROR, padx=SP_12, pady=SP_8, relief="solid", bd=1, highlightbackground=COLOR_RED)
        self.lbl_warn_shift = tk.Label(
            self.warn_shift_box,
            text="PERINGATAN: Sesi Shift Kasir belum dibuka! Retur penjualan hanya dapat diproses saat ada Shift Kasir aktif.",
            font=FONT_LABEL, fg=COLOR_RED, bg=BG_ERROR
        )
        self.lbl_warn_shift.pack(anchor="w")

        # --- 1. SECTION PENCARIAN NOTA STRUK ---
        search_card = tk.Frame(card, bg=BG_INPUT_MUTED, padx=SP_16, pady=SP_10, relief="solid", bd=1, highlightbackground=BORDER_DEFAULT)
        search_card.pack(fill="x", padx=SP_12, pady=(SP_12, SP_6))

        tk.Label(
            search_card, text="No. Struk / Nota Transaksi Asal *:",
            font=FONT_EMPHASIS, fg=TEXT_PRIMARY, bg=BG_INPUT_MUTED
        ).pack(side="left", padx=(SP_2, SP_8))

        self.ent_trx_no = ctk.CTkEntry(
            search_card, placeholder_text="Ketik / Scan No. Struk (Contoh: TRX-20260827-0001)...",
            font=FONT_BODY, fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY,
            placeholder_text_color=TEXT_PLACEHOLDER, border_color=BORDER_DEFAULT,
            corner_radius=6, height=32, width=420
        )
        self.ent_trx_no.pack(side="left", fill="x", expand=True, padx=(SP_0, SP_10))
        self.ent_trx_no.bind("<Return>", lambda e: self._do_search_transaction())
        attach_focus_lifecycle(self.ent_trx_no)

        self.btn_search = create_btn_primary(search_card, text="Cari Nota", command=self._do_search_transaction)
        self.btn_search.pack(side="left")

        # --- 2. META INFO TRANSAKSI ASAL ---
        self.info_frame = tk.Frame(card, bg=BG_SURFACE_CARD, padx=SP_12, pady=SP_4)
        self.info_frame.pack(fill="x", padx=SP_12, pady=(SP_0, SP_4))

        self.lbl_trx_meta = tk.Label(
            self.info_frame, text="Silakan masukkan nomor nota transaksi asal untuk memuat daftar belanjaan.",
            font=(FONT_NAME, 9, "italic"), fg=TEXT_MUTED, bg=BG_SURFACE_CARD, anchor="w"
        )
        self.lbl_trx_meta.pack(fill="x")

        # --- 5. BOTTOM ACTION TOOLBAR (Dipack paling dasar agar selalu terlihat) ---
        bottom_bar = tk.Frame(card, bg=BG_SURFACE_CARD, padx=SP_12, pady=SP_6)
        bottom_bar.pack(side="bottom", fill="x", pady=(SP_0, SP_6))

        self.btn_submit_return = create_btn_danger(
            bottom_bar, text="Proses Retur & Pengembalian Dana",
            command=self._submit_return, size="sm"
        )
        self.btn_submit_return.pack(side="right", padx=(SP_6, SP_0))

        btn_cancel = create_btn_outline(
            bottom_bar, text="↺ Reset Form", command=self._reset_form, size="sm"
        )
        btn_cancel.pack(side="right")

        # --- 4. FORM ALASAN, REFUND, & TOTAL REFUND CARD ---
        settle_box = tk.Frame(card, bg=BG_INPUT_MUTED, padx=SP_12, pady=SP_6, relief="solid", bd=1, highlightbackground=BORDER_DEFAULT)
        settle_box.pack(side="bottom", fill="x", padx=SP_12, pady=(SP_4, SP_6))

        settle_box.columnconfigure(1, weight=1)
        settle_box.columnconfigure(3, weight=1)

        # Row 0: Alasan Retur & Metode Refund
        tk.Label(settle_box, text="Alasan Retur *:", font=FONT_LABEL, fg=TEXT_PRIMARY, bg=BG_INPUT_MUTED).grid(row=0, column=0, sticky="w", pady=SP_2)
        self.cb_reason = ttk.Combobox(
            settle_box, state="readonly", width=22, font=FONT_CAPTION,
            values=["Barang Rusak / Cacat", "Kemasan Bocor / Pecah", "Kadaluarsa (Expired)", "Salah Varian / Ukuran", "Konsumen Batal Beli", "Lainnya"]
        )
        self.cb_reason.set("Barang Rusak / Cacat")
        self.cb_reason.grid(row=0, column=1, sticky="w", padx=SP_6, pady=SP_2)

        tk.Label(settle_box, text="Cara Pengembalian Dana *:", font=FONT_LABEL, fg=TEXT_PRIMARY, bg=BG_INPUT_MUTED).grid(row=0, column=2, sticky="w", padx=(SP_12, SP_0), pady=SP_2)
        self.cb_refund_method = ttk.Combobox(
            settle_box, state="readonly", width=14, font=FONT_CAPTION,
            values=["CASH", "QRIS", "DEBIT", "CREDIT"]
        )
        self.cb_refund_method.set("CASH")
        self.cb_refund_method.grid(row=0, column=3, sticky="w", padx=SP_6, pady=SP_2)

        # Row 1: Catatan Tambahan & Grand Total Refund Display
        tk.Label(settle_box, text="Catatan / Memo:", font=FONT_LABEL, fg=TEXT_PRIMARY, bg=BG_INPUT_MUTED).grid(row=1, column=0, sticky="w", pady=SP_2)
        self.ent_notes = tk.Entry(settle_box, font=FONT_CAPTION, bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="solid", bd=1)
        self.ent_notes.grid(row=1, column=1, sticky="ew", padx=SP_6, pady=SP_2, ipady=2)

        total_badge = tk.Frame(settle_box, bg=BG_SUCCESS, padx=SP_12, pady=SP_2, relief="solid", bd=1, highlightbackground=COLOR_GREEN)
        total_badge.grid(row=1, column=2, columnspan=2, sticky="ew", padx=SP_6, pady=SP_2)

        tk.Label(total_badge, text="TOTAL REFUND:", font=(FONT_NAME, 8, "bold"), fg=COLOR_GREEN, bg=BG_SUCCESS).pack(side="left")
        self.lbl_total_refund = tk.Label(total_badge, text="Rp 0", font=(FONT_NAME, 12, "bold"), fg=COLOR_GREEN, bg=BG_SUCCESS)
        self.lbl_total_refund.pack(side="right")

        # Qty Adjust Toolbar (Dipack di atas settle_box)
        adjust_bar = tk.Frame(card, bg=BG_SURFACE_CARD, padx=SP_12, pady=SP_2)
        adjust_bar.pack(side="bottom", fill="x", padx=SP_12, pady=(SP_2, SP_2))

        btn_toggle = create_btn_outline(adjust_bar, text="Centang / Batal Item [Spasi]", command=self._toggle_selected_item, size="sm")
        btn_toggle.pack(side="left", padx=(SP_0, SP_4))

        btn_plus = create_btn_outline(adjust_bar, text="Tambah Qty (+)", command=lambda: self._adjust_selected_qty(1), size="sm")
        btn_plus.pack(side="left", padx=SP_2)

        btn_minus = create_btn_outline(adjust_bar, text="Kurang Qty (-)", command=lambda: self._adjust_selected_qty(-1), size="sm")
        btn_minus.pack(side="left", padx=SP_2)

        tk.Label(
            adjust_bar, text="* Klik ganda atau [Spasi] untuk centang item",
            font=(FONT_NAME, 8, "italic"), fg=TEXT_MUTED, bg=BG_SURFACE_CARD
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
        self.tree.column("qty_orig", width=80, anchor="center")
        self.tree.column("qty_ret", width=80, anchor="center")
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
            self.warn_shift_box.pack(fill="x", padx=SP_12, pady=(SP_10, SP_0), before=self.info_frame)
        else:
            self.warn_shift_box.pack_forget()

        self.after(60, lambda: self.ent_trx_no.focus_set())

    def _reset_form(self):
        self.current_trx = None
        self.return_items_state.clear()
        self.ent_trx_no.delete(0, "end")
        self.ent_notes.delete(0, "end")
        self.cb_reason.set("Barang Rusak / Cacat")
        self.cb_refund_method.set("CASH")
        self.lbl_trx_meta.configure(
            text="Silakan masukkan nomor nota transaksi asal untuk memuat daftar belanjaan.",
            font=(FONT_NAME, 9, "italic"), fg=TEXT_MUTED
        )
        self.lbl_total_refund.configure(text="Rp 0")
        for r in self.tree.get_children():
            self.tree.delete(r)
        self.ent_trx_no.focus_set()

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
            q_orig = item.get("qty", 0)
            u_price = item.get("net_unit_price") if item.get("net_unit_price") is not None else (
                item.get("price") if item.get("price") is not None else item.get("sell_price", 0.0)
            )
            p_name = item.get("product_name") or item.get("name") or "-" 
            bcode = item.get("barcode", "-")
            unit_name = item.get("unit", "PCS")

            self.return_items_state[p_id] = {
                "product_id": p_id,
                "barcode": bcode,
                "name": p_name,
                "unit": unit_name,
                "qty_orig": q_orig,
                "qty_ret": q_orig,  # default set to full original qty when checked
                "unit_price": u_price,
                "selected": False,
                "rack_shelf_id": item.get("rack_shelf_id")
            }

        self._refresh_tree_rows()

    def _refresh_tree_rows(self):
        for r in self.tree.get_children():
            self.tree.delete(r)

        total_refund = 0.0
        for idx, (p_id, state) in enumerate(self.return_items_state.items(), start=1):
            chk_icon = "" if state["selected"] else "⬜"
            subtotal = (state["qty_ret"] * state["unit_price"]) if state["selected"] else 0.0
            if state["selected"]:
                total_refund += subtotal

            self.tree.insert("", "end", iid=str(p_id), values=(
                idx,
                chk_icon,
                state["barcode"],
                state["name"],
                f"{state['qty_orig']} {state['unit']}",
                f"{state['qty_ret']} {state['unit']}" if state["selected"] else "-",
                format_rupiah(state["unit_price"]),
                format_rupiah(subtotal) if state["selected"] else "-"
            ), tags=(get_zebra_tag(idx - 1),))

        self.lbl_total_refund.configure(text=format_rupiah(total_refund))

    def _toggle_selected_item(self):
        sel = self.tree.selection()
        if not sel:
            return
        p_id = int(sel[0])
        if p_id in self.return_items_state:
            self.return_items_state[p_id]["selected"] = not self.return_items_state[p_id]["selected"]
            self._refresh_tree_rows()
            self.tree.selection_set(str(p_id))

    def _adjust_selected_qty(self, delta: int):
        sel = self.tree.selection()
        if not sel:
            return
        p_id = int(sel[0])
        if p_id in self.return_items_state:
            state = self.return_items_state[p_id]
            new_qty = state["qty_ret"] + delta
            if new_qty < 1:
                new_qty = 1
            elif new_qty > state["qty_orig"]:
                new_qty = state["qty_orig"]
                messagebox.showwarning(
                    "Batas Maksimum Retur",
                    f"Kuantitas retur tidak boleh melebihi jumlah pembelian asli ({state['qty_orig']} {state['unit']})!",
                    parent=self
                )
            state["qty_ret"] = new_qty
            state["selected"] = True
            self._refresh_tree_rows()
            self.tree.selection_set(str(p_id))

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

            ret_label = res.get("return_no") if isinstance(res, dict) else None
            ret_no_txt = f" ({ret_label})" if ret_label else ""

            messagebox.showinfo(
                "Retur Sukses",
                f"Retur penjualan berhasil diproses{ret_no_txt}!\n\n"
                f"Dana sebesar {format_rupiah(total_refund)} telah dikeluarkan ({refund_method_val}).\n"
                f"Stok barang telah berhasil dikembalikan ke toko.",
                parent=self
            )

            # Kirim Notifikasi Telegram Retur Penjualan (Kasir Refund)
            try:
                from desktop.telegram_notifier import send_sales_return_notification
                store_name = client_config.get("store_name", "TOKOKU POS")
                proc_by = "-"
                if self.main_app and getattr(self.main_app, "active_user", None):
                    proc_by = (self.main_app.active_user.get("full_name")
                               or self.main_app.active_user.get("username", "-"))
                send_sales_return_notification(
                    store_name=store_name,
                    return_no=str(ret_label or "SRET-Baru"),
                    trx_ref=str(self.current_trx.get("transaction_no", "-")),
                    customer_name=str(self.current_trx.get("customer_name", "Umum")),
                    cashier_name=proc_by,
                    reason=str(reason_val),
                    items_summary=[{
                        "name": s.get("product_name") or f"Produk #{s['product_id']}",
                        "qty": s.get("qty_ret", 0),
                        "unit": s.get("unit", "PCS"),
                        "subtotal": float(s.get("qty_ret", 0)) * float(s.get("unit_price", 0)),
                    } for s in selected_items],
                    total_refund=float(total_refund)
                )
            except Exception as tg_err:
                print(f"[Telegram Sales Return Error]: {tg_err}")

            if self.main_app and hasattr(self.main_app, "refresh_active_shift"):
                self.main_app.refresh_active_shift()

            self._reset_form()

        def _on_err(err):
            if not self.winfo_exists():
                return
            self.btn_submit_return.configure(state="normal", text="Proses Retur & Pengembalian Dana")
            messagebox.showerror("Gagal Memproses Retur", str(err), parent=self)

        run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)
