-- ============================================================================
-- SKEMA DATABASE MYSQL POS & INVENTORY (RETAIL STANDARD - MULTI SHIFT & EOD)
-- ============================================================================
-- Target Engine: MySQL 8.0+ (InnoDB)
-- Total Tabel  : 31 Tabel
-- Fitur Utama  : Planogram Rak, Display Load, Shift Kasir (X-Report), 
--                Close The Day (Z-Report), Price Tag Queue, Promotion Engine
-- ============================================================================

CREATE DATABASE IF NOT EXISTS `pos_inventory_db` DEFAULT CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
USE `pos_inventory_db`;

SET FOREIGN_KEY_CHECKS = 0;

-- ----------------------------------------------------------------------------
-- MODUL 1: OTENTIKASI, HAK AKSES & LOKASI STORE
-- ----------------------------------------------------------------------------

DROP TABLE IF EXISTS `roles`;
CREATE TABLE `roles` (
  `id` INT AUTO_INCREMENT PRIMARY KEY,
  `role_name` VARCHAR(50) NOT NULL UNIQUE,
  `permissions` JSON DEFAULT NULL COMMENT 'Daftar hak akses API/Menu',
  `created_at` DATETIME DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

DROP TABLE IF EXISTS `warehouses_stores`;
CREATE TABLE `warehouses_stores` (
  `id` INT AUTO_INCREMENT PRIMARY KEY,
  `code` VARCHAR(20) NOT NULL UNIQUE,
  `name` VARCHAR(100) NOT NULL,
  `type` ENUM('WAREHOUSE', 'STORE_FRONT') NOT NULL DEFAULT 'STORE_FRONT',
  `address` TEXT DEFAULT NULL,
  `is_active` TINYINT(1) DEFAULT 1,
  `created_at` DATETIME DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

DROP TABLE IF EXISTS `users`;
CREATE TABLE `users` (
  `id` INT AUTO_INCREMENT PRIMARY KEY,
  `role_id` INT NOT NULL,
  `warehouse_store_id` INT NOT NULL,
  `username` VARCHAR(50) NOT NULL UNIQUE,
  `password_hash` VARCHAR(255) NOT NULL,
  `full_name` VARCHAR(100) NOT NULL,
  `is_active` TINYINT(1) DEFAULT 1,
  `created_at` DATETIME DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT `fk_users_role` FOREIGN KEY (`role_id`) REFERENCES `roles` (`id`),
  CONSTRAINT `fk_users_store` FOREIGN KEY (`warehouse_store_id`) REFERENCES `warehouses_stores` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- ----------------------------------------------------------------------------
-- MODUL 2: KATALOG PRODUK & PLANOGRAM (RAK & LAYOUT TOKO)
-- ----------------------------------------------------------------------------

DROP TABLE IF EXISTS `categories`;
CREATE TABLE `categories` (
  `id` INT AUTO_INCREMENT PRIMARY KEY,
  `category_name` VARCHAR(100) NOT NULL,
  `parent_id` INT DEFAULT NULL,
  `created_at` DATETIME DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT `fk_category_parent` FOREIGN KEY (`parent_id`) REFERENCES `categories` (`id`) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

DROP TABLE IF EXISTS `units`;
CREATE TABLE `units` (
  `id` INT AUTO_INCREMENT PRIMARY KEY,
  `unit_name` VARCHAR(30) NOT NULL UNIQUE COMMENT 'Pcs, Pack, Box, Karton',
  `created_at` DATETIME DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

DROP TABLE IF EXISTS `racks_shelves`;
CREATE TABLE `racks_shelves` (
  `id` INT AUTO_INCREMENT PRIMARY KEY,
  `warehouse_store_id` INT NOT NULL,
  `zone` VARCHAR(10) NOT NULL COMMENT 'Zona A, B, C, Promo',
  `rack_code` VARCHAR(20) NOT NULL COMMENT 'Kode Rak A01, B02',
  `shelf_layer` INT NOT NULL COMMENT 'Tingkat Ambalan Rak 1, 2, 3',
  `capacity` INT DEFAULT 100,
  `created_at` DATETIME DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT `fk_rack_store` FOREIGN KEY (`warehouse_store_id`) REFERENCES `warehouses_stores` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

DROP TABLE IF EXISTS `products`;
CREATE TABLE `products` (
  `id` INT AUTO_INCREMENT PRIMARY KEY,
  `sku` VARCHAR(50) NOT NULL UNIQUE,
  `barcode` VARCHAR(50) NOT NULL UNIQUE,
  `name` VARCHAR(150) NOT NULL,
  `category_id` INT NOT NULL,
  `base_unit_id` INT NOT NULL,
  `buy_price` DECIMAL(15,2) NOT NULL DEFAULT 0.00,
  `sell_price` DECIMAL(15,2) NOT NULL DEFAULT 0.00,
  `min_warehouse_stock` INT DEFAULT 10,
  `min_display_stock` INT DEFAULT 5,
  `is_active` TINYINT(1) DEFAULT 1,
  `created_at` DATETIME DEFAULT CURRENT_TIMESTAMP,
  INDEX `idx_product_barcode` (`barcode`),
  CONSTRAINT `fk_product_category` FOREIGN KEY (`category_id`) REFERENCES `categories` (`id`),
  CONSTRAINT `fk_product_unit` FOREIGN KEY (`base_unit_id`) REFERENCES `units` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

DROP TABLE IF EXISTS `product_locations`;
CREATE TABLE `product_locations` (
  `id` INT AUTO_INCREMENT PRIMARY KEY,
  `product_id` INT NOT NULL,
  `rack_shelf_id` INT NOT NULL,
  `min_capacity` INT DEFAULT 5,
  `max_capacity` INT DEFAULT 30,
  `created_at` DATETIME DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT `fk_loc_product` FOREIGN KEY (`product_id`) REFERENCES `products` (`id`),
  CONSTRAINT `fk_loc_rack` FOREIGN KEY (`rack_shelf_id`) REFERENCES `racks_shelves` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- ----------------------------------------------------------------------------
-- MODUL 3: STOK TERPISAH (GUDANG VS RAK DISPLAY) & LOAD ITEM
-- ----------------------------------------------------------------------------

DROP TABLE IF EXISTS `product_stocks`;
CREATE TABLE `product_stocks` (
  `id` INT AUTO_INCREMENT PRIMARY KEY,
  `product_id` INT NOT NULL,
  `warehouse_store_id` INT NOT NULL,
  `rack_shelf_id` INT DEFAULT NULL COMMENT 'NULL jika berada di stok gudang utama',
  `stock_qty` INT NOT NULL DEFAULT 0,
  `updated_at` DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  UNIQUE KEY `uk_product_location` (`product_id`, `warehouse_store_id`, `rack_shelf_id`),
  CONSTRAINT `fk_stock_product` FOREIGN KEY (`product_id`) REFERENCES `products` (`id`),
  CONSTRAINT `fk_stock_store` FOREIGN KEY (`warehouse_store_id`) REFERENCES `warehouses_stores` (`id`),
  CONSTRAINT `fk_stock_rack` FOREIGN KEY (`rack_shelf_id`) REFERENCES `racks_shelves` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

DROP TABLE IF EXISTS `display_replenishment_requests`;
CREATE TABLE `display_replenishment_requests` (
  `id` INT AUTO_INCREMENT PRIMARY KEY,
  `request_no` VARCHAR(50) NOT NULL UNIQUE,
  `store_id` INT NOT NULL,
  `status` ENUM('PENDING', 'IN_TRANSFER', 'COMPLETED', 'CANCELLED') DEFAULT 'PENDING',
  `requested_by` INT NOT NULL,
  `approved_by` INT DEFAULT NULL,
  `created_at` DATETIME DEFAULT CURRENT_TIMESTAMP,
  `updated_at` DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  CONSTRAINT `fk_replenish_store` FOREIGN KEY (`store_id`) REFERENCES `warehouses_stores` (`id`),
  CONSTRAINT `fk_replenish_req_user` FOREIGN KEY (`requested_by`) REFERENCES `users` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

DROP TABLE IF EXISTS `display_replenishment_items`;
CREATE TABLE `display_replenishment_items` (
  `id` INT AUTO_INCREMENT PRIMARY KEY,
  `request_id` INT NOT NULL,
  `product_id` INT NOT NULL,
  `source_warehouse_id` INT NOT NULL,
  `target_rack_id` INT NOT NULL,
  `qty_requested` INT NOT NULL,
  `qty_transferred` INT DEFAULT 0,
  CONSTRAINT `fk_rep_item_req` FOREIGN KEY (`request_id`) REFERENCES `display_replenishment_requests` (`id`) ON DELETE CASCADE,
  CONSTRAINT `fk_rep_item_prod` FOREIGN KEY (`product_id`) REFERENCES `products` (`id`),
  CONSTRAINT `fk_rep_item_rack` FOREIGN KEY (`target_rack_id`) REFERENCES `racks_shelves` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

DROP TABLE IF EXISTS `inventory_logs`;
CREATE TABLE `inventory_logs` (
  `id` INT AUTO_INCREMENT PRIMARY KEY,
  `product_id` INT NOT NULL,
  `source_location_id` INT DEFAULT NULL,
  `target_location_id` INT DEFAULT NULL,
  `qty` INT NOT NULL,
  `movement_type` ENUM('PURCHASE_RECEIPT', 'DISPLAY_LOAD', 'CASHIER_SALE', 'SALES_RETURN', 'SUPPLIER_RETURN', 'STOCK_OPNAME') NOT NULL,
  `reference_no` VARCHAR(50) NOT NULL,
  `created_at` DATETIME DEFAULT CURRENT_TIMESTAMP,
  `created_by` INT NOT NULL,
  CONSTRAINT `fk_log_product` FOREIGN KEY (`product_id`) REFERENCES `products` (`id`),
  CONSTRAINT `fk_log_user` FOREIGN KEY (`created_by`) REFERENCES `users` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- ----------------------------------------------------------------------------
-- MODUL 4: PENGADAAN & PENERIMAAN BARANG (PROCUREMENT)
-- ----------------------------------------------------------------------------

DROP TABLE IF EXISTS `suppliers`;
CREATE TABLE `suppliers` (
  `id` INT AUTO_INCREMENT PRIMARY KEY,
  `code` VARCHAR(20) NOT NULL UNIQUE,
  `name` VARCHAR(100) NOT NULL,
  `phone` VARCHAR(30) DEFAULT NULL,
  `email` VARCHAR(100) DEFAULT NULL,
  `address` TEXT DEFAULT NULL,
  `bank_account` VARCHAR(100) DEFAULT NULL,
  `created_at` DATETIME DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

DROP TABLE IF EXISTS `purchase_orders`;
CREATE TABLE `purchase_orders` (
  `id` INT AUTO_INCREMENT PRIMARY KEY,
  `po_number` VARCHAR(50) NOT NULL UNIQUE,
  `supplier_id` INT NOT NULL,
  `order_date` DATE NOT NULL,
  `expected_date` DATE DEFAULT NULL,
  `status` ENUM('DRAFT', 'ORDERED', 'PARTIAL', 'RECEIVED', 'CANCELLED') DEFAULT 'DRAFT',
  `total_amount` DECIMAL(15,2) DEFAULT 0.00,
  `created_by` INT NOT NULL,
  `created_at` DATETIME DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT `fk_po_supplier` FOREIGN KEY (`supplier_id`) REFERENCES `suppliers` (`id`),
  CONSTRAINT `fk_po_user` FOREIGN KEY (`created_by`) REFERENCES `users` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

DROP TABLE IF EXISTS `purchase_order_details`;
CREATE TABLE `purchase_order_details` (
  `id` INT AUTO_INCREMENT PRIMARY KEY,
  `po_id` INT NOT NULL,
  `product_id` INT NOT NULL,
  `qty_ordered` INT NOT NULL,
  `qty_received` INT DEFAULT 0,
  `buy_price` DECIMAL(15,2) NOT NULL,
  `subtotal` DECIMAL(15,2) NOT NULL,
  CONSTRAINT `fk_pod_po` FOREIGN KEY (`po_id`) REFERENCES `purchase_orders` (`id`) ON DELETE CASCADE,
  CONSTRAINT `fk_pod_product` FOREIGN KEY (`product_id`) REFERENCES `products` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

DROP TABLE IF EXISTS `goods_receipts`;
CREATE TABLE `goods_receipts` (
  `id` INT AUTO_INCREMENT PRIMARY KEY,
  `gr_number` VARCHAR(50) NOT NULL UNIQUE,
  `po_id` INT NOT NULL,
  `supplier_id` INT NOT NULL,
  `receive_date` DATE NOT NULL,
  `target_warehouse_id` INT NOT NULL,
  `invoice_number` VARCHAR(50) DEFAULT NULL,
  `received_by` INT NOT NULL,
  `created_at` DATETIME DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT `fk_gr_po` FOREIGN KEY (`po_id`) REFERENCES `purchase_orders` (`id`),
  CONSTRAINT `fk_gr_supplier` FOREIGN KEY (`supplier_id`) REFERENCES `suppliers` (`id`),
  CONSTRAINT `fk_gr_warehouse` FOREIGN KEY (`target_warehouse_id`) REFERENCES `warehouses_stores` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

DROP TABLE IF EXISTS `goods_receipt_details`;
CREATE TABLE `goods_receipt_details` (
  `id` INT AUTO_INCREMENT PRIMARY KEY,
  `gr_id` INT NOT NULL,
  `product_id` INT NOT NULL,
  `qty_received` INT NOT NULL,
  `buy_price` DECIMAL(15,2) NOT NULL,
  `subtotal` DECIMAL(15,2) NOT NULL,
  CONSTRAINT `fk_grd_gr` FOREIGN KEY (`gr_id`) REFERENCES `goods_receipts` (`id`) ON DELETE CASCADE,
  CONSTRAINT `fk_grd_product` FOREIGN KEY (`product_id`) REFERENCES `products` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

DROP TABLE IF EXISTS `supplier_returns`;
CREATE TABLE `supplier_returns` (
  `id` INT AUTO_INCREMENT PRIMARY KEY,
  `return_no` VARCHAR(50) NOT NULL UNIQUE,
  `gr_id` INT NOT NULL,
  `supplier_id` INT NOT NULL,
  `return_date` DATE NOT NULL,
  `reason` TEXT DEFAULT NULL,
  `status` ENUM('PENDING', 'APPROVED', 'COMPLETED') DEFAULT 'PENDING',
  `created_by` INT NOT NULL,
  `created_at` DATETIME DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT `fk_sr_gr` FOREIGN KEY (`gr_id`) REFERENCES `goods_receipts` (`id`),
  CONSTRAINT `fk_sr_supplier` FOREIGN KEY (`supplier_id`) REFERENCES `suppliers` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

DROP TABLE IF EXISTS `supplier_return_details`;
CREATE TABLE `supplier_return_details` (
  `id` INT AUTO_INCREMENT PRIMARY KEY,
  `return_id` INT NOT NULL,
  `product_id` INT NOT NULL,
  `qty` INT NOT NULL,
  `buy_price` DECIMAL(15,2) NOT NULL,
  `subtotal` DECIMAL(15,2) NOT NULL,
  CONSTRAINT `fk_srd_return` FOREIGN KEY (`return_id`) REFERENCES `supplier_returns` (`id`) ON DELETE CASCADE,
  CONSTRAINT `fk_srd_product` FOREIGN KEY (`product_id`) REFERENCES `products` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- ----------------------------------------------------------------------------
-- MODUL 5: PROMOSI & PRICE TAG RAK
-- ----------------------------------------------------------------------------

DROP TABLE IF EXISTS `promotions`;
CREATE TABLE `promotions` (
  `id` INT AUTO_INCREMENT PRIMARY KEY,
  `promo_code` VARCHAR(30) NOT NULL UNIQUE,
  `promo_name` VARCHAR(100) NOT NULL,
  `promo_type` ENUM('PERCENT_DISCOUNT', 'NOMINAL_DISCOUNT', 'BUY_X_GET_Y', 'TIER_DISCOUNT') NOT NULL,
  `start_date` DATETIME NOT NULL,
  `end_date` DATETIME NOT NULL,
  `min_purchase_amount` DECIMAL(15,2) DEFAULT 0.00,
  `is_active` TINYINT(1) DEFAULT 1,
  `created_at` DATETIME DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

DROP TABLE IF EXISTS `promotion_items`;
CREATE TABLE `promotion_items` (
  `id` INT AUTO_INCREMENT PRIMARY KEY,
  `promotion_id` INT NOT NULL,
  `product_id` INT NOT NULL,
  `discount_val` DECIMAL(15,2) DEFAULT 0.00,
  `buy_qty` INT DEFAULT 1,
  `get_qty` INT DEFAULT 0,
  `get_product_id` INT DEFAULT NULL,
  CONSTRAINT `fk_pi_promo` FOREIGN KEY (`promotion_id`) REFERENCES `promotions` (`id`) ON DELETE CASCADE,
  CONSTRAINT `fk_pi_product` FOREIGN KEY (`product_id`) REFERENCES `products` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

DROP TABLE IF EXISTS `price_tags_queue`;
CREATE TABLE `price_tags_queue` (
  `id` INT AUTO_INCREMENT PRIMARY KEY,
  `product_id` INT NOT NULL,
  `rack_shelf_id` INT NOT NULL,
  `price_type` ENUM('NORMAL', 'PROMOTIONAL') DEFAULT 'NORMAL',
  `old_price` DECIMAL(15,2) NOT NULL,
  `new_price` DECIMAL(15,2) NOT NULL,
  `status` ENUM('PENDING', 'PRINTED') DEFAULT 'PENDING',
  `created_at` DATETIME DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT `fk_ptq_product` FOREIGN KEY (`product_id`) REFERENCES `products` (`id`),
  CONSTRAINT `fk_ptq_rack` FOREIGN KEY (`rack_shelf_id`) REFERENCES `racks_shelves` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- ----------------------------------------------------------------------------
-- MODUL 6: PERTANGGUNGJAWABAN KASIR & SESI SHIFT (POS SHIFT MANAGEMENT)
-- ----------------------------------------------------------------------------

DROP TABLE IF EXISTS `daily_closings`;
CREATE TABLE `daily_closings` (
  `id` INT AUTO_INCREMENT PRIMARY KEY,
  `closing_no` VARCHAR(50) NOT NULL UNIQUE,
  `store_id` INT NOT NULL,
  `closing_date` DATE NOT NULL,
  `total_shifts` INT DEFAULT 0,
  `total_transactions` INT DEFAULT 0,
  `grand_total_sales` DECIMAL(15,2) DEFAULT 0.00,
  `total_cash` DECIMAL(15,2) DEFAULT 0.00,
  `total_qris` DECIMAL(15,2) DEFAULT 0.00,
  `total_debit` DECIMAL(15,2) DEFAULT 0.00,
  `total_credit` DECIMAL(15,2) DEFAULT 0.00,
  `total_discounts` DECIMAL(15,2) DEFAULT 0.00,
  `total_taxes` DECIMAL(15,2) DEFAULT 0.00,
  `total_refunds` DECIMAL(15,2) DEFAULT 0.00,
  `total_cash_float` DECIMAL(15,2) DEFAULT 0.00,
  `total_cash_dropped_to_bank` DECIMAL(15,2) DEFAULT 0.00,
  `total_discrepancy` DECIMAL(15,2) DEFAULT 0.00,
  `closed_by` INT NOT NULL,
  `approved_by_owner` DATETIME DEFAULT NULL,
  `status` ENUM('CLOSED', 'AUDITED', 'LOCKED') DEFAULT 'CLOSED',
  `notes` TEXT DEFAULT NULL,
  `created_at` DATETIME DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT `fk_dc_store` FOREIGN KEY (`store_id`) REFERENCES `warehouses_stores` (`id`),
  CONSTRAINT `fk_dc_user` FOREIGN KEY (`closed_by`) REFERENCES `users` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

DROP TABLE IF EXISTS `shift_logs`;
CREATE TABLE `shift_logs` (
  `id` INT AUTO_INCREMENT PRIMARY KEY,
  `shift_number` VARCHAR(20) NOT NULL COMMENT 'Shift 1, Shift 2, Shift 3',
  `register_no` VARCHAR(20) NOT NULL DEFAULT 'POS-01',
  `store_id` INT NOT NULL,
  `user_id` INT NOT NULL,
  `start_time` DATETIME NOT NULL,
  `end_time` DATETIME DEFAULT NULL,
  `initial_cash_float` DECIMAL(15,2) NOT NULL DEFAULT 0.00,
  `expected_cash_end` DECIMAL(15,2) DEFAULT 0.00,
  `actual_cash_counted` DECIMAL(15,2) DEFAULT 0.00,
  `discrepancy_amount` DECIMAL(15,2) DEFAULT 0.00,
  `discrepancy_note` TEXT DEFAULT NULL,
  `total_cash_sales` DECIMAL(15,2) DEFAULT 0.00,
  `total_qris_sales` DECIMAL(15,2) DEFAULT 0.00,
  `total_debit_sales` DECIMAL(15,2) DEFAULT 0.00,
  `total_credit_sales` DECIMAL(15,2) DEFAULT 0.00,
  `total_vouchers` DECIMAL(15,2) DEFAULT 0.00,
  `total_refunds` DECIMAL(15,2) DEFAULT 0.00,
  `status` ENUM('OPEN', 'CLOSED', 'VERIFIED_BY_SUPERVISOR') DEFAULT 'OPEN',
  `verified_by` INT DEFAULT NULL,
  `created_at` DATETIME DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT `fk_shift_store` FOREIGN KEY (`store_id`) REFERENCES `warehouses_stores` (`id`),
  CONSTRAINT `fk_shift_user` FOREIGN KEY (`user_id`) REFERENCES `users` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

DROP TABLE IF EXISTS `daily_closing_shifts`;
CREATE TABLE `daily_closing_shifts` (
  `id` INT AUTO_INCREMENT PRIMARY KEY,
  `daily_closing_id` INT NOT NULL,
  `shift_log_id` INT NOT NULL,
  CONSTRAINT `fk_dcs_closing` FOREIGN KEY (`daily_closing_id`) REFERENCES `daily_closings` (`id`) ON DELETE CASCADE,
  CONSTRAINT `fk_dcs_shift` FOREIGN KEY (`shift_log_id`) REFERENCES `shift_logs` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

DROP TABLE IF EXISTS `cash_movements`;
CREATE TABLE `cash_movements` (
  `id` INT AUTO_INCREMENT PRIMARY KEY,
  `shift_id` INT NOT NULL,
  `movement_type` ENUM('FLOAT_ADD', 'PAID_OUT', 'CASH_DROP') NOT NULL,
  `amount` DECIMAL(15,2) NOT NULL,
  `notes` TEXT DEFAULT NULL,
  `created_at` DATETIME DEFAULT CURRENT_TIMESTAMP,
  `created_by` INT NOT NULL,
  CONSTRAINT `fk_cm_shift` FOREIGN KEY (`shift_id`) REFERENCES `shift_logs` (`id`),
  CONSTRAINT `fk_cm_user` FOREIGN KEY (`created_by`) REFERENCES `users` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

DROP TABLE IF EXISTS `customers`;
CREATE TABLE `customers` (
  `id` INT AUTO_INCREMENT PRIMARY KEY,
  `customer_code` VARCHAR(30) NOT NULL UNIQUE,
  `name` VARCHAR(100) NOT NULL,
  `phone` VARCHAR(30) DEFAULT NULL,
  `member_points` INT DEFAULT 0,
  `created_at` DATETIME DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

DROP TABLE IF EXISTS `transactions`;
CREATE TABLE `transactions` (
  `id` INT AUTO_INCREMENT PRIMARY KEY,
  `transaction_no` VARCHAR(50) NOT NULL UNIQUE,
  `shift_id` INT NOT NULL,
  `daily_closing_id` INT DEFAULT NULL COMMENT 'Terisi otomatis saat End of Day dilakukan',
  `store_id` INT NOT NULL,
  `user_id` INT NOT NULL,
  `customer_id` INT DEFAULT NULL,
  `subtotal` DECIMAL(15,2) NOT NULL,
  `discount_promo` DECIMAL(15,2) DEFAULT 0.00,
  `tax` DECIMAL(15,2) DEFAULT 0.00,
  `grand_total` DECIMAL(15,2) NOT NULL,
  `payment_method` ENUM('CASH', 'QRIS', 'DEBIT', 'CREDIT') NOT NULL,
  `pay_amount` DECIMAL(15,2) NOT NULL,
  `change_amount` DECIMAL(15,2) DEFAULT 0.00,
  `status` ENUM('COMPLETED', 'VOID', 'RETURNED') DEFAULT 'COMPLETED',
  `created_at` DATETIME DEFAULT CURRENT_TIMESTAMP,
  INDEX `idx_trans_no` (`transaction_no`),
  INDEX `idx_trans_shift` (`shift_id`),
  CONSTRAINT `fk_trx_shift` FOREIGN KEY (`shift_id`) REFERENCES `shift_logs` (`id`),
  CONSTRAINT `fk_trx_closing` FOREIGN KEY (`daily_closing_id`) REFERENCES `daily_closings` (`id`),
  CONSTRAINT `fk_trx_store` FOREIGN KEY (`store_id`) REFERENCES `warehouses_stores` (`id`),
  CONSTRAINT `fk_trx_user` FOREIGN KEY (`user_id`) REFERENCES `users` (`id`),
  CONSTRAINT `fk_trx_customer` FOREIGN KEY (`customer_id`) REFERENCES `customers` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

DROP TABLE IF EXISTS `transaction_details`;
CREATE TABLE `transaction_details` (
  `id` INT AUTO_INCREMENT PRIMARY KEY,
  `transaction_id` INT NOT NULL,
  `product_id` INT NOT NULL,
  `rack_shelf_id` INT DEFAULT NULL,
  `qty` INT NOT NULL,
  `sell_price` DECIMAL(15,2) NOT NULL,
  `discount_amount` DECIMAL(15,2) DEFAULT 0.00,
  `subtotal` DECIMAL(15,2) NOT NULL,
  CONSTRAINT `fk_td_trx` FOREIGN KEY (`transaction_id`) REFERENCES `transactions` (`id`) ON DELETE CASCADE,
  CONSTRAINT `fk_td_product` FOREIGN KEY (`product_id`) REFERENCES `products` (`id`),
  CONSTRAINT `fk_td_rack` FOREIGN KEY (`rack_shelf_id`) REFERENCES `racks_shelves` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- ----------------------------------------------------------------------------
-- MODUL 7: RETUR PENJUALAN KONSUMEN (SALES RETURN)
-- ----------------------------------------------------------------------------

DROP TABLE IF EXISTS `sales_returns`;
CREATE TABLE `sales_returns` (
  `id` INT AUTO_INCREMENT PRIMARY KEY,
  `return_no` VARCHAR(50) NOT NULL UNIQUE,
  `transaction_id` INT NOT NULL,
  `shift_id` INT NOT NULL,
  `customer_id` INT DEFAULT NULL,
  `return_date` DATETIME DEFAULT CURRENT_TIMESTAMP,
  `refund_type` ENUM('CASH', 'EXCHANGE_ITEM', 'STORE_CREDIT') NOT NULL,
  `total_refund` DECIMAL(15,2) NOT NULL,
  `reason` TEXT DEFAULT NULL,
  `processed_by` INT NOT NULL,
  CONSTRAINT `fk_sr_trx` FOREIGN KEY (`transaction_id`) REFERENCES `transactions` (`id`),
  CONSTRAINT `fk_sr_shift` FOREIGN KEY (`shift_id`) REFERENCES `shift_logs` (`id`),
  CONSTRAINT `fk_sr_user` FOREIGN KEY (`processed_by`) REFERENCES `users` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

DROP TABLE IF EXISTS `sales_return_details`;
CREATE TABLE `sales_return_details` (
  `id` INT AUTO_INCREMENT PRIMARY KEY,
  `return_id` INT NOT NULL,
  `transaction_detail_id` INT NOT NULL,
  `product_id` INT NOT NULL,
  `qty` INT NOT NULL,
  `refund_price` DECIMAL(15,2) NOT NULL,
  `item_condition` ENUM('GOOD_BACK_TO_STOCK', 'DAMAGED_SCRAP') NOT NULL,
  CONSTRAINT `fk_srd_sr` FOREIGN KEY (`return_id`) REFERENCES `sales_returns` (`id`) ON DELETE CASCADE,
  CONSTRAINT `fk_srd_td` FOREIGN KEY (`transaction_detail_id`) REFERENCES `transaction_details` (`id`),
  CONSTRAINT `fk_srd_prod` FOREIGN KEY (`product_id`) REFERENCES `products` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

SET FOREIGN_KEY_CHECKS = 1;

-- ============================================================================
-- SEEDER DATA AWAL (INITIAL SYSTEM DATA)
-- ============================================================================

INSERT INTO `roles` (`id`, `role_name`, `permissions`) VALUES
(1, 'Super Admin', '{"all": true}'),
(2, 'Store Manager', '{"pos": true, "inventory": true, "reports": true, "eod": true}'),
(3, 'Cashier', '{"pos": true, "shift": true}'),
(4, 'Warehouse Staff', '{"inventory": true, "replenishment": true, "receiving": true}');

INSERT INTO `warehouses_stores` (`id`, `code`, `name`, `type`, `address`) VALUES
(1, 'WH-MAIN', 'Gudang Utama Pusat', 'WAREHOUSE', 'Jl. Industri No. 45, Jakarta'),
(2, 'STORE-01', 'Toko Minimarket Cabang 1', 'STORE_FRONT', 'Jl. Merdeka No. 12, Jakarta');

-- Default Password for users is: Admin123 (Bcrypt hash mock)
INSERT INTO `users` (`id`, `role_id`, `warehouse_store_id`, `username`, `password_hash`, `full_name`) VALUES
(1, 1, 1, 'admin', '$2b$12$eImiTXuWVxfM37uY4JANjOL.88T8XKTpWGp7R7m2qJ/384R04K.W6', 'Super Administrator'),
(2, 2, 2, 'manager1', '$2b$12$eImiTXuWVxfM37uY4JANjOL.88T8XKTpWGp7R7m2qJ/384R04K.W6', 'Budi Store Manager'),
(3, 3, 2, 'kasir1', '$2b$12$eImiTXuWVxfM37uY4JANjOL.88T8XKTpWGp7R7m2qJ/384R04K.W6', 'Siti Kasir Shift 1');

INSERT INTO `categories` (`id`, `category_name`, `parent_id`) VALUES
(1, 'Makanan & Minuman', NULL),
(2, 'Minuman Ringan', 1),
(3, 'Kebutuhan Rumah Tangga', NULL);

INSERT INTO `units` (`id`, `unit_name`) VALUES
(1, 'Pcs'), (2, 'Pack'), (3, 'Karton');

INSERT INTO `racks_shelves` (`id`, `warehouse_store_id`, `zone`, `rack_code`, `shelf_layer`, `capacity`) VALUES
(1, 2, 'A', 'R-A01', 1, 50),
(2, 2, 'A', 'R-A01', 2, 50),
(3, 2, 'B', 'R-B01', 1, 30);

INSERT INTO `products` (`id`, `sku`, `barcode`, `name`, `category_id`, `base_unit_id`, `buy_price`, `sell_price`, `min_warehouse_stock`, `min_display_stock`) VALUES
(1, 'SKU-001', '8991001001', 'Minuman Teh Melati 500ml', 2, 1, 3000.00, 5000.00, 100, 20),
(2, 'SKU-002', '8991001002', 'Sabun Mandi Antiseptik 100g', 3, 1, 4000.00, 6500.00, 80, 15);

-- Stok awal: Produk 1 ada 200 di Gudang, 25 di Rak Display
INSERT INTO `product_stocks` (`product_id`, `warehouse_store_id`, `rack_shelf_id`, `stock_qty`) VALUES
(1, 1, NULL, 200),
(1, 2, 1, 25),
(2, 1, NULL, 150),
(2, 2, 3, 18);