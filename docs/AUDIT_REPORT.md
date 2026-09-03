# LAPORAN AUDIT MENYELURUH — TOKOKU POS & Retail Inventory

**Tanggal audit:** 2 September 2026
**Metode:** Inspeksi berbasis bukti langsung (kode, query eksak `COUNT(*)`/`EXPLAIN ANALYZE`, riwayat git, pengujian subset). Tidak ada eksekusi perbaikan/modifikasi kode selama audit (sesuai batasan).
**Sumber acuan:** `app/models.py`, `app/routers/*.py`, `desktop/views/*.py`, `main.py`, `app/auth.py`, `PRD.md`, `ERD.md`, `FRONTEND.md`, `BACKEND.md`, `WORKFLOW.md`.

---

## 1. Ringkasan Eksekutif (berbasis Fase 0 — Ground Truth Database)

### 1.1 Konfigurasi Aktif (`.env`)
| Item | Nilai | Catatan |
|---|---|---|
| `DATABASE_URL` | `mysql+pymysql://root@localhost:3306/pos_inventory_db` | DB produksi aktif |
| `SECRET_KEY` | `tokoku_retail_super_secret_jwt_key_2026_tokoku_retail` | Dulu pernah terekspos di riwayat git (diakui commit `4cc55bc`) |
| `DEBUG` | `True` | Melemahkan penjaga fail-fast SECRET_KEY |

### 1.2 Keadaan Database (bukti `COUNT(*)` eksak)
- MySQL lokal menghasilkan **2 database** `pos_inventory_*`: `pos_inventory_db` (produksi, **aktif**, 41 tabel, ±340,6 MB) dan `pos_inventory_test` (isolation test yang dibuat `tests/conftest.py`, 39 tabel, **0 baris**). Database staging lama (`pos_inventory_staging_test`) **tidak ada lagi** → isu insiden lama tuntas.
- **Jumlah baris kunci (COUNT(*) eksak):** `transactions`=127.397, `transaction_details`=490.727, `stock_movements`=557.691, `purchase_orders`=5.870, `purchase_order_details`=57.089, `goods_receipts`=5.870, `goods_receipt_details`=57.089, `sales_returns`=196, `purchase_returns`=1.081, `stock_opname_sessions`=1.531, `stock_opname_items`=7.558, `shift_logs`=2.285, `warehouses_stores`=1, `pos_terminals`=1.
- **Data terakhir transaksi 27-Agu-2026** (dashboard hari ini 0). Dikonfirmasi pengguna: wajar (toko libur).
- **Nilai kosong (bukan bug):** `accounts_payable`, `accounts_receivable`, `daily_closings`, `monthly_closings`, `cash_movements`, `monthly_stock_balances`. Konfirmasi pengguna: AP/AR memang boleh kosong — fitur hutang (TEMPO) dan piutang (CREDIT) belum pernah digunakan; hook kondisional (`procurement_router.py:866`, `pos_router.py:438`) benar; 1 baris AP yang pernah ada adalah data uji yang sudah dihapus.

### 1.3 Temuan Data Penting
- **34 transaksi `COMPLETED` tanpa baris detail** — total Rp1.534.400, tersebar di 33 hari berbeda (2025-03-07 s.d. 2026-08-06), nilai terbesar Rp266.000. Pola menyebar, bukan satu kejadian massal.
- **247 transaksi `COMPLETED` yang `grand_total` ≠ jumlah `subtotal` detail** — 211 lebih kecil di header, 36 lebih besar. Selisih bersih **Rp10.249.248** (detail lebih besar), selisih absolut **Rp13.524.048**; rentang 2025-02-28 s.d. 2026-08-18. Transaksi mismatch rata-rata punya **8,1 baris detail** vs normal **3,9 baris**.
- **Konsistensi POSITIF:** `goods_receipts.total_amount` = `purchase_orders.grand_total` untuk **seluruh 5.870 pasang** (Rp8.833.374.758, 0 mismatch). Tidak ada duplikat `transaction_no`, tidak ada duplikat `idempotency_key`, tidak ada referensi shift yatim.
- **Deduplikasi Master Kategori (93 baris `t_kat` ➡️ 92 baris `categories`):** Ditemukan 2 baris pada sumber dengan nama yang sama persis yaitu `DETERGEN` (`kd_kat: 067` terpakai di 106 produk, dan `kd_kat: 068` terpakai di 0 produk). Sistem migrasi secara cerdas menyatukan keduanya menjadi 1 baris kategori unik (`id: 69`) tanpa kehilangan relasi data, dengan seluruh 93 entri mapping relasi tercatat utuh di `_legacy_id_mapping`.
- **Rentang data transaksi:** 2025-02-07 s.d. 2026-08-26 (lajur produksi ±19 bulan; 127.397 transaksi).

---

## 2. Skor Audit per Dimensi (Skala 1–10)

| Dimensi | Skor | Ringkasan |
|---|---|---|
| **Backend** (BAG 1) | **6 / 10** | Arsitektur & atomisitas kuat, tetapi ada **temuan keamanan kritis (SECRET_KEY terbuka + DEBUG=True)** dan celah RBAC pada alur opname/sync |
| **Performa** (BAG 2) | **8 / 10** | Index & query optimal (EXPLAIN terbukti); celah: slow-query log OFF, fallback SQLite senyap |
| **Frontend** (BAG 3) | **7 / 10** | Struktur & pintasan terdokumentasi akurat; konsistensi warna (token) belum diadopsi penuh |
| **Kualitas** (BAG 4) | **7 / 10** | Test ada & lulus; logika tidak terduplikasi; kelemahan: constraint dependency kedaluwarsa |
| **Rata-rata** | **7 / 10** | Kokoh untuk skala toko tunggal; prioritas perbaikan di keamanan & kontrol finansial |

---

## 3. Temuan Paling Kritis (Diurutkan Berdasarkan Risiko)

### 🔴 CRITICAL
1. **SECRET_KEY berisiko dapat diforgery.** Nilai `tokoku_retail_super_secret_jwt_key_2026_tokoku_retail` sudah **pernah terekspos di riwayat git** (diakui dalam message commit `4cc55bc` "which was exposed in git history"), masih dipakai di `.env`, dan **`DEBUG=True` mem-bypass penjaga fail-fast** `main.py` yang hanya aktif saat non-DEBUG. Siapa saja yang mengetahui riwayat repo dapat memalsukan token JWT (HS256) untuk role `Admin`. Blacklist `_INSECURE_SECRET_KEYS` di `app/config.py` juga **belum memuat nilai itu**.

### 🟠 HIGH
2. **Seluruh alur Stock Opname (write) dapat berjalan tanpa autentikasi.** Endpoint `POST /api/inventory/opname/{id}/count`, `/add-item`, `/lock-draft`, `/revisions`, dan `/finalize` memakai `get_current_user_optional` → dengan tidak mengirim token, server menjawab `current_user = None`; saat finalisasi stok disesuaikan dengan aktor fallback `session.created_by or 1`. Berisiko manipulasi saldo stok oleh siapa pun di jaringan LAN (dengan menebak `session_id` berurutan).
3. **Modul sync melampaui RBAC.** `POST /api/sync/mirror-to-sqlite` dan `POST /api/sync/upload-offline-trxs` hanya menuntut sembarang user login (`get_current_user`). Akibatnya akun kasir dapat: (a) **menyalin seluruh database** ke file SQLite (jalur eksfiltrasi), dan (b) **menginjeksi transaksi offline** ke produksi tanpa persetujuan admin.

### 🟡 MEDIUM
4. **Token Telegram bot tersimpan plaintext di disk.** `station_config.json` berisi `telegram_bot_token` nyata. File ini **tidak ter-track** (di `.gitignore:101`, 0 kemunculan di git history) sehingga bukan leak commit; namun tetap live secret di disk — berisiko bila folder digandakan/disusupi.
5. **247 transaksi dengan nilai `grand_total` tidak konsisten** terhadap detail (±Rp13,5juta absolut). Pola 8,1 baris detail menunjukkan kaitan dengan keranjang besar; perlu konfirmasi manual & audit barang.
6. **Tidak ada kontrol tutup kas/keuangan harian.** 2.285 shift semuanya `OPEN`, `daily_closings=0`, `monthly_closings=0`, `cash_movements=0`, dan `daily_stock_balances` hanya berisi **1 snapshot (2026-09-01)**. Fitur EOD/EOM/cash-movement tersedia di kode (route `eod_router`) tetapi **belum pernah dijalankan** → tidak ada verifikasi kas harian maupun rekonsiliasi stok rutin.

### 🟢 LOW
7. **Token desain warna belum diadopsi penuh** — 1.087 heksadesimal hardcode di modul `desktop/` (tertinggi: `procurement_po_view` 87, `pricetag_view` 85, `procurement_return_view` 76, `procurement_gr_view` 76).
8. **Monitoring database buta** — `slow_query_log` = `OFF`. Tidak ada jejak query lambat potensial.
9. **Constraint dependency kedaluwarsa** — `bcrypt` 5.0.0 (require `<5.0`), `pytest` 9.1.1 (require `<9.0`), `customtkinter` 6.0.0 (require `<6.0`) melampaui batas atas `requirements.txt`; `pytest-timeout` terdaftar tetapi tidak terpasang.

---

## 4. Tabel Detail Per Bagian

### 4.1 BAGIAN 1 — Backend

| Area | Temuan | Bukti | Risiko | Rekomendasi |
|---|---|---|---|---|
| Skema | ERD ↔ `models.py` ↔ DB **100% akurat** (39 tabel model & ERD; DB 41 = 39 + `_legacy_id_mapping` + `legacy_migration_archive` milik tool migrasi) | diff set: model^ERD = `∅`, DB−model = ∅ | Rendah | — (pertahankan) |
| Keamanan | SECRET_KEY terekspos history masih dipakai; DEBUG=True melewati fail-fast; blacklist belum lengkap | `app/config.py:8-13`; `main.py` guard `if not settings.DEBUG`; `git show 4cc55bc` (nilai ada di diff `+`); `.env:9,17`; `DEBUG=True` | **Kritikal** | Rotasi SECRET_KEY acak (≥32 byte), set `DEBUG=False` di produksi, tambahkan nilai ke blacklist + penjaga di config |
| RBAC | Semua 14 router terpetakan; mayoritas `require_role` exact-match (Admin bypass terpelihara). Gap: opname write & sync | scan seluruh endpoint (`dep`) di `app/routers/*.py`; `inventory_router.py` finalize via `get_current_user_optional`; `sync_router.py` `get_current_user` | **Tinggi** | Wajibkan `require_role` (Admin/Supervisor) untuk finalize/count-write & sync writes |
| Validasi input | Hanya **4 dari 182** field numerik memakai `Field(gt=/ge=)`; sisanya validasi manual per-endpoint | `app/schemas.py` (`Field()` 4/182) | Sedang | Pindahkan `gt=0/ge=0` ke schema untuk qty & uang |
| Atomisitas | Pola unit-of-work dengan `with_for_update()` + canonical lock ordering + bounded retry (deadlock 1213/1205) pada checkout/GR/finalize | `pos_router.py:307-343`, `inventory_router.py:771` | Rendah | — (pertahankan) |
| Penanganan error | 4 handler terpusat (`HTTPException`, `RequestValidationError`, `IntegrityError`, generic) + `request_id`; hanya **1** `except: pass` di repositori router | `main.py:99-178`; `procurement_router.py:543` | Rendah | Ganti `except: pass` parse tanggal dengan respons 400 |
| Konsistensi data | **34** trx COMPLETED tanpa detail; **247** trx mismatch grand_total vs detail (selisih Rp10,25jt net / Rp13,52jt abs) | query SQL di ringkasan §1.3 | **Sedang-Tinggi** | Audit stok & laporan setelah dua kasus; tambahkan invariant check harian |
| Konsistensi data | GR = PO total **0 mismatch**; tanpa duplikat no/idempotency; 0 shift yatim | query agregat | Rendah | — (pertahankan) |

### 4.2 BAGIAN 2 — Performa

| Area | Temuan | Bukti | Risiko | Rekomendasi |
|---|---|---|---|---|
| Indeks | Cakupan kuat untuk semua tabel besar (transactions 11 idx, stock_movements 9 idx, sales_returns 7 idx) | `SHOW INDEX` | Rendah | — |
| Query utama | Dashboard today: index range scan, 0,017 ms; daftar trx 1 bulan: 30 baris via index, 0,14 ms | `EXPLAIN ANALYZE` | Rendah | — |
| Pool | MySQL `max_connections=151`; pool app 30+50=80 (pre-ping, recycle 1800, timeout 30) | `database.py` | Rendah | — |
| Monitoring | `slow_query_log = OFF`, `long_query_time = 10s` | `SHOW VARIABLES` | Sedang | Aktifkan slow log utk deteksi regresi |
| EOD snapshot | `generate_daily_stock_snapshot` memakai agregasi Python (`.all()` per hari) + single-batch agg `IN(...)` untuk opening (APP-001) — layak di volume saat ini (±557k mutasi/19 bulan) | `inventory_ledger_service.py:140-260` | Rendah-Sedang | Pertimbangkan agregasi servernya GROUP BY bila volume naik |
| Fallback DB | Bila MySQL gagal, koneksi **senyap pindah ke SQLite** `tokoku.db` — berisiko data terpisah tanpa sadar | `database.py:10-44` | Sedang | Tampilkan banner degradasi + peringatan log |
| Backup | Task `TOKOKU_Database_AutoBackup` **terdaftar & Ready** (daily 23:00) — sesuai NFR-15 | `schtasks /query` | Rendah | — (pertahankan) |
| Ukuran DB | ±340,6 MB; terbesar `stock_movements` 83,6+102,8 MB | `information_schema` | Rendah | — |

### 4.3 BAGIAN 3 — Frontend

| Area | Temuan | Bukti | Risiko | Rekomendasi |
|---|---|---|---|---|
| Shortcut | Global (F1/F2/Ctrl+B/F4/F8/F11/Escape), dialog bayar (F4/F8/F9/F12/Enter), POS (F4-F10/F12/Del) **cocok persis** dgn FRONTEND.md; ref lokasi `971-979` benar | `FRONTEND.md §7` vs `main_window.py:971`, `pos_view.py:858-869` | Rendah | — |
| Konflik binding | Tidak ada `bind_all` global; hanya MouseWheel scoped dgn Enter/Leave unbind; POS memakai widget-level + guard aktif | `desktop/` grep `bind_all`; `main_window.py` | Rendah | — |
| Konsistensi warna | **1.087 hex hardcode** di `desktop/`; token `styles.py` (67 konstanta) belum diadopsi penuh; `main_window.py` memakai token sebagian (`BG_SIDEBAR_TEAL`) + hex langsung | `grep -r hex` di views; `main_window.py:358-731` | Sedang | Migrasi bertahap ke token; PATOK contoh `report_sales_view` |
| Kolom tabel | Lebar kolom POS & laporan wajar (barcode 140, name 340, dst.), tidak ditemukan terpotong | `pos_view.py:113-118`, `report_sales_view.py:134-141,488-498` | Rendah | — |
| Terminologi | Bahasa Indonesia konsisten ("Uang Diterima", "PEMBAYARAN TUNAI/NON-TUNAI") | `pos_view.py:312-797` | Rendah | — |

### 4.4 BAGIAN 4 — Kualitas

| Area | Temuan | Bukti | Risiko | Rekomendasi |
|---|---|---|---|---|
| Test | 43 file (42 `test_*` + `conftest`); smoke subset **14 passed, 1 skipped** (thermal butuh printer) | `pytest test_ap_ar_models test_barcode test_table_paginator test_thermal` | Rendah | Sesuai klaim "±40" |
| Duplikasi logika | `recalculate_status()` **tunggal** di model (`models.py:997,1063`), dipanggil router (`accounting_router.py:344,499`); GUI hanya baca `remaining_amount` | grep `recalculate_status` | Rendah | — (pertahankan) |
| Sumber yang dilindungi | Git bersih: `.env`, `station_config.json` ter-ignore; contoh menggunakan `.example`; **0** token bot di history | `git ls-files`, `git log -S token` | Rendah | — |
| Dependency | 3 paket melewati batas atas `requirements.txt`; `pytest-timeout` tidak terinstal | `pip list` vs `requirements.txt` | Rendah-Sedang | Sinkronkan constraints & install dev deps saat CI |
| Riwayat commit | 163 commit; fokus terakhir: RBAC, performa index/pagination, keamanan secret | `git log --oneline` | — | — |

---

## 5. Daftar Drift — Dokumen vs Kode (Status)

| Dokumen / Klaim | Kondisi Kode | Status |
|---|---|---|
| `ERD.md` — 39 tabel | `models.py` 39 tabel identik (verifikasi set), DB 41 (2 tabel tool legacy) | ✅ **Aman** |
| `BACKEND.md` — 14 router / endpoint | 14 router, semua rute terverifikasi | ✅ **Aman** |
| `FRONTEND.md` — shortcut + ref baris | Cocok persis (termasuk nomor baris) | ✅ **Aman** |
| `FRONTEND.md` — "design token standardizations" (klaim commit `8c5f5be`) | Token ada namun 1.087 hex masih hardcode | ⚠️ **Drift parsial** |
| `WORKFLOW.md` — "±40 file test" | 42 `test_*` (+conftest) | ⚠️ **Nilai pendekatan (minor)** |
| `WORKFLOW.md` — API client 124 method, 36 permission keys, 39 tabel (verifikasi saat pembuatan) | Cocok | ✅ **Aman** |
| `BACKEND.md` — "fail-fast SECRET_KEY" | Fail-fast hanya saat `DEBUG=False`; produksi kini `DEBUG=True` | ⚠️ **Over-klaim kondisi saat ini** |
| `requirements.txt` — batas atas package | 3 paket terinstal melampaui batas | ⚠️ **Drift constraints** |

---

## 6. Roadmap Prioritas

### ⚡ Quick Win (< 1 hari)
1. **Rotasi SECRET_KEY** menjadi nilai acak ≥32 byte (mis. `python -c "import secrets;print(secrets.token_urlsafe(64))"`), set `DEBUG=False` di produksi, masukkan nilai lama ke blacklist `app/config.py`. Logout semua sesi (token lama invalid otomatis).
2. **Tutup celah RBAC**: tambahkan `require_role(["Admin","Supervisor"])` pada endpoint write opname dan pada `sync_router` (mirror + upload).
3. **Aktifkan slow query log** (`SET GLOBAL slow_query_log=ON`, `long_query_time=2`).
4. **Hapus/taruh di secret manager** token Telegram di `station_config.json`.
5. **Sinkronkan constraints** requirements dengan versi terpasang; pasang `pytest-timeout`.

### 🔶 Menengah (1–2 minggu)
6. **Verifikasi & rekonsiliasi data**: telaah 34 trx tanpa detail + 247 mismatch (bandingkan struk/kaam offline & audit stok per produk penyebab).
7. **Perbaiki validasi schema** — tambahkan `gt=0/ge=0` pada qty & uang di `app/schemas.py` (>100 kolom numerik).
8. **Perimeter kontrol finansial**: aktifkan tahapan shift-close → EOD harian → EOM (buka kunci `eod_router` yang sudah ada), plus `cash_movements`.
9. **Migrasi token warna** bertahap di 5 view dengan hardcode tertinggi (procurement_po, pricetag, procurement_return/gr, barcode_print).
10. **Perbaiki penanganan fallback/exception**: `except: pass` di `procurement_router.py:543`, banner degradasi SQLite.

### 🔵 Panjang (1–2 bulan)
11. **Jadwalkan EOD otomatis** + rekonsiliasi stok harian (snapshot `daily_stock_balances` tiap hari, bukan hanya 1 snapshot).
12. **Agregasi snapshot server-side** (`GROUP BY` di MySQL) saat volume mutasi tumbuh; perkenalkan partisi bulanan `stock_movements`.
13. **Audit kredensial & secret** rutin (`git log -S`, scanner token) + put secret di vault/varian config.
14. **Penegakan invariant DB** (CHECK/PROCEDURE) untuk mencegah ketidakkonsistenan `grand_total` vs detail pada masa depan.

---

*Catatan:* Laporan ini murni observasional. Seluruh angka berasal dari eksekusi langsung di database produksi `pos_inventory_db` per 2-Sep-2026; tidak ada data yang diubah selama audit. Item AP/AR (0 baris) telah dikonfirmasi bukan bug.