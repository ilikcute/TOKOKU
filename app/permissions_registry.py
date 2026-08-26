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
        "key": "master_customers",
        "label": "Master Data Pelanggan & Member",
        "group": "Master Data",
        "default_roles": ["Admin", "Supervisor", "Cashier"]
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
        "key": "purchase_order",
        "label": "Purchase Order (PO Supplier Resmi)",
        "group": "Pembelian & Pengadaan",
        "default_roles": ["Admin", "Supervisor"]
    },
    {
        "key": "purchase_receipt",
        "label": "Penerimaan Barang Supplier (Purchase)",
        "group": "Pembelian & Pengadaan",
        "default_roles": ["Admin", "Supervisor", "Warehouse"]
    },
    {
        "key": "purchase_return",
        "label": "Retur Pembelian ke Supplier",
        "group": "Pembelian & Pengadaan",
        "default_roles": ["Admin", "Supervisor", "Warehouse"]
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
        "key": "inventory_kkso_report",
        "label": "Laporan Hasil Stock Opname (KKSO)",
        "group": "Inventori & Gudang",
        "default_roles": ["Admin", "Supervisor"]
    },
    {
        "key": "inventory_stock_card",
        "label": "Kartu Stok Persediaan Barang",
        "group": "Inventori & Gudang",
        "default_roles": ["Admin", "Supervisor", "Warehouse"]
    },
    {
        "key": "inventory_movement_summary",
        "label": "Laporan Rekapitulasi Mutasi Stok",
        "group": "Inventori & Gudang",
        "default_roles": ["Admin", "Supervisor", "Warehouse"]
    },
    {
        "key": "pricetag_manage",
        "label": "Antrean & Cetak Label Harga (Price Tag)",
        "group": "Inventori & Gudang",
        "default_roles": ["Admin", "Supervisor", "Warehouse"]
    },
    {
        "key": "inventory_recalculation",
        "label": "Rekalkulasi & Sinkronisasi Saldo Persediaan",
        "group": "Inventori & Gudang",
        "default_roles": ["Admin"]
    },

    # -------------------------------------------------------------------------
    # 6. LAPORAN & TUTUP PERIODE
    # -------------------------------------------------------------------------
    {
        "key": "dashboard_analytics",
        "label": "Dashboard Ringkasan Omset & Analisis",
        "group": "Laporan & Tutup Periode",
        "default_roles": ["Admin", "Supervisor"]
    },
    {
        "key": "report_sales",
        "label": "Laporan Omset & Penjualan Harian",
        "group": "Laporan & Tutup Periode",
        "default_roles": ["Admin", "Supervisor"]
    },
    {
        "key": "report_inventory",
        "label": "Laporan Saldo & Mutasi Stok Barang",
        "group": "Laporan & Tutup Periode",
        "default_roles": ["Admin", "Supervisor", "Warehouse"]
    },
    {
        "key": "eod_z_report",
        "label": "Tutup Hari / End of Day (Z-Report)",
        "group": "Laporan & Tutup Periode",
        "default_roles": ["Admin", "Supervisor"]
    },
    {
        "key": "eom_closing",
        "label": "Tutup Bulan / Month End (EOM Report)",
        "group": "Laporan & Tutup Periode",
        "default_roles": ["Admin", "Supervisor"]
    },
    {
        "key": "period_archive",
        "label": "Arsip Laporan & Riwayat Tutup Periode",
        "group": "Laporan & Tutup Periode",
        "default_roles": ["Admin", "Supervisor"]
    },

    # -------------------------------------------------------------------------
    # 7. PENGATURAN SISTEM
    # -------------------------------------------------------------------------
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
        "key": "settings_profile",
        "label": "Pengaturan Profil Toko & Station POS",
        "group": "Pengaturan Sistem",
        "default_roles": ["Admin"]
    },
    {
        "key": "settings_receipt",
        "label": "Pengaturan Format Tampilan Nota Struk",
        "group": "Pengaturan Sistem",
        "default_roles": ["Admin"]
    },
    {
        "key": "settings_telegram",
        "label": "Konfigurasi Notifikasi API Telegram",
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
