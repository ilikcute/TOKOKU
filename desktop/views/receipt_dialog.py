import tkinter as tk
from tkinter import ttk, messagebox
import re
from PIL import ImageTk

from desktop.styles import (
    BG_MODAL_CARD,
    FONT_MONO,
    TEXT_PRIMARY,
    scale_dpi,
)
from desktop.spacing import SP_0, SP_4, SP_8, SP_12
from desktop.config import client_config
from desktop.views.modal_helper import StandardModal
from desktop.views.button_helper import create_bordered_button, create_btn_primary

class ReceiptDialog(StandardModal):
    def __init__(self, parent, title, text_content, width=None, height=None, transaction_no=None, open_drawer=True, subtitle=None):
        screen_w = parent.winfo_screenwidth() if hasattr(parent, "winfo_screenwidth") else 1280
        screen_h = parent.winfo_screenheight() if hasattr(parent, "winfo_screenheight") else 800

        # Optimal generous size to fit entire receipt without scrolling
        if width is None or width == 540:
            width = min(620, max(560, screen_w - 80))
        if height is None or height == 680:
            height = min(880, max(740, screen_h - 70))

        super().__init__(
            parent,
            title=title,
            subtitle=subtitle,
            width=width,
            height=height,
            icon_symbol="",
            resizable=True,
            scrollable=False
        )

        self._barcode_photo = None
        self._logo_photo = None
        self.text_content = text_content
        self.transaction_no = transaction_no
        self.open_drawer = open_drawer
        self._build_ui(text_content)

    def _build_ui(self, text_content):
        # 1. ACTION BUTTON IN BOTTOM BAR (sekunder di kiri, primary di kanan, ukuran md ~40px)
        self.btn_cancel.destroy()
        self.btn_print = create_btn_primary(
            self.bottom_bar, text="Cetak ke Printer", size="md", command=self._do_print
        )
        self._cancel_wrap, self.btn_cancel = create_bordered_button(
            self.bottom_bar, text="Tutup [Esc]", command=self.close_modal, variant="secondary", size="md"
        )
        self.btn_print.pack(side="right", padx=(SP_8, SP_0))
        self._cancel_wrap.pack(side="right", padx=(SP_0, SP_0))
        self._sync_footer_order()
        self.bind("<Return>", lambda _e: self._do_print())
        self.after_idle(lambda: self.winfo_exists() and self.btn_print.focus_set())

        # Detect transaction number for barcode/QR generation & clean duplicate text
        active_tmpl = client_config.get("active_receipt_template") or {}
        show_barcode = active_tmpl.get("show_barcode", True)
        barcode_type = active_tmpl.get("barcode_type") or "auto"
        display_content = text_content
        from desktop.thermal_printer import _extract_receipt_trx_no
        trx_code = _extract_receipt_trx_no(text_content, self.transaction_no) if show_barcode else None
        if show_barcode and trx_code and len(trx_code) >= 4:
            # Hapus baris *TRX...* dari teks agar tidak dobel karena gambar kode sudah menyertakan teksnya
            pattern = re.compile(rf"\r?\n\s*\*{re.escape(trx_code)}\*\s*$", re.MULTILINE)
            display_content = pattern.sub("", text_content)

        lines = [l for l in display_content.splitlines() if l.strip()]
        max_line_len = max((len(l) for l in lines), default=40)
        target_cols = max(34, min(max_line_len, 56))

        # 2. MAIN CARD CONTAINER (kontainer polos tanpa border ganda di dalam ModalCardFrame)
        paper_card = tk.Frame(
            self.card_container, bg=BG_MODAL_CARD, padx=SP_8, pady=SP_4,
            relief="flat", bd=0, highlightthickness=0
        )
        paper_card.pack(side="top", anchor="center", fill="y", expand=True, pady=SP_8)

        text_widget = tk.Text(
            paper_card, font=FONT_MONO, bg=BG_MODAL_CARD, fg=TEXT_PRIMARY,
            width=target_cols, wrap="none", relief="flat", bd=0, padx=SP_4, pady=SP_4
        )
        scroll_y = ttk.Scrollbar(paper_card, orient="vertical", command=text_widget.yview)
        text_widget.configure(yscrollcommand=scroll_y.set)

        # Mousewheel scroll support
        def _on_mousewheel(event):
            text_widget.yview_scroll(int(-1 * (event.delta / 120)), "units")
        text_widget.bind("<MouseWheel>", _on_mousewheel)

        scroll_y.pack(side="right", fill="y")
        text_widget.pack(side="left", fill="y", expand=True)

        text_widget.tag_configure("center", justify="center")
        text_widget.insert("1.0", display_content)

        # Sisipkan Logo Toko di bagian paling atas struk jika aktif & tersedia (Rata Tengah Simetris)
        show_logo = active_tmpl.get("show_logo", True)
        logo_data = client_config.get("store_logo")
        if show_logo and logo_data:
            try:
                import io, base64
                from PIL import Image
                raw_b64 = str(logo_data)
                if "," in raw_b64:
                    raw_b64 = raw_b64.split(",", 1)[1]
                logo_pil = Image.open(io.BytesIO(base64.b64decode(raw_b64)))
                if logo_pil.mode in ("RGBA", "LA") or (logo_pil.mode == "P" and "transparency" in logo_pil.info):
                    bg_w = Image.new("RGBA", logo_pil.size, (255, 255, 255, 255))
                    bg_w.paste(logo_pil, (0, 0), logo_pil.convert("RGBA"))
                    logo_pil = bg_w.convert("RGB")
                else:
                    logo_pil = logo_pil.convert("RGB")
                logo_pil.thumbnail((160, 48), Image.Resampling.LANCZOS)
                self._logo_photo = ImageTk.PhotoImage(logo_pil)
                text_widget.insert("1.0", "\n")
                text_widget.image_create("1.0", image=self._logo_photo)
                text_widget.insert("1.0", "\n")
                text_widget.tag_add("center", "1.0", "3.0")
            except Exception:
                pass

        if show_barcode and trx_code and len(trx_code) >= 4:
            try:
                from desktop.utils.barcode_generator import generate_receipt_code_image
                barcode_pil, _ = generate_receipt_code_image(
                    trx_code,
                    barcode_type=barcode_type,
                    max_width_px=300,
                    height=42,
                    show_text=True,
                    bg_color=BG_MODAL_CARD,
                )
                self._barcode_photo = ImageTk.PhotoImage(barcode_pil)
                text_widget.insert("end", "\n")
                bc_start = text_widget.index("end-1c")
                text_widget.image_create("end", image=self._barcode_photo)
                text_widget.insert("end", "\n")
                text_widget.tag_add("center", bc_start, "end")
            except Exception:
                pass

        text_widget.configure(state="disabled")

    def _do_print(self):
        if getattr(self, "_is_printing", False):
            return
        self._is_printing = True
        if getattr(self, "btn_print", None) and self.btn_print.winfo_exists():
            self.btn_print.set_loading(True, "Mencetak...")
        from desktop.thermal_printer import print_receipt_silent
        from desktop.api_client import run_in_background
        target_p = client_config.get("printer_name")

        def _task():
            return print_receipt_silent(
                self.text_content,
                printer_name=target_p,
                open_drawer=self.open_drawer,
                auto_cut=True,
                transaction_no=self.transaction_no
            )

        def _reset_btn():
            self._is_printing = False
            if self.winfo_exists() and getattr(self, "btn_print", None) and self.btn_print.winfo_exists():
                self.btn_print.set_loading(False)

        def _on_error(err):
            _reset_btn()
            if self.winfo_exists():
                messagebox.showerror(
                    "Gagal Cetak",
                    f"Gagal mencetak ke printer:\n{err}",
                    parent=self
                )

        def _on_done(res):
            if not self.winfo_exists():
                return
            if not res:
                _on_error("Terjadi kesalahan saat mengirim perintah cetak.")
                return
            success, msg = res
            if success:
                messagebox.showinfo(
                    "Cetak Berhasil",
                    f"Perintah cetak telah berhasil dikirim ke printer!\n\n"
                    f"• Status: {msg}\n"
                    f"• Printer Tujuan: {target_p or 'Default Windows Printer'}",
                    parent=self
                )
                self._is_printing = False
                self.close_modal()
            else:
                _on_error(msg)

        run_in_background(_task, on_done=_on_done, on_error=_on_error, root=self)


def _get_active_template():
    from desktop.receipt_formatter import ReceiptWidth
    active_tmpl = client_config.get("active_receipt_template")
    if not active_tmpl or not isinstance(active_tmpl, dict):
        size = client_config.get("receipt_paper_size", "58mm")
        col_w = ReceiptWidth.CHARS_80 if size == "80mm" else ReceiptWidth.CHARS_58
        active_tmpl = {
            "paper_size": size,
            "col_width": col_w,
            "store_name": client_config.get("store_name", "TOKOKU RETAIL"),
            "header_address": client_config.get("store_address", "Semarang"),
            "header_phone": client_config.get("store_phone", "0822-4331-1441"),
            # ⚡ PPN-001 (FASE 3): NPWP toko dicetak di bawah header sebagai syarat PKP
            "header_npwp": client_config.get("store_npwp", ""),
            "show_trx_no": True,
            "show_datetime": True,
            "show_cashier": True,
            "show_customer": True,
            "show_item_code": False,
            "show_item_discount": True,
            "footer_1": "Terima Kasih Atas Kunjungan Anda",
            "footer_2": "Barang dibeli tdk dpt ditukar/kembali",
            "footer_3": "Kritik & Saran WA: 0822-4331-1441",
            "show_barcode": True,
            "auto_cut": True
        }
    return active_tmpl


from desktop.receipt_formatter import ReceiptFormatter, ReceiptWidth

def format_receipt_text(r):
    tmpl = _get_active_template()
    default_w = ReceiptWidth.CHARS_80 if tmpl.get("paper_size") == "80mm" else ReceiptWidth.CHARS_58
    col_w = tmpl.get("col_width") or default_w
    return ReceiptFormatter.format_sale_receipt(r, width=col_w, template=tmpl)

def format_x_report_text(x):
    tmpl = _get_active_template()
    default_w = ReceiptWidth.CHARS_80 if tmpl.get("paper_size") == "80mm" else ReceiptWidth.CHARS_58
    col_w = tmpl.get("col_width") or default_w
    return ReceiptFormatter.format_x_report(x, width=col_w)

def format_cash_voucher_text(v):
    tmpl = _get_active_template()
    default_w = ReceiptWidth.CHARS_80 if tmpl.get("paper_size") == "80mm" else ReceiptWidth.CHARS_58
    col_w = tmpl.get("col_width") or default_w
    return ReceiptFormatter.format_cash_voucher(v, width=col_w)

def format_z_report_text(z):
    tmpl = _get_active_template()
    default_w = ReceiptWidth.CHARS_80 if tmpl.get("paper_size") == "80mm" else ReceiptWidth.CHARS_58
    col_w = tmpl.get("col_width") or default_w
    return ReceiptFormatter.format_z_report(z, width=col_w)

def format_eom_report_text(eom):
    from desktop.styles import format_rupiah
    tmpl = _get_active_template()
    default_w = ReceiptWidth.CHARS_80 if tmpl.get("paper_size") == "80mm" else ReceiptWidth.CHARS_58
    col_w = tmpl.get("col_width") or default_w
    sep = "=" * col_w
    sep_sub = "-" * col_w
    lines = []
    lines.append(sep)
    lines.append("LAPORAN TUTUP BULAN (EOM)".center(col_w))
    lines.append(f"PERIODE: {eom.get('period', '-')}".center(col_w))
    lines.append(sep)
    lines.append(f"No Closing: {eom.get('closing_no', '-')}")
    lines.append(f"Toko      : {eom.get('store_name', '-')}")
    lines.append(f"Diproses  : {eom.get('closed_by', '-')}")
    from desktop.locale_id import format_timestamp_short_id
    lines.append(f"Waktu     : {format_timestamp_short_id(eom.get('created_at', '-'))}")
    lines.append(sep_sub)
    lines.append(f"Hari Aktif : {eom.get('total_days_operated', 0)} Hari")
    lines.append(f"Total Shift: {eom.get('total_shifts_processed', eom.get('total_shifts', 0))} Shift")
    lines.append(f"Total Trx  : {eom.get('total_transactions', 0)} Transaksi")
    lines.append(sep_sub)
    lines.append("RINGKASAN PENJUALAN:")
    lines.append(f"• Tunai   : {format_rupiah(eom.get('total_cash', 0))}")
    lines.append(f"• QRIS    : {format_rupiah(eom.get('total_qris', 0))}")
    lines.append(f"• Debit   : {format_rupiah(eom.get('total_debit', 0))}")
    lines.append(f"• Kredit  : {format_rupiah(eom.get('total_credit', 0))}")
    if float(eom.get('total_point', 0) or 0) > 0:
        lines.append(f"• Poin    : {format_rupiah(eom.get('total_point', 0))}")
    lines.append(f"• Selisih : {format_rupiah(eom.get('total_discrepancy', 0))}")
    lines.append(sep_sub)
    lines.append(f"GRAND OMSET: {format_rupiah(eom.get('grand_total_sales', 0))}")
    tot_dpp = float(eom.get("total_dpp") or 0.0)
    tot_tax = float(eom.get("total_tax") or 0.0)
    tot_non_tax = float(eom.get("total_non_taxable_sales") or 0.0)
    if tot_tax > 0 or tot_dpp > 0:
        lines.append(sep_sub)
        lines.append("REKAPITULASI PERPAJAKAN (PPN):")
        lines.append(f"• DPP Kena Pajak: {format_rupiah(tot_dpp)}")
        lines.append(f"• PPN Terutang  : {format_rupiah(tot_tax)}")
        if tot_non_tax > 0:
            lines.append(f"• Bebas PPN     : {format_rupiah(tot_non_tax)}")
    lines.append(sep_sub)
    lines.append("VALUASI PERSEDIAAN AKHIR:")
    lines.append(f"• Total SKU: {eom.get('total_inventory_items', 0)} Item")
    lines.append(f"• Nilai Aset: {format_rupiah(eom.get('total_inventory_cost_value', 0))}")
    lines.append(sep)
    lines.append("STATUS: DATA DIKUNCI PERMANEN".center(col_w))
    lines.append(sep)
    return "\n".join(lines)

