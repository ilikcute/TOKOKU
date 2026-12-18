from desktop.styles import format_rupiah
from desktop.api_client import api_client
from desktop.views.accounting_shared_view import AccountingLedgerDetailModal, AccountingLedgerView

_AP_MODAL_CFG = {
    "modal_title_prefix": "Rincian Utang:",
    "header_title": "RINCIAN UTANG USAHA & HISTORI PEMBAYARAN",
    "number_key": "payable_no",
    "party_key": "supplier_name",
    "date_key": "invoice_date",
    "party_label": "Supplier:",
    "status_label": "Status Utang:",
    "date_label": "Tgl Faktur / BPB:",
    "total_label": "Total Utang:",
    "paid_label": "Sudah Dibayar:",
    "hist_label": "Histori Pembayaran Cicilan & Kas Keluar:",
    "pay_btn_text": "Bayar Cicilan / Pelunasan",
    "mode": "AP",
    "hist_empty_values": ("-", "(Belum ada riwayat pembayaran)", "-", "-", "-", "-", "-", "-", "-", "-"),
    "hist_columns": [
        ("no", "No.", 35, "center"),
        ("inst_no", "No. Bukti Kas", 140, "w"),
        ("date", "Tanggal Bayar", 120, "center"),
        ("amount", "Nominal Dibayar", 120, "e"),
        ("discount", "Potongan", 90, "e"),
        ("penalty", "Denda", 80, "e"),
        ("method", "Metode", 80, "center"),
        ("bank", "Bank", 90, "w"),
        ("ref_no", "No. Referensi", 110, "w"),
        ("notes", "Keterangan", 160, "w"),
    ],
    "hist_fields": [
        ("no", lambda it, idx: idx + 1),
        ("inst_no", lambda it, idx: it.get("installment_no", "-")),
        ("date", lambda it, idx: str(it.get("payment_date", "-"))[:16]),
        ("amount", lambda it, idx: format_rupiah(it.get("amount") or 0)),
        ("discount", lambda it, idx: format_rupiah(it.get("discount_amount") or 0)),
        ("penalty", lambda it, idx: format_rupiah(it.get("penalty_amount") or 0)),
        ("method", lambda it, idx: it.get("payment_method") or "CASH"),
        ("bank", lambda it, idx: it.get("bank_name") or "-"),
        ("ref_no", lambda it, idx: it.get("reference_no") or "-"),
        ("notes", lambda it, idx: it.get("notes") or "-"),
    ],
}


class APDetailModal(AccountingLedgerDetailModal):
    """Modal Rincian Utang Supplier & Histori Pembayaran Cicilan."""
    CONFIG = _AP_MODAL_CFG


_AP_VIEW_CFG = {
    "mode": "AP",
    "list_attr": "payables_list",
    "cb_party_attr": "cb_supp",
    "party_filter_label": "Supplier:",
    "party_all_opt": "Semua Supplier",
    "created_by_default": "Admin",
    "record_label": "utang",
    "number_key": "payable_no",
    "party_key": "supplier_name",
    "date_key": "invoice_date",
    "title": "BUKU UTANG USAHA (ACCOUNTS PAYABLE)",
    "subtitle": "Kewajiban Dagang Toko ke Supplier & Monitoring Jatuh Tempo",
    "kpi_overdue_title": "UTANG JATUH TEMPO",
    "kpi_unpaid_title": "SISA UTANG BELUM LUNAS",
    "kpi_count_title": "TAGIHAN AKTIF",
    "kpi_count_zero": "0 Tagihan",
    "kpi_count_fmt": "{n} Tagihan Aktif",
    "summary_key": "accounts_payable",
    "date_picker_start": "Pilih Tanggal Awal",
    "date_picker_end": "Pilih Tanggal Akhir",
    "fetch_list": lambda **kw: api_client.get_accounts_payable(**kw),
    "fetch_party": lambda: api_client.get_suppliers() or [],
    "tree_columns": [
        ("no", "No.", 35, "center"),
        ("payable_no", "No. Bukti AP", 120, "w"),
        ("inv_date", "Tgl Faktur", 85, "center"),
        ("supplier", "Supplier", 140, "w"),
        ("due_date", "Jatuh Tempo", 85, "center"),
        ("days_left", "Status Tempo", 95, "center"),
        ("total_amt", "Total Utang", 105, "e"),
        ("paid_amt", "Sudah Dibayar", 105, "e"),
        ("rem_amt", "Sisa Tagihan", 110, "e"),
        ("status", "Status", 85, "center"),
        ("created_by", "Petugas", 80, "center"),
    ],
    "btn_pay_text": "Bayar Cicilan / Pelunasan",
    "btn_detail_text": "Rincian & Histori Pembayaran",
    "load_error_msg": "Gagal memuat data Utang Supplier",
    "select_msg": "Silakan pilih baris utang supplier yang ingin diproses!",
    "paid_msg": "Utang '{no}' sudah lunas penuh!",
    "export_warn_msg": "Tidak ada data utang untuk diekspor!",
    "export_filename": "Laporan_Utang_Supplier",
    "export_sheet": "Utang Supplier",
    "export_headers": ["No", "No. Bukti AP", "Tgl Faktur", "Supplier", "Jatuh Tempo", "Total Utang (Rp)", "Sudah Dibayar (Rp)", "Potongan Retur (Rp)", "Diskon (Rp)", "Sisa Utang (Rp)", "Status", "Catatan"],
    "excel_row": lambda rec, idx: [
        idx + 1,
        rec.get("payable_no", "-"),
        str(rec.get("invoice_date", "-")),
        rec.get("supplier_name", "-"),
        str(rec.get("due_date", "-")),
        float(rec.get("total_amount") or 0),
        float(rec.get("paid_amount") or 0),
        float(rec.get("return_deduction_amount") or 0),
        float(rec.get("discount_amount") or 0),
        float(rec.get("remaining_amount") or 0),
        rec.get("status") or "-",
        rec.get("notes") or "-",
    ],
    "detail_modal": APDetailModal,
}


class AccountingAPView(AccountingLedgerView):
    """Tampilan Utama Buku Utang Usaha (Accounts Payable)."""
    CONFIG = _AP_VIEW_CFG


__all__ = ["AccountingAPView", "APDetailModal"]