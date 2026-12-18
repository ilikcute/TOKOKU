from desktop.styles import format_rupiah
from desktop.api_client import api_client
from desktop.views.accounting_shared_view import AccountingLedgerDetailModal, AccountingLedgerView

_AR_MODAL_CFG = {
    "modal_title_prefix": "Rincian Piutang:",
    "header_title": "RINCIAN PIUTANG PELANGGAN & HISTORI SETORAN",
    "number_key": "receivable_no",
    "party_key": "customer_name",
    "date_key": "transaction_date",
    "party_label": "Pelanggan:",
    "status_label": "Status Piutang:",
    "date_label": "Tgl Transaksi Kasir:",
    "total_label": "Total Piutang:",
    "paid_label": "Sudah Disetor:",
    "hist_label": "Histori Setoran Pembayaran Piutang & Kas Masuk:",
    "pay_btn_text": "Terima Setoran Cicilan",
    "mode": "AR",
    "hist_empty_values": ("-", "(Belum ada riwayat setoran)", "-", "-", "-", "-", "-", "-", "-", "-"),
    "hist_columns": [
        ("no", "No.", 35, "center"),
        ("inst_no", "No. Bukti Kas", 140, "w"),
        ("date", "Tanggal Setor", 120, "center"),
        ("amount", "Nominal Setoran", 120, "e"),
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


class ARDetailModal(AccountingLedgerDetailModal):
    """Modal Rincian Piutang Pelanggan & Histori Setoran Cicilan."""
    CONFIG = _AR_MODAL_CFG


_AR_VIEW_CFG = {
    "mode": "AR",
    "list_attr": "receivables_list",
    "cb_party_attr": "cb_cust",
    "party_filter_label": "Pelanggan:",
    "party_all_opt": "Semua Pelanggan",
    "created_by_default": "Kasir",
    "record_label": "piutang",
    "number_key": "receivable_no",
    "party_key": "customer_name",
    "date_key": "transaction_date",
    "title": "BUKU PIUTANG DAGANG (ACCOUNTS RECEIVABLE)",
    "subtitle": "Tagihan Kredit Pelanggan, Cicilan Kasir & Monitoring Jatuh Tempo",
    "kpi_overdue_title": "PIUTANG JATUH TEMPO",
    "kpi_unpaid_title": "SISA PIUTANG AKTIF",
    "kpi_count_title": "TAGIHAN AKTIF",
    "kpi_count_zero": "0 Tagihan",
    "kpi_count_fmt": "{n} Tagihan Aktif",
    "summary_key": "accounts_receivable",
    "date_picker_start": "Pilih Tanggal Awal",
    "date_picker_end": "Pilih Tanggal Akhir",
    "fetch_list": lambda **kw: api_client.get_accounts_receivable(**kw),
    "fetch_party": lambda: api_client.get_customers(is_active=True, limit=500) or [],
    "tree_columns": [
        ("no", "No.", 35, "center"),
        ("receivable_no", "No. Piutang (AR)", 120, "w"),
        ("trx_date", "Tgl Transaksi", 85, "center"),
        ("customer", "Pelanggan", 140, "w"),
        ("due_date", "Jatuh Tempo", 85, "center"),
        ("days_left", "Status Tempo", 95, "center"),
        ("total_amt", "Total Piutang", 105, "e"),
        ("paid_amt", "Sudah Disetor", 105, "e"),
        ("rem_amt", "Sisa Tagihan", 110, "e"),
        ("status", "Status", 85, "center"),
        ("created_by", "Kasir", 80, "center"),
    ],
    "btn_pay_text": "Terima Setoran Cicilan",
    "btn_detail_text": "Rincian & Histori Setoran",
    "load_error_msg": "Gagal memuat data Piutang Pelanggan",
    "select_msg": "Silakan pilih baris piutang pelanggan yang ingin diproses!",
    "paid_msg": "Piutang '{no}' sudah lunas penuh!",
    "export_warn_msg": "Tidak ada data piutang untuk diekspor!",
    "export_filename": "Laporan_Piutang_Pelanggan",
    "export_sheet": "Piutang Pelanggan",
    "export_headers": [
        "No", "No. Piutang (AR)", "Tgl Transaksi", "Pelanggan", "Jatuh Tempo",
        "Total Piutang (Rp)", "Potongan / Diskon (Rp)", "Denda (Rp)", "Retur (Rp)",
        "Sudah Disetor (Rp)", "Sisa Tagihan (Rp)", "Status", "Catatan"
    ],
    "excel_row": lambda rec, idx: [
        idx + 1,
        rec.get("receivable_no", "-"),
        str(rec.get("transaction_date", "-")),
        rec.get("customer_name", "-"),
        str(rec.get("due_date", "-")),
        float(rec.get("total_amount") or 0),
        float(rec.get("discount_amount") or 0),
        float(rec.get("penalty_amount") or 0),
        float(rec.get("return_deduction_amount") or 0),
        float(rec.get("paid_amount") or 0),
        float(rec.get("remaining_amount") or 0),
        rec.get("status") or "-",
        rec.get("notes") or "-",
    ],
    "detail_modal": ARDetailModal,
}


class AccountingARView(AccountingLedgerView):
    """Tampilan Utama Buku Piutang Dagang (Accounts Receivable)."""
    CONFIG = _AR_VIEW_CFG


__all__ = ["AccountingARView", "ARDetailModal"]