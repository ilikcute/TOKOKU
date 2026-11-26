"""
=============================================================================
CENTRALIZED PERMISSION & MODULE REGISTRY (SOLUSI A: AUTO-DISCOVERY)
=============================================================================
Seluruh modul, form, dan hak akses aplikasi TOKOKU didefinisikan secara
terpusat dan dinamis di sini. Setiap ada fitur/form baru yang ditambahkan,
cukup daftarkan di list ini, dan:
1. Endpoint API /api/auth/permissions/list otomatis menyediakannya.
2. Form Hak Akses (RBAC) di Desktop otomatis merender checklist & grup barunya.
3. Role Super Admin otomatis mendapatkan hak akses penuh.
"""

APP_MODULE_PERMISSIONS = [
    # -------------------------------------------------------------------------
    # 1. PENJUALAN (POS)
    # -------------------------------------------------------------------------
    {
        "key": "pos",
        "label": "Layar Transaksi Kasir POS [F1]",
        "group": "Penjualan (POS)",
        "default_roles": ["Admin", "Supervisor", "Cashier"]
    },
    {
        "key": "pos_return",
        "label": "Retur Penjualan Kasir",
        "group": "Penjualan (POS)",
        "default_roles": ["Admin", "Supervisor"]
    },
    {
        "key": "pos_history",
        "label": "Riwayat Penjualan & Cetak Ulang Struk",
        "group": "Penjualan (POS)",
        "default_roles": ["Admin", "Supervisor", "Cashier"]
    },
    {
        "key": "pos_void",
        "label": "Otorisasi Void / Batal Transaksi Kasir",
        "group": "Penjualan (POS)",
        "default_roles": ["Admin", "Supervisor"]
    },

    # -------------------------------------------------------------------------
    # 2. SESI SHIFT KASIR
    # -------------------------------------------------------------------------
    {
        "key": "shift_open",
        "label": "Buka Sesi Shift Kasir (Open Shift)",
        "group": "Sesi Shift Kasir",
        "default_roles": ["Admin", "Supervisor", "Cashier"]
    },
    {
        "key": "shift_cash_move",
        "label": "Arus Kas Kasir (Cash Drop / Paid Out)",
        "group": "Sesi Shift Kasir",
        "default_roles": ["Admin", "Supervisor", "Cashier"]
    },
    {
        "key": "shift_close",
        "label": "Tutup Sesi Shift & X-Report",
        "group": "Sesi Shift Kasir",
        "default_roles": ["Admin", "Supervisor", "Cashier"]
    },
    {
        "key": "attendance_manage",
        "label": "Absensi, Jadwal Shift, ID Card & Koreksi Manual",
        "group": "SDM & Kehadiran Karyawan",
        "default_roles": ["Admin", "Supervisor", "Cashier", "Warehouse"]
    },
    {
        "key": "hr_leave_request",
        "label": "Pengajuan Cuti, Izin, Sakit & Lembur Karyawan",
        "group": "SDM & Kehadiran Karyawan",
        "default_roles": ["Admin", "Supervisor", "Cashier", "Warehouse"]
    },
    {
        "key": "hr_leave_approve",
        "label": "Persetujuan Cuti/Izin/Lembur & Kuota Cuti",
        "group": "SDM & Kehadiran Karyawan",
        "default_roles": ["Admin", "Supervisor"]
    },

    # -------------------------------------------------------------------------
    # 3. MASTER DATA
    # -------------------------------------------------------------------------
    {
        "key": "master_products",
        "label": "Master Data Produk & Satuan",
        "group": "Master Data",
        "default_roles": ["Admin", "Supervisor", "Warehouse"]
    },
    {
        "key": "master_products_price",
        "label": "Ubah Harga Jual & HPP Master Produk",
        "group": "Master Data",
        "default_roles": ["Admin", "Supervisor"]
    },
    {
        "key": "master_customers",
        "label": "Master Data Pelanggan & Member",
        "group": "Master Data",
        "default_roles": ["Admin", "Supervisor", "Cashier"]
    },
    {
        "key": "customer_points_adjust",
        "label": "Penyesuaian Poin Loyalty Pelanggan",
        "group": "Master Data",
        "default_roles": ["Admin", "Supervisor"]
    },
    {
        "key": "customer_pricing_manage",
        "label": "Kelola Tier & Diskon Khusus Pelanggan",
        "group": "Master Data",
        "default_roles": ["Admin", "Supervisor"]
    },
    {
        "key": "master_suppliers",
        "label": "Master Data Supplier & Pemasok",
        "group": "Master Data",
        "default_roles": ["Admin", "Supervisor", "Warehouse"]
    },
    {
        "key": "master_units",
        "label": "Master Data Satuan Barang",
        "group": "Master Data",
        "default_roles": ["Admin", "Supervisor"]
    },
    {
        "key": "master_categories",
        "label": "Master Data Kategori",
        "group": "Master Data",
        "default_roles": ["Admin", "Supervisor"]
    },
    {
        "key": "master_racks",
        "label": "Master Data Rak Display & Gudang",
        "group": "Master Data",
        "default_roles": ["Admin", "Supervisor", "Warehouse"]
    },
    {
        "key": "master_promos",
        "label": "Master Promosi & Diskon",
        "group": "Master Data",
        "default_roles": ["Admin", "Supervisor"]
    },
    {
        "key": "pricetag_manage",
        "label": "Antrean & Cetak Label Rak (Price Tag)",
        "group": "Master Data",
        "default_roles": ["Admin", "Supervisor", "Warehouse"]
    },
    {
        "key": "barcode_print",
        "label": "Cetak Barcode Label Produk & Handbook Kasir",
        "group": "Master Data",
        "default_roles": ["Admin", "Supervisor", "Warehouse"]
    },

    # -------------------------------------------------------------------------
    # 4. PEMBELIAN & PENGADAAN (SUPPLY CHAIN)
    # -------------------------------------------------------------------------
    {
        "key": "purchase_request",
        "label": "Pengajuan Permintaan Pembelian (PR)",
        "group": "Pembelian & Pengadaan",
        "default_roles": ["Admin", "Supervisor", "Warehouse"]
    },
    {
        "key": "purchase_request_approval",
        "label": "Persetujuan / Approval Pengajuan Pembelian (PR)",
        "group": "Pembelian & Pengadaan",
        "default_roles": ["Admin", "Supervisor"]
    },
    {
        "key": "purchase_order",
        "label": "Purchase Order (PO Supplier Resmi)",
        "group": "Pembelian & Pengadaan",
        "default_roles": ["Admin", "Supervisor"]
    },
    {
        "key": "purchase_receipt",
        "label": "Penerimaan Barang Supplier (BPB / LPB)",
        "group": "Pembelian & Pengadaan",
        "default_roles": ["Admin", "Supervisor", "Warehouse"]
    },
    {
        "key": "purchase_return",
        "label": "Retur Pembelian ke Supplier",
        "group": "Pembelian & Pengadaan",
        "default_roles": ["Admin", "Supervisor", "Warehouse"]
    },
    {
        "key": "supplier_bank_manage",
        "label": "Kelola Rekening Bank & NPWP Supplier",
        "group": "Pembelian & Pengadaan",
        "default_roles": ["Admin", "Supervisor"]
    },

    # -------------------------------------------------------------------------
    # 5. INVENTORI & GUDANG
    # -------------------------------------------------------------------------
    {
        "key": "inventory_opname",
        "label": "Koreksi Stok (Stock Opname Fisik)",
        "group": "Inventori & Gudang",
        "default_roles": ["Admin", "Supervisor", "Warehouse"]
    },
    {
        "key": "inventory_opname_start",
        "label": "Mulai Sesi Baru Stock Opname (KKSO)",
        "group": "Inventori & Gudang",
        "default_roles": ["Admin", "Supervisor"]
    },
    {
        "key": "inventory_opname_count",
        "label": "Input & Revisi Hitungan Fisik KKSO",
        "group": "Inventori & Gudang",
        "default_roles": ["Admin", "Supervisor", "Warehouse"]
    },
    {
        "key": "inventory_opname_finalize",
        "label": "Finalisasi & Penyesuaian Saldo Stok KKSO",
        "group": "Inventori & Gudang",
        "default_roles": ["Admin", "Supervisor"]
    },
    {
        "key": "inventory_opname_cancel",
        "label": "Pembatalan Sesi Stock Opname KKSO",
        "group": "Inventori & Gudang",
        "default_roles": ["Admin", "Supervisor"]
    },
    {
        "key": "inventory_recalculation",
        "label": "Rekalkulasi & Sinkronisasi Saldo Persediaan",
        "group": "Inventori & Gudang",
        "default_roles": ["Admin"]
    },

    # -------------------------------------------------------------------------
    # 6. AKUNTANSI & KEUANGAN
    # -------------------------------------------------------------------------
    {
        "key": "accounting_ap",
        "label": "Buku Utang Usaha (Accounts Payable / AP)",
        "group": "Akuntansi & Keuangan",
        "default_roles": ["Admin", "Supervisor"]
    },
    {
        "key": "accounting_ar",
        "label": "Buku Piutang Dagang (Accounts Receivable / AR)",
        "group": "Akuntansi & Keuangan",
        "default_roles": ["Admin", "Supervisor"]
    },
    {
        "key": "report_tax_recap",
        "label": "Rekapitulasi PPN & e-Faktur Pajak (SPT Masa)",
        "group": "Akuntansi & Keuangan",
        "default_roles": ["Admin", "Supervisor"]
    },
    {
        "key": "accounting_coa",
        "label": "Bagan Akun Standar (Chart of Accounts)",
        "group": "Akuntansi & Keuangan",
        "default_roles": ["Admin", "Supervisor"]
    },
    {
        "key": "accounting_journal",
        "label": "Buku Besar & Jurnal Umum (General Ledger)",
        "group": "Akuntansi & Keuangan",
        "default_roles": ["Admin", "Supervisor"]
    },
    {
        "key": "accounting_fixed_asset",
        "label": "Manajemen Aktiva Tetap, Penyusutan & Pelepasan Aset",
        "group": "Akuntansi & Keuangan",
        "default_roles": ["Admin", "Supervisor"]
    },
    {
        "key": "accounting_opening_balance",
        "label": "Input Saldo Awal & Modal Usaha",
        "group": "Akuntansi & Keuangan",
        "default_roles": ["Admin"]
    },
    {
        "key": "report_financial",
        "label": "Laporan Keuangan (Neraca, LR, Ekuitas, Arus Kas, Catatan)",
        "group": "Akuntansi & Keuangan",
        "default_roles": ["Admin", "Supervisor"]
    },

    # -------------------------------------------------------------------------
    # 7. LAPORAN-LAPORAN (REPORTING)
    # -------------------------------------------------------------------------
    {
        "key": "dashboard_analytics",
        "label": "Dashboard Ringkasan Omset & Analisis",
        "group": "Laporan-Laporan",
        "default_roles": ["Admin", "Supervisor", "Cashier"]
    },
    {
        "key": "report_sales",
        "label": "Laporan Transaksi Penjualan Kasir",
        "group": "Laporan-Laporan",
        "default_roles": ["Admin", "Supervisor"]
    },
    {
        "key": "report_sales_return",
        "label": "Laporan Retur Penjualan Konsumen",
        "group": "Laporan-Laporan",
        "default_roles": ["Admin", "Supervisor"]
    },
    {
        "key": "report_purchase_bpb",
        "label": "Laporan Pembelian & Penerimaan Barang (BPB / LPB)",
        "group": "Laporan-Laporan",
        "default_roles": ["Admin", "Supervisor"]
    },
    {
        "key": "report_purchase_return",
        "label": "Laporan Retur Pembelian ke Supplier",
        "group": "Laporan-Laporan",
        "default_roles": ["Admin", "Supervisor"]
    },
    {
        "key": "report_stock_card",
        "label": "Laporan Kartu Riwayat Stok Persediaan",
        "group": "Laporan-Laporan",
        "default_roles": ["Admin", "Supervisor", "Warehouse"]
    },
    {
        "key": "report_movement_summary",
        "label": "Laporan Rekapitulasi Mutasi Stok",
        "group": "Laporan-Laporan",
        "default_roles": ["Admin", "Supervisor", "Warehouse"]
    },
    {
        "key": "inventory_kkso_report",
        "label": "Laporan Hasil Kertas Kerja Stock Opname (KKSO)",
        "group": "Laporan-Laporan",
        "default_roles": ["Admin", "Supervisor"]
    },

    # -------------------------------------------------------------------------
    # 8. TUTUP PERIODE & AUDIT
    # -------------------------------------------------------------------------
    {
        "key": "eod_z_report",
        "label": "Tutup Hari / End of Day (Z-Report)",
        "group": "Tutup Periode & Audit",
        "default_roles": ["Admin", "Supervisor"]
    },
    {
        "key": "eom_closing",
        "label": "Tutup Bulan / Month End (EOM Report)",
        "group": "Tutup Periode & Audit",
        "default_roles": ["Admin", "Supervisor"]
    },
    {
        "key": "period_archive",
        "label": "Arsip & Riwayat Laporan Penutupan Periode",
        "group": "Tutup Periode & Audit",
        "default_roles": ["Admin", "Supervisor"]
    },

    # -------------------------------------------------------------------------
    # 9. PENGATURAN SISTEM
    # -------------------------------------------------------------------------
    {
        "key": "settings_profile",
        "label": "Pengaturan Profil & Identitas Toko",
        "group": "Pengaturan Sistem",
        "default_roles": ["Admin"]
    },
    {
        "key": "settings_station",
        "label": "Konfigurasi Station & Terminal Kasir POS",
        "group": "Pengaturan Sistem",
        "default_roles": ["Admin", "Supervisor"]
    },
    {
        "key": "settings_receipt",
        "label": "Pengaturan Format Tampilan Nota Struk",
        "group": "Pengaturan Sistem",
        "default_roles": ["Admin"]
    },
    {
        "key": "settings_db",
        "label": "Pengaturan Koneksi Database MySQL & Offline Sync",
        "group": "Pengaturan Sistem",
        "default_roles": ["Admin"]
    },
    {
        "key": "settings_rbac",
        "label": "Manajemen Pengguna & Hak Akses (RBAC)",
        "group": "Pengaturan Sistem",
        "default_roles": ["Admin"]
    },
    {
        "key": "settings_telegram",
        "label": "Konfigurasi Notifikasi API Telegram",
        "group": "Pengaturan Sistem",
        "default_roles": ["Admin"]
    },
    {
        "key": "settings_database_reset",
        "label": "Reset Database Toko (Khusus Super Admin)",
        "group": "Pengaturan Sistem",
        "default_roles": ["Admin"]
    },
]

def get_all_registered_permissions():
    """Mengembalikan seluruh daftar master permissions."""
    return APP_MODULE_PERMISSIONS

def get_default_role_permissions(role_name: str) -> list:
    """
    Mengembalikan daftar key permissions default berdasarkan nama role.
    Role 'Admin' selalu otomatis mendapatkan seluruh modul (100%).
    """
    if role_name.lower() == "admin":
        return [p["key"] for p in APP_MODULE_PERMISSIONS]

    matched_keys = []
    for p in APP_MODULE_PERMISSIONS:
        if role_name in p.get("default_roles", []):
            matched_keys.append(p["key"])
    return matched_keys


DEFAULT_ROLE_PERMISSIONS = {
    "Admin": [p["key"] for p in APP_MODULE_PERMISSIONS],
    "Supervisor": [p["key"] for p in APP_MODULE_PERMISSIONS if "Supervisor" in p.get("default_roles", [])],
    "Cashier": [p["key"] for p in APP_MODULE_PERMISSIONS if "Cashier" in p.get("default_roles", [])],
    "Warehouse": [p["key"] for p in APP_MODULE_PERMISSIONS if "Warehouse" in p.get("default_roles", [])],
}

