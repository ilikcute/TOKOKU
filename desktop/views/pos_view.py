# shortcut: fat view file with embedded sub-dialogs, extract to dedicated sub-modules when new features are added
import logging
import re
import textwrap
import tkinter as tk
from tkinter import ttk, messagebox
import customtkinter as ctk
from datetime import datetime
import uuid
import json
import os
from pathlib import Path

logger = logging.getLogger("desktop.pos_view")

from desktop.styles import (
    safe_after,
    BG_ERROR,
    BG_INPUT_FIELD,
    BG_INPUT_MUTED,
    BG_MAIN,
    BG_MODAL_CANVAS,
    BG_STATUS_BAR,
    BG_SUCCESS,
    BG_SURFACE_CARD,
    BG_WARNING,
    BORDER_CONTROL,
    BORDER_DEFAULT,
    BORDER_FOCUS,
    BORDER_SUCCESS_LIGHT,
    BORDER_WARNING_LIGHT,
    COLOR_CYAN,
    COLOR_GREEN,
    COLOR_PRIMARY,
    COLOR_PRIMARY_SOFT,
    COLOR_RED,
    COLOR_SUCCESS,
    COLOR_YELLOW_HOVER,
    FONT_LARGE_TOTAL,
    FONT_NAME,
    FONT_SIZE_BODY,
    FONT_SIZE_H3,
    FONT_SMALL,
    MODAL_MAX_HEIGHT_RATIO,
    _get_monitor_for_window,
    font_px,
    POSNET_GREEN,
    POSNET_NAVY,
    POSNET_NAVY_DARK,
    POSNET_RED,
    POSNET_YELLOW,
    TEXT_ERROR,
    TEXT_MUTED,
    TEXT_ON_DARK,
    TEXT_PLACEHOLDER,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
    TEXT_SLATE_200,
    TEXT_SLATE_400,
    TEXT_SUCCESS,
    TEXT_WARNING,
    attach_focus_lifecycle,
    center_window,
    format_date_id,
    format_rupiah,
    parse_rupiah_input,
    get_now_wib,
    get_today_wib,
    get_zebra_tag,
    is_widget_alive,
    render_qr_pil_image,
    safe_after,
    scale_dpi,
    setup_treeview_zebra_striping,
)
from desktop.locale_id import parse_qty_input
from desktop.design_system import (
    FONT_BODY,
    FONT_CAPTION,
    FONT_EMPHASIS,
    FONT_LABEL,
    FONT_MICRO,
    FONT_PAGE_TITLE,
    FONT_SECTION,
    FONT_SUB_SECTION,
    FlatCardFrame,
    auto_wrap_label,
    ds_search_entry,
    make_toolbar_button,
)
from desktop.spacing import SP_8, SP_16, SP_24
from desktop.views.modal_helper import StandardModal, ScrollableCardFrame
from desktop.api_client import api_client, non_blocking_busy, run_in_background
from desktop.config import client_config, save_client_config
from app.schemas import POS_QTY_CONFIRM_THRESHOLD, is_barcode_like_qty
from app.services.payment_gateway_adapter import build_qris_payload, validate_emvco_qris_payload
from desktop.views.receipt_dialog import ReceiptDialog, format_receipt_text
from desktop.views.supervisor_override_dialog import SupervisorOverrideDialog
from desktop.views.customer_display_view import CustomerDisplayWindow
from desktop.views.button_helper import (
    UIButton, create_btn_primary, create_btn_danger, create_btn_delete_outline,
    create_btn_secondary, create_btn_outline, create_btn_cancel,
    create_btn_refresh
)

# --- M4: Persist pending sales ke disk ---
_PENDING_FILE = Path(os.getenv("APPDATA", Path.home() / "AppData" / "Roaming")) / "TOKOKU" / "pending_sales.json"


def has_pending_sales_on_disk() -> bool:
    """Periksa apakah terdapat antrean transaksi pending di file lokal (untuk penjaga tutup shift)."""
    try:
        if _PENDING_FILE.exists():
            data = json.loads(_PENDING_FILE.read_text(encoding="utf-8"))
            return isinstance(data, list) and len(data) > 0
    except Exception:
        return False
    return False
_SCAN_LAST_QTY_RE = re.compile(r"^\*\s*([^\*]+)$")
_SCAN_MULT_RE = re.compile(r"^([0-9]+(?:[.,][0-9]+)?)\*(.+)$")


def _parse_pos_scan_input(raw_val: str):
    """Urai input kolom scan: '*5' -> ubah qty item terakhir, '5*barcode' -> scan qty 5, lainnya -> scan normal."""
    text = (raw_val or "").strip()
    m_last = _SCAN_LAST_QTY_RE.match(text)
    if m_last:
        return ("set_last_qty", m_last.group(1).strip())
    m_mult = _SCAN_MULT_RE.match(text)
    if m_mult:
        code_part = m_mult.group(2).strip()
        if code_part:
            return ("scan", (code_part, m_mult.group(1).strip()))
    return ("scan", (text, None))

class ProductSearchModal(StandardModal):
    """
    Modal Dialog Pencarian Produk & Katalog Luas & Lebar (Tombol Cepat [F1]).
    Membuka jendela StandardModal berukuran 980x620 pixel agar kasir leluasa
    mencari ribuan produk berdasarkan nama, barcode, atau kategori.
    """
    def __init__(self, parent_pos, initial_query="", initial_qty=None):
        self.parent_pos = parent_pos
        self._initial_qty = initial_qty
        super().__init__(
            parent_pos,
            title="Pencarian Produk & Katalog Barang [F1]",
            width=980,
            height=620,
            min_width=700,
            min_height=480,
            resizable=True,
        )

        self._search_timer = None
        self.products_data = []

        self._build_ui(initial_query)
        self._load_products(initial_query)

    def _build_ui(self, initial_query):
        body = tk.Frame(self.card_container, bg=BG_MODAL_CANVAS, padx=12, pady=8)
        body.pack(fill="both", expand=True)

        # 1. Search Bar Row
        search_row = tk.Frame(body, bg=BG_MODAL_CANVAS)
        search_row.pack(fill="x", pady=(0, 8))

        tk.Label(search_row, text="Cari Produk:", font=FONT_EMPHASIS, fg=TEXT_PRIMARY, bg=BG_MODAL_CANVAS).pack(side="left")
        self.ent_search = ds_search_entry(
            search_row,
            placeholder_text="Ketik nama barang, kode barcode, atau kategori...",
            font=FONT_SECTION,
            width=40,
        )
        self.ent_search.pack(side="left", fill="x", expand=True, padx=(8, 8), ipady=4)
        if initial_query:
            self.ent_search.insert(0, initial_query)
        self.ent_search.bind("<KeyRelease>", self._on_search_keyrelease)
        self.ent_search.bind("<Return>", lambda e: self._on_enter_pressed())
        self.ent_search.bind("<Down>", lambda e: self._focus_table())

        tk.Label(search_row, text="Qty:", font=FONT_EMPHASIS, fg=TEXT_SECONDARY, bg=BG_MODAL_CANVAS).pack(side="left")

        init_qty = str(self._initial_qty).strip() if self._initial_qty else "1"
        if not self._initial_qty and hasattr(self.parent_pos, "ent_qty"):
            init_qty = self.parent_pos.ent_qty.get().strip() or "1"

        self.ent_qty = ds_search_entry(search_row, placeholder="", font=FONT_SECTION, width=6)
        self.ent_qty.pack(side="left", padx=(4, 8), ipady=4)
        self.ent_qty.insert(0, init_qty)

        btn_reset = create_btn_secondary(search_row, text="Reset", command=self._reset_search, size="sm")
        btn_reset.pack(side="left", padx=(0, 4))

        # 2. Main Table Container
        table_frame = tk.Frame(
            body, bg=BG_SURFACE_CARD, relief="flat", bd=0,
            highlightthickness=1, highlightbackground=BORDER_DEFAULT
        )
        table_frame.pack(fill="both", expand=True)

        cols = ("barcode", "name", "category", "price", "stock", "unit")
        self.tree = ttk.Treeview(table_frame, columns=cols, show="headings", selectmode="browse")
        self.tree.heading("barcode", text="PLU / Barcode")
        self.tree.heading("name", text="Deskripsi Nama Produk")
        self.tree.heading("category", text="Kategori")
        self.tree.heading("price", text="Harga Jual (Rp)")
        self.tree.heading("stock", text="Stok Toko")
        self.tree.heading("unit", text="Satuan")

        self.tree.column("barcode", width=scale_dpi(140), anchor="center")
        self.tree.column("name", width=scale_dpi(340), anchor="w")
        self.tree.column("category", width=scale_dpi(140), anchor="w")
        self.tree.column("price", width=scale_dpi(120), anchor="e")
        self.tree.column("stock", width=scale_dpi(90), anchor="center")
        self.tree.column("unit", width=scale_dpi(70), anchor="center")

        scr_y = ttk.Scrollbar(table_frame, orient="vertical", command=self.tree.yview)
        scr_x = ttk.Scrollbar(table_frame, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=scr_y.set, xscrollcommand=scr_x.set)
        setup_treeview_zebra_striping(self.tree)

        scr_y.pack(side="right", fill="y", pady=4, padx=(0, 4))
        scr_x.pack(side="bottom", fill="x", padx=4, pady=(0, 4))
        self.tree.pack(side="left", fill="both", expand=True, padx=(4, 0), pady=4)

        self.tree.bind("<Double-1>", lambda e: self._choose_selected())
        self.tree.bind("<Return>", lambda e: self._choose_selected())

        # 3. Bottom Action Bar (pakai bottom_bar StandardModal)
        self.lbl_status = tk.Label(self.bottom_bar, text="Memuat produk...", font=FONT_SMALL, fg=TEXT_MUTED, bg=self.bottom_bar.cget("bg"))
        self.lbl_status.pack(side="left")
        self.btn_cancel.configure(text="Batal [Esc]")

        btn_select = create_btn_primary(self.bottom_bar, text="Masukkan ke Keranjang [Enter]", command=self._choose_selected, size="md")
        btn_select.pack(side="right", padx=(4, 0))

        safe_after(self, 50, lambda: self.ent_search.focus_set() if is_widget_alive(getattr(self, "ent_search", None)) else None)

    def _focus_table(self):
        children = self.tree.get_children()
        if children:
            self.tree.focus(children[0])
            self.tree.selection_set(children[0])
            self.tree.focus_set()

    def _reset_search(self):
        self.ent_search.delete(0, "end")
        self._load_products("")
        self.ent_search.focus_set()

    def _on_search_keyrelease(self, event=None):
        if event and event.keysym in ("Return", "Up", "Down", "Left", "Right", "Escape", "Tab"):
            return
        if self._search_timer:
            try:
                self.after_cancel(self._search_timer)
            except Exception:
                pass
            self._search_timer = None

        q = self.ent_search.get().strip()
        self._search_timer = safe_after(self, 250, lambda: self._load_products(q))

    def _on_enter_pressed(self):
        children = self.tree.get_children()
        if not children:
            q = self.ent_search.get().strip()
            self._load_products(q)
            return
        selected = self.tree.selection()
        if not selected:
            self.tree.selection_set(children[0])
            self.tree.focus(children[0])
        self._choose_selected()

    def _load_products(self, query=""):
        store_id = client_config.get("store_id", 1)
        q = query.strip()
        limit = 50 if q else 35

        def _fetch():
            return api_client.get_products(store_id=store_id, query=q if q else None, limit=limit, include_forecasting=False)

        def _on_done(products):
            if not is_widget_alive(self):
                return
            self.products_data = products or []
            for r in self.tree.get_children():
                self.tree.delete(r)

            for idx, p in enumerate(self.products_data):
                p_code = p.get("barcode") or p.get("sku") or p.get("code") or f"{p['id']:08d}"
                cat_name = p.get("category_name") or (p.get("category", {}).get("name") if isinstance(p.get("category"), dict) else "-")
                self.tree.insert("", "end", iid=str(p["id"]), values=(
                    p_code,
                    p.get("name", "-"),
                    cat_name,
                    f"{p.get('sell_price', 0):,.0f}".replace(",", "."),
                    f"{p.get('total_stock', 0)}",
                    p.get("unit", "PCS")
                ), tags=(get_zebra_tag(idx),))

            total_found = len(self.products_data)
            if not q:
                self.lbl_status.configure(text=f"Menampilkan {total_found} produk teratas. Ketik nama untuk mencari.")
            else:
                self.lbl_status.configure(text=f"Ditemukan {total_found} produk untuk '{q}'.")

            children = self.tree.get_children()
            if children:
                self.tree.selection_set(children[0])
                self.tree.focus(children[0])

        def _on_error(err):
            if not is_widget_alive(self):
                return
            self.lbl_status.configure(text=f"Gagal mencari produk: {err}")
            messagebox.showerror("Gagal Mencari", f"Gagal mencari produk:\n{err}", parent=self)

        with non_blocking_busy():
            run_in_background(_fetch, on_done=_on_done, on_error=_on_error, root=self)

    def _choose_selected(self):
        selected = self.tree.selection()
        if not selected:
            children = self.tree.get_children()
            if children:
                selected = [children[0]]
            else:
                messagebox.showinfo("Pilih Produk", "Pilih salah satu produk dalam tabel terlebih dahulu.", parent=self)
                return

        prod_id = int(selected[0])
        prod = next((p for p in self.products_data if p["id"] == prod_id), None)
        if not prod:
            return

        unit_str = prod.get("unit") or "PCS"
        raw_qty_str = self.ent_qty.get().strip() or "1"
        if is_barcode_like_qty(raw_qty_str):
            messagebox.showwarning(
                "Kuantitas Tidak Valid",
                "Input 8 digit atau lebih menyerupai nomor barcode. Periksa kembali jumlah barang.",
                parent=self,
            )
            self.ent_qty.focus()
            return
        try:
            qty_val = parse_qty_input(raw_qty_str, unit=unit_str, min_value=0.001)
        except ValueError as e:
            messagebox.showwarning("Kuantitas Tidak Valid", str(e), parent=self)
            self.ent_qty.focus()
            return

        added = self.parent_pos.add_to_cart(prod, qty=qty_val, confirm_parent=self)
        if added is False:
            reason = getattr(self.parent_pos, "_last_cart_reject_reason", "stock")
            if reason == "stock":
                messagebox.showwarning(
                    "Stok Tidak Mencukupi",
                    f"Stok untuk '{prod.get('name', 'Produk')}' KOSONG atau tidak mencukupi di toko ini!\nBarang tidak dapat dimasukkan ke keranjang belanja.",
                    parent=self
                )
            elif reason == "qty":
                self.close_modal()
            return

        if hasattr(self.parent_pos, "lbl_catalog_status"):
            self.parent_pos.lbl_catalog_status.configure(
                text=f"Masuk keranjang ({qty_val}x): {prod.get('name', '')[:25]}"
            )

        self.close_modal()

    def close_modal(self):
        super().close_modal()
        if hasattr(self.parent_pos, "focus_scanner"):
            self.parent_pos.focus_scanner()


class ChangeReturnModal(StandardModal):
    """
    Modal Khusus Uang Kembalian Kasir (Font Besar & Tebal).
    Mempermudah kasir dalam mengambil uang di laci kasir agar perhitungan
    tidak terjadi selisih dan transaksi selesai dengan cepat.
    """
    def __init__(self, parent, change_amount, grand_total=0.0, cash_paid=0.0, on_close=None):
        self.change_amount = float(change_amount)
        self.grand_total = float(grand_total)
        self.cash_paid = float(cash_paid)
        self.on_close = on_close

        super().__init__(
            parent,
            title="Informasi Uang Kembalian Pelanggan",
            width=520,
            height=340,
            min_height=260,
            resizable=False,
            scrollable=False,
            on_close=on_close,
        )

        self._build_ui()
        self._bind_keys()
        self._fit_dialog_geometry()
        self.after_idle(self._fit_dialog_geometry)

    def _fit_dialog_geometry(self):
        try:
            if not self.winfo_exists():
                return
            self.update_idletasks()
            mon_target = self.parent if (self.parent and hasattr(self.parent, "winfo_exists") and self.parent.winfo_exists()) else self
            _mx, _my, _sw, sh = _get_monitor_for_window(mon_target)
            tk_sh = int(self.winfo_screenheight())
            if tk_sh > 0:
                sh = min(sh, tk_sh)
            max_h = max(scale_dpi(280), int(sh * MODAL_MAX_HEIGHT_RATIO))
            req_h = (
                self.card_container.winfo_reqheight()
                + self.bottom_bar.winfo_reqheight()
                + scale_dpi(SP_24 + SP_8)
            )
            target_h = min(max(scale_dpi(260), req_h), max_h)
            self.modal_height = target_h
            self.geometry(f"{self.modal_width}x{target_h}")
            center_window(self, self.modal_width, target_h, self.parent)
        except Exception:
            pass

    def _build_ui(self):
        # 1. Ringkasan Finansial Transaksi
        body = tk.Frame(self.card_container, bg=BG_MODAL_CANVAS)
        body.pack(fill="both", expand=True)

        row_font = font_px(FONT_SIZE_H3)
        row_bold = font_px(FONT_SIZE_H3, "bold")

        r1 = tk.Frame(body, bg=BG_MODAL_CANVAS)
        r1.pack(fill="x", pady=(0, scale_dpi(4)))
        tk.Label(r1, text="Total Tagihan Belanja", font=row_font, fg=TEXT_SECONDARY, bg=BG_MODAL_CANVAS).pack(side="left")
        tk.Label(r1, text=format_rupiah(self.grand_total), font=row_bold, fg=TEXT_PRIMARY, bg=BG_MODAL_CANVAS).pack(side="right")

        r2 = tk.Frame(body, bg=BG_MODAL_CANVAS)
        r2.pack(fill="x", pady=(0, scale_dpi(12)))
        tk.Label(r2, text="Uang Tunai Diterima", font=row_font, fg=TEXT_SECONDARY, bg=BG_MODAL_CANVAS).pack(side="left")
        tk.Label(r2, text=format_rupiah(self.cash_paid), font=row_bold, fg=TEXT_PRIMARY, bg=BG_MODAL_CANVAS).pack(side="right")

        # 2. Panel Kembalian Utama (1 lapis tanpa kotak abu-abu bersarang)
        box_center = tk.Frame(
            body, bg=BG_INPUT_MUTED, bd=0, relief="flat",
            highlightthickness=1, highlightbackground=BORDER_DEFAULT,
            padx=scale_dpi(16), pady=scale_dpi(16),
        )
        box_center.pack(fill="x")

        tk.Label(
            box_center, text="Uang Kembalian yang Harus Diambil dari Laci",
            font=font_px(FONT_SIZE_BODY), fg=TEXT_SECONDARY, bg=BG_INPUT_MUTED
        ).pack(pady=(0, scale_dpi(4)))

        change_str = format_rupiah(self.change_amount) if self.change_amount > 0 else "Rp 0 (Uang Pas)"
        if len(change_str) > 16:
            font_size = 28
        elif len(change_str) >= 13:
            font_size = 32
        elif len(change_str) >= 10:
            font_size = 36
        else:
            font_size = 46

        self.lbl_big_change = tk.Label(
            box_center, text=change_str,
            font=font_px(font_size, "bold"), fg=TEXT_PRIMARY, bg=BG_INPUT_MUTED
        )
        self.lbl_big_change.pack(fill="x", pady=(scale_dpi(4), scale_dpi(8)))

        breakdown_text = self._get_cash_breakdown(int(self.change_amount))
        if breakdown_text:
            tk.Label(
                box_center, text=f"Saran Lembar di Laci: {breakdown_text}",
                font=font_px(FONT_SIZE_BODY), fg=TEXT_SECONDARY, bg=BG_INPUT_MUTED,
                wraplength=scale_dpi(420), justify="center"
            ).pack(fill="x")

        # 3. Hapus tombol Batal beserta wrapper-nya agar tombol utama penuh tanpa kotak abu-abu
        self.btn_cancel.destroy()
        btn_finish = create_btn_primary(
            self.bottom_bar, text="Transaksi Baru [Enter / Spasi / Esc]",
            command=self._close_modal, size="md"
        )
        btn_finish.pack(fill="x")

    def _get_cash_breakdown(self, amount: int) -> str:
        if amount <= 0:
            return "Uang pas, tidak ada kembalian."
        denominations = [
            (100000, "100rb"), (50000, "50rb"), (20000, "20rb"),
            (10000, "10rb"), (5000, "5rb"), (2000, "2rb"),
            (1000, "1rb"), (500, "500"), (200, "200"), (100, "100")
        ]
        parts = []
        rem = amount
        for d_val, d_name in denominations:
            if rem >= d_val:
                cnt = rem // d_val
                rem = rem % d_val
                parts.append(f"{cnt}x {d_name}")
            if len(parts) >= 4:
                break
        return " • ".join(parts) if parts else ""

    def _bind_keys(self):
        self.bind("<Return>", lambda e: self._close_modal())
        self.bind("<KP_Enter>", lambda e: self._close_modal())
        self.bind("<space>", lambda e: self._close_modal())
        self.bind("<Escape>", lambda e: self._close_modal())
        self.focus_set()

    def _close_modal(self):
        self.close_modal()


class HighQtyConfirmModal(StandardModal):
    """Modal konfirmasi qty > batas wajar: default Tidak; Enter, Spasi, dan input scanner tidak boleh menyetujui."""

    def __init__(self, parent, prod_name: str, qty_disp: str, unit_str: str, est_total: str):
        self.confirmed = False
        super().__init__(
            parent,
            title="Konfirmasi Kuantitas Besar",
            width=480,
            height=230,
            min_width=420,
            min_height=200,
            resizable=False,
            scrollable=False,
            show_header=False,
        )
        body = tk.Frame(self.card_container, bg=BG_MODAL_CANVAS)
        body.pack(fill="both", expand=True)

        tk.Label(
            body,
            text="Konfirmasi Kuantitas Besar",
            font=font_px(FONT_SIZE_H3, "bold"),
            fg=TEXT_WARNING,
            bg=BG_MODAL_CANVAS,
            anchor="w",
        ).pack(fill="x", pady=(0, scale_dpi(8)))

        tk.Label(
            body,
            text=(
                f"Anda akan memasukkan {qty_disp} {unit_str} untuk '{prod_name}' "
                f"(estimasi {est_total}).\n\n"
                "Pastikan ini bukan salah ketik atau hasil scan barcode."
            ),
            font=FONT_BODY,
            fg=TEXT_PRIMARY,
            bg=BG_MODAL_CANVAS,
            justify="left",
            anchor="w",
            wraplength=scale_dpi(430),
        ).pack(fill="x", pady=(0, scale_dpi(8)))

        tk.Label(
            body,
            text="Klik tombol 'Ya, Lanjutkan' untuk menyetujui. Enter atau input scanner akan membatalkan.",
            font=FONT_SMALL,
            fg=TEXT_MUTED,
            bg=BG_MODAL_CANVAS,
            justify="left",
            anchor="w",
            wraplength=scale_dpi(430),
        ).pack(fill="x")

        self.btn_cancel.configure(text="Tidak (Batal)", command=self._reject)
        self.btn_confirm = create_btn_primary(
            self.bottom_bar,
            text="Ya, Lanjutkan",
            command=self._approve,
            size="sm",
        )
        self.btn_confirm.configure(takefocus=0)
        self.btn_confirm.pack(side="right", padx=(scale_dpi(8), 0))

        for seq in ("<Return>", "<KP_Enter>", "<Escape>"):
            self.bind(seq, self._reject)
            self.btn_cancel.bind(seq, self._reject)
        self.bind("<Key>", self._on_key)
        self.btn_cancel.bind("<Key>", self._on_key)
        for seq in ("<Return>", "<KP_Enter>", "<space>", "<Key>"):
            self.btn_confirm.bind(seq, lambda _e: "break")

        self.after_idle(
            lambda: self.btn_cancel.focus_set() if is_widget_alive(getattr(self, "btn_cancel", None)) else None
        )

    def _on_key(self, event=None):
        if event is not None and getattr(event, "keysym", "") in ("Return", "KP_Enter", "Escape"):
            return self._reject()
        return "break"

    def _reject(self, _event=None):
        self.confirmed = False
        self.close_modal()
        return "break"

    def _approve(self):
        self.confirmed = True
        self.close_modal()


class PromoDetailModal(StandardModal):
    """
    Modal Dialog Detail & Mekanisme Promosi (StandardModal scrollable dengan ttk.Scrollbar terpadu).
    """
    def __init__(self, parent_pos, promo_data):
        self.parent_pos = parent_pos
        self.promo = promo_data
        pname = promo_data.get("name", "Promo")
        pcode = promo_data.get("code", "-")
        start_d = promo_data.get("start_date") or "-"
        end_d = promo_data.get("end_date") or "-"
        self._wrap_body_labels = []
        self._wrap_scheme_labels = []

        super().__init__(
            parent_pos,
            title=f"Mekanisme & Ketentuan Promo: {pname}",
            width=700,
            height=640,
            min_width=580,
            min_height=500,
            resizable=True,
            scrollable=True,
        )
        self._build_ui()

    def _build_ui(self):
        p = self.promo
        ptype = p.get("promo_type", "DIRECT_DISCOUNT")
        body_wrap = scale_dpi(580)
        scheme_wrap = scale_dpi(460)

        body_scroll = tk.Frame(self.card_container, bg=BG_MODAL_CANVAS, padx=12, pady=12)
        body_scroll.pack(fill="both", expand=True)

        pcode = p.get("code", "-")
        start_d = p.get("start_date") or "-"
        end_d = p.get("end_date") or "-"
        lbl_meta = tk.Label(
            body_scroll,
            text=f"Kode: {pcode}   |   Periode: {start_d} s/d {end_d}   |   Status: Aktif",
            font=FONT_CAPTION, fg=TEXT_SECONDARY, bg=BG_MODAL_CANVAS, anchor="w", justify="left"
        )
        lbl_meta.pack(fill="x", pady=(0, 8))
        auto_wrap_label(lbl_meta)

        # Card A: Rincian Target & Skema Promo
        card_scheme = tk.Frame(
            body_scroll, bg=BG_SURFACE_CARD, relief="flat", bd=0,
            highlightthickness=1, highlightbackground=BORDER_DEFAULT
        )
        card_scheme.pack(fill="x", pady=(0, 8))

        tk.Label(card_scheme, text="Rincian Skema Promosi", font=FONT_EMPHASIS, fg=TEXT_PRIMARY, bg=BG_SURFACE_CARD).pack(anchor="w", padx=12, pady=(8, 4))

        grid_f = tk.Frame(card_scheme, bg=BG_SURFACE_CARD)
        grid_f.pack(fill="x", padx=12, pady=(0, 8))
        grid_f.columnconfigure(1, weight=1)

        def _add_row(r_idx, label, val_text, val_fg=TEXT_PRIMARY, val_bold=False):
            tk.Label(grid_f, text=label, font=FONT_CAPTION, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).grid(row=r_idx, column=0, sticky="nw", pady=4)
            fnt = FONT_LABEL if val_bold else FONT_CAPTION
            val_lbl = tk.Label(
                grid_f, text=val_text, font=fnt, fg=val_fg, bg=BG_SURFACE_CARD,
                wraplength=scheme_wrap, anchor="w", justify="left",
            )
            val_lbl.grid(row=r_idx, column=1, sticky="ew", padx=(8, 0), pady=4)
            self._wrap_scheme_labels.append(val_lbl)

        row_c = 0
        if ptype == "BUY_X_GET_Y":
            type_label = "Beli X Gratis Y (Buy X Get Y / BOGO)"
            _add_row(row_c, "Tipe Promosi:", type_label, val_fg=COLOR_CYAN, val_bold=True)
            row_c += 1

            prod_n = p.get("product_name") or "Produk Target"
            prod_bc = p.get("product_barcode") or "-"
            min_q = p.get("min_purchase_qty", 1) or 1
            _add_row(row_c, "Produk Target Beli:", f"{prod_n} (Barcode: {prod_bc})", val_bold=True)
            row_c += 1
            _add_row(row_c, "Syarat Minimal Beli:", f"{min_q} pcs per transaksi", val_fg=COLOR_PRIMARY, val_bold=True)
            row_c += 1

            rew_n = p.get("reward_product_name") or prod_n
            rew_bc = p.get("reward_product_barcode") or "-"
            rew_q = p.get("reward_qty", 1) or 1
            _add_row(row_c, "Item Hadiah (Gratis):", f"{rew_n} (Barcode: {rew_bc})", val_fg=COLOR_GREEN, val_bold=True)
            row_c += 1
            _add_row(row_c, "Jumlah Hadiah Bonus:", f"{rew_q} pcs GRATIS (Potongan 100% senilai harga barang hadiah)", val_fg=COLOR_GREEN, val_bold=True)
            row_c += 1
        elif ptype == "MIN_PURCHASE":
            _add_row(row_c, "Tipe Promosi:", "Minimal Belanja Nota (Min Purchase)", val_fg=COLOR_CYAN, val_bold=True)
            row_c += 1
            min_s = float(p.get("min_purchase_amount") or 0)
            _add_row(row_c, "Syarat Min Belanja:", format_rupiah(min_s), val_fg=COLOR_PRIMARY, val_bold=True)
            row_c += 1

            disc_p = p.get("discount_percent")
            disc_a = p.get("discount_amount")
            disc_val = f"{disc_p:.0f}%" if disc_p and float(disc_p) > 0 else (format_rupiah(disc_a) if disc_a and float(disc_a) > 0 else "0")
            _add_row(row_c, "Nilai Potongan Diskon:", f"-{disc_val}", val_fg=COLOR_RED, val_bold=True)
            row_c += 1
        else:
            _add_row(row_c, "Tipe Promosi:", "Potongan Langsung (Direct Discount)", val_fg=COLOR_CYAN, val_bold=True)
            row_c += 1
            target_str = p.get("product_name") or (f"Kategori: {p.get('category_name')}" if p.get("category_name") else "Seluruh Produk")
            _add_row(row_c, "Target Produk / Item:", target_str, val_bold=True)
            row_c += 1
            min_q = p.get("min_purchase_qty", 1) or 1
            _add_row(row_c, "Syarat Minimal Beli:", f"{min_q} pcs", val_bold=True)
            row_c += 1

            disc_p = p.get("discount_percent")
            disc_a = p.get("discount_amount")
            disc_val = f"{disc_p:.0f}%" if disc_p and float(disc_p) > 0 else (format_rupiah(disc_a) if disc_a and float(disc_a) > 0 else "0")
            _add_row(row_c, "Besaran Potongan:", f"-{disc_val}", val_fg=COLOR_RED, val_bold=True)
            row_c += 1

        # Card B: Panduan Mekanisme Bagi Kasir
        card_guide = tk.Frame(
            body_scroll, bg=BG_SUCCESS, relief="flat", bd=0,
            highlightthickness=1, highlightbackground=BORDER_SUCCESS_LIGHT
        )
        card_guide.pack(fill="x", pady=(0, 8))

        lbl_guide_title = tk.Label(
            card_guide, text="Panduan Cara Kerja & Mekanisme Kasir", font=FONT_LABEL,
            fg=TEXT_SUCCESS, bg=BG_SUCCESS, anchor="w", justify="left", wraplength=body_wrap,
        )
        lbl_guide_title.pack(anchor="w", padx=12, pady=(8, 4))
        self._wrap_body_labels.append(lbl_guide_title)

        if ptype == "BUY_X_GET_Y":
            prod_n = p.get("product_name") or "Produk Target"
            rew_n = p.get("reward_product_name") or prod_n
            min_q = p.get("min_purchase_qty", 1) or 1
            rew_q = p.get("reward_qty", 1) or 1
            is_same = (p.get("product_id") == p.get("reward_product_id") or not p.get("reward_product_id"))

            if is_same:
                guide_txt = (
                    f"1. Pelanggan membawa total {min_q + rew_q} pcs '{prod_n}'.\n"
                    f"2. Kasir men-scan sebanyak {min_q + rew_q} pcs pada transaksi penjualan.\n"
                    f"3. Sistem POS secara otomatis memberikan potongan senilai 1 pcs barang ({rew_q}x gratis Rp 0) pada subtotal nota.\n"
                    f"4. Pelanggan hanya membayar harga {min_q} pcs barang."
                )
            else:
                guide_txt = (
                    f"1. Pelanggan membeli {min_q} pcs '{prod_n}'.\n"
                    f"2. Kasir juga men-scan {rew_q} pcs produk hadiah '{rew_n}' ke dalam keranjang transaksi.\n"
                    f"3. Sistem POS secara otomatis memotong 100% harga produk hadiah senilai 1 barang gratis (Rp 0).\n"
                    f"4. Jika stok hadiah habis, segera konfirmasi ke supervisor toko."
                )
        elif ptype == "MIN_PURCHASE":
            min_s = float(p.get("min_purchase_amount") or 0)
            guide_txt = (
                f"1. Kasir melayani transaksi belanja seperti biasa.\n"
                f"2. Begitu subtotal transaksi mencapai minimal {format_rupiah(min_s)}, sistem POS langsung menerapkan diskon promosi secara otomatis.\n"
                f"3. Diskon tertera jelas pada kalkulasi total tagihan dan struk belanja."
            )
        else:
            min_q = p.get("min_purchase_qty", 1) or 1
            guide_txt = (
                f"1. Masukkan produk target ke dalam keranjang transaksi.\n"
                f"2. Diskon otomatis aktif ketika jumlah barang mencapai minimal {min_q} pcs.\n"
                f"3. Potongan langsung terlihat di kolom Diskon pada daftar transaksi kasir."
            )

        guide_lbl = tk.Label(
            card_guide, text=guide_txt, font=FONT_CAPTION, fg=COLOR_SUCCESS,
            bg=BG_SUCCESS, anchor="w", justify="left", wraplength=body_wrap,
        )
        guide_lbl.pack(fill="x", anchor="w", padx=12, pady=(0, 8))
        self._wrap_body_labels.append(guide_lbl)

        # Card C: Kebijakan Stacking & Floor Price
        card_policy = tk.Frame(
            body_scroll, bg=BG_SURFACE_CARD, relief="flat", bd=0,
            highlightthickness=1, highlightbackground=BORDER_DEFAULT
        )
        card_policy.pack(fill="x", pady=(0, 4))

        tk.Label(card_policy, text="Kebijakan Stacking & Jagaan Margin", font=FONT_EMPHASIS, fg=TEXT_PRIMARY, bg=BG_SURFACE_CARD).pack(anchor="w", padx=12, pady=(8, 4))
        pol_grid = tk.Frame(card_policy, bg=BG_SURFACE_CARD)
        pol_grid.pack(fill="x", padx=12, pady=(0, 8))

        stack_txt = "Boleh Digabung dengan Diskon Member" if p.get("is_stackable") else "Tidak Boleh Ditumpuk Diskon Member (Berdiri Sendiri)"
        floor_txt = "Aktif (Harga Akhir Tidak Boleh Lebih Rendah dari HPP Modal)" if p.get("floor_price_protection", True) else "Nonaktif"
        tier_txt = f"Target Member: {p.get('target_tier', 'ALL')}"

        for pol_text, pol_fg in (
            (f"• Stacking Member: {stack_txt}", TEXT_SECONDARY),
            (f"• Proteksi Margin HPP: {floor_txt}", COLOR_PRIMARY),
            (f"• Hak Member Tier: {tier_txt}", TEXT_MUTED),
        ):
            pol_lbl = tk.Label(
                pol_grid, text=pol_text, font=FONT_SMALL, fg=pol_fg,
                bg=BG_SURFACE_CARD, anchor="w", justify="left", wraplength=body_wrap,
            )
            pol_lbl.pack(fill="x", anchor="w", pady=0)
            self._wrap_body_labels.append(pol_lbl)

        def _sync_wrap(event):
            if not is_widget_alive(self) or event.widget is not self or event.width < 200:
                return
            w_body = max(scale_dpi(320), event.width - scale_dpi(96))
            w_scheme = max(scale_dpi(220), event.width - scale_dpi(210))
            for lbl in self._wrap_body_labels:
                if is_widget_alive(lbl):
                    lbl.configure(wraplength=w_body)
            for lbl in self._wrap_scheme_labels:
                if is_widget_alive(lbl):
                    lbl.configure(wraplength=w_scheme)

        self.bind("<Configure>", _sync_wrap)

        # 3. Action Buttons pada bottom_bar StandardModal
        self.btn_cancel.configure(text="Tutup [Esc]")
        if p.get("product_id"):
            if ptype == "BUY_X_GET_Y":
                btn_pkg = create_btn_primary(self.bottom_bar, text="Masukkan Paket Promo ke Keranjang", command=self._add_bundle_to_cart, size="md")
                btn_pkg.pack(side="right", padx=(4, 0))
            else:
                btn_single = create_btn_primary(self.bottom_bar, text="Masukkan Produk ke Keranjang", command=self._add_target_to_cart, size="md")
                btn_single.pack(side="right", padx=(4, 0))

    def _resolve_product_async(self, pid, on_done):
        if not pid:
            on_done(None)
            return
        p = next((x for x in self.parent_pos.products if x["id"] == pid), None)
        if p is not None:
            on_done(p)
            return
        store_id = client_config.get("store_id", 1)
        with non_blocking_busy():
            run_in_background(
                lambda: api_client.scan_product(str(pid), store_id),
                on_done=lambda res: is_widget_alive(self) and on_done(res),
                on_error=lambda _err: is_widget_alive(self) and on_done(None),
                root=self,
            )

    def _add_target_to_cart(self):
        pid = self.promo.get("product_id")
        if not pid:
            messagebox.showinfo("Informasi", "Promosi ini mencakup kategori produk. Silakan scan barcode produk bersangkutan.", parent=self)
            return

        def _after_resolve(p):
            if not p:
                messagebox.showwarning("Produk Belum Terpanggil", "Produk target belum ada di memori kasir, silakan cari di [F1].", parent=self)
                return
            qty = self.promo.get("min_purchase_qty", 1) or 1
            if self.parent_pos.add_to_cart(p, qty=qty):
                self.parent_pos.show_scan_alert(f"{qty}x '{p.get('name')}' berhasil dimasukkan ke keranjang!", is_error=False)
                self.close_modal()

        self._resolve_product_async(pid, _after_resolve)

    def _add_bundle_to_cart(self):
        pid = self.promo.get("product_id")
        if not pid:
            return
        rew_id = self.promo.get("reward_product_id") or pid
        min_q = self.promo.get("min_purchase_qty", 1) or 1
        rew_q = self.promo.get("reward_qty", 1) or 1

        def _apply_bundle(target_p, rew_p):
            if not target_p:
                messagebox.showwarning("Produk Belum Terpanggil", "Produk target belum ada di memori kasir, silakan cari di [F1].", parent=self)
                return
            if rew_id == pid:
                total_q = min_q + rew_q
                if self.parent_pos.add_to_cart(target_p, qty=total_q):
                    self.parent_pos.show_scan_alert(f"Paket Promo: {total_q}x '{target_p.get('name')}' (termasuk {rew_q}x gratis) dimasukkan!", is_error=False)
                    self.close_modal()
            else:
                s1 = self.parent_pos.add_to_cart(target_p, qty=min_q)
                if rew_p:
                    self.parent_pos.add_to_cart(rew_p, qty=rew_q)
                if s1:
                    self.parent_pos.show_scan_alert(f"Paket BOGO: {min_q}x '{target_p.get('name')}' + {rew_q}x Hadiah '{rew_p.get('name') if rew_p else ''}' dimasukkan!", is_error=False)
                    self.close_modal()

        def _after_target(target_p):
            if not target_p:
                _apply_bundle(None, None)
                return
            if rew_id == pid:
                _apply_bundle(target_p, target_p)
            else:
                self._resolve_product_async(rew_id, lambda rew_p: _apply_bundle(target_p, rew_p))

        self._resolve_product_async(pid, _after_target)


class POSView(tk.Frame):
    """
    Tampilan Layar POS Utama Terpadu (Inspirasi Standar Ritel Nasional / Indomaret):
    - Layar Utama (Kiri/Tengah): Daftar Transaksi Keranjang Belanjaan (Hero) + Mekanisme Promo Aktif
    - Layar Bawah: Transaksi Penjualan (Input Barcode [F2] & Qty + Shortcut Aksi)
    - Tombol Cepat [F1]: Membuka Modal Pencarian Produk Luas & Lebar (ProductSearchModal)
    - Layar Kanan: Identitas Transaksi (Pelanggan/Member [F9]) + Modal/Jenis Alat Bayar (Tunai [F4], QRIS [F8], Kartu [F7])
                   dengan Rincian Finansial, Uang Diterima, Kembalian, dan Tombol Eksekusi Bayar [F12 / ENTER]
    """
    def __init__(self, parent, main_app):
        super().__init__(parent, bg=BG_MAIN)
        self.main_app = main_app
        self.cart = []
        self.products = []
        self.categories = []
        self.active_promotions = []
        self.customers = []
        self.selected_customer = None
        self.selected_payment_method = "CASH"
        self.pending_sales = []  # akan di-load dari disk di _load_pending()
        self._search_timer = None
        self._active_checkout_key = None
        self._preview_sync_timer = None
        self._catalog_timer = None
        self._catalog_seq = 0
        self._scan_inflight = False
        self._scan_queue = []
        self.stock_warnings = []
        self.is_checking_out = False
        self._promo_poll_timer = None
        self.promo_list_items = []
        self.dismissed_reward_promo_ids = set()
        # PPN-001 (FASE 3): tarif PPN dari .env / server + total OTORITATIF hasil preview.
        # server_pricing_valid menjadi False setiap keranjang berubah, dan baru True
        # lagi setelah preview untuk keranjang itu tiba (lihat _schedule_.../._on_done).
        self.ppn_rate = float(os.getenv("PPN_RATE", "0.0") or 0.0)
        self.price_includes_tax = os.getenv("PRICE_INCLUDES_TAX", "false").lower() in ("true", "1", "yes")
        self.server_pricing = None
        self.server_pricing_valid = False
        self._cfd_active = client_config.get("cfd_enabled", False)
        self.customer_display = None
        self._active_qris_order_id = None
        self._active_qris_string = None
        self._active_qris_amount = None
        self._qris_modal_ref = None
        self._qris_poll_timer = None

        self._build_ui()
        is_main_window = getattr(main_app, "__class__", None).__name__ == "MainWindow"
        is_unauth_main = is_main_window and getattr(main_app, "current_user", None) is None
        is_pos_active = (getattr(main_app, "active_view_key", None) == "pos") if is_main_window else True
        if not is_unauth_main and is_pos_active:
            self._init_pos_loaded = True
            self.load_catalog()
            self.load_active_promotions()
            self._load_pending()
            self._load_ppn_config()
            if self._cfd_active:
                safe_after(self, 500, self.open_customer_display)
        self._bind_pos_shortcuts()
        self._update_clock()


    # --- M4: Disk Persistence Helpers ---

    def _load_pending(self):
        """Load pending sales dari disk. Filter per shift_id aktif; buang entri shift lama."""
        try:
            if not _PENDING_FILE.exists():
                return
            data = json.loads(_PENDING_FILE.read_text(encoding="utf-8"))
            if not isinstance(data, list):
                return
            current_shift_id = None
            if hasattr(self.main_app, "active_shift") and self.main_app.active_shift:
                current_shift_id = self.main_app.active_shift.get("id")
            if current_shift_id is not None:
                data = [p for p in data if p.get("shift_id") == current_shift_id]
            else:
                # Shift belum buka — simpan semua, biarkan kasir recall setelah buka shift
                pass
            self.pending_sales = data
            count = len(self.pending_sales)
            if count and hasattr(self, "btn_pending"):
                self.btn_pending.configure(text=f"Recall Pending ({count})")
        except Exception:
            self.pending_sales = []

    def _persist_pending(self):
        """Tulis self.pending_sales ke disk JSON secara aman (atomic-ish write)."""
        try:
            _PENDING_FILE.parent.mkdir(parents=True, exist_ok=True)
            tmp = _PENDING_FILE.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.pending_sales, ensure_ascii=False, indent=2), encoding="utf-8")
            tmp.replace(_PENDING_FILE)
        except Exception as e:
            logger.error("[POS Pending Persist Error]: %s", e)

    def _update_clock(self):
        if not is_widget_alive(self):
            return
        now_wib = get_now_wib()
        now_str = f"{format_date_id(now_wib)}   {now_wib.strftime('%H:%M:%S')} WIB"
        if hasattr(self, "lbl_clock"):
            self.lbl_clock.configure(text=now_str)
        safe_after(self, 1000, self._update_clock)

    def load_active_promotions(self, include_customers: bool = True):
        if not getattr(api_client, "token", None):
            return

        def _fetch():
            promos = api_client.get_promotions(is_active=True) or []
            if isinstance(promos, dict):
                promos = promos.get("items") or []
            should_fetch_custs = include_customers or not getattr(self, "customers", None)
            custs = (
                api_client.get_customers(is_active=True)
                if (should_fetch_custs and hasattr(api_client, "get_customers"))
                else None
            )
            return promos, custs

        def _done(res):
            if not is_widget_alive(self):
                return
            if isinstance(res, tuple) and len(res) == 2:
                promos, custs = res
                self.active_promotions = promos
                if custs is not None:
                    self.customers = custs
                self._populate_promo_panel()
                self._sync_bogo_rewards()
                self._recalculate_promos()
                self.render_cart()

        def _on_error(err):
            logger.warning(f"[POS Promo Auto-Poll] Gagal memperbarui promo di latar belakang: {err}")

        with non_blocking_busy():
            run_in_background(_fetch, on_done=_done, on_error=_on_error, root=self)

    def ensure_promo_polling(self):
        """Memastikan background polling promo berjalan jika POS sedang aktif."""
        if getattr(self, "_promo_poll_timer", None) is None:
            self._start_promo_polling()

    def _start_promo_polling(self):
        """
        Auto-polling promosi aktif di background setiap 45 detik.
        OPTIMASI JARINGAN LAN: Polling berkala hanya mengambil daftar promo aktif
        (include_customers=False) HANYA KETIKA halaman POS sedang aktif di layar.
        Jika pengguna sedang berada di Dashboard / Laporan Keuangan / Pembelian / Menu lain,
        polling dilewati agar tidak membebani server dan jaringan.
        """
        app = getattr(self, "main_app", None) or getattr(self, "main_window", None)
        # Hentikan polling background jika pengguna tidak login atau tidak ada token aktif
        if not app or not getattr(app, "current_user", None) or not getattr(api_client, "token", None):
            return

        # Cek apakah POSView sedang aktif ditampilkan ke pengguna
        is_pos_active = bool(app and getattr(app, "active_view_key", None) == "pos")





        if (
            is_pos_active
            and not getattr(self, "is_checking_out", False)
            and not getattr(api_client, "is_maintenance_busy", False)
            and getattr(api_client, "token", None)
            and not getattr(app, "is_standby_active", False)
        ):
            self.load_active_promotions(include_customers=False)
        if is_widget_alive(self):
            self._promo_poll_timer = safe_after(self, 45000, self._start_promo_polling)

    def destroy(self):
        if hasattr(self, "_stop_qris_polling"):
            self._stop_qris_polling()
        if getattr(self, "_promo_poll_timer", None):
            try:
                self.after_cancel(self._promo_poll_timer)
            except Exception:
                pass
            self._promo_poll_timer = None
        if getattr(self, "_cust_lookup_timer", None):
            try:
                self.after_cancel(self._cust_lookup_timer)
            except Exception:
                pass
            self._cust_lookup_timer = None
        if getattr(self, "_preview_sync_timer", None):
            try:
                self.after_cancel(self._preview_sync_timer)
            except Exception:
                pass
            self._preview_sync_timer = None
        if getattr(self, "_search_timer", None):
            try:
                self.after_cancel(self._search_timer)
            except Exception:
                pass
            self._search_timer = None
        if getattr(self, "_catalog_timer", None):
            try:
                self.after_cancel(self._catalog_timer)
            except Exception:
                pass
            self._catalog_timer = None
        super().destroy()

    def close_pos(self):
        """Menutup layar kasir POS dan kembali ke Dashboard / Menu Utama tanpa perlu logout."""
        self._close_qty_editor(commit=False, refocus_scanner=False)
        if self.cart:
            if not messagebox.askyesno(
                "Konfirmasi Tutup Layar Kasir",
                "Keranjang belanja saat ini masih berisi item transaksi!\n\n"
                "Apakah Anda yakin ingin menutup layar kasir dan kembali ke Menu Utama?",
                parent=self
            ):
                return
        self.close_customer_display()
        if hasattr(self.main_app, "close_pos_view"):
            self.main_app.close_pos_view()
        elif hasattr(self.main_app, "switch_to_tab"):
            if hasattr(self.main_app, "exit_kiosk_mode"):
                self.main_app.exit_kiosk_mode()
            dest = "dashboard" if self.main_app.has_permission(["dashboard_analytics"]) else "shift"
            self.main_app.switch_to_tab(dest)

    def toggle_customer_display(self):
        """Toggle aktif/nonaktif Layar Pelanggan (CFD Dual-Monitor)."""
        if self.customer_display and is_widget_alive(self.customer_display):
            self.close_customer_display()
        else:
            self.open_customer_display()

    def open_customer_display(self):
        """Buka jendela Layar Pelanggan pada monitor sekunder / preview."""
        if self.customer_display and is_widget_alive(self.customer_display):
            try:
                self.customer_display.lift()
                self.customer_display.focus_force()
            except Exception:
                pass
            return

        store_name = client_config.get("store_name", "TOKOKU") or "TOKOKU"
        cu = getattr(self.main_app, "current_user", None)
        if isinstance(cu, dict):
            store_name = cu.get("store_name") or store_name
        elif cu:
            store_obj = getattr(cu, "store", None)
            store_name = (getattr(store_obj, "name", None) if store_obj else None) or getattr(cu, "store_name", None) or store_name

        try:
            self.customer_display = CustomerDisplayWindow(
                self,
                on_close=self._on_cfd_closed,
                store_name=store_name
            )
            self._cfd_active = True
            client_config["cfd_enabled"] = True
            save_client_config(client_config)
            if hasattr(self, "btn_toggle_cfd") and is_widget_alive(self.btn_toggle_cfd):
                try:
                    self.btn_toggle_cfd.configure(text="Layar Pelanggan: Aktif")
                    self.btn_toggle_cfd.set_variant("outline_primary")
                except Exception:
                    pass
            self._sync_customer_display()
        except Exception as err:
            logger.error(f"Gagal membuka Customer Display: {err}")
            self.customer_display = None
            self._cfd_active = False

    def close_customer_display(self):
        """Tutup jendela Layar Pelanggan."""
        if self.customer_display and is_widget_alive(self.customer_display):
            try:
                self.customer_display.destroy()
            except Exception:
                pass
        self._on_cfd_closed()

    def _is_cfd_open(self) -> bool:
        cfd = getattr(self, "customer_display", None)
        return bool(cfd and is_widget_alive(cfd))

    def _on_cfd_closed(self):
        """Callback saat jendela CFD ditutup (klik X atau programmatically)."""
        self.customer_display = None
        self._cfd_active = False
        client_config["cfd_enabled"] = False
        save_client_config(client_config)
        if hasattr(self, "btn_toggle_cfd") and is_widget_alive(self.btn_toggle_cfd):
            try:
                self.btn_toggle_cfd.configure(text="Layar Pelanggan: Nonaktif")
                self.btn_toggle_cfd.set_variant("secondary")
            except Exception:
                pass
        if getattr(self, "selected_payment_method", "") == "QRIS" and getattr(self, "cart", None):
            self._update_inline_qris_qr(self._get_grand_total())

    def _sync_customer_display(self):
        """Sinkronisasi data keranjang belanja kasir ke CFD secara real-time."""
        if not self._is_cfd_open():
            return
        cfd = self.customer_display

        if not self.cart:
            store_name = client_config.get("store_name", "TOKOKU") or "TOKOKU"
            app = getattr(self, "main_app", None)
            cu = getattr(app, "current_user", None) if app else None
            if isinstance(cu, dict):
                store_name = cu.get("store_name") or store_name
            elif cu:
                store_obj = getattr(cu, "store", None)
                store_name = (getattr(store_obj, "name", None) if store_obj else None) or getattr(cu, "store_name", None) or store_name
            cfd.show_welcome(store_name)
            return

        subtotal = 0.0
        total_discount = 0.0
        for item in self.cart:
            subtotal += round(item["qty"] * item["sell_price"])
            total_discount += item.get("discount_amount", 0.0)

        if self.cart and self.server_pricing_valid and self.server_pricing:
            if self.server_pricing.get("subtotal") is not None:
                subtotal = float(self.server_pricing["subtotal"])
            if self.server_pricing.get("total_discount") is not None:
                total_discount = float(self.server_pricing["total_discount"])
            tax_val = float(self.server_pricing.get("tax") or 0.0)
            grand_total = float(self.server_pricing.get("grand_total") or 0.0)
        else:
            _, tax_val = self._estimate_tax_local()
            grand_total = self._estimate_grand_total_local()

        if getattr(self, "selected_payment_method", "") == "QRIS" and grand_total > 0:
            self._update_inline_qris_qr(grand_total)
            return

        cashier_name = ""
        app = getattr(self, "main_app", None)
        cu = getattr(app, "current_user", None) if app else None
        if isinstance(cu, dict):
            cashier_name = cu.get("full_name") or cu.get("username") or ""
        elif cu:
            cashier_name = getattr(cu, "full_name", "") or getattr(cu, "username", "")

        cfd.update_cart(
            items=self.cart,
            subtotal=subtotal,
            total_discount=total_discount,
            tax_amount=tax_val,
            grand_total=grand_total,
            cashier_name=cashier_name,
        )

    def _on_promo_listbox_click(self, event=None):
        sel = self.promo_listbox.curselection()
        if not sel:
            return
        idx = sel[0]
        if hasattr(self, "promo_list_items") and idx < len(self.promo_list_items):
            p = self.promo_list_items[idx]
            if p:
                self.open_promo_detail_modal(p)

    def open_promo_detail_modal(self, promo=None):
        if not promo:
            sel = self.promo_listbox.curselection() if hasattr(self, "promo_listbox") else None
            if sel and hasattr(self, "promo_list_items") and sel[0] < len(self.promo_list_items):
                promo = self.promo_list_items[sel[0]]
            if not promo and self.active_promotions:
                promo = self.active_promotions[0]
        if not promo:
            messagebox.showinfo("Promosi", "Tidak ada promosi aktif yang dipilih.", parent=self)
            return
        PromoDetailModal(self, promo)

    def _promo_wrap_chars(self):
        try:
            w = int(self.promo_listbox.winfo_width())
        except Exception:
            w = 0
        if w <= 20:
            w = scale_dpi(200)
        return max(18, int((w - scale_dpi(12)) / max(6.0, scale_dpi(6.8))))

    def _insert_promo_wrapped(self, text, promo_obj=None, indent="   "):
        width_ch = self._promo_wrap_chars()
        lines = textwrap.wrap(str(text), width=width_ch, subsequent_indent=indent) or [""]
        for ln in lines:
            self.promo_listbox.insert("end", ln)
            self.promo_list_items.append(promo_obj)

    def _on_promo_listbox_configure(self, _event=None):
        if not hasattr(self, "promo_listbox") or not is_widget_alive(self.promo_listbox):
            return
        new_ch = self._promo_wrap_chars()
        if abs(new_ch - getattr(self, "_last_promo_wrap_ch", 0)) >= 2:
            self._populate_promo_panel()

    def _populate_promo_panel(self):
        if not hasattr(self, "promo_listbox"):
            return
        self._last_promo_wrap_ch = self._promo_wrap_chars()
        sep_line = "─" * max(12, self._last_promo_wrap_ch - 1)
        self.promo_listbox.delete(0, "end")
        self.promo_list_items = []
        if not self.active_promotions:
            self._insert_promo_wrapped("• Tidak ada promo aktif", None, indent="  ")
            self._insert_promo_wrapped("• Diskon Member: Silver -2% | Gold -5% | Platinum -10%", None, indent="  ")
            return

        for p in self.active_promotions:
            if not p.get("is_active", True):
                continue
            name = p.get("name", "Promo")
            ptype = p.get("promo_type", "DIRECT_DISCOUNT")
            disc_p = p.get("discount_percent")
            disc_a = p.get("discount_amount")

            if ptype == "BUY_X_GET_Y":
                min_q = p.get("min_purchase_qty", 1) or 1
                rew_q = p.get("reward_qty", 1) or 1
                prod_n = p.get("product_name") or "Produk Spesifik"
                rew_n = p.get("reward_product_name") or prod_n

                self._insert_promo_wrapped(f"[BOGO] {name}", p, indent="  ")
                self._insert_promo_wrapped(f"  Beli {min_q}x: {prod_n}", p)
                self._insert_promo_wrapped(f"  Gratis {rew_q}x: {rew_n}", p)
                self._insert_promo_wrapped("  [Klik 2x / Enter Detail]", p)
                self.promo_listbox.insert("end", sep_line)
                self.promo_list_items.append(None)
            elif ptype == "MIN_PURCHASE":
                min_s = float(p.get("min_purchase_amount") or 0)
                disc_str = f"-{disc_p:.0f}%" if disc_p and float(disc_p) > 0 else (f"-{format_rupiah(disc_a)}" if disc_a and float(disc_a) > 0 else "Diskon")
                self._insert_promo_wrapped(f"[MIN BLJ] {name}", p, indent="  ")
                self._insert_promo_wrapped(f"  Min Blj: {format_rupiah(min_s)}", p)
                self._insert_promo_wrapped(f"  Potongan: {disc_str}", p)
                self._insert_promo_wrapped("  [Klik 2x / Enter Detail]", p)
                self.promo_listbox.insert("end", sep_line)
                self.promo_list_items.append(None)
            else: # DIRECT_DISCOUNT
                target_desc = p.get("product_name") or (f"Kategori: {p.get('category_name')}" if p.get('category_name') else "Semua Produk")
                disc_str = f"-{disc_p:.0f}%" if disc_p and float(disc_p) > 0 else (f"-{format_rupiah(disc_a)}" if disc_a and float(disc_a) > 0 else "Diskon")
                min_q = p.get("min_purchase_qty", 1) or 1
                self._insert_promo_wrapped(f"[DISKON] {name} ({disc_str})", p, indent="  ")
                self._insert_promo_wrapped(f"  Target: {target_desc}", p)
                if min_q > 1:
                    self._insert_promo_wrapped(f"  Min: {min_q} pcs", p)
                self._insert_promo_wrapped("  [Klik 2x / Enter Detail]", p)
                self.promo_listbox.insert("end", sep_line)
                self.promo_list_items.append(None)

        self._insert_promo_wrapped("Silver -2% | Gold -5%", None, indent="")
        self._insert_promo_wrapped("Platinum -10%", None, indent="")

    def update_shift_header(self):
        """Memperbarui label info shift aktif pada header kasir secara dinamis (gemini.md Bab 5.3)."""
        if not hasattr(self, "lbl_shift_info") or not self.lbl_shift_info.winfo_exists():
            return
        cashier_name = self.main_app.current_user.get("full_name", "Kasir") if getattr(self.main_app, "current_user", None) else "Kasir"
        station_name = client_config.get("station_id") or client_config.get("register_no") or "POS-01"
        if hasattr(self.main_app, "active_shift") and self.main_app.active_shift:
            sh = self.main_app.active_shift
            shift_reg = sh.get("register_no") or station_name
            reg_info = f"Kasir: {cashier_name} | Shift: #{sh.get('shift_number', 1)} | Station: {shift_reg}"
            info_color = TEXT_SLATE_200
            if sh.get("is_cross_day"):
                reg_info += f" | [PERINGATAN] SHIFT LINTAS HARI ({sh.get('start_date', '')}) - SEGERA TUTUP!"
                info_color = POSNET_YELLOW
        else:
            reg_info = f"Kasir: {cashier_name} | Station: {station_name} | Shift: Belum Buka"
            info_color = POSNET_YELLOW
        self.lbl_shift_info.configure(text=reg_info, fg=info_color)

    def _build_ui(self):
        # 1. TOP HEADER BANNER: INFORMASI KASIR & DIGITAL CLOCK (POS.NET NAVY THEME)
        header_frame = FlatCardFrame(self, fg_color=POSNET_NAVY, corner_radius=4, border_width=1, border_color=POSNET_NAVY_DARK)
        header_frame.pack(fill="x", padx=8, pady=(4, 4))

        h_left = tk.Frame(header_frame, bg=POSNET_NAVY)
        h_left.pack(side="left", padx=8, pady=4)
        tk.Label(h_left, text="Informasi Kasir - TOKOKU", font=FONT_LABEL, fg=TEXT_ON_DARK, bg=POSNET_NAVY).pack(anchor="w")

        self.lbl_shift_info = tk.Label(h_left, text="", font=FONT_MICRO, fg=TEXT_SLATE_200, bg=POSNET_NAVY)
        self.lbl_shift_info.pack(anchor="w")
        self.update_shift_header()

        # Tombol Tutup Kasir / Menu Utama di Header Kanan
        self.btn_close_pos = create_btn_danger(
            header_frame, text="Tutup Kasir / Menu Utama",
            size="sm", command=self.close_pos
        )
        self.btn_close_pos.pack(side="right", padx=(4, 8), pady=4)

        # Tombol Trigger CFD (Customer-Facing Display) Layar Kedua
        cfd_on = getattr(self, "_cfd_active", False)
        cfd_label = "Layar Pelanggan: Aktif" if cfd_on else "Layar Pelanggan: Nonaktif"
        self.btn_toggle_cfd = UIButton(
            header_frame, text=cfd_label,
            variant="outline_primary" if cfd_on else "secondary",
            size="sm", command=self.toggle_customer_display
        )
        self.btn_toggle_cfd.pack(side="right", padx=(4, 4), pady=4)

        h_right = tk.Frame(header_frame, bg=POSNET_NAVY)
        h_right.pack(side="right", padx=8, pady=4)
        self.lbl_clock = tk.Label(h_right, text="--:--:--", font=FONT_EMPHASIS, fg=POSNET_YELLOW, bg=POSNET_NAVY)
        self.lbl_clock.pack(anchor="e")
        tk.Label(h_right, text="Pastikan nominal bayar dan barang belanjaan sesuai", font=FONT_MICRO, fg=TEXT_SLATE_400, bg=POSNET_NAVY).pack(anchor="e")

        # 2. MAIN 2-COLUMN PANED: LEFT (CART + PROMO + INPUT) vs RIGHT (IDENTITY + SETTLEMENT)
        paned = tk.PanedWindow(self, orient="horizontal", bg=BG_MAIN, bd=0, sashwidth=6)
        paned.pack(fill="both", expand=True, padx=8, pady=(0, 4))

        # =========================================================================
        # --- LEFT PANEL: HERO KERANJANG BELANJA, PROMOSI, & TRANSAKSI PENJUALAN ---
        # =========================================================================
        left_frame = FlatCardFrame(paned, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        paned.add(left_frame, minsize=scale_dpi(580), stretch="always")

        # C. PANEL BAWAH: TRANSAKSI PENJUALAN (BARANG, QTY, & SHORTCUT) - DIPACK DULU DI DASAR AGAR TIDAK TERPOTONG
        scan_box = FlatCardFrame(left_frame, fg_color=BG_INPUT_MUTED, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        scan_box.pack(side="bottom", fill="x", padx=8, pady=(0, 4))

        # TOP SUB-SPLIT: PROMOSI (Kiri) & DAFTAR TRANSAKSI (Tengah/Kanan) - MENGISI SISA RUANG ATAS
        cart_promo_paned = tk.PanedWindow(left_frame, orient="horizontal", bg=BG_SURFACE_CARD, bd=0, sashwidth=4)
        cart_promo_paned.pack(side="top", fill="both", expand=True, padx=8, pady=(4, 0))

        # A. PANEL PROMOSI (Kompak agar hemat ruang horizontal)
        self.frame_promo = tk.Frame(
            cart_promo_paned, bg=BG_INPUT_FIELD, bd=0, relief="flat",
            highlightthickness=1, highlightbackground=BORDER_DEFAULT
        )
        cart_promo_paned.add(self.frame_promo, minsize=scale_dpi(180), width=scale_dpi(220), stretch="never")

        p_header = tk.Frame(self.frame_promo, bg=BG_INPUT_FIELD)
        p_header.pack(fill="x", padx=scale_dpi(SP_8), pady=(scale_dpi(SP_8), scale_dpi(SP_8)))
        tk.Label(p_header, text="Mekanisme Promo", font=FONT_LABEL, fg=TEXT_PRIMARY, bg=BG_INPUT_FIELD, anchor="w").pack(fill="x", pady=(0, scale_dpi(4)))

        btn_refresh_p = create_btn_refresh(
            p_header, size="sm",
            command=self.load_active_promotions
        )
        btn_refresh_p.pack(anchor="w")

        btn_promo_detail = create_btn_outline(
            self.frame_promo, text="Detail Promosi [Klik]", size="sm",
            command=lambda: self.open_promo_detail_modal()
        )
        btn_promo_detail.pack(side="bottom", fill="x", padx=scale_dpi(SP_8), pady=scale_dpi(SP_8))

        self.promo_listbox = tk.Listbox(
            self.frame_promo, bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY,
            font=FONT_CAPTION, bd=0, highlightthickness=1,
            highlightbackground=BORDER_DEFAULT, highlightcolor=BORDER_FOCUS,
            selectbackground=COLOR_PRIMARY, selectforeground=TEXT_ON_DARK
        )
        promo_scroll = ttk.Scrollbar(self.frame_promo, orient="vertical", command=self.promo_listbox.yview)
        self.promo_listbox.configure(yscrollcommand=promo_scroll.set)
        self.promo_listbox.pack(side="left", fill="both", expand=True, padx=(4, 0), pady=(0, 0))
        promo_scroll.pack(side="right", fill="y", pady=(0, 0))

        self.promo_listbox.bind("<Double-Button-1>", self._on_promo_listbox_click)
        self.promo_listbox.bind("<Return>", self._on_promo_listbox_click)
        self.promo_listbox.bind("<Configure>", self._on_promo_listbox_configure, add="+")

        # B. PANEL DAFTAR TRANSAKSI (HERO KERANJANG BELANJAAN)
        frame_cart_main = tk.Frame(cart_promo_paned, bg=BG_SURFACE_CARD)
        cart_promo_paned.add(frame_cart_main, minsize=scale_dpi(380), stretch="always")

        cart_title_bar = tk.Frame(frame_cart_main, bg=BG_SURFACE_CARD)
        cart_title_bar.pack(fill="x", pady=(0, 4))
        tk.Label(cart_title_bar, text="Daftar Transaksi Belanja", font=FONT_SUB_SECTION, fg=TEXT_PRIMARY, bg=BG_SURFACE_CARD).pack(side="left")

        cart_box = tk.Frame(frame_cart_main, bg=BG_SURFACE_CARD)
        cart_box.pack(fill="both", expand=True)

        cart_cols = ("no", "barcode", "name", "qty", "unit", "price", "discount", "subtotal")
        self.cart_tree = ttk.Treeview(cart_box, columns=cart_cols, show="headings", selectmode="browse")
        self.cart_tree.heading("no", text="No")
        self.cart_tree.heading("barcode", text="PLU / Barcode")
        self.cart_tree.heading("name", text="Deskripsi Barang")
        self.cart_tree.heading("qty", text="Qty (Edit)")
        self.cart_tree.heading("unit", text="Satuan")
        self.cart_tree.heading("price", text="Harga Satuan")
        self.cart_tree.heading("discount", text="Diskon")
        self.cart_tree.heading("subtotal", text="Total Nilai")

        # Lebar Kolom Dioptimasi secara DPI agar muat nyaman di resolusi laptop/desktop tanpa memotong Total Nilai
        self.cart_tree.column("no", width=scale_dpi(28), anchor="center")
        self.cart_tree.column("barcode", width=scale_dpi(95), anchor="center")
        self.cart_tree.column("name", width=scale_dpi(165), anchor="w")
        self.cart_tree.column("qty", width=scale_dpi(58), anchor="center")
        self.cart_tree.column("unit", width=scale_dpi(42), anchor="center")
        self.cart_tree.column("price", width=scale_dpi(75), anchor="e")
        self.cart_tree.column("discount", width=scale_dpi(65), anchor="e")
        self.cart_tree.column("subtotal", width=scale_dpi(85), anchor="e")

        scroll_cart = ttk.Scrollbar(cart_box, orient="vertical", command=self.cart_tree.yview)
        scroll_cart_x = ttk.Scrollbar(cart_box, orient="horizontal", command=self.cart_tree.xview)
        self.cart_tree.configure(yscrollcommand=scroll_cart.set, xscrollcommand=scroll_cart_x.set)
        setup_treeview_zebra_striping(self.cart_tree)
        self.cart_tree.tag_configure("reward_row", background=BG_SUCCESS, foreground=COLOR_SUCCESS)
        scroll_cart_x.pack(side="bottom", fill="x")
        self.cart_tree.pack(side="left", fill="both", expand=True)
        scroll_cart.pack(side="right", fill="y")

        # Inline Edit Qty & pintasan langsung saat fokus pada tabel keranjang belanja
        self._qty_editor = None
        self._qty_editor_idx = None
        self._qty_editor_closing = False
        self._pending_cart_render = False
        self.cart_tree.bind("<ButtonRelease-1>", self._on_cart_tree_click)
        self.cart_tree.bind("<Double-1>", self._on_cart_tree_double_click)
        self.cart_tree.bind("<Return>", lambda e: (self._start_inline_qty_edit(), "break")[1])
        self.cart_tree.bind("<KP_Enter>", lambda e: (self._start_inline_qty_edit(), "break")[1])
        self.cart_tree.bind("<MouseWheel>", lambda e: self._close_qty_editor(commit=True, refocus_scanner=False))
        self.cart_tree.bind("<Configure>", lambda e: self._close_qty_editor(commit=False, refocus_scanner=False))
        self.cart_tree.bind("<Delete>", lambda e: self._remove_selected_cart())

        # Inline Non-blocking Scan Alert Banner (Merah Halus + Auto Hide)
        self.scan_alert_banner = tk.Frame(scan_box, bg=BG_ERROR, padx=8, pady=4, relief="flat", bd=0, highlightthickness=1, highlightbackground=COLOR_RED)
        self.lbl_scan_alert = tk.Label(self.scan_alert_banner, text="", font=FONT_LABEL, fg=TEXT_ERROR, bg=BG_ERROR)
        self.lbl_scan_alert.pack(side="left", fill="x", expand=True)
        self.btn_close_alert = create_btn_danger(self.scan_alert_banner, text="Batal", size="sm", command=self._hide_scan_alert)
        self.btn_close_alert.pack(side="right")

        # Inline Undo Removal Banner (Kuning Amber + Tombol Batalkan)
        self.undo_banner = tk.Frame(scan_box, bg=BG_WARNING, padx=8, pady=4, relief="flat", bd=0, highlightthickness=1, highlightbackground=COLOR_YELLOW_HOVER)
        self.lbl_undo_text = tk.Label(self.undo_banner, text="", font=FONT_LABEL, fg=COLOR_YELLOW_HOVER, bg=BG_WARNING)
        self.lbl_undo_text.pack(side="left")
        self.btn_undo_action = create_btn_secondary(
            self.undo_banner, text="Batalkan [Ctrl+Z]", size="sm",
            command=self._undo_remove_cart
        )
        self.btn_undo_action.pack(side="left", padx=8)
        self.btn_close_undo = create_btn_secondary(self.undo_banner, text="Batal", size="sm", command=self._hide_undo_banner)
        self.btn_close_undo.pack(side="right")

        self.last_removed_cart_item = None
        self._alert_timer = None
        self._undo_timer = None

        self.row_input = tk.Frame(scan_box, bg=BG_INPUT_MUTED)
        self.row_input.pack(fill="x", padx=scale_dpi(SP_8), pady=(scale_dpi(SP_8), scale_dpi(SP_8)))
        row_input = self.row_input

        tk.Label(row_input, text="Barang [F2]:", font=FONT_EMPHASIS, fg=TEXT_PRIMARY, bg=BG_INPUT_MUTED).pack(side="left", padx=(0, scale_dpi(SP_8)))
        self.ent_scan = ctk.CTkEntry(
            row_input, placeholder_text="Scan barcode, ketik 5*barcode, atau *5 (ubah Qty terakhir) lalu ENTER...",
            font=FONT_SECTION, fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY,
            placeholder_text_color=TEXT_PLACEHOLDER, border_color=BORDER_CONTROL, corner_radius=8, height=scale_dpi(48)
        )
        self.ent_scan.pack(side="left", fill="x", expand=True)
        self.ent_scan.bind("<Return>", lambda e: self._on_enter_pressed())
        self.ent_scan.bind("<KeyRelease>", self._on_scan_keyrelease)
        attach_focus_lifecycle(self.ent_scan)

        # Alias for backward compatibility
        self.ent_search = self.ent_scan

        # Row 2: Action Buttons (F1, F6, F3, F5 | 24px | Del di ujung, semua 40px, jarak 8px)
        row_actions = tk.Frame(scan_box, bg=BG_INPUT_MUTED)
        row_actions.pack(fill="x", padx=scale_dpi(SP_8), pady=(0, scale_dpi(SP_8)))

        make_toolbar_button(
            row_actions, create_btn_secondary, bg=BG_INPUT_MUTED,
            text="[F1] Cari Produk", size="sm", padx=SP_8, gap=SP_8,
            command=self.open_product_search_modal
        )
        make_toolbar_button(
            row_actions, create_btn_secondary, bg=BG_INPUT_MUTED,
            text="[F6] Retur", size="sm", padx=SP_8, gap=SP_8,
            command=self.open_sales_return_modal
        )
        self.btn_pending = make_toolbar_button(
            row_actions, create_btn_outline, bg=BG_INPUT_MUTED,
            text="[F3] Pending", size="sm", padx=SP_8, gap=SP_8,
            command=self._toggle_pending_sales
        )
        make_toolbar_button(
            row_actions, create_btn_outline, bg=BG_INPUT_MUTED,
            text="[F5] Kosongkan", size="sm", padx=SP_8, gap=SP_24,
            command=self._clear_cart
        )
        make_toolbar_button(
            row_actions, create_btn_delete_outline, bg=BG_INPUT_MUTED,
            text="[Del] Hapus", size="sm", padx=SP_8, gap=SP_8,
            command=self._remove_selected_cart
        )

        self.lbl_catalog_status = tk.Label(row_actions, text="Siap scan barcode...", font=FONT_SMALL, fg=TEXT_MUTED, bg=BG_INPUT_MUTED)
        self.lbl_catalog_status.pack(side="right", padx=(scale_dpi(4), 0))

        # Background Treeview Widget untuk kompatibilitas unit test dan caching background
        self._hidden_container = tk.Frame(self)
        cat_cols = ("barcode", "name", "price", "stock")
        self.catalog_tree = ttk.Treeview(self._hidden_container, columns=cat_cols, show="headings", selectmode="browse")
        setup_treeview_zebra_striping(self.catalog_tree)

        # =========================================================================
        # --- RIGHT PANEL: IDENTITAS TRANSAKSI & MODAL ALAT PEMBAYARAN ---
        # =========================================================================
        right_frame = FlatCardFrame(paned, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        paned.add(right_frame, minsize=scale_dpi(380), width=scale_dpi(430), stretch="never")

        # 5. TOMBOL EKSEKUSI BAYAR (48px) & BATAL (40px), jarak 8px - DIPACK PERTAMA AGAR SELALU TERLIHAT
        pay_action_box = tk.Frame(right_frame, bg=BG_SURFACE_CARD)
        pay_action_box.pack(side="bottom", fill="x", padx=scale_dpi(SP_8), pady=(scale_dpi(SP_8), scale_dpi(SP_8)))

        pay_holder = tk.Frame(pay_action_box, height=scale_dpi(48), bg=BG_SURFACE_CARD)
        pay_holder.pack_propagate(False)
        self.btn_execute_pay = create_btn_primary(
            pay_holder, text="[F12 / Enter] Bayar & Cetak Struk",
            command=self._do_execute_checkout, size="lg"
        )
        self.btn_execute_pay.pack(fill="both", expand=True)
        pay_holder.pack(fill="x", pady=(0, scale_dpi(SP_8)))

        cancel_holder = tk.Frame(pay_action_box, height=scale_dpi(40), bg=BG_SURFACE_CARD)
        cancel_holder.pack_propagate(False)
        btn_cancel_trx = create_btn_outline(
            cancel_holder, text="[Esc] Batal / Reset", command=self._clear_cart, size="md"
        )
        btn_cancel_trx.pack(fill="both", expand=True)
        cancel_holder.pack(fill="x")

        # KONTEN DETAIL FINANSIAL & SETTLEMENT DI ATAS TOMBOL BAYAR (scrollable di layar 1366x768)
        right_scroll_container = ScrollableCardFrame(right_frame, bg=BG_SURFACE_CARD, border_width=0)
        right_scroll_container.outer_frame.pack(side="top", fill="both", expand=True, padx=scale_dpi(SP_8), pady=(0, 0))

        # 1. IDENTITAS PELANGGAN [F9]
        card_cust = FlatCardFrame(right_scroll_container, fg_color=BG_INPUT_MUTED, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        card_cust.pack(fill="x", pady=(scale_dpi(SP_8), scale_dpi(SP_16)))

        c_head = tk.Frame(card_cust, bg=BG_INPUT_MUTED)
        c_head.pack(fill="x", padx=scale_dpi(SP_8), pady=(scale_dpi(SP_8), scale_dpi(4)))
        tk.Label(c_head, text="Identitas Pelanggan [F9]", font=FONT_EMPHASIS, fg=TEXT_PRIMARY, bg=BG_INPUT_MUTED).pack(side="left")
        self.lbl_cust_badge = tk.Label(c_head, text="Pelanggan Umum", font=FONT_CAPTION, fg=TEXT_MUTED, bg=BG_INPUT_MUTED)
        self.lbl_cust_badge.pack(side="right")

        c_input_row = tk.Frame(card_cust, bg=BG_INPUT_MUTED)
        c_input_row.pack(fill="x", padx=scale_dpi(SP_8), pady=(0, scale_dpi(SP_8)))
        self.ent_customer = ctk.CTkEntry(
            c_input_row, placeholder_text="No. HP / Kode Member / Umum...", font=FONT_BODY,
            fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, placeholder_text_color=TEXT_PLACEHOLDER,
            border_color=BORDER_CONTROL, corner_radius=8, height=scale_dpi(40)
        )
        self.ent_customer.pack(side="left", fill="x", expand=True, padx=(0, scale_dpi(SP_8)))
        self.ent_customer.insert(0, "Umum")
        self.ent_customer.bind("<KeyRelease>", self._on_customer_change)
        attach_focus_lifecycle(self.ent_customer)

        make_toolbar_button(
            c_input_row, create_btn_secondary, bg=BG_INPUT_MUTED,
            text="Pilih", command=self._show_customer_picker, size="md", side="right"
        )

        # 2. PILIH ALAT BAYAR (TUNAI, QRIS, DEBIT, TRANSFER)
        card_method = FlatCardFrame(right_scroll_container, fg_color=BG_INPUT_MUTED, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        card_method.pack(fill="x", pady=(0, scale_dpi(SP_16)))

        m_head = tk.Frame(card_method, bg=BG_INPUT_MUTED)
        m_head.pack(fill="x", padx=scale_dpi(SP_8), pady=(scale_dpi(SP_8), scale_dpi(4)))
        tk.Label(m_head, text="Pilih Metode Pembayaran", font=FONT_EMPHASIS, fg=TEXT_PRIMARY, bg=BG_INPUT_MUTED).pack(side="left")

        btn_grid = tk.Frame(card_method, bg=BG_INPUT_MUTED)
        btn_grid.pack(fill="x", padx=scale_dpi(SP_8), pady=(0, scale_dpi(SP_8)))

        self.btn_pay_methods = {}
        methods = [
            ("CASH", "Tunai [F4]"),
            ("QRIS", "QRIS [F8]"),
            ("DEBIT", "Debit [F7]"),
            ("CREDIT", "Kredit [Alt+K]"),
            ("POINT", "Poin [Alt+P]"),
            ("SPLIT", "Split Bill [Alt+S]")
        ]
        m_gap = scale_dpi(SP_8)
        for idx, (m_code, m_lbl) in enumerate(methods):
            col = idx % 2
            rw = idx // 2
            mh = tk.Frame(btn_grid, height=scale_dpi(40), bg=BG_INPUT_MUTED)
            mh.pack_propagate(False)
            b = UIButton(
                mh, text=m_lbl, variant="outline_primary" if m_code == "CASH" else "secondary",
                size="sm", command=lambda m=m_code: self.set_payment_method(m)
            )
            if m_code == "CASH":
                b.configure(bg=COLOR_PRIMARY_SOFT, fg=COLOR_PRIMARY, hover_bg=COLOR_PRIMARY_SOFT)
            b.pack(fill="both", expand=True)
            mh.grid(
                row=rw, column=col, sticky="ew",
                padx=(0, m_gap // 2) if col == 0 else (m_gap - m_gap // 2, 0),
                pady=(0, m_gap) if rw < 2 else (0, 0),
            )
            btn_grid.columnconfigure(col, weight=1, uniform="pm")
            self.btn_pay_methods[m_code] = b

        # 3. RINCIAN FINANSIAL & TOTAL TAGIHAN
        card_totals = FlatCardFrame(right_scroll_container, fg_color=BG_INPUT_FIELD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        card_totals.pack(fill="x", pady=(0, scale_dpi(SP_16)))

        t_head = tk.Frame(card_totals, bg=BG_INPUT_FIELD)
        t_head.pack(fill="x", padx=8, pady=(0, 0))
        tk.Label(t_head, text="Rincian Tagihan", font=FONT_LABEL, fg=TEXT_MUTED, bg=BG_INPUT_FIELD).pack(side="left")

        r_sub = tk.Frame(card_totals, bg=BG_INPUT_FIELD)
        r_sub.pack(fill="x", padx=8, pady=0)
        tk.Label(r_sub, text="Subtotal Belanja:", font=FONT_CAPTION, fg=TEXT_SECONDARY, bg=BG_INPUT_FIELD).pack(side="left")
        self.lbl_subtotal = tk.Label(r_sub, text="Rp 0", font=FONT_LABEL, fg=TEXT_PRIMARY, bg=BG_INPUT_FIELD)
        self.lbl_subtotal.pack(side="right")

        r_disc = tk.Frame(card_totals, bg=BG_INPUT_FIELD)
        r_disc.pack(fill="x", padx=8, pady=0)
        tk.Label(r_disc, text="Potongan Diskon:", font=FONT_CAPTION, fg=TEXT_SECONDARY, bg=BG_INPUT_FIELD).pack(side="left")
        self.lbl_discount = tk.Label(r_disc, text="-Rp 0", font=FONT_LABEL, fg=COLOR_RED, bg=BG_INPUT_FIELD)
        self.lbl_discount.pack(side="right")

        # PPN-001 (FASE 3): baris DPP & PPN. Sengaja TIDAK di-pack di sini —
        # hanya dimunculkan saat tarif PPN aktif, sehingga tampilan toko non-PPN
        # tetap persis seperti sebelumnya.
        self.row_dpp = tk.Frame(card_totals, bg=BG_INPUT_FIELD)
        tk.Label(self.row_dpp, text="DPP (Dasar Pengenaan Pajak):", font=FONT_CAPTION, fg=TEXT_SECONDARY, bg=BG_INPUT_FIELD).pack(side="left")
        self.lbl_dpp = tk.Label(self.row_dpp, text="Rp 0", font=FONT_LABEL, fg=TEXT_PRIMARY, bg=BG_INPUT_FIELD)
        self.lbl_dpp.pack(side="right")

        self.row_ppn = tk.Frame(card_totals, bg=BG_INPUT_FIELD)
        self.lbl_ppn_title = tk.Label(self.row_ppn, text="PPN:", font=FONT_CAPTION, fg=TEXT_SECONDARY, bg=BG_INPUT_FIELD)
        self.lbl_ppn_title.pack(side="left")
        self.lbl_ppn = tk.Label(self.row_ppn, text="Rp 0", font=FONT_LABEL, fg=TEXT_PRIMARY, bg=BG_INPUT_FIELD)
        self.lbl_ppn.pack(side="right")

        self.row_ppn_reward = tk.Frame(card_totals, bg=BG_INPUT_FIELD)
        tk.Label(self.row_ppn_reward, text="+ PPN Hadiah Promo:", font=FONT_CAPTION, fg=TEXT_SECONDARY, bg=BG_INPUT_FIELD).pack(side="left")
        self.lbl_ppn_reward = tk.Label(self.row_ppn_reward, text="Rp 0", font=FONT_LABEL, fg=TEXT_PRIMARY, bg=BG_INPUT_FIELD)
        self.lbl_ppn_reward.pack(side="right")

        sep = tk.Frame(card_totals, height=1, bg=BORDER_DEFAULT)
        self.sep_totals = sep
        sep.pack(fill="x", padx=8, pady=0)

        # Banner Total Tagihan: Navy Background + Golden Yellow Bold Text
        banner_total = tk.Frame(card_totals, bg=POSNET_NAVY)
        banner_total.pack(fill="x", padx=0, pady=(0, 0))
        tk.Label(banner_total, text="Total Tagihan", font=FONT_LABEL, fg=TEXT_SLATE_200, bg=POSNET_NAVY).pack(side="left", padx=8, pady=(4, 0))
        self.lbl_grand_total = tk.Label(banner_total, text="Rp 0", font=FONT_LARGE_TOTAL, fg=POSNET_YELLOW, bg=POSNET_NAVY)
        self.lbl_grand_total.pack(side="right", padx=8, pady=0)

        # 4. FORM PEMBAYARAN TERPADU (IN-PLACE SETTLEMENT)
        card_settle = FlatCardFrame(right_scroll_container, fg_color=BG_INPUT_MUTED, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        card_settle.pack(fill="x", pady=(0, 0))

        s_head = tk.Frame(card_settle, bg=BG_INPUT_MUTED)
        s_head.pack(fill="x", padx=8, pady=(0, 0))
        self.lbl_settle_title = tk.Label(s_head, text="Pembayaran Tunai", font=FONT_EMPHASIS, fg=TEXT_PRIMARY, bg=BG_INPUT_MUTED)
        self.lbl_settle_title.pack(side="left")

        # A. INPUT TUNAI
        self.frame_cash_input = tk.Frame(card_settle, bg=BG_INPUT_MUTED)
        self.frame_cash_input.pack(fill="x", padx=scale_dpi(SP_8), pady=(0, scale_dpi(SP_8)))

        tk.Label(self.frame_cash_input, text="Uang Diterima (Rp):", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_INPUT_MUTED).pack(anchor="w", pady=(0, scale_dpi(4)))
        self.ent_cash_paid = ctk.CTkEntry(
            self.frame_cash_input, placeholder_text="0", font=FONT_SECTION,
            fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, border_color=BORDER_CONTROL, corner_radius=8, height=scale_dpi(40)
        )
        self.ent_cash_paid.pack(fill="x", pady=(0, scale_dpi(SP_8)))
        self.ent_cash_paid.bind("<KeyRelease>", lambda e: self._on_cash_paid_change())
        self.ent_cash_paid.bind("<Return>", lambda e: self._do_execute_checkout())
        attach_focus_lifecycle(self.ent_cash_paid)

        quick_row = tk.Frame(self.frame_cash_input, bg=BG_INPUT_MUTED)
        quick_row.pack(fill="x", pady=(0, scale_dpi(SP_8)))
        q_gap = scale_dpi(SP_8)
        for idx, (text_lbl, val_type) in enumerate([("Uang Pas", "EXACT"), ("50rb", 50000), ("100rb", 100000), ("200rb", 200000)]):
            qh = tk.Frame(quick_row, height=scale_dpi(40), bg=BG_INPUT_MUTED)
            qh.pack_propagate(False)
            btn_q = create_btn_secondary(
                qh, text=text_lbl, size="sm", padx=scale_dpi(4),
                command=lambda v=val_type: self._apply_quick_cash(v)
            )
            btn_q.pack(fill="both", expand=True)
            q_left = round(idx * q_gap / 4)
            q_right = round((3 - idx) * q_gap / 4)
            qh.grid(row=0, column=idx, sticky="ew", padx=(q_left, q_right))
            quick_row.columnconfigure(idx, weight=1, uniform="qc")

        # B. INPUT NON-TUNAI & QR CODE QRIS DINAMIS
        self.frame_noncash_input = tk.Frame(card_settle, bg=BG_INPUT_MUTED)

        self.lbl_noncash_info = tk.Label(self.frame_noncash_input, text="Tagihan pas lunas", font=FONT_SMALL, fg=COLOR_CYAN, bg=BG_INPUT_MUTED)
        self.lbl_noncash_info.pack(anchor="w", pady=(0, 0))

        # Box QR Code QRIS (muncul otomatis saat kasir memilih QRIS)
        self.frame_qris_qr_box = tk.Frame(
            self.frame_noncash_input, bg=BG_SURFACE_CARD, relief="flat", bd=0,
            highlightthickness=1, highlightbackground=BORDER_DEFAULT, padx=4, pady=4
        )
        self.lbl_qris_qr_img = tk.Label(self.frame_qris_qr_box, bg=BG_SURFACE_CARD, cursor="hand2")
        self.lbl_qris_qr_img.pack(anchor="center")
        self.lbl_qris_qr_caption = tk.Label(
            self.frame_qris_qr_box, text="Scan QRIS di atas (Klik untuk perbesar)",
            font=FONT_MICRO, fg=POSNET_NAVY, bg=BG_SURFACE_CARD, cursor="hand2"
        )
        self.lbl_qris_qr_caption.pack(anchor="center", pady=(0, 0))
        self.lbl_qris_qr_img.bind("<Button-1>", lambda e: self.open_qris_display_modal())
        self.lbl_qris_qr_caption.bind("<Button-1>", lambda e: self.open_qris_display_modal())

        tk.Label(self.frame_noncash_input, text="Mesin EDC / Bank / RRN QRIS:", font=FONT_SMALL, fg=TEXT_SECONDARY, bg=BG_INPUT_MUTED).pack(anchor="w")
        self.ent_ref_code = ctk.CTkEntry(
            self.frame_noncash_input, placeholder_text="Kode Approval / RRN QRIS / No. Kartu...", font=FONT_BODY,
            fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, border_color=BORDER_CONTROL, corner_radius=8, height=28
        )
        self.ent_ref_code.pack(fill="x", pady=(0, 4))
        attach_focus_lifecycle(self.ent_ref_code)

        # B2. INPUT SPLIT BILL (MULTI-METODE PEMBAYARAN)
        self.frame_split_input = tk.Frame(card_settle, bg=BG_INPUT_MUTED)
        self.split_entries = {}
        split_fields = [
            ("CASH", "Tunai (Rp):"),
            ("QRIS", "QRIS (Rp):"),
            ("DEBIT", "Debit/EDC (Rp):"),
            ("POINT", "Poin Member (1pt=Rp1):"),
            ("CREDIT", "Hutang/Kredit (Rp):")
        ]
        for idx_s, (s_code, s_label) in enumerate(split_fields):
            r_s = tk.Frame(self.frame_split_input, bg=BG_INPUT_MUTED)
            r_s.pack(fill="x", pady=0)
            tk.Label(r_s, text=s_label, font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_INPUT_MUTED, width=18, anchor="w").pack(side="left")
            ent_s = ctk.CTkEntry(
                r_s, placeholder_text="0", font=FONT_EMPHASIS,
                fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, border_color=BORDER_CONTROL, corner_radius=8, height=25
            )
            ent_s.pack(side="left", fill="x", expand=True, padx=(0, 0))
            ent_s.bind("<KeyRelease>", lambda e, sc=s_code: self._on_split_entry_change(sc))
            attach_focus_lifecycle(ent_s)
            self.split_entries[s_code] = ent_s
            btn_rem = create_btn_secondary(
                r_s, text="Sisa", size="sm",
                command=lambda sc=s_code: self._fill_split_remainder(sc)
            )
            btn_rem.pack(side="right")

        self.lbl_split_point_info = tk.Label(
            self.frame_split_input, text="Member Umum (0 Poin tersedia)",
            font=FONT_MICRO, fg=TEXT_MUTED, bg=BG_INPUT_MUTED, anchor="w"
        )
        self.lbl_split_point_info.pack(fill="x", pady=(0, 0))

        self.btn_split_qris_preview = create_btn_secondary(
            self.frame_split_input, text="Tampilkan QR Code Porsi QRIS", size="sm",
            command=lambda: self.open_qris_display_modal(amount_override=self._get_split_amount("QRIS"))
        )
        tk.Label(self.frame_split_input, text="Ref QRIS / EDC Split (Opsional):", font=FONT_SMALL, fg=TEXT_SECONDARY, bg=BG_INPUT_MUTED).pack(anchor="w", pady=(0, 0))
        self.ent_split_ref = ctk.CTkEntry(
            self.frame_split_input, placeholder_text="RRN QRIS / Approval EDC...", font=FONT_CAPTION,
            fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, border_color=BORDER_CONTROL, corner_radius=8, height=25
        )
        self.ent_split_ref.pack(fill="x", pady=(0, 0))
        attach_focus_lifecycle(self.ent_split_ref)

        # C. KEMBALIAN — banner hijau POSNET_GREEN, font besar, teks putih
        self._box_change_bg = POSNET_GREEN
        box_change = tk.Frame(card_settle, bg=POSNET_GREEN, bd=0, relief="flat", cursor="hand2")
        box_change.pack(fill="x", padx=8, pady=(0, 4))
        self._box_change = box_change

        r_chg = tk.Frame(box_change, bg=POSNET_GREEN)
        r_chg.pack(fill="x", padx=8, pady=4)
        self._lbl_kemb_title = tk.Label(
            r_chg, text="Kembalian", font=FONT_LABEL,
            fg=TEXT_ON_DARK, bg=POSNET_GREEN, cursor="hand2"
        )
        self._lbl_kemb_title.pack(side="left")
        self.lbl_change = tk.Label(
            r_chg, text="Rp 0", font=FONT_LARGE_TOTAL,
            fg=TEXT_ON_DARK, bg=POSNET_GREEN, cursor="hand2"
        )
        self.lbl_change.pack(side="right")

        box_change.bind("<Button-1>", lambda e: self.show_change_modal())
        r_chg.bind("<Button-1>", lambda e: self.show_change_modal())
        self._lbl_kemb_title.bind("<Button-1>", lambda e: self.show_change_modal())
        self.lbl_change.bind("<Button-1>", lambda e: self.show_change_modal())

    def _apply_pos_bindtag(self, widget=None):
        """Menyisipkan tag bindframe lokal POS ke seluruh child widget agar event keyboard lokal tertangkap."""
        if widget is None:
            widget = self
        pos_tag = str(self)
        try:
            current_tags = list(widget.bindtags())
            if pos_tag not in current_tags:
                current_tags.insert(1, pos_tag)
                widget.bindtags(tuple(current_tags))
        except Exception:
            pass
        for child in widget.winfo_children():
            self._apply_pos_bindtag(child)

    def _bind_pos_shortcuts(self):
        """Keyboard bindings lokal berlingkup POS view (pengikatan lokal, bukan global)."""
        self._apply_pos_bindtag(self)

        def _wrap(handler):
            def _fn(e):
                try:
                    handler(e) if callable(handler) else handler()
                except Exception:
                    pass
                return "break"
            return _fn

        self.bind("<F1>", _wrap(lambda e: self.open_product_search_modal()))
        self.bind("<F2>", _wrap(lambda e: self.focus_scanner()))
        self.bind("<F3>", _wrap(lambda e: self._toggle_pending_sales()))
        self.bind("<F4>", _wrap(lambda e: self.set_payment_method("CASH")))
        self.bind("<Alt-c>", _wrap(lambda e: self.set_payment_method("CASH")))
        self.bind("<Alt-C>", _wrap(lambda e: self.set_payment_method("CASH")))
        self.bind("<F5>", _wrap(lambda e: self._clear_cart()))
        self.bind("<F6>", _wrap(lambda e: self.open_sales_return_modal()))
        self.bind("<F7>", _wrap(lambda e: self.set_payment_method("DEBIT")))
        self.bind("<F8>", _wrap(lambda e: self.set_payment_method("QRIS")))
        self.bind("<F9>", _wrap(lambda e: self.ent_customer.focus_set()))
        self.bind("<F10>", _wrap(lambda e: self.reprint_last_receipt()))
        self.bind("<Control-d>", _wrap(lambda e: self.toggle_customer_display()))
        self.bind("<Control-D>", _wrap(lambda e: self.toggle_customer_display()))
        def _on_delete_key(e):
            w = e.widget if e is not None else self.focus_get()
            try:
                w_cls = w.winfo_class() if w is not None else ""
            except Exception:
                w_cls = ""
            if w_cls in ("Entry", "TEntry", "Text", "Spinbox", "TCombobox") or isinstance(
                w, (tk.Entry, tk.Text, tk.Spinbox)
            ):
                return None
            try:
                self._remove_selected_cart()
            except Exception:
                pass
            return "break"

        self.bind("<F12>", _wrap(lambda e: self._do_execute_checkout()))
        self.bind("<Delete>", _on_delete_key)
        self.bind("<Alt-k>", _wrap(lambda e: self.set_payment_method("CREDIT")))
        self.bind("<Alt-K>", _wrap(lambda e: self.set_payment_method("CREDIT")))
        self.bind("<Alt-p>", _wrap(lambda e: self.set_payment_method("POINT")))
        self.bind("<Alt-P>", _wrap(lambda e: self.set_payment_method("POINT")))
        self.bind("<Alt-s>", _wrap(lambda e: self.set_payment_method("SPLIT")))
        self.bind("<Alt-S>", _wrap(lambda e: self.set_payment_method("SPLIT")))
        def _on_ctrl_z(e):
            w = e.widget if e is not None else self.focus_get()
            try:
                w_cls = w.winfo_class() if w is not None else ""
            except Exception:
                w_cls = ""
            if w_cls in ("Entry", "TEntry", "Text", "Spinbox", "TCombobox") or isinstance(
                w, (tk.Entry, tk.Text, tk.Spinbox)
            ):
                return None
            try:
                self._undo_remove_cart()
            except Exception:
                pass
            return "break"

        self.bind("<Control-z>", _on_ctrl_z)
        self.bind("<Control-Z>", _on_ctrl_z)
        self.bind("<Escape>", _wrap(lambda e: self._on_escape_pressed()))
        self.bind("<Control-p>", _wrap(lambda e: self.open_promo_detail_modal()))
        self.bind("<Control-P>", _wrap(lambda e: self.open_promo_detail_modal()))

    def _on_escape_pressed(self):
        if getattr(self, "_qty_editor", None) is not None:
            self._close_qty_editor(commit=False, refocus_scanner=True)
            return
        if self.cart:
            self._clear_cart()
        else:
            self.close_pos()

    def show_scan_alert(self, message, is_error=True, is_warning=False):
        """UI-003: Menampilkan banner notifikasi pemindaian barcode non-intrusif."""
        if is_warning:
            bg_col = BG_WARNING
            fg_col = TEXT_WARNING
        elif is_error:
            bg_col = BG_ERROR
            fg_col = TEXT_ERROR
        else:
            bg_col = BG_SUCCESS
            fg_col = TEXT_SUCCESS
        self.scan_alert_banner.configure(bg=bg_col, highlightbackground=fg_col)
        self.lbl_scan_alert.configure(text=message, bg=bg_col, fg=fg_col)
        self.btn_close_alert.configure(bg=bg_col, fg=fg_col)
        self.scan_alert_banner.pack(fill="x", padx=8, pady=(4, 0), before=self.row_input)
        if is_error or is_warning:
            self.bell()
        if hasattr(self, "_alert_timer") and self._alert_timer:
            try:
                self.after_cancel(self._alert_timer)
            except Exception:
                pass
        timeout_ms = 4500 if is_warning else 3500
        self._alert_timer = safe_after(self, timeout_ms, self._hide_scan_alert)

    def _hide_scan_alert(self):
        if hasattr(self, "scan_alert_banner") and self.scan_alert_banner.winfo_ismapped():
            self.scan_alert_banner.pack_forget()

    def show_undo_cart_banner(self, item_name):
        self.undo_banner.configure(bg=BG_WARNING, highlightbackground=COLOR_YELLOW_HOVER)
        self.lbl_undo_text.configure(text=f"'{item_name}' dihapus dari keranjang.", bg=BG_WARNING, fg=COLOR_YELLOW_HOVER)
        self.btn_undo_action.configure(bg=BG_WARNING, fg=COLOR_YELLOW_HOVER, activebackground=BORDER_WARNING_LIGHT)
        self.undo_banner.pack(fill="x", padx=8, pady=(4, 0), before=self.row_input)
        if hasattr(self, "_undo_timer") and self._undo_timer:
            try:
                self.after_cancel(self._undo_timer)
            except Exception:
                pass
        self._undo_timer = safe_after(self, 5000, self._hide_undo_banner)

    def _undo_remove_cart(self):
        if hasattr(self, "last_removed_cart_item") and self.last_removed_cart_item:
            idx, item = self.last_removed_cart_item

            # Validasi ketersediaan stok sebelum memulihkan item
            avail = item.get("available_stock")
            if avail is not None:
                curr_in_cart = sum(i["qty"] for i in self.cart if i["product_id"] == item["product_id"] and not i.get("is_reward"))
                if (curr_in_cart + item.get("qty", 1)) > avail:
                    self.show_scan_alert(
                        f"Tidak dapat memulihkan '{item.get('name', '')}': Stok tersisa hanya {avail:g} {item.get('unit', 'PCS')} (di keranjang sudah {curr_in_cart:g}).",
                        is_error=True
                    )
                    self._hide_undo_banner()
                    self.last_removed_cart_item = None
                    return

            insert_pos = min(idx, len(self.cart))
            self.cart.insert(insert_pos, item)
            self.last_removed_cart_item = None
            self._hide_undo_banner()
            self._invalidate_checkout_key()
            self._sync_bogo_rewards()
            self._recalculate_promos()
            self.render_cart()
            self.lbl_catalog_status.configure(text=f"Dibatalkan: '{item.get('name', '')}' dipulihkan ke keranjang.")
            self.focus_scanner()

    def _hide_undo_banner(self):
        if hasattr(self, "undo_banner") and self.undo_banner.winfo_ismapped():
            self.undo_banner.pack_forget()

    def open_sales_return_modal(self):
        from desktop.views.pos_sales_return_modal import POSSalesReturnModal
        dlg = POSSalesReturnModal(self.winfo_toplevel(), main_app=self.main_app, on_completed=self.focus_scanner)

    def reprint_last_receipt(self):
        """Mencetak ulang struk transaksi terakhir secara langsung ke printer thermal."""
        if not getattr(self, "last_receipt_text", None):
            messagebox.showinfo("Cetak Ulang", "Belum ada transaksi terakhir untuk dicetak ulang.", parent=self)
            return
        last_txt = self.last_receipt_text
        trx_no = getattr(self, "last_transaction_no", None)

        def _do_print():
            try:
                from desktop.thermal_printer import print_receipt_silent
                print_receipt_silent(
                    last_txt,
                    printer_name=client_config.get("printer_name"),
                    transaction_no=trx_no
                )
            except Exception as e:
                logger.error(f"[POS Reprint Error]: {e}")

        with non_blocking_busy():
            run_in_background(_do_print, root=self)
        if hasattr(self, "lbl_catalog_status"):
            self.lbl_catalog_status.configure(text="Struk terakhir berhasil dikirim ke printer thermal.")

    def show_change_modal(self):
        """Membuka Modal Baru Kembalian (Font Besar dan Tebal Hitam)."""
        val_str = self.ent_cash_paid.get().strip().replace(".", "").replace(",", "")
        try:
            paid = parse_rupiah_input(val_str or "0")
        except Exception:
            paid = 0.0

        grand_total = self._get_grand_total()
        change = max(0.0, paid - grand_total)
        ChangeReturnModal(
            self,
            change_amount=change,
            grand_total=grand_total,
            cash_paid=paid,
            on_close=self.focus_scanner
        )

    def open_product_search_modal(self, initial_query="", initial_qty=None):
        """Membuka Modal Dialog Baru yang Luas & Lebar untuk Pencarian Produk [F1]."""
        ProductSearchModal(self, initial_query=initial_query, initial_qty=initial_qty)

    def _toggle_catalog_drawer(self):
        """Routing pemanggilan pencarian katalog ke modal dialog baru."""
        self.open_product_search_modal()

    # --- UNIFIED SCANNER & SEARCH LOGIC ---
    def focus_scanner(self):
        try:
            if is_widget_alive(self) and hasattr(self, "ent_scan"):
                self._apply_pos_bindtag(self)
                self.ent_scan.focus_set()
                self.ent_scan.select_range(0, "end")
        except Exception:
            pass

    def _flash_scan_success(self):
        """Umpan balik visual kilatan border hijau 180ms pada input scan saat barcode berhasil dibaca."""
        try:
            if hasattr(self, "ent_scan") and self.ent_scan.winfo_exists():
                self.ent_scan.configure(border_color=COLOR_GREEN, border_width=2)
                safe_after(self, 180, lambda: self.ent_scan.configure(border_color=BORDER_DEFAULT, border_width=1) if is_widget_alive(self.ent_scan) else None)
        except Exception:
            pass

    def _reset_search(self):
        self.ent_scan.delete(0, "end")
        self.load_catalog(query="")
        self.focus_scanner()

    def _on_scan_keyrelease(self, event=None):
        if event and event.keysym in ("Return", "Up", "Down", "Left", "Right", "Escape", "Tab", "Shift_L", "Shift_R", "Control_L", "Control_R"):
            return
        cat_tree = getattr(self, "catalog_tree", None)
        if not cat_tree or not cat_tree.winfo_ismapped():
            return

        # Debounce dipusatkan di load_catalog(debounce=True) saat mengetik agar tidak ada request tumpang tindih.
        q = self.ent_scan.get().strip()
        if not q:
            self.load_catalog(query="", debounce=True)
        elif len(q) >= 2:
            self.load_catalog(query=q, debounce=True)

    def _on_enter_pressed(self, event=None):
        val = self.ent_scan.get().strip()
        if not val:
            # Jika scan kosong dan ada keranjang, fokus ke pembayaran
            if self.cart:
                if self.selected_payment_method == "CASH":
                    self.ent_cash_paid.focus_set()
                    self.ent_cash_paid.select_range(0, "end")
                else:
                    self._do_execute_checkout()
            return

        # Segera kosongkan kotak input agar scan berikutnya dari barcode gun tidak tertumpuk
        self.ent_scan.delete(0, "end")
        if not hasattr(self, "_scan_queue"):
            self._scan_queue = []
        self._scan_queue.append(val)
        self._process_scan_queue()

    def _process_scan_queue(self):
        """FIFO queue processing untuk barcode scan agar pemindaian beruntun cepat tidak hilang."""
        if getattr(self, "_scan_inflight", False):
            return
        if not getattr(self, "_scan_queue", None):
            return

        raw_val = self._scan_queue.pop(0)
        mode, payload = _parse_pos_scan_input(raw_val)
        if mode == "set_last_qty":
            self._apply_last_item_qty_shortcut(payload)
            self.focus_scanner()
            self._process_scan_queue()
            return

        val, pending_qty_raw = payload
        if pending_qty_raw is not None and is_barcode_like_qty(pending_qty_raw):
            self._check_qty_guard(pending_qty_raw, 0, val, "PCS", need_confirm=False)
            self.focus_scanner()
            self._process_scan_queue()
            return
        store_id = client_config.get("store_id", 1)
        self._scan_inflight = True

        # 1. Coba scan barcode / SKU / kode produk eksak di background thread
        self.lbl_catalog_status.configure(text=f"Memindai barcode '{val}'...")

        def _task():
            return api_client.scan_product(val, store_id)

        def _on_done(item):
            self._scan_inflight = False
            if not is_widget_alive(self):
                return
            if item and item.get("id"):
                scale_info = item.get("scale_info")
                if pending_qty_raw is not None:
                    add_qty = pending_qty_raw
                elif scale_info and scale_info.get("type") == "weight" and scale_info.get("qty"):
                    add_qty = float(scale_info["qty"])
                else:
                    add_qty = 1.0
                added = self.add_to_cart(item, qty=add_qty)
                if added is not False:
                    self._flash_scan_success()
                    # Peringatan Dini Produk Mendekati Tanggal Kedaluwarsa di Kasir (Poin 8)
                    exp_warn = item.get("expiry_warning")
                    if exp_warn and (exp_warn.get("is_near_expiry") or exp_warn.get("is_expired")):
                        warn_msg = f"[Peringatan] {exp_warn.get('message', 'Batch produk mendekati kedaluwarsa!')}"
                        self.show_scan_alert(warn_msg, is_error=False, is_warning=True)
                        self.lbl_catalog_status.configure(text=warn_msg)
                    else:
                        self._hide_scan_alert()
                        if scale_info and scale_info.get("type") == "weight" and pending_qty_raw is None:
                            self.lbl_catalog_status.configure(text=f"Timbangan: {item.get('name', '')[:20]} ({add_qty:g} KG)")
                        elif pending_qty_raw is not None:
                            self.lbl_catalog_status.configure(text=f"Ditambahkan ({pending_qty_raw}x): {item.get('name', '')[:25]}")
                        else:
                            self.lbl_catalog_status.configure(text=f"Ditambahkan: {item.get('name', '')[:25]}")
                self.focus_scanner()
            else:
                self._handle_scan_not_found(val, initial_qty=pending_qty_raw)
            # Lanjutkan antrean scan berikutnya
            self._process_scan_queue()

        def _on_err(err):
            self._scan_inflight = False
            if not is_widget_alive(self):
                return
            status_code = getattr(err, "status_code", None)
            err_text = str(err).lower()
            is_conn_error = (
                status_code in (502, 503, 504)
                or "timeout" in err_text
                or "koneksi" in err_text
                or "tidak dapat terhubung" in err_text
                or "connection refused" in err_text
                or "connectionerror" in err_text
                or "nameresolutionerror" in err_text
                or "getaddrinfo" in err_text
            )

            if is_conn_error:
                # Error Jaringan / Server: beri tahu kasir dan batalkan sisa antrean
                self.show_scan_alert(
                    f"Server tidak terjangkau (koneksi terputus/timeout). Barcode '{val}' belum dapat diproses!",
                    is_error=True
                )
                self.lbl_catalog_status.configure(text=f"Server tidak terjangkau saat scan '{val}'")
                self.ent_scan.delete(0, "end")
                self.ent_scan.insert(0, raw_val)
                self.focus_scanner()
                if hasattr(self, "_scan_queue"):
                    self._scan_queue.clear()
                return

            is_not_found = (
                status_code == 404
                or "not found" in err_text
                or "tidak ditemukan" in err_text
                or "tidak terdaftar" in err_text
            )
            if is_not_found:
                # Produk memang tidak ditemukan di database toko
                self._handle_scan_not_found(val, initial_qty=pending_qty_raw)
            else:
                # Error server lainnya
                self.show_scan_alert(f"Gagal memproses barcode '{val}': {err}", is_error=True)
                self.lbl_catalog_status.configure(text=f"Error scan: {err}")
                self.ent_scan.delete(0, "end")
                self.ent_scan.insert(0, raw_val)
                self.focus_scanner()
                if hasattr(self, "_scan_queue"):
                    self._scan_queue.clear()

            # Lanjutkan antrean scan berikutnya
            self._process_scan_queue()

        with non_blocking_busy():
            run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)

    def _handle_scan_not_found(self, val, initial_qty=None):
        clean_num = val.replace(" ", "").replace("-", "")
        if clean_num.isdigit() and len(clean_num) >= 5:
            # Barcode fisik tidak ditemukan: Jangan hapus input, biarkan kasir melihat nomor barcode yang di-scan
            self.ent_scan.delete(0, "end")
            self.ent_scan.insert(0, val)
            self.show_scan_alert(f"Barcode '{val}' TIDAK DITEMUKAN dalam katalog barang toko!", is_error=True)
            self.lbl_catalog_status.configure(text=f"Barcode '{val}' tidak terdaftar")
            self.focus_scanner()
            if hasattr(self, "_scan_queue"):
                self._scan_queue.clear()
            return

        # Jika bukan barcode fisik angka (misal nama produk 'indomie' / 'aqua'), buka Modal Pencarian Luas [F1]
        self.open_product_search_modal(initial_query=val, initial_qty=initial_qty)

    def _do_scan(self):
        """Routing legacy scanner ke handler terpadu."""
        self._on_enter_pressed()

    def _confirm_high_qty(self, prod_name, target_qty, unit_str, unit_price=0.0, parent_widget=None) -> bool:
        qty_disp = f"{int(target_qty):,}".replace(",", ".") if float(target_qty).is_integer() else f"{float(target_qty):g}".replace(".", ",")
        est_total = format_rupiah(float(target_qty) * float(unit_price or 0.0))
        modal = HighQtyConfirmModal(
            parent_widget or self,
            prod_name=prod_name,
            qty_disp=qty_disp,
            unit_str=unit_str,
            est_total=est_total,
        )
        modal.wait_window()
        return bool(modal.confirmed)

    def _check_qty_guard(
        self, raw_qty, target_qty, prod_name, unit_str, unit_price=0.0, need_confirm=True, parent_widget=None
    ) -> bool:
        """Tolak qty menyerupai barcode (>= 8 digit) dan minta konfirmasi di atas batas wajar."""
        refocus = parent_widget is None or parent_widget is self
        if is_barcode_like_qty(raw_qty) or is_barcode_like_qty(target_qty):
            self._last_cart_reject_reason = "qty"
            self.show_scan_alert(
                "Kuantitas ditolak: input 8 digit atau lebih menyerupai nomor barcode. Scan barcode di kolom barcode, bukan Qty.",
                is_error=True,
            )
            if refocus and hasattr(self, "focus_scanner"):
                self.focus_scanner()
            return False
        if need_confirm and target_qty > POS_QTY_CONFIRM_THRESHOLD:
            confirmed = self._confirm_high_qty(
                prod_name, target_qty, unit_str, unit_price=unit_price, parent_widget=parent_widget
            )
            if not confirmed:
                self._last_cart_reject_reason = "qty"
                if hasattr(self, "lbl_catalog_status"):
                    self.lbl_catalog_status.configure(text="Perubahan kuantitas dibatalkan.")
            if refocus and hasattr(self, "focus_scanner"):
                self.focus_scanner()
                safe_after(self, 10, self.focus_scanner)
            return bool(confirmed)
        return True

    def add_to_cart(self, product, qty=1, confirm_parent=None):
        self._last_cart_reject_reason = None
        if not self.main_app.active_shift:
            self._last_cart_reject_reason = "shift"
            messagebox.showwarning(
                "Shift Belum Dibuka",
                "Kasir harus MEMBUKA SHIFT terlebih dahulu sebelum melakukan transaksi penjualan!",
                parent=self
            )
            self.main_app.switch_to_tab("shift")
            return False

        unit_str = product.get("unit") or "PCS"
        prod_name = product.get("name", "Barang")
        if is_barcode_like_qty(qty):
            return self._check_qty_guard(qty, 0, prod_name, unit_str, need_confirm=False, parent_widget=confirm_parent)
        try:
            add_q = parse_qty_input(qty, unit=unit_str, min_value=0.001)
        except ValueError as e:
            self._last_cart_reject_reason = "qty"
            self.show_scan_alert(str(e), is_error=True)
            return False

        # Evaluasi batas stok barang di toko
        available_stock = None
        for k in ("total_stock_qty", "total_stock", "stock_qty", "display_stock_qty"):
            if k in product and product[k] is not None:
                try:
                    available_stock = float(product[k])
                    break
                except (ValueError, TypeError):
                    pass

        existing = next((i for i in self.cart if i["product_id"] == product["id"] and not i.get("is_reward")), None)
        target_qty = round((existing["qty"] if existing else 0.0) + add_q, 3)
        if not self._check_qty_guard(
            qty,
            target_qty,
            prod_name,
            unit_str,
            unit_price=float(product.get("sell_price") or 0.0),
            need_confirm=True,
            parent_widget=confirm_parent,
        ):
            return False

        if available_stock is not None:
            if available_stock <= 0:
                self._last_cart_reject_reason = "stock"
                self.show_scan_alert(
                    f"Stok '{prod_name}' HABIS (0 {unit_str})! Tidak dapat dimasukkan ke keranjang.",
                    is_error=True
                )
                if hasattr(self, "lbl_catalog_status"):
                    self.lbl_catalog_status.configure(text=f"Stok '{prod_name[:20]}' HABIS (0 {unit_str})")
                return False

            current_qty = existing["qty"] if existing else 0.0
            if (current_qty + add_q) > available_stock:
                self._last_cart_reject_reason = "stock"
                avail_disp = f"{available_stock:g}"
                curr_disp = f"{current_qty:g}"
                req_disp = f"{current_qty + add_q:g}"
                if current_qty >= available_stock:
                    self.show_scan_alert(
                        f"Stok '{prod_name}' tidak cukup! Maksimal tersedia: {avail_disp} {unit_str}, di keranjang sudah: {curr_disp} {unit_str}.",
                        is_error=True
                    )
                else:
                    self.show_scan_alert(
                        f"Stok '{prod_name}' tidak mencukupi! Tersedia: {avail_disp} {unit_str}, diminta total: {req_disp} {unit_str}.",
                        is_error=True
                    )
                if hasattr(self, "lbl_catalog_status"):
                    self.lbl_catalog_status.configure(text=f"Stok terbatas: {avail_disp} {unit_str}")
                return False

        if existing:
            existing["qty"] = round(existing["qty"] + add_q, 3)
            if available_stock is not None:
                existing["available_stock"] = available_stock
            if "base_price" not in existing:
                existing["base_price"] = float(product["sell_price"])
            for tk in ("tier_silver_min_qty", "tier_silver_price", "tier_gold_min_qty", "tier_gold_price", "tier_platinum_min_qty", "tier_platinum_price"):
                if tk in product and product[tk] is not None:
                    existing[tk] = product[tk]
        else:
            self.cart.append({
                "product_id": product["id"],
                "barcode": product.get("barcode") or product.get("code") or "-",
                "name": prod_name,
                "unit": unit_str,
                "sell_price": float(product["sell_price"]),
                "base_price": float(product["sell_price"]),
                "rack_shelf_id": product.get("rack_shelf_id"),
                "category_id": product.get("category_id"),
                "qty": add_q,
                "available_stock": available_stock,
                "discount_amount": 0.0,
                "is_reward": False,
                # PPN-001 (FASE 3): penanda kena PPN dibawa sejak masuk keranjang
                # agar total tagihan tetap benar sebelum preview server tiba.
                "is_taxable": bool(product.get("is_taxable", True)),
                "tier_silver_min_qty": int(product.get("tier_silver_min_qty", 0) or 0),
                "tier_silver_price": float(product.get("tier_silver_price", 0.0) or 0.0),
                "tier_gold_min_qty": int(product.get("tier_gold_min_qty", 0) or 0),
                "tier_gold_price": float(product.get("tier_gold_price", 0.0) or 0.0),
                "tier_platinum_min_qty": int(product.get("tier_platinum_min_qty", 0) or 0),
                "tier_platinum_price": float(product.get("tier_platinum_price", 0.0) or 0.0),
                "is_wholesale": False,
            })

        for prm in getattr(self, "active_promotions", []):
            if prm.get("product_id") == product["id"] or prm.get("category_id") == product.get("category_id"):
                self.dismissed_reward_promo_ids.discard(prm.get("id"))

        self._invalidate_checkout_key()
        self._sync_bogo_rewards()
        self._recalculate_promos()
        self.render_cart()
        return True

    def _set_cart_qty(self, idx, raw_qty) -> bool:
        """Atur Qty absolut item keranjang secara terpusat (validasi satuan, stok, BOGO, dan hapus bila 0)."""
        if not (0 <= idx < len(self.cart)):
            return False
        current_item = self.cart[idx]
        if current_item.get("is_reward"):
            self.show_scan_alert("Kuantitas item hadiah diatur otomatis berdasarkan jumlah produk belanja utama.", is_error=False)
            return False

        unit_str = current_item.get("unit") or "PCS"
        if is_barcode_like_qty(raw_qty):
            return self._check_qty_guard(
                raw_qty, 0, current_item.get("name", "Barang"), unit_str, need_confirm=False
            )
        try:
            parsed = parse_qty_input(raw_qty, unit=unit_str, min_value=0.0)
        except ValueError as e:
            self.show_scan_alert(str(e), is_error=True)
            return False

        new_qty = round(float(parsed), 3)
        old_qty = round(float(current_item.get("qty") or 0.0), 3)
        if abs(old_qty - new_qty) < 1e-6:
            return True

        if new_qty > POS_QTY_CONFIRM_THRESHOLD:
            if not self._check_qty_guard(
                raw_qty,
                new_qty,
                current_item.get("name", "Barang"),
                unit_str,
                unit_price=float(current_item.get("sell_price") or current_item.get("base_price") or 0.0),
                need_confirm=True,
            ):
                return False

        # Penurunan Qty (termasuk ubah ke 0 / hapus item) wajib otorisasi supervisor & tercatat ke AuditLog
        if new_qty < old_qty - 1e-6:
            unit_price = float(current_item.get("sell_price") or current_item.get("base_price") or 0.0)
            lost_qty = round(max(0.0, old_qty - max(0.0, new_qty)), 3)
            action_type = "POS_ITEM_REMOVE" if new_qty <= 0 else "POS_QTY_REDUCE"
            action_label = (
                f"Hapus Item: {current_item.get('name', 'Barang')} ({old_qty:g} {unit_str})"
                if new_qty <= 0
                else f"Kurangi Qty: {current_item.get('name', 'Barang')} ({old_qty:g} → {new_qty:g} {unit_str})"
            )
            snapshot = [
                {
                    "product_id": current_item.get("product_id"),
                    "barcode": current_item.get("barcode"),
                    "name": current_item.get("name", "Barang"),
                    "unit": unit_str,
                    "old_qty": old_qty,
                    "new_qty": max(0.0, new_qty),
                    "unit_price": unit_price,
                    "void_amount": round(lost_qty * unit_price, 2),
                }
            ]

            def _apply_reduction(approver_info):
                target_idx = idx if (0 <= idx < len(self.cart) and self.cart[idx] is current_item) else next(
                    (i for i, it in enumerate(self.cart) if it is current_item), None
                )
                if target_idx is None:
                    return
                if new_qty <= 0:
                    removed_item = self.cart.pop(target_idx)
                    if not approver_info or approver_info.get("is_direct"):
                        self.last_removed_cart_item = (target_idx, removed_item)
                        self.show_undo_cart_banner(removed_item.get("name", "Barang"))
                    else:
                        self.last_removed_cart_item = None
                        self._hide_undo_banner()
                else:
                    self.cart[target_idx]["qty"] = new_qty
                    if hasattr(self, "lbl_catalog_status"):
                        qty_disp = f"{new_qty:g}".replace(".", ",")
                        self.lbl_catalog_status.configure(
                            text=f"Qty diperbarui: {current_item['name'][:22]} ({qty_disp} {unit_str})"
                        )
                self._invalidate_checkout_key()
                self._sync_bogo_rewards()
                self._recalculate_promos()
                self.render_cart()
                self._record_cart_void_audit(action_type, snapshot, approver_info=approver_info)
                if approver_info and not approver_info.get("is_direct"):
                    self.focus_scanner()

            return self._authorize_cart_void(action_type, action_label, _apply_reduction)

        avail = current_item.get("available_stock")
        if avail is not None and new_qty > float(avail):
            avail_str = f"{float(avail):g}"
            self.show_scan_alert(
                f"Stok tidak mencukupi untuk '{current_item['name']}'! Maksimal tersedia: {avail_str} {unit_str}.",
                is_error=True,
            )
            return False

        current_item["qty"] = new_qty
        self._invalidate_checkout_key()
        self._sync_bogo_rewards()
        self._recalculate_promos()
        self.render_cart()
        if hasattr(self, "lbl_catalog_status"):
            qty_disp = f"{new_qty:g}".replace(".", ",")
            self.lbl_catalog_status.configure(text=f"Qty diperbarui: {current_item['name'][:22]} ({qty_disp} {unit_str})")
        return True

    def _apply_last_item_qty_shortcut(self, raw_qty) -> bool:
        """Ubah Qty item belanja utama terakhir di keranjang lewat pintasan '*5' di kolom scan."""
        last_idx = next((i for i in range(len(self.cart) - 1, -1, -1) if not self.cart[i].get("is_reward")), None)
        if last_idx is None:
            self.show_scan_alert("Keranjang masih kosong. Scan barang dahulu sebelum mengetik *Qty.", is_error=True)
            return False
        return self._set_cart_qty(last_idx, raw_qty)

    def _row_idx_from_iid(self, iid):
        if not iid:
            return None
        try:
            vals = self.cart_tree.item(iid).get("values") or []
            return int(vals[0]) - 1 if vals else None
        except Exception:
            return None

    def _on_cart_tree_click(self, event):
        if self.cart_tree.identify_region(event.x, event.y) != "cell":
            return
        if self.cart_tree.identify_column(event.x) != "#4":  # kolom ke-4 = 'qty'
            return
        iid = self.cart_tree.identify_row(event.y)
        idx = self._row_idx_from_iid(iid)
        if idx is not None:
            self._start_inline_qty_edit(idx=idx, iid=iid)

    def _on_cart_tree_double_click(self, event):
        if self.cart_tree.identify_region(event.x, event.y) != "cell":
            return
        iid = self.cart_tree.identify_row(event.y)
        idx = self._row_idx_from_iid(iid)
        if idx is not None:
            self._start_inline_qty_edit(idx=idx, iid=iid)

    def _start_inline_qty_edit(self, idx=None, iid=None):
        """Buka input tk.Entry tepat di atas sel Qty pada cart_tree."""
        self._close_qty_editor(commit=False, refocus_scanner=False)
        if idx is None:
            sel = self.cart_tree.selection()
            if not sel:
                return False
            iid = sel[0]
            idx = self._row_idx_from_iid(iid)
        if idx is None or not (0 <= idx < len(self.cart)):
            return False

        item = self.cart[idx]
        if item.get("is_reward"):
            self.show_scan_alert("Kuantitas item hadiah diatur otomatis berdasarkan jumlah produk belanja utama.", is_error=False)
            return False

        if not iid:
            children = self.cart_tree.get_children()
            if idx >= len(children):
                return False
            iid = children[idx]

        self.cart_tree.selection_set(iid)
        self.cart_tree.see(iid)
        bbox = self.cart_tree.bbox(iid, "qty")
        if not bbox:
            return False
        x, y, w, h = bbox

        editor = tk.Entry(
            self.cart_tree,
            font=FONT_EMPHASIS,
            justify="center",
            bg=BG_INPUT_FIELD,
            fg=TEXT_PRIMARY,
            relief="flat",
            bd=0,
            highlightthickness=2,
            highlightcolor=BORDER_FOCUS,
            highlightbackground=BORDER_FOCUS,
        )
        editor.insert(0, f"{item['qty']:g}".replace(".", ","))
        editor.place(x=x, y=y, width=max(w, scale_dpi(48)), height=max(h, scale_dpi(22)))
        editor.focus_set()
        editor.select_range(0, "end")

        self._qty_editor = editor
        self._qty_editor_idx = idx
        editor.bind("<Return>", lambda e: (self._close_qty_editor(commit=True, refocus_scanner=True), "break")[1])
        editor.bind("<KP_Enter>", lambda e: (self._close_qty_editor(commit=True, refocus_scanner=True), "break")[1])
        editor.bind("<Tab>", lambda e: (self._close_qty_editor(commit=True, refocus_scanner=True), "break")[1])
        editor.bind("<Escape>", lambda e: (self._close_qty_editor(commit=False, refocus_scanner=True), "break")[1])
        editor.bind("<FocusOut>", lambda e: self._close_qty_editor(commit=True, refocus_scanner=False))
        return True

    def _close_qty_editor(self, commit=True, refocus_scanner=False) -> bool:
        """Tutup inline Qty editor secara idempoten (cegah double-commit Return+FocusOut)."""
        editor = getattr(self, "_qty_editor", None)
        if editor is None or getattr(self, "_qty_editor_closing", False):
            return True

        self._qty_editor_closing = True
        idx = self._qty_editor_idx
        raw_val = ""
        try:
            if is_widget_alive(editor):
                raw_val = editor.get().strip()
        except Exception:
            pass

        self._qty_editor = None
        self._qty_editor_idx = None
        try:
            if is_widget_alive(editor):
                editor.destroy()
        except Exception:
            pass

        ok = True
        try:
            if commit and idx is not None and 0 <= idx < len(self.cart):
                ok = self._set_cart_qty(idx, raw_val)
            if getattr(self, "_pending_cart_render", False):
                self._pending_cart_render = False
                self.render_cart()
        finally:
            self._qty_editor_closing = False

        if refocus_scanner:
            self.focus_scanner()
        return ok

    def _snapshot_cart_items(self, items) -> list:
        out = []
        for it in (items or []):
            if not isinstance(it, dict) or it.get("is_reward"):
                continue
            qty = round(float(it.get("qty") or 0.0), 3)
            price = float(it.get("sell_price") or it.get("base_price") or 0.0)
            out.append({
                "product_id": it.get("product_id"),
                "barcode": it.get("barcode"),
                "name": it.get("name", "Barang"),
                "unit": it.get("unit") or "PCS",
                "old_qty": qty,
                "new_qty": 0.0,
                "unit_price": price,
                "void_amount": round(qty * price, 2),
            })
        return out

    def _record_cart_void_audit(self, action_type: str, items_snapshot: list, approver_info=None, reason: str = ""):
        """Kirim log pembatalan item/keranjang ke AuditLog secara non-blocking agar kasir tidak terhenti."""
        info = approver_info if isinstance(approver_info, dict) else {}
        cu = getattr(self.main_app, "current_user", None)
        cu_dict = cu if isinstance(cu, dict) else {}
        spv_username = info.get("username") or cu_dict.get("username")
        spv_name = info.get("full_name") or info.get("username") or cu_dict.get("full_name") or cu_dict.get("username")
        spv_id = info.get("user_id") or cu_dict.get("id")
        final_reason = (reason or info.get("reason") or ("Otorisasi langsung Supervisor/Admin" if info.get("is_direct") else "Otorisasi Supervisor")).strip()
        total_amt = round(sum(float(x.get("void_amount") or 0.0) for x in (items_snapshot or [])), 2)
        active_shift = getattr(self.main_app, "active_shift", None) or {}
        payload = {
            "action": action_type,
            "store_id": client_config.get("store_id") or 1,
            "shift_id": active_shift.get("id"),
            "register_no": active_shift.get("register_no") or client_config.get("station_id") or client_config.get("register_no"),
            "reason": final_reason,
            "supervisor_id": spv_id,
            "supervisor_username": spv_username,
            "supervisor_name": spv_name,
            "client_event_id": f"cv:{uuid.uuid4().hex[:24]}",
            "total_void_amount": total_amt,
            "items": items_snapshot or [],
        }
        logger.info(
            f"[AUDIT] {action_type} nominal=Rp {total_amt:,.0f} alasan='{final_reason}' supervisor='{spv_name}'"
        )
        try:
            with non_blocking_busy():
                run_in_background(
                    lambda: api_client.log_pos_cart_void(payload),
                    on_error=lambda err: logger.warning(f"[AUDIT] Gagal kirim log {action_type}: {err}"),
                    root=self,
                )
        except Exception as exc:
            logger.warning(f"[AUDIT] Gagal menjadwalkan log {action_type}: {exc}")

    def _authorize_cart_void(self, action_type: str, action_label: str, on_approved) -> bool:
        """
        Gerbang tunggal otorisasi anti-fraud:
        - Punya izin pos_void (Supervisor/Admin): eksekusi langsung + tetap catat ke AuditLog.
        - Tanpa izin pos_void (Kasir): wajib SupervisorOverrideDialog(require_reason=True).
        Mengembalikan True jika langsung dieksekusi, False jika menunggu dialog otorisasi.
        """
        if self._check_void_permission():
            cu = getattr(self.main_app, "current_user", None)
            cu_dict = cu if isinstance(cu, dict) else {}
            direct_info = {
                "is_direct": True,
                "user_id": cu_dict.get("id"),
                "username": cu_dict.get("username"),
                "full_name": cu_dict.get("full_name") or cu_dict.get("username") or "Supervisor",
                "reason": "Otorisasi langsung Supervisor/Admin",
            }
            on_approved(direct_info)
            return True

        SupervisorOverrideDialog(
            self,
            action_name=action_label,
            required_permission="pos_void",
            require_reason=True,
            on_authorized=on_approved,
            on_cancel=self.focus_scanner,
        )
        return False

    def _remove_selected_cart(self):
        self._close_qty_editor(commit=False, refocus_scanner=False)
        selected = self.cart_tree.selection()
        if not selected:
            return
        idx = int(self.cart_tree.item(selected[0])["values"][0]) - 1
        if not (0 <= idx < len(self.cart)):
            return

        target_item = self.cart[idx]
        if target_item.get("is_reward"):
            removed_item = self.cart.pop(idx)
            promo_id = removed_item.get("reward_promo_id")
            if promo_id:
                self.dismissed_reward_promo_ids.add(promo_id)
            self._invalidate_checkout_key()
            self._sync_bogo_rewards()
            self._recalculate_promos()
            self.render_cart()
            return

        item_name = target_item.get("name", "Barang")
        qty = float(target_item.get("qty") or 0.0)
        unit = target_item.get("unit") or "PCS"
        snapshot = self._snapshot_cart_items([target_item])

        def _apply_remove(approver_info):
            target_idx = idx if (0 <= idx < len(self.cart) and self.cart[idx] is target_item) else next(
                (i for i, it in enumerate(self.cart) if it is target_item), None
            )
            if target_idx is None:
                return
            removed_item = self.cart.pop(target_idx)
            if not approver_info or approver_info.get("is_direct"):
                self.last_removed_cart_item = (target_idx, removed_item)
                self.show_undo_cart_banner(item_name)
            else:
                self.last_removed_cart_item = None
                self._hide_undo_banner()
            self._invalidate_checkout_key()
            self._sync_bogo_rewards()
            self._recalculate_promos()
            self.render_cart()
            self._record_cart_void_audit("POS_ITEM_REMOVE", snapshot, approver_info=approver_info)
            if approver_info and not approver_info.get("is_direct"):
                self.focus_scanner()

        self._authorize_cart_void(
            "POS_ITEM_REMOVE",
            f"Hapus Item: {item_name} ({qty:g} {unit})",
            _apply_remove,
        )

    def _check_void_permission(self):
        """Memeriksa apakah kasir aktif berhak melakukan void transaksi langsung via RBAC."""
        if not self.main_app or not self.main_app.current_user:
            return False
        if hasattr(self.main_app, "has_permission"):
            return bool(self.main_app.has_permission("pos_void"))
        return str(self.main_app.current_user.get("role") or "").strip().lower() == "admin"

    def _clear_cart(self):
        self._close_qty_editor(commit=False, refocus_scanner=False)
        if hasattr(self, "dismissed_reward_promo_ids"):
            self.dismissed_reward_promo_ids.clear()
        if self.cart:
            snapshot = self._snapshot_cart_items(self.cart)
            if not self._check_void_permission():
                SupervisorOverrideDialog(
                    self,
                    action_name="Void / Batal Transaksi Seluruh Keranjang",
                    required_permission="pos_void",
                    require_reason=True,
                    on_authorized=lambda info: self._on_clear_cart_supervisor_approved(info, snapshot=snapshot),
                    on_cancel=self.focus_scanner,
                )
                return

            if messagebox.askyesno("Kosongkan Keranjang", "Hapus seluruh barang dari keranjang belanja?", parent=self):
                self._record_cart_void_audit(
                    "POS_CART_CLEAR", snapshot, reason="Dibatalkan oleh Supervisor/Admin"
                )
                self._do_clear_cart_confirmed()
        else:
            self._do_clear_cart_confirmed()

    def _on_clear_cart_supervisor_approved(self, supervisor_info, snapshot=None):
        spv_name = supervisor_info.get("full_name") or supervisor_info.get("username") or "Supervisor"
        self._record_cart_void_audit(
            "POS_CART_CLEAR", snapshot if snapshot is not None else self._snapshot_cart_items(self.cart),
            approver_info=supervisor_info,
        )
        self._do_clear_cart_confirmed(supervisor_name=spv_name)

    def _do_clear_cart_confirmed(self, supervisor_name=None):
        self.cart.clear()
        self._invalidate_checkout_key()
        self._sync_bogo_rewards()
        self._recalculate_promos()
        self.render_cart()
        self.ent_cash_paid.delete(0, "end")
        self.lbl_change.configure(text="Rp 0", fg=TEXT_ON_DARK, bg=POSNET_GREEN)
        if hasattr(self, "_lbl_kemb_title"):
            self._lbl_kemb_title.configure(fg=TEXT_ON_DARK, bg=POSNET_GREEN)
        if hasattr(self, "_box_change"):
            self._box_change["bg"] = POSNET_GREEN
            for child in self._box_change.winfo_children():
                try:
                    child["bg"] = POSNET_GREEN
                except Exception:
                    pass
        self.ent_customer.delete(0, "end")
        self.ent_customer.insert(0, "Umum")
        self._on_customer_change()
        self.focus_scanner()
        if supervisor_name:
            messagebox.showinfo(
                "Transaksi Dibatalkan",
                f"Keranjang belanja berhasil dibatalkan dengan otorisasi Supervisor: {supervisor_name}.",
                parent=self
            )

    def has_active_cart(self) -> bool:
        """Memeriksa apakah terdapat item di keranjang belanja aktif."""
        return bool(self.cart)

    def reset_for_logout(self):
        """Mereset penuh keranjang, diskon, pelanggan, dan input bayar saat kasir logout serta hentikan timer."""
        if hasattr(self, "_stop_qris_polling"):
            self._stop_qris_polling()
        for timer_name in (
            "_promo_poll_timer", "_preview_sync_timer", "_search_timer",
            "_catalog_timer", "_undo_timer", "_alert_timer", "_qris_poll_timer", "_cust_lookup_timer"
        ):
            timer_val = getattr(self, timer_name, None)
            if timer_val:
                try:
                    self.after_cancel(timer_val)
                except Exception:
                    pass
                setattr(self, timer_name, None)
        if hasattr(self, "_invalidate_checkout_key"):
            self._invalidate_checkout_key()
        if hasattr(self, "stock_warnings"):
            self.stock_warnings.clear()
        self.pending_sales = []
        if hasattr(self, "btn_pending"):
            try:
                self.btn_pending.configure(text="[F3] Pending")
            except Exception:
                pass
        self.server_pricing = None
        self.server_pricing_valid = False
        self.cart.clear()
        self._sync_bogo_rewards()
        self._recalculate_promos()
        self.render_cart()
        if hasattr(self, "ent_cash_paid"):
            self.ent_cash_paid.delete(0, "end")
        if hasattr(self, "lbl_change"):
            self.lbl_change.configure(text="Rp 0", fg=TEXT_ON_DARK, bg=POSNET_GREEN)
        if hasattr(self, "ent_customer"):
            self.ent_customer.delete(0, "end")
            self.ent_customer.insert(0, "Umum")
            self._on_customer_change()
        if hasattr(self, "split_entries"):
            for ent_sp in self.split_entries.values():
                try:
                    ent_sp.delete(0, "end")
                except Exception:
                    pass
        if hasattr(self, "ent_ref_code") and self.ent_ref_code:
            try:
                self.ent_ref_code.delete(0, "end")
            except Exception:
                pass
        if hasattr(self, "ent_split_ref") and self.ent_split_ref:
            try:
                self.ent_split_ref.delete(0, "end")
            except Exception:
                pass

    def _toggle_pending_sales(self):
        """M4: Push cart ke pending (jika ada isi), atau recall pending via dialog pilih."""
        if getattr(self, "_qty_editor", None) is not None:
            if not self._close_qty_editor(commit=True, refocus_scanner=False):
                return
        if self.cart:
            self._push_pending()
        elif self.pending_sales:
            if len(self.pending_sales) == 1:
                self._recall_pending(0)
            else:
                self._show_pending_dialog()
        else:
            messagebox.showinfo("Pending Sales", "Keranjang kosong dan tidak ada transaksi antrean pending.", parent=self)

    def _push_pending(self):
        """M4: Simpan cart saat ini ke antrean pending dan tulis ke disk."""
        cust = self.selected_customer.get("name") if self.selected_customer else (self.ent_customer.get().strip() or "Umum")
        shift_id = None
        if hasattr(self.main_app, "active_shift") and self.main_app.active_shift:
            shift_id = self.main_app.active_shift.get("id")
        entry = {
            "id": str(uuid.uuid4()),
            "shift_id": shift_id,
            "customer": cust,
            "selected_customer": self.selected_customer,
            "cart": list(self.cart),
            "saved_at": datetime.now().isoformat()
        }
        self.pending_sales.append(entry)
        self._persist_pending()
        self.cart.clear()
        if hasattr(self, "_invalidate_checkout_key"):
            self._invalidate_checkout_key()
        self.selected_customer = None
        if hasattr(self, "lbl_cust_badge") and self.lbl_cust_badge.winfo_exists():
            self.lbl_cust_badge.configure(text="Pelanggan Umum", fg=TEXT_MUTED)
        self.ent_customer.delete(0, "end")
        self.ent_customer.insert(0, "Umum")
        self._recalculate_promos()
        self.render_cart()
        if hasattr(self, "_refresh_point_payment_ui"):
            self._refresh_point_payment_ui()
        count = len(self.pending_sales)
        self.btn_pending.configure(text=f"[F3] Recall Pending ({count})")
        self.lbl_catalog_status.configure(text=f"Transaksi dipending. Antrean tersimpan: {count}")
        self.focus_scanner()

    def _recall_pending(self, idx):
        """M4: Pulihkan pending[idx] ke cart aktif dan hapus dari antrean."""
        if not (0 <= idx < len(self.pending_sales)):
            return
        stashed = self.pending_sales.pop(idx)
        self._persist_pending()
        self.cart = stashed["cart"]
        self._invalidate_checkout_key()
        self.selected_customer = stashed.get("selected_customer")
        cust_name = stashed.get("customer", "Umum")
        self.ent_customer.delete(0, "end")
        self.ent_customer.insert(0, cust_name)
        if self.selected_customer:
            tier = self.selected_customer.get("tier", "REGULAR") or "REGULAR"
            disc = float(self.selected_customer.get("discount_percent") or 0.0) or {"SILVER": 2.0, "GOLD": 5.0, "PLATINUM": 10.0}.get(tier.upper(), 0.0)
            disc_txt = f" -{disc:g}%" if disc > 0 else ""
            pts_bal = int(self.selected_customer.get("points_balance") or 0)
            self.lbl_cust_badge.configure(
                text=f"Member: {self.selected_customer['name']} ({tier}{disc_txt}) • Poin: {pts_bal:,}",
                fg=COLOR_CYAN
            )
        else:
            self._lookup_customer(cust_name)
        self._sync_bogo_rewards()
        self._recalculate_promos()
        self.render_cart()
        self._refresh_point_payment_ui()
        count = len(self.pending_sales)
        self.btn_pending.configure(text=f"[F3] Recall ({count})" if count else "[F3] Pending")
        self.lbl_catalog_status.configure(text="Transaksi dipulihkan dari antrean pending.")
        self.focus_scanner()

    def _show_pending_dialog(self):
        """M4: Dialog pilih salah satu transaksi pending jika ada lebih dari 1."""
        dlg = tk.Toplevel(self)
        dlg.title("Pilih Transaksi Pending")
        modal_w = scale_dpi(460)
        modal_h = scale_dpi(340)
        dlg.geometry(f"{modal_w}x{modal_h}")
        dlg.minsize(modal_w, modal_h)
        dlg.configure(bg=BG_MAIN)
        dlg.transient(self)
        dlg.grab_set()
        center_window(dlg, modal_w, modal_h, parent=self)

        tk.Label(dlg, text="Pilih transaksi pending yang ingin di-recall:",
                 font=FONT_EMPHASIS, fg=TEXT_PRIMARY, bg=BG_MAIN).pack(padx=12, pady=8, anchor="w")

        tree_f = tk.Frame(dlg, bg=BG_MAIN)
        tree_f.pack(fill="both", expand=True, padx=12, pady=4)

        cols = ("no", "pelanggan", "item", "waktu")
        tree = ttk.Treeview(tree_f, columns=cols, show="headings", selectmode="browse")
        tree.heading("no", text="#")
        tree.heading("pelanggan", text="Pelanggan")
        tree.heading("item", text="Item")
        tree.heading("waktu", text="Disimpan")
        tree.column("no", width=scale_dpi(30), anchor="center")
        tree.column("pelanggan", width=scale_dpi(160))
        tree.column("item", width=scale_dpi(60), anchor="center")
        tree.column("waktu", width=scale_dpi(140))

        scr = ttk.Scrollbar(tree_f, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=scr.set)
        setup_treeview_zebra_striping(tree)
        scr.pack(side="right", fill="y")
        tree.pack(side="left", fill="both", expand=True)

        for i, p in enumerate(self.pending_sales):
            n_items = sum(it.get("qty", 1) for it in p.get("cart", []))
            saved = p.get("saved_at", "-")
            if saved != "-":
                try:
                    saved = datetime.fromisoformat(saved).strftime("%H:%M:%S")
                except Exception:
                    pass
            tree.insert("", "end", iid=str(i),
                        values=(i + 1, p.get("customer", "Umum"), f"{n_items} item", saved))

        btn_bar = tk.Frame(dlg, bg=BG_MAIN)
        btn_bar.pack(fill="x", padx=12, pady=8)

        def _do_recall():
            sel = tree.selection()
            if not sel:
                messagebox.showwarning("Pilih Transaksi", "Silakan pilih transaksi pending dari daftar.", parent=dlg)
                return
            dlg.destroy()
            self._recall_pending(int(sel[0]))

        def _do_discard():
            sel = tree.selection()
            if not sel:
                messagebox.showwarning("Pilih Transaksi", "Silakan pilih transaksi pending yang akan dihapus.", parent=dlg)
                return
            p_idx = int(sel[0])
            if not (0 <= p_idx < len(self.pending_sales)):
                return
            entry = self.pending_sales[p_idx]
            snapshot = self._snapshot_cart_items(entry.get("cart", []))
            cust = entry.get("customer", "Umum")

            def _apply_discard(approver_info):
                pos_idx = next((i for i, x in enumerate(self.pending_sales) if x is entry), None)
                if pos_idx is None:
                    return
                self.pending_sales.pop(pos_idx)
                self._persist_pending()
                count = len(self.pending_sales)
                if hasattr(self, "btn_pending"):
                    self.btn_pending.configure(text=f"[F3] Recall ({count})" if count else "[F3] Pending")
                self._record_cart_void_audit("POS_PENDING_DISCARD", snapshot, approver_info=approver_info)
                if is_widget_alive(dlg):
                    dlg.destroy()
                self.focus_scanner()

            if is_widget_alive(dlg):
                dlg.destroy()
            self._authorize_cart_void(
                "POS_PENDING_DISCARD",
                f"Hapus Transaksi Pending: {cust} ({len(snapshot)} item)",
                _apply_discard,
            )

        from desktop.views.button_helper import create_bordered_button
        del_wrap, _ = create_bordered_button(
            btn_bar, text="Hapus Pending", variant="outline_danger", size="sm", command=_do_discard
        )
        del_wrap.pack(side="left")

        create_btn_primary(btn_bar, text="Recall Transaksi Terpilih", command=_do_recall).pack(side="right", padx=(4, 0))
        create_btn_cancel(btn_bar, text="Batal", command=dlg.destroy).pack(side="right", padx=(0, 4))

        tree.bind("<Double-1>", lambda e: _do_recall())
        tree.bind("<Return>", lambda e: _do_recall())
        dlg.bind("<Escape>", lambda e: dlg.destroy())

    # --- CUSTOMER LOOKUP & MEMBERSHIP ---
    def _on_customer_change(self, event=None):
        if event is not None and getattr(event, "keysym", "") in (
            "Shift_L", "Shift_R", "Control_L", "Control_R", "Alt_L", "Alt_R",
            "Tab", "Up", "Down", "Left", "Right", "Escape", "Return",
        ):
            return
        if getattr(self, "_cust_lookup_timer", None):
            try:
                self.after_cancel(self._cust_lookup_timer)
            except Exception:
                pass
            self._cust_lookup_timer = None
        if event is None:
            self._lookup_customer(self.ent_customer.get().strip())
            return
        self._cust_lookup_timer = safe_after(self, 
            250,
            lambda: self._lookup_customer(self.ent_customer.get().strip()) if is_widget_alive(self) else None,
        )

    def _apply_customer(self, found, query, prev_cust):
        if not is_widget_alive(self):
            return
        if found:
            self.selected_customer = found
            tier = found.get("tier", "REGULAR") or "REGULAR"
            disc = float(found.get("discount_percent") or 0.0) or {"SILVER": 2.0, "GOLD": 5.0, "PLATINUM": 10.0}.get(tier.upper(), 0.0)
            disc_txt = f" -{disc:g}%" if disc > 0 else ""
            pts_bal = int(found.get("points_balance") or 0)
            self.lbl_cust_badge.configure(
                text=f"Member: {found['name']} ({tier}{disc_txt}) • Poin: {pts_bal:,}",
                fg=COLOR_CYAN
            )
        else:
            self.selected_customer = None
            self.lbl_cust_badge.configure(text=f"Pelanggan: {query}", fg=TEXT_SECONDARY)
        if prev_cust != self.selected_customer:
            self._invalidate_checkout_key()

        self._sync_bogo_rewards()
        self._recalculate_promos()
        self.render_cart()
        self._refresh_point_payment_ui()

    def _lookup_customer(self, query):
        prev_cust = self.selected_customer
        if not query or query.lower() in ("umum", "-", ""):
            self.selected_customer = None
            if prev_cust is not None:
                self._invalidate_checkout_key()
            self.lbl_cust_badge.configure(text="Pelanggan Umum", fg=TEXT_MUTED)
            self._sync_bogo_rewards()
            self._recalculate_promos()
            self.render_cart()
            self._refresh_point_payment_ui()
            return

        found = None
        for c in self.customers:
            if query.lower() in c.get("name", "").lower() or query == c.get("phone") or query == c.get("code"):
                found = c
                break

        if found:
            self._apply_customer(found, query, prev_cust)
            return

        if hasattr(api_client, "lookup_customer"):
            self.lbl_cust_badge.configure(text=f"Mencari member '{query}'...", fg=TEXT_MUTED)
            def _bg_lookup():
                return api_client.lookup_customer(query)

            def _on_lookup_done(res):
                cust = res if isinstance(res, dict) and res.get("id") else None
                if cust and not any(c.get("id") == cust["id"] for c in self.customers):
                    self.customers.append(cust)
                self._apply_customer(cust, query, prev_cust)

            with non_blocking_busy():
                run_in_background(
                    _bg_lookup,
                    on_done=_on_lookup_done,
                    on_error=lambda e: self._apply_customer(None, query, prev_cust),
                    root=self,
                    channel="pos:cust_lookup",
                )
        else:
            self._apply_customer(None, query, prev_cust)

    def _show_customer_picker(self):
        if not self.customers:
            messagebox.showinfo("Member", "Tidak ada data member tersimpan.", parent=self)
            return

        dlg = tk.Toplevel(self)
        dlg.title("Pilih Pelanggan / Member")
        modal_w = scale_dpi(450)
        modal_h = scale_dpi(380)
        dlg.geometry(f"{modal_w}x{modal_h}")
        dlg.minsize(modal_w, modal_h)
        dlg.configure(bg=BG_MAIN)
        dlg.transient(self)
        dlg.grab_set()
        center_window(dlg, modal_w, modal_h, parent=self)

        tk.Label(dlg, text="Daftar Pelanggan / Member Terdaftar:", font=FONT_EMPHASIS, fg=TEXT_PRIMARY, bg=BG_MAIN).pack(padx=12, pady=(8, 4), anchor="w")

        search_var = tk.StringVar()
        ent_pick_q = tk.Entry(
            dlg, textvariable=search_var, font=FONT_BODY, bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY,
            relief="flat", bd=0, highlightthickness=1, highlightbackground=BORDER_CONTROL, highlightcolor=BORDER_FOCUS
        )
        ent_pick_q.pack(fill="x", padx=12, pady=(0, 4), ipady=4)
        attach_focus_lifecycle(ent_pick_q)

        tree_f = tk.Frame(dlg, bg=BG_MAIN)
        tree_f.pack(fill="both", expand=True, padx=12, pady=4)

        tree = ttk.Treeview(tree_f, columns=("name", "phone", "tier", "points"), show="headings", selectmode="browse")
        tree.heading("name", text="Nama")
        tree.heading("phone", text="No. HP")
        tree.heading("tier", text="Tier")
        tree.heading("points", text="Poin")
        tree.column("name", width=scale_dpi(160))
        tree.column("phone", width=scale_dpi(110))
        tree.column("tier", width=scale_dpi(75), anchor="center")
        tree.column("points", width=scale_dpi(70), anchor="e")

        scr = ttk.Scrollbar(tree_f, orient="vertical", command=tree.yview)
        scr_x = ttk.Scrollbar(tree_f, orient="horizontal", command=tree.xview)
        tree.configure(yscrollcommand=scr.set, xscrollcommand=scr_x.set)
        setup_treeview_zebra_striping(tree)
        scr_x.pack(side="bottom", fill="x")
        scr.pack(side="right", fill="y")
        tree.pack(side="left", fill="both", expand=True)

        def _populate_picker(*_args):
            for iid in tree.get_children():
                tree.delete(iid)
            kw = search_var.get().strip().lower()
            shown = 0
            for c in self.customers:
                if kw and kw not in f"{c.get('name', '')} {c.get('phone', '')} {c.get('code', '')}".lower():
                    continue
                tree.insert("", "end", iid=str(c.get("id")), values=(
                    c.get("name"),
                    c.get("phone", "-"),
                    c.get("tier", "REGULAR"),
                    f"{int(c.get('points_balance') or 0):,}",
                ))
                shown += 1
                if shown >= 200:
                    break

        search_var.trace_add("write", _populate_picker)
        _populate_picker()

        def _select():
            sel = tree.selection()
            if sel:
                cid = int(sel[0])
                c = next((x for x in self.customers if x.get("id") == cid), None)
                if c:
                    self.ent_customer.delete(0, "end")
                    self.ent_customer.insert(0, c.get("phone") or c.get("name"))
                    self._lookup_customer(c.get("phone") or c.get("name"))
            dlg.destroy()

        tree.bind("<Double-1>", lambda e: _select())
        tree.bind("<Return>", lambda e: _select())
        dlg.bind("<Escape>", lambda e: dlg.destroy())
        ent_pick_q.focus_set()

        btn_box = tk.Frame(dlg, bg=BG_MAIN)
        btn_box.pack(fill="x", padx=12, pady=8)
        create_btn_primary(btn_box, text="Pilih Member", command=_select).pack(side="right", padx=(4, 0))
        create_btn_secondary(btn_box, text="Tutup", command=dlg.destroy).pack(side="right", padx=(0, 4))

    # --- PAYMENT METHOD & SETTLEMENT LOGIC ---
    def set_payment_method(self, method):
        if self.selected_payment_method != method:
            self._invalidate_checkout_key()
        self.selected_payment_method = method
        for m, btn in self.btn_pay_methods.items():
            if m == method:
                btn.set_variant("outline_primary")
                btn.configure(bg=COLOR_PRIMARY_SOFT, fg=COLOR_PRIMARY, hover_bg=COLOR_PRIMARY_SOFT)
            else:
                btn.set_variant("secondary")

        if hasattr(self, "frame_split_input"):
            self.frame_split_input.pack_forget()
        if hasattr(self, "frame_qris_qr_box"):
            self.frame_qris_qr_box.pack_forget()

        if method == "CASH":
            self.lbl_settle_title.configure(text="Pembayaran Tunai")
            self.frame_cash_input.pack(fill="x", padx=scale_dpi(SP_8), pady=(0, scale_dpi(SP_8)))
            self.frame_noncash_input.pack_forget()
            self.ent_cash_paid.focus_set()
            self._on_cash_paid_change()
        elif method == "SPLIT":
            self.lbl_settle_title.configure(text="Pembayaran Split Bill (Multi-Metode)")
            self.frame_cash_input.pack_forget()
            self.frame_noncash_input.pack_forget()
            self.frame_split_input.pack(fill="x", padx=scale_dpi(SP_8), pady=(0, scale_dpi(SP_8)))
            self._on_split_entry_change()
        else:
            self.frame_cash_input.pack_forget()
            self.frame_noncash_input.pack(fill="x", padx=scale_dpi(SP_8), pady=(0, scale_dpi(SP_8)))
            lbl_titles = {
                "QRIS": "Pembayaran QRIS (Scan QR Code)",
                "DEBIT": "Pembayaran Kartu Debit (EDC)",
                "CREDIT": "Pembayaran Kredit / Piutang Konsumen",
                "POINT": "Pembayaran Poin Member (1 Poin = Rp 1)"
            }
            self.lbl_settle_title.configure(text=lbl_titles.get(method, "Pembayaran Non-Tunai"))
            grand_total = self._get_grand_total()
            if method == "QRIS":
                self._update_inline_qris_qr(grand_total)
                self.frame_qris_qr_box.pack(fill="x", pady=(0, 4), after=self.lbl_noncash_info)
            if method == "CREDIT":
                cust_name = self.selected_customer.get("name") if self.selected_customer else (self.ent_customer.get().strip() or "Umum")
                terms_d = self.selected_customer.get("payment_terms_days", 14) if self.selected_customer else 14
                self.lbl_noncash_info.configure(text=f"Piutang Member ({cust_name}) - Tagihan: {format_rupiah(grand_total)} (Tempo: {terms_d} Hari)", fg=COLOR_CYAN)
                self._set_change_banner("Rp 0 (TEMPO)", TEXT_ON_DARK, POSNET_NAVY)
            elif method == "POINT":
                self._refresh_point_payment_ui()
            else:
                self.lbl_noncash_info.configure(text=f"Metode: {method} - Tagihan Pas: {format_rupiah(grand_total)}", fg=COLOR_CYAN)
                self._set_change_banner("Rp 0 (LUNAS)", TEXT_ON_DARK, POSNET_GREEN)

        if method == "SPLIT":
            self._refresh_point_payment_ui()

        if method != "QRIS":
            self._stop_qris_polling()
            if getattr(self, "customer_display", None) and is_widget_alive(self.customer_display):
                if getattr(self.customer_display, "current_state", "") == "QRIS":
                    self._sync_customer_display()

    def _set_change_banner(self, text: str, fg: str, bg: str):
        self.lbl_change.configure(text=text, fg=fg, bg=bg)
        if hasattr(self, "_lbl_kemb_title"):
            self._lbl_kemb_title.configure(fg=fg, bg=bg)
        if hasattr(self, "_box_change"):
            self._box_change["bg"] = bg
            for child in self._box_change.winfo_children():
                try:
                    child["bg"] = bg
                except Exception:
                    pass

    def _get_selected_member_points(self) -> int:
        if getattr(self, "selected_customer", None) and isinstance(self.selected_customer, dict):
            return max(0, int(self.selected_customer.get("points_balance") or 0))
        return 0

    def _refresh_point_payment_ui(self):
        cust = getattr(self, "selected_customer", None) if isinstance(getattr(self, "selected_customer", None), dict) else None
        pts_bal = int(cust.get("points_balance") or 0) if cust else 0
        if hasattr(self, "lbl_split_point_info") and is_widget_alive(self.lbl_split_point_info):
            if cust:
                self.lbl_split_point_info.configure(
                    text=f"Saldo Poin {cust.get('name', '-')}: {pts_bal:,} Poin (Senilai {format_rupiah(pts_bal)})",
                    fg=COLOR_GREEN if pts_bal > 0 else COLOR_YELLOW_HOVER
                )
            else:
                self.lbl_split_point_info.configure(
                    text="Pilih Member [F9] agar dapat menggunakan porsi Poin Member",
                    fg=TEXT_MUTED
                )

        if self.selected_payment_method != "POINT":
            return

        grand_total = self._get_grand_total()
        req_pts = int(round(grand_total))
        if not cust:
            self.lbl_noncash_info.configure(
                text="Wajib pilih Member terdaftar [F9] untuk pembayaran Poin!",
                fg=COLOR_RED
            )
            self._set_change_banner("WAJIB MEMBER", TEXT_ON_DARK, POSNET_RED)
        elif pts_bal < req_pts:
            kurang = req_pts - pts_bal
            self.lbl_noncash_info.configure(
                text=f"Saldo Poin ({pts_bal:,}) kurang {kurang:,} dari tagihan ({req_pts:,}). Pakai Split Bill!",
                fg=COLOR_RED
            )
            self._set_change_banner(f"KURANG {kurang:,} PT", POSNET_YELLOW, POSNET_RED)
        else:
            sisa_pts = pts_bal - req_pts
            self.lbl_noncash_info.configure(
                text=f"Member: {cust.get('name')} | Saldo: {pts_bal:,} pt -> Sisa: {sisa_pts:,} pt",
                fg=COLOR_GREEN
            )
            self._set_change_banner("Rp 0 (BAYAR POIN)", TEXT_ON_DARK, POSNET_GREEN)

    @staticmethod
    def _format_cash_input(raw: str) -> str:
        """
        Mengubah string angka mentah menjadi format ribuan dengan titik sebagai pemisah:
        '500000' -> '500.000'  |  '1000000' -> '1.000.000'
        Karakter non-digit dibuang; string kosong dikembalikan apa adanya.
        """
        digits = "".join(c for c in raw if c.isdigit())
        if not digits:
            return ""
        return f"{int(digits):,}".replace(",", ".")

    def _apply_quick_cash(self, val):
        import math
        grand_total = self._get_grand_total()
        if val == "EXACT":
            # Bulatkan ke atas pada total pecahan (barang timbangan KG/PPN eksklusif) agar F12 tidak ditolak kurang bayar
            cash_val = int(math.ceil(grand_total - 1e-9)) if grand_total > 0 else 0
        else:
            cash_val = int(val)

        formatted = self._format_cash_input(str(cash_val))
        self.ent_cash_paid.delete(0, "end")
        self.ent_cash_paid.insert(0, formatted)
        self._on_cash_paid_change()

    def _get_valid_static_qris(self):
        raw = (client_config.get("qris_static_payload") or "").strip()
        if not raw:
            return None, "QRIS Statis Toko belum diatur. Atur di Pengaturan > Profil Toko atau gunakan QRIS cetak."
        try:
            validate_emvco_qris_payload(raw, require_static_merchant=True)
            return raw, None
        except ValueError as ve:
            return None, str(ve)

    def _build_qris_payload_string(self, amount_val: float) -> str:
        return build_qris_payload(
            amount=amount_val,
            static_qris=client_config.get("qris_static_payload"),
            merchant_name=client_config.get("store_name") or "TOKOKU RETAIL",
            city="INDONESIA",
            order_id=getattr(self, "_active_qris_order_id", None) or "POS-QRIS",
        )

    def _make_qris_pil_image(self, amount_val: float, size_px: int = 160, qr_string: str = None, min_box_size: int = 2):
        payload_str = qr_string or self._build_qris_payload_string(amount_val)
        try:
            return render_qr_pil_image(payload_str, target_px=size_px, border=4, min_box_size=min_box_size)
        except Exception as err:
            logger.warning(f"[POS QRIS] Gagal membuat gambar QR: {err}")
            return None

    def _render_qris_targets(self, qr_string: str, amount_val: float, is_real_qris: bool = False, error_msg: str = None):
        warn_msg = error_msg or "QRIS Statis Toko belum valid/diatur. Atur di Profil Toko atau gunakan QRIS cetak."
        cfd_open = self._is_cfd_open()
        show_on_cfd = bool(is_real_qris and qr_string and cfd_open)
        caption_txt = f"Scan QRIS: {format_rupiah(amount_val)} (Klik Perbesar)" if is_real_qris else warn_msg
        if hasattr(self, "lbl_qris_qr_img"):
            try:
                if show_on_cfd:
                    self._inline_qris_photo = None
                    self.lbl_qris_qr_img.configure(
                        image="",
                        text=f"QR Code QRIS ditampilkan di Layar Pelanggan\nTagihan: {format_rupiah(amount_val)}",
                        font=FONT_LABEL, fg=COLOR_GREEN, bg=BG_SURFACE_CARD,
                        wraplength=scale_dpi(260), justify="center",
                    )
                    if hasattr(self, "lbl_qris_qr_caption"):
                        self.lbl_qris_qr_caption.configure(text="Verifikasi dana masuk di aplikasi merchant sebelum menekan Bayar.")
                elif is_real_qris and qr_string:
                    from PIL import ImageTk
                    img = self._make_qris_pil_image(amount_val, size_px=150, qr_string=qr_string, min_box_size=2)
                    if img is not None:
                        self._inline_qris_photo = ImageTk.PhotoImage(img, master=self)
                        self.lbl_qris_qr_img.configure(image=self._inline_qris_photo, text="", bg="#FFFFFF")
                        self.lbl_qris_qr_caption.configure(text=caption_txt)
                    else:
                        self._inline_qris_photo = None
                        self.lbl_qris_qr_img.configure(image="", text=f"[ Gagal buat QRIS {format_rupiah(amount_val)} ]", font=FONT_LABEL, fg=COLOR_RED)
                else:
                    self._inline_qris_photo = None
                    self.lbl_qris_qr_img.configure(image="", text=warn_msg, font=FONT_SMALL, fg=COLOR_RED, wraplength=scale_dpi(260), justify="center")
                    if hasattr(self, "lbl_qris_qr_caption"):
                        self.lbl_qris_qr_caption.configure(text="Gunakan QRIS cetak toko atau metode pembayaran lain.")
            except Exception:
                self.lbl_qris_qr_img.configure(image="", text=f"[ QRIS {format_rupiah(amount_val)} ]", font=FONT_LABEL, fg=POSNET_NAVY)

        modal_ref = getattr(self, "_qris_modal_ref", None)
        if modal_ref and is_widget_alive(modal_ref.get("dlg")):
            try:
                dlg = modal_ref["dlg"]
                if abs(float(amount_val) - float(modal_ref.get("amount", -1))) < 0.01:
                    if is_real_qris and qr_string:
                        from PIL import ImageTk
                        m_img = self._make_qris_pil_image(amount_val, size_px=345, qr_string=qr_string, min_box_size=4)
                        if m_img is not None:
                            dlg._qr_photo = ImageTk.PhotoImage(m_img, master=dlg)
                            modal_ref["qr_lbl"].configure(image=dlg._qr_photo, text="", bg="#FFFFFF")
                        if modal_ref.get("note_lbl"):
                            modal_ref["note_lbl"].configure(
                                text="Pindai dengan GoPay, OVO, DANA, ShopeePay, BCA, Livin, BRImo, dll.\nVerifikasi dana masuk di aplikasi merchant sebelum menekan Bayar.",
                                fg=TEXT_MUTED,
                            )
                    else:
                        dlg._qr_photo = None
                        modal_ref["qr_lbl"].configure(
                            image="", text=warn_msg, font=FONT_BODY, fg=COLOR_RED,
                            wraplength=scale_dpi(320), justify="center", bg=BG_SURFACE_CARD,
                        )
                        if modal_ref.get("note_lbl"):
                            modal_ref["note_lbl"].configure(
                                text="Gunakan QRIS cetak toko atau metode pembayaran lain.", fg=COLOR_RED,
                            )
            except Exception:
                pass

        if show_on_cfd:
            self.customer_display.show_qris(qr_string, amount_val, getattr(self, "_active_qris_order_id", "") or "")

    def _update_inline_qris_qr(self, amount_val: float):
        static_qris, static_err = self._get_valid_static_qris()
        cur_order = getattr(self, "_active_qris_order_id", None)
        cur_amt = getattr(self, "_active_qris_amount", None)
        cur_str = getattr(self, "_active_qris_string", None)
        cur_real = bool(getattr(self, "_active_qris_is_real", False))
        if cur_order and cur_amt is not None and abs(float(cur_amt) - float(amount_val)) < 0.01:
            if cur_real and cur_str:
                self._render_qris_targets(cur_str, amount_val, is_real_qris=True)
                return
            if static_qris is None:
                self._render_qris_targets("", amount_val, is_real_qris=False, error_msg=static_err)
                return

        if static_qris:
            initial_qr = build_qris_payload(amount=amount_val, static_qris=static_qris)
            self._active_qris_string = initial_qr
            self._active_qris_amount = float(amount_val)
            self._active_qris_is_real = True
            self._render_qris_targets(initial_qr, amount_val, is_real_qris=True)
        else:
            self._active_qris_string = None
            self._active_qris_amount = float(amount_val)
            self._active_qris_is_real = False
            self._render_qris_targets("", amount_val, is_real_qris=False, error_msg=static_err)

        # Generate QRIS via backend (menyelaraskan profil toko server & memvalidasi ulang)
        self._start_qris_polling(amount_val)

    def _start_qris_polling(self, amount_val: float):
        """Generate QRIS order via backend; polling hanya untuk payment gateway aktif."""
        self._stop_qris_polling()
        if float(amount_val or 0) <= 0:
            return
        order_id = f"TRX-{uuid.uuid4().hex[:10].upper()}"
        self._active_qris_order_id = order_id

        def _gen():
            return api_client.generate_pos_qris(
                amount=amount_val,
                order_id=order_id,
                store_id=client_config.get("store_id"),
            )

        def _on_gen(res):
            if not is_widget_alive(self) or order_id != getattr(self, "_active_qris_order_id", None):
                return
            if isinstance(res, dict):
                provider = res.get("provider")
                is_real = bool(res.get("is_static_converted")) or (provider not in (None, "", "SIMULATED"))
                self._active_qris_is_real = is_real
                self._active_qris_amount = float(amount_val)
                if is_real and res.get("qr_string"):
                    srv_qr = res.get("qr_string")
                    self._active_qris_string = srv_qr
                    self._render_qris_targets(srv_qr, amount_val, is_real_qris=True)
                else:
                    self._active_qris_string = None
                    self._render_qris_targets(
                        "", amount_val, is_real_qris=False, error_msg=res.get("static_qris_error")
                    )
                if res.get("status") == "PENDING" and provider not in ("QRIS_STATIS_DINAMIS",):
                    self._poll_qris_status()

        def _on_gen_err(err):
            if is_widget_alive(self) and order_id == getattr(self, "_active_qris_order_id", None):
                self.show_scan_alert(f"QRIS server gagal dibuat: {err}", is_warning=True)

        with non_blocking_busy():
            run_in_background(_gen, on_done=_on_gen, on_error=_on_gen_err, root=self)

    def _poll_qris_status(self):
        """Polling periodik status QRIS; otomatis checkout jika PAID."""
        if not is_widget_alive(self):
            return
        order_id = getattr(self, "_active_qris_order_id", None)
        if not order_id or self.selected_payment_method != "QRIS":
            return

        def _check():
            return api_client.check_pos_qris_status(order_id)

        def _on_result(res):
            if not is_widget_alive(self) or order_id != getattr(self, "_active_qris_order_id", None):
                return
            if not isinstance(res, dict):
                return
            self._qris_poll_errors = 0
            st = res.get("status", "")
            if st == "PAID":
                completed_order_id = order_id
                self._stop_qris_polling()
                if completed_order_id and hasattr(self, "ent_ref_code") and self.ent_ref_code:
                    try:
                        if not self.ent_ref_code.get().strip():
                            self.ent_ref_code.delete(0, "end")
                            self.ent_ref_code.insert(0, str(completed_order_id))
                    except Exception:
                        pass
                self.show_scan_alert(
                    f"QRIS #{order_id} LUNAS — Memproses transaksi...",
                    is_error=False
                )
                self._do_execute_checkout()
            elif st == "EXPIRED":
                self._stop_qris_polling()
                self.show_scan_alert(
                    f"QRIS #{order_id} KEDALUWARSA. Silakan generate ulang.",
                    is_warning=True
                )
            elif st == "PENDING":
                # Poll lagi 3 detik kemudian
                self._qris_poll_timer = safe_after(self, 3000, self._poll_qris_status)

        def _on_error(err):
            if not is_widget_alive(self) or order_id != getattr(self, "_active_qris_order_id", None):
                return
            self._qris_poll_errors = getattr(self, "_qris_poll_errors", 0) + 1
            if self._qris_poll_errors < 5:
                self._qris_poll_timer = safe_after(self, 3000, self._poll_qris_status)
                return
            self._stop_qris_polling()
            self.show_scan_alert(
                f"[Peringatan] Gagal memeriksa status QRIS #{order_id}: {err}",
                is_warning=True
            )

        with non_blocking_busy():
            run_in_background(_check, on_done=_on_result, on_error=_on_error, root=self)

    def _stop_qris_polling(self):
        """Hentikan polling QRIS aktif."""
        if getattr(self, "_qris_poll_timer", None):
            try:
                self.after_cancel(self._qris_poll_timer)
            except Exception:
                pass
            self._qris_poll_timer = None
        self._active_qris_order_id = None
        self._active_qris_string = None
        self._active_qris_amount = None
        self._active_qris_is_real = False

    def open_qris_display_modal(self, amount_override=None):
        """Membuka pop-up QRIS besar, atau langsung menampilkan QR besar di Layar Pelanggan bila aktif."""
        amt = float(amount_override) if amount_override is not None else self._get_grand_total()
        if amt <= 0:
            messagebox.showinfo("QRIS", "Total tagihan QRIS masih Rp 0.", parent=self)
            return

        static_qris, static_err = self._get_valid_static_qris()
        use_cached = (
            bool(getattr(self, "_active_qris_is_real", False))
            and bool(getattr(self, "_active_qris_string", None))
            and getattr(self, "_active_qris_amount", None) is not None
            and abs(amt - float(self._active_qris_amount)) < 0.01
        )
        qr_str = self._active_qris_string if use_cached else (
            build_qris_payload(amount=amt, static_qris=static_qris) if static_qris else ""
        )
        is_real = bool(use_cached or static_qris)

        if self._is_cfd_open():
            if not (is_real and qr_str):
                messagebox.showwarning(
                    "QRIS Statis Tidak Valid",
                    static_err or "QRIS Statis Toko belum valid/diatur. Atur di Profil Toko atau gunakan QRIS cetak.",
                    parent=self,
                )
                return
            self._render_qris_targets(qr_str, amt, is_real_qris=True)
            if hasattr(self, "lbl_catalog_status"):
                self.lbl_catalog_status.configure(text=f"QRIS {format_rupiah(amt)} ditampilkan di Layar Pelanggan.")
            if amount_override is not None and not use_cached:
                split_oid = f"SPLIT-{uuid.uuid4().hex[:8].upper()}"

                def _gen_split_cfd():
                    return api_client.generate_pos_qris(
                        amount=amt,
                        order_id=split_oid,
                        store_id=client_config.get("store_id"),
                    )

                def _on_split_cfd(res):
                    if not is_widget_alive(self) or not isinstance(res, dict):
                        return
                    provider = res.get("provider")
                    srv_real = bool(res.get("is_static_converted")) or (provider not in (None, "", "SIMULATED"))
                    srv_qr = res.get("qr_string")
                    self._active_qris_is_real = srv_real
                    self._active_qris_amount = float(amt)
                    if srv_real and srv_qr:
                        self._active_qris_string = srv_qr
                        self._render_qris_targets(srv_qr, amt, is_real_qris=True)
                    else:
                        self._active_qris_string = None
                        self._render_qris_targets("", amt, is_real_qris=False, error_msg=res.get("static_qris_error"))

                with non_blocking_busy():
                    run_in_background(_gen_split_cfd, on_done=_on_split_cfd, root=self)
            return

        dlg = tk.Toplevel(self)
        dlg.title("Scan QR Code QRIS")
        dlg.configure(bg=BG_SURFACE_CARD)
        dlg.resizable(False, False)
        dlg.transient(self.winfo_toplevel())
        center_window(dlg, 440, 540, self.winfo_toplevel())

        tk.Label(dlg, text="QRIS Standar Pembayaran Nasional", font=FONT_SUB_SECTION, fg=TEXT_PRIMARY, bg=BG_SURFACE_CARD).pack(pady=(16, 4))
        tk.Label(dlg, text=format_rupiah(amt), font=FONT_PAGE_TITLE, fg=COLOR_GREEN, bg=BG_SURFACE_CARD).pack(pady=(0, 8))

        qr_lbl = tk.Label(
            dlg, bg="#FFFFFF", relief="flat", bd=0,
            highlightthickness=1, highlightbackground=BORDER_DEFAULT, padx=8, pady=8
        )
        qr_lbl.pack(pady=4)

        if is_real and qr_str:
            try:
                from PIL import ImageTk
                img = self._make_qris_pil_image(amt, size_px=345, qr_string=qr_str, min_box_size=4)
                if img is not None:
                    dlg._qr_photo = ImageTk.PhotoImage(img, master=dlg)
                    qr_lbl.configure(image=dlg._qr_photo, bg="#FFFFFF")
                else:
                    qr_lbl.configure(text=f"[ Gagal render QRIS {format_rupiah(amt)} ]", font=FONT_SECTION, fg=COLOR_RED)
            except Exception:
                qr_lbl.configure(text=f"[ QRIS {format_rupiah(amt)} ]", font=FONT_SECTION)
        else:
            qr_lbl.configure(
                text=static_err or "QRIS Statis Toko belum valid/diatur. Atur di Profil Toko atau gunakan QRIS cetak.",
                font=FONT_BODY, fg=COLOR_RED, wraplength=scale_dpi(320), justify="center", bg=BG_SURFACE_CARD,
            )

        note_txt = (
            "Pindai dengan GoPay, OVO, DANA, ShopeePay, BCA, Livin, BRImo, dll.\nVerifikasi dana masuk di aplikasi merchant sebelum menekan Bayar."
            if is_real
            else "Gunakan QRIS cetak toko atau metode pembayaran lain."
        )
        note_lbl = tk.Label(
            dlg, text=note_txt, font=FONT_MICRO,
            fg=TEXT_MUTED if is_real else COLOR_RED,
            bg=BG_SURFACE_CARD, wraplength=scale_dpi(380), justify="center",
        )
        note_lbl.pack(pady=(6, 8))
        self._qris_modal_ref = {"dlg": dlg, "qr_lbl": qr_lbl, "note_lbl": note_lbl, "amount": amt}

        def _close_modal():
            self._qris_modal_ref = None
            dlg.destroy()

        create_btn_secondary(dlg, text="Tutup [Esc]", command=_close_modal, size="md").pack(pady=(0, 12))
        dlg.bind("<Escape>", lambda e: _close_modal())
        dlg.protocol("WM_DELETE_WINDOW", _close_modal)

        if amount_override is not None and not use_cached:
            split_oid = f"SPLIT-{uuid.uuid4().hex[:8].upper()}"

            def _gen_split():
                return api_client.generate_pos_qris(
                    amount=amt,
                    order_id=split_oid,
                    store_id=client_config.get("store_id"),
                )

            def _on_split_gen(res):
                if not is_widget_alive(dlg) or not isinstance(res, dict):
                    return
                provider = res.get("provider")
                srv_real = bool(res.get("is_static_converted")) or (provider not in (None, "", "SIMULATED"))
                srv_qr = res.get("qr_string")
                self._active_qris_is_real = srv_real
                self._active_qris_amount = float(amt)
                if srv_real and srv_qr:
                    self._active_qris_string = srv_qr
                    self._render_qris_targets(srv_qr, amt, is_real_qris=True)
                else:
                    self._active_qris_string = None
                    self._render_qris_targets("", amt, is_real_qris=False, error_msg=res.get("static_qris_error"))

            def _on_split_err(err):
                if is_widget_alive(dlg) and is_widget_alive(note_lbl):
                    note_lbl.configure(text=f"Gagal sinkron QRIS server: {err}", fg=COLOR_RED)

            with non_blocking_busy():
                run_in_background(_gen_split, on_done=_on_split_gen, on_error=_on_split_err, root=dlg)

    def _get_split_amount(self, method_code: str) -> float:
        if not hasattr(self, "split_entries") or method_code not in self.split_entries:
            return 0.0
        try:
            return max(0.0, parse_rupiah_input(self.split_entries[method_code].get().strip() or "0"))
        except Exception:
            return 0.0

    def _fill_split_remainder(self, target_method: str):
        grand_total = self._get_grand_total()
        split_codes = ("CASH", "QRIS", "DEBIT", "POINT", "CREDIT")
        other_sum = sum(self._get_split_amount(m) for m in split_codes if m != target_method)
        rem = max(0.0, grand_total - other_sum)
        if target_method == "POINT":
            if not getattr(self, "selected_customer", None):
                messagebox.showwarning("Member Diperlukan", "Silakan pilih Member terdaftar [F9] terlebih dahulu untuk membayar dengan Poin!", parent=self)
                self._show_customer_picker()
                return
            pts_avail = float(self._get_selected_member_points())
            if pts_avail <= 0:
                messagebox.showwarning("Saldo Poin Kosong", "Member terpilih belum memiliki saldo poin yang dapat ditukar!", parent=self)
                return
            rem = float(int(min(rem, pts_avail)))
        ent = self.split_entries.get(target_method)
        if ent:
            ent.delete(0, "end")
            if rem > 0:
                ent.insert(0, self._format_cash_input(str(int(round(rem)))))
            self._on_split_entry_change(target_method)

    def _on_split_entry_change(self, changed_code=None):
        if changed_code and hasattr(self, "split_entries") and changed_code in self.split_entries:
            ent = self.split_entries[changed_code]
            raw = ent.get()
            formatted = self._format_cash_input(raw)
            if formatted != raw:
                ent.delete(0, "end")
                ent.insert(0, formatted)

        if self.selected_payment_method != "SPLIT":
            return

        grand_total = self._get_grand_total()
        split_codes = ("CASH", "QRIS", "DEBIT", "POINT", "CREDIT")
        tot_split = sum(self._get_split_amount(m) for m in split_codes)
        point_part = self._get_split_amount("POINT")
        qris_part = self._get_split_amount("QRIS")
        if hasattr(self, "btn_split_qris_preview"):
            if qris_part > 0:
                self.btn_split_qris_preview.configure(text=f"Tampilkan QRIS ({format_rupiah(qris_part)})")
                self.btn_split_qris_preview.pack(fill="x", pady=(0, 0))
            else:
                self.btn_split_qris_preview.pack_forget()

        pts_avail = self._get_selected_member_points()
        if point_part > 0 and not getattr(self, "selected_customer", None):
            self._set_change_banner("WAJIB MEMBER", TEXT_ON_DARK, POSNET_RED)
            return
        if point_part > pts_avail:
            self._set_change_banner(f"POIN KURANG ({pts_avail:,})", POSNET_YELLOW, POSNET_RED)
            return

        diff = tot_split - grand_total
        if diff < -0.01:
            self._set_change_banner(f"Kurang {format_rupiah(abs(diff))}", POSNET_YELLOW, POSNET_RED)
        else:
            self._set_change_banner(format_rupiah(max(0.0, diff)), TEXT_ON_DARK, POSNET_GREEN)

    def _on_cash_paid_change(self):
        if self.selected_payment_method == "QRIS":
            self._update_inline_qris_qr(self._get_grand_total())
            return
        if self.selected_payment_method == "POINT":
            self._refresh_point_payment_ui()
            return
        if self.selected_payment_method == "SPLIT":
            self._on_split_entry_change()
            return
        if self.selected_payment_method != "CASH":
            return

        # — Auto-format ribuan: strip, format, re-insert tanpa menggerakkan kursor jauh —
        try:
            raw = self.ent_cash_paid.get()
            formatted = self._format_cash_input(raw)
            if formatted != raw:
                try:
                    cursor_pos = self.ent_cash_paid.index("insert")
                except Exception:
                    cursor_pos = len(formatted)
                self.ent_cash_paid.delete(0, "end")
                self.ent_cash_paid.insert(0, formatted)
                # Sesuaikan posisi kursor: pertahankan offset dari kanan
                old_len = len(raw)
                new_len = len(formatted)
                new_pos = max(0, cursor_pos + (new_len - old_len))
                try:
                    self.ent_cash_paid.icursor(new_pos)
                except Exception:
                    pass
        except Exception:
            pass

        val_str = self.ent_cash_paid.get().strip().replace(".", "").replace(",", "")
        try:
            paid = parse_rupiah_input(val_str or "0")
        except Exception:
            paid = 0.0

        grand_total = self._get_grand_total()
        change = paid - grand_total
        # Warna & background box kembalian berubah secara semantik:
        # Hijau POSNET_GREEN saat cukup, merah POSNET_RED saat kurang
        if paid >= grand_total:
            change_text = format_rupiah(change)
            change_fg = TEXT_ON_DARK
            box_bg = POSNET_GREEN
        else:
            kurang = grand_total - paid
            change_text = f"-{format_rupiah(kurang)} (Kurang)"
            change_fg = TEXT_ON_DARK
            box_bg = POSNET_RED
        self.lbl_change.configure(text=change_text, fg=change_fg, bg=box_bg)
        if hasattr(self, "_lbl_kemb_title"):
            self._lbl_kemb_title.configure(fg=change_fg, bg=box_bg)
        if hasattr(self, "_box_change"):
            try:
                self._box_change["bg"] = box_bg
                for child in self._box_change.winfo_children():
                    try:
                        child["bg"] = box_bg
                    except Exception:
                        pass
            except Exception:
                pass


    def _get_grand_total(self):
        """
        Total tagihan yang ditagih ke pembeli.

        PPN-001 (FASE 3): nilai OTORITATIF diambil dari hasil preview server
        (satu sumber kebenaran untuk diskon & PPN) selama masih segar untuk
        keranjang saat ini. Bila belum tersedia, dihitung lokal sebagai perkiraan
        yang sengaja dibuat TIDAK lebih rendah dari angka server, sehingga kasir
        tidak pernah menagih kurang; server tetap penentu akhir saat checkout.
        """
        if self.cart and self.server_pricing_valid and self.server_pricing:
            try:
                return float(self.server_pricing.get("grand_total") or 0.0)
            except (TypeError, ValueError):
                pass
        return self._estimate_grand_total_local()

    def _estimate_tax_local(self):
        """Perkiraan (dpp, tax) lokal dari keranjang; (0, 0) bila tarif belum diketahui."""
        rate = float(getattr(self, "ppn_rate", None) if getattr(self, "ppn_rate", None) is not None else (os.getenv("PPN_RATE", "0.0") or 0.0))
        if rate <= 0.0:
            return 0.0, 0.0
        dpp = 0.0
        tax = 0.0
        price_inc = getattr(self, "price_includes_tax", None)
        if price_inc is None:
            price_inc = os.getenv("PRICE_INCLUDES_TAX", "false").lower() in ("true", "1", "yes")

        for i in self.cart:
            # Hanya produk dengan is_taxable = True / 1 di table products yang dikenakan PPN
            if not bool(i.get("is_taxable", False)):
                continue
            gross = float(i["qty"]) * float(i["sell_price"])
            if price_inc:
                line_dpp = round(gross / (1.0 + rate / 100.0), 2)
                line_tax = round(gross - line_dpp, 2)
            else:
                disc = float(i.get("discount_amount", 0.0) or 0.0)
                base = gross if i.get("is_reward") else max(0.0, gross - disc)
                line_dpp = base
                line_tax = round(base * rate / 100.0, 2)
            dpp += line_dpp
            tax += line_tax
        return round(dpp, 2), round(tax, 2)

    def _estimate_tax_on_rewards_local(self):
        """Perkiraan PPN atas barang hadiah BOGO agar estimasi lokal selalu sinkron dengan server."""
        rate = float(getattr(self, "ppn_rate", None) if getattr(self, "ppn_rate", None) is not None else (os.getenv("PPN_RATE", "0.0") or 0.0))
        if rate <= 0.0:
            return 0.0
        price_inc = getattr(self, "price_includes_tax", None)
        if price_inc is None:
            price_inc = os.getenv("PRICE_INCLUDES_TAX", "false").lower() in ("true", "1", "yes")
        reward_tax = 0.0
        for i in self.cart:
            if not i.get("is_reward") or not bool(i.get("is_taxable", False)):
                continue
            gross = float(i["qty"]) * float(i["sell_price"])
            if price_inc:
                line_dpp = round(gross / (1.0 + rate / 100.0), 2)
                reward_tax += round(gross - line_dpp, 2)
            else:
                reward_tax += round(gross * rate / 100.0, 2)
        return round(reward_tax, 2)

    def _estimate_grand_total_local(self):
        subtotal = sum(float(i["qty"]) * float(i["sell_price"]) for i in self.cart)
        total_discount = sum(float(i.get("discount_amount", 0.0) or 0.0) for i in self.cart)
        price_inc = getattr(self, "price_includes_tax", None)
        if price_inc is None:
            price_inc = os.getenv("PRICE_INCLUDES_TAX", "false").lower() in ("true", "1", "yes")
        if price_inc:
            # Parity dengan server: pemberian cuma-cuma (hadiah BOGO) tetap terutang PPN
            return max(0.0, subtotal - total_discount + self._estimate_tax_on_rewards_local())
        _, tax = self._estimate_tax_local()
        return max(0.0, subtotal - total_discount) + tax

    def _render_tax_rows(self, dpp_val, tax_val, tax_reward_val=0.0):
        """Munculkan baris DPP & PPN hanya saat tarif PPN aktif."""
        rate = float(getattr(self, "ppn_rate", None) if getattr(self, "ppn_rate", None) is not None else (os.getenv("PPN_RATE", "0.0") or 0.0))
        if not hasattr(self, "row_dpp"):
            return
        if rate <= 0.0:
            self.row_dpp.pack_forget()
            self.row_ppn.pack_forget()
            if hasattr(self, "row_ppn_reward"):
                self.row_ppn_reward.pack_forget()
            return
        if not self.row_ppn.winfo_ismapped():
            self.row_ppn.pack(fill="x", padx=8, pady=0, before=self.sep_totals)
        if not self.row_dpp.winfo_ismapped():
            self.row_dpp.pack(fill="x", padx=8, pady=0, before=self.row_ppn)
        price_inc = getattr(self, "price_includes_tax", None)
        if price_inc is None:
            price_inc = os.getenv("PRICE_INCLUDES_TAX", "false").lower() in ("true", "1", "yes")
        inc_lbl = " (Termasuk)" if price_inc else ""
        self.lbl_ppn_title.configure(text=f"PPN ({rate:g}%){inc_lbl}:")
        self.lbl_dpp.configure(text=format_rupiah(dpp_val))
        self.lbl_ppn.configure(text=format_rupiah(tax_val))
        if hasattr(self, "row_ppn_reward"):
            if price_inc and float(tax_reward_val or 0.0) > 0.0:
                if not self.row_ppn_reward.winfo_ismapped():
                    self.row_ppn_reward.pack(fill="x", padx=8, pady=0, before=self.sep_totals)
                self.lbl_ppn_reward.configure(text=format_rupiah(tax_reward_val))
            else:
                self.row_ppn_reward.pack_forget()

    def _load_ppn_config(self):
        """
        PPN-001 (FASE 3): ambil tarif PPN efektif dari server / .env (sumber tunggal).
        Bila request belum selesai / gagal, fallback otomatis ke .env tanpa ada hardcode.
        """
        env_rate = float(os.getenv("PPN_RATE", "0.0") or 0.0)
        env_inc = os.getenv("PRICE_INCLUDES_TAX", "false").lower() in ("true", "1", "yes")

        def _fetch():
            return api_client.get_ppn_config()

        def _on_done(res):
            if not is_widget_alive(self) or not res:
                return
            try:
                self.ppn_rate = float(res.get("ppn_rate", env_rate) or env_rate)
                self.price_includes_tax = bool(res.get("price_includes_tax", env_inc))
            except (TypeError, ValueError):
                self.ppn_rate = env_rate
                self.price_includes_tax = env_inc
            self.render_cart()

        def _on_err(err):
            self.ppn_rate = env_rate
            self.price_includes_tax = env_inc

        with non_blocking_busy():
            run_in_background(_fetch, on_done=_on_done, on_error=_on_err, root=self)

    def _sync_bogo_rewards(self):
        """
        Sinkronisasi otomatis item hadiah promosi (BUY_X_GET_Y / Beli X Gratis Y).
        Jika produk utama yang memenuhi syarat ada di keranjang:
        - Masukkan item hadiah secara otomatis dengan diskon 100% (Rp 0).
        - Sesuaikan kuantitas hadiah secara proporsional sesuai kelipatan beli.
        - Hapus item hadiah jika produk utama dihapus atau kuantitasnya kurang dari batas minimal.
        """
        if not hasattr(self, "dismissed_reward_promo_ids"):
            self.dismissed_reward_promo_ids = set()

        if not getattr(self, "active_promotions", None):
            self.cart = [it for it in self.cart if not it.get("is_reward")]
            return

        cust_rec = getattr(self, "selected_customer", None)
        cust_tier = (cust_rec.get("tier", "REGULAR").upper()) if cust_rec else "REGULAR"
        today_val = get_today_wib()
        today_str = str(today_val)[:10] if today_val else ""

        # Dapatkan semua promo BUY_X_GET_Y yang valid saat ini
        bogo_promos = []
        for prm in self.active_promotions:
            if not prm.get("is_active", True):
                continue
            ptype = prm.get("promo_type", "")
            if hasattr(ptype, "value"):
                ptype = ptype.value
            if str(ptype).upper() != "BUY_X_GET_Y":
                continue

            target_t = prm.get("target_tier", "ALL")
            if target_t and target_t != "ALL" and target_t.upper() != cust_tier:
                continue

            s_date = prm.get("start_date")
            if s_date and s_date != "-" and today_str < str(s_date)[:10]:
                continue
            e_date = prm.get("end_date")
            if e_date and e_date != "-" and today_str > str(e_date)[:10]:
                continue

            bogo_promos.append(prm)

        active_bogo_promo_ids = {p["id"] for p in bogo_promos}

        # 1. Bersihkan item hadiah di keranjang jika promonya sudah tidak aktif
        to_remove_indices = []
        for idx, it in enumerate(self.cart):
            if it.get("is_reward") and it.get("reward_promo_id") not in active_bogo_promo_ids:
                to_remove_indices.append(idx)
        for idx in reversed(to_remove_indices):
            self.cart.pop(idx)

        # 2. Evaluasi setiap promo BOGO
        for prm in bogo_promos:
            promo_id = prm["id"]
            if promo_id in self.dismissed_reward_promo_ids:
                continue

            min_q = prm.get("min_purchase_qty", 1) or 1
            reward_q_per_min = prm.get("reward_qty", 1) or 1
            pid = prm.get("product_id")
            cat_id = prm.get("category_id")

            # Hitung total kuantitas produk utama (bukan hadiah) yang memenuhi kriteria
            qualifying_items = [
                it for it in self.cart
                if not it.get("is_reward") and (
                    (pid is not None and it.get("product_id") == pid) or
                    (cat_id is not None and it.get("category_id") == cat_id)
                )
            ]

            total_purchased_qty = sum(it.get("qty", 0) for it in qualifying_items)
            multiplier = total_purchased_qty // min_q
            expected_reward_qty = multiplier * reward_q_per_min

            reward_item = next(
                (it for it in self.cart if it.get("is_reward") and it.get("reward_promo_id") == promo_id),
                None
            )

            if expected_reward_qty > 0:
                if reward_item:
                    reward_item["qty"] = expected_reward_qty
                    reward_item["discount_amount"] = expected_reward_qty * reward_item["sell_price"]
                else:
                    rew_pid = prm.get("reward_product_id") or pid
                    rew_name = prm.get("reward_product_name")
                    rew_barcode = prm.get("reward_product_barcode")
                    rew_price = prm.get("reward_product_sell_price")
                    rew_unit = prm.get("reward_product_unit")
                    rew_shelf_id = None
                    rew_stock = None

                    # Cek di qualifying_items (misal Beli Asam Jawa Gratis Asam Jawa)
                    source_item = next((it for it in qualifying_items if it["product_id"] == rew_pid), None)
                    if source_item:
                        rew_name = rew_name or source_item["name"]
                        rew_barcode = rew_barcode or source_item.get("barcode")
                        rew_price = source_item["sell_price"] if rew_price is None else rew_price
                        rew_unit = rew_unit or source_item.get("unit", "PCS")
                        rew_shelf_id = source_item.get("rack_shelf_id")
                        rew_stock = source_item.get("available_stock")

                    # Jika belum lengkap, cari di self.products
                    if not rew_name or rew_price is None:
                        prod_match = next((p for p in getattr(self, "products", []) if p.get("id") == rew_pid), None)
                        if prod_match:
                            rew_name = rew_name or prod_match.get("name")
                            rew_barcode = rew_barcode or prod_match.get("barcode") or prod_match.get("sku") or prod_match.get("code")
                            rew_price = float(prod_match.get("sell_price", 0.0)) if rew_price is None else rew_price
                            rew_unit = rew_unit or prod_match.get("unit", "PCS")
                            rew_stock = prod_match.get("total_stock")

                    rew_price = float(rew_price or 0.0)
                    rew_name = rew_name or "Produk Hadiah"
                    clean_name = rew_name.replace("[HADIAH] ", "")
                    full_name = f"[HADIAH] {clean_name}"

                    new_reward = {
                        "product_id": rew_pid,
                        "barcode": rew_barcode or "-",
                        "name": full_name,
                        "unit": rew_unit or "PCS",
                        "sell_price": rew_price,
                        "rack_shelf_id": rew_shelf_id,
                        "qty": expected_reward_qty,
                        "available_stock": rew_stock,
                        "discount_amount": expected_reward_qty * rew_price,
                        "is_reward": True,
                        "reward_promo_id": promo_id,
                        "reward_source_product_id": pid or (qualifying_items[0]["product_id"] if qualifying_items else None),
                        "promo_tag": f"Gratis ({prm.get('name', 'BOGO')})",
                        "is_taxable": bool(prod_match.get("is_taxable", True)) if ("prod_match" in locals() and prod_match) else True
                    }
                    self.cart.append(new_reward)
            else:
                if reward_item:
                    self.cart.remove(reward_item)

    def _recalculate_promos(self):
        cust_query = self.ent_customer.get().strip() if hasattr(self, "ent_customer") else "Umum"
        cust_rec = self.selected_customer

        cust_tier = (cust_rec.get("tier", "REGULAR").upper()) if cust_rec else "REGULAR"
        # Member mendapat potongan harga; harga grosir bertingkat berlaku untuk semua konsumen.
        tier_map = {"REGULAR": 0.0, "SILVER": 2.0, "GOLD": 5.0, "PLATINUM": 10.0}
        raw_member_disc = float(cust_rec.get("discount_percent") or 0.0) if cust_rec else 0.0
        if raw_member_disc <= 0:
            raw_member_disc = tier_map.get(cust_tier, 0.0)
        member_disc_pct = min(raw_member_disc, 20.0)

        for item in self.cart:
            if "base_price" in item and not item.get("is_reward"):
                item["sell_price"] = item["base_price"]
            pid = item["product_id"]
            qty = item["qty"]
            price = item["sell_price"]
            gross = qty * price

            if item.get("is_reward"):
                # Item hadiah selalu 100% gratis
                item["discount_amount"] = gross
                prm_id = item.get("reward_promo_id")
                matching_prm = next((p for p in getattr(self, "active_promotions", []) if p.get("id") == prm_id), None)
                prm_title = matching_prm.get("name") if matching_prm else "Hadiah Promo"
                item["promo_tag"] = f"Gratis ({prm_title})"
                continue

            # Harga grosir bertingkat berlaku untuk SEMUA konsumen (berdasarkan qty).
            candidates = []
            for label, min_key, price_key in (
                ("Silver", "tier_silver_min_qty", "tier_silver_price"),
                ("Gold", "tier_gold_min_qty", "tier_gold_price"),
                ("Platinum", "tier_platinum_min_qty", "tier_platinum_price"),
            ):
                min_q = int(item.get(min_key, 0) or 0)
                prc = float(item.get(price_key, 0.0) or 0.0)
                if min_q > 0 and prc > 0 and qty >= min_q:
                    candidates.append((prc, label))
            wholesale_tier_price, wholesale_tier_label = min(candidates, key=lambda c: c[0]) if candidates else (0.0, "")

            base_p = item.get("base_price", price)
            # Harga tier yang tidak lebih murah dari harga normal diabaikan (salah konfigurasi).
            if wholesale_tier_price >= base_p:
                wholesale_tier_price, wholesale_tier_label = 0.0, ""

            buy_price = float(item.get("buy_price", 0.0) or 0.0)
            if wholesale_tier_price > 0 and buy_price > 0:
                wholesale_tier_price = max(wholesale_tier_price, buy_price)
            if wholesale_tier_price >= base_p:
                wholesale_tier_price, wholesale_tier_label = 0.0, ""

            price = wholesale_tier_price if wholesale_tier_price > 0 else base_p
            item["sell_price"] = price
            gross = qty * price
            tier_savings = (base_p - price) * qty if wholesale_tier_price > 0 else 0.0

            applicable_promos = []
            for prm in self.active_promotions:
                if not prm.get("is_active", True):
                    continue
                target_t = prm.get("target_tier", "ALL")
                if target_t and target_t != "ALL" and target_t.upper() != cust_tier:
                    continue

                is_prod_match = (prm.get("product_id") == pid)
                min_q = prm.get("min_purchase_qty", 1) or 1

                if is_prod_match and qty >= min_q:
                    p_disc = 0.0
                    ptype = prm.get("promo_type", "DIRECT_DISCOUNT")
                    if hasattr(ptype, "value"):
                        ptype = ptype.value
                    ptype = str(ptype).upper()

                    if ptype == "BUY_X_GET_Y":
                        # BOGO memberikan diskon 100% pada baris hadiah is_reward=True, bukan diskon tunai pada barang utama
                        p_disc = 0.0
                    elif prm.get("discount_amount") and float(prm["discount_amount"]) > 0:
                        p_disc = float(prm["discount_amount"]) * qty
                    elif prm.get("discount_percent") and float(prm["discount_percent"]) > 0:
                        p_disc = (float(prm["discount_percent"]) / 100.0) * gross

                    applicable_promos.append((prm, p_disc))

            member_disc = (member_disc_pct / 100.0) * gross if member_disc_pct > 0 else 0.0
            line_disc = 0.0
            promo_tag = ""

            if applicable_promos:
                top_prm, top_disc = max(applicable_promos, key=lambda x: x[1])
                prm_name = top_prm.get("name", "Promo")
                has_bogo_reward = any(
                    it.get("is_reward") and it.get("reward_promo_id") == top_prm.get("id")
                    for it in self.cart
                )
                if top_prm.get("is_stackable"):
                    line_disc = top_disc + member_disc
                    promo_tag = f"{prm_name} + Member" if member_disc > 0 else f"{prm_name}"
                else:
                    if top_disc >= member_disc and top_disc > 0:
                        line_disc = top_disc
                        promo_tag = f"{prm_name}"
                    elif has_bogo_reward:
                        line_disc = member_disc
                        promo_tag = f"{prm_name} + Member ({cust_tier})" if member_disc > 0 else f"{prm_name}"
                    elif member_disc > 0:
                        line_disc = member_disc
                        promo_tag = f"Member ({cust_tier})"
                    else:
                        line_disc = 0.0
                        promo_tag = f"{prm_name}"
            elif member_disc > 0:
                line_disc = member_disc
                promo_tag = f"Member ({cust_tier})"

            item["discount_amount"] = min(line_disc, gross)
            item["is_wholesale"] = wholesale_tier_price > 0
            item["tier_savings"] = tier_savings if wholesale_tier_price > 0 else 0.0
            item["normal_price"] = base_p
            if wholesale_tier_price > 0:
                # Harga grosir sudah menjadi harga dasar; diskon promo/member tetap dihitung di atasnya.
                item["promo_tag"] = f"Grosir ({wholesale_tier_label})" + (f" + {promo_tag}" if promo_tag else "")
            else:
                item["promo_tag"] = promo_tag

            # Floor Price Guard: Total diskon tidak boleh membuat harga jual di bawah modal HPP
            if buy_price > 0 and not item.get("is_reward"):
                max_allowable_disc = max(0.0, (item["sell_price"] * qty) - (buy_price * qty))
                item["discount_amount"] = min(item["discount_amount"], max_allowable_disc)

        # Background Server Preview Sync (Canonical pricing parity & live stock check)
        self._schedule_server_preview_sync()

    def _schedule_server_preview_sync(self):
        # PPN-001 (FASE 3): begitu keranjang berubah, total server dianggap
        # tidak segar lagi sampai preview untuk keranjang baru tiba kembali.
        self.server_pricing_valid = False
        if getattr(self, "_preview_sync_timer", None):
            try:
                self.after_cancel(self._preview_sync_timer)
            except Exception:
                pass
            self._preview_sync_timer = None

        if self.cart:
            self._preview_sync_timer = safe_after(self, 250, self._do_server_preview_sync)

    def _do_server_preview_sync(self):
        self._preview_sync_timer = None
        if not is_widget_alive(self) or not self.cart:
            return

        store_id = client_config.get("store_id", 1)
        cust_name = self.selected_customer.get("name") if self.selected_customer else (self.ent_customer.get().strip() if hasattr(self, "ent_customer") else "Umum")
        cust_id = self.selected_customer.get("id") if self.selected_customer else None

        items_payload = [{
            "product_id": i["product_id"],
            "rack_shelf_id": i.get("rack_shelf_id"),
            "qty": i["qty"],
            "sell_price": i.get("base_price", i["sell_price"]),
            "discount_amount": i.get("discount_amount", 0.0),
            "is_reward": bool(i.get("is_reward", False)),
            "reward_promo_id": i.get("reward_promo_id")
        } for i in self.cart]

        cart_sig = [(i["product_id"], i["qty"], bool(i.get("is_reward", False))) for i in self.cart]

        def _fetch():
            return api_client.preview_checkout(
                store_id=store_id,
                items=items_payload,
                customer_name=cust_name,
                customer_id=cust_id
            )

        def _on_done(res):
            if not is_widget_alive(self) or not res:
                return

            current_sig = [(i["product_id"], i["qty"], bool(i.get("is_reward", False))) for i in self.cart]
            if current_sig != cart_sig:
                return

            # PPN-001 (FASE 3): simpan total OTORITATIF server untuk keranjang ini
            # (diskon + DPP + PPN + total akhir). Angka inilah yang ditampilkan dan
            # divalidasi saat pembayaran, sehingga kasir & struk tidak pernah beda.
            try:
                self.ppn_rate = float(res.get("tax_rate") or 0.0)
            except (TypeError, ValueError):
                pass

            new_pricing = {
                "subtotal": float(res.get("subtotal") or 0.0),
                "total_discount": float(res.get("total_discount") or 0.0),
                "dpp": float(res.get("dpp") or 0.0),
                "tax": float(res.get("tax") or 0.0),
                "tax_on_rewards": float(res.get("tax_on_rewards") or 0.0),
                "grand_total": float(res.get("grand_total") or 0.0),
            }
            pricing_changed = self.server_pricing != new_pricing
            self.server_pricing = new_pricing
            self.server_pricing_valid = True

            server_items = res.get("items", [])
            has_change = pricing_changed

            server_item_map = {(it["product_id"], bool(it.get("is_reward", False))): it for it in server_items}
            for item in self.cart:
                key = (item["product_id"], bool(item.get("is_reward", False)))
                s_item = server_item_map.get(key)
                if s_item:
                    if "available_stock" in s_item:
                        item["available_stock"] = s_item["available_stock"]
                    s_disc = float(s_item.get("discount_amount", 0.0))
                    s_tag = s_item.get("promo_tag", "")
                    s_price = float(s_item.get("sell_price", item["sell_price"]))
                    if (
                        abs(item.get("discount_amount", 0.0) - s_disc) > 0.01
                        or item.get("promo_tag") != s_tag
                        or abs(item.get("sell_price", 0.0) - s_price) > 0.01
                    ):
                        item["discount_amount"] = s_disc
                        item["promo_tag"] = s_tag
                        item["sell_price"] = s_price
                        if "is_wholesale" in s_item:
                            item["is_wholesale"] = bool(s_item["is_wholesale"])
                        if "normal_price" in s_item:
                            item["normal_price"] = float(s_item["normal_price"])
                        has_change = True

            warnings = res.get("stock_warnings", [])
            self.stock_warnings = warnings
            if warnings and hasattr(self, "lbl_catalog_status"):
                w = warnings[0]
                self.lbl_catalog_status.configure(
                    text=f"[PERINGATAN STOK] {w['product_name'][:20]} tersisa {w['available_stock']} (diminta: {w['requested_qty']})"
                )

            if has_change:
                if getattr(self, "_qty_editor", None) is not None:
                    self._pending_cart_render = True
                else:
                    self.render_cart()

        def _on_error(err):
            logger.warning(f"[POS Pricing Recalc] Gagal hitung pricing di server: {err}")

        with non_blocking_busy():
            run_in_background(_fetch, on_done=_on_done, on_error=_on_error, root=self)

    def _invalidate_checkout_key(self):
        """Membatalkan idempotency key aktif hanya saat terjadi mutasi riil keranjang oleh pengguna atau pembayaran selesai."""
        self._active_checkout_key = None

    def render_cart(self):
        if getattr(self, "_qty_editor", None) is not None and not getattr(self, "_qty_editor_closing", False):
            self._close_qty_editor(commit=False, refocus_scanner=False)
        self._pending_cart_render = False
        self.cart_tree.delete(*self.cart_tree.get_children())

        subtotal = 0.0
        total_discount = 0.0

        for i, item in enumerate(self.cart, start=1):
            item_subtotal = round((item["qty"] * item["sell_price"]) - item["discount_amount"])
            subtotal += round(item["qty"] * item["sell_price"])
            total_discount += item["discount_amount"]

            display_name = item["name"]
            if item.get("promo_tag"):
                display_name = f"{item['name']}  [{item['promo_tag']}]"
            if item.get("available_stock") is not None and item["qty"] > item["available_stock"]:
                sisa_str = f"{item['available_stock']:g}".replace(".", ",")
                display_name = f"[STOK KURANG] {display_name} (Sisa: {sisa_str})"

            qty_disp = f"{item['qty']:g}".replace(".", ",")
            row_tags = ("reward_row",) if item.get("is_reward") else (get_zebra_tag(i - 1),)
            self.cart_tree.insert("", "end", values=(
                i,
                item.get("barcode") or item.get("code") or "-",
                display_name,
                qty_disp,
                item.get("unit", "PCS"),
                f"{item['sell_price']:,.0f}".replace(",", "."),
                f"{item['discount_amount']:,.0f}".replace(",", "."),
                f"{item_subtotal:,.0f}".replace(",", ".")
            ), tags=row_tags)

        # PPN-001 (FASE 3): angka otoritatif dari server (termasuk PPN) dipakai
        # begitu tersedia; sebelum itu tampilkan perkiraan lokal yang setara.
        if self.cart and self.server_pricing_valid and self.server_pricing:
            if self.server_pricing.get("subtotal") is not None:
                subtotal = float(self.server_pricing["subtotal"])
            if self.server_pricing.get("total_discount") is not None:
                total_discount = float(self.server_pricing["total_discount"])
            dpp_val = float(self.server_pricing.get("dpp") or 0.0)
            tax_val = float(self.server_pricing.get("tax") or 0.0)
            tax_reward_val = float(self.server_pricing.get("tax_on_rewards") or 0.0)
            grand_total = float(self.server_pricing.get("grand_total") or 0.0)
        else:
            dpp_val, tax_val = self._estimate_tax_local()
            tax_reward_val = self._estimate_tax_on_rewards_local()
            grand_total = self._estimate_grand_total_local()

        self.lbl_subtotal.configure(text=format_rupiah(subtotal))
        self.lbl_discount.configure(text=f"-{format_rupiah(total_discount)}")
        self._render_tax_rows(dpp_val, tax_val, tax_reward_val)
        self.lbl_grand_total.configure(text=format_rupiah(grand_total))
        self._on_cash_paid_change()
        self._sync_customer_display()

    def load_catalog(self, query=None, limit=None, update_status=True, debounce=False):
        """Memuat katalog produk secara terbatas (lazy-loading) untuk performa instan.

        Menggunakan debounce + sequence guard agar pengetikan cepat tidak memicu
        banyak request dan response lama tidak menimpa data terbaru.
        """
        store_id = client_config.get("store_id", 1)
        q = query if query is not None else self.ent_scan.get().strip()
        effective_limit = limit if limit is not None else (50 if q else 25)

        # Debounce: tunda eksekusi hingga user berhenti mengetik.
        if getattr(self, "_catalog_timer", None):
            try:
                self.after_cancel(self._catalog_timer)
            except Exception:
                pass
            self._catalog_timer = None

        seq = getattr(self, "_catalog_seq", 0) + 1
        self._catalog_seq = seq

        def _fetch():
            return api_client.get_products(
                store_id=store_id,
                query=q if q else None,
                limit=effective_limit,
                include_forecasting=False,
            )

        def _update_ui(products):
            # Abaikan response lama bila sudah ada permintaan lebih baru.
            if seq != getattr(self, "_catalog_seq", 0):
                return
            if not is_widget_alive(self):
                return
            products = products or []
            self.products = products
            self._populate_catalog_tree(products)
            if update_status and hasattr(self, "lbl_catalog_status"):
                if not q:
                    self.lbl_catalog_status.configure(
                        text=f"Siap scan barcode (Katalog: {len(products)} item terindeks)."
                    )
                else:
                    self.lbl_catalog_status.configure(
                        text=f"Ditemukan {len(products)} produk untuk '{q}'"
                    )

        def _on_error(err):
            if seq != getattr(self, "_catalog_seq", 0):
                return
            if not is_widget_alive(self):
                return
            if update_status and hasattr(self, "lbl_catalog_status"):
                self.lbl_catalog_status.configure(text=f"Gagal memuat katalog: {err}")
            logger.warning(f"[POS Catalog] Gagal memuat katalog produk: {err}")

        def _do_load():
            self._catalog_timer = None
            with non_blocking_busy():
                run_in_background(_fetch, on_done=_update_ui, on_error=_on_error, root=self)

        if not debounce:
            # Jalankan fetch secara langsung khusus pada unit test (mock) agar hasil terdeteksi seketika.
            # Di mode produksi, selalu jalankan di background thread agar tidak membekukan UI Tkinter.
            if os.environ.get("PYTEST_CURRENT_TEST"):
                try:
                    res = _fetch()
                    if hasattr(self, "after"):
                        safe_after(self, 0, lambda r=res: _update_ui(r))
                    else:
                        _update_ui(res)
                except Exception as e:
                    if hasattr(self, "after"):
                        safe_after(self, 0, lambda err=e: _on_error(err))
                    else:
                        _on_error(e)
                return
            _do_load()
            return

        self._catalog_timer = safe_after(self, 250, _do_load)

    def _populate_catalog_tree(self, products):
        self.catalog_tree.delete(*self.catalog_tree.get_children())

        for p in products:
            p_code = p.get("barcode") or p.get("sku") or p.get("code") or f"{p['id']:08d}"
            self.catalog_tree.insert("", "end", iid=str(p["id"]), values=(
                p_code,
                p["name"],
                f"{p['sell_price']:,.0f}".replace(",", "."),
                f"{p.get('total_stock', 0)} {p.get('unit', 'PCS')}"
            ))

    # --- CHECKOUT FLOW ---
    def open_checkout(self):
        """Metode kompatibilitas lama yang mengarahkan kasir langsung ke panel pembayaran."""
        if not self.cart:
            messagebox.showinfo("Keranjang Kosong", "Masukkan barang ke keranjang belanja terlebih dahulu!", parent=self)
            self.focus_scanner()
            return

        if self.selected_payment_method == "CASH":
            self.ent_cash_paid.focus_set()
            self.ent_cash_paid.select_range(0, "end")
        else:
            self._do_execute_checkout()

    def _do_execute_checkout(self):
        if getattr(self, "is_checking_out", False):
            return
        if getattr(self, "_qty_editor", None) is not None:
            if not self._close_qty_editor(commit=True, refocus_scanner=False):
                return

        if not self.cart:
            messagebox.showinfo("Keranjang Kosong", "Masukkan barang ke keranjang belanja terlebih dahulu!", parent=self)
            self.focus_scanner()
            return

        if not self.main_app.active_shift:
            messagebox.showwarning("Shift Tidak Aktif", "Buka sesi shift kasir terlebih dahulu sebelum transaksi!", parent=self)
            self.main_app.switch_to_tab("shift")
            return

        # Pre-checkout cross-day shift guard
        if hasattr(self.main_app, "active_shift") and self.main_app.active_shift:
            if self.main_app.active_shift.get("is_cross_day"):
                start_d = self.main_app.active_shift.get("start_date") or "hari sebelumnya"
                days = self.main_app.active_shift.get("days_open", 1)
                messagebox.showerror(
                    "Akses POS Dikunci (Shift Lintas Hari)",
                    f"PEMBAYARAN DITOLAK!\n\n"
                    f"Sesi shift kasir ini dibuka pada tanggal {start_d} ({days} hari yang lalu) dan telah melewati pergantian hari operasional.\n\n"
                    f"Shift lintas tanggal tidak dapat digunakan untuk transaksi baru demi menjaga akurasi rekonsiliasi kas laci dan Tutup Hari (EOD).\n\n"
                    f"Silakan tutup shift ini terlebih dahulu di menu Sesi Shift, lalu buka shift baru hari ini.",
                    parent=self
                )
                self.main_app.switch_to_tab("shift")
                return

        # Pre-checkout live stock validation guard (revalidated against server preview)
        insufficient_items = [
            i for i in self.cart
            if i.get("available_stock") is not None and i["qty"] > i["available_stock"]
        ]
        if insufficient_items:
            first_bad = insufficient_items[0]
            avail_q = f"{float(first_bad.get('available_stock', 0)):g}"
            req_q = f"{float(first_bad['qty']):g}"
            unit_q = first_bad.get("unit", "PCS")
            messagebox.showerror(
                "Stok Toko Tidak Cukup",
                f"Stok produk '{first_bad['name']}' tidak mencukupi untuk melanjutkan pembayaran!\n\n"
                f"• Tersedia di toko: {avail_q} {unit_q}\n"
                f"• Diminta di keranjang: {req_q} {unit_q}\n\n"
                f"Silakan sesuaikan kuantitas barang terlebih dahulu.",
                parent=self
            )
            return

        grand_total = self._get_grand_total()
        method = self.selected_payment_method
        split_payments_payload = None

        if method == "CASH":
            try:
                pay_amount = parse_rupiah_input(self.ent_cash_paid.get().strip() or "0")
            except Exception:
                pay_amount = 0.0

            if pay_amount < grand_total:
                messagebox.showwarning(
                    "Pembayaran Kurang",
                    f"Uang yang diterima ({format_rupiah(pay_amount)}) kurang dari total tagihan ({format_rupiah(grand_total)})!",
                    parent=self
                )
                self.ent_cash_paid.focus_set()
                return
        elif method == "SPLIT":
            split_ref = self.ent_split_ref.get().strip() if hasattr(self, "ent_split_ref") else ""
            split_payments_payload = []
            cash_part = 0.0
            noncash_part = 0.0
            for m_code in ("CASH", "QRIS", "DEBIT", "POINT", "CREDIT"):
                amt_v = self._get_split_amount(m_code)
                if amt_v > 0:
                    if m_code == "CASH":
                        cash_part += amt_v
                    else:
                        noncash_part += amt_v
                    split_payments_payload.append({
                        "payment_method": m_code,
                        "amount": amt_v,
                        "reference_no": split_ref if (m_code in ("QRIS", "DEBIT") and split_ref) else None
                    })
            pay_amount = cash_part + noncash_part
            if not split_payments_payload or pay_amount < grand_total - 0.01:
                messagebox.showwarning(
                    "Split Bill Kurang",
                    f"Total rincian Split Bill ({format_rupiah(pay_amount)}) masih kurang dari total tagihan ({format_rupiah(grand_total)})!",
                    parent=self
                )
                return
            if noncash_part > grand_total + 0.01:
                messagebox.showwarning(
                    "Split Bill Non-Tunai Berlebih",
                    f"Total porsi Non-Tunai/Poin/Kredit ({format_rupiah(noncash_part)}) tidak boleh melebihi total tagihan ({format_rupiah(grand_total)})!",
                    parent=self
                )
                return
        else:
            pay_amount = grand_total

        # Validasi Member & Saldo Poin untuk pembayaran POINT atau Split Bill dengan porsi POINT
        point_part = 0.0
        if method == "POINT":
            point_part = grand_total
        elif method == "SPLIT" and split_payments_payload:
            point_part = sum(float(sp.get("amount", 0) or 0) for sp in split_payments_payload if sp.get("payment_method") == "POINT")

        if method == "POINT" or point_part > 0:
            cust_obj_sel = getattr(self, "selected_customer", None)
            if not cust_obj_sel or not isinstance(cust_obj_sel, dict) or not cust_obj_sel.get("id"):
                messagebox.showerror(
                    "Member Wajib Dipilih",
                    "PEMBAYARAN POIN DITOLAK!\n\n"
                    "Penukaran Poin Member (1 poin = Rp 1) wajib memilih Member terdaftar terlebih dahulu [F9]!",
                    parent=self
                )
                self._show_customer_picker()
                return
            pts_avail = self._get_selected_member_points()
            if abs(point_part - round(point_part)) > 0.001:
                messagebox.showwarning(
                    "Nominal Poin Tidak Bulat",
                    "Nominal pembayaran poin harus kelipatan Rp 1 bulat (1 poin = Rp 1)!",
                    parent=self
                )
                return
            req_pts = int(round(point_part))
            if req_pts > pts_avail:
                messagebox.showerror(
                    "Saldo Poin Tidak Mencukupi",
                    f"Saldo poin member '{cust_obj_sel.get('name', '-')}' tidak mencukupi!\n\n"
                    f"Saldo Tersedia : {pts_avail:,} poin\n"
                    f"Poin Dibutuhkan: {req_pts:,} poin\n\n"
                    f"Gunakan Split Bill untuk menggabungkan sisa tagihan dengan Tunai/QRIS/Debit.",
                    parent=self
                )
                return

        # GEMINI.md Bab 5.3: Transaksi kredit (tempo) atau Split Bill dengan porsi kredit WAJIB memilih pelanggan terdaftar
        has_credit_split = False
        if method == "SPLIT" and split_payments_payload:
            has_credit_split = any(sp.get("payment_method") == "CREDIT" and sp.get("amount", 0) > 0 for sp in split_payments_payload)

        if method == "CREDIT" or has_credit_split:
            cust_id = None
            if getattr(self, "selected_customer", None) and isinstance(self.selected_customer, dict):
                cust_id = self.selected_customer.get("id")
            if not cust_id:
                messagebox.showerror(
                    "Pelanggan Wajib Dipilih",
                    "PEMBAYARAN DITOLAK!\n\n"
                    "Transaksi kredit (tempo) atau Split Bill dengan porsi piutang WAJIB memilih pelanggan terdaftar!\n\n"
                    "Silakan cari dan pilih pelanggan terlebih dahulu.",
                    parent=self
                )
                self._show_customer_picker()
                return

        self._process_checkout(method, pay_amount, split_payments=split_payments_payload)

    def _reset_checkout_lock(self):
        self.is_checking_out = False
        if hasattr(self, "btn_execute_pay") and is_widget_alive(self.btn_execute_pay):
            self.btn_execute_pay.configure(state="normal")

    def _process_checkout(self, payment_method, pay_amount, split_payments=None):
        # APP-005: Debounce in-flight checkout requests to prevent double-charging
        if getattr(self, "is_checking_out", False):
            return
        self.is_checking_out = True

        if hasattr(self, "btn_execute_pay") and is_widget_alive(self.btn_execute_pay):
            self.btn_execute_pay.configure(state="disabled")
        if hasattr(self, "lbl_catalog_status") and is_widget_alive(self.lbl_catalog_status):
            self.lbl_catalog_status.configure(text="Sedang memproses transaksi pembayaran...")
        try:
            self.update_idletasks()
        except Exception:
            pass

        cust_name = self.selected_customer.get("name") if self.selected_customer else (self.ent_customer.get().strip() or "Umum")
        cust_id = self.selected_customer.get("id") if self.selected_customer else None

        has_credit_split = any(sp.get("payment_method") == "CREDIT" and float(sp.get("amount", 0)) > 0 for sp in (split_payments or []))
        # Guard: Transaksi Kredit / Piutang (termasuk Split Bill dengan porsi Kredit) wajib memilih member terdaftar
        if (payment_method == "CREDIT" or has_credit_split) and (not cust_id and cust_name.lower() in ("umum", "")):
            messagebox.showwarning(
                "Pilih Member / Pelanggan",
                "Transaksi KREDIT / PIUTANG wajib dikaitkan dengan Member / Pelanggan terdaftar.\nSilakan cari atau pilih member terlebih dahulu [F9]!",
                parent=self
            )
            self.ent_customer.focus_set()
            self._reset_checkout_lock()
            return

        shift_id = self.main_app.active_shift["id"]
        store_id = client_config.get("store_id", 1)

        items_payload = [{
            "product_id": i["product_id"],
            "rack_shelf_id": i.get("rack_shelf_id"),
            "qty": i["qty"],
            "sell_price": i.get("base_price", i["sell_price"]),
            "discount_amount": i["discount_amount"],
            "is_reward": bool(i.get("is_reward", False)),
            "reward_promo_id": i.get("reward_promo_id")
        } for i in self.cart]

        # APP-005: Client-side UUID Idempotency Key (reused across retries until cart changes or payment completes)
        if not getattr(self, "_active_checkout_key", None):
            self._active_checkout_key = str(uuid.uuid4())
        idempotency_key = self._active_checkout_key

        ref_code = ""
        if hasattr(self, "ent_ref_code") and self.ent_ref_code:
            try:
                ref_code = self.ent_ref_code.get().strip()
            except Exception:
                ref_code = ""

        qty_by_pid = {}
        for i in self.cart:
            if not i.get("is_reward"):
                pid = i["product_id"]
                qty_by_pid[pid] = qty_by_pid.get(pid, 0.0) + float(i["qty"])
        confirm_high_qty = any(q > POS_QTY_CONFIRM_THRESHOLD for q in qty_by_pid.values())

        def _fetch():
            return api_client.checkout(
                shift_id=shift_id,
                store_id=store_id,
                customer_id=cust_id,
                customer_name=cust_name,
                payment_method=payment_method,
                pay_amount=pay_amount,
                items=items_payload,
                idempotency_key=idempotency_key,
                reference_no=ref_code or None,
                split_payments=split_payments,
                confirm_high_qty=confirm_high_qty
            )

        def _on_done(res):
            if not is_widget_alive(self):
                return
            try:
                # Transaksi Berhasil
                if hasattr(self, "_stop_qris_polling"):
                    self._stop_qris_polling()
                self._invalidate_checkout_key()
                if getattr(self, "_preview_sync_timer", None):
                    try:
                        self.after_cancel(self._preview_sync_timer)
                    except Exception:
                        pass
                    self._preview_sync_timer = None
                self.server_pricing = None
                self.server_pricing_valid = False
                self.stock_warnings.clear()
                self.cart.clear()
                self.render_cart()
                self.ent_cash_paid.delete(0, "end")
                if hasattr(self, "ent_ref_code") and self.ent_ref_code:
                    try:
                        self.ent_ref_code.delete(0, "end")
                    except Exception:
                        pass
                if hasattr(self, "split_entries"):
                    for ent_sp in self.split_entries.values():
                        try:
                            ent_sp.delete(0, "end")
                        except Exception:
                            pass
                if hasattr(self, "ent_split_ref") and self.ent_split_ref:
                    try:
                        self.ent_split_ref.delete(0, "end")
                    except Exception:
                        pass
                self.lbl_change.configure(text="Rp 0", fg=TEXT_ON_DARK, bg=POSNET_GREEN)
                self.load_catalog(update_status=False)
                if hasattr(self, "ent_customer"):
                    self.ent_customer.delete(0, "end")
                    self.ent_customer.insert(0, "Umum")
                self.selected_customer = None
                if hasattr(self, "lbl_cust_badge"):
                    self.lbl_cust_badge.configure(text="Pelanggan Umum", fg=TEXT_MUTED)
                self.load_active_promotions()
                self.main_app.refresh_active_shift()

                receipt_data = res.get("receipt", {})
                if receipt_data.get("customer_id") and receipt_data.get("points_balance") is not None:
                    for c_item in self.customers:
                        if c_item.get("id") == receipt_data.get("customer_id"):
                            c_item["points_balance"] = int(receipt_data.get("points_balance") or 0)
                            break
                receipt_txt = format_receipt_text(receipt_data)
                self.last_receipt_text = receipt_txt
                trx_no = receipt_data.get("sale_number") or receipt_data.get("transaction_no") or res.get("transaction_no") or "-"
                self.last_transaction_no = trx_no if trx_no != "-" else None

                # IO-001: Cetak ke Printer Thermal hanya bila auto_print_receipt aktif & laporkan jika gagal
                print_trx_no = self.last_transaction_no
                if client_config.get("auto_print_receipt", True):
                    def _async_print():
                        from desktop.thermal_printer import print_receipt_silent
                        has_cash_leg = (payment_method == "CASH") or any(
                            sp.get("payment_method") == "CASH" and float(sp.get("amount", 0)) > 0
                            for sp in (split_payments or [])
                        )
                        tmpl = client_config.get("active_receipt_template") or {}
                        return print_receipt_silent(
                            receipt_txt,
                            printer_name=client_config.get("printer_name"),
                            open_drawer=has_cash_leg,
                            auto_cut=tmpl.get("auto_cut", True),
                            print_barcode=tmpl.get("show_barcode", True),
                            transaction_no=print_trx_no,
                        )

                    def _on_print_done(print_res):
                        if not is_widget_alive(self.lbl_catalog_status):
                            return
                        ok_p, msg_p = print_res if isinstance(print_res, tuple) and len(print_res) == 2 else (True, "")
                        if not ok_p:
                            self.lbl_catalog_status.configure(
                                text=f"Transaksi {trx_no} SELESAI • Peringatan cetak struk: {msg_p}"
                            )

                    with non_blocking_busy():
                        run_in_background(
                            _async_print,
                            on_done=_on_print_done,
                            on_error=lambda err: _on_print_done((False, str(err))),
                            root=self,
                        )
                    self.lbl_catalog_status.configure(
                        text=f"Transaksi {trx_no} SELESAI • Struk telah dikirim ke Printer Thermal"
                    )
                else:
                    self.lbl_catalog_status.configure(
                        text=f"Transaksi {trx_no} SELESAI • Cetak otomatis nonaktif (F10 untuk cetak ulang)"
                    )

                # Kirim Notifikasi Telegram Otomatis ke Owner / Kasir
                try:
                    from desktop.telegram_notifier import send_sale_notification
                    send_sale_notification(
                        store_name=receipt_data.get("store_name", "TOKOKU"),
                        trx_no=receipt_data.get("transaction_no") or receipt_data.get("sale_number", "-"),
                        cashier_name=receipt_data.get("cashier_name", "Kasir"),
                        total_amount=float(receipt_data.get("grand_total") or receipt_data.get("final_amount", 0)),
                        payment_method=payment_method
                    )
                except Exception as tg_err:
                    logger.warning(f"Telegram sale notify error: {tg_err}")

                # Khusus Transaksi Tunai: Buka Modal Kembalian Font Besar & Tebal Hitam
                change_amt = float(receipt_data.get("change_amount", 0.0))
                grand_total = float(receipt_data.get("grand_total") or receipt_data.get("final_amount", 0.0))
                paid_val = float(receipt_data.get("pay_amount", pay_amount))

                # Notifikasi Layar Pelanggan (CFD Dual-Monitor)
                if getattr(self, "customer_display", None) and is_widget_alive(self.customer_display):
                    self.customer_display.show_success(
                        grand_total=grand_total,
                        cash_paid=paid_val,
                        change_amount=change_amt,
                        payment_method=payment_method
                    )

                if payment_method == "CASH" or (payment_method == "SPLIT" and change_amt > 0):
                    ChangeReturnModal(
                        self,
                        change_amount=change_amt,
                        grand_total=grand_total,
                        cash_paid=paid_val,
                        on_close=self.focus_scanner
                    )
                else:
                    self.focus_scanner()
            finally:
                self._reset_checkout_lock()

        def _on_error(err):
            if not is_widget_alive(self):
                return
            messagebox.showerror("Transaksi Gagal", str(err), parent=self)
            self._reset_checkout_lock()
            self._schedule_server_preview_sync()

        with non_blocking_busy():
            run_in_background(_fetch, on_done=_on_done, on_error=_on_error, root=self)
