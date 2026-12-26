# ERD — Entity Relationship Diagram & Referensi Skema TOKOKU

| | |
|---|---|
| **Nama Produk** | TOKOKU — Enterprise Retail POS & Inventory Desktop System |
| **Versi Dokumen** | 3.0 (disinkronkan dengan kode aktual) |
| **Tanggal Audit** | 2026-12-27 |
| **Single Source of Truth** | `app/models.py` (SQLAlchemy 2.x) + `app/migrations.py` (**274** `MigrationStep`, `MIG-001` s/d `MIG-253-REPORT-COMPOSITE-INDEXES`) |
| **Jumlah Tabel ORM** | **62 tabel** |
| **Database Utama** | MySQL 8.0+ / MariaDB 10.4+ (`pos_inventory_db`, InnoDB, `utf8mb4`) |
| **Database Offline** | SQLite mirror lokal (`tokoku.db`) |

---

## 1. Ringkasan Skema Aktual

Dokumen ini memetakan seluruh **62 tabel ORM** aktual di `app/models.py`. Skema runtime dibentuk lewat `Base.metadata.create_all()` dan disempurnakan secara idempoten oleh `ensure_schema_migrations()` (`app/migrations.py`, plus `ensure_orm_columns_exist()`).

| Aspek | Nilai Aktual |
|---|---|
| Total tabel ORM | **62** |
| Tabel `idempotency_key` unik | **6** (`transactions`, `purchase_requests`, `purchase_orders`, `goods_receipts`, `purchase_returns`, `sales_returns`) |
| Tipe nominal uang | `Numeric(15, 2)` (HPP per unit: `Numeric(15, 4)`) |
| Tipe kuantitas transaksi/retur | `Numeric(12, 3)` (mendukung satuan desimal seperti KG/LTR) |
| Konvensi Primary Key | `id` (`Integer` auto-increment; `BigInteger` pada `audit_logs` & `telegram_audit_logs`) |
| Status sinkronisasi offline | `is_synced` pada tabel operasional offline (`transactions`, `shift_logs`, `daily_closings`, dll.) |

### Pengelompokan 11 Modul (62 Tabel)

1. **Otentikasi, Organisasi & Terminal (4)**: `roles`, `warehouses_stores`, `users`, `pos_terminals`
2. **Katalog Produk, Planogram & Promosi (8)**: `categories`, `category_audit_logs`, `units`, `racks_shelves`, `products`, `product_price_histories`, `promotions`, `price_tag_queues`
3. **Mitra: Supplier & Pelanggan (5)**: `suppliers`, `supplier_audit_logs`, `customers`, `customer_point_mutations`, `customer_audit_logs`
4. **Inventori, Mutasi & HPP (5)**: `product_stocks`, `product_avg_costs`, `stock_movements`, `daily_stock_balances`, `monthly_stock_balances`
5. **Stock Opname / KKSO (3)**: `stock_opname_sessions`, `stock_opname_items`, `stock_opname_revisions`
6. **POS Kasir, Split Bill, Shift & Tutup Buku (7)**: `shift_logs`, `cash_movements`, `transactions`, `transaction_details`, `transaction_payments`, `daily_closings`, `monthly_closings`
7. **Pengadaan / Procurement (6)**: `purchase_requests`, `purchase_request_details`, `purchase_orders`, `purchase_order_details`, `goods_receipts`, `goods_receipt_details`
8. **Retur Pembelian & Penjualan (4)**: `purchase_returns`, `purchase_return_details`, `sales_returns`, `sales_return_details`
9. **Akuntansi, GL, AP/AR & Aktiva Tetap (10)**: `accounts`, `journal_entries`, `journal_lines`, `accounts_payable`, `payable_installments`, `accounts_receivable`, `receivable_installments`, `fixed_assets`, `fixed_asset_opname_sessions`, `fixed_asset_opname_items`
10. **SDM, Absensi, Jadwal, Cuti & Lembur (4)**: `employee_attendances`, `employee_leaves`, `employee_overtimes`, `employee_schedules`
11. **Bot Telegram, Audit Sistem & Target Penjualan (6)**: `telegram_bot_config`, `telegram_bindings`, `telegram_pairing_codes`, `telegram_audit_logs`, `audit_logs`, `sales_targets`

*(Total: 4+8+5+5+3+7+6+4+10+4+6 = **62 tabel**)*

---

## 2. Diagram ERD per Domain

### 2.1 Organisasi, Master Katalog, Mitra & Promosi

```mermaid
erDiagram
    ROLES ||--o{ USERS : role_id
    WAREHOUSES_STORES ||--o{ USERS : warehouse_store_id
    WAREHOUSES_STORES ||--o{ RACKS_SHELVES : warehouse_store_id
    WAREHOUSES_STORES ||--o{ POS_TERMINALS : store_id
    CATEGORIES ||--o{ CATEGORY_AUDIT_LOGS : category_id
    USERS ||--o{ CATEGORY_AUDIT_LOGS : user_id
    CATEGORIES ||--o{ PRODUCTS : category_id
    UNITS ||--o{ PRODUCTS : unit_id
    RACKS_SHELVES o|--o{ PRODUCTS : rack_id
    SUPPLIERS o|--o{ PRODUCTS : supplier_id
    SUPPLIERS ||--o{ SUPPLIER_AUDIT_LOGS : supplier_id
    USERS ||--o{ SUPPLIER_AUDIT_LOGS : user_id
    PRODUCTS ||--o{ PRODUCT_PRICE_HISTORIES : product_id
    USERS o|--o{ PRODUCT_PRICE_HISTORIES : user_id
    PRODUCTS o|--o{ PROMOTIONS : product_id
    CATEGORIES o|--o{ PROMOTIONS : category_id
    PRODUCTS o|--o{ PROMOTIONS : reward_product_id
    WAREHOUSES_STORES ||--o{ PRICE_TAG_QUEUES : store_id
    PRODUCTS ||--o{ PRICE_TAG_QUEUES : product_id
    CUSTOMERS ||--o{ CUSTOMER_POINT_MUTATIONS : customer_id
    CUSTOMERS ||--o{ CUSTOMER_AUDIT_LOGS : customer_id
    TRANSACTIONS o|--o{ CUSTOMER_POINT_MUTATIONS : transaction_id
```

### 2.2 Inventori, HPP Rata-Rata & KKSO

```mermaid
erDiagram
    WAREHOUSES_STORES ||--o{ PRODUCT_STOCKS : warehouse_store_id
    PRODUCTS ||--o{ PRODUCT_STOCKS : product_id
    RACKS_SHELVES o|--o{ PRODUCT_STOCKS : rack_shelf_id
    WAREHOUSES_STORES ||--o{ PRODUCT_AVG_COSTS : store_id
    PRODUCTS ||--o{ PRODUCT_AVG_COSTS : product_id
    PRODUCTS ||--o{ STOCK_MOVEMENTS : product_id
    WAREHOUSES_STORES o|--o{ STOCK_MOVEMENTS : "from/to_store_id"
    RACKS_SHELVES o|--o{ STOCK_MOVEMENTS : "from/to_rack_id"
    WAREHOUSES_STORES ||--o{ DAILY_STOCK_BALANCES : store_id
    PRODUCTS ||--o{ DAILY_STOCK_BALANCES : product_id
    WAREHOUSES_STORES ||--o{ MONTHLY_STOCK_BALANCES : store_id
    PRODUCTS ||--o{ MONTHLY_STOCK_BALANCES : product_id
    WAREHOUSES_STORES ||--o{ STOCK_OPNAME_SESSIONS : store_id
    RACKS_SHELVES o|--o{ STOCK_OPNAME_SESSIONS : target_rack_id
    CATEGORIES o|--o{ STOCK_OPNAME_SESSIONS : target_category_id
    STOCK_OPNAME_SESSIONS ||--o{ STOCK_OPNAME_ITEMS : session_id
    PRODUCTS ||--o{ STOCK_OPNAME_ITEMS : product_id
    STOCK_OPNAME_SESSIONS ||--o{ STOCK_OPNAME_REVISIONS : session_id
    STOCK_OPNAME_ITEMS ||--o{ STOCK_OPNAME_REVISIONS : item_id
    PRODUCTS ||--o{ STOCK_OPNAME_REVISIONS : product_id
```

### 2.3 POS, Split Payment, Shift, Retur Jual & Tutup Buku

```mermaid
erDiagram
    WAREHOUSES_STORES ||--o{ SHIFT_LOGS : store_id
    USERS ||--o{ SHIFT_LOGS : "user_id / reconciled_by"
    SHIFT_LOGS ||--o{ CASH_MOVEMENTS : shift_id
    SHIFT_LOGS ||--o{ TRANSACTIONS : shift_id
    DAILY_CLOSINGS o|--o{ TRANSACTIONS : daily_closing_id
    MONTHLY_CLOSINGS o|--o{ DAILY_CLOSINGS : monthly_closing_id
    CUSTOMERS o|--o{ TRANSACTIONS : customer_id
    TRANSACTIONS ||--o{ TRANSACTION_DETAILS : transaction_id
    PRODUCTS ||--o{ TRANSACTION_DETAILS : product_id
    PROMOTIONS o|--o{ TRANSACTION_DETAILS : promotion_id
    TRANSACTIONS ||--o{ TRANSACTION_PAYMENTS : transaction_id
    TRANSACTIONS o|--o{ SALES_RETURNS : transaction_id
    SHIFT_LOGS o|--o{ SALES_RETURNS : shift_id
    SALES_RETURNS ||--o{ SALES_RETURN_DETAILS : return_id
    PRODUCTS ||--o{ SALES_RETURN_DETAILS : product_id
```

### 2.4 Procurement (PR → PO → BPB → Retur Beli)

```mermaid
erDiagram
    SUPPLIERS ||--o{ PURCHASE_REQUESTS : supplier_id
    PURCHASE_REQUESTS ||--o{ PURCHASE_REQUEST_DETAILS : request_id
    PURCHASE_REQUESTS o|--o{ PURCHASE_ORDERS : request_id
    SUPPLIERS ||--o{ PURCHASE_ORDERS : supplier_id
    PURCHASE_ORDERS ||--o{ PURCHASE_ORDER_DETAILS : po_id
    PURCHASE_ORDERS o|--o{ GOODS_RECEIPTS : po_id
    GOODS_RECEIPTS ||--o{ GOODS_RECEIPT_DETAILS : receipt_id
    GOODS_RECEIPTS o|--o{ PURCHASE_RETURNS : receipt_id
    PURCHASE_ORDERS o|--o{ PURCHASE_RETURNS : po_id
    PURCHASE_RETURNS ||--o{ PURCHASE_RETURN_DETAILS : return_id
```

### 2.5 Akuntansi (GL, AP/AR) & Aktiva Tetap

```mermaid
erDiagram
    DAILY_CLOSINGS o|--o{ JOURNAL_ENTRIES : daily_closing_id
    JOURNAL_ENTRIES ||--o{ JOURNAL_LINES : journal_entry_id
    ACCOUNTS ||--o{ JOURNAL_LINES : account_id
    SUPPLIERS ||--o{ ACCOUNTS_PAYABLE : supplier_id
    PURCHASE_ORDERS o|--o{ ACCOUNTS_PAYABLE : purchase_order_id
    GOODS_RECEIPTS o|--o{ ACCOUNTS_PAYABLE : goods_receipt_id
    ACCOUNTS_PAYABLE ||--o{ PAYABLE_INSTALLMENTS : payable_id
    SHIFT_LOGS o|--o{ PAYABLE_INSTALLMENTS : shift_id
    CUSTOMERS ||--o{ ACCOUNTS_RECEIVABLE : customer_id
    TRANSACTIONS o|--o{ ACCOUNTS_RECEIVABLE : transaction_id
    ACCOUNTS_RECEIVABLE ||--o{ RECEIVABLE_INSTALLMENTS : receivable_id
    SHIFT_LOGS o|--o{ RECEIVABLE_INSTALLMENTS : shift_id
    WAREHOUSES_STORES ||--o{ FIXED_ASSETS : store_id
    SUPPLIERS o|--o{ FIXED_ASSETS : supplier_id
    FIXED_ASSETS ||--o{ FIXED_ASSET_OPNAME_ITEMS : asset_id
    FIXED_ASSET_OPNAME_SESSIONS ||--o{ FIXED_ASSET_OPNAME_ITEMS : session_id
```

### 2.6 SDM/HRIS, Bot Telegram, Audit & Target Penjualan

```mermaid
erDiagram
    WAREHOUSES_STORES ||--o{ EMPLOYEE_ATTENDANCES : store_id
    USERS ||--o{ EMPLOYEE_ATTENDANCES : user_id
    WAREHOUSES_STORES ||--o{ EMPLOYEE_LEAVES : store_id
    USERS ||--o{ EMPLOYEE_LEAVES : "user_id / approved_by / created_by"
    WAREHOUSES_STORES ||--o{ EMPLOYEE_OVERTIMES : store_id
    USERS ||--o{ EMPLOYEE_OVERTIMES : "user_id / approved_by / created_by"
    WAREHOUSES_STORES ||--o{ EMPLOYEE_SCHEDULES : store_id
    USERS ||--o{ EMPLOYEE_SCHEDULES : user_id
    EMPLOYEE_LEAVES o|--o{ EMPLOYEE_SCHEDULES : leave_id
    USERS ||--o{ TELEGRAM_BINDINGS : user_id
    USERS ||--o{ TELEGRAM_PAIRING_CODES : "user_id / created_by"
    USERS o|--o{ TELEGRAM_AUDIT_LOGS : user_id
    USERS o|--o{ AUDIT_LOGS : user_id
    WAREHOUSES_STORES o|--o{ AUDIT_LOGS : store_id
    WAREHOUSES_STORES ||--o{ SALES_TARGETS : store_id
    USERS o|--o{ SALES_TARGETS : updated_by
```

---

## 3. Kamus Lengkap 62 Tabel (`app/models.py`)

| # | Tabel | Kolom | PK | Foreign Keys | Unique Constraints |
|---|---|---:|---|---|---|
| 1 | `accounts` | 11 | `id` | — | `code` |
| 2 | `accounts_payable` | 18 | `id` | `created_by→users`, `goods_receipt_id→goods_receipts`, `purchase_order_id→purchase_orders`, `store_id→warehouses_stores`, `supplier_id→suppliers` | `payable_no` |
| 3 | `accounts_receivable` | 19 | `id` | `created_by→users`, `customer_id→customers`, `store_id→warehouses_stores`, `transaction_id→transactions` | `receivable_no` |
| 4 | `audit_logs` | 9 | `id` (BIGINT) | `store_id→warehouses_stores`, `user_id→users` | — |
| 5 | `cash_movements` | 11 | `id` | `created_by→users`, `shift_id→shift_logs` | `voucher_no` |
| 6 | `categories` | 5 | `id` | — | `name` |
| 7 | `category_audit_logs` | 8 | `id` | `category_id→categories`, `user_id→users` | — |
| 8 | `customer_audit_logs` | 8 | `id` | `customer_id→customers`, `user_id→users` | — |
| 9 | `customer_point_mutations` | 9 | `id` | `customer_id→customers`, `transaction_id→transactions`, `user_id→users` | — |
| 10 | `customers` | 25 | `id` | — | `code`, `phone` |
| 11 | `daily_closings` | 28 | `id` | `closed_by→users`, `monthly_closing_id→monthly_closings`, `store_id→warehouses_stores` | `(store_id, closing_date)`, `closing_no` |
| 12 | `daily_stock_balances` | 23 | `id` | `product_id→products`, `store_id→warehouses_stores` | `(store_id, product_id, balance_date)` |
| 13 | `employee_attendances` | 13 | `id` | `store_id→warehouses_stores`, `user_id→users` | `(user_id, attendance_date)` |
| 14 | `employee_leaves` | 16 | `id` | `approved_by→users`, `created_by→users`, `store_id→warehouses_stores`, `user_id→users` | — |
| 15 | `employee_overtimes` | 15 | `id` | `approved_by→users`, `created_by→users`, `store_id→warehouses_stores`, `user_id→users` | — |
| 16 | `employee_schedules` | 12 | `id` | `leave_id→employee_leaves`, `store_id→warehouses_stores`, `user_id→users` | `(user_id, schedule_date)` |
| 17 | `fixed_asset_opname_items` | 12 | `id` | `asset_id→fixed_assets`, `session_id→fixed_asset_opname_sessions` | `(session_id, asset_id)` |
| 18 | `fixed_asset_opname_sessions` | 11 | `id` | `created_by→users`, `finalized_by→users`, `store_id→warehouses_stores` | `opname_no` |
| 19 | `fixed_assets` | 29 | `id` | `created_by→users`, `store_id→warehouses_stores`, `supplier_id→suppliers` | `asset_code` |
| 20 | `goods_receipt_details` | 11 | `id` | `product_id→products`, `rack_shelf_id→racks_shelves`, `receipt_id→goods_receipts` | — |
| 21 | `goods_receipts` | 17 | `id` | `po_id→purchase_orders`, `store_id→warehouses_stores`, `supplier_id→suppliers`, `user_id→users` | `idempotency_key`, `receipt_no` |
| 22 | `journal_entries` | 16 | `id` | `created_by→users`, `daily_closing_id→daily_closings`, `store_id→warehouses_stores` | `(store_id, source_type, source_ref)`, `entry_no` |
| 23 | `journal_lines` | 7 | `id` | `account_id→accounts`, `journal_entry_id→journal_entries`, `store_id→warehouses_stores` | — |
| 24 | `monthly_closings` | 25 | `id` | `closed_by→users`, `store_id→warehouses_stores` | `(store_id, period_year, period_month)`, `closing_no` |
| 25 | `monthly_stock_balances` | 25 | `id` | `closed_by→users`, `product_id→products`, `store_id→warehouses_stores` | `(store_id, product_id, period_year, period_month)` |
| 26 | `payable_installments` | 14 | `id` | `created_by→users`, `payable_id→accounts_payable`, `shift_id→shift_logs` | `installment_no` |
| 27 | `pos_terminals` | 15 | `id` | `store_id→warehouses_stores` | `code` |
| 28 | `price_tag_queues` | 9 | `id` | `created_by→users`, `product_id→products`, `store_id→warehouses_stores` | — |
| 29 | `product_avg_costs` | 7 | `id` | `product_id→products`, `store_id→warehouses_stores` | `(store_id, product_id)` |
| 30 | `product_price_histories` | 9 | `id` | `product_id→products`, `user_id→users` | — |
| 31 | `product_stocks` | 6 | `id` | `product_id→products`, `rack_shelf_id→racks_shelves`, `warehouse_store_id→warehouses_stores` | `(warehouse_store_id, product_id, rack_shelf_id)` |
| 32 | `products` | 33 | `id` | `category_id→categories`, `rack_id→racks_shelves`, `supplier_id→suppliers`, `unit_id→units` | `barcode`, `code`, `sku` |
| 33 | `promotions` | 21 | `id` | `category_id→categories`, `product_id→products`, `reward_product_id→products` | `code` |
| 34 | `purchase_order_details` | 8 | `id` | `po_id→purchase_orders`, `product_id→products` | — |
| 35 | `purchase_orders` | 21 | `id` | `request_id→purchase_requests`, `store_id→warehouses_stores`, `supplier_id→suppliers`, `user_id→users` | `idempotency_key`, `po_no` |
| 36 | `purchase_request_details` | 8 | `id` | `product_id→products`, `request_id→purchase_requests` | — |
| 37 | `purchase_requests` | 16 | `id` | `approver_id→users`, `requester_id→users`, `store_id→warehouses_stores`, `supplier_id→suppliers` | `idempotency_key`, `request_no` |
| 38 | `purchase_return_details` | 9 | `id` | `product_id→products`, `rack_shelf_id→racks_shelves`, `return_id→purchase_returns` | — |
| 39 | `purchase_returns` | 17 | `id` | `po_id→purchase_orders`, `receipt_id→goods_receipts`, `store_id→warehouses_stores`, `supplier_id→suppliers`, `user_id→users` | `idempotency_key`, `return_no` |
| 40 | `racks_shelves` | 6 | `id` | `warehouse_store_id→warehouses_stores` | `(warehouse_store_id, code)` |
| 41 | `receivable_installments` | 14 | `id` | `created_by→users`, `receivable_id→accounts_receivable`, `shift_id→shift_logs` | `installment_no` |
| 42 | `roles` | 6 | `id` | — | `name` |
| 43 | `sales_return_details` | 13 | `id` | `product_id→products`, `rack_shelf_id→racks_shelves`, `return_id→sales_returns` | — |
| 44 | `sales_returns` | 18 | `id` | `customer_id→customers`, `shift_id→shift_logs`, `store_id→warehouses_stores`, `transaction_id→transactions`, `user_id→users` | `idempotency_key`, `return_no` |
| 45 | `sales_targets` | 10 | `id` | `store_id→warehouses_stores`, `updated_by→users` | `(store_id, period_year, period_month)` |
| 46 | `shift_logs` | 24 | `id` | `reconciled_by→users`, `store_id→warehouses_stores`, `user_id→users` | — |
| 47 | `stock_movements` | 14 | `id` | `created_by→users`, `from_rack_id→racks_shelves`, `from_store_id→warehouses_stores`, `product_id→products`, `to_rack_id→racks_shelves`, `to_store_id→warehouses_stores` | `movement_no` |
| 48 | `stock_opname_items` | 28 | `id` | `product_id→products`, `session_id→stock_opname_sessions` | `(session_id, product_id)` |
| 49 | `stock_opname_revisions` | 17 | `id` | `item_id→stock_opname_items`, `product_id→products`, `revised_by→users`, `session_id→stock_opname_sessions` | — |
| 50 | `stock_opname_sessions` | 21 | `id` | `created_by→users`, `display_completed_by→users`, `finalized_by→users`, `store_id→warehouses_stores`, `target_category_id→categories`, `target_rack_id→racks_shelves`, `warehouse_completed_by→users` | `opname_no` |
| 51 | `supplier_audit_logs` | 8 | `id` | `supplier_id→suppliers`, `user_id→users` | — |
| 52 | `suppliers` | 20 | `id` | — | `code` |
| 53 | `telegram_audit_logs` | 8 | `id` (BIGINT) | `user_id→users` | — |
| 54 | `telegram_bindings` | 8 | `id` | `user_id→users` | `chat_id` |
| 55 | `telegram_bot_config` | 5 | `id` | — | — |
| 56 | `telegram_pairing_codes` | 8 | `id` | `created_by→users`, `user_id→users` | — |
| 57 | `transaction_details` | 16 | `id` | `product_id→products`, `promotion_id→promotions`, `rack_shelf_id→racks_shelves`, `transaction_id→transactions` | — |
| 58 | `transaction_payments` | 7 | `id` | `transaction_id→transactions` | — |
| 59 | `transactions` | 23 | `id` | `customer_id→customers`, `daily_closing_id→daily_closings`, `shift_id→shift_logs`, `store_id→warehouses_stores`, `user_id→users` | `idempotency_key`, `transaction_no` |
| 60 | `units` | 7 | `id` | — | `code` |
| 61 | `users` | 17 | `id` | `role_id→roles`, `warehouse_store_id→warehouses_stores` | `nik`, `username` |
| 62 | `warehouses_stores` | 12 | `id` | — | `code` |

---

## 4. Enum Aktual (`app/models.py`)

| Enum | Nilai |
|---|---|
| `AccountTypeEnum` | `ASET`, `KEWAJIBAN`, `EKUITAS`, `PENDAPATAN`, `BEBAN` |
| `NormalBalanceEnum` | `DEBIT`, `KREDIT` |
| `JournalEntryStatusEnum` | `POSTED`, `REVERSED` |
| `JournalSourceTypeEnum` | `EOD_SALES`, `PURCHASE_RECEIPT`, `PURCHASE_RETURN`, `SALES_RETURN`, `AP_PAYMENT`, `AR_PAYMENT`, `CASH_MOVEMENT`, `STOCK_OPNAME`, `OPENING_BALANCE`, `MANUAL_ADJUSTMENT`, `EOM_CLOSING` |
| `DebtStatusEnum` | `UNPAID`, `PARTIAL`, `PAID`, `CANCELLED` *(label UI: Belum Lunas / Sebagian / Lunas / Dibatalkan)* |
| `PaymentMethodEnum` | `CASH`, `QRIS`, `DEBIT`, `CREDIT`, `SPLIT`, `POINT`, `TRANSFER` |
| `PaymentTermEnum` | `CASH`, `TEMPO` |
| `StoreTypeEnum` | `STORE`, `WAREHOUSE` |
| `ShiftStatusEnum` | `OPEN`, `CLOSED`, `VERIFIED` |
| `CashMovementTypeEnum` / `CashMovementEnum` | `FLOAT_ADD`, `PAID_OUT`, `EXPENSE`, `OTHER_INCOME`, `CASH_DROP` |
| `ClosingStatusEnum` | `CLOSED`, `AUDITED`, `LOCKED` |
| `MovementTypeEnum` | `INITIAL_BALANCE`, `PURCHASE_RECEIPT`, `DISPLAY_LOAD`, `CASHIER_SALE`, `SALES_RETURN`, `SUPPLIER_RETURN`, `STOCK_OPNAME`, `DAMAGE_WRITE_OFF`, `INTER_STORE_TRANSFER` |
| `OpnameStatusEnum` / `StockOpnameStatusEnum` | `IN_PROGRESS`, `DRAFT_RECONCILED`, `FINALIZED`, `CANCELLED` |
| `OpnameTypeEnum` | `FULL_STORE`, `BY_RACK`, `BY_CATEGORY` |
| `PRStatusEnum` | `PENDING`, `APPROVED`, `REJECTED`, `CONVERTED_TO_PO` |
| `POStatusEnum` | `DRAFT`, `ORDERED`, `PARTIAL_RECEIVED`, `RECEIVED`, `CANCELLED` |
| `CustomerTierEnum` | `REGULAR`, `SILVER`, `GOLD`, `PLATINUM` |
| `PromotionTypeEnum` | `DIRECT_DISCOUNT`, `BUY_X_GET_Y`, `MIN_PURCHASE` |
| `PriceTagStatusEnum` | `PENDING`, `PRINTED` |
| `FixedAssetStatusEnum` | `ACTIVE`, `FULLY_DEPRECIATED`, `DISPOSED`, `DAMAGED`, `LOST`, `SOLD` |
| `AssetConditionEnum` | `UNCHECKED`, `FOUND_GOOD`, `FOUND_DAMAGED`, `MISSING` |
| `AssetOpnameStatusEnum` | `IN_PROGRESS`, `FINALIZED`, `CANCELLED` |
| `AttendanceStatusEnum` | `PRESENT`, `LATE`, `HALF_DAY`, `OVERTIME`, `LEAVE`, `PERMIT`, `SICK`, `ABSENT` |
| `LeaveTypeEnum` | `ANNUAL_LEAVE`, `PERMIT`, `SICK`, `SPECIAL_LEAVE` |
| `RequestStatusEnum` | `PENDING`, `APPROVED`, `REJECTED`, `CANCELLED` |

---

## 5. Kolom Kritis pada Tabel Utama

- **`products` (33)**: `id`, `category_id`, `unit_id`, `rack_id`, `supplier_id`, `code`, `sku`, `barcode`, `name`, `description`, `buy_price`, `sell_price`, `is_taxable`, `tier_silver_min_qty`, `tier_silver_price`, `tier_gold_min_qty`, `tier_gold_price`, `tier_platinum_min_qty`, `tier_platinum_price`, `unit`, `min_warehouse_stock`, `min_display_stock`, `max_warehouse_stock`, `max_display_stock`, `order_fraction`, `min_order_qty`, `lead_time_days`, `safety_stock_days`, `target_coverage_days`, `image_url`, `is_active`, `created_at`, `updated_at`.
- **`transactions` (23)**: `id`, `transaction_no`, `idempotency_key`, `shift_id`, `daily_closing_id`, `store_id`, `user_id`, `customer_id`, `customer_name`, `subtotal`, `discount_promo`, `tax`, `dpp`, `grand_total`, `payment_method`, `pay_amount`, `change_amount`, `points_earned`, `points_redeemed`, `status`, `reference_no`, `is_synced`, `created_at`.
- **`transaction_details` (16)**: `id`, `transaction_id`, `product_id`, `rack_shelf_id`, `qty` (`Numeric(12,3)`), `sell_price`, `discount_amount`, `subtotal`, `is_taxable`, `tax_rate`, `tax_base`, `tax_amount`, `unit_cost` (`Numeric(15,4)`), `line_cost`, `is_reward`, `promotion_id`.
- **`transaction_payments` (7)**: `id`, `transaction_id`, `payment_method`, `amount`, `pay_amount`, `reference_no`, `created_at`.
- **`sales_return_details` (13)**: `id`, `return_id`, `product_id`, `rack_shelf_id`, `return_qty` (`Numeric(12,3)`), `sell_price`, `subtotal`, `unit_cost` (`Numeric(15,4)`), `line_cost`, `tax_rate`, `tax_base`, `tax_amount`, `reason`.
- **`stock_opname_sessions` (21)**: `id`, `opname_no`, `store_id`, `opname_type`, `target_rack_id`, `target_category_id`, `status`, `warehouse_count_status`, `display_count_status`, `warehouse_completed_at`, `warehouse_completed_by`, `display_completed_at`, `display_completed_by`, `start_time`, `end_time`, `notes`, `created_by`, `finalized_by`, `session_token`, `created_at`, `updated_at`.
- **`fixed_assets` (29)**: `id`, `store_id`, `asset_code`, `name`, `brand`, `model_type`, `serial_no`, `location`, `category`, `acquisition_date`, `acquisition_cost`, `acquisition_source`, `supplier_id`, `purchase_ref`, `useful_life_months`, `salvage_value`, `depreciation_method`, `accumulated_depreciation`, `book_value`, `status`, `last_depreciation_date`, `disposal_type`, `disposal_date`, `disposal_proceeds`, `disposal_reason`, `notes`, `created_by`, `created_at`, `updated_at`.
- **`employee_attendances` (13)**, **`employee_leaves` (16)**, **`employee_overtimes` (15)**, **`employee_schedules` (12)**: lihat model ORM untuk detail penuh.
- **`telegram_bot_config` (5)**, **`telegram_bindings` (8)**, **`telegram_pairing_codes` (8)**, **`telegram_audit_logs` (8)**: konfigurasi token terenkripsi (`bot_token_enc`), pairing berbasis hash (`code_hash`), hak lihat HPP (`can_view_hpp`), dan audit command bot.

---

## 6. Invariant Data & Status Item Review Skema

### 6.1 Sudah Terimplementasi di Kode
- **`REL-01` (Multi-payment / Split Bill)**: terimplementasi lewat tabel `transaction_payments` & `PaymentMethodEnum.SPLIT`.
- **`AUD-01` (Riwayat harga produk)**: terimplementasi lewat `product_price_histories`.
- **`AUD-03` (Scope toko pada antrean price tag)**: `price_tag_queues.store_id` sudah aktif.
- **`SEC-01` (Enkripsi kredensial)**: `station_secrets.enc` (Fernet) dan `telegram_bot_config.bot_token_enc`.
- **Audit trail master & loyalitas**: `audit_logs`, `category_audit_logs`, `supplier_audit_logs`, `customer_audit_logs`, `customer_point_mutations`.
- **Idempotensi 6 tabel**: `transactions`, `purchase_requests`, `purchase_orders`, `goods_receipts`, `purchase_returns`, `sales_returns`.
- **Anti double-journal**: unique constraint `(store_id, source_type, source_ref)` pada `journal_entries`.

### 6.2 Gap Aktual yang Masih Ada di Kode
| ID | Gap | Status di `app/models.py` |
|---|---|---|
| **INT-01** | `skema_database_mysql_pos_inventory.sql` masih ada di root repo | Runtime memakai `app/models.py` + `app/migrations.py`; file SQL legacy bukan sumber kebenaran |
| **INT-03** | `sales_return_details.transaction_detail_id` | Belum ada kolom FK ke `transaction_details` |
| **REL-02** | `shift_logs.daily_closing_id` | Belum ada FK langsung ke `daily_closings` |
| **REL-05** | `products.unit` (varchar) vs `products.unit_id` (FK) | Masih berdampingan |
| **INT-02** | Migrasi berbasis `app/migrations.py` (`MigrationStep`) | Belum memakai Alembic; tetap idempoten & self-healing di MySQL/SQLite |
| **ACC-01** | `accounts.parent_code` | Kolom kode induk belum memiliki ForeignKey formal di SQLAlchemy metadata |
| **INT-04** | CHECK constraint non-negatif di level DB | Validasi stok non-negatif ditegakkan di service/lock layer |

---

*Catatan: untuk detail migrasi indeks performa, lihat `migrations/001_add_performance_indexes.sql`, `migrations/002_export_safety_indexes.sql`, dan `migrations/migrate_indexes.py`. Guard wajib: tabel `product_avg_costs` tidak boleh dimasukkan ke full-replace `master_models` di `app/sync_service.py`.*
