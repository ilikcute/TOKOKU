# 🗄️ ERD — Entity Relationship Diagram & Evaluasi Skema TOKOKU

**Entity Relationship Diagram & Design Review Database**

| | |
|---|---|
| **Nama Produk** | TOKOKU — Enterprise Retail POS & Inventory Desktop System |
| **Versi Dokumen** | 2.6 |
| **Tanggal** | 2026-10-16 |
| **Basis Skema** | Skema **runtime aktual** — `app/models.py` (SQLAlchemy 2.x), **43 tabel** |
| **Database** | MySQL 8.0+ / MariaDB 10.4+ (`pos_inventory_db`, InnoDB) — kompatibel SQLite (mirror offline) |
| **Status** | Production Ready (Audited & Updated 16 Oktober 2026) |

---

## 1. Ringkasan & Sumber Data

Dokumen ini memetakan **relasi antar tabel** sistem TOKOKU di aplikasi di `app/models.py`. Skema dibentuk lewat `Base.metadata.create_all()`, dilengkapi migrasi idempoten `ensure_schema_migrations()` (penambahan kolom, enum, PPN ritel 12%, akuntansi double-entry, dan indeks).

Statistik cepat:

| Aspek | Nilai |
|---|---|
| Jumlah tabel | **43** |
| Tabel master/organisasi | 10 |
| Tabel inventori & stok | 9 (termasuk `product_avg_costs`) |
| Tabel promosi | 1 |
| Tabel POS/operasional/penutupan | 6 |
| Tabel procurement & retur | 10 |
| Tabel akuntansi & keuangan | 7 (`accounts`, `journal_entries`, `journal_lines`, `accounts_payable`, `payable_installments`, `accounts_receivable`, `receivable_installments`) |
| Unique constraint komposit | ≥ 8 |
| Kolom `idempotency_key` (anti double-submit) | 4 (transactions, goods_receipts, purchase_returns, sales_returns) |

Terdata 8 Modul dengan detail Modul dan table didalamnya sebagai berikut:

Modul 1: Otentikasi, Hak Akses & Lokasi Store (4 Tabel)  
`roles`, `warehouses_stores`, `users`, `pos_terminals`  
Modul 2: Katalog Produk, Planogram, Mitra & Promosi (8 Tabel)  
`categories`, `units`, `racks_shelves`, `suppliers`, `customers`, `products`, `promotions`, `price_tag_queues`  
Modul 3: Manajemen Inventori & Mutasi Stok (5 Tabel)  
`product_stocks`, `stock_movements`, `daily_stock_balances`, `monthly_stock_balances`, `product_avg_costs`  
Modul 4: Transaksi Kasir (POS), Shift & Tutup Buku (6 Tabel)  
`shift_logs`, `cash_movements`, `transactions`, `transaction_details`, `daily_closings`, `monthly_closings`  
Modul 5: Pengadaan Barang / Procurement (6 Tabel)  
`purchase_requests`, `purchase_request_details`, `purchase_orders`, `purchase_order_details`, `goods_receipts`, `goods_receipt_details`  
Modul 6: Retur Pembelian & Penjualan (4 Tabel)  
`purchase_returns`, `purchase_return_details`, `sales_returns`, `sales_return_details`  
Modul 7: Akuntansi, Buku Besar (General Ledger), AP & AR (7 Tabel)  
`accounts`, `journal_entries`, `journal_lines`, `accounts_payable`, `payable_installments`, `accounts_receivable`, `receivable_installments`  
Modul 8: Stock Opname Fisik & Revisi Persetujuan (3 Tabel)  
`stock_opname_sessions`, `stock_opname_items`, `stock_opname_revisions`


---

## 2. Legenda & Konvensi Notasi

### 2.1 Simbol yang dipakai (Mermaid `erDiagram`)

| Notasi | Makna |
|---|---|
| `||` | Tepat satu (exactly one) |
| `o|` | Nol atau satu (optional side) |
| `}o` | Nol atau banyak (zero or many) |
| `}|` | Satu atau lebih |
| `X ||--o{ Y : label` | Satu `X` berelasi ke banyak `Y` (1 → N) |
| `X o|--o{ Y : label` | Opsional: satu `X` → banyak `Y` |

### 2.2 Konvensi Kolom

- Seluruh tabel memakai `id` sebagai **Primary Key** (Auto Increment).
- Penamaan FK: `{entitas}_id` (cth: `product_id`, `store_id`, `shift_id`).
- `NULL` pada FK menunjukkan relasi opsional (contoh: `transactions.customer_id` untuk pembeli umum).
- Kolom `is_synced` menandai data yang belum di-upload dari SQLite offline (`0` = pending).
- Uang memakai `Numeric(15,2)`; kuantitas stok `Integer` (non-negatif, dijamin di aplikasi).

---

## 3. Diagram ERD per Domain

### 3.0 Big Picture (43 Tabel — IKHTISAR)

```mermaid
erDiagram
    ROLES ||--o{ USERS : ""
    WAREHOUSES_STORES ||--o{ USERS : ""
    WAREHOUSES_STORES ||--o{ RACKS_SHELVES : ""
    WAREHOUSES_STORES ||--o{ POS_TERMINALS : ""
    WAREHOUSES_STORES ||--o{ PRODUCT_STOCKS : ""
    WAREHOUSES_STORES o|--o{ STOCK_MOVEMENTS : ""
    WAREHOUSES_STORES ||--o{ DAILY_STOCK_BALANCES : ""
    WAREHOUSES_STORES ||--o{ MONTHLY_STOCK_BALANCES : ""
    WAREHOUSES_STORES ||--o{ STOCK_OPNAME_SESSIONS : ""
    WAREHOUSES_STORES ||--o{ SHIFT_LOGS : ""
    WAREHOUSES_STORES ||--o{ TRANSACTIONS : ""
    WAREHOUSES_STORES ||--o{ DAILY_CLOSINGS : ""
    WAREHOUSES_STORES ||--o{ MONTHLY_CLOSINGS : ""
    WAREHOUSES_STORES ||--o{ PURCHASE_REQUESTS : ""
    WAREHOUSES_STORES ||--o{ PURCHASE_ORDERS : ""
    WAREHOUSES_STORES ||--o{ GOODS_RECEIPTS : ""
    WAREHOUSES_STORES ||--o{ PURCHASE_RETURNS : ""
    WAREHOUSES_STORES ||--o{ SALES_RETURNS : ""
    WAREHOUSES_STORES ||--o{ ACCOUNTS_PAYABLE : ""
    WAREHOUSES_STORES ||--o{ ACCOUNTS_RECEIVABLE : ""
    WAREHOUSES_STORES ||--o{ PRODUCT_AVG_COSTS : ""
    WAREHOUSES_STORES ||--o{ JOURNAL_ENTRIES : ""
    WAREHOUSES_STORES ||--o{ JOURNAL_LINES : ""
    USERS ||--o{ STOCK_MOVEMENTS : ""
    USERS ||--o{ SHIFT_LOGS : ""
    USERS ||--o{ CASH_MOVEMENTS : ""
    USERS ||--o{ TRANSACTIONS : ""
    USERS ||--o{ PURCHASE_REQUESTS : ""
    USERS ||--o{ PURCHASE_ORDERS : ""
    USERS ||--o{ GOODS_RECEIPTS : ""
    USERS ||--o{ PURCHASE_RETURNS : ""
    USERS ||--o{ SALES_RETURNS : ""
    USERS ||--o{ STOCK_OPNAME_SESSIONS : ""
    USERS ||--o{ JOURNAL_ENTRIES : ""
    CATEGORIES ||--o{ PRODUCTS : ""
    UNITS ||--o{ PRODUCTS : ""
    RACKS_SHELVES ||--o{ PRODUCTS : ""
    SUPPLIERS ||--o{ PRODUCTS : ""
    SUPPLIERS ||--o{ PURCHASE_REQUESTS : ""
    SUPPLIERS ||--o{ PURCHASE_ORDERS : ""
    SUPPLIERS ||--o{ GOODS_RECEIPTS : ""
    SUPPLIERS ||--o{ PURCHASE_RETURNS : ""
    SUPPLIERS ||--o{ ACCOUNTS_PAYABLE : ""
    CUSTOMERS ||--o{ TRANSACTIONS : ""
    CUSTOMERS ||--o{ SALES_RETURNS : ""
    CUSTOMERS ||--o{ ACCOUNTS_RECEIVABLE : ""
    PRODUCTS ||--o{ PRODUCT_STOCKS : ""
    PRODUCTS ||--o{ STOCK_MOVEMENTS : ""
    PRODUCTS ||--o{ DAILY_STOCK_BALANCES : ""
    PRODUCTS ||--o{ MONTHLY_STOCK_BALANCES : ""
    PRODUCTS ||--o{ PRICE_TAG_QUEUES : ""
    PRODUCTS ||--o{ STOCK_OPNAME_ITEMS : ""
    PRODUCTS ||--o{ STOCK_OPNAME_REVISIONS : ""
    PRODUCTS ||--o{ PROMOTIONS : ""
    PRODUCTS ||--o{ TRANSACTION_DETAILS : ""
    PRODUCTS ||--o{ GOODS_RECEIPT_DETAILS : ""
    PRODUCTS ||--o{ PURCHASE_RETURN_DETAILS : ""
    PRODUCTS ||--o{ SALES_RETURN_DETAILS : ""
    PRODUCTS ||--o{ PRODUCT_AVG_COSTS : ""
    SHIFT_LOGS ||--o{ CASH_MOVEMENTS : ""
    SHIFT_LOGS ||--o{ TRANSACTIONS : ""
    SHIFT_LOGS ||--o{ PAYABLE_INSTALLMENTS : ""
    SHIFT_LOGS ||--o{ RECEIVABLE_INSTALLMENTS : ""
    TRANSACTIONS ||--o{ TRANSACTION_DETAILS : ""
    DAILY_CLOSINGS o|--o{ TRANSACTIONS : ""
    DAILY_CLOSINGS o|--o{ JOURNAL_ENTRIES : ""
    MONTHLY_CLOSINGS o|--o{ DAILY_CLOSINGS : ""
    PURCHASE_REQUESTS o|--o{ PURCHASE_ORDERS : ""
    PURCHASE_REQUESTS ||--o{ PURCHASE_REQUEST_DETAILS : ""
    PURCHASE_ORDERS ||--o{ PURCHASE_ORDER_DETAILS : ""
    PURCHASE_ORDERS o|--o{ GOODS_RECEIPTS : ""
    GOODS_RECEIPTS ||--o{ GOODS_RECEIPT_DETAILS : ""
    GOODS_RECEIPTS o|--o{ PURCHASE_RETURNS : ""
    PURCHASE_RETURNS ||--o{ PURCHASE_RETURN_DETAILS : ""
    SALES_RETURNS ||--o{ SALES_RETURN_DETAILS : ""
    TRANSACTIONS o|--o{ SALES_RETURNS : ""
    TRANSACTIONS o|--o{ ACCOUNTS_RECEIVABLE : ""
    GOODS_RECEIPTS o|--o{ ACCOUNTS_PAYABLE : ""
    ACCOUNTS_PAYABLE ||--o{ PAYABLE_INSTALLMENTS : ""
    ACCOUNTS_RECEIVABLE ||--o{ RECEIVABLE_INSTALLMENTS : ""
    JOURNAL_ENTRIES ||--o{ JOURNAL_LINES : ""
    ACCOUNTS ||--o{ JOURNAL_LINES : ""
    STOCK_OPNAME_SESSIONS ||--o{ STOCK_OPNAME_ITEMS : ""
    STOCK_OPNAME_SESSIONS ||--o{ STOCK_OPNAME_REVISIONS : ""
    STOCK_OPNAME_ITEMS ||--o{ STOCK_OPNAME_REVISIONS : ""
```

*Diagram ikhtisar di atas sengaja hanya menampilkan kardinalitas pemilik (parent) untuk keterbacaan; detail kolom & kardinalitas lengkap ada di diagram per-domain (3.1–3.8) dan Bab 4.*

### 3.1 Domain Master & Organisasi

```mermaid
erDiagram
    ROLES ||--o{ USERS : "diberikan ke"
    WAREHOUSES_STORES ||--o{ USERS : "menempatkan user"
    WAREHOUSES_STORES ||--o{ RACKS_SHELVES : "memiliki rak"
    WAREHOUSES_STORES ||--o{ POS_TERMINALS : "memiliki terminal"
    ROLES {
        int id PK
        string name UK
        text permissions
    }
    USERS {
        int id PK
        int role_id FK
        int warehouse_store_id FK
        string username UK
        string password_hash
    }
    WAREHOUSES_STORES {
        int id PK
        string code UK
        string type "STORE|WAREHOUSE"
    }
    RACKS_SHELVES {
        int id PK
        int warehouse_store_id FK
        string code
        boolean is_display_rack
    }
    POS_TERMINALS {
        int id PK
        int store_id FK
        string code UK
        string type "KASIR/LAN/SUPERVISOR/BACKOFFICE"
    }
    SUPPLIERS ||--o{ PRODUCTS : "memasok"
    CATEGORIES ||--o{ PRODUCTS : "mengelompokkan"
    UNITS ||--o{ PRODUCTS : "satuan dasar"
    PRODUCTS {
        int id PK
        int category_id FK
        int unit_id FK
        int rack_id FK
        int supplier_id FK
        string code UK "8 digit"
        string sku UK
        string barcode UK
        numeric buy_price
        numeric sell_price
        int min_warehouse_stock
        int min_display_stock
    }
    CUSTOMERS {
        int id PK
        string code UK
        string phone UK
        string tier "REGULAR|SILVER|GOLD|PLATINUM"
    }
```

**Jaringan kunci**: `warehouses_stores` adalah entitas penyatu skala (cabang `STORE` / gudang distribusi `WAREHOUSE`); ia menjadi orang tua dari `users`, `racks_shelves`, `pos_terminals`, dan seluruh tabel stok/transaksi berikutnya.

---

### 3.2 Domain Stok & Inventori

```mermaid
erDiagram
    PRODUCTS ||--o{ PRODUCT_STOCKS : "saldonya"
    WAREHOUSES_STORES ||--o{ PRODUCT_STOCKS : "per toko"
    RACKS_SHELVES ||--o{ PRODUCT_STOCKS : "per rak"
    PRODUCTS ||--o{ STOCK_MOVEMENTS : "mutasi"
    WAREHOUSES_STORES o|--o{ STOCK_MOVEMENTS : "asal/tujuan"
    RACKS_SHELVES o|--o{ STOCK_MOVEMENTS : "asal/tujuan"
    USERS ||--o{ STOCK_MOVEMENTS : "mencatat"
    PRODUCTS ||--o{ DAILY_STOCK_BALANCES : "saldo harian"
    WAREHOUSES_STORES ||--o{ DAILY_STOCK_BALANCES : "per toko"
    PRODUCTS ||--o{ MONTHLY_STOCK_BALANCES : "saldo bulanan"
    WAREHOUSES_STORES ||--o{ MONTHLY_STOCK_BALANCES : "per toko"
    USERS o|--o{ MONTHLY_STOCK_BALANCES : "menutup/lock"
    WAREHOUSES_STORES ||--o{ STOCK_OPNAME_SESSIONS : "melakukan KKSO"
    RACKS_SHELVES o|--o{ STOCK_OPNAME_SESSIONS : "target rak"
    USERS ||--o{ STOCK_OPNAME_SESSIONS : "membuat / finalisasi"
    STOCK_OPNAME_SESSIONS ||--o{ STOCK_OPNAME_ITEMS : "berisi item"
    PRODUCTS ||--o{ STOCK_OPNAME_ITEMS : "dihitung"
    STOCK_OPNAME_SESSIONS ||--o{ STOCK_OPNAME_REVISIONS : "direvisi"
    STOCK_OPNAME_ITEMS ||--o{ STOCK_OPNAME_REVISIONS : "per item"
    PRODUCTS ||--o{ PRICE_TAG_QUEUES : "label harga"
    USERS o|--o{ PRICE_TAG_QUEUES : "memasukkan"
    PRODUCT_STOCKS {
        int id PK
        int product_id FK
        int warehouse_store_id FK
        int rack_shelf_id FK "NULL = stok umum gudang"
        int stock_qty
    }
    STOCK_MOVEMENTS {
        int id PK
        string movement_no UK
        int product_id FK
        int from_store_id FK
        int from_rack_id FK
        int to_store_id FK
        int to_rack_id FK
        int qty
        string movement_type
        int created_by FK
    }
```

**Poin kritis**:
- `product_stocks` memiliki *unique constraint komposit* `(warehouse_store_id, product_id, rack_shelf_id)` — satu baris saldo untuk tiap kombinasi toko+produk+rak.
- `stock_movements` adalah **ledger/SSOT** seluruh mutasi; ia memakai FK *self-referencing* ke `warehouses_stores` dan `racks_shelves` (asal `from_*` / tujuan `to_*`) — sehingga satu baris bisa menggambarkan transfer antar-gudang, antar-rak, atau pemindahan gudang↔rak.

---

### 3.3 Domain Promosi

```mermaid
erDiagram
    PRODUCTS o|--o{ PROMOTIONS : "ditarget produk"
    CATEGORIES o|--o{ PROMOTIONS : "ditarget kategori"
    PRODUCTS o|--o{ PROMOTIONS : "reward (BUY_X_GET_Y)"
    PROMOTIONS {
        int id PK
        string code UK
        string promo_type "DIRECT_DISCOUNT|BUY_X_GET_Y|MIN_PURCHASE"
        int product_id FK "opsional"
        int category_id FK "opsional"
        int reward_product_id FK "opsional"
        int reward_qty
        float discount_percent
        numeric discount_amount
        float discount_percent
        int min_purchase_qty
        numeric min_purchase_amount
        boolean is_stackable
        boolean floor_price_protection
        string target_tier "ALL|REGULAR|..."
    }
```

**Catatan**: promosi menerapkan target produk/kategori langsung lewat kolom opsional (bukan tabel pivot N:M), dengan relasi *self* ke `products` untuk produk hadiah.

---

### 3.4 Domain POS & Operasional (Shift, Transaksi, Tutup Periode)

```mermaid
erDiagram
    WAREHOUSES_STORES ||--o{ SHIFT_LOGS : "shift kasir"
    USERS ||--o{ SHIFT_LOGS : "dibuka oleh"
    SHIFT_LOGS ||--o{ CASH_MOVEMENTS : "arus kas"
    USERS ||--o{ CASH_MOVEMENTS : "dicatat oleh"
    SHIFT_LOGS ||--o{ TRANSACTIONS : "memuat transaksi"
    DAILY_CLOSINGS o|--o{ TRANSACTIONS : "mengunci transaksi"
    WAREHOUSES_STORES ||--o{ TRANSACTIONS : "di toko"
    USERS ||--o{ TRANSACTIONS : "oleh kasir"
    CUSTOMERS o|--o{ TRANSACTIONS : "dibeli oleh"
    TRANSACTIONS ||--o{ TRANSACTION_DETAILS : "rincian"
    PRODUCTS ||--o{ TRANSACTION_DETAILS : "produk terjual"
    RACKS_SHELVES o|--o{ TRANSACTION_DETAILS : "asal rak"
    WAREHOUSES_STORES ||--o{ DAILY_CLOSINGS : "tutup hari"
    USERS ||--o{ DAILY_CLOSINGS : "ditutup oleh"
    MONTHLY_CLOSINGS o|--o{ DAILY_CLOSINGS : "menggabungkan"
    WAREHOUSES_STORES ||--o{ MONTHLY_CLOSINGS : "tutup bulan"
    USERS ||--o{ MONTHLY_CLOSINGS : "ditutup oleh"
    DAILY_CLOSINGS o|--o{ JOURNAL_ENTRIES : "jurnal harian EOD"
    SHIFT_LOGS {
        int id PK
        string shift_number
        string register_no "POS-01"
        int store_id FK
        int user_id FK
        string status "OPEN|CLOSED|VERIFIED"
        numeric initial_cash_float
        numeric expected_cash_end
        numeric actual_cash_counted
        numeric discrepancy_amount
        boolean is_auto_closed "Tutup otomatis bila lintas hari"
        boolean is_reconciled "Rekonsiliasi supervisor"
    }
    CASH_MOVEMENTS {
        int id PK
        int shift_id FK
        string movement_type "FLOAT_ADD|PAID_OUT|CASH_DROP|EXPENSE|OTHER_INCOME"
        string voucher_no UK "No. Bukti Kas (KK-/KM-/CD-/FA-)"
        string category "Kategori Beban/Pendapatan"
        string person_in_charge "Penerima/Penyetor"
        numeric amount
        text notes
        int created_by FK
    }
    TRANSACTIONS {
        int id PK
        string transaction_no UK
        string idempotency_key UK
        int shift_id FK
        int daily_closing_id FK "NULL sampai tutup hari"
        int store_id FK
        int user_id FK
        int customer_id FK "NULL = Umum"
        numeric subtotal
        numeric discount_promo
        numeric dpp "Dasar Pengenaan Pajak"
        numeric tax "PPN 12%"
        numeric grand_total
        string payment_method "CASH|QRIS|DEBIT|CREDIT"
        numeric pay_amount
        numeric change_amount
        string status "COMPLETED|REFUNDED|VOID"
    }
    TRANSACTION_DETAILS {
        int id PK
        int transaction_id FK
        int product_id FK
        int rack_shelf_id FK
        int qty
        numeric sell_price
        numeric discount_amount
        numeric subtotal
        boolean is_taxable "Kena PPN"
        numeric tax_rate "Tarif PPN (0.12)"
        numeric tax_base "DPP baris"
        numeric tax_amount "PPN baris"
        numeric unit_cost "HPP Moving Average per unit"
        numeric line_cost "Total HPP (unit_cost * qty)"
        boolean is_reward "Bonus promo Beli X Gratis Y"
    }
    DAILY_CLOSINGS {
        int id PK
        string closing_no UK
        int store_id FK
        int monthly_closing_id FK
        date closing_date
        numeric grand_total_sales
        numeric total_other_income "Akumulasi Penerimaan Non-POS (+)"
        numeric total_expenses "Akumulasi Beban Operasional (-)"
        numeric total_cash_drops "Akumulasi Setor Brankas (-)"
        numeric total_float_adds "Akumulasi Tambah Modal (+)"
        numeric total_dpp "Total DPP Penjualan Kena Pajak"
        numeric total_tax "Total PPN Keluaran Hari Ini"
        numeric total_taxable_net_sales "Netto Kena Pajak"
        numeric total_non_taxable_sales "Penjualan Bebas PPN"
        string status "CLOSED|AUDITED|LOCKED"
    }
    MONTHLY_CLOSINGS {
        int id PK
        string closing_no UK
        int store_id FK
        int period_year
        int period_month
        numeric total_inventory_cost_value "Valuasi Stok Akhir Bulan (HPP Moving Average)"
        numeric total_dpp "Total DPP Bulanan"
        numeric total_tax "Total PPN Keluaran Bulanan"
        numeric total_taxable_net_sales "Total Penjualan Kena Pajak"
        numeric total_non_taxable_sales "Total Penjualan Non-PPN"
        string status "LOCKED"
    }
```

**Alur penutupan**: `shift_logs (OPEN)` → transaksi → tutup shift `(CLOSED)` → `daily_closings` membuat Z-Report + kunci transaksi (`daily_closing_id` terisi, status `LOCKED`) → `monthly_closings` menggabungkan seluruh `daily_closings` periode.

> ⚠️ **Gap yang teridentifikasi**: `shift_logs` **tidak** memiliki FK langsung ke `daily_closings`. Relasi shift↔hari hanya terekonstruksi secara tidak langsung lewat `transactions.daily_closing_id`. Shift yang sudah tutup namun tanpa transaksi tidak dapat dilacak ke penutupan mana ia tercakup (lihat saran **REL-02**).

---

### 3.5 Domain Procurement (PR → PO → BPB → Retur Pembelian)

```mermaid
erDiagram
    SUPPLIERS ||--o{ PURCHASE_REQUESTS : "merekomendasikan"
    WAREHOUSES_STORES ||--o{ PURCHASE_REQUESTS : "PR cabang"
    USERS ||--o{ PURCHASE_REQUESTS : "requester / approver"
    PURCHASE_REQUESTS ||--o{ PURCHASE_REQUEST_DETAILS : "item"
    PRODUCTS ||--o{ PURCHASE_REQUEST_DETAILS : "produk diminta"
    SUPPLIERS ||--o{ PURCHASE_ORDERS : "PO diterbitkan untuk"
    PURCHASE_REQUESTS o|--o{ PURCHASE_ORDERS : "PR dikonversi"
    WAREHOUSES_STORES ||--o{ PURCHASE_ORDERS : "PO oleh cabang"
    USERS ||--o{ PURCHASE_ORDERS : "pembuat PO"
    PURCHASE_ORDERS ||--o{ PURCHASE_ORDER_DETAILS : "item beli"
    PRODUCTS ||--o{ PURCHASE_ORDER_DETAILS : "produk dibeli"
    SUPPLIERS ||--o{ GOODS_RECEIPTS : "pengiriman supplier"
    PURCHASE_ORDERS o|--o{ GOODS_RECEIPTS : "BPB merujuk PO"
    WAREHOUSES_STORES ||--o{ GOODS_RECEIPTS : "diterima di gudang"
    USERS ||--o{ GOODS_RECEIPTS : "penerima barang"
    GOODS_RECEIPTS ||--o{ GOODS_RECEIPT_DETAILS : "rincian terima"
    PRODUCTS ||--o{ GOODS_RECEIPT_DETAILS : "produk diterima"
    RACKS_SHELVES o|--o{ GOODS_RECEIPT_DETAILS : "lokasi simpan awal"
    SUPPLIERS ||--o{ PURCHASE_RETURNS : "retur ke supplier"
    GOODS_RECEIPTS o|--o{ PURCHASE_RETURNS : "dari penerimaan"
    PURCHASE_ORDERS o|--o{ PURCHASE_RETURNS : "terkait PO"
    WAREHOUSES_STORES ||--o{ PURCHASE_RETURNS : "toko"
    USERS ||--o{ PURCHASE_RETURNS : "petugas retur"
    PURCHASE_RETURNS ||--o{ PURCHASE_RETURN_DETAILS : "item retur"
    PRODUCTS ||--o{ PURCHASE_RETURN_DETAILS : "produk dikembalikan"
    PURCHASE_REQUESTS {
        int id PK
        string request_no UK "PR-YYYYMMDD-XXXX"
        int store_id FK
        int supplier_id FK
        int requester_id FK
        int approver_id FK
        string status "PENDING|APPROVED|REJECTED|CONVERTED_TO_PO"
    }
    PURCHASE_ORDERS {
        int id PK
        string po_no UK "PO-YYYYMMDD-XXXX"
        int request_id FK "opsional"
        int store_id FK
        int supplier_id FK
        int user_id FK
        string payment_term "CASH|TEMPO"
        string status "DRAFT|ORDERED|PARTIAL_RECEIVED|RECEIVED|CANCELLED"
    }
    GOODS_RECEIPTS {
        int id PK
        string receipt_no UK "BPB-YYYYMMDD-XXXX"
        string idempotency_key UK
        int po_id FK
        int store_id FK
        int supplier_id FK
        int user_id FK
    }
    PURCHASE_RETURNS {
        int id PK
        string return_no UK "RET-YYYYMMDD-XXXX"
        string idempotency_key UK
        int receipt_id FK
        int po_id FK
        int store_id FK
        int supplier_id FK
        int user_id FK
    }
```

**Konsekuensi bisnis**:
- `goods_receipts` bertermin **TEMPO otomatis membentuk `accounts_payable`** — menghubungkan domain procurement ke accounting.
- `purchase_orders.status` berevolusi `ORDERED → PARTIAL_RECEIVED → RECEIVED` mengikuti akumulasi `goods_receipts`.
- `idempotency_key` unik pada BPB & retur pembelian mencegah duplikasi *double-submit*.

---

### 3.6 Domain Retur Penjualan

```mermaid
erDiagram
    TRANSACTIONS o|--o{ SALES_RETURNS : "refund transaksi"
    WAREHOUSES_STORES ||--o{ SALES_RETURNS : "toko"
    CUSTOMERS o|--o{ SALES_RETURNS : "pelanggan"
    USERS ||--o{ SALES_RETURNS : "petugas retur"
    SALES_RETURNS ||--o{ SALES_RETURN_DETAILS : "item dikembalikan"
    PRODUCTS ||--o{ SALES_RETURN_DETAILS : "produk"
    RACKS_SHELVES o|--o{ SALES_RETURN_DETAILS : "rak tujuan restock"
    SALES_RETURNS {
        int id PK
        string return_no UK "SRET-YYYYMMDD-XXXX"
        string idempotency_key UK
        int transaction_id FK "transaksi asal"
        int store_id FK
        int customer_id FK
        int user_id FK
        numeric total_amount
        string status "COMPLETED|..."
    }
    SALES_RETURN_DETAILS {
        int id PK
        int return_id FK
        int product_id FK
        int rack_shelf_id FK
        int return_qty
        numeric sell_price
        numeric subtotal
    }
```

> ⚠️ **Gap kritis (kembalikan di skema baru)**: di desain legacy `sales_return_details` memiliki FK `transaction_detail_id` (retur per-item transaksi). **Model runtime kehilangan kolom ini** — akibatnya sistem tidak dapat memverifikasi qty retur ≤ qty terjual per item, dan perlu logika tambahan di aplikasi (lihat **INT-03**).

---

### 3.7 Domain Accounting (Buku Besar / GL, Bagan Akun, Moving Average HPP, AP & AR)

```mermaid
erDiagram
    WAREHOUSES_STORES ||--o{ JOURNAL_ENTRIES : "toko"
    WAREHOUSES_STORES ||--o{ JOURNAL_LINES : "toko"
    WAREHOUSES_STORES ||--o{ PRODUCT_AVG_COSTS : "biaya rata-rata toko"
    PRODUCTS ||--o{ PRODUCT_AVG_COSTS : "hpp produk"
    DAILY_CLOSINGS o|--o{ JOURNAL_ENTRIES : "jurnal batch EOD"
    JOURNAL_ENTRIES ||--o{ JOURNAL_LINES : "baris debit-kredit"
    ACCOUNTS ||--o{ JOURNAL_LINES : "kode akun CoA"
    SUPPLIERS ||--o{ ACCOUNTS_PAYABLE : "utang ke supplier"
    PURCHASE_ORDERS o|--o{ ACCOUNTS_PAYABLE : "asal PO"
    GOODS_RECEIPTS o|--o{ ACCOUNTS_PAYABLE : "asal BPB"
    WAREHOUSES_STORES ||--o{ ACCOUNTS_PAYABLE : "hutang cabang"
    USERS o|--o{ ACCOUNTS_PAYABLE : "dibuat oleh"
    ACCOUNTS_PAYABLE ||--o{ PAYABLE_INSTALLMENTS : "cicilan pembayaran"
    SHIFT_LOGS o|--o{ PAYABLE_INSTALLMENTS : "dikaitkan shift"
    USERS ||--o{ PAYABLE_INSTALLMENTS : "pembayar"
    CUSTOMERS o|--o{ ACCOUNTS_RECEIVABLE : "piutang member"
    TRANSACTIONS o|--o{ ACCOUNTS_RECEIVABLE : "dari penjualan kredit"
    WAREHOUSES_STORES ||--o{ ACCOUNTS_RECEIVABLE : "piutang cabang"
    ACCOUNTS_RECEIVABLE ||--o{ RECEIVABLE_INSTALLMENTS : "cicilan penagihan"
    SHIFT_LOGS o|--o{ RECEIVABLE_INSTALLMENTS : "dikaitkan shift"
    USERS ||--o{ RECEIVABLE_INSTALLMENTS : "penagih"
    ACCOUNTS {
        int id PK
        string code UK "Kode Akun (cth: 1101, 4101)"
        string name "Nama Akun"
        string account_type "ASET|KEWAJIBAN|EKUITAS|PENDAPATAN|BEBAN"
        string normal_balance "DEBIT|KREDIT"
        string report_group "Sub-kelas laporan"
        boolean is_cash "Akun Kas/Bank"
        boolean is_active
        boolean is_system "Akun bawaan sistem"
        string parent_code FK "Akun induk"
    }
    JOURNAL_ENTRIES {
        int id PK
        string entry_no UK "JV-YYYYMMDD-XXXX"
        int store_id FK
        date entry_date
        int period_year
        int period_month
        string source_type "EOD_BATCH|MANUAL|OPENING_BALANCE|REVERSAL"
        string source_ref "Referensi dokumen asal"
        int daily_closing_id FK "Terkait EOD"
        text description
        numeric total_debit "Seimbang dengan total_credit"
        numeric total_credit
        string status "POSTED|DRAFT|VOID"
        boolean is_adjustment
        int created_by FK
    }
    JOURNAL_LINES {
        int id PK
        int journal_entry_id FK
        int account_id FK
        int store_id FK
        numeric debit "Nilai Debit (>= 0)"
        numeric credit "Nilai Kredit (>= 0)"
        string description "Keterangan baris"
    }
    PRODUCT_AVG_COSTS {
        int id PK
        int store_id FK
        int product_id FK
        int qty_on_hand "Saldo stok berjalan"
        numeric avg_cost "HPP Moving Average per unit"
        numeric total_value "Valuasi persediaan (qty * avg_cost)"
        datetime updated_at
    }
    ACCOUNTS_PAYABLE {
        int id PK
        string payable_no UK "AP-YYYYMMDD-XXXX"
        int supplier_id FK
        int purchase_order_id FK
        int goods_receipt_id FK
        int store_id FK
        date due_date
        numeric total_amount
        numeric remaining_amount
        string status "BELUM_LUNAS|SEBAGIAN|LUNAS|DIBATALKAN"
    }
    ACCOUNTS_RECEIVABLE {
        int id PK
        string receivable_no UK "AR-YYYYMMDD-XXXX"
        int customer_id FK
        int transaction_id FK
        int store_id FK
        date due_date
        numeric total_amount
        numeric remaining_amount
        string status "BELUM_LUNAS|SEBAGIAN|LUNAS|DIBATALKAN"
    }
```

**Mekanisme**:
1. **Valuasi Persediaan (Perpetual Moving Average)**: Setiap penerimaan barang (BPB) memperbarui `product_avg_costs.avg_cost` secara atomik dengan rumus biaya rata-rata tertimbang.
2. **Double-Entry Journal Engine**: Setiap penutupan hari (EOD) otomatis memposting batch jurnal seimbang (`SUM(debit) = SUM(kredit)`) ke `journal_entries` dan `journal_lines` untuk penjualan, kas, piutang, HPP, diskon, dan PPN.
3. **Pembayaran Hutang & Piutang**: Pembayaran/cicilan dicatat di `*_installments` dengan FK ke `shift_logs`, memperbarui status buku (`BELUM_LUNAS/SEBAGIAN/LUNAS`) secara atomik.

---

## 4. Kamus Tabel (43 Tabel)

| # | Tabel | PK | Foreign Keys (kolom → target) | Relasi (1:N) |
|---|---|---|---|---|
| 1 | `roles` | `id` | — | → `users` |
| 2 | `warehouses_stores` | `id` | — | → `users`, `racks_shelves`, `pos_terminals`, stok, shift, transaksi, closing, procurement, accounting, jurnal |
| 3 | `users` | `id` | `role_id→roles`, `warehouse_store_id→warehouses_stores` | → shift, transaksi, mutasi, opname, PO, BPB, retur, cicilan, jurnal |
| 4 | `pos_terminals` | `id` | `store_id→warehouses_stores` | — |
| 5 | `racks_shelves` | `id` | `warehouse_store_id→warehouses_stores` | → `product_stocks`, `products` (rak utama), `stock_movements`, ops |
| 6 | `categories` | `id` | — (flat, tanpa parent) | → `products`, `promotions` |
| 7 | `units` | `id` | — | → `products` |
| 8 | `suppliers` | `id` | — | → `products`, PR, PO, BPB, retur, AP |
| 9 | `customers` | `id` | — | → `transactions`, `sales_returns`, AR |
| 10 | `products` | `id` | `category_id→categories`, `unit_id→units`, `rack_id→racks_shelves`, `supplier_id→suppliers` | → stok, mutasi, saldo, price-tag, opname, promo, detail trx/detil procurement, `product_avg_costs` |
| 11 | `promotions` | `id` | `product_id→products`, `category_id→categories`, `reward_product_id→products` | — |
| 12 | `product_stocks` | `id` | `product_id→products`, `warehouse_store_id→warehouses_stores`, `rack_shelf_id→racks_shelves` | — |
| 13 | `stock_movements` | `id` | `product_id→products`, `from_store_id→warehouses_stores`, `from_rack_id→racks_shelves`, `to_store_id→warehouses_stores`, `to_rack_id→racks_shelves`, `created_by→users` | — |
| 14 | `daily_stock_balances` | `id` | `store_id→warehouses_stores`, `product_id→products` | — |
| 15 | `monthly_stock_balances` | `id` | `store_id→warehouses_stores`, `product_id→products`, `closed_by→users` | — |
| 16 | `price_tag_queues` | `id` | `product_id→products`, `created_by→users` | — |
| 17 | `stock_opname_sessions` | `id` | `store_id→warehouses_stores`, `target_rack_id→racks_shelves`, `created_by→users`, `finalized_by→users` | → opname_items, opname_revisions |
| 18 | `stock_opname_items` | `id` | `session_id→stock_opname_sessions`, `product_id→products` | → opname_revisions |
| 19 | `stock_opname_revisions` | `id` | `session_id→stock_opname_sessions`, `item_id→stock_opname_items`, `product_id→products`, `revised_by→users` | — |
| 20 | `shift_logs` | `id` | `store_id→warehouses_stores`, `user_id→users` | → `cash_movements`, `transactions`, `*_installments` |
| 21 | `cash_movements` | `id` | `shift_id→shift_logs`, `created_by→users` | — |
| 22 | `transactions` | `id` | `shift_id→shift_logs`, `daily_closing_id→daily_closings`, `store_id→warehouses_stores`, `user_id→users`, `customer_id→customers` | → `transaction_details`, `sales_returns`, AR |
| 23 | `transaction_details` | `id` | `transaction_id→transactions`, `product_id→products`, `rack_shelf_id→racks_shelves` | — |
| 24 | `daily_closings` | `id` | `store_id→warehouses_stores`, `monthly_closing_id→monthly_closings`, `closed_by→users` | → `transactions`, `journal_entries` |
| 25 | `monthly_closings` | `id` | `store_id→warehouses_stores`, `closed_by→users` | → `daily_closings` |
| 26 | `purchase_requests` | `id` | `store_id→warehouses_stores`, `supplier_id→suppliers`, `requester_id→users`, `approver_id→users` | → PR_details; → `purchase_orders` (opsional 1-1) |
| 27 | `purchase_request_details` | `id` | `request_id→purchase_requests`, `product_id→products` | — |
| 28 | `purchase_orders` | `id` | `request_id→purchase_requests`, `store_id→warehouses_stores`, `supplier_id→suppliers`, `user_id→users` | → PO_details, `goods_receipts`, `purchase_returns`, AP |
| 29 | `purchase_order_details` | `id` | `po_id→purchase_orders`, `product_id→products` | — |
| 30 | `goods_receipts` | `id` | `po_id→purchase_orders`, `store_id→warehouses_stores`, `supplier_id→suppliers`, `user_id→users` | → GR_details, `purchase_returns`, AP, `product_avg_costs` |
| 31 | `goods_receipt_details` | `id` | `receipt_id→goods_receipts`, `product_id→products`, `rack_shelf_id→racks_shelves` | — |
| 32 | `purchase_returns` | `id` | `receipt_id→goods_receipts`, `po_id→purchase_orders`, `store_id→warehouses_stores`, `supplier_id→suppliers`, `user_id→users` | → retur_details |
| 33 | `purchase_return_details` | `id` | `return_id→purchase_returns`, `product_id→products`, `rack_shelf_id→racks_shelves` | — |
| 34 | `sales_returns` | `id` | `transaction_id→transactions`, `store_id→warehouses_stores`, `customer_id→customers`, `user_id→users` | → retur_details |
| 35 | `sales_return_details` | `id` | `return_id→sales_returns`, `product_id→products`, `rack_shelf_id→racks_shelves` | — |
| 36 | `accounts_payable` | `id` | `store_id→warehouses_stores`, `supplier_id→suppliers`, `purchase_order_id→purchase_orders`, `goods_receipt_id→goods_receipts`, `created_by→users` | → payable_installments |
| 37 | `payable_installments` | `id` | `payable_id→accounts_payable`, `created_by→users`, `shift_id→shift_logs` | — |
| 38 | `accounts_receivable` | `id` | `store_id→warehouses_stores`, `customer_id→customers`, `transaction_id→transactions`, `created_by→users` | → receivable_installments |
| 39 | `receivable_installments` | `id` | `receivable_id→accounts_receivable`, `created_by→users`, `shift_id→shift_logs` | — |
| 40 | `accounts` | `id` | `parent_code→accounts(code)` | → `journal_lines` |
| 41 | `journal_entries` | `id` | `store_id→warehouses_stores`, `daily_closing_id→daily_closings`, `created_by→users` | → `journal_lines` |
| 42 | `journal_lines` | `id` | `journal_entry_id→journal_entries`, `account_id→accounts`, `store_id→warehouses_stores` | — |
| 43 | `product_avg_costs` | `id` | `store_id→warehouses_stores`, `product_id→products` | — |

---

## 5. Matriks Relasi & Aturan Bisnis

### 5.1 Rantai Relasi Utama

**Alur Penjualan, Pajak PPN & Piutang (End-to-End):**
```
warehouses_stores ─┬─ shift_logs(user) ── cash_movements
                   │        │
            ┌──────┴────────┴────────────────────┐
            ▼                                     ▼
   transactions(shift_id, store_id, user_id, customer_id, dpp, tax, grand_total)
            │
            ▼
   transaction_details ──► product_stocks (decrement) & stock_movements (CASHIER_SALE)
            │              (unit_cost, line_cost, is_taxable, tax_amount)
            ├── sales_returns ──► sales_return_details ──► product_stocks (+) & stock_movements (SALES_RETURN)
            └── accounts_receivable ──► receivable_installments
```

**Alur Pengadaan, HPP Moving Average & Hutang (End-to-End):**
```
suppliers ── purchase_requests(requester/approver) ──┐
             ┌──────────────────────────────────────┘
             ▼
   purchase_orders(request_id, supplier, store) ── purchase_order_details
             │
             ▼
   goods_receipts(po_id) ── goods_receipt_details ──► product_stocks(+) & stock_movements (PURCHASE_RECEIPT)
             │   │                                 ▲
             │   └─────────────────────────────────┴─► product_avg_costs (rekalkulasi HPP Moving Average)
             ▼   (termin TEMPO →)
   accounts_payable ── payable_installments(shift_id)
             ▲
        purchase_returns ← goods_receipts / purchase_orders
```

**Alur Penutupan Periode & Jurnal Umum (General Ledger):**
```
shift_logs (CLOSED) ──► daily_closings (EOD Z-Report) ──► monthly_closings (EOM Report)
                              │
                              ▼
                        journal_entries (batch harian) ──► journal_lines
                                                                ▲
                                                                │
                        accounts (Chart of Accounts) ───────────┘
```
```
shift_logs(OPEN) → transactions → shift_logs(CLOSED)
     → daily_closings(Z-Report, LOCKED): mengunci transactions + snapshot daily_stock_balances
     → monthly_closings(EOM, LOCKED): menggabungkan daily_closings + snapshot monthly_stock_balances
```

### 5.2 Invariant Data & Kendala Penting

| # | Invariant | Dimana | Keterangan |
|---|---|---|---|
| I-1 | Kombinasi stok unik | `product_stocks` | UNIQUE `(warehouse_store_id, product_id, rack_shelf_id)` |
| I-2 | Saldo harian unik | `daily_stock_balances` | UNIQUE `(store_id, product_id, balance_date)` |
| I-3 | Saldo bulanan unik | `monthly_stock_balances` | UNIQUE `(store_id, product_id, period_year, period_month)` |
| I-4 | Satu penutupan per toko/tanggal | `daily_closings` | UNIQUE `(store_id, closing_date)` |
| I-5 | Satu penutupan bulanan per toko/period | `monthly_closings` | UNIQUE `(store_id, period_year, period_month)` |
| I-6 | Anti double-submit | `transactions` / `goods_receipts` / `purchase_returns` / `sales_returns` | UNIQUE `idempotency_key` |
| I-7 | Kode unik bisnis | dokumen `transaction_no`, `po_no`, `receipt_no`, `*_no`, `movement_no`, `opname_no` | UNIQUE per tabel |
| I-8 | Satuan layanan unik | `users.username`, `products.sku`/`barcode`/`code`, `customers.phone`, `categories.name`, `units.code`, `roles.name` | UNIQUE |
| I-9 | Stok non-negatif | `product_stocks.stock_qty ≥ 0` | **Halaman aplikasi** — belum ada CHECK di DB (lihat INT-04) |
| I-10 | Asal ≠ tujuan muation | `stock_movements` | **Belum ada** penegakan formal (lihat REL-04) |

---

## 6. Rekonsiliasi: Skema Runtime vs SQL Legacy

File `skema_database_mysql_pos_inventory.sql` (31 tabel) adalah **desain terdahulu**. Arah resmi: **file SQL legacy akan diperbarui/digenerate ulang agar sinkron dengan skema runtime** (`models.py`). Perbedaan yang perlu diketahui:

### 6.1 Tabel yang Hanya Ada di Legacy (9)

| Tabel Legacy | Nasib di Runtime | Keterangan |
|---|---|---|
| `product_locations` | ❌ digantikan | Stok lokasi kini `product_stocks.rack_shelf_id` (nullable = stok umum gudang) |
| `display_replenishment_requests` / `_items` | ❌ dihapus | Replenish gudang→rak kini direpresentasikan `stock_movements (DISPLAY_LOAD)` |
| `inventory_logs` | ❌ digantikan | Menjadi `stock_movements` (ledger baku) |
| `promotion_items` | ❌ dihapus | Target promo inline di `promotions.product_id/category_id/reward_product_id` |
| `price_tags_queue` | ✏️ → `price_tag_queues` | Konsep sama, nama tabel diperbarui |
| `supplier_returns` / `_details` | ✏️ → `purchase_returns` / `purchase_return_details` | Konsep sama, nama diperbarui |
| `daily_closing_shifts` | ❌ dihapus | **Menghilangkan penjejak relasi shift↔hari** — gap, lihat REL-02 |

### 6.2 Tabel yang Hanya Ada di Runtime (17)

`pos_terminals`, `stock_opname_sessions`, `stock_opname_items`, `stock_opname_revisions`, `stock_movements`, `price_tag_queues`, `daily_stock_balances`, `monthly_stock_balances`, `monthly_closings`, `purchase_requests`, `purchase_request_details`, `purchase_returns`, `purchase_return_details`, `accounts_payable`, `payable_installments`, `accounts_receivable`, `receivable_installments`.

### 6.3 Perbedaan Kolom Penting (Legacy → Runtime)

| Objek | Legacy | Runtime | Catatan |
|---|---|---|---|
| `categories` | `parent_id` (hierarkis) | flat | Kategori bertingkat belum didukung |
| `products.unit` | `base_unit_id` | `unit_id` (+ kolom varchar `unit`) | Kolom `unit` redundan terhadap `unit_id` (REL-05) |
| `products` | tanpa `rack_id`, `supplier_id` | + `rack_id`, `supplier_id`, parameter stok & forecasting | Ditambah bertahap via migrasi |
| `goods_receipts` | `target_warehouse_id` | `store_id` | Normalisasi penamaan |
| `sales_return_details` | **`transaction_detail_id` (FK)** | **hilang** | Gap integritas retur per-item → INT-03 |
| `transactions` | `daily_closing_id` (FK) | `daily_closing_id` (FK) | Tetap ada |

---

## 7. Saran Perbaikan Skema (Design Review)

> Diasumsikan: master data memakai *soft-delete* (`is_active`); dokumen bisnis bersifat *append-only* (dilarang dihapus keras).

### A. Integritas & Konsistensi

| ID | Saran | Prioritas | Manfaat |
|---|---|---|---|
| **INT-01** | Jadikan **satu sumber kebenaran skema**: perbarui/regenerate `skema_database_mysql_pos_inventory.sql` agar identik dengan `models.py` (mis. output dari `Base.metadata` atau Alembic autogenerate) | 🔴 Tinggi | Menghapus dua-sumber yang saling bertentangan (Bab 6) |
| **INT-02** | Adopsi **framework migrasi (Alembic)** menggantikan `ensure_schema_migrations()` yang berupa rangkaian `try/except ALTER` | 🟡 Sedang | Migrasi terdokumentasi, revert-able, race-safe multi-instance |
| **INT-03** | Kembalikan **`sales_return_details.transaction_detail_id`** (FK ke `transaction_details`) agar retur dapat diverifikasi *per-item* (qty retur ≤ qty terjual) | 🔴 Tinggi | Akurasi refund, mengurangi manipulasi |
| **INT-04** | Tambahkan **CHECK constraint di DB** (MySQL 8.0.16+): `product_stocks.stock_qty >= 0`, `stock_movements.qty > 0`, enum terverifikasi | 🟡 Sedang | Pertahanan berlapis di atas validasi aplikasi (zero negative stock) |
| **INT-05** | Tegaskan kebijakan **ON DELETE** (mis. `categories/units/suppliers/racks` → produk `SET NULL`/soft-delete) agar hapus master tidak gagal FK | 🔴 Tinggi | Operasional admin yang mulus |
| **INT-06** | Terapkan **soft-delete konsisten** (`is_active` + `deleted_at`) untuk master yang direferensikan dokumen historis | 🟡 Sedang | Riwayat tidak terputus |

### B. Relasi & Normalisasi

| ID | Saran | Prioritas | Manfaat |
|---|---|---|---|
| **REL-01** | Tambah tabel **`transaction_payments`** (1 transaksi → N bayar: tunai+QRIS+EDC campuran), ganti paradigma 1-metode-per-transaksi | 🔴 Tinggi | Mendukung pembayaran campuran yang umum di ritel |
| **REL-02** | Tambah **`shift_logs.daily_closing_id`** (FK) untuk menjejaki shift↔hari (pulihkan peran `daily_closing_shifts` legacy) | 🟡 Sedang | Rekonsiliasi shift tanpa transaksi & audit lengkap |
| **REL-03** | `customers.phone` UNIQUE — pertahankan sebagai identitas member; siapkan relasi kontak tambahan bila 1 pelanggan punya >1 nomor | 🟢 Rendah | Kebutuhan nyata toko ritel |
| **REL-04** | Tegakkan **`from ≠ to`** untuk transfer (`CHECK` + validasi aplikasi) saat kolom `to_*` terisi | 🟢 Rendah | Hindari mutasi tak konsisten |
| **REL-05** | **Satu sumber satuan**: hapus kolom redundan `products.unit` (varchar) → andalkan `unit_id` (atau tambah tabel `unit_conversions`) | 🟡 Sedang | Konsistensi & dukungan satuan konversi |
| **REL-06** | Pertimbangkan **`products_pvp` / price list** bila harga bervariasi antar cabang (saat ini `sell_price` global) | 🟢 Rendah | Dukungan multi-store harga lokal |

### C. Performa & Skalabilitas

| ID | Saran | Prioritas | Manfaat |
|---|---|---|---|
| **PERF-01** | **Range partition** `transactions` & `transaction_details` per bulan (`created_at`) untuk toko volume tinggi | 🟡 Sedang | Retensi & query penutupan lebih cepat |
| **PERF-02** | **Covering index** pada `daily_stock_balances`/`monthly_stock_balances` `(store_id, product_id, balance_date/period)` untuk laporan | 🟢 Rendah | Hindari *filesort* / lookup produk |
| **PERF-03** | **Arsip periodik** (EOD-locked) ke tabel history/dataset terpisah untuk data > 2–3 tahun | 🟢 Rendah | Menjaga ukuran & kecepatan tabel transaksi |

### D. Audit & Rantai Data

| ID | Saran | Prioritas | Manfaat |
|---|---|---|---|
| **AUD-01** | Buat tabel **`price_history`** (`product_id`, `effective_date`, `type` HPP/JUAL, `old/new_price`, `by`) | 🟡 Sedang | Riwayat harga; saat ini hanya tersimpan `price_tag_queues` (label) |
| **AUD-02** | Standarkan **`created_by` / `updated_by` / `created_at` / `updated_at`** di seluruh tabel (banyak tabel belum lengkap) | 🟡 Sedang | Audit penuh |
| **AUD-03** | Tambah **scope `store_id`** pada `price_tag_queues` | 🟡 Sedang | Kebijakan label harga per cabang |
| **AUD-04** | Tabel **`unit_conversions`** (`product_id`, `from_unit`, `to_unit`, `factor`) untuk jual satuan besar/kecil | 🟢 Rendah | Fleksibilitas kasir (lusin/dus/pcs) |

### E. Offline Sync (Dua Arah)

| ID | Saran | Prioritas | Manfaat |
|---|---|---|---|
| **OFF-01** | Tambah **`public_id` (UUID)** + **`updated_at` + `deleted` (soft)** di setiap baris yang disinkronkan; pakai *Last-Write-Wins/LWM* untuk konflik | 🟡 Sedang (kritikal bila multi-node) | Resolusi konflik sinkron dua arah yang benar; saat ini hanya `is_synced` |
| **OFF-02** | Pisahkan kolom **authoritative (server)** vs **local (station)** untuk mengurangi tabrakan saat merge | 🟢 Rendah | Stabilitas operasi offline |

### F. Keamanan

| ID | Saran | Prioritas | Manfaat |
|---|---|---|---|
| **SEC-01** | **Enkripsi/kelola kredensial DB** di `station_config.json` (saat ini `db_password` plaintext); mis. DPAPI Windows atau OS credential store | 🔴 Tinggi | Kredensial tidak bocor via file sharing/repo |
| **SEC-02** | Proteksi opsional menu **lisensi/aktivasi** dengan RBAC (Admin/SuperAdmin) | 🟢 Rendah | Mencegah aktivasi ulang oleh operator |

---

## 8. Contoh DDL Perbaikan (Terpilih)

Prioritas eksekusi disarankan: INT-01 → INT-03 → REL-01 → SEC-01 → INT-05.

### 8.1 Kembalikan jejak retur per-item (INT-03)

```sql
ALTER TABLE sales_return_details
  ADD COLUMN transaction_detail_id INT NULL,
  ADD CONSTRAINT fk_srd_td FOREIGN KEY (transaction_detail_id)
      REFERENCES transaction_details (id) ON DELETE SET NULL;
CREATE INDEX idx_srd_td ON sales_return_details (transaction_detail_id);
```

### 8.2 Multi-metode pembayaran (REL-01)

```sql
CREATE TABLE transaction_payments (
  id            INT AUTO_INCREMENT PRIMARY KEY,
  transaction_id INT NOT NULL,
  payment_method ENUM('CASH','QRIS','DEBIT','CREDIT') NOT NULL,
  amount        DECIMAL(15,2) NOT NULL,
  reference_no  VARCHAR(100) NULL,          -- nomor ref EDC / QRIS / bank
  created_at    DATETIME DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT fk_tp_trx FOREIGN KEY (transaction_id) REFERENCES transactions (id) ON DELETE CASCADE,
  CONSTRAINT chk_tp_amount CHECK (amount > 0)
);
-- Migrasi data: sisipkan 1 baris per transaksi dari transactions(payment_method, pay_amount).
CREATE INDEX idx_tp_trx ON transaction_payments (transaction_id);
```

### 8.3 Jejaki shift dalam penutupan hari (REL-02)

```sql
ALTER TABLE shift_logs
  ADD COLUMN daily_closing_id INT NULL,
  ADD CONSTRAINT fk_shift_closing FOREIGN KEY (daily_closing_id)
      REFERENCES daily_closings (id) ON DELETE SET NULL;
CREATE INDEX idx_shift_closing ON shift_logs (daily_closing_id, store_id);
```

### 8.4 Mengunci stok non-negatif di DB (INT-04)

```sql
ALTER TABLE product_stocks
  ADD CONSTRAINT chk_stock_nonneg CHECK (stock_qty >= 0);
-- Catatan: MySQL < 8.0.16 hanya memvalidasi sintaks; gunakan MySQL 8.0.16+ / MariaDB 10.2+.
```

### 8.5 Riwayat harga produk (AUD-01)

```sql
CREATE TABLE price_history (
  id            INT AUTO_INCREMENT PRIMARY KEY,
  product_id    INT NOT NULL,
  price_type    ENUM('BUY','SELL') NOT NULL,        -- HPP vs harga jual
  old_price     DECIMAL(15,2) NULL,
  new_price     DECIMAL(15,2) NOT NULL,
  reason        VARCHAR(60) NULL,                    -- PROMO | ADJUST | MIGRASI
  created_by    INT NULL,
  created_at    DATETIME DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT fk_ph_product FOREIGN KEY (product_id) REFERENCES products (id),
  CONSTRAINT fk_ph_user    FOREIGN KEY (created_by) REFERENCES users (id) ON DELETE SET NULL
);
CREATE INDEX idx_ph_product_date ON price_history (product_id, created_at DESC);
```

### 8.6 Konversi satuan (AUD-04)

```sql
CREATE TABLE unit_conversions (
  id         INT AUTO_INCREMENT PRIMARY KEY,
  product_id INT NOT NULL,
  from_unit  VARCHAR(30) NOT NULL,
  to_unit    VARCHAR(30) NOT NULL,
  factor     DECIMAL(18,6) NOT NULL,               -- 1 from_unit = factor to_unit
  CONSTRAINT fk_uc_product FOREIGN KEY (product_id) REFERENCES products (id),
  CONSTRAINT uq_uc UNIQUE (product_id, from_unit, to_unit),
  CONSTRAINT chk_uc_factor CHECK (factor > 0)
);
```

---

## 9. Roadmap Prioritas & Estimasi

| Prioritas | Item | Area | Estimasi | Catatan |
|---|---|---|---|---|
| ✅ Selesai | INT-01 (satu sumber skema) | Integritas | Selesai | `app/models.py` disinkronkan ke DDL & ERD 43 tabel |
| 🔴 Tinggi | INT-03 (retur per-item) | Integritas | 2–3 hari | DDL + refactor return flow + migrasi data |
| 🔴 Tinggi | REL-01 (multi-payment) | Relasi | 3–5 hari | DDL + checkout + dialog bayar + laporan |
| ✅ Selesai | SEC-01 (enkripsi kredensial config) | Keamanan | Selesai | Terenkripsi via `station_secrets.enc` (AES/Fernet) |
| 🔴 Tinggi | INT-05 (kebijakan ON DELETE) | Integritas | 2–3 hari | Soft-delete + FK pada skema baru |
| 🟡 Sedang | INT-02 (Alembic) | Integritas | 3–5 hari | Setup baseline + workflow tim |
| 🟡 Sedang | INT-04 (CHECK constraints) | Integritas | 1 hari | DDL + uji |
| 🟡 Sedang | REL-02 (shift↔penutupan) | Relasi | 1–2 hari | DDL + EOD flow |
| 🟡 Sedang | REL-05 (sumber satuan tunggal) | Relasi | 1–2 hari | Migrasi + pembersihan kolom redundan |
| 🟡 Sedang | AUD-01 (price_history) | Audit | 2–3 hari | DDL + hook harga |
| 🟡 Sedang | AUD-02 (audit kolom standar) | Audit | 2–4 hari | Migrasi lintas tabel |
| 🟡 Sedang | AUD-03 (scope toko price_tag) | Audit | 1 hari | DDL + view |
| 🟡 Sedang | PERF-01 (partition transaksi) | Performa | 3–5 hari | Rancang + uji beban |
| 🟡 Sedang | OFF-01 (UUID + LWM) | Offline sync | 4–7 hari | Prioritas bila multi-node |
| 🟢 Rendah | REL-03 / REL-04 / REL-06 / PERF-02 / PERF-03 / AUD-04 / OFF-02 / SEC-02 | Lintas | sesuai rekrut | Backlog tambahan |

**Urutan yang disarankan dalam satu sprint fokus skema:**
INT-01 → INT-03 → REL-01 → SEC-01 → INT-05 → INT-02 (Alembic menahan seluruhnya untuk rilis berikutnya).

---
