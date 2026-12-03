-- ============================================================================
-- SKEMA DATABASE MYSQL POS & INVENTORY (RETAIL STANDARD - MULTI SHIFT & EOD)
-- ============================================================================
-- Target Engine : MySQL 8.0+ (InnoDB)
-- Total Tabel   : 39 Tabel (Disinkronkan dari runtime app/models.py)
-- Fitur Utama   : Multi-Store, Planogram Rak, Shift Kasir (X-Report),
--                 Tutup Buku Harian & Bulanan (Z-Report), Pengadaan PO & BPB,
--                 Retur Pembelian & Penjualan, Akuntansi Hutang (AP) & Piutang (AR),
--                 Stock Opname Approval Multi-Tahap, Promotion Engine
-- ============================================================================

CREATE DATABASE IF NOT EXISTS pos_inventory_db DEFAULT CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
USE pos_inventory_db;

SET FOREIGN_KEY_CHECKS = 0;

-- ----------------------------------------------------------------------------
-- MODUL 1: OTENTIKASI, HAK AKSES & LOKASI STORE
-- ----------------------------------------------------------------------------

DROP TABLE IF EXISTS roles;
CREATE TABLE roles (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	name VARCHAR(50) NOT NULL, 
	description VARCHAR(255), 
	permissions TEXT, 
	is_manager TINYINT(1) NOT NULL DEFAULT 0, 
	PRIMARY KEY (id), 
	UNIQUE (name)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE INDEX ix_roles_id ON roles (id);

DROP TABLE IF EXISTS warehouses_stores;
CREATE TABLE warehouses_stores (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	code VARCHAR(20) NOT NULL, 
	name VARCHAR(100) NOT NULL, 
	type ENUM('STORE','WAREHOUSE'), 
	address TEXT, 
	phone VARCHAR(30), 
	is_active BOOL, 
	created_at DATETIME, 
	PRIMARY KEY (id), 
	UNIQUE (code)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE INDEX ix_warehouses_stores_id ON warehouses_stores (id);

DROP TABLE IF EXISTS users;
CREATE TABLE users (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	username VARCHAR(50) NOT NULL, 
	password_hash VARCHAR(255) NOT NULL, 
	full_name VARCHAR(100) NOT NULL, 
	email VARCHAR(100), 
	role_id INTEGER, 
	warehouse_store_id INTEGER, 
	is_active BOOL, 
	created_at DATETIME, 
	failed_login_attempts INTEGER NOT NULL DEFAULT 0, 
	locked_until DATETIME, 
	PRIMARY KEY (id), 
	FOREIGN KEY(role_id) REFERENCES roles (id), 
	FOREIGN KEY(warehouse_store_id) REFERENCES warehouses_stores (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE INDEX ix_users_id ON users (id);

CREATE UNIQUE INDEX ix_users_username ON users (username);

DROP TABLE IF EXISTS pos_terminals;
CREATE TABLE pos_terminals (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	code VARCHAR(50) NOT NULL, 
	name VARCHAR(100) NOT NULL, 
	store_id INTEGER NOT NULL, 
	type VARCHAR(50), 
	hostname VARCHAR(100), 
	mac_address VARCHAR(50), 
	ip_address VARCHAR(50), 
	os_info VARCHAR(100), 
	printer_name VARCHAR(100), 
	scanner_port VARCHAR(50), 
	is_active BOOL, 
	notes TEXT, 
	created_at DATETIME, 
	updated_at DATETIME, 
	PRIMARY KEY (id), 
	FOREIGN KEY(store_id) REFERENCES warehouses_stores (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE UNIQUE INDEX ix_pos_terminals_code ON pos_terminals (code);

CREATE INDEX ix_pos_terminals_id ON pos_terminals (id);

-- ----------------------------------------------------------------------------
-- MODUL 2: KATALOG PRODUK, PLANOGRAM, MITRA & PROMOSI
-- ----------------------------------------------------------------------------

DROP TABLE IF EXISTS categories;
CREATE TABLE categories (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	name VARCHAR(100) NOT NULL, 
	description VARCHAR(255), 
	is_active BOOL, 
	default_is_taxable BOOL NOT NULL DEFAULT 1, 
	PRIMARY KEY (id), 
	UNIQUE (name)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE INDEX ix_categories_id ON categories (id);

DROP TABLE IF EXISTS units;
CREATE TABLE units (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	code VARCHAR(30) NOT NULL, 
	name VARCHAR(100) NOT NULL, 
	symbol VARCHAR(20), 
	description VARCHAR(255), 
	is_active BOOL, 
	created_at DATETIME, 
	PRIMARY KEY (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE INDEX ix_units_id ON units (id);

CREATE UNIQUE INDEX ix_units_code ON units (code);

DROP TABLE IF EXISTS racks_shelves;
CREATE TABLE racks_shelves (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	warehouse_store_id INTEGER NOT NULL, 
	code VARCHAR(30) NOT NULL, 
	name VARCHAR(100) NOT NULL, 
	is_display_rack BOOL, 
	description VARCHAR(255), 
	PRIMARY KEY (id), 
	FOREIGN KEY(warehouse_store_id) REFERENCES warehouses_stores (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE INDEX ix_racks_shelves_id ON racks_shelves (id);

DROP TABLE IF EXISTS suppliers;
CREATE TABLE suppliers (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	code VARCHAR(30) NOT NULL, 
	name VARCHAR(150) NOT NULL, 
	contact_person VARCHAR(100), 
	phone VARCHAR(30), 
	email VARCHAR(100), 
	address TEXT, 
	city VARCHAR(100), 
	npwp VARCHAR(50), 
	is_pkp BOOL, 
	payment_terms_days INTEGER, 
	lead_time_days INTEGER, 
	bank_name VARCHAR(50), 
	bank_account_no VARCHAR(50), 
	bank_account_name VARCHAR(100), 
	bank_account VARCHAR(150), 
	notes TEXT, 
	is_active BOOL, 
	created_at DATETIME, 
	updated_at DATETIME, 
	PRIMARY KEY (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE UNIQUE INDEX ix_suppliers_code ON suppliers (code);

CREATE INDEX ix_suppliers_id ON suppliers (id);

DROP TABLE IF EXISTS customers;
CREATE TABLE customers (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	code VARCHAR(50) NOT NULL, 
	name VARCHAR(100) NOT NULL, 
	phone VARCHAR(30) NOT NULL, 
	email VARCHAR(100), 
	id_card_number VARCHAR(30), 
	gender VARCHAR(10), 
	birth_date DATE, 
	address TEXT, 
	city VARCHAR(50), 
	tier ENUM('REGULAR','SILVER','GOLD','PLATINUM'), 
	discount_percent FLOAT, 
	payment_terms_days INTEGER, 
	points_balance INTEGER, 
	lifetime_points INTEGER, 
	total_spent NUMERIC(15, 2), 
	total_transactions INTEGER, 
	last_transaction_date DATETIME, 
	join_date DATE, 
	notes TEXT, 
	is_active BOOL, 
	is_synced BOOL, 
	created_at DATETIME, 
	updated_at DATETIME, 
	PRIMARY KEY (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE INDEX ix_customers_name ON customers (name);

CREATE UNIQUE INDEX ix_customers_code ON customers (code);

CREATE UNIQUE INDEX ix_customers_phone ON customers (phone);

CREATE INDEX ix_customers_id ON customers (id);

CREATE INDEX ix_customers_is_synced ON customers (is_synced);

CREATE INDEX ix_customers_id_card_number ON customers (id_card_number);

DROP TABLE IF EXISTS products;
CREATE TABLE products (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	category_id INTEGER, 
	unit_id INTEGER, 
	rack_id INTEGER, 
	supplier_id INTEGER, 
	code VARCHAR(50), 
	sku VARCHAR(50) NOT NULL, 
	barcode VARCHAR(50) NOT NULL, 
	name VARCHAR(150) NOT NULL, 
	description TEXT, 
	buy_price NUMERIC(15, 2), 
	sell_price NUMERIC(15, 2), 
	unit VARCHAR(20), 
	min_warehouse_stock INTEGER, 
	min_display_stock INTEGER, 
	max_warehouse_stock INTEGER, 
	max_display_stock INTEGER, 
	order_fraction INTEGER, 
	min_order_qty INTEGER, 
	lead_time_days INTEGER, 
	safety_stock_days INTEGER, 
	target_coverage_days INTEGER, 
	image_url VARCHAR(255), 
	is_active BOOL, 
	created_at DATETIME, 
	updated_at DATETIME, 
	is_taxable BOOL NOT NULL DEFAULT 1, 
	tier_silver_min_qty INTEGER NOT NULL DEFAULT 0, 
	tier_silver_price NUMERIC(15, 2) NOT NULL DEFAULT 0.00, 
	tier_gold_min_qty INTEGER NOT NULL DEFAULT 0, 
	tier_gold_price NUMERIC(15, 2) NOT NULL DEFAULT 0.00, 
	tier_platinum_min_qty INTEGER NOT NULL DEFAULT 0, 
	tier_platinum_price NUMERIC(15, 2) NOT NULL DEFAULT 0.00, 
	PRIMARY KEY (id), 
	FOREIGN KEY(category_id) REFERENCES categories (id), 
	FOREIGN KEY(unit_id) REFERENCES units (id), 
	FOREIGN KEY(rack_id) REFERENCES racks_shelves (id), 
	FOREIGN KEY(supplier_id) REFERENCES suppliers (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE INDEX ix_products_id ON products (id);

CREATE UNIQUE INDEX ix_products_sku ON products (sku);

CREATE INDEX ix_products_name ON products (name);

CREATE UNIQUE INDEX ix_products_code ON products (code);

CREATE UNIQUE INDEX ix_products_barcode ON products (barcode);

DROP TABLE IF EXISTS promotions;
CREATE TABLE promotions (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	code VARCHAR(50) NOT NULL, 
	name VARCHAR(150) NOT NULL, 
	promo_type ENUM('DIRECT_DISCOUNT','BUY_X_GET_Y','MIN_PURCHASE'), 
	product_id INTEGER, 
	category_id INTEGER, 
	reward_product_id INTEGER, 
	reward_qty INTEGER, 
	discount_percent FLOAT, 
	discount_amount NUMERIC(15, 2), 
	min_purchase_qty INTEGER, 
	min_purchase_amount NUMERIC(15, 2), 
	is_stackable BOOL, 
	floor_price_protection BOOL, 
	target_tier VARCHAR(30), 
	auto_price_tag BOOL, 
	start_date DATE, 
	end_date DATE, 
	is_active BOOL, 
	created_at DATETIME, 
	updated_at DATETIME, 
	PRIMARY KEY (id), 
	FOREIGN KEY(product_id) REFERENCES products (id), 
	FOREIGN KEY(category_id) REFERENCES categories (id), 
	FOREIGN KEY(reward_product_id) REFERENCES products (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE UNIQUE INDEX ix_promotions_code ON promotions (code);

CREATE INDEX ix_promotions_id ON promotions (id);

DROP TABLE IF EXISTS price_tag_queues;
CREATE TABLE price_tag_queues (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	product_id INTEGER NOT NULL, 
	old_price NUMERIC(15, 2), 
	new_price NUMERIC(15, 2), 
	status ENUM('PENDING','PRINTED'), 
	created_at DATETIME, 
	printed_at DATETIME, 
	created_by INTEGER, 
	PRIMARY KEY (id), 
	FOREIGN KEY(product_id) REFERENCES products (id), 
	FOREIGN KEY(created_by) REFERENCES users (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE INDEX ix_price_tag_queues_id ON price_tag_queues (id);

-- ----------------------------------------------------------------------------
-- MODUL 3: MANAJEMEN INVENTORI & MUTASI STOK
-- ----------------------------------------------------------------------------

DROP TABLE IF EXISTS product_stocks;
CREATE TABLE product_stocks (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	product_id INTEGER NOT NULL, 
	warehouse_store_id INTEGER NOT NULL, 
	rack_shelf_id INTEGER, 
	stock_qty INTEGER NOT NULL, 
	updated_at DATETIME, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_store_product_rack UNIQUE (warehouse_store_id, product_id, rack_shelf_id), 
	FOREIGN KEY(product_id) REFERENCES products (id), 
	FOREIGN KEY(warehouse_store_id) REFERENCES warehouses_stores (id), 
	FOREIGN KEY(rack_shelf_id) REFERENCES racks_shelves (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE INDEX ix_product_stocks_rack_shelf_id ON product_stocks (rack_shelf_id);

CREATE INDEX ix_product_stocks_product_id ON product_stocks (product_id);

CREATE INDEX ix_product_stocks_warehouse_store_id ON product_stocks (warehouse_store_id);

CREATE INDEX ix_product_stocks_id ON product_stocks (id);

DROP TABLE IF EXISTS product_avg_costs;
CREATE TABLE product_avg_costs (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	store_id INTEGER NOT NULL, 
	product_id INTEGER NOT NULL, 
	qty_on_hand INTEGER NOT NULL DEFAULT 0, 
	avg_cost DECIMAL(15, 4) NOT NULL DEFAULT 0.0000, 
	total_value DECIMAL(15, 2) NOT NULL DEFAULT 0.00, 
	updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP, 
	PRIMARY KEY (id), 
	UNIQUE KEY uq_pac_store_product (store_id, product_id), 
	FOREIGN KEY(store_id) REFERENCES warehouses_stores (id), 
	FOREIGN KEY(product_id) REFERENCES products (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE INDEX idx_pac_store_prod ON product_avg_costs (store_id, product_id);

DROP TABLE IF EXISTS stock_movements;
CREATE TABLE stock_movements (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	movement_no VARCHAR(50) NOT NULL, 
	product_id INTEGER NOT NULL, 
	from_store_id INTEGER, 
	from_rack_id INTEGER, 
	to_store_id INTEGER, 
	to_rack_id INTEGER, 
	qty INTEGER NOT NULL, 
	unit_cost DECIMAL(15, 4) DEFAULT 0.0000, 
	movement_type ENUM('INITIAL_BALANCE','PURCHASE_RECEIPT','DISPLAY_LOAD','CASHIER_SALE','SALES_RETURN','SUPPLIER_RETURN','STOCK_OPNAME','DAMAGE_WRITE_OFF','INTER_STORE_TRANSFER') NOT NULL, 
	reference_no VARCHAR(100), 
	notes TEXT, 
	created_by INTEGER NOT NULL, 
	created_at DATETIME, 
	PRIMARY KEY (id), 
	UNIQUE (movement_no), 
	FOREIGN KEY(product_id) REFERENCES products (id), 
	FOREIGN KEY(from_store_id) REFERENCES warehouses_stores (id), 
	FOREIGN KEY(from_rack_id) REFERENCES racks_shelves (id), 
	FOREIGN KEY(to_store_id) REFERENCES warehouses_stores (id), 
	FOREIGN KEY(to_rack_id) REFERENCES racks_shelves (id), 
	FOREIGN KEY(created_by) REFERENCES users (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE INDEX ix_stock_movements_id ON stock_movements (id);

CREATE INDEX idx_mov_prod_created ON stock_movements (product_id, created_at);

DROP TABLE IF EXISTS daily_stock_balances;
CREATE TABLE daily_stock_balances (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	store_id INTEGER NOT NULL, 
	product_id INTEGER NOT NULL, 
	balance_date DATE NOT NULL, 
	opening_qty INTEGER NOT NULL, 
	purchase_qty INTEGER NOT NULL, 
	sales_return_qty INTEGER NOT NULL, 
	opname_surplus_qty INTEGER NOT NULL, 
	transfer_in_qty INTEGER NOT NULL, 
	other_in_qty INTEGER NOT NULL, 
	total_in_qty INTEGER NOT NULL, 
	sales_qty INTEGER NOT NULL, 
	purchase_return_qty INTEGER NOT NULL, 
	damage_loss_qty INTEGER NOT NULL, 
	opname_deficit_qty INTEGER NOT NULL, 
	transfer_out_qty INTEGER NOT NULL, 
	other_out_qty INTEGER NOT NULL, 
	total_out_qty INTEGER NOT NULL, 
	closing_qty INTEGER NOT NULL, 
	buy_price NUMERIC(15, 2) NOT NULL, 
	total_cost_value NUMERIC(15, 2) NOT NULL, 
	created_at DATETIME, 
	updated_at DATETIME, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_store_prod_daily_balance UNIQUE (store_id, product_id, balance_date), 
	FOREIGN KEY(store_id) REFERENCES warehouses_stores (id), 
	FOREIGN KEY(product_id) REFERENCES products (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE INDEX ix_daily_stock_balances_store_id ON daily_stock_balances (store_id);

CREATE INDEX ix_daily_stock_balances_id ON daily_stock_balances (id);

CREATE INDEX ix_daily_stock_balances_balance_date ON daily_stock_balances (balance_date);

CREATE INDEX ix_daily_stock_balances_product_id ON daily_stock_balances (product_id);

CREATE INDEX idx_daily_balance_store_date ON daily_stock_balances (store_id, balance_date);

DROP TABLE IF EXISTS monthly_stock_balances;
CREATE TABLE monthly_stock_balances (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	store_id INTEGER NOT NULL, 
	product_id INTEGER NOT NULL, 
	period_year INTEGER NOT NULL, 
	period_month INTEGER NOT NULL, 
	opening_qty INTEGER NOT NULL, 
	purchase_qty INTEGER NOT NULL, 
	sales_return_qty INTEGER NOT NULL, 
	opname_surplus_qty INTEGER NOT NULL, 
	transfer_in_qty INTEGER NOT NULL, 
	other_in_qty INTEGER NOT NULL, 
	total_in_qty INTEGER NOT NULL, 
	sales_qty INTEGER NOT NULL, 
	purchase_return_qty INTEGER NOT NULL, 
	damage_loss_qty INTEGER NOT NULL, 
	opname_deficit_qty INTEGER NOT NULL, 
	transfer_out_qty INTEGER NOT NULL, 
	other_out_qty INTEGER NOT NULL, 
	total_out_qty INTEGER NOT NULL, 
	closing_qty INTEGER NOT NULL, 
	buy_price NUMERIC(15, 2) NOT NULL, 
	total_cost_value NUMERIC(15, 2) NOT NULL, 
	is_locked BOOL NOT NULL, 
	closed_at DATETIME, 
	closed_by INTEGER, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_store_prod_monthly_balance UNIQUE (store_id, product_id, period_year, period_month), 
	FOREIGN KEY(store_id) REFERENCES warehouses_stores (id), 
	FOREIGN KEY(product_id) REFERENCES products (id), 
	FOREIGN KEY(closed_by) REFERENCES users (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE INDEX ix_monthly_stock_balances_id ON monthly_stock_balances (id);

CREATE INDEX ix_monthly_stock_balances_product_id ON monthly_stock_balances (product_id);

CREATE INDEX ix_monthly_stock_balances_store_id ON monthly_stock_balances (store_id);

CREATE INDEX idx_monthly_balance_store_period ON monthly_stock_balances (store_id, period_year, period_month);

-- ----------------------------------------------------------------------------
-- MODUL 4: TRANSAKSI KASIR (POS), SHIFT & TUTUP BUKU
-- ----------------------------------------------------------------------------

DROP TABLE IF EXISTS shift_logs;
CREATE TABLE shift_logs (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	shift_number VARCHAR(20) NOT NULL, 
	register_no VARCHAR(20), 
	store_id INTEGER NOT NULL, 
	user_id INTEGER NOT NULL, 
	start_time DATETIME, 
	end_time DATETIME, 
	initial_cash_float NUMERIC(15, 2), 
	expected_cash_end NUMERIC(15, 2), 
	actual_cash_counted NUMERIC(15, 2), 
	discrepancy_amount NUMERIC(15, 2), 
	discrepancy_note TEXT, 
	total_cash_sales NUMERIC(15, 2), 
	total_qris_sales NUMERIC(15, 2), 
	total_debit_sales NUMERIC(15, 2), 
	total_credit_sales NUMERIC(15, 2), 
	status ENUM('OPEN','CLOSED','VERIFIED'), 
	is_synced BOOL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(store_id) REFERENCES warehouses_stores (id), 
	FOREIGN KEY(user_id) REFERENCES users (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE INDEX ix_shift_logs_id ON shift_logs (id);

CREATE INDEX idx_shift_user_status ON shift_logs (user_id, status);

CREATE INDEX idx_shift_store_status_date ON shift_logs (store_id, status, start_time);

CREATE INDEX ix_shift_logs_is_synced ON shift_logs (is_synced);

DROP TABLE IF EXISTS cash_movements;
CREATE TABLE cash_movements (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	shift_id INTEGER NOT NULL, 
	movement_type ENUM('FLOAT_ADD','PAID_OUT','CASH_DROP') NOT NULL, 
	amount NUMERIC(15, 2) NOT NULL, 
	notes TEXT, 
	is_synced BOOL, 
	created_at DATETIME, 
	created_by INTEGER NOT NULL, 
	category VARCHAR(100), 
	voucher_no VARCHAR(50), 
	person_in_charge VARCHAR(100), 
	PRIMARY KEY (id), 
	FOREIGN KEY(shift_id) REFERENCES shift_logs (id), 
	FOREIGN KEY(created_by) REFERENCES users (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE INDEX ix_cash_movements_id ON cash_movements (id);

CREATE INDEX ix_cash_movements_is_synced ON cash_movements (is_synced);

DROP TABLE IF EXISTS transactions;
CREATE TABLE transactions (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	transaction_no VARCHAR(50) NOT NULL, 
	idempotency_key VARCHAR(36), 
	shift_id INTEGER NOT NULL, 
	daily_closing_id INTEGER, 
	store_id INTEGER NOT NULL, 
	user_id INTEGER NOT NULL, 
	customer_id INTEGER, 
	customer_name VARCHAR(100), 
	subtotal NUMERIC(15, 2) NOT NULL, 
	discount_promo NUMERIC(15, 2), 
	tax NUMERIC(15, 2), 
	grand_total NUMERIC(15, 2) NOT NULL, 
	payment_method ENUM('CASH','QRIS','DEBIT','CREDIT','SPLIT') NOT NULL, 
	pay_amount NUMERIC(15, 2) NOT NULL, 
	change_amount NUMERIC(15, 2), 
	status VARCHAR(20), 
	is_synced BOOL, 
	created_at DATETIME, 
	dpp NUMERIC(15, 2) NOT NULL DEFAULT 0.00, 
	PRIMARY KEY (id), 
	FOREIGN KEY(shift_id) REFERENCES shift_logs (id), 
	FOREIGN KEY(daily_closing_id) REFERENCES daily_closings (id), 
	FOREIGN KEY(store_id) REFERENCES warehouses_stores (id), 
	FOREIGN KEY(user_id) REFERENCES users (id), 
	FOREIGN KEY(customer_id) REFERENCES customers (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE UNIQUE INDEX ix_transactions_transaction_no ON transactions (transaction_no);

CREATE INDEX ix_transactions_is_synced ON transactions (is_synced);

CREATE INDEX ix_transactions_customer_id ON transactions (customer_id);

CREATE INDEX ix_transactions_id ON transactions (id);

CREATE UNIQUE INDEX ix_transactions_idempotency_key ON transactions (idempotency_key);

CREATE INDEX idx_trx_store_created ON transactions (store_id, created_at);

CREATE INDEX ix_transactions_created_at ON transactions (created_at);

CREATE INDEX idx_trx_created_id ON transactions (created_at DESC, id DESC);

DROP TABLE IF EXISTS transaction_details;
CREATE TABLE transaction_details (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	transaction_id INTEGER NOT NULL, 
	product_id INTEGER NOT NULL, 
	rack_shelf_id INTEGER, 
	qty INTEGER NOT NULL, 
	sell_price NUMERIC(15, 2) NOT NULL, 
	discount_amount NUMERIC(15, 2), 
	subtotal NUMERIC(15, 2) NOT NULL, 
	unit_cost DECIMAL(15, 4) DEFAULT 0.0000, 
	line_cost DECIMAL(15, 2) DEFAULT 0.00, 
	is_taxable BOOL NOT NULL DEFAULT 0, 
	tax_rate NUMERIC(5, 2) NOT NULL DEFAULT 0.00, 
	tax_base NUMERIC(15, 2) NOT NULL DEFAULT 0.00, 
	tax_amount NUMERIC(15, 2) NOT NULL DEFAULT 0.00, 
	PRIMARY KEY (id), 
	FOREIGN KEY(transaction_id) REFERENCES transactions (id), 
	FOREIGN KEY(product_id) REFERENCES products (id), 
	FOREIGN KEY(rack_shelf_id) REFERENCES racks_shelves (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE INDEX idx_td_trx_prod ON transaction_details (transaction_id, product_id);

CREATE INDEX ix_transaction_details_id ON transaction_details (id);

DROP TABLE IF EXISTS daily_closings;
CREATE TABLE daily_closings (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	closing_no VARCHAR(50) NOT NULL, 
	store_id INTEGER NOT NULL, 
	monthly_closing_id INTEGER, 
	closing_date DATE NOT NULL, 
	total_shifts INTEGER, 
	total_transactions INTEGER, 
	grand_total_sales NUMERIC(15, 2), 
	total_cash NUMERIC(15, 2), 
	total_qris NUMERIC(15, 2), 
	total_debit NUMERIC(15, 2), 
	total_credit NUMERIC(15, 2), 
	total_cash_float NUMERIC(15, 2), 
	total_discrepancy NUMERIC(15, 2), 
	closed_by INTEGER NOT NULL, 
	status ENUM('CLOSED','AUDITED','LOCKED'), 
	notes TEXT, 
	is_synced BOOL, 
	created_at DATETIME, 
	total_other_income NUMERIC(15, 2) DEFAULT 0.00, 
	total_expenses NUMERIC(15, 2) DEFAULT 0.00, 
	total_cash_drops NUMERIC(15, 2) DEFAULT 0.00, 
	total_float_adds NUMERIC(15, 2) DEFAULT 0.00, 
	total_dpp NUMERIC(15, 2) NOT NULL DEFAULT 0.00, 
	total_tax NUMERIC(15, 2) NOT NULL DEFAULT 0.00, 
	total_taxable_net_sales NUMERIC(15, 2) NOT NULL DEFAULT 0.00, 
	total_non_taxable_sales NUMERIC(15, 2) NOT NULL DEFAULT 0.00, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_store_closing_date UNIQUE (store_id, closing_date), 
	FOREIGN KEY(store_id) REFERENCES warehouses_stores (id), 
	FOREIGN KEY(monthly_closing_id) REFERENCES monthly_closings (id), 
	FOREIGN KEY(closed_by) REFERENCES users (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE INDEX ix_daily_closings_closing_date ON daily_closings (closing_date);

CREATE INDEX ix_daily_closings_id ON daily_closings (id);

CREATE INDEX ix_daily_closings_is_synced ON daily_closings (is_synced);

CREATE UNIQUE INDEX ix_daily_closings_closing_no ON daily_closings (closing_no);

DROP TABLE IF EXISTS monthly_closings;
CREATE TABLE monthly_closings (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	closing_no VARCHAR(50) NOT NULL, 
	store_id INTEGER NOT NULL, 
	period_year INTEGER NOT NULL, 
	period_month INTEGER NOT NULL, 
	total_days_operated INTEGER, 
	total_shifts INTEGER, 
	total_transactions INTEGER, 
	grand_total_sales NUMERIC(15, 2), 
	total_cash NUMERIC(15, 2), 
	total_qris NUMERIC(15, 2), 
	total_debit NUMERIC(15, 2), 
	total_credit NUMERIC(15, 2), 
	total_discrepancy NUMERIC(15, 2), 
	total_inventory_items INTEGER, 
	total_inventory_cost_value NUMERIC(15, 2), 
	closed_by INTEGER NOT NULL, 
	status ENUM('CLOSED','AUDITED','LOCKED'), 
	notes TEXT, 
	created_at DATETIME, 
	total_dpp NUMERIC(15, 2) NOT NULL DEFAULT 0.00, 
	total_tax NUMERIC(15, 2) NOT NULL DEFAULT 0.00, 
	total_taxable_net_sales NUMERIC(15, 2) NOT NULL DEFAULT 0.00, 
	total_non_taxable_sales NUMERIC(15, 2) NOT NULL DEFAULT 0.00, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_store_period_monthly_closing UNIQUE (store_id, period_year, period_month), 
	FOREIGN KEY(store_id) REFERENCES warehouses_stores (id), 
	FOREIGN KEY(closed_by) REFERENCES users (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE INDEX idx_monthly_closing_store_period ON monthly_closings (store_id, period_year, period_month);

CREATE INDEX ix_monthly_closings_store_id ON monthly_closings (store_id);

CREATE UNIQUE INDEX ix_monthly_closings_closing_no ON monthly_closings (closing_no);

CREATE INDEX ix_monthly_closings_id ON monthly_closings (id);

-- ----------------------------------------------------------------------------
-- MODUL 5: PENGADAAN BARANG (PROCUREMENT / PO & BPB)
-- ----------------------------------------------------------------------------

DROP TABLE IF EXISTS purchase_requests;
CREATE TABLE purchase_requests (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	request_no VARCHAR(50) NOT NULL, 
	store_id INTEGER NOT NULL, 
	supplier_id INTEGER, 
	requester_id INTEGER NOT NULL, 
	approver_id INTEGER, 
	request_date DATE, 
	required_date DATE, 
	notes TEXT, 
	subtotal NUMERIC(15, 2) NOT NULL DEFAULT 0.00, 
	dpp NUMERIC(15, 2) NOT NULL DEFAULT 0.00, 
	tax_amount NUMERIC(15, 2) NOT NULL DEFAULT 0.00, 
	grand_total NUMERIC(15, 2) NOT NULL DEFAULT 0.00, 
	status ENUM('PENDING','APPROVED','REJECTED','CONVERTED_TO_PO'), 
	created_at DATETIME, 
	PRIMARY KEY (id), 
	FOREIGN KEY(store_id) REFERENCES warehouses_stores (id), 
	FOREIGN KEY(supplier_id) REFERENCES suppliers (id), 
	FOREIGN KEY(requester_id) REFERENCES users (id), 
	FOREIGN KEY(approver_id) REFERENCES users (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE UNIQUE INDEX ix_purchase_requests_request_no ON purchase_requests (request_no);

CREATE INDEX ix_purchase_requests_id ON purchase_requests (id);

DROP TABLE IF EXISTS purchase_request_details;
CREATE TABLE purchase_request_details (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	request_id INTEGER NOT NULL, 
	product_id INTEGER NOT NULL, 
	requested_qty INTEGER NOT NULL, 
	approved_qty INTEGER, 
	notes VARCHAR(255), 
	PRIMARY KEY (id), 
	FOREIGN KEY(request_id) REFERENCES purchase_requests (id), 
	FOREIGN KEY(product_id) REFERENCES products (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE INDEX ix_purchase_request_details_id ON purchase_request_details (id);

DROP TABLE IF EXISTS purchase_orders;
CREATE TABLE purchase_orders (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	po_no VARCHAR(50) NOT NULL, 
	request_id INTEGER, 
	store_id INTEGER NOT NULL, 
	supplier_id INTEGER NOT NULL, 
	user_id INTEGER NOT NULL, 
	order_date DATE, 
	expected_delivery_date DATE, 
	payment_term ENUM('CASH','TEMPO'), 
	payment_due_date DATE, 
	subtotal NUMERIC(15, 2), 
	tax_percent NUMERIC(5, 2) NOT NULL DEFAULT 0.00, 
	dpp NUMERIC(15, 2) NOT NULL DEFAULT 0.00, 
	tax_amount NUMERIC(15, 2), 
	grand_total NUMERIC(15, 2), 
	status ENUM('DRAFT','ORDERED','PARTIAL_RECEIVED','RECEIVED','CANCELLED'), 
	notes TEXT, 
	created_at DATETIME, 
	pr_no VARCHAR(50), 
	PRIMARY KEY (id), 
	FOREIGN KEY(request_id) REFERENCES purchase_requests (id), 
	FOREIGN KEY(store_id) REFERENCES warehouses_stores (id), 
	FOREIGN KEY(supplier_id) REFERENCES suppliers (id), 
	FOREIGN KEY(user_id) REFERENCES users (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE INDEX ix_purchase_orders_id ON purchase_orders (id);

CREATE UNIQUE INDEX ix_purchase_orders_po_no ON purchase_orders (po_no);
CREATE INDEX ix_purchase_orders_pr_no ON purchase_orders (pr_no);

DROP TABLE IF EXISTS purchase_order_details;
CREATE TABLE purchase_order_details (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	po_id INTEGER NOT NULL, 
	product_id INTEGER NOT NULL, 
	ordered_qty INTEGER NOT NULL, 
	received_qty INTEGER, 
	buy_price NUMERIC(15, 2), 
	subtotal NUMERIC(15, 2), 
	tax_amount NUMERIC(15, 2) NOT NULL DEFAULT 0.00, 
	PRIMARY KEY (id), 
	FOREIGN KEY(po_id) REFERENCES purchase_orders (id), 
	FOREIGN KEY(product_id) REFERENCES products (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE INDEX ix_purchase_order_details_id ON purchase_order_details (id);

DROP TABLE IF EXISTS goods_receipts;
CREATE TABLE goods_receipts (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	receipt_no VARCHAR(50) NOT NULL, 
	idempotency_key VARCHAR(64), 
	po_id INTEGER, 
	po_no VARCHAR(50), 
	store_id INTEGER NOT NULL, 
	supplier_id INTEGER NOT NULL, 
	user_id INTEGER NOT NULL, 
	delivery_note_no VARCHAR(100), 
	receipt_date DATE, 
	total_amount NUMERIC(15, 2), 
	dpp NUMERIC(15, 2) NOT NULL DEFAULT 0.00, 
	tax_percent NUMERIC(5, 2) NOT NULL DEFAULT 0.00, 
	tax_amount NUMERIC(15, 2) NOT NULL DEFAULT 0.00, 
	notes TEXT, 
	created_at DATETIME, 
	PRIMARY KEY (id), 
	FOREIGN KEY(po_id) REFERENCES purchase_orders (id), 
	FOREIGN KEY(store_id) REFERENCES warehouses_stores (id), 
	FOREIGN KEY(supplier_id) REFERENCES suppliers (id), 
	FOREIGN KEY(user_id) REFERENCES users (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE UNIQUE INDEX ix_goods_receipts_receipt_no ON goods_receipts (receipt_no);

CREATE UNIQUE INDEX ix_goods_receipts_idempotency_key ON goods_receipts (idempotency_key);
CREATE INDEX ix_goods_receipts_po_no ON goods_receipts (po_no);

DROP TABLE IF EXISTS goods_receipt_details;
CREATE TABLE goods_receipt_details (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	receipt_id INTEGER NOT NULL, 
	product_id INTEGER NOT NULL, 
	rack_shelf_id INTEGER, 
	received_qty INTEGER NOT NULL, 
	buy_price NUMERIC(15, 2), 
	subtotal NUMERIC(15, 2), 
	tax_amount NUMERIC(15, 2) NOT NULL DEFAULT 0.00, 
	notes VARCHAR(255), 
	PRIMARY KEY (id), 
	FOREIGN KEY(receipt_id) REFERENCES goods_receipts (id), 
	FOREIGN KEY(product_id) REFERENCES products (id), 
	FOREIGN KEY(rack_shelf_id) REFERENCES racks_shelves (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- ----------------------------------------------------------------------------
-- MODUL 6: RETUR PEMBELIAN & RETUR PENJUALAN (RETURNS)
-- ----------------------------------------------------------------------------

DROP TABLE IF EXISTS purchase_returns;
CREATE TABLE purchase_returns (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	return_no VARCHAR(50) NOT NULL, 
	idempotency_key VARCHAR(64), 
	receipt_id INTEGER, 
	po_id INTEGER, 
	store_id INTEGER NOT NULL, 
	supplier_id INTEGER NOT NULL, 
	user_id INTEGER NOT NULL, 
	return_date DATE, 
	total_amount NUMERIC(15, 2), 
	tax_percent NUMERIC(5, 2) NOT NULL DEFAULT 0.00, 
	tax_amount NUMERIC(15, 2) NOT NULL DEFAULT 0.00, 
	reason VARCHAR(255), 
	notes TEXT, 
	status VARCHAR(30), 
	created_at DATETIME, 
	PRIMARY KEY (id), 
	FOREIGN KEY(receipt_id) REFERENCES goods_receipts (id), 
	FOREIGN KEY(po_id) REFERENCES purchase_orders (id), 
	FOREIGN KEY(store_id) REFERENCES warehouses_stores (id), 
	FOREIGN KEY(supplier_id) REFERENCES suppliers (id), 
	FOREIGN KEY(user_id) REFERENCES users (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE UNIQUE INDEX ix_purchase_returns_return_no ON purchase_returns (return_no);

CREATE UNIQUE INDEX ix_purchase_returns_idempotency_key ON purchase_returns (idempotency_key);

DROP TABLE IF EXISTS purchase_return_details;
CREATE TABLE purchase_return_details (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	return_id INTEGER NOT NULL, 
	product_id INTEGER NOT NULL, 
	rack_shelf_id INTEGER, 
	return_qty INTEGER NOT NULL, 
	buy_price NUMERIC(15, 2), 
	subtotal NUMERIC(15, 2), 
	tax_amount NUMERIC(15, 2) NOT NULL DEFAULT 0.00, 
	reason VARCHAR(255), 
	PRIMARY KEY (id), 
	FOREIGN KEY(return_id) REFERENCES purchase_returns (id), 
	FOREIGN KEY(product_id) REFERENCES products (id), 
	FOREIGN KEY(rack_shelf_id) REFERENCES racks_shelves (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE INDEX ix_purchase_return_details_id ON purchase_return_details (id);

DROP TABLE IF EXISTS sales_returns;
CREATE TABLE sales_returns (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	return_no VARCHAR(50) NOT NULL, 
	idempotency_key VARCHAR(64), 
	transaction_id INTEGER, 
	store_id INTEGER NOT NULL, 
	customer_id INTEGER, 
	user_id INTEGER NOT NULL, 
	return_date DATE, 
	total_amount NUMERIC(15, 2), 
	reason VARCHAR(255), 
	notes TEXT, 
	status VARCHAR(30), 
	created_at DATETIME, 
	tax_amount NUMERIC(15, 2) NOT NULL DEFAULT 0.00, 
	PRIMARY KEY (id), 
	FOREIGN KEY(transaction_id) REFERENCES transactions (id), 
	FOREIGN KEY(store_id) REFERENCES warehouses_stores (id), 
	FOREIGN KEY(customer_id) REFERENCES customers (id), 
	FOREIGN KEY(user_id) REFERENCES users (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE UNIQUE INDEX ix_sales_returns_idempotency_key ON sales_returns (idempotency_key);

CREATE INDEX ix_sales_returns_transaction_id ON sales_returns (transaction_id);

CREATE UNIQUE INDEX ix_sales_returns_return_no ON sales_returns (return_no);

DROP TABLE IF EXISTS sales_return_details;
CREATE TABLE sales_return_details (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	return_id INTEGER NOT NULL, 
	product_id INTEGER NOT NULL, 
	rack_shelf_id INTEGER, 
	return_qty INTEGER NOT NULL, 
	sell_price NUMERIC(15, 2), 
	subtotal NUMERIC(15, 2), 
	reason VARCHAR(255), 
	tax_rate NUMERIC(5, 2) NOT NULL DEFAULT 0.00, 
	tax_base NUMERIC(15, 2) NOT NULL DEFAULT 0.00, 
	tax_amount NUMERIC(15, 2) NOT NULL DEFAULT 0.00, 
	PRIMARY KEY (id), 
	FOREIGN KEY(return_id) REFERENCES sales_returns (id), 
	FOREIGN KEY(product_id) REFERENCES products (id), 
	FOREIGN KEY(rack_shelf_id) REFERENCES racks_shelves (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE INDEX ix_sales_return_details_id ON sales_return_details (id);

-- ----------------------------------------------------------------------------
-- MODUL 7: AKUNTANSI HUTANG & PIUTANG (AP / AR)
-- ----------------------------------------------------------------------------

DROP TABLE IF EXISTS accounts_payable;
CREATE TABLE accounts_payable (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	payable_no VARCHAR(50) NOT NULL, 
	store_id INTEGER NOT NULL, 
	supplier_id INTEGER NOT NULL, 
	purchase_order_id INTEGER, 
	goods_receipt_id INTEGER, 
	invoice_date DATE NOT NULL, 
	due_date DATE NOT NULL, 
	total_amount NUMERIC(15, 2) NOT NULL, 
	paid_amount NUMERIC(15, 2) NOT NULL, 
	discount_amount NUMERIC(15, 2) NOT NULL, 
	remaining_amount NUMERIC(15, 2) NOT NULL, 
	status ENUM('UNPAID','PARTIAL','PAID','CANCELLED') NOT NULL, 
	notes TEXT, 
	created_by INTEGER, 
	created_at DATETIME, 
	updated_at DATETIME, 
	PRIMARY KEY (id), 
	FOREIGN KEY(store_id) REFERENCES warehouses_stores (id), 
	FOREIGN KEY(supplier_id) REFERENCES suppliers (id), 
	FOREIGN KEY(purchase_order_id) REFERENCES purchase_orders (id), 
	FOREIGN KEY(goods_receipt_id) REFERENCES goods_receipts (id), 
	FOREIGN KEY(created_by) REFERENCES users (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE UNIQUE INDEX ix_accounts_payable_payable_no ON accounts_payable (payable_no);

CREATE INDEX idx_ap_store_status ON accounts_payable (store_id, status);

CREATE INDEX ix_accounts_payable_due_date ON accounts_payable (due_date);

CREATE INDEX ix_accounts_payable_goods_receipt_id ON accounts_payable (goods_receipt_id);

CREATE INDEX ix_accounts_payable_purchase_order_id ON accounts_payable (purchase_order_id);

CREATE INDEX ix_accounts_payable_supplier_id ON accounts_payable (supplier_id);

CREATE INDEX ix_accounts_payable_id ON accounts_payable (id);

CREATE INDEX ix_accounts_payable_status ON accounts_payable (status);

CREATE INDEX ix_accounts_payable_store_id ON accounts_payable (store_id);

DROP TABLE IF EXISTS payable_installments;
CREATE TABLE payable_installments (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	installment_no VARCHAR(50) NOT NULL, 
	payable_id INTEGER NOT NULL, 
	payment_date DATETIME NOT NULL, 
	amount NUMERIC(15, 2) NOT NULL, 
	discount_amount NUMERIC(15, 2) NOT NULL, 
	penalty_amount NUMERIC(15, 2) NOT NULL, 
	payment_method ENUM('CASH','QRIS','DEBIT','CREDIT','SPLIT') NOT NULL, 
	bank_name VARCHAR(50), 
	reference_no VARCHAR(100), 
	notes VARCHAR(255), 
	created_by INTEGER NOT NULL, 
	shift_id INTEGER, 
	created_at DATETIME, 
	PRIMARY KEY (id), 
	FOREIGN KEY(payable_id) REFERENCES accounts_payable (id), 
	FOREIGN KEY(created_by) REFERENCES users (id), 
	FOREIGN KEY(shift_id) REFERENCES shift_logs (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE INDEX ix_payable_installments_payment_date ON payable_installments (payment_date);

CREATE UNIQUE INDEX ix_payable_installments_installment_no ON payable_installments (installment_no);

CREATE INDEX ix_payable_installments_id ON payable_installments (id);

CREATE INDEX ix_payable_installments_payable_id ON payable_installments (payable_id);

DROP TABLE IF EXISTS accounts_receivable;
CREATE TABLE accounts_receivable (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	receivable_no VARCHAR(50) NOT NULL, 
	store_id INTEGER NOT NULL, 
	customer_id INTEGER, 
	customer_name VARCHAR(100) NOT NULL, 
	transaction_id INTEGER, 
	transaction_date DATE NOT NULL, 
	due_date DATE NOT NULL, 
	total_amount NUMERIC(15, 2) NOT NULL, 
	paid_amount NUMERIC(15, 2) NOT NULL, 
	discount_amount NUMERIC(15, 2) NOT NULL, 
	penalty_amount NUMERIC(15, 2) NOT NULL, 
	remaining_amount NUMERIC(15, 2) NOT NULL, 
	status ENUM('UNPAID','PARTIAL','PAID','CANCELLED') NOT NULL, 
	notes TEXT, 
	created_by INTEGER, 
	created_at DATETIME, 
	updated_at DATETIME, 
	PRIMARY KEY (id), 
	FOREIGN KEY(store_id) REFERENCES warehouses_stores (id), 
	FOREIGN KEY(customer_id) REFERENCES customers (id), 
	FOREIGN KEY(transaction_id) REFERENCES transactions (id), 
	FOREIGN KEY(created_by) REFERENCES users (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE INDEX ix_accounts_receivable_store_id ON accounts_receivable (store_id);

CREATE INDEX ix_accounts_receivable_status ON accounts_receivable (status);

CREATE UNIQUE INDEX ix_accounts_receivable_receivable_no ON accounts_receivable (receivable_no);

CREATE INDEX ix_accounts_receivable_due_date ON accounts_receivable (due_date);

CREATE INDEX ix_accounts_receivable_transaction_id ON accounts_receivable (transaction_id);

CREATE INDEX ix_accounts_receivable_customer_id ON accounts_receivable (customer_id);

CREATE INDEX ix_accounts_receivable_id ON accounts_receivable (id);

CREATE INDEX idx_ar_store_status ON accounts_receivable (store_id, status);

DROP TABLE IF EXISTS receivable_installments;
CREATE TABLE receivable_installments (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	installment_no VARCHAR(50) NOT NULL, 
	receivable_id INTEGER NOT NULL, 
	payment_date DATETIME NOT NULL, 
	amount NUMERIC(15, 2) NOT NULL, 
	discount_amount NUMERIC(15, 2) NOT NULL, 
	penalty_amount NUMERIC(15, 2) NOT NULL, 
	payment_method ENUM('CASH','QRIS','DEBIT','CREDIT','SPLIT') NOT NULL, 
	reference_no VARCHAR(100), 
	notes VARCHAR(255), 
	created_by INTEGER NOT NULL, 
	shift_id INTEGER, 
	created_at DATETIME, 
	PRIMARY KEY (id), 
	FOREIGN KEY(receivable_id) REFERENCES accounts_receivable (id), 
	FOREIGN KEY(created_by) REFERENCES users (id), 
	FOREIGN KEY(shift_id) REFERENCES shift_logs (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE INDEX ix_receivable_installments_payment_date ON receivable_installments (payment_date);

CREATE INDEX ix_receivable_installments_id ON receivable_installments (id);

CREATE INDEX ix_receivable_installments_receivable_id ON receivable_installments (receivable_id);

CREATE UNIQUE INDEX ix_receivable_installments_installment_no ON receivable_installments (installment_no);

-- ----------------------------------------------------------------------------
-- MODUL 8: STOCK OPNAME FISIK & REVISI PERSETUJUAN
-- ----------------------------------------------------------------------------

DROP TABLE IF EXISTS stock_opname_sessions;
CREATE TABLE stock_opname_sessions (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	opname_no VARCHAR(50) NOT NULL, 
	store_id INTEGER NOT NULL, 
	opname_type ENUM('FULL_STORE','BY_RACK') NOT NULL, 
	target_rack_id INTEGER, 
	status ENUM('IN_PROGRESS','DRAFT_RECONCILED','FINALIZED','CANCELLED') NOT NULL, 
	start_time DATETIME NOT NULL, 
	end_time DATETIME, 
	notes TEXT, 
	created_by INTEGER NOT NULL, 
	finalized_by INTEGER, 
	created_at DATETIME, 
	updated_at DATETIME, 
	PRIMARY KEY (id), 
	FOREIGN KEY(store_id) REFERENCES warehouses_stores (id), 
	FOREIGN KEY(target_rack_id) REFERENCES racks_shelves (id), 
	FOREIGN KEY(created_by) REFERENCES users (id), 
	FOREIGN KEY(finalized_by) REFERENCES users (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE INDEX ix_stock_opname_sessions_id ON stock_opname_sessions (id);

CREATE INDEX ix_stock_opname_sessions_status ON stock_opname_sessions (status);

CREATE INDEX ix_stock_opname_sessions_store_id ON stock_opname_sessions (store_id);

CREATE INDEX ix_stock_opname_sessions_target_rack_id ON stock_opname_sessions (target_rack_id);

CREATE UNIQUE INDEX ix_stock_opname_sessions_opname_no ON stock_opname_sessions (opname_no);

DROP TABLE IF EXISTS stock_opname_items;
CREATE TABLE stock_opname_items (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	session_id INTEGER NOT NULL, 
	product_id INTEGER NOT NULL, 
	captured_system_stock INTEGER NOT NULL, 
	initial_physical_qty_display INTEGER NOT NULL, 
	initial_physical_qty_warehouse INTEGER NOT NULL, 
	initial_total_physical_qty INTEGER NOT NULL, 
	physical_qty_display INTEGER NOT NULL, 
	physical_qty_warehouse INTEGER NOT NULL, 
	total_physical_qty INTEGER NOT NULL, 
	sales_out_qty INTEGER NOT NULL, 
	received_in_qty INTEGER NOT NULL, 
	adjusted_system_stock INTEGER NOT NULL, 
	difference_qty INTEGER NOT NULL, 
	buy_price NUMERIC(15, 2) NOT NULL, 
	difference_amount NUMERIC(15, 2) NOT NULL, 
	is_counted BOOL NOT NULL, 
	is_revised BOOL NOT NULL, 
	counted_at DATETIME, 
	notes VARCHAR(255), 
	PRIMARY KEY (id), 
	FOREIGN KEY(session_id) REFERENCES stock_opname_sessions (id), 
	FOREIGN KEY(product_id) REFERENCES products (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE INDEX ix_stock_opname_items_session_id ON stock_opname_items (session_id);

CREATE INDEX ix_stock_opname_items_id ON stock_opname_items (id);

CREATE INDEX ix_stock_opname_items_product_id ON stock_opname_items (product_id);

DROP TABLE IF EXISTS stock_opname_revisions;
CREATE TABLE stock_opname_revisions (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	session_id INTEGER NOT NULL, 
	item_id INTEGER NOT NULL, 
	product_id INTEGER NOT NULL, 
	initial_display_qty INTEGER NOT NULL, 
	initial_warehouse_qty INTEGER NOT NULL, 
	initial_total_qty INTEGER NOT NULL, 
	initial_variance_qty INTEGER NOT NULL, 
	initial_variance_amount NUMERIC(15, 2) NOT NULL, 
	revised_display_qty INTEGER NOT NULL, 
	revised_warehouse_qty INTEGER NOT NULL, 
	revised_total_qty INTEGER NOT NULL, 
	revised_variance_qty INTEGER NOT NULL, 
	revised_variance_amount NUMERIC(15, 2) NOT NULL, 
	revision_reason VARCHAR(255) NOT NULL, 
	revised_by INTEGER NOT NULL, 
	created_at DATETIME, 
	PRIMARY KEY (id), 
	FOREIGN KEY(session_id) REFERENCES stock_opname_sessions (id), 
	FOREIGN KEY(item_id) REFERENCES stock_opname_items (id), 
	FOREIGN KEY(product_id) REFERENCES products (id), 
	FOREIGN KEY(revised_by) REFERENCES users (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE INDEX ix_stock_opname_revisions_product_id ON stock_opname_revisions (product_id);

CREATE INDEX ix_stock_opname_revisions_id ON stock_opname_revisions (id);

CREATE INDEX ix_stock_opname_revisions_item_id ON stock_opname_revisions (item_id);

CREATE INDEX ix_stock_opname_revisions_session_id ON stock_opname_revisions (session_id);

DROP TABLE IF EXISTS journal_lines;
DROP TABLE IF EXISTS journal_entries;
DROP TABLE IF EXISTS accounts;

CREATE TABLE accounts (
	id INT PRIMARY KEY AUTO_INCREMENT,
	code VARCHAR(20) NOT NULL UNIQUE,
	name VARCHAR(120) NOT NULL,
	account_type ENUM('ASET','KEWAJIBAN','EKUITAS','PENDAPATAN','BEBAN') NOT NULL,
	normal_balance ENUM('DEBIT','KREDIT') NOT NULL,
	report_group VARCHAR(60) NOT NULL,
	is_cash TINYINT(1) NOT NULL DEFAULT 0,
	is_active TINYINT(1) NOT NULL DEFAULT 1,
	is_system TINYINT(1) NOT NULL DEFAULT 1,
	parent_code VARCHAR(20) NULL,
	created_at DATETIME DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE journal_entries (
	id INT PRIMARY KEY AUTO_INCREMENT,
	entry_no VARCHAR(50) NOT NULL UNIQUE,
	store_id INT NOT NULL,
	entry_date DATE NOT NULL,
	period_year INT NOT NULL,
	period_month INT NOT NULL,
	source_type ENUM('EOD_SALES','PURCHASE_RECEIPT','PURCHASE_RETURN','SALES_RETURN','AP_PAYMENT','AR_PAYMENT','CASH_MOVEMENT','STOCK_OPNAME','OPENING_BALANCE','MANUAL_ADJUSTMENT','EOM_CLOSING') NOT NULL,
	source_ref VARCHAR(60) NOT NULL,
	daily_closing_id INT NULL,
	description VARCHAR(255) NOT NULL,
	total_debit DECIMAL(15,2) NOT NULL DEFAULT 0.00,
	total_credit DECIMAL(15,2) NOT NULL DEFAULT 0.00,
	status ENUM('POSTED','REVERSED') NOT NULL DEFAULT 'POSTED',
	is_adjustment TINYINT(1) NOT NULL DEFAULT 0,
	created_by INT NOT NULL,
	created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
	UNIQUE KEY uq_je_store_source (store_id, source_type, source_ref),
	INDEX idx_je_period (store_id, period_year, period_month),
	INDEX idx_je_date (store_id, entry_date),
	FOREIGN KEY (store_id) REFERENCES warehouses_stores (id),
	FOREIGN KEY (created_by) REFERENCES users (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE journal_lines (
	id INT PRIMARY KEY AUTO_INCREMENT,
	journal_entry_id INT NOT NULL,
	account_id INT NOT NULL,
	store_id INT NOT NULL,
	debit DECIMAL(15,2) NOT NULL DEFAULT 0.00,
	credit DECIMAL(15,2) NOT NULL DEFAULT 0.00,
	description VARCHAR(255) NULL,
	INDEX idx_jl_entry (journal_entry_id),
	INDEX idx_jl_account (account_id, store_id),
	FOREIGN KEY (journal_entry_id) REFERENCES journal_entries (id) ON DELETE CASCADE,
	FOREIGN KEY (account_id) REFERENCES accounts (id),
	FOREIGN KEY (store_id) REFERENCES warehouses_stores (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- ----------------------------------------------------------------------------
-- INITIAL SEED DATA (ROLES, STORE, DEFAULT USERS, UNITS, CATEGORIES & TERMINAL)
-- ----------------------------------------------------------------------------

-- 1. ROLES
INSERT IGNORE INTO roles (id, name, description, permissions, is_manager) VALUES
(1, 'Admin', 'Administrator Sistem & Pemilik Toko', '["*"]', 1),
(2, 'Supervisor', 'Supervisor Toko & Otorisasi Transaksi/EOD', '["pos", "pos_return", "pos_history", "pos_void", "shift_open", "shift_cash_move", "shift_close", "attendance_manage", "hr_leave_request", "hr_leave_approve", "master_products", "master_products_price", "master_customers", "customer_points_adjust", "customer_pricing_manage", "master_suppliers", "master_units", "master_categories", "master_racks", "master_promos", "pricetag_manage", "barcode_print", "purchase_request", "purchase_request_approval", "purchase_order", "purchase_receipt", "purchase_return", "supplier_bank_manage", "inventory_opname", "inventory_opname_start", "inventory_opname_count", "inventory_opname_finalize", "inventory_opname_cancel", "accounting_ap", "accounting_ar", "report_tax_recap", "accounting_coa", "accounting_journal", "accounting_fixed_asset", "report_financial", "dashboard_analytics", "report_sales", "report_sales_return", "report_purchase_bpb", "report_purchase_return", "report_stock_card", "report_movement_summary", "inventory_kkso_report", "eod_z_report", "eom_closing", "period_archive", "settings_station"]', 1),
(3, 'Cashier', 'Kasir Station POS', '["pos", "pos_history", "shift_open", "shift_cash_move", "shift_close", "hr_leave_request", "master_customers", "dashboard_analytics"]', 0),
(4, 'Warehouse', 'Staff Gudang & Logistik', '["hr_leave_request", "master_products", "master_suppliers", "master_racks", "pricetag_manage", "barcode_print", "purchase_request", "purchase_receipt", "purchase_return", "inventory_opname", "inventory_opname_count", "report_stock_card", "report_movement_summary"]', 0);

-- 2. WAREHOUSES & STORES
INSERT IGNORE INTO warehouses_stores (id, code, name, type, address, phone, is_active, created_at) VALUES
(1, 'T001', 'SURYA MAJU (TOSERBA)', 'STORE', 'DS SUKAMAJU A DS SINAR REJEKI KECA JATI AGUNG KAB LAMPUNG SELATAN', 'Telp/WA: 085769040886', 1, NOW());

-- 3. DEFAULT USERS (Password: admin123, kasir123)
INSERT IGNORE INTO users (id, username, password_hash, full_name, email, role_id, warehouse_store_id, is_active, created_at) VALUES
(1, 'admin', '$2b$12$BfKZzMkXuO.Bh8X7Y/JW2.6OeRvtXRvzHXwI71koFKdbyyJXtzyTS', 'ADMINISTRATOR', 'admin@tokoku.id', 1, 1, 1, NOW()),
(2, 'kasir', '$2b$12$A4LSV6I4ZmIIETSMgzILBehARkwPc9DEPN9qZ94OvZaTypNoXSnhy', 'KASIR UTAMA', 'kasir@tokoku.id', 3, 1, 1, NOW()),
(3, 'spv', '$2b$12$BfKZzMkXuO.Bh8X7Y/JW2.6OeRvtXRvzHXwI71koFKdbyyJXtzyTS', 'SUPERVISOR TOKO', 'spv@tokoku.id', 2, 1, 1, NOW());

-- 4. UNITS (SATUAN PRODUK RETAIL)
INSERT IGNORE INTO units (id, code, name, symbol, description, is_active) VALUES
(1, 'PCS', 'Pieces (Buah/Satuan)', 'pcs', 'Satuan eceran per buah / piece', 1),
(2, 'BKS', 'Bungkus', 'bks', 'Satuan bungkus / sachet', 1),
(3, 'BTL', 'Botol', 'btl', 'Satuan kemasan botol', 1),
(4, 'KOTAK', 'Kotak / Box', 'ktk', 'Satuan kemasan kotak kecil/sedang', 1),
(5, 'SAK', 'Sak / Karung', 'sak', 'Satuan sak atau karung beras/tepung', 1),
(6, 'POUCH', 'Kantong / Pouch', 'pch', 'Satuan kemasan pouch isi ulang', 1),
(7, 'KG', 'Kilogram', 'kg', 'Satuan berat standar (1000 gram)', 1),
(8, 'GRAM', 'Gram', 'gr', 'Satuan berat gram eceran', 1),
(9, 'LTR', 'Liter', 'ltr', 'Satuan volume cairan', 1),
(10, 'PACK', 'Paket / Pack', 'pck', 'Satuan pak isi beberapa pcs', 1),
(11, 'DUS', 'Kardus / Karton', 'dus', 'Satuan karton / dus besar', 1),
(12, 'RENCENG', 'Renceng', 'rcg', 'Satuan rentengan sachet', 1),
(13, 'CUP', 'Cup / Gelas', 'cup', 'Satuan kemasan cup gelas', 1),
(14, 'ROLL', 'Roll / Gulung', 'roll', 'Satuan gulungan tisu / lakban', 1),
(15, 'CAN', 'Kaleng', 'can', 'Satuan kemasan kaleng', 1),
(16, 'SET', 'Set / Pasang', 'set', 'Satuan satu set / perangkat lengkap', 1);

-- 5. CATEGORIES (KATEGORI PRODUK RETAIL)
INSERT IGNORE INTO categories (id, name, description) VALUES
(1, 'MAKANAN & SNACK', 'Makanan ringan, biskuit, wafer, permen'),
(2, 'MINUMAN', 'Air mineral, teh, kopi, jus, susu, minuman berkarbonasi'),
(3, 'SEMBAKO & BUMBU', 'Beras, minyak goreng, gula, garam, bumbu dapur'),
(4, 'PERAWATAN DIRI', 'Sabun mandi, sampo, pasta gigi, sikat gigi, deodorant'),
(5, 'KEBUTUHAN RUMAH TANGGA', 'Deterjen, pembersih lantai, pewangi pakaian, obat nyamuk'),
(6, 'ROKOK & TEMBAKAU', 'Rokok filter, kretek, cerutu, korek api'),
(7, 'LAIN-LAIN', 'Produk umum lainnya');

-- 6. RACKS & SHELVES
INSERT IGNORE INTO racks_shelves (id, warehouse_store_id, code, name, is_display_rack, description) VALUES
(1, 1, 'RAK-SNACK-01', 'Rak Display A1 - Makanan & Snack', 1, 'Lorong 1 Sisi Kiri'),
(2, 1, 'RAK-DRINK-01', 'Rak Display B1 - Minuman & Chiller', 1, 'Cooler & Minuman Dingin'),
(3, 1, 'RAK-GROCERY-01', 'Rak Display C1 - Sembako & Dapur', 1, 'Lorong 2 Sisi Kanan'),
(4, 1, 'RAK-CARE-01', 'Rak Display D1 - Sabun & Perawatan', 1, 'Lorong 3'),
(5, 1, 'RAK-GDG-BACK', 'Rak Gudang Belakang Toko', 0, 'Stok Cadangan Belakang Kasir');

-- 7. POS TERMINAL (KASIR UTAMA)
INSERT IGNORE INTO pos_terminals (id, store_id, code, name, type, is_active, created_at) VALUES
(1, 1, 'POS-01', 'Kasir Utama 01', 'KASIR_STANDALONE', 1, NOW());

-- 8. CHART OF ACCOUNTS (BAGAN AKUN STANDAR)
INSERT IGNORE INTO accounts (id, code, name, account_type, normal_balance, report_group, is_cash, is_active, is_system, parent_code) VALUES
(1, '1101', 'Kas Tunai', 'ASET', 'DEBIT', 'Aset Lancar', 1, 1, 1, NULL),
(2, '1102', 'Bank', 'ASET', 'DEBIT', 'Aset Lancar', 1, 1, 1, NULL),
(3, '1103', 'Settlement QRIS', 'ASET', 'DEBIT', 'Aset Lancar', 1, 1, 1, NULL),
(4, '1104', 'Piutang Kartu Debit/Kredit', 'ASET', 'DEBIT', 'Aset Lancar', 0, 1, 1, NULL),
(5, '1201', 'Piutang Usaha (Pelanggan Tempo)', 'ASET', 'DEBIT', 'Aset Lancar', 0, 1, 1, NULL),
(6, '1202', 'Cadangan Kerugian Piutang', 'ASET', 'KREDIT', 'Aset Kontra', 0, 1, 1, '1201'),
(7, '1301', 'Persediaan Barang Dagang', 'ASET', 'DEBIT', 'Aset Lancar', 0, 1, 1, NULL),
(8, '1501', 'Peralatan / Perlengkapan', 'ASET', 'DEBIT', 'Aset Tetap', 0, 1, 1, NULL),
(9, '1502', 'Akumulasi Penyusutan Peralatan', 'ASET', 'KREDIT', 'Aset Kontra', 0, 1, 1, '1501'),
(10, '2101', 'Utang Usaha (Supplier)', 'KEWAJIBAN', 'KREDIT', 'Liabilitas Jangka Pendek', 0, 1, 1, NULL),
(11, '2102', 'Utang Gaji & Penggajian', 'KEWAJIBAN', 'KREDIT', 'Liabilitas Jangka Pendek', 0, 1, 1, NULL),
(12, '2103', 'Utang Pajak', 'KEWAJIBAN', 'KREDIT', 'Liabilitas Jangka Pendek', 0, 1, 1, NULL),
(13, '2201', 'Utang Bank (Jangka Panjang)', 'KEWAJIBAN', 'KREDIT', 'Liabilitas Jangka Panjang', 0, 1, 1, NULL),
(14, '3101', 'Modal Pemilik', 'EKUITAS', 'KREDIT', 'Modal', 0, 1, 1, NULL),
(15, '3201', 'Ikhtisar Laba Rugi', 'EKUITAS', 'KREDIT', 'Ikhtisar LR', 0, 1, 1, NULL),
(16, '3301', 'Laba Ditahan', 'EKUITAS', 'KREDIT', 'Laba Ditahan', 0, 1, 1, NULL),
(17, '3401', 'Prive Pemilik', 'EKUITAS', 'DEBIT', 'Modal', 0, 1, 1, '3101'),
(18, '3402', 'Bagi Laba / Dividen Pemilik', 'EKUITAS', 'DEBIT', 'Modal', 0, 1, 1, '3101'),
(19, '4101', 'Penjualan Barang', 'PENDAPATAN', 'KREDIT', 'Pendapatan Usaha', 0, 1, 1, NULL),
(20, '4102', 'Retur Penjualan', 'PENDAPATAN', 'DEBIT', 'Pendapatan Kontra', 0, 1, 1, '4101'),
(21, '4103', 'Diskon Penjualan', 'PENDAPATAN', 'DEBIT', 'Pendapatan Kontra', 0, 1, 1, '4101'),
(22, '4104', 'Potongan Penjualan', 'PENDAPATAN', 'DEBIT', 'Pendapatan Kontra', 0, 1, 1, '4101'),
(23, '4201', 'Pendapatan Lain-lain', 'PENDAPATAN', 'KREDIT', 'Pendapatan Lain', 0, 1, 1, NULL),
(24, '4202', 'Pendapatan Selisih Kas (lebih)', 'PENDAPATAN', 'KREDIT', 'Pendapatan Lain', 0, 1, 1, NULL),
(25, '5101', 'Harga Pokok Penjualan (HPP)', 'BEBAN', 'DEBIT', 'HPP', 0, 1, 1, NULL),
(26, '6101', 'Beban Gaji', 'BEBAN', 'DEBIT', 'Beban Usaha', 0, 1, 1, NULL),
(27, '6102', 'Beban Sewa', 'BEBAN', 'DEBIT', 'Beban Usaha', 0, 1, 1, NULL),
(28, '6103', 'Beban Listrik & Air', 'BEBAN', 'DEBIT', 'Beban Usaha', 0, 1, 1, NULL),
(29, '6104', 'Beban Lain-lain', 'BEBAN', 'DEBIT', 'Beban Lain', 0, 1, 1, NULL),
(30, '6105', 'Beban Penyusutan', 'BEBAN', 'DEBIT', 'Beban Usaha', 0, 1, 1, NULL),
(31, '6201', 'Beban Selisih Kas (kurang)', 'BEBAN', 'DEBIT', 'Beban Lain', 0, 1, 1, NULL);

SET FOREIGN_KEY_CHECKS = 1;

-- ============================================================================
-- AKHIR DARI SKEMA DATABASE TOKOKU POS & INVENTORY
-- ============================================================================

DROP TABLE IF EXISTS transaction_payments;
CREATE TABLE transaction_payments (
	id INTEGER NOT NULL AUTO_INCREMENT,
	transaction_id INTEGER NOT NULL,
	payment_method ENUM('CASH','QRIS','DEBIT','CREDIT','SPLIT') NOT NULL,
	amount NUMERIC(15, 2) NOT NULL DEFAULT 0.00,
	pay_amount NUMERIC(15, 2) NOT NULL DEFAULT 0.00,
	reference_no VARCHAR(100),
	created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
	PRIMARY KEY (id),
	INDEX idx_tp_trx (transaction_id),
	FOREIGN KEY(transaction_id) REFERENCES transactions (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
